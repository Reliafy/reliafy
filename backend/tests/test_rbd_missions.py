"""Phased missions and undirected networks (#160), checked against
RePyability's ``PhasedMission`` and ``Network`` called directly."""

import json

import mongomock
import numpy as np
import pytest
import surpyval as surv
from repyability import Network, NonRepairableRBD, PhasedMission
from repyability.rbd.helper_classes import PerfectReliability

from backend.services import rbd_graph, rbd_network, rbd_phases, rbds
from backend.services import rbd_analysis as ra
from backend.services.rbd_analysis import AnalysisError
from backend.tests.test_mcp import _call, _err, _ok, env  # noqa: F401 - env is a fixture
from backend.tests.test_mcp import A as MCP_A
from backend.tests.test_rbd_export import _run


def _exp(rate):
    return {"source": "params", "distribution": "Exponential", "distribution_id": "exponential",
            "params": [{"name": "failure_rate", "value": rate}]}


def _wb(alpha, beta):
    return {"source": "params", "distribution": "Weibull", "distribution_id": "weibull",
            "params": [{"name": "alpha", "value": alpha}, {"name": "beta", "value": beta}]}


def _node(nid, ntype="component", label=None, **data):
    return {"id": nid, "type": ntype, "position": {"x": 0, "y": 0}, "data": {"label": label or nid.upper(), **data}}


def _io():
    return [_node("input", "input", "Input"), _node("output", "output", "Output")]


def _e(a, b):
    return {"id": f"{a}-{b}", "source": a, "target": b}


ENGINE = surv.Exponential.from_params([0.01])
GEAR = surv.Weibull.from_params([100, 2])


def _aircraft(**phases):
    """Two engines voting into a junction, then the landing gear: both engines
    at take-off and landing, either in cruise, where the gear isn't needed."""
    graph = {
        "nodes": _io() + [_node("e1", model=_exp(0.01)), _node("e2", model=_exp(0.01)),
                          _node("k1", "knode", "Engines", n=1, k=2), _node("gear", model=_wb(100, 2))],
        "edges": [_e("input", "e1"), _e("input", "e2"), _e("e1", "k1"), _e("e2", "k1"), _e("k1", "gear"),
                  _e("gear", "output")],
        "unit": "Hours",
        "phases": [
            {"name": "Take-off", "duration": 0.1, "votes": {"k1": 2}},
            {"name": "Cruise", "duration": 5, "not_needed": ["gear"]},
            {"name": "Landing", "duration": 0.2, "votes": {"k1": 2}},
        ],
    }
    graph.update(phases)
    return graph


def _direct_aircraft():
    edges = [("input", "e1"), ("input", "e2"), ("e1", "k1"), ("e2", "k1"), ("k1", "gear"), ("gear", "output")]
    rel = {"e1": ENGINE, "e2": ENGINE, "k1": PerfectReliability, "gear": GEAR}
    io = {"input_node": "input", "output_node": "output"}
    both = NonRepairableRBD(edges, rel, k={"k1": 2}, **io)
    cruise_edges = [(a.replace("gear", "g~"), b.replace("gear", "g~")) for a, b in edges]
    cruise = NonRepairableRBD(cruise_edges, {**{k: v for k, v in rel.items() if k != "gear"},
                                             "g~": PerfectReliability}, k={"k1": 1}, **io)
    return PhasedMission([("Take-off", 0.1, both), ("Cruise", 5.0, cruise), ("Landing", 0.2, both)])


# ---------------------------------------------------------------------------
# Phased missions
# ---------------------------------------------------------------------------
def test_mission_matches_phased_mission_called_directly():
    out = rbd_phases.analyze_phases(_aircraft())
    direct = _direct_aircraft()
    assert out["method"] == "exact"
    assert out["reliability"] == pytest.approx(direct.reliability(), abs=1e-12)
    failing = direct.phase_failure_probabilities()
    assert [p["failure_probability"] for p in out["phases"]] == pytest.approx(list(failing.values()), abs=1e-12)
    # The reliability at each phase's end is what's left after the failures so far.
    assert [p["reliability_at_end"] for p in out["phases"]] == pytest.approx(
        list(1 - np.cumsum(list(failing.values()))), abs=1e-12)
    assert out["phases"][-1]["reliability_at_end"] == pytest.approx(out["reliability"], abs=1e-12)
    assert [p["end"] for p in out["phases"]] == pytest.approx([0.1, 5.1, 5.3])
    # Losing one engine in cruise (allowed) dooms the landing (needs both).
    assert out["riskiest"]["name"] == "Landing"
    assert sum(p["share"] for p in out["phases"]) == pytest.approx(1.0)


def test_a_block_not_needed_still_ages_through_the_phase():
    # One block, needed only in the second phase: it must survive both.
    graph = {"nodes": _io() + [_node("a", model=_wb(100, 2))], "edges": [_e("input", "a"), _e("a", "output")],
             "phases": [{"name": "Idle", "duration": 30, "not_needed": ["a"]}, {"name": "Run", "duration": 20}]}
    out = rbd_phases.analyze_phases(graph)
    assert out["phases"][0]["failure_probability"] == pytest.approx(0.0, abs=1e-15)
    assert out["reliability"] == pytest.approx(float(GEAR.sf(50.0)), abs=1e-12)


