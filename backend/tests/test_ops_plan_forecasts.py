"""Forecasts through operating plans as they really are (1 Dec 2026): set runs first, then a general
pattern, through Open in › (forecast_lines.node_forecast). Every expected figure is the planning
scenarios' (ANA-OPS-01, SUP-OPS-01), each worked out there two ways: RePyability's
``repyability.schedule`` on the plan as the app stores it, and an hour count of every shift and run
listed by hand (with Weibull closed forms, a renewal equation and a seeded simulation for the
failures). Today is Tue 1 Dec 2026.

* Dredge pump P-201: Monday to Friday 06:00 to 22:00, with a dredging campaign first (a run from 06:00
  to 02:00 every day from 7 to 20 Dec). Hours by month Dec 488 (64 h of shifts, 280 h of campaign,
  144 h of shifts), Jan 336, ... 4,296 h in the year. The impeller (Weibull 6,000 h, 2.5) is 2,610 h
  old: 0.803 failures in 12 months, Dec 0.0646.
* Four drill rigs, each on its own plan (all the time; a 4-on 4-off roster; weekday shifts with a
  campaign; about 4,000 h a year): 8,760, 2,196, 3,276 and 4,000 h in the year.
"""

from datetime import datetime, timezone

import mongomock
import pytest

from backend.maintenance import forecast_lines as fl
from backend.maintenance import position_models as pm
from backend.tests.test_maintenance_forecast_engine import _m

TODAY = "2026-12-01"
ORG = "org-ops-plans"
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]


@pytest.fixture
def setting(monkeypatch):
    from backend.services import time_zones

    monkeypatch.setattr(time_zones, "_now", lambda: datetime.fromisoformat(TODAY).replace(hour=8, tzinfo=timezone.utc))
    m = _m(ORG)
    m.today = lambda: TODAY
    db = mongomock.MongoClient()["ops_plans"]
    return m, db, pm.fetcher(db, [ORG])


def _life(db, mid, alpha, beta):
    db.models.insert_one({"_id": mid, "id": mid, "name": mid, "kind": "distribution", "distribution_id": "weibull",
                          "dataset_id": "ds-" + mid, "spec": {"unit": "hours"}, "status": "ready", "owner_id": ORG,
                          "created_at": datetime(2026, 1, 1), "updated_at": datetime(2026, 1, 1),
                          "results": {"distribution_id": "weibull", "unit": "hours",
                                      "params": [{"name": "alpha", "value": alpha}, {"name": "beta", "value": beta}]}})


