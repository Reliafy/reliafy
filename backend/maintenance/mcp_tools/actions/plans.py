"""``plans.<action>`` and ``plan_data.<action>``: maintenance plans, their versions, and drafts of changes.
"""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from pydantic import Field

from backend.maintenance.mcp_tools.shared import DateText, m_for, run
from backend.maintenance.ops.failure_reports import report_by
from backend.maintenance.plan_tables import PLAN_DATA, PLANS
from backend.mcp.auth import _caller
from backend.mcp_actions import choice as _choice


def maintenance_plans(
        action: _choice(PLANS), ctx: Context, plan_id: str | None = None, draft_id: str | None = None,
        subject_id: Annotated[str | None, Field(description="A position's id or a location's.")] = None,
        name: str | None = None, owner: Annotated[str | None, Field(description="Who looks after it.")] = None,
        reason: str | None = None,
        review_every: Annotated[int | None, Field(description="How often it's reviewed; 0: not reviewed.")] = None,
        review_unit: Literal["months", "years"] | None = None, next_review: DateText = None,
        reviewed: bool | None = None, note: str | None = None, title: str | None = None,
        changes: Annotated[list[dict[str, Any]] | None, Field(description=(
            "[{do: 'tasks.update', args: {task_id, interval: 6}, ref?: 'a'}]: write actions of this tool, in order, "
            "as apply takes them; '@a' in later args is what an earlier one made."))] = None,
        jobs: Annotated[dict[str, Literal["update", "leave"] | None] | None, Field(description=(
            "{work order id: 'update' (it takes the changes) | 'leave' (as it is) | null (the usual: not started, "
            "updated; started, left)}."))] = None,
        approval_id: str | None = None) -> dict[str, Any]:
    """Maintenance plans: a record for an asset or place (owner, reviews, versions), and drafts: changes
    prepared together, previewed, then written in one go. Reads: plan_data. How-to: guide topic plan."""
    m = m_for(ctx)
    m.signed_in_as = report_by(None, _caller(ctx))
    if action == "create":
        return run(m.create_plan, subject_id, name or "", owner or "", reason or "", review_every,
                   review_unit or "months", next_review)
    if action == "update":
        given = {k: v for k, v in {"review_every": review_every, "next_review": next_review}.items() if v is not None}
        return run(m.update_plan, plan_id, name, owner, reason, review_unit=review_unit, reviewed=bool(reviewed), **given)
    if action == "retire":
        return run(m.retire_plan, plan_id, reason or "")
    if action == "mark_version":
        return run(m.mark_plan_version, plan_id, note or "")
    if action == "open_draft":
        return run(m.open_draft, title, changes or (), plan_id, reason or "")
    if action == "edit_draft":
        return run(m.edit_draft, draft_id, changes, title, reason, jobs)
    if action == "preview_draft":
        return run(m.preview_draft, draft_id)
    if action == "issue_draft":
        return run(m.issue_draft, draft_id, approval_id, note or "")
    return run(m.withdraw_draft, draft_id, note or "")


def maintenance_plan_data(
        action: _choice(PLAN_DATA), ctx: Context, id: str | None = None, plan_id: str | None = None,
        draft_id: str | None = None, version: int | None = None,
        with_version: Annotated[int | None, Field(description="Left out: the plan as it is now.")] = None,
        wording: bool | None = None, status: Literal["open", "sent", "issued", "withdrawn"] | None = None) -> dict[str, Any]:
    """Read maintenance plans, compare their versions, and read drafts of changes."""
    m = m_for(ctx)
    if action == "plan":
        return run(m.plan_page, id)
    if action == "plans":
        return {"plans": run(m.plans)}
    if action == "compare":
        return run(m.compare_plan_versions, plan_id, version, "now" if with_version is None else with_version, bool(wording))
    if action == "drafts":
        return {"drafts": run(m.drafts, status, plan_id)}
    return run(m.draft, draft_id)
