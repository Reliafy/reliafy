"""Persistence and predictions for degradation models and tracked items.

A saved degradation model stores the fit recipe (dataset + column mapping +
threshold + path form) and cached results. The live SurPyval model can't be
pickled, so — exactly like :mod:`backend.services.models` — a bounded in-memory
map links persistent model ids to live fits, rebuilt on demand from the
dataset + spec.

Tracked items are the fleet-monitoring half: each holds an asset's measurement
history and a cached threshold-crossing prediction, recomputed whenever a
measurement is appended (never on reads, so listing a fleet is cheap).
"""

from __future__ import annotations

import re
import uuid
from collections import OrderedDict
from datetime import date, datetime
from typing import TYPE_CHECKING

import surpyval

from backend import degradation as degradation_fit
from backend.services import access
from backend.db import from_doc, to_doc
from backend.fitting import FitError, stamp_unit
from backend.schema import DegradationModelDoc, TrackedItem
from backend.services import datasets as datasets_service
from backend.errors import client_message
from backend.services.access import list_query as _list_query
from backend.clock import utc_now as _now
from backend.optional import left_out

if TYPE_CHECKING:
    from backend.schema import TrackedFleet

_LIVE: "OrderedDict[str, str]" = OrderedDict()
_LIVE_MAX = 64



class ModelNotFound(KeyError):
    """Raised when a degradation model id is unknown / not visible."""


class ItemNotFound(KeyError):
    """Raised when a tracked item id is unknown / not visible."""


# ---- Models ----------------------------------------------------------------

def save_model(db, name: str, dataset, spec: dict, owner_id: str) -> DegradationModelDoc:
    """Fit and persist a degradation model. Raises ``FitError`` on a bad fit.
    The readings are the dataset's measurements part when it has one, else
    its one table (``datasets_service.load_measurements``)."""
    from backend.services import dataset_reading

    spec = dataset_reading.with_reading(spec, dataset)
    df = datasets_service.load_measurements(dataset)
    payload, cache_id = degradation_fit.fit(
        df,
        spec.get("mapping", {}),
        spec.get("threshold"),
        path=spec.get("path", "best"),
        distribution_id=spec.get("distribution_id", "weibull"),
        population_method=spec.get("population_method", "moments"),
        unit=spec.get("unit", ""),
        measurement_unit=spec.get("measurement_unit", ""),
        y0=spec.get("y0"),
        leave_out=spec.get("leave_out"),
    )
    doc = DegradationModelDoc(
        id=uuid.uuid4().hex,
        name=name,
        owner_id=owner_id,
        dataset_id=dataset.id,
        spec=spec,
        results=payload,
        serialized=degradation_fit.serialize_live(cache_id),
        surpyval_version=getattr(surpyval, "__version__", None),
        status="ready",
    )
    db.degradation_models.insert_one(to_doc(doc))
    _remember_live(doc.id, cache_id)
    return doc


def save_process_from_params(db, name: str, process: str, params: dict, threshold, owner_id: str, y0=None,
                             unit: str = "", measurement_unit: str = "", notes: str | None = None) -> DegradationModelDoc:
    """Save a wear process (gamma or Wiener) typed in from its parameters: no dataset. Saved like a
    fitted one (its live model serialised, its RBD wear block in the results), so a diagram's wear
    block, a mission and a position take it the same way. Raises ``FitError``."""
    from backend import wear_process

    payload, live = wear_process.from_params(process, params, threshold, y0, unit, measurement_unit)
    spec = {"path": f"{process}_process", "mapping": {}, "threshold": payload["threshold"],
            "y0": payload["y0"], "unit": payload["unit"], "measurement_unit": payload["measurement_unit"],
            "params_only": True, "params": [{"name": p["name"], "value": p["value"]} for p in payload["params"]]}
    if (notes or "").strip():
        spec["notes"] = notes.strip()
    cache_id = degradation_fit.store_live(live)
    doc = DegradationModelDoc(
        id=uuid.uuid4().hex,
        name=name,
        owner_id=owner_id,
        dataset_id="",
        spec=spec,
        results=payload,
        serialized=degradation_fit.serialize_live(cache_id),
        surpyval_version=getattr(surpyval, "__version__", None),
        status="ready",
    )
    db.degradation_models.insert_one(to_doc(doc))
    _remember_live(doc.id, cache_id)
    return doc


