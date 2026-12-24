"""Approvals: who may set them up and who may answer, tried through every way in to Maintenance: the
app signed in, an API token, a connected app's token, MCP, the CLI's API, offline sync, and accounts
that can only view."""

import mongomock
import pytest
from fastapi.testclient import TestClient

from backend.maintenance import runtime
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.tests.approvals_support import on_the_app

BASE = "/api/maintenance/approvals"


@pytest.fixture()
def web(monkeypatch):
    yield from on_the_app(monkeypatch)


@pytest.fixture()
def waiting(web):
    """A team rule asking Eli and Fay (Fay can only view the workspace), and Alex's request under it."""
    group = web.call("POST", f"{BASE}/groups", "dana", {"name": "Supervisors", "people": ["eli", "fay"]})
    assert group.status_code == 200, group.text
    rule = {"what": ["close_job"], "steps": [{"group_id": group.json()["id"], "need": "all"}]}
    saved = web.call("POST", f"{BASE}/rules", "dana", {"rule": rule})
    assert saved.status_code == 200, saved.text
    pump = web.m().create_position("Feed pump")["id"]
    job = web.m().open_work_order(title="Fix the seal", position_id=pump, type="corrective")["id"]
    return web.m().request_approval("close_job", {"work_order_ids": [job]}, job)["id"]


def test_signed_in_people_answer_as_themselves_whatever_the_request_says(web, waiting):
    seen = web.call("GET", f"{BASE}/waiting", "eli").json()
    assert seen["count"] == 1 and seen["requests"][0]["id"] == waiting
    assert web.call("GET", f"{BASE}/waiting?count=true", "alex").json() == {"count": 0, "on": True}
    r = web.call("POST", f"{BASE}/{waiting}/answer", "eli",
                 {"answer": "approve", "uid": "fay", "by": {"uid": "fay", "name": "Fay"}, "actor": "fay"})
    assert r.status_code == 200, r.text
    assert [a["by"] for a in r.json()["answers"]] == [{"uid": "eli", "name": "Eli"}]
    # Naming someone they don't stand in for isn't a way to answer for them.
    r = web.call("POST", f"{BASE}/{waiting}/answer", "alex", {"answer": "approve", "for_person": "fay"})
    assert r.status_code == 403 and "isn't waiting for you" in r.json()["detail"]
    event = web.m().s.events("team:t1", 10, type="approval.answered")
    assert len(event) == 1 and event[0]["actor"] == "eli"


@pytest.mark.parametrize("kind", ["api token", "connected app"])
def test_a_tools_token_is_refused_with_why(web, waiting, kind):
    bearer = web.token("eli") if kind == "api token" else "rlfo_made-up"
    for method, path, body in (("POST", f"{waiting}/answer", {"answer": "approve"}), ("POST", "rules", {"rule": {}}),
                               ("POST", "groups", {}), ("DELETE", "rules/x", None), ("POST", "stand-ins", {}),
                               ("POST", f"{waiting}/retry", None)):
        r = web.call(method, f"{BASE}/{path}", "eli", body, bearer=bearer)
        assert r.status_code == 403 and "can ask for approval, but can't give it" in r.json()["detail"], path
    assert web.m().approval_request(waiting)["answers"] == []


def test_the_api_the_cli_and_mcp_can_read_and_are_refused_when_they_answer(web, waiting):
    """The tool's own actions: with an API token, and with a signed-in person's ID token sent to the API."""
    body = {"request_id": waiting, "answer": "approve"}
    for bearer in (web.token("eli"), "id-eli"):
        r = web.call("POST", "/api/v1/maintenance/approvals.answer", "eli", body, bearer=bearer)
        assert r.status_code in (403, 422) and "can ask for approval, but can't give it" in r.json()["detail"], r.text
        assert web.call("POST", "/api/v1/maintenance/list.approvals", "eli", {}, bearer=bearer).status_code == 200
    assert web.m().approval_request(waiting)["answers"] == []


def test_an_agent_over_mcp_is_refused(web, waiting, mcp_on):
    from backend.tests.test_maintenance_mcp import _session

    async def go(client):
        said = await client.call_tool("maintenance", {"action": "approvals.answer", "args": {
            "request_id": waiting, "answer": "approve"}})
        tools = {t.name: t for t in (await client.list_tools()).tools}
        guide = await client.call_tool("maintenance", {"action": "guide", "args": {"topic": "approvals"}})
        batch = await client.call_tool("maintenance", {"action": "apply", "args": {"operations": [
            {"do": "approvals.answer", "args": {"request_id": waiting, "answer": "approve"}}]}})
        return said, tools["maintenance"].input_schema["properties"]["action"]["enum"], guide, batch

    said, listed, guide, batch = _session(web.token("eli"), go)
    assert said.is_error and "can't give it" in said.content[0].text
    assert batch.is_error
    assert not any("approval" in name for name in listed)  # answered, not listed: the list is at its cap
    assert "Answering is for people" in guide.structured_content["guide"]
    assert web.m().approval_request(waiting)["answers"] == []


