"""A repairable diagram's reliability: the time to its first system failure, from new and from today's ages.

Pinned against RePyability (``first_failure_sf``, ``mean_time_to_first_failure``) and against the
non-repairable answer: in series no repair comes before the first stoppage, so the two must agree; with
redundancy, repairs keep the system up longer, so the answer is higher.
"""

import matplotlib

matplotlib.use("Agg")

import numpy as np  # noqa: E402
import pytest  # noqa: E402
import surpyval as surv  # noqa: E402
from repyability import NodeState  # noqa: E402

from backend.services import rbd_analysis as ra  # noqa: E402
from backend.services import rbd_first_failure as ff  # noqa: E402
from backend.tests.test_rbd_costs import _exp, _io, _ln, _node, _series, _w  # noqa: E402


def _graph(nodes, pairs):
    return {"repairable": True, "unit": "hours", "nodes": [*_io(), *nodes],
            "edges": [{"id": f"e{i}", "source": a, "target": b} for i, (a, b) in enumerate(pairs)]}


def _pair(rate=0.01, repair=0.1):
    """Two exponential units in parallel, either keeping the system up (RePyability's own example)."""
    return _graph([_node("a", model=_exp(rate), repair=_exp(repair)), _node("b", model=_exp(rate), repair=_exp(repair))],
                  [("input", "a"), ("input", "b"), ("a", "output"), ("b", "output")])


def _pump_set():
    """A controller (MTBF 20,000 h, repair 8 h), then pumps A and B, either will do (MTBF 2,000 h, repair 24 h)."""
    return _graph([_node("ctrl", model=_exp(1 / 20000), repair=_exp(1 / 8)),
                   _node("pa", model=_exp(1 / 2000), repair=_exp(1 / 24)),
                   _node("pb", model=_exp(1 / 2000), repair=_exp(1 / 24))],
                  [("input", "ctrl"), ("ctrl", "pa"), ("ctrl", "pb"), ("pa", "output"), ("pb", "output")])


def _wearing_series():
    return _series(_node("a", model=_w(1000, 2.0), repair=_ln(1.0, 0.5)),
                   _node("b", model=_exp(1e-4), repair=_exp(0.1)))


def _repy(graph):
    rbd, *_ = ra._build_repairable_rbd(graph)
    return rbd


# ---- series: the non-repairable answer --------------------------------------------------------------

def test_a_series_diagram_equals_the_non_repairable_answer_for_the_same_lives():
    g = _wearing_series()
    first = ff.first_failure(g, target_reliability=0.9, evaluate_at=300)
    plain = ra.analyze({**g, "repairable": False}, target_reliability=0.9, evaluate_at=300)
    assert first["kind"] == "first_failure" and first["first_failure"]["method"] == ff.SERIES
    assert first["first_failure"]["exact"] is True
    assert first["time"] == plain["time"]
    np.testing.assert_allclose(first["system"]["sf"], plain["system"]["sf"], rtol=1e-12)
    assert first["mttf"] == pytest.approx(plain["mttf"], rel=1e-12)
    assert first["blife"] == pytest.approx(plain["blife"], rel=1e-12)
    assert first["design_life"]["time"] == pytest.approx(plain["design_life"]["time"], rel=1e-12)
    # ... and RePyability's own first failure says the same.
    rbd = _repy(g)
    t = np.asarray(first["time"])
    np.testing.assert_allclose(first["system"]["sf"], rbd.first_failure_sf(t), rtol=1e-9, atol=1e-12)
    assert first["mttf"] == pytest.approx(rbd.mean_time_to_first_failure(), rel=1e-4)


def test_a_series_diagram_from_todays_ages_equals_the_non_repairable_remaining_life():
    g = _wearing_series()
    first = ff.first_failure(g, current_state={"a": {"age": 500}})
    plain = ra.analyze({**g, "repairable": False}, current_state={"a": {"age": 500}})
    np.testing.assert_allclose(first["system"]["sf"], plain["system"]["sf"], rtol=1e-12)
    assert first["mttf"] == pytest.approx(plain["mttf"], rel=1e-12)
    assert first["current_state"] == {"a": {"age": 500.0}}
    assert first["first_failure"]["from"] == "now"
    rbd = _repy(g)
    np.testing.assert_allclose(first["system"]["sf"],
                               rbd.first_failure_sf(np.asarray(first["time"]), state={"a": NodeState(age=500.0)}),
                               rtol=1e-9, atol=1e-12)


