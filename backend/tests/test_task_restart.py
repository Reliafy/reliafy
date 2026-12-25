"""When the item is replaced, the plan restarts or keeps going (forecast plan step 5, Nov 2026;
forecast-rules 1.8 and 3.3). Restart is the default for a task on its own, keep for a calendar pattern
and for a task in a package. Next due moves when a work order replaces the item. A replacing task is age
replacement when it restarts, block replacement when it keeps; the plan's spark plugs (Weibull 345.8 h,
2.58), 626 h in a year, every 100 h at $49 a change and $900 a failure:

* restart: 5.77 planned changes, 0.243 failures, $501 (worked out);
* keep: 6 changes (certain, on the schedule), 0.241 failures, $511.
"""

from datetime import datetime, timezone

import mongomock
import pytest

from backend.maintenance import forecast_lines as fl
from backend.maintenance import position_models as pm
from backend.maintenance.service import Invalid
from backend.tests.test_maintenance_forecast_engine import _m, _rebuilds_the_same

TODAY = "2026-11-24"
ORG = "org-restart"


@pytest.fixture
def setting(monkeypatch):
    from backend.services import time_zones

    monkeypatch.setattr(time_zones, "_now", lambda: datetime.fromisoformat(TODAY).replace(hour=8, tzinfo=timezone.utc))
    m = _m(ORG)
    m.today = lambda: TODAY
    db = mongomock.MongoClient()["restart"]
    db.models.insert_one({"_id": "plug", "id": "plug", "name": "Spark plug life", "kind": "distribution",
                          "distribution_id": "weibull", "dataset_id": "ds", "spec": {"unit": "hours"},
                          "status": "ready", "owner_id": ORG, "created_at": datetime(2026, 1, 1),
                          "updated_at": datetime(2026, 1, 1),
                          "results": {"distribution_id": "weibull", "unit": "hours",
                                      "params": [{"name": "alpha", "value": 345.8}, {"name": "beta", "value": 2.58}]}})
    return m, db, pm.fetcher(db, [ORG])


def _mower(m, db):
    top = m.create_position("Mower")["id"]
    m.fit(top, new_item={"name": "Mower SN1"}, on=TODAY)
    m.set_operating_plan(top, {"background": {"kind": "rate", "amount": 12, "per": "week"}}, from_=TODAY)
    meter = m.add_point(top, "Hour meter", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 0, on=TODAY)
    plug = m.add_failure_mode(top, "Spark plug electrode worn")["id"]
    m.set_mode_costs(plug, failure_cost=900)
    m.decide_failure_mode(plug, "operational", {"outcome": "fixed_interval", "task": "Replace spark plugs",
                                                "interval": 100, "interval_unit": "hours"})
    pm.link_saved(m, db, [ORG], set(), top, "model", "plug", [plug])
    task = next(t for t in m._tasks_on(top) if t["name"] == "Replace spark plugs")
    m.set_task_cost(task["id"], 49)
    return top, task["id"]


def test_the_defaults_and_the_setting():
    m = _m("org-restart-defaults")
    pos = m.create_position("Pump")["id"]
    alone = m.create_task(pos, "Change the oil", 250, "hours")["id"]
    pattern = m.create_task(pos, "Test the pump", 1, "months",
                            rule={"kind": "monthly", "every": 1, "weekday": "Tuesday", "nth": 1})["id"]
    packaged = m.create_task(pos, "Check the guard", 1, "months")["id"]
    m.create_package("Monthly round", position_id=pos, every=1, unit="months", tasks=[packaged])
    views = {t: m._task_view(m._get(t, "Task"))["on_replace"] for t in (alone, pattern, packaged)}
    assert [views[t]["value"] for t in (alone, pattern, packaged)] == ["restart", "keep", "keep"]
    assert views[alone]["set"] is None and "on its own" in views[alone]["why"]
    out = m.set_task_on_replace(alone, "keep")
    assert out["on_replace"] == {**out["on_replace"], "value": "keep", "set": "keep"}
    assert m.set_task_on_replace(alone, None)["on_replace"]["value"] == "restart"
    with pytest.raises(Invalid, match="restart"):
        m.set_task_on_replace(alone, "sometimes")
    _rebuilds_the_same(m)


