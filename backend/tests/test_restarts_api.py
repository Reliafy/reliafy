"""Restarts over the REST API and over MCP: the preview the close form reads, a restart by hand, links
on a task and a meter replaced; and a member who may only view, who can read them and change nothing."""

from datetime import date, timedelta

from backend.tests.test_maintenance_mcp import _ok, _session
from backend.tests.test_maintenance_mcp import env as mcp_env  # noqa: F401 (a fixture)
from backend.tests.test_maintenance_write_access import UID, api  # noqa: F401 (a fixture)

M = "/api/maintenance"


def _ago(days):
    return (date.today() - timedelta(days=days)).isoformat()


def _made(r):
    assert r.status_code == 200, r.text
    return r.json()


def _engine(client):
    engine = _made(client.post(f"{M}/positions", json={"name": "Engine"}))["id"]

    def task(name, every):
        return _made(client.post(f"{M}/positions/{engine}/tasks", json={
            "name": name, "interval": every, "unit": "months", "last_done": _ago(60)}))["id"]
    return {"engine": engine, "overhaul": task("Overhaul", 48), "inspect": task("Inspect", 6), "oil": task("Change oil", 3)}


def test_the_whole_way_over_rest(api):  # noqa: F811
    client = api["client"]
    x = _engine(client)
    links = _made(client.put(f"{M}/tasks/{x['overhaul']}/restarts", json={"links": [{"kind": "task", "id": x["inspect"]}]}))
    assert links["words"] == "Finishing it restarts Inspect"
    assert [t["name"] for t in links["candidates"]["tasks"]] == ["Change oil", "Inspect"]
    wo = _made(client.post(f"{M}/work-orders", json={"task_id": x["overhaul"], "type": "preventive"}))["id"]
    body = {"actions": [{"kind": "repair"}], "on": date.today().isoformat()}
    shown = _made(client.post(f"{M}/work-orders/{wo}/close/preview", json=body))
    assert [r["name"] for r in shown["restarted"]] == ["Inspect"] and shown["error"] is None
    assert [r["name"] for r in shown["also_did"]] == ["Change oil", "Inspect"]
    ticked = {**body, "restarts": {"also_did": [x["oil"]]}}
    shown = _made(client.post(f"{M}/work-orders/{wo}/close/preview", json=ticked))
    done = _made(client.post(f"{M}/work-orders/{wo}/close", json=ticked))
    assert [(r["name"], r["how"]) for r in done["restarts"]["restarted"]] == [("Change oil", "done"), ("Inspect", "restarted")]
    # What was shown is what happened.
    assert [r["after"] for r in shown["restarted"]] == [r["next"] for r in done["restarts"]["restarted"]]
    assert [r["name"] for r in done["also_did"]] == ["Change oil"] and [r["name"] for r in done["restarted"]] == ["Inspect"]
    history = _made(client.get(f"{M}/tasks/{x['oil']}/restarts"))["history"]
    assert [h["kind"] for h in history] == ["done"]
    # By hand: refused with no reason, shown, then saved.
    ask = {"kind": "task", "id": x["oil"], "on": _ago(0)}
    r = client.post(f"{M}/restarts", json=ask)
    assert r.status_code == 422 and "reason" in r.json()["detail"]
    assert _made(client.post(f"{M}/restarts", json={**ask, "dry_run": True}))["dry_run"] is True
    r = client.post(f"{M}/restarts", json={"kind": "engine", "id": x["oil"], "reason": "x"})
    assert r.status_code == 422 and "kind task, package or position" in r.json()["detail"]


def test_a_meter_replaced_over_rest(api):  # noqa: F811
    client = api["client"]
    engine = _engine(client)["engine"]
    meter = _made(client.post(f"{M}/positions/{engine}/points", json={"name": "Hours", "kind": "counter", "unit": "h"}))["id"]
    _made(client.post(f"{M}/points/{meter}/readings", json={"value": 9000, "on": _ago(2)}))
    r = client.post(f"{M}/points/{meter}/readings", json={"value": 3, "on": _ago(0)})
    assert r.status_code == 422 and "Meter replaced" in r.json()["detail"]
    out = _made(client.post(f"{M}/points/{meter}/meter-replaced", json={"last_reading": 9000, "first_reading": 3, "on": _ago(1)}))
    assert out["reading"] == 9003 and out["meter"]["reading"] == 3
    out = _made(client.patch(f"{M}/points/{meter}/meter-replaced", json={"last_reading": 9010, "reason": "Misread"}))
    assert out["reading"] == 9013
    out = _made(client.post(f"{M}/points/{meter}/meter-replaced/undo", json={"reason": "Wrong counter"}))
    assert out["reading"] == 9000 and "meter" not in out


