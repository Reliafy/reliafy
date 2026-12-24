"""What the next one counts from: the day it was done, or the plan's dates (Dec 2026).

A task every 12 months, due 2 Jan and done on 31 Dec, is due again either way round:

* **The day it was done** (``done``, the default): 31 Dec a year on. Taken at its word, whatever moved
  the visit and why;
* **The plan's dates** (``plan``): 2 Jan a year on. The dates are the ones it has when this is chosen,
  every interval on from there, and a visit done early or late doesn't move them. By use the same goes
  for its readings: due at 100 h and done at 95 h or 130 h, it's next due at 200 h. Each limit of a
  two-limit task ("500 h or 12 months") keeps its own.

A work package has had the choice all along, as its ``timing`` (``fixed``: the plan's dates;
``from_last_visit``: the day it was done), and a task in a package follows it. One taken out of its
package goes on counting the same way, from the visit it was last done on. The words are the same
on both (``HEADING``, ``WORDS``). A task on a calendar pattern keeps its pattern's dates; one at planned
shutdowns, or raised only by an event, always counts from the day it was done: neither has the choice.

On the plan's dates:

* **More than one passed**: it's due on the first one owed, with one job, and the next is the first of
  its dates after the day it's done.
* **Done early**: the visit it was done for is dealt with when it was done on its own job, or one that says it
  did it as well ("This also did"), in the half interval before the date, or (however it was recorded) in the
  last tenth of the interval before it, as a package by operating hours goes. Earlier than that it was
  something else, and the date stands.
* **Put off or skipped**: the plan's dates don't move (visit_moves.py).
* **A date set for it** ("next due 1 March") moves the plan: its dates go on from that one.
* **An item replaced** keeps the dates, unless the task says it restarts (restart.py): then they count
  from the fitting.
* **Restarted** by another task's job or by hand (restart_links.py): its dates count from the restart, and
  its reading, from then on. Done with another job ("This also did") is a doing like any other: they stay.
* **Required by law**: the same two choices. When the next date is more than an interval after the day it
  was done, the task says so (:meth:`PlanDateOps.later_by_plan`); nothing is refused.

New events (older logs replay unchanged):

* ``task.counts_from_set {id, counts_from, plan}``: ``counts_from`` plan, or None (the day it was done).
  ``plan`` is where its dates count from: {on (when it was chosen), date, first (the date is itself a due
  date), reading, unit, point_id, first_due, rescheduled_on, restart?}: the last three as they were, so a
  date set or a restart since is known. Written again when someone says it was last done before they began;
* ``task.done_for {id, done, date, reading}``: done on ``done`` before the plan's date (or reading) it was
  for, on its own job or one that did it as well. It stands while the task was last done then.
"""

from __future__ import annotations

import math
from datetime import date

from backend.maintenance.core.dates_costs import add_interval, date_text
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import _day, _list
from backend.maintenance.core.limits import _DAYS_PER, MAX_ITEMS
from backend.maintenance.core.measurements import (
    _is_calendar, _norm_unit, _on_event_only, _reading_at, _readings, _subject, _task_point, _use_unit,
)
from backend.maintenance.core.terms import SCHEDULED_OUTCOMES
from backend.maintenance.projectors.tasks import _first_due
from backend.maintenance.restart_visits import in_force
from backend.maintenance.restart_links import mark_key
from backend.maintenance.store import GraphStore
from backend.maintenance.task_copy import emit_settings
from backend.maintenance.working_days import LAW

CHOICES = ("done", "plan")
HEADING = "The next one counts from"
WORDS = {"done": "The day it was done", "plan": "The plan's dates"}
#: A package's timing in the same words.
OF_TIMING = {"fixed": "plan", "from_last_visit": "done"}
#: How long before a date, as a share of the interval, the work still counts as that visit's: on the job
#: raised for it, and otherwise.
EARLY_ON_ITS_JOB, EARLY = 0.5, 0.1


def _counts_from_set(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"counts_from": p.get("counts_from"), "plan": p.get("plan")})


def _done_for(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"done_for": {"done": p["done"], "date": p.get("date"), "reading": p.get("reading")}})


PROJECTORS = {"task.counts_from_set": _counts_from_set, "task.done_for": _done_for}


# -- the plan's dates, worked out ("plan" below: a counted task's ``plan_from``)

