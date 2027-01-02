"""``people.<action>`` and ``people_data.<action>``: who does the work, how urgent it is, and who usually does it
(refused while work orders are turned off).
"""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from pydantic import Field

from backend.maintenance.mcp_helpers import _d
from backend.maintenance.mcp_tools.shared import DateText, m_for, run, work_orders_gate
from backend.maintenance.people_tables import PEOPLE, PEOPLE_DATA
from backend.mcp_actions import choice as _choice

Person = dict[str, Any]


def maintenance_people(
        action: _choice(PEOPLE), ctx: Context, work_order_ids: list[str] | None = None,
        people: Annotated[list[Person] | None, Field(description=(
            "[{uid}] (a member: people_data.team; 'me') or [{name}] (somebody outside the team), the lead first; the lead "
            "can be {group_id}, a group."))] = None,
        work_order_id: str | None = None,
        priority: Literal["urgent", "high", "normal", "low", ""] | None = None, planned_for: DateText = None,
        target_id: Annotated[str | None, Field(description="A task's id or a work package's.")] = None,
        open_jobs: Annotated[bool | None, Field(description=(
            "set_usual: change the open jobs that haven't started too."))] = None,
        uid: str | None = None, to: Person | None = None,
        rate: Annotated[float | None, Field(ge=0, description="An hour's cost.")] = None) -> dict[str, Any]:
    """Who does the work: work orders given to people, priorities, who usually does a task or a package, and
    somebody's work handed over. Reads: people_data. How-to: guide topic run."""
    work_orders_gate(ctx)
    m = m_for(ctx)
    if action == "assign":
        return run(m.assign_work_orders, work_order_ids, people)
    if action == "take":
        return run(m.take_work_order, work_order_id)
    if action == "set_priority":
        return run(m.prioritise_work_orders, work_order_ids, priority)
    if action == "plan":
        return run(m.plan_work_orders, work_order_ids, planned_for)
    if action == "set_usual":
        return run(m.set_usual, target_id, people, priority, bool(open_jobs))
    if action == "hand_over":
        return run(m.hand_over, uid, to)
    return run(m.set_usual_rate, uid, rate)


def maintenance_people_data(
        action: _choice(PEOPLE_DATA), ctx: Context, target_id: str | None = None, person: str | None = None,
        priority: Literal["urgent", "high", "normal", "low", "none"] | None = None,
        status: Literal["open", "planned", "in_progress", "waiting", "done", "closed", "cancelled"] | None = None,
        location_id: str | None = None) -> dict[str, Any]:
    """Read who does the work: the team, my work, and work orders by person and priority."""
    work_orders_gate(ctx)
    m = m_for(ctx)
    if action == "team":
        return run(m.team)
    if action == "my_work":
        return run(m.my_work)
    if action == "usual":
        return run(m.usual, target_id)
    return {"work_orders": run(m.work_orders, _d(status, "open"), location_id, None, person, priority)}
