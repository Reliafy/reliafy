"""A position class's costs and fitted model, and documents."""

from __future__ import annotations

from fastapi import Body, Depends, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from backend.db import get_session
from backend.maintenance import documents as documents_mod
from backend.maintenance.service import Maintenance
from backend.errors import client_message
from backend.routers.maintenance._base import (
    ingest_document, maintenance, maintenance_write, _read_document_body, remove_document, router, _run,
    served_document,
)


@router.get("/classes/one")
def get_class(position_class: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(m.position_class, position_class)


@router.put("/classes/costs")
def set_class_costs(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.set_class_costs, body.get("position_class"), body.get("planned_cost"), body.get("failure_cost"),
                body.get("availability_target"), body.get("downtime_hours", ...), body.get("downtime_rate", ...))


@router.put("/classes/replacement-cost")
def set_class_replacement_cost(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A class's default replacement cost ({amount, currency, source, as_of}; null clears it)."""
    return _run(m.set_class_replacement_cost, body.get("position_class"), body.get("replacement_cost"))


@router.post("/documents")
def add_document(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A link to a document on an item, position or work order (target_id) or a class (position_class)."""
    return _run(m.add_document, body.get("url"), body.get("title", ""), body.get("kind") or "other",
                body.get("target_id"), body.get("position_class"))


@router.post("/documents/upload")
async def upload_document(request: Request, target_id: str | None = None, position_class: str | None = None,
                          title: str = "", kind: str = "other", filename: str = "",
                          m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Keep a PDF (the request body) on an item, position or work order (target_id) or a
    class (position_class)."""
    try:
        raw = await _read_document_body(request)
    except documents_mod.BadDocument as err:
        return JSONResponse(status_code=413, content={"detail": client_message(err)})
    return await run_in_threadpool(_run, ingest_document, m, raw, filename, title, kind or "other",
                                   target_id or None, position_class or None)


@router.get("/documents/{document_id}/file")
def get_document_file(document_id: str, download: bool = False, m: Maintenance = Depends(maintenance)) -> Response:
    found = served_document(m, document_id)
    if found is None:
        return JSONResponse(status_code=404, content={"detail": "Not found."})
    d, data = found
    return Response(content=data, media_type=documents_mod.CONTENT_TYPE,
                    headers=documents_mod.headers(d.get("file_name") or "", download))


@router.delete("/documents/{document_id}")
def delete_document(document_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(remove_document, m, document_id)


@router.post("/classes/fit")
def fit_class_model(body: dict = Body(...), session=Depends(get_session),
                    m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    from backend import fitting
    from backend.maintenance import loop

    try:
        return _run(loop.fit_class_model, m, session, str(body.get("position_class") or ""),
                    body.get("distribution") or "weibull", body.get("unit") or None)
    except fitting.FitError as err:
        return JSONResponse(status_code=422, content={"detail": f"The fit didn't work: {client_message(err)}"})
