"""A change sent for approval again: it's asked under every rule that everything in it meets today, as it would be the
first time, and nothing in it is made until each rule's people have said yes. Made-up plant and people."""

import pytest

from backend.maintenance.approvals import gate
from backend.maintenance.core.errors import Invalid
from backend.tests.approvals_support import ORG, Crew, change, on_the_app, sent
from backend.tests.test_maintenance_mcp import _session

M, API = "/api/maintenance", "/api/v1/maintenance"
PLAN_PEOPLE, JOB_PEOPLE, VISIT_PEOPLE = "Dana and Eli", "Fay and Gus", "Bea and Cam"


@pytest.fixture()
def crew(monkeypatch):
    return Crew(monkeypatch, ("Alex", "Bea", "Cam", "Dana", "Eli", "Fay", "Gus"), today="2027-01-08")


@pytest.fixture()
def plant(crew):
    """A pump with two monthly tasks and two open jobs."""
    m = crew.acting("alex")
    pump = m.create_position("Feed pump")["id"]
    grease, walk = (m.create_task(pump, name, 1, "months", start="2027-01-20")["id"] for name in ("Grease", "Walk round"))
    jobs = [m.open_work_order(pump, title, type="corrective")["id"] for title in ("Fix the seal", "Fix the guard")]
    return {"pump": pump, "grease": grease, "walk": walk, "job": jobs[0], "other": jobs[1]}


def _close(job: str) -> dict:
    return {"do": "work_orders.close", "args": {"work_order_id": job}}


def _skip(task: str) -> dict:
    return {"do": "visits.skip", "args": {"target_id": task, "reason": "Greased last week"}}


def _rules(crew, *which) -> list[str]:
    people = {"plan_change": ["eli", "dana"], "close_job": ["fay", "gus"], "skip_visit": ["bea", "cam"]}
    return [crew.rule(what, [(people[what], "any")]) for what in which]


def _who(request: dict) -> set[str]:
    return {a["name"] for s in request["steps"] for a in s["asks"]}


def _back(crew, request: dict, how: str = "send_back", by: str = "eli") -> None:
    if how == "withdraw":
        crew.on("alex").withdraw_approval(request["id"])
    elif how != "waiting":
        crew.on(by).answer_approval(request["id"], how, "Say more about why.")


def _as_a_first_sending_would(crew, draft: str, again) -> dict:
    """The draft sent again (``again()``): who's asked and what they read are what sending it afresh would say."""
    first = crew.on("alex").preview_draft(draft, record=False)["needs_approval"]
    request = again()
    assert (request["kind"], request["says"]) == (first["kind"], first["says"])
    assert [[a["text"] for a in s["asks"]] for s in request["steps"]] == first["steps"]
    assert {r["id"] for r in request["rules"]} == {r["id"] for r in first["rules"]}
    return request


def _made_once_all_agree(crew, request: dict, *people: str) -> None:
    """Nothing it holds is made until each of these has said yes; then all of it is."""
    def told() -> list:
        return [e["type"] for e in crew.store.log.since(0) if not e["type"].startswith("approval.")]

    before = told()
    for uid in people[:-1]:
        r = crew.on(uid).answer_approval(request["id"], "approve")
        assert (r["status"], r["done"]) == ("waiting", None) and told() == before
    r = crew.on(people[-1]).answer_approval(request["id"], "approve")
    assert (r["status"], r["done"], r["why_not_done"]) == ("approved", True, None)
    assert len(told()) > len(before)
    crew.same_after_rebuild()


def _state(crew, plant) -> tuple:
    return crew.task(plant["grease"])["interval"], crew.acting("alex").work_order(plant["job"])["status"]


