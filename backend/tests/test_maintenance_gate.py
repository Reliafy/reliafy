"""What a team's approval rules hold back, and what happens to it: putting a visit off, closing a job, a
batch and a draft, sent, made on the last yes, made now and approved after, or not able to be made. All
made-up people and plant. That every way in is held is test_maintenance_gate_every_way_in.py."""

import contextlib
import logging
import threading
import time

import pytest

from backend.maintenance.approvals import gate
from backend.maintenance.approvals.gate import Held, NotLookedAt, Sent
from backend.maintenance.approvals.setup_ops import NotYours
from backend.maintenance.core.errors import Changed, Invalid, NotFound
from backend.maintenance.visit_moves import VisitMoveOps
from backend.maintenance.write_classes import PLAN
from backend.tests.approvals_support import Crew, Drafts, change, on_the_app

M, API = "/api/maintenance", "/api/v1/maintenance"
NAMES = ("Alex", "Bea", "Cam", "Dana", "Eli", "Fay")


@pytest.fixture()
def crew(monkeypatch):
    return Crew(monkeypatch, NAMES)


@pytest.fixture()
def drafts(crew):
    return Drafts(crew)


@pytest.fixture()
def plant(crew):
    """A pump greased monthly (due 20 Jan 2027) and walked round weekly, and a job open on it."""
    m = crew.acting("alex")
    pump = m.create_position("Feed pump")["id"]
    grease = m.create_task(pump, "Grease the bearings", 1, "months", last_done="2026-12-20")["id"]
    walk = m.create_task(pump, "Walk round", 1, "weeks", last_done="2027-01-02")["id"]
    job = m.open_work_order(title="Fix the seal", position_id=pump, type="corrective")["id"]
    return {"pump": pump, "grease": grease, "walk": walk, "job": job}


@contextlib.contextmanager
def asking(reason="", now=False):
    """The same change made again by someone told it needs approval, saying to send it, or do it now."""
    token = gate.ASKING.set(gate.Asking(reason=reason, now=now))
    try:
        yield gate.ASKING.get()
    finally:
        gate.ASKING.reset(token)


def sent(do, reason="No crew that week") -> dict:
    with asking(reason), pytest.raises(Sent) as going:
        do()
    return going.value.request


def _events(crew, type: str) -> list[dict]:
    return [e["payload"] for e in crew.store.log.since(0) if e["type"] == type]


ANY = [(["eli", "fay"], "any")]


# ---- one of the work's own changes ------------------------------------------------------------------

def test_a_deferral_waits_while_the_visit_stays_due_and_the_work_goes_on(crew, plant):
    crew.rule("defer_visit", ANY, {"deferred_days_from": 7})
    alex = crew.on("alex")
    assert alex.defer_visit(plant["walk"], "2027-01-12", "Wet")["due"] == "2027-01-12"  # 3 days: no rule covers it

    def put_off():
        return alex.defer_visit(plant["grease"], "2027-02-03", "No crew that week")

    with pytest.raises(Held, match="This needs approval: Eli or Fay. Nothing has been changed.") as held:
        put_off()
    assert held.value.answer["says"] == ["“Grease the bearings”: due 3 Feb 2027, was 20 Jan 2027"]
    assert held.value.answer["facts"] == ["deferred by 14 days"]
    r = sent(put_off)
    assert held.value.answer["reason"] == r["reason"] == "No crew that week"  # it isn't asked for twice
    assert (r["kind"], r["subject"]["name"], r["draft_id"]) == ("defer_visit", "Grease the bearings", None)
    # Meanwhile it's due when it was, and its job is raised then.
    assert alex.visit(plant["grease"])["due"] == "2027-01-20"
    with pytest.raises(Changed, match="already waiting for approval"):
        sent(put_off)
    crew.system().generate(30)
    job = alex.work_order(alex.visit(plant["grease"])["work_order"]["id"])
    assert job["due"] == "2027-01-20"
    # The last yes puts it off, as Alex, on that approval; the date it was first due is kept.
    assert crew.on("eli").answer_approval(r["id"], "approve")["done"] is True
    seen = alex.visit(plant["grease"])
    assert (seen["original_due"], seen["due"]) == ("2027-01-20", "2027-02-03")
    assert alex.work_order(job["id"])["due"] == "2027-02-03"
    [_, moved] = _events(crew, "visit.deferred")
    assert (moved["by"], moved["approval"], moved["reason"]) == ("alex", r["id"], "No crew that week")
    crew.same_after_rebuild()


