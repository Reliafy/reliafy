"""What's needed from the stores (Dec 2026, part_needs.py): the open jobs' parts and the plan's visits, worked out
each time and never kept; whether each store runs out, when, how many and for which work; and what to buy."""

from datetime import date

import pytest

from backend import config
from backend.maintenance import kept_year, part_needs, plan_year
from backend.maintenance.core.errors import Invalid, NotFound
from backend.maintenance.part_needs import buy_csv
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.spares_year import package_parts, spares_year
from backend.maintenance.store import GraphStore
from backend.services import time_zones

ORG = "user-pn"


@pytest.fixture()
def today(monkeypatch):
    class Clock:
        day = date(2026, 11, 9)

        def set(self, text):
            self.day = date.fromisoformat(text)

    clock = Clock()
    monkeypatch.setattr(time_zones, "today", lambda zone=None: clock.day)
    return clock


@pytest.fixture()
def m(today):
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


@pytest.fixture()
def w(m):
    """A pump at a site, a store, a seal and a filter, and a monthly job that uses a seal and two filters."""

    class World:
        site = m.create_location("North site")["id"]
        store = m.create_location("Main store")["id"]
        pump = m.create_position("Pump 1", location_id=site)["id"]
        seal = m.create_part("S-100", "Mechanical seal", unit_cost=120)["id"]
        filter = m.create_part("F-20", "Filter", unit_cost=8)["id"]

        def task(self, name="Replace the seal", start="2026-11-20", parts=None, position=None, **more):
            t = m.create_task(position or self.pump, name, interval=1, unit="months", start=start, **more)["id"]
            m.set_task_resources(t, {"spares": [{"part_id": p, "qty": q}
                                                for p, q in (parts or {self.seal: 1, self.filter: 2}).items()]})
            return t

    return World()


def _row(rows, part, location="any"):
    return next((r for r in rows if r["part"]["id"] == part
                 and (location == "any" or (r["location"] or {}).get("id") == location)), None)


def _job(m, horizon=14):
    return m.generate_work_orders(horizon)[0]["id"]


def _unchanged_log(m, call):
    before = len(m.s.log.since(0))
    out = call()
    assert len(m.s.log.since(0)) == before
    return out


# ---- needed by jobs ----------------------------------------------------------------------------


def test_an_open_jobs_parts_count_as_needed_until_theyre_issued(m, w):
    w.task()
    m.adjust_stock(w.seal, w.store, 3, "received")
    assert _row(m.stores()["rows"], w.seal)["needed"] == 0  # a visit still to come isn't a job
    job = _job(m)
    row = _unchanged_log(m, lambda: _row(m.stores()["rows"], w.seal))
    assert (row["on_hand"], row["needed"], row["free"]) == (3, 1, 2)
    m.add_part_used(job, part_id=w.seal, quantity=1, from_location_id=w.store)
    row = _row(m.stores()["rows"], w.seal)
    assert (row["on_hand"], row["needed"], row["free"]) == (2, 0, 2)


@pytest.mark.parametrize("end", ["cancel", "close"])
def test_nothing_stays_reserved_by_a_job_thats_over(m, w, end):
    w.task()
    m.adjust_stock(w.seal, w.store, 3, "received")
    job = _job(m)
    assert _row(m.stores()["rows"], w.seal)["needed"] == 1
    m.cancel_work_order(job) if end == "cancel" else m.close_work_order(job)
    assert _row(m.stores()["rows"], w.seal)["needed"] == 0


def test_a_part_used_in_its_place_or_added_as_a_consumable_counts(m, w):
    w.task(parts={w.seal: 2, w.filter: 2})
    better = m.create_part("S-101", "Mechanical seal, new type")["id"]
    m.mark_interchangeable(w.seal, better)
    job = _job(m)
    m.add_part_used(job, part_id=better, quantity=1)
    m.record_consumable_use(w.pump, 2, part_id=w.filter, work_order_id=job)
    parts = {p["part"]["id"]: p for p in m.job_parts(job)["parts"]}
    assert (parts[w.seal]["used"], parts[w.seal]["left"], parts[w.filter]["left"]) == (1, 1, 0)


