"""Calculate flies a mission from the starting state shown.

SYS-MIS-14: under As today the headline (…/answers) used each block's age now, while the Phases
table and the curve came from …/calculate with no starting state, so they stayed on the from-new
figures (Patrol 99.46% beside a 77.8% headline). Calculate now takes {"from": "today"} and builds the
same state the answers do, so the phases, the curve and the headline agree.

The inspection drone here: camera gimbal Weibull (scale 400 flight hours, shape 1.6) at 520 h on its
counter (0 at fitting), flight controller exponential (MTBF 5,000 h). Patrol, 10 flight hours.
By hand: from new R = exp(-(10/400)^1.6 - 10/5000); from today R = R_g(530)/R_g(520) x exp(-10/5000).
The weakest block's figure is its share of the phase's failures (-ln R by block), not a chance.
"""

from backend.maintenance import runtime as maintenance_runtime
import math

import mongomock
import pytest

from backend.maintenance import position_models as pm
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import models as models_service
from backend.services import rbd_missions as rm

ORG = "org-calc-as-today"
OWNERS = [ORG]
FITTED = "2025-06-02"


def _hg(t):
    return (t / 400) ** 1.6


FC = 10 / 5000


@pytest.fixture()
def env(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import config
    from backend import db as db_mod
    from backend.auth import get_current_user
    from backend.main import app

    d = mongomock.MongoClient()["calc_as_today"]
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


def _drone(m, db):
    top = m.create_position("IN-8 0007")["id"]
    gimbal = models_service.import_model(db, ORG, "Gimbal", "weibull", unit="Hours", params=[
        {"name": "alpha", "value": 400}, {"name": "beta", "value": 1.6}]).id
    fc = models_service.import_model(db, ORG, "FC", "exponential", unit="Hours", params=[
        {"name": "failure_rate", "value": 1 / 5000}]).id
    ids = {}
    for name, model in (("Camera gimbal", gimbal), ("Flight controller", fc)):
        ids[name] = m.create_position(name, parent_id=top)["id"]
        pm.link_saved(m, db, OWNERS, set(), ids[name], "model", model)
        m.fit(ids[name], new_item={"name": f"0007 {name}"}, on=FITTED)
    hrs = m.add_point(top, "0007 flight hours", kind="counter", unit="hours")["id"]
    m.record_reading(hrs, 0, at=f"{FITTED}T00:00")
    m.record_reading(hrs, 520, at=f"{m.today()}T00:00")
    made = pm.build_mission_rbd(m, db, OWNERS, set(), top, ORG, "Inspection day", tree=True,
                                setup={"clock": "operating", "from": "today"})
    rid = made["rbd"]["id"]
    graph = db.rbds.find_one({"_id": rid})["graph"]
    g, mission = rm.save(graph, rm.LEGACY_ID, phases=[{"name": "Patrol", "duration": 10}])
    db.rbds.update_one({"_id": rid}, {"$set": {"graph": g}})
    return rid, mission["id"]


def test_997_calculate_from_today_matches_the_headline(env):
    client, m, db = env
    rid, mid = _drone(m, db)
    new = _ok(client.post(f"/api/rbds/{rid}/missions/{mid}/calculate", json={}))
    today = _ok(client.post(f"/api/rbds/{rid}/missions/{mid}/calculate", json={"from": "today"}))
    head = _ok(client.post(f"/api/rbds/{rid}/missions/{mid}/answers", json={"from": "today"}))
    want_new = math.exp(-_hg(10) - FC)
    want_today = math.exp(-(_hg(530) - _hg(520)) - FC)
    assert new["phases"][0]["reliability_at_end"] == pytest.approx(want_new, rel=1e-6)
    assert today["phases"][0]["reliability_at_end"] == pytest.approx(want_today, rel=1e-6)
    assert today["reliability"] == pytest.approx(head["chance"]["value"], rel=1e-9)
    assert today["reliability"] == pytest.approx(want_today, rel=1e-6)
    # The weakest block is the gimbal, and its figure is its share of the phase's failures.
    share_new = _hg(10) / (_hg(10) + FC)
    share_today = (_hg(530) - _hg(520)) / (_hg(530) - _hg(520) + FC)
    assert new["phases"][0]["weakest"]["label"] == "Camera gimbal"
    assert new["phases"][0]["weakest"]["share"] == pytest.approx(share_new, rel=2e-3)
    assert today["phases"][0]["weakest"]["share"] == pytest.approx(share_today, rel=2e-3)
    # Where each age came from, as the answers say it.
    ages = {r["label"]: r for r in today["start_ages"]}
    assert ages["Camera gimbal"]["age"] == pytest.approx(520)
    # Worked out from today, it isn't kept as the list's from-new result.
    kept = db.rbds.find_one({"_id": rid}).get("mission_results", {}).get(mid)
    assert kept is None or kept.get("reliability") == pytest.approx(new["reliability"])


def test_997_from_must_be_new_or_today(env):
    client, m, db = env
    rid, mid = _drone(m, db)
    bad = client.post(f"/api/rbds/{rid}/missions/{mid}/calculate", json={"from": "yesterday"})
    assert bad.status_code == 422 and "from is new or today" in bad.json()["detail"]


def test_calculate_and_the_answers_take_the_unsaved_renew(env):
    """Persona SUP-MIS-04: ticking Renew and pressing Calculate showed nothing new until Save. Calculate
    and the answers now take the Starting state's what-ifs on screen (what_if, unsaved): the gimbal
    renewed starts new, the controller (exponential) is unchanged, so R = exp(-(10/400)^1.6 - 10/5000).
    Nothing is saved: the stored setup has no renew afterwards, and the as-today figure comes back."""
    client, m, db = env
    rid, mid = _drone(m, db)
    graph = db.rbds.find_one({"_id": rid})["graph"]
    gimbal = next(n["id"] for n in graph["nodes"] if (n.get("data") or {}).get("label") == "Camera gimbal")
    what_if = {"renew": [gimbal]}
    calc = _ok(client.post(f"/api/rbds/{rid}/missions/{mid}/calculate", json={"from": "today", "what_if": what_if}))
    head = _ok(client.post(f"/api/rbds/{rid}/missions/{mid}/answers", json={"from": "today", "what_if": what_if}))
    renewed = math.exp(-_hg(10) - FC)
    assert calc["reliability"] == pytest.approx(renewed, rel=1e-6)
    assert head["chance"]["value"] == pytest.approx(renewed, rel=1e-6)
    assert any("Renewed before the mission" in n for n in calc["notes"])
    assert rm.setup_of(db.rbds.find_one({"_id": rid})["graph"]).get("renew") is None
    again = _ok(client.post(f"/api/rbds/{rid}/missions/{mid}/answers", json={"from": "today"}))
    assert again["chance"]["value"] == pytest.approx(math.exp(-(_hg(530) - _hg(520)) - FC), rel=1e-6)
    bad = client.post(f"/api/rbds/{rid}/missions/{mid}/calculate", json={"from": "today", "what_if": {"oops": 1}})
    assert bad.status_code == 422


def test_as_today_reads_an_empty_positions_counter_and_names_the_rest(env):
    """MNE-MIS-01 / MNE-RED-01: "As today" stopped at "nothing is fitted" before it read the counter, so
    a motor's two bearings (Weibull 30,000 h, shape 1.8) with the motor's hour meter at 6,000 h flew from
    new. With nothing fitted, the counter above them is read from its 0 (said), so each bearing starts at
    6,000 h: by hand R = [exp(-((8000/30000)^1.8 - (6000/30000)^1.8))]^2 ≈ 0.928. A third block with no
    counter anywhere (on its own, outside the motor) still starts new, and the answer names it."""
    client, m, db = env
    top = m.create_position("Mill")["id"]
    motor = m.create_position("Mill motor", parent_id=top)["id"]
    brg = models_service.import_model(db, ORG, "Bearing", "weibull", unit="Hours", params=[
        {"name": "alpha", "value": 30000}, {"name": "beta", "value": 1.8}]).id
    fan = models_service.import_model(db, ORG, "Fan", "exponential", unit="Hours", params=[
        {"name": "failure_rate", "value": 1 / 50000}]).id
    for name in ("DE bearing", "NDE bearing"):
        pid = m.create_position(name, parent_id=motor)["id"]
        pm.link_saved(m, db, OWNERS, set(), pid, "model", brg)
    pm.link_saved(m, db, OWNERS, set(), m.create_position("Cooling fan", parent_id=top)["id"], "model", fan)
    hrs = m.add_point(motor, "Hour meter", kind="counter", unit="hours")["id"]
    m.record_reading(hrs, 6000, at=f"{m.today()}T00:00")
    made = pm.build_mission_rbd(m, db, OWNERS, set(), top, ORG, "Next 2000 h", tree=True,
                                setup={"clock": "operating", "from": "today"})
    rid = made["rbd"]["id"]
    g, mission = rm.save(db.rbds.find_one({"_id": rid})["graph"], rm.LEGACY_ID,
                         phases=[{"name": "Run", "duration": 2000}])
    db.rbds.update_one({"_id": rid}, {"$set": {"graph": g}})
    head = _ok(client.post(f"/api/rbds/{rid}/missions/{mission['id']}/answers", json={"from": "today"}))
    calc = _ok(client.post(f"/api/rbds/{rid}/missions/{mission['id']}/calculate", json={"from": "today"}))
    hb = (8000 / 30000) ** 1.8 - (6000 / 30000) ** 1.8
    want = math.exp(-2 * hb - 2000 / 50000)
    assert head["chance"]["value"] == pytest.approx(want, rel=1e-6)
    assert calc["reliability"] == pytest.approx(want, rel=1e-6)
    ages = {r["label"]: r for r in head["start_ages"]}
    # Named for the motor they're in (#1125).
    assert ages["Mill motor › DE bearing"]["age"] == pytest.approx(6000)
    assert "no item is recorded as fitted at DE bearing" in ages["Mill motor › DE bearing"]["note"]
    assert ages["Cooling fan"]["age"] is None and ages["Cooling fan"]["starts_new"]
    assert "no hours counter" in ages["Cooling fan"]["reason"]
    assert any("Cooling fan" in n and "Starts new" in n for n in head.get("assumed", []) + head.get("notes", []))