def test_offline_sync_has_no_way_to_answer(web, waiting):
    from backend.maintenance import sync

    assert not any("approval" in name for name in sync.COMMANDS)
    r = web.call("POST", "/api/v1/maintenance/sync/apply", "eli", {"device_id": "d", "ops": [
        {"op_id": "o1", "command": "approvals.answer", "args": {"request_id": waiting, "answer": "approve"}}]},
        bearer=web.token("eli"))
    assert r.status_code != 500 and web.m().approval_request(waiting)["answers"] == []


def test_someone_on_a_free_account_can_only_view_and_still_answers(web, waiting):
    """Fay's Free account views the team's workspace; the team chose her to approve."""
    assert web.call("POST", "/api/maintenance/positions", "fay", {"name": "P"}).status_code == 402
    assert web.call("GET", f"{BASE}/{waiting}", "fay").json()["can"]["answer"] == [{"for": None}]
    r = web.call("POST", f"{BASE}/{waiting}/answer", "fay", {"answer": "approve"})
    assert r.status_code == 200 and r.json()["answers"][0]["by"]["name"] == "Fay"
    # And names her own stand-in; she can't withdraw or change the rules.
    assert web.call("POST", f"{BASE}/stand-ins", "fay", {"stand_in": "alex"}).status_code == 200
    assert web.call("POST", f"{BASE}/{waiting}/withdraw", "fay").status_code == 402
    assert web.call("POST", f"{BASE}/rules", "fay", {"rule": {}}).status_code == 402


@pytest.mark.parametrize("for_pro", [False, True])
def test_the_last_yes_of_someone_who_can_only_view_makes_what_was_asked_for(web, monkeypatch, for_pro):
    from backend import config

    monkeypatch.setattr(config, "MAINTENANCE_FOR_PRO", for_pro)
    pump = web.m().create_position("Feed pump")["id"]
    task = web.m().create_task(pump, "Grease the bearings", 1, "months")["id"]
    web.rule("plan_change", ("eli", "fay"))
    path, change = f"/api/maintenance/tasks/{task}", {"interval": 2}
    held = web.call("PATCH", path, "alex", change)
    assert held.status_code == 409 and held.json()["needs_approval"]["who"] == "Eli or Fay", held.text
    sent = web.call("PATCH", path, "alex", change, headers={"X-Approval": "send"})
    assert sent.status_code == 202, sent.text
    # Fay may change nothing herself, nor ask for it: only answer.
    for headers in ({}, {"X-Approval": "send"}):
        assert web.call("PATCH", path, "fay", change, headers=headers).status_code in (402, 403)
    r = web.call("POST", f"{BASE}/{sent.json()['sent_for_approval']['id']}/answer", "fay", {"answer": "approve"})
    assert r.status_code == 200 and r.json()["done"] is True, r.text
    assert web.m().s.node(web.org, task)["interval"] == 2
    who = {e["type"]: e["actor"] for e in web.m().s.events(web.org, 20)}
    assert (who["approval.answered"], who["plan_draft.issued"]) == ("fay", "alex")


@pytest.mark.parametrize("for_pro", [False, True])
def test_who_is_counted_on_is_whoever_may_open_the_teams_maintenance(monkeypatch, for_pro):
    from backend.maintenance import access
    from backend.maintenance.approvals import people
    from backend.tests import maintenance_people as mp

    world = mp.deployment(monkeypatch, for_pro)
    for team, held in (("t-live", False), ("t-frozen", False), ("t-frozen", True)):
        org = f"team:{team}"
        if held:
            m = Maintenance(world["store"], org, mp.LAPSED, limited=False)
            m.create_task(m.create_position("Feed pump")["id"], "Grease the bearings", 1, "months")
        doc = world["db"].teams.find_one({"_id": team})
        doc["members"] += [{"uid": mp.LISTED, "email": mp.user_of(mp.LISTED)["email"], "role": "member"}]
        world["db"].teams.replace_one({"_id": team}, doc)
        found = people.team_of(org).people
        assert {uid: p["can_answer"] for uid, p in found.items()} == {
            uid: access.allowed(mp.user_of(uid), org) for uid in found}
        assert found[mp.LISTED]["can_answer"] and found[mp.MEMBER_FREE]["can_answer"] is (
            for_pro and (team == "t-live" or held))


def test_a_frozen_team_changes_nothing(web, waiting):
    web.db.users.update_one({"_id": "dana"}, {"$set": {"plan": "free"}})
    r = web.call("POST", f"{BASE}/{waiting}/answer", "eli", {"answer": "approve"})
    assert r.status_code == 402 and r.json()["code"] == "team_frozen"
    assert web.call("GET", f"{BASE}/{waiting}", "eli").status_code == 200