def test_a_line_answered_not_done_needs_nothing(m, w):
    a, b = w.task("Seal", parts={w.seal: 1}), w.task("Filter", parts={w.filter: 2})
    m.create_package("Monthly visit", position_id=w.pump, every=1, unit="months", anchor="2026-11-20",
                     tasks=[{"task_id": a}, {"task_id": b}])
    m.adjust_stock(w.seal, w.store, 1, "received")
    job = _job(m)
    assert {p["part"]["id"] for p in m.job_parts(job)["parts"]} == {w.seal, w.filter}
    m.mark_line(job, b, "not_done", reason="No access")
    assert {p["part"]["id"] for p in m.job_parts(job)["parts"]} == {w.seal}


def test_a_jobs_own_list_says_otherwise(m, w):
    w.task()
    m.adjust_stock(w.seal, w.store, 1, "received")
    job = _job(m)
    out = m.plan_job_part(job, w.seal, 3)
    row = next(p for p in out["parts"] if p["part"]["id"] == w.seal)
    assert (row["planned"], row["own"], row["short"]) == (3, True, 2)
    assert next(p for p in m.plan_job_part(job, w.seal, 0)["parts"] if p["part"]["id"] == w.seal)["left"] == 0
    back = next(p for p in m.plan_job_part(job, w.seal, None)["parts"] if p["part"]["id"] == w.seal)
    assert (back["planned"], back["own"]) == (1, False)
    # A repair, whose parts no task says.
    repair = m.open_work_order(w.pump, "Fix the leak")["id"]
    assert m.job_parts(repair)["parts"] == []
    m.plan_job_part(repair, w.filter, 4)
    assert _row(m.stores()["rows"], w.filter)["needed"] == 6  # 2 on the planned job, 4 on the repair
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before
    m.close_work_order(repair)
    with pytest.raises(Invalid, match="already closed"):
        m.plan_job_part(repair, w.filter, 1)


# ---- which store -----------------------------------------------------------------------------------


def test_the_store_is_the_jobs_own_then_the_only_one_then_the_places(m, w):
    w.task(parts={w.seal: 1})
    job = _job(m)
    assert m.job_parts(job)["store"] is None  # nothing is kept anywhere yet
    rows = m.stores()["rows"]
    row = _row(rows, w.seal)  # still listed, and whether it's short isn't known
    assert (row["location"], row["needed"], row["free"]) == (None, 1, None)
    m.adjust_stock(w.seal, w.store, 1, "received")
    assert m.job_parts(job)["store"] == {"id": w.store, "name": "Main store", "how": "only"}
    quarry = m.create_location("Quarry store")["id"]
    m.adjust_stock(w.seal, quarry, 1, "received")
    assert m.job_parts(job)["store"] is None
    assert m.run_out(30)["no_store"][0]["elsewhere"] == [
        {"location": {"id": w.store, "name": "Main store"}, "free": 1},
        {"location": {"id": quarry, "name": "Quarry store"}, "free": 1}]
    assert m.run_out(30)["no_store"][0]["works"][0]["short"] is None
    rows = [r for r in m.stores()["rows"] if r["part"]["id"] == w.seal]
    assert [(r["location"] or {}).get("name") for r in rows] == ["Main store", "Quarry store", None]
    m.set_place_store(w.site, quarry)
    assert m.job_parts(job)["store"]["how"] == "place"
    assert _row(m.stores()["rows"], w.seal, quarry)["needed"] == 1
    assert m.set_job_store(job, w.store)["store"] == {"id": w.store, "name": "Main store", "how": "chosen"}
    assert _row(m.stores()["rows"], w.seal, quarry)["needed"] == 0
    assert m.set_job_store(job, None)["store"]["id"] == quarry


# ---- the visits' dates ---------------------------------------------------------------------------------


def _answers(m):
    """What the stores say, for a month and for a year, and what each visit will find short."""
    m = Maintenance(m.s, m.org, "tester")
    return [m.run_out(30), m.run_out(365), m.to_buy(90), m.stores()["rows"],
            [m.visits_short(package_id=p["id"]) for p in m.s.nodes(m.org, "WorkPackage")]]