def test_next_due_moves_when_the_item_is_replaced(monkeypatch):
    from backend.services import time_zones

    monkeypatch.setattr(time_zones, "_now", lambda: datetime(2026, 11, 24, 8, tzinfo=timezone.utc))
    m = _m("org-restart-next-due")
    m.today = lambda: "2026-11-24"
    pump = m.create_position("Pump")["id"]
    m.fit(pump, new_item={"name": "Pump SN1"}, on="2026-01-01")
    task = m.create_task(pump, "Clean the strainer", 30, "days", last_done="2026-11-01")["id"]
    assert m._task_view(m._get(task, "Task"))["next_due"] == "2026-12-01"
    # A new pump fitted on 20 Nov: the schedule restarts from it.
    m.remove(pump, on="2026-11-20", reason="planned")
    m.fit(pump, new_item={"name": "Pump SN2"}, on="2026-11-20")
    view = m._task_view(m._get(task, "Task"))
    assert view["next_due"] == "2026-12-20" and view["on_replace"]["restarted_on"] == "2026-11-20"
    # Kept: the schedule runs on regardless.
    m.set_task_on_replace(task, "keep")
    assert m._task_view(m._get(task, "Task"))["next_due"] == "2026-12-01"
    # One below it doesn't count (replacing one spindle doesn't restart the deck's greasing)...
    m.set_task_on_replace(task, None)
    child = m.create_position("Seal", parent_id=pump)["id"]
    m.fit(child, new_item={"name": "Seal 1"}, on="2026-11-22")
    assert m._task_view(m._get(task, "Task"))["next_due"] == "2026-12-20"
    # ... and a new item above it does: the seal's own task restarts when a new pump goes in.
    seal_task = m.create_task(child, "Check the seal", 30, "days", last_done="2026-11-22")["id"]
    assert m._task_view(m._get(seal_task, "Task"))["next_due"] == "2026-12-22"
    m.remove(pump, on="2026-11-24", reason="planned")
    m.fit(pump, new_item={"name": "Pump SN3"}, on="2026-11-24")
    view = m._task_view(m._get(seal_task, "Task"))
    assert view["next_due"] == "2026-12-24" and view["on_replace"]["restarted_on"] == "2026-11-24"


def test_keep_reads_its_last_real_doing_back_without_changing_the_projection(monkeypatch):
    """No projection changes shape (that change left PROJECTION_VERSION at 5; 6 is a failure report's
    corrective actions, 7 a package's visits owed and 8 the windows it had before, 9 a last done somebody gave, Dec 2026): a fitting notes each task's last real doing
    in a new event first (task.done_before_fit). A fitting logged before that event existed: the latest
    closed work order for the task stands in."""
    from backend.maintenance.service import PROJECTION_VERSION
    from backend.services import time_zones

    assert PROJECTION_VERSION == 9
    monkeypatch.setattr(time_zones, "_now", lambda: datetime(2026, 11, 24, 8, tzinfo=timezone.utc))
    m = _m("org-restart-keep-log")
    m.today = lambda: "2026-11-24"
    pump = m.create_position("Pump")["id"]
    m.fit(pump, new_item={"name": "Pump SN1"}, on="2026-01-01")
    task = m.create_task(pump, "Clean the strainer", 30, "days", last_done="2026-11-01")["id"]
    m.set_task_on_replace(task, "keep")
    m.remove(pump, on="2026-11-20", reason="planned")
    m.fit(pump, new_item={"name": "Pump SN2"}, on="2026-11-20")
    types = [e["type"] for e in m.s.log.events(m.org)] if hasattr(m.s.log, "events") else []
    if types:
        assert types.index("task.done_before_fit") < len(types) - 1
    assert m._task_view(m._get(task, "Task"))["next_due"] == "2026-12-01"
    _rebuilds_the_same(m)
    # As an older log would leave it (no note): the latest closed work order, else not placed.
    m.s.patch_node(m.org, task, {"done_before_fit": None})
    node = m._get(task, "Task")
    assert m.restarted(node)["last_done"] is None


