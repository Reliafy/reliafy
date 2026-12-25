"""What the work on a job needs (Dec 2026): each task's permits, isolation, tools, parts, people and
reason, copied onto its work order when it's raised (job_needs.py), one task's or a line each on a work
package's; later edits to the task leave the copy alone, and a work order from before the copy reads its
task as it is now, marked."""

from datetime import date

import pytest

from backend.maintenance import sync
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import time_zones
from backend.tests.rcm_tree import position_with_rcm
from backend.tests.test_maintenance_mcp import _do, _get, _ok, _session, env  # noqa: F401
from backend.tests.test_maintenance_write_access import api  # noqa: F401

ORG = "user-jn"
M = "/api/maintenance"
COPIED = "work_order.needs_copied"

NEEDS = {
    "labour": [{"trade": "Fitter", "people": 2, "hours": 1.5}],
    "tools": [{"name": "Torque wrench", "qty": 1, "note": "0-200 Nm"}],
    "spares": [{"name": "O-ring 40 mm", "qty": 2}],
    "consumables": [{"name": "Grease", "qty": 0.2, "unit": "kg", "cost": 4}],
    "access": {"downtime_hours": 3, "permits": ["Confined space", "Hot work"], "isolation": "Lock out MCC-3",
               "access_equipment": "Scaffold"},
    "method": "Maker's manual, section 7", "duration_hours": 2,
}


@pytest.fixture()
def today(monkeypatch):
    class Clock:
        day = date(2026, 11, 9)

        def set(self, text):
            self.day = date.fromisoformat(text)

    clock = Clock()
    monkeypatch.setattr(time_zones, "today", lambda zone=None: clock.day)
    return clock


@pytest.fixture()
def m(today):
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


