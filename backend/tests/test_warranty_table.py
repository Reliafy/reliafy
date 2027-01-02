"""A warranty table (a Nevada chart: shipments by return period) uploaded as life data
(backend/services/warranty_table.py): the reading checked against SurPyval's NevadaTable, the web routes
(POST /api/datasets/warranty/read, /api/datasets/warranty), and MCP change dataset_upload with layout (so its
REST twin and the CLI).

SurPyval's NevadaTable is in 0.30; the app runs 0.29. The reference numbers below were printed by
SurPyval 0.30's ``NevadaTable(...).to_xcnt()`` for the same tables, and when the installed SurPyval has
the class the tests compare with it directly too."""

import numpy as np
import pytest

from backend.services import warranty_table as wt
from backend.tests.test_notation_datasets import web  # noqa: F401 - a fixture
from backend.tests.test_mcp import A, _call, _err, _ok, env  # noqa: F401 - env is a fixture

# ReliaSoft's warranty example (SurPyval's NevadaTable docstring): three monthly shipments.
SMALL = "Shipment,Shipped,Jun,Jul,Aug\nJun,100,3,3,5\nJul,140,,2,4\nAug,150,,,4\n"
SMALL_XCNT = ([[0, 1], [1, 2], [2, 3], [1, 1], [2, 2], [3, 3]], [2, 2, 2, 1, 1, 1], [9, 7, 5, 146, 134, 89])

# Six shipments over eight months, as a tab-separated paste with no header; a period with no returns at all.
SHIPPED = [500, 620, 580, 700, 650, 610]
RETURNS = [[4, 2, 3, 1, 2, 0, 3, 1], [None, 5, 1, 2, 2, 1, 0, 2], [None, None, 3, 2, 0, 1, 1, 0],
           [None, None, None, 6, 3, 2, 1, 4], [None, None, None, None, 2, 2, 3, 1],
           [None, None, None, None, None, 4, 1, 0]]
BIG_XCNT = ([[0, 1], [1, 2], [2, 3], [3, 4], [4, 5], [6, 7], [7, 8], [3, 3], [4, 4], [5, 5], [6, 6], [7, 7], [8, 8]],
            [2, 2, 2, 2, 2, 2, 2, 1, 1, 1, 1, 1, 1],
            [24, 11, 10, 6, 8, 5, 1, 605, 642, 684, 573, 607, 484])
# SurPyval 0.30: Weibull.fit(*NevadaTable(SHIPPED, RETURNS).to_xcnt()).params
BIG_WEIBULL = [3405.1142665553675, 0.6218938955821005]

# By periods in service ("age" layout): every row starts in the first column.
AGE = "A,50,2,1,0\nB,40,3,0,\nC,60,1,1,1,0\n"
AGE_XCNT = ([[0, 1], [1, 2], [2, 3], [2, 2], [3, 3], [4, 4]], [2, 2, 2, 1, 1, 1], [6, 2, 1, 37, 47, 57])


def _text(shipped, returns, sep="\t"):
    return "\n".join(sep.join([f"S{k + 1}", str(s)] + ["" if v is None else str(v) for v in row])
                     for k, (s, row) in enumerate(zip(shipped, returns)))


def _same(got, want):
    x, c, n = got
    assert np.allclose(np.asarray(x, float), np.asarray(want[0], float))
    assert list(c) == list(want[1]) and list(n) == list(want[2])


def test_the_reading_is_surpyvals_nevada_table():
    _same(wt.to_xcnt(wt.parse(SMALL), "warranty"), SMALL_XCNT)
    _same(wt.to_xcnt(wt.parse(_text(SHIPPED, RETURNS)), "warranty"), BIG_XCNT)
    _same(wt.to_xcnt(wt.parse(AGE), "warranty_age"), AGE_XCNT)