def test_a_fitting_is_not_a_doing_and_the_job_that_fits_it_is(monkeypatch):
    """A task that keeps its schedule shows when somebody last did it, and counts from then: a new pump alone
    isn't that day, and a job that does the task and changes the pump on it is."""
    from backend.services import time_zones

    monkeypatch.setattr(time_zones, "_now", lambda: datetime(2026, 11, 24, 8, tzinfo=timezone.utc))
    m = _m("org-fit-or-done")
    pump = m.create_position("Pump")["id"]
    m.fit(pump, new_item={"name": "Pump SN1"}, on="2026-01-01")
    task = m.create_task(pump, "Clean the strainer", 30, "days", last_done="2026-11-01")["id"]
    m.set_task_on_replace(task, "keep")
    report = m.file_failure_report(pump, "Pump tripped")["id"]

    def shown():
        view = m._task_view(m._get(task, "Task"))
        return view["last_done"], view["next_due"]

    m.today = lambda: "2026-11-20"
    action = m.propose_plan_change(report, {"task_id": task, "interval": 20, "unit": "days"})["actions"][0]["id"]
    m.make_plan_change(report, action)
    m.today = lambda: "2026-11-24"
    m.remove(pump, on="2026-11-24", reason="planned")
    m.fit(pump, new_item={"name": "Pump SN2"}, on="2026-11-24")
    assert shown() == ("2026-11-01", "2026-11-21")
    came = m.failure_report(report)["actions"][0]["plan"]["tasks"][0]
    assert (came["last_done"], came["done_since"]) == ("2026-11-01", False)
    m.today = lambda: "2026-11-28"
    job = m.open_work_order(pump, "Clean it", task_id=task)["id"]
    m.close_work_order(job, [{"kind": "replace", "new_item": {"name": "Pump SN3"}}])
    assert shown() == ("2026-11-28", "2026-12-18")
    came = m.failure_report(report)["actions"][0]["plan"]["tasks"][0]
    assert (came["last_done"], came["done_since"]) == ("2026-11-28", True)
    _rebuilds_the_same(m)


def test_a_part_changed_the_day_it_was_fitted_counts_from_then_in_a_package_too(monkeypatch):
    """A bearing changed on 8 Apr 2025 is a bearing fitted on 8 Apr 2025. Its task (every 26 months, so 8 Jun 2027 by
    its own limit) is added later with that day as its last done, on its own and then on every 3rd yearly visit."""
    from backend.services import time_zones

    monkeypatch.setattr(time_zones, "_now", lambda: datetime(2027, 7, 1, 8, tzinfo=timezone.utc))
    m = _m("org-fitted-that-day")
    m.today = lambda: "2027-05-01"
    motor = m.create_position("Motor")["id"]
    m.fit(motor, new_item={"name": "Bearing 1"}, on="2025-04-08")

    def limit(task):
        m._memo.clear()
        view = m._task_view(m._get(task, "Task"))
        return view["last_done"], view["limits"][0]["next_due"], (view.get("own_limit") or {}).get("due")

    def make(name, **kw):
        return m.create_task(motor, name, 26, "months", **{"outcome": "fixed_interval", "last_done": "2025-04-08", **kw})["id"]

    alone, given, other, never = (make("Change the bearing"), make("Change the bearing, drive end"),
                                  make("Clean the bearing housing", outcome="on_condition"),
                                  make("Change the bearing, fan end", last_done=None))
    assert limit(alone)[:2] == ("2025-04-08", "2027-06-08")
    m.create_package("Yearly outage", position_id=motor, every=1, unit="years", anchor="2026-04-08", tasks=[
        {"task_id": x, "visit_rule": "nth", "every_nth": 3} for x in (given, other, never)])
    assert limit(given) == ("2025-04-08", "2027-06-08", "2027-06-08")
    assert limit(other) == ("2025-04-08", "2027-06-08", "2027-06-08")  # somebody said so: it isn't the fitting's doing
    assert limit(never)[1:] == ("2027-06-08", "2027-06-08")  # never done: the age of the bearing there now
    _rebuilds_the_same(m)

    # The bearing fails and a new one goes in: the change counts from it, and cleaning the housing doesn't.
    m.today = lambda: "2027-07-01"
    m.remove(motor, on="2027-06-20", reason="failure")
    m.fit(motor, new_item={"name": "Bearing 2"}, on="2027-06-20")
    assert limit(given)[:2] == ("2027-06-20", "2029-08-20")
    assert limit(never)[1] == "2029-08-20"
    assert limit(other)[:2] == ("2025-04-08", "2027-06-08")
    # Told to keep its schedule, it does.
    m.set_task_on_replace(given, "keep")
    assert limit(given)[:2] == ("2025-04-08", "2027-06-08")
    _rebuilds_the_same(m)


