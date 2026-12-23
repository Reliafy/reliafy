"""Several tables written as one Excel workbook (``POST /api/excel/workbook``)."""

import io

import pytest
from openpyxl import load_workbook

from backend import config, http_limits
from backend.services import table_workbook


def _read(data: bytes) -> dict:
    wb = load_workbook(io.BytesIO(data))
    return {ws.title: [[c.value for c in row] for row in ws.iter_rows()] for ws in wb}


def test_each_table_is_a_sheet_with_its_numbers_as_numbers():
    got = _read(table_workbook.write([
        {"name": "Tasks", "rows": [["Task", "Hours"], ["Leak check", 0.1], ["Oil change", None]]},
        {"name": "Tools", "rows": [["Tool"], ["Torque wrench"]]}]))
    assert list(got) == ["Tasks", "Tools"]
    assert got["Tasks"] == [["Task", "Hours"], ["Leak check", 0.1], ["Oil change", None]]


def test_text_that_looks_like_a_formula_stays_text():
    wb = load_workbook(io.BytesIO(table_workbook.write([{"name": "Notes", "rows": [["Note"], ["=1+1"], ["+61 7"]]}])))
    cell = wb["Notes"]["A2"]
    assert cell.value == "=1+1" and cell.data_type != "f"


def test_sheet_names_are_ones_excel_takes():
    got = _read(table_workbook.write([{"name": "FME(C)A / RCM: all", "rows": [["a"]]}, {"name": "x" * 40, "rows": [["a"]]},
                                      {"name": "X" * 40, "rows": [["a"]]}, {"name": "", "rows": [["a"]]}]))
    assert list(got) == ["FME(C)A RCM all", "x" * 31, "X" * 29 + " 2", "Sheet 4"]


@pytest.mark.parametrize("sheets", [None, [], [{"name": "A"}], [{"name": "A", "rows": ["not a row"]}], ["A"],
                                    [{"name": "A", "rows": [["a"]]}] * (table_workbook.MAX_SHEETS + 1)])
def test_what_cant_be_written_says_so(sheets):
    with pytest.raises(table_workbook.WorkbookError):
        table_workbook.write(sheets)


def test_too_many_cells_is_refused(monkeypatch):
    monkeypatch.setattr(table_workbook, "MAX_CELLS", 3)
    with pytest.raises(table_workbook.WorkbookError, match="one at a time"):
        table_workbook.write([{"name": "A", "rows": [["a", "b"], ["c", "d"]]}])


def test_the_route_answers_a_workbook_and_a_refusal_in_words():
    from fastapi.testclient import TestClient

    from backend.auth import get_current_user
    from backend.main import app

    app.dependency_overrides[get_current_user] = lambda: {"uid": "user-a"}
    try:
        client = TestClient(app)
        ok = client.post("/api/excel/workbook", json={"sheets": [{"name": "Tasks", "rows": [["Task"], ["Leak check"]]}]})
        assert ok.status_code == 200 and ok.headers["content-type"] == table_workbook.XLSX
        assert _read(ok.content) == {"Tasks": [["Task"], ["Leak check"]]}
        assert client.post("/api/excel/workbook", json={"sheets": []}).status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_the_tables_are_sent_within_the_ordinary_request_limit():
    assert http_limits.body_limit("/api/excel/workbook") == config.MAX_REQUEST_BYTES < http_limits.body_limit("/api/excel/table")
