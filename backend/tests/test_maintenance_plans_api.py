"""Plans and drafts over the app's routes and as actions (MCP, REST): the same answers and refusals, who may
use them, and whose name goes on what's written."""

import pytest

from backend.tests.test_maintenance_mcp import _ok, _session, env  # noqa: F401
from backend.tests.test_maintenance_rcm_api import UID, api  # noqa: F401

M = "/api/maintenance"


@pytest.fixture()
def pump(api):  # noqa: F811
    pid = api.post(f"{M}/positions", json={"name": "Feed pump A"}).json()["id"]
    task = api.post(f"{M}/positions/{pid}/tasks", json={"name": "Grease bearings", "interval": 3, "unit": "months"}).json()
    return {"id": pid, "task": task["id"]}


def _longer(pump, months=6):
    return {"do": "tasks.update", "args": {"task_id": pump["task"], "interval": months}}


def test_a_plan_and_a_draft_over_the_routes(api, pump):  # noqa: F811
    made = api.post(f"{M}/plans", json={"subject_id": pump["id"], "owner": "Priya Nair", "review_every": 12})
    assert made.status_code == 200, made.text
    plan = made.json()
    assert [p["name"] for p in api.get(f"{M}/plans").json()["plans"]] == ["Feed pump A"]
    page = api.get(f"{M}/plans/on/{pump['id']}").json()
    assert page["plan"]["id"] == plan["id"] and page["can_edit"] is True and len(page["tasks"]) == 1
    assert api.patch(f"{M}/plans/{plan['id']}", json={"owner": "Sam Lee"}).json()["owner"] == "Sam Lee"
    assert api.post(f"{M}/plans/{plan['id']}/versions", json={"note": "First"}).json()["version"] == 1

    draft = api.post(f"{M}/plan-drafts", json={"title": "Longer", "plan_id": plan["id"], "changes": [_longer(pump)],
                                               "by": "Somebody else"})
    assert draft.status_code == 422 and "doesn't take by" in draft.json()["detail"]  # who is never sent
    draft = api.post(f"{M}/plan-drafts", json={"title": "Longer", "plan_id": plan["id"], "changes": [_longer(pump)]}).json()
    assert api.get(f"{M}/plan-drafts/{draft['id']}").json()["can_edit"] is True
    assert draft["by"] == UID and draft["by_name"] == "R" and draft["history"][0]["by_name"] == "R"
    assert api.patch(f"{M}/plan-drafts/{draft['id']}", json={"reason": "Clean samples"}).json()["reason"] == "Clean samples"
    seen = api.post(f"{M}/plan-drafts/{draft['id']}/preview").json()
    assert seen["ok"] and seen["year"]["before"]["tasks"] == 3 and seen["year"]["after"]["tasks"] == 1
    # Somebody changes the same task: looking doesn't clear it, previewing does.
    api.patch(f"{M}/tasks/{pump['task']}", json={"interval": 4, "unit": "months"})
    issue = f"{M}/plan-drafts/{draft['id']}/issue"
    assert api.get(f"{M}/plan-drafts/{draft['id']}/preview").json()["conflicts"][0]["name"] == "Grease bearings"
    refused = api.post(issue, json={})
    assert refused.status_code == 409 and "Preview it again" in refused.json()["detail"]
    assert api.post(f"{M}/plan-drafts/{draft['id']}/preview").status_code == 200
    done = api.post(issue, json={"note": "Agreed"}).json()
    assert done["status"] == "issued" and done["issued_by_name"] == "R" and done["result"]["version"] == 2
    assert [v["by_name"] for v in api.get(f"{M}/plans/{plan['id']}").json()["versions"]] == ["R", "R"]
    diff = api.get(f"{M}/plans/{plan['id']}/compare?version=1&with_version=2").json()
    assert [f["now"] for f in diff["tasks"]["changed"][0]["fields"]] == ["every 6 months"]
    assert api.get(f"{M}/plan-drafts?status=issued").json()["drafts"][0]["id"] == draft["id"]
    again = api.post(f"{M}/plan-drafts/{draft['id']}/withdraw", json={})
    assert again.status_code == 422 and api.get(f"{M}/plan-drafts/none").status_code == 404
    assert api.post(f"{M}/plans/{plan['id']}/retire", json={}).json()["name"] == "Feed pump A"


