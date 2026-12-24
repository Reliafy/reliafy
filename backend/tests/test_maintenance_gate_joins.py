"""Approval rules on the changes that came with visits, restarts, failure reports and packages: a line taken
off a visit, a close that restarts other work, an owed visit put off, a report's change to the plan, a draft
that finds visits moved. Each is held, sent, and made once as it was asked for; what the plan says already
isn't held. Invented plant and people."""

import pytest

from backend.maintenance import service
from backend.maintenance.approvals.gate import Held
from backend.maintenance.core.errors import Changed, Invalid
from backend.tests.approvals_support import Crew, Drafts, change, on_the_app, sent

M, API = "/api/maintenance", "/api/v1/maintenance"
ANY = [(["eli", "fay"], "any")]


@pytest.fixture()
def crew(monkeypatch):
    return Crew(monkeypatch, ("Alex", "Bea", "Dana", "Eli", "Fay"), today="2027-01-08")


@pytest.fixture()
def service_pack(crew):
    """A pump's monthly service, whose visit on 10 Jan 2027 has its job: grease (required by law), check."""
    m = crew.acting("alex")
    pump = m.create_position("Feed pump")["id"]
    grease = m.create_task(pump, "Grease the bearings", 1, "months")["id"]
    check = m.create_task(pump, "Check the belt", 1, "months")["id"]
    pkg = m.create_package("Monthly service", position_id=pump, every=1, unit="months", anchor="2027-01-10",
                           tasks=[grease, check])["id"]
    job = m.raise_package_visit(pkg)["work_order"]["id"]
    return {"pump": pump, "grease": grease, "check": check, "pkg": pkg, "job": job}


def _on(m, job) -> set:
    return {t["name"] for t in m.s.out(m.org, job, "FOR")}


def _count(crew) -> int:
    return len(crew.store.log.since(0))


# ---- a line taken off a visit -----------------------------------------------------------------------

def test_a_line_taken_off_a_visit_its_still_due_on_is_a_skip_and_asks_as_one(crew, service_pack):
    x = service_pack
    crew.rule("skip_visit", ANY)

    def off():
        return crew.on("alex").settle_task(x["grease"], take_off=[x["job"]], reason="Greased last week")

    before = _count(crew)
    with pytest.raises(Held) as held:
        off()
    assert _count(crew) == before and held.value.answer["kind"] == "skip_visit"
    assert held.value.answer["says"] == [
        "“Grease the bearings”: the visit due 10 Jan 2027 isn't held for it; the next is 10 Feb 2027"]
    r = sent(off, reason="")
    assert (r["subject"]["name"], r["reason"]) == ("Grease the bearings", "Greased last week")
    assert _on(crew.on("alex"), x["job"]) == {"Grease the bearings", "Check the belt"}
    crew.day = "2027-01-09"
    assert crew.on("eli").answer_approval(r["id"], "approve")["done"] is True
    assert _on(crew.on("alex"), x["job"]) == {"Check the belt"}
    assert crew.task(x["grease"])["next_due"] == "2027-02-10"
    crew.same_after_rebuild()


def test_a_line_the_plan_no_longer_has_on_that_visit_just_comes_off(crew, service_pack):
    """Out of its package, the task is due by its own dates: nothing is skipped, so nobody is asked. The only task
    on a job is the same: its job is cancelled, and it stays due."""
    x = service_pack
    crew.rule("skip_visit", ANY)
    alex = crew.on("alex")
    alone = alex.create_task(x["pump"], "Check the guard", 1, "months", start="2027-01-09")["id"]
    own = alex.open_work_order(None, None, "preventive", alone)["id"]
    [row] = [t["jobs"][0] for t in alex.task_impact(x["grease"], {"package": {"do": "own"}})["tasks"]]
    assert row["skips"] is None
    out = alex.settle_task(x["grease"], package={"do": "own"}, take_off=[x["job"]])
    assert out["taken_off"][0]["skips"] is None and _on(alex, x["job"]) == {"Check the belt"}
    crew.on("alex").settle_task(alone, take_off=[own])
    assert alex.work_order(own)["status"] == "cancelled" and crew.task(alone)["next_due"] == "2027-01-09"
    crew.same_after_rebuild()