def _read_afresh(m):
    """What was read of the graph is read again (the Neo4j store keeps none of it)."""
    if hasattr(m.s, "read_cache"):
        m.s.read_cache.clear()


def test_the_visits_are_the_kept_years_after_every_change(m, w, today, monkeypatch):
    """The stores read the plan's year as it's kept for the calendar. Worked out from nothing for the assets with parts,
    as it is where there's too much to keep, it says the same after every kind of change."""
    motor = m.create_position("Motor", parent_id=w.pump)["id"]
    fan = m.create_position("Fan", location_id=w.site)["id"]
    m.add_point(w.pump, "Hours", kind="counter", unit="hours", source="automated", tag="HM-1")
    m.ingest([{"tag": "HM-1", "time": f"2026-{at}T06:00:00Z", "value": v} for at, v in (("09-01", 100), ("11-01", 1500))])
    m.adjust_stock(w.seal, w.store, 3, "received")
    new = m.create_part("S-200", "Newer seal", unit_cost=150)["id"]
    a, b, c = w.task("A"), w.task("B", parts={w.filter: 3}, position=motor), w.task("C", parts={w.seal: 2}, position=fan)
    oil = m.create_task(w.pump, "Oil", 500, unit="hours", last_done="2026-10-20")["id"]
    storm = m.create_task(fan, "After a storm", 1, unit="years", trigger={"kind": "event", "event_type": "Storm"})["id"]
    m.set_task_resources(storm, {"spares": [{"part_id": w.filter, "qty": 9}]})
    held: dict = {}

    def visit():
        held["visit"] = m.create_package("Round", position_id=w.pump, every=2, unit="months", anchor="2026-12-01",
                                         tasks=[{"task_id": a}, {"task_id": b}])["id"]

    def job():
        held["job"] = m.open_work_order(None, "C", task_id=c)["id"]

    for change in (
            lambda: None, visit, job,
            lambda: m.set_task_resources(oil, {"spares": [{"part_id": w.filter, "qty": 4}, {"name": "a gasket", "qty": 1}]}),
            lambda: m.update_work_order(held["job"], planned_for="2026-12-02"),
            lambda: m.defer_visit(held["visit"], "2026-12-09", "Waiting for a crane"),
            lambda: m.supersede_part(w.seal, new),
            lambda: m.set_working_days(["Monday", "Tuesday", "Wednesday"], [], "after"),
            lambda: m.close_work_order(held["job"]),
            lambda: m.ingest([{"tag": "HM-1", "time": "2026-11-09T06:00:00Z", "value": 2700}]),  # no event says so
            lambda: m.pause_package(held["visit"], "Shut down"),
            lambda: m.retire_task(b, "Not needed"),
            lambda: today.set("2026-11-20"),
            lambda: m.retire_position(motor)):
        change()
        kept = _answers(m)
        with monkeypatch.context() as big:
            big.setattr(kept_year, "too_many", lambda m: 1)
            big.setattr(part_needs, "YEAR_CHUNK", 1)
            _read_afresh(m)
            assert _answers(m) == kept
        _read_afresh(m)
        _answers(m)  # as the next change finds it: kept already
    assert kept[0]["unnamed"] == 1 and {x["part"]["part_number"] for x in kept[1]["no_store"] + kept[1]["short"]} >= {"F-20"}


def test_a_change_to_one_job_doesnt_work_the_whole_plan_out_again(m, w, monkeypatch):
    for i in range(5):
        w.task(position=m.create_position(f"Fan {i}", location_id=w.site)["id"])
    w.task()
    m.adjust_stock(w.seal, w.store, 2, "received")
    m.run_out(30)
    asked = []
    real = plan_year.year_of
    monkeypatch.setattr(plan_year, "year_of", lambda m, ids, **kw: asked.append(len(ids)) or real(m, ids, **kw))
    m.adjust_stock(w.seal, w.store, 1, "received")
    m.run_out(30)
    m.to_buy(365)
    assert asked == []
    m.open_work_order(w.pump, "Look at it")
    m.run_out(30)
    assert asked == [1]