def list_models(db, owner_id: str | list[str], hidden=frozenset(), shared=frozenset()) -> list[DegradationModelDoc]:
    return [
        from_doc(DegradationModelDoc, d)
        for d in db.degradation_models.find(
            _list_query(owner_id, shared)
        ).sort("created_at", -1)
        if d["_id"] not in hidden
    ]


def get_model(db, model_id: str, owner_id: str | list[str] | None = None) -> DegradationModelDoc | None:
    query = {"_id": model_id}
    if owner_id is not None:
        query["owner_id"] = {"$in": access.owner_in(owner_id)}
    return from_doc(DegradationModelDoc, db.degradation_models.find_one(query))


_SINCE = re.compile(r"^(?:years|days) since (.+?)(?: \(\d+\))?$", re.IGNORECASE)


def time_zero(doc: DegradationModelDoc) -> str:
    """The day every item's times count from, as an ISO day, so they can be read as dates: the one kept with
    the model, else the one its time column is named by where the app worked the ages out from one start
    ("Years since 2012", "Days since 5 Mar 2012"). "" with neither (or once cleared)."""
    spec = doc.spec or {}
    if spec.get("time_zero") is not None:
        return spec["time_zero"]
    named = _SINCE.match(str((spec.get("mapping") or {}).get("x") or "").strip())
    if named:
        for form in ("%Y", "%d %b %Y"):
            try:
                return datetime.strptime(named.group(1), form).date().isoformat()
            except ValueError:
                continue
    return ""


def update_model(db, model_id: str, owner_id: str, name: str | None = None, zero: str | None = None) -> DegradationModelDoc:
    """Rename a model, or keep the day its times count from (``zero``, an ISO day; "" for none). No figure of
    the model's changes. Raises :class:`FitError` for a day that isn't one."""
    doc = get_model(db, model_id, owner_id)
    if doc is None or doc.owner_id != owner_id:
        raise ModelNotFound(model_id)  # unknown, not owned, or read-only sample
    doc.updated_at = _now()
    changed: dict = {"updated_at": doc.updated_at}
    if name is not None:
        doc.name = changed["name"] = name
    if zero is not None:
        try:
            zero = date.fromisoformat(zero).isoformat() if zero else ""
        except ValueError as exc:
            raise FitError("The day the times count from must be a date (2012-01-31).") from exc
        doc.spec = {**(doc.spec or {}), "time_zero": zero}
        changed["spec.time_zero"] = zero
    db.degradation_models.update_one({"_id": model_id, "owner_id": owner_id}, {"$set": changed})
    return doc


def delete_model(db, model_id: str, owner_id: str) -> None:
    result = db.degradation_models.delete_one({"_id": model_id, "owner_id": owner_id})
    if result.deleted_count == 0:
        raise ModelNotFound(model_id)
    db.tracked_items.delete_many({"model_id": model_id, "owner_id": owner_id})
    _LIVE.pop(model_id, None)


def _remember_live(model_id: str, cache_id: str) -> None:
    _LIVE[model_id] = cache_id
    while len(_LIVE) > _LIVE_MAX:
        _LIVE.popitem(last=False)