def test_its_visit_skipped_the_law_is_asked_about_as_for_any_skip(crew, service_pack):
    x = service_pack
    alex = crew.on("alex")
    alex.update_task(x["grease"], source="statutory", reference="AS 1851")
    [row] = [t["jobs"][0] for t in alex.task_impact(x["grease"], {"interval": 2, "unit": "months"})["tasks"]]
    assert (row["skips"], row["by_law"]) == ("2027-01-10", True)
    before = _count(crew)
    with pytest.raises(Invalid, match=r"requires this: Grease the bearings \(AS 1851\).*may be skipped"):
        alex.settle_task(x["grease"], take_off=[x["job"]])
    assert _count(crew) == before
    # With no rule, saying so is enough; with one, what was said goes with it.
    crew.rule("skip_visit", ANY)
    r = sent(lambda: crew.on("alex").settle_task(x["grease"], take_off=[x["job"]], legal_ok=True))
    assert crew.on("fay").answer_approval(r["id"], "approve")["done"] is True
    assert _on(alex, x["job"]) == {"Check the belt"}
    crew.same_after_rebuild()


def test_a_line_approved_to_come_off_a_job_that_has_started_since_says_so(crew, service_pack):
    x = service_pack
    crew.rule("skip_visit", ANY)
    r = sent(lambda: crew.on("alex").settle_task(x["grease"], take_off=[x["job"]]))
    crew.on("bea").set_work_status(x["job"], "in_progress")
    r = crew.on("eli").answer_approval(r["id"], "approve")
    assert r["done"] is False and "has started (it's in progress)" in r["why_not_done"]
    assert _on(crew.on("alex"), x["job"]) == {"Grease the bearings", "Check the belt"}


def test_a_restart_that_takes_a_line_off_a_visit_isnt_a_skip(crew, service_pack):
    """The job that restarts a task did what the visit was for: closing it, and dropping the line, is the plan's own."""
    x = service_pack
    alex = crew.on("alex")
    overhaul = alex.create_task(x["pump"], "Overhaul the pump", 5, "years", start="2027-01-08")["id"]
    alex.set_restart_links(overhaul, [{"kind": "task", "id": x["grease"]}])
    job = alex.open_work_order(None, None, "preventive", overhaul)["id"]
    crew.rule(["skip_visit", "plan_change"], ANY)
    alex.close_work_order(job, restarts={"cancel": [{"work_order_id": x["job"], "task_id": x["grease"]}]})
    assert _on(alex, x["job"]) == {"Check the belt"}
    crew.same_after_rebuild()


# ---- the app: closing, owed visits, reports, drafts -----------------------------------------------------

@pytest.fixture()
def web(monkeypatch):
    yield from on_the_app(monkeypatch)


@pytest.fixture()
def clock(monkeypatch):
    from datetime import date

    def set_day(text: str) -> None:
        monkeypatch.setattr(service.time_zones, "today", lambda name=None: date.fromisoformat(text))
    set_day("2027-01-08")
    return set_day


def _held(web, method, path, body, kind="plan_change", uid="alex") -> dict:
    """A change that's held: 409, nothing written. What it says."""
    before = web.events()
    r = web.call(method, path, uid, body)
    assert r.status_code == 409, r.text
    assert web.events() == before
    held = r.json()["needs_approval"]
    assert (held["kind"], held["who"]) == (kind, "Eli or Fay")
    return held


def _send(web, method, path, body, uid="alex") -> dict:
    r = web.call(method, path, uid, body, headers={"X-Approval": "send", "X-Approval-Reason": "It%20makes%20sense"})
    assert r.status_code == 202, r.text
    return r.json()["sent_for_approval"]


def _yes(web, request, uid="eli") -> dict:
    r = web.call("POST", f"{M}/approvals/{request['id']}/answer", uid, {"answer": "approve"})
    assert r.status_code == 200, r.text
    return r.json()


def _rebuilt(web) -> None:
    before = web.store.snapshot()
    web.store.rebuild()
    assert web.store.snapshot() == before


@pytest.fixture()
def engine(web, clock):
    """An engine overhauled every 5 years on the plan's dates (due 1 Apr 2027), which restarts its 6-monthly
    inspection; an oil change it might do as well; and the overhaul's job, open."""
    m = web.m()
    engine = m.create_position("Engine")["id"]
    overhaul = m.create_task(engine, "Overhaul the engine", 5, "years", last_done="2022-04-01", counts_from="plan")["id"]
    inspect = m.create_task(engine, "Inspect the engine", 6, "months", last_done="2026-12-23")["id"]
    oil = m.create_task(engine, "Change the oil", 3, "months", last_done="2026-12-23", counts_from="plan")["id"]
    m.set_restart_links(overhaul, [{"kind": "task", "id": inspect}])
    clock("2027-04-20")
    job = m.open_work_order(None, None, "preventive", overhaul)["id"]
    return {"engine": engine, "overhaul": overhaul, "inspect": inspect, "oil": oil, "job": job}


