"""An accelerated-life model linked on a position counts in a mission built from the tree.

The dosing skid: a pump (exponential, MTBF 20,000 h) and a solenoid valve whose seal is an
accelerated-life model on temperature and load, linked to the valve as it is (no stress fixed).
The mission used to make the valve a placeholder; it is now the ALT model at each phase's stress.
By hand: R = exp(-T/20000) x the ALT model's reliability at that stress over T (its own evaluate).
"""

import math

import mongomock
import pytest

from backend.maintenance import position_models as pm
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import alt as alt_service
from backend.services import mission_answers as ma
from backend.services import models as models_service
from backend.services import rbd_missions as rm

ORG = "org-alt-mission"
OWNERS = [ORG, "__samples__"]
ALT = "sample-alt-seal"


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


@pytest.fixture()
def db(monkeypatch):
    from backend import db as db_mod
    from backend.services import samples

    d = mongomock.MongoClient()["alt_mission"]
    samples.seed_samples(d)
    monkeypatch.setattr(db_mod, "_db", d)
    return d


def _skid(m, db):
    top = m.create_position("Dosing skid")["id"]
    pump = m.create_position("Dosing pump", parent_id=top)["id"]
    valve = m.create_position("Solenoid valve", parent_id=top)["id"]
    mid = models_service.import_model(db, ORG, "Pump", "exponential", unit="Hours",
                                      params=[{"name": "failure_rate", "value": 1 / 20000}]).id
    pm.link_saved(m, db, OWNERS, set(), pump, "model", mid)
    pm.link_saved(m, db, OWNERS, set(), valve, "alt_model", ALT)
    return top


def test_the_valves_alt_model_runs_at_the_phases_stress(m, db):
    top = _skid(m, db)
    made = pm.build_mission_rbd(m, db, OWNERS, set(), top, ORG, "Season", tree=True)
    assert made["placeholders"] == []
    graph = db.rbds.find_one({"_id": made["rbd"]["id"]})["graph"]
    g, mission = rm.save(graph, rm.LEGACY_ID, phases=[{"name": "Summer", "duration": 500,
                                                       "values": {"Temperature": 343.15, "Load": 0.6}}])
    got = ma.answers(db, OWNERS, g, mission, m=m, position_id=top, today=m.today())
    at = alt_service.evaluate(db, ALT, [343.15, 0.6], OWNERS, mission_time=500)["metrics"]["mission_reliability"]
    assert got["chance"]["value"] == pytest.approx(math.exp(-500 / 20000) * at, rel=1e-4)


def test_without_the_stress_it_says_what_the_valve_needs(m, db):
    top = _skid(m, db)
    made = pm.build_mission_rbd(m, db, OWNERS, set(), top, ORG, "Season", tree=True)
    graph = db.rbds.find_one({"_id": made["rbd"]["id"]})["graph"]
    g, mission = rm.save(graph, rm.LEGACY_ID, phases=[{"name": "Summer", "duration": 500}])
    got = ma.answers(db, OWNERS, g, mission, m=m, position_id=top, today=m.today())
    assert got["chance"]["value"] is None or got.get("blocked")


def test_an_alt_row_beside_the_life_model_in_use_is_named_not_dropped(m, db):
    top = m.create_position("Valve")["id"]
    mid = models_service.import_model(db, ORG, "Valve life", "exponential", unit="Hours",
                                      params=[{"name": "failure_rate", "value": 1 / 9000}]).id
    pm.link_saved(m, db, OWNERS, set(), top, "alt_model", ALT)
    life = pm.link_saved(m, db, OWNERS, set(), top, "model", mid)
    m.use_position_model(top, life["id"])
    made = pm.build_mission_rbd(m, db, OWNERS, set(), top, ORG, "Run")
    graph = db.rbds.find_one({"_id": made["rbd"]["id"]})["graph"]
    g, mission = rm.save(graph, rm.LEGACY_ID, phases=[{"name": "Run", "duration": 100}])
    got = ma.answers(db, OWNERS, g, mission, m=m, position_id=top, today=m.today())
    assert got["chance"]["value"] == pytest.approx(math.exp(-100 / 9000), rel=1e-9)
    assert any("an accelerated-life model: make it the model in use" in a for a in got["assumed"])
