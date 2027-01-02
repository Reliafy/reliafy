"""The alpha-factor model in an RBD's common-cause groups (RePyability v0.20
``AlphaFactor``), beside the beta factor and MGL.

The worked case: a 2-out-of-3 level trip whose transmitters each fail 0.4% on
demand. Independent, with MGL (beta 0.08, gamma 0.35) and with the plant
database's alpha factors (0.95, 0.035, 0.015)."""

import copy
import json

import pytest
import surpyval as sp
from repyability import MGL, AlphaFactor, CCFGroup, NonRepairableRBD, PerfectReliability

from backend.services import rbd_ccf_models, rbd_edit, rbd_export, rbd_import, rbd_json
from backend.services import rbd_analysis as ra
from backend.tests.test_rbd_block_options import E, _block, _graph
from backend.tests.test_rbd_export import _run

ALPHA = [0.95, 0.035, 0.015]


def _trip(group=None, model=None):
    model = model or {"kind": "per_demand", "reliability": 0.996}
    blocks = [_block(n, model) for n in ("a", "b", "c")]
    vote = {"id": "v", "type": "knode", "label": "2oo3", "n": 2, "k": 3}
    edges = [e for n in "abc" for e in (("input", n), (n, "v"))] + [("v", "output")]
    groups = [{"id": "ccf-1", "members": ["a", "b", "c"], **group}] if group else []
    return _graph([*blocks, vote], edges, **({"ccf_groups": groups} if groups else {}))


def _ff(graph):
    """The trip's chance of failing on its demand."""
    return 1.0 - ra.analyze(graph, at_times=[1.0])["at"]["sf"][0]


def _direct(ccf_model=None):
    q = sp.FixedEventProbability.from_params(0.004)
    edges = [("s", "a"), ("s", "b"), ("s", "c"), ("a", "v"), ("b", "v"), ("c", "v"), ("v", "t")]
    return NonRepairableRBD(edges, {"a": q, "b": q, "c": q, "v": PerfectReliability}, k={"v": 2},
                            ccf_groups=[CCFGroup(["a", "b", "c"], ccf_model)] if ccf_model else None)


def test_independent_mgl_and_alpha_factor_on_demand():
    assert _ff(_trip()) == pytest.approx(4.7872e-05, rel=2e-3)
    mgl = {"beta": 0.08, "mgl": [0.35], "basis": "probability"}
    assert _ff(_trip(mgl)) == pytest.approx(0.00046451, rel=2e-3)
    alpha = {"alpha": ALPHA, "beta": 0.05, "basis": "probability"}
    assert _ff(_trip(alpha)) == pytest.approx(0.0003132, abs=6.264e-07)
    # The same as RePyability's AlphaFactor on the same trip, to the last digit.
    assert _ff(_trip(alpha)) == pytest.approx(float(_direct(AlphaFactor(ALPHA)).ff()), rel=1e-9)


def test_the_testing_scheme_and_the_rate_basis_go_to_repyability():
    life = E(1e-3)
    on_rate = _trip({"alpha": ALPHA, "beta": 0.05}, model=life)
    e = sp.Exponential.from_params([1e-3])
    edges = [("s", "a"), ("s", "b"), ("s", "c"), ("a", "v"), ("b", "v"), ("c", "v"), ("v", "t")]

    def direct(model):
        return NonRepairableRBD(edges, {"a": e, "b": e, "c": e, "v": PerfectReliability}, k={"v": 2},
                                ccf_groups=[CCFGroup(["a", "b", "c"], model)])

    got = ra.analyze(on_rate, at_times=[300.0])["at"]["sf"][0]
    assert got == pytest.approx(float(direct(AlphaFactor(ALPHA, basis="rate")).sf(300.0)), rel=1e-9)
    ns = _trip({"alpha": ALPHA, "testing": "non-staggered", "beta": 0.1}, model=life)
    got_ns = ra.analyze(ns, at_times=[300.0])["at"]["sf"][0]
    assert got_ns == pytest.approx(
        float(direct(AlphaFactor(ALPHA, testing="non-staggered", basis="rate")).sf(300.0)), rel=1e-9)
    assert got_ns != pytest.approx(got, rel=1e-6)


