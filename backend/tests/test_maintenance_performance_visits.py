"""Reliafy Maintenance: whether each visit due in a period was on time (backend/maintenance/performance/visits.py),
with every figure worked by hand. All synthetic data."""

from datetime import date, datetime, time, timezone

import pytest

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
    out = Maintenance(GraphStore(":memory:", PROJECTORS), "user-perf", "tester")
    today.read = out._memo.clear
    return out


def _same_after_rebuild(m, **asked):
    before, answer = m.s.snapshot(), m.performance(**asked)
    m.s.rebuild()
    m._memo.clear()
    assert m.s.snapshot() == before and m.performance(**asked) == answer


def _visits(m, **asked):
    """{part: how many}, without the empty ones, checked against the list: each part's is as long as it says."""
    figure = m.performance(**asked)["figures"]["visits"]
    parts = {p["key"]: p["value"] for p in figure["parts"] if p["value"]}
    for p in figure["parts"]:
        got = m.performance_rows("visits", part=p["key"], **asked)
        assert got["total"] == p["value"] and got["adds"].get(p["key"], 0) == p["value"]
    return parts


def _row(m, due, **asked):
    [row] = [r for r in m.performance_rows("visits", **asked)["rows"] if r["due"] == due]
    return row


def _pump(m, *, every=1, day=10, name="Pump", **kw):
    """A package every month on the 10th, made on the clock's day (1 Sep 2026)."""
    p = m.create_position(name)["id"]
    task = m.create_task(p, "Grease", every, "months")["id"]
    pkg = m.create_package("Monthly", position_id=p, every=every, unit="months", day=day, tasks=[task], **kw)["id"]
    return {"p": p, "task": task, "pkg": pkg}


def _raise(m, today, x, day):
    today.set(day)
    return m.raise_package_visit(x["pkg"])["work_order"]["id"]


def _do(m, today, wo, day):
    today.set(day)
    for line in m.work_order(wo).get("lines") or []:
        m.mark_line(wo, line["task_id"], "done")
    m.close_work_order(wo)


# ---- the window as it was ----------------------------------------------------------------------

def test_a_visit_is_judged_by_the_window_it_had_not_the_one_set_since(m, today):
    x = _pump(m, tolerance=2)
    _do(m, today, _raise(m, today, x, "2026-09-10"), "2026-09-11")   # inside its 2 days
    _do(m, today, _raise(m, today, x, "2026-10-10"), "2026-10-15")   # its 2 days ended on the 12th
    today.set("2026-10-20")
    m.update_package(x["pkg"], tolerance=7)
    _do(m, today, _raise(m, today, x, "2026-11-10"), "2026-11-16")   # inside the 7 it has now
    today.set("2026-11-20")
    assert _visits(m) == {"on_time": 2, "late": 1}
    late = _row(m, "2026-10-10")
    assert (late["outcome"], late["until"], late["days_late"]) == ("late", "2026-10-12", 3)
    assert _row(m, "2026-11-10")["until"] == "2026-11-17"
    # The package's own history goes by the window it has now, as it always did.
    assert m.visit_history(x["pkg"])["late"] == 0
    _same_after_rebuild(m)


def test_a_window_narrowed_since_does_not_make_an_old_visit_late(m, today):
    x = _pump(m, tolerance=7)
    _do(m, today, _raise(m, today, x, "2026-09-10"), "2026-09-15")
    today.set("2026-09-20")
    m.update_package(x["pkg"], tolerance=0)
    assert _visits(m) == {"on_time": 1}
    m.update_package(x["pkg"], name="Monthly service")  # a change to something else keeps no window
    assert [w["until"] for w in m.s.node(m.org, x["pkg"])["windows"]] == ["2026-09-20"]
    _same_after_rebuild(m)


def test_days_a_package_was_paused_do_not_make_its_visit_late(m, today):
    x = _pump(m, tolerance=2)
    wo = _raise(m, today, x, "2026-09-10")
    today.set("2026-09-12")
    m.pause_package(x["pkg"], reason="Line down", until="2026-09-20")
    _do(m, today, wo, "2026-09-19")
    assert _visits(m) == {"on_time": 1}  # 13 to 19 September don't count


