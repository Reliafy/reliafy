"""Fit best ranks the Beta (0 to 1) when the data sit inside it, and says
which bounded distributions sat out and why."""

import matplotlib

matplotlib.use("Agg")

import numpy as np
import pandas as pd
import pytest
from surpyval import Beta

from backend import fitting

SHARES = np.random.default_rng(0).beta(5, 1.5, 40)


def test_beta_competes_and_wins_on_shares_with_surpyvals_own_aic():
    r = fitting.fit("best", pd.DataFrame({"x": SHARES}), {"x": "x"})
    sel = r["selection"]
    assert r["distribution_id"] == "beta"
    beta = next(c for c in sel["candidates"] if c["id"] == "beta")
    assert beta["aic"] == pytest.approx(float(Beta.fit(SHARES).aic()), rel=1e-9)
    left = {x["id"]: x["reason"] for x in sel["left_out"]}
    assert set(left) == {"beta4", "uniform"} and "overstates its AIC" in left["uniform"]


def test_life_data_say_why_beta_sat_out():
    t = np.random.default_rng(1).weibull(2.0, 30) * 1000
    r = fitting.fit("best", pd.DataFrame({"t": t}), {"x": "t"})
    left = {x["id"]: x["reason"] for x in r["selection"]["left_out"]}
    assert "outside 0 to 1" in left["beta"]
    assert all(c["id"] not in ("beta", "beta4", "uniform") for c in r["selection"]["candidates"])


def test_an_offset_keeps_beta_out():
    _, left = fitting.bounded_candidates({"x": SHARES}, {"offset": True})
    assert "an offset" in {x["id"]: x["reason"] for x in left}["beta"]