def test_one_phase_needing_everything_is_the_diagrams_reliability():
    graph = _aircraft(phases=[{"name": "All", "duration": 40}])
    rbd, *_ = ra._build_rbd({k: v for k, v in graph.items() if k != "phases"})
    out = rbd_phases.analyze_phases(graph)
    assert out["reliability"] == pytest.approx(float(rbd.sf(40.0)), abs=1e-12)


def test_pinned_and_repeated_blocks():
    nodes = _io() + [_node("a", model=_wb(100, 2)), _node("b", model=_wb(80, 3), state="working"),
                     _node("a2", label="A again", repeat_of="a")]
    graph = {"nodes": nodes, "edges": [_e("input", "a"), _e("a", "b"), _e("b", "a2"), _e("a2", "output")],
             "phases": [{"name": "One", "duration": 10}, {"name": "Two", "duration": 10, "not_needed": ["a"]}]}
    out = rbd_phases.analyze_phases(graph)
    # b is pinned working; a (and its copy) aren't needed in phase two but still age.
    assert out["phases"][0]["failure_probability"] == pytest.approx(float(GEAR.ff(10.0)), abs=1e-12)
    assert out["phases"][1]["failure_probability"] == pytest.approx(0.0, abs=1e-15)


def test_too_large_missions_are_simulated_and_say_so(monkeypatch):
    from repyability.rbd import phased_mission

    exact = rbd_phases.analyze_phases(_aircraft())
    monkeypatch.setattr(phased_mission, "MAX_NODES", 2)
    out = rbd_phases.analyze_phases(_aircraft())
    assert out["method"] == "simulated"
    assert out["interval"]["n_samples"] == rbd_phases.SIM_MISSIONS
    assert out["interval"]["lower"] < out["reliability"] < out["interval"]["upper"]
    assert out["reliability"] == pytest.approx(exact["reliability"], abs=0.01)
    assert "simulated" in out["method_reason"]


@pytest.mark.parametrize("change, words", [
    ({"phases": [{"name": "A", "duration": 1, "votes": {"k1": 3}}]}, "needs 3 working inputs"),
    ({"ccf_groups": [{"id": "g", "members": ["e1", "e2"], "beta": 0.1}]}, "common-cause"),
    ({"network": {"source": "input", "target": "output"}}, "not a network"),
    ({"phases": []}, "no phases"),
    ({"phases": [{"name": "A", "duration": -1}]}, "at least 0"),
])
def test_what_a_mission_cant_take_is_refused_in_plain_words(change, words):
    with pytest.raises(AnalysisError, match=words):
        rbd_phases.analyze_phases(_aircraft(**change))


def test_the_setting_is_cleaned_and_carried_by_the_graph_formats():
    raw = _aircraft(phases=[{"name": " Take-off ", "duration": "0.5", "not_needed": ["gear", "gear"],
                             "votes": {"k1": 2.0}}])
    norm = rbd_graph.normalize_graph(raw)
    assert norm["phases"] == [{"name": "Take-off", "duration": 0.5, "not_needed": ["gear"], "votes": {"k1": 2}}]
    assert rbd_graph.compact_graph(norm)["phases"] == norm["phases"]
    with pytest.raises(rbd_graph.GraphError, match="two phases"):
        rbd_graph.normalize_graph(_aircraft(phases=[{"name": "A", "duration": 1}, {"name": "a", "duration": 2}]))


def test_validation_warns_about_phases_but_the_diagram_stays_valid():
    graph = _aircraft(phases=[{"name": "A", "duration": 1, "not_needed": ["gone"], "votes": {"k1": 3}}])
    check = rbds.validate_graph(mongomock.MongoClient()["t"], graph, "u")
    assert check["valid"]
    assert any("gone" in w for w in check["warnings"])
    assert any("needs 3 working inputs" in w for w in check["warnings"])


# ---------------------------------------------------------------------------
# Networks
# ---------------------------------------------------------------------------
def _bridge(**extra):
    """The bridge, undirected: A and B out of Input, C across, D and E in."""
    nodes = _io() + [_node(n, model=_wb(100, 2)) for n in ("a", "b", "c", "d", "e")]
    # Directions drawn every which way: a network ignores them.
    edges = [_e("input", "a"), _e("b", "input"), _e("a", "c"), _e("b", "c"), _e("c", "d"), _e("c", "e"),
             _e("a", "d"), _e("e", "b"), _e("d", "output"), _e("e", "output")]
    graph = {"nodes": nodes, "edges": edges, "unit": "Hours", "network": {"source": "input", "target": "output"}}
    graph.update(extra)
    return graph


def _direct_bridge(source="input", target="output"):
    pairs = [("input", "a"), ("b", "input"), ("a", "c"), ("b", "c"), ("c", "d"), ("c", "e"), ("a", "d"),
             ("e", "b"), ("d", "output"), ("e", "output")]
    links = {f"l{i}": (a, b, PerfectReliability) for i, (a, b) in enumerate(pairs)}
    return Network(links, source, target, nodes={n: GEAR for n in "abcde"})