def test_the_implied_beta():
    assert rbd_ccf_models.implied_beta(ALPHA) == pytest.approx(0.05)
    # Non-staggered: 1 - alpha_1 / (alpha_1 + 2 alpha_2 + 3 alpha_3).
    assert rbd_ccf_models.implied_beta(ALPHA, "non-staggered") == pytest.approx(1 - 0.95 / 1.065)
    # The stored beta is only for what reads a beta: the analysis uses the alpha factors.
    stale = _trip({"alpha": ALPHA, "beta": 0.5, "basis": "probability"})
    assert _ff(stale) == pytest.approx(0.0003132, abs=6.264e-07)
    out = ra.analyze(_trip({"alpha": ALPHA, "beta": 0.5, "basis": "probability"}))
    assert out["ccf"]["groups"][0]["beta"] == pytest.approx(0.05)
    assert out["ccf"]["groups"][0]["alpha"] == ALPHA


def test_alpha_factors_are_checked():
    errors = ra.validate_graph(_trip({"alpha": [0.95, 0.05], "beta": 0.05}))["errors"]
    assert any("needs 3 alpha factors" in e for e in errors), errors
    errors = ra.validate_graph(_trip({"alpha": [0.9, 0.2, 0.1], "beta": 0.1}))["errors"]
    assert any("add up to 1" in e for e in errors), errors
    errors = ra.validate_graph(_trip({"alpha": ALPHA, "beta": 0.05, "testing": "sometimes"}))["errors"]
    assert any("testing" in e for e in errors), errors
    # A rounded table (within 1% of 1) is scaled, as RePyability does.
    assert ra.validate_graph(_trip({"alpha": [0.95, 0.035, 0.0151], "beta": 0.05}))["errors"] == []


def test_alpha_factors_over_edit_rbd_and_member_removal():
    g = _trip()
    out = rbd_edit.apply_ops(g, [{"op": "add_ccf", "members": ["a", "b", "c"], "alpha": ALPHA}], "T")
    group = out.graph["ccf_groups"][0]
    assert group["alpha"] == pytest.approx(ALPHA) and group["beta"] == pytest.approx(0.05)
    with pytest.raises(rbd_edit.EditError, match="takes 3 alpha factors"):
        rbd_edit.apply_ops(g, [{"op": "add_ccf", "members": ["a", "b", "c"], "alpha": [0.9, 0.1]}], "T")
    with pytest.raises(rbd_edit.EditError, match="not both"):
        rbd_edit.apply_ops(g, [{"op": "add_ccf", "members": ["a", "b", "c"], "alpha": ALPHA, "beta": 0.1}], "T")
    ns = rbd_edit.apply_ops(g, [{"op": "add_ccf", "members": ["a", "b", "c"], "alpha": ALPHA,
                                 "testing": "non-staggered"}], "T")
    assert ns.graph["ccf_groups"][0]["testing"] == "non-staggered"
    gone = rbd_edit.apply_ops(out.graph, [{"op": "remove_node", "id": "c", "reconnect": "none"}], "T")
    left = gone.graph["ccf_groups"][0]
    assert "alpha" not in left and left["members"] == ["a", "b"] and left["beta"] == pytest.approx(0.05)
    assert "beta factor now" in gone.applied[0]


