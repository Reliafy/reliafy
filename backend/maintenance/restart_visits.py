"""What a restart does to a work package's visits (Dec 2026).

Two things can count again from a day (restart_links.py records them):

* **A whole package.** Its visits are counted from that day, at a step of its rhythm. A 500 h
  service that runs A, B, A, C (A every visit, B every 2nd, C every 4th) restarted at step 1 with
  10,400 h on the meter gives A at 10,900 h, B at 11,400 h, A at 11,900 h, C at 12,400 h; at step 4
  the next visit is C. ``restart`` on the package node says so: {from, reading, step, anchor,
  first_visit, before, after_number}. It holds while the package's ``anchor`` is the one the restart
  set, so changing the package's start date by hand later replaces it.
* **One task in a package.** Its part was replaced, or an unplanned job did it. It's left off the
  visits that come too soon, and done on the visit nearest its own limit: one in the second half of
  its interval, or up to the package's window (its tolerance) after its limit. When no visit fits,
  someone chooses: ``wait`` for the first visit after its limit, ``visit`` (do it again on the last
  one before it), or ``own_job``, a job of its own on the day its limit runs out. Nobody chose: its
  own job, so it never passes its limit. That job is put off or skipped as a task's own visit is
  (visit_moves.py); skipped, the task goes on the next visit.

A task's limit here is the shorter of its own interval(s) and its turn on the package's visits, from
the day it counts from. The dates themselves come from the package's cadence (schedule.py), the
interval arithmetic (``add_interval``) and the hours counter (core/cadence.py); nothing here works out
a calendar of its own.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING, Any
from math import lcm

from backend.maintenance.schedule import Cadence

CHOICES = ("wait", "visit", "own_job")
#: Visits read when looking for the one nearest a task's limit.
MAX_VISITS_READ = 400
#: Steps of a package's rhythm listed to choose from (any step up to its length is accepted).
MAX_STEPS_LISTED = 24


class RestartedCadence(Cadence):
    """A calendar package's dates counted again from a restart: none before ``first``, and visit
    numbers moved so ``first`` is the step it was restarted at."""

    @classmethod
    def of(cls, cad: Cadence, first: str, step: int) -> "RestartedCadence":
        new = object.__new__(cls)
        new.__dict__.update(cad.__dict__)
        new.__dict__["first"] = date.fromisoformat(first)
        # Visit 1 is the full set at the start; step s of the rhythm is visit s + 1.
        new.__dict__["shift"] = step + 1 - cad.number(first)
        return new

    @staticmethod
    def _day(day) -> date:
        return day if isinstance(day, date) else date.fromisoformat(str(day)[:10])

    def on_or_after(self, day):
        return super().on_or_after(max(self._day(day), self.first))

    def dates(self, start, end, limit: int = 2000):
        return super().dates(max(self._day(start), self.first), end, limit)

    def number(self, day) -> int:
        day = self._day(day)
        return self.shift if day < self.first else super().number(day) + self.shift


def in_force(pkg: dict) -> dict | None:
    """The package's restart, while its dates still count from it."""
    again = pkg.get("restart")
    return again if again and again.get("anchor") == pkg.get("anchor") else None


def restarted_cadence(pkg: dict, cad: Cadence) -> Cadence:
    """A calendar package's cadence, counted from its restart if it has one."""
    again = in_force(pkg)
    return RestartedCadence.of(cad, again["first_visit"], again["step"]) if again and again.get("first_visit") else cad


def step_shift(pkg: dict) -> int:
    """How far a restart at a step moves the visit numbers of a package by hours (0: step 1, or none)."""
    again = in_force(pkg)
    return int(again["step"]) - 1 if again else 0


def turn(member: dict) -> int:
    """Every how many visits a member is done (1: every visit)."""
    return int(member.get("every_nth") or 1) if member.get("visit_rule") == "nth" else 1


def rhythm(members: list[dict]) -> int:
    """How many visits before a package's pattern of tasks repeats (A, B, A, C: 4)."""
    return lcm(*[turn(m) for m in members]) if members else 1


