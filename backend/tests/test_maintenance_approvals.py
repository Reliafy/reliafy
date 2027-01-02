"""Approvals: a team's groups and rules, which rules a change meets, and a request from asking to
the change being made (or not). All made-up people and plant."""

import pytest

from backend.maintenance import approvals
from backend.maintenance.approvals import kinds
from backend.maintenance.approvals.gate import Held
from backend.maintenance.approvals.setup_ops import NotYours
from backend.maintenance.core.errors import Changed, Invalid
from backend.maintenance.service import Maintenance
from backend.tests.approvals_support import Crew, Drafts, change

NAMES = ("Alex", "Bea", "Cam", "Dana", "Eli", "Fay", "Gus", "Hana", "Sam")


@pytest.fixture()
def crew(monkeypatch):
    return Crew(monkeypatch, NAMES)


@pytest.fixture()
def drafts(crew):
    return Drafts(crew)


@pytest.fixture()
def plant(crew):
    """North Plant with a relief valve whose yearly test is required by law, last done 1 Jun 2026;
    a pump at South Plant with an ordinary task and one that prevents a safety failure."""
    m = crew.acting("alex")
    north, south = m.create_location("North Plant")["id"], m.create_location("South Plant")["id"]
    skid = m.create_position("Boiler skid", location_id=north)["id"]
    valve = m.create_position("Relief valve PSV-101", parent_id=skid)["id"]
    pump = m.create_position("Feed pump", location_id=south)["id"]
    test = m.create_task(valve, "Test the relief valve", 12, "months", source="statutory", last_done="2026-06-01")["id"]
    grease = m.create_task(pump, "Grease the bearings", 1, "months", last_done="2026-12-20")["id"]
    leak = m.add_failure_mode(pump, "Seal leaks onto the walkway", consequence="safety")["id"]
    seal = m.create_task(pump, "Check the seal", 1, "months", failure_mode_id=leak, last_done="2026-12-20")["id"]
    return {"north": north, "south": south, "skid": skid, "valve": valve, "pump": pump, "test": test,
            "grease": grease, "seal": seal}


@pytest.fixture()
def rules(crew, plant):
    """A plant's groups and its first two rules: plan changes at North Plant, and legal and safety tasks."""
    g = {"reliability": crew.group("Reliability", "alex", "bea", "cam"),
         "ops": crew.group("Operations supervisors", "eli", "fay", "gus", "hana"),
         "compliance": crew.group("Compliance", "sam", "hana")}
    g["plan"] = crew.rule("plan_change", [(g["reliability"], "any"), (g["ops"], "any")], {"at": [plant["north"]]})
    g["legal"] = crew.rule("change_legal_or_safety_task", [(g["compliance"], "all")])
    return g


def _said(steps):
    return [[(a["name"], a["need"]) for a in s["asks"]] for s in steps]


# ---- from asking to the last yes -----------------------------------------------------------------

def test_a_legal_tasks_change_waits_for_every_step_while_its_job_is_raised_as_usual(crew, plant, rules, drafts):
    alex = crew.on("alex")
    draft = drafts.open(change(plant["test"], interval=18))
    context = {"task_ids": [plant["test"]]}
    steps = alex.approval_needed("plan_change", context)
    # Two rules match: Reliability then Operations supervisors; and everyone in Compliance.
    assert _said(steps) == [[("Reliability", "any"), ("Compliance", "all")], [("Operations supervisors", "any")]]

    r = alex.request_approval("plan_change", context, plant["test"], draft_id=draft, reason="Five clean tests in a row")
    assert r["status"] == "waiting" and r["subject"]["name"] == "Test the relief valve"
    assert r["waiting_for"] == "Reliability and Compliance" and r["asked_by"]["name"] == "Alex" and r["on"] == "2027-01-03"
    # Alex is in Reliability, and can't approve their own.
    with pytest.raises(NotYours, match="your own change"):
        alex.answer_approval(r["id"], "approve")
    # Operations supervisors aren't asked until the first step is done.
    with pytest.raises(NotYours, match="isn't waiting for you"):
        crew.on("eli").answer_approval(r["id"], "approve")

    assert crew.on("bea").answer_approval(r["id"], "approve")["waiting_for"] == "Compliance"
    assert crew.on("sam").answer_approval(r["id"], "approve")["step"] == 1  # all of Compliance: Hana too
    r = crew.on("hana").answer_approval(r["id"], "approve")
    assert r["step"] == 2 and r["waiting_for"] == "Operations supervisors"

    # The test stays at 12 months, and its June job is raised as usual, until the last answer is in.
    crew.day = "2027-05-20"
    task = crew.task(plant["test"])
    assert task["interval"] == 12 and task["next_due"] == "2027-06-01"
    made = crew.acting("scheduler").generate(14)["work_orders"]
    assert ("Test the relief valve", "2027-06-01") in [(w["title"], w["due"]) for w in made]
    assert drafts.issued == []

    r = crew.on("gus").answer_approval(r["id"], "approve")
    assert r["status"] == "approved" and r["done"] is True and drafts.issued == [(draft, r["id"], "alex")]
    assert crew.task(plant["test"])["interval"] == 18
    issued = crew.on("alex").draft(draft)
    assert issued["approval_id"] == r["id"] and [h["what"] for h in issued["history"]] == ["opened", "sent", "issued"]
    assert [(a["said"], a["by"]["name"]) for a in r["answers"]] == [
        ("Approved", "Bea"), ("Approved", "Sam"), ("Approved", "Hana"), ("Approved", "Gus")]
    crew.same_after_rebuild()


def test_with_no_rules_nothing_waits_and_nothing_is_read_from_the_team(crew, plant, monkeypatch):
    from backend.maintenance.approvals import people

    monkeypatch.setattr(people, "team_of", lambda org: pytest.fail("the team was read"))
    m = crew.acting("alex")
    for kind in kinds.KINDS:
        assert m.approval_needed(kind, {"task_ids": [plant["test"]]}) is None
    assert m.approvals_waiting_count() == 0 and m.approvals_waiting_for_me()["count"] == 0
    assert m.remind_approvals() == [] and m.approvals_about(plant["test"]) == []


def test_setting_rules_up_moves_no_date_and_raises_the_same_jobs(crew, plant):
    m = crew.acting("alex")
    dates = lambda: [(t["id"], t["next_due"]) for t in m.due_tasks(400)]  # noqa: E731
    before = dates()
    crew.rule("plan_change", [(["eli"], "any")], own=True)
    assert dates() == before


# ---- which rules a change meets --------------------------------------------------------------

