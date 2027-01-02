"""The plan's year kept between reads (kept_year.py): after any change, what's brought up to date is what
working it all out again gives, and only what a change could move is worked out."""

from datetime import date, datetime, time, timedelta, timezone

import pytest

from backend.maintenance import kept_year, plan_year, purge, service
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore


@pytest.fixture()
def clock(monkeypatch):
    now = {"on": date(2027, 1, 4)}
    monkeypatch.setattr(service.time_zones, "today", lambda name=None: now["on"])
    monkeypatch.setattr(service.time_zones, "now", lambda: datetime.combine(now["on"], time(12), tzinfo=timezone.utc))
    return now


@pytest.fixture()
def m(clock):
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-kept", "alex")


def _right(m):
    """The kept year says what a fresh one does."""
    kept = kept_year.year(m)
    fresh = kept_year._worked_out(m, kept_year.every_subject(m), 0, 0)
    live = {t["package_id"] for t in kept.tasks.values() if t["package_id"]}
    assert kept.tasks == fresh.tasks
    assert {k: v for k, v in kept.packages.items() if k in live} == fresh.packages


def test_every_event_type_is_placed():
    """Whether a kind of change can move a date is decided when it's made: in none of the lists it would be worked
    out afresh every time, and nobody would know why the calendar is slow."""
    lists = {name: getattr(kept_year, name) for name in ("NEAR", "NO_DATE", "AFRESH", "HOLDS")}
    placed = set().union(*lists.values())
    missing, gone = sorted(set(PROJECTORS) - placed), sorted(placed - set(PROJECTORS))
    assert not missing, f"Say what each can move, in kept_year.py (NEAR, NO_DATE or AFRESH): {missing}"
    assert not gone, f"No such event any more, take out of kept_year.py: {gone}"
    twice = sorted(t for t in placed if sum(t in each for each in lists.values()) > 1)
    assert not twice, f"In more than one list: {twice}"


def _count(monkeypatch) -> list[int]:
    """How many assets, places and items each working out was asked for."""
    asked: list[int] = []
    real = plan_year.year_of
    monkeypatch.setattr(plan_year, "year_of", lambda m, ids, **kw: asked.append(len(ids)) or real(m, ids, **kw))
    return asked


