"""The chance of no stoppage over a window for a repairable diagram, with no simulation.

RePyability's ``first_failure_sf`` answers it where the model allows: a series structure (any lives;
no repair can come before the first stoppage) or exponential lives and repairs (the blocks' Markov
chain with the system-down states absorbing). From new or from the blocks' states now. Elsewhere the
answer says why only the simulation gives it. Each value is checked against one worked out here
independently: the product of conditional Weibull survivals, or our own four-state Markov chain.
"""

import math

import numpy as np
import pytest
from scipy.linalg import expm

from backend.mcp_server import _exact_summary
from backend.services import rbd_analysis as ra
from backend.services import rbd_export
from backend.tests.test_rbd_costs import _exp, _io, _node, _series, _w
from backend.tests.test_rbd_export import WHEN, _run


def _mean(m):
    return _exp(1.0 / m)


def _conveyor():
    """A gearbox in series with a belt, each replaced (new) on failure."""
    return _series(_node("gear", model=_w(20000, 2.5), repair=_mean(48)),
                   _node("belt", model=_w(8000, 1.8), repair=_mean(12)))


def _pair(gear_life=None):
    """Two generator sets, either one enough: MTBF 1,000 h, repairs mean 12 h."""
    a = _node("a", model=gear_life or _exp(1e-3), repair=_mean(12))
    b = _node("b", model=_exp(1e-3), repair=_mean(12))
    edges = [("input", "a"), ("input", "b"), ("a", "output"), ("b", "output")]
    return {"repairable": True, "unit": "hours", "nodes": [*_io(), a, b],
            "edges": [{"id": f"e{i}", "source": s, "target": t} for i, (s, t) in enumerate(edges)]}


def _weibull_sf(t, alpha, beta):
    return math.exp(-((t / alpha) ** beta))


def test_series_from_ages_is_the_product_of_conditional_survivals():
    state = {"gear": {"age": 15000}, "belt": {"age": 6500}}
    out = ra.exact_availability(_conveyor(), horizon=2000, state=state)
    hand = (_weibull_sf(17000, 20000, 2.5) / _weibull_sf(15000, 20000, 2.5)
            * _weibull_sf(8500, 8000, 1.8) / _weibull_sf(6500, 8000, 1.8))
    ns = out["no_stoppage"]
    assert ns["status"] == "ok" and ns["from"] == "now" and ns["window"] == 2000
    assert ns["value"] == pytest.approx(hand, rel=1e-9)
    assert ns["value"] == pytest.approx(0.54546, abs=5e-6)
    assert "series" in ns["reason"]
    assert out["method"]["no_stoppage"] in ("exact", "numerical")
    assert "first_failure_sf" in out["routes"]


def test_series_from_new_ignores_nothing():
    out = ra.exact_availability(_conveyor(), horizon=2000)
    hand = _weibull_sf(2000, 20000, 2.5) * _weibull_sf(2000, 8000, 1.8)
    assert out["no_stoppage"]["from"] == "new"
    assert out["no_stoppage"]["value"] == pytest.approx(hand, rel=1e-9)
    assert out["no_stoppage"]["value"] == pytest.approx(0.91793, abs=5e-6)


def test_series_with_a_block_down_now_is_zero():
    out = ra.exact_availability(_conveyor(), horizon=2000, state={"belt": {"down": True, "since": 2}})
    assert out["no_stoppage"]["status"] == "ok"
    assert out["no_stoppage"]["value"] == pytest.approx(0.0, abs=1e-15)


def _own_chain(lam, mu, t, start):
    """P(no system failure by t) for two exponential units in parallel, each with its own repair:
    states (both up, A up B down, A down B up), both down absorbing."""
    q = np.array([[-2 * lam, lam, lam],
                  [mu, -(lam + mu), 0.0],
                  [mu, 0.0, -(lam + mu)]])
    return float(start @ expm(q * t) @ np.ones(3))


