"""The failure ranking's operating hours (planning #1189; PLN-J06, SUP-J06, SYS-J06).

* A past window takes the duty as it was planned then, not next year's: two standby pumps run
  Saturdays 08:00 to 10:00; HLP-03 also has a run booked from 1 Dec 2026 to 1 Mar 2027. Over 2025 both
  ran 52 Saturdays x 2 h = 104 h (HLP-03 was credited about 1,980 h a year from the booked run).
* Each position's hours start at its own first fitting: units built today have a day's hours in
  every window, so "All" and "Last 12 months" agree (were 24 h against 8,760 h).
* Positions fitted at different times get their own spans, not the whole window from the earliest.
"""

from datetime import date, datetime, timedelta, timezone

import pytest

from backend.maintenance import failure_ranking as fr
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore

TODAY = "2026-12-12"
SATURDAY = {"kind": "shifts", "shifts": [{"days": ["Saturday"], "start": "08:00", "stop": "10:00"}]}


@pytest.fixture()
def m(monkeypatch):
    from backend.services import time_zones

    monkeypatch.setattr(time_zones, "_now", lambda: datetime(2026, 12, 12, 8, tzinfo=timezone.utc))
    m = Maintenance(GraphStore(":memory:", PROJECTORS), "user-rank-hours", "tester")
    m.today = lambda: TODAY
    return m


def _rows(m, root, **kw):
    return {r["name"]: r for r in fr.failure_ranking(m, root, **kw)["rows"]}


def _saturdays(a: date, b: date) -> int:
    return sum(1 for k in range((b - a).days + 1) if (a + timedelta(days=k)).weekday() == 5)


def test_a_past_window_takes_the_duty_planned_then_not_next_year_s(m):
    station = m.create_position("High-lift pumping")["id"]
    for name, run in (("HLP-03", True), ("HLP-04", False)):
        p = m.create_position(name, parent_id=station)["id"]
        m.fit(p, new_item={"name": f"{name} pump"}, on="2020-01-01")
        plan = {"background": SATURDAY}
        if run:
            plan["specific"] = [{"runs": [["2026-12-01T00:00", "2027-03-01T00:00"]]}]
        m.set_operating_plan(p, plan, from_="2026-11-01")
    rows = _rows(m, station, window="range", since="2025-01-01", until="2025-12-31")
    hand = 2 * _saturdays(date(2025, 1, 1), date(2025, 12, 31))
    assert hand == 104
    assert rows["HLP-03"]["hours"] == pytest.approx(hand) and rows["HLP-04"]["hours"] == pytest.approx(hand)
    # From the plan's start to today the booked run counts for the days it has run: 1 to 12 Dec, 12 days
    # of 24 h, plus the Saturdays before it (Nov 2026).
    rows = _rows(m, station, window="range", since="2026-11-01", until=TODAY)
    nov = 2 * _saturdays(date(2026, 11, 1), date(2026, 11, 30))
    assert rows["HLP-03"]["hours"] == pytest.approx(nov + 12 * 24)
    assert rows["HLP-04"]["hours"] == pytest.approx(nov + 2 * _saturdays(date(2026, 12, 1), date(2026, 12, 12)))


def test_units_fitted_today_have_a_day_s_hours_in_every_window(m):
    fleet = m.create_position("Fleet")["id"]
    for k in range(3):
        u = m.create_position(f"Unit {k}", parent_id=fleet)["id"]
        m.fit(u, new_item={"name": f"Bearing {k}"}, on=TODAY)
    year = _rows(m, fleet, window="12m")
    whole = _rows(m, fleet, window="all")
    for k in range(3):
        # No duty or readings: 24 h a day, from today (one day) in both windows (12m gave 8,760 h).
        assert year[f"Unit {k}"]["hours"] == pytest.approx(24)
        assert whole[f"Unit {k}"]["hours"] == pytest.approx(24)


def test_each_position_counts_from_its_own_first_fitting(m):
    fleet = m.create_position("Fleet")["id"]
    old = m.create_position("Old unit", parent_id=fleet)["id"]
    new = m.create_position("New unit", parent_id=fleet)["id"]
    m.fit(m.create_position("Pump", parent_id=old)["id"], new_item={"name": "Pump 1"}, on="2024-01-01")
    m.fit(m.create_position("Pump", parent_id=new)["id"], new_item={"name": "Pump 2"}, on="2026-01-01")
    rows = _rows(m, fleet, window="all")
    # The window starts at the first fitting anywhere (1 Jan 2024); the new unit's from its own (2026).
    assert rows["Old unit"]["hours"] == pytest.approx(24 * ((date(2026, 12, 12) - date(2024, 1, 1)).days + 1))
    assert rows["New unit"]["hours"] == pytest.approx(24 * ((date(2026, 12, 12) - date(2026, 1, 1)).days + 1))