# ---- deferred and skipped ------------------------------------------------------------------------

def test_deferred_and_done_after_its_own_window_is_neither_on_time_nor_plain_late(m, today):
    a, b, c, d = (_pump(m, name=f"Pump {n}", tolerance=2) for n in "ABCD")
    jobs = [_raise(m, today, x, "2026-09-10") for x in (a, b, c, d)]
    for wo in jobs[:3]:
        m.defer_visit(wo, to="2026-09-20", reason="Waiting for a part")
    _do(m, today, jobs[0], "2026-09-12")  # deferred, and done inside its own window all the same
    _do(m, today, jobs[1], "2026-09-18")  # by its new date
    _do(m, today, jobs[3], "2026-09-18")  # nobody said anything
    _do(m, today, jobs[2], "2026-09-25")  # not by its new date either
    today.set("2026-09-26")
    assert _visits(m) == {"on_time": 1, "deferred": 2, "late": 1}
    figure = m.performance()["figures"]["visits"]
    assert figure["answer"] == "Not enough yet: 4 visits due, 1 on time. A percentage is given from 5."
    assert figure["share"] is None and figure["of"] == 4
    assert "Of the deferred, 1 missed its new date too." in figure["notes"]
    by_new = {r["work_order"]["id"]: r for r in m.performance_rows("visits", part="deferred")["rows"]}
    assert by_new[jobs[1]]["missed_new"] is False and by_new[jobs[2]]["missed_new"] is True
    assert by_new[jobs[1]]["text"] == "Deferred to 20 Sep 2026: Waiting for a part; on time until 12 Sep 2026"
    # The three deferred, with why, whatever came of them.
    deferred = m.performance()["figures"]["deferred"]
    assert deferred["reasons"] == [{"key": "waiting for a part", "reason": "Waiting for a part", "deferred": 3, "skipped": 0,
                                   "left_off": 0}]
    assert "1 was deferred and done inside the original window all the same, so on time." in deferred["notes"]
    assert m.performance_rows("deferred", key="waiting for a part")["total"] == 3
    _same_after_rebuild(m)


def test_a_visit_moved_before_its_job_was_raised_and_a_job_planned_for_another_day(m, today):
    """As the calendar moves them: a visit is deferred, with why; a job's planned day says nothing about its window."""
    moved, planned = _pump(m, name="Moved", tolerance=2), _pump(m, name="Planned", tolerance=2)
    today.set("2026-09-05")
    m.defer_visit(moved["pkg"], to="2026-09-20", reason="Two fitters away")
    wo = _raise(m, today, planned, "2026-09-10")
    m.plan_work_orders([wo], "2026-09-16")
    today.set("2026-09-13")
    # Both windows ended on the 12th.
    assert _visits(m) == {"deferred": 1, "late": 1}
    assert [r["work_order"] is None for r in m.performance_rows("visits", part="deferred")["rows"]] == [True]
    _do(m, today, wo, "2026-09-16")
    _do(m, today, _raise(m, today, moved, "2026-09-19"), "2026-09-19")
    assert _visits(m) == {"deferred": 1, "late": 1}
    [row] = m.performance_rows("visits", part="deferred")["rows"]
    assert (row["due"], row["done_on"], row["days_late"], row["missed_new"]) == ("2026-09-10", "2026-09-19", 7, False)
    _same_after_rebuild(m)


def test_deferring_one_visit_does_not_excuse_a_later_one_that_passed(m, today):
    x = _pump(m)
    wo = _raise(m, today, x, "2026-09-10")
    m.defer_visit(wo, to="2026-10-05", reason="Harvest")
    today.set("2026-11-15")
    # Only September's was deferred: October's and November's were simply missed.
    assert _visits(m) == {"deferred": 1, "late": 2}
    assert _row(m, "2026-11-10")["moved_to"] is None
    _do(m, today, wo, "2026-11-16")
    assert _visits(m) == {"deferred": 1, "late": 2}
    _same_after_rebuild(m)


