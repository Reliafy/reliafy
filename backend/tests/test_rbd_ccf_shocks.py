"""Common-cause shocks in an RBD's common-cause groups (RePyability v0.20
``Shocks``): outside events at a rate of their own, each failing every member
(or each member with a chance), added to the members' own lives."""

import json
import math

import pytest
import surpyval as sp
from repyability import CCFGroup, NonRepairableRBD, Shocks

from backend.services import rbd_edit, rbd_export, rbd_import, rbd_json
from backend.services import rbd_analysis as ra
from backend.tests.test_rbd_block_options import E, W, _block, _parallel
from backend.tests.test_rbd_export import _run

PAIR = [("s", "a"), ("s", "b"), ("a", "t"), ("b", "t")]


def _pumps(shocks=None, b_model=None, repairable=False):
    """Two pumps in parallel, the second of another make unless ``b_model`` says so."""
    group = [{"id": "ccf-1", "members": ["a", "b"], "shocks": shocks}] if shocks else []
    extra = {"repair": E(0.1)} if repairable else {}
    return _parallel(_block("a", E(1e-3), **extra), _block("b", b_model or W(2000, 2), **extra),
                     repairable=repairable, **({"ccf_groups": group} if group else {}))


def _direct(rate, p=1.0):
    return NonRepairableRBD(PAIR, {"a": sp.Exponential.from_params([1e-3]), "b": sp.Weibull.from_params([2000, 2])},
                            ccf_groups=[CCFGroup(["a", "b"], Shocks(rate, p))])


def test_shocks_that_fail_both_by_hand():
    # Once every 10,000 hours, each shock failing both: R = R_pair(t) * exp(-t / 10,000).
    out = ra.analyze(_pumps({"rate": 1e-4}, b_model=E(1e-3)), at_times=[500.0])
    pair = 1 - (1 - math.exp(-0.5)) ** 2
    assert out["at"]["sf"][0] == pytest.approx(pair * math.exp(-0.05), rel=1e-9)


def test_shocks_are_repyabilitys_on_members_that_differ():
    out = ra.analyze(_pumps({"rate": 1e-4, "p": 0.6}), at_times=[500.0])
    direct = _direct(1e-4, 0.6)
    assert out["at"]["sf"][0] == pytest.approx(float(direct.sf(500.0)), rel=1e-9)
    assert out["mttf"] == pytest.approx(float(direct.mean()), rel=1e-6)
    # The members needn't be alike: no "mixes different models" warning.
    assert ra.validate_graph(_pumps({"rate": 1e-4}))["warnings"] == []


def test_the_result_names_the_shocks_not_their_internal_nodes():
    out = ra.analyze(_pumps({"rate": 1e-4}))
    text = json.dumps(out)
    assert "('shock'" not in text
    assert ["Shock on A & B"] in out["structure"]["min_cut_sets"]
    assert {n["id"] for n in out["nodes"]} == {"a", "b"}
    group = out["ccf"]["groups"][0]
    assert group["method"] == "shocks" and group["shocks"] == {"rate": 1e-4}
    assert out["ccf"]["reliability_with"] < out["ccf"]["reliability_without"]


def test_shocks_are_checked():
    assert any("rate above 0" in e for e in ra.validate_graph(_pumps({"rate": 0}))["errors"])
    assert any("at most 100%" in e for e in ra.validate_graph(_pumps({"rate": 1e-4, "p": 1.5}))["errors"])
    # A repairable diagram's figures don't follow shocks yet: said, never left out quietly.
    rep = _pumps({"rate": 1e-4}, b_model=E(1e-3), repairable=True)
    assert any("repairable" in e for e in ra.validate_graph(rep)["errors"])
    with pytest.raises(ra.AnalysisError, match="RePyability only simulates them"):
        ra.analyze_availability(rep, simulate=False)


