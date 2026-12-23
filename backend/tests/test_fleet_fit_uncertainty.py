"""#1179 (WQA-J09, REL-03): a fleet forecast on a fitted model gives a 90% range that allows for the
fit's own uncertainty as well as chance. Checked against a brute-force Monte Carlo written here: draw
the parameters (normal on the log scale, from the fit's covariance), then each item's failure as a
Bernoulli with its chance under that draw."""

import numpy as np
import pytest
import surpyval

from backend.services.decisions.fleet import fit_spread
from backend.services.decisions.fleet.life import _LifeInputs, _compute_life

N_ITEMS = 400


def _fit():
    rng = np.random.default_rng(7)
    x = 400.0 * rng.weibull(1.0, 25)
    model = surpyval.Weibull.fit(x)
    params = [{"name": "alpha", "value": float(model.alpha)}, {"name": "beta", "value": float(model.beta)}]
    return params, fit_spread.covariance_of(model, 2)


def _items():
    return [{"id": f"u{i}", "name": f"U{i}", "current_use": float(5 * (i % 60)), "usage_rate": 10.0}
            for i in range(N_ITEMS)]


def _forecast(params, cov, method, periods=6):
    results = {"params": params, "distribution_id": "weibull", "extras": None, "unit": "hours"}
    if cov is not None:
        results["covariance"] = cov
    settings = {"periods": periods, "period_label": "months", "method": method, "rate_source": "manual",
                "default_rate": 10.0, "failure_cost": 100.0}
    return _compute_life(_LifeInputs("m", "M", results, settings, _items(), False, None))


def _brute(params, cov, draws=6000):
    rng = np.random.default_rng(99)
    v = np.array([p["value"] for p in params])
    c = np.asarray(cov) / np.outer(v, v)
    logs = rng.multivariate_normal(np.log(v), c, size=draws)
    ages = np.array([it["current_use"] for it in _items()])
    use = 60.0
    counts = []
    for a, b in np.exp(logs):
        sf = lambda t: np.exp(-(t / a) ** b)  # noqa: E731
        p = 1 - sf(ages + use) / sf(ages)
        counts.append(rng.binomial(1, p).sum())
    return np.percentile(counts, [5, 95])


def test_first_failures_range_allows_for_the_fit():
    params, cov = _fit()
    assert cov is not None
    chance = _forecast(params, None, "single")
    out = _forecast(params, cov, "single")
    assert out["fit_uncertainty"] is True and "fit_uncertainty" not in chance
    assert out["expected"] == pytest.approx(chance["expected"])  # the point estimate is unchanged
    lo, hi = _brute(params, cov)
    # Much wider than chance alone, and within 10% of the brute-force mixture at each end.
    assert hi - lo > 1.5 * (chance["interval"][1] - chance["interval"][0])
    assert out["interval"][0] == pytest.approx(lo, rel=0.1)
    assert out["interval"][1] == pytest.approx(hi, rel=0.1)
    # The cost of the total moves with the failures (cost 100 a failure).
    st = out["strategy"]["total"]
    assert st["cost"]["interval"][1] == pytest.approx(st["failures"]["interval"][1] * 100.0, rel=1e-6)


def test_renewals_range_allows_for_the_fit_too():
    params, cov = _fit()
    chance = _forecast(params, None, "renewals")
    out = _forecast(params, cov, "renewals")
    assert out["fit_uncertainty"] is True
    assert out["interval"][0] < chance["interval"][0] and out["interval"][1] > chance["interval"][1]
    assert out["interval"][0] <= out["expected"] <= out["interval"][1]


def test_the_same_months_have_one_range_wherever_they_are_read():
    """The forecast's total read 34 to 46 and its only year 33 to 46: each was widened for the fit's
    uncertainty with its own random draws."""
    params, cov = _fit()
    out = _forecast(params, cov, "renewals", periods=12)
    st = out["strategy"]
    (year,) = st["yearly"]
    assert (year["from_period"], year["to_period"]) == (1, 12)
    assert year["failures"]["interval"] == out["interval"] == st["total"]["failures"]["interval"]
    assert year["cost"]["interval"] == st["total"]["cost"]["interval"]