def test_network_matches_network_called_directly():
    out = rbd_network.analyze_network(_bridge(), t=40.0, at_times=[10.0, 60.0])
    net = _direct_bridge()
    assert out["method"] == "exact"
    assert out["reliability"] == pytest.approx(float(net.sf(40.0)), abs=1e-12)
    assert out["at"]["sf"] == pytest.approx(list(net.sf(np.array([10.0, 60.0]))), abs=1e-12)
    assert out["mttf"] == pytest.approx(net.mean(), rel=1e-9)
    importance = {r["id"]: r["birnbaum"] for r in out["importance"]}
    direct = net.birnbaum_importance(40.0)
    assert importance == pytest.approx({n: abs(float(direct[n])) for n in "abcde"}, abs=1e-12)
    assert out["importance"][0]["birnbaum"] >= out["importance"][-1]["birnbaum"]
    assert out["curve"]["sf"] == pytest.approx(list(net.sf(np.array(out["curve"]["t"]))), abs=1e-12)


def _lines(pairs, **network):
    """Lines between named points: each line a block, each point a junction."""
    points = sorted({p for pair in pairs for p in pair.split("-")})
    nodes = _io() + [_node(pair, model=_wb(20, 1)) for pair in pairs] \
        + [{"id": p, "type": "knode", "data": {"n": 1, "label": p}} for p in points]
    edges = [_e(pair.split("-")[0], pair) for pair in pairs] + [_e(pair, pair.split("-")[1]) for pair in pairs]
    return {"nodes": nodes, "edges": edges, "unit": "Years", "network": network}


def test_every_group_that_parts_a_small_network_is_listed():
    """Seven lines from S to H: two pairs, two threes and two fours part them, by hand; no line alone does."""
    out = rbd_network.analyze_network(_lines(["S-A", "S-B", "A-B", "A-C", "B-C", "A-H", "C-H"], source="S", target="H"), t=1.0)
    cuts = out["cut_sets"]
    assert cuts["n"] == 6 and cuts["up_to"] is None
    assert [sorted(s) for s in cuts["sets"]] == [
        ["S-A", "S-B"], ["A-H", "C-H"], ["A-B", "B-C", "S-A"], ["A-C", "A-H", "B-C"],
        ["A-B", "A-C", "C-H", "S-A"], ["A-B", "A-C", "A-H", "S-B"]]


def test_a_larger_network_says_how_many_together_were_looked_for():
    ring = [f"P{i}-P{(i + 1) % 20}" for i in range(20)]
    cuts = rbd_network.analyze_network(_lines(ring, terminals="all"), t=1.0)["cut_sets"]
    assert cuts["up_to"] == 3 and cuts["n"] == 20 * 19 / 2 and {len(s) for s in cuts["sets"]} == {2}


def test_default_time_is_where_the_connection_is_about_90_percent():
    out = rbd_network.analyze_network(_bridge())
    assert out["t_given"] is False
    assert out["reliability"] == pytest.approx(0.9, abs=0.02)


def test_direction_doesnt_matter_and_blocks_can_be_terminals():
    flipped = _bridge(edges=[_e(e["target"], e["source"]) for e in _bridge()["edges"]])
    assert rbd_network.analyze_network(flipped, t=40.0)["reliability"] == pytest.approx(
        rbd_network.analyze_network(_bridge(), t=40.0)["reliability"], abs=1e-12)
    out = rbd_network.analyze_network(_bridge(network={"source": "a", "target": "e"}), t=40.0)
    assert out["reliability"] == pytest.approx(float(_direct_bridge("a", "e").sf(40.0)), abs=1e-12)
    assert out["source"]["label"] == "A"


def test_too_large_networks_are_simulated_and_say_so(monkeypatch):
    from repyability import network

    exact = float(_direct_bridge().sf(40.0))
    monkeypatch.setattr(network, "MAX_STATES", 1)
    out = rbd_network.analyze_network(_bridge(), t=40.0)
    assert out["method"] == "simulated"
    assert out["reliability"] == pytest.approx(exact, abs=0.02)
    assert out["importance"] == []


@pytest.mark.parametrize("change, words", [
    ({"nodes": _io() + [_node("a", model=_wb(100, 2)), _node("k", "knode", "Vote", n=2, k=2)],
      "edges": [_e("input", "a"), _e("a", "k"), _e("k", "output")]}, "more than one working input"),
    ({"nodes": _io() + [_node("a", model=_wb(100, 2)), _node("a2", repeat_of="a")],
      "edges": [_e("input", "a"), _e("a", "a2"), _e("a2", "output")]}, "repeated block"),
    ({"ccf_groups": [{"id": "g", "members": ["a", "b"], "beta": 0.1}]}, "common-cause"),
    ({"repairable": True}, "non-repairable"),
    ({"network": {"source": "input", "target": "zz"}}, "isn't in the diagram"),
    ({"edges": [_e("input", "a"), _e("b", "output")]}, "No path"),
])
def test_what_a_network_cant_take_is_refused_in_plain_words(change, words):
    with pytest.raises(AnalysisError, match=words):
        rbd_network.analyze_network(_bridge(**change))


