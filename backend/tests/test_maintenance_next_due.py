"""Next due only when it's known (Derryn, 23 Nov 2026): a task's and a package's next occurrence is
given when it rests on a record (last done, a start set, a calendar rule, a work order, a duty or
measured readings), and is blank, saying why, when it would only come from "now" or from assuming an
hours counter runs 24 hours a day."""

from datetime import datetime, timezone

from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore

TODAY = "2026-12-01"


def _clock(monkeypatch, day: str = TODAY):
    from backend.services import time_zones

    monkeypatch.setattr(time_zones, "_now", lambda: datetime.fromisoformat(day).replace(hour=8, tzinfo=timezone.utc))


def _m():
    m = Maintenance(GraphStore(":memory:", PROJECTORS), "org-next-due", "tester")
    m.today = lambda: TODAY
    return m


def _row(m, root, task_id):
    return next(t for t in m.task_table(within=root)["tasks"] if t["id"] == task_id)


def test_a_calendar_task_with_no_record_is_blank_not_a_year_from_today(monkeypatch):
    _clock(monkeypatch)
    m = _m()
    pool = m.create_position("Pool")["id"]
    t = m.create_task(pool, "Service the pump", 12, "months")
    # The schedule still counts from the day it was made; the column doesn't show that as a fact.
    assert t["next_due"] == "2027-12-01"
    row = _row(m, pool, t["id"])
    assert row["next"]["on"] is None and row["next"]["why"] == "No record of when this was last done"
    assert row["next"]["overdue"] is False
    assert row["next"]["counted"] == "2027-12-01"  # the date Orders lists it on, said beside the blank
    # Once it has a record, it's known, and nothing is counted from the day it was added.
    m.set_last_done(t["id"], "2026-11-01")
    known = _row(m, pool, t["id"])["next"]
    assert known["on"] == "2027-11-01" and "counted" not in known


def test_last_done_start_or_a_pattern_give_a_date(monkeypatch):
    _clock(monkeypatch)
    m = _m()
    pool = m.create_position("Pool")["id"]
    done = m.create_task(pool, "Backwash", 3, "months", last_done="2026-10-15")["id"]
    started = m.create_task(pool, "Acid dose", 12, "months", start="2027-10-01")["id"]
    ruled = m.create_task(pool, "Test the water", 1, "months")["id"]
    m.set_task_rule(ruled, {"kind": "monthly", "every": 1, "weekday": "Saturday", "nth": 1})
    assert _row(m, pool, done)["next"]["on"] == "2027-01-15"
    assert _row(m, pool, started)["next"] | {"basis": None} == {
        "on": "2027-10-01", "at_reading": None, "unit": None, "basis": None, "why": None, "overdue": False}
    assert _row(m, pool, ruled)["next"]["on"] == "2026-12-05"  # the first Saturday of December


def test_late_with_a_record_is_overdue(monkeypatch):
    _clock(monkeypatch)
    m = _m()
    pool = m.create_position("Pool")["id"]
    late = m.create_task(pool, "Backwash", 1, "months", last_done="2026-09-01")["id"]
    nxt = _row(m, pool, late)["next"]
    assert nxt["on"] == "2026-10-01" and nxt["overdue"] is True


def _conveyor(m, duty=False, rate=True, last_done=True):
    cv = m.create_position("Conveyor CV-3")["id"]
    if duty:
        m.set_operating_plan(cv, {"background": {"kind": "rate", "amount": 3, "per": "day"}})
    hours = m.add_point(cv, "Hours run", kind="counter", unit="hours")["id"]
    if rate:
        m.record_reading(hours, 1000, on="2026-10-01")
    m.record_reading(hours, 1180, on="2026-12-01")
    task = m.create_task(cv, "Inspect idlers", 250, "hours", **({"last_done": "2026-10-01"} if last_done else {}))
    return cv, task["id"]


