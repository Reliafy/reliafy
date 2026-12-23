"""Lives in km laid on dates: a class of units whose door engines wear by the kilometre.

Weibull 900,000 km, shape 2.2. A unit's duty is 3,220 km a week (520 a weekday, 310 a weekend day), 460 a
day on average; each engine has a km counter. The fleet's Spares said "None recorded" and, for every one of
512 engines, that lives in km couldn't be laid on dates, right after Operations had asked for the km a week.
By hand, an engine at 357,940 km: 365 days add 167,900 km, so its chance of a failure in the year is
1 - exp(((357,940) / 900,000)^2.2 - ((525,840) / 900,000)^2.2)."""

import math

import mongomock
import numpy as np
import pytest

from backend.maintenance import forecast_details as fd
from backend.maintenance import position_forecast as pf
from backend.maintenance import position_models as pm
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import models as models_service
from backend.tests.test_maintenance_forecast_engine import _clock

ORG = "org-km"
OWNERS = [ORG]
TODAY = "2027-01-01"
A, B = 900_000.0, 2.2
DUTY = {"background": {"kind": "continuous"}, "meters": [{"meter": "km", "amount": 3220, "per": "week"}]}


def _chance(age, km):
    return 1.0 - math.exp((age / A) ** B - ((age + km) / A) ** B)


@pytest.fixture()
def m(monkeypatch):
    _clock(monkeypatch, TODAY)
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


@pytest.fixture()
def db():
    return mongomock.MongoClient()["km"]


def _fleet(m, db, kms, duty=DUTY, unit="km", since="2024-11-05", read_on=TODAY):
    model = models_service.import_model(db, ORG, "Door engine life", "weibull", unit=unit, params=[
        {"name": "alpha", "value": A}, {"name": "beta", "value": B}])
    fleet = m.create_position("Class fleet")["id"]
    if duty:
        m.set_operating_plan(fleet, duty, from_="2026-12-01")
    engines = []
    for n, km in enumerate(kms):
        pid = m.create_position(f"Door engine D{n + 1:02d}", parent_id=fleet)["id"]
        m.fit(pid, new_item={"name": f"Engine {n + 1}"}, on=since)
        pm.link_saved(m, db, OWNERS, set(), pid, "model", model.id)
        if km is not None:
            point = m.add_point(pid, "Km counter", kind="counter", unit="km")
            m.record_reading(point["id"], 0, on=since)
            m.record_reading(point["id"], km, on=read_on)
        engines.append(pid)
    return fleet, engines


def _forecast(m, db, pid, **kw):
    return pf.position_forecast(m, pid, period="month", periods=12, fetch=pm.fetcher(db, OWNERS), **kw)


def test_an_engines_year_by_hand(m, db):
    fleet, [d01] = _fleet(m, db, [357_940])
    out = _forecast(m, db, d01)
    assert out["not_forecast"] == [] and out["end"] == "2027-12-31"
    [row] = out["models"]
    assert row["unit"] == "km" and row["age"] == pytest.approx(357_900)  # to 4 figures, as every row's age
    assert row["probability"] == pytest.approx(_chance(357_940, 460 * 365), abs=5e-4)
    # A second failure in the year adds a little to the chance of a first.
    assert row["probability"] < row["expected_failures"] < row["probability"] * 1.02
    # Its months are their own days' km: February's 28 against January's 31.
    jan, feb = (r["failures"] for r in out["rows"][:2])
    assert jan == pytest.approx(_chance(357_940, 460 * 31), rel=0.01)
    assert feb / jan == pytest.approx(28 / 31, rel=0.04)
    assert "357,940 km since it was fitted on 5 Nov 2024" in row["rests_on"]
    assert "km from the operating plan (All the time; about 3,220 km a week, from Class fleet)" in row["rests_on"]
    assert not row["assumes_24h"] and not out["totals"]["assumes_24h"]


def test_the_fleets_failures_and_spares_add_up(m, db):
    kms = [357_940, 189_270, 160_210, 166_250, 512_000, 45_000]
    fleet, engines = _fleet(m, db, kms)
    out = _forecast(m, db, fleet)
    each = [_forecast(m, db, e)["totals"]["failures"] for e in engines]
    assert out["totals"]["failures"] == pytest.approx(sum(each), rel=1e-3)
    assert sum(each) == pytest.approx(sum(_chance(k, 460 * 365) for k in kms), rel=0.03)
    # One line for the six engines, and how many like items to hold.
    [line] = [x for x in out["lines"]["lines"] if x["kind"] == "failures"]
    assert line["on"] == "6 positions" and len(line["positions"]) == 6
    likes = out["lines"]["totals"]["spares"]["like_items"]
    assert likes["expected"] == pytest.approx(out["totals"]["failures"], rel=1e-3) and likes["hold"]


