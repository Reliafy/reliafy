"""``job_data.<action>`` (what printed jobs show, and the Orders page's saved views) and ``order_views.<action>``."""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from pydantic import Field

from backend.maintenance.job_tables import JOB_DATA, ORDER_VIEWS
from backend.maintenance.mcp_tools.shared import DateText, m_for, run, work_orders_gate
from backend.mcp_actions import choice as _choice


def maintenance_job_data(
        action: _choice(JOB_DATA), ctx: Context,
        work_order_ids: Annotated[list[str] | None, Field(description="These jobs, open or done: at most 50.")] = None,
        start: DateText = None, end: DateText = None,
        on: Annotated[str | None, Field(description="A position's id or a location's.")] = None,
        trade: str | None = None,
        person: Annotated[str | None, Field(description="'me', a member's uid, 'nobody', 'group:<its id>', or 'name:' "
                                                        "and a name as it was typed.")] = None,
        priority: Annotated[str | None, Field(description="urgent, high, normal or low; none: those without one.")] = None,
        late: Annotated[bool | None, Field(description="With start: the open jobs whose day has gone as well.")] = None,
        location_id: Annotated[str | None, Field(description="legal_work: only what's there or inside it.")] = None,
        show: Annotated[Literal["overdue", "failed", "missing", "run_out"] | None, Field(description="legal_work: only those.")] = None,
        q: Annotated[str | None, Field(description="legal_work: words to find.")] = None,
        limit: int | None = None, offset: int | None = None,
) -> dict[str, Any]:
    """What printed jobs show, the Orders page's saved views, and the work required by law. How-to: guide topic run."""
    m = m_for(ctx)
    work_orders_gate(ctx)
    if action == "sheets":
        return run(m.job_sheets, work_order_ids, start, end, on, trade, person, priority, late)
    if action == "legal_work":
        return run(m.legal_work, location_id, show, q, limit, offset)
    return run(m.order_views)


def maintenance_order_views(
        action: _choice(ORDER_VIEWS), ctx: Context, view_id: str | None = None, name: str | None = None,
        tab: Literal["open", "due", "closed"] | None = None,
        filters: Annotated[dict[str, str] | None, Field(description="The filters by name, as the page's address has them.")] = None,
        everyone: Annotated[bool | None, Field(description="true: everyone in the workspace has it. Left out: mine.")] = None,
) -> dict[str, Any]:
    """The Orders page's saved views: a tab and its filters by name. How-to: guide topic run."""
    m = m_for(ctx)
    work_orders_gate(ctx)
    if action == "save":
        return run(m.save_order_view, name, tab, filters, everyone, view_id)
    return run(m.remove_order_view, view_id)
