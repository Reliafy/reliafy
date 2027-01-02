"""Putting a visit off, skipping one, and the day a visit is held (Dec 2026).

A *visit* is the next time a task on its own, or a work package, is due: raised as a job already,
or still to come. Two things can be done to it:

* **defer**: it moves to a later date (or, for one due by use, a later reading), with a reason. The
  next one counts from what it always does (plan_dates.py): the day it's done, or the plan's dates,
  which don't move;
* **skip**: it isn't held, with a reason. The next one is the next in the pattern, counted from the
  date the skipped one was due. A job already raised for it is cancelled.

A task in a package goes on its package's visits, so it's the package's visit that moves. One that was
restarted and has a job of its own, as no visit suits it (restart_visits.py), has that job to move:
skipped, it goes on the package's next visit.

A package's visit that has passed stays owed until it's done, or skipped (visits_owed.py): what's put
off or skipped is the first one owed, not the next on the calendar. Skipping it leaves the ones that
passed after it owed, unless they're skipped with it (``passed_too``). Put off, it's raised once, for
its new date, with the lines of any that passed in between.

The date the visit was due is always kept (``original_due``), with every deferral: from, to, why,
when and who. Lists, counts, Home and the job go by the new date; the record on the job keeps
whether it was done inside its original window (``in_window``).

A task from a law, a regulation or a standard (source ``statutory``) can be put off or skipped only by
someone who says they know it is (``legal_ok``).

Both go through one place, :meth:`VisitMoveOps._agreed`, just before they're written: a limit the task has
(:meth:`VisitMoveOps._past_limit`, a task's "never more than": none yet), and an approval rule, which can
hold the change until somebody agrees (approvals/gate.py). ``approval`` on the event is the request it was
agreed on.

New events (older logs replay unchanged; who did it is the signed-in person):

* ``visit.deferred {task_id | package_id, basis, original_due, original_reading, on_time_until, from,
  to, to_reading, reason, number, on, by, work_order_id, approval}``;
* ``visit.skipped {task_id | package_id, basis, original_due, original_reading, through,
  through_reading, missed, reason, on, by, work_order_id, approval}``;
* ``visit.put_back {task_id | package_id, basis, was, due, on, by, work_order_id}``: the last of
  those taken back;
* ``work_order.visit_set {id, visit}``: a job raised on another day than its visit's own.

They are kept in order on the task or package (``visit_changes``). ``basis`` is what the visit was
counted from when the change was made (for a task, when it was last done, or a date it was set to
fall due; for a package, its last finished job and its cadence; for either, its restart: restart_links.py):
once that changes, the change is history and no longer moves anything.
"""

from __future__ import annotations

from datetime import date, timedelta
from itertools import islice

from backend.maintenance.core.dates_costs import _flag_value, date_text
from backend.maintenance.core.errors import Invalid, NotFound, work_management_on, work_orders_off
from backend.maintenance.core.helpers import _day, _number, _text
from backend.maintenance.core.limits import MAX_AMOUNT
from backend.maintenance.core.measurements import (
    _estimate_reading, _is_calendar, _on_event_only, _readings, _subject, _task_point,
)
from backend.maintenance.core.terms import OPEN_STATUSES
from backend.maintenance.plan_dates import counted_after
from backend.maintenance.projectors.tasks import _first_due, _rule_due
from backend.maintenance.restart_links import mark_key
from backend.maintenance.restart_visits import in_force
from backend.maintenance.store import GraphStore
from backend.maintenance.working_days import LAW

#: What a deferral keeps on the job and shows in lists.
_SHOWN = ("from", "to", "to_reading", "reason", "on", "by")
#: The most visits already passed that one skip steps over.
MAX_MISSED = 2_000


# -- projection

def _entry(p: dict, what: str) -> dict:
    return {"what": what} | {k: v for k, v in p.items() if k not in ("task_id", "package_id")}


def _append(s: GraphStore, org: str, p: dict, what: str) -> None:
    nid = p.get("task_id") or p["package_id"]
    node = s.node(org, nid) or {}
    s.patch_node(org, nid, {"visit_changes": [*(node.get("visit_changes") or []), _entry(p, what)]})


def _visit_deferred(s: GraphStore, org: str, p: dict) -> None:
    _append(s, org, p, "deferred")
    if p.get("work_order_id"):
        was = (s.node(org, p["work_order_id"]) or {}).get("visit") or {}
        s.patch_node(org, p["work_order_id"], {"due": p["to"], "visit": {
            "original_due": was.get("original_due") or p["original_due"],
            "on_time_until": was.get("on_time_until") or p["on_time_until"], "due": p["to"], "moved": "deferred",
            "deferrals": [*(was.get("deferrals") or []), {k: p.get(k) for k in _SHOWN}]}})


def _visit_skipped(s: GraphStore, org: str, p: dict) -> None:
    _append(s, org, p, "skipped")
    if p.get("work_order_id"):
        w = s.node(org, p["work_order_id"]) or {}
        was = w.get("visit") or {"original_due": p["original_due"], "due": w.get("due"),
                                 "on_time_until": p["original_due"], "moved": None, "deferrals": []}
        s.patch_node(org, p["work_order_id"], {"visit": {**was, "skipped": {k: p.get(k) for k in ("reason", "on", "by")}}})


def _visit_put_back(s: GraphStore, org: str, p: dict) -> None:
    _append(s, org, p, "put_back")
    if p.get("work_order_id"):
        was = (s.node(org, p["work_order_id"]) or {}).get("visit") or {}
        left = list(was.get("deferrals") or [])[:-1]
        moved = "deferred" if left else "non_working" if p["due"] != was.get("original_due") else None
        s.patch_node(org, p["work_order_id"], {
            "due": p["due"], "visit": {**was, "due": p["due"], "moved": moved, "deferrals": left} if moved else None})


def _work_order_visit_set(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"visit": p["visit"]})


PROJECTORS = {"visit.deferred": _visit_deferred, "visit.skipped": _visit_skipped, "visit.put_back": _visit_put_back,
              "work_order.visit_set": _work_order_visit_set}


# -- what the changes on a node come to

def _standing(changes, basis: dict | None = None) -> list[dict]:
    """The changes that stand, oldest first (those put back taken out): with ``basis``, only the ones
    made since what the visit counts from last changed."""
    run = []
    for e in reversed(changes or []):
        if basis is not None and e.get("basis") != basis:
            break
        run.append(e)
    out: list[dict] = []
    for e in reversed(run):
        if e["what"] != "put_back":
            out.append(e)
        elif out:
            out.pop()
    return out


def _in_force(changes, basis: dict) -> tuple[dict | None, list[dict]]:
    """(the last visit skipped, the deferrals of the visit after it) that stand on ``basis``."""
    found = _standing(changes, basis)
    skipped = [i for i, e in enumerate(found) if e["what"] == "skipped"]
    after = found[skipped[-1] + 1:] if skipped else found
    return (found[skipped[-1]] if skipped else None), after


def _task_basis(task: dict) -> dict:
    first = _first_due(task)
    return {"last_done": task.get("last_done"), "first_due": first,
            "set_on": task.get("rescheduled_on") if first else None} | (
                {"restart": mark_key(task)} if task.get("restart") else {})


def _package_basis(root: dict, last: dict | None) -> dict:
    return {"after": last and last.get("id"), "every": root["every"], "unit": root["unit"], "timing": root["timing"],
            "pattern": root.get("pattern") or None, "anchor": root["anchor"]} | (
                {"restart": mark_key(root)} if in_force(root) else {}) | (
                # A visit covered by a bigger package's (visits_meet_work.py): what was put off was the one before.
                {"covered": root["visits_covered"][-1]["original_due"]} if root.get("visits_covered") else {})


def _shown(deferrals) -> list[dict]:
    return [{k: e.get(k) for k in _SHOWN} for e in deferrals or []]


def _long(day: str | None) -> str:
    return date_text(day, "exact") or ""