def _feed(junctions=True):
    """A feeder: seven lines (blocks, exponential, MTBF in years) between switching points A, B
    and C. With ``junctions`` each point is a junction the lines wire to; without, every pair of lines meeting
    at a point is joined directly (the clique the network needed before)."""
    mtbf = {"sa": 25, "sb": 20, "ab": 50, "ac": 16.6667, "bc": 33.3333, "ah": 14.2857, "ch": 20}
    at = {"A": ["sa", "ab", "ac", "ah"], "B": ["sb", "ab", "bc"], "C": ["ac", "bc", "ch"]}
    nodes = _io() + [_node(k, model=_exp(1 / v)) for k, v in mtbf.items()]
    edges = [_e("input", "sa"), _e("input", "sb"), _e("ah", "output"), _e("ch", "output")]
    for point, lines in at.items():
        if junctions:
            junction = _node(point, "knode", n=1, k=len(lines))
            junction["data"].pop("label")
            nodes.append(junction)
            edges += [_e(line, point) for line in lines]
        else:
            seen = {frozenset((e["source"], e["target"])) for e in edges}
            for a, b in ((a, b) for i, a in enumerate(lines) for b in lines[i + 1:]):
                if frozenset((a, b)) not in seen:
                    edges.append(_e(a, b))
    return {"nodes": nodes, "edges": edges, "unit": "Years", "network": {"source": "input", "target": "output"}}


def test_a_junction_is_a_point_where_lines_meet_in_a_network():
    """A junction joins every line wired to it and never fails, so the feed takes one link per line
    end, not one per pair of lines, and gives the same figure (the persona's own enumeration: 0.99466)."""
    with_junctions = rbd_network.analyze_network(_feed(), t=1.0)
    clique = rbd_network.analyze_network(_feed(junctions=False), t=1.0)
    assert with_junctions["reliability"] == pytest.approx(clique["reliability"], abs=1e-12)
    assert with_junctions["reliability"] == pytest.approx(0.99466, abs=5e-6)
    # Junctions never fail, so they have no importance; the lines rank as before (C-H first).
    assert [r["id"] for r in with_junctions["importance"]] == [r["id"] for r in clique["importance"]]
    assert with_junctions["importance"][0]["id"] == "ch"
    assert len(_feed()["edges"]) < len(_feed(junctions=False)["edges"])
    check = rbds.validate_graph(mongomock.MongoClient()["t"], _feed(), "u")
    assert check["valid"] and not check["errors"]


def test_a_junction_can_be_a_terminal_of_a_network():
    """NET-J03: a junction never fails, so it is a terminal as good as Input or Output. B to C in the
    feed, checked against every one of the 2**7 line states."""
    import itertools
    import math

    graph = _feed()
    graph["network"] = {"source": "B", "target": "C"}
    out = rbd_network.analyze_network(graph, t=1.0)
    mtbf = {"sa": 25, "sb": 20, "ab": 50, "ac": 16.6667, "bc": 33.3333, "ah": 14.2857, "ch": 20}
    lines = {"sa": ("S", "A"), "sb": ("S", "B"), "ab": ("A", "B"), "ac": ("A", "C"), "bc": ("B", "C"),
             "ah": ("A", "H"), "ch": ("C", "H")}
    total = 0.0
    for up in itertools.product((True, False), repeat=len(lines)):
        p, adj = 1.0, {}
        for (k, (a, b)), ok in zip(lines.items(), up):
            r = math.exp(-1.0 / mtbf[k])
            p *= r if ok else 1 - r
            if ok:
                adj.setdefault(a, set()).add(b)
                adj.setdefault(b, set()).add(a)
        seen, stack = {"B"}, ["B"]
        while stack:
            for nxt in adj.get(stack.pop(), ()):
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        total += p if "C" in seen else 0.0
    assert out["reliability"] == pytest.approx(total, abs=1e-9)
    assert out["source"]["id"] == "B" and out["target"]["id"] == "C"


def _ring(**network):
    """Five substations (junctions) on a ring of lines failing 0.05 times a year, with a chord Z1-Z3 at 0.08;
    Input and Output are on the diagram but unused."""
    lines = [(1, 2, 0.05), (2, 3, 0.05), (3, 4, 0.05), (4, 5, 0.05), (5, 1, 0.05), (1, 3, 0.08)]
    nodes, edges = _io() + [_node(f"Z{i}", "knode", n=1, k=2) for i in range(1, 6)], []
    for a, b, rate in lines:
        nodes.append(_node(f"l{a}{b}", model=_exp(rate)))
        edges += [_e(f"Z{a}", f"l{a}{b}"), _e(f"l{a}{b}", f"Z{b}")]
    return {"nodes": nodes, "edges": edges, "unit": "Years", "network": network}


def _all_joined(want) -> float:
    """The chance ``want`` are all joined after a year: every one of the ring's 2**6 line states."""
    import itertools
    import math

    lines = [(e["source"], f"Z{e['source'][2]}", 0.08 if e["source"] == "l13" else 0.05)
             for e in _ring()["edges"] if e["source"].startswith("l")]
    lines = [(f"Z{k[1]}", b, rate) for k, b, rate in lines]
    total = 0.0
    for up in itertools.product((True, False), repeat=len(lines)):
        p, group = 1.0, {f"Z{i}": f"Z{i}" for i in range(1, 6)}
        for (a, b, rate), ok in zip(lines, up):
            p *= math.exp(-rate) if ok else 1 - math.exp(-rate)
            if ok:
                old, new = group[a], group[b]
                group = {k: new if v == old else v for k, v in group.items()}
        total += p if len({group[z] for z in want}) == 1 else 0.0
    return total


