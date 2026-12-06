"""Dataset persistence: store uploaded CSVs (in MongoDB) and read them back as
DataFrames.

A dataset is one document holding one table (``data``) and, when the user
adds them, its measurements (``measurements``: readings on the same units at
ages since new, as a second CSV in the same document). The two are linked by
unit id inside the dataset; a dataset never points at another. See
docs/datasets.md for the shape, the limits and why."""

from __future__ import annotations

import csv
import io
import json
import re
import uuid
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from backend import storage
from backend.services import access
from backend.db import from_doc, to_doc
from backend.fitting import FitError
from backend.fitting import preview as _preview
from backend.fitting import csv_error_message, header_guess, read_csv_capped, read_dataframe, with_generic_header
from backend.schema import Dataset, DatasetPart, Model


def _list_query(owner_id, shared=frozenset()):
    """Owner-scoped filter, optionally unioned with directly-shared ids."""
    query = {"owner_id": {"$in": access.owner_in(owner_id)}}
    if shared:
        return {"$or": [query, {"_id": {"$in": sorted(shared)}}]}
    return query

def pasted_header_guess(content: str) -> int:
    """:func:`backend.fitting.header_guess` for pasted text, split on the
    delimiter :func:`normalize_pasted` would choose."""
    from backend.fitting import first_row_is_data

    text = (content or "").strip()
    header = next((ln for ln in text.splitlines() if ln.strip()), "")
    delim = max("\t,;|", key=lambda d: header.count(d))
    return 0 if first_row_is_data(header, delim) else 1


def normalize_pasted(content: str, no_header: bool = False) -> bytes:
    """Parse pasted tabular text (CSV or TSV) into canonical CSV bytes.

    The delimiter is chosen from a fixed set (tab / comma / semicolon / pipe)
    by counting occurrences in the header row — so spreadsheet paste (tabs)
    and CSV both work — rather than letting pandas sniff any character (which
    can wrongly split on letters in single-column data). Everything downstream
    then sees a plain CSV. ``no_header``: the first row is data, and the
    columns are named ``col 1``, ``col 2``, ….
    """
    import io

    from backend import config

    text = (content or "").strip()
    if len(text) > config.MAX_UPLOAD_BYTES:
        raise FitError(
            f"That's too much data to paste ({len(text) / (1024 * 1024):.1f} MB). "
            f"The limit is {config.MAX_UPLOAD_BYTES / (1024 * 1024):.0f} MB — upload it as a file instead."
        )
    if not text:
        raise FitError("Nothing to import — paste some data first (with a header row).")

    header = next((ln for ln in text.splitlines() if ln.strip()), "")
    delim = max("\t,;|", key=lambda d: header.count(d))
    if header.count(delim) == 0:
        raise FitError(
            "Only one column was detected. Separate columns with commas or tabs "
            "and include a header row."
        )
    try:
        # Every cell kept as typed: "n/a" or "NA" in a time column stays in the file, so a fit's
        # refusal can name what the cell holds (DSC-J06), not a blank.
        df = read_csv_capped(io.StringIO(text), sep=delim, width_text=header,
                             engine="python", skipinitialspace=True, dtype=str, keep_default_na=False,
                             **({"header": None} if no_header else {}))
    except FitError:
        raise
    except Exception as exc:
        raise FitError(csv_error_message(exc, text, what="the pasted data")) from exc
    if df.empty or df.shape[1] == 0:
        raise FitError("Couldn't find any rows — data needs a header row and at least one data row.")
    if df.shape[1] == 1:
        raise FitError(
            "Only one column was detected. Separate columns with commas or tabs "
            "and include a header row."
        )
    if no_header:
        df.columns = [f"col {i + 1}" for i in range(df.shape[1])]
    return df.to_csv(index=False).encode()


def check_size(data: bytes) -> None:
    """Refuse a file over ``MAX_UPLOAD_BYTES`` in words."""
    from backend import config

    if len(data) > config.MAX_UPLOAD_BYTES:
        mb = config.MAX_UPLOAD_BYTES / (1024 * 1024)
        raise FitError(
            f"That file is too large ({len(data) / (1024 * 1024):.1f} MB). "
            f"The limit is {mb:.0f} MB — try trimming unused columns or rows."
        )


def apply_generic_header(file_bytes: bytes) -> bytes:
    """No-header upload: the first row is kept as data, the columns named
    ``col 1``, ``col 2``, … (see :func:`backend.fitting.with_generic_header`).
    The size is checked before parsing, and again after the rewrite (which
    lengthens the file)."""
    check_size(file_bytes)
    out = with_generic_header(file_bytes)
    check_size(out)
    return out


def resolve_no_header(file_bytes: bytes, no_header: bool | None) -> tuple[bool, int]:
    """Whether to read a CSV as having no header row, and the guess: the
    header row's number, 1 (the first row) or 0 (none). ``no_header`` None
    takes the guess, so a first row of only numbers is kept as data (#434)."""
    guess = header_guess(file_bytes)
    return (guess == 0 if no_header is None else bool(no_header)), guess


def create_dataset(db, name: str, file_bytes: bytes, owner_id: str, no_header: bool = False) -> Dataset:
    """Persist a CSV (content-addressed) and return the Dataset.

    For data the app saves alongside a model (the model keeps its own
    mapping): identical data the owner already has comes back as it is,
    whatever its name, so saving several models from the same rows keeps one
    dataset. A dataset the user names (an upload, a paste, the API) goes
    through :func:`create_or_reuse`, which never drops their name or reading.
    ``no_header`` treats the file as having no header row: generic ``col N``
    names are added so the first data row isn't lost.
    """
    check_size(file_bytes)
    if no_header:
        file_bytes = apply_generic_header(file_bytes)
    existing = db.datasets.find_one({"checksum": storage.checksum(file_bytes), "owner_id": owner_id})
    if existing is not None:
        return from_doc(Dataset, existing)
    return _insert(db, name, file_bytes, owner_id, None)


def _same_name(a: str | None, b: str | None) -> bool:
    return (a or "").strip().lower() == (b or "").strip().lower()


def _without_guess(reading: dict | None) -> dict:
    return {k: v for k, v in (reading or {}).items() if k != "guessed"}


def find_reusable(db, owner_id: str, digest: str, name: str, reading: dict | None = None,
                  keep_reading: bool = False) -> dict | None:
    """The owner's saved dataset an upload of these exact rows may reuse, or
    None (a new dataset is made). Reused only when nothing the user chose
    would be dropped: the same name (case aside), and either no reading
    given, a guess while the saved one has its own (``keep_reading``), no
    saved reading yet, or the very same reading. The same rows under another
    name or read another way are a dataset of their own: an old dataset's
    name or reading never stands in for the user's."""
    docs = [d for d in db.datasets.find({"checksum": digest, "owner_id": owner_id}) if _same_name(d.get("name"), name)]
    if not docs:
        return None
    want = None
    if reading is not None:
        try:
            want = _without_guess(_checked_reading(reading, docs[0].get("columns") or []))
        except Exception:  # noqa: BLE001 - a reading that doesn't fit is refused when the dataset is made
            return None
    for doc in docs:
        saved = doc.get("reading")
        if want is None or not saved or (keep_reading and saved) or _without_guess(saved) == want:
            return doc
    return None


def create_or_reuse(db, name: str, file_bytes: bytes, owner_id: str,
                    no_header: bool = False, reading: dict | None = None,
                    keep_reading: bool = False) -> tuple[Dataset, bool]:
    """Save a dataset the user named, also saying whether it was reused
    (``True``: the user already had these rows under this name and reading,
    so that dataset came back; see :func:`find_reusable`). Otherwise a new
    dataset is made with the user's name and reading, even when the same rows
    are saved under another name (:func:`same_rows_as` finds that one, so
    the app can say so). A reused dataset is never re-read another way.

    ``reading``: how the columns are read (dataset_reading.normalize checks
    it against the columns first; ReadingError when it doesn't fit). A reused
    dataset with no reading of its own takes it; ``keep_reading``: the
    reading is a guess, which never replaces a reading someone chose."""
    check_size(file_bytes)
    if no_header:
        file_bytes = apply_generic_header(file_bytes)

    digest = storage.checksum(file_bytes)
    existing = find_reusable(db, owner_id, digest, name, reading, keep_reading)
    if existing is not None:
        ds = from_doc(Dataset, existing)
        if reading is not None and not ds.reading:
            ds = set_reading(db, ds, reading, owner_id)
        return ds, True
    return _insert(db, name, file_bytes, owner_id, reading, digest), False


def same_rows_as(db, dataset: Dataset) -> dict | None:
    """Another dataset of the owner's with exactly these rows (the newest), as
    ``{id, name}``, or None: a new dataset says "you already have these rows
    as …" rather than leaving two look-alikes unexplained."""
    if not dataset.checksum:
        return None
    doc = next(iter(db.datasets.find(
        {"checksum": dataset.checksum, "owner_id": dataset.owner_id, "_id": {"$ne": dataset.id}},
        {"name": 1}).sort("created_at", -1).limit(1)), None)
    return {"id": doc["_id"], "name": doc.get("name") or ""} if doc else None


def _insert(db, name: str, file_bytes: bytes, owner_id: str, reading: dict | None,
            digest: str | None = None) -> Dataset:
    df = read_dataframe(file_bytes)
    columns = [{"name": str(c), "dtype": str(df[c].dtype)} for c in df.columns]
    if reading is not None:
        reading = _checked_reading(reading, columns)

    dataset = Dataset(
        id=uuid.uuid4().hex,
        name=name,
        owner_id=owner_id,
        checksum=digest or storage.checksum(file_bytes),
        n_rows=int(df.shape[0]),
        columns=columns,
        data=file_bytes,
        reading=reading,
    )
    db.datasets.insert_one(to_doc(dataset))
    return dataset


def _checked_reading(reading: dict, columns, measurement_columns=None) -> dict:
    """A reading as kept: checked against the columns (and the measurements'
    sub-reading against theirs); a guess keeps its mark."""
    from backend.services import dataset_reading

    out = dataset_reading.normalize(reading, columns, measurement_columns=measurement_columns)
    if reading.get("guessed"):
        out["guessed"] = True
    return out


def set_reading(db, dataset: Dataset, reading: dict, owner_id: str) -> Dataset:
    """Keep a new reading for the dataset (the upload's, or Change on a fit):
    later fits use it; models already made keep the one they were fitted with.
    Raises dataset_reading.ReadingError when it doesn't fit the columns."""
    part = dataset.measurements
    kept = _checked_reading(reading, dataset.columns, part.columns if part is not None else None)
    db.datasets.update_one({"_id": dataset.id, "owner_id": owner_id}, {"$set": {"reading": kept}})
    return dataset.model_copy(update={"reading": kept})


# ---- One sheet, several datasets: split by a column ---------------------------
# A sheet holding several kinds of thing (transformers, coal mills, pumps) is
# saved as one dataset per value of its dataset column, each named by the
# value. Each stands alone (datasets are atomic): no link between them, and
# the dataset column itself is left out, as every row of a dataset holds the
# same value. Rows with a blank value are left out and counted.