# ---- a draft ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("how", ["send_back", "reject", "withdraw", "waiting"])
def test_a_draft_of_two_kinds_asks_both_rules_people_each_time_its_sent(crew, plant, how):
    _rules(crew, "plan_change", "close_job")
    d = crew.on("alex").open_draft("Two things", [change(plant["grease"], interval=2), _close(plant["job"])])["id"]
    first = sent(lambda: crew.on("alex").issue_draft(d))
    assert _who(first) == {PLAN_PEOPLE, JOB_PEOPLE}
    _back(crew, first, how)

    def again():
        return crew.on("alex").ask_approval_again(first["id"])

    r = again() if how == "waiting" else _as_a_first_sending_would(crew, d, again)
    assert _who(r) == {PLAN_PEOPLE, JOB_PEOPLE} and r["says"] == first["says"] and r["replaces"] == first["id"]
    assert _state(crew, plant) == (1, "open")
    _made_once_all_agree(crew, r, "eli", "fay")
    assert _state(crew, plant) == (2, "closed")


def test_edited_while_its_back_its_asked_about_as_it_is_now(crew, plant):
    _rules(crew, "plan_change", "close_job")
    d = crew.on("alex").open_draft("Two things", [change(plant["grease"], interval=2), _close(plant["job"])])["id"]
    first = sent(lambda: crew.on("alex").issue_draft(d))
    _back(crew, first)
    # Gus puts something in it, so it's his change too.
    crew.on("gus").edit_draft(d, [change(plant["grease"], interval=3), _close(plant["job"]), _close(plant["other"])])
    r = _as_a_first_sending_would(crew, d, lambda: crew.on("alex").ask_approval_again(first["id"]))
    assert _who(r) == {PLAN_PEOPLE, JOB_PEOPLE} and len(r["says"]) == 3
    with pytest.raises(Invalid, match="your own change"):
        crew.on("gus").answer_approval(r["id"], "approve")
    _made_once_all_agree(crew, r, "fay", "eli")
    assert _state(crew, plant) == (3, "closed")
    assert crew.acting("alex").work_order(plant["other"])["status"] == "closed"


@pytest.mark.parametrize("left", ["plan", "job"])
def test_with_one_of_its_kinds_taken_out_only_the_others_people_are_asked(crew, plant, left):
    _rules(crew, "plan_change", "close_job")
    both = {"plan": change(plant["grease"], interval=2), "job": _close(plant["job"])}
    d = crew.on("alex").open_draft("Two things", list(both.values()))["id"]
    first = sent(lambda: crew.on("alex").issue_draft(d))
    _back(crew, first)
    crew.on("alex").edit_draft(d, [both[left]])
    r = _as_a_first_sending_would(crew, d, lambda: crew.on("alex").ask_approval_again(first["id"]))
    assert (r["kind"], _who(r)) == {"plan": ("plan_change", {PLAN_PEOPLE}), "job": ("close_job", {JOB_PEOPLE})}[left]
    _made_once_all_agree(crew, r, {"plan": "eli", "job": "fay"}[left])
    assert _state(crew, plant) == {"plan": (2, "open"), "job": (1, "closed")}[left]


@pytest.mark.parametrize("added", ["close", "skip", "both"])
def test_a_change_added_while_its_back_brings_in_the_rule_it_meets(crew, plant, added):
    _rules(crew, "plan_change", "close_job", "skip_visit")
    mine = change(plant["grease"], interval=2)
    d = crew.on("alex").open_draft("One thing", [mine])["id"]
    first = sent(lambda: crew.on("alex").issue_draft(d))
    assert _who(first) == {PLAN_PEOPLE}
    _back(crew, first)
    more = {"close": [_close(plant["job"])], "skip": [_skip(plant["walk"])],
            "both": [_close(plant["job"]), _skip(plant["walk"])]}[added]
    crew.on("alex").edit_draft(d, [mine, *more])
    r = _as_a_first_sending_would(crew, d, lambda: crew.on("alex").ask_approval_again(first["id"]))
    people = {"close": [JOB_PEOPLE], "skip": [VISIT_PEOPLE], "both": [JOB_PEOPLE, VISIT_PEOPLE]}[added]
    assert _who(r) == {PLAN_PEOPLE, *people}
    due = crew.task(plant["walk"])["next_due"]
    _made_once_all_agree(crew, r, "eli", *{"close": ["fay"], "skip": ["bea"], "both": ["fay", "bea"]}[added])
    assert _state(crew, plant) == (2, "open" if added == "skip" else "closed")
    assert (crew.task(plant["walk"])["next_due"] != due) == (added != "close")


