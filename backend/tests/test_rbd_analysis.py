"""Tests for the RePyability-backed RBD analysis."""

import numpy as np
import pytest

from backend.services import rbd_analysis as ra
from backend.services.rbd_analysis import AnalysisError, analyze, validate_graph


def _component(node_id, label, dist_id, params):
    return {
        "id": node_id,
        "type": "component",
        "data": {
            "label": label,
            "model": {
                "source": "params",
                "distribution_id": dist_id,
                "distribution": dist_id.title(),
                "params": [{"name": n, "value": v} for n, v in params],
            },
        },
    }


def _io_nodes():
    return [
        {"id": "input", "type": "input", "data": {"label": "Input"}},
        {"id": "output", "type": "output", "data": {"label": "Output"}},
    ]


def _edge(src, tgt):
    return {"id": f"{src}-{tgt}", "source": src, "target": tgt}


def _repairable_component(node_id, label, alpha, beta, mttr_mu):
    node = _component(node_id, label, "weibull", [("alpha", alpha), ("beta", beta)])
    node["data"]["repair"] = {
        "source": "params", "distribution_id": "lognormal",
        "params": [{"name": "mu", "value": mttr_mu}, {"name": "sigma", "value": 0.4}],
    }
    return node


def test_repairable_rbd_reports_availability_and_downtime_split():
    # Controller in series with two redundant pumps — a repairable diagram.
    graph = {
        "unit": "hours",
        "repairable": True,
        "nodes": _io_nodes() + [
            _repairable_component("ctrl", "Controller", 2000, 1.6, 2.0),
            _repairable_component("pumpA", "Pump A", 900, 1.4, 2.3),
            _repairable_component("pumpB", "Pump B", 900, 1.4, 2.3),
        ],
        "edges": [
            _edge("input", "ctrl"), _edge("ctrl", "pumpA"), _edge("ctrl", "pumpB"),
            _edge("pumpA", "output"), _edge("pumpB", "output"),
        ],
    }
    res = ra.analyze_availability(graph)
    import json
    json.dumps(res)  # JSON-safe

    assert res["kind"] == "repairable"
    a = res["steady_state_availability"]
    assert 0.9 < a < 1.0
    assert res["unavailability"] == pytest.approx(1.0 - a, abs=1e-9)
    # Every component contributes downtime; the redundant pumps dominate.
    ids = {n["id"] for n in res["per_node"]}
    assert ids == {"ctrl", "pumpA", "pumpB"}
    # own_share is of the blocks' own downtime (adds to 1); share is of the system's (#1137).
    assert sum(n["own_share"] for n in res["per_node"]) == pytest.approx(1.0, abs=1e-6)
    assert all(0.0 <= n["share"] <= 1.0 for n in res["per_node"])
    assert res["per_node"][0]["share"] == max(n["share"] for n in res["per_node"])  # sorted by share desc


def test_repairable_requires_repair_time_on_components():
    graph = {
        "unit": "hours", "repairable": True,
        "nodes": _io_nodes() + [_component("c1", "Pump", "weibull", [("alpha", 100), ("beta", 2)])],
        "edges": [_edge("input", "c1"), _edge("c1", "output")],
    }
    with pytest.raises(AnalysisError, match="repair-time"):
        ra.analyze_availability(graph)


def test_load_sharing_node_analyses_and_k_lowers_reliability():
    """A load-sharing node (units are a saved AFT load-life model) analyses end
    to end; requiring more survivors (higher k) lowers system reliability."""
    import mongomock
    import numpy as np
    import pandas as pd
    import surpyval as sp

    from backend import db as dbmod

    db = mongomock.MongoClient()["reliafy_test"]
    dbmod._db = db
    dbmod._simulated = True
    from backend.services import datasets as dsvc, models as msvc, rbds as rbds_service

    U = "u1"
    rows = []
    for L in (1.0, 2.0, 4.0):
        for xv in np.abs(sp.Weibull.random(60, max(1000.0 * L ** -1.5, 1.0), 2.0)):
            rows.append({"life": round(float(xv), 3), "load": L})
    ds = dsvc.create_dataset(db, "loadlife.csv", pd.DataFrame(rows).to_csv(index=False).encode(), U)
    m = msvc.save_model(db, "Pump load-life", ds, "weibull_aft", {"x": "life"}, None, "load", owner_id=U)

    def graph(k):
        return {"unit": "hours", "nodes": [
            {"id": "input", "type": "input", "data": {}},
            {"id": "ls", "type": "loadshare", "data": {
                "label": "Pump bank", "model": {"source": "saved", "modelId": m.id},
                "load": 3.0, "units": 3, "k": k}},
            {"id": "output", "type": "output", "data": {}}],
            "edges": [{"source": "input", "target": "ls"}, {"source": "ls", "target": "output"}]}

    r1 = rbds_service.analyze_graph(db, graph(1), U)
    r2 = rbds_service.analyze_graph(db, graph(2), U)
    assert r1["mttf"] and r2["mttf"]
    assert r2["mttf"] < r1["mttf"]  # needing 2 of 3 survivors is less reliable


def test_common_cause_lowers_redundant_reliability():
    # Two identical redundant pumps, coupled by a beta-factor common cause.
    graph = {
        "unit": "hours",
        "nodes": _io_nodes() + [
            _component("pA", "Pump A", "weibull", [("alpha", 900), ("beta", 1.4)]),
            _component("pB", "Pump B", "weibull", [("alpha", 900), ("beta", 1.4)]),
        ],
        "edges": [
            _edge("input", "pA"), _edge("input", "pB"),
            _edge("pA", "output"), _edge("pB", "output"),
        ],
        "ccf_groups": [{"id": "g1", "members": ["pA", "pB"], "beta": 0.1}],
    }
    res = analyze(graph)
    ccf = res["ccf"]
    assert ccf is not None
    assert ccf["groups"] == [{"members": ["Pump A", "Pump B"], "beta": 0.1, "basis": "rate"}]
    # Common cause erodes the redundancy benefit.
    assert ccf["reliability_with"] < ccf["reliability_without"]
    # The mean life without the coupling is the structure's own, above the one with it.
    g0 = {k: v for k, v in graph.items() if k != "ccf_groups"}
    assert ccf["mttf_without"] == pytest.approx(analyze(g0)["mttf"], rel=1e-6)
    assert ccf["mttf_without"] > res["mttf"]
    # A graph without groups carries no ccf payload.
    g2 = {k: v for k, v in graph.items() if k != "ccf_groups"}
    assert analyze(g2)["ccf"] is None


