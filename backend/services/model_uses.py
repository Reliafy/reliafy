"""Where a saved model is used (the model page's "Used in", ANA-RET-01 and NEW-J16, Dec 2026):
the RBDs whose blocks link it, the fleet forecasts run against it, the saved analyses worked out on
it and, for Reliafy Maintenance users, the positions it's assigned to. Everything is found by the
model's id, so a renamed model keeps its uses. Only what the reader can open is listed."""

from __future__ import annotations

from backend.services import access

_REFERENCE_KEYS = ("modelId", "model_id")


def _links(value, model_id: str) -> bool:
    """Whether ``value`` (a block's data, any depth: its life, repair, spare and maintenance models)
    links the model by id."""
    if isinstance(value, dict):
        if any(value.get(k) == model_id for k in _REFERENCE_KEYS):
            return True
        return any(_links(v, model_id) for v in value.values())
    if isinstance(value, list):
        return any(_links(v, model_id) for v in value)
    return False


def _query(owners, hidden):
    q = {"owner_id": {"$in": access.owner_in(owners)}}
    if hidden:
        q["_id"] = {"$nin": sorted(hidden)}
    return q


def model_uses(db, model_id: str, owners, hidden=frozenset(), positions=None) -> dict:
    """``{"rbds": [{id, name, blocks: [label…]}], "fleets": [{id, name}], "analyses": [{id, name,
    kind}], "positions": [{id, name, top, top_id}] | None}``, each list by name. ``positions``: the
    Maintenance positions' uses (``position_models.model_uses`` rows), or None when the reader has
    no Reliafy Maintenance."""
    rbds = []
    for doc in db.rbds.find(_query(owners, hidden), {"name": 1, "graph.nodes": 1}):
        blocks = [str((n.get("data") or {}).get("label") or "Block")
                  for n in ((doc.get("graph") or {}).get("nodes") or [])
                  if isinstance(n, dict) and _links(n.get("data"), model_id)]
        if blocks:
            rbds.append({"id": doc["_id"], "name": doc.get("name") or "Untitled", "blocks": blocks})
    fleets = [{"id": d["_id"], "name": d.get("name") or "Untitled"}
              for d in db.fleets.find({**_query(owners, hidden), "model_id": model_id}, {"name": 1})]
    analyses = [{"id": d["_id"], "name": d.get("name") or "Untitled", "kind": d.get("kind")}
                for d in db.strategy_analyses.find({**_query(owners, hidden), "inputs.model_id": model_id},
                                                   {"name": 1, "kind": 1})]
    out = {
        "rbds": sorted(rbds, key=lambda r: r["name"].lower()),
        "fleets": sorted(fleets, key=lambda r: r["name"].lower()),
        "analyses": sorted(analyses, key=lambda r: r["name"].lower()),
        "positions": None,
    }
    if positions is not None:
        seen = {}
        for u in positions:
            if u.get("model_id") == model_id and u.get("position_id") not in seen:
                seen[u["position_id"]] = {"id": u["position_id"], "name": u.get("position_name") or "",
                                          "top": u.get("top_name") or "", "top_id": u.get("top_id")}
        out["positions"] = sorted(seen.values(), key=lambda r: (r["top"].lower(), r["name"].lower()))
    return out
