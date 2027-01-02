"""Medians and B-lives the model gives, not read off a drawn curve (#1152).

A count model's B-life is a whole count (the smallest k with F(k) ≥ p), and a non-parametric
estimate is a step curve: neither is a line through a 300-point grid. And a step estimate's hf/df
are the jumps at its steps, not a rate per unit time, so they aren't served as one."""

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from backend import fitting

COUNTS = pd.DataFrame({"k": np.r_[np.arange(5, 260, 5), np.full(9, 600)],
                       "c": np.r_[np.zeros(51), np.ones(9)].astype(int)})


def test_a_count_models_b_lives_are_its_own_discrete_quantiles():
    r = fitting.fit("poisson", COUNTS, {"x": "k", "c": "c"})
    mu = r["params"][0]["value"]
    lives = {b["label"]: b["value"] for b in r["life"]["b_lives"]}
    # Hand check: Poisson(μ̂) quantiles, the smallest k with F(k) ≥ p.
    for label, p in (("B1", 0.01), ("B10", 0.10), ("B50", 0.50)):
        assert lives[label] == stats.poisson.ppf(p, mu)
    assert lives["B50"] == 201.0


def test_a_step_estimate_serves_no_hazard_or_density_rate():
    df = pd.DataFrame({"t": [1000.0, 2000.0, 3000.0, 4000.0, 5000.0], "c": [0, 0, 1, 0, 1]})
    r = fitting.fit("kaplan_meier", df, {"x": "t", "c": "c"})
    curves = r["functions"]["curves"]
    assert curves["hf"] is None and curves["df"] is None
    assert curves["sf"] is not None and curves["Hf"] is not None
    b50 = next(b for b in r["life"]["b_lives"] if b["label"] == "B50")
    # KM: R = 4/5 after 1,000, 3/5 after 2,000, (3/5)(1/2) = 0.3 after 4,000: B50 = 4,000 exactly.
    assert b50["value"] == pytest.approx(4000.0)
