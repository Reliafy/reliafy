"""A failure report passed between people: who has it, notes, attached analyses, the check that will show it worked,
something to look at, and moving it (backend/maintenance/ops/report_handover.py)."""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse

from backend.db import get_session
from backend.maintenance.service import Maintenance
from backend.routers.maintenance._base import _run, router, tree_maintenance_write
from backend.routers.maintenance.failure_reports import _who
from backend.services.access import AccessCtx, get_access
from backend.maintenance.report_requests import attach, person


@router.put("/failure-reports/{report_id}/with")
def give_failure_report(report_id: str, body: dict = Body(...), session=Depends(get_session),
                        ctx: AccessCtx = Depends(get_access),
                        m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Hand it to a person: {to (a name; '' = nobody), to_uid? (a member of this team), note?, due?}."""
    name, uid = person(session, ctx, body.get("to"), body.get("to_uid"))
    return _run(m.give_failure_report, report_id, name, body.get("note", ""), body.get("due"), to_uid=uid,
                by=_who(ctx, body))


@router.post("/failure-reports/{report_id}/notes")
def note_failure_report(report_id: str, body: dict = Body(...), ctx: AccessCtx = Depends(get_access),
                        m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """A dated note: {text}. Kept as written, with who and when, whatever the report's status."""
    return _run(m.note_failure_report, report_id, body.get("text"), by=_who(ctx, body))


@router.post("/failure-reports/{report_id}/links")
def attach_to_failure_report(report_id: str, body: dict = Body(...), session=Depends(get_session),
                             ctx: AccessCtx = Depends(get_access),
                             m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Attach an analysis: {url (a page here, '/models/…', or a web address), title? (default: the record's name)}."""
    return _run(attach, m, session, ctx, report_id, body.get("url"), body.get("title", ""), by=_who(ctx, body))


@router.delete("/failure-reports/{report_id}/links/{link_id}")
def detach_from_failure_report(report_id: str, link_id: str, ctx: AccessCtx = Depends(get_access),
                               m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Take an attached analysis off (the analysis itself isn't touched)."""
    return _run(m.detach_from_failure_report, report_id, link_id, by=_who(ctx))


@router.put("/failure-reports/{report_id}/check")
def plan_failure_report_check(report_id: str, body: dict = Body(...), ctx: AccessCtx = Depends(get_access),
                              m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """How anyone will know the fix worked: {text ('' clears it), due? (the day to look), since? (counted from)}."""
    return _run(m.plan_report_check, report_id, body.get("text", ""), body.get("due"), body.get("since"),
                by=_who(ctx, body))


@router.post("/failure-reports/{report_id}/confirm")
def confirm_failure_report(report_id: str, body: dict | None = Body(None), ctx: AccessCtx = Depends(get_access),
                           m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Something reported to look at was a failure: from here it counts as one."""
    return _run(m.confirm_failure_report, report_id, by=_who(ctx, body or {}))


@router.post("/failure-reports/{report_id}/move")
def move_failure_report(report_id: str, body: dict = Body(...), ctx: AccessCtx = Depends(get_access),
                        m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Move it to the position it's really about: {position_id}."""
    return _run(m.move_failure_report, report_id, body.get("position_id"), by=_who(ctx, body))