def _csv_text(file_bytes: bytes) -> str:
    try:
        return bytes(file_bytes).decode("utf-8-sig")
    except UnicodeDecodeError:
        return bytes(file_bytes).decode("latin-1")


def split_by_column(file_bytes: bytes, column: str) -> tuple[list[tuple[str, bytes]], int]:
    """A CSV's rows grouped by ``column``: ``([(value, csv_bytes), ...], blank)``,
    in the order each value first appears, each part a CSV of the rows with
    that value (cells exactly as they were, ``column`` dropped). ``blank``:
    rows with no value in ``column`` (left out). Wholly blank rows are skipped.
    Raises FitError when the column isn't in the sheet or holds no value."""
    rows = list(csv.reader(io.StringIO(_csv_text(file_bytes))))
    header = rows[0] if rows else []
    names = [h.strip() for h in header]
    want = str(column or "").strip()
    if want not in names:
        raise FitError(f"The sheet has no column “{want}”. Its columns: {', '.join(names)}.")
    at = names.index(want)
    groups: dict[str, list[list[str]]] = {}
    blank = 0
    for row in rows[1:]:
        if not any(cell.strip() for cell in row):
            continue
        value = row[at].strip() if at < len(row) else ""
        if not value:
            blank += 1
            continue
        groups.setdefault(value, []).append(row[:at] + row[at + 1:])
    if not groups:
        raise FitError(f"Column “{want}” has no values to split the sheet by.")
    out = []
    kept = header[:at] + header[at + 1:]
    for value, part in groups.items():
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerow(kept)
        writer.writerows(part)
        out.append((value, buf.getvalue().encode("utf-8")))
    return out, blank


def split_name(value: str, prefix: str) -> str:
    """A split part's name: "<prefix> – <value>" (the name given for the upload, so the parts keep it), or
    the value alone when no name was given."""
    prefix = (prefix or "").strip()
    return (f"{prefix} – {value}" if prefix else value)[:200]


def split_names(values: list[str], taken: set[str], prefix: str) -> list[str]:
    """Each value's dataset name (``split_name``): "<prefix> – <value>". A name
    already taken (case-insensitive) gets " (2)", " (3)"…"""
    used = {t.strip().lower() for t in taken}
    out = []
    for value in values:
        name = split_name(value, prefix)
        base, k = name, 2
        while name.lower() in used:
            name = f"{base} ({k})"
            k += 1
        used.add(name.lower())
        out.append(name)
    return out


def _split_reusable(db, owner_id: str, value: str, data: bytes, prefix: str,
                    reading: dict | None, keep_reading: bool) -> dict | None:
    """A split part the owner already has: the same rows under the part's
    name ("<prefix> – <value>") and the same reading (``find_reusable``), so
    splitting a sheet again adds nothing."""
    return find_reusable(db, owner_id, storage.checksum(data), split_name(value, prefix), reading, keep_reading)


def create_split(db, file_bytes: bytes, column: str, owner_id: str,
                 source: str, reading: dict | None = None,
                 keep_reading: bool = False) -> tuple[list[tuple[Dataset, bool]], int]:
    """Save one dataset per value of ``column`` (``split_by_column``), named by
    ``split_names`` against the owner's datasets ("<source> – <value>", ``source``
    being the name given): ``([(dataset, reused), ...], blank_rows)``. ``reading``: the one reading every part is kept with (the
    split column, left out of each part, left out of it too). A part already
    saved under its name with this reading comes back as it is (``reused``)."""
    from backend.services import dataset_reading

    parts, blank = split_by_column(file_bytes, column)
    if reading is not None:
        reading = dataset_reading.drop_column(reading, str(column).strip())
    found = [_split_reusable(db, owner_id, v, data, source, reading, keep_reading) for v, data in parts]
    taken = {d.get("name") or "" for d in db.datasets.find({"owner_id": owner_id}, {"name": 1})}
    names = iter(split_names([v for (v, _), doc in zip(parts, found) if doc is None], taken, source))
    out = []
    for (_, data), doc in zip(parts, found):
        if doc is not None:
            ds = from_doc(Dataset, doc)
            if reading is not None and not ds.reading:
                ds = set_reading(db, ds, reading, owner_id)
            out.append((ds, True))
        else:
            out.append((_insert(db, next(names), data, owner_id, reading), False))
    return out, blank


def count_new_parts(db, file_bytes: bytes, column: str, owner_id: str, source: str = "",
                    reading: dict | None = None, keep_reading: bool = False) -> int:
    """How many of a split's parts would be new datasets (a part the owner
    already has under its name and reading is reused and doesn't count
    against a cap)."""
    from backend.services import dataset_reading

    parts, _ = split_by_column(file_bytes, column)
    if reading is not None:
        reading = dataset_reading.drop_column(reading, str(column).strip())
    return sum(1 for v, data in parts
               if _split_reusable(db, owner_id, v, data, source, reading, keep_reading) is None)


def preview_frame(db, owner_id, dataset_id: str | None, file_bytes: bytes | None) -> tuple[pd.DataFrame, str | None]:
    """The data for a preview fit and the saved dataset's id: a saved dataset
    by id (in ``owner_id``'s scope), or an upload parsed in memory, whose id is
    None. A preview stores nothing; saving the model stores the upload."""
    if dataset_id:
        dataset = get_dataset(db, dataset_id, owner_id=owner_id)
        if dataset is None:
            raise FitError("Dataset not found.")
        return load_dataframe(dataset), dataset.id
    if file_bytes is not None:
        return read_dataframe(file_bytes), None
    raise FitError("Provide a CSV file or a dataset_id.")


def upload_denial(db, ctx, dataset_id: str | None, file) -> tuple[int, dict] | None:
    """``store_denial`` for a save request that may carry an upload: None when
    it names a dataset instead. Reads the upload and rewinds it for the save."""
    if dataset_id or file is None:
        return None
    from backend.http_limits import read_upload

    contents = read_upload(file)
    file.file.seek(0)
    return store_denial(db, ctx, contents)


def store_denial(db, ctx, file_bytes: bytes) -> tuple[int, dict] | None:
    """Why this upload can't be stored as a new dataset in the active
    workspace, as ``(status, payload)``, or None when it can.

    The same checks as the dataset upload: a frozen team or view-only member
    can't write, and a personal workspace at its plan's dataset cap can only
    re-use data it already holds (same checksum)."""
    from backend.services import billing as billing_service

    denied = access.workspace_write_denial(ctx)
    if denied is not None:
        return denied
    if (
        not ctx.is_personal
        or billing_service.is_admin_user(ctx.user)
        or not billing_service.would_exceed_cap(db, ctx.uid, "datasets")
    ):
        return None
    if db.datasets.find_one({"checksum": storage.checksum(file_bytes), "owner_id": ctx.write_owner}) is not None:
        return None
    return 402, {"detail": billing_service.cap_message(db, ctx.uid, "datasets"), "code": "cap", "upgrade": True}


def default_name(filename: str | None) -> str:
    """A dataset's name from its file when none is given: "pump_test.csv" →
    "pump_test" (the extension adds nothing once it's a dataset)."""
    base = (filename or "").strip()
    stem = re.sub(r"\.(csv|tsv|txt|xlsx|xlsm|xls)$", "", base, flags=re.IGNORECASE).strip()
    return stem or base or "dataset"


def get_dataset(db, dataset_id: str, owner_id: str | list[str] | None = None) -> Dataset | None:
    """Fetch a dataset by id, optionally scoped to its owner.

    ``owner_id`` is optional so internal callers (the re-fit path) can fetch by
    id; external/API callers always pass it so a non-owner gets ``None`` (404).
    Shared sample datasets are visible to every owner. Ids are strings;
    anything else (e.g. from a JSON body) matches nothing.
    """
    if not isinstance(dataset_id, str):
        return None
    query = {"_id": dataset_id}
    if owner_id is not None:
        query["owner_id"] = {"$in": access.owner_in(owner_id)}
    return from_doc(Dataset, db.datasets.find_one(query))


# The tables' bytes, left out of a list read: a list shows names and counts, and the
# tags come from the cache by checksum (fill_uncached_data reads the few it lacks).
WITHOUT_DATA = {"data": 0, "measurements.data": 0}


def list_datasets(db, owner_id: str | list[str], hidden=frozenset(), shared=frozenset(),
                  with_data: bool = True) -> list[Dataset]:
    """The owner's datasets plus the shared samples, newest first.

    ``hidden`` is the set of sample ids this user has dismissed; they're left
    out so a "deleted" sample stays gone for them. ``with_data=False`` leaves
    the tables' bytes in the database (``data`` reads as empty): for a list,
    which reads hundreds of datasets and shows none of their rows.
    """
    projection = None if with_data else WITHOUT_DATA
    return [
        from_doc(Dataset, d)
        for d in db.datasets.find(
            _list_query(owner_id, shared), projection
        ).sort("created_at", -1)
        if d["_id"] not in hidden
    ]


def fill_uncached_data(db, datasets: list, last_mappings: dict | None = None) -> None:
    """Read the tables of the ``datasets`` (listed without data) whose tags
    aren't cached yet, in one query, so :func:`dataset_tags` can work them out.
    The others keep empty bytes: their tags come from the cache."""
    lasts = last_mappings or {}
    wanted = {d.id: d for d in datasets if _tag_key(d, lasts.get(d.id)) not in _TAG_CACHE}
    if not wanted:
        return
    for doc in db.datasets.find({"_id": {"$in": list(wanted)}}, {"data": 1, "measurements.data": 1}):
        d = wanted.get(doc["_id"])
        if d is None:
            continue
        d.data = doc.get("data") or b""
        part = doc.get("measurements") or {}
        if d.measurements is not None:
            d.measurements.data = part.get("data") or b""


def load_dataframe(dataset: Dataset) -> pd.DataFrame:
    """The dataset's table: its life data (or, for a dataset of readings
    alone, those readings). Every life-data fit reads this."""
    return read_dataframe(bytes(dataset.data))


def load_measurements(dataset: Dataset) -> pd.DataFrame:
    """The dataset's readings: its measurements part, or its one table when
    that is all it holds (a dataset of readings alone, as saved before
    measurements had a part of their own). Degradation and condition and
    life fits read this."""
    if dataset.measurements is not None:
        return read_dataframe(bytes(dataset.measurements.data))
    return load_dataframe(dataset)


def preview_rows(dataset: Dataset, rows: int = 8, distinct: bool = False) -> dict:
    """Column names + a small sample of rows for the dataset detail view
    (``distinct``: with each column's distinct-value count, see preview)."""
    return _preview(bytes(dataset.data), rows, distinct=distinct)


def rows_window(dataset: Dataset, part: str = "life", offset: int = 0, limit: int = 200) -> dict:
    """A window of the dataset's rows, for the dataset page's "Show all rows":
    the columns, ``limit`` rows from ``offset`` (0-based) and the table's
    ``n_rows``, cells as the preview gives them (blank as None). ``part``
    "measurements" reads the readings part when the dataset has one, else the
    one table it holds."""
    measured = part == "measurements" and dataset.measurements is not None
    df = read_dataframe(bytes(dataset.measurements.data if measured else dataset.data))
    offset = max(0, int(offset))
    chunk = df.iloc[offset:offset + max(1, int(limit))]
    rows = chunk.astype(object).where(pd.notna(chunk), None).values.tolist()
    return {"columns": [str(c) for c in df.columns], "rows": rows, "n_rows": int(df.shape[0]),
            "offset": offset, "limit": int(limit), "part": "measurements" if measured else "life"}


