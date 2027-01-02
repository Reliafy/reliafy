"""A workspace's Maintenance data as files (backend/maintenance/export_jobs.py).

Three doors onto the one job:

* ``/api/maintenance/export`` for the app: ask, look, download.
* ``GET /api/v1/maintenance/export`` for an API token: one call, made again until it
  answers with the file. REST only, as a file's bytes can't travel in an MCP tool call.
* ``POST /internal/maintenance/export/run`` for the job queue, with its signed call.

Taking your own data out needs no plan and no right to edit: whoever can read the
workspace's asset tree can export what they can read.
"""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response, StreamingResponse

from backend import config
from backend.db import get_db, get_session
from backend.errors import client_message
from backend.maintenance import export_jobs
from backend.maintenance.access import holds_records
from backend.maintenance.core.errors import Invalid
from backend.maintenance.runtime import get_store
from backend.maintenance.service import Maintenance
from backend.routers.maintenance import tree_maintenance
from backend.routers.maintenance._gate import WriteRoute
from backend.services import compute_queue, oidc
from backend.services.access import is_team_owner

logger = logging.getLogger(__name__)
router = APIRouter(route_class=WriteRoute)

#: How long one API call waits for the file before it answers "still making it".
WAIT_S = 20.0
RETRY_AFTER_S = 10

#: These routes as api_tools lists them (REST only, for Reliafy Maintenance's users).
REST_ONLY = {
    "maintenance_export.get": {
        "method": "GET", "path": "/api/v1/maintenance/export",
        "summary": "The workspace's maintenance data in one file: ?format=xlsx (an Excel workbook, a sheet for each "
                   "kind of record) or zip (the same tables as CSV and JSON). Answers 202 while a large one is made: "
                   "ask again after Retry-After seconds. Read scope.",
    },
}


def spec_paths(_ERROR: dict) -> dict:
    """The API's route in the OpenAPI spec (api_tools.build_spec)."""
    file = {"schema": {"type": "string", "format": "binary"}}
    return {"/api/v1/maintenance/export": {"get": {
        "operationId": "maintenance_export.get", "tags": ["rest_only"],
        "summary": REST_ONLY["maintenance_export.get"]["summary"],
        "parameters": [{"name": "format", "in": "query", "required": False,
                        "schema": {"type": "string", "enum": list(export_jobs.FORMATS), "default": "xlsx"}}],
        "responses": {
            "200": {"description": "The file, at most 15 minutes old.",
                    "content": {media: file for _, media in export_jobs.FORMATS.values()}},
            "202": {"description": "It's being made: ask again after Retry-After seconds.",
                    "content": {"application/json": {"schema": {"type": "object"}}}},
            "401": _ERROR, "403": _ERROR, "404": _ERROR, "422": _ERROR, "503": _ERROR},
        "x-reliafy-rest-only": True, "x-reliafy-scope": "read"}}}


def exporter(m: Maintenance = Depends(tree_maintenance)) -> Maintenance:
    """Whoever may read all that's in the file: someone with only a team's asset tree can't have the rest of its
    Maintenance in an export."""
    if not m.cmms and is_team_owner(m.org) and holds_records(m.org):
        raise HTTPException(status_code=404, detail="This team's export has all of its Maintenance in it: ask someone "
                                                    "who can open that for it.")
    return m


def _refused(err: Invalid) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": client_message(err)})


def _send(db, file: dict, fmt: str) -> Response:
    return StreamingResponse(export_jobs.read(db, file), media_type=export_jobs.FORMATS[fmt][1], headers={
        "Content-Disposition": f'attachment; filename="{file["name"]}"', "Content-Length": str(file["size"]),
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


# ---- the app -----------------------------------------------------------------------------

@router.get("/api/maintenance/export")
def look(m: Maintenance = Depends(exporter), db=Depends(get_session)) -> dict:
    """The workspace's exports: for each format the file there is, and the one being made."""
    return {"exports": [export_jobs.current(db, m.org, fmt) for fmt in export_jobs.FORMATS]}


@router.post("/api/maintenance/export")
def ask(format: str = Body("xlsx", embed=True), m: Maintenance = Depends(exporter),
        db=Depends(get_session)) -> JSONResponse:
    """Make one (or say how the one being made is going)."""
    try:
        return JSONResponse(status_code=202, content=export_jobs.start(db, m.s, m.org, m.actor, format))
    except Invalid as err:
        return _refused(err)


@router.get("/api/maintenance/export/{format}")
def download(format: str, m: Maintenance = Depends(exporter), db=Depends(get_session)) -> Response:
    """The last file made in this format."""
    try:
        file = export_jobs.ready_file(db, m.org, format)
    except Invalid as err:
        return _refused(err)
    if file is None:
        return JSONResponse(status_code=404, content={"detail": "There's no export to download. Make one first."})
    return _send(db, file, format)


# ---- the API -----------------------------------------------------------------------------

@router.get("/api/v1/maintenance/export")
async def v1_export(request: Request, format: str = "xlsx") -> Response:
    from backend.routers import field_reports

    user, m = await field_reports._caller(request, "read")
    db = get_db()

    def fresh():
        return export_jobs.ready_file(db, m.org, format, newer_than=export_jobs.FRESH)

    try:
        file = await run_in_threadpool(fresh)
        state = None if file else await run_in_threadpool(export_jobs.start, db, m.s, m.org, user["uid"], format)
    except Invalid as err:
        return _refused(err)
    waited = 0.0
    while file is None and state["status"] == "making" and waited < WAIT_S:
        await asyncio.sleep(0.25)
        waited += 0.25
        state = await run_in_threadpool(export_jobs.current, db, m.org, format)
        if state["status"] == "ready":
            file = await run_in_threadpool(fresh)
    if file is not None:
        return _send(db, file, format)
    if state["status"] == "failed":
        return JSONResponse(status_code=503, content={"detail": state["error"]},
                            headers={"Retry-After": str(RETRY_AFTER_S)})
    return JSONResponse(status_code=202, headers={"Retry-After": str(RETRY_AFTER_S)}, content={
        "status": "making", "progress": state["progress"], "retry_after_s": RETRY_AFTER_S,
        "detail": f"The export is being made. Ask again in {RETRY_AFTER_S} seconds."})


# ---- the job queue -----------------------------------------------------------------------

@router.post(export_jobs.PATH, include_in_schema=False)
async def run(body: dict = Body(default={}), authorization: str | None = Header(default=None),
              db=Depends(get_session)) -> JSONResponse:
    """Make one, for the queue: only with its signed call to this address."""
    if not (config.MAINTENANCE_ENABLED and compute_queue.own_url(export_jobs.PATH)):
        raise HTTPException(status_code=404, detail="Not found.")
    try:
        oidc.verify(authorization, audience=compute_queue.own_url(export_jobs.PATH),
                    service_account=config.COMPUTE_INVOKER_SA)
    except oidc.Rejected as exc:
        logger.warning("Rejected export run: %s", exc)
        return JSONResponse(status_code=401, content={"detail": "Unauthorized."})
    org, fmt, job = (str(body.get(k) or "") for k in ("workspace", "format", "job"))
    if fmt not in export_jobs.FORMATS:
        return JSONResponse(content={"made": False})
    made = await run_in_threadpool(export_jobs.run, db, get_store(), org, fmt, job)
    return JSONResponse(content={"made": made})
