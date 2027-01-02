"""Reading an uploaded file into a table: CSV and its mistakes, numbers as they are typed, the
header row, the preview and its status column.
"""

from __future__ import annotations

import io
import math
import re
from typing import Optional

import numpy as np
import pandas as pd

from backend.optional import noted
from backend.fitting.common import FitError, _join_names, logger


def csv_width(text: str, sep: str = ",") -> int:
    """Number of fields in the first record of CSV ``text`` (0 if empty).
    Counted with the stdlib reader, before pandas builds any columns."""
    import csv

    try:
        return len(next(csv.reader(io.StringIO(text), delimiter=sep), []))
    except csv.Error:
        return 0


def check_csv_shape(width: int, n_rows: int | None = None) -> None:
    """Refuse a table wider than ``MAX_CSV_COLS`` or longer than
    ``MAX_CSV_ROWS`` with a FitError the user can act on."""
    from backend import config

    if width > config.MAX_CSV_COLS:
        raise FitError(
            f"The file has {width:,} columns; the limit is {config.MAX_CSV_COLS:,}. "
            "Remove the columns you don't need and upload it again."
        )
    if n_rows is not None and n_rows > config.MAX_CSV_ROWS:
        raise FitError(
            f"The file has more than {config.MAX_CSV_ROWS:,} rows, the limit. "
            "Split it, or summarise repeated values with a count column."
        )


def read_csv_capped(buf, *, sep: str = ",", width_text: str | None = None, **kwargs) -> pd.DataFrame:
    """``pd.read_csv`` within the shape limits: the header's width is checked
    before parsing, and at most ``MAX_CSV_ROWS`` + 1 rows are read (one more
    than allowed, to tell "at the limit" from "over it"). Raises FitError."""
    from backend import config

    if width_text is not None:
        check_csv_shape(csv_width(width_text, sep if len(sep) == 1 else ","))
    df = pd.read_csv(buf, sep=sep, nrows=config.MAX_CSV_ROWS + 1, **kwargs)
    check_csv_shape(df.shape[1], len(df))
    return df


def _head_text(file_bytes: bytes, limit: int = 1024 * 1024) -> str:
    """The start of the file as text, enough to hold its header row."""
    return bytes(file_bytes[:limit]).decode("utf-8", errors="replace")


# The start of files people upload by mistake, and what to call them.
_NOT_CSV_MAGIC = (
    (b"\x89PNG", "a PNG image"),
    (b"\xff\xd8\xff", "a JPEG image"),
    (b"GIF8", "a GIF image"),
    (b"%PDF", "a PDF"),
    (b"PK\x03\x04", "an Excel workbook or a zip file"),
    (b"\xd0\xcf\x11\xe0", "a legacy Office file (.xls or .doc)"),
)
_SAVE_AS_CSV = "Save it as CSV UTF-8 (comma delimited) and upload it again."


def not_csv_text(data: bytes) -> Optional[str]:
    """Plain words for bytes that can't be CSV text (an image, a PDF, a
    workbook, UTF-16 text), or None when they could be."""
    head = bytes(data[:8])
    if head.startswith((b"\xff\xfe", b"\xfe\xff")):
        return f"This file is saved as UTF-16 (\"Unicode text\"). {_SAVE_AS_CSV}"
    for magic, what in _NOT_CSV_MAGIC:
        if head.startswith(magic):
            if magic == b"PK\x03\x04":
                return ("This looks like an Excel workbook (or a zip file), not a CSV file. Upload it as an "
                        "Excel workbook (.xlsx), or save the sheet as CSV UTF-8 and upload that.")
            return f"This looks like {what}, not a CSV file. {_SAVE_AS_CSV}"
    if b"\x00" in bytes(data[:4096]):
        return f"This file isn't text, so it can't be read as a CSV. {_SAVE_AS_CSV}"
    return None


def _unclosed_quote_line(text: str) -> Optional[int]:
    """The 1-based line where a quote mark opens and never closes, or None."""
    in_quote, opened, line = False, 0, 1
    for ch in text:
        if ch == "\n":
            line += 1
        elif ch == '"':
            in_quote = not in_quote
            if in_quote:
                opened = line
    return opened if in_quote else None


