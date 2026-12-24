"""Moving visits, working days, returning to service and spreading first dates, over REST and MCP: the
same answers, who may, and what's refused. All synthetic data."""

from datetime import date, timedelta

import pytest

from backend.tests.test_maintenance_mcp import _do, _get, _ok, _session, env  # noqa: F401
from backend.tests.test_maintenance_write_access import UID, api  # noqa: F401

M = "/api/maintenance"


def _on(days):
    return (date.today() + timedelta(days=days)).isoformat()


def _pump(client, **more):
    pump = client.post(f"{M}/positions", json={"name": "Pump 1"}).json()["id"]
    task = client.post(f"{M}/positions/{pump}/tasks", json={
        "name": "Check", "interval": 10, "unit": "days", "last_done": _on(-5), **more}).json()
    return pump, task["id"]


def test_defer_skip_and_put_back_over_rest(api):  # noqa: F811
    c = api["client"]
    pump, tid = _pump(c)
    seen = c.get(f"{M}/visits/{tid}").json()
    assert seen["can"] and seen["due"] == _on(5) and seen["settings"]["notice_default"] == 14
    bad = c.post(f"{M}/visits/{tid}/defer", json={"to": _on(8)})
    assert bad.status_code == 422 and "reason is required" in bad.json()["detail"]
    out = c.post(f"{M}/visits/{tid}/defer", json={"to": _on(8), "reason": "Parts"}).json()
    assert out["due"] == _on(8) and out["deferrals"][0]["by"]  # who: the signed-in user, never the request's
    c.post(f"{M}/visits/{tid}/defer", json={"to": _on(9), "reason": "Parts", "by": "someone else"})
    assert {d["by"] for d in c.get(f"{M}/visits/{tid}").json()["deferrals"]} == {out["deferrals"][0]["by"]}
    assert c.post(f"{M}/visits/{tid}/put-back").json()["due"] == _on(8)
    assert c.post(f"{M}/visits/{tid}/skip", json={"reason": "Off"}).json()["due"] == _on(15)
    history = c.get(f"{M}/visits/{tid}/history").json()
    assert history["skipped"] == 1 and history["visits"][0]["original_due"] == _on(5)
    assert history["visits"][0]["by_name"]  # by name, not only by id
    assert c.get(f"{M}/visits/nope").status_code == 404 and c.post(f"{M}/visits/nope/skip", json={}).status_code == 404


def test_a_finished_job_and_a_paused_task_still_say_what_there_is(api):  # noqa: F811
    c = api["client"]
    pump, tid = _pump(c)
    job = c.post(f"{M}/work-orders", json={"type": "preventive", "task_id": tid, "due": _on(5)}).json()["id"]
    c.post(f"{M}/visits/{job}/defer", json={"to": _on(7), "reason": "Parts"})
    c.post(f"{M}/work-orders/{job}/close", json={"actions": [{"kind": "other", "position_id": pump}]})
    seen = c.get(f"{M}/visits/{job}").json()
    assert seen["can"] is False and "closed" in seen["why"]
    assert seen["record"]["in_window"] is True and seen["record"]["deferrals"][0]["reason"] == "Parts"
    assert "by_name" in seen["record"]["deferrals"][0]
    c.post(f"{M}/positions/{pump}/out-of-service", json={"reason": "Rebuild"})
    seen = c.get(f"{M}/visits/{tid}").json()
    assert seen["can"] is False and "out of service" in seen["why"] and seen["settings"]["notice_default"] == 14


def test_a_planned_visits_due_date_goes_later_only_by_defer_over_rest(api):  # noqa: F811
    c = api["client"]
    pump, tid = _pump(c)
    job = c.post(f"{M}/work-orders", json={"type": "preventive", "task_id": tid, "due": _on(5)}).json()
    fix = c.post(f"{M}/work-orders", json={"position_id": pump, "title": "Fix the leak", "due": _on(5)}).json()
    assert (job["is_visit"], fix["is_visit"]) == (True, False)
    bad = c.patch(f"{M}/work-orders/{job['id']}", json={"due": _on(8), "title": "Later"})
    assert bad.status_code == 422 and "use Defer to move it later" in bad.json()["detail"]
    assert "visits.defer" not in bad.json()["detail"]  # an agent's line, not a person's
    assert c.get(f"{M}/work-orders/{job['id']}").json()["due"] == _on(5)
    assert c.patch(f"{M}/work-orders/{job['id']}", json={"due": _on(3)}).json()["due"] == _on(3)
    assert c.patch(f"{M}/work-orders/{fix['id']}", json={"due": _on(30)}).json()["due"] == _on(30)
    rows = c.get(f"{M}/work-orders?status=open").json()["work_orders"]
    assert {w["id"]: w["is_visit"] for w in rows} == {job["id"]: True, fix["id"]: False}


