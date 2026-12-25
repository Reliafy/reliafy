"""Where a job's close starts (close_preset.py): a replacement only where its task replaces the item, on the work
order, a package's lines, the close's preview, and for a device that closes a job later. Changes nothing closed."""

from datetime import date

import pytest

from backend.maintenance import service, sync
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.tests.test_maintenance_mcp import _do, _get, _ok, _session, env  # noqa: F401
from backend.tests.test_maintenance_sync import Device, _statuses
from backend.tests.test_maintenance_write_access import api  # noqa: F401

M = "/api/maintenance"
OTHER, REPLACE, CHECKED = {"kind": "other"}, {"kind": "replace"}, {"kind": "inspect", "finding": "ok"}


@pytest.fixture()
def m(monkeypatch):
    monkeypatch.setattr(service.time_zones, "today", lambda name=None: date(2026, 11, 2))
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-preset", "alex")


def _pump(m):
    pump = m.create_position("Feed pump A")["id"]
    m.fit(pump, new_item={"name": "Pump 17"}, on="2025-01-10")
    return pump


def _starts(m, pump, name, restoration=None, **task):
    made = m.create_task(pump, name, 6, "months", **task)
    if restoration:
        m.set_task_restoration(made["id"], restoration)
    job = m.open_work_order(pump, None, type="preventive", task_id=made["id"])
    assert m.close_preview(job["id"])["closes_as"] == job["closes_as"]
    m.cancel_work_order(job["id"])
    return job["closes_as"]


def test_only_a_task_that_replaces_the_item_starts_at_a_replacement(m):
    pump = _pump(m)
    # The kind the plan gives it: replace at an age.
    assert _starts(m, pump, "Replace the pump", outcome="fixed_interval") == REPLACE
    assert _starts(m, pump, "Overhaul by exchange", outcome="fixed_interval", restoration={"kind": "as_new"}) == REPLACE
    # Everything else is work done with nothing replaced: an oil change with no kind, or whose kind is to do it at an
    # age; servicing; an overhaul that takes away part of the item's age.
    for name, more in (("Oil change", {}), ("Grease the bearings", {"outcome": "fixed_interval"}),
                       ("Change the gearbox oil", {"outcome": "fixed_interval"}),
                       ("Oil change (ISO 46)", {"outcome": "fixed_interval"}),
                       ("Overhaul the pump", {"outcome": "fixed_interval", "restoration": {"kind": "kijima2", "q": 0.3}})):
        assert _starts(m, pump, name, **more) == OTHER, name
    # The oil pump is an item, and what somebody recorded about a task is what counts.
    assert _starts(m, pump, "Replace the oil pump", outcome="fixed_interval") == REPLACE
    assert _starts(m, pump, "Change the oil", outcome="fixed_interval", restoration={"kind": "as_new"}) == REPLACE
    for kind in ("on_condition", "failure_finding"):
        assert _starts(m, pump, f"Check it {kind}", outcome=kind) == CHECKED


def test_a_decision_on_a_failure_mode_says_what_its_task_does(m):
    pump = _pump(m)
    mode = m.add_failure_mode(pump, "Impeller worn")["id"]
    out = m.decide_failure_mode(mode, "operational", {"outcome": "fixed_interval", "task": "Swap the pump", "interval": 2,
                                                      "interval_unit": "years"})
    task = out["task"]["id"] if out.get("task") else out["decision"]["task_id"]
    job = m.open_work_order(pump, None, type="preventive", task_id=task)
    assert job["closes_as"] == REPLACE
    m.set_task_restoration(task, {"kind": "kijima1", "q": 0.5}, failure_mode_id=mode)
    assert m.work_order(job["id"])["closes_as"] == OTHER


def test_jobs_with_no_task_rounds_and_breakdowns(m):
    pump = _pump(m)
    place = m.create_location("Plant")["id"]
    assert m.open_work_order(pump, "Tidy up", type="preventive")["closes_as"] == OTHER
    assert m.open_work_order(pump, "Look it over", type="inspection")["closes_as"] == {"kind": "inspect"}
    assert m.open_work_order(None, "Round", type="preventive", location_id=place)["closes_as"] == {"kind": "inspect"}
    assert m.open_work_order(pump, "It stopped", type="corrective")["closes_as"] is None  # the person says
    # A replacement with nowhere to record one: an item that isn't fitted.
    spare = m.create_item("Pump 18")["id"]
    task = m.create_task(None, "Replace it", 2, "years", item_id=spare, outcome="fixed_interval")
    assert m.open_work_order(None, None, type="preventive", task_id=task["id"], item_id=spare)["closes_as"] == OTHER