def csv_error_message(exc: BaseException, data: bytes | str | None = None, *, what: str = "the file") -> str:
    """A parser error in plain words that say what to do; the raw error is
    logged, never shown. ``what`` names the thing read ("the file", "the
    pasted data")."""
    logger.warning("CSV parse failed (%s): %r", what, exc)
    raw = data.encode("utf-8", "replace") if isinstance(data, str) else (bytes(data) if data else b"")
    if raw:
        sniffed = not_csv_text(raw)
        if sniffed:
            return sniffed
    msg = str(exc)
    if isinstance(exc, UnicodeDecodeError):
        return f"Reliafy couldn't read the text in {what}: it isn't saved as UTF-8. {_SAVE_AS_CSV}"
    if isinstance(exc, pd.errors.EmptyDataError) or "No columns to parse" in msg or not raw.strip():
        return (f"{what[0].upper()}{what[1:]} is empty. Add a header row (the column names) "
                "and at least one row of data.")
    text = raw.decode("utf-8", "replace") if raw else ""
    quote_line = _unclosed_quote_line(text) if text else None
    if quote_line is not None and ("EOF inside string" in msg or "unexpected end of data" in msg
                                   or "expected after" in msg or not msg):
        return (f"Line {quote_line} has a quote mark (\") that is never closed. Close it, or remove it, "
                "and upload it again.")
    m = re.search(r"Expected (\d+) fields in line (\d+), saw (\d+)", msg)
    if m:
        want, line, saw = m.groups()
        return (f"Line {line} has {saw} values but the header has {want} columns. Check that line for an "
                "extra comma, or put quote marks around a value that contains a comma.")
    if quote_line is not None:
        return (f"Line {quote_line} has a quote mark (\") that is never closed. Close it, or remove it, "
                "and upload it again.")
    return (f"Reliafy couldn't read {what} as a table. Check it is comma- or tab-separated text with a "
            f"header row. {_SAVE_AS_CSV}")


def read_csv_bytes(file_bytes: bytes, *, what: str = "the file", **kwargs) -> pd.DataFrame:
    """``read_csv_capped`` on uploaded bytes: refuses what can't be CSV text,
    reads UTF-8 and falls back to Latin-1 (Excel's "CSV" on Windows), and turns
    parser errors into FitErrors in plain words."""
    sniffed = not_csv_text(file_bytes)
    if sniffed:
        logger.warning("Upload refused as not CSV text (%s)", what)
        raise FitError(sniffed)
    width_text = _head_text(file_bytes)
    try:
        try:
            return read_csv_capped(io.BytesIO(file_bytes), width_text=width_text, **kwargs)
        except UnicodeDecodeError:
            return read_csv_capped(io.BytesIO(file_bytes), width_text=width_text,
                                   encoding="latin-1", **kwargs)
    except FitError:
        raise
    except Exception as exc:  # pandas raises many types
        raise FitError(csv_error_message(exc, file_bytes, what=what)) from exc


def read_dataframe(file_bytes: bytes) -> pd.DataFrame:
    """Parse uploaded bytes as a CSV into a DataFrame, within the
    ``MAX_CSV_COLS`` / ``MAX_CSV_ROWS`` limits."""
    df = read_csv_bytes(file_bytes)

    if df.empty or df.shape[1] == 0:
        raise FitError("The uploaded CSV is empty.")
    # A row with every cell blank (a gap left in a sheet) is no unit: it's
    # skipped, and ``attrs["blank_rows"]`` says how many, for the Data step.
    blank = df.isna().all(axis=1)
    if blank.any():
        df = df.loc[~blank].reset_index(drop=True)
        if df.empty:
            raise FitError("The uploaded CSV is empty.")
    df.attrs["blank_rows"] = int(blank.sum())
    df.attrs["na_text"] = _na_text(file_bytes, df, blank)
    df.attrs["number_notes"] = read_formatted_numbers(df)
    return df


# The cells read as no number that held text ("n/a", "NA", "-"), kept to name them (DSC-J06).
_NA_TEXT_KEPT = 200


