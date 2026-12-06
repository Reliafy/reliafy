"""NOT and dynamic gates (PAND, SPARE, SEQ) in fault trees built by hand
(backend/services/fault_trees.py), each held to a probability worked by hand,
and the Galileo import that keeps spare, PAND and SEQ gates as gates."""

import math

import pytest

from backend.services import fault_trees as F
from backend.tests.test_fault_trees import _ev, _gate, _tree, client  # noqa: F401 - the API fixture


def _spare(nid, inputs, dormancy=None):
    g = _gate(nid, "spare", inputs)
    if dormancy is not None:
        g["dormancy"] = dormancy
    return g


# ---- NOT gates: a non-coherent tree --------------------------------------------


def _not_tree():
    # Top occurs if a and b occur, or c occurs while a has not.
    return _tree(_gate("top", "or", ["ab", "nac"]), _gate("ab", "and", ["a", "b"]),
                 _gate("nac", "and", ["na", "c"]), _gate("na", "not", ["a"]),
                 _ev("a", 0.1), _ev("b", 0.2), _ev("c", 0.3))


def test_not_gate_top_event_by_hand():
    r = F.analyse(_not_tree())
    # P(a b) + P(not a, c): the two branches are disjoint (a and not a) = 0.1 * 0.2 + 0.9 * 0.3.
    assert r["top_event_probability"] == pytest.approx(0.29, abs=1e-12)
    assert r["logic"] == "non_coherent" and r["method"] == "exact_bdd"
    gates = {g["node_id"]: g for g in r["gates"]}
    assert gates["na"]["kind"] == "not" and gates["na"]["probability"] == pytest.approx(0.9)
    assert gates["nac"]["probability"] == pytest.approx(0.27)


def test_not_gate_cut_sets_are_prime_implicants():
    cuts = F.analyse(_not_tree())["cut_sets"]
    assert cuts["basis"] == "prime_implicants" and cuts["count"] == 3 and cuts["complete"]
    rows = [(c["events"], c["not_occurred"], c["probability"]) for c in cuts["listed"]]
    # c with a not occurred: 0.3 * 0.9; b and c (the consensus, which no gate spells out): 0.2 * 0.3;
    # a and b: 0.1 * 0.2. Most likely first.
    assert [(e, n) for e, n, _ in rows] == [(["c"], ["a"]), (["c", "b"], []), (["b", "a"], [])]
    assert [p for *_, p in rows] == pytest.approx([0.27, 0.06, 0.02])
    assert cuts["probability_sum"] is None  # not an upper bound without coherence


def test_not_gate_importance_is_birnbaum_and_conditionals_only():
    events = {e["id"]: e["importance"] for e in F.analyse(_not_tree())["events"]}
    # a occurring makes the top event LESS likely: P(top | a) = 0.2, P(top | not a) = 0.3.
    assert events["a"] == pytest.approx({"birnbaum": -0.1, "given_occurred": 0.2, "given_not_occurred": 0.3})
    assert events["c"]["birnbaum"] == pytest.approx(0.9)  # 0.92 - 0.02
    assert "fussell_vesely" not in events["a"] and "risk_achievement_worth" not in events["a"]


def test_not_gate_over_time():
    # a AND NOT b, exponential: (1 - e^{-λa t}) e^{-λb t}.
    tree = _tree(_gate("top", "and", ["a", "nb"]), _gate("nb", "not", ["b"]), _ev("a", rate=1e-3),
                 _ev("b", rate=2e-3))
    r = F.analyse(tree, t=500.0)
    assert r["top_event_probability"] == pytest.approx((1 - math.exp(-0.5)) * math.exp(-1.0), rel=1e-9)
    assert r["curve"] is not None


def test_not_gate_takes_one_input():
    # Saved in progress with two (the editor adds one at a time), but not analysed.
    tree = _tree(_gate("top", "not", ["a", "b"]), _ev("a", 0.1), _ev("b", 0.1))
    with pytest.raises(F.FaultTreeError, match="NOT gate “top” takes one input but has 2"):
        F.analyse(tree)


