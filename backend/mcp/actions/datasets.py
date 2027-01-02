"""Datasets: listing, uploading, adding and removing measurements, splitting, and reading rows.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
from typing import Annotated, Any, Literal, Optional

import numpy as np
import pandas as pd
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend.optional import noted
from backend import fitting
from backend.fitting import FitError
from backend.library import entries as lib_entries
from backend.services import dataset_reading
from backend.services import datasets as datasets_service
from backend.services import samples as samples_service
from backend.services import uploads as uploads_service

from backend.mcp.context import _db, _finite, _url
from backend.mcp.plans import Refusal, _cap, _pro_only_message

from backend.mcp.actions.fitting import _FitCensorCol
from backend.mcp.actions.joint import _JointCol
from backend.mcp.actions.library import _own_library
from backend.mcp.actions.uploads import _upload_table
from backend.mcp import auth as _auth


# ---------------------------------------------------------------------------
# Datasets
# ---------------------------------------------------------------------------

def list_datasets(ctx: Context) -> dict[str, Any]:
    """Saved datasets with their columns and row counts (and their measurements, where added)."""
    user, db = _auth._caller(ctx), _db()
    datasets = datasets_service.list_datasets(db, user["uid"])
    lasts = datasets_service.last_mappings(db, _auth._owners(user["uid"]), datasets)
    return {"datasets": [
        {"id": d.id, "name": d.name, "n_rows": d.n_rows, "columns": [c["name"] for c in d.columns],
         **datasets_service.dataset_tags(d, lasts.get(d.id)),
         **({"measurements": {"n_rows": d.measurements.n_rows,
                              "columns": [c["name"] for c in d.measurements.columns]}}
            if d.measurements is not None else {}),
         "created_at": d.created_at.isoformat(), "url": _url(f"/data/{d.id}")}
        for d in datasets
    ]}


# ---- change dataset_add_measurements / remove_measurements / split -------------------------

def _owned_dataset(db, uid: str, dataset_id: str):
    ds = datasets_service.get_dataset(db, dataset_id, _auth._owners(uid))
    if ds is None:
        raise ToolError("Dataset not found.")
    if samples_service.is_sample(ds.owner_id):
        raise ToolError(f"“{ds.name}” is a shared sample dataset, not yours — it can't be changed.")
    return ds


def _dataset_parts(ds) -> dict[str, Any]:
    out: dict[str, Any] = {"dataset_id": ds.id, "name": ds.name, "n_rows": ds.n_rows,
                           "columns": [c["name"] for c in ds.columns], **datasets_service.dataset_tags(ds),
                           "url": _url(f"/data/{ds.id}")}
    if ds.measurements is not None:
        out["measurements"] = {"n_rows": ds.measurements.n_rows,
                               "columns": [c["name"] for c in ds.measurements.columns],
                               "preview": _preview_part(ds.measurements)}
    return out


def _preview_part(part) -> dict:
    return fitting.preview(bytes(part.data), 5)


def add_measurements(
    ctx: Context,
    dataset_id: Annotated[str, Field(description="One of the user's own dataset ids (list kind datasets).")],
    csv: Annotated[Optional[str], Field(min_length=1, description=(
        "The readings as CSV text, header row first: unit id, age since new, value (more reading columns are "
        "fine)."))] = None,
    upload_id: Annotated[Optional[str], Field(description=(
        "Instead of csv: a file sent through change upload_create (CSV/TSV, or an .xlsx workbook with sheet)."))] = None,
    from_dataset_id: Annotated[Optional[str], Field(description=(
        "Instead of csv: a dataset whose table is the readings; its table is copied in (it stays as it is)."))] = None,
    sheet: Annotated[Optional[str], Field(description="With an .xlsx upload_id: the sheet to read.")] = None,
    no_header: Annotated[Optional[bool], Field(description=(
        "True if the first row is data, not column names; omit to guess."))] = None,
) -> dict[str, Any]:
    """Add or replace a dataset's measurements (readings: unit id, age since new, value) from csv, an upload_id
    or from_dataset_id (its table copied in). Refused while a model reads them."""
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    given = [k for k, v in (("csv", csv), ("upload_id", upload_id), ("from_dataset_id", from_dataset_id)) if v]
    if len(given) != 1:
        raise ToolError("Give the readings one way: csv (text), upload_id (a file sent through change upload_create) or "
                        "from_dataset_id (a dataset's table).")
    ds = _owned_dataset(db, uid, dataset_id)
    used = datasets_service.measurements_dependents(db, ds.id, _auth._owners(uid))
    if ds.measurements is not None and used:
        raise ToolError(f"{datasets_service.dependents_message(used)} Those models read these measurements: delete "
                        "them first (change model_delete), or add the new readings to a new dataset.")
    upload = None
    try:
        if from_dataset_id:
            source = datasets_service.get_dataset(db, from_dataset_id, _auth._owners(uid))
            if source is None:
                raise ToolError("from_dataset_id: dataset not found.")
            if source.id == ds.id:
                raise ToolError("from_dataset_id is the dataset itself: its measurements must be another table.")
            csv_bytes = bytes(source.data)
        else:
            if upload_id is not None:
                upload, text, sheet_header = _upload_table(db, uid, upload_id, sheet, 0 if no_header else None)
                apply = False
            else:
                text = csv
                apply = datasets_service.pasted_header_guess(text) == 0 if no_header is None else bool(no_header)
            csv_bytes = datasets_service.normalize_pasted(text, apply)
        ds = datasets_service.set_measurements(db, ds, csv_bytes, uid)
    except FitError as exc:
        raise ToolError(str(exc)) from None
    if upload is not None:
        uploads_service.delete(db, upload["_id"])
    return {"added": True, **_dataset_parts(ds)}


def remove_measurements(
    ctx: Context,
    dataset_id: Annotated[str, Field(description="One of the user's own dataset ids (list kind datasets).")],
) -> dict[str, Any]:
    """Take the measurements off a dataset (its life data stays); refused while a model reads them."""
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    ds = _owned_dataset(db, uid, dataset_id)
    if ds.measurements is None:
        raise ToolError("This dataset has no measurements.")
    used = datasets_service.measurements_dependents(db, ds.id, _auth._owners(uid))
    if used:
        raise ToolError(f"{datasets_service.dependents_message(used)} Those models read these measurements: delete "
                        "them first (change model_delete).")
    try:
        ds = datasets_service.remove_measurements(db, ds, uid)
    except FitError as exc:
        raise ToolError(str(exc)) from None
    return {"removed": True, **_dataset_parts(ds)}


def split_dataset(
    ctx: Context,
    dataset_id: Annotated[str, Field(description="One of the user's own dataset ids (list kind datasets).")],
    unit_column: _JointCol = None,
    age_column: _JointCol = None,
    censor_column: _FitCensorCol = None,
    life_columns: Annotated[Optional[list[str]], Field(description=(
        "Columns that describe the unit (constant along its rows: covariates); guessed when omitted."))] = None,
    measurement_columns: Annotated[Optional[list[str]], Field(description=(
        "The reading columns (they change along a unit's rows); guessed when omitted."))] = None,
) -> dict[str, Any]:
    """Split a dataset whose one table holds life data and readings (the flag filled in once per unit) into
    its two parts, in place; columns guessed."""
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    ds = _owned_dataset(db, uid, dataset_id)
    plan = {k: v for k, v in (("unit", unit_column), ("age", age_column), ("censor", censor_column),
                              ("life_columns", life_columns), ("measurement_columns", measurement_columns))
            if v is not None} or None
    try:
        ds, plan = datasets_service.split_dataset(db, ds, uid, plan)
    except FitError as exc:
        raise ToolError(str(exc)) from None
    return {"split": {k: plan.get(k) for k in ("unit", "age", "censor", "life_columns", "measurement_columns",
                                               "n_units", "n_readings", "n_without_outcome")},
            **_dataset_parts(ds)}


def _col(what: str):
    return Annotated[Optional[str], Field(description=f"The column holding {what}.")]


_RX = _col("x, the value when each unit failed or was removed (hours, cycles, km…)")
_RXL = _col("the start of x's range (where x is blank), with xr_col")
_RXR = _col("the end of x's range (where x is blank), with xl_col")
_RC = _col("the status: failed or still running (0 = failed, 1 = still running, -1, 2; or words with c_meanings)")
_RN = _col("how many units each row stands for")
_RTL = _col("late entry: each row observed only from this value")
_RTR = _col("each row observed only up to this value")
_RI = _col("which item (unit, pump, tag) each row belongs to")
_RM = _col("a measured value (readings)")
_RE = _col("each failure's mode (the state entered, for multi-state data)")
_RS = _col("the state the unit was in during the row (multi-state data; kept, not yet used by a model)")
_RX2 = _col("a second clock: a second measure of use beside x (starts, cycles, landings), for *_two_clock fits")
_RX2Unit = Annotated[Optional[str], Field(description="x2_col's unit, plural (cycles, landings); default from its name.")]
_RZ = Annotated[Optional[list[str]], Field(description=(
    "The covariates (Z). Omit for the default: every column not given a role, less ids, dates, free text and "
    "one-value columns."))]
_RNotUsed = Annotated[Optional[list[str]], Field(description="Columns read as nothing (not covariates).")]
_RMeanings = Annotated[Optional[dict[str, int]], Field(description=(
    "What each value of c_col means: {value: 0 failed | 1 still running | -1 | 2}, e.g. "
    "{\"Failed\": 0, \"Running\": 1}. 0/1 codes need none (c_invert flips a 1 = failed column)."))]
_RInvert = Annotated[Optional[bool], Field(description="c_col's 0/1 codes use 1 = failed.")]
_RAllFailed = Annotated[Optional[bool], Field(description="No status column: every row is a failure.")]
_ROneStream = Annotated[Optional[bool], Field(description="No i column: every row is one stream of events (one system).")]
_RUnit = Annotated[Optional[str], Field(description="x's unit (hours, cycles, km, any unit).")]
_RMUnit = Annotated[Optional[str], Field(description="m's unit (mm, %, mm/s…).")]
_RRecordEnd = Annotated[Optional[float], Field(gt=0, description=(
    "Repairable data: where observation stopped, one number in x's unit (90000 fleet hours). Later fits use "
    "it as the end of test unless they give their own; a column of ends is tr_col."))]
_RZUnits = Annotated[Optional[dict[str, str]], Field(description="Units of covariates, {column: unit} (optional).")]


def _reading_given(**kw) -> dict:
    """The reading fields a call named (None left out), in the reading's keys."""
    keys = {"x_col": "x", "xl_col": "xl", "xr_col": "xr", "c_col": "c", "n_col": "n", "tl_col": "tl",
            "tr_col": "tr", "i_col": "i", "m_col": "m", "e_col": "e", "s_col": "s", "z_cols": "z", "not_used": "not_used",
            "c_meanings": "c_map", "c_invert": "c_invert", "all_failed": "all_failed", "one_stream": "one_stream", "unit": "unit",
            "m_unit": "m_unit", "z_units": "z_units", "x2_col": "x2", "x2_unit": "x2_unit", "record_end": "record_end"}
    return {keys[k]: v for k, v in kw.items() if v is not None}


