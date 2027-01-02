"""Home's one request (GET /api/home/summary): each part is exactly what its own
endpoint answers on the same data; a part that fails is named in ``errors`` and the
rest still come back; Maintenance's parts only for those who have it."""

from backend.maintenance import runtime as maintenance_runtime
from dataclasses import replace
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from backend.maintenance.service import PROJECTORS
from backend.maintenance.store import GraphStore

ORG = "user-home"

# Each part and the endpoint Home used to read it from.
ENDPOINTS = {
    "models": "/api/models",
    "alt_models": "/api/alt/models",
    "recurrent_models": "/api/recurrent/models",
    "degradation_models": "/api/degradation/models",
    "joint_models": "/api/joint/models",
    "datasets": "/api/datasets",
    "rbds": "/api/rbds",
    "fleets": "/api/fleet/fleets",
    "strategy_analyses": "/api/strategy/analyses",
    "tracked_fleets": "/api/fleet/tracked",
    "predictions": "/api/predictions",
    "maintainability_predictions": "/api/maintainability/predictions",
    "reports": "/api/reports",
    "changes": "/api/changes",
    "maintenance_overview": "/api/maintenance/overview?tree=false",
}


@pytest.fixture()
def client(monkeypatch):
    import mongomock

    from backend import config
    from backend import db as db_mod
    from backend.auth import get_current_user
    from backend.main import app

    monkeypatch.setattr(db_mod, "_db", mongomock.MongoClient()["home_summary"])
    monkeypatch.setattr(db_mod, "_simulated", True)
    monkeypatch.setattr(maintenance_runtime, "_store", GraphStore(":memory:", PROJECTORS))
    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", True)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {"a@x.com"})
    user = {"uid": ORG, "email": "a@x.com", "name": "A", "email_verified": True}
    app.dependency_overrides[get_current_user] = lambda: user
    tc = TestClient(app)
    tc.user = user
    yield tc
    app.dependency_overrides.pop(get_current_user, None)


def _some_work(client):
    """A dataset of the user's own and some maintenance work, late and due."""
    csv = "x,c\n10,0\n20,0\n30,1\n45,0\n60,0\n"
    r = client.post("/api/datasets", files={"file": ("pumps.csv", csv, "text/csv")}, data={"name": "Pumps"})
    assert r.status_code == 200, r.text
    gate = client.post("/api/maintenance/positions", json={"name": "Gate"}).json()
    today = date.fromisoformat(client.get("/api/maintenance/tree").json()["today"])
    r = client.post("/api/maintenance/work-orders", json={
        "position_id": gate["id"], "title": "Fix the latch", "due": (today - timedelta(days=3)).isoformat()})
    assert r.status_code == 200, r.text


def _same_clock(payload):
    """What changed is "the last 30 days to now": the two reads differ only by when now was."""
    return {k: v for k, v in payload.items() if k not in ("since", "until")}


def test_each_part_is_what_its_own_endpoint_answers(client):
    _some_work(client)
    # Reading some lists notes things for "What changed" (a forecast's figures): read
    # once so both sides see the same data.
    assert client.get("/api/home/summary").status_code == 200
    singles = {name: client.get(url) for name, url in ENDPOINTS.items()}
    singles["rcm_rollup"] = client.get("/api/maintenance/rcm?rollup_only=true")
    r = client.get("/api/home/summary")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["errors"] == {}
    assert out["maintenance"] is True
    # What each part took, for the network panel.
    assert "changes;dur=" in r.headers["server-timing"] and "rcm;dur=" in r.headers["server-timing"]
    for name, res in singles.items():
        assert res.status_code == 200, (name, res.text)
    for name in ENDPOINTS:
        if name == "datasets":
            continue  # Home's brief rows (below)
        assert _same_clock(out["sections"][name]) == _same_clock(singles[name].json()), name
    # The datasets: the Data list's rows, each cut to what Home shows.
    full = singles["datasets"].json()["datasets"]
    brief = out["sections"]["datasets"]["datasets"]
    assert [d["id"] for d in brief] == [d["id"] for d in full]
    for b, f in zip(brief, full):
        assert b == {k: f[k] for k in b}
    assert out["sections"]["rcm_rollup"] == singles["rcm_rollup"].json()["rollup"]
    # Real data, not empty lists compared with empty lists.
    assert any(d["name"] == "Pumps" for d in out["sections"]["datasets"]["datasets"])
    assert out["sections"]["maintenance_overview"]["late"]["work_orders_late"] == 1