def choice(value, blank: str = "done") -> str:
    """What someone gave for the setting, as ``done`` or ``plan``: either word, or the words on the screen
    (an import's column). Blank: ``blank``."""
    text = " ".join(str(value or "").lower().replace("’", "'").split())
    if not text:
        return blank
    for key, words in WORDS.items():
        if text in (key, words.lower(), words.lower().removeprefix("the ")):
            return key
    raise Invalid(f"{HEADING}: {WORDS['done'].lower()} (done) or {WORDS['plan'].lower()} (plan); got “{str(value)[:60]}”.")


def _mark(plan: dict, interval: float, unit: str, k: int) -> str | None:
    """The plan's date ``k`` intervals on, each counted from the first (31 Jan, 28 Feb, 31 Mar)."""
    return plan["date"] if k == 0 else add_interval(plan["date"], k * float(interval), unit)


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def dates_beside(plan: dict, interval: float, unit: str, day: str | None) -> tuple[str | None, str | None]:
    """The plan's dates each side of ``day``: (the last on or before it, the first after it). With no day,
    its first date."""
    first = 0 if plan["first"] else 1
    if day is None:
        return (None if plan["first"] else plan["date"]), _mark(plan, interval, unit, first)
    span = float(interval) * _DAYS_PER[_norm_unit(unit) or "days"]
    k = max(first, int(_days(plan["date"], day) / span) - 2)
    found = _mark(plan, interval, unit, k)
    while found is not None and found <= day:
        k += 1
        found = _mark(plan, interval, unit, k)
    return (_mark(plan, interval, unit, k - 1) if k > 0 else None), found


def next_date(plan: dict, interval: float, unit: str) -> str | None:
    """The first of the plan's dates that hasn't been dealt with."""
    before, after = dates_beside(plan, interval, unit, plan["through"])
    if after is None or not plan["done"]:
        return after
    span = _days(before, after) if before else float(interval) * _DAYS_PER[_norm_unit(unit) or "days"]
    if _days(plan["through"], after) <= EARLY * span:
        return dates_beside(plan, interval, unit, after)[1]
    return after


def dealt_with(plan: dict, interval: float, unit: str) -> str | None:
    """The last day the plan has been dealt with to: the one it was last done or passed over on, or the date
    after it that it was done for."""
    due = next_date(plan, interval, unit)
    before = due and dates_beside(plan, interval, unit, add_interval(due, -1, "days"))[0]
    if plan["through"] is None:
        return add_interval(plan["date"], -1, "days") if plan["first"] else None
    return max(plan["through"], before or "")


def next_reading(plan: dict, interval: float, readings: list[dict]) -> float:
    """The first of the plan's readings that hasn't been dealt with."""
    start = plan["reading"]
    if start is None:
        start = _reading_at(readings, plan["reading_on"])
    if start is None:
        start = readings[0]["value"]
    through = plan["through_reading"]
    if through is None and plan["through"]:
        through = _reading_at(readings, plan["through"])
    if through is None:
        through = start
    k = max(1, math.floor((through - start) / interval + 1e-9) + 1)
    if plan["done"] and start + k * interval - through <= EARLY * interval + 1e-9:
        k += 1
    return start + k * interval


def interval_due(task: dict, interval: float, unit: str) -> str | None:
    """A calendar interval's next date: the plan's, or one interval from when it was last done (or made)."""
    plan = task.get("plan_from")
    return next_date(plan, interval, unit) if plan else \
        add_interval(task.get("last_done") or task["start"], interval, unit)


def counted_after(counted: dict, day: str | None, reading: float | None) -> dict:
    """``counted`` as it would be with the visits up to ``day`` (and ``reading``) dealt with."""
    out = {**counted, "last_done": day, "last_done_reading": reading, "first_due": None, "deferral": None,
           "due_reading": None, "visits_counted": True}
    if counted.get("plan_from"):
        out["plan_from"] = {**counted["plan_from"], "through": day, "through_reading": reading, "done": False}
    return out


def _calendar_limit(task: dict) -> tuple[float, str] | None:
    """The task's limit on the calendar, (interval, unit): its own, else its second one."""
    if _is_calendar(task["unit"]):
        return task["interval"], task["unit"]
    also = task.get("also_unit")
    return (task["also_interval"], also) if also and _is_calendar(also) else None