def _reading_out(reading: dict, source: str) -> dict:
    """A reading for an MCP caller: its fields with words, and where it came from."""
    keep = {k: v for k, v in reading.items() if v not in ("", None, [], {}, False) and k != "guessed"}
    return {**keep, "source": source, "summary": dataset_reading.summary(reading)}


def upload_dataset(
    ctx: Context,
    name: Annotated[str, Field(min_length=1, description="A short name for the dataset.")],
    csv: Annotated[Optional[str], Field(min_length=1, description=(
        "The CSV text, header row first. Tab- or semicolon-separated pastes are accepted too. For a file, "
        "use upload_id instead."))] = None,
    upload_id: Annotated[Optional[str], Field(description=(
        "Instead of csv: a file sent through change upload_create (CSV/TSV, or an .xlsx workbook with sheet)."))] = None,
    notation: Annotated[Optional[str], Field(min_length=1, description=(
        "Instead of csv: small data typed as text in SurPyval's notation, entries separated by commas: 120 failed "
        "at 120, 1000+ still running at 1000, [400, 450] failed between, <50 failed before 50, 3*200 three alike, "
        "12 | (2, 50] observed only within (2, 50]; or one unit's history per line (P1: 120, 310, 1000+) for "
        "repairable data. Saved as the CSV of the same data (columns x or xl/xr, c, n, tl, tr, i) with its "
        "reading; needs unit. guide(action='change.dataset_upload') has the grammar."))] = None,
    sheet: Annotated[Optional[str], Field(description=(
        "With an .xlsx upload_id: the sheet to read (needed when the workbook has several; get kind upload "
        "lists them)."))] = None,
    no_header: Annotated[Optional[bool], Field(description=(
        "True if the first row is data, not column names; omit to guess."))] = None,
    dataset_col: Annotated[Optional[str], Field(description=(
        "Split the sheet by this column: one dataset per value, named \"<name> – <value>\", the column "
        "itself left out; rows with no value are left out. Returns datasets, a list."))] = None,
    x_col: _RX = None, xl_col: _RXL = None, xr_col: _RXR = None, c_col: _RC = None, n_col: _RN = None,
    tl_col: _RTL = None, tr_col: _RTR = None, i_col: _RI = None, m_col: _RM = None, e_col: _RE = None,
    s_col: _RS = None, x2_col: _RX2 = None, x2_unit: _RX2Unit = None,
    z_cols: _RZ = None, not_used: _RNotUsed = None, c_meanings: _RMeanings = None, c_invert: _RInvert = None,
    all_failed: _RAllFailed = None, one_stream: _ROneStream = None, unit: _RUnit = None, m_unit: _RMUnit = None, z_units: _RZUnits = None,
    record_end: _RRecordEnd = None,
    library_id: Annotated[Optional[str], Field(max_length=64, description=(
        "Also add every dataset made (each part of a split too) to this library of the user's, as snapshots: "
        "all or nothing."))] = None,
    layout: Annotated[Optional[Literal["warranty", "warranty_age"]], Field(description=(
        "With csv or upload_id: the table is a warranty table (Nevada chart), one row per shipment: its label, "
        "units shipped, then its returns in each period. warranty: the columns are calendar periods (the "
        "staircase, each shipment one column further right); warranty_age: the columns are periods in "
        "service. Saved as Non-repairable life data (returns interval censored in their period, survivors "
        "right censored at their age); needs unit (one period: months…); no column arguments."))] = None,
) -> dict[str, Any]:
    """Save a dataset from CSV text (csv) or a file sent with change upload_create (upload_id; an .xlsx
    needs sheet), with its reading (which column is x, c, n, …, Z); returns its id, columns, a preview and
    the reading. Columns not named are guessed and the reading says so. Censoring: 0 = failed, 1 = running."""
    user, db = _auth._caller(ctx), _db()
    if notation is not None:
        return _upload_notation(ctx, user, db, name, notation, unit, library_id,
                                bool(csv is not None or upload_id is not None or (dataset_col or "").strip()))
    if (csv is None) == (upload_id is None):
        raise ToolError("Give either csv (text), upload_id (a file sent through change upload_create) or notation "
                        "(typed lives) — exactly one.")
    if layout is not None:
        return _upload_warranty(user, db, name, csv, upload_id, sheet, layout, unit, library_id,
                                [k for k, v in (("dataset_col", dataset_col), ("no_header", no_header), ("x_col", x_col),
                                                ("xl_col", xl_col), ("xr_col", xr_col), ("c_col", c_col),
                                                ("n_col", n_col), ("z_cols", z_cols)) if v is not None])
    if library_id and user.get("mcp_plan", "pro") != "pro":
        raise Refusal(_pro_only_message("change.library_add"), "pro_only")
    lib = _own_library(db, user["uid"], library_id) if library_id else None
    split = (dataset_col or "").strip()
    if not split:
        _cap(db, user, "datasets", "datasets")
    upload, sheet_header = None, None
    if upload_id is not None:
        upload, text, sheet_header = _upload_table(db, user["uid"], upload_id, sheet, 0 if no_header else None)
    else:
        text = csv
    # The header row, guessed as the app does (#434): a sheet's as it's
    # converted (0 = none), text's from a first row of only numbers.
    hint = None
    if sheet_header is not None:
        guess, apply = sheet_header, False
        if guess == 0 and no_header is None:
            hint = _SHEET_HEADER_HINT
    else:
        guess = datasets_service.pasted_header_guess(text)
        apply = guess == 0 if no_header is None else bool(no_header)
        if apply and no_header is None:
            hint = fitting.HEADER_HINT
    data = datasets_service.normalize_pasted(text, apply)
    given = _reading_given(x_col=x_col, xl_col=xl_col, xr_col=xr_col, c_col=c_col, n_col=n_col, tl_col=tl_col,
                           tr_col=tr_col, i_col=i_col, m_col=m_col, e_col=e_col, s_col=s_col, z_cols=z_cols,
                           not_used=not_used, c_meanings=c_meanings, c_invert=c_invert, all_failed=all_failed, one_stream=one_stream,
                           unit=unit, m_unit=m_unit, z_units=z_units, x2_col=x2_col, x2_unit=x2_unit, record_end=record_end)
    reading = _upload_reading(data, given, split)
    if split:
        return _split_upload(db, user, name.strip(), data, split, upload, guess, hint, reading, lib)
    try:
        ds, reused = datasets_service.create_or_reuse(db, name.strip(), data, user["uid"], reading=reading,
                                                      keep_reading=bool(reading.get("guessed")))
    except dataset_reading.ReadingError as exc:
        raise ToolError(str(exc)) from None
    added = _upload_into_library(db, user["uid"], lib, [(ds, reused)])
    if upload is not None:
        uploads_service.delete(db, upload["_id"])
    reading_out = _reading_out(*dataset_reading.for_dataset(ds))
    out = {"id": ds.id, "name": ds.name, "n_rows": ds.n_rows, "columns": [c["name"] for c in ds.columns],
           "preview": datasets_service.preview_rows(ds, 5), "url": _url(f"/data/{ds.id}"),
           "header_guess": guess,
           "reading": reading_out, **_upload_row_notes(ds, reading_out)}
    if hint:
        out["hint"] = hint
    if added:
        out["library"] = added
    return out