def test_no_duty_in_km_takes_the_counters_rate(m, db):
    _, [d01] = _fleet(m, db, [357_940], duty=None)
    [row] = _forecast(m, db, d01)["models"]
    days = 787  # 5 Nov 2024 to 1 Jan 2027: 454.8 km a day
    assert row["probability"] == pytest.approx(_chance(357_940, 357_940 / days * 365), abs=1e-3)
    assert "km from the readings of Km counter, about 454.8 km a day (no duty in km set)" in row["rests_on"]


def test_nothing_that_says_how_fast_it_adds_up_is_said_and_never_assumed(m, db):
    fleet, [d01] = _fleet(m, db, [None], duty=None)
    [left] = _forecast(m, db, d01)["not_forecast"]
    assert "Set a duty in km per day for this position" in left["reason"]
    point = m.add_point(d01, "Km counter", kind="counter", unit="km")
    m.record_reading(point["id"], 357_940, on=TODAY)
    [left] = _forecast(m, db, d01)["not_forecast"]
    assert left["reason"] == ("this life is in km: Km counter gives its age, but not how fast it adds up. Set a duty in "
                              "km per day for this position, or record a second reading on another day")
    # A duty in hours alone says nothing of km.
    m.set_operating_plan(fleet, {"background": {"kind": "continuous"}}, from_="2026-12-01")
    assert "not how fast it adds up" in _forecast(m, db, d01)["not_forecast"][0]["reason"]


def test_a_reading_from_last_week_is_carried_to_today_by_the_duty(m, db):
    fleet, [d01] = _fleet(m, db, [None], since="2024-11-05")
    point = m.add_point(d01, "Km counter", kind="counter", unit="km")
    m.correct_fitment(m.current_fitment(d01)["id"], start="2024-11-05")
    m.record_reading(point["id"], 354_720, on="2026-12-25")
    [row] = _forecast(m, db, d01)["models"]
    # Seven days at 460 km: 357,940 km by today.
    assert row["probability"] == pytest.approx(_chance(357_940, 460 * 365), abs=5e-4)
    assert "354,720 read on 25 Dec 2026, 3,220 since by its duty" in row["rests_on"]


def test_a_window_that_starts_later_ages_it_by_the_km_until_then(m, db):
    _, [d01] = _fleet(m, db, [357_940])
    out = pf.position_forecast(m, d01, fetch=pm.fetcher(db, OWNERS), start="2027-04-01", end="2027-06-30",
                               working_at_start=True)
    [row] = out["models"]
    at = 357_940 + 460 * 90  # 1 January to 1 April
    assert row["probability"] == pytest.approx(_chance(at, 460 * 91), abs=5e-4)
    # Unless that's asked for, a failure before April is one before the window, not in it.
    [row] = pf.position_forecast(m, d01, fetch=pm.fetcher(db, OWNERS), start="2027-04-01", end="2027-06-30")["models"]
    assert row["probability"] == pytest.approx(_chance(357_940, 460 * 181) - _chance(357_940, 460 * 90), abs=5e-4)


def test_in_windows_of_running_hours(m, db):
    _, [d01] = _fleet(m, db, [357_940])
    out = fd.forecast_details(m, d01, basis="hours", hours=2400, every=1200, fetch=pm.fetcher(db, OWNERS))
    # All the time: 1,200 h are 50 days, 23,000 km.
    first, second = (r["failures"] for r in out["rows"])
    assert first == pytest.approx(_chance(357_940, 23_000), rel=0.01)
    assert first + second == pytest.approx(_chance(357_940, 46_000), rel=0.01)


def test_a_life_in_miles_reads_a_duty_in_km(m, db):
    _, [d01] = _fleet(m, db, [None], unit="miles", since="2026-12-02")
    [row] = _forecast(m, db, d01)["models"]
    miles = 460 / 1.609344
    assert row["unit"] == "miles"
    assert row["probability"] == pytest.approx(_chance(miles * 30, miles * 365), rel=0.02)


