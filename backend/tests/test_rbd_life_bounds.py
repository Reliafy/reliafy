"""Bounds on a non-repairable RBD's B-lives, design life and mean life from its
fitted blocks' parameter uncertainty, checked against RePyability's own
``bx_life_uncertainty`` / ``time_to_reliability_uncertainty`` (v0.20).

A drive train: a bearing and a motor fitted (Weibull) to their own lives, and a
coupling from a supplier MTBF of 50,000 hours, in series."""

import numpy as np
import pytest
import surpyval as surv
from repyability import NonRepairableRBD

from backend.services.rbd_analysis import analyze


def _lives():
    """Bearing lives (25, run to 12,000 h) and motor winding lives (18, to 20,000 h)."""
    rng = np.random.default_rng(2026)
    bearing = [9000.0 * rng.weibull(2.2) for _ in range(25)]
    motor = [30000.0 * rng.weibull(1.4) for _ in range(18)]

    def censor(ts, end):
        return np.array([round(min(t, end)) for t in ts], float), np.array([0 if t < end else 1 for t in ts])

    return censor(bearing, 12000.0), censor(motor, 20000.0)


(XB, CB), (XM, CM) = _lives()
BEARING = surv.Weibull.fit(XB, c=CB)
MOTOR = surv.Weibull.fit(XM, c=CM)
MODELS = {"mb": BEARING, "mm": MOTOR}


def _saved(model_id, fit, name):
    alpha, beta = (float(v) for v in fit.params)
    return {
        "source": "saved", "kind": "distribution", "modelId": model_id, "name": name,
        "distribution_id": "weibull", "distribution": "Weibull",
        "params": [{"name": "alpha", "value": alpha}, {"name": "beta", "value": beta}],
    }


COUPLING = {"source": "params", "distribution_id": "exponential",
            "params": [{"name": "failure_rate", "value": 1 / 50000}]}


def _train():
    nodes = [
        {"id": "input", "type": "input", "data": {}},
        {"id": "output", "type": "output", "data": {}},
        {"id": "b", "type": "component", "data": {"label": "Bearing", "model": _saved("mb", BEARING, "Bearing")}},
        {"id": "m", "type": "component", "data": {"label": "Motor", "model": _saved("mm", MOTOR, "Motor")}},
        {"id": "c", "type": "component", "data": {"label": "Coupling", "model": COUPLING}},
    ]
    pairs = [("input", "b"), ("b", "m"), ("m", "c"), ("c", "output")]
    return {"unit": "h", "nodes": nodes, "edges": [{"id": f"{a}-{z}", "source": a, "target": z} for a, z in pairs]}


def _resolve(model_id):
    return {"model": MODELS[model_id]} if model_id in MODELS else None


@pytest.fixture(scope="module")
def result():
    return analyze(_train(), resolve_model=_resolve, target_reliability=0.8,
                   band={"level": 0.9, "b_lives": [10], "times": [2000]})


@pytest.fixture(scope="module")
def package():
    """The same train built directly in RePyability, its B10 drawn by the package."""
    rbd = NonRepairableRBD([("s", "brg"), ("brg", "mot"), ("mot", "cpl"), ("cpl", "t")],
                           {"brg": BEARING, "mot": MOTOR, "cpl": surv.Exponential.from_params([1 / 50000.0])})
    return rbd


def test_the_fits():
    assert BEARING.params == pytest.approx([8745.9, 2.7978], rel=2e-3)
    assert MOTOR.params == pytest.approx([29454.7, 1.7055], rel=2e-3)


def test_the_b10_and_its_one_sided_lower_bound(result, package):
    # The point B10 solves R_bearing R_motor R_coupling = 0.9 exactly.
    assert result["blife"]["b10"] == pytest.approx(2657.2, abs=3)
    b10 = result["band"]["blife"]["b10"]
    assert b10["bound_side"] == "lower"
    # The 90% one-sided lower bound: the draws' 10th percentile (about 1,891 h with 4,000 draws).
    assert b10["bound"] == pytest.approx(1891, abs=100)
    assert b10["lower"] < b10["bound"] < result["blife"]["b10"] < b10["upper"]
    # RePyability's own bx_life_uncertainty on the same train agrees (different draws: 4%).
    pkg = package.bx_life_uncertainty(10, n_draws=4000, seed=1)
    assert b10["bound"] == pytest.approx(float(np.percentile(pkg.samples, 10)), rel=0.04)
    # The B10 row asked for in targets is the same figure from the same draws.
    row = result["band"]["targets"]["b_lives"][0]
    assert row["fraction"] == 0.1 and row["bound"] == pytest.approx(b10["bound"])


