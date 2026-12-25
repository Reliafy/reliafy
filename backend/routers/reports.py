"""Reports API (#30, #41): compose saved items into one shareable page, and
draft its notes with the assistant.

Saving a report publishes nothing. It is published like any other item,
with a public link (``POST /api/public-links`` with ``collection:
"reports"``), so the same passphrase, expiry and revoke apply.

A report can be issued: a numbered, dated copy of its page that never
changes, with links of its own (``backend/services/report_issues.py``).
Making one is Pro; opening, linking and deleting those already made isn't.

Reports belong to the active workspace (``X-Workspace-Id``), like every other
saved item: every member of a team reads and (with edit rights) changes the
team's reports, and nobody sees another workspace's.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from backend.db import get_session
from backend.services import assistant as assistant_service
from backend.services import billing as billing_service
from backend.services import report_draft
from backend.services import report_facts
from backend.services import report_issues as issues_service
from backend.routers import report_view
from backend.services import reports as reports_service
from backend.services import access as access_service
from backend.services.access import AccessCtx, get_access
from backend.errors import client_message

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/reports")

_NOT_FOUND = {"detail": "Report not found."}
_NO_ISSUE = {"detail": "Issue not found."}


def _refuse(exc: reports_service.ReportError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"detail": client_message(exc)})


def _write_denied(ctx: AccessCtx) -> JSONResponse | None:
    """A frozen team or a member without edit rights can read reports, not change them."""
    denial = access_service.workspace_write_denial(ctx)
    if denial is None:
        return None
    status, payload = denial
    return JSONResponse(status_code=status, content=payload)


def _with_access(ctx: AccessCtx, payload: dict, saved_by: dict | None = None) -> dict:
    """A report as the app shows it, with whether this member may change it and who last saved it
    (``saved_by``, its ``updated_by``). Never part of its public page."""
    return {**payload, "read_only": access_service.workspace_write_denial(ctx) is not None,
            "updated_by": (saved_by or {}).get("name")}


@router.get("")
def list_reports(session=Depends(get_session), ctx: AccessCtx = Depends(get_access)) -> dict:
    """The active workspace's reports, newest first; one that has been issued with how many issues
    it keeps, its last one and what each is called (``issues``: count, number, date, named)."""
    docs = reports_service.list_reports(session, ctx.write_owner)
    issued = issues_service.latest(session, ctx.write_owner, [d["_id"] for d in docs])
    return {"reports": [{**_with_access(ctx, reports_service.public(session, d), d.get("updated_by")),
                         "issues": issued.get(d["_id"])} for d in docs]}


@router.get("/items")
def pickable_items(session=Depends(get_session), ctx: AccessCtx = Depends(get_access)) -> dict:
    """What can go in this workspace's reports: its own items, then the samples."""
    return {"items": reports_service.pickable_items(session, ctx.write_owner, ctx.hidden),
            "max_sections": reports_service.MAX_SECTIONS}