class RestartVisitOps:
    """What a restart does to a package's visits (methods added to ``Maintenance``)."""

    if TYPE_CHECKING:
        def __getattr__(self, name: str) -> Any: ...  # the rest of Maintenance

    # ---- a whole package -----------------------------------------------------------------------

    def package_steps(self, package_id: str) -> dict:
        """The steps of a package's rhythm, to restart it at one: {package, length, steps: [{step,
        tasks: [{id, name}], full}], layered}. A package with layers restarts at step 1 only."""
        root = self._package_chain(self._live_package(package_id))[-1]
        members = [(m, t) for m in root.get("members") or []
                   if (t := self.s.node(self.org, m["task_id"], "Task")) and not t.get("retired")]
        layered = len(self._package_tree(root)) > 1
        length = rhythm([m for m, _ in members])
        steps = [{"step": k, "full": k % length == 0,
                  "tasks": [{"id": t["id"], "name": t["name"]} for m, t in members if k % turn(m) == 0]}
                 for k in range(1, (1 if layered else min(length, MAX_STEPS_LISTED)) + 1)]
        return {"package": {"id": root["id"], "name": root["name"], "unit": root["unit"], "every": root["every"]},
                "length": length, "steps": steps, "layered": layered}

    def _package_restarts(self, root: dict) -> dict:
        """For a package's page: the restart its visits count from (or None), what has restarted it,
        and the steps it can restart at."""
        again = in_force(root)
        last = self._package_state(root)["last"] if again else None
        return {"restart": again and not (last and last["closed"] > again["from"]) and {
                    k: again.get(k) for k in ("from", "reading", "step")} or None,
                "restarts": self.restart_history(root),
                "steps": self.package_steps(root["id"]) if not root.get("retired") else None}

    def _restart_dates(self, root: dict, day: str, reading: float | None, step: int, past: str | None = None) -> dict:
        """What a restart from ``day`` writes on a top package and its layers, checked: the event's
        ``packages`` ([{id, anchor, first_visit, hours?}]), its reading and ``after_number``. ``past``:
        the own date of a visit held or covered on ``day``, that ``step`` is the number of, whatever the length
        of its rhythm (visits_meet_work.py). The next one's number follows it, and its date is after that."""
        from backend.maintenance.service import Invalid

        tree = self._package_tree(root)
        length = rhythm(root.get("members") or [])
        if step < 1 or (step > length and not past):
            raise Invalid(f"{root['name']} has {length} step{'s' if length != 1 else ''} before its visits repeat: "
                          f"give a step from 1 to {length}." if length > 1 else
                          f"Every visit of {root['name']} does the same tasks, so it has one step: restart it at step 1.")
        if step > 1 and len(tree) > 1:
            raise Invalid(f"{root['name']} has layers with dates of their own, so it restarts at step 1 only. To bring "
                          "a layer round sooner, change that layer's start date.")
        out, read_by = [], None
        if root["unit"] == "hours":
            cad = self._cadence(root)
            if cad.counter is None:
                raise Invalid(f"{root['name']} has no hours counter to count from: add one on its position first.")
            if reading is None:
                if not cad.readings:
                    raise Invalid(f"{cad.counter.get('name') or 'Its hours counter'} has no readings: give the reading "
                                  f"{root['name']} counts from.")
                reading, read_by = cad.reading_on(day), cad.counter["id"]
            hours = {**(root.get("hours") or {}), "anchor_reading": float(reading), "first_mark": 1}
            out.append({"id": root["id"], "anchor": day, "first_visit": None, "hours": hours})
        else:
            root_cad = None
            for pkg in tree:
                anchor, first = self._restart_anchor(pkg, day, past)
                out.append({"id": pkg["id"], "anchor": anchor, "first_visit": first})
                if pkg["timing"] != "fixed":
                    continue
                cad = RestartedCadence.of(self._plain_cadence({**pkg, "anchor": anchor}), first, step)
                if root_cad is None:
                    root_cad = cad
                    continue
                for d in cad.dates(first, "2199-12-31", limit=self._CHECK_LAYER_DATES):
                    if not root_cad.includes(d):
                        raise Invalid(f"Counted from {day}, {pkg['name']} would visit on {d.isoformat()}, which isn't one "
                                      f"of {root['name']}'s visits. Change {pkg['name']}'s dates by hand instead.")
        last = max((w["number"] for w in self.s.inn(self.org, root["id"], "RAISED_FROM") if w["label"] == "WorkOrder"),
                   default=0)
        return {"packages": out, "reading": reading, "after_number": last, **({"read_by": read_by} if read_by else {})}

    @staticmethod
    def _plain_cadence(pkg: dict) -> Cadence:
        """A calendar package's dates from its anchor, any restart aside."""
        pattern = pkg.get("pattern") or {}
        return Cadence(pkg["every"], pkg["unit"], pkg["anchor"], weekday=pattern.get("weekday"),
                       nth=pattern.get("nth"), day=pattern.get("day"), month=pattern.get("month"))

    def _restart_anchor(self, pkg: dict, day: str, past: str | None = None) -> tuple[str, str]:
        """The start date and first visit of a calendar package counted from ``day``: one interval
        on. On a pattern (the first Saturday of every 3 months), the pattern's last day within the
        interval, so it's never later than the interval allows. ``past``: the date of the visit it counts
        from, held or covered earlier than that: the first one is after it."""
        from backend.maintenance.core.dates_costs import add_interval

        limit = add_interval(day, pkg["every"], pkg["unit"])
        if pkg["timing"] != "fixed" or not pkg.get("pattern"):
            if pkg["timing"] != "fixed":
                return day, limit
            return day, self._plain_cadence({**pkg, "anchor": day}).after(max(day, past or day)).isoformat()
        each = self._plain_cadence({**pkg, "every": 1, "anchor": day})
        found = [d.isoformat() for d in each.dates(day, limit, limit=2000) if d.isoformat() > max(day, past or day)]
        first = found[-1] if found else each.after(max(day, past or day)).isoformat()
        return first, first

    def _restarted_first(self, root: dict, last: dict | None) -> str | None:
        """A package counted from its last visit, restarted since that visit closed: its next visit
        counts from the restart. None: count from the last visit as ever."""
        again = in_force(root)
        if not again or root["timing"] != "from_last_visit" or (last and last["closed"] > again["from"]):
            return None
        if root["unit"] == "hours":
            found = self._cadence(root).on_or_after(again["from"])
            return found and found.isoformat()
        return self._into_season(root, self._step(root, again["from"]))

    @staticmethod
    def _raised_since(root: dict, work_orders: list[dict]) -> int:
        """How many visits a package has raised, as its next visit's number counts them: from its
        restart's step when it was restarted."""
        again = in_force(root)
        if not again:
            return len(work_orders)
        return int(again["step"]) + sum(1 for w in work_orders if w["number"] > int(again.get("after_number") or 0))

    # ---- one task in a package --------------------------------------------------------------

    def _own_clock(self, task: dict | None, entry: dict | None) -> dict | None:
        """How a packaged task that counts from its own day goes on the visits; None: by its visit
        rule, as ever. {from, reading, limit, limit_reading?, visit: {on, number, hours}|None (the
        visit it's next done on), own_job (the day of a job of its own)|None, needs_choice, choice,
        before, after (the visits either side of its limit), days_late, window} or, once it's been
        done on a visit since, {phase: that visit's number}."""
        mark = (task or {}).get("restart")
        if not task or not mark or not entry or mark.get("package_id") != entry["package"]["id"]:
            return None
        memo = self._memo.setdefault("own_clock", {})
        key = (task["id"], self.today())
        if key not in memo:
            memo[key] = self._work_out_clock(task, entry, mark)
        return memo[key]

    def _work_out_clock(self, task: dict, entry: dict, mark: dict) -> dict | None:
        pkg, root, member = entry["package"], entry["root"], entry["member"]
        again = in_force(root)
        if again and again["from"] >= mark["from"]:
            return None  # the whole package has restarted since: its visits count for all its tasks
        start, reading, choice = mark["from"], mark.get("reading"), mark.get("choice")
        done = task.get("last_done")
        if done and done > start:
            number = self._visit_done_on(root, pkg, task, done, again)
            if number is not None:
                return {"phase": number}
            start, reading, choice = done, task.get("last_done_reading"), None  # done away from a visit since
        out = self._visit_after(task, pkg, root, member, start, reading, choice)
        skipped = self.own_job_skipped(task) if out["own_job"] else None
        visit = self._visit_past(entry, out["own_job"], skipped["on"]) if skipped else None
        if visit is None:
            return out
        late = (date.fromisoformat(visit["on"]) - date.fromisoformat(out["limit"])).days
        return {**out, "visit": visit, "after": visit, "days_late": late, "own_job": None, "choice": "wait"}

    def _visit_past(self, entry: dict, limit: str, day: str) -> dict | None:
        """The first of a package's visits after ``limit``, a restarted task's own, on ``day`` or later."""
        before = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
        return next(self._visits_from(entry["root"], entry["package"], max(limit, before), None), None)

    def _visit_done_on(self, root: dict, pkg: dict, task: dict, day: str, again: dict | None) -> int | None:
        """The number of the package's visit a task was done on that ``day``; None: on another job."""
        after = int((again or {}).get("after_number") or 0)
        wo = next((w for w in self.s.inn(self.org, task["id"], "FOR")
                   if w["label"] == "WorkOrder" and w.get("status") == "closed" and w.get("closed") == day
                   and w["number"] > after
                   and any(x["id"] == root["id"] for x in self.s.out(self.org, w["id"], "RAISED_FROM"))), None)
        if wo is None:
            return None
        through = wo.get("covers_to") or wo["visit_on"]
        if pkg["id"] == root["id"] and (root["timing"] != "fixed" or through == wo["visit_on"]):
            return int(wo.get("visit_number") or 1)
        return self._cadence(pkg).number(through)

    def _visits_from(self, root: dict, pkg: dict, start: str, until: str | None):
        """A package's visits after ``start``, one past ``until``: {on, number, hours}."""
        cad = self._cadence(pkg)
        if root["timing"] == "fixed":
            day = start
            for _ in range(MAX_VISITS_READ):
                if pkg["id"] == root["id"]:
                    day = self._next_root_visit(root, day)
                else:
                    found = cad.after(day)
                    while found is not None and not (self._in_season(pkg, found.isoformat())
                                                     and self._in_season(root, found.isoformat())):
                        found = cad.after(found)
                    day = found and found.isoformat()
                if day is None:
                    return
                own = pkg["id"] == root["id"]
                yield {"on": day, "number": self._visit_number(root, day, 0) if own else cad.number(day),
                       "hours": self._visit_hours(root, day) if root["unit"] == "hours" else None}
                if until and day > until:
                    return
            return
        state = self._package_state(root)
        wo = state["open"]
        day = wo["visit_on"] if wo else state["next_visit"]
        number = state["raised"] + (0 if wo else 1)
        for _ in range(MAX_VISITS_READ):
            if day is None:
                return
            met = self._met(root, day)
            if day > start:
                yield {"on": day, "number": met.number if met else number, "hours": None}
                if until and day > until:
                    return
            day, number = self._next_root_visit(root, day), number + 1

    def _visit_after(self, task, pkg, root, member, start: str, reading, choice) -> dict:
        """The visit a task counted from ``start`` is next done on, or its own job (see _own_clock)."""
        limits = self._own_limits(task, pkg, root, member, start, reading)
        limit, half = limits["on"], limits["half"]
        window = self._tolerance_days(root)
        out = {"from": start, "reading": limits["reading"], "limit": limit, "limit_reading": limits["limit_reading"],
               "window": window, "visit": None, "own_job": None, "needs_choice": False, "choice": None,
               "before": None, "after": None, "days_late": None, "undated": limit is None}
        if limit is None:
            return self._visit_by_reading(out, root, choice)
        latest = (date.fromisoformat(limit) + timedelta(days=window)).isoformat()
        early, fits = None, []
        for visit in self._visits_from(root, pkg, start, latest):
            if visit["on"] <= limit:
                early = visit
            elif out["after"] is None:
                out["after"] = visit
            if half <= visit["on"] <= latest:
                fits.append(visit)
        out["before"] = early
        if out["after"]:
            out["days_late"] = (date.fromisoformat(out["after"]["on"]) - date.fromisoformat(limit)).days

        def gap(v):
            return abs((date.fromisoformat(v["on"]) - date.fromisoformat(limit)).days)
        if fits:
            return {**out, "visit": min(fits, key=lambda v: (gap(v), v["on"]))}
        out["needs_choice"], out["choice"] = True, choice
        if choice == "wait" and out["after"]:
            return {**out, "visit": out["after"]}
        if choice == "visit" and early:
            return {**out, "visit": early}
        return {**out, "own_job": limit}

    def _visit_by_reading(self, out: dict, root: dict, choice) -> dict:
        """The same for a package by hours with nothing to put its hours on dates (no duty, no rate):
        by the readings its visits are due at. No window: a window is in days."""
        cad = self._cadence(root)
        start, target = out["reading"], out["limit_reading"]
        k = max(cad.first, int((start - cad.anchor_reading) // cad.every) + 1)
        marks: list[dict] = []
        while len(marks) < MAX_VISITS_READ and (not marks or marks[-1]["hours"] <= target):
            marks.append({"on": None, "number": k + 1 + cad.shift, "hours": cad.anchor_reading + k * cad.every})
            k += 1
        early = next((v for v in reversed(marks) if v["hours"] <= target), None)
        late = next((v for v in marks if v["hours"] > target), None)
        out |= {"before": early, "after": late}
        if early and early["hours"] >= start + (target - start) / 2:
            return {**out, "visit": early}
        out["needs_choice"], out["choice"] = True, choice
        picked = late if choice == "wait" else early if choice == "visit" else None
        return {**out, "visit": picked}

    def _own_limits(self, task, pkg, root, member, start: str, reading) -> dict:
        """When a task counted from ``start`` reaches its limit: {on, half (the middle of its
        interval), reading (it counts from), limit_reading}. The shorter of its own interval(s) and
        its turn on the visits."""
        from backend.maintenance.core.dates_costs import add_interval
        from backend.maintenance.core.measurements import _is_calendar

        days = [add_interval(start, amount, unit) for amount, unit in
                ((task.get("interval"), task.get("unit")), (task.get("also_interval"), task.get("also_unit")))
                if amount and unit and _is_calendar(unit)]
        target = None
        if root["unit"] == "hours":
            cad = self._cadence(root)
            own = [float(amount) for amount, unit in ((task.get("interval"), task.get("unit")),
                                                      (task.get("also_interval"), task.get("also_unit")))
                   if amount and unit and not _is_calendar(unit)]
            reading = cad.reading_on(start) if reading is None else float(reading)
            target = reading + min([*own, turn(member) * cad.every])
            by_hours = cad.date_of(target)
            if by_hours is not None:
                days.append(by_hours.isoformat())
        else:
            days.append(add_interval(start, pkg["every"] * turn(member), pkg["unit"]))
        days = [d for d in days if d]
        if not days:
            return {"on": None, "half": None, "reading": reading, "limit_reading": target}
        limit = max(min(days), start)
        a, b = date.fromisoformat(start), date.fromisoformat(limit)
        return {"on": limit, "half": (a + timedelta(days=(b - a).days / 2)).isoformat(), "reading": reading,
                "limit_reading": target}

    def _own_turn(self, task: dict, entry: dict | None, member: dict, number: int | None, day: str | None) -> bool:
        """Whether a packaged task is on the visit numbered ``number`` (on ``day``; None: known only
        by its reading): by its visit rule, or, counted from its own day, on the visit nearest its
        limit and each turn after. ``number`` None: a package counted from its last visit, far ahead,
        where only the day is known."""
        clock = self._own_clock(task, entry) if task.get("restart") else None
        nth = turn(member)
        if number is None:
            visit = (clock or {}).get("visit")
            return not visit or day >= visit["on"]
        if clock is None:
            return (number - 1) % nth == 0
        if "phase" in clock:
            return number > clock["phase"] and (number - clock["phase"]) % nth == 0
        visit = clock["visit"]
        if visit is None:
            return False
        if day < visit["on"] if day is not None and visit["on"] else number < visit["number"]:
            return False
        return (number - visit["number"]) % nth == 0

    def own_job_limit(self, task: dict) -> str | None:
        """The day a packaged task's limit runs out, when it's due then on a job of its own and not on a
        visit; None for any other task."""
        entry = self._package_index().get(task["id"]) if task.get("restart") else None
        if not entry or not entry["active"] or self._own_job_due(task, entry) is None:
            return None
        return (self._own_clock(task, entry) or {}).get("own_job")

    def _own_job_due(self, task: dict, entry: dict) -> dict | None:
        """A packaged task due on a job of its own, not on a visit: the package part of its due date
        (as _package_due gives it); None when a visit does it."""
        clock = self._own_clock(task, entry) if task.get("restart") else None
        if clock is None or "phase" in clock or clock["visit"] is not None or self._owed(task):
            return None
        root, pkg = entry["root"], entry["package"]
        # Its limit, or the day it's been put off to (visit_moves.py).
        due = clock["own_job"] and self.own_job_day(task, clock["own_job"])
        out = {"package": {"id": pkg["id"], "name": pkg["name"], "active": entry["active"]}, "next_due": due,
               "overdue": bool(due) and due < self.today(), "due_by": "own_job"}
        if root["unit"] == "hours":
            out["due_at_reading"] = clock["limit_reading"]
        return out