def test_cut_sets_carry_the_common_cause():
    # Two pumps in a 1-of-2 pair with a beta-factor group: the shared cause fails both at once, so
    # it is an order-1 cut set of its own beside "Pump A · Pump B".
    graph = {
        "unit": "hours",
        "nodes": _io_nodes() + [
            _component("pA", "Pump A", "weibull", [("alpha", 900), ("beta", 1.4)]),
            _component("pB", "Pump B", "weibull", [("alpha", 900), ("beta", 1.4)]),
            _component("v", "Valve", "weibull", [("alpha", 5000), ("beta", 1.0)]),
        ],
        "edges": [
            _edge("input", "pA"), _edge("input", "pB"),
            _edge("pA", "v"), _edge("pB", "v"), _edge("v", "output"),
        ],
        "ccf_groups": [{"id": "g1", "members": ["pA", "pB"], "beta": 0.1}],
    }
    s = analyze(graph)["structure"]
    assert sorted(s["min_cut_sets"]) == sorted([["Valve"], ["Common cause of Pump A & Pump B"],
                                                ["Pump A", "Pump B"]])
    assert s["n_min_cut_sets"] == 3
    # Without the group the structure alone: no common-cause event.
    g2 = {k: v for k, v in graph.items() if k != "ccf_groups"}
    s2 = analyze(g2)["structure"]
    assert sorted(s2["min_cut_sets"]) == [["Pump A", "Pump B"], ["Valve"]] and s2["n_min_cut_sets"] == 2


def test_a_block_with_copies_is_no_single_point_of_failure():
    # Rev B as "Apply to diagram" draws it: Controller ×2 and Fan ×2 are one parallel node each, a
    # cut set of one node that needs two failures. Airend, Motor and Valve are the 3 single points.
    def copies(nid, label, n):
        node = _component(nid, label, "weibull", [("alpha", 9000), ("beta", 1.5)])
        node["type"] = "parallel"
        node["data"].update({"kind": "parallel", "n": n})
        return node

    chain = ["air", "ctl", "fan", "mot", "val"]
    graph = {
        "unit": "hours",
        "nodes": _io_nodes() + [
            _component("air", "Airend", "weibull", [("alpha", 26600), ("beta", 2.35)]),
            copies("ctl", "Controller", 2),
            copies("fan", "Fan", 2),
            _component("mot", "Motor", "weibull", [("alpha", 60000), ("beta", 1.2)]),
            _component("val", "Valve", "weibull", [("alpha", 40000), ("beta", 1.0)]),
        ],
        "edges": [_edge(a, b) for a, b in zip(["input", *chain], [*chain, "output"])],
    }
    s = analyze(graph)["structure"]
    assert len([c for c in s["min_cut_sets"] if len(c) == 1]) == 5  # the diagram's own nodes
    assert s["single_points"] == ["Airend", "Motor", "Valve"]
    # The list says so too: the ×2 blocks are named with the failures they take, after the single
    # points, so no entry reads as a cut set of one unit that the count leaves out.
    assert sorted(s["min_cut_sets"][:3]) == [["Airend"], ["Motor"], ["Valve"]]
    assert sorted(s["min_cut_sets"][3:]) == [["Controller (needs 2 failures)"], ["Fan (needs 2 failures)"]]
    plain = [c for c in s["min_cut_sets"] if len(c) == 1 and "needs" not in c[0]]
    assert sorted(c[0] for c in plain) == s["single_points"]
    # One copy only: the block is a single point again.
    graph["nodes"][3]["data"]["n"] = 1
    assert analyze(graph)["structure"]["single_points"] == ["Airend", "Controller", "Motor", "Valve"]


def test_block_failure_order():
    assert ra.block_failure_order({"type": "component", "data": {}}) == 1
    assert ra.block_failure_order({"type": "series", "data": {"n": 3}}) == 1
    assert ra.block_failure_order({"type": "parallel", "data": {"n": 3}}) == 3
    assert ra.block_failure_order({"type": "standby", "data": {"spares": 2}}) == 3
    assert ra.block_failure_order({"type": "loadshare", "data": {"units": 3, "k": 2}}) == 2
    assert ra.block_failure_order(None) == 1


def test_common_cause_of_a_two_of_three_group_is_one_event():
    from backend.services.rbd_analysis import _with_common_cause_cuts

    class _G:
        def __init__(self, members):
            self.members, self.model = members, object()

    class _R:
        ccf_groups = [_G(["a", "b", "c"])]

    cuts = [frozenset("ab"), frozenset("ac"), frozenset("bc"), frozenset("d")]
    out, added = _with_common_cause_cuts(_R(), cuts)
    assert added == 1 and out[-1] == frozenset({("common cause", ("a", "b", "c"))})
    # A group member in a cut set with another block: the event takes the members' place.
    out, added = _with_common_cause_cuts(type("R", (), {"ccf_groups": [_G(["a", "b"])]})(), [frozenset("abx")])
    assert out[-1] == frozenset({"x", ("common cause", ("a", "b"))})


def test_validate_repairable_requires_repair_times():
    """Validation reflects the repairable contract: a component without a repair
    time is invalid (no false green), and availability is never 'analytic'."""
    base = {
        "unit": "hours", "repairable": True,
        "nodes": _io_nodes() + [_component("c1", "Pump", "weibull", [("alpha", 100), ("beta", 2)])],
        "edges": [_edge("input", "c1"), _edge("c1", "output")],
    }
    v = validate_graph(base)
    assert not v["valid"] and not v["can_calculate"]
    assert any("repair-time" in e for e in v["errors"])

    with_repair = {**base}
    with_repair["nodes"][2]["data"]["repair"] = {
        "source": "params", "distribution_id": "lognormal",
        "params": [{"name": "mu", "value": 1.0}, {"name": "sigma", "value": 0.4}]}
    v2 = validate_graph(with_repair)
    assert v2["valid"] and v2["can_calculate"] and v2["analytic"] is False


def test_validate_repairable_rejects_unsupported_blocks():
    graph = {
        "unit": "hours", "repairable": True,
        "nodes": _io_nodes() + [{"id": "sb", "type": "loadshare", "data": {"label": "Bank"}}],
        "edges": [_edge("input", "sb"), _edge("sb", "output")],
    }
    v = validate_graph(graph)
    assert not v["valid"]
    # Series, parallel (n identical) and sub-system blocks are taken; load-sharing isn't yet.
    assert any("load-sharing block, which a repairable diagram can't take yet" in e for e in v["errors"])