def test_an_approved_deferral_of_a_visit_that_has_been_held_or_moved_since_says_so(crew, plant):
    crew.rule("defer_visit", ANY, {"deferred_days_from": 7})
    alex = crew.on("alex")
    r = sent(lambda: alex.defer_visit(plant["walk"], "2027-01-30", "No crew"))
    crew.on("bea").defer_visit(plant["walk"], "2027-01-11", "Wet")  # by a couple of days, which nobody has to agree to
    r = crew.on("eli").answer_approval(r["id"], "approve")
    assert r["done"] is False and "changed since this was sent" in r["why_not_done"]
    assert alex.visit(plant["walk"])["due"] == "2027-01-11"
    r = sent(lambda: alex.defer_visit(plant["grease"], "2027-02-03", "No crew"))
    crew.day = "2027-01-19"
    job = crew.acting("bea").open_work_order(plant["pump"], "Grease", type="preventive",
                                                 task_id=plant["grease"])["id"]
    crew.acting("bea").close_work_order(job, [], on="2027-01-19")
    before = len(crew.store.log.since(0))
    r = crew.on("eli").answer_approval(r["id"], "approve")
    assert r["status"] == "approved" and r["done"] is False and r["why_not_done"].startswith("It's due on 19 Feb 2027 now")
    assert [e["type"] for e in crew.store.log.since(0)[before:]] == ["approval.answered", "approval.finished"]
    assert alex.visit(plant["grease"])["due"] == "2027-02-19"
    crew.same_after_rebuild()


def test_skipping_and_closing_wait_too_and_are_done_as_they_were_asked_for(crew, plant):
    crew.rule(["skip_visit", "close_job"], ANY)
    alex = crew.on("alex")
    skip = sent(lambda: alex.skip_visit(plant["walk"], "Shut for the holidays"))
    close = sent(lambda: alex.close_work_order(plant["job"], [{"kind": "repair", "notes": "Repacked"}], notes="All good"))
    assert alex.visit(plant["walk"])["due"] == "2027-01-09" and alex.work_order(plant["job"])["status"] == "open"
    crew.day = "2027-01-05"
    for r in (skip, close):
        assert crew.on("fay").answer_approval(r["id"], "approve")["done"] is True
    assert alex.visit(plant["walk"])["due"] == "2027-01-16"
    job = alex.work_order(plant["job"])
    # Closed on the day it was done, not the day somebody agreed.
    assert (job["status"], job["closed"], job["actions"][0]["notes"]) == ("closed", "2027-01-03", "Repacked")
    crew.same_after_rebuild()


def test_a_job_raised_by_hand_past_its_visit_is_a_deferral_and_waits_like_one(crew, plant):
    crew.rule("defer_visit", ANY, {"deferred_days_from": 7})
    alex = crew.on("alex")

    def raise_it(task="grease", due="2027-02-03", **more):
        return crew.on("alex").raise_by_hand(None, None, "preventive", plant[task], due, reason="No crew", **more)

    assert raise_it("walk", "2027-01-12")["due"] == "2027-01-12"  # 3 days: no rule covers it
    with pytest.raises(Held) as held:
        raise_it()
    assert held.value.answer["says"] == ["“Grease the bearings”: due 3 Feb 2027, was 20 Jan 2027"]
    with pytest.raises(NotFound):  # what's wrong with the job is said now, not once it's approved
        raise_it(location_id="nowhere")
    r, again = sent(raise_it), alex.visit(plant["grease"])
    assert (again["due"], again["work_order"]) == ("2027-01-20", None)
    # The last yes raises the job and puts the visit off, together.
    assert crew.on("eli").answer_approval(r["id"], "approve")["done"] is True
    seen = alex.visit(plant["grease"])
    assert (seen["original_due"], seen["due"]) == ("2027-01-20", "2027-02-03")
    assert alex.work_order(seen["work_order"]["id"])["due"] == "2027-02-03"
    assert _events(crew, "visit.deferred")[-1]["approval"] == r["id"]
    crew.same_after_rebuild()


def test_a_job_raised_meanwhile_isnt_raised_again_when_its_deferral_is_approved(crew, plant):
    crew.rule("defer_visit", ANY)
    r = sent(lambda: crew.on("alex").raise_by_hand(None, None, "preventive", plant["grease"], "2027-02-03", reason="No crew"))
    crew.on("bea").open_work_order(None, None, "preventive", plant["grease"])
    jobs = len(crew.store.nodes("team:plant", "WorkOrder"))
    r = crew.on("eli").answer_approval(r["id"], "approve")
    assert r["done"] is False and "changed since this was sent" in r["why_not_done"]
    assert len(crew.store.nodes("team:plant", "WorkOrder")) == jobs and _events(crew, "visit.deferred") == []


@pytest.mark.parametrize("what", ["plan_change", "close_job"])
def test_closing_a_job_and_changing_what_the_next_counts_from_waits_for_either_rule(crew, plant, what):
    crew.system().set_task_counts_from(plant["grease"], "plan")
    job = crew.on("alex").open_work_order(None, None, "preventive", plant["grease"])["id"]
    crew.rule(what, ANY)
    crew.day = "2027-01-22"

    def close():
        return crew.on("alex").close_work_order(job, count_from_done=[plant["grease"]])

    before = len(crew.store.log.since(0))
    if what == "plan_change":  # made by a way in that doesn't look first, it's refused underneath
        with pytest.raises(NotLookedAt):
            close()
        assert len(crew.store.log.since(0)) == before
        asked = crew.on("alex")
        shut = gate.Change(PLAN, lambda m: m.close_work_order(job, count_from_done=[plant["grease"]]), lambda: [
            {"do": "work_orders.close", "args": {"work_order_id": job, "count_from_done": [plant["grease"]]}}])
        with pytest.raises(Held) as held:
            gate.through(asked, shut)
        assert set(held.value.answer["says"]) == {"“Grease the bearings”: the next one counts from the day it was done",
                                                  "Close job #2 “Grease the bearings”, done 22 Jan 2027"}
        r = sent(lambda: gate.through(crew.on("alex"), shut))
    else:
        r = sent(close)
    assert crew.task(plant["grease"])["counts_from"]["value"] == "plan"
    crew.day = "2027-01-25"
    assert crew.on("eli").answer_approval(r["id"], "approve")["done"] is True
    seen = crew.task(plant["grease"])
    # Counted from the day it was done, not the day somebody agreed.
    assert (seen["counts_from"]["value"], seen["last_done"], seen["next_due"]) == ("done", "2027-01-22", "2027-02-22")
    assert crew.on("alex").work_order(job)["status"] == "closed"
    crew.same_after_rebuild()