def test_a_series_block_under_repair_now_means_the_system_is_down_now():
    first = ff.first_failure(_wearing_series(), current_state={"a": {"down": True, "since": 0.5}})
    assert first["reliability_now"] == 0.0
    assert max(first["system"]["sf"]) == 0.0
    assert first["current_state"] == {"a": {"down": True, "since": 0.5}}
    assert first["first_failure"]["blocks_down_now"] == ["a"]


# ---- redundancy: repairs count, exactly --------------------------------------------------------------

def test_a_repaired_pair_lasts_longer_than_without_repairs_and_matches_repyability():
    g = _pair()
    first = ff.first_failure(g, target_reliability=0.9, at_times=[100.0])
    assert first["first_failure"]["method"] == ff.MARKOV and first["first_failure"]["exact"] is True
    # RePyability's documented values: R(100) = 0.8663, and (3 lam + mu) / (2 lam^2) = 650 h.
    assert first["at"]["sf"][0] == pytest.approx(0.8663085, abs=1e-6)
    assert first["mttf"] == pytest.approx((3 * 0.01 + 0.1) / (2 * 0.01 ** 2), rel=1e-9)
    rbd = _repy(g)
    np.testing.assert_allclose(first["system"]["sf"], rbd.first_failure_sf(np.asarray(first["time"])), atol=1e-12)
    # B10 and the design life at 90% are one number, on the exact curve.
    assert float(rbd.first_failure_sf(first["blife"]["b10"])) == pytest.approx(0.9, abs=1e-9)
    assert first["design_life"]["time"] == pytest.approx(first["blife"]["b10"], rel=1e-9)
    # Without repairs (the non-repairable pair): 1 - (1 - e^-1)^2 at 100 h and an MTTF of 150 h.
    plain = ra.analyze({**g, "repairable": False}, at_times=[100.0])
    assert plain["at"]["sf"][0] == pytest.approx(1 - (1 - np.exp(-1)) ** 2, rel=1e-9)
    assert plain["mttf"] == pytest.approx(150.0, rel=1e-3)
    assert first["at"]["sf"][0] > plain["at"]["sf"][0] and first["mttf"] > plain["mttf"]
    # The blocks' own curves and the path and cut sets come with it; no importance (it isn't this answer's).
    assert {n["id"] for n in first["nodes"]} == {"a", "b"}
    assert first["structure"]["min_cut_sets"] == [["A", "B"]]
    assert first["importance"] == {}


def test_the_pump_set_from_a_pump_in_repair_matches_the_scenario():
    """Pump B 10 h into its repair: the chance of no outage over the next week is 0.97851 (an absorbing
    chain, worked out independently); from all up it's 0.98997."""
    g = _pump_set()
    now = ff.first_failure(g, current_state={"pb": {"down": True, "since": 10}}, at_times=[168.0])
    new = ff.first_failure(g, at_times=[168.0])
    assert now["at"]["sf"][0] == pytest.approx(0.97851, abs=5e-4)
    assert new["at"]["sf"][0] == pytest.approx(0.98997, abs=5e-4)
    rbd = _repy(g)
    state = {"pb": NodeState(alive=False, down_for=10.0)}
    assert now["at"]["sf"][0] == pytest.approx(float(rbd.first_failure_sf(168.0, state=state)), abs=1e-12)
    assert now["mttf"] == pytest.approx(rbd.mean_time_to_first_failure(state=state), rel=1e-9)
    assert now["reliability_now"] == 1.0  # one pump still runs
    assert now["mean_residual_life"] == {"value": now["mttf"], "method": "exact"}
    assert {n["id"] for n in now["nodes"]} == {"ctrl", "pa", "pb"}  # every block, as the non-repairable view
    assert now["first_failure"]["blocks_down_now"] == ["pb"]


def test_a_redundant_pair_with_both_down_now_starts_failed():
    out = ff.first_failure(_pair(), current_state={"a": {"down": True, "since": 1}, "b": {"down": True, "since": 2}})
    assert out["reliability_now"] == 0.0


# ---- the band on the exact answer ------------------------------------------------------------------------

def _saved_exp(model_id, rate):
    return {"source": "saved", "kind": "distribution", "modelId": model_id, "name": "Pump life",
            "distribution_id": "exponential", "distribution": "Exponential",
            "params": [{"name": "failure_rate", "value": rate}]}