def _due(web, task_id) -> str:
    return web.m().explain_task(task_id)["task"]["next_due"]


def test_a_close_that_only_does_what_the_plan_says_isnt_held(web, clock, engine):
    web.rule("plan_change")
    r = web.call("POST", f"{M}/work-orders/{engine['job']}/close", "alex", {"restarts": {"also_did": [engine["oil"]]}})
    assert r.status_code == 200, r.text
    assert (_due(web, engine["overhaul"]), _due(web, engine["inspect"])) == ("2032-04-01", "2027-10-20")
    assert web.m().explain_task(engine["oil"])["task"]["last_done"] == "2027-04-20"
    _rebuilt(web)


@pytest.mark.parametrize("which", ["overhaul", "oil"])
def test_a_close_with_restarts_and_what_the_next_counts_from_is_held_whole_and_made_once(web, clock, engine, which):
    """The count is changed on the job's own task, or on one it did as well: a plan change either way. What the job
    restarts waits with it, and all of it is made for the day the work was done."""
    web.rule("plan_change")
    path = f"{M}/work-orders/{engine['job']}/close"
    body = {"notes": "Done at the works", "restarts": {"also_did": [engine["oil"]]}, "count_from_done": [engine[which]]}
    name = {"overhaul": "Overhaul the engine", "oil": "Change the oil"}[which]
    held = _held(web, "POST", path, body)
    assert f"“{name}”: the next one counts from the day it was done" in held["says"]
    assert any(line.startswith("Close job #1 “Overhaul the engine”, done 20 Apr 2027") for line in held["says"])
    request = _send(web, "POST", path, body)
    assert web.m().work_order(engine["job"])["status"] == "open" and _due(web, engine["inspect"]) == "2027-06-23"
    clock("2027-05-03")
    assert _yes(web, request)["done"] is True
    job = web.m().work_order(engine["job"])
    assert (job["status"], job["closed"], job["close_notes"]) == ("closed", "2027-04-20", "Done at the works")
    assert _due(web, engine["inspect"]) == "2027-10-20"  # restarted from the day of the work
    assert _due(web, engine["overhaul"]) == ("2032-04-20" if which == "overhaul" else "2032-04-01")
    assert _due(web, engine["oil"]) == ("2027-07-20" if which == "oil" else "2027-06-23")
    issued = [e for t, p in web.events() if t == "plan_draft.issued" for e in p["events"]]
    assert [e["type"] for e in issued].count("work_order.closed") == 1
    assert [e["payload"]["id"] for e in issued if e["type"] == "task.credited"] == [engine["oil"]]
    _rebuilt(web)


def test_a_task_left_to_wait_past_its_limit_on_a_close_is_a_plan_change(web, clock):
    m = web.m()
    pump = m.create_position("Pump")["id"]
    seal = m.create_position("Seal", parent_id=pump)["id"]
    m.fit(seal, new_item={"name": "Seal S1"}, on="2025-12-23")
    swap = m.create_task(seal, "Replace the seal", 12, "months")["id"]
    m.set_task_on_replace(swap, "restart")
    check = m.create_task(pump, "Check the pump", 12, "months")["id"]
    m.create_package("Yearly visit", position_id=pump, every=12, unit="months", anchor="2027-12-23", tasks=[swap, check])
    clock("2027-11-23")
    job = m.open_work_order(seal, "Seal leaking")["id"]
    web.rule("plan_change")
    path = f"{M}/work-orders/{job}/close"
    body = {"actions": [{"kind": "replace", "new_item": {"name": "Seal S2"}, "reason": "failure"}]}
    _held(web, "POST", path, {**body, "restarts": {"choices": {swap: "wait"}}})
    request = _send(web, "POST", path, {**body, "restarts": {"choices": {swap: "wait"}}})
    assert _yes(web, request)["done"] is True
    assert _due(web, swap) == "2028-12-23"  # 13 months on, as somebody agreed
    _rebuilt(web)


