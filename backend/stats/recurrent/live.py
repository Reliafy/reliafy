"""The live-model store: fitted SurPyval recurrent models kept in memory by cache id.

Live SurPyval objects can't be pickled, so they're kept in one bounded in-memory store and
re-fitted on demand. Also says which family a live model is (minimal repair, imperfect repair,
proportional intensity) and serialises one for saving.
"""

from __future__ import annotations

import uuid
from collections import OrderedDict

from backend.optional import left_out

_STORE: "OrderedDict[str, object]" = OrderedDict()
_STORE_MAX = 64


def store_live(model) -> str:
    cache_id = uuid.uuid4().hex
    _STORE[cache_id] = model
    while len(_STORE) > _STORE_MAX:
        _STORE.popitem(last=False)
    return cache_id


def get_live(cache_id: str):
    return _STORE.get(cache_id)


def _is_renewal(model) -> bool:
    """An imperfect-repair (renewal / virtual-age) model (#65)."""
    return type(model).__name__ == "RenewalModel"


def _is_regression(model) -> bool:
    """A proportional-intensity model: its intensity needs covariates (#65)."""
    return getattr(model, "coeffs", None) is not None and hasattr(model, "feature_names")


def live_family(model) -> str:
    return "renewal" if _is_renewal(model) else "regression" if _is_regression(model) else "nhpp"


def serialize_live(cache_id: str) -> dict | None:
    """Serialise a stored live recurrent model so it can be persisted and
    rehydrated without re-fitting. ``None`` if there's nothing to serialise,
    or for an imperfect-repair model: its predictions start from each
    system's history, which a restored model doesn't carry, so it is re-fitted
    (quickly) instead."""
    m = _STORE.get(cache_id)
    if m is None or not hasattr(m, "to_dict") or _is_renewal(m):
        return None
    try:
        return {"model": m.to_dict()}
    except Exception:  # noqa: BLE001 - never block a save on serialisation
        left_out("recurrent.serialize_live")
        return None


def restore_live(serialized: dict) -> str:
    """Rehydrate a serialised recurrent model into the store; returns a cache id."""
    import surpyval

    return store_live(surpyval.from_dict(serialized["model"]))
