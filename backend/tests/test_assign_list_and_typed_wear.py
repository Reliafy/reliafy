"""Setting up a product or an asset's models from its positions:

* the Assign list says where each saved model is used, the position's own tree first
  (``position_models.model_uses``), so a shared workspace's models aren't one "Yours" heap;
* a condition-and-life model (saved with the non-repairable ones) is assigned like any other;
* a wear process typed in from its parameters (a gamma process: shape per hour, rate per mm,
  a 12 mm limit) is saved over REST, the twin of MCP ``change.model_save``, and attached."""

from backend.maintenance import runtime as maintenance_runtime
import mongomock
import pytest

from backend.maintenance import position_models as pm
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.tests.test_degradation_wear_process import client  # noqa: F401 - a fixture

ORG = "org-assign"
OWNERS = [ORG, "__samples__"]
JOINT = "sample-joint-feed-pumps"


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


@pytest.fixture()
def db():
    from backend.services import samples

    d = mongomock.MongoClient()["assign_list"]
    samples.seed_samples(d)
    return d


def test_the_assign_list_knows_where_each_model_is_used_this_tree_first(m, db):
    drone = m.create_position("Drone X")["id"]
    motor1 = m.create_position("Motor 1", parent_id=drone)["id"]
    motor2 = m.create_position("Motor 2", parent_id=drone)["id"]
    truck = m.create_position("Haul truck 7")["id"]
    gearbox = m.create_position("Gearbox", parent_id=truck)["id"]
    # A condition-and-life model links as a saved model, like any other.
    pm.link_saved(m, db, OWNERS, set(), gearbox, "model", JOINT, None)
    pm.link_saved(m, db, OWNERS, set(), motor1, "model", JOINT, None)
    gone = pm.link_saved(m, db, OWNERS, set(), motor2, "model", JOINT, None)
    m.unlink_position_model(gone["id"])

    out = pm.model_uses(m, motor2)
    assert out["top"] == {"id": drone, "name": "Drone X"}
    # Motor 1 (this tree) first, then the truck's gearbox; the unlinked one is gone.
    assert [(u["position_name"], u["top_name"], u["here"]) for u in out["uses"]] == [
        ("Motor 1", "Drone X", True), ("Gearbox", "Haul truck 7", False)]
    assert {(u["model_type"], u["model_id"]) for u in out["uses"]} == {("model", JOINT)}


def test_a_typed_gamma_wear_process_saves_and_attaches_to_a_position(client, monkeypatch):  # noqa: F811
    from backend import config

    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", True)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {"wp@x.org"})
    monkeypatch.setattr(config, "AUTH_DISABLED", True)  # an operator: Maintenance is operators-only
    monkeypatch.setattr(maintenance_runtime, "_store", GraphStore(":memory:", PROJECTORS))
    body = {"name": "Liner wear", "process": "gamma", "params": {"alpha": 0.05, "beta": 2.0}, "threshold": 12,
            "unit": "hours", "measurement_unit": "mm", "notes": "Supplier's figure: DS-12"}
    r = client.post("/api/degradation/models/from-params", json=body)
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["process"] == "gamma" and got["threshold"] == 12 and got["measurement_unit"] == "mm"
    assert got["spec"]["params_only"] and got["spec"]["notes"] == "Supplier's figure: DS-12"
    # The mean wear is alpha / beta = 0.025 mm an hour, so a new liner reaches 12 mm at about 480 hours.
    assert got["results"]["process"] == "gamma"
    # Bad numbers and a missing limit are refused in words.
    assert client.post("/api/degradation/models/from-params", json={**body, "params": {"alpha": -1, "beta": 2}}).status_code == 422
    missing = client.post("/api/degradation/models/from-params", json={**body, "threshold": None})
    assert missing.status_code == 422 and "wear limit" in missing.json()["detail"]

    pos = client.post("/api/maintenance/positions", json={"name": "Liner"})
    assert pos.status_code == 200, pos.text
    pid = pos.json()["id"]
    link = client.post(f"/api/maintenance/positions/{pid}/models",
                       json={"model_id": got["id"], "model_type": "degradation_model"})
    assert link.status_code == 200, link.text
    uses = client.get(f"/api/maintenance/positions/{pid}/model-uses").json()
    assert uses["top"]["id"] == pid
    assert uses["uses"] == [{"model_type": "degradation_model", "model_id": got["id"], "position_id": pid,
                             "position_name": "Liner", "top_id": pid, "top_name": "Liner", "here": True}]
