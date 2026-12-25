"""A block Not needed in a phase, inside a vote (#1127).

SYS-BLD-04: coolers 1 and 2 into a 1-of-2 vote; in winter Cooler 2 is drained (Not needed). Not needed
was taken as working by the phase's structure, so the drained cooler "covered" Cooler 1 and the
winter figure left both coolers out: 93.96% where 86.1% was right. A Not needed input of a vote is
now out of the vote: the vote counts the others (Cooler 1 must work).

By hand, exponential pumps (MTBF 2,000 h, 1 of 3), coolers (MTBF 15,000 h), panel (MTBF 50,000 h),
winter 2,184 h, Cooler 2 Not needed:
  R = [1 - (1 - e^(-2184/2000))^3] x e^(-2184/15000) x e^(-2184/50000)
    = 0.7066 x 0.8645 x 0.9573 = 0.5848.
Before, the coolers dropped out: R = 0.7066 x 0.9573 = 0.6764.
"""

import math

import pytest

from backend.services import rbd_phases
from backend.services.rbd_analysis import AnalysisError
from backend.tests.test_rbd_named_missions import IO, OWNERS, _node, db  # noqa: F401


def _exp(mtbf):
    return {"distribution_id": "exponential", "params": [{"name": "failure_rate", "value": 1 / mtbf}]}


def _skid(cooler_vote=1):
    nodes = [*IO, *(_node(f"p{i}", f"Pump {i}", _exp(2000)) for i in (1, 2, 3)),
             {"id": "kp", "type": "knode", "data": {"label": "Pumps", "n": 1}},
             _node("c1", "Cooler 1", _exp(15000)), _node("c2", "Cooler 2", _exp(15000)),
             {"id": "kc", "type": "knode", "data": {"label": "Coolers", "n": cooler_vote}},
             _node("x", "Panel", _exp(50000))]
    edges = [("input", "p1"), ("input", "p2"), ("input", "p3"), ("p1", "kp"), ("p2", "kp"), ("p3", "kp"),
             ("kp", "c1"), ("kp", "c2"), ("c1", "kc"), ("c2", "kc"), ("kc", "x"), ("x", "output")]
    return {"unit": "hours", "nodes": nodes, "edges": [{"source": s, "target": t} for s, t in edges]}


T = 2184.0
PUMPS = 1 - (1 - math.exp(-T / 2000)) ** 3
PANEL = math.exp(-T / 50000)


def _run(db, graph, phases):  # noqa: F811
    from backend.services import rbds as rbds_service

    sub, model = rbds_service.resolvers(db, OWNERS)
    return rbd_phases.analyze_phases(graph, sub, model, phases=phases)


def test_a_not_needed_cooler_is_out_of_the_vote(db):  # noqa: F811
    out = _run(db, _skid(), [{"name": "Winter", "duration": T, "not_needed": ["c2"]}])
    want = PUMPS * math.exp(-T / 15000) * PANEL
    assert want == pytest.approx(0.5848, abs=5e-5)
    assert out["reliability"] == pytest.approx(want, rel=1e-9)  # was 0.6764, the coolers left out
    # Both coolers needed: 1 of 2.
    both = _run(db, _skid(), [{"name": "Summer", "duration": T}])
    assert both["reliability"] == pytest.approx(PUMPS * (1 - (1 - math.exp(-T / 15000)) ** 2) * PANEL, rel=1e-9)


def test_a_vote_with_every_input_not_needed_isnt_needed(db):  # noqa: F811
    out = _run(db, _skid(), [{"name": "Off", "duration": T, "not_needed": ["c1", "c2"]}])
    assert out["reliability"] == pytest.approx(PUMPS * PANEL, rel=1e-9)


def test_a_vote_left_too_few_inputs_says_so(db):  # noqa: F811
    with pytest.raises(AnalysisError, match="needs 2 working inputs, but only 1 of its 2"):
        _run(db, _skid(cooler_vote=2), [{"name": "Winter", "duration": T, "not_needed": ["c2"]}])


def test_not_needed_on_parallel_paths_with_no_vote_is_said(db):  # noqa: F811
    nodes = [*IO, _node("a", "Squib A", _exp(1000)), _node("b", "Squib B", _exp(1000))]
    edges = [("input", "a"), ("input", "b"), ("a", "output"), ("b", "output")]
    g = {"unit": "hours", "nodes": nodes, "edges": [{"source": s, "target": t} for s, t in edges]}
    out = _run(db, g, [{"name": "Recovery", "duration": 10, "not_needed": ["b"]}])
    assert any(n.startswith("Recovery: Squib B is Not needed on one of several parallel paths") for n in out["notes"])
