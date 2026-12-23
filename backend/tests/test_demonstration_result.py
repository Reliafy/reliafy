"""A finished demonstration test read back: what the units (or the test time) and the failures seen show, at the
confidence asked for, against the closed forms (Clopper-Pearson, chi-squared)."""

import pytest
from scipy import stats

from backend.services import strategy_store
from backend.services.strategy import StrategyError, demonstration_test
from backend.tests.python_scripts import close
from backend.tests.test_test_plan_export import _both, client  # noqa: F401 - the same signed-in client


def _shown(n, r, c):
    """The one-sided Clopper-Pearson lower bound on the reliability."""
    return float(stats.beta.ppf(1 - c, n - r, r + 1))


@pytest.mark.parametrize("n, r", [(45, 1), (45, 0), (20, 3), (300, 12)])
def test_a_pass_fail_test_shows_the_exact_lower_bound(n, r):
    out = demonstration_test(finished=True, units=n, failures=r, reliability=0.95, confidence=0.9)
    assert out["demonstrated_reliability"] == pytest.approx(_shown(n, r, 0.9), rel=1e-9)
    assert out["best_estimate"] == pytest.approx(1 - r / n)
    # The confidence in the target: one minus the chance a design only at the target does this well.
    assert out["confidence_in_target"] == pytest.approx(1 - stats.binom.cdf(r, n, 0.05), rel=1e-9)
    assert out["met"] is (out["demonstrated_reliability"] >= 0.95)


def test_one_failure_in_the_45_unit_test():
    out = demonstration_test(finished=True, units=45, failures=1, reliability=0.95, confidence=0.9, mission_time=5000,
                             unit="cycles")
    assert out["met"] is False
    assert out["summary"] == ("45 units tested for 5,000 cycles each, 1 failed: shows R(5,000 cycles) ≥ 91.6% at 90% "
                              "confidence. Confidence in the target of 95%: 66.5%.")
    assert strategy_store.demonstration_headline(out) == "R(5,000 cycles) ≥ 91.6% at 90% confidence"


def test_a_missed_target_says_how_much_more_testing_would_reach_it():
    """With no more failures: the smallest whole test that shows the target at the confidence."""
    out = demonstration_test(finished=True, units=45, failures=1, reliability=0.95, confidence=0.9)
    whole = next(n for n in range(46, 500) if _shown(n, 1, 0.9) >= 0.95)
    assert out["more_needed"] == {"units": whole - 45, "in_all": whole} and whole == 77
    assert demonstration_test(finished=True, units=whole, failures=1, reliability=0.95, confidence=0.9)["met"] is True
    assert "agreed beforehand" in out["assumptions"][-1]
    # An MTBF test runs on to a set time, even one that stopped at its last failure.
    for stopped in (False, True):
        out = demonstration_test(finished=True, method="mtbf", test_time=1945, failures=3, mtbf=500, confidence=0.9,
                                 unit="hours", failure_terminated=stopped)
        assert out["more_needed"]["in_all"] == pytest.approx(500 * stats.chi2.ppf(0.9, 8) / 2, rel=1e-9)
        assert out["more_needed"]["test_time"] == pytest.approx(out["more_needed"]["in_all"] - 1945)
    # Met, or no target: nothing more to run.
    assert "more_needed" not in demonstration_test(finished=True, units=45, failures=0, reliability=0.95, confidence=0.9)
    assert "more_needed" not in demonstration_test(finished=True, units=45, failures=1, confidence=0.9)


def test_a_longer_test_is_read_back_to_one_mission():
    # Each unit ran k missions: its survival is R ** (k ** shape).
    out = demonstration_test(finished=True, units=20, failures=1, confidence=0.9, test_multiple=1.5, shape=2)
    assert out["demonstrated_reliability"] == pytest.approx(_shown(20, 1, 0.9) ** (1 / 1.5**2), rel=1e-9)
    assert out["best_estimate"] == pytest.approx(0.95 ** (1 / 1.5**2))
    assert out["confidence_in_target"] is None and out["met"] is None  # no target given


