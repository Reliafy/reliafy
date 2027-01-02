"""``calendar.<action>`` (jobs and coming visits by day, and the hours each week needs) and ``trade_hours.set`` (the
hours each trade has).
"""
from typing import Annotated, Any

from mcp.server.mcpserver import Context
from pydantic import Field

from backend.maintenance.calendar_tables import CALENDAR, TRADE_HOURS
from backend.maintenance.mcp_tools.shared import DateText, m_for, run
from backend.mcp_actions import choice as _choice


def maintenance_calendar(
        action: _choice(CALENDAR), ctx: Context, start: DateText = None, end: DateText = None,
        on: Annotated[str | None, Field(description="A position's id or a location's.")] = None,
        trade: str | None = None,
        per_day: Annotated[int | None, Field(ge=1, le=5000, description="How many each day lists.")] = None,
        weeks: Annotated[int | None, Field(ge=1, le=52)] = None,
        person: Annotated[str | None, Field(description="'me', a member's uid, 'nobody', 'group:<its id>', or 'name:' "
                                                        "and a name as it was typed.")] = None,
        priority: Annotated[str | None, Field(description="urgent, high, normal or low; none: those without one.")] = None,
) -> dict[str, Any]:
    """The calendar: open jobs and coming visits by day, and the hours each week needs by trade. Move a job with
    work_orders.update (planned_for), a visit with visits.defer. How-to: guide topic run."""
    m = m_for(ctx)
    if action == "show":
        return run(m.calendar, start, end, on, trade, per_day, person=person, priority=priority)
    return run(m.work_ahead, weeks, on, trade, person, priority)


def maintenance_trade_hours(
        action: _choice(TRADE_HOURS), ctx: Context,
        hours: Annotated[dict[str, float | None] | None, Field(description="{trade: hours a week, or null}.")] = None,
) -> dict[str, Any]:
    """The hours a week each trade has, which calendar.work_ahead compares with the work. How-to: guide topic run."""
    return run(m_for(ctx).set_trade_hours, hours)
