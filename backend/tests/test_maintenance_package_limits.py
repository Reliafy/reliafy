"""Reliafy Maintenance: a task's own limits, checked against its work package's visits. A visit that comes
too late for a task is said and accepted with a reason; one that comes far more often than it asks is a
note. No date moves for any of it. All synthetic data."""

from datetime import date, datetime, time, timezone

import pytest

from backend.maintenance import service
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore


@pytest.fixture()
def today(monkeypatch):
    class Clock:
        day = date(2026, 12, 23)

        def set(self, text):
            self.day = date.fromisoformat(text)

    clock = Clock()
    monkeypatch.setattr(service.time_zones, "today", lambda name=None: clock.day)
    monkeypatch.setattr(service.time_zones, "now", lambda: datetime.combine(clock.day, time(12), tzinfo=timezone.utc))
    return clock


@pytest.fixture()
def m(today):
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-pl", "tester")


def _same_after_rebuild(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _view(m, task_id):
    return m._task_view(m.s.node(m.org, task_id))


def _row(m, pkg, task_id):
    return next(r for r in m.package(pkg)["tasks"] if r["task_id"] == task_id)


def _pump(m, per_day=1, plan=True):
    p = m.create_position("Pump")["id"]
    meter = m.add_point(p, "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 0, on="2026-12-23")
    if plan:
        m.set_operating_plan(p, {"background": {"kind": "rate", "amount": per_day, "per": "day"}}, from_="2026-12-23")
    return p, meter


# ---- a visit too late for the task ---------------------------------------------------------

def test_oil_due_at_6_months_in_a_500_h_package_says_its_visit_comes_too_late(m, today):
    p, meter = _pump(m)
    oil = m.create_task(p, "Oil", 500, "hours", also_interval=6, also_unit="months")["id"]
    assert _view(m, oil)["next_due"] == "2027-06-23"
    pkg = m.create_package("500 h service", position_id=p, every=500, unit="hours", tasks=[oil])
    today.set("2027-08-01")
    m.record_reading(meter, 220, on="2027-08-01")

    view = _view(m, oil)
    assert view["next_due"] == "2028-05-07" and view["overdue"] is False  # the package's date, as before
    own = view["own_limit"]
    assert own["text"] == "Due 23 Jun 2027, before its next visit on 7 May 2028"
    assert (own["due"], own["next_visit"], own["next_visit_hours"], own["limit"]) == (
        "2027-06-23", "2028-05-07", 500, "6 months")
    assert own["why"] == "Its own limit is 6 months; its visits come every 500 hours, about 500 days apart."
    assert own["late"] is True and own["accepted"] is None
    row = _row(m, pkg["id"], oil)
    assert row["own_limit"] == own and (row["also_interval"], row["also_unit"]) == (6, "months")
    assert m.package_limit_alerts() == [{
        "task": {"id": oil, "name": "Oil"}, "package": {"id": pkg["id"], "name": "500 h service"},
        "text": own["text"], "due": "2027-06-23"}]


def test_creating_a_package_and_adding_a_task_both_report_it(m):
    p, _ = _pump(m)
    oil, grease = (m.create_task(p, n, 500, "hours", also_interval=6, also_unit="months")["id"] for n in ("Oil", "Grease"))
    made = m.create_package("500 h service", position_id=p, every=500, unit="hours", tasks=[oil])
    assert made["tasks"][0]["own_limit"]["text"] == "Due 23 Jun 2027, before its next visit on 6 May 2028"
    added = m.add_package_task(made["id"], grease)
    assert [r["own_limit"]["late"] for r in added["tasks"]] == [True, True]


def test_taken_out_it_is_due_on_its_own_limits_again(m):
    p, _ = _pump(m)
    oil = m.create_task(p, "Oil", 500, "hours", also_interval=6, also_unit="months")["id"]
    pkg = m.create_package("500 h service", position_id=p, every=500, unit="hours", tasks=[oil])["id"]
    m.remove_package_task(pkg, oil)
    view = _view(m, oil)
    assert view["next_due"] == "2027-06-23" and "own_limit" not in view and m.package_limit_alerts() == []


def test_accepted_with_a_reason_it_stops_asking_until_an_interval_changes(m, today):
    p, _ = _pump(m)
    oil = m.create_task(p, "Oil", 500, "hours", also_interval=6, also_unit="months")["id"]
    pkg = m.create_package("500 h service", position_id=p, every=500, unit="hours", tasks=[oil])["id"]
    due = _view(m, oil)["next_due"]

    with pytest.raises(Invalid, match="reason"):
        m.accept_task_limit(pkg, oil, "")
    m.accept_task_limit(pkg, oil, "Oil is sampled every month")
    own = _row(m, pkg, oil)["own_limit"]
    assert own["accepted"] == {"reason": "Oil is sampled every month", "on": "2026-12-23", "by": "tester"}
    assert own["text"].startswith("Due 23 Jun 2027") and m.package_limit_alerts() == []
    assert _view(m, oil)["next_due"] == due
    _same_after_rebuild(m)
    event = m.s.events(m.org, 1)[0]
    assert event["type"] == "package.task_limit_accepted" and event["payload"]["basis"]["also_interval"] == 6

    m.update_task(oil, also_interval=5)  # it was accepted at 6 months: asked again
    assert _row(m, pkg, oil)["own_limit"]["accepted"] is None and len(m.package_limit_alerts()) == 1
    m.accept_task_limit(pkg, oil, "Still sampled")
    m.update_package(pkg, every=600)
    assert _row(m, pkg, oil)["own_limit"]["accepted"] is None
    m.accept_task_limit(pkg, oil, "Still sampled")
    m.accept_task_limit(pkg, oil, accept=False)
    assert _row(m, pkg, oil)["own_limit"]["accepted"] is None
    with pytest.raises(Invalid, match="Nothing has been accepted"):
        m.accept_task_limit(pkg, oil, accept=False)
    _same_after_rebuild(m)


def test_there_must_be_something_to_accept(m):
    p, _ = _pump(m)
    ok = m.create_task(p, "Check", 500, "hours")["id"]
    other = m.create_task(p, "Other", 500, "hours")["id"]
    pkg = m.create_package("500 h service", position_id=p, every=500, unit="hours", tasks=[ok])["id"]
    with pytest.raises(Invalid, match="nothing to accept"):
        m.accept_task_limit(pkg, ok, "Fine")
    with pytest.raises(Invalid, match="isn't in 500 h service"):
        m.accept_task_limit(pkg, other, "Fine")


def test_visits_too_far_apart_are_said_even_when_the_next_one_is_in_time(m, today):
    p = m.create_position("Tank")["id"]
    t = m.create_task(p, "Inspect", 6, "months")["id"]
    pkg = m.create_package("Yearly", position_id=p, every=1, unit="years", tasks=[t])["id"]
    own = _row(m, pkg, t)["own_limit"]
    assert own["late"] is True and own["text"] == "Its own limit is 6 months, and its visits come every year"
    wo = m.raise_package_visit(pkg)["work_order"]
    m.mark_line(wo["id"], t, "done")
    m.close_work_order(wo["id"])
    assert _row(m, pkg, t)["own_limit"]["text"] == "Due 23 Jun 2027, before its next visit on 23 Dec 2027"


def test_by_its_hours_a_shorter_task_is_due_before_the_visit(m):
    p, _ = _pump(m, per_day=10)
    t = m.create_task(p, "Filter", 250, "hours")["id"]
    pkg = m.create_package("500 h service", position_id=p, every=500, unit="hours", tasks=[t])["id"]
    assert _row(m, pkg, t)["own_limit"]["text"] == "Due 17 Jan 2027, before its next visit on 11 Feb 2027"


def test_with_nothing_to_date_the_visit_it_says_so_and_waits_for_the_date(m, today):
    p, _ = _pump(m, plan=False)
    oil = m.create_task(p, "Oil", 500, "hours", also_interval=6, also_unit="months")["id"]
    pkg = m.create_package("500 h service", position_id=p, every=500, unit="hours", tasks=[oil])["id"]
    own = _row(m, pkg, oil)["own_limit"]
    assert own["late"] is False and own["text"] == (
        "Due 23 Jun 2027; its next visit is at 500 h, and no operating plan or readings say when that is")
    assert m.package_limit_alerts() == []
    with pytest.raises(Invalid, match="nothing to accept"):
        m.accept_task_limit(pkg, oil, "Fine")
    today.set("2027-07-20")
    assert _row(m, pkg, oil)["own_limit"]["text"].startswith("Due 23 Jun 2027, before its next visit at ")
    assert len(m.package_limit_alerts()) == 1


# ---- what isn't a late visit ---------------------------------------------------------------

def test_a_monthly_task_on_the_first_saturday_is_never_called_late(m, today):
    p = m.create_position("Pump")["id"]
    t = m.create_task(p, "Check", 1, "months")["id"]
    pkg = m.create_package("First Saturday", position_id=p, every=1, unit="months", weekday="saturday", nth=1,
                           tasks=[t])["id"]
    for day in ("2027-01-02", "2027-02-04", "2027-03-06", "2027-04-03", "2027-04-29", "2027-06-05"):
        today.set(day)
        assert _row(m, pkg, t)["own_limit"] is None and _row(m, pkg, t)["visited_often"] is None, day
        wo = m.raise_package_visit(pkg)["work_order"]
        m.mark_line(wo["id"], t, "done")
        m.close_work_order(wo["id"])  # on the day, or a few days early
        assert _row(m, pkg, t)["own_limit"] is None, day


def test_a_weekly_task_done_two_days_early_is_not_late_for_the_next(m, today):
    p = m.create_position("Pump")["id"]
    t = m.create_task(p, "Look round", 1, "weeks")["id"]
    pkg = m.create_package("Saturdays", position_id=p, every=1, unit="weeks", weekday="saturday", tasks=[t])["id"]
    today.set("2026-12-24")
    wo = m.raise_package_visit(pkg)["work_order"]
    assert wo["visit_on"] == "2026-12-26"
    m.mark_line(wo["id"], t, "done")
    m.close_work_order(wo["id"])
    assert _view(m, t)["limits"][0]["next_due"] == "2026-12-31"
    assert _row(m, pkg, t)["own_limit"] is None


def test_a_covered_task_counts_from_the_visit_it_was_covered_on(m, today):
    p = m.create_position("Pump")["id"]
    monthly, quarterly = m.create_task(p, "Monthly", 1, "months")["id"], m.create_task(p, "Quarterly", 3, "months")["id"]
    pkg = m.create_package("Round", position_id=p, every=1, unit="months", day=1, tasks=[
        monthly, {"task_id": quarterly, "visit_rule": "nth", "every_nth": 3, "suppresses": [monthly]}])["id"]
    today.set("2027-01-01")
    wo = m.raise_package_visit(pkg)["work_order"]
    assert [x["task_id"] for x in wo["lines"]] == [quarterly]
    assert _row(m, pkg, monthly)["own_limit"] is None
    m.mark_line(wo["id"], quarterly, "done")
    m.close_work_order(wo["id"])
    for day in ("2027-01-02", "2027-01-31"):
        today.set(day)
        assert _row(m, pkg, monthly)["own_limit"] is None


def test_a_due_date_out_of_season_or_in_a_pause_is_not_the_visits_doing(m, today):
    today.set("2027-03-15")
    p = m.create_position("Pool pump")["id"]
    t = m.create_task(p, "Check", 1, "months")["id"]
    pkg = m.create_package("Summer round", position_id=p, every=1, unit="months", day=15, tasks=[t],
                           season={"months": [10, 11, 12, 1, 2, 3]})["id"]
    wo = m.raise_package_visit(pkg)["work_order"]
    m.mark_line(wo["id"], t, "done")
    m.close_work_order(wo["id"])
    assert _view(m, t)["next_due"] == "2027-10-15" and _row(m, pkg, t)["own_limit"] is None
    today.set("2027-10-20")
    m.pause_package(pkg, "Pool closed", until="2028-01-10")
    today.set("2028-01-10")
    assert _row(m, pkg, t)["own_limit"] is None


def test_out_of_service_it_says_nothing(m):
    p, _ = _pump(m)
    oil = m.create_task(p, "Oil", 500, "hours", also_interval=6, also_unit="months")["id"]
    pkg = m.create_package("500 h service", position_id=p, every=500, unit="hours", tasks=[oil])["id"]
    m.take_out_of_service(p, "Being rebuilt")
    assert _row(m, pkg, oil)["own_limit"] is None and m.package_limit_alerts() == []


# ---- visited far more often than it asks ---------------------------------------------------

def test_a_1000_h_task_visited_every_500_h_offers_every_2nd_visit(m):
    p, _ = _pump(m, per_day=10)
    t = m.create_task(p, "Change the seal oil", 1000, "hours")["id"]
    pkg = m.create_package("500 h service", position_id=p, every=500, unit="hours", tasks=[t])["id"]
    note = _row(m, pkg, t)["visited_often"]
    assert note == {"text": "It's due every 1,000 hours, and visited every 500 hours", "every_nth": 2,
                    "offer": "every 2nd visit", "setting": {"task_id": t, "visit_rule": "nth", "every_nth": 2}}
    assert _view(m, t)["visited_often"] == note and m.package_limit_alerts() == []
    m.update_package(pkg, tasks=[note["setting"]])
    row = _row(m, pkg, t)
    assert (row["visit_rule"], row["every_nth"]) == ("nth", 2)
    assert row["visited_often"] is None and row["own_limit"] is None
    assert [v["hours"] for v in m.package(pkg)["next_visits"] if t in v["task_ids"]][:2] == [1000, 2000]


@pytest.mark.parametrize("own, offer", [((1, "months"), 4), ((3, "months"), 13), ((1, "years"), 52), ((10, "days"), None),
                                        ((1, "weeks"), None)])
def test_on_a_weekly_package(m, own, offer):
    p = m.create_position("Pump")["id"]
    t = m.create_task(p, "Check", *own)["id"]
    pkg = m.create_package("Weekly", position_id=p, every=1, unit="weeks", tasks=[t])["id"]
    note = _row(m, pkg, t)["visited_often"]
    assert (note and note["every_nth"]) == offer


def test_the_offer_keeps_every_limit_the_visit_rule_and_what_it_covers(m):
    p, _ = _pump(m, per_day=10)
    small = m.create_task(p, "Look", 50, "hours")["id"]
    big = m.create_task(p, "Overhaul", 1000, "hours", also_interval=30, also_unit="days")["id"]
    pkg = m.create_package("50 h service", position_id=p, every=50, unit="hours", tasks=[
        small, {"task_id": big, "visit_rule": "nth", "every_nth": 2, "suppresses": [small]}])["id"]
    # 1,000 h is 100 days at 10 h a day; its 30 days comes first: every 6th visit of 5 days, not every 20th.
    assert _row(m, pkg, big)["visited_often"]["setting"] == {
        "task_id": big, "visit_rule": "nth", "every_nth": 6, "suppresses": [small]}


# ---- nothing moves -------------------------------------------------------------------------

def test_no_due_date_or_visit_moves(m, today):
    """The dates of a mixed workspace, worked out from the package's visits alone: the checks add words."""
    p, meter = _pump(m, per_day=12)
    tasks = [m.create_task(p, "Oil", 500, "hours", also_interval=1, also_unit="months")["id"],
             m.create_task(p, "Filter", 1000, "hours")["id"], m.create_task(p, "Belt", 250, "hours")["id"]]
    hours = m.create_package("500 h", position_id=p, every=500, unit="hours", tasks=tasks)["id"]
    cal = [m.create_task(p, "Look", 1, "weeks")["id"], m.create_task(p, "Yearly look", 1, "years")["id"]]
    monthly = m.create_package("Monthly", position_id=p, every=1, unit="months", day=15, tasks=cal)["id"]
    assert [_view(m, t)["next_due"] for t in tasks] == ["2027-02-02"] * 3
    assert [_view(m, t)["next_due"] for t in cal] == ["2027-01-15"] * 2
    assert [v["on"] for v in m.package(hours)["next_visits"]][:3] == ["2027-02-02", "2027-03-16", "2027-04-27"]
    assert [v["on"] for v in m.package(monthly)["next_visits"]][:3] == ["2027-01-15", "2027-02-15", "2027-03-15"]
    for t in tasks + cal:
        own = _view(m, t)["own_limit"]
        if own and own["late"]:
            m.accept_task_limit(m._package_index()[t]["package"]["id"], t, "Known")
    assert [_view(m, t)["next_due"] for t in tasks + cal] == ["2027-02-02"] * 3 + ["2027-01-15"] * 2
    _same_after_rebuild(m)