def test_a_condition_on_place_holds_for_everything_below_it(crew, plant, rules):
    m = crew.acting("alex")
    names = lambda c: [a["name"] for s in m.approval_needed("plan_change", c) or [] for a in s["asks"]]  # noqa: E731
    assert names({"position_ids": [plant["valve"]]}) == ["Reliability", "Operations supervisors"]
    assert names({"location_ids": [plant["north"]]}) == ["Reliability", "Operations supervisors"]
    assert names({"position_ids": [plant["pump"]]}) == []
    # A rule on an asset covers the parts inside it; one on a part doesn't cover the asset.
    crew.rule("plan_change", [(["gus", "sam"], "any")], {"at": [plant["valve"]]})
    assert "Gus and Sam" in names({"position_ids": [plant["valve"]]})
    assert "Gus and Sam" not in names({"position_ids": [plant["skid"]]})


def test_what_a_task_is_for_is_looked_up_when_the_caller_doesnt_say(crew, plant, rules):
    m = crew.acting("alex")
    # Prevents a safety failure, at South Plant: only the legal and safety rule.
    assert _said(m.approval_needed("plan_change", {"task_ids": [plant["seal"]]})) == [[("Compliance", "all")]]
    assert m.approval_needed("plan_change", {"task_ids": [plant["grease"]]}) is None
    # A package holding the task is about it too, and so is a job for it.
    pkg = crew.system().create_package("Pump round", position_id=plant["pump"], every=1, unit="months",
                           tasks=[plant["seal"], plant["grease"]])["id"]
    assert _said(m.approval_needed("plan_change", {"package_ids": [pkg]})) == [[("Compliance", "all")]]
    # A new task, not in the workspace yet: what the caller says.
    assert _said(m.approval_needed("plan_change", {"position_ids": [plant["pump"]], "sources": ["statutory"]})) == [
        [("Compliance", "all")]]


@pytest.mark.parametrize("cost, waits", [(4999, False), (5000, True), (None, False)])
def test_a_cost_rule_counts_from_its_amount_and_an_unknown_cost_doesnt_meet_it(crew, plant, cost, waits):
    crew.rule("plan_change", [(["eli", "fay"], "any")], {"cost_from": 5000})
    m = crew.acting("alex")
    assert bool(m.approval_needed("plan_change", {"cost": cost})) is waits
    assert bool(m.approval_needed("plan_change", {"costs": [2000, cost]})) is (cost is not None)  # added up


def test_deferring_waits_from_the_rules_number_of_days(crew, plant):
    crew.rule("defer_visit", [(["eli", "fay"], "any")], {"deferred_days_from": 14})
    m = crew.acting("alex")
    assert m.approval_needed("defer_visit", {"task_ids": [plant["grease"]], "deferred_days": 13}) is None
    assert m.approval_needed("defer_visit", {"task_ids": [plant["grease"]], "deferred_days": 14})
    assert m.approval_needed("skip_visit", {"task_ids": [plant["grease"]]}) is None


def test_nobody_goes_past_a_limit_unless_a_rule_allows_it(crew, plant):
    m = crew.acting("alex")
    past = {"task_ids": [plant["test"]], "deferred_days": 20, "past_limit": True}
    assert m.approval_needed("past_limit", past) is None  # none allows it, so it can't be done
    with pytest.raises(Invalid, match="past its limit"):
        m.approval_needed("defer_visit", past)
    # A rule on deferring isn't one that allows going past a limit.
    crew.rule("defer_visit", [(["eli", "fay"], "any")])
    assert m.approval_needed("past_limit", past) is None
    with pytest.raises(Invalid, match="past its limit"):
        m.approval_needed("defer_visit", past)
    with pytest.raises(Invalid, match="past its limit"):
        m.request_approval("defer_visit", past, plant["test"])
    crew.rule("past_limit", [(["gus", "hana"], "all")])
    for kind in ("past_limit", "defer_visit"):  # both rules apply, whichever way it's asked
        assert _said(m.approval_needed(kind, past)) == [[("Eli and Fay", "any"), ("Gus and Hana", "all")]]


def test_a_job_types_rule_covers_only_those_jobs(crew, plant):
    crew.rule("close_job", [(["eli", "fay"], "any")], {"job_types": ["corrective"]})
    m = crew.acting("alex")
    jobs = {t: m.open_work_order(title=f"{t} job", position_id=plant["pump"], type=t)["id"]
            for t in ("corrective", "inspection")}
    assert m.approval_needed("close_job", {"work_order_ids": [jobs["corrective"]]})
    assert m.approval_needed("close_job", {"work_order_ids": [jobs["inspection"]]}) is None


def test_people_asked_by_two_rules_are_asked_once_at_the_earlier_step_and_the_stricter_holds(crew, plant):
    ops = crew.group("Operations supervisors", "eli", "fay", "gus")
    rel = crew.group("Reliability", "bea", "cam")
    crew.rule("plan_change", [(rel, "any"), (ops, "any")], own=True, remind_days=5)
    crew.rule("plan_change", [(ops, 2)], remind_days=3, then_ask={"group_id": rel})
    steps = crew.acting("alex").approval_needed("plan_change", {"task_ids": [plant["grease"]]})
    assert _said(steps) == [[("Reliability", "any"), ("Operations supervisors", 2)]]  # one step: the second is empty
    ask = steps[0]["asks"][1]
    assert ask["own"] is False and ask["remind_days"] == 3 and [w["name"] for w in ask["then_ask"]] == ["Reliability"]
    assert steps[0]["asks"][0]["own"] is True  # only the rules that ask them


# ---- checks when saving ----------------------------------------------------------------------

def test_saving_is_refused_when_a_rule_couldnt_be_met(crew):
    dana = crew.on("dana")
    with pytest.raises(Invalid, match="at least one person"):
        dana.save_approval_group("Nobody", [])
    solo = crew.group("Compliance", "sam")
    # Sam is the only approver, and could be the author.
    with pytest.raises(Invalid, match="can't be met when Sam makes the change.*Add another person"):
        crew.rule("plan_change", [(solo, "any")])
    with pytest.raises(Invalid, match="can't be met when Sam"):
        crew.rule("plan_change", [(["sam"], "all")])
    pair = crew.group("Pair", "bea", "cam")
    with pytest.raises(Invalid, match="needs 2 of Pair, which is everyone in it"):
        crew.rule("plan_change", [(pair, 2)])
    with pytest.raises(Invalid, match="needs 3 of Pair, and only 2 can answer"):
        crew.rule("plan_change", [(pair, 3)], own=True)
    # Any of these makes it possible.
    crew.rule("plan_change", [(solo, "any")], own=True)
    crew.rule("plan_change", [(solo, "any")], then_ask={"group_id": pair})
    crew.rule("plan_change", [(pair, "all")])  # the other one of them, when one is the author
    crew.people["sam"]["can_change"] = False  # a view-only account never makes a change
    crew.rule("plan_change", [(solo, "any")])
    crew.same_after_rebuild()


