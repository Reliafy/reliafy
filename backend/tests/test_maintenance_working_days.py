"""Working days, holidays and notice: a visit on a non-working day stays, or is held on the working day
before or after, without being late for it; how many
days before it's due a job is raised. All synthetic data."""

from datetime import date, timedelta

import mongomock
import pytest

from backend.maintenance import daily
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore
from backend.tests.test_maintenance_visit_moves import _events, _same_after_rebuild, clock  # noqa: F401

NEW_YEAR = [{"from": "2027-01-01", "name": "New Year's Day"}]


@pytest.fixture()
def m(clock):  # noqa: F811
    clock("2026-12-01")
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-wd", "sam@example.org")


def _task(m, last="2026-12-01", every=1, unit="months", **more):
    pump = m.create_position("Pump 1")["id"]
    return pump, m.create_task(pump, "Check", every, unit, last_done=last, **more)["id"]


def _view(m, tid):
    return m._task_view(m._get(tid, "Task"))


def _daily(m, **more):
    """How many work orders the daily run raises."""
    return daily.run(mongomock.MongoClient()["daily"], m.s, today=date.fromisoformat(m.today()), **more)["work_orders"]


@pytest.mark.parametrize("counts, after", [("done", "2027-02-04"), ("plan", "2027-02-01")])
def test_new_years_day_moves_to_monday(m, clock, counts, after):  # noqa: F811
    pump, tid = _task(m)
    m.set_task_counts_from(tid, counts)
    assert _view(m, tid)["next_due"] == "2027-01-01"  # a Friday
    set_ = m.set_working_days(["Mon", "tue", "Wednesday", "Thu", "Fri"], NEW_YEAR)
    assert set_["days"][0] == "Monday" and set_["moves"] == "stay"
    assert _view(m, tid)["next_due"] == "2027-01-01" and "visit" not in _view(m, tid)  # stays: nothing moves
    m.set_working_days(moves="after")
    view = _view(m, tid)
    assert view["next_due"] == "2027-01-04" and view["visit"]["original_due"] == "2027-01-01"
    assert view["next"]["on"] == "2027-01-04" and "isn't a working day" in view["next"]["basis"]
    clock("2027-01-02")
    assert _view(m, tid)["overdue"] is False
    wo = m.generate(14)["work_orders"][0]
    assert wo["due"] == "2027-01-04" and wo["visit"]["moved"] == "non_working" and not wo["overdue"]
    clock("2027-01-04")
    m.close_work_order(wo["id"], on="2027-01-04")
    # Moving isn't late, and the next one counts from the day it was done, or the plan's own date.
    assert _view(m, tid)["next_due"] == after and _view(m, tid)["last_done"] == "2027-01-04"
    _same_after_rebuild(m)


@pytest.mark.parametrize("counts, own, after", [("done", "2027-01-31", "2027-01-29"), ("plan", "2027-02-01", "2027-02-01")])
def test_the_day_before(m, clock, counts, own, after):  # noqa: F811
    _, tid = _task(m)
    m.set_task_counts_from(tid, counts)
    m.set_working_days(holidays=NEW_YEAR, moves="before")
    assert _view(m, tid)["next_due"] == "2026-12-31"
    clock("2026-12-20")
    wo = m.generate(14)["work_orders"][0]
    assert wo["due"] == "2026-12-31"
    clock("2027-01-01")
    assert m.work_order(wo["id"])["overdue"] is False  # its own date hasn't passed
    clock("2027-01-02")
    assert m.work_order(wo["id"])["overdue"] is True
    m.close_work_order(wo["id"], on="2026-12-31")
    # 31 Jan is a Sunday: held on the Friday before it.
    assert (m.visit(tid)["original_due"], _view(m, tid)["next_due"]) == (own, after)
    _same_after_rebuild(m)


