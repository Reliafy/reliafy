"""An RBD built from the product structure follows a position's model in use when it is built again
(SYS-J14, SYS-J16): a sub-assembly's own diagram built before is brought up to date in place, and
Rebuild refreshes a block whose position now uses another model. A model set on a block by hand
stays."""

import math

import mongomock
import pytest

from backend.maintenance import position_models as pm
from backend.maintenance import rbd_derive
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import rbds as rbds_service

ORG = "org-refresh"
OWNERS = [ORG, "__samples__"]
WEIBULL = "sample-model-bearings-weibull"
LOGNORMAL = "sample-model-bearings-lognormal"


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


@pytest.fixture()
def db():
    from backend.services import samples

    d = mongomock.MongoClient()["rbd_refresh"]
    samples.seed_samples(d)
    return d


def _params(db, model_id):
    doc = db.models.find_one({"_id": model_id})
    return {p["name"]: p["value"] for p in doc["results"]["params"]}


def _hand_r(db, model_id, t):
    """The saved fit's reliability at t, from its parameters alone (closed forms)."""
    p = _params(db, model_id)
    if "alpha" in p:
        return math.exp(-((t / p["alpha"]) ** p["beta"]))
    return 0.5 * math.erfc((math.log(t) - p["mu"]) / (p["sigma"] * math.sqrt(2.0)))


def _r_at(db, rbd_id, t):
    graph = db.rbds.find_one({"_id": rbd_id})["graph"]
    res = rbds_service.analyze_graph(db, graph, OWNERS, evaluate_at=t)
    return res["importance"]["reliability"]


def _blocks(db, rbd_id):
    return {(n.get("data") or {}).get("label"): n for n in db.rbds.find_one({"_id": rbd_id})["graph"]["nodes"]
            if n.get("type") in ("component", "subsystem")}


def test_a_product_rbd_made_again_takes_a_sub_assemblys_new_model_in_use(m, db):
    # Product › Drive (a sub-assembly, no model of its own) › Bearing, on the Weibull fit.
    product = m.create_position("Conveyor")["id"]
    drive = m.create_position("Drive", parent_id=product)["id"]
    bearing = m.create_position("Bearing", parent_id=drive)["id"]
    m.create_position("Belt", parent_id=product)
    first = pm.link_saved(m, db, OWNERS, set(), bearing, "model", WEIBULL)
    belt = next(c["id"] for c in m.children(product) if c["name"] == "Belt") if hasattr(m, "children") else None
    made = rbd_derive.save(m, db, product, owners=OWNERS)
    sub_id = _blocks(db, made["rbd_id"])["Drive"]["data"]["rbd"]["id"]
    assert _blocks(db, sub_id)["Bearing"]["data"]["model"]["modelId"] == WEIBULL

    # The bearing's model in use becomes the lognormal fit.
    second = pm.link_saved(m, db, OWNERS, set(), bearing, "model", LOGNORMAL)
    m.use_position_model(bearing, second["id"])
    assert first["id"] != second["id"]

    # Rebuild (and Make a new copy) used to hand back Drive's diagram as it was, still on the Weibull.
    again = rbd_derive.save(m, db, product, owners=OWNERS, existing="rebuild")
    assert _blocks(db, again["rbd_id"])["Drive"]["data"]["rbd"]["id"] == sub_id  # the same diagram, in place
    assert _blocks(db, sub_id)["Bearing"]["data"]["model"]["modelId"] == LOGNORMAL
    # Drive's reliability at 1,000 h is now the lognormal fit's (hand: its closed form), not the Weibull's.
    t = 1000.0
    assert _r_at(db, sub_id, t) == pytest.approx(_hand_r(db, LOGNORMAL, t), abs=1e-9)
    assert abs(_hand_r(db, LOGNORMAL, t) - _hand_r(db, WEIBULL, t)) > 1e-4
    del belt


def test_rebuild_refreshes_a_block_whose_position_model_changed_and_keeps_hand_set_ones(m, db):
    plant = m.create_position("Pump station")["id"]
    a = m.create_position("Pump A", parent_id=plant)["id"]
    b = m.create_position("Pump B", parent_id=plant)["id"]
    pm.link_saved(m, db, OWNERS, set(), a, "model", WEIBULL)
    pm.link_saved(m, db, OWNERS, set(), b, "model", WEIBULL)
    link = pm.build_rbd(m, db, OWNERS, set(), plant)
    rbd_id = link["model_id"]
    # Pump B's block is set by hand to a model that isn't one of its position's.
    doc = db.rbds.find_one({"_id": rbd_id})
    for n in doc["graph"]["nodes"]:
        if (n.get("data") or {}).get("label") == "Pump B":
            n["data"]["model"] = {"source": "params", "distribution_id": "exponential",
                                  "params": [{"name": "failure_rate", "value": 1e-4}]}
    db.rbds.update_one({"_id": rbd_id}, {"$set": {"graph": doc["graph"]}})
    # Both positions now use the lognormal fit.
    for pid in (a, b):
        row = pm.link_saved(m, db, OWNERS, set(), pid, "model", LOGNORMAL)
        m.use_position_model(pid, row["id"])
    again = pm.build_rbd(m, db, OWNERS, set(), plant, replace_link_id=link["id"])
    blocks = _blocks(db, rbd_id)
    assert blocks["Pump A"]["data"]["model"]["modelId"] == LOGNORMAL
    assert blocks["Pump B"]["data"]["model"]["distribution_id"] == "exponential"  # set by hand: kept
    assert any("Brought up to date" in n and "Pump A" in n and "Pump B" not in n for n in again["notes"])
