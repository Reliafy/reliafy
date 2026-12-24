"""What the next one counts from: the day it was done, or the plan's dates; for tasks by the calendar,
by use and by both, and for packages, done early, on time, late and very late. All synthetic data."""

from datetime import date

import mongomock
import pytest

from backend.maintenance import daily, fmea_sheet, position_forecast as pf, position_models as pm, rcm_sheet
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore
from backend.tests.test_maintenance_visit_moves import _events, _same_after_rebuild, clock  # noqa: F401


@pytest.fixture()
def m(clock):  # noqa: F811
    clock("2026-12-20")
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-pd", "sam@example.org")


def _view(m, tid):
    return m._task_view(m._get(tid, "Task"))


def _due(m, tid):
    return _view(m, tid)["next_due"]


def _task(m, last="2026-01-02", every=12, unit="months", counts="done", **more):
    pump = m.s.nodes(m.org, "Position")
    pump = pump[0]["id"] if pump else m.create_position("Pump 1")["id"]
    return m.create_task(pump, "Test the relief valve", every, unit, last_done=last, counts_from=counts, **more)["id"]


def _do(m, clock, tid, day, **kw):  # noqa: F811
    """Its own work order raised and closed on ``day``."""
    clock(day)
    m.close_work_order(m.open_work_order(None, None, "preventive", tid)["id"], on=day, **kw)


# -- by the calendar

@pytest.mark.parametrize("counts, day, after", [
    ("done", "2026-12-31", "2027-12-31"), ("plan", "2026-12-31", "2028-01-02"),
    ("done", "2027-01-02", "2028-01-02"), ("plan", "2027-01-02", "2028-01-02"),
    ("done", "2027-01-09", "2028-01-09"), ("plan", "2027-01-09", "2028-01-02"),
    ("done", "2029-03-10", "2030-03-10"), ("plan", "2029-03-10", "2030-01-02")])
def test_by_the_calendar_early_on_time_late_and_very_late(m, clock, counts, day, after):  # noqa: F811
    tid = _task(m, counts=counts)
    assert _due(m, tid) == "2027-01-02"
    _do(m, clock, tid, day)
    assert _due(m, tid) == after
    _same_after_rebuild(m)


@pytest.mark.parametrize("start, every, unit, dates", [
    ("2027-01-31", 1, "months", ["2027-02-28", "2027-03-31", "2027-04-30", "2027-05-31"]),
    ("2028-02-29", 12, "months", ["2029-02-28", "2030-02-28", "2031-02-28", "2032-02-29"]),
    ("2027-08-31", 6, "months", ["2028-02-29", "2028-08-31"]),
    ("2027-01-04", 2, "weeks", ["2027-01-18", "2027-02-01"])])
def test_the_plans_dates_dont_drift(m, clock, start, every, unit, dates):  # noqa: F811
    """31 Jan, 28 Feb, 31 Mar: each counted from the first, however it was done."""
    clock(start)
    tid = _task(m, last=start, every=every, unit=unit, counts="plan")
    for i, due in enumerate(dates):
        assert _due(m, tid) == due
        moved = date.fromisoformat(due).toordinal() + (-1 if i % 2 else 3)
        _do(m, clock, tid, date.fromordinal(moved).isoformat())
    _same_after_rebuild(m)


def test_several_passed_is_one_job_for_the_first(m, clock):  # noqa: F811
    tid = _task(m, last="2026-12-10", every=1, counts="plan")
    clock("2027-03-15")
    assert _due(m, tid) == "2027-01-10" and _view(m, tid)["overdue"]
    assert [(w["due"], w["overdue"]) for w in m.generate(14)["work_orders"]] == [("2027-01-10", True)]
    assert m.generate(14)["work_orders"] == []
    m.close_work_order(m.work_orders(status="open")[0]["id"])
    assert _due(m, tid) == "2027-04-10"
    _same_after_rebuild(m)


