"""Tests for the Strategy decision tools (optimal replacement, compare-two, failure finding)."""

import math

import numpy as np
import pytest

from backend.services import strategy as st
from backend.services.strategy import StrategyError


def test_optimal_replacement_beneficial_for_wearout():
    params = [{"name": "alpha", "value": 10000}, {"name": "beta", "value": 6}]
    res = st.optimal_replacement("weibull", params, 30, 5000, unit="Hours")
    assert res["beneficial"] is True
    assert res["optimal_time"] == pytest.approx(3263, rel=5e-2)
    assert res["optimal_cost_rate"] < res["run_to_failure_cost_rate"]
    assert 0 < res["savings"] < 1


def test_optimal_replacement_run_to_failure_for_exponential():
    params = [{"name": "failure_rate", "value": 0.01}]
    res = st.optimal_replacement("exponential", params, 30, 5000)
    # Memoryless -> preventive replacement gives no benefit.
    assert res["beneficial"] is False
    assert res["optimal_time"] is None


def test_optimal_replacement_validates_costs():
    params = [{"name": "alpha", "value": 100}, {"name": "beta", "value": 2}]
    with pytest.raises(StrategyError):
        st.optimal_replacement("weibull", params, 5000, 30)  # cp >= cu


def _weibull_rate(alpha, beta, cp, cu, age):
    """The long-run cost rate at a replacement age by its definition: (cp R + cu F) / the mean time in service."""
    from scipy.integrate import quad

    def rel(t):
        return math.exp(-((t / alpha) ** beta))

    return (cp * rel(age) + cu * (1 - rel(age))) / quad(rel, 0, age)[0]


@pytest.mark.parametrize("alpha, beta, cp, cu, now, best_age, best, rate, above", [
    (1370.5, 1.86, 300, 2400, 1000, 530, 1.26, 1.434, 0.14),
    (11.54, 3.149, 350, 2600, 6, 5.03, 102.9, 106.4, 0.034),
    (11.54, 3.149, 350, 2600, 5, 5.03, 102.9, 102.9, 0.0),
])
def test_the_interval_in_use_now_is_priced_beside_the_optimum(alpha, beta, cp, cu, now, best_age, best, rate, above):
    params = [{"name": "alpha", "value": alpha}, {"name": "beta", "value": beta}]
    res = st.optimal_replacement("weibull", params, cp, cu, unit="hours", current_interval=now)
    assert res["optimal_time"] == pytest.approx(best_age, rel=0.01)
    assert res["optimal_cost_rate"] == pytest.approx(best, rel=0.005)
    got = res["current"]
    assert (got["interval"], got["minimum"]) == (now, "optimum")
    assert got["cost_rate"] == pytest.approx(rate, rel=0.001)
    assert got["cost_rate"] == pytest.approx(_weibull_rate(alpha, beta, cp, cu, now), rel=1e-6)
    assert got["above_minimum"] == pytest.approx(above, abs=0.005)
    assert "cost_per_year" not in got


def test_without_an_interval_now_every_number_is_as_before():
    params = [{"name": "alpha", "value": 1370.5}, {"name": "beta", "value": 1.86}]
    plain = st.optimal_replacement("weibull", params, 300, 2400, unit="hours", use_per_year=6000)
    assert "current" not in plain
    for blank in (None, ""):
        assert st.optimal_replacement("weibull", params, 300, 2400, unit="hours", use_per_year=6000,
                                      current_interval=blank) == plain
    # One inside the curve adds its own figures and changes nothing else.
    inside = st.optimal_replacement("weibull", params, 300, 2400, unit="hours", use_per_year=6000, current_interval=1000)
    current = inside.pop("current")
    assert inside == plain
    assert current["cost_per_year"] == pytest.approx(current["cost_rate"] * 6000)
    # One past the end of the curve is reached by it.
    far = st.optimal_replacement("weibull", params, 300, 2400, unit="hours", current_interval=9000)
    assert far["curve"]["t"][-1] > 9000 and far["optimal_time"] == plain["optimal_time"]
    assert far["current"]["cost_rate"] == pytest.approx(plain["run_to_failure_cost_rate"], rel=1e-3)