def as_planned(counted: dict) -> dict:
    """``counted`` with its next visit on its own date, whatever it's been put off to."""
    return {**counted, "deferral": None, "due_reading": None, "visits_counted": True}


def _restarted(task: dict) -> dict | None:
    """The restart by another job or by hand (restart_links.py) that a task's plan's dates count from: the
    one it has, unless they were chosen after it, or a date has been set since. A job that did it as well is
    a doing, not a restart."""
    mark = task.get("restart")
    if not mark or task.get("first_due") or (mark.get("cause") or {}).get("kind") == "also_did" \
            or mark_key(task) == task["plan"].get("restart"):
        return None
    return mark


def _again_from(plan: dict, day: str, reading: float | None) -> dict:
    """The plan's dates started again from ``day``, with the meter at ``reading`` (None: read then)."""
    out = {**plan, "date": day, "first": False, "reading": reading, "reading_on": day}
    return out if (plan["through"] or "") > day else out | {"through": day, "through_reading": reading, "done": False}


def from_node(task: dict) -> dict:
    """A task on the plan's dates as its schedule counts it, from its own record alone (a light read);
    itself when it isn't."""
    if task.get("counts_from") != "plan" or "plan_from" in task or task.get("rule") or _on_event_only(task):
        return task
    plan, done, kept = task["plan"], task.get("last_done"), task.get("done_for") or {}
    through, reading = done, task.get("last_done_reading")
    if done and kept.get("done") == done:
        through = max(done, kept.get("date") or done)
        reading = reading if kept.get("reading") is None else max(reading or 0.0, kept["reading"])
    # A date set for it since is where its dates go on from.
    moved = (task.get("first_due"), task.get("rescheduled_on")) != (plan.get("first_due"), plan.get("rescheduled_on"))
    first = task.get("first_due") if moved else None
    found = {"date": first or plan["date"], "first": bool(first or plan.get("first")), "through": through,
             "done": bool(done), "reading": plan.get("reading"), "reading_on": plan["date"], "through_reading": reading}
    mark = _restarted(task)
    if mark:
        found = _again_from(found | {"through": done, "through_reading": task.get("last_done_reading")}
                            if (done or "") <= mark["from"] else found, mark["from"], mark.get("reading"))
    return {**task, "plan_from": found}


def _over_text(due: str, interval: float, unit: str, done: str) -> str | None:
    """"Next due 2 Jan 2028: 12 months and 2 days after it was done.", or None when that's no more than an
    interval after it."""
    norm = _norm_unit(unit) or "days"
    own = add_interval(done, interval, norm)
    over = _days(own, due) if own else 0
    if over <= 0:
        return None
    span = f"{interval + over:g} days" if norm == "days" else \
        f"{interval:g} {norm[:-1] if interval == 1 else norm} and {over} day{'' if over == 1 else 's'}"
    return f"Next due {date_text(due, 'exact')}: {span} after it was done."


def _over_reading(due: float | None, interval: float, unit: str, read: float | None) -> str | None:
    if due is None or read is None or due - read <= interval + 1e-9:
        return None
    word = "h" if _norm_unit(unit) == "hours" else unit
    return f"Next due at {due:,.6g} {word}: {due - read:,.6g} {word} after it was done."