def test_hours_with_measured_readings_give_the_reading_and_a_date(monkeypatch):
    _clock(monkeypatch)
    m = _m()
    cv, task = _conveyor(m, rate=True)
    nxt = _row(m, cv, task)["next"]
    assert nxt["at_reading"] == 1250 and nxt["unit"] == "hours" and nxt["on"] == "2026-12-24"
    assert "running-hours readings" in nxt["basis"]


def test_hours_with_a_duty_give_a_date_from_the_duty(monkeypatch):
    _clock(monkeypatch)
    m = _m()
    cv, task = _conveyor(m, duty=True)
    nxt = _row(m, cv, task)["next"]
    assert nxt["at_reading"] == 1250 and nxt["on"] == "2026-12-24" and "operating plan" in nxt["basis"]


def test_hours_with_no_duty_or_rate_give_the_reading_alone(monkeypatch):
    """No duty and a single reading: the schedule assumes 24 h a day; the column shows the hours only."""
    _clock(monkeypatch)
    m = _m()
    cv, task = _conveyor(m, rate=False)
    view = m._task_view(m.s.node(m.org, task))
    assert view["next_due"] is not None and view["limits"][0]["basis"]["kind"] == "continuous"
    nxt = _row(m, cv, task)["next"]
    assert nxt["on"] is None and nxt["at_reading"] == 1430
    assert nxt["why"] == "No duty or measured readings on the position to put a date on it"


def test_hours_with_no_record_are_blank(monkeypatch):
    _clock(monkeypatch)
    m = _m()
    cv, task = _conveyor(m, duty=True, last_done=False)
    nxt = _row(m, cv, task)["next"]
    assert nxt["on"] is None and nxt["at_reading"] is None
    assert nxt["why"] == "No record of when this was last done, or at what reading"


def test_a_calendar_package_has_its_next_visit(monkeypatch):
    _clock(monkeypatch)
    m = _m()
    pool = m.create_position("Pool")["id"]
    t = m.create_task(pool, "Skim the surface", 1, "weeks")["id"]
    pkg = m.create_package("Weekly pool check", position_id=pool, every=1, unit="weeks", anchor="2026-12-05", tasks=[t])
    listed = next(p for p in m.packages(position_id=pool)["packages"] if p["id"] == pkg["id"])
    assert listed["next"]["on"] == listed["next_visit"] == "2026-12-05"
    # A task in it is due on the package's visit.
    assert _row(m, pool, t)["next"]["on"] == "2026-12-05"


def test_a_plan_saved_after_the_only_reading_keeps_the_hours_in_between(monkeypatch):
    # CD-201's hours counter read once, 31,250 h on 16 Nov, when the
    # diaphragms were changed (every 2,860 h); the plan "All the time" saved from 12 Dec. Before the
    # plan the counter runs all the time too, so: 31,250 + 2,860 = 34,110 h, reached 2,860 / 24 =
    # 119.2 days after 16 Nov = 15 Mar 2027 (was 10 Apr: the 26 days to 12 Dec, 624 h, were dropped).
    _clock(monkeypatch, "2026-12-12")
    m = _m()
    m.today = lambda: "2026-12-12"
    cd = m.create_position("Diaphragm pump CD-201")["id"]
    hours = m.add_point(cd, "Hours run", kind="counter", unit="hours")["id"]
    m.record_reading(hours, 31250, on="2026-11-16")
    m.set_operating_plan(cd, {"background": {"kind": "continuous"}}, from_="2026-12-12")
    task = m.create_task(cd, "Change the diaphragms", 2860, "hours", last_done="2026-11-16")["id"]
    nxt = _row(m, cd, task)["next"]
    assert nxt["at_reading"] == 34110
    assert nxt["on"] == "2027-03-15"
    assert "at 24 h a day" in nxt["basis"]