def test_the_interval_now_is_set_against_run_to_failure_where_no_age_pays():
    params = [{"name": "failure_rate", "value": 0.01}]
    got = st.optimal_replacement("exponential", params, 30, 5000, current_interval=50)["current"]
    # Memoryless: replacing at 50 costs run to failure's 50 a unit of time, plus the planned replacements.
    survive = math.exp(-0.5)
    by_hand = (30 * survive + 5000 * (1 - survive)) / ((1 - survive) / 0.01)
    assert got["minimum"] == "run_to_failure"
    assert got["cost_rate"] == pytest.approx(by_hand, rel=1e-6)
    assert got["above_minimum"] == pytest.approx(by_hand / 50 - 1, rel=1e-6)
    # Some units never fail: run to failure's long-run rate is 0, so there is no percentage of it.
    never = st.optimal_replacement("weibull", [{"name": "alpha", "value": 100}, {"name": "beta", "value": 2}], 30, 500,
                                   extras={"p": 0.5}, current_interval=80)["current"]
    assert never["above_minimum"] is None and never["cost_rate"] > 0


@pytest.mark.parametrize("bad", [0, -5, "soon", float("inf")])
def test_the_interval_now_must_be_a_number_above_zero(bad):
    params = [{"name": "alpha", "value": 100}, {"name": "beta", "value": 2}]
    with pytest.raises(StrategyError, match="The interval now must be"):
        st.optimal_replacement("weibull", params, 30, 500, current_interval=bad)


def test_compare_two_dominance_and_metrics():
    a = {
        "label": "Conveyor A",
        "kind": "parametric",
        "distribution_id": "weibull",
        "params": [{"name": "alpha", "value": 80}, {"name": "beta", "value": 2.0}],
    }
    b = {
        "label": "Conveyor B",
        "kind": "parametric",
        "distribution_id": "weibull",
        "params": [{"name": "alpha", "value": 160}, {"name": "beta", "value": 2.0}],
    }
    res = st.compare_two(a, b, unit="Hours")
    assert res["verdict"]["more_reliable"] == "b"
    assert len(res["a"]["sf"]) == len(res["time"])
    assert res["b"]["metrics"]["median"] > res["a"]["metrics"]["median"]
    # Labelled numbers only: each side named once with its median, no verdict.
    text = res["verdict"]["text"]
    assert text == "Median life: Conveyor A 66.6 vs Conveyor B 133 hours.", text
    # A comparison saved with the older, longer wording reads the new way in lists.
    old = {**res, "verdict": {**res["verdict"], "text": "long old text"}}
    assert st.compare_headline(old) == text


def test_compare_two_parametric_vs_nonparametric():
    from surpyval import Weibull

    a = {
        "label": "Spec sheet",
        "kind": "parametric",
        "distribution_id": "weibull",
        "params": [{"name": "alpha", "value": 100}, {"name": "beta", "value": 2.0}],
    }
    data = np.abs(Weibull.random(200, 130, 2.0))
    b = {"label": "Field data", "kind": "nonparametric", "x": data.tolist()}
    res = st.compare_two(a, b)
    assert res["b"]["kind"] == "nonparametric"
    assert res["b"]["metrics"]["mttf_restricted"] is True
    assert res["verdict"]["more_reliable"] in {"a", "b", "mixed", "tie"}


def test_compare_two_difference_test_significant():
    from surpyval import Weibull

    a = {"label": "A", "kind": "nonparametric",
         "x": np.abs(Weibull.random(120, 100, 2.0)).tolist()}
    b = {"label": "B", "kind": "nonparametric",
         "x": np.abs(Weibull.random(120, 180, 2.0)).tolist()}
    tests = st.compare_two(a, b)["tests"]
    assert tests["available"] is True
    ids = {r["id"] for r in tests["results"]}
    assert {"log-rank", "gehan", "tarone-ware"} <= ids
    assert tests["significant"] is True  # alpha=180 vs 100 differ strongly


def test_compare_two_significance_on_few_failures_says_so():
    """A p-value under 0.05 resting on 3 failures says so plainly, with no verdict wording."""
    a = {"label": "Old seal", "kind": "nonparametric",
         "x": [100.0 * i for i in range(1, 14)] + [1500.0] * 11, "c": [0] * 13 + [1] * 11}
    b = {"label": "New seal", "kind": "nonparametric",
         "x": [400.0, 900.0, 1400.0] + [1500.0] * 15, "c": [0] * 3 + [1] * 15}
    tests = st.compare_two(a, b)["tests"]
    assert tests["significant"] is True
    assert tests["failures"] == {"a": 13, "b": 3}
    assert tests["caveat"] == "This is based on 3 failures in New seal: one more or fewer could change this."
    assert tests["caveat"] in tests["summary"]
    assert "unlikely to be due to chance" not in tests["summary"]
    # Plenty of failures on both sides: no caveat.
    many = st.compare_two({**a, "x": a["x"], "c": [0] * 24}, {**b, "c": [0] * 18})["tests"]
    assert many["caveat"] is None