def test_somebody_who_may_only_view_reads_and_changes_nothing(api, pump):  # noqa: F811
    from backend.main import app
    from backend.maintenance import runtime
    from backend.maintenance.service import Maintenance
    from backend.services.access import AccessCtx, get_access

    team = Maintenance(runtime.get_store(), "team:t1", UID)
    pid = team.create_position("Feed pump B")["id"]
    task = team.create_task(pid, "Look over", 1, unit="months")["id"]
    plan, draft = team.create_plan(pid), team.open_draft("Longer", [_longer({"task": task})])
    logged = team.s.event_count("team:t1")
    app.dependency_overrides[get_access] = lambda: AccessCtx(
        user={"uid": UID, "email": "r@example.org", "email_verified": True}, uid=UID, workspace="t1",
        write_owner="team:t1", read_owners=[UID, "team:t1"], list_owners=["team:t1"], member_view_only=True)
    try:
        page = api.get(f"{M}/plans/on/{pid}")
        assert page.status_code == 200 and page.json()["can_edit"] is False
        assert api.get(f"{M}/plan-drafts/{draft['id']}").json()["can_edit"] is False
        look = api.get(f"{M}/plan-drafts/{draft['id']}/preview")
        assert look.status_code == 200 and look.json()["ok"]
        for call, path in ((api.post, "plans"), (api.post, "plan-drafts"), (api.patch, f"plans/{plan['id']}"),
                           (api.post, f"plans/{plan['id']}/versions"), (api.post, f"plans/{plan['id']}/retire"),
                           (api.patch, f"plan-drafts/{draft['id']}"), (api.post, f"plan-drafts/{draft['id']}/preview"),
                           (api.post, f"plan-drafts/{draft['id']}/issue"), (api.post, f"plan-drafts/{draft['id']}/withdraw")):
            r = call(f"{M}/{path}", json={"title": "x", "subject_id": pid, "note": "x"})
            assert r.status_code in (402, 403), (path, r.status_code)
        assert team.s.event_count("team:t1") == logged
    finally:
        app.dependency_overrides.pop(get_access)


def test_an_account_without_maintenance_finds_no_plans(api, pump, monkeypatch):  # noqa: F811
    from backend import config

    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", set())
    for path in ("plans", f"plans/on/{pump['id']}", "plan-drafts"):
        assert api.get(f"{M}/{path}").status_code == 404
    assert api.post(f"{M}/plan-drafts", json={"title": "x"}).status_code == 404


def test_plans_and_drafts_as_actions(env):  # noqa: F811
    async def go(client):
        async def call(action, **args):
            return await client.call_tool("maintenance", {"action": action, "args": args})

        pid = _ok(await call("positions.create", name="Feed pump A"))["id"]
        task = _ok(await call("tasks.create", position_id=pid, name="Grease bearings", interval=3, unit="months"))["id"]
        plan = _ok(await call("plans.create", subject_id=pid, owner="Priya Nair", review_every=12))
        change = {"do": "tasks.update", "args": {"task_id": task, "interval": 6}}
        draft = _ok(await call("plans.open_draft", title="Longer", plan_id=plan["id"], changes=[change]))
        seen = _ok(await call("plans.preview_draft", draft_id=draft["id"]))
        done = _ok(await call("plans.issue_draft", draft_id=draft["id"], note="Agreed"))
        page = _ok(await call("plan_data.plan", id=plan["id"]))
        listed = _ok(await call("plan_data.drafts"))["drafts"]
        # A draft can't hold a draft, nor a batch one; and a change it couldn't make is refused as it's saved.
        nested = await call("plans.open_draft", title="Two", changes=[{"do": "plans.mark_version",
                                                                       "args": {"plan_id": plan["id"]}}])
        batch = await call("apply", operations=[{"do": "plans.create", "args": {"subject_id": pid}}])
        wrong = await call("plans.open_draft", title="Two", changes=[
            {"do": "tasks.update", "args": {"task_id": "nope", "interval": 6}}])
        missing = await call("plans.issue_draft")
        guide = await client.call_tool("guide", {"action": "maintenance.plans.open_draft"})
        return seen, done, page, listed, [r.content[0].text for r in (nested, batch, wrong, missing, guide)]

    seen, done, page, listed, (nested, batch, wrong, missing, guide) = _session(env["token"], go)
    assert seen["ok"] and seen["year"]["after"]["tasks"] < seen["year"]["before"]["tasks"]
    assert done["status"] == "issued" and done["result"]["version"] == 1 and listed[0]["id"] == done["id"]
    assert page["tasks"][0]["every"] == "every 6 months" and page["plan"]["version"] == 1
    assert "isn't allowed in a batch" in nested and "isn't allowed in a batch" in batch
    assert "Change 1 (tasks.update)" in wrong and "draft_id" in missing and "changes" in guide
