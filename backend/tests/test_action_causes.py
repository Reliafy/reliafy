"""Why something failed, said at the close (action_causes.py): optional, from the failure reports' own list."""

from datetime import date

import pytest

from backend.maintenance import service, webhook_events
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore
from backend.tests.test_maintenance_export_all import as_json


@pytest.fixture()
def m(monkeypatch):
    monkeypatch.setattr(service.time_zones, "today", lambda name=None: date(2026, 11, 21))
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-causes", "alex")


def _job(m, **more):
    pump = m.create_position("Feed pump A")["id"]
    m.fit(pump, new_item={"name": "Pump 17"}, on="2026-01-10")
    return pump, m.open_work_order(pump, "Seal leaking", type="corrective", **more)["id"]


@pytest.mark.parametrize("action", [
    {"kind": "repair"}, {"kind": "replace", "reason": "failure", "new_item": {"name": "Pump 18"}},
    {"kind": "replace", "failure_mode_text": "Seal worn", "new_item": {"name": "Pump 18"}},
    {"kind": "inspect", "finding": "found_failed"}, {"kind": "inspect", "finding": "degraded"}])
def test_what_failed_can_say_why(m, action):
    _, job = _job(m)
    closed = m.close_work_order(job, [{**action, "cause": "installation"}])
    assert closed["actions"][0]["cause"] == "installation"
    [event] = [e for e in m.s.log.since(0) if e["type"] == "work_order.closed"]
    [sent] = webhook_events.of_logged({**event, "id": "e1", "at": "t"})
    assert webhook_events.body(m, {"id": "w", "name": "W"}, sent)["data"]["work_order"]["actions"][0]["cause"] == "installation"
    assert as_json(m)["work_done"][0]["cause"] == "installation"
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


@pytest.mark.parametrize(("action", "why"), [
    ({"kind": "repair", "cause": "gremlins"}, "one of design"),
    ({"kind": "other", "cause": "wear"}, "goes with a repair"),
    ({"kind": "inspect", "finding": "ok", "cause": "wear"}, "goes with a repair"),
    ({"kind": "replace", "new_item": {"name": "Pump 18"}, "cause": "wear"}, "goes with a repair")])
def test_a_cause_that_says_nothing_is_refused_and_nothing_is_saved(m, action, why):
    pump, job = _job(m)
    with pytest.raises(Invalid, match=why):
        m.close_work_order(job, [action])
    assert m.work_order(job)["status"] == "open" and m.position(pump)["fitted"]["item"]["name"] == "Pump 17"


def test_a_visits_problem_can_say_why_and_a_job_closed_without_one_is_as_it_was(m):
    pump, job = _job(m)
    closed = m.close_work_order(job, [{"kind": "repair"}])
    assert closed["actions"][0]["cause"] is None
    assert not [e for e in m.s.log.since(0) if e["type"] == "action.cause_set"]
    look = m.create_task(pump, "Look for leaks", 1, outcome="on_condition")["id"]
    m.create_package("Monthly", position_id=pump, every=1, unit="months", anchor="2026-11-28", tasks=[look])
    [visit] = m.generate(14)["work_orders"]
    finding = {"kind": "inspect", "finding": "found_failed", "notes": "Dripping"}
    with pytest.raises(Invalid, match="one of design"):
        m.mark_line(visit["id"], look, "problem", finding={**finding, "cause": "gremlins"})
    m.mark_line(visit["id"], look, "problem", finding={**finding, "cause": "wear"})
    assert m.close_work_order(visit["id"])["actions"][0]["cause"] == "wear"