def test_a_group_cant_be_emptied_under_a_rule_or_removed_while_it_is_used(crew, plant, drafts):
    dana = crew.on("dana")
    ops = crew.group("Operations supervisors", "eli", "fay")
    rule = crew.rule("plan_change", [(ops, "any")])
    with pytest.raises(Invalid, match="Plan changes, everywhere.*can't be met when Eli"):
        dana.save_approval_group("Operations supervisors", ["eli"], group_id=ops)
    with pytest.raises(Invalid, match="is used by “Plan changes, everywhere”"):
        dana.remove_approval_group(ops)
    crew.on("alex").request_approval("plan_change", {}, plant["grease"],
                                       draft_id=drafts.open(change(plant["grease"], interval=2)))
    dana.remove_approval_rule(rule)
    with pytest.raises(Invalid, match="1 request still waits for Operations supervisors"):
        dana.remove_approval_group(ops)


_RULE = {"what": ["plan_change"], "steps": [{"people": ["bea", "cam"]}]}


@pytest.mark.parametrize("rule, why", [
    ({"what": []}, "Choose what the rule covers"),
    ({"what": ["nonsense"]}, "No kind of change"),
    ({"what": ["plan_change"], "steps": []}, "at least one step"),
    ({"what": ["plan_change"], "steps": [{"people": [u]} for u in ("bea", "cam", "eli", "fay", "gus", "hana")]}, "at most 5"),
    ({"what": ["plan_change"], "steps": [{"people": ["bea", "cam"]}, {"people": ["cam", "bea"]}]}, "asks the same people"),
    ({"what": ["plan_change"], "steps": [{}]}, "a group, or people by name"),
    ({"what": ["plan_change"], "steps": [{"people": ["zed"]}]}, "isn't in the team"),
    ({"what": ["plan_change"], "steps": [{"group_id": "gone"}]}, "has been removed"),
    ({"what": ["plan_change"], "when": {"at": ["gone"]}, "steps": [{"people": ["bea", "cam"]}]}, "isn't there any more"),
    ({"what": ["plan_change"], "when": {"deferred_days_from": 14}, "steps": [{"people": ["bea", "cam"]}]},
     "Changing a plan has no number of days deferred"),
    ({"what": ["defer_visit"], "when": {"cost_from": 14}, "steps": [{"people": ["bea", "cam"]}]}, "has no cost"),
    ({"what": ["close_job"], "when": {"job_types": ["odd"]}, "steps": [{"people": ["bea", "cam"]}]}, "Job types are"),
    ({"what": ["plan_change"], "steps": [{"people": ["bea", "cam"]}], "remind_days": None,
      "then_ask": {"people": ["eli"]}}, "Set the days before a reminder"),
    # A field in the wrong place, or that there isn't, is said, never left out.
    (_RULE | {"cost_from": 500}, "“cost_from” is a condition: it goes in the rule's when"),
    (_RULE | {"when": {"cost_form": 500}}, "A rule's when has no “cost_form”. It takes: at, by_law, safety, cost_from"),
    (_RULE | {"when": {"cost_from": 500, "own": True}}, "“own” goes on the rule itself"),
    (_RULE | {"need": "all"}, "“need” goes in one of the rule's steps"),
    (_RULE | {"rev": 4}, "“rev” goes beside the rule, not in it"),
    (_RULE | {"title": "Mine", "by": "dana"}, "A rule has no “title” or “by”. It takes: name, what, when"),
    ({"what": ["plan_change"], "steps": [{"people": ["bea", "cam"], "by_law": True}]}, "“by_law” is a condition"),
    ({"what": ["plan_change"], "steps": [{"people": ["bea", "cam"], "needs": "all"}]},
     "Step 1 has no “needs”. It takes: group_id, people, need"),
    (_RULE | {"then_ask": {"people": ["eli"], "need": "all"}}, "“need” goes in one of the rule's steps"),
])
def test_a_rule_that_doesnt_make_sense_is_refused_with_what_to_do(crew, rule, why):
    with pytest.raises(Invalid, match=why):
        crew.on("dana").save_approval_rule(rule)
    assert crew.on("dana").approval_settings()["rules"] == []


def test_a_rule_already_saved_is_kept_as_it_is(crew):
    """What a rule may be sent with is checked as it's sent: one in the log with a field nobody knows still replays,
    and applies, and shows."""
    dana, id = crew.on("dana"), crew.rule("plan_change", [(["eli", "fay"], "any")])
    logged = next(e["payload"] for e in reversed(crew.store.log.since(0)) if e["type"] == "approval_rule.saved")
    dana._emit("approval_rule.saved", {**logged, "rule": {**logged["rule"], "colour": "red"}, "before": logged["rule"]})
    crew.same_after_rebuild()
    [rule] = crew.on("dana").approval_settings()["rules"]
    assert rule["id"] == id and rule["problems"] == []
    assert crew.on("alex").approval_needed("plan_change", {}) is not None


def test_only_the_owner_or_an_administrator_signed_in_changes_the_setup(crew):
    crew.people["bea"]["role"] = "admin"
    ops = crew.group("Operations supervisors", "eli", "fay")
    for act in (lambda m: m.save_approval_group("G", ["eli"]), lambda m: m.save_approval_rule({}),
                lambda m: m.remove_approval_group(ops), lambda m: m.remove_approval_rule("x")):
        with pytest.raises(NotYours, match="Only the team's owner or an administrator"):
            act(crew.on("eli"))
        with pytest.raises(NotYours, match="Only a person signed in"):
            act(crew.acting("dana"))
    assert crew.on("bea").save_approval_group("Second", ["eli", "gus"])["id"]
    assert crew.on("eli").approval_settings()["can_change"] is False


def test_two_people_editing_a_rule_cant_undo_each_other(crew):
    dana, ops = crew.on("dana"), crew.group("Ops", "eli", "fay")
    rule = crew.rule("plan_change", [(ops, "any")])
    seen = dana.approval_settings()["rules"][0]
    dana.save_approval_rule({"what": ["plan_change"], "steps": [{"group_id": ops}], "own": True}, rule, rev=seen["rev"])
    with pytest.raises(Changed, match="Dana changed this while you had it open"):
        dana.save_approval_rule({"what": ["plan_change"], "steps": [{"group_id": ops}]}, rule, rev=seen["rev"])


