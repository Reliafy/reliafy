"""``packages.<action>``: work packages (the tasks done on one visit).
"""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from pydantic import Field

from backend.maintenance.mcp_helpers import _d
from backend.maintenance.mcp_tables import PACKAGES, Shutdown
from backend.maintenance.mcp_tools.shared import m_for, run
from backend.mcp_actions import choice as _choice


PackageTasks = Annotated[list[dict[str, Any] | str] | None, Field(description=(
    "Task ids, or [{task_id, visit_rule?: every|nth, every_nth?: N (nth: the first visit and every Nth after), "
    "suppresses?: [task ids it covers on a visit]}]. update: visit rules of tasks in it already."))]


def maintenance_packages(
        action: _choice(PACKAGES), ctx: Context, package_id: str | None = None, name: str | None = None,
        position_id: str | None = None, location_id: str | None = None,
        parent_id: Annotated[str | None, Field(description=(
            "A layer: the package it sits on (its visits fall on the parent's)."))] = None,
        timing: Annotated[Literal["fixed", "from_last_visit"] | None, Field(description=(
            "What the next one counts from. fixed (default): the plan's dates, from anchor; from_last_visit: the "
            "day it was done (the close date plus the interval)."))] = None,
        every: Annotated[int | None, Field(ge=1, description="Every how many units (default 1).")] = None,
        unit: Annotated[Literal["days", "weeks", "months", "years", "hours"] | None, Field(description=(
            "hours: by operating hours on the position's hours counter (a 50 h service), holding tasks by "
            "hours; its visits are dated through the operating plan, else the counter's rate."))] = None,
        visit_cost: Annotated[float | None, Field(ge=-1, description=(
            "update: each visit's cost besides its tasks (call-out, setup); -1 clears it."))] = None,
        anchor_reading: Annotated[float | None, Field(ge=0, description=(
            "unit hours: the counter reading its visits count from (default the reading on the anchor date)."))]
        = None,
        weekday: Annotated[Literal["monday", "tuesday", "wednesday", "thursday", "friday", "saturday",
                                   "sunday"] | None, Field(description=(
            "With weeks: on that day; with months and nth: that day of the month (the first Saturday)."))]
        = None,
        nth: Annotated[Literal[1, 2, 3, 4, 5, -1, -2, -3, -4, -5] | None, Field(description=(
            "With weekday and months (or years and month): which one (1 first, -1 last; a 5th skips months "
            "with none)."))] = None,
        day: Annotated[int | None, Field(ge=1, le=31, description=(
            "With months (or years and month): the day of the month."))] = None,
        month: Annotated[int | None, Field(ge=1, le=12, description=(
            "With years: the month, with weekday and nth (the first Tuesday of November) or day."))] = None,
        clear_pattern: bool | None = None,
        anchor: Annotated[str | None, Field(description=(
            "The date the cadence counts from (default today)."))] = None,
        tolerance: Annotated[float | None, Field(ge=0, description=(
            "How long after a visit's date it's still on time (Saturday, Sunday still fine: 1 day)."))] = None,
        tolerance_unit: Annotated[Literal["days", "hours"] | None, Field(description=(
            "days (default), or hours on a package by operating hours: late by its counter's readings."))] = None,
        trade: str | None = None, notes: str | None = None, tasks: PackageTasks = None,
        task_id: str | None = None, visit_rule: Literal["every", "nth"] | None = None,
        every_nth: Annotated[int | None, Field(ge=2, le=100)] = None,
        suppresses: Annotated[list[str] | None, Field(description=(
            "Tasks this one covers: left off a visit it's on (not done, not overdue for it)."))] = None,
        reason: str | None = None,
        until: Annotated[str | None, Field(description=(
            "pause: the return date; it's back by itself then (none: open-ended, flagged)."))] = None,
        full_visit: Annotated[bool | None, Field(description=(
            "pause / resume: the first visit back carries every task due while paused (default true)."))]
        = None,
        season: Annotated[dict[str, Any] | None, Field(description=(
            "Active only part of the year: {months: [10, 11, 12, 1, 2, 3]} or {start: 'MM-DD', end: 'MM-DD'}; "
            "update: {} for all year."))] = None, shutdown: Shutdown = None,
        covers: Annotated[list[str] | None, Field(description=(
            "set_overlap: top packages on the same asset this one covers ([] clears)."))] = None,
        joins: Annotated[list[str] | None, Field(description=(
            "set_overlap: top packages whose nearby visit this one moves to ([] clears)."))] = None,
        needs: Annotated[list[str] | None, Field(description=(
            "set_overlap: top packages (a shutdown) this one is done only at ([] clears)."))] = None,
        early_days: Annotated[int | None, Field(ge=0, le=366, description=(
            "set_overlap: days early a visit may be brought forward (the late side is tolerance)."))] = None,
        when_covered: Annotated[Literal["restart", "keep", "by_timing"] | None, Field(description=(
            "set_overlap: its clock after a covered or moved visit; by_timing: on the plan's dates keep, the "
            "rest restart."))] = None,
        dry_run: Annotated[bool | None, Field(description=(
            "set_overlap: save nothing, and answer with the next visits as they'd be."))] = None,
        accept: Annotated[bool | None, Field(description=(
            "accept_limit: false takes back an acceptance (default true, with a reason)."))] = None) -> dict[str, Any]:
    """Work packages: tasks done together on one visit (the weekly check), raising one work order per
    visit, with layers adding lines on some visits (the first Saturday of the month). How-to: maintenance
    guide topic plan (making them) and run (their work orders)."""
    m = m_for(ctx)
    if action == "propose":
        return run(m.propose_packages, position_id, location_id, weekday)
    if action == "create":
        def create():
            m.check_shutdown(shutdown)  # refused before the package is made
            made = m.create_package(name, position_id, location_id, parent_id, _d(timing, "fixed"),
                                    _d(every, 1), _d(unit, "weeks"), weekday, nth, day, anchor, tolerance,
                                    tolerance_unit, trade or "", notes or "", tasks, season, month,
                                    anchor_reading)
            return m.set_package_shutdown(made["id"], shutdown) if shutdown else made
        return run(create)
    if action == "update":
        def update():
            m.check_shutdown(shutdown)
            out = m.update_package(package_id, name, timing, every, unit, weekday, nth, day,
                                   bool(clear_pattern), anchor, tolerance, tolerance_unit, trade, notes, tasks,
                                   ... if season is None else season, month, anchor_reading)
            if visit_cost is not None:
                out = m.set_package_visit_cost(package_id, None if visit_cost < 0 else visit_cost)
            return m.set_package_shutdown(package_id, shutdown) if shutdown is not None else out
        return run(update)
    if action == "add_task":
        return run(m.add_package_task, package_id, task_id, visit_rule, every_nth, suppresses)
    if action == "remove_task":
        return run(m.remove_package_task, package_id, task_id)
    if action == "accept_limit":
        return run(m.accept_task_limit, package_id, task_id, reason or "", accept is not False)
    if action == "pause":
        return run(m.pause_package, package_id, reason or "", until, full_visit)
    if action == "resume":
        return run(m.resume_package, package_id, full_visit)
    if action == "set_overlap":
        return run(m.preview_package_overlap if dry_run else m.set_package_overlap, package_id, covers, joins, needs, early_days, when_covered)
    if action == "retire":
        return run(m.retire_package, package_id, reason or "")
    return run(m.restore_package, package_id)