def _upload_row_notes(ds, reading: dict) -> dict:
    """What an upload says about its rows (DSC-J06): wholly blank rows skipped, number columns a few
    cells keep from reading, and ``problem_rows``, every row of the time column (x) a fit can't take
    as it is ({row, column, value, problem: blank | not a number | below 0}, rows from 1 under the
    header), with ``problem_note`` saying what to do. Empty keys left out."""
    try:
        df = datasets_service.load_dataframe(ds)
    except Exception:  # noqa: BLE001 - the upload is saved; these are notes
        noted("mcp.actions.datasets._upload_row_notes")
        return {}
    out: dict[str, Any] = {}
    if df.attrs.get("blank_rows"):
        out["blank_rows"] = int(df.attrs["blank_rows"])
    if df.attrs.get("bad_numbers"):
        out["bad_numbers"] = dict(df.attrs["bad_numbers"])
    x = reading.get("x")
    problems = fitting.time_row_problems(df, x) if x and not (reading.get("xl") or reading.get("xr")) else []
    if problems:
        out["problem_rows"] = problems
        out["problem_note"] = (fitting.missing_times_message(problems)
                               or "Below 0 in the time column: only a distribution over the whole number line "
                                  "(Normal, Logistic, Gumbel) takes these rows. Correct them in the file, or "
                                  "leave them out.")
    return out


