"""The sample RCM study, strategy analyses, fleet forecast and tracked fleet:
seeded after the models they read."""

from __future__ import annotations

import logging

from backend.db import to_doc
from backend.services.data.samples.owner import SAMPLE_OWNER

# The samples' one logger, under the name it has always had.
logger = logging.getLogger("backend.services.samples")


def _seed_rcm_study(db) -> None:
    """Sample RCM study wiring every sample artifact together as evidence.

    One decision — the legacy run-to-failure plan on the wheel bearings — is
    deliberately linked to a model that CONTRADICTS it (the bearing Weibull
    fits wear-out, β ≈ 2.5): the study opens with a red badge that demos the
    live evidence validation.
    """
    from backend.schema import RcmStudy

    if db.rcm_studies.find_one({"_id": "sample-rcm-truck"}) is not None:
        return
    try:
        from backend.services.rcm_sample import sample_truck_functions

        functions = sample_truck_functions()
        from backend.services import rcm as rcm_service

        study = RcmStudy(
            id="sample-rcm-truck",
            name="Delivery truck — RCM demo",
            system="Delivery truck (brakes + drivetrain)",
            description=(
                "A worked RCM study with every decision linked to its evidence. "
                "Note the legacy run-to-failure decision flagged as CONTRADICTED — "
                "its own non-repairable model shows wear-out, not random failure."
            ),
            owner_id=SAMPLE_OWNER,
            functions=rcm_service.clean_tree(functions),
        )
        db.rcm_studies.insert_one(to_doc(study))
        logger.info("Seeded sample RCM study 'sample-rcm-truck'.")
    except Exception as exc:  # pragma: no cover - defensive; never block boot
        logger.warning("Failed to seed sample RCM study: %s", exc)


def _seed_strategy_analyses(db) -> None:
    """Sample saved strategy analyses: the bearing replacement and
    brake-circuit ones (still linked by copies of the earlier sample truck
    some workspaces keep).

    The bearing replacement analysis reads the just-seeded bearing model's
    fitted parameters, so this runs after the SAMPLE_MODELS loop.
    """
    from backend.schema import StrategyAnalysis
    from backend.services import strategy_store

    specs = []
    bearing = db.models.find_one({"_id": "sample-model-bearings-weibull"})
    if bearing is not None:
        params = [
            {"name": p["name"], "value": p["value"]}
            for p in (bearing.get("results") or {}).get("params", [])
        ]
        if params:
            specs.append({
                "id": "sample-strategy-bearing-replacement",
                "name": "Bearing preventive replacement",
                "kind": "optimal_replacement",
                "inputs": {
                    "distribution_id": "weibull",
                    "params": params,
                    "planned_cost": 200.0,
                    "unplanned_cost": 1500.0,
                    "unit": "hours",
                },
            })
    specs.append({
        "id": "sample-strategy-ffi-brake-circuit",
        "name": "Secondary brake circuit — failure finding",
        "kind": "failure_finding",
        "inputs": {
            "distribution_id": "exponential",
            "params": [{"name": "failure_rate", "value": 1.0 / 8760.0}],
            "target_availability": 0.99,
            "unit": "hours",
        },
    })

    for spec in specs:
        try:
            if db.strategy_analyses.find_one({"_id": spec["id"]}) is not None:
                continue
            results = strategy_store.compute(spec["kind"], spec["inputs"])
            doc = StrategyAnalysis(
                id=spec["id"], name=spec["name"], owner_id=SAMPLE_OWNER,
                kind=spec["kind"], inputs=spec["inputs"], results=results,
            )
            db.strategy_analyses.insert_one(to_doc(doc))
            logger.info("Seeded sample strategy analysis %r.", spec["id"])
        except Exception as exc:  # pragma: no cover - defensive; never block boot
            logger.warning("Failed to seed sample analysis %r: %s", spec["id"], exc)


def _seed_fleet(db) -> None:
    """Sample fleet forecast: eight trucks' wheel bearings against the sample
    bearing Weibull, staggered ages, 12 months at 500 operating hours/month.
    Demos the "how many failures next year?" question out of the box.
    """
    from backend.schema import Fleet

    if db.fleets.find_one({"_id": "sample-fleet-trucks"}) is not None:
        return
    try:
        if db.models.find_one({"_id": "sample-model-bearings-weibull"}) is None:
            return
        ages = [5200, 4100, 3600, 2900, 2400, 1800, 900, 350]
        fleet = Fleet(
            id="sample-fleet-trucks",
            name="Delivery trucks — bearing forecast",
            owner_id=SAMPLE_OWNER,
            model_id="sample-model-bearings-weibull",
            settings={"periods": 12, "period_label": "months",
                      "default_rate": 500.0, "method": "renewals"},
            items=[
                {"id": f"sample-fleet-truck-{i+1:02d}", "name": f"Truck {i+1:02d} — wheel bearing",
                 "current_use": float(a), "rate": None}
                for i, a in enumerate(ages)
            ],
        )
        db.fleets.insert_one(to_doc(fleet))
        logger.info("Seeded sample fleet 'sample-fleet-trucks'.")
    except Exception:  # pragma: no cover - seeding must never block boot
        logger.exception("Failed to seed the sample fleet")


def _seed_tracked_fleet(db) -> None:
    """Sample tracked fleet grouping the sample tracked items.

    Also the upgrade path: pre-fleet sample items get their fleet_id set so
    existing deployments come up consistent.
    """
    from backend.schema import TrackedFleet

    try:
        if db.tracked_fleets.find_one({"_id": "sample-tracked-trucks"}) is None:
            if db.degradation_models.find_one({"_id": "sample-deg-brake-wear"}) is None:
                return
            fleet = TrackedFleet(
                id="sample-tracked-trucks",
                name="Delivery trucks — brake pads",
                owner_id=SAMPLE_OWNER,
                model_id="sample-deg-brake-wear",
            )
            db.tracked_fleets.insert_one(to_doc(fleet))
            logger.info("Seeded sample tracked fleet 'sample-tracked-trucks'.")
        db.tracked_items.update_many(
            {"owner_id": SAMPLE_OWNER, "model_id": "sample-deg-brake-wear",
             "$or": [{"fleet_id": None}, {"fleet_id": {"$exists": False}}]},
            {"$set": {"fleet_id": "sample-tracked-trucks"}},
        )
    except Exception:  # pragma: no cover - seeding must never block boot
        logger.exception("Failed to seed the sample tracked fleet")