def test_not_gate_exports_to_openpsa_and_refuses_an_rbd():
    xml, _ = F.to_openpsa("x", _not_tree())
    assert "<not>" in xml and "</not>" in xml
    with pytest.raises(F.FaultTreeError, match="NOT gates"):
        F.to_rbd_graph(_not_tree())


# ---- dynamic gates: numerical integration ------------------------------------------


L1, L2, T = 1e-3, 2e-3, 1000.0


def _hypo(l1, l2, t):
    """P(X1 + X2 <= t), exponential X1, X2 (rates differ): a cold spare, and a sequence."""
    return 1 - (l2 * math.exp(-l1 * t) - l1 * math.exp(-l2 * t)) / (l2 - l1)


def test_pand_by_hand():
    # P(A fails before B, both by t) = ∫0^t λ1 e^{-λ1 s}(e^{-λ2 s} - e^{-λ2 t}) ds.
    tree = _tree(_gate("top", "pand", ["a", "b"]), _ev("a", rate=L1), _ev("b", rate=L2))
    r = F.analyse(tree, t=T)
    want = L1 / (L1 + L2) * (1 - math.exp(-(L1 + L2) * T)) - math.exp(-L2 * T) * (1 - math.exp(-L1 * T))
    assert r["top_event_probability"] == pytest.approx(want, abs=1e-8)
    assert r["logic"] == "dynamic" and r["method"] == "integration"
    assert r["cut_sets"]["basis"] == "none" and r["cut_sets"]["listed"] == []


def test_cold_spare_by_hand():
    r = F.analyse(_tree(_spare("top", ["p", "s"]), _ev("p", rate=L1), _ev("s", rate=L2)), t=T)
    assert r["top_event_probability"] == pytest.approx(_hypo(L1, L2, T), abs=1e-8)
    assert r["gates"][0]["kind"] == "spare" and r["gates"][0]["dormancy"] == 0.0


def test_warm_spare_by_hand():
    # Equal rates λ, dormancy 1/2: a spare ages at half speed in reserve, and is memoryless once
    # switched in, so F(t) = 1 - e^{-λt} - 2 e^{-λt}(1 - e^{-λt/2}).
    r = F.analyse(_tree(_spare("top", ["p", "s"], 0.5), _ev("p", rate=L1), _ev("s", rate=L1)), t=T)
    x = L1 * T
    assert r["top_event_probability"] == pytest.approx(1 - math.exp(-x) - 2 * math.exp(-x) * (1 - math.exp(-x / 2)),
                                                       abs=1e-8)


def test_hot_spare_is_parallel():
    r = F.analyse(_tree(_spare("top", ["p", "s"], 1.0), _ev("p", rate=L1), _ev("s", rate=L2)), t=T)
    assert r["top_event_probability"] == pytest.approx((1 - math.exp(-L1 * T)) * (1 - math.exp(-L2 * T)), abs=1e-8)


def test_spare_with_a_gate_as_primary():
    # Primary: a OR b, exponential at λa + λb; one cold spare c.
    tree = _tree(_spare("top", ["g", "c"]), _gate("g", "or", ["a", "b"]), _ev("a", rate=L1), _ev("b", rate=L2),
                 _ev("c", rate=L1))
    r = F.analyse(tree, t=T)
    assert r["top_event_probability"] == pytest.approx(_hypo(L1 + L2, L1, T), abs=1e-8)


def test_seq_by_hand():
    # Each member starts ageing when the one before it occurs: the sum of their lives.
    r = F.analyse(_tree(_gate("top", "seq", ["a", "b"]), _ev("a", rate=L1), _ev("b", rate=L2)), t=T)
    assert r["top_event_probability"] == pytest.approx(_hypo(L1, L2, T), abs=1e-8)