@router.post("")
def create_report(body: dict = Body(...), session=Depends(get_session),
                  ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    if (denied := _write_denied(ctx)) is not None:
        return denied
    try:
        doc = reports_service.create(session, ctx.write_owner, body)
    except reports_service.ReportError as exc:
        return _refuse(exc)
    access_service.stamp_editor(session, reports_service.COLLECTION, doc["_id"], ctx)
    return JSONResponse(content=_with_access(ctx, reports_service.public(session, doc), access_service.editor_of(ctx)))


@router.post("/draft")
def draft_notes(
    title: str = Body(default=""),
    sections: list = Body(...),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Draft the introduction and section notes from the items' stored
    results. Metered and gated exactly like an assistant step (AI configured,
    credits, one request at a time); returns the draft for the owner to
    edit — nothing is saved or published."""
    from backend.routers import assistant as assistant_router

    user = ctx.user
    try:
        cleaned = reports_service.clean_sections(session, ctx.write_owner, sections)
    except reports_service.ReportError as exc:
        return _refuse(exc)
    items = []
    for s in cleaned:
        payload = report_view.item_payload(session, s["collection"], s["artifact_id"], ctx.write_owner, at=s.get("at"))
        items.append({
            "kind": reports_service.kind_of(s["collection"], payload),
            "name": (payload or {}).get("name"),
            "facts": report_facts.facts(s["collection"], payload),
        })
    messages = report_draft.messages(title, items)
    try:
        meter = assistant_router._begin(session, user, messages)
    except assistant_router._Refused as refused:
        return refused.response
    try:
        try:
            result = assistant_service.step(report_draft.SYSTEM_PROMPT, messages, report_draft.TOOLS)
        except assistant_service.AssistantError as exc:
            return JSONResponse(status_code=502, content={"detail": client_message(exc)})
        meter.cost_mc = assistant_router._cost_mc(result["usage"])
    finally:
        balance = meter.finish()
    draft = report_draft.parse(result.get("message"), len(items))
    return JSONResponse(content={
        **draft,
        "unverified": report_draft.check(draft, title, items),
        "credit_cents": balance,
    })


@router.get("/{report_id}")
def get_report(report_id: str, session=Depends(get_session),
               ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    doc = reports_service.get_owned(session, ctx.write_owner, report_id)
    if doc is None:
        return JSONResponse(status_code=404, content=_NOT_FOUND)
    return JSONResponse(content=_with_access(ctx, reports_service.public(session, doc), doc.get("updated_by")))


@router.get("/{report_id}/view")
def view_report(report_id: str, session=Depends(get_session),
                ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """The report as its readers see it, inside the app (Reports › a report ›
    View): each section rendered from its item exactly as the report's share
    page renders it, read in this workspace. A team's report is read here by
    its members, since team items have no public link yet."""
    doc = reports_service.get_owned(session, ctx.write_owner, report_id)
    if doc is None:
        return JSONResponse(status_code=404, content=_NOT_FOUND)
    return JSONResponse(content=_with_access(ctx, report_view.build(session, doc, ctx.write_owner, with_ids=True),
                                             doc.get("updated_by")))


@router.put("/{report_id}")
def update_report(report_id: str, body: dict = Body(...), session=Depends(get_session),
                  ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    if reports_service.get_owned(session, ctx.write_owner, report_id) is None:
        return JSONResponse(status_code=404, content=_NOT_FOUND)
    if (denied := _write_denied(ctx)) is not None:
        return denied
    try:
        doc = reports_service.update(session, ctx.write_owner, report_id, body)
    except reports_service.ReportError as exc:
        return _refuse(exc)
    if doc is None:
        return JSONResponse(status_code=404, content=_NOT_FOUND)
    access_service.stamp_editor(session, reports_service.COLLECTION, report_id, ctx)
    return JSONResponse(content=_with_access(ctx, reports_service.public(session, doc), access_service.editor_of(ctx)))


@router.delete("/{report_id}")
def delete_report(report_id: str, session=Depends(get_session),
                  ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    if reports_service.get_owned(session, ctx.write_owner, report_id) is None:
        return JSONResponse(status_code=404, content=_NOT_FOUND)
    if (denied := _write_denied(ctx)) is not None:
        return denied
    reports_service.delete(session, ctx.write_owner, report_id)
    return JSONResponse(content={"ok": True})


# ---- issues: numbered copies that never change -----------------------------------

def _read_only_code(ctx: AccessCtx) -> str | None:
    """Why nothing in this workspace can be changed by this member, as the refusal's code; None when it can."""
    denial = access_service.workspace_write_denial(ctx)
    return denial[1]["code"] if denial else None


@router.get("/issues/holding")
def issues_holding(collection: str, artifact_id: str, session=Depends(get_session),
                   ctx: AccessCtx = Depends(get_access)) -> dict:
    """The issues of this workspace's reports that keep a copy of an item, for the question before it's
    deleted. Nothing for an item no issue here holds, whoever's it is."""
    return {"issues": issues_service.holding(session, ctx.write_owner, collection, artifact_id)}


@router.get("/{report_id}/issues")
def list_issues(report_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """The report's issues, newest first; ``changed``, what has changed in the report since the last one
    (None with no issue); whether this member can issue it (``can_issue``), or needs Pro to; and why they can't delete one
    (``delete_blocked``: "team_frozen", the team owner's Pro has ended; "member_pro_required")."""
    report = reports_service.get_owned(session, ctx.write_owner, report_id)
    if report is None:
        return JSONResponse(status_code=404, content=_NOT_FOUND)
    allowed = billing_service.report_issues_allowed(session, ctx.user)
    blocked = _read_only_code(ctx)
    can_edit = blocked is None
    return JSONResponse(content={
        "issues": [issues_service.public(d) for d in issues_service.of_report(session, ctx.write_owner, report_id)],
        "changed": issues_service.changed_since(session, ctx.write_owner, report_id,
                                                lambda: report_view.made_of(session, report, ctx.write_owner)),
        "can_issue": can_edit and allowed,
        "pro_needed": can_edit and not allowed,
        "can_delete": can_edit,
        "delete_blocked": blocked,
    })


@router.post("/{report_id}/issues")
def make_issue(report_id: str, note: str = Body(default="", embed=True), session=Depends(get_session),
               ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """Issue the report: keep its page as it reads now, with the next number, today's date (the
    workspace's) and an optional note."""
    report = reports_service.get_owned(session, ctx.write_owner, report_id)
    if report is None:
        return JSONResponse(status_code=404, content=_NOT_FOUND)
    if (denied := _write_denied(ctx)) is not None:
        return denied
    if not billing_service.report_issues_allowed(session, ctx.user):
        return JSONResponse(status_code=402, content=billing_service.REPORT_ISSUES_PRO_PAYLOAD)
    try:
        doc = issues_service.make(session, ctx.write_owner, report, report_view.build(session, report, ctx.write_owner),
                                  report_view.made_of(session, report, ctx.write_owner), note, ctx.today(),
                                  access_service.editor_of(ctx))
    except reports_service.ReportError as exc:
        return _refuse(exc)
    return JSONResponse(content=issues_service.public(doc))


@router.get("/{report_id}/issues/{issue_id}")
def view_issue(report_id: str, issue_id: str, session=Depends(get_session),
               ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """An issue's page as it was when it was made, read inside the app, with who made it (``by``: its link never says)."""
    doc = issues_service.get_owned(session, ctx.write_owner, report_id, issue_id)
    if doc is None:
        return JSONResponse(status_code=404, content=_NO_ISSUE)
    blocked = _read_only_code(ctx)
    return JSONResponse(content={**issues_service.page_of(doc, shared=False), "id": doc["_id"], "report_id": report_id,
                                 "by": issues_service.public(doc)["by"], "read_only": blocked is not None,
                                 "delete_blocked": blocked})


@router.delete("/{report_id}/issues/{issue_id}")
def delete_issue(report_id: str, issue_id: str, session=Depends(get_session),
                 ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """Delete an issue and end its links. Needs no plan: an issue made on Pro can go after Pro ends."""
    if issues_service.get_owned(session, ctx.write_owner, report_id, issue_id) is None:
        return JSONResponse(status_code=404, content=_NO_ISSUE)
    if (denied := _write_denied(ctx)) is not None:
        return denied
    issues_service.delete(session, ctx.write_owner, report_id, issue_id)
    return JSONResponse(content={"ok": True})
