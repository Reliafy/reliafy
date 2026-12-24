"""A corrective action that changes the maintenance plan: proposed, made or taken back
(backend/maintenance/report_plan.py)."""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse

from backend.maintenance.service import Maintenance
from backend.routers.maintenance import _gate
from backend.routers.maintenance._base import maintenance_write, router, _run
from backend.routers.maintenance.failure_reports import _who
from backend.services.access import AccessCtx, get_access


@router.post("/failure-reports/{report_id}/plan-changes")
def propose_plan_change(report_id: str, body: dict = Body(default={}), ctx: AccessCtx = Depends(get_access),
                        m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Propose a change to the plan as a corrective action: {change, action_id? (on that open action), what?,
    owner?, due?}. change: a task's new timing ({task_id, interval, unit, rule, ...}), a new task for a failure
    mode ({failure_mode_id, add_task: {name, outcome, interval, unit, ...}}) or a new decision
    ({failure_mode_id, consequence?, decision}). Nothing in the plan changes until it's made. Returns the report."""
    body = body or {}
    return _run(m.propose_plan_change, report_id, body.get("change") or {}, body.get("action_id") or None,
                body.get("what") or "", body.get("owner") or "", body.get("due") or None, by=_who(ctx, body))


@router.post("/failure-reports/{report_id}/plan-changes/{action_id}/make")
def make_plan_change(report_id: str, action_id: str, body: dict | None = Body(None),
                     ctx: AccessCtx = Depends(get_access),
                     m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Make the change an action proposes; the action then says when, by whom, and how its tasks stand. {change?}:
    only if it's still that one. Returns the report."""
    body = body or {}
    return _run(m.make_plan_change, report_id, action_id, by=_who(ctx, body), change=body.get("change"))


_gate.KEPT_WITH["make_plan_change"] = lambda m, args: {
    **args, "body": m.with_what_it_proposes(args["report_id"], args["action_id"], args.get("body") or {})}


@router.delete("/failure-reports/{report_id}/plan-changes/{action_id}")
def withdraw_plan_change(report_id: str, action_id: str, ctx: AccessCtx = Depends(get_access),
                         m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Take a proposed change off its action (the action stays; not once it's made). Returns the report."""
    return _run(m.withdraw_plan_change, report_id, action_id, by=_who(ctx))