def csv_filename(name: str | None, part: str | None = None) -> str:
    """A download name for a dataset's table: its name with characters a file
    name can't hold removed, plus the part ("measurements") when there is one."""
    stem = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "", name or "").strip().rstrip(".") or "dataset"
    return f"{stem} {part}.csv" if part else f"{stem}.csv"


def preview_measurements(dataset: Dataset, rows: int = 8, distinct: bool = False) -> dict | None:
    """``preview_rows`` of the measurements part, or None without one."""
    if dataset.measurements is None:
        return None
    return _preview(bytes(dataset.measurements.data), rows, distinct=distinct)


# ---- The measurements part ---------------------------------------------------------

def _now() -> datetime:
    return datetime.now(timezone.utc)


def check_dataset_size(primary: bytes, measurements: bytes | None) -> None:
    """Refuse two tables that together don't fit one dataset document
    (``MAX_DATASET_BYTES``, well under Mongo's 16 MB), in words."""
    from backend import config

    n_life = len(primary)
    n_meas = len(measurements or b"")
    if n_life + n_meas > config.MAX_DATASET_BYTES:
        mb = 1024 * 1024
        raise FitError(
            f"Together, the life data ({n_life / mb:.1f} MB) and the measurements ({n_meas / mb:.1f} MB) are "
            f"too large for one dataset. The limit is {config.MAX_DATASET_BYTES / mb:.0f} MB: trim unused "
            "columns, or thin the readings (every other one, say)."
        )


def build_part(csv_bytes: bytes, no_header: bool = False) -> DatasetPart:
    """A dataset part (a table stored as the dataset's own is) from CSV
    bytes: size-checked, parsed once for its columns and row count."""
    check_size(csv_bytes)
    if no_header:
        csv_bytes = apply_generic_header(csv_bytes)
    df = read_dataframe(csv_bytes)
    return DatasetPart(
        checksum=storage.checksum(csv_bytes),
        n_rows=int(df.shape[0]),
        columns=[{"name": str(c), "dtype": str(df[c].dtype)} for c in df.columns],
        data=csv_bytes,
    )


def set_measurements(db, dataset: Dataset, csv_bytes: bytes, owner_id: str,
                     no_header: bool = False) -> Dataset:
    """Add the measurements (readings at ages: unit id, age, value, …) to an
    owned dataset, or replace them. The unit ids are matched to the life
    data's when a model is fitted (where the columns are mapped); here the
    table only has to read, and both tables have to fit one document."""
    part = build_part(csv_bytes, no_header)
    check_dataset_size(bytes(dataset.data), part.data)
    res = db.datasets.update_one({"_id": dataset.id, "owner_id": owner_id},
                                 {"$set": {"measurements": part.model_dump(), "updated_at": _now()}})
    if res.matched_count == 0:
        raise FitError("Dataset not found.")
    return get_dataset(db, dataset.id)


def remove_measurements(db, dataset: Dataset, owner_id: str) -> Dataset:
    """Take the measurements part off an owned dataset (the life data stays).
    Callers refuse while a model reads the part (``measurements_dependents``)."""
    res = db.datasets.update_one({"_id": dataset.id, "owner_id": owner_id},
                                 {"$unset": {"measurements": ""}, "$set": {"updated_at": _now()}})
    if res.matched_count == 0:
        raise FitError("Dataset not found.")
    return get_dataset(db, dataset.id)


def set_life_data(db, dataset: Dataset, csv_bytes: bytes, owner_id: str, no_header: bool = False) -> Dataset:
    """Give a dataset of readings alone its life data: the new table becomes
    the dataset's table and the readings it held become its measurements, so
    a degradation model fitted to the readings keeps reading them
    (``load_measurements``). A dataset that already has both parts keeps
    them: its life data is what its models were fitted to."""
    if dataset.measurements is not None:
        raise FitError("This dataset already has life data and measurements. To start from other life data, "
                       "make a new dataset.")
    others = [d for d in dependents_for_dataset(db, dataset.id, owner_id) if d["collection"] != "degradation_models"]
    if others:
        raise FitError(f"{dependents_message(others)} Those models read this table as it is, so its life data "
                       "can't be replaced; make a new dataset instead.")
    check_size(csv_bytes)
    if no_header:
        csv_bytes = apply_generic_header(csv_bytes)
    readings = DatasetPart(checksum=dataset.checksum, n_rows=dataset.n_rows, columns=list(dataset.columns),
                           data=bytes(dataset.data))
    check_dataset_size(csv_bytes, readings.data)
    df = read_dataframe(csv_bytes)
    res = db.datasets.update_one({"_id": dataset.id, "owner_id": owner_id}, {"$set": {
        "data": csv_bytes,
        "checksum": storage.checksum(csv_bytes),
        "n_rows": int(df.shape[0]),
        "columns": [{"name": str(c), "dtype": str(df[c].dtype)} for c in df.columns],
        "measurements": readings.model_dump(),
        "updated_at": _now(),
    }})
    if res.matched_count == 0:
        raise FitError("Dataset not found.")
    return get_dataset(db, dataset.id)


# ---- One table of life data and readings, split into the two parts ------------------

def split_plan(df: pd.DataFrame) -> dict | None:
    """How one long table of life data and readings would split into the
    two parts, or None when the table isn't one.

    Such a table has one row per reading, with each unit's outcome (its
    censoring flag) written once, on one of its rows (its last, usually).
    The plan: ``unit`` and ``age`` (both tables), ``censor`` (the life data),
    ``life_columns`` (constant within a unit: covariates) and
    ``measurement_columns`` (varying within a unit: the readings), plus the
    counts the notice shows."""
    unit = _unit_column(df)
    censor = _censor_column(df)
    if not unit or not censor:
        return None
    flagged = df[censor].notna()
    if flagged.sum() >= len(df) or flagged.groupby(df[unit]).sum().max() > 1:
        return None  # one flag per unit on some rows, readings on the rest
    numeric = [str(c) for c in df.columns if str(c) not in (unit, censor) and pd.api.types.is_numeric_dtype(df[c])]
    ages = [c for c in numeric if _TIME_NAME_RE.search(c)] or numeric[:1]
    if not ages:
        return None
    age = ages[0]
    life_columns, measurement_columns = [], []
    for c in map(str, df.columns):
        if c in (unit, censor, age):
            continue
        varies = bool((df.groupby(unit)[c].nunique(dropna=True) > 1).any())
        (measurement_columns if varies else life_columns).append(c)
    if not measurement_columns:
        return None
    n_units = int(df[unit].nunique(dropna=True))
    return {
        "unit": unit, "age": age, "censor": censor,
        "life_columns": life_columns, "measurement_columns": measurement_columns,
        "n_units": n_units, "n_readings": int(len(df)),
        # Units with no flagged row have no outcome: they'd be left out of the life data.
        "n_without_outcome": n_units - int(df.loc[flagged, unit].nunique(dropna=True)),
    }