def test_changing_the_setup_is_recorded_with_before_and_after(crew, plant):
    dana, ops = crew.on("dana"), crew.group("Operations supervisors", "eli", "fay")
    rule = crew.rule("plan_change", [(ops, "any")], {"at": [plant["north"]]})
    dana.save_approval_rule({"what": ["plan_change"], "when": {"at": [plant["north"]], "cost_from": 5000},
                             "steps": [{"group_id": ops, "need": "all"}]}, rule)
    dana.save_approval_group("Operations supervisors", ["eli", "fay", "gus"], group_id=ops)
    dana.remove_approval_rule(rule)
    changes = dana.approval_history()["changes"]
    assert [(c["what"], c["did"], c["title"], c["by"]["name"]) for c in changes] == [
        ("rule", "removed", "Plan changes at North Plant, costing $5,000 or more", "Dana"),
        ("group", "changed", "Operations supervisors", "Dana"),
        ("rule", "changed", "Plan changes at North Plant, costing $5,000 or more", "Dana"),
        ("rule", "added", "Plan changes at North Plant", "Dana"),
        ("group", "added", "Operations supervisors", "Dana")]
    assert changes[1]["changes"] == [{"what": "People", "before": "Eli and Fay", "after": "Eli, Fay and Gus"}]
    assert changes[2]["changes"] == [
        {"what": "When", "before": "always", "after": "costing $5,000 or more"},
        {"what": "Who", "before": "Operations supervisors (any one)", "after": "Operations supervisors (all)"}]
    crew.same_after_rebuild()


def test_try_it_says_who_would_be_asked_and_saves_nothing(crew, plant, rules):
    before = crew.store.snapshot()
    written = {"what": ["plan_change"], "when": {"cost_from": 1000}, "steps": [{"people": ["fay", "gus"], "need": "all"}]}
    said = crew.on("dana").try_approval("plan_change", {"task_ids": [plant["test"]], "cost": 1200}, written, author="alex")
    assert said["waits"] and [r["title"] for r in said["rules"]] == [
        "Plan changes at North Plant", "Legal and safety tasks, everywhere",
        "Plan changes, everywhere, costing $1,000 or more"]
    assert [r["this"] for r in said["rules"]] == [False, False, True]
    asked = {a["name"]: {p["name"]: p["state"] for p in a["people"]} for a in said["steps"][0]["asks"]}
    assert asked["Reliability"] == {"Alex": "author", "Bea": "asked", "Cam": "asked"}
    assert set(asked) == {"Reliability", "Compliance", "Fay and Gus"}
    assert said["facts"] == ["required by law", "cost $1,200"]
    assert said["no_cost"] == []
    assert crew.on("dana").try_approval("plan_change", {"task_ids": [plant["grease"]]})["waits"] is False
    # With no cost it doesn't meet a rule that starts at one: said, not left to be found out.
    for more, unmet in (({}, True), ({"cost": 0}, False), ({"cost": 999}, False)):
        said = crew.on("dana").try_approval("plan_change", {"task_ids": [plant["grease"]], **more}, written)
        assert said["waits"] is False and [r["this"] for r in said["no_cost"]] == [True] * unmet
    assert crew.on("dana").try_approval("close_job", {}, written)["no_cost"] == []
    assert crew.store.snapshot() == before


# ---- answers -------------------------------------------------------------------------------------

@pytest.fixture()
def asked(crew, plant, drafts):
    """A plan change waiting for two of three, then one person."""
    ops = crew.group("Operations supervisors", "eli", "fay", "gus")
    crew.rule("plan_change", [(ops, 2), (["sam", "hana"], "any")])
    draft = drafts.open(change(plant["grease"], interval=2))
    return crew.on("alex").request_approval("plan_change", {"task_ids": [plant["grease"]]}, plant["grease"], draft)["id"]


@pytest.fixture()
def draft(crew, asked):
    """The draft that request holds."""
    return crew.on("alex").approval_request(asked)["draft_id"]


def test_rejecting_needs_a_reason_and_ends_it(crew, plant, asked, drafts):
    with pytest.raises(Invalid, match="Say why"):
        crew.on("eli").answer_approval(asked, "reject")
    r = crew.on("eli").answer_approval(asked, "reject", "The grease line is new.")
    assert r["status"] == "rejected" and r["answers"][0]["text"] == "The grease line is new."
    assert [x["state"] for x in r["steps"]] == ["rejected", "stopped"]
    with pytest.raises(Changed, match="answered already: rejected by Eli"):
        crew.on("fay").answer_approval(asked, "approve")
    assert drafts.issued == [] and crew.task(plant["grease"])["interval"] == 1
    assert crew.on("fay").approvals_waiting_count() == 0
    crew.same_after_rebuild()


def test_sending_back_reopens_the_draft_and_it_can_be_sent_again(crew, plant, asked, drafts, draft):
    alex = crew.on("alex")
    assert alex.approval_of_draft(draft)["status"] == "waiting" and drafts.state(draft) == ("sent", asked)
    with pytest.raises(Changed, match="already waiting for approval, sent by Alex"):
        alex.request_approval("plan_change", {}, plant["grease"], draft)
    with pytest.raises(Invalid, match="Say what should change"):
        crew.on("eli").answer_approval(asked, "send_back")
    crew.on("eli").answer_approval(asked, "send_back", "Add the coupling too.")
    assert alex.approval_of_draft(draft)["status"] == "sent_back" and drafts.state(draft) == ("open", None)
    again = alex.ask_approval_again(asked)
    assert again["status"] == "waiting" and again["replaces"] == asked and again["id"] != asked
    assert alex.approval_of_draft(draft)["id"] == again["id"] and drafts.state(draft) == ("sent", again["id"])


def test_a_draft_changed_after_it_came_back_is_matched_as_it_is_now(crew, plant, asked, draft):
    crew.rule("change_legal_or_safety_task", [(crew.group("Compliance", "bea", "cam"), "all")])
    crew.on("eli").answer_approval(asked, "send_back", "Move the legal test with it.")
    crew.on("alex").edit_draft(draft, [change(plant["grease"], interval=2), change(plant["test"], interval=18)])
    again = crew.on("alex").ask_approval_again(asked)
    assert "Cam" in [p["name"] for s in again["steps"] for a in s["asks"] for p in a["people"]]


