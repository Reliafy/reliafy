"""The Calculator's "Next failure" card on an imperfect-repair model (Kijima I/II, ARA, ARI, G1) or a
renewal model: 90% one-sided bounds on the safe side, from draws of the fitted life parameters.

A system that has run ``age`` with no failure since has had no repair, so the repair parameter
doesn't change its next failure: it is the base life's survival from that age. The bounds are
checked against a delta-method bound worked out here from SurPyval's own covariance."""

import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from backend import recurrent as rec
from backend.stats.recurrent import duane

CSV = Path(__file__).parent / "fixtures" / "compressor_repairs.csv"
MAPPING = {"i": "compressor", "x": "hours_at_failure", "tr": "observed_to_h"}
Z90 = 1.2815515655446004  # one-sided 90%


def _fit(model_id):
    _, cid = rec.fit(pd.read_csv(CSV), MAPPING, model_id, "hours", gof_test=False)
    return rec.get_live(cid)


@pytest.mark.parametrize("model_id", ["grp_i", "grp_ii", "ara", "ari", "g1", "renewal"])
def test_every_imperfect_repair_model_has_bounds_on_the_safe_side(model_id):
    out = rec.next_failure(_fit(model_id), 300, within=[200], quantiles=[0.1, 0.5])
    w = out["within"][0]
    assert out["level"] == 0.9 and "one-sided" in out["bounds_note"] and "life parameters" in out["bounds_note"]
    assert w["prob_failure"] < w["prob_failure_upper"] < 1
    for q in out["quantiles"]:
        assert 0 < q["time_ahead_lower"] < q["time_ahead"]


def test_kijima_point_and_bound_match_the_weibull_from_that_age_and_the_delta_method():
    live = _fit("grp_i")
    q, alpha, beta = (float(v) for v in live.params)
    age, ahead = 300.0, 200.0

    def mu(a, b):
        return ((age + ahead) / a) ** b - (age / a) ** b

    out = rec.next_failure(live, age, within=[ahead], quantiles=[0.5])
    w = out["within"][0]
    # No repair since new: the base Weibull's survival from the age, whatever q is.
    assert w["prob_failure"] == pytest.approx(-math.expm1(-mu(alpha, beta)), rel=1e-6)
    med = alpha * ((age / alpha) ** beta + math.log(2)) ** (1 / beta) - age
    assert out["quantiles"][0]["time_ahead"] == pytest.approx(med, rel=1e-3)

    # Delta method on log(mu) over (alpha, beta), their block of SurPyval's covariance.
    cov = np.asarray(live.covariance(), dtype=float)[1:, 1:]
    p = np.array([alpha, beta])
    g = np.zeros(2)
    for k in range(2):
        h = np.zeros(2)
        h[k] = p[k] * 1e-6
        g[k] = (math.log(mu(*(p + h))) - math.log(mu(*(p - h)))) / (2 * h[k])
    up = -math.expm1(-math.exp(math.log(mu(alpha, beta)) + Z90 * math.sqrt(g @ cov @ g)))
    assert w["prob_failure_upper"] == pytest.approx(up, rel=0.05)


def test_the_repair_parameter_does_not_move_the_bounds():
    live = _fit("ara")
    d = live.to_dict()
    other = type(live).from_dict({**d, "restoration": 0.9})
    a = rec.next_failure(live, 300, within=[200])
    b = rec.next_failure(other, 300, within=[200])
    assert a["within"][0]["prob_failure"] == pytest.approx(b["within"][0]["prob_failure"], rel=1e-12)
    assert a["within"][0]["prob_failure_upper"] == pytest.approx(b["within"][0]["prob_failure_upper"], rel=1e-12)


def test_a_model_without_fit_uncertainty_says_why(monkeypatch):
    live = _fit("g1")
    monkeypatch.setattr(duane, "model_covariance", lambda m: None)
    out = rec.next_failure(live, 300, within=[200])
    assert "prob_failure_upper" not in out["within"][0]
    assert out["bounds_note"].startswith("No bounds")
