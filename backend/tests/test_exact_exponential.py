"""Exact chi-square bounds for a constant failure rate (Exponential and HPP), checked against values
worked by hand from chi-square tables. With few failures the Wald bounds the app used before were
optimistic: one failure in 10,000 hours gave an MTTF of at least 2,776 hours, against an exact 2,571.

Chi-square quantiles used (tables; the df = 2 ones are -2 ln(1 - q) exactly):
  chi2(0.05; 2) = 0.1025866   chi2(0.90; 4) = 7.779440    chi2(0.95; 4) = 9.487729
  chi2(0.05; 4) = 0.7107230   chi2(0.90; 6) = 10.64464    chi2(0.95; 6) = 12.59159
  chi2(0.05; 8) = 2.732637    chi2(0.90; 8) = 13.36157    chi2(0.95; 8) = 15.50731
"""

import matplotlib

matplotlib.use("Agg")

import math

import pandas as pd
import pytest

from backend import fitting, life_bounds
from backend import recurrent as rec

ONE_IN_10K = pd.DataFrame({"t": [1000.0, 3000.0, 3000.0, 3000.0], "c": [0, 1, 1, 1]})  # r = 1, T = 10,000
COMPLETE = pd.DataFrame({"t": [500.0, 1500.0, 2000.0, 6000.0]})  # r = 4, T = 10,000, ends at a failure


def _live(result):
    return fitting._entry_for(result["functions"]["model_id"], None)["model"]


def test_one_failure_time_terminated_matches_the_hand_values():
    r = fitting.fit("exponential", ONE_IN_10K, {"x": "t", "c": "c"})
    lam = r["params"][0]  # the failure rate λ
    assert lam["value"] == pytest.approx(1e-4)
    # 90% two-sided on the rate: chi2(0.05; 2r) / 2T and chi2(0.95; 2r + 2) / 2T.
    assert lam["ci"][0] == pytest.approx(0.1025866 / 20000, rel=1e-5)
    assert lam["ci"][1] == pytest.approx(9.487729 / 20000, rel=1e-5)
    # MTTF one-sided 90% lower bound: 2T / chi2(0.90; 2r + 2) = 2,571, not Wald's 2,776.
    assert r["life"]["mttf"]["lower"] == pytest.approx(20000 / 7.779440, rel=1e-5)
    assert round(r["life"]["mttf"]["lower"]) == 2571
    # B10's lower bound: -ln(0.9) times the MTTF bound.
    b10 = next(b for b in r["life"]["b_lives"] if b["label"] == "B10")
    assert b10["lower"] == pytest.approx(-math.log(0.9) * 20000 / 7.779440, rel=1e-5)
    # The method is stated on the result.
    assert "time-terminated" in r["ci_note"] and "2r + 2" in r["life"]["bounds_note"]
    assert r["bounds_method"]["id"] == "chi_square" and r["bounds_method"]["failures"] == 1
    assert r["life"]["confidence"] == 0.9 and r["life"]["bound"] == "lower"


def test_complete_data_is_failure_terminated_with_2r_degrees_of_freedom():
    r = fitting.fit("exponential", COMPLETE, {"x": "t"})
    lam = r["params"][0]  # the failure rate λ
    assert lam["ci"][0] == pytest.approx(2.732637 / 20000, rel=1e-5)
    assert lam["ci"][1] == pytest.approx(15.50731 / 20000, rel=1e-5)
    assert r["life"]["mttf"]["lower"] == pytest.approx(20000 / 13.36157, rel=1e-5)
    assert "failure-terminated" in r["life"]["bounds_note"]


def test_the_calculator_band_and_time_at_reliability_are_exact_too():
    r = fitting.fit("exponential", ONE_IN_10K, {"x": "t", "c": "c"})
    model = _live(r)
    # R(1000) one-sided lower at 90%: exp(-1000 * chi2(0.90; 4) / 20000).
    band = fitting.confidence_bounds(r["functions"]["model_id"], on="sf", alpha_ci=0.10, bound="lower",
                                     at=[1000.0])
    assert band["lower"][0] == pytest.approx(math.exp(-1000 * 7.779440 / 20000), rel=1e-5)
    # Two-sided: R between exp(-t * 9.487729 / 2T) and exp(-t * 0.1025866 / 2T).
    two = fitting.confidence_bounds(r["functions"]["model_id"], on="sf", alpha_ci=0.10, at=[1000.0])
    assert two["lower"][0] == pytest.approx(math.exp(-1000 * 9.487729 / 20000), rel=1e-5)
    assert two["upper"][0] == pytest.approx(math.exp(-1000 * 0.1025866 / 20000), rel=1e-5)
    at = life_bounds.time_at_reliability(model, [0.9], 0.9, "lower")
    assert at["points"][0]["lower"] == pytest.approx(-math.log(0.9) * 20000 / 7.779440, rel=1e-5)


def test_other_fits_keep_their_wald_bounds():
    # An offset, MPP fit or another distribution isn't a plain constant rate: no exact bounds.
    r = fitting.fit("weibull", COMPLETE, {"x": "t"})
    assert "bounds_method" not in r and "chi-square" not in (r.get("ci_note") or "")
    trunc = pd.DataFrame({"t": [1000.0, 3000.0, 3000.0], "c": [0, 1, 1], "tl": [0.0, 500.0, 0.0]})
    rt = fitting.fit("exponential", trunc, {"x": "t", "c": "c", "tl": "tl"})
    assert "bounds_method" not in rt


