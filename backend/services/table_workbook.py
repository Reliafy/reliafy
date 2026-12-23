"""Tables already worked out, written as one Excel workbook, a sheet each.

The page has each table as its CSV export writes it, so the file holds exactly what the separate
files do. Text stays text: a cell that starts with "=" is written as that text, never as a formula
Excel would run. Reading a workbook is :mod:`backend.services.excel`.
"""

from __future__ import annotations

import io
import math
import re

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_SHEETS = 12
MAX_CELLS = 500_000
MAX_TEXT = 32_767  # Excel's own limit for one cell

# What Excel doesn't take in a sheet's name, and what XML doesn't take in a cell.
_NAME_BAD = re.compile(r"[\\/*?:\[\]\x00-\x1f]+")
_TEXT_BAD = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


class WorkbookError(ValueError):
    """Tables that can't be written, with what to do in words for the person."""


def _sheets(sheets) -> list[tuple[str, list[list]]]:
    if not isinstance(sheets, list) or not sheets:
        raise WorkbookError("Give at least one sheet: its name and its rows.")
    if len(sheets) > MAX_SHEETS:
        raise WorkbookError(f"A workbook takes up to {MAX_SHEETS} sheets.")
    out, taken, cells = [], set(), 0
    for i, sheet in enumerate(sheets, start=1):
        rows = sheet.get("rows") if isinstance(sheet, dict) else None
        if not isinstance(rows, list) or not all(isinstance(r, list) for r in rows):
            raise WorkbookError(f"Sheet {i} has no rows to write.")
        cells += sum(len(r) for r in rows)
        if cells > MAX_CELLS:
            raise WorkbookError(f"That's over {MAX_CELLS:,} cells: export the tables one at a time.")
        # Excel compares sheet names without their capitals, and stops at 31 characters.
        stem = " ".join(_NAME_BAD.sub(" ", str(sheet.get("name") or "")).split()).strip("'")[:31] or f"Sheet {i}"
        name, n = stem, 2
        while name.lower() in taken:
            name = f"{stem[:31 - len(f' {n}')]} {n}"
            n += 1
        taken.add(name.lower())
        out.append((name, rows))
    return out


def _value(v):
    if isinstance(v, bool) or v is None:
        return None if v is None else str(v)
    if isinstance(v, (int, float)):
        return v if math.isfinite(v) else None
    return _TEXT_BAD.sub("", str(v))[:MAX_TEXT] or None


def write(sheets) -> bytes:
    """``[{name, rows: [[heading…], [cell…], …]}]`` as an .xlsx: each heading row bold and frozen, each
    column as wide as what's in it (up to 60 characters)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    tables = _sheets(sheets)
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in tables:
        ws = wb.create_sheet(name)
        widths: dict[int, int] = {}
        for r, row in enumerate(rows, start=1):
            for c, raw in enumerate(row, start=1):
                v = _value(raw)
                if v is None:
                    continue
                cell = ws.cell(r, c, v)
                if isinstance(v, str):
                    cell.data_type = "s"  # never a formula, whatever it starts with
                if r == 1:
                    cell.font = Font(bold=True)
                if r <= 500:
                    widths[c] = max(widths.get(c, 0), len(str(v)))
        for c, longest in widths.items():
            ws.column_dimensions[get_column_letter(c)].width = min(60, max(8, longest + 2))
        ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