def test_the_band_on_a_redundant_pair_brackets_its_exact_values():
    fit = surv.Exponential.fit(np.array([60.0, 80, 95, 110, 130, 150, 170, 200]))
    rate = float(fit.params[0])
    g = _graph([_node("a", model=_saved_exp("m1", rate), repair=_exp(0.1)),
                _node("b", model=_saved_exp("m1", rate), repair=_exp(0.1))],
               [("input", "a"), ("input", "b"), ("a", "output"), ("b", "output")])
    out = ff.first_failure(g, resolve_model=lambda mid: {"model": fit} if mid == "m1" else None,
                           band={"level": 0.9, "b_lives": [10], "times": [50.0]}, target_reliability=0.8)
    band = out["band"]
    assert band["level"] == 0.9 and band["n_draws"] == ff.BAND_DRAWS
    assert [b["label"] for b in band["uncertain"]] == ["A", "B"]
    lo, hi = np.asarray(band["sf_lower"]), np.asarray(band["sf_upper"])
    sf = np.asarray(out["system"]["sf"])
    assert np.all(lo <= sf + 1e-9) and np.all(sf <= hi + 1e-9)
    for life, interval in ((out["mttf"], band["mttf"]), (out["blife"]["b10"], band["blife"]["b10"]),
                           (out["design_life"]["time"], band["design_life"])):
        assert interval["bound"] <= life <= interval["upper"]
        assert interval["bound_side"]  # a one-sided lower bound on lives (the app's rule)
    target = band["targets"]["reliability"][0]
    assert target["lower"] <= target["value"] <= target["upper"]
    # The stated chance of no stoppage: a one-sided lower bound along the curve (the app's rule), between
    # the old two-sided lower end and the exact value; the band drawn stays two-sided.
    bound = np.asarray(band["sf_bound"], dtype=float)
    assert band["sf_bound_side"] == "lower" and bound.shape == sf.shape
    assert np.all(lo <= bound + 1e-12) and np.all(bound <= sf + 1e-9)
    # Reproducible: the same diagram gives the same band.
    again = ff.first_failure(g, resolve_model=lambda mid: {"model": fit} if mid == "m1" else None, band={"level": 0.9})
    assert again["band"]["mttf"] == band["mttf"]


def test_the_one_sided_bound_on_no_stoppage_is_the_80_percent_bands_lower_end():
    fit = surv.Exponential.fit(np.array([60.0, 80, 95, 110, 130, 150, 170, 200]))
    g = _graph([_node("a", model=_saved_exp("m1", float(fit.params[0])), repair=_exp(0.1)),
                _node("b", model=_saved_exp("m1", float(fit.params[0])), repair=_exp(0.1))],
               [("input", "a"), ("input", "b"), ("a", "output"), ("b", "output")])

    def run(level):
        return ff.first_failure(g, resolve_model=lambda mid: {"model": fit} if mid == "m1" else None,
                                band={"level": level, "times": [50.0]})

    ninety, eighty = run(0.9), run(0.8)
    bound = np.asarray(ninety["band"]["sf_bound"], dtype=float)
    assert np.asarray(eighty["band"]["sf_lower"], dtype=float) == pytest.approx(bound, abs=1e-12)
    # The target row at 50 h is the same bound, from the same draws.
    row = ninety["band"]["targets"]["reliability"][0]
    assert float(np.interp(50.0, ninety["time"], bound)) == pytest.approx(row["bound"], abs=5e-3)
    assert row["bound"] >= row["lower"] - 1e-12


def test_hand_entered_blocks_give_no_band_and_say_why():
    band = ff.first_failure(_pair(), band={"level": 0.9})["band"]
    assert band["uncertain"] == [] and band["sf_lower"] is None
    assert {b["reason"] for b in band["fixed"]} == {"hand-entered parameters"}


# ---- no exact route: simulated, and only when allowed --------------------------------------------------

def _wearing_pair():
    return _graph([_node("a", model=_w(1000, 2.0), repair=_ln(1.0, 0.5)),
                   _node("b", model=_w(1000, 2.0), repair=_ln(1.0, 0.5))],
                  [("input", "a"), ("input", "b"), ("a", "output"), ("b", "output")])


def test_wear_out_lives_in_a_redundant_pair_need_the_simulation():
    with pytest.raises(ff.NeedsSimulation) as caught:
        ff.first_failure(_wearing_pair())
    assert "exponential" in caught.value.reason and "method=" not in caught.value.reason