def test_every_kind_of_change_reaches_the_kept_year(m, clock):
    site = m.create_location("North Plant")["id"]
    pumps = [m.create_position(f"Feed pump {x}", location_id=site)["id"] for x in "ABCD"]
    seal = m.create_position("Seal", parent_id=pumps[0])["id"]
    hours = m.add_point(pumps[0], "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(hours, 1000, on="2026-11-01")
    task = {n: m.create_task(at, n, every, unit=unit, **kw)["id"] for n, at, every, unit, kw in (
        ("Grease", pumps[0], 1, "months", {}), ("Oil", pumps[0], 500, "hours", {"last_done": "2026-12-01"}),
        ("Leaks", seal, 2, "weeks", {}), ("Look", pumps[1], 1, "months", {}), ("Test", pumps[2], 1, "years", {}))}
    package = m.create_package("Round", position_id=pumps[0], every=1, unit="months", anchor="2027-02-01",
                               tasks=[{"task_id": task["Grease"]}])["id"]
    _right(m)
    job = {}

    def at(day):
        clock["on"] = date.fromisoformat(day)

    for change in (
            lambda: m.record_reading(hours, 1900, on="2027-01-01"),
            lambda: m.add_package_task(package, task["Leaks"]),
            lambda: m.update_task(task["Look"], interval=3),
            lambda: m.defer_visit(package, "2027-02-08", "Waiting for a seal"),
            lambda: m.set_task_resources(task["Look"], {"labour": [{"trade": "Fitter", "people": 1, "hours": 2}]}),
            lambda: m.fit(seal, new_item={"name": "Seal", "serial": "S1"}, on="2027-01-04"),
            lambda: job.update(m.open_work_order(pumps[1], "Look", task_id=task["Look"], due="2027-03-01")),
            lambda: m.update_work_order(job["id"], planned_for="2027-02-20"),
            lambda: at("2027-01-05"),
            lambda: m.close_work_order(job["id"]),
            lambda: m.set_working_days(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"], [], "after"),
            lambda: m.generate_work_orders(horizon_days=60),
            lambda: m.update_position(pumps[1], name="Booster pump"),
            lambda: m.create_task(pumps[3], "Listen", 1, unit="weeks"),
            lambda: m.retire_task(task["Test"], "Not needed"),
            lambda: m.remove_package_task(package, task["Leaks"]),
            lambda: m.set_task_cost(task["Look"], 80),
            lambda: m.set_trade_rate("Fitter", 95),
            lambda: m.pause_package(package, "Shut down"),
            lambda: [m.cancel_work_order(w["id"], "Not now") for w in m.work_orders(status="open")],
            lambda: m.retire_package(package),
            lambda: m.retire_position(pumps[3])):
        change()
        _right(m)


def test_only_what_a_change_can_move_is_worked_out_again(m, monkeypatch):
    pumps = [m.create_position(f"Feed pump {i}")["id"] for i in range(6)]
    tasks = [m.create_task(p, "Grease", 1, unit="months")["id"] for p in pumps]
    asked = _count(monkeypatch)
    kept_year.year(m)
    kept_year.year(m)
    m.set_task_cost(tasks[0], 80)
    kept_year.year(m)
    assert asked == [6]
    m.defer_visit(tasks[0], "2027-02-10", "Waiting for grease")
    kept_year.year(m)
    assert asked == [6, 1]
    # A change in another workspace is none of this one's.
    Maintenance(m.s, "user-else", "sam").create_position("Fan")
    kept_year.year(m)
    assert asked == [6, 1]
    m.set_working_days(["Monday"], [], "after")
    kept_year.year(m)
    assert asked == [6, 1, 6]


def test_a_draft_issued_and_a_new_asset_are_worked_out_on_their_own(m, monkeypatch):
    pumps = [m.create_position(f"Feed pump {i}")["id"] for i in range(6)]
    tasks = [m.create_task(p, "Grease", 1, unit="months")["id"] for p in pumps]
    asked = _count(monkeypatch)
    kept_year.year(m)
    draft = m.open_draft("Less often", [{"do": "tasks.update", "args": {"task_id": tasks[0], "interval": 3}}])
    asked.clear()
    m.issue_draft(draft["id"])
    kept_year.year(m)
    assert asked[-1] == 1 and 6 not in asked
    fan = m.create_position("Fan")["id"]
    m.create_task(fan, "Clean", 1, unit="months")
    kept_year.year(m)
    assert asked[-1] == 1 and 7 not in asked
    kept = kept_year.year(m)
    assert {t["name"] for t in kept.tasks.values()} == {"Grease", "Clean"}


def test_another_day_starts_afresh(m, clock, monkeypatch):
    pump = m.create_position("Feed pump A")["id"]
    m.create_task(pump, "Grease", 1, unit="months")
    asked = _count(monkeypatch)
    kept_year.year(m)
    clock["on"] += timedelta(days=1)
    kept_year.year(m)
    assert asked == [1, 1]


def test_a_graph_made_again_gives_the_same_year(m):
    pump = m.create_position("Feed pump A")["id"]
    m.create_task(pump, "Grease", 1, unit="months")
    was = kept_year.year(m)
    m.s.rebuild()
    now = kept_year.year(m)
    assert (now.tasks, now.packages, now.to) == (was.tasks, was.packages, was.to)


@pytest.mark.sqlite_only
def test_a_rebuilt_graph_starts_afresh(m, monkeypatch):
    # The graph in memory counts its rebuilds; on Neo4j only an erasure makes it a different graph.
    pump = m.create_position("Feed pump A")["id"]
    m.create_task(pump, "Grease", 1, unit="months")
    asked = _count(monkeypatch)
    kept_year.year(m)
    m.s.rebuild()
    kept_year.year(m)
    assert asked == [1, 1]


def test_a_function_moved_to_another_asset_takes_its_tasks(m):
    here, there = m.create_position("Feed pump A")["id"], m.create_position("Feed pump B")["id"]
    function = m.add_function(here, "Pump 50 L/s")["id"]
    failure = m.add_functional_failure(function, "No flow")["id"]
    mode = m.add_failure_mode(here, "Bearing seizes", functional_failure_id=failure)["id"]
    m.create_task(here, "Replace bearings", 90, unit="days", failure_mode_id=mode)
    _right(m)
    m.move_function(function, there)
    assert [t["position"]["id"] for t in kept_year.year(m).tasks.values()] == [there]
    _right(m)
    m.move_functional_failure(failure, m.add_function(here, "Pump 20 L/s")["id"])
    _right(m)


def test_history_erased_leaves_the_kept_year(m):
    pumps = [m.create_position(f"Feed pump {i}")["id"] for i in range(2)]
    for pump in pumps:
        m.create_task(pump, "Grease", 1, unit="months")
    assert {t["position"]["id"] for t in kept_year.year(m).tasks.values()} == set(pumps)
    m.s.log.purge(m.org, purge.plan(m.s, m.org, purge.closure(m.s, m.org, [pumps[0]]))["seqs"], "2027-01-05")
    m.s.sync()
    assert {t["position"]["id"] for t in kept_year.year(m).tasks.values()} == {pumps[1]}


def test_too_many_tasks_are_refused_in_words(m, monkeypatch):
    pump = m.create_position("Feed pump A")["id"]
    for i in range(3):
        m.create_task(pump, f"Task {i}", 1, unit="months")
    monkeypatch.setattr(kept_year, "MAX_TASKS", 2)
    with pytest.raises(Invalid, match="3 tasks here, more than the 2"):
        kept_year.year(m)


def test_a_reading_put_right_reaches_what_was_there_when_it_was_taken(m, clock):
    """An engine's hours are added up over every place it ran, by the counters there."""
    site = m.create_location("North Plant")["id"]
    first, second = (m.create_position(f"Bay {i}", location_id=site)["id"] for i in (1, 2))
    engine = m.create_item("Engine", serial="E1")["id"]
    m.fit(first, item_id=engine, on="2026-06-01")
    counter = m.add_point(first, "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(counter, 0, on="2026-06-01")
    m.record_reading(counter, 700, on="2026-11-01")

    def reading(value):
        return next(r["id"] for r in m.s.nodes(m.org, "Reading") if r["value"] == value)

    m.remove(first, on="2026-11-02")
    m.fit(second, item_id=engine, on="2026-11-02")
    other = m.add_point(second, "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(other, 100, on="2026-11-02")
    m.record_reading(other, 400, on="2027-01-02")
    m.create_task(None, "Overhaul", 1500, unit="hours", item_id=engine)
    walk = m.create_task(second, "Walk down", 200, unit="hours")["id"]
    _right(m)
    before = kept_year.year(m).tasks
    m.correct_reading(reading(700), value=1100, reason="Misread")
    _right(m)
    assert kept_year.year(m).tasks != before and kept_year.year(m).tasks[walk] == before[walk]
    m.void_reading(reading(1100), "Wrong meter")
    _right(m)
    # A meter on a place counts for everything there.
    yard = m.add_point(None, "Yard cycles", kind="counter", unit="cycles", location_id=site)["id"]
    m.create_task(first, "Check the hoist", 50, unit="cycles")
    m.record_reading(yard, 10, on="2026-12-01")
    _right(m)
    m.record_reading(yard, 45, on="2027-01-03")
    _right(m)
