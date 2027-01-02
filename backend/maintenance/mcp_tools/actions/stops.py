"""``stops.<action>``: when an asset was stopped, on a job, a failure report or the asset itself."""
from typing import Annotated, Any

from mcp.server.mcpserver import Context
from pydantic import Field

from backend.maintenance.mcp_tables import STOPS
from backend.maintenance.mcp_tools.shared import m_for, run
from backend.mcp_actions import choice as _choice


def maintenance_stops(
        action: _choice(STOPS), ctx: Context,
        stop_id: str | None = None,
        work_order_id: Annotated[str | None, Field(description="add: the job it was stopped for.")] = None,
        report_id: Annotated[str | None, Field(description="add: the failure report of what stopped it.")] = None,
        position_id: Annotated[str | None, Field(description=(
            "What stopped (left out: what the job or report is on). A position above it if that stopped too."))] = None,
        started: Annotated[str | None, Field(description=(
            "When it stopped: 2026-11-02T13:20, in the workspace's time zone unless it has an offset."))] = None,
        ended: Annotated[str | None, Field(description="When it ran again; left out or '': still stopped.")] = None,
        hours: Annotated[float | None, Field(description="How long, when the times aren't known (with on).")] = None,
        on: Annotated[str | None, Field(description="With hours: the day (default today).")] = None,
        planned: Annotated[bool | None, Field(description=(
            "add, left out: false on a breakdown's job or a failure report, true on any other job."))] = None,
        note: str | None = None) -> dict[str, Any]:
    """When an asset was stopped, and for how long. How-to: maintenance guide topic run."""
    m = m_for(ctx)
    if action == "add":
        return run(m.add_stop, position_id, work_order_id, report_id, started, ended, on, hours, planned, note or "")
    if action == "update":
        given = {"started": started, "ended": ended, "on": on, "hours": hours, "planned": planned, "note": note,
                 "position_id": position_id}
        return run(m.update_stop, stop_id, **{k: v for k, v in given.items() if v is not None})
    return run(m.remove_stop, stop_id)