def test_a_task_not_brought_forward_in_time_is_due_on_its_own_date(m, clock):  # noqa: F811
    _, tid = _task(m)
    m.set_working_days(holidays=NEW_YEAR, moves="before")
    clock("2027-01-01")
    assert _view(m, tid)["next_due"] == "2027-01-01" and _view(m, tid)["overdue"] is False


def test_a_packages_visits_move_and_its_pattern_doesnt(m, clock):  # noqa: F811
    pump = m.create_position("Pump 1")["id"]
    look = m.create_task(pump, "Look over", 1, "weeks")["id"]
    pid = m.create_package("Friday round", position_id=pump, every=1, unit="weeks", weekday="friday",
                           anchor="2026-12-25", tasks=[look])["id"]
    m.set_working_days(holidays=[{"from": "2026-12-25", "to": "2027-01-01", "name": "Closed"}], moves="after")
    m.set_non_working(pid, "stay")
    assert [v["on"] for v in m.package(pid)["next_visits"]][:3] == ["2026-12-25", "2027-01-01", "2027-01-08"]
    assert m.set_non_working(pid, None)["non_working_there"] == "after"
    page = m.package(pid)
    assert [v["on"] for v in page["next_visits"]][:3] == ["2027-01-04", "2027-01-04", "2027-01-08"]
    assert page["next_visit"] == "2027-01-04" and _view(m, look)["next_due"] == "2027-01-04"
    clock("2026-12-28")
    wo = m.generate(14)["work_orders"][0]
    assert wo["due"] == "2027-01-04" and wo["late"] is False
    clock("2027-01-04")
    assert m.packages()["late"] == 0
    m.close_work_order(wo["id"], not_done=[{"task_id": look, "reason": "x"}])
    assert m.package(pid)["next_visit"] == "2027-01-08"
    _same_after_rebuild(m)


def test_a_daily_task_doesnt_ask_twice_on_monday(m, clock):  # noqa: F811
    clock("2026-12-04")  # a Friday
    _, tid = _task(m, last="2026-12-04", every=1, unit="days")
    m.set_working_days(moves="after")
    assert _view(m, tid)["next_due"] == "2026-12-07"
    clock("2026-12-07")
    m.close_work_order(m.generate(0)["work_orders"][0]["id"])
    assert _view(m, tid)["next_due"] == "2026-12-08"


def test_by_use_and_shutdown_work_and_jobs_already_raised_dont_move(m, clock):  # noqa: F811
    clock("2027-01-20")
    pump, tid = _task(m, last="2026-12-26")
    wo = m.generate(14)["work_orders"][0]
    m.set_working_days(holidays=[{"from": "2027-01-26"}], moves="after")
    assert m.work_order(wo["id"])["due"] == "2027-01-26"  # raised before: its date stands
    meter = m.add_point(pump, "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 0, on="2027-01-10")
    m.record_reading(meter, 100, on="2027-01-20")
    oil = m.create_task(pump, "Oil", 130, "hours")["id"]
    m.set_last_done(oil, "2027-01-10", reading=0)
    assert _view(m, oil)["next_due"] == "2027-01-23"  # a Saturday, an estimate from the meter


def test_a_places_own_working_days(m):
    site = m.create_location("Mine")["id"]
    shed = m.create_location("Shed", parent_id=site)["id"]
    m.set_working_days(moves="after", holidays=NEW_YEAR)
    m.set_working_days(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], [], location_id=site)
    here = m.working_days(shed)
    assert here["set"] is False and here["from"] == {"kind": "location", "id": site, "name": "Mine"}
    assert len(here["days"]) == 7 and [p["name"] for p in m.working_days()["places"]] == ["Mine"]
    pump = m.create_position("Mine pump", location_id=shed)["id"]
    tid = m.create_task(pump, "Check", 1, "months", last_done="2026-12-01")["id"]
    assert _view(m, tid)["next_due"] == "2027-01-01"
    m.set_working_days(location_id=site, clear=True)
    assert m.working_days(shed)["from"] == {"kind": "workspace"} and _view(m, tid)["next_due"] == "2027-01-04"
    m.set_working_days(clear=True)
    assert m.working_days()["from"] is None and _view(m, tid)["next_due"] == "2027-01-01"
    _same_after_rebuild(m)