def test_a_visits_lines_and_closing_it_with_them_done(m):
    pump = _pump(m)
    oil = m.create_task(pump, "Oil change", 1)["id"]
    swap = m.create_task(pump, "Replace the pump", 1, outcome="fixed_interval")["id"]
    look = m.create_task(pump, "Look for leaks", 1, outcome="on_condition")["id"]
    m.create_package("Monthly", position_id=pump, every=1, unit="months", anchor="2026-11-09", tasks=[oil, swap, look])
    [visit] = m.generate(14)["work_orders"]
    visit = m.work_order(visit["id"])
    assert {x["name"]: x["closes_as"] for x in visit["lines"]} == {
        "Oil change": OTHER, "Replace the pump": REPLACE, "Look for leaks": CHECKED}
    assert visit["closes_as"] is None and m.close_preview(visit["id"])["closes_as"] is None
    for t in (oil, swap, look):
        m.mark_line(visit["id"], t, "done")
    closed = m.close_work_order(visit["id"])
    assert closed["actions"] == [] and m.position(pump)["fitted"]["item"]["name"] == "Pump 17"
    assert "closes_as" not in closed and all("closes_as" not in x for x in closed["lines"])


def test_a_device_that_closes_it_later_records_no_new_item(m):
    pump = _pump(m)
    task = m.create_task(pump, "Oil change", 6, "months")
    job = m.open_work_order(pump, None, type="preventive", task_id=task["id"])["id"]
    [taken] = sync.pack(m, {"work_order_ids": [job]})["work_orders"]
    d = Device()
    out = d.push(m, d.op("work_orders.close", {"work_order_id": job, "actions": [taken["closes_as"]], "on": "2026-11-02"}))
    assert _statuses(out) == ["applied"]
    assert out["work_orders"][job]["actions"][0]["kind"] == "other"
    assert m.position(pump)["fitted"]["item"]["name"] == "Pump 17" and len(m.position(pump)["fitments"]) == 1


def test_a_person_can_still_choose_either_and_a_closed_job_keeps_what_it_recorded(m):
    pump = _pump(m)
    task = m.create_task(pump, "Oil change", 6, "months")
    job = m.open_work_order(pump, None, type="preventive", task_id=task["id"])["id"]
    closed = m.close_work_order(job, [{"kind": "replace", "new_item": {"name": "Pump 18"}}])
    assert closed["actions"][0]["kind"] == "replace" and "closes_as" not in closed
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before
    assert m.position(pump)["fitted"]["item"]["name"] == "Pump 18"


def test_by_the_api(api):  # noqa: F811
    c = api["client"]
    pump = c.post(f"{M}/positions", json={"name": "Feed pump A"}).json()["id"]
    task = c.post(f"{M}/positions/{pump}/tasks", json={"name": "Oil change", "interval": 1}).json()["id"]
    job = c.post(f"{M}/work-orders", json={"position_id": pump, "task_id": task, "type": "preventive"}).json()["id"]
    assert c.get(f"{M}/work-orders/{job}").json()["closes_as"] == OTHER
    assert c.post(f"{M}/work-orders/{job}/close/preview", json={}).json()["closes_as"] == OTHER


def test_by_the_tool(env):  # noqa: F811
    async def flow(client):
        at = _ok(await _do(client, "maintenance", "positions.create", name="Feed pump B"))["id"]
        t = _ok(await _do(client, "maintenance", "tasks.create", position_id=at, name="Replace it", interval=1,
                          outcome="fixed_interval"))["id"]
        wo = _ok(await _do(client, "maintenance", "work_orders.open", position_id=at, task_id=t, title="Replace it",
                           type="preventive"))["id"]
        return _ok(await _get(client, "work_order", wo)), _ok(
            await _do(client, "maintenance", "work_orders.close_preview", work_order_id=wo))
    assert [x["closes_as"] for x in _session(env["token"], flow)] == [REPLACE, REPLACE]
