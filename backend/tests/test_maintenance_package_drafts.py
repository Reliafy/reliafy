"""Reliafy Maintenance: proposing work packages that keep their tasks' own schedules: a calendar rule and a
season as they are, tasks by operating hours together on their counter, and what no package can keep left
out with the reason. All synthetic data."""

from datetime import date, datetime, time, timezone

import pytest

from backend.maintenance import service
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore

FIRST_MONDAY = {"kind": "yearly", "every": 1, "month": 9, "weekday": "Monday", "nth": 1}
LAST_FRIDAY = {"kind": "yearly", "every": 1, "month": 9, "weekday": "Friday", "nth": -1}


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
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-pd", "tester")


def _view(m, task_id):
    return m._task_view(m.s.node(m.org, task_id))


def _why(out):
    return {x["name"]: x["why"] for x in out["left_out"]}


def _make(m, out):
    return m.create_packages([{**d["create"], **({"ref": d["ref"]} if d.get("ref") else {})} for d in out["drafts"]])


def _pump(m, now=0.0, per_day=10.0):
    p = m.create_position("Pump")["id"]
    meter = m.add_point(p, "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, now, on="2026-12-23")
    m.set_operating_plan(p, {"background": {"kind": "rate", "amount": per_day, "per": "day"}}, from_="2026-12-23")
    return p, meter


# ---- a calendar rule is kept ---------------------------------------------------------------

@pytest.mark.parametrize("weekday", [None, "friday", "monday"])
def test_a_yearly_weekday_rule_is_kept_whatever_day_is_picked(m, weekday):
    p = m.create_position("Pump")["id"]
    monday = m.create_task(p, "Relief valve test", 1, "years", rule=FIRST_MONDAY)["id"]
    friday = m.create_task(p, "Alarm test", 1, "years", rule=LAST_FRIDAY)["id"]
    before = [_view(m, t)["next_due"] for t in (monday, friday)]
    assert before == ["2027-09-06", "2027-09-24"]
    out = m.propose_packages(position_id=p, weekday=weekday)
    assert {d["rule_text"] for d in out["drafts"]} == {
        "the first Monday of September, every year", "the last Friday of September, every year"}
    _make(m, out)
    assert [_view(m, t)["next_due"] for t in (monday, friday)] == before
    index = m._package_index()
    dates = [[d.isoformat() for d in m._cadence(index[t]["package"]).dates("2027-01-01", "2029-12-31")]
             for t in (monday, friday)]
    assert dates == [["2027-09-06", "2028-09-04", "2029-09-03"], ["2027-09-24", "2028-09-29", "2029-09-28"]]


def test_a_rule_joins_a_weekly_top_only_when_its_dates_fall_on_its_visits(m):
    p = m.create_position("Pump")["id"]
    for name, rule in (("Relief valve test", FIRST_MONDAY), ("Alarm test", LAST_FRIDAY)):
        m.create_task(p, name, 1, "years", rule=rule)
    m.create_task(p, "Look round", 1, "weeks")
    drafts = {d["tasks"][0]["name"]: d for d in m.propose_packages(position_id=p, weekday="friday")["drafts"]}
    assert drafts["Alarm test"]["layer_of"] == drafts["Look round"]["ref"]
    assert drafts["Relief valve test"]["layer_of"] is None
    assert drafts["Look round"]["cadence_text"] == "every Friday"
    assert drafts["Relief valve test"]["cadence_text"] == "the first Monday of September, every year"


@pytest.mark.parametrize("rule", [
    {"kind": "weekly", "every": 2, "weekdays": ["Tuesday"], "anchor": "2026-12-29"},
    {"kind": "monthly", "every": 1, "weekday": "Thursday", "nth": -1},
    {"kind": "monthly", "every": 3, "day": 31, "anchor": "2027-03-01"},
    {"kind": "yearly", "every": 2, "month": 2, "day": 29, "anchor": "2027-01-01"}])
def test_every_kind_of_rule_keeps_its_dates(m, rule):
    p = m.create_position("Pump")["id"]
    t = m.create_task(p, "Check", 1, "months", rule=rule)["id"]
    own = service.how_often.cadence(m.s.node(m.org, t)["rule"], "2026-12-23").dates("2026-12-23", "2034-12-31")
    due = _view(m, t)["next_due"]
    out = m.propose_packages(position_id=p, weekday="saturday")
    assert out["left_out"] == [] and len(out["drafts"]) == 1
    _make(m, out)
    assert _view(m, t)["next_due"] == due
    assert m._cadence(m._package_index()[t]["package"]).dates("2026-12-23", "2034-12-31") == own


def test_only_tasks_with_the_same_rule_and_season_share_a_package(m):
    p = m.create_position("Pool pump")["id"]
    first = {"kind": "monthly", "every": 1, "weekday": "Saturday", "nth": 1}
    for name, rule in (("A", first), ("B", first), ("C", {**first, "nth": 2}), ("D", None), ("E", None)):
        t = m.create_task(p, name, 1, "months", rule=rule)["id"]
        if name == "E":
            m.set_task_season(t, season={"months": [10, 11, 12, 1, 2, 3]})
    out = m.propose_packages(position_id=p)
    assert sorted([t["name"] for t in d["tasks"]] for d in out["drafts"]) == [["A", "B"], ["C"], ["D"], ["E"]]
    winter = next(d for d in out["drafts"] if d["tasks"][0]["name"] == "E")
    assert winter["create"]["season"] == {"months": [1, 2, 3, 10, 11, 12]}
    made = _make(m, out)["created"]
    package = m.package(next(x["id"] for x in made if x["name"] == winter["name"]))
    assert [v["on"][5:7] for v in package["next_visits"]][:4] == ["01", "02", "03", "10"]


def test_a_season_is_not_a_top_for_a_task_done_all_year(m):
    p = m.create_position("Pool pump")["id"]
    weekly = m.create_task(p, "Skim", 1, "weeks")["id"]
    m.set_task_season(weekly, season={"months": [10, 11, 12, 1, 2, 3]})
    m.create_task(p, "Check the pump", 1, "months")
    drafts = m.propose_packages(position_id=p, weekday="saturday")["drafts"]
    assert [d["layer_of"] for d in drafts] == [None, None]


def test_a_rule_no_package_can_keep_is_left_out_with_the_reason(m):
    p = m.create_position("Pump")["id"]
    m.create_task(p, "Strip and inspect", 12, "months", rule={"kind": "shutdowns", "every": 12, "unit": "months"})
    t = m.create_task(p, "Look round", 1, "weeks")["id"]
    m.set_task_season(t, excluding=[["2026-12-24", "2027-01-02"]])
    m.create_task(p, "Vibration", 6, "months", also_interval=30, also_unit="days")
    out = m.propose_packages(position_id=p)
    assert out["drafts"] == [] and _why(out) == {
        "Strip and inspect": "done at a planned shutdown: it waits for its position's next one",
        "Look round": "except 24 Dec 2026 to 2 Jan 2027: a package can't leave dates out, so it keeps them on its own",
        "Vibration": "its visits would be too far apart: its own limit is 30 days; its visits come every 6 months"}


# ---- by operating hours --------------------------------------------------------------------

def test_tasks_by_hours_on_one_counter_make_one_package_on_its_position(m):
    p, meter = _pump(m)
    seal = m.create_position("Seal", parent_id=p)["id"]
    ids = {n: m.create_task(on, n, hours, "hours")["id"] for on, n, hours in (
        (p, "Grease", 250), (p, "Oil", 500), (seal, "Seal oil", 500), (p, "Overhaul", 1000), (p, "Belt", 300))}
    before = {n: _view(m, t)["limits"][0]["due_at_reading"] for n, t in ids.items()}
    out = m.propose_packages(position_id=p)
    [service_, belt] = out["drafts"]
    assert service_["name"] == "Pump 250 h service" and out["left_out"] == []
    assert service_["create"] == {
        "name": "Pump 250 h service", "position_id": p, "timing": "fixed", "every": 250, "unit": "hours",
        "anchor": "2026-12-23", "anchor_reading": 0.0, "tasks": [
            ids["Grease"], {"task_id": ids["Oil"], "visit_rule": "nth", "every_nth": 2},
            {"task_id": ids["Seal oil"], "visit_rule": "nth", "every_nth": 2},
            {"task_id": ids["Overhaul"], "visit_rule": "nth", "every_nth": 4}]}
    assert [t["name"] for t in belt["tasks"]] == ["Belt"] and belt["create"]["every"] == 300  # not a multiple of 250
    _make(m, out)
    # Every task's first visit is at the reading it was due at.
    assert {n: _view(m, t)["due_at_reading"] for n, t in ids.items()} == before
    assert all(_view(m, t)["own_limit"] is None and _view(m, t)["visited_often"] is None for t in ids.values())


@pytest.mark.parametrize("weekday", [None, "monday"])
def test_part_way_through_their_hours_no_first_visit_is_late(m, weekday):
    p, _ = _pump(m, now=1100)
    done = {"Grease": (250, 1000), "Oil": (500, 1000), "Seal oil": (500, 750), "Overhaul": (1000, 500)}
    ids = {}
    for name, (hours, at) in done.items():
        ids[name] = m.create_task(p, name, hours, "hours")["id"]
        m.set_last_done(ids[name], "2026-12-01", reading=at)
    m.create_task(p, "Look round", 1, "weeks")  # drafted beside them, by the calendar
    out = m.propose_packages(position_id=p, weekday=weekday)
    assert [d["create"]["unit"] for d in out["drafts"] if d["tasks"][0]["name"] == "Grease"] == ["hours"]
    _make(m, out)
    first = {n: _view(m, t)["due_at_reading"] for n, t in ids.items()}
    assert first == {"Grease": 1250, "Oil": 1250, "Seal oil": 1250, "Overhaul": 1250}
    assert all(first[n] <= hours + at for n, (hours, at) in done.items())


def test_a_second_limit_the_visits_cannot_keep_stays_on_its_own(m):
    p, _ = _pump(m, per_day=1)
    m.create_task(p, "Oil", 500, "hours", also_interval=6, also_unit="months")
    m.create_task(p, "Filter", 500, "hours")
    out = m.propose_packages(position_id=p)
    assert [[t["name"] for t in d["tasks"]] for d in out["drafts"]] == [["Filter"]]
    assert _why(out) == {"Oil": "its visits would be too far apart: its own limit is 6 months; its visits come every "
                                "500 hours, about 500 days apart"}


def test_what_cannot_go_by_a_positions_hours_counter_is_left_out(m):
    p, _ = _pump(m)
    bare = m.create_position("Fan")["id"]
    m.add_point(p, "Starts", kind="counter", unit="starts")
    m.create_task(p, "Contacts", 100, "starts")
    m.create_task(bare, "Bearings", 500, "hours")
    m.create_task(p, "Look", 1, "months", also_interval=200, also_unit="hours")
    m.create_task(p, "After a trip", 1, "months", trigger={"kind": "event", "event_type": "Trip"})
    out = m.propose_packages()
    assert out["drafts"] == [] and _why(out) == {
        "Contacts": "by use, in starts: packages go by the calendar or by operating hours",
        "Bearings": "by use: no hours counter to go by",
        "Look": "by use as well (200 hours): a calendar package holds tasks by the calendar alone",
        "After a trip": "raised by an event, not on a date"}


# ---- a first visit too late ----------------------------------------------------------------

def test_a_draft_says_when_a_first_visit_is_too_late_for_a_task(m):
    p = m.create_position("Pump")["id"]
    m.create_task(p, "Look round", 1, "weeks")
    t = m.create_task(p, "Check", 1, "months", start="2027-01-05")["id"]
    out = m.propose_packages(position_id=p, weekday="saturday")
    monthly = next(d for d in out["drafts"] if d["tasks"][0]["id"] == t)
    assert monthly["create"]["anchor"] == "2027-01-09"  # its top's first visit on or after 5 Jan, as before
    assert monthly["warnings"] == ["Check: due 5 Jan 2027, before its first visit on 6 Feb 2027."]
    assert m.propose_packages(position_id=p)["drafts"][1]["warnings"] == []


def test_plain_tasks_are_drafted_as_before(m):
    p = m.create_position("Pump")["id"]
    a, b = m.create_task(p, "A", 1, "months")["id"], m.create_task(p, "B", 30, "days")["id"]
    [d] = m.propose_packages(position_id=p)["drafts"]
    assert d["create"] == {"name": "Pump monthly check", "position_id": p, "timing": "fixed", "every": 1,
                           "unit": "months", "anchor": "2027-01-22", "tasks": [a, b]}
    assert "rule_text" not in d and d["tasks"][0]["why"] == "every 1 months: monthly"
