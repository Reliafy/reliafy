"""A warranty table (a "Nevada chart") read as life data.

A warranty or field-return database is often kept as a triangle: one row per
shipment (or sales, or build) month with the units shipped in it, and one
column per later month holding how many of that shipment came back in it. The
newest shipment has had the least time in service, so its row is the
shortest, and the table is a staircase.

Two layouts are read:

- ``"warranty"`` (the staircase): the columns are calendar periods, the first
  being the first period in which the first shipment could come back, each
  later shipment starting one column further right. Every shipment is
  observed up to the last column.
- ``"warranty_age"``: the columns are periods in service, so every row starts
  in the first column and ends at its first blank cell.

The table as text: a header row is optional; each row is the shipment's label
(any text), the number shipped, then its returns (a blank cell is no count).

The reading is SurPyval's :class:`surpyval.NevadaTable` (``to_xcnt()`` with
its defaults: interval ages, every unit starting at the start of its
shipment period): a return in a shipment's ``k``-th period in service failed
some time in ``(k - 1, k]`` periods (interval censored, ``c = 2``), pooled
over the shipments; each shipment's units not returned are still working at
its age on the last period (right censored, ``c = 1``), pooled by age.
SurPyval 0.30 has the class; the app runs 0.29, so the reading is written out
here and checked against SurPyval's in the tests
(``backend/tests/test_warranty_table.py``).

The dataset is saved as the CSV of that data (columns ``xl``, ``xr``, ``c``,
``n``) with the reading that names them, so it is an ordinary Non-repairable
dataset to everything downstream, as typed-in text is
(:mod:`backend.services.notation`).
"""

from __future__ import annotations

import csv
import io
import math
import re
from typing import Any

LAYOUTS = ("warranty", "warranty_age")
#: The most text a pasted table takes (the same as typed lives).
MAX_CHARS = 200_000
#: The most shipments (rows) and periods (columns) a table takes.
MAX_ROWS = 600
MAX_COLS = 600

#: The format, for refusals and the guide.
FORMAT = ("one row per shipment: its label, the number shipped, then its returns in each period "
          "(blank where there are none yet)")


#: A header that names a column of row totals rather than a period.
_TOTAL_HEADER = re.compile(r"^\s*(grand\s+)?(totals?|sum|cum(ulative|\.)?|all|ytd|to\s+date|"
                           r"(total|cumulative)\s+(returns?|claims?|failures?)|(returns?|claims?|failures?)\s+"
                           r"(total|to\s+date))\s*$", re.IGNORECASE)


class WarrantyTableError(ValueError):
    """A table that can't be read, with what to change."""


def _delimiter(text: str) -> str:
    """Tab, comma, semicolon or pipe, whichever the first row has most of."""
    first = next((ln for ln in text.splitlines() if ln.strip()), "")
    delim = max("\t,;|", key=first.count)
    if first.count(delim) == 0:
        raise WarrantyTableError(f"Only one column was found. A warranty table has {FORMAT}; separate the "
                                 "columns with commas or tabs (a paste from a spreadsheet has tabs).")
    return delim


def _number(cell: str) -> float | None:
    """A cell as a number, None when blank; raises ValueError when it isn't one."""
    s = cell.strip().replace(",", "") if cell is not None else ""
    if s in ("", "-", "–"):
        return None
    return float(s)


def _count(cell: str, where: str) -> float | None:
    try:
        v = _number(cell)
    except ValueError:
        raise WarrantyTableError(f"{where} is “{cell.strip()}”: give a whole number of units, or leave it "
                                 "blank.") from None
    if v is None:
        return None
    if not math.isfinite(v) or v < 0 or v != math.floor(v):
        raise WarrantyTableError(f"{where} is {cell.strip()}: give a whole, non-negative number of units.")
    return v


