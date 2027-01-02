"""The app's routes and the MCP actions give the same numbers for the same diagram.

Both call one function per job in ``backend/services/rbd_requests.py``; these
check the answers, not only that the action exists (the name check is in
``test_api_tools.py``). One representative action per family: what to improve,
interval optimisation, the simulation quote, and availability with repairs."""

import mongomock
import pytest
from fastapi.testclient import TestClient

from backend.tests.test_mcp import A, _call, _ok
from backend.tests.test_rbd_intervals import _plant
from backend.tests.test_rbd_sensitivity import _priced


@pytest.fixture()
def both(monkeypatch):
    """(app client, MCP token, db), the same user on both."""
    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app
    from backend.services import tokens

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    test_db = mongomock.MongoClient()["reliafy_parity"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    test_db.users.insert_one({"_id": A, "email": "a@example.org", "name": "A"})
    token = tokens.create_token(test_db, A, "mcp")["token"]
    app.dependency_overrides[get_current_user] = lambda: {"uid": A, "email": "a@example.org", "name": "A",
                                                           "email_verified": True}
    try:
        yield TestClient(app), token, test_db
    finally:
        app.dependency_overrides.clear()


def _saved(db, name, graph):
    from backend.services import rbds as rbds_service

    return rbds_service.save_rbd(db, name, graph, A)


def test_what_to_improve_ranks_the_same_levers_by_the_same_effects(both):
    client, token, db = both
    rbd = _saved(db, "Pump and valve", _priced())
    app = client.post("/api/rbds/sensitivity", json={"graph": rbd.graph, "rbd_id": rbd.id})
    assert app.status_code == 200, app.text
    app = app.json()
    mcp = _ok(_call(token, "analyse", {"action": "rbd_sensitivity", "rbd_id": rbd.id, "limit": 50}))
    assert mcp["availability"] == pytest.approx(app["availability"], rel=1e-12)
    assert mcp["cost_rate"] == pytest.approx(app["cost_rate"], rel=1e-12)
    assert [r["id"] for r in mcp["levers"]] == [r["id"] for r in app["levers"]]
    for got, want in zip(mcp["levers"], app["levers"]):
        assert got["derivative"] == pytest.approx(want["derivative"], rel=1e-12)
        assert got["availability_points"] == pytest.approx(100 * want["effect"]["availability"], rel=1e-9)


def test_interval_optimisation_chooses_the_same_plan(both):
    client, token, db = both
    rbd = _saved(db, "Plant", _plant())
    app = client.post("/api/rbds/intervals", json={"graph": rbd.graph, "rbd_id": rbd.id, "schedule": "replacement"})
    assert app.status_code == 200, app.text
    app = app.json()
    mcp = _ok(_call(token, "analyse", {"action": "rbd_optimise_intervals", "rbd_id": rbd.id,
                                       "schedule": "replacement"}))
    assert mcp["plan"]["cost_rate"] == pytest.approx(app["plan"]["cost_rate"], rel=1e-12)
    assert mcp["plan"]["availability"] == pytest.approx(app["plan"]["availability"], rel=1e-12)
    assert mcp["basis"] == app["basis"]


def test_the_simulation_quote_is_the_same(both):
    client, token, db = both
    rbd = _saved(db, "Pump and valve", _priced())
    app = client.post("/api/rbds/quote", json={"graph": rbd.graph}).json()
    mcp = _ok(_call(token, "analyse", {"action": "rbd_quote_simulation", "rbd_id": rbd.id}))
    assert mcp["replications"] == app["replications"]
    assert mcp["window"] == pytest.approx(app["window"])
    assert mcp["median_s"] == pytest.approx(app["median_s"], abs=0.01)  # MCP rounds to 0.01 s


def test_availability_with_repairs_is_the_same(both):
    client, token, db = both
    rbd = _saved(db, "Pump and valve", _priced())
    app = client.post("/api/rbds/repair-availability", json={"graph": rbd.graph, "rbd_id": rbd.id})
    assert app.status_code == 200, app.text
    app = app.json()
    mcp = _ok(_call(token, "analyse", {"action": "rbd", "rbd_id": rbd.id, "with_repairs": True}))
    for key in ("inherent", "achieved", "repairs", "drivers", "status", "period", "unit"):
        assert mcp.get(key) == app.get(key), key