def test_a_network_asks_whether_every_point_or_several_stay_connected():
    every = rbd_network.analyze_network(_ring(terminals="all"), t=1.0)
    assert every["reliability"] == pytest.approx(_all_joined([f"Z{i}" for i in range(1, 6)]), abs=1e-12)
    assert every["reliability"] == pytest.approx(0.98979, abs=5e-6)
    # Every junction, and not the Input and Output nobody wired in.
    assert [p["id"] for p in every["terminals"]] == ["Z1", "Z2", "Z3", "Z4", "Z5"]
    three = rbd_network.analyze_network(_ring(terminals=["Z1", "Z4", "Z2"]), t=1.0)
    assert three["reliability"] == pytest.approx(_all_joined(["Z1", "Z2", "Z4"]), abs=1e-12)
    pair = rbd_network.analyze_network(_ring(source="Z1", target="Z4"), t=1.0)
    # Each two of them on their own, the least likely first; two points have no such list.
    got = {(r["a"], r["b"]): r["reliability"] for r in every["pairs"]}
    assert len(got) == 10 and list(got.values()) == sorted(got.values()) and "pairs" not in pair
    for (a, b), value in got.items():
        assert value == pytest.approx(_all_joined([a, b]), abs=1e-12)
    # An Input wired straight to a point is that same point, counted once.
    marked = _ring(terminals="all")
    marked["edges"].append(_e("input", "Z1"))
    again = rbd_network.analyze_network(marked, t=1.0)
    assert len(again["terminals"]) == 5 and again["reliability"] == pytest.approx(every["reliability"], abs=1e-12)
    assert pair["reliability"] == pytest.approx(0.9947, abs=5e-5)
    assert pair["reliability"] == rbd_network.analyze_network(_ring(terminals=["Z1", "Z4"]), t=1.0)["reliability"]
    assert every["reliability"] < three["reliability"] < pair["reliability"]
    # What each line would add if it never failed, and its share of the times the points are parted.
    direct = {r["id"]: r for r in every["importance"]}["l13"]
    never = _ring(terminals="all")
    for n in never["nodes"]:
        if n["id"] == "l13":
            n["data"]["state"] = "working"
    sure = rbd_network.analyze_network(never, t=1.0)["reliability"]
    assert direct["improvement"] == pytest.approx(sure - every["reliability"], abs=1e-12)
    assert direct["criticality"] == pytest.approx(direct["improvement"] / (1 - every["reliability"]), rel=1e-9)
    # The lines that part them by failing together, never the connections drawn between them: Z4 and Z5 hang
    # on three lines in a row (3 pairs) and Z2 on two (1); one of each and Z1-Z3 are the threes.
    by_size = [len(s) for s in every["cut_sets"]["sets"]]
    assert by_size == [2] * 4 + [3] * 6 and every["cut_sets"]["n"] == 10
    from repyability import Network

    ends = {"L12": "Z1 Z2", "L23": "Z2 Z3", "L34": "Z3 Z4", "L45": "Z4 Z5", "L51": "Z5 Z1", "L13": "Z1 Z3"}
    lines = Network({k: (*v.split(), PerfectReliability) for k, v in ends.items()}, terminals="all")
    assert {frozenset(s) for s in every["cut_sets"]["sets"]} == lines.cut_sets()
    assert every["mttf"] and len(every["importance"]) == 6


def test_a_networks_points_are_checked_in_plain_words():
    cut = _ring(terminals="all")
    cut["edges"] = [e for e in cut["edges"] if "Z5" not in (e["source"], e["target"])]
    with pytest.raises(AnalysisError, match="“Z5” isn't connected to anything yet"):
        rbd_network.analyze_network(cut)
    apart = _ring(terminals="all")
    apart["edges"] = [e for e in apart["edges"] if e["target"] != "l45" and e["source"] != "l51"]
    with pytest.raises(AnalysisError, match="No path of connections joins “Z1” to “Z5”"):
        rbd_network.analyze_network(apart)
    with pytest.raises(AnalysisError, match="isn't in the diagram any more. Choose the points again"):
        rbd_network.analyze_network(_ring(terminals=["Z1", "Z2", "gone"]))
    # One ticked so far still saves; it's the calculation that asks for a second.
    one = rbd_graph.normalize_graph(_ring(terminals=["Z1"]))
    with pytest.raises(AnalysisError, match="at least two points"):
        rbd_network.analyze_network(one)
    assert not rbd_network.validate(one)["valid"]
    kept = rbd_graph.normalize_graph(_ring(terminals="all"))
    assert kept["network"]["terminals"] == "all"
    assert "all 5 points" in rbd_network.summary(kept)