@pytest.mark.parametrize("end", ["reject", "withdraw", "again"])
def test_a_draft_is_locked_while_it_waits_and_open_again_after(crew, plant, asked, drafts, draft, end):
    for change_it in (lambda m: m.mark_draft_sent(draft), lambda m: m.edit_draft(draft, title="Another")):
        with pytest.raises(Invalid, match="waiting for approval"):
            change_it(crew.on("alex"))
    if end == "reject":
        crew.on("eli").answer_approval(asked, "reject", "No.")
    elif end == "withdraw":
        crew.on("alex").withdraw_approval(asked)
    else:
        again = crew.on("alex").ask_approval_again(asked)["id"]
        assert drafts.state(draft) == ("sent", again)
        return
    assert drafts.state(draft) == ("open", None)


def test_a_draft_that_cant_be_sent_makes_no_request(crew, plant, asked, drafts):
    empty = crew.on("alex").open_draft("Nothing in it yet")["id"]
    before = crew.store.snapshot()
    with pytest.raises(Invalid, match="nothing in this draft"):
        crew.on("alex").request_approval("plan_change", {}, empty, empty)
    assert crew.store.snapshot() == before


def test_a_costs_before_and_after_count_at_the_higher(crew, plant):
    crew.rule("plan_change", [(["sam", "hana"], "any")], {"cost_from": 1000})
    m = crew.on("alex")
    cost = lambda *pairs: m.approval_needed("plan_change", {"costs": [  # noqa: E731
        {"id": f"t{i}", "kind": "task", "name": f"Task {i}", "was": was, "now": now} for i, (was, now) in enumerate(pairs)]})
    assert cost((400, 900)) is None and cost((None, None)) is None
    assert cost((1200, 100)) and cost((None, 1000)) and cost((1200, None)) and cost((500, 100), (100, 500))


def test_the_change_in_words_is_shown_to_those_asked(crew, plant):
    crew.rule("defer_visit", [(["eli", "fay"], "any")])
    about = {"task_ids": [plant["grease"]], "says": ["Due 20 Jan, now 10 Feb"]}
    r = crew.on("alex").request_approval("defer_visit", about, plant["grease"])
    assert crew.on("eli").approval_request(r["id"])["says"] == ["Due 20 Jan, now 10 Feb"]
    r = crew.on("alex").request_approval("defer_visit", {"task_ids": [plant["seal"]]}, plant["seal"])
    assert r["says"] == []


def test_two_of_three_means_two_different_people(crew, asked):
    crew.on("eli").answer_approval(asked, "approve")
    with pytest.raises(NotYours, match="answered this already"):
        crew.on("eli").answer_approval(asked, "approve")
    assert crew.on("fay").answer_approval(asked, "approve")["step"] == 2


def test_it_doesnt_say_it_waits_for_whoever_changed_it_unless_they_may_approve_it(crew, plant, drafts):
    """The people a rule names are named; the author among them only when the rule lets them approve their own."""
    def asked_by_alex(steps, **options):
        rule = crew.rule("plan_change", steps, **options)
        draft = drafts.open(change(plant["grease"], interval=2))
        with pytest.raises(Held) as held:
            crew.on("alex").issue_draft(draft)
        r = crew.on("alex").request_approval("plan_change", {"task_ids": [plant["grease"]]}, draft, draft_id=draft)
        crew.on("alex").withdraw_approval(r["id"])
        crew.on("dana").remove_approval_rule(rule)
        assert held.value.answer["who"] == r["waiting_for"]  # the same before it's sent
        return r["waiting_for"]

    assert asked_by_alex([(["alex", "bea"], "any")]) == "Bea"
    assert asked_by_alex([(["alex", "bea", "cam"], "any")]) == "Bea or Cam"
    assert asked_by_alex([(["alex", "bea", "cam"], "all")]) == "Bea and Cam"
    assert asked_by_alex([(["alex", "bea"], "any")], own=True) == "Alex or Bea"
    assert asked_by_alex([(crew.group("Reliability", "alex", "bea"), "any")]) == "Reliability"
    crew.same_after_rebuild()


def test_a_plans_version_says_why_it_was_changed_and_who_approved_it(crew, plant):
    crew.rule("plan_change", [(["bea", "cam"], "any"), (["eli", "fay"], "any")])
    alex = crew.on("alex")
    plan = alex.create_plan(plant["pump"])
    d = alex.open_draft("Winter plan", [change(plant["grease"], interval=2)], plan["id"], reason="Two years of clean checks")
    r = alex.request_approval("plan_change", {"task_ids": [plant["grease"]]}, d["id"], draft_id=d["id"])
    # It's titled by its draft, and to the plan the draft is for.
    assert r["subject"]["name"] == "Winter plan" and r["to"] == [{"id": plan["id"], "name": "Feed pump", "label": "Plan"}]
    crew.on("bea").answer_approval(r["id"], "approve", "Watch the drive end")
    crew.day = "2027-01-05"
    crew.on("fay").answer_approval(r["id"], "approve")
    [version] = alex.plan(plan["id"])["versions"]
    assert (version["reason"], version["draft"]["title"]) == ("Two years of clean checks", "Winter plan")
    assert version["approval"] == {"id": r["id"], "status": "approved", "after": False, "said": [
        {"by": "Bea", "for": None, "on": "2027-01-03", "text": "Watch the drive end"},
        {"by": "Fay", "for": None, "on": "2027-01-05", "text": ""}]}
    assert alex.plan_page(plant["pump"])["versions"][0]["approval"] == version["approval"]
    # One marked by hand came from no draft, and nobody was asked.
    marked = alex.mark_plan_version(plan["id"], "As agreed on site")["versions"][0]
    assert (marked["version"], marked["reason"], marked["approval"]) == (2, "", None)
    crew.same_after_rebuild()


def test_a_draft_for_no_plan_is_to_what_its_changes_are_on(crew, plant, rules, drafts):
    alex, draft = crew.on("alex"), drafts.open(change(plant["test"], interval=18))
    context = alex.draft_context([change(plant["test"], interval=18)])
    r = alex.request_approval("plan_change", context, draft, draft_id=draft)
    assert [(x["name"], x["label"]) for x in r["to"]] == [("Relief valve PSV-101", "Position")]
    # One change on its own is to the record it changes.
    r = alex.request_approval("plan_change", {"task_ids": [plant["test"]]}, plant["test"])
    assert [(x["name"], x["label"]) for x in r["to"]] == [("Test the relief valve", "Task")]


