"""Who does the work, over the API and as actions (Dec 2026): a team's people to pick from, the Orders
list's filters, rates that only whoever runs the workspace is ever given, and who may change any of it."""

import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from backend.maintenance import runtime as maintenance_runtime
from backend.maintenance.core.errors import Invalid
from backend.maintenance.service import Maintenance
from backend.tests.maintenance_people import (
    ENDED, FREE, M, MARK, MEMBER_FREE, MEMBER_PRO, OPERATOR, OWNER, PRO, deployment, seed, user_of,
)
from backend.tests.test_maintenance_mcp import _ok, _session, env  # noqa: F401

TEAM = "team:t-live"
#: A rate no other number in the workspace is.
RATE = 73.31


@pytest.fixture
def on(monkeypatch):
    d = deployment(monkeypatch, True)
    try:
        yield d | {"client": TestClient(d["app"], raise_server_exceptions=False)}
    finally:
        d["app"].dependency_overrides.clear()


def _asks(d, uid, team="t-live"):
    """Requests as one person: ask("GET", "people")."""
    def ask(method, path, body=None, ok=True):
        got = d["client"].request(method, f"{M}/{path}", headers=d["as_"](uid, team), **({} if body is None else {"json": body}))
        assert not ok or got.status_code == 200, got.text
        return got.json() if ok else got
    return ask


def test_a_team_gives_out_its_work(on):
    owner, member = _asks(on, OWNER), _asks(on, MEMBER_PRO)
    pump = owner("POST", "positions", {"name": "Feed pump"})["id"]
    team = member("GET", "people")
    assert team["team"] and not team["can_set_rates"] and team["left"] == []
    assert {x["uid"]: x["me"] for x in team["members"]} == {OWNER: False, MEMBER_PRO: True, MEMBER_FREE: False}

    raised = owner("POST", "work-orders", {"position_id": pump, "title": "Replace the seal", "priority": "urgent",
                                           "people": [{"uid": MEMBER_PRO}, {"name": "Acme Pumps"}], "due": "2020-01-01"})
    assert [x["uid"] for x in raised["people"]] == [MEMBER_PRO, None] and raised["priority"] == "urgent"
    other = owner("POST", "work-orders", {"position_id": pump, "title": "Grease it"})["id"]
    assert [w["id"] for w in member("GET", "my-work")["late"]] == [raised["id"]]
    assert [w["id"] for w in member("GET", "work-orders?status=open&person=me")["work_orders"]] == [raised["id"]]
    assert [w["id"] for w in member("GET", "work-orders?status=open&person=nobody")["work_orders"]] == [other]
    assert member("GET", "work-orders?status=open&person=nobody&priority=urgent")["total"] == 0
    got = on["client"].get(f"{M}/work-orders/export?format=csv&person={MEMBER_PRO}", headers=on["as_"](MEMBER_PRO, "t-live"))
    assert got.status_code == 200 and "Replace the seal" in got.text and "Grease it" not in got.text

    changed = member("PATCH", f"work-orders/{other}", {"title": "Grease the bearings", "people": [{"uid": OWNER}],
                                                       "priority": "low", "planned_for": "2030-01-02"})
    assert (changed["title"], changed["assignee"], changed["priority"]) == (
        "Grease the bearings", f"{OWNER}@example.org", "low")
    refused = member("PATCH", f"work-orders/{other}", {"title": "No", "people": [{"uid": "u-nobody"}]}, ok=False)
    assert refused.status_code == 422 and member("GET", f"work-orders/{other}")["title"] == "Grease the bearings"

    both = {"work_order_ids": [raised["id"], other]}
    assert member("POST", "work-orders/assign", both | {"people": []})["changed"] == 2
    assert member("POST", "work-orders/priority", both | {"priority": None})["changed"] == 2
    assert member("POST", "work-orders/planned", both | {"planned_for": "2030-02-01"})["changed"] == 2
    assert member("GET", "work-orders?status=open&person=nobody&priority=none")["total"] == 2

    task = owner("POST", f"positions/{pump}/tasks", {"name": "Check the seal", "interval": 1, "unit": "months"})
    task = task.get("id") or task["tasks"][0]["id"]
    owner("PUT", f"usual/{task}", {"people": [{"uid": MEMBER_FREE}], "priority": "high"})
    seen = member("GET", f"usual/{task}")
    assert ([x["uid"] for x in seen["people"]], seen["priority"]) == ([MEMBER_FREE], "high")
    on["db"].teams.update_one({"_id": "t-live"}, {"$pull": {"members": {"uid": MEMBER_FREE}}})
    [left] = member("GET", "people")["left"]
    assert (left["uid"], left["tasks"]) == (MEMBER_FREE, 1)
    assert member("POST", "people/hand-over", {"uid": MEMBER_FREE, "to": {"uid": MEMBER_PRO}})["tasks"] == 1
    assert member("GET", "people")["left"] == []