def test_members_read_the_setup_and_only_the_owner_changes_it(web, waiting):
    seen = web.call("GET", f"{BASE}/settings", "eli").json()
    assert seen["can_change"] is False and len(seen["rules"]) == 1 and seen["groups"][0]["name"] == "Supervisors"
    r = web.call("POST", f"{BASE}/groups", "eli", {"name": "Mine", "people": ["eli"]})
    assert r.status_code == 403 and "Only the team's owner or an administrator" in r.json()["detail"]
    rule = seen["rules"][0]
    assert web.call("DELETE", f"{BASE}/rules/{rule['id']}", "eli").status_code == 403
    assert web.call("DELETE", f"{BASE}/rules/{rule['id']}?rev={rule['rev']}", "dana").json()["rules"] == []
    assert [c["did"] for c in web.call("GET", f"{BASE}/history", "eli").json()["changes"]] == ["removed", "added", "added"]


def test_someone_who_cant_open_maintenance_isnt_counted_on(web, waiting):
    people = {p["uid"]: p for p in web.call("GET", f"{BASE}/settings", "dana").json()["people"]}
    assert people["gus"]["can_answer"] is False and people["gus"]["why_not"] == "They can't open Maintenance."
    assert people["fay"]["can_answer"] is True
    r = web.call("POST", f"{BASE}/rules", "dana", {"rule": {"what": ["plan_change"], "steps": [{"people": ["gus"]}]}})
    assert r.status_code == 422 and "Nobody in Gus can answer step 1" in r.json()["detail"]
    assert web.call("GET", f"{BASE}/settings", "gus").status_code == 404


def test_a_personal_workspace_is_told_approvals_are_for_teams(web):
    seen = web.call("GET", f"{BASE}/settings", "alex", workspace=None).json()
    assert seen["team"] is None and "Approvals are for teams" in seen["why"]
    r = web.call("POST", f"{BASE}/groups", "alex", {"name": "G", "people": ["alex"]}, workspace=None)
    assert r.status_code == 422 and "Approvals are for teams" in r.json()["detail"]
    assert web.call("GET", f"{BASE}/waiting?count=true", "alex", workspace=None).json() == {"count": 0, "on": False}
    # A team that has set none up either: nothing in the menu, nothing waits.
    assert web.call("GET", f"{BASE}/waiting?count=true", "alex").json() == {"count": 0, "on": False}


def test_an_unknown_request_and_a_stale_answer(web, waiting):
    assert web.call("POST", f"{BASE}/nope/answer", "eli", {"answer": "approve"}).status_code == 404
    assert web.call("POST", f"{BASE}/{waiting}/answer", "eli", {"answer": "yes"}).status_code == 422
    assert web.call("POST", f"{BASE}/{waiting}/withdraw", "alex", {"reason": "Closed by mistake"}).status_code == 200
    r = web.call("POST", f"{BASE}/{waiting}/answer", "eli", {"answer": "approve"})
    assert r.status_code == 409 and "answered already" in r.json()["detail"]


def test_home_shows_what_waits_for_you(web, waiting):
    seen = web.call("GET", "/api/home/summary", "eli").json()
    assert seen["errors"] == {} and [r["id"] for r in seen["sections"]["approvals"]["requests"]] == [waiting]
    assert web.call("GET", "/api/home/summary", "alex").json()["sections"]["approvals"]["count"] == 0
    assert web.call("GET", "/api/home/summary", "eli", workspace=None).json()["sections"]["approvals"]["count"] == 0


def test_the_daily_run_records_who_is_due_a_reminder_and_emails_nobody(web, waiting, monkeypatch):
    from datetime import date, timedelta

    from backend.maintenance import daily
    from backend.services import email

    sent = []
    monkeypatch.setattr(email, "send", lambda *a, **k: sent.append(a))
    first, later = date.today(), (date.today() + timedelta(days=4)).isoformat()
    assert daily.run(web.db, web.store, today=first)["approval_reminders"] == 0
    monkeypatch.setattr(Maintenance, "today", lambda self: later)
    assert "approval_reminders" not in daily.run(web.db, web.store, today=first + timedelta(days=3), dry_run=True)
    assert daily.run(web.db, web.store, today=first + timedelta(days=4))["approval_reminders"] == 1
    assert daily.run(web.db, web.store, today=first + timedelta(days=5))["approval_reminders"] == 0  # once
    assert web.m().approval_request(waiting)["reminders"] == [{"on": later, "people": ["Eli", "Fay"]}] and sent == []


# ---- local accounts (self-hosted) --------------------------------------------------------------------

