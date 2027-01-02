"""Every optional block of the main results is there for a reference input.

A result goes out without a part it can't work out (a band, a test, an
importance measure) rather than fail whole, and the handler that does that is
logged (backend/optional.py), not raised. So a package change or a bug that
makes a part vanish wouldn't fail a fit: these tests would. Each uses data on
which every part can be worked out, and checks that each part is present and
holds numbers."""

import math

import pandas as pd
import pytest

from backend.fitting import fit
from backend.services import fault_trees as F
from backend.services import rbd_analysis as ra
from backend.tests.test_rbd_costs import _exp, _node, _series, _w


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


# ---- a life fit -------------------------------------------------------------------------

@pytest.fixture(scope="module")
def weibull_fit():
    df = pd.DataFrame({"x": [120, 340, 510, 700, 980, 1200, 1500, 1800, 2100, 2500],
                       "c": [0, 0, 1, 0, 0, 1, 0, 0, 0, 1]})
    return fit("weibull", df, {"x": "x", "c": "c"}, unit="hours")


def test_a_fit_has_every_parameter_interval(weibull_fit):
    for p in weibull_fit["params"]:
        assert _number(p["se"]) and len(p["ci"]) == 2 and p["ci"][0] < p["value"] < p["ci"][1], p["name"]


def test_a_fit_has_its_b_lives_and_mean_life_with_lower_bounds(weibull_fit):
    life = weibull_fit["life"]
    assert life["confidence"] == 0.9 and life["bound"] == "lower"
    assert [b["label"] for b in life["b_lives"]] == ["B1", "B5", "B10", "B50"]
    for b in life["b_lives"]:
        assert _number(b["lower"]) and b["lower"] < b["value"], b["label"]
    assert _number(life["mttf"]["lower"]) and life["mttf"]["lower"] < life["mttf"]["value"]


def test_a_fit_has_its_plot_band_and_curves(weibull_fit):
    band = weibull_fit["plot"]["bounds"]
    assert band["level"] == 0.9 and len(band["lower"]) == len(band["upper"]) == len(band["x"]) > 0
    assert all(_number(v) for v in band["lower"] + band["upper"])
    assert {"sf", "ff", "hf", "Hf", "df"} <= set(weibull_fit["functions"]["curves"])


def test_a_fit_has_its_fit_statistics_test_and_trend(weibull_fit):
    assert {g["id"] for g in weibull_fit["gof"]} >= {"log_likelihood", "aic", "aic_c", "bic"}
    assert all(_number(g["value"]) for g in weibull_fit["gof"])
    assert _number(weibull_fit["gof_test"]["statistic"])
    assert len(weibull_fit["randomness"]["beta_ci"]) == 2 and all(_number(v) for v in weibull_fit["randomness"]["beta_ci"])


# ---- an RBD's reliability ----------------------------------------------------------------

@pytest.fixture(scope="module")
def rbd_result():
    graph = _series(_node("pump", model=_w(1000, 2)), _node("valve", model=_exp(1e-4)))
    return ra.analyze({**graph, "repairable": False})


def test_an_rbd_has_its_curves_lives_and_structure(rbd_result):
    assert len(rbd_result["system"]["sf"]) == len(rbd_result["time"]) > 0
    assert _number(rbd_result["mttf"]) and _number(rbd_result["blife"]["b10"]) and _number(rbd_result["blife"]["b50"])
    s = rbd_result["structure"]
    assert s["n_min_cut_sets"] == 2 and s["n_min_path_sets"] == 1 and s["cut_sets_complete"] is True


def test_an_rbd_has_every_importance_measure_for_every_block(rbd_result):
    imp = rbd_result["importance"]
    assert _number(imp["time"]) and _number(imp["reliability"])
    for measure in ("birnbaum", "risk_achievement_worth", "risk_reduction_worth", "criticality",
                    "improvement_potential", "fussell_vesely", "structural"):
        assert set(imp[measure]) == {"pump", "valve"}, measure
        assert all(_number(v) for v in imp[measure].values()), measure


# ---- a fault tree's importance -----------------------------------------------------------

def test_a_fault_tree_has_every_importance_measure_for_every_event():
    tree = F.normalize_tree({"unit": "hours", "top": "top", "nodes": [
        {"id": "top", "type": "gate", "gate": "or", "inputs": ["a", "b"], "label": "top"},
        {"id": "a", "type": "event", "label": "A", "model": {
            "distribution_id": "weibull", "params": [{"name": "alpha", "value": 900}, {"name": "beta", "value": 1.5}]}},
        {"id": "b", "type": "event", "label": "B", "model": {
            "distribution_id": "exponential", "params": [{"name": "failure_rate", "value": 1e-4}]}}]})
    r = F.analyse(tree, t=100.0)
    assert _number(r["top_event_probability"]) and r["cut_sets"]["count"] == 2 and r["cut_sets"]["complete"]
    assert len(r["curve"]["t"]) == len(r["curve"]["probability"]) > 0
    assert {e["label"] for e in r["events"]} == {"A", "B"}
    for e in r["events"]:
        for measure in ("birnbaum", "criticality", "risk_achievement_worth", "risk_reduction_worth", "fussell_vesely"):
            assert _number(e["importance"].get(measure)), (e["label"], measure)
