"""Public share links: creation rules, unauthenticated reads, sanitization."""

import matplotlib

matplotlib.use("Agg")

import io
from datetime import datetime, timezone

import mongomock
import numpy as np
import pandas as pd
import pytest

A = "user-a"
B = "user-b"

USERS = {
    A: {"uid": A, "email": "a@x.com", "name": "Alice", "email_verified": True},
    B: {"uid": B, "email": "b@x.com", "name": "B", "email_verified": True},
}


@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    test_db = mongomock.MongoClient()["reliafy_test"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)

    tc = TestClient(app)

    def act_as(uid):
        if uid is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = lambda: USERS[uid]
            email = USERS[uid]["email"]
            test_db.users.update_one(
                {"_id": uid},
                {"$set": {"email": email, "email_lc": email, "email_verified": True, "name": USERS[uid]["name"]}},
                upsert=True,
            )

    tc.act_as = act_as
    tc.db = test_db
    try:
        yield tc
    finally:
        app.dependency_overrides.clear()


def _save_model(client, name="Pump bearings"):
    rng = np.random.default_rng(7)
    df = pd.DataFrame({"hours": rng.weibull(2.0, 40) * 1000})
    csv = io.BytesIO(df.to_csv(index=False).encode())
    r = client.post(
        "/api/models",
        data={"name": name, "distribution": "weibull", "x": "hours", "unit": "hours"},
        files={"file": ("data.csv", csv, "text/csv")},
    )
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_owner_creates_link_and_public_read_works(client):
    client.act_as(A)
    model_id = _save_model(client)
    r = client.post("/api/public-links", json={"collection": "models", "artifact_id": model_id})
    assert r.status_code == 200
    token = r.json()["token"]
    assert len(token) >= 20 and r.json()["path"] == f"/p/{token}"

    # An artifact can carry several links: creating again makes a new one.
    again = client.post("/api/public-links", json={"collection": "models", "artifact_id": model_id})
    assert again.json()["token"] != token
    assert again.json()["protected"] is False and again.json()["expires_at"] is None

    # Unauthenticated fetch works and carries the results.
    client.act_as(None)
    pub = client.get(f"/api/public/{token}")
    assert pub.status_code == 200
    data = pub.json()
    assert data["collection"] == "models"
    assert data["shared_by"] == "Alice"
    assert data["artifact"]["name"] == "Pump bearings"
    assert data["artifact"]["results"]["distribution"].lower().startswith("weibull")
    assert data["expires_at"] is None


def test_the_public_page_says_when_its_link_expires(client):
    """CMA-J07: the share page didn't say when the link stops opening; its payload now carries the expiry."""
    client.act_as(A)
    model_id = _save_model(client)
    made = client.post("/api/public-links", json={"collection": "models", "artifact_id": model_id,
                                                  "expires_in_days": 7}).json()
    client.act_as(None)
    data = client.get(f"/api/public/{made['token']}").json()
    assert made["expires_at"] and data["expires_at"][:10] == str(made["expires_at"])[:10]


def _shared(client, collection, model_id):
    """The artifact on a new public link's page, read signed out; signed in again after."""
    client.act_as(A)
    token = client.post("/api/public-links", json={"collection": collection, "artifact_id": model_id}).json()["token"]
    client.act_as(None)
    page = client.get(f"/api/public/{token}")
    assert page.status_code == 200, page.text
    client.act_as(A)
    return page.json()["artifact"]


def _backdate(client, collection, model_id, day=3):
    """As if the model had been saved on a November day, with every date it keeps."""
    then = datetime(2026, 11, day, 9, 0, tzinfo=timezone.utc)
    client.db[collection].update_one({"_id": model_id}, {"$set": {
        "created_at": then, "updated_at": then, "figures_changed_at": then}})


def test_a_shared_model_says_when_its_figures_last_changed(client):
    """A link shows the model as it is now: a refit moves the date its page gives, a rename doesn't."""
    client.act_as(A)
    model_id = _save_model(client)
    first = _shared(client, "models", model_id)
    assert first["figures_changed_at"] and first["figures_changed_at"][:16] == first["created_at"][:16]
    _backdate(client, "models", model_id)

    client.act_as(A)
    assert client.patch(f"/api/models/{model_id}", json={"name": "Pump bearings, site A"}).status_code == 200
    renamed = _shared(client, "models", model_id)
    assert renamed["name"] == "Pump bearings, site A" and renamed["updated_at"][:10] != "2026-11-03"
    assert renamed["figures_changed_at"][:10] == "2026-11-03"

    refit = client.put(f"/api/models/{model_id}/fit", json={"distribution": "exponential", "mapping": {"x": "hours"}})
    assert refit.status_code == 200, refit.text
    assert _shared(client, "models", model_id)["figures_changed_at"][:10] != "2026-11-03"


