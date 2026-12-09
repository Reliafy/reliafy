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


def test_a_delete_retires_the_items_fitted_there(m):
    """Derryn, 7 Dec 2026: deleting a position retires the item fitted there (it used to be kept,
    loose). Every item fitted anywhere in the branch is taken out and retired, except one that can't
    be retired on its own (Motor SN1 carries a position in use, Motor SN2 has an open work order on
    it): those are kept, unfitted. Undo restores the retired ones and refits all of them."""
    p = _plant(m)
    m.fit(p["brg"], new_item={"name": "Bearing SN7"})
    m.fit(p["m2"], new_item={"name": "Motor SN2"})
    sn2 = m.s.inn(m.org, m.current_fitment(p["m2"])["id"], "IN")[0]["id"]
    m.open_work_order(None, "Check the windings", item_id=sn2)
    brg = m.s.inn(m.org, m.current_fitment(p["brg"])["id"], "IN")[0]["id"]
    items = [i["id"] for i in m.s.nodes(m.org, "Item")]
    assert len(items) == 3
    preview = m.retire_location(p["site"], cascade=True, dry_run=True)
    assert preview["items_retired"] == 1 and preview["items_unfitted"] == 2
    assert preview["retired_items"] == [{"id": brg, "name": "Bearing SN7"}]
    assert "Also retires 1 fitted item: Bearing SN7." in preview["summary"]
    out = m.retire_location(p["site"], cascade=True)
    assert out["items_retired"] == [brg] and sorted(out["items_unfitted"]) == sorted([p["item"], sn2])
    assert "Also retired 1 fitted item" in out["summary"]
    for iid in items:
        assert m._current_fitment_of_item(iid) is None
        assert m.item(iid)["retired"] is (iid == brg)
    back = m.restore_location(p["site"], cascade=True)
    assert back["items_restored"] == 1 and back["items_refitted"] == 3
    assert not any(m.item(iid)["retired"] for iid in items)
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


def test_deleting_a_position_retires_its_items_over_rest(env_client):
    """Persona MNE-MIS-01: a location with a motor position (two bearings inside), every empty position
    fitted at once, a counter with readings; then the motor position deleted. Its items must be taken out
    (item.removed, through the log) and retired (Derryn, 7 Dec 2026), each item's page must say "Not
    fitted"; the location must have no positions left. A rebuilt graph matches the live one."""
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
    assert preview.json()["items_retired"] == 3 and preview.json()["items_unfitted"] == 0
    done = client.post(f"/api/maintenance/positions/{motor}/retire", json={"cascade": True})
    assert done.status_code == 200, done.text
    # Since 7 Dec 2026 the delete retires them (it used to leave them loose, to be deleted by hand).
    assert sorted(done.json()["items_retired"]) == sorted(items)
    for item in items:
        page = client.get(f"/api/maintenance/items/{item}").json()
        assert page["fitted_to"] is None and page["retired"]
        again = client.post(f"/api/maintenance/items/{item}/delete", json={"dry_run": True})
        assert again.status_code == 422 and "already deleted" in again.text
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


def test_deleting_a_parent_retires_the_items_fitted_in_it_and_undo_refits_them_over_rest(env_client):
    """Derryn, 7 Dec 2026: a position with a fitted item, and a child position with a fitted item;
    deleting the parent retires both items (taken out through the log first, fitments and age kept);
    a spare elsewhere is untouched. Undo brings both back, active and fitted where they were."""
    from backend.routers import maintenance as router

    client = env_client[0]
    pump = client.post("/api/maintenance/positions", json={"name": "Pump P-101"}).json()["id"]
    motor = client.post("/api/maintenance/positions", json={"name": "Motor", "parent_id": pump}).json()["id"]
    elsewhere = client.post("/api/maintenance/positions", json={"name": "Pump P-102"}).json()["id"]
    item = {name: client.post("/api/maintenance/items", json={"name": name}).json()["id"]
            for name in ("Pump P-101-A", "Motor M-7", "Spare motor", "Pump P-102-A")}
    for pos, name in ((pump, "Pump P-101-A"), (motor, "Motor M-7"), (elsewhere, "Pump P-102-A")):
        r = client.post(f"/api/maintenance/positions/{pos}/fit", json={"item_id": item[name], "on": "2025-01-10"})
        assert r.status_code == 200, r.text
    before = {k: client.get(f"/api/maintenance/items/{v}").json() for k, v in item.items()}

    preview = client.post(f"/api/maintenance/positions/{pump}/retire", json={"cascade": True, "dry_run": True})
    assert preview.status_code == 200, preview.text
    assert preview.json()["items_retired"] == 2
    assert sorted(i["name"] for i in preview.json()["retired_items"]) == ["Motor M-7", "Pump P-101-A"]
    assert "Also retires 2 fitted items" in preview.json()["summary"]
    done = client.post(f"/api/maintenance/positions/{pump}/retire", json={"cascade": True})
    assert done.status_code == 200, done.text
    assert sorted(done.json()["items_retired"]) == sorted([item["Pump P-101-A"], item["Motor M-7"]])
    # Through the log: taken out, then retired (retiring an item refuses while it's fitted).
    assert len(router._store.events(ORG, 1000, type="item.removed")) == 2
    assert len(router._store.events(ORG, 1000, type="item.retired")) == 2
    for name in ("Pump P-101-A", "Motor M-7"):
        page = client.get(f"/api/maintenance/items/{item[name]}").json()
        assert page["retired"] is True and page["fitted_to"] is None
        assert len(page["history"]) == len(before[name]["history"]) == 1  # the fitment kept, now ended
        assert page["history"][0]["from"] == before[name]["history"][0]["from"]
    for name in ("Spare motor", "Pump P-102-A"):  # not fitted there: untouched
        page = client.get(f"/api/maintenance/items/{item[name]}").json()
        assert page["retired"] is False and page["fitted_to"] == before[name]["fitted_to"]

    back = client.post(f"/api/maintenance/positions/{pump}/restore", json={"cascade": True})
    assert back.status_code == 200, back.text
    assert back.json()["items_restored"] == 2 and back.json()["items_refitted"] == 2
    for name, pos in (("Pump P-101-A", pump), ("Motor M-7", motor)):
        page = client.get(f"/api/maintenance/items/{item[name]}").json()
        assert page["retired"] is False and page["fitted_to"]["id"] == pos
    store = router._store
    snap = store.snapshot()
    store.rebuild()
    assert store.snapshot() == snap


