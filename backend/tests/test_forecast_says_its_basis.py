"""A position's forecast says what its number rests on.

Drill fleet: Rig 1's hydraulic pump (Weibull, 7,000 h, shape 1.6) fitted 16 Sep 2026, the rig's hour
meter reading 0 h then and 1,800 h on 1 Dec 2026 (76 days: 23.684 h a day) and no duty set. Its
12-month failures rest on that rate (8,645 h, not 24 h a day), so the answer says so. Rig 2 has the
same pump position with nothing fitted, no task and no duty: not enough to forecast, never "0 tasks".
"""

import mongomock
import pytest

from backend.maintenance import position_forecast as pf
from backend.maintenance import position_models as pm
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import models as models_service

ORG = "org-forecast-basis"
OWNERS = [ORG]


@pytest.fixture()
def m():
    got = Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")
    got.as_of = "2026-12-01"
    return got


@pytest.fixture()
def db(monkeypatch):
    from backend import db as db_mod

    d = mongomock.MongoClient()["forecast_basis"]
    monkeypatch.setattr(db_mod, "_db", d)
    return d


def _fleet(m, db):
    fleet = m.create_position("Drill fleet")["id"]
    life = models_service.import_model(db, ORG, "Pump life", "weibull", unit="Hours",
                                       params=[{"name": "alpha", "value": 7000}, {"name": "beta", "value": 1.6}]).id
    rigs = {}
    for name in ("Rig 1", "Rig 2"):
        rig = m.create_position(name, parent_id=fleet)["id"]
        pump = m.create_position("Hydraulic pump", parent_id=rig)["id"]
        pm.link_saved(m, db, OWNERS, set(), pump, "model", life)
        rigs[name] = (rig, pump)
    rig, pump = rigs["Rig 1"]
    m.fit(pump, new_item={"name": "HP-R1-02"}, on="2026-09-16")
    meter = m.add_point(rig, "Rig 1 hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 0, at="2026-09-16T00:00")
    m.record_reading(meter, 1800, at="2026-12-01T00:00")
    return fleet, rigs


def test_failures_on_an_inferred_rate_say_so(m, db):
    fleet, rigs = _fleet(m, db)
    got = pf.position_forecast(m, rigs["Rig 1"][0], root=fleet, fetch=pm.fetcher(db, OWNERS, set()))
    assert got["hours_source"] == "rate" and got["hours_rate_per_day"] == pytest.approx(1800 / 76, abs=0.01)
    assert got["totals"]["hours"] == pytest.approx(1800 / 76 * 365, abs=1)
    assert "failures expected" in got["answer"]
    assert "at about 23.7 h a day, worked out from its hour-meter readings: no duty set" in got["answer"]
    # The model's own note names the readings' rate, never a duty plan it doesn't have.
    notes = " ".join(n for r in got["models"] for n in r["notes"])
    assert "duty plan" not in notes and "Operating time: from its running-hours readings" in notes


def test_nothing_to_forecast_from_is_said(m, db):
    fleet, rigs = _fleet(m, db)
    got = pf.position_forecast(m, rigs["Rig 2"][0], root=fleet, fetch=pm.fetcher(db, OWNERS, set()))
    assert got["totals"]["failures"] is None and got["totals"]["tasks"] == 0
    assert got["answer"] == ("To 30 Nov 2027: not enough to forecast: nothing here has a task, or an item fitted "
                             "with a life model.")
