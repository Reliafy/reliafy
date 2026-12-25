"""The first visit a work package owes: planned, and not dealt with yet.

A visit that has passed stays owed until it's dealt with, however late anyone finds out: the daily
run was down, or a reading that says the 500 h service was reached is typed in days after. The
next visit is the first one after the last dealt with, never just the first one from today on.

* **Dealt with** (``_visits_dealt_with``): raised on a work order that's now closed, whose close
  also covers the visits that passed while it was open. A visit is dealt with too when every task
  due on it has been done since, on a job of its own, and when it was skipped, with why
  (visit_moves.py). A cancelled work order deals with nothing: its visit is owed again.
* **Put off** (deferred, or moved to the working day after): still owed, by the day it's held
  instead of its own. Raised once, for that day, and late from then.
* **Never owed**: a visit before the package was made, restored or restarted (restart_visits.py) or its
  timing last changed, one in a pause or out of season, and one while its equipment was out of service. The same for each
  task on it: only visits since it joined the package count for it.
* **Several passed: one job**, for the first one owed. The later ones go on it, as they do on any
  open job (``_lines_since``).
* **Late by the package's window**, like an open job; from the next day with none.
* Within its window a passed visit is simply next, as it always was.

By operating hours a visit is known by its reading, not its day, as its day moves when readings
come in. A job done a tenth of the interval or less before its reading (the 500 h service at 490 h)
has dealt with that visit. Raised on an assumed date and done well short of it, it hasn't.

With work orders switched off nobody can deal with a visit: one past its window is passed over
(``PackageOps._first_visit``).

Worked out on read, with no event of its own. What it reads besides the work orders: when a
package's timing last changed (``timing_changed``) and when each task joined it (``joined``), kept
from the events that always carried them.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, timedelta

from backend.maintenance.core.errors import work_management_on
from backend.maintenance.core.measurements import _subject
from backend.maintenance.restart_visits import in_force

#: How far short of its reading, as a share of the interval, a job by operating hours can be done and
#: still be that visit's.
DONE_EARLY = 0.10
#: The most visits looked through for the first one owed.
MOST = 5000


@dataclass
class DealtWith:
    """The visits of a package that have been dealt with."""

    #: Every visit up to and on this day (None: none).
    through: str | None = None
    #: By operating hours: every visit up to this reading as well (None: none).
    hours: float | None = None
    #: Visits dealt with one at a time: their days, or (by operating hours) their readings.
    visits: set = field(default_factory=set)

    def covers(self, day: str, hours: float | None = None) -> bool:
        if self.through is not None and day <= self.through:
            return True
        if hours is None:
            return day in self.visits
        return (self.hours is not None and hours <= self.hours + 1e-9) or any(
            abs(hours - float(x)) < 1e-6 for x in self.visits if not isinstance(x, str))


@dataclass
class _Member:
    """What decides whether a passed visit is owed for one task of a package."""

    #: The first day it counts from: made, joined, restored, the timing last changed.
    since: str
    #: The day it was last done, or None.
    done: str | None
    #: The spans it was held: out of service, or its layer paused ([first day, day it was back or None]).
    held: list[tuple[str, str | None]]
    #: Out of service today: not raised until it's back.
    out_now: bool

    def on(self, day: str) -> bool:
        """Whether it was there to be done on ``day``."""
        return not self.out_now and day >= self.since and not _within(self.held, day)


def _within(spans: list[tuple[str, str | None]], day: str) -> bool:
    return any(a <= day and (b is None or day < b) for a, b in spans)


def _next_day(day: str) -> str:
    return (date.fromisoformat(day[:10]) + timedelta(days=1)).isoformat()


class VisitsOwedOps:
    """The first visit owed, and the tasks owed on it (methods added to ``Maintenance``)."""

    # -- what has been dealt with --

    def _visits_dealt_with(self, root: dict, last: dict | None) -> DealtWith:
        """The visits of a top package dealt with so far (``last``: its last closed work order). A visit
        settled one at a time (skipped) goes in ``visits``."""
        out = DealtWith(visits=self.skipped_marks(root) | self.covered_marks(root) | (
            self._memo.get("covered_ahead", {}).get(root["id"]) or set()))
        if last is None:
            return out
        closed, visit_on = last["closed"], last.get("visit_on") or last["closed"]
        again = in_force(root)
        if again and closed <= again["from"]:
            # Restarted since: its visits count from there, and this job was for one from before.
            out.through = again["from"]
            return out
        covers_to = last.get("covers_to") or visit_on
        hours = last.get("visit_hours")
        if root.get("unit") != "hours" or hours is None:
            out.through = max(closed, visit_on, covers_to)
            return out
        out.through = max(closed, covers_to) if covers_to > visit_on else closed
        if (last.get("visit") or {}).get("moved") == "joined":
            out.hours = float(hours)  # done at a bigger package's visit, however early that was
            return out
        cad, day = self._cadence(root), max(closed, visit_on)
        enough = float(hours) - DONE_EARLY * float(root["every"])
        reached, _ = self._meter_day(cad, enough)
        # A passed figure is dated by the first reading at or over it, which can be days after a job done
        # between two readings: the counter that day is worked out from the readings either side.
        if (reached is not None and reached.isoformat() <= day) or (
                cad.readings and (cad.reading_on(day) or 0.0) >= enough - 1e-9):
            out.hours = float(hours)
        return out

    def _last_closed(self, root: dict) -> dict | None:
        """A top package's last closed work order."""
        memo = self._memo.setdefault("last_closed", {})
        if root["id"] not in memo:
            memo[root["id"]] = max((w for w in self.s.inn(self.org, root["id"], "RAISED_FROM")
                                    if w["label"] == "WorkOrder" and w.get("status") == "closed"),
                                   key=lambda w: (w.get("closed") or "", w["number"]), default=None)
        return memo[root["id"]]

    # -- the first one that hasn't been --

    def _first_visit_owed(self, root: dict, last: dict | None, today: str) -> str | None:
        """The first visit of a top package on set dates (or hours) that hasn't been dealt with: one that
        has passed and is still owed, else the next to come. The one answer behind its next visit, its
        lateness and the work orders it raises."""
        cad, dealt = self._cadence(root), self._visits_dealt_with(root, last)
        found = (cad.on_or_after(max(root["anchor"], root.get("created") or root["anchor"]))
                 if dealt.through is None else cad.after(dealt.through))
        window = (date.fromisoformat(today) - timedelta(days=self._tolerance_days(root))).isoformat()
        by_hours = root.get("unit") == "hours"
        since = None
        for _ in range(MOST):
            if found is None:
                return None
            day = found.isoformat()
            if day >= today:
                break
            if not by_hours and day < window:
                # Straight to the first day any of its tasks can be owed from.
                since = since or self._owing_since(root)
                if day < min(since, window):
                    found = cad.on_or_after(min(since, window))
                    continue
            if any(not dealt.covers(day, h) for h in self._visit_marks(root, day)) and self._still_owed(root, day):
                return day
            found = cad.after(found)
        if found is not None and found.isoformat() < today:
            found = cad.on_or_after(today)
        while found is not None and all(dealt.covers(found.isoformat(), h)
                                        for h in self._visit_marks(root, found.isoformat())):
            found = cad.after(found)
        next_day = found and found.isoformat()
        if next_day and not self._in_season(root, next_day):
            next_day = self._next_root_visit(root, next_day)
        return next_day

    def _still_owed(self, root: dict, day: str) -> bool:
        """Whether a visit that has passed (and no work order dealt with) is still to do. One that's held on
        another day goes by that day: in a pause then, or its equipment out of service, it isn't."""
        if not self._in_season(root, day):
            return False
        tree = self._package_tree(root, active_only=True)
        if self._in_window(root, day):
            due = self._on_marks(root, tree, day, owed=False)
            members = self._owing_members(root)
            return not due or not all((members[t["id"]].done or "") >= day for t, _, _ in due)
        if _within([(a, b) for a, b, _ in self._pause_spans(root)], self.held_to(root, day)):
            return False
        return bool(self._visit_lines(root, tree, day, 0, owed=False))

    def _in_window(self, root: dict, day: str) -> bool:
        """Whether a passed visit is still inside its window: the day it's held (put off, say) is still to
        come, or in days, or by the counter's last reading."""
        if self.held_to(root, day) >= self.today():
            return True
        if (date.fromisoformat(day) + timedelta(days=self._tolerance_days(root))).isoformat() >= self.today():
            return True
        tol = self._meter_tolerance(root)
        if tol is None:
            return False
        cad = self._cadence(root)
        return bool(cad.readings) and (self._visit_hours(root, day) or 0.0) + tol >= float(
            cad.readings[-1]["value"]) - 1e-9

    @staticmethod
    def _counted_from(pkg: dict) -> str:
        """The first day a package's visits can be owed from: it was made, started, restarted (its anchor
        moves) or restored then, or its timing last changed."""
        return max(d for d in (pkg["anchor"], pkg.get("created"), pkg.get("timing_changed"),
                               pkg.get("restored_on")) if d)

    def _owing_since(self, root: dict) -> str:
        """The first day any task of a top package can be owed a visit from."""
        return min((max(x.since, _next_day(x.done)) if x.done else x.since
                    for x in self._owing_members(root).values() if not x.out_now), default="9999-12-31")

    def _owing_members(self, root: dict) -> dict[str, _Member]:
        """Each live task of a top package (and its layers): what decides whether a passed visit is owed
        for it."""
        memo = self._memo.setdefault("owing_members", {})
        key = (root["id"], self.today())
        if key in memo:
            return memo[key]
        out: dict[str, _Member] = {}
        for pkg in self._package_tree(root, active_only=True):
            chain = self._package_chain(pkg)
            start = max(self._counted_from(p) for p in chain)
            paused = [(a, b) for p in chain if p["id"] != root["id"] for a, b, _ in self._pause_spans(p)]
            for member in pkg.get("members") or []:
                task = self.s.node(self.org, member["task_id"], "Task")
                if task is None or task.get("retired"):
                    continue
                subject = _subject(self.s, self.org, task)
                since = max(d for d in (start, (pkg.get("joined") or {}).get(task["id"]), task.get("restored_on")) if d)
                out[task["id"]] = _Member(
                    since=since, done=self.restarted(task).get("last_done"),
                    held=paused + self._out_spans(subject and subject["id"]),
                    out_now=bool(subject and self._out_of_service_on(subject["id"], self.today())))
        memo[key] = out
        return out

    def _out_spans(self, node_id: str | None) -> list[tuple[str, str | None]]:
        """The spans a position or an item (or the one it's inside) has been out of service: from its history,
        which keeps the ones that have ended."""
        out: list[tuple[str, str | None]] = []
        seen: set = set()
        while node_id and node_id not in seen:
            seen.add(node_id)
            node = self.s.node(self.org, node_id)
            if node is None:
                break
            history = node.get("service_history") or []
            for i, entry in enumerate(history):
                # Marked out again before it was back: the later mark took over from the day it was made.
                after = history[i + 1].get("on") if i + 1 < len(history) else None
                ends = [d for d in (entry.get("until"), entry.get("ended"), after) if d]
                out.append((entry["from"], min(ends) if ends else None))
            parent = self._parent(node_id) if node["label"] in ("Position", "Item") else None
            node_id = parent and parent["id"]
        return out

    def _was_out(self, root: dict, day: str) -> bool:
        """Whether what a top package is on was out of service on ``day``."""
        subject = self._package_subject(root)
        return subject is not None and _within(self._out_spans(subject["id"]), day)

    # -- the tasks on it --

    def _visit_marks(self, root: dict, day: str) -> list[float | None]:
        """The readings a visit by operating hours stands for on ``day`` (a late reading can pass two at
        once), or [None] on the calendar."""
        if root.get("unit") != "hours":
            return [None]
        return [hours for _, hours in self._cadence(root).marks_on(day)] or [None]

    def _visit_hours(self, root: dict, day: str) -> float | None:
        """The reading a visit by operating hours is for: once its day has come, the first it stands for
        that hasn't been dealt with."""
        met = self._met(root, day)
        if met is not None and (met.hours is not None or root["timing"] != "fixed"):
            return met.hours
        if not work_management_on(self) or root["timing"] != "fixed" or day > self.today():
            return self._cadence(root).hours_on(day)
        dealt = self._visits_dealt_with(root, self._last_closed(root))
        return next((h for h in self._visit_marks(root, day) if h is not None and not dealt.covers(day, h)),
                    self._cadence(root).hours_on(day))

    def _on_marks(self, root: dict, tree: list[dict], day: str, skip=frozenset(), covered_by=(),
                  owed: bool = True) -> list[tuple[dict, dict, dict]]:
        """``_visit_tasks`` for a visit whose day has come: by operating hours, for each reading it stands
        for (a task on every 2nd visit is on it when either is its turn)."""
        cad = self._cadence(root)
        numbers = [n for n, _ in cad.marks_on(day)] if root.get("unit") == "hours" else []
        met = self._met(root, day)
        if met is not None and met.ahead:
            numbers = [met.number]  # it counts from a cover that isn't on record yet
        out: list[tuple[dict, dict, dict]] = []
        have: set = set()
        for number in numbers or [cad.number(day)]:
            for x in self._visit_tasks(root, tree, day, number, skip=skip, covered_by=covered_by, owed=owed):
                if x[0]["id"] not in have:
                    have.add(x[0]["id"])
                    out.append(x)
        return out

    def _visit_lines(self, root: dict, tree: list[dict], day: str, number: int, skip=frozenset(),
                     owed: bool = True) -> list[tuple[dict, dict, dict]]:
        """The tasks a visit's work order is for, as ``_visit_tasks``. For one that has passed, only those
        still owed on it: there to be done then and now, and not done since."""
        if root["timing"] != "fixed" or day > self.today() or not work_management_on(self):
            return self._visit_tasks(root, tree, day, number, skip=skip, owed=owed)
        members = self._owing_members(root)
        held = self.held_to(root, day)
        away = set() if self._in_window(root, day) else {tid for tid, x in members.items() if not x.on(held)}
        found = self._on_marks(root, tree, day, skip=set(skip) | away, owed=owed)
        if day == self.today():
            return found
        return [x for x in found if (members[x[0]["id"]].done or "") < day or self._owed(x[0])]

    def _lines_since(self, root: dict, tree: list[dict], after: str, on: set, skip) -> tuple[list, str | None]:
        """What an open job gains from the visits since ``after``, up to today: (its new lines as
        ``_visit_tasks`` gives them, the last of those visits). ``on``: the tasks on it already."""
        index = {m["task_id"]: m for p in tree for m in p.get("members") or []}
        covered = [index[t] for t in on if t in index]
        on = set(on)
        spans = self._pause_spans(root)
        lines, through = [], None
        for day in self._visits_since(root, after):
            # A visit while it was paused counts only when its first visit back is a full one.
            held = any(a <= day and (b is None or day < b) and not full for a, b, full in spans)
            for x in [] if held else self._on_marks(root, tree, day, skip=on | skip, covered_by=covered):
                lines.append(x)
                on.add(x[0]["id"])
                covered.append(x[2])
            through = day
        return lines, through

    def _visits_since(self, root: dict, after: str) -> Iterator[str]:
        """A top package's visits after ``after``, up to today."""
        day = self._next_root_visit(root, after)
        while day and day <= self.today():
            yield day
            day = self._next_root_visit(root, day)

    def _after_visit(self, root: dict, day: str) -> str | None:
        """The visit after the next one: a passed one's job also covers those that have passed since."""
        passed = root["timing"] == "fixed" and work_management_on(self) and day < self.today()
        return self._next_root_visit(root, self.today() if passed else day)

    # -- how late it is --

    def _owed_visit(self, root: dict, day: str | None, today: str) -> dict | None:
        """A visit that has passed with no work order for it: {visit_on, hours, late, days_late,
        visits_missed, on_time_until, by_meter, moved_to (held on another day than its own)}, late as its
        work order would be. None: none has (one put off passes on the day it was put off to)."""
        if day is None or day >= today or not work_management_on(self):
            return None
        moved = self._package_visit(root, day)
        if moved and moved["due"] >= today:
            return None
        hours = self._visit_hours(root, day) if root.get("unit") == "hours" else None
        state = self.visit_lateness(root, {"visit_on": day, "visit_hours": hours, "visit": moved},
                                    self._tolerance_days(root), today)
        return {"visit_on": day, "hours": hours, "by_meter": state.get("by_meter"),
                **{k: state[k] for k in ("late", "days_late", "visits_missed", "on_time_until")}} | (
                    {"moved_to": moved["due"]} if moved and moved["due"] != day else {})

    def _hours_owed_from(self, root: dict, cad, hours: float) -> float:
        """The first reading a job for ``hours`` stands for: its own, or an earlier visit's nobody dealt with
        (raised for 1,500 h on an assumed date, it's also the 500 h service the counter has just reached)."""
        if root["timing"] != "fixed" or not work_management_on(self):
            return hours
        dealt = self._visits_dealt_with(root, self._last_closed(root))
        start = self._counted_from(root)
        return next((h for _, h, day in cad.marks() if h < hours and day.isoformat() >= start
                     and not dealt.covers(day.isoformat(), h)), hours)

