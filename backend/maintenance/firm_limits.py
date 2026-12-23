"""A task's own limit with no room to spare: one set by law, or one that prevents a harmful failure.

A visit may come up to 10% past an ordinary task's own limit before it's said (``package_limits``).
Not for a task whose source is a law, regulation or standard, or one that prevents a failure mode with
a safety or environmental consequence, hidden or not: for those a visit even one day, or any hours,
past the limit is said, and the words say why.

What that takes, that the 10% otherwise covers:

* **The visits' real dates, not an average.** A month is 28 to 31 days, and the first Saturday of the
  month comes 28 to 35 days after the last. Visits by months or years are checked date by date, each
  against the limit counted from the one before (``Firm.apart``), over the years a pattern takes to
  repeat; visits by days, weeks or hours against the shortest the limit can be.
* **From when it was last done**, not from the visit it was done on: done two days early, the next
  visit is two days further off.
* **An offer of every Nth visit** only where the first of those visits is in time too.

A limit in months counted from the last day of a month runs to the last day of its month, so a visit
on the last day of every month keeps a limit of 1 month.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta
from functools import lru_cache

from backend.maintenance import how_often
from backend.maintenance.core.dates_costs import add_interval
from backend.maintenance.core.limits import LATEST_DAY, _DAYS_PER
from backend.maintenance.core.measurements import _is_calendar
from backend.maintenance.rcm_decisions import SERIOUS, mode_consequence
from backend.maintenance.schedule import Cadence

BY_LAW = "statutory"
#: How far ahead visits by months or years are checked: a pattern's gaps all come round within 12 years.
CHECK_DAYS = 12 * 366
#: The fewest dates checked, for visits every few years.
CHECK_DATES = 24


def _month_end(day: date) -> bool:
    return (day + timedelta(days=1)).month != day.month


@lru_cache(maxsize=50_000)
def last_day(done: str, n: float, unit: str) -> str:
    """The last day a limit of ``n`` ``unit`` counted from ``done`` allows."""
    end = add_interval(done[:10], n, unit) or LATEST_DAY
    if unit in ("months", "years") and float(n).is_integer() and _month_end(date.fromisoformat(done[:10])):
        day = date.fromisoformat(end)
        while not _month_end(day):
            day += timedelta(days=1)
        end = day.isoformat()
    return end


@lru_cache(maxsize=500)
def shortest_days(n: float, unit: str) -> int:
    """The fewest days a limit can be: 1 month is 28, 6 months 181, a year 365."""
    if unit not in ("months", "years"):
        return int(n * _DAYS_PER[unit] + 1e-9)
    starts = [date(y, m, 1) for y in range(2025, 2029) for m in range(1, 13)]
    return min((date.fromisoformat(add_interval(d.isoformat(), n, unit) or LATEST_DAY) - d).days for d in starts)


@lru_cache(maxsize=500)
def visit_dates(cad: Cadence) -> tuple[str, ...]:
    """The dates of visits by months or years, as far ahead as their pattern takes to repeat. None for visits
    by days or weeks: those are always as far apart."""
    if cad.unit not in ("months", "years"):
        return ()
    end = min((cad.anchor + timedelta(days=CHECK_DAYS)).isoformat(), LATEST_DAY)
    days = cad.dates(cad.anchor, end)
    if len(days) < CHECK_DATES:
        days = cad.dates(cad.anchor, LATEST_DAY, limit=CHECK_DATES)
    return tuple(d.isoformat() for d in days)


@dataclass(frozen=True)
class Firm:
    """A limit with no room to spare. ``words``: why, to follow the limit ("6 months, set by law,
    regulation or a standard"). ``dates``: the visits of a package by months or years; ``nth``: the task is
    on every Nth of them; ``rule``: the dates of its own calendar rule."""

    words: str
    dates: tuple[str, ...] = ()
    nth: int = 1
    rule: Cadence | None = None

    def last_day(self, done: str, lim: dict) -> str:
        """The last day ``lim`` allows after ``done``: on a pattern, never before the pattern's own next date."""
        end = last_day(done, lim["n"], lim["unit"])
        if self.rule and lim["i"] == 0:
            found = self.rule.after(done)
            end = max(end, found.isoformat()) if found else end
        return end

    def apart(self, lim: dict, gap: float | None) -> tuple[bool, int | None]:
        """(whether visits come too far apart for ``lim``, the most days apart they come where that's what
        puts them past it). ``gap``: the step between them, in the limit's unit (days on the calendar)."""
        if not _is_calendar(lim["unit"]):
            return gap is not None and gap > lim["n"] + 1e-9, None
        if not self.dates:
            return gap is not None and gap > shortest_days(lim["n"], lim["unit"]) + 1e-9, None
        most = max(((date.fromisoformat(b) - date.fromisoformat(a)).days
                    for a, b in zip(self.dates, self.dates[self.nth:]) if b > self.last_day(a, lim)), default=0)
        return most > 0, most or None


class FirmLimitOps:
    """Which tasks have a limit with no room to spare (methods added to ``Maintenance``)."""

    def _firm_words(self, task: dict) -> str | None:
        """Why a task's own limit has no room to spare, to follow the limit in a sentence, or None."""
        memo = self._memo.setdefault("firm_words", {})
        if task["id"] not in memo:
            words = ", set by law, regulation or a standard" if task.get("source") == BY_LAW else ""
            found = {str(mode_consequence(mode)[1] or "").strip().lower()
                     for mode in self.s.out(self.org, task["id"], "MITIGATES") if not mode.get("retired")}
            harm = " and ".join(c for c in SERIOUS if c in found)
            memo[task["id"]] = words + (f", and it prevents a failure with {harm} consequences" if harm else "") or None
        return memo[task["id"]]

    def _firm(self, task: dict, cad=None, nth: int = 1) -> Firm | None:
        """A task's limits as ones with no room to spare on the visits of ``cad`` (a calendar package's
        dates; None for one by operating hours), or None for an ordinary task."""
        words = self._firm_words(task)
        if words is None:
            return None
        rule = task.get("rule")
        own = how_often.cadence(rule, task["start"]) if rule and rule["kind"] not in ("every", "shutdowns") else None
        return Firm(words, visit_dates(cad) if cad is not None else (), nth, own)

    def _firm_offer(self, task: dict, entry: dict, firm: Firm, dues: list[dict], limits: list[dict],
                    bases: dict, most: int) -> int:
        """The most of its visits, up to every ``most``-th, a task could skip to and never pass a limit of its
        own, its first visit then included. Its own ``every_nth`` when it can't, or nothing says."""
        from backend.maintenance.package_limits import compare, nth_of

        pkg, root, member = entry["package"], entry["root"], entry["member"]
        nth, state = nth_of(member), self._package_state(root)
        by_hours = root["unit"] == "hours"
        for to in range(most, nth, -1):
            if to % nth:
                continue
            tried = {**member, "visit_rule": "nth", "every_nth": to}
            visits = {**self._visit_steps(pkg, tried), "on": None, "hours": None, "dated": True}
            if task["id"] in state["on_open"]:
                # On a job now: the visits after it are never further off than the step.
                visits |= {"on": state["open"]["visit_on"], "hours": state["open"].get("visit_hours")}
            else:
                start = (date.fromisoformat(state["next_visit"]) - timedelta(days=1)).isoformat() \
                    if state["next_visit"] else None
                visits["on"] = start and self._later_visit(root, pkg, tried, start)
                if not visits["on"]:
                    return nth
                visits["hours"] = self._cadence(root).hours_on(visits["on"]) if by_hours else None
            if compare(limits, dues, visits, self.today(), bases, firm=replace(firm, nth=to)) is None:
                return to
        return nth
