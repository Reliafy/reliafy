"""Who may put a close right, and who has to agree (Dec 2026): a rule on closing covers it, somebody who can only look
can't, and the same over the API, as an agent's action and to whoever a webhook tells."""

import pytest

from backend.maintenance import webhook_events
from backend.maintenance.approvals.gate import Held
from backend.tests.approvals_support import ORG, Crew, sent
from backend.tests.maintenance_people import MEMBER_FREE, MEMBER_PRO, OWNER
from backend.tests.test_maintenance_mcp import _do, _ok, _session, env  # noqa: F401 - a fixture
from backend.tests.test_maintenance_people_api import _asks, on  # noqa: F401 - a fixture

ANY = [(["eli", "fay"], "any")]
NEW = {"kind": "replace", "reason": "failure", "new_item": {"name": "Pump B"}}


@pytest.fixture()
def crew(monkeypatch):
    return Crew(monkeypatch, ("Alex", "Bea", "Dana", "Eli", "Fay"))


@pytest.fixture()
def closed(crew):
    """A pump greased monthly, whose job was closed on 2 Jan with a new pump it never had."""
    m = crew.system()
    pump = m.create_position("Feed pump")["id"]
    m.fit(pump, new_item={"name": "Pump A"}, on="2025-01-10")
    grease = m.create_task(pump, "Grease it", 1, "months", last_done="2026-12-01")["id"]
    job = m.open_work_order(None, None, "preventive", grease)["id"]
    m.close_work_order(job, [NEW], on="2027-01-02", notes="Done")
    return {"pump": pump, "grease": grease, "job": job}


# ---- a rule on closing ------------------------------------------------------------------------------

def test_a_rule_on_closing_covers_putting_one_right(crew, closed):
    crew.rule("close_job", ANY)
    alex, job = crew.on("alex"), closed["job"]
    before = crew.store.event_count(ORG)
    for change in (lambda: alex.correct_close(job, "Only repaired", actions=[{"kind": "repair"}]),
                   lambda: alex.correct_close(job, "Typo", notes="Done, all good"),
                   lambda: alex.reopen_work_order(job, "The wrong job")):
        with pytest.raises(Held):
            change()
    assert crew.store.event_count(ORG) == before
    with pytest.raises(Held) as held:
        alex.correct_close(job, "Only repaired", on="2027-01-01", actions=[{"kind": "repair"}])
    assert held.value.answer["says"] == [
        "Correct the close of job #1 “Grease it”: it was repaired, not replaced; it was done on 1 Jan 2027, not 2 Jan 2027",
        "Why: Only repaired"]

    request = sent(lambda: alex.correct_close(job, "Only repaired", actions=[{"kind": "repair"}]))
    assert alex.position(closed["pump"])["fitted"]["item"]["name"] == "Pump B"
    crew.day = "2027-01-05"
    assert crew.on("eli").answer_approval(request["id"], "approve")["done"] is True
    out = crew.on("alex").work_order(job)
    assert [a["kind"] for a in out["actions"]] == ["repair"] and out["closed"] == "2027-01-02"
    assert crew.on("alex").position(closed["pump"])["fitted"]["item"]["name"] == "Pump A"
    # It's Alex's correction, whoever agreed to it.
    assert out["corrections"][-1]["by_name"] == "Alex"
    told = [r["text"] for r in crew.on("alex").job_history(job)["rows"]]
    assert told[:3] == ["Close corrected: it was repaired, not replaced", "Approved", "Sent for approval"]
    crew.same_after_rebuild()


def test_a_reopening_waits_too_and_one_that_cant_be_done_any_more_says_so(crew, closed):
    crew.rule("close_job", ANY)
    first = sent(lambda: crew.on("alex").reopen_work_order(closed["job"], "The wrong job"))
    crew.system().close_work_order(
        crew.system().open_work_order(closed["pump"], "Again")["id"], [NEW | {"new_item": {"name": "Pump C"}}], on="2027-01-03")
    out = crew.on("eli").answer_approval(first["id"], "approve")
    assert out["done"] is False and "Pump B, which it fitted, came out again on 3 Jan 2027 (job #2)" in str(out)
    assert crew.on("alex").work_order(closed["job"])["status"] == "closed"


def test_a_cheap_close_cant_be_made_a_dear_one_unasked(crew, closed):
    """Closing at 1,000 or more is asked about. Closed at nothing, it's to be put right with a part that cost 1,200."""
    m = crew.system()
    store = m.create_location("Store")["id"]
    part = m.create_part("P-1", "Pump", unit_cost=1200)["id"]
    m.adjust_stock(part, store, 2, "bought")
    crew.rule("close_job", ANY, {"cost_from": 1000})
    alex, job = crew.on("alex"), closed["job"]
    dear = [{"kind": "repair", "part_id": part, "quantity": 1, "from_location_id": store}]
    with pytest.raises(Held):
        alex.correct_close(job, "It used a pump", actions=dear)
    assert alex.part(part)["on_hand"] == 2
    assert alex.correct_close(job, "Only repaired", actions=[{"kind": "repair"}])["status"] == "closed"


