"""As today with a counter whose only reading came after the item was fitted (planning #996).

SYS-MIS-08: the AG-8 spray drone, serial 0031, fitted new on 2 Jun 2025. Today its positions' own
counters read: spray pump 310 flight hours; legs 1-3 2,100 landings, leg 4 450 landings; battery latch
1,800 landings. One reading each, today: no reading at fitting. The day is 10 h spraying (motors 7 of 8,
pump, controller, latch) then 50 landings (legs, latch).

The rule: the position's own counter with the item fitted new counts from 0 at the fitting, so each
lone reading is the item's age. Before the fix the first reading was its own zero (age 0 everywhere):
0.99359 instead of 0.86721.

By hand, -ln R by part: legs 1-3 0.0745 together, pump 0.0347, latch 0.0280, leg 4 0.0026,
controller 10/5000 = 0.002, motors 7 of 8 over 10 h at MTBF 2,000 h: 0.00069. R = 0.86721.
"""

import math

import mongomock
import pytest

from backend.maintenance import forecast
from backend.maintenance import position_models as pm
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import mission_answers as ma
from backend.services import models as models_service
from backend.services import rbd_missions as rm

ORG = "org-lone-reading"
OWNERS = [ORG]
FITTED = "2025-06-02"


def _wb(t, a, b):
    return math.exp(-((t / a) ** b))


def _aged(age, t, a, b):
    return _wb(age + t, a, b) / _wb(age, a, b)


def _expected():
    legs = _aged(2100, 50, 3000, 2.5) ** 3 * _aged(450, 50, 3000, 2.5)
    pump = _aged(310, 10, 400, 1.6)
    latch = _aged(1800, 50, 2500, 1.8)
    fc = math.exp(-10 / 5000)
    p = math.exp(-10 / 2000)
    motors = p ** 8 + 8 * p ** 7 * (1 - p)
    return legs * pump * latch * fc * motors


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


@pytest.fixture()
def db(monkeypatch):
    from backend import db as db_mod

    d = mongomock.MongoClient()["lone_reading"]
    monkeypatch.setattr(db_mod, "_db", d)
    return d


def _model(db, name, dist, params, unit):
    return models_service.import_model(db, ORG, name, dist, unit=unit, params=params).id


def _wbm(db, name, a, b, unit):
    return _model(db, name, "weibull", [{"name": "alpha", "value": a}, {"name": "beta", "value": b}], unit)


def _drone(m, db, leg_unit="landings", zero_at_fitting=False):
    top = m.create_position("AG-8 0031")["id"]
    motor = _model(db, "Motor", "exponential", [{"name": "failure_rate", "value": 1 / 2000}], "Hours")
    ids = {f"m{k}": m.create_position(f"Motor {k}", parent_id=top)["id"] for k in range(1, 9)}
    for k in range(1, 9):
        pm.link_saved(m, db, OWNERS, set(), ids[f"m{k}"], "model", motor)
    parts = {"pump": ("Spray pump", _wbm(db, "Pump", 400, 1.6, "Hours")),
             "fc": ("Flight controller", _model(db, "FC", "exponential", [{"name": "failure_rate", "value": 1 / 5000}], "Hours")),
             "latch": ("Battery latch", _wbm(db, "Latch", 2500, 1.8, "Landings"))}
    leg = _wbm(db, "Leg", 3000, 2.5, "Landings")
    for k in range(1, 5):
        parts[f"l{k}"] = (f"Landing leg {k}", leg)
    for key, (name, model) in parts.items():
        ids[key] = m.create_position(name, parent_id=top)["id"]
        pm.link_saved(m, db, OWNERS, set(), ids[key], "model", model)
    for key, pid in ids.items():
        m.fit(pid, new_item={"name": f"0031-{key}"}, on=FITTED)
    group = m.create_group("Motors, any 7 of 8", [ids[f"m{k}"] for k in range(1, 9)], k=7)["id"]
    ages = {"pump": ("hours", 310), "latch": (leg_unit, 1800), "l1": (leg_unit, 2100), "l2": (leg_unit, 2100),
            "l3": (leg_unit, 2100), "l4": (leg_unit, 450)}
    for key, (unit, value) in ages.items():
        point = m.add_point(ids[key], f"{parts[key][0]} {unit}", kind="counter", unit=unit)["id"]
        if zero_at_fitting:
            m.record_reading(point, 0, at=f"{FITTED}T00:00")
        m.record_reading(point, value, at=f"{m.today()}T00:00")
    return top, ids, group, parts


def _answers(m, db, top, ids, group, parts):
    from backend.services.rbd_graph import normalize_graph

    made = pm.build_mission_rbd(m, db, OWNERS, set(), top, ORG, "Spraying day", tree=True,
                                setup={"clock": "operating", "from": "today"})
    graph = db.rbds.find_one({"_id": made["rbd"]["id"]})["graph"]
    by_label = {name: model for name, model in parts.values()}
    for node in graph["nodes"]:  # the blocks in landings, given their models (the tree leaves them out)
        label = (node.get("data") or {}).get("label")
        if label in by_label and label.startswith(("Landing leg", "Battery latch")):
            node["data"]["model"] = {"saved_model_id": by_label[label]}
    graph = normalize_graph(graph, resolve_saved_model=lambda mid: models_service.get_model(db, mid, ORG))
    legs = ["p" + ids[f"l{k}"][:10] for k in range(1, 5)]
    air = ["g" + group[:10], "p" + ids["pump"][:10], "p" + ids["fc"][:10]]
    g, mission = rm.save(graph, rm.LEGACY_ID, phases=[
        {"name": "Spraying", "duration": 10, "not_needed": legs},
        {"name": "Landings", "duration": 0, "usage": {"landings": 50}, "not_needed": air}])
    return ma.answers(db, OWNERS, g, mission, m=m, position_id=top, today=m.today())


