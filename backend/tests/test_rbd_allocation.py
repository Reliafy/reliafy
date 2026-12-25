"""Allocation (#53): what each block needs for the system to meet a target.

Every method's answer is checked against RePyability called directly on the
same diagram; unreachable targets report the reachable range; the endpoint
and the MCP tool give the same figures.
"""

import itertools
import math

import mongomock
import numpy as np
import pytest
import surpyval as surv
from repyability import NonRepairableRBD, RepairableRBD

from backend.services import rbd_allocation as ra
from backend.services.rbd_allocation import AllocationError

T = 100.0
RATES = {"a": 1e-3, "b": 1e-3, "c": 1e-4}
REPAIRS = {"a": 1.0, "b": 1.0, "c": 0.5}  # repair rates (MTTR 1 h, 1 h, 2 h)


def _exp(rate):
    return {"source": "params", "distribution": "Exponential", "distribution_id": "exponential",
            "params": [{"name": "failure_rate", "value": rate}]}


def _node(nid, ntype="component", **data):
    return {"id": nid, "type": ntype, "position": {"x": 0, "y": 0}, "data": {"label": nid.upper(), **data}}


def _pumps(repairable=False):
    """Two parallel pumps a, b in series with a valve c."""
    nodes = [_node("input", "input"), _node("output", "output")]
    for nid, rate in RATES.items():
        extra = {"repair": _exp(REPAIRS[nid])} if repairable else {}
        nodes.append(_node(nid, model=_exp(rate), **extra))
    edges = [("input", "a"), ("input", "b"), ("a", "c"), ("b", "c"), ("c", "output")]
    graph = {"nodes": nodes, "edges": [{"id": f"{s}-{t}", "source": s, "target": t} for s, t in edges],
             "unit": "Hours"}
    if repairable:
        graph["repairable"] = True
    return graph


def _series():
    nodes = [_node("input", "input"), _node("output", "output")]
    rates = {"a": 3e-3, "b": 2e-3, "c": 1e-3, "d": 5e-4}
    for nid, rate in rates.items():
        nodes.append(_node(nid, model=_exp(rate)))
    chain = ["input", *rates, "output"]
    return {"nodes": nodes, "edges": [{"id": f"{s}-{t}", "source": s, "target": t} for s, t in zip(chain, chain[1:])],
            "unit": "Hours"}, rates


def _library():
    """The same pumps-and-valve diagram, built straight in RePyability."""
    edges = [("s", "a"), ("s", "b"), ("a", "c"), ("b", "c"), ("c", "t")]
    rel = {n: surv.Exponential.from_params([r]) for n, r in RATES.items()}
    return NonRepairableRBD(edges, rel, input_node="s", output_node="t")


def _library_repairable():
    edges = [("s", "a"), ("s", "b"), ("a", "c"), ("b", "c"), ("c", "t")]
    comps = {n: {"reliability": surv.Exponential.from_params([RATES[n]]),
                 "repairability": surv.Exponential.from_params([REPAIRS[n]])} for n in RATES}
    return RepairableRBD(edges, comps, input_node="s", output_node="t")


def _required(res):
    return {b["id"]: b["required"] for b in res["blocks"]}


# ---- non-repairable --------------------------------------------------------------------

