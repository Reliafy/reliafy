"""The sample models: the definitions (life, accelerated life, repairable,
degradation, condition and life, tracked items) and the seeding of the kinds
that need more than a fit from their dataset."""

from __future__ import annotations

import logging

from backend import fitting
from backend.db import from_doc, to_doc
from backend.schema import Dataset, Model
from backend.services.data.samples.datasets import _COMPRESSOR_PROJECTION
from backend.services.data.samples.owner import SAMPLE_OWNER

# The samples' one logger, under the name it has always had.
logger = logging.getLogger("backend.services.samples")


# A condition and life (joint) model on the feed pumps: each running pump's
# own risk from its own vibration readings. Fitted in-process at seed time
# (about a second), once.
SAMPLE_JOINT_MODELS = [
    {
        "id": "sample-joint-feed-pumps",
        "name": "Feed pumps — condition and life",
        "dataset_id": "sample-ds-feed-pumps",
        "spec": {
            "dataset_id": "sample-ds-feed-pumps",
            "mapping": {"id": "pump", "x": "age_days", "c": "running"},
            "readings_mapping": {"id": "pump", "age": "age_days", "value": "vibration_mm_s"},
            "covariates": ["load"],
            "hazard_covariates": ["load"],
            "path_covariates": [],
            "c_invert": False,
            "path_model": "linear",
            "unit": "Days",
            "marker": "vibration",
            "marker_unit": "mm/s",
        },
    },
]

SAMPLE_DEGRADATION_MODELS = [
    {
        "id": "sample-deg-brake-wear",
        "name": "Brake pad wear — linear degradation",
        "dataset_id": "sample-ds-brake-wear",
        "spec": {
            "mapping": {"i": "item", "x": "hours", "y": "wear_mm"},
            "threshold": 8.0,
            "path": "linear",
            "distribution_id": "weibull",
            "population_method": "moments",
            "unit": "hours",
            "measurement_unit": "mm",
        },
    },
]

SAMPLE_RECURRENT_MODELS = [
    {
        "id": "sample-rec-compressors",
        "name": "Compressor fleet — Crow-AMSAA",
        "dataset_id": "sample-ds-compressor-events",
        "spec": {
            "mapping": {"i": "compressor", "x": "hours", "t": "test_end", "mode": "failure_mode"},
            "model_id": "crow_amsaa",
            "unit": "hours",
            "projection": _COMPRESSOR_PROJECTION,
        },
    },
    {
        # #65: covariates on the repair rate (site, duty) and failures by cause.
        "id": "sample-rec-pumps-pi",
        "name": "Slurry pumps — repair rate by site and duty",
        "dataset_id": "sample-ds-pump-repairs",
        "spec": {
            "mapping": {"i": "pump", "x": "hours", "tr": "observed_to", "mode": "cause",
                        "z": ["site", "duty_pct"]},
            "model_id": "pi_nhpp",
            "unit": "hours",
        },
    },
    {
        # #65: imperfect repair (Kijima I) on the compressor history: each
        # repair takes away about 79% of the age gained since the last one.
        "id": "sample-rec-compressors-grp",
        "name": "Compressor fleet — imperfect repair",
        "dataset_id": "sample-ds-compressor-events",
        "spec": {
            "mapping": {"i": "compressor", "x": "hours", "t": "test_end", "mode": "failure_mode"},
            "model_id": "grp_i",
            "unit": "hours",
        },
    },
]

# Accelerated Life Testing: the valve-seal ALT dataset is a crossed
# temperature × load design, so a two-stress temperature–nonthermal
# (power-exponential) life-stress model fits it and extrapolates to use level.
SAMPLE_ALT_MODELS = [
    {
        # Single-stress ALT on the classic Nelson insulating-fluid data: enough
        # observations per level (11–19) that the probability plot shows the
        # points genuinely tracking the fitted lines.
        "id": "sample-alt-fluid",
        "name": "Insulating fluid — Weibull ALT on voltage",
        "dataset_id": "sample-ds-insulating-fluid",
        "spec": {
            "mapping": {"x": "minutes"},
            "stress_cols": ["kV"],
            "stress_labels": ["Voltage (kV)"],
            "stress_units": ["kV"],
            "distribution_id": "weibull",
            "life_model_id": "inverse_power",
            "unit": "minutes",
        },
    },
    {
        "id": "sample-alt-seal",
        "name": "Valve seal — Weibull ALT on temp & load",
        "dataset_id": "sample-ds-seal-alt",
        "spec": {
            "mapping": {"x": "hours", "c": "censored"},
            "stress_cols": ["temp_C", "load"],
            "stress_labels": ["Temperature (°C)", "Load"],
            # Fitted in kelvin, as the Temperature–nonthermal model needs (seeded on raw °C before Dec 2026).
            "stress_units": ["°C", ""],
            "kelvin_from": ["°C", ""],
            "distribution_id": "weibull",
            "life_model_id": "power_exponential",
            "unit": "hours",
        },
    },
]

