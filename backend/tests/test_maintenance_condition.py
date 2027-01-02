"""Reliafy Maintenance: condition monitoring points, alarms that raise work, and
the trend to an alarm."""

from datetime import date, timedelta

import pytest

from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore


def _ago(days: int) -> str:
    return (date.today() - timedelta(days=days)).isoformat()


def test_trend_projects_the_alarm_and_a_breach_raises_one_work_order():
    m = Maintenance(GraphStore(":memory:", PROJECTORS), "user-c")
    pid = m.create_position("Pool pump")["id"]
    with pytest.raises(Invalid):
        m.add_point(pid, "Vibration", unit="mm/s", alarm_above=2, alarm_below=5)
    point = m.add_point(pid, "Vibration", unit="mm/s", alarm_above=7.1)
    for days, v in ((40, 3.0), (30, 3.5), (20, 4.0)):
        m.record_reading(point["id"], v, _ago(days))
    # Three readings: a trend, but no date (Time to the limit asks for 6 as well).
    view = m.point(point["id"])
    assert view["trend_per_day"] == pytest.approx(0.05)
    assert view["projected_alarm"] is None and view["projected_alarm_range"] is None
    for days, v in ((60, 2.0), (50, 2.5), (10, 4.5)):
        m.record_reading(point["id"], v, _ago(days))
    view = m.point(point["id"])
    assert view["status"] == "ok" and view["trend_per_day"] == pytest.approx(0.05)
    when = (date.today() + timedelta(days=42)).isoformat()  # 2.6 more at 0.05 a day
    assert view["projected_alarm"] == when
    # On a straight line the slope is exact: the range is that one day.
    assert view["projected_alarm_range"] == {"early": when, "late": when, "level": 0.8, "readings": 6,
                                             "basis": "straight-line trend"}
    high = m.record_reading(point["id"], 7.4)
    assert high["status"] == "high" and high["alarm_work_order"]
    wo = m.work_order(high["alarm_work_order"]["id"])
    assert wo["type"] == "inspection" and "above the 7.1 alarm limit" in wo["title"]
    again = m.record_reading(point["id"], 7.6)
    assert again["alarm_work_order"]["id"] == wo["id"]  # one at a time
    assert len(m.work_orders("open")) == 1
    m.close_work_order(wo["id"], [{"kind": "repair", "notes": "rebalanced"}])
    assert m.record_reading(point["id"], 7.2)["alarm_work_order"]["id"] != wo["id"]  # a new one now
    assert m.position(pid)["measurements"][0]["name"] == "Vibration"
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def test_readings_past_alarm_list_every_point_at_or_past_a_limit():
    """Home's "Needs attention" list: a condition point whose latest reading is at or past
    a limit, high or low; a point back within its limits, or with no limits, isn't listed."""
    m = Maintenance(GraphStore(":memory:", PROJECTORS), "user-c")
    pid = m.create_position("Pool pump")["id"]
    hot = m.add_point(pid, "Vibration", unit="mm/s", alarm_above=7.1)
    low = m.add_point(pid, "Oil pressure", unit="bar", alarm_below=2.0)
    back = m.add_point(pid, "Temperature", unit="°C", alarm_above=80)
    m.add_point(pid, "Run hours", unit="h")
    m.record_reading(hot["id"], 7.4, _ago(1))
    m.record_reading(low["id"], 2.0, _ago(1))
    m.record_reading(back["id"], 85, _ago(3))
    m.record_reading(back["id"], 70, _ago(1))
    rows = m.readings_past_alarm()
    assert [(r["name"], r["status"], r["reading"], r["limit"]) for r in rows] == [
        ("Oil pressure", "low", 2.0, 2.0), ("Vibration", "high", 7.4, 7.1)]
    assert rows[0]["on"] == {"kind": "position", "id": pid, "name": "Pool pump"}
    assert rows[1]["read_on"] == _ago(1) and rows[1]["unit"] == "mm/s"


def test_the_alarm_date_has_a_10_to_90_range_from_the_trends_uncertainty():
    """Six scattered readings: the slope is known to within its standard error, so the date comes
    with the dates at the slope's 10% and 90% (t with 4 degrees of freedom), checked here against
    scipy's least-squares fit."""
    from scipy.stats import linregress, t

    m = Maintenance(GraphStore(":memory:", PROJECTORS), "user-c2")
    pid = m.create_position("Fan")["id"]
    point = m.add_point(pid, "Vibration", unit="mm/s", alarm_above=2.0)
    rows = ((50, 0.50), (40, 0.62), (30, 0.66), (20, 0.83), (10, 0.85), (0, 1.02))
    for days, v in rows:
        m.record_reading(point["id"], v, _ago(days))
    view = m.point(point["id"])
    fit = linregress([50 - d for d, _ in rows], [v for _, v in rows])
    q = t.ppf(0.9, 4)
    gap = 2.0 - 1.02

    def on(slope):
        return (date.today() + timedelta(days=round(gap / slope))).isoformat()

    assert view["projected_alarm"] == on(fit.slope)
    assert view["projected_alarm_range"]["early"] == on(fit.slope + q * fit.stderr)
    assert view["projected_alarm_range"]["late"] == on(fit.slope - q * fit.stderr)
