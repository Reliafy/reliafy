"""Repair again or replace, for a fleet (gap 4.6): RePyability 0.20's RepairOrReplace.fleet_policy
from a joint frailty model typed as parameters, on Strategy › Overhaul and replace, REST and MCP."""

import math

import pytest

from backend.fitting import FitError
from backend.services.repair_or_replace import repair_or_replace
from backend.tests.test_mcp import _ok
from backend.tests.test_mcp_plans import FREE, PRO, _call, env  # noqa: F401

# RePyability's own docstring example: shape-2 repeat failures (scale 100), Weibull(400, 2)
# write-offs, frailty variance 0.5, power 1; a repair 1, a replacement 10, each failure 2.
FLEET = {"recurrent_scale": 100, "recurrent_shape": 2, "write_off_scale": 400, "write_off_shape": 2,
         "frailty_variance": 0.5, "frailty_power": 1, "cost_repair": 1, "cost_replace": 10, "cost_failure": 2}


def _rule(out, rid):
    return next(r for r in out["rules"] if r["id"] == rid)


def test_units_alike_keep_repairing_matches_a_hand_calculation():
    """No frailty (variance 0): a unit is written off at L ~ Weibull(400, 2) and expects
    (L / 100)^2 failures by then, E = 400^2 * Gamma(2) / 100^2 = 16. A cycle costs 16 * (1 + 2) +
    12 (the write-off: replacement + failure) = 60 over E[L] = 400 * Gamma(1.5) = 354.49, so
    keep repairing costs 60 / 354.49 = 0.16926 per hour."""
    out = repair_or_replace(**{**FLEET, "frailty_variance": 0}, unit="hours")
    keep = _rule(out, "keep_repairing")
    assert keep["cost_rate"] == pytest.approx(60 / (400 * math.gamma(1.5)), rel=1e-9)
    assert out["costs"]["write_off"] == 12 and out["unit"] == "hours"


def test_the_package_example():
    """RePyability's own numbers: replace at the 4th failure at 0.0899 per unit time, keep
    repairing 0.135, replace at age 199.2 at 0.1108."""
    out = repair_or_replace(**FLEET)
    assert out["lowest"]["id"] == "replace_at_failure"
    assert out["lowest"]["cost_rate"] == pytest.approx(0.0899, abs=5e-5)
    fail, age, keep = _rule(out, "replace_at_failure"), _rule(out, "replace_at_age"), _rule(out, "keep_repairing")
    assert fail["failure_count"] == 4 and fail["lowest"] and fail["vs_lowest_pct"] == 0
    assert keep["cost_rate"] == pytest.approx(0.135, abs=5e-4)
    assert age["age"] == pytest.approx(199.2, abs=0.05) and age["cost_rate"] == pytest.approx(0.1108, abs=5e-5)
    assert keep["vs_lowest_pct"] == pytest.approx((keep["cost_rate"] / fail["cost_rate"] - 1) * 100)
    assert out["method"] == "numerical" and "no covariance" in out["bounds"]


@pytest.mark.parametrize("bad, words", [
    ({"recurrent_scale": None}, "repeat failures' scale"),
    ({"write_off_shape": 0}, "more than 0"),
    ({"frailty_variance": -1}, "at least 0"),
    ({"cost_replace": 0}, "replacement cost"),
    ({"max_failures": 500}, "between 1 and 100"),
])
def test_inputs_it_cant_use_say_what_to_do(bad, words):
    with pytest.raises(FitError, match=words):
        repair_or_replace(**{**FLEET, **bad})


def test_rest_endpoint(monkeypatch):
    import mongomock

    from backend.auth import get_current_user
    from backend.tests.test_recurrent import _client

    client, app = _client(monkeypatch, mongomock.MongoClient()["reliafy_test"])
    app.dependency_overrides[get_current_user] = lambda: {"uid": "free-a", "email": "a@x.com", "name": "A"}
    try:
        r = client.post("/api/strategy/repair-or-replace", json={**FLEET, "unit": "hours"})
        assert r.status_code == 200, r.text
        assert r.json()["lowest"]["id"] == "replace_at_failure"
        bad = client.post("/api/strategy/repair-or-replace", json={**FLEET, "cost_replace": None})
        assert bad.status_code == 422 and "replacement cost" in bad.json()["detail"]
    finally:
        app.dependency_overrides.clear()


@pytest.mark.usefixtures("mcp_on")
def test_mcp_action_free_and_pro(env):  # noqa: F811
    args = {"action": "repair_or_replace", **FLEET, "unit": "hours"}
    pro = _ok(_call(env.oauth[PRO], "analyse", args))
    free = _ok(_call(env.oauth[FREE], "analyse", args))  # numerical: free
    assert pro["rules"] == free["rules"] and pro["lowest"]["id"] == "replace_at_failure"
    missing = _call(env.oauth[PRO], "analyse", {"action": "repair_or_replace", "cost_repair": 1})
    assert missing.is_error and "recurrent_scale" in missing.content[0].text
