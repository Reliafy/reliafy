"""A task's line on a work order that hasn't started, taken off when the plan changes (Dec 2026).

A task retired, or made less often, can already be on an open work order: a package's visit with a
line for it, or a work order of its own. While nobody has started the work the line can come off,
with the reason kept. Once it has started it's left as it is: whoever is doing it decides at the
job.

This isn't ``work_order.task_released`` (a line not done at a visit, taken off at close): that task
is owed from the visit. One taken off here isn't owed: it's due by its own schedule again. Where the
plan still has it on that visit, that's the visit skipped for this one task: its next one is the visit
after (:meth:`JobLineOps.visit_missed_by`), and it's asked about as any skip is (task_impact.py).

New event (older logs replay unchanged): ``work_order.line_taken_off {id, task_id, name, reason, on,
by}``. It removes the task's line and its steps from the work order, and keeps who, when and why
under ``taken_off``. A work order that was only for that task is cancelled instead
(``work_order.cancelled``), with the same reason.
"""

from __future__ import annotations

from backend.maintenance.store import GraphStore
from backend.maintenance.core.errors import Invalid, work_management_on
from backend.maintenance.core.helpers import _text
from backend.maintenance.core.terms import OPEN_STATUSES


def _line_taken_off(s: GraphStore, org: str, p: dict) -> None:
    wo = s.node(org, p["id"])
    s.delete_edge(org, "FOR", p["id"], p["task_id"])
    s.patch_node(org, p["id"], {
        "checklist": [dict(c) for c in wo.get("checklist") or [] if c.get("task_id") != p["task_id"]],
        "lines": [dict(x) for x in wo.get("lines") or [] if x.get("task_id") != p["task_id"]],
        "taken_off": list(wo.get("taken_off") or []) + [
            {k: p.get(k) for k in ("task_id", "name", "reason", "on", "by")}]})


PROJECTORS = {"work_order.line_taken_off": _line_taken_off}


class JobLineOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: whether a work order has started, a
    task's line taken off one that hasn't, and the last work order that did a task."""

    def _job_started(self, wo: dict) -> str | None:
        """Why an open work order counts as started, in words ("it's in progress"), or None. Being
        assigned or planned for a day isn't a start."""
        if wo.get("status") == "in_progress":
            return "it's in progress"
        if wo.get("status") == "waiting":
            return "it's waiting for parts or access"
        marked = sum(1 for c in wo.get("checklist") or [] if c.get("done") or c.get("mark"))
        if marked:
            return f"{marked} line{'s are' if marked != 1 else ' is'} ticked"
        if self.s.out(self.org, wo["id"], "INCLUDES"):
            return "work is recorded on it"
        costs = self._wo_costs(wo["id"])
        for key, words in (("labour", "labour is recorded on it"), ("parts", "parts are recorded on it"),
                           ("other_costs", "a cost is recorded on it")):
            if costs[key]:
                return words
        if self._wo_readings_taken(wo["id"]):
            return "readings were taken at it"
        return None

    def _open_jobs_for(self, task_id: str) -> list[dict]:
        """The open work orders a task is on, the lowest number first (none with work orders off)."""
        if not work_management_on(self):
            return []
        return sorted((w for w in self.s.inn(self.org, task_id, "FOR")
                       if w["label"] == "WorkOrder" and w.get("status") in OPEN_STATUSES), key=lambda w: w["number"])

    def last_work(self, task_id: str) -> dict | None:
        """The last closed work order that did a task, and what it came to: {work_order: {id, number}, on,
        problem (its line was marked with one), tasks (how many it did), hours, cost}. The hours and cost are
        the whole work order's, None when none were recorded. None when no work order did it, or they're off."""
        if not work_management_on(self):
            return None
        task = self._get(task_id, "Task")
        done = {w["id"]: (w["closed"], w) for w in self.s.inn(self.org, task_id, "FOR")
                if w["label"] == "WorkOrder" and w.get("status") == "closed" and w.get("closed")}
        for credit in task.get("credits") or []:  # done as well, on a job raised for something else
            w = self.s.node(self.org, (credit.get("cause") or {}).get("work_order_id") or "", "WorkOrder")
            if w and w.get("status") == "closed":
                done[w["id"]] = (credit["on"], w)
        if not done:
            return None
        day, w = max(done.values(), key=lambda x: (x[0], x[1]["number"]))
        line = next((c for c in w.get("checklist") or [] if c.get("task_id") == task_id and not c.get("step")), None)
        came_to = self._wo_costs(w["id"])
        totals = came_to["totals"]
        priced = totals["total"] or came_to["parts"] or came_to["other_costs"]
        return {"work_order": {"id": w["id"], "number": w["number"]}, "on": day,
                "problem": bool(line and self._line_state(line) == "problem"),
                "tasks": sum(t["label"] == "Task" for t in self.s.out(self.org, w["id"], "FOR")) or 1,
                "hours": totals["hours"] or None, "cost": totals["total"] if priced else None,
                **({"private_rates": totals["private_rates"]} if totals.get("private_rates") else {})}

    def take_line_off(self, work_order_id: str, task_id: str, reason="") -> dict:
        """Take a task's line off an open work order that hasn't started: the plan changed, so it
        isn't wanted on this visit. A work order for that task alone is cancelled. Refused once the
        work has started (in progress or waiting, a line ticked, or labour, parts, costs or readings
        recorded), saying which. Returns {work_order: {id, number}, task: {id, name}, cancelled, skips (the day
        of the visit it's skipped on, or None: it stays due, or the plan hasn't got it on this one)}."""
        self._need_work_management()
        wo = self._open_wo(work_order_id)
        task = self._get(task_id, "Task")
        on = {t["id"] for t in self.s.out(self.org, wo["id"], "FOR")}
        if task["id"] not in on:
            raise Invalid(f"{task['name']} isn't on work order #{wo['number']}.")
        started = self._job_started(wo)
        if started:
            raise Invalid(f"Work order #{wo['number']} has started ({started}), so {task['name']} stays on it. "
                          "Whoever is doing it can mark the line not done.")
        reason = _text(reason, "reason") or "The plan changed"
        skips = self.visit_missed_by(task["id"], wo) if len(on) > 1 else None
        if len(on) == 1:
            self.cancel_work_order(wo["id"], reason)
        else:
            self._emit("work_order.line_taken_off", {"id": wo["id"], "task_id": task["id"], "name": task["name"],
                                                     "reason": reason, "on": self.today(), "by": self.actor})
        return {"work_order": {"id": wo["id"], "number": wo["number"]}, "task": {"id": task["id"], "name": task["name"]},
                "cancelled": len(on) == 1, "skips": skips}

    def visit_missed_by(self, task_id: str, wo: dict) -> str | None:
        """The day of the visit an open job was raised for, when the plan as it stands has the task on it:
        with its line off, that visit isn't held for the task and its next is the one after. None: the plan
        hasn't got it there (it's on every 2nd now, or out of the package), or no package raised the job."""
        root = next(iter(self.s.out(self.org, wo["id"], "RAISED_FROM")), None)
        entry = self._package_index().get(task_id)
        if root is None or root["label"] != "WorkPackage" or entry is None or entry["root"]["id"] != root["id"]:
            return None
        root, tree = entry["root"], self._package_tree(entry["root"], active_only=True)
        first, last = wo["visit_on"], wo.get("covers_to") or wo["visit_on"]
        later = [day for day in self._visits_since(root, first) if day <= last] if last > first else []
        for day in (first, *later):
            number = wo.get("visit_number") or 1
            if any(t["id"] == task_id for t, _, _ in self._visit_lines(root, tree, day, number)):
                return day
        return None
