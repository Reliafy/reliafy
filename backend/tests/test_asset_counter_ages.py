"""Counters on the asset age every part in it, whether the asset is a place (an aircraft that's a
location, its parts at it) or a position (an aircraft that's the top of its own tree).

The survey aircraft: the airframe's flight hours read 0 on 1 Mar 2024, 1,450 on 2 Jun 2025 and 1,850
today; its landings 0 on 1 Mar 2024, 2,880 on 4 May 2026, 3,040 on 5 Oct 2026 and 3,100 today. Each
part's age is the counter now less its reading the day it was fitted: engine 1 and the avionics (fitted
1 Mar 2024) 1,850 h, engine 2 (2 Jun 2025) 400 h, the gear legs (1 Mar 2024) 3,100 landings, brake 1
(4 May 2026) 220 and brake 2 (5 Oct 2026) 60. Before, an API reader saw only life_data (days in
service: 1,006, 548, 212, 58) and took it for the age.
"""

import mongomock
import pytest

from backend.maintenance import position_models as pm
from backend.maintenance import rbd_tree_plan
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import models as models_service

ORG = "org-asset-counter-ages"
OWNERS = [ORG]
TODAY = "2026-12-01"
D0, DE2, DB1, DB2 = "2024-03-01", "2025-06-02", "2026-05-04", "2026-10-05"
# key, name, fitted on, life unit, expected age
PARTS = [("e1", "Engine 1", D0, "flight hours", 1850), ("e2", "Engine 2", DE2, "flight hours", 400),
         ("av", "Avionics", D0, "hours", 1850), ("g1", "Landing-gear leg 1", D0, "landings", 3100),
         ("g2", "Landing-gear leg 2", D0, "landings", 3100), ("g3", "Landing-gear leg 3", D0, "landings", 3100),
         ("b1", "Brake 1", DB1, "landings", 220), ("b2", "Brake 2", DB2, "landings", 60)]


@pytest.fixture()
def m():
    m = Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")
    m.today = lambda: TODAY
    return m


@pytest.fixture()
def db(monkeypatch):
    from backend import db as db_mod

    d = mongomock.MongoClient()["asset_counter_ages"]
    monkeypatch.setattr(db_mod, "_db", d)
    return d


def _counters(m, **where):
    hours = m.add_point(None, "Airframe flight hours", kind="counter", unit="flight hours", **where) \
        if "location_id" in where else m.add_point(where["position_id"], "Airframe flight hours",
                                                  kind="counter", unit="flight hours")
    for on, v in ((D0, 0), (DE2, 1450), (TODAY, 1850)):
        m.record_reading(hours["id"], v, on=on)
    lands = m.add_point(None, "Landings", kind="counter", unit="landings", **where) \
        if "location_id" in where else m.add_point(where["position_id"], "Landings", kind="counter", unit="landings")
    for on, v in ((D0, 0), (DB1, 2880), (DB2, 3040), (TODAY, 3100)):
        m.record_reading(lands["id"], v, on=on)


def _build(m, db, as_place: bool):
    if as_place:
        top = m.create_location("Survey aircraft VH-RSQ")["id"]
        ids = {k: m.create_position(name, location_id=top)["id"] for k, name, *_ in PARTS}
        _counters(m, location_id=top)
    else:
        top = m.create_position("Survey aircraft VH-RSQ")["id"]
        ids = {k: m.create_position(name, parent_id=top)["id"] for k, name, *_ in PARTS}
        _counters(m, position_id=top)
    for k, _name, on, unit, _ in PARTS:
        m.fit(ids[k], new_item={"name": f"{k} item"}, on=on)
        model = models_service.import_model(db, ORG, f"{k} life", "weibull", unit=unit,
                                            params=[{"name": "alpha", "value": 3000}, {"name": "beta", "value": 1.4}])
        pm.link_saved(m, db, OWNERS, set(), ids[k], "model", model.id)
    return top, ids


@pytest.mark.parametrize("as_place", [True, False], ids=["asset-is-a-place", "asset-is-a-position"])
def test_counters_on_the_asset_age_every_part(m, db, as_place):
    top, ids = _build(m, db, as_place)
    fetch = pm.fetcher(db, OWNERS)
    for k, name, on, unit, want in PARTS:
        # The age every forecast and mission reads.
        assert rbd_tree_plan.block_age(m, m.s.node(m.org, ids[k]), unit)["age"] == pytest.approx(want), name
        # And what get.position gives an API or MCP reader beside life_data.
        (row,) = pm.ages_now(m, fetch, ids[k])
        assert row["age"] == pytest.approx(want) and row["unit"].lower() == unit and row["basis"] == "counter", name
        assert row["counter"]["on"]["id"] == top
        assert row["counter"]["on"]["kind"] == ("location" if as_place else "position")
    # life_data stays the calendar (days in service, for fitting), not the age in use.
    assert m.life_data(ids["b2"])[0]["x"] == 57


def test_no_counter_says_why(m, db):
    pid = m.create_position("Lone pump")["id"]
    m.fit(pid, new_item={"name": "P-1"}, on=D0)
    model = models_service.import_model(db, ORG, "pump life", "weibull", unit="landings",
                                        params=[{"name": "alpha", "value": 300}, {"name": "beta", "value": 3}])
    pm.link_saved(m, db, OWNERS, set(), pid, "model", model.id)
    (row,) = pm.ages_now(m, pm.fetcher(db, OWNERS), pid)
    assert row["age"] is None and "landings" in row["reason"]


def test_a_landings_life_forecast_names_the_asset_counter(m, db):
    from backend.maintenance import position_forecast

    _, ids = _build(m, db, as_place=True)
    fc = position_forecast.position_forecast(m, ids["b2"], ids["b2"], "month", 12, pm.fetcher(db, OWNERS))
    # 60 landings since it was fitted, and the counter's own rate: a landings life goes on dates by both.
    assert fc["not_forecast"] == []
    (row,) = fc["models"]
    assert row["unit"] == "landings" and row["age"] == pytest.approx(60)
    assert "landings from the readings of Landings on Survey aircraft VH-RSQ, about" in row["rests_on"]
    assert "Set a duty" not in row["rests_on"]
