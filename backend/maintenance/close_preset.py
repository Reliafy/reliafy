"""What closing a job most likely records: where its close form starts.

A replacement ends the fitted item's life and starts a new item's, so it's offered first only where the
job's task says the item is replaced: its RCM decision is to replace at an age, or its recorded effect is as
new. An overhaul that takes away part of the item's age, servicing work, a change of oil, a task with no kind
and a job with no task all start at work done with nothing replaced; a check starts at checked and found all
right. A breakdown starts at nothing: what was done after one varies too much to guess. It's a starting point
only: whoever closes the job picks what was really done, and a job already closed keeps what it recorded.

One answer for the page, the API and a device that closes a job later: ``closes_as`` on the work order, on each
of a work package's lines and on the close's preview, as an action the close takes ({kind, finding?,
position_id?}), or None where nothing is assumed.
"""
from __future__ import annotations

import re
from typing import Any

from backend.maintenance import restoration as _restoration
from backend.maintenance.core.terms import OPEN_STATUSES

CHECKS = ("on_condition", "failure_finding")
# What the item holds rather than what it is: "Change the oil", "Gearbox oil change", "Replace coolant". Replacing
# it doesn't replace the item, unless the task's recorded effect says it leaves the item as new.
_FLUID = re.compile(r"\b(oils?|grease|lubricants?|coolants?|antifreeze|(hydraulic |brake )?fluids?)"
                    r"(\s+(change|changeout|change-out|replacement|renewal|top-up))?\s*(\(.*\))?[.!]?$", re.I)


def replaces(m: Any, task: dict) -> bool:
    """Whether doing the task means the item is replaced: a replace-at-age decision that leaves it as new."""
    from backend.maintenance.rbd_tree_plan import task_kind

    if task_kind(m, task) != "fixed_interval" or task.get("support"):
        return False
    said = _restoration.effective(task, m._task_modes(task["id"]))
    if said["restoration"] is not None:
        return False
    recorded = any((r or {}).get("kind") == "as_new" for r in (task.get("restoration"), *(task.get("restorations") or {}).values()))
    return recorded or not _FLUID.search(str(task.get("name") or "").strip())


def _is_check(m: Any, task: dict, reads: set) -> bool:
    from backend.maintenance.rbd_tree_plan import task_kind

    kind = task_kind(m, task)
    return kind in CHECKS or (kind is None and task["id"] in reads)


def _reading_tasks(points: list[dict]) -> set:
    """The tasks whose work is taking a reading (a tool's point, or a trigger's)."""
    return {p["task_id"] for p in points or [] if p.get("task_id") and {"tool", "trigger"} & set(p.get("why") or [])}


def action_for(m: Any, task: dict | None, reads: set, at_position: bool) -> dict:
    """The action one task's work most likely is."""
    if task and _is_check(m, task, reads):
        return {"kind": "inspect", "finding": "ok"}
    if task and at_position and replaces(m, task):
        return {"kind": "replace"}
    return {"kind": "other"}


def with_preset(m: Any, wo: dict, tasks: list[dict]) -> dict:
    """``closes_as`` for a work order as it's read, and for each line of a work package's. Nothing once it's
    closed or cancelled: its actions say what was done."""
    if wo["status"] not in OPEN_STATUSES:
        return {}
    reads = _reading_tasks(wo.get("reading_points") or [])
    if wo.get("package"):
        by_id = {t["id"]: t for t in tasks}
        return {"closes_as": None, "lines": [
            {**line, "closes_as": action_for(m, by_id.get(line["task_id"]), reads, bool(line.get("position_id")))}
            for line in wo.get("lines") or []]}
    if wo.get("type") == "corrective":
        return {"closes_as": None}
    if wo.get("type") == "inspection" or (wo.get("subject") or {}).get("kind") == "location":
        return {"closes_as": {"kind": "inspect"}}
    out = action_for(m, tasks[0] if tasks else None, reads, bool(wo.get("can_replace")))
    if out["kind"] == "replace" and wo.get("suggested_position_id"):
        out["position_id"] = wo["suggested_position_id"]
    return {"closes_as": out}