# ---- will I run out? ---------------------------------------------------------------------------------


def test_what_runs_out_when_and_for_which_visits(m, w):
    task = w.task(parts={w.seal: 1})
    m.adjust_stock(w.seal, w.store, 2, "received")
    assert m.run_out(30)["short"] == [] and m.run_out(30)["covered"] == 1
    [row] = m.run_out(90)["short"]
    assert (row["needed"], row["short"], row["first"], row["on_hand"]) == (3, 1, "2027-01-20", 2)
    assert [(x["kind"], x["id"], x["on"], x["short"]) for x in row["works"]] == [
        ("visit", task, "2026-11-20", 0), ("visit", task, "2026-12-20", 0), ("visit", task, "2027-01-20", 1)]
    year = plan_year.year_of(m, [w.pump])["tasks"][task]
    assert [x["on"] for x in m.run_out(365)["short"][0]["works"]] == year["days"]


def test_a_visit_with_its_job_raised_is_counted_once(m, w):
    w.task(parts={w.seal: 1})
    before = m.run_out(90)
    m.adjust_stock(w.filter, w.store, 1, "received")
    job = _job(m)
    works = m.run_out(90)["short"][0]["works"]
    assert [x["kind"] for x in works] == ["job", "visit", "visit"] and works[0]["id"] == job
    assert [x["on"] for x in works] == [x["on"] for x in before["no_store"][0]["works"]]


def test_a_visit_counts_every_task_on_it(m, w):
    tasks = [w.task(f"Seal {i}", parts={w.seal: 1}) for i in range(3)]
    pkg = m.create_package("Monthly visit", position_id=w.pump, every=1, unit="months", anchor="2026-11-25",
                           tasks=[{"task_id": t} for t in tasks])["id"]
    m.adjust_stock(w.seal, w.store, 2, "received")
    [row] = m.run_out(30)["short"]
    [visit] = row["works"]
    assert (visit["id"], visit["title"], visit["quantity"], visit["short"]) == (pkg, "Monthly visit", 3, 1)


def test_late_work_is_wanted_today_and_comes_first(m, w, today):
    w.task(parts={w.seal: 1})
    m.adjust_stock(w.seal, w.store, 1, "received")
    job = _job(m)
    today.set("2026-12-01")
    repair = m.open_work_order(w.pump, "Fix the leak", due="2026-12-05")["id"]
    m.plan_job_part(repair, w.seal, 1)
    [row] = m.run_out(10)["short"]
    assert [(x["id"], x["on"], x["due"], x["short"]) for x in row["works"]] == [
        (job, "2026-12-01", "2026-11-20", 0), (repair, "2026-12-05", "2026-12-05", 1)]


def test_an_order_covers_what_comes_after_its_date_only(m, w, today):
    w.task(parts={w.seal: 1})
    m.adjust_stock(w.seal, w.store, 1, "received")  # November's; short from 20 December
    order = m.place_part_order(w.seal, w.store, 5, expected="2026-12-15")["id"]
    assert m.run_out(90)["short"] == []
    m.update_part_order(order, expected="2027-01-05")
    [row] = m.run_out(90)["short"]
    assert (row["first"], row["short"], row["on_order"]) == ("2026-12-20", 1, 5)
    assert [(x["on"], x["short"], x["lands"]) for x in row["works"]][1] == ("2026-12-20", 1, "2027-01-05")
    m.update_part_order(order, expected=None)
    assert m.run_out(90)["short"][0]["short"] == 2  # with no date, it isn't counted on
    m.update_part_order(order, expected="2026-11-15")
    today.set("2026-11-16")
    row = m.run_out(90)["short"][0]
    assert (row["short"], row["on_order"], row["late"]) == (2, 5, 5)