def _na_text(file_bytes: bytes, df: pd.DataFrame, blank: pd.Series) -> dict:
    """``{column: {row position: text}}`` for cells pandas read as missing that weren't blank in the
    file ("n/a", "NA", "null"), so a refusal can name what each holds; rows are positions in ``df``
    (wholly blank rows already dropped). Empty when there's none, or the file can't be re-read."""
    if not df.isna().to_numpy().any():
        return {}
    try:
        try:
            raw = read_csv_capped(io.BytesIO(file_bytes), dtype=str, keep_default_na=False)
        except UnicodeDecodeError:
            raw = read_csv_capped(io.BytesIO(file_bytes), dtype=str, keep_default_na=False, encoding="latin-1")
    except Exception:  # noqa: BLE001 - only the words of a refusal depend on it
        noted("fitting.files._na_text")
        return {}
    if len(raw) != len(blank) or list(raw.columns) != list(df.columns):
        return {}
    raw = raw.loc[~blank.to_numpy()].reset_index(drop=True)
    out: dict = {}
    kept = 0
    for col in df.columns:
        missing = np.flatnonzero(df[col].isna().to_numpy())
        for pos in missing:
            text = str(raw[col].iat[pos]).strip()
            if text:
                out.setdefault(str(col), {})[int(pos)] = text
                kept += 1
                if kept >= _NA_TEXT_KEPT:
                    return out
    return out


# The bad rows a refusal or an upload names, at most.
_PROBLEM_ROWS_NAMED = 50


def time_row_problems(df: pd.DataFrame, column: str, na_text: Optional[dict] = None) -> list[dict]:
    """Every row of a time column that a fit can't take as it is (DSC-J06): ``[{"row", "column",
    "value", "problem"}]``, rows counted from 1 under the header as the Data step names them, in row
    order, at most :data:`_PROBLEM_ROWS_NAMED`. ``problem`` is ``"blank"``, ``"not a number"`` (with
    the cell's text) or ``"below 0"`` (a life distribution can't take it; Normal, Logistic and
    Gumbel can). Wholly blank rows were dropped on reading and aren't counted."""
    if column not in df.columns:
        return []
    na_text = (na_text if na_text is not None else df.attrs.get("na_text") or {}).get(str(column)) or {}
    raw = df[column]
    values = pd.to_numeric(raw, errors="coerce").to_numpy(dtype=float)
    out = []
    for pos, v in enumerate(values):
        if np.isnan(v):
            cell = raw.iat[pos]
            text = na_text.get(pos)
            if text is None and not (cell is None or (isinstance(cell, float) and math.isnan(cell))):
                text = str(cell).strip() or None
            out.append({"row": pos + 1, "column": str(column), "value": text,
                        "problem": "not a number" if text else "blank"})
        elif np.isfinite(v) and v < 0:
            out.append({"row": pos + 1, "column": str(column), "value": f"{v:g}", "problem": "below 0"})
        if len(out) >= _PROBLEM_ROWS_NAMED:
            break
    return out


def _problem_cell(p: dict) -> str:
    if p["problem"] == "blank":
        return f"row {p['row']:,} (blank)"
    return f"row {p['row']:,} (“{p['value']}”)"


def missing_times_message(problems: list[dict]) -> Optional[str]:
    """A fit's refusal naming every row with no number in its time column (blank or text), and the
    rows below 0 beside them, or None when every row has a number."""
    missing = [p for p in problems if p["problem"] != "below 0"]
    if not missing:
        return None
    col = missing[0]["column"]
    one = len(missing) == 1
    named = _join_names([_problem_cell(p) for p in missing])
    text = (f"{'One row has' if one else f'{len(missing):,} rows have'} no number in “{col}”: {named}. "
            f"Fill {'it' if one else 'them'} in, give {'that row' if one else 'those rows'} a range (xl to xr), "
            f"or leave {'it' if one else 'them'} out.")
    below = [p for p in problems if p["problem"] == "below 0"]
    if below:
        text += (f" Also below 0: {_join_names([_problem_cell(p) for p in below])}, which a life distribution "
                 "(Weibull, Lognormal, Gamma) can't take.")
    return text


