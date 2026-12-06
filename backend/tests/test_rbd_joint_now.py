"""A repairable block's unit in service now judged by a condition and life model (planning #911).

The block keeps its own life model for the units that replace it; Calculator › As of now gives the
unit in service now as one unit of a saved joint model (a running unit, or one entered), so its
life from now is the model's prediction from its readings (RePyability's ``NodeState(model=
JointNode)``). Checked against the prediction itself: with repairs that never finish in the
window the availability at t is the unit's chance of surviving to t, and in series the time to
the first system failure is that unit's life from now.
"""

import matplotlib

matplotlib.use("Agg")

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from backend import joint  # noqa: E402
from backend.services import rbd_analysis as ra  # noqa: E402
from backend.services import rbd_first_failure  # noqa: E402
from backend.tests.test_joint_models import _resolver, fitted  # noqa: E402,F401

T = [5.0, 15.0, 40.0]


def _life(alpha=400.0):
    return {"distribution_id": "weibull", "unit": "Days",
            "params": [{"name": "alpha", "value": alpha}, {"name": "beta", "value": 2.0}]}


def _graph(repair_rate=1e-9):
    repair = {"distribution_id": "exponential", "params": [{"name": "failure_rate", "value": repair_rate}]}
    nodes = [{"id": "input", "type": "input", "data": {}},
             {"id": "g", "type": "component", "data": {"label": "Gearbox", "model": _life(), "repair": repair}},
             {"id": "output", "type": "output", "data": {}}]
    return {"unit": "Days", "repairable": True, "nodes": nodes,
            "edges": [{"source": "input", "target": "g"}, {"source": "g", "target": "output"}]}


def _state(fitted, unit=None):  # noqa: F811
    first = list(fitted["out"]["units"])[0]
    return {"g": {"joint": {"kind": "joint", "modelId": "jm", "unit": "Days", "joint_unit": unit or {"id": first}}}}


def _prediction(fitted):  # noqa: F811
    inp = fitted["out"]["units"][list(fitted["out"]["units"])[0]]
    return joint.predict(fitted["model"], inp["covariates"], inp["markers"], inp["age"])


def test_point_availability_follows_the_units_condition(fitted):  # noqa: F811
    graph = _graph()
    state = ra.parse_current_state(graph, _state(fitted))
    got = ra.availability_at_times(graph, T, resolve_model=_resolver(fitted), state=state)
    pred = _prediction(fitted)
    expect = pred.sf(pred.age + np.array(T))
    assert got["status"] == "ok", got
    values = [r["availability"] for r in got["rows"]]
    assert values == pytest.approx(expect.tolist(), rel=1e-6, abs=1e-9)
    # By age alone it would be the Weibull from the unit's age: a different number.
    by_age = np.exp(-((pred.age + np.array(T)) / 400.0) ** 2) / np.exp(-(pred.age / 400.0) ** 2)
    assert not np.allclose(values, by_age, rtol=1e-3)


def test_first_failure_in_series_is_the_units_life_from_now(fitted):  # noqa: F811
    res = rbd_first_failure.first_failure(_graph(0.1), resolve_model=_resolver(fitted),
                                          current_state=_state(fitted), at_times=T, t_max=60.0)
    pred = _prediction(fitted)
    assert res["at"]["sf"] == pytest.approx(pred.sf(pred.age + np.array(T)).tolist(), rel=1e-9, abs=1e-12)
    assert "joint" in res["current_state"]["g"]


def test_expected_failures_count_the_unit_now_then_its_replacements(fitted):  # noqa: F811
    """Repaired at once: failures by T = the unit's chance of failing by T, plus the replacements'
    (each new on the block's own Weibull), worked out by hand over a fine grid."""
    graph = _graph(1e6)  # repaired in no time to speak of
    state = ra.parse_current_state(graph, _state(fitted))
    got = ra.availability_at_times(graph, [40.0], resolve_model=_resolver(fitted), state=state)
    assert got["status"] == "ok", got
    failures = got["rows"][0]["expected_failures"]
    pred = _prediction(fitted)
    grid = np.linspace(0.0, 40.0, 40001)
    sf = pred.sf(pred.age + grid)
    dens = -np.gradient(sf, grid)
    renew = 1 - np.exp(-((40.0 - grid) / 400.0) ** 2)  # one replacement failing by 40 (the next is ~1e-4)
    hand = (1 - sf[-1]) + float(np.trapezoid(dens * renew, grid))
    assert failures == pytest.approx(hand, abs=3e-4)


@pytest.mark.parametrize("change, words", [
    (lambda g, s: s["g"].update(age=10), "takes its age from its readings"),
    (lambda g, s: g["nodes"][1]["data"].update(duty=0.5), "running all the time"),
    (lambda g, s: g["nodes"][1]["data"].pop("model"), "give the block one first"),
])
def test_refusals_say_why(fitted, change, words):  # noqa: F811
    graph, state = _graph(), _state(fitted)
    change(graph, state)
    with pytest.raises(ra.AnalysisError, match=words):
        ra.parse_current_state(graph, state)


def test_a_joint_model_as_the_block_itself_points_to_as_of_now(fitted):  # noqa: F811
    graph = _graph()
    graph["nodes"][1]["data"]["model"] = _state(fitted)["g"]["joint"]
    with pytest.raises(ra.AnalysisError, match="As of now"):
        ra.analyze_availability(graph, resolve_model=_resolver(fitted), simulate=False)


def test_exact_figures_and_the_simulation_take_it(fitted):  # noqa: F811
    graph = _graph(0.1)
    state = ra.parse_current_state(graph, _state(fitted))
    exact = ra.exact_availability(graph, resolve_model=_resolver(fitted), horizon=60.0, state=state)
    assert exact["status"] == "ok" and exact["from"] == "now"
    sim = ra.analyze_availability(graph, resolve_model=_resolver(fitted), state=state, n_simulations=200,
                                  t_simulation=60.0)
    assert sim["simulated"]
