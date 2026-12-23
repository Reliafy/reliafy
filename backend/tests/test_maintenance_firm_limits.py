"""Reliafy Maintenance: a task's own limit with no room to spare (backend/maintenance/firm_limits.py): one set by
law, or on a task that prevents a failure with a safety or environmental consequence. All synthetic data."""

from datetime import date, datetime, time, timezone

import pytest

from backend.maintenance import service
from backend.maintenance.firm_limits import last_day, shortest_days
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore

LAW = {"source": "statutory"}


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
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-fl", "tester")


def _row(m, pkg, task_id):
    return next(r for r in m.package(pkg)["tasks"] if r["task_id"] == task_id)


def _done(m, pkg):
    """Its visit raised and done."""
    wo = m.raise_package_visit(pkg)["work_order"]
    for line in wo["lines"]:
        m.mark_line(wo["id"], line["task_id"], "done")
    m.close_work_order(wo["id"])


def _pump(m, per_day=1.0):
    p = m.create_position("Pump")["id"]
    meter = m.add_point(p, "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 0, on="2026-12-23")
    m.set_operating_plan(p, {"background": {"kind": "rate", "amount": per_day, "per": "day"}}, from_="2026-12-23")
    return p, meter


def _mode(m, p, text, consequence, hidden=None):
    """A failure mode with its consequence, hidden or not."""
    fid = m.add_failure_mode(p, text)["id"]
    m.decide_failure_mode(fid, consequence=consequence, **({} if hidden is None else {"hidden": hidden}))
    return fid


def _half_yearly(m, done, modes=(), **task):
    """A 6-monthly package visiting on 10 June, with a task last done on ``done`` that prevents ``modes``
    [(consequence, hidden)]."""
    p = m.create_position("Vessel")["id"]
    if modes:
        task["failure_mode_ids"] = [_mode(m, p, f"Mode {i}", *x) for i, x in enumerate(modes)]
    t = m.create_task(p, "Inspect", 6, "months", last_done=done, **task)["id"]
    pkg = m.create_package("Half-yearly", position_id=p, every=6, unit="months", anchor="2027-06-10", tasks=[t])["id"]
    return p, t, pkg


# ---- a day, or any hours, past the limit ---------------------------------------------------

def test_a_day_past_a_limit_set_by_law_is_said_and_past_an_ordinary_one_is_not(m):
    _, t, pkg = _half_yearly(m, "2026-12-09")
    assert _row(m, pkg, t)["own_limit"] is None  # a day past 6 months, with 18 allowed
    _, t, pkg = _half_yearly(m, "2026-12-09", **LAW)
    own = _row(m, pkg, t)["own_limit"]
    assert own["text"] == "Due 9 Jun 2027, before its next visit on 10 Jun 2027"
    assert own["why"] == ("Its own limit is 6 months, set by law, regulation or a standard; its visits come every 6 "
                          "months.")
    assert own["late"] is True and len(m.package_limit_alerts()) == 1
    _, t, pkg = _half_yearly(m, "2026-12-10", **LAW)
    assert _row(m, pkg, t)["own_limit"] is None  # on the day it allows


@pytest.mark.parametrize("modes, words", [
    ([("safety", None)], "and it prevents a failure with safety consequences"),
    ([("safety", True)], "and it prevents a failure with safety consequences"),
    ([("environmental", True)], "and it prevents a failure with environmental consequences"),
    ([("operational", None), ("environmental", False), ("safety", None)],
     "and it prevents a failure with safety and environmental consequences"),
    ([("operational", None)], None), ([("non_operational", True)], None), ([("hidden", None)], None), ([], None)])
def test_so_is_one_that_prevents_a_harmful_failure_hidden_or_not(m, modes, words):
    _, t, pkg = _half_yearly(m, "2026-12-09", modes)
    own = _row(m, pkg, t)["own_limit"]
    assert (own and own["why"]) == (words and f"Its own limit is 6 months, {words}; its visits come every 6 months.")


def test_both_reasons_are_given(m):
    _, t, pkg = _half_yearly(m, "2026-12-09", [("safety", None)], **LAW)
    assert _row(m, pkg, t)["own_limit"]["why"].startswith(
        "Its own limit is 6 months, set by law, regulation or a standard, and it prevents a failure with safety "
        "consequences; ")


def test_any_hours_past_it_too_counted_from_when_it_was_done(m, today):
    p, meter = _pump(m, per_day=10)
    ids = [m.create_task(p, n, 500, "hours", **kw)["id"] for n, kw in (("Oil", {}), ("Relief valve", LAW))]
    pkg = m.create_package("500 h", position_id=p, every=500, unit="hours", tasks=ids)["id"]
    assert [_row(m, pkg, t)["own_limit"] for t in ids] == [None, None]
    today.set("2027-02-10")  # done at 490 h, for the visit at 500 h
    m.record_reading(meter, 490, on="2027-02-10")
    _done(m, pkg)
    ordinary, law = (_row(m, pkg, t)["own_limit"] for t in ids)
    assert ordinary is None
    assert (law["due_at_reading"], law["next_visit_hours"], law["late"]) == (990, 1000, True)
    assert law["why"] == ("Its own limit is 500 hours, set by law, regulation or a standard; its visits come every 500 "
                          "hours.")


def test_a_second_limit_set_by_law_is_held_to_its_shortest(m):
    # 500 h at 2.74 a day is 182 days: within 6 months on average, past the shortest (181).
    p, _ = _pump(m, per_day=2.74)
    a, b = (m.create_task(p, n, 500, "hours", also_interval=6, also_unit="months", **kw)["id"]
            for n, kw in (("Oil", {}), ("Relief valve", LAW)))
    pkg = m.create_package("500 h", position_id=p, every=500, unit="hours", tasks=[a, b])["id"]
    assert _row(m, pkg, a)["own_limit"] is None
    own = _row(m, pkg, b)["own_limit"]
    assert own["text"] == "Its own limit is 6 months, and its visits come every 500 hours, about 182 days apart"
    assert own["why"] == ("Its own limit is 6 months, set by law, regulation or a standard; its visits come every 500 "
                          "hours, about 182 days apart.")


# ---- the visits' real dates ----------------------------------------------------------------

def test_the_first_saturday_of_the_month_can_be_35_days_after_the_last(m):
    p = m.create_position("Pump")["id"]
    a, b = (m.create_task(p, n, 1, "months", **kw)["id"] for n, kw in (("Grease", {}), ("Test the alarm", LAW)))
    pkg = m.create_package("First Saturday", position_id=p, every=1, unit="months", weekday="saturday", nth=1,
                           tasks=[a, b])["id"]
    assert _row(m, pkg, a)["own_limit"] is None
    own = _row(m, pkg, b)["own_limit"]
    assert own["text"] == "Its own limit is 1 month, and its visits come every month, up to 35 days apart"
    assert own["why"] == ("Its own limit is 1 month, set by law, regulation or a standard; its visits come every month, "
                          "up to 35 days apart.")


@pytest.mark.parametrize("limit, visits, fits", [
    ((1, "months"), {"every": 1, "unit": "months", "day": 15}, True),
    ((1, "months"), {"every": 1, "unit": "months", "day": 31}, True),
    ((1, "months"), {"every": 4, "unit": "weeks"}, True),
    ((30, "days"), {"every": 1, "unit": "months", "day": 15}, False),
    ((31, "days"), {"every": 1, "unit": "months", "day": 15}, True),
    ((6, "months"), {"every": 26, "unit": "weeks"}, False),  # 182 days: 6 months can be 181
    ((1, "years"), {"every": 12, "unit": "months"}, True),
    ((1, "years"), {"every": 12, "unit": "months", "weekday": "monday", "nth": 1}, False),
    ((372, "days"), {"every": 12, "unit": "months", "weekday": "monday", "nth": 1}, True)])
def test_what_keeps_a_limit_set_by_law_and_what_does_not(m, today, limit, visits, fits):
    today.set("2027-01-01")
    p = m.create_position("Pump")["id"]
    t = m.create_task(p, "Test", *limit, **LAW)["id"]
    pkg = m.create_package("Round", position_id=p, tasks=[t], **visits)["id"]
    own = _row(m, pkg, t)["own_limit"]
    assert (own is None) is fits, own


def test_on_its_own_pattern_it_is_never_late(m, today):
    p = m.create_position("Pump")["id"]
    rule = {"kind": "yearly", "every": 1, "month": 9, "weekday": "Monday", "nth": 1}
    t = m.create_task(p, "Test", 1, "years", rule=rule, last_done="2026-09-07", **LAW)["id"]
    pkg = m.create_package("Yearly", position_id=p, every=1, unit="years", month=9, weekday="monday", nth=1,
                           tasks=[t])["id"]
    for day in ("2027-09-06", "2028-09-04", "2029-09-03", "2030-09-02", "2031-09-01"):
        assert _row(m, pkg, t)["own_limit"] is None, day
        today.set(day)
        _done(m, pkg)
    assert m.package(pkg)["next_visit"] == "2032-09-06" and _row(m, pkg, t)["own_limit"] is None


def test_how_long_a_limit_can_be():
    assert [shortest_days(n, "months") for n in (1, 2, 3, 6, 12)] == [28, 59, 89, 181, 365]
    assert (shortest_days(4, "weeks"), shortest_days(1, "years"), shortest_days(2, "years")) == (28, 365, 730)
    assert last_day("2027-02-28", 1, "months") == "2027-03-31" and last_day("2027-02-27", 1, "months") == "2027-03-27"


# ---- every Nth visit, and accepting it -----------------------------------------------------

def test_every_nth_visit_is_offered_only_inside_the_limit(m):
    p = m.create_position("Pump")["id"]
    a, b = (m.create_task(p, n, 3, "months", **kw)["id"] for n, kw in (("Grease", {}), ("Test the alarm", LAW)))
    pkg = m.create_package("Weekly", position_id=p, every=1, unit="weeks", tasks=[a, b])["id"]
    assert _row(m, pkg, a)["visited_often"]["every_nth"] == 13  # 91 days: past 3 months from 1 February
    assert _row(m, pkg, b)["visited_often"]["every_nth"] == 12


def test_and_only_if_the_first_of_those_visits_is_in_time(m, today):
    # Weekly from 30 Dec: every 4th visit is 30 Dec, 27 Jan, 24 Feb...
    p = m.create_position("Pump")["id"]
    a, b = (m.create_task(p, n, 4, "weeks", **kw)["id"] for n, kw in (("Grease", {}), ("Test the alarm", LAW)))
    pkg = m.create_package("Weekly", position_id=p, every=1, unit="weeks", anchor="2026-12-30", tasks=[a, b])["id"]
    assert [_row(m, pkg, t)["visited_often"]["every_nth"] for t in (a, b)] == [4, 4]
    today.set("2026-12-30")
    _done(m, pkg)
    today.set("2027-01-06")
    _done(m, pkg)
    # Done again on 6 Jan, 4 weeks run out on 3 Feb: every 4th visit is in time, on 27 Jan.
    assert _row(m, pkg, b)["visited_often"]["every_nth"] == 4
    today.set("2027-01-13")
    m._memo.clear()
    m.remove_package_task(pkg, b)
    c = m.create_task(p, "Test the horn", 4, "weeks", last_done="2026-12-24", **LAW)["id"]
    m.add_package_task(pkg, c)
    # Last done on 24 Dec, its 4 weeks run out on 21 Jan: every 4th visit comes on 27 Jan, every 3rd on 20 Jan.
    note = _row(m, pkg, c)["visited_often"]
    assert note["every_nth"] == 3
    m.update_package(pkg, tasks=[note["setting"]])
    assert _row(m, pkg, c)["own_limit"] is None


def test_it_is_accepted_with_a_reason_and_asked_again_when_it_becomes_law(m):
    _, t, pkg = _half_yearly(m, "2026-11-01")  # over a month past: said for any task
    m.accept_task_limit(pkg, t, "Sampled monthly")
    assert _row(m, pkg, t)["own_limit"]["accepted"]["reason"] == "Sampled monthly"
    m.update_task(t, source="statutory")
    assert _row(m, pkg, t)["own_limit"]["accepted"] is None and len(m.package_limit_alerts()) == 1
    m.accept_task_limit(pkg, t, "Agreed with the inspector")
    assert _row(m, pkg, t)["own_limit"]["accepted"]["reason"] == "Agreed with the inspector"
    assert m.package_limit_alerts() == []
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


# ---- drafts --------------------------------------------------------------------------------

def _drafts(out):
    return {d["cadence"]: [t["name"] for t in d["tasks"]] for d in out["drafts"]}


def test_a_draft_puts_it_on_visits_that_keep_its_limit(m):
    p = m.create_position("Pump")["id"]
    for name, n, unit, kw in (("Grease", 1, "months", {}), ("Look", 30, "days", {}), ("Test the alarm", 30, "days", LAW),
                              ("Test the trip", 1, "months", LAW), ("Test the horn", 32, "days", LAW)):
        m.create_task(p, name, n, unit, **kw)
    out = m.propose_packages(position_id=p)
    assert _drafts(out) == {"monthly": ["Grease", "Look", "Test the horn", "Test the trip"],
                            "every 30 days": ["Test the alarm"]}
    made = m.create_packages([d["create"] for d in out["drafts"]])["created"]
    assert [r["own_limit"] for x in made for r in m.package(x["id"])["tasks"]] == [None] * 5


def test_put_on_a_weekday_what_no_longer_fits_is_left_out(m):
    p = m.create_position("Pump")["id"]
    m.create_task(p, "Grease", 1, "months")
    m.create_task(p, "Test the trip", 1, "months", **LAW)
    m.create_task(p, "Test the alarm", 4, "weeks", **LAW)
    out = m.propose_packages(position_id=p, weekday="saturday")
    assert _drafts(out) == {"monthly": ["Grease"], "every 4 weeks": ["Test the alarm"]}
    assert {x["name"]: x["why"] for x in out["left_out"]} == {
        "Test the trip": "its visits would be too far apart: its own limit is 1 month, set by law, regulation or a "
                         "standard; its visits come every month, up to 35 days apart"}


def test_by_operating_hours_a_second_limit_set_by_law_is_kept(m):
    p, _ = _pump(m, per_day=2.74)
    m.create_task(p, "Oil", 500, "hours", also_interval=6, also_unit="months")
    m.create_task(p, "Relief valve", 500, "hours", also_interval=6, also_unit="months", **LAW)
    out = m.propose_packages(position_id=p)
    assert [[t["name"] for t in d["tasks"]] for d in out["drafts"]] == [["Oil"]]
    assert "set by law" in out["left_out"][0]["why"] and out["left_out"][0]["name"] == "Relief valve"