def test_a_change_of_parameters_moves_the_figures_date(client):
    client.act_as(A)
    body = {"name": "Seal life", "distribution": "weibull", "unit": "hours",
            "params": [{"name": "alpha", "value": 1000}, {"name": "beta", "value": 2}]}
    model_id = client.post("/api/models/from-params", json=body).json()["id"]
    _backdate(client, "models", model_id)
    edit = {k: v for k, v in body.items() if k != "name"}
    edit["params"] = [{"name": "alpha", "value": 1200}, {"name": "beta", "value": 2}]
    assert client.put(f"/api/models/{model_id}/params", json=edit).status_code == 200
    changed = client.db.models.find_one({"_id": model_id})
    assert _shared(client, "models", model_id)["figures_changed_at"][:10] != "2026-11-03"
    # One edited before the date was kept: its last version's own date.
    client.db.models.update_one({"_id": model_id}, {"$unset": {"figures_changed_at": ""}})
    assert _shared(client, "models", model_id)["figures_changed_at"] == changed["spec"]["edited_at"]


def test_a_model_saved_before_the_date_was_kept_gives_its_last_logged_refit_or_none(client):
    client.act_as(A)
    model_id = _save_model(client)
    client.db.models.update_one({"_id": model_id}, {"$unset": {"figures_changed_at": ""}})
    page = _shared(client, "models", model_id)
    assert page["figures_changed_at"] is None and page["created_at"]  # the page says when it was saved
    for day in (5, 9, 7):
        client.db.model_refits.insert_one({"_id": f"r{day}", "model_id": model_id, "owner_id": A,
                                           "at": datetime(2026, 11, day, tzinfo=timezone.utc)})
    assert _shared(client, "models", model_id)["figures_changed_at"][:10] == "2026-11-09"


def test_repairable_and_degradation_models_carry_the_date_too(client):
    client.act_as(A)
    rep = client.post("/api/recurrent/from-params", data={"name": "Compressor", "model": "crow_amsaa", "alpha": 100,
                                                          "beta": 0.8, "horizon": 500, "unit": "hours"})
    assert rep.status_code == 200, rep.text
    rows = "unit,h,wear\n" + "\n".join(f"{u},{h},{h * (0.01 + 0.001 * i)}" for i, u in enumerate("abcd")
                                       for h in (100, 200, 300, 400))
    deg = client.post("/api/degradation/models", data={"name": "Liner wear", "i": "unit", "x": "h", "y": "wear",
                                                       "threshold": 8, "path_model": "linear", "unit": "hours"},
                      files={"file": ("wear.csv", io.BytesIO(rows.encode()), "text/csv")})
    assert deg.status_code == 200, deg.text
    for collection, url, model_id in (("recurrent_models", "/api/recurrent/models", rep.json()["id"]),
                                      ("degradation_models", "/api/degradation/models", deg.json()["id"])):
        assert _shared(client, collection, model_id)["figures_changed_at"]
        _backdate(client, collection, model_id)
        assert client.patch(f"{url}/{model_id}", json={"name": "Renamed"}).status_code == 200
        page = _shared(client, collection, model_id)
        assert page["name"] == "Renamed" and page["figures_changed_at"][:10] == "2026-11-03"
        client.db[collection].update_one({"_id": model_id}, {"$unset": {"figures_changed_at": ""}})
        page = _shared(client, collection, model_id)
        assert page["figures_changed_at"] is None and page["created_at"][:10] == "2026-11-03"


def test_public_payload_has_no_identities(client):
    client.act_as(A)
    model_id = _save_model(client)
    token = client.post(
        "/api/public-links", json={"collection": "models", "artifact_id": model_id}
    ).json()["token"]
    client.act_as(None)
    body = client.get(f"/api/public/{token}").text
    assert "owner_id" not in body and "updated_by" not in body
    assert A not in body and "a@x.com" not in body


def test_only_owner_can_create_or_revoke(client):
    client.act_as(A)
    model_id = _save_model(client)
    token = client.post(
        "/api/public-links", json={"collection": "models", "artifact_id": model_id}
    ).json()["token"]

    client.act_as(B)
    r = client.post("/api/public-links", json={"collection": "models", "artifact_id": model_id})
    assert r.status_code == 404
    assert client.delete(f"/api/public-links/{token}").status_code == 404

    client.act_as(A)
    assert client.delete(f"/api/public-links/{token}").status_code == 200
    client.act_as(None)
    assert client.get(f"/api/public/{token}").status_code == 404


def test_unknown_token_and_unsupported_collection(client):
    client.act_as(None)
    assert client.get("/api/public/not-a-real-token").status_code == 404
    client.act_as(A)
    model_id = _save_model(client)
    r = client.post("/api/public-links", json={"collection": "alt_models", "artifact_id": model_id})
    assert r.status_code == 400


def test_link_dies_with_artifact(client):
    client.act_as(A)
    model_id = _save_model(client)
    token = client.post(
        "/api/public-links", json={"collection": "models", "artifact_id": model_id}
    ).json()["token"]
    client.delete(f"/api/models/{model_id}")
    client.act_as(None)
    assert client.get(f"/api/public/{token}").status_code == 404


def test_public_endpoints_require_no_auth_but_management_does(client):
    client.act_as(None)
    assert client.post(
        "/api/public-links", json={"collection": "models", "artifact_id": "x"}
    ).status_code == 401