def test_refusals(m):
    _, tid = _task(m)
    for call, words in (
            (lambda: m.set_working_days([]), "at least one working day"),
            (lambda: m.set_working_days(["Fryday"]), "day of the week"),
            (lambda: m.set_working_days(moves="nearest"), "nearest working day isn't available"),
            (lambda: m.set_working_days(moves="sideways"), "stays"),
            (lambda: m.set_working_days(holidays=[{"name": "x"}]), "needs its date"),
            (lambda: m.set_working_days(holidays=[{"from": "2027-01-05", "to": "2027-01-04"}]), "after its first"),
            (lambda: m.set_notice(tid, 400), "from 0 to 366"), (lambda: m.set_notice(tid, 1.5), "whole number"),
            (lambda: m.set_non_working(tid, "nearest"), "nearest")):
        with pytest.raises(Invalid, match=words):
            call()
    assert not _events(m, "workspace.working_days_set")


def test_notice_decides_when_the_daily_run_raises_a_job(m, clock):  # noqa: F811
    clock("2026-12-31")
    pump, tid = _task(m, last="2026-12-31")  # due 31 Jan
    plain = m.create_task(pump, "Other", 1, "months", last_done="2026-12-31")["id"]
    late = m.create_task(pump, "Short notice", 1, "months", last_done="2026-12-31")["id"]
    pid = m.create_package("Round", position_id=pump, every=1, unit="months", anchor="2027-01-31",
                           tasks=[m.create_task(pump, "Look", 1, "months")["id"]])["id"]
    assert m.set_notice(tid, 30)["notice_days"] == 30 and m.set_notice(tid, 30)["notice_default"] == 14
    m.set_notice(late, 3)
    m.set_notice(pid, 21)

    def raised(day):
        clock(day)
        dry = _daily(m, dry_run=True)
        assert dry == _daily(m, dry_run=True)
        real = _daily(m)
        assert dry == real
        return real

    assert raised("2026-12-31") == 0
    assert raised("2027-01-01") == 1  # 30 days before
    assert raised("2027-01-10") == 1  # the package, 21 days before
    assert raised("2027-01-16") == 0
    assert raised("2027-01-17") == 1 and _view(m, plain)["open_work_order"]  # the usual 14
    assert raised("2027-01-27") == 0
    assert raised("2027-01-28") == 1 and _view(m, late)["open_work_order"]
    m.set_notice(late, None)
    assert m.visit_settings(late)["notice_days"] is None
    assert len(_events(m, "task.notice_set")) == 3
    _same_after_rebuild(m)


def test_raising_by_hand_goes_by_the_days_asked_for(m, clock):  # noqa: F811
    _, tid = _task(m, last="2026-12-01")
    m.set_notice(tid, 60)
    assert m.generate(14)["work_orders"] == []
    assert len(m.generate(31)["work_orders"]) == 1


def test_a_setting_goes_on_the_package_a_task_is_in(m):
    pump, tid = _task(m)
    m.create_package("Round", position_id=pump, every=1, unit="months", tasks=[tid])
    with pytest.raises(Invalid, match="set it on that package"):
        m.set_notice(tid, 3)


def test_the_usual_notice_is_14_days(m, clock):  # noqa: F811
    clock("2026-12-16")
    _task(m, last="2026-12-16")  # due 16 Jan
    due = date(2027, 1, 16)
    clock((due - timedelta(days=15)).isoformat())
    assert _daily(m) == 0
    clock((due - timedelta(days=14)).isoformat())
    assert _daily(m) == 1


def _weekdays(m):
    m.set_working_days(["Mon", "Tue", "Wed", "Thu", "Fri"], NEW_YEAR, "after")