def test_a_teams_group_has_a_job_until_one_of_them_takes_it(on):
    owner, member, viewer = _asks(on, OWNER), _asks(on, MEMBER_PRO), _asks(on, MEMBER_FREE)
    pump = owner("POST", "positions", {"name": "Feed pump"})["id"]
    group = owner("POST", "approvals/groups", {"name": "Fitters", "people": [MEMBER_PRO, MEMBER_FREE]})["id"]
    job = owner("POST", "work-orders", {"position_id": pump, "title": "Replace the seal", "people": [{"group_id": group}]})
    assert [(x["name"], x["mine"]) for x in job["people"]] == [("Fitters", False)]
    assert member("GET", "people")["groups"][0]["id"] == group
    for ask in (member, viewer):
        [row] = ask("GET", "my-work")["later"]
        assert row["people"][0]["mine"] is True
    assert viewer("POST", f"work-orders/{job['id']}/take", ok=False).status_code == 402  # may look, and not take
    assert owner("POST", f"work-orders/{job['id']}/take", ok=False).status_code == 422
    assert member("POST", f"work-orders/{job['id']}/take")["people"][0]["uid"] == MEMBER_PRO
    assert viewer("GET", "my-work")["later"] == []
    assert owner("GET", f"work-orders?status=open&person=group:{group}")["total"] == 0
    assert member("POST", "work-orders/none/take", ok=False).status_code == 404
    # An approved change the daily run puts in place names people too, with nobody asking.
    daily = Maintenance(on["store"], TEAM, "scheduler", limited=False)
    assert daily.assign_work_orders([job["id"]], [{"uid": OWNER}])["changed"] == 1
    assert viewer("GET", f"work-orders/{job['id']}")["people"][0]["uid"] == OWNER


def test_who_does_it_is_never_held_for_approval(on):
    owner, member = _asks(on, OWNER), _asks(on, MEMBER_PRO)
    pump = owner("POST", "positions", {"name": "Feed pump"})["id"]
    task = owner("POST", f"positions/{pump}/tasks", {"name": "Check the seal", "interval": 1, "unit": "months"})
    task = task.get("id") or task["tasks"][0]["id"]
    job = owner("POST", "work-orders", {"position_id": pump, "title": "Replace the seal"})["id"]
    owner("POST", "approvals/rules", {"rule": {"what": ["plan_change", "close_job"],
                                               "steps": [{"people": [OWNER, MEMBER_FREE], "need": "any"}]}})
    held = member("PATCH", f"tasks/{task}", {"interval": 2}, ok=False)
    assert held.status_code == 409 and held.json()["needs_approval"]
    member("PUT", f"usual/{task}", {"people": [{"uid": MEMBER_PRO}], "priority": "high"})
    member("POST", "work-orders/assign", {"work_order_ids": [job], "people": [{"uid": MEMBER_PRO}]})
    member("POST", "work-orders/priority", {"work_order_ids": [job], "priority": "urgent"})
    member("POST", "work-orders/planned", {"work_order_ids": [job], "planned_for": "2030-02-01"})
    member("POST", "people/hand-over", {"uid": MEMBER_PRO, "to": {"uid": OWNER}})
    owner("PUT", f"people/{MEMBER_PRO}/rate", {"rate": RATE})
    assert owner("GET", "my-work")["later"][0]["id"] == job


@pytest.mark.parametrize("body,path", [
    ({"work_order_ids": "x", "people": 3}, "work-orders/assign"), ({"work_order_ids": [{}]}, "work-orders/assign"),
    ({"work_order_ids": 7}, "work-orders/priority"), ({}, "work-orders/planned"),
    ({"uid": {"a": 1}}, "people/hand-over"), ({"uid": MEMBER_PRO, "to": []}, "people/hand-over")])
def test_a_request_that_makes_no_sense_is_refused_in_words(on, body, path):
    got = _asks(on, OWNER)("POST", path, body, ok=False)
    assert got.status_code in (404, 422) and got.json()["detail"]