def test_static_gates_over_a_dynamic_gate():
    tree = _tree(_gate("top", "or", ["g", "x"]), _spare("g", ["p", "s"]), _ev("p", rate=L1), _ev("s", rate=L2),
                 _ev("x", 0.01))
    r = F.analyse(tree, t=T)
    assert r["top_event_probability"] == pytest.approx(1 - (1 - _hypo(L1, L2, T)) * 0.99, abs=1e-8)
    gates = {g["node_id"]: g for g in r["gates"]}
    assert gates["g"]["probability"] == pytest.approx(_hypo(L1, L2, T), abs=1e-8)
    assert all(e["importance"] == {} for e in r["events"])


def test_dynamic_gate_sharing_events_is_refused_plainly():
    tree = _tree(_gate("top", "and", ["g", "h"]), _gate("g", "pand", ["a", "b"]), _gate("h", "or", ["a", "c"]),
                 _ev("a", rate=L1), _ev("b", rate=L1), _ev("c", rate=L1))
    with pytest.raises(F.FaultTreeError, match="share basic events"):
        F.analyse(tree)


def test_dynamic_gate_rules_before_analysis():
    with pytest.raises(F.FaultTreeError, match="SPARE gate “top”: its spare “G” must be a basic event"):
        F.analyse(_tree(_spare("top", ["a", "g"]), _ev("a", rate=L1), _gate("g", "or", ["b"], label="G"),
                        _ev("b", rate=L1)))
    with pytest.raises(F.FaultTreeError, match="PAND gate .* needs at least two inputs"):
        F.analyse(_tree(_gate("top", "pand", ["a"]), _ev("a", rate=L1)))
    with pytest.raises(F.FaultTreeError, match="both NOT gates and dynamic gates"):
        F.analyse(_tree(_gate("top", "or", ["g", "n"]), _gate("g", "pand", ["a", "b"]), _gate("n", "not", ["c"]),
                        _ev("a", rate=L1), _ev("b", rate=L1), _ev("c", rate=L1)))
    with pytest.raises(F.FaultTreeError, match="dormancy must be a number from 0"):
        _tree(_spare("top", ["a", "b"], 2), _ev("a", rate=L1), _ev("b", rate=L1))


def test_spare_aliases_set_the_dormancy():
    tree = _tree(_gate("top", "hsp", ["a", "b"]), _ev("a", rate=L1), _ev("b", rate=L1))
    assert tree["nodes"][0]["gate"] == "spare" and tree["nodes"][0]["dormancy"] == 1.0


def test_dynamic_gates_refuse_openpsa_and_rbd():
    tree = _tree(_spare("top", ["p", "s"]), _ev("p", rate=L1), _ev("s", rate=L2))
    with pytest.raises(F.FaultTreeError, match="Open-PSA has no dynamic gates"):
        F.to_openpsa("x", tree)
    with pytest.raises(F.FaultTreeError, match="SPARE gates"):
        F.to_rbd_graph(tree)


# ---- Galileo import, read for a fault tree ------------------------------------------


def _galileo(dft: bytes):
    from backend.services.rbd_import import galileo

    d = galileo.parse(dft, "x.dft", as_fault_tree=True)[0]
    gate_tree, fixed, notes = d.fault_tree
    raw, more = F.from_imported(gate_tree, fixed, "hours")
    return F.normalize_tree(raw), list(notes) + more