def parse(text: str) -> dict[str, Any]:
    """The table as ``{"labels", "shipped", "cells" (rows of floats, None for a blank), "periods" (the
    header's period labels, or None)}``, or a :class:`WarrantyTableError`."""
    if not isinstance(text, str) or not text.strip():
        raise WarrantyTableError(f"Nothing to read yet: paste the table, {FORMAT}.")
    if len(text) > MAX_CHARS:
        raise WarrantyTableError(f"That table is too long to read here ({len(text):,} characters; at most "
                                 f"{MAX_CHARS:,}).")
    delim = _delimiter(text)
    rows = [r for r in csv.reader(io.StringIO(text.strip("\n\r")), delimiter=delim)
            if any((c or "").strip() for c in r)]
    periods = None
    if rows:
        try:
            _number(rows[0][1] if len(rows[0]) > 1 else "")
            header = False
        except ValueError:
            header = True
        if header:
            periods = [c.strip() for c in rows[0][2:]]
            rows = rows[1:]
    if not rows:
        raise WarrantyTableError(f"No shipments to read: under the header, give {FORMAT}.")
    if len(rows) > MAX_ROWS:
        raise WarrantyTableError(f"The table has {len(rows):,} shipments; at most {MAX_ROWS} are read.")
    labels, shipped, cells = [], [], []
    for k, row in enumerate(rows, start=1):
        if len(row) < 3:
            raise WarrantyTableError(f"Shipment row {k} has {len(row)} cell{'' if len(row) == 1 else 's'}: give "
                                     f"{FORMAT}.")
        label = row[0].strip() or str(k)
        units = _count(row[1], f"The number shipped in row {k} (“{label}”)")
        if units is None:
            raise WarrantyTableError(f"Row {k} (“{label}”) has no number shipped (its second cell). The first "
                                     "cell is the shipment's label, the second the number shipped.")
        labels.append(label)
        shipped.append(units)
        cells.append([_count(c, f"Row {k} (“{label}”), period {j + 1}") for j, c in enumerate(row[2:])])
    width = max(len(r) for r in cells)
    # Columns blank in every row (a spreadsheet's trailing commas) are no periods.
    while width and all(len(r) < width or r[width - 1] is None for r in cells):
        width -= 1
    if width == 0:
        raise WarrantyTableError("No return periods were found: after each shipment's label and number shipped, "
                                 "give its returns in each period.")
    if width > MAX_COLS:
        raise WarrantyTableError(f"The table has {width:,} return periods; at most {MAX_COLS} are read.")
    cells = [(r + [None] * width)[:width] for r in cells]
    periods = (periods + [""] * width)[:width] if periods is not None else None
    notes: list[str] = []
    # A last column of row totals (most supplier tables have one) is no period: read as one it would add
    # each row's returns again at a later age, and claim periods in service the shipment hasn't had.
    if width >= 2:
        name = periods[-1] if periods is not None else ""
        if name and _TOTAL_HEADER.match(name):
            notes.append(f"Column “{name}” skipped: it holds each row's total, not a period's returns.")
            cells = [r[:-1] for r in cells]
            periods = periods[:-1]
            width -= 1
        elif _looks_like_totals(cells):
            where = f"The last column (“{name}”)" if name else "The last column"
            raise WarrantyTableError(
                f"{where} looks like each row's total, not a period: in every row it equals the sum of the "
                "returns before it. Delete that column (or the totals) and read again; read as a period it "
                "would count each row's returns twice.")
    return {"labels": labels, "shipped": shipped, "cells": cells, "periods": periods, "notes": notes}


def _looks_like_totals(cells: list[list[float | None]]) -> bool:
    """True when every row's last cell is the sum of its cells before it, and in at least one row that sum
    is of two or more returns (so a row with a single count doesn't decide it)."""
    telling = False
    for row in cells:
        last, before = row[-1], [v for v in row[:-1] if v is not None]
        if last is None or not before or last != sum(before):
            return False
        if sum(1 for v in before if v > 0) >= 2:
            telling = True
    return telling


def _by_age(table: dict[str, Any], layout: str) -> tuple[list[list[float]], list[int]]:
    """Each shipment's returns by period in service (``ages[i][k - 1]``: its ``k``-th period) and the
    number of periods it has been in service, as SurPyval's NevadaTable reads the layout."""
    cells, labels = table["cells"], table["labels"]
    S, P = len(cells), len(cells[0])
    ages: list[list[float]] = []
    observed: list[int] = []
    if layout == "warranty":
        if S > P:
            raise WarrantyTableError(
                f"The table has {S} shipments but {P} return periods: in the staircase each shipment starts one "
                f"column right of the one before, so the last one's first period is column {S}. Add its empty "
                "columns, or choose the layout by periods in service if every row starts in the first column.")
        for i, row in enumerate(cells):
            early = [j for j in range(i) if (row[j] or 0) > 0]
            if early:
                j = early[0]
                raise WarrantyTableError(
                    f"Row {i + 1} (“{labels[i]}”) has {row[j]:g} returns in period {j + 1}, before its first "
                    f"period in service (period {i + 1}): in the staircase each shipment starts one column right "
                    "of the one before. If every row starts in the first column, choose the layout by periods "
                    "in service.")
            observed.append(P - i)
            ages.append([v or 0.0 for v in row[i:]])
    else:
        for i, row in enumerate(cells):
            m = next((j for j, v in enumerate(row) if v is None), P)
            late = [j for j in range(m, P) if (row[j] or 0) > 0]
            if late:
                raise WarrantyTableError(
                    f"Row {i + 1} (“{labels[i]}”) has returns after a blank cell (period {m + 1}): by periods in "
                    "service a row ends at its first blank. If a later column isn't a period (a total, or another "
                    "count), delete that column. If the blank is a period in service with no returns, put 0 in "
                    "it.")
            if m == 0:
                raise WarrantyTableError(f"Row {i + 1} (“{labels[i]}”) has no periods in service: give 0 for "
                                         "each period it has been in service with no returns.")
            observed.append(m)
            ages.append([float(v) for v in row[:m]])
    for i, units in enumerate(table["shipped"]):
        if sum(ages[i]) > units:
            raise WarrantyTableError(
                f"Row {i + 1} (“{labels[i]}”) has {sum(ages[i]):g} returns but {units:g} units shipped. Check the "
                "row: are its cells returns to date (cumulative)? Give the returns in each period.")
    return ages, observed


