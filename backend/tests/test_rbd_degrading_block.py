"""Degrading blocks (RePyability v0.20 ``DegradingNode``): a part that passes through stages, each
with its own capacity, before it fails — a pump at full output, then half output once worn."""

import json

import pytest
import surpyval as sp
from repyability import DegradingNode, NonRepairableRBD, RepairableRBD

from backend.services import rbd_capacity, rbd_export, rbd_graph, rbd_import, rbd_json
from backend.services import rbd_analysis as ra
from backend.tests.test_rbd_block_options import E, W, _block, _parallel, _series
from backend.tests.test_rbd_export import _run

PUMP = {"kind": "degrading", "stages": [{"capacity": 100, "model": W(1000, 2)}, {"capacity": 50, "model": E(1 / 500)}]}


def _node():
    return DegradingNode([(100, sp.Weibull.from_params([1000, 2])), (50, sp.Exponential.from_params([1 / 500]))])


def test_a_degrading_block_is_repyabilitys_degrading_node():
    out = ra.analyze(_series(_block("p", PUMP)), at_times=[1000.0])
    node = _node()
    assert out["at"]["sf"][0] == pytest.approx(float(node.sf(1000.0)), rel=1e-9)  # 0.6848
    assert out["mttf"] == pytest.approx(node.mean(), rel=1e-5)  # 886.2 + 500
    rbd = NonRepairableRBD([("s", "p"), ("p", "t")], {"p": node})
    assert out["blife"]["b10"] == pytest.approx(float(rbd.time_to_reliability(0.9)), rel=1e-6)


def test_its_capacity_is_the_stage_it_is_in():
    g = _series(_block("p", PUMP))
    prod = rbd_capacity.production(g, t=1000.0)
    expected = _node().capacity_distribution(1000.0)
    assert [lv["capacity"] for lv in prod["levels"]] == [0.0, 50.0, 100.0]
    assert [lv["probability"] for lv in prod["levels"]] == pytest.approx(expected.probabilities.tolist(), rel=1e-9)
    assert prod["mean_capacity"] == pytest.approx(expected.mean, rel=1e-9)
    assert "uncapped" not in prod  # its stages carry its capacity
    # A capacity of its own on top is refused: the stages say it.
    with_cap = _series(_block("p", PUMP, capacity=80))
    with pytest.raises(rbd_capacity.CapacityError, match="stages give its capacity"):
        rbd_capacity.production(with_cap, t=1000.0)


def test_in_a_repairable_diagram_exact():
    g = _series(_block("p", PUMP, repair=E(1 / 24)), repairable=True)
    out = ra.analyze_availability(g, simulate=False)
    direct = RepairableRBD([("s", "p"), ("p", "t")],
                           {"p": {"reliability": _node(), "repairability": sp.Exponential.from_params([1 / 24])}})
    assert out["steady_state_availability"] == pytest.approx(direct.mean_availability(), rel=1e-9)
    prod = rbd_capacity.production(g)
    assert prod["mean_capacity"] == pytest.approx(direct.capacity_distribution().mean, rel=1e-9)


def test_stages_are_checked_in_plain_words():
    for bad, words in (({"kind": "degrading", "stages": []}, "needs its stages"),
                       ({"kind": "degrading", "stages": [{"capacity": 0, "model": E(1e-3)}]}, "positive number"),
                       ({"kind": "degrading", "stages": [{"capacity": 100}]}, "needs a life model"),
                       ({"kind": "degrading", "stages": [{"capacity": 1, "model": E(1e-3)}] * 7}, "at most 6")):
        with pytest.raises(rbd_graph.GraphError, match=words):
            _series(_block("p", bad))


def test_a_stage_on_a_saved_fit_and_a_parallel_partner():
    g = _parallel(_block("p", PUMP), _block("q", E(1 / 3000)))
    out = ra.analyze(g, at_times=[1000.0])
    rbd = NonRepairableRBD([("s", "p"), ("s", "q"), ("p", "t"), ("q", "t")],
                           {"p": _node(), "q": sp.Exponential.from_params([1 / 3000])})
    assert out["at"]["sf"][0] == pytest.approx(float(rbd.sf(1000.0)), rel=1e-9)
    prod = rbd_capacity.production(g, t=1000.0)
    assert prod["uncapped"] == ["Q"]  # the partner carries none: it passes whatever reaches it


