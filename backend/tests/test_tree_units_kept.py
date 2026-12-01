"""An RBD built from the tree keeps every block on its own measure.

The aircraft has more lives in landings (three gear legs, two brakes) than in hours (two engines,
avionics). The diagram used to take the majority, landings, and leave the hours blocks out as
placeholders. Now the diagram is in hours whenever any life is in time, and the landings lives run
on the landings the phases count (or their usage rate).

By hand, a deployment of 10 flight hours then 2 landings, everything in series:
R = exp(-3*10/5000) ... engines and avionics exponential, legs and brakes Weibull in landings.
"""

import math

import mongomock
import pytest

from backend.maintenance import position_models as pm
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import mission_answers as ma
from backend.services import models as models_service
from backend.services import rbd_missions as rm

ORG = "org-tree-units"
OWNERS = [ORG]


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


@pytest.fixture()
def db(monkeypatch):
    from backend import db as db_mod

    d = mongomock.MongoClient()["tree_units"]
    monkeypatch.setattr(db_mod, "_db", d)
    return d


def _model(db, name, dist, params, unit):
    return models_service.import_model(db, ORG, name, dist, unit=unit, params=params).id


def _aircraft(m, db, hours_unit="Hours"):
    top = m.create_position("Survey aircraft")["id"]
    eng = _model(db, "Engine", "exponential", [{"name": "failure_rate", "value": 1 / 5000}], hours_unit)
    av = _model(db, "Avionics", "exponential", [{"name": "failure_rate", "value": 1 / 8000}], hours_unit)
    leg = _model(db, "Gear leg", "weibull", [{"name": "alpha", "value": 4000}, {"name": "beta", "value": 2}], "Landings")
    brake = _model(db, "Brake", "weibull", [{"name": "alpha", "value": 900}, {"name": "beta", "value": 1.5}], "Landings")
    for name, model in (("Engine 1", eng), ("Engine 2", eng), ("Avionics", av), ("Leg 1", leg), ("Leg 2", leg),
                        ("Leg 3", leg), ("Brake 1", brake), ("Brake 2", brake)):
        p = m.create_position(name, parent_id=top)["id"]
        pm.link_saved(m, db, OWNERS, set(), p, "model", model)
    return top


def _want(hours, landings):
    r = math.exp(-2 * hours / 5000 - hours / 8000)
    r *= math.exp(-3 * (landings / 4000) ** 2 - 2 * (landings / 900) ** 1.5)
    return r


@pytest.mark.parametrize("hours_unit", ["Hours", "Flight hours"])
def test_hours_lives_stay_in_when_most_are_in_landings(m, db, hours_unit):
    top = _aircraft(m, db, hours_unit)
    made = pm.build_mission_rbd(m, db, OWNERS, set(), top, ORG, "Deployment", tree=True)
    assert made["placeholders"] == []
    graph = db.rbds.find_one({"_id": made["rbd"]["id"]})["graph"]
    assert graph["unit"].lower().endswith("hours")
    assert len([n for n in graph["nodes"] if n["type"] == "component"]) == 8
    g, mission = rm.save(graph, rm.LEGACY_ID, phases=[{"name": "Fly", "duration": 10},
                                                      {"name": "Land", "duration": 0, "usage": {"Landings": 2}}])
    got = ma.answers(db, OWNERS, g, mission, m=m, position_id=top, today=m.today())
    assert got["chance"]["value"] == pytest.approx(_want(10, 2), rel=1e-6)


def test_with_no_counts_the_landings_lives_are_refused_in_words(m, db):
    from backend.services.rbd_analysis import AnalysisError

    top = _aircraft(m, db)
    made = pm.build_mission_rbd(m, db, OWNERS, set(), top, ORG, "Deployment", tree=True)
    graph = db.rbds.find_one({"_id": made["rbd"]["id"]})["graph"]
    g, mission = rm.save(graph, rm.LEGACY_ID, phases=[{"name": "Fly", "duration": 10}])
    with pytest.raises(AnalysisError, match="Landings"):
        ma.answers(db, OWNERS, g, mission, m=m, position_id=top, today=m.today())


def test_the_structure_rbd_keeps_them_too(m, db):
    from backend.maintenance import rbd_derive

    top = _aircraft(m, db)
    out = rbd_derive.save(m, db, top, OWNERS)
    assert out["placeholders"] == [] and out["unit"] == "Hours" and out["blocks"] == 8