def test_stock_says_whats_short_for_the_open_jobs(m, w):
    w.task(parts={w.seal: 1})
    _job(m)  # due 20 November
    order = m.place_part_order(w.seal, w.store, 2, expected="2026-11-18")["id"]
    row = _row(m.stores()["rows"], w.seal, w.store)
    assert (row["on_hand"], row["free"], row["short"]) == (0, -1, 0)  # the order comes first
    m.update_part_order(order, expected="2026-11-25")
    assert _row(m.stores()["rows"], w.seal, w.store)["short"] == 1


def test_a_superseded_part_is_used_up_first(m, w):
    w.task(parts={w.seal: 1})
    new = m.create_part("S-200", "Mechanical seal, mark 2")["id"]
    m.supersede_part(w.seal, new)
    m.adjust_stock(w.seal, w.store, 1, "received")
    out = m.run_out(60)
    [row] = out["short"]
    assert (row["part"]["id"], row["short"], row["first"], out["covered"]) == (new, 1, "2026-12-20", 1)
    assert row["works"][0]["instead_of"]["part_number"] == "S-100"
    assert [r["part"]["id"] for r in m.to_buy(60)["rows"]] == [new]


def test_what_else_would_do_is_told(m, w):
    w.task(parts={w.seal: 1})
    quarry = m.create_location("Quarry store")["id"]
    alike = m.create_part("S-101", "Other maker's seal")["id"]
    m.mark_interchangeable(w.seal, alike)
    m.set_place_store(w.site, w.store)
    m.adjust_stock(w.seal, quarry, 2, "received")
    m.adjust_stock(alike, w.store, 1, "received")
    [row] = m.run_out(30)["short"]
    assert row["elsewhere"] == [{"location": {"id": quarry, "name": "Quarry store"}, "free": 2}]
    assert [(x["part_number"], x["free"]) for x in row["alike"]] == [("S-101", 1)]


def test_what_isnt_in_the_catalogue_or_on_dates_is_said(m, w):
    m.adjust_stock(w.seal, w.store, 1, "received")
    t = m.create_task(w.pump, "Grease", interval=1, unit="months", start="2026-11-20")["id"]
    m.set_task_resources(t, {"spares": [{"name": "O-ring", "qty": 2}]})
    out = m.run_out(30)
    assert out["unnamed"] == 1 and out["short"] == out["no_store"] == []


def test_the_days_are_1_to_365(m):
    for days in (0, 366, "soon"):
        with pytest.raises(Invalid, match="days|ahead"):
            m.run_out(days)


# ---- on a job, a plan and a package ----------------------------------------------------------------------


def test_a_job_says_which_parts_are_short_and_why(m, w):
    w.task(parts={w.seal: 1})
    other = m.create_position("Pump 2", location_id=w.site)["id"]
    w.task("Replace pump 2's seal", start="2026-11-22", parts={w.seal: 1}, position=other)
    m.adjust_stock(w.seal, w.store, 1, "received")
    m.set_stock_levels(w.seal, w.store, shelf="Rack 4")
    first, second = (x["id"] for x in sorted(m.generate_work_orders(14), key=lambda x: x["due"]))
    assert m.job_parts(first)["short"] == 0
    out = m.job_parts(second)
    [piece] = out["parts"][0]["from"]
    assert out["short"] == 1 and (piece["on_hand"], piece["before"], piece["short"], piece["shelf"]) == (1, 1, 1, "Rack 4")
    m.close_work_order(second)
    assert m.job_parts(second)["parts"][0]["short"] == 0  # over: nothing left to say


def test_a_plans_and_a_packages_visits_say_whats_short(m, w):
    tasks = [w.task(f"Seal {i}", parts={w.seal: 1}) for i in range(2)]
    pkg = m.create_package("Monthly visit", position_id=w.pump, every=1, unit="months", anchor="2026-11-25",
                           tasks=[{"task_id": t} for t in tasks])["id"]
    lone = w.task("Change the filter", start="2026-11-12", parts={w.filter: 2})
    m.adjust_stock(w.seal, w.store, 3, "received")
    out = m.visits_short(w.pump)["visits"]
    assert (out[0]["for"], out[0]["on"], out[0]["parts"][0]["short"]) == ({"kind": "task", "id": lone}, "2026-11-12", 2)
    assert (out[1]["for"]["id"], out[1]["on"]) in ((lone, "2026-12-12"), (pkg, "2026-12-25"))
    mine = m.visits_short(package_id=pkg)["visits"]
    assert {v["for"]["id"] for v in mine} == {pkg} and (mine[0]["on"], mine[0]["parts"][0]["short"]) == ("2026-12-25", 1)
    assert m.visits_short(w.site)["visits"] == out
    with pytest.raises(NotFound):
        m.visits_short("nope")


