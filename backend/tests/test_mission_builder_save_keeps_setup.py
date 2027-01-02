"""Saving a mission's own RBD in the builder keeps the mission's setup (#1123).

SUP-MIS-02 / SYS-MIS-12: the builder carried a mission RBD's phases and link but not its
``mission_setup`` (start, clock, label, starting state). Saving the diagram wiped it, so a mission
flown As today went back to New and showed the from-new figure with no notice.

The drone of test_mission_calculate_as_today: gimbal Weibull (400 h, 1.6) at 520 h, flight
controller exponential (MTBF 5,000 h), Patrol 10 h. By hand, As today:
R = R_g(530)/R_g(520) x exp(-10/5000) = exp(-((530/400)^1.6 - (520/400)^1.6) - 0.002)
  = exp(-(1.5687 - 1.5216) - 0.002) = 0.9521;
from new it would be exp(-(10/400)^1.6 - 0.002) = 0.9971.
"""

import math

import pytest

from backend.tests.test_mission_calculate_as_today import FC, _drone, _hg, _ok, env  # noqa: F401


def test_1123_builder_save_keeps_as_today(env):  # noqa: F811
    client, m, db = env
    rid, mid = _drone(m, db)
    stored = db.rbds.find_one({"_id": rid})
    assert stored["graph"]["mission_setup"]["from"] == "today"
    # What the builder sent before the fix: the graph without the setup.
    sent = {k: v for k, v in stored["graph"].items() if k not in ("mission_setup", "mission_start")}
    _ok(client.post("/api/rbds", json={"name": stored["name"], "graph": sent, "id": rid}))
    after = db.rbds.find_one({"_id": rid})["graph"]
    assert after["mission_setup"] == stored["graph"]["mission_setup"]
    head = _ok(client.post(f"/api/rbds/{rid}/missions/{mid}/answers", json={}))
    want_today = math.exp(-(_hg(530) - _hg(520)) - FC)
    assert head["chance"]["value"] == pytest.approx(want_today, rel=1e-6)
    assert want_today == pytest.approx(0.9521, abs=5e-4)


def test_1123_another_diagram_is_not_given_a_setup(env):  # noqa: F811
    client, m, db = env
    rid, _ = _drone(m, db)
    stored = db.rbds.find_one({"_id": rid})
    # Saved as a plain diagram (no longer a mission's own): nothing is carried onto it.
    sent = {k: v for k, v in stored["graph"].items() if k not in ("mission_setup", "mission_start", "mission_of")}
    _ok(client.post("/api/rbds", json={"name": stored["name"], "graph": sent, "id": rid}))
    assert "mission_setup" not in db.rbds.find_one({"_id": rid})["graph"]
