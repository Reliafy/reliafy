"""Planning #967: an item built from a product carries its design's redundancy sets and missions.

AG-3 drone (a product): Motors 1-3 (exponential, MTBF 2,000 h), any 2 of 3 will do; a Spray pump
(Weibull alpha 400 h, beta 1.6); a Landing leg (Weibull alpha 3,000 h, beta 2.5). Its mission
"Spraying day": Spraying 10 h (the leg not needed), then Landing 1 h (the motors and pump not needed).

Built items 0007 and 0044 each get a copy of the 2-of-3 set and of the mission, blocks and not-needed
lists on their own positions, started "As today". 0044 has nothing fitted: its figure is the design's
from-new one. 0007's pump has 520 h on it: its figure is lower.

Then the rule: a change on the design reaches every copy not edited on the item; a copy edited on
the item is never overwritten; one deleted there stays deleted.
"""

import mongomock
import pytest

from backend.maintenance import built_missions
from backend.maintenance import position_models as pm
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import mission_answers as ma
from backend.services import models as models_service
from backend.services import rbd_missions as rm

ORG = "org-built-inherit"
OWNERS = [ORG]


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


@pytest.fixture()
def db(monkeypatch):
    from backend import db as db_mod

    d = mongomock.MongoClient()["built_inherit"]
    monkeypatch.setattr(db_mod, "_db", d)
    return d


def _model(db, name, dist, params):
    return models_service.import_model(db, ORG, name, dist, unit="Hours", params=params).id


def _design(m, db):
    top = m.create_product("AG-3 drone", part_number="AG-3")["id"]
    motor = _model(db, "Motor", "exponential", [{"name": "failure_rate", "value": 1 / 2000}])
    ids = {f"m{i}": m.create_position(f"Motor {i}", parent_id=top)["id"] for i in (1, 2, 3)}
    for i in (1, 2, 3):
        pm.link_saved(m, db, OWNERS, set(), ids[f"m{i}"], "model", motor)
    ids["pump"] = m.create_position("Spray pump", parent_id=top)["id"]
    pm.link_saved(m, db, OWNERS, set(), ids["pump"], "model",
                  _model(db, "Pump", "weibull", [{"name": "alpha", "value": 400}, {"name": "beta", "value": 1.6}]))
    ids["leg"] = m.create_position("Landing leg", parent_id=top)["id"]
    pm.link_saved(m, db, OWNERS, set(), ids["leg"], "model",
                  _model(db, "Leg", "weibull", [{"name": "alpha", "value": 3000}, {"name": "beta", "value": 2.5}]))
    group = m.create_group("Motors, any 2 of 3", [ids[f"m{i}"] for i in (1, 2, 3)], k=2)["id"]
    made = pm.build_mission_rbd(m, db, OWNERS, set(), top, ORG, "Spraying day", tree=True,
                                setup={"clock": "operating", "from": "new"})
    rid = made["rbd"]["id"]
    _set_phases(db, rid, ids, group, landing=1)
    return top, ids, group, rid


def _set_phases(db, rid, ids, group, landing):
    graph = db.rbds.find_one({"_id": rid})["graph"]
    g, _ = rm.save(graph, rm.LEGACY_ID, phases=[
        {"name": "Spraying", "duration": 10, "not_needed": ["p" + ids["leg"][:10]]},
        {"name": "Landing", "duration": landing, "not_needed": ["g" + group[:10], "p" + ids["pump"][:10]]}])
    db.rbds.update_one({"_id": rid}, {"$set": {"graph": g}})


def _build(m, db, top, serial):
    out = built_missions.build_item(m, db, OWNERS, set(), top, serial, dry_run=False)
    return out, {r["path"].split(" › ")[-1]: r["id"] for r in out["positions"]}


def _copy(db, position_id):
    docs = list(db.rbds.find({"graph.mission_of.position_id": position_id}))
    assert len(docs) <= 1
    return docs[0] if docs else None


def _answer(m, db, doc):
    g = doc["graph"]
    return ma.answers(db, OWNERS, g, rm.find(g, rm.LEGACY_ID), m=m, position_id=g["mission_of"]["position_id"],
                      today=m.today())


def test_a_built_item_gets_the_designs_set_and_mission_on_its_own_positions(m, db):
    top, ids, group, rid = _design(m, db)
    dry = built_missions.build_item(m, db, OWNERS, set(), top, "0007")
    assert dry["counts"]["missions"] == 1 and dry["top_position_id"] is None
    out, by = _build(m, db, top, "0007")
    assert out["counts"]["missions"] == 1

    # The 2 of 3, on the item's motors, following the design's.
    sets = m.redundancy_inside(out["top_position_id"])["sets"]
    assert len(sets) == 1 and sets[0]["k"] == 2 and sets[0]["n"] == 3
    assert {x["name"] for x in sets[0]["members"]} == {"Motor 1", "Motor 2", "Motor 3"}
    assert sets[0]["design_group_id"] == group and sets[0]["follows_design"] is True

    # The mission: the item's blocks and set in the phases' not-needed lists, started As today.
    doc = _copy(db, out["top_position_id"])
    g = doc["graph"]
    assert g["mission_name"] == "Spraying day" and doc["name"] == "AG-3 drone · 0007 — Spraying day"
    assert g["mission_of"]["from_design"]["rbd_id"] == rid
    assert g[rm.SETUP_KEY]["from"] == "today"
    phases = rm.find(g, rm.LEGACY_ID)["phases"]
    copy_group = sets[0]["id"]
    assert phases[0]["not_needed"] == ["p" + by["Landing leg"][:10]]
    assert sorted(phases[1]["not_needed"]) == sorted(["g" + copy_group[:10], "p" + by["Spray pump"][:10]])
    assert any(n["id"] == "g" + copy_group[:10] and n["type"] == "knode" for n in g["nodes"])
    text = str(g)
    assert ids["pump"][:10] not in text and group[:10] not in text  # nothing of the design's left

    m.s.rebuild()  # the copied set replays to the same graph
    assert m.redundancy_inside(out["top_position_id"])["sets"][0]["id"] == copy_group


