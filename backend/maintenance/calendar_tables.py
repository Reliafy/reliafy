"""The maintenance tool's actions on the calendar (work_calendar.py): what each takes, and its text. Kept beside
the other areas' tables (mcp_tables.py), which reads them from here."""

from __future__ import annotations

CALENDAR: dict[str, tuple[str, str, str]] = {
    "show": ("", "start end on trade person priority per_day", """The open jobs and coming visits on each day from start
        to end (today, for four weeks, left out; 62 days at most), with days off and planned shutdowns. on: only what's
        at that asset or place, or inside it; person and priority: as people_data.work_orders takes them, a visit going
        by who usually does its task or package. A job is on its planned date, else its due date; a visit nobody has raised a
        job for, on the plan's dates (12 months ahead). late: work whose day has gone (late false: still inside its
        on-time days); no_date: open jobs with neither date. Each day lists per_day (20 left out); count is all.
        short_parts: what the stores won't have by its day, on an entry in the next 30 days."""),
    "work_ahead": ("", "weeks on trade person priority", """The hours each week needs by trade (12 weeks left out), from what the
        tasks of its jobs and visits say they need, against the hours each trade has (has; less in a week with days
        off), and over: the trades with more work than hours (neither with on, person or priority: a trade's
        hours are for all the work; a job counts whole for each person on it). no_hours: its jobs and visits with a task
        that has no hours entered, so its hours are at least what it says. late and no_date are in no week."""),
}
TRADE_HOURS: dict[str, tuple[str, str, str]] = {
    "set": ("hours", "", """The hours a week each trade has in all: {"Fitter": 76} (null clears one; a trade
        left out is kept). calendar.work_ahead reads them (trades)."""),
}
#: Not in the maintenance tool's listing (its action list is full): guide topic run names them.
GUIDE_ONLY = frozenset({*(f"calendar.{name}" for name in CALENDAR), *(f"trade_hours.{name}" for name in TRADE_HOURS)})
#: The calendar only reads: nothing in it is a change for a batch.
NOT_IN_A_BATCH = frozenset(f"calendar.{name}" for name in CALENDAR)