def test_compare_two_difference_test_unavailable_for_parametric():
    a = {"label": "A", "kind": "parametric", "distribution_id": "weibull",
         "params": [{"name": "alpha", "value": 100}, {"name": "beta", "value": 2}]}
    b = {"label": "B", "kind": "nonparametric", "x": [10.0, 20.0, 30.0, 40.0]}
    tests = st.compare_two(a, b)["tests"]
    assert tests["available"] is False
    assert "raw data" in tests["reason"]


# ---- Failure finding + saved analyses (RCM prerequisites) --------------------

def test_failure_finding_math_and_validation():
    import pytest as _pytest

    from backend.services.strategy import StrategyError, failure_finding

    r = failure_finding("exponential", [{"name": "failure_rate", "value": 0.001}], 0.99, "hours")
    # Exact for a constant rate: 1 - (1 - exp(-λT)) / (λT) = 0.01; the shortcut 2(1 - A)MTTF gives 20.
    lam, t = 0.001, r["interval"]
    assert 1 - (1 - math.exp(-lam * t)) / (lam * t) == pytest.approx(0.01, rel=1e-9)
    assert t == pytest.approx(20.13, abs=0.01) and r["shortcut_interval"] == pytest.approx(20.0)
    assert r["mttf"] == 1000.0

    with _pytest.raises(StrategyError):
        failure_finding("exponential", [{"name": "failure_rate", "value": 0.001}], 1.5)
    with _pytest.raises(StrategyError):
        failure_finding("exponential", [{"name": "failure_rate", "value": 0.001}], 0)


def test_saved_analyses_roundtrip_and_isolation(monkeypatch):
    import mongomock

    from backend import db as db_module
    from backend.services import strategy_store
    from backend.services.strategy import StrategyError

    session = mongomock.MongoClient()["reliafy_test"]
    monkeypatch.setattr(db_module, "_db", session)
    monkeypatch.setattr(db_module, "_simulated", True)

    inputs = {
        "distribution_id": "weibull",
        "params": [{"name": "alpha", "value": 1000.0}, {"name": "beta", "value": 2.5}],
        "planned_cost": 100.0,
        "unplanned_cost": 1000.0,
        "unit": "hours",
    }
    doc = strategy_store.save_analysis(session, "Bearing plan", "optimal_replacement", inputs, "user-a")
    # Results were computed server-side, never taken from the client.
    assert doc.results["beneficial"] is True
    assert doc.results["optimal_time"] > 0

    docs = strategy_store.list_analyses(session, "user-a")
    assert [d.id for d in docs] == [doc.id]
    assert strategy_store.list_analyses(session, "user-b") == []
    assert strategy_store.get_analysis(session, doc.id, "user-b") is None

    import pytest as _pytest
    with _pytest.raises(strategy_store.AnalysisNotFound):
        strategy_store.rename_analysis(session, doc.id, "hijack", "user-b")
    with _pytest.raises(StrategyError):
        strategy_store.save_analysis(session, "x", "bogus_kind", {}, "user-a")

    ffi = strategy_store.save_analysis(
        session, "Relief valve check", "failure_finding",
        {"distribution_id": "exponential", "params": [{"name": "failure_rate", "value": 1 / 8760}],
         "target_availability": 0.99, "unit": "hours"},
        "user-a",
    )
    assert abs(ffi.results["interval"] - 176.4) < 0.1  # exact; 2(1 - A)MTTF would say 175.2
    assert strategy_store.headline(ffi) == "Check interval: 176 hours"


def test_failure_finding_without_an_interval_is_headed_as_the_menu_names_it():
    """A saved failure-finding analysis with no interval reads "Failure
    finding", the menu's word, not "Failure-finding interval"."""
    from types import SimpleNamespace

    from backend.services import strategy_store

    doc = SimpleNamespace(kind="failure_finding", results={"interval": None, "unit": "hours"})
    assert strategy_store.headline(doc) == "Failure finding"


