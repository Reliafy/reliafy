"""An overdue task counts one job at the start of the window (planning #1183, MNE-J06): the CV-04 head
pulley bearing, every 540 days, last done 25 Nov 2021 (due 19 May 2023), is done once on 12 Dec 2026 in
the 12-month Cost forecast (the next, 5 Jun 2028, is past the window): 1 job, $1,400."""

from datetime import datetime, timezone
import mongomock
import pytest
from backend.maintenance import forecast_lines as fl
from backend.maintenance import position_models as pm
from backend.tests.test_maintenance_forecast_engine import _m
from backend.tests.test_ops_plan_forecasts import ORG

def test_an_overdue_replacement_counts_one_job_at_the_start(monkeypatch):
    from backend.services import time_zones
    monkeypatch.setattr(time_zones, "_now", lambda: datetime(2026,12,12,8,tzinfo=timezone.utc))
    m = _m(ORG); m.today = lambda: "2026-12-12"
    db = mongomock.MongoClient()["x"]; fetch = pm.fetcher(db, [ORG])
    db.models.insert_one({"_id": "brg", "id": "brg", "name": "brg", "kind": "distribution", "distribution_id": "weibull",
                          "dataset_id": "ds", "spec": {"unit": "days"}, "status": "ready", "owner_id": ORG,
                          "created_at": datetime(2026, 1, 1), "updated_at": datetime(2026, 1, 1),
                          "results": {"distribution_id": "weibull", "unit": "days",
                                      "params": [{"name": "alpha", "value": 1680}, {"name": "beta", "value": 1.72}]}})
    site = m.create_position("Site")["id"]
    cv = m.create_position("CV-04", parent_id=site)["id"]
    hb = m.create_position("CV-04-HB", parent_id=cv)["id"]
    m.fit(hb, new_item={"name":"x"}, on="2021-11-25")
    mode = m.add_failure_mode(hb, "Bearing wear")["id"]
    m.set_mode_costs(mode, failure_cost=7500)
    m.decide_failure_mode(mode, "operational", {"outcome": "fixed_interval", "task": "Replace the head pulley bearing", "interval": 540, "interval_unit": "days"})
    pm.link_saved(m, db, [ORG], set(), hb, "model", "brg", [mode])
    t = next(t for t in m._tasks_on(hb))
    m.set_task_cost(t["id"], 1400)
    m.set_last_done(t["id"], "2021-11-25")
    assert m._task_view(m._get(t["id"], "Task"))["next_due"] == "2023-05-19"
    for whole in (site, hb):
        out = fl.node_forecast(m, fetch, "position", whole, site, 12)
        task = next(x for x in out["tasks"] if x["id"] == t["id"])
        assert task["count"] == 1 and task["dates"] == ["2026-12-12"] and task["overdue"] is True
        line = next(x for x in out["lines"]["lines"] if x.get("task_id") == t["id"])
        assert line["times"]["expected"] == pytest.approx(1.0)
        assert line["cost"]["expected"] == pytest.approx(1400)
        assert out["totals"]["tasks"] == 1