def test_going_past_a_limit_is_refused_unless_a_rule_lets_somebody_agree_to_it(crew, plant, monkeypatch):
    why = "Never more than 40 days apart: 29 Jan 2027 at the latest."
    monkeypatch.setattr(VisitMoveOps, "_past_limit", lambda self, what, context: why if context["to"] > "2027-01-29" else None)
    alex = crew.on("alex")

    def far():
        return crew.on("alex").defer_visit(plant["grease"], "2027-02-03", "No crew")

    for rules in ([], ["defer_visit"]):  # a rule on deferring isn't one that lets anyone past a limit
        for what in rules:
            crew.rule(what, ANY)
        with pytest.raises(Invalid, match="Never more than 40 days") as refused:
            far()
        assert not isinstance(refused.value, Held)
    crew.rule("past_limit", [(["cam", "bea"], "any"), (["dana", "bea"], "any")])
    with pytest.raises(Held) as held:
        far()
    assert len(held.value.answer["rules"]) == 2 and why in held.value.answer["says"]
    r = sent(far)
    for who in ("fay", "cam"):  # the rule on deferring asks Eli or Fay as well
        crew.on(who).answer_approval(r["id"], "approve")
    assert alex.visit(plant["grease"])["due"] == "2027-01-20"
    crew.on("dana").answer_approval(r["id"], "approve")
    assert alex.visit(plant["grease"])["due"] == "2027-02-03"


def test_done_now_and_approved_after_a_rejection_changes_the_record_only(crew, plant):
    strict = crew.rule("defer_visit", ANY)
    alex = crew.on("alex")

    def put_off():
        return alex.defer_visit(plant["grease"], "2027-02-03", "No crew")

    with asking("Storm", now=True), pytest.raises(Invalid, match="can't be done before it's approved"):
        put_off()
    assert _events(crew, "visit.deferred") == []
    crew.on("dana").save_approval_rule({"what": ["defer_visit"], "steps": [{"people": ["eli", "fay"]}], "after": True}, strict)
    with pytest.raises(Held) as held:
        put_off()  # it's still their choice, so it isn't done unasked
    assert held.value.answer["now"] is True
    with asking("Storm", now=True) as asked:
        assert put_off()["due"] == "2027-02-03"
    r = crew.on("eli").approval_request(asked.request["id"])
    assert r["status"] == "waiting" and r["after"] and r["done"] and r["reason"] == "Storm"
    r = crew.on("eli").answer_approval(r["id"], "reject", "We had a crew.")
    assert r["status"] == "rejected" and r["done"] and alex.visit(plant["grease"])["due"] == "2027-02-03"
    assert len(_events(crew, "visit.deferred")) == 1
    crew.same_after_rebuild()


def test_saying_send_it_when_nothing_covers_it_is_refused_not_done(crew, plant):
    crew.rule("defer_visit", ANY, {"deferred_days_from": 30})
    alex = crew.on("alex")
    for now in (False, True):
        with asking("x", now=now), pytest.raises(Invalid, match="doesn't need approval. Nothing has been changed"):
            alex.defer_visit(plant["grease"], "2027-02-03", "No crew")
        with asking("x", now=now), pytest.raises(Invalid, match="doesn't need approval"):
            alex.create_position("Another pump")
    assert alex.visit(plant["grease"])["due"] == "2027-01-20"


# ---- a draft ------------------------------------------------------------------------------------------

