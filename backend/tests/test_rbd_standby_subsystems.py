"""Duty/standby sub-systems from the product structure (planning #1143): two pump sets (a pump and
a motor each, each set a diagram of its own), one running and one on cold standby, are one standby
block whose units are the whole sets, switched in whole. Before, they were drawn as an active 1-of-2
vote, which counts the standby set as running (and wearing) from the start.

Hand check (exponential lives, so the standby has a closed form):
  pump set rate  λs = 1/13,500 + 1/40,000 = 9.9074e-5 per hour (pump and motor in series)
  valve          R_v(4,000) = exp(-4,000/90,000) = 0.95653
  cold standby of two sets: Erlang(2, λs), R = exp(-λs t)(1 + λs t) = 0.67280 × 1.39630 = 0.93943
  system         0.93943 × 0.95653 = 0.8986   (the active vote gave [1 - (1 - 0.67280)²] × 0.95653 = 0.8541)
"""

import math

import pytest

from backend.maintenance import rbd_derive
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import rbd_analysis as ra
from backend.services import rbd_repairable_expand
from backend.services.rbd_graph import compact_graph, normalize_graph

ORG = "org-standby-subs"
T = 4000.0
PUMP, MOTOR, VALVE = 1 / 13500, 1 / 40000, 1 / 90000


def _exp(rate):
    return {"distribution_id": "exponential", "params": [{"name": "failure_rate", "value": rate}]}


def _set_graph(x, repairable=False):
    """A pump set: its pump and motor in series."""
    rep = {"repair": _exp(1 / 24)} if repairable else {}
    g = normalize_graph({"unit": "hours", "nodes": [
        {"id": "in", "type": "input"}, {"id": "out", "type": "output"},
        {"id": "p", "type": "component", "label": f"Pump {x}", "model": _exp(PUMP), **rep},
        {"id": "m", "type": "component", "label": f"Motor {x}", "model": _exp(MOTOR), **rep}],
        "edges": [{"source": "in", "target": "p"}, {"source": "p", "target": "m"}, {"source": "m", "target": "out"}]})
    if repairable:
        g["repairable"] = True
    return g


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


def _station(m, standby="cold"):
    st = m.create_position("Booster station")["id"]
    sa = m.create_position("Pump set A", parent_id=st)["id"]
    sb = m.create_position("Pump set B", parent_id=st)["id"]
    m.create_position("Discharge valve", parent_id=st)
    m.create_group("Pump sets", [sa, sb], mode="standby", standby=standby)
    subs = {"Pump set A": "subA", "Pump set B": "subB"}

    def block(c):
        if c["name"] in subs:
            return {"subsystem_rbd_id": subs[c["name"]]}, None
        return {"model": _exp(VALVE)}, None

    built = rbd_derive.build(m, st, block_model=block, unit="hours")
    return built


def _resolver(repairable=False):
    graphs = {"subA": _set_graph("A", repairable), "subB": _set_graph("B", repairable)}

    def resolve_model(mid):
        if isinstance(mid, str) and mid.startswith("rbd:"):
            return {"graph": graphs[mid[4:]], "name": mid[4:]}
        return None

    return graphs, resolve_model


def test_duty_and_standby_pump_sets_are_one_standby_block_of_the_sets(m):
    built = _station(m)
    nodes = built["graph"]["nodes"]
    assert not any(n["type"] == "knode" for n in nodes)
    (sb,) = [n for n in nodes if n["type"] == "standby"]
    assert sb["model"] == {"kind": "subsystem", "rbd": {"id": "subA", "name": "Pump set A"}}
    assert sb["standbyModel"] == {"kind": "subsystem", "rbd": {"id": "subB", "name": "Pump set B"}}
    assert (sb["k"], sb["spares"], sb["dormancy"]) == (1, 1, 0.0)
    assert any("sub-systems, each switched in whole" in n for n in built["notes"])
    assert not any("counts every member as running" in n for n in built["notes"])
    assert built["redundancy"][0]["drawn"] == "standby"


