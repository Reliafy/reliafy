"""One sheet, several datasets: split an upload by a column, one dataset per value."""

from __future__ import annotations

import csv
import io

from backend import storage
from backend.db import from_doc
from backend.fitting import FitError
from backend.schema import Dataset
from backend.services.data.datasets import _insert, find_reusable, set_reading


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
