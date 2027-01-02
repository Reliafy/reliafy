"""What a change to a task touches, worked out on a copy before it's made: its package, open work orders,
other failure modes and the year's work; and the follow-up that puts them right."""

import pytest

from backend.maintenance import task_impact
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance, NotFound
from backend.maintenance.store import GraphStore

ORG = "user-a"
TODAY = "2026-12-23"
SEPTEMBER = {"kind": "yearly", "every": 1, "month": 9, "weekday": "Monday", "nth": 1}


def _maintenance():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester", as_of=TODAY, limited=False)


@pytest.fixture()
def x():
    """A compressor at 1,950 h: its oil and filter are changed together at every 500 h service. The oil
    change comes from an RCM decision (bearings wear) and is done for a second failure mode too."""
    m = _maintenance()
    pos = m.create_position("Air compressor 1")["id"]
    meter = m.add_point(pos, "Run hours", "counter", "hours")["id"]
    m.record_reading(meter, 0, on="2026-06-06")
    m.record_reading(meter, 1950, on="2026-12-18")  # 10 h a day
    wear = m.add_failure_mode(pos, "Bearings wear")["id"]
    breaks = m.add_failure_mode(pos, "Oil breaks down")["id"]
    m.decide_failure_mode(wear, "operational", {"outcome": "fixed_interval", "task": "Change the oil", "interval": 500,
                                                "interval_unit": "hours"})
    oil = m._mode_tasks(wear)[0]["id"]
    m.link_task(oil, breaks)
    m.set_task_cost(oil, 180)
    m.set_task_resources(oil, {"labour": [{"trade": "Fitter", "people": 1, "hours": 2}]})
    air = m.create_task(pos, "Change the air filter", 500, "hours")["id"]
    m.set_task_cost(air, 60)
    pkg = m.create_package("500 hour service", position_id=pos, every=500, unit="hours", anchor_reading=0,
                           tasks=[oil, air])["id"]
    return {"m": m, "pos": pos, "wear": wear, "breaks": breaks, "oil": oil, "air": air, "pkg": pkg}


