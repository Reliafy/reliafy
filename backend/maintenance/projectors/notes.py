"""Projectors: notes, patches and flags, fitments and placements, failure modes."""

from __future__ import annotations

from backend.maintenance.store import GraphStore
from backend.maintenance.core.limits import NOTE_HISTORY
from backend.maintenance.core.measurements import _renew_task
from backend.maintenance.core.signed import signature


# ---- notes: an item's or a work order's, replaced or added to -------------------
# Each change is kept in the node's note_history (date, how, text), so a note
# replaced by mistake can be read back. Events logged before 13 Oct 2026 carry
# no date on an edit: those versions have "on": None.

def _note_entry(history: list, on, change: str, text: str, at: str | None = None, by: dict | None = None) -> list:
    if change == "set" and not text and not history:
        return []
    entry = {"on": on, "change": change, "text": text} | ({"at": at} if at else {}) | (by or {})
    return (list(history) + [entry])[-NOTE_HISTORY:]


def _patch_noted(s: GraphStore, org: str, p: dict) -> None:
    """item.updated, work_order.updated: field changes; a new note is kept in the history."""
    _patch(s, org, p)
    if "notes" in p["changes"]:
        node = s.node(org, p["id"])
        s.patch_node(org, p["id"], {"note_history": _note_entry(node.get("note_history") or [], p.get("on"), "set",
                                                                p["changes"]["notes"], by=signature(p))})


def _note_appended(s: GraphStore, org: str, p: dict) -> None:
    """note.appended: a dated line added to the end of an item's or work order's notes."""
    node = s.node(org, p["id"])
    line = f"{p['on']}: {p['text']}"
    notes = node.get("notes") or ""
    s.patch_node(org, p["id"], {"notes": f"{notes}\n{line}" if notes else line,
                                "note_history": _note_entry(node.get("note_history") or [], p["on"], "appended",
                                                            p["text"], p.get("at"), signature(p))})


def _patch(s: GraphStore, org: str, p: dict) -> None:
    """item.updated, task.updated, work_order.updated, location.updated: plain field changes."""
    changes = {k: v for k, v in p["changes"].items() if k != "parent_id"}
    if changes:
        s.patch_node(org, p["id"], changes)
    if "parent_id" in p["changes"]:
        for parent in s.out(org, p["id"], "PART_OF"):
            s.delete_edge(org, "PART_OF", p["id"], parent["id"])
        if p["changes"]["parent_id"]:
            s.put_edge(org, "PART_OF", p["id"], p["changes"]["parent_id"])


def _flag(field: str):
    def project(s: GraphStore, org: str, p: dict) -> None:
        s.patch_node(org, p["id"], {field: True, f"{field}_on": p.get("on"), f"{field}_reason": p.get("reason", "")})
    return project


def _unflag(field: str):
    """The reverse of :func:`_flag`: a retired (or removed) node back in use. The
    day it came back is kept on the node; the log keeps both events."""
    def project(s: GraphStore, org: str, p: dict) -> None:
        s.patch_node(org, p["id"], {field: False, f"{field}_on": None, f"{field}_reason": "",
                                    "restored_on": p.get("on")})
    return project


def _interface_updated(s: GraphStore, org: str, p: dict) -> None:
    """interface.updated: a connection's fields, and the position that realises
    it (realised_by in changes: None takes it off)."""
    changes = {k: v for k, v in p["changes"].items() if k != "realised_by"}
    if changes:
        s.patch_node(org, p["id"], changes)
    if "realised_by" in p["changes"]:
        for via in s.out(org, p["id"], "REALISED_BY"):
            s.delete_edge(org, "REALISED_BY", p["id"], via["id"])
        if p["changes"]["realised_by"]:
            s.put_edge(org, "REALISED_BY", p["id"], p["changes"]["realised_by"])


def _coordinates_cleared(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["node_id"], {"coordinates": None})


def _part_supersession_cleared(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"superseded_by": None})
    s.delete_edge(org, "SUPERSEDED_BY", p["id"], p["by_id"])


def _parts_not_interchangeable(s: GraphStore, org: str, p: dict) -> None:
    s.delete_edge(org, "INTERCHANGEABLE", p["a"], p["b"])
    s.delete_edge(org, "INTERCHANGEABLE", p["b"], p["a"])


def _fitment_corrected(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {k: p[k] for k in ("from", "to", "from_precision", "to_precision") if k in p})


def _ended_by(p: dict, wo: dict | None = None) -> dict:
    """Who closed or cancelled a job, where the event says (who_did.py). A close put right (close_corrections.py)
    is still whoever's it was."""
    corrections = (wo or {}).get("corrections")
    first = corrections[-1]["was"] if p.get("corrects") and corrections else p
    return {f"closed_{k}": v for k, v in signature(first).items()}