class VisitMoveOps:
    """Deferring and skipping visits, and the day each is held (methods added to ``Maintenance``)."""

    # -- a task's schedule with its visits' changes in it

    def with_visits(self, task: dict, counted: dict) -> dict:
        """``counted`` (a task as its schedule counts it: restart.py) with the visits skipped and put
        off since it was last done: a skipped visit counts as held on its date, for the next one's
        sake only. ``deferral`` and ``skip`` on the answer say what stands, and ``due_reading`` the
        reading it was put off to."""
        if task.get("visits_counted") or not task.get("visit_changes"):
            return counted
        fitted = counted.get("restarted_on")
        skip, deferrals = _in_force(task.get("visit_changes"), _task_basis(task))
        if fitted:  # a new item was fitted after the change: it counts from that
            skip = skip if skip and skip["on"] >= fitted else None
            deferrals = [e for e in deferrals if e["on"] >= fitted]
        if skip:
            counted = {**counted, "last_done": skip["through"], "last_done_reading": skip.get("through_reading"),
                       "first_due": None, "skip": skip}
        if deferrals:
            last = deferrals[-1]
            counted = {**counted, "deferral": {"original_due": deferrals[0]["original_due"], "to": last["to"],
                                               "to_reading": last.get("to_reading"), "entries": deferrals},
                       "due_reading": last.get("to_reading")}
        return {**counted, "visits_counted": True}

    @staticmethod
    def _use_limit(task: dict) -> tuple[float, str | None]:
        """A task's limit by use: (interval, unit); (0, None) when it has none."""
        for interval, unit in ((task.get("interval"), task.get("unit")),
                               (task.get("also_interval"), task.get("also_unit"))):
            if interval and unit and not _is_calendar(unit):
                return float(interval), unit
        return 0.0, None

    def _put_off_reading(self, task: dict, unit) -> float | None:
        """The reading a task's visit was put off to, when it's the limit in ``unit`` that goes by it."""
        return task.get("due_reading") if unit == self._use_limit(task)[1] else None

    def _held_on(self, counted: dict, due: str | None, unit) -> tuple[str | None, str | None]:
        """The day a task's next visit is held, and why it isn't its schedule's own: "deferred",
        "non_working" or None. ``due``: its schedule's own date, from a limit in ``unit``."""
        deferral = counted.get("deferral")
        if deferral:
            if deferral["to_reading"] is not None:
                return due, "deferred"
            # By use, a meter running slower than thought can put its own date past the new one.
            return (deferral["to"], "deferred") if due is None or due <= deferral["to"] else (due, None)
        if due is None or not _is_calendar(unit) or not self._calendars() \
                or (counted.get("rule") or {}).get("kind") == "shutdowns":
            return due, None
        day = self.working_date(_subject(self.s, self.org, counted), due, counted)
        last = max(counted.get("last_done") or "", (counted.get("plan_from") or {}).get("through") or "")
        if day < due and (day < self.today() or day <= last):
            return due, None  # brought forward to a day that's gone, or has the last one: on its own date
        return day, "non_working" if day != due else None

    def tree_due(self, counted: dict, dues: list[tuple[str, str]]) -> str | None:
        """The tree read's next due: the soonest of a task's limits ((date, unit)), on the day it's held."""
        due, unit = min(dues) if dues else (None, counted["unit"])
        return self._held_on(counted, due, unit)[0]

    def task_visit(self, task: dict, limits: list[dict]) -> dict | None:
        """A task's own next visit when something moved it (its limits as worked out): {due,
        original_due, moved, deferrals, skipped}; None when it's simply on its date."""
        if not task.get("visit_changes") and not self._calendars():
            return None
        counted, limit = self.restarted(task), self.own_job_limit(task)
        units = (task["unit"], task.get("also_unit"))
        dues = [(limit, "days")] if limit else [
            (lim["next_due"], units[i]) for i, lim in enumerate(limits) if lim["next_due"]]
        due, unit = min(dues) if dues else (None, task["unit"])
        day, moved = self._held_on(counted, due, unit)
        skip, deferral = counted.get("skip"), counted.get("deferral")
        if not moved and not skip:
            return None
        return {"due": day, "original_due": deferral["original_due"] if moved == "deferred" else due, "moved": moved,
                "to_reading": deferral["to_reading"] if deferral else None,
                "deferrals": _shown(deferral["entries"]) if deferral else [],
                "by_law": self.moved_by_law(_subject(self.s, self.org, task), task, due, day) if moved == "non_working" else None,
                "skipped": skip and {k: skip.get(k) for k in ("original_due", "reason", "on", "by", "missed")}}

    def own_job_day(self, task: dict, limit: str) -> str:
        """The day a packaged task's own job is held (restart_visits.py: ``limit``, the day it's due)."""
        return self._held_on(self.restarted(task), limit, "days")[0] or limit

    def own_job_skipped(self, task: dict) -> dict | None:
        """The skip of a packaged task's own job, since it was restarted or last done."""
        return _in_force(task.get("visit_changes"), _task_basis(task))[0] if task.get("restart") else None

    def put_off_to(self, counted: dict) -> str | None:
        """For the forecast: the date a calendar task's next visit was put off to, else None."""
        deferral = counted.get("deferral")
        if not deferral or deferral["to_reading"] is not None or counted["id"] in self._package_index():
            return None
        return deferral["to"] if _is_calendar(counted["unit"]) else None

    def show_visit(self, out: dict, visit: dict | None, wo: dict | None) -> None:
        """Add a moved visit to a task's view (``visit``), and its new date to ``next``. An open job
        says for itself; a task in a package has its package's (from _package_due)."""
        on_job = self.wo_visit(wo) if wo else None
        if on_job:
            out["visit"] = on_job
            return
        if wo or out.get("due_by") == "package" or visit is None:
            return
        out["visit"] = visit
        if out.get("out_of_service") or out.get("on_event"):
            return
        nxt = out["next"]
        if visit["moved"] == "deferred" and visit["to_reading"] is None:
            nxt = {"on": visit["due"], "at_reading": None, "unit": None, "why": None,
                   "basis": f"Moved from {_long(visit['original_due'])}: {visit['deferrals'][-1]['reason']}"}
        elif visit["moved"] == "deferred":
            nxt = {**nxt, "basis": nxt["basis"] and f"Moved from {_long(visit['original_due'])}: "
                                                    f"{visit['deferrals'][-1]['reason']}"}
        elif visit["moved"] and nxt["on"]:
            nxt = {**nxt, "on": visit["due"],
                   "basis": f"Moved from {_long(visit['original_due'])}, which isn't a working day" + (
                       ": it's required by law, a regulation or a standard, so it never moves later" if visit["by_law"] else "")}
        elif visit["skipped"] and (nxt["on"] or _is_calendar(out["unit"])):
            nxt = {**nxt, "on": visit["due"], "why": None if visit["due"] else nxt["why"],
                   "basis": f"The one after {_long(visit['skipped']['original_due'])}, which was skipped"}
        out["next"] = {**nxt, "overdue": bool(nxt["on"] and nxt["on"] < self.today()) and work_management_on(self)}

    # -- a package's schedule with its visits' changes in it

    def visits_skipped(self, root: dict) -> int:
        """How many of a package's visits were skipped, each still taking its number: ever, or since the
        restart its visits are numbered from (_raised_since)."""
        again = mark_key(root) if in_force(root) else None
        return sum(1 + int(e.get("missed") or 0) for e in _standing(root.get("visit_changes"))
                   if e["what"] == "skipped" and (again is None or e["basis"].get("restart") == again))

    def skipped_visits(self, root: dict) -> list[dict]:
        """A package's visits dealt with by being skipped, oldest first, from its node: [{visit_on (the
        visit's own date), reading (by operating hours, else None), through, through_reading (the last one
        passed over with it: the same when missed is 0), missed, reason, on, by}]. One put back isn't in it."""
        return [{"visit_on": e["original_due"], "reading": e.get("original_reading"), "through": e["through"],
                 "through_reading": e.get("through_reading"), "missed": int(e.get("missed") or 0),
                 "reason": e["reason"], "on": e["on"], "by": e.get("by")}
                for e in _standing(root.get("visit_changes")) if e["what"] == "skipped"]

    def skipped_on_visits(self, root: dict, task_ids) -> dict[str, dict]:
        """Before tasks leave a package (``root``: its top one): the last visit each was on that was skipped,
        while that skip stands: {task id: {on (the visit's own date), reading, skip (its entry)}}."""
        state, tree, wanted, out = self._package_state(root), self._package_tree(root), set(task_ids), {}
        skips = [e for e in _standing(root.get("visit_changes"), _package_basis(root, state["last"]))
                 if e["what"] == "skipped"]
        raised = state["raised"] - bool(state["open"]) - sum(1 + int(e.get("missed") or 0) for e in skips)
        for e in skips:
            count = 1 + int(e.get("missed") or 0)
            days = [e["original_due"], *(islice(self._visits_since(root, e["original_due"]), count - 1))]
            for i, day in enumerate(d for d in days if d <= e["through"]):
                reading = e.get("original_reading") if i == 0 else e.get("through_reading") if day == e["through"] \
                    else self._cadence(root).hours_on(day) if root["unit"] == "hours" else None
                on = self._visit_tasks(root, tree, day, self._visit_number(root, day, raised + i), owed=False, with_covered=True)
                out |= {t["id"]: {"on": day, "reading": reading, "skip": e} for t, _, _ in on if t["id"] in wanted}
            raised += count
        return out

    def carry_skip(self, task_id: str, was: dict) -> None:
        """A task that has left its package has the visit of it that was skipped (``was``: from
        skipped_on_visits) skipped as its own: it isn't due again for that one."""
        task, skip = self._get(task_id, "Task"), was["skip"]
        self._emit("visit.skipped", {
            "task_id": task_id, "basis": _task_basis(task), "original_due": was["on"], "original_reading": was["reading"],
            "through": was["on"], "through_reading": was["reading"], "missed": 0, "reason": skip["reason"],
            "on": skip["on"], "by": skip.get("by"), "work_order_id": None, "approval": skip.get("approval")})

    def deferred_on_visits(self, root: dict, task_ids) -> dict[str, dict]:
        """Before tasks leave a package (``root``: its top one): what the visit each is on next was put off to,
        {task id: package_deferral's answer}. None once that visit's job is raised: they stay on it."""
        put_off = None if self._pause_now(root) else self.package_deferral(root)
        if not put_off or self._package_state(root)["next_visit"] != put_off["original_due"]:
            return {}
        visit = self._package_visit_ctx(root)
        on = {t["id"] for t in visit["tasks"]} if not visit["work_order"] else set()
        return {tid: put_off for tid in task_ids if tid in on}

    def carry_deferrals(self, put_off: dict[str, dict]) -> None:
        """Tasks that have left their package keep the date its visit was put off to (``put_off``: from
        deferred_on_visits), as their own visit put off: when, why and by whom stay on the record. One whose
        own date is later than that is due then."""
        for tid, was in put_off.items():
            task = self.s.node(self.org, tid, "Task")
            if task is None or task.get("retired"):
                continue
            try:
                visit = self._task_visit_at(task, None)
            except Invalid:
                continue  # nothing to move: out of service, or no date of its own
            if visit["work_order"] or visit["original_due"] >= was["to"]:
                continue
            reading, due = visit["reading"], visit["due"]
            for n, e in enumerate(was["entries"], len(visit["deferrals"]) + 1):
                last = e is was["entries"][-1]
                to_reading = e.get("to_reading") if reading and (e.get("to_reading") or 0) > reading["original"] else None
                to = was["to"] if last else e["to"]
                self._emit("visit.deferred", {
                    "task_id": tid, "basis": visit["basis"], "original_due": visit["original_due"],
                    "original_reading": reading and reading["original"], "on_time_until": visit["on_time_until"],
                    "from": due, "to": to, "to_reading": to_reading, "reason": e["reason"], "number": n, "on": e["on"],
                    "by": e.get("by"), "approval": e.get("approval"), "work_order_id": None})
                due = to

    def skipped_marks(self, root: dict) -> set:
        """The visits of a package on fixed dates that were skipped on the timing it has now, as the rule for
        what's owed knows them (_visits_dealt_with): their days, or (by operating hours) their readings."""
        memo = self._memo.setdefault("skipped_marks", {})
        if root["id"] not in memo:
            now = _package_basis(root, None)
            out: set = set()
            for e in _standing(root.get("visit_changes")) if root["timing"] == "fixed" else []:
                if e["what"] != "skipped" or any(e["basis"].get(k) != v for k, v in now.items() if k not in ("after", "covered")):
                    continue
                if root["unit"] == "hours":
                    if e.get("original_reading") is not None:
                        out |= {float(e["original_reading"]) + i * float(root["every"])
                                for i in range(int(e.get("missed") or 0) + 1)}
                    continue
                out.add(e["original_due"])
                day = self._cadence(root).after(e["original_due"]) if e.get("missed") else None
                while day is not None and day.isoformat() <= e["through"]:
                    out.add(day.isoformat())
                    day = self._cadence(root).after(day)
            memo[root["id"]] = out
        return memo[root["id"]]

    def package_deferral(self, root: dict) -> dict | None:
        """What a top package's next visit was put off to, on the days its readings fall now: {original_due,
        to, to_reading, entries}. None when it hasn't been, or a job has been finished since."""
        memo = self._memo.setdefault("package_deferral", {})
        key = (root["id"], self.today())
        if key not in memo:
            _, entries = _in_force(root.get("visit_changes"), _package_basis(root, self._last_closed(root)))
            memo[key] = None
            if entries:
                first, last = entries[0], entries[-1]
                reading = last.get("to_reading")
                memo[key] = {"original_due": self._mark_day(root, first.get("original_reading"), first["original_due"]),
                             "to": last["to"] if reading is None else self._mark_day(root, reading, last["to"]),
                             "to_reading": reading, "entries": entries}
        return memo[key]

    def _put_off(self, root: dict, day: str) -> dict | None:
        """The deferral that moves a top package's visit due on ``day``: its own, or that of the one owed
        before it (its job is for both, as both had passed when it was put off)."""
        found = self.package_deferral(root)
        if found and (day == found["original_due"] or found["original_due"] < day <= min(found["to"], self.today())):
            return found
        return None

    def held_to(self, root: dict, day: str) -> str:
        """The day a top package's visit is held, for whether it's owed once its own has passed: put off, or
        moved to the working day after; its own when that's later."""
        put_off, met = self._put_off(root, day), self._met(root, day)
        if put_off:
            return max(day, put_off["to"])
        if met is not None and met.stop is not None:
            return max(day, met.day)
        if root["unit"] == "hours" or not self._calendars():
            return day
        return max(day, self.working_date(self._package_subject(root), day, root, lambda: self._law_due(root, day)) or day)

    def _law_due(self, root: dict, day: str) -> bool:
        """Whether the visit rules put a task that's required by law on a top package's visit on ``day``."""
        tree = self._package_tree(root, active_only=True)
        return any(t.get("source") == LAW for t, _, _ in self._visit_tasks(
            root, tree, day, self._visit_number(root, day, 0), owed=False, with_covered=True))

    def _mark_day(self, root: dict, reading, day: str) -> str:
        """The day of a visit named by its reading (a package by operating hours): where that reading
        falls now, else the day kept."""
        found = self._cadence(root).date_of(float(reading)) if reading is not None else None
        return found.isoformat() if found is not None else day

    def next_package_visit(self, root: dict, last: dict | None, tol: int, today: str) -> dict:
        """A top package's next visit with none open, by its own date: {next_visit, deferral, skip}.
        ``last``: its last finished job. On fixed dates it's the first one owed (visits_owed.py), which
        knows the ones skipped; put off, it stays owed by its new date."""
        skip, _ = _in_force(root.get("visit_changes"), _package_basis(root, last))
        cover = self.cover_counted_from(root, last)
        if cover and (skip is None or skip["through"] < cover["original_due"]):  # keeps its dates: as if held then
            skip = {"through": cover["original_due"], "through_reading": cover.get("original_reading"), "covered": True}
        counted = last
        if skip and (root["timing"] != "fixed" or not work_management_on(self)):
            through = self._mark_day(root, skip.get("through_reading"), skip["through"])
            counted = {"closed": max(through, (last or {}).get("closed") or ""), "visit_on": through}
        said = None if skip and skip.get("covered") else skip
        deferral = self.package_deferral(root)
        if deferral:
            original = deferral["original_due"]
            if root["timing"] != "fixed" or original >= today or (
                    self._still_owed(root, original) if work_management_on(self) else
                    max(deferral["to"], (date.fromisoformat(original) + timedelta(days=tol)).isoformat()) >= today):
                return {"next_visit": original, "skip": said, "deferral": deferral}
        if skip and root["timing"] == "from_last_visit" and root["unit"] == "hours":
            day = self._mark_day(root, skip["through_reading"] + float(root["every"]), "")
            return {"next_visit": day or None, "deferral": None, "skip": said}
        return {"next_visit": self._first_visit(root, counted, tol, today), "deferral": None, "skip": said}

    def package_day(self, root: dict, day: str | None) -> str | None:
        """The day a top package's visit (by its own date) is held."""
        if day is None:
            return None
        met = self._met(root, day)
        if met is not None and met.stop is not None:
            return met.day  # done at a bigger package's (visits_meet.py)
        put_off = self._put_off(root, day)
        return put_off["to"] if put_off else self._package_working_day(root, day)

    def _package_working_day(self, root: dict, day: str, by_law=None) -> str:
        """The day a top package's visit is held by its working days alone, put off or not. ``by_law``: as
        working_date's, when what's on it is known already (its job is raised)."""
        if root["unit"] == "hours" or not self._calendars():
            return day
        held = self.working_date(self._package_subject(root), day, root, by_law or (lambda: self._law_on_visit(root, day)))
        if held >= day:
            return held
        # Brought forward to a day that's gone, or one with the visit before it: on its own date.
        last = self._package_state(root)["last"]
        before = self._next_root_visit(root, (date.fromisoformat(held) - timedelta(days=1)).isoformat())
        gone = held < self.today() or held <= (last or {}).get("closed", "")
        return day if gone or (before and before < day) else held

    def _law_on_visit(self, root: dict, day: str) -> bool:
        """Whether a top package's visit (by its own date) has a task on it that's required by law, one
        covered there by another included: that visit is when it's met."""
        memo = self._memo.setdefault("law_on_visit", {})
        key = (root["id"], day, self.today())
        if key in memo:
            return memo[key]
        tree = self._package_tree(root, active_only=True)
        ids = {m["task_id"] for p in tree for m in p.get("members") or []}
        found = False
        if any((self.s.node(self.org, tid) or {}).get("source") == LAW for tid in ids):
            state = self._package_state(root)
            wo, raised = state["open"], state["raised"]
            coming = self._next_root_visit(root, wo.get("covers_to") or wo["visit_on"]) if wo else state["next_visit"]
            first = wo is None and day == coming
            for _ in range(self._LOOKAHEAD_VISITS):
                if root["timing"] == "fixed" or not coming or coming >= day:
                    break
                coming, raised = self._next_root_visit(root, coming), raised + 1
            own_open = self._own_open(root["id"], ids) if first else frozenset()
            on = self._visit_tasks(root, tree, day, self._visit_number(root, day, raised), skip=own_open, owed=first,
                                   with_covered=True)
            on += self._catch_up(root, tree, day, own_open) if first else []
            # One that has passed: not a task done since, on a job of its own.
            found = any(t.get("source") == LAW and (day >= self.today() or (t.get("last_done") or "") < day)
                        for t, _, _ in on)
        memo[key] = found
        return found

    def _package_visit(self, root: dict, day: str) -> dict | None:
        """What moved a package's coming visit (by its own date), or None."""
        met = self._met(root, day)
        if met is not None and met.held and met.stop is not None and met.job is None:
            return self.joined_visit(met)
        moved = self._own_move(root, day)
        if met is not None and (met.missing or met.kept_for):
            return (moved or {"due": day, "original_due": day, "moved": None, "deferrals": [], "by_law": None,
                              "skipped": None}) | self.held_note(met)
        return moved

    def _own_move(self, root: dict, day: str) -> dict | None:
        """The same by a deferral or a day off alone."""
        held = self.package_day(root, day)
        state, deferral = self._package_state(root), self._put_off(root, day)
        skip = state.get("skip") if day == state["next_visit"] else None
        if held == day and not deferral and not skip:
            return None
        return {"due": held, "original_due": day,
                "moved": "deferred" if deferral else "non_working" if held != day else None,
                "deferrals": _shown(deferral["entries"]) if deferral else [],
                "by_law": None if deferral else self.moved_by_law(self._package_subject(root), root, day, held),
                "skipped": skip and {k: skip.get(k) for k in ("original_due", "reason", "on", "by", "missed")}}

    def package_task_due(self, root: dict, out: dict) -> dict:
        """A member's due date from its package (_package_due's answer) on the day its visit is held."""
        moved = out.get("next_due") and self._package_visit(root, out["next_due"])
        return {**out, "next_due": moved["due"], "visit": moved} if moved else out

    def package_visit_row(self, root: dict, row: dict) -> dict:
        """One of a package's visits to come (its page's list), on the day it's held."""
        if not row.get("on"):
            return row
        if row.get("open_work_order"):
            wo = self.s.node(self.org, row["open_work_order"]["id"])
            moved = self.wo_visit(wo)
            return {**row, "on": self.visit_due(wo)} | ({"visit": moved} if moved else {})
        moved = self._package_visit(root, row["on"])
        return {**row, "on": moved["due"], "visit": moved} if moved else row

    def package_moved(self, root: dict, state: dict, out: dict) -> None:
        """A package in a list: its next visit, and its open job's, on the day it's held."""
        wo = state["open"]
        moved = self.wo_visit(wo) if wo else out["next_visit"] and self._package_visit(root, out["next_visit"])
        if wo and moved:
            out["open_work_order"]["moved_to"] = self.visit_due(wo)
        elif out["next_visit"]:
            out["next_visit"] = self.package_day(root, out["next_visit"])
        if moved:
            out["visit"] = moved

    # -- the job

    @staticmethod
    def visit_due(w: dict) -> str | None:
        """The day a package's open visit is held (its own date, or the one it moved to)."""
        return (w.get("visit") or {}).get("due") or w.get("visit_on")

    def visit_lateness(self, root: dict, w: dict, tol: int, today: str) -> dict:
        """How late a package's visit is (_lateness), its job open or still to raise ({visit_on, visit_hours,
        visit}), by the day it moved to: it's on time until then, or to the end of its own window when
        that's later. With a window in hours, put off to a reading, until the meter is past that."""
        visit, hours = w.get("visit"), w.get("visit_hours")
        if not visit or visit["due"] == w["visit_on"]:
            return self._lateness(root, w["visit_on"], tol, today, hours)
        to_reading = (visit.get("deferrals") or [{}])[-1].get("to_reading")
        state = self._meter_lateness(root, w["visit_on"], hours, today, to_reading)
        if state is None:
            until = max(visit["due"], (date.fromisoformat(w["visit_on"]) + timedelta(days=tol)).isoformat())
            return self._lateness(root, (date.fromisoformat(until) - timedelta(days=tol)).isoformat(), tol, today)
        if to_reading is None and visit["due"] >= today:  # put off to a date: on time until then, whatever it reads
            state |= {"late": False, "days_late": 0, "visits_missed": 0, "by_meter": None,
                      "on_time_until": max(visit["due"], state["on_time_until"] or "")}
        return state

    def job_late(self, w: dict) -> bool:
        """Whether an open job that isn't a package's visit is late: its due date has passed (moved off a
        non-working day to the day before, its own date has)."""
        visit = w.get("visit") or {}
        until = max(w["due"], visit["original_due"]) if visit.get("moved") == "non_working" and visit["due"] == w["due"] \
            else w["due"]
        return until < self.today()

    def wo_visit(self, w: dict | None) -> dict | None:
        """A job's visit when it moved or was skipped: {original_due, due, on_time_until, moved, deferrals,
        skipped?, in_window (once closed: whether it was done inside its original window)}."""
        visit = (w or {}).get("visit")
        if not visit:
            return None
        out = {"by_law": None, **visit}
        if visit.get("with"):
            out["with"] = self.with_now(visit["with"])
        if w.get("status") in OPEN_STATUSES and w.get("due"):
            out["due"] = w["due"]  # made earlier by hand since
        if w.get("status") == "closed" and w.get("closed"):
            out["in_window"] = w["closed"] <= visit["on_time_until"]
        return out

    def _task_window(self, task: dict, own: str, unit) -> str:
        """The last day a task's visit is on time on the record: its own date, or the working day it was
        moved to when that's later (moving for a non-working day isn't late), whatever it's put off to. One
        required by law never moves later, so its own date is the last."""
        return max(own, self._held_on({**self.restarted(task), "deferral": None}, own, unit)[0] or own)

    def _package_window(self, root: dict, own: str, tol: int, by_law=None) -> str:
        """The same for a package's visit, with the days its own window gives it (in hours: until the day the
        meter is expected to be past it)."""
        by_meter = self._meter_lateness(root, own, self._visit_hours(root, own), self.today()) \
            if root["unit"] == "hours" else None
        if by_meter:
            return max(own, by_meter["on_time_until"] or own)
        return max((date.fromisoformat(own) + timedelta(days=tol)).isoformat(), self._package_working_day(root, own, by_law))

    def note_visit(self, work_order_id: str, root: dict | None = None, day: str | None = None,
                   task: dict | None = None) -> None:
        """After a job is raised: when its visit is held on another day than its own, say so on it."""
        w = self._get(work_order_id, "WorkOrder")
        if root is not None:
            moved = self._package_visit_at_raise(root, day, w["due"])
            law = any(t.get("source") == LAW for t in self.s.out(self.org, work_order_id, "FOR"))
            until = self._package_window(root, day, self._tolerance_days(root), lambda: law)
        else:
            if not task or not w.get("due"):
                return
            moved = self.task_visit(task, self._task_limits(task))
            moved = moved if moved and moved["due"] == w["due"] else None
            unit = "days" if self.own_job_limit(task) else self._first_limit(task)[1]
            until = moved and self._task_window(task, moved["original_due"], unit)
        if moved and moved["moved"]:
            self._emit("work_order.visit_set", {"id": w["id"], "visit": {
                "original_due": moved["original_due"], "due": moved["due"], "on_time_until": until,
                "moved": moved["moved"], "deferrals": moved["deferrals"]}
                | ({"by_law": moved["by_law"]} if moved["by_law"] else {})})

    def _package_visit_at_raise(self, root: dict, day: str, due: str) -> dict | None:
        """A package's visit just raised for ``day``: why it's due on ``due``."""
        if due == day:
            return None
        root = self._get(root["id"], "WorkPackage")
        last = self._package_state(root)["last"]
        _, deferrals = _in_force(root.get("visit_changes"), _package_basis(root, last))
        return {"original_due": day, "due": due, "moved": "deferred" if deferrals else "non_working",
                "deferrals": _shown(deferrals),
                "by_law": None if deferrals else self.moved_by_law(self._package_subject(root), root, day, due)}

    # -- the visit someone is about to move

    def _task_limits(self, task: dict) -> list[dict]:
        limits = [self._due_by(task, task["interval"], task["unit"], task.get("rule"))]
        if task.get("also_interval") and task.get("also_unit"):
            limits.append(self._due_by(task, task["also_interval"], task["also_unit"]))
        return limits

    def _first_limit(self, task: dict) -> tuple[str | None, str, dict]:
        """The limit a task falls due by first: (its date, its unit, the limit)."""
        limits = self._task_limits(task)
        units = (task["unit"], task.get("also_unit"))
        dated = [(lim["next_due"], units[i], i) for i, lim in enumerate(limits) if lim["next_due"]]
        due, unit, i = min(dated) if dated else (None, task["unit"], 0)
        return due, unit, limits[i]

    def _limit_due(self, task: dict, unit, counted: dict) -> str | None:
        """When the limit of a task in ``unit`` falls due, with the task counted as given."""
        main = unit == task["unit"]
        return self._due_by(counted, task["interval"] if main else task["also_interval"], unit,
                            task.get("rule") if main else None)["next_due"]

    def _visit_at(self, target_id) -> dict:
        """The next visit of a task, a package or an open job (its id), ready to be moved: what it's of,
        its own date, the date it's due now, its job, what's required by law on it, the next in its
        pattern. Refused, saying what to do, when there's nothing to move."""
        node = self.s.node(self.org, str(target_id or ""))
        if node is None:
            raise NotFound(str(target_id))
        if node["label"] == "Task":
            return self._task_visit_at(node, None)
        if node["label"] == "WorkPackage":
            return self._package_visit_ctx(self._package_chain(self._live_package(node["id"]))[-1])
        if node["label"] != "WorkOrder":
            raise Invalid("Give a task, a work package or a work order.")
        if node["status"] not in OPEN_STATUSES:
            raise Invalid(f"Job #{node['number']} is {node['status']}: there's nothing to move.")
        raised = self.s.out(self.org, node["id"], "RAISED_FROM")
        if raised:
            return self._package_visit_ctx(raised[0])
        tasks = self.s.out(self.org, node["id"], "FOR")
        if len(tasks) != 1 or _on_event_only(tasks[0]) or not self._moves_itself(tasks[0]):
            raise Invalid("This job isn't a planned visit: change its due date instead.")
        return self._task_visit_at(tasks[0], node)

    def is_visit(self, w: dict) -> bool:
        """Whether an open job with a due date is a planned visit: a package's, or its task's on its dates.
        Its date goes later only by being deferred."""
        return bool(w.get("due")) and self._is_planned(w)

    def _is_planned(self, w: dict) -> bool:
        if w.get("status") not in OPEN_STATUSES:
            return False
        if self.s.out(self.org, w["id"], "RAISED_FROM"):
            return True
        tasks = self.s.out(self.org, w["id"], "FOR")
        return len(tasks) == 1 and not (tasks[0].get("retired") or _on_event_only(tasks[0])) \
            and self._moves_itself(tasks[0])

    def _moves_itself(self, task: dict) -> bool:
        """Whether a task's visits are its own to move: it's in no package, or it's due on a job of its own."""
        return task["id"] not in self._package_index() or bool(self.own_job_limit(task))

    def check_new_due(self, w: dict, due: str | None) -> None:
        """Before a job's due date is changed by hand (update_work_order): a planned visit's doesn't go
        later, or away, except by Defer, which keeps the original date, why, and what the law says of it.
        Earlier is fine, and so is back to its own date. One raised with no date takes its visit's or an
        earlier one."""
        now = w.get("due")
        if due == now or (due and now and due <= now) or not self._is_planned(w):
            return
        try:
            visit = self._visit_at(w["id"])
        except Invalid as err:  # paused, or out of service: Defer would say the same
            if now is None:
                return  # it has no date of its own to go past
            raise Invalid(f"Job #{w['number']} is a planned visit, and its date can't move later now. {err}") from None
        if due and due <= (visit["original_due"] if now else max(visit["original_due"], visit["due"])):
            return
        what = "it keeps a due date. To move it later, use Defer" if due is None else "use Defer to move it later"
        raise Invalid(f"Job #{w['number']} is a planned visit: {what}, which keeps its original date and why it moved.",
                      agent=f"visits.defer {{target_id: '{w['id']}', to, reason}}")

    def _task_visit_at(self, task: dict, wo: dict | None) -> dict:
        if task.get("retired"):
            raise Invalid(f"{task['name']} has been retired: restore it first.")
        if _on_event_only(task):
            raise Invalid(f"{task['name']} is raised by its trigger, not on dates: there's no visit to move.")
        entry, limit = self._package_index().get(task["id"]), self.own_job_limit(task)
        if entry and not limit:
            raise Invalid(f"{task['name']} is done on the visits of {entry['root']['name']}: defer or skip that "
                          "package's visit, or take the task out of the package.",
                          agent=f"id = {entry['root']['id']}")
        subject = _subject(self.s, self.org, task)
        held = subject and self._out_of_service_on(subject["id"], self.today())
        if held:
            raise Invalid(f"{held['name']} is out of service, so {task['name']} isn't due: it's back on the schedule "
                          "when it returns.")
        counted = self.restarted(task)
        due, unit, lim = (limit, "days", {}) if limit else self._first_limit(task)
        deferral = counted.get("deferral")
        wo = wo or self._open_wo_for(self.s.inn(self.org, task["id"], "FOR"))
        by_use = not _is_calendar(unit) and lim.get("due_at_reading") is not None
        own = deferral["original_due"] if deferral else due
        if wo and wo.get("visit"):
            own = wo["visit"]["original_due"]
        elif wo and wo.get("due") and (by_use or own is None):
            own = wo["due"]  # by use, the estimate moves with the meter: the date the job was raised for
        if own is None:
            raise Invalid(f"{task['name']} has no date yet" + (f" ({lim['note']})" if lim.get("note") else "")
                          + ": there's no visit to move.")
        reading = None
        if by_use:
            first = (deferral or {}).get("entries", [{}])[0].get("original_reading")
            reading = {"original": lim["due_at_reading"] if first is None else first, "now": lim["due_at_reading"],
                       "unit": unit, "interval": self._use_limit(task)[0]}
        following = None
        if limit:  # its package's next visit
            following = (self._visit_past(entry, limit, self.today()) or {}).get("on")
        elif task.get("rule") and task["rule"]["kind"] != "shutdowns":
            following = _rule_due({**counted, "last_done": max(own, self.today()), "first_due": None}, self)
        elif counted.get("plan_from"):  # the plan's next date, or its next reading
            after = counted_after(counted, max(own, self.today()) if _is_calendar(unit) else own,
                                  max(reading["original"], lim["counter"]["reading"]) if reading else counted.get("last_done_reading"))
            following = self._limit_due(task, unit, after)
        return {"kind": "task", "node": task, "name": task["name"], "counted": counted, "basis": _task_basis(task),
                "original_due": own, "due": (wo or {}).get("due") or self._held_on(counted, due, unit)[0] or own,
                "on_time_until": self._window_of(wo) or (own if wo else self._task_window(task, own, unit)),
                "reading": reading, "work_order": wo, "following": following,
                "deferrals": deferral["entries"] if deferral else [], "skip": counted.get("skip"),
                "by_law": wo["visit"].get("by_law") if wo and wo.get("visit") else None if wo or not due else
                self.moved_by_law(subject, task, due, self._held_on(counted, due, unit)[0] or due),
                "law": [task] if task.get("source") == LAW else [], "tasks": [task], "schedule_due": due,
                "own_job": bool(limit)}

    @staticmethod
    def _window_of(wo: dict | None) -> str | None:
        """The end of a raised job's original window, kept on it when its visit moved."""
        return ((wo or {}).get("visit") or {}).get("on_time_until")

    def _package_visit_ctx(self, root: dict) -> dict:
        root = self._live_package(root["id"])
        if self._pause_now(root):
            raise Invalid(f"{root['name']} is paused: its visits are held until it's resumed.")
        state = self._package_state(root)
        self.check_not_covered(root, "deferred or skipped")
        wo = state["open"]
        own = wo["visit_on"] if wo else state["next_visit"]
        if own is None:
            raise Invalid(f"{root['name']} has no date for its next visit"
                          + (": nothing puts its hours on dates yet." if root["unit"] == "hours" else "."))
        skip, deferrals = _in_force(root.get("visit_changes"), _package_basis(root, state["last"]))
        reading = None
        if root["unit"] == "hours":
            first = deferrals[0].get("original_reading") if deferrals else None
            mark = first if first is not None else self._visit_mark(root, own, state)
            if mark is not None:
                now = deferrals[-1].get("to_reading") if deferrals else None
                reading = {"original": mark, "now": mark if now is None else now, "unit": "hours",
                           "interval": float(root["every"])}
        following = None
        if root["timing"] == "fixed":
            following = self._next_root_visit(root, max(own, (wo or {}).get("covers_to") or own, self.today()))
        # What's on its job, raised or not: the visits that have passed since are on it too.
        tree = self._package_tree(root, active_only=True)
        tasks = self.s.out(self.org, wo["id"], "FOR") if wo else [
            t for t, _, _ in self._visit_lines(root, tree, own, self._visit_number(root, own, state["raised"]))]
        if root["timing"] == "fixed":
            tasks += [t for t, _, _ in self._lines_since(root, tree, (wo or {}).get("covers_to") or own,
                                                         {t["id"] for t in tasks}, frozenset())[0]]
        # A job already raised doesn't move for working days set since: its own date and window stand.
        until = self._window_of(wo) or (
            (date.fromisoformat(own) + timedelta(days=state["tolerance_days"])).isoformat()
            if wo and root["unit"] != "hours" else self._package_window(root, own, state["tolerance_days"]))
        return {"kind": "package", "node": root, "name": root["name"], "basis": _package_basis(root, state["last"]),
                "original_due": own, "due": (wo or {}).get("due") or self.package_day(root, own), "on_time_until": until,
                "reading": reading, "work_order": wo, "following": following, "deferrals": deferrals, "skip": skip,
                "passed": self._passed_since(root, own, reading and reading["original"]),
                "by_law": (wo.get("visit") or {}).get("by_law") if wo else
                self.moved_by_law(self._package_subject(root), root, own, self.package_day(root, own)),
                "law": [t for t in tasks if t.get("source") == LAW], "tasks": tasks, "schedule_due": own}

    def _visit_mark(self, root: dict, day: str, state: dict) -> float | None:
        """The reading a package by operating hours has its visit on ``day`` at."""
        if root["timing"] == "fixed" or state["last"] is None:
            return (state["open"] or {}).get("visit_hours") or self._visit_hours(root, day)
        return self._mark_owed(root, state)

    def _mark_owed(self, root: dict, state: dict) -> float | None:
        """The reading a package by operating hours, counted from its last visit, is next due at."""
        cad, last, again = self._cadence(root), state["last"], in_force(root)
        skip, deferrals = _in_force(root.get("visit_changes"), _package_basis(root, last))
        cover = self.cover_counted_from(root, last)
        if deferrals and deferrals[0].get("original_reading") is not None:
            return float(deferrals[0]["original_reading"])
        passed = [float(r) for r in ((skip or {}).get("through_reading"), (cover or {}).get("original_reading")) if r is not None]
        if passed:
            return max(passed) + cad.every
        if last is None or (again and last["closed"] <= again["from"]):
            return cad.hours_on(state["next_visit"]) if state["next_visit"] else None
        visit = last.get("visit") or {}
        if visit.get("moved") == "joined" and visit.get("clock") == "keep" and last.get("visit_hours") is not None:
            return float(last["visit_hours"]) + cad.every
        return cad.reading_at(last["closed"]) + cad.every

    def _passed_since(self, root: dict, own: str, reading: float | None) -> list[tuple[str, float | None]]:
        """The visits of a package on fixed dates after the one due on ``own`` that have passed too and are
        still to do: [(day, its reading by operating hours)]. They go on its job, and stay owed when only
        that one is skipped."""
        today = self.today()
        if root["timing"] != "fixed" or own >= today:
            return []
        if reading is not None:
            coming = ((day.isoformat(), h) for _, h, day in self._cadence(root).marks() if h > reading + 1e-6)
        else:
            coming = ((day, None) for day in self._visits_since(root, own))
        out: list[tuple[str, float | None]] = []
        for day, hours in coming:
            if day >= today or len(out) >= MAX_MISSED:
                break
            met = self._met(root, day)  # one a bigger package's visit covers isn't owed (visits_meet.py)
            if (met is None or met.held) and self._still_owed(root, day):
                out.append((day, hours))
        return out

    # -- limits, and who has to agree

    def _past_limit(self, what: str, context: dict) -> str | None:
        """Why this visit can't be put off (``what`` "defer_visit") or skipped ("skip_visit") past a limit its
        task has ("never more than"), or None. The one place that check goes; no task has a limit yet.
        ``context``: kind, node, tasks, original_due, to (the new date, or the next visit's after a
        skip), reason. An approval rule on going past a limit is the one thing that allows it."""
        return None

    def _agreed(self, what: str, visit: dict, to: str | None, reason: str, change: dict, write) -> dict:
        """Put a visit off or skip it (``write(approval)``, with the request that allowed it, or None), or hold it
        until those a rule names agree (approvals/gate.py): nothing is written then, so the visit stays due
        on its first date and the work goes on."""
        past = self._past_limit(what, {"kind": visit["kind"], "node": visit["node"], "tasks": visit["tasks"],
                                       "original_due": visit["original_due"], "to": to, "reason": reason})
        due, name = visit["due"], visit["name"]
        context = {"task_ids": [t["id"] for t in visit["tasks"]],
                   "package_ids": [visit["node"]["id"]] if visit["kind"] == "package" else [],
                   "still": {"due": due, "original_due": visit["original_due"], "basis": visit["basis"]}}
        if what == "defer_visit":
            later = (date.fromisoformat(to) - date.fromisoformat(visit["original_due"])).days
            context |= {"deferred_days": max(later, 0), "says": [f"“{name}”: due {_long(to)}, was {_long(due)}"]}
        else:
            context["says"] = [f"“{name}”: the visit due {_long(due)} isn't held" + (
                f"; the next is {_long(to)}" if to else "")]
        return self.decide_one(what, context, change, visit["node"]["id"], write, past)

    def _law_check(self, visit: dict, legal_ok, verb: str) -> None:
        if not visit["law"] or legal_ok is True:
            return
        names = "; ".join(t["name"] + (f" ({t['reference']})" if t.get("reference") else "") for t in visit["law"][:5])
        more = f" and {len(visit['law']) - 5} more" if len(visit["law"]) > 5 else ""
        raise Invalid(f"A law, regulation or standard requires this: {names}{more}. Confirm that it may be {verb} "
                      "before going on.", agent="legal_ok: true, only when the person responsible says it may be.")

    # -- deferring

    def _new_date(self, visit: dict, to, to_reading) -> tuple[str, float | None]:
        """The date (and reading) a visit is put off to, checked."""
        given = [v for v in (to, to_reading) if v not in (None, "")]
        reading = visit["reading"]
        if len(given) != 1:
            raise Invalid("Say when it moves to: a date" + (" or a reading, not both." if reading else "."))
        value = None
        if to_reading not in (None, ""):
            if reading is None:
                raise Invalid(f"{visit['name']} is due on a date, not by a meter: give a date.")
            value = _number(to_reading, "reading", 0, MAX_AMOUNT)
            if value <= reading["now"]:
                raise Invalid(f"Pick a reading after {reading['now']:,.6g} {reading['unit']}, when it's due now.")
            if visit["kind"] == "package":
                found = self._cadence(visit["node"]).date_of(value)
                day = found and found.isoformat()
            else:
                task = {**visit["counted"], "deferral": None, "due_reading": value, "visits_counted": True}
                day = self._due_by(task, reading["interval"], reading["unit"])["next_due"]
            if day is None:
                raise Invalid("Nothing says when the meter gets to that reading: give a date instead.")
        else:
            day = _day(to, "new date")
        if day < self.today():
            raise Invalid("Pick today or a later date.")
        if value is None and day <= visit["due"]:
            raise Invalid(f"It's due on {_long(visit['due'])} now: pick a later date.")
        if visit["following"] and day >= visit["following"]:
            raise Invalid(f"The next one is due on {_long(visit['following'])}: pick a date before it, or skip this "
                          "one instead.")
        return day, value

    def defer_visit(self, target_id, to=None, reason="", to_reading=None, legal_ok=False) -> dict:
        """Put off the next visit of a task, a package or an open job to a later date (or reading), with
        why. Its original date is kept, with every deferral. Returns the visit as it is after."""
        self._need_work_management()
        visit = self._visit_at(target_id)
        wo = visit["work_order"]
        return self._put_visit_off(
            visit, to, reason, to_reading, legal_ok, lambda when: {"do": "visits.defer", "args": {
                "target_id": str(target_id), **when, "reason": reason, "legal_ok": legal_ok is True}},
            lambda: wo and wo["id"], lambda job: self.visit(target_id))

    def _put_visit_off(self, visit: dict, to, reason, to_reading, legal_ok, op, job, answer) -> dict:
        """Put a visit off, checked: refused, saying what to do, when it can't be. ``op(when)``: the change as it's
        kept while somebody has to agree; ``job()``: the id of the job it's put off on, if any, raised first where
        it has to be; ``answer(that id)``: what to give back."""
        reason = _text(reason, "reason", required=True)
        day, reading = self._new_date(visit, to, to_reading)
        self._law_check(visit, legal_ok, "deferred")

        def write(approval: str | None) -> dict:
            job_id = job()
            self._emit("visit.deferred", {
                **self._visit_ref(visit), "basis": visit["basis"], "original_due": visit["original_due"],
                "original_reading": visit["reading"] and visit["reading"]["original"],
                "on_time_until": visit["on_time_until"], "from": visit["due"], "to": day, "to_reading": reading,
                "reason": reason, "number": len(visit["deferrals"]) + 1, "on": self.today(), "by": self.actor,
                "approval": approval, "work_order_id": job_id})
            if visit["kind"] == "package":
                self.visits_follow(self._get(visit["node"]["id"], "WorkPackage"))
            return answer(job_id)

        when = {"to": day} if reading is None else {"to_reading": reading}
        return self._agreed("defer_visit", visit, day, reason, op(when), write)

    # -- raising its job by hand

    def raise_by_hand(self, position_id: str | None, title, type="corrective", task_id=None, due=None, notes="",
                      trade=None, item_id=None, location_id=None, include_positions=None, reason="",
                      legal_ok=False) -> dict:
        """Open a work order as someone asked for it (open_work_order). For a task on its dates, one due later
        than its visit puts that visit off: with the same checks and the same record as defer_visit, so it
        needs a ``reason``, and ``legal_ok`` when a law requires the task. Its date or an earlier one is free."""
        given = (position_id, title, type, task_id)
        rest = (notes, trade, item_id, location_id, include_positions)
        visit = self._visit_put_off_by(task_id, due)
        if visit is None:
            self.not_asked_for()  # approved to be put off, but its job has been raised or the visit held since
            return self.open_work_order(*given, due, *rest)
        if not str(reason or "").strip():
            raise Invalid(f"{visit['name']} is due on {_long(visit['due'])}. A later date defers that visit, which keeps "
                          "its original date: say why it's later, or use its date.", agent="reason: why it's deferred.")
        self.try_before_asking("defer_visit", lambda m: m.open_work_order(*given, visit["due"], *rest))
        kept = {"position_id": position_id, "type": type, "task_id": task_id, "due": due, "notes": notes,
                "trade": trade, "item_id": item_id, "location_id": location_id, "include_positions": include_positions}
        return self._put_visit_off(
            visit, due, reason, None, legal_ok, lambda when: {"do": "work_orders.open", "args": {
                "title": str(title or ""), **{k: v for k, v in kept.items() if v not in (None, "")}, "reason": reason, "legal_ok": legal_ok is True}},
            lambda: self.open_work_order(*given, visit["due"], *rest)["id"], self.work_order)

    def _visit_put_off_by(self, task_id, due) -> dict | None:
        """The visit that raising a task's job by hand for ``due`` would put off, or None: it's due no earlier,
        has its job already, or isn't on dates. A task in a package goes no later than its package's visit."""
        task = self.s.node(self.org, str(task_id or ""), "Task")
        if task is None or due in (None, "") or not work_management_on(self):
            return None
        day, entry = _day(due, "due date"), self._package_index().get(task["id"])
        if entry and not self.own_job_limit(task):
            own = self._task_view(task)["next_due"] if entry["active"] else None
            if own and day > own:
                raise Invalid(f"{task['name']} is done on the visits of {entry['root']['name']}, next on {_long(own)}: pick "
                              "that date or an earlier one, or defer that package's visit.",
                              agent=f"visits.defer {{target_id: '{entry['root']['id']}', to, reason}}")
            return None
        if self._open_wo_for(self.s.inn(self.org, task["id"], "FOR")):
            return None
        try:
            visit = self._visit_at(task["id"])
        except Invalid:
            return None
        return visit if day > max(visit["due"], visit["original_due"]) else None

    # -- skipping

    def skip_visit(self, target_id, reason="", legal_ok=False, passed_too=False) -> dict:
        """Don't hold the next visit of a task, a package or an open job, with why: the next one is the
        next in its pattern, and a job raised for it is cancelled. A task's others that have passed are
        missed with it. A package's stay owed: a new job is raised for them, unless they're skipped as
        well (``passed_too``). Returns the next visit, with ``skipped`` (what was)."""
        self._need_work_management()
        visit = self._visit_at(target_id)
        reason = _text(reason, "reason", required=True)
        self._law_check(visit, legal_ok, "skipped")
        wo = visit["work_order"]
        started = wo and self._job_started(wo)
        if started:
            raise Invalid(f"Job #{wo['number']} has started ({started}): close it with what was done, and mark what "
                          "wasn't.")
        passed_too = _flag_value(passed_too, "passed_too")
        through, reading, missed, following = self._skip_through(visit, passed_too)

        def write(approval: str | None) -> dict:
            self._emit("visit.skipped", {
                **self._visit_ref(visit), "basis": visit["basis"], "original_due": visit["original_due"],
                "original_reading": visit["reading"] and visit["reading"]["original"], "through": through,
                "through_reading": reading, "missed": missed, "reason": reason, "on": self.today(), "by": self.actor,
                "work_order_id": wo and wo["id"], "approval": approval})
            if wo:
                self._emit("work_order.cancelled", {"id": wo["id"], "on": self.today(), "reason": f"Skipped: {reason}"})
            if visit["kind"] == "package":
                self.visits_follow(self._get(visit["node"]["id"], "WorkPackage"))
            return {**self.visit(visit["node"]["id"]), "skipped": {
                "original_due": visit["original_due"], "missed": missed, "reason": reason,
                "work_order": wo and {"id": wo["id"], "number": wo["number"]}}}

        return self._agreed("skip_visit", visit, following, reason, {"do": "visits.skip", "args": {
            "target_id": str(target_id), "reason": reason, "legal_ok": legal_ok is True, "passed_too": passed_too}}, write)

    @staticmethod
    def _visit_ref(visit: dict) -> dict:
        return {f"{visit['kind']}_id": visit["node"]["id"]}

    def _skip_through(self, visit: dict, passed_too: bool = False) -> tuple[str, float | None, int, str | None]:
        """What a skip counts from: (the last date passed over, its reading, how many more visits had
        passed by then, the next visit). A task's others that are past already are missed too, so the next
        one is still to come; a package's only with ``passed_too``."""
        today = self.today()
        if visit["kind"] == "package":
            return self._skip_package_through(visit, today, passed_too)
        if visit["own_job"]:
            return visit["schedule_due"], None, 0, visit["following"]
        counted, reading = visit["counted"], visit["reading"]
        through = visit["schedule_due"] if reading is None and visit["schedule_due"] else visit["original_due"]
        interval, use_unit = self._use_limit(counted)
        at = reading["original"] if reading else self._reading_through(counted, use_unit, through)
        missed = 0
        while True:
            due, _, _ = self._first_limit(counted_after(counted, through, at))
            if due is None or due >= today or missed >= MAX_MISSED:
                return through, at, missed, due
            missed += 1
            through = due
            at = at + interval if reading else self._reading_through(counted, use_unit, through)

    def _reading_through(self, task: dict, unit: str | None, day: str) -> float | None:
        """A task's meter on ``day`` (read, or carried on at its recent rate), for a limit by use beside a
        calendar one; None when it has neither."""
        meter = _task_point(self.s, self.org, task) if unit else None
        return _estimate_reading(_readings(self.s, self.org, meter, self.tz), day)[0] if meter else None

    def _skip_package_through(self, visit: dict, today: str,
                              passed_too: bool) -> tuple[str, float | None, int, str | None]:
        root, reading = visit["node"], visit["reading"]
        through, at = visit["original_due"], reading and reading["original"]
        missed = 0
        if root["timing"] == "fixed":
            passed = visit["passed"]
            if passed and not passed_too:
                return through, at, 0, passed[0][0]
            yesterday = (date.fromisoformat(today) - timedelta(days=1)).isoformat()
            following = self._next_root_visit(root, max(through, yesterday))
            if not passed:
                return through, at, 0, following
            through, last = passed[-1]
            # How many visits of its pattern that is, so each has its place whatever was never owed between.
            if last is not None:
                return through, last, round((last - (at or 0.0)) / float(root["every"])), following
            return through, None, sum(1 for d in self._visits_since(root, visit["original_due"]) if d <= through), following
        while True:
            if at is not None:
                day = self._mark_day(root, at + float(root["every"]), "") or None
            else:
                day = self._into_season(root, self._step(root, through))
            if day is None or day >= today or missed >= MAX_MISSED:
                return through, at, missed, day
            missed += 1
            through, at = day, None if at is None else at + float(root["every"])

    # -- putting it back

    def put_visit_back(self, target_id) -> dict:
        """Take back the last deferral or skip of a task's or package's next visit: it's due when it was
        before that. A job cancelled by a skip isn't reopened: the visit is raised again as usual."""
        self._need_work_management()
        node = self.s.node(self.org, str(target_id or ""))
        if node is None:
            raise NotFound(str(target_id))
        skipped = self.own_job_skipped(node) if node["label"] == "Task" and node["id"] in self._package_index() else None
        visit = self._visit_at(target_id) if not skipped else {  # it's on its package's visits since
            "kind": "task", "node": node, "name": node["name"], "basis": _task_basis(node), "deferrals": [],
            "skip": skipped, "work_order": self._open_wo_for(self.s.inn(self.org, node["id"], "FOR"))}
        node, wo = visit["node"], visit["work_order"]
        last = (visit["deferrals"] or [None])[-1] or visit["skip"]
        if last is None:
            raise Invalid(f"{visit['name']}'s next visit hasn't been deferred or skipped.")
        if last["what"] == "skipped" and wo:
            raise Invalid(f"Job #{wo['number']} has been raised for the visit after it: close or cancel that first.")
        self._emit("visit.put_back", {
            **self._visit_ref(visit), "basis": visit["basis"], "was": last["what"],
            "due": last["from"] if last["what"] == "deferred" else last["original_due"], "on": self.today(),
            "by": self.actor, "work_order_id": wo["id"] if wo and last["what"] == "deferred" else None})
        if visit["kind"] == "package":
            self.visits_follow(self._get(node["id"], "WorkPackage"))
        return self.visit(node["id"])

    # -- reading it

    def visit(self, target_id) -> dict:
        """The next visit of a task, a package or an open job, for the defer and skip dialogs: {can, why
        (when it can't be moved: then only that, ``record``, what moved a finished job, and ``settings``), kind, id, name, original_due, due, original_reading?, reading?, unit?,
        moved, deferrals, count, last_skipped, before (the next in its pattern: a new date comes
        before it), after_skip (when the next one is if this is skipped), skip_misses (how many have passed
        since and are missed with it), passed (a package's that have passed since and stay owed unless they're
        skipped too: {count, first, last, after: the next one then}), law: [{id, name, reference}],
        work_order, started, settings (visit_settings)}."""
        if not work_management_on(self):
            return {"can": False, "why": str(work_orders_off(self))}
        try:
            visit = self._visit_at(target_id)
        except Invalid as err:
            return {"can": False, "why": str(err), **self._not_moving(str(target_id))}
        wo, reading, skip = visit["work_order"], visit["reading"], visit["skip"]
        _, _, missed, following = self._skip_through(visit)
        passed = visit.get("passed") or []
        joined = self.wo_visit(wo) if wo else self._package_visit(visit["node"], visit["original_due"]) \
            if visit["kind"] == "package" else None
        joined = joined if joined and joined["moved"] == "joined" else None
        moved = "deferred" if visit["deferrals"] else "joined" if joined else "non_working" \
            if visit["due"] != visit["original_due"] and not (wo and not wo.get("visit")) else None
        return {"can": True, "why": None, "kind": visit["kind"], "id": visit["node"]["id"], "name": visit["name"],
                "original_due": visit["original_due"], "due": visit["due"],
                "on_time_until": visit["on_time_until"], "moved": moved,
                "by_law": visit["by_law"] if moved == "non_working" else None, "with": joined and joined["with"],
                "original_reading": reading and reading["original"], "reading": reading and reading["now"],
                "unit": reading and reading["unit"],
                "deferrals": _shown(visit["deferrals"]), "count": len(visit["deferrals"]),
                "last_skipped": skip and {k: skip.get(k) for k in ("original_due", "reason", "on", "by", "missed")},
                "before": visit["following"], "after_skip": following, "skip_misses": missed,
                "passed": passed and {"count": len(passed), "first": passed[0][0], "last": passed[-1][0],
                                      "after": self._skip_through(visit, True)[3]} or None,
                "law": [{"id": t["id"], "name": t["name"], "reference": t.get("reference", "")} for t in visit["law"]],
                "work_order": wo and {"id": wo["id"], "number": wo["number"]},
                "started": bool(wo and self._job_started(wo)),
                "settings": None if visit.get("own_job") else self.visit_settings(visit["node"]["id"])}

    def _not_moving(self, target_id: str) -> dict:
        """What there is to say of a target with no visit to move: a job's record of what moved it, and a
        task's or package's settings (a design's own have no jobs to raise)."""
        node = self.s.node(self.org, target_id) or {}
        if node.get("label") == "WorkOrder":
            return {"record": self.wo_visit(node)}
        on = _subject(self.s, self.org, node) if node.get("label") == "Task" else None
        if on and on["id"] in self._design_ids():
            return {}
        try:
            return {"settings": self.visit_settings(target_id)}
        except Invalid:  # retired, or done on its package's visits
            return {}

    def visit_history(self, target_id, limit: int = 50) -> dict:
        """Every visit of a task or a package that was held, skipped, covered or is open, newest first: {visits:
        [{original_due, due, outcome (on_time, late, skipped, covered, open), done_on, deferrals, reason, by, on,
        missed, work_order, covered_by? (the bigger package's visit: {id, name, on, work_order})}], on_time, late,
        skipped, covered}. Outcomes go by the original window."""
        node = self.s.node(self.org, str(target_id or ""))
        if node is None or node["label"] not in ("Task", "WorkPackage"):
            raise NotFound(str(target_id))
        packaged = node["label"] == "WorkPackage"
        if packaged:
            node = self._package_chain(node)[-1]
        tol = self._tolerance_days(node) if packaged else 0
        rows = []
        for w in self.s.inn(self.org, node["id"], "RAISED_FROM" if packaged else "FOR"):
            if w["label"] != "WorkOrder" or w["status"] == "cancelled" or not (w.get("visit_on") or w.get("due")):
                continue
            visit = self.wo_visit(w) or {}
            own = visit.get("original_due") or w.get("visit_on") or w["due"]
            until = visit.get("on_time_until") or (date.fromisoformat(own) + timedelta(days=tol)).isoformat()
            done = w.get("closed")
            rows.append({"original_due": own, "due": visit.get("due") or w.get("due"), "done_on": done,
                         "outcome": "open" if not done else "on_time" if done <= until else "late",
                         "deferrals": visit.get("deferrals") or [], "reason": None, "by": None, "on": None, "missed": 0,
                         "work_order": {"id": w["id"], "number": w["number"]}})
        waiting: list[dict] = []
        for e in _standing(node.get("visit_changes")):
            if e["what"] == "deferred":
                waiting.append(e)
                continue
            rows.append({"original_due": e["original_due"], "due": None, "done_on": None, "outcome": "skipped",
                         "deferrals": _shown([d for d in waiting if d["original_due"] == e["original_due"]]),
                         "reason": e["reason"], "by": e.get("by"), "on": e["on"], "missed": int(e.get("missed") or 0),
                         "work_order": None})
            waiting = []
        for e in self.covers_on_record(node) if packaged else []:
            rows.append({"original_due": e["original_due"], "due": None, "done_on": None, "outcome": "covered", "deferrals": [],
                         "reason": None, "by": e.get("by"), "on": e["day"], "missed": 0, "covered_by": self.cover_view(e),
                         "work_order": None})
        rows.sort(key=lambda r: (r["original_due"], r["done_on"] or r["on"] or "9999"), reverse=True)
        return {"visits": rows[:max(1, min(int(limit or 50), 500))], "total": len(rows),
                **{k: sum(1 + (r["missed"] if k == "skipped" else 0) for r in rows if r["outcome"] == k)
                   for k in ("on_time", "late", "skipped", "covered")}}