# Thousands separators read in a number column: a comma, a space (thin, narrow no-break, no-break
# or plain) or an apostrophe (Swiss). Each column takes one, used the same way in every cell.
_THOUSANDS = {",": "commas", "\u2009": "thin spaces", "\u202f": "narrow spaces", "\u00a0": "spaces",
              " ": "spaces", "'": "apostrophes", "\u2019": "apostrophes"}
_PLAIN = re.compile(r"^[+-]?\d+(?:\.\d+)?$")
_DECIMAL_COMMA = re.compile(r"^[+-]?(?:\d{1,3}(?:[.\u2009\u202f\u00a0 ']\d{3})+|\d+)(?:,\d+)?$")


def _grouped(sep: str) -> re.Pattern:
    return re.compile(r"^[+-]?\d{1,3}(?:" + re.escape(sep) + r"\d{3})+(?:\.\d+)?$")


def _number_reading(values: list[str]) -> Optional[tuple[str, str]]:
    """How a text column's cells read as numbers, if every one does in one consistent way:
    ``(separator removed, decimal point)`` or None. A comma is a thousands separator when each
    comma is followed by three digits (14,010); a decimal point only when the whole column says so
    (some cell with other than three digits after its one comma, 12,5, and no cell with a point
    as its decimal)."""
    for sep in _THOUSANDS:
        grouped = _grouped(sep)
        if all(grouped.match(v) or _PLAIN.match(v) for v in values) and any(sep in v for v in values):
            return sep, "."
    if all(_DECIMAL_COMMA.match(v) for v in values) and any("," in v for v in values):
        if any(re.search(r",(?:\d{1,2}|\d{4,})$", v) for v in values):
            sep = next((c for c in ".\u2009\u202f\u00a0 '" if any(c in v.split(",")[0] for v in values)), "")
            return sep, ","
    return None


# A column is called a number column with a few bad cells when no more than this share of its cells
# (or three, in a short column) don't read as a number and most do.
_BAD_CELLS_SHARE = 0.1
# The bad cells named (row and value), and the distinct bad values kept (for leaving those rows out).
_BAD_CELLS_NAMED = 6
_BAD_VALUES_KEPT = 100


def _reads_as_number(cell: str) -> bool:
    """Whether one cell reads as a number on its own (plain, with a thousands separator, or with a
    decimal comma)."""
    if _PLAIN.match(cell) or _DECIMAL_COMMA.match(cell):
        return True
    if any(_grouped(sep).match(cell) for sep in _THOUSANDS):
        return True
    try:
        return math.isfinite(float(cell))
    except ValueError:
        return False


def _bad_number_cells(values: list[str]) -> list[int]:
    """The positions of the cells that keep a column of numbers from reading as one: a typo
    (``l0,740``), a note in a number cell. Empty when the column isn't mostly numbers (a text
    column: names, statuses), or when every cell reads as a number."""
    bad = [i for i, v in enumerate(values) if not _reads_as_number(v)]
    if not bad or len(bad) >= len(values) - len(bad):
        return []
    if len(bad) > max(3, int(len(values) * _BAD_CELLS_SHARE)):
        return []
    return bad


def bad_number_message(col: str, bad: dict) -> str:
    """What to do about a number column a few cells keep from reading (read_formatted_numbers):
    those cells named by row and value. Rows count from 1 under the header."""
    n = int(bad["n"])
    cells = bad.get("cells") or []
    named = ", ".join(f"row {c['row']:,} “{c['value']}”" for c in cells)
    more = n - len(cells)
    if more > 0:
        named += f" and {more:,} more"
    if n == 1:
        return f"One cell in “{col}” isn't a number: {named}. Correct it in the file, or leave that row out."
    return f"{n:,} cells in “{col}” aren't numbers: {named}. Correct them in the file, or leave those rows out."


