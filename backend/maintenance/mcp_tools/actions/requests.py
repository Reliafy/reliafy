"""``requests.<action>`` and ``request_data.<action>``: a problem somebody reports, and the job raised for it."""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from pydantic import Field

from backend.maintenance.mcp_helpers import _d
from backend.maintenance.mcp_tools.shared import _caller, DateText, m_for, run, work_orders_gate
from backend.maintenance.ops.failure_reports import report_by
from backend.maintenance.request_tables import REQUEST_DATA, REQUESTS, WORK_MANAGEMENT
from backend.maintenance.runtime import requests_for
from backend.maintenance.store import new_id
from backend.mcp_actions import choice as _choice

OnId = Annotated[str | None, Field(description="A position's, an item's or a location's id.")]


def maintenance_requests(
        action: _choice(REQUESTS), ctx: Context, request_id: str | None = None,
        words: Annotated[str | None, Field(description="What's wrong, as the person said it.")] = None,
        key: str | None = None, on_id: OnId = None,
        priority: Literal["urgent", "high", "normal", "low", ""] | None = None, title: str | None = None,
        notes: str | None = None, due: DateText = None,
        people: Annotated[list[dict[str, Any]] | None, Field(description=(
            "[{uid}] or [{name}], the lead first; the lead can be {group_id}."))] = None,
        work_order_id: str | None = None, reason: str | None = None) -> dict[str, Any]:
    """Requests: a problem reported, and the work order raised for it, the one it's added to, or why not. Reads:
    request_data. How-to: guide topic run."""
    if f"requests.{action}" in WORK_MANAGEMENT:
        work_orders_gate(ctx)
    m = m_for(ctx)
    m.signed_in_as = m.signed_in_as or report_by(None, _caller(ctx))
    requests = requests_for(m)
    if action == "make":
        return run(requests.make, key or new_id(), words, on_id, priority, m.signed_in_as)
    if action == "raise_job":
        return run(requests.raise_job, request_id, title, notes, on_id, priority, due, people)
    if action == "link":
        return run(requests.link, request_id, work_order_id)
    if action == "decline":
        return run(requests.decline, request_id, reason)
    return run(requests.reopen, request_id)


def maintenance_request_data(
        action: _choice(REQUEST_DATA), ctx: Context, request_id: str | None = None, on_id: OnId = None,
        state: Literal["new", "taken_up", "declined"] | None = None, limit: int | None = None) -> dict[str, Any]:
    """Read requests: the list, one, what's open on an asset already, and my own."""
    requests = requests_for(m_for(ctx))
    if action == "list":
        return run(requests.list, state, False, on_id, _d(limit, 100))
    if action == "get":
        return run(requests.get, request_id)
    if action == "already":
        return run(requests.already, on_id)
    return {"requests": run(requests.mine)}