def test_every_point_connected_leaves_as_python_and_json_and_comes_back(tmp_path):
    from backend.services import rbd_export, rbd_json
    from backend.services.rbd_import import import_file

    for asked in ("all", ["Z1", "Z4", "Z2"]):
        graph = rbd_graph.normalize_graph(_ring(terminals=asked))
        results, _ = _run(rbd_export.to_python(graph, "Ring"), tmp_path)
        app = rbd_network.analyze_network(graph)
        assert results["reliability"] == pytest.approx(app["reliability"], abs=1e-10)
        assert results["mean"] == pytest.approx(app["mttf"], rel=1e-9)
        text = rbd_json.to_json(rbd_json.to_document(graph, "Ring"))
        assert json.loads(text)["terminals"] == ([f"Z{i}" for i in range(1, 6)] if asked == "all" else asked)
        assert rbd_graph.normalize_graph(import_file(text.encode(), "x.json")[0].graph)["network"] == graph["network"]


def test_a_vote_node_in_a_network_is_named_as_the_user_sees_it():
    graph = _bridge(nodes=_bridge()["nodes"] + [_node("k3", "knode", n=2, k=2)],
                    edges=_bridge()["edges"] + [_e("a", "k3"), _e("k3", "output")])
    graph["nodes"][-1]["data"].pop("label")
    with pytest.raises(AnalysisError) as err:
        rbd_network.analyze_network(graph)
    assert "k3" not in str(err.value) and "voting node (2 of n)" in str(err.value).lower()


def test_python_export_of_a_network_with_junctions_runs_and_matches(tmp_path):
    from backend.services import rbd_export

    graph = _feed()
    results, _ = _run(rbd_export.to_python(graph, "Feed"), tmp_path)
    app = rbd_network.analyze_network(graph)
    assert results["reliability"] == pytest.approx(app["reliability"], abs=1e-10)


def test_block_diagram_analyses_refuse_a_network_and_validation_checks_it():
    with pytest.raises(AnalysisError, match="network"):
        ra.analyze(_bridge())
    db = mongomock.MongoClient()["t"]
    check = rbds.validate_graph(db, _bridge(), "u")
    assert check["valid"] and check["network"]
    bad = rbds.validate_graph(db, _bridge(edges=[_e("input", "a")]), "u")
    assert not bad["valid"]


def test_network_setting_is_carried_and_checked():
    norm = rbd_graph.normalize_graph({**_bridge(), "network": {"target": "e"}})
    assert norm["network"] == {"source": "input", "target": "e"}
    with pytest.raises(rbd_graph.GraphError, match="repairable"):
        rbd_graph.normalize_graph({**_bridge(), "repairable": True})


# ---------------------------------------------------------------------------
# Exports
# ---------------------------------------------------------------------------
def test_python_export_of_a_network_runs_and_matches(tmp_path):
    from backend.services import rbd_export

    graph = _bridge()
    results, _ = _run(rbd_export.to_python(graph, "Bridge"), tmp_path)
    app = rbd_network.analyze_network(graph)
    assert results["exact"] is True
    assert results["time"] == pytest.approx(app["t"], rel=1e-9)
    assert results["reliability"] == pytest.approx(app["reliability"], abs=1e-10)
    assert results["mean"] == pytest.approx(app["mttf"], rel=1e-9)
    assert results["importance"] == pytest.approx({r["id"]: r["birnbaum"] for r in app["importance"]}, abs=1e-10)


def test_python_export_of_a_phased_mission_runs_and_matches(tmp_path):
    from backend.services import rbd_export

    graph = _aircraft()
    code = rbd_export.to_python(graph, "Aircraft")
    assert "PhasedMission" in code
    results, proc = _run(code, tmp_path)
    app = rbd_phases.analyze_phases(graph)
    mission = results["phased_mission"]
    assert mission["method"] == "exact"
    assert mission["reliability"] == pytest.approx(app["reliability"], abs=1e-12)
    assert list(mission["phase_failure_probabilities"].values()) == pytest.approx(
        [p["failure_probability"] for p in app["phases"]], abs=1e-12)
    assert "Riskiest phase: Landing" in proc.stdout


def test_python_export_with_common_cause_leaves_the_mission_out_and_runs(tmp_path):
    from backend.services import rbd_export

    graph = _aircraft(ccf_groups=[{"id": "g", "members": ["e1", "e2"], "beta": 0.1}])
    code = rbd_export.to_python(graph, "Aircraft")
    assert "PhasedMission(" not in code
    results, _ = _run(code, tmp_path)
    assert "phased_mission" not in results


def test_json_round_trips_networks_and_phases():
    from backend.services import rbd_json
    from backend.services.rbd_import import RbdImportError, import_file

    for graph in (rbd_graph.normalize_graph(_bridge()), rbd_graph.normalize_graph(_aircraft())):
        text = rbd_json.to_json(rbd_json.to_document(graph, "Round trip"))
        back = rbd_graph.normalize_graph(import_file(text.encode(), "x.json")[0].graph)
        assert back.get("network") == graph.get("network")
        assert back.get("phases") == graph.get("phases")
    doc = json.loads(rbd_json.to_json(rbd_json.to_document(rbd_graph.normalize_graph(_bridge()), "Net")))
    assert doc["type"] == "Network" and doc["source"] == "input" and len(doc["nodes"]) == 5
    doc["target"] = "a"
    with pytest.raises(RbdImportError, match="changed after Reliafy wrote it"):
        import_file(json.dumps(doc).encode(), "x.json")