def test_new_requests_are_told_to_whoever_can_answer_them(client, monkeypatch):
    """Home said "Nothing needs you right now" to a planner with new requests waiting."""
    from backend.routers import home

    said = lambda: client.get("/api/home/summary").json()["sections"].get("requests")  # noqa: E731
    assert said() == {"new": 0, "urgent": 0, "high": 0}
    ids = []
    for n, priority in enumerate(("urgent", "high", "high", "low")):
        r = client.post("/api/maintenance/requests", json={"key": f"home-request-key-{n}", "words": "Seal weeping", "priority": priority})
        assert r.status_code == 200, r.text
        ids.append(r.json()["id"])
    assert said() == {"new": 4, "urgent": 1, "high": 2}
    # As the menu's number, which goes down as each is answered.
    r = client.post(f"/api/maintenance/requests/{ids[0]}/decline", json={"reason": "Fixed on the day"})
    assert r.status_code == 200, r.text
    assert said() == {"new": 3, "urgent": 0, "high": 2}
    assert client.get("/api/maintenance/requests/count").json() == {"new": 3}
    # Somebody who may only look at everything can't answer one: not told, as in the menu.
    everything = home.access_of
    monkeypatch.setattr(home, "access_of", lambda ctx: replace(everything(ctx), edit=False))
    assert said() is None


def test_a_part_that_fails_is_named_and_the_rest_still_come_back(client, monkeypatch):
    from backend.routers import workspace_changes

    def broken(*a, **k):
        raise RuntimeError("down")

    monkeypatch.setattr(workspace_changes, "changes_payload", broken)
    r = client.get("/api/home/summary")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["errors"] == {"changes": "Couldn't load what changed."}
    assert "changes" not in out["sections"]
    assert {"models", "datasets", "maintenance_overview", "rcm_rollup"} <= set(out["sections"])


def test_without_maintenance_its_parts_are_not_read(client, monkeypatch):
    from backend import config

    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", set())
    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    out = client.get("/api/home/summary").json()
    assert out["maintenance"] is False
    assert "maintenance_overview" not in out["sections"] and "rcm_rollup" not in out["sections"]
    # The asset tree is every account's: what they changed in it, and their open failure reports.
    assert out["sections"]["maintenance_recent"] == [] and out["sections"]["open_reports"] == []
    assert out["errors"] == {}
    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", False)
    off = client.get("/api/home/summary").json()
    assert "maintenance_recent" not in off["sections"] and "open_reports" not in off["sections"]


def test_an_account_with_the_asset_tree_alone_sees_its_assets_and_open_reports(client, monkeypatch):
    """Home said "Nothing saved yet" and "Nothing needs you right now" to an account with an asset, an open
    failure report and two open actions."""
    from backend import config
    from backend.maintenance.service import Maintenance

    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", set())
    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    skid = client.post("/api/maintenance/positions", json={"name": "Dosing skid"}).json()["id"]
    pump = client.post("/api/maintenance/positions", json={"name": "Dosing pump A", "parent_id": skid}).json()["id"]
    r = client.post("/api/maintenance/failure-reports", json={"position_id": pump, "title": "Diaphragm split",
                                                              "occurred_on": "2026-01-05"})
    assert r.status_code == 200, r.text
    report = r.json()["id"]
    m = Maintenance(maintenance_runtime._store, ORG, ORG)
    m.add_corrective_action(report, "Fit a new diaphragm", due="2026-01-20")
    m.add_corrective_action(report, "Change pump B's as well")
    out = client.get("/api/home/summary").json()
    assert out["maintenance"] is False and out["errors"] == {}
    [row] = out["sections"]["open_reports"]
    assert row["name"] == "FR-1 · Diaphragm split" and row["position"] == "Dosing skid › Dosing pump A"
    assert (row["actions"], row["overdue"], row["next_due"]) == (2, 1, "2026-01-20")
    assert f"root={skid}" in row["path"] and f"sel={pump}" in row["path"] and f"report={report}" in row["path"]
    recent = out["sections"]["maintenance_recent"]
    # Each once: the pump's own change is the skid's, the asset it's in.
    assert [(x["kind"], x["name"]) for x in recent] == [("failure_report", "FR-1 · Diaphragm split"),
                                                        ("asset", "Dosing skid")]
    assert recent[1]["path"] == f"/asset-register/explorer?arrange=positions&root={skid}&sel={skid}"
    # A closed report waits for nobody.
    m.set_failure_report_status(report, "rejected", note="Not a failure")
    assert client.get("/api/home/summary").json()["sections"]["open_reports"] == []