def test_a_rule_on_the_plan_isnt_asked_about_what_the_first_close_changed(crew, closed):
    """The first close made the next one count from the day it was done, a plan change somebody agreed to. The day put
    right changes nothing more in the plan; saying so of another task does, and nothing is left half made."""
    m = crew.system()
    clean = m.create_task(closed["pump"], "Clean it", 1, "months", last_done="2026-12-01")["id"]
    m.set_task_counts_from(clean, "plan")
    job = m.open_work_order(None, None, "preventive", clean)["id"]
    m.close_work_order(job, [], on="2027-01-03", count_from_done=[clean])
    crew.rule("plan_change", ANY)
    out = crew.on("alex").correct_close(job, "Wrong day", on="2027-01-02")
    assert out["closed"] == "2027-01-02" and crew.task(clean)["counts_from"]["value"] == "done"
    assert crew.task(clean)["last_done"] == "2027-01-02"
    crew.same_after_rebuild()

    from backend.maintenance.approvals.gate import NotLookedAt

    crew.system().set_task_counts_from(closed["grease"], "plan")
    before = crew.store.event_count(ORG)
    with pytest.raises(NotLookedAt):  # a way in that forgot to ask, stopped before the first event
        crew.on("alex").correct_close(closed["job"], "Count from it", count_from_done=[closed["grease"]])
    assert crew.store.event_count(ORG) == before


# ---- over the API, and as an action -------------------------------------------------------------------

def _closed_over_the_api(owner) -> tuple[str, str]:
    pump = owner("POST", "positions", {"name": "Feed pump"})["id"]
    owner("POST", f"positions/{pump}/fit", {"new_item": {"name": "Pump A"}, "on": "2025-01-10"})
    job = owner("POST", "work-orders", {"position_id": pump, "title": "Leaking"})["id"]
    owner("POST", f"work-orders/{job}/close", {"actions": [NEW], "on": "2026-12-20", "notes": "Done"})
    return pump, job


def test_over_the_api_and_somebody_who_can_only_look_cant(on):  # noqa: F811 - the fixture
    owner, member, viewer = _asks(on, OWNER), _asks(on, MEMBER_PRO), _asks(on, MEMBER_FREE)
    _, job = _closed_over_the_api(owner)
    read = viewer("GET", f"work-orders/{job}/close-answers")
    assert (read["can"], read["in_the_way"], read["said"]["on"]) == (True, [], "2026-12-20")
    [action] = read["answers"]["actions"]
    assert (action["kind"], action["reason"], read["names"][action["item_id"]]) == ("replace", "failure", "Pump B")
    for path, body in (("correct-close", {"reason": "Wrong", "notes": "x"}), ("reopen", {"reason": "Wrong"})):
        assert viewer("POST", f"work-orders/{job}/{path}", body, ok=False).status_code in (402, 403)
        assert member("POST", f"work-orders/{job}/{path}", {}, ok=False).status_code == 422  # no reason
    out = member("POST", f"work-orders/{job}/correct-close", {"reason": "Repaired", "actions": [{"kind": "repair"}]})
    assert out["corrected"]["words"] == ["it was repaired, not replaced"] and out["close_notes"] == "Done"
    rows = viewer("GET", f"work-orders/{job}/history")["rows"]
    assert rows[0]["text"] == "Close corrected: it was repaired, not replaced" and rows[-1]["text"] == "Raised"
    assert rows[0]["by_name"] and rows[0]["by_name"] != rows[1]["by_name"]
    assert member("POST", f"work-orders/{job}/reopen", {"reason": "The wrong pump"})["status"] == "open"


def test_as_an_agents_action(env):  # noqa: F811 - the fixture
    async def go(client):
        async def do(action, **args):
            return _ok(await _do(client, "maintenance", action, **args))

        pump = (await do("positions.create", name="Feed pump"))["id"]
        await do("fitments.fit", position_id=pump, item_name="Pump A", on="2025-01-10")
        job = (await do("work_orders.open", position_id=pump, title="Leaking"))["id"]
        await do("work_orders.close", work_order_id=job, actions=[NEW], on="2026-10-01")
        right = await do("work_orders.correct_close", work_order_id=job, reason="Repaired", actions=[{"kind": "repair"}])
        again = await do("work_orders.reopen", work_order_id=job, reason="The wrong pump")
        missing = await _do(client, "maintenance", "work_orders.reopen", work_order_id=job)
        guide = await client.call_tool("guide", {"action": "maintenance.work_orders.correct_close"})
        return right, again, missing, guide.content[0].text

    right, again, missing, guide = _session(env["token"], go)
    assert right["corrected"]["words"] == ["it was repaired, not replaced"]
    assert again["status"] == "open" and [c["how"] for c in again["corrections"]] == ["corrected", "reopened"]
    assert missing.is_error and "needs" in missing.content[0].text and "reason" in missing.content[0].text
    assert "the day it was done, what was done, the closing notes" in guide


# ---- whoever a webhook tells ---------------------------------------------------------------------------

def test_a_webhook_hears_of_each_once(crew, closed):
    m, job = crew.system(), closed["job"]

    def heard(change) -> list[tuple]:
        seq = crew.store.event_count(ORG)
        change()
        return [(x["type"], webhook_events.body(m, {"id": "t", "name": "Plant"}, x)["data"])
                for e in crew.store.events(ORG, 100, since=seq) for x in webhook_events.of_logged(e)]

    [(kind, body)] = heard(lambda: m.correct_close(job, "Only repaired", actions=[{"kind": "repair"}]))
    assert kind == "work_order.closed" and body["work_order"]["corrected"] is True
    assert [a["kind"] for a in body["work_order"]["actions"]] == ["repair"]
    [(kind, body)] = heard(lambda: m.reopen_work_order(job, "The wrong job"))
    assert kind == "work_order.reopened" and body["work_order"]["status"] == "open"
    assert body["reopened"]["reason"] == "The wrong job"
