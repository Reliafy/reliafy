"""Redundancy on the tree (Dec 2026, record SYS-J02): look-alike positions are found by one rule
(names that differ only by a trailing number or letter, the same class, or the same part fitted),
"No, both needed" is kept as a set where every one is needed (so nobody is asked again, and the
diagram is drawn as if there were no set), and Add a backup… copies a position beside it and
makes (or grows) its redundancy set in one action, with Undo."""

from backend.maintenance import runtime as maintenance_runtime
import mongomock
import pytest

from backend.maintenance import rbd_derive
from backend.maintenance.bulk_setup import backup_names
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore

ORG = "org-redundancy-tree"


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


# ---- the one look-alike rule -----------------------------------------------------------------

@pytest.mark.parametrize("a,b,alike", [
    ("Controller", "Controller 2", True),   # SYS-J02: a bare name and the same name numbered
    ("Oil-cooler fan", "Oil-cooler fan 2", True),
    ("Pump A", "Pump B", True),
    ("Motor 1", "Motor 2", True),
    ("Pump set 1", "Pump set 2", True),
    ("Motor", "Motor housing", False),
    ("Motor", "Gearbox", False),
    ("Controller", "Controller", False),     # the same name: no unit to tell them apart
])
def test_names_alike(a, b, alike):
    assert rbd_derive.names_alike(a, b) is alike


def test_controller_and_controller_2_are_asked_about_before_building(m):
    top = m.create_position("Drone")["id"]
    for name in ("Controller", "Controller 2", "Oil-cooler fan", "Oil-cooler fan 2", "Frame"):
        m.create_position(name, parent_id=top)
    assert [x["names"] for x in rbd_derive.ask(m, top)] == [["Controller", "Controller 2"],
                                                            ["Oil-cooler fan", "Oil-cooler fan 2"]]


def test_the_same_class_or_the_same_part_looks_alike(m):
    top = m.create_position("Plant")["id"]
    m.create_position("Feed pump", parent_id=top, position_class="Centrifugal pump")
    m.create_position("Return pump", parent_id=top, position_class="centrifugal pump")
    left = m.create_position("Left drive", parent_id=top)["id"]
    right = m.create_position("Rear drive", parent_id=top)["id"]
    part = m.create_part("GB-7", "Gearbox GB-7")["id"]
    for pid in (left, right):
        m.fit(pid, new_item={"name": "Gearbox", "part_id": part})
    m.create_position("Valve", parent_id=top)
    assert sorted(x["names"] for x in rbd_derive.ask(m, top)) == [["Feed pump", "Return pump"],
                                                                  ["Left drive", "Rear drive"]]


# ---- "No, both needed": a set where every one is needed --------------------------------------

def test_every_one_needed_is_an_active_set_of_k_n_never_standby(m):
    top = m.create_position("Skid")["id"]
    a, b = (m.create_position(n, parent_id=top)["id"] for n in ("Controller", "Controller 2"))
    with pytest.raises(Invalid, match="1 to 1"):
        m.create_group("", [a, b], k=2, mode="standby")
    g = m.create_group("", [a, b], k=2)
    assert (g["k"], g["n"], g["name"]) == (2, 2, "Controller / Controller 2")
    assert rbd_derive.ask(m, top) == []  # answered: not asked again
    built = rbd_derive.build(m, top)
    assert built["redundancy"] == [] and not any(n["type"] == "knode" for n in built["graph"]["nodes"])
    assert len([n for n in built["graph"]["nodes"] if n["type"] == "component"]) == 2


def test_a_series_answer_before_building_is_saved_on_the_tree(m):
    top = m.create_position("Skid")["id"]
    a, b = (m.create_position(n, parent_id=top)["id"] for n in ("Controller", "Controller 2"))
    rbd_derive.apply_arrangements(m, top, [{"position_ids": [a, b], "how": "series"}])
    [g] = m.groups_of(a)
    assert (g["mode"], g["k"], g["n"]) == ("active", 2, 2)
    assert rbd_derive.ask(m, top) == []


# ---- Add a backup… -----------------------------------------------------------------------------

def test_backup_names():
    assert backup_names("Controller") == ["Controller 2"]
    assert backup_names("Pump 1") == ["Pump 2"]
    assert backup_names("Fan A") == ["Fan B"]
    assert backup_names("Fan a", count=2) == ["Fan b", "Fan c"]
    assert backup_names("Unit 09") == ["Unit 10"]
    assert backup_names("Pump 1", taken=["pump 2"]) == ["Pump 3"]
    assert backup_names("Controller", count=2) == ["Controller 2", "Controller 3"]


