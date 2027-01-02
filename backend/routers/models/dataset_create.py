"""Datasets: the list, and making one from an upload, a paste, notation or a warranty table
(with the previews of each).
"""

from __future__ import annotations

import logging

from fastapi import Body, Depends, File, Form, UploadFile
from fastapi.responses import JSONResponse
from backend import config, log_facts
from backend.db import get_session
from backend.http_limits import read_upload
from backend.fitting import FitError
from backend.fitting import HEADER_HINT, SHEET_HEADER_HINT
from backend import storage
from backend.routers import excel as excel_router
from backend.services import billing as billing_service
from backend.services import excel as excel_service
from backend.services import datasets as datasets_service
from backend.services import dataset_reading
from backend.services import samples as samples_service
from backend.services import shares as shares_service
from backend.services import access as access_service
from backend.services.access import AccessCtx, get_access
from backend.errors import client_message
from backend.services.save_requests import creation_denied as _creation_denied
from backend.routers.models._base import _dataset_detail, _dataset_summary, router

# The package's one logger (getLogger gives every module the same object), under the name the
# one file had, so log lines read as before.
logger = logging.getLogger("backend.routers.models")


@router.get("/datasets")
def list_datasets(session=Depends(get_session), ctx: AccessCtx = Depends(get_access)) -> dict:
    shared_by = shares_service.shared_by_map(session, ctx.uid, "datasets") if ctx.is_personal else {}
    # Models of every kind fitted to each dataset ("Used by N models").
    counts = datasets_service.dependent_counts(session, ctx.read_owners, ctx.hidden)
    # Without the tables' bytes: the tags are cached by content, and only the
    # datasets not seen yet have theirs read (fill_uncached_data).
    datasets = datasets_service.list_datasets(session, ctx.list_owners, ctx.hidden, shared=set(shared_by),
                                              with_data=False)
    # Each dataset's count read as its page reads it (the newest model's mapping when it keeps no reading).
    lasts = datasets_service.last_mappings(session, ctx.read_owners, datasets, ctx.hidden)
    datasets_service.fill_uncached_data(session, datasets, lasts)
    return {
        "datasets": [
            {**_dataset_summary(d, ctx, n_models=counts.get(d.id, 0), last_mapping=lasts.get(d.id)),
             **({"shared_by": shared_by[d.id]} if d.id in shared_by else {})}
            for d in datasets
        ]
    }


def list_datasets_brief(session, ctx: AccessCtx) -> dict:
    """The datasets as Home lists them: name, rows and when, newest first. The
    Data list's tags and "used by" counts are left out, and so are the tables:
    working out the tags reads every table the server hasn't seen yet, which
    on a fresh server made Home wait seconds for figures it doesn't show."""
    shared_by = shares_service.shared_by_map(session, ctx.uid, "datasets") if ctx.is_personal else {}
    return {"datasets": [
        {"id": d.id, "name": d.name, "n_rows": d.n_rows, "n_columns": len(d.columns or []),
         "created_at": d.created_at.isoformat(), "is_sample": samples_service.is_sample(d.owner_id),
         "read_only": not access_service.can_write(ctx, d.owner_id),
         **({"shared_by": shared_by[d.id]} if d.id in shared_by else {})}
        for d in datasets_service.list_datasets(session, ctx.list_owners, ctx.hidden, shared=set(shared_by),
                                                with_data=False)
    ]}