def test_the_sender_or_an_administrator_withdraws_it(crew, asked):
    with pytest.raises(NotYours, match="owner or an administrator can withdraw"):
        crew.on("eli").withdraw_approval(asked)
    r = crew.on("alex").withdraw_approval(asked, "Not needed")
    assert r["status"] == "withdrawn" and r["withdrawn"]["reason"] == "Not needed"
    with pytest.raises(Invalid, match="isn't waiting any more"):
        crew.on("dana").withdraw_approval(asked)
    crew.same_after_rebuild()


def test_changing_a_rule_leaves_sent_requests_as_they_were_until_sent_again(crew, plant, asked):
    dana = crew.on("dana")
    rule = dana.approval_settings()["rules"][0]
    dana.save_approval_rule({"what": ["plan_change"], "steps": [{"people": ["bea", "cam"]}]}, rule["id"], rev=rule["rev"])
    assert crew.on("eli").approval_request(asked)["waiting_for"] == "Operations supervisors"
    # An administrator sends it again: today's rule, and Alex is still its author.
    again = dana.ask_approval_again(asked)
    assert again["waiting_for"] == "Bea or Cam" and again["asked_by"]["name"] == "Alex"
    assert dana.approval_request(asked)["status"] == "withdrawn"
    dana.remove_approval_rule(rule["id"])
    with pytest.raises(Invalid, match="No approval rule covers this.*Withdraw the request"):
        dana.ask_approval_again(again["id"])


def test_everyone_who_made_a_change_is_kept_from_approving_it(crew, plant, drafts):
    crew.rule("plan_change", [(["bea", "cam", "eli"], "any")])
    draft = drafts.open(change(plant["grease"], interval=2), by="dana")
    r = crew.on("bea").request_approval("plan_change", {"author_ids": ["alex", "cam"]}, plant["grease"], draft)
    for who in ("bea", "cam"):
        with pytest.raises(NotYours, match="your own change"):
            crew.on(who).answer_approval(r["id"], "approve")
    # Sent again by someone else, they still can't.
    again = crew.on("dana").ask_approval_again(r["id"])
    with pytest.raises(NotYours, match="your own change"):
        crew.on("cam").answer_approval(again["id"], "approve")


def test_the_author_approves_their_own_only_where_the_rule_says_so(crew, plant, drafts):
    crew.rule("plan_change", [(["alex", "bea"], "any")], own=True)
    d1 = drafts.open(change(plant["grease"], interval=2))
    r = crew.on("alex").request_approval("plan_change", {}, plant["grease"], d1)
    assert crew.on("alex").answer_approval(r["id"], "approve")["status"] == "approved"


# ---- on the last yes -----------------------------------------------------------------------------

def test_a_change_that_cant_be_made_says_so_and_writes_nothing(crew, plant, drafts):
    crew.rule("plan_change", [(["eli", "fay"], "any")])
    d1 = drafts.open(change(plant["grease"], interval=2), change(plant["seal"], interval=3))
    r = crew.on("alex").request_approval("plan_change", {}, plant["grease"], d1)
    crew.system().update_task(plant["seal"], interval=6)
    r = crew.on("eli").answer_approval(r["id"], "approve")
    assert r["status"] == "approved" and r["done"] is False and r["can"]["retry"]
    assert "Somebody has changed “Check the seal”" in r["why_not_done"]
    assert crew.task(plant["grease"])["interval"] == 1
    # Its author looks at it as the plan is now, and it can be made with the yes it has.
    alex = crew.on("alex")
    assert alex.retry_approved(r["id"])["done"] is False
    assert [c["name"] for c in alex.preview_draft(d1)["conflicts"]] == ["Check the seal"]
    r = alex.retry_approved(r["id"])
    assert r["done"] is True and crew.task(plant["grease"])["interval"] == 2
    assert crew.task(plant["seal"])["interval"] == 3 and drafts.issued == [(d1, r["id"], "alex")]
    with pytest.raises(Invalid, match="made already"):
        crew.on("alex").retry_approved(r["id"])
    crew.same_after_rebuild()


def test_an_approved_draft_changed_afterwards_needs_a_new_approval(crew, plant, drafts):
    crew.rule("plan_change", [(["eli", "fay"], "any")])
    d1 = drafts.open(change(plant["seal"], interval=3))
    alex = crew.on("alex")
    r = alex.request_approval("plan_change", {}, plant["seal"], d1)
    crew.system().update_task(plant["seal"], interval=6)
    assert alex.preview_draft(d1)["conflicts"] and alex.preview_draft(d1)["conflicts"]  # looking doesn't take it in
    crew.on("eli").answer_approval(r["id"], "approve")
    # It couldn't be made: changed, it's a new change, and the old yes is no use to it.
    alex.edit_draft(d1, [change(plant["seal"], interval=36)])
    assert drafts.state(d1) == ("open", None)
    alex.preview_draft(d1)
    assert "This needs approval: Eli or Fay" in alex.retry_approved(r["id"])["why_not_done"]
    with pytest.raises(Held):
        alex.issue_draft(d1, approval_id=r["id"])
    assert crew.task(plant["seal"])["interval"] == 6 and drafts.issued == []


def test_a_handler_that_fails_part_way_is_tried_on_a_copy_first(crew, plant, monkeypatch):
    monkeypatch.setitem(kinds.KINDS, "skip_visit", kinds.KINDS["skip_visit"])  # put back afterwards

    def half(m, request):
        m.update_task(plant["grease"], interval=2)
        raise Invalid("The visit has been held since.")

    approvals.on_approved("skip_visit", half)
    crew.rule("skip_visit", [(["eli", "fay"], "any")])
    r = crew.on("alex").request_approval("skip_visit", {"task_ids": [plant["grease"]]}, plant["grease"])
    r = crew.on("eli").answer_approval(r["id"], "approve")
    assert r["done"] is False and r["why_not_done"] == "The visit has been held since."
    assert crew.task(plant["grease"])["interval"] == 1


def test_an_unexpected_failure_keeps_the_yes_and_gives_no_details_away(crew, plant, monkeypatch):
    monkeypatch.setitem(kinds.KINDS, "skip_visit", kinds.KINDS["skip_visit"])

    def broken(m, request):
        raise RuntimeError("secret detail")

    approvals.on_approved("skip_visit", broken)
    crew.rule("skip_visit", [(["eli", "fay"], "any")])
    r = crew.on("alex").request_approval("skip_visit", {}, plant["grease"])
    r = crew.on("eli").answer_approval(r["id"], "approve")
    assert r["status"] == "approved" and r["done"] is False
    assert "Nothing was changed" in r["why_not_done"] and "secret" not in r["why_not_done"]


