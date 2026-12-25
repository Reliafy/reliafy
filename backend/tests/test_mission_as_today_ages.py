"""A mission built from the tree and started "As today" reads each item's age now.

The survey aircraft's airframe counters are read today: 1,850 flight hours, 3,100 landings. Engine 1
was fitted when both read 0, engine 2 at 1,450 h (so 400 h on it), a gear leg at 0 landings. A
counter read today needs no usage rate to give an age (nothing is carried forward), so no block
"Starts new". A block whose life is in landings has its age read on the landings counter.

By hand, Weibull R(t) = exp(-(t/a)^b), a block aged A over a phase of T: R(A + T) / R(A).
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

ORG = "org-as-today"
OWNERS = [ORG]


def _r(t, a, b):
    return math.exp(-((t / a) ** b))


def _aged(age, t, a, b):
    return _r(age + t, a, b) / _r(age, a, b)


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


@pytest.fixture()
def db(monkeypatch):
    from backend import db as db_mod

    d = mongomock.MongoClient()["as_today"]
    monkeypatch.setattr(db_mod, "_db", d)
    return d


def _weibull(db, name, a, b, unit):
    return models_service.import_model(db, ORG, name, "weibull", unit=unit,
                                       params=[{"name": "alpha", "value": a}, {"name": "beta", "value": b}]).id


def _aircraft(m, db, gear=False):
    top = m.create_position("Survey aircraft")["id"]
    eng = _weibull(db, "Engine", 3000, 2, "Hours")
    e1 = m.create_position("Engine 1", parent_id=top)["id"]
    e2 = m.create_position("Engine 2", parent_id=top)["id"]
    for p in (e1, e2):
        pm.link_saved(m, db, OWNERS, set(), p, "model", eng)
    hrs = m.add_point(top, "Airframe flight hours", kind="counter", unit="hours")["id"]
    lnd = m.add_point(top, "Landings", kind="counter", unit="landings")["id"]
    m.fit(e1, new_item={"name": "ENG-1123"}, on="2024-03-01")
    m.fit(e2, new_item={"name": "ENG-2290"}, on="2025-06-02")
    if gear:
        leg = m.create_position("Gear leg", parent_id=top)["id"]
        pm.link_saved(m, db, OWNERS, set(), leg, "model", _weibull(db, "Gear", 6000, 2.5, "Landings"))
        m.fit(leg, new_item={"name": "GL-01"}, on="2024-03-01")
    for value, on in ((0, "2024-03-01"), (1450, "2025-06-02"), (1850, m.today())):
        m.record_reading(hrs, value, at=f"{on}T00:00")
    for value, on in ((0, "2024-03-01"), (3100, m.today())):
        m.record_reading(lnd, value, at=f"{on}T00:00")
    return top


def _answer(m, db, top, phases, models=None):
    from backend.services.rbd_graph import normalize_graph

    made = pm.build_mission_rbd(m, db, OWNERS, set(), top, ORG, "Deployment", tree=True,
                                setup={"clock": "operating", "from": "today"})
    graph = db.rbds.find_one({"_id": made["rbd"]["id"]})["graph"]
    for node in graph["nodes"]:  # a block given its model in the mission's RBD (by its label)
        model_id = (models or {}).get((node.get("data") or {}).get("label"))
        if model_id:
            node["data"]["model"] = {"saved_model_id": model_id}
    if models:
        graph = normalize_graph(graph, resolve_saved_model=lambda mid: models_service.get_model(db, mid, ORG))
    g, mission = rm.save(graph, rm.LEGACY_ID, phases=phases)
    return ma.answers(db, OWNERS, g, mission, m=m, position_id=top, today=m.today())


def test_a_counter_read_today_gives_each_engine_its_age(m, db):
    top = _aircraft(m, db)
    got = _answer(m, db, top, [{"name": "Fly", "duration": 100}])
    assert not any("Starts new" in a for a in got["assumed"])
    want = _aged(1850, 100, 3000, 2) * _aged(400, 100, 3000, 2)  # in series, as built
    assert got["chance"]["value"] == pytest.approx(want, rel=1e-6)
    # Was every block new: exp(-2 (100/3000)^2).
    assert got["chance"]["value"] < _r(100, 3000, 2) ** 2


def test_a_life_in_landings_is_aged_on_the_landings_counter(m, db):
    top = _aircraft(m, db, gear=True)
    gear = db.models.find_one({"name": "Gear"})["_id"]
    got = _answer(m, db, top, [{"name": "Fly", "duration": 100}, {"name": "Land", "duration": 0,
                                                                   "usage": {"Landings": 40}}],
                  models={"Gear leg": gear})
    assert not any("Starts new" in a for a in got["assumed"])
    want = _aged(1850, 100, 3000, 2) * _aged(400, 100, 3000, 2) * _aged(3100, 40, 6000, 2.5)
    assert got["chance"]["value"] == pytest.approx(want, rel=1e-6)


def test_ages_for_a_landings_block_on_its_usage_rate_are_in_the_diagrams_hours():
    model = {"unit": "Landings", "usage_rate": 2.0}
    assert ma._age_measure(model, "Hours", {}) == ("Landings", 2.0)
    assert ma._age_measure(model, "Hours", {"landings": "Landings"}) == ("Landings", None)
    assert ma._age_measure({"unit": "Hours"}, "Hours", {}) == ("Hours", None)


def test_990_an_unsaved_starting_state_and_as_today_with_no_ages(m, db):
    """The Missions tab works out New or As today without saving it (from_state); As today where no
    block has an age to read says so (setup.no_ages), so a design's figure isn't read as today's."""
    top = _aircraft(m, db)
    made = pm.build_mission_rbd(m, db, OWNERS, set(), top, ORG, "Sortie", tree=True,
                                setup={"clock": "operating", "from": "new"})
    graph = db.rbds.find_one({"_id": made["rbd"]["id"]})["graph"]
    g, mission = rm.save(graph, rm.LEGACY_ID, phases=[{"name": "Fly", "duration": 100}])
    saved = ma.answers(db, OWNERS, g, mission, m=m, position_id=top, today=m.today())
    today = ma.answers(db, OWNERS, g, mission, m=m, position_id=top, today=m.today(), from_state="today")
    assert saved["setup"]["from"] == "new" and today["setup"]["from"] == "today"
    assert saved["chance"]["value"] == pytest.approx(_r(100, 3000, 2) ** 2, rel=1e-6)
    assert today["chance"]["value"] == pytest.approx(_aged(1850, 100, 3000, 2) * _aged(400, 100, 3000, 2), rel=1e-6)
    assert "no_ages" not in today["setup"]
    # Nothing fitted anywhere (a design's positions): As today has no age to read, and says so.
    bare = m.create_position("Design copy")["id"]
    engine = _weibull(db, "Engine B", 3000, 2, "Hours")
    for name in ("Engine 1", "Engine 2"):
        pm.link_saved(m, db, OWNERS, set(), m.create_position(name, parent_id=bare)["id"], "model", engine)
    made = pm.build_mission_rbd(m, db, OWNERS, set(), bare, ORG, "Sortie", tree=True,
                                setup={"clock": "operating", "from": "today"})
    graph = db.rbds.find_one({"_id": made["rbd"]["id"]})["graph"]
    g, mission = rm.save(graph, rm.LEGACY_ID, phases=[{"name": "Fly", "duration": 100}])
    got = ma.answers(db, OWNERS, g, mission, m=m, position_id=bare, today=m.today())
    assert got["setup"]["no_ages"] is True
    assert got["chance"]["value"] == pytest.approx(_r(100, 3000, 2) ** 2, rel=1e-6)