def test_a_packages_parts_say_what_its_own_store_holds(m, w):
    """Its page counts what's usable in every store, and says how much of it is where the visit takes its
    parts from, so it agrees with the visit that's short there."""
    tasks = [w.task(f"Seal {i}", parts={w.seal: 1}) for i in range(2)]
    pkg = m.create_package("Monthly visit", position_id=w.pump, every=1, unit="months", anchor="2026-11-25",
                           tasks=[{"task_id": t} for t in tasks])["id"]
    m.adjust_stock(w.seal, w.store, 1, "received")

    def seen():
        out = package_parts(m, pkg)
        [row] = out["parts"]
        return out["stores"], row["usable_now"], row["draws_on"]

    main = {"id": w.store, "name": "Main store"}
    assert seen() == (1, 1, [{"location": main, "quantity": 1}])  # the only store
    depot = m.create_location("Depot")["id"]
    m.adjust_stock(w.seal, depot, 5, "received")
    assert seen() == (2, 6, [])  # none is set for the site
    m.set_place_store(w.site, w.store)
    assert seen() == (2, 6, [{"location": main, "quantity": 1}])
    [first, *_] = m.visits_short(package_id=pkg)["visits"]
    assert (first["on"], first["parts"][0]["short"], first["parts"][0]["location"]) == ("2026-11-25", 1, main)
    # The job's own choice, once it's raised.
    job = m.raise_package_visit(pkg)["work_order"]["id"]
    m.set_job_store(job, depot)
    assert seen()[2] == [{"location": {"id": depot, "name": "Depot"}, "quantity": 5}]


# ---- to buy ------------------------------------------------------------------------------------------------


def test_what_to_buy_and_how_many(m, w):
    m.adjust_stock(w.seal, w.store, 2, "received")
    assert m.to_buy(30)["rows"] == []  # no level set and nothing wants it
    m.set_reorder_point(w.seal, w.store, 4)
    [row] = m.to_buy(30)["rows"]
    assert (row["buy"], row["left"], row["cost"]) == (2, 2, 240)  # back to the reorder point
    m.set_stock_levels(w.seal, w.store, keep_up_to=10)
    assert m.to_buy(30)["rows"][0]["buy"] == 8  # up to the level
    m.place_part_order(w.seal, w.store, 3, supplier="Bearing Supplies", expected="2026-12-01")
    assert m.to_buy(30)["rows"] == []  # 5 with what's on order
    m.set_stock_levels(w.seal, w.store, reorder_point=5)
    [row] = m.to_buy(30)["rows"]
    assert (row["buy"], row["supplier"]) == (5, "Bearing Supplies")  # at the reorder point


def test_work_coming_is_bought_for(m, w):
    w.task(parts={w.seal: 1, w.filter: 1.5})
    m.adjust_stock(w.seal, w.store, 1, "received")
    rows = m.to_buy(30)["rows"]
    assert [(r["part"]["id"], r["buy"], r["first"]) for r in rows] == [(w.filter, 2, "2026-11-20")]  # whole ones
    assert [(r["part"]["id"], r["buy"]) for r in m.to_buy(60)["rows"]] == [(w.filter, 3), (w.seal, 1)]
    assert m.to_buy(60)["cost"] == {"total": 144, "no_cost": 0}


