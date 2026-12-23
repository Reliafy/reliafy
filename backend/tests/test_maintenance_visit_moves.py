"""Putting a visit off, and skipping one: the original date and every deferral are kept, lists and counts
go by the new date, and the next one counts as it always has. All synthetic data."""

from datetime import date, datetime, time, timedelta, timezone

import pytest

from backend.maintenance import service
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore


@pytest.fixture()
def clock(monkeypatch):
    now = {"day": date(2027, 1, 4)}  # a Monday
    monkeypatch.setattr(service.time_zones, "today", lambda name=None: now["day"])
    monkeypatch.setattr(service.time_zones, "now", lambda: datetime.combine(now["day"], time(12), tzinfo=timezone.utc))

    def go(day):
        now["day"] = date.fromisoformat(day)
    return go


@pytest.fixture()
def m(clock):
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-vm", "sam@example.org")


def _same_after_rebuild(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _events(m, type_):
    return [e for e in m.s.events(m.org, 500) if e["type"] == type_]


def _check(m, last="2026-12-23", every=1, unit="months", **more):
    pump = m.create_position("Pump 1")["id"]
    task = m.create_task(pump, "Check the coupling", every, unit, last_done=last, **more)
    return pump, task["id"]


# -- a task on its own

def test_a_task_is_put_off_before_its_job_is_raised(m, clock):
    pump, tid = _check(m)
    assert m._task_view(m._get(tid, "Task"))["next_due"] == "2027-01-23"
    out = m.defer_visit(tid, "2027-02-05", "Waiting for the crane")
    assert out["original_due"] == "2027-01-23" and out["due"] == "2027-02-05"
    assert out["count"] == 1 and out["moved"] == "deferred"
    assert out["deferrals"] == [{"from": "2027-01-23", "to": "2027-02-05", "to_reading": None,
                                 "reason": "Waiting for the crane", "on": "2027-01-04", "by": "sam@example.org"}]
    view = m._task_view(m._get(tid, "Task"))
    assert view["next_due"] == view["next"]["on"] == "2027-02-05" and not view["overdue"]
    assert view["visit"]["original_due"] == "2027-01-23" and "crane" in view["next"]["basis"]
    # Every list goes by the new date: the tree, what's due, the daily run.
    row = next(r for r in m.tree_rows()["positions"] if r["id"] == pump)
    assert row["status"]["next_due"] == "2027-02-05"
    assert m.due_tasks(20) == []
    clock("2027-01-30")
    assert m._task_view(m._get(tid, "Task"))["overdue"] is False
    assert m.late_counts([], m.due_tasks(60)) == {"work_orders_late": 0, "tasks_overdue_without_work_order": 0}
    wo = m.generate(14)["work_orders"][0]
    assert wo["due"] == "2027-02-05" and wo["visit"]["original_due"] == "2027-01-23"
    assert len(wo["visit"]["deferrals"]) == 1 and wo["overdue"] is False
    clock("2027-02-06")
    assert m.work_order(wo["id"])["overdue"] is True
    done = m.close_work_order(wo["id"], on="2027-02-05")
    # Done on its new date, outside its original window; the next one counts from when it was done.
    assert done["visit"]["in_window"] is False
    view = m._task_view(m._get(tid, "Task"))
    assert view["next_due"] == "2027-03-05" and "visit" not in view
    _same_after_rebuild(m)


def test_a_job_already_raised_moves_with_its_visit_and_keeps_every_deferral(m, clock):
    pump, tid = _check(m)
    clock("2027-01-12")
    wo = m.generate(14)["work_orders"][0]
    assert wo["due"] == "2027-01-23" and "visit" not in wo
    m.defer_visit(wo["id"], "2027-01-29", "No access")
    clock("2027-01-28")
    m.defer_visit(tid, "2027-02-10", "Parts late")
    now = m.work_order(wo["id"])
    assert now["due"] == "2027-02-10" and now["visit"]["original_due"] == "2027-01-23"
    assert [(d["from"], d["to"], d["reason"]) for d in now["visit"]["deferrals"]] == [
        ("2027-01-23", "2027-01-29", "No access"), ("2027-01-29", "2027-02-10", "Parts late")]
    assert [e["payload"]["number"] for e in _events(m, "visit.deferred")] in ([1, 2], [2, 1])
    clock("2027-02-01")
    assert m.work_order(wo["id"])["overdue"] is False
    assert m._task_view(m._get(tid, "Task"))["next_due"] == "2027-02-10"
    row = next(r for r in m.tree_rows()["positions"] if r["id"] == pump)
    assert row["status"]["next_due"] == "2027-02-10" and not row["status"].get("overdue")
    _same_after_rebuild(m)


def test_a_reason_is_needed_and_the_date_must_be_later(m):
    _, tid = _check(m)
    with pytest.raises(Invalid, match="reason is required"):
        m.defer_visit(tid, "2027-02-05", " ")
    with pytest.raises(Invalid, match="due on 23 Jan 2027 now: pick a later date"):
        m.defer_visit(tid, "2027-01-20", "x")
    with pytest.raises(Invalid, match="Say when it moves to"):
        m.defer_visit(tid, None, "x")
    with pytest.raises(Invalid, match="not by a meter"):
        m.defer_visit(tid, to_reading=500, reason="x")
    with pytest.raises(Invalid, match="reason is required"):
        m.skip_visit(tid)
    assert not _events(m, "visit.deferred") and not _events(m, "visit.skipped")


def test_a_task_required_by_law_says_so_first(m):
    _, tid = _check(m, source="statutory", reference="AS 1851 table 5")
    law = m.visit(tid)["law"]
    assert law == [{"id": tid, "name": "Check the coupling", "reference": "AS 1851 table 5"}]
    for move in (lambda **k: m.defer_visit(tid, "2027-01-30", "x", **k), lambda **k: m.skip_visit(tid, "x", **k)):
        with pytest.raises(Invalid, match=r"law, regulation or standard requires this: Check the coupling \(AS 1851"):
            move()
    assert m.defer_visit(tid, "2027-01-30", "Inspector agreed", legal_ok=True)["due"] == "2027-01-30"


def test_skipping_a_task_goes_to_the_next_in_its_pattern(m, clock):
    _, tid = _check(m)
    clock("2027-01-12")
    wo = m.generate(14)["work_orders"][0]
    assert m.visit(tid)["after_skip"] == "2027-02-23"
    out = m.skip_visit(wo["id"], "Pump isolated for the season")
    assert out["due"] == "2027-02-23" and out["skipped"]["work_order"]["number"] == wo["number"]
    old = m.work_order(wo["id"])
    assert old["status"] == "cancelled" and old["visit"]["skipped"]["reason"] == "Pump isolated for the season"
    view = m._task_view(m._get(tid, "Task"))
    assert view["next_due"] == view["next"]["on"] == "2027-02-23" and view["last_done"] == "2026-12-23"
    assert "skipped" in view["next"]["basis"]
    assert m.generate(14)["work_orders"] == []
    # Put off the one after it, then skip that too: both count from their own dates.
    assert m.defer_visit(tid, "2027-03-01", "Late")["original_due"] == "2027-02-23"
    assert m.skip_visit(tid, "Still off")["due"] == "2027-03-23"
    history = m.visit_history(tid)
    assert [(r["original_due"], r["outcome"]) for r in history["visits"]] == [
        ("2027-02-23", "skipped"), ("2027-01-23", "skipped")]
    assert history["visits"][0]["deferrals"][0]["to"] == "2027-03-01" and history["skipped"] == 2
    _same_after_rebuild(m)


def test_skipping_one_long_overdue_goes_to_one_still_to_come(m, clock):
    _, tid = _check(m)
    clock("2027-04-10")
    out = m.skip_visit(tid, "Never got to it")
    assert out["due"] == "2027-04-23" and out["skipped"]["missed"] == 2  # 23 Feb and 23 Mar had passed too
    assert m.visit_history(tid)["skipped"] == 3


def test_a_deferral_ends_when_the_task_is_done_or_given_a_date(m, clock):
    _, tid = _check(m)
    m.defer_visit(tid, "2027-02-05", "x")
    m.set_last_done(tid, "2027-01-04")
    assert m._task_view(m._get(tid, "Task"))["next_due"] == "2027-02-04"
    clock("2027-01-05")
    m.defer_visit(tid, "2027-02-20", "x")
    m.update_task(tid, start="2027-02-12")
    assert m._task_view(m._get(tid, "Task"))["next_due"] == "2027-02-12"
    _same_after_rebuild(m)


def test_a_pattern_task_is_put_off_only_as_far_as_its_next_date(m):
    pump = m.create_position("Pump 1")["id"]
    tid = m.create_task(pump, "First Monday look", 1, "months", rule={"kind": "monthly", "weekday": "Monday", "nth": 1})["id"]
    m.set_last_done(tid, "2027-01-04")
    seen = m.visit(tid)
    assert seen["due"] == "2027-02-01" and seen["before"] == "2027-03-01"
    with pytest.raises(Invalid, match="next one is due on 1 Mar 2027.*skip this one"):
        m.defer_visit(tid, "2027-03-01", "x")
    assert m.defer_visit(tid, "2027-02-26", "x")["due"] == "2027-02-26"
    assert m.skip_visit(tid, "x")["due"] == "2027-03-01"


def test_a_task_by_use_is_put_off_to_a_reading(m, clock):
    pump = m.create_position("Pump 1")["id"]
    meter = m.add_point(pump, "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 0, on="2026-09-26")
    m.record_reading(meter, 1000, on="2027-01-04")  # 100 days: 10 h a day
    tid = m.create_task(pump, "Oil", 1100, "hours")["id"]
    m.update_task(tid, point_id=meter)
    m.set_last_done(tid, "2026-09-26", reading=0)
    seen = m.visit(tid)
    assert seen["original_reading"] == 1100 and seen["due"] == "2027-01-14" and seen["unit"] == "hours"
    with pytest.raises(Invalid, match="reading after 1,100 hours"):
        m.defer_visit(tid, to_reading=1050, reason="x")
    out = m.defer_visit(tid, to_reading=1200, reason="Running light")
    assert out["original_due"] == "2027-01-14" and out["due"] == "2027-01-24" and out["reading"] == 1200
    assert m._task_view(m._get(tid, "Task"))["next"]["at_reading"] == 1200
    # Skipped instead: the next one is an interval after the reading it was due at.
    out = m.skip_visit(tid, "x")
    assert out["original_reading"] == 2200 and out["last_skipped"]["original_due"] == "2027-01-14"
    _same_after_rebuild(m)


def test_putting_it_back(m, clock):
    _, tid = _check(m)
    with pytest.raises(Invalid, match="hasn't been put off or skipped"):
        m.put_visit_back(tid)
    m.defer_visit(tid, "2027-02-05", "a")
    m.defer_visit(tid, "2027-02-08", "b")
    assert m.put_visit_back(tid)["due"] == "2027-02-05"
    assert m.put_visit_back(tid)["due"] == "2027-01-23"
    m.skip_visit(tid, "c")
    assert m.put_visit_back(tid)["due"] == "2027-01-23"
    clock("2027-01-12")
    wo = m.generate(14)["work_orders"][0]
    m.defer_visit(wo["id"], "2027-02-01", "d")
    assert m.put_visit_back(wo["id"])["due"] == "2027-01-23"
    assert m.work_order(wo["id"])["due"] == "2027-01-23" and not m.work_order(wo["id"]).get("visit")
    _same_after_rebuild(m)


def test_what_cant_be_moved_says_what_to_do(m, clock):
    pump, tid = _check(m)
    fix = m.open_work_order(pump, "Fix the leak", due="2027-01-20")
    seen = m.visit(fix["id"])
    assert seen["can"] is False and "change its due date instead" in seen["why"]
    m.take_out_of_service(pump, "Rebuild")
    with pytest.raises(Invalid, match="Pump 1 is out of service"):
        m.defer_visit(tid, "2027-02-05", "x")
    m.return_to_service(pump)
    wo = m.open_work_order(None, None, type="preventive", task_id=tid, due="2027-01-23")
    m.set_work_status(wo["id"], "in_progress")
    with pytest.raises(Invalid, match="has been started"):
        m.skip_visit(tid, "x")
    m.close_work_order(wo["id"])
    with pytest.raises(Invalid, match="is closed"):
        m.defer_visit(wo["id"], "2027-02-05", "x")


def test_an_approval_leaves_the_visit_on_its_original_date(m, monkeypatch):
    _, tid = _check(m)
    asked = []
    monkeypatch.setattr(Maintenance, "_approval_for",
                        lambda self, what, context: asked.append((what, context["to"])) or {"from": "Operations"})
    out = m.defer_visit(tid, "2027-02-05", "x")
    assert out["waiting"] == {"from": "Operations"} and out["due"] == "2027-01-23"
    assert m.skip_visit(tid, "x")["due"] == "2027-01-23"
    assert asked == [("defer_visit", "2027-02-05"), ("skip_visit", "2027-02-23")]
    assert not _events(m, "visit.deferred") and not _events(m, "visit.skipped")


def test_a_limit_refuses(m, monkeypatch):
    _, tid = _check(m)
    monkeypatch.setattr(Maintenance, "_past_limit", lambda self, what, context: f"{what} to {context['to']}: too late")
    with pytest.raises(Invalid, match="defer_visit to 2027-02-05: too late"):
        m.defer_visit(tid, "2027-02-05", "x")
    with pytest.raises(Invalid, match="skip_visit to 2027-02-23: too late"):
        m.skip_visit(tid, "x")


# -- a package's visit

def _weekly(m, **more):
    """A Friday round on a pump: a check every visit, and one every second visit."""
    pump = m.create_position("Pump 1")["id"]
    look = m.create_task(pump, "Look over", 1, "weeks")["id"]
    grease = m.create_task(pump, "Grease", 2, "weeks")["id"]
    pkg = m.create_package("Friday round", position_id=pump, every=1, unit="weeks", weekday="friday",
                           anchor="2027-01-08", tasks=[look, {"task_id": grease, "visit_rule": "nth", "every_nth": 2}],
                           **more)
    return pump, look, grease, pkg["id"]


def test_a_packages_visit_is_put_off_whether_or_not_its_job_is_raised(m, clock):
    pump, look, grease, pid = _weekly(m)
    out = m.defer_visit(pid, "2027-01-12", "Plant wash")
    assert (out["original_due"], out["due"], out["before"]) == ("2027-01-08", "2027-01-12", "2027-01-15")
    page = m.package(pid)
    assert page["next_visit"] == page["next"]["on"] == "2027-01-12"
    assert page["visit"]["original_due"] == "2027-01-08"
    assert [v["on"] for v in page["next_visits"]][:3] == ["2027-01-12", "2027-01-15", "2027-01-22"]
    assert m._task_view(m._get(look, "Task"))["next_due"] == "2027-01-12"
    clock("2027-01-11")
    assert m.package(pid)["next_visit"] == "2027-01-12"  # still that visit, past its own date
    wo = m.generate(1)["work_orders"][0]
    assert (wo["due"], wo["visit_on"], len(wo["lines"])) == ("2027-01-12", "2027-01-08", 2)
    assert wo["visit"]["original_due"] == "2027-01-08" and wo["late"] is False
    m.defer_visit(wo["id"], "2027-01-14", "Still wet")
    clock("2027-01-14")
    now = m.work_order(wo["id"])
    assert now["due"] == "2027-01-14" and not now["overdue"] and not now["late"]
    assert m.packages()["late"] == 0 and m._task_view(m._get(look, "Task"))["overdue"] is False
    page = m.package(pid)
    assert page["next"] == {**page["next"], "on": "2027-01-14", "overdue": False}
    clock("2027-01-15")
    now = m.work_order(wo["id"])
    assert now["overdue"] and now["late"] and now["days_late"] == 1
    done = m.close_work_order(wo["id"], not_done=[{"task_id": t, "reason": "x"} for t in (look, grease)],
                              on="2027-01-14")
    assert done["visit"]["in_window"] is False and len(done["visit"]["deferrals"]) == 2
    assert m.package(pid)["next_visit"] == "2027-01-15"  # its pattern hasn't moved
    _same_after_rebuild(m)


def test_a_packages_visit_moves_only_as_far_as_the_next(m):
    *_, pid = _weekly(m)
    with pytest.raises(Invalid, match="next one is due on 15 Jan 2027"):
        m.defer_visit(pid, "2027-01-15", "x")


def test_a_deferral_inside_the_window_isnt_late_before_the_window_ends(m, clock):
    *_, pid = _weekly(m, tolerance=4)
    m.defer_visit(pid, "2027-01-09", "x")
    clock("2027-01-12")
    wo = m.generate(0)["work_orders"][0]
    assert wo["due"] == "2027-01-09" and wo["late"] is False and wo["on_time_until"] == "2027-01-12"
    done = m.close_work_order(wo["id"], not_done=[{"task_id": x["task_id"], "reason": "x"} for x in wo["lines"]])
    assert done["visit"]["in_window"] is True


def test_skipping_a_packages_visit_keeps_its_pattern_and_numbers(m, clock):
    pump, look, grease, pid = _weekly(m)
    wo = m.generate(14)["work_orders"][0]
    assert [x["task_id"] for x in wo["lines"]] == [look, grease]
    out = m.skip_visit(pid, "Shut for repairs")
    assert out["due"] == "2027-01-15" and m.work_order(wo["id"])["status"] == "cancelled"
    # Visit 2 is still visit 2: the every-second-visit task waits for visit 3.
    rows = m.package(pid)["next_visits"]
    assert [(v["on"], v["tasks"]) for v in rows[:2]] == [("2027-01-15", 1), ("2027-01-22", 2)]
    clock("2027-01-05")
    assert m.generate(14)["work_orders"][0]["visit_on"] == "2027-01-15"
    history = m.visit_history(pid)
    assert [(r["original_due"], r["outcome"]) for r in history["visits"]] == [
        ("2027-01-15", "open"), ("2027-01-08", "skipped")]
    with pytest.raises(Invalid, match="has been raised for the visit after it"):
        m.put_visit_back(pid)
    _same_after_rebuild(m)


def test_a_package_counted_from_its_last_visit(m, clock):
    pump = m.create_position("Pump 1")["id"]
    look = m.create_task(pump, "Look over", 1, "months")["id"]
    third = m.create_task(pump, "Third time", 3, "months")["id"]
    pid = m.create_package("Monthly", position_id=pump, timing="from_last_visit", every=1, unit="months",
                           anchor="2027-01-10", tasks=[look, {"task_id": third, "visit_rule": "nth", "every_nth": 3}])["id"]
    wo = m.raise_package_visit(pid)["work_order"]
    m.close_work_order(wo["id"], on="2027-01-04", not_done=[{"task_id": x["task_id"], "reason": "x"} for x in wo["lines"]])
    assert m.package(pid)["next_visit"] == "2027-02-04"
    assert m.skip_visit(pid, "x")["due"] == "2027-03-04"
    assert m.defer_visit(pid, "2027-03-20", "x")["before"] is None
    clock("2027-03-19")
    wo = m.generate(14)["work_orders"][0]
    assert wo["due"] == "2027-03-20" and wo["visit_on"] == "2027-03-04" and wo["visit_number"] == 3
    m.close_work_order(wo["id"], on="2027-03-19", not_done=[{"task_id": x["task_id"], "reason": "x"} for x in wo["lines"]])
    assert m.package(pid)["next_visit"] == "2027-04-19"  # from the day it was done, its own setting
    _same_after_rebuild(m)


def test_a_package_by_operating_hours(m, clock):
    pump = m.create_position("Pump 1")["id"]
    meter = m.add_point(pump, "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 0, on="2026-09-26")
    m.record_reading(meter, 1000, on="2027-01-04")
    oil = m.create_task(pump, "Oil", 200, "hours")["id"]
    pid = m.create_package("200 h service", position_id=pump, every=200, unit="hours", anchor_reading=900,
                           anchor="2027-01-04", tasks=[oil])["id"]
    seen = m.visit(pid)
    assert seen["original_reading"] == 1100 and seen["due"] == "2027-01-14"
    out = m.defer_visit(pid, to_reading=1200, reason="x")
    assert out["due"] == "2027-01-24" and m.package(pid)["next_visit"] == "2027-01-24"
    # Skipped by its reading: the meter running slower doesn't bring it back.
    assert m.skip_visit(pid, "x")["original_reading"] == 1300
    skipped = m.skipped_visits(m._get(pid, "WorkPackage"))
    assert [(v["reading"], v["through_reading"]) for v in skipped] == [(1100, 1100)]
    clock("2027-01-14")
    m.record_reading(meter, 1040, on="2027-01-14")
    assert m.visit(pid)["original_reading"] == 1300
    _same_after_rebuild(m)


def test_a_packaged_task_points_at_its_package(m):
    _, look, _, pid = _weekly(m)
    with pytest.raises(Invalid, match="done on the visits of Friday round"):
        m.defer_visit(look, "2027-01-12", "x")
    m.pause_package(pid, "Strike")
    with pytest.raises(Invalid, match="is paused"):
        m.defer_visit(pid, "2027-01-12", "x")


def test_a_package_with_a_legal_task_on_the_visit(m):
    pump = m.create_position("Pump 1")["id"]
    look = m.create_task(pump, "Look over", 1, "weeks")["id"]
    law = m.create_task(pump, "Relief valve", 2, "weeks", source="statutory")["id"]
    pid = m.create_package("Round", position_id=pump, every=1, unit="weeks", weekday="friday", anchor="2027-01-08",
                           tasks=[look, {"task_id": law, "visit_rule": "nth", "every_nth": 2}])["id"]
    with pytest.raises(Invalid, match="requires this: Relief valve"):
        m.skip_visit(pid, "x")
    m.skip_visit(pid, "x", legal_ok=True)
    assert m.visit(pid)["law"] == []  # not on visit 2
    assert m.skip_visit(pid, "x")["due"] == "2027-01-22"


def test_the_forecast_goes_by_the_new_date(m):
    from backend.maintenance.forecasting.tasks import _lib_task

    _, tid = _check(m)
    m.defer_visit(tid, "2027-02-05", "x")
    found, why = _lib_task(m, m._get(tid, "Task"), None, date(2027, 12, 31))
    assert why is None and found[3] == "2027-02-05"


def test_older_logs_have_nothing_new(m, clock):
    """Nothing put off, skipped or set: no new events and no new fields, on the task, package or job."""
    _, look, _, pid = _weekly(m)
    _, tid = _check(m)
    wos = m.generate(30)["work_orders"]
    assert {w["due"] for w in wos} == {"2027-01-08", "2027-01-23"} and all("visit" not in w for w in wos)
    assert "visit" not in m.package(pid) and "visit" not in m._task_view(m._get(tid, "Task"))
    types = {e["type"] for e in m.s.events(m.org, 500)}
    assert not {t for t in types if t.startswith(("visit.", "workspace.", "service.")) or "visit_set" in t}


def test_a_products_own_task_has_no_visit_to_move(m):
    root = m.create_product("P-200 pump", part_number="P-200", rev="B")["id"]
    task = m.create_task(root, "Service", 3, "months")["id"]
    seen = m.visit(task)
    assert seen["can"] is False and "settings" not in seen


def test_a_packages_skipped_visits_are_read_by_date(m):
    """Which visits were dealt with by a skip, off the package's node: each by its own date (whatever it had
    been put off to), gone once it's put back."""
    *_, pid = _weekly(m)
    assert m.skipped_visits(m._get(pid, "WorkPackage")) == []
    m.defer_visit(pid, "2027-01-12", "Wet")
    m.skip_visit(pid, "Closed that week")
    found = m.skipped_visits(m._get(pid, "WorkPackage"))
    assert [(v["visit_on"], v["through"], v["missed"], v["reading"]) for v in found] == [("2027-01-08", "2027-01-08", 0, None)]
    assert found[0]["reason"] == "Closed that week" and found[0]["on"] == m.today()
    m.skip_visit(pid, "And the next")
    assert [v["visit_on"] for v in m.skipped_visits(m._get(pid, "WorkPackage"))] == ["2027-01-08", "2027-01-15"]
    m.put_visit_back(pid)
    assert [v["visit_on"] for v in m.skipped_visits(m._get(pid, "WorkPackage"))] == ["2027-01-08"]
    _same_after_rebuild(m)


# -- a planned visit's date changed by hand

def test_a_planned_visits_due_date_goes_later_only_by_defer(m, clock):
    _, tid = _check(m)
    wo = m.generate(60)["work_orders"][0]
    due = wo["due"]
    later = (date.fromisoformat(due) + timedelta(days=3)).isoformat()
    sooner = (date.fromisoformat(due) - timedelta(days=2)).isoformat()
    assert wo["is_visit"] is True and [w["is_visit"] for w in m.work_orders("open")] == [True]
    for asked, words in ((later, "use Defer to move it later"), ("", "keeps a due date")):
        with pytest.raises(Invalid, match=words) as err:
            m.update_work_order(wo["id"], title="New title", due=asked)
        assert "visits.defer" in err.value.agent
    assert m.work_order(wo["id"])["title"] == wo["title"]  # nothing of it is kept
    assert m.update_work_order(wo["id"], title="New title", due=due)["title"] == "New title"  # the same date, sent back
    assert m.update_work_order(wo["id"], due=sooner)["due"] == sooner
    assert m.update_work_order(wo["id"], due=due)["due"] == due  # back to its own date
    assert m.defer_visit(wo["id"], later, "Waiting for the kit")["due"] == later
    after = m.update_work_order(wo["id"], due=due)
    assert after["due"] == after["visit"]["due"] == due and after["visit"]["original_due"] == due
    with pytest.raises(Invalid, match="use Defer"):
        m.update_work_order(wo["id"], due=later)
    _same_after_rebuild(m)


def test_a_packages_visit_goes_later_only_by_defer_and_other_jobs_keep_their_dates(m, clock):
    pump, tid = _check(m)
    look = m.create_task(pump, "Look", 1, "weeks")["id"]
    pid = m.create_package("Round", position_id=pump, every=1, unit="weeks", tasks=[look])["id"]
    wo = m.raise_package_visit(pid)["work_order"]
    assert wo["is_visit"] is True
    with pytest.raises(Invalid, match="is a planned visit: use Defer"):
        m.update_work_order(wo["id"], due="2030-01-01")
    fix = m.open_work_order(pump, "Fix the leak", due="2027-01-20")
    flood = m.create_task(pump, "Pump out", 1, "months", trigger={"kind": "event", "event_type": "Flood"})["id"]
    on_event = m.open_work_order(pump, "Pump out", task_id=flood, due="2027-01-20")
    own = m.open_work_order(pump, "Look now", task_id=look, due="2027-01-20")  # a package's task, on its own job
    undated = m.open_work_order(pump, "Check", task_id=tid)
    for job in (fix, on_event, own):
        assert job["is_visit"] is False
        assert m.update_work_order(job["id"], due="2030-01-01")["due"] == "2030-01-01"
    # A planned task's job raised with no date takes its visit's, not a later one.
    assert undated["is_visit"] is False
    with pytest.raises(Invalid, match="is a planned visit: use Defer"):
        m.update_work_order(undated["id"], due="2030-01-01")
    own_date = m.visit(tid)["due"]
    assert m.update_work_order(undated["id"], due=own_date)["due"] == own_date
    assert m.update_work_order(fix["id"], due="")["due"] is None


def test_a_visit_that_cant_be_put_off_now_says_why(m, clock):
    pump, _ = _check(m)
    wo = m.generate(60)["work_orders"][0]
    m.take_out_of_service(pump, "Rebuild")
    with pytest.raises(Invalid, match="can't move later now. .* is out of service"):
        m.update_work_order(wo["id"], due="2030-01-01")
