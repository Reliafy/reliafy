"""Requests (maintenance/work_requests.py): somebody reports a problem, a planner raises a job for it, adds it to
one that's open, or declines it. What was sent from a phone is in the same list, and its photos and sound are
read from the field reports' own routes (routers/field_reports.py)."""

from __future__ import annotations

from fastapi import Body, Depends, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from backend.errors import client_message
from backend.maintenance import labels
from backend.maintenance import photos as photos_mod
from backend.maintenance.ops.failure_reports import report_by
from backend.maintenance.read_cache import cached
from backend.maintenance.runtime import requests_for
from backend.maintenance.service import Maintenance
from backend.routers.maintenance._base import (
    WORK_ORDERS, _read_body, _run, maintenance, maintenance_report, maintenance_write, router,
)
from backend.services.access import AccessCtx, get_access


def answering_for(ctx: AccessCtx = Depends(get_access), m: Maintenance = Depends(maintenance_write)) -> Maintenance:
    """To answer a request: as maintenance_write, with the name of whoever is signed in."""
    m.signed_in_as = report_by(None, ctx.user)
    return m


# ---- making one: anyone who may open the workspace -------------------------------------------

@router.post("/requests")
def make_request(body: dict = Body(...), ctx: AccessCtx = Depends(get_access),
                 m: Maintenance = Depends(maintenance_report)) -> JSONResponse:
    """{key, words, on_id?, priority?}: what's wrong, on which asset, item or place, and how urgent (urgent, high,
    normal, low). ``key``: made by the sender, so sending it again answers the same request. Somebody who may
    only view the workspace may make one too. MCP and CLI: maintenance requests.make."""
    return _run(lambda: requests_for(m).make(body.get("key"), body.get("words"), body.get("on_id"), body.get("priority"),
                                             report_by(None, ctx.user)))


@router.post("/requests/{request_id}/photos/{key}")
async def send_request_photo(request_id: str, key: str, request: Request,
                             m: Maintenance = Depends(maintenance_report)) -> JSONResponse:
    """A photo with a request: the body is the image, and ``key`` is made by the sender."""
    try:
        raw = await _read_body(request)
    except photos_mod.BadPhoto as err:
        return JSONResponse(status_code=422, content={"detail": client_message(err)})
    return await run_in_threadpool(_run, lambda: requests_for(m).add_photo(request_id, key, raw))


# ---- reading them ----------------------------------------------------------------------------

@router.get("/requests")
def list_requests(state: str | None = None, on_id: str | None = None, limit: int = 100,
                  m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """Requests: the new ones first, then those taken up, then those declined; ``state`` for one of those, ``on_id``
    for what's about one asset or place. MCP and CLI: maintenance request_data.list."""
    return _run(lambda: requests_for(m).list(state, False, on_id, limit))


@router.get("/requests/count")
def count_requests(m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """{new}: how many nobody has answered (the menu's number)."""
    return _run(lambda: {"new": cached(m.s, ("requests_new", m.org), m.requests_new)})


@router.get("/requests/mine")
def my_requests(m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """{requests}: what the caller reported and what became of each. MCP and CLI: maintenance request_data.mine."""
    return _run(lambda: {"requests": requests_for(m).mine()})


@router.get("/requests/already")
def already_reported(on_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """What's open on an asset or place already: {jobs, more_jobs, waiting: [requests]}. MCP and CLI: maintenance
    request_data.already."""
    return _run(lambda: requests_for(m).already(on_id))


@router.get("/requests/{request_id}")
def get_request(request_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """One request: all it says, its photos and sound, and what became of it. MCP and CLI: maintenance
    request_data.get."""
    return _run(lambda: requests_for(m).get(request_id))


# ---- answering one: whoever may change the workspace -------------------------------------------

@router.post("/requests/{request_id}/job", dependencies=WORK_ORDERS)
def raise_request_job(request_id: str, body: dict = Body(default={}), m: Maintenance = Depends(answering_for)) -> JSONResponse:
    """{title?, notes?, on_id?, priority?, due?, people?}: raise the job it asks for. Left out, each is as the
    request says. Its photos go with it, and an approval rule may hold it. MCP and CLI: maintenance
    requests.raise_job."""
    return _run(lambda: requests_for(m).raise_job(
        request_id, body.get("title"), body.get("notes"), body.get("on_id"), body.get("priority"), body.get("due"),
        body.get("people")))


@router.post("/requests/{request_id}/link", dependencies=WORK_ORDERS)
def link_request(request_id: str, body: dict = Body(...), m: Maintenance = Depends(answering_for)) -> JSONResponse:
    """{work_order_id}: it's about a job that's open already; what it says is added to the job's notes, with its
    photos. Answers the job. MCP and CLI: maintenance requests.link."""
    return _run(lambda: requests_for(m).link(request_id, body.get("work_order_id")))


@router.post("/requests/{request_id}/decline")
def decline_request(request_id: str, body: dict = Body(...), m: Maintenance = Depends(answering_for)) -> JSONResponse:
    """{reason}: say no, and why; whoever made it reads the reason. MCP and CLI: maintenance requests.decline."""
    return _run(lambda: requests_for(m).decline(request_id, body.get("reason")))


@router.post("/requests/{request_id}/reopen")
def reopen_request(request_id: str, m: Maintenance = Depends(answering_for)) -> JSONResponse:
    """Put it back with the new ones. MCP and CLI: maintenance requests.reopen."""
    return _run(lambda: requests_for(m).reopen(request_id))


# ---- a printed label ----------------------------------------------------------------------------

@router.get("/scan/{id}")
def scanned(id: str, ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """What a printed label is on, and which of the caller's workspaces holds it: {workspace, kind, id, ...}. The
    same "Not found" whether there's no such thing or it isn't theirs to see."""
    return _run(labels.scanned, ctx.user, id)