@pytest.mark.parametrize("how", ["send_back", "waiting"])
def test_a_rule_added_between_is_asked_under(crew, plant, how):
    _rules(crew, "plan_change")
    d = crew.on("alex").open_draft("Two things", [change(plant["grease"], interval=2), _close(plant["job"])])["id"]
    first = sent(lambda: crew.on("alex").issue_draft(d))
    assert _who(first) == {PLAN_PEOPLE}
    _rules(crew, "close_job")
    _back(crew, first, how)
    r = crew.on("alex").ask_approval_again(first["id"])
    assert _who(r) == {PLAN_PEOPLE, JOB_PEOPLE}
    _made_once_all_agree(crew, r, "eli", "gus")


def test_a_rules_people_changed_between_todays_are_asked(crew, plant):
    _, jobs = _rules(crew, "plan_change", "close_job")
    d = crew.on("alex").open_draft("Two things", [change(plant["grease"], interval=2), _close(plant["job"])])["id"]
    first = sent(lambda: crew.on("alex").issue_draft(d))
    _back(crew, first)
    dana = crew.on("dana")
    rev = next(x["rev"] for x in dana.approval_settings()["rules"] if x["id"] == jobs)
    dana.save_approval_rule({"what": ["close_job"], "steps": [{"people": ["bea", "cam"], "need": "all"}]}, jobs, rev=rev)
    r = _as_a_first_sending_would(crew, d, lambda: crew.on("alex").ask_approval_again(first["id"]))
    assert _who(r) == {PLAN_PEOPLE, "Bea and Cam"}
    with pytest.raises(Invalid, match="isn't waiting for you"):
        crew.on("fay").answer_approval(r["id"], "approve")
    _made_once_all_agree(crew, r, "bea", "eli", "cam")


def test_a_change_added_as_its_being_sent_again_is_asked_about_too(crew, plant, monkeypatch):
    """Somebody else saves the draft between its being looked at and the request being written: it's looked at again."""
    _rules(crew, "plan_change", "close_job")
    mine = change(plant["grease"], interval=2)
    d = crew.on("alex").open_draft("One thing", [mine])["id"]
    first = sent(lambda: crew.on("alex").issue_draft(d))
    _back(crew, first)
    alex, saved = crew.on("alex"), []
    tried = type(alex)._try_changes

    def meanwhile(m, *args, **kwargs):
        trial = tried(m, *args, **kwargs)
        if not saved:
            saved.append(1)
            crew.on("bea").edit_draft(d, [mine, _close(plant["job"])])
        return trial

    monkeypatch.setattr(type(alex), "_try_changes", meanwhile)
    r = alex.ask_approval_again(first["id"])
    assert _who(r) == {PLAN_PEOPLE, JOB_PEOPLE}
    _made_once_all_agree(crew, r, "eli", "fay")


def test_a_draft_no_rule_covers_any_more_isnt_sent(crew, plant):
    _rules(crew, "plan_change", "close_job")
    d = crew.on("alex").open_draft("Two things", [change(plant["grease"], interval=2), _close(plant["job"])])["id"]
    first = sent(lambda: crew.on("alex").issue_draft(d))
    _back(crew, first)
    crew.on("alex").edit_draft(d, [{"do": "positions.update", "args": {"position_id": plant["pump"], "description": "By the gate"}}])
    before = crew.store.log.since(0)
    with pytest.raises(Invalid, match="No approval rule covers this.*Go ahead and make the change"):
        crew.on("alex").ask_approval_again(first["id"])
    assert crew.store.log.since(0) == before
    crew.on("alex").issue_draft(d)
    with pytest.raises(Invalid, match="has been made since"):  # and nothing is written about a draft that's over
        crew.on("alex").ask_approval_again(first["id"])
    seen = crew.on("alex").approval_request(first["id"])
    assert seen["can"]["ask_again"] is False and seen["why_not_again"].startswith("The change has been made since")
    assert len(crew.store.log.since(0)) == len(before) + 1
    crew.same_after_rebuild()