def test_the_simulated_answer_is_the_histories_first_failures():
    g = _graph([_node("a", model=_w(200, 2.0), repair=_ln(3.0, 0.5)),
                _node("b", model=_w(200, 2.0), repair=_ln(3.0, 0.5))],
               [("input", "a"), ("input", "b"), ("a", "output"), ("b", "output")])
    out = ff.first_failure(g, simulation={"budget": None, "max_n": 2000}, at_times=[200.0], target_reliability=0.9,
                           band={"level": 0.9})
    assert out["first_failure"]["method"] == ff.SIMULATED and out["first_failure"]["exact"] is False
    assert out["simulation"]["n_simulations"] == 2000
    # RePyability's own simulated first failure, with the same histories' count, agrees within sampling error.
    rbd = _repy(g)
    ref = float(rbd.first_failure_sf(200.0, method="simulate", mc_samples=4000, seed=7))
    assert out["at"]["sf"][0] == pytest.approx(ref, abs=0.03)
    # Higher than without repairs: 1 - (1 - e^-1)^2.
    assert out["at"]["sf"][0] > 1 - (1 - np.exp(-1)) ** 2
    assert "band" not in out and ff.SIMULATED_BAND_NOTE in out["warnings"]
    assert out["design_life"]["time"] == pytest.approx(out["blife"]["b10"])


def test_a_non_repairable_diagram_is_refused():
    with pytest.raises(ra.AnalysisError):
        ff.first_failure({**_pair(), "repairable": False})


def test_a_simulated_history_down_now_has_already_stopped():
    """Both units of a wear-out pair down now: the system is down, so no history runs any time without a
    stoppage (RePyability's simulated curve reads the failure after the repair instead)."""
    g = _graph([_node("a", model=_w(200, 2.0), repair=_ln(3.0, 0.5)),
                _node("b", model=_w(200, 2.0), repair=_ln(3.0, 0.5))],
               [("input", "a"), ("input", "b"), ("a", "output"), ("b", "output")])
    out = ff.first_failure(g, current_state={"a": {"down": True, "since": 1}, "b": {"down": True, "since": 2}},
                           simulation={"budget": None, "max_n": 200})
    assert out["reliability_now"] == 0.0 and max(out["system"]["sf"]) == 0.0


def test_pinned_blocks_in_a_redundant_diagram_are_refused_plainly():
    g = _pair()
    g["nodes"][2]["data"]["state"] = "working"
    with pytest.raises(ra.AnalysisError) as caught:
        ff.first_failure(g)
    assert str(caught.value) == ff.PINNED_MESSAGE


# ---- the app's endpoint: exact is free, the simulation is Pro --------------------------------------------

from backend.tests.test_availability_paid import FREE, PRO, client  # noqa: E402,F401


def _post(client, graph, **body):
    return client.post("/api/rbds/analyze", json={"graph": graph, "first_failure": True, **body})


def test_the_exact_answer_is_free_from_new_and_from_now(client):  # noqa: F811
    client.act_as(FREE)
    r = _post(client, _pump_set(), times=[168.0], target_reliability=0.9)
    assert r.status_code == 200, r.text
    new = r.json()
    assert new["kind"] == "first_failure" and new["first_failure"]["method"] == ff.MARKOV
    assert new["at"]["sf"][0] == pytest.approx(0.98997, abs=5e-4)
    assert new["design_life"]["time"] == pytest.approx(new["blife"]["b10"], rel=1e-9)
    r = _post(client, _pump_set(), times=[168.0], current_state={"pb": {"down": True, "since": 10}})
    assert r.status_code == 200, r.text
    assert r.json()["at"]["sf"][0] == pytest.approx(0.97851, abs=5e-4)
    assert r.json()["first_failure"]["from"] == "now"
    assert client.sims["n"] == 0  # no availability run


def test_without_pro_a_simulation_only_diagram_offers_the_quick_run(client):  # noqa: F811
    client.act_as(FREE)
    r = _post(client, _wearing_pair())
    assert r.status_code == 402 and r.json()["code"] == "pro_required" and r.json()["needs_simulation"] is True
    assert "exponential" in r.json()["reason"] and r.json()["quick"]["remaining_today"] > 0
    left = r.json()["quick"]["remaining_today"]
    r = _post(client, _wearing_pair(), quick=True, times=[500.0])
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["first_failure"]["method"] == ff.SIMULATED and out["simulation"]["quick"] is True
    assert out["free_sims"]["remaining_today"] == left - 1