def test_validate_warns_on_asymmetric_common_cause():
    graph = {
        "unit": "hours",
        "nodes": _io_nodes() + [
            _component("a", "A", "weibull", [("alpha", 100), ("beta", 2)]),
            _component("b", "B", "weibull", [("alpha", 300), ("beta", 2)]),  # different
        ],
        "edges": [_edge("input", "a"), _edge("input", "b"), _edge("a", "output"), _edge("b", "output")],
        "ccf_groups": [{"id": "g", "members": ["a", "b"], "beta": 0.1}],
    }
    v = validate_graph(graph)
    assert any("different non-repairable models" in w for w in v["warnings"])


def test_series_system_is_product_of_components():
    graph = {
        "unit": "Hours",
        "nodes": _io_nodes()
        + [
            _component("c1", "Pump", "weibull", [("alpha", 100), ("beta", 2)]),
            _component("c2", "Valve", "exponential", [("failure_rate", 0.01)]),
        ],
        "edges": [_edge("input", "c1"), _edge("c1", "c2"), _edge("c2", "output")],
    }
    result = analyze(graph)

    assert result["unit"] == "Hours"
    assert len(result["system"]["sf"]) == len(result["time"])

    # The system reliability of a series system is the product of the two
    # component reliabilities at every time.
    from surpyval import Exponential, Weibull

    t = np.asarray(result["time"])
    expected = Weibull.from_params([100, 2]).sf(t) * Exponential.from_params([0.01]).sf(
        t
    )
    got = np.asarray([v for v in result["system"]["sf"]], dtype=float)
    assert np.allclose(got, expected, atol=1e-9)

    # Two components, both reported; min path set is the pair.
    assert {n["id"] for n in result["nodes"]} == {"c1", "c2"}
    assert result["structure"]["min_path_sets"] == [["Pump", "Valve"]]
    assert result["mttf"] is not None and result["mttf"] > 0


def test_parallel_more_reliable_than_either_component():
    graph = {
        "nodes": _io_nodes()
        + [
            _component("c1", "A", "weibull", [("alpha", 50), ("beta", 1.5)]),
            _component("c2", "B", "weibull", [("alpha", 50), ("beta", 1.5)]),
        ],
        "edges": [
            _edge("input", "c1"),
            _edge("input", "c2"),
            _edge("c1", "output"),
            _edge("c2", "output"),
        ],
    }
    result = analyze(graph)

    from surpyval import Weibull

    t = np.asarray(result["time"])
    comp = Weibull.from_params([50, 1.5]).sf(t)
    got = np.asarray(result["system"]["sf"], dtype=float)
    # Parallel redundancy: system reliability >= each component (strictly
    # greater wherever the component can fail).
    assert np.all(got >= comp - 1e-12)
    assert got[t > 0][0] > comp[t > 0][0]

    # Two single-component minimal path sets in parallel.
    paths = result["structure"]["min_path_sets"]
    assert sorted(paths) == [["A"], ["B"]]


def _km_component(node_id, label):
    return {"id": node_id, "type": "component", "data": {"label": label, "model": {
        "source": "saved", "kind": "nonparametric", "modelId": "km1", "name": "Seal KM",
        "distribution": "Kaplan-Meier", "params": []}}}


@pytest.mark.parametrize("repairable", [False, True])
def test_a_non_parametric_block_is_refused_with_what_to_do(repairable):
    """RePyability 0.12 refuses a non-parametric node: a diagram that holds one
    validates with the reason and analyses to a clear error, not a crash."""
    pump = (_repairable_component("pump", "Pump", 900, 1.4, 2.3) if repairable
            else _component("pump", "Pump", "weibull", [("alpha", 900), ("beta", 1.4)]))
    seal = _km_component("seal", "Seal")
    if repairable:
        seal["data"]["repair"] = pump["data"]["repair"]
    graph = {"repairable": repairable, "nodes": _io_nodes() + [pump, seal],
             "edges": [_edge("input", "pump"), _edge("pump", "seal"), _edge("seal", "output")]}
    v = validate_graph(graph)
    assert not v["valid"] and not v["can_calculate"]
    (err,) = [e for e in v["errors"] if "non-parametric" in e]
    assert "Seal" in err and "Kaplan-Meier" in err and "fit a parametric distribution" in err
    with pytest.raises(AnalysisError, match="fit a parametric distribution"):
        if repairable:
            ra.analyze_availability(graph, n_simulations=20)
        else:
            analyze(graph, resolve_model=lambda _id: {"model": object()})


def test_knode_two_out_of_three_requires_two_branches():
    # Three parallel components feed a 2-out-of-3 voting node.
    comps = [
        _component(f"c{i}", f"C{i}", "exponential", [("failure_rate", 0.1)])
        for i in (1, 2, 3)
    ]
    graph = {
        "nodes": _io_nodes()
        + comps
        + [{"id": "v", "type": "knode", "data": {"label": "Vote", "n": 2, "k": 3}}],
        "edges": [
            _edge("input", "c1"),
            _edge("input", "c2"),
            _edge("input", "c3"),
            _edge("c1", "v"),
            _edge("c2", "v"),
            _edge("c3", "v"),
            _edge("v", "output"),
        ],
    }
    result = analyze(graph)

    # Each minimal path set is a pair of components (any 2 of the 3). The
    # voting node is a junction, in no path or cut set (RePyability 0.12, #198).
    paths = result["structure"]["min_path_sets"]
    assert all(len(p) == 2 and "Vote" not in p for p in paths)
    assert len(paths) == 3  # C(3,2)
    assert not any("Vote" in c for c in result["structure"]["min_cut_sets"])

    # The voting gate is structural, so it isn't reported as a node curve.
    assert "v" not in {n["id"] for n in result["nodes"]}


def test_count_block_matches_explicit_parallel():
    # A parallel block with count 3 should equal three explicit components.
    block_graph = {
        "nodes": _io_nodes()
        + [
            {
                "id": "p",
                "type": "parallel",
                "data": {
                    "label": "Trio",
                    "n": 3,
                    "model": {
                        "distribution_id": "exponential",
                        "params": [{"name": "failure_rate", "value": 0.05}],
                    },
                },
            }
        ],
        "edges": [_edge("input", "p"), _edge("p", "output")],
    }
    result = analyze(block_graph)

    from surpyval import Exponential

    t = np.asarray(result["time"])
    one = Exponential.from_params([0.05]).sf(t)
    expected = 1 - (1 - one) ** 3
    got = np.asarray(result["system"]["sf"], dtype=float)
    assert np.allclose(got, expected, atol=1e-9)


def test_missing_life_model_is_a_clear_error():
    graph = {
        "nodes": _io_nodes()
        + [
            {"id": "c1", "type": "component", "data": {"label": "Empty", "model": None}}
        ],
        "edges": [_edge("input", "c1"), _edge("c1", "output")],
    }
    with pytest.raises(AnalysisError) as exc:
        analyze(graph)
    assert "needs a life model" in str(exc.value) and "Empty" in str(exc.value)


