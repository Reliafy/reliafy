"""Large tables as files (backend/services/table_files.py): what openpyxl and csv read back."""

import csv
import io

import pytest
from openpyxl import load_workbook

from backend.services import table_files
from backend.services.table_files import XlsxWriter, write_csv


class WriteOnly(io.RawIOBase):
    """A file that can't be sought in, as the exports are written to."""

    def __init__(self):
        self.data = bytearray()

    def writable(self):
        return True

    def write(self, b):
        self.data += b
        return len(b)


def book(*sheets, **kw):
    out = WriteOnly()
    with XlsxWriter(out) as w:
        for name, headings, rows in sheets:
            w.sheet(name, headings, rows, **kw)
    return load_workbook(io.BytesIO(bytes(out.data)))


def cells(ws):
    return [list(r) for r in ws.iter_rows(values_only=True)]


def test_a_workbook_reads_back():
    rows = [["Pump <1> & \"co\"", 3, 2.5, True, None, "2026-03-14"], ["  spaces  ", -1, 1e-9, False, "", "caf\u00e9 \U0001f527"]]
    wb = book(("Things", ["Name", "Count", "Size", "On", "Gone", "Day"], rows), ("Second", ["A"], []))
    assert wb.sheetnames == ["Things", "Second"]
    ws = wb["Things"]
    assert cells(ws)[1:] == [rows[0], ["  spaces  ", -1, 1e-9, False, None, "caf\u00e9 \U0001f527"]]
    assert ws["A1"].font.bold and not ws["A2"].font.bold and ws.freeze_panes == "A2"
    assert cells(wb["Second"]) == [["A"]]


@pytest.mark.parametrize("text", ["=1+1", "+1+1", "-2+3", "@SUM(A1)", "\t=1", "\r=1", "=HYPERLINK(\"https://a.example\")"])
def test_text_is_never_a_formula(text):
    ws = book(("S", ["H"], [[text], ["-2.5"], [-2.5]]))["S"]
    assert ws["A2"].data_type == "s" and ws["A2"].value == text.replace("\r", "\n")
    assert ws["A3"].value == "-2.5" and ws["A4"].value == -2.5
    out = io.BytesIO()
    write_csv(out, ["H"], [[text]])
    assert list(csv.reader(io.StringIO(out.getvalue().decode("utf-8-sig"))))[1] == ["'" + text]


def test_a_heading_is_text_too():
    cell = book(("S", ["=1+1"], []))["S"]["A1"]
    assert (cell.data_type, cell.value) == ("s", "=1+1")


def test_control_characters_and_long_text_dont_break_a_workbook():
    ws = book(("S", ["H"], [["a\x00b\x0bc\ud800d"], ["x" * 40_000]]))["S"]
    assert ws["A2"].value == "abcd" and len(ws["A3"].value) == table_files.MAX_CELL_TEXT


def test_records_become_json_and_a_number_that_isnt_one_is_blank():
    ws = book(("S", ["H"], [[{"every": 2, "unit": "weeks"}], [float("nan")], [float("inf")]]))["S"]
    assert [r[0] for r in cells(ws)[1:]] == ['{"every": 2, "unit": "weeks"}', None, None]


def test_more_rows_than_a_sheet_holds_go_on_to_the_next(monkeypatch):
    monkeypatch.setattr(table_files, "MAX_SHEET_ROWS", 4)
    wb = book(("Readings", ["N"], ([n] for n in range(7))))
    assert wb.sheetnames == ["Readings", "Readings 2", "Readings 3"]
    assert [r[0] for name in wb.sheetnames for r in cells(wb[name])[1:]] == list(range(7))
    assert all(cells(wb[name])[0] == ["N"] for name in wb.sheetnames)
    monkeypatch.setattr(table_files, "MAX_SHEET_ROWS", 1000)
    monkeypatch.setattr(table_files, "MAX_SHEET_BYTES", 1)
    monkeypatch.setattr(table_files, "_BATCH", 2)
    wb = book(("Readings", ["N"], ([n] for n in range(5))))
    assert len(wb.sheetnames) == 3 and [r[0] for name in wb.sheetnames for r in cells(wb[name])[1:]] == list(range(5))


def test_sheet_names_are_made_to_fit():
    wb = book(("a/b:c*d?e[f]g\\h", ["A"], []), ("x" * 40, ["A"], []), ("X" * 40, ["A"], []))
    assert wb.sheetnames[0] == "a b c d e f g h" and all(len(n) <= 31 for n in wb.sheetnames)
    assert len({n.lower() for n in wb.sheetnames}) == 3


def test_csv_reads_back():
    out = io.BytesIO()
    n = write_csv(out, ["A", "B"], [["one, \"two\"\nthree", None], [True, {"a": 1}], ["\u00e9", 3.0]])
    assert n == 2 + 1 and out.getvalue().startswith(b"\xef\xbb\xbf")
    assert list(csv.reader(io.StringIO(out.getvalue().decode("utf-8-sig"), newline=""))) == [
        ["A", "B"], ["one, \"two\"\nthree", ""], ["TRUE", '{"a": 1}'], ["\u00e9", "3"]]
