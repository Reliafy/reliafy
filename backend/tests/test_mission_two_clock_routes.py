"""Two-clock blocks in every route that flies a phased mission (planning #903).

RePyability's own per-phase model switch for a life at a usage rate (BlockSetting(model=
EquivalenceModel.at_usage(rate)) in a later phase) kept the block's age in hours across the change of
rate up to 0.20, and gave 0.6204 for SYS-MIS-06 where the combined-clock answer is 0.5918; from 0.21 it
carries the worn age across the switch and agrees (0.59178). The app never takes that path: a phase's starts (a count, or a rate) put the block on the mission's own clock, one unit a
phase, each phase spending hours + k x starts (rbd_mission_clock); a phase's own life model is a plain
distribution only; and "Download as Python" doesn't write such a mission. These tests hold every route
to the recorded case: the builder's phased mission, a saved mission's Calculate and answers, analyse
rbd_mission and analyse rbd's phased mission alongside.

SYS-MIS-06: pump seals on hours + 20 x starts (Weibull 9,000, 1.5), a controller (mean 20,000 h). Peak
fortnight 336 h needs both pumps, 6 starts a day each; Shoulder 1,824 h either pump, 2 a day.
By hand on the combined clock: (s1^2 - (s1 - s2)^2) e^(-2160/20000) = 0.59178."""

import math

import matplotlib

matplotlib.use("Agg")

import pytest
import surpyval as surv

from backend.services import rbd_phases as rp
from backend.tests.test_api_tools import env  # noqa: F401 - fixture
from backend.tests.test_rbd_repairable_missions import hand_ps2, ps2, ps2_counted, resolve

pytestmark = pytest.mark.usefixtures("mcp_on")

RIGHT, OLD_LIBRARY_PATH = 0.59178, 0.6204


def _ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def test_no_phase_hands_repyability_a_life_at_a_usage_rate(monkeypatch):
    """The recorded case on the app's path is the combined-clock answer, and no BlockSetting the app
    builds carries a LifeAtUsage (the package path that keeps the age in hours)."""
    import repyability

    seen = []
    real = repyability.BlockSetting

    def spy(*a, **kw):
        seen.append(kw.get("model"))
        return real(*a, **kw)

    monkeypatch.setattr(repyability, "BlockSetting", spy)
    for g in (ps2(6 / 24, 2 / 24), ps2_counted(6 * 14, 2 * 76)):
        out = rp.analyze_phases(g, resolve_model=resolve)
        assert out["reliability"] == pytest.approx(RIGHT, abs=5e-6)
        assert out["reliability"] != pytest.approx(OLD_LIBRARY_PATH, abs=5e-4)
    assert not any(type(m).__name__ == "LifeAtUsage" for m in seen)


def test_the_library_path_now_gives_the_combined_clock_answer():
    """RePyability 0.21 carries the worn age across the change of rate, so its own switch agrees with
    the app's combined clock (it gave 0.6204 up to 0.20). The app may now use the package's switch."""
    from repyability import BlockSetting, MissionPhase, NonRepairableRBD, PhasedMission

    eq = surv.WeibullEquivalence.from_params([9000, 1.5, 20], clocks=("hours", "starts"))
    l1, l2 = eq.at_usage(6 / 24), eq.at_usage(2 / 24)
    edges = [("s", "C"), ("C", "A"), ("C", "B"), ("A", "t"), ("B", "t")]
    rbd = NonRepairableRBD(edges, {"A": l1, "B": l1, "C": surv.Exponential.from_params([1 / 20000])}, k={"t": 1})
    got = PhasedMission.from_diagram(rbd, [
        MissionPhase("Peak", 336, k={"t": 2}),
        MissionPhase("Shoulder", 1824, blocks={"A": BlockSetting(model=l2), "B": BlockSetting(model=l2)})]).reliability()
    assert got == pytest.approx(RIGHT, abs=5e-6)
    assert got != pytest.approx(OLD_LIBRARY_PATH, abs=5e-4)


def test_a_phases_own_model_cant_be_a_two_clock_life():
    g = ps2(0, 0, phase_rates=False)
    g["phases"][1]["models"] = {"A": {"kind": "two_clock", "source": "saved", "modelId": "tc", "usage_rate": 0.1}}
    with pytest.raises(rp.AnalysisError, match="must be a distribution"):
        rp.analyze_phases(g, resolve_model=resolve)


def test_an_aged_pump_flies_on_its_worn_combined_age():
    """Pump A at 1,000 h and 30 starts starts the mission 1,600 combined hours worn (never 1,000 h)."""
    out = rp.analyze_phases(ps2(6 / 24, 2 / 24), resolve_model=resolve,
                            current_state={"A": {"age": 1000, "count": 30}})
    u1, u2 = 336 * (1 + 20 * 6 / 24), 1824 * (1 + 20 * 2 / 24)

    def s(x):
        return math.exp(-(x / 9000) ** 1.5)

    a1, a2 = s(1600 + u1) / s(1600), s(1600 + u1 + u2) / s(1600)
    b1, b2 = s(u1), s(u1 + u2)
    hand = (a1 * b1 - (a1 - a2) * (b1 - b2)) * math.exp(-2160 / 20000)
    assert out["reliability"] == pytest.approx(hand, rel=1e-9)


