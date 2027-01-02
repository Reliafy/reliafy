"""Work packages: what happens when their visits meet. An overhaul covers a service that falls due near it, an
oil change waits for the shutdown, and every read tells the same story. The first three tests are worked out
by hand, with their exact dates. All synthetic data."""

import os
from datetime import date, datetime, time, timezone

import pytest

from backend.maintenance import service
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore

CLOCK = {"today": date(2027, 1, 1)}


@pytest.fixture()
def m(monkeypatch):
    monkeypatch.setattr(service.time_zones, "today", lambda name=None: CLOCK["today"])
    monkeypatch.setattr(service.time_zones, "now", lambda: datetime.combine(CLOCK["today"], time(12), tzinfo=timezone.utc))
    CLOCK["today"] = date(2027, 1, 1)
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-meet", "tester")


def _on(m, day):
    """The calendar moves on to ``day``."""
    CLOCK["today"] = date.fromisoformat(day)
    m._memo.clear()


def _same_after_rebuild(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _events(m, type_):
    return [e["payload"] for e in reversed(m.s.events(m.org, 5000)) if e["type"] == type_]


def _drive(m, quarterly_from="2027-02-15", when_covered=None, timing="from_last_visit"):
    """The conveyor drive: a monthly inspection (first Monday), a quarterly service counted from the last
    visit, and an overhaul on the first Tuesday of November that covers both."""
    drive = m.create_position("Conveyor drive")["id"]
    t = {name: m.create_task(drive, name, every, unit)["id"] for name, every, unit in (
        ("Look over the drive", 1, "months"), ("Change the oil filter", 3, "months"), ("Rebuild the gearbox", 1, "years"))}
    monthly = m.create_package("Monthly inspection", position_id=drive, every=1, unit="months", weekday="monday", nth=1,
                               anchor="2027-01-01", tolerance=3, tasks=[t["Look over the drive"]])["id"]
    service_ = m.create_package("Quarterly service", position_id=drive, timing=timing, every=3, unit="months",
                                anchor=quarterly_from, tolerance=14, tasks=[t["Change the oil filter"]])["id"]
    annual = m.create_package("Annual overhaul", position_id=drive, every=1, unit="years", weekday="tuesday", nth=1,
                              month=11, anchor="2027-01-01", tasks=[t["Rebuild the gearbox"]])["id"]
    m.set_package_overlap(monthly, early_days=3)
    m.set_package_overlap(service_, early_days=30, when_covered=when_covered)
    m.set_package_overlap(annual, covers=[service_, monthly])
    return {"drive": drive, "monthly": monthly, "quarterly": service_, "annual": annual, "tasks": t}


def _rows(m, package_id, until):
    return m.visits_ahead(package_id, until)["visits"]


def _held(m, package_id, until):
    return [r["on"] for r in _rows(m, package_id, until) if r["how"] != "covered"]


def _covered(m, package_id, until):
    return [(r["due"], r["on"], r["with"]["name"]) for r in _rows(m, package_id, until) if r["how"] == "covered"]


# -- worked by hand --------------------------------------------------------------------------------------

def test_overhaul_covers_the_quarterly_and_the_monthly(m):
    d = _drive(m)
    assert _held(m, d["annual"], "2028-12-31") == ["2027-11-02", "2028-11-07"]
    assert _held(m, d["quarterly"], "2028-12-31") == [
        "2027-02-15", "2027-05-15", "2027-08-15", "2028-02-02", "2028-05-02", "2028-08-02"]
    assert _covered(m, d["quarterly"], "2028-12-31") == [
        ("2027-11-15", "2027-11-02", "Annual overhaul"), ("2028-11-02", "2028-11-07", "Annual overhaul")]
    assert _held(m, d["monthly"], "2027-12-31") == [
        "2027-01-04", "2027-02-01", "2027-03-01", "2027-04-05", "2027-05-03", "2027-06-07", "2027-07-05", "2027-08-02",
        "2027-09-06", "2027-10-04", "2027-12-06"]
    assert _covered(m, d["monthly"], "2027-12-31") == [("2027-11-01", "2027-11-02", "Annual overhaul")]
    # Covered visits count: December's is the 12th.
    assert _rows(m, d["monthly"], "2027-12-31")[-1]["number"] == 12


def test_overhaul_covers_the_quarterly_and_it_keeps_its_dates(m):
    d = _drive(m, when_covered="keep")
    assert _held(m, d["quarterly"], "2028-12-31") == [
        "2027-02-15", "2027-05-15", "2027-08-15", "2028-02-15", "2028-05-15", "2028-08-15"]
    assert _covered(m, d["quarterly"], "2028-12-31") == [
        ("2027-11-15", "2027-11-02", "Annual overhaul"), ("2028-11-15", "2028-11-07", "Annual overhaul")]


def test_a_near_miss_is_held(m):
    d = _drive(m, quarterly_from="2027-01-15")
    assert "2027-10-15" in _held(m, d["quarterly"], "2027-10-31")
    assert _covered(m, d["quarterly"], "2027-12-31") == []


def _pump(m, when_covered=None, timing="fixed"):
    pump = m.create_position("Pump")["id"]
    meter = m.add_point(pump, "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 0, on="2027-01-01")
    m.set_operating_plan(pump, {"background": {"kind": "rate", "amount": 7, "per": "day"}}, from_="2027-01-01")
    service_ = m.create_package("250 h service", position_id=pump, timing=timing, every=250, unit="hours",
                                anchor="2027-01-01", anchor_reading=0, tolerance=10, tolerance_unit="days",
                                tasks=[m.create_task(pump, "Change the oil", 250, "hours")["id"]])["id"]
    overhaul = m.create_package("Half-yearly overhaul", position_id=pump, every=1, unit="years", anchor="2027-07-01",
                                tasks=[m.create_task(pump, "Overhaul the pump", 1, "years")["id"]])["id"]
    m.set_package_overlap(service_, early_days=10, when_covered=when_covered)
    m.set_package_overlap(overhaul, covers=[service_])
    return {"pump": pump, "meter": meter, "service": service_, "overhaul": overhaul}


@pytest.mark.parametrize("timing", ["fixed", "from_last_visit"])
@pytest.mark.parametrize("clock, after", [("restart", ("2027-08-05", 1517)), ("keep", ("2027-08-03", 1500))])
def test_an_overhaul_covers_a_service_by_hours(m, timing, clock, after):
    d = _pump(m, when_covered=clock, timing=timing)
    held = [(r["on"], r["hours"]) for r in _rows(m, d["service"], "2027-08-31") if r["how"] == "held"]
    assert held == [("2027-02-05", 250), ("2027-03-13", 500), ("2027-04-18", 750), ("2027-05-23", 1000), after]
    assert _covered(m, d["service"], "2027-08-31") == [("2027-06-28", "2027-07-01", "Half-yearly overhaul")]


def _gearbox(m, when_covered=None, tolerance=None):
    """An oil change last done on 10 March that needs the shutdown (the first Tuesday of February, May, August
    and November)."""
    box = m.create_position("Gearbox")["id"]
    shut = m.create_package("Quarterly shutdown", position_id=box, every=3, unit="months", weekday="tuesday", nth=1,
                            anchor="2027-02-01", tasks=[m.create_task(box, "Isolate and lock out", 3, "months")["id"]])["id"]
    m.set_package_shutdown(shut, {"duration_hours": 72})
    oil = m.create_package("Gearbox oil change", position_id=box, timing="from_last_visit", every=6, unit="months",
                           anchor="2027-03-10", tolerance=tolerance,
                           tasks=[m.create_task(box, "Change the gearbox oil", 6, "months")["id"]])["id"]
    return {"box": box, "shut": shut, "oil": oil}


def _oil_done_in_march(m, when_covered=None, tolerance=None):
    d = _gearbox(m, tolerance=tolerance)
    for day in ("2027-02-02",):
        _on(m, day)
        _done(m, d["shut"], day)
    _on(m, "2027-03-10")
    _done(m, d["oil"], "2027-03-10")
    m.set_package_overlap(d["oil"], needs=[d["shut"]], when_covered=when_covered)
    return d


def _done(m, package_id, day):
    """Its next visit's job raised, and finished on ``day``."""
    return _close(m, m.raise_package_visit(package_id)["work_order"]["id"], day)


def _close(m, job_id, day=None):
    wo = m.s.node(m.org, job_id)
    for i, line in enumerate(wo["checklist"]):
        if not line.get("done"):
            m.check_item(job_id, i, True)
    return m.close_work_order(job_id, on=day)


def test_an_oil_change_that_needs_the_shutdown(m):
    d = _oil_done_in_march(m)
    rows = [(r["due"], r["on"], r["how"], r["days"]) for r in _rows(m, d["oil"], "2029-02-01")]
    assert rows == [("2027-09-10", "2027-08-03", "needs", -38), ("2028-02-03", "2028-02-01", "needs", -2),
                    ("2028-08-01", "2028-08-01", "needs", 0), ("2029-02-01", "2028-11-07", "needs", -86)]


def test_an_oil_change_that_needs_the_shutdown_and_keeps_its_dates(m):
    d = _oil_done_in_march(m, when_covered="keep")
    rows = _rows(m, d["oil"], "2029-09-10")
    assert [(r["due"], r["days"]) for r in rows] == [
        ("2027-09-10", -38), ("2028-03-10", -38), ("2028-09-10", -40), ("2029-03-10", -32), ("2029-09-10", -34)]


def test_a_needed_visit_with_none_before_it_falls_due_is_held_and_marked(m):
    d = _oil_done_in_march(m)
    m.retire_package(d["shut"])
    assert _rows(m, d["oil"], "2027-12-31")[0]["how"] == "held"  # a retired package can't be waited for
    m.restore_package(d["shut"])
    m.update_package(d["shut"], every=12, anchor="2027-11-01")
    row = _rows(m, d["oil"], "2027-12-31")[0]
    assert (row["due"], row["on"], row["how"]) == ("2027-09-10", "2027-09-10", "held")
    assert [x["name"] for x in row["none_in_time"]] == ["Quarterly shutdown"]


# -- the work orders -------------------------------------------------------------------------------------

def _jobs(m, package_id, *status):
    found = [w for w in m.s.inn(m.org, package_id, "RAISED_FROM") if not status or w["status"] in status]
    return sorted(found, key=lambda w: w["number"])


def _year(m, packages, start, end, notice=7):
    """The daily run from ``start`` to ``end``, each job done on the day it's due. On Neo4j, where a year of them
    takes minutes, only on the days something comes up: a visit's, and a notice ahead of it."""
    days = range(date.fromisoformat(start).toordinal(), date.fromisoformat(end).toordinal() + 1)
    if os.environ.get("MAINTENANCE_TEST_GRAPH") == "neo4j":
        _on(m, start)
        on = {date.fromisoformat(r[k]).toordinal() for pid in packages for r in _rows(m, pid, end) for k in ("due", "on")}
        days = sorted({days[0], days[-1], *(x for b in on for x in (b - notice, b) if x in days)})
    for day in (date.fromordinal(x).isoformat() for x in days):
        _on(m, day)
        m.generate(notice)
        for pid in packages:
            for w in _jobs(m, pid, "open"):
                if w["due"] <= day:
                    _close(m, w["id"], day)


@pytest.mark.parametrize("clock", ["restart", "keep"])
def test_a_year_of_daily_runs_does_what_the_plan_said(m, clock):
    d = _drive(m, when_covered=clock)
    ids = (d["annual"], d["quarterly"], d["monthly"])
    end = "2028-03-10"
    planned = {pid: ([r for r in _rows(m, pid, end)]) for pid in ids}
    _year(m, ids, "2027-01-01", end)
    for pid in ids:
        jobs = _jobs(m, pid)
        assert all(w["status"] == "closed" for w in jobs if w["due"] <= end)
        done = [(w["visit_on"], w["closed"], w["visit_number"]) for w in jobs if w["status"] == "closed"]
        assert done == [(r["due"], r["on"], r["number"]) for r in planned[pid] if r["how"] == "held"]
        covered = [(p["original_due"], p["day"], p["number"]) for p in _events(m, "visit.covered") if p["package_id"] == pid]
        assert covered == [(r["due"], r["on"], r["number"]) for r in planned[pid] if r["how"] == "covered"]
    _same_after_rebuild(m)


def test_a_covered_visit_raises_nothing_and_is_on_record_once_the_overhaul_is_done(m):
    d = _drive(m)
    _year(m, (d["annual"], d["quarterly"], d["monthly"]), "2027-01-01", "2027-10-10")
    _on(m, "2027-10-20")
    out = m.generate(30)
    assert [w["title"] for w in out["work_orders"]] == ["Annual overhaul"]
    said = {x["package"]["name"]: x for x in out["packages_covered"]}
    job = _jobs(m, d["annual"], "open")[0]
    assert said["Quarterly service"] == {
        "package": {"id": d["quarterly"], "name": "Quarterly service"}, "visit_on": "2027-11-15", "covered_on": "2027-11-02",
        "by": {"id": d["annual"], "name": "Annual overhaul"}, "work_order": {"id": job["id"], "number": job["number"]}}
    assert said["Monthly inspection"]["visit_on"] == "2027-11-01"
    task = m._task_view(m.s.node(m.org, d["tasks"]["Change the oil filter"]))
    assert (task["next_due"], task["overdue"]) == ("2028-02-02", False)
    assert not _events(m, "visit.covered")  # not until the overhaul is done

    _on(m, "2027-11-02")
    _close(m, job["id"], "2027-11-02")
    assert {(p["package_id"], p["original_due"], p["clock"]) for p in _events(m, "visit.covered")} == {
        (d["monthly"], "2027-11-01", "keep"), (d["quarterly"], "2027-11-15", "restart")}
    assert m.package(d["quarterly"])["next_visit"] == "2028-02-02"
    assert m.package(d["monthly"])["next_visit"] == "2027-12-06"
    task = m._task_view(m.s.node(m.org, d["tasks"]["Change the oil filter"]))
    assert task["last_done"] == "2027-08-15"  # covered isn't done
    assert task["overdue"] is False
    _on(m, "2027-11-20")
    assert [w["title"] for w in m.generate(30)["work_orders"]] == ["Monthly inspection"]
    _same_after_rebuild(m)


def _november(m, **kw):
    """The drive on 1 November 2027, with every visit before then held."""
    d = _drive(m, **kw)
    _year(m, (d["annual"], d["quarterly"], d["monthly"]), "2027-01-01", "2027-10-10")
    _on(m, "2027-11-01")
    return d


def test_a_skipped_overhaul_covers_nothing(m):
    d = _november(m)
    assert m.package(d["quarterly"])["next_visit"] == "2028-02-02"
    m.skip_visit(d["annual"], "No crane this year")
    assert m.package(d["quarterly"])["next_visit"] == "2027-11-15"
    assert m.package(d["monthly"])["next_visit"] == "2027-11-01"
    out = m.generate(30)
    assert sorted(w["title"] for w in out["work_orders"]) == ["Monthly inspection", "Quarterly service"]
    assert out["packages_covered"] == []
    _same_after_rebuild(m)


def test_a_cancelled_overhaul_job_is_raised_again_and_still_covers(m):
    d = _november(m)
    m.generate(30)
    m.cancel_work_order(_jobs(m, d["annual"], "open")[0]["id"], "Raised by mistake")
    # Cancelling a job deals with nothing: the overhaul is still due, so it still covers.
    assert m.package(d["annual"])["next_visit"] == "2027-11-02"
    assert m.package(d["quarterly"])["next_visit"] == "2028-02-02"
    m.retire_package(d["annual"])
    assert m.package(d["quarterly"])["next_visit"] == "2027-11-15"


@pytest.mark.parametrize("to, covered", [("2027-11-29", True), ("2027-11-30", False)])
def test_an_overhaul_put_off_covers_only_from_inside_the_window(m, to, covered):
    d = _november(m)
    m.generate(30)
    m.defer_visit(d["annual"], to=to, reason="Waiting for the bearings")
    row = _rows(m, d["quarterly"], "2027-12-31")[0]
    assert (row["due"], row["how"]) == ("2027-11-15", "covered" if covered else "held")
    if covered:
        assert row["on"] == to and m.package(d["quarterly"])["next_visit"] == "2028-02-29"
    else:
        assert m.package(d["quarterly"])["next_visit"] == "2027-11-15"
    # The monthly, due 1 November with 3 days, is due again either way.
    assert _rows(m, d["monthly"], "2027-12-31")[0]["how"] == "held"


def test_an_overhaul_nobody_starts_stops_covering_when_the_window_ends(m):
    d = _november(m)
    m.generate(30)
    _on(m, "2027-11-04")
    assert _rows(m, d["monthly"], "2027-12-31")[0]["how"] == "covered"
    _on(m, "2027-11-05")
    row = _rows(m, d["monthly"], "2027-12-31")[0]
    assert (row["due"], row["how"]) == ("2027-11-01", "held")  # due again, never lost
    assert [w["title"] for w in m.generate(7)["work_orders"]] == ["Monthly inspection"]


def test_a_started_overhaul_covers_from_the_day_it_started(m):
    d = _november(m)
    m.generate(30)
    job = _jobs(m, d["annual"], "open")[0]["id"]
    _on(m, "2027-11-03")
    m.set_work_status(job, "in_progress")
    _on(m, "2027-11-20")  # still going: the monthly's window has ended, but it was covered on the 3rd
    assert _rows(m, d["monthly"], "2027-12-31")[0]["how"] == "covered"
    assert "Monthly inspection" not in [w["title"] for w in m.generate(7)["work_orders"]]
    # The one after comes due while it's still open: raised, and the cover goes on record.
    _on(m, "2027-12-06")
    assert [w["title"] for w in m.generate(7)["work_orders"]] == ["Monthly inspection"]
    assert [(p["original_due"], p["day"]) for p in _events(m, "visit.covered")] == [("2027-11-01", "2027-11-03")]
    _close(m, job, "2027-12-06")
    assert [p["original_due"] for p in _events(m, "visit.covered")] == ["2027-11-01", "2027-11-15"]
    _same_after_rebuild(m)


def test_a_small_job_nobody_has_touched_is_cancelled_as_covered(m):
    d = _november(m)
    m.update_package(d["annual"], weekday="tuesday", nth=1, month=12)  # not due yet: the quarterly's job is raised for itself
    m.generate(14)
    small = _jobs(m, d["quarterly"], "open")[0]
    assert small["visit_on"] == "2027-11-15"
    m.update_package(d["annual"], weekday="tuesday", nth=1, month=11)
    out = m.generate(14)
    assert m.s.node(m.org, small["id"])["status"] == "cancelled"
    said = next(x for x in out["packages_covered"] if x["package"]["id"] == d["quarterly"])
    assert said["cancelled"] == {"id": small["id"], "number": small["number"]}
    assert _jobs(m, d["quarterly"], "open") == []
    _same_after_rebuild(m)


@pytest.mark.parametrize("touch", ["started", "planned"])
def test_a_small_job_someone_has_touched_is_left_alone(m, touch):
    d = _november(m)
    m.update_package(d["annual"], weekday="tuesday", nth=1, month=12)
    m.generate(14)
    small = _jobs(m, d["quarterly"], "open")[0]["id"]
    if touch == "started":
        m.set_work_status(small, "in_progress")
    else:
        m.update_work_order(small, planned_for="2027-11-12")
    m.update_package(d["annual"], weekday="tuesday", nth=1, month=11)
    m.generate(14)
    assert m.s.node(m.org, small)["status"] in ("open", "in_progress")
    _on(m, "2027-11-12")
    _close(m, small, "2027-11-12")
    assert m.package(d["quarterly"])["next_visit"] == "2028-02-12"
    _same_after_rebuild(m)


def test_a_covered_visit_cant_be_raised_put_off_or_skipped_by_hand(m):
    d = _november(m)
    with pytest.raises(Invalid, match="covered by Annual overhaul on 2 Nov 2027"):
        m.raise_package_visit(d["quarterly"])
    with pytest.raises(Invalid, match="covered by Annual overhaul"):
        m.defer_visit(d["quarterly"], to="2027-11-20", reason="Busy")
    m.set_package_overlap(d["annual"], covers=[d["monthly"]])
    assert m.raise_package_visit(d["quarterly"])["work_order"]["due"] == "2027-11-15"


def test_a_paused_overhaul_covers_nothing_until_its_back(m):
    d = _november(m)
    m.pause_package(d["annual"], "Waiting for a decision")
    assert m.package(d["quarterly"])["next_visit"] == "2027-11-15"
    assert m.package(d["monthly"])["next_visit"] == "2027-11-01"
    m.resume_package(d["annual"])
    assert m.package(d["quarterly"])["next_visit"] == "2028-02-02"


def test_a_paused_service_is_held_and_covered_after(m):
    d = _november(m)
    m.pause_package(d["monthly"], "Line down", until="2027-11-20")
    out = m.generate(30)
    assert "Monthly inspection" not in [x["package"]["name"] for x in out["packages_covered"]]
    _on(m, "2027-11-20")
    assert m.package(d["monthly"])["next_visit"] == "2027-12-06"


def test_covered_visits_count_for_a_task_on_every_third(m):
    drive = m.create_position("Conveyor drive")["id"]
    look, grease = (m.create_task(drive, name, n, "months")["id"] for name, n in (("Look over", 1), ("Grease", 3)))
    monthly = m.create_package("Monthly", position_id=drive, every=1, unit="months", anchor="2027-01-05", tasks=[
        look, {"task_id": grease, "visit_rule": "nth", "every_nth": 3}])["id"]
    big = m.create_package("Big", position_id=drive, every=1, unit="years", anchor="2027-04-05",
                           tasks=[m.create_task(drive, "Rebuild", 1, "years")["id"]])["id"]
    m.set_package_overlap(big, covers=[monthly])
    # Visits 1, 4 (April, covered), 7 and 10: covered or not, the grease stays on every third.
    rows = _rows(m, monthly, "2027-12-31")
    assert [(r["due"], r["how"]) for r in rows if (r["number"] - 1) % 3 == 0] == [
        ("2027-01-05", "held"), ("2027-04-05", "covered"), ("2027-07-05", "held"), ("2027-10-05", "held")]
    _year(m, (big, monthly), "2027-01-01", "2027-11-01")
    done = [w["closed"] for w in _jobs(m, monthly, "closed") if grease in [x["task_id"] for x in w["checklist"]]]
    assert done == ["2027-01-05", "2027-07-05", "2027-10-05"]


# -- done at another's visit -----------------------------------------------------------------------------

def test_one_that_needs_another_is_raised_with_it_and_done_with_it(m):
    d = _oil_done_in_march(m)
    _on(m, "2027-05-04")
    _done(m, d["shut"], "2027-05-04")
    _on(m, "2027-07-20")
    with pytest.raises(Invalid, match="needs Quarterly shutdown"):
        m.raise_package_visit(d["oil"])
    assert m.generate(5)["work_orders"] == []
    out = m.raise_package_visit(d["shut"])
    assert [x["title"] for x in out["with_it"]] == ["Gearbox oil change"]
    oil = _jobs(m, d["oil"], "open")[0]
    assert (oil["due"], oil["visit_on"]) == ("2027-08-03", "2027-09-10")
    assert m.work_order(oil["id"])["visit"]["with"]["name"] == "Quarterly shutdown"
    assert m.package(d["oil"])["next_visits"][0]["on"] == "2027-08-03"
    # The shutdown is put off: the oil change goes with it.
    m.defer_visit(d["shut"], to="2027-08-10", reason="Late parts")
    assert m.s.node(m.org, oil["id"])["due"] == "2027-08-10"
    # Past what it can wait for, it's back on its own date.
    m.defer_visit(d["shut"], to="2027-09-20", reason="Later parts")
    assert m.s.node(m.org, oil["id"])["due"] == "2027-09-10"
    _same_after_rebuild(m)


@pytest.mark.parametrize("clock, following", [("restart", "2028-02-01"), ("keep", "2028-02-01")])
def test_one_done_with_another_counts_from_it_or_keeps_its_dates(m, clock, following):
    d = _oil_done_in_march(m, when_covered=clock)
    ids = (d["shut"], d["oil"])
    planned = [(r["due"], r["on"]) for r in _rows(m, d["oil"], "2029-03-31")]
    _year(m, ids, "2027-03-11", "2028-11-08")
    done = [(w["visit_on"], w["closed"]) for w in _jobs(m, d["oil"], "closed")][1:]
    assert done == planned[:len(done)] and len(done) >= 3 and done[1][1] == following
    assert not [w for w in _jobs(m, d["oil"]) if w["status"] == "cancelled"]
    _same_after_rebuild(m)


@pytest.mark.parametrize("clock", ["restart", "keep"])
def test_a_round_joins_the_inspection(m, clock):
    drive = m.create_position("Conveyor drive")["id"]
    host = m.create_package("Inspection", position_id=drive, every=1, unit="months", weekday="monday", nth=1,
                            anchor="2027-01-01", tasks=[m.create_task(drive, "Look", 1, "months")["id"]])["id"]
    lube = m.create_package("Lubrication", position_id=drive, every=1, unit="months", day=3, anchor="2027-01-03", tolerance=3,
                            tasks=[m.create_task(drive, "Grease", 1, "months")["id"]])["id"]
    m.set_package_overlap(lube, joins=[host], early_days=3, when_covered=clock)
    rows = _rows(m, lube, "2027-06-30")
    planned = [(r["due"], r["on"], r["how"]) for r in _rows(m, lube, "2027-08-31")]
    if clock == "keep":
        # Mondays: 4 Jan, 1 Feb, 1 Mar, 5 Apr, 3 May, 7 Jun. The 3rd is within 3 days of all but June's.
        assert [(r["on"], r["how"]) for r in rows] == [
            ("2027-01-04", "joined"), ("2027-02-01", "joined"), ("2027-03-01", "joined"), ("2027-04-05", "joined"),
            ("2027-05-03", "joined"), ("2027-06-03", "held")]
    _year(m, (host, lube), "2027-01-01", "2027-08-31")
    assert [(w["visit_on"], w["closed"]) for w in _jobs(m, lube, "closed")] == [(a, b) for a, b, _ in planned]
    _same_after_rebuild(m)


# -- law and safety --------------------------------------------------------------------------------------

def test_a_visit_with_a_task_required_by_law_is_held_when_covering_would_pass_its_limit(m):
    drive = m.create_position("Conveyor drive")["id"]
    guard = m.create_task(drive, "Check the guards", 3, "months", source="statutory")["id"]
    small = m.create_package("Quarterly guards", position_id=drive, every=3, unit="months", anchor="2027-02-10",
                             tolerance=20, tasks=[guard])["id"]
    big = m.create_package("Overhaul", position_id=drive, every=1, unit="years", anchor="2027-05-01",
                           tasks=[m.create_task(drive, "Rebuild", 1, "years")["id"]])["id"]
    m.set_package_overlap(small, early_days=20)
    out = m.set_package_overlap(big, covers=[small])
    assert [w["kind"] for w in out["warnings"]] == ["limit_no_room"]
    assert "Check the guards would go past its own limit" in out["warnings"][0]["text"]
    rows = _rows(m, small, "2027-12-31")
    assert [r["how"] for r in rows] == ["held"] * 4
    assert rows[1]["kept_for"]["task"]["name"] == "Check the guards"
    flags = m.package_strategy(drive)["flags"]
    assert [(f["kind"], f["package"], f["covers"]) for f in flags if f["kind"] == "limit_no_room"] == [("limit_no_room", small, big)]
    _year(m, (big, small), "2027-01-01", "2027-06-01")
    assert [w["closed"] for w in _jobs(m, small, "closed")] == ["2027-02-10", "2027-05-10"]
    # The same task without the law: covered.
    m.update_task(guard, source="manual")
    assert _covered(m, small, "2028-12-31")


# -- hours, as the readings come in ----------------------------------------------------------------------

def test_a_service_by_hours_goes_in_and_out_of_the_window_as_readings_come(m):
    d = _pump(m)
    _year(m, (d["service"], d["overhaul"]), "2027-01-01", "2027-06-01")
    assert _covered(m, d["service"], "2027-08-01") == [("2027-06-28", "2027-07-01", "Half-yearly overhaul")]
    # It has run more than planned: 1,250 h comes on 11 June, more than 10 days before the overhaul.
    m.record_reading(d["meter"], 1180, on="2027-06-01")
    row = _rows(m, d["service"], "2027-08-01")[0]
    assert (row["due"], row["how"], row["hours"]) == ("2027-06-11", "held", 1250)
    _same_after_rebuild(m)


# -- on record -------------------------------------------------------------------------------------------

def test_the_history_and_the_record_of_a_covered_visit(m):
    d = _november(m)
    m.generate(30)
    _on(m, "2027-11-02")
    job = _jobs(m, d["annual"], "open")[0]["id"]
    _close(m, job, "2027-11-02")
    seen = m.visit_history(d["quarterly"])
    assert seen["covered"] == 1
    row = seen["visits"][0]
    assert (row["original_due"], row["outcome"], row["covered_by"]["name"], row["covered_by"]["on"]) == (
        "2027-11-15", "covered", "Annual overhaul", "2027-11-02")
    assert m.package(d["annual"])["next_visit"] == "2028-11-07"


# -- the same story everywhere ---------------------------------------------------------------------------

def _costed(m, d):
    """What each visit costs and takes: a call-out, the work and its hours."""
    for pid, task, call_out, cost, hours in (
            (d["monthly"], "Look over the drive", 150, 80, 1), (d["quarterly"], "Change the oil filter", 400, 900, 6),
            (d["annual"], "Rebuild the gearbox", 2500, 12000, 60)):
        m.set_package_visit_cost(pid, call_out)
        m.set_task_cost(d["tasks"][task], cost)
        m.set_task_resources(d["tasks"][task], {"labour": [{"trade": "Fitter", "people": 1, "hours": hours}]})


def test_a_plans_year_with_and_without_the_links(m):
    from backend.maintenance import plan_year

    d = _drive(m)
    _costed(m, d)
    with_links = plan_year.year_of(m, [d["drive"]], 12)
    m.set_package_overlap(d["annual"], covers=[])
    without = plan_year.year_of(m, [d["drive"]], 12)
    assert {k: without["totals"][k] for k in ("jobs", "cost", "labour_hours")} == {
        "jobs": 17, "cost": 22460, "labour_hours": 96}
    assert {k: with_links["totals"][k] for k in ("jobs", "cost", "labour_hours")} == {
        "jobs": 15, "cost": 20930, "labour_hours": 89}
    said = {p["name"]: (p["before"]["count"], p["after"]["count"]) for p in plan_year.before_after(without, with_links)["packages"]}
    assert said == {"Monthly inspection": (12, 11), "Quarterly service": (4, 3)}


def test_a_draft_of_a_link_shows_the_year_before_and_after(m):
    d = _drive(m)
    _costed(m, d)
    m.set_package_overlap(d["annual"], covers=[])
    plan = m.create_plan(d["drive"])
    draft = m.open_draft("The overhaul covers the service", [
        {"do": "packages.set_overlap", "args": {"package_id": d["annual"], "covers": [d["quarterly"], d["monthly"]]}}], plan["id"])
    year = m.preview_draft(draft["id"])["year"]
    assert [(year[k]["jobs"], year[k]["cost"], year[k]["labour_hours"]) for k in ("before", "after")] == [(17, 22460, 96), (15, 20930, 89)]
    assert _covered(m, d["quarterly"], "2027-12-31") == []  # only a draft
    m.issue_draft(draft["id"])
    assert _covered(m, d["quarterly"], "2027-12-31") == [("2027-11-15", "2027-11-02", "Annual overhaul")]
    _same_after_rebuild(m)


@pytest.mark.parametrize("linked, hours", [(True, 60), (False, 64)])
def test_a_covered_shutdown_isnt_planned_out_of_use(m, linked, hours):
    d = _drive(m, timing="fixed")
    m.set_package_shutdown(d["quarterly"], {"duration_hours": 4})
    m.set_package_shutdown(d["annual"], {"duration_hours": 48})
    if not linked:
        m.set_package_overlap(d["annual"], covers=[])
    rows = m._ops_shutdown_packages(date(2027, 1, 1), date(2027, 12, 31))
    assert sum(w["hours"] for row in rows for w in row["windows"]) == hours


def test_every_read_has_the_same_dates(m):
    from backend.maintenance import forecast_details, kept_year
    from backend.maintenance.position_forecast import position_forecast

    d = _drive(m)
    held = {name: _held(m, d[key], "2027-12-31") for name, key in (
        ("Look over the drive", "monthly"), ("Change the oil filter", "quarterly"), ("Rebuild the gearbox", "annual"))}
    year = kept_year.year(m)
    assert {t["name"]: t["days"] for t in year.tasks.values()} == held
    fc = position_forecast(m, d["drive"], None, "month", end="2027-12-31")
    assert {t["name"]: t["dates"] for t in fc["tasks"]} == held
    fd = forecast_details.forecast_details(m, d["drive"], basis="calendar", period="month", end="2027-12-31")
    assert {t["name"]: t["dates"] for t in fd["tasks"]} == held


def test_the_package_page_says_which_visits_are_covered(m):
    d = _drive(m)
    page = m.package(d["quarterly"])
    assert [v["on"] for v in page["next_visits"][:4]] == ["2027-02-15", "2027-05-15", "2027-08-15", "2028-02-02"]
    assert [(v["on"], v["covered"]["on"], v["covered"]["text"]) for v in page["covered_visits"]] == [
        ("2027-11-15", "2027-11-02", "Covered by Annual overhaul on 2 Nov 2027")]


def test_links_are_tried_without_saving_them(m):
    d = _drive(m, when_covered="keep")
    m.set_package_overlap(d["annual"], covers=[])
    before, events = m.s.snapshot(), len(m.s.events(m.org, 5000))
    tried = m.preview_package_overlap(d["annual"], covers=[d["quarterly"]])
    said = {x["package"]["name"]: x["visits"] for x in [tried, *tried["others"]]}
    assert [v["on"] for v in said["Annual overhaul"]] == ["2027-11-02", "2028-11-07"]
    assert [(v["due"], v["how"], (v["with"] or {}).get("name")) for v in said["Quarterly service"]] == [
        ("2027-02-15", "held", None), ("2027-05-15", "held", None), ("2027-08-15", "held", None),
        ("2027-11-15", "covered", "Annual overhaul"), ("2028-02-15", "held", None), ("2028-05-15", "held", None)]
    assert m.s.snapshot() == before and len(m.s.events(m.org, 5000)) == events
    assert _covered(m, d["quarterly"], "2027-12-31") == []  # and the reads after it are as they were
    with pytest.raises(Invalid, match="itself"):
        m.preview_package_overlap(d["annual"], covers=[d["annual"]])
    m.set_package_overlap(d["annual"], covers=[d["quarterly"]])
    assert _covered(m, d["quarterly"], "2027-12-31") == [("2027-11-15", "2027-11-02", "Annual overhaul")]


def test_whats_due_soon_the_calendar_and_the_strategy_leave_out_a_covered_visit(m):
    d = _november(m)
    m.generate(1)
    due = {t["name"]: t["next_due"] for t in m.due_tasks(30)}
    assert "Change the oil filter" not in due and "Look over the drive" not in due and due["Rebuild the gearbox"] == "2027-11-02"
    on = {day["on"]: [e["name"] for e in day["entries"]] for day in m.calendar("2027-11-01", "2027-12-10")["days"] if day["entries"]}
    assert on == {"2027-11-02": ["Annual overhaul"], "2027-12-06": ["Monthly inspection"]}
    rows = {p["name"]: [(v["due"], v["how"]) for v in p["visits"][:2]] for p in m.package_strategy(d["drive"])["packages"]}
    assert rows["Quarterly service"] == [("2027-11-15", "covered"), ("2028-02-02", "held")]


def test_a_jobs_page_says_what_it_covers_and_whats_done_with_it(m):
    d = _november(m)
    lube = m.create_package("Oil change", position_id=d["drive"], every=1, unit="years", anchor="2027-11-04",
                            tasks=[m.create_task(d["drive"], "Change the gearbox oil", 1, "years")["id"]])["id"]
    m.set_package_overlap(lube, joins=[d["annual"]], early_days=5)
    m.raise_package_visit(d["annual"])
    host, oil = _jobs(m, d["annual"], "open")[0], _jobs(m, lube, "open")[0]
    page = m.work_order(host["id"])
    assert [(r["how"], r["id"], r["by_hand"]) for r in page["related"]] == [("done_with", oil["id"], False)]
    assert {(c["package"]["name"], c["visit_on"], c["covered_on"]) for c in page["covered_visits"]} == {
        ("Quarterly service", "2027-11-15", "2027-11-02"), ("Monthly inspection", "2027-11-01", "2027-11-02")}
    assert [(r["how"], r["id"]) for r in m.work_order(oil["id"])["related"]] == [("done_with", host["id"])]
    covered = sorted(page["covered_visits"], key=lambda c: c["visit_on"])
    _on(m, "2027-11-02")
    _close(m, host["id"], "2027-11-02")
    page = m.work_order(host["id"])
    assert sorted(page["covered_visits"], key=lambda c: c["visit_on"]) == covered  # on record now
    assert [r["id"] for r in page["related"]] == [oil["id"]]


def test_the_next_shut_isnt_one_a_bigger_shut_covers(m):
    plant = m.create_position("Plant")["id"]
    small, big = (m.create_package(name, position_id=plant, every=1, unit=unit, anchor=anchor, tolerance=20,
                                   tasks=[m.create_task(plant, f"{name} work", 1, unit)["id"]])["id"]
                  for name, unit, anchor in (("Monthly shut", "months", "2027-01-20"), ("Yearly shut", "years", "2027-02-01")))
    for pid in (small, big):
        m.set_package_shutdown(pid, {"duration_hours": 8})
    m.set_package_overlap(big, covers=[small])
    assert {x["package"]["name"]: x["next"] for x in m.shutdowns_for(plant)} == {
        "Monthly shut": "2027-02-20", "Yearly shut": "2027-02-01"}


def test_two_visits_arent_done_at_one_stop(m):
    """The job open at a stop has it: the package's next visit goes to a later one, or its own date."""
    drive = m.create_position("Conveyor drive")["id"]
    host = m.create_package("Inspection", position_id=drive, every=7, unit="weeks", anchor="2027-01-07",
                            tasks=[m.create_task(drive, "Look", 7, "weeks")["id"]])["id"]
    lube = m.create_package("Lubrication", position_id=drive, every=20, unit="days", anchor="2027-01-23", tolerance=5,
                            tasks=[m.create_task(drive, "Grease", 20, "days")["id"]])["id"]
    m.set_package_overlap(lube, needs=[host], early_days=60, when_covered="keep")
    planned = [(r["due"], r["on"], r["how"]) for r in _rows(m, lube, "2027-03-31")]
    assert planned == [("2027-01-23", "2027-01-07", "needs"), ("2027-02-12", "2027-02-12", "held"),
                       ("2027-03-04", "2027-02-25", "needs"), ("2027-03-24", "2027-03-24", "held")]
    m.generate(21)
    assert [(w["visit_on"], w["due"]) for w in _jobs(m, lube, "open")] == [("2027-01-23", "2027-01-07")]
    assert [(r["due"], r["on"]) for r in _rows(m, lube, "2027-03-31")] == [p[:2] for p in planned]


def test_two_packages_done_at_one_stop_cost_one_call_out(m):
    from backend.maintenance import plan_year

    drive = m.create_position("Conveyor drive")["id"]
    motor = m.create_position("Motor", parent_id=drive)["id"]
    host = m.create_package("Inspection", position_id=drive, every=1, unit="months", anchor="2027-01-10",
                            tasks=[m.create_task(drive, "Look", 1, "months")["id"]])["id"]
    lube = m.create_package("Lubrication", position_id=drive, every=1, unit="months", anchor="2027-01-12",
                            tasks=[m.create_task(motor, "Grease", 1, "months")["id"]])["id"]
    m.set_package_visit_cost(host, 100)
    m.set_package_visit_cost(lube, 60)
    assert plan_year.year_of(m, [drive, motor], 12)["totals"]["visit_cost"] == 12 * 160
    m.set_package_overlap(lube, joins=[host], early_days=3)
    year = plan_year.year_of(m, [drive, motor], 12)
    assert year["totals"]["visit_cost"] == 12 * 100  # the larger of the two, once a stop
    assert year["packages"][lube]["dates"] == year["packages"][host]["dates"]


def test_performance_counts_a_covered_visit_as_neither_missed_nor_late(m):
    from backend.maintenance.performance.facts import Facts
    from backend.maintenance.performance.visits import Visits

    d = _november(m)
    m.generate(30)
    _on(m, "2027-11-04")
    _close(m, _jobs(m, d["annual"], "open")[0]["id"], "2027-11-04")
    _on(m, "2027-12-01")
    found = Visits(Facts(m, "2027-10-01", "2027-11-30")).rows
    said = {(m.s.node(m.org, r["target"])["name"], r["due"]): r["outcome"] for r in found}
    assert said == {("Annual overhaul", "2027-11-02"): "late", ("Monthly inspection", "2027-10-04"): "on_time"}


# -- with a team's approval rules, and with many assets --------------------------------------------------

def test_the_link_waits_for_approval_and_the_work_it_leads_to_doesnt(monkeypatch):
    from backend.tests.approvals_support import Crew, sent

    crew = Crew(monkeypatch, ("Alex", "Bea", "Cam", "Dana"))
    m = crew.acting("alex")
    d = _drive(m, quarterly_from="2027-11-15", timing="fixed")
    m.set_package_overlap(d["annual"], covers=[])
    crew.rule(["plan_change", "defer_visit", "skip_visit"], [(["bea", "cam"], "any")])
    draft = crew.on("alex").open_draft("The overhaul covers the service", [
        {"do": "packages.set_overlap", "args": {"package_id": d["annual"], "covers": [d["quarterly"], d["monthly"]]}}])["id"]
    request = sent(lambda: crew.on("alex").issue_draft(draft))
    assert _covered(crew.acting("alex"), d["quarterly"], "2027-12-31") == []  # nobody has agreed to it yet
    assert crew.on("bea").answer_approval(request["id"], "approve")["done"] is True
    assert _covered(crew.acting("alex"), d["quarterly"], "2027-12-31") == [("2027-11-15", "2027-11-02", "Annual overhaul")]

    # Raising, covering and closing follow the plan that was agreed to: nobody is asked again.
    crew.day = "2027-10-25"
    out = crew.on("alex").generate(30)
    assert "Quarterly service" in [r["package"]["name"] for r in out["packages_covered"]]
    overhaul = next(w for w in crew.on("alex").work_orders() if w["title"] == "Annual overhaul")
    crew.day = "2027-11-02"
    _close(crew.on("alex"), overhaul["id"], crew.day)
    m = crew.acting("alex")
    assert [e["original_due"] for e in _events(m, "visit.covered") if e["package_id"] == d["quarterly"]] == ["2027-11-15"]
    assert m.package(d["quarterly"])["next_visit"] == "2028-02-15"
    crew.same_after_rebuild()


def test_each_assets_visits_are_worked_out_once(m, monkeypatch):
    """Twice the assets is twice the work, and one read works each package's visits out once."""
    from backend.maintenance import kept_year, visits_meet

    begun = []
    plain = visits_meet._Turn.__init__
    monkeypatch.setattr(visits_meet._Turn, "__init__", lambda self, *a: (begun.append(a[1]["id"]), plain(self, *a))[1])
    counts = []
    for more in (4, 4):
        for _ in range(more):
            _drive(m)
        for read in (lambda: m.packages(), lambda: m.due_tasks(30), lambda: kept_year.year(m)):
            m._memo.clear()
            begun.clear()
            read()
            counts.append(len(begun))
            assert len(begun) == len(set(begun))
    assert counts[3:] == [24, 24, 12]  # three packages an asset; the year is kept for those that haven't changed
