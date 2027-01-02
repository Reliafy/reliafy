"""Seeding the samples: ``seed_samples``, in its fixed order.

Seeding is idempotent (fixed ids; insert only when absent), so it's safe to run
on every startup and against either real Atlas or the in-memory simulator.
"""

from __future__ import annotations

import logging

from backend.optional import noted
from backend import config, fitting, storage
from backend.db import from_doc, to_doc
from backend.schema import Dataset, DegradationModelDoc, Model, Rbd, TrackedItem
from backend.services.data.samples.datasets import SAMPLE_DATASETS, _sample_part, _upgrade_sample_dataset
from backend.services.data.samples.models import (
    SAMPLE_ALT_MODELS,
    SAMPLE_DEGRADATION_MODELS,
    SAMPLE_MODELS,
    SAMPLE_RECURRENT_MODELS,
    SAMPLE_TRACKED_ITEMS,
    _seed_joint_models,
    _seed_params_model,
    _upgrade_sample_recurrent,
)
from backend.services.data.samples.owner import SAMPLE_OWNER
from backend.services.data.samples.rbds import SAMPLE_RBDS, _seed_availability_results
from backend.services.data.samples.strategy import (
    _seed_fleet,
    _seed_rcm_study,
    _seed_strategy_analyses,
    _seed_tracked_fleet,
)

# The samples' one logger, under the name it has always had.
logger = logging.getLogger("backend.services.samples")


# ---------------------------------------------------------------------------
# Seeding (idempotent)
# ---------------------------------------------------------------------------

# Shared samples since withdrawn (Nov 2026: the survey quadcopter's, which was
# never meant to be a shared sample), by collection. Seeding deletes them from a
# database that still has them: only these ids, and only while the shared
# sample owner owns them, so nothing of a user's is ever touched.
REMOVED_SAMPLES = {
    "datasets": ("sample-ds-quad-avionics", "sample-ds-quad-esc-temperature"),
    "degradation_models": ("sample-deg-quad-esc-temperature",),
    "models": ("sample-model-quad-avionics-exponential", "sample-model-quad-propeller-weibull",
               "sample-model-quad-battery-weibull"),
    "strategy_analyses": ("sample-strategy-quad-gimbal-replacement", "sample-strategy-quad-propeller-replacement",
                          "sample-strategy-quad-battery-retirement", "sample-strategy-quad-bms-failure-finding"),
    "reliability_predictions": ("sample-prediction-quadcopter",),
    "maintainability_predictions": ("sample-maintainability-quadcopter",),
    "fault_trees": ("sample-fault-tree-quadcopter",),
}


def remove_withdrawn_samples(db) -> int:
    """Delete the withdrawn shared samples (REMOVED_SAMPLES) still in ``db``.
    Idempotent: a second run finds nothing. Returns how many went. Never raises."""
    gone = 0
    for coll, ids in REMOVED_SAMPLES.items():
        try:
            n = db[coll].delete_many({"_id": {"$in": list(ids)}, "owner_id": SAMPLE_OWNER}).deleted_count
        except Exception as exc:  # pragma: no cover - defensive; never block boot
            logger.warning("Failed to remove withdrawn samples from %s: %s", coll, exc)
            continue
        if n:
            logger.info("Removed %d withdrawn sample(s) from %s.", n, coll)
            gone += n
    return gone


#: Said once on a sample dataset or model (its notes), not in its name (Derryn, Nov 2026: no "sample" or
#: "example" in a name; name things for what they are).
MADE_UP = "Made-up data, shared with every workspace so you can try Reliafy: not from a real asset."
_SUFFIX = " (sample)"


def plain_sample_names(db) -> None:
    """Shared samples seeded before Nov 2026 carry " (sample)" in their names: drop it, and note on a
    sample dataset or model that its data is made up, once. Only the shared samples' own documents
    (owner SAMPLE_OWNER) are touched; a user's copy keeps its name. Safe to re-run; never raises."""
    try:
        names = db.list_collection_names()
    except Exception:  # pragma: no cover - defensive; never block boot
        noted("services.data.samples.seed.plain_sample_names")
        return
    for coll in names:
        try:
            for doc in db[coll].find({"owner_id": SAMPLE_OWNER, "name": {"$regex": r" \(sample\)$"}},
                                     {"_id": 1, "name": 1}):
                db[coll].update_one({"_id": doc["_id"]}, {"$set": {"name": doc["name"][: -len(_SUFFIX)]}})
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Couldn't tidy sample names in %s: %s", coll, exc)
    try:
        db.datasets.update_many({"owner_id": SAMPLE_OWNER, "notes": {"$in": [None, ""]}}, {"$set": {"notes": MADE_UP}})
        db.models.update_many({"owner_id": SAMPLE_OWNER, "spec.notes": {"$in": [None, ""]}},
                              {"$set": {"spec.notes": MADE_UP}})
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("Couldn't note the samples' made-up data: %s", exc)