@pytest.mark.parametrize("done, outcome", [("2027-01-04", "on_time"), ("2027-01-05", "late")])
def test_done_on_the_day_it_moved_to_is_on_time_on_the_record(m, clock, done, outcome):  # noqa: F811
    """Due New Year's Day, held Mon 4 Jan: moving isn't late, on the job's record or in the history."""
    _weekdays(m)
    _, tid = _task(m)
    assert m.visit(tid)["on_time_until"] == "2027-01-04"
    wo = m.generate(40)["work_orders"][0]
    assert m.visit(wo["id"])["on_time_until"] == "2027-01-04"
    clock(done)
    closed = m.close_work_order(wo["id"], on=done)
    assert closed["visit"]["in_window"] is (outcome == "on_time")
    history = m.visit_history(tid)
    assert (history["on_time"], history["late"]) == ((1, 0) if outcome == "on_time" else (0, 1))
    assert history["visits"][0]["original_due"] == "2027-01-01"  # the original date is still kept
    _same_after_rebuild(m)


@pytest.mark.parametrize("raised", [False, True])
def test_deferring_one_that_moved_keeps_the_day_it_moved_to_as_its_window(m, clock, raised):  # noqa: F811
    _weekdays(m)
    _, tid = _task(m)
    target = m.generate(40)["work_orders"][0]["id"] if raised else tid
    seen = m.defer_visit(target, "2027-01-12", "The rig is booked")
    assert (seen["original_due"], seen["due"], seen["on_time_until"]) == ("2027-01-01", "2027-01-12", "2027-01-04")
    wo = target if raised else m.generate(45)["work_orders"][0]["id"]
    clock("2027-01-12")
    assert m.close_work_order(wo, on="2027-01-04")["visit"]["in_window"] is True
    _same_after_rebuild(m)


def test_a_packages_visit_done_on_the_day_it_moved_to_is_on_time_on_the_record(m, clock):  # noqa: F811
    _weekdays(m)
    pump = m.create_position("Pump 1")["id"]
    look = m.create_task(pump, "Look", 1, "weeks")["id"]
    pid = m.create_package("Friday round", position_id=pump, every=1, unit="weeks", anchor="2027-01-01", tasks=[look])["id"]
    assert m.visit(pid)["on_time_until"] == "2027-01-04"
    wo = m.generate(40)["work_orders"][0]
    clock("2027-01-04")
    closed = m.close_work_order(wo["id"], not_done=[{"task_id": look, "reason": "x"}], on="2027-01-04")
    assert closed["visit"]["in_window"] is True and m.visit_history(pid)["late"] == 0
    _same_after_rebuild(m)


def _required(m, clock, last="2026-12-02", **more):  # noqa: F811
    """A monthly pressure test a standard requires, due Sat 2 Jan 2027 as it comes."""
    clock(last)
    return _task(m, last=last, source="statutory", reference="AS/NZS 3788", **more)


def test_one_required_by_law_never_moves_later(m, clock):  # noqa: F811
    """The site moves its visits to the working day after: this one goes to the working day before."""
    _weekdays(m)
    pump, tid = _required(m, clock)
    plain = m.create_task(pump, "Grease", 1, "months", last_done="2026-12-02")["id"]
    view, visit = _view(m, tid), m.visit(tid)
    assert _view(m, plain)["next_due"] == "2027-01-04" and m.visit(plain)["by_law"] is None
    assert (view["next_due"], view["visit"]["original_due"], view["visit"]["by_law"]) == ("2026-12-31", "2027-01-02", "task")
    assert "required by law" in view["next"]["basis"]
    assert (visit["due"], visit["on_time_until"], visit["by_law"]) == ("2026-12-31", "2027-01-02", "task")
    [wo] = [w for w in m.generate(31)["work_orders"] if w["task"]["id"] == tid]
    assert wo["due"] == "2026-12-31" and wo["visit"]["on_time_until"] == "2027-01-02" and wo["visit"]["by_law"] == "task"
    assert m.visit(wo["id"])["by_law"] == "task"
    clock("2027-01-02")
    assert m.work_order(wo["id"])["overdue"] is False
    clock("2027-01-03")
    assert m.work_order(wo["id"])["overdue"] is True
    closed = m.close_work_order(wo["id"], on="2027-01-03")
    assert closed["visit"]["in_window"] is False and m.visit_history(tid)["late"] == 1
    _same_after_rebuild(m)


