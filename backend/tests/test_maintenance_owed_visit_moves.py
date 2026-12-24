"""A package's visit that has passed, put off, skipped or cancelled: it stays owed until it's dealt with
(visits_owed.py), and what's moved is the one that's owed (visit_moves.py). Raising a planned task's job by
hand for a later date puts its visit off too. All synthetic data."""

from datetime import date, datetime, time, timezone

import pytest

from backend.maintenance import service
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore

WEEK = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]


@pytest.fixture()
def clock(monkeypatch):
    now = {"day": date(2027, 1, 4)}  # a Monday
    monkeypatch.setattr(service.time_zones, "today", lambda name=None: now["day"])
    monkeypatch.setattr(service.time_zones, "now", lambda: datetime.combine(now["day"], time(12), tzinfo=timezone.utc))

    def go(day):
        now["day"] = date.fromisoformat(day)
        now["read"]()  # a new day is a new read
    now["read"] = lambda: None
    go.now = now
    return go


@pytest.fixture()
def m(clock):
    out = Maintenance(GraphStore(":memory:", PROJECTORS), "user-om", "sam@example.org")
    clock.now["read"] = out._memo.clear
    return out


def _same_after_rebuild(m, *ids):
    """The rebuilt graph is the live one, and gives the same answers."""
    m._memo.clear()
    before, answers = m.s.snapshot(), [m.visit(i) for i in ids]
    m.s.rebuild()
    m._memo.clear()
    assert m.s.snapshot() == before and [m.visit(i) for i in ids] == answers


def _package(m, *, every=1, unit="months", anchor="2027-01-10", tasks=("Grease",), task_kw=None, **kw):
    """A package on a pump, its first visit on ``anchor``: made on 4 Jan 2027."""
    pump = m.create_position("Pump")["id"]
    ids = [m.create_task(pump, name, every, unit, **(task_kw or {}).get(name, {}))["id"] for name in tasks]
    return m.create_package("Round", position_id=pump, every=every, unit=unit, anchor=anchor, tasks=ids, **kw)["id"], ids