def test_every_non_repairable_method_matches_the_library():
    lib = _library()
    current = {n: float(v) for n, v in lib.node_sf(T).items() if n in RATES}
    expected = {
        "equal": lib.equal_allocation(0.999),
        "simple": lib.simple_allocation(0.999, weights={"a": 1.0, "b": 1.0, "c": 2.0}),
        "improvement": lib.improvement_allocation(0.999, current, fixed=["a"]),
        "cost_based": lib.cost_based_allocation(0.999, current, max_probabilities={"c": 0.9995},
                                                feasibility={"c": 0.2}),
    }
    options = {
        "equal": {},
        "simple": {"weights": {"c": 2}},
        "improvement": {"fixed": ["a"]},
        "cost_based": {"max": {"c": 0.9995}, "feasibility": {"c": 0.2}},
    }
    for method, want in expected.items():
        res = ra.allocate(_pumps(), 0.999, method, t=T, options=options[method])
        got = _required(res)
        for nid in RATES:
            assert got[nid] == pytest.approx(want[nid], rel=1e-9, abs=1e-12), (method, nid)
        assert res["system"]["current"] == pytest.approx(float(lib.sf(T)), rel=1e-12)
        assert res["system"]["allocated"] == pytest.approx(0.999, rel=1e-8)
        assert res["kind"] == "reliability" and res["t"] == T
    rows = {b["id"]: b for b in ra.allocate(_pumps(), 0.999, "improvement", t=T, options={"fixed": ["a"]})["blocks"]}
    assert rows["a"]["fixed"] and rows["a"]["required"] == pytest.approx(rows["a"]["current"])
    assert rows["a"]["label"] == "A"


def test_minimum_effort_on_a_series_system_and_its_refusal_otherwise():
    graph, rates = _series()
    edges = [("s", "a"), ("a", "b"), ("b", "c"), ("c", "d"), ("d", "t")]
    lib = NonRepairableRBD(edges, {n: surv.Exponential.from_params([r]) for n, r in rates.items()},
                           input_node="s", output_node="t")
    current = {n: float(v) for n, v in lib.node_sf(T).items() if n in rates}
    want = lib.minimum_effort_allocation(0.6, current)
    got = _required(ra.allocate(graph, 0.6, "minimum_effort", t=T))
    for nid in rates:
        assert got[nid] == pytest.approx(want[nid], rel=1e-12)
    with pytest.raises(AllocationError, match="series system only"):
        ra.allocate(_pumps(), 0.999, "minimum_effort", t=T)


def test_an_unreachable_target_gives_the_reachable_range():
    with pytest.raises(AllocationError) as err:
        ra.allocate(_pumps(), 0.99999, "improvement", t=T, options={"fixed": ["c"]})
    assert err.value.reachable == {"low": 0.0, "high": pytest.approx(0.99005, rel=1e-5), "high_reached": True}
    assert "can't be reached" in str(err.value) and "99.005%" in str(err.value)
    with pytest.raises(AllocationError) as err:
        ra.allocate(_pumps(), 0.9999, "cost_based", t=T, options={"max": {"c": 0.995}})
    reach = err.value.reachable
    assert reach["high_reached"] is False and reach["low"] == pytest.approx(0.981084, rel=1e-5)


def _bare(*ids, graph=None):
    """A diagram whose named blocks have no life model yet."""
    graph = graph or _series()[0]
    for node in graph["nodes"]:
        if node["id"] in ids:
            node["data"].pop("model")
    return graph


def test_equal_and_simple_need_no_block_data():
    """The first budget of a design, before any block has a life (or a mission time)."""
    out = ra.allocate(_bare("a", "b", "c", "d"), 0.99, "equal")
    assert [b["required"] for b in out["blocks"]] == pytest.approx([0.99 ** 0.25] * 4)
    assert out["t"] is None and out["system"] == {"current": None, "allocated": pytest.approx(0.99)}
    assert all(b["current"] is None and b["required_mttf"] is None for b in out["blocks"])
    assert "A, B, C, D" in out["notes"][0]
    # With the mission time, what a supplier is asked for as a mean life too: -t / ln(R).
    timed = ra.allocate(_bare("a", "b", "c", "d"), 0.99, "equal", t=500.0)
    assert timed["blocks"][0]["required_mttf"] == pytest.approx(500 / -math.log(0.99 ** 0.25))
    # The parallel pair, by its structure: the same answer as with lives, which these methods never read.
    for method in ("equal", "simple"):
        bare = ra.allocate(_bare("a", "b", "c", graph=_pumps()), 0.99, method, t=T)
        full = ra.allocate(_pumps(), 0.99, method, t=T)
        assert [b["required"] for b in bare["blocks"]] == pytest.approx([b["required"] for b in full["blocks"]])
        assert full["system"]["current"] is not None and full["notes"] == []
    # One block with no life: the others still say what they have now; the system can't.
    some = {b["id"]: b["current"] for b in ra.allocate(_bare("a"), 0.99, "equal", t=T)["blocks"]}
    assert some["a"] is None and some["b"] == pytest.approx(math.exp(-0.2))