def test_compute_and_saved_analyses_keep_the_models_extras():
    """The calculators' extras (offset, LFP fraction, zero inflation) are
    used when computing and saving, so a saved analysis matches what the
    calculator showed."""
    import mongomock

    from backend.services import strategy_store

    weib = [{"name": "alpha", "value": 1000.0}, {"name": "beta", "value": 3.0}]
    inputs = {"distribution_id": "weibull", "params": weib, "planned_cost": 100, "unplanned_cost": 1000,
              "extras": {"p": 0.6}}
    shown = st.optimal_replacement("weibull", weib, 100, 1000, extras={"p": 0.6})
    assert shown["beneficial"] is False
    assert strategy_store.compute("optimal_replacement", inputs)["beneficial"] is False
    db = mongomock.MongoClient()["t"]
    saved = strategy_store.save_analysis(db, "LFP pumps", "optimal_replacement", inputs, "user-a")
    assert saved.results["beneficial"] is False and saved.results["recommendation"] == shown["recommendation"]
    # SurPyval 0.23's name for the LFP fraction is read the same way.
    lfp_p = strategy_store.compute("optimal_replacement", {**inputs, "extras": {"lfp_p": 0.6}})
    assert lfp_p["recommendation"] == shown["recommendation"]

    rate = [{"name": "failure_rate", "value": 1e-3}]
    ff = strategy_store.compute("failure_finding", {
        "distribution_id": "exponential", "params": rate, "target_availability": 0.99,
        "extras": {"gamma": 500.0}})
    assert ff["interval"] == pytest.approx(
        st.failure_finding("exponential", rate, 0.99, extras={"gamma": 500.0})["interval"])
    assert ff["interval"] > st.failure_finding("exponential", rate, 0.99)["interval"]


# --- optimal replacement: the range, the reasons and the cost checks ----------

_PUMP = [
    {"name": "alpha", "value": 32.66, "se": 4.2, "ci": [25.32, 42.13]},
    {"name": "beta", "value": 1.819, "se": 0.37, "ci": [1.215, 2.721]},
]


def test_optimal_replacement_range_comes_from_the_parameter_bounds():
    res = st.optimal_replacement("weibull", _PUMP, 1000, 8000, unit="Months")
    rng = res["optimal_time_range"]
    assert rng["level"] == 0.90 and rng["always_beneficial"] is True
    assert [(c["param"], c["bound"]) for c in rng["cases"]] == [
        ("alpha", "lower"), ("alpha", "upper"), ("beta", "lower"), ("beta", "upper"),
    ]
    assert rng["lower"] < res["optimal_time"] < rng["upper"]
    # Each end is the same calculation run on the moved parameter.
    moved = [{"name": "alpha", "value": 25.32}, {"name": "beta", "value": 1.819}]
    assert rng["cases"][0]["optimal_time"] == pytest.approx(
        st.optimal_replacement("weibull", moved, 1000, 8000)["optimal_time"]
    )
    note = res["optimal_time_range_note"]
    assert "months" in note and "not a confidence interval" in note


def test_optimal_replacement_has_no_range_without_bounds():
    plain = [{"name": "alpha", "value": 32.66}, {"name": "beta", "value": 1.819}]
    entered = [{**p, "se": None, "ci": None} for p in plain]
    for params in (plain, entered):
        res = st.optimal_replacement("weibull", params, 1000, 8000)
        assert res["beneficial"] is True
        assert res["optimal_time_range"] is None
        assert "without confidence bounds" in res["optimal_time_range_note"]


def test_optimal_replacement_range_says_when_a_bound_stops_paying():
    params = [_PUMP[0], {"name": "beta", "value": 1.819, "ci": [0.9, 3.6]}]
    res = st.optimal_replacement("weibull", params, 1000, 8000)
    assert res["beneficial"] is True
    assert res["optimal_time_range"]["always_beneficial"] is False
    assert "beta at its lower bound (0.9)" in res["optimal_time_range_note"]
    # Labelled values, no verdict on them (no-verdicts rule).
    assert "Minimum cost rate with beta at its lower bound (0.9): run to failure." in res["optimal_time_range_note"]
    assert "stops paying" not in res["optimal_time_range_note"] and "not certain" not in res["optimal_time_range_note"]


@pytest.mark.parametrize("dist, params, reason, words", [
    ("exponential", [{"name": "failure_rate", "value": 0.001}], "constant_failure_rate", "Failure rate: constant"),
    ("weibull", [{"name": "alpha", "value": 30}, {"name": "beta", "value": 0.8}], "no_wear_out", "falls with age"),
    ("weibull", [{"name": "alpha", "value": 30}, {"name": "beta", "value": 1.0}], "no_wear_out", "failure rate is constant"),
])
def test_optimal_replacement_says_why_no_age_pays(dist, params, reason, words):
    res = st.optimal_replacement(dist, params, 1000, 8000)
    assert res["beneficial"] is False and res["optimal_time"] is None
    assert res["reason"] == reason
    assert res["recommendation"].startswith("Optimal replacement age: none")
    assert words in res["recommendation"]


