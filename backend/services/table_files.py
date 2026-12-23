"""Large tables written as files, a row at a time: an Excel workbook, or CSV.

For downloads too big to build in memory first. openpyxl's write-only mode took ten
times as long on a table of 20,000 rows by 25 columns, so the workbook's XML is written
here directly: text, numbers and yes/no cells, a bold heading row that stays in view,
and nothing else. The tests open the result with openpyxl.

Text stays text whatever it starts with: a workbook's cell says that it is text, so "=1+1"
is written as it is and never run. A CSV can't say so, so there it goes through
:func:`backend.services.excel.download_cell`, which puts a ' in front.
"""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from datetime import date, datetime
from typing import IO, Any, Iterable, Iterator, Sequence
from xml.sax.saxutils import escape

from backend.services.excel import download_cell

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
#: What a sheet can hold in Excel (heading row included), and a cell.
MAX_SHEET_ROWS = 1_048_576
MAX_CELL_TEXT = 32_767
#: A sheet's XML goes on to another sheet past this many bytes: Excel can't open a file
#: whose parts need the 64-bit zip records longer ones do.
MAX_SHEET_BYTES = 1_500_000_000
#: Rows joined before they're written on.
_BATCH = 500
#: Not allowed in XML, whatever wrote them into a note.
_CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
_SHEET_NAME = re.compile(r"[\[\]:*?/\\\x00-\x1f]+")