def test_methods_that_start_from_today_name_every_block_without_data():
    with pytest.raises(AllocationError, match=r"these have no life model yet: A, C\. Equal and Simple"):
        ra.allocate(_bare("a", "c"), 0.99, "cost_based", t=T)
    with pytest.raises(AllocationError, match="this one has no life model yet: B"):
        ra.allocate(_bare("b"), 0.99, "improvement", t=T)


def test_one_shot_blocks_need_no_mission_time():
    graph = _series()[0]
    for node in graph["nodes"]:
        if node["type"] == "component":
            node["data"]["model"] = {"kind": "per_demand", "reliability": 0.95, "demands": 1}
    out = ra.allocate(graph, 0.99, "cost_based")
    assert out["t"] is None and out["system"]["current"] == pytest.approx(0.95 ** 4)
    assert [b["current"] for b in out["blocks"]] == pytest.approx([0.95] * 4)


def test_no_mean_life_without_a_mission_time():
    """A block with a fixed chance among blocks with no life: the reliabilities, and no mean life until
    the time is stated (a mean life at a time nobody typed was 500 times too short)."""
    graph = _bare("b", "c", "d")
    next(n for n in graph["nodes"] if n["id"] == "a")["data"]["model"] = {"kind": "per_demand", "reliability": 0.98,
                                                                          "demands": 1}
    for method in ("equal", "simple"):
        out = ra.allocate(graph, 0.95, method)
        assert out["t"] is None
        assert [b["required_mttf"] for b in out["blocks"]] == [None] * 4
        timed = {b["id"]: b for b in ra.allocate(graph, 0.95, method, t=500.0)["blocks"]}
        assert timed["a"]["required_mttf"] is None
        assert timed["b"]["required_mttf"] == pytest.approx(500 / -math.log(timed["b"]["required"]))


def test_equal_shares_the_target_among_the_blocks_not_held():
    """A supplier's guaranteed part stays at its figure; the rest get one reliability that meets the target."""
    graph = _bare("b", "c", "d")
    shot = {"kind": "per_demand", "reliability": 0.98, "demands": 1}
    next(n for n in graph["nodes"] if n["id"] == "a")["data"]["model"] = shot
    for t in (None, 500.0):
        out = ra.allocate(graph, 0.95, "equal", t=t, options={"fixed": ["a"]})
        blocks = {b["id"]: b for b in out["blocks"]}
        assert blocks["a"]["fixed"] and blocks["a"]["required"] == pytest.approx(0.98)
        # What it has now is known without a time: it works or doesn't, however long the mission.
        assert blocks["a"]["current"] == pytest.approx(0.98) and blocks["b"]["current"] is None
        others = [blocks[k]["required"] for k in "bcd"]
        assert others == pytest.approx([others[0]] * 3)
        assert out["system"]["allocated"] == pytest.approx(0.95)
    # None held: the same answer as before.
    free = {b["id"]: b["required"] for b in ra.allocate(_pumps(), 0.99, "equal", t=T)["blocks"]}
    assert free == pytest.approx(_library().equal_allocation(0.99))