def test_its_own_after_is_before_too_and_stay_stays(m, clock):  # noqa: F811
    m.set_working_days(["Mon", "Tue", "Wed", "Thu", "Fri"], NEW_YEAR, "stay")
    _, tid = _required(m, clock)
    assert _view(m, tid)["next_due"] == "2027-01-02" and "visit" not in _view(m, tid)
    set_ = m.set_non_working(tid, "after")
    assert set_["law"] == [{"id": tid, "name": "Check", "reference": "AS/NZS 3788"}]
    assert m.visit(tid)["due"] == "2026-12-31" and m.visit(tid)["by_law"] == "task"
    m.set_non_working(tid, "before")  # its own choice, not the law's
    assert m.visit(tid)["due"] == "2026-12-31" and m.visit(tid)["by_law"] is None
    m.set_working_days(moves="after")
    m.set_non_working(tid, "stay")
    assert m.visit(tid)["due"] == "2027-01-02" and m.visit(tid)["moved"] is None


def test_one_required_by_law_goes_before_the_whole_of_a_holiday(m, clock):  # noqa: F811
    m.set_working_days(["Mon", "Tue", "Wed", "Thu", "Fri"],
                       [{"from": "2026-12-24", "to": "2027-01-08", "name": "Closed"}], "after")
    _, tid = _required(m, clock)
    visit = m.visit(tid)
    assert (visit["due"], visit["on_time_until"]) == ("2026-12-23", "2027-01-02")


@pytest.mark.parametrize("today", ["2027-01-01", "2027-01-02", "2027-01-03"])
def test_with_the_day_before_already_gone_it_stays_on_its_own_date(m, clock, today):  # noqa: F811
    _weekdays(m)
    _, tid = _required(m, clock)
    clock(today)
    visit = m.visit(tid)
    assert (visit["due"], visit["on_time_until"], visit["moved"]) == ("2027-01-02", "2027-01-02", None)
    wo = m.generate(14)["work_orders"][0]
    assert wo["due"] == "2027-01-02" and "visit" not in wo
    assert _view(m, tid)["overdue"] is (today == "2027-01-03")


def test_putting_off_one_required_by_law_keeps_its_own_date_as_its_window(m, clock):  # noqa: F811
    _weekdays(m)
    _, tid = _required(m, clock)
    with pytest.raises(Invalid, match="requires this"):
        m.defer_visit(tid, "2027-01-04", "No crew")
    seen = m.defer_visit(tid, "2027-01-04", "No crew", legal_ok=True)
    assert (seen["due"], seen["on_time_until"], seen["by_law"]) == ("2027-01-04", "2027-01-02", None)
    _same_after_rebuild(m)


def test_a_daily_one_brought_forward_isnt_asked_for_twice(m, clock):  # noqa: F811
    """Done on Friday: Saturday's stays on Saturday, since Friday has its own."""
    _weekdays(m)
    pump, tid = _required(m, clock, last="2026-12-04", every=1, unit="days")
    assert _view(m, tid)["next_due"] == "2026-12-05"
    round_ = m.create_task(pump, "Look", 1, "days", source="statutory")["id"]
    pid = m.create_package("Daily round", position_id=pump, every=1, unit="days", anchor="2026-12-04", tasks=[round_])["id"]
    assert [v["on"] for v in m.package(pid)["next_visits"]][:4] == ["2026-12-04", "2026-12-05", "2026-12-06", "2026-12-07"]
    m.set_working_days(moves="before")  # the same for anyone's own "before"
    assert [v["on"] for v in m.package(pid)["next_visits"]][:4] == ["2026-12-04", "2026-12-05", "2026-12-06", "2026-12-07"]


