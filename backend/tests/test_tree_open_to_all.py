"""The asset tree and failure reports, open to every signed-in account (12 Dec 2026).

An account that isn't allowed the rest of Maintenance (not an operator, not in
MAINTENANCE_EMAILS) can build a tree and file, investigate and close a failure
report, in its own workspace and in a team's, but is still refused work orders,
packages, tasks and the rest. On Free, its own tree holds 5 lines and 5 reports.
"""

import mongomock
import pytest

from backend.maintenance import runtime as maintenance_runtime
from backend.maintenance.service import PROJECTORS
from backend.maintenance.store import GraphStore

UID = "user-plain"
M = "/api/maintenance"


@pytest.fixture()
def api(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", True)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", set())
    monkeypatch.setattr(config, "ADMIN_EMAILS", set())
    test_db = mongomock.MongoClient()["tree_open_api"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    store = GraphStore(":memory:", PROJECTORS)
    monkeypatch.setattr(maintenance_runtime, "_store", store)
    user = {"uid": UID, "email": "plain@example.org", "name": "Pat", "email_verified": True}
    test_db.users.insert_one({"_id": UID, "email": "plain@example.org", "name": "Pat", "email_verified": True})
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        yield {"client": TestClient(app), "db": test_db, "user": user, "app": app, "store": store}
    finally:
        app.dependency_overrides.clear()


def _in_team(api):
    from backend.services.access import AccessCtx, get_access

    api["app"].dependency_overrides[get_access] = lambda: AccessCtx(
        user=api["user"], uid=UID, workspace="t1", write_owner="team:t1", read_owners=[UID, "team:t1"],
        list_owners=["team:t1"])


def _report_loop(client):
    """Build a position, file a report on it, investigate, act, verify and close."""
    pump = client.post(f"{M}/positions", json={"name": "Pump"})
    assert pump.status_code == 200, pump.text
    pid = pump.json()["id"]
    assert client.get(f"{M}/tree").status_code == 200
    filed = client.post(f"{M}/failure-reports", json={"position_id": pid, "title": "Seal leaking",
                                                     "failure_mode": "Seal wear"})
    assert filed.status_code == 200, filed.text
    rid = filed.json()["id"]
    assert client.get(f"{M}/failure-reports", params={"position_id": pid}).json()["total"] == 1
    inv = client.put(f"{M}/failure-reports/{rid}/investigation", json={"root_cause_category": "wear",
                                                                       "root_cause": "Seal face scored"})
    assert inv.status_code == 200, inv.text
    act = client.post(f"{M}/failure-reports/{rid}/actions", json={"what": "Fit a new seal", "work_order_ref": "WO-12"})
    assert act.status_code == 200, act.text
    [action] = act.json()["actions"]
    assert action["work_order"] is None and action["work_order_ref"] == "WO-12"
    # A work order can't be linked or raised: those are the rest of Maintenance's.
    linked = client.patch(f"{M}/failure-reports/{rid}/actions/{action['id']}", json={"work_order_id": "wo-x"})
    assert linked.status_code == 422 and "work_order_ref" in linked.json()["detail"]
    assert client.post(f"{M}/failure-reports/{rid}/actions/{action['id']}/work-order").status_code == 404
    assert client.patch(f"{M}/failure-reports/{rid}/actions/{action['id']}", json={"status": "done"}).status_code == 200
    assert client.put(f"{M}/failure-reports/{rid}/verification", json={"result": "worked"}).status_code == 200
    closed = client.post(f"{M}/failure-reports/{rid}/status", json={"status": "closed", "note": "Done"})
    assert closed.status_code == 200 and closed.json()["status"] == "closed"
    return pid


def _the_rest(pid):
    return (
        ("get", f"{M}/work-orders", None),
        ("post", f"{M}/work-orders", {"position_id": pid, "title": "Fix it"}),
        ("get", f"{M}/packages", None),
        ("post", f"{M}/packages", {"name": "Weekly", "position_id": pid, "every": 1, "unit": "weeks"}),
        ("post", f"{M}/positions/{pid}/tasks", {"name": "Inspect", "every": 1, "unit": "weeks"}),
        ("get", f"{M}/overview", None),
        ("get", f"{M}/rcm", None),
        ("get", f"{M}/parts", None),
        ("post", f"{M}/positions/{pid}/events", {"name": "Storm"}),
    )


def _refused_the_rest(client, pid):
    """Work orders, packages, tasks, strategy and the rest answer 404, as if not there."""
    for method, path, body in _the_rest(pid):
        r = getattr(client, method)(path, **({"json": body} if body is not None else {}))
        assert r.status_code == 404, (method, path, r.status_code)


def test_the_refused_routes_exist_for_maintenance_users(api, monkeypatch):
    from backend import config

    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {"plain@example.org"})
    pid = api["client"].post(f"{M}/positions", json={"name": "Pump"}).json()["id"]
    for method, path, body in _the_rest(pid):
        r = getattr(api["client"], method)(path, **({"json": body} if body is not None else {}))
        assert r.status_code != 404, (method, path, r.status_code)