def split_frames(df: pd.DataFrame, plan: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """``(life, readings)`` as the plan says: the life data is each unit's
    flagged row (its age there is its age at failure or now), the readings
    are every row. The column names are kept, so a model fitted to the one
    table (its columns mapped) refits the same from the two."""
    for key in ("unit", "age", "censor"):
        if plan.get(key) not in df.columns:
            raise FitError(f"The {key} column {plan.get(key)!r} isn't in the table.")
    for c in [*(plan.get("life_columns") or []), *(plan.get("measurement_columns") or [])]:
        if c not in df.columns:
            raise FitError(f"Column {c!r} isn't in the table.")
    unit, age, censor = plan["unit"], plan["age"], plan["censor"]
    life = df.loc[df[censor].notna(), [unit, age, censor, *(plan.get("life_columns") or [])]]
    readings = df[[unit, age, *(plan.get("measurement_columns") or [])]]
    if life.empty:
        raise FitError("No row has the censoring flag filled in, so there is no life data to split off.")
    return life.reset_index(drop=True), readings.reset_index(drop=True)


def split_dataset(db, dataset: Dataset, owner_id: str, plan: dict | None = None) -> tuple[Dataset, dict]:
    """Split an owned dataset's one table of life data and readings into its
    two parts, in place: the life data becomes the dataset's table and the
    readings its measurements. ``plan`` overrides the guessed one (its
    columns). Models that read the one table as readings (degradation,
    condition and life) refit the same from the parts; any fitted to it as
    life data make the split refuse."""
    df = load_dataframe(dataset)
    guessed = split_plan(df)
    if plan:
        plan = {**(guessed or {}), **{k: v for k, v in plan.items() if v is not None}}
        if "measurement_columns" not in plan or "life_columns" not in plan:
            raise FitError("Say which columns are the readings (measurement_columns) and which describe the unit "
                           "(life_columns).")
    else:
        plan = guessed
    if not plan:
        raise FitError("This table doesn't look like life data and readings in one: it needs a unit id column, a "
                       "censoring flag filled in once per unit, and a reading column that changes along a unit's rows.")
    if dataset.measurements is not None:
        raise FitError("This dataset already has its measurements as a part of its own.")
    life_fits = [d for d in dependents_for_dataset(db, dataset.id, owner_id)
                 if d["collection"] in ("models", "alt_models", "recurrent_models")
                 and d.get("model_kind") != "joint"]
    if life_fits:
        raise FitError(f"{dependents_message(life_fits)} Those models read this table as life data, so it can't be "
                       "split under them; make a new dataset from the file instead.")
    life, readings = split_frames(df, plan)
    life_bytes = life.to_csv(index=False).encode()
    part = build_part(readings.to_csv(index=False).encode())
    check_dataset_size(life_bytes, part.data)
    res = db.datasets.update_one({"_id": dataset.id, "owner_id": owner_id}, {"$set": {
        "data": life_bytes,
        "checksum": storage.checksum(life_bytes),
        "n_rows": int(life.shape[0]),
        "columns": [{"name": str(c), "dtype": str(life[c].dtype)} for c in life.columns],
        "measurements": part.model_dump(),
        "updated_at": _now(),
    }})
    if res.matched_count == 0:
        raise FitError("Dataset not found.")
    return get_dataset(db, dataset.id), plan


def models_for_dataset(db, dataset_id: str, owner_id: str, hidden=frozenset()) -> list[Model]:
    """Models fitted from this dataset that this owner can see (newest first).

    Includes the owner's own models and any shared sample models, minus samples
    the user has hidden.
    """
    return [
        from_doc(Model, m)
        for m in db.models.find(
            {"dataset_id": dataset_id, "owner_id": {"$in": access.owner_in(owner_id)}}
        ).sort("created_at", -1)
        if m["_id"] not in hidden
    ]


def last_mappings(db, owner_id, datasets, hidden=frozenset()) -> dict[str, dict]:
    """``{dataset_id: last_mapping}`` for the ``datasets`` with no saved
    reading: how the newest model fitted from each read its columns
    (``dataset_reading.last_model_mapping``), in one query, so the Data list
    counts failures the way the dataset's page and the fit wizard do."""
    from types import SimpleNamespace

    from backend.services import dataset_reading  # local: it imports this module

    wanted = {d.id: d for d in datasets if not isinstance(getattr(d, "reading", None), dict) or not d.reading}
    if not wanted:
        return {}
    by_dataset: dict[str, list] = {}
    for m in db.models.find(
        {"dataset_id": {"$in": list(wanted)}, "owner_id": {"$in": access.owner_in(owner_id)}},
        {"dataset_id": 1, "spec.mapping": 1, "spec.options": 1, "spec.unit": 1, "name": 1, "created_at": 1},
    ).sort("created_at", -1):
        if m["_id"] in hidden:
            continue
        by_dataset.setdefault(m["dataset_id"], []).append(
            SimpleNamespace(spec=m.get("spec") or {}, results={}, name=m.get("name")))
    out = {}
    for ds_id, models in by_dataset.items():
        last = dataset_reading.last_model_mapping(models, wanted[ds_id].columns)
        if last:
            out[ds_id] = last
    return out


# Every saved model kind that keeps a reference to the dataset it was fitted
# to, and refits from it (life and regression models, ALT, recurrent and
# degradation models).
DEPENDENT_COLLECTIONS = (
    ("models", "model"),
    ("alt_models", "ALT model"),
    ("recurrent_models", "recurrent model"),
    ("degradation_models", "degradation model"),
)


def dependents_for_dataset(db, dataset_id: str, owner_id, hidden=frozenset()) -> list[dict]:
    """``[{kind, collection, id, name}]``: every saved model of any kind fitted
    to this dataset that this owner can see — what deleting the dataset would
    leave unable to refit (#265). Hidden samples are left out."""
    out = []
    for collection, kind in DEPENDENT_COLLECTIONS:
        # A condition and life (joint) model saved before datasets held their
        # measurements was fitted to a second dataset too, its readings
        # (``spec.readings_dataset_id``); one saved since reads one dataset.
        uses = ({"$or": [{"dataset_id": dataset_id}, {"spec.readings_dataset_id": dataset_id}]}
                if collection == "models" else {"dataset_id": dataset_id})
        for d in db[collection].find(
            {**uses, "owner_id": {"$in": access.owner_in(owner_id)}}
        ).sort("created_at", -1):
            if d["_id"] in hidden:
                continue
            model_kind = d.get("kind") if collection == "models" else None
            out.append({"kind": "condition and life model" if model_kind == "joint" else kind,
                        "collection": collection, "id": d["_id"], "name": d.get("name") or "",
                        "owner_id": d.get("owner_id"), "model_kind": model_kind})
    return out


def measurements_dependents(db, dataset_id: str, owner_id, hidden=frozenset()) -> list[dict]:
    """The dependents that read the dataset's measurements: condition and
    life models fitted to it, and degradation models (which take the
    measurements part when there is one). Replacing or removing the part
    would leave them unable to refit."""
    return [d for d in dependents_for_dataset(db, dataset_id, owner_id, hidden)
            if d["collection"] == "degradation_models" or d.get("model_kind") == "joint"]


def dependent_counts(db, owner_id, hidden=frozenset()) -> dict[str, int]:
    """``{dataset_id: n}``: how many saved models of any kind (the
    ``DEPENDENT_COLLECTIONS``) this owner can see are fitted to each dataset —
    the list's "Used by N models"."""
    counts: dict[str, int] = {}
    for collection, _kind in DEPENDENT_COLLECTIONS:
        for d in db[collection].find(
            {"owner_id": {"$in": access.owner_in(owner_id)}}, {"dataset_id": 1, "spec.readings_dataset_id": 1}
        ):
            if d["_id"] in hidden:
                continue
            for ds_id in {d.get("dataset_id"), (d.get("spec") or {}).get("readings_dataset_id")}:
                if ds_id:
                    counts[ds_id] = counts.get(ds_id, 0) + 1
    return counts


# Column names that identify a unit (a system, an item, a serial number).
_UNIT_NAME_RE = re.compile(
    r"(^|[_\s])(id|unit|item|serial|sn|asset|system|equipment|machine|compressor|pump|"
    r"vehicle|truck|engine|component|tag|pad|part)s?($|[_\s\d])",
    re.IGNORECASE,
)


def repeated_units(df: pd.DataFrame) -> dict | None:
    """Rows that are histories of units rather than one row per unit, or None.

    ``{"column": <unit column>, "kind": "recurrent" | "degradation" |
    "time_varying"}`` when a unit-like text column (an id-ish name, or values
    that carry digits, e.g. "CMP-1") repeats, and some numeric column rises
    within every unit in file order — the events of a repairable system
    ("recurrent"), or measurements on a shared time grid ("degradation").
    Start and stop rows (each a stretch of a unit's life at one set of
    covariate values, the next starting where the last stopped) are
    "time_varying", with ``start`` and ``stop`` naming the columns: a
    non-repairable fit with covariates that change over time reads them, not
    a degradation fit, though their start times rise like readings do.
    Comparing groups or fitting a life distribution to such rows would treat
    each event as a separate unit.
    """
    n = len(df)
    if n < 4 or life_table(df):
        return None
    numeric = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    for g in df.columns:
        if g in numeric:
            continue
        col = df[g].dropna().astype(str)
        if col.empty:
            continue
        sizes = col.groupby(col).size()
        if len(sizes) == len(col) or (sizes >= 2).mean() < 0.5:
            continue
        digits = sizes.index.to_series().str.contains(r"\d").mean()
        if not (_UNIT_NAME_RE.search(str(g)) or digits >= 0.8):
            continue
        periods = _start_stop_columns(df.loc[col.index], col, numeric)
        if periods:
            return {"column": str(g), "kind": "time_varying", "start": periods[0], "stop": periods[1]}
        for t in numeric:
            sub = df.loc[col.index, [t]].assign(_g=col)
            steps = sub.groupby("_g")[t].diff().dropna()
            # Ties (two events at one value) don't break a rising history.
            if steps.empty or not (steps >= 0).all() or float((steps > 0).mean()) < 0.8:
                continue
            # A time grid shared by the units reads as measurements over time.
            seen_in = sub.groupby(t)["_g"].nunique()
            shared = sub[t].map(seen_in).gt(1).mean()
            return {"column": str(g), "kind": "degradation" if shared >= 0.5 else "recurrent"}
    return None


# The two ends of an interval-censored time ("age_from"/"age_to", "left"/
# "right", "xl"/"xr", "lower"/"upper", "shortest"/"longest").
_LOW_END_RE = re.compile(r"(^xl$|from|^left$|lower|shortest|^min)", re.IGNORECASE)
_HIGH_END_RE = re.compile(r"(^xr$|(^|[_\s])to$|^right$|upper|longest|^max)", re.IGNORECASE)


def life_table(df: pd.DataFrame) -> bool:
    """True when the rows are life records of groups of units, not unit
    histories: a status column together with a count of units per row, or
    with an interval (a low and a high end). A warranty table reshaped to
    one row per ship month and return month has a repeating month column
    and a rising "from" column on a grid every month shares, which looks
    like readings over time, but each row is a number of units that failed
    in (or survived to) an interval: life data, grouped by the month."""
    if _censor_column(df) is None:
        return False
    if any(_is_count_column(df, c) for c in df.columns):
        return True
    numeric = [str(c) for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    return any(_LOW_END_RE.search(a) for a in numeric) and any(_HIGH_END_RE.search(b) for b in numeric)


def _is_count_column(df: pd.DataFrame, c) -> bool:
    """A column of units per row ("n", "count", "qty"): named so, whole and
    never negative. It weights the rows; it isn't a covariate."""
    if not pd.api.types.is_numeric_dtype(df[c]) or not _COUNT_NAME_RE.fullmatch(str(c).strip()):
        return False
    values = df[c].dropna()
    return not values.empty and bool((values >= 0).all() and (values == values.round()).all())


def _start_stop_columns(df: pd.DataFrame, unit: pd.Series, numeric: list) -> tuple[str, str] | None:
    """The (start, stop) columns of start-and-stop rows, or None.

    Two numeric columns where every row's start is at or before its stop, and
    either they're named like a start and a stop ("start_h", "stop_h";
    "entry", "exit") or, within each unit, most rows start where the unit's
    previous row stopped (the periods follow on from each other)."""
    for a in numeric:
        for b in numeric:
            if a == b:
                continue
            lo, hi = df[a], df[b]
            if lo.isna().any() or hi.isna().any() or not (lo <= hi).all() or not (lo < hi).any():
                continue
            if _START_RE.search(str(a)) and _STOP_RE.search(str(b)):
                return str(a), str(b)
            previous_stop = hi.groupby(unit).shift(1)
            follows = previous_stop.notna()
            if follows.sum() >= 2 and (lo[follows] == previous_stop[follows]).mean() >= 0.8:
                return str(a), str(b)
    return None


# What a dataset holds, as tags on the Data list. Detected
# from the columns; the "use for" line says which analyses take it.
TAGS = ("Non-repairable", "Repairable", "Covariates", "Time-varying covariates", "Measurements")
_CENSOR_NAME_RE = re.compile(r"(^c$|censor|status|failed|event|^c_)", re.IGNORECASE)
# Flags that are 1 when the unit FAILED ("failed", "event", "status"), the
# other way round from Reliafy's 0 = failed. The same rule as the fit
# wizard's ``censorInverted`` (frontend/src/datasetGuess.js), so the Data
# list counts failures the way a fit from the dataset reads them.
# A bare "status" isn't here: it doesn't say which way round it is, so it is read Reliafy's way (0 = failed),
# as the frontend's FAILED_RE reads it (datasetGuess.js).
_FAILED_NAME_RE = re.compile(
    r"(is_?)?(fail|failed|failure|failures|event|dead|death|broken)(_?flag)?",
    re.IGNORECASE,
)
# A header that says what 1 means ("Failed (1=yes)", "status (1 = failed)",
# "Running (1=yes)", "yes=1"): the same reading as the fit's Data step
# (``flagHeaderMeaning`` in frontend/src/datasetGuess.js), so the Data list
# counts failures the way the fit reads them.
_SUBJECT_FAILED = re.compile(r"\b(fail|failed|fails|failure|failures|event|events|dead|death|died|broken|broke|tripped)\b")
_SUBJECT_RUNNING = re.compile(r"\b(c|cens|censor|censored|censoring|suspend|suspended|suspension|running|survived"
                              r"|survives|alive|working|ok|in service)\b")
_WORD_FAILED = re.compile(r"^(failed|fail|failure|f|broken|dead|event|down)$")
_WORD_RUNNING = re.compile(r"^(running|run|r|censored|cens|suspended|s|survived|alive|ok|working|in service"
                           r"|still running)$")


def flag_header_meaning(name) -> str | None:
    """What a 0/1 column's 1 means by its header: ``"failed"``,
    ``"running"`` or None when the header doesn't say."""
    raw = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(name or "")).lower()
    core = re.sub(r"-?\d+\s*=\s*[a-z ]+?(?=[),;/]|$)|[a-z]+\s*=\s*-?\d+", " ", raw)
    core = re.sub(r"\s+", " ", re.sub(r"[_\-.()\[\]#:?/,;]+", " ", core)).strip()
    failed, running = bool(_SUBJECT_FAILED.search(core)), bool(_SUBJECT_RUNNING.search(core))
    subject = "failed" if failed and not running else "running" if running and not failed else None

    def flip(m):
        return {"failed": "running", "running": "failed"}.get(m)

    def meaning(word):
        v = re.sub(r"\s+", " ", word.strip())
        if _WORD_FAILED.match(v):
            return "failed"
        if _WORD_RUNNING.match(v):
            return "running"
        if re.match(r"^(yes|y|true|t)$", v):
            return subject
        if re.match(r"^(no|n|false)$", v):
            return flip(subject)
        return None

    for m in re.finditer(r"(?:^|[^\d-])([01])\s*=\s*([a-z][a-z ]*?)(?=\s*(?:[),;/]|$|\d))", raw):
        w = meaning(m.group(2))
        if w:
            return w if m.group(1) == "1" else flip(w)
    for m in re.finditer(r"([a-z][a-z ]*?)\s*=\s*([01])\b", raw):
        w = meaning(re.split(r"[(,;/]", m.group(1))[-1])
        if w:
            return w if m.group(2) == "1" else flip(w)
    return subject


def one_means_failed(column) -> bool:
    """Whether a 0/1 flag column reads 1 as failed: its header says so, or
    (saying nothing) it is named like "failed" / "event" (a bare "status" doesn't say)."""
    said = flag_header_meaning(column)
    if said is not None:
        return said == "failed"
    return bool(_FAILED_NAME_RE.fullmatch(str(column).strip()))


# Interval-censored data has two time columns (the failure lies between them): SurPyval's xl / xr,
# the shortest / longest a saved Bayesian update writes, or a plain left / right, lower / upper.
_TIME_NAME_RE = re.compile(
    r"(^x$|^t$|^xl$|^xr$|^tl$|^tr$|hour|time|age|day|week|month|year|cycle|km|mile|start|stop|end|date|observ"
    r"|shortest|longest|^left$|^right$|^lower$|^upper$)",
    re.IGNORECASE)
_START_RE = re.compile(r"(start|entry|^tl$|from)", re.IGNORECASE)
_STOP_RE = re.compile(r"(stop|end|exit|^tr$|until)", re.IGNORECASE)


def _unit_column(df: pd.DataFrame) -> str | None:
    """A unit-like text column whose values repeat (several rows per unit).
    A column of time units ("hrs", "days") is never one; nor is a coded
    group ("CV-07") when another column already names every row (an idler
    number, a serial): then each row is a unit and the group is a covariate."""
    from backend.unit_column import _unit_counts  # local: unit_column reads services

    numeric = {c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])}
    rows = df.dropna(how="all")
    row_ids = len(rows) > 1 and any(
        g not in numeric and rows[g].notna().all() and rows[g].nunique() == len(rows)
        and rows[g].astype(str).str.contains(r"\d").mean() >= 0.8
        for g in df.columns)
    for g in df.columns:
        if g in numeric:
            continue
        col = df[g].dropna().astype(str)
        if col.empty:
            continue
        sizes = col.groupby(col).size()
        if len(sizes) == len(col) or (sizes >= 2).mean() < 0.5:
            continue
        if _unit_counts(df[g]) is not None:
            continue
        digits = sizes.index.to_series().str.contains(r"\d").mean()
        if _UNIT_NAME_RE.search(str(g)) or (digits >= 0.8 and not row_ids):
            return str(g)
    return None