def test_a_member_who_may_only_view_changes_nothing(api):  # noqa: F811
    from backend.services.access import AccessCtx, get_access

    client = api["client"]
    x = _engine(client)
    pkg = _made(client.post(f"{M}/packages", json={"name": "Round", "position_id": x["engine"], "every": 1, "unit": "months",
                                                   "tasks": [x["oil"]]}))["id"]
    api["app"].dependency_overrides[get_access] = lambda: AccessCtx(
        user=api["user"], uid=UID, workspace="t1", write_owner="team:t1", read_owners=[UID, "team:t1"],
        list_owners=["team:t1"], frozen=False, member_view_only=True)
    try:
        for method, path in (("put", f"tasks/{x['oil']}/restarts"), ("post", "restarts"), ("post", "work-orders/x/close/preview"),
                             ("post", "points/x/meter-replaced"), ("patch", "points/x/meter-replaced"),
                             ("post", "points/x/meter-replaced/undo")):
            r = getattr(client, method)(f"{M}/{path}", json={"kind": "task", "id": x["oil"], "reason": "x"})
            assert r.status_code == 402 and r.json()["code"] == "member_pro_required", path
    finally:
        api["app"].dependency_overrides.pop(get_access)
    assert _made(client.get(f"{M}/tasks/{x['oil']}/restarts"))["history"] == []
    assert _made(client.get(f"{M}/packages/{pkg}/steps"))["length"] == 1


def test_the_same_over_mcp(mcp_env):  # noqa: F811
    async def run(client):
        async def act(action, **args):
            return _ok(await client.call_tool("maintenance", {"action": action, "args": args}))

        engine = (await act("positions.create", name="Engine"))["id"]
        ids = {}
        for name, every in (("Overhaul", 48), ("Inspect", 6), ("Change oil", 3)):
            ids[name] = (await act("tasks.create", position_id=engine, name=name, interval=every, unit="months",
                                   last_done=_ago(60)))["id"]
        out = await act("tasks.set_restarts", task_id=ids["Overhaul"], restarts=[{"kind": "task", "id": ids["Inspect"]}])
        assert out["words"] == "Finishing it restarts Inspect"
        wo = (await act("work_orders.open", title="Overhaul", type="preventive", task_id=ids["Overhaul"]))["id"]
        shown = await act("work_orders.close_preview", work_order_id=wo, actions=[{"kind": "repair"}])
        assert [r["name"] for r in shown["restarted"]] == ["Inspect"]
        done = await act("work_orders.close", work_order_id=wo, actions=[{"kind": "repair"}],
                         restarts={"also_did": [ids["Change oil"]]})
        assert [r["name"] for r in done["restarts"]["restarted"]] == ["Change oil", "Inspect"]
        shown = await act("tasks.restart", task_id=ids["Inspect"], reason="Swapped", dry_run=True)
        assert shown["dry_run"] is True
        refused = await client.call_tool("maintenance", {"action": "tasks.restart", "args": {"reason": "x"}})
        assert refused.is_error and "task_id" in refused.content[0].text
        meter = (await act("measurements.add_point", position_id=engine, name="Hours", kind="counter", unit="h"))["id"]
        await act("measurements.record", point_id=meter, value=9000, on=_ago(1))
        out = await act("measurements.meter_replaced", point_id=meter, last_reading=9000, first_reading=3)
        assert out["reading"] == 9003
        guide = await client.call_tool("guide", {"action": "maintenance.tasks.restart"})
        return guide

    guide = _session(mcp_env["token"], run)
    assert not guide.is_error
