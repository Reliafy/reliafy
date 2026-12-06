"""DSC-J06: a nightly file with bad rows in its time column. The upload names every one (row,
column, value, problem) and a fit refuses naming them all, not with the library's bare
"Variable 'x' cannot contain NaN values"."""

import io

import pytest

from backend import fitting
from backend.fitting import FitError
from backend.tests.test_api_tools import env  # noqa: F401
from backend.tests.test_mcp import _ok, _run  # noqa: F401

pytestmark = pytest.mark.usefixtures("mcp_on")


def _fans() -> str:
    """28 fans; F07 is -120, F12 blank, F19 "n/a"."""
    lines = ["fan,hours,status"]
    for i in range(1, 29):
        hours = {7: "-120", 12: "", 19: "n/a"}.get(i, str(500 + 150 * i))
        lines.append(f"F{i:02d},{hours},{'S' if i % 4 == 0 else 'F'}")
    return "\n".join(lines) + "\n"


def test_every_bad_row_is_named_on_reading_and_by_the_fit():
    df = fitting.read_dataframe(_fans().encode())
    problems = fitting.time_row_problems(df, "hours")
    assert problems == [
        {"row": 7, "column": "hours", "value": "-120", "problem": "below 0"},
        {"row": 12, "column": "hours", "value": None, "problem": "blank"},
        {"row": 19, "column": "hours", "value": "n/a", "problem": "not a number"},
    ]
    with pytest.raises(FitError) as err:
        fitting.fit("weibull", df, {"x": "hours", "c": "status"}, options={"c_map": {"F": 0, "S": 1}})
    assert str(err.value) == (
        "2 rows have no number in “hours”: row 12 (blank) and row 19 (“n/a”). Fill them in, give those rows "
        "a range (xl to xr), or leave them out. Also below 0: row 7 (“-120”), which a life distribution "
        "(Weibull, Lognormal, Gamma) can't take.")
    # The clean rows still fit.
    clean = df.drop(index=[6, 11, 18]).reset_index(drop=True)
    assert fitting.fit("weibull", clean, {"x": "hours", "c": "status"}, options={"c_map": {"F": 0, "S": 1}})["params"]


def test_the_upload_names_every_bad_row(env):  # noqa: F811
    r = env.post("/api/v1/change/dataset_upload", {"name": "Fans", "csv": _fans(), "x_col": "hours",
                                                    "c_col": "status", "c_meanings": {"F": 0, "S": 1}})
    assert r.status_code == 200, r.text
    body = r.json()
    assert [(p["row"], p["problem"]) for p in body["problem_rows"]] == [
        (7, "below 0"), (12, "blank"), (19, "not a number")]
    assert "row 19 (“n/a”)" in body["problem_note"]
    fit = env.post("/api/v1/analyse/fit", {"dataset_id": body["id"], "distribution": "weibull"})
    assert fit.status_code == 422
    assert "row 12 (blank) and row 19 (“n/a”)" in fit.json()["detail"]
    # A clean file says nothing.
    ok = env.post("/api/v1/change/dataset_upload", {"name": "Clean", "csv": "hours,c\n120,0\n340,0\n510,1\n700,0",
                                                     "x_col": "hours", "c_col": "c"})
    assert "problem_rows" not in ok.json()


def test_na_text_survives_a_latin1_file():
    df = fitting.read_dataframe("fan,hours\nA,10\nB,NA\nC,café\n".encode("latin-1"))
    assert [(p["row"], p["value"]) for p in fitting.time_row_problems(df, "hours")] == [(2, "NA"), (3, "café")]