def _censor_column(df: pd.DataFrame) -> str | None:
    for c in df.columns:
        if not pd.api.types.is_numeric_dtype(df[c]):
            continue
        vals = set(df[c].dropna().unique().tolist())
        if vals and vals <= {0, 1, -1, 2} and (_CENSOR_NAME_RE.search(str(c)) or vals <= {0, 1}):
            return str(c)
    return None


def _reading_roles(df: pd.DataFrame, reading: dict | None) -> dict | None:
    """The columns a saved reading names, when it names its life columns (x or
    the xl/xr range) and every one is in the table; else None (the columns
    are guessed instead)."""
    if not isinstance(reading, dict) or not (reading.get("x") or reading.get("xl")):
        return None
    roles = {r: str(reading.get(r) or "") for r in ("x", "xl", "xr", "c", "n", "tl", "tr", "i", "m", "e")}
    named = [c for c in roles.values() if c] + [str(c) for c in reading.get("z") or []]
    if any(c not in df.columns for c in named):
        return None
    return roles


def detect_tags(df: pd.DataFrame, reading: dict | None = None, count_reading: dict | None = None) -> dict:
    """``{"tags": [...], "use_for": [...]}`` for a dataset's columns.

    ``reading``: the dataset's saved reading (which column is which, and what
    the status values mean). When it names the life columns, the tags and the
    summary read the table the way a fit from it does: its item, time and
    status columns, its c_invert / c_map and its count column, rather than a
    guess from the column names. Only its columns are looked at.

    ``count_reading``: with no saved reading, how the newest model fitted
    from the dataset read its columns (``count_reading_of``). The tags are
    still guessed, but the count ("900 units · 900 failed") is read its way,
    so the list, the dataset's page and the fit wizard count the failures
    once, by the same rule."""
    df = df.dropna(how="all")  # a blank row in a sheet is no unit (the fit skips it too)
    roles = _reading_roles(df, reading)
    if roles is not None:
        out = _detect_with_reading(df, reading, roles)
        level = _one_level_columns(df, reading, roles)
        return {**out, "one_level": level} if level else out
    out = _detect_guessed(df)
    count_roles = _reading_roles(df, count_reading)
    if count_roles is not None:
        out["summary"] = _reading_summary(df, count_reading, count_roles, out["tags"])
    return out


def _one_level_columns(df: pd.DataFrame, reading: dict, roles: dict) -> list[dict]:
    """Numeric columns the reading leaves out that hold one value in every row (``[{"name", "value"}]``):
    a stress column at a single level (every unit at 85 °C) is set aside on upload, as a covariate that
    can't vary can't be fitted, and an accelerated-life fit is refused for that reason, not for having
    no stress column."""
    if len(df) < 2:
        return []
    named = {c for c in roles.values() if c} | {str(c) for c in reading.get("z") or []}
    out = []
    for col in df.columns:
        if str(col) in named:
            continue
        values = pd.to_numeric(df[col], errors="coerce")
        if values.isna().any():
            continue
        distinct = values.unique()
        if len(distinct) == 1:
            v = float(distinct[0])
            out.append({"name": str(col), "value": int(v) if v.is_integer() else v})
    return out[:5]


def count_reading_of(last_mapping: dict | None) -> dict | None:
    """A reading for the count from the newest model's mapping
    (``dataset_reading.last_model_mapping``): its columns and how it read the
    status column (c_invert / c_map). None without one."""
    if not last_mapping:
        return None
    mapping = last_mapping.get("mapping") or {}
    if not (mapping.get("x") or mapping.get("xl")):
        return None
    opts = last_mapping.get("options") or {}
    return {**{r: mapping.get(r) or "" for r in ("x", "xl", "xr", "c", "n", "tl", "tr", "i", "m", "e")},
            "c_invert": bool(opts.get("c_invert")), "c_map": opts.get("c_map") or None,
            # Fits read a mapping with no status column as every row failed.
            "all_failed": not (mapping.get("c") or mapping.get("xl"))}


def _detect_guessed(df: pd.DataFrame) -> dict:
    """``detect_tags`` from the columns alone (no saved reading)."""
    tags: set[str] = set()
    # Grouped life records (a count or an interval per row, with a status):
    # a repeating column is the group, a covariate, not a unit's id.
    unit = None if life_table(df) else _unit_column(df)
    censor = _censor_column(df)
    times = [str(c) for c in df.columns
             if str(c) not in (unit, censor) and pd.api.types.is_numeric_dtype(df[c]) and _TIME_NAME_RE.search(str(c))]
    if not times:  # the first numeric column is the time
        times = [str(c) for c in df.columns if str(c) not in (unit, censor)
                 and pd.api.types.is_numeric_dtype(df[c])][:1]
    # Events of a repairable unit: its time rises row by row and the rows are
    # events, not start/stop periods (repeated_units tells them from readings,
    # and finds start and stop rows whatever their columns are called).
    ru = repeated_units(df) if unit else None
    start_stop = (any(_START_RE.search(t) for t in times) and any(_STOP_RE.search(t) for t in times)) or bool(
        ru and ru["kind"] == "time_varying")
    # A text column unique on every row names the rows (a serial, a tag): not a covariate.
    # A column of words that says failed or still running is the status, not a covariate.
    said = None if censor else _word_status(df, {unit} if unit else set())
    counts = {str(c) for c in df.columns if _is_count_column(df, c)}
    extra = [str(c) for c in df.columns if str(c) not in (unit, censor, *times, *counts)
             and not (said and str(c) == said[0])
             and not (not pd.api.types.is_numeric_dtype(df[c]) and df[c].nunique(dropna=True) == len(df))]
    repeat = bool(ru and ru["kind"] == "recurrent" and not start_stop
                  and (censor or not any(pd.api.types.is_numeric_dtype(df[c]) for c in extra
                                         if (df.groupby(unit)[c].nunique(dropna=True) > 1).any())))
    # The outcome written once per unit (on its last row) with readings on the
    # other rows is life data plus measurements, not changing covariates.
    outcome_once = bool(unit and censor) and bool(
        df[censor].notna().sum() < len(df) and df[censor].notna().groupby(df[unit]).sum().max() <= 1)
    for c in extra:
        varies = bool(unit) and bool((df.groupby(unit)[c].nunique(dropna=True) > 1).any())
        if varies and not start_stop and not pd.api.types.is_numeric_dtype(df[c]):
            # Text that changes along a unit's rows outside start/stop periods
            # is an event's or a life's own detail (its cause or failure mode),
            # not a covariate: several lives per item aren't changing covariates.
            continue
        if not varies:
            tags.add("Covariates")
        elif censor and not (outcome_once and pd.api.types.is_numeric_dtype(df[c])):
            tags.add("Time-varying covariates")
        elif pd.api.types.is_numeric_dtype(df[c]):
            tags.add("Measurements")
        else:
            tags.add("Time-varying covariates")
    # Several rows per unit with a status column are recurrent events, unless
    # the rows are periods of changing covariates (start/stop).
    if repeat:
        tags.add("Repairable")
    elif censor or (times and "Measurements" not in tags):
        # One life per unit (or per start/stop period). Readings alone have no
        # failure times, so they're only non-repairable life data when the file
        # also says which units failed (a status column).
        tags.add("Non-repairable")
    use_for: list[str] = []
    covs = "Covariates" in tags
    if "Measurements" in tags:
        if censor:
            # Life data and readings in one long table: the outcome once per
            # unit, a reading on every row (the split offered on its page).
            use_for += ["Condition and life model", "Degradation model", "Non-repairable model"]
        else:
            use_for += ["Degradation model", "Condition and life model (once life data is added)"]
    elif censor and unit and ("Time-varying covariates" in tags or start_stop):
        use_for.append("Non-repairable model with time-varying covariates")
    elif repeat:
        use_for.append("Repairable model" + (" with covariates" if covs else ""))
    elif censor or times:
        use_for.append("Non-repairable model" + (" with covariates" if covs else ""))
        use_for.append("Condition and life model (once measurements are added)")
    out_tags = [t for t in TAGS if t in tags]
    return {"tags": out_tags, "use_for": use_for, "summary": _summary(df, unit, censor, out_tags, times),
            "time_unit": _time_unit(times)}