def test_pro_gets_the_simulation(client):  # noqa: F811
    client.act_as(PRO)
    r = _post(client, _wearing_pair(), times=[500.0])
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["first_failure"]["method"] == ff.SIMULATED and out["simulation"]["quick"] is False
    assert "free_sims" not in out


def test_the_availability_answer_is_unchanged_without_the_flag(client):  # noqa: F811
    client.act_as(FREE)
    r = client.post("/api/rbds/analyze", json={"graph": _pump_set(), "simulate": False})
    assert r.status_code == 200 and r.json()["kind"] == "repairable"


# ---- MCP and Download as Python --------------------------------------------------------------------------

from backend.tests.test_mcp_plans import FREE as MCP_FREE, PRO as MCP_PRO, _call, _repairable, env  # noqa: E402,F401
from backend.tests.test_mcp import _ok  # noqa: E402


@pytest.mark.usefixtures("mcp_on")
def test_mcp_first_failure_matches_the_app(env):  # noqa: F811
    rid = _repairable(env, MCP_FREE, "Pumps")  # Weibull lives in a redundant pair: simulated
    free = _ok(_call(env.oauth[MCP_FREE], "analyse", {"action": "rbd", "rbd_id": rid, "first_failure": True}))
    assert free["available"] is False and free["code"] == "pro_required" and free["needs_simulation"] is True
    rid = _repairable(env, MCP_PRO, "Pumps")
    out = _ok(_call(env.oauth[MCP_PRO], "analyse", {"action": "rbd", "rbd_id": rid, "first_failure": True,
                                                       "times": [100.0], "target_reliability": 0.9}))
    assert out["available"] is True and out["kind"] == "first_failure"
    assert out["first_failure"]["method"] == ff.SIMULATED and out["simulation"]["n_simulations"] > 0
    assert 0 < out["reliability_at"][0]["reliability"] <= 1 and out["design_life"]["target"] == 0.9
    lean = _ok(_call(env.oauth[MCP_PRO], "analyse", {"action": "rbd", "rbd_id": rid, "first_failure": True,
                                                        "summary_only": True}))
    assert lean["kind"] == "first_failure" and lean["first_failure"]["method"] == ff.SIMULATED
    # Non-repairable diagrams refuse it.
    from backend.tests.test_mcp import GRAPH

    nid = _ok(_call(env.oauth[MCP_PRO], "change", {"action": "rbd_create", "name": "Skid", "unit": "Hours", **GRAPH}))["id"]
    res = _call(env.oauth[MCP_PRO], "analyse", {"action": "rbd", "rbd_id": nid, "first_failure": True})
    assert res.is_error and "repairable" in res.content[0].text


def test_download_as_python_gives_the_mean_time_to_the_first_failure(tmp_path):
    from backend.services import rbd_export
    from backend.tests.test_rbd_export import WHEN, _run

    g = {**_pump_set(), "t_max": 168}
    state = {"pb": {"down": True, "since": 10.0}}
    code = rbd_export.to_python(g, "Pumps", exported_at=WHEN).replace("STATE = {}", f"STATE = {state!r}")
    results, proc = _run(code, tmp_path, n_sims="20")
    app = ff.first_failure(g, current_state=state, at_times=[results["no_stoppage"]["window"]])
    assert results["no_stoppage"]["value"] == pytest.approx(app["at"]["sf"][0], rel=1e-9)
    assert results["no_stoppage"]["mean_time_to_first_failure"] == pytest.approx(app["mttf"], rel=1e-9)
    assert "Mean time to the first system failure from now" in proc.stdout


def test_the_worn_conveyor_matches_the_scenario_and_the_non_repairable_remaining_life():
    """A gearbox at 15,000 h and a belt at 6,500 h in series: 0.54546 over the next 2,000 h (by hand,
    R_g(17,000)/R_g(15,000) x R_b(8,500)/R_b(6,500)), the same as the non-repairable remaining life."""
    from backend.tests.test_rbd_no_stoppage import _conveyor

    state = {"gear": {"age": 15000}, "belt": {"age": 6500}}
    first = ff.first_failure(_conveyor(), current_state=state, at_times=[2000.0])
    assert first["first_failure"]["method"] == ff.SERIES
    assert first["at"]["sf"][0] == pytest.approx(0.54546, abs=5e-6)
    plain = ra.analyze({**_conveyor(), "repairable": False}, current_state=state, at_times=[2000.0])
    assert first["at"]["sf"][0] == pytest.approx(plain["at"]["sf"][0], rel=1e-12)
