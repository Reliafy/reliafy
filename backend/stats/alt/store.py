"""The live accelerated-life models: one bounded in-memory store of fitted SurPyval objects, and their
serialised form for persistence."""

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


def serialize_live(cache_id: str) -> dict | None:
    """Serialise a stored ALT model for persistence; ``None`` if unavailable."""
    m = _STORE.get(cache_id)
    if m is None or not hasattr(m, "to_dict"):
        return None
    try:
        return {"model": m.to_dict()}
    except Exception:  # noqa: BLE001 - never block a save on serialisation
        left_out("alt.serialize_live")
        return None


def restore_live(serialized: dict) -> str:
    """Rehydrate a serialised ALT model into the store; returns a cache id."""
    import surpyval

    return store_live(surpyval.from_dict(serialized["model"]))
