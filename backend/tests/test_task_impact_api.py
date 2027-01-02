"""What a change to a task touches, its follow-up, and a failure report's change to the plan, over HTTP and
MCP: who may read, who may write, and a refusal that saves nothing."""

import pytest

from backend.tests.test_maintenance_mcp import _do, _get, _ok, _session, env  # noqa: F401
from backend.tests.test_maintenance_write_access import UID, api  # noqa: F401

M = "/api/maintenance"


@pytest.fixture()
def pump(api):
    """A pump whose oil and filter are changed together every month; its oil is wanted every 3."""
    client = api["client"]

    def ok(r):
        assert r.status_code == 200, r.text
        return r.json()

    pos = ok(client.post(f"{M}/positions", json={"name": "Feed pump"}))["id"]
    mode = ok(client.post(f"{M}/positions/{pos}/failure-modes", json={"text": "Bearings wear"}))["id"]
    ok(client.put(f"{M}/failure-modes/{mode}/decision", json={"consequence": "operational", "decision": {
        "outcome": "fixed_interval", "task": "Change the oil", "interval": 1, "interval_unit": "months"}}))
    oil = ok(client.get(f"{M}/positions/{pos}"))["tasks"][0]["id"]
    air = ok(client.post(f"{M}/positions/{pos}/tasks", json={"name": "Change the filter", "interval": 1, "unit": "months"}))["id"]
    pkg = ok(client.post(f"{M}/packages", json={"name": "Monthly service", "position_id": pos, "every": 1, "unit": "months",
                                                "tasks": [oil, air]}))["id"]
    return {"client": client, "app": api["app"], "user": api["user"], "ok": ok, "pos": pos, "mode": mode, "oil": oil, "pkg": pkg}


def _as(pump, **who):
    from backend.services.access import AccessCtx, get_access

    pump["app"].dependency_overrides[get_access] = lambda: AccessCtx(
        user=pump["user"], uid=UID, workspace="personal", write_owner=UID, read_owners=[UID], list_owners=[UID], **who)


def test_the_impact_and_the_follow_up(pump):
    client, ok, oil = pump["client"], pump["ok"], pump["oil"]
    out = ok(client.post(f"{M}/tasks/{oil}/impact", json={"interval": 3, "unit": "months", "months": 6}))
    row = out["tasks"][0]
    assert out["months"] == 6 and row["fit"]["kind"] == "more_often"
    assert row["fixes"][0] == {"do": "every_nth", "every_nth": 3, "text": "Do it on every 3rd visit",
                               "gives": "every 3 months", "suggested": True}
    ok(client.patch(f"{M}/tasks/{oil}", json={"interval": 3, "unit": "months"}))
    done = ok(client.post(f"{M}/tasks/{oil}/settle", json={"package": row["fixes"][0]}))
    assert done["package"]["visits"] == "every 3rd visit"
    both = ok(client.post(f"{M}/plan/impact", json={"changes": [
        {"failure_mode_id": pump["mode"], "add_task": {
            "name": "Listen to it", "outcome": "on_condition", "interval": 1, "unit": "weeks"}}, {"task_id": oil, "retire": True}]}))
    assert {r["what"] for r in both["tasks"]} == {"retired", "new"}
    assert client.post(f"{M}/tasks/{oil}/impact", json={"every": 3}).status_code == 422
    assert client.post(f"{M}/plan/impact", json={}).status_code == 422
    assert client.post(f"{M}/tasks/nope/impact", json={"interval": 3}).status_code == 404
    assert client.post(f"{M}/tasks/{oil}/settle", json={"take_off": ["nope"]}).status_code == 404


def test_a_change_its_package_doesn_t_follow_is_made_and_said(pump):
    client, ok, oil = pump["client"], pump["ok"], pump["oil"]
    out = ok(client.patch(f"{M}/tasks/{oil}", json={"interval": 2, "unit": "weeks"}))
    (row,) = out["package_fit"]
    assert row["kind"] == "less_often" and "visits it only every month" in row["text"]
    assert [f["do"] for f in row["fixes"] if f.get("suggested")] == ["own"]
    assert "package_fit" not in ok(client.patch(f"{M}/tasks/{oil}", json={"name": "Change the pump's oil"}))
    decided = ok(client.put(f"{M}/failure-modes/{pump['mode']}/decision", json={"decision": {
        "outcome": "fixed_interval", "task": "Change the oil", "interval": 1, "interval_unit": "weeks"}}))
    assert decided["package_fit"][0]["text"].startswith("It's wanted every week, but")
    ok(client.post(f"{M}/tasks/{oil}/settle", json={"package": row["fixes"][-1]}))
    assert "package_fit" not in ok(client.patch(f"{M}/tasks/{oil}", json={"interval": 2, "unit": "weeks"}))


def test_a_report_proposes_a_change_and_says_what_came_of_it(pump):
    client, ok, oil = pump["client"], pump["ok"], pump["oil"]
    rid = ok(client.post(f"{M}/failure-reports", json={"position_id": pump["pos"], "title": "Bearing seized"}))["id"]
    r = ok(client.post(f"{M}/failure-reports/{rid}/plan-changes", json={
        "change": {"task_id": oil, "interval": 2, "unit": "weeks"}, "owner": "Priya"}))
    action = r["actions"][0]
    assert action["owner"] == "Priya" and action["plan"]["proposed"]["by"] == "L"
    path = f"{M}/failure-reports/{rid}/plan-changes/{action['id']}"
    answer = ok(client.post(f"{path}/make", json={}))
    assert answer["package_fit"][0]["kind"] == "less_often"
    made = answer["actions"][0]["plan"]
    assert made["state"] == "made" and made["tasks"][0]["how_often"] == "every 2 weeks"
    assert client.delete(path).status_code == 422
    assert client.post(f"{M}/failure-reports/{rid}/plan-changes", json={"change": {"task_id": oil}}).status_code == 422
    r = ok(client.post(f"{M}/failure-reports/{rid}/plan-changes", json={"change": {"task_id": oil, "interval": 9}}))
    again = f"{M}/failure-reports/{rid}/plan-changes/{r['actions'][1]['id']}"
    assert "plan" not in ok(client.delete(again))["actions"][1]


