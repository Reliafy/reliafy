"""``approvals.<action>``: requests for approval, as an agent or a script may touch them. It can take
back its own; answering is for people signed in to the app, so an answer from here is refused with why.
"""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from pydantic import Field

from backend.maintenance.mcp_tables import APPROVALS
from backend.maintenance.mcp_tools.shared import m_for, run
from backend.mcp_actions import choice as _choice


def maintenance_approvals(action: _choice(APPROVALS), request_id: str, ctx: Context,
                          answer: Literal["approve", "reject", "send_back"] | None = None,
                          text: Annotated[str | None, Field(description="Why, or what to change.")] = None,
                          reason: str | None = None) -> dict[str, Any]:
    """Requests for approval (list.approvals, get.approval). Only a person signed in to the app can
    approve, reject or send one back: from here an answer is always refused. Ask the user to open it."""
    m = m_for(ctx)
    if action == "answer":
        return run(m.answer_approval, request_id, answer or "", text or "")
    return run(m.withdraw_approval, request_id, reason or "")
