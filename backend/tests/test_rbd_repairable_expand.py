"""Sub-system, n-identical and load-sharing blocks on repairable diagrams.

Each block kind is checked against a hand-worked figure (a unit failing at rate λ and repaired
at rate μ is up μ/(λ+μ) of the time, independently of the others) and against the same diagram
drawn out block by block.
"""

import copy

import pytest

from backend.services import rbd_analysis as ra
from backend.services import rbd_repairable_expand as rx
from backend.services import rbds as rbds_service
from backend.tests.test_availability_paid import client  # noqa: F401
from backend.tests.test_rbd_costs import _exp, _io

LAM, MU = 0.01, 0.1
A = MU / (LAM + MU)  # one unit's long-run availability: 0.909091


def _graph(nodes, edges, **extra):
    return {"repairable": True, "unit": "hours", "nodes": [*_io(), *nodes],
            "edges": [{"source": a, "target": b} for a, b in edges], **extra}


def _unit(nid, label=None, **data):
    return {"id": nid, "type": "component",
            "data": {"label": label or nid, "model": _exp(LAM), "repair": _exp(MU), **data}}


def _identical(kind, n, **data):
    return {"id": "p", "type": kind,
            "data": {"label": "Pumps", "kind": kind, "n": n, "model": _exp(LAM), "repair": _exp(MU), **data}}


def _steady(graph, resolve_model=None):
    return ra.analyze_availability(graph, resolve_model=resolve_model, simulate=False)["steady_state_availability"]


@pytest.mark.parametrize("kind, n, hand", [
    ("parallel", 2, 1 - (1 - A) ** 2),   # 0.991736: either of two
    ("parallel", 3, 1 - (1 - A) ** 3),   # 0.999249: any of three
    ("series", 3, A ** 3),               # 0.751315: all three
])
def test_n_identical_matches_the_hand_figure(kind, n, hand):
    graph = _graph([_identical(kind, n)], [("input", "p"), ("p", "output")])
    assert _steady(graph) == pytest.approx(hand, rel=1e-9)
    assert ra.validate_graph(graph)["errors"] == []


def test_parallel_block_equals_the_drawn_out_diagram_with_costs():
    block = _graph([_identical("parallel", 2, costs={"repair": 400}), _unit("c", "Controller")],
                   [("input", "p"), ("p", "c"), ("c", "output")], costs={"downtime_rate": 150})
    drawn = _graph([_unit("a", costs={"repair": 400}), _unit("b", costs={"repair": 400}), _unit("c", "Controller"),
                    {"id": "j", "type": "knode", "data": {"n": 1, "k": 2}}],
                   [("input", "a"), ("input", "b"), ("a", "j"), ("b", "j"), ("j", "c"), ("c", "output")],
                   costs={"downtime_rate": 150})
    one, two = ra.analyze_availability(block, simulate=False), ra.analyze_availability(drawn, simulate=False)
    assert one["steady_state_availability"] == pytest.approx(two["steady_state_availability"], rel=1e-12)
    assert one["steady_state_availability"] == pytest.approx((1 - (1 - A) ** 2) * A, rel=1e-9)
    assert one["failure_frequency"] == pytest.approx(two["failure_frequency"], rel=1e-12)
    assert one["costs"]["cost_rate"] == pytest.approx(two["costs"]["cost_rate"], rel=1e-12)
    # Each unit is its own row, named for the block: repairs at 400 each, λA per hour per unit.
    rows = {b["label"]: b for b in one["costs"]["blocks"]}
    assert rows["Pumps 1"]["categories"]["repair"] == pytest.approx(400 * LAM * A, rel=1e-9)
    assert {"Pumps 1", "Pumps 2"} <= set(rows)


def test_exact_over_time_and_simulation_take_the_block():
    graph = _graph([_identical("series", 2)], [("input", "p"), ("p", "output")])
    exact = ra.exact_availability(graph, horizon=500.0)
    assert exact["status"] == "ok"
    sim = ra.analyze_availability(graph, n_simulations=200, t_simulation=2000.0)
    assert sim["simulated"]


