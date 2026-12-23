"""A regression with one category over its data: each group's model curve beside the group's own estimate, for
inspection windows and for exact ages, through the saved model's endpoint."""

import io

import numpy as np
import pandas as pd
import pytest
from surpyval import Turnbull
from surpyval.univariate.regression import WeibullPH

from backend.fitting.distributions import TURNBULL_NPMLE
from backend.tests.test_regression_diagnostics import client  # noqa: F401 - the signed-in test client


def _windows() -> pd.DataFrame:
    """Two routes looked at every 100: the age last seen working, and found failed by (blank: still running)."""
    rng = np.random.default_rng(3)
    rows = []
    for route, scale in (("coastal", 500), ("inland", 800)):
        for life in scale * rng.weibull(2.0, 60):
            last = 100 * np.floor(life / 100)
            rows.append({"seen": min(last, 1000), "found": last + 100 if last < 1000 else np.nan, "route": route, "bay": len(rows) % 9})
    return pd.DataFrame(rows)


def _saved(client, df, dist="weibull_ph", **fields):  # noqa: F811
    r = client.post("/api/models", data={"name": "By route", "distribution": dist, "unit": "hours", **fields},
                    files={"file": ("d.csv", io.BytesIO(df.to_csv(index=False).encode()), "text/csv")})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_each_groups_curve_over_its_inspection_windows(client):  # noqa: F811
    df = _windows()
    mid = _saved(client, df, xl="seen", xr="found", z=["route"])
    got = client.get(f"/api/models/{mid}/group-curves").json()
    assert got["available"] is True and got["column"] == "route" and got["windows"] is True
    assert [g["group"] for g in got["groups"]] == ["coastal", "inland"] and [g["units"] for g in got["groups"]] == [60, 60]
    for g in got["groups"]:
        # The data's own curve is the group's Turnbull estimate, with no distribution.
        rows = df[df["route"] == g["group"]]
        lo = np.where(rows["seen"] <= 0, -np.inf, rows["seen"])
        km = Turnbull.fit(xl=lo, xr=rows["found"].fillna(np.inf), **TURNBULL_NPMLE)
        assert g["data"]["R"][1:] == pytest.approx(np.asarray(km.R, float), abs=1e-6)
        # And the model's is a proper reliability curve over the same ages.
        R = np.array(g["model"]["R"], float)
        assert R[0] == pytest.approx(1) and np.all(np.diff(R) <= 1e-9) and g["model"]["x"][-1] == g["data"]["x"][-1]
        # They're the same data, so they don't sit far apart.
        assert np.max(np.abs(np.interp(g["data"]["x"][1:], g["model"]["x"], R) - np.array(g["data"]["R"][1:]))) < 0.2


def test_exact_ages_and_the_models_own_numbers(client):  # noqa: F811
    df = pd.DataFrame({"t": np.r_[np.arange(10, 210, 10), np.arange(20, 420, 20)], "s": [0, 0, 0, 1] * 10,
                       "make": ["A"] * 20 + ["B"] * 20})
    mid = _saved(client, df, x="t", c="s", z=["make"])
    got = client.get(f"/api/models/{mid}/group-curves").json()
    assert got["available"] is True and got["windows"] is False
    want = WeibullPH.fit_from_df(df, x_col="t", c_col="s", formula="make")
    for g in got["groups"]:
        at = np.array(g["model"]["x"][1:], float)
        assert g["model"]["R"][1:] == pytest.approx(np.asarray(want.sf(at, pd.DataFrame({"make": [g["group"]]})), float), rel=1e-4)


def test_why_there_is_no_picture(client):  # noqa: F811
    df = _windows()
    two = client.get(f"/api/models/{_saved(client, df, xl='seen', xr='found', z=['route', 'bay'])}/group-curves").json()
    assert two["available"] is False and "one covariate, a category" in two["reason"]
    number = client.get(f"/api/models/{_saved(client, df, xl='seen', xr='found', z=['bay'])}/group-curves").json()
    assert number["available"] is False
    assert client.get("/api/models/nope/group-curves").status_code == 404
