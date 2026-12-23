"""A truck's hour meter kept on its serial ages the parts inside it.

TR-90 haul truck (a product): engine (Weibull 14,000 h, shape 1.8), transmission (10,000, 2.4), two wheel
motors (18,000, 1.5) and a hydraulic pump (8,000, 2.0), all needed. HT-03 is built from it on a date nobody
knows, and its page's Add a counter put one hour meter on the truck itself, reading 2,000 h. The Built items
table showed 2,000 hours, but the mission flown as today said no counter above its parts had a reading and
answered from new (99.80%). By hand, the product of S(2140) / S(2000) over the five parts: 97.57%.
"""

import math

import mongomock
import pytest

from backend.maintenance import built_missions
from backend.maintenance import position_models as pm
from backend.maintenance import rbd_tree_plan
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import mission_answers as ma
from backend.services import models as models_service
from backend.services import rbd_missions as rm

ORG = "org-item-meter"
OWNERS = [ORG]
TODAY = "2026-12-23"
PARTS = {"Engine": (14000, 1.8), "Transmission": (10000, 2.4), "Left wheel motor": (18000, 1.5),
         "Right wheel motor": (18000, 1.5), "Hydraulic pump": (8000, 2.0)}


def _through(age, hours=140.0):
    return math.exp(-sum(((age + hours) / a) ** b - (age / a) ** b for a, b in PARTS.values()))


@pytest.fixture()
def m():
    m = Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")
    m.today = lambda: TODAY
    return m


@pytest.fixture()
def db(monkeypatch):
    from backend import db as db_mod

    d = mongomock.MongoClient()["item_meter"]
    monkeypatch.setattr(db_mod, "_db", d)
    return d


def _life(m, db, pid, name, alpha, beta):
    model = models_service.import_model(db, ORG, name, "weibull", unit="Hours", params=[
        {"name": "alpha", "value": alpha}, {"name": "beta", "value": beta}])
    pm.link_saved(m, db, OWNERS, set(), pid, "model", model.id)


def _truck(m, db):
    top = m.create_product("TR-90 haul truck")["id"]
    for name, (a, b) in PARTS.items():
        _life(m, db, m.create_position(name, parent_id=top)["id"], name, a, b)
    pm.build_mission_rbd(m, db, OWNERS, set(), top, ORG, "Next week", tree=True,
                         setup={"clock": "operating", "from": "new"}, )
    rid = db.rbds.find_one({"graph.mission_of.position_id": top})["_id"]
    g, _ = rm.save(db.rbds.find_one({"_id": rid})["graph"], rm.LEGACY_ID, phases=[{"name": "Week", "duration": 140}])
    db.rbds.update_one({"_id": rid}, {"$set": {"graph": g}})
    out = built_missions.build_item(m, db, OWNERS, set(), top, "HT-03", dry_run=False, date_unknown=True)
    return out, {r["path"].split(" › ")[-1]: r["id"] for r in out["positions"]}


def _item_at(m, position_id):
    return m.position(position_id)["fitted"]["item"]


def _meter(m, item_id, value, on=TODAY):
    point = m.add_point(None, "Hour meter", kind="counter", unit="hours", item_id=item_id)
    m.record_reading(point["id"], value, on=on)
    return point


def _answer(m, db, position_id):
    g = db.rbds.find_one({"graph.mission_of.position_id": position_id})["graph"]
    return ma.answers(db, OWNERS, g, rm.find(g, rm.LEGACY_ID), m=m, position_id=position_id, today=TODAY)


def test_one_meter_on_the_built_truck_ages_all_its_parts(m, db):
    out, at = _truck(m, db)
    top = out["top_position_id"]
    assert _answer(m, db, top)["chance"]["value"] == pytest.approx(_through(0), rel=1e-9)
    item = _item_at(m, top)["id"]
    _meter(m, item, 2000)
    got = _answer(m, db, top)
    assert got["chance"]["value"] == pytest.approx(_through(2000), rel=1e-9)
    assert round(got["chance"]["value"], 5) == 0.97573
    assert not got["setup"].get("no_ages")
    assert {r["label"]: r["age"] for r in got["start_ages"]} == {name: 2000 for name in PARTS}
    assert all("Hour meter" in r["note"] for r in got["start_ages"])
    # A meter on the part itself is still the one read.
    own = m.add_point(at["Engine"], "Engine hours", kind="counter", unit="hours")
    m.record_reading(own["id"], 500, on=TODAY)
    assert {r["label"]: r["age"] for r in _answer(m, db, top)["start_ages"]}["Engine"] == 500


def test_the_parts_page_says_the_age_its_missions_start_from(m, db):
    out, at = _truck(m, db)
    item = _item_at(m, out["top_position_id"])
    [before] = pm.ages_now(m, pm.fetcher(db, OWNERS), at["Engine"])
    assert before["age"] is None and "mission_age" not in before
    # What would give it one: a reading alone, on a counter nobody has added yet, or on one with none.
    assert before["needs"] == {"reading": True, "design": False, "counter": None}
    point = m.add_point(None, "Hour meter", kind="counter", unit="hours", item_id=item["id"])
    [unread] = pm.ages_now(m, pm.fetcher(db, OWNERS), at["Engine"])
    assert unread["needs"]["counter"]["name"] == "Hour meter" and "mission_age" not in unread
    m.record_reading(point["id"], 2000, on=TODAY)
    [row] = pm.ages_now(m, pm.fetcher(db, OWNERS), at["Engine"])
    assert "needs" not in row
    # What it said stays (nothing is fitted there); the age is beside it.
    assert row["age"] is None and row["reason"] == "nothing is fitted at Engine"
    assert row["mission_age"]["age"] == 2000
    assert row["mission_age"]["counter"]["on"] == {"id": item["id"], "name": item["name"], "kind": "item"}


def test_a_fitted_part_counts_from_the_trucks_meter_when_it_went_in(m, db):
    """A new pump fitted on 1 Nov at 1,500 h on the truck's meter, 2,000 h today: 500 h old. It was aged
    at 24 h a day since 1 Nov (1,248 h), as if the truck had no meter."""
    out, at = _truck(m, db)
    item = _item_at(m, out["top_position_id"])["id"]
    point = _meter(m, item, 1500, on="2026-11-01")
    m.record_reading(point["id"], 2000, on=TODAY)
    m.fit(at["Hydraulic pump"], new_item={"name": "Pump 2"}, on="2026-11-01")
    got = rbd_tree_plan.block_age(m, m.s.node(ORG, at["Hydraulic pump"]), "hours")
    assert got["age"] == pytest.approx(500) and got["basis"] == "counter"


def test_a_swapped_units_meter_isnt_read_for_the_parts_it_wasnt_there_for(m, db):
    """A pump set whose set was changed over: the one there now brings a meter with 9,000 h on it, and
    the seal inside was never in it for those, so the seal has no hours to read."""
    top = m.create_position("Pump set")["id"]
    seal = m.create_position("Seal", parent_id=top)["id"]
    m.fit(top, new_item={"name": "Set A"}, on="2025-01-01")
    m.remove(top, on="2026-06-01", reason="planned")
    m.fit(top, new_item={"name": "Set B"}, on="2026-06-01")
    _meter(m, _item_at(m, top)["id"], 9000)
    assert m._use_counter(seal, "hours") is None