@pytest.mark.parametrize("timing", ["fixed", "from_last_visit"])
def test_a_packages_visit_with_one_on_it_never_moves_later(m, clock, timing):  # noqa: F811
    """The required test is on every second visit: that visit goes to the working day before, the one with
    only the plain task to the day after."""
    m.set_working_days(["Mon", "Tue", "Wed", "Thu", "Fri"], [{"from": "2026-12-25"}, *NEW_YEAR], "after")
    pump = m.create_position("Pump 1")["id"]
    look = m.create_task(pump, "Look", 1, "weeks")["id"]
    test = m.create_task(pump, "Pressure test", 2, "weeks", source="statutory")["id"]
    pid = m.create_package("Friday round", position_id=pump, every=1, unit="weeks", anchor="2026-12-25", timing=timing,
                           tolerance=2, tasks=[look, {"task_id": test, "visit_rule": "nth", "every_nth": 2}])["id"]
    page = m.package(pid)
    assert [(v["on"], (v.get("visit") or {}).get("by_law")) for v in page["next_visits"]][:3] == [
        ("2026-12-24", "package"), ("2027-01-04", None), ("2027-01-08", None)]
    visit = m.visit(pid)
    assert (visit["due"], visit["by_law"], visit["on_time_until"]) == ("2026-12-24", "package", "2026-12-27")
    assert [t["id"] for t in visit["settings"]["law"]] == [test]
    wo = m.generate(30)["work_orders"][0]
    assert wo["due"] == "2026-12-24" and wo["visit"]["by_law"] == "package"
    assert wo["visit"]["on_time_until"] == "2026-12-27"  # its window still applies
    clock("2026-12-27")
    assert m.work_order(wo["id"])["overdue"] is False
    clock("2026-12-28")
    assert m.work_order(wo["id"])["overdue"] is True
    for i in range(len(wo["checklist"])):
        m.check_item(wo["id"], i)
    m.close_work_order(wo["id"], on="2026-12-24")
    after = m.visit(pid)  # the plain task's own visit moves later, as the place says
    # On set dates its own is Friday 1 Jan; counted from the last visit, a week from that Thursday.
    assert (after["original_due"], after["due"], after["by_law"]) == (
        ("2027-01-01", "2027-01-04", None) if timing == "fixed" else ("2026-12-31", "2026-12-31", None))
    _same_after_rebuild(m)


def test_a_packages_visit_stays_when_the_day_before_has_gone(m, clock):  # noqa: F811
    _weekdays(m)
    pump = m.create_position("Pump 1")["id"]
    test = m.create_task(pump, "Pressure test", 1, "weeks", source="statutory")["id"]
    pid = m.create_package("Friday round", position_id=pump, every=1, unit="weeks", anchor="2027-01-01", tasks=[test])["id"]
    clock("2027-01-01")
    assert m.package(pid)["next_visit"] == "2027-01-01"
    wo = m.generate(14)["work_orders"][0]
    assert wo["due"] == "2027-01-01" and "visit" not in wo


def test_one_required_by_law_that_another_covers_holds_the_visit_too(m):
    """The full service covers the required check that visit, so the visit is when the check is met."""
    _weekdays(m)
    pump = m.create_position("Pump 1")["id"]
    check = m.create_task(pump, "Check", 1, "months", source="statutory")["id"]
    full = m.create_task(pump, "Full service", 1, "months")["id"]
    pid = m.create_package("Service", position_id=pump, every=1, unit="months", anchor="2027-01-01",
                           tasks=[check, {"task_id": full, "suppresses": [check]}])["id"]
    assert m.visit(pid)["due"] == "2026-12-31" and m.visit(pid)["by_law"] == "package"
