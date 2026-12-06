"""Deleting a branch of the tree (retire with cascade) never refuses, takes
everything below it, keeps the history, and comes back as a unit (restore with
cascade). A rebuilt graph is the same as the live one at every step."""

import pytest

from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore

ORG = "user-tree-delete"


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


def _same_after_rebuild(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _plant(m):
    """Propulsion › Motor 1 › Bearing, Propulsion › Motor 2; an item fitted to Motor 1
    (carrying a position of its own), a task, an open work order, a package, RCM."""
    site = m.create_location("Site")["id"]
    hall = m.create_location("Hall", parent_id=site)["id"]
    top = m.create_position("Airframe")["id"]
    prop = m.create_position("Propulsion", parent_id=top, location_id=hall)["id"]
    m1 = m.create_position("Motor 1", parent_id=prop)["id"]
    m2 = m.create_position("Motor 2", parent_id=prop)["id"]
    brg = m.create_position("Bearing", parent_id=m1)["id"]
    m.fit(m1, new_item={"name": "Motor SN1"})
    item = m.current_fitment(m1)
    item_id = m.s.inn(m.org, item["id"], "IN")[0]["id"]
    m.create_position("Brush slot", parent_id=item_id)
    task = m.create_task(m1, "Grease", 3, "months")["id"]
    wo = m.open_work_order(m2, "Noisy")["id"]
    pkg = m.create_package("Weekly", position_id=prop)["id"]
    m.add_failure_mode(brg, "Bearing wears")
    # A functional failure on Motor 1 explains one on the Airframe (above what goes).
    fn_top = m.add_function(top, "Fly")["id"]
    ff_top = m.add_functional_failure(fn_top, "Can't fly")["id"]
    fn_m1 = m.add_function(m1, "Turn the prop")["id"]
    ff_m1 = m.add_functional_failure(fn_m1, "Doesn't turn")["id"]
    m.link_cause(ff_top, ff_m1)
    return dict(site=site, hall=hall, top=top, prop=prop, m1=m1, m2=m2, brg=brg, item=item_id, task=task,
                wo=wo, pkg=pkg, ff_top=ff_top, ff_m1=ff_m1)


def test_the_preview_counts_what_goes_and_writes_nothing(m):
    p = _plant(m)
    events = m.s.event_count(m.org)
    out = m.retire_position(p["prop"], cascade=True, dry_run=True)
    assert m.s.event_count(m.org) == events
    assert out["dry_run"] is True and out["name"] == "Propulsion"
    assert (out["positions"], out["positions_inside"]) == (4, 3)
    assert out["items_unfitted"] == 1 and out["positions_on_unfitted_items"] == 1
    assert out["tasks"] == 1 and out["open_work_orders"] == 1 and out["work_packages"] == 1
    assert out["functions"] == 1 and out["failure_modes"] == 1 and out["links"] == 1
    assert out["summary"] == ("Delete Propulsion and everything inside it? 3 positions, 1 fitted item kept, "
                              "unfitted, 1 task, 1 open work order (cancelled). Its history stays in the log.")
    # A leaf with nothing on it says so plainly.
    assert m.retire_position(p["brg"], cascade=True, dry_run=True)["summary"] == (
        "Delete Bearing? Its history stays in the log.")


def test_a_position_delete_never_refuses_and_takes_everything_below(m):
    p = _plant(m)
    out = m.retire_position(p["prop"], "scrapped", cascade=True)
    assert out["deleted"] == out["retired"] == p["prop"] and out["deletion_id"]
    assert set(out["also_retired"]) == {p["m1"], p["m2"], p["brg"]}
    assert all(m.position(x)["retired"] for x in (p["prop"], p["m1"], p["m2"], p["brg"]))
    assert not m.position(p["top"])["retired"]
    # The item is kept, unfitted, with its own position still on it.
    assert m.current_fitment(p["m1"]) is None and not m.item(p["item"])["retired"]
    assert out["items_unfitted"] == [p["item"]]
    assert [c["name"] for c in m._live_children(p["item"], "Position")] == ["Brush slot"]
    wo = m.work_order(p["wo"])
    assert wo["status"] == "cancelled" and wo["cancel_reason"] == "scrapped"
    assert m.s.node(m.org, p["task"])["retired"] and m.s.node(m.org, p["pkg"])["retired"]
    assert m.s.out(m.org, p["ff_top"], "RESULTS_FROM") == []
    _same_after_rebuild(m)
    with pytest.raises(Invalid, match="already deleted"):
        m.retire_position(p["prop"], cascade=True)


def test_undo_brings_the_whole_branch_back_as_it_was(m):
    p = _plant(m)
    fit_before = m.current_fitment(p["m1"])
    m.retire_position(p["prop"], cascade=True)
    back = m.restore_position(p["prop"], cascade=True)
    assert back["positions_restored"] == 4 and back["items_refitted"] == 1 and back["tasks_restored"] == 1
    assert back["work_orders_reopened"] == 1 and back["work_packages_restored"] == 1
    assert back["links_restored"] == 1 and back["skipped"] == []
    assert not any(m.position(x)["retired"] for x in (p["prop"], p["m1"], p["m2"], p["brg"]))
    again = m.current_fitment(p["m1"])
    assert again["id"] == fit_before["id"] and again["to"] is None and again["from"] == fit_before["from"]
    assert m.work_order(p["wo"])["status"] == "open"
    assert not m.s.node(m.org, p["task"])["retired"] and not m.s.node(m.org, p["pkg"])["retired"]
    assert [c["id"] for c in m.s.out(m.org, p["ff_top"], "RESULTS_FROM")] == [p["ff_m1"]]
    _same_after_rebuild(m)
    with pytest.raises(Invalid, match="Nothing deleted there"):
        m.restore_position(p["prop"], cascade=True)
    # Deleted again, the latest delete is the one undone.
    m.retire_position(p["prop"], cascade=True)
    assert m.restore_position(p["prop"], cascade=True)["positions_restored"] == 4
    _same_after_rebuild(m)


def test_undo_skips_what_changed_since(m):
    p = _plant(m)
    m.retire_position(p["prop"], cascade=True)
    spare = m.create_position("Spare bay")["id"]
    m.fit(spare, item_id=p["item"])
    back = m.restore_position(p["prop"], cascade=True)
    assert back["items_refitted"] == 0 and "Motor SN1 wasn't refitted" in back["skipped"][0]
    assert m.current_fitment(spare) is not None and m.current_fitment(p["m1"]) is None
    _same_after_rebuild(m)


def test_a_location_delete_takes_the_places_inside_and_the_positions_there(m):
    p = _plant(m)
    store = m.create_location("Store", parent_id=p["hall"])["id"]
    loose = m.create_item("Spare motor")["id"]
    m.place_item(loose, store)
    part = m.create_part("B-1", "Bearing")["id"]
    m.adjust_stock(part, store, 2)
    round_ = m.create_task(None, "Hall round", 1, "months", location_id=p["hall"])["id"]
    preview = m.retire_location(p["site"], cascade=True, dry_run=True)
    assert preview["locations"] == 3 and preview["locations_inside"] == 2 and preview["positions"] == 4
    assert preview["items_placed"] == 1 and preview["stock_lines"] == 1 and preview["tasks"] == 2
    out = m.retire_location(p["site"], cascade=True)
    assert set(out["also_retired"]) == {p["hall"], store} and out["items_unplaced"] == [loose]
    assert m.locations() == [] and m.position(p["prop"])["retired"] and m.position(p["brg"])["retired"]
    assert not m.position(p["top"])["retired"] and m.s.node(m.org, round_)["retired"]
    # The spare stored there is kept, with no place now.
    assert not m.item(loose)["retired"] and m._placement_now(loose) is None
    _same_after_rebuild(m)
    back = m.restore_location(p["site"], cascade=True)
    assert back["locations_restored"] == 3 and back["positions_restored"] == 4 and back["items_refitted"] == 1
    assert back["items_replaced"] == 1 and m._placement_now(loose)[1]["id"] == store
    assert not m.position(p["prop"])["retired"] and not m.s.node(m.org, round_)["retired"]
    _same_after_rebuild(m)


def test_a_delete_never_retires_an_item(m):
    """Derryn: "The 'delete' shouldn't delete items... they just become loose again." Every
    item fitted anywhere in the branch is kept, alive and unfitted; Undo refits them."""
    p = _plant(m)
    m.fit(p["brg"], new_item={"name": "Bearing SN7"})
    m.fit(p["m2"], new_item={"name": "Motor SN2"})
    items = [i["id"] for i in m.s.nodes(m.org, "Item")]
    assert len(items) == 3
    m.retire_location(p["site"], cascade=True)
    for iid in items:
        assert not m.item(iid)["retired"] and m._current_fitment_of_item(iid) is None
    assert {i["id"] for i in m.items()} >= set(items)  # still listed in Items
    back = m.restore_location(p["site"], cascade=True)
    assert back["items_refitted"] == 3
    assert all(m._current_fitment_of_item(iid) for iid in items)
    with pytest.raises(Invalid, match="position or a location"):
        m.delete_tree("item", items[0])
    _same_after_rebuild(m)


def test_plain_retire_and_restore_keep_their_rules(m):
    p = _plant(m)
    with pytest.raises(Invalid, match="Positions inside it are still in use"):
        m.retire_position(p["prop"])
    with pytest.raises(Invalid, match="open work orders"):
        m.retire_position(p["m2"])
    with pytest.raises(Invalid, match="Locations inside it are still in use"):
        m.retire_location(p["site"])
    with pytest.raises(Invalid, match="is fitted to"):
        m.retire_item(p["item"])


def test_delete_and_undo_over_rest(env_client):
    client, prop, motor = env_client
    preview = client.post(f"/api/maintenance/positions/{prop}/retire", json={"cascade": True, "dry_run": True})
    assert preview.status_code == 200 and preview.json()["positions_inside"] == 1
    done = client.post(f"/api/maintenance/positions/{prop}/retire", json={"cascade": True})
    assert done.status_code == 200 and done.json()["positions"] == 2
    back = client.post(f"/api/maintenance/positions/{prop}/restore", json={"cascade": True})
    assert back.status_code == 200 and back.json()["positions_restored"] == 2


@pytest.fixture()
def env_client(monkeypatch):
    import mongomock
    from fastapi.testclient import TestClient

    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app
    from backend.routers import maintenance as router

    monkeypatch.setattr(db, "_db", mongomock.MongoClient()["reliafy_test"])
    monkeypatch.setattr(db, "_simulated", True)
    monkeypatch.setattr(router, "_store", GraphStore(":memory:", PROJECTORS))
    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", True)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {"a@x.com"})
    app.dependency_overrides[get_current_user] = lambda: {
        "uid": ORG, "email": "a@x.com", "name": "A", "email_verified": True}
    client = TestClient(app)
    prop = client.post("/api/maintenance/positions", json={"name": "Propulsion"}).json()["id"]
    motor = client.post("/api/maintenance/positions", json={"name": "Motor", "parent_id": prop}).json()["id"]
    yield client, prop, motor
    app.dependency_overrides.pop(get_current_user, None)


def test_deleting_a_position_unfits_its_items_over_rest(env_client):
    """Persona MNE-MIS-01: a location with a motor position (two bearings inside), every empty position
    fitted at once, a counter with readings; then the motor position deleted. Its items must be unfitted
    (item.removed, through the log), each item's page must say "Not fitted", and each item must delete;
    the location must have no positions left. A rebuilt graph matches the live one."""
    from backend.routers import maintenance as router

    client = env_client[0]
    loc = client.post("/api/maintenance/locations", json={"name": "Mill"}).json()["id"]
    motor = client.post("/api/maintenance/positions", json={"name": "Mill motor", "location_id": loc}).json()["id"]
    for name in ("DE bearing", "NDE bearing"):
        assert client.post("/api/maintenance/positions", json={"name": name, "parent_id": motor}).status_code == 200
    fitted = client.post("/api/maintenance/setup/fit-every-empty",
                         json={"root_id": motor, "on": "2025-12-06", "dry_run": False})
    assert fitted.status_code == 200, fitted.text
    items = [f["item_id"] for f in fitted.json()["fitments"]]
    assert len(items) == 3  # the motor and both bearings
    point = client.post(f"/api/maintenance/positions/{motor}/points",
                        json={"name": "Hour meter", "kind": "counter", "unit": "hours"}).json()["id"]
    for body in ({"value": 6000}, {"value": 0, "on": "2025-12-06"}):
        assert client.post(f"/api/maintenance/points/{point}/readings", json=body).status_code == 200

    preview = client.post(f"/api/maintenance/positions/{motor}/retire", json={"cascade": True, "dry_run": True})
    assert preview.json()["items_unfitted"] == 3
    done = client.post(f"/api/maintenance/positions/{motor}/retire", json={"cascade": True})
    assert done.status_code == 200, done.text
    assert sorted(done.json()["items_unfitted"]) == sorted(items)
    for item in items:
        page = client.get(f"/api/maintenance/items/{item}").json()
        assert page["fitted_to"] is None
        gone = client.post(f"/api/maintenance/items/{item}/delete", json={"dry_run": False})
        assert gone.status_code == 200, gone.text
    loc_preview = client.post(f"/api/maintenance/locations/{loc}/retire", json={"cascade": True, "dry_run": True})
    assert loc_preview.status_code == 200 and loc_preview.json()["positions"] == 0
    store = router._store
    before = store.snapshot()
    store.rebuild()
    assert store.snapshot() == before


def test_an_item_left_fitted_to_a_deleted_position_can_be_deleted(m):
    """Persona MNE-MIS-01: items still showed as fitted to a deleted position and refused deletion ("Take it
    out first"). Such leftovers (a log written before deletes unfitted, here a position.retired straight
    into the log) must delete: the delete ends the fitment through the log (item.removed), then retires
    the item. A rebuilt graph matches the live one."""
    pos = m.create_position("Mill motor")["id"]
    m.fit(pos, new_item={"name": "Motor SN1"}, on="2025-12-06")
    fit = m.current_fitment(pos)
    item = m.s.inn(m.org, fit["id"], "IN")[0]["id"]
    m._emit("position.retired", {"id": pos, "on": m.today(), "reason": ""})  # the leftover state
    assert m.item(item)["fitted_to"]["id"] == pos
    plan = m.delete_item(item)
    assert plan["unfitted_from"] == {"id": pos, "name": "Mill motor"}
    m.delete_item(item, dry_run=False)
    page = m.item(item)
    assert page["retired"] and page["fitted_to"] is None
    assert m.s.node(m.org, fit["id"])["to"] == m.today()
    _same_after_rebuild(m)


def test_an_item_fitted_to_a_live_position_still_refuses(m):
    pos = m.create_position("Mill motor")["id"]
    m.fit(pos, new_item={"name": "Motor SN1"}, on="2025-12-06")
    item = m.s.inn(m.org, m.current_fitment(pos)["id"], "IN")[0]["id"]
    with pytest.raises(Invalid, match="Take it out first"):
        m.delete_item(item)


def test_a_deleted_product_s_missions_leave_the_rbd_list_and_come_back_with_an_undo(m):
    """SYS-RED-01: deleting a product left its mission's RBD in the RBD list, and the delete didn't
    mention it. The preview names the missions on it or inside it; once deleted their RBDs drop out
    of the list (the delete can be undone, so they're kept), and an undo brings them back."""
    import mongomock

    from backend.maintenance import rbd_tree_plan as tp
    from backend.routers import rbds as rbds_router

    db = mongomock.MongoClient().db
    skid = m.create_position("CB-2 air skid")["id"]
    dryer = m.create_position("Dryer", parent_id=skid)["id"]
    other = m.create_position("Elsewhere")["id"]
    db.rbds.insert_many([
        {"_id": "r1", "owner_id": ORG, "name": "CB-2 — 2000 h", "graph": {"mission_of": {"position_id": skid},
                                                                       "mission_name": "2000 h mission"}},
        {"_id": "r2", "owner_id": ORG, "name": "Dryer — warm-up", "graph": {"mission_of": {"position_id": dryer},
                                                                         "mission_name": "Warm-up"}},
        {"_id": "r3", "owner_id": ORG, "name": "Other", "graph": {"mission_of": {"position_id": other},
                                                                "mission_name": "Other"}},
    ])
    assert [x["name"] for x in tp.missions_holding(m, db, [ORG], set(), skid)] == ["2000 h mission", "Warm-up"]

    def node(pid):
        return m.s.node(m.org, pid, "Position")

    graphs = {d["_id"]: d["graph"] for d in db.rbds.find()}
    assert not any(rbds_router._mission_of_retired(g, node) for g in graphs.values())
    m.retire_position(skid, cascade=True)
    assert [k for k, g in graphs.items() if rbds_router._mission_of_retired(g, node)] == ["r1", "r2"]
    m.restore_position(skid, cascade=True)
    assert not any(rbds_router._mission_of_retired(g, node) for g in graphs.values())