def test_a_location_delete_retires_an_item_kept_there_with_its_fitted_items(m):
    """Deleting a location retires what the Explorer shows under it: a truck kept at the depot carries
    an engine position with an engine fitted. The engine position goes, the engine is taken out and
    retired, then the truck retires. A plain spare there only loses its place; a spare kept elsewhere
    and an assembly with an open work order are kept. Undo brings it all back as it was."""
    depot = m.create_location("Depot")["id"]
    yard = m.create_location("Yard")["id"]
    truck = m.create_item("Truck 7")["id"]
    m.place_item(truck, depot)
    engine = m.create_position("Engine", parent_id=truck)["id"]
    m.fit(engine, new_item={"name": "Engine SN3"})
    sn3 = m.s.inn(m.org, m.current_fitment(engine)["id"], "IN")[0]["id"]
    grease = m.create_task(None, "Grease the fifth wheel", 1, "months", item_id=truck)["id"]
    spare = m.create_item("Spare tyre")["id"]
    m.place_item(spare, depot)
    elsewhere = m.create_item("Spare pump")["id"]
    m.place_item(elsewhere, yard)
    ute = m.create_item("Ute 2")["id"]
    m.place_item(ute, depot)
    m.create_position("Alternator", parent_id=ute)
    m.open_work_order(None, "Rego check", item_id=ute)

    preview = m.retire_location(depot, cascade=True, dry_run=True)
    assert preview["positions"] == 1 and preview["items_retired"] == 2 and preview["assemblies_retired"] == 1
    assert preview["items_placed"] == 2  # the spare tyre and the ute (open work order) lose their place
    assert {x["name"] for x in preview["retired_items"]} == {"Engine SN3", "Truck 7"}
    assert "Also retires 2 items: Engine SN3, Truck 7." in preview["summary"]
    assert "2 stored items kept, with no place" in preview["summary"]
    out = m.retire_location(depot, cascade=True)
    assert sorted(out["items_retired"]) == sorted([sn3, truck]) and sorted(out["items_unplaced"]) == sorted([spare, ute])
    assert m.position(engine)["retired"] and m.item(truck)["retired"] and m.item(sn3)["retired"]
    assert m._current_fitment_of_item(sn3) is None and m.s.node(m.org, grease)["retired"]
    assert not m.item(spare)["retired"] and m._placement_now(spare) is None
    assert not m.item(ute)["retired"] and not m.item(elsewhere)["retired"]
    assert m._placement_now(elsewhere)[1]["id"] == yard
    _same_after_rebuild(m)

    back = m.restore_location(depot, cascade=True)
    assert back["items_restored"] == 2 and back["items_refitted"] == 1 and back["positions_restored"] == 1
    assert not m.item(truck)["retired"] and not m.item(sn3)["retired"] and not m.position(engine)["retired"]
    assert m.s.inn(m.org, m.current_fitment(engine)["id"], "IN")[0]["id"] == sn3
    assert m._placement_now(truck)[1]["id"] == depot and m._placement_now(spare)[1]["id"] == depot
    assert not m.s.node(m.org, grease)["retired"]
    _same_after_rebuild(m)


def test_deleting_a_location_retires_its_items_over_rest(env_client):
    """The same over REST: a location with a position fitted (an item carrying positions of its own kept
    unfitted, as for a position delete) and a truck kept there; the dry run names what retires, and
    restore with cascade undoes it."""
    client = env_client[0]
    loc = client.post("/api/maintenance/locations", json={"name": "Plant room"}).json()["id"]
    pump = client.post("/api/maintenance/positions", json={"name": "Pump", "location_id": loc}).json()["id"]
    fitted = client.post("/api/maintenance/setup/fit-every-empty",
                         json={"root_id": pump, "on": "2025-12-06", "dry_run": False})
    assert fitted.status_code == 200, fitted.text
    pump_item = fitted.json()["fitments"][0]["item_id"]
    preview = client.post(f"/api/maintenance/locations/{loc}/retire", json={"cascade": True, "dry_run": True})
    assert preview.status_code == 200 and preview.json()["items_retired"] == 1
    assert preview.json()["retired_items"] == [{"id": pump_item, "name": preview.json()["retired_items"][0]["name"]}]
    done = client.post(f"/api/maintenance/locations/{loc}/retire", json={"cascade": True})
    assert done.status_code == 200 and done.json()["items_retired"] == [pump_item]
    assert client.get(f"/api/maintenance/items/{pump_item}").json()["retired"]
    back = client.post(f"/api/maintenance/locations/{loc}/restore", json={"cascade": True})
    assert back.status_code == 200 and back.json()["items_restored"] == 1 and back.json()["items_refitted"] == 1
    page = client.get(f"/api/maintenance/items/{pump_item}").json()
    assert not page["retired"] and page["fitted_to"]["id"] == pump
