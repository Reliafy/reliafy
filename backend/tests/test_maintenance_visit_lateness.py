"""Reliafy Maintenance: when a work package's visit is late by its hours counter (a tolerance in hours),
and when a line left off a visit is. All synthetic data."""

from datetime import date, datetime, time, timezone

import pytest

from backend.maintenance import service
from backend.maintenance.service import PROJECTORS, Maintenance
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
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-vl", "tester")


def _same_after_rebuild(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _view(m, task_id):
    return m._task_view(m.s.node(m.org, task_id))


def _pump(m, tolerance=50, unit="hours"):
    """A pump running 24 h a day from 0 h on 23 Dec 2026, serviced every 500 h."""
    p = m.create_position("Pump")["id"]
    meter = m.add_point(p, "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 0, on="2026-12-23")
    m.set_operating_plan(p, {"background": {"kind": "rate", "amount": 24, "per": "day"}}, from_="2026-12-23")
    oil = m.create_task(p, "Change the oil", 500, "hours")["id"]
    kw = {"tolerance": tolerance, "tolerance_unit": unit} if tolerance else {}
    pkg = m.create_package("500 h service", position_id=p, every=500, unit="hours", tasks=[oil], **kw)["id"]
    return {"p": p, "meter": meter, "oil": oil, "pkg": pkg}


# ---- a tolerance in hours ------------------------------------------------------------------

def test_a_500_h_service_with_50_h_is_on_time_at_520_h_and_late_at_560_h(m, today):
    x = _pump(m)
    wo = m.generate(40)["work_orders"][0]["id"]
    assert m.work_order(wo)["due"] == "2027-01-12"

    today.set("2027-01-14")
    m.record_reading(x["meter"], 520, on="2027-01-14")
    got = m.work_order(wo)
    assert got["late"] is False and got["overdue"] is False and got["days_late"] == 0
    assert got["by_meter"]["late_after"] == 550 and got["by_meter"]["known"] is True
    assert got["by_meter"]["text"] == "On time until 550 h (520 h on 14 Jan 2027)"
    assert _view(m, x["oil"])["overdue"] is False
    assert m.late_counts(m.work_orders("open"), m.due_tasks(30)) == {
        "work_orders_late": 0, "tasks_overdue_without_work_order": 0}

    today.set("2027-01-16")
    m.record_reading(x["meter"], 560, on="2027-01-16")
    got = m.work_order(wo)
    assert got["late"] is True and got["overdue"] is True and got["visits_missed"] == 1
    assert got["by_meter"]["over"] == 10
    assert got["by_meter"]["text"] == "560 h on 16 Jan 2027: 10 h past the 550 h it had until"
    assert _view(m, x["oil"])["overdue"] is True
    open_wo = m.package(x["pkg"])["open_work_order"]
    assert open_wo["late"] is True and open_wo["by_meter"]["over"] == 10
    # Once, as its work order.
    assert m.late_counts(m.work_orders("open"), m.due_tasks(30)) == {
        "work_orders_late": 1, "tasks_overdue_without_work_order": 0}
    _same_after_rebuild(m)


def test_with_no_reading_that_tells_it_says_so_and_calls_nothing_late(m, today):
    x = _pump(m)
    wo = m.generate(40)["work_orders"][0]["id"]
    today.set("2027-02-20")  # well past the day it's expected to pass 550 h, on a reading of 0 h in December
    got = m.work_order(wo)
    assert got["late"] is False and got["overdue"] is False
    assert got["by_meter"]["known"] is False
    assert got["by_meter"]["text"] == ("On time until 550 h. No reading since 23 Dec 2026 says whether it has passed "
                                       "that: record the hours to know")
    m.record_reading(x["meter"], 540, on="2027-02-20")
    got = m.work_order(wo)
    assert got["late"] is False and got["by_meter"]["known"] is True


def test_visits_missed_counts_each_service_the_hours_have_passed(m, today):
    x = _pump(m)
    wo = m.generate(40)["work_orders"][0]["id"]
    today.set("2027-03-01")
    m.record_reading(x["meter"], 1540, on="2027-03-01")
    assert m.work_order(wo)["visits_missed"] == 2  # 500 and 1,000 h; 1,500 h has until 1,550
    m.record_reading(x["meter"], 1551, on="2027-03-01")
    assert m.work_order(wo)["visits_missed"] == 3


def test_hours_run_while_paused_do_not_make_it_late(m, today):
    x = _pump(m)
    wo = m.generate(40)["work_orders"][0]["id"]
    today.set("2027-01-12")
    m.record_reading(x["meter"], 500, on="2027-01-12")
    m.pause_package(x["pkg"], "Waiting for the filters", until="2027-01-22")
    today.set("2027-01-20")
    m.record_reading(x["meter"], 600, on="2027-01-20")
    assert m.work_order(wo)["late"] is False  # paused
    today.set("2027-01-22")
    m.record_reading(x["meter"], 620, on="2027-01-22")
    got = m.work_order(wo)
    assert got["late"] is False and got["by_meter"]["late_after"] == 670  # 120 h of it were run while paused
    today.set("2027-01-25")
    m.record_reading(x["meter"], 671, on="2027-01-25")
    assert m.work_order(wo)["late"] is True


def test_a_visit_not_raised_yet_waits_out_its_tolerance_in_hours(m, today):
    x = _pump(m)
    today.set("2027-01-14")
    m.record_reading(x["meter"], 520, on="2027-01-14")
    for day in ("2027-01-14", "2027-01-20"):  # reached on the reading of the 14th; no reading since
        today.set(day)
        got = m.package(x["pkg"])
        assert (got["next_visit"], got["next_visit_hours"]) == ("2027-01-14", 500)
        view = _view(m, x["oil"])
        assert view["next_due"] == "2027-01-14" and view["overdue"] is False and view["due_at_reading"] == 500
    raised = m.raise_package_visit(x["pkg"])["work_order"]
    assert raised["due"] == "2027-01-14" and raised["late"] is False


def test_past_its_tolerance_before_anything_was_raised_it_is_late(m, today):
    x = _pump(m)
    today.set("2027-01-16")
    m.record_reading(x["meter"], 560, on="2027-01-16")
    assert m.package(x["pkg"])["next_visit_hours"] == 500  # due on the day it was reached
    today.set("2027-01-17")
    got = m.package(x["pkg"])
    assert got["next_visit_hours"] == 500 and got["owed_visit"]["late"] is True
    assert got["owed_visit"]["by_meter"]["over"] == 10


def test_with_no_tolerance_a_visit_not_raised_is_late_from_the_next_day(m, today):
    x = _pump(m, None)
    today.set("2027-01-14")
    m.record_reading(x["meter"], 520, on="2027-01-14")
    got = m.package(x["pkg"])
    assert got["next_visit_hours"] == 500 and got["owed_visit"] is None
    today.set("2027-01-15")
    got = m.package(x["pkg"])
    assert got["next_visit_hours"] == 500
    assert got["owed_visit"]["late"] is True and got["owed_visit"]["days_late"] == 1


@pytest.mark.parametrize("tolerance, unit, late", [(None, None, True), (1, "days", True), (3, "days", False)])
def test_packages_with_no_tolerance_or_one_in_days_go_by_dates_as_before(m, today, tolerance, unit, late):
    x = _pump(m, tolerance, unit)
    wo = m.generate(40)["work_orders"][0]["id"]
    today.set("2027-01-14")
    m.record_reading(x["meter"], 520, on="2027-01-14")
    got = m.work_order(wo)
    assert got["late"] is late and "by_meter" not in got
    assert m.package(x["pkg"])["open_work_order"]["by_meter"] is None


def test_a_calendar_package_keeps_an_hours_tolerance_without_using_it(m, today):
    p = m.create_position("Pump")["id"]
    t = m.create_task(p, "Check", 1, "months")["id"]
    pkg = m.create_package("Monthly", position_id=p, every=1, unit="months", tolerance=8, tolerance_unit="hours",
                           tasks=[t])
    assert pkg["tolerance"] == {"amount": 8, "unit": "hours", "enforced": False}
    assert m.package(_pump(m)["pkg"])["tolerance"]["enforced"] is True


# ---- a line left off a visit ---------------------------------------------------------------

def _monthly(m, **kw):
    p = m.create_position("Pump")["id"]
    a, b = (m.create_task(p, name, 1, "months")["id"] for name in ("Grease the bearings", "Check the guard"))
    pkg = m.create_package("Monthly round", position_id=p, every=1, unit="months", day=15, tasks=[a, b], **kw)["id"]
    return {"p": p, "a": a, "b": b, "pkg": pkg}


def _visit(m, x, *, leave_off):
    wo = m.raise_package_visit(x["pkg"])["work_order"]
    for key in ("a", "b"):
        if key not in leave_off:
            m.mark_line(wo["id"], x[key], "done")
    m.close_work_order(wo["id"], not_done=[{"task_id": x[k], "reason": "no access"} for k in leave_off])
    return wo


def test_a_line_left_off_keeps_its_date_and_is_late_once_the_tolerance_passes(m, today):
    x = _monthly(m, tolerance=2)
    today.set("2027-01-15")
    wo = _visit(m, x, leave_off=["b"])

    view = _view(m, x["b"])
    assert view["next_due"] == "2027-01-15" and view["overdue"] is False  # 17 Jan is still on time
    assert view["left_off"] == {"visit_on": "2027-01-15", "reason": "no access", "late": False, "days_late": 0,
                                "work_order": {"id": wo["id"], "number": wo["number"]}}
    assert view["next"]["on"] == "2027-01-15"
    assert view["next"]["basis"] == "Left off the visit of 15 Jan 2027: it goes on the visit of 15 Feb 2027"
    assert view["scheduled_due"] == "2027-02-15"  # forecasts go by the visit it's on next, as before
    done = _view(m, x["a"])
    assert done["next_due"] == "2027-02-15" and done.get("left_off") is None

    today.set("2027-01-17")
    assert _view(m, x["b"])["overdue"] is False
    today.set("2027-01-18")
    view = _view(m, x["b"])
    assert view["overdue"] is True and view["left_off"]["days_late"] == 1 and view["next_due"] == "2027-01-15"
    row = next(r for r in m.package(x["pkg"])["tasks"] if r["task_id"] == x["b"])
    assert row["owed"] is True and row["overdue"] is True and row["left_off"]["visit_on"] == "2027-01-15"
    # The package itself isn't late: its next visit is as it was, with the line on it.
    pkg = m.package(x["pkg"])
    assert pkg["next_visit"] == "2027-02-15" and x["b"] in pkg["next_visits"][0]["task_ids"]
    _same_after_rebuild(m)


def test_it_counts_once_until_and_after_the_next_work_order(m, today):
    x = _monthly(m)
    today.set("2027-01-15")
    _visit(m, x, leave_off=["b"])
    today.set("2027-01-20")

    def counts():
        return m.late_counts(m.work_orders("open"), m.due_tasks(30))

    assert counts() == {"work_orders_late": 0, "tasks_overdue_without_work_order": 1}
    tree = next(r for r in m.tree_rows()["positions"] if r["id"] == x["p"])
    assert tree["status"]["overdue"] == 1 and tree["status"]["next_due"] == "2027-01-15"

    today.set("2027-02-10")
    wo = m.raise_package_visit(x["pkg"])["work_order"]
    assert {line["task_id"] for line in wo["lines"]} == {x["a"], x["b"]}
    view = _view(m, x["b"])
    assert view["next_due"] == "2027-01-15" and view["overdue"] is True
    assert view["next"]["basis"] == f"Left off the visit of 15 Jan 2027: on work order #{wo['number']} now"
    # It's on an open work order: the counts leave it to that, late or not.
    assert counts() == {"work_orders_late": 0, "tasks_overdue_without_work_order": 0}
    today.set("2027-02-20")
    assert counts() == {"work_orders_late": 1, "tasks_overdue_without_work_order": 0}


def test_left_off_twice_it_is_still_due_from_the_first_visit(m, today):
    x = _monthly(m)
    today.set("2027-01-15")
    _visit(m, x, leave_off=["b"])
    today.set("2027-02-15")
    _visit(m, x, leave_off=["b"])
    today.set("2027-02-16")
    view = _view(m, x["b"])
    assert view["next_due"] == "2027-01-15" and view["left_off"]["days_late"] == 32


def test_done_on_the_next_visit_or_on_its_own_job_it_is_on_the_packages_dates_again(m, today):
    x = _monthly(m)
    today.set("2027-01-15")
    _visit(m, x, leave_off=["b"])
    today.set("2027-01-20")
    own = m.open_work_order(x["p"], "Check the guard", type="preventive", task_id=x["b"], due="2027-01-22")
    assert _view(m, x["b"])["overdue"] is True
    m.close_work_order(own["id"])
    view = _view(m, x["b"])
    assert view.get("left_off") is None and view["overdue"] is False and view["next_due"] == "2027-02-15"
    _same_after_rebuild(m)


def test_a_left_off_line_by_hours_is_late_by_its_readings(m, today):
    x = _pump(m)
    today.set("2027-01-12")
    m.record_reading(x["meter"], 500, on="2027-01-12")
    wo = m.raise_package_visit(x["pkg"])["work_order"]
    m.close_work_order(wo["id"], not_done=[{"task_id": x["oil"], "reason": "no oil"}])
    today.set("2027-01-14")
    m.record_reading(x["meter"], 545, on="2027-01-14")
    assert _view(m, x["oil"])["overdue"] is False
    today.set("2027-01-15")
    m.record_reading(x["meter"], 555, on="2027-01-15")
    view = _view(m, x["oil"])
    assert view["overdue"] is True and view["next_due"] == wo["due"]


def test_paused_or_out_of_service_a_left_off_line_is_not_late(m, today):
    x = _monthly(m)
    today.set("2027-01-15")
    _visit(m, x, leave_off=["b"])
    today.set("2027-01-16")
    m.pause_package(x["pkg"], "Shut for the summer", until="2027-02-01")
    today.set("2027-01-25")
    assert _view(m, x["b"])["overdue"] is False
    m.resume_package(x["pkg"])
    m.take_out_of_service(x["p"], "Being rebuilt", until="2027-03-01")
    assert _view(m, x["b"])["overdue"] is False


# ---- a visit a long way off ----------------------------------------------------------------

def test_a_visit_more_than_a_year_off_has_its_date(m, today):
    p = m.create_position("Tank")["id"]
    t = m.create_task(p, "Inspect inside", 5, "years")["id"]
    pkg = m.create_package("5-yearly", position_id=p, every=5, unit="years", tasks=[t])["id"]
    wo = m.raise_package_visit(pkg)["work_order"]
    m.mark_line(wo["id"], t, "done")
    m.close_work_order(wo["id"])
    view = _view(m, t)
    assert view["next_due"] == view["scheduled_due"] == "2031-12-23" == m.package(pkg)["next_visit"]
    assert [v["on"] for v in m.package(pkg)["next_visits"]] == ["2031-12-23"]
