"""The import events' projectors (rehearsal.py says what the events are)."""

from __future__ import annotations

from backend.maintenance.store import GraphStore


def _import_applied(s: GraphStore, org: str, p: dict) -> None:
    """The events a sheet came to, in order, and a node that says what came in."""
    from backend.maintenance.projectors.registry import PROJECTORS as every

    for e in p["events"]:
        every[e["type"]](s, org, e["payload"])
    s.put_node(org, p["id"], "Import", {"kind": p["kind"], "profile": p.get("profile"), "rows": p["rows"],
                                        "on": p["on"], "counts": p.get("counts") or {}, "events": len(p["events"])})


def _external_id_set(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"external_id": p["external_id"]})


PROJECTORS = {"import.applied": _import_applied, "external_id.set": _external_id_set}


def brief(events: list[dict]) -> list[dict]:
    """A log's events for reading: a sheet's says how many it holds, not all of them."""
    return [{**e, "payload": {**e["payload"], "events": len(e["payload"]["events"])}}
            if e["type"] == "import.applied" else e for e in events]


def external_of(p: dict) -> dict:
    """The id another system knows it by, on a create event that carries one (older events
    have none, and give the same node as before)."""
    return {"external_id": p["external_id"]} if p.get("external_id") else {}
