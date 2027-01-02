"""Projectors: work packages and the work orders they raise."""

from __future__ import annotations

from backend.maintenance.checklist_answers import ask_steps
from backend.maintenance.core.signed import signature
from backend.maintenance.store import GraphStore
from backend.maintenance.projectors.notes import _note_entry, _patch
from backend.maintenance.projectors.tasks import _subject_id


# ---- work packages: tasks done on one visit, on one work order (since Nov 2026) --------
# A work package bundles tasks done together on one visit ("Lagoon weekly check",
# every Saturday), on a position or a location: WorkPackage PLANNED_FOR Position,
# PLANNED_AT Location, BUNDLES each Task. A layer is a package on another
# (WorkPackage LAYERED_ON WorkPackage): it visits on some of its parent's visits
# (the first Saturday of the month) and its tasks go on the same work order. The
# work order a package raises is RAISED_FROM it (its top package) and FOR each
# task on it, so closing it renews them with the unchanged work_order.closed. Its
# checklist stays one flat list (work_order.check by index): a line per task (with
# task_id, and position_id when it's on a position), each followed by the task's
# own steps (step: true). Nothing about visits is projected: the next visit and
# lateness are worked out on read.

def _package_created(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "WorkPackage", {
        "name": p["name"], "timing": p["timing"], "every": p["every"], "unit": p["unit"],
        "pattern": p.get("pattern"), "anchor": p["anchor"], "tolerance": p.get("tolerance"),
        "trade": p.get("trade", ""), "notes": p.get("notes", ""), "created": p["on"],
        "members": [dict(t) for t in p.get("tasks") or []], "paused": False, "retired": False,
    } | ({"season": p["season"]} if p.get("season") else {})
        # By operating hours (Nov 2026): the counter it goes by and the reading it counts from.
        | ({"hours": dict(p["hours"])} if p.get("hours") else {}))
    if p.get("parent_id"):
        s.put_edge(org, "LAYERED_ON", p["id"], p["parent_id"])
    elif p.get("position_id"):
        s.put_edge(org, "PLANNED_FOR", p["id"], p["position_id"])
    else:
        s.put_edge(org, "PLANNED_AT", p["id"], p["subject"]["id"])
    for t in p.get("tasks") or []:
        s.put_edge(org, "BUNDLES", p["id"], t["task_id"])


#: What sets a package's visits: a change to any of it starts them again from that day.
TIMING = {"timing", "every", "unit", "pattern", "anchor", "hours", "season"}


def _package_updated(s: GraphStore, org: str, p: dict) -> None:
    """Plain field changes; timing_changed: the day its visits were last set again; windows: the window
    (tolerance) and season it had, until the day either changed, so a visit is judged by those it had."""
    pkg = s.node(org, p["id"])
    if p.get("on") and any(p["changes"].get(k, pkg.get(k)) != pkg.get(k) for k in ("tolerance", "season")):
        s.patch_node(org, p["id"], {"windows": [*(pkg.get("windows") or []), {
            "until": p["on"], "tolerance": pkg.get("tolerance"), "season": pkg.get("season")}]})
    _patch(s, org, p)
    if p.get("on") and TIMING & set(p["changes"]):
        s.patch_node(org, p["id"], {"timing_changed": p["on"]})


def _package_task_added(s: GraphStore, org: str, p: dict) -> None:
    pkg = s.node(org, p["id"])
    member = {k: p[k] for k in ("task_id", "visit_rule", "every_nth", "suppresses") if k in p}
    members = [m for m in pkg.get("members") or [] if m["task_id"] != p["task_id"]] + [member]
    # joined: when a task went in after the package was made (visits before then aren't owed for it).
    s.patch_node(org, p["id"], {"members": members, "joined": {**(pkg.get("joined") or {}), p["task_id"]: p.get("on")}})
    s.put_edge(org, "BUNDLES", p["id"], p["task_id"])


def _package_task_removed(s: GraphStore, org: str, p: dict) -> None:
    pkg = s.node(org, p["id"])
    s.patch_node(org, p["id"], {"members": [m for m in pkg.get("members") or [] if m["task_id"] != p["task_id"]]})
    s.delete_edge(org, "BUNDLES", p["id"], p["task_id"])


def _package_paused(s: GraphStore, org: str, p: dict) -> None:
    """A package paused: why, by whom and until when (no until: open-ended). It comes back
    by itself on that date, worked out on read; each pause is kept in pauses."""
    pkg = s.node(org, p["id"])
    entry = {"on": p.get("on"), "until": p.get("until"), "reason": p.get("reason", ""),
             "full_visit": p.get("full_visit", True), "by": p.get("by")}
    s.patch_node(org, p["id"], {"paused": True, "paused_on": p.get("on"), "paused_reason": p.get("reason", ""),
                                "paused_until": p.get("until"), "paused_by": p.get("by"),
                                "pauses": list(pkg.get("pauses") or []) + [entry]})


def _package_resumed(s: GraphStore, org: str, p: dict) -> None:
    """Resumed by hand (or a pause past its date acknowledged): the last pause ends then,
    and full_visit, when given, changes what its first visit back carries."""
    pkg = s.node(org, p["id"])
    pauses = [dict(x) for x in pkg.get("pauses") or []]
    if pauses and not pauses[-1].get("ended"):
        pauses[-1]["ended"] = p.get("on")
        if "full_visit" in p:
            pauses[-1]["full_visit"] = p["full_visit"]
    s.patch_node(org, p["id"], {"paused": False, "paused_on": None, "paused_reason": "", "paused_until": None,
                                "paused_by": None, "resumed_on": p.get("on"), "pauses": pauses})