def test_against_the_installed_surpyval_when_it_has_the_class():
    import surpyval

    nevada = getattr(surpyval, "NevadaTable", None)
    if nevada is None:
        pytest.skip("SurPyval < 0.30: compared with 0.30's printed numbers above")
    rng = np.random.default_rng(7)
    for _ in range(20):
        S = int(rng.integers(1, 9))
        P = S + int(rng.integers(0, 6))
        shipped = rng.integers(50, 500, S)
        rows = [[None] * i + [int(v) for v in rng.integers(0, 4, P - i)] for i in range(S)]
        want = nevada(shipped=shipped, returns=rows).to_xcnt()
        _same(wt.to_xcnt(wt.parse(_text(shipped, rows, ",")), "warranty"),
              (want[0].tolist(), want[1].tolist(), want[2].tolist()))


def test_a_fit_of_the_saved_data_is_surpyvals_fit_of_the_table():
    import pandas as pd
    import io

    from backend import fitting

    out = wt.read(_text(SHIPPED, RETURNS), "months")
    df = pd.read_csv(io.StringIO(out["csv"]))
    r = fitting.fit("weibull", df, {"xl": "xl", "xr": "xr", "c": "c", "n": "n"})
    assert [p["value"] for p in r["params"]] == pytest.approx(BIG_WEIBULL, rel=1e-4)


def test_the_summary_and_each_shipment():
    out = wt.read(SMALL, "months")
    assert out["summary"] == "3 shipments, 390 units: 21 returned in service, 369 still in service (1 to 3 months)"
    assert out["shipments"][0] == {"label": "Jun", "shipped": 100, "in_service": 3, "returned": 11, "survivors": 89}
    assert out["columns"] == ["xl", "xr", "c", "n"] and out["n_rows"] == 6
    assert out["reading"] == {"xl": "xl", "xr": "xr", "c": "c", "n": "n", "unit": "months"}
    assert out["csv"].splitlines()[:2] == ["xl,xr,c,n", "0,1,2,9"]


@pytest.mark.parametrize("text, layout, words", [
    ("", "warranty", "Nothing to read"),
    ("Jun 100 3 3", "warranty", "Only one column"),
    ("A,100,3\nB,140,1,2\nC,150,,,4\n", "warranty", "before its first period in service"),
    ("A,100,3,1\nB,140,,2\nC,150,,\n", "warranty", "3 shipments but 2"),  # trailing blanks: no period
    ("A,10,6,6\nB,20,,1\n", "warranty", "12 returns but 10 units shipped"),
    ("A,10,1.5,2\nB,20,,1\n", "warranty", "whole, non-negative"),
    ("A,10,1,2\nB,twenty,,1\n", "warranty", "whole number of units"),
    ("A,50,2,,1\n", "warranty_age", "after a blank cell"),
])
def test_tables_that_cant_be_read_say_what_to_change(text, layout, words):
    with pytest.raises(wt.WarrantyTableError, match=words):
        wt.read(text, "months", layout)


# ---- the web routes -------------------------------------------------------------

def test_the_web_reads_saves_and_fits_a_warranty_table(web):  # noqa: F811
    live = web.post("/api/datasets/warranty/read", json={"text": SMALL, "unit": "Months"})
    assert live.status_code == 200 and live.json()["counts"]["returned"] == 21
    bad = web.post("/api/datasets/warranty/read", json={"text": "A,100,3\nB,140,1,2\nC,150,,,4\n"})
    assert bad.status_code == 200 and "first period in service" in bad.json()["error"]
    made = web.post("/api/datasets/warranty", json={"name": "Returns", "text": _text(SHIPPED, RETURNS),
                                                    "unit": "Months"})
    assert made.status_code == 200, made.text
    ds = made.json()
    assert [c["name"] for c in ds["columns"]] == ["xl", "xr", "c", "n"]
    got = web.get(f"/api/datasets/{ds['id']}").json()
    assert got["reading"]["unit"] == "Months" and got["reading_source"] == "saved"
    fit = web.post("/api/fit/weibull", data={"dataset_id": ds["id"], "xl": "xl", "xr": "xr", "c": "c",
                                             "n": "n"}).json()
    assert [p["value"] for p in fit["params"]] == pytest.approx(BIG_WEIBULL, rel=1e-4)
    r = web.post("/api/datasets/warranty", json={"name": "A", "text": SMALL, "unit": ""})
    assert r.status_code == 422 and "unit" in r.json()["detail"]
    r = web.post("/api/datasets/warranty", json={"name": "A", "text": "A,1,2\n", "unit": "Months"})
    assert r.status_code == 422 and "returns but" in r.json()["detail"]