def test_optimal_replacement_reason_is_none_when_it_pays():
    assert st.optimal_replacement("weibull", _PUMP, 1000, 8000)["reason"] is None


@pytest.mark.parametrize("cp, cu, words", [
    (-5, 8000, "can't be negative"),
    (0, 8000, "planned cost above 0"),
    (8000, 8000, "must be higher than the planned cost"),
    (9000, 8000, "must be higher than the planned cost"),
])
def test_optimal_replacement_cost_messages_say_what_to_do(cp, cu, words):
    with pytest.raises(StrategyError, match=words):
        st.optimal_replacement("weibull", _PUMP, cp, cu)


def test_optimal_replacement_answers_in_the_models_own_unit():
    """12 Nov review: a bearing model fitted in days (Weibull α 581, β 5.94)
    with costs 1,050 / 9,000 replaces at about 316 days, and says days, not
    hours. With no unit the sentence carries no unit word (never a default)."""
    params = [{"name": "alpha", "value": 581.0}, {"name": "beta", "value": 5.94}]
    res = st.optimal_replacement("weibull", params, 1050, 9000, unit="Days")
    assert res["optimal_time"] == pytest.approx(316, abs=1)
    assert res["unit"] == "Days"
    assert "about 316 days" in res["recommendation"]
    assert "hours" not in res["recommendation"]
    bare = st.optimal_replacement("weibull", params, 1050, 9000)
    assert "about 316." in bare["recommendation"] and "hour" not in bare["recommendation"]


def test_failure_finding_says_when_a_rate_looks_like_an_mtbf():
    """An MTBF of 50,000 h typed as the rate λ gives a mean life of 0.00002 h: said in plain figures,
    with the rate it likely means; a plausible rate gives no such warning."""
    from backend.services.strategy import failure_finding

    r = failure_finding("exponential", [{"name": "failure_rate", "value": 50000}], 0.99, "hours")
    assert r["mttf"] == pytest.approx(2e-5)
    assert r["warnings"][0] == ("The mean life is 0.00002 hours, under one hour. If 50,000 is an MTBF, the failure "
                                "rate is 1 ÷ MTBF = 0.00002 per hour; enter that, or enter the MTBF as the mean life.")
    assert "e-" not in r["note"]
    ok = failure_finding("exponential", [{"name": "failure_rate", "value": 0.00002}], 0.99, "hours")
    assert ok["warnings"] == [] and ok["mttf"] == pytest.approx(50000)


def test_compare_two_raw_data_mttf_is_the_restricted_mean_from_zero_over_a_common_window():
    # Hand check. A: failures at 10, 20, 30 and a suspension at 40 (4 at risk).
    # KM: R = 1 on [0,10), 3/4 on [10,20), 2/4 on [20,30), 1/4 on [30,40].
    # B: failures at 5 and 50 (2 at risk): R = 1 on [0,5), 1/2 on [5,50).
    # Common window = the shorter record's last time = 40.
    # A's area 0→40: 10·1 + 10·0.75 + 10·0.5 + 10·0.25 = 25 (the old trapezoid from the
    # first failure gave 0.5·10·(0.75+0.5) + … = 10·(0.75+0.5)/2 + 10·(0.5+0.25)/2 + 10·0.25 = 12.5).
    # B's area 0→40: 5·1 + 35·0.5 = 22.5.
    a = {"label": "A", "kind": "nonparametric", "x": [10, 20, 30, 40], "c": [0, 0, 0, 1]}
    b = {"label": "B", "kind": "nonparametric", "x": [5, 50], "c": [0, 0]}
    res = st.compare_two(a, b)
    assert res["a"]["metrics"]["mttf"] == pytest.approx(25.0)
    assert res["b"]["metrics"]["mttf"] == pytest.approx(22.5)
    assert res["a"]["metrics"]["mttf_tau"] == res["b"]["metrics"]["mttf_tau"] == 40.0
    # B-lives off the step curve, not a line through a 200-point grid: A's R first
    # reaches ≤ 0.9 at 10 and ≤ 0.5 at 20.
    assert res["a"]["metrics"]["b10"] == pytest.approx(10.0)
    assert res["a"]["metrics"]["median"] == pytest.approx(20.0)