def test_a_held_block_that_puts_the_target_out_of_reach_is_named():
    graph, _ = _series()
    now = {b["id"]: b["current"] for b in ra.allocate(graph, 0.9, "equal", t=T)["blocks"]}
    for method in ("equal", "improvement", "cost_based"):
        with pytest.raises(AllocationError) as err:
            ra.allocate(graph, 0.99, method, t=T, options={"fixed": ["a"]})
        assert err.value.reachable["high"] == pytest.approx(now["a"])
        assert err.value.held == [{"id": "a", "label": "A", "at": pytest.approx(now["a"]), "why": "fixed"}]
    # A weight of 0 leaves a block where Simple starts every one: at 50%.
    with pytest.raises(AllocationError) as err:
        ra.allocate(graph, 0.99, "simple", options={"weights": {"b": 0}})
    assert err.value.held == [{"id": "b", "label": "B", "at": 0.5, "why": "weight"}]


def test_a_block_can_only_be_held_at_a_figure_it_has():
    graph = _bare("b", "c", "d")
    with pytest.raises(AllocationError, match="B has no life yet"):
        ra.allocate(graph, 0.95, "equal", t=T, options={"fixed": ["b"]})
    with pytest.raises(AllocationError, match="A changes with time: give the mission time"):
        ra.allocate(graph, 0.95, "equal", options={"fixed": ["a"]})


def test_inputs_are_checked():
    with pytest.raises(AllocationError, match="mission time"):
        ra.allocate(_pumps(), 0.99, "cost_based")
    with pytest.raises(AllocationError, match="target reliability"):
        ra.allocate(_pumps(), 1.0, "equal", t=T)
    with pytest.raises(AllocationError, match="method must be one of"):
        ra.allocate(_pumps(), 0.99, "mttf_mttr", t=T)
    with pytest.raises(AllocationError, match="isn't a block"):
        ra.allocate(_pumps(), 0.99, "improvement", t=T, options={"fixed": ["zz"]})
    graph = {**_pumps(), "ccf_groups": [{"members": ["a", "b"], "beta": 0.1}]}
    with pytest.raises(AllocationError, match="common-cause"):
        ra.allocate(graph, 0.99, "equal", t=T)


def test_pins_are_ignored():
    graph = _pumps()
    graph["nodes"][2]["data"]["state"] = "failed"
    res = ra.allocate(graph, 0.999, "equal", t=T)
    assert res["system"]["current"] == pytest.approx(float(_library().sf(T)))


def _two_of_three(repairable=False):
    """Three equal pumps a, b, c voting 2-out-of-3 (node k3), in series with
    a valve d (non-repairable only)."""
    nodes = [_node("input", "input"), _node("output", "output")]
    for nid in ("a", "b", "c"):
        extra = {"repair": _exp(1.0)} if repairable else {}
        nodes.append(_node(nid, model=_exp(1e-3), **extra))
    nodes.append({"id": "k3", "type": "knode", "position": {"x": 0, "y": 0},
                  "data": {"label": "2oo3", "n": 2, "k": 3}})
    edges = [("input", "a"), ("input", "b"), ("input", "c"), ("a", "k3"), ("b", "k3"), ("c", "k3")]
    if repairable:
        edges.append(("k3", "output"))
    else:
        nodes.append(_node("d", model=_exp(1e-4)))
        edges += [("k3", "d"), ("d", "output")]
    graph = {"nodes": nodes, "edges": [{"id": f"{s}-{t}", "source": s, "target": t} for s, t in edges],
             "unit": "Hours"}
    if repairable:
        graph["repairable"] = True
    return graph


def _two_of_three_by_hand(p):
    """2-out-of-3 of a, b, c in series with d, from the block probabilities:
    all three work, or exactly two do."""
    a, b, c, d = p["a"], p["b"], p["c"], p["d"]
    vote = a * b * c + a * b * (1 - c) + a * (1 - b) * c + (1 - a) * b * c
    return vote * d