def test_alpha_factors_export_and_import(tmp_path):
    g = _trip({"alpha": ALPHA, "beta": 0.05}, model=E(1e-3))
    core = {k: v for k, v in rbd_json.to_document(g, "Trip").items() if k != "reliafy"}
    assert core["ccf_groups"][0]["model"] == {"kind": "alpha_factor", "alphas": pytest.approx(ALPHA),
                                              "testing": "staggered", "basis": "rate"}
    # RePyability reads the document as it reads its own.
    from repyability.rbd.serialisation import _ccf_from_list

    (group,) = _ccf_from_list(core["ccf_groups"])
    assert group.model == AlphaFactor(ALPHA, basis="rate")
    [d] = rbd_import.import_file(json.dumps(core).encode(), "t.json")
    back = d.graph["ccf_groups"][0]
    assert back["alpha"] == pytest.approx(ALPHA) and back["beta"] == pytest.approx(0.05)
    code = rbd_export.to_python(g, "Trip")
    assert "AlphaFactor([0.95, 0.035, 0.015], basis='rate')" in code
    res, _ = _run(code, tmp_path, name="trip.py", n_sims="20")
    assert res["mttf"] == pytest.approx(ra.analyze(g)["mttf"], rel=1e-3)


def test_the_fault_tree_says_it_draws_no_alpha_factor_group():
    from backend.services.rbd_fault_tree import fault_tree

    with pytest.raises(ra.AnalysisError, match="alpha factors"):
        fault_tree(_trip({"alpha": ALPHA, "beta": 0.05}, model=E(1e-3)), t=100.0)


def test_mgl_still_builds_as_before():
    mgl = _trip({"beta": 0.08, "mgl": [0.35], "basis": "probability"})
    assert _ff(mgl) == pytest.approx(float(_direct(MGL(0.08, 0.35)).ff()), rel=1e-9)


def test_a_saved_diagram_from_before_loads_and_answers_unchanged(client):
    """A diagram saved before alpha factors (beta and MGL groups, no new keys)
    reads back exactly as stored and gives the same answer."""
    old = _trip({"beta": 0.08, "mgl": [0.35], "basis": "probability"})
    stored = copy.deepcopy(old)
    r = client.post("/api/rbds", json={"name": "Old trip", "graph": old})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    got = client.get(f"/api/rbds/{rid}").json()
    graph = got.get("graph", got)
    assert graph["ccf_groups"] == stored["ccf_groups"]
    assert {n["id"]: n.get("model") for n in graph["nodes"]} == {n["id"]: n.get("model") for n in stored["nodes"]}
    assert _ff(graph) == pytest.approx(0.00046451, rel=2e-3)


OPSA_ALPHA = """<?xml version="1.0"?>
<opsa-mef name="trip">
  <define-fault-tree name="Trip">
    <define-gate name="Top"><atleast min="2">
      <event name="T1"/><event name="T2"/><event name="T3"/>
    </atleast></define-gate>
  </define-fault-tree>
  <define-CCF-group name="Transmitters" model="alpha-factor">
    <members><basic-event name="T1"/><basic-event name="T2"/><basic-event name="T3"/></members>
    <distribution><exponential><float value="1e-4"/><system-mission-time/></exponential></distribution>
    <factor level="1"><float value="0.95"/></factor>
    <factor level="2"><float value="0.035"/></factor>
    <factor level="3"><float value="0.015"/></factor>
  </define-CCF-group>
</opsa-mef>
"""


def test_an_open_psa_alpha_factor_group_is_imported():
    from backend.services.rbd_graph import normalize_graph
    from backend.services.rbd_import import openpsa

    (d,) = openpsa.parse(OPSA_ALPHA.encode(), "trip.xml")
    graph = normalize_graph(d.graph)
    (group,) = graph["ccf_groups"]
    assert group["alpha"] == pytest.approx(ALPHA) and group["beta"] == pytest.approx(0.05)
    assert len(group["members"]) == 3
    assert ra.validate_graph(graph)["errors"] == []
    # A level missing: skipped, with the reason.
    (bad,) = openpsa.parse(OPSA_ALPHA.replace('<factor level="3"><float value="0.015"/></factor>', "").encode(), "t.xml")
    assert not bad.graph.get("ccf_groups")
    assert any("level from 1 to 3" in w for w in bad.warnings)


from backend.tests.test_rbd_uncertainty import client  # noqa: E402,F401 - fixture (signed in as one user)