def test_a_team_workspace_reads_the_teams_lists(client):
    # Not a member: refused, as every list endpoint refuses it.
    r = client.get("/api/home/summary", headers={"X-Workspace-Id": "team-nobody"})
    assert r.status_code == 403


def test_what_changed_reads_the_rcm_once_and_says_the_same(client, monkeypatch):
    """The summary reads the RCM once for its counts and What changed: the evidence rows
    are the ones /api/changes finds reading the RCM itself."""
    from datetime import datetime, timezone

    from backend import db as db_mod
    from backend.maintenance.service import Maintenance
    from backend.services import workspace_changes as wc

    db = db_mod._db
    old = datetime.now(timezone.utc) - timedelta(days=90)
    weibull = {"kind": "distribution", "distribution_id": "weibull", "distribution": "Weibull",
               "params": [{"name": "alpha", "value": 1000.0}, {"name": "beta", "value": 2.0}], "n": 20,
               "unit": "Hours"}
    wear_out = {**weibull, "randomness": {"verdict": "wear_out", "beta": 3.1, "beta_ci": [2.2, 4.4]}}
    random_ = {**weibull, "randomness": {"verdict": "random", "beta": 1.1, "beta_ci": [0.7, 1.6]}}
    db.models.insert_one({"_id": "seal-model", "id": "seal-model", "name": "Seal", "owner_id": ORG,
                          "created_at": old, "updated_at": old, "results": wear_out})
    m = Maintenance(maintenance_runtime._store, ORG, ORG)
    pid = m.create_position("Pump")["id"]
    ff = m.add_functional_failure(m.add_function(pid, "Pump water")["id"], "No flow")
    mode = m.add_failure_mode(pid, "Seal leak", functional_failure_id=ff["id"])
    m.decide_failure_mode(mode["id"], "operational", {"outcome": "rtf", "rtf_basis": "random",
                                                       "evidence": {"type": "model", "id": "seal-model"}})
    wc.record_refit(db, "seal-model", ORG, random_, wear_out,
                    now=datetime.now(timezone.utc) - timedelta(days=4))

    calls = []
    real = Maintenance.rcm_all
    monkeypatch.setattr(Maintenance, "rcm_all", lambda self, *a, **k: calls.append(1) or real(self, *a, **k))
    out = client.get("/api/home/summary").json()
    assert out["errors"] == {}
    assert len(calls) == 1, "the RCM is read once"
    alone = client.get("/api/changes").json()
    assert [r["mode"] for r in out["sections"]["changes"]["rcm_evidence"]] == ["Seal leak"]
    assert _same_clock(out["sections"]["changes"]) == _same_clock(alone)
    assert out["sections"]["rcm_rollup"] == client.get("/api/maintenance/rcm?rollup_only=true").json()["rollup"]


def test_home_reads_no_dataset_tables(client, monkeypatch):
    """Home lists datasets by name, rows and date: it never reads a table to work out the
    Data list's tags (on a fresh server that read every table, and Home took seconds)."""
    from backend.services import datasets as ds
    from backend.services.data import tables

    _some_work(client)
    ds._TAG_CACHE.clear()
    read = []
    real = tables.load_dataframe
    for module in (tables, ds):  # its home, and the earlier address other modules read it through
        monkeypatch.setattr(module, "load_dataframe", lambda d: read.append(d.id) or real(d))
    out = client.get("/api/home/summary").json()
    assert out["errors"] == {}
    assert any(d["name"] == "Pumps" and d["n_rows"] == 5 for d in out["sections"]["datasets"]["datasets"])
    assert read == []