@pytest.mark.parametrize("method", ["equal", "simple", "improvement", "cost_based"])
def test_k_of_n_allocation_meets_the_target_by_hand(method):
    res = ra.allocate(_two_of_three(), 0.99, method, T, {}, None, None)
    need = _required(res)
    assert set(need) == {"a", "b", "c", "d"}  # the voting node is no block
    current = {b["id"]: b["current"] for b in res["blocks"]}
    assert current["a"] == pytest.approx(np.exp(-1e-3 * T))
    assert res["system"]["current"] == pytest.approx(_two_of_three_by_hand(current))
    assert res["system"]["allocated"] == pytest.approx(0.99)
    assert _two_of_three_by_hand(need) == pytest.approx(0.99)
    assert need["a"] == pytest.approx(need["b"]) == pytest.approx(need["c"])
    if method == "equal":
        p = need["a"]
        assert need["d"] == pytest.approx(p)
        assert (3 * p ** 2 - 2 * p ** 3) * p == pytest.approx(0.99)


def test_k_of_n_minimum_effort_is_refused_plainly():
    with pytest.raises(AllocationError, match="series system only"):
        ra.allocate(_two_of_three(), 0.99, "minimum_effort", T, {}, None, None)


@pytest.mark.parametrize("how", ["equal", "improvement", "cost_based"])
def test_k_of_n_availability_allocation_by_hand(how):
    res = ra.allocate(_two_of_three(True), 0.999999, "availability", None, {"availability_method": how})
    need = _required(res)
    assert set(need) == {"a", "b", "c"}
    p = need["a"]
    assert res["system"]["allocated"] == pytest.approx(0.999999)
    assert 3 * p ** 2 - 2 * p ** 3 == pytest.approx(0.999999)


def _voting(edges, rates, votes):
    nodes = [_node("input", "input"), _node("output", "output")]
    nodes += [_node(nid, model=_exp(rate)) for nid, rate in rates.items()]
    nodes += [{"id": nid, "type": "knode", "position": {"x": 0, "y": 0}, "data": {"label": nid, "n": k, "k": n}}
              for nid, (k, n) in votes.items()]
    return {"nodes": nodes, "edges": [{"id": f"{s}-{t}", "source": s, "target": t} for s, t in edges],
            "unit": "Hours"}


_VOTE_SHAPES = {
    # 2-of-3 straight into the output.
    "vote last": (
        _voting([("input", "a"), ("input", "b"), ("input", "c"), ("a", "k3"), ("b", "k3"), ("c", "k3"),
                 ("k3", "output")], {"a": 1e-3, "b": 2e-3, "c": 3e-3}, {"k3": (2, 3)}),
        lambda w: w["a"] + w["b"] + w["c"] >= 2),
    # A valve, then 2-of-3, then 3-of-4: two voting nodes in series.
    "two votes": (
        _voting([("input", "v"), ("v", "a"), ("v", "b"), ("v", "c"), ("a", "k3"), ("b", "k3"), ("c", "k3"),
                 ("k3", "e"), ("k3", "f"), ("k3", "g"), ("k3", "h"),
                 ("e", "k4"), ("f", "k4"), ("g", "k4"), ("h", "k4"), ("k4", "output")],
                {"v": 1e-4, "a": 1e-3, "b": 1e-3, "c": 1e-3, "e": 2e-3, "f": 2e-3, "g": 2e-3, "h": 2e-3},
                {"k3": (2, 3), "k4": (3, 4)}),
        lambda w: w["v"] and w["a"] + w["b"] + w["c"] >= 2 and w["e"] + w["f"] + w["g"] + w["h"] >= 3),
    # 2-of-3 on one branch, a single unit x on the other, then a valve.
    "vote in parallel": (
        _voting([("input", "a"), ("input", "b"), ("input", "c"), ("a", "k3"), ("b", "k3"), ("c", "k3"),
                 ("input", "x"), ("k3", "d"), ("x", "d"), ("d", "output")],
                {"a": 1e-3, "b": 1e-3, "c": 1e-3, "x": 5e-3, "d": 1e-4}, {"k3": (2, 3)}),
        lambda w: w["d"] and (w["a"] + w["b"] + w["c"] >= 2 or w["x"])),
}