def _upload_notation(ctx, user, db, name: str, text: str, unit: Optional[str], library_id: Optional[str],
                     other_source: bool) -> dict[str, Any]:
    """upload_dataset with notation: the typed text read with SurPyval, saved as the CSV of the same data
    with the reading that names its columns (services/notation.py), as the app's Type it in does."""
    from backend.services import notation as notation_service

    if other_source:
        raise ToolError("Give notation on its own: not with csv, upload_id or dataset_col.")
    if not (unit or "").strip():
        raise ToolError("notation needs unit: the unit of the times (hours, cycles, km…), or \"none\".")
    try:
        out = notation_service.read(text, unit)
    except notation_service.NotationError as exc:
        raise ToolError(f"Couldn't read the notation: {exc}") from None
    if library_id and user.get("mcp_plan", "pro") != "pro":
        raise Refusal(_pro_only_message("change.library_add"), "pro_only")
    lib = _own_library(db, user["uid"], library_id) if library_id else None
    _cap(db, user, "datasets", "datasets")
    try:
        ds, reused = datasets_service.create_or_reuse(db, name.strip(), out["csv"].encode(), user["uid"],
                                                      reading=out["reading"])
    except (dataset_reading.ReadingError, FitError) as exc:
        raise ToolError(str(exc)) from None
    added = _upload_into_library(db, user["uid"], lib, [(ds, reused)])
    result = {"id": ds.id, "name": ds.name, "n_rows": ds.n_rows, "columns": [c["name"] for c in ds.columns],
              "preview": datasets_service.preview_rows(ds, 5), "url": _url(f"/data/{ds.id}"),
              "read_as": out["summary"], "reading": _reading_out(*dataset_reading.for_dataset(ds))}
    if added:
        result["library"] = added
    return result