def read_formatted_numbers(df: pd.DataFrame) -> list[str]:
    """Read number columns written with thousands separators (14,010; 14 010; 14'010), or with
    decimal commas when the whole column uses them (12,5), as numbers, in place. The file is never
    changed: each column read this way gets a note saying how (one example), for the Data step.

    A column of numbers with a few cells that aren't numbers (a typo, ``l0,740``) stays as it is,
    and ``df.attrs["bad_numbers"]`` names them per column: ``{column: {"n", "cells": [{"row",
    "value"}], "values"}}``, rows numbered from 1 under the header as the Data step names them, so
    the user can correct those cells or leave those rows out."""
    notes = []
    bad_numbers: dict = {}
    df.attrs["bad_numbers"] = bad_numbers
    for col in df.columns:
        series = df[col]
        if pd.api.types.is_numeric_dtype(series) or not (
                series.dtype == object or pd.api.types.is_string_dtype(series)):
            continue
        cells = series.dropna().astype(str).str.strip()
        cells = cells[cells != ""]
        values = cells.tolist()
        if not values:
            continue
        how = _number_reading(values)
        if how is None:
            bad = _bad_number_cells(values)
            if bad:
                positions = [series.index.get_loc(cells.index[i]) for i in bad]
                bad_numbers[str(col)] = {
                    "n": len(bad),
                    "cells": [{"row": int(p) + 1, "value": values[i]}
                              for p, i in zip(positions[:_BAD_CELLS_NAMED], bad[:_BAD_CELLS_NAMED])],
                    "values": list(dict.fromkeys(values[i] for i in bad))[:_BAD_VALUES_KEPT],
                }
            continue
        sep, point = how

        def as_number(cell, sep=sep, point=point):
            if cell is None or (isinstance(cell, float) and math.isnan(cell)):
                return cell
            text = str(cell).strip()
            if not text:
                return float("nan")
            if sep:
                text = text.replace(sep, "")
            return float(text.replace(",", ".") if point == "," else text)

        example = next(v for v in values if (sep and sep in v) or (point == "," and "," in v))
        df[col] = series.map(as_number).astype(float)
        read = as_number(example)
        shown = f"{read:.10g}"
        what = f"{_THOUSANDS[sep]} as thousands separators" if point == "." else (
            "commas as decimal points" + (f" and {_THOUSANDS.get(sep, 'points')} as thousands separators" if sep else ""))
        notes.append(f"“{col}” is read as numbers, with {what}: {example} is {shown}.")
    return notes


def _is_number(cell: str) -> bool:
    try:
        return math.isfinite(float(cell))
    except ValueError:
        return False


def first_row_is_data(text: str, sep: str = ",") -> bool:
    """Does the first non-blank row of CSV ``text`` look like data rather than
    column names? True when every cell is a number (``300,544966.3125``): a
    header with no name in it is almost always a file saved without one, whose
    first row would otherwise be lost as column names (#434)."""
    import csv

    line = next((ln for ln in text.lstrip("﻿").splitlines() if ln.strip()), "")
    try:
        cells = next(csv.reader([line], delimiter=sep), [])
    except csv.Error:
        return False
    cells = [c.strip() for c in cells]
    return bool(cells) and all(c and _is_number(c) for c in cells)


def header_guess(file_bytes: bytes, sep: str = ",") -> int:
    """The row that holds the column names, as an Excel sheet's guess is
    given: 1 (the first row) or 0 (none: the first row is data)."""
    return 0 if first_row_is_data(_head_text(file_bytes, 64 * 1024), sep) else 1


# What an agent or API caller is told when a first row of numbers was read as
# data (``no_header`` left blank). One line.
HEADER_HINT = ("The first row is all numbers, so it was read as data (columns col 1, col 2, …); "
               "send no_header=false if it really is the header.")
# The same for an Excel sheet, whose header is chosen by row number.
SHEET_HEADER_HINT = ("The sheet's first rows are all numbers, so they were read as data (columns col 1, "
                     "col 2, …); send header_row if one of them is the header.")
# The same for a preview that only reports the guess.
HEADER_PREVIEW_HINT = ("The first row is all numbers, so it looks like data, not column names: add a "
                       "header row, or save the file as a dataset (which keeps that row as data) and fit that.")