def test_with_no_store_chosen_any_stores_spare_ones_will_do(m, w):
    w.task(parts={w.seal: 2})
    quarry = m.create_location("Quarry store")["id"]
    m.adjust_stock(w.seal, quarry, 1, "received")
    m.adjust_stock(w.filter, w.store, 1, "received")
    [row] = m.to_buy(30)["rows"]
    assert (row["location"], row["buy"]) == (None, 1)
    # Only what's over that store's own reorder point is spare, and the row says what was counted.
    m.set_stock_levels(w.seal, quarry, reorder_point=1)
    [row] = [r for r in m.to_buy(30)["rows"] if r["part"]["id"] == w.seal and r["location"] is None]
    assert (row["buy"], row["elsewhere"]) == (2, [])


def test_the_list_is_a_spreadsheet(m, w):
    w.task(parts={w.seal: 2})
    m.adjust_stock(w.seal, w.store, 1, "received")
    lines = buy_csv(m.to_buy(30)).decode("utf-8-sig").splitlines()
    assert lines == [
        "Part number,Part,Unit,Store,Buy,Last supplier,Cost each,Cost,On hand,On order,Needed,Reorder point,Keep up to,"
        "First short,Lead time (days),Part id",
        f"S-100,Mechanical seal,each,Main store,1,,120,120,1,0,2,,,2026-11-20,,{w.seal}"]


# ---- the money, and what doesn't change ------------------------------------------------------------------------


def test_stocks_value_says_what_has_no_cost(m, w):
    free = m.create_part("N-1", "No cost yet")["id"]
    m.adjust_stock(w.seal, w.store, 3, "received")
    m.adjust_stock(free, w.store, 3, "received")
    out = m.stores()
    assert out["value"] == {"total": 360, "no_cost": 1}
    assert out["stores"] == [{"id": w.store, "name": "Main store", "parts": 2, "value": 360}]


def test_the_stores_answer_for_one_part_or_one_store(m, w):
    quarry = m.create_location("Quarry store")["id"]
    m.adjust_stock(w.seal, w.store, 3, "received")
    m.adjust_stock(w.seal, quarry, 1, "received")
    m.adjust_stock(w.filter, quarry, 2, "received")
    whole = m.stores()
    one = m.stores(part_id=w.seal)
    assert one["rows"] == [r for r in whole["rows"] if r["part"]["id"] == w.seal] and len(one["rows"]) == 2
    assert one["stores"] == whole["stores"] and one["value"]["total"] == 480
    here = m.stores(location_id=quarry)["rows"]
    assert {r["part"]["id"] for r in here} == {w.seal, w.filter} and {r["location"]["id"] for r in here} == {quarry}
    with pytest.raises(NotFound):
        m.stores(part_id="nope")


def test_with_no_store_theres_nothing_to_look_in(m, w):
    w.task(parts={w.seal: 1})
    assert m.visits_short(w.pump) == {"visits": [], "no_store": 0, "stores": 0}


def test_work_orders_off_leaves_the_visits(m, w, monkeypatch):
    w.task(parts={w.seal: 1})
    m.adjust_stock(w.filter, w.store, 1, "received")
    job = _job(m)
    monkeypatch.setattr(config, "WORK_MANAGEMENT", False)
    assert _row(m.stores()["rows"], w.seal) is not None and _row(m.stores()["rows"], w.seal)["needed"] == 0
    assert [x["kind"] for x in m.run_out(60)["short"][0]["works"]] == ["visit", "visit"]
    for call in (lambda: m.job_parts(job), lambda: m.plan_job_part(job, w.seal, 1), lambda: m.set_job_store(job, w.store)):
        with pytest.raises(Invalid):
            call()


def test_the_spares_year_and_critical_spares_dont_change(m, w):
    w.task(parts={w.seal: 1})
    m.add_position_part(w.pump, w.seal, critical=True, min_on_hand=2)
    m.adjust_stock(w.seal, w.store, 2, "received")
    year, part = spares_year(m), m.part(w.seal)
    m.place_part_order(w.seal, w.store, 5, expected="2026-12-01")
    m.set_stock_levels(w.seal, w.store, shelf="Rack 4", keep_up_to=9)
    m.set_place_store(w.site, w.store)
    assert spares_year(m) == year
    after = m.part(w.seal)
    assert {k: v for k, v in after.items() if k != "stock"} == {k: v for k, v in part.items() if k != "stock"}
    assert not after["critical_short"]