def _upload_warranty(user, db, name: str, csv: Optional[str], upload_id: Optional[str], sheet: Optional[str],
                     layout: str, unit: Optional[str], library_id: Optional[str], extra: list) -> dict[str, Any]:
    """upload_dataset with layout: a warranty table (services/warranty_table.py) saved as its life data, as
    the app's New dataset › Warranty table does."""
    from backend.services import warranty_table

    if extra:
        raise ToolError(f"A warranty table names its own columns: leave out {', '.join(extra)}.")
    if not (unit or "").strip():
        raise ToolError("A warranty table needs unit: the length of one period (months, weeks…).")
    if library_id and user.get("mcp_plan", "pro") != "pro":
        raise Refusal(_pro_only_message("change.library_add"), "pro_only")
    lib = _own_library(db, user["uid"], library_id) if library_id else None
    upload = None
    if upload_id is not None:
        upload, text, _ = _upload_table(db, user["uid"], upload_id, sheet)
    else:
        text = csv
    try:
        out = warranty_table.read(text or "", unit, layout)
    except warranty_table.WarrantyTableError as exc:
        raise ToolError(f"Couldn't read the warranty table: {exc}") from None
    _cap(db, user, "datasets", "datasets")
    try:
        ds, reused = datasets_service.create_or_reuse(db, name.strip(), out["csv"].encode(), user["uid"],
                                                      reading=out["reading"])
    except (dataset_reading.ReadingError, FitError) as exc:
        raise ToolError(str(exc)) from None
    added = _upload_into_library(db, user["uid"], lib, [(ds, reused)])
    if upload is not None:
        uploads_service.delete(db, upload["_id"])
    result = {"id": ds.id, "name": ds.name, "n_rows": ds.n_rows, "columns": [c["name"] for c in ds.columns],
              "preview": datasets_service.preview_rows(ds, 5), "url": _url(f"/data/{ds.id}"),
              "read_as": out["summary"], "shipments": out["shipments"],
              "reading": _reading_out(*dataset_reading.for_dataset(ds))}
    if added:
        result["library"] = added
    return result