def get_live_model(db, model_id: str, owner_id: str | list[str]):
    """The live (fitted) SurPyval model for a saved id, re-fitting on a miss."""
    doc = get_model(db, model_id, owner_id)
    if doc is None:
        raise ModelNotFound(model_id)

    cache_id = _LIVE.get(model_id)
    live = degradation_fit.get_live(cache_id) if cache_id else None
    if live is None:
        # Prefer rehydrating the persisted fit; only re-fit if there's no
        # serialised model (older docs) or it fails to load.
        if doc.serialized:
            try:
                cid = degradation_fit.restore_live(doc.serialized)
                _remember_live(doc.id, cid)
                live = degradation_fit.get_live(cid)
            except Exception:  # noqa: BLE001 - fall back to a fresh fit
                left_out("degradation.get_live_model")
                live = None
        if live is None:
            live = _refit(db, doc)
        # The unit is the model's own; one saved before it went into SurPyval takes the saved unit (in memory).
        stamp_unit(live, (doc.results or {}).get("unit") or (doc.spec or {}).get("unit"))
    return live


def current_results(db, doc: DegradationModelDoc, owner_id) -> dict:
    """The saved results with the reliability curve worked out afresh from
    the fitted model, so the header and the B-lives read today's rule (the
    90% one-sided life bound) and today's band, not the ones stored when the
    model was saved (a model saved before 12 Nov 2026 said "≥ 25,600 at 95%").
    The stored results when the model can't be had."""
    results = doc.results or {}
    life = results.get("life_model")
    if not isinstance(life, dict) or not life.get("curves"):
        return results
    try:
        live = get_live_model(db, doc.id, owner_id)
        curves = degradation_fit.reliability_curves(live) if live is not None else None
        units = results.get("units") or []
        if live is not None and units and "ahead" not in units[0]:
            # Saved before each item's own crossing came with its lower bound.
            ahead = degradation_fit._json_safe(degradation_fit.crossings(live))
            results = {**results, "units": [{**u, "ahead": ahead.get(str(u.get("id")))} for u in units]}
    except Exception:  # noqa: BLE001 - the stored curve still reads
        left_out("degradation.current_results")
        curves = None
    if not curves:
        return results
    return {**results, "life_model": {**life, "curves": degradation_fit._json_safe(curves)}}


def _refit(db, doc: DegradationModelDoc):
    dataset = datasets_service.get_dataset(db, doc.dataset_id, owner_id=doc.owner_id)
    if dataset is None:
        raise ModelNotFound(doc.id)
    df = datasets_service.load_measurements(dataset)
    spec = doc.spec or {}
    _, cache_id = degradation_fit.fit(
        df,
        spec.get("mapping", {}),
        spec.get("threshold"),
        path=spec.get("path", "best"),
        distribution_id=spec.get("distribution_id", "weibull"),
        population_method=spec.get("population_method", "moments"),
        unit=spec.get("unit", ""),
        measurement_unit=spec.get("measurement_unit", ""),
        y0=spec.get("y0"),
        leave_out=spec.get("leave_out"),
    )
    _remember_live(doc.id, cache_id)
    return degradation_fit.get_live(cache_id)


# ---- Tracked items ----------------------------------------------------------

def _clean_measurements(measurements) -> list[dict]:
    """Validate and normalise ``[{t, y}, …]``: numeric, sorted by t, exact-t
    duplicates collapsed (last value wins)."""
    cleaned: dict[float, float] = {}
    for m in measurements or []:
        try:
            t = float(m["t"])
            y = float(m["y"])
        except (KeyError, TypeError, ValueError):
            raise FitError("Each measurement needs numeric 't' (time) and 'y' (value).")
        if not (t >= 0):
            raise FitError("Measurement times must be non-negative numbers.")
        cleaned[t] = y
    if not cleaned:
        raise FitError("At least one measurement is required.")
    return [{"t": t, "y": cleaned[t]} for t in sorted(cleaned)]


PROCESS_NO_TRACKING = ("Tracked items need a path model: a wear process gives the whole population's time to "
                       "the limit, not each item's own path. Fit a path model to the same readings to track "
                       "items, or use this one in an RBD wear block with an item's measured wear.")


def _tracking_allowed(doc) -> None:
    if degradation_fit.is_process(doc.results or {}):
        raise FitError(PROCESS_NO_TRACKING)