def test_deferred_to_a_date_still_ahead_is_still_to_do_and_not_overdue_until_that_has_passed(m, today):
    # The same visit three ways: a package's with its job raised, a package's with none yet, and a task's own.
    job, none = _pump(m, name="Job", tolerance=2), _pump(m, name="None yet", tolerance=2)
    p = m.create_position("Fan")["id"]
    task = m.create_task(p, "Clean the fan", 1, "months", start="2026-09-10")["id"]
    wo = _raise(m, today, job, "2026-09-05")
    for x in (wo, none["pkg"], task):
        m.defer_visit(x, to="2026-09-30", reason="Harvest")

    def read(day):
        today.set(day)
        got = m.performance(start="2026-09-01")["figures"]
        home = m.late_counts(m.work_orders("open"), m.due_tasks(30))
        assert got["overdue"]["count"] == home["work_orders_late"] + home["tasks_overdue_without_work_order"]
        return _visits(m, start="2026-09-01"), got["overdue"]["count"], got["visits"]["notes"]

    assert read("2026-09-10")[:2] == ({"waiting": 3}, 0)
    # Its own window over, its new date to come: it can't be on time any more, and it isn't late work either.
    for day in ("2026-09-13", "2026-09-30"):
        visits, overdue, notes = read(day)
        assert (visits, overdue) == ({"deferred": 3}, 0), day
        assert notes == ["Of the deferred, 3 are still to do, and their new dates haven't passed."]
    [part] = [x for x in m.performance()["figures"]["visits"]["parts"] if x["key"] == "deferred"]
    assert part["label"] == "Deferred past its original window"  # done or not
    rows = m.performance_rows("visits", start="2026-09-01")["rows"]
    assert {(r["done_on"], r["moved_to"], r["missed_new"]) for r in rows} == {(None, "2026-09-30", False)}
    assert all(r["text"].startswith("Deferred to 30 Sep 2026: Harvest") for r in rows)
    # Its new date over too: overdue from here, and it says so.
    assert read("2026-10-01")[:2] == ({"deferred": 3}, 3)  # the days after its date were its original window's
    visits, overdue, notes = read("2026-10-08")
    assert (visits["deferred"], overdue) == (3, 3)
    assert "Of the deferred, 3 missed their new dates too." in notes and "still to do" not in " ".join(notes)
    _same_after_rebuild(m)


def test_a_skipped_visit_was_missed_and_each_one_passed_with_it(m, today):
    x = _pump(m)
    today.set("2026-11-15")  # 10 Sep, 10 Oct and 10 Nov have passed with no job
    assert _visits(m) == {"late": 3}
    assert {r["text"] for r in m.performance_rows("visits")["rows"]} == {
        "No job raised yet", "Passed with no job raised"}
    m.skip_visit(x["pkg"], reason="Pump out on loan", passed_too=True)
    assert _visits(m) == {"skipped": 3}
    assert _visits(m, start="2026-10-01", end="2026-10-31") == {"skipped": 1}
    assert _row(m, "2026-10-10")["reason"] == "Pump out on loan"
    assert m.performance()["figures"]["deferred"]["reasons"][0]["skipped"] == 3
    m.put_visit_back(x["pkg"])
    assert _visits(m) == {"late": 3}
    _same_after_rebuild(m)


def test_a_skipped_visit_whose_job_was_raised_is_counted_once(m, today):
    x = _pump(m)
    wo = _raise(m, today, x, "2026-09-10")
    m.skip_visit(wo, reason="Not needed")
    today.set("2026-09-15")
    assert _visits(m) == {"skipped": 1}
    assert _row(m, "2026-09-10")["work_order"]["id"] == wo


# ---- visits that passed while a job was open ------------------------------------------------------

def test_visits_that_passed_while_a_job_was_open_are_judged_by_the_day_it_was_closed(m, today):
    x = _pump(m, tolerance=10)
    wo = _raise(m, today, x, "2026-09-10")
    today.set("2026-11-15")
    # Open: September and October are late, November is still inside its 10 days.
    assert _visits(m) == {"late": 2, "waiting": 1}
    _do(m, today, wo, "2026-11-18")
    # Closed on 18 November: too late for 20 September and 20 October, in time for 20 November.
    assert _visits(m) == {"late": 2, "on_time": 1}
    rows = m.performance_rows("visits")["rows"]
    assert [(r["due"], r["outcome"], r["days_late"]) for r in rows] == [
        ("2026-11-10", "on_time", 0), ("2026-10-10", "late", 29), ("2026-09-10", "late", 59)]
    assert {r["work_order"]["id"] for r in rows} == {wo}
    _same_after_rebuild(m)