def _enumerate(works, p):
    """The system reliability by enumerating every block state."""
    ids, total = list(p), 0.0
    for bits in itertools.product((0, 1), repeat=len(ids)):
        state = dict(zip(ids, bits))
        if works(state):
            total += math.prod(p[i] if up else 1 - p[i] for i, up in state.items())
    return total


@pytest.mark.parametrize("shape", list(_VOTE_SHAPES))
@pytest.mark.parametrize("method,options", [
    ("equal", {}), ("simple", {}), ("simple", {"weights": {"a": 2}}), ("improvement", {}),
    ("improvement", {"fixed": ["a"]}), ("cost_based", {}), ("cost_based", {"fixed": ["a"]}),
])
def test_k_of_n_shapes_allocate_to_the_target_by_enumeration(shape, method, options):
    graph, works = _VOTE_SHAPES[shape]
    target = 0.995  # above every shape's current reliability, so every method must raise it
    res = ra.allocate(graph, target, method, T, options, None, None)
    need, current = _required(res), {b["id"]: b["current"] for b in res["blocks"]}
    assert "k3" not in need and "k4" not in need
    assert res["system"]["current"] == pytest.approx(_enumerate(works, current))
    assert _enumerate(works, need) == pytest.approx(target)
    assert res["system"]["allocated"] == pytest.approx(target)
    if options.get("fixed"):
        assert need["a"] == pytest.approx(current["a"])


# ---- repairable ------------------------------------------------------------------------

@pytest.mark.parametrize("how", ["cost_based", "improvement", "equal"])
def test_availability_allocation_matches_the_library(how):
    want = _library_repairable().availability_allocation(0.9999, how)
    res = ra.allocate(_pumps(True), 0.9999, "availability", options={"availability_method": how})
    rows = {b["id"]: b for b in res["blocks"]}
    for nid in RATES:
        assert rows[nid]["required"] == pytest.approx(want.availability[nid], rel=1e-9)
        assert rows[nid]["mttf"] == pytest.approx(want.mttf[nid], rel=1e-9)
        assert rows[nid]["mttr"] == pytest.approx(want.mttr[nid], rel=1e-9)
        assert rows[nid]["current_mttf"] == pytest.approx(1 / RATES[nid])
        assert rows[nid]["current_mttr"] == pytest.approx(1 / REPAIRS[nid])
    assert res["system"]["allocated"] == pytest.approx(want.system_availability)
    assert res["system"]["current"] == pytest.approx(_library_repairable().mean_availability())
    assert res["availability_method"] == how


@pytest.mark.parametrize("levers", ["both", "mttr"])
def test_mttf_mttr_allocation_matches_the_library(levers):
    want = _library_repairable().mttf_mttr_allocation(0.9999, levers=levers, min_mttr={"c": 1.0})
    res = ra.allocate(_pumps(True), 0.9999, "mttf_mttr", options={"levers": levers, "min_mttr": {"c": 1.0}})
    rows = {b["id"]: b for b in res["blocks"]}
    for nid in RATES:
        assert rows[nid]["mttf"] == pytest.approx(want.mttf[nid], rel=1e-9)
        assert rows[nid]["mttr"] == pytest.approx(want.mttr[nid], rel=1e-9)
    assert res["levers"] == levers


def test_repairable_unreachable_and_refusals():
    with pytest.raises(AllocationError) as err:
        ra.allocate(_pumps(True), 0.999999, "availability", options={"fixed": ["c"]})
    assert err.value.reachable["high"] == pytest.approx(0.9998, rel=1e-4)
    with pytest.raises(AllocationError, match="series system only"):
        ra.allocate(_pumps(True), 0.9999, "availability", options={"availability_method": "minimum_effort"})
    with pytest.raises(AllocationError, match="availability or mttf_mttr"):
        ra.allocate(_pumps(True), 0.9999, "equal")


