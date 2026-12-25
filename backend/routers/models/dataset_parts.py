"""A dataset's parts: its measurements, life data for a dataset of readings, and splitting one
dataset into several.
"""

from __future__ import annotations

from fastapi import Body, Depends, File, Form, UploadFile
from fastapi.responses import JSONResponse
from backend.db import get_session
from backend.fitting import FitError
from backend.services import datasets as datasets_service
from backend.services import access as access_service
from backend.services.access import AccessCtx, get_access
from backend.errors import client_message
from backend.routers.models._base import _dataset_detail, _writable_dataset, router
from backend.routers.models.dataset_create import _table_from_paste, _table_from_upload


# ---- A dataset's parts: its measurements, and life data for a dataset of readings ----------

def _set_part(session, ctx: AccessCtx, dataset_id: str, part: str, read) -> JSONResponse:
    """Store an uploaded or pasted table as the dataset's ``part``
    ("measurements", or "life" for a dataset of readings alone)."""
    if isinstance(read, JSONResponse):
        return read
    dataset = _writable_dataset(session, dataset_id, ctx)
    if isinstance(dataset, JSONResponse):
        return dataset
    contents, guess, hint = read
    try:
        if part == "measurements":
            # Replacing readings a model was fitted to would change that model
            # on its next refit: say which, rather than do it quietly.
            used = datasets_service.measurements_dependents(session, dataset.id, ctx.read_owners, ctx.hidden)
            if dataset.measurements is not None and used:
                return JSONResponse(status_code=409, content={
                    "detail": f"{datasets_service.dependents_message(used)} Those models read these measurements; "
                              "delete them first, or add the new readings to a new dataset.",
                    "model_count": len(used)})
            dataset = datasets_service.set_measurements(session, dataset, contents, ctx.write_owner)
        else:
            dataset = datasets_service.set_life_data(session, dataset, contents, ctx.write_owner)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    access_service.stamp_editor(session, "datasets", dataset.id, ctx)
    return JSONResponse(content={**_dataset_detail(dataset, session, ctx), "header_guess": guess,
                                 **({"hint": hint} if hint else {})})


@router.put("/datasets/{dataset_id}/measurements")
def upload_measurements(
    dataset_id: str,
    file: UploadFile = File(...),
    no_header: bool | None = Form(default=None),
    sheet: str | None = Form(default=None),
    header_row: str | None = Form(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Add a dataset's measurements (a CSV or Excel sheet of readings: unit
    id, age since new, value, …), or replace them. 409 while a model reads
    them. The form fields are the dataset upload's."""
    return _set_part(session, ctx, dataset_id, "measurements",
                     _table_from_upload(ctx, file, no_header, sheet, header_row))


@router.put("/datasets/{dataset_id}/measurements/paste")
def paste_measurements(
    dataset_id: str,
    content: str = Body(default=""),
    no_header: bool | None = Body(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """The same from pasted text (CSV or TSV)."""
    return _set_part(session, ctx, dataset_id, "measurements", _table_from_paste(content, no_header))


@router.delete("/datasets/{dataset_id}/measurements")
def delete_measurements(
    dataset_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    """Take the measurements off a dataset (the life data stays). 409 while
    a condition and life or degradation model reads them."""
    dataset = _writable_dataset(session, dataset_id, ctx)
    if isinstance(dataset, JSONResponse):
        return dataset
    if dataset.measurements is None:
        return JSONResponse(status_code=404, content={"detail": "This dataset has no measurements."})
    used = datasets_service.measurements_dependents(session, dataset.id, ctx.read_owners, ctx.hidden)
    if used:
        return JSONResponse(status_code=409, content={
            "detail": f"{datasets_service.dependents_message(used)} Those models read these measurements; delete "
                      "them first.", "model_count": len(used)})
    try:
        dataset = datasets_service.remove_measurements(session, dataset, ctx.write_owner)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    access_service.stamp_editor(session, "datasets", dataset.id, ctx)
    return JSONResponse(content=_dataset_detail(dataset, session, ctx))


@router.put("/datasets/{dataset_id}/life")
def upload_life_data(
    dataset_id: str,
    file: UploadFile = File(...),
    no_header: bool | None = Form(default=None),
    sheet: str | None = Form(default=None),
    header_row: str | None = Form(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Give a dataset of readings alone its life data (one row per unit): the
    readings it holds become its measurements."""
    return _set_part(session, ctx, dataset_id, "life", _table_from_upload(ctx, file, no_header, sheet, header_row))


@router.put("/datasets/{dataset_id}/life/paste")
def paste_life_data(
    dataset_id: str,
    content: str = Body(default=""),
    no_header: bool | None = Body(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """The same from pasted text."""
    return _set_part(session, ctx, dataset_id, "life", _table_from_paste(content, no_header))


@router.post("/datasets/{dataset_id}/split")
def split_dataset(
    dataset_id: str,
    body: dict = Body(default={}),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Split one table of life data and readings into the dataset's two
    parts, as its page offers (``profile.split`` is the plan; the body may
    override its ``unit``, ``age``, ``censor``, ``life_columns`` and
    ``measurement_columns``)."""
    dataset = _writable_dataset(session, dataset_id, ctx)
    if isinstance(dataset, JSONResponse):
        return dataset
    plan = {k: body.get(k) for k in ("unit", "age", "censor", "life_columns", "measurement_columns")
            if body.get(k) is not None} or None
    try:
        dataset, plan = datasets_service.split_dataset(session, dataset, ctx.write_owner, plan)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    access_service.stamp_editor(session, "datasets", dataset.id, ctx)
    return JSONResponse(content={**_dataset_detail(dataset, session, ctx), "split": plan})