def create_item(db, model_id: str, name: str, measurements, owner_id: str,
                meta: dict | None = None, fleet_id: str | None = None) -> TrackedItem:
    doc = get_model(db, model_id, owner_id)
    if doc is None:
        raise ModelNotFound(model_id)
    _tracking_allowed(doc)
    if not (name or "").strip():
        raise FitError("The item needs a name.")

    item = TrackedItem(
        id=uuid.uuid4().hex,
        model_id=model_id,
        fleet_id=fleet_id,
        name=name.strip(),
        owner_id=owner_id,
        meta=meta or {},
        measurements=_clean_measurements(measurements),
    )
    item.prediction = _predict(db, model_id, owner_id, item.measurements)
    db.tracked_items.insert_one(to_doc(item))
    return item


def untracked_units(db, doc: DegradationModelDoc, fleet_id: str, owner_id: str) -> list[dict]:
    """The items the model was fitted to that the fleet doesn't track yet, by name: ``[{name, measurements}]``."""
    _tracking_allowed(doc)
    held = {it.name for it in list_items(db, doc.id, owner_id, fleet_id=fleet_id)}
    return [
        {"name": str(u["id"]), "measurements": [{"t": t, "y": y} for t, y in zip(u["scatter"]["x"], u["scatter"]["y"])]}
        for u in (doc.results or {}).get("units") or [] if str(u.get("id")) not in held
    ]


def list_items(db, model_id: str, owner_id: str | list[str], hidden=frozenset(),
               fleet_id: str | None = None) -> list[TrackedItem]:
    """The owner's items on this model, plus sample items, minus hidden ones."""
    query = {"model_id": model_id, "owner_id": {"$in": access.owner_in(owner_id)}}
    if fleet_id is not None:
        query["fleet_id"] = fleet_id
    return [
        from_doc(TrackedItem, d)
        for d in db.tracked_items.find(query).sort("created_at", -1)
        if d["_id"] not in hidden
    ]


def items_by_model(db, models, read_owners, hidden=frozenset()) -> dict[str, list[TrackedItem]]:
    """``{model_id: items}`` for every model in one query: each model's items as
    :func:`list_items` reads them (the reader's owners plus the model's owner,
    newest first, minus hidden ones), only the fields a list needs (no readings)."""
    owners_of = {m.id: set(access.owner_in([*read_owners, m.owner_id])) for m in models}
    out: dict[str, list[TrackedItem]] = {m.id: [] for m in models}
    if not models:
        return out
    every = sorted(set().union(*owners_of.values()))
    for d in db.tracked_items.find(
        {"model_id": {"$in": list(out)}, "owner_id": {"$in": every}},
        {"measurements": 0},
    ).sort("created_at", -1):
        if d["_id"] in hidden or d.get("owner_id") not in owners_of.get(d.get("model_id"), ()):
            continue
        out[d["model_id"]].append(from_doc(TrackedItem, d))
    return out


def get_item(db, model_id: str, item_id: str, owner_id: str) -> TrackedItem | None:
    return from_doc(
        TrackedItem,
        db.tracked_items.find_one(
            {"_id": item_id, "model_id": model_id, "owner_id": {"$in": access.owner_in(owner_id)}}
        ),
    )


def append_measurement(db, model_id: str, item_id: str, t, y, owner_id: str) -> TrackedItem:
    item = get_item(db, model_id, item_id, owner_id)
    if item is None or item.owner_id != owner_id:
        raise ItemNotFound(item_id)  # unknown, not owned, or read-only sample
    try:
        t = float(t)
        y = float(y)
    except (TypeError, ValueError):
        raise FitError("Measurement needs numeric 't' (time) and 'y' (value).")
    last_t = item.measurements[-1]["t"] if item.measurements else -1.0
    if t <= last_t:
        raise FitError(f"Measurement time must be after the last one ({last_t:g}).")

    item.measurements = [*item.measurements, {"t": t, "y": y}]
    item.prediction = _predict(db, model_id, owner_id, item.measurements)
    item.updated_at = _now()
    db.tracked_items.update_one(
        {"_id": item_id, "owner_id": owner_id},
        {"$set": {
            "measurements": item.measurements,
            "prediction": item.prediction,
            "updated_at": item.updated_at,
        }},
    )
    return item


