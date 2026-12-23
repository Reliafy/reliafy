"""``approvals.<action>``: requests for approval, as an agent or a script may touch them. It can send a
change that was held, and take its own back; answering is for people signed in to the app, so an answer
from here is refused with why.
"""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from pydantic import Field

from backend.maintenance.mcp_tables import APPROVALS
from backend.maintenance.mcp_tools import gate, registry
from backend.maintenance.mcp_tools.shared import m_for, run
from backend.mcp_actions import choice as _choice


def maintenance_approvals(action: _choice(APPROVALS), ctx: Context, request_id: str | None = None,
                          answer: Literal["approve", "reject", "send_back"] | None = None,
                          text: Annotated[str | None, Field(description="Why, or what to change.")] = None,
                          reason: str | None = None,
                          changes: Annotated[list[dict[str, Any]] | None, Field(description=(
                              "What was held, as it was called: [{do: 'tasks.update', args: {task_id, interval: 6}}]; "
                              "several go as one, as apply's operations."))] = None,
                          now: Annotated[bool | None, Field(description=(
                              "Make it now and have it approved after, where the held answer said now."))] = None,
                          ) -> dict[str, Any]:
    """Requests for approval (list.approvals, get.approval). Only a person signed in to the app can
    approve, reject or send one back: from here an answer is always refused. Ask the user to open it."""
    m = m_for(ctx)
    if action == "send":
        return gate.send(registry.RUN["action"], m, ctx, changes, reason or "", bool(now))
    if action == "answer":
        return run(m.answer_approval, request_id, answer or "", text or "")
    return run(m.withdraw_approval, request_id, reason or "")