def test_settings_working_days_and_spreading_over_rest(api):  # noqa: F811
    c = api["client"]
    pump, tid = _pump(c)
    out = c.put(f"{M}/visits/{tid}/settings", json={"notice_days": 30, "non_working": "after"}).json()
    assert (out["notice_days"], out["non_working"]) == (30, "after")
    assert c.put(f"{M}/visits/{tid}/settings", json={"notice_days": None}).json()["non_working"] == "after"
    assert c.put(f"{M}/visits/{tid}/settings", json={"non_working": "nearest"}).status_code == 422
    days = c.get(f"{M}/working-days").json()
    assert days["set"] is False and days["moves"] == "stay" and len(days["days"]) == 5
    days = c.put(f"{M}/working-days", json={"holidays": [{"from": "2027-01-01", "name": "New Year's Day"}],
                                            "moves": "after"}).json()
    assert days["set"] and days["holidays"] == [{"from": "2027-01-01", "to": "2027-01-01", "name": "New Year's Day"}]
    other = c.post(f"{M}/positions/{pump}/tasks", json={"name": "Check", "interval": 10, "unit": "days"}).json()["id"]
    dry = c.post(f"{M}/first-dates/spread", json={"ids": [tid, other], "start": _on(10)}).json()
    assert dry["dry_run"] and [r["first"] for r in dry["dates"]] == [_on(10), _on(15)]
    assert c.post(f"{M}/first-dates/spread", json={"ids": [tid, other], "start": _on(10), "dry_run": False}).status_code == 200


def test_back_in_service_over_rest(api):  # noqa: F811
    c = api["client"]
    pump, tid = _pump(c)
    c.post(f"{M}/positions/{pump}/out-of-service", json={"reason": "Rebuild", "start": _on(-4)})
    seen = c.get(f"{M}/positions/{pump}/service-return").json()
    assert seen["days"] == 4 and seen["tasks"][0]["choices"]["carry_on"] == _on(9)
    assert c.get(f"{M}/wrong/{pump}/service-return").status_code == 404
    out = c.post(f"{M}/positions/{pump}/back-in-service", json={"tasks": {tid: "carry_on"}}).json()
    assert out["dates"][0]["due"] == _on(9) and c.get(f"{M}/visits/{tid}").json()["due"] == _on(9)
    c.post(f"{M}/positions/{pump}/out-of-service", json={"reason": "Rebuild"})
    assert c.post(f"{M}/positions/{pump}/back-in-service").json()["dates"] == []  # no body: as always


def test_someone_who_may_only_view_cant_move_a_visit(api):  # noqa: F811
    from backend.services.access import AccessCtx, get_access

    c, app = api["client"], api["app"]
    may = {"write": True}

    def ctx():
        return AccessCtx(user=api["user"], uid=UID, workspace="t1", write_owner="team:t1", read_owners=[UID, "team:t1"],
                         list_owners=["team:t1"], frozen=False, member_view_only=not may["write"])
    app.dependency_overrides[get_access] = ctx
    pump, tid = _pump(c)
    may["write"] = False
    for method, path, body in (("post", f"visits/{tid}/defer", {"to": _on(9), "reason": "x"}),
                               ("post", f"visits/{tid}/skip", {"reason": "x"}), ("post", f"visits/{tid}/put-back", {}),
                               ("put", f"visits/{tid}/settings", {"notice_days": 3}), ("put", "working-days", {}),
                               ("post", "first-dates/spread", {"ids": []})):
        assert getattr(c, method)(f"{M}/{path}", json=body).status_code == 402, path
    assert c.get(f"{M}/visits/{tid}").json()["due"] == _on(5) and c.get(f"{M}/working-days").status_code == 200


