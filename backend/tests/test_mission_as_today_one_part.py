"""FLT-J08: a truck of one part, flown "As today", from its hour meter's one reading.

Marcus's path: a place HT-02, a position "HT-02 haul truck" in it, a position "Final drive" inside
with a Weibull life (scale 9,000 h, shape 2.2) and an hour meter read once, 6,100 h on Monday 30 Nov.
New mission on the truck, built from its positions, 140 operating hours, Starting state As today.

What went wrong (survived #1442 and #1454): a tree of one part makes a plain mission (one life
block), which flies from its own starting age, not the setup's. None was stored, so it flew from new
(99.989%) while the setup, and the footnote, said "As today". Fitting an item with "Date unknown" then
read the meter's own reading as its zero (age 0), and one reading some days ago gave "no age" at all.

By hand, R(t + 140) / R(t) with R(t) = exp(-(t / 9000)^2.2): from 6,100 h about 97.85%; after the
weekend's reading of 6,240 h, about 97.79%.
"""

from backend.maintenance import runtime as maintenance_runtime
import math
from datetime import datetime, timezone

import mongomock
import pytest

from backend.maintenance import position_models as pm
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import models as models_service

ORG = "org-flt-j08"
OWNERS = [ORG]
TODAY = "2026-12-06"
MONDAY = "2026-11-30"


def _r(t):
    return math.exp(-((t / 9000) ** 2.2))


def _from(age):
    return _r(age + 140) / _r(age)