def with_generic_header(file_bytes: bytes) -> bytes:
    """A CSV with no header row, re-serialised with columns ``col 1``,
    ``col 2``, … so its first row is kept as data."""
    df = read_csv_bytes(file_bytes, header=None)
    if df.empty or df.shape[1] == 0:
        raise FitError("The uploaded CSV is empty.")
    df.columns = [f"col {i + 1}" for i in range(df.shape[1])]
    return df.to_csv(index=False).encode()


def _whole_column(series: pd.Series) -> Optional[bool]:
    """Whether a numeric column holds only whole numbers (a count can), None
    for a text column."""
    if not pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
        return None
    values = series.dropna().to_numpy(dtype=float)
    values = values[np.isfinite(values)]
    return bool(np.all(values == np.round(values)))


#: A column named for a calendar year ("install_year", "Replaced (year)", "Commissioned"), and not for a length
#: of time ("age_years", "hours since installed"). Frontend datasetGuess.js ``namedYear`` says the same.
_YEAR_NAME = re.compile(r"\b(year|yr|installed|install|commissioned|built|manufactured|made|fitted|replaced|removed|retired"
                        r"|surveyed|survey)\b", re.IGNORECASE)
_LENGTH_NAME = re.compile(r"\b(age|ages|years|yrs|hours?|hrs?|days?|weeks?|months?|cycles?|km|kms|miles?|minutes?|starts?"
                          r"|landings?|life|per)\b", re.IGNORECASE)


def calendar_years(name: str, series: pd.Series) -> bool:
    """Whether a column holds calendar years, by its name and every value (whole, 1900 to 2100): when something
    happened, never how long it ran. Read as an age, a pump installed in 1998 would have lived 1,998 years."""
    words = re.sub(r"[_\-./()\[\]#:]+", " ", re.sub(r"([a-z])([A-Z])", r"\1 \2", str(name)))
    if not _YEAR_NAME.search(words) or _LENGTH_NAME.search(words) or not _whole_column(series):
        return False
    v = pd.to_numeric(series, errors="coerce").dropna()
    return bool(len(v) and (v >= 1900).all() and (v <= 2100).all())


def preview(file_bytes: bytes, rows: int = 5, distinct: bool = False) -> dict:
    """Return column names and a small sample of rows for the mapping UI.

    ``distinct`` adds ``n_unique``: each column's count of distinct non-blank
    values over every row, not just the sample (the degradation wizard checks
    the item id column has at least two items).
    """
    df = read_dataframe(file_bytes)
    columns = [str(c) for c in df.columns]
    sample = (
        df.head(rows)
        .astype(object)
        .where(pd.notna(df.head(rows)), None)
        .values.tolist()
    )
    out = {"columns": columns, "preview": sample, "n_rows": int(df.shape[0]),
           # Rows left wholly blank, skipped (see read_dataframe).
           "blank_rows": int(df.attrs.get("blank_rows", 0)),
           # Number columns written with thousands separators or decimal commas, read as numbers.
           "number_notes": list(df.attrs.get("number_notes") or []),
           # Number columns held back by a few cells that aren't numbers, named (read_formatted_numbers).
           "bad_numbers": dict(df.attrs.get("bad_numbers") or {})}
    if distinct:
        out["n_unique"] = [int(n) for n in df.nunique(dropna=True).tolist()]
        # What the Data step needs to guess the time and status columns, map a
        # text status ("Failed" / "Running") and count failures before a fit:
        # each column's dtype, blank cells, and its values when there are few.
        out["dtypes"] = [str(t) for t in df.dtypes]
        out["blanks"] = [int(n) for n in df.isna().sum().tolist()]
        out["values"] = [_few_values(df[c]) for c in df.columns]
        # Whole numbers only (null for text): what a count column needs (#434).
        out["whole"] = [_whole_column(df[c]) for c in df.columns]
        # Calendar years ("install_year"): dates, though they are numbers.
        out["years"] = [calendar_years(c, df[c]) for c in df.columns]
        # For a column of few values (a status), each whole-number column's total per value: the units
        # each status stands for when a count column is mapped, not just its rows.
        out["value_totals"] = _value_totals(df, out["values"], out["whole"])
        # Values at or below 0 in each numeric column (null for text): a time
        # of 0 or less can't be fitted by most distributions, so the Data step
        # says so on the time column before the fit refuses it.
        out["nonpositive"] = [
            int((pd.to_numeric(df[c], errors="coerce") <= 0).sum()) if pd.api.types.is_numeric_dtype(df[c]) else None
            for c in df.columns
        ]
        # The rows below 0 and at 0, named (data rows from 1 under the header,
        # as a fit names them), so the Data step can say which before a fit.
        out["low_rows"] = [_low_rows(df[c]) for c in df.columns]
        # Each numeric column's total (null for text): the time its rows add up to.
        out["totals"] = [_total(df[c]) for c in df.columns]
    return out