def delete_item(db, model_id: str, item_id: str, owner_id: str) -> None:
    result = db.tracked_items.delete_one(
        {"_id": item_id, "model_id": model_id, "owner_id": owner_id}
    )
    if result.deleted_count == 0:
        raise ItemNotFound(item_id)


def refresh_prediction(db, model_id: str, item: TrackedItem, owner_id: str) -> TrackedItem:
    """Recompute and persist a missing/error prediction (used on item reads)."""
    item.prediction = _predict(db, model_id, owner_id, item.measurements)
    db.tracked_items.update_one(
        {"_id": item.id}, {"$set": {"prediction": item.prediction}}
    )
    return item


def _predict(db, model_id: str, owner_id: str, measurements: list[dict],
             alpha_ci: float = degradation_fit.LIFE_ALPHA_CI) -> dict:
    """Compute the prediction blob; fit problems become method="error" blobs so
    a measurement append never fails."""
    try:
        live = get_live_model(db, model_id, owner_id)
    except (ModelNotFound, FitError) as exc:
        return {
            "predicted_at": _now().isoformat(),
            "n_measurements": len(measurements),
            "method": "error",
            "detail": client_message(exc),
        }
    t = [m["t"] for m in measurements]
    y = [m["y"] for m in measurements]
    return degradation_fit.predict_item(live, t, y, alpha_ci=alpha_ci)


def at_life_level(db, item: TrackedItem, owner_id) -> dict | None:
    """An item's prediction at the life-bound level (degradation.LIFE_ALPHA_CI), for a
    read: one stored before that level (a 95% interval) is worked out again, view-only
    (the stored prediction is unchanged); anything else is as stored."""
    pred = item.prediction
    if not pred or pred.get("method") != "bayesian" \
            or abs(float(pred.get("alpha_ci") or 0) - degradation_fit.LIFE_ALPHA_CI) < 1e-9:
        return pred
    again = _predict(db, item.model_id, owner_id, item.measurements)
    return again if again.get("method") == "bayesian" else pred


def predict_item_at(db, model_id: str, item_id: str, confidence: float,
                    owner_id: str | list[str]) -> dict:
    """Recompute one item's crossing prediction at ``confidence`` (view-only —
    the stored prediction is unchanged). Raises ``ItemNotFound`` for an unknown
    item; ``FitError`` for a bad confidence."""
    try:
        confidence = float(confidence)
    except (TypeError, ValueError):
        raise FitError("Confidence must be a number.")
    if not 0.0 < confidence < 1.0:
        raise FitError("Confidence must be between 0 and 1 (exclusive).")
    item = get_item(db, model_id, item_id, owner_id)
    if item is None:
        raise ItemNotFound(item_id)
    return _predict(db, model_id, owner_id, item.measurements, alpha_ci=1.0 - confidence)


# ---- Tracked fleets ----------------------------------------------------------
#
# Named groups of tracked items against one model. Legacy items created
# before fleets existed carry no fleet_id; ``adopt_orphan_items`` folds them
# into an auto-created fleet per (owner, model) the first time fleets are
# listed, so nothing is ever stranded.

def create_tracked_fleet(db, name: str, model_id: str, owner_id: str) -> "TrackedFleet":
    from backend.schema import TrackedFleet

    if not (name or "").strip():
        raise FitError("The fleet needs a name.")
    doc = get_model(db, model_id, owner_id)
    if doc is None:
        raise ModelNotFound(model_id)
    _tracking_allowed(doc)
    fleet = TrackedFleet(id=uuid.uuid4().hex, name=name.strip(),
                         owner_id=owner_id, model_id=model_id)
    db.tracked_fleets.insert_one(to_doc(fleet))
    return fleet