def test_each_serial_flies_the_mission_on_its_own_ages(m, db):
    top, ids, group, rid = _design(m, db)
    design = _answer(m, db, db.rbds.find_one({"_id": rid}))
    o44, _ = _build(m, db, top, "0044")
    o07, by = _build(m, db, top, "0007")
    hrs = m.add_point(o07["top_position_id"], "0007 flight hours", kind="counter", unit="hours")["id"]
    m.fit(by["Spray pump"], new_item={"name": "0007-SP"}, on="2025-06-02")
    m.record_reading(hrs, 0, at="2025-06-02T00:00")
    m.record_reading(hrs, 520, at=f"{m.today()}T00:00")

    new44 = _answer(m, db, _copy(db, o44["top_position_id"]))
    new07 = _answer(m, db, _copy(db, o07["top_position_id"]))
    # Nothing fitted on 0044: the design's from-new figure, said so.
    assert new44["chance"]["value"] == pytest.approx(design["chance"]["value"], rel=1e-9)
    assert new44["setup"].get("no_ages")
    # 0007's pump at 520 h: below the brochure figure, the pump not among those starting new.
    assert new07["chance"]["value"] < design["chance"]["value"] - 1e-4
    assert not any("Spray pump" in a for a in new07["assumed"] if "Starts new" in a)


def test_design_changes_reach_copies_not_edited_on_the_item(m, db):
    top, ids, group, rid = _design(m, db)
    a, _ = _build(m, db, top, "0007")
    b, _ = _build(m, db, top, "0031")
    ga = m.redundancy_inside(a["top_position_id"])["sets"][0]
    gb = m.redundancy_inside(b["top_position_id"])["sets"][0]

    # 0031's set edited on the item: its own from now on.
    m.update_group(gb["id"], name="0031 motors")
    m.update_group(group, k=1)
    assert m.group(ga["id"])["k"] == 1 and m.group(ga["id"])["follows_design"] is True
    assert m.group(gb["id"])["k"] == 2 and m.group(gb["id"])["follows_design"] is False
    m.retire_group(group)
    assert m.group(ga["id"])["retired"] and not m.group(gb["id"])["retired"]
    m.restore_group(group)
    assert not m.group(ga["id"])["retired"]

    # 0031's mission edited on the item; then the design's Landing phase changes.
    cb = _copy(db, b["top_position_id"])
    g, _ = rm.save(cb["graph"], rm.LEGACY_ID, name="0031's day")
    db.rbds.update_one({"_id": cb["_id"]}, {"$set": {"graph": g}})
    assert built_missions.edited(g)
    _set_phases(db, rid, ids, group, landing=3)
    rm.position_missions(m, db, OWNERS, set(), [a["top_position_id"], b["top_position_id"]])
    ca = _copy(db, a["top_position_id"])
    assert rm.find(ca["graph"], rm.LEGACY_ID)["phases"][1]["duration"] == 3
    assert not built_missions.edited(ca["graph"])
    cb2 = _copy(db, b["top_position_id"])
    assert rm.find(cb2["graph"], rm.LEGACY_ID)["phases"][1]["duration"] == 1  # its own edits kept
    assert cb2["graph"]["mission_name"] == "0031's day"

    # Links both ways (#994): the design's mission lists its built items; a copy names its design's.
    down = built_missions.links(m, db, OWNERS, db.rbds.find_one({"_id": rid})["graph"], rid)
    assert [r["serial"] for r in down["built_copies"]] == ["0007", "0031"]
    up = built_missions.links(m, db, OWNERS, ca["graph"], ca["_id"])
    assert up["design"]["rbd_id"] == rid and up["design"]["product"] == "AG-3 drone" and up["follows_design"]

    # 0007's copy deleted on the item stays deleted; the design's deleted takes unedited copies with it.
    db.rbds.delete_one({"_id": ca["_id"]})
    assert built_missions.sync(m, db, OWNERS, set(), [a["top_position_id"]])["made"] == 0
    assert _copy(db, a["top_position_id"]) is None
    c, _ = _build(m, db, top, "0044")
    assert _copy(db, c["top_position_id"]) is not None
    db.rbds.delete_one({"_id": rid})
    got = built_missions.sync(m, db, OWNERS, set())
    assert got["removed"] == 1
    assert _copy(db, c["top_position_id"]) is None and _copy(db, b["top_position_id"]) is not None

    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def test_a_new_set_on_the_design_reaches_items_already_built(m, db):
    top, ids, group, rid = _design(m, db)
    m.retire_group(group)
    a, by = _build(m, db, top, "0007")
    assert m.redundancy_inside(a["top_position_id"])["sets"] == []  # a retired set isn't copied
    m.create_group("Pump and leg", [ids["pump"], ids["leg"]], k=1)
    sets = m.redundancy_inside(a["top_position_id"])["sets"]
    assert len(sets) == 1 and {x["id"] for x in sets[0]["members"]} == {by["Spray pump"], by["Landing leg"]}
