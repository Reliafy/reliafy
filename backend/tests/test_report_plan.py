"""A corrective action that changes the plan: a proposal kept on a failure report's action, made with the
change's own operation, and what came of it read back (backend/maintenance/report_plan.py)."""

import pytest

from backend.maintenance.core.errors import Invalid
from backend.maintenance.projectors.registry import PROJECTORS
from backend.maintenance.service import Maintenance
from backend.maintenance.store import GraphStore

TODAY = "2026-12-23"
WEEKLY = {"name": "Look for a leak", "outcome": "on_condition", "interval": 1, "unit": "weeks"}


@pytest.fixture()
def x():
    m = Maintenance(GraphStore(":memory:", PROJECTORS), "org", "tester", as_of=TODAY, limited=False)
    pump = m.create_position("Feed pump")["id"]
    seal = m.add_failure_mode(pump, "Seal leaks")["id"]
    m.decide_failure_mode(seal, "operational", {"outcome": "fixed_interval", "task": "Replace the seal",
                                                "interval": 12, "interval_unit": "months"})
    task = m._mode_tasks(seal)[0]["id"]
    report = m.file_failure_report(pump, "Seal leaked on start-up", failure_mode_id=seal)["id"]
    return {"m": m, "pump": pump, "seal": seal, "task": task, "report": report}


