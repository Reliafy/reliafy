"""Fault trees whose dynamic gates share basic events: only a simulation
works them out, and simulations are Pro. Pro gets ``method: "simulation"``,
the 90% two-sided range and the seed; without Pro, the app answers 402
``pro_required`` and MCP ``available: false``. Exact dynamic trees stay free."""

import math

import pytest

from backend.services import billing as billing_service
from backend.services import fault_trees as F
from backend.tests.test_fault_trees import _ev, _gate, _tree, client  # noqa: F401 - the API fixture
from backend.tests.test_mcp import A, _call, _ok, env  # noqa: F401 - env is a fixture

L = 1e-3
T = 500.0


def _shared_nodes():
    # top = PAND(a, b) AND (a OR c). "a before b, both by t" already has a by t, so the OR adds nothing:
    # top = P(a < b <= t) = (1 - e^{-Lt})^2 / 2 for two like exponentials (each order equally likely).
    return [_gate("top", "and", ["g", "h"]), _gate("g", "pand", ["a", "b"]), _gate("h", "or", ["a", "c"]),
            _ev("a", rate=L), _ev("b", rate=L), _ev("c", rate=L)]


EXACT = (1 - math.exp(-L * T)) ** 2 / 2


def test_needs_simulation_without_pro():
    with pytest.raises(F.NeedsSimulation, match="only a simulation can"):
        F.analyse(_tree(*_shared_nodes()), t=T)


def test_simulated_against_the_hand_value():
    r = F.analyse(_tree(*_shared_nodes()), t=T, simulate=True, seed=7)
    assert r["method"] == "simulation" and r["logic"] == "dynamic"
    p, rng = r["top_event_probability"], r["top_event_range"]
    assert rng["level"] == 0.9 and rng["sides"] == "two"
    assert rng["low"] < p < rng["high"]
    assert rng["high"] - rng["low"] < 0.01
    assert p == pytest.approx(EXACT, abs=0.003)
    assert r["simulation"] == {"seed": 7, "samples": 200_000, "batches": 20}
    assert r["cut_sets"]["basis"] == "none"
    gates = {g["node_id"]: g["probability"] for g in r["gates"]}
    assert gates["top"] == p
    assert gates["g"] == pytest.approx(EXACT, abs=1e-8)  # the PAND alone is integrated exactly
    assert len(r["curve"]["low"]) == len(r["curve"]["t"]) == len(r["curve"]["high"])


def test_same_seed_same_numbers_and_a_new_seed_is_returned():
    tree = _tree(*_shared_nodes())
    a = F.analyse(tree, t=T, simulate=True, seed=11)
    b = F.analyse(tree, t=T, simulate=True, seed=11)
    assert a["top_event_probability"] == b["top_event_probability"]
    fresh = F.analyse(tree, simulate=True)
    assert isinstance(fresh["simulation"]["seed"], int) and fresh["t"] == fresh["t_default"]
    with pytest.raises(F.FaultTreeError, match="seed must be a whole number"):
        F.analyse(tree, t=T, simulate=True, seed=-1)


def test_exact_dynamic_tree_is_not_simulated_even_for_pro():
    tree = _tree(_gate("top", "pand", ["a", "b"]), _ev("a", rate=L), _ev("b", rate=L))
    r = F.analyse(tree, t=T, simulate=True)
    assert r["method"] == "integration" and "simulation" not in r and "top_event_range" not in r
    assert r["top_event_probability"] == pytest.approx(EXACT, abs=1e-8)


# ---- the app ----------------------------------------------------------------------


def _tree_body():
    return {"unit": "hours", "top": "top", "nodes": _shared_nodes()}


def test_api_simulates_for_pro(client):  # noqa: F811 - the fixture
    r = client.post("/api/fault-trees/analyse", json={"tree": _tree_body(), "t": T, "seed": 3})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["method"] == "simulation" and body["simulation"]["seed"] == 3
    assert body["top_event_range"]["low"] < body["top_event_probability"] < body["top_event_range"]["high"]


def test_api_free_gets_the_pro_prompt(client, monkeypatch):  # noqa: F811 - the fixture
    monkeypatch.setattr(billing_service, "premium_compute_allowed", lambda db, user: False)
    r = client.post("/api/fault-trees/analyse", json={"tree": _tree_body(), "t": T})
    assert r.status_code == 402
    body = r.json()
    assert body["code"] == "pro_required" and body["upgrade"] and body["needs_simulation"]
    assert "part of Pro" in body["detail"] and "90% range" in body["detail"]
    # An exact dynamic tree stays free.
    exact = {"unit": "hours", "top": "top", "nodes": [_gate("top", "pand", ["a", "b"]), _ev("a", rate=L),
                                                      _ev("b", rate=L)]}
    ok = client.post("/api/fault-trees/analyse", json={"tree": exact, "t": T})
    assert ok.status_code == 200 and ok.json()["method"] == "integration"


# ---- MCP (and so REST and the CLI) -------------------------------------------------


def _save(env):
    nodes = [{k: v for k, v in n.items()} for n in _shared_nodes()]
    return _ok(_call(env.token[A], "change", {"action": "fault_tree_save", "args": {
        "name": "Shared PAND", "nodes": nodes, "top": "top", "unit": "hours"}}))["id"]


@pytest.mark.usefixtures("mcp_on")
def test_mcp_simulates_for_pro(env):  # noqa: F811 - the fixture
    tid = _save(env)
    res = _ok(_call(env.token[A], "analyse", {"action": "fault_tree", "args": {
        "fault_tree_id": tid, "t": T, "seed": 5, "include_gates": True}}))
    assert res["method"] == "simulation" and res["simulation"]["seed"] == 5
    assert res["top_event_range"]["sides"] == "two"
    assert "simulated" in res["cut_sets"]["note"]


@pytest.mark.usefixtures("mcp_on")
def test_mcp_free_is_told_what_pro_adds(env, monkeypatch):  # noqa: F811 - the fixture
    tid = _save(env)
    monkeypatch.setattr(billing_service, "premium_compute_allowed", lambda db, user: False)
    res = _ok(_call(env.token[A], "analyse", {"action": "fault_tree", "args": {"fault_tree_id": tid, "t": T}}))
    assert res["available"] is False and res["code"] == "pro_required"
    assert "part of Reliafy Pro" in res["message"]