def test_no_edges_is_a_clear_error():
    graph = {"nodes": _io_nodes(), "edges": []}
    with pytest.raises(AnalysisError):
        analyze(graph)


def test_cold_standby_uses_repyability_standby_model():
    graph = {
        "nodes": _io_nodes()
        + [
            {
                "id": "sb",
                "type": "standby",
                "data": {
                    "label": "Standby",
                    "cold": True,
                    "spares": 1,
                    "startProb": 1.0,
                    "model": {
                        "distribution_id": "exponential",
                        "params": [{"name": "failure_rate", "value": 0.01}],
                    },
                },
            }
        ],
        "edges": [_edge("input", "sb"), _edge("sb", "output")],
    }
    result = analyze(graph)

    from repyability.rbd.standby_node import StandbyModel
    from surpyval import Exponential

    sb = StandbyModel([Exponential.from_params([0.01])] * 2, k=1)
    t = np.asarray(result["time"])
    assert np.allclose(result["system"]["sf"], sb.sf(t), atol=1e-9)
    # Two cold-standby units of rate 0.01 -> MTTF = 2 / 0.01 = 200.
    assert result["mttf"] == pytest.approx(200.0, rel=1e-3)


def test_subsystem_resolved_via_callback():
    # A top-level diagram with one sub-system node that points at a saved RBD.
    sub_graph = {
        "nodes": _io_nodes()
        + [_component("c1", "Inner", "weibull", [("alpha", 80), ("beta", 2)])],
        "edges": [_edge("input", "c1"), _edge("c1", "output")],
    }
    top = {
        "nodes": _io_nodes()
        + [
            {
                "id": "ss",
                "type": "subsystem",
                "data": {"label": "Block", "rbd": {"id": "SUB", "name": "Sub"}},
            }
        ],
        "edges": [_edge("input", "ss"), _edge("ss", "output")],
    }

    result = analyze(top, resolve_subsystem=lambda i: sub_graph if i == "SUB" else None)

    from surpyval import Weibull

    t = np.asarray(result["time"])
    expected = Weibull.from_params([80, 2]).sf(t)
    got = np.asarray(result["system"]["sf"], dtype=float)
    assert np.allclose(got, expected, atol=1e-9)


# --- validation / analytic-solvability gate ---------------------------------


def test_validate_accepts_valid_analytic_rbd():
    graph = {
        "nodes": _io_nodes()
        + [
            _component("c1", "Pump", "weibull", [("alpha", 100), ("beta", 2)]),
            _component("c2", "Valve", "exponential", [("failure_rate", 0.01)]),
        ],
        "edges": [_edge("input", "c1"), _edge("c1", "c2"), _edge("c2", "output")],
    }
    v = validate_graph(graph)
    assert v["valid"] and v["analytic"] and v["can_calculate"]
    assert v["errors"] == []


def test_validate_flags_missing_life_model():
    graph = {
        "nodes": _io_nodes()
        + [
            {"id": "c1", "type": "component", "data": {"label": "Empty", "model": None}}
        ],
        "edges": [_edge("input", "c1"), _edge("c1", "output")],
    }
    v = validate_graph(graph)
    assert not v["valid"] and not v["can_calculate"]
    assert any("needs a life model" in e for e in v["errors"])
    assert v["needs_model"] == [{"id": "c1", "label": "Empty"}]


def test_validate_flags_dangling_node():
    graph = {
        "nodes": _io_nodes()
        + [
            _component("c1", "A", "weibull", [("alpha", 10), ("beta", 1)]),
            _component("c2", "B", "weibull", [("alpha", 10), ("beta", 1)]),
        ],
        # c2 is fed from input but never reaches output.
        "edges": [_edge("input", "c1"), _edge("c1", "output"), _edge("input", "c2")],
    }
    v = validate_graph(graph)
    assert not v["valid"]
    assert any("B" in e for e in v["errors"])


@pytest.mark.parametrize("repairable", [False, True])
def test_unwired_blocks_fail_the_check_and_calculate_in_the_same_words(repairable):
    """Four of five blocks with no wires: the builder's check isn't "valid" (it was, and only
    Calculate refused), and both name every unwired block."""
    labels = ["Control", "Pump", "Motor", "Priming system", "Skid frame"]
    make = (lambda i, lb: _repairable_component(i, lb, 1000, 1.5, 1.0)) if repairable else (
        lambda i, lb: _component(i, lb, "weibull", [("alpha", 1000), ("beta", 1.5)]))
    graph = {"nodes": _io_nodes() + [make(f"c{i}", lb) for i, lb in enumerate(labels)],
             "edges": [_edge("input", "c0"), _edge("c0", "output"), _edge("c0", "c3")],
             "repairable": repairable}
    v = validate_graph(graph)
    assert not v["valid"] and not v["can_calculate"]
    [msg] = [e for e in v["errors"] if "not wired between" in e]
    assert msg.startswith("4 blocks are not wired between the input and the output")
    assert "Pump, Motor and Skid frame (not wired in at all)" in msg
    assert "Priming system (it doesn't lead on to the output)" in msg
    assert not any("don't lead anywhere" in e for e in v["errors"])  # said once, not twice
    with pytest.raises(AnalysisError) as err:
        ra.analyze_availability(graph, n_simulations=10) if repairable else analyze(graph)
    assert str(err.value) == msg
    # Wired in: valid again.
    graph["edges"] = [_edge("input", f"c{i}") for i in range(5)] + [_edge(f"c{i}", "output") for i in range(5)]
    assert validate_graph(graph)["valid"]


def test_structure_that_never_fails_needs_no_repair_time():
    """A "Base frame" with no repair time blocks Calculate on a repairable diagram, and the message
    says how to leave it out; marked Never fails (state working) the diagram calculates."""
    frame = _component("f", "Base frame", "weibull", [("alpha", 1000), ("beta", 1.5)])
    graph = {"nodes": _io_nodes() + [_repairable_component("p", "Pump", 1000, 1.5, 1.0), frame],
             "edges": [_edge("input", "p"), _edge("p", "f"), _edge("f", "output")], "repairable": True}
    v = validate_graph(graph)
    assert not v["valid"] and any("Base frame" in e and "Never fails" in e for e in v["errors"]), v["errors"]
    frame["data"] = {"label": "Base frame", "model": None, "state": "working"}
    v = validate_graph(graph)
    assert v["valid"] and v["can_calculate"], v["errors"]