def test_996_a_lone_reading_after_a_new_fit_is_the_items_age(m, db):
    top, ids, group, parts = _drone(m, db)
    got = _answers(m, db, top, ids, group, parts)
    assert _expected() == pytest.approx(0.86721, abs=5e-6)
    assert got["chance"]["value"] == pytest.approx(0.86721, abs=5e-5)
    assert not any("Starts new" in a for a in got["assumed"])
    rows = {r["label"]: r for r in got["start_ages"]}
    assert rows["Spray pump"]["age"] == pytest.approx(310)
    assert rows["Landing leg 4"]["age"] == pytest.approx(450)
    assert "counted from 0 on 2025-06-02, when the item went in new" in rows["Spray pump"]["note"]
    assert rows["Spray pump"]["zero"] == "fitted_new"
    assert any(a.startswith("Counted from 0 when fitted new") and "Spray pump (310 hours)" in a for a in got["assumed"])
    # The controller has no hours counter: aged 24 h a day, and said.
    assert rows["Flight controller"]["source"] == "continuous"
    assert any(a.startswith("Aged at 24 h a day") and "Flight controller" in a for a in got["assumed"])


def test_996_the_same_with_a_zero_reading_at_fitting(m, db):
    top, ids, group, parts = _drone(m, db, zero_at_fitting=True)
    got = _answers(m, db, top, ids, group, parts)
    assert got["chance"]["value"] == pytest.approx(0.86721, abs=5e-5)


def test_996_a_cycles_counter_isnt_read_for_a_life_in_landings_and_says_so(m, db):
    top, ids, group, parts = _drone(m, db, leg_unit="cycles")
    got = _answers(m, db, top, ids, group, parts)
    rows = {r["label"]: r for r in got["start_ages"]}
    leg = rows["Landing leg 1"]
    assert leg["starts_new"] is True and leg["age"] is None
    assert "it has a cycles counter" in leg["reason"] and "add a landings counter" in leg["reason"]
    assert any("Starts new, with no age to read" in a and "Landing leg 1" in a for a in got["assumed"])
    assert rows["Spray pump"]["age"] == pytest.approx(310)


def test_996_a_counter_above_with_one_late_reading_is_refused_in_words(m):
    top = m.create_position("Survey aircraft")["id"]
    eng = m.create_position("Engine 1", parent_id=top)["id"]
    m.fit(eng, new_item={"name": "ENG-1"}, on=FITTED)
    point = m.add_point(top, "Airframe hours", kind="counter", unit="hours")["id"]
    m.record_reading(point, 1850, at=f"{m.today()}T00:00")
    got = forecast._use_age(m, eng, m.current_fitment(eng), "hours", age_only=True)
    assert "age before then is unknown" in got["reason"] and "add the counter's reading at fitting" in got["reason"]


def test_996_a_counter_above_with_a_rate_is_carried_back_to_the_fitting(m):
    top = m.create_position("Survey aircraft")["id"]
    eng = m.create_position("Engine 1", parent_id=top)["id"]
    m.fit(eng, new_item={"name": "ENG-1"}, on="2026-01-01")
    point = m.add_point(top, "Airframe hours", kind="counter", unit="hours")["id"]
    m.record_reading(point, 1000, at="2026-03-02T00:00")  # 60 days after the fitting
    m.record_reading(point, 1300, at="2026-04-01T00:00")  # 10 h a day
    got = forecast._use_age(m, eng, m.current_fitment(eng), "hours")
    assert got["zero"]["how"] == "projected"
    # 1,000 - 60 days x ~10 h a day: about 400 h at fitting, so about 900 h on it at the last reading,
    # plus what it has run since.
    per_day = got["per_day"]
    import datetime as dt
    since = (dt.date.fromisoformat(m.today()) - dt.date(2026, 4, 1)).days
    assert got["age"] == pytest.approx(1300 - (1000 - per_day * 60) + per_day * since, rel=1e-6)


def test_996_hours_with_no_counter_say_24_h_a_day(m, db):
    top, ids, group, parts = _drone(m, db)
    # Take the pump's counter away: it falls back to the clock, 24 h a day since the fitting.
    for mp in m.s.inn(m.org, ids["pump"], "ON"):
        if mp["label"] == "MeasurementPoint":
            m.retire_point(mp["id"])
    got = _answers(m, db, top, ids, group, parts)
    rows = {r["label"]: r for r in got["start_ages"]}
    assert rows["Spray pump"]["source"] == "continuous"
    assert any(a.startswith("Aged at 24 h a day") and "Spray pump" in a for a in got["assumed"])