def test_galileo_spare_gates_import_as_spare_gates():
    dft = (b'toplevel "T";\n"T" or "S" "W" "C";\n"S" csp "P" "Q";\n"W" wsp "P2" "Q2";\n'
           b'"P" lambda=0.001;\n"Q" lambda=0.002;\n"P2" lambda=0.001;\n"Q2" lambda=0.001 dorm=0.3;\n'
           b'"C" lambda=0.0001 repair=0.1;\n')
    tree, notes = _galileo(dft)
    gates = {n["id"]: n for n in tree["nodes"] if n["type"] == "gate"}
    assert gates["S"]["gate"] == "spare" and gates["S"]["dormancy"] == 0.0 and gates["S"]["inputs"] == ["P", "Q"]
    assert gates["W"]["dormancy"] == 0.3
    assert any("Repair rates" in n for n in notes)
    # The imported tree analyses to the hand-worked answer: cold spare S, warm W, and C, under an OR.
    r = F.analyse(tree, t=T)
    x = 1e-3 * T
    warm = 1 - math.exp(-x) - (1 / 0.3) * math.exp(-x) * (1 - math.exp(-0.3 * x))
    want = 1 - (1 - _hypo(1e-3, 2e-3, T)) * (1 - warm) * math.exp(-1e-4 * T)
    assert r["top_event_probability"] == pytest.approx(want, abs=1e-8)


def test_galileo_pand_and_seq_import():
    dft = (b'toplevel "T";\n"T" and "A" "B";\n"A" pand "a1" "a2";\n"B" seq "b1" "b2";\n'
           b'"a1" lambda=0.001;\n"a2" lambda=0.002;\n"b1" lambda=0.001;\n"b2" lambda=0.002;\n')
    tree, _ = _galileo(dft)
    kinds = {n["id"]: n["gate"] for n in tree["nodes"] if n["type"] == "gate"}
    assert kinds == {"T": "and", "A": "pand", "B": "seq"}


@pytest.mark.parametrize("line, words", [
    (b'"T" fdep "a" "b";', "functional dependency"),
    (b'"T" por "a" "b";', "priority-OR"),
])
def test_galileo_gates_a_fault_tree_does_not_take(line, words):
    from backend.services.rbd_import import galileo
    from backend.services.rbd_import.types import RbdImportError

    dft = b'toplevel "T";\n' + line + b'\n"a" lambda=0.001;\n"b" lambda=0.001;\n'
    with pytest.raises(RbdImportError, match=words):
        galileo.parse(dft, "x.dft", as_fault_tree=True)


def test_galileo_shared_spare_refused():
    from backend.services.rbd_import import galileo
    from backend.services.rbd_import.types import RbdImportError

    dft = (b'toplevel "T";\n"T" and "S1" "S2";\n"S1" csp "a" "s";\n"S2" csp "b" "s";\n'
           b'"a" lambda=0.001;\n"b" lambda=0.001;\n"s" lambda=0.001;\n')
    with pytest.raises(RbdImportError, match="spare of both"):
        galileo.parse(dft, "x.dft", as_fault_tree=True)


def test_galileo_rbd_import_still_refuses_pand():
    from backend.services.rbd_import import galileo
    from backend.services.rbd_import.types import RbdImportError

    dft = b'toplevel "T";\n"T" pand "a" "b";\n"a" lambda=0.001;\n"b" lambda=0.001;\n'
    with pytest.raises(RbdImportError, match="priority-AND"):
        galileo.parse(dft, "x.dft")


def test_import_endpoint_keeps_spare_gates(client):  # noqa: F811 - the fixture
    dft = b'toplevel "T";\n"T" csp "P" "Q";\n"P" lambda=0.001;\n"Q" lambda=0.001;\n'
    r = client.post("/api/fault-trees/import", files={"file": ("plant.dft", dft, "application/octet-stream")})
    assert r.status_code == 200, r.text
    out = r.json()["trees"][0]
    assert "error" not in out, out
    top = next(n for n in out["tree"]["nodes"] if n["id"] == out["tree"]["top"])
    assert top["gate"] == "spare" and top["dormancy"] == 0.0
    a = client.post("/api/fault-trees/analyse", json={"tree": {**out["tree"], "unit": "hours"}, "t": 1000})
    assert a.status_code == 200, a.text
    # Cold spare, equal rates: Erlang-2, 1 - e^{-x}(1 + x) at x = 1.
    assert a.json()["top_event_probability"] == pytest.approx(1 - math.exp(-1) * 2, abs=1e-8)