def test_a_replacement_by_km_is_said_not_counted(m, db):
    _, [d01] = _fleet(m, db, [357_940])
    mode = m.add_failure_mode(d01, "Motor worn")
    point = m._use_counter(d01, "km")
    m.create_task(d01, "Replace the engine", interval=600_000, unit="km", point_id=point["id"],
                  failure_mode_ids=[mode["id"]])
    [row] = _forecast(m, db, d01)["models"]
    assert row["probability"] == pytest.approx(_chance(357_940, 460 * 365), abs=5e-4)
    [left] = row["tasks_not_counted"]
    assert left["reason"].startswith("a replacement by km isn't counted in the forecast yet")
    assert np.isfinite(row["expected_failures"])


def test_more_positions_than_one_read_takes_is_said(m, db, monkeypatch):
    fleet, engines = _fleet(m, db, [357_940, 189_270, 160_210])
    monkeypatch.setattr("backend.maintenance.forecasting.windows.MAX_POSITIONS", 3)
    monkeypatch.setattr("backend.maintenance.forecasting.position.MAX_POSITIONS", 3)
    out = _forecast(m, db, fleet)
    assert out["truncated"] and len(out["models"]) == 2
    said = "Only the first 3 positions here are counted. Open a part of it to forecast what's in that part"
    assert out["lines"]["not_counted"][0]["text"] == said and out["states"][0]["text"] == f"{said}."


def test_a_fleets_whole_range_is_the_same_figures_without_each_periods(m, db):
    """Several lives added up need only the whole horizon's range: the same expected failures, chances and
    range as working out every month's, for a fraction of the work."""
    from repyability import NonRepairable, schedule
    from surpyval import Weibull

    from backend.maintenance.forecasting.counts import AtAges

    dist = Weibull.from_params([A, B])
    usage = schedule.DutyPlan(schedule.Continuous(), schedule.Rate(3220, per="week", meter="km")).forecast(
        TODAY, "2028-01-01")
    part = NonRepairable(dist, unplanned_cost=450.0)
    full = schedule.failures_by_period(part, usage, "month", age=357_940.0, unit="km")
    fast = AtAges(dist, full.model_ends).at(357_940.0, 450.0)
    assert list(fast.expected_failures) == pytest.approx(list(full.expected_failures), abs=1e-8)
    assert list(fast.expected_cost) == pytest.approx(list(full.expected_cost), abs=1e-5)
    assert fast.total["failure_probabilities"] == pytest.approx(full.total["failure_probabilities"], abs=1e-12)
    for k in ("expected_failures", "expected_cost", "cost_low", "cost_high", "failures_low", "failures_high", "probability"):
        assert fast.total[k] == pytest.approx(full.total[k], rel=1e-8), k
    # One life in a fleet of positions still has each month's own range.
    fleet, [d01] = _fleet(m, db, [357_940])
    m.create_position("Cab", parent_id=fleet)
    alone, inside = _forecast(m, db, d01), _forecast(m, db, fleet)
    assert [r["failures_range"] for r in inside["rows"]] == [r["failures_range"] for r in alone["rows"]]


def test_a_sum_of_counts_is_the_same_worked_out_either_way():
    """Failures that all come to the same amount are summed as whole counts; amounts that differ, one by one."""
    from backend.maintenance import forecast_lines as fl

    pmfs = [[0.7, 0.2, 0.1], [0.5, 0.5], [0.9, 0.05, 0.05]] * 4
    quick = fl._chance_sum([(p, 0.0, 450.0, 0.0) for p in pmfs])
    # A thousandth of a dollar's difference sends it the long way, to the same answer.
    slow = fl._chance_sum([(p, 0.0, 450.0 + (0.001 if i == 0 else 0.0), 0.0) for i, p in enumerate(pmfs)])
    assert quick["expected"] == pytest.approx(slow["expected"], abs=0.01) and quick["method"] == slow["method"]
    assert quick["interval"] == pytest.approx(slow["interval"], abs=0.01)
    assert quick["expected"] == pytest.approx(450.0 * 4 * (0.4 + 0.5 + 0.15))
    cdf = fl._count_cdf(pmfs)
    assert cdf[0] == pytest.approx((0.7 * 0.5 * 0.9) ** 4, abs=1e-6) and cdf[-1] >= 0.99999
    # Nothing it costs: a sum of zeros, not a range.
    assert fl._chance_sum([(p, 0.0, 0.0, 0.0) for p in pmfs])["interval"] == [0.0, 0.0]
