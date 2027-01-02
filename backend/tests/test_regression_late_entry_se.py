"""Parametric regression with late entry: no standard errors from a covariance that is wrong (#1150).

HWF-J01 (Weibull PH, drives by model, entered late): SurPyval gave the KV-10 coefficient SE 0.0038
on the row file (0.038 on the counts file) and TS-12's nan (0.024), where the likelihood's own
Hessian, worked by hand (central differences on an independent log-likelihood with the H(tl) term),
gives 0.041 and 0.042 — about sqrt(1/1,128 + 1/1,206) and sqrt(1/1,062 + 1/1,206) from the failures
in each group. So the HR interval read 0.824–0.835 against 0.775–0.888. Until the package's
covariance is right, the app shows the estimates without SEs, intervals, p-values or bounds."""

import numpy as np
import pandas as pd

from backend import fitting
from backend.fitting import regression


def _drives(late: bool) -> pd.DataFrame:
    rng = np.random.default_rng(1150)
    n = 300
    group = rng.integers(0, 2, n)
    life = rng.weibull(1.3, n) * np.where(group == 1, 1200.0, 1000.0)
    entry = rng.uniform(0, 400, n) if late else np.zeros(n)
    keep = life > entry
    end = entry + 900.0
    x = np.minimum(life, end)
    c = (life > end).astype(int)
    return pd.DataFrame({"x": x, "c": c, "tl": entry, "g": group.astype(float)})[keep]


def test_late_entry_withholds_ses_intervals_and_bounds():
    df = _drives(late=True)
    r = fitting.fit("weibull_ph", df, {"x": "x", "c": "c", "tl": "tl"}, covariates=["g"])
    assert r["se_note"] == regression.LATE_ENTRY_NOTE
    for row in [*r["params"], *r["coefficients"]]:
        assert row["se"] is None and row["ci"] is None
    assert all(c.get("p") is None for c in r["coefficients"])
    assert all(c["value"] is not None for c in r["coefficients"])  # the estimates stand


def test_without_late_entry_the_ses_stay():
    df = _drives(late=False)
    r = fitting.fit("weibull_ph", df, {"x": "x", "c": "c"}, covariates=["g"])
    assert "se_note" not in r
    assert all(c["se"] is not None and c["ci"] is not None for c in r["coefficients"])


def test_late_entry_b_lives_at_a_row_come_without_bounds():
    from backend import regression_bands

    df = _drives(late=True)
    r = fitting.fit("weibull_ph", df, {"x": "x", "c": "c", "tl": "tl"}, covariates=["g"])
    entry = fitting._entry_for(r["functions"]["model_id"], None)
    out = regression_bands.life_answer(entry["model"], entry["fields"], {"confidence": 0.9})
    assert all(b["lower"] is None for b in out["b_lives"]) and out["bounds_note"] == regression.LATE_ENTRY_NOTE
    assert all(b["value"] is not None for b in out["b_lives"])
