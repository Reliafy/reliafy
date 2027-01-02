"""Reliafy Maintenance: a work package's visit that has passed stays owed until it's dealt with
(backend/maintenance/visits_owed.py). All synthetic data."""

from datetime import date, datetime, time, timedelta, timezone

import pytest

from backend import config
from backend.maintenance import service
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore


@pytest.fixture()
def today(monkeypatch):
    class Clock:
        day = date(2026, 9, 1)

        read = staticmethod(lambda: None)  # a new day is a new read: what one read worked out is let go

        def set(self, text):
            self.day = date.fromisoformat(text)
            self.read()

    clock = Clock()
    monkeypatch.setattr(service.time_zones, "today", lambda name=None: clock.day)
    monkeypatch.setattr(service.time_zones, "now", lambda: datetime.combine(clock.day, time(12), tzinfo=timezone.utc))
    return clock


@pytest.fixture()
def m(today):
    out = Maintenance(GraphStore(":memory:", PROJECTORS), "user-vo", "tester")
    today.read = out._memo.clear
    return out


def _same_after_rebuild(m, *packages):
    """The rebuilt graph is the live one, and gives the same answers."""
    m._memo.clear()
    before, answers = m.s.snapshot(), [m.package(p) for p in packages]
    m.s.rebuild()
    m._memo.clear()
    assert m.s.snapshot() == before and [m.package(p) for p in packages] == answers


def _hours(m, wo):
    """The reading a work order's visit is for."""
    return m.s.node(m.org, wo["id"])["visit_hours"]


def _view(m, task_id):
    return m._task_view(m.s.node(m.org, task_id))


