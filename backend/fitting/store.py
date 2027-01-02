"""The store of live fitted models (in this process, shared through the database), and a model's
time unit.
"""

from __future__ import annotations

import json
import uuid
from collections import OrderedDict
from typing import Optional

import numpy as np

from backend.optional import noted
from backend import two_clocks
from backend.units import canonical_unit

from backend.fitting.common import ModelNotFound, logger


# In-memory store of fitted models so the calculator can re-evaluate the
# reliability functions at user-entered covariate values without re-fitting
# (the model handles its own encoding, including categoricals). Bounded so it
# can't grow without limit.
#
# An unsaved fit is also shared through MongoDB (``live_fits``) once it is
# bound to the account that fitted it (:func:`bind_owner`): with several
# worker processes the calculator's next request may reach another one, which
# rebuilds the fit from there (:func:`_shared_entry`), the same way a saved
# model is rebuilt from its ``serialized`` field. The shared copy expires after
# LIVE_FIT_HOURS; this store stays the cache in front of it.
_MODEL_STORE: "OrderedDict[str, dict]" = OrderedDict()
_MODEL_STORE_MAX = 64
LIVE_FIT_HOURS = 6
_LIVE_FITS = "live_fits"
# A shared copy over this is skipped (the fit stays in this process only):
# well inside MongoDB's 16 MB document limit.
_LIVE_FIT_MAX_BYTES = 8 * 1024 * 1024


def _store_model(model, grid: np.ndarray, fields: list, model_id: str | None = None) -> str:
    model_id = model_id or uuid.uuid4().hex
    _MODEL_STORE[model_id] = {"model": model, "grid": grid, "fields": fields}
    while len(_MODEL_STORE) > _MODEL_STORE_MAX:
        _MODEL_STORE.popitem(last=False)
    return model_id


def store_live(model, grid) -> str:
    """Keep a model built elsewhere (from parameters, say) live for the calculator; returns its cache id."""
    return _store_model(model, np.asarray(grid, dtype=float), [])


def bind_owner(model_id: str | None, owner: str) -> None:
    """Tie a stored model to the account that fitted it, so the calculator
    endpoints only serve it back to that account, and share it with the other
    worker processes (bound to the same account)."""
    entry = _MODEL_STORE.get(model_id) if model_id else None
    if entry is not None:
        entry["owner"] = owner
        _share(model_id, entry, owner)


def _share(model_id: str, entry: dict, owner: str) -> None:
    """Write an unsaved fit to ``live_fits`` so another worker can rebuild it.
    Best effort: a fit that can't be serialised (or a database that's down)
    stays in this process only, as before."""
    serialized = _serialize_entry(entry)
    if serialized is None:
        return
    doc = {"_id": model_id, "owner": owner, "serialized": serialized}
    residuals = _residuals_payload(entry)
    if residuals is not None:
        doc["residuals"] = residuals
    try:
        if len(json.dumps(doc, default=str)) > _LIVE_FIT_MAX_BYTES:
            return
        from datetime import datetime, timedelta, timezone

        from backend.db import get_db

        now = datetime.now(timezone.utc)
        doc.update(created_at=now, expires_at=now + timedelta(hours=LIVE_FIT_HOURS))
        get_db()[_LIVE_FITS].replace_one({"_id": model_id}, doc, upsert=True)
    except Exception:  # noqa: BLE001 - sharing is an optimisation; never fail a fit on it
        logger.warning("Couldn't share an unsaved fit with the other workers", exc_info=True)


def _residuals_payload(entry: dict) -> dict | None:
    """A regression fit's residual plots, worked out now: the model they come
    from (``diag``) keeps its data, which a serialised model doesn't."""
    diag = entry.get("diag")
    if diag is None:
        return None
    try:
        from backend import regression_diagnostics

        source = "model" if diag is getattr(entry.get("model"), "inner", entry.get("model")) else "cox"
        return json.loads(json.dumps(regression_diagnostics.residuals(diag, source), default=_json_default))
    except Exception:  # noqa: BLE001 - the plots are optional
        noted("fitting.store._residuals_payload")
        return None


def _json_default(o):
    if isinstance(o, np.generic):
        return o.item()
    if isinstance(o, np.ndarray):
        return o.tolist()
    return str(o)


