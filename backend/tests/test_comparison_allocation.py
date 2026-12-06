"""DSC-J08: a log-rank comparison plan with unequal groups (2 new units per old) over the API, as
the exported script's RATIO already allowed."""

import pytest

from backend.tests.test_api_tools import env  # noqa: F401

pytestmark = pytest.mark.usefixtures("mcp_on")

_PLAN = {"kind": "logrank", "solve_for": "sample_size", "hazard_ratio": 0.8, "event_probability": 0.5,
         "power": 0.9, "confidence": 0.95, "one_sided": False, "looks": 2, "boundary": "obrien_fleming"}


def test_a_two_to_one_group_sequential_plan(env):  # noqa: F811
    # The persona's 2:1 plan: 953 failures at most (949.6 for one analysis, Schoenfeld's
    # 4/(p(1-p)) scaling of the 1:1 plan's 844.1 by 0.25/0.2222), 1,271 new and 636 old units.
    r = env.post("/api/v1/analyse/plan_comparison", {**_PLAN, "allocation_ratio": 2, "python": True})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["allocation_ratio"] == 2.0
    assert (out["events"], out["units_new"], out["units_old"]) == (953, 1271, 636)
    assert "RATIO = 2.0  # new units per old unit" in out["script"]["script"]
    # Left out: equal groups, as before (847, 847 / 847).
    same = env.post("/api/v1/analyse/plan_comparison", _PLAN).json()
    assert (same["events"], same["units_new"], same["units_old"], same["allocation_ratio"]) == (847, 847, 847, 1.0)


def test_a_fixed_design_and_power_take_the_ratio(env):  # noqa: F811
    fixed = env.post("/api/v1/analyse/plan_comparison",
                     {**_PLAN, "looks": None, "boundary": None, "allocation_ratio": 2}).json()
    assert (fixed["events"], fixed["units_new"], fixed["units_old"]) == (950, 1267, 634)
    power = env.post("/api/v1/analyse/plan_comparison",
                     {"kind": "logrank", "solve_for": "power", "hazard_ratio": 0.8, "event_probability": 0.5,
                      "units_per_group": 636, "allocation_ratio": 2, "confidence": 0.95}).json()
    assert (power["units_new"], power["units_old"]) == (1272, 636)
    assert env.post("/api/v1/analyse/plan_comparison", {**_PLAN, "allocation_ratio": 0}).status_code == 422