def test_access_says_tree_but_not_the_rest(api):
    assert api["client"].get(f"{M}/access").json() == {
        "allowed": False, "tree": True, "graph": False, "edit": False, "edit_tree": True, "code": None, "why": None,
        "pro": False, "work_orders": True}


def test_personal_workspace_loop_and_refusals(api):
    pid = _report_loop(api["client"])
    _refused_the_rest(api["client"], pid)


def test_team_workspace_loop_and_refusals(api):
    _in_team(api)
    pid = _report_loop(api["client"])
    _refused_the_rest(api["client"], pid)
    # Written in the team's workspace, not the member's own.
    assert api["store"].nodes("team:t1", "FailureReport") and not api["store"].nodes(UID, "FailureReport")


def test_maintenance_off_hides_the_tree_too(api, monkeypatch):
    from backend import config

    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", False)
    assert api["client"].get(f"{M}/tree").status_code == 404
    assert api["client"].get(f"{M}/failure-reports").status_code == 404


def test_free_caps_on_own_tree_and_reports(api, monkeypatch):
    from backend import config

    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    client = api["client"]
    top = client.post(f"{M}/positions", json={"name": "Plant"}).json()["id"]
    for name in ("Pump", "Motor", "Valve"):
        assert client.post(f"{M}/positions", json={"name": name, "parent_id": top}).status_code == 200
    assert client.post(f"{M}/locations", json={"name": "Site"}).status_code == 200  # the 5th line
    refused = client.post(f"{M}/positions", json={"name": "Sixth", "parent_id": top})
    assert refused.status_code == 402
    assert refused.json()["code"] == "cap" and refused.json()["upgrade"] and "5 lines" in refused.json()["detail"]
    assert client.post(f"{M}/items", json={"name": "Spare"}).status_code == 402
    # Five reports, then the sixth is refused.
    for k in range(5):
        r = client.post(f"{M}/failure-reports", json={"position_id": top, "title": f"Trip {k}"})
        assert r.status_code == 200, r.text
    sixth = client.post(f"{M}/failure-reports", json={"position_id": top, "title": "Trip 5"})
    assert sixth.status_code == 402 and sixth.json()["code"] == "cap"
    # The Billing page counts them.
    usage = client.get("/api/billing").json()
    assert usage["usage"]["tree_lines"] == 5 and usage["usage"]["failure_reports"] == 5
    assert usage["caps"]["tree_lines"] == 5 and usage["caps"]["failure_reports"] == 5


def test_no_caps_in_a_team_or_for_maintenance_users(api, monkeypatch):
    from backend import config

    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    _in_team(api)
    for k in range(7):
        assert api["client"].post(f"{M}/positions", json={"name": f"P{k}"}).status_code == 200
    api["app"].dependency_overrides.pop(__import__("backend.services.access", fromlist=["get_access"]).get_access)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {"plain@example.org"})
    for k in range(7):
        assert api["client"].post(f"{M}/positions", json={"name": f"Q{k}"}).status_code == 200