def test_a_view_only_member_reads_the_impact_and_changes_nothing(pump):
    client, oil = pump["client"], pump["oil"]
    rid = pump["ok"](client.post(f"{M}/failure-reports", json={"position_id": pump["pos"], "title": "Leak"}))["id"]
    _as(pump, member_view_only=True)
    assert client.post(f"{M}/tasks/{oil}/impact", json={"interval": 3}).status_code == 200
    assert client.post(f"{M}/plan/impact", json={"changes": [{"task_id": oil, "retire": True}]}).status_code == 200
    change = {"change": {"task_id": oil, "interval": 3}}
    for url, body in ((f"{M}/tasks/{oil}/settle", {"package": {"do": "own"}}),
                      (f"{M}/failure-reports/{rid}/plan-changes", change),
                      (f"{M}/failure-reports/{rid}/plan-changes/x/make", {})):
        r = client.post(url, json=body)
        assert r.status_code == 402 and r.json()["code"] == "member_pro_required", url
    assert client.delete(f"{M}/failure-reports/{rid}/plan-changes/x").status_code == 402


def test_a_free_account_without_maintenance_has_the_reports_but_not_the_plan(pump, monkeypatch):
    from backend import config

    client, ok, oil = pump["client"], pump["ok"], pump["oil"]
    rid = ok(client.post(f"{M}/failure-reports", json={"position_id": pump["pos"], "title": "Leak"}))["id"]
    ok(client.post(f"{M}/failure-reports/{rid}/plan-changes", json={"change": {"task_id": oil, "interval": 3}}))
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {"someone@example.org"})
    plan = ok(client.get(f"{M}/failure-reports/{rid}"))["actions"][0]["plan"]
    assert (plan["from"], plan["to"]) == ("every month", "every 3 months")
    for url in (f"{M}/tasks/{oil}/impact", f"{M}/plan/impact", f"{M}/tasks/{oil}/settle",
                f"{M}/failure-reports/{rid}/plan-changes"):
        assert client.post(url, json={"interval": 3}).status_code == 404, url


@pytest.mark.usefixtures("mcp_on")
def test_over_mcp(env):
    async def flow(client):
        pump = _ok(await _do(client, "maintenance", "positions.create", name="Pump"))
        fm = _ok(await _do(client, "maintenance", "failure_modes.add", position_id=pump["id"], text="Bearings wear"))
        made = _ok(await _do(client, "maintenance", "failure_modes.decide", failure_mode_id=fm["id"],
                             consequence="operational", decision={"outcome": "fixed_interval", "task": "Change the oil",
                                                                  "interval": 1, "interval_unit": "months"}))
        oil = made["decision"]["tasks"][0]["id"]
        _ok(await _do(client, "maintenance", "packages.create", name="Monthly service", position_id=pump["id"],
                      every=1, unit="months", tasks=[oil]))
        change = {"interval": 2, "unit": "months"}
        touched = _ok(await _get(client, "task_impact", oil, change=change))
        report = _ok(await _do(client, "maintenance", "failure_reports.file", position_id=pump["id"], title="Seized"))
        r = _ok(await _do(client, "maintenance", "failure_reports.propose_change", report_id=report["id"],
                          change={"task_id": oil, **change}))
        r = _ok(await _do(client, "maintenance", "failure_reports.make_change", report_id=report["id"],
                          action_id=r["actions"][0]["id"]))
        fixed = _ok(await _do(client, "maintenance", "tasks.settle", task_id=oil, package=touched["tasks"][0]["fixes"][0]))
        more = _ok(await _do(client, "maintenance", "failure_reports.propose_change", report_id=report["id"],
                             change={"task_id": oil, "interval": 5}))
        back = _ok(await _do(client, "maintenance", "failure_reports.withdraw_change", report_id=report["id"],
                             action_id=more["actions"][1]["id"]))
        often = _ok(await _do(client, "maintenance", "tasks.update", task_id=oil, interval=1, unit="weeks"))
        named = _ok(await _do(client, "maintenance", "tasks.update", task_id=oil, name="Change the oil and filter"))
        decided = _ok(await _do(client, "maintenance", "failure_modes.decide", failure_mode_id=fm["id"], decision={
            "outcome": "fixed_interval", "task": "Change the oil", "interval": 2, "interval_unit": "weeks"}))
        for answer in (often, decided):  # made as asked, and the package that doesn't follow it said
            assert answer["package_fit"][0]["kind"] == "less_often"
            assert [f["do"] for f in answer["package_fit"][0]["fixes"] if f.get("suggested")] == ["own"]
        assert "package_fit" not in named
        return touched, r, fixed, back

    touched, r, fixed, back = _session(env["token"], flow)
    assert touched["tasks"][0]["fit"]["kind"] == "more_often"
    assert r["actions"][0]["plan"]["state"] == "made" and fixed["package"]["every_nth"] == 2
    assert "plan" not in back["actions"][1]
