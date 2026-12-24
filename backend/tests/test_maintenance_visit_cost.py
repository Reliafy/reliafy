"""A visit's cost (call-out, setup) is charged once a visit: a package's round of several positions is
one visit and one work order, so the forecast, the forecast by running hours and a plan's year all
charge it once, not once for each position it goes to."""

import pytest

from backend.maintenance import plan_year
from backend.maintenance.forecast_details import forecast_details
from backend.maintenance.forecasting.costs import visit_list
from backend.maintenance.position_forecast import position_forecast
from backend.tests.test_maintenance_forecast_engine import _clock, _m, _rebuilds_the_same

TODAY = "2027-01-04"


@pytest.fixture
def m(monkeypatch):
    _clock(monkeypatch, TODAY)
    return _m("org-visit-cost")


def _round(m, **over):
    """A monthly round of three pumps in one station, 200 a visit: {station, pumps, tasks, package}."""
    station = m.create_position("Pump station")["id"]
    pumps = [m.create_position(f"Pump {k}", parent_id=station)["id"] for k in "ABC"]
    tasks = [m.create_task(p, "Look it over", 1, "months")["id"] for p in pumps]
    pkg = m.create_package("Monthly round", position_id=station, tasks=tasks,
                           **{"every": 1, "unit": "months", "anchor": "2027-01-11", **over})["id"]
    m.set_package_visit_cost(pkg, 200)
    return {"station": station, "pumps": pumps, "tasks": tasks, "package": pkg}


def test_a_round_of_three_positions_is_charged_once_a_visit(m):
    x = _round(m)
    fc = position_forecast(m, x["station"], periods=12)
    assert fc["totals"]["tasks"] == 36                       # each pump, each month
    assert fc["totals"]["visits"] == 12                      # one visit a month, one work order
    assert {t["how_often"] for t in fc["tasks"]} == {"every month"}
    assert fc["totals"]["visits_cost"] == fc["totals"]["planned_cost"] == 2400   # it was 7,200
    assert [r["visits_cost"] for r in fc["rows"]] == [200] * 12 + [0]   # the thirteenth is 1 to 3 January
    # The plan's year, and its line for the package, say the same.
    year = plan_year.year_of(m, m.subtree_ids(x["station"]))
    assert year["totals"]["visits"] == 12 and year["totals"]["visit_cost"] == year["totals"]["cost"] == 2400
    plan = m.create_plan(x["station"])
    assert [p["cost"] for p in m.plan_page(plan["subject"]["id"])["packages"]] == [2400]
    # Seen from one of the pumps, the visits still cost what they cost.
    assert position_forecast(m, x["pumps"][0], periods=12)["totals"]["visits_cost"] == 2400
    _rebuilds_the_same(m)


def test_two_packages_that_meet_are_one_visit_at_the_larger_cost(m):
    x = _round(m)
    oil = m.create_task(x["pumps"][0], "Change the oil", 12, "months")["id"]
    m.set_package_visit_cost(m.create_package("Yearly service", position_id=x["pumps"][0], every=12, unit="months",
                                              anchor="2027-03-11", tasks=[oil])["id"], 500)
    fc = position_forecast(m, x["station"], periods=12)
    assert fc["totals"]["visits"] == 12
    assert [r["visits_cost"] for r in fc["rows"]] == [200, 200, 500] + [200] * 9 + [0]
    # Apart, they're two visits.
    m.set_task_visit_cost(m.create_task(x["pumps"][1], "Paint it", 12, "months", last_done="2026-06-20")["id"], 80)
    again = position_forecast(m, x["station"], periods=12)
    assert again["totals"]["visits"] == 13 and again["totals"]["visits_cost"] == fc["totals"]["visits_cost"] + 80


def test_by_running_hours_a_round_is_charged_once_too(m):
    press = m.create_position("Press")["id"]
    meter = m.add_point(press, "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 0, on="2026-12-01")
    m.record_reading(meter, 20, on="2027-01-04")
    tasks = [m.create_task(m.create_position(name, parent_id=press)["id"], "Grease", 100, "hours", last_done="2026-12-01")["id"]
             for name in ("Slide", "Clutch", "Feeder")]
    pkg = m.create_package("100 h service", position_id=press, every=100, unit="hours", anchor_reading=0, tasks=tasks)["id"]
    m.set_package_visit_cost(pkg, 165)
    out = forecast_details(m, press, basis="hours", hours=400, every=100)
    assert (out["totals"]["tasks"], out["totals"]["visits"], out["totals"]["visits_cost"]) == (12, 4, 660)
    assert [r["visits_cost"] for r in out["rows"]] == [165] * 4 and len(out["occurrences"]) == 4


def _due(m, task, position, *moments):
    return {"id": task, "position": {"id": position}, "dates": [x[:10] for x in moments],
            "moments": [x if len(x) > 10 else None for x in moments]}


def test_a_round_done_twice_a_day_is_two_visits(m):
    """Limits by use fall at a time of day. Each position's meter reaches it at its own time."""
    x = _round(m)
    a, b, c = x["tasks"]
    pa, pb, pc = x["pumps"]
    day = "2027-02-01"
    twice = [_due(m, a, pa, f"{day}T06:00", f"{day}T18:00"), _due(m, b, pb, f"{day}T06:20", f"{day}T18:20"),
             _due(m, c, pc, f"{day}T06:40")]
    assert sorted(visit_list(m, twice).values()) == [(200.0, day)] * 2
    # One of them put off to a day, with no time: it's done on that day's visit.
    put_off = [_due(m, a, pa, f"{day}T06:00"), _due(m, b, pb, day), _due(m, c, pc, day)]
    assert list(visit_list(m, put_off).values()) == [(200.0, day)]
    # Every other visit on the same position: still the two.
    other = m.create_task(pa, "Drain the trap", 1, "months")["id"]
    m.add_package_task(x["package"], other)
    assert len(visit_list(m, twice[:1] + [_due(m, other, pa, f"{day}T18:00")])) == 2


def test_a_shut_with_a_visit_cost_adds_both_once(m):
    x = _round(m, every=12)
    m.set_package_shutdown(x["package"], {"duration_hours": 24, "cost": 5000})
    fc = position_forecast(m, x["station"], periods=12)
    assert fc["totals"]["visits"] == 1 and fc["totals"]["visits_cost"] == 5200


def test_the_list_says_a_packages_visit_cost_only_when_it_has_one(m):
    pump = m.create_position("Pump")["id"]
    task = m.create_task(pump, "Look it over", 12, "months")["id"]
    pkg = m.create_package("Yearly service", position_id=pump, every=12, unit="months", tasks=[task])["id"]
    assert "visit_cost" not in next(p for p in m.packages()["packages"] if p["id"] == pkg)
    m.set_package_visit_cost(pkg, 165)
    assert next(p for p in m.packages()["packages"] if p["id"] == pkg)["visit_cost"] == 165
