"""Roster plans and set runs carried into a later plan (planning #1186, Dec 2026 persona review).

* A roster's "hours a week" is averaged over whole cycles, so it doesn't depend on the anchor:
  4 on, 4 off, 07:00 to 19:00 is 12 h x 4 / 8 days x 7 = 42 h (was 39 with the first day on
  3 Dec 2026, because 28 days from Mon 1 Jan 2024 held 13 days on, not 14).
* A roster whose start is its stop is refused (the library can't run it, and the what-if then read
  8,760 h a year for a week on, week off).
* A plan's set runs count only while that plan applies: a what-if that keeps the set run (as the
  form copies it) no longer overlaps the plan it cuts short (17.8 h a year, now 5,374 h).
"""

from datetime import date, datetime, timedelta, timezone

import mongomock
import pytest

from backend.maintenance import forecast_lines as fl
from backend.maintenance import operating_plan as op
from backend.maintenance import position_models as pm
from backend.tests.test_maintenance_forecast_engine import _m
from backend.tests.test_ops_plan_forecasts import ORG, _life


def _roster(anchor, on=4, off=4, start="07:00", stop="19:00"):
    return {"background": {"kind": "roster", "on": on, "off": off, "anchor": anchor, "start": start, "stop": stop}}


@pytest.mark.parametrize("anchor", ["2026-12-03", "2026-12-04", "2026-12-06", "2024-01-01", "2027-06-30"])
def test_a_roster_s_hours_a_week_are_the_same_whatever_its_anchor(anchor):
    # 12 h on each of 4 days in every 8: 48 h a cycle; 48 / 8 x 7 = 42 h a week.
    assert op.typical_week(op.check_plan(_roster(anchor))) == pytest.approx(42.0)


def test_a_roster_s_hours_a_week_with_utilisation_and_an_odd_cycle():
    # 7 on, 3 off, 06:00 to 18:00 at 50%: 12 x 7 / 10 x 7 x 0.5 = 29.4 h a week.
    plan = op.check_plan({**_roster("2026-12-01", 7, 3, "06:00", "18:00"), "utilisation": 0.5})
    assert op.typical_week(plan) == pytest.approx(29.4)


def test_a_roster_that_starts_when_it_stops_is_refused():
    with pytest.raises(op.PlanError, match="start and stop are the same"):
        op.check_plan(_roster("2026-12-12", 7, 7, "00:00", "00:00"))
    with pytest.raises(op.PlanError, match="start and stop are the same"):
        op.check_plan({"background": {"kind": "roster", "on": 7, "off": 7, "anchor": "2026-12-12"}})


@pytest.fixture
def standby_pump(monkeypatch):
    """HLP-03 (PLN-J10): standby Saturdays 08:00 to 10:00, with a set run on duty from 1 Dec 2026 to
    1 Mar 2027. Today is 12 Dec 2026."""
    from backend.services import time_zones

    monkeypatch.setattr(time_zones, "_now", lambda: datetime(2026, 12, 12, 8, tzinfo=timezone.utc))
    m = _m(ORG)
    m.today = lambda: "2026-12-12"
    db = mongomock.MongoClient()["rosters"]
    fetch = pm.fetcher(db, [ORG])
    _life(db, "seal", 2000, 2)
    pump = m.create_position("HLP-03")["id"]
    seal = m.create_position("Seal", parent_id=pump)["id"]
    m.fit(seal, new_item={"name": "Seal SN1"}, on="2025-01-01")
    meter = m.add_point(pump, "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 9206, on="2026-11-01")
    m.record_reading(meter, 9208, on="2026-12-12")
    mode = m.add_failure_mode(seal, "Seal leaks")["id"]
    m.set_mode_costs(mode, failure_cost=100)
    pm.link_saved(m, db, [ORG], set(), seal, "model", "seal", [mode])
    sat = {"kind": "shifts", "shifts": [{"days": ["Saturday"], "start": "08:00", "stop": "10:00"}]}
    m.set_operating_plan(pump, {"background": sat, "specific": [{"runs": [["2026-12-01T00:00", "2027-03-01T00:00"]]}]},
                         from_="2026-11-01")
    return m, fetch, pump


def _on_days(anchor, lo, hi, on=7, off=7):
    n, d = 0, lo
    while d < hi:
        n += (d - anchor).days % (on + off) < on
        d += timedelta(days=1)
    return n


def test_a_what_if_roster_that_keeps_the_set_run(standby_pump):
    m, fetch, pump = standby_pump
    roster = _roster("2026-12-19", 7, 7, "00:00", "23:59")
    kept = {**roster, "specific": [{"kind": "runs", "runs": [["2026-12-01T00:00", "2027-03-01T00:00"]],
                                    "covers": ["2026-12-01T00:00", "2027-03-01T00:00"]}]}
    side = fl.node_forecast(m, fetch, "position", pump, pump, 12, plan_whatif={"plan": kept})["plan_whatif"]
    # The set run from today to 1 Mar: 79 days x 24 h = 1,896 h; then the roster from 1 Mar to
    # 12 Dec 2027: 145 days on (counted from the first day on, 19 Dec) x 23 h 59 min = 3,477.6 h.
    days_on = _on_days(date(2026, 12, 19), date(2027, 3, 1), date(2027, 12, 12))
    assert days_on == 145
    assert side["whatif"]["hours"] == pytest.approx(79 * 24 + 145 * (23 + 59 / 60), abs=1)  # 5,374 h (was 17.8 h)
    # As recorded: the set run to 1 Mar, then Saturdays' 2 h.
    assert side["as_is"]["hours"] == pytest.approx(1978, abs=1)


def test_a_plan_s_set_run_stops_where_the_plan_ends(standby_pump):
    m, fetch, pump = standby_pump
    # The roster alone from today: the old plan's set run (to 1 Mar) no longer runs on inside it.
    side = fl.node_forecast(m, fetch, "position", pump, pump, 12,
                            plan_whatif={"plan": _roster("2026-12-19", 7, 7, "00:00", "23:59")})["plan_whatif"]
    days_on = _on_days(date(2026, 12, 19), date(2026, 12, 12), date(2027, 12, 12))
    assert days_on == 182
    assert side["whatif"]["hours"] == pytest.approx(182 * (23 + 59 / 60), abs=1)  # 4,365 h (was 5,374 h)
