"""Each planned visit due in a period, judged against its own window as the window was then.

A visit is the next time a task on its own, or a work package, was due: raised as a job, skipped, or owed
with no job yet. What came of it:

* ``on_time``: done inside its own window. A task's is its due date (or the working day it was moved to). A
  package's is its date and the days after it the package allowed **on that date**: a window widened since
  doesn't make an old visit on time. Days the package was paused, or out of season, don't count. With a
  window in hours, its reading and the hours after it, by the counter on the day it was done;
* ``deferred``: deferred, with a reason, and done after its own window (or not done yet, and past it). Not on
  time, whoever agreed to it, but told apart from work that was simply late. ``missed_new`` says it wasn't done
  by its new date either. One deferred and done inside its own window all the same was on time;
* ``late``: done after its window, or not done and past it, with nothing said about it;
* ``skipped``: passed over, with a reason: missed;
* ``waiting``: not done, and still inside its window. Not counted yet;
* ``unjudged``: nothing says which, and why.

**Visits that passed while an earlier job was still open** are visits too: closing that job dealt with them,
so each is judged by the day it was closed. Known only for dates the plan has now (a package on fixed dates,
a task on a pattern or the plan's dates); for a job from before its dates last changed, only its own visit is.

**A visit a bigger package's covered** (visits_meet.py) isn't one: it wasn't to be held, so it's neither missed
nor late, nor counted. One done at a bigger package's visit is on time on that day.

A job raised by hand, by an alarm or by a trigger, and one brought in from another system, isn't a visit.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta
from itertools import islice
from typing import Any

from backend.maintenance import how_often, task_season
from backend.maintenance.core.dates_costs import add_interval, date_text
from backend.maintenance.core.measurements import _is_calendar, _on_event_only, _reading_at
from backend.maintenance.performance.facts import Facts
from backend.maintenance.plan_dates import dates_beside
from backend.maintenance.visit_moves import _standing
from backend.maintenance.visits_owed import _within

ON_TIME, LATE, DEFERRED, SKIPPED, WAITING, UNJUDGED = OUTCOMES = (
    "on_time", "late", "deferred", "skipped", "waiting", "unjudged")
#: The ones the share on time is of.
JUDGED = (ON_TIME, LATE, DEFERRED, SKIPPED)
NO_DATE = "The job had no due date"
CANCELLED = "Its job was cancelled, and nothing was raised for it again"
NO_READING = "Its window is in hours, and no reading of the hours counter says whether it had passed"
#: The most visits read as passed while one job was open.
MOST_PASSED = 2_000

Row = dict[str, Any]


def next_day(day: str, n: int = 1) -> str:
    return (date.fromisoformat(day[:10]) + timedelta(days=n)).isoformat()


def as_it_was(pkg: dict, day: str) -> dict:
    """A package with the window and season it had on ``day`` (``windows``: those it had before, and until when)."""
    was = next((w for w in pkg.get("windows") or [] if w["until"] > day), None)
    return {**pkg, "tolerance": was["tolerance"], "season": was["season"]} if was else pkg


class Visits:
    """The visits due in a period, for the jobs and the plan in ``facts``."""

    def __init__(self, facts: Facts):
        self.f, self.m, self.today = facts, facts.m, facts.today
        self.rows: list[Row] = []
        #: Jobs from before their package's or task's dates last changed: only their own visit is counted.
        self.own_visit_only = 0
        self._seen: dict[tuple[str, str], Row] = {}
        self._cancelled: list[tuple[str, str, dict]] = []
        self._from_jobs()
        self._skips()
        self._owed()
        for target, own, w in self._cancelled:
            if (target, own) not in self._seen and own not in self._covered(target):
                self._add(target, own, w, UNJUDGED, why=CANCELLED)

    # -- one visit --

    def _add(self, target: str, own: str, w: dict | None, outcome: str, **more) -> Row | None:
        """A visit due on ``own``, once: raised twice, the job done first is the one that counts."""
        if not self.f.within(own):
            return None
        row: Row = {"target": target, "due": own, "job": w, "outcome": outcome, "done_on": None, "until": None,
                    "moved_to": None, "reason": None, "why": None, "days_late": 0, "missed_new": False, "passed": False, "times_deferred": 0,
                    "at": w["at"] if w else None, "group": w["group"] if w else None} | more
        if row["group"] is None:
            return None
        key = (target, own)
        was = self._seen.get(key)
        if was is not None:
            if not row["done_on"] or (was["done_on"] and was["done_on"] <= row["done_on"]):
                return was
            was.clear()
            was.update(row)
            return was
        self._seen[key] = row
        self.rows.append(row)
        return row

    def _judged(self, target: str, own: str, w: dict | None, done: str | None, until: str, more: dict,
                pkg: dict | None = None, **extra) -> None:
        """A visit with a window in days, on time to ``until``: done on ``done``, or not yet."""
        day, moved_to = done or self.today, more.get("moved_to")
        late = self._past(pkg, until, day)
        outcome = (ON_TIME if done else WAITING) if not late else DEFERRED if moved_to else LATE
        self._add(target, own, w, outcome, done_on=done, until=until, days_late=late,
                  missed_new=bool(late and moved_to and self._past(pkg, max(moved_to, until), day)), **more, **extra)

    def _past(self, pkg: dict | None, until: str, day: str) -> int:
        """The days from ``until`` to ``day`` that count: not those a package was paused, or out of season."""
        if day <= until:
            return 0
        a, b = date.fromisoformat(until), date.fromisoformat(day)
        spans = self.m._pause_spans(pkg) if pkg else []
        season = self.m._season(pkg) if pkg else None
        if not spans and season is None:
            return (b - a).days
        n = min((b - a).days, 3660)
        days = ((b - timedelta(days=k)).isoformat() for k in range(n))
        return sum(1 for d in days if not _within([(x, y) for x, y, _ in spans], d)
                   and (season is None or season.includes(d)))

    # -- the visits jobs were raised for --

    def _from_jobs(self) -> None:
        for w in self.f.jobs:
            if w.get("imported") or w.get("type") == "corrective":
                continue
            if w["package_id"] and w.get("visit_on"):
                self._package_job(w, self.f.packages[w["package_id"]])
            elif w["task_ids"] and not self.f.by_event(w):
                self._task_job(w, self.f.tasks[w["task_ids"][0]])

    def _done(self, w: dict) -> str | None:
        return w["closed"] if w["status"] == "closed" else None

    def _deferred(self, w: dict) -> dict:
        """What a job says about its visit having been deferred."""
        moves = (w.get("visit") or {}).get("deferrals") or []
        return {"moved_to": moves[-1]["to"], "reason": moves[-1]["reason"], "times_deferred": len(moves)} if moves else {}

    def _not_done(self, target: str, own: str, w: dict) -> bool:
        """A cancelled job deals with nothing: its visit is judged by what was raised for it after, or skipped."""
        if w["status"] != "cancelled":
            return False
        if not (w.get("visit") or {}).get("skipped"):
            self._cancelled.append((target, own, w))
        return True

    def _task_job(self, w: dict, task: dict) -> None:
        visit = w.get("visit") or {}
        own = visit.get("original_due") or w.get("due")
        if not own:
            if w["status"] != "cancelled":
                self._add(task["id"], w["opened"], w, UNJUDGED, why=NO_DATE, done_on=self._done(w))
            return
        if self._not_done(task["id"], own, w):
            return
        done, more = self._done(w), self._deferred(w)
        until = visit.get("on_time_until") or own
        self._judged(task["id"], own, w, done, until, more)
        through = done or next_day(self.today, -1)
        if through > own and self._period_reaches(through):
            for day in self._task_dates(task, own, through):
                self._judged(task["id"], day, w, done, day, _reaching(more, day), passed=True)

    def _period_reaches(self, through: str) -> bool:
        return through >= self.f.start

    def _task_dates(self, task: dict, own: str, through: str) -> Iterator[str]:
        """A task's own dates after ``own``, to ``through``, when the plan it has now sets them and ``own`` was one."""
        rule = task.get("rule")
        if rule and rule.get("kind") != "shutdowns":
            dates = how_often.cadence(rule, task["start"])
            if task.get("season") or task.get("excluding"):
                dates = task_season.with_limits(how_often.recurrence(rule, task["start"]), task)

            def after(day: str) -> str | None:
                found = dates.after(day)
                return found.isoformat() if found else None
        elif not rule and task.get("counts_from") == "plan" and _is_calendar(task["unit"]) and not task.get("retired"):
            plan = self.f.counted(task).get("plan_from")
            if plan is None:
                return

            def after(day: str) -> str | None:
                return dates_beside(plan, task["interval"], task["unit"], day)[1]
        else:
            return
        if after(next_day(own, -1)) != own:
            every, unit = how_often.interval_of(rule) if rule else (task["interval"], task["unit"])
            self._cant_tell(own, every, unit, through)
            return
        day = after(own)
        for _ in range(MOST_PASSED):
            if day is None or day > through:
                return
            yield day
            day = after(day)

    def _covered(self, target: str) -> set[str]:
        """The own dates of a package's visits that a bigger package's covered, or is to."""
        root = self.f.packages.get(target)
        if root is None:
            return set()
        coming = self.m._package_state(root).get("covered") or []
        return {e["original_due"] for e in self.m.covers_on_record(root)} | {row.due for row in coming}

    def _package_job(self, w: dict, root: dict) -> None:
        own = w["visit_on"]
        if self._not_done(root["id"], own, w):
            return
        done, more = self._done(w), self._deferred(w)
        self._one_package_visit(w, root, own, w.get("visit_hours"), done, (w.get("visit") or {}).get("on_time_until"), more)
        through = done or next_day(self.today, -1)
        if root["timing"] != "fixed" or through <= own or not self._period_reaches(through):
            return
        for day, hours in self._passed(w, root, own, through):
            self._one_package_visit(w, root, day, hours, done, None, _reaching(more, day), passed=True)

    def _passed(self, w: dict, root: dict, own: str, through: str) -> list[tuple[str, float | None]]:
        """The visits of a package on fixed dates that passed while its job for ``own`` was open: (day, reading)."""
        m = self.m
        cad = m._cadence(root)
        if own < m._counted_from(root) or (root["unit"] == "hours") != (w.get("visit_hours") is not None) or (
                root["unit"] != "hours" and not cad.includes(own)):
            self._cant_tell(own, root["every"], root["unit"], through)
            return []
        found: list[tuple[str, float | None]] = []
        if root["unit"] == "hours":
            coming = ((d.isoformat(), h) for _, h, d in cad.marks() if h > w["visit_hours"] + 1e-6)
        else:
            coming = ((d, None) for d in self._dates(root, own))
        skipped, paused = m.skipped_marks(root) | m.covered_marks(root), [(a, b) for a, b, _ in m._pause_spans(root)]
        for day, hours in islice(coming, MOST_PASSED):
            if day > through:
                break
            if (day if hours is None else hours) in skipped or _within(paused, day) or m._was_out(root, day):
                continue
            found.append((day, hours))
        return found

    def _cant_tell(self, own: str, every, unit: str, through: str) -> None:
        """A job on dates the plan doesn't have now, open for as long as another visit takes to come round."""
        coming = add_interval(own, every, unit) if _is_calendar(unit) else own
        self.own_visit_only += bool(coming and coming <= through)

    def _dates(self, root: dict, after: str) -> Iterator[str]:
        day = self.m._next_root_visit(root, after)
        while day:
            yield day
            day = self.m._next_root_visit(root, day)

    def _one_package_visit(self, w: dict | None, root: dict, own: str, hours: float | None, done: str | None,
                           recorded: str | None, more: dict, **extra) -> None:
        pkg = as_it_was(root, own)
        tol = (pkg.get("tolerance") or {}) if hours is not None else {}
        if tol.get("unit") == "hours" and tol.get("amount"):
            to_reading = ((w or {}).get("visit") or {}).get("deferrals") or [{}]
            outcome, missed, why = self._by_meter(pkg, own, float(hours or 0), float(tol["amount"]), done,
                                                  more.get("moved_to"), to_reading[-1].get("to_reading"))
            self._add(root["id"], own, w, outcome, done_on=done, why=why, by_hours=True, reading=hours,
                      missed_new=missed, **more, **extra)
            return
        until = recorded or next_day(own, self.m._tolerance_days(pkg))
        self._judged(root["id"], own, w, done, until, more, pkg, reading=hours, **extra)

    def _by_meter(self, pkg: dict, own: str, hours: float, tol: float, done: str | None, moved_to: str | None,
                  to_reading: float | None) -> tuple[str, bool, str | None]:
        """The same for a window in hours, by the hours counter on the day it was done (or its latest reading):
        what came of it, whether it missed the date or reading it was deferred to, and why it can't be judged."""
        cad = self.m._cadence(pkg) if pkg.get("unit") == "hours" else None
        readings = cad.readings if cad else []
        day = done or self.today
        limit = hours + tol + (self.m._hours_paused(pkg, cad, own, day) if readings else 0.0)
        now = _reading_at(readings, day) if readings else None
        if now is not None and now > limit + 1e-9:
            missed = now > to_reading + 1e-9 if to_reading is not None else bool(moved_to and day > moved_to)
            return (DEFERRED if moved_to else LATE), missed, None
        # Between two readings the counter is worked out; past the last one, only what it read then is known.
        if done and (now is None or readings[-1]["on"] < done):
            return UNJUDGED, False, NO_READING
        return (ON_TIME if done else WAITING), False, None

    # -- skipped, and owed with no job yet --

    def _subject_of(self, node: dict) -> tuple[str | None, Any]:
        if node["label"] == "WorkPackage":
            subject = self.m._package_subject(node)
            on = subject and subject["id"]
        else:
            on = self.f.r.one(node["id"], "ON")
        at = self.f.belongs(on, self.today)
        return at, self.f.group(at)

    def _skips(self) -> None:
        by_package: set[tuple] = set()
        jobs = {w["id"]: w for w in self.f.jobs}
        for node in [*self.f.packages.values(), *self.f.tasks.values()]:
            changes = node.get("visit_changes")
            if not changes:
                continue
            at, group = self._subject_of(node)
            waiting: list[dict] = []
            for e in _standing(changes):
                if e["what"] != "skipped":
                    waiting.append(e)
                    continue
                key = (e["on"], e["reason"], e.get("by"))
                moves, waiting = [d for d in waiting if d["original_due"] == e["original_due"]], []
                if node["label"] == "WorkPackage":
                    by_package.add(key)
                elif not e.get("work_order_id") and key in by_package and e["through"] == e["original_due"]:
                    continue  # it left its package after: that visit was skipped once, there
                if group is None:
                    continue
                days = self._skipped_days(node, e)
                for i, day in enumerate(days):
                    row = self._add(node["id"], day, jobs.get(e.get("work_order_id")), SKIPPED, at=at, group=group, reason=e["reason"],
                                    done_on=None, passed=i > 0, decided_on=e["on"], times_deferred=len(moves) if not i else 0)
                    if row is not None and row["outcome"] != SKIPPED and not row["done_on"]:
                        row.update(outcome=SKIPPED, reason=e["reason"])

    def _skipped_days(self, node: dict, e: dict) -> list[str]:
        """The days of the visits one skip passed over: its own, and those that had passed by then."""
        own, through, more = e["original_due"], e["through"], int(e.get("missed") or 0)
        if not more:
            return [own]
        if node["label"] == "WorkPackage" and node["timing"] == "fixed" and node["unit"] != "hours":
            found = [d for d in islice(self._dates(node, own), more) if d <= through]
        else:
            every, unit = (node["every"], node["unit"]) if node["label"] == "WorkPackage" else (node["interval"], node["unit"])
            found = [add_interval(own, k * every, unit) or through for k in range(1, more + 1)] if _is_calendar(unit) else []
            found = [min(d, through) for d in found]
        # A visit each, whatever its dates are now: the ones that can't be told apart are on the last day.
        out = list(dict.fromkeys([own, *found]))
        spare = through
        while len(out) < more + 1:
            if spare not in out:
                out.append(spare)
            spare = next_day(spare, -1)
        return sorted(out)

    def _owed(self) -> None:
        """Visits that have passed with no job raised for them."""
        m = self.m
        for root in self.f.packages.values():
            if root.get("retired") or self.f.r.one(root["id"], "LAYERED_ON") or m._package_status([root]) != "active":
                continue
            at, group = self._subject_of(root)
            if group is None:
                continue
            state = m._package_state(root)
            day = state["next_visit"]
            if state["open"] or not day or day > self.today or m._was_out(root, self.today):
                continue
            hours = m._visit_hours(root, day) if root["unit"] == "hours" else None
            deferral = state.get("deferral")
            more = {"moved_to": deferral["to"], "reason": deferral["entries"][-1]["reason"],
                    "times_deferred": len(deferral["entries"])} if deferral else {}
            where = {"at": at, "group": group}
            tol = m._tolerance_days(as_it_was(root, day))
            until = None if deferral else max(next_day(day, tol), m.held_to(root, day))  # moved off a day off
            self._one_package_visit(None, root, day, hours, None, until, more, **where)
            for later, reading in m._passed_since(root, day, hours):
                self._one_package_visit(None, root, later, reading, None, None, _reaching(more, later), passed=True, **where)
        index = m._package_index()
        for task in self.f.tasks.values():
            if task.get("retired") or _on_event_only(task) or not self._on_its_own(task, index.get(task["id"])):
                continue
            at, group = self._subject_of(task)
            if group is None or task["id"] in self.f.open_for or self.f.out_today(str(self.f.r.one(task["id"], "ON"))):
                continue
            own, window, moved = self._task_owed(task, index.get(task["id"]))
            if own is None or own > self.today:
                continue
            for i, day in enumerate([own, *self._task_dates(task, own, next_day(self.today, -1))]):
                self._judged(task["id"], day, None, None, day if i else window or day, _reaching(moved, day), passed=i > 0,
                             at=at, group=group)

    def _on_its_own(self, task: dict, entry: dict | None) -> bool:
        """Whether a task is due on its own, not on a package's visits (whose visits are the package's)."""
        return entry is None or bool(self.m.own_job_limit(task))

    def _task_owed(self, task: dict, entry: dict | None) -> tuple[str | None, str | None, dict]:
        """A task's next visit's own date, the last day it's on time, and what it was deferred to."""
        m = self.m
        if entry:
            own = m.own_job_limit(task)
            until = own
        elif task.get("visit_changes") or m._calendars():
            own = m.own_date(self.f.counted(task))
            until = own and m._task_window(task, own, m._first_limit(task)[1])
        else:
            own = until = self.f.task_due(task)
        deferral = self.f.counted(task).get("deferral")
        return own, until, {"moved_to": deferral["to"], "reason": deferral["entries"][-1]["reason"],
                            "times_deferred": len(deferral["entries"])} if own and deferral else {}


def _reaching(more: dict, day: str) -> dict:
    """What a visit was deferred to, for another that passed meanwhile: one due after the new date wasn't deferred."""
    return more if more and day <= more["moved_to"] else {}


def due_words(row: Row) -> str:
    """What happened to a visit, in a line for the list."""
    if row["outcome"] == UNJUDGED:
        return row["why"]
    if row["outcome"] == SKIPPED:
        return f"Skipped: {row['reason']}"
    bits = []
    if row["moved_to"]:
        bits.append(f"deferred to {date_text(row['moved_to'], 'exact')}: {row['reason']}")
        if row["missed_new"]:
            bits.append("not done by then either")
    if row["passed"]:
        bits.append("passed while an earlier job was open" if row["job"] else "passed with no job raised")
    elif row["job"] is None:
        bits.append("no job raised yet")
    if row["until"] and row["until"] != row["due"]:
        bits.append(f"on time until {date_text(row['until'], 'exact')}")
    text = "; ".join(bits)
    return text[:1].upper() + text[1:]