class PlanDateOps:
    """What a task's next one counts from (methods added to ``Maintenance``)."""

    def counts_from(self, task: dict) -> dict:
        """What the task's next one counts from: {value (done or plan), words, choice (whether it's the task's
        to choose), why (when it isn't), package (the one it follows), plan (on the plan's dates by its own
        choice: where they count from, {date, first: whether that's one of them, reading})}."""
        entry = self._package_index().get(task["id"]) if not task.get("retired") else None  # paused or not
        own = "plan" if task.get("counts_from") == "plan" else "done"
        package = why = None
        if _on_event_only(task):
            own, why = "done", "It's raised by its trigger, and counts from the day it was done."
        elif entry:
            root = entry["root"]
            own = OF_TIMING.get(root["timing"], "plan")
            package, why = {"id": root["id"], "name": root["name"]}, f"It follows its package, {root['name']}."
        elif (task.get("rule") or {}).get("kind") == "shutdowns":
            own, why = "done", "At shutdowns it counts from the day it was done."
        elif task.get("rule"):
            own, why = "plan", "Its pattern sets its dates."
        elif task.get("while_stored") == "pause":
            own, why = "done", "It pauses while its item isn't fitted, so it counts from the day it was done."
        plan = self.restarted(task).get("plan_from") if why is None and own == "plan" else None
        return {"value": own, "words": WORDS[own], "choice": why is None, "why": why, "package": package,
                "plan": plan and {k: plan[k] for k in ("date", "first", "reading")}}

    def set_task_counts_from(self, task_id: str, value) -> dict:
        """What the next one counts from: the day it was done (``done``) or the plan's dates (``plan``, from the
        date it has now). Nothing it's due on now moves."""
        task = self._get(task_id, "Task")
        if task.get("retired"):
            raise Invalid("That task has been retired.")
        want = choice(value)
        if self._counting_changes(task, want):
            self._emit("task.counts_from_set", {"id": task["id"], "counts_from": "plan" if want == "plan" else None,
                                                "plan": self._plan_now(task) if want == "plan" else None})
        return self._task_view(self._get(task["id"], "Task"))

    def _counting_changes(self, task: dict, want: str) -> bool:
        """Whether counting from ``want`` changes the task; refused when it has no choice."""
        now = self.counts_from(task)
        if want == now["value"]:
            return False
        if now["package"]:
            raise Invalid(f"{now['why']} Change what that package counts from instead.",
                          agent=f"packages.update {{package_id: '{now['package']['id']}', timing: "
                                f"'{'fixed' if want == 'plan' else 'from_last_visit'}'}}")
        if not now["choice"]:
            raise Invalid(f"{task['name']} has no choice of what it counts from. {now['why']}")
        return True

    def decision_counts_from(self, mode_id: str, decision, task_id=None) -> list:
        """What a failure mode's decision says its scheduled tasks' next ones count from, in order (None where
        it says nothing), checked before anything is written; [] when it says nothing at all."""
        if not isinstance(decision, dict):
            return []
        members = decision.get("outcomes") if isinstance(decision.get("outcomes"), list) else None
        members = [x for x in members or [decision] if isinstance(x, dict) and x.get("outcome") in SCHEDULED_OUTCOMES]
        given = [choice(x["counts_from"]) if x.get("counts_from") else None for x in members]
        if members and given[0] is None and decision.get("counts_from"):
            given[0] = choice(decision["counts_from"])
        if not any(given):
            return []
        have = {t["id"]: t for t in self._mode_tasks(mode_id)}
        for i, (x, want) in enumerate(zip(members, given)):
            named = x.get("task_id") or (task_id if i == 0 else None)
            known = [self._get(str(named), "Task")] if named else \
                [t for t in have.values() if t.get("outcome") == x["outcome"]]
            if want and len(known) == 1:
                self._counting_changes(known[0], want)
        return given

    def give_settings(self, task_id: str, want: dict, have: dict | None = None) -> None:
        """A copied task's settings (task_copy.py), with what its next one counts from: the plan's dates are
        the copy's own, from the date it has."""
        emit_settings(self._emit, task_id, want, have)
        value = want.get("counts_from")
        if value != (have or {}).get("counts_from"):
            self._emit("task.counts_from_set", {"id": task_id, "counts_from": value, "plan":
                                                self._plan_now(self._get(task_id, "Task")) if value else None})

    def plan_from_record(self, task_id: str) -> None:
        """After someone says when a task was last done: on the plan's dates, a record from before they began
        (one made today, then said to be last done in March) is where they count from."""
        task = self._get(task_id, "Task")
        plan = task.get("plan") or {}
        if task.get("counts_from") == "plan" and not plan.get("first") and (task.get("last_done") or "9") <= plan["date"]:
            new = self._plan_now(task)
            if {**new, "on": plan["on"]} != plan:
                self._emit("task.counts_from_set", {"id": task_id, "counts_from": "plan", "plan": new})

    def count_as_packaged(self, root: dict, task_ids, skipped: dict[str, dict]) -> None:
        """Tasks that have just left a package (``root``: its top one) go on counting from what its visits did:
        on the plan's dates, from the one each was last done on; and from the package's restart, when that's
        later than anything of the task's own. A visit it was on that was skipped (``skipped``: from
        skipped_on_visits, before it left) stays skipped."""
        want, last, again = OF_TIMING.get(root["timing"], "plan"), self._package_state(root)["last"] or {}, in_force(root)
        for task_id in task_ids:
            task = self.s.node(self.org, task_id, "Task")
            if task is None or task.get("retired"):
                continue
            if again and again["from"] > max(task.get("last_done") or "", (task.get("restart") or {}).get("from") or ""):
                mark = (root.get("restarts") or [{}])[-1]
                # Its words name the job that restarted the package, whose own record stays as it was.
                cause = {k: v for k, v in (mark.get("cause") or {"kind": "by_hand"}).items() if k != "work_order_id"}
                self._emit_restart({"kind": "task", "id": task_id, "cause": cause}, again["from"], mark.get("reason", ""))
                task = self._get(task_id, "Task")
            now, passed = self.counts_from(task), skipped.get(task_id)
            if passed and passed["on"] <= (task.get("last_done") or ""):
                passed = None  # done since, on a job of its own
            if now["choice"] and now["value"] != want:
                plan = self._plan_now(task) if want == "plan" else None
                if plan and passed:  # the skipped visit's day is one of the plan's own
                    plan |= {"date": passed["on"], "first": True} | (
                        {"reading": passed["reading"] - self._use_limit(task)[0]} if passed["reading"] is not None else {})
                elif plan and not plan["first"] and last.get("visit_on") and plan["date"] == last.get("closed"):
                    plan |= {"date": last["visit_on"]} | (
                        {"reading": float(last["visit_hours"])} if last.get("visit_hours") is not None else {})
                self._emit("task.counts_from_set", {"id": task_id, "counts_from": "plan" if plan else None, "plan": plan})
            if passed and now["choice"]:
                self.carry_skip(task_id, passed)

    def _plan_now(self, task: dict) -> dict:
        """The plan's dates as the task's schedule has them today: they count from what it counts from now."""
        counted = self.restarted({**task, "counts_from": None})
        first, unit, reading, meter = _first_due(counted), _use_unit(task), None, None
        if unit:
            meter = _task_point(self.s, self.org, task)
            reading = counted.get("last_done_reading")
            if reading is None and meter is not None:
                readings = _readings(self.s, self.org, meter, self.tz)
                reading = _reading_at(readings, counted.get("last_done") or counted["start"]) if readings else None
                reading = readings[0]["value"] if reading is None and readings else reading
        return {"on": self.today(), "date": first or counted.get("last_done") or counted["start"], "first": bool(first),
                "reading": reading, "unit": unit, "point_id": meter and meter["id"],
                "first_due": task.get("first_due"), "rescheduled_on": task.get("rescheduled_on")} \
            | ({"restart": mark_key(task)} if task.get("restart") else {})

    def on_plan(self, task: dict, counted: dict) -> dict:
        """``counted`` (a task as its schedule counts it: restart.py) with the plan's dates in it, when they're
        what its next one counts from: ``plan_from``, and the last of them dealt with as when it was last
        done, for whatever steps on from there."""
        if task.get("counts_from") != "plan" or task.get("rule") or _on_event_only(task) \
                or task.get("while_stored") == "pause" or (self._package_index().get(task["id"]) or {}).get("active"):
            return counted
        plan = {**from_node({**counted, "first_due": task.get("first_due")})["plan_from"]}
        meter = _task_point(self.s, self.org, task) if _use_unit(task) else None
        if (task["plan"].get("unit"), task["plan"].get("point_id")) != (_use_unit(task), meter and meter["id"]):
            # Another meter now: where that one was on the plan's own date.
            plan["reading"] = counted.get("last_done_reading") if counted.get("last_done") == plan["date"] else None
        if counted.get("skip"):
            plan["done"] = False  # passed over, not done
        fitted = self._plan_fitted_on(task, plan)
        if fitted:
            plan = _again_from(plan, fitted, None)
        base, by_date = plan["through"], _calendar_limit(task)
        if base and by_date:
            due = next_date(plan, *by_date)
            base = (due and dates_beside(plan, *by_date, add_interval(due, -1, "days"))[0]) or base
        return {**counted, "last_done": base, "first_due": _first_due(counted), "plan_from": plan}

    def own_date(self, counted: dict) -> str | None:
        """When a task's next visit is due whatever it's been put off to (``counted``: from restarted)."""
        return self._first_limit(as_planned(counted))[0]

    def due_after(self, task: dict, day: str) -> str | None:
        """A calendar task's date after ``day``, one of its own: the plan's next, else one interval on."""
        plan = self.restarted(task).get("plan_from")
        if plan is None:
            return add_interval(day, task["interval"], task["unit"])
        return dates_beside(plan, task["interval"], task["unit"], day)[1]

    def _plan_fitted_on(self, task: dict, plan: dict) -> str | None:
        """The day a new item starts the plan's dates again from: the last one fitted at the task's position,
        or one it's inside, after the day they count from, whenever it was recorded (one that past work brought
        in says went in moves nothing: imports/orders.py). A date set for it stands until something is fitted
        after the day it was set. None when nothing has been, or the task keeps its
        dates on a replacement (the default for one on the plan's dates)."""
        if self.task_on_replace(task)["value"] != "restart":
            return None
        subject = _subject(self.s, self.org, task)
        if subject is None or subject.get("label") != "Position":
            return None
        since = plan["date"] if not plan["first"] else \
            task.get("rescheduled_on") or task["plan"].get("rescheduled_on") or task["start"]
        days = [str(f["from"])[:10] for pid in (subject["id"], *self._ancestor_ids(subject["id"]))
                for f in self._fitments_at(pid) if f.get("from") and not f.get("voided") and not f.get("past_work")]
        return max((d for d in days if d > since), default=None)

    # -- closing its job

    def _counted_as_done(self, work_order_id: str, task_ids, restarts=None) -> list[str]:
        """The tasks of a job being closed, or that it did as well (``restarts``: also_did), that are to count
        from the day it was done instead, checked."""
        ids = [str(x) for x in _list(task_ids or [], "tasks", MAX_ITEMS)]
        on_job = {t["id"]: t for t in [*self.s.out(self.org, work_order_id, "FOR"), *self._did_too(restarts)]}
        for tid in ids:
            if tid not in on_job:
                raise Invalid("count_from_done names tasks on this work order, or ones it also did (restarts: also_did).")
            now = self.counts_from(on_job[tid])
            if not now["choice"] and now["value"] == "plan":
                raise Invalid(f"{on_job[tid]['name']} keeps its dates. {now['why']}")
        return [tid for tid in ids if on_job[tid].get("counts_from") == "plan"]

    def _did_too(self, restarts) -> list[dict]:
        """The tasks a close says it also did (``restarts``: its argument, checked by _close_restarts)."""
        ids = restarts.get("also_did") if isinstance(restarts, dict) else None
        found = [self.s.node(self.org, str(x), "Task") for x in ids] if isinstance(ids, (list, tuple)) else []
        return [t for t in found if t is not None and not t.get("retired")]

    def plan_visits(self, work_order_id: str, also_did=()) -> dict:
        """Before a job is closed: what each of its tasks on the plan's dates is due at, by the limit it was
        raised for, and each task it did as well (``also_did``, ids): {task id: {date} or {reading}}."""
        out = {}
        for task in (*self.s.out(self.org, work_order_id, "FOR"), *(self._get(tid, "Task") for tid in also_did)):
            counted = self.restarted(task)
            if not counted.get("plan_from"):
                continue
            due, unit, lim = self._first_limit(as_planned(counted))
            interval = float(task["interval"] if unit == task["unit"] else task["also_interval"])
            if due and _is_calendar(unit):
                out[task["id"]] = {"date": due, "span": interval * _DAYS_PER[_norm_unit(unit)]}
            elif lim.get("due_at_reading") is not None:
                out[task["id"]] = {"reading": lim["due_at_reading"], "span": interval}
        return out

    @staticmethod
    def _done_early(was: dict | None, day: str, read: float | None) -> dict:
        """What a job closed on ``day`` with the meter at ``read`` has dealt with ahead of time (``was``: from
        plan_visits): {done, date, reading}, both None when it wasn't early, or so early it was something else."""
        at, reading = (was or {}).get("date"), (was or {}).get("reading")
        if at is not None and not 0 < _days(day, at) <= EARLY_ON_ITS_JOB * was["span"]:
            at = None
        if reading is not None and (read is None or not 0 < reading - read <= EARLY_ON_ITS_JOB * was["span"]):
            reading = None
        return {"done": day, "date": at, "reading": reading}

    def note_done_for(self, visits: dict, day: str) -> None:
        """After it's closed: a task done before the plan's date (or reading) its job was for has dealt with
        that one (task.done_for)."""
        for task_id, was in visits.items():
            task = self.s.node(self.org, task_id)
            if not task or task.get("last_done") != day:
                continue
            early = self._done_early(was, day, task.get("last_done_reading"))
            if early["date"] is not None or early["reading"] is not None:
                self._emit("task.done_for", {"id": task_id, **early})

    # -- required by law

    def later_by_plan(self, task: dict) -> dict | None:
        """For a task required by law on the plan's dates: its next one when that's more than an interval after
        the day it was done: {text ("Next due 2 Jan 2028: 12 months and 2 days after it was done."), next_due,
        if_done (when it would be, counted from the day it was done)}. None otherwise."""
        if task.get("source") != LAW or task.get("counts_from") != "plan" or not task.get("last_done"):
            return None
        counted = self.restarted(task)
        if not counted.get("plan_from") or counted.get("skip"):
            return None
        due, unit, lim = self._first_limit(as_planned(counted))
        instead = self._first_limit(as_planned(self.restarted({**task, "counts_from": None})))[0]
        if not due or not instead or due <= instead:
            return None
        interval = float(task["interval"] if unit == task["unit"] else task["also_interval"])
        text = _over_text(due, interval, unit, task["last_done"]) if _is_calendar(unit) else \
            _over_reading(lim.get("due_at_reading"), interval, unit, task.get("last_done_reading"))
        return {"text": text, "next_due": due, "if_done": instead} if text else None

    def after_closing(self, work_order_id: str, on=None) -> dict:
        """Before a job is closed as done on ``on`` (default today): its tasks required by law whose next date
        would be more than an interval after that day: {on, later: [{task_id, name, text, next_due, if_done,
        package}]}. ``package``: the one whose dates it follows (None: the choice is the task's own)."""
        wo = self._get(str(work_order_id or ""), "WorkOrder")
        day, visits, later = _day(on, today=self.today()), self.plan_visits(wo["id"]), []
        for task in self.s.out(self.org, wo["id"], "FOR"):
            if task.get("source") != LAW:
                continue
            entry = self._package_index().get(task["id"])
            if entry and wo.get("visit_on"):
                found = self._later_in_package(task, entry, wo, day)
            else:
                found = self._later_if_done(task, visits, day)
            if found:
                later.append({"task_id": task["id"], "name": task["name"], "package": None, **found})
        return {"on": day, "later": later}

    def _later_if_done(self, task: dict, visits: dict, day: str) -> dict | None:
        read = self._reading_through(task, _use_unit(task), day)
        return self.later_by_plan({**task, "last_done": day, "last_done_reading": read,
                                   "done_for": self._done_early(visits.get(task["id"]), day, read)})

    def later_also_did(self, work_order_id: str, restarts, day: str) -> list[dict]:
        """``after_closing`` for the tasks a job being closed also did, those it's their own to choose."""
        tasks = [t for t in self._did_too(restarts) if t.get("source") == LAW and self.counts_from(t)["choice"]]
        visits, out = self.plan_visits(work_order_id, [t["id"] for t in tasks]) if tasks else {}, []
        for task in tasks:
            found = self._later_if_done(task, visits, day)
            if found:
                out.append({"task_id": task["id"], "name": task["name"], "package": None, **found})
        return out

    def _later_in_package(self, task: dict, entry: dict, wo: dict, day: str) -> dict | None:
        pkg, root = entry["package"], entry["root"]
        if root["timing"] != "fixed" or root["unit"] == "hours" or not _is_calendar(task["unit"]) or task.get("rule"):
            return None
        due = self._later_visit(root, pkg, entry["member"], max(day, wo.get("covers_to") or wo["visit_on"]))
        text = due and _over_text(due, float(task["interval"]), task["unit"], day)
        return {"text": text, "next_due": due, "if_done": add_interval(day, task["interval"], task["unit"]),
                "package": {"id": root["id"], "name": root["name"]}} if text else None
