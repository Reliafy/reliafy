"""Gap 1.5: a proper 90% two-sided interval on the optimal replacement age and the failure-finding interval,
from the fitted model's parameter uncertainty (strategy_uncertainty.py), in place of the one-at-a-time range.
Each interval is checked against a calculation written out here independently."""

import math

import numpy as np
import pytest
import surpyval

from backend.services import strategy as st
from backend.services import strategy_uncertainty as su
from backend.tests.test_mcp import A, _call, _ok, env  # noqa: F401 - env is a fixture
from backend.tests.test_mcp_findings import _fitted_weibull


def _fit(seed=1, n=30, beta=2.5, scale=1000.0):
    rng = np.random.default_rng(seed)
    model = surpyval.Weibull.fit(scale * rng.weibull(beta, n))
    params = [{"name": "alpha", "value": float(model.params[0])}, {"name": "beta", "value": float(model.params[1])}]
    return model, params, np.asarray(model.covariance(), dtype=float)


def test_replacement_interval_is_the_draws_percentiles_written_out_by_hand():
    model, params, cov = _fit()
    res = st.optimal_replacement("weibull", params, 100, 1000, unit="hours", covariance=cov.tolist())
    ci = res["optimal_time_interval"]
    assert ci["level"] == 0.9 and ci["side"] == "two-sided" and ci["draws"] == su.DRAWS
    assert ci["method"] == su.REPLACEMENT_METHOD and ci["share_run_to_failure"] == 0.0
    assert ci["lower"] < res["optimal_time"] < ci["upper"]
    # By hand: draws normal on the log scale, the best age for each from RePyability, 5th and 95th percentiles.
    from repyability.non_repairable import NonRepairable

    theta = np.log(model.params)
    rng = np.random.default_rng(su.SEED)
    draws = np.exp(rng.multivariate_normal(theta, cov / np.outer(model.params, model.params), size=su.DRAWS,
                                           method="cholesky"))
    ages = []
    for a, b in draws:
        nr = NonRepairable(surpyval.Weibull.from_params([a, b]))
        nr.set_costs_planned_and_unplanned(100, 1000)
        ages.append(float(np.ravel(nr.find_optimal_replacement())[0]))
    lo, hi = np.quantile(ages, [0.05, 0.95], method="inverted_cdf")
    assert ci["lower"] == pytest.approx(lo, rel=1e-6) and ci["upper"] == pytest.approx(hi, rel=1e-6)
    # About 320 to 440 hours around an optimum of about 370.
    assert 300 < ci["lower"] < 340 and 420 < ci["upper"] < 460
    assert "90% two-sided" in res["optimal_time_interval_note"] and "200 parameter sets" in res["optimal_time_interval_note"]
    # The same every time (a fixed seed).
    again = st.optimal_replacement("weibull", params, 100, 1000, unit="hours", covariance=cov.tolist())
    assert again["optimal_time_interval"] == ci


def test_replacement_interval_reaches_run_to_failure_when_wear_out_is_weakly_shown():
    _, params, cov = _fit(seed=4, n=12, beta=1.4)
    res = st.optimal_replacement("weibull", params, 400, 1000, covariance=cov.tolist())
    ci = res["optimal_time_interval"]
    assert ci["upper"] is None and ci["upper_run_to_failure"] is True and ci["share_run_to_failure"] > 0.05
    assert "to run to failure" in res["optimal_time_interval_note"]


def test_no_interval_without_a_covariance_and_the_range_is_named_a_sensitivity_check():
    params = [{"name": "alpha", "value": 32.66, "ci": [25.32, 42.13]}, {"name": "beta", "value": 1.819, "ci": [1.215, 2.721]}]
    res = st.optimal_replacement("weibull", params, 1000, 8000, unit="Months")
    assert res["optimal_time_interval"] is None and "No 90% interval" in res["optimal_time_interval_note"]
    rng = res["optimal_time_range"]
    assert rng["label"] == "Optimum with each parameter at its 90% bounds"
    assert res["optimal_time_range_note"].startswith("Optimum with each parameter at its 90% bounds, one at a time")
    assert "sensitivity check, not a confidence interval" in res["optimal_time_range_note"]
    # A fit with an offset (or LFP, zero inflation, a hazard ratio) keeps only the check.
    _, plain, cov = _fit()
    offset = st.optimal_replacement("weibull", plain, 100, 1000, extras={"gamma": 10.0}, covariance=cov.tolist())
    assert offset["optimal_time_interval"] is None
    # A covariance of the wrong size isn't used.
    assert st.optimal_replacement("weibull", plain, 100, 1000, covariance=[[1.0]])["optimal_time_interval"] is None