def _shared_entry(model_id: str, owner: str) -> dict | None:
    """An unsaved fit another worker shared (:func:`_share`), rebuilt into this
    process's store under the same id; ``None`` if there's none for ``owner``."""
    try:
        from datetime import datetime, timezone

        from backend.db import get_db

        doc = get_db()[_LIVE_FITS].find_one({"_id": str(model_id), "owner": owner,
                                              "expires_at": {"$gt": datetime.now(timezone.utc)}})
    except Exception:  # noqa: BLE001 - no database: not found, as before
        logger.warning("Couldn't read the shared unsaved fits", exc_info=True)
        return None
    if not doc:
        return None
    try:
        restore_live(doc["serialized"], model_id=model_id)
    except Exception:  # noqa: BLE001 - a payload this SurPyval can't read: re-fit
        logger.warning("Couldn't rebuild a shared unsaved fit", exc_info=True)
        return None
    entry = _MODEL_STORE[model_id]
    entry["owner"] = owner
    if doc.get("residuals") is not None:
        entry["residuals"] = doc["residuals"]
    return entry


def _entry_for(model_id: str, owner: str | None) -> dict:
    """The stored model, or ModelNotFound. With ``owner`` given, an entry
    bound to someone else (or to no one) is treated as not found, and one
    missing here is looked for among the fits other workers shared."""
    entry = _MODEL_STORE.get(model_id)
    if entry is None and owner is not None and model_id:
        entry = _shared_entry(model_id, owner)
    if entry is None or (owner is not None and entry.get("owner") != owner):
        raise ModelNotFound(model_id)
    return entry


def _serialize_entry(entry: dict | None) -> dict | None:
    if not entry:
        return None
    model = entry.get("model")
    if model is None or not hasattr(model, "to_dict"):
        return None
    try:
        return {
            # BSON-safe per surpyval 0.15+; a two-clock model keeps its second clock's unit too.
            "model": two_clocks.to_dict(model) if two_clocks.is_model(model) else model.to_dict(),
            "grid": np.asarray(entry.get("grid"), dtype=float).tolist(),
            "fields": entry.get("fields") or [],
        }
    except Exception:  # noqa: BLE001 - never block a save on serialisation
        noted("fitting.store._serialize_entry")
        return None


def serialize_live(cache_id: str) -> dict | None:
    """Serialise a stored live model (surpyval ``to_dict``) plus its evaluation
    grid and covariate fields, so it can be persisted in Mongo and rehydrated
    without re-fitting from the dataset. Returns ``None`` when there's nothing
    serialisable (e.g. a per-demand result has no surpyval model). Never raises —
    a failed serialisation just falls back to refit-on-demand."""
    return _serialize_entry(_MODEL_STORE.get(cache_id))


def restore_live(serialized: dict, model_id: str | None = None) -> str:
    """Rehydrate a serialised model (from :func:`serialize_live`) into the live
    store; returns its cache id (a fresh one unless ``model_id`` is given).
    Raises on a bad payload — callers fall back to refit-on-demand."""
    import surpyval

    model = two_clocks.from_dict(serialized["model"]) if serialized["model"].get("second_unit") \
        else surpyval.from_dict(serialized["model"])
    grid = np.asarray(serialized.get("grid") or [], dtype=float)
    return _store_model(model, grid, serialized.get("fields") or [], model_id=model_id)


def surpyval_unit(unit) -> Optional[str]:
    """The time unit as it goes into SurPyval (``unit=`` on ``fit``,
    ``fit_from_df`` and ``from_params``) and is kept as ``model.unit``: the
    app's one spelling ("hours", "hrs" -> "Hours"), free text ("operating
    hours", "landings") as typed, and None when blank (SurPyval's "unknown";
    it refuses an empty label)."""
    return canonical_unit(unit) or None


def stamp_unit(model, unit) -> None:
    """Give a live model the app's unit where it has none: a model saved
    before the unit went into SurPyval (its ``to_dict`` has no ``unit``), or
    one built by a path that doesn't pass ``unit=``. Never overwrites a unit
    the model has, and never fails (the unit is a label)."""
    label = surpyval_unit(unit)
    if model is None or label is None:
        return
    target = vars(model).get("_model", model) if hasattr(model, "__dict__") else model  # a mixture's wrapper
    try:
        if getattr(target, "unit", None) is None:
            target.unit = label
    except Exception:  # noqa: BLE001 - a model that can't hold a unit keeps the app's
        noted("fitting.store.stamp_unit")
        pass


def model_unit(model, fallback=None) -> str:
    """A live model's unit in the app's spelling ("Hours"): SurPyval's
    ``model.unit``, else ``fallback`` (the unit the app was given), blank
    when neither has one."""
    held = getattr(model, "unit", None) if model is not None else None
    return canonical_unit(held if isinstance(held, str) and held.strip() else fallback)