def test_approved_on_part_of_what_it_holds_none_of_it_is_made_and_its_sent_whole(crew, plant):
    """A request that asked about the plan change alone, on a draft that closes a job too."""
    _rules(crew, "plan_change", "close_job")
    d = crew.on("alex").open_draft("Two things", [change(plant["grease"], interval=2), _close(plant["job"])])["id"]
    part = crew.on("alex").request_approval("plan_change", {"task_ids": [plant["grease"]]}, d, d)
    assert _who(part) == {PLAN_PEOPLE}
    r = crew.on("eli").answer_approval(part["id"], "approve")
    assert r["done"] is False and "nobody was asked about when it was sent, so none of it was made" in r["why_not_done"]
    assert _state(crew, plant) == (1, "open") and crew.store.node(ORG, d)["status"] == "open"
    r = crew.on("eli").retry_approved(part["id"])  # its yes was to part of it: trying again makes nothing either
    assert r["done"] is False and _state(crew, plant) == (1, "open")
    whole = sent(lambda: crew.on("alex").issue_draft(d))
    assert _who(whole) == {PLAN_PEOPLE, JOB_PEOPLE}
    _made_once_all_agree(crew, whole, "eli", "fay")
    assert _state(crew, plant) == (2, "closed")


def test_a_request_shows_on_every_job_it_would_close(crew, plant):
    _rules(crew, "plan_change", "close_job")
    d = crew.on("alex").open_draft("Three", [change(plant["grease"], interval=2), _close(plant["job"]), _close(plant["other"])])["id"]
    r = sent(lambda: crew.on("alex").issue_draft(d))
    for about in (plant["grease"], plant["job"], plant["other"], d):
        assert [x["id"] for x in crew.on("eli").approvals_about(about)] == [r["id"]]
    crew.same_after_rebuild()


# ---- one change ---------------------------------------------------------------------------------------

def _one(crew, plant):
    one = change(plant["grease"], interval=2)
    return one, sent(lambda: gate.through(crew.on("alex"), gate.Change(
        "plan", lambda m: m.update_task(plant["grease"], interval=2), lambda: [one])))


def test_one_change_sent_again_as_it_was_is_still_one_change(crew, plant):
    _rules(crew, "plan_change")
    _, first = _one(crew, plant)
    _back(crew, first)
    r = crew.on("alex").ask_approval_again(first["id"])
    assert r["subject"] == first["subject"] == {"id": plant["grease"], "name": "Grease", "label": "Task"}
    assert r["goes_with_it"] is True and r["can"]["ask_again"] is True and r["why_not_again"] is None
    crew.on("alex").withdraw_approval(r["id"])  # taken back, the draft that only held it goes too
    assert crew.store.node(ORG, r["draft_id"])["status"] == "withdrawn"


def test_one_change_taken_back_isnt_offered_to_be_sent_again(crew, plant):
    """Its draft went with it, so it says to make the change again, to those who could have sent it."""
    _rules(crew, "plan_change")
    _, first = _one(crew, plant)
    seen = crew.on("alex").withdraw_approval(first["id"])
    assert (seen["status"], seen["can"]["ask_again"]) == ("withdrawn", False)
    assert seen["why_not_again"] == ("This was withdrawn, so there's nothing to send again. If the change is still wanted, "
                                     "make it again.")
    assert crew.on("dana").approval_request(first["id"])["why_not_again"] == seen["why_not_again"]
    assert crew.on("bea").approval_request(first["id"])["why_not_again"] is None
    before = crew.store.log.since(0)
    with pytest.raises(Invalid, match="there's nothing to send again.*make it again"):
        crew.on("alex").ask_approval_again(first["id"])
    assert crew.store.log.since(0) == before
    _, afresh = _one(crew, plant)  # made again, it's a new request
    _made_once_all_agree(crew, afresh, "eli")