def _sub_graph(**extra):
    """A pump set: two pumps side by side (each repaired on its own) then a motor."""
    return _graph([_unit("pa", "Pump A"), _unit("pb", "Pump B"), _unit("m", "Motor"),
                   {"id": "j", "type": "knode", "data": {"n": 1, "k": 2}}],
                  [("input", "pa"), ("input", "pb"), ("pa", "j"), ("pb", "j"), ("j", "m"), ("m", "output")],
                  **extra)


def _resolver(subs):
    def resolve_model(model_id):
        if str(model_id).startswith("rbd:"):
            sub = subs.get(model_id[4:])
            return {"graph": copy.deepcopy(sub)} if sub is not None else None
        return None
    return resolve_model


def _sub_node(nid, label="Pump set"):
    return {"id": nid, "type": "subsystem", "data": {"label": label, "rbd": {"id": "set", "name": "Pump set"}}}


def test_subsystem_block_matches_the_hand_figure_and_can_be_used_twice():
    one_set = (1 - (1 - A) ** 2) * A  # 0.901578
    resolve = _resolver({"set": _sub_graph()})
    single = _graph([_sub_node("s1")], [("input", "s1"), ("s1", "output")])
    assert _steady(single, resolve) == pytest.approx(one_set, rel=1e-9)
    # Two lines, each its own pump set (one saved sub-system used twice), either one enough.
    twice = _graph([_sub_node("s1", "Line 1"), _sub_node("s2", "Line 2"), {"id": "j", "type": "knode",
                                                                          "data": {"n": 1, "k": 2}}],
                   [("input", "s1"), ("input", "s2"), ("s1", "j"), ("s2", "j"), ("j", "output")])
    res = ra.analyze_availability(twice, resolve_model=resolve, simulate=False)
    assert res["steady_state_availability"] == pytest.approx(1 - (1 - one_set) ** 2, rel=1e-9)
    drawn = rx.expand(twice, resolve)
    labels = {(n.get("data") or {}).get("label") for n in drawn["nodes"]}
    assert {"Line 1 › Pump A", "Line 2 › Pump A", "Line 2 › Motor"} <= labels
    assert len({n["id"] for n in drawn["nodes"]}) == len(drawn["nodes"])


def test_subsystem_in_validation_names_its_inner_blocks():
    sub = _sub_graph()
    sub["nodes"][3]["data"].pop("repair")  # Pump B without a repair time
    graph = _graph([_sub_node("s1")], [("input", "s1"), ("s1", "output")])
    errors = ra.validate_graph(graph, resolve_subsystem=lambda _id: copy.deepcopy(sub))["errors"]
    assert any("Pump set › Pump B" in e and "repair" in e for e in errors)
    assert ra.validate_graph(graph, resolve_subsystem=lambda _id: _sub_graph())["errors"] == []


@pytest.mark.parametrize("change, words", [
    (lambda g: g.update(repairable=False), "non-repairable diagram"),
    (lambda g: g.update(repair_crews={"crews": 1}), "repair crews"),
])
def test_subsystem_refusals(change, words):
    sub = _sub_graph()
    change(sub)
    graph = _graph([_sub_node("s1")], [("input", "s1"), ("s1", "output")])
    with pytest.raises(ra.AnalysisError, match=words):
        ra.analyze_availability(graph, resolve_model=_resolver({"set": sub}), simulate=False)


def test_subsystem_without_a_resolver_says_so():
    graph = _graph([_sub_node("s1")], [("input", "s1"), ("s1", "output")])
    with pytest.raises(ra.AnalysisError, match="Pump set"):
        ra.analyze_availability(graph, simulate=False)


def test_loadshare_is_refused_saying_why():
    ls = {"id": "ls", "type": "loadshare", "data": {"label": "Fans", "units": 2, "k": 1, "load": 10}}
    graph = _graph([ls], [("input", "ls"), ("ls", "output")])
    with pytest.raises(ra.AnalysisError, match="load-sharing block, which a repairable diagram can't take yet"):
        ra.analyze_availability(graph, simulate=False)
    assert any("load-sharing" in e for e in ra.validate_graph(graph)["errors"])