def _part(m, db, parent, name, life, fitted, hours, cost, *, at=0.0):
    """A child position with an item fitted on ``fitted`` (its parent's counter at ``at``), the parent's
    hours counter reading ``hours`` today, a failure mode costing ``cost`` and the saved life linked."""
    pos = m.create_position(name, parent_id=parent)["id"]
    m.fit(pos, new_item={"name": f"{name} SN1"}, on=fitted)
    meter = m.add_point(parent, "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, at, on=fitted)
    m.record_reading(meter, hours, on=TODAY)
    mode = m.add_failure_mode(pos, f"{name} fails")["id"]
    m.set_mode_costs(mode, failure_cost=cost)
    pm.link_saved(m, db, [ORG], set(), pos, "model", life, [mode])
    return pos


def dredge(m, db):
    _life(db, "impeller", 6000, 2.5)
    pump = m.create_position("Dredge pump P-201")["id"]
    imp = _part(m, db, pump, "Impeller", "impeller", "2026-03-02", 2610, 14000)
    camp = [[f"2026-12-{d:02d}T06:00", f"2026-12-{d + 1:02d}T02:00"] for d in range(7, 21)]
    m.set_operating_plan(pump, {"background": {"kind": "shifts",
                                               "shifts": [{"days": WEEKDAYS, "start": "06:00", "stop": "22:00"}]},
                                "specific": [{"kind": "runs", "runs": camp}]}, from_=TODAY)
    return pump, imp


def drill_fleet(m, db):
    _life(db, "pump", 7000, 1.6)
    fleet = m.create_position("Drill fleet")["id"]
    plans = [
        ("Rig 1", 1800, {"background": {"kind": "continuous"}}),
        ("Rig 2", 5200, {"background": {"kind": "roster", "on": 4, "off": 4, "anchor": "2026-12-03",
                                        "start": "07:00", "stop": "19:00"}}),
        ("Rig 3", 600, {"background": {"kind": "shifts", "shifts": [{"days": WEEKDAYS, "start": "06:00", "stop": "18:00"}]},
                        "specific": [{"kind": "runs", "runs": [["2027-01-11T00:00", "2027-01-21T00:00"]],
                                      "covers": ["2027-01-11T00:00", "2027-01-21T00:00"]}]}),
        ("Rig 4", 3400, {"background": {"kind": "rate", "amount": 4000, "per": "year"}}),
    ]
    rigs = {}
    for name, hours, plan in plans:
        rig = m.create_position(name, parent_id=fleet)["id"]
        _part(m, db, rig, "Hydraulic pump", "pump", "2025-01-06", hours, 9000)
        m.set_operating_plan(rig, plan, from_=TODAY)
        rigs[name] = rig
    return fleet, rigs


DREDGE_HOURS = [488, 336, 320, 368, 352, 336, 352, 352, 352, 352, 336, 352]


def test_hours_by_month_from_the_plan_set_runs_first(setting):
    m, db, fetch = setting
    pump, _imp = dredge(m, db)
    out = fl.node_forecast(m, fetch, "position", pump, pump, 12)
    assert [r["start"][:7] for r in out["rows"]][:2] == ["2026-12", "2027-01"]
    assert [r["hours"] for r in out["rows"]] == pytest.approx(DREDGE_HOURS, abs=1e-6)
    assert out["totals"]["hours"] == pytest.approx(4296)
    # The campaign shows in December's failures (planning values, renewal from 2,610 h).
    assert out["rows"][0]["failures"] == pytest.approx(0.0646, abs=2e-4)
    assert out["totals"]["failures"] == pytest.approx(0.803, abs=0.002)
    # Hours by position: only P-201's own (the impeller takes P-201's plan: the same hours, not repeated).
    assert [x["position"]["name"] for x in out["hours_by_position"]] == ["Dredge pump P-201"]
    assert out["hours_by_position"][0]["total"] == pytest.approx(4296)
    assert "14 set runs on top, to 21 Dec 2026, 02:00" in out["hours_basis"]
    by = {x["position"]["name"]: x for x in out["by_position"]}
    assert by["Impeller"]["hours"] == pytest.approx(4296) and by["Dredge pump P-201"]["hours"] == pytest.approx(4296)


def test_hours_by_month_for_a_fleet_each_rig_on_its_own_plan(setting):
    m, db, fetch = setting
    fleet, rigs = drill_fleet(m, db)
    out = fl.node_forecast(m, fetch, "position", fleet, fleet, 12)
    # The fleet has no plan of its own: no hours of its own, one line per rig.
    assert all(r["hours"] is None for r in out["rows"]) and out["totals"]["hours"] is None
    got = {x["position"]["name"]: x for x in out["hours_by_position"]}
    assert sorted(got) == ["Rig 1", "Rig 2", "Rig 3", "Rig 4"]
    assert {k: v["total"] for k, v in got.items()} == pytest.approx(
        {"Rig 1": 8760, "Rig 2": 2196, "Rig 3": 3276, "Rig 4": 4000}, abs=0.01)
    assert sum(got["Rig 3"]["hours"]) == pytest.approx(3276, abs=0.01)
    assert all(len(v["hours"]) == 12 for v in got.values())



def test_a_12_month_forecast_begun_mid_month_is_12_months_long(setting):
    """Rig 1 runs all the time: 12 months from 2 Dec 2026 is 365 days, 8,760 h, by every route
    (the forecast by period that get.forecast and the REST forecast use, and the Explorer's)."""
    from backend.maintenance import position_forecast as pf

    m, db, fetch = setting
    _fleet, rigs = drill_fleet(m, db)
    m.today = lambda: "2026-12-02"
    rig1 = rigs["Rig 1"]
    fc = pf.position_forecast(m, rig1, rig1, fetch=fetch)
    assert (fc["start"], fc["end"]) == ("2026-12-02", "2027-12-01") and len(fc["rows"]) == 13
    assert fc["rows"][0]["hours"] == pytest.approx(30 * 24) and fc["rows"][-1]["hours"] == pytest.approx(24)
    assert fc["totals"]["hours"] == pytest.approx(8760)
    assert pf.horizon("2026-12-02", "quarter", 4)[1].isoformat() == "2027-12-01"
    assert pf.horizon("2026-12-02", "week", 2)[1].isoformat() == "2026-12-15"
    assert pf.horizon("2026-12-01", "month", 12)[1].isoformat() == "2027-11-30"
    out = fl.node_forecast(m, fetch, "position", rig1, rig1, 12)
    assert out["totals"]["hours"] == pytest.approx(8760)

def _weibull_through(a0, a1, alpha=6000.0, beta=2.5):
    """R(a1) / R(a0): the chance of no failure from age a0 to a1 (the closed form)."""
    import math

    return math.exp(-((a1 / alpha) ** beta - (a0 / alpha) ** beta))


def test_a_window_that_starts_later_the_campaign_alone(setting):
    m, db, fetch = setting
    pump, _imp = dredge(m, db)
    # From today to the end of 20 Dec (counter 2,952 h): 95.6% no failure (planning values).
    to_20 = fl.node_forecast(m, fetch, "position", pump, pump, window={"value": 20, "unit": "days"})
    assert 1 - to_20["totals"]["probability"] == pytest.approx(0.95601, abs=5e-4)
    # The campaign alone: from 7 Dec (2,674 h: four day shifts on) for 14 days, to the end of 20 Dec (2,952 h),
    # given it's working at the start (asked for): R(2,952) / R(2,674) = 0.9635 (from 06:00 to 02:00 exactly: 0.9632).
    camp = fl.node_forecast(m, fetch, "position", pump, pump, window={"value": 14, "unit": "days"},
                            start="2026-12-07", working_at_start=True)
    assert (camp["start"], camp["end"]) == ("2026-12-07", "2026-12-20")
    assert camp["of"]["starts_later"] and camp["of"]["span_text"] == "7 Dec 2026 to 20 Dec 2026"
    assert camp["of"]["working_at_start"] and "given it starts working" in camp["of"]["starts_text"]
    assert 1 - camp["totals"]["probability"] == pytest.approx(_weibull_through(2674, 2952), abs=5e-4)
    assert 1 - camp["totals"]["probability"] == pytest.approx(0.9632, abs=0.002)
    # By week from Monday 7 Dec: 7 runs less the 2 h of Sunday's run past midnight, then 7 runs with those 2 h
    # less the last run's 2 h past the window's end (2,952 − 2,674 = 278 h).
    assert [r["hours"] for r in camp["rows"]] == pytest.approx([138, 140], abs=1e-6)
    row = camp["models"][0]
    assert row["age"] == pytest.approx(2674) and row["age_today"] == pytest.approx(2610)
    assert "64 h more by the window's start on 7 Dec 2026" in row["rests_on"]
    assert camp["answer"].startswith("From 7 Dec 2026 to 20 Dec 2026:")
    assert any("given it starts working" in n for n in camp["notes"])
    # As it is unless asked: the part of the forecast from today inside the window. An impeller that fails in the
    # 64 h before 7 Dec (1.0%) is replaced then, and a new one hardly fails: (R(2,674) − R(2,952)) / R(2,610).
    asked = fl.node_forecast(m, fetch, "position", pump, pump, window={"value": 14, "unit": "days"}, start="2026-12-07")
    inside = _weibull_through(2610, 2674) - _weibull_through(2610, 2952)
    assert asked["totals"]["probability"] == pytest.approx(inside, abs=1e-4)
    assert asked["totals"]["failures"] == pytest.approx(
        to_20["totals"]["failures"] - fl.node_forecast(m, fetch, "position", pump, pump,
                                                       window={"value": 6, "unit": "days"})["totals"]["failures"], abs=1e-4)
    assert not asked["of"]["working_at_start"] and "it is the forecast from today" in asked["of"]["starts_text"]
    assert [r["hours"] for r in asked["rows"]] == [r["hours"] for r in camp["rows"]]
    assert "if it hasn't failed" in asked["models"][0]["rests_on"]
    # A window in operating hours from a later start: 280 h from 7 Dec ends at 02:00 on 21 Dec, so the
    # window's last day is 21 Dec.
    hrs = fl.node_forecast(m, fetch, "position", pump, pump, window={"value": 280, "unit": "hours"},
                           start="2026-12-07")
    assert hrs["end"] == "2026-12-21" and "to the end of Mon 21 Dec 2026" in hrs["of"]["window"]["conversion"]
    # From today the window is as before; a start in the past, or later than 10 years, is refused.
    from backend.maintenance.service import Invalid

    with pytest.raises(Invalid, match="today or later"):
        fl.node_forecast(m, fetch, "position", pump, pump, start="2026-11-30")
    same = fl.node_forecast(m, fetch, "position", pump, pump, 12, start=TODAY)
    assert not same["of"]["starts_later"] and same["totals"]["failures"] == pytest.approx(0.803, abs=0.002)


def test_a_later_window_a_year_from_march(setting):
    m, db, fetch = setting
    pump, _imp = dredge(m, db)
    # 12 months from 1 Mar 2027: the impeller is aged by Dec–Feb's hours (488 + 336 + 320 = 1,144 h) to 3,754 h.
    out = fl.node_forecast(m, fetch, "position", pump, pump, 12, start="2027-03-01")
    assert (out["start"], out["end"]) == ("2027-03-01", "2028-02-29")
    assert out["models"][0]["age"] == pytest.approx(2610 + 1144)
    assert out["rows"][0]["hours"] == pytest.approx(368)


def flood_set(m, db):
    """SUP-OPS-02: pump set PS-1 booked for ten night runs only (18:00 to 06:00 from 14 Dec), its engine
    (Weibull 4,000 h, 1.1) 1,100 h old and its pump end (1,800 h, 2.0) fitted at 200 h, so 900 h old."""
    _life(db, "engine", 4000, 1.1)
    _life(db, "pump_end", 1800, 2.0)
    ps = m.create_position("Pump set PS-1")["id"]
    meter = m.add_point(ps, "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 0, on="2025-01-01")
    m.record_reading(meter, 200, on="2025-06-01")
    m.record_reading(meter, 1100, on=TODAY)
    for name, life, fitted, cost in (("Engine", "engine", "2025-01-01", 18000), ("Pump end", "pump_end", "2025-06-01", 7500)):
        pos = m.create_position(name, parent_id=ps)["id"]
        m.fit(pos, new_item={"name": f"{name} SN1"}, on=fitted)
        mode = m.add_failure_mode(pos, f"{name} fails")["id"]
        m.set_mode_costs(mode, failure_cost=cost)
        pm.link_saved(m, db, [ORG], set(), pos, "model", life, [mode])
    nights = [[f"2026-12-{d:02d}T18:00", f"2026-12-{d + 1:02d}T06:00"] for d in range(14, 24)]
    m.set_operating_plan(ps, {"background": {"kind": "runs", "runs": nights}}, from_=TODAY)
    return ps, nights


def test_the_chance_of_no_failure_at_all_across_a_set(setting):
    m, db, fetch = setting
    ps, _nights = flood_set(m, db)
    out = fl.node_forecast(m, fetch, "position", ps, ps, window={"value": 1, "unit": "months"})
    by = {r["position"]["name"]: r for r in out["models"]}
    assert by["Engine"]["age"] == pytest.approx(1100) and by["Pump end"]["age"] == pytest.approx(900)
    # Each part's chance of none: R(1,220)/R(1,100) = 0.9713 and R(1,020)/R(900) = 0.9314; the set 0.9046.
    assert 1 - by["Engine"]["probability"] == pytest.approx(_weibull_through(1100, 1220, 4000, 1.1), abs=5e-4)
    assert 1 - by["Pump end"]["probability"] == pytest.approx(_weibull_through(900, 1020, 1800, 2.0), abs=5e-4)
    nf = out["totals"]["no_failure"]
    assert nf["probability"] == pytest.approx(0.9046, abs=5e-4)
    assert nf["lives"] == 2 and nf["independent"]
    assert nf["text"].startswith("90.5% chance of no failure at all from 1 Dec 2026 to 31 Dec 2026 across the 2 lives")
    assert "assuming they fail independently" in nf["text"]


def test_the_chance_of_no_failure_across_a_fleet_on_four_plans(setting):
    m, db, fetch = setting
    fleet, _rigs = drill_fleet(m, db)
    out = fl.node_forecast(m, fetch, "position", fleet, fleet, 12)
    # Each rig's pump through its own plan (planning values: renewal, RePyability and simulation agree).
    per = sorted(r["expected_failures"] for r in out["models"])
    assert per == pytest.approx(sorted([1.2860, 0.3987, 0.3376, 0.6263]), abs=0.003)
    assert out["totals"]["failures"] == pytest.approx(2.6486, abs=0.01)
    assert out["totals"]["failures_range"] == [1, 5]
    assert out["totals"]["no_failure"]["probability"] == pytest.approx(0.03225, abs=5e-4)
    assert out["totals"]["no_failure"]["text"].startswith("3.23% chance of no failure at all")
    assert out["totals"]["no_failure"]["percent"] == "3.23%"  # the one rounding, for the sentence and the tile
    # How many pumps to hold for the year at 95%: 5 (97.9% chance of enough; 4 gives 91.7%), from the
    # four rigs' counts convolved (planning values: simulation P(<=5) 0.9786).
    sp = out["lines"]["totals"]["spares"]
    hold = sp["like_items"]["hold"]
    assert hold["level"] == 0.95 and hold["hold"] == 5
    assert hold["enough"] == pytest.approx(0.979, abs=0.003) and hold["one_less"] == pytest.approx(0.917, abs=0.003)
    assert len(sp["parts"]) == 1 and sp["parts"][0]["positions"] == 4 and sp["parts"][0]["hold"]["hold"] == 5
    assert fl.hold_at(sp["parts"][0]["cdf"], 0.9)["hold"] == 4


def test_one_life_has_no_independence_to_assume(setting):
    m, db, fetch = setting
    pump, _imp = dredge(m, db)
    nf = fl.node_forecast(m, fetch, "position", pump, pump, 12)["totals"]["no_failure"]
    assert nf["probability"] == pytest.approx(1 - 0.7265, abs=5e-4) and not nf["independent"]
    assert "independently" not in nf["text"]


def test_no_failure_with_a_check_counted_is_from_the_count_s_distribution():
    """With an on-condition check finding 80% of warnings, no failure means every failure there would have
    been is found: Σ P(k) × 0.2^k. P(0, 1, 2) = 0.5, 0.3, 0.2 gives 0.5 + 0.06 + 0.008 = 0.568."""
    from backend.maintenance import position_forecast as pf

    class Fc:
        method, notes = "numerical", ()
        expected_failures = [0.7]
        expected_cost = None
        total = {"expected_failures": 0.7, "probability": 0.5, "failure_probabilities": [0.5, 0.3, 0.2]}

    assert pf._none_of(pf._Credited(Fc(), 0.2)) == pytest.approx(0.568)
    assert pf._none_of(Fc()) == pytest.approx(0.5)


# ---- Missions and Optimise on the plan's real timeline, not its yearly average (Dec 2026) ---------------

def test_the_clock_carries_the_plan_and_reads_its_timeline(setting):
    from datetime import datetime as dt

    from backend.services import running_clock as rc

    m, db, _fetch = setting
    pump, _imp = dredge(m, db)
    clock = rc.for_position(m, pump)
    assert not clock.steady and rc.has_timeline(clock)
    # The yearly average: 4,296 h over 365 days, 11.77 h a day.
    assert clock.hours_per_day == pytest.approx(4296 / 365, rel=1e-6)
    # December as it runs: 64 h of shifts, 280 h of campaign, 144 h of shifts = 488 h (the average: 365 h).
    assert rc.hours_between(clock, "2026-12-01", "2027-01-01") == pytest.approx(488, abs=1e-6)
    assert rc.hours_between(clock, "2026-12-07", dt(2026, 12, 21, 2)) == pytest.approx(280, abs=1e-6)
    # 1,390 h from today (the impeller's 4,000 h change): 344 h to 02:00 21 Dec, then 65 shifts and 6 h,
    # so 12:00 on Mon 22 Mar 2027 = 111.5 days (the average would give 118.1 days).
    assert rc.reached(clock, 1390) == dt(2027, 3, 22, 12, 0)
    days, words = rc.timeline_days(clock, 1390)
    assert days == pytest.approx(111.5, abs=1e-6)
    assert "from 1 Dec 2026 to 22 Mar 2027 12:00" in words and "yearly average" in words
    # Saved with an analysis and read back: the same timeline from the same day.
    again = rc.Clock.from_dict(clock.to_dict())
    assert again.start == TODAY and rc.reached(again, 1390) == dt(2027, 3, 22, 12, 0)


def test_a_mission_in_calendar_time_counts_the_plan_as_it_runs(setting):
    from datetime import date as d

    from backend.services import mission_answers as ma
    from backend.services import running_clock as rc

    m, db, _fetch = setting
    pump, _imp = dredge(m, db)
    clock = rc.for_position(m, pump)
    first = d(2026, 12, 1)
    # A one-month mission from 1 Dec: 488 operating hours (at the average it was 30.4 days × 11.77 = 358 h).
    assert ma.running_length({"value": 1, "unit": "months"}, "hours", clock, first) == pytest.approx(488)
    assert ma.running_length({"value": 1, "unit": "months"}, "hours", clock) == pytest.approx(365.25 / 12 * 4296 / 365)
    # The campaign fortnight as one mission from 7 Dec: 14 days = 278 h (the last run's 2 h after 21 Dec 00:00).
    assert ma.running_length({"value": 14, "unit": "days"}, "hours", clock, d(2026, 12, 7)) == pytest.approx(278)
    # Phases one after another: December then January, each its own month's hours.
    assert ma.phases_on_timeline([{"duration": 1}, {"duration": 1}], "months", "hours", clock, first) \
        == pytest.approx([488, 336])
    # When the mission's hours are reached: 344 h from 1 Dec is the campaign's last stop, 02:00 21 Dec.
    span = ma.calendar_span(344, "hours", clock, "2026-12-01", TODAY)
    assert span["end"] == "2026-12-21" and span["end_at"] == "2026-12-21T02:00" and span["timeline"]
    words = ma.clock_words("calendar", 488, "hours", None, {"length": {"value": 1, "unit": "months"}}, clock, first)
    assert words["words"].startswith("1 months from 1 Dec 2026 ≈ 488 operating hours on this position's operating plan")
    assert words["timeline"] and words["calendar_length"] == {"value": 1, "unit": "months"}


def test_optimise_puts_a_replacement_age_on_the_calendar_through_the_plan(setting):
    from backend.maintenance import task_optimise as to
    from backend.services import running_clock as rc
    from backend.services import strategy_store

    m, db, _fetch = setting
    pump, _imp = dredge(m, db)
    clock = rc.for_position(m, pump)
    # A task by the calendar: 1,390 operating hours from today is 111.5 days on the plan (not 118.1).
    value, how = to._to_task_unit(1390.0, "hours", "days", clock)
    assert value == pytest.approx(111.5) and "on this position's operating plan as it runs" in how
    weeks, _ = to._to_task_unit(1390.0, "hours", "weeks", clock)
    assert weeks == pytest.approx(111.5 / 7)
    # Optimal replacement run from the position (Open in › Optimise): its calendar figure on the timeline.
    inputs = {"distribution_id": "weibull", "params": [{"name": "alpha", "value": 6000.0}, {"name": "beta", "value": 2.5}],
              "planned_cost": 3000, "unplanned_cost": 14000, "unit": "hours"}
    out = strategy_store.compute("optimal_replacement", {**inputs, "hours_per_day": clock.hours_per_day,
                                                          "clock": clock.to_dict()})
    t = out["optimal_time"]
    assert out["calendar"]["timeline"]
    assert out["calendar"]["value"] == pytest.approx(rc.timeline_days(clock, t)[0])
    assert rc.reached(clock, t) is not None
    # A plan the same every day converts at its rate, as before.
    flat = m.create_position("Flat pump")["id"]
    m.set_operating_plan(flat, {"background": {"kind": "continuous"}}, from_=TODAY)
    assert not rc.has_timeline(rc.for_position(m, flat))


def test_a_saved_mission_s_phases_are_the_plan_s_hours(setting):
    """A mission on the impeller with calendar phases (December, then January) is stored as the hours the
    plan gives each month: 488 h and 336 h, not two equal shares of the yearly average."""
    from backend.maintenance import position_models as pmod

    m, db, _fetch = setting
    pump, imp = dredge(m, db)
    got = pmod.save_position_mission(m, db, [ORG], set(), imp, ORG, name="Dec and Jan",
                                     setup={"start": "now", "calendar": {"linked": True}, "from": "new"},
                                     length={"value": 2, "unit": "months"},
                                     phases=[{"name": "December", "duration": 1}, {"name": "January", "duration": 1}])
    rbd = db.rbds.find_one({"_id": got["rbd"]["id"]})
    durations = [p["duration"] for p in rbd["graph"]["phases"]]
    assert durations == pytest.approx([488, 336], abs=1e-6)


# ---- an unsaved what-if plan, side by side ------------------------------------------------------------

def conveyor(m, db):
    """PLN-OPS-01: conveyor CV-2 on one shift (Mon-Fri 07:00 to 15:00); its drive gearbox (Weibull 9,000 h,
    1.8) 3,088 h old; an oil and inspection service every 1,000 h on CV-2's counter, last at 3,000 h."""
    _life(db, "gearbox", 9000, 1.8)
    cv = m.create_position("Crusher feed conveyor CV-2")["id"]
    gb = m.create_position("Drive gearbox", parent_id=cv)["id"]
    m.fit(gb, new_item={"name": "Gearbox SN1"}, on="2025-02-03")
    meter = m.add_point(cv, "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 0, on="2025-02-03")
    m.record_reading(meter, 3000, on="2026-11-13")
    m.record_reading(meter, 3088, on=TODAY)
    mode = m.add_failure_mode(gb, "Gearbox fails")["id"]
    m.set_mode_costs(mode, failure_cost=22000)
    pm.link_saved(m, db, [ORG], set(), gb, "model", "gearbox", [mode])
    task = m.create_task(gb, "Oil and inspection service", 1000, "hours", last_done="2026-11-13", point_id=meter)["id"]
    m.set_operating_plan(cv, {"background": {"kind": "shifts",
                                             "shifts": [{"days": WEEKDAYS, "start": "07:00", "stop": "15:00"}]}},
                         from_=TODAY)
    return cv, gb, task


TWO_SHIFTS = {"background": {"kind": "shifts", "shifts": [{"days": WEEKDAYS, "start": "06:00", "stop": "22:00"}]}}


def test_a_what_if_plan_beside_the_plan_as_it_is(setting):
    m, db, fetch = setting
    cv, _gb, task = conveyor(m, db)
    before = m.operating_plan(cv)
    out = fl.node_forecast(m, fetch, "position", cv, cv, 12, plan_whatif={"plan": TWO_SHIFTS, "from": "2027-03-01"})
    side = out["plan_whatif"]
    now, alt = side["as_is"], side["whatif"]
    # One shift as now (planning values): 2,088 h, 0.205 failures, $4,516; services at 15:00 on 7 May and 29 Oct.
    assert now["hours"] == pytest.approx(2088) and now["failures"] == pytest.approx(0.2053, abs=0.002)
    assert now["failure_cost"] == pytest.approx(4515.77, abs=50)
    oil = next(x for x in now["services"] if x["id"] == task)
    assert oil["moments"] == ["2027-05-07T15:00", "2027-10-29T15:00"]
    # Two shifts from 1 Mar: 3,664 h, 0.386 failures (36.3% chance of one or more), $8,500; three services.
    assert alt["hours"] == pytest.approx(3664) and alt["failures"] == pytest.approx(0.3864, abs=0.002)
    assert alt["probability"] == pytest.approx(0.3626, abs=0.002)
    assert alt["failure_cost"] == pytest.approx(8500, abs=100)
    oil2 = next(x for x in alt["services"] if x["id"] == task)
    assert oil2["moments"] == ["2027-04-02T22:00", "2027-06-30T14:00", "2027-09-24T22:00"]
    # By month: Dec to Feb unchanged, then March's cost about $766.
    assert [r["hours"] for r in side["rows"]][:4] == pytest.approx([184, 168, 160, 368])
    assert side["rows"][3]["unplanned_cost"] == pytest.approx(766.06, abs=5)
    assert side["words"] == "What if Crusher feed conveyor CV-2 ran Monday to Friday, 06:00 to 22:00, from 1 Mar 2027"
    assert len(side["ended"]) == 1 and side["ended"][0]["text"].startswith("Monday to Friday, 07:00")
    # Nothing was saved: the plan as recorded is the one shift, and the forecast after is as before.
    assert m.operating_plan(cv) == before
    again = fl.node_forecast(m, fetch, "position", cv, cv, 12)
    assert again["totals"]["failures"] == pytest.approx(now["failures"])
    assert "plan_whatif" not in again


def test_a_what_if_on_runs_only_five_more_nights(setting):
    m, db, fetch = setting
    ps, nights = flood_set(m, db)
    more = nights + [[f"2026-12-{d:02d}T18:00", f"2026-12-{d + 1:02d}T06:00"] for d in range(24, 29)]
    out = fl.node_forecast(m, fetch, "position", ps, ps, window={"value": 1, "unit": "months"},
                           plan_whatif={"plan": {"background": {"kind": "runs", "runs": more}}})
    side = out["plan_whatif"]
    # Ten nights: the set gets through 90.5% of the time; fifteen nights (180 h): 85.7%; cost $1,038 to $1,568.
    assert side["as_is"]["no_failure"] == pytest.approx(0.9046, abs=5e-4)
    assert side["whatif"]["no_failure"] == pytest.approx(0.8574, abs=5e-4)
    assert side["whatif"]["hours"] == pytest.approx(180) and side["as_is"]["hours"] == pytest.approx(120)
    assert side["as_is"]["failure_cost"] == pytest.approx(1038, abs=5)
    assert side["whatif"]["failure_cost"] == pytest.approx(1568, abs=5)


def test_a_what_if_plan_is_checked(setting):
    from backend.maintenance.service import Invalid

    m, db, fetch = setting
    cv, gb, _task = conveyor(m, db)
    with pytest.raises(Invalid, match="what-if plan"):
        fl.node_forecast(m, fetch, "position", cv, cv, 12, plan_whatif={"plan": {"background": {"kind": "nope"}}})
    with pytest.raises(Invalid, match="today or later"):
        fl.node_forecast(m, fetch, "position", cv, cv, 12, plan_whatif={"plan": TWO_SHIFTS, "from": "2026-01-01"})
    other = m.create_position("Elsewhere")["id"]
    with pytest.raises(Invalid, match="opened or one inside it"):
        fl.node_forecast(m, fetch, "position", cv, cv, 12, plan_whatif={"plan": TWO_SHIFTS, "position_id": other})


def test_age_replacement_through_the_plan_with_the_counter_above(setting):
    """ANA-OPS-01, stage 7: the impeller replaced every 4,000 h on P-201's counter (a failure restarts the count):
    0.384 failures, 0.814 planned changes, $7,816 a year (planning values: simulation 0.3840 and 0.8135)."""
    m, db, fetch = setting
    pump, imp = dredge(m, db)
    mode = m._modes_on(imp)[0]["id"]
    meter = next(p for p in m.s.inn(m.org, pump, "ON") if p["label"] == "MeasurementPoint")["id"]
    task = m.create_task(imp, "Replace impeller", 4000, "hours", outcome="fixed_interval", last_done="2026-03-02",
                         failure_mode_id=mode, point_id=meter)["id"]
    m.set_task_cost(task, 3000)
    out = fl.node_forecast(m, fetch, "position", pump, pump, 12)
    t = next(x for x in out["tasks"] if x["id"] == task)
    assert t["moments"] == ["2027-03-22T12:00"]
    assert out["totals"]["failures"] == pytest.approx(0.384, abs=0.01)
    planned = next(x for x in out["lines"]["lines"] if x["kind"] == "planned")
    assert planned["times"]["expected"] == pytest.approx(0.8144, abs=0.01)
    assert out["lines"]["totals"]["cost"]["expected"] == pytest.approx(7816, abs=100)



def test_a_what_if_on_a_position_that_runs_to_the_plan_above_it(setting):
    """PLN-OPS-01 as seeded: the hour meter and the oil service on the gearbox, the plan on CV-2. The
    what-if opened from the gearbox (no plan of its own) ran as CV-2 until 1 Mar and two shifts from
    it: 3,664 h, 0.386 failures and $8,500, where it used to show the one shift on both sides."""
    m, db, fetch = setting
    _life(db, "gearbox", 9000, 1.8)
    cv = m.create_position("Crusher feed conveyor CV-2")["id"]
    gb = m.create_position("Drive gearbox", parent_id=cv)["id"]
    m.fit(gb, new_item={"name": "Gearbox SN1"}, on="2025-02-03")
    meter = m.add_point(gb, "Gearbox hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 0, on="2025-02-03")
    m.record_reading(meter, 3000, on="2026-11-13")
    m.record_reading(meter, 3088, on=TODAY)
    mode = m.add_failure_mode(gb, "Gearbox fails")["id"]
    m.set_mode_costs(mode, failure_cost=22000)
    pm.link_saved(m, db, [ORG], set(), gb, "model", "gearbox", [mode])
    task = m.create_task(gb, "Oil and inspection service", 1000, "hours", last_done="2026-11-13",
                         point_id=meter)["id"]
    m.set_operating_plan(cv, {"background": {"kind": "shifts",
                                             "shifts": [{"days": WEEKDAYS, "start": "07:00", "stop": "15:00"}]}},
                         from_=TODAY)
    before = m.operating_plan(cv)
    out = fl.node_forecast(m, fetch, "position", gb, cv, 12, plan_whatif={"plan": TWO_SHIFTS, "from": "2027-03-01"})
    side = out["plan_whatif"]
    now, alt = side["as_is"], side["whatif"]
    assert now["hours"] == pytest.approx(2088) and now["failure_cost"] == pytest.approx(4515.77, abs=50)
    assert alt["hours"] == pytest.approx(3664) and alt["failures"] == pytest.approx(0.3864, abs=0.002)
    assert alt["failure_cost"] == pytest.approx(8500, abs=100)
    oil = next(x for x in alt["services"] if x["id"] == task)
    assert oil["moments"] == ["2027-04-02T22:00", "2027-06-30T14:00", "2027-09-24T22:00"]
    assert [r["hours"] for r in side["rows"]][:4] == pytest.approx([184, 168, 160, 368])
    assert side["unchanged"] is None
    assert side["inherited_from"]["id"] == cv
    assert side["words"].endswith("from 1 Mar 2027 (until then, as Crusher feed conveyor CV-2 runs)")
    assert m.operating_plan(cv) == before and m._plans_on(gb) == []


def test_a_what_if_that_changes_nothing_says_why(setting):
    m, db, fetch = setting
    cv, _gb, _task = conveyor(m, db)
    out = fl.node_forecast(m, fetch, "position", cv, cv, 12, plan_whatif={"plan": TWO_SHIFTS, "from": "2028-01-10"})
    side = out["plan_whatif"]
    assert side["whatif"]["hours"] == side["as_is"]["hours"]
    assert side["unchanged"].startswith("Nothing changes: the what-if starts on 10 Jan 2028, after the window ends")
    same = {"background": {"kind": "shifts", "shifts": [{"days": WEEKDAYS, "start": "07:00", "stop": "15:00"}]}}
    side = fl.node_forecast(m, fetch, "position", cv, cv, 12, plan_whatif={"plan": same})["plan_whatif"]
    assert side["unchanged"].startswith("Nothing changes: the what-if gives Crusher feed conveyor CV-2 the same")


def test_a_campaign_window_by_its_dates(setting):
    """A window in days from a later first day: the flood campaign of 14 to 24 Dec (11 days), as the page
    asks for it when its last day is picked."""
    m, db, fetch = setting
    ps, _nights = flood_set(m, db)
    out = fl.node_forecast(m, fetch, "position", ps, ps, window={"value": 11, "unit": "days"}, start="2026-12-14")
    assert out["of"]["start"] == "2026-12-14" and out["of"]["end"] == "2026-12-24"
    assert out["of"]["period"] == "week" and out["of"]["window"]["days"] == 11
    assert out["of"]["span_text"] == "14 Dec 2026 to 24 Dec 2026"


def test_a_forecast_with_no_duty_and_no_counter_says_it_assumes_24_h_a_day(setting):
    """#1010 (PLN-BLD-02): the pump with no plan and no hours counter forecast 1.94 failures with nothing
    on the number saying it rests on running all the time. The answer, the totals and a state say so."""
    m, db, fetch = setting
    _life(db, "impeller", 6000, 2.5)
    pump = m.create_position("Dredge pump P-201")["id"]
    m.fit(pump, new_item={"name": "Impeller SN1"}, on="2026-03-02")
    pm.link_saved(m, db, [ORG], set(), pump, "model", "impeller", [])
    out = fl.node_forecast(m, fetch, "position", pump, pump, 12)
    assert out["totals"]["failures"] > 1  # aged 24 h a day since March: far more than the planned 0.803
    assert out["totals"]["assumes_24h"] is True
    assert out["models"][0]["assumes_24h"] is True
    assert "failures expected" in out["answer"] and "assuming it runs 24 h a day" in out["answer"]
    state = next(s for s in out["states"] if s["kind"] == "assumes_24h")
    assert state["text"].startswith("Dredge pump P-201: no duty and no hours counter")


def test_a_forecast_on_a_plan_and_a_counter_assumes_nothing(setting):
    m, db, fetch = setting
    pump, _imp = dredge(m, db)
    out = fl.node_forecast(m, fetch, "position", pump, pump, 12)
    assert out["totals"]["assumes_24h"] is False
    assert "24 h a day" not in out["answer"]
    assert not any(s["kind"] == "assumes_24h" for s in out["states"])


def test_an_age_read_yesterday_is_carried_to_today_through_the_plan(setting):
    """The impeller's hour meter read 2,610 h at 00:00 on Tue 1 Dec; on Wed 2 Dec its age is 2,626 h
    (Tuesday's 06:00 to 22:00 shift, 16 h), not 2,610 h plus a day at the readings' average rate
    (2,610 h over 274 days: 2,619.5 h)."""
    from backend.maintenance import forecast as class_fc
    from backend.maintenance import position_forecast as pf

    m, db, fetch = setting
    pump, imp = dredge(m, db)
    m.today = lambda: "2026-12-02"
    got = class_fc._use_age(m, imp, m.current_fitment(imp), "hours", age_only=True)
    assert got["age"] == pytest.approx(2626, abs=1e-6)
    [row] = pm.ages_now(m, fetch, imp)
    assert row["age"] == pytest.approx(2626, abs=0.01)
    # It says so: 2,610 h read on 1 Dec plus 16 h the plan adds since.
    assert row["counter"]["reading"] == pytest.approx(2610) and row["counter"]["read_on"][:10] == "2026-12-01"
    assert row["projected"] == {"added": pytest.approx(16, abs=0.01), "by": "plan"}
    fc = pf.position_forecast(m, pump, pump, fetch=fetch)
    line = next(r for r in fc["lines"]["lines"] if r.get("ages"))
    assert line["ages"] == [pytest.approx(2626, abs=0.5)]


def test_hours_basis_names_the_counter_below_and_writes_dates_as_the_app_does(setting):
    """A plan on the pump, the hours counter on the impeller below it: the basis says the impeller's
    age is projected from its counter (not "no counter here"), and the set runs' end is "21 Dec 2026,
    02:00", not ISO."""
    m, db, fetch = setting
    _life(db, "impeller", 6000, 2.5)
    pump = m.create_position("Dredge pump P-201")["id"]
    imp = m.create_position("Impeller", parent_id=pump)["id"]
    m.fit(imp, new_item={"name": "Impeller SN1"}, on="2026-03-02")
    meter = m.add_point(imp, "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 0, on="2026-03-02")
    m.record_reading(meter, 2610, on=TODAY)
    camp = [[f"2026-12-{d:02d}T06:00", f"2026-12-{d + 1:02d}T02:00"] for d in range(7, 21)]
    m.set_operating_plan(pump, {"background": {"kind": "shifts",
                                               "shifts": [{"days": WEEKDAYS, "start": "06:00", "stop": "22:00"}]},
                                "specific": [{"kind": "runs", "runs": camp}]}, from_=TODAY)
    out = fl.node_forecast(m, fetch, "position", pump, pump, 12)
    basis = out["hours_basis"]
    assert "to 21 Dec 2026, 02:00" in basis and "T02:00" not in basis
    assert "no hours counter reading here" not in basis
    assert "the age of Impeller is projected by the plan from its hours counter (2,610 h on 1 Dec 2026)" in basis


def test_hours_basis_tells_counters_of_the_same_name_apart(setting):
    """Four drives, each with a "Drive bearing" and its own counter: the basis names three by their drive
    and says there are others, rather than "Drive bearing, Drive bearing, Drive bearing"."""
    from backend.maintenance.forecasting.hours import _anchor_words

    m, _db, _fetch = setting
    line = m.create_position("Conveyors")["id"]
    for k in range(1, 5):
        drive = m.create_position(f"Drive {k}", parent_id=line)["id"]
        bearing = m.create_position("Drive bearing", parent_id=drive)["id"]
        m.record_reading(m.add_point(bearing, "Hours", kind="counter", unit="hours")["id"], 1000 * k, on=TODAY)
        if k == 2:
            assert _anchor_words(m, {"id": line}).endswith("(Drive 1 › Drive bearing, Drive 2 › Drive bearing)")
    assert _anchor_words(m, {"id": line}).endswith(
        "(Drive 1 › Drive bearing, Drive 2 › Drive bearing, Drive 3 › Drive bearing and others)")


def test_moment_words():
    from backend.maintenance.operating_plan import moment_words

    assert moment_words("2026-12-21T02:00") == "21 Dec 2026, 02:00"
    assert moment_words("2027-01-21T00:00") == "21 Jan 2027"
    assert moment_words("not a date") == "not a date"


def test_a_what_if_on_a_truck_compares_the_truck_s_hours_on_both_sides(setting):
    """FLT-J04: a truck with no plan or counter of its own, its two parts each on their own hour meter
    (about 4 h a day from their readings). The what-if runs the truck 24 h a day for 30 days. The hours
    row set the parts' hours added up (about 242 h) against the truck's 720 h; now the truck's own hours
    are on both sides (none recorded as it is), and each part's failures follow the what-if."""
    m, db, fetch = setting
    _life(db, "engine", 4000, 1.1)
    truck = m.create_position("Haul truck HT-9")["id"]
    parts = {}
    for name in ("Engine", "Pump"):
        pos = m.create_position(name, parent_id=truck)["id"]
        m.fit(pos, new_item={"name": f"{name} SN1"}, on="2025-01-01")
        meter = m.add_point(pos, f"{name} hours", kind="counter", unit="hours")["id"]
        m.record_reading(meter, 0, on="2025-01-01")
        m.record_reading(meter, 2000, on=TODAY)
        mode = m.add_failure_mode(pos, f"{name} fails")["id"]
        pm.link_saved(m, db, [ORG], set(), pos, "model", "engine", [mode])
        parts[name] = pos
    out = fl.node_forecast(m, fetch, "position", truck, truck, window={"value": 30, "unit": "days"},
                           plan_whatif={"plan": {"background": {"kind": "continuous"}}})
    side = out["plan_whatif"]
    now, alt = side["as_is"], side["whatif"]
    assert sum(x["total"] for x in now["hours_by_position"]) > 100  # the parts' own hours, as before
    assert now["target_hours"] is None
    assert alt["target_hours"] == pytest.approx(720, abs=1)
    # Each part's failures follow the what-if: more running, more failures, per part.
    by_now = {x["position"]["id"]: x["failures"] for x in now["parts"]}
    by_alt = {x["position"]["id"]: x["failures"] for x in alt["parts"]}
    for pos in parts.values():
        assert by_alt[pos] > by_now[pos] > 0
    assert sum(by_alt.values()) == pytest.approx(alt["failures"], rel=1e-3)