def test_ffi_interval_one_parameter_is_the_rate_interval_carried_through():
    params = [{"name": "failure_rate", "value": 0.002491, "ci": [0.001739, 0.00357]}]
    r = st.failure_finding("exponential", params, 0.99, "Months")
    ci = r["interval_ci"]
    at = [st.failure_finding("exponential", [{"name": "failure_rate", "value": v}], 0.99)["interval"]
          for v in (0.00357, 0.001739)]
    assert (ci["lower"], ci["upper"]) == (pytest.approx(at[0], rel=1e-9), pytest.approx(at[1], rel=1e-9))
    assert ci["side"] == "two-sided" and ci["method"] == su.ONE_PARAM_METHOD
    assert ci["lower"] < r["interval"] < ci["upper"]
    # The one-sided bound is still given for the API (back-compat), not shown when the interval is.
    assert r["interval_bound"]["side"] == "one-sided"


def test_ffi_interval_delta_method_agrees_with_parameter_draws():
    model, params, cov = _fit()
    r = st.failure_finding("weibull", params, 0.99, "hours", covariance=cov.tolist())
    ci = r["interval_ci"]
    assert ci["method"] == su.FFI_METHOD and ci["lower"] < r["interval"] < ci["upper"]
    # Independently: the interval for parameter sets drawn from the fit (log scale), 5th to 95th percentile.
    rng = np.random.default_rng(7)
    draws = np.exp(rng.multivariate_normal(np.log(model.params), cov / np.outer(model.params, model.params), 300))
    got = [st._solve_interval(surpyval.Weibull.from_params(list(d)), 0.01, True, 0.0,
                              float(surpyval.Weibull.from_params(list(d)).mean())) for d in draws]
    lo, hi = np.quantile(got, [0.05, 0.95])
    assert ci["lower"] == pytest.approx(lo, rel=0.1) and ci["upper"] == pytest.approx(hi, rel=0.15)
    assert "90% two-sided" in r["interval_ci_note"] and "Fisher matrix" in r["interval_ci_note"]
    # Without a covariance: none, and the one-at-a-time bound is named a sensitivity check.
    bounded = [{**p, "ci": [p["value"] * 0.8, p["value"] * 1.2]} for p in params]
    plain = st.failure_finding("weibull", bounded, 0.99, "hours")
    assert plain["interval_ci"] is None and plain["interval_bound"]["sensitivity"] is True
    assert "sensitivity check, not a confidence interval" in plain["bound_note"]


def test_saved_models_give_the_interval_through_the_tools(env):  # noqa: F811
    wear, _ = _fitted_weibull(env, "Wear", seed=7, beta=4.0, n=60, cutoff=1e9)
    out = _ok(_call(env.token[A], "analyse", {"action": "optimal_replacement", "model_id": wear,
                                              "planned_cost": 4000, "unplanned_cost": 25000}))
    ci = out["optimal_time_interval"]
    assert ci and ci["method"] == su.REPLACEMENT_METHOD and ci["lower"] < out["optimal_time"] < ci["upper"]
    ff = _ok(_call(env.token[A], "analyse", {"action": "failure_finding_interval", "model_id": wear,
                                             "target_availability": 0.99}))
    assert ff["interval_ci"]["lower"] < ff["interval"] < ff["interval_ci"]["upper"]
    # Parameters typed in (no fit): no interval.
    inline = _ok(_call(env.token[A], "analyse", {"action": "optimal_replacement", "distribution_id": "weibull",
                                                 "params": [{"name": "alpha", "value": 7746}, {"name": "beta", "value": 4}],
                                                 "planned_cost": 4000, "unplanned_cost": 25000}))
    assert inline["optimal_time_interval"] is None
    # Parameters that aren't the saved fit's get no covariance from it.
    assert su.saved_covariance(env.db, wear, [A], "weibull",
                               [{"name": "alpha", "value": 1.0}, {"name": "beta", "value": 1.0}]) is None
    assert math.isfinite(su.saved_covariance(env.db, wear, [A], "weibull", [
        {"name": p["name"], "value": p["value"]}
        for p in _ok(_call(env.token[A], "get", {"kind": "model", "id": wear}))["params"]])[0][0])
