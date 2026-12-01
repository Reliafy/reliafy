"""A mission built from the tree keeps a sub-assembly's own blocks, so its phases can set them.

PS-2: Pumping holds Pump A and Pump B (one of two will do, exponential MTBF 4,000 h); the Controller
is MTBF 20,000 h. Pumping used to be one embedded sub-system block, so a phase couldn't ask for both
pumps (its vote) or say a pump isn't needed. Now its blocks are in the mission's own diagram, wired
as inside. By hand, Summer peak: a fortnight (336 h) needing both pumps, then 1,824 h needing one:
R = exp(-2*336/4000) * (1 - (1 - exp(-1824/4000))^2) * exp(-2160/20000).
"""

import math

import mongomock
import pytest

from backend.maintenance import position_models as pm
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import mission_answers as ma
from backend.services import models as models_service
from backend.services import rbd_missions as rm
from backend.services import rbds as rbds_service

ORG = "org-ps2"
OWNERS = [ORG]


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


@pytest.fixture()
def db(monkeypatch):
    from backend import db as db_mod

    d = mongomock.MongoClient()["ps2"]
    monkeypatch.setattr(db_mod, "_db", d)
    return d


def _exp(db, name, mtbf):
    return models_service.import_model(db, ORG, name, "exponential", unit="Hours",
                                       params=[{"name": "failure_rate", "value": 1 / mtbf}]).id


def _ps2(m, db, frame=False):
    top = m.create_position("PS-2 duplex skid")["id"]
    pumping = m.create_position("Pumping", parent_id=top)["id"]
    a = m.create_position("Pump A", parent_id=pumping)["id"]
    b = m.create_position("Pump B", parent_id=pumping)["id"]
    ctl = m.create_position("Controller", parent_id=top)["id"]
    if frame:
        m.create_position("Base frame", parent_id=top)
    pump = _exp(db, "Pump", 4000)
    pm.link_saved(m, db, OWNERS, set(), a, "model", pump)
    pm.link_saved(m, db, OWNERS, set(), b, "model", pump)
    pm.link_saved(m, db, OWNERS, set(), ctl, "model", _exp(db, "Controller", 20000))
    group = m.create_group("Pumps, either will do", [a, b], k=1)
    return top, group["id"], a, b


def test_the_pump_sets_vote_is_set_by_phase(m, db):
    top, gid, _, _ = _ps2(m, db)
    made = pm.build_mission_rbd(m, db, OWNERS, set(), top, ORG, "Summer peak", tree=True)
    graph = db.rbds.find_one({"_id": made["rbd"]["id"]})["graph"]
    assert not any(n["type"] == "subsystem" for n in graph["nodes"])
    vote = next(n["id"] for n in graph["nodes"] if n["type"] == "knode")
    g, mission = rm.save(graph, rm.LEGACY_ID, phases=[
        {"name": "Peak fortnight", "duration": 336, "votes": {vote: 2}},
        {"name": "Shoulder", "duration": 1824, "votes": {vote: 1}}])
    got = ma.answers(db, OWNERS, g, mission, m=m, position_id=top, today=m.today())
    lam = 1 / 4000
    want = math.exp(-2 * 336 * lam) * (1 - (1 - math.exp(-1824 * lam)) ** 2) * math.exp(-2160 / 20000)
    assert got["chance"]["value"] == pytest.approx(want, rel=1e-6)


def test_a_pump_inside_can_stand_by(m, db):
    """Winter: Pump B on cold standby, a 98% chance it starts when called on. By hand, for constant
    rates: R_pumps = exp(-lam T) (1 + 0.98 lam T), times the controller's exp(-T/20000)."""
    from backend.maintenance import rbd_derive

    top, _, _, b = _ps2(m, db)
    made = pm.build_mission_rbd(m, db, OWNERS, set(), top, ORG, "Winter", tree=True)
    graph = db.rbds.find_one({"_id": made["rbd"]["id"]})["graph"]
    bid = rbd_derive._bid(b)
    g, mission = rm.save(graph, rm.LEGACY_ID, phases=[{"name": "Winter", "duration": 2160, "standby": [bid],
                                                       "start_probability": {bid: 0.98}}])
    got = ma.answers(db, OWNERS, g, mission, m=m, position_id=top, today=m.today())
    lt = 2160 / 4000
    assert got["chance"]["value"] == pytest.approx(math.exp(-lt) * (1 + 0.98 * lt) * math.exp(-2160 / 20000),
                                                   rel=1e-6)


def test_an_old_placeholder_rate_is_never_used(m, db):
    top, _, _, _ = _ps2(m, db, frame=True)
    # An older product RBD that gave the Base frame a made-up MTTF of 1,000 h (0.001 per hour).
    graph = {"unit": "Hours", "nodes": [
        {"id": "in", "type": "input"}, {"id": "out", "type": "output"},
        {"id": "f", "type": "component", "data": {"label": "Base frame", "model": {
            "distribution_id": "exponential", "params": [{"name": "failure_rate", "value": 0.001}], "placeholder": True}}},
        {"id": "c", "type": "component", "data": {"label": "Controller", "model": {
            "distribution_id": "exponential", "params": [{"name": "failure_rate", "value": 1 / 20000}]}}}],
        "edges": [{"source": "in", "target": "f"}, {"source": "f", "target": "c"}, {"source": "c", "target": "out"}]}
    old = rbds_service.save_rbd(db, "PS-2 (old)", graph, ORG)
    link = pm.link_rbd(m, db, OWNERS, set(), top, old.id)
    made = pm.build_mission_rbd(m, db, OWNERS, set(), top, ORG, "Winter", link_id=link["id"])
    saved = db.rbds.find_one({"_id": made["rbd"]["id"]})["graph"]
    frame = next(n for n in saved["nodes"] if n["data"].get("label") == "Base frame")
    assert not frame["data"].get("model")
    assert "Base frame" in made["placeholders"]
    assert any("No made-up life is used" in n for n in made["notes"])
