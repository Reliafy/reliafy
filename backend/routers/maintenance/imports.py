"""Proposals, the sheet and hierarchy imports, and position classes."""

from __future__ import annotations

from fastapi import Body, Depends, File, Form, UploadFile
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from backend.db import get_session
from backend.maintenance import class_lives
from backend.maintenance.service import Invalid, Maintenance, NotFound
from backend.errors import client_message
from backend.services.access import AccessCtx, get_access
from backend.routers.maintenance._base import (
    maintenance, maintenance_write, router, tree_maintenance, tree_maintenance_write, _run,
)


@router.get("/proposals")
def list_proposals(status: str = "pending", m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(lambda: {"proposals": m.proposals(None if status == "all" else status)})


@router.post("/proposals/{proposal_id}/{decision}")
def decide_proposal(proposal_id: str, decision: str, body: dict = Body(default={}),
                    m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    if decision not in ("accept", "reject"):
        return JSONResponse(status_code=404, content={"detail": "Not found."})
    return _run(m.decide_proposal, proposal_id, decision == "accept", body.get("note", ""))


@router.get("/tasks/{task_id}/explain")
def explain_task(task_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(m.explain_task, task_id)


@router.get("/tasks/{task_id}/measurement")
def task_measurement(task_id: str, position_id: str | None = None,
                     m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """What a task by use counts and what it could count instead (in its unit); position_id:
    a position it would move to (does its measurement fit there, and the choices there)."""
    return _run(m.task_measurement, task_id, position_id)


@router.get("/positions/{position_id}/counter-need")
def counter_need(position_id: str, unit: str, task_id: str | None = None,
                 m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """Whether a task here every N ``unit`` would have nothing to count it, so no due date
    (needs_counter: the unit): asked while its interval is being set. task_id: the task it's set on;
    by_date when its second limit is by the calendar, which still dates it."""
    return _run(m.counter_need, position_id, unit, task_id)


@router.post("/import")
async def import_sheet(file: UploadFile = File(...), dry_run: bool = Form(False),
                       m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Positions, items and their history from a CSV or Excel sheet (see importer.py)."""
    from starlette.concurrency import run_in_threadpool

    from backend.maintenance import importer

    data = await file.read(10 * 1024 * 1024 + 1)
    if len(data) > 10 * 1024 * 1024:
        return JSONResponse(status_code=413, content={"detail": "The file is over 10 MB."})
    try:
        rows = await run_in_threadpool(importer.rows_from_file, data, file.filename or "")
    except Invalid as err:
        return JSONResponse(status_code=422, content={"detail": client_message(err)})
    except Exception:  # noqa: BLE001 - an unreadable file
        return JSONResponse(status_code=422, content={"detail": "That file couldn't be read as CSV or Excel."})
    return await run_in_threadpool(_run, importer.run, m, rows, dry_run)


@router.get("/hierarchy/export")
def export_hierarchy(position_id: str | None = None, format: str = "xlsx",
                     session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
                     m: Maintenance = Depends(tree_maintenance)) -> Response:
    """The asset tree (or the branch at position_id) as the Excel workbook (Hierarchy, Built items,
    Locations, Classes, Read me) or a CSV of the Hierarchy sheet (see hierarchy.py)."""
    from backend.maintenance import hierarchy
    from backend.maintenance import position_models as pm

    if format not in ("xlsx", "csv"):
        return JSONResponse(status_code=422, content={"detail": "format is xlsx or csv."})
    try:
        data = hierarchy.export(m, position_id or None, pm.fetcher(session, ctx.read_owners, ctx.hidden))
    except NotFound:
        return JSONResponse(status_code=404, content={"detail": "Not found."})
    except Invalid as err:
        return JSONResponse(status_code=422, content={"detail": client_message(err)})
    body = hierarchy.to_xlsx(data) if format == "xlsx" else hierarchy.to_csv(data)
    media = ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" if format == "xlsx"
             else "text/csv; charset=utf-8")
    name = hierarchy.filename(data, format, m.today())
    return Response(content=body, media_type=media, headers={
        "Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


@router.post("/hierarchy/import")
async def import_hierarchy(file: UploadFile = File(...), dry_run: bool = Form(True),
                           m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """The asset tree from the export's workbook or CSV (or a sheet made by hand with
    its columns): every row checked, then all of it or nothing (see hierarchy.py). A file past
    the Free plan's limit on the tree's lines is refused whole (402)."""
    from backend.maintenance import hierarchy

    data = await file.read(10 * 1024 * 1024 + 1)
    if len(data) > 10 * 1024 * 1024:
        return JSONResponse(status_code=413, content={"detail": "The file is over 10 MB."})
    try:
        sheets = await run_in_threadpool(hierarchy.read_file, data, file.filename or "")
    except Invalid as err:
        return JSONResponse(status_code=422, content={"detail": client_message(err)})
    except Exception:  # noqa: BLE001 - an unreadable file
        return JSONResponse(status_code=422, content={"detail": "That file couldn't be read as Excel or CSV."})
    return await run_in_threadpool(_run, hierarchy.run, m, sheets, dry_run)


@router.get("/classes")
def position_classes(m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(lambda: {"classes": class_lives.with_own_lives(m, m.position_classes())})


@router.get("/classes/life-data")
def class_life_data(position_class: str, unit: str | None = None,
                    m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(m.class_life_data, position_class, unit or None)
