"""What to improve, for alike blocks moved together: 32 identical units at one vote are bettered as a fleet, not
one of them. Each gain is the diagram's own answer with every one of them moved, checked by hand."""

import matplotlib

matplotlib.use("Agg")

from math import comb

import pytest

from backend.mcp.actions.rbd_sensitivity import _sensitivity_summary
from backend.services import rbd_sensitivity as rs
from backend.services import rbd_sensitivity_alike as alike
from backend.services.rbd_analysis import AnalysisError
from backend.tests.test_rbd_costs import _exp, _io, _ln, _node, _series, _w
from backend.tests.test_rbd_sensitivity import _rows


def _fleet(n=32, need=28, extra=(), **graph):
    """``n`` identical units into a ``need``-of-n vote (a failure every 23 days, repaired in 2), then ``extra``."""
    units = [_node(f"u{i + 1}", model=_exp(1 / 23), repair=_exp(1 / 2)) for i in range(n)]
    vote = {"id": "vote", "type": "knode", "data": {"label": f"{need} of {n}", "n": need, "k": n}}
    tail = ["vote", *(b["id"] for b in extra), "output"]
    edges = [("input", u["id"]) for u in units] + [(u["id"], "vote") for u in units] + list(zip(tail, tail[1:]))
    return {"repairable": True, "unit": "Days", "nodes": [*_io(), *units, vote, *extra],
            "edges": [{"id": f"e{i}", "source": a, "target": b} for i, (a, b) in enumerate(edges)], **graph}


def _up(unit, n=32, need=28):
    """The chance ``need`` or more of ``n`` units, each up ``unit`` of the time, are up."""
    return sum(comb(n, j) * unit**j * (1 - unit) ** (n - j) for j in range(need, n + 1))


def _together(result):
    return {row["lever"].split(".")[0]: row for row in result.get("together") or []}


def test_all_32_together_is_the_diagram_with_every_one_of_them_moved():
    out = rs.analyze_sensitivity(_fleet())
    now = _up(23 / 25)
    got = _together(out)
    repair, life = got["repairability"], got["reliability"]
    # A 10% shorter repair on all of them, 23 / (23 + 2 x 0.9): 89.15% to 92.12%, exact.
    assert repair["effect"]["availability"] == pytest.approx(_up(23 / (23 + 1.8)) - now, rel=1e-9)
    assert repair["effect"]["availability"] == pytest.approx(0.02968, abs=1e-5)
    assert life["effect"]["availability"] == pytest.approx(_up(25.3 / 27.3) - now, rel=1e-9)
    assert (repair["effect_basis"], repair["change"]) == ("exact", "a 10% shorter mean repair time")
    assert (repair["shown_value"], repair["shown_to"]) == (pytest.approx(2.0), pytest.approx(1.8))
    assert repair["block"] == "all 32 together (U1 to U32)" and repair["block_ids"] == [f"u{i}" for i in range(1, 33)]
    assert repair["plain"].startswith("A 10% shorter mean repair time for all 32 together (U1 to U32) (2 → 1.8 days) raises")
    # Best first, and not one of the ranking's places: that is one block at a time, as it was.
    assert [r["lever"].split(".")[0] for r in out["together"]] == ["repairability", "reliability"]
    assert "rank" not in repair and len(out["levers"]) == 64
    one = _rows(out)["u1|repairability.failure_rate"]
    assert one["rank"] and one["effect"]["availability"] == pytest.approx(
        _up(23 / 25, 31, 27) * 23 / 24.8 + _up(23 / 25, 31, 28) * (1 - 23 / 24.8) - now, rel=1e-9)
    # Moved together, the slope is theirs added up.
    assert repair["derivative"]["availability"] == pytest.approx(32 * one["derivative"]["availability"], rel=1e-6)


def test_a_mixed_diagram_has_a_row_for_the_alike_blocks_only():
    out = rs.analyze_sensitivity(_fleet(2, 1, [_node("panel", model=_exp(1e-3), repair=_exp(1))]))
    assert {r["block"] for r in out["together"]} == {"both together (U1, U2)"}
    unit, panel = 23 / 24.8, (1000 / 1001)
    assert _together(out)["repairability"]["effect"]["availability"] == pytest.approx(
        (_up(unit, 2, 1) - _up(23 / 25, 2, 1)) * panel, rel=1e-9)
    # None alike, nothing beside the ranking, and a stored result's key as it was.
    plain = _series(_node("a", model=_exp(1e-3), repair=_exp(0.1)), _node("b", model=_exp(2e-3), repair=_exp(0.1)))
    assert "together" not in rs.analyze_sensitivity(plain)
    assert (alike.cache_part(plain), alike.cache_part(_fleet(2, 1))) == ("", "|together")