def test_add_a_backup_copies_the_position_and_makes_the_set(m):
    top = m.create_position("Drone")["id"]
    ctl = m.create_position("Controller", parent_id=top, position_class="Flight controller")["id"]
    m.create_position("IMU", parent_id=ctl)
    link = m.link_position_model(ctl, "model", "model-1", name="Controller life")
    looked = m.add_backup(ctl, 2)
    assert looked["dry_run"] and looked["names"] == ["Controller 2"] and looked["copies_inside"]
    assert len(m.s.inn(m.org, top, "PART_OF")) == 1  # nothing made yet
    out = m.add_backup(ctl, 3, mode="standby", dry_run=False)
    assert [p["name"] for p in out["positions"]] == ["Controller 2", "Controller 3"]
    g = out["set"]
    assert (g["mode"], g["standby"], g["k"], g["n"]) == ("standby", "cold", 1, 3)
    copy = out["positions"][0]["id"]
    assert m.position(copy)["position_class"] == "Flight controller"
    assert [c["name"] for c in m.s.inn(m.org, copy, "PART_OF") if c["label"] == "Position"] == ["IMU"]
    [linked] = m.position_models(copy)
    assert (linked["model_id"], linked["name"], linked["in_use"]) == ("model-1", "Controller life", True)
    assert link["id"] != linked["id"]
    # Taken back: the set gone, the copies deleted with what's inside them.
    m.undo_add_backup(**out["undo"])
    assert m.groups_of(ctl) == []
    assert [c["name"] for c in m.s.inn(m.org, top, "PART_OF") if not c.get("retired")] == ["Controller"]


def test_a_backup_of_a_position_in_a_set_joins_that_set(m):
    top = m.create_position("Station")["id"]
    a, b = (m.create_position(n, parent_id=top)["id"] for n in ("Pump 1", "Pump 2"))
    g = m.create_group("Pumps", [a, b], k=1)
    with pytest.raises(Invalid, match="3 to 12"):
        m.add_backup(a, 2)
    out = m.add_backup(a, 3, mode="standby", dry_run=False)  # the set's own mode is kept
    assert out["names"] == ["Pump 3"]
    assert (out["set"]["id"], out["set"]["mode"], out["set"]["k"], out["set"]["n"]) == (g["id"], "active", 1, 3)
    m.undo_add_backup(**out["undo"])
    after = m.group(g["id"])
    assert (after["n"], after["retired"]) == (2, False)


# ---- over REST ---------------------------------------------------------------------------------

@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import config
    from backend import db as db_mod
    from backend.auth import get_current_user
    from backend.main import app

    d = mongomock.MongoClient()["redundancy_tree_rest"]
    monkeypatch.setattr(db_mod, "_db", d)
    monkeypatch.setattr(db_mod, "_simulated", True)
    monkeypatch.setattr(maintenance_runtime, "_store", GraphStore(":memory:", PROJECTORS))
    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", True)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {"a@x.com"})
    app.dependency_overrides[get_current_user] = lambda: {
        "uid": ORG, "email": "a@x.com", "name": "A", "email_verified": True}
    yield TestClient(app)
    app.dependency_overrides.pop(get_current_user, None)


def _ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def test_rest_adds_a_backup_and_undoes_it(client):
    top = _ok(client.post("/api/maintenance/positions", json={"name": "Skid"}))["id"]
    ctl = _ok(client.post("/api/maintenance/positions", json={"name": "Controller", "parent_id": top}))["id"]
    look = _ok(client.post(f"/api/maintenance/positions/{ctl}/backup", json={"total": 2}))
    assert look["names"] == ["Controller 2"] and look["set"] is None
    out = _ok(client.post(f"/api/maintenance/positions/{ctl}/backup", json={"total": 2, "dry_run": False}))
    assert (out["set"]["k"], out["set"]["n"]) == (1, 2)
    tree = _ok(client.get("/api/maintenance/tree"))
    assert {r["name"]: r.get("redundancy", {}).get("n") for r in tree["positions"]} == {
        "Skid": None, "Controller": 2, "Controller 2": 2}
    _ok(client.post("/api/maintenance/setup/backup/undo", json=out["undo"]))
    tree = _ok(client.get("/api/maintenance/tree"))
    assert sorted(r["name"] for r in tree["positions"]) == ["Controller", "Skid"]


def test_an_answered_all_needed_pair_isnt_warned_about_in_series(m):
    from backend.services.rbd_analysis import series_redundancy_warnings
    from backend.services.rbd_graph import normalize_graph

    top = m.create_position("Skid")["id"]
    a, b = (m.create_position(n, parent_id=top)["id"] for n in ("Controller", "Controller 2"))
    unanswered = normalize_graph(rbd_derive.build(m, top)["graph"])
    assert any("Controller" in w for w in series_redundancy_warnings(unanswered))
    m.create_group("", [a, b], k=2)
    answered = normalize_graph(rbd_derive.build(m, top)["graph"])
    assert series_redundancy_warnings(answered) == []