def test_1004_lives_in_flight_hours_and_starts_read_their_own_counters(m, db):
    """#1004: the life units the app offers (flight hours, starts) match the counter units it offers,
    so a life in flight hours is aged on a flight-hours counter and one in starts on a starts counter."""
    top = m.create_position("Generator set")["id"]
    eng = m.create_position("Engine", parent_id=top)["id"]
    starter = m.create_position("Starter", parent_id=top)["id"]
    pm.link_saved(m, db, OWNERS, set(), eng, "model", _weibull(db, "Engine", 3000, 2, "flight hours"))
    pm.link_saved(m, db, OWNERS, set(), starter, "model", _weibull(db, "Starter", 1500, 1.5, "starts"))
    hrs = m.add_point(top, "Hour meter", kind="counter", unit="flight hours")["id"]
    sts = m.add_point(top, "Starts", kind="counter", unit="starts")["id"]
    m.fit(eng, new_item={"name": "E-1"}, on="2024-03-01")
    m.fit(starter, new_item={"name": "S-1"}, on="2024-03-01")
    for point, value in ((hrs, 1850), (sts, 900)):
        m.record_reading(point, 0, at="2024-03-01T00:00")
        m.record_reading(point, value, at=f"{m.today()}T00:00")
    got = _answer(m, db, top, [{"name": "Run", "duration": 100, "usage": {"starts": 10}}])
    assert not any("Starts new" in a or "no counter" in a for a in got["assumed"])
    want = _aged(1850, 100, 3000, 2) * _aged(900, 10, 1500, 1.5)
    assert got["chance"]["value"] == pytest.approx(want, rel=1e-6)
