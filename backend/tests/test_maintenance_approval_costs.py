"""A rule that starts at a cost, on a job with hours at private rates: it goes by the full cost, and nobody
who reads what came of it (whoever sent it, whoever approves it, someone who can only view, a script with an
API token) is told more than the cost without those hours, in words that are the same with or without any."""

import io
import json
import zipfile

import pytest

from backend.maintenance import export_all, runtime, webhook_events
from backend.tests.approvals_support import on_the_app

M = "/api/maintenance"
RATE = 73.31  # a rate no other number in the workspace is
HOURS = 2
SHOWN, FULL = 40, 186.62  # what everyone may read, and with Alex's two hours
SECRET = [str(RATE), str(FULL), "146.62"]


@pytest.fixture()
def web(monkeypatch):
    yield from on_the_app(monkeypatch)


@pytest.fixture()
def pump(web):
    web.db.maintenance_rates.insert_one({"_id": f"{web.org}|alex", "owner_id": web.org, "uid": "alex",
                                         "rates": [{"from": "2020-01-01", "rate": RATE}]})
    return web.m().create_position("Feed pump")["id"]


def _asks(web, uid, path, body=None, method=None, status=200, **more):
    got = web.call(method or ("GET" if body is None else "POST"), f"{M}/{path}", uid, body, **more)
    assert got.status_code == status, got.text
    return got.json()


def _job(web, pump, private=True, typed=SHOWN):
    """A job with hours at a typed rate and, unless not, two of Alex's at theirs."""
    job = _asks(web, "alex", "work-orders", {"position_id": pump, "title": "Fix the seal", "type": "corrective"})["id"]
    _asks(web, "alex", f"work-orders/{job}/labour", {"hours": 1, "who": "Acme Pumps", "rate": typed})
    if private:
        _asks(web, "alex", f"work-orders/{job}/labour", {"hours": HOURS, "uid": "alex"})
    return job


def _rule(web, cost, **more):
    return web.rule("close_job", when={"cost_from": cost}, **more)


def _words(shown, reaches):
    return f"cost {shown}, and with any labour at private rates it reaches this rule's {reaches}"


def _the_tool_opens_the_team(web, monkeypatch):
    """The maintenance tool on the team's workspace, as the app opens it for whoever's token it is."""
    from backend.maintenance.mcp_tools import shared

    monkeypatch.setattr(shared, "own_maintenance", lambda user, **_: runtime.opened(user, web.org, user["uid"], None))


def _tells(text) -> list[str]:
    text = text if isinstance(text, str) else json.dumps(text, default=str)
    return [s for s in SECRET if s in text]


def test_the_rule_goes_by_the_full_cost(web, pump):
    _rule(web, FULL)  # to the cent
    held = _asks(web, "alex", f"work-orders/{_job(web, pump)}/close", {}, status=409)["needs_approval"]
    assert held["cost_note"] == "Cost $40, and with any labour at private rates it reaches this rule's $186.62."
    cheap = _job(web, pump, typed=SHOWN - 1)
    assert _asks(web, "alex", f"work-orders/{cheap}/close", {})["status"] == "closed"