def test_two_last_answers_at_the_same_moment_make_the_change_once(crew, plant, drafts, monkeypatch):
    crew.rule("plan_change", [(["eli", "fay"], "any")])
    d1 = drafts.open(change(plant["grease"], interval=2))
    r = crew.on("alex").request_approval("plan_change", {}, plant["grease"], d1)
    eli, fay = crew.on("eli"), crew.on("fay")
    emit = Maintenance._emit

    def fay_first(m, type, payload):
        if m is eli and type == "approval.answered":
            monkeypatch.setattr(Maintenance, "_emit", emit)
            fay.answer_approval(r["id"], "approve")  # she answers between Eli's look and his answer
        emit(m, type, payload)

    monkeypatch.setattr(Maintenance, "_emit", fay_first)
    said = eli.answer_approval(r["id"], "approve")
    assert len(drafts.issued) == 1 and said["decided"]["by"]["name"] == "Fay"
    assert [(a["by"]["name"], a["late"]) for a in said["answers"]] == [("Fay", False), ("Eli", True)]
    crew.same_after_rebuild()


def test_a_kind_with_nothing_to_run_lets_its_caller_go_ahead_once(crew, plant):
    crew.rule("close_job", [(["eli", "fay"], "any")])
    alex = crew.on("alex")
    job = alex.open_work_order(title="Fix the seal", position_id=plant["pump"], type="corrective")["id"]
    r = alex.request_approval("close_job", {"work_order_ids": [job]}, job)
    assert not alex.approval_allows(r["id"], "close_job", subject_id=job)
    crew.on("eli").answer_approval(r["id"], "approve")
    assert alex.approval_allows(r["id"], "close_job", subject_id=job)
    assert not alex.approval_allows(r["id"], "close_job", subject_id=plant["pump"])
    assert not alex.approval_allows(r["id"], "plan_change", subject_id=job)
    alex.approval_used(r["id"])
    assert not alex.approval_allows(r["id"], "close_job", subject_id=job)


def test_do_it_now_approve_after(crew, plant, drafts):
    context = {"task_ids": [plant["grease"]]}
    strict = crew.rule("plan_change", [(["eli", "fay"], "any")])
    d1 = drafts.open(change(plant["grease"], interval=2))
    alex = crew.on("alex")
    with pytest.raises(Invalid, match="doesn't allow"):
        alex.request_approval("plan_change", context, plant["grease"], d1, after=True)
    crew.on("dana").save_approval_rule({"what": ["plan_change"], "steps": [{"people": ["eli", "fay"]}], "after": True},
                                       strict)
    r = alex.request_approval("plan_change", context, plant["grease"], d1, after=True)
    assert r["status"] == "waiting" and r["after"] and r["done"] and crew.task(plant["grease"])["interval"] == 2
    assert crew.on("eli").approvals_waiting_count() == 1
    with pytest.raises(Invalid, match="can't be sent back"):
        crew.on("eli").answer_approval(r["id"], "send_back", "x")
    with pytest.raises(Invalid, match="made already"):
        alex.withdraw_approval(r["id"])
    # Rejected: the record stays, and what was done stays done.
    r = crew.on("eli").answer_approval(r["id"], "reject", "Monthly was right.")
    assert r["status"] == "rejected" and r["done"] and crew.task(plant["grease"])["interval"] == 2
    # One that can't be made isn't left waiting.
    d2 = drafts.open(change(plant["seal"], interval=3))
    crew.system().update_task(plant["seal"], interval=6)
    with pytest.raises(Invalid, match="Somebody has changed"):
        alex.request_approval("plan_change", context, plant["seal"], d2, after=True)
    assert crew.on("eli").approvals_waiting_count() == 0
    crew.same_after_rebuild()


# ---- people away, people gone ------------------------------------------------------------------------

def test_a_stand_in_answers_for_someone_away(crew, plant, drafts):
    crew.rule("plan_change", [(["eli", "fay"], "all")])
    d1 = drafts.open(change(plant["grease"], interval=2))
    crew.on("eli").set_stand_in("sam", "2027-01-04", "2027-01-10")
    r = crew.on("bea").request_approval("plan_change", {}, plant["grease"], d1)
    with pytest.raises(NotYours):
        crew.on("sam").answer_approval(r["id"], "approve")  # not until the 4th
    crew.day = "2027-01-04"
    assert crew.on("sam").approvals_waiting_count() == 1
    assert crew.on("sam").approval_request(r["id"])["can"]["answer"] == [{"for": {"uid": "eli", "name": "Eli"}}]
    r = crew.on("sam").answer_approval(r["id"], "approve")
    assert (r["answers"][0]["by"]["name"], r["answers"][0]["for"]["name"]) == ("Sam", "Eli")
    assert crew.on("fay").answer_approval(r["id"], "approve")["status"] == "approved"
    crew.day = "2027-01-11"
    assert crew.on("dana").approval_settings()["stand_ins"] == []
    crew.same_after_rebuild()


def test_a_stand_in_isnt_a_way_round_the_rules(crew, plant, drafts):
    crew.rule("plan_change", [(["bea", "cam", "eli"], 2)])
    crew.on("bea").set_stand_in("alex", "2027-01-01", "2027-02-01")
    crew.on("cam").set_stand_in("eli", "2027-01-01", "2027-02-01")
    d1 = drafts.open(change(plant["grease"], interval=2))
    r = crew.on("alex").request_approval("plan_change", {}, plant["grease"], d1)
    with pytest.raises(NotYours):
        crew.on("alex").answer_approval(r["id"], "approve")  # the author, for Bea
    crew.on("eli").answer_approval(r["id"], "approve")
    with pytest.raises(NotYours):
        crew.on("eli").answer_approval(r["id"], "approve", for_person="cam")  # two of them means two people
    # A stand-in's own stand-in isn't asked.
    crew.on("alex").set_stand_in("gus", "2027-01-01", "2027-02-01")
    assert crew.on("gus").approvals_waiting_count() == 0


