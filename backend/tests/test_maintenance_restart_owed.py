"""A work package restarted while a visit, or a task left off one, was still owed
(visits_owed.py, visit_lateness.py and package_limits.py with restart_visits.py). All synthetic data."""

from datetime import date, datetime, time, timezone

import pytest

from backend.maintenance import service
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore


@pytest.fixture()
def today(monkeypatch):
    class Clock:
        day = date(2026, 9, 1)

        def set(self, text):
            self.day = date.fromisoformat(text)

    clock = Clock()
    monkeypatch.setattr(service.time_zones, "today", lambda name=None: clock.day)
    monkeypatch.setattr(service.time_zones, "now", lambda: datetime.combine(clock.day, time(12), tzinfo=timezone.utc))
    return clock


@pytest.fixture()
def m(today):
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-restart-owed", "tester")


def _same_after_rebuild(m, pkg):
    before, answer = m.s.snapshot(), _package(m, pkg)
    m.s.rebuild()
    assert m.s.snapshot() == before and _package(m, pkg) == answer


def _package(m, pkg):
    m._memo.clear()
    return m.package(pkg)


def _row(m, pkg, name):
    return next(t for t in _package(m, pkg)["tasks"] if t["name"] == name)


def _pump(m, tasks=(("Grease", {}), ("Check guard", {}))):
    """A package every month, made and first visited on 1 Sep 2026."""
    p = m.create_position("Pump")["id"]
    ids = {name: m.create_task(p, name, 1, "months", **kw)["id"] for name, kw in tasks}
    pkg = m.create_package("Monthly", position_id=p, every=1, unit="months", anchor="2026-09-01", tasks=list(ids.values()))
    return {"p": p, "pkg": pkg["id"], **ids}


def _service(m, today):
    """A 500 h service that runs A, B, A, C, with 10,400 h on the counter on 23 Dec 2026."""
    today.set("2026-12-23")
    p = m.create_position("Compressor")["id"]
    meter = m.add_point(p, "Hours", kind="counter", unit="hours")["id"]
    for value, on in ((0, "2026-01-01"), (10_400, "2026-12-23")):
        m.record_reading(meter, value, on=on)
    a, b, c = (m.create_task(p, n, hours, "hours")["id"] for n, hours in (("A", 500), ("B", 1000), ("C", 2000)))
    pkg = m.create_package("500 h service", position_id=p, every=500, unit="hours", anchor_reading=0, tasks=[
        a, {"task_id": b, "visit_rule": "nth", "every_nth": 2}, {"task_id": c, "visit_rule": "nth", "every_nth": 4}])
    return {"p": p, "meter": meter, "pkg": pkg["id"], "A": a, "B": b, "C": c}


def _close(m, wo_id, not_done=(), **kw):
    for line in m.work_order(wo_id)["lines"]:
        if line["task_id"] not in not_done:
            m.mark_line(wo_id, line["task_id"], "done")
    return m.close_work_order(wo_id, not_done=[{"task_id": t, "reason": "No time"} for t in not_done], **kw)


def test_a_visit_that_passed_before_the_restart_is_not_owed(m, today):
    x = _pump(m)
    today.set("2026-12-15")
    owed = _package(m, x["pkg"])
    assert owed["next_visit"] == "2026-09-01" and owed["owed_visit"]["visits_missed"] == 4
    m.restart_schedule("package", x["pkg"], "New pump", on="2026-12-10")
    got = _package(m, x["pkg"])
    assert got["next_visit"] == "2027-01-10" and got["owed_visit"] is None
    assert not any(t["overdue"] for t in got["tasks"])
    m._memo.clear()
    assert m.generate(14)["work_orders"] == []
    # One that has passed since is owed as ever.
    today.set("2027-01-20")
    got = _package(m, x["pkg"])
    assert got["next_visit"] == "2027-01-10" and got["owed_visit"]["days_late"] == 10
    _same_after_rebuild(m, x["pkg"])


def test_a_restart_from_a_day_that_has_passed_owes_the_visits_since(m, today):
    x = _pump(m)
    today.set("2026-12-15")
    m.restart_schedule("package", x["pkg"], "Rebuilt in October", on="2026-10-10")
    got = _package(m, x["pkg"])
    assert got["next_visit"] == "2026-11-10" and got["owed_visit"]["visits_missed"] == 2


def test_a_visit_done_early_before_the_restart_does_not_cover_the_first_one_after(m, today):
    """Its job for 1 Oct is done on 1 Sep, and the pump is swapped that day: 1 Oct is a new visit."""
    x = _pump(m)
    _close(m, m.raise_package_visit(x["pkg"])["work_order"]["id"])
    m._memo.clear()
    _close(m, m.raise_package_visit(x["pkg"])["work_order"]["id"])
    assert _package(m, x["pkg"])["next_visit"] == "2026-11-01"
    m.restart_schedule("package", x["pkg"], "New pump")
    assert _package(m, x["pkg"])["next_visit"] == "2026-10-01"
    _same_after_rebuild(m, x["pkg"])


