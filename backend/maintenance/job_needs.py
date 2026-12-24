"""What the work on a job needs, copied onto the work order when it's raised (Dec 2026).

A task says what doing it needs (its LSA record, ``task.resources_set``): permits, isolation, access
equipment, tools, parts, consumables, people and hours, and the method. The person doing the work reads
the work order, not the task, so each task's needs, and why the task exists (where it came from, the
failure modes it prevents and what they lead to), are copied onto the work order as it's raised: one
entry for a single task's, one per line for a work package's.

New event (older logs replay unchanged): ``work_order.needs_copied {id, on, tasks: [...]}``, right after
``work_order.opened``, ``work_order.package_opened`` or ``work_order.package_lines_added``. Each entry of
``tasks`` is ``{task_id, name, permits?, isolation?, access_equipment?, downtime_hours?, labour?, tools?,
spares?, consumables?, trade?, method?, duration_hours?, why}``; a key left out is none. The projector
keeps the entries on the work order (``needs``), a later one for the same task replacing the one before.

A copy, so changing the task later doesn't change a job already raised. A read says when the task's
permits or isolation have changed since (``task_now``), and leaves the copy as it is. Work orders raised
before this event carry no copy: a read gives the task as it is now, marked ``copied: false``.
"""

from __future__ import annotations

from backend.maintenance import rcm_decisions
from backend.maintenance.core.terms import OPEN_STATUSES
from backend.maintenance.store import GraphStore

#: What must be in place before the work starts: a change to these on the task is told to an open job.
SAFETY = ("permits", "isolation")


def _needs_copied(s: GraphStore, org: str, p: dict) -> None:
    wo = s.node(org, p["id"])
    fresh = [{**entry, "copied_on": p.get("on")} for entry in p.get("tasks") or []]
    replaced = {entry["task_id"] for entry in fresh}
    s.patch_node(org, p["id"], {
        "needs": [entry for entry in wo.get("needs") or [] if entry["task_id"] not in replaced] + fresh})


PROJECTORS = {"work_order.needs_copied": _needs_copied}


class JobNeedsOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: what a job needs, from its tasks."""

    def _copy_needs(self, work_order_id: str, tasks: list[dict]) -> None:
        """Copy what each of these tasks needs onto the work order just raised for them (or that just
        gained them as lines)."""
        if tasks:
            self._emit("work_order.needs_copied", {"id": work_order_id, "on": self.today(),
                                                   "tasks": [self._task_needs(t) for t in tasks]})

    def _task_needs(self, task: dict) -> dict:
        """What doing a task needs and why it exists, as it is now. Nothing set: the key is left out."""
        record = self._resources_view(task)
        access = record["access"]
        needs = {
            "permits": list(access.get("permits") or []), "isolation": access.get("isolation"),
            "access_equipment": access.get("access_equipment"), "downtime_hours": access.get("downtime_hours"),
            "labour": record["labour"], "tools": record["tools"],
            "spares": [{k: v for k, v in line.items() if k != "unit_cost"} for line in record["spares"]],
            "consumables": record["consumables"], "trade": task.get("trade"), "method": record["method"],
            "duration_hours": record["duration_hours"],
        }
        return {"task_id": task["id"], "name": task["name"], "why": self._why_task(task),
                **{k: v for k, v in needs.items() if v not in (None, "", [])}}

    def _why_task(self, task: dict) -> dict:
        """Why a task exists: its source and reference, what kind of task it is, and the failure modes
        it prevents, each with its consequence (and that in words)."""
        modes = []
        for fm in sorted(self.s.out(self.org, task["id"], "MITIGATES"), key=lambda m: (m.get("text") or "", m["id"])):
            hidden, consequence = rcm_decisions.mode_consequence(fm)
            modes.append({"id": fm["id"], "text": fm["text"], "hidden": hidden, "consequence": consequence,
                          "consequence_text": rcm_decisions.consequence_label(hidden, consequence)})
        return {"source": task.get("source") or ("rcm" if modes else "manual"), "reference": task.get("reference", ""),
                "outcome": task.get("outcome"), "failure_modes": modes}

    def _job_needs(self, wo: dict, tasks: list[dict]) -> dict | None:
        """What a work order's work needs, as its page shows it: ``tasks``, one entry per task (in line
        order), each ``copied`` when it was raised (``copied_on``) or read from the task as it is now;
        ``together``, the lot added up (labour by trade, tools once each, parts and consumables summed,
        permits once each). None for a work order raised from no task."""
        # A copy of a job is for no task: what it says is its own (job_copy.py).
        rows = [{**entry, "copied": True} for entry in wo.get("needs") or []] if wo.get("copied_from") else []
        held = {entry["task_id"]: entry for entry in wo.get("needs") or []}
        nodes = {t["id"]: t for t in tasks}
        ids = list(dict.fromkeys([line["task_id"] for line in wo.get("lines") or []] or [*nodes]))
        for tid in ids:
            task = nodes.get(tid) or self.s.node(self.org, tid, "Task")
            if tid not in held:
                if task is not None:
                    rows.append({**self._task_needs(task), "copied": False, "copied_on": None})
                continue
            row = {**held[tid], "copied": True}
            if task is not None and not task.get("retired") and wo.get("status") in OPEN_STATUSES:
                access = (task.get("resources") or {}).get("access") or {}
                now = {"permits": list(access.get("permits") or []), "isolation": access.get("isolation") or ""}
                if any(now[k] != (row.get(k) or type(now[k])()) for k in SAFETY):
                    row["task_now"] = now
            rows.append(row)
        if not rows:
            return None
        together = self.lsa_rollup([{"trade": row.get("trade", ""), "resources": {
            "labour": row.get("labour"), "tools": row.get("tools"), "spares": row.get("spares"),
            "consumables": row.get("consumables"), "access": {"permits": row.get("permits")}}} for row in rows])
        return {"copied": all(row["copied"] for row in rows), "tasks": rows, "together": together}