def test_compare_two_with_suspensions_reads_the_step_curve():
    # Suspensions between failures: the KM step B10 and restricted mean to the common window.
    north_x = [1692, 1060, 4888, 2813, 1146]
    north_c = [1, 0, 0, 1, 1]
    a = {"label": "N", "kind": "nonparametric", "x": north_x, "c": north_c}
    b = {"label": "S", "kind": "nonparametric", "x": [500, 1500, 2500], "c": [0, 0, 0]}
    res = st.compare_two(a, b)
    # North: failures 1,060 (5 at risk → 0.8) and 4,888 (1 at risk → 0); last time 4,888.
    # South last time 2,500 → window 2,500. North's area: 1,060·1 + (2,500−1,060)·0.8 = 2,212.
    assert res["a"]["metrics"]["mttf"] == pytest.approx(2212.0)
    assert res["a"]["metrics"]["b10"] == pytest.approx(1060.0)


def test_compare_two_crossing_is_exact_for_two_parametric_models():
    # Two Weibulls cross where (t/80)^1 = (t/100)^3 → t = 100^1.5 / 80^0.5 = 111.80…
    a = {"label": "A", "distribution_id": "weibull",
         "params": [{"name": "alpha", "value": 80}, {"name": "beta", "value": 1.0}]}
    b = {"label": "B", "distribution_id": "weibull",
         "params": [{"name": "alpha", "value": 100}, {"name": "beta", "value": 3.0}]}
    res = st.compare_two(a, b)
    assert res["verdict"]["more_reliable"] == "mixed"
    assert res["verdict"]["crossover_time"] == pytest.approx(100 ** 1.5 / 80 ** 0.5, rel=1e-6)


def test_compare_two_saved_side_takes_the_saved_models_own_values():
    # A saved Bayesian model's B10 is the posterior median of B10, not the B10 of the
    # posterior-median parameters; its mean is the posterior mean life. The saved values win.
    a = {"label": "Bayes", "distribution_id": "weibull",
         "params": [{"name": "alpha", "value": 30000}, {"name": "beta", "value": 2.0}]}
    b = {"label": "Other", "distribution_id": "weibull",
         "params": [{"name": "alpha", "value": 20000}, {"name": "beta", "value": 2.0}]}
    res = st.compare_two(a, b)
    out = st.with_life_bounds(res, {"a": {"b10": 7650, "median": 20000, "mttf": 24000, "credible": True,
                                          "values": {"b10": 10100, "median": 25100, "mttf": 27600}}})
    assert out["a"]["metrics"]["b10"] == 10100 and out["a"]["metrics"]["mttf"] == 27600
    assert out["a"]["lower"]["mttf"] == 24000 and out["a"]["credible"] is True
    assert "B10 credible bound (90% one-sided): 7,650" in out["b10_reading"]


@pytest.fixture
def client(monkeypatch):
    import mongomock
    from fastapi.testclient import TestClient

    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    monkeypatch.setattr(db, "_db", mongomock.MongoClient()["reliafy_test"])
    monkeypatch.setattr(db, "_simulated", True)
    app.dependency_overrides[get_current_user] = lambda: {"uid": "user-cmp", "email": "a@x.com", "name": "A"}
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def test_compare_two_route_reads_a_saved_models_values_and_bounds(client):
    import io

    import pandas as pd

    rng = np.random.default_rng(9)
    csv = io.BytesIO(pd.DataFrame({"t": rng.weibull(2.0, 15) * 800}).to_csv(index=False).encode())
    r = client.post("/api/models", data={"name": "Seal fit", "distribution": "weibull", "x": "t", "unit": "hours"},
                    files={"file": ("d.csv", csv, "text/csv")})
    assert r.status_code == 200, r.text
    body = r.json()
    side = {"label": "Seal", "model_id": body["id"], "distribution_id": body["results"]["distribution_id"],
            "params": body["results"]["params"], "unit": "hours"}
    other = {"label": "Spec", "distribution_id": "weibull",
             "params": [{"name": "alpha", "value": 900}, {"name": "beta", "value": 2.0}]}
    life = client.post(f"/api/models/{body['id']}/life", json={"confidence": 0.9}).json()
    out = client.post("/api/strategy/compare-two", json={"a": side, "b": other, "unit": "hours"}).json()
    b10 = next(b for b in life["b_lives"] if b["label"] == "B10")
    assert out["a"]["metrics"]["b10"] == pytest.approx(b10["value"])
    assert out["a"]["lower"]["b10"] == pytest.approx(b10["lower"])
    assert out["a"]["lower"]["mttf"] == pytest.approx(life["mttf"]["lower"])
