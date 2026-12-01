"""A counter on an asset that's a location (a generator set, an aircraft): one run-hour meter
counts every position there, as a counter on a position counts the positions inside it, unless a
position has a nearer counter in that unit of its own."""

import pytest

from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore

TODAY = "2026-12-01"


@pytest.fixture
def m():
    m = Maintenance(GraphStore(":memory:", PROJECTORS), "org-loc-counter", "tester")
    m.today = lambda: TODAY
    return m


def _set(m):
    yard = m.create_location("Yard")["id"]
    g3 = m.create_location("G-3 generator set", parent_id=yard)["id"]
    engine = m.create_position("Engine", location_id=g3)["id"]
    injector = m.create_position("Injector", parent_id=engine)["id"]
    starter = m.create_position("Starter motor", location_id=g3)["id"]
    return yard, g3, engine, injector, starter


def test_a_counter_on_the_set_counts_every_position_there(m):
    yard, g3, engine, injector, starter = _set(m)
    hours = m.add_point(None, "G-3 run hours", kind="counter", unit="hours", location_id=g3)
    assert hours["location"] == {"id": g3, "name": "G-3 generator set"} and hours["position"] is None
    for pid in (engine, injector, starter):
        assert m._use_counter(pid, "hours")["id"] == hours["id"]
    # Nothing counts starts yet; one on the starter itself is nearer than any on the set.
    assert m._use_counter(starter, "starts") is None
    own = m.add_point(starter, "Starter starts", kind="counter", unit="starts")
    m.add_point(None, "G-3 starts", kind="counter", unit="starts", location_id=g3)
    assert m._use_counter(starter, "starts")["id"] == own["id"]
    assert m._use_counter(engine, "starts")["name"] == "G-3 starts"
    # A counter on the yard around it counts it too, when the set has none in that unit.
    landings = m.add_point(None, "Yard cycles", kind="counter", unit="cycles", location_id=yard)
    assert m._use_counter(injector, "cycles")["id"] == landings["id"]


def test_readings_and_the_list_on_a_location(m):
    _, g3, engine, _, _ = _set(m)
    point = m.add_point(None, "", kind="counter", unit="hours", location_id=g3)
    assert point["name"] == "Hours counter"
    m.record_reading(point["id"], 2900, on="2025-08-04")
    m.record_reading(point["id"], 4200, on=TODAY)
    listed = m.points_at(location_ids=[g3])["points"]
    assert [(p["id"], p["reading"]) for p in listed] == [(point["id"], 4200)]
    # Listing positions only leaves it out: it's the set's, not the engine's.
    assert m.points_at(position_ids=[engine])["points"] == []


def test_a_location_takes_a_counter_only(m):
    _, g3, _, _, _ = _set(m)
    with pytest.raises(Invalid, match="counter only"):
        m.add_point(None, "Vibration", kind="condition", unit="mm/s", location_id=g3)
    with pytest.raises(Invalid, match="exactly one"):
        m.add_point("x", "Both", kind="counter", unit="hours", location_id=g3)


def test_running_hours_are_hours(m):
    _, g3, engine, _, _ = _set(m)
    point = m.add_point(None, "", kind="counter", unit="running hours", location_id=g3)
    assert point["unit"] == "hours"
    assert m._use_counter(engine, "flight hours")["id"] == point["id"]
