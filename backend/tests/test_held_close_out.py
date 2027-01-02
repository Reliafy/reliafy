"""A close somebody has to agree to, with what the job found: the answers on its checklist, how long the asset
was stopped, and why it failed. All made once, on the last yes, and dated the day it was sent. Made-up plant."""

from datetime import date, datetime

import pytest

from backend.maintenance import service
from backend.maintenance.approvals.gate import Held
from backend.tests.approvals_support import Crew, on_the_app, sent

M, API = "/api/maintenance", "/api/v1/maintenance"
SENT, SAID_YES = "2027-01-03", "2027-01-06"
OURS = ("work_order.line_answered", "reading.added", "stop.added", "action.recorded", "action.cause_set",
        "work_order.closed")


@pytest.fixture()
def web(monkeypatch):
    yield from on_the_app(monkeypatch)


def _set(monkeypatch, day) -> None:
    monkeypatch.setattr(service.time_zones, "today", lambda name=None: date.fromisoformat(day()))
    monkeypatch.setattr(service.time_zones, "now", lambda: datetime.fromisoformat(f"{day()}T09:00+00:00"))


@pytest.fixture()
def clock(monkeypatch):
    day = {"today": SENT}
    _set(monkeypatch, lambda: day["today"])
    return day


def _job(m) -> dict:
    """A repair on a pump, its checklist asking for a pass or fail and for a number that's a reading too."""
    pump = m.create_position("Feed pump")["id"]
    felt = m.add_point(pump, "Vibration", "condition", "mm/s")["id"]
    task = m.create_task(pump, "Overhaul the seal", 1, "years", last_done="2026-01-02", checklist=[
        "Isolated", {"text": "Seal dry", "kind": "pass_fail"},
        {"text": "Vibration", "kind": "number", "unit": "mm/s", "highest": 4.5, "point_id": felt}])["id"]
    job = m.open_work_order(pump, "Fix the seal", type="corrective", task_id=task)["id"]
    return {"pump": pump, "point": felt, "task": task, "job": job}


def _close(job: str) -> dict:
    return {"work_order_id": job, "actions": [
        {"kind": "repair", "failure_mode": "Seal leaking", "cause": "wear", "notes": "Repacked"}], "notes": "Done"}


def _as_it_ended(web, plant: dict, approval: str) -> None:
    m = web.m()
    wo = m.work_order(plant["job"])
    assert (wo["status"], wo["closed"]) == ("closed", SENT)
    dry, felt = (c["answer"] for c in wo["checklist"][1:])
    assert (dry["value"], dry["on"], felt["value"], felt["ok"], felt["on"]) == ("fail", SENT, 7.2, False, SENT)
    [reading] = [r for r in m.s.nodes(m.org, "Reading") if not r.get("voided")]
    assert (reading["value"], reading["on"]) == (7.2, SENT)
    [stop] = wo["stops"]
    assert (stop["day"], stop["hours"], stop["planned"]) == (SENT, 3, False)
    [done] = wo["actions"]
    assert (done["kind"], done["cause"]) == ("repair", "wear")
    # Once each, whoever says yes and however often.
    flat = [t for t, p in web.events() for t in ([e["type"] for e in p["events"]] if t == "plan_draft.issued" else [t])]
    assert [flat.count(t) for t in OURS] == [2, 1, 1, 1, 1, 1]
    again = web.call("POST", f"{M}/approvals/{approval}/answer", "eli", {"answer": "approve"})
    assert again.status_code != 200
    before = web.store.snapshot()
    web.store.rebuild()
    assert web.store.snapshot() == before


def test_a_batch_that_answers_stops_and_closes_waits_whole_and_is_made_once(web, clock):
    plant = _job(web.m())
    web.rule("close_job")
    web.tools_in_the_team()
    job, bearer = plant["job"], web.token("alex")
    changes = [
        {"do": "work_orders.check", "args": {"work_order_id": job, "index": 0}},
        {"do": "work_orders.check", "args": {"work_order_id": job, "index": 1, "value": "fail", "note": "Weeping"}},
        {"do": "work_orders.check", "args": {"work_order_id": job, "index": 2, "value": 7.2}},
        {"do": "stops.add", "args": {"work_order_id": job, "hours": 3}},
        {"do": "work_orders.close", "args": _close(job)}]
    before = web.events()
    r = web.call("POST", f"{API}/apply", "alex", {"operations": changes, "dry_run": False}, bearer=bearer)
    assert r.status_code == 409 and r.json()["needs_approval"]["kind"] == "close_job", r.text
    assert web.events() == before
    r = web.call("POST", f"{API}/approvals.send", "alex", {"changes": changes, "reason": "Back in use tonight"}, bearer=bearer)
    assert r.status_code == 202, r.text
    asked = r.json()["sent_for_approval"]
    # Until the yes, the job is as it was: nothing answered, nothing stopped.
    wo = web.m().work_order(job)
    assert (wo["status"], wo["stops"], [c.get("answer") for c in wo["checklist"]]) == ("open", [], [None] * 3)
    clock["today"] = SAID_YES
    r = web.call("POST", f"{M}/approvals/{asked['id']}/answer", "eli", {"answer": "approve"})
    assert r.status_code == 200 and r.json()["done"] is True, r.text
    _as_it_ended(web, plant, asked["id"])