def _rebuilds_the_same(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _one(out):
    assert len(out["tasks"]) == 1
    return out["tasks"][0]


def _only(rows):
    assert len(rows) == 1
    return rows[0]


def _count(m):
    return len(m.s.events(ORG, 5000))


def _on(m, wo):
    return {t["id"] for t in m.s.out(ORG, wo, "FOR")}


THOUSAND = {"interval": 1000, "unit": "hours"}


# ---- the package --------------------------------------------------------------------------------

def test_oil_made_1000_h_in_a_500_h_package_says_so_and_offers_every_2nd_visit(x):
    m = x["m"]
    n, before = _count(m), m.s.snapshot()
    row = _one(m.task_impact(x["oil"], THOUSAND))
    assert row["before"]["how_often"] == "every 500 hours" and row["after"]["how_often"] == "every 1,000 hours"
    assert row["fit"]["kind"] == "more_often" and row["fit"]["times"] == 2
    assert row["fit"]["text"] == ("It's wanted every 1,000 hours, but “500 hour service” visits it every 500 hours: more "
                                  "often than it needs.")
    first = row["fixes"][0]
    assert (first["do"], first["every_nth"], first["text"], first["gives"]) == (
        "every_nth", 2, "Do it on every 2nd visit", "every 1,000 hours")
    assert [f["do"] for f in row["fixes"]] == ["every_nth", "own"]
    # The visits go on every 500 h, so it's still done as often: said, not hidden by the new interval.
    assert row["before"]["times"] == row["after"]["times"]
    assert [x_["text"] for x_ in row["modes"]] == ["Bearings wear", "Oil breaks down"]
    assert _count(m) == n and m.s.snapshot() == before  # a read


def test_with_the_fix_the_year_is_half_the_oil_changes(x):
    m = x["m"]
    out = m.task_impact(x["oil"], {**THOUSAND, "package": {"do": "every_nth", "every_nth": 2}})
    row = _one(out)
    assert row["fit"] is None and row["fixes"] == []
    assert row["after"]["package"]["visits"] == "every 2nd visit"
    # 10 h a day from 1,950 h: the 500 h visits to 22 December 2027 are 2,000 to 5,500 h, 8 of them;
    # every 2nd is 4.
    assert (row["before"]["times"], row["after"]["times"]) == (8, 4)
    a, b = out["totals"]["before"], out["totals"]["after"]
    assert (a["times"], b["times"]) == (16, 12)
    assert (a["hours"], b["hours"]) == (16, 8)  # 2 h an oil change
    assert (a["cost"], b["cost"]) == (8 * 180 + 8 * 60, 4 * 180 + 8 * 60)
    assert out["counts"] == {"tasks": 1, "same_visits": 1}


def test_another_package_that_visits_it_as_often_as_wanted_is_offered(x):
    m = x["m"]
    m.create_package("1,000 hour service", position_id=x["pos"], every=1000, unit="hours", anchor_reading=0)
    m.create_package("750 hour check", position_id=x["pos"], every=750, unit="hours", anchor_reading=0)
    m.create_package("Yearly", position_id=x["pos"], every=1, unit="years")
    other = m.create_position("Air compressor 2")["id"]
    m.add_point(other, "Run hours", "counter", "hours")
    m.create_package("Its 1,000 hour service", position_id=other, every=1000, unit="hours")
    m.create_package("50 hour check", position_id=x["pos"], every=50, unit="hours", anchor_reading=0)  # every 20th visit
    moves = [f for f in _one(m.task_impact(x["oil"], THOUSAND))["fixes"] if f["do"] == "move"]
    assert [f["text"] for f in moves] == ["Move it to “1,000 hour service”"]


def test_a_package_on_the_machine_beside_it_isn_t_offered(x):
    m = x["m"]
    house = m.create_position("Compressor house")["id"]
    m.update_position(x["pos"], parent_id=house)
    beside = m.create_position("Standby generator", parent_id=house)["id"]
    m.add_point(beside, "Run hours", "counter", "hours")
    m.create_package("Generator service", position_id=beside, every=1000, unit="hours", anchor_reading=0)
    m.add_point(house, "Fan hours", "counter", "hours")
    m.create_package("House service", position_id=house, every=1000, unit="hours", anchor_reading=0)
    moves = [f for f in _one(m.task_impact(x["oil"], THOUSAND))["fixes"] if f["do"] == "move"]
    assert [f["text"] for f in moves] == ["Move it to “House service”"]


def test_out_of_its_package_a_task_past_its_date_says_so(x):
    own = _one(x["m"].task_impact(x["oil"], {"interval": 250}))["fixes"][-1]
    assert own["do"] == "own" and own["overdue"] is (own["next_due"] < x["m"].today())


@pytest.mark.parametrize("change, kind, says", [
    ({"interval": 250}, "less_often", "visits it only every 500 hours"),
    ({"interval": 750}, "more_often", "more often than it needs"),
    ({"interval": 6, "unit": "months"}, "unit", "visits by operating hours"),
    ({"also_interval": 6, "also_unit": "months"}, "second_limit", r"Its second limit (every 6 months)"),
])
def test_what_a_package_can_t_follow_is_said(x, change, kind, says):
    row = _one(x["m"].task_impact(x["oil"], change))
    assert row["fit"]["kind"] == kind and says in row["fit"]["text"]
    assert [f["do"] for f in row["fixes"]] == ["own"]


def test_a_pattern_in_a_calendar_package(x):
    m = x["m"]
    belt = m.create_task(x["pos"], "Check the belt", 12, "months")["id"]
    m.create_package("Yearly service", position_id=x["pos"], every=1, unit="years", tasks=[belt])
    row = _one(m.task_impact(belt, {"rule": SEPTEMBER}))
    assert row["fit"]["kind"] == "pattern"
    assert row["fit"]["text"].startswith("It's wanted the first Monday of September, every year, but “Yearly service” sets")
    # On its own it keeps the pattern: 6 September 2027.
    assert row["fixes"][-1] == {"do": "own", "overdue": False, "text": "Take it out of the package",
                                "gives": "the first Monday of September, every year", "next_due": "2027-09-06"}
    # The same interval said another way suits the package as it did.
    m.update_task(belt, interval=1, unit="years")
    assert _one(m.task_impact(belt, {"interval": 52, "unit": "weeks"}))["fit"] is None


def test_a_visit_rule_too_far_apart_goes_back_to_every_visit(x):
    m = x["m"]
    m.update_task(x["oil"], **THOUSAND)
    m.settle_task(x["oil"], package={"do": "every_nth", "every_nth": 2})
    row = _one(m.task_impact(x["oil"], {"interval": 500}))
    assert row["fit"]["kind"] == "less_often"
    assert row["fixes"][0]["text"] == "Do it on every visit" and row["fixes"][0]["every_nth"] == 1
    m.update_task(x["oil"], interval=500)
    assert row["fixes"][0]["suggested"]  # it's in a package that can: every visit is every 500 h
    m.settle_task(x["oil"], package=row["fixes"][0])  # as it came back
    assert m._package_index()[x["oil"]]["member"]["visit_rule"] == "every"
    _rebuilds_the_same(m)


def _suggested(row):
    return [f["do"] for f in row["fixes"] if f.get("suggested")]


def test_visited_too_rarely_the_fix_that_gives_the_interval_wanted_is_suggested(x):
    m = x["m"]
    # Nothing else visits it every 250 h: on its own.
    assert _suggested(_one(m.task_impact(x["oil"], {"interval": 250}))) == ["own"]
    # Another package on the compressor does.
    m.create_package("250 hour check", position_id=x["pos"], every=250, unit="hours", anchor_reading=0)
    row = _one(m.task_impact(x["oil"], {"interval": 250}))
    assert _suggested(row) == ["move"] and row["fixes"][0]["text"] == "Move it to “250 hour check”"
    m.update_task(x["oil"], interval=250)
    m.settle_task(x["oil"], package=row["fixes"][0])  # as it came back
    assert m._package_index()[x["oil"]]["package"]["name"] == "250 hour check"
    _rebuilds_the_same(m)


def test_out_of_its_package_a_task_never_done_says_the_day_it_s_counted_to(x):
    # No record of an oil change: no due date is claimed, and the fix and the table name the same day.
    m = x["m"]
    m.update_package(x["pkg"], timing="from_last_visit")
    own = _one(m.task_impact(x["oil"], {"interval": 250}))["fixes"][-1]
    after = _one(m.task_impact(x["oil"], {"interval": 250, "package": {"do": "own"}}))["after"]
    assert (after["next_due"], after["next_at_reading"]) == (None, None)
    assert after["next_counted"] == own["next_due"] == "2027-01-12" and "counts_from" not in own


def test_out_of_a_package_on_the_plan_s_dates_it_goes_on_counting_from_them(x):
    m = x["m"]
    n = _count(m)
    own = _one(m.task_impact(x["oil"], {"interval": 250}))["fixes"][-1]
    assert (own["counts_from"], own["next_due"]) == ("plan", "2027-01-12")
    row = _one(m.task_impact(x["oil"], {"interval": 250, "package": own}))  # as it came back
    assert row["before"]["counts_from"] == row["after"]["counts_from"] == "The plan's dates"
    assert row["after"]["next_due"] == own["next_due"] and "next_counted" not in row["after"]
    assert _count(m) == n
    m.update_task(x["oil"], interval=250)
    m.settle_task(x["oil"], package=own)
    task = m._task_view(m._get(x["oil"], "Task"))
    assert (task["counts_from"]["value"], task["counts_from"]["choice"], task["next"]["on"]) == ("plan", True, "2027-01-12")
    _rebuilds_the_same(m)


def test_the_next_date_and_the_year_s_work_follow_what_the_next_one_counts_from():
    # Every 3 months and last done 5 days late: from the day it was done it slips; on the plan's dates it doesn't.
    m = _maintenance()
    pos = m.create_position("Pump")["id"]
    grease = m.create_task(pos, "Grease", 3, "months")["id"]
    m.set_last_done(grease, "2026-07-07")
    m.set_task_counts_from(grease, "plan")
    m.set_last_done(grease, "2026-10-12")
    m.set_task_cost(grease, 100)
    n = _count(m)
    row = _one(m.task_impact(grease, {"interval": 6, "unit": "months"}))
    assert (row["before"]["next_due"], row["before"]["times"]) == ("2027-01-07", 4)
    done = _one(m.task_impact(grease, {"interval": 6, "unit": "months", "counts_from": "done"}))
    assert (done["before"]["counts_from"], done["after"]["counts_from"]) == ("The plan's dates", "The day it was done")
    assert done["after"]["next_due"] == "2027-04-12" and row["after"]["next_due"] == "2027-01-07"
    assert _count(m) == n
    # Back to the plan's dates with a new interval, in one change: they go on from the date it has then.
    m.set_task_counts_from(grease, "done")
    back = m.task_impact(grease, {"interval": 6, "unit": "months", "counts_from": "plan"})
    m.update_task(grease, interval=6, unit="months")
    m.set_task_counts_from(grease, "plan")
    assert m._task_view(m._get(grease, "Task"))["next"]["on"] == _one(back)["after"]["next_due"]
    assert back["totals"]["after"]["cost"] == 100 * _one(back)["after"]["times"]
    _rebuilds_the_same(m)


def test_every_visit_that_isn_t_the_interval_wanted_is_offered_not_suggested(x):
    m = x["m"]
    m.update_task(x["oil"], **THOUSAND)
    m.settle_task(x["oil"], package={"do": "every_nth", "every_nth": 2})
    row = _one(m.task_impact(x["oil"], {"interval": 750}))  # every visit would be every 500 h
    assert [(f["do"], f["gives"]) for f in row["fixes"]] == [("every_nth", "every 500 hours"), ("own", "every 750 hours")]
    assert _suggested(row) == ["own"]


def test_visited_more_often_than_needed_only_every_nth_visit_is_suggested(x):
    m = x["m"]
    assert _suggested(_one(m.task_impact(x["oil"], THOUSAND))) == ["every_nth"]
    m.create_package("750 hour check", position_id=x["pos"], every=750, unit="hours", anchor_reading=0)
    row = _one(m.task_impact(x["oil"], {"interval": 750}))
    assert [f["do"] for f in row["fixes"]] == ["move", "own"] and _suggested(row) == []


def test_a_change_nothing_asked_about_says_how_its_package_visits_it(x):
    """Over the API and MCP the change is made, and the answer says the package didn't follow it."""
    m = x["m"]
    task = m.update_task(x["oil"], interval=250)
    said = m.with_package_fit(task, x["oil"])
    assert {k: v for k, v in said.items() if k != "package_fit"} == task
    row = _only(said["package_fit"])
    assert row["task"] == {"id": x["oil"], "name": "Change the oil"} and row["kind"] == "less_often"
    assert row["text"] == ("It's wanted every 250 hours, but “500 hour service” visits it only every 500 hours: less "
                           "often than it needs.")
    assert row["package"]["visited"] == "every 500 hours" and _suggested(row) == ["own"]
    assert m._package_index()[x["oil"]]["package"]["id"] == x["pkg"]  # still where it was
    m.settle_task(x["oil"], package=row["fixes"][0])
    assert m.with_package_fit(task, x["oil"], x["air"]) is task  # nothing to say


def test_an_accepted_proposal_says_so_too(x):
    m = x["m"]
    pid = "pr1"
    m._emit("proposal.made", {"id": pid, "task_id": x["oil"], "kind": "interval", "current": {"interval": 500, "unit": "hours"},
                              "proposed": {"interval": 250, "unit": "hours"}, "reason": "Lowest cost", "on": TODAY,
                              "class_name": "Compressor"})
    out = m.decide_proposal(pid, accept=True)
    assert out["status"] == "accepted" and _only(out["package_fit"])["kind"] == "less_often"


# ---- open work orders ----------------------------------------------------------------------------

def test_a_job_not_started_offers_to_lose_the_line(x):
    m = x["m"]
    wo = m.raise_package_visit(x["pkg"])["work_order"]
    job = _one(m.task_impact(x["oil"], THOUSAND))["jobs"][0]
    assert (job["number"], job["started"], job["needed"], job["can_take_off"]) == (wo["number"], False, False, True)
    assert "hasn't started. The task isn't due by then: it's due" in job["text"]
    # More often than before: still wanted on it.
    assert _one(m.task_impact(x["oil"], {"interval": 400}))["jobs"][0]["needed"] is True


def test_on_every_nth_visit_the_work_order_says_whose_turn_it_is_and_the_next_date_follows(x):
    m = x["m"]
    wo = m.raise_package_visit(x["pkg"])["work_order"]
    n = wo["visit_number"]
    skip = next(k for k in (2, 3, 4) if (n - 1) % k)
    change = {"task_id": x["oil"], "interval": 500 * skip, "unit": "hours", "package": {"do": "every_nth", "every_nth": skip}}
    row = _one(m.task_impact(changes=[change]))
    job = row["jobs"][0]
    assert not job["needed"] and job["text"].endswith("visit, the task isn't on this one.")
    assert row["after"]["next_due"] == job["due"]  # its line is on it still
    off = _one(m.task_impact(changes=[{**change, "take_off": [wo["id"]]}]))
    assert off["jobs"][0]["taken_off"] and off["jobs"][0]["text"] == job["text"]
    assert off["after"]["next_due"] > job["due"] and off["after"]["times"] == row["after"]["times"] - 1


def test_run_to_failure_retires_the_task_and_its_line_comes_off(x):
    m = x["m"]
    m.unlink_task(x["oil"], x["breaks"])
    wo = m.raise_package_visit(x["pkg"])["work_order"]["id"]
    rtf = {"failure_mode_id": x["wear"], "consequence": "operational",
           "decision": {"outcome": "rtf", "rtf_basis": "uneconomic"}}
    row = _one(m.task_impact(changes=[rtf]))
    assert row["what"] == "retired" and row["after"] is None and row["fixes"] == []
    assert row["jobs"][0]["can_take_off"] and not row["jobs"][0]["needed"]
    assert "still has this task on it" in row["jobs"][0]["text"]
    with_fix = m.task_impact(changes=[rtf, {"task_id": x["oil"], "take_off": [wo]}])["tasks"][0]["jobs"][0]
    assert with_fix["taken_off"] and not with_fix["can_take_off"]
    # For real.
    m.decide_failure_mode(x["wear"], "operational", rtf["decision"])
    assert _on(m, wo) == {x["oil"], x["air"]}  # as it always was: nothing comes off without being asked
    out = m.settle_task(x["oil"], take_off=[wo], reason="Bearings run to failure now")
    assert out["taken_off"][0]["cancelled"] is False
    assert _on(m, wo) == {x["air"]}
    view = m.work_order(wo)
    assert [line["task_id"] for line in view["lines"]] == [x["air"]]
    assert [c["task_id"] for c in view["checklist"]] == [x["air"]]
    off = view["taken_off"][0]
    assert (off["task_id"], off["name"], off["reason"], off["on"], off["by"]) == (
        x["oil"], "Change the oil", "Bearings run to failure now", TODAY, "tester")
    _rebuilds_the_same(m)


def test_a_mode_that_shares_its_task_leaves_it_as_it_is(x):
    m = x["m"]
    m.raise_package_visit(x["pkg"])
    row = _one(m.task_impact(changes=[{"failure_mode_id": x["wear"], "consequence": "operational",
                                       "decision": {"outcome": "rtf", "rtf_basis": "uneconomic"}}]))
    assert row["what"] == "kept" and [y["text"] for y in row["modes"]] == ["Oil breaks down"]
    assert row["jobs"][0]["needed"] is True


@pytest.mark.parametrize("start, why", [
    (lambda m, wo: m.set_work_status(wo, "in_progress"), "it's in progress"),
    (lambda m, wo: m.set_work_status(wo, "waiting"), "it's waiting for parts or access"),
    (lambda m, wo: m.check_item(wo, 1, True), "1 line is ticked"),
    (lambda m, wo: m.log_labour(wo, hours=1), "labour is recorded on it"),
])
def test_a_started_job_is_left_alone_and_says_why(x, start, why):
    m = x["m"]
    wo = m.raise_package_visit(x["pkg"])["work_order"]["id"]
    start(m, wo)
    job = _one(m.task_impact(x["oil"], THOUSAND))["jobs"][0]
    assert job["started"] and job["why"] == why and not job["can_take_off"]
    assert f"has started: {why}. The task stays on it." in job["text"]
    n = _count(m)
    with pytest.raises(Invalid, match=r"has started \(.*so Change the oil stays on it"):
        m.settle_task(x["oil"], package={"do": "own"}, take_off=[wo])
    assert _count(m) == n and x["oil"] in m._package_index()  # all of it, or none


def test_planned_for_a_day_isn_t_started(x):
    m = x["m"]
    wo = m.raise_package_visit(x["pkg"])["work_order"]["id"]
    m.set_work_status(wo, "planned")
    assert _one(m.task_impact(x["oil"], THOUSAND))["jobs"][0]["can_take_off"]


def test_the_only_line_cancels_the_work_order(x):
    m = x["m"]
    guard = m.create_task(x["pos"], "Check the belt guard", 1, "months", start=TODAY)["id"]
    wo = next(w for w in m.generate()["work_orders"] if guard in _on(m, w["id"]))
    assert _on(m, wo["id"]) == {guard}
    n_off = _one(m.task_impact(guard, {"retire": True, "take_off": [wo["id"]]}))["jobs"][0]
    assert n_off["alone"] and n_off["taken_off"]
    out = m.settle_task(guard, take_off=[wo["id"]], reason="Now part of the overhaul")
    assert out["taken_off"][0]["cancelled"] is True
    view = m.work_order(wo["id"])
    assert view["status"] == "cancelled" and view["cancel_reason"] == "Now part of the overhaul"
    _rebuilds_the_same(m)


def test_a_line_taken_off_isn_t_owed_and_the_visit_closes_without_it(x):
    m = x["m"]
    wo = m.raise_package_visit(x["pkg"])["work_order"]["id"]
    m.update_task(x["oil"], **THOUSAND)
    m.settle_task(x["oil"], package={"do": "every_nth", "every_nth": 2}, take_off=[wo])
    assert not m._get(x["oil"], "Task").get("owed_from")
    m.check_item(wo, 0, True)
    m.close_work_order(wo)
    assert m._get(x["oil"], "Task").get("last_done") is None and m._get(x["air"], "Task")["last_done"] == TODAY
    assert not m._task_view(m._get(x["oil"], "Task"))["overdue"]
    _rebuilds_the_same(m)


# ---- decisions, proposals, lists -----------------------------------------------------------------

def test_a_decision_and_its_new_interval(x):
    m = x["m"]
    change = {"failure_mode_id": x["wear"], "consequence": "operational", "decision": {
        "outcome": "fixed_interval", "task": "Change the oil", "interval": 1000, "interval_unit": "hours"}}
    # A refusal is the real one: a task done for two failure modes is changed on the task.
    with pytest.raises(Invalid, match="also serves 1 other failure mode"):
        m.task_impact(changes=[change])
    m.unlink_task(x["oil"], x["breaks"])
    row = _one(m.task_impact(changes=[change]))
    assert row["after"]["how_often"] == "every 1,000 hours" and row["fit"]["kind"] == "more_often"
    assert row["modes"] == []  # the failure mode being decided isn't an "other" one


def test_a_new_task_from_a_decision(x):
    m = x["m"]
    seal = m.add_failure_mode(x["pos"], "Seal leaks")["id"]
    row = _one(m.task_impact(changes=[{"failure_mode_id": seal, "consequence": "operational", "decision": {
        "outcome": "fixed_interval", "task": "Replace the seal", "rule": SEPTEMBER}}]))
    assert row["what"] == "new" and row["before"] is None and row["after"]["next_due"] == "2027-09-06"
    assert row["after"]["times"] == 1 and m._mode_tasks(seal) == []


def test_a_list_is_made_in_order(x):
    m = x["m"]
    out = m.task_impact(changes=[{"task_id": x["oil"], **THOUSAND}, {"task_id": x["air"], "retire": True}])
    assert [(r["task"]["name"], r["what"]) for r in out["tasks"]] == [
        ("Change the air filter", "retired"), ("Change the oil", "changed")]


def test_any_function_can_be_compared(x):
    m = x["m"]
    out = task_impact.compare(m, lambda c: c.update_package(x["pkg"], every=1000) and None)
    # Both tasks are visited half as often as they're wanted.
    assert [r["fit"]["kind"] for r in out["tasks"]] == ["less_often", "less_often"]
    assert m.package(x["pkg"])["cadence"]["every"] == 500


# ---- refusals ------------------------------------------------------------------------------------

def test_refusals(x):
    m = x["m"]
    with pytest.raises(Invalid, match="doesn't take every"):
        m.task_impact(x["oil"], {"every": 1000})
    with pytest.raises(Invalid, match="Say what changes"):
        m.task_impact()
    with pytest.raises(Invalid, match="months is a whole number"):
        m.task_impact(x["oil"], THOUSAND, months=0)
    with pytest.raises(NotFound):
        m.task_impact("nope", THOUSAND)
    with pytest.raises(Invalid):  # as the real change would be refused
        m.task_impact(x["oil"], {"interval": -1})
    with pytest.raises(Invalid, match="Say what to do"):
        m.settle_task(x["oil"])
    with pytest.raises(Invalid, match="package is"):
        m.settle_task(x["oil"], package={"do": "pause"})
    with pytest.raises(Invalid, match="needs the package_id"):
        m.settle_task(x["oil"], package={"do": "move"})
    alone = m.create_task(x["pos"], "Listen for knocking", 1, "weeks")["id"]
    with pytest.raises(Invalid, match="on its own already"):
        m.settle_task(alone, package={"do": "own"})
    wo = m.raise_package_visit(x["pkg"])["work_order"]["id"]
    with pytest.raises(Invalid, match="isn't on work order"):
        m.settle_task(alone, take_off=[wo])


def test_work_orders_off(x, monkeypatch):
    m = x["m"]
    m.raise_package_visit(x["pkg"])
    monkeypatch.setattr("backend.config.WORK_MANAGEMENT", False)
    assert _one(m.task_impact(x["oil"], THOUSAND))["jobs"] == []