def _detect_with_reading(df: pd.DataFrame, reading: dict, roles: dict) -> dict:
    """``detect_tags`` for a table with a saved reading (see there)."""
    stream = bool(reading.get("one_stream")) and not roles["i"] and not roles["m"]
    if stream:
        # Every row is an event of one stream (one fleet, one system): the
        # fit's own copy gets a one-value item column; the data is unchanged.
        from backend.recurrent import ONE_STREAM_COLUMN, ONE_STREAM_NAME

        df = df.assign(**{ONE_STREAM_COLUMN: ONE_STREAM_NAME})
        roles = {**roles, "i": ONE_STREAM_COLUMN}
    unit = roles["i"] or None
    times = [roles["x"]] if roles["x"] else [roles["xl"], roles["xr"]]
    interval = bool(roles["xl"])
    tags: set[str] = set()
    if roles["m"]:
        tags.add("Measurements")
    if reading.get("z"):
        tags.add("Covariates")
    # Events of a repairable unit: the reading's time rises along each item's
    # rows. Ages since each part was fitted (one life per row) don't, nor does
    # inspection data (a range per row is one life found failed or passed).
    repeat = False
    start_stop = bool(roles["tl"] and roles["tr"]) or _periods(df, unit, roles)
    if unit and not interval and not roles["m"] and not start_stop:
        rows = df[[unit, roles["x"]]].dropna()
        steps = rows.groupby(unit)[roles["x"]].diff().dropna()
        # Two failures logged at the same value (a tie, or one entered twice)
        # are still repeat failures of that unit: the time never goes back.
        repeat = bool(len(steps)) and bool((steps >= 0).all()) and float((steps > 0).mean()) >= 0.8
    repeat = repeat or stream  # said on purpose, in whatever order the rows are
    if repeat:
        tags.add("Repairable")
    elif roles["c"] or reading.get("all_failed") or not roles["m"]:
        tags.add("Non-repairable")
    if start_stop and unit and reading.get("z"):
        # Start and stop rows whose covariates change along a unit's rows
        # ("Covariates" stays only for those that don't).
        z = [c for c in reading.get("z") or [] if c in df.columns]
        varies = [bool((df.groupby(unit)[c].nunique(dropna=True) > 1).any()) for c in z]
        if any(varies):
            tags.add("Time-varying covariates")
            if all(varies):
                tags.discard("Covariates")
    covs = "Covariates" in tags
    use_for: list[str] = []
    if roles["m"]:
        if roles["c"]:
            use_for += ["Condition and life model", "Degradation model", "Non-repairable model"]
        else:
            use_for += ["Degradation model", "Condition and life model (once life data is added)"]
    elif roles["c"] and unit and start_stop:
        use_for.append("Non-repairable model with time-varying covariates")
    elif repeat:
        use_for.append("Repairable model" + (" with covariates" if covs else ""))
    else:
        use_for.append("Non-repairable model" + (" with covariates" if covs else ""))
        use_for.append("Condition and life model (once measurements are added)")
    out_tags = [t for t in TAGS if t in tags]
    summary = _periods_summary(df, reading, roles) if start_stop and unit and not repeat else None
    return {"tags": out_tags, "use_for": use_for,
            "summary": summary or _reading_summary(df, reading, roles, out_tags),
            "time_unit": _time_unit(times)}


def _periods_summary(df: pd.DataFrame, reading: dict, roles: dict) -> str | None:
    """The count for start and stop rows: each unit is one life, split into
    stretches, so "80 motors · 55 failed" (its status column read with its
    meanings), not one life per row. None when the status can't be read."""
    unit = roles["i"]
    noun = _noun(_id_column(df, unit))
    n_units = int(df[unit].nunique(dropna=True))
    units = f"{n_units:,} {_plural(noun, n_units)}"
    c = roles["c"]
    if not c:
        return units
    plain = {**reading, "xl": "", "xr": "", "tl": "", "tr": "", "x": roles["x"] or roles["xr"]}
    codes = reading_codes(df, plain, {**roles, "xl": "", "xr": "", "tl": "", "tr": "", "x": plain["x"]})
    if codes is None:
        return None
    failed = int((codes == 0).sum())
    return f"{units} · {failed:,} failed"


def _periods(df: pd.DataFrame, unit: str | None, roles: dict) -> bool:
    """Whether a reading's rows are stretches of each unit's one life (start
    and stop rows), not repeat failures: each row starts (tl, or xl of a
    range) where the unit's previous row stopped (x, or xr), on most rows."""
    if not unit or roles["m"]:
        return False
    start, stop = (roles["tl"], roles["x"]) if roles["tl"] and roles["x"] else (
        (roles["xl"], roles["xr"]) if roles["xl"] and roles["xr"] and not roles["x"] else ("", ""))
    if not start:
        return False
    try:
        rows = df[[unit, start, stop]].dropna(subset=[unit])
        lo = pd.to_numeric(rows[start], errors="coerce")
        hi = pd.to_numeric(rows[stop], errors="coerce")
    except (KeyError, TypeError):
        return False
    previous = hi.groupby(rows[unit]).shift(1)
    follows = previous.notna() & lo.notna()
    return int(follows.sum()) >= 2 and float((lo[follows] == previous[follows]).mean()) >= 0.8


def reading_codes(df: pd.DataFrame, reading: dict, roles: dict | None = None) -> pd.Series | None:
    """Each row's censor code (0 failed, 1 still running, -1, 2) as a fit from
    the dataset's reading reads it: its status column with c_map or c_invert,
    a failure-mode column's blanks as still running when there is no status
    column, "every row failed", and an xl/xr range read as inspection data. None when
    the reading doesn't say which rows failed, or a row can't be read."""
    from backend import fitting  # local: only the summary needs it

    roles = roles or _reading_roles(df, reading)
    if roles is None:
        return None
    c = roles["c"]
    codes = None
    try:
        if c:
            if reading.get("c_map"):
                codes = pd.to_numeric(fitting.map_censor_column(df, c, reading["c_map"])[c], errors="coerce")
            elif reading.get("c_invert"):
                codes = fitting.invert_censor_column(df, c)[c]
            elif not pd.api.types.is_numeric_dtype(df[c]):
                # Words with no map saved: what each says ("Failed", "Running").
                codes = df[c].map(lambda v: None if pd.isna(v) else status_code(str(v).strip(), c))
                codes = pd.to_numeric(codes, errors="coerce")
            else:
                codes = pd.to_numeric(df[c], errors="coerce")
            if codes.isna().any():
                return None
        elif roles["e"] and not roles["xl"]:
            # No status column beside a failure-mode one: a blank mode is a
            # unit still running, as the fit by failure mode and the fit
            # step's count read it (compare_groups.statuses_from_modes).
            from backend.services.compare_groups import _label

            codes = pd.Series([1 if _label(v) is None else 0 for v in df[roles["e"]].tolist()], index=df.index)
        elif reading.get("all_failed"):
            codes = pd.Series(0, index=df.index)
        if roles["xl"]:
            frame, mapping = df, {k: v for k, v in roles.items() if v and k in ("x", "xl", "xr")}
            if roles["x"]:
                # An exact value on some rows, a range on others: one range each.
                frame = df.assign(_codes=codes) if codes is not None else df
                frame, mapping = fitting.combine_exact_and_ranges(frame, mapping)
                codes = frame["_codes"] if codes is not None else None
            read = fitting.read_interval_rows(
                frame[mapping["xl"]].to_numpy(dtype=float), frame[mapping["xr"]].to_numpy(dtype=float),
                None if codes is None else codes.to_numpy(dtype=float))
            lo, hi = read["xl"], read["xr"]
            got = read.get("c")
            codes = pd.Series(list(got) if got is not None else [0 if a == b else 2 for a, b in zip(lo, hi)],
                              index=frame.index)
            codes = _first_look(codes, lo)
    except FitError:
        return None
    return codes


def _reading_summary(df: pd.DataFrame, reading: dict, roles: dict, tags: list[str]) -> str:
    """The list's count for a table read by its saved reading: "10 avs · 0
    failed", "10 avs · 19 lives · 9 failed between inspections",
    "10 trucks · 71 failures", "30 bearings · 193 readings"."""
    unit = roles["i"] or None
    from backend.recurrent import ONE_STREAM_COLUMN

    noun = "stream" if unit == ONE_STREAM_COLUMN else _noun(_id_column(df, unit))
    n_units = int(df[unit].nunique(dropna=True)) if unit else len(df)
    units = f"{n_units:,} {_plural(noun, n_units)}"
    if "Measurements" in tags:
        return f"{units} · {len(df):,} readings"
    codes = reading_codes(df, reading, roles)
    weights = pd.Series(1.0, index=df.index)
    if roles["n"]:
        values = pd.to_numeric(df[roles["n"]], errors="coerce")
        if values.notna().all() and (values >= 0).all():
            weights = values.astype(float)
    if codes is not None and len(codes) != len(df):
        codes = None
    if codes is not None:
        codes = pd.Series(codes.to_numpy(), index=df.index)

    def count(mask) -> int:
        return int(round(float(weights[mask].sum())))

    if "Repairable" in tags:
        if codes is None:
            return units
        n = count(codes == 0)
        return f"{units} · {n:,} {_plural('failure', n)}"
    lives = count(pd.Series(True, index=df.index))
    parts = [units]
    if unit and lives != n_units:
        parts.append(f"{lives:,} {'life' if lives == 1 else 'lives'}")
    elif not unit:
        parts = [f"{lives:,} {_plural(noun, lives)}"]
    if codes is None:
        return " · ".join(parts)
    failed, interval, left = count(codes == 0), count(codes == 2), count(codes == -1)
    parts += _failed_parts(failed, interval, left)
    return " · ".join(parts)


def with_measurements(primary: dict, part: DatasetPart, readings: dict | None = None) -> dict:
    """The tags of a dataset with both parts: its table's, plus Measurements
    for the part; "use for" leads with condition and life; the summary adds
    the readings. ``readings`` is ``detect_tags`` of the part (for its time
    unit) when the table names none."""
    tags = [t for t in TAGS if t in set(primary.get("tags") or []) | {"Measurements"}]
    use_for = ["Condition and life model"]
    use_for += [u for u in primary.get("use_for") or [] if not u.startswith("Condition and life")]
    if "Degradation model" not in use_for:
        use_for.append("Degradation model")
    summary = primary.get("summary") or ""
    readings_text = f"{part.n_rows:,} readings"
    summary = f"{summary} · {readings_text}" if summary else readings_text
    return {"tags": tags, "use_for": use_for, "summary": summary,
            "time_unit": primary.get("time_unit") or (readings or {}).get("time_unit")}


