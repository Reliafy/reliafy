"""Maintenance plans: the plan of an asset or place, its record and versions, and drafts of changes.
"""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse

from backend.maintenance.access import access_of
from backend.maintenance.ops.failure_reports import report_by
from backend.maintenance.service import Invalid, Maintenance
from backend.routers.maintenance._base import _run, maintenance, maintenance_write, router
from backend.services import access as access_service
from backend.services.access import AccessCtx, get_access


def _signed_in(m: Maintenance, ctx: AccessCtx) -> Maintenance:
    """With the signed-in person's name on what's written: never one from the request."""
    m.signed_in_as = report_by(None, ctx.user)
    return m


def _can_edit(ctx: AccessCtx) -> dict:
    """Whether the reader may change what they're reading: a screen shows no control they can't use."""
    return {"can_edit": (access_service.workspace_write_denial(ctx) or access_of(ctx).refusal()) is None}


def _fields(body: dict, allowed: tuple[str, ...]) -> dict:
    unknown = set(body) - set(allowed)
    if unknown:
        raise Invalid(f"This doesn't take {', '.join(sorted(unknown))}: it takes {', '.join(allowed)}.")
    return dict(body)


@router.get("/plans")
def list_plans(m: Maintenance = Depends(maintenance), ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """Every plan record. MCP and CLI: maintenance plan_data.plans."""
    return _run(lambda: {"plans": m.plans()} | _can_edit(ctx))


@router.post("/plans")
def create_plan(body: dict = Body(...), m: Maintenance = Depends(maintenance_write),
                ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """A plan record for a position or location: {subject_id, name?, owner?, reason?, review_every?,
    review_unit?, next_review?}. MCP and CLI: maintenance plans.create."""
    return _run(lambda: _signed_in(m, ctx).create_plan(**{"subject_id": None, **_fields(body, (
        "subject_id", "name", "owner", "reason", "review_every", "review_unit", "next_review"))}))


@router.get("/plans/on/{subject_id}")
def plan_on(subject_id: str, m: Maintenance = Depends(maintenance),
            ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """The plan of a position or location, with or without a record: its tasks and why each exists, packages,
    next visits, a year's hours and cost, gaps, drafts and versions; can_edit: whether the reader may change
    it. MCP and CLI: maintenance plan_data.plan."""
    return _run(lambda: m.plan_page(subject_id) | _can_edit(ctx))


@router.get("/plans/{plan_id}")
def get_plan(plan_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """One plan's record and versions."""
    return _run(m.plan, plan_id)


@router.patch("/plans/{plan_id}")
def update_plan(plan_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write),
                ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """Change a plan's record: {name?, owner?, reason?, review_every?, review_unit?, next_review?,
    reviewed?}. MCP and CLI: maintenance plans.update."""
    return _run(lambda: _signed_in(m, ctx).update_plan(plan_id, **_fields(body, (
        "name", "owner", "reason", "review_every", "review_unit", "next_review", "reviewed"))))


@router.post("/plans/{plan_id}/retire")
def retire_plan(plan_id: str, body: dict = Body(default={}), m: Maintenance = Depends(maintenance_write),
                ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """Take a plan record away; its tasks and packages stay. MCP and CLI: maintenance plans.retire."""
    return _run(lambda: _signed_in(m, ctx).retire_plan(plan_id, body.get("reason") or ""))


@router.post("/plans/{plan_id}/versions")
def mark_plan_version(plan_id: str, body: dict = Body(default={}), m: Maintenance = Depends(maintenance_write),
                      ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """Name the plan as it stands: its next version. {note?}. MCP and CLI: maintenance plans.mark_version."""
    return _run(lambda: _signed_in(m, ctx).mark_plan_version(plan_id, body.get("note") or ""))


@router.get("/plans/{plan_id}/compare")
def compare_plan_versions(plan_id: str, version: int, with_version: str = "now", wording: bool = False,
                          m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """What changed from one version to another (or to now). wording=1: the changed words of instructions,
    steps and needs too. MCP and CLI: maintenance plan_data.compare."""
    return _run(m.compare_plan_versions, plan_id, version, with_version, wording)


@router.get("/plan-drafts")
def list_plan_drafts(status: str | None = None, plan_id: str | None = None,
                     m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The drafts, newest first. MCP and CLI: maintenance plan_data.drafts."""
    return _run(lambda: {"drafts": m.drafts(status, plan_id)})


@router.post("/plan-drafts")
def open_plan_draft(body: dict = Body(...), m: Maintenance = Depends(maintenance_write),
                    ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """Start a draft: {title, changes?, plan_id?, reason?}. MCP and CLI: maintenance plans.open_draft."""
    return _run(lambda: _signed_in(m, ctx).open_draft(**{"title": "", **_fields(body, (
        "title", "changes", "plan_id", "reason"))}))


@router.get("/plan-drafts/{draft_id}")
def get_plan_draft(draft_id: str, m: Maintenance = Depends(maintenance),
                   ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """One draft, with what somebody else has changed since; can_edit: whether the reader may change it.
    MCP and CLI: maintenance plan_data.draft."""
    return _run(lambda: m.draft(draft_id) | _can_edit(ctx))


@router.patch("/plan-drafts/{draft_id}")
def edit_plan_draft(draft_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write),
                    ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """Change an open draft: {title?, reason?, changes?, jobs?}. MCP and CLI: maintenance plans.edit_draft."""
    return _run(lambda: _signed_in(m, ctx).edit_draft(draft_id, **_fields(body, (
        "title", "reason", "changes", "jobs"))))


@router.get("/plan-drafts/{draft_id}/preview")
def look_at_plan_draft(draft_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """What issuing a draft would do, for anyone who can read it: nothing is recorded, so it doesn't clear
    what somebody else has changed since."""
    return _run(m.preview_draft, draft_id, False)


@router.post("/plan-drafts/{draft_id}/preview")
def preview_plan_draft(draft_id: str, m: Maintenance = Depends(maintenance_write),
                       ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """What issuing a draft would do, taking the plan as it is now as its starting point, so it can be
    issued. MCP and CLI: maintenance plans.preview_draft."""
    return _run(lambda: _signed_in(m, ctx).preview_draft(draft_id))


@router.post("/plan-drafts/{draft_id}/issue")
def issue_plan_draft(draft_id: str, body: dict = Body(default={}), m: Maintenance = Depends(maintenance_write),
                     ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """Write a draft's changes, all or none: {note?, approval_id?}. MCP and CLI: maintenance
    plans.issue_draft."""
    return _run(lambda: _signed_in(m, ctx).issue_draft(draft_id, body.get("approval_id"), body.get("note") or ""))


@router.post("/plan-drafts/{draft_id}/withdraw")
def withdraw_plan_draft(draft_id: str, body: dict = Body(default={}), m: Maintenance = Depends(maintenance_write),
                        ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """Give a draft up: {note?}. MCP and CLI: maintenance plans.withdraw_draft."""
    return _run(lambda: _signed_in(m, ctx).withdraw_draft(draft_id, body.get("note") or ""))