# ---- MCP (and so REST and the CLI) -----------------------------------------------

@pytest.mark.usefixtures("mcp_on")
def test_mcp_dataset_upload_takes_a_warranty_table(env):  # noqa: F811
    out = _ok(_call(env.token[A], "change", {"action": "dataset_upload", "name": "Field returns", "csv": AGE,
                                             "layout": "warranty_age", "unit": "months"}))
    assert out["read_as"].startswith("3 shipments, 150 units: 9 returned")
    assert out["columns"] == ["xl", "xr", "c", "n"] and out["shipments"][1]["in_service"] == 2
    fit = _ok(_call(env.token[A], "analyse", {"action": "fit", "dataset_id": out["id"], "distribution": "weibull",
                                              "unit": "months"}))
    assert fit["censoring"]["n_right_censored"] == 37 + 47 + 57
    msg = _err(_call(env.token[A], "change", {"action": "dataset_upload", "name": "No unit", "csv": SMALL,
                                              "layout": "warranty"}))
    assert "unit" in msg
    msg = _err(_call(env.token[A], "change", {"action": "dataset_upload", "name": "Cols", "csv": SMALL,
                                              "layout": "warranty", "unit": "months", "x_col": "Jun"}))
    assert "leave out x_col" in msg


# ---- a column of row totals (c1207 WQA-J07) ------------------------------------------

SUPPLIER = ("ship_month,shipped,MIS 1,MIS 2,MIS 3,MIS 4,MIS 5,MIS 6,MIS 7,MIS 8,MIS 9,MIS 10,MIS 11,MIS 12,total\n"
            "2025-01,400,2,3,1,3,4,3,7,4,7,11,1,1,47\n"
            "2025-03,420,2,4,2,3,8,5,6,1,6,6,,,43\n"
            "2025-05,380,6,7,2,2,5,3,5,5,,,,,35\n"
            ",,,,,,,,,,,,,,\n"
            "2025-07,450,4,7,3,5,5,6,,,,,,,30\n"
            "2025-09,500,6,4,3,9,,,,,,,,,22\n"
            "2025-11,470,6,7,,,,,,,,,,,13\n")


def test_a_column_headed_total_is_skipped_and_said_so():
    out = wt.read(SUPPLIER, "months", "warranty_age")
    assert out["counts"] == {"shipments": 6, "units": 2620, "returned": 190, "survivors": 2430, "periods": 12}
    assert [s["returned"] for s in out["shipments"]] == [47, 43, 35, 30, 22, 13]
    assert [s["in_service"] for s in out["shipments"]] == [12, 10, 8, 6, 4, 2]
    assert "Column “total” skipped" in out["summary"]
    # The same as reading the table with the total column deleted by hand.
    by_hand = "\n".join(ln.rsplit(",", 1)[0] for ln in SUPPLIER.splitlines()) + "\n"
    assert wt.read(by_hand, "months", "warranty_age")["csv"] == out["csv"]


def test_an_unheaded_totals_column_is_named_never_filled_with_zero():
    no_header = "\n".join(SUPPLIER.splitlines()[1:]) + "\n"
    with pytest.raises(wt.WarrantyTableError) as err:
        wt.read(no_header, "months", "warranty_age")
    msg = str(err.value)
    assert "looks like each row's total" in msg and "Delete that column" in msg and "Fill the gap" not in msg
    # In the staircase too, where it would otherwise be read silently as one more period.
    with pytest.raises(wt.WarrantyTableError, match="looks like each row's total"):
        wt.read("A,100,3,3,5,11\nB,140,,2,4,6\nC,150,,,4,4\n", "months", "warranty")


def test_a_gap_mid_row_offers_both_readings_not_just_zero():
    with pytest.raises(wt.WarrantyTableError) as err:
        wt.read("A,50,2,,1\n", "months", "warranty_age")
    assert "delete that column" in str(err.value) and "put 0 in it" in str(err.value)