def test_an_account_without_maintenance_gets_nothing(api, monkeypatch):  # noqa: F811
    from backend import config

    c = api["client"]
    pump, tid = _pump(c)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", set())
    for path in (f"visits/{tid}", f"visits/{tid}/history", "working-days", f"positions/{pump}/service-return"):
        assert c.get(f"{M}/{path}").status_code == 404
    assert c.post(f"{M}/visits/{tid}/defer", json={"to": _on(9), "reason": "x"}).status_code == 404


def test_work_orders_off_has_no_visits_to_move(api, monkeypatch):  # noqa: F811
    from backend import config

    c = api["client"]
    _, tid = _pump(c)
    monkeypatch.setattr(config, "WORK_MANAGEMENT", False)
    seen = c.get(f"{M}/visits/{tid}").json()
    refused = c.post(f"{M}/visits/{tid}/skip", json={"reason": "x"})
    assert refused.status_code == 409 and seen == {"can": False, "why": refused.json()["detail"]}
    assert seen["why"].startswith("Work management is turned off")


@pytest.mark.usefixtures("mcp_on")
def test_over_mcp(env):  # noqa: F811
    async def flow(client):
        pump = _ok(await _do(client, "maintenance", "positions.create", name="Pump 1"))
        task = _ok(await _do(client, "maintenance", "tasks.create", position_id=pump["id"], name="Check", interval=10,
                             unit="days", last_done=_on(-5), source="statutory", reference="AS 1851"))
        refused = await _do(client, "maintenance", "visits.defer", target_id=task["id"], to=_on(8), reason="x")
        batch = _ok(await client.call_tool("maintenance", {"action": "apply", "operations": [
            {"do": "visits.defer", "args": {"target_id": task["id"], "to": _on(8), "reason": "x", "legal_ok": True}}]}))
        _ok(await _do(client, "maintenance", "visits.set_notice", target_id=task["id"], days=21))
        _ok(await _do(client, "maintenance", "visits.set_working_days", moves="after", holidays=[{"from": _on(100)}]))
        out = _ok(await _get(client, "visit", task["id"]))
        history = _ok(await _get(client, "visit_history", task["id"]))
        days = _ok(await client.call_tool("maintenance", {"action": "get.working_days"}))
        raised = _ok(await _do(client, "maintenance", "work_orders.generate", horizon_days=30))["work_orders"][0]
        later = await _do(client, "maintenance", "work_orders.update", work_order_id=raised["id"], due=_on(9))
        skipped = _ok(await _do(client, "maintenance", "visits.skip", target_id=task["id"], reason="x", legal_ok=True))
        _ok(await _do(client, "maintenance", "visits.set_working_days", clear=True))
        other = _ok(await _do(client, "maintenance", "tasks.create", position_id=pump["id"], name="Other", interval=10,
                              unit="days", last_done=_on(-5)))
        _ok(await _do(client, "maintenance", "positions.out_of_service", position_id=pump["id"], reason="Rebuild",
                      start=_on(-4)))
        back = _ok(await _get(client, "service_return", pump["id"]))
        _ok(await _do(client, "maintenance", "positions.in_service", position_id=pump["id"], dates="carry_on"))
        spread = _ok(await _do(client, "maintenance", "visits.spread", ids=[task["id"], other["id"]], start=_on(20)))
        after = _ok(await _get(client, "visit", other["id"]))
        guide = _ok(await client.call_tool("maintenance", {"action": "guide", "topic": "run"}))
        listed = await client.list_tools()
        return refused, later, batch, out, history, days, skipped, back, spread, after, guide, listed

    refused, later, batch, out, history, days, skipped, back, spread, after, guide, listed = _session(env["token"], flow)
    assert refused.is_error and "legal_ok: true" in str(refused.content)
    assert later.is_error and "use Defer" in str(later.content) and "visits.defer" in str(later.content)
    assert batch["undo"] == [{**batch["undo"][0], "do": "visits.put_back"}]
    assert out["count"] == 1 and out["settings"]["notice_days"] == 21 and history["skipped"] == 0
    assert days["moves"] == "after" and skipped["skipped"]["original_due"] == _on(5)
    assert {r["name"] for r in back["tasks"]} == {"Check", "Other"} and after["due"] == _on(9)
    assert spread["dry_run"] and len(spread["dates"]) == 2
    assert "visits.defer" in str(guide)
    enum = next(t for t in listed.tools if t.name == "maintenance").input_schema["properties"]["action"]["enum"]
    assert not [a for a in enum if a.startswith("visits.") or a == "get.visit"]  # guide-only