def adopt_orphan_items(db, owner_id: str) -> None:
    """Fold pre-fleet items into an auto-created fleet per (owner, model)."""
    orphans = list(db.tracked_items.find({
        "owner_id": owner_id,
        "$or": [{"fleet_id": None}, {"fleet_id": {"$exists": False}}],
    }))
    if not orphans:
        return
    from backend.schema import TrackedFleet

    for model_id in {o["model_id"] for o in orphans}:
        model = get_model(db, model_id, owner_id)
        existing = db.tracked_fleets.find_one({"owner_id": owner_id, "model_id": model_id})
        if existing is None:
            fleet = TrackedFleet(
                id=uuid.uuid4().hex,
                name=f"{model.name} — fleet" if model else "Tracked fleet",
                owner_id=owner_id, model_id=model_id,
            )
            db.tracked_fleets.insert_one(to_doc(fleet))
            fid = fleet.id
        else:
            fid = existing["_id"]
        db.tracked_items.update_many(
            {"owner_id": owner_id, "model_id": model_id,
             "$or": [{"fleet_id": None}, {"fleet_id": {"$exists": False}}]},
            {"$set": {"fleet_id": fid}},
        )


def list_tracked_fleets(db, owner_id, hidden=frozenset()) -> list:
    from backend.schema import TrackedFleet

    return [
        from_doc(TrackedFleet, d)
        for d in db.tracked_fleets.find(
            {"owner_id": {"$in": access.owner_in(owner_id)}}
        ).sort("created_at", -1)
        if d["_id"] not in hidden
    ]


def get_tracked_fleet(db, fleet_id: str, owner_id=None):
    from backend.schema import TrackedFleet

    query = {"_id": fleet_id}
    if owner_id is not None:
        query["owner_id"] = {"$in": access.owner_in(owner_id)}
    return from_doc(TrackedFleet, db.tracked_fleets.find_one(query))


def rename_tracked_fleet(db, fleet_id: str, name: str, owner_id: str):
    fleet = get_tracked_fleet(db, fleet_id, owner_id)
    if fleet is None or fleet.owner_id != owner_id:
        raise ModelNotFound(fleet_id)
    fleet.name = name
    fleet.updated_at = _now()
    db.tracked_fleets.update_one(
        {"_id": fleet_id, "owner_id": owner_id},
        {"$set": {"name": name, "updated_at": fleet.updated_at}},
    )
    return fleet


def delete_tracked_fleet(db, fleet_id: str, owner_id: str) -> None:
    result = db.tracked_fleets.delete_one({"_id": fleet_id, "owner_id": owner_id})
    if result.deleted_count == 0:
        raise ModelNotFound(fleet_id)
    db.tracked_items.delete_many({"fleet_id": fleet_id, "owner_id": owner_id})


def health_of(prediction: dict | None) -> str:
    """One item's health bucket — mirrors the frontend badge thresholds."""
    if not prediction or prediction.get("method") == "error":
        return "monitoring"
    if (prediction.get("prob_never_fails") or 0) > 0.5:
        return "monitoring"
    p = prediction.get("prob_failed")
    if p is None:
        return "monitoring"
    if p >= 0.5:
        return "replace"
    if p >= 0.05:
        return "plan"
    return "healthy"


def tracking_rollup(items) -> dict:
    """Fleet-health summary for a set of tracked items."""
    rollup = {"healthy": 0, "plan": 0, "replace": 0, "monitoring": 0}
    next_crossing = None
    for it in items:
        rollup[health_of(it.prediction)] += 1
        ft = (it.prediction or {}).get("failure_time")
        if ft is not None and (next_crossing is None or ft < next_crossing):
            next_crossing = ft
    return {**rollup, "next_crossing": next_crossing}


def list_fleet_items(db, fleet, owner_id, hidden=frozenset()) -> list[TrackedItem]:
    return list_items(db, fleet.model_id, owner_id, hidden, fleet_id=fleet.id)