def test_on_the_app_the_answers_and_the_stop_are_saved_as_theyre_given_and_the_cause_waits_with_the_close(web, clock):
    plant = _job(web.m())
    web.rule("close_job")
    job = plant["job"]
    lines = f"{M}/work-orders/{job}/checklist"
    # Work carries on: no rule holds these.
    for index, body in enumerate(({}, {"value": "fail", "note": "Weeping"}, {"value": 7.2})):
        assert web.call("POST", f"{lines}/{index}", "alex", body).status_code == 200
    assert web.call("POST", f"{M}/stops", "alex", {"work_order_id": job, "hours": 3}).status_code == 200
    body = {k: v for k, v in _close(job).items() if k != "work_order_id"}
    held = web.call("POST", f"{M}/work-orders/{job}/close", "alex", body)
    assert held.status_code == 409 and held.json()["needs_approval"]["kind"] == "close_job"
    r = web.call("POST", f"{M}/work-orders/{job}/close", "alex", body, headers={"X-Approval": "send"})
    assert r.status_code == 202, r.text
    asked = r.json()["sent_for_approval"]
    wo = web.m().work_order(job)
    assert (wo["status"], wo["actions"], len(wo["stops"])) == ("open", [], 1)
    clock["today"] = SAID_YES
    r = web.call("POST", f"{M}/approvals/{asked['id']}/answer", "eli", {"answer": "approve"})
    assert r.status_code == 200 and r.json()["done"] is True, r.text
    _as_it_ended(web, plant, asked["id"])


def test_what_a_checklist_asks_for_is_a_plan_change(web, clock):
    plant = _job(web.m())
    web.rule("plan_change")
    path = f"{M}/tasks/{plant['task']}"
    looser = {"checklist": ["Isolated", {"text": "Seal dry", "kind": "pass_fail"},
                            {"text": "Vibration", "kind": "number", "unit": "mm/s", "highest": 9, "point_id": plant["point"]}]}
    r = web.call("PATCH", path, "alex", looser)
    assert r.status_code == 409 and r.json()["needs_approval"]["says"] == ["“Overhaul the seal”: steps changed"], r.text
    r = web.call("PATCH", path, "alex", looser, headers={"X-Approval": "send"})
    assert r.status_code == 202
    assert web.m().explain_task(plant["task"])["task"]["checklist_answers"][1]["highest"] == 4.5
    r = web.call("POST", f"{M}/approvals/{r.json()['sent_for_approval']['id']}/answer", "eli", {"answer": "approve"})
    assert r.json()["done"] is True, r.text
    assert web.m().explain_task(plant["task"])["task"]["checklist_answers"][1]["highest"] == 9


def test_a_stop_and_an_answer_alone_never_wait(monkeypatch):
    crew = Crew(monkeypatch, ("Alex", "Dana", "Eli", "Fay"), today=SENT)
    _set(monkeypatch, lambda: crew.day)
    plant = _job(crew.acting("alex"))
    crew.rule(["close_job", "plan_change"], [(["eli", "fay"], "any")])
    alex = crew.on("alex")
    stop = alex.add_stop(plant["pump"], hours=2)
    alex.update_stop(stop["id"], hours=4)
    alex.remove_stop(stop["id"])
    alex.check_item(plant["job"], 1, value="pass")
    args = {k: v for k, v in _close(plant["job"]).items() if k != "work_order_id"}
    with pytest.raises(Held):
        alex.close_work_order(plant["job"], **args)
    r = sent(lambda: alex.close_work_order(plant["job"], **args))
    crew.day = SAID_YES
    assert crew.on("eli").answer_approval(r["id"], "approve")["done"] is True
    assert alex.work_order(plant["job"])["closed"] == SENT
    crew.same_after_rebuild()