def test_a_draft_a_rule_covers_is_sent_not_issued_and_the_last_yes_issues_it(crew, plant, drafts):
    crew.rule("plan_change", [(["bea", "cam"], "any"), (["eli", "fay"], "any")])
    d = drafts.open(change(plant["grease"], interval=2), change(plant["walk"], interval=2), title="Winter plan")
    with pytest.raises(Held, match="Bea or Cam, then Eli or Fay"):
        crew.on("alex").issue_draft(d)
    assert drafts.issued == [] and drafts.state(d)[0] == "open"
    assert crew.on("alex").preview_draft(d)["needs_approval"]["who"].startswith("Bea or Cam, then")  # said before
    r = sent(lambda: crew.on("alex").issue_draft(d), "Two years of clean checks")
    assert r["subject"]["name"] == "Winter plan" and len(r["says"]) == 2 and drafts.state(d) == ("sent", r["id"])
    # Where it stands is on the draft too; it isn't asked about twice.
    seen = crew.on("alex").draft(d)["approval"]
    assert (seen["id"], seen["status"], seen["what"], seen["whats"]) == (r["id"], "waiting", r["says"][0], 2)
    assert crew.on("alex").preview_draft(d)["needs_approval"] is None
    # Nobody issues it on the way: not whoever made it, and not with an approval nobody has given.
    for approval in (None, r["id"], "made-up"):
        with pytest.raises(Invalid, match="waiting for approval"):
            crew.on("alex").issue_draft(d, approval)
    with pytest.raises(Invalid, match="waiting for approval"):
        crew.on("alex").edit_draft(d, title="Another")
    crew.on("bea").answer_approval(r["id"], "approve")
    assert drafts.issued == []
    crew.on("fay").answer_approval(r["id"], "approve")
    assert drafts.issued == [(d, r["id"], "alex")] and crew.task(plant["grease"])["interval"] == 2
    [about] = crew.on("alex").approvals_about(plant["grease"])
    assert (about["done"], about["decided"]["by"]["name"], about["decided"]["on"]) == (True, "Fay", "2027-01-03")
    crew.same_after_rebuild()


def test_an_approval_is_for_one_change_and_is_used_once(crew, plant, drafts):
    crew.rule("plan_change", ANY)
    first = drafts.open(change(plant["grease"], interval=2))
    other = drafts.open(change(plant["walk"], interval=2))
    r = sent(lambda: crew.on("alex").issue_draft(first))
    crew.on("eli").answer_approval(r["id"], "approve")
    with pytest.raises(Held):
        crew.on("alex").issue_draft(other, r["id"])
    with pytest.raises(Invalid, match="issued already"):
        crew.on("alex").issue_draft(first, r["id"])
    assert drafts.issued == [(first, r["id"], "alex")] and crew.task(plant["walk"])["interval"] == 1


def test_a_change_approved_that_cant_be_made_goes_back_to_its_author_with_why(crew, plant, drafts):
    crew.rule("plan_change", ANY)
    d = drafts.open(change(plant["grease"], interval=2))
    r = sent(lambda: crew.on("alex").issue_draft(d))
    crew.system().update_task(plant["grease"], interval=3)  # somebody changes the same thing
    r = crew.on("eli").answer_approval(r["id"], "approve")
    assert r["status"] == "approved" and r["done"] is False
    assert r["why_not_done"].startswith("Somebody has changed “Grease the bearings” since")
    assert drafts.issued == [] and crew.task(plant["grease"])["interval"] == 3
    # Its author looks at it as things are now, and makes it: it's the change people said yes to.
    alex = crew.on("alex")
    assert alex.approval_request(r["id"])["can"]["retry"] is True
    with pytest.raises(Changed, match="Preview it again"):
        alex.issue_draft(d, r["id"])
    assert alex.preview_draft(d)["ok"] is True
    assert alex.retry_approved(r["id"])["done"] is True
    assert drafts.issued == [(d, r["id"], "alex")] and crew.task(plant["grease"])["interval"] == 2
    crew.same_after_rebuild()


def test_a_sent_draft_and_its_request_go_together(crew, plant, drafts):
    crew.rule("plan_change", ANY)
    alex = crew.on("alex")
    d = drafts.open(change(plant["grease"], interval=2))
    r = sent(lambda: alex.issue_draft(d))
    # The draft withdrawn: so is its request.
    alex.withdraw_draft(d)
    assert drafts.state(d)[0] == "withdrawn" and alex.approval_request(r["id"])["status"] == "withdrawn"
    # The request withdrawn, sent back or rejected: the draft is open again, with why.
    for end, status in ((lambda i: alex.withdraw_approval(i, "Not yet"), "withdrawn"),
                        (lambda i: crew.on("eli").answer_approval(i, "send_back", "Try 6 weeks"), "sent_back"),
                        (lambda i: crew.on("eli").answer_approval(i, "reject", "Monthly is right"), "rejected")):
        d = drafts.open(change(plant["grease"], interval=2))
        r = sent(lambda: alex.issue_draft(d))
        end(r["id"])
        assert drafts.state(d)[0] == "open" and alex.approval_request(r["id"])["status"] == status
        with pytest.raises(Held):
            alex.issue_draft(d, r["id"])
        alex.withdraw_draft(d)
    # One change held on its own: taking it back leaves no draft behind; sent back, it can be changed.
    def change_it():
        return gate.through(alex, gate.Change("plan", lambda m: m.update_task(plant["grease"], interval=2),
                                              lambda: [change(plant["grease"], interval=2)]))
    r = sent(change_it)
    alex.withdraw_approval(r["id"], "Changed my mind")
    assert drafts.state(r["draft_id"])[0] == "withdrawn"
    r = sent(change_it)
    crew.on("eli").answer_approval(r["id"], "send_back", "Try 6 weeks")
    assert drafts.state(r["draft_id"])[0] == "open"
    crew.same_after_rebuild()