@pytest.mark.parametrize("what", ["draft", "skip"])
def test_what_a_withdrawn_request_leaves_can_be_sent_again(crew, plant, what):
    """A draft somebody keeps, and a change kept on its request, are still there after."""
    _rules(crew, "plan_change", "skip_visit")
    if what == "draft":
        d = crew.on("alex").open_draft("Mine", [change(plant["grease"], interval=2)])["id"]
        first = sent(lambda: crew.on("alex").issue_draft(d))
    else:
        first = sent(lambda: crew.on("alex").skip_visit(plant["grease"], "Greased last week"))
    assert first["goes_with_it"] is False
    seen = crew.on("alex").withdraw_approval(first["id"])
    assert seen["can"]["ask_again"] is True and seen["why_not_again"] is None
    _made_once_all_agree(crew, crew.on("alex").ask_approval_again(first["id"]), "eli" if what == "draft" else "bea")


def test_one_change_somebody_added_to_is_a_draft_they_keep(crew, plant):
    _rules(crew, "plan_change", "close_job")
    one, first = _one(crew, plant)
    _back(crew, first)
    crew.on("alex").edit_draft(first["draft_id"], [one, _close(plant["job"])])
    r = crew.on("alex").ask_approval_again(first["id"])
    assert (r["subject"]["id"], r["subject"]["label"]) == (first["draft_id"], "PlanDraft")
    assert _who(r) == {PLAN_PEOPLE, JOB_PEOPLE}
    crew.on("alex").withdraw_approval(r["id"])  # what was added to it isn't lost
    assert crew.store.node(ORG, first["draft_id"])["status"] == "open"
    crew.same_after_rebuild()


@pytest.fixture()
def counted(crew, plant):
    """A job for a task on the plan's dates, and closing it so the next one counts from the day it was done: a close,
    and a plan change."""
    crew.system().set_task_counts_from(plant["grease"], "plan")
    job = crew.on("alex").open_work_order(None, None, "preventive", plant["grease"])["id"]
    return job, lambda: crew.on("alex").close_work_order(job, on="2027-01-08", count_from_done=[plant["grease"]])


def _counts(crew, plant, job) -> tuple:
    return crew.task(plant["grease"])["counts_from"]["value"], crew.acting("alex").work_order(job)["status"]


def test_a_close_that_changes_the_plan_asks_both_once_there_is_a_rule_on_each(crew, plant, counted):
    job, close = counted
    _rules(crew, "close_job")
    first = sent(close)
    assert _who(first) == {JOB_PEOPLE}
    _back(crew, first, by="fay")
    _rules(crew, "plan_change")
    r = crew.on("alex").ask_approval_again(first["id"])
    assert _who(r) == {PLAN_PEOPLE, JOB_PEOPLE} and r["says"][-1] == "“Grease”: the next one counts from the day it was done"
    assert _counts(crew, plant, job) == ("plan", "open")
    _made_once_all_agree(crew, r, "fay", "eli")
    assert _counts(crew, plant, job) == ("done", "closed")


def test_a_line_off_a_visit_and_its_package_changed_asks_both(crew, plant):
    m = crew.on("alex")
    pkg = m.create_package("Monthly service", position_id=plant["pump"], every=1, unit="months", anchor="2027-01-10",
                           tasks=[plant["grease"], plant["walk"]])["id"]
    job = m.raise_package_visit(pkg)["work_order"]["id"]
    m.update_package(pkg, tasks=[{"task_id": plant["grease"], "visit_rule": "nth", "every_nth": 2, "from": 1}])
    _rules(crew, "skip_visit")
    first = sent(lambda: crew.on("alex").settle_task(
        plant["grease"], package={"do": "every_nth", "every_nth": 1}, take_off=[job], reason="Done last week"))
    _back(crew, first, by="bea")
    # With no rule on plan changes the same people are asked, and still read all of what it does.
    r = crew.on("alex").ask_approval_again(first["id"])
    assert _who(r) == {VISIT_PEOPLE} and len(r["says"]) == len(first["says"]) == 2
    _rules(crew, "plan_change")
    r = crew.on("alex").ask_approval_again(r["id"])
    assert _who(r) == {PLAN_PEOPLE, VISIT_PEOPLE}
    _made_once_all_agree(crew, r, "eli", "cam")
    assert {t["name"] for t in crew.store.out(ORG, job, "FOR")} == {"Walk round"}


