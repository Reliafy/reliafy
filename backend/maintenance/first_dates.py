"""Spreading first dates: the same work on several assets, begun evenly across its interval (Dec 2026).

Put a 3-monthly service on four pumps at once and all four fall due on one day, every quarter. Spread,
the first is on the date given and the others follow it a share of the interval apart: from 1 Feb 2027,
1 Feb, 24 Feb, 19 Mar and 10 Apr. Each then goes every 3 months from its own date.

``spread_first_dates`` does it for tasks or packages that are there already, and applying a product's
design to several built items offers it for the tasks that adds (``apply_design``, ``spread_from``).
The same task on each asset is spread over them: with two tasks on each of four pumps, each task is
spread over the four, in the order given, so one pump's tasks stay together.

No event of its own: a task's first date is ``task.rescheduled``, a package's is its anchor
(``package.updated``).
"""

from __future__ import annotations

from collections import Counter

from backend.maintenance.core.dates_costs import add_interval
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import _day, _list
from backend.maintenance.core.limits import _DAYS_PER
from backend.maintenance.core.measurements import _is_calendar, _on_event_only, _subject
from backend.maintenance.rcm_decisions import norm_unit

MAX_SPREAD = 200


def spread_dates(first: str, interval: float, unit: str, count: int) -> list[str]:
    """``count`` first dates from ``first``, evenly across one interval, to the nearest day."""
    span = float(interval) * _DAYS_PER[norm_unit(unit) or "days"]
    out = []
    for i in range(count):
        day = add_interval(first, round(i * span / count), "days")
        if day is None:
            raise Invalid("Those dates run past the end of the calendar: pick an earlier start.")
        out.append(day)
    return out