def test_the_data_list_reads_only_the_tables_it_has_no_tags_for(client, monkeypatch):
    """The Data list leaves the tables in the database and reads, in one query, only those
    whose tags aren't cached; the tags are the same either way."""
    from backend.services import datasets as ds
    from backend.services.data import tables

    _some_work(client)
    ds._TAG_CACHE.clear()
    cold = client.get("/api/datasets").json()["datasets"]
    read = []
    real = tables.load_dataframe
    for module in (tables, ds):  # its home, and the earlier address other modules read it through
        monkeypatch.setattr(module, "load_dataframe", lambda d: read.append(d.id) or real(d))
    warm = client.get("/api/datasets").json()["datasets"]
    assert read == []
    assert warm == cold
    pumps = next(d for d in warm if d["name"] == "Pumps")
    assert pumps["tags"], pumps


def test_home_looks_as_far_ahead_as_the_viewer_chose(client):
    """Home's "due in …" follows the viewer's Horizon choice (horizon_days, at most 366):
    a quarterly task is due within 120 days, not within 30, and the answer says the
    horizon it used."""
    gate = client.post("/api/maintenance/positions", json={"name": "Gate"}).json()
    today = date.fromisoformat(client.get("/api/maintenance/tree").json()["today"])
    client.post(f"/api/maintenance/positions/{gate['id']}/tasks", json={
        "name": "Oil the hinges", "interval": 3, "unit": "months", "start": (today + timedelta(days=60)).isoformat()})
    soon = client.get("/api/home/summary").json()["sections"]["maintenance_overview"]
    assert soon["horizon_days"] == 30 and [t["name"] for t in soon["due"]] == []
    later = client.get("/api/home/summary", params={"horizon_days": 120}).json()["sections"]["maintenance_overview"]
    assert later["horizon_days"] == 120 and [t["name"] for t in later["due"]] == ["Oil the hinges"]
    assert later == client.get("/api/maintenance/overview", params={"tree": "false", "horizon_days": 120}).json()
    assert client.get("/api/home/summary", params={"horizon_days": 5000}).json()[
        "sections"]["maintenance_overview"]["horizon_days"] == 366


def test_recent_holds_the_maintenance_packages_and_tasks_you_changed(client):
    """A planner coming back picks up the package she was working on from Home's Recent:
    the packages and tasks she changed, newest first, each once; operators only (above)."""
    pump = client.post("/api/maintenance/positions", json={"name": "Pump"}).json()["id"]
    r = client.post(f"/api/maintenance/positions/{pump}/tasks", json={"name": "Check oil", "interval": 1,
                                                                      "unit": "weeks"})
    assert r.status_code == 200, r.text
    task = r.json()["id"]
    r = client.post("/api/maintenance/packages", json={"name": "Pump weekly", "position_id": pump, "every": 1,
                                                       "unit": "weeks", "tasks": [task]})
    assert r.status_code == 200, r.text
    pkg = r.json()["id"]
    rows = client.get("/api/home/summary").json()["sections"]["maintenance_recent"]
    assert [(x["kind"], x["name"]) for x in rows] == [("package", "Pump weekly"), ("task", "Check oil")]
    assert rows[0]["path"] == f"/maintenance/packages/{pkg}" and rows[0]["detail"] == "1 task"
    assert f"sel={pump}" in rows[1]["path"] and f"mtask={task}" in rows[1]["path"] and rows[1]["detail"] == "Pump"

    # Someone else's changes aren't yours.
    from backend.maintenance.recent_work import recent_work
    from backend.maintenance.service import Maintenance

    m = Maintenance(maintenance_runtime._store, ORG, "someone-else")
    assert recent_work(m, "someone-else") == []
