"""The Calculator's answer at t is exact: the time asked (else half the axis) is a point of the
result's grid, so the figure stated there is never read between two grid points (NEW-J19)."""

import math

import numpy as np

from backend.services.rbd_analysis import analyze


def _exp(node_id, label, mean, ntype="component", n=None):
    data = {"label": label, "model": {"source": "params", "distribution_id": "exponential",
                                      "params": [{"name": "failure_rate", "value": 1.0 / mean}]}}
    if n is not None:
        data.update({"kind": ntype, "n": n})
    return {"id": node_id, "type": ntype, "data": data}


def _pumps_and_valve():
    # Two pumps (MTTF 8,000 h) in parallel, then a valve (MTTF 50,000 h) in series.
    return {
        "unit": "hours",
        "nodes": [{"id": "input", "type": "input", "data": {}}, {"id": "output", "type": "output", "data": {}},
                  _exp("pump", "Pump", 8000.0, "parallel", 2), _exp("valve", "Valve", 50000.0)],
        "edges": [{"id": "a", "source": "input", "target": "pump"}, {"id": "b", "source": "pump", "target": "valve"},
                  {"id": "c", "source": "valve", "target": "output"}],
    }


def _hand(t):
    rp = math.exp(-t / 8000.0)
    return (1.0 - (1.0 - rp) ** 2) * math.exp(-t / 50000.0)


def _at(result, t):
    i = int(np.argmin(np.abs(np.asarray(result["time"]) - t)))
    assert abs(result["time"][i] - t) <= 1e-9 * max(1.0, t), "the answer's time is a grid point"
    return result["system"]["sf"][i]


def test_answer_at_the_time_asked_is_exact():
    # Hand: R_p(1000) = e^-0.125 = 0.882497; pair 1 - 0.117503^2 = 0.986193; valve e^-0.02 = 0.980199;
    # R = 0.966666 (96.667%). Read linearly off the old 42,260 h grid it was 96.657%.
    res = analyze(_pumps_and_valve(), evaluate_at=1000.0)
    assert res["answer_time"] == 1000.0
    assert abs(_at(res, 1000.0) - 0.966666) < 1e-6
    assert abs(_at(res, 1000.0) - _hand(1000.0)) < 1e-12


def test_answer_at_half_the_axis_is_exact_when_no_time_is_asked():
    res = analyze(_pumps_and_valve())
    half = float(f"{res['time'][-1] / 2.0:.4g}")
    assert res["answer_time"] == half
    assert abs(_at(res, half) - _hand(half)) < 1e-12
