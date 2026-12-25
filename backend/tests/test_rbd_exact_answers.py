"""The RBD Calculator's answers are exact: the time asked about is always on
the curve (even past the automatic axis), and the B-lives are solved exactly,
so B10 and the design life at R = 90% are the same number."""

import math

import numpy as np
import pytest

from backend.services.rbd_analysis import analyze
from backend.tests.test_rbd_analysis import _component, _edge, _io_nodes

MTTF = 5000.0


def _one_block(dist="exponential", params=(("failure_rate", 1 / MTTF),)):
    return {
        "unit": "hours",
        "nodes": _io_nodes() + [_component("c1", "Pump", dist, list(params))],
        "edges": [_edge("input", "c1"), _edge("c1", "output")],
    }


def _at(result, t):
    grid = np.asarray(result["time"])
    hits = np.nonzero(np.isclose(grid, t, rtol=0, atol=1e-9))[0]
    assert hits.size == 1, "the asked time isn't a point on the curve"
    return result["system"]["sf"][int(hits[0])]


def test_a_time_past_the_automatic_axis_is_on_the_curve():
    auto_end = analyze(_one_block())["time"][-1]
    t = auto_end * 3
    res = analyze(_one_block(), evaluate_at=t)
    assert res["time"][-1] >= t
    assert _at(res, t) == pytest.approx(math.exp(-t / MTTF), rel=1e-9)
    assert res["importance"]["time"] == t


def test_the_asked_time_is_on_the_curve_inside_the_axis_too():
    res = analyze(_one_block(), evaluate_at=1234.5)
    assert _at(res, 1234.5) == pytest.approx(math.exp(-1234.5 / MTTF), rel=1e-9)
    assert res["time"] == sorted(res["time"])


def test_a_time_past_a_typed_axis_end_is_still_answered():
    res = analyze(_one_block(), t_max=1000.0, evaluate_at=3000.0)
    assert _at(res, 3000.0) == pytest.approx(math.exp(-3000.0 / MTTF), rel=1e-9)


def test_b10_is_exact_and_equals_the_design_life():
    res = analyze(_one_block(), target_reliability=0.9)
    exact = -MTTF * math.log(0.9)  # 526.80
    assert round(exact, 2) == 526.80
    assert res["blife"]["b10"] == pytest.approx(exact, rel=1e-9)
    assert res["design_life"]["time"] == pytest.approx(res["blife"]["b10"], rel=1e-12)
    assert res["blife"]["b50"] == pytest.approx(MTTF * math.log(2), rel=1e-9)


def test_b_lives_past_the_axis_are_found_too():
    # A typed axis well short of the median: B50 is still the exact answer.
    res = analyze(_one_block(), t_max=1000.0)
    assert res["blife"]["b50"] == pytest.approx(MTTF * math.log(2), rel=1e-9)


def test_b_lives_of_a_weibull_series_pair():
    graph = {
        "unit": "hours",
        "nodes": _io_nodes() + [
            _component("c1", "Pump", "weibull", [("alpha", 100), ("beta", 2)]),
            _component("c2", "Valve", "exponential", [("failure_rate", 0.01)]),
        ],
        "edges": [_edge("input", "c1"), _edge("c1", "c2"), _edge("c2", "output")],
    }
    res = analyze(graph)

    def sf(t):
        return math.exp(-((t / 100) ** 2)) * math.exp(-0.01 * t)

    assert sf(res["blife"]["b10"]) == pytest.approx(0.9, abs=1e-9)
    assert sf(res["blife"]["b50"]) == pytest.approx(0.5, abs=1e-9)