def test_download_as_python_leaves_a_counted_mission_out():
    from backend.services import rbd_export

    g = ps2(6 / 24, 2 / 24)
    text = rbd_export.to_python(g, "PS-2", resolve_model=resolve, versions={"surpyval": "0.0", "repyability": "0.0"})
    assert rp.COUNTED_EXPORT_NOTE in text
    assert "at_usage" not in text.split(rp.COUNTED_EXPORT_NOTE)[1]
    compile(text, "ps2.py", "exec")


def _skid(env):  # noqa: F811
    seal = _ok(env.post("/api/v1/change/model_save", {
        "name": "PS-2 seal", "distribution": "weibull_two_clock", "unit": "hours",
        "params": [{"name": "alpha", "value": 9000}, {"name": "beta", "value": 1.5}, {"name": "k", "value": 20}]}))
    pump = {"model": {"saved_model_id": seal["model_id"], "usage_rate": 0.1093}}
    ctl = {"distribution_id": "exponential", "params": [{"name": "failure_rate", "value": 1 / 20000}]}
    nodes = [{"id": "input", "type": "input"}, {"id": "output", "type": "output"},
             {"id": "ctl", "type": "component", "label": "Controller", "model": ctl},
             {"id": "a", "type": "component", "label": "Pump A", **pump},
             {"id": "b", "type": "component", "label": "Pump B", **pump},
             {"id": "v", "type": "knode", "label": "Either", "n": 1}]
    edges = [("input", "ctl"), ("ctl", "a"), ("ctl", "b"), ("a", "v"), ("b", "v"), ("v", "output")]
    rid = _ok(env.post("/api/v1/change/rbd_create", {
        "name": "PS-2", "unit": "Hours", "nodes": nodes,
        "edges": [{"source": s, "target": t} for s, t in edges]}))["id"]
    phases = [{"name": "Peak fortnight", "duration": 336, "votes": {"v": 2}, "usage": {"Starts": 84}},
              {"name": "Shoulder", "duration": 1824, "votes": {"v": 1}, "usage_rates": {"a": 1 / 12, "b": 1 / 12}}]
    mid = _ok(env.post("/api/v1/change/rbd_mission", {"rbd_id": rid, "name": "Summer", "phases": phases}))["mission_id"]
    return rid, mid, phases


def test_every_route_gives_the_recorded_case(env):  # noqa: F811
    rid, mid, phases = _skid(env)
    # analyse rbd_mission (MCP, REST, CLI), with its answers.
    res = _ok(env.post("/api/v1/analyse/rbd_mission", {"rbd_id": rid, "mission_id": mid, "answers": True}))
    assert res["result"]["mission_reliability"] == pytest.approx(RIGHT, abs=5e-6)
    assert res["answers"]["chance"]["value"] == pytest.approx(RIGHT, abs=5e-6)
    # The saved mission's Calculate and answers (the Explorer's Missions tab and the builder's list): the
    # app's own routes, signed in as the same user.
    from backend.auth import get_current_user
    from backend.main import app

    app.dependency_overrides[get_current_user] = lambda: {"uid": "user-a", "email": "a@example.org", "name": "A",
                                                          "email_verified": True}
    try:
        _app_routes(env, rid, mid, phases)
    finally:
        app.dependency_overrides.pop(get_current_user, None)
    # analyse rbd's phased mission alongside the over-time answer.
    _ok(env.post("/api/v1/change/rbd_edit", {"rbd_id": rid, "ops": [{"op": "set", "phases": phases}]}))
    over = _ok(env.post("/api/v1/analyse/rbd", {"rbd_id": rid, "times": [100]}))
    assert over["phased_mission"]["mission_reliability"] == pytest.approx(RIGHT, abs=5e-6)
    assert RIGHT == pytest.approx(hand_ps2(6 / 24, 2 / 24), abs=5e-6)


def _app_routes(env, rid, mid, phases):  # noqa: F811
    c = env.client
    calc = _ok(c.post(f"/api/rbds/{rid}/missions/{mid}/calculate", json={}))
    assert calc["reliability"] == pytest.approx(RIGHT, abs=5e-6)
    ans = _ok(c.post(f"/api/rbds/{rid}/missions/{mid}/answers", json={}))
    assert ans["chance"]["value"] == pytest.approx(RIGHT, abs=5e-6)
    # The builder's phased mission (the diagram's own phases, unsaved).
    graph = _ok(c.get(f"/api/rbds/{rid}"))["graph"]
    got = _ok(c.post("/api/rbds/phases", json={"graph": {**graph, "phases": phases}}))
    assert got["reliability"] == pytest.approx(RIGHT, abs=5e-6)