def test_shocks_over_edit_rbd():
    g = _pumps()
    out = rbd_edit.apply_ops(g, [{"op": "add_ccf", "members": ["a", "b"], "shocks": {"rate": 5e-5}}], "T")
    assert out.graph["ccf_groups"][0]["shocks"] == {"rate": 5e-5, "p": 1.0}
    assert "once every 20000" in out.applied[0]
    with pytest.raises(rbd_edit.EditError, match="not both"):
        rbd_edit.apply_ops(g, [{"op": "add_ccf", "members": ["a", "b"], "shocks": {"rate": 5e-5}, "beta": 0.1}], "T")
    with pytest.raises(rbd_edit.EditError, match="rate above 0"):
        rbd_edit.apply_ops(g, [{"op": "add_ccf", "members": ["a", "b"], "shocks": {"rate": 0}}], "T")


def test_shocks_export_and_import(tmp_path):
    g = _pumps({"rate": 1e-4, "p": 0.6})
    core = {k: v for k, v in rbd_json.to_document(g, "Pumps").items() if k != "reliafy"}
    assert core["ccf_groups"][0]["model"] == {"kind": "shocks", "rate": 1e-4, "p": 0.6, "lethal_rate": 0.0}
    from repyability.rbd.serialisation import _ccf_from_list

    (group,) = _ccf_from_list(core["ccf_groups"])
    assert group.model == Shocks(1e-4, 0.6)
    [d] = rbd_import.import_file(json.dumps(core).encode(), "p.json")
    assert d.graph["ccf_groups"][0]["shocks"] == {"rate": 1e-4, "p": 0.6}
    code = rbd_export.to_python(g, "Pumps")
    assert "Shocks(rate=0.0001, p=0.6)" in code
    res, _ = _run(code, tmp_path, name="pumps.py", n_sims="20")
    assert res["mttf"] == pytest.approx(ra.analyze(g)["mttf"], rel=1e-3)


def test_the_fault_tree_says_it_draws_no_shocks():
    from backend.services.rbd_fault_tree import fault_tree

    with pytest.raises(ra.AnalysisError, match="shocks at a rate"):
        fault_tree(_pumps({"rate": 1e-4, "p": 0.6}), t=100.0)


def test_the_band_takes_the_shocks():
    from backend.tests.test_rbd_uncertainty import FIT, _edges, _node, _resolver, _saved
    from backend.tests.test_rbd_uncertainty import _graph as fitted_graph

    g = fitted_graph([_node("a", _saved("m1", FIT)), _node("b", _saved("m1", FIT))],
                     _edges(("input", "a"), ("input", "b"), ("a", "output"), ("b", "output")))
    g["ccf_groups"] = [{"id": "ccf-1", "members": ["a", "b"], "shocks": {"rate": 1e-3}}]
    with_shocks = ra.analyze(g, resolve_model=_resolver({"m1": FIT}), band={"level": 0.9})
    b10 = with_shocks["band"]["blife"]["b10"]
    assert b10["lower"] < with_shocks["blife"]["b10"] < b10["upper"]
    g.pop("ccf_groups")
    without = ra.analyze(g, resolve_model=_resolver({"m1": FIT}), band={"level": 0.9})
    assert b10["bound"] < without["band"]["blife"]["b10"]["bound"]


def test_a_saved_diagram_from_before_loads_and_answers_unchanged(client):
    """A diagram saved before shocks (a beta-factor group, no new keys) reads back
    exactly as stored and gives the same answer."""
    old = _pumps(b_model=E(1e-3))
    old["ccf_groups"] = [{"id": "ccf-1", "members": ["a", "b"], "beta": 0.1}]
    before = ra.analyze(old, at_times=[500.0])["at"]["sf"][0]
    r = client.post("/api/rbds", json={"name": "Old pumps", "graph": old})
    assert r.status_code == 200, r.text
    got = client.get(f"/api/rbds/{r.json()['id']}").json()
    graph = got.get("graph", got)
    assert graph["ccf_groups"] == old["ccf_groups"]
    assert ra.analyze(graph, at_times=[500.0])["at"]["sf"][0] == pytest.approx(before, rel=1e-12)


from backend.tests.test_rbd_uncertainty import client  # noqa: E402,F401 - fixture (signed in as one user)