# Units a life or usage axis is measured in, as SurPyval names them.
_TIME_UNITS = frozenset({"second", "minute", "hour", "day", "week", "month", "year",
                         "cycle", "kilometer", "mile", "meter"})


def _time_unit(times: list[str]) -> str | None:
    """The unit the time column names ("engine_hours" → "hour"), or None. A
    suggestion for fitting; the model stores the unit.

    SurPyval reads the words with pint: ``same_unit`` says whether a word
    names one of the units here. (Up to 0.26 ``normalise_unit`` gave pint's
    name for a word; from 0.27 it keeps the label as typed, #1218 there.)"""
    try:
        from surpyval.utils.units import same_unit
    except ImportError:  # an older SurPyval: no units
        return None
    for col in times:
        for word in re.split(r"[_\s\-()/]+", col):
            if not word:
                continue
            for unit in _TIME_UNIT_ORDER:
                try:
                    if same_unit(word, unit):
                        return unit
                except Exception:  # noqa: BLE001 - not a unit
                    break
    return None


#: The units in a fixed order, so the answer never depends on set order.
_TIME_UNIT_ORDER = tuple(sorted(_TIME_UNITS))


_GENERIC_ID_RE = re.compile(r"^(id|ids|unit|units|item|items|serial|sn|tag|no|number|name|asset_id|unit_id|item_id)$", re.IGNORECASE)


def _plural(word: str, n: int) -> str:
    if n == 1:
        return word
    if word.endswith("y") and word[-2:-1] not in "aeiou":
        return word[:-1] + "ies"
    if word.endswith(("s", "x", "ch", "sh")):
        return word + "es"
    return word + "s"


def _noun(col: str | None) -> str:
    """What a row's unit is called, from its ID column ("pump" → pumps)."""
    if not col:
        return "unit"
    word = re.sub(r"[_\s-]*(id|no|number|serial|sn|tag)\.?$", "", str(col).strip(), flags=re.IGNORECASE)
    word = re.sub(r"[_-]+", " ", word).strip().lower()
    if not word or _GENERIC_ID_RE.match(word) or len(word) > 20:
        return "unit"
    return word[:-1] if word.endswith("s") and not word.endswith("ss") else word


def _id_column(df: pd.DataFrame, unit: str | None) -> str | None:
    if unit:
        return unit
    for c in df.columns:
        if not pd.api.types.is_numeric_dtype(df[c]) and df[c].nunique(dropna=True) == len(df):
            return str(c)
    return None


# A status column of words, read as the fit wizard reads it
# (frontend/src/datasetGuess.js): what each value means, by the value and,
# for yes / no, by the column's name.
_STATUS_NAME_RE = re.compile(
    r"\b(status|state|fail|failed|failure|failures|censor|censored|censoring|cens|event|events|suspend|suspended"
    r"|suspension|suspensions|running|outcome|survived|alive|dead)\b", re.IGNORECASE)
_NOT_STATUS_RE = re.compile(
    r"\b(mode|modes|cause|causes|type|code|description|desc|reason|date|time|hours?|comment|comments|notes?)\b",
    re.IGNORECASE)
_FAILED_VALUE_RE = re.compile(
    r"(f|fail|failed|failure|failures|fault|faulty|broken|broke|dead|died|event|down|u ?/ ?s|unserviceable|defect"
    r"|defective|tripped|failed in service)", re.IGNORECASE)
_RUNNING_VALUE_RE = re.compile(
    r"(s|r|run|running|still running|suspended|suspension|susp|censored|survived|survivor|alive|ok|okay|working"
    r"|operating|operational|in service|in-service|active|serviceable|good|healthy|removed|retired|planned"
    r"|preventive)", re.IGNORECASE)
_YES_RE = re.compile(r"(y|yes|true|t)", re.IGNORECASE)
_NO_RE = re.compile(r"(n|no|false)", re.IGNORECASE)
_RUNNING_NAME_RE = re.compile(r"\b(censor|censored|censoring|cens|suspend|suspended|suspension|running|survived|alive)\b",
                              re.IGNORECASE)
# A failure-mode column: a blank mode is a unit that hasn't failed.
_MODE_NAME_RE = re.compile(r"\b(mode|modes|cause|causes)\b", re.IGNORECASE)
_COUNT_NAME_RE = re.compile(r"(n|count|counts|qty|quantity|units|number of units)", re.IGNORECASE)
# The two times of inspection data: when the unit last worked and when it was found failed.
_EARLIEST_RE = re.compile(r"(^xl$|last[_ ]?ok|passed|earliest|shortest|lower|^left$|from)", re.IGNORECASE)
_LATEST_RE = re.compile(r"(^xr$|found|failed|latest|longest|upper|^right$|until)", re.IGNORECASE)


def _name_words(name) -> str:
    return re.sub(r"[_\-./()\[\]#:]+", " ", re.sub(r"([a-z])([A-Z])", r"\1 \2", str(name or ""))).strip()


# A phrase of status words ("Removed, OK", "Found failed", "OK at last
# check"): read by its words when they all point one way and nothing negates
# them ("not failed" is left for the person to say). The same rule as the fit
# wizard's ``guessStatusMeaning`` (frontend/src/datasetGuess.js).
_PHRASE_FAILED = frozenset({"fail", "failed", "failure", "fault", "faulty", "broken", "broke", "dead", "died",
                            "unserviceable", "defect", "defective", "tripped", "seized", "burst", "leaking",
                            "leaked", "cracked", "worn"})
_PHRASE_RUNNING = frozenset({"ok", "okay", "running", "suspended", "suspension", "censored", "survived", "alive",
                             "working", "operating", "operational", "serviceable", "good", "healthy", "removed",
                             "retired", "planned", "preventive", "still", "active", "unfailed"})
_PHRASE_NEGATION = frozenset({"not", "no", "non", "never", "without", "un", "nil"})


def status_code(value, column: str = "") -> int | None:
    """What one status value means: 0 failed, 1 still running, None when it
    can't be told. Words by their meaning ("Failed", "Running", "F" / "S"),
    yes / no by the column's name (a "running" column's yes is still
    running), and phrases of status words ("Removed, OK", "Found failed")."""
    v = str(value).strip() if value is not None else ""
    if not v:
        return None
    if _FAILED_VALUE_RE.fullmatch(v):
        return 0
    if _RUNNING_VALUE_RE.fullmatch(v):
        return 1
    words = _name_words(column)
    running_name = bool(_RUNNING_NAME_RE.search(words)) and not _FAILED_NAME_RE.fullmatch(str(column).strip())
    if _YES_RE.fullmatch(v):
        return 1 if running_name else 0
    if _NO_RE.fullmatch(v):
        return 0 if running_name else 1
    tokens = set(re.findall(r"[a-z]+", v.lower()))
    if not tokens or tokens & _PHRASE_NEGATION:
        return None
    failed, running = bool(tokens & _PHRASE_FAILED), bool(tokens & _PHRASE_RUNNING)
    if failed != running:
        return 0 if failed else 1
    return None


def status_column(df: pd.DataFrame, skip: set | None = None) -> str | None:
    """The column that most likely says which units failed: a 0/1 flag named
    like a status (``_censor_column``), else a column of a few words named like
    one ("Status": Failed / Removed, OK). None when nothing looks like it.
    Compare groups preselects it, so still-running units are never counted as
    failures by default."""
    skip = skip or set()
    flag = _censor_column(df)
    if flag and flag not in skip and _CENSOR_NAME_RE.search(flag):
        return flag
    for col in df.columns:
        if str(col) in skip or pd.api.types.is_numeric_dtype(df[col]):
            continue
        words = _name_words(col)
        if not _STATUS_NAME_RE.search(words) or _NOT_STATUS_RE.search(words):
            continue
        values = df[col].dropna().astype(str).str.strip()
        if values.empty or values.nunique() > 12:
            continue
        known = sum(1 for v in values.unique() if status_code(v, str(col)) is not None)
        if known * 2 >= values.nunique():
            return str(col)
    return None


def _word_status(df: pd.DataFrame, skip: set) -> tuple[str, pd.Series] | None:
    """A text column that says failed or still running on every row, and its
    values as censor codes (0 failed, 1 running); None when no column does."""
    for col in df.columns:
        if str(col) in skip or pd.api.types.is_numeric_dtype(df[col]):
            continue
        words = _name_words(col)
        if not _STATUS_NAME_RE.search(words) or _NOT_STATUS_RE.search(words):
            continue
        values = df[col].dropna().astype(str).str.strip()
        if values.empty or len(values) != len(df) or values.nunique() > 12:
            continue

        def code(v, col=str(col)):
            return status_code(v, col)

        codes = values.map(code)
        if codes.notna().all():
            return str(col), codes.astype(int)
    return None


def _interval_pair(df: pd.DataFrame, times: list[str]) -> tuple[str, str] | None:
    """The earliest and latest possible failure time of inspection data: two
    time columns named like "last ok" and "found failed" (or xl / xr, lower /
    upper), the first never after the second."""
    for a in times:
        for b in times:
            if a == b or not (_EARLIEST_RE.search(a) and _LATEST_RE.search(b)):
                continue
            both = df[a].notna() & df[b].notna()
            if both.any() and bool((df[a][both] <= df[b][both]).all()) and not (df[a].isna() & df[b].isna()).any():
                return a, b
    return None


def life_counts(df: pd.DataFrame, censor: str | None = None, times: list[str] | None = None) -> dict | None:
    """How many units a table of life data holds and what happened to them:
    ``{units, failed, ranged, running}``. ``failed`` failed at a known time,
    ``ranged`` were found failed (between two inspections, or at the first
    one), ``running`` hadn't failed. Read from the status column (0 / 1 codes
    by the column's name, words by their meaning), the two times of
    inspection data, a failure-mode column whose blanks are units still
    running, and a count column. None when the table doesn't say which units
    failed: better no count than a guess."""
    from backend import fitting  # local: only the summary needs it

    n_rows = len(df)
    codes = None
    skip = {censor} if censor else set()
    if censor:
        raw = pd.to_numeric(df[censor], errors="coerce")
        if raw.isna().any():
            return None
        # A flag named "failed" / "event" is 1 = failed; left (-1) and interval (2) stay.
        flip = one_means_failed(censor)
        codes = raw.where(~raw.isin((0, 1)), 1 - raw) if flip else raw
    else:
        words = _word_status(df, skip)
        if words:
            skip.add(words[0])
            codes = words[1]
    pair = _interval_pair(df, [t for t in (times or []) if t not in skip])
    if pair:
        try:
            read = fitting.read_interval_rows(
                df[pair[0]].to_numpy(dtype=float), df[pair[1]].to_numpy(dtype=float),
                None if codes is None else codes.to_numpy(dtype=float))
        except FitError:
            return None
        lo, hi = read["xl"], read["xr"]
        codes = pd.Series(read["c"] if "c" in read else [0 if a == b else 2 for a, b in zip(lo, hi)], index=df.index)
        codes = _first_look(codes, lo)
    if codes is None:
        modes = [c for c in df.columns if not pd.api.types.is_numeric_dtype(df[c])
                 and _MODE_NAME_RE.search(_name_words(c)) and 0 < df[c].isna().sum() < n_rows]
        if not modes:
            return None
        codes = df[modes[0]].isna().astype(int)
    weights = pd.Series(1.0, index=df.index)
    for col in df.columns:
        if str(col) in skip or not _COUNT_NAME_RE.fullmatch(str(col).strip()):
            continue
        values = pd.to_numeric(df[col], errors="coerce")
        if pd.api.types.is_numeric_dtype(df[col]) and values.notna().all() and (values == values.round()).all() \
                and (values >= 0).all():
            weights = values.astype(float)
            break

    def count(mask) -> int:
        return int(round(float(weights[mask].sum())))

    return {"units": count(codes.notna()), "failed": count(codes == 0), "ranged": count(codes.isin((-1, 2))),
            "interval": count(codes == 2), "left": count(codes == -1), "running": count(codes == 1)}