def test_two_last_answers_at_the_same_moment_make_the_change_once(crew, plant, drafts):
    crew.rule(["plan_change", "defer_visit"], ANY)
    alex = crew.on("alex")
    d = drafts.open(change(plant["walk"], interval=2))
    asked = [sent(lambda: alex.issue_draft(d)), sent(lambda: alex.defer_visit(plant["grease"], "2027-02-03", "No crew"))]
    for r in asked:
        together, said = threading.Barrier(2), []

        def answer(uid):
            m = crew.on(uid)
            together.wait()
            try:
                said.append(m.answer_approval(r["id"], "approve")["status"])
            except Changed as err:  # the other had answered by the time this one looked
                said.append(str(err))
        threads = [threading.Thread(target=answer, args=(uid,)) for uid in ("eli", "fay")]
        [t.start() for t in threads]
        [t.join(30) for t in threads]
        assert len(said) == 2 and "approved" in said, said
        assert alex.approval_request(r["id"])["done"] is True
    assert len(drafts.issued) == 1 and len(_events(crew, "visit.deferred")) == 1
    assert crew.task(plant["walk"])["interval"] == 2
    crew.same_after_rebuild()


# ---- who can say yes --------------------------------------------------------------------------------

def test_nobody_gets_their_own_change_through(crew, plant, drafts):
    group = crew.group("Supervisors", "alex", "bea", "eli")
    crew.rule("plan_change", [(group, "any")])
    d = drafts.open(change(plant["grease"], interval=2))
    # Bea put something in it too, so she's an author of what Alex sends.
    crew.on("bea").edit_draft(d, changes=[change(plant["grease"], interval=3)])
    r = sent(lambda: crew.on("alex").issue_draft(d))
    for uid in ("alex", "bea"):
        with pytest.raises(NotYours, match="your own change"):
            crew.on(uid).answer_approval(r["id"], "approve")
    # Not through somebody they stand in for, nor by naming them.
    crew.on("eli").set_stand_in("alex", "2027-01-01", "2027-02-01")
    for as_whom in (None, "eli"):
        with pytest.raises(NotYours):
            crew.on("alex").answer_approval(r["id"], "approve", for_person=as_whom)
    # A script or an agent acting for someone who may answer can't: nobody is signed in on it.
    for uid in ("eli", "alex"):
        with pytest.raises(NotYours, match="can't give it"):
            crew.acting(uid).answer_approval(r["id"], "approve")
    # Taken out of the group since it was sent, Eli isn't asked any more, and nobody else's yes is taken for his.
    supervisors = next(g for g in crew.on("dana").approval_settings()["groups"] if g["id"] == group)
    crew.on("dana").save_approval_group("Supervisors", ["alex", "bea", "cam"], group, supervisors["rev"])
    with pytest.raises(NotYours, match="isn't waiting for you"):
        crew.on("eli").answer_approval(r["id"], "approve")
    assert drafts.issued == []
    assert crew.on("cam").answer_approval(r["id"], "approve")["done"] is True
    crew.same_after_rebuild()


def test_the_author_approves_their_own_where_the_rule_says_so(crew, plant, drafts):
    crew.rule("plan_change", [(["alex", "eli"], "any")], own=True)
    d = drafts.open(change(plant["grease"], interval=2))
    r = sent(lambda: crew.on("alex").issue_draft(d))
    assert crew.on("alex").answer_approval(r["id"], "approve")["done"] is True
    assert drafts.issued == [(d, r["id"], "alex")]


# ---- underneath --------------------------------------------------------------------------------------

def test_a_way_in_that_forgets_to_ask_is_refused_underneath_and_logged(crew, plant, caplog):
    alex = crew.acting("alex")
    alex.update_task(plant["grease"], interval=2)  # no rules: as it always was
    crew.rule(["plan_change", "close_job"], ANY)
    before = crew.store.log.since(0)
    with caplog.at_level(logging.ERROR), pytest.raises(NotLookedAt, match="approvals/gate.py"):
        alex.update_task(plant["grease"], interval=3)
    assert "task.updated" in caplog.text and "by alex" in caplog.text
    with pytest.raises(NotLookedAt):  # carried by something else
        alex._emit("op.applied", {"op_id": "o", "events": [{"type": "task.retired", "payload": {"id": plant["walk"]}}]})
    with pytest.raises(NotLookedAt):  # one of the work's own, written without the method that asks
        alex._emit("work_order.closed", {"id": plant["job"], "on": "2027-01-03"})
    assert crew.store.log.since(0) == before
    # What isn't covered goes on, and so does Reliafy's own work.
    alex.create_position("Another pump")
    alex.set_work_status(plant["job"], "in_progress")
    crew.day = "2027-01-20"
    assert crew.system().generate(7)["work_orders"]
    crew.system().update_task(plant["grease"], interval=3)
    crew.same_after_rebuild()


def test_someones_own_workspace_never_waits(crew, monkeypatch):
    mine = crew.acting("alex", org="alex")
    pump = mine.create_position("Pump")["id"]
    task = mine.create_task(pump, "Grease", 1, "months")["id"]
    monkeypatch.setattr(type(mine), "_approval_rules", lambda self: pytest.fail("rules were looked up"))
    assert gate.kinds(mine) == frozenset()
    gate.through(mine, gate.Change("plan", lambda m: m.update_task(task, interval=2), lambda: []))
    with asking("x"), pytest.raises(Invalid, match="doesn't need approval"):
        mine.update_task(task, interval=3)


# ---- over the wire ------------------------------------------------------------------------------------