def test_an_owed_visit_put_off_is_held_and_stays_owed_until_somebody_agrees(web, clock):
    m = web.m()
    pump = m.create_position("Pump")["id"]
    grease = m.create_task(pump, "Grease the bearings", 1, "months")["id"]
    pkg = m.create_package("Monthly service", position_id=pump, every=1, unit="months", anchor="2027-01-10",
                           tasks=[grease])["id"]
    clock("2027-01-20")  # it has passed, and no job was raised for it
    assert web.m().visit(pkg)["original_due"] == "2027-01-10"
    web.rule("defer_visit")
    path, body = f"{M}/visits/{pkg}/defer", {"to": "2027-01-28", "reason": "No crew"}
    held = _held(web, "POST", path, body, "defer_visit")
    assert held["says"] == ["“Monthly service”: due 28 Jan 2027, was 10 Jan 2027"]
    request = _send(web, "POST", path, body)
    assert web.m().visit(pkg)["due"] == "2027-01-10" and _yes(web, request)["done"] is True
    seen = web.m().visit(pkg)
    assert (seen["original_due"], seen["due"]) == ("2027-01-10", "2027-01-28")
    web.system().generate(30)
    [job] = web.m().s.nodes(web.org, "WorkOrder")
    assert (job["visit_on"], job["due"]) == ("2027-01-10", "2027-01-28")
    _rebuilt(web)


@pytest.fixture()
def leak(web, clock):
    """A failure report on a pump whose actions can propose a new interval for a task a law requires, and for one it doesn't."""
    m = web.m()
    pump = m.create_position("Feed pump")["id"]
    seal = m.add_failure_mode(pump, "Seal leaks")["id"]
    test = m.create_task(pump, "Test the relief valve", 12, "months", source="statutory", last_done="2026-12-01")["id"]
    grease = m.create_task(pump, "Grease the bearings", 12, "months", last_done="2026-12-01")["id"]
    report = m.file_failure_report(pump, "Seal leaked on start-up", failure_mode_id=seal)["id"]

    def propose(task, interval=6, action=None) -> str:
        r = web.call("POST", f"{M}/failure-reports/{report}/plan-changes", "alex", {
            "change": {"task_id": task, "interval": interval, "unit": "months"}, "action_id": action})
        assert r.status_code == 200, r.text
        return action or r.json()["actions"][-1]["id"]
    return {"report": report, "test": test, "grease": grease, "propose": propose,
            "make": lambda action: f"{M}/failure-reports/{report}/plan-changes/{action}/make"}


def test_a_failure_reports_change_to_a_task_a_rule_covers_is_held_and_noted_when_its_made(web, leak):
    web.rule("plan_change", when={"by_law": True})
    test, grease = leak["propose"](leak["test"]), leak["propose"](leak["grease"])  # proposing changes nothing
    r = web.call("POST", leak["make"](grease), "alex", {})  # no rule covers that task
    assert r.status_code == 200 and web.m().explain_task(leak["grease"])["task"]["interval"] == 6, r.text
    held = _held(web, "POST", leak["make"](test), {})
    assert held["says"] == ["“Test the relief valve”: every 6 months, was every 12 months",
                            "Proposed on failure report #1 “Seal leaked on start-up”"]
    request = _send(web, "POST", leak["make"](test), {})
    assert request["subject"]["name"] == "Test the relief valve"
    report = web.m().failure_report(leak["report"])
    assert [a["plan"]["state"] for a in report["actions"]] == ["proposed", "made"]
    # The report goes on being worked on meanwhile.
    assert web.call("PATCH", f"{M}/failure-reports/{leak['report']}", "alex", {"description": "Two hours down"}).status_code == 200
    assert _yes(web, request)["done"] is True
    plan = web.m().failure_report(leak["report"])["actions"][0]["plan"]
    assert (plan["state"], plan["made"]["by"]) == ("made", "Alex")
    assert web.m().explain_task(leak["test"])["task"]["interval"] == 6
    _rebuilt(web)


def test_a_failure_mode_with_tasks_that_stops_being_a_safety_one_is_asked_about(web, clock):
    """Its tasks stay as they are, but a rule on safety tasks would no longer hold them."""
    m = web.m()
    boiler = m.create_position("Boiler")["id"]
    burst, leak = (m.add_failure_mode(boiler, text)["id"] for text in ("Shell bursts", "Gauge leaks"))
    for mode in (burst, leak):
        m.decide_failure_mode(mode, consequence="safety")
    m.add_mode_task(burst, "Test the relief valve", outcome="fixed_interval", interval=12, unit="months")
    web.rule("change_legal_or_safety_task")

    def path(mode):
        return f"{M}/failure-modes/{mode}/decision"
    held = _held(web, "PUT", path(burst), {"consequence": "operational"})
    assert held["says"] == ["“Shell bursts”: consequence operational, was safety"]
    request = _send(web, "PUT", path(burst), {"consequence": "operational"})
    # With no task there is nothing the rule holds yet, and one made more serious is held all the more after.
    assert web.call("PUT", path(leak), "alex", {"consequence": "operational"}).status_code == 200
    assert web.call("PUT", path(leak), "alex", {"consequence": "environmental"}).status_code == 200
    assert _yes(web, request)["done"] is True and web.m().s.node(web.org, burst)["consequence"] == "operational"
    _rebuilt(web)