def _upload_into_library(db, uid: str, lib: Optional[dict], made: list) -> Optional[dict]:
    """An upload's datasets added to ``lib`` as snapshots, all or nothing: when that fails, the datasets the
    upload created are deleted again and the call is refused in words."""
    if lib is None:
        return None
    try:
        out = lib_entries.add_uploaded(db, lib, [d for d, _ in made], _auth._owners(uid))
    except Exception as exc:  # noqa: BLE001 - undo the upload, then say why
        fresh = [d.id for d, reused in made if not reused]
        if fresh:
            db.datasets.delete_many({"_id": {"$in": fresh}, "owner_id": uid})
        raise ToolError(f"Nothing was saved: {exc}" if isinstance(exc, lib_entries.LibraryError) else
                        "Nothing was saved: the data couldn't be added to the library.") from None
    return {**out, "url": _url(out["url"])}


def _upload_reading(data: bytes, given: dict, split: str) -> dict:
    """The reading an upload keeps: what the call named over the guess (the
    guess marked so when nothing was named). Refused only when x can't be told."""
    try:
        base = dataset_reading.guess_for_bytes(data)
    except FitError as exc:
        raise ToolError(str(exc)) from None
    reading = dataset_reading.merged(base, given) if given else base
    if split:
        reading = dataset_reading.drop_column(reading, split)
    if not (reading.get("x") or reading.get("xl")):
        try:
            cols = fitting.preview(data)["columns"]
        except FitError:
            cols = []
        raise ToolError("Couldn't tell which column holds x, the value when each unit failed or was removed: "
                        f"name it with x_col. Columns: {', '.join(cols)}.")
    if not given:
        reading["guessed"] = True
    return reading


