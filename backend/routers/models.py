"""Saved datasets and models API."""

from __future__ import annotations

import logging
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse, Response

from backend import config
from backend.db import get_session
from backend.http_limits import read_upload
from backend.fitting import FitError, covariate_units_from_form, options_from_form, per_demand_batches_from_df
from backend.fitting import HEADER_HINT, SHEET_HEADER_HINT
from backend import regression_diagnostics, storage
from backend.routers import excel as excel_router
from backend.services import billing as billing_service
from backend.services import excel as excel_service
from backend.services import datasets as datasets_service
from backend.services import dataset_reading
from backend.services import models as models_service
from backend.services import recurrent as recurrent_service
from backend.services import model_split
from backend.services import samples as samples_service
from backend.services import shares as shares_service
from backend.services import access as access_service
from backend.services.access import AccessCtx, get_access
from backend.schema import Dataset, Model
from backend.errors import client_message

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


def _creation_denied(session, ctx: AccessCtx, kind: str) -> JSONResponse | None:
    """Frozen-team or plan-cap rejection for a create, or None."""
    denied = access_service.workspace_write_denial(ctx)
    if denied is not None:
        status, payload = denied
        return JSONResponse(status_code=status, content=payload)
    if (
        ctx.is_personal
        and not billing_service.is_admin_user(ctx.user)
        and billing_service.would_exceed_cap(session, ctx.uid, kind)
    ):
        return JSONResponse(status_code=402, content={"detail": billing_service.cap_message(session, ctx.uid, kind), "code": "cap", "upgrade": True})
    return None


def _model_summary(model, ctx: AccessCtx) -> dict:
    results = model.results or {}
    return {
        "id": model.id,
        "name": model.name,
        "kind": model.kind,
        "distribution": results.get("distribution", model.distribution_id),
        "n": results.get("n"),
        # How it was made, so the list can say what n means: a Bayesian update's n is the data
        # the prior was moved by; a model made from parameters has no data at all.
        "method": results.get("method"),
        **({"params_only": True} if results.get("params_only") or (model.spec or {}).get("params_only") else {}),
        "unit": results.get("unit", (model.spec or {}).get("unit", "")),
        "surpyval_version": model.surpyval_version,
        "created_at": model.created_at.isoformat(),
        "dataset_id": model.dataset_id,
        "is_sample": samples_service.is_sample(model.owner_id),
        **({"from_library": model.from_library} if model.from_library else {}),
        "read_only": not access_service.can_write(ctx, model.owner_id),
        "updated_by": (model.updated_by or {}).get("name"),
        # Randomness verdict (weibull beta CI / exponential), used when picking
        # RCM evidence for run-to-failure decisions.
        "randomness": results.get("randomness"),
        # A fit whose likelihood has no finite maximum (#230): its numbers
        # aren't estimates, so the list says so too.
        **({"no_finite_maximum": True} if results.get("no_finite_maximum") else {}),
    }


def _model_detail(model, ctx: AccessCtx) -> dict:
    return {
        **_model_summary(model, ctx),
        "updated_at": model.updated_at.isoformat(),
        "spec": model.spec,
        "results": models_service.public_results(model),
        "saved": True,
    }


def _measurements_summary(dataset) -> dict | None:
    """The measurements part as the list shows it, or None without one."""
    part = dataset.measurements
    if part is None:
        return None
    return {"n_rows": part.n_rows, "columns": part.columns, "n_columns": len(part.columns or []),
            "checksum": part.checksum}


def _measurements_detail(dataset) -> dict | None:
    """The measurements part as its tab shows it: columns, a preview and the
    column facts the fit forms use (as the dataset's own table has them)."""
    summary = _measurements_summary(dataset)
    if summary is None:
        return None
    try:
        preview = datasets_service.preview_measurements(dataset, distinct=True) or {}
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("Failed to build measurements preview: %s", exc)
        preview = {"columns": [c["name"] for c in summary["columns"]], "preview": []}
    return {
        **summary,
        "preview": preview.get("preview", []),
        "preview_columns": preview.get("columns", []),
        "n_unique": preview.get("n_unique"),
        "dtypes": preview.get("dtypes"),
        "blanks": preview.get("blanks"),
        "values": preview.get("values"),
        "whole": preview.get("whole"),
    }


def _dataset_summary(dataset, ctx: AccessCtx, n_models: int = 0, last_mapping: dict | None = None) -> dict:
    # ``last_mapping``: the newest model's reading of the columns, so the count
    # ("900 units · 900 failed") is the one the fit wizard shows.
    return {
        "id": dataset.id,
        "name": dataset.name,
        "n_rows": dataset.n_rows,
        "columns": dataset.columns,
        "n_columns": len(dataset.columns or []),
        "n_models": n_models,
        "checksum": dataset.checksum,
        **datasets_service.dataset_tags(dataset, last_mapping),
        "measurements": _measurements_summary(dataset),
        "created_at": dataset.created_at.isoformat(),
        "is_sample": samples_service.is_sample(dataset.owner_id),
        **({"from_library": dataset.from_library} if dataset.from_library else {}),
        "read_only": not access_service.can_write(ctx, dataset.owner_id),
    }


def _last_mapping(models: list, columns: list) -> dict | None:
    """How the newest model fitted from a dataset read its columns, so a new
    fit from the dataset starts there (dataset_reading.last_model_mapping)."""
    return dataset_reading.last_model_mapping(models, columns)


