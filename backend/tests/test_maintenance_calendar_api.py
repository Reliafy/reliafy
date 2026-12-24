"""The calendar and the hours ahead over the app's routes and as actions (MCP, REST): the same answers, who may
set the hours, and work orders off."""

from datetime import date, timedelta

import pytest

from backend.tests.test_maintenance_mcp import _ok, _session, env  # noqa: F401
from backend.tests.test_maintenance_rcm_api import UID, api  # noqa: F401

M = "/api/maintenance"


def _on(days: int) -> str:
    return (date.today() + timedelta(days=days)).isoformat()


@pytest.fixture()
def pump(api):  # noqa: F811
    pid = api.post(f"{M}/positions", json={"name": "Feed pump A"}).json()["id"]
    task = api.post(f"{M}/positions/{pid}/tasks", json={
        "name": "Grease bearings", "interval": 30, "unit": "days", "last_done": _on(-20), "trade": "Fitter"}).json()
    job = api.post(f"{M}/work-orders", json={"position_id": pid, "title": "Fix the guard", "due": _on(6)}).json()
    return {"id": pid, "task": task["id"], "job": job["id"]}


def _names(read) -> dict[str, list[str]]:
    return {d["on"]: [e["name"] for e in d["entries"]] for d in read["days"] if d["count"]}


def test_the_calendar_over_the_routes(api, pump):  # noqa: F811
    read = api.get(f"{M}/calendar?end={_on(14)}")
    assert read.status_code == 200, read.text
    assert _names(read.json()) == {_on(6): ["Fix the guard"], _on(10): ["Grease bearings"]}
    # A job is planned, a visit deferred; each is then on its new day.
    assert api.patch(f"{M}/work-orders/{pump['job']}", json={"planned_for": _on(3)}).status_code == 200
    assert api.post(f"{M}/visits/{pump['task']}/defer", json={"to": _on(12), "reason": "No grease"}).status_code == 200
    moved = api.get(f"{M}/calendar?end={_on(14)}&on={pump['id']}").json()
    assert _names(moved) == {_on(3): ["Fix the guard"], _on(12): ["Grease bearings"]}
    quick = api.get(f"{M}/calendar?end={_on(14)}&visits=false").json()
    assert _names(quick) == {_on(3): ["Fix the guard"]} and quick["visits"] is False and quick["until"] is None
    assert _names(api.get(f"{M}/calendar?end={_on(14)}&trade=fitter").json()) == {_on(12): ["Grease bearings"]}
    refused = api.get(f"{M}/calendar?start={_on(0)}&end={_on(90)}")
    assert refused.status_code == 422 and "1 to 62 days" in refused.json()["detail"]
    assert api.get(f"{M}/calendar?on=nothing").status_code == 404

    made = api.put(f"{M}/calendar/hours", json={"hours": {"Fitter": 76}})
    assert made.status_code == 200 and made.json() == {"trades": [{"trade": "Fitter", "hours": 76}]}
    ahead = api.get(f"{M}/calendar/work-ahead?weeks=4").json()
    assert len(ahead["weeks"]) == 4 and ahead["trades"] == [{"trade": "Fitter", "hours": 76}]
    assert sum(w["jobs"] for w in ahead["weeks"]) == 1 and sum(w["visits"] for w in ahead["weeks"]) == 1
    assert api.put(f"{M}/calendar/hours", json={}).status_code == 422


def test_a_person_and_a_priority_over_the_routes(api, pump):  # noqa: F811
    assert api.put(f"{M}/usual/{pump['task']}", json={"people": [{"name": "Acme Pumps"}], "priority": "high"}).status_code == 200
    assert api.post(f"{M}/work-orders/assign", json={"work_order_ids": [pump["job"]], "people": [{"name": "Sam Lee"}]}).status_code == 200
    for asked, day in (("person=name:Acme Pumps", {_on(10): ["Grease bearings"]}), ("person=nobody", {}),
                       ("person=name:sam lee", {_on(6): ["Fix the guard"]}), ("priority=high", {_on(10): ["Grease bearings"]}),
                       ("priority=none&trade=fitter", {})):
        assert _names(api.get(f"{M}/calendar?end={_on(14)}&{asked}").json()) == day, asked
    read = api.get(f"{M}/calendar?end={_on(14)}&visits=false&person=nobody").json()
    assert [x["name"] for x in read["people"]] == ["Sam Lee"]  # the visits aren't worked out yet
    ahead = api.get(f"{M}/calendar/work-ahead?weeks=4&person=name:Sam Lee").json()
    assert [sum(w[k] for w in ahead["weeks"]) for k in ("jobs", "visits")] == [1, 0]
    assert ([x["name"] for x in ahead["people"]], ahead["priorities"]) == (["Acme Pumps", "Sam Lee"], ["high"])
    refused = api.get(f"{M}/calendar?priority=soon")
    assert refused.status_code == 422 and "riority" in refused.json()["detail"]