def test_sample_artifacts_rejected(client):
    from backend.services import samples as samples_service

    client.act_as(A)
    samples_service.seed_samples(client.db)
    sample = client.db.models.find_one({})
    r = client.post(
        "/api/public-links", json={"collection": "models", "artifact_id": sample["_id"]}
    )
    assert r.status_code == 400
    assert "Samples" in r.json()["detail"]


def test_recurrent_model_public_link(client):
    """#89: a recurrent-event model gets a public page like the other model
    types: the same payload as in the app, without identities."""
    from backend.tests.test_recurrent import _events_csv

    client.act_as(A)
    r = client.post("/api/recurrent/models", data={
        "name": "Compressor fleet", "i": "system", "x": "time", "t": "obs_end",
        "model": "crow_amsaa", "unit": "hours",
    }, files={"file": ("events.csv", _events_csv(), "text/csv")})
    assert r.status_code == 200, r.text
    rm_id = r.json()["id"]
    r = client.post("/api/public-links", json={"collection": "recurrent_models", "artifact_id": rm_id})
    assert r.status_code == 200, r.text
    token = r.json()["token"]

    # Only the owner may link it.
    client.act_as(B)
    assert client.post(
        "/api/public-links", json={"collection": "recurrent_models", "artifact_id": rm_id}
    ).status_code == 404

    client.act_as(None)
    pub = client.get(f"/api/public/{token}")
    assert pub.status_code == 200, pub.text
    data = pub.json()
    assert data["collection"] == "recurrent_models" and data["shared_by"] == "Alice"
    a = data["artifact"]
    assert a["name"] == "Compressor fleet" and a["kind"] == "recurrent"
    assert a["results"]["model"]["id"] == "crow_amsaa" and a["results"]["mcf"]["observed"]
    assert "owner_id" not in pub.text and "read_only" not in a and A not in pub.text

    # The link dies with the model.
    client.act_as(A)
    client.delete(f"/api/recurrent/models/{rm_id}")
    client.act_as(None)
    assert client.get(f"/api/public/{token}").status_code == 404


def test_the_design_and_targets_settings_stay_off_the_shared_page():
    """Prices and targets typed on a diagram's own tabs are kept with it, not shown with its link."""
    from backend.services.rbds import public_graph

    graph = {"nodes": [], "edges": [], "unit": "Hours",
             "tab_settings": {"design": {"blocks": {"c1": {"cost": "6000"}}}, "targets": {"t": "500"}}}
    assert public_graph(graph) == {"nodes": [], "edges": [], "unit": "Hours"}
    assert "tab_settings" in graph  # the saved diagram is untouched


def test_a_shared_forecast_holds_what_its_page_shows(client):
    """A forecast's prices stay with it, on its own link and in a report's; read in the app they're there."""
    client.act_as(A)
    mid = _save_model(client)
    r = client.post("/api/fleet/fleets", json={"name": "Pumps", "model_id": mid})
    fid = r.json()["id"]
    settings = {"periods": 12, "period_label": "months", "default_rate": 40, "mode": "renewals", "strategy": "age",
                "replace_at": 900, "failure_cost": 7777, "planned_cost": 3333}
    r = client.put(f"/api/fleet/fleets/{fid}/items", json={"items": [{"name": "P1", "age": 100}, {"name": "P2", "age": 500}],
                                               "settings": settings})
    assert r.status_code == 200, r.text
    mine = client.get(f"/api/fleet/fleets/{fid}").json()
    assert mine["forecast"]["strategy"]["total"]["cost"]["expected"] > 0
    report = client.post("/api/reports", json={"title": "Budget", "sections": [{"collection": "fleets", "artifact_id": fid}]})
    assert report.status_code == 200, report.text
    links = [client.post("/api/public-links", json={"collection": c, "artifact_id": i}).json()["token"]
             for c, i in (("fleets", fid), ("reports", report.json()["id"]))]
    client.act_as(None)
    alone, inside = (client.get(f"/api/public/{t}") for t in links)
    for page in (alone, inside):
        assert page.status_code == 200, page.text
        assert "cost" not in page.text and "7777" not in page.text and "3333" not in page.text
    shown = alone.json()["artifact"]["forecast"]
    assert shown["expected"] == pytest.approx(mine["forecast"]["expected"])
    assert shown["strategy"]["total"]["failures"] == mine["forecast"]["strategy"]["total"]["failures"]
    assert inside.json()["artifact"]["sections"][0]["artifact"]["forecast"]["expected"] == shown["expected"]


def test_how_a_chance_was_typed_does_not_make_a_saved_result_out_of_date():
    from backend.services.rbds import canonical_analysis_graph

    def graph(**extra):
        model = {"kind": "per_demand", "source": "params", "reliability": 0.9, **extra}
        return {"nodes": [{"id": "a", "type": "component", "data": {"label": "A", "model": model}}], "edges": []}

    assert canonical_analysis_graph(graph(typed_as="fails")) == canonical_analysis_graph(graph())
    assert canonical_analysis_graph({**graph(), "tab_settings": {"targets": {"t": "5"}}}) == canonical_analysis_graph(graph())
