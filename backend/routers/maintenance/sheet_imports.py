"""Bringing another system's sheets in: what a sheet's columns are, and the mappings saved for
reading them (backend/maintenance/imports/). The import itself is POST /import (imports.py)."""

from __future__ import annotations

import json

from fastapi import Body, Depends, File, Form, UploadFile
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from backend.maintenance.service import Invalid, Maintenance
from backend.routers.maintenance._base import maintenance, maintenance_write, router, _run

MAX_FILE = 10 * 1024 * 1024


async def sheet_rows(file: UploadFile):
    """An uploaded sheet's rows, or the answer that says why it can't be read."""
    from backend.errors import client_message
    from backend.maintenance import importer

    data = await file.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        return JSONResponse(status_code=413, content={"detail": "The file is over 10 MB."})
    try:
        return await run_in_threadpool(importer.rows_from_file, data, file.filename or "")
    except Invalid as err:
        return JSONResponse(status_code=422, content={"detail": client_message(err)})
    except Exception:  # noqa: BLE001 - an unreadable file
        return JSONResponse(status_code=422, content={"detail": "That file couldn't be read as CSV or Excel."})


def profile_given(text: str):
    """A form's ``profile``: a saved mapping's name or id, or a mapping in full as JSON."""
    text = (text or "").strip()
    if not text.startswith("{"):
        return text or None
    try:
        return json.loads(text)
    except ValueError:
        raise Invalid("The mapping isn't valid JSON.") from None


@router.post("/import/columns")
async def import_columns(file: UploadFile = File(...), kind: str = Form("history"),
                         m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A sheet's headings with examples and codes, the mapping they suggest, and the saved
    mappings that fit it. Nothing is written."""
    from backend.maintenance.imports import preview

    rows = await sheet_rows(file)
    if isinstance(rows, JSONResponse):
        return rows
    return await run_in_threadpool(_run, preview.columns, m, rows, kind)


@router.get("/import/profiles")
def list_import_profiles(kind: str | None = None, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The saved mappings, and what each kind of sheet can hold."""
    from backend.maintenance.imports.fields import KINDS

    return _run(lambda: {"profiles": m.import_profiles(kind or None), "kinds": [k.view() for k in KINDS.values()]})


@router.post("/import/profiles")
def save_import_profile(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Keep a mapping {name, kind, columns, values, date_format}; the same name replaces it, and
    with ``id`` that one is changed, its name too."""
    return _run(m.save_import_profile, body.get("name"), body.get("kind") or "history", body.get("columns"),
                body.get("values"), body.get("date_format"), body.get("id"))


@router.delete("/import/profiles/{profile_id}")
def remove_import_profile(profile_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.remove_import_profile, profile_id)