def test_done_early_counts_for_the_visit_its_job_was_raised_for(m, clock):  # noqa: F811
    """On its own job, up to half an interval before; written in by hand, up to a tenth."""
    far, near, by_hand, just = (_task(m, counts="plan") for _ in range(4))
    _do(m, clock, near, "2026-08-01")
    assert _due(m, near) == "2028-01-02" and len(_events(m, "task.done_for")) == 1
    _do(m, clock, far, "2026-06-01")  # seven months before: something else was done
    assert _due(m, far) == "2027-01-02" and len(_events(m, "task.done_for")) == 1
    clock("2026-12-20")
    m.set_last_done(by_hand, "2026-08-01")
    m.set_last_done(just, "2026-12-01")
    assert (_due(m, by_hand), _due(m, just)) == ("2027-01-02", "2028-01-02")
    m.set_last_done(near, "2026-08-02")  # corrected since: what its job was for no longer stands
    assert _due(m, near) == "2027-01-02"
    _same_after_rebuild(m)


# -- by use

def _metered(m, *, counts, also=None):
    """A mower's service every 100 h, 60 h on the meter, 1 h a day."""
    p = m.create_position("Mower 1")["id"]
    meter = m.add_point(p, "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 0, on="2026-10-21")
    m.record_reading(meter, 60, on="2026-12-20")
    tid = m.create_task(p, "Service", 100, "hours", counts_from=counts, **({"also_interval": also[0], "also_unit": also[1]} if also else {}))["id"]
    m.set_last_done(tid, "2026-10-21", reading=0)
    return meter, tid


def _at(m, tid):
    return [lim.get("due_at_reading") for lim in _view(m, tid)["limits"]][0]


@pytest.mark.parametrize("counts, read, day, after", [
    ("done", 95, "2027-01-24", 195), ("plan", 95, "2027-01-24", 200),
    ("done", 100, "2027-01-29", 200), ("plan", 100, "2027-01-29", 200),
    ("done", 130, "2027-02-28", 230), ("plan", 130, "2027-02-28", 200),
    ("done", 250, "2027-06-28", 350), ("plan", 250, "2027-06-28", 300)])
def test_by_use_early_on_time_late_and_very_late(m, clock, counts, read, day, after):  # noqa: F811
    meter, tid = _metered(m, counts=counts)
    assert _at(m, tid) == 100
    _do(m, clock, tid, day, readings=[{"point_id": meter, "value": read}])
    assert _at(m, tid) == after
    _same_after_rebuild(m)


@pytest.mark.parametrize("counts, day, read, reading_after, date_after", [
    # Early for the hours, and on them long before the date: the date still stands on the plan.
    ("done", "2027-01-24", 95, 195, "2028-01-24"), ("plan", "2027-01-24", 95, 200, "2027-10-21"),
    # Early for the date, the hours nowhere near: 21 Oct is dealt with, the 100 h isn't.
    ("done", "2027-10-19", 62, 162, "2028-10-19"), ("plan", "2027-10-19", 62, 100, "2028-10-21"),
    # Late on both, then very late on both.
    ("done", "2027-11-02", 130, 230, "2028-11-02"), ("plan", "2027-11-02", 130, 200, "2028-10-21"),
    ("done", "2029-03-01", 250, 350, "2030-03-01"), ("plan", "2029-03-01", 250, 300, "2029-10-21")])
def test_each_limit_of_two_keeps_its_own(m, clock, counts, day, read, reading_after, date_after):  # noqa: F811
    meter, tid = _metered(m, counts=counts, also=(12, "months"))
    assert [(x.get("due_at_reading"), x["next_due"]) for x in _view(m, tid)["limits"]] == [
        (100, "2027-01-29"), (None, "2027-10-21")]
    clock(day)
    m.record_reading(meter, read, on=day)
    _do(m, clock, tid, day)
    hours, months = _view(m, tid)["limits"]
    assert (hours["due_at_reading"], months["next_due"]) == (reading_after, date_after)
    _same_after_rebuild(m)


def test_another_meter_is_counted_from_the_plans_own_date(m):
    _, tid = _metered(m, counts="plan")
    other = m.add_point(m.s.nodes(m.org, "Position")[0]["id"], "New meter", kind="counter", unit="hours")["id"]
    m.record_reading(other, 1000, on="2026-10-21")
    m.record_reading(other, 1060, on="2026-12-20")
    m.update_task(tid, point_id=other, last_done_reading=1000)
    assert _at(m, tid) == 1100


# -- packages, in the same words

@pytest.mark.parametrize("timing, day, after", [
    ("from_last_visit", "2026-12-31", "2027-12-31"), ("fixed", "2026-12-31", "2028-01-02"),
    ("from_last_visit", "2027-01-02", "2028-01-02"), ("fixed", "2027-01-02", "2028-01-02"),
    ("from_last_visit", "2027-01-09", "2028-01-09"), ("fixed", "2027-01-09", "2028-01-02"),
    ("from_last_visit", "2029-03-10", "2030-03-10"), ("fixed", "2029-03-10", "2030-01-02")])
def test_a_package_the_same(m, clock, timing, day, after):  # noqa: F811
    tid = _task(m)
    pkg = m.create_package("Yearly", position_id=m.s.nodes(m.org, "Position")[0]["id"], every=12, unit="months",
                           anchor="2027-01-02", timing=timing, tasks=[tid])["id"]
    said = _view(m, tid)["counts_from"]
    assert (said["value"], said["choice"], said["package"]) == (
        "plan" if timing == "fixed" else "done", False, {"id": pkg, "name": "Yearly"})
    wo = m.raise_package_visit(pkg)
    wo = wo.get("work_order") or wo
    clock(day)
    m.mark_line(wo["id"], tid, "done")
    m.close_work_order(wo["id"], on=day)
    assert m.package(pkg)["next_visit"] == after == _due(m, tid)
    _same_after_rebuild(m)


# -- choosing it

def test_choosing_moves_nothing_and_going_back_is_free(m, clock):  # noqa: F811
    tid = _task(m)
    _do(m, clock, tid, "2026-12-31")
    assert _due(m, tid) == "2027-12-31"
    view = m.set_task_counts_from(tid, "plan")
    assert view["next_due"] == "2027-12-31" and view["counts_from"]["words"] == "The plan's dates"
    _do(m, clock, tid, "2028-01-05")
    assert _due(m, tid) == "2028-12-31"
    assert m.set_task_counts_from(tid, "done")["next_due"] == "2029-01-05"
    n = len(_events(m, "task.counts_from_set"))
    m.set_task_counts_from(tid, "The day it was done")
    assert len(_events(m, "task.counts_from_set")) == n
    with pytest.raises(Invalid, match="The next one counts from: the day it was done .done. or the plan's dates"):
        m.set_task_counts_from(tid, "sometimes")
    _same_after_rebuild(m)


def test_a_new_interval_goes_on_from_the_same_date(m, clock):  # noqa: F811
    tid = _task(m, counts="plan")
    m.update_task(tid, interval=3)
    assert _due(m, tid) == "2026-04-02"
    _do(m, clock, tid, "2026-12-20")  # for the April visit: the first of its dates after that day is next
    assert _due(m, tid) == "2027-01-02"


def test_a_date_set_for_it_is_where_its_dates_go_on_from(m, clock):  # noqa: F811
    tid = _task(m, counts="plan")
    m.update_task(tid, start="2027-03-15")
    assert _due(m, tid) == "2027-03-15"
    _do(m, clock, tid, "2027-03-20")
    assert _due(m, tid) == "2028-03-15"
    new = _task(m, last=None, counts="plan", start="2027-06-30", every=1)
    assert _due(m, new) == "2027-06-30"
    _do(m, clock, new, "2027-06-28")
    assert _due(m, new) == "2027-07-30"
    _same_after_rebuild(m)


def test_a_date_set_after_it_was_done_isnt_first_due_any_more(m, clock):  # noqa: F811
    clock("2026-12-23")
    tid = _task(m, last="2025-12-23", counts="plan")
    m.update_task(tid, start="2026-12-25")
    pid = _view(m, tid)["subject"]["id"]
    assert _view(m, tid)["first_due"] == "2026-12-25"
    wo = m.open_work_order(pid, "Test", type="preventive", task_id=tid, due="2026-12-25")
    m.close_work_order(wo["id"], on="2026-12-22")  # the day before the date was set
    light = next(t for t in m._tasks_brief([m.s.node(m.org, tid)]))
    assert (_view(m, tid)["next_due"], _view(m, tid)["first_due"]) == ("2027-12-25", None)
    assert light["next_due"] == "2027-12-25" and "first_due" not in light


def test_where_there_is_no_choice(m):
    pump = m.create_position("Pump 1")["id"]
    pattern = m.create_task(pump, "Walk round", None, rule={"kind": "weekly", "weekdays": ["Saturday"]})
    assert (pattern["counts_from"]["value"], pattern["counts_from"]["choice"]) == ("plan", False)
    with pytest.raises(Invalid, match="no choice of what it counts from. Its pattern sets its dates"):
        m.set_task_counts_from(pattern["id"], "done")
    trigger = m.create_task(pump, "After a trip", None, outcome="on_condition", trigger={"kind": "event", "event_type": "Trip"})
    assert (trigger["counts_from"]["value"], trigger["counts_from"]["choice"]) == ("done", False)
    with pytest.raises(Invalid, match="counts from the day it was done"):
        m.set_task_counts_from(trigger["id"], "plan")
    tid = _task(m)
    m.create_package("Yearly", position_id=pump, every=12, unit="months", anchor="2027-01-02", tasks=[tid])
    with pytest.raises(Invalid, match="follows its package, Yearly. Change what that package counts from instead"):
        m.set_task_counts_from(tid, "done")


# -- put off, skipped, on working days, raised by hand

def test_putting_off_and_skipping_never_move_the_plans_dates(m, clock):  # noqa: F811
    tid = _task(m, last="2026-12-02", every=1, counts="plan")
    m.defer_visit(tid, "2027-01-20", "No crane")
    assert _due(m, tid) == "2027-01-20" and m.visit(tid)["original_due"] == "2027-01-02"
    with pytest.raises(Invalid, match="2 Feb 2027"):  # the plan's next date
        m.defer_visit(tid, "2027-02-03", "No crane")
    _do(m, clock, tid, "2027-01-20")
    assert _due(m, tid) == "2027-02-02"
    m.skip_visit(tid, "Shut")
    assert _due(m, tid) == "2027-03-02"
    _do(m, clock, tid, "2027-03-05")
    assert _due(m, tid) == "2027-04-02"
    _same_after_rebuild(m)


def test_putting_off_and_skipping_by_use(m, clock):  # noqa: F811
    meter, tid = _metered(m, counts="plan")
    out = m.defer_visit(tid, to_reading=120, reason="Running light")
    assert out["reading"] == 120 and _at(m, tid) == 120
    _do(m, clock, tid, "2027-02-18", readings=[{"point_id": meter, "value": 120}])
    assert _at(m, tid) == 200
    assert m.skip_visit(tid, "Parked")["original_reading"] == 300
    _same_after_rebuild(m)


@pytest.mark.parametrize("counts", ["done", "plan"])
def test_a_daily_check_brought_forward_doesnt_come_round_every_friday(m, clock, counts):  # noqa: F811
    clock("2026-12-03")
    m.set_working_days(["Mon", "Tue", "Wed", "Thu", "Fri"], moves="before")
    _task(m, last="2026-12-03", every=1, unit="days", counts=counts)
    done = []
    for day in range(4, 15):
        clock(f"2026-12-{day:02d}")
        daily.run(mongomock.MongoClient()["daily"], m.s, today=date.fromisoformat(m.today()))
        for wo in m.work_orders(status="open"):
            if wo["due"] <= m.today():
                m.close_work_order(wo["id"])
                done.append(m.today())
    assert done == [f"2026-12-{d:02d}" for d in range(4, 15)]
    _same_after_rebuild(m)


def test_brought_forward_to_a_working_day(m, clock):  # noqa: F811
    """Due Saturday 2 Jan, required by law, held and done on Thursday 31 Dec (Friday is a holiday)."""
    m.set_working_days(["Mon", "Tue", "Wed", "Thu", "Fri"], [{"from": "2027-01-01"}], "after")
    done, plan = _task(m, source="statutory"), _task(m, source="statutory", counts="plan")
    assert _due(m, done) == _due(m, plan) == "2026-12-31"
    for tid in (done, plan):
        _do(m, clock, tid, "2026-12-31")
    assert _due(m, done) == "2027-12-31"  # the day it was done, at its word
    assert m.visit(plan)["original_due"] == "2028-01-02" and _due(m, plan) == "2027-12-31"  # a Sunday: the Friday before
    assert _view(m, done)["counts_from"]["later"] is None
    assert _view(m, plan)["counts_from"]["later"]["text"] == \
        "Next due 2 Jan 2028: 12 months and 2 days after it was done."


# -- an item replaced

def test_an_item_replaced_keeps_the_plans_dates_unless_it_restarts(m, clock):  # noqa: F811
    keep = _task(m, last="2026-12-01", every=3, counts="plan")
    pump = m.s.nodes(m.org, "Position")[0]["id"]
    m.fit(pump, new_item={"name": "Pump SN1"}, on="2026-06-01")
    restart = _task(m, last="2026-12-01", every=3, counts="plan")
    assert _view(m, keep)["on_replace"]["value"] == "keep"
    m.set_task_on_replace(restart, "restart")
    clock("2027-01-15")
    m.remove(pump, on="2027-01-15")
    m.fit(pump, new_item={"name": "Pump SN2"}, on="2027-01-15")
    assert (_due(m, keep), _due(m, restart)) == ("2027-03-01", "2027-04-15")
    _do(m, clock, restart, "2027-04-20")
    assert _due(m, restart) == "2027-07-15"
    _same_after_rebuild(m)


def test_a_task_whose_own_job_replaced_the_item_is_done(m, clock):  # noqa: F811
    """A keep task done by a work order that fitted a new item was still due on the same date after it."""
    tid = _task(m, last="2026-12-01", every=1)
    m.fit(m.s.nodes(m.org, "Position")[0]["id"], new_item={"name": "Pump SN1"}, on="2026-06-01")
    m.set_task_on_replace(tid, "keep")
    clock("2027-01-01")
    wo = m.open_work_order(None, None, "preventive", tid)
    m.close_work_order(wo["id"], actions=[{"kind": "replace", "new_item": {"name": "Pump SN2"}}])
    assert _due(m, tid) == "2027-02-01"


# -- required by law

def _close_note(m, tid, day):
    wo = m.open_work_order(None, None, "preventive", tid)
    return wo["id"], m.after_closing(wo["id"], day)["later"]


def test_a_task_required_by_law_says_when_the_next_is_more_than_an_interval_on(m, clock):  # noqa: F811
    tid = _task(m, source="statutory", counts="plan")
    clock("2026-12-31")
    wo, later = _close_note(m, tid, "2026-12-31")
    assert later == [{"task_id": tid, "name": "Test the relief valve", "package": None, "next_due": "2028-01-02",
                      "if_done": "2027-12-31", "text": "Next due 2 Jan 2028: 12 months and 2 days after it was done."}]
    assert m.after_closing(wo, "2026-12-30")["later"][0]["text"].startswith("Next due 2 Jan 2028: 12 months and 3 days")
    assert m.work_order(wo)["next_by_plan"] == later
    clock("2027-01-09")
    assert m.after_closing(wo, "2027-01-09")["later"] == []  # late: sooner than an interval, nothing to say
    m.close_work_order(wo, on="2026-12-31", count_from_done=[tid])
    view = _view(m, tid)
    assert view["next_due"] == "2027-12-31" and view["counts_from"]["value"] == "done"
    assert "next_by_plan" not in m.work_order(wo)
    _same_after_rebuild(m)


def test_it_informs_and_doesnt_stop_anything(m, clock):  # noqa: F811
    tid, other = _task(m, source="statutory", counts="plan"), _task(m, counts="plan")
    clock("2026-12-31")
    wo, _ = _close_note(m, tid, None)
    m.close_work_order(wo)
    assert _view(m, tid)["counts_from"]["later"]["if_done"] == "2027-12-31"
    wo, later = _close_note(m, other, None)
    assert later == []  # nothing requires that one
    with pytest.raises(Invalid, match="names tasks on this work order"):
        m.close_work_order(wo, count_from_done=[tid])


def test_the_same_by_use(m, clock):  # noqa: F811
    meter, tid = _metered(m, counts="plan")
    m.update_task(tid, source="statutory")
    _do(m, clock, tid, "2027-01-24", readings=[{"point_id": meter, "value": 95}])
    assert _view(m, tid)["counts_from"]["later"]["text"] == "Next due at 200 h: 105 h after it was done."


def test_a_package_on_the_plans_dates_says_it_with_the_package_to_change(m, clock):  # noqa: F811
    tid = _task(m, source="statutory")
    pkg = m.create_package("Yearly", position_id=m.s.nodes(m.org, "Position")[0]["id"], every=12, unit="months",
                           anchor="2027-01-02", tasks=[tid])["id"]
    wo = m.raise_package_visit(pkg)
    wo = (wo.get("work_order") or wo)["id"]
    clock("2026-12-31")
    later = m.after_closing(wo)["later"]
    assert [(x["text"], x["package"]) for x in later] == [
        ("Next due 2 Jan 2028: 12 months and 2 days after it was done.", {"id": pkg, "name": "Yearly"})]
    m.mark_line(wo, tid, "done")
    with pytest.raises(Invalid, match="keeps its dates. It follows its package, Yearly"):
        m.close_work_order(wo, count_from_done=[tid])


# -- forecasts, seasons, copies

def _forecast_days(m, tid, periods=12):
    m._memo.clear()
    got = pf.position_forecast(m, m.s.nodes(m.org, "Position")[0]["id"], period="month", periods=periods,
                               fetch=pm.fetcher(mongomock.MongoClient()["x"], [m.org], set()))
    return [d["date"] for r in got["rows"] for d in r["due"] if d["task_id"] == tid]


def test_the_forecast_steps_on_the_plans_dates(m, clock):  # noqa: F811
    clock("2027-01-31")
    tid = _task(m, last="2027-01-31", every=1, counts="plan")
    assert _forecast_days(m, tid, 5) == ["2027-02-28", "2027-03-31", "2027-04-30", "2027-05-31"]
    m.defer_visit(tid, "2027-03-09", "No crane")
    assert _forecast_days(m, tid, 5) == ["2027-03-09", "2027-03-31", "2027-04-30", "2027-05-31"]
    clock("2027-05-04")  # several passed: one job now, then its next date
    m.put_visit_back(tid)
    assert _forecast_days(m, tid, 2) == ["2027-05-04", "2027-05-31", "2027-06-30"]


def test_the_forecast_by_use_steps_on_the_plans_readings(m, clock):  # noqa: F811
    meter, tid = _metered(m, counts="plan")
    _do(m, clock, tid, "2027-01-24", readings=[{"point_id": meter, "value": 95}])
    days = _forecast_days(m, tid, 12)
    # 1 h a day from 95 h on 24 Jan: 200 h on 9 May, 300 h on 17 Aug, 400 h on 25 Nov.
    assert days == ["2027-05-09", "2027-08-17", "2027-11-25"]
    assert _due(m, tid) == days[0]


def test_a_season_goes_on_the_plans_dates(m, clock):  # noqa: F811
    tid = _task(m, last="2026-12-10", every=1, counts="plan")
    m.set_task_season(tid, {"months": [10, 11, 12, 1, 2, 3]})
    _do(m, clock, tid, "2027-01-14")
    assert _due(m, tid) == "2027-02-10"
    _do(m, clock, tid, "2027-03-09")  # March's, a day early: April to September are out of season
    assert _due(m, tid) == "2027-10-10"


def test_a_copy_has_the_setting_with_its_own_dates(m, clock):  # noqa: F811
    tid = _task(m, counts="plan")
    copy = m.copy_position(m.s.nodes(m.org, "Position")[0]["id"], "Pump 2")
    copied = m._tasks_on(copy.get("id") or copy["position"]["id"])[0]
    assert copied["id"] != tid and copied["counts_from"] == "plan"
    assert copied["plan"]["date"] == "2026-12-20" and _due(m, copied["id"]) == "2027-12-20"
    _same_after_rebuild(m)


def _yearly_on_a_design(m, counts, number="P-200"):
    root = m.create_product(f"{number} pump", part_number=number, rev="B")["id"]
    drive = m.create_position("Drive end", parent_id=root)["id"]
    lube = m.create_task(drive, "Lubricate", 12, "months", counts_from=counts)["id"]
    top = m.build_item(root, "SN-1", dry_run=False, on="2026-12-20")["top_position_id"]
    built = m._unit_map(top)[drive]
    return root, lube, lambda: next(t for t in m._tasks_on(built) if t["name"] == "Lubricate")


def test_apply_to_built_items_takes_the_setting_not_the_dates(m, clock):  # noqa: F811
    root, lube, copy = _yearly_on_a_design(m, "done")
    assert m._task_view(copy())["counts_from"]["value"] == "done"
    _do(m, clock, copy()["id"], "2027-01-10")
    m.set_task_counts_from(lube, "plan")
    dry = m.apply_design(root)
    out = m.apply_design(root, dry_run=False)
    assert dry and copy()["counts_from"] == "plan"
    assert _due(m, copy()["id"]) == "2028-01-10"  # the date it had: nothing moves
    m.undo_apply(out["apply_id"])
    assert not copy().get("counts_from")
    _same_after_rebuild(m)
    # One built after that has it from the start.
    _, _, other = _yearly_on_a_design(m, "plan", "P-300")
    assert other()["counts_from"] == "plan" and _due(m, other()["id"]) == "2027-12-20"


# -- RCM and its worksheet

def _mode(m, text="Seat worn"):
    pump = m.s.nodes(m.org, "Position")
    return m.add_failure_mode(pump[0]["id"] if pump else m.create_position("Pump 1")["id"], text)["id"]


def test_an_rcm_decision_says_it_for_its_task(m):
    mode = _mode(m)
    out = m.decide_failure_mode(mode, "operational", {"outcome": "on_condition", "task": "Lift the valve", "interval": 12,
                                                      "interval_unit": "months", "counts_from": "plan"})
    assert out["decision"]["tasks"][0]["counts_from"] == "plan"
    tid = out["decision"]["task_id"]
    # Left out: kept. Said again: changed.
    m.decide_failure_mode(mode, "operational", {"outcome": "on_condition", "task": "Lift the valve", "interval": 6, "interval_unit": "months"})
    assert _view(m, tid)["counts_from"]["value"] == "plan"
    m.decide_failure_mode(mode, decision={"outcomes": [
        {"outcome": "on_condition", "task_id": tid, "counts_from": "done"},
        {"outcome": "fixed_interval", "task": "Replace the seat", "interval": 5, "interval_unit": "years", "counts_from": "plan"}]})
    said = {t["name"]: m._task_view(t)["counts_from"]["value"] for t in m._mode_tasks(mode)}
    assert said == {"Lift the valve": "done", "Replace the seat": "plan"}
    more = m.add_mode_task(mode, "Listen for leaks", 1, "months", outcome="on_condition", counts_from="plan")
    assert more["counts_from"]["value"] == "plan"
    _same_after_rebuild(m)


def test_a_refused_choice_leaves_the_decision_as_it_was(m):
    mode = _mode(m)
    tid = m.decide_failure_mode(mode, "operational", {"outcome": "on_condition", "task": "Lift the valve", "interval": 12,
                                                      "interval_unit": "months"})["decision"]["task_id"]
    m.create_package("Yearly", position_id=m.s.nodes(m.org, "Position")[0]["id"], every=12, unit="months",
                     anchor="2027-01-02", tasks=[tid])
    n = len(m.s.events(m.org, 500))
    with pytest.raises(Invalid, match="It follows its package, Yearly"):
        m.decide_failure_mode(mode, decision={"outcome": "on_condition", "task": "Lift the valve", "interval": 6,
                                              "interval_unit": "months", "counts_from": "done"})
    assert len(m.s.events(m.org, 500)) == n


SHEET = ("Failure mode,Decision,Task,Interval,Interval unit,Next one counts from\n"
         "Seat worn,On condition,Lift the valve,12,months,The plan’s dates\n"
         "Seat worn,Replace at age,Replace the seat,5,years,\n"
         "Spring broken,On condition,Look at the spring,1,months,The day it was done\n"
         ",,Wash down,1,weeks,plan\n")


def _import(m, text, **kw):
    table = rcm_sheet.read_table(text.encode(), "plan.csv")
    pump = m.s.nodes(m.org, "Position")
    return rcm_sheet.run(m, pump[0]["id"] if pump else m.create_position("Pump 1")["id"], table,
                         rcm_sheet.default_options(table), **kw)


def test_the_worksheet_import_has_a_column_for_it(m):
    dry = _import(m, SHEET)
    assert dry["ok"], dry["errors"]
    assert _import(m, SHEET, dry_run=False)["ok"]
    pump = m.s.nodes(m.org, "Position")[0]["id"]
    said = {t["name"]: m._task_view(t)["counts_from"]["value"] for t in m._tasks_on(pump)}
    assert said == {"Lift the valve": "plan", "Replace the seat": "done", "Look at the spring": "done", "Wash down": "plan"}
    # Once there, a task keeps its own.
    lift = next(t["id"] for t in m._tasks_on(pump) if t["name"] == "Lift the valve")
    m.set_task_counts_from(lift, "done")
    _import(m, SHEET, dry_run=False)
    assert _view(m, lift)["counts_from"]["value"] == "done"
    bad = _import(m, SHEET.replace(",plan\n", ",whenever\n"))
    assert not bad["ok"] and "Row 5: The next one counts from: the day it was done (done) or the plan's dates (plan); got “whenever”" in bad["errors"][0]
    _same_after_rebuild(m)


def test_the_export_writes_it_back(m):
    _import(m, SHEET, dry_run=False)
    header, *rows = fmea_sheet.rows(m.rcm_worksheet(m.s.nodes(m.org, "Position")[0]["id"]))
    task, said = header.index("Task"), header.index("Next one counts from")
    assert {r[task]: r[said] for r in rows if r[task]} == {
        "Lift the valve": "The plan's dates", "Replace the seat": "", "Look at the spring": ""}