def seed_samples(db) -> None:
    """Ensure the shared sample datasets and models exist, and that withdrawn
    ones (REMOVED_SAMPLES) are gone. Safe to re-run.

    Never raises: a sample that fails to fit is logged and skipped so it can
    never block application startup.
    """
    if not config.SEED_SAMPLES:
        return
    remove_withdrawn_samples(db)
    plain_sample_names(db)

    for spec in SAMPLE_DATASETS:
        try:
            existing = db.datasets.find_one({"_id": spec["id"]})
            if existing is not None:
                _upgrade_sample_dataset(db, spec, existing)
                continue
            df = fitting.read_dataframe(spec["csv"])
            columns = [{"name": str(c), "dtype": str(df[c].dtype)} for c in df.columns]
            dataset = Dataset(
                id=spec["id"],
                name=spec["name"],
                owner_id=SAMPLE_OWNER,
                checksum=storage.checksum(spec["csv"]),
                n_rows=int(df.shape[0]),
                columns=columns,
                data=spec["csv"],
                measurements=_sample_part(spec["measurements"]) if spec.get("measurements") else None,
            )
            db.datasets.insert_one(to_doc(dataset))
            logger.info("Seeded sample dataset %r.", spec["id"])
        except Exception as exc:  # pragma: no cover - defensive; never block boot
            logger.warning("Failed to seed sample dataset %r: %s", spec["id"], exc)

    _seed_joint_models(db)

    import surpyval

    for spec in SAMPLE_MODELS:
        try:
            if spec.get("params"):
                _seed_params_model(db, spec)
                continue
            is_regression = bool(spec.get("covariates") or spec.get("formula"))
            existing = db.models.find_one({"_id": spec["id"]})
            if existing is not None:
                # Regression baselines carry no per-parameter CI, so the CI
                # upgrade below doesn't apply — skip once seeded.
                if is_regression:
                    continue
                # Upgrade older seeds whose cached results predate newer payload
                # fields (parameter CIs / the randomness verdict / the failures
                # on the time scale that the model page's checks draw / the units
                # still running that its probability plot marks).
                old_results = existing.get("results") or {}
                old_params = old_results.get("params") or []
                old_plot = old_results.get("plot")
                has_points = not old_plot or ("empirical" in old_plot and "running" in old_plot)
                if old_params and "ci" in old_params[0] and has_points:
                    continue
            ds_doc = db.datasets.find_one({"_id": spec["dataset_id"]})
            if ds_doc is None:
                continue
            dataset = from_doc(Dataset, ds_doc)
            df = fitting.read_dataframe(bytes(dataset.data))
            result = fitting.fit(
                spec["distribution"], df, spec["mapping"],
                spec.get("covariates"), spec.get("formula"), spec.get("unit"),
                covariate_units=spec.get("covariate_units"),
            )
            if existing is not None:
                db.models.update_one(
                    {"_id": spec["id"]}, {"$set": {"results": result}}
                )
                logger.info("Upgraded sample model %r (newer result fields).", spec["id"])
                continue
            model = Model(
                id=spec["id"],
                name=spec["name"],
                owner_id=SAMPLE_OWNER,
                dataset_id=dataset.id,
                kind=result.get("kind", "distribution"),
                distribution_id=spec["distribution"],
                spec={
                    "distribution_id": spec["distribution"],
                    "mapping": {k: v for k, v in spec["mapping"].items() if v},
                    "covariates": spec.get("covariates") or [],
                    "formula": spec.get("formula"),
                    "unit": spec.get("unit", ""),
                    **({"covariate_units": spec["covariate_units"]} if spec.get("covariate_units") else {}),
                },
                results=result,
                surpyval_version=getattr(surpyval, "__version__", None),
                status="ready",
            )
            db.models.insert_one(to_doc(model))
            logger.info("Seeded sample model %r.", spec["id"])
        except Exception as exc:  # pragma: no cover - defensive; never block boot
            logger.warning("Failed to seed sample model %r: %s", spec["id"], exc)

    _seed_strategy_analyses(db)
    _seed_rcm_study(db)
    plain_sample_names(db)
    _seed_fleet(db)

    for spec in SAMPLE_RBDS:
        try:
            existing = db.rbds.find_one({"_id": spec["id"]}, {"graph.unit": 1})
            if existing is not None:
                # A sample seeded without a unit gets its explicit one (#265).
                unit = spec["graph"].get("unit")
                if unit and not str(((existing.get("graph") or {}).get("unit")) or "").strip():
                    db.rbds.update_one({"_id": spec["id"]}, {"$set": {"graph.unit": unit}})
                continue
            rbd = Rbd(id=spec["id"], name=spec["name"], owner_id=SAMPLE_OWNER,
                      graph=spec["graph"])
            db.rbds.insert_one(to_doc(rbd))
            logger.info("Seeded sample RBD %r.", spec["id"])
        except Exception as exc:  # pragma: no cover - defensive; never block boot
            logger.warning("Failed to seed sample RBD %r: %s", spec["id"], exc)
    _seed_availability_results(db)

    for spec in SAMPLE_DEGRADATION_MODELS:
        try:
            from backend import degradation as degradation_fit  # local: heavy import

            existing_deg = db.degradation_models.find_one({"_id": spec["id"]})
            model_exists = existing_deg is not None
            # Upgrade an older seed whose results predate newer payload fields
            # (each reading's residual, which the model page's checks draw).
            stale = model_exists and not all(
                "residuals" in u for u in ((existing_deg.get("results") or {}).get("units") or [])
            )

            def _needs_seed(it):
                doc = db.tracked_items.find_one({"_id": it["id"]})
                if doc is None:
                    return True
                # Upgrade older seeds whose cached prediction predates newer
                # payload fields (e.g. the credible band on the projection).
                proj = (doc.get("prediction") or {}).get("projection") or {}
                return bool(proj) and "lo" not in proj

            missing_items = [
                it for it in SAMPLE_TRACKED_ITEMS
                if it["model_id"] == spec["id"] and _needs_seed(it)
            ]
            if model_exists and not missing_items and not stale:
                continue

            ds_doc = db.datasets.find_one({"_id": spec["dataset_id"]})
            if ds_doc is None:
                continue
            dataset = from_doc(Dataset, ds_doc)
            df = fitting.read_dataframe(bytes(dataset.data))
            s = spec["spec"]
            payload, cache_id = degradation_fit.fit(
                df, s["mapping"], s["threshold"], s["path"],
                s["distribution_id"], s["population_method"],
                s["unit"], s["measurement_unit"],
            )
            if not model_exists:
                import surpyval

                doc = DegradationModelDoc(
                    id=spec["id"], name=spec["name"], owner_id=SAMPLE_OWNER,
                    dataset_id=spec["dataset_id"], spec=s, results=payload,
                    surpyval_version=getattr(surpyval, "__version__", None),
                    status="ready",
                )
                db.degradation_models.insert_one(to_doc(doc))
                logger.info("Seeded sample degradation model %r.", spec["id"])
            elif stale:
                db.degradation_models.update_one({"_id": spec["id"]}, {"$set": {"results": payload}})
                logger.info("Upgraded sample degradation model %r (newer result fields).", spec["id"])

            live = degradation_fit.get_live(cache_id)
            for it in missing_items:
                pred = degradation_fit.predict_item(
                    live, [m["t"] for m in it["measurements"]], [m["y"] for m in it["measurements"]]
                )
                item = TrackedItem(
                    id=it["id"], model_id=it["model_id"], name=it["name"],
                    owner_id=SAMPLE_OWNER, measurements=it["measurements"],
                    prediction=pred,
                )
                db.tracked_items.replace_one({"_id": it["id"]}, to_doc(item), upsert=True)
                logger.info("Seeded sample tracked item %r.", it["id"])
        except Exception as exc:  # pragma: no cover - defensive; never block boot
            logger.warning("Failed to seed sample degradation %r: %s", spec["id"], exc)

    for spec in SAMPLE_RECURRENT_MODELS:
        try:
            existing = db.recurrent_models.find_one({"_id": spec["id"]})
            if existing is not None:
                _upgrade_sample_recurrent(db, spec, existing)
                continue
            ds_doc = db.datasets.find_one({"_id": spec["dataset_id"]})
            if ds_doc is None:
                continue
            from backend import recurrent as recurrent_fit  # local: heavy import
            from backend.schema import RecurrentModelDoc
            import surpyval

            dataset = from_doc(Dataset, ds_doc)
            df = fitting.read_dataframe(bytes(dataset.data))
            s = spec["spec"]
            payload, _ = recurrent_fit.fit_spec(df, s)
            settings = s.get("projection")
            if settings:
                # #265: ship the sample's growth projection with it.
                payload["projection"] = recurrent_fit.growth_projection(
                    df, s["mapping"], settings.get("fef") or {}, bc=settings.get("bc") or [],
                    test_end=settings.get("test_end"), unit=s["unit"], saved_model=s["model_id"])
            doc = RecurrentModelDoc(
                id=spec["id"], name=spec["name"], owner_id=SAMPLE_OWNER,
                dataset_id=spec["dataset_id"], spec=s, results=payload,
                surpyval_version=getattr(surpyval, "__version__", None),
                status="ready",
            )
            db.recurrent_models.insert_one(to_doc(doc))
            logger.info("Seeded sample recurrent model %r.", spec["id"])
        except Exception as exc:  # pragma: no cover - defensive; never block boot
            logger.warning("Failed to seed sample recurrent %r: %s", spec["id"], exc)

    for spec in SAMPLE_ALT_MODELS:
        try:
            existing = db.alt_models.find_one({"_id": spec["id"]})
            levels = ((existing or {}).get("results") or {}).get("levels") or []
            if existing is not None and levels and "failures" not in levels[0]:
                # The model page's frame: each level's failures and own fit,
                # and a two-stress model's second chart. Refit once to gain them.
                db.alt_models.delete_one({"_id": spec["id"]})
                existing = None
                logger.info("Refitting sample ALT model %r (model page).", spec["id"])
            if existing is not None and spec["spec"].get("kelvin_from") \
                    and not (existing.get("spec") or {}).get("kelvin_from"):
                # A sample seeded with its temperature on raw °C: refit it in kelvin. Only the sample
                # itself (its fixed id); copies users made of it are theirs, and keep their numbers.
                db.alt_models.delete_one({"_id": spec["id"], "owner_id": SAMPLE_OWNER})
                existing = None
                logger.info("Refitting sample ALT model %r (in kelvin).", spec["id"])
            if existing is not None:
                units = spec["spec"].get("stress_units")
                if units and not (existing.get("spec") or {}).get("stress_units"):
                    # #265: label an already-seeded sample's stresses with their
                    # units (no refit: the fit doesn't depend on them).
                    stresses = [{**st, "unit": u} if u else st for st, u in
                                zip((existing.get("results") or {}).get("stresses") or [], units)]
                    db.alt_models.update_one({"_id": spec["id"]}, {"$set": {
                        "spec.stress_units": units, "results.stresses": stresses}})
                    logger.info("Upgraded sample ALT model %r (stress units).", spec["id"])
                continue
            ds_doc = db.datasets.find_one({"_id": spec["dataset_id"]})
            if ds_doc is None:
                continue
            from backend import alt as alt_fit  # local: heavy import
            from backend.schema import AltModelDoc
            import surpyval

            dataset = from_doc(Dataset, ds_doc)
            df = fitting.read_dataframe(bytes(dataset.data))
            s = spec["spec"]
            payload, cache_id = alt_fit.fit(
                df, s["mapping"], s["stress_cols"],
                distribution_id=s["distribution_id"], life_model_id=s["life_model_id"],
                unit=s["unit"], stress_labels=s.get("stress_labels"),
                stress_units=s.get("stress_units"), kelvin_from=s.get("kelvin_from"),
            )
            fns = dict(payload.get("functions") or {})
            fns["evaluate_path"] = f"/api/alt/models/{spec['id']}/evaluate"
            payload["functions"] = fns
            doc = AltModelDoc(
                id=spec["id"], name=spec["name"], owner_id=SAMPLE_OWNER,
                dataset_id=spec["dataset_id"], spec=s, results=payload,
                serialized=alt_fit.serialize_live(cache_id),
                surpyval_version=getattr(surpyval, "__version__", None),
                status="ready",
            )
            db.alt_models.insert_one(to_doc(doc))
            logger.info("Seeded sample ALT model %r.", spec["id"])
        except Exception as exc:  # pragma: no cover - defensive; never block boot
            logger.warning("Failed to seed sample ALT %r: %s", spec["id"], exc)

    # Last: groups the sample tracked items (needs the degradation model above).
    _seed_tracked_fleet(db)