def test_a_job_from_before_the_dates_changed_counts_only_its_own_visit_and_says_so(m, today):
    x = _pump(m)
    wo = _raise(m, today, x, "2026-09-10")
    today.set("2026-11-15")
    m.update_package(x["pkg"], every=2, unit="weeks", weekday="monday", clear_pattern=False)
    _do(m, today, wo, "2026-11-16")
    figure = m.performance()["figures"]["visits"]
    assert _row(m, "2026-09-10")["outcome"] == "late"
    assert any("only the visit each was raised for is counted" in n for n in figure["notes"])


def test_a_task_counted_from_the_day_it_was_done_has_one_visit_a_job(m, today):
    p = m.create_position("Pump")["id"]
    task = m.create_task(p, "Grease", 1, "months")["id"]  # due 1 Oct
    today.set("2026-10-01")
    wo = m.open_work_order(p, "Grease", type="preventive", task_id=task, due="2026-10-01")["id"]
    today.set("2026-12-05")
    m.close_work_order(wo)
    assert _visits(m) == {"late": 1}


def test_a_task_on_the_plans_dates_missed_the_ones_that_passed(m, today):
    p = m.create_position("Pump")["id"]
    task = m.create_task(p, "Grease", 1, "months")["id"]
    m.set_task_counts_from(task, "plan")  # 1 Oct, 1 Nov, 1 Dec
    today.set("2026-10-01")
    wo = m.open_work_order(p, "Grease", type="preventive", task_id=task, due="2026-10-01")["id"]
    today.set("2026-12-05")
    m.close_work_order(wo)
    assert _visits(m) == {"late": 3}
    assert sorted(r["due"] for r in m.performance_rows("visits")["rows"]) == ["2026-10-01", "2026-11-01", "2026-12-01"]


# ---- not judged, and not visits --------------------------------------------------------------------

def test_what_cannot_be_judged_is_counted_apart_with_why(m, today):
    p = m.create_position("Pump")["id"]
    tasks = [m.create_task(p, name, 1, "months")["id"] for name in ("Grease", "Look", "Listen")]
    today.set("2026-10-01")
    no_date = m.open_work_order(p, "Grease", type="preventive", task_id=tasks[0])["id"]
    dropped = m.open_work_order(p, "Look", type="preventive", task_id=tasks[1], due="2026-10-01")["id"]
    done = m.open_work_order(p, "Listen", type="preventive", task_id=tasks[2], due="2026-10-01")["id"]
    m.close_work_order(no_date)
    m.close_work_order(done)
    m.cancel_work_order(dropped, reason="No longer done")
    assert _visits(m) == {"on_time": 1, "unjudged": 1, "waiting": 1}  # the cancelled one is due again today
    m.retire_task(tasks[1], reason="No longer done")
    today.set("2026-10-05")
    assert _visits(m) == {"on_time": 1, "unjudged": 2}
    figure = m.performance()["figures"]["visits"]
    assert figure["unjudged"] == [
        {"reason": "Its job was cancelled, and nothing was raised for it again", "visits": 1},
        {"reason": "The job had no due date", "visits": 1}]
    assert figure["of"] == 1


def test_a_cancelled_job_raised_again_is_one_visit(m, today):
    x = _pump(m)
    m.cancel_work_order(_raise(m, today, x, "2026-09-10"), reason="Wrong crew")
    _do(m, today, _raise(m, today, x, "2026-09-12"), "2026-09-12")
    assert _visits(m) == {"late": 1}


