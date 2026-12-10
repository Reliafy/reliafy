"""The next failure under a model whose failures level off (a bounded
cumulative intensity Λ): Goel-Okumoto, the S-shaped software models and
Cox-Lewis with β < 0. There is a chance of no further failure,
exp(−(Λ(∞) − Λ(age))), so the mean time to the next failure is infinite: it is
null with ``mean_finite`` False, never a finite number from a numerical
integral (before, Goel-Okumoto a = 30, b = 0.01 at age 400 gave 36.1)."""

import json
import math

import numpy as np
import pytest
from surpyval.recurrent import CoxLewis, CrowAMSAA, GoelOkumoto, InflectionS, MusaOkumoto, YamadaDelayedS

from backend import recurrent as rec
from backend.stats.recurrent.next_failure import cif_limit
from backend.tests.test_recurrent_software_growth import MAPPING, T_END, _defects


@pytest.mark.parametrize("age,none_after", [(200.0, 0.0172), (400.0, 0.577), (600.0, 0.928)])
def test_goel_okumoto_mean_is_not_finite(age, none_after):
    a, b = 30.0, 0.01
    out = rec.next_failure(GoelOkumoto.from_params([a, b]), age, within=[100])
    assert out["mean_time_to_next_failure"] is None and out["mean_finite"] is False
    exact = math.exp(-a * math.exp(-b * age))  # Λ(∞) − Λ(age) = a·e^(−b·age)
    assert out["prob_no_further_failure"] == pytest.approx(exact, rel=1e-9)
    assert out["prob_no_further_failure"] == pytest.approx(none_after, abs=5e-4)
    # A quantile is reached only below 1 − the chance of none after.
    for q in out["quantiles"]:
        reachable = q["q"] < 1 - exact
        assert q["reached"] is reachable
        assert (q["time_ahead"] is not None) is reachable and (q["age_at"] is not None) is reachable


def test_cox_lewis_with_falling_rate_is_bounded():
    alpha, beta, age = 0.0, -0.01, 150.0
    model = CoxLewis.from_params([alpha, beta])
    lam_inf = -math.exp(alpha) / beta
    assert cif_limit(model) == pytest.approx(lam_inf, rel=1e-12)
    out = rec.next_failure(model, age, within=[50])
    lam_age = math.exp(alpha) / beta * math.expm1(beta * age)
    assert out["mean_finite"] is False and out["mean_time_to_next_failure"] is None
    assert out["prob_no_further_failure"] == pytest.approx(math.exp(-(lam_inf - lam_age)), rel=1e-9)


def test_which_models_are_bounded():
    assert cif_limit(GoelOkumoto.from_params([30.0, 0.01])) == pytest.approx(30.0)
    assert cif_limit(YamadaDelayedS.from_params([30.0, 0.01])) == pytest.approx(30.0)
    assert cif_limit(InflectionS.from_params([30.0, 0.01, 2.0])) == pytest.approx(30.0)
    for m in (CrowAMSAA.from_params([50.0, 1.3]), CrowAMSAA.from_params([50.0, 0.5]),
              CoxLewis.from_params([-3.0, 0.002]), MusaOkumoto.from_params([30.0, 0.01])):
        assert math.isinf(cif_limit(m))


def test_unbounded_models_keep_their_numbers():
    # Pinned from dev before this change: the mean is the same integral as before.
    out = rec.next_failure(CrowAMSAA.from_params([50.0, 1.3]), 400.0, within=[10])
    assert out["mean_finite"] is True and out["prob_no_further_failure"] == 0.0
    assert out["mean_time_to_next_failure"] == pytest.approx(20.31542871767714, rel=1e-12)
    assert all(q["reached"] for q in out["quantiles"])
    cl = rec.next_failure(CoxLewis.from_params([-3.0, 0.002]), 300.0, within=[10])
    assert cl["mean_time_to_next_failure"] == pytest.approx(10.790218682216791, rel=1e-12)


def test_fitted_goel_okumoto_bounds_and_payload():
    _, cache_id = rec.fit(_defects(), MAPPING, "goel_okumoto", "hours", gof_test=False, record_end=T_END)
    live = rec.get_live(cache_id)
    out = rec.next_failure(live, 2 * T_END, within=[50])
    json.dumps(out, allow_nan=False)  # no NaN or Infinity anywhere
    assert out["mean_finite"] is False and out["mean_time_to_next_failure"] is None
    p, lo = out["prob_no_further_failure"], out["prob_no_further_failure_lower"]
    assert 0 < lo < p < 1  # the safe side: a lower bound on the chance of none
    by_q = {q["q"]: q for q in out["quantiles"]}
    assert by_q[0.1]["reached"] and 0 < by_q[0.1]["time_ahead_lower"] < by_q[0.1]["time_ahead"]
    # 0.9 is past 1 − p for the fit and for most draws: neither the time nor its lower bound is a number.
    assert by_q[0.9]["reached"] is False and by_q[0.9]["time_ahead"] is None
    assert by_q[0.9]["time_ahead_lower"] is None
    assert np.isfinite(out["within"][0]["prob_failure_upper"])