def test_an_action_that_proposes_something_else_by_then_isnt_made(web, leak):
    web.rule("plan_change")
    action = leak["propose"](leak["test"])
    request = _send(web, "POST", leak["make"](action), {})
    assert web.call("DELETE", f"{M}/failure-reports/{leak['report']}/plan-changes/{action}", "alex").status_code == 200
    leak["propose"](leak["test"], 24, action)
    said = _yes(web, request)
    assert said["done"] is False and "proposes something else now: Test the relief valve: every 24 months" in said["why_not_done"]
    assert web.m().explain_task(leak["test"])["task"]["interval"] == 12


def test_a_draft_sent_under_a_rule_is_issued_with_visits_moved_before_and_since(crew, service_pack):
    x = service_pack
    alex = crew.on("alex")
    alex.defer_visit(x["pkg"], "2027-01-14", "No crew")
    crew.rule("plan_change", ANY)
    draft = Drafts(crew).open(change(x["grease"], instructions="Two pumps of grease"),
                              {"do": "packages.update", "args": {"package_id": x["pkg"], "every": 2}})
    request = sent(lambda: crew.on("alex").issue_draft(draft))
    assert "“Monthly service”: every 2 months, was every month" in request["says"]
    # Meanwhile a visit is put off again and its job is done: work, so nobody has changed the plan.
    alex.defer_visit(x["pkg"], "2027-01-15", "Still no crew")
    crew.day = "2027-01-15"
    for task in (x["grease"], x["check"]):
        alex.mark_line(x["job"], task, "done")
    alex.close_work_order(x["job"])
    alex.skip_visit(x["pkg"], "Shut for the holidays")
    assert crew.on("alex").draft(draft)["conflicts"] == []
    assert crew.on("eli").answer_approval(request["id"], "approve")["done"] is True
    assert Drafts(crew).issued == [(draft, request["id"], "alex")]
    package = crew.store.node("team:plant", x["pkg"])
    assert (package["every"], crew.task(x["grease"])["instructions"]) == (2, "Two pumps of grease")
    assert [e["what"] for e in package["visit_changes"]] == ["deferred", "deferred", "skipped"]
    crew.same_after_rebuild()


def test_what_a_change_makes_of_a_packages_tasks_is_said_task_by_task(crew, service_pack):
    x = service_pack
    crew.rule("plan_change", ANY)

    def says(do, **args):
        draft = Drafts(crew).open({"do": do, "args": args})
        with pytest.raises(Held) as held:
            crew.on("alex").issue_draft(draft)
        return held.value.answer["says"]
    assert says("tasks.settle", task_id=x["check"], package={"do": "every_nth", "every_nth": 3}) == [
        "“Monthly service”: “Check the belt” on every 3rd visit, was every visit"]
    assert says("packages.remove_task", package_id=x["pkg"], task_id=x["check"]) == [
        "“Monthly service”: “Check the belt” taken out", "“Check the belt”: the next one counts from the plan's dates"]
    crew.system().create_task(x["pump"], "Check the guard", 1, "months", start="2027-01-10")
    guard = next(t["id"] for t in crew.store.nodes("team:plant", "Task") if t["name"] == "Check the guard")
    assert says("packages.add_task", package_id=x["pkg"], task_id=guard, visit_rule="nth", every_nth=2) == [
        "“Monthly service”: “Check the guard” put in, on every 2nd visit"]


def test_a_draft_that_changes_a_task_somebody_else_has_since_goes_back(crew, service_pack):
    x = service_pack
    crew.rule("plan_change", ANY)
    draft = Drafts(crew).open(change(x["grease"], interval=3))
    request = sent(lambda: crew.on("alex").issue_draft(draft))
    crew.system().update_task(x["grease"], interval=2)
    assert crew.on("eli").answer_approval(request["id"], "approve")["done"] is False
    assert Drafts(crew).issued == [] and crew.task(x["grease"])["interval"] == 2
    with pytest.raises((Changed, Invalid)):
        crew.on("alex").issue_draft(draft)