def test_keep_after_an_older_fitting_counts_from_its_last_closed_work_order(monkeypatch):
    """A fitting logged before task.done_before_fit existed (so no note of the last real doing): a keep
    task counts from its latest closed work order on or before the fitting. Done on 5 Nov by a work order,
    a new pump fitted on 20 Nov: next due 5 Dec (30 days from the work order), not 20 Dec."""
    from backend.services import time_zones

    monkeypatch.setattr(time_zones, "_now", lambda: datetime(2026, 11, 24, 8, tzinfo=timezone.utc))
    m = _m("org-restart-keep-older")
    m.today = lambda: "2026-11-24"
    pump = m.create_position("Pump")["id"]
    m.fit(pump, new_item={"name": "Pump SN1"}, on="2026-01-01")
    task = m.create_task(pump, "Clean the strainer", 30, "days", last_done="2026-10-01")["id"]
    wo = m.open_work_order(pump, "Clean the strainer", type="preventive", task_id=task, opened="2026-11-05")
    m.close_work_order(wo["id"], [{"kind": "other"}], on="2026-11-05")
    assert m._get(task, "Task")["last_done"] == "2026-11-05"
    m.set_task_on_replace(task, "keep")
    m.remove(pump, on="2026-11-20", reason="planned")
    m.fit(pump, new_item={"name": "Pump SN2"}, on="2026-11-20")
    # As a log from before the note would leave the task: renewed by the fitting, with no note.
    m.s.patch_node(m.org, task, {"done_before_fit": None})
    node = m._get(task, "Task")
    assert node["last_done"] == "2026-11-20"
    assert m.restarted(node)["last_done"] == "2026-11-05"
    view = m._task_view(node)
    assert view["next_due"] == "2026-12-05"
    # Restart (the default) counts from the fitting instead.
    m.set_task_on_replace(task, None)
    assert m._task_view(m._get(task, "Task"))["next_due"] == "2026-12-20"


def test_3_3_restart_is_age_replacement_and_keep_is_block_replacement(setting):
    m, db, fetch = setting
    top, task = _mower(m, db)
    out = fl.node_forecast(m, fetch, "position", top, top, 12)
    line = next(x for x in out["lines"]["lines"] if x.get("task_id") == task)
    fail = next(x for x in out["lines"]["lines"] if x["kind"] == "corrective")
    assert line["on_replace"] == "restart" and line["number"] == "worked out"
    assert line["times"]["expected"] == pytest.approx(5.77, abs=0.01)
    assert fail["times"]["expected"] == pytest.approx(0.243, abs=0.002)
    assert out["lines"]["totals"]["cost"]["expected"] == pytest.approx(501, abs=2)
    assert "age replacement" in line["note"]

    m.set_task_on_replace(task, "keep")
    out = fl.node_forecast(m, fetch, "position", top, top, 12)
    line = next(x for x in out["lines"]["lines"] if x.get("task_id") == task)
    fail = next(x for x in out["lines"]["lines"] if x["kind"] == "corrective")
    assert line["number"] == "certain" and line["times"]["expected"] == 6
    assert fail["times"]["expected"] == pytest.approx(0.241, abs=0.002)
    assert out["lines"]["totals"]["cost"]["expected"] == pytest.approx(511, abs=2)


def test_a_servicing_task_shows_its_count_with_a_note(setting):
    """Greasing every 50 h on a plug run to failure (mean life about 307 h): 50 ÷ (2 × 307) ≈ 8% lost to
    replacements, so the note says the count may be about 8% lower; every 10 h, about 1.6%: one fewer for
    each replacement, half the time."""
    m, db, fetch = setting
    top, task = _mower(m, db)
    m.retire_task(task)
    grease = m.create_task(top, "Clean the plug", 10, "hours")["id"]
    out = fl.node_forecast(m, fetch, "position", top, top, 12)
    line = next(x for x in out["lines"]["lines"] if x.get("task_id") == grease)
    assert line["number"] == "certain" and line["restart_share"] == pytest.approx(10 / (2 * 307.1), rel=0.01)
    assert "about one fewer for each replacement, half the time" in line["note"]
    m.update_task(grease, interval=50)
    line = next(x for x in fl.node_forecast(m, fetch, "position", top, top, 12)["lines"]["lines"]
                if x.get("task_id") == grease)
    assert line["restart_share"] >= 0.05 and "about 8% fewer than scheduled" in line["note"]