# ---------------------------------------------------------------------------
# API and MCP
# ---------------------------------------------------------------------------
@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(db, "_db", mongomock.MongoClient()["reliafy_test"])
    monkeypatch.setattr(db, "_simulated", True)
    app.dependency_overrides[get_current_user] = lambda: {"uid": "u-missions", "email": "m@example.org"}
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def test_api_endpoints(client):
    r = client.post("/api/rbds/phases", json={"graph": _aircraft()})
    assert r.status_code == 200, r.text
    assert r.json()["riskiest"]["name"] == "Landing"
    r = client.post("/api/rbds/network", json={"graph": _bridge(), "t": 40})
    assert r.status_code == 200, r.text
    assert r.json()["reliability"] == pytest.approx(float(_direct_bridge().sf(40.0)), abs=1e-12)
    # A 2-of-2 vote has no meaning in a network (a junction, 1 of n, is a point where lines meet).
    voting = _aircraft()
    next(n for n in voting["nodes"] if n["id"] == "k1")["data"]["n"] = 2
    assert client.post("/api/rbds/network", json={"graph": voting}).status_code == 422
    assert client.post("/api/rbds/analyze", json={"graph": _bridge()}).status_code == 422


def _compact(graph):
    return rbd_graph.compact_graph(rbd_graph.normalize_graph(graph))


def test_mcp_create_and_analyze_a_network(env):
    compact = _compact(_bridge())
    out = _ok(_call(env.token[MCP_A], "change", {"action": "rbd_create",
        "name": "Ring main", "unit": "Hours", "nodes": compact["nodes"], "edges": compact["edges"],
        "network": {"source": "input", "target": "output"}}))
    assert out["structure_summary"].startswith("Network (undirected)")
    res = _ok(_call(env.token[MCP_A], "analyse", {"action": "rbd", "rbd_id": out["id"], "times": [40]}))
    assert res["kind"] == "network" and res["method"] == "exact"
    assert res["reliability_at"][0]["reliability"] == pytest.approx(float(_direct_bridge().sf(40.0)), abs=1e-12)
    edited = _ok(_call(env.token[MCP_A], "change", {"action": "rbd_edit", "rbd_id": out["id"], "ops": [
        {"op": "set", "network": {"source": "a", "target": "e"}}]}))
    assert "between a and e" in " ".join(edited["applied"])
    ring = _compact(_ring())
    made = _ok(_call(env.token[MCP_A], "change", {"action": "rbd_create", "name": "Ring", "unit": "Years",
        "nodes": ring["nodes"], "edges": ring["edges"], "network": {"terminals": "all"}}))
    every = _ok(_call(env.token[MCP_A], "analyse", {"action": "rbd", "rbd_id": made["id"], "times": [1]}))
    assert every["reliability_at"][0]["reliability"] == pytest.approx(0.98979, abs=5e-6)
    assert every["terminals"] == ["Z1", "Z2", "Z3", "Z4", "Z5"]
    some = _ok(_call(env.token[MCP_A], "change", {"action": "rbd_edit", "rbd_id": made["id"], "ops": [
        {"op": "set", "network": {"terminals": ["Z1", "Z2", "Z4"]}}]}))
    assert "joining Z1, Z2, Z4" in " ".join(some["applied"])
    assert "network" in _err(_call(env.token[MCP_A], "change", {"action": "rbd_create",
        "name": "x", "nodes": compact["nodes"], "edges": compact["edges"], "repairable": True,
        "network": {}}))


def test_mcp_create_with_phases_then_analyze_and_edit(env):
    compact = _compact({k: v for k, v in _aircraft().items() if k != "phases"})
    out = _ok(_call(env.token[MCP_A], "change", {"action": "rbd_create",
        "name": "Flight", "unit": "Hours", "nodes": compact["nodes"], "edges": compact["edges"],
        "phases": _aircraft()["phases"]}))
    res = _ok(_call(env.token[MCP_A], "analyse", {"action": "rbd", "rbd_id": out["id"]}))
    mission = res["phased_mission"]
    assert mission["mission_reliability"] == pytest.approx(_direct_aircraft().reliability(), abs=1e-12)
    assert mission["riskiest_phase"] == "Landing"
    edited = _ok(_call(env.token[MCP_A], "change", {"action": "rbd_edit", "rbd_id": out["id"], "ops": [
        {"op": "set", "phases": [{"name": "Only", "duration": 3}]}]}))
    assert "phased mission set (Only)" in " ".join(edited["applied"])
    res = _ok(_call(env.token[MCP_A], "analyse", {"action": "rbd", "rbd_id": out["id"], "summary_only": True}))
    assert [p["name"] for p in res["phased_mission"]["phases"]] == ["Only"]
    got = _ok(_call(env.token[MCP_A], "get", {"kind": "rbd", "id": out["id"]}))
    assert json.dumps(got).count("Only") >= 1