def _rebuilds_the_same(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _plan(report, i=-1):
    return report["actions"][i]["plan"]


def test_a_new_interval_is_proposed_then_made(x):
    m = x["m"]
    r = m.propose_plan_change(x["report"], {"task_id": x["task"], "interval": 6, "unit": "months"}, owner="Priya",
                              due="2027-01-15", by="Sam")
    action, plan = r["actions"][0], _plan(r)
    assert (action["what"], action["owner"], action["due"]) == ("Replace the seal: every 6 months", "Priya", "2027-01-15")
    assert (plan["label"], plan["state"], plan["from"], plan["to"]) == (
        "A new interval", "proposed", "every 12 months", "every 6 months")
    assert m._get(x["task"], "Task")["interval"] == 12  # nothing in the plan yet
    r = m.make_plan_change(x["report"], action["id"], by="Ana")
    plan = _plan(r)
    assert plan["state"] == "made" and (plan["made"]["on"], plan["made"]["by"]) == (TODAY, "Ana")
    assert plan["tasks"] == [{"id": x["task"], "name": "Replace the seal", "how_often": "every 6 months",
                              "last_done": None, "done_since": False, "retired": False}]
    assert m._get(x["task"], "Task")["interval"] == 6
    assert [h["change"] for h in r["history"]] == [
        "Reported", "Action added: Replace the seal: every 6 months",
        "Plan change proposed: Replace the seal: every 6 months", "Plan changed: Replace the seal: every 6 months"]
    assert r["actions"][0]["status"] == "open"  # marking it done stays the person's
    _rebuilds_the_same(m)


def test_what_came_of_it_follows_the_task(x):
    m = x["m"]
    r = m.propose_plan_change(x["report"], {"task_id": x["task"], "interval": 6, "unit": "months"})
    m.make_plan_change(x["report"], r["actions"][0]["id"])
    m.set_last_done(x["task"], TODAY)
    assert not _plan(m.failure_report(x["report"]))["tasks"][0]["done_since"]  # that day: before or after isn't known
    m.as_of = "2027-07-01"
    m._memo.clear()
    m.set_last_done(x["task"], "2027-06-23")
    m.update_task(x["task"], interval=4, unit="months")
    now = _plan(m.failure_report(x["report"]))["tasks"][0]
    assert (now["how_often"], now["last_done"], now["done_since"]) == ("every 4 months", "2027-06-23", True)
    m.retire_task(x["task"], "Pump gone")
    assert _plan(m.failure_report(x["report"]))["tasks"][0]["retired"] is True


def test_a_new_task_on_an_action_that_was_there(x):
    m = x["m"]
    a = m.add_corrective_action(x["report"], "Catch it earlier", by="Sam")["actions"][0]["id"]
    r = m.propose_plan_change(x["report"], {"failure_mode_id": x["seal"], "add_task": WEEKLY}, action_id=a)
    assert len(r["actions"]) == 1 and r["actions"][0]["what"] == "Catch it earlier"
    assert _plan(r)["to"] == "Look for a leak, every week" and len(m._mode_tasks(x["seal"])) == 1
    r = m.make_plan_change(x["report"], a)
    assert [t["name"] for t in _plan(r)["tasks"]] == ["Look for a leak"]  # the one it added, not the one there
    assert {t["name"] for t in m._mode_tasks(x["seal"])} == {"Replace the seal", "Look for a leak"}
    _rebuilds_the_same(m)


def test_a_new_decision(x):
    m = x["m"]
    r = m.propose_plan_change(x["report"], {"failure_mode_id": x["seal"], "decision": {
        "outcome": "rtf", "rtf_basis": "uneconomic"}}, what="Stop replacing it")
    assert (_plan(r)["from"], _plan(r)["to"]) == ("Replace the seal, every 12 months", "Run to failure")
    r = m.make_plan_change(x["report"], r["actions"][0]["id"])
    assert _plan(r)["tasks"] == [] and m._get(x["task"], "Task")["retired"]
    monday = {"kind": "yearly", "every": 1, "month": 9, "weekday": "Monday", "nth": 1}
    r = m.propose_plan_change(x["report"], {"failure_mode_id": x["seal"], "decision": {
        "outcome": "fixed_interval", "task": "Replace the seal", "rule": monday}})
    assert _plan(r)["to"] == "Replace the seal, the first Monday of September, every year"
    r = m.make_plan_change(x["report"], r["actions"][-1]["id"])
    assert _plan(r)["tasks"][0]["how_often"] == "the first Monday of September, every year"
    _rebuilds_the_same(m)


def test_what_it_touches_reads_from_the_proposal(x):
    m = x["m"]
    r = m.propose_plan_change(x["report"], {"failure_mode_id": x["seal"], "add_task": WEEKLY})
    out = m.task_impact(changes=[_plan(r)["change"]])
    assert [(t["task"]["name"], t["what"]) for t in out["tasks"]] == [("Look for a leak", "new")]


def test_a_proposal_can_be_changed_or_taken_back_until_its_made(x):
    m = x["m"]
    r = m.propose_plan_change(x["report"], {"task_id": x["task"], "interval": 6, "unit": "months"})
    a = r["actions"][0]["id"]
    r = m.propose_plan_change(x["report"], {"task_id": x["task"], "interval": 9, "unit": "months"}, action_id=a)
    assert len(r["actions"]) == 1 and _plan(r)["to"] == "every 9 months"
    r = m.withdraw_plan_change(x["report"], a)
    assert "plan" not in r["actions"][0] and r["actions"][0]["status"] == "open"
    with pytest.raises(Invalid, match="doesn't propose a change"):
        m.make_plan_change(x["report"], a)
    m.propose_plan_change(x["report"], {"task_id": x["task"], "interval": 9, "unit": "months"}, action_id=a)
    m.make_plan_change(x["report"], a)
    for again in (lambda: m.make_plan_change(x["report"], a), lambda: m.withdraw_plan_change(x["report"], a),
                  lambda: m.propose_plan_change(x["report"], {"task_id": x["task"], "interval": 3}, action_id=a)):
        with pytest.raises(Invalid, match="made"):
            again()
    _rebuilds_the_same(m)


@pytest.mark.parametrize("change, says", [
    ({}, "Say what changes"),
    ({"task_id": "TASK", "every": 6}, "doesn't take every"),
    ({"task_id": "TASK", "interval": 12, "unit": "months"}, "already: nothing would change"),
    ({"task_id": "TASK", "retire": True}, "decide its failure mode again"),
    ({"task_id": "TASK", "interval": 6, "package": {"do": "own"}}, "doesn't take package"),
    ({"task_id": "TASK", "interval": 0}, "."),
    ({"add_task": WEEKLY}, "which failure mode"),
    ({"failure_mode_id": "MODE", "add_task": {**WEEKLY, "cadence": "weekly"}}, "doesn't take cadence"),
    ({"failure_mode_id": "MODE", "add_task": {**WEEKLY, "outcome": "failure_finding"}}, "hidden"),
    ({"task_id": "OTHER", "interval": 6}, "isn't at the report's position")])
def test_what_the_plan_would_refuse_is_never_kept(x, change, says):
    m = x["m"]
    other = m.create_task(m.create_position("Fan")["id"], "Grease the bearings", 3, "months")["id"]
    ids = {"TASK": x["task"], "MODE": x["seal"], "OTHER": other}
    change = {k: ids.get(v, v) if isinstance(v, str) else v for k, v in change.items()}
    before = m.failure_report(x["report"])
    with pytest.raises(Invalid, match=says):
        m.propose_plan_change(x["report"], change)
    assert m.failure_report(x["report"]) == before


def test_a_closed_action_or_report_takes_none(x):
    m = x["m"]
    change = {"task_id": x["task"], "interval": 6, "unit": "months"}
    a = m.propose_plan_change(x["report"], change)["actions"][0]["id"]
    m.update_corrective_action(x["report"], a, status="dropped")
    with pytest.raises(Invalid, match="is dropped. Reopen it"):
        m.propose_plan_change(x["report"], change, action_id=a)
    with pytest.raises(Invalid, match="is dropped. Reopen it"):
        m.make_plan_change(x["report"], a)
    m.set_failure_report_status(x["report"], "rejected", "A test")
    with pytest.raises(Invalid, match="Reopen it first"):
        m.propose_plan_change(x["report"], change)


def test_a_task_retired_since_is_said(x):
    m = x["m"]
    r = m.propose_plan_change(x["report"], {"task_id": x["task"], "interval": 6, "unit": "months"})
    assert not _plan(r)["gone"]
    m.retire_task(x["task"], "")
    assert _plan(m.failure_report(x["report"]))["gone"] is True