# Two monitored assets on the sample degradation model, so the fleet table has
# life the moment a user opens it. Measurements are literal (idempotent seed).
SAMPLE_TRACKED_ITEMS = [
    {
        "id": "sample-item-truck-07",
        "model_id": "sample-deg-brake-wear",
        "name": "Truck 07 — front left",
        "measurements": [
            {"t": 500.0, "y": 0.9},
            {"t": 1500.0, "y": 2.4},
            {"t": 2500.0, "y": 4.1},
        ],
    },
    {
        "id": "sample-item-truck-12",
        "model_id": "sample-deg-brake-wear",
        "name": "Truck 12 — front right",
        "measurements": [
            {"t": 800.0, "y": 1.1},
            {"t": 2000.0, "y": 2.6},
        ],
    },
]

SAMPLE_MODELS = [
    {
        "id": "sample-model-bearings-weibull",
        "name": "Bearing life — Weibull",
        "dataset_id": "sample-ds-bearings",
        "distribution": "weibull",
        "mapping": {"x": "hours"},
        "unit": "hours",
    },
    {
        "id": "sample-model-bearings-lognormal",
        "name": "Bearing life — Lognormal",
        "dataset_id": "sample-ds-bearings",
        "distribution": "lognormal",
        "mapping": {"x": "hours"},
        "unit": "hours",
    },
    {
        "id": "sample-model-pumps-weibull",
        "name": "Pump life — Weibull, right-censored",
        "dataset_id": "sample-ds-pumps",
        "distribution": "weibull",
        "mapping": {"x": "months", "c": "censored"},
        "unit": "months",
    },
    {
        "id": "sample-model-seal-weibull-ph",
        "name": "Valve seal life — Weibull PH on temp & load",
        "dataset_id": "sample-ds-seal-alt",
        "distribution": "weibull_ph",
        "mapping": {"x": "hours", "c": "censored"},
        "covariates": ["temp_C", "load"],
        "unit": "hours",
    },
    {
        # #60: the item column makes it a fit with covariates that change over time.
        "id": "sample-model-pump-load-weibull-ph",
        "name": "Pump bearings — Weibull PH on changing load",
        "dataset_id": "sample-ds-pump-load",
        "distribution": "weibull_ph",
        "mapping": {"i": "pump", "xl": "start_h", "xr": "stop_h", "c": "censored"},
        "covariates": ["load_pct"],
        "covariate_units": {"load_pct": "%"},
        "unit": "hours",
    },
    {
        "id": "sample-model-pump-modes",
        "name": "Pump failures by mode — competing risks",
        "dataset_id": "sample-ds-pump-modes",
        "distribution": "competing_risks",
        "mapping": {"x": "hours", "e": "failure_mode", "g": "site"},
        "unit": "hours",
    },
]


def _seed_params_model(db, spec: dict) -> None:
    """A sample model from parameters alone (no dataset), seeded once."""
    import surpyval

    from backend.units import canonical_unit

    if db.models.find_one({"_id": spec["id"]}) is not None:
        return
    result = fitting.result_from_params(spec["distribution"], spec["params"], None, spec["unit"])
    model = Model(
        id=spec["id"], name=spec["name"], owner_id=SAMPLE_OWNER, dataset_id="", kind="distribution",
        distribution_id=spec["distribution"],
        spec={"distribution_id": spec["distribution"], "unit": canonical_unit(spec["unit"]), "params_only": True,
              "options": result.get("options") or None, "notes": spec["notes"]},
        results=result, surpyval_version=getattr(surpyval, "__version__", None), status="ready",
    )
    db.models.insert_one(to_doc(model))
    logger.info("Seeded sample model %r (from parameters).", spec["id"])


