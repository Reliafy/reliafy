"""Reliafy Maintenance: the event-sourced graph store, RCM decisions to tasks,
work orders, fitments and the life data they give."""

from backend.maintenance import runtime as maintenance_runtime
from datetime import date, timedelta

import mongomock
import pytest

from backend.maintenance.service import PROJECTORS, Invalid, Maintenance, add_interval
from backend.maintenance.store import GraphStore
from backend.tests.rcm_tree import position_with_rcm

ORG = "user-a"


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


def _rcm(interval=6, unit="months", outcome="fixed_interval"):
    """A hot water system's RCM: one scheduled decision and one run-to-failure."""
    return [{
        "id": "fn1", "text": "Supply hot water at 60 °C", "failures": [{
            "id": "ff1", "text": "No hot water", "modes": [
                {"id": "m-anode", "text": "Anode depleted", "consequence": "operational",
                 "decision": {"outcome": outcome, "interval": interval, "interval_unit": unit,
                              "task": "Replace sacrificial anode"}},
                {"id": "m-element", "text": "Element burnt out", "consequence": "operational",
                 "decision": {"outcome": "rtf", "rtf_basis": "random"}},
            ]}]}]


def _hws(m, **kw):
    return position_with_rcm(m, _rcm(**kw), "Hot water system")


def test_add_interval_calendar_units_and_use():
    assert add_interval("2026-01-31", 1, "months") == "2026-02-28"
    assert add_interval("2026-01-01", 2, "weeks") == "2026-01-15"
    assert add_interval("2026-01-01", 1, "yr") == "2027-01-01"
    assert add_interval("2026-01-01", 10, "days") == "2026-01-11"
    assert add_interval("2026-01-01", 500, "hours") is None  # by use: needs a meter


def test_hierarchy_and_tree(m):
    house = m.create_position("House")
    hws = m.create_position("Hot water system", parent_id=house["id"], tag="=H.HWS")
    m.create_position("Pool pump", parent_id=house["id"])
    tree = m.tree()
    assert [t["name"] for t in tree] == ["House"]
    assert [c["name"] for c in tree[0]["children"]] == ["Hot water system", "Pool pump"]
    detail = m.position(hws["id"])
    assert detail["path"] == [{"id": house["id"], "name": "House", "kind": "Position"}]
    with pytest.raises(Invalid):
        m.update_position(house["id"], parent_id=hws["id"])  # no cycles


def test_rcm_gives_failure_modes_and_tasks_and_a_changed_decision_changes_the_task(m):
    result = _hws(m)
    pos = result["position"]
    assert pos["name"] == "Hot water system"
    assert result["failure_modes"] == 2 and result["tasks"] == 1
    [task] = pos["tasks"]
    assert task["name"] == "Replace sacrificial anode" and task["source"] == "rcm"
    assert task["next_due"] == add_interval(date.today().isoformat(), 6, "months")

    done = m.set_last_done(task["id"], "2025-01-15")
    assert done["last_done"] == "2025-01-15" and done["next_due"] == "2025-07-15"
    with pytest.raises(Invalid):
        m.set_last_done(task["id"], (date.today() + timedelta(days=3)).isoformat())

    # Deciding the same again writes nothing; a new interval changes the task in place.
    anode = next(f for f in pos["failure_modes"] if f["text"] == "Anode depleted")
    decision = _rcm()[0]["failures"][0]["modes"][0]["decision"]
    before = m.s.event_count(ORG)
    m.decide_failure_mode(anode["id"], decision=decision)
    assert m.s.event_count(ORG) == before
    m.decide_failure_mode(anode["id"], decision={**decision, "interval": 12})
    [task] = m.position(pos["id"])["tasks"]
    assert task["interval"] == 12 and task["name"] == "Replace sacrificial anode"


def test_work_orders_replace_items_and_give_life_data(m):
    pos = _hws(m, interval=1, unit="days")["position"]
    pid = pos["id"]
    start = (date.today() - timedelta(days=400)).isoformat()
    m.fit(pid, new_item={"name": "Rheem 315 L", "serial": "A1"}, on=start)
    with pytest.raises(Invalid):
        m.fit(pid, new_item={"name": "Another"})  # already fitted

    anode = next(f for f in m.position(pid)["failure_modes"] if f["text"] == "Anode depleted")
    # A corrective work order: the tank failed and was replaced.
    wo = m.open_work_order(pid, "Tank leaking", type="corrective")
    failed_on = (date.today() - timedelta(days=100)).isoformat()
    closed = m.close_work_order(wo["id"], [
        {"kind": "replace", "failure_mode_id": anode["id"], "new_item": {"name": "Rheem 315 L", "serial": "B2"}},
    ], on=failed_on)
    assert closed["status"] == "closed" and closed["opened"] == failed_on  # back-dated
    # The new tank renewed the position's task: it counts from the replacement.
    assert m.position(pid)["tasks"][0]["last_done"] == failed_on
    assert closed["actions"][0]["removed"]["serial"] == "A1"
    assert closed["actions"][0]["fitted"]["serial"] == "B2"

    rows = m.life_data(pid)
    assert [(r["x"], r["c"], r["status"]) for r in rows] == [(300, 0, "failed"), (100, 1, "still fitted")]
    assert rows[0]["failure_mode"] == "Anode depleted"

    # The daily task is due: generating makes one preventive work order, once.
    made = m.generate_work_orders(30)
    assert len(made) == 1 and made[0]["type"] == "preventive"
    assert m.generate_work_orders(30) == []
    # Closing it (a planned replacement) moves the task on and suspends the item.
    m.close_work_order(made[0]["id"], [{"kind": "replace", "new_item": {"name": "Rheem 315 L", "serial": "C3"}}])
    task = m.position(pid)["tasks"][0]
    assert task["last_done"] == date.today().isoformat()
    statuses = [r["status"] for r in m.life_data(pid)]
    assert statuses == ["failed", "removed", "still fitted"]