class FirstDatesOps:
    """Methods added to ``Maintenance``."""

    def _spread_groups(self, nodes: list[dict]) -> list[list[dict]]:
        """The same work on different assets, together, in the order given: by name, or (names that don't
        repeat) by interval alone."""
        def words(n: dict) -> str:
            return (n.get("name") or "").strip().lower()

        repeats = Counter(words(n) for n in nodes)
        groups: dict[tuple, list[dict]] = {}
        for n in nodes:
            every = (n["interval"], n["unit"]) if n["label"] == "Task" else (n["every"], n["unit"])
            groups.setdefault((words(n) if repeats[words(n)] > 1 else "", *every), []).append(n)
        return list(groups.values())

    def _spread_plan(self, nodes: list[dict], start: str) -> list[tuple[dict, str]]:
        return [(n, day) for group in self._spread_groups(nodes)
                for n, day in zip(group, spread_dates(start, group[0]["interval"] if group[0]["label"] == "Task"
                                                      else group[0]["every"], group[0]["unit"], len(group)))]

    def _spreadable(self, node_id) -> dict:
        node = self.s.node(self.org, str(node_id or ""))
        if node is None or node["label"] not in ("Task", "WorkPackage"):
            raise Invalid(f"There's no task or package with id {node_id} in this workspace.")
        name = node["name"]
        if node.get("retired"):
            raise Invalid(f"{name} has been retired: restore it first.")
        if node["unit"] == "hours" or not _is_calendar(node["unit"]):
            raise Invalid(f"{name} goes by use: each one's meter sets its dates, so there's nothing to spread.")
        if node["label"] == "Task":
            if _on_event_only(node):
                raise Invalid(f"{name} is raised by its trigger, not on dates.")
            if node["id"] in self._package_index():
                raise Invalid(f"{name} is done on its package's visits: spread the packages instead.")
            if (node.get("rule") or {}).get("kind") not in (None, "every"):
                raise Invalid(f"{name} goes by a pattern: set its pattern on each one instead.")
        elif self._package_parent(node["id"]):
            raise Invalid(f"{name} is a layer: it visits with the package it's on. Spread that one.")
        elif node.get("pattern"):
            raise Invalid(f"{name} goes by a pattern: set its pattern on each one instead.")
        return node

    def spread_first_dates(self, ids, start=None, dry_run: bool = True) -> dict:
        """Spread the first dates of the same tasks or packages on several assets evenly across their
        interval, from ``start`` (default today), in the order given: {dry_run, start, dates: [{id,
        name, kind, on (what it's on), first}]}. dry_run (the default) writes nothing. All are checked
        first: with one that can't be spread, nothing is written."""
        ids = [str(i) for i in _list(ids, "tasks or packages", MAX_SPREAD) if i]
        if len(ids) < 2 or len(set(ids)) != len(ids):
            raise Invalid("Give two or more different tasks or packages to spread.")
        day = _day(start, "start", self.today())
        nodes = [self._spreadable(i) for i in ids]
        if len({n["label"] for n in nodes}) > 1:
            raise Invalid("Spread tasks or packages, not both at once.")
        for n in nodes:
            if self._visit_job(n):
                raise Invalid(f"{n['name']} has a job open already: close or cancel it first.")
        plan = self._spread_plan(nodes, day)
        if not dry_run:
            for n, first in plan:
                self._set_first_date(n, first)
        rows = {n["id"]: {"id": n["id"], "name": n["name"], "kind": "task" if n["label"] == "Task" else "package",
                          "on": self._subject_brief(self._spread_subject(n)), "first": first} for n, first in plan}
        return {"dry_run": bool(dry_run), "start": day, "dates": [rows[i] for i in ids]}

    def _spread_subject(self, node: dict) -> dict | None:
        return _subject(self.s, self.org, node) if node["label"] == "Task" else self._package_subject(node)

    def _visit_job(self, node: dict) -> dict | None:
        if node["label"] == "Task":
            return self._open_wo_for(self.s.inn(self.org, node["id"], "FOR"))
        return self._package_state(node)["open"]

    def _set_first_date(self, node: dict, first: str) -> None:
        if node["label"] == "Task":
            self._emit("task.rescheduled", {"id": node["id"], "first_due": first, "on": self.today()})
        elif first != node["anchor"]:
            self.update_package(node["id"], anchor=first)

    @staticmethod
    def _spreads(task: dict) -> bool:
        """Whether a design's task has a first date to spread: by the calendar, on no pattern or trigger (the
        others keep the dates they're given)."""
        return _is_calendar(task["unit"]) and not _on_event_only(task) \
            and (task.get("rule") or {}).get("kind") in (None, "every")

    def spread_applied(self, records: list[dict], start) -> list[dict]:
        """After a design is applied to several items: the calendar tasks it added, each design task's
        copies spread over the items from ``start``. Returns the dates set."""
        by_design: dict[str, list[dict]] = {}
        for rec in records:
            ids = [*rec["tasks_added"], *(t["id"] for pid in rec["positions_added"] for t in self._tasks_on(pid))]
            for tid in ids:
                task = self.s.node(self.org, tid)
                if task and self._spreads(task):
                    by_design.setdefault((task.get("from_design") or {}).get("task_id") or tid, []).append(
                        task | {"serial": self._built_serial(self._get(rec["top"], "Position"))})
        out = self._spread_over(by_design, start)
        for row in out:
            self._set_first_date(self._get(row["id"], "Task"), row["first"])
        return out

    def spread_to_apply(self, plans: list[tuple[str, list[dict]]], start) -> list[dict]:
        """The same before anything is written: ``plans``: (an item's serial, the changes it takes)."""
        by_design: dict[str, list[dict]] = {}
        for serial, take in plans:
            tasks = [self._get(c["design_id"], "Task") for c in take if c["kind"] == "task_added"]
            for c in take:
                if c["kind"] == "position_added":
                    tasks += [t for pos in self._tree_positions(c["design_id"]) if not pos.get("retired")
                              for t in self._tasks_on(pos["id"])]
            for task in tasks:
                if self._spreads(task):
                    by_design.setdefault(task["id"], []).append(task | {"id": None, "serial": serial})
        return self._spread_over(by_design, start)

    @staticmethod
    def _spread_over(by_design: dict, start) -> list[dict]:
        return [{"id": task["id"], "name": task["name"], "serial": task["serial"], "first": first}
                for tasks in by_design.values()
                for task, first in zip(tasks, spread_dates(start, tasks[0]["interval"], tasks[0]["unit"], len(tasks)))]