@pytest.fixture()
def web(monkeypatch):
    yield from on_the_app(monkeypatch)


@pytest.fixture()
def wired(web):
    """A team whose rule covers plan changes and closing jobs, the tool acting on that team's workspace."""
    m = web.m()
    pump = m.create_position("Feed pump")["id"]
    tasks = [m.create_task(pump, name, 1, "months")["id"] for name in ("Grease the bearings", "Walk round")]
    job = m.open_work_order(title="Fix the seal", position_id=pump, type="corrective")["id"]
    web.rule(["plan_change", "close_job"])
    web.tools_in_the_team()
    return {"pump": pump, "grease": tasks[0], "walk": tasks[1], "job": job}


def test_an_agent_asks_for_approval_and_cant_give_it(web, wired, mcp_on):
    from backend.tests.test_maintenance_mcp import _session

    batch = [change(wired["grease"], interval=2), {"do": "tasks.create", "args": {
        "position_id": wired["pump"], "name": "Check the seal", "interval": 6, "unit": "months"}}]
    before = web.events()

    async def go(client):
        async def call(action, **args):
            return await client.call_tool("maintenance", {"action": action, "args": args})
        one = await call("tasks.update", **batch[0]["args"])
        tried = await call("apply", operations=batch, dry_run=True)
        several = await call("apply", operations=batch, dry_run=False)
        nothing = await call("approvals.send", changes=[{"do": "positions.create", "args": {"name": "P"}}])
        reads = await call("approvals.send", changes=[{"do": "list.tasks", "args": {}}])
        asked = await call("approvals.send", changes=batch, reason="Two years of clean checks")
        request = asked.structured_content["sent_for_approval"]
        own = await call("approvals.answer", request_id=request["id"], answer="approve")
        return one, tried, several, nothing, reads, asked, own

    one, tried, several, nothing, reads, asked, own = _session(web.token("alex"), go)
    assert one.is_error and several.is_error and own.is_error and nothing.is_error and reads.is_error
    for said in (one, several):
        text = said.content[0].text
        assert "This needs approval: Eli or Fay. Nothing has been changed." in text and "approvals.send" in text
    assert tried.structured_content["needs_approval"]["who"] == "Eli or Fay"
    assert "doesn't need approval" in nothing.content[0].text and "isn't a change" in reads.content[0].text
    assert "can't give it" in own.content[0].text
    request = asked.structured_content["sent_for_approval"]
    assert request["reason"] == "Two years of clean checks" and "nothing has been changed yet" in asked.content[0].text
    assert [t for t, _ in web.events()[len(before):]] == ["plan_draft.opened", "plan_draft.sent", "approval.requested"]
    r = web.call("POST", f"{M}/approvals/{request['id']}/answer", "eli", {"answer": "approve"})
    assert r.json()["done"] is True
    names = {t["name"]: t["interval"] for t in web.m().s.nodes(web.org, "Task")}
    assert names == {"Grease the bearings": 2, "Walk round": 1, "Check the seal": 6}


def test_a_token_asks_as_its_owner_and_cant_say_yes(web, wired):
    token, path = web.token("eli"), f"{M}/tasks/{wired['grease']}"
    asks = {"changes": [change(wired["grease"], interval=2)]}
    r = web.call("POST", f"{API}/approvals.send", "eli", {**asks, "now": True}, bearer=token)
    assert r.status_code == 422 and "can't be done before it's approved" in r.json()["detail"], r.text
    r = web.call("POST", f"{API}/approvals.send", "eli", asks, bearer=token)
    request = r.json()["sent_for_approval"]
    assert r.status_code == 202 and request["asked_by"]["name"] == "Eli"
    # Eli is one of those asked, but it's his: neither he nor his token answers it.
    for bearer in (None, token):
        r = web.call("POST", f"{M}/approvals/{request['id']}/answer", "eli", {"answer": "approve"}, bearer=bearer)
        assert r.status_code == 403, r.text
    # Nor does naming an approval, his own request's or a made-up one, issue its draft.
    for approval in (request["id"], "made-up"):
        for call in ((f"{M}/plan-drafts/{request['draft_id']}/issue", {"approval_id": approval}, None),
                     (f"{API}/plans.issue_draft", {"draft_id": request["draft_id"], "approval_id": approval}, token)):
            r = web.call("POST", call[0], "eli", call[1], bearer=call[2])
            assert r.status_code == 422 and "waiting for approval" in r.json()["detail"], r.text
    assert web.m().explain_task(wired["grease"])["task"]["interval"] == 1
    # Someone who may only view asks for nothing.
    r = web.call("PATCH", path, "fay", {"interval": 2}, headers={"X-Approval": "send"})
    assert r.status_code == 402
    assert web.call("POST", f"{M}/approvals/{request['id']}/answer", "fay", {"answer": "approve"}).json()["done"] is True