def test_a_person_and_a_priority_as_actions(env):  # noqa: F811
    async def go(client):
        async def call(action, **args):
            return await client.call_tool("maintenance", {"action": action, "args": args})

        pid = _ok(await call("positions.create", name="Feed pump B"))["id"]
        for title, priority in (("Reseat the valve", "urgent"), ("Paint the guard", None)):
            job = _ok(await call("work_orders.open", position_id=pid, title=title, due=_on(4)))["id"]
            if priority:
                _ok(await call("people.set_priority", work_order_ids=[job], priority=priority))
        return (_ok(await call("calendar.show", end=_on(14), on=pid, priority="urgent")),
                _ok(await call("calendar.show", end=_on(14), on=pid, priority="none", person="nobody")),
                _ok(await call("calendar.work_ahead", weeks=2, on=pid, priority="urgent")))

    urgent, none, ahead = _session(env["token"], go)
    assert _names(urgent) == {_on(4): ["Reseat the valve"]} and _names(none) == {_on(4): ["Paint the guard"]}
    assert sum(w["jobs"] for w in ahead["weeks"]) == 1


def test_somebody_who_may_only_view_sees_it_and_sets_nothing(api, pump):  # noqa: F811
    from backend.main import app
    from backend.maintenance import runtime
    from backend.maintenance.service import Maintenance
    from backend.services.access import AccessCtx, get_access

    team = Maintenance(runtime.get_store(), "team:t1", UID)
    task = team.create_task(team.create_position("Feed pump B")["id"], "Look over", 7, unit="days", last_done=_on(-1))["id"]
    app.dependency_overrides[get_access] = lambda: AccessCtx(
        user={"uid": UID, "email": "r@example.org", "email_verified": True}, uid=UID, workspace="t1",
        write_owner="team:t1", read_owners=[UID, "team:t1"], list_owners=["team:t1"], member_view_only=True)
    try:
        seen = api.get(f"{M}/calendar?end={_on(10)}")
        assert seen.status_code == 200 and _names(seen.json()) == {_on(6): ["Look over"]}
        assert api.get(f"{M}/calendar/work-ahead").status_code == 200
        assert api.put(f"{M}/calendar/hours", json={"hours": {"Fitter": 76}}).status_code in (402, 403)
        assert api.post(f"{M}/visits/{task}/defer", json={"to": _on(8), "reason": "x"}).status_code in (402, 403)
    finally:
        app.dependency_overrides.pop(get_access)
    assert team.trade_hours() == {"trades": []}


def test_an_account_without_maintenance_finds_no_calendar(api, monkeypatch):  # noqa: F811
    from backend import config

    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", set())
    for path in ("calendar", "calendar/work-ahead"):
        assert api.get(f"{M}/{path}").status_code == 404
    assert api.put(f"{M}/calendar/hours", json={"hours": {"Fitter": 1}}).status_code == 404


def test_work_orders_off_has_no_calendar(api, monkeypatch):  # noqa: F811
    from backend import config

    monkeypatch.setattr(config, "WORK_MANAGEMENT", False)
    for answer in (api.get(f"{M}/calendar"), api.get(f"{M}/calendar/work-ahead"),
                   api.put(f"{M}/calendar/hours", json={"hours": {"Fitter": 1}})):
        assert answer.status_code == 409 and "turned off" in answer.json()["detail"]


def test_the_calendar_as_actions(env):  # noqa: F811
    async def go(client):
        async def call(action, **args):
            return await client.call_tool("maintenance", {"action": action, "args": args})

        pid = _ok(await call("positions.create", name="Feed pump A"))["id"]
        _ok(await call("tasks.create", position_id=pid, name="Grease bearings", interval=30, unit="days",
                       last_done=_on(-20), trade="Fitter"))
        shown = _ok(await call("calendar.show", end=_on(14), on=pid))
        hours = _ok(await call("trade_hours.set", hours={"Fitter": 76}))
        ahead = _ok(await call("calendar.work_ahead", weeks=4))
        missing = await call("trade_hours.set")
        said = _ok(await client.call_tool("maintenance", {"action": "guide", "args": {"topic": "run"}}))
        return shown, hours, ahead, missing, said

    shown, hours, ahead, missing, said = _session(env["token"], go)
    assert _names(shown) == {_on(10): ["Grease bearings"]}
    assert hours["trades"] == [{"trade": "Fitter", "hours": 76}] == ahead["trades"]
    assert missing.is_error or getattr(missing, "isError", False)
    assert "calendar.show" in str(said) and "trade_hours.set" in str(said)


def test_a_workspace_with_work_orders_off_is_refused_the_actions(env, monkeypatch):  # noqa: F811
    from backend import config

    monkeypatch.setattr(config, "WORK_MANAGEMENT", False)

    async def go(client):
        return [await client.call_tool("maintenance", {"action": a, "args": args}) for a, args in (
            ("calendar.show", {}), ("calendar.work_ahead", {}), ("trade_hours.set", {"hours": {"Fitter": 1}}))]

    for answer in _session(env["token"], go):
        assert "off" in str(answer) and (getattr(answer, "is_error", None) or getattr(answer, "isError", None))