# ---- the endpoint and the MCP tool -----------------------------------------------------

USER = {"uid": "user-alloc", "email": "alloc@example.org", "name": "Allocator"}


@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    test_db = mongomock.MongoClient()["reliafy_test"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    app.dependency_overrides[get_current_user] = lambda: USER
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def test_allocate_endpoint(client):
    r = client.post("/api/rbds/allocate", json={"graph": _pumps(), "target": 0.999, "method": "equal", "t": T})
    assert r.status_code == 200, r.text
    assert _required(r.json())["a"] == pytest.approx(_library().equal_allocation(0.999)["a"])
    r = client.post("/api/rbds/allocate", json={"graph": _pumps(), "target": 0.99999, "method": "improvement",
                                                "t": T, "options": {"fixed": ["c"]}})
    assert r.status_code == 422 and r.json()["reachable"]["high"] == pytest.approx(0.99005, rel=1e-5)
    assert [(h["id"], h["why"]) for h in r.json()["held"]] == [("c", "fixed")]


@pytest.mark.filterwarnings("ignore:the cost minimisation stopped")
def test_mcp_allocate_targets(monkeypatch):
    from backend import config, db
    from backend.services import rbds as rbds_service
    from backend.services import tokens
    from backend.tests.test_mcp import A, _call, _ok

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    test_db = mongomock.MongoClient()["reliafy_mcp_alloc"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    test_db.users.insert_one({"_id": A, "email": "a@example.org", "name": "A"})
    token = tokens.create_token(test_db, A, "mcp")["token"]
    nr = rbds_service.save_rbd(test_db, "Pumps", _pumps(), A)
    rep = rbds_service.save_rbd(test_db, "Pumps (repairable)", _pumps(True), A)

    out = _ok(_call(token, "analyse", {"action": "rbd_allocate_targets", "rbd_id": nr.id, "target": 0.999, "t": T}))
    assert out["reached"] is True and out["method"] == "cost_based" and out["kind"] == "reliability"
    want = _library().cost_based_allocation(
        0.999, {n: float(v) for n, v in _library().node_sf(T).items() if n in RATES})
    assert {b["id"]: b["required"] for b in out["blocks"]}["c"] == pytest.approx(want["c"], rel=1e-9)
    far = _ok(_call(token, "analyse", {"action": "rbd_allocate_targets", "rbd_id": nr.id, "target": 0.99999, "t": T,
                                                "method": "improvement", "fixed": ["c"]}))
    assert far["reached"] is False and far["reachable"]["high"] == pytest.approx(0.99005, rel=1e-5)
    avail = _ok(_call(token, "analyse", {"action": "rbd_allocate_targets", "rbd_id": rep.id, "target": 0.9999,
                                              "method": "mttf_mttr"}))
    assert avail["kind"] == "availability" and avail["system"]["allocated"] == pytest.approx(0.9999)
    err = _call(token, "analyse", {"action": "rbd_allocate_targets", "rbd_id": rep.id, "target": 0.9999,
                                        "method": "equal"})
    assert err.is_error and "repairable" in err.content[0].text
    err = _call(token, "analyse", {"action": "rbd_allocate_targets", "rbd_id": nr.id, "target": 0.99})
    assert err.is_error and "mission time" in err.content[0].text


def test_allocation_does_not_reimplement_the_engine():
    """The allocated system figure is the library's own system probability."""
    res = ra.allocate(_pumps(), 0.995, "simple", t=T)
    lib = _library()
    probs = {nid: np.atleast_1d(v) for nid, v in _required(res).items()}
    assert res["system"]["allocated"] == pytest.approx(float(lib.system_probability(probs)[0]), rel=1e-12)
