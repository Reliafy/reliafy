"""Gap 2.6 (decision 005 Q8): one unit's next planned replacement as planned, now, deferred or skipped, with what a
slip adds (Decisions › Strategy › Optimal replacement › One planned replacement; MCP analyse next_replacement with
every; RePyability 0.20 through repy_compat)."""

import math

import pytest
from fastapi.testclient import TestClient

from backend.services import strategy as st
from backend.services.strategy import StrategyError
from backend.tests.test_mcp import A, _call, _err, _ok, env  # noqa: F401 - env is a fixture
from backend.tests.test_strategy_calendar import session  # noqa: F401 - a fixture

BEARING = [{"name": "alpha", "value": 365.0}, {"name": "beta", "value": 2.0}]


def test_options_are_costed_to_the_following_planned_replacement():
    out = st.replacement_options("weibull", BEARING, 150, 400, age=200, due_in=30, every=180, delay=30, unit="days")
    by = {o["kind"]: o for o in out["options"]}
    # RePyability's documented bearing: as planned 277, now 269, deferred by 30 days 289, skipped 274.
    assert [round(by[k]["cost"]) for k in ("replace", "now", "defer", "skip")] == [277, 269, 289, 274]
    assert by["defer"]["label"] == "Deferred by 30" and by["defer"]["time"] == 60
    assert by["skip"]["time"] is None and by["replace"]["saving"] == 0
    assert by["now"]["saving"] == pytest.approx(by["replace"]["cost"] - by["now"]["cost"])
    assert out["lowest"] == "Now" and out["horizon"] == 210
    # The slip this time, by hand: S(u) = R(age + u) / R(age), the added chance of failing first S(30) − S(60).
    r = lambda t: math.exp(-((t / 365.0) ** 2))  # noqa: E731
    added = r(230) / r(200) - r(260) / r(200)
    assert out["delay_effect"]["added_failure_probability"] == pytest.approx(added, rel=1e-6)
    # Every replacement allowed to slip 30 days: age replacement's chance of failing first at 180 and at 210.
    sl = out["slack_effect"]
    assert sl["risk_on_time"] == pytest.approx(1 - r(180), rel=1e-6)
    assert sl["risk_at_limit"] == pytest.approx(1 - r(210), rel=1e-6)


def test_no_delay_gives_three_options_and_no_slip():
    out = st.replacement_options("weibull", BEARING, 150, 400, age=0, due_in=180, every=180)
    assert [o["kind"] for o in out["options"]] == ["replace", "now", "skip"]
    assert "delay_effect" not in out and "slack_effect" not in out


@pytest.mark.parametrize("kw, words", [
    ({"age": None}, "age now"),
    ({"due_in": 200}, "within one interval"),
    ({"every": 0}, "interval must be more than 0"),
    ({"planned_cost": None}, "both the planned and unplanned"),
])
def test_inputs_are_checked(kw, words):
    args = {"planned_cost": 150, "unplanned_cost": 400, "age": 200, "due_in": 30, "every": 180, **kw}
    with pytest.raises(StrategyError, match=words):
        st.replacement_options("weibull", BEARING, **args)


def test_route(session):
    from backend.auth import get_current_user
    from backend.main import app

    app.dependency_overrides[get_current_user] = lambda: {"uid": "u1", "email": "a@example.org", "name": "A"}
    try:
        client = TestClient(app)
        body = {"distribution_id": "weibull", "params": BEARING, "planned_cost": 150, "unplanned_cost": 400,
                "age": 200, "due_in": 30, "every": 180, "delay": 30, "unit": "days"}
        r = client.post("/api/strategy/replacement-options", json=body)
        assert r.status_code == 200, r.text
        assert r.json()["lowest"] == "Now"
        r = client.post("/api/strategy/replacement-options", json={**body, "due_in": 400})
        assert r.status_code == 422 and "within one interval" in r.json()["detail"]
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_mcp_next_replacement_takes_a_plan(env):  # noqa: F811
    args = {"action": "next_replacement", "distribution_id": "weibull", "params": BEARING, "unit": "days",
            "age": 200, "failure_cost": 400, "every": 180, "due_in": 30, "planned_cost": 150, "delay": 30}
    out = _ok(_call(env.token[A], "analyse", args))
    assert out["kind"] == "replacement_options" and out["lowest"] == "Now"
    no_plan = _call(env.token[A], "analyse", {k: v for k, v in args.items()
                                              if k not in ("every", "due_in", "planned_cost", "delay")})
    assert "shuts, or a plan" in _err(no_plan)