def test_with_local_accounts_a_read_only_person_named_in_a_rule_answers(monkeypatch):
    from backend import config, db, local_accounts
    from backend.main import app

    for name, value in (("AUTH_DISABLED", False), ("LOCAL_AUTH", True), ("AUTH_PROVIDER", "local"),
                        ("SESSION_COOKIE_SECURE", False), ("BILLING_ENABLED", False), ("MAINTENANCE_ENABLED", True),
                        ("MAINTENANCE_EMAILS", {"ada@example.org", "cy@example.org", "bea@example.org"})):
        monkeypatch.setattr(config, name, value)
    test_db = mongomock.MongoClient()["reliafy_local_approvals"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    monkeypatch.setattr(runtime, "_store", GraphStore(":memory:", PROJECTORS))
    local_accounts.init(test_db)
    ada = TestClient(app)
    assert ada.post("/api/auth/local/setup", json={"email": "ada@example.org", "password": "correct horse battery",
                                                   "name": "Ada"}).status_code == 200
    team = local_accounts.org_team(test_db)["_id"]

    def headers(client):
        return {"X-CSRF-Token": client.cookies.get("reliafy_csrf"), "X-Workspace-Id": team}

    people = {"ada": ada}
    for name, role in (("cy", "read_only"), ("bea", "member")):
        made = ada.post("/api/org/users", headers=headers(ada), json={
            "email": f"{name}@example.org", "name": name.title(), "role": role}).json()
        people[name] = TestClient(app)
        people[name].post("/api/auth/local/password-link", json={"token": made["link"].split("token=")[1],
                                                                 "password": f"{name}'s own password"})
    uid = {a["email"].split("@")[0]: a["_id"] for a in test_db.local_accounts.find({})}
    cy = people["cy"]
    # Cy can only view, so is never an author: a step asking only them can always be met.
    rule = {"what": ["close_job"], "steps": [{"people": [uid["cy"]]}]}
    assert ada.post(f"{BASE}/rules", json={"rule": rule}, headers=headers(ada)).status_code == 200
    m = Maintenance(runtime._store, f"team:{team}", uid["bea"], limited=False)
    asked = [m.request_approval("close_job", {}, {"id": f"job-{n}", "name": f"Job {n}"})["id"] for n in (1, 2)]
    assert cy.post("/api/maintenance/positions", json={"name": "P"}, headers=headers(cy)).status_code == 403
    assert cy.post(f"{BASE}/{asked[0]}/answer", json={"answer": "approve"}).status_code == 403  # no CSRF token
    r = cy.post(f"{BASE}/{asked[0]}/answer", json={"answer": "approve"}, headers=headers(cy))
    assert r.status_code == 200 and r.json()["status"] == "approved" and r.json()["decided"]["by"]["name"] == "Cy"
    # An account switched off isn't asked any more, and the owner is told what's stuck.
    test_db.local_accounts.update_one({"_id": uid["cy"]}, {"$set": {"disabled": True}})
    seen = ada.get(f"{BASE}/waiting", headers=headers(ada)).json()
    assert seen["problems"][0]["stuck"] == ["Nobody in Cy can answer."]
    settings = ada.get(f"{BASE}/settings", headers=headers(ada)).json()
    assert next(p for p in settings["people"] if p["name"] == "Cy")["why_not"] == "Their account is disabled."


def test_a_condition_beside_the_rule_is_refused_and_nothing_is_saved(web):
    rule = {"what": ["close_job"], "steps": [{"people": ["eli", "fay"]}]}
    for method, path, body, why in (
            ("POST", "rules", {"rule": rule, "cost_from": 500}, "“cost_from” is a condition: it goes in the rule's when"),
            ("POST", "rules", {"rule": rule, "when": {"cost_from": 500}}, "“when” goes on the rule itself"),
            ("POST", "rules", {"rule": {**rule, "cost_from": 500}}, "“cost_from” is a condition: it goes in the rule's when"),
            ("POST", "rules", {"rule": rule, "colour": "red"}, "The request has no “colour”. It takes: rule, rev"),
            ("POST", "try", {"kind": "close_job", "rule": {**rule, "cost_from": 500}}, "it goes in the rule's when")):
        r = web.call(method, f"/api/maintenance/approvals/{path}", "dana", body)
        assert r.status_code == 422 and why in r.json()["detail"], r.text
    assert web.m().approval_settings()["rules"] == []
    saved = web.call("POST", "/api/maintenance/approvals/rules", "dana", {"rule": {**rule, "when": {"cost_from": 500}}})
    assert saved.json()["rules"][0]["when"] == {"cost_from": 500}
    r = web.call("PUT", f"/api/maintenance/approvals/rules/{saved.json()['id']}", "dana", {"rule": rule, "when": {}})
    assert r.status_code == 422 and web.m().approval_settings()["rules"][0]["when"] == {"cost_from": 500}