def _mower(m, today, *, every=500, tasks=(("Service", 500),), read_on="2026-11-22", **kw):
    """A mower at 420 h on 22 Nov 2026, serviced every 500 h from 0."""
    today.set("2026-11-22")
    p = m.create_position("Mower")["id"]
    meter = m.add_point(p, "Hours", kind="counter", unit="hours")["id"]
    if read_on == "2026-11-22":
        m.record_reading(meter, 419, on="2026-11-01")
    m.record_reading(meter, 420, on=read_on)
    ids = [m.create_task(p, name, n, "hours")["id"] for name, n in tasks]
    members = [i if n == every else {"task_id": i, "visit_rule": "nth", "every_nth": n // every}
               for i, (_, n) in zip(ids, tasks)]
    if kw.get("tolerance"):
        kw["tolerance_unit"] = "hours"
    pkg = m.create_package("Service", position_id=p, every=every, unit="hours", anchor_reading=0, tasks=members,
                           **kw)["id"]
    return {"p": p, "meter": meter, "tasks": ids, "pkg": pkg}


def _pump(m, *, every=1, day=10, tasks=("Grease",), **kw):
    """A package every month on the 10th, made on the clock's day (1 Sep 2026)."""
    p = m.create_position("Pump")["id"]
    ids = [m.create_task(p, name, every, "months")["id"] for name in tasks]
    pkg = m.create_package("Monthly", position_id=p, every=every, unit="months", day=day, tasks=ids, **kw)["id"]
    return {"p": p, "tasks": ids, "pkg": pkg}


def _daily_run(m, today, start, end):
    """The daily run each day from ``start`` to ``end``: the work orders it raised."""
    out, day = [], date.fromisoformat(start)
    while day <= date.fromisoformat(end):
        today.set(day.isoformat())
        out += [(day.isoformat(), w["visit_on"]) for w in m.generate(14)["work_orders"]]
        day += timedelta(days=1)
    return out


def _close(m, wo_id, **kw):
    for line in m.work_order(wo_id)["lines"]:
        m.mark_line(wo_id, line["task_id"], "done")
    return m.close_work_order(wo_id, **kw)


# ---- found out late ------------------------------------------------------------------------

@pytest.mark.parametrize("window, late, over", [(None, True, None), (50, True, 10), (200, False, None)])
def test_a_reading_typed_in_days_after_still_raises_the_visit_it_reached(m, today, window, late, over):
    x = _mower(m, today, **({"tolerance": window} if window else {}))
    assert _daily_run(m, today, "2026-11-22", "2026-12-22") == []  # 500 h is a long way off at an hour or so a month
    today.set("2026-12-23")
    m.record_reading(x["meter"], 560, on="2026-12-20")
    got = m.package(x["pkg"])
    assert (got["next_visit"], got["next_visit_hours"]) == ("2026-12-20", 500)
    owed = got["owed_visit"]
    assert owed["visit_on"] == "2026-12-20" and owed["hours"] == 500 and owed["late"] is late
    assert (owed["by_meter"] or {}).get("over") == (over if window != 200 else 0)
    assert owed["days_late"] == 3 if window is None else True
    _same_after_rebuild(m, x["pkg"])

    [wo] = m.generate(14)["work_orders"]
    wo = m.work_order(wo["id"])
    assert (wo["visit_on"], _hours(m, wo), wo["late"]) == ("2026-12-20", 500, late)
    assert m.generate(14)["work_orders"] == []
    _close(m, wo["id"])
    after = m.package(x["pkg"])
    assert after["next_visit_hours"] == 1000 and after["owed_visit"] is None
    _same_after_rebuild(m, x["pkg"])


@pytest.mark.parametrize("window, days_late", [(None, 13), (7, 6)])
def test_a_visit_that_passed_while_the_daily_run_was_down_is_raised_when_it_is_back(m, today, window, days_late):
    x = _pump(m, every=6, day=None, anchor="2026-12-10", **({"tolerance": window} if window else {}))
    today.set("2026-12-23")
    got = m.package(x["pkg"])
    assert got["next_visit"] == "2026-12-10" and got["owed_visit"] == {
        "visit_on": "2026-12-10", "hours": None, "by_meter": None, "late": True, "days_late": days_late,
        "visits_missed": 1, "on_time_until": "2026-12-17" if window else "2026-12-10"}
    [wo] = m.generate(14)["work_orders"]
    assert wo["visit_on"] == "2026-12-10" and wo["days_late"] == days_late
    _close(m, wo["id"])
    assert m.package(x["pkg"])["next_visit"] == "2027-06-10"
    _same_after_rebuild(m, x["pkg"])


def test_inside_its_window_it_is_next_and_not_late(m, today):
    x = _pump(m, tolerance=7)
    today.set("2026-09-17")
    got = m.package(x["pkg"])
    assert got["next_visit"] == "2026-09-10" and got["owed_visit"]["late"] is False
    assert got["next"]["overdue"] is False and _view(m, x["tasks"][0])["overdue"] is False
    today.set("2026-09-18")
    assert m.package(x["pkg"])["owed_visit"]["days_late"] == 1


# ---- several passed: one job ---------------------------------------------------------------

def test_missed_three_times_it_is_one_job_and_shows_late_everywhere(m, today):
    x = _pump(m)
    today.set("2026-11-15")
    got = m.package(x["pkg"])
    assert got["next_visit"] == "2026-09-10"
    assert (got["owed_visit"]["days_late"], got["owed_visit"]["visits_missed"]) == (66, 3)
    assert got["next"] == {"on": "2026-09-10", "at_reading": None, "unit": None, "why": None, "overdue": True,
                           "basis": "Still to do: no work order was raised for it. 3 visits missed"}
    # Its page lists one job still to do, then the visits to come.
    assert [v["on"] for v in got["next_visits"]] == ["2026-09-10", "2026-12-10", "2027-01-10", "2027-02-10",
                                                     "2027-03-10", "2027-04-10"]
    assert got["next_visits"][0]["owed"] is True and got["next_visits"][0]["late"] is True
    # The task, the Explorer's tree, Due soon, Home's count and the packages list.
    view = _view(m, x["tasks"][0])
    assert view["next_due"] == "2026-09-10" and view["overdue"] is True and view["next"]["overdue"] is True
    assert view["package"]["owed_visit"]["visits_missed"] == 3
    row = next(r for r in m.tree_rows()["positions"] if r["id"] == x["p"])
    assert row["status"]["overdue"] == 1 and row["status"]["next_due"] == "2026-09-10"
    assert [t["id"] for t in m.due_tasks(30) if t["overdue"]] == x["tasks"]
    assert m.late_counts(m.work_orders("open"), m.due_tasks(30)) == {
        "work_orders_late": 0, "tasks_overdue_without_work_order": 1}
    assert m.packages()["late"] == 1 and m.packages_due(0) == 1
    [listed] = m.task_table(position_id=x["p"])["tasks"]
    assert listed["package"]["owed_visit"]["visits_missed"] == 3 and listed["next"]["overdue"] is True

    made = m.generate(30)
    assert [w["visit_on"] for w in made["work_orders"]] == ["2026-09-10"]
    wo = m.work_order(made["work_orders"][0]["id"])
    assert (wo["days_late"], wo["visits_missed"], len(wo["lines"])) == (66, 3, 1)
    assert m.generate(30)["work_orders"] == []
    assert m.packages()["late"] == 1 and m.package(x["pkg"])["owed_visit"] is None
    _close(m, wo["id"])
    assert m.package(x["pkg"])["next_visit"] == "2026-12-10" and m.packages()["late"] == 0
    _same_after_rebuild(m, x["pkg"])


def test_the_one_job_has_the_lines_of_the_later_visits_too(m, today):
    x = _pump(m)
    second = m.create_task(x["p"], "Change the filter", 2, "months")["id"]
    m.add_package_task(x["pkg"], second, visit_rule="nth", every_nth=2)
    layer = m.create_package("Every 3 months", parent_id=x["pkg"], every=3, unit="months", day=10,
                             anchor="2026-11-10", tasks=[m.create_task(x["p"], "Check the seal", 3, "months")["id"]])
    today.set("2026-11-15")
    got = m.package(x["pkg"])
    assert got["next_visits"][0]["tasks"] == 3 and got["next_visits"][1]["on"] == "2026-12-10"
    seal = _view(m, layer["tasks"][0]["task_id"])
    assert seal["next_due"] == "2026-11-10" and seal["overdue"] is True
    raised = m.raise_package_visit(x["pkg"])
    assert raised["raised"] is True and raised["work_order"]["visit_on"] == "2026-09-10"
    assert {line["name"] for line in raised["work_order"]["lines"]} == {"Grease", "Change the filter", "Check the seal"}
    assert len(m.work_orders("open")) == 1 and raised["work_order"]["covers_to"] == "2026-11-10"
    _same_after_rebuild(m, x["pkg"])


def test_one_reading_past_two_visits_is_one_job_with_both_their_tasks(m, today):
    x = _mower(m, today, tasks=(("Service", 500), ("Change the belts", 1000)), tolerance=50)
    today.set("2026-12-23")
    m.record_reading(x["meter"], 1040, on="2026-12-20")
    got = m.package(x["pkg"])
    assert got["owed_visit"]["hours"] == 500 and got["owed_visit"]["by_meter"]["over"] == 490
    [wo] = m.generate(14)["work_orders"]
    wo = m.work_order(wo["id"])
    assert _hours(m, wo) == 500 and wo["visit_number"] == 2
    assert {line["name"] for line in wo["lines"]} == {"Service", "Change the belts"}
    _close(m, wo["id"])
    assert m.package(x["pkg"])["next_visit_hours"] == 1500


# ---- dealt with ----------------------------------------------------------------------------

def test_done_on_a_job_of_its_own_the_visit_is_dealt_with(m, today):
    x = _pump(m, tasks=("Grease", "Check the guard"))
    today.set("2026-09-20")
    a, b = x["tasks"]
    own = m.open_work_order(x["p"], "Grease", type="preventive", task_id=a, due="2026-09-20")
    m.close_work_order(own["id"])
    # The other one is still owed, on its own.
    assert m.package(x["pkg"])["next_visit"] == "2026-09-10"
    assert _view(m, a)["next_due"] == "2026-10-10" and _view(m, a)["overdue"] is False
    assert _view(m, b)["overdue"] is True
    own = m.open_work_order(x["p"], "Check the guard", type="preventive", task_id=b, due="2026-09-20")
    m.close_work_order(own["id"])
    got = m.package(x["pkg"])
    assert got["next_visit"] == "2026-10-10" and got["owed_visit"] is None
    _same_after_rebuild(m, x["pkg"])


def test_only_the_tasks_still_owed_go_on_the_job(m, today):
    x = _pump(m, tasks=("Grease", "Check the guard"))
    today.set("2026-09-20")
    own = m.open_work_order(x["p"], "Grease", type="preventive", task_id=x["tasks"][0], due="2026-09-20")
    m.close_work_order(own["id"])
    wo = m.raise_package_visit(x["pkg"])["work_order"]
    assert [line["name"] for line in wo["lines"]] == ["Check the guard"]


def test_a_visit_that_passed_while_the_last_job_was_open_is_covered_by_it(m, today):
    x = _pump(m)
    today.set("2026-09-10")
    wo = m.raise_package_visit(x["pkg"])["work_order"]
    today.set("2026-11-15")
    _close(m, wo["id"])
    got = m.package(x["pkg"])
    assert got["next_visit"] == "2026-12-10" and got["owed_visit"] is None


def test_a_cancelled_job_leaves_its_visit_owed(m, today):
    x = _pump(m)
    today.set("2026-09-10")
    wo = m.raise_package_visit(x["pkg"])["work_order"]
    today.set("2026-09-15")
    m.cancel_work_order(wo["id"], "raised twice")
    got = m.package(x["pkg"])
    assert got["next_visit"] == "2026-09-10" and got["owed_visit"]["days_late"] == 5


def test_a_closed_job_with_an_earlier_date_leaves_the_visits_since(m, today):
    x = _pump(m)
    today.set("2026-09-10")
    wo = m.raise_package_visit(x["pkg"])["work_order"]
    today.set("2026-10-20")
    _close(m, wo["id"], on="2026-09-11")
    assert m.package(x["pkg"])["next_visit"] == "2026-10-10"


def test_visits_settled_one_at_a_time_are_passed_over(m, today, monkeypatch):
    # The way in for a visit skipped with a reason: a day, or by operating hours a reading.
    x = _pump(m)
    today.set("2026-11-15")
    dealt = type(m)._visits_dealt_with

    def with_one(self, root, last):
        out = dealt(self, root, last)
        out.visits.add("2026-09-10")
        return out

    monkeypatch.setattr(type(m), "_visits_dealt_with", with_one)
    m._memo.clear()
    got = m.package(x["pkg"])
    assert got["next_visit"] == "2026-10-10" and got["owed_visit"]["visits_missed"] == 2


# ---- by operating hours, dealt with --------------------------------------------------------

def test_a_service_done_a_little_early_by_its_meter_does_not_come_round_again(m, today):
    x = _mower(m, today)
    today.set("2026-12-20")
    m.record_reading(x["meter"], 490, on="2026-12-20")
    wo = m.raise_package_visit(x["pkg"])["work_order"]
    assert _hours(m, wo) == 500 and wo["visit_on"] == "2026-12-26"  # expected on 26 Dec
    _close(m, wo["id"])
    today.set("2027-01-05")
    m.record_reading(x["meter"], 501, on="2027-01-05")  # later than expected
    got = m.package(x["pkg"])
    assert got["next_visit_hours"] == 1000 and got["owed_visit"] is None


def test_a_service_done_between_two_readings_does_not_come_round_again(m, today):
    # The meter is read every Monday, 100 h apart, and nobody types a reading in at the service.
    today.set("2026-11-23")
    p = m.create_position("Compressor")["id"]
    meter = m.add_point(p, "Hours", kind="counter", unit="hours")["id"]
    for on, value in (("2026-11-23", 143), ("2026-11-30", 243), ("2026-12-07", 343), ("2026-12-14", 443)):
        today.set(on)
        m.record_reading(meter, value, on=on)
    t = m.create_task(p, "Service", 500, "hours")["id"]
    pkg = m.create_package("Service", position_id=p, every=500, unit="hours", anchor_reading=0, tasks=[t])["id"]
    today.set("2026-12-17")
    wo = m.raise_package_visit(pkg)["work_order"]
    assert _hours(m, wo) == 500 and wo["visit_on"] == "2026-12-17"
    _close(m, wo["id"])
    assert m.package(pkg)["next_visit_hours"] == 1000
    # Monday's reading is the first to say it's past 450 h, a tenth short of the service. It was by the Thursday.
    today.set("2026-12-21")
    m.record_reading(meter, 543, on="2026-12-21")
    got = m.package(pkg)
    assert got["next_visit_hours"] == 1000 and got["owed_visit"] is None
    assert m.generate(14)["work_orders"] == []
    _same_after_rebuild(m, pkg)


def test_done_well_short_of_its_reading_the_visit_is_still_to_come(m, today):
    # One reading, so it's assumed to run all day: 500 h on 25 Nov. It hardly ran at all.
    x = _mower(m, today, read_on="2026-11-21")
    today.set("2026-11-25")
    wo = m.raise_package_visit(x["pkg"])["work_order"]
    _close(m, wo["id"])
    m.record_reading(x["meter"], 422, on="2026-11-25")
    assert _hours(m, wo) == 500 and m.package(x["pkg"])["next_visit_hours"] == 500
    today.set("2026-12-30")
    m.record_reading(x["meter"], 510, on="2026-12-30")
    assert m.package(x["pkg"])["next_visit"] == "2026-12-30"


def test_a_visit_reached_sooner_than_expected_is_not_covered_by_the_last_job(m, today):
    today.set("2026-11-22")
    p = m.create_position("Mower")["id"]
    meter = m.add_point(p, "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 0, on="2026-11-02")
    m.record_reading(meter, 10, on="2026-11-22")
    t = m.create_task(p, "Grease", 25, "hours")["id"]
    pkg = m.create_package("Grease", position_id=p, every=25, unit="hours", anchor_reading=0, tasks=[t])["id"]
    wo = m.raise_package_visit(pkg)["work_order"]
    assert _hours(m, wo) == 25 and wo["visit_on"] == "2026-12-22"
    today.set("2026-11-24")
    _close(m, wo["id"])
    # It then ran all day: 50 h was passed well before the day the last job was expected on.
    today.set("2026-11-28")
    m.record_reading(meter, 51, on="2026-11-26")
    assert m.package(pkg)["owed_visit"]["hours"] == 50


# ---- with nothing to date it by ------------------------------------------------------------

def test_assumed_to_run_all_day_its_visit_is_not_lost_once_a_reading_comes_in(m, today):
    # One reading, a month old: assumed to run all day, 500 h passed before the package was made.
    x = _mower(m, today, read_on="2026-10-22")
    assert m.package(x["pkg"])["cadence"]["by_hours"]["basis"]["kind"] == "continuous"
    assert m.package(x["pkg"])["next_visit_hours"] == 1500  # its dates are as they were
    today.set("2026-12-23")
    m.record_reading(x["meter"], 560, on="2026-12-20")
    got = m.package(x["pkg"])
    assert got["next_visit_hours"] == 500 and got["owed_visit"]["days_late"] == 3
    [wo] = m.generate(14)["work_orders"]
    assert _hours(m, wo) == 500
    _same_after_rebuild(m, x["pkg"])


def test_a_job_raised_for_a_later_visit_on_an_assumed_date_is_late_for_the_first(m, today):
    x = _mower(m, today, read_on="2026-10-22", tolerance=50)
    [wo] = m.generate(14)["work_orders"]
    assert _hours(m, wo) == 1500
    today.set("2026-12-23")
    m.record_reading(x["meter"], 560, on="2026-12-20")
    got = m.work_order(wo["id"])
    assert got["late"] is True and got["by_meter"]["due_at"] == 500 and got["by_meter"]["over"] == 10
    _close(m, wo["id"])
    assert m.package(x["pkg"])["next_visit_hours"] == 1000


# ---- never owed ----------------------------------------------------------------------------

def test_visits_before_the_package_was_made_are_not_owed(m, today):
    today.set("2026-12-23")
    x = _pump(m, anchor="2026-06-10")
    got = m.package(x["pkg"])
    assert got["next_visit"] == "2027-01-10" and got["owed_visit"] is None
    today.set("2027-01-12")
    assert m.package(x["pkg"])["next_visit"] == "2027-01-10"
    assert m.package(x["pkg"])["owed_visit"]["visits_missed"] == 1


def test_nor_those_before_its_timing_last_changed(m, today):
    x = _pump(m)
    today.set("2026-11-15")
    m.update_package(x["pkg"], name="Monthly round", tolerance=2)  # not its timing
    assert m.package(x["pkg"])["next_visit"] == "2026-09-10"
    m.update_package(x["pkg"], day=20)
    got = m.package(x["pkg"])
    assert got["next_visit"] == "2026-11-20" and got["owed_visit"] is None
    today.set("2026-11-25")
    assert m.package(x["pkg"])["owed_visit"]["visit_on"] == "2026-11-20"
    _same_after_rebuild(m, x["pkg"])


def test_nor_those_before_it_was_started_again(m, today):
    x = _pump(m)
    today.set("2026-11-15")
    m.retire_package(x["pkg"], "not needed")
    today.set("2026-12-15")
    m.restore_package(x["pkg"])
    got = m.package(x["pkg"])
    assert got["next_visit"] == "2027-01-10" and got["owed_visit"] is None
    y = _pump(m)
    today.set("2027-02-15")
    m.update_package(y["pkg"], anchor="2027-02-15")
    assert m.package(y["pkg"])["next_visit"] == "2027-03-10"
    _same_after_rebuild(m, x["pkg"], y["pkg"])


def test_a_task_that_starts_again_with_a_new_item_is_owed_nothing_from_before(m, today):
    x = _pump(m)
    m.set_task_on_replace(x["tasks"][0], "restart")
    today.set("2026-11-15")
    assert m.package(x["pkg"])["owed_visit"]["visits_missed"] == 3
    item = m.create_item("Seal", serial="S-1")["id"]
    m.fit(x["p"], item_id=item)
    got = m.package(x["pkg"])
    assert got["next_visit"] == "2026-12-10" and got["owed_visit"] is None
    # Kept through a replacement (what a packaged task does), it's still owed.
    today.set("2026-09-01")
    kept = _pump(m)
    today.set("2026-11-15")
    m.fit(kept["p"], item_id=m.create_item("Seal", serial="S-2")["id"])
    assert m.package(kept["pkg"])["next_visit"] == "2026-09-10"
    _same_after_rebuild(m, x["pkg"], kept["pkg"])


def test_nor_one_inside_a_pause_and_one_before_it_still_is(m, today):
    x = _pump(m)
    today.set("2026-09-05")
    m.pause_package(x["pkg"], "Shut", until="2026-09-20", full_visit=False)
    today.set("2026-09-25")
    assert m.package(x["pkg"])["next_visit"] == "2026-10-10"
    today.set("2026-10-15")
    m.pause_package(x["pkg"], "Shut again", until="2026-11-20", full_visit=False)
    today.set("2026-11-15")  # held while it's paused
    assert m.package(x["pkg"])["owed_visit"] is None and m.generate(3)["work_orders"] == []
    assert _view(m, x["tasks"][0])["overdue"] is False
    today.set("2026-11-25")  # back: 10 Oct had passed before it was paused, 10 Nov was inside it
    got = m.package(x["pkg"])
    assert got["next_visit"] == "2026-10-10" and got["owed_visit"]["visits_missed"] == 1
    assert got["owed_visit"]["days_late"] == 5 + 5  # the days it was paused don't count
    _same_after_rebuild(m, x["pkg"])


def test_nor_one_out_of_season(m, today):
    x = _pump(m, season={"months": [9, 10, 12]})
    today.set("2026-09-11")
    _close(m, m.raise_package_visit(x["pkg"])["work_order"]["id"])
    today.set("2026-10-10")
    _close(m, m.raise_package_visit(x["pkg"])["work_order"]["id"])
    today.set("2026-11-20")
    got = m.package(x["pkg"])
    assert got["next_visit"] == "2026-12-10" and got["owed_visit"] is None
    today.set("2026-12-12")
    got = m.package(x["pkg"])
    assert got["owed_visit"]["visit_on"] == "2026-12-10" and got["owed_visit"]["visits_missed"] == 1


def test_nor_one_while_its_equipment_was_out_of_service(m, today):
    x = _pump(m)
    today.set("2026-09-05")
    m.take_out_of_service(x["p"], "Being rebuilt")
    today.set("2026-09-20")
    m.return_to_service(x["p"])
    got = m.package(x["pkg"])
    assert got["next_visit"] == "2026-10-10" and got["owed_visit"] is None
    today.set("2026-10-15")
    assert m.package(x["pkg"])["owed_visit"]["visit_on"] == "2026-10-10"
    # Out now: nothing to do until it's back, and then 10 Oct is still owed.
    m.take_out_of_service(x["p"], "Being rebuilt again", until="2026-11-20")
    assert m.package(x["pkg"])["owed_visit"] is None and _view(m, x["tasks"][0])["overdue"] is False
    today.set("2026-11-25")
    got = m.package(x["pkg"])
    assert got["next_visit"] == "2026-10-10" and got["owed_visit"]["visits_missed"] == 1  # not 10 Nov
    _same_after_rebuild(m, x["pkg"])


def test_a_task_that_joined_later_is_owed_only_the_visits_since(m, today):
    p = m.create_position("Pump")["id"]
    pkg = m.create_package("Monthly", position_id=p, every=1, unit="months", day=10)["id"]
    today.set("2026-11-15")
    late_comer = m.create_task(p, "Grease", 1, "months", last_done="2026-11-01")["id"]
    m.add_package_task(pkg, late_comer)
    got = m.package(pkg)
    assert got["next_visit"] == "2026-12-10" and got["owed_visit"] is None
    today.set("2026-12-20")
    assert m.package(pkg)["owed_visit"]["visits_missed"] == 1
    m.remove_package_task(pkg, late_comer)
    assert m.package(pkg)["owed_visit"] is None
    _same_after_rebuild(m, pkg)


# ---- what doesn't change -------------------------------------------------------------------

def test_with_work_orders_switched_off_it_is_passed_over_as_before(m, today, monkeypatch):
    x = _pump(m, tolerance=3)
    monkeypatch.setattr(config, "WORK_MANAGEMENT", False)
    today.set("2026-09-13")
    assert m.package(x["pkg"])["next_visit"] == "2026-09-10"
    today.set("2026-09-14")
    got = m.package(x["pkg"])
    assert got["next_visit"] == "2026-10-10" and got["owed_visit"] is None
    assert [v["on"] for v in got["next_visits"]][:2] == ["2026-10-10", "2026-11-10"]
    y = _mower(m, today)
    today.set("2026-12-23")
    m.record_reading(y["meter"], 560, on="2026-12-20")
    assert m.package(y["pkg"])["next_visit_hours"] == 1000


def test_counted_from_the_last_visit_it_waits_as_it_did_and_says_how_late(m, today):
    x = _pump(m, day=None, timing="from_last_visit")
    wo = m.raise_package_visit(x["pkg"])["work_order"]
    _close(m, wo["id"])
    today.set("2026-10-05")
    got = m.package(x["pkg"])
    assert got["next_visit"] == "2026-10-01" and got["owed_visit"]["days_late"] == 4
    assert m.packages()["late"] == 1


@pytest.mark.parametrize("day", ["2026-09-05", "2026-10-15", "2026-11-20"])
def test_a_forecast_counts_the_owed_visit_once(m, today, day):
    from backend.maintenance.position_forecast import position_forecast

    x = _pump(m)
    today.set(day)
    owed = m.package(x["pkg"])["owed_visit"]
    out = position_forecast(m, x["p"], x["p"], "month", 12)
    first, end = date.fromisoformat(day), date.fromisoformat(day).replace(year=2027).isoformat()
    coming = [d for d in (first.replace(year=y, month=n, day=10).isoformat() for y in (2026, 2027) for n in range(1, 13))
              if day <= d < end]
    assert (out["totals"]["tasks"], bool(owed)) == (len(coming) + bool(owed), day > "2026-09-10")


def test_a_class_forecast_counts_it_once_too(m, today):
    from backend.maintenance.forecast import _planned

    x = _pump(m)
    m.update_task(x["tasks"][0], outcome="fixed_interval")
    starts = ["2026-11-15", "2026-12-15", "2027-01-15"]
    today.set("2026-11-15")
    position = m.s.node(m.org, x["p"])
    assert _planned(m, [position], starts, "2027-02-15") == [2, 1, 1]  # the owed one, then 10 Dec, Jan and Feb
    m.raise_package_visit(x["pkg"])
    assert _planned(m, [position], starts, "2027-02-15") == [2, 1, 1]