def test_a_task_nothing_can_date_is_said_beside_whats_due(monkeypatch):
    """A task by hours with no hours counter has no due date: the list of what's due says so, not nothing."""
    _clock(monkeypatch)
    m = _m()
    dosing = m.create_position("Chemical dosing")["id"]
    pump = m.create_position("CD-201", parent_id=dosing)["id"]
    t = m.create_task(pump, "Replace the diaphragm", 2860, "hours")["id"]
    m.create_task(pump, "Grease it", 1, "weeks")
    m.create_task(pump, "After a storm", None, None, trigger={"kind": "event", "event_type": "Storm"})
    due, undated = m.due_and_undated(30)
    assert [x["name"] for x in due] == ["Grease it"] and due == m.due_tasks(30)
    assert [(x["id"], x["name"], x["subject"]["within"], x["why"]) for x in undated] == [
        (t, "Replace the diaphragm", "Chemical dosing", "needs an hours counter on the position")]
    # Once its counter is there and read, it has a date and leaves the list.
    meter = m.add_point(pump, "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 0, on="2026-11-01")
    m.record_reading(meter, 500, on="2026-11-30")
    assert m.due_and_undated(30)[1] == []


def test_a_task_nothing_counts_says_which_counter_it_needs(monkeypatch):
    """The unit is its own key, so a page can offer to add that counter there; gone once one is there, above or below."""
    _clock(monkeypatch)
    m = _m()
    dosing = m.create_position("Chemical dosing")["id"]
    pump = m.create_position("CD-201", parent_id=dosing)["id"]
    t = m.create_task(pump, "Replace the diaphragm", 2860, "hours")["id"]
    weekly = m.create_task(pump, "Grease it", 1, "weeks")["id"]

    def limits():
        return m.task_lsa(t)["task"]["limits"]

    assert [(lim["note"], lim["needs_counter"]) for lim in limits()] == [("needs an hours counter on the position", "hours")]
    assert m.task_measurement(t)["needs_counter"] == "hours"
    assert m.task_measurement(weekly)["needs_counter"] is None
    # The same, asked of a position before there's a task: while the interval is being set.
    assert m.counter_need(pump, "Hours") == {"position": {**m._subject_brief(m._get(pump, "Position"))}, "unit": "hours", "needs_counter": "hours", "by_date": False}
    assert [m.counter_need(pump, u)["needs_counter"] for u in ("weeks", "", "cycles")] == [None, None, "cycles"]
    # A second limit by the calendar still dates it, however the two are set: said, so nothing calls it undated.
    either = m.create_task(pump, "Change the oil", 500, "hours", also_interval=6, also_unit="months")["id"]
    assert m.task_lsa(either)["task"]["next_due"] == "2027-06-01"
    assert [(v["needs_counter"], v["by_date"]) for v in map(m.task_measurement, (t, either))] == [("hours", False), ("hours", True)]
    assert [m.counter_need(pump, "hours", x)["by_date"] for x in (None, t, weekly, either)] == [False, False, False, True]
    # A design's task is counted on what's built from it, not on the design.
    motor = m.create_position("Motor", parent_id=m.create_product("Drone", "D-1")["id"])["id"]
    assert m.counter_need(motor, "hours")["needs_counter"] is None
    assert m.task_measurement(m.create_task(motor, "Change the bearing", 500, "hours")["id"])["needs_counter"] is None
    # With a counter there but not read, it's the reading that's missing.
    meter = m.add_point(pump, "Hours", kind="counter", unit="hours")["id"]
    assert m.task_measurement(t)["needs_counter"] is None and m.counter_need(pump, "hours")["needs_counter"] is None
    assert [(lim["note"], lim.get("needs_counter")) for lim in limits()] == [("needs counter readings", None)]
    m.record_reading(meter, 0, on="2026-11-30")
    assert limits()[0]["next_due"]


def test_the_article_goes_by_the_sound():
    from backend.maintenance.core.helpers import _a

    assert [_a(x) for x in ("hours", "Hours", "landings", "engine starts", "km")] == [
        "an hours", "an Hours", "a landings", "an engine starts", "a km"]
