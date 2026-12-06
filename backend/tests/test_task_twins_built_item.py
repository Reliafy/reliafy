"""PLN-HND-01: the "Apply to <position>" offer after a design task's interval changes names the built item.

Priya's skid: product HX-20 with a Plate heat exchanger, its task Clean the plates every 6 months; skid
HX-0451 built from it (the task copied). The designer changes the design's task to 4 months; the offer
read "Apply to Plate heat exchanger", which is also the design's own position's name, so she couldn't
tell whether it changed the design or her skid. Each twin now carries the built item it's on."""

import mongomock
import pytest

from backend.maintenance import built_missions
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore

ORG = "org-twins-built"


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


@pytest.fixture()
def db(monkeypatch):
    from backend import db as db_mod

    d = mongomock.MongoClient()["twins_built"]
    monkeypatch.setattr(db_mod, "_db", d)
    return d


def test_a_design_tasks_twin_on_a_built_item_names_the_item(m, db):
    top = m.create_product("HX-20 heat-exchanger skid", part_number="HX-20")["id"]
    phe = m.create_position("Plate heat exchanger", parent_id=top)["id"]
    task = m.create_task(phe, "Clean the plates", 6, "months")["id"]
    built_missions.build_item(m, db, [ORG], set(), top, "HX-0451", dry_run=False, on="2026-03-01")
    m.update_task(task, interval=4, unit="months")
    out = m.task_twins(task)
    assert len(out["twins"]) == 1
    twin = out["twins"][0]
    assert twin["position"]["name"] == "Plate heat exchanger" and twin["interval"] == 6
    assert twin["built"]["serial"] == "HX-0451"


def test_twins_on_plain_positions_name_no_item(m, db):
    top = m.create_position("Pump station")["id"]
    a = m.create_position("Pump A", parent_id=top)["id"]
    b = m.create_position("Pump B", parent_id=top)["id"]
    task = m.create_task(a, "Replace the seal", 12000, "hours")["id"]
    m.create_task(b, "Replace the seal", 12000, "hours")
    twin = m.task_twins(task)["twins"][0]
    assert "built" not in twin