def test_inspection_needs_a_finding_and_nothing_is_written_on_error(m):
    pid = m.create_position("Smoke alarm, hallway")["id"]
    wo = m.open_work_order(pid, "Test alarm", type="inspection")
    before = len(m.s.events(ORG, 500))
    with pytest.raises(Invalid):
        m.close_work_order(wo["id"], [{"kind": "inspect"}])
    assert len(m.s.events(ORG, 500)) == before
    done = m.close_work_order(wo["id"], [{"kind": "inspect", "finding": "ok"}])
    assert done["actions"][0]["finding"] == "ok"


def test_rebuild_from_the_log_gives_the_same_graph(m):
    pos = _hws(m, interval=1, unit="days")["position"]
    loc = m.create_location("Garage")
    m.fit(pos["id"], new_item={"name": "Tank"}, on="2025-01-01")
    spare = m.create_item("Spare anode")
    m.place_item(spare["id"], loc["id"])
    for wo in m.generate_work_orders(30):
        m.close_work_order(wo["id"], [{"kind": "repair", "notes": "flushed"}])
    before = m.s.snapshot()
    replayed = m.s.rebuild()
    assert replayed > 5
    assert m.s.snapshot() == before


def test_organisations_are_separate():
    store = GraphStore(":memory:", PROJECTORS)
    a, b = Maintenance(store, "org-a"), Maintenance(store, "org-b")
    pid = a.create_position("Pump")["id"]
    assert b.tree() == []
    with pytest.raises(KeyError):
        b.position(pid)