@pytest.fixture()
def env(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import config
    from backend import db as db_mod
    from backend.auth import get_current_user
    from backend.main import app
    from backend.services import time_zones

    monkeypatch.setattr(time_zones, "_now", lambda: datetime.fromisoformat(TODAY).replace(hour=8, tzinfo=timezone.utc))
    d = mongomock.MongoClient()["flt_j08"]
    store = GraphStore(":memory:", PROJECTORS)
    monkeypatch.setattr(db_mod, "_db", d)
    monkeypatch.setattr(maintenance_runtime, "_store", store)
    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", True)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {"a@x.com"})
    app.dependency_overrides[get_current_user] = lambda: {
        "uid": ORG, "email": "a@x.com", "name": "A", "email_verified": True}
    yield TestClient(app), Maintenance(store, ORG, ORG), d
    app.dependency_overrides.pop(get_current_user, None)


def _ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def _truck(client, m, db):
    place = _ok(client.post("/api/maintenance/locations", json={"name": "HT-02"}))["id"]
    truck = _ok(client.post("/api/maintenance/positions", json={"name": "HT-02 haul truck", "location_id": place}))["id"]
    drive = _ok(client.post("/api/maintenance/positions", json={"name": "Final drive", "parent_id": truck}))["id"]
    model = models_service.import_model(db, ORG, "Final drive", "weibull", unit="Hours", params=[
        {"name": "alpha", "value": 9000}, {"name": "beta", "value": 2.2}]).id
    pm.link_saved(m, db, OWNERS, set(), drive, "model", model)
    meter = _ok(client.post(f"/api/maintenance/positions/{drive}/points",
                            json={"name": "Hour meter", "kind": "counter", "unit": "hours"}))["id"]
    _ok(client.post(f"/api/maintenance/points/{meter}/readings", json={"value": 6100, "on": MONDAY}))
    return truck, drive, meter


def _mission(client, truck, name):
    made = _ok(client.post(f"/api/maintenance/positions/{truck}/missions", json={
        "name": name, "tree": True, "length": {"value": 140, "unit": "hours"},
        "setup": {"clock": "operating", "start": "now", "calendar": {"linked": True}, "from": "today"}}))
    return made["rbd"]["id"], made["mission"]["id"]


def _answers(client, rid, mid):
    return _ok(client.post(f"/api/rbds/{rid}/missions/{mid}/answers"))


def test_as_today_on_a_truck_of_one_part_reads_its_meter(env):
    client, m, db = env
    truck, drive, meter = _truck(client, m, db)
    rid, mid = _mission(client, truck, "Roster week")
    # Saved as today: the plain mission's own starting state is Its age now, not New.
    rows = _ok(client.get(f"/api/rbds/{rid}/missions"))["missions"]
    row = next(r for r in rows if r["id"] == mid)
    assert row.get("simple") and row["start"] == {"now": True}
    got = _answers(client, rid, mid)
    assert got["setup"]["from"] == "today" and not got["setup"].get("no_ages"), got["start_ages"][0].get("reason")
    assert got["chance"]["value"] == pytest.approx(_from(6100), rel=1e-6)
    assert round(got["chance"]["value"] * 100, 2) == 97.85
    ages = {r["label"]: r for r in got["start_ages"]}
    assert ages["Final drive"]["age"] == pytest.approx(6100)
    assert "Hour meter" in ages["Final drive"]["note"]
    # Calculate (the phases and the curve) agrees with the headline.
    calc = _ok(client.post(f"/api/rbds/{rid}/missions/{mid}/calculate", json={}))
    assert calc["reliability"] == pytest.approx(_from(6100), rel=1e-6)

    # The weekend's reading: the same mission follows the meter, without retyping anything.
    _ok(client.post(f"/api/maintenance/points/{meter}/readings", json={"value": 6240, "on": TODAY}))
    again = _answers(client, rid, mid)
    assert again["chance"]["value"] == pytest.approx(_from(6240), rel=1e-6)
    assert round(again["chance"]["value"] * 100, 2) == 97.79


def test_fitting_with_date_unknown_counts_from_the_meters_zero(env):
    """Fit an item… with Date unknown read the meter at "fitting" (the day it was recorded) as the
    item's zero: age 0. The meter is the only information, so its latest reading is the age, said."""
    client, m, db = env
    truck, drive, meter = _truck(client, m, db)
    _ok(client.post(f"/api/maintenance/positions/{drive}/fit",
                    json={"new_item": {"name": "Final drive unit"}, "date_unknown": True}))
    pos = _ok(client.get(f"/api/maintenance/positions/{drive}"))
    age = pos["ages"][0]
    assert age["age"] == pytest.approx(6100)
    assert "counted from the counter's 0" in age["note"] and "unknown" in age["note"]
    assert "not carried on to today" in age["note"]
    rid, mid = _mission(client, truck, "Roster week")
    got = _answers(client, rid, mid)
    assert got["chance"]["value"] == pytest.approx(_from(6100), rel=1e-6)
    _ok(client.post(f"/api/maintenance/points/{meter}/readings", json={"value": 6240, "on": TODAY}))
    assert _answers(client, rid, mid)["chance"]["value"] == pytest.approx(_from(6240), rel=1e-6)


def test_a_known_fit_with_one_earlier_reading_is_its_age_at_that_reading(env):
    """Fitted on a known day before Monday, the meter read once on Monday (no reading at fitting, so
    the age before it is unknown unless the item went in new): fitted new, its age is Monday's reading,
    not "needs two readings"."""
    client, m, db = env
    truck, drive, meter = _truck(client, m, db)
    # The reading came first in _truck; fit as of an earlier day (fitted new: counted from 0 then).
    _ok(client.post(f"/api/maintenance/positions/{drive}/fit",
                    json={"new_item": {"name": "Final drive unit"}, "on": "2025-01-10"}))
    pos = _ok(client.get(f"/api/maintenance/positions/{drive}"))
    assert pos["ages"][0]["age"] == pytest.approx(6100)


def test_choosing_new_on_the_plain_mission_sticks(env):
    """The plain mission's own control (New / An age / Its age now) and the setup never disagree:
    picking New flies it from new and the answers say every block starts new."""
    client, m, db = env
    truck, drive, meter = _truck(client, m, db)
    rid, mid = _mission(client, truck, "Roster week")
    _ok(client.put(f"/api/rbds/{rid}/missions/{mid}", json={"start": "new"}))
    got = _answers(client, rid, mid)
    assert got["setup"]["from"] == "new"
    assert got["chance"]["value"] == pytest.approx(_from(0), rel=1e-6)


def test_a_plain_mission_with_no_age_to_read_says_so(env):
    """No meter on the part: As today can't read an age, so it's taken as new, named, with the reason."""
    client, m, db = env
    truck = _ok(client.post("/api/maintenance/positions", json={"name": "HT-05 haul truck"}))["id"]
    drive = _ok(client.post("/api/maintenance/positions", json={"name": "Final drive", "parent_id": truck}))["id"]
    model = models_service.import_model(db, ORG, "FD", "weibull", unit="Hours", params=[
        {"name": "alpha", "value": 9000}, {"name": "beta", "value": 2.2}]).id
    pm.link_saved(m, db, OWNERS, set(), drive, "model", model)
    rid, mid = _mission(client, truck, "Roster week")
    got = _answers(client, rid, mid)
    assert got["setup"]["from"] == "today" and got["setup"]["no_ages"] is True
    row = got["start_ages"][0]
    assert row["label"] == "Final drive" and row["age"] is None and row["starts_new"]
    assert "no hours counter" in row["reason"]
