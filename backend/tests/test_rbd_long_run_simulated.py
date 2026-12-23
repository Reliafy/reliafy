"""The long run of a diagram only the simulation can answer: identical units that share busy repair
crews. Its truth is known (the machine-repair model: so many units down is a birth-death chain), so
the simulated long run is checked against it, and the first weeks from new never stand in for it."""
from math import prod

import pytest

from backend.services import rbd_analysis as ra
from backend.services.availability_answer import _headline
from backend.services.rbd_analysis.settled import settled_availability

UNITS, NEEDED, MTBF, MTTR = 32, 28, 23.0, 2.0


def _exponential(mean):
    return {"distribution_id": "exponential", "params": [{"name": "failure_rate", "value": 1 / mean}]}


def _fleet(crews, units=UNITS, needed=NEEDED, life=None):
    nodes = [{"id": "in", "type": "input", "data": {}}, {"id": "out", "type": "output", "data": {}},
             {"id": "vote", "type": "knode", "data": {"label": "vote", "n": needed, "k": units}}]
    edges = [{"source": "vote", "target": "out"}]
    for i in range(units):
        nodes.append({"id": f"u{i}", "type": "component", "data": {
            "label": f"Unit {i + 1}", "model": {"kind": "non_repairable", **(life or _exponential(MTBF))},
            "repair": _exponential(MTTR)}})
        edges += [{"source": "in", "target": f"u{i}"}, {"source": f"u{i}", "target": "vote"}]
    return {"repairable": True, "unit": "Days", "nodes": nodes, "edges": edges, "repair_crews": {"crews": crews}}


def _truth(crews):
    """P(at most 4 of 32 down) in the long run: the chain's balance equations, by hand."""
    weight = [prod((UNITS - j) / MTBF / (min(j + 1, crews) / MTTR) for j in range(down)) for down in range(UNITS + 1)]
    return sum(weight[: UNITS - NEEDED + 1]) / sum(weight)


def test_the_long_run_is_simulated_past_its_start():
    assert _truth(1) == pytest.approx(2.7035e-5, rel=1e-3) and _truth(3) == pytest.approx(0.62877, rel=1e-4)
    r = ra.analyze_availability(_fleet(3), n_simulations=400)
    long_run = r["simulated_long_run"]
    assert r["steady_state_availability"] is None and long_run["settled"]
    # The window covers lives, not ten 2-day repairs: the queue for the crews takes that long to settle.
    assert (r["t_simulation"], long_run["from"], long_run["to"]) == (250.0, 125.0, 250.0)
    spread = long_run["upper"] - long_run["lower"]
    assert 0 < spread < 0.05 and abs(long_run["availability"] - _truth(3)) < spread
    # The mean from new is higher: it isn't the headline.
    assert r["precision"]["window_availability"] > long_run["upper"]
    headline = _headline({}, r)
    assert headline["value"] == long_run["availability"] and "long-run" in headline["what"]


def test_a_crew_that_cannot_keep_up_reads_next_to_nothing_in_the_long_run():
    long_run = ra.analyze_availability(_fleet(1), n_simulations=200)["simulated_long_run"]
    assert long_run["settled"] and long_run["lower"] <= _truth(1) <= long_run["upper"]
    assert long_run["availability"] < 0.001


def test_a_window_that_was_asked_for_is_answered_by_itself():
    r = ra.analyze_availability(_fleet(1), t_simulation=20.0, n_simulations=200)
    assert "simulated_long_run" not in r and r["t_simulation"] == 20.0
    assert "over the simulated window of 20" in _headline({}, r)["what"]
    # An exact long run needs no simulated one, a single block's among them.
    for exact in (_fleet(1, units=3, needed=2), _fleet(1, units=1, needed=1)):
        r = ra.analyze_availability(exact, n_simulations=100)
        assert r["steady_state_availability"] is not None and "simulated_long_run" not in r


def test_a_run_that_has_not_settled_gives_no_long_run_figure():
    rbd, _, _, working, broken = ra._build_repairable_rbd(_fleet(1))
    overrides = {"working_nodes": working, "broken_nodes": broken}
    res, pairs = ra._simulate(rbd, 20.0, overrides, 400, seed=1)
    out = settled_availability(rbd, res, 20.0, overrides, 1, pairs)
    assert out["settled"] is False and "availability" not in out
    assert out["earlier"] > 2 * out["later"]
    said = _headline({}, {"has_simulation": True, "unit": "Days", "t_simulation": 20.0, "simulated_long_run": out,
                          "precision": {"window_availability": 0.32}})
    assert said["value"] == 0.32 and "no long-run figure" in said["note"]


def test_idle_crews_leave_the_default_window_as_it_was():
    """Ten repair times, as without a crew limit: a crew idle most of the time lets no queue build."""
    assert ra._availability_horizon(_fleet(1, units=3, needed=2)) == pytest.approx(20.0)
    assert ra._availability_horizon(_fleet(8)) == pytest.approx(20.0)
    assert ra._availability_horizon(_fleet(4)) == pytest.approx(250.0)