def _split_upload(db, user, name: str, data: bytes, column: str, upload, guess, hint,
                  reading: dict | None = None, lib: Optional[dict] = None) -> dict[str, Any]:
    """upload_dataset with dataset_col: one dataset per value of the column, all or nothing against the cap."""
    try:
        wanted = datasets_service.count_new_parts(db, data, column, user["uid"], name, reading,
                                                 keep_reading=bool((reading or {}).get("guessed")))
        if wanted:
            _cap(db, user, "datasets", "datasets", n=wanted)
        made, blank = datasets_service.create_split(db, data, column, user["uid"], name, reading=reading,
                                                    keep_reading=bool((reading or {}).get("guessed")))
    except (FitError, dataset_reading.ReadingError) as exc:
        raise ToolError(str(exc)) from None
    added = _upload_into_library(db, user["uid"], lib, made)
    if upload is not None:
        uploads_service.delete(db, upload["_id"])
    out = {"datasets": [{"id": d.id, "name": d.name, "n_rows": d.n_rows, "url": _url(f"/data/{d.id}"),
                         **({"reused": True} if reused else {})} for d, reused in made],
           "columns": [c["name"] for c in made[0][0].columns], "header_guess": guess,
           "reading": _reading_out(*dataset_reading.for_dataset(made[0][0]))}
    if blank:
        out["left_out"] = f"{blank} row{'' if blank == 1 else 's'} with no {column} left out."
    if hint:
        out["hint"] = hint
    if added:
        out["library"] = added
    return out


# A guessed header-less sheet over MCP, in its own words: upload_dataset takes no header_row.
_SHEET_HEADER_HINT = ("The sheet's first rows are all numbers, so they were read as data (columns col 1, "
                      "col 2, …); change import_excel takes header_row if one of them is the header.")


# ---- get kind dataset (#135): a dataset's rows, a page at a time --------------------

_DATASET_PAGE_MAX = 500


def _cell(v):
    """One dataset value as plain JSON: numbers as numbers, blanks as null."""
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return None
    if isinstance(v, (bool, np.bool_)):
        return bool(v)
    if isinstance(v, (int, np.integer)):
        return int(v)
    if isinstance(v, (float, np.floating)):
        return _finite(v)
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    return str(v)


def get_dataset(
    ctx: Context,
    dataset_id: Annotated[str, Field(description=(
        "A dataset id (list kind datasets) — the user's own or a shared sample."))],
    offset: Annotated[int, Field(ge=0, description="First row to return (0-based).")] = 0,
    limit: Annotated[int, Field(ge=1, le=_DATASET_PAGE_MAX,
                                description=f"Rows to return, at most {_DATASET_PAGE_MAX}.")] = 50,
    part: Annotated[Optional[Literal["life", "measurements"]], Field(description=(
        "Which table: life (default) or measurements (its readings, when it has them)."))] = None,
) -> dict[str, Any]:
    """A dataset's name, notes, columns with types, row_count and a page of rows (offset, limit; part for its
    measurements); next_offset pages on. Summarise rather than read every row when you don't need them."""
    user, db = _auth._caller(ctx), _db()
    ds = datasets_service.get_dataset(db, dataset_id, _auth._owners(user["uid"]))
    if ds is None:
        raise ToolError("Dataset not found.")
    if part == "measurements":
        if ds.measurements is None:
            raise ToolError("This dataset has no measurements of its own (change dataset_add_measurements adds them); "
                            "its one table is what get kind dataset shows.")
        df = datasets_service.load_measurements(ds)
    else:
        df = datasets_service.load_dataframe(ds)
    total = int(df.shape[0])
    page = df.iloc[offset:offset + limit]
    rows = [[_cell(v) for v in row] for row in page.itertuples(index=False, name=None)]
    end = offset + len(rows)
    out = {
        "id": ds.id,
        "name": ds.name,
        "is_sample": samples_service.is_sample(ds.owner_id),
        "part": part or "life",
        "columns": [{"name": str(c), "dtype": str(df[c].dtype)} for c in df.columns],
        "row_count": total,
        "offset": offset,
        "rows": rows,
        "next_offset": end if end < total else None,
        "url": _url(f"/data/{ds.id}"),
    }
    if part != "measurements":
        try:
            out["reading"] = _reading_out(*dataset_reading.for_dataset_db(db, ds, _auth._owners(user["uid"])))
        except Exception:  # noqa: BLE001 - the rows still answer
            noted("mcp.actions.datasets.get_dataset")
            pass
    if ds.measurements is not None and part != "measurements":
        out["measurements"] = {"n_rows": ds.measurements.n_rows,
                               "columns": [c["name"] for c in ds.measurements.columns],
                               "note": "Read them with part=measurements."}
    if ds.notes:
        out["notes"] = ds.notes
    if offset >= total and total:
        out["note"] = f"offset {offset} is past the last row (the dataset has {total} rows)."
    return out