def test_the_design_life_bound_matches_time_to_reliability_uncertainty(result, package):
    dl = result["design_life"]
    assert dl["time"] == pytest.approx(float(np.ravel(package.time_to_reliability(0.8))[0]), rel=1e-3)
    pkg = package.time_to_reliability_uncertainty(0.8, n_draws=4000, seed=1)
    assert result["band"]["design_life"]["bound"] == pytest.approx(float(np.percentile(pkg.samples, 10)), rel=0.04)


def test_the_mean_life_bound(result):
    mttf = result["band"]["mttf"]
    assert mttf["bound_side"] == "lower"
    assert mttf["lower"] < mttf["bound"] < result["mttf"] < mttf["upper"]


def test_reliability_at_a_time_gets_its_one_sided_lower_bound(result, package):
    row = result["band"]["targets"]["reliability"][0]
    assert row["t"] == 2000.0
    assert row["value"] == pytest.approx(0.93585, abs=1e-4)
    # The 90% one-sided lower bound (the 10th percentile of the draws), about 0.892.
    assert row["bound"] == pytest.approx(0.8922, abs=0.01)
    assert row["bound_side"] == "lower"
    assert row["lower"] < row["bound"] < row["value"] < row["upper"]
    pkg = package.sf_uncertainty(2000.0, n_draws=4000, seed=1)
    assert row["bound"] == pytest.approx(float(np.ravel(pkg.percentile(10))[0]), abs=0.01)


def test_the_reliability_curve_carries_its_one_sided_lower_bound(result):
    """The R(t) answer the Calculator states (Evaluate at t) takes the one-sided lower bound along the
    curve, ``sf_bound``: the draws' 10th percentile, the 80% two-sided band's lower end; the band drawn
    stays 90% two-sided."""
    band = result["band"]
    assert band["sf_bound_side"] == "lower"
    bound, lo, hi = (np.asarray(band[k], dtype=float) for k in ("sf_bound", "sf_lower", "sf_upper"))
    sf = np.asarray(result["system"]["sf"], dtype=float)
    assert bound.shape == sf.shape
    # Above the old two-sided 90% lower end (a 95% one-sided bound), below the point value.
    assert np.all(lo <= bound + 1e-12) and np.all(bound <= sf + 1e-9) and np.all(sf <= hi + 1e-9)
    # The same draws' target row at 2,000 h agrees with the curve read there (the grid is fine).
    row = band["targets"]["reliability"][0]
    assert float(np.interp(2000.0, result["time"], bound)) == pytest.approx(row["bound"], abs=3e-3)
    # One-sided 90% = the two-sided 80% band's lower end (the same seed, so the same draws).
    eighty = analyze(_train(), resolve_model=_resolve, band={"level": 0.8})["band"]
    assert np.asarray(eighty["sf_lower"], dtype=float) == pytest.approx(bound, abs=1e-12)
    # And a real move: at 2,000 h the stated bound is above the old two-sided lower end.
    assert float(np.interp(2000.0, result["time"], bound)) > float(np.interp(2000.0, result["time"], lo)) + 1e-3


def test_mcp_reliability_at_reads_the_one_sided_bound(result):
    from backend.mcp_server import _reliability_summary

    res = {**result, "at": {"t": [2000.0], "sf": [result["band"]["targets"]["reliability"][0]["value"]]}}
    row = _reliability_summary(res, _train(), [2000.0])["reliability_at"][0]
    assert row["lower_bound"] == pytest.approx(float(np.interp(2000.0, result["time"], result["band"]["sf_bound"])))
    assert row["lower_bound"] < row["reliability"]