def test_api_is_off_unless_enabled_and_works_when_on(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app

    test_db = mongomock.MongoClient()["reliafy_test"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    monkeypatch.setattr(maintenance_runtime, "_store", GraphStore(":memory:", PROJECTORS))
    client = TestClient(app)
    app.dependency_overrides[get_current_user] = lambda: {
        "uid": ORG, "email": "a@x.com", "name": "A", "email_verified": True}
    try:
        monkeypatch.setattr(config, "MAINTENANCE_ENABLED", False)
        assert client.get("/api/maintenance/overview").status_code == 404
        assert client.get("/api/config").json()["maintenance"] is False

        monkeypatch.setattr(config, "MAINTENANCE_ENABLED", True)
        access = client.get("/api/maintenance/access").json()  # in full: test_maintenance_access.py
        assert (access["allowed"], access["tree"], access["graph"]) == (False, True, False)
        assert client.get("/api/maintenance/overview").status_code == 404  # not on the list
        monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {"a@x.com"})
        access = client.get("/api/maintenance/access").json()
        assert (access["allowed"], access["tree"], access["graph"]) == (True, True, False)
        made = client.post("/api/maintenance/positions", json={"name": "Pool pump"})
        assert made.status_code == 200, made.text
        pid = made.json()["id"]
        fn = client.post(f"/api/maintenance/positions/{pid}/functions", json={"text": "Circulate water"}).json()
        ff = client.post(f"/api/maintenance/functions/{fn['id']}/failures", json={"text": "No flow"}).json()
        mode = client.post(f"/api/maintenance/positions/{pid}/failure-modes",
                           json={"text": "Basket blocked", "functional_failure_id": ff["id"]}).json()
        decided = client.put(f"/api/maintenance/failure-modes/{mode['id']}/decision", json={
            "consequence": "operational",
            "decision": {"outcome": "on_condition", "interval": 1, "interval_unit": "weeks",
                         "task": "Empty the pump basket"}})
        assert decided.status_code == 200, decided.text
        assert client.get(f"/api/maintenance/positions/{pid}").json()["tasks"][0]["name"] == "Empty the pump basket"

        assert client.post(f"/api/maintenance/positions/{pid}/fit",
                           json={"new_item": {"name": "Astral CTX"}}).status_code == 422
        assert client.post(f"/api/maintenance/positions/{pid}/fit",
                           json={"new_item": {"name": "Astral CTX"}, "date_unknown": True}).status_code == 200
        wo = client.post("/api/maintenance/work-orders",
                         json={"position_id": pid, "title": "Noisy", "type": "corrective"}).json()
        bad = client.post(f"/api/maintenance/work-orders/{wo['id']}/close", json={"actions": [{"kind": "explode"}]})
        assert bad.status_code == 422
        ok = client.post(f"/api/maintenance/work-orders/{wo['id']}/close",
                         json={"actions": [{"kind": "repair", "notes": "new bearings"}]})
        assert ok.status_code == 200 and ok.json()["status"] == "closed"
        overview = client.get("/api/maintenance/overview").json()
        assert overview["summary"]["positions"] == 1 and overview["tree"][0]["item"]["name"] == "Astral CTX"
        assert client.get("/api/maintenance/positions/nope").status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_a_shared_mongo_log_keeps_every_process_in_step(shared_mongo):
    """Two processes (two graph copies in memory) on one MongoDB log: each sees
    the other's writes after a sync, and a rebuild gives the same graph."""
    from backend.maintenance.store import MongoEventLog

    a = Maintenance(GraphStore(":memory:", PROJECTORS, MongoEventLog(shared_mongo())), ORG)
    b = Maintenance(GraphStore(":memory:", PROJECTORS, MongoEventLog(shared_mongo())), ORG)
    pos = _hws(a)["position"]
    b.s.sync()
    assert b.position(pos["id"])["tasks"][0]["name"] == "Replace sacrificial anode"
    b.fit(pos["id"], new_item={"name": "Tank"}, on="2024-02-01")
    a.s.sync()
    assert a.position(pos["id"])["fitted"]["item"]["name"] == "Tank"
    assert a.s.snapshot() == b.s.snapshot()
    before = a.s.snapshot()
    a.s.rebuild()
    assert a.s.snapshot() == before
    # A fresh process (a new Cloud Run instance) starts empty and catches up.
    c = GraphStore(":memory:", PROJECTORS, MongoEventLog(shared_mongo()))
    c.sync()
    assert c.snapshot() == before


def test_a_shared_mongo_log_reads_its_own_writes_from_memory_and_others_from_the_log(monkeypatch, shared_mongo):
    """Catching up after its own write, a process takes the event it just appended from memory (no range
    query: on the in-memory simulator each was a scan of the whole log); another process's events, or a
    mix, are still read from the log, in order."""
    from backend.maintenance.store import MongoEventLog

    log_a, log_b = MongoEventLog(shared_mongo()), MongoEventLog(shared_mongo())
    a = Maintenance(GraphStore(":memory:", PROJECTORS, log_a), ORG)
    b = Maintenance(GraphStore(":memory:", PROJECTORS, log_b), ORG)
    queried = []
    find = log_a._events.find
    monkeypatch.setattr(log_a._events, "find", lambda *x, **k: (queried.append(x), find(*x, **k))[1])
    pump = a.create_position("Pump")
    assert queried == []  # its own write: from memory
    b.create_position("Fan")  # another process's
    a.create_position("Valve")  # a's catch-up reads b's from the log, then its own
    assert queried
    names = {p["name"] for p in a.tree_rows()["positions"]}
    assert names == {"Pump", "Fan", "Valve"}
    b.s.sync()
    assert a.s.snapshot() == b.s.snapshot()
    assert log_a.since(0) == log_b.since(0) and [e["seq"] for e in log_a.since(0)] == [1, 2, 3]
    assert log_a.since(3) == [] and log_a.since(1, 1)[0]["seq"] == 2
    assert a.position(pump["id"])["name"] == "Pump"


def test_access_rule(monkeypatch):
    from backend import config
    from backend.maintenance.access import allowed

    admin = {"uid": "u1", "email": "boss@x.com", "email_verified": True}
    tester = {"uid": "u2", "email": "tester@x.com", "email_verified": True}
    other = {"uid": "u3", "email": "someone@x.com", "email_verified": True}
    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "ADMIN_EMAILS", {"boss@x.com"})
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {"tester@x.com"})
    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", False)
    assert not allowed(admin)
    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", True)
    assert allowed(admin) and allowed(tester) and not allowed(other)
    assert not allowed({**tester, "email_verified": False})
    monkeypatch.setattr(config, "AUTH_DISABLED", True)
    assert allowed(other)


def test_many_threads_reading_at_once_all_see_the_graph(m):
    """Requests run on several threads against one SQLite connection: reads at
    the same moment must not cut each other off."""
    from concurrent.futures import ThreadPoolExecutor

    ids = [m.create_position(f"Pump {i}")["id"] for i in range(30)]

    def read(pid):
        return m.position(pid)["name"]

    with ThreadPoolExecutor(max_workers=12) as pool:
        names = list(pool.map(read, ids * 10))
    assert names == [f"Pump {i}" for i in range(30)] * 10