def test_approved_after_a_rule_was_added_on_the_rest_of_it_it_isnt_made_and_says_so(crew, plant, counted):
    job, close = counted
    _rules(crew, "close_job")
    first = sent(close)
    _rules(crew, "plan_change")
    r = crew.on("fay").answer_approval(first["id"], "approve")
    assert r["done"] is False and "added a rule on that since this was sent. Make the change again" in r["why_not_done"]
    assert _counts(crew, plant, job) == ("plan", "open")
    crew.same_after_rebuild()


# ---- a batch from the tool ------------------------------------------------------------------------------

@pytest.fixture()
def web(monkeypatch):
    yield from on_the_app(monkeypatch)


def _tool(web, how: str, action: str, **args) -> dict:
    """A call to the maintenance tool as Alex's token makes it, over MCP or the API."""
    token = web.token("alex")
    if how == "rest":
        r = web.call("POST", f"{API}/{action}", "alex", args, bearer=token)
        assert r.status_code == 202, r.text
        return r.json()["sent_for_approval"]

    async def go(client):
        return await client.call_tool("maintenance", {"action": action, "args": args})
    answer = _session(token, go)
    assert not answer.is_error, answer.content[0].text
    return answer.structured_content["sent_for_approval"]


@pytest.mark.parametrize("edited", [False, True])
@pytest.mark.parametrize("again", ["page", "rest", "mcp"])
@pytest.mark.parametrize("first", ["rest", "mcp"])
def test_a_batch_the_tool_sent_asks_everyone_when_its_sent_again(web, mcp_on, first, again, edited):
    m = web.m()
    pump = m.create_position("Feed pump")["id"]
    task = m.create_task(pump, "Grease", 1, "months")["id"]
    job, other = (m.open_work_order(pump, title, type="corrective")["id"] for title in ("Fix the seal", "Fix the guard"))
    web.rule("plan_change", people=("eli", "dana"))
    web.rule("close_job", people=("fay", "dana"))
    web.tools_in_the_team()
    batch = [change(task, interval=2), _close(job)]
    asked = _tool(web, first, "approvals.send", changes=batch, reason="Two years of clean checks")
    both = {"Dana and Eli", "Dana and Fay"}
    assert _who(asked) == both

    def answer(uid, request, **body):
        r = web.call("POST", f"{M}/approvals/{request['id']}/answer", uid, body)
        assert r.status_code == 200, r.text
        return r.json()

    answer("eli", asked, answer="send_back", text="Say more about why.")
    draft = asked["draft_id"]
    if edited:
        r = web.call("POST", f"{API}/plans.edit_draft", "alex", {"draft_id": draft, "changes": [*batch, _close(other)]},
                     bearer=web.token("alex"))
        assert r.status_code == 200, r.text
    if again == "page":
        r = web.call("POST", f"{M}/approvals/{asked['id']}/again", "alex", {"reason": "Clean since 2024"})
        assert r.status_code == 200, r.text
        r = r.json()
    else:
        r = _tool(web, again, "approvals.send", reason="Clean since 2024",
                  changes=[{"do": "plans.issue_draft", "args": {"draft_id": draft}}])
    assert _who(r) == both and len(r["says"]) == (3 if edited else 2) and r["reason"] == "Clean since 2024"

    def made():
        now = web.m()
        return now.explain_task(task)["task"]["interval"], now.work_order(job)["status"], now.work_order(other)["status"]

    assert answer("eli", r, answer="approve")["status"] == "waiting" and made() == (1, "open", "open")
    assert answer("fay", r, answer="approve")["done"] is True
    assert made() == (2, "closed", "closed" if edited else "open")
    before = web.store.snapshot()
    web.store.rebuild()
    assert web.store.snapshot() == before