def _dataset_detail(dataset, session, ctx: AccessCtx) -> dict:
    # A public link shows the dataset, not the grantor's models fitted to it:
    # a direct share of the dataset doesn't show those either.
    public = access_service.is_public_link(ctx)
    models = [] if public else datasets_service.models_for_dataset(session, dataset.id, ctx.read_owners, ctx.hidden)
    last = _last_mapping(models, dataset.columns)
    summary = _dataset_summary(dataset, ctx, n_models=len(models), last_mapping=last)
    try:
        preview = datasets_service.preview_rows(dataset, distinct=True)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("Failed to build dataset preview: %s", exc)
        preview = {"columns": [c["name"] for c in (dataset.columns or [])], "preview": [], "n_rows": dataset.n_rows}
    try:
        profile = datasets_service.profile(dataset)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("Failed to profile dataset: %s", exc)
        profile = {"distinct": {}, "repeated_units": None}
    # ALT, recurrent and degradation models fitted to it (non-repairable models are
    # "models", with their distribution).
    others = [
        {"kind": d["kind"], "collection": d["collection"], "id": d["id"], "name": d["name"],
         "is_sample": samples_service.is_sample(d["owner_id"])}
        for d in ([] if public else datasets_service.dependents_for_dataset(
            session, dataset.id, ctx.read_owners, ctx.hidden))
        if d["collection"] != "models"
    ]
    try:
        reading, reading_source = dataset_reading.for_dataset(dataset, last, preview if preview.get("dtypes") else None)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("Failed to read the dataset's reading: %s", exc)
        reading, reading_source = None, "guessed"
    return {
        **summary,
        # How the columns are read for modelling (dataset_reading): kept from
        # upload ("saved"), or derived for an older dataset from its newest
        # model ("last_model") or a guess ("guessed"), never written back.
        "reading": reading,
        "reading_source": reading_source,
        "reading_kept": bool(dataset.reading),
        "reading_summary": dataset_reading.summary(reading or {}),
        "n_models": len(models) + len(others),
        "preview": preview.get("preview", []),
        "preview_columns": preview.get("columns", []),
        "n_unique": preview.get("n_unique"),
        # Column facts for the fit wizard's Data step (see fitting.preview).
        "dtypes": preview.get("dtypes"),
        "blanks": preview.get("blanks"),
        "values": preview.get("values"),
        "whole": preview.get("whole"),
        "nonpositive": preview.get("nonpositive"),
        "low_rows": preview.get("low_rows"),
        "bad_numbers": preview.get("bad_numbers"),
        # Wholly blank rows, skipped by every fit (n_rows still counts them).
        "blank_rows": preview.get("blank_rows", 0),
        "models": [_model_summary(m, ctx) for m in models],
        # How the newest model read the columns: a new fit from here starts there.
        "last_mapping": last,
        # The same for a repairable fit: the newest repairable model's columns.
        "last_recurrent_mapping": None if public else recurrent_service.last_mapping(
            session, dataset.id, ctx.read_owners, ctx.hidden, dataset.columns),
        "other_models": others,
        "profile": profile,
        # The measurements part (readings at ages), with its own preview and
        # column facts, or null: see docs/datasets.md.
        "measurements": _measurements_detail(dataset),
    }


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