@pytest.mark.parametrize("r, stopped, df", [(2, False, 6), (0, False, 2), (3, True, 6)])
def test_an_mtbf_test_shows_the_chi_squared_bound(r, stopped, df):
    out = demonstration_test(finished=True, method="mtbf", test_time=1945, failures=r, mtbf=500, confidence=0.9,
                             unit="hours", failure_terminated=stopped)
    assert out["demonstrated_mtbf"] == pytest.approx(2 * 1945 / stats.chi2.ppf(0.9, df), rel=1e-9)
    assert out["best_estimate"] == (1945 / r if r else None)
    assert out["confidence_in_target"] == pytest.approx(stats.chi2.cdf(2 * 1945 / 500, df), rel=1e-9)


@pytest.mark.parametrize("inputs, words", [
    ({"units": 3, "failures": 3}, "All 3 units failed"),
    ({"units": 3, "failures": 4}, "More failures"),
    ({"failures": 0}, "how many units were tested"),
    ({"units": 3, "failures": 1, "test_multiple": 2}, "Weibull shape"),
    ({"method": "mtbf"}, "total test time"),
    ({"method": "mtbf", "test_time": 100, "failure_terminated": True}, "at least 1 failure"),
])
def test_what_it_needs_is_said(inputs, words):
    with pytest.raises(StrategyError, match=words):
        demonstration_test(finished=True, **inputs)


def test_a_plan_is_read_at_a_lower_and_a_higher_shape():
    out = demonstration_test(0.95, 0.9, mission_time=5000, test_multiple=1.5, shape=2)
    low, own, high = out["at_other_shapes"]
    assert [r["shape"] for r in (low, own, high)] == [1.5, 2.0, 2.5]
    assert (low["units"], own["units"], high["units"]) == (25, out["units"], 17)
    assert low["demonstrated"] == pytest.approx(0.10 ** (1 / 20 / 1.5**1.5), rel=1e-9)
    # Solving for the time each unit runs: the time it would need instead.
    timed = demonstration_test(0.95, 0.9, mission_time=5000, units=20, shape=2)["at_other_shapes"]
    assert timed[0]["test_time"] > timed[1]["test_time"] > timed[2]["test_time"]
    # A test one mission long doesn't depend on the shape.
    assert demonstration_test(0.95, 0.9, shape=2)["at_other_shapes"] is None


@pytest.mark.parametrize("body, shown, best", [
    ({"units": 45, "failures": 1, "reliability": 0.95, "confidence": 0.9}, "demonstrated_reliability", True),
    ({"units": 20, "failures": 1, "reliability": 0.95, "confidence": 0.9, "test_multiple": 1.5, "shape": 2},
     "demonstrated_reliability", True),
    ({"method": "mtbf", "test_time": 1945, "failures": 2, "mtbf": 500, "confidence": 0.9, "unit": "hours"},
     "demonstrated_mtbf", True),
    ({"method": "mtbf", "test_time": 1945, "failures": 0, "confidence": 0.9}, "demonstrated_mtbf", False),
])
def test_the_page_and_its_python_download_agree(client, tmp_path, body, shown, best):  # noqa: F811
    api, out = _both(client, tmp_path, "demonstration", {**body, "finished": True})
    close(out["MTBF shown" if body.get("method") else "Reliability shown"]["value"], api[shown])
    if best:
        close(out["Best estimate"]["value"], api["best_estimate"])
    if api["confidence_in_target"] is not None:
        close(out["Confidence in the target"]["value"], api["confidence_in_target"])


def test_a_reading_is_saved_with_what_it_shows(client):  # noqa: F811
    saved = client.post("/api/strategy/analyses", json={
        "name": "Actuators", "kind": "demonstration_test",
        "inputs": {"finished": True, "units": 45, "failures": 1, "reliability": 0.95, "confidence": 0.9}})
    assert saved.status_code == 200, saved.text
    doc = client.get(f"/api/strategy/analyses/{saved.json()['id']}").json()
    assert doc["results"]["finished"] is True and doc["results"]["met"] is False