def test_who_may_set_a_stand_in(crew):
    eli = crew.on("eli")
    for args, why in ((("eli",), "someone else"), (("zed",), "isn't in the team"),
                      (("sam", "2027-01-10", "2027-01-05"), "before the first"),
                      (("sam", "2026-01-01", "2026-01-05"), "have passed"),
                      (("sam", "2027-01-01", "2029-01-05"), "a year at most")):
        with pytest.raises(Invalid, match=why):
            eli.set_stand_in(*args)
    with pytest.raises(NotYours, match="Only an administrator"):
        eli.set_stand_in("sam", person="fay")
    with pytest.raises(NotYours, match="Only a person signed in"):
        crew.acting("eli").set_stand_in("sam")
    eli.set_stand_in("sam", "2027-01-05", "2027-01-08")
    with pytest.raises(Invalid, match="Sam already stands in"):
        eli.set_stand_in("gus", "2027-01-08", "2027-01-20")
    x = crew.on("dana").set_stand_in("gus", "2027-01-05", "2027-01-08", person="fay")["stand_ins"]
    assert [(s["person"]["name"], s["stand_in"]["name"], s["set_by"]["name"]) for s in x] == [
        ("Eli", "Sam", "Eli"), ("Fay", "Gus", "Dana")]
    with pytest.raises(NotYours):
        crew.on("gus").remove_stand_in(x[0]["id"])
    assert len(eli.remove_stand_in(x[0]["id"])["stand_ins"]) == 1


def test_someone_leaves_and_the_rest_carry_on(crew, plant, drafts):
    ops = crew.group("Operations supervisors", "eli", "fay", "gus")
    crew.rule("plan_change", [(ops, "all")])
    d1 = drafts.open(change(plant["grease"], interval=2))
    r = crew.on("alex").request_approval("plan_change", {}, plant["grease"], d1)
    crew.on("eli").answer_approval(r["id"], "approve")
    crew.leaves("gus")
    # Fay's was the last one needed.
    assert crew.on("fay").answer_approval(r["id"], "approve")["status"] == "approved"

    d2 = drafts.open(change(plant["grease"], interval=3))
    r = crew.on("alex").request_approval("plan_change", {}, plant["grease"], d2)
    crew.on("eli").answer_approval(r["id"], "approve")
    crew.switch_off("fay")
    # Nobody left to hear from: the daily run moves it on, and makes the change.
    crew.acting("scheduler").remind_approvals()
    r = crew.on("alex").approval_request(r["id"])
    assert r["status"] == "approved" and r["done"] and crew.task(plant["grease"])["interval"] == 3
    crew.same_after_rebuild()


def test_an_empty_group_waits_is_reported_to_the_owner_and_never_counts_as_a_yes(crew, plant, drafts):
    ops = crew.group("Operations supervisors", "eli", "fay")
    crew.rule("plan_change", [(ops, "all")])
    d1 = drafts.open(change(plant["grease"], interval=2))
    r = crew.on("alex").request_approval("plan_change", {}, plant["grease"], d1)
    crew.leaves("eli"), crew.leaves("fay")
    for day in ("2027-01-06", "2027-02-06", "2028-01-06"):  # silence is never a yes
        crew.day = day
        crew.acting("scheduler").remind_approvals()
    assert crew.on("alex").approval_request(r["id"])["status"] == "waiting" and drafts.issued == []
    dana = crew.on("dana").approvals_waiting_for_me()
    assert dana["problems"][0]["stuck"] == ["Nobody in Operations supervisors can answer."]
    assert crew.on("alex").approvals_waiting_for_me()["problems"] == []
    settings = crew.on("dana").approval_settings()
    assert settings["groups"][0]["empty"] and "Nobody in Operations supervisors" in settings["rules"][0]["problems"][0]
    # The owner puts someone in it, and they can answer the request already sent.
    crew.on("dana").save_approval_group("Operations supervisors", ["gus", "hana"], group_id=ops)
    crew.on("gus").answer_approval(r["id"], "approve")
    assert crew.on("hana").answer_approval(r["id"], "approve")["done"]


def test_reminders_are_worked_out_once_and_then_the_second_group_is_asked(crew, plant, drafts):
    ops, boss = crew.group("Operations supervisors", "eli", "fay"), crew.group("Site manager", "gus")
    crew.rule("plan_change", [(ops, "all")], then_ask={"group_id": boss})
    d1 = drafts.open(change(plant["grease"], interval=2))
    r = crew.on("alex").request_approval("plan_change", {}, plant["grease"], d1)
    crew.on("eli").answer_approval(r["id"], "approve")
    crew.on("fay").set_stand_in("sam", "2027-01-05", "2027-01-31")
    daily = lambda: [(x["kind"], [p["name"] for p in x["people"]]) for x in crew.acting("scheduler").remind_approvals()]  # noqa: E731
    crew.day = "2027-01-05"
    assert daily() == []
    crew.day = "2027-01-06"  # three days on: those not heard from, and who stands in for them
    assert daily() == [("reminder", ["Fay", "Sam"])] and daily() == []
    assert crew.on("gus").approvals_waiting_count() == 0
    crew.day = "2027-01-09"  # three more: the second group, whose one answer will do
    assert crew.on("gus").approvals_waiting_count() == 1
    assert daily() == [("second", ["Gus"])] and daily() == []
    assert crew.on("gus").answer_approval(r["id"], "approve")["status"] == "approved"
    crew.same_after_rebuild()


# ---- a personal workspace, and where a request shows ------------------------------------------------------

def test_a_personal_workspace_has_no_approvals_and_says_why(crew):
    m = crew.acting("alex", org="alex")
    m.signed_in = {"uid": "alex", "name": "Alex"}
    settings = m.approval_settings()
    assert settings["team"] is None and "Approvals are for teams" in settings["why"]
    assert m.approval_needed("plan_change", {}) is None
    for act in (lambda: m.save_approval_group("G", ["alex"]), lambda: m.request_approval("plan_change", {}, "x", "d1")):
        with pytest.raises(Invalid, match="Approvals are for teams"):
            act()


def test_a_request_shows_on_what_it_is_about(crew, plant, asked):
    m = crew.on("alex")
    line = m.approvals_about(plant["grease"])[0]
    assert (line["waiting_for"], line["on"], line["asked_by"]["name"]) == ("Operations supervisors", "2027-01-03", "Alex")
    assert m.approvals_about(plant["seal"]) == []
    assert [r["id"] for r in m.approvals_waiting_for_me()["sent"]] == [asked]
    assert m.approvals("waiting")["total"] == 1 and m.approvals("approved")["total"] == 0


def test_a_kind_added_elsewhere_is_covered_like_the_others(crew, plant, monkeypatch):
    monkeypatch.setattr(kinds, "KINDS", dict(kinds.KINDS))
    approvals.add_kind(kinds.Kind("order_parts", "Ordering parts", "Ordering parts", "order parts",
                                  frozenset({kinds.AT, kinds.COST})))
    crew.rule("order_parts", [(["eli", "fay"], "any")], {"cost_from": 100})
    assert crew.acting("alex").approval_needed("order_parts", {"cost": 150})
    assert "order_parts" in [k["id"] for k in crew.on("dana").approval_settings()["kinds"]]