# ---------------------------------------------------------------------------
# As of now: the mission flies from the blocks' ages (report 2f6afe01efcc)
# ---------------------------------------------------------------------------
def _one_block(**extra):
    return {"nodes": _io() + [_node("a", model=_wb(100, 2))], "edges": [_e("input", "a"), _e("a", "output")],
            "phases": [{"name": "Out", "duration": 10}, {"name": "Back", "duration": 10}], **extra}


def test_a_mission_from_a_blocks_age_is_conditioned_on_it():
    new = rbd_phases.analyze_phases(_one_block())
    assert new["reliability"] == pytest.approx(float(GEAR.sf(20.0)), abs=1e-12)
    aged = rbd_phases.analyze_phases(_one_block(), current_state={"a": {"age": 80}})
    want = float(GEAR.sf(100.0) / GEAR.sf(80.0))
    assert aged["reliability"] == pytest.approx(want, abs=1e-12)
    assert aged["phases"][0]["reliability_at_end"] == pytest.approx(float(GEAR.sf(90.0) / GEAR.sf(80.0)), abs=1e-12)
    assert aged["current_state"] == {"a": {"age": 80.0}}
    assert aged["notes"][0] == rbd_phases.AS_OF_NOW_NOTE
    failed = rbd_phases.analyze_phases(_one_block(), current_state={"a": {"failed": True}})
    assert failed["reliability"] == pytest.approx(0.0, abs=1e-12)


def test_an_aged_block_on_standby_alone_is_needed_at_once_and_runs():
    # A18: a block on standby with nothing to back up is needed from the start, so it runs the whole
    # 50 h from its age (the old stand-in paused it for 30 h). Weibull on standby: simulated (Pro).
    from backend.services import rbd_standby

    graph = _one_block(phases=[{"name": "Wait", "duration": 30, "standby": ["a"]}, {"name": "Run", "duration": 20}])
    with rbd_standby.simulation("run"):
        out = rbd_phases.analyze_phases(graph, current_state={"a": {"age": 50}})
    assert out["method"] == "simulated"
    assert out["reliability"] == pytest.approx(float(GEAR.sf(100.0) / GEAR.sf(50.0)), abs=0.01)
    assert out["reliability"] < float(GEAR.sf(70.0) / GEAR.sf(50.0))


def test_mcp_phased_mission_uses_current_state(env):
    compact = _compact({k: v for k, v in _aircraft().items() if k != "phases"})
    out = _ok(_call(env.token[MCP_A], "change", {"action": "rbd_create",
        "name": "Flight aged", "unit": "Hours", "nodes": compact["nodes"], "edges": compact["edges"],
        "phases": _aircraft()["phases"]}))
    new = _ok(_call(env.token[MCP_A], "analyse", {"action": "rbd", "rbd_id": out["id"], "summary_only": True}))
    aged = _ok(_call(env.token[MCP_A], "analyse", {"action": "rbd", "rbd_id": out["id"], "summary_only": True,
                                                    "current_state": {"gear": {"age": 90}}}))
    assert aged["phased_mission"]["mission_reliability"] < new["phased_mission"]["mission_reliability"] - 0.01


def test_api_phases_take_current_state(client):
    r = client.post("/api/rbds/phases", json={"graph": _one_block(), "current_state": {"a": {"age": 80}}})
    assert r.status_code == 200, r.text
    assert r.json()["reliability"] == pytest.approx(float(GEAR.sf(100.0) / GEAR.sf(80.0)), abs=1e-12)


def test_mcp_rbd_mission_uses_current_state(env):
    """analyse rbd_mission (a named mission, and the list of every mission) takes current_state too."""
    compact = _compact({k: v for k, v in _one_block().items() if k != "phases"})
    out = _ok(_call(env.token[MCP_A], "change", {"action": "rbd_create", "name": "Aged mission", "unit": "Hours",
                                                  "nodes": compact["nodes"], "edges": compact["edges"],
                                                  "phases": _one_block()["phases"]}))
    args = {"action": "rbd_mission", "rbd_id": out["id"], "mission_id": "mission"}
    new = _ok(_call(env.token[MCP_A], "analyse", args))["result"]
    assert new["mission_reliability"] == pytest.approx(float(GEAR.sf(20.0)), abs=1e-9)
    assert rbd_phases.AS_OF_NOW_NOTE not in new["notes"]
    aged = _ok(_call(env.token[MCP_A], "analyse", {**args, "current_state": {"a": {"age": 80}}}))["result"]
    assert aged["mission_reliability"] == pytest.approx(float(GEAR.sf(100.0) / GEAR.sf(80.0)), abs=1e-9)
    assert aged["notes"][0] == rbd_phases.AS_OF_NOW_NOTE
    failed = _ok(_call(env.token[MCP_A], "analyse", {**args, "current_state": {"a": {"failed": True}}}))["result"]
    assert failed["mission_reliability"] == pytest.approx(0.0, abs=1e-12)
    every = _ok(_call(env.token[MCP_A], "analyse", {"action": "rbd_mission", "rbd_id": out["id"],
                                                     "current_state": {"a": {"age": 80}}}))
    assert every["missions"][0]["mission_reliability"] == pytest.approx(aged["mission_reliability"], abs=1e-9)
    assert every["note"] == rbd_phases.AS_OF_NOW_NOTE
