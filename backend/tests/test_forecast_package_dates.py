"""Forecasts agree with the plan (planning #1182; PLN-J10, MGR-J07).

* A task in a work package is done on the package's visits, from the next visit it's due on, as its
  Next due says: a seal change every 12 months, last done 23 Nov 2026, in a yearly shutdown package
  whose next visit is 12 Dec 2026 is done on 12 Dec 2026 (the Cost forecast put it on 23 Nov 2027).
* A task named "Replace …" on a failure mode with no RCM decision is counted as its planned
  replacement, the same as one the RCM decision schedules (it was left out: 18.6 failures in 5 years
  for about 2.1 in the reviewed case).
"""

from datetime import datetime, timezone

import mongomock
import pytest

from backend.maintenance import forecast_lines as fl
from backend.maintenance import position_models as pm
from backend.tests.test_maintenance_forecast_engine import _m

ORG = "org-ops-plans"
TODAY = "2026-12-01"


@pytest.fixture
def setting(monkeypatch):
    from backend.services import time_zones

    monkeypatch.setattr(time_zones, "_now", lambda: datetime(2026, 12, 1, 8, tzinfo=timezone.utc))
    m = _m(ORG)
    m.today = lambda: TODAY
    db = mongomock.MongoClient()["pkg_dates"]
    db.models.insert_one({"_id": "seal", "id": "seal", "name": "Seal life", "kind": "distribution",
                          "distribution_id": "weibull", "dataset_id": "ds", "spec": {"unit": "days"},
                          "status": "ready", "owner_id": ORG, "created_at": datetime(2026, 1, 1),
                          "updated_at": datetime(2026, 1, 1),
                          "results": {"distribution_id": "weibull", "unit": "days",
                                      "params": [{"name": "alpha", "value": 483.9}, {"name": "beta", "value": 2.275}]}})
    return m, db, pm.fetcher(db, [ORG])


def _seal(m, db, name="Mechanical seal", fitted="2026-06-01"):
    pump = m.create_position("HLP-01")["id"]
    seal = m.create_position(name, parent_id=pump)["id"]
    m.fit(seal, new_item={"name": "Seal SN1"}, on=fitted)
    mode = m.add_failure_mode(seal, "Seal faces worn")["id"]
    m.set_mode_costs(mode, failure_cost=9500)
    pm.link_saved(m, db, [ORG], set(), seal, "model", "seal", [mode])
    return pump, seal, mode


def test_a_task_in_a_package_is_done_on_the_package_s_visit(setting):
    m, db, fetch = setting
    pump, seal, _mode = _seal(m, db)
    task = m.create_task(seal, "Change the seal", 12, "months", last_done="2026-11-23")["id"]
    m.create_package("High-lift shutdown", position_id=pump, every=12, unit="months", anchor="2026-12-12",
                     tasks=[task])
    view = m._task_view(m._get(task, "Task"))
    assert view["next_due"] == "2026-12-12"
    out = fl.node_forecast(m, fetch, "position", pump, pump, 12)
    row = next(t for t in out["tasks"] if t["id"] == task)
    assert row["dates"] == ["2026-12-12"]  # was ["2027-11-23"]


def _failures(m, fetch, pump, months=60):
    return fl.node_forecast(m, fetch, "position", pump, pump, months)["totals"]["failures"]


def test_a_replace_task_with_no_rcm_decision_counts_as_the_decision_s_would(setting):
    m, db, fetch = setting
    pump, seal, mode = _seal(m, db)
    bare = _failures(m, fetch, pump)
    m.create_task(seal, "Replace mechanical seal", 182, "days", last_done="2026-06-01", failure_mode_id=mode)
    by_name = _failures(m, fetch, pump)
    lines = fl.node_forecast(m, fetch, "position", pump, pump, 60)["models"]
    assert any("taken as a replacement from its name" in c["effect"] for r in lines for c in r.get("tasks_counted") or [])
    # The same seal on a second pump whose RCM decision schedules the replacement (outcome fixed interval).
    m2 = _m(ORG)
    m2.today = lambda: TODAY
    pump2, seal2, mode2 = _seal(m2, db)
    m2.decide_failure_mode(mode2, "operational", {"outcome": "fixed_interval", "task": "Replace mechanical seal",
                                                  "interval": 182, "interval_unit": "days"})
    task2 = next(t for t in m2._tasks_on(seal2))
    m2.set_last_done(task2["id"], "2026-06-01")
    decided = _failures(m2, fetch, pump2)
    assert by_name == pytest.approx(decided)
    # Replacing at 182 days against a 484-day characteristic life cuts the failures well below the
    # run-to-failure count.
    assert by_name < 0.4 * bare