def test_saved_result_key_follows_the_subsystem(monkeypatch):
    graph = _graph([_sub_node("s1")], [("input", "s1"), ("s1", "output")])
    saved = {"set": _sub_graph()}

    class Doc:
        def __init__(self, g):
            self.graph, self.name = g, "Pump set"

    monkeypatch.setattr(rbds_service, "get_rbd", lambda db, rid, owner: Doc(saved[rid]) if rid in saved else None)
    before = rbds_service.model_fingerprints(object(), graph, "u1")
    saved["set"]["nodes"][2]["data"]["repair"] = _exp(0.2)
    after = rbds_service.model_fingerprints(object(), graph, "u1")
    assert before["rbd:set"] and before != after


def test_saved_subsystem_through_the_api(client):
    """The app's Calculate: a saved repairable pump set used as a block resolves in the user's
    scope, validates and gives the hand figure; an edit to the pump set changes the answer."""
    from backend.tests.test_availability_paid import PRO

    client.act_as(PRO)  # two saved diagrams: past the free plan's cap
    sub_id = client.post("/api/rbds", json={"name": "Pump set", "graph": _sub_graph()}).json()["id"]
    node = {**_sub_node("s1"), "data": {"label": "Pump set", "rbd": {"id": sub_id, "name": "Pump set"}}}
    graph = _graph([node], [("input", "s1"), ("s1", "output")])
    check = client.post("/api/rbds/validate", json={"graph": graph}).json()
    assert check["valid"], check["errors"]
    saved = client.post("/api/rbds", json={"name": "Station", "graph": graph})
    assert saved.status_code == 200, saved.text
    parent = saved.json()["id"]
    got = client.post("/api/rbds/analyze", json={"graph": graph, "rbd_id": parent, "simulate": False})
    assert got.status_code == 200, got.text
    assert got.json()["steady_state_availability"] == pytest.approx((1 - (1 - A) ** 2) * A, rel=1e-9)
    sub = _sub_graph()
    sub["nodes"][4]["data"]["repair"] = _exp(0.2)  # the motor is repaired twice as fast
    client.post("/api/rbds", json={"id": sub_id, "name": "Pump set", "graph": sub})
    again = client.post("/api/rbds/analyze", json={"graph": graph, "rbd_id": parent, "simulate": False}).json()
    assert again["steady_state_availability"] == pytest.approx((1 - (1 - A) ** 2) * (0.2 / 0.21), rel=1e-9)


def test_python_export_draws_out_n_identical_blocks():
    """DSC-J09: a repairable diagram with a 'parallel' n=3 and a 'series' n=2 block is analysed
    as the drawn-out diagram, so Download as Python writes that diagram, not a stopping placeholder."""
    from backend.services import rbd_export

    graph = _graph([_identical("parallel", 3), {**_unit("c", "Controller"), "type": "series",
                                                 "data": {**_unit("c", "Controller")["data"], "n": 2}}],
                   [("input", "p"), ("p", "c"), ("c", "output")])
    text = rbd_export.to_python(graph, "pumps")
    compile(text, "pumps.py", "exec")
    assert "doesn't support in repairable" not in text
    assert "placeholder - this block raises" not in text
    for label in ("Pumps 1", "Pumps 2", "Pumps 3", "Controller 1", "Controller 2"):
        assert f"# {label} (life)" in text


def test_structure_summary_with_api_end_ids():
    """DSC-J09: the API's graph form names its ends "in" and "out"; two count blocks in series
    are series-parallel, not "Not series-parallel (e.g. a bridge)"."""
    from backend.mcp_server import _structure_summary

    graph = {"repairable": True, "nodes": [
        {"id": "in", "type": "input"}, {"id": "out", "type": "output"},
        {"id": "pumps", "type": "parallel", "data": {"label": "Pump", "n": 3}},
        {"id": "ctl", "type": "series", "data": {"label": "Controller", "n": 2}}],
        "edges": [{"source": "in", "target": "pumps"}, {"source": "pumps", "target": "ctl"},
                  {"source": "ctl", "target": "out"}]}
    assert _structure_summary(graph) == "Pump ×3 (parallel) → Controller ×2 (series)"