def _same_after_rebuild(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _events(m):
    """The workspace's events, oldest first."""
    return [e for e in m.s.log.since(0) if e["org"] == ORG]


def _without(m, *types):
    """The same workspace as an older version of the app logged it: its log without these events."""
    old = Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")
    for e in _events(m):
        if e["type"] not in types:
            old.s.apply(ORG, e["type"], e["payload"], "tester")
    return old


def _pump(m, **needs):
    pump = m.create_position("Feed pump")["id"]
    task = m.create_task(pump, "Replace the seal", 6, "months", trade="Mechanic", source="statutory",
                         reference="AS 3788 s4")["id"]
    m.set_task_resources(task, {**NEEDS, **needs})
    return pump, task


# ---- one task's job ------------------------------------------------------------------------

def test_a_tasks_needs_are_copied_onto_its_job_and_stay(m):
    pump, task = _pump(m)
    wo = m.open_work_order(None, None, type="preventive", task_id=task)
    [need] = wo["needs"]["tasks"]
    assert need == {
        "task_id": task, "name": "Replace the seal", "copied": True, "copied_on": "2026-11-09",
        "permits": ["Confined space", "Hot work"], "isolation": "Lock out MCC-3", "access_equipment": "Scaffold",
        "downtime_hours": 3.0, "labour": [{"trade": "Fitter", "people": 2, "hours": 1.5}],
        "tools": [{"name": "Torque wrench", "qty": 1.0, "note": "0-200 Nm"}],
        "spares": [{"name": "O-ring 40 mm", "qty": 2.0}],
        "consumables": [{"name": "Grease", "qty": 0.2, "unit": "kg", "cost": 4.0}],
        "trade": "Mechanic", "method": "Maker's manual, section 7", "duration_hours": 2.0,
        "why": {"source": "statutory", "reference": "AS 3788 s4", "outcome": None, "failure_modes": []}}
    assert wo["needs"]["copied"] is True
    assert wo["needs"]["together"]["labour"] == [{"trade": "Fitter", "hours": 3.0, "people": 2}]

    # The task changes: the job keeps what it was raised with, and says the safety part has changed.
    m.update_task(task, name="Replace the seal and bearing", reference="AS 3788 s5", trade="Fitter")
    m.set_task_resources(task, {"tools": None, "method": None, "access": {"permits": ["Hot work"], "isolation": "None"}})
    again = m.work_order(wo["id"])["needs"]["tasks"][0]
    assert {k: v for k, v in again.items() if k != "task_now"} == need
    assert again["task_now"] == {"permits": ["Hot work"], "isolation": "None"}
    # Permits and isolation put back as they were: nothing to say.
    m.set_task_resources(task, {"access": NEEDS["access"]})
    assert "task_now" not in m.work_order(wo["id"])["needs"]["tasks"][0]
    # Once it's closed, the copy is the record of what the job was given.
    m.set_task_resources(task, {"access": None})
    assert m.work_order(wo["id"])["needs"]["tasks"][0]["task_now"] == {"permits": [], "isolation": ""}
    closed = m.close_work_order(wo["id"], [{"kind": "repair"}])
    assert closed["needs"]["tasks"][0] == need
    _same_after_rebuild(m)


def test_the_copy_is_its_own_event_right_after_the_job_opens(m):
    _, task = _pump(m)
    m.open_work_order(None, None, type="preventive", task_id=task)
    opened, copied = _events(m)[-2:]
    assert (opened["type"], copied["type"]) == ("work_order.opened", COPIED)
    assert copied["payload"]["id"] == opened["payload"]["id"]
    # Opening a work order says exactly what it always said.
    assert set(opened["payload"]) == {"id", "number", "title", "type", "position_id", "task_id", "due", "notes", "on",
                                      "by", "by_name"}


def test_why_the_task_exists_goes_with_it(m):
    functions = [{"id": "f", "text": "Hot water", "failures": [{"id": "ff", "text": "None", "modes": [
        {"id": "m1", "text": "Relief valve stuck", "consequence": "safety",
         "decision": {"outcome": "on_condition", "interval": 1, "interval_unit": "months",
                      "task": "Lift the relief valve"}}]}]}]
    task = position_with_rcm(m, functions, "Hot water")["position"]["tasks"][0]
    wo = m.open_work_order(None, None, type="inspection", task_id=task["id"])
    why = wo["needs"]["tasks"][0]["why"]
    [mode] = why["failure_modes"]
    assert why["source"] == "rcm" and why["outcome"] == "on_condition"
    assert (mode["text"], mode["consequence"], mode["consequence_text"]) == ("Relief valve stuck", "safety", "Safety")
    # Nothing more is needed for it: no key says otherwise.
    assert set(wo["needs"]["tasks"][0]) == {"task_id", "name", "why", "copied", "copied_on"}
    m.decide_failure_mode(mode["id"], consequence="operational")
    assert m.work_order(wo["id"])["needs"]["tasks"][0]["why"] == why
    _same_after_rebuild(m)


def test_every_way_a_task_raises_a_job_copies_its_needs(m):
    # Generated because it's due.
    _, due = _pump(m)
    made = m.generate(366)["work_orders"]
    assert [w["needs"]["tasks"][0]["permits"] for w in made if w["task"]["id"] == due] == [["Confined space", "Hot work"]]
    # Raised by a reading.
    tank = m.create_position("Tank")["id"]
    level = m.add_point(tank, "Sludge depth", kind="condition", unit="mm")["id"]
    desludge = m.create_task(tank, "Desludge", 12, "months",
                             trigger={"kind": "reading", "point_id": level, "above": 100})["id"]
    m.set_task_resources(desludge, {"access": {"permits": ["Confined space"]}})
    m.record_reading(level, 120)
    [raised] = [w for w in m.work_orders("open") if w["title"] == "Desludge"]
    assert m.work_order(raised["id"])["needs"]["tasks"][0]["permits"] == ["Confined space"]
    # On an item, and on a location.
    site = m.create_location("North site")["id"]
    walk = m.create_task(None, "Walk the site", 1, "months", location_id=site)["id"]
    m.set_task_resources(walk, {"access": {"isolation": "None needed"}})
    assert m.open_work_order(None, None, task_id=walk)["needs"]["tasks"][0]["isolation"] == "None needed"
    # Raised by hand from no task, or by an alarm: nothing to copy.
    by_hand = m.open_work_order(tank, "Lid off its hinge")
    assert by_hand["needs"] is None and _events(m)[-1]["type"] == "work_order.opened"
    _same_after_rebuild(m)


# ---- a work package's job --------------------------------------------------------------------

def _visit(m):
    plant = m.create_position("Basin")["id"]
    pump = m.create_position("Pump", parent_id=plant)["id"]
    valve = m.create_position("Valve", parent_id=plant)["id"]
    seal = m.create_task(pump, "Check the seal", 1, "weeks", instructions="Look for drips.", trade="Mechanic")["id"]
    weld = m.create_task(valve, "Weld the bracket", 1, "weeks")["id"]
    plain = m.create_task(valve, "Wipe it down", 1, "weeks")["id"]
    m.set_task_resources(seal, {"access": {"permits": ["Confined space"], "isolation": "Lock out MCC-3"},
                                "labour": [{"people": 1, "hours": 0.5}], "spares": [{"name": "O-ring", "qty": 1}]})
    m.set_task_resources(weld, {"access": {"permits": ["Hot work", "confined space"]},
                                "labour": [{"trade": "Welder", "people": 1, "hours": 2}],
                                "spares": [{"name": "O-ring", "qty": 2}]})
    pkg = m.create_package("Weekly round", position_id=plant, every=1, unit="weeks", weekday="Saturday",
                           anchor="2026-11-02", tasks=[seal, weld, plain])
    return pkg, seal, weld, plain


def test_each_line_of_a_package_job_carries_its_own_needs(m):
    pkg, seal, weld, plain = _visit(m)
    [wo] = m.generate(14)["work_orders"]
    assert [e["type"] for e in _events(m)[-2:]] == ["work_order.package_opened", COPIED]
    needs = wo["needs"]
    assert [n["task_id"] for n in needs["tasks"]] == [line["task_id"] for line in wo["lines"]]
    by = {n["task_id"]: n for n in needs["tasks"]}
    assert by[seal]["permits"] == ["Confined space"] and by[seal]["isolation"] == "Lock out MCC-3"
    assert by[weld]["permits"] == ["Hot work", "confined space"] and "isolation" not in by[weld]
    assert "permits" not in by[plain] and by[plain]["copied"]
    # The lines keep their instructions, as before.
    assert {line["task_id"]: line["instructions"] for line in wo["lines"]}[seal] == "Look for drips."
    # Added up for the visit: a permit once, parts summed, each trade's hours.
    together = needs["together"]
    assert together["permits"] == ["Confined space", "Hot work"] and together["labour_hours"] == 2.5
    assert together["spares"] == [{"part_id": None, "part_number": None, "name": "O-ring", "qty": 3.0}]
    assert {x["trade"]: x["hours"] for x in together["labour"]} == {"Mechanic": 0.5, "Welder": 2.0}
    m.set_task_resources(weld, {"access": {"permits": ["Hot work"]}})
    assert {n["task_id"]: n for n in m.work_order(wo["id"])["needs"]["tasks"]}[weld]["permits"] == \
        ["Hot work", "confined space"]
    _same_after_rebuild(m)


def test_lines_added_to_an_open_package_job_bring_their_needs(m, today):
    pkg, seal, weld, plain = _visit(m)
    # A monthly layer on the weekly: due on 5 December, while November's job is still open.
    tank = m.create_position("Tank", parent_id=m.package(pkg["id"])["subject"]["id"])["id"]
    drain = m.create_task(tank, "Drain the tank", 1, "months")["id"]
    m.create_package("Monthly", parent_id=pkg["id"], every=1, unit="months", weekday="Saturday", nth=1,
                     anchor="2026-12-01", tasks=[drain])
    m.set_task_resources(drain, {"access": {"permits": ["Working at height"]}})
    [wo] = m.generate(7)["work_orders"]
    assert len(wo["needs"]["tasks"]) == 3
    m.set_task_resources(seal, {"access": {"permits": ["None"]}})  # after the job was raised
    today.set("2026-12-05")
    out = m.generate(7)
    assert out["lines_added"][0]["lines"] == 1
    assert [e["type"] for e in _events(m)[-2:]] == ["work_order.package_lines_added", COPIED]
    needs = {n["task_id"]: n for n in m.work_order(wo["id"])["needs"]["tasks"]}
    assert needs[drain]["permits"] == ["Working at height"] and needs[drain]["copied_on"] == "2026-12-05"
    assert needs[seal]["permits"] == ["Confined space"] and needs[seal]["copied_on"] == "2026-11-09"
    # A line taken off at close still says what it needed.
    for line in m.work_order(wo["id"])["lines"]:
        if line["task_id"] != weld:
            m.mark_line(wo["id"], line["task_id"], "done")
    closed = m.close_work_order(wo["id"], not_done=[{"task_id": weld, "reason": "No permit"}])
    assert {n["task_id"]: n for n in closed["needs"]["tasks"]}[weld]["permits"] == ["Hot work", "confined space"]
    _same_after_rebuild(m)


# ---- jobs from before the copy ---------------------------------------------------------------

def test_an_older_job_reads_its_task_as_it_is_now_and_says_so(m, today):
    _, task = _pump(m)
    single = m.open_work_order(None, None, type="preventive", task_id=task)["id"]
    _, seal, weld, _ = _visit(m)
    visit = next(w for w in m.generate(14)["work_orders"] if w.get("package"))["id"]
    old = _without(m, COPIED)
    assert old.s.node(ORG, single).get("needs") is None
    needs = old.work_order(single)["needs"]
    assert needs["copied"] is False and needs["tasks"][0]["copied"] is False
    assert needs["tasks"][0]["permits"] == ["Confined space", "Hot work"] and needs["tasks"][0]["copied_on"] is None
    # It follows the task, since it has nothing of its own.
    old.set_task_resources(task, {"access": {"permits": ["Hot work"]}})
    now = old.work_order(single)["needs"]["tasks"][0]
    assert now["permits"] == ["Hot work"] and "task_now" not in now
    lines = {n["task_id"]: n for n in old.work_order(visit)["needs"]["tasks"]}
    assert lines[seal]["permits"] == ["Confined space"] and not any(n["copied"] for n in lines.values())
    # The log it came from replays to the same graph as before: nothing else was touched.
    _same_after_rebuild(old)
    strip = {k: v for k, v in m.s.node(ORG, single).items() if k != "needs"}
    assert strip == old.s.node(ORG, single)
    # Raised from now on: copied.
    old.close_work_order(single, [{"kind": "repair"}])
    assert old.open_work_order(None, None, task_id=task)["needs"]["copied"] is True


# ---- where it's read --------------------------------------------------------------------------

def test_a_phone_with_no_signal_has_the_permits_too(m):
    _, task = _pump(m)
    wo = m.open_work_order(None, None, type="preventive", task_id=task)
    [held] = sync.pack(m)["work_orders"]
    assert held["id"] == wo["id"] and held["needs"]["tasks"][0]["isolation"] == "Lock out MCC-3"


def test_the_api_gives_a_jobs_needs(api):  # noqa: F811
    client = api["client"]
    pid = client.post(f"{M}/positions", json={"name": "Boiler"}).json()["id"]
    task = client.post(f"{M}/positions/{pid}/tasks", json={"name": "Inspect", "interval": 1, "unit": "months"}).json()
    r = client.patch(f"{M}/tasks/{task['id']}", json={"resources": {"access": {"permits": ["Hot work"]}}})
    assert r.status_code == 200, r.text
    wo = client.post(f"{M}/work-orders", json={"task_id": task["id"]}).json()
    read = client.get(f"{M}/work-orders/{wo['id']}").json()
    assert read["needs"]["tasks"][0]["permits"] == ["Hot work"] and read["needs"] == wo["needs"]


def test_an_agent_reads_a_jobs_needs(env):  # noqa: F811
    async def flow(client):
        pos = _ok(await _do(client, "maintenance", "positions.create", name="Boiler"))["id"]
        task = _ok(await _do(client, "maintenance", "tasks.create", position_id=pos, name="Inspect", interval=1,
                             unit="months"))["id"]
        _ok(await _do(client, "maintenance", "tasks.set_resources", task_id=task,
                      resources={"access": {"permits": ["Hot work"], "isolation": "Lock out the burner"}}))
        wo = _ok(await _do(client, "maintenance", "work_orders.open", title="Inspect", task_id=task))["id"]
        return _ok(await _get(client, "work_order", wo))

    [need] = _session(env["token"], flow)["needs"]["tasks"]
    assert need["permits"] == ["Hot work"] and need["isolation"] == "Lock out the burner"