_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_RELS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PACKAGE = "http://schemas.openxmlformats.org/package/2006"
_STYLES = (
    f'{_HEAD}<styleSheet xmlns="{_MAIN}">'
    '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
    '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
    '<fills count="2"><fill><patternFill patternType="none"/></fill>'
    '<fill><patternFill patternType="gray125"/></fill></fills>'
    '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs>'
    '<cellXfs count="3"><xf xfId="0"/><xf fontId="1" xfId="0" applyFont="1"/>'
    '<xf xfId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf></cellXfs>'
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')


def plain(value: Any) -> Any:
    """A value as one cell holds it: text, a number or yes/no. A list or a record is
    written as JSON, a date as 2026-03-14, 3.0 as 3."""
    if value is None or isinstance(value, (bool, int, float, str)):
        if isinstance(value, float):
            if value != value or value in (float("inf"), float("-inf")):
                return None
            return int(value) if value.is_integer() and abs(value) < 1e15 else value
        return value
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return json.dumps(value, ensure_ascii=False, separators=(", ", ": "), default=str)


def _xml_text(text: str) -> str:
    return escape(_CONTROL.sub("", text)[:MAX_CELL_TEXT])


def _xml_cell(value: Any, style: str = "") -> str:
    value = plain(value)
    if value is None or value == "":
        return "<c/>"
    if value is True or value is False:
        return f'<c t="b"{style}><v>{int(value)}</v></c>'
    if isinstance(value, (int, float)):
        return f"<c{style}><v>{value!r}</v></c>"
    return f'<c t="inlineStr"{style}><is><t xml:space="preserve">{_xml_text(value)}</t></is></c>'


def _xml_row(cells: Iterable[Any], style: str = "") -> str:
    return "<row>" + "".join([_xml_cell(v, style) for v in cells]) + "</row>"


class XlsxWriter:
    """An .xlsx written to ``out`` as its sheets are added (``out`` is only written to,
    never sought in). Close it to finish the file; it's a context manager."""

    def __init__(self, out: IO[bytes]):
        self._zip = zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=4)
        self._names: list[str] = []

    def __enter__(self) -> "XlsxWriter":
        return self

    def __exit__(self, kind, err, trace) -> None:
        if kind is None:
            self.close()
        else:
            self._zip.close()

    def _sheet_name(self, name: str) -> str:
        """The name as Excel takes it: 31 characters at most, and each its own whatever the
        capitals ("Readings", "Readings 2")."""
        stem = " ".join(_SHEET_NAME.sub(" ", name).split()).strip("'")[:31] or f"Sheet {len(self._names) + 1}"
        taken = {n.lower() for n in self._names}
        out, n = stem, 2
        while out.lower() in taken:
            out = f"{stem[:31 - len(f' {n}')]} {n}"
            n += 1
        return out

    def sheet(self, name: str, headings: Sequence[str], rows: Iterable[Sequence[Any]],
              widths: Sequence[int] | None = None, wrap: bool = False) -> int:
        """One table, a heading row and then ``rows``. More rows than a sheet holds go on to
        "<name> 2" and so on. Returns how many rows were written."""
        source, total = iter(rows), 0
        while True:
            written, more = self._one_sheet(name, headings, source, widths, wrap)
            total += written
            if more is None:
                return total
            source = _with_first(more, source)

    def _one_sheet(self, name, headings, source: Iterator[Sequence[Any]], widths, wrap):
        self._names.append(self._sheet_name(name))
        cols = "".join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>'
                       for i, w in enumerate(widths or [16] * len(headings), start=1))
        style = ' s="2"' if wrap else ""
        written, more, size = 0, None, 0
        with self._zip.open(f"xl/worksheets/sheet{len(self._names)}.xml", "w") as f:
            f.write((f'{_HEAD}<worksheet xmlns="{_MAIN}"><sheetViews><sheetView workbookViewId="0">'
                     '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
                     f'{f"<cols>{cols}</cols>" if cols else ""}<sheetData>'
                     + _xml_row(headings, ' s="1"')).encode("utf-8"))
            batch: list[str] = []
            for row in source:
                if written + 1 >= MAX_SHEET_ROWS or size >= MAX_SHEET_BYTES:
                    more = row
                    break
                batch.append(_xml_row(row, style))
                written += 1
                if len(batch) >= _BATCH:
                    size += f.write("".join(batch).encode("utf-8"))
                    batch.clear()
            f.write(("".join(batch) + "</sheetData></worksheet>").encode("utf-8"))
        return written, more

    def close(self) -> None:
        n = range(1, len(self._names) + 1)
        part = f"{_PACKAGE}/content-types"
        self._zip.writestr("[Content_Types].xml", (
            f'{_HEAD}<Types xmlns="{part}">'
            f'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/styles.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
                      'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                      for i in n) + "</Types>"))
        self._zip.writestr("_rels/.rels", (
            f'{_HEAD}<Relationships xmlns="{_PACKAGE}/relationships">'
            f'<Relationship Id="rId1" Type="{_RELS}/officeDocument" Target="xl/workbook.xml"/></Relationships>'))
        self._zip.writestr("xl/workbook.xml", (
            f'{_HEAD}<workbook xmlns="{_MAIN}" xmlns:r="{_RELS}"><sheets>'
            + "".join(f'<sheet name="{escape(name, {chr(34): "&quot;"})}" sheetId="{i}" r:id="rId{i}"/>'
                      for i, name in zip(n, self._names)) + "</sheets></workbook>"))
        self._zip.writestr("xl/_rels/workbook.xml.rels", (
            f'{_HEAD}<Relationships xmlns="{_PACKAGE}/relationships">'
            + "".join(f'<Relationship Id="rId{i}" Type="{_RELS}/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in n)
            + f'<Relationship Id="rId{len(self._names) + 1}" Type="{_RELS}/styles" Target="styles.xml"/></Relationships>'))
        self._zip.writestr("xl/styles.xml", _STYLES)
        self._zip.close()


def _with_first(first, rest: Iterator) -> Iterator:
    yield first
    yield from rest


def write_csv(out: IO[bytes], headings: Sequence[str], rows: Iterable[Sequence[Any]]) -> int:
    """The table as CSV (UTF-8 with its mark, so Excel reads accents right; one line a row).
    Returns how many rows were written."""
    text = io.TextIOWrapper(out, encoding="utf-8-sig", errors="replace", newline="", write_through=False)
    w = csv.writer(text, lineterminator="\r\n")
    w.writerow(headings)
    n = 0
    for row in rows:
        w.writerow([_csv_cell(v) for v in row])
        n += 1
    text.flush()
    text.detach()
    return n


def _csv_cell(value: Any) -> Any:
    value = plain(value)
    if value is None:
        return ""
    if value is True or value is False:
        return "TRUE" if value else "FALSE"
    return download_cell(value)
