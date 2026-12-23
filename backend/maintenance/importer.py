"""Bringing records in from another system's spreadsheet (CSV or Excel).

A **history** sheet has one row per item per position, and the positions, items, fitments
and failures follow. Columns (names are matched loosely; only the position is required):

=====================  =========================================================
position               the position's path: ``House > Pool > Pump``
position id            its own id in the other system, kept on the position
class                  its position class (to pool and compare)
item                   what was fitted
item id                the item's own id in the other system, kept on the item: rows
                       with the same one are the same item, moved
serial, manufacturer, model, part number   the item's details
fitted                 when it went in (a day; or 2021-03 or 2021 when that's all
                       that's known)
removed                when it came out (blank: still fitted)
failed                 yes / no: did it come out because it failed?
failure mode           how it failed (added to the position's failure modes)
=====================  =========================================================

A sheet with other headings, codes or dates is read through a mapping: which column feeds
which field, what the codes mean, how the dates are written (``imports/profiles.py``).

Every row is checked before anything is written; with any problem, nothing is written, and
the problems are listed by row and column. ``dry_run`` reports what would be made. What's
already here is found again (by its id, else by its path, serial number and date) and left
as it is, so the same sheet twice adds nothing the second time.
"""

from __future__ import annotations

import codecs
import csv
import io

from backend.maintenance.imports import fields as _fields, history
from backend.maintenance.imports.cells import Dates
from backend.maintenance.imports.problems import Said
from backend.maintenance.imports.profiles import Mapping
from backend.maintenance.imports.rehearsal import record
from backend.maintenance.service import Invalid, Maintenance

MAX_ROWS = 5000
MAX_COLS = 50
MAX_CELL = 1000  # characters in one cell
MAX_LINE = 64 * 1024  # bytes in the header line


# ---- reading the file ----------------------------------------------------------------------

class SheetRows(list):
    """A sheet's rows, each {heading: text}, with the headings in order and each row's
    number in the sheet, for messages."""

    def __init__(self, rows: list[dict], header: list[str], numbers: list[int]):
        super().__init__(rows)
        self.header, self.numbers = header, numbers


def _too_wide(n: int) -> Invalid:
    return Invalid(f"The sheet has {n} columns; at most {MAX_COLS} can be imported. Keep just the columns "
                   "you need.")


def _text_of(data: bytes) -> str:
    """A text file's characters: UTF-8, UTF-16 (what some systems save a list as), else as
    Windows wrote it."""
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _separator(text: str) -> str:
    """What separates the columns, read from the header line: a comma, the semicolon Excel uses
    where the comma is the decimal mark, a tab or a bar."""
    header = text.split("\n", 1)[0]
    counts = {sep: header.count(sep) for sep in (",", ";", "\t", "|")}
    best = max(counts, key=lambda sep: counts[sep])
    return best if counts[best] > counts[","] else ","


def _csv_rows(data: bytes) -> SheetRows:
    """A CSV's rows, checked against the limits as they're read."""
    if len(data.split(b"\n", 1)[0]) > MAX_LINE:
        raise Invalid(f"The first line is over {MAX_LINE // 1024} KB; it should be the column names.")
    text = _text_of(data)
    header: list[str] | None = None
    rows: list[dict] = []
    numbers: list[int] = []
    try:
        for n, cells in enumerate(csv.reader(io.StringIO(text, newline=""), delimiter=_separator(text)), start=1):
            if len(cells) > MAX_COLS:
                raise _too_wide(len(cells)) if header is None else Invalid(
                    f"Row {n} has {len(cells)} cells; at most {MAX_COLS}.")
            long = next((i for i, cell in enumerate(cells) if len(cell) > MAX_CELL), None)
            if long is not None:
                where = f" ({header[long]})" if header and long < len(header) else ""
                raise Invalid(f"Row {n} has a cell over {MAX_CELL} characters{where}.")
            if not any(cell.strip() for cell in cells):
                continue
            if header is None:
                header = _headings(cells)
                continue
            if len(rows) >= MAX_ROWS:
                raise Invalid(f"At most {MAX_ROWS} rows at a time. Split the file and import the parts one after "
                              "the other.")
            cells = [c.strip() for c in cells]
            for extra in range(len(header), len(cells)):  # a row longer than the header
                header.append(f"Column {extra + 1}")
            rows.append(dict(zip(header, cells + [""] * (len(header) - len(cells)))))
            numbers.append(n)
    except csv.Error as err:
        from backend.fitting import csv_error_message
        raise Invalid(csv_error_message(err, text)) from None
    return SheetRows(rows, header or [], numbers)