def test_what_the_next_one_counts_from_over_rest(api):  # noqa: F811
    c = api["client"]
    pump, tid = _pump(c, source="statutory", counts_from="plan")
    seen = c.get(f"{M}/visits/{tid}").json()
    assert seen["due"] == _on(5)
    job = c.post(f"{M}/work-orders", json={"type": "preventive", "task_id": tid, "due": _on(5)}).json()["id"]
    after = c.get(f"{M}/work-orders/{job}/after-closing", params={"on": _on(0)}).json()
    assert after["on"] == _on(0) and [x["task_id"] for x in after["later"]] == [tid]
    assert after["later"][0]["text"].endswith(": 15 days after it was done.")
    assert c.get(f"{M}/work-orders/{job}/after-closing", params={"on": "soon"}).status_code == 422
    assert c.post(f"{M}/work-orders/{job}/close", json={"count_from_done": [tid]}).status_code == 200
    changed = c.patch(f"{M}/tasks/{tid}", json={"counts_from": "plan"}).json()
    assert changed["counts_from"]["value"] == "plan" and changed["next_due"] == _on(10)
    bad = c.patch(f"{M}/tasks/{tid}", json={"counts_from": "sometimes"})
    assert bad.status_code == 422 and "The next one counts from" in bad.json()["detail"]
    assert c.patch(f"{M}/tasks/{tid}", json={"counts_from": None}).json()["counts_from"]["value"] == "done"
    # In one save: the plan's dates go on from the date the rest gives it.
    both = c.patch(f"{M}/tasks/{tid}", json={"interval": 20, "unit": "days", "counts_from": "plan"}).json()
    assert both["counts_from"]["value"] == "plan" and both["next_due"] == _on(20)
    assert both["counts_from"]["plan"] == {"date": _on(0), "first": False, "reading": None}
    mode = c.post(f"{M}/positions/{pump}/failure-modes", json={"text": "Seat worn"}).json()["id"]
    made = c.post(f"{M}/failure-modes/{mode}/tasks", json={"name": "Lift it", "interval": 6, "outcome": "on_condition",
                                                           "counts_from": "plan"}).json()
    assert made["counts_from"]["value"] == "plan"


def test_what_the_next_one_counts_from_over_mcp(env):  # noqa: F811
    async def flow(client):
        pump = _ok(await _do(client, "maintenance", "positions.create", name="Pump 1"))
        task = _ok(await _do(client, "maintenance", "tasks.create", position_id=pump["id"], name="Check", interval=10,
                             unit="days", last_done=_on(-5), source="statutory", counts_from="plan"))
        wo = _ok(await _do(client, "maintenance", "work_orders.open", title="Check", task_id=task["id"], type="preventive"))
        read = _ok(await _get(client, "work_order", wo["id"]))
        _ok(await _do(client, "maintenance", "work_orders.close", work_order_id=wo["id"],
                      count_from_done=[x["task_id"] for x in read["next_by_plan"]]))
        after = _ok(await _get(client, "task", task["id"]))
        back = _ok(await _do(client, "maintenance", "tasks.update", task_id=task["id"], counts_from="plan"))
        guide = _ok(await client.call_tool("maintenance", {"action": "guide", "topic": "plan"}))
        return task, read, after, back, guide

    task, read, after, back, guide = _session(env["token"], flow)
    assert task["counts_from"]["value"] == "plan" and task["next_due"] == _on(5)
    assert "15 days after it was done" in read["next_by_plan"][0]["text"]
    assert after["task"]["counts_from"]["value"] == "done" and after["task"]["next_due"] == _on(10)
    assert back["counts_from"]["value"] == "plan" and "counts_from" in str(guide)