def test_a_phones_queued_close_waits_and_the_phone_says_how_to_go_on(web, wired):
    from backend.maintenance import sync
    from backend.tests.test_maintenance_sync import Device

    phone, alex = Device(), web.m()
    close = {"work_order_id": wired["job"], "actions": [{"kind": "repair", "notes": "Repacked"}]}
    op = phone.op("work_orders.close", close)
    before = web.events()
    [said] = phone.push(alex, op)["ops"]
    assert (said["status"], said["reason"]) == ("needs_decision", "approval") and web.events() == before
    assert said["needs_approval"]["who"] == "Eli or Fay" and "Nothing has been changed" in said["message"]
    # The person says to send it, and the phone sends the same change with that.
    [said] = phone.push(alex, {**op, "approval": {"reason": "Done on Sunday"}})["ops"]
    assert said["status"] == "applied" and said["sent_for_approval"]["reason"] == "Done on Sunday"
    assert alex.work_order(wired["job"])["status"] == "open"
    [again] = phone.push(alex, op)["ops"]  # sent twice: asked for once
    assert again["status"] == "duplicate" and len(alex.approvals()["requests"]) == 1
    r = web.call("POST", f"{M}/approvals/{said['sent_for_approval']['id']}/answer", "eli", {"answer": "approve"})
    assert r.json()["done"] is True and alex.work_order(wired["job"])["status"] == "closed"
    # The rest of what a phone sends isn't held.
    [said] = phone.push(alex, phone.op("measurements.record", {
        "point_id": alex.add_point(wired["pump"], "Hours", kind="counter", unit="hours")["id"], "value": 5}))["ops"]
    assert said["status"] == "applied"
    assert sync.applied(alex, op["op_id"]) is not None
    was = web.store.snapshot()
    web.store.rebuild()
    assert web.store.snapshot() == was


def test_a_close_that_changes_what_the_next_counts_from_is_a_plan_change_whichever_way_it_comes(web):
    from backend.tests.test_maintenance_sync import Device

    m, phone = web.system(), Device()
    pump = m.create_position("Feed pump")["id"]
    tasks = [m.create_task(pump, name, 1, "months", last_done=m.today())["id"] for name in ("Grease", "Inspect", "Test")]
    for task in tasks:
        m.set_task_counts_from(task, "plan")
    jobs = [m.open_work_order(None, None, "preventive", task)["id"] for task in tasks]
    web.rule("plan_change")
    web.tools_in_the_team()
    before = web.events()
    # On a screen, over the API, and from a phone.
    r = web.call("POST", f"{M}/work-orders/{jobs[0]}/close", "alex", {"count_from_done": tasks[:1]})
    assert r.status_code == 409 and "counts from the day it was done" in r.json()["needs_approval"]["says"][0], r.text
    r = web.call("POST", f"{API}/work_orders.close", "alex", {"work_order_id": jobs[1], "count_from_done": tasks[1:2]},
                 bearer=web.token("alex"))
    assert r.status_code == 409 and r.json()["needs_approval"]["who"] == "Eli or Fay", r.text
    [said] = phone.push(web.m(), phone.op("work_orders.close", {"work_order_id": jobs[2], "count_from_done": tasks[2:]}))["ops"]
    assert (said["status"], said["reason"]) == ("needs_decision", "approval") and web.events() == before
    # Closed as it is, it isn't one.
    r = web.call("POST", f"{M}/work-orders/{jobs[0]}/close", "alex", {})
    assert r.status_code == 200 and r.json()["status"] == "closed", r.text


def test_a_worksheet_imported_over_mcp_waits_with_the_file_it_came_from(web, wired, monkeypatch):
    from backend.maintenance import runtime
    from backend.mcp.actions.imports import _excel_rcm_position
    from backend.tests.test_maintenance_gate_changes import _sheet

    # The import acts on the caller's own workspace, which has no rules: have it act on the team's.
    opened = runtime.workspace_of
    monkeypatch.setattr(runtime, "workspace_of", lambda org, *more: opened(web.org, *more))
    name, data, _ = _sheet()["file"]
    user = {"uid": "alex", "email": "alex@example.org", "email_verified": True}

    def add():
        return _excel_rcm_position(web.db, user, {"filename": name}, data, None, None, None, wired["pump"])

    before = web.events()
    with pytest.raises(Exception, match="This needs approval: Eli or Fay"):
        add()
    assert web.events() == before
    with asking("From the review"):
        said = add()
    assert said["written"] is False
    request = said["sent_for_approval"]
    assert web.call("POST", f"{M}/approvals/{request['id']}/answer", "eli", {"answer": "approve"}).json()["done"] is True
    assert "Walk the belt" in {t["name"] for t in web.m().s.nodes(web.org, "Task")}


# ---- one save that is several changes -------------------------------------------------------------------

def _gather(web, method, path, body, draft=None, uid="alex"):
    headers = {"X-Approval": "gather", **({"X-Approval-Draft": draft} if draft else {})}
    return web.call(method, path, uid, body, headers=headers)


