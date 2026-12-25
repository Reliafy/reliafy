"""Checklist lines that ask for more than a tick (checklist_answers.py): set on the task, answered on the job,
judged by the limits it was raised with, recorded as a reading where the line names one."""

from datetime import date

import pytest

from backend.maintenance import service, sync, webhook_events
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore
from backend.tests.test_maintenance_mcp import _do, _get, _ok, _session, env  # noqa: F401
from backend.tests.test_maintenance_write_access import api  # noqa: F401

ORG = "user-answers"
M = "/api/maintenance"
VIBRATION = {"text": "Vibration, drive end", "kind": "number", "unit": "mm/s", "highest": 4.5}
GUARD = {"text": "Guard bolted down", "kind": "pass_fail"}
COLOUR = {"text": "Oil colour", "kind": "choice", "choices": ["Clear", "Dark", "Milky"]}
STEPS = ["Wipe it down", VIBRATION, GUARD, COLOUR]


@pytest.fixture()
def m(monkeypatch):
    monkeypatch.setattr(service.time_zones, "today", lambda name=None: date(2026, 11, 2))
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "alex")


def _same_after_rebuild(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _logged(m, kind):
    return [e["payload"] for e in m.s.log.since(0) if e["type"] == kind]


def _pump(m, steps=STEPS):
    pump = m.create_position("Feed pump A")["id"]
    task = m.create_task(pump, "Pump check", 1, checklist=steps)
    return pump, task


def _job(m, task, pump):
    return m.open_work_order(pump, None, type="preventive", task_id=task["id"])


def test_a_task_says_what_each_line_asks_and_its_job_keeps_that(m):
    pump, task = _pump(m)
    assert task["checklist"] == ["Wipe it down", VIBRATION["text"], GUARD["text"], COLOUR["text"]]
    assert task["checklist_answers"] == [VIBRATION, GUARD, COLOUR]
    job = _job(m, task, pump)
    assert [c.get("ask") for c in job["checklist"]] == [
        None, {k: v for k, v in VIBRATION.items() if k != "text"}, {"kind": "pass_fail"},
        {k: v for k, v in COLOUR.items() if k != "text"}]
    # Changing the task later leaves the job already out as it was; the next one follows.
    m.update_task(task["id"], checklist=[{**VIBRATION, "highest": 2.8}])
    assert m.work_order(job["id"])["checklist"][1]["ask"]["highest"] == 4.5
    m.cancel_work_order(job["id"])
    assert _job(m, task, pump)["checklist"][0]["ask"]["highest"] == 2.8
    _same_after_rebuild(m)


def test_words_alone_keep_what_a_line_asks_and_a_tick_is_said(m):
    _, task = _pump(m)
    out = m.update_task(task["id"], checklist=["Check the belt", GUARD["text"], VIBRATION["text"]])
    assert out["checklist_answers"] == [GUARD, VIBRATION]
    out = m.update_task(task["id"], checklist=[{"text": GUARD["text"], "kind": "tick"}, VIBRATION["text"]])
    assert out["checklist"] == [GUARD["text"], VIBRATION["text"]] and out["checklist_answers"] == [VIBRATION]
    sent = len(_logged(m, "task.checklist_answers_set"))
    m.update_task(task["id"], checklist=[GUARD["text"], VIBRATION["text"]])  # nothing asked for changed
    assert len(_logged(m, "task.checklist_answers_set")) == sent
    assert "checklist_answers" not in m.update_task(task["id"], checklist=["Check the belt"])
    _same_after_rebuild(m)


@pytest.mark.parametrize("line, why", [
    ({"text": "A", "kind": "photo"}, "a tick, pass or fail, a number, or a choice"),
    ({"text": "A", "unit": "bar"}, "a tick, pass or fail, a number, or a choice"),
    ({"text": "A", "kind": "pass_fail", "unit": "bar"}, "unit doesn't go with pass or fail"),
    ({"text": "A", "kind": "number", "lowest": 5, "highest": 2}, "lowest is above the highest"),
    ({"text": "A", "kind": "number", "highest": "hot"}, "must be a number"),
    ({"text": "A", "kind": "choice", "choices": ["Only"]}, "between 2 and 12"),
    ({"text": "A", "kind": "choice", "choices": ["Dark", "dark"]}, "different choices"),
    ({"text": "A", "kind": "choice", "choices": ["Dark", "x" * 61]}, "at most 60"),
    ({"text": "A", "kind": "number", "point_id": "nope"}, "read by hand"),
])
def test_a_line_that_makes_no_sense_is_refused_and_nothing_is_saved(m, line, why):
    pump = m.create_position("Feed pump A")["id"]
    with pytest.raises(Invalid, match=why):
        m.create_task(pump, "Pump check", 1, checklist=[line])
    assert not _logged(m, "task.added")
    with pytest.raises(Invalid, match="own words"):
        m.create_task(pump, "Pump check", 1, checklist=["Pressure", {"text": "Pressure", "kind": "number"}])


def test_answers_are_judged_kept_changed_and_taken_back(m):
    pump, task = _pump(m)
    job = _job(m, task, pump)["id"]
    assert m.check_item(job, 0)["checklist"][0]["done"] is True  # a tick is a tick
    with pytest.raises(Invalid, match="is a tick: it takes no other answer"):
        m.check_item(job, 0, value=3)
    with pytest.raises(Invalid, match="no note of its own"):
        m.check_item(job, 0, note="Greasy")
    with pytest.raises(Invalid, match=r"asks for a number \(at most 4.5 mm/s\)"):
        m.check_item(job, 1)
    line = m.check_item(job, 1, value="7.2", note="Louder than last time")["checklist"][1]
    assert line["done"] is True and line["answer"] == {
        "value": 7.2, "ok": False, "note": "Louder than last time", "on": "2026-11-02", "reading_id": None}
    assert m.check_item(job, 1, value=4.5)["checklist"][1]["answer"]["ok"] is True  # on the limit is inside it
    assert m.check_item(job, 1, note="Checked twice")["checklist"][1]["answer"]["value"] == 4.5  # only the note
    with pytest.raises(Invalid, match="must be a number"):
        m.check_item(job, 1, value="fine")
    with pytest.raises(Invalid, match="must be a number"):
        m.check_item(job, 1, value=True)
    assert m.check_item(job, 2, value="Pass")["checklist"][2]["answer"]["value"] == "pass"
    with pytest.raises(Invalid, match="pass or fail"):
        m.check_item(job, 2, value="maybe")
    colour = m.check_item(job, 3, value="milky")["checklist"][3]["answer"]
    assert (colour["value"], colour["ok"]) == ("Milky", None)  # a choice is never a fault by itself
    sent = len(_logged(m, "work_order.line_answered"))
    m.check_item(job, 3, value="Milky")
    assert len(_logged(m, "work_order.line_answered")) == sent  # the same again: nothing new
    with pytest.raises(Invalid, match="not both"):
        m.check_item(job, 2, done=False, value="pass")
    back = m.check_item(job, 2, done=False)["checklist"][2]
    assert back["done"] is False and "answer" not in back
    _same_after_rebuild(m)
    m.close_work_order(job, [{"kind": "other"}])
    with pytest.raises(Invalid, match="already closed"):
        m.check_item(job, 2, value="pass")


def test_a_number_that_names_a_measurement_is_its_reading_typed_once(m):
    pump = m.create_position("Feed pump A")["id"]
    bearing = m.create_position("Drive bearing", parent_id=pump)["id"]
    other = m.create_position("Feed pump B")["id"]
    point = m.add_point(bearing, "Vibration", "condition", "mm/s")["id"]
    fed = m.add_point(pump, "Motor current", "condition", "A", source="automated", tag="MC1")["id"]
    elsewhere = m.add_point(other, "Vibration B", "condition", "mm/s")["id"]
    assert [p["name"] for p in m.points_for_checklist(position_id=pump)] == ["Vibration"]
    for wrong in (fed, elsewhere):
        with pytest.raises(Invalid, match="read by hand"):
            m.create_task(pump, "Check", 1, checklist=[{"text": "V", "kind": "number", "point_id": wrong}])
    with pytest.raises(Invalid, match="Vibration is in mm/s, not bar"):
        m.create_task(pump, "Check", 1, checklist=[{"text": "V", "kind": "number", "unit": "bar", "point_id": point}])
    task = m.create_task(pump, "Check", 1, checklist=[{"text": "V", "kind": "number", "highest": 4.5, "point_id": point}])
    assert task["checklist_answers"] == [{"text": "V", "kind": "number", "point_id": point, "unit": "mm/s", "highest": 4.5}]
    job = _job(m, task, pump)["id"]

    def values():
        return [r["value"] for r in m.point(point)["readings"] if r.get("status", "ok") not in ("voided", "replaced")]
    m.check_item(job, 0, value=7.2, note="By hand")
    wo = m.work_order(job)
    assert [(r["value"], r["note"]) for r in wo["readings_taken"]] == [(7.2, "By hand")]
    assert wo["checklist"][0]["answer"]["reading_id"] == wo["readings_taken"][0]["id"]
    # Answered again: the same reading, corrected; the same value again records nothing more.
    m.check_item(job, 0, value=3.1)
    m.check_item(job, 0, value=3.1, note="Settled")
    assert values() == [3.1]
    # Taken back: struck out. Answered afresh: a new reading.
    m.check_item(job, 0, done=False)
    assert values() == [] and m.work_order(job)["readings_taken"] == []
    m.check_item(job, 0, value=2.9)
    assert values() == [2.9]
    _same_after_rebuild(m)


def test_a_reading_already_there_today_isnt_recorded_twice_and_a_retired_point_doesnt_stop_the_answer(m):
    pump = m.create_position("Feed pump A")["id"]
    point = m.add_point(pump, "Vibration", "condition", "mm/s")["id"]
    task = m.create_task(pump, "Check", 1, checklist=[{"text": "V", "kind": "number", "point_id": point}])
    job = _job(m, task, pump)["id"]
    m.record_reading(point, 3.0)
    assert m.check_item(job, 0, value=3)["checklist"][0]["answer"]["reading_id"] is None
    assert len(m.point(point)["readings"]) == 1
    m.retire_point(point)
    line = m.check_item(job, 0, value=5)["checklist"][0]
    assert line["answer"]["value"] == 5 and line["answer"]["reading_id"] is None
    _same_after_rebuild(m)


def test_an_answer_can_say_the_day_it_was_given(m):
    pump = m.create_position("Feed pump A")["id"]
    point = m.add_point(pump, "Vibration", "condition", "mm/s")["id"]
    task = m.create_task(pump, "Check", 1, checklist=["Wipe it", {"text": "V", "kind": "number", "point_id": point}])
    job = _job(m, task, pump)["id"]
    m.check_item(job, 1, value=3.1, on="2026-10-30")
    assert m.work_order(job)["checklist"][1]["answer"]["on"] == "2026-10-30"
    assert [(r["value"], r["on"]) for r in m.work_order(job)["readings_taken"]] == [(3.1, "2026-10-30")]
    m.check_item(job, 0, on="2026-10-30")
    with pytest.raises(Invalid, match="can't be in the future"):
        m.check_item(job, 1, value=3, on="2099-01-01")
    with pytest.raises(Invalid, match="must be a date like"):
        m.check_item(job, 0, on="soon")
    _same_after_rebuild(m)


def test_versions_of_a_plan_say_when_a_limit_changed(m):
    pump, task = _pump(m, ["Wipe it down", VIBRATION])
    plan = m.create_plan(pump)["id"]
    m.mark_plan_version(plan, "First")
    assert m.compare_plan_versions(plan, 1)["tasks"]["changed"] == []
    m.update_task(task["id"], checklist=["Wipe it down", {**VIBRATION, "highest": 2.8}])
    [changed] = m.compare_plan_versions(plan, 1, wording=True)["tasks"]["changed"]
    [steps] = changed["fields"]
    assert steps["field"] == "steps"
    assert "Vibration, drive end: a number (at most 4.5 mm/s)" in str(steps) and "at most 2.8 mm/s" in str(steps)


def test_a_line_that_failed_offers_one_repair_job_and_never_raises_it_by_itself(m):
    pump, task = _pump(m)
    job = _job(m, task, pump)
    assert job["follow_ups"] == []
    m.check_item(job["id"], 3, value="Milky")
    wo = m.check_item(job["id"], 1, value=7.2, note="Bearing sounds dry")
    assert [w["id"] for w in m.work_orders()] == [job["id"]]
    [found] = wo["follow_ups"]
    assert (found["index"], found["subject"]["id"], found["work_order"]) == (1, pump, None)
    assert found["job"] == {"title": "Fix Feed pump A: Vibration, drive end", "notes": (
        f"Raised from work order #{job['number']}: “Vibration, drive end” was 7.2 mm/s (should be at most 4.5 mm/s). "
        "Bearing sounds dry")}
    with pytest.raises(Invalid, match="Close this one first"):
        m.raise_follow_up(job["id"], "check:nope")
    repair = m.raise_follow_up(job["id"], found["key"])  # while the job is still open
    assert (repair["type"], repair["already_raised"], repair["raised_from"]["id"]) == ("corrective", False, job["id"])
    assert m.raise_follow_up(job["id"], found["key"])["already_raised"] is True
    # The line says which job; putting the answer right doesn't lose it, and closing doesn't offer it again.
    wo = m.check_item(job["id"], 1, value=3)
    assert wo["follow_ups"] == [] and wo["checklist"][1]["work_order"]["id"] == repair["id"]
    m.check_item(job["id"], 1, value=6)
    m.check_item(job["id"], 2, value="fail")
    wo = m.close_work_order(job["id"], [{"kind": "inspect", "finding": "ok"}])
    assert [(f["index"], bool(f["work_order"])) for f in wo["follow_ups"]] == [(1, True), (2, False)]
    assert "Guard bolted down” failed." in wo["follow_ups"][1]["job"]["notes"]
    _same_after_rebuild(m)


def test_nothing_is_offered_for_a_line_whose_position_was_repaired_on_the_job(m):
    pump, task = _pump(m)
    job = _job(m, task, pump)["id"]
    m.check_item(job, 2, value="fail")
    assert m.close_work_order(job, [{"kind": "repair", "notes": "New bolts"}])["follow_ups"] == []


def test_on_a_package_visit_the_steps_ask_and_the_finding_is_where_the_task_is(m):
    pump, task = _pump(m)
    seal = m.create_position("Seal", parent_id=pump)["id"]
    leak = m.create_task(seal, "Look at the seal", 1, checklist=[{"text": "Drips a minute", "kind": "number", "highest": 10}])
    m.create_package("Monthly visit", position_id=pump, every=1, unit="months", anchor="2026-11-09",
                     tasks=[{"task_id": x["id"]} for x in (task, leak)])
    [job] = m.generate(30)["work_orders"]
    wo = m.work_order(job["id"])
    at = next(i for i, c in enumerate(wo["checklist"]) if c["text"] == "Drips a minute")
    assert wo["checklist"][at]["step"] is True and wo["checklist"][at]["ask"] == {"kind": "number", "highest": 10}
    wo = m.check_item(job["id"], at, value=25)
    assert wo["follow_ups"][0]["subject"] == {"kind": "position", "id": seal, "name": "Seal"}
    # A plan change that only changes what a step asks reaches a visit nobody has started.
    m.check_item(job["id"], at, done=False)
    draft = m.open_draft("Tighter", [{"do": "tasks.update", "args": {
        "task_id": leak["id"], "checklist": [{"text": "Drips a minute", "kind": "number", "highest": 5}]}}], reason="Audit")
    [touched] = m.preview_draft(draft["id"])["jobs"]
    assert [(x["name"], x["what"]) for x in touched["changed"]] == [("Look at the seal", ["steps"])]
    m.issue_draft(draft["id"])
    assert m.work_order(job["id"])["checklist"][at]["ask"]["highest"] == 5
    _same_after_rebuild(m)


def test_a_task_of_its_own_takes_a_changed_ask_too(m):
    pump, task = _pump(m, [VIBRATION])
    job = _job(m, task, pump)["id"]
    draft = m.open_draft("Tighter", [{"do": "tasks.update", "args": {
        "task_id": task["id"], "checklist": [{**VIBRATION, "highest": 2.8}]}}], reason="Audit")
    m.issue_draft(draft["id"])
    assert m.work_order(job)["checklist"][0]["ask"]["highest"] == 2.8
    _same_after_rebuild(m)


def test_a_copy_of_a_position_asks_the_same_without_the_measurement(m):
    pump = m.create_position("Feed pump A")["id"]
    point = m.add_point(pump, "Vibration", "condition", "mm/s")["id"]
    m.create_task(pump, "Check", 1, checklist=[{**VIBRATION, "point_id": point}, GUARD])
    copy = m.copy_position(pump, "Feed pump B")["id"]
    [task] = m.position(copy)["tasks"]
    assert task["checklist_answers"] == [VIBRATION, GUARD]
    _same_after_rebuild(m)


def test_a_workspace_that_asks_for_ticks_only_is_as_it_was(m):
    """No new event: a checklist of words reads, ticks and closes as before. A tick has its day (who_did.py), and
    nothing of an answer."""
    pump, task = _pump(m, ["Wipe it down", "Tighten the guard"])
    assert "checklist_answers" not in task
    job = _job(m, task, pump)
    assert job["checklist"] == [{"text": "Wipe it down", "done": False}, {"text": "Tighten the guard", "done": False}]
    wo = m.check_item(job["id"], 0)
    assert wo["checklist"][0] == {"text": "Wipe it down", "done": True, "done_on": "2026-11-02"} and wo["follow_ups"] == []
    m.check_item(job["id"], 0, False)
    assert m.close_work_order(job["id"], [{"kind": "other"}])["status"] == "closed"
    assert not {"task.checklist_answers_set", "work_order.line_answered"} & {e["type"] for e in m.s.log.since(0)}
    closed = next(e for e in m.s.log.since(0) if e["type"] == "work_order.closed")
    [event] = webhook_events.of_logged({**closed, "id": "logged-1", "at": "t"})
    assert "answers" not in webhook_events.body(m, {"id": ORG, "name": "W"}, event)["data"]["work_order"]


def test_the_closed_webhook_and_the_export_carry_the_answers(m):
    from backend.maintenance import export_all

    pump, task = _pump(m)
    job = _job(m, task, pump)["id"]
    m.check_item(job, 1, value=7.2, note="Loud")
    m.close_work_order(job, [{"kind": "other"}])
    closed = next(e for e in m.s.log.since(0) if e["type"] == "work_order.closed")
    [event] = webhook_events.of_logged({**closed, "id": "logged-1", "at": "t"})
    assert webhook_events.body(m, {"id": ORG, "name": "W"}, event)["data"]["work_order"]["answers"] == [
        {"text": VIBRATION["text"], "value": 7.2, "unit": "mm/s", "ok": False, "note": "Loud"}]
    lines = [r for r in export_all._order_lines(export_all.Reader(m)) if r["line"] == 2]
    assert [(r["value"], r["unit"], r["should_be"], r["all_right"], r["note"]) for r in lines] == [
        (7.2, "mm/s", "at most 4.5 mm/s", False, "Loud")]


def test_by_the_api_a_view_only_member_reads_and_cant_answer(api):  # noqa: F811
    from backend.services.access import AccessCtx, get_access

    c = api["client"]
    pump = c.post(f"{M}/positions", json={"name": "Feed pump A"}).json()["id"]
    task = c.post(f"{M}/positions/{pump}/tasks", json={"name": "Check", "interval": 1, "checklist": STEPS}).json()
    job = c.post(f"{M}/work-orders", json={"position_id": pump, "task_id": task["id"], "type": "preventive"}).json()["id"]
    line = f"{M}/work-orders/{job}/checklist/1"
    out = c.post(line, json={"value": 9, "note": "Loud"})
    assert out.status_code == 200 and out.json()["checklist"][1]["answer"]["ok"] is False
    assert c.get(f"{M}/checklist-points", params={"task_id": task["id"]}).json() == {"points": []}
    assert c.post(line, json={"value": "loud"}).status_code == 422
    uid = api["user"]["uid"]
    api["app"].dependency_overrides[get_access] = lambda: AccessCtx(
        user=api["user"], uid=uid, workspace="personal", write_owner=uid, read_owners=[uid], list_owners=[uid],
        frozen=False, member_view_only=True)
    assert c.post(line, json={"value": 2}).status_code == 402
    assert c.get(f"{M}/work-orders/{job}").json()["checklist"][1]["answer"]["value"] == 9
    api["app"].dependency_overrides.pop(get_access)


def test_by_a_device_that_was_offline(m):
    pump, task = _pump(m)
    job = _job(m, task, pump)["id"]
    needs, extra, run = sync.COMMANDS["work_orders.check"]
    assert {"value", "note"} <= set(extra)
    out = run(m, {"work_order_id": job, "index": 1, "value": 7.2, "note": "Loud"}, {})
    assert out["checklist"][1]["answer"]["ok"] is False


def test_with_work_orders_off_theres_no_job_to_answer(m):
    pump, task = _pump(m)
    job = _job(m, task, pump)["id"]
    m.set_work_orders(False)
    with pytest.raises(Invalid, match="work orders"):
        m.check_item(job, 1, value=2)
    assert m.update_task(task["id"], checklist=[GUARD])["checklist_answers"] == [GUARD]  # the plan can still say


def test_by_the_tool(env):  # noqa: F811
    async def flow(client):
        pump = _ok(await _do(client, "maintenance", "positions.create", name="Feed pump A"))["id"]
        task = _ok(await _do(client, "maintenance", "tasks.create", position_id=pump, name="Check", interval=1,
                             checklist=STEPS))
        assert task["checklist_answers"][0] == VIBRATION
        job = _ok(await _do(client, "maintenance", "work_orders.open", title="Check", position_id=pump, task_id=task["id"],
                            type="preventive"))["id"]
        out = _ok(await _do(client, "maintenance", "work_orders.check", work_order_id=job, index=1, value=7.2))
        assert out["checklist"][1]["answer"]["ok"] is False
        out = _ok(await _do(client, "maintenance", "work_orders.check", work_order_id=job, index=2, value="fail"))
        assert out["follow_ups"][1]["index"] == 2
        return _ok(await _get(client, "work_order", job))
    assert _session(env["token"], flow)["checklist"][2]["answer"]["value"] == "fail"