@pytest.mark.parametrize("author", ["alex", "dana"])  # a member, and the owner, who may see what the job cost
def test_nobody_who_reads_a_request_is_told_the_full_cost(web, pump, author, monkeypatch):
    _rule(web, 150)
    job = _job(web, pump)
    held = web.call("POST", f"{M}/work-orders/{job}/close", author, {})
    assert held.status_code == 409 and not _tells(held.text)
    sent = _asks(web, author, f"work-orders/{job}/close", {}, status=202, headers={"X-Approval": "send"})
    asked = sent["sent_for_approval"]["id"]
    said = _words("$40", "$150")
    _the_tool_opens_the_team(web, monkeypatch)
    paths = [f"approvals/{asked}", "approvals", "approvals/waiting", f"approvals/about/{job}", "approvals/history",
             "approvals/settings"]

    def readers():
        """Everything each of them can be given about it."""
        for who, uid in (("author", author), ("approver", "eli"), ("view-only", "fay")):
            for path in paths:
                got = web.call("GET", f"{M}/{path}", uid)
                assert got.status_code == 200, (who, path, got.text)
                yield who, path, got.text
        for uid in ("alex", "eli", "dana"):  # a script, with their API tokens
            jobs = [("get.work_order", {"id": job}), ("list.work_orders", {})] if uid != "dana" else []
            for do, args in (("get.approval", {"id": asked}), ("list.approvals", {}), *jobs):
                got = web.call("POST", f"/api/v1/maintenance/{do}", uid, args, bearer=web.token(uid))
                assert got.status_code == 200, (uid, do, got.text)
                yield f"{uid}'s script", paths[0] if do == "get.approval" else do, got.text
    answers = list(readers())
    assert not {(who, path): _tells(text) for who, path, text in answers if _tells(text)} and not _tells(sent)
    for who, path, text in answers:
        if path == paths[0]:
            assert said in json.loads(text)["facts"], who
    # The job itself still tells only the owner.
    whole = _asks(web, "dana", f"work-orders/{job}")
    assert whole["totals"]["total"] == FULL and _asks(web, "fay", f"work-orders/{job}")["totals"]["total"] == SHOWN

    # Approved and made: nothing kept or sent anywhere has it either.
    assert _asks(web, "eli", f"approvals/{asked}/answer", {"answer": "approve"})["status"] == "approved"
    assert web.m().work_order(job)["status"] == "closed"
    assert not {(who, path): _tells(text) for who, path, text in readers() if _tells(text)}
    events = web.events()
    assert not _tells(events) and not _tells(str(web.store.snapshot()))
    asked_for = next(p for t, p in events if t == "approval.requested")
    assert (asked_for["facts"]["cost"], asked_for["facts"]["cost_from"]) == (SHOWN, [150])
    quiet = web.m(None)
    bodies = [webhook_events.body(quiet, {"id": "t1", "name": "x"}, w) for e in web.store.log.since(0)
              for w in webhook_events.of_logged({"id": str(e["seq"]), "at": "2027-01-01T00:00:00Z", **e})]
    assert bodies and not _tells(bodies)
    out = io.BytesIO()
    export_all.write_zip(quiet, out)
    with zipfile.ZipFile(io.BytesIO(out.getvalue())) as z:
        assert not _tells("\n".join(z.read(n).decode("utf-8", "replace") for n in z.namelist()))


def test_the_tool_and_the_api_say_it_the_same_way(web, pump, mcp_on, monkeypatch):
    from backend.tests.test_maintenance_mcp import _session

    _the_tool_opens_the_team(web, monkeypatch)
    _rule(web, 150)
    job, note = _job(web, pump), f"Cost{_words('$40', '$150')[4:]}."
    before = web.events()
    close = {"work_order_id": job}
    got = web.call("POST", "/api/v1/maintenance/work_orders.close", "alex", close, bearer=web.token("alex"))
    assert got.status_code == 409 and got.json()["needs_approval"]["cost_note"] == note and note in got.text
    tried = web.call("POST", "/api/v1/maintenance/apply", "alex", {"dry_run": True, "operations": [
        {"do": "work_orders.labour", "args": {"work_order_id": job, "hours": 1, "uid": "alex"}},
        {"do": "work_orders.close", "args": close}]}, bearer=web.token("alex"))
    assert tried.status_code == 200 and tried.json()["needs_approval"]["cost_note"] == note

    async def go(client):
        held = await client.call_tool("maintenance", {"action": "work_orders.close", "args": close})
        sent = await client.call_tool("maintenance", {"action": "approvals.send", "args": {
            "changes": [{"do": "work_orders.close", "args": close}], "reason": "Done"}})
        found = await client.call_tool("maintenance", {"action": "list.approvals", "args": {}})
        id = json.loads(found.content[0].text)["requests"][0]["id"]
        one = await client.call_tool("maintenance", {"action": "get.approval", "args": {"id": id}})
        return [x.content[0].text for x in (held, sent, found, one)]
    assert web.events() == before
    said = _session(web.token("alex"), go)
    assert note in said[0] and note[1:-1] in said[3]
    assert not [t for t in (got.text, tried.text, *said) if _tells(t)]


def test_hours_logged_and_a_job_closed_together_count_too(web, pump, monkeypatch):
    """In a batch the job's hours aren't in the workspace yet when it's matched, and an approved batch is made
    with nobody asking: its hours still have their price."""
    _the_tool_opens_the_team(web, monkeypatch)
    _rule(web, 150)
    job = _job(web, pump, private=False)
    batch = [{"do": "work_orders.labour", "args": {"work_order_id": job, "hours": HOURS, "uid": "alex"}},
             {"do": "work_orders.close", "args": {"work_order_id": job}}]
    got = web.call("POST", "/api/v1/maintenance/approvals.send", "alex", {"changes": batch, "reason": "Done"},
                   bearer=web.token("alex"))
    assert got.status_code in (200, 202), got.text
    asked = next(p for t, p in web.events() if t == "approval.requested")
    assert _asks(web, "eli", f"approvals/{asked['id']}/answer", {"answer": "approve"})["done"] is True
    assert _asks(web, "dana", f"work-orders/{job}")["totals"]["total"] == FULL
    seen = _asks(web, "fay", f"work-orders/{job}")
    assert (seen["totals"]["total"], seen["totals"]["private_rates"], seen["status"]) == (SHOWN, 1, "closed")
    assert not _tells(web.events())


