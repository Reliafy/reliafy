"""A life whose unit no counter ageing its position counts is flagged where it's shown.

The survey aircraft: its counters count flight hours and landings. An engine's life saved in running
hours (the form's default) is aged from the flight hours counter, as running hours and flight hours are
one clock to ages, but they aren't the same clock on an aircraft (engines run on the ground), so the row
says to check. A gear leg's life saved in hours instead of landings gets the same note. A life in
flight hours or landings, a calendar life, and a part with no counters anywhere above it say nothing.
The check is worked out when read, so a counter added after the life is checked too.
"""

import mongomock
import pytest

from backend.maintenance import position_models as pm
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import models as models_service

ORG = "org-life-unit-check"
OWNERS = [ORG]


@pytest.fixture()
def m():
    m = Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")
    m.today = lambda: "2026-12-01"
    return m


@pytest.fixture()
def db(monkeypatch):
    from backend import db as db_mod

    d = mongomock.MongoClient()["life_unit_check"]
    monkeypatch.setattr(db_mod, "_db", d)
    return d


def _life(m, db, pid, unit):
    model = models_service.import_model(db, ORG, f"{pid} life {unit}", "weibull", unit=unit,
                                        params=[{"name": "alpha", "value": 3000}, {"name": "beta", "value": 1.4}])
    return pm.link_saved(m, db, OWNERS, set(), pid, "model", model.id)


def _checks(m, db, pid):
    links = pm.describe(m, db, OWNERS, set(), m.position_models(pid))
    return [x["unit_check"] for x in links]


def test_a_life_in_a_unit_no_counter_counts_is_flagged_even_with_the_counter_added_after(m, db):
    plane = m.create_location("Survey aircraft")["id"]
    engine = m.create_position("Engine 1", location_id=plane)["id"]
    gear = m.create_position("Gear leg 1", location_id=plane)["id"]
    avionics = m.create_position("Avionics", location_id=plane)["id"]
    _life(m, db, engine, "hours")
    _life(m, db, gear, "Hours")
    _life(m, db, avionics, "flight hours")
    # No counters yet: it runs at its duty, nothing to check against.
    assert _checks(m, db, engine) == [None]
    m.add_point(None, "Airframe flight hours", kind="counter", unit="flight hours", location_id=plane)
    m.add_point(None, "Landings", kind="counter", unit="landings", location_id=plane)
    [eng] = _checks(m, db, engine)
    assert eng == ("Its life is in running hours, but the counters that age Engine 1 count flight hours and "
                   "landings: its age is read from Airframe flight hours (flight hours). Check the life's unit: "
                   "running hours and flight hours aren't the same clock.")
    assert "Gear leg 1 count flight hours and landings" in _checks(m, db, gear)[0]
    assert _checks(m, db, avionics) == [None]
    # The same on the position's ages (its read, and get.position over MCP).
    ages = pm.ages_now(m, pm.fetcher(db, OWNERS), engine)
    assert ages[0]["unit_check"] == eng
    assert "unit_check" not in pm.ages_now(m, pm.fetcher(db, OWNERS), avionics)[0]


def test_no_counter_in_its_unit_says_its_age_cant_be_read(m, db):
    rig = m.create_position("Drill rig")["id"]
    bit = m.create_position("Bit", parent_id=rig)["id"]
    m.add_point(rig, "Hour meter", kind="counter", unit="hours")
    _life(m, db, bit, "metres")
    [got] = _checks(m, db, bit)
    assert got.endswith("none counts metres, so its age can't be read from them. Check the life's unit, or add a "
                        "metres counter.")
    # Plural, case and running-hours spellings are one unit; a calendar life needs no counter.
    pump = m.create_position("Pump", parent_id=rig)["id"]
    _life(m, db, pump, "Operating Hours")
    _life(m, db, pump, "months")
    assert _checks(m, db, pump) == [None, None]


def test_counters_keep_flight_hours_as_hours_so_the_name_says_which(m, db):
    """A counter's unit is stored as hours whether it was added as hours or flight hours (one clock to
    ages): one named for flight hours reads as flight hours; an hour meter as running hours."""
    rig = m.create_position("Drill rig")["id"]
    comp = m.create_position("Compressor", parent_id=rig)["id"]
    m.add_point(rig, "Hour meter", kind="counter", unit="hours")
    _life(m, db, comp, "flight hours")
    [got] = _checks(m, db, comp)
    assert got.startswith("Its life is in flight hours, but the counters that age Compressor count running hours")