@router.patch("/datasets/{dataset_id}")
def rename_dataset(
    dataset_id: str,
    name: str = Body(..., embed=True),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Rename a dataset (the data never changes)."""
    name = (name or "").strip()
    if not name:
        return JSONResponse(status_code=422, content={"detail": "A dataset needs a name."})
    if len(name) > 200:
        return JSONResponse(status_code=422, content={"detail": "That name is too long (200 characters at most)."})
    existing, _ = access_service.fetch_readable(session, "datasets", Dataset, dataset_id, ctx)
    if existing is None or existing.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
    denial = access_service.write_denial(ctx, existing.owner_id)
    if denial:
        status, payload = denial
        return JSONResponse(status_code=status, content=payload)
    dataset = datasets_service.update_details(session, dataset_id, ctx.write_owner, name=name)
    if dataset is None:
        return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
    access_service.stamp_editor(session, "datasets", dataset.id, ctx)
    return JSONResponse(content=_dataset_detail(dataset, session, ctx))


@router.put("/datasets/{dataset_id}/reading")
def set_dataset_reading(
    dataset_id: str,
    reading: dict | None = Body(default=None, embed=True),
    measurements: dict | None = Body(default=None, embed=True),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Keep a new reading for the dataset (Change on a fit, or confirming a
    guessed one): later fits use it; models already made keep the reading
    they were fitted with. The data never changes. ``measurements`` alone
    changes only the measurements part's reading (a guessed main reading is
    kept as guessed)."""
    dataset = _writable_dataset(session, dataset_id, ctx)
    if isinstance(dataset, JSONResponse):
        return dataset
    if reading is None and measurements is None:
        return JSONResponse(status_code=422, content={"detail": "Give the reading (or the measurements' reading)."})
    try:
        if reading is None:
            if dataset.measurements is None:
                return JSONResponse(status_code=422, content={"detail": "This dataset has no measurements."})
            current, source = dataset_reading.for_dataset_db(session, dataset, ctx.read_owners, ctx.hidden)
            reading = {**current, "measurements": measurements, **({"guessed": True} if source != "saved" else {})}
        else:
            reading = {k: v for k, v in reading.items() if k != "guessed"}
        dataset = datasets_service.set_reading(session, dataset, reading, ctx.write_owner)
    except dataset_reading.ReadingError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    access_service.stamp_editor(session, "datasets", dataset.id, ctx)
    return JSONResponse(content=_dataset_detail(dataset, session, ctx))


@router.get("/datasets/{dataset_id}")
def get_dataset(
    dataset_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    dataset, _ = access_service.fetch_readable(session, "datasets", Dataset, dataset_id, ctx)
    if dataset is None or dataset.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
    return JSONResponse(content=_dataset_detail(dataset, session, ctx))


@router.get("/datasets/{dataset_id}/csv")
def download_dataset_csv(
    dataset_id: str,
    part: str = Query("life", pattern="^(life|measurements)$"),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> Response:
    """The dataset's rows as saved, as a CSV file (the dataset page's Download
    CSV). ``part=measurements`` gives the readings part when the dataset has
    one; otherwise the one table it holds."""
    dataset, _ = access_service.fetch_readable(session, "datasets", Dataset, dataset_id, ctx)
    if dataset is None or dataset.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
    measured = part == "measurements" and dataset.measurements is not None
    body = bytes(dataset.measurements.data if measured else dataset.data)
    name = datasets_service.csv_filename(dataset.name, "measurements" if measured else None)
    ascii_name = name.encode("ascii", "ignore").decode().replace('"', "") or "dataset.csv"
    return Response(content=body, media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}",
        "Cache-Control": "no-store",
    })


@router.get("/datasets/{dataset_id}/notation")
def dataset_notation(
    dataset_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """The dataset page's "Show as text": its life data in SurPyval's notation (``120, 310, 1000+``), read
    as its reading says, for a dataset of up to 200 rows. 422 says why one can't be written so."""
    from backend.services import notation

    dataset, _ = access_service.fetch_readable(session, "datasets", Dataset, dataset_id, ctx)
    if dataset is None or dataset.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
    reading, _source = dataset_reading.for_dataset_db(session, dataset, ctx.read_owners, ctx.hidden)
    try:
        if dataset.n_rows > notation.MAX_TEXT_ROWS:
            raise notation.NotationError(f"This dataset has {dataset.n_rows:,} rows; the text is offered up to "
                                         f"{notation.MAX_TEXT_ROWS}. Download the CSV instead.")
        out = notation.dataset_text(datasets_service.load_dataframe(dataset), reading)
    except notation.NotationError as exc:
        return JSONResponse(status_code=422, content={"detail": str(exc)})
    return JSONResponse(content={**out, "unit": reading.get("unit") or ""})


def _lifetimes(session, ctx: AccessCtx, dataset_id: str, draft: dict | None) -> JSONResponse:
    from backend.services import lifetimes as lifetimes_service

    dataset, _ = access_service.fetch_readable(session, "datasets", Dataset, dataset_id, ctx)
    if dataset is None or dataset.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
    try:
        if draft is None:
            reading, source = dataset_reading.for_dataset_db(session, dataset, ctx.read_owners, ctx.hidden)
        else:
            reading, source = dataset_reading.normalize(draft, dataset.columns, require_x=False), "draft"
        out = lifetimes_service.for_dataset(dataset, reading)
    except dataset_reading.ReadingError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except lifetimes_service.LifetimesError as exc:
        # What a fit would say about these rows: shown in place of the lines.
        return JSONResponse(content={"error": client_message(exc), "lines": [], "source": source,
                                     "fit_refuses": exc.fit})
    return JSONResponse(content={**out, "source": source})


@router.get("/datasets/{dataset_id}/lifetimes")
def dataset_lifetimes(
    dataset_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    """One line per unit (or per system), read with the dataset's reading the
    way a fit reads it: where each came under observation, and how it ended
    (failed, still running, failed before, failed in a window), for the
    dataset page's Lifetimes view. Past 5,000 lines an even sample in time
    order (``sampled``); the counts are of every unit."""
    return _lifetimes(session, ctx, dataset_id, None)


@router.post("/datasets/{dataset_id}/lifetimes")
def dataset_lifetimes_draft(
    dataset_id: str,
    reading: dict = Body(..., embed=True),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """The lifetimes with a draft reading (Change, before it is saved):
    nothing is kept."""
    return _lifetimes(session, ctx, dataset_id, reading)


@router.get("/datasets/{dataset_id}/rows")
def dataset_rows(
    dataset_id: str,
    part: str = Query("life", pattern="^(life|measurements)$"),
    offset: int = Query(0, ge=0),
    limit: int = Query(200, ge=1, le=1000),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """A window of the dataset's rows (the dataset page's "Show all rows"):
    ``limit`` rows from ``offset``, with the table's columns and row count."""
    dataset, _ = access_service.fetch_readable(session, "datasets", Dataset, dataset_id, ctx)
    if dataset is None or dataset.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
    return JSONResponse(content=datasets_service.rows_window(dataset, part, offset, limit))


@router.delete("/datasets/{dataset_id}")
def delete_dataset(
    dataset_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    dataset, _ = access_service.fetch_readable(session, "datasets", Dataset, dataset_id, ctx)
    if dataset is None or dataset.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Dataset not found."})

    # Every model kind that refits from its dataset (#265: ALT, recurrent and
    # degradation models too, not only life and regression models).
    models = datasets_service.dependents_for_dataset(session, dataset_id, ctx.read_owners, ctx.hidden)
    if models:
        return JSONResponse(
            status_code=409,
            content={
                "detail": f"{datasets_service.dependents_message(models)} Delete those models first.",
                "model_count": len(models),
            },
        )

    if access_service.can_write(ctx, dataset.owner_id):
        if not datasets_service.delete_dataset(session, dataset_id, ctx.write_owner):
            return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
    elif samples_service.is_sample(dataset.owner_id) or access_service.is_shared_with(session, ctx.uid, dataset_id):
        samples_service.hide_sample(session, ctx.uid, dataset_id)
    else:
        status, payload = access_service.write_denial(ctx, dataset.owner_id)
        return JSONResponse(status_code=status, content=payload)
    return JSONResponse(content={"ok": True})


# ---- A dataset's parts: its measurements, and life data for a dataset of readings ----------

def _writable_dataset(session, dataset_id: str, ctx: AccessCtx):
    """The dataset, or the error response: not found, or not the caller's to
    change (a sample, a view-only share, a frozen team)."""
    dataset, _ = access_service.fetch_readable(session, "datasets", Dataset, dataset_id, ctx)
    if dataset is None or dataset.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
    denial = access_service.write_denial(ctx, dataset.owner_id)
    if denial:
        status, payload = denial
        return JSONResponse(status_code=status, content=payload)
    return dataset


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


@router.get("/models")
def list_models(with_correlated: bool = False, session=Depends(get_session),
                ctx: AccessCtx = Depends(get_access)) -> dict:
    """The workspace's life models. ``with_correlated``: correlated-lives models too (the
    Models page lists them; no picker of one life does)."""
    shared_by = shares_service.shared_by_map(session, ctx.uid, "models") if ctx.is_personal else {}
    return {
        "models": [
            {**_model_summary(m, ctx),
             **({"shared_by": shared_by[m.id]} if m.id in shared_by else {})}
            for m in models_service.list_models(session, ctx.list_owners, ctx.hidden, shared=set(shared_by),
                                                brief=True, with_correlated=with_correlated)
        ]
    }


@router.post("/models")
def save_model(
    name: str = Form(...),
    distribution: str = Form(...),
    file: UploadFile | None = File(default=None),
    dataset_id: str | None = Form(default=None),
    x: str | None = Form(default=None),
    c: str | None = Form(default=None),
    n: str | None = Form(default=None),
    xl: str | None = Form(default=None),
    xr: str | None = Form(default=None),
    tl: str | None = Form(default=None),
    tr: str | None = Form(default=None),
    x2: str | None = Form(default=None),
    x2_unit: str | None = Form(default=None),
    # Correlated lives: the other lives, their distributions and the copula, as JSON.
    correlated: str | None = Form(default=None),
    i: str | None = Form(default=None),
    e: str | None = Form(default=None),
    g: str | None = Form(default=None),
    group: str | None = Form(default=None),
    z: list[str] = Form(default=[]),
    formula: str | None = Form(default=None),
    unit: str | None = Form(default=None),
    offset: str | None = Form(default=None),
    zi: str | None = Form(default=None),
    lfp: str | None = Form(default=None),
    fixed: str | None = Form(default=None),
    mixture: str | None = Form(default=None),
    mixture_distribution: str | None = Form(default=None),
    how: str | None = Form(default=None),
    heuristic: str | None = Form(default=None),
    rr: str | None = Form(default=None),
    c_invert: str | None = Form(default=None),
    include_mixtures: str | None = Form(default=None),
    criterion: str | None = Form(default=None),
    frailty_family: str | None = Form(default=None),
    c_map: str | None = Form(default=None),
    u_col: str | None = Form(default=None),
    item_lives: str | None = Form(default=None),
    covariate_units: str | None = Form(default=None),
    cox: str | None = Form(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Fit and persist a model from a fit spec and either an uploaded CSV
    (``file``) or an existing saved dataset (``dataset_id``).
    ``covariate_units`` (optional, regression): a JSON object of each
    covariate's unit, ``{"temp_C": "°C"}``."""
    denied = _creation_denied(session, ctx, "models")
    if denied is not None:
        return denied
    # ``i`` (#60): an item column, for covariates that change over time.
    # e / g: the failure-mode and group columns of a competing-risks fit (#177).
    # ``group`` (#179): the Group by column of a shared-frailty model.
    mapping = {
        "x": x, "c": c, "n": n, "xl": xl, "xr": xr, "tl": tl, "tr": tr,
        "i": i, "e": e, "g": g, "group": group,
        # Two clocks: the second clock's column (its unit, x2_unit, goes in the options).
        "x2": x2,
    }
    try:
        if dataset_id:
            # Scope to the workspace principal (+samples) so the saved model
            # only ever references a dataset its own owner can re-fetch.
            dataset = datasets_service.get_dataset(session, dataset_id, owner_id=ctx.write_owner)
            if dataset is None:
                return JSONResponse(
                    status_code=404, content={"detail": "Dataset not found."}
                )
        elif file is not None:
            dataset = datasets_service.create_dataset(
                session, datasets_service.default_name(file.filename), read_upload(file), ctx.write_owner
            )
        else:
            return JSONResponse(
                status_code=422,
                content={"detail": "Provide a CSV file or a dataset_id."},
            )
        model = models_service.save_model(
            session, name, dataset, distribution, mapping, z, formula, unit,
            owner_id=ctx.write_owner,
            options=regression_diagnostics.with_cox_form(options_from_form(
                offset, zi, lfp, fixed, mixture, mixture_distribution, how, c_invert=c_invert,
                include_mixtures=include_mixtures, c_map=c_map, criterion=criterion,
            frailty_family=frailty_family, u_col=u_col, item_lives=item_lives, x2_unit=x2_unit,
            heuristic=heuristic, rr=rr, correlated=correlated,
            ), cox),
            covariate_units=covariate_units_from_form(covariate_units),
        )
        access_service.stamp_editor(session, "models", model.id, ctx)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except HTTPException:
        raise
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to save model")
        return JSONResponse(
            status_code=500, content={"detail": "Failed to save the model. The error has been logged."}
        )
    return JSONResponse(content=_model_detail(model, ctx))


@router.post("/models/from-library")
def create_from_library(record_id: str = Body(..., embed=True), name: str | None = Body(default=None, embed=True),
                        length_ft: float | None = Body(default=None, embed=True),
                        covariates: dict | None = Body(default=None, embed=True),
                        session=Depends(get_session), ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """A record of the reliability data library saved as a model in the user's models, under its
    ``covariates`` (a pipe's length, the clock and running hours a year, the demands a year for a
    probability per demand, a handbook part's environment and quality; get the record's
    ``covariates`` for the list): an exponential that keeps the record's gamma (or lognormal) on the
    rate, its 5–95% range as the interval (the spread across plants), the record id, citation and
    covariates kept. ``length_ft`` is the old name of the pipe's length. A covariate with no value
    and no default is refused in words. Counts against the model cap."""
    from backend.maintenance import library_models

    denied = _creation_denied(session, ctx, "models")
    if denied is not None:
        return denied
    try:
        model, _ = library_models.save_record_model(session, ctx.write_owner, record_id, name, owners=ctx.read_owners,
                                                    length_ft=length_ft, covariates=covariates)
        access_service.stamp_editor(session, "models", model.id, ctx)
    except ValueError as exc:  # Invalid
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    return JSONResponse(content=_model_detail(model, ctx))


@router.get("/library/used")
def library_used(session=Depends(get_session), ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """The data library records behind the user's latest models from the library."""
    from backend.maintenance import library_models

    return JSONResponse(content={"records": library_models.recently_used(session, ctx.read_owners)})


@router.post("/models/fit-with-prior")
def fit_with_prior(body: dict = Body(...), session=Depends(get_session), ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """Life data fitted with a prior (New model's "With a prior", the Library page's Use as a prior…):
    dataset_id (a saved dataset) or content (the table as CSV text: values pasted or a file),
    time_column, censor_column (0 failed, 1 still running; c_invert flips it, c_map {value: 0 | 1} maps
    other values), unit (the times' unit), distribution (exponential, weibull, lognormal), prior {kind:
    library, record_id, covariates?, shape?} (the record's covariates: a pipe's length, the clock, the
    demands a year...), {kind: model, model_id}, {kind: params, distribution, params, unit}, {kind:
    around, distribution, params, unit} or {kind: b10, b10, shape, unit}: the priors the Explorer's
    "Fit a life model…" takes, but the class's history), trust, age (adds the reliability there), need (a
    required B10: adds the chance it is met).
    Previewed (a refusal comes back as {refused}); with save true, saved as a model (counts against the
    model cap)."""
    from backend.maintenance import library_models
    from backend.services import bayes_life

    content = body.get("content")
    if content is not None:
        content = str(content).encode()
        if len(content) > config.MAX_UPLOAD_BYTES:
            return JSONResponse(status_code=413, content={"detail": "That table is over the 5 MB limit."})
    try:
        model, result = library_models.fit_dataset(
            session, ctx.read_owners, str(body.get("dataset_id") or ""), str(body.get("time_column") or ""),
            body.get("censor_column") or None, body.get("unit") or "hours", body.get("prior") or {},
            body.get("distribution") or "exponential", body.get("trust") or "guide", bool(body.get("c_invert")),
            hidden=ctx.hidden, content=content,
            c_map=body.get("c_map") if isinstance(body.get("c_map"), dict) else None, age=body.get("age"),
            need=body.get("need"))
    except KeyError:
        return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
    except ValueError as exc:
        return JSONResponse(content={"refused": client_message(exc)})
    if not body.get("save"):
        result.pop("rows", None)
        return JSONResponse(content=result)
    denied = _creation_denied(session, ctx, "models")
    if denied is not None:
        return denied
    # The user's own table and columns go with the model (not a table of
    # shortest / longest times), so a refit from it starts from the same reading.
    dataset = None
    if body.get("dataset_id"):
        dataset = datasets_service.get_dataset(session, str(body["dataset_id"]), ctx.read_owners)
    elif content is not None:
        label = str(body.get("name") or result.get("label") or "Life data").strip()[:150]
        dataset = datasets_service.create_dataset(session, f"{label}: data", content, ctx.write_owner)
    mapping = {"x": str(body.get("time_column") or ""), "c": body.get("censor_column") or ""}
    options = {"c_invert": bool(body.get("c_invert")) or None,
               "c_map": body.get("c_map") if isinstance(body.get("c_map"), dict) else None}
    doc = bayes_life.save(session, ctx.write_owner, model, result, None, body.get("name"),
                          dataset=dataset, mapping=mapping if mapping["x"] else None, options=options)
    access_service.stamp_editor(session, "models", doc.id, ctx)
    return JSONResponse(content=_model_detail(doc, ctx))


@router.post("/models/from-params")
def create_from_params(
    name: str = Body(...),
    distribution: str = Body(...),
    params: list = Body(default=[]),
    unit: str | None = Body(default=None),
    extras: dict | None = Body(default=None),
    notes: str | None = Body(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Create a parameters-only model (no data) — reliability functions and
    life metrics, but no probability plot. ``notes``: where the numbers come
    from ("Supplier's figure: data sheet DS-200"), kept with the model and
    shown as its source where it's attached. Counts against the model cap."""
    denied = _creation_denied(session, ctx, "models")
    if denied is not None:
        return denied
    if not (name or "").strip():
        return JSONResponse(status_code=422, content={"detail": "A name is required."})
    try:
        model = models_service.import_model(
            session, ctx.write_owner, name.strip(),
            distribution=distribution, unit=unit, params=params, extras=extras,
            notes=(notes or "")[:500] or None,
        )
        access_service.stamp_editor(session, "models", model.id, ctx)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    return JSONResponse(content=_model_detail(model, ctx))


@router.post("/models/{model_id}/adjust")
def adjust_model(
    model_id: str,
    hazard_ratio: float | None = Body(default=None),
    life_scale: float | None = Body(default=None),
    name: str | None = Body(default=None),
    save: bool = Body(default=False),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Adjust for conditions: the model with a known hazard ratio (``hazard_ratio`` times the hazard at
    every age, the same shape), or the ratio that makes it last ``life_scale`` times as long (a Weibull or
    an exponential only). Without ``save``: what it does, B10 and mean life before and after, nothing
    saved. With ``save``: a new model (``name``, default "<name> (×1.5 hazard)") that records this one
    and the ratio; this one is unchanged. Counts against the model cap."""
    from backend.services import model_adjust

    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    try:
        if not save:
            return JSONResponse(content=model_adjust.preview(session, model, ctx.read_owners, hazard_ratio, life_scale))
        denied = _creation_denied(session, ctx, "models")
        if denied is not None:
            return denied
        doc = model_adjust.adjust(session, model, ctx.read_owners, ctx.write_owner, hazard_ratio, life_scale, name)
        access_service.stamp_editor(session, "models", doc.id, ctx)
    except (model_adjust.AdjustError, FitError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    return JSONResponse(content=_model_detail(doc, ctx))


@router.post("/models/per-demand")
def create_per_demand(
    name: str = Body(...),
    demands: int | None = Body(default=None),
    failures: int | None = Body(default=None),
    confidence: float = Body(default=0.90),
    batches: list[dict] | None = Body(default=None),
    dataset_id: str | None = Body(default=None),
    demands_column: str | None = Body(default=None),
    failures_column: str | None = Body(default=None),
    batch_column: str | None = Body(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Create a per-demand (Binomial) model: a one-shot / protective-device
    reliability, from one demands/failures count, several ``batches``
    (``[{label, demands, failures}]``), or a dataset with one row per batch
    (``dataset_id`` + ``demands_column`` + ``failures_column``, optionally
    ``batch_column``). Bounds are exact (Clopper-Pearson) at ``confidence``;
    with zero failures the lower bound is the success-run demonstration
    (#233). Counts against the model cap."""
    denied = _creation_denied(session, ctx, "models")
    if denied is not None:
        return denied
    if not (name or "").strip():
        return JSONResponse(status_code=422, content={"detail": "A name is required."})
    try:
        if dataset_id:
            dataset, _ = access_service.fetch_readable(session, "datasets", Dataset, dataset_id, ctx)
            if dataset is None:
                return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
            if not (demands_column and failures_column):
                raise FitError("Say which columns hold the demands and the failures.")
            batches = per_demand_batches_from_df(
                datasets_service.load_dataframe(dataset), demands_column, failures_column, batch_column)
        elif batches is None and (demands is None or failures is None):
            raise FitError("Give the demands and failures, or a list of batches.")
        model = models_service.create_per_demand(session, ctx.write_owner, name.strip(), demands, failures,
                                                 confidence, batches=batches,
                                                 source_dataset_id=dataset_id or None)
        access_service.stamp_editor(session, "models", model.id, ctx)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    return JSONResponse(content=_model_detail(model, ctx))


@router.get("/models/{model_id}")
def get_model(
    model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    if model.kind == "competing_risks":
        # Saved before the 90% rule and the counts by the horizon: refitted from its data.
        from backend import competing_risks

        model.results = competing_risks.refreshed(session, model)
    detail = _model_detail(model, ctx)
    # "5 failed, 7 running" (#303), for a model saved before fits recorded it.
    split = model_split.split_for_model(session, model)
    if split is not None:
        detail["results"]["split"] = split
    return JSONResponse(content=detail)


@router.get("/models/{model_id}/used-in")
def model_used_in(
    model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    """Where a saved non-repairable model is used, by its id (so a rename keeps them): RBD blocks,
    fleet forecasts, saved analyses and, with Reliafy Maintenance, positions."""
    from backend.services import model_uses

    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    positions = None
    from backend.maintenance.access import allowed

    if allowed(ctx.user):
        from backend.maintenance import position_models
        from backend.routers import maintenance as maintenance_router

        try:
            positions = position_models.positions_using(maintenance_router.maintenance(ctx), model.id)
        except Exception:  # noqa: BLE001 - the rest of the list stands without the positions
            logger.warning("positions using model=%s failed", model.id, exc_info=True)
    return JSONResponse(content=model_uses.model_uses(session, model.id, ctx.list_owners, ctx.hidden, positions))


@router.get("/models/{model_id}/validation")
def model_validation(
    model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    """How good is this regression model? Harrell's C, the integrated Brier
    score against a covariate-free baseline and the time-dependent AUC.
    Stored at fit time; for a model saved before that, computed now from its
    dataset and cached (#176)."""
    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    if model.kind != "regression":
        return JSONResponse(status_code=422, content={"detail": "Only regression models have these scores."})
    return JSONResponse(content=models_service.ensure_validation(session, model))


@router.get("/models/{model_id}/export.py")
def export_model_python(
    model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
):
    """Download as Python: a script that refits the model with SurPyval from
    the data it was fitted to (embedded) and prints the numbers on its page.
    Free for anyone who can view the model."""
    from backend.routers.rbds import python_download
    from backend.services import model_export

    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None or model.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    try:
        filename, source = model_export.export_python(session, model)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to export model %s as Python", model_id)
        return JSONResponse(status_code=500,
                            content={"detail": "Couldn't build the script. The error has been logged."})
    return python_download(filename, source)


@router.put("/models/{model_id}/fit")
def update_model_fit(
    model_id: str,
    distribution: str = Body(...),
    mapping: dict = Body(default={}),
    covariates: list[str] = Body(default=[]),
    formula: str | None = Body(default=None),
    unit: str | None = Body(default=None),
    offset: bool = Body(default=False),
    zi: bool = Body(default=False),
    lfp: bool = Body(default=False),
    fixed: dict | None = Body(default=None),
    mixture: int = Body(default=0),
    mixture_distribution: str | None = Body(default=None),
    how: str | None = Body(default=None),
    c_invert: bool = Body(default=False),
    include_mixtures: bool = Body(default=False),
    criterion: str | None = Body(default=None),
    frailty_family: str | None = Body(default=None),
    c_map: dict | None = Body(default=None),
    u_col: str | None = Body(default=None),
    covariate_units: dict | None = Body(default=None),
    cox: dict | None = Body(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Refit a saved model in place with an edited fit spec (same dataset).
    ``covariate_units`` omitted keeps the model's covariate units."""
    existing, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if existing is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    denial = access_service.write_denial(ctx, existing.owner_id)
    if denial:
        status, payload = denial
        return JSONResponse(status_code=status, content=payload)
    options = {"offset": offset, "zi": zi, "lfp": lfp, "fixed": fixed or None,
               "mixture": mixture, "mixture_distribution": mixture_distribution,
               "how": how, "c_invert": bool(c_invert), "include_mixtures": bool(include_mixtures),
               "criterion": criterion or None, "frailty_family": frailty_family or None,
               "c_map": c_map or None, "cox": cox or None, "u_col": u_col or None}
    try:
        model = models_service.update_fit(
            session, model_id, existing.owner_id, distribution,
            {k: (v or None) for k, v in mapping.items()},
            covariates, formula, unit,
            options if any(options.values()) else None,
            covariate_units=covariate_units,
        )
        access_service.stamp_editor(session, "models", model.id, ctx)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except models_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    return JSONResponse(content=_model_detail(model, ctx))


@router.put("/models/{model_id}/params")
def update_model_params(
    model_id: str,
    distribution: str = Body(...),
    params: list = Body(default=[]),
    unit: str | None = Body(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Change a model saved from parameters as a new version (same id): a typed-in figure or unit put
    right; the version it replaces is kept (spec.versions, spec.version counts up)."""
    existing, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if existing is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    denial = access_service.write_denial(ctx, existing.owner_id)
    if denial:
        status, payload = denial
        return JSONResponse(status_code=status, content=payload)
    try:
        model = models_service.update_params(session, model_id, existing.owner_id, distribution, params, unit)
        access_service.stamp_editor(session, "models", model.id, ctx)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except models_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    return JSONResponse(content=_model_detail(model, ctx))


@router.patch("/models/{model_id}")
def rename_model(
    model_id: str,
    name: str = Body(..., embed=True),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    existing, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if existing is not None:
        denial = access_service.write_denial(ctx, existing.owner_id)
        if denial:
            status, payload = denial
            return JSONResponse(status_code=status, content=payload)
    try:
        model = models_service.rename_model(session, model_id, name, ctx.write_owner)
        access_service.stamp_editor(session, "models", model.id, ctx)
    except models_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    return JSONResponse(content=_model_detail(model, ctx))


@router.delete("/models/{model_id}")
def delete_model(
    model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    model, via_share = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None or model.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})

    if access_service.can_write(ctx, model.owner_id):
        try:
            models_service.delete_model(session, model_id, ctx.write_owner)
        except models_service.ModelNotFound:
            return JSONResponse(status_code=404, content={"detail": "Model not found."})
    elif samples_service.is_sample(model.owner_id) or access_service.is_shared_with(session, ctx.uid, model_id):
        # Samples and shared-with-me artifacts aren't really deleted — just
        # hidden for this user.
        samples_service.hide_sample(session, ctx.uid, model_id)
    else:
        status, payload = access_service.write_denial(ctx, model.owner_id)
        return JSONResponse(status_code=status, content=payload)
    return JSONResponse(content={"ok": True})


@router.post("/models/{model_id}/evaluate")
def evaluate_model(
    model_id: str,
    values: dict = Body(default={}),
    x_min: float | None = None,
    x_max: float | None = None,
    at: list[float] | None = Query(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """A saved model's functions at covariate ``values`` over its grid (or
    ``x_min``..``x_max``), or with ``at`` (repeatable) at exactly those times:
    the calculator's answer, never read off the plotted grid."""
    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    try:
        return JSONResponse(
            content=models_service.evaluate(
                session, model_id, values, [*ctx.read_owners, model.owner_id],
                x_min=x_min, x_max=x_max, at=at,
            )
        )
    except models_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})


@router.post("/models/{model_id}/confidence")
def confidence_model(
    model_id: str,
    params: dict = Body(default={}),
    x_min: float | None = None,
    x_max: float | None = None,
    at: list[float] | None = Query(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Confidence bounds of a saved model's reliability function, at a
    configurable significance level and bound (two-sided / lower / upper),
    over its grid or with ``at`` at exactly those times."""
    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    try:
        return JSONResponse(
            content=models_service.confidence(
                session, model_id, params, [*ctx.read_owners, model.owner_id],
                x_min=x_min, x_max=x_max, at=at,
            )
        )
    except models_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    except (FitError, ValueError, TypeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})


@router.post("/models/{model_id}/life")
def life_model(
    model_id: str,
    body: dict = Body(default={}),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """A saved model's B-lives and MTTF with one-sided lower bounds at
    ``confidence`` — or, with ``reliability`` [R, ...], the time at each
    reliability with its ``bound`` (#288)."""
    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    try:
        return JSONResponse(
            content=models_service.life(session, model_id, body, [*ctx.read_owners, model.owner_id])
        )
    except models_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    except (FitError, ValueError, TypeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc, "Invalid life request.")})


@router.post("/models/{model_id}/at-rate")
def model_at_rate(
    model_id: str,
    body: dict = Body(default={}),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """A saved model on two clocks for a unit used at ``rate`` (its second clock per unit
    of the first: starts per hour, landings per flight hour; the fleet's typical rate when
    left out): its B-lives with 90% one-sided
    lower bounds, the curve with its band, and, with ``times`` or ``reliability``, the
    calculator's answers there. Free."""
    from backend import two_clocks

    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None or model.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    if model.kind != two_clocks.KIND:
        return JSONResponse(status_code=422, content={"detail": "Only a model on two clocks takes a usage "
                                                                "rate."})
    try:
        live = models_service.two_clock_live(session, model, [*ctx.read_owners, model.owner_id])
        body = {**(body or {}), "default_rate": (model.results or {}).get("default_rate")}
        return JSONResponse(content=two_clocks.answer(live, body, (model.results or {}).get("unit") or ""))
    except models_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    except (FitError, ValueError, TypeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc, "Invalid usage rate.")})


@router.post("/models/{model_id}/joint-reliability")
def model_joint_reliability(
    model_id: str,
    body: dict = Body(default={}),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """A saved correlated-lives model's joint reliability at ``{"at": [t1, t2, ...]}``, one
    time per life in the lives' order: the chance every life survives its own time with its
    90% one-sided lower bound, each life's own reliability and their product. Free."""
    from backend import correlated_lives

    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None or model.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    if model.kind != correlated_lives.KIND:
        return JSONResponse(status_code=422, content={"detail": "Only a correlated-lives model has a joint "
                                                                "reliability."})
    try:
        live = models_service.live_model(session, model, [*ctx.read_owners, model.owner_id])
        return JSONResponse(content=correlated_lives.joint_for(live, body))
    except models_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    except (FitError, ValueError, TypeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc, "Invalid times.")})


@router.post("/models/{model_id}/gof-test")
def gof_test_model(
    model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    """The Anderson-Darling goodness-of-fit test (backend.gof_test) of a saved non-repairable model on its
    own data, with its bootstrap p-value: asked for on its own, never inside a fit (it refits the model, capped
    by time, and says how many refits it used). Saves nothing."""
    from backend import gof_test

    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    if model.kind != "distribution" or (model.results or {}).get("no_finite_maximum"):
        return JSONResponse(status_code=422, content={
            "detail": "The goodness-of-fit test is for a single distribution fitted with a finite maximum."})
    try:
        entry = models_service.live_entry_with_data(session, model_id, [*ctx.read_owners, model.owner_id]) or {}
    except (models_service.ModelNotFound, FitError):
        entry = {}
    out = gof_test.test(entry.get("model"))
    if out is None:
        return JSONResponse(status_code=422, content={
            "detail": "This model can't be tested: it needs its data, and a single fitted distribution."})
    return JSONResponse(content=out)


@router.post("/models/{model_id}/likelihood-contour")
def likelihood_contour_model(
    model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    """The Diagnostics tab's likelihood contour of a saved two-parameter distribution
    (backend.likelihood_contour): the log-likelihood over a grid of its two parameters with the 90% joint
    region's boundary. Worked out on asking; saves nothing. ``{"available": False, "reason"}`` when the model
    has none (one parameter or more than two, no data, an open region)."""
    from backend import likelihood_contour

    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None or model.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    if model.kind != "distribution" or (model.results or {}).get("no_finite_maximum"):
        return JSONResponse(content=likelihood_contour._refusal(likelihood_contour.NOT_TWO))
    try:
        entry = models_service.live_entry_with_data(session, model_id, [*ctx.read_owners, model.owner_id]) or {}
    except (models_service.ModelNotFound, FitError):
        entry = {}
    return JSONResponse(content=likelihood_contour.contour(entry.get("model")))


@router.post("/models/{model_id}/compare")
def compare_model(
    model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    """Best fit's ranking of every plain distribution on a saved non-repairable model's
    own data (#293), best first: a fitted distribution or a Royston-Parmar spline.
    Saves nothing."""
    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    # A Royston-Parmar spline (kind "flexible") is compared on its own data
    # too: its AIC sits beside the plain distributions' (the Diagnostics tab).
    if model.kind not in ("distribution", "flexible"):
        return JSONResponse(status_code=422, content={
            "detail": "Only a fitted life distribution can be compared with the others."})
    try:
        return JSONResponse(content=models_service.compare(session, model))
    except models_service.ModelNotFound:
        return JSONResponse(status_code=422, content={
            "detail": "This model's dataset is gone, so there's nothing to compare on."})
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})


def _stress_strength_saved(session, ctx: AccessCtx, mid: str, label: str):
    """A saved model the caller can read, as one side of the Calculator's Stress-strength
    (ModelNotFound(label) when it isn't there or isn't theirs)."""
    from backend.services import stress_strength as ss

    model, _ = access_service.fetch_readable(session, "models", Model, mid, ctx)
    if model is None or model.id in ctx.hidden:
        raise models_service.ModelNotFound(label)
    try:
        entry = models_service.get_live_model(session, model.id, [*ctx.read_owners, model.owner_id])
    except FitError:
        entry = None
    return ss.saved_side(model, entry)


def _stress_strength_sides(session, ctx: AccessCtx, model_id: str, body: dict):
    """The (strength, stress) sides for the Calculator's Stress-strength: the open model in ``role``
    ("strength", the default, or "stress") and the other side as ``other_model_id`` (a saved
    model) or ``other`` ({distribution_id, params}: typed in, in the open model's unit). Answers a
    JSONResponse instead when something is missing or not allowed."""
    from backend.services import stress_strength as ss

    body = body or {}
    role = body.get("role") or "strength"
    if role not in ss.ROLES:
        return JSONResponse(status_code=422, content={"detail": "role must be strength or stress."})

    def side_of(mid: str, label: str):
        return _stress_strength_saved(session, ctx, mid, label)

    try:
        mine = side_of(model_id, "open")
        other_id, typed = body.get("other_model_id"), body.get("other")
        if other_id:
            other = side_of(str(other_id), "other")
        elif isinstance(typed, dict) and typed.get("distribution_id"):
            other = ss.typed_side(str(typed["distribution_id"]), typed.get("params") or [], mine.unit)
        else:
            return JSONResponse(status_code=422, content={
                "detail": f"Pick the {'stress' if role == 'strength' else 'strength'} model, or type its "
                          "parameters."})
    except models_service.ModelNotFound as exc:
        which = "This model" if str(exc).strip("'") == "open" else "The other model"
        return JSONResponse(status_code=404, content={"detail": f"{which} wasn't found."})
    except ss.StressStrengthError as exc:
        return JSONResponse(status_code=422, content={"detail": str(exc)})
    return (mine, other) if role == "strength" else (other, mine)


def _stress_strength_over_age(session, ctx: AccessCtx, model_id: str, body: dict):
    """``(rows, stress)`` for a strength that changes with age: ``strength_by_age`` lists
    ``{age, this_model: true}`` (the open model, when it is the strength), ``{age, model_id}`` (a
    saved model) or ``{age, distribution_id, params}`` (typed in, in the open model's unit). The
    stress is the open model (``role`` "stress") or ``other_model_id`` / ``other``. Answers a
    JSONResponse instead when something is missing or not allowed."""
    from backend.services import stress_strength as ss

    role = body.get("role") or "strength"
    if role not in ss.ROLES:
        return JSONResponse(status_code=422, content={"detail": "role must be strength or stress."})
    listed = body.get("strength_by_age")
    if not isinstance(listed, list):
        return JSONResponse(status_code=422, content={"detail": "strength_by_age must be a list of ages."})

    def side_of(mid: str, label: str):
        return _stress_strength_saved(session, ctx, mid, label)

    try:
        mine = side_of(model_id, "open")
        if role == "stress":
            stress = mine
        else:
            other_id, typed = body.get("other_model_id"), body.get("other")
            if other_id:
                stress = side_of(str(other_id), "other")
            elif isinstance(typed, dict) and typed.get("distribution_id"):
                stress = ss.typed_side(str(typed["distribution_id"]), typed.get("params") or [], mine.unit)
            else:
                return JSONResponse(status_code=422, content={
                    "detail": "Pick the stress model, or type its parameters."})
        rows = []
        for row in listed[:ss.MAX_AGES + 1]:
            if not isinstance(row, dict):
                raise ss.StressStrengthError("Each age needs its age and its strength model.")
            try:
                age = float(row.get("age"))
            except (TypeError, ValueError):
                raise ss.StressStrengthError("Each age must be a number, 0 or more.") from None
            if row.get("this_model"):
                if role == "stress":
                    raise ss.StressStrengthError(
                        "This model is the stress, so it can't also be a strength: type each age's strength.")
                side = mine
            elif row.get("model_id"):
                side = side_of(str(row["model_id"]), "other")
            elif row.get("distribution_id"):
                side = ss.typed_side(str(row["distribution_id"]), row.get("params") or [], mine.unit)
            else:
                raise ss.StressStrengthError(f"Give the strength's model at age {age:g}.")
            rows.append(ss.AgedSide(age=age, side=side))
    except models_service.ModelNotFound as exc:
        which = "This model" if str(exc).strip("'") == "open" else "The other model"
        return JSONResponse(status_code=404, content={"detail": f"{which} wasn't found."})
    except ss.StressStrengthError as exc:
        return JSONResponse(status_code=422, content={"detail": str(exc)})
    return rows, stress


def _over_age_args(body: dict) -> dict:
    return {"n_loads": body.get("n_loads", 1), "target_failure": body.get("target_failure", 0.01),
            "age_unit": str(body.get("age_unit") or "")}


@router.post("/models/{model_id}/stress-strength")
def stress_strength_model(
    model_id: str,
    body: dict = Body(default={}),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """The Calculator's Stress-strength: the chance a part's strength beats the stress it sees
    (over ``n_loads`` loads, default 1), with its 90% one-sided lower bound where both models have
    a fitted covariance. The two models must share a unit. With ``strength_by_age`` (the strength
    at two ages or more, ``_stress_strength_over_age``), the chance at each age and the age at
    which the chance of failing reaches ``target_failure`` (default 0.01). Exact or numerical, so
    Free; saves nothing."""
    from backend.services import stress_strength as ss

    body = body or {}
    if "strength_by_age" in body:
        aged = _stress_strength_over_age(session, ctx, model_id, body)
        if isinstance(aged, JSONResponse):
            return aged
        try:
            return JSONResponse(content=ss.answer_over_age(*aged, **_over_age_args(body)))
        except ss.StressStrengthError as exc:
            return JSONResponse(status_code=422, content={"detail": str(exc)})
    sides = _stress_strength_sides(session, ctx, model_id, body)
    if isinstance(sides, JSONResponse):
        return sides
    try:
        return JSONResponse(content=ss.answer(*sides, body.get("n_loads", 1)))
    except ss.StressStrengthError as exc:
        return JSONResponse(status_code=422, content={"detail": str(exc)})


@router.post("/models/{model_id}/stress-strength/export.py")
def stress_strength_python(
    model_id: str,
    body: dict = Body(default={}),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
):
    """Download as Python for the Calculator's Stress-strength: a RePyability script that
    rebuilds both models and prints the numbers the section shows. Free."""
    from backend.routers.rbds import python_download
    from backend.services import stress_strength as ss

    body = body or {}
    try:
        if "strength_by_age" in body:
            aged = _stress_strength_over_age(session, ctx, model_id, body)
            if isinstance(aged, JSONResponse):
                return aged
            filename, source = ss.export_python_over_age(*aged, **_over_age_args(body))
        else:
            sides = _stress_strength_sides(session, ctx, model_id, body)
            if isinstance(sides, JSONResponse):
                return sides
            filename, source = ss.export_python(*sides, body.get("n_loads", 1))
    except ss.StressStrengthError as exc:
        return JSONResponse(status_code=422, content={"detail": str(exc)})
    return python_download(filename, source)