def _total(series: pd.Series) -> Optional[float]:
    if not pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
        return None
    v = pd.to_numeric(series, errors="coerce").to_numpy(dtype=float)
    return float(v[np.isfinite(v)].sum())


def _low_rows(series: pd.Series, limit: int = 6) -> Optional[dict]:
    """``{"negative": n, "negative_rows": [...], "negative_values": [...],
    "zero": n, "zero_rows": [...]}`` for a numeric column (at most ``limit``
    rows named each), None for text."""
    if not pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
        return None
    v = pd.to_numeric(series, errors="coerce").to_numpy(dtype=float)
    neg = np.flatnonzero(np.isfinite(v) & (v < 0))
    zero = np.flatnonzero(v == 0)
    return {
        "negative": int(neg.size), "negative_rows": [int(i) + 1 for i in neg[:limit]],
        "negative_values": [float(v[i]) for i in neg[:limit]],
        "zero": int(zero.size), "zero_rows": [int(i) + 1 for i in zero[:limit]],
    }


def _value_totals(df: pd.DataFrame, values: list, whole: list, limit: int = 8, few: int = 4) -> list:
    """Per column: ``{count column: {value: total}}`` for a column of a status's few values (at most ``few``),
    over the whole-number columns of no negatives (at most ``limit`` of them, which a count column is),
    labelled as :func:`_few_values` labels them; None for any other column."""
    counts = []
    for c, w in zip(df.columns, whole):
        if w and len(counts) < limit:
            col = pd.to_numeric(df[c], errors="coerce")
            if not (col < 0).any():
                counts.append((str(c), col.fillna(0)))
    out: list = []
    for c, seen in zip(df.columns, values):
        if seen is None or len(seen) > few or not counts:
            out.append(None)
            continue
        present = df[c].notna()
        labels = df[c][present].map(_status_label).astype(str)
        totals = {}
        for name, col in counts:
            if name == str(c):
                continue
            sums = col[present].groupby(labels.to_numpy()).sum()
            totals[name] = {str(k): (int(v) if float(v) == int(v) else float(v)) for k, v in sums.items()}
        out.append(totals or None)
    return out


def _few_values(series: pd.Series, limit: int = 12) -> Optional[dict]:
    """``{value: rows}`` for a column with at most ``limit`` distinct non-blank
    values (a status column), else None. Whole numbers read as ``"1"``, not
    ``"1.0"``, and text is trimmed, as :func:`map_censor_column` matches them."""
    values = series.dropna()
    if values.nunique() > limit:
        return None
    out: dict = {}
    for value, count in values.map(_status_label).value_counts(sort=True).items():
        out[str(value)] = out.get(str(value), 0) + int(count)
    return out


def _status_label(value) -> str:
    if isinstance(value, (bool, np.bool_)):
        return str(bool(value))
    if isinstance(value, (int, float, np.integer, np.floating)):
        f = float(value)
        return str(int(f)) if math.isfinite(f) and f == int(f) else str(value)
    return str(value).strip()


def _status_key(value) -> str:
    """A status value as it is matched: its label, case-folded, with a numeric
    string read as a number (so ``1``, ``1.0`` and ``"1"`` agree)."""
    label = _status_label(value)
    try:
        f = float(label)
    except ValueError:
        return label.casefold()
    return str(int(f)) if math.isfinite(f) and f == int(f) else label.casefold()