def test_validate_cold_standby_is_analytic():
    graph = {
        "nodes": _io_nodes()
        + [
            {
                "id": "sb",
                "type": "standby",
                "data": {
                    "label": "Standby",
                    "cold": True,
                    "spares": 1,
                    "startProb": 1.0,
                    "model": {
                        "distribution_id": "exponential",
                        "params": [{"name": "failure_rate", "value": 0.01}],
                    },
                },
            }
        ],
        "edges": [_edge("input", "sb"), _edge("sb", "output")],
    }
    v = validate_graph(graph)
    # RePyability 0.11 solves cold standby of identical units numerically (no
    # fit to simulated lifetimes), so the diagram is analytic and calculable.
    assert v["valid"] and v["analytic"]
    assert v["can_calculate"]
    assert not v["non_analytic_nodes"]
    # And the analysis really does run on it.
    result = analyze(graph)
    assert result["mttf"] > 0 and len(result["system"]["sf"]) > 0


def test_validate_no_connections():
    v = validate_graph({"nodes": _io_nodes(), "edges": []})
    assert not v["valid"] and not v["can_calculate"]
    assert v["errors"]


# --- proportional-hazards (covariate) nodes ---------------------------------


def _ph_fitted_model():
    """Fit a small Weibull PH model on (time, age) for use as a node model."""
    import pandas as pd
    from surpyval import Weibull, WeibullPH

    rng = np.random.default_rng(0)
    n = 200
    age = rng.normal(50, 10, n)
    x = Weibull.random(n, 10, 2.0) * np.exp(-(0.05 * (age - 50)) / 2)
    model = WeibullPH.fit_from_df(
        pd.DataFrame({"t": x, "age": age}), x_col="t", Z_cols=["age"]
    )
    fields = [{"name": "age", "type": "number", "default": 50.0}]
    return {"model": model, "fields": fields, "grid": np.linspace(0, 30, 50)}


def _ph_node(node_id, label, model_id="M"):
    return {
        "id": node_id,
        "type": "component",
        "data": {
            "label": label,
            "model": {
                "source": "saved",
                "kind": "regression",
                "modelId": model_id,
                "name": "Weibull PH",
                "distribution": "Weibull PH",
                "distribution_id": "weibull_ph",
                "covariates": [{"name": "age", "type": "number", "default": 50.0}],
            },
        },
    }


def test_ph_node_is_valid_and_analytic():
    graph = {
        "nodes": _io_nodes() + [_ph_node("c1", "Engine")],
        "edges": [_edge("input", "c1"), _edge("c1", "output")],
    }
    # No resolve_model needed for validation: a PH node is analytically solvable.
    v = validate_graph(graph)
    assert v["valid"] and v["analytic"] and v["can_calculate"]


def test_ph_node_covariates_change_system_reliability():
    entry = _ph_fitted_model()
    graph = {
        "unit": "Hours",
        "nodes": _io_nodes() + [_ph_node("c1", "Engine")],
        "edges": [_edge("input", "c1"), _edge("c1", "output")],
    }
    resolve = lambda mid: entry if mid == "M" else None  # noqa: E731

    young = analyze(
        graph, t_max=30, covariates={"c1": {"age": 30}}, resolve_model=resolve
    )
    old = analyze(
        graph, t_max=30, covariates={"c1": {"age": 70}}, resolve_model=resolve
    )

    mid = len(young["time"]) // 2
    # Younger age -> lower hazard -> more reliable system.
    assert young["system"]["sf"][mid] > old["system"]["sf"][mid]
    assert young["mttf"] > old["mttf"]


def test_ph_node_without_selection_is_invalid():
    node = _ph_node("c1", "Engine")
    node["data"]["model"].pop("modelId")
    graph = {
        "nodes": _io_nodes() + [node],
        "edges": [_edge("input", "c1"), _edge("c1", "output")],
    }
    v = validate_graph(graph)
    assert not v["valid"]
    assert any("proportional-hazards model" in e for e in v["errors"])


def test_conditional_survival_matches_ratio():
    from surpyval import Weibull

    graph = {
        "unit": "Hours",
        "nodes": _io_nodes()
        + [_component("c1", "Pump", "weibull", [("alpha", 100), ("beta", 2)])],
        "edges": [_edge("input", "c1"), _edge("c1", "output")],
    }
    s = 50.0
    res = analyze(graph, t_max=100, conditional_age=s)
    W = Weibull.from_params([100, 2])
    t = np.asarray(res["time"])
    expected = W.sf(t + s) / W.sf(s)
    got = np.asarray(res["system"]["sf"], dtype=float)
    assert np.allclose(got, expected, atol=1e-6)
    assert got[0] == pytest.approx(1.0)  # R(0 | s) = 1
    assert res["conditional_age"] == s
    # Mean residual life at s is shorter than the unconditional MTTF here.
    assert res["mttf"] < analyze(graph, t_max=100)["mttf"]


def test_all_importance_measures_present_and_populated():
    """All six RePyability importance measures compute and are non-empty — guards
    against the whole importance block silently emptying (e.g. a renamed method)."""
    import json

    io = _io_nodes()
    c1 = _component("c1", "Pump", "weibull", [("alpha", 100), ("beta", 2)])
    c2 = _component("c2", "Valve", "exponential", [("failure_rate", 0.01)])
    graph = {
        "unit": "Hours",
        "nodes": io + [c1, c2],
        "edges": [_edge("input", "c1"), _edge("c1", "c2"), _edge("c2", "output")],
    }
    r = analyze(graph)
    json.dumps(r, allow_nan=False)  # no inf/nan leaks (RAW can blow up)
    imp = r["importance"]
    for key in ("birnbaum", "fussell_vesely", "risk_achievement_worth",
                "risk_reduction_worth", "criticality", "improvement_potential"):
        assert key in imp, key
        assert imp[key], f"{key} should be populated"
        assert set(imp[key]) == {"c1", "c2"}