def test_cold_standby_of_pump_sets_matches_the_hand_check(m):
    graphs, resolve_model = _resolver()
    graph = normalize_graph(_station(m)["graph"])
    out = ra.analyze(graph, resolve_subsystem=lambda sid: graphs.get(sid), resolve_model=resolve_model,
                     at_times=[T])
    ls = PUMP + MOTOR
    r_set = math.exp(-ls * T)
    cold = r_set * (1 + ls * T)
    valve = math.exp(-VALVE * T)
    assert cold * valve == pytest.approx(0.8986, abs=1e-4)
    assert out["at"]["sf"][0] == pytest.approx(cold * valve, rel=1e-4)
    # Not the active 1-of-2 vote it was drawn as before.
    assert out["at"]["sf"][0] - (1 - (1 - r_set) ** 2) * valve > 0.04
    # MTTF: two sets' lives in turn (2/λs, exponential) then the valve alongside; checked loosely
    # against the series of Erlang and exponential: E[min(Erlang(2, λs), Exp(λv))].
    lv = VALVE
    mttf = (1 / (ls + lv)) * (1 + ls / (ls + lv))
    assert out["mttf"] == pytest.approx(mttf, rel=2e-3)


def test_the_saved_form_round_trips_and_validates(m):
    graphs, _ = _resolver()
    graph = normalize_graph(_station(m)["graph"])
    again = normalize_graph(compact_graph(graph))
    sb = next(n for n in again["nodes"] if n["type"] == "standby")
    assert sb["data"]["model"]["kind"] == "subsystem" and sb["data"]["model"]["rbd"]["id"] == "subA"
    assert ra.validate_graph(graph, resolve_subsystem=lambda sid: graphs.get(sid))["valid"]


def test_a_component_cannot_take_a_whole_diagram_as_its_model():
    from backend.services.rbd_graph import GraphError

    with pytest.raises(GraphError, match="sub-system block"):
        normalize_graph({"nodes": [{"id": "in", "type": "input"}, {"id": "out", "type": "output"},
                                   {"id": "c", "type": "component", "label": "C",
                                    "model": {"kind": "subsystem", "subsystem_rbd_id": "x"}}],
                         "edges": [{"source": "in", "target": "c"}, {"source": "c", "target": "out"}]})


def test_on_a_repairable_diagram_the_sets_take_turns(m):
    graphs, resolve_model = _resolver(repairable=True)
    graph = normalize_graph(_station(m)["graph"])
    graph["repairable"] = True
    for n in graph["nodes"]:
        if n["type"] == "component":
            n["data"]["repair"] = normalize_graph({"nodes": [{"id": "x", "type": "component", "label": "x",
                                                              "model": _exp(1)}], "edges": []}
                                                  )["nodes"][0]["data"]["model"] | {"source": "params"}
            n["data"]["repair"]["params"] = [{"name": "failure_rate", "value": 1 / 8}]
    turns = rbd_repairable_expand.standby_as_turns(graph)
    vote = next(n for n in turns["nodes"] if n["type"] == "knode")
    assert (vote["data"]["n"], vote["data"]["k"]) == (1, 2)
    assert sorted((n["data"]["label"], n["data"]["duty"]) for n in turns["nodes"] if n["type"] == "subsystem") == [
        ("Pump set A", 0.5), ("Pump set B", 0.5)]
    out = ra.analyze_availability(graph, resolve_model=resolve_model, simulate=False)
    assert 0.99 < out["steady_state_availability"] < 1.0


def test_download_as_python_switches_the_sets_in_whole(m, tmp_path):
    import numpy as np

    from backend.services import rbd_export
    from backend.tests.test_rbd_export import _run

    graphs, _ = _resolver()
    graph = normalize_graph(_station(m)["graph"])
    code = rbd_export.to_python(graph, "Booster station", resolve_subsystem=graphs.get)
    assert "StandbyModel(" in code and "placeholder" not in code.lower()
    res, _ = _run(code, tmp_path)
    rbd, *_ = ra._build_rbd(graph, graphs.get)
    t = np.array(res["curve"]["t"])
    np.testing.assert_allclose(res["curve"]["sf"], rbd.sf(t), atol=1e-9)
