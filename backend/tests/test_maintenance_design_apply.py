"""Design changes reaching built items (design_apply.py): life models follow the design until
edited on the item; positions and tasks go through Apply (a dry run first, then the changes
ticked), which sets the item's revision; a position with history is never removed; an Apply
undoes until something is recorded on a position it added; a copy edited on the item can follow
the design again. A rebuilt graph matches the live one at every step."""

from backend.maintenance import runtime as maintenance_runtime
import pytest

from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore

ORG = "user-design-apply"


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


def _same_after_rebuild(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _pump(m):
    """P-200 pump rev B: Drive end (a lubricate task), Seal system › Mechanical seal, Cooling jacket;
    two items built from it."""
    root = m.create_product("P-200 pump", part_number="P-200", rev="B")["id"]
    drive = m.create_position("Drive end", parent_id=root)["id"]
    seal = m.create_position("Seal system", parent_id=root)["id"]
    m.create_position("Mechanical seal", parent_id=seal)
    jacket = m.create_position("Cooling jacket", parent_id=seal)["id"]
    lube = m.create_task(drive, "Lubricate bearing", 3, unit="months")["id"]
    tops = [m.build_item(root, sn, dry_run=False, on="2026-01-05")["top_position_id"] for sn in ("SN-1041", "SN-1042")]
    return {"root": root, "drive": drive, "seal": seal, "jacket": jacket, "lube": lube, "tops": tops}


def _twin(m, design_pid, top):
    return m._unit_map(top)[design_pid]


def _task_on(m, pid, name):
    return next(t for t in m.s.inn(m.org, pid, "ON") if t["label"] == "Task" and t["name"] == name)


def test_built_tasks_know_their_design_task(m):
    p = _pump(m)
    copy = _task_on(m, _twin(m, p["drive"], p["tops"][0]), "Lubricate bearing")
    assert copy["from_design"]["task_id"] == p["lube"]
    assert m.design_changes(p["root"])["changes"] == []


def test_a_model_linked_on_the_design_follows_until_edited_on_the_item(m):
    p = _pump(m)
    link = m.link_position_model(p["seal"], "model", "weib-seal", name="Weibull (seal)")
    copies = [m.position_models(_twin(m, p["seal"], t)) for t in p["tops"]]
    assert all(len(c) == 1 and c[0]["role"] == "design" and c[0]["follows_design"] for c in copies)
    # Relinked on SN-1041: its own from then on; the design's relink reaches SN-1042 only.
    own = copies[0][0]["id"]
    m.relink_position_model(own, "weib-mine", "Weibull (ours)")
    m.relink_position_model(link["id"], "weib-seal-2", "Weibull (seal) v2")
    assert m.model_link(own)["model_id"] == "weib-mine" and not m.model_link(own)["follows_design"]
    assert m.position_models(_twin(m, p["seal"], p["tops"][1]))[0]["model_id"] == "weib-seal-2"
    skipped = m.design_changes(p["root"])["skipped"]
    assert [(s["serial"], s["reason"]) for s in skipped] == [("SN-1041", "Edited on the item")]
    # Follow the design again: shown side by side, then reset.
    preview = m.follow_design("model", own)
    assert preview["mine"]["model_id"] == "weib-mine" and preview["design"]["model_id"] == "weib-seal-2"
    m.follow_design("model", own, dry_run=False)
    assert m.model_link(own)["model_id"] == "weib-seal-2" and m.model_link(own)["follows_design"]
    # Taken off on the design: gone from every copy that follows it.
    m.unlink_position_model(link["id"])
    assert all(m.position_models(_twin(m, p["seal"], t)) == [] for t in p["tops"])
    _same_after_rebuild(m)


def test_apply_dry_run_then_apply_sets_the_revision_and_undoes(m):
    p = _pump(m)
    sensor = m.create_position("Vibration sensor", parent_id=p["drive"])["id"]
    m.create_task(sensor, "Check sensor", 1, unit="months")
    m.update_task(p["lube"], interval=6)
    m.create_task(p["seal"], "Flush seal", 12, unit="months")
    m.new_revision(p["root"], "C", note="Sensor added")
    changes = m.design_changes(p["root"])
    kinds = sorted(c["kind"] for c in changes["changes"])
    assert kinds == ["position_added", "task_added", "task_changed"]
    assert all(c["items"] == 2 for c in changes["changes"])
    lube = next(c for c in changes["changes"] if c["kind"] == "task_changed")
    assert lube["detail"] == "every 3 months → 6 months"
    assert [it["behind"] for it in changes["items"]] == [3, 3]
    assert [r["rev"] for r in changes["revisions"]] == ["C", "B"]

    before = m.s.snapshot()
    dry = m.apply_design(p["root"])
    assert dry["dry_run"] and dry["rev"] == "C" and m.s.snapshot() == before
    assert dry["counts"] | {} == dry["counts"] and dry["counts"]["items"] == 2
    assert dry["counts"]["positions_added"] == 2 and dry["counts"]["tasks_changed"] == 2

    out = m.apply_design(p["root"], dry_run=False)
    assert out["message"] == "Applied to 2 items; they're on revision C."
    for top in p["tops"]:
        unit = m._unit_map(top)
        assert sensor in unit and _task_on(m, unit[sensor], "Check sensor")["from_design"]["task_id"]
        assert _task_on(m, unit[p["drive"]], "Lubricate bearing")["interval"] == 6
        assert m.s.node(m.org, top)["design_rev"] == "C"
    after = m.design_changes(p["root"])
    assert after["changes"] == [] and [it["rev"] for it in after["items"]] == ["C", "C"]
    events = [e for e in m.s.log.since(0) if e["org"] == ORG and (e["payload"] or {}).get("apply_id") == out["apply_id"]]
    assert len(events) > 5 and events[-1]["type"] == "design.applied"
    assert after["applies"][0]["can_undo"]
    _same_after_rebuild(m)

    back = m.undo_apply(out["apply_id"])
    assert back["undone"] and back["skipped"] == []
    for top in p["tops"]:
        assert sensor not in m._unit_map(top)
        assert _task_on(m, _twin(m, p["drive"], top), "Lubricate bearing")["interval"] == 3
        assert m.s.node(m.org, top)["design_rev"] == "B"
    assert len(m.design_changes(p["root"])["changes"]) == 3
    with pytest.raises(Invalid, match="undone already"):
        m.undo_apply(out["apply_id"])
    _same_after_rebuild(m)


def test_an_edited_task_is_skipped_and_can_follow_again(m):
    p = _pump(m)
    mine = _task_on(m, _twin(m, p["drive"], p["tops"][0]), "Lubricate bearing")["id"]
    m.update_task(mine, interval=2)
    m.update_task(p["lube"], interval=6)
    dry = m.apply_design(p["root"])
    first = next(r for r in dry["items"] if r["serial"] == "SN-1041")
    assert first["changes"] == [] and first["skipped"][0]["reason"] == "Edited on the item"
    assert first["skipped"][0]["copy"] == {"kind": "task", "id": mine}
    m.apply_design(p["root"], dry_run=False)
    assert m.s.node(m.org, mine)["interval"] == 2
    # Both items take the revision; SN-1041 is one change behind.
    rows = {r["serial"]: r for r in m.design_changes(p["root"])["items"]}
    assert rows["SN-1041"]["behind"] == 1 and rows["SN-1042"]["behind"] == 0
    m.follow_design("task", mine, dry_run=False)
    assert m.s.node(m.org, mine)["interval"] == 6
    assert all(r["behind"] == 0 for r in m.design_changes(p["root"])["items"])
    _same_after_rebuild(m)


def test_a_retired_design_position_is_removed_only_when_empty_and_ticked(m):
    p = _pump(m)
    jacket_1 = _twin(m, p["jacket"], p["tops"][0])
    m.fit(jacket_1, new_item={"name": "Jacket J1"})
    m.retire_position(p["jacket"])
    changes = m.design_changes(p["root"])
    removal = next(c for c in changes["changes"] if c["kind"] == "position_removed")
    assert removal["items"] == 1 and removal["default"] is False
    assert changes["not_offered"][0]["reasons"] == [{"serial": "SN-1041", "reason": "Has 1 fitment"}]
    # Not ticked: nothing removed (and nothing else applies).
    with pytest.raises(Invalid, match="Nothing to apply"):
        m.apply_design(p["root"], dry_run=False)
    out = m.apply_design(p["root"], changes=[removal["key"]], dry_run=False)
    assert out["counts"]["positions_retired"] == 1 and out["counts"]["not_offered"] == 1
    assert m.position(_twin(m, p["seal"], p["tops"][1]))  # the item is still there
    assert not m.s.node(m.org, jacket_1).get("retired")
    jacket_2 = [x for x in m._tree_positions(p["tops"][1]) if x.get("design_position_id") == p["jacket"]][0]
    assert jacket_2["retired"]
    m.undo_apply(out["apply_id"])
    assert not m.s.node(m.org, jacket_2["id"]).get("retired")
    _same_after_rebuild(m)


def test_undo_is_refused_once_something_is_recorded_on_an_added_position(m):
    p = _pump(m)
    sensor = m.create_position("Vibration sensor", parent_id=p["drive"])["id"]
    out = m.apply_design(p["root"], items=[p["tops"][0]], rev="C", dry_run=False)
    assert m.s.node(m.org, p["tops"][1])["design_rev"] == "B"
    added = _twin(m, sensor, p["tops"][0])
    m.fit(added, new_item={"name": "Sensor S1"})
    assert m.design_changes(p["root"])["applies"][0]["can_undo"] is False
    with pytest.raises(Invalid, match="can't be undone"):
        m.undo_apply(out["apply_id"])


def test_new_revision_names_a_change_and_refuses_a_used_label(m):
    p = _pump(m)
    m.new_revision(p["root"], "C")
    with pytest.raises(Invalid, match="already"):
        m.new_revision(p["root"], "C")
    with pytest.raises(Invalid, match="used before"):
        m.new_revision(p["root"], "B")
    assert m.product(p["root"])["rev"] == "C"
    _same_after_rebuild(m)


def test_a_set_edited_on_the_item_follows_the_design_again(m):
    p = _pump(m)
    a = m.create_position("Pump A", parent_id=p["root"])["id"]
    b = m.create_position("Pump B", parent_id=p["root"])["id"]
    m.build_item(p["root"], "SN-2000", dry_run=False, on="2026-02-01")
    g = m.create_group("Duty and standby", [a, b], k=1)["id"]
    copy = next(x for x in m.s.nodes(m.org, "RedundancyGroup") if x.get("design_group_id") == g)
    m.update_group(copy["id"], name="Ours")
    assert m.s.node(m.org, copy["id"])["overridden"]
    preview = m.follow_design("group", copy["id"])
    assert preview["mine"]["name"] == "Ours" and preview["design"]["name"] == "Duty and standby"
    m.follow_design("group", copy["id"], dry_run=False)
    node = m.s.node(m.org, copy["id"])
    assert node["name"] == "Duty and standby" and not node["overridden"]
    _same_after_rebuild(m)


@pytest.fixture()
def client(monkeypatch):
    import mongomock
    from fastapi.testclient import TestClient

    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app

    monkeypatch.setattr(db, "_db", mongomock.MongoClient()["reliafy_test"])
    monkeypatch.setattr(db, "_simulated", True)
    monkeypatch.setattr(maintenance_runtime, "_store", GraphStore(":memory:", PROJECTORS))
    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", True)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {"a@x.com"})
    app.dependency_overrides[get_current_user] = lambda: {
        "uid": ORG, "email": "a@x.com", "name": "A", "email_verified": True}
    yield TestClient(app)
    app.dependency_overrides.pop(get_current_user, None)


def test_the_app_routes(client):
    base = "/api/maintenance"
    pid = client.post(f"{base}/products", json={"name": "P-200", "part_number": "P-200", "rev": "B"}).json()["id"]
    drive = client.post(f"{base}/positions", json={"name": "Drive end", "parent_id": pid}).json()["id"]
    top = client.post(f"{base}/products/{pid}/build", json={"serial": "SN-1", "on": "2026-01-05", "dry_run": False}
                      ).json()["top_position_id"]
    client.post(f"{base}/positions", json={"name": "Vibration sensor", "parent_id": drive})
    assert client.post(f"{base}/products/{pid}/revisions", json={"rev": "C"}).status_code == 200
    changes = client.get(f"{base}/products/{pid}/design-changes").json()
    key = changes["changes"][0]["key"]
    dry = client.post(f"{base}/products/{pid}/apply", json={"items": [top], "changes": [key]}).json()
    assert dry["dry_run"] and dry["counts"]["positions_added"] == 1
    done = client.post(f"{base}/products/{pid}/apply", json={"items": [top], "changes": [key], "dry_run": False})
    assert done.status_code == 200, done.text
    assert client.post(f"{base}/design-applies/{done.json()['apply_id']}/undo").json()["undone"]
    bad = client.post(f"{base}/follow-design", json={"kind": "task", "copy_id": "nope"})
    assert bad.status_code == 404


def _built_task(m, design_pid, top, name):
    return _task_on(m, _twin(m, design_pid, top), name)


def test_building_an_item_keeps_a_tasks_settings(m):
    """A corrective response stays a response (triggered by its failure mode's failure, not every 12
    months), a supporting task stays supporting, and the LSA record comes too: each on the built
    item's own failure mode."""
    root = m.create_product("G-8 gearbox", part_number="G-8", rev="A")["id"]
    gear = m.create_position("Gear set", parent_id=root)["id"]
    wear = m.add_failure_mode(gear, "Tooth wear")["id"]
    m.set_mode_response(wear, "failure", name="Replace the gear set",
                        labour=[{"trade": "Fitter", "people": 2, "hours": 6}])
    oil = m.create_task(gear, "Change the oil", 6, unit="months", failure_mode_id=wear)["id"]
    m.set_task_support(oil, {"failure_mode_ids": [wear]})
    m.set_task_resources(oil, {"labour": [{"trade": "Fitter", "people": 1, "hours": 2}],
                               "consumables": [{"name": "Gear oil", "qty": 20, "unit": "L", "cost": 9}]})
    design_oil = m.s.node(m.org, oil)
    top = m.build_item(root, "SN-1", dry_run=False, on="2026-01-05")["top_position_id"]
    bgear = _twin(m, gear, top)
    bwear = next(fm["id"] for fm in m._modes_on(bgear) if fm["text"] == "Tooth wear")

    resp = _task_on(m, bgear, "Replace the gear set")
    assert resp["trigger"] == {**m.s.node(m.org, response_id(m, wear))["trigger"], "failure_mode_id": bwear}
    assert resp["resources"]["labour"] == [{"trade": "Fitter", "people": 2, "hours": 6}]
    built_oil = _task_on(m, bgear, "Change the oil")
    assert built_oil["support"] == {**design_oil["support"], "failure_mode_ids": [bwear]}
    assert built_oil.get("restoration") == design_oil.get("restoration")
    assert built_oil["resources"] == design_oil["resources"]
    assert m.design_changes(root)["changes"] == []
    _same_after_rebuild(m)


def response_id(m, mode_id):
    from backend.maintenance.responses import response_task

    return response_task(m, mode_id, "failure")["id"]


def test_apply_carries_a_settings_only_change_and_undoes_it(m):
    """Made supporting and given an LSA record on the design only: Apply sees the change, carries
    it to each item (on the item's own mode), and Undo takes it back off."""
    p = _pump(m)
    wear = m.add_failure_mode(p["drive"], "Bearing wear")["id"]
    m.link_task(p["lube"], wear)
    for top in p["tops"]:
        bm = m.add_failure_mode(_twin(m, p["drive"], top), "Bearing wear")["id"]
        m.link_task(_built_task(m, p["drive"], top, "Lubricate bearing")["id"], bm)
    m.set_task_support(p["lube"], {"failure_mode_ids": [wear]})
    m.set_task_resources(p["lube"], {"consumables": [{"name": "Grease", "qty": 1, "unit": "tube", "cost": 12}]})
    changes = m.design_changes(p["root"])["changes"]
    assert [c["kind"] for c in changes] == ["task_changed"]
    assert "support" in changes[0]["detail"] and "resources" in changes[0]["detail"]
    out = m.apply_design(p["root"], dry_run=False)
    for top in p["tops"]:
        copy = _built_task(m, p["drive"], top, "Lubricate bearing")
        mine = next(fm["id"] for fm in m._modes_on(_twin(m, p["drive"], top)) if fm["text"] == "Bearing wear")
        assert copy["support"]["failure_mode_ids"] == [mine]
        assert copy["resources"]["consumables"][0]["name"] == "Grease"
    assert m.design_changes(p["root"])["changes"] == []
    _same_after_rebuild(m)
    m.undo_apply(out["apply_id"])
    for top in p["tops"]:
        copy = _built_task(m, p["drive"], top, "Lubricate bearing")
        assert not copy.get("support") and not copy.get("resources")
    assert [c["kind"] for c in m.design_changes(p["root"])["changes"]] == ["task_changed"]
    _same_after_rebuild(m)