def _every_answer(d, uid, ids):
    """Every page, list and file of the maintenance API that one person can read of a workspace, as text."""
    from backend.tests.maintenance_people import filled, routes

    out = {}
    for route in routes(d["app"]):
        if "GET" not in route.methods or "{" in route.path and "/public" in route.path:
            continue
        path = filled(route.path, ids)
        got = d["client"].get(path, headers=d["as_"](uid, "t-live"))
        out[path] = got.content.decode("utf-8", "replace") if got.headers.get("content-type", "").startswith(
            ("application/json", "text/")) else _unzipped(got.content)
    for tab in ("open", "done"):
        for fmt in ("csv", "xlsx"):
            path = f"{M}/work-orders/export?status={tab}&format={fmt}"
            got = d["client"].get(path, headers=d["as_"](uid, "t-live"))
            assert got.status_code == 200
            out[path] = got.text if fmt == "csv" else _unzipped(got.content)
    return out


def _unzipped(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return "\n".join(z.read(n).decode("utf-8", "replace") for n in z.namelist())
    except zipfile.BadZipFile:
        return data.decode("utf-8", "replace")


def test_a_rate_is_given_to_nobody_but_whoever_runs_the_workspace(on):
    """A member reads every page, list and file there is, and the rate (or a cost worked out from it) is in
    none of them; nor in the export, the log, a webhook or an answer to a change."""
    from backend.maintenance import export_all, webhook_events

    ids = seed(Maintenance(on["store"], TEAM, OWNER))
    owner, member = _asks(on, OWNER), _asks(on, MEMBER_PRO)
    owner("PUT", f"people/{MEMBER_PRO}/rate", {"rate": RATE})
    done = next(w["id"] for w in owner("GET", "work-orders?status=done")["work_orders"])
    answers = []
    for order in (ids["work_order_id"], done):
        answers.append(member("POST", f"work-orders/{order}/labour", {"hours": 3, "uid": MEMBER_PRO}))
    secret = [str(RATE), str(round(RATE * 3, 2)), str(round(RATE * 6, 2))]

    def tells(text):
        return [s for s in secret if s in text]
    assert not tells(json.dumps(answers)) and answers[0]["totals"]["private_rates"] == 1
    told = {path: tells(text) for path, text in _every_answer(on, MEMBER_PRO, ids).items()}
    assert not {p: t for p, t in told.items() if t}
    # The same walk as the owner does find it, so it would have found it for a member too.
    seen = {path for path, text in _every_answer(on, OWNER, ids).items() if tells(text)}
    assert {f"{M}/people", f"{M}/work-orders/{ids['work_order_id']}", f"{M}/work-orders/export?status=open&format=csv",
            f"{M}/work-orders/export?status=done&format=xlsx"} <= seen

    # The file of everything is made once and any member may download it: nobody's rates are in it.
    quiet = Maintenance(on["store"], TEAM, None)
    out = io.BytesIO()
    export_all.write_zip(quiet, out)
    text = _unzipped(out.getvalue())
    assert not tells(text)
    with zipfile.ZipFile(io.BytesIO(out.getvalue())) as z:
        rows = json.loads(z.read("json/labour.json"))
    assert [(r["who"], r["rate"], r["cost"], r["rate_private"]) for r in rows] == [
        (f"{MEMBER_PRO}@example.org", None, None, True)] * 2
    log = on["store"].log.since(0)
    assert not tells(json.dumps([e["payload"] for e in log], default=str))
    assert not tells(str(on["store"].snapshot()))
    sent = [webhook_events.body(quiet, {"id": TEAM, "name": "x"}, w) for e in log
            for w in webhook_events.of_logged({"id": str(e["seq"]), "at": "2026-01-01T00:00:00Z", **e})]
    assert sent and not tells(json.dumps(sent))


def test_a_request_for_approval_never_tells_a_rate(on):
    """Everyone in the team reads a request, so what a job has cost is said in it, and judged, without the
    hours at a private rate, even when whoever closes the job may see them."""
    owner, viewer = _asks(on, OWNER), _asks(on, MEMBER_FREE)
    pump = owner("POST", "positions", {"name": "Feed pump"})["id"]
    owner("PUT", f"people/{MEMBER_PRO}/rate", {"rate": RATE})
    job = owner("POST", "work-orders", {"position_id": pump, "title": "Replace the seal"})["id"]
    owner("POST", f"work-orders/{job}/labour", {"hours": 2, "uid": MEMBER_PRO})
    owner("POST", f"work-orders/{job}/labour", {"hours": 1, "who": "Acme Pumps", "rate": 40})
    assert owner("GET", f"work-orders/{job}")["totals"]["total"] == round(2 * RATE + 40, 2)
    owner("POST", "approvals/rules", {"rule": {"what": ["close_job"], "when": {"cost_from": 30},
                                               "steps": [{"people": [OWNER, MEMBER_FREE], "need": "any"}]}})
    sent = on["client"].post(f"{M}/work-orders/{job}/close", json={}, headers=on["as_"](OWNER, "t-live") | {
        "X-Approval": "send"})
    assert sent.status_code == 202, sent.text
    [asked] = [e["payload"] for e in on["store"].log.since(0) if e["type"] == "approval.requested"]
    assert asked["facts"]["cost"] == 40 and asked["context"]["cost"] == 40
    request = viewer("GET", f"approvals/{asked['id']}")
    assert "Its cost leaves out 1 line of hours at a private rate" in request["says"]
    for text in (sent.text, json.dumps(request), json.dumps(asked)):
        assert str(RATE) not in text and str(round(2 * RATE + 40, 2)) not in text


def test_a_draft_or_a_batch_carries_no_rate(on):
    """What a draft holds is everyone's to read, so a private rate can't be put in one; the hours can."""
    m = maintenance_runtime.opened(user_of(OWNER), TEAM, OWNER, None)
    ids = seed(m)
    m.set_usual_rate(MEMBER_PRO, RATE)
    hours = {"work_order_id": ids["work_order_id"], "hours": 2, "uid": MEMBER_PRO}
    before = m.s.event_count(TEAM)
    for do, args, said in (("work_orders.labour", hours | {"rate": RATE + 1}, "Log these hours on the work order itself"),
                           ("people.set_rate", {"uid": MEMBER_PRO, "rate": RATE + 1}, "isn't allowed")):
        with pytest.raises(Invalid, match=said):
            m.open_draft("Hours", [{"do": do, "args": args}])
    assert m.s.event_count(TEAM) == before and m.people.rates(m.today()) == {MEMBER_PRO: RATE}
    m.open_draft("Hours", [{"do": "work_orders.labour", "args": hours}])
    assert m.people.rates(m.today()) == {MEMBER_PRO: RATE}
    assert str(RATE) not in json.dumps([e["payload"] for e in m.s.log.since(0)], default=str)


def test_only_whoever_runs_the_workspace_sets_a_rate(on):
    owner, member = _asks(on, OWNER), _asks(on, MEMBER_PRO)
    got = member("PUT", f"people/{MEMBER_PRO}/rate", {"rate": 500}, ok=False)
    assert got.status_code == 403
    assert owner("PUT", f"people/{MEMBER_PRO}/rate", {"rate": 50})["can_set_rates"]
    assert owner("PUT", "people/u-nobody/rate", {"rate": 50}, ok=False).status_code == 404
    assert owner("PUT", f"people/{MEMBER_PRO}/rate", {"rate": "lots"}, ok=False).status_code == 422
    assert owner("PUT", f"people/{MEMBER_PRO}/rate", {"rate": -1}, ok=False).status_code == 422
    # An administrator, on a server with its own accounts, is one of the team's owners.
    on["db"].teams.update_one({"_id": "t-live", "members.uid": MEMBER_PRO}, {"$set": {"members.$.role": "owner"}})
    rates = {x["uid"]: x["rate"] for x in member("GET", "people")["members"]}
    assert rates == {OWNER: None, MEMBER_PRO: 50, MEMBER_FREE: None}


CHANGES = [("POST", "work-orders/assign", {"people": []}), ("POST", "work-orders/priority", {"priority": "low"}),
           ("POST", "work-orders/planned", {"planned_for": "2030-01-01"}),
           ("POST", "people/hand-over", {"uid": OWNER}), ("PUT", f"people/{OWNER}/rate", {"rate": 5})]


@pytest.mark.parametrize("uid,team,status", [(MEMBER_FREE, "t-live", 402), (ENDED, None, 402)])
def test_who_may_not_change_it(on, uid, team, status):
    org = f"team:{team}" if team else uid
    ids = seed(Maintenance(on["store"], org, uid))
    ask, before = _asks(on, uid, team), on["store"].event_count(org)
    for method, path, body in [*CHANGES, ("PUT", f"usual/{ids['task_id']}", {"priority": "low"})]:
        body = body | ({"work_order_ids": [ids["work_order_id"]]} if path.startswith("work-orders") else {})
        assert ask(method, path, body, ok=False).status_code == status, path
    assert on["store"].event_count(org) == before
    reads = {path: ask("GET", path, ok=False).status_code for path in ("people", "my-work", f"usual/{ids['task_id']}")}
    assert set(reads.values()) == {200}, reads


def test_a_free_account_has_none_of_it(on):
    ask = _asks(on, FREE, None)
    for method, path, body in [*CHANGES, ("GET", "people", None), ("GET", "my-work", None), ("GET", "usual/x", None)]:
        got = ask(method, path, body, ok=False)
        assert (got.status_code, got.json()["code"]) == (402, "pro_required"), path


def test_a_member_who_may_only_read_sees_their_own_work(on):
    owner, member = _asks(on, OWNER), _asks(on, MEMBER_FREE)
    pump = owner("POST", "positions", {"name": "Feed pump"})["id"]
    wo = owner("POST", "work-orders", {"position_id": pump, "title": "Replace the seal", "people": [{"uid": MEMBER_FREE}]})
    assert [w["id"] for w in member("GET", "my-work")["later"]] == [wo["id"]]


def test_with_work_orders_off_none_of_it_answers(on):
    owner = _asks(on, PRO, None)
    task = seed(Maintenance(on["store"], PRO, PRO))["task_id"]
    owner("PATCH", "settings", {"work_orders": False})
    for path in ("people", "my-work", f"usual/{task}"):
        assert owner("GET", path, ok=False).status_code == 409, path
    assert owner("PUT", f"usual/{task}", {"priority": "low"}, ok=False).status_code == 409


def test_who_does_the_work_as_actions(env):  # noqa: F811
    async def go(client):
        async def call(action, **args):
            return await client.call_tool("maintenance", {"action": action, "args": args})

        pid = _ok(await call("positions.create", name="Feed pump A"))["id"]
        task = _ok(await call("tasks.create", position_id=pid, name="Grease bearings", interval=3, unit="months"))["id"]
        usual = _ok(await call("people.set_usual", target_id=task, people=[{"name": "Acme Pumps"}], priority="high"))
        wo = _ok(await call("work_orders.open", position_id=pid, title="Replace the seal"))["id"]
        given = _ok(await call("people.assign", work_order_ids=[wo], people=[{"uid": "me"}, {"name": "Acme Pumps"}]))
        _ok(await call("people.set_priority", work_order_ids=[wo], priority="urgent"))
        _ok(await call("people.plan", work_order_ids=[wo], planned_for="2030-01-02"))
        mine = _ok(await call("people_data.my_work"))
        found = _ok(await call("people_data.work_orders", person="me", priority="urgent"))["work_orders"]
        team = _ok(await call("people_data.team"))
        rated = _ok(await call("people.set_rate", uid="me", rate=61))
        logged = _ok(await call("work_orders.labour", work_order_id=wo, hours=2, uid="me"))
        batch = _ok(await call("apply", dry_run=False, operations=[
            {"do": "people.assign", "args": {"work_order_ids": [wo], "people": [{"uid": "me"}]}},
            {"do": "people.set_usual", "args": {"target_id": task, "people": []}}]))
        read = _ok(await call("people_data.usual", target_id=task))
        missing = await call("people.assign")
        gone = _ok(await call("people.hand_over", uid=team["members"][0]["uid"]))
        listed = {t.name: t for t in (await client.list_tools()).tools}["maintenance"]
        guide = await client.call_tool("guide", {"action": "maintenance.people.assign"})
        return (usual, given, mine, found, team, rated, logged, batch, read, missing.content[0].text, gone,
                str(listed.input_schema if hasattr(listed, "input_schema") else listed.inputSchema), guide.content[0].text)

    usual, given, mine, found, team, rated, logged, batch, read, missing, gone, listed, guide = _session(env["token"], go)
    assert usual["people"][0]["name"] == "Acme Pumps" and usual["priority"] == "high"
    assert given["changed"] == 1 and [w["id"] for w in mine["later"]] == [w["id"] for w in found]
    assert not team["team"] and len(team["members"]) == 1  # a person's own workspace
    assert rated["members"][0]["rate"] == 61 and logged["totals"]["labour"] == 122
    assert batch["results"][0]["ok"] if "ok" in batch["results"][0] else batch
    assert (read["people"], read["priority"]) == ([], "high")
    assert "work_order_ids" in missing and gone["work_orders"] == 1
    assert "people.assign" not in listed and "lead" in guide


def test_the_seeded_mark_is_a_workspaces_own(on):
    """A person outside the team reads none of its people or work."""
    seed(Maintenance(on["store"], TEAM, OWNER))
    for path in ("people", "my-work", "work-orders?status=open"):
        got = on["client"].get(f"{M}/{path}", headers=on["as_"](OPERATOR, "t-live"))
        assert MARK not in got.text and MEMBER_PRO not in got.text, path