def test_one_reading_past_two_visits_after_a_restart_at_a_step_brings_both_visits_tasks(m, today):
    x = _service(m, today)
    m.restart_schedule("package", x["pkg"], "Last big service at 8,400 h", reading=10_400, step=3)
    today.set("2027-03-20")
    m.record_reading(x["meter"], 11_450, on="2027-03-18")  # past 10,900 h (A) and 11,400 h (C)
    m._memo.clear()
    [wo] = m.generate(0)["work_orders"]
    assert m.s.node(m.org, wo["id"])["visit_hours"] == 10_900
    assert {line["name"] for line in wo["lines"]} == {"A", "B", "C"}
    _same_after_rebuild(m, x["pkg"])


def test_a_task_left_off_a_visit_is_not_owed_once_its_package_restarts(m, today):
    x = _pump(m, tasks=(("Grease", {}), ("Relief valve test", {"source": "statutory"}), ("Check guard", {})))
    left = (x["Grease"], x["Relief valve test"])
    _close(m, m.raise_package_visit(x["pkg"])["work_order"]["id"], not_done=left)
    today.set("2026-09-20")
    for name in ("Grease", "Relief valve test"):
        row = _row(m, x["pkg"], name)
        assert row["owed"] and row["overdue"] and row["left_off"]["visit_on"] == "2026-09-01"
    m.restart_schedule("package", x["pkg"], "New pump")
    row = _row(m, x["pkg"], "Grease")
    assert not row["owed"] and not row["overdue"] and row["left_off"] is None and row["next_due"] == "2026-10-20"
    # A restart doesn't record one required by law as done: it's still to do.
    row = _row(m, x["pkg"], "Relief valve test")
    assert row["owed"] and row["overdue"] and row["next_due"] == "2026-09-01"
    # Left off a visit since the restart, it's owed again.
    today.set("2026-10-20")
    m._memo.clear()
    _close(m, m.raise_package_visit(x["pkg"])["work_order"]["id"], not_done=[x["Grease"]])
    assert _row(m, x["pkg"], "Grease")["left_off"]["visit_on"] == "2026-10-20"
    _same_after_rebuild(m, x["pkg"])


def test_a_tasks_own_limit_is_checked_from_the_restart(m, today):
    """Greased on 1 Sep and restarted on 20 Sep: the visit on 20 Oct isn't late for a month. A limit set by
    law still counts from when it was last done."""
    x = _pump(m, tasks=(("Grease", {}), ("Relief valve test", {"source": "statutory"})))
    _close(m, m.raise_package_visit(x["pkg"])["work_order"]["id"])
    today.set("2026-09-20")
    m.restart_schedule("package", x["pkg"], "New pump")
    assert _row(m, x["pkg"], "Grease")["own_limit"] is None
    said = _row(m, x["pkg"], "Relief valve test")["own_limit"]
    assert said["text"] == "Due 1 Oct 2026, before its next visit on 20 Oct 2026" and "set by law" in said["why"]


def test_by_hours_too(m, today):
    x = _service(m, today)
    m.set_last_done(x["A"], "2026-12-15", 10_100)  # 500 h on is 10,600 h, before the visit at 10,900 h
    m.restart_schedule("package", x["pkg"], "Compressor swapped", reading=10_400)
    assert [_row(m, x["pkg"], n)["own_limit"] for n in "ABC"] == [None, None, None]


def test_a_task_overdue_when_it_joined_its_package_is_not_once_the_package_restarts(m, today):
    p = m.create_position("Pump")["id"]
    late, law = (m.create_task(p, name, 1, "months", last_done="2026-07-15", **kw)["id"]
                 for name, kw in (("Grease", {}), ("Relief valve test", {"source": "statutory"})))
    pkg = m.create_package("Monthly", position_id=p, every=1, unit="months", anchor="2026-10-01", tasks=[late, law])["id"]
    for name in ("Grease", "Relief valve test"):
        row = _row(m, pkg, name)
        assert row["overdue"] and row["overdue_before_package"]["due"] == "2026-08-15"
    today.set("2026-09-20")
    m.restart_schedule("package", pkg, "New pump")
    row = _row(m, pkg, "Grease")
    assert not row["overdue"] and row["overdue_before_package"] is None and row["next_due"] == "2026-10-20"
    row = _row(m, pkg, "Relief valve test")
    assert row["overdue"] and row["overdue_before_package"]["due"] == "2026-08-15"  # still to do, by law
    _same_after_rebuild(m, pkg)
