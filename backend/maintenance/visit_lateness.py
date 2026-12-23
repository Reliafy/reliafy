"""When a work package's visit is late by its meter, and when a line left off a visit is.

A tolerance in hours (a package by operating hours): the visit due at 500 h with a tolerance of
50 h is late once a reading of its hours counter is past 550 h, whatever the date it was expected
on. Hours run while the package is paused don't count. When no reading says (the latest one is
older than the day it's expected to pass 550 h), it isn't called late: the answer says which
reading is missing. A tolerance in days, and a package with none, keep the date rule
(``PackageOps._lateness``).

A line left off a visit ("not done" when its work order was closed) keeps that visit as its due
date and is late once that visit's tolerance has passed, until it's done. It still goes on the
next visit, or on a job of its own. Forecasts and drafts go by the package's next visit, as
before.

Everything here is worked out on read from what the log already holds: no event of its own.
"""

from __future__ import annotations

from datetime import date

from backend.maintenance.next_due import DATED_BASES, day_words


def hours_words(value: float) -> str:
    return f"{value:,.6g} h"


class VisitLatenessOps:
    """Lateness by the meter, and of lines left off a visit (methods added to ``Maintenance``)."""

    # -- a tolerance in hours --

    @staticmethod
    def _meter_tolerance(pkg: dict) -> float | None:
        """The hours a visit may run past its reading (a package by operating hours with a tolerance in
        hours), else None: its lateness goes by dates."""
        tol = pkg.get("tolerance") or {}
        if pkg.get("unit") != "hours" or tol.get("unit") != "hours" or not tol.get("amount"):
            return None
        return float(tol["amount"])

    @staticmethod
    def _meter_day(cad, hours: float) -> tuple[date | None, bool]:
        """The day the counter reaches ``hours`` and whether that rests on more than running all day
        (an operating plan, its readings' rate, a reading). The cadence's own basis is left as it was."""
        kept = cad.basis, cad.note
        cad.basis = None
        day = cad.date_of(hours)
        known = (cad.basis or {}).get("kind") in DATED_BASES
        cad.basis, cad.note = kept
        return day, known

    def _meter_visit(self, root: dict, found: date, floor: str) -> date | None:
        """With a tolerance in hours, the first visit from ``found`` that no reading says is past it, though
        its day is before ``floor``: it hasn't been raised, and is still to do. None: none is."""
        tol = self._meter_tolerance(root)
        cad = self._cadence(root)
        if tol is None or not cad.readings:
            return None
        day: date | None = found
        while day is not None and day.isoformat() < floor:
            if (cad.hours_on(day) or 0.0) + tol >= float(cad.readings[-1]["value"]) - 1e-9:
                return day
            day = cad.after(day)
        return None

    def _hours_paused(self, root: dict, cad, since: str, today: str) -> float:
        """Hours run while the package was paused, from ``since``: they don't make a visit late."""
        total = 0.0
        for start, end, _ in self._pause_spans(root):
            a, b = max(start, since), min(end or today, today)
            if a < b:
                total += max(0.0, cad.reading_on(b) - cad.reading_on(a))
        return total

    def _meter_lateness(self, root: dict, visit_on: str, hours: float | None, today: str,
                        put_off_to: float | None = None) -> dict | None:
        """``_lateness`` for a tolerance in hours: late once a reading is past the visit's hours plus the
        tolerance. by_meter: {due_at, late_after, reading, over, known, text}; known is False when the
        latest reading is too old to say. ``put_off_to``: the reading the visit was put off to, on time until
        then when that's later. None: this package's lateness goes by dates."""
        tol = self._meter_tolerance(root)
        if tol is None:
            return None
        cad = self._cadence(root)
        due_at = hours if hours is not None else cad.hours_on(visit_on)
        if due_at is None:
            return None
        due_at = self._hours_owed_from(root, cad, float(due_at))
        paused_hours = self._hours_paused(root, cad, visit_on, today)
        late_after = max(due_at + tol, put_off_to or 0.0) + paused_hours
        last = cad.readings[-1] if cad.readings else None
        until, dated = self._meter_day(cad, late_after)
        over = float(last["value"]) - late_after if last else 0.0
        past = over > 1e-9
        paused = bool(self._pause_now(root, today))
        late = past and not paused
        known = past or (last is not None and (until is None or until.isoformat() >= today))
        missed = 0
        while late and missed < 1000:
            mark = due_at + missed * cad.every
            if max(mark + tol, put_off_to or 0.0) + paused_hours >= float(last["value"]) - 1e-9:
                break
            missed += 1
        reading = last and {"value": last["value"], "on": last["on"][:10]}
        if past:
            text = (f"{hours_words(last['value'])} on {day_words(last['on'])}: {hours_words(over)} past the "
                    f"{hours_words(late_after)} it had until")
        elif known:
            text = (f"On time until {hours_words(late_after)} "
                    f"({hours_words(last['value'])} on {day_words(last['on'])})")
        else:
            since = f"since {day_words(last['on'])} " if last else ""
            text = (f"On time until {hours_words(late_after)}. No reading {since}says whether it has passed that: "
                    "record the hours to know")
        return {"late": late, "on_time_until": until.isoformat() if until and dated else None,
                "visits_missed": max(1, missed) if late else 0,
                "days_late": max(0, (date.fromisoformat(today) - until).days) if late and until else 0,
                "paused": paused, "out_of_season": False,
                "by_meter": {"due_at": due_at, "late_after": late_after, "reading": reading,
                             "over": over if past else 0.0, "known": known, "text": text}}

    # -- a line left off a visit --

    def _left_off(self, task: dict, entry: dict | None) -> dict | None:
        """The visit a packaged task was first left off and hasn't been done since: {visit_on,
        work_order, reason, late, days_late}, or None. Late as that visit would be (its tolerance, the
        package's pauses and season)."""
        if not entry or not entry["active"] or not self._owed(task):
            return None
        memo = self._memo.setdefault("left_off", {})
        key = (task["id"], self.today())
        if key not in memo:
            root, done = entry["root"], task.get("last_done")
            found = []
            for w in self.s.inn(self.org, root["id"], "RAISED_FROM"):
                if w["label"] != "WorkOrder" or not w.get("visit_on") or (done and w["visit_on"] <= done):
                    continue
                hit = next((r for r in w.get("released") or [] if r["task_id"] == task["id"]), None)
                if hit:
                    found.append((w["visit_on"], w["number"], w, hit))
            first = min(found, key=lambda x: x[:2], default=None)
            wo, line = (first[2], first[3]) if first else ({}, {})
            visit_on = self._line_visit(root, task, wo) if wo else task["owed_from"]
            hours = wo.get("visit_hours") if visit_on == wo.get("visit_on") else None
            state = self._lateness(root, visit_on, self._tolerance_days(root), self.today(), hours)
            memo[key] = {"visit_on": visit_on, "reason": line.get("reason") or "",
                         "work_order": {"id": wo["id"], "number": wo["number"]} if wo else None,
                         "late": state["late"], "days_late": state["days_late"]}
        return memo[key]

    def _line_visit(self, root: dict, task: dict, wo: dict) -> str:
        """The visit a line was on its work order for: the one it was raised for, or the later one that
        added the line while it was open."""
        through = wo.get("covers_to") or wo["visit_on"]
        if root["timing"] == "fixed" and through > wo["visit_on"]:
            tree, day = self._package_tree(root), wo["visit_on"]
            while day and day <= through:
                if any(t["id"] == task["id"] for t, _, _ in self._visit_tasks(
                        root, tree, day, self._visit_number(root, day, 0), owed=False)):
                    return day
                day = self._next_root_visit(root, day)
        return wo["visit_on"]

    def _with_left_off(self, task: dict, entry: dict | None, due: str | None, overdue: bool) -> tuple:
        """A packaged task's due date and whether it's overdue, with the visit it was left off: due then,
        and late as that visit is. (due, overdue, the visit or None)."""
        left = self._left_off(task, entry)
        if left is None:
            return due, overdue, None
        return min(due or left["visit_on"], left["visit_on"]), bool(overdue or left["late"]), left