def test_a_save_that_makes_several_changes_is_sent_as_one(web, wired):
    """A new task, then its cost, its failure mode and its last date: each answers as if it were made, so
    the screen carries on, and those asked see the lot."""
    m, mode = web.m(), web.system().add_failure_mode(wired["pump"], "Seal worn")["id"]
    new = {"name": "Check the seal", "interval": 6, "unit": "months"}
    path, before = f"{M}/positions/{wired['pump']}/tasks", web.events()
    r = web.call("POST", path, "alex", new)
    assert r.status_code == 409 and r.json()["together"] is True
    r = _gather(web, "POST", path, new)
    draft, made = r.headers["X-Approval-Draft"], r.json()
    assert r.status_code == 200 and made["name"] == "Check the seal"
    for method, path, body in (("PATCH", f"{M}/tasks/{made['id']}", {"cost": 40}),
                               ("POST", f"{M}/tasks/{made['id']}/failure-modes/{mode}", {}),
                               ("PATCH", f"{M}/tasks/{made['id']}", {"last_done": m.today()})):
        r = _gather(web, method, path, body, draft)
        assert r.status_code == 200 and r.headers["X-Approval-Draft"] == draft, r.text
    assert {t for t, _ in web.events()[len(before):]} == {"plan_draft.opened", "plan_draft.edited"}
    assert web.call("GET", f"{M}/tasks/{made['id']}/lsa", "alex").status_code == 404  # it isn't there yet
    # One that can't be made leaves the draft as it was; nobody else adds to it, nor to one made by hand.
    was = m.draft(draft)["changes"]
    r = _gather(web, "PATCH", f"{M}/tasks/{made['id']}", {"interval": -1}, draft)
    assert r.status_code == 422 and m.draft(draft)["changes"] == was
    by_hand = m.open_draft("By hand", [change(wired["walk"], interval=2)])["id"]
    for who, into in (("eli", draft), ("alex", by_hand), ("alex", "made-up")):
        r = _gather(web, "PATCH", f"{M}/tasks/{wired['walk']}", {"interval": 3}, into, uid=who)
        assert r.status_code in (404, 422), r.text
    r = web.call("POST", f"{M}/plan-drafts/{draft}/issue", "alex", {}, headers={
        "X-Approval": "send", "X-Approval-Reason": "From%20the%20review"})
    request = r.json()["sent_for_approval"]
    assert r.status_code == 202 and request["reason"] == "From the review"
    assert "New task “Check the seal”: every 6 months" in web.m().approval_request(request["id"])["says"][0]
    r = web.call("POST", f"{M}/approvals/{request['id']}/answer", "eli", {"answer": "approve"})
    assert r.json()["done"] is True, r.text
    task = web.m().explain_task(made["id"])["task"]
    assert (task["name"], task["cost"]["typed"], task["last_done"]) == ("Check the seal", 40, m.today())
    assert web.store.edge(web.org, "MITIGATES", made["id"], mode) is not None
    was = web.store.snapshot()
    web.store.rebuild()
    assert web.store.snapshot() == was


def test_taking_a_save_back_leaves_no_draft_behind(web, wired):
    draft = _gather(web, "PATCH", f"{M}/tasks/{wired['walk']}", {"interval": 3}).headers["X-Approval-Draft"]
    r = web.call("POST", f"{M}/plan-drafts/{draft}/issue", "alex", {}, headers={"X-Approval": "send"})
    request = r.json()["sent_for_approval"]
    assert request["subject"] == {"id": wired["walk"], "name": "Walk round", "label": "Task"}
    # It shows on the task, and a second change to it is told so before anything is typed.
    assert [r["id"] for r in web.m().approvals_about(wired["walk"])] == [request["id"]]
    held = web.call("PATCH", f"{M}/tasks/{wired['walk']}", "alex", {"interval": 4}).json()["needs_approval"]
    assert (held["waiting"]["id"], held["waiting"]["waiting_for"]) == (request["id"], "Eli or Fay")
    assert web.call("POST", f"{M}/approvals/{request['id']}/withdraw", "alex", {"reason": "No"}).status_code == 200
    assert web.m().draft(draft)["status"] == "withdrawn"


# ---- on a large workspace --------------------------------------------------------------------------------

def test_with_2000_positions_a_held_change_is_answered_in_about_a_second(crew):
    """Processor time, best of three, so it doesn't depend on what else the machine is doing."""
    m = crew.acting("alex")
    for i in range(2000):
        pos = m.create_position(f"Pump {i}")["id"]
        task = m.create_task(pos, "Grease the bearings", 1, "months", last_done="2026-12-20")["id"]

    def longer(on):
        return on.update_task(task, interval=on.explain_task(task)["task"]["interval"] + 1)

    def clock(make, times):
        took = []
        for _ in range(times):
            who = crew.acting("alex")
            start = time.process_time()
            make(who)
            took.append(time.process_time() - start)
        return min(took)

    def only_the_gate(who):
        """What it adds to a change no rule covers: the way in, and the look underneath at its event."""
        gate.through(who, gate.Change("plan", lambda on: gate.check(on, "task.updated", {"id": task, "changes": {
            "interval": 2}}), lambda: []))

    def held(who):
        with pytest.raises(Held):
            gate.through(who, gate.Change("plan", longer, lambda: [change(task, interval=2)]))

    none = clock(only_the_gate, 20)
    crew.rule("close_job", ANY)
    other = clock(only_the_gate, 20)
    crew.rule("plan_change", ANY)
    took = clock(held, 3)
    print(f"no rules {none * 1000:.2f} ms, a rule on something else {other * 1000:.2f} ms, held {took:.2f} s")
    assert none < 0.005 and other < 0.005
    assert took < 1