def test_pinned_working_and_failed_override_the_model():
    """A node pinned working/failed (manual what-if) contributes as perfectly
    reliable / unreliable regardless of its non-repairable model."""
    import json

    io = _io_nodes()

    def pinned(comp, state):
        return {**comp, "data": {**comp["data"], "state": state}}

    c1 = _component("c1", "Pump", "weibull", [("alpha", 100), ("beta", 2)])
    c2 = _component("c2", "Valve", "exponential", [("failure_rate", 0.01)])

    # Series with c2 pinned failed -> the system is always failed.
    g = {
        "unit": "Hours",
        "nodes": io + [c1, pinned(c2, "failed")],
        "edges": [_edge("input", "c1"), _edge("c1", "c2"), _edge("c2", "output")],
    }
    r = analyze(g)
    json.dumps(r, allow_nan=False)  # forced 0/1 must not leak NaN/inf
    assert max(r["system"]["sf"]) == pytest.approx(0.0, abs=1e-9)

    # Parallel with c2 pinned working -> the system is always working.
    g2 = {
        "unit": "Hours",
        "nodes": io + [c1, pinned(c2, "working")],
        "edges": [
            _edge("input", "c1"), _edge("input", "c2"),
            _edge("c1", "output"), _edge("c2", "output"),
        ],
    }
    r2 = analyze(g2)
    assert min(r2["system"]["sf"]) == pytest.approx(1.0, abs=1e-9)

    # A pinned node needs no non-repairable model of its own.
    nomodel = {"id": "c3", "type": "component", "data": {"label": "spare", "state": "working"}}
    g3 = {
        "unit": "Hours",
        "nodes": io + [nomodel],
        "edges": [_edge("input", "c3"), _edge("c3", "output")],
    }
    r3 = analyze(g3)
    assert min(r3["system"]["sf"]) == pytest.approx(1.0, abs=1e-9)


def test_junction_is_a_knode_with_n_of_1_and_changes_nothing():
    """The builder's "junction" is a k-node with n = 1: a perfectly reliable gate
    that merges branches. It must be numerically invisible — funnelling a fan-in
    through one gives the same answer as wiring every branch to every successor,
    which is what makes it safe to offer as a tidying-up affordance."""
    left = [_component(f"a{i}", f"A{i}", "weibull", [("alpha", 900), ("beta", 1.4)])
            for i in (1, 2, 3)]
    right = [_component(f"b{i}", f"B{i}", "weibull", [("alpha", 900), ("beta", 1.4)])
             for i in (1, 2, 3)]
    ins = [_edge("input", n["id"]) for n in left]
    outs = [_edge(n["id"], "output") for n in right]

    mesh = analyze({
        "nodes": _io_nodes() + left + right,
        "edges": ins + [_edge(s["id"], t["id"]) for s in left for t in right] + outs,
    })
    junction = analyze({
        "nodes": _io_nodes() + left + right
        + [{"id": "j", "type": "knode", "data": {"label": "Junction", "n": 1, "k": 3}}],
        "edges": ins + [_edge(n["id"], "j") for n in left]
        + [_edge("j", n["id"]) for n in right] + outs,
    })

    assert junction["mttf"] == pytest.approx(mesh["mttf"], rel=1e-12)
    assert np.allclose(junction["system"]["sf"], mesh["system"]["sf"], rtol=1e-12)
    # And it really did cut the wiring down: 9 cross-edges become 3 + 3.
    assert len([e for s in left for e in right]) == 9


def test_bridge_network_is_supported_so_junctions_must_stay_optional():
    """A bridge is not series-parallel: c and d are cross-linked, so it can only
    be expressed with implicit joins. This is why the builder must never *force*
    branches through a junction."""
    comps = [_component(c, c.upper(), "weibull", [("alpha", 900), ("beta", 1.4)])
             for c in ("a", "b", "c", "d")]
    result = analyze({
        "nodes": _io_nodes() + comps,
        "edges": [_edge("input", "a"), _edge("input", "b"),
                  _edge("a", "c"), _edge("b", "d"), _edge("a", "d"),
                  _edge("c", "output"), _edge("d", "output")],
    })
    assert result["mttf"] > 0
    # The cross-link gives A two routes out, which a series-parallel-only
    # engine could not represent.
    paths = [sorted(p) for p in result["structure"]["min_path_sets"]]
    assert sorted(paths) == [["A", "C"], ["A", "D"], ["B", "D"]]


def test_placeholder_flag_on_model_is_ignored_by_analysis():
    """The assistant marks guessed starting-point models with ``placeholder:
    true`` inside ``data.model`` so the UI can badge them. The flag is purely
    presentational: analysis and validation must read straight past it and
    produce exactly what the same graph without the flag produces."""

    def graph(flag):
        c1 = _component("c1", "Pump", "weibull", [("alpha", 100), ("beta", 2)])
        c2 = _component("c2", "Valve", "exponential", [("failure_rate", 0.01)])
        if flag:
            c1["data"]["model"]["placeholder"] = True
            c2["data"]["model"]["placeholder"] = True
        return {
            "unit": "Hours",
            "nodes": _io_nodes() + [c1, c2],
            "edges": [_edge("input", "c1"), _edge("c1", "c2"), _edge("c2", "output")],
        }

    plain, flagged = analyze(graph(False)), analyze(graph(True))
    assert np.allclose(plain["system"]["sf"], flagged["system"]["sf"])
    assert plain["mttf"] == pytest.approx(flagged["mttf"])

    v = validate_graph(graph(True))
    assert v["valid"] and v["analytic"] and v["can_calculate"]
    assert v["errors"] == []


# ---------------------------------------------------------------------------
# Availability curve resampling (#80) and importance / criticality (#83)
# ---------------------------------------------------------------------------


def _series_repairable_graph():
    return {
        "unit": "hours",
        "repairable": True,
        "nodes": _io_nodes() + [
            _repairable_component("a", "A", 1000, 1.5, 2.0),
            _repairable_component("b", "B", 1500, 1.2, 2.0),
        ],
        "edges": [_edge("input", "a"), _edge("a", "b"), _edge("b", "output")],
    }


def test_resample_step_takes_latest_value_at_or_before_each_time():
    timeline = np.array([0.0, 1.0, 7.5, 8.0, 50.0])
    values = np.array([1.0, 0.9, 0.5, 0.7, 0.2])
    grid = np.array([0.0, 0.5, 1.0, 7.0, 7.5, 7.9, 8.0, 49.0, 100.0])
    out = ra._resample_step(timeline, values, grid)
    assert out.tolist() == [1.0, 1.0, 0.9, 0.9, 0.5, 0.5, 0.7, 0.7, 0.2]


