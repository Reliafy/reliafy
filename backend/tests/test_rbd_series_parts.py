"""The parts a diagram has in series, each with its reliability: their product is the system's
(backend/services/rbd_analysis/stages.py)."""

import math

import numpy as np
import pytest

from backend.services import rbd_analysis


def _block(nid, label, rate, **data):
    return {"id": nid, "type": data.pop("type", "component"), "data": {
        "label": label, "model": {"distribution_id": "exponential", "distribution": "Exponential", "unit": "Hours",
                                  "params": [{"name": "failure_rate", "value": rate}]}, **data}}


def _graph(nodes, wires, **more):
    ends = [{"id": "in", "type": "input", "data": {}}, {"id": "out", "type": "output", "data": {}}]
    return {"unit": "Hours", "nodes": [*ends, *nodes],
            "edges": [{"id": f"e{i}", "source": a, "target": b} for i, (a, b) in enumerate(wires)], **more}


def _vote(nid, n, label=None):
    return {"id": nid, "type": "knode", "data": {"n": n, **({"label": label} if label else {})}}


D = ["d1", "d2", "d3"]
TUTORIAL = _graph(
    [_block("a", "A", 1e-4), _block("b", "B", 5e-4), _block("c", "C", 5e-4), _vote("j", 1),
     *[_block(d, d.upper(), 2e-4) for d in D], _vote("v", 2)],
    [("in", "a"), ("a", "b"), ("a", "c"), ("b", "j"), ("c", "j"), *[("j", d) for d in D], *[(d, "v") for d in D], ("v", "out")])


def _at(result, t):
    i = int(np.argmin(np.abs(np.asarray(result["time"]) - t)))
    assert result["time"][i] == pytest.approx(t)
    return i


def test_the_parts_multiply_to_the_systems_reliability():
    """One in series, one of two, two of three: 0.905 × 0.845 × 0.913 = 0.698 at 1,000 hours."""
    res = rbd_analysis.analyze(TUTORIAL, None, evaluate_at=1000)
    i = _at(res, 1000)
    parts = res["parts"]
    assert [(p["blocks"], p.get("need"), p.get("of")) for p in parts] == [
        (["a"], None, None), (["b", "c"], 1, 2), (D, 2, 3)]
    a, q, r = math.exp(-0.1), 1 - math.exp(-0.5), math.exp(-0.2)
    by_hand = [a, 1 - q * q, 3 * r * r - 2 * r ** 3]
    # What one of them would do alone, where they're alike: 0.607 and 0.819. Nothing for a part of one block.
    assert "unit_sf" not in parts[0]
    assert [p["unit_sf"][i] for p in parts[1:]] == pytest.approx([1 - q, r], abs=1e-9)
    assert [p["sf"][i] for p in parts] == pytest.approx(by_hand, abs=1e-9)
    assert math.prod(by_hand) == pytest.approx(res["system"]["sf"][i], abs=1e-9)


def test_blocks_side_by_side_without_a_junction_are_one_part():
    g = _graph([_block("b", "B", 5e-4), _block("c", "C", 5e-4), _block("a", "A", 1e-4)],
               [("in", "b"), ("in", "c"), ("b", "a"), ("c", "a"), ("a", "out")])
    parts = rbd_analysis.analyze(g, None, evaluate_at=1000)["parts"]
    assert [(p["blocks"], p.get("need")) for p in parts] == [(["b", "c"], 1), (["a"], None)]


def test_no_one_units_figure_where_the_blocks_differ():
    g = _graph([_block("b", "B", 5e-4), _block("c", "C", 2e-4), _block("a", "A", 1e-4)],
               [("in", "b"), ("in", "c"), ("b", "a"), ("c", "a"), ("a", "out")])
    assert "unit_sf" not in rbd_analysis.analyze(g, None, evaluate_at=1000)["parts"][0]


def test_a_bridge_is_a_part_of_its_own_with_no_number_needed():
    g = _graph([*[_block(n, n.upper(), 2e-4) for n in "pqrs"], _block("a", "A", 1e-4)],
               [("in", "p"), ("in", "q"), ("p", "r"), ("q", "s"), ("p", "s"), ("r", "a"), ("s", "a"), ("a", "out")])
    parts = rbd_analysis.analyze(g, None, evaluate_at=1000)["parts"]
    assert sorted(parts[0]["blocks"]) == list("pqrs") and "need" not in parts[0]