def test_redundant_pair_with_one_in_repair_matches_our_own_markov_chain():
    state = {"b": {"down": True, "since": 6}}
    out = ra.exact_availability(_pair(), horizon=72, state=state)
    mine = _own_chain(1e-3, 1 / 12, 72.0, np.array([0.0, 1.0, 0.0]))
    ns = out["no_stoppage"]
    assert ns["status"] == "ok" and ns["value"] == pytest.approx(mine, rel=1e-9)
    assert ns["value"] == pytest.approx(0.98705, abs=5e-6)
    assert "Markov" in ns["reason"]
    # From new, repairs make it better than the same pair without them.
    new = ra.exact_availability(_pair(), horizon=72)["no_stoppage"]["value"]
    no_repair = 1 - (1 - math.exp(-1e-3 * 72)) ** 2
    assert new == pytest.approx(_own_chain(1e-3, 1 / 12, 72.0, np.array([1.0, 0.0, 0.0])), rel=1e-9)
    assert new > no_repair


def test_wear_out_redundancy_says_why_only_the_simulation_gives_it():
    out = ra.exact_availability(_pair(gear_life=_w(1500, 2.0)), horizon=72)
    ns = out["no_stoppage"]
    assert ns["status"] == "simulation_only" and ns["value"] is None
    # RePyability 0.21 could follow this pair as phases; the app doesn't take that route yet, and says
    # why in its own words (no Python call).
    assert "exponential" in ns["reason"] and "simulation" in ns["reason"]
    assert "method=" not in ns["reason"]


def test_the_reason_names_the_block_that_is_not_exponential_even_in_series():
    """SYS-SIM-01: with a wear-out crusher in series with an exponential pair the reason blamed "a
    redundant part"; it's the crusher's life."""
    graph = _pair()
    crusher = _node("crusher", model=_w(5000, 2.0), repair=_mean(48))
    crusher["data"]["label"] = "Crusher"
    for e in graph["edges"]:
        if e["target"] == "output":
            e["target"] = "crusher"
    graph["nodes"].append(crusher)
    graph["edges"].append({"id": "to-out", "source": "crusher", "target": "output"})
    ns = ra.exact_availability(graph, horizon=72)["no_stoppage"]
    assert ns["status"] == "simulation_only"
    assert "the life or repair of “Crusher” isn't exponential" in ns["reason"]


def test_pinned_blocks_are_refused():
    graph = _conveyor()
    graph["nodes"][2]["data"]["state"] = "working"
    out = ra.exact_availability(graph, horizon=2000)
    assert out["no_stoppage"]["status"] == "simulation_only"
    assert out["no_stoppage"]["reason"] == ra.NO_STOPPAGE_PINNED


def test_availability_at_times_carries_it_per_time():
    state = {"gear": {"age": 15000}, "belt": {"age": 6500}}
    at = ra.availability_at_times(_conveyor(), [1000, 2000], state=state)
    assert at["status"] == "ok" and at["methods"]["no_stoppage"] in ("exact", "numerical")
    assert at["rows"][1]["no_stoppage"] == pytest.approx(0.54546, abs=5e-6)
    assert 0.54546 < at["rows"][0]["no_stoppage"] < 1


def test_the_agent_summary_keeps_it():
    out = ra.exact_availability(_conveyor(), horizon=2000)
    assert _exact_summary(out)["no_stoppage"]["value"] == pytest.approx(0.91793, abs=5e-6)


def test_download_as_python_reproduces_it(tmp_path):
    graph = _conveyor()
    graph["t_max"] = 2000
    state = {"gear": {"age": 15000}, "belt": {"age": 6500}}
    code = rbd_export.to_python(graph, "Conveyor", exported_at=WHEN)
    assert "rbd.first_failure_sf(" in code
    code = code.replace("STATE = {}", f"STATE = {state!r}")
    results, proc = _run(code, tmp_path, n_sims="20")
    app = ra.exact_availability(graph, horizon=results["no_stoppage"]["window"], state=state)
    assert results["no_stoppage"]["from"] == "now"
    assert results["no_stoppage"]["value"] == pytest.approx(app["no_stoppage"]["value"], rel=1e-9)
    assert "Chance of no stoppage" in proc.stdout