def test_availability_curve_is_indexed_by_event_times_not_array_position(monkeypatch):
    """Regression for #80: the MC availability series is indexed by irregular
    event times, so a grid time must show the value at the latest event <= it,
    not the value at the same *fraction of the array*."""
    from types import SimpleNamespace

    t_sim = 100.0
    # Heavily front-loaded events: 900 in [0, 10), then 100 spread to t_sim.
    timeline = np.concatenate([np.linspace(0.0, 10.0, 900, endpoint=False),
                               np.linspace(10.0, t_sim, 100)])
    values = np.where(timeline < 10.0, 0.99, 0.5) - timeline * 1e-4
    band = (values - 0.01, values + 0.01)

    def fake_availability(self, t_simulation, **kwargs):
        return SimpleNamespace(
            timeline=timeline, availability=values,
            availability_interval=lambda confidence=0.95: band,
            mean_up_time=1.0, mean_down_time=1.0, failure_frequency=1.0,
            node_downtime={}, criticalities=None,
        )

    monkeypatch.setattr(ra.RepairableRBD, "availability", fake_availability)
    res = ra.analyze_availability(_series_repairable_graph(), t_simulation=t_sim)
    curve = res["curve"]
    t = np.asarray(curve["t"])
    assert len(t) == ra._GRID_POINTS
    assert t[0] == 0.0 and t[-1] == pytest.approx(t_sim)
    assert np.allclose(np.diff(t), t_sim / (ra._GRID_POINTS - 1))
    for i in (0, 17, ra._GRID_POINTS // 2, ra._GRID_POINTS - 1):
        j = np.searchsorted(timeline, t[i], side="right") - 1
        assert curve["availability"][i] == pytest.approx(values[j])
        assert curve["lower"][i] == pytest.approx(band[0][j])
        assert curve["upper"][i] == pytest.approx(band[1][j])
    # The midpoint (t=50) is in the 0.5 regime; the old positional indexing
    # read it from the dense early events (~0.99).
    assert curve["availability"][ra._GRID_POINTS // 2] < 0.6


def test_instrument_air_availability_importance_and_exact_figures(monkeypatch):
    from backend.services import samples

    monkeypatch.setattr(ra.limits, "_AVAIL_SIMS", 300)  # keep the suite quick
    graph = samples._instrument_air_availability_graph()
    res = ra.analyze_availability(graph)
    import json
    json.dumps(res)

    components = {n["id"] for n in graph["nodes"] if n["type"] == "component"}
    gates = {n["id"] for n in graph["nodes"] if n["type"] == "knode"}
    assert gates  # the sample has voting gates to exclude

    imp = res["importance"]
    assert set(imp) == components
    for nid, row in imp.items():
        for key in ("birnbaum", "fussell_vesely", "criticality",
                    "risk_achievement_worth", "risk_reduction_worth",
                    "improvement_potential", "unavailability_criticality"):
            assert row[key] is not None and np.isfinite(row[key]), (nid, key)
        assert 0.0 <= row["birnbaum"] <= 1.0
        assert row["risk_achievement_worth"] >= 1.0
    # Series blocks outrank a redundant compressor.
    assert imp["header"]["birnbaum"] > imp["compA"]["birnbaum"]

    crit = res["criticality"]
    assert set(crit) <= components and not (set(crit) & gates)
    for row in crit.values():
        for key in ("failure_criticality", "restoration_criticality",
                    "operational_criticality_up", "operational_criticality_down"):
            assert 0.0 <= row[key] <= 1.0

    # Exact steady-state MUT/MDT are finite and near the simulation estimates.
    assert res["figures_basis"] == {
        "mean_up_time": "exact", "mean_down_time": "exact", "failure_frequency": "exact",
    }
    sim = res["simulated"]
    for key in ("mean_up_time", "mean_down_time", "failure_frequency"):
        assert res[key] is not None and np.isfinite(res[key]) and res[key] > 0
        assert res[key] == pytest.approx(sim[key], rel=0.35), key


def test_availability_honours_pinned_blocks_without_repair_models(monkeypatch):
    monkeypatch.setattr(ra.limits, "_AVAIL_SIMS", 200)
    graph = _series_repairable_graph()
    graph["nodes"].append(_component("c", "C", "weibull", [("alpha", 50), ("beta", 1)]))
    graph["nodes"][-1]["data"]["state"] = "working"  # pinned: no repair needed
    graph["edges"] = [_edge("input", "a"), _edge("a", "c"), _edge("c", "b"),
                      _edge("b", "output")]
    res = ra.analyze_availability(graph)
    assert res["pinned"] == {"working": ["c"], "failed": []}
    assert res["importance"]["c"]["pinned"] == "working"
    assert res["importance"]["c"]["unavailability_criticality"] == 0.0
    # Pinning C working leaves the A-B series availability unchanged.
    base = ra.analyze_availability(_series_repairable_graph())
    assert res["steady_state_availability"] == pytest.approx(
        base["steady_state_availability"], rel=1e-9)


def test_auto_axis_is_sized_to_the_system_not_the_longest_lived_block():
    """A very reliable block (receiver at 1e-6/h) used to stretch the auto axis
    to millions of hours while the system was dead within ~50k h — the curve
    was a cliff at the left edge and importances were read at ~0 reliability."""
    from backend.services import samples

    g = next(s["graph"] for s in samples.SAMPLE_RBDS if s["id"] == "sample-rbd-instrument-air-design")
    r = analyze(g, resolve_subsystem=lambda _: None)
    t, sf = r["time"], r["system"]["sf"]
    assert t[-1] < 100_000                      # was ~4.6 million hours
    first_below_1pct = next(i for i, v in enumerate(sf) if v < 0.01)
    assert first_below_1pct > len(sf) * 0.6     # the curve uses the chart
    assert 0.8 < sf[min(range(len(t)), key=lambda k: abs(t[k] - r["importance"]["time"]))] < 0.99
    # An explicit t_max is still honoured exactly.
    assert analyze(g, resolve_subsystem=lambda _: None, t_max=5_000_000)["time"][-1] == 5_000_000


# ---------------------------------------------------------------------------
# The time the importance measures and the common-cause comparison are at
# ---------------------------------------------------------------------------
def _series_weibull_graph(n=3):
    ids = [f"b{i}" for i in range(n)]
    nodes = _io_nodes() + [
        _component(nid, f"Block {i + 1}", "weibull", [("alpha", 1000.0 * (i + 1)), ("beta", 1.5 + 0.5 * i)])
        for i, nid in enumerate(ids)
    ]
    chain = ["input", *ids, "output"]
    return {"nodes": nodes, "edges": [_edge(a, b) for a, b in zip(chain, chain[1:])], "unit": "hours"}


def test_default_importance_time_is_where_reliability_falls_to_90_percent():
    graph = _series_weibull_graph()
    res = ra.analyze(graph)
    imp = res["importance"]
    assert imp["time_basis"] == "reliability_90"
    assert imp["reliability"] == pytest.approx(0.9, abs=1e-9)
    # Solved for, so it doesn't move with the time axis asked for.
    wider = ra.analyze(graph, t_max=3 * res["time"][-1])
    assert wider["importance"]["time"] == pytest.approx(imp["time"], rel=1e-9)
    assert wider["importance"]["birnbaum"] == pytest.approx(imp["birnbaum"], rel=1e-6)
    # The design life at 90% is the same time.
    life = ra.analyze(graph, target_reliability=0.9)["design_life"]["time"]
    assert life == pytest.approx(imp["time"], rel=1e-6)


def test_default_importance_time_falls_back_when_90_percent_is_off_the_axis():
    graph = _series_weibull_graph()
    full = ra.analyze(graph)
    short = ra.analyze(graph, t_max=full["importance"]["time"] / 2)
    imp = short["importance"]
    # The axis ends before the reliability reaches 90%: its closest point.
    assert imp["time_basis"] == "closest_to_90"
    assert imp["time"] == pytest.approx(short["time"][-1])
    assert imp["reliability"] == pytest.approx(short["system"]["sf"][-1], abs=1e-12)


def test_evaluate_at_sets_the_importance_time():
    graph = _series_weibull_graph()
    t = 321.0
    res = ra.analyze(graph, evaluate_at=t)
    imp = res["importance"]
    assert imp["time"] == t and imp["time_basis"] == "given"
    rbd, *_ = ra._build_rbd(graph)
    assert imp["reliability"] == pytest.approx(float(rbd.sf(t)), abs=1e-12)
    birnbaum = rbd.birnbaum_importance(t)
    for node, value in imp["birnbaum"].items():
        assert value == pytest.approx(float(np.atleast_1d(birnbaum[node])[0]), abs=1e-12)
    # A different time gives different measures; nothing else moves (the
    # curve gains the asked time as one more point, where the default run
    # has its half-axis answer time instead).
    default = ra.analyze(graph)
    assert default["importance"]["birnbaum"] != imp["birnbaum"]
    assert default["mttf"] == res["mttf"]
    assert t in res["time"] and t not in default["time"]
    half = default["answer_time"]
    assert res["answer_time"] == t and half in default["time"] and half not in res["time"]
    i = res["time"].index(t)
    j = default["time"].index(half)
    assert res["system"]["sf"][:i] + res["system"]["sf"][i + 1:] == \
        default["system"]["sf"][:j] + default["system"]["sf"][j + 1:]


@pytest.mark.parametrize("bad", [0, -5, float("nan"), float("inf"), "soon", True])
def test_evaluate_at_must_be_a_positive_number(bad):
    with pytest.raises(AnalysisError, match="positive number"):
        ra.analyze(_series_weibull_graph(), evaluate_at=bad)


def test_common_cause_comparison_is_at_the_importance_time():
    from backend.services import samples

    graph = samples._instrument_air_design_graph()
    default = ra.analyze(graph)
    assert default["ccf"]["time"] == default["importance"]["time"]
    assert default["ccf"]["time_basis"] == "reliability_90"
    assert default["ccf"]["reliability_with"] == pytest.approx(0.9, abs=1e-9)
    t = 5000.0
    res = ra.analyze(graph, evaluate_at=t)
    ccf = res["ccf"]
    assert ccf["time"] == t and ccf["time_basis"] == "given"
    rbd, *_rest, baseline = ra._build_rbd(graph)
    assert ccf["reliability_with"] == pytest.approx(float(rbd.sf(t)), abs=1e-12)
    assert ccf["reliability_without"] == pytest.approx(float(baseline.sf(t)), abs=1e-12)
    assert ccf["reliability_without"] > ccf["reliability_with"]


def test_a_life_invented_when_built_from_the_tree_counts_as_no_model():
    """Diagrams made from a structure before used a 1,000-hour placeholder for a position with no
    model, and the results included it. It counts as no model now: no figure, the block named, and
    a block marked Working (never fails) needs none."""
    invented = {"distribution_id": "exponential", "params": [{"name": "failure_rate", "value": 0.001}],
                "placeholder": True}
    real = {"source": "params", "distribution_id": "weibull",
            "params": [{"name": "alpha", "value": 900}, {"name": "beta", "value": 1.4}]}
    graph = {"nodes": _io_nodes() + [
        {"id": "a", "type": "component", "data": {"label": "Airframe", "model": invented,
                                                  "model_source": "A placeholder: no model in use"}},
        {"id": "b", "type": "component", "data": {"label": "Rotor", "model": real}}],
        "edges": [_edge("input", "a"), _edge("a", "b"), _edge("b", "output")]}
    with pytest.raises(AnalysisError, match="This block needs a life model.*Airframe"):
        analyze(graph)
    v = validate_graph(graph)
    assert not v["can_calculate"] and v["needs_model"] == [{"id": "a", "label": "Airframe"}]
    # Marked as never failing: the system is the rotor alone.
    graph["nodes"][2]["data"]["state"] = "working"
    import math

    assert analyze(graph)["mttf"] == pytest.approx(900 * math.gamma(1 + 1 / 1.4), rel=1e-3)


def test_a_sub_system_block_never_needs_a_model_of_its_own():
    from backend.services.rbd_analysis import blocks_needing_models

    graph = {"nodes": _io_nodes() + [
        {"id": "s", "type": "component", "data": {"label": "Gimbal", "rbd": {"id": "r1"}}},
        {"id": "c", "type": "component", "data": {"label": "Comms"}}]}
    assert blocks_needing_models(graph) == [{"id": "c", "label": "Comms"}]


def test_a_block_set_to_failed_in_a_common_cause_group_is_named_before_and_at_calculate():
    """RePyability doesn't work a beta-factor group out with a member held: the check said "Valid"
    and Calculate failed with nothing to act on. A shock group takes one, so it isn't refused."""
    def graph(group, state="failed"):
        return {
            "nodes": [*_io_nodes(),
                      
                      _component("a", "Compressor A", "weibull", [("alpha", 1000), ("beta", 2.0)]), _component("b", "Compressor B", "weibull", [("alpha", 1000), ("beta", 2.0)])],
            "edges": [{"source": "input", "target": n} for n in "ab"] + [{"source": n, "target": "output"} for n in "ab"],
            "ccf_groups": [{"id": "g1", "members": ["a", "b"], **group}],
            "held": state,
        }

    def held(g):
        next(n for n in g["nodes"] if n["id"] == "a")["data"]["state"] = g.pop("held")
        return g

    for state in ("failed", "working"):
        g = held(graph({"beta": 0.1}, state))
        out = validate_graph(g)
        assert not out["valid"] and not out["can_calculate"]
        assert out["errors"] == [
            f"Compressor A is set to {state} and is in a common-cause group with Compressor B. The two can't be "
            "worked out together yet: set its status back to Not set, or take it out of the group "
            "(Common-cause groups in the builder)."]
        with pytest.raises(AnalysisError) as exc:
            analyze(g)
        assert str(exc.value) == out["errors"][0]
    shocks = held(graph({"shocks": {"rate": 1e-4, "p": 0.5}}))
    assert validate_graph(shocks)["valid"]
    assert analyze(shocks)["mttf"] > 0