def _first_look(codes: pd.Series, lo) -> pd.Series:
    """A window that opens at zero is a failure found at the first look (left
    censored), as the fit step counts it (``fitting``'s summary): so the
    dataset's count and the fit's agree."""
    lo = np.asarray(lo, dtype=float)
    if len(lo) != len(codes):
        return codes
    return codes.where(~((codes == 2) & (lo <= 0)), -1)


def _failed_parts(failed: int, interval: int, left: int) -> list[str]:
    """The failure counts of a summary, worded as the fit step words them: a
    unit found failed at its first inspection didn't fail *between* two
    inspections, so it is counted on its own."""
    parts = []
    if failed or not (interval or left):
        parts.append(f"{failed:,} failed")
    if interval:
        parts.append(f"{interval:,} failed between inspections")
    if left:
        parts.append(f"{left:,} found failed at the first inspection")
    return parts


def _summary(df: pd.DataFrame, unit: str | None, censor: str | None, tags: list[str],
             times: list[str] | None = None) -> str:
    """The list's count: units of the dataset's own noun, and what happened to them,
    e.g. "40 pumps · 19 failed", "10 trucks · 71 failures", "30 bearings · 193 readings".
    Life data that doesn't say which units failed gets the units alone, unless
    it is plain times with nothing else that could say ("all failed")."""
    idc = _id_column(df, unit)
    noun = _noun(idc)
    n_units = int(df[unit].nunique(dropna=True)) if unit else len(df)
    units = f"{n_units:,} {_plural(noun, n_units)}"
    if "Measurements" in tags:
        return f"{units} · {len(df):,} readings"
    if "Repairable" in tags:
        failed_flag = 1 if censor and one_means_failed(censor) else 0
        n = int((df[censor] == failed_flag).sum()) if censor else len(df)
        return f"{units} · {n:,} {_plural('failure', n)}"
    counts = None if unit else life_counts(df, censor, times)
    if counts is None:
        if censor:  # several rows per unit with a flag (start and stop rows)
            failed_flag = 1 if one_means_failed(censor) else 0
            return f"{units} · {int((df[censor] == failed_flag).sum()):,} failed"
        # No status, and nothing that looks like one left unread (a column
        # named like a status, a second time): every row is a failure.
        unsure = len(times or []) > 1 or any(
            _STATUS_NAME_RE.search(_name_words(c)) and not _NOT_STATUS_RE.search(_name_words(c))
            for c in df.columns if str(c) not in (times or []))
        return f"{units} · all failed" if "Non-repairable" in tags and not unsure else units
    units = f"{counts['units']:,} {_plural(noun, counts['units'])}"
    parts = [units]
    parts += _failed_parts(counts["failed"], counts["interval"], counts["left"])
    return " · ".join(parts)


_TAG_CACHE: dict[str, dict] = {}
_READING_KEYS = ("x", "xl", "xr", "c", "n", "tl", "tr", "i", "m", "e", "c_invert", "c_map", "all_failed", "one_stream",
                 "record_end", "unit")


def with_reading_covariates(detected: dict, z: list[str]) -> dict:
    """The tags with "Covariates" (and "Time-varying covariates") as the
    dataset's reading says: only when the reading includes covariates (its
    ``z``). The columns alone can't tell an id marked not used, or a failure
    mode read as ``e``, from a covariate."""
    tags = set(detected.get("tags") or [])
    has = bool(z)
    if has and "Time-varying covariates" not in tags:
        tags.add("Covariates")
    elif not has:
        # No covariates in the reading: nothing changes over time either.
        tags.discard("Covariates")
        tags.discard("Time-varying covariates")
    suffix = " with covariates"
    use_for = []
    for u in detected.get("use_for") or []:
        if u == "Non-repairable model with time-varying covariates" and not has:
            u = "Non-repairable model"
        if u in ("Non-repairable model", "Repairable model", "Non-repairable model" + suffix,
                 "Repairable model" + suffix):
            u = u.removesuffix(suffix) + (suffix if "Covariates" in tags else "")
        use_for.append(u)
    return {**detected, "tags": [t for t in TAGS if t in tags], "use_for": use_for}


def _tag_key(dataset: Dataset, last_mapping: dict | None = None) -> str:
    """The tag cache's key for a dataset: its tables' checksums (datasets are
    content-addressed) and how its rows are read."""
    part = dataset.measurements
    reading = dataset.reading if isinstance(dataset.reading, dict) else None
    count_reading = None if reading else count_reading_of(last_mapping)
    z = None if reading is None else sorted(str(c) for c in reading.get("z") or [])
    # The reading decides how the rows are counted (which column says failed,
    # and which way round), so a changed reading is a new entry.
    read_key = "" if reading is None else json.dumps(
        {k: reading.get(k) for k in (*_READING_KEYS, "z")}, sort_keys=True, default=str)
    if count_reading is not None:
        read_key = "count:" + json.dumps(count_reading, sort_keys=True, default=str)
    return ((dataset.checksum or dataset.id) + (f"|{part.checksum}" if part is not None else "")
            + ("" if z is None else "|z:" + "\x1f".join(z)) + ("" if not read_key else "|r:" + read_key))


def dataset_tags(dataset: Dataset, last_mapping: dict | None = None) -> dict:
    """``detect_tags`` for a saved dataset (with its measurements part folded
    in), cached by its content (datasets are content-addressed, so the
    checksums name the tables). ``last_mapping``: how the newest model fitted
    from it read its columns (``dataset_reading.last_model_mapping``); with no
    saved reading, the count is read that way, as the dataset's page and the
    fit wizard read it."""
    part = dataset.measurements
    reading = dataset.reading if isinstance(dataset.reading, dict) else None
    count_reading = None if reading else count_reading_of(last_mapping)
    z = None if reading is None else sorted(str(c) for c in reading.get("z") or [])
    key = _tag_key(dataset, last_mapping)
    if key not in _TAG_CACHE:
        try:
            out = detect_tags(load_dataframe(dataset), reading, count_reading)
            if z is not None:
                out = with_reading_covariates(out, z)
            if part is not None:
                readings = None
                if not out.get("time_unit"):
                    try:
                        readings = detect_tags(read_dataframe(bytes(part.data)))
                    except Exception:  # noqa: BLE001 - its time unit is only a suggestion
                        readings = None
                out = with_measurements(out, part, readings)
            _TAG_CACHE[key] = out
        except Exception:  # noqa: BLE001 - an unreadable file just has no tags
            _TAG_CACHE[key] = {"tags": [], "use_for": [], "summary": "", "time_unit": None}
        if len(_TAG_CACHE) > 5000:
            _TAG_CACHE.pop(next(iter(_TAG_CACHE)))
    out = _TAG_CACHE[key]
    if not out.get("time_unit"):
        # The columns don't name a unit ("time"), but the unit typed for the data
        # (its saved reading) or for the newest fit of it does: show that one.
        typed = typed_time_unit((reading or {}).get("unit") or (last_mapping or {}).get("unit"))
        if typed:
            out = {**out, "time_unit": typed}
    return out


def typed_time_unit(unit) -> str | None:
    """A unit someone typed ("Hours", "operating hours", "cycles"), in the
    singular form the dataset's ``time_unit`` uses ("hour", "cycle"), or None
    for none or "No unit". A unit of time is named the way the column guess
    names it; anything else keeps its own word, lower case."""
    text = str(unit or "").strip()
    if not text or text.lower() in ("units", "unitless", "no unit"):
        return None
    known = _time_unit([text])
    if known:
        return known
    word = text.lower()
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def profile(dataset: Dataset) -> dict:
    """What the dataset page needs beyond the preview: each column's count of
    distinct values (to pick a sensible "split by"), whether the rows are
    unit histories (``repeated_units``), and — for a dataset whose one table
    holds life data and readings together — how it would ``split``."""
    df = load_dataframe(dataset)
    distinct = {str(c): int(df[c].nunique(dropna=True)) for c in df.columns}
    return {
        "distinct": distinct,
        # A few-valued column's values and their rows ({"Failed": 35, ...}), so
        # Compare groups can say what each status value means, as the fit does.
        "values": {str(c): {_value_label(v): int(k) for v, k in df[c].value_counts(dropna=True).items()}
                   for c in df.columns if 0 < distinct[str(c)] <= 12},
        "status_column": status_column(df),
        "repeated_units": repeated_units(df),
        "split": None if dataset.measurements is not None else split_plan(df),
    }


def _value_label(v) -> str:
    """A cell as the status maps match it: 1.0 reads "1"."""
    if isinstance(v, (float, np.floating)) and float(v).is_integer():
        return str(int(v))
    return str(v)


def dependents_message(dependents: list[dict]) -> str:
    """"Dataset is used by 2 model(s): “Seal ALT” (ALT model), …" — the
    refusal both delete paths give."""
    shown = ", ".join(f"“{d['name']}”" + ("" if d["kind"] == "model" else f" ({d['kind']})")
                      for d in dependents[:3])
    more = "" if len(dependents) <= 3 else f" and {len(dependents) - 3} more"
    return f"Dataset is used by {len(dependents)} model(s): {shown}{more}."


def update_details(db, dataset_id: str, owner_id: str, name: str | None = None,
                   notes: str | None = None) -> Dataset | None:
    """Rename an owned dataset and/or set its notes (``notes=""`` clears them).
    Never touches the data. Returns None if it doesn't exist or isn't owned
    (shared samples are read-only)."""
    fields: dict = {}
    if name is not None:
        fields["name"] = name
    if notes is not None:
        fields["notes"] = notes or None
    if fields:
        res = db.datasets.update_one({"_id": dataset_id, "owner_id": owner_id}, {"$set": fields})
        if res.matched_count == 0:
            return None
    return from_doc(Dataset, db.datasets.find_one({"_id": dataset_id, "owner_id": owner_id}))


def delete_dataset(db, dataset_id: str, owner_id: str) -> bool:
    """Remove an owned dataset. Returns False if it does not exist / not owned.

    Callers should refuse deletion while models still reference the dataset.
    """
    result = db.datasets.delete_one({"_id": dataset_id, "owner_id": owner_id})
    return result.deleted_count > 0
