"""The Cost forecast counts a shutdown's cost each shut (planning #1185, PLN-J13): the filter-gallery
shut on 3 May 2027 costs 77,275 besides its tasks' labour, charged once that shut in May (was left
out: May read only the tasks' cost)."""

from datetime import datetime, timezone

import pytest

from backend.maintenance import forecast_lines as fl
from backend.tests.test_maintenance_forecast_engine import _m

TODAY = "2026-12-12"


@pytest.fixture
def m(monkeypatch):
    from backend.services import time_zones

    monkeypatch.setattr(time_zones, "_now", lambda: datetime(2026, 12, 12, 8, tzinfo=timezone.utc))
    m = _m("org-shut-cost")
    m.today = lambda: TODAY
    return m


def _gallery(m, shut_cost):
    gallery = m.create_position("Filter gallery")["id"]
    tasks = []
    for name in ("F-301", "F-302", "F-303"):
        f = m.create_position(name, parent_id=gallery)["id"]
        t = m.create_task(f, "Reline the filter", 12, "months", last_done="2026-05-04")["id"]
        m.set_task_cost(t, 2090)
        tasks.append(t)
    pkg = m.create_package("Annual filter shut", position_id=gallery, every=12, unit="months",
                           anchor="2027-05-03", tasks=tasks)
    m.set_package_shutdown(pkg["id"], {"duration_hours": 120, **({"cost": shut_cost} if shut_cost else {})})
    return gallery


def test_a_shutdown_s_cost_is_counted_once_each_shut(m):
    gallery = _gallery(m, 77275)
    out = fl.node_forecast(m, None, "position", gallery, gallery, 12)
    may = next(r for r in out["rows"] if r["start"].startswith("2027-05"))
    # Three relines at 2,090 = 6,270, plus the shut's 77,275 once (not once per filter): 83,545.
    assert may["tasks"] == 3
    assert may["planned_cost"] == pytest.approx(6270 + 77275)
    assert may["visits_cost"] == pytest.approx(77275)
    assert out["totals"]["planned_cost"] == pytest.approx(83545)
    assert "a shutdown's cost each shut" in out["cost_basis"]["planned"]


def test_a_shutdown_with_no_cost_adds_nothing(m):
    gallery = _gallery(m, None)
    out = fl.node_forecast(m, None, "position", gallery, gallery, 12)
    assert out["totals"]["planned_cost"] == pytest.approx(6270)