def test_the_route(api):  # noqa: F811
    M = "/api/maintenance"
    pump = api.post(f"{M}/positions", json={"name": "Pump"}).json()
    task = api.post(f"{M}/positions/{pump['id']}/tasks", json={"name": "Change the oil", "interval": 250,
                                                               "unit": "hours"}).json()
    assert task["on_replace"]["value"] == "restart"
    r = api.patch(f"{M}/tasks/{task['id']}", json={"on_replace": "keep"})
    assert r.status_code == 200, r.text
    assert r.json()["on_replace"]["value"] == "keep"
    assert api.patch(f"{M}/tasks/{task['id']}", json={"on_replace": "maybe"}).status_code >= 400
    # The MCP and CLI twin: maintenance tasks.update on_replace.
    from backend.maintenance import mcp_tools

    assert "on_replace" in mcp_tools.TABLES["maintenance_tasks"][1]["update"][1].split()


from backend.tests.test_maintenance_rcm_api import api  # noqa: E402,F401,F811


def test_the_tree_counts_a_restarted_task_as_its_next_due_does(monkeypatch):
    """The tree's status (the overdue chips, next due) follows the restart too: a new item fitted
    above a long-overdue monthly task restarts it, so neither the task nor the tree says overdue."""
    from backend.services import time_zones

    monkeypatch.setattr(time_zones, "_now", lambda: datetime(2026, 11, 24, 8, tzinfo=timezone.utc))
    m = _m("org-restart-tree")
    m.today = lambda: "2026-11-24"
    line = m.create_position("Line")["id"]
    motor = m.create_position("Motor", parent_id=line)["id"]
    task = m.create_task(motor, "Grease", 1, "months", last_done="2020-01-01")["id"]
    status = lambda: next(p for p in m.tree_rows()["positions"] if p["id"] == motor).get("status") or {}  # noqa: E731
    assert status().get("overdue", 0) == 1 and status().get("next_due") == "2020-02-01"
    m.fit(line, new_item={"name": "Line unit"}, on="2026-11-24")
    assert m._task_view(m._get(task, "Task"))["next_due"] == "2026-12-24"
    assert status().get("overdue", 0) == 0 and status().get("next_due") == "2026-12-24"
    # Kept: the schedule runs on, overdue on both.
    m.set_task_on_replace(task, "keep")
    assert m._task_view(m._get(task, "Task"))["next_due"] == "2020-02-01"
    assert status().get("overdue", 0) == 1 and status().get("next_due") == "2020-02-01"


def test_a_task_never_done_counts_from_the_item_fitted_before_it_was_added(monkeypatch):
    # A seal fitted 8 Sep 2026; a replace-at-age task every 228 days added
    # on 12 Dec with no last done. Its interval is about the seal's age: 8 Sep + 228 days = 24 Apr 2027
    # (was 28 Jul 2027, 12 Dec + 228, counted from the day the task was added; the Explorer said
    # "not known"). Both read the same date now.
    from backend.services import time_zones

    monkeypatch.setattr(time_zones, "_now", lambda: datetime(2026, 12, 12, 8, tzinfo=timezone.utc))
    m = _m("org-restart-never-done")
    m.today = lambda: "2026-12-12"
    pump = m.create_position("Pump")["id"]
    seal = m.create_position("Mechanical seal", parent_id=pump)["id"]
    m.fit(seal, new_item={"name": "Seal SN1"}, on="2026-09-08")
    task = m.create_task(seal, "Replace the seal", 228, "days", outcome="fixed_interval")["id"]
    # Servicing work with no record still counts from the day it was added (the documented default).
    grease = m.create_task(seal, "Grease the seal housing", 228, "days")["id"]
    assert m._task_view(m._get(grease, "Task"))["next_due"] == "2027-07-28"
    view = m._task_view(m._get(task, "Task"))
    assert view["next_due"] == "2027-04-24"
    assert view["on_replace"]["restarted_on"] == "2026-09-08"
    assert view["next"]["on"] == "2027-04-24" and "after the item there was fitted" in view["next"]["basis"]
    # Kept (block replacement): no fitting counts, and with no record its date stays blank.
    m.set_task_on_replace(task, "keep")
    assert m._task_view(m._get(task, "Task"))["next"]["on"] is None
    # Done once: from then on it counts from the doing, as before (10 Dec + 228 = 26 Jul 2027).
    m.set_task_on_replace(task, None)
    m.set_last_done(task, "2026-12-10")
    assert m._task_view(m._get(task, "Task"))["next_due"] == "2027-07-26"
    _rebuilds_the_same(m)
