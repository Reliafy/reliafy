"""The import events' projectors (rehearsal.py and orders.py say what the events are)."""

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


def _work_order_imported(s: GraphStore, org: str, p: dict) -> None:
    """Work done and closed before it was here. Its tasks (none), and the position's, stay as they are."""
    s.put_node(org, p["id"], "WorkOrder", {
        "number": p["number"], "title": p["title"], "type": p["type"], "status": "closed", "opened": p["opened"],
        "due": None, "closed": p["closed"], "notes": "", "note_history": [], "close_notes": p.get("notes", ""),
        "instructions": "", "checklist": [], "status_history": [{"status": "open", "on": p["opened"]}],
        "imported": True, **external_of(p)})
    s.put_edge(org, "ON", p["id"], p.get("position_id") or p["subject"]["id"])
    fitted = p.get("fitted")
    if fitted:
        # past_work: no task counts its schedule from it (restart.py, plan_dates.py).
        s.put_node(org, fitted["fitment_id"], "Fitment", {"from": p["closed"], "to": None, "end_reason": None,
                                                         "failure_mode_id": None, "past_work": True})
        s.put_edge(org, "IN", fitted["item_id"], fitted["fitment_id"])
        s.put_edge(org, "AT", fitted["fitment_id"], p["position_id"])
    failed = p.get("failed")
    if failed:
        s.patch_node(org, failed["fitment_id"], {"end_reason": "failure", "failure_mode_id": failed["failure_mode_id"]})
    action = p.get("action")
    if action:
        s.put_node(org, action["id"], "Action", {"kind": action["kind"], "finding": None, "notes": "",
                                                 "on": p["closed"]})
        s.put_edge(org, "INCLUDES", p["id"], action["id"])
        for key, edge in (("failure_mode_id", "FOUND"), ("ends", "ENDS"), ("starts", "STARTS"), ("on_fitment", "ON")):
            if action.get(key):
                s.put_edge(org, edge, action["id"], action[key])
    for key, label, props in (("labour", "Labour", {"who": "", "rate": None, "on": p["closed"], "note": ""}),
                              ("cost", "Cost", {"description": "Total cost in the other system"})):
        entry = p.get(key)
        if entry:
            s.put_node(org, entry["id"], label, {**props, **{k: v for k, v in entry.items() if k != "id"},
                                                 "removed": False})
            s.put_edge(org, "OF", entry["id"], p["id"])


PROJECTORS = {"import.applied": _import_applied, "external_id.set": _external_id_set,
              "work_order.imported": _work_order_imported}


def brief(events: list[dict]) -> list[dict]:
    """A log's events for reading: a sheet's, or an issued draft's, says how many it holds, not all of them."""
    return [{**e, "payload": {**e["payload"], "events": len(e["payload"]["events"])}}
            if e["type"] in ("import.applied", "plan_draft.issued") else e for e in events]


def external_of(p: dict) -> dict:
    """The id another system knows it by, on a create event that carries one (older events
    have none, and give the same node as before)."""
    return {"external_id": p["external_id"]} if p.get("external_id") else {}