def _headings(cells: list[str]) -> list[str]:
    """The headings, each different: a blank one is named by its place, and one there twice
    is numbered."""
    out: list[str] = []
    for i, cell in enumerate(cells):
        name = base = cell.strip() or f"Column {i + 1}"
        n = 2
        while name in out:
            name, n = f"{base} ({n})", n + 1
        out.append(name)
    return out


def check_csv(data: bytes) -> None:
    """Check a CSV against the limits: the header line's length, at most MAX_COLS columns,
    MAX_ROWS rows and MAX_CELL characters a cell. Raises Invalid, saying which."""
    _csv_rows(data)


def check_rows(rows: list[dict]) -> None:
    """The same limits for rows given directly (an MCP tool's rows)."""
    if len(rows) > MAX_ROWS:
        raise Invalid(f"At most {MAX_ROWS} rows at a time.")
    for i, r in enumerate(rows, start=2):
        if not isinstance(r, dict):
            raise Invalid(f"Row {i}: each row is an object of column: value.")
        if len(r) > MAX_COLS:
            raise _too_wide(len(r))
        for k, v in r.items():
            if len(str(k)) > MAX_CELL or len(str(v)) > MAX_CELL:
                raise Invalid(f"Row {i} has a cell over {MAX_CELL} characters ({str(k)[:60]}).")


def rows_from_file(data: bytes, filename: str) -> SheetRows:
    """A CSV or Excel sheet (the workbook's first) as a list of {column: value} rows (text)."""
    from backend.services import excel

    if not excel.is_excel(data, filename):
        return _csv_rows(data)
    try:
        table = excel.read_table(data, filename=filename, max_rows=MAX_ROWS + 1)
    except excel.ExcelError as err:
        raise Invalid(str(err)) from None
    if len(table.header) > MAX_COLS:
        raise _too_wide(len(table.header))
    if len(table.rows) > MAX_ROWS:
        raise Invalid(f"At most {MAX_ROWS} rows at a time. Split the sheet and import the parts one after the other.")
    header = _headings([str(h) for h in table.header])
    rows = SheetRows([dict(zip(header, (excel.display(v).strip() for v in r))) for r in table.rows], header,
                     list(table.row_numbers))
    check_rows(rows)
    return rows


def _rows_given(rows) -> SheetRows:
    """Rows as the readers give them, or {column: value} rows given directly (numbered from 2,
    as in a sheet whose first row is the headings)."""
    if isinstance(rows, SheetRows):
        given = rows
    else:
        check_rows(rows)
        header = list(dict.fromkeys(str(k) for r in rows for k in r))
        given = SheetRows([{str(k): str("" if v is None else v).strip() for k, v in r.items()} for r in rows], header,
                          list(range(2, len(rows) + 2)))
    if not given:
        raise Invalid("The sheet has no rows.")
    return given


# ---- importing it ----------------------------------------------------------------------------

def run(m: Maintenance, rows, dry_run: bool = False, profile=None, kind: str = "history",
        ids_needed: bool = False) -> dict:
    """Import a sheet's rows, or (``dry_run``) say what it would do. ``profile``: how to read it, a saved
    mapping's name or a mapping in full (imports/profiles.py). ``ids_needed``: refuse a row
    without an ID of its own (a feed, which may send it again)."""
    given = _rows_given(rows)
    mapping = m.import_mapping(kind, given.header, profile)
    notes = Said()
    dates = Dates(mapping.date_format, m.tz, m.today())
    read = history.read(given, given.numbers, mapping, dates, notes, m.latest_day(), ids_needed)

    def rehearse(copy):
        said = Said()  # said by this rehearsal: another may follow it
        report = history.rehearse(copy, read, mapping, said)
        return {"kind": mapping.kind.name, "summary": mapping.kind.summary(report, not dry_run), **report,
                "notes": [*_opening(mapping, dates), *notes.lines(), *said.lines()],
                "read_as": {**mapping.read_as(), "date_format": dates.order}}

    return record(m, mapping.kind.name, len(given), rehearse, dry_run, mapping.name or None)


def _opening(mapping: Mapping, dates: Dates) -> list[str]:
    said = dates.describe() if mapping.dates() else ""
    return [said] if said else []


#: What a sheet's columns are called without a mapping, for one that lists them.
ALIASES = {f.name: f.aliases for f in _fields.HISTORY.fields}