def test_hpp_rate_and_demonstrated_mtbf_are_exact():
    # One system, failures at 2,000 and 5,000 h, observed to 10,000 h: r = 2, T = 10,000, time-terminated.
    df = pd.DataFrame({"unit": ["A", "A"], "t": [2000.0, 5000.0], "end": [10000.0, 10000.0]})
    payload, _ = rec.fit(df, {"i": "unit", "x": "t", "tr": "end"}, model_id="hpp", unit="hours", gof_test=False)
    assert payload["params"][0]["value"] == pytest.approx(2e-4, rel=1e-4)
    assert payload["rocof_ci"][0] == pytest.approx(0.7107230 / 20000, rel=1e-4)
    assert payload["rocof_ci"][1] == pytest.approx(12.59159 / 20000, rel=1e-4)
    assert payload["params"][0]["ci"] == payload["rocof_ci"]
    assert payload["mtbf_ci"][0] == pytest.approx(20000 / 12.59159, rel=1e-4)
    assert payload["demonstrated_mtbf"]["lower"] == pytest.approx(20000 / 10.64464, rel=1e-4)
    assert payload["bounds_method"] == "chi_square" and "time-terminated" in payload["bounds_text"]


def test_hpp_ending_at_its_last_failure_is_failure_terminated():
    # One system, failures at 1,000, 4,000, 6,000 and 10,000 h, the record ending at the last: r = 4, T = 10,000.
    df = pd.DataFrame({"unit": ["A"] * 4, "t": [1000.0, 4000.0, 6000.0, 10000.0]})
    payload, _ = rec.fit(df, {"i": "unit", "x": "t"}, model_id="hpp", unit="hours", gof_test=False)
    assert payload["demonstrated_mtbf"]["lower"] == pytest.approx(20000 / 13.36157, rel=1e-4)
    assert "failure-terminated" in payload["bounds_text"]


from backend.tests.test_model_export import client as export_client  # noqa: E402,F401 - a fixture


def test_download_as_python_prints_the_exact_bounds(export_client, tmp_path):  # noqa: F811
    from backend.tests.python_scripts import close, run
    from backend.tests.test_model_export import _save, _script

    csv = "hours,censored\n1000,0\n3000,1\n3000,1\n3000,1\n"
    model = _save(export_client, csv, distribution="exponential", x="hours", c="censored", unit="hours")
    res = model["results"]
    assert res["bounds_method"]["id"] == "chi_square"
    script = _script(export_client, model["id"])
    printed = run(script, tmp_path)
    assert "exact (chi-square), time-terminated" in printed["_stdout"]
    close(printed["Mean life"]["bound"], 20000 / 7.779440)
    close(printed["Mean life"]["bound"], res["life"]["mttf"]["lower"])
    b10 = next(b for b in res["life"]["b_lives"] if b["label"] == "B10")
    close(printed["B10"]["bound"], b10["lower"])
    # Given a survived age: the same exact bounds (a constant rate forgets the age).
    close(printed["Mean remaining life"]["bound"], 20000 / 7.779440)


def test_field_data_with_short_suspensions_is_time_terminated():
    # PLN-J16's shape: units watched to a set date, every suspension shorter than the one failure
    # (1 failure at 31 h, 24 runs of 4 h each still going): r = 1, T = 31 + 96 = 127 h.
    # The record ended at a date, not at the failure: time-terminated, 2r + 2 = 4 df on the upper rate.
    # Upper rate one-sided 90%: chi2(0.90; 4) / 2T = 7.779440 / 254 = 0.03063 (2r gave
    # chi2(0.90; 2) / 254 = 4.605170 / 254 = 0.01813, optimistic).
    df = pd.DataFrame({"t": [31.0] + [4.0] * 24, "c": [0] + [1] * 24})
    r = fitting.fit("exponential", df, {"x": "t", "c": "c"})
    assert "time-terminated" in r["life"]["bounds_note"]
    assert r["life"]["mttf"]["lower"] == pytest.approx(254 / 7.779440, rel=1e-5)
    b10 = next(b for b in r["life"]["b_lives"] if b["label"] == "B10")
    assert b10["lower"] == pytest.approx(-math.log(0.9) * 254 / 7.779440, rel=1e-5)


def test_remaining_life_given_an_age_takes_the_exact_bounds():
    # ANL-J15: an exponential's mean remaining life is its mean life 1/λ at any age, so its bound is
    # the mean life's exact one, 2T / chi2(0.90; 2r + 2) = 20,000 / 7.779440 = 2,571 (the delta
    # method's mrl_cb gave a different, optimistic figure). R(1,000 | 5,000) = R(1,000), with the
    # exact lower bound exp(-1,000 · 7.779440 / 20,000).
    from backend import conditional_life

    model = _live(fitting.fit("exponential", ONE_IN_10K, {"x": "t", "c": "c"}))
    for age in (0.0, 5000.0):
        mrl = conditional_life.mean_remaining_life(model, age, 0.9, "lower")
        assert mrl["value"] == pytest.approx(10000.0)
        assert mrl["lower"] == pytest.approx(20000 / 7.779440, rel=1e-6)
        assert "time-terminated" in mrl["bounds_note"]
    two = conditional_life.mean_remaining_life(model, 5000.0, 0.9, "two-sided")
    assert two["lower"] == pytest.approx(20000 / 9.487729, rel=1e-6)
    assert two["upper"] == pytest.approx(20000 / 0.1025866, rel=1e-6)
    cr = conditional_life.conditional_reliability(model, 1000.0, 5000.0, 0.9, "lower")
    assert cr["points"][0]["lower"] == pytest.approx(math.exp(-1000 * 7.779440 / 20000), rel=1e-6)
    assert cr["method"] == "exact (chi-square)"