def test_blocks_named_apart_or_set_apart_are_not_alike():
    graph = _fleet(3, 2)
    assert alike.groups(graph) == [["u1", "u2", "u3"]]
    graph["nodes"][2]["data"]["repair"] = _exp(1 / 3)
    assert alike.groups(graph) == [["u2", "u3"]]
    # A common-cause group names its members: its own levers move them together already.
    assert alike.groups({**_fleet(3, 2), "ccf_groups": [{"members": ["u1", "u2"], "beta": 0.1}]}) == []
    # What was typed on another tab is no part of the diagram.
    assert alike.groups({**_fleet(3, 2), "tab_settings": {"design": ["u1"]}}) == [["u1", "u2", "u3"]]


def test_the_units_of_an_identical_block_move_together():
    bank = {"id": "bank", "type": "parallel", "position": {"x": 0, "y": 0},
            "data": {"label": "Pumps", "n": 3, "model": _exp(1 / 23), "repair": _exp(1 / 2)}}
    got = _together(rs.analyze_sensitivity(_series(bank)))["repairability"]
    assert got["block"] == "all 3 together (Pumps 1, Pumps 2, Pumps 3)"
    assert got["effect"]["availability"] == pytest.approx((2 / 25) ** 3 - (1.8 / 24.8) ** 3, rel=1e-9)


def test_a_limit_and_a_cost_can_be_set_on_the_group():
    graph = _fleet(4, 3)
    key = _together(rs.analyze_sensitivity(graph))["repairability"]["id"]
    out = rs.analyze_sensitivity(graph, limits={key: {"min": 1.9}}, costs={key: 1000.0})
    row = _together(out)["repairability"]
    assert row["shown_to"] == pytest.approx(1.9) and row["limited"] == "yours"
    assert row["benefit_per_cost"] == pytest.approx(row["effect"]["availability"] / 1000)
    with pytest.raises(AnalysisError, match="not levers of this diagram"):
        rs.analyze_sensitivity(graph, limits={"u1+9|repairability.failure_rate": {"min": 1.9}})


def test_over_a_window_the_group_is_worked_out_not_scaled():
    graph = _fleet(3, 2)
    out = rs.analyze_sensitivity(graph, window=30.0)
    row = _together(out)["repairability"]
    faster = _fleet(3, 2)
    for node in faster["nodes"]:
        if node["type"] == "component":
            node["data"]["repair"] = _exp(1 / 1.8)
    want = rs.analyze_sensitivity(faster, window=30.0)["availability"] - out["availability"]
    assert row["effect"]["availability"] == pytest.approx(want, rel=1e-6)
    assert row["effect_basis"] == out["basis"]


def test_where_only_the_simulation_can_say_the_group_is_simulated(monkeypatch):
    """Wear-out units waiting for one crew: no exact long run."""
    graph = _fleet(3, 2, repair_crews={"crews": 1})
    for node in graph["nodes"]:
        if node["type"] == "component":
            node["data"].update(model=_w(23, 2), repair=_ln(1, 0.5))
    out = rs.analyze_sensitivity(graph, n_simulations=60, seed=1)
    row = _together(out)["repairability"]
    assert out["basis"] == "simulation" and row["effect_basis"] == "simulation"
    lo, hi = row["interval"]["availability"]
    assert lo < row["effect"]["availability"] < hi
    assert all("+" not in r["id"].split("|")[0] for r in out["levers"])
    # Left out where they'd go past the time a calculation has; the ranking is the same without them.
    monkeypatch.setattr(rs, "SIM_HARD_LIMIT_S", 1e-9)
    without = rs.analyze_sensitivity(graph, n_simulations=60, seed=1)
    assert "together" not in without and without["levers"] == out["levers"]


def test_an_agent_reads_the_group_beside_the_levers():
    said = _sensitivity_summary({**rs.analyze_sensitivity(_fleet()), "status": "ok"}, 5)
    assert len(said["levers"]) == 5
    assert said["together"][0]["availability_points"] == pytest.approx(2.968, abs=1e-3)
    assert said["together"][0]["plain"].startswith("A 10% shorter mean repair time for all 32 together")
