"""``visits.<action>``: putting a visit off or skipping it, its notice and working days, and spreading
first dates.
"""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from pydantic import Field

from backend.maintenance.mcp_helpers import _d
from backend.maintenance.mcp_tables import VISITS
from backend.maintenance.mcp_tools.shared import m_for, run
from backend.mcp_actions import choice as _choice


def maintenance_visits(
        action: _choice(VISITS), ctx: Context,
        target_id: Annotated[str | None, Field(description=(
            "A task's, a work package's or an open work order's id."))] = None,
        reason: str | None = None,
        to: Annotated[str | None, Field(description="defer: the new date, after the one it's due on now.")] = None,
        to_reading: Annotated[float | None, Field(description=(
            "defer, a task or package by use: the meter reading it's put off to, instead of to."))] = None,
        legal_ok: Annotated[bool | None, Field(description=(
            "A law, regulation or standard requires a task on it, and the person responsible says it may "
            "be moved. Ask; never assume."))] = None,
        passed_too: Annotated[bool | None, Field(description=(
            "skip, a package with more than one visit passed: skip those too (left out: they stay due)."))] = None,
        days: Annotated[int | None, Field(ge=0, le=366, description=(
            "set_notice: how many days before it's due the daily run raises its job (left out: the usual "
            "14)."))] = None,
        moves: Annotated[Literal["stay", "before", "after"] | None, Field(description=(
            "What a visit on a non-working day does: stay, or the working day before or after. "
            "set_non_working: left out, as its place's working days say."))] = None,
        weekdays: Annotated[list[str] | None, Field(description=(
            "set_working_days: the days worked (Monday ...). Left out: kept."))] = None,
        holidays: Annotated[list[dict[str, Any]] | None, Field(description=(
            "set_working_days: [{from: date, to?: last day, name?}], all of them ([] clears). Left out: "
            "kept."))] = None,
        location_id: Annotated[str | None, Field(description=(
            "set_working_days: a place's own (left out: the workspace's)."))] = None,
        clear: Annotated[bool | None, Field(description=(
            "set_working_days: a place goes back to what it's inside uses; the workspace, to none."))] = None,
        ids: Annotated[list[str] | None, Field(description=(
            "spread: the same task (or package) on each asset, in the order they start; several tasks each "
            "are spread one by one."))] = None,
        start: Annotated[str | None, Field(description="spread: the first date (default today).")] = None,
        dry_run: bool | None = None) -> dict[str, Any]:
    """Visits: put one off, skip it, how early its job is raised, working days, first dates spread out.
    How-to: maintenance guide topics run (moving a visit) and plan (notice, working days, spreading)."""
    m = m_for(ctx)
    if action == "defer":
        return run(m.defer_visit, target_id, to, reason or "", to_reading, bool(legal_ok))
    if action == "skip":
        return run(m.skip_visit, target_id, reason or "", bool(legal_ok), bool(passed_too))
    if action == "put_back":
        return run(m.put_visit_back, target_id)
    if action == "set_notice":
        return run(m.set_notice, target_id, days)
    if action == "set_non_working":
        return run(m.set_non_working, target_id, moves)
    if action == "set_working_days":
        return run(m.set_working_days, weekdays, holidays, moves, location_id, bool(clear))
    return run(m.spread_first_dates, ids, start, _d(dry_run, True))