def _work_order_cancelled(s: GraphStore, org: str, p: dict) -> None:
    # The reason is its own field: the notes (the diagnosis so far) stay as they were.
    wo = s.node(org, p["id"])
    history = list(wo.get("status_history") or []) + [{"status": "cancelled", "on": p["on"],
                                                       "note": p.get("reason", "")} | signature(p)]
    s.patch_node(org, p["id"], {"status": "cancelled", "closed": p["on"], "cancel_reason": p.get("reason", ""),
                                "status_history": history} | _ended_by(p))


def _item_placed(s: GraphStore, org: str, p: dict) -> None:
    for held in s.out(org, p["item_id"], "IN"):
        if held["label"] == "Placement" and held.get("to") is None:
            s.patch_node(org, held["id"], {"to": p["on"]})
    s.put_node(org, p["placement_id"], "Placement", {"from": p["on"], "to": None})
    s.put_edge(org, "IN", p["item_id"], p["placement_id"])
    s.put_edge(org, "AT", p["placement_id"], p["location_id"])


def _item_fitted(s: GraphStore, org: str, p: dict) -> None:
    # from_precision only when the start isn't an exact day (older events have none).
    s.put_node(org, p["fitment_id"], "Fitment", {"from": p["on"], "to": None, "end_reason": None,
                                                 "failure_mode_id": None}
               | ({"from_precision": p["from_precision"]} if p.get("from_precision") else {}))
    s.put_edge(org, "IN", p["item_id"], p["fitment_id"])
    s.put_edge(org, "AT", p["fitment_id"], p["position_id"])
    # A new item is a renewal: the position's tasks count from the day it went in.
    for task in s.inn(org, p["position_id"], "ON"):
        if task["label"] == "Task":
            _renew_task(s, org, task, p["on"], (p.get("task_readings") or {}).get(task["id"]))


def _item_removed(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["fitment_id"], {"to": p["on"], "end_reason": p["reason"],
                                        "failure_mode_id": p.get("failure_mode_id")}
                 | ({"to_precision": p["to_precision"]} if p.get("to_precision") else {}))


def _fitment_found_failed(s: GraphStore, org: str, p: dict) -> None:
    """An inspection found the fitted item failed (Nov 2026): it failed somewhere between
    the last good check (last_good; none known: since it went in) and the finding (on).
    The first finding on a fitment is what its life-data row goes by; a later one changes
    nothing."""
    f = s.node(org, p["fitment_id"])
    if f is None or f.get("found_failed"):
        return
    s.patch_node(org, p["fitment_id"], {"found_failed": {
        "on": p["on"], "last_good": p.get("last_good"), "action_id": p.get("action_id"),
        "work_order_id": p.get("work_order_id")}})


def _task_overdue_carried(s: GraphStore, org: str, p: dict) -> None:
    """A task already overdue when it went into a package (Nov 2026): it stays overdue
    from its own due date until it's next done (last_done moves on), whatever the
    package's visits say."""
    if s.node(org, p["task_id"]) is None:
        return
    s.patch_node(org, p["task_id"], {"carried_overdue": {
        "due": p["due"], "last_done": p.get("last_done"), "package_id": p["id"], "on": p["on"]}})


def _fitment_added(s: GraphStore, org: str, p: dict) -> None:
    """A past fitment put into a position's history: in and out again, with no
    work order, and no effect on the tasks (they count from the current item)."""
    s.put_node(org, p["fitment_id"], "Fitment", {
        "from": p["from"], "to": p["to"], "end_reason": p["reason"], "failure_mode_id": p.get("failure_mode_id"),
        "past": True, "note": p.get("note", ""),
    } | {k: p[k] for k in ("from_precision", "to_precision") if p.get(k)})
    s.put_edge(org, "IN", p["item_id"], p["fitment_id"])
    s.put_edge(org, "AT", p["fitment_id"], p["position_id"])


def _failure_mode_added(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "FailureMode", {
        "text": p["text"], "function": p.get("function", ""), "failure": p.get("failure", ""),
        "consequence": p.get("consequence"), "outcome": p.get("outcome"),
    } | ({"ad_hoc": True} if p.get("ad_hoc") else {}))
    s.put_edge(org, "CAN_FAIL_AS", p["position_id"], p["id"])


def _failure_mode_merged(s: GraphStore, org: str, p: dict) -> None:
    """A mode folded into another on the same position: the failures recorded
    against it, the findings and the tasks that mitigate it all move across."""
    old, into = p["id"], p["into_id"]
    for position in s.inn(org, old, "CAN_FAIL_AS"):
        for f in s.inn(org, position["id"], "AT"):
            if f["label"] == "Fitment" and f.get("failure_mode_id") == old:
                s.patch_node(org, f["id"], {"failure_mode_id": into})
    for edge in ("FOUND", "MITIGATES"):
        for src in s.inn(org, old, edge):
            s.delete_edge(org, edge, src["id"], old)
            s.put_edge(org, edge, src["id"], into)
    s.patch_node(org, old, {"merged_into": into, "merged_on": p.get("on")})