def _mower(m, clock, *, read=((420, "2027-01-04"),), **kw):
    """A mower serviced every 500 h from 0, its meter at 420 h."""
    p = m.create_position("Mower")["id"]
    meter = m.add_point(p, "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 400, on="2026-11-01")
    for value, day in read:
        m.record_reading(meter, value, on=day)
    task = m.create_task(p, "Service", 500, "hours")["id"]
    pkg = m.create_package("Service", position_id=p, every=500, unit="hours", anchor_reading=0, tasks=[task], **kw)["id"]
    return pkg, meter, task


def _run(m, days=14):
    return [(w["visit_on"], w["due"]) for w in m.generate(days)["work_orders"]]


def _close(m, wo_id, **kw):
    for line in m.work_order(wo_id)["lines"]:
        m.mark_line(wo_id, line["task_id"], "done")
    return m.close_work_order(wo_id, **kw)


# -- skipped

def test_a_late_visit_is_the_one_skipped_and_isnt_raised_again(m, clock):
    pkg, [task] = _package(m)
    clock("2027-01-20")
    shown = m.package(pkg)
    assert shown["next_visit"] == "2027-01-10" and shown["owed_visit"]["late"] is True
    v = m.visit(pkg)
    assert (v["original_due"], v["after_skip"], v["skip_misses"], v["passed"]) == ("2027-01-10", "2027-02-10", 0, None)
    out = m.skip_visit(pkg, "The pump is isolated")
    assert out["skipped"]["original_due"] == "2027-01-10" and out["original_due"] == "2027-02-10"
    assert _run(m) == []
    shown = m.package(pkg)
    assert shown["next_visit"] == "2027-02-10" and shown["owed_visit"] is None
    assert m._task_view(m._get(task, "Task"))["next_due"] == "2027-02-10"
    clock("2027-02-01")
    assert _run(m) == [("2027-02-10", "2027-02-10")]
    _same_after_rebuild(m, pkg)


def test_two_missed_and_one_skipped_leaves_the_other_owed(m, clock):
    pkg, _ = _package(m)
    clock("2027-02-20")
    v = m.visit(pkg)
    assert v["original_due"] == "2027-01-10" and v["after_skip"] == "2027-02-10"
    assert v["passed"] == {"count": 1, "first": "2027-02-10", "last": "2027-02-10", "after": "2027-03-10"}
    m.skip_visit(pkg, "Not needed in January")
    owed = m.package(pkg)["owed_visit"]
    assert owed["visit_on"] == "2027-02-10" and owed["visits_missed"] == 1 and owed["days_late"] == 10
    [wo] = m.generate(14)["work_orders"]
    assert wo["visit_on"] == "2027-02-10" and _run(m) == []
    _close(m, wo["id"])
    assert m.package(pkg)["next_visit"] == "2027-03-10"
    _same_after_rebuild(m, pkg)


def test_a_skip_can_take_the_others_that_have_passed_with_it(m, clock):
    pkg, _ = _package(m, unit="days", anchor="2027-01-05")
    clock("2027-01-25")
    assert m.visit(pkg)["passed"]["count"] == 19
    out = m.skip_visit(pkg, "Shut for the season", passed_too=True)
    assert out["skipped"]["missed"] == 19 and out["original_due"] == "2027-01-25"
    assert m.package(pkg)["owed_visit"] is None and _run(m, 0) == [("2027-01-25", "2027-01-25")]
    assert m.visit_history(pkg)["skipped"] == 20
    m.cancel_work_order(m.package(pkg)["open_work_order"]["id"])
    m.put_visit_back(pkg)  # and they're all owed again
    assert m.visit(pkg)["original_due"] == "2027-01-05" and m.visit(pkg)["passed"]["count"] == 19
    _same_after_rebuild(m, pkg)


def test_skipping_a_late_job_cancels_it_and_the_visits_since_get_their_own(m, clock):
    pkg, _ = _package(m)
    clock("2027-01-12")
    [wo] = m.generate(14)["work_orders"]
    clock("2027-02-20")
    m.generate(14)
    v = m.visit(wo["id"])
    assert v["original_due"] == "2027-01-10" and v["passed"]["count"] == 1
    m.skip_visit(wo["id"], "Not needed in January")
    assert m.work_order(wo["id"])["status"] == "cancelled"
    assert _run(m) == [("2027-02-10", "2027-02-10")]
    _same_after_rebuild(m, pkg)


def test_a_service_skipped_by_its_reading_isnt_raised_again(m, clock):
    pkg, meter, _ = _mower(m, clock)
    clock("2027-02-01")
    m.record_reading(meter, 1010, on="2027-01-30")  # past the 500 h service and the 1,000 h one
    v = m.visit(pkg)
    assert (v["original_due"], v["original_reading"]) == ("2027-01-30", 500) and v["passed"]["count"] == 1
    m.skip_visit(pkg, "Done by the dealer")
    shown = m.package(pkg)
    assert shown["next_visit_hours"] == 1000 and shown["owed_visit"]["hours"] == 1000
    [wo] = m.generate(14)["work_orders"]
    assert m.s.node(m.org, wo["id"])["visit_hours"] == 1000
    m.skip_visit(wo["id"], "Done with it")
    assert _run(m, 0) == [] and m.package(pkg)["next_visit_hours"] == 1500
    # A later reading moves the days the services fall on: the skipped ones stay skipped.
    m.record_reading(meter, 1100, on="2027-02-01")
    assert m.package(pkg)["next_visit_hours"] == 1500 and m.package(pkg)["owed_visit"] is None
    _same_after_rebuild(m, pkg)


def test_both_services_skipped_together_by_reading(m, clock):
    pkg, meter, _ = _mower(m, clock)
    clock("2027-02-01")
    m.record_reading(meter, 1010, on="2027-01-30")
    out = m.skip_visit(pkg, "Done by the dealer", passed_too=True)
    assert out["skipped"]["missed"] == 1 and out["original_reading"] == 1500
    assert m.package(pkg)["owed_visit"] is None and _run(m, 0) == []
    _same_after_rebuild(m, pkg)


def test_a_skip_is_for_the_timing_it_was_made_on(m, clock):
    pkg, _ = _package(m, anchor="2027-01-11")  # Mondays from here on
    m.skip_visit(pkg, "Away that week")
    assert m.package(pkg)["next_visit"] == "2027-02-11"
    m.update_package(pkg, every=1, unit="weeks", weekday="Monday", anchor="2027-01-11")
    assert m.package(pkg)["next_visit"] == "2027-01-11"


# -- put off

def test_a_late_visit_put_off_is_raised_once_on_its_new_date(m, clock):
    pkg, [task] = _package(m)
    clock("2027-01-20")
    out = m.defer_visit(pkg, "2027-02-08", "Waiting for the crane")
    assert (out["original_due"], out["due"], out["before"]) == ("2027-01-10", "2027-02-08", "2027-02-10")
    shown = m.package(pkg)
    assert shown["next_visit"] == "2027-02-08" and shown["owed_visit"] is None  # it isn't late until then
    assert m._task_view(m._get(task, "Task"))["overdue"] is False
    assert _run(m) == [] and m.package(pkg)["next_visits"][0]["on"] == "2027-02-08"
    clock("2027-01-25")  # two weeks before the new date
    assert _run(m) == [("2027-01-10", "2027-02-08")] and _run(m) == []
    _same_after_rebuild(m, pkg)


def test_nothing_raised_by_its_new_date_it_is_owed_and_late_from_then(m, clock):
    pkg, [task] = _package(m)
    m.defer_visit(pkg, "2027-01-20", "Waiting for the crane")
    clock("2027-01-20")
    assert m.package(pkg)["owed_visit"] is None
    clock("2027-01-23")  # the daily run was down
    owed = m.package(pkg)["owed_visit"]
    assert (owed["visit_on"], owed["moved_to"], owed["late"], owed["days_late"]) == ("2027-01-10", "2027-01-20", True, 3)
    assert m._task_view(m._get(task, "Task"))["overdue"] is True
    [wo] = m.generate(14)["work_orders"]
    assert (wo["visit_on"], wo["due"], wo["days_late"]) == ("2027-01-10", "2027-01-20", 3)
    assert wo["visit"]["original_due"] == "2027-01-10" and _run(m) == []
    # Cancelled, it's still owed, by the same date.
    m.cancel_work_order(wo["id"])
    assert _run(m) == [("2027-01-10", "2027-01-20")]
    _same_after_rebuild(m, pkg)


def test_two_missed_and_the_first_put_off_is_one_job_for_both(m, clock):
    pkg, ids = _package(m, tasks=("Grease", "Belts"), unit="weeks", anchor="2027-01-10")
    clock("2027-01-20")  # 10 and 17 Jan have passed
    v = m.defer_visit(pkg, "2027-01-22", "The fitter is away")
    assert v["passed"]["count"] == 1 and v["before"] == "2027-01-24"
    assert m.package(pkg)["owed_visit"] is None and m.package(pkg)["next_visit"] == "2027-01-22"
    assert _run(m) == [("2027-01-10", "2027-01-22")]
    wo = m.package(pkg)["open_work_order"]["id"]
    clock("2027-01-22")
    _close(m, wo)
    assert m.package(pkg)["next_visit"] == "2027-01-24"
    _same_after_rebuild(m, pkg)


@pytest.mark.parametrize("full", [True, False])
def test_put_off_to_a_day_it_is_paused_on(m, clock, full):
    pkg, [grease, belts] = _package(m, tasks=("Grease", "Belts"))
    m.update_package(pkg, tasks=[grease, {"task_id": belts, "visit_rule": "nth", "every_nth": 2}])  # on the first visit, not the second
    m.defer_visit(pkg, "2027-01-20", "Waiting for the crane")
    clock("2027-01-18")
    m.pause_package(pkg, reason="Line down", until="2027-01-25", full_visit=full)
    clock("2027-01-26")
    m.resume_package(pkg)
    # It isn't owed: its first visit back is the next one, with what fell due while it was paused.
    assert m.package(pkg)["owed_visit"] is None and m.package(pkg)["next_visit"] == "2027-02-10"
    [wo] = m.generate(30)["work_orders"]
    assert wo["visit_on"] == "2027-02-10"
    assert {x["task_id"] for x in wo["lines"]} == ({grease, belts} if full else {grease})
    _same_after_rebuild(m, pkg)


def test_a_service_put_off_to_a_reading(m, clock):
    pkg, meter, _ = _mower(m, clock, tolerance=20, tolerance_unit="hours")
    m.defer_visit(pkg, to_reading=550, reason="Kit on order")
    clock("2027-02-01")
    m.record_reading(meter, 545, on="2027-02-01")
    assert m.package(pkg)["owed_visit"] is None  # past 500 h and its 20 h, not past 550 h
    clock("2027-02-05")
    m.record_reading(meter, 560, on="2027-02-05")
    clock("2027-02-06")
    owed = m.package(pkg)["owed_visit"]
    assert (owed["hours"], owed["late"], owed["by_meter"]["over"]) == (500, True, 10)
    [wo] = m.generate(14)["work_orders"]
    assert m.s.node(m.org, wo["id"])["visit_hours"] == 500 and wo["late"] is True and _run(m, 0) == []
    _same_after_rebuild(m, pkg)


def test_a_service_put_off_to_a_date_is_on_time_until_then(m, clock):
    pkg, meter, _ = _mower(m, clock, tolerance=20, tolerance_unit="hours")
    clock("2027-02-01")
    m.record_reading(meter, 530, on="2027-02-01")
    clock("2027-02-02")
    assert m.package(pkg)["owed_visit"]["late"] is True
    m.defer_visit(pkg, "2027-02-10", "Kit on order")
    [wo] = m.generate(14)["work_orders"]
    assert (wo["due"], wo["late"]) == ("2027-02-10", False)
    clock("2027-02-11")
    assert m.work_order(wo["id"])["late"] is True


# -- cancelled

def test_cancelling_leaves_it_due_and_skipping_doesnt(m, clock):
    pkg, _ = _package(m)
    clock("2027-01-12")
    [wo] = m.generate(14)["work_orders"]
    m.cancel_work_order(wo["id"], "Wrong crew")
    [again] = m.generate(14)["work_orders"]
    assert again["visit_on"] == "2027-01-10"
    m.skip_visit(again["id"], "Not needed")
    assert _run(m) == []


# -- required by law

def test_a_late_visit_required_by_law_is_due_now_not_on_the_next_working_day(m, clock):
    m.set_working_days(WEEK, moves="after")
    legal, _ = _package(m, tasks=("Pressure test",), anchor="2027-01-09",  # a Saturday
                        task_kw={"Pressure test": {"source": "statutory", "reference": "AS/NZS 3788"}})
    other, _ = _package(m, tasks=("Grease",), anchor="2027-01-09")
    assert m.package(legal)["next_visit"] == "2027-01-08" and m.package(other)["next_visit"] == "2027-01-11"
    clock("2027-01-10")  # Sunday, nothing raised: the daily run was down
    owed = m.package(legal)["owed_visit"]
    assert (owed["visit_on"], owed["late"], owed["days_late"]) == ("2027-01-09", True, 1)
    assert m.package(other)["owed_visit"] is None and m.package(other)["next_visit"] == "2027-01-11"
    raised = {w["package"]["id"]: w for w in m.generate(14)["work_orders"]}
    assert raised[legal]["due"] == "2027-01-09" and raised[legal]["overdue"] is True
    assert raised[other]["due"] == "2027-01-11" and raised[other]["overdue"] is False
    with pytest.raises(Invalid, match="law, regulation or standard"):
        m.defer_visit(legal, "2027-01-15", "No crew")
    with pytest.raises(Invalid, match="law, regulation or standard"):
        m.skip_visit(legal, "No crew")
    _same_after_rebuild(m, legal, other)


def test_a_visit_moved_to_monday_is_still_owed_on_the_sunday(m, clock):
    m.set_working_days(WEEK, moves="after")
    pkg, _ = _package(m, anchor="2027-01-09")
    clock("2027-01-13")
    owed = m.package(pkg)["owed_visit"]
    assert (owed["visit_on"], owed["moved_to"], owed["days_late"]) == ("2027-01-09", "2027-01-11", 2)
    assert _run(m) == [("2027-01-09", "2027-01-11")]


# -- a planned task's job raised by hand

def _check(m, **more):
    pump = m.create_position("Pump")["id"]
    return m.create_task(pump, "Check the coupling", 1, "months", last_done="2026-12-23", **more)["id"]


@pytest.mark.parametrize("due", ["2027-01-23", "2027-01-15", None])
def test_raised_by_hand_for_its_date_or_an_earlier_one_is_free(m, due):
    wo = m.raise_by_hand(None, None, "preventive", _check(m, source="statutory"), due)
    assert wo["due"] == due and "visit" not in wo
    with pytest.raises(Invalid, match="use Defer to move it later"):
        m.update_work_order(wo["id"], due="2027-01-24")


def test_raised_by_hand_for_a_later_date_its_visit_is_put_off(m, clock):
    task = _check(m)
    with pytest.raises(Invalid, match="due on 23 Jan 2027. A later date puts that visit off"):
        m.raise_by_hand(None, None, "preventive", task, "2027-02-01")
    assert m.work_orders() == []
    wo = m.raise_by_hand(None, None, "preventive", task, "2027-02-01", reason="Waiting for the crane")
    assert wo["due"] == "2027-02-01" and wo["visit"]["original_due"] == "2027-01-23"
    assert wo["visit"]["deferrals"][0]["reason"] == "Waiting for the crane"
    clock("2027-02-01")
    assert m.close_work_order(wo["id"])["visit"]["in_window"] is False
    _same_after_rebuild(m, task)


def test_raised_by_hand_a_legal_tasks_later_date_needs_it_confirmed(m):
    task = _check(m, source="statutory", reference="AS/NZS 3788")
    with pytest.raises(Invalid, match=r"law, regulation or standard requires this: Check the coupling \(AS/NZS 3788\)"):
        m.raise_by_hand(None, None, "preventive", task, "2027-02-01", reason="No crew")
    assert m.work_orders() == []
    assert m.raise_by_hand(None, None, "preventive", task, "2027-02-01", reason="No crew", legal_ok=True)["due"] == "2027-02-01"


def test_raised_by_hand_its_limit_is_the_one_defer_has(m, monkeypatch):
    pump = m.create_position("Pump")["id"]
    first = m.create_task(pump, "Lube", None, None, rule={"kind": "monthly", "weekday": "Saturday", "nth": 1})["id"]
    with pytest.raises(Invalid, match="The next one is due on 6 Mar 2027: pick a date before it"):
        m.raise_by_hand(None, None, "preventive", first, "2027-03-06", reason="No crew")
    task = _check(m)
    monkeypatch.setattr(Maintenance, "_past_limit", lambda self, what, context: "It has never more than 6 weeks.")
    with pytest.raises(Invalid, match="never more than 6 weeks"):
        m.raise_by_hand(None, None, "preventive", task, "2027-02-20", reason="No crew")
    assert m.work_orders() == []


def test_a_packaged_tasks_own_job_goes_no_later_than_its_packages_visit(m):
    pkg, [task] = _package(m)
    with pytest.raises(Invalid, match="done on the visits of Round, next on 10 Jan 2027"):
        m.raise_by_hand(None, None, "preventive", task, "2027-01-20", reason="No crew")
    assert m.raise_by_hand(None, None, "preventive", task, "2027-01-08")["due"] == "2027-01-08"


def test_other_work_takes_any_date(m):
    pump = m.create_position("Pump")["id"]
    assert m.raise_by_hand(pump, "Noisy bearing", "corrective", None, "2027-06-01")["due"] == "2027-06-01"


def test_a_task_taken_out_keeps_the_reading_its_visit_was_put_off_to(m, clock):
    pkg, meter, task = _mower(m, clock)
    clock("2027-01-20")
    m.record_reading(meter, 500, on="2027-01-20")
    job = m.raise_package_visit(pkg)["work_order"]["id"]
    m.mark_line(job, task, "done")
    m.close_work_order(job, [{"kind": "other", "notes": "Done"}])
    m.defer_visit(pkg, to_reading=1060, reason="Busy season")
    was = m._task_view(m._get(task, "Task"))["next_due"]
    m.remove_package_task(pkg, task)
    visit = m.visit(task)
    assert visit["deferrals"][-1]["to_reading"] == 1060 and visit["due"] == was > visit["original_due"]
    # The meter runs faster than thought: still that reading, not the day it was expected on.
    clock("2027-02-20")
    m.record_reading(meter, 1000, on="2027-02-20")
    now = m.visit(task)["due"]
    assert "2027-02-20" < now < was
    _same_after_rebuild(m, task)