def test_a_block_of_two_units_says_one_of_two_and_a_votes_name_is_kept():
    g = _graph([_block("p", "Pump pair", 5e-4, type="parallel", n=2), _block("x", "X", 2e-4), _block("y", "Y", 2e-4),
                _block("z", "Z", 2e-4), _vote("v", 2, "Sensors")],
               [("in", "p"), *[("p", n) for n in "xyz"], *[(n, "v") for n in "xyz"], ("v", "out")])
    parts = rbd_analysis.analyze(g, None, evaluate_at=1000)["parts"]
    assert (parts[0]["need"], parts[0]["of"]) == (1, 2)
    assert parts[0]["unit_sf"][_at(rbd_analysis.analyze(g, None, evaluate_at=1000), 1000)] == pytest.approx(math.exp(-0.5), abs=1e-9)
    assert parts[1]["name"] == "Sensors" and (parts[1]["need"], parts[1]["of"]) == (2, 3)


def test_no_parts_where_they_would_not_multiply():
    """All one group; a block drawn in two parts; and a common-cause group across two of them."""
    alone = _graph([_block("b", "B", 5e-4), _block("c", "C", 5e-4)], [("in", "b"), ("in", "c"), ("b", "out"), ("c", "out")])
    assert "parts" not in rbd_analysis.analyze(alone, None, evaluate_at=1000)
    twice = _graph([_block("b", "B", 5e-4), _block("c", "C", 5e-4), _vote("j", 1), _block("d", "D", 5e-4),
                    {"id": "b2", "type": "component", "data": {"label": "B", "repeat_of": "b"}}, _vote("k", 1)],
                   [("in", "b"), ("in", "c"), ("b", "j"), ("c", "j"), ("j", "d"), ("j", "b2"), ("d", "k"), ("b2", "k"), ("k", "out")])
    assert "parts" not in rbd_analysis.analyze(twice, None, evaluate_at=1000)
    same = [_block(n["id"], n["data"]["label"], 2e-4) if n["type"] == "component" else n for n in TUTORIAL["nodes"]]
    shared = {**TUTORIAL, "nodes": same, "ccf_groups": [{"id": "g", "members": ["b", "d1"], "beta": 0.1}]}
    assert "parts" not in rbd_analysis.analyze(shared, None, evaluate_at=1000)


def test_a_common_cause_group_inside_one_part_is_in_that_parts_figure():
    g = {**TUTORIAL, "ccf_groups": [{"id": "g", "members": ["b", "c"], "beta": 0.1}]}
    res = rbd_analysis.analyze(g, None, evaluate_at=1000)
    i = _at(res, 1000)
    parts = res.get("parts")
    if parts:  # given only where they still multiply to the answer
        assert math.prod(p["sf"][i] for p in parts) == pytest.approx(res["system"]["sf"][i], abs=1e-9)
        assert parts[1]["sf"][i] < 1 - (1 - math.exp(-0.5)) ** 2


def test_pinned_blocks_and_a_survived_age_are_taken_in():
    pinned = {**TUTORIAL, "nodes": [{**n, "data": {**n["data"], "state": "failed"}} if n["id"] == "b" else n for n in TUTORIAL["nodes"]]}
    res = rbd_analysis.analyze(pinned, None, evaluate_at=1000)
    assert res["parts"][1]["sf"][_at(res, 1000)] == pytest.approx(math.exp(-0.5), abs=1e-9)
    aged = rbd_analysis.analyze(TUTORIAL, None, evaluate_at=1000, conditional_age=500)
    i = _at(aged, 1000)
    assert math.prod(p["sf"][i] for p in aged["parts"]) == pytest.approx(aged["system"]["sf"][i], abs=1e-9)
    assert aged["parts"][0]["sf"][i] == pytest.approx(math.exp(-0.1), abs=1e-9)  # a constant rate doesn't age


def test_the_answer_says_which_blocks_are_set_working_or_failed():
    """A block set on the diagram changes the figures: each node carries it, so a page can say so beside them."""
    a, b = [n["id"] for n in TUTORIAL["nodes"] if n["type"] == "component"][:2]
    states = {a: "working", b: "failed"}
    graph = {**TUTORIAL, "nodes": [{**n, "data": {**n["data"], "state": states[n["id"]]}} if n["id"] in states else n
                                   for n in TUTORIAL["nodes"]]}
    said = {n["id"]: n.get("pinned") for n in rbd_analysis.analyze(graph, None, evaluate_at=1000)["nodes"]}
    assert (said[a], said[b]) == ("working", "failed")
    assert not any("pinned" in n for n in rbd_analysis.analyze(TUTORIAL, None, evaluate_at=1000)["nodes"])