def test_degrading_blocks_export_and_import(tmp_path):
    g = _series(_block("p", PUMP))
    code = rbd_export.to_python(g, "Pump")
    assert "DegradingNode([(100.0, p_stage_1), (50.0, p_stage_2)])" in code
    res, _ = _run(code, tmp_path, name="pump.py", n_sims="20")
    assert res["mttf"] == pytest.approx(ra.analyze(g)["mttf"], rel=1e-3)
    core = {k: v for k, v in rbd_json.to_document(g, "Pump").items() if k != "reliafy"}
    assert core["reliabilities"][0]["model"]["kind"] == "degrading"
    [d] = rbd_import.import_file(json.dumps(core).encode(), "p.json")
    back = ra.analyze(rbd_graph.normalize_graph(d.graph), at_times=[1000.0])
    assert back["at"]["sf"][0] == pytest.approx(float(_node().sf(1000.0)), rel=1e-9)


def test_the_band_says_a_degrading_block_is_held_fixed():
    from backend.tests.test_rbd_uncertainty import FIT, _edges, _graph, _resolver, _saved
    from backend.tests.test_rbd_uncertainty import _node as fitted_node

    deg = {"kind": "degrading", "stages": [{"capacity": 100, "model": _saved("m1", FIT)},
                                           {"capacity": 50, "model": E(1e-2)}]}
    g = _graph([fitted_node("p", deg), fitted_node("q", _saved("m1", FIT))],
               _edges(("input", "p"), ("p", "q"), ("q", "output")))
    band = ra.analyze(g, resolve_model=_resolver({"m1": FIT}), band={"level": 0.9})["band"]
    assert band["fixed"] == [{"id": "p", "label": "P", "reason": "a degrading block: its stages are held at their "
                                                                  "point values for now"}]


def test_a_saved_diagram_from_before_loads_and_answers_unchanged(client):
    """A diagram saved before degrading blocks (plain blocks with a capacity) reads back exactly as
    stored and gives the same production figures."""
    old = _parallel(_block("p", W(1000, 2), capacity=100), _block("q", E(1 / 3000), capacity=50))
    before = rbd_capacity.production(old, t=1000.0)
    r = client.post("/api/rbds", json={"name": "Old pumps", "graph": old})
    assert r.status_code == 200, r.text
    got = client.get(f"/api/rbds/{r.json()['id']}").json()
    graph = got.get("graph", got)
    assert [n.get("data") for n in graph["nodes"]] == [n.get("data") for n in old["nodes"]]
    assert rbd_capacity.production(graph, t=1000.0) == before


from backend.tests.test_rbd_uncertainty import client  # noqa: E402,F401 - fixture (signed in as one user)


def test_an_agent_sets_a_degrading_block_over_change_rbd_edit(env):
    from backend.tests.test_mcp import A, _call, _ok
    from backend.tests.test_mcp_rbd_edit import _create, _doc

    rid = _create(env)["id"]
    stages = [{"capacity": 100, "model": W(1000, 2)}, {"capacity": 50, "model": {"mean": 500,
                                                                                 "distribution_id": "exponential"}}]
    _ok(_call(env.token[A], "change", {"action": "rbd_edit", "rbd_id": rid,
                                       "ops": [{"op": "update_node", "id": "ctl", "model": {"stages": stages}}]}))
    (ctl,) = [n for n in _doc(env, rid)["graph"]["nodes"] if n["id"] == "ctl"]
    model = ctl["data"]["model"]
    assert model["kind"] == "degrading" and [s["capacity"] for s in model["stages"]] == [100.0, 50.0]
    assert model["stages"][1]["model"]["params"][0]["value"] == pytest.approx(1 / 500)


from backend.tests.test_mcp import env  # noqa: E402,F401 - fixture