def test_hand_raised_and_event_raised_jobs_are_not_visits(m, today):
    p = m.create_position("Pump")["id"]
    m.close_work_order(m.open_work_order(p, "Fix seal", due="2026-09-01")["id"])
    m.close_work_order(m.open_work_order(p, "Look over", type="inspection", due="2026-09-01")["id"])
    task = m.create_task(p, "Check after a storm", 1, "months", trigger={"kind": "event", "event_type": "storm"})["id"]
    [raised] = m.log_position_event(p, "storm")["work_orders_raised"]
    m.close_work_order(raised["id"])
    assert task and _visits(m) == {}
    assert m.performance()["figures"]["visits"]["answer"] == "No visits were due in this period."


# ---- by operating hours -----------------------------------------------------------------------------

def _mower(m, today, tolerance):
    """Serviced every 500 h from 0, with a window in hours; the job for 500 h raised on 1 October."""
    p = m.create_position("Mower")["id"]
    meter = m.add_point(p, "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 0, on="2026-09-01")
    task = m.create_task(p, "Service", 500, "hours")["id"]
    pkg = m.create_package("Service", position_id=p, every=500, unit="hours", anchor_reading=0, tasks=[task],
                           tolerance=tolerance, tolerance_unit="hours")["id"]
    today.set("2026-10-01")
    m.record_reading(meter, 500, on="2026-10-01")
    return {"p": p, "meter": meter, "pkg": pkg, "wo": m.raise_package_visit(pkg)["work_order"]["id"]}


def test_a_window_in_hours_goes_by_the_counter_on_the_day_it_was_done(m, today):
    x = _mower(m, today, 50)
    today.set("2026-10-11")
    m.record_reading(x["meter"], 540, on="2026-10-11")
    _do(m, today, x["wo"], "2026-10-11")
    assert _visits(m) == {"on_time": 1}  # 540 h, and it had until 550
    m.update_package(x["pkg"], tolerance=10, tolerance_unit="hours")
    assert _visits(m) == {"on_time": 1}  # the 50 h it had then
    _same_after_rebuild(m)


def test_past_its_hours_it_was_late_and_with_no_reading_it_cannot_be_judged(m, today):
    x = _mower(m, today, 50)
    _do(m, today, x["wo"], "2026-10-21")
    assert _visits(m) == {"unjudged": 1}  # nothing has been read since 1 October
    assert _row(m, "2026-10-01")["text"] == (
        "Its window is in hours, and no reading of the hours counter says whether it had passed")
    today.set("2026-10-31")
    m.record_reading(x["meter"], 650, on="2026-10-31")  # 5 h a day since the 1st: 600 h on the 21st
    assert _visits(m) == {"late": 1}


# ---- the share, and how much is behind it --------------------------------------------------------------

def test_a_percentage_only_from_five_visits_with_the_counts_beside_it(m, today):
    pumps = [_pump(m, name=f"Pump {i}") for i in range(5)]
    for n, x in enumerate(pumps, start=1):
        _do(m, today, _raise(m, today, x, "2026-09-10"), "2026-09-10" if n != 5 else "2026-09-12")
        figure = m.performance()["figures"]["visits"]
        done = n  # the others are owed: on the 10th they're still in time
        if n < 5:
            assert figure["share"] is None and figure["answer"].startswith(
                f"Not enough yet: {done} visit{'s' if done > 1 else ''} due, {done} on time.")
    assert figure["answer"] == "4 of 5 visits on time: 80%." and figure["share"] == 0.8


def test_months_go_by_the_day_a_visit_was_due_and_add_up(m, today):
    x = _pump(m)
    _do(m, today, _raise(m, today, x, "2026-09-10"), "2026-10-02")
    _do(m, today, _raise(m, today, x, "2026-10-10"), "2026-10-10")
    today.set("2026-11-11")
    figure = m.performance()["figures"]["visits"]
    assert figure["months"] == {"2026-09": {"late": 1}, "2026-10": {"on_time": 1}, "2026-11": {"late": 1}}
    assert m.performance_rows("visits", month="2026-10")["adds"] == {"on_time": 1}


def test_a_task_that_left_its_package_does_not_count_its_skipped_visit_twice(m, today):
    x = _pump(m)
    today.set("2026-09-12")
    m.skip_visit(x["pkg"], reason="Not needed")
    m.remove_package_task(x["pkg"], x["task"])
    assert _visits(m) == {"skipped": 1}