def to_xcnt(table: dict[str, Any], layout: str = "warranty") -> tuple[list, list[int], list[int]]:
    """``(x, c, n)`` as ``NevadaTable(...).to_xcnt()`` gives them: ``x`` rows ``[lower, upper]`` in
    periods; the returns by period in service (interval censored, pooled over shipments), then the
    survivors by age (right censored, pooled, youngest first)."""
    if layout not in LAYOUTS:
        raise WarrantyTableError(f"layout must be one of {', '.join(LAYOUTS)}.")
    ages, observed = _by_age(table, layout)
    K = max(len(a) for a in ages)
    fail = [0.0] * K
    for a in ages:
        for k, v in enumerate(a):
            fail[k] += v
    x: list = []
    c: list[int] = []
    n: list[int] = []
    for k, v in enumerate(fail, start=1):
        if v > 0:
            x.append([float(k - 1), float(k)])
            c.append(2)
            n.append(int(v))
    pooled: dict[int, int] = {}
    for a, m, units in zip(ages, observed, table["shipped"]):
        pooled[m] = pooled.get(m, 0) + int(units - sum(a))
    for m in sorted(pooled):
        if pooled[m] > 0:
            x.append([float(m), float(m)])
            c.append(1)
            n.append(pooled[m])
    return x, c, n


def _fmt(v: float) -> str:
    return f"{int(v):,}" if v == int(v) else f"{v:,.4g}"


def read(text: str, unit: str | None = None, layout: str = "warranty") -> dict[str, Any]:
    """What the table says and the dataset it makes: ``{"summary", "counts", "shipments" (each row:
    label, shipped, in service, returned, survivors), "csv", "columns", "rows" (the first few, as cells),
    "n_rows", "reading"}``, or a :class:`WarrantyTableError` saying what to change."""
    if layout not in LAYOUTS:
        raise WarrantyTableError(f"layout must be one of {', '.join(LAYOUTS)}.")
    table = parse(text)
    ages, observed = _by_age(table, layout)
    x, c, n = to_xcnt(table, layout)
    total = int(sum(table["shipped"]))
    returned = int(sum(sum(a) for a in ages))
    if total == 0:
        raise WarrantyTableError("No units were shipped: the second cell of each row is the number shipped.")
    shipments = [{"label": lab, "shipped": int(units), "in_service": m, "returned": int(sum(a)),
                  "survivors": int(units - sum(a))}
                 for lab, units, a, m in zip(table["labels"], table["shipped"], ages, observed)]
    word = (unit or "").strip() or "periods"
    lo, hi = min(observed), max(observed)
    span = f"{_fmt(lo)}" if lo == hi else f"{_fmt(lo)} to {_fmt(hi)}"
    summary = (f"{len(shipments)} shipment{'' if len(shipments) == 1 else 's'}, {total:,} units: {returned:,} "
               f"returned in service, {total - returned:,} still in service ({span} {word})")
    if table["notes"]:
        summary += ". " + " ".join(table["notes"])
    header = ["xl", "xr", "c", "n"]
    rows = [[_cell(lo_), _cell(hi_), str(ci), str(ni)] for (lo_, hi_), ci, ni in zip(x, c, n)]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    reading = {"xl": "xl", "xr": "xr", "c": "c", "n": "n", "unit": (unit or "").strip()}
    return {"layout": layout, "summary": summary,
            "counts": {"shipments": len(shipments), "units": total, "returned": returned,
                       "survivors": total - returned, "periods": max(observed)},
            "shipments": shipments[:MAX_ROWS], "csv": buf.getvalue(), "columns": header, "rows": rows[:8],
            "n_rows": len(rows), "reading": reading}


def _cell(v: float) -> str:
    return str(int(v)) if v == int(v) else repr(float(v))