def _out_of_service(s: GraphStore, org: str, p: dict) -> None:
    """A position or an item out of service from a date, until one (or open-ended), and why:
    its tasks aren't due or raised meanwhile. The history is kept in service_history."""
    node = s.node(org, p["id"])
    entry = {"from": p["from"], "until": p.get("until"), "reason": p.get("reason", ""), "on": p.get("on"),
             "by": p.get("by")}
    s.patch_node(org, p["id"], {"out_of_service": entry,
                                "service_history": list(node.get("service_history") or []) + [entry]})


def _back_in_service(s: GraphStore, org: str, p: dict) -> None:
    node = s.node(org, p["id"])
    history = [dict(x) for x in node.get("service_history") or []]
    if history and not history[-1].get("ended"):
        history[-1]["ended"] = p.get("on")
    s.patch_node(org, p["id"], {"out_of_service": None, "service_history": history})


def _package_lines(s: GraphStore, org: str, lines: list[dict]) -> list[dict]:
    """A package work order's checklist lines for ``lines`` (one per task): the
    task's line, then its own steps, each with what it asks (checklist_answers.py)."""
    out = []
    for line in lines:
        out.append({"text": line["name"], "done": False, "task_id": line["task_id"]}
                   | ({"position_id": line["position_id"]} if line.get("position_id") else {}))
        out += [{"text": t, "done": False, "task_id": line["task_id"], "step": True}
                for t in line.get("checklist") or []]
    return ask_steps(s, org, out)


def _line_record(line: dict) -> dict:
    """What a work order keeps of a line (its checklist is in the checklist)."""
    return {k: v for k, v in line.items() if k != "checklist"}


def _work_order_package_opened(s: GraphStore, org: str, p: dict) -> None:
    lines = p.get("lines") or []
    s.put_node(org, p["id"], "WorkOrder", {
        "number": p["number"], "title": p["title"], "type": p["type"], "status": "open",
        "opened": p["on"], "due": p.get("due"), "closed": None, "notes": p.get("notes", ""),
        "note_history": _note_entry([], p["on"], "set", p.get("notes", "")),
        "instructions": "", "checklist": _package_lines(s, org, lines),
        "status_history": [{"status": "open", "on": p["on"]}],
        "visit_on": p["visit_on"], "visit_number": p.get("visit_number"), "covers_to": p["visit_on"],
        "lines": [_line_record(line) for line in lines], "released": [],
    })
    if p.get("trade"):
        s.patch_node(org, p["id"], {"trade": p["trade"]})
    if p.get("visit_hours") is not None:
        s.patch_node(org, p["id"], {"visit_hours": p["visit_hours"]})
    s.put_edge(org, "ON", p["id"], _subject_id(p))
    s.put_edge(org, "RAISED_FROM", p["id"], p["package_id"])
    for line in lines:
        s.put_edge(org, "FOR", p["id"], line["task_id"])


def _work_order_package_lines_added(s: GraphStore, org: str, p: dict) -> None:
    """Tasks that came due on later visits while the package's work order was still
    open, added to it as lines (not a second work order)."""
    wo = s.node(org, p["id"])
    lines = p.get("lines") or []
    s.patch_node(org, p["id"], {
        "checklist": [dict(c) for c in wo.get("checklist") or []] + _package_lines(s, org, lines),
        "lines": list(wo.get("lines") or []) + [_line_record(line) for line in lines],
        "covers_to": max(wo.get("covers_to") or "", p["through"]),
    })
    for line in lines:
        s.put_edge(org, "FOR", p["id"], line["task_id"])


def _work_order_task_released(s: GraphStore, org: str, p: dict) -> None:
    """A task on a package's work order that wasn't done, taken off it at close: it
    isn't renewed, and it's owed from that visit until it's done."""
    wo = s.node(org, p["id"])
    s.delete_edge(org, "FOR", p["id"], p["task_id"])
    s.patch_node(org, p["id"], {"released": list(wo.get("released") or []) + [
        {"task_id": p["task_id"], "reason": p.get("reason", ""), "on": p["on"]}]})
    if s.node(org, p["task_id"]) is not None:
        s.patch_node(org, p["task_id"], {"owed_from": p["visit_on"]})


def _work_order_line_marked(s: GraphStore, org: str, p: dict) -> None:
    """A package work order's line marked during the visit, saved at once: done, not_done
    (with a reason), problem (done, with a finding to record at close) or todo (cleared).
    The mark replaces any earlier one; the line's tick follows it."""
    wo = s.node(org, p["id"])
    checklist = [dict(c) for c in wo.get("checklist") or []]
    for c in checklist:
        if c.get("task_id") == p["task_id"] and not c.get("step"):
            c["done"] = p["state"] in ("done", "problem")
            for k in ("mark", "done_by", "done_by_name", "done_on"):
                c.pop(k, None)
            if p["state"] in ("not_done", "problem"):
                c["mark"] = {"state": p["state"], "on": p.get("on"),
                             **({"reason": p["reason"]} if p.get("reason") else {}),
                             **({"finding": p["finding"]} if p.get("finding") else {}), **signature(p)}
            elif p["state"] == "done":
                c |= {f"done_{k}": v for k, v in (signature(p) | {"on": p.get("on")}).items() if signature(p)}
    s.patch_node(org, p["id"], {"checklist": checklist})
