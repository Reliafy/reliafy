"""Planned outages and shutdowns in next due and the forecasts (planning #1181; PLN-J03, PLN-J09).

High-lift pump HLP-02 runs all the time and is away for overhaul from 1 Dec 2026, back 1 Mar 2027.
Its seal-flush check is every 2,000 h or 6 months, last done 23 Nov 2026; its seal leak check every
11 days, last done 23 Nov. Today is 12 Dec 2026.

* Next due by hours resumes after the return: 192 h ran from 23 Nov to 1 Dec; the other 1,808 h at
  24 h a day from 1 Mar take 75.3 days, to 15 May 2027 (before the 6-month limit, 23 May). Was 1 Mar.
* The 12-month forecast doesn't count the leak check while the pump is out: done on its return, 1 Mar,
  then every 11 days to 11 Dec 2027, 26 times (was 34, as for a running pump).
* A planned shutdown takes its hours off the duty: a 36 h shut from 14 Dec on a pump running all the
  time leaves 480 - 36 = 444 h from 12 to 31 Dec (was 480).
"""

from datetime import date, datetime, timedelta, timezone

import pytest

from backend.maintenance import forecast_lines as fl
from backend.tests.test_maintenance_forecast_engine import _m

TODAY = "2026-12-12"


@pytest.fixture
def m(monkeypatch):
    from backend.services import time_zones

    monkeypatch.setattr(time_zones, "_now", lambda: datetime(2026, 12, 12, 8, tzinfo=timezone.utc))
    m = _m("org-outages")
    m.today = lambda: TODAY
    return m


def _pump(m, out=True):
    pump = m.create_position("HLP-02")["id"]
    m.set_operating_plan(pump, {"background": {"kind": "continuous"}}, from_="2026-11-01")
    hours = m.add_point(pump, "Run hours", kind="counter", unit="hours")["id"]
    m.record_reading(hours, 61000, on="2026-11-01")
    m.record_reading(hours, 61528, on="2026-11-23")
    flush = m.create_task(pump, "Check seal flush", 2000, "hours", also_interval=6, also_unit="months",
                          last_done="2026-11-23", point_id=hours)["id"]
    leak = m.create_task(pump, "Seal leak check", 11, "days", last_done="2026-11-23")["id"]
    if out:
        m.take_out_of_service(pump, "Overhaul", until="2027-03-01", start="2026-12-01")
    return pump, flush, leak


def _row(m, root, task_id):
    return next(t for t in m.task_table(within=root)["tasks"] if t["id"] == task_id)


def test_next_due_by_hours_resumes_after_the_return(m):
    pump, flush, leak = _pump(m)
    nxt = _row(m, pump, flush)["next"]
    # 61,528 + 2,000 = 63,528 h: 192 h to 1 Dec, then 1,808 h from 1 Mar = 75.33 days -> 15 May.
    assert nxt["at_reading"] == 63528
    assert nxt["on"] == (date(2027, 3, 1) + timedelta(days=1808 / 24)).isoformat() == "2027-05-15"
    # The calendar check is due while it's out: it waits for the return.
    assert _row(m, pump, leak)["next"]["on"] == "2027-03-01"


def _count_every(first: date, every: int, last: date) -> int:
    n, d = 0, first
    while d <= last:
        n, d = n + 1, d + timedelta(days=every)
    return n


def test_the_forecast_holds_calendar_tasks_while_the_position_is_out(m):
    pump, _flush, leak = _pump(m)
    out = fl.node_forecast(m, None, "position", pump, pump, 12)
    task = next(t for t in out["tasks"] if t["id"] == leak)
    end = date.fromisoformat(out["end"])
    assert task["dates"][0] == "2027-03-01" and task["overdue"] is False
    assert task["count"] == _count_every(date(2027, 3, 1), 11, end) == 26
    assert not any("2026-12-12" <= d < "2027-03-01" for d in task["dates"])


def test_a_running_pump_counts_every_time(m):
    pump, _flush, leak = _pump(m, out=False)
    out = fl.node_forecast(m, None, "position", pump, pump, 12)
    task = next(t for t in out["tasks"] if t["id"] == leak)
    # Overdue (due 4 Dec): done today, then every 11 days to the end of the window.
    assert task["count"] == _count_every(date(2026, 12, 12), 11, date.fromisoformat(out["end"])) == 34


def test_a_planned_shutdown_takes_its_hours_off_the_duty(m):
    pump = m.create_position("HLP-01")["id"]
    m.set_operating_plan(pump, {"background": {"kind": "continuous"}}, from_="2026-11-01")
    hours = m.add_point(pump, "Run hours", kind="counter", unit="hours")["id"]
    m.record_reading(hours, 1000, on=TODAY)
    task = m.create_task(pump, "Inspect the impeller", 1, "years", last_done="2026-01-01")["id"]
    pkg = m.create_package("High-lift shutdown", position_id=pump, every=12, unit="months", anchor="2026-12-14",
                           tasks=[task])
    m.set_package_shutdown(pkg["id"], {"duration_hours": 36})
    out = fl.node_forecast(m, None, "position", pump, pump, 12, start="2026-12-12")
    dec = out["rows"][0]
    # 12 to 31 Dec is 20 days, 480 h, less the 36 h shut from 14 Dec: 444 h (was 480).
    assert dec["start"] == "2026-12-12" and dec["hours"] == pytest.approx(480 - 36)