def test_the_words_are_the_same_with_no_private_labour(web, pump):
    """Or they'd say whether there is any."""
    _rule(web, 150)
    without = _asks(web, "alex", f"work-orders/{_job(web, pump, private=False, typed=200)}/close", {}, status=409)
    with_some = _asks(web, "alex", f"work-orders/{_job(web, pump)}/close", {}, status=409)
    notes = [x["needs_approval"]["cost_note"] for x in (without, with_some)]
    assert notes[0].replace("$200", "$40") == notes[1]
    assert [x["needs_approval"]["facts"][0] for x in (without, with_some)] == [_words("$200", "$150"), _words("$40", "$150")]


def test_a_job_held_by_a_rule_on_no_cost_says_what_its_cost_leaves_out(web, pump):
    web.rule("close_job")
    for private in (True, False):
        held = _asks(web, "alex", f"work-orders/{_job(web, pump, private)}/close", {}, status=409)["needs_approval"]
        assert held["cost_note"] is None
        assert "cost $40, without any labour at private rates" in held["facts"]


def test_trying_a_change_says_it_the_same_way(web, pump):
    rule = _rule(web, 150)
    tried = _asks(web, "fay", "approvals/try", {"kind": "close_job", "context": {"cost": 200}})
    assert tried["waits"] and tried["cost_note"] == f"Cost{_words('$200', '$150')[4:]}."
    real = _asks(web, "fay", "approvals/try", {"kind": "close_job", "context": {"work_order_ids": [_job(web, pump)]}})
    assert real["waits"] and _words("$40", "$150") in real["facts"] and not _tells(real)
    # A plan change has no labour in its cost, so nothing is said of it.
    web.rule("plan_change", when={"cost_from": 100})
    plan = _asks(web, "fay", "approvals/try", {"kind": "plan_change", "context": {"cost": 200}})
    assert plan["waits"] and plan["cost_note"] is None and plan["facts"] == ["cost $200"]
    assert rule


def test_trying_costs_until_a_rule_holds_tells_nobody_what_a_job_cost(web, pump):
    """A cost made up beside a real job is taken as it is, whatever hours come with it; a rule nobody saved, which
    could be tried at any amount, is tried on a real job only by whoever may see what it cost."""
    _rule(web, 150)
    job = _job(web, pump)
    labour = [{"id": "x", "uid": "alex", "on": "2027-01-03", "hours": 100}]
    for context in ({"cost": 149, "work_order_ids": [job]}, {"cost": 149, "private_labour": labour},
                    {"cost": 1, "also": [{"kind": "close_job", "cost": 149, "private_labour": labour}]}):
        assert not _asks(web, "alex", "approvals/try", {"kind": "close_job", "context": context})["waits"], context
    rule = {"what": ["close_job"], "when": {"cost_from": 100}, "steps": [{"people": ["eli", "fay"]}]}
    body = {"kind": "close_job", "context": {"work_order_ids": [job]}, "rule": rule}
    also = {**body, "context": {"cost": 1, "also": [{"kind": "close_job", "work_order_ids": [job]}]}}
    for uid in ("alex", "fay"):
        for one in (body, also):
            why = _asks(web, uid, "approvals/try", one, status=403)["detail"]
            assert "rule that isn't saved" in why
    assert _asks(web, "dana", "approvals/try", body)["waits"]
    assert _asks(web, "alex", "approvals/try", {**body, "context": {"cost": 120}})["waits"]


def test_the_rates_are_still_only_in_their_own_collections(web, pump):
    """Matching a rule writes the full cost nowhere."""
    _rule(web, 150)
    _asks(web, "alex", f"work-orders/{_job(web, pump)}/close", {}, status=202, headers={"X-Approval": "send"})
    assert runtime._store is web.store
    holds = {name for name in web.db.list_collection_names() if _tells(str(list(web.db[name].find())))}
    assert holds == {"maintenance_rates", "maintenance_line_rates"}