def _joint_sample_stale(doc: dict) -> bool:
    """A sample condition and life model saved before its risk table carried
    the 90% upper bound on each chance: refitted (the same data, the same
    numbers, plus the bounds)."""
    rows = ((doc or {}).get("results") or {}).get("risk") or []
    return bool(rows) and not any(r.get("risk_upper") for r in rows)


def _seed_joint_models(db) -> None:
    """Fit and save the sample condition and life models (idempotent: a
    saved one is left as it is, unless it predates the risk bounds)."""
    for spec in SAMPLE_JOINT_MODELS:
        try:
            existing = db.models.find_one({"_id": spec["id"]}, {"results.risk": 1})
            if existing is not None and not _joint_sample_stale(existing):
                continue
            if db.datasets.find_one({"_id": spec["dataset_id"]}, {"_id": 1}) is None:
                continue
            from backend import joint as joint_fit  # local: heavy import
            from backend.services import compute_core
            from backend.services import joint as joint_service

            s = spec["spec"]
            items, summary = joint_service.items_for(db, s, SAMPLE_OWNER)
            request = joint_fit.fit_request(
                items, s["covariates"], path_model=s["path_model"], hazard_covariates=s.get("hazard_covariates"),
                path_covariates=s.get("path_covariates"), unit=s.get("unit") or "", marker=s.get("marker") or "",
                marker_unit=s.get("marker_unit") or "", summary=summary)
            out = compute_core.to_wire(compute_core.run_joint_fit(request))
            import surpyval

            model = Model(
                id=spec["id"],
                name=spec["name"],
                owner_id=SAMPLE_OWNER,
                dataset_id=spec["dataset_id"],
                kind=joint_service.KIND,
                distribution_id=(out.get("results") or {}).get("distribution_id") or "joint",
                spec=dict(s),
                results=out.get("results") or {},
                serialized={"format": "surpyval_joint", "model": out.get("model"), "units": out.get("units") or {}},
                surpyval_version=getattr(surpyval, "__version__", None),
                status="ready",
            )
            if existing is not None:
                db.models.replace_one({"_id": spec["id"]}, to_doc(model))
                logger.info("Refitted sample condition and life model %r.", spec["id"])
                continue
            db.models.insert_one(to_doc(model))
            logger.info("Seeded sample condition and life model %r.", spec["id"])
        except Exception as exc:  # pragma: no cover - defensive; never block boot
            logger.warning("Failed to seed sample condition and life model %r: %s", spec["id"], exc)


def _upgrade_sample_recurrent(db, spec: dict, existing: dict) -> None:
    """A seeded sample recurrent model whose spec predates a mapping key or
    the default growth-projection settings this release ships (#265: the
    compressor model's failure-mode column): map them, and store the
    projection, so analyse growth_projection and the app's Projection panel work on
    it straight away. The fit itself doesn't change (the mode column isn't
    part of it). Settings a sample already has are kept."""
    from backend import recurrent as recurrent_fit  # local: heavy import

    s = spec["spec"]
    old = existing.get("spec") or {}
    if (old.get("mapping") or {}) == s["mapping"] and (old.get("projection") or not s.get("projection")):
        return
    ds_doc = db.datasets.find_one({"_id": spec["dataset_id"]})
    if ds_doc is None:
        return
    df = fitting.read_dataframe(bytes(from_doc(Dataset, ds_doc).data))
    if s["mapping"].get("mode") and s["mapping"]["mode"] not in df.columns:
        return  # the dataset upgrade didn't land: leave the model as it was
    update = {"spec.mapping": s["mapping"]}
    if s["mapping"].get("mode"):
        update["results.failure_modes"] = recurrent_fit.failure_modes(df, s["mapping"])
    settings = old.get("projection") or s.get("projection")
    if settings and not old.get("projection"):
        update["spec.projection"] = settings
        update["results.projection"] = recurrent_fit.growth_projection(
            df, s["mapping"], settings.get("fef") or {}, bc=settings.get("bc") or [],
            test_end=settings.get("test_end"), unit=s.get("unit", ""), saved_model=s.get("model_id"))
    db.recurrent_models.update_one({"_id": spec["id"]}, {"$set": update})
    logger.info("Upgraded sample recurrent model %r (mapping / projection).", spec["id"])
