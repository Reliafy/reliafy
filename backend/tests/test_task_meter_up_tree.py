"""A task by use on a child position counts the hours meter above it, exactly as the item's age
does (its own position's counter, else the nearest above), and says which meter it used.

The booster pump case: BP-2 has no operating plan and its hour meter sits on the pump, not on its
mechanical seal. The meter read 0 h on 2 Jun 2025 and 2,000 h on 1 Dec 2026: 2,000 h in 547 days,
about 3.656 h a day. Before the fix the seal's forecast ignored the pump's meter and assumed 24 h a
day: 1.108 failures over 8,760 h. On the readings it is 0.144 failures over 1,334.6 h.

Independent values (planning's ops-plan-generate.py, checked against a hand renewal equation and a
200,000-run simulation): a Weibull seal life (8,000 h, shape 1.4), 2,000 h old, over 1,334.55 h
gives 0.14404 expected failures; the 1,000 h flush check last done at 2,000 h falls due at 3,000 h,
273.5 days on: 31 Aug 2027.
"""

from datetime import datetime, timezone

import mongomock
import pytest

from backend.maintenance import position_forecast as pf
from backend.maintenance import position_models as pm
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore

TODAY = "2026-12-01"
ORG = "org-meter-up"
SEAL = {"_id": "seal-model", "id": "seal-model", "name": "Booster seal", "kind": "distribution",
        "distribution_id": "weibull", "dataset_id": "", "spec": {"unit": "hours"}, "status": "ready",
        "results": {"distribution_id": "weibull", "distribution": "Weibull", "unit": "hours",
                    "params": [{"name": "alpha", "value": 8000.0}, {"name": "beta", "value": 1.4}]}}


def _clock(monkeypatch):
    from backend.services import time_zones

    monkeypatch.setattr(time_zones, "_now", lambda: datetime.fromisoformat(TODAY).replace(hour=8, tzinfo=timezone.utc))


def _station(monkeypatch, meter_on: str):
    """BP-2 and its seal; the hour meter on the pump (``meter_on`` "pump") or on the seal."""
    _clock(monkeypatch)
    m = Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")
    m.today = lambda: TODAY
    db = mongomock.MongoClient()["meter_up"]
    db.models.insert_one({**SEAL, "owner_id": ORG, "created_at": datetime(2026, 1, 1), "updated_at": datetime(2026, 1, 1)})
    site = m.create_position("Hillside booster station")["id"]
    pump = m.create_position("Booster pump BP-2", parent_id=site)["id"]
    seal = m.create_position("Mechanical seal", parent_id=pump)["id"]
    m.update_position(seal, position_class="Booster seal")
    m.set_class_costs("Booster seal", failure_cost=6500)
    m.fit(seal, new_item={"name": "Seal BP-2"}, on="2025-06-02")
    point = m.add_point(pump if meter_on == "pump" else seal, "BP-2 hours", kind="counter", unit="hours")["id"]
    m.record_reading(point, 0, on="2025-06-02")
    m.record_reading(point, 2000, on=TODAY)
    pm.link_saved(m, db, [ORG], set(), seal, "model", SEAL["id"])
    task = m.create_task(seal, "Seal flush check", 1000, "hours", last_done=TODAY)["id"]
    return m, pm.fetcher(db, [ORG]), pump, seal, task


@pytest.mark.parametrize("meter_on", ["pump", "seal"])
def test_the_seal_counts_the_pumps_meter_like_its_age(monkeypatch, meter_on):
    m, fetch, pump, seal, task = _station(monkeypatch, meter_on)
    out = pf.position_forecast(m, seal, periods=12, fetch=fetch)
    row = out["models"][0]
    assert row["age"] == pytest.approx(2000, abs=1)
    # The readings' rate, not 24 h a day: 0.144 failures, not 1.108.
    assert row["expected_failures"] == pytest.approx(0.14404, abs=2e-3)
    assert out["hours_source"] == "rate"
    assert out["hours_rate_per_day"] == pytest.approx(2000 / 547, rel=1e-3)
    if meter_on == "pump":
        assert "counted on BP-2 hours (on Booster pump BP-2)" in out["hours_basis"]
    else:
        assert "counted on" not in out["hours_basis"]
    # The flush check is dated on the same meter: 3,000 h at about 3.66 h a day.
    view = m._task_view(m.s.node(m.org, task))
    assert view["next_due"] == "2027-08-31"
    tasks = {t["name"]: t for t in out["tasks"]}
    assert tasks["Seal flush check"]["dates"][0] == "2027-08-31"
    assert not out["not_on_dates"]
    limit = view["limits"][0]
    assert limit["counter"]["name"] == "BP-2 hours"
    if meter_on == "pump":
        assert limit["counter"]["on"]["name"] == "Booster pump BP-2"
        assert limit["basis"]["text"].endswith("counted on BP-2 hours (on Booster pump BP-2)")
    else:
        assert "on" not in limit["counter"]


def test_the_measurement_field_shows_the_meter_above(monkeypatch):
    m, _fetch, pump, seal, task = _station(monkeypatch, "pump")
    seen = m.task_measurement(task)
    assert seen["measurement"]["name"] == "BP-2 hours" and seen["measurement"]["relation"] == "above"
    assert seen["fits"] is True