def _upload_facts(ctx, file, *_args) -> dict:
    """An upload's kind and size, for the logs (never its name)."""
    return {"file": (file.filename or "").rpartition(".")[2].lower(),
            "kilobytes": (file.size or 0) // 1024 if file.size is not None else None}


@log_facts.logged("upload", _upload_facts)
def _table_from_upload(ctx: AccessCtx, file: UploadFile, no_header: bool | None, sheet: str | None,
                       header_row: str | None):
    """An uploaded table as CSV bytes: ``(contents, header_guess, hint)``, or
    the 422 to answer. A CSV as it is (its header guessed, #434); an Excel
    workbook's ``sheet`` converted from ``header_row``."""
    # Up to the Excel reader's limit here; a CSV (or the CSV a sheet becomes)
    # is held to MAX_UPLOAD_BYTES by the dataset service.
    contents = read_upload(file, max(excel_service.MAX_FILE_BYTES, config.MAX_UPLOAD_BYTES))
    try:
        if excel_service.is_excel(contents, file.filename or ""):
            try:
                row = excel_router.header_row_param(header_row)
                # Under the user's import guard (a sync handler: FastAPI runs it
                # in its threadpool, off the event loop).
                table = excel_router.guarded(ctx.uid, excel_service.read_table, contents, sheet,
                                             0 if no_header else row, file.filename or "")
            except excel_service.ExcelError as exc:
                return JSONResponse(status_code=422, content={"detail": client_message(exc)})
            except Exception as exc:
                return excel_router.excel_error(exc, "dataset", contents, file.filename or "")
            contents = excel_service.to_csv(table)
            # Already applied: header-less sheets get col 1, col 2, …
            guess = table.header_row
            hint = SHEET_HEADER_HINT if row is None and no_header is None and guess == 0 else None
        else:
            apply, guess = datasets_service.resolve_no_header(contents, no_header)
            hint = HEADER_HINT if apply and no_header is None else None
            if apply:
                contents = datasets_service.apply_generic_header(contents)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    return contents, guess, hint


def _table_from_paste(content: str, no_header: bool | None):
    """Pasted text as CSV bytes: ``(contents, header_guess, hint)``, or the 422."""
    try:
        guess = datasets_service.pasted_header_guess(content)
        apply = guess == 0 if no_header is None else bool(no_header)
        csv_bytes = datasets_service.normalize_pasted(content, no_header=apply)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    return csv_bytes, guess, (HEADER_HINT if apply and no_header is None else None)


def _upload_library(session, ctx: AccessCtx, library_id: str | None):
    """The library an upload also adds its datasets to (None without one), or the response saying why not:
    checked before anything is saved."""
    from backend.library import entries as lib_entries

    if not (library_id or "").strip():
        return None
    if not billing_service.libraries_allowed(session, ctx.user):
        return JSONResponse(status_code=402, content=billing_service.LIBRARIES_PRO_PAYLOAD)
    try:
        return lib_entries.upload_target(session, library_id.strip(), ctx.write_owner)
    except lib_entries.LibraryNotFound:
        return JSONResponse(status_code=404, content={"detail": "Library not found."})
    except lib_entries.NotAllowed:
        return JSONResponse(status_code=403, content={
            "detail": "Only the library's owner can add to it. Choose one of your own libraries."})


def _into_library(session, ctx: AccessCtx, lib: dict | None, made: list) -> dict | JSONResponse | None:
    """Add what an upload made (``[(dataset, reused), ...]``) to ``lib`` as snapshots, all or nothing: when
    that fails, the datasets the upload created are deleted again and the answer says why."""
    from backend.library import entries as lib_entries

    if lib is None:
        return None
    try:
        out = lib_entries.add_uploaded(session, lib, [d for d, _ in made], ctx.read_owners, ctx.hidden)
        access_service.stamp_editor(session, lib_entries.COLLECTION, lib["_id"], ctx)
        return out
    except Exception as exc:  # noqa: BLE001 - undo the upload, then say why
        fresh = [d.id for d, reused in made if not reused]
        if fresh:
            session.datasets.delete_many({"_id": {"$in": fresh}, "owner_id": ctx.write_owner})
        if isinstance(exc, lib_entries.LibraryError):
            return JSONResponse(status_code=422, content={"detail": client_message(exc)})
        logger.exception("Failed to add an upload to a library")
        return JSONResponse(status_code=500, content={
            "detail": "The data couldn't be added to the library, so nothing was saved. The error has been logged."})


@router.post("/datasets")
def upload_dataset(
    file: UploadFile = File(...),
    name: str | None = Form(default=None),
    no_header: bool | None = Form(default=None),
    sheet: str | None = Form(default=None),
    header_row: str | None = Form(default=None),
    dataset_col: str | None = Form(default=None),
    reading: str | None = Form(default=None),
    library_id: str | None = Form(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Store an uploaded CSV as a standalone dataset (no fit required).

    ``library_id``: also add every dataset made (one, or each part of a
    split) to that library of the caller's as a snapshot, all or nothing;
    the answer's ``library`` says what was added.

    ``reading``: how its columns are read for modelling, as JSON
    (dataset_reading: x, c, n, xl, xr, tl, tr, i, m, e, c_invert, c_map,
    unit, m_unit, z, z_units, not_used). With ``dataset_col`` every part
    keeps the same reading. Left out, the dataset reads as guessed until a
    fit confirms it.

    ``dataset_col``: split the sheet by this column, one dataset per value,
    each named "<name> – <value>" (see ``_split_upload``). Datasets are stored as
    their rows; the columns are read when fitting, so nothing else is kept.

    ``no_header``: true keeps the first row as data (columns ``col 1``,
    ``col 2``, …), false reads it as the column names; blank guesses, so a
    first row of only numbers is kept as data. The response's
    ``header_guess`` is the guessed header row (1, or 0 for none), with a
    one-line ``hint`` when the guess was applied (#434).

    An Excel workbook (.xlsx) works too: ``sheet`` (default: the first) is
    converted to CSV from ``header_row`` (a sheet row number; blank = the
    guessed header, 0 = none — as does ``no_header``) and stored exactly as
    that CSV would be.
    """
    read = _table_from_upload(ctx, file, no_header, sheet, header_row)
    if isinstance(read, JSONResponse):
        return read
    contents, guess, hint = read
    chosen = _reading_form(reading)
    if isinstance(chosen, JSONResponse):
        return chosen
    lib = _upload_library(session, ctx, library_id)
    if isinstance(lib, JSONResponse):
        return lib
    if (dataset_col or "").strip():
        return _split_upload(session, ctx, contents, dataset_col, (name or "").strip()
                             or datasets_service.default_name(file.filename), chosen, lib)
    # Free-plan cap (new datasets only — re-uploading the same file, name and reading is fine).
    name = (name or "").strip() or datasets_service.default_name(file.filename)
    denied = _creation_denied(session, ctx, "datasets")
    if denied is not None and datasets_service.find_reusable(
            session, ctx.write_owner, storage.checksum(contents), name, chosen) is None:
        return denied
    try:
        dataset, reused = datasets_service.create_or_reuse(session, name, contents, ctx.write_owner, reading=chosen)
    except (FitError, dataset_reading.ReadingError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to store dataset")
        return JSONResponse(
            status_code=500, content={"detail": "Failed to store the dataset. The error has been logged."}
        )
    added = _into_library(session, ctx, lib, [(dataset, reused)])
    if isinstance(added, JSONResponse):
        return added
    return JSONResponse(content={**_created(dataset, reused, session, ctx, guess, hint),
                                 **({"library": added} if added else {})})


def _table_preview(read) -> JSONResponse:
    """The columns a new dataset would have, with the facts the reading needs
    (fitting.preview, distinct) and the server's guess of its reading."""
    if isinstance(read, JSONResponse):
        return read
    from backend import fitting

    contents, guess, hint = read
    try:
        out = fitting.preview(contents, distinct=True)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    out["reading"] = dataset_reading.guess(out)
    out["header_guess"] = guess
    if hint:
        out["hint"] = hint
    return JSONResponse(content=out)


@router.post("/datasets/preview")
def preview_upload(
    file: UploadFile = File(...),
    no_header: bool | None = Form(default=None),
    sheet: str | None = Form(default=None),
    header_row: str | None = Form(default=None),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """New dataset's reading screen: the columns of a file exactly as an
    upload with the same fields would store them, their facts and the guessed
    reading. Saves nothing."""
    return _table_preview(_table_from_upload(ctx, file, no_header, sheet, header_row))


@router.post("/datasets/preview-paste")
def preview_paste(
    content: str = Body(default="", embed=True),
    no_header: bool | None = Body(default=None, embed=True),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """The same for pasted text."""
    return _table_preview(_table_from_paste(content, no_header))


@router.post("/datasets/paste")
def paste_dataset(
    name: str = Body(default=""),
    content: str = Body(default=""),
    no_header: bool | None = Body(default=None),
    reading: dict | None = Body(default=None),
    library_id: str | None = Body(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Create a dataset from pasted tabular text (CSV or TSV). Used by the
    paste-data form and the assistant. ``no_header`` and the response's
    ``header_guess`` / ``hint`` are as for an upload; ``reading`` and
    ``library_id`` as for an upload (``reading`` an object here)."""
    read = _table_from_paste(content, no_header)
    if isinstance(read, JSONResponse):
        return read
    lib = _upload_library(session, ctx, library_id)
    if isinstance(lib, JSONResponse):
        return lib
    csv_bytes, guess, hint = read
    # Free-plan cap (skipped when the same data, name and reading already exist).
    name = (name or "").strip() or "Pasted data"
    denied = _creation_denied(session, ctx, "datasets")
    if denied is not None and datasets_service.find_reusable(
            session, ctx.write_owner, storage.checksum(csv_bytes), name, reading) is None:
        return denied
    try:
        dataset, reused = datasets_service.create_or_reuse(session, name, csv_bytes, ctx.write_owner, reading=reading)
    except (FitError, dataset_reading.ReadingError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to store pasted dataset")
        return JSONResponse(status_code=500, content={"detail": "Failed to store the dataset. The error has been logged."})
    added = _into_library(session, ctx, lib, [(dataset, reused)])
    if isinstance(added, JSONResponse):
        return added
    return JSONResponse(content={**_created(dataset, reused, session, ctx, guess, hint),
                                 **({"library": added} if added else {})})


def _notation_error(exc) -> JSONResponse:
    """A typed text that can't be read: SurPyval's words, with where (``where``: entry, line, column, start,
    end)."""
    return JSONResponse(status_code=422, content={"detail": str(exc), "where": exc.payload()})


@router.post("/datasets/notation/read")
def read_notation(
    text: str = Body(default=""),
    unit: str | None = Body(default=None),
    lifetimes: bool = Body(default=False),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """New dataset's "Type it in": what typed text says, as it is typed (the live reading), and the columns
    it would be saved with. Saves nothing. ``text`` in SurPyval's notation (``120, 310, [400, 450],
    1000+``; one ``P1: …`` history per line for repairable data). Text that can't be read is an answer
    here, not a failure (it's mid-typing): ``{"error", "where"}`` with 200. ``lifetimes``: also the Lifetimes
    view's payload for the unsaved data (``lifetimes``, as ``GET /api/datasets/{id}/lifetimes`` answers for a
    saved dataset; ``{"error"}`` where a fit would refuse the rows), so the chart draws as you type."""
    from backend.services import notation

    try:
        out = notation.read(text, unit)
    except notation.NotationError as exc:
        return JSONResponse(content={"error": str(exc), "where": exc.payload()})
    if lifetimes:
        out["lifetimes"] = notation.draft_lifetimes(out)
    return JSONResponse(content=out)


@router.post("/datasets/notation")
def create_from_notation(
    name: str = Body(default=""),
    text: str = Body(default=""),
    unit: str | None = Body(default=None),
    library_id: str | None = Body(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Save typed text (SurPyval's notation) as a dataset: stored as the CSV the same data in a spreadsheet
    would be, with its reading, so everything downstream reads it as any other dataset. ``name`` and
    ``unit`` are needed, as for an upload."""
    from backend.services import notation

    if not (name or "").strip():
        return JSONResponse(status_code=422, content={"detail": "Give the dataset a name."})
    if not (unit or "").strip():
        return JSONResponse(status_code=422, content={
            "detail": "Give the unit of the times (hours, cycles, km…), or say they have none."})
    try:
        out = notation.read(text, unit)
    except notation.NotationError as exc:
        return _notation_error(exc)
    lib = _upload_library(session, ctx, library_id)
    if isinstance(lib, JSONResponse):
        return lib
    csv_bytes, reading, name = out["csv"].encode(), out["reading"], name.strip()
    denied = _creation_denied(session, ctx, "datasets")
    if denied is not None and datasets_service.find_reusable(
            session, ctx.write_owner, storage.checksum(csv_bytes), name, reading) is None:
        return denied
    try:
        dataset, reused = datasets_service.create_or_reuse(session, name, csv_bytes, ctx.write_owner, reading=reading)
    except (FitError, dataset_reading.ReadingError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to store a typed dataset")
        return JSONResponse(status_code=500, content={"detail": "Failed to store the dataset. The error has been logged."})
    added = _into_library(session, ctx, lib, [(dataset, reused)])
    if isinstance(added, JSONResponse):
        return added
    return JSONResponse(content={**_created(dataset, reused, session, ctx, 1, None),
                                 **({"library": added} if added else {})})


@router.post("/datasets/warranty/read")
def read_warranty_table(
    text: str = Body(default=""),
    unit: str | None = Body(default=None),
    layout: str = Body(default="warranty"),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """New dataset's "Warranty table": what a pasted shipment-by-return-period table (a Nevada chart) reads
    as, and the life data it would be saved as. Saves nothing. ``layout``: ``warranty`` (the staircase, the
    columns calendar periods) or ``warranty_age`` (the columns periods in service). A table that can't be
    read is an answer here (``{"error"}`` with 200), as it's being pasted."""
    from backend.services import warranty_table

    try:
        return JSONResponse(content=warranty_table.read(text, unit, layout))
    except warranty_table.WarrantyTableError as exc:
        return JSONResponse(content={"error": str(exc)})


@router.post("/datasets/warranty")
def create_from_warranty_table(
    name: str = Body(default=""),
    text: str = Body(default=""),
    unit: str | None = Body(default=None),
    layout: str = Body(default="warranty"),
    library_id: str | None = Body(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Save a warranty table as a Non-repairable dataset: stored as its life data (returns interval censored
    in their period of service, survivors right censored at their age; columns xl, xr, c, n) with its
    reading. ``name`` and ``unit`` (the length of one period: months, weeks…) are needed."""
    from backend.services import warranty_table

    if not (name or "").strip():
        return JSONResponse(status_code=422, content={"detail": "Give the dataset a name."})
    if not (unit or "").strip():
        return JSONResponse(status_code=422, content={"detail": "Give the unit of one period (months, weeks…)."})
    try:
        out = warranty_table.read(text, unit, layout)
    except warranty_table.WarrantyTableError as exc:
        return JSONResponse(status_code=422, content={"detail": str(exc)})
    lib = _upload_library(session, ctx, library_id)
    if isinstance(lib, JSONResponse):
        return lib
    csv_bytes, reading, name = out["csv"].encode(), out["reading"], name.strip()
    denied = _creation_denied(session, ctx, "datasets")
    if denied is not None and datasets_service.find_reusable(
            session, ctx.write_owner, storage.checksum(csv_bytes), name, reading) is None:
        return denied
    try:
        dataset, reused = datasets_service.create_or_reuse(session, name, csv_bytes, ctx.write_owner, reading=reading)
    except (FitError, dataset_reading.ReadingError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to store a warranty table")
        return JSONResponse(status_code=500, content={"detail": "Failed to store the dataset. The error has been logged."})
    added = _into_library(session, ctx, lib, [(dataset, reused)])
    if isinstance(added, JSONResponse):
        return added
    return JSONResponse(content={**_created(dataset, reused, session, ctx, 1, None),
                                 **({"library": added} if added else {})})


def _reading_form(raw: str | None):
    """The ``reading`` form field (JSON) as a dict, None when left out, or the 422."""
    import json

    if raw is None or not raw.strip():
        return None
    try:
        out = json.loads(raw)
    except ValueError:
        return JSONResponse(status_code=422, content={"detail": "reading must be a JSON object."})
    if not isinstance(out, dict):
        return JSONResponse(status_code=422, content={"detail": "reading must be a JSON object."})
    return out


def _split_upload(session, ctx: AccessCtx, contents: bytes, column: str, source: str,
                  reading: dict | None = None, lib: dict | None = None) -> JSONResponse:
    """One dataset per value of ``column`` (datasets_service.create_split),
    after checking the plan has room for every new one: past the cap nothing
    is saved and the refusal says how many fit. Answers ``{datasets: [{id,
    name, n_rows, reused}], left_out}``; ``left_out``: rows with no value in
    the column."""
    denied = access_service.workspace_write_denial(ctx)
    if denied is not None:
        status, payload = denied
        return JSONResponse(status_code=status, content=payload)
    try:
        wanted = datasets_service.count_new_parts(session, contents, column, ctx.write_owner, source, reading)
        room = (None if not ctx.is_personal or billing_service.is_admin_user(ctx.user)
                else billing_service.room_left(session, ctx.uid, "datasets"))
        if room is not None and room < wanted:
            return JSONResponse(status_code=402, content={
                "detail": billing_service.cap_room_message(session, ctx.uid, "datasets", wanted),
                "code": "cap", "upgrade": True})
        made, blank = datasets_service.create_split(session, contents, column, ctx.write_owner, source,
                                                    reading=reading)
    except (FitError, dataset_reading.ReadingError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    added = _into_library(session, ctx, lib, made)
    if isinstance(added, JSONResponse):
        return added
    return JSONResponse(content={
        "datasets": [{"id": d.id, "name": d.name, "n_rows": d.n_rows, **({"reused": True} if reused else {})}
                     for d, reused in made],
        "left_out": blank,
        **({"library": added} if added else {}),
    })


def _created(dataset, reused: bool, session, ctx: AccessCtx, guess: int = 1, hint: str | None = None) -> dict:
    """A create's response: the dataset, plus ``reused`` when the same data
    was already saved under this name and reading (that dataset came back),
    or ``same_rows_as`` ({id, name}) when a new dataset was made although the
    owner has these exact rows under another name or reading; the guessed
    header row and, when a first row of numbers was kept as data because
    ``no_header`` was left blank, a one-line ``hint`` saying so."""
    twin = None if reused else datasets_service.same_rows_as(session, dataset)
    return {
        **_dataset_detail(dataset, session, ctx),
        **({"reused": True} if reused else {}),
        **({"same_rows_as": twin} if twin else {}),
        "header_guess": guess,
        **({"hint": hint} if hint else {}),
    }
