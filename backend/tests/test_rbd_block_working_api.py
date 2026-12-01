"""A block marked Working over the API, as the builder can (planning #971): pinned working for good
(the builder's "Never fails": a frame or base, with no model), or guaranteed working in one phase of a
mission; and a two-clock block's starts set per phase (usage_rates). Over REST /api/v1 (so MCP and
the CLI too), checked against hand calculations."""

import math

import matplotlib

matplotlib.use("Agg")

import pytest

from backend.tests.test_api_tools import env  # noqa: F401 - fixture

pytestmark = pytest.mark.usefixtures("mcp_on")

PUMP = {"distribution_id": "exponential", "params": [{"name": "failure_rate", "value": 1 / 1000}]}


def _ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def _series(env, blocks, **extra):  # noqa: F811
    nodes = [{"id": "input", "type": "input"}, {"id": "output", "type": "output"}]
    nodes += [{"id": i, "type": "component", "label": i, **b} for i, b in blocks.items()]
    chain = ["input", *blocks, "output"]
    out = _ok(env.post("/api/v1/change/rbd_create", {
        "name": "Skid", "unit": "Hours", "nodes": nodes, "include_graph": True,
        "edges": [{"source": a, "target": b} for a, b in zip(chain, chain[1:])], **extra}))
    return out.get("rbd_id") or out.get("id"), out


def _r(env, rid, t):  # noqa: F811
    out = _ok(env.post("/api/v1/analyse/rbd", {"rbd_id": rid, "times": [t]}))
    return out["reliability_at"][0]["reliability"]


def test_a_frame_that_never_fails_needs_no_model(env):  # noqa: F811
    rid, out = _series(env, {"frame": {"state": "working"}, "pump": {"model": PUMP}})
    assert _r(env, rid, 500) == pytest.approx(math.exp(-0.5), rel=1e-9)
    got = _ok(env.post("/api/v1/get/rbd", {"id": rid}))
    frame = next(n for n in got["graph"]["nodes"] if n["id"] == "frame")
    assert frame["state"] == "working" and "model" not in frame
    # A mission isn't held up by it (no model, but it never fails).
    m = _ok(env.post("/api/v1/change/rbd_mission", {"rbd_id": rid, "name": "Week", "phases": [
        {"name": "Week", "duration": 168}]}))
    res = _ok(env.post("/api/v1/analyse/rbd_mission", {"rbd_id": rid, "mission_id": m["mission_id"]}))
    assert res["result"]["mission_reliability"] == pytest.approx(math.exp(-0.168), rel=1e-9)


def test_rbd_edit_marks_a_block_working_and_clears_it(env):  # noqa: F811
    rid, _ = _series(env, {"frame": {"model": PUMP}, "pump": {"model": PUMP}})
    assert _r(env, rid, 500) == pytest.approx(math.exp(-1.0), rel=1e-9)
    _ok(env.post("/api/v1/change/rbd_edit", {"rbd_id": rid, "ops": [
        {"op": "update_node", "id": "frame", "state": "working"}]}))
    assert _r(env, rid, 500) == pytest.approx(math.exp(-0.5), rel=1e-9)
    _ok(env.post("/api/v1/change/rbd_edit", {"rbd_id": rid, "ops": [
        {"op": "update_node", "id": "frame", "clear": ["state"]}]}))
    assert _r(env, rid, 500) == pytest.approx(math.exp(-1.0), rel=1e-9)
    bad = env.post("/api/v1/change/rbd_edit", {"rbd_id": rid, "ops": [
        {"op": "update_node", "id": "frame", "state": "fine"}]})
    assert bad.status_code >= 400 and "state" in bad.text


def test_guaranteed_working_in_one_phase(env):  # noqa: F811
    """The pump can't fail in the first 100 h (it still ages: memoryless here), then 200 h on its own."""
    rid, _ = _series(env, {"pump": {"model": PUMP}})
    m = _ok(env.post("/api/v1/change/rbd_mission", {"rbd_id": rid, "name": "Run", "phases": [
        {"name": "Commissioning", "duration": 100, "guaranteed": ["pump"]}, {"name": "Duty", "duration": 200}]}))
    res = _ok(env.post("/api/v1/analyse/rbd_mission", {"rbd_id": rid, "mission_id": m["mission_id"]}))
    assert res["result"]["mission_reliability"] == pytest.approx(math.exp(-0.2), rel=1e-9)
    assert res["phases"][0]["guaranteed"] == ["pump"]


def test_starts_per_phase_on_a_two_clock_pump(env):  # noqa: F811
    """SYS-MIS-06 with each phase's starts as a rate (6 a day in the peak, 2 after): 0.59178, against
    0.6474 for one average rate on the block."""
    seal = _ok(env.post("/api/v1/change/model_save", {
        "name": "PS-2 seal", "distribution": "weibull_two_clock", "unit": "hours",
        "params": [{"name": "alpha", "value": 9000}, {"name": "beta", "value": 1.5}, {"name": "k", "value": 20}]}))
    pump = {"model": {"saved_model_id": seal["model_id"], "usage_rate": 0.1093}}
    ctl = {"distribution_id": "exponential", "params": [{"name": "failure_rate", "value": 1 / 20000}]}
    nodes = [{"id": "input", "type": "input"}, {"id": "output", "type": "output"},
             {"id": "frame", "type": "component", "label": "Base frame", "state": "working"},
             {"id": "ctl", "type": "component", "label": "Controller", "model": ctl},
             {"id": "a", "type": "component", "label": "Pump A", **pump},
             {"id": "b", "type": "component", "label": "Pump B", **pump},
             {"id": "v", "type": "knode", "label": "Either", "n": 1}]
    edges = [("input", "frame"), ("frame", "ctl"), ("ctl", "a"), ("ctl", "b"), ("a", "v"), ("b", "v"),
             ("v", "output")]
    rid = _ok(env.post("/api/v1/change/rbd_create", {
        "name": "PS-2", "unit": "Hours", "nodes": nodes,
        "edges": [{"source": s, "target": t} for s, t in edges]}))["id"]

    def chance(phases):
        m = _ok(env.post("/api/v1/change/rbd_mission", {"rbd_id": rid, "name": f"Summer {len(phases[0])}",
                                                         "phases": phases}))
        return _ok(env.post("/api/v1/analyse/rbd_mission", {"rbd_id": rid, "mission_id": m["mission_id"]})
                   )["result"]["mission_reliability"]

    by_phase = chance([
        {"name": "Peak fortnight", "duration": 336, "votes": {"v": 2}, "usage_rates": {"a": 0.25, "b": 0.25}},
        {"name": "Shoulder", "duration": 1824, "votes": {"v": 1}, "usage_rates": {"a": 1 / 12, "b": 1 / 12}}])
    one_rate = chance([{"name": "Peak fortnight", "duration": 336, "votes": {"v": 2}},
                       {"name": "Shoulder", "duration": 1824, "votes": {"v": 1}}])
    assert by_phase == pytest.approx(0.59178, abs=5e-6)
    assert one_rate == pytest.approx(0.6474, abs=5e-4)
    bad = env.post("/api/v1/change/rbd_mission", {"rbd_id": rid, "name": "Bad", "phases": [
        {"name": "P", "duration": 1, "usage_rates": {"a": -1}}]})
    assert bad.status_code >= 400 and "usage rate" in bad.text
