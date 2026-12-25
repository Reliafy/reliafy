"""Reports (#30): composing saved items into one public share page, and
drafting its notes with the assistant (#41).

Access: a report is its owner's alone (others get 404 for every route); it
can hold only the owner's items and the samples; it is published with an
ordinary public link, so revoke, expiry and passphrase behave as for any
share; each section is checked again when the page is opened.
"""

import matplotlib

matplotlib.use("Agg")

import copy
import io
import json
import math

import mongomock
import numpy as np
import pandas as pd
import pytest

A, B = "user-a", "user-b"
USERS = {
    A: {"uid": A, "email": "a@x.com", "name": "Alice", "email_verified": True},
    B: {"uid": B, "email": "b@x.com", "name": "Bob", "email_verified": True},
}

# Every kind a report can hold, with the sample copied for the owner.
SAMPLES = {
    "models": "sample-model-bearings-weibull",
    "recurrent_models": "sample-rec-compressors",
    "degradation_models": "sample-deg-brake-wear",
    "rbds": "sample-rbd-pump-station",
    "strategy_analyses": "sample-strategy-bearing-replacement",
    "fleets": "sample-fleet-trucks",
    "datasets": "sample-ds-bearings",
}
# Kinds a report holds that have no link of their own (yet), with their sample (None: no
# shared sample of that kind since the survey quadcopter's were withdrawn, Nov 2026).
REPORT_ONLY = {
    "alt_models": "sample-alt-fluid",
    "fault_trees": None,
    "reliability_predictions": None,
    "maintainability_predictions": None,
}


@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app
    from backend.services import samples

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    test_db = mongomock.MongoClient()["reliafy_test"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    samples.seed_samples(test_db)

    tc = TestClient(app)

    def act_as(uid):
        if uid is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = lambda: USERS[uid]
            test_db.users.update_one({"_id": uid}, {"$set": {"email": USERS[uid]["email"],
                                                             "name": USERS[uid]["name"]}}, upsert=True)

    tc.act_as = act_as
    tc.db = test_db
    try:
        yield tc
    finally:
        app.dependency_overrides.clear()


def _own_copy(db, collection, sample_id, owner=A, name=None):
    """A copy of a sample as ``owner``'s own item (references stay on the samples)."""
    doc = copy.deepcopy(db[collection].find_one({"_id": sample_id}))
    doc["_id"] = f"{owner}-{collection}"
    doc["owner_id"] = owner
    doc["name"] = name or doc["name"].replace(" (sample)", "")
    db[collection].insert_one(doc)
    return doc["_id"]


def _fit_model(client, name="Pump bearings"):
    rng = np.random.default_rng(7)
    csv = io.BytesIO(pd.DataFrame({"hours": rng.weibull(2.0, 40) * 1000}).to_csv(index=False).encode())
    r = client.post("/api/models", data={"name": name, "distribution": "weibull", "x": "hours", "unit": "hours"},
                    files={"file": ("data.csv", csv, "text/csv")})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _report(client, sections, **extra):
    body = {"title": "Pump reliability review", "author": "Alice, Acme Mining",
            "introduction": "Quarterly review.", "sections": sections, **extra}
    return client.post("/api/reports", json=body)


def _link(client, report_id, **extra):
    r = client.post("/api/public-links", json={"collection": "reports", "artifact_id": report_id, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def _view(client, token, unlock=None):
    client.act_as(None)
    headers = {"X-Share-Unlock": unlock} if unlock else {}
    return client.get(f"/api/public/{token}", headers=headers)


def _strings(value):
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


# ---- composing ------------------------------------------------------------------

def test_owner_composes_saves_and_edits_a_report(client):
    client.act_as(A)
    model_id = _fit_model(client)
    r = _report(client, [{"collection": "models", "artifact_id": model_id, "note": "The main finding."},
                         {"collection": "strategy_analyses", "artifact_id": SAMPLES["strategy_analyses"]}])
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["title"] == "Pump reliability review" and rep["author"] == "Alice, Acme Mining"
    assert [s["name"] for s in rep["sections"]] == ["Pump bearings", "Bearing preventive replacement"]
    assert rep["sections"][0]["note"] == "The main finding." and rep["sections"][0]["kind"] == "Non-repairable model"

    # Saving publishes nothing.
    assert client.db.public_links.count_documents({}) == 0

    r = client.put(f"/api/reports/{rep['id']}", json={
        "title": "Renamed", "sections": [{"collection": "models", "artifact_id": model_id}]})
    assert r.status_code == 200 and r.json()["title"] == "Renamed" and len(r.json()["sections"]) == 1
    (row,) = client.get("/api/reports").json()["reports"]
    assert row["id"] == rep["id"] and row["updated_by"] == rep["updated_by"] == "Alice"  # who saved it last
    assert client.get(f"/api/reports/{rep['id']}/view").json()["updated_by"] == "Alice"


def test_composer_validates_its_input(client):
    client.act_as(A)
    model_id = _fit_model(client)
    sec = {"collection": "models", "artifact_id": model_id}
    assert _report(client, []).status_code == 400
    assert _report(client, [sec], title="  ").status_code == 400
    assert _report(client, [sec, sec]).status_code == 400  # each item once
    assert _report(client, [{"collection": "users", "artifact_id": A}]).status_code == 400
    assert _report(client, [{"collection": "reports", "artifact_id": "x"}]).status_code == 400
    assert _report(client, [sec] * 13).status_code == 400
    assert _report(client, [{**sec, "note": "x" * 3001}]).status_code == 400


def test_items_picker_lists_own_items_first_then_samples(client):
    client.act_as(A)
    model_id = _fit_model(client)
    client.act_as(B)
    _fit_model(client, "Bob's model")
    client.act_as(A)
    client.db.users.update_one({"_id": A}, {"$set": {"hidden_samples": [SAMPLES["fleets"]]}})
    items = client.get("/api/reports/items").json()["items"]
    own = [i for i in items if not i["is_sample"]]
    # The dataset saved with the fit is named after its file without the extension (#834).
    assert {(i["collection"], i["name"]) for i in own} == {("models", "Pump bearings"), ("datasets", "data")}
    assert model_id in {i["artifact_id"] for i in own}
    assert items[:len(own)] == own  # own items first, then the samples
    assert "Bob's model" not in {i["name"] for i in items}
    assert SAMPLES["fleets"] not in {i["artifact_id"] for i in items}  # hidden
    # Every kind's samples, but the fleets' one sample, which is hidden.
    assert {i["collection"] for i in items} == (set(SAMPLES) | {c for c, sid in REPORT_ONLY.items() if sid}) - {"fleets"}
    # Each item says what it is and when it was saved, so two with one name can be told apart.
    mine = next(i for i in own if i["artifact_id"] == model_id)
    assert mine["kind"] == "Non-repairable model" and mine["created_at"] and mine["updated_at"]
    rec = next(i for i in items if i["collection"] == "recurrent_models")
    assert rec["kind"] == "Repairable model"


def test_a_condition_and_life_model_is_called_one(client):
    """It's kept with the life models, and the picker and the report say which it is."""
    client.act_as(A)
    life = _fit_model(client)
    doc = copy.deepcopy(client.db.models.find_one({"_id": life}))
    client.db.models.insert_one({**doc, "_id": "alice-joint", "name": "Gearboxes", "kind": "joint"})
    kinds = {i["artifact_id"]: i["kind"] for i in client.get("/api/reports/items").json()["items"]}
    assert kinds["alice-joint"] == "Condition and life model" and kinds[life] == "Non-repairable model"
    rep = _report(client, [{"collection": "models", "artifact_id": i} for i in ("alice-joint", life)]).json()
    assert [(s["kind"], s["name"]) for s in rep["sections"]] == [
        ("Condition and life model", "Gearboxes"), ("Non-repairable model", "Pump bearings")]
    page = _view(client, _link(client, rep["id"])["token"]).json()["artifact"]
    assert [s["kind"] for s in page["sections"]] == ["Condition and life model", "Non-repairable model"]


# ---- access ---------------------------------------------------------------------

def test_a_report_is_its_owner_s_alone(client):
    client.act_as(A)
    model_id = _fit_model(client)
    rep = _report(client, [{"collection": "models", "artifact_id": model_id}]).json()

    client.act_as(B)
    assert client.get(f"/api/reports/{rep['id']}").status_code == 404
    assert client.put(f"/api/reports/{rep['id']}", json={
        "title": "x", "sections": [{"collection": "models", "artifact_id": model_id}]}).status_code in (404, 400)
    assert client.delete(f"/api/reports/{rep['id']}").status_code == 404
    assert client.get("/api/reports").json()["reports"] == []
    r = client.post("/api/public-links", json={"collection": "reports", "artifact_id": rep["id"]})
    assert r.status_code == 404
    # Nor can B put A's model in a report of B's own.
    assert _report(client, [{"collection": "models", "artifact_id": model_id}]).status_code == 404

    client.act_as(A)
    assert client.get(f"/api/reports/{rep['id']}").json()["title"] == "Pump reliability review"


def test_team_items_cant_go_in_a_personal_report(client):
    client.act_as(A)
    _own_copy(client.db, "models", SAMPLES["models"], owner="team:t1")
    r = _report(client, [{"collection": "models", "artifact_id": "team:t1-models"}])
    assert r.status_code == 400 and "team's workspace" in r.json()["detail"]


def test_public_report_page_and_revoked_link(client):
    client.act_as(A)
    model_id = _fit_model(client)
    rep = _report(client, [{"collection": "models", "artifact_id": model_id, "note": "Fitted to 40 failures."},
                           {"collection": "strategy_analyses", "artifact_id": SAMPLES["strategy_analyses"]}]).json()
    link = _link(client, rep["id"])
    assert link["path"] == f"/p/{link['token']}" and link["collection"] == "reports"

    r = _view(client, link["token"])
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["collection"] == "reports" and data["shared_by"] == "Alice"
    page = data["artifact"]
    assert page["name"] == "Pump reliability review" and page["author"] == "Alice, Acme Mining"
    assert page["introduction"] == "Quarterly review." and page["date"]
    first, second = page["sections"]
    assert first["note"] == "Fitted to 40 failures." and first["artifact"]["results"]["distribution"] == "Weibull"
    assert second["artifact"]["kind"] == "optimal_replacement"
    assert "owner_id" not in set(_strings(page)) and "updated_by" not in page

    # The owner revokes it: gone at once.
    client.act_as(A)
    assert client.delete(f"/api/public-links/{link['token']}").status_code == 200
    assert _view(client, link["token"]).status_code == 404


def test_passphrase_protected_report(client):
    client.act_as(A)
    model_id = _fit_model(client)
    rep = _report(client, [{"collection": "models", "artifact_id": model_id}]).json()
    link = _link(client, rep["id"], generate_password=True)
    assert link["protected"] and link["passphrase"]

    r = _view(client, link["token"])
    assert r.status_code == 401 and r.json() == {"password_required": True}  # nothing about the report
    assert client.post(f"/api/public/{link['token']}/unlock", json={"password": "wrong-guess"}).status_code == 401
    unlock = client.post(f"/api/public/{link['token']}/unlock", json={"password": link["passphrase"]})
    assert unlock.status_code == 200
    r = _view(client, link["token"], unlock.json()["unlock_token"])
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert r.json()["artifact"]["name"] == "Pump reliability review"


def test_sections_are_checked_again_when_the_page_opens(client):
    """A deleted item, or one that left the owner, shows as unavailable —
    never someone else's data — and the rest of the report still renders."""
    client.act_as(A)
    m1, m2, m3 = (_fit_model(client, n) for n in ("Kept", "Deleted", "Moved"))
    rep = _report(client, [{"collection": "models", "artifact_id": m} for m in (m1, m2, m3)]).json()
    link = _link(client, rep["id"])
    client.db.models.delete_one({"_id": m2})
    client.db.models.update_one({"_id": m3}, {"$set": {"owner_id": B}})

    sections = _view(client, link["token"]).json()["artifact"]["sections"]
    assert sections[0]["artifact"]["name"] == "Kept" and sections[0]["unavailable"] is None
    for s in sections[1:]:
        assert s["artifact"] is None and s["name"] is None
        assert s["unavailable"] == "This item is no longer available."


def test_deleting_a_report_ends_its_links(client):
    client.act_as(A)
    rep = _report(client, [{"collection": "models", "artifact_id": _fit_model(client)}]).json()
    link = _link(client, rep["id"])
    assert client.delete(f"/api/reports/{rep['id']}").status_code == 200
    assert client.db.public_links.count_documents({"artifact_id": rep["id"]}) == 0
    assert _view(client, link["token"]).status_code == 404


# ---- rendering every item type ------------------------------------------------------

def test_every_item_kind_renders_in_a_report(client):
    """Each section carries exactly the payload the item's own share page
    gets: compared field by field with a single-item link to the same item."""
    from backend.services import reports

    assert set(SAMPLES) | set(REPORT_ONLY) == set(reports.ITEM_KINDS)
    client.act_as(A)
    ids = {coll: _own_copy(client.db, coll, sid) for coll, sid in SAMPLES.items()}
    rep = _report(client, [{"collection": c, "artifact_id": i} for c, i in ids.items()]).json()
    page = _view(client, _link(client, rep["id"])["token"]).json()["artifact"]

    assert [s["collection"] for s in page["sections"]] == list(SAMPLES)
    by_coll = {s["collection"]: s for s in page["sections"]}
    for coll, item_id in ids.items():
        section = by_coll[coll]
        assert section["unavailable"] is None and section["artifact"], coll
        client.act_as(A)
        single = client.post("/api/public-links", json={"collection": coll, "artifact_id": item_id}).json()
        alone = _view(client, single["token"]).json()["artifact"]
        assert json.dumps(section["artifact"], sort_keys=True) == json.dumps(alone, sort_keys=True), coll

    # What each kind's page needs is there.
    assert by_coll["models"]["artifact"]["results"]["params"]
    assert by_coll["rbds"]["artifact"]["analysis"]["mttf"] > 0
    assert by_coll["fleets"]["artifact"]["forecast"]["status"] == "ok"
    assert by_coll["strategy_analyses"]["artifact"]["results"]["optimal_time"] > 0
    assert by_coll["recurrent_models"]["artifact"]["results"]["mtbf"] > 0
    assert by_coll["degradation_models"]["artifact"]["results"]["threshold"] == 8.0
    # Every row, as on the dataset's own share page, not the 8-row preview.
    ds = by_coll["datasets"]["artifact"]
    assert len(ds["preview"]) == ds["n_rows"] > 8


def test_report_only_kinds_render_in_a_report(client):
    """Accelerated life models, fault trees and predictions go in a report
    (no link of their own yet): each section carries what its view needs, a
    fault tree with its analysis worked out now, and no identities."""
    from backend.services import public_links

    assert not set(REPORT_ONLY) & public_links.PUBLIC_COLLECTIONS
    client.act_as(A)
    # The kinds with no shared sample to copy are made here.
    tree = {"unit": "hours", "top": "top", "nodes": [
        {"id": "top", "type": "gate", "gate": "or", "label": "No water", "inputs": ["a", "b"]},
        {"id": "a", "type": "event", "label": "Pump A fails", "probability": 0.1},
        {"id": "b", "type": "event", "label": "Pump B fails", "probability": 0.2}]}
    lines = [{"name": "D1", "record_id": "mil-hdbk-217f-n2:6-1-general-purpose-analog", "quantity": 2}]
    made = {
        "fault_trees": lambda: client.post("/api/fault-trees", json={"name": "Water supply", "tree": tree}),
        "reliability_predictions": lambda: client.post("/api/predictions", json={
            "name": "Box", "inputs": {"lines": lines, "environment": "GF"}}),
        "maintainability_predictions": lambda: client.post("/api/maintainability/predictions", json={
            "name": "Skid", "inputs": {"lines": [{"name": "Pump", "quantity": 2, "failure_rate": 135, "mttr": 4},
                                                 {"name": "Coupling", "quantity": 2, "failure_rate": 15, "mttr": 1.5}]}}),
    }
    ids = {}
    for coll, sid in REPORT_ONLY.items():
        if sid:
            ids[coll] = _own_copy(client.db, coll, sid)
        else:
            r = made[coll]()
            assert r.status_code == 200, r.text
            ids[coll] = r.json()["id"]
    rep = _report(client, [{"collection": c, "artifact_id": i} for c, i in ids.items()])
    assert rep.status_code == 200, rep.text
    assert [s["kind"] for s in rep.json()["sections"]] == [
        "Accelerated life model", "Fault tree", "Reliability prediction", "Maintainability prediction"]
    page = _view(client, _link(client, rep.json()["id"])["token"]).json()["artifact"]
    by_coll = {s["collection"]: s for s in page["sections"]}
    for coll in REPORT_ONLY:
        assert by_coll[coll]["unavailable"] is None and by_coll[coll]["artifact"], coll
    assert by_coll["alt_models"]["artifact"]["results"]
    tree = by_coll["fault_trees"]["artifact"]
    assert tree["analysis_error"] is None and 0 < tree["analysis"]["top_event_probability"] < 1
    assert tree["analysis"]["cut_sets"]["count"] > 0 and "tree" not in tree
    assert by_coll["reliability_predictions"]["artifact"]["results"]
    # (270 × 4 + 30 × 1.5) ÷ 300 hours.
    assert by_coll["maintainability_predictions"]["artifact"]["results"]["mct"] == pytest.approx(3.75)
    assert "owner_id" not in set(_strings(page))

    # Still no link of their own.
    client.act_as(A)
    r = client.post("/api/public-links", json={"collection": "fault_trees", "artifact_id": ids["fault_trees"]})
    assert r.status_code == 400


def test_a_section_shows_its_diagram_at_the_time_set_for_it(client):
    """A pack led with the middle of the diagram's axis; the time asked for is set on the section,
    and the diagram's own (what its share page reads at) isn't touched."""
    client.act_as(A)
    life = {"source": "params", "distribution": "Exponential", "distribution_id": "exponential",
            "params": [{"name": "failure_rate", "value": 1 / 10_000}]}
    here = {"position": {"x": 0, "y": 0}}
    graph = {"unit": "Hours", "nodes": [{"id": "in", "type": "input", "data": {"label": "Input"}, **here},
                                        {"id": "out", "type": "output", "data": {"label": "Output"}, **here},
                                        {"id": "a", "type": "component", "data": {"label": "Seal", "model": life}, **here}],
             "edges": [{"id": "e1", "source": "in", "target": "a"}, {"id": "e2", "source": "a", "target": "out"}]}
    saved = client.post("/api/rbds", json={"name": "Skid", "graph": graph})
    assert saved.status_code == 200, saved.text
    rid = saved.json()["id"]
    (pick,) = [i for i in client.get("/api/reports/items").json()["items"] if i["artifact_id"] == rid]
    assert pick["reads_at"] == {"unit": "Hours", "t": None}
    section = {"collection": "rbds", "artifact_id": rid, "at": 2000}
    rep = _report(client, [section]).json()
    assert rep["sections"][0]["at"] == 2000
    (shown,) = client.get(f"/api/reports/{rep['id']}/view").json()["sections"]
    assert shown["artifact"]["evaluated_at"] == 2000
    assert shown["artifact"]["analysis"]["importance"]["reliability"] == pytest.approx(math.exp(-0.2))
    assert client.get(f"/api/rbds/{rid}").json()["calc_time"] is None
    # None set: the diagram's own.
    plain = _report(client, [{**section, "at": ""}]).json()
    assert "at" not in plain["sections"][0]
    for bad in (0, -5, "soon", float("1e999")):
        body = json.dumps({"title": "x", "sections": [{**section, "at": bad}]})
        assert client.post("/api/reports", content=body, headers={"content-type": "application/json"}).status_code == 400, bad


def test_a_diagram_of_one_chance_blocks_is_offered_with_no_time_to_ask_for(client):
    client.act_as(A)
    here = {"position": {"x": 0, "y": 0}}

    def picked(model):
        graph = {"unit": "Hours", "nodes": [{"id": "in", "type": "input", "data": {"label": "Input"}, **here},
                                            {"id": "out", "type": "output", "data": {"label": "Output"}, **here},
                                            {"id": "a", "type": "component", "data": {"label": "Squib", "model": model}, **here}],
                 "edges": [{"id": "e1", "source": "in", "target": "a"}, {"id": "e2", "source": "a", "target": "out"}]}
        saved = client.post("/api/rbds", json={"name": "Skid", "graph": graph})
        assert saved.status_code == 200, saved.text
        (pick,) = [i for i in client.get("/api/reports/items").json()["items"] if i["artifact_id"] == saved.json()["id"]]
        return pick["reads_at"]

    chance = {"kind": "per_demand", "source": "params", "reliability": 0.98}
    assert picked(chance) == {"unit": "Hours", "t": None, "any_time": True}
    assert picked({**chance, "demand_rate": 2, "demand_rate_unit": "Hours"}) == {"unit": "Hours", "t": None}


def test_a_repairable_diagram_in_a_report_shows_only_the_saved_result(client):
    """As on its own share page: the owner's saved result, or a plain note
    when there is none — never a simulation run for an anonymous viewer."""
    from backend.services import rbds

    client.act_as(A)
    saved = _own_copy(client.db, "rbds", "sample-rbd-instrument-air-availability")
    client.db.rbds.insert_one({**client.db.rbds.find_one({"_id": saved}), "_id": "not-run", "name": "Not run",
                               "availability_cache": None, "exact_cache": None})
    rbds.clear_exact_lru()
    rep = _report(client, [{"collection": "rbds", "artifact_id": saved},
                           {"collection": "rbds", "artifact_id": "not-run"}]).json()
    with_result, without = _view(client, _link(client, rep["id"])["token"]).json()["artifact"]["sections"]
    assert with_result["artifact"]["analysis"]["has_simulation"] is True
    assert without["artifact"]["analysis"] is None
    # The availability chart's time axis: the report draws the same A(t) as
    # the diagram's Calculator, its times present and over the same window.
    shown = with_result["artifact"]["analysis"]
    graph = client.db.rbds.find_one({"_id": saved})["graph"]
    client.act_as(A)
    calc = client.post("/api/rbds/analyze", json={"graph": graph, "rbd_id": saved}).json()
    compared = 0
    for key in ("exact", None):
        a = (shown.get(key) or {}).get("curve") if key else shown.get("curve")
        b = (calc.get(key) or {}).get("curve") if key else calc.get("curve")
        if b:
            assert a and len(a["t"]) > 1 and all(isinstance(t, (int, float)) for t in a["t"])
            assert a["t"] == b["t"] and a["t"][0] == 0 and a["t"][-1] > 1000
            compared += 1
    assert compared
    assert without["artifact"]["analysis_note"] == "The owner hasn't calculated this diagram's availability yet."


# ---- drafting the notes (#41) -----------------------------------------------------

def _tool_reply(intro, notes):
    def step(system, messages, tools):
        step.calls.append({"system": system, "messages": messages, "tools": tools})
        return {
            "message": {"role": "assistant", "content": [
                {"type": "tool_use", "id": "t1", "name": "write_report_notes",
                 "input": {"introduction": intro, "notes": notes}}]},
            "stop_reason": "tool_use",
            "usage": {"input_tokens": 1000, "output_tokens": 300},
        }

    step.calls = []
    return step


@pytest.fixture()
def ai(monkeypatch):
    from backend.services import assistant as assistant_service

    monkeypatch.setattr(assistant_service, "enabled", lambda: True)
    return assistant_service


def test_draft_words_the_stored_figures_and_flags_any_other(client, ai, monkeypatch):
    client.act_as(A)
    sections = [{"collection": "models", "artifact_id": SAMPLES["models"]},
                {"collection": "strategy_analyses", "artifact_id": SAMPLES["strategy_analyses"]}]
    step = _tool_reply("Bearings wear out, with a mean life of 1,270 hours.",
                       ["Fitted to 30 failures; B10 life is 582 hours.", "Replacing at 580 hours saves 73%."])
    monkeypatch.setattr(ai, "step", step)
    r = client.post("/api/reports/draft", json={"title": "Bearings", "sections": sections})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["introduction"].startswith("Bearings wear out")
    assert out["notes"] == ["Fitted to 30 failures; B10 life is 582 hours.", "Replacing at 580 hours saves 73%."]
    assert out["unverified"] == ["73"]  # the stored saving is 50%; nothing else is invented

    # The model was given the stored figures, and only them, with its own tool.
    call = step.calls[0]
    prompt = call["messages"][0]["content"]
    assert "MTTF (mean life): 1,270 hours" in prompt and "B10 life (10% failed): 582 hours" in prompt
    assert "Replace at: 580 hours" in prompt and "Saving against run-to-failure: 50%" in prompt
    assert [t["name"] for t in call["tools"]] == ["write_report_notes"]
    assert "Copy every figure exactly" in call["system"]
    # Nothing saved or published.
    assert client.db.reports.count_documents({}) == 0 and client.db.public_links.count_documents({}) == 0


def test_draft_accepts_a_plain_text_or_openai_reply(client, ai, monkeypatch):
    from backend.services import report_draft

    client.act_as(A)
    monkeypatch.setattr(ai, "step", lambda *a, **k: {
        "message": {"role": "assistant", "content": [{"type": "text", "text": "Just text."}]},
        "usage": {"input_tokens": 10, "output_tokens": 10}})
    r = client.post("/api/reports/draft", json={"sections": [{"collection": "models",
                                                               "artifact_id": SAMPLES["models"]}]})
    assert r.json()["introduction"] == "Just text." and r.json()["notes"] == [""]

    openai_msg = [{"type": "reasoning"}, {"type": "function_call", "name": "write_report_notes",
                                          "arguments": json.dumps({"introduction": "Hi.", "notes": ["a", "b"]})}]
    assert report_draft.parse(openai_msg, 1) == {"introduction": "Hi.", "notes": ["a"]}


def test_draft_is_gated_like_the_assistant(client, monkeypatch):
    from backend import config
    from backend.services import assistant as assistant_service
    from backend.services import billing

    client.act_as(A)
    body = {"sections": [{"collection": "models", "artifact_id": SAMPLES["models"]}]}
    calls = []
    monkeypatch.setattr(assistant_service, "step", lambda *a, **k: calls.append(1))

    monkeypatch.setattr(assistant_service, "enabled", lambda: False)
    assert client.post("/api/reports/draft", json=body).status_code == 503

    monkeypatch.setattr(assistant_service, "enabled", lambda: True)
    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    monkeypatch.setattr(config, "ADMIN_EMAILS", set())
    client.db.users.update_one({"_id": A}, {"$set": {"credit_millicents": 0}})
    assert billing.account(client.db, A)["credit_cents"] == 0
    r = client.post("/api/reports/draft", json=body)
    assert r.status_code == 402 and r.json()["code"] == "no_credits"
    assert calls == []

    # Another user's item can't be drafted from either.
    client.act_as(B)
    other = _own_copy(client.db, "models", SAMPLES["models"], owner=A)
    r = client.post("/api/reports/draft", json={"sections": [{"collection": "models", "artifact_id": other}]})
    assert r.status_code == 404


def test_draft_is_metered_like_an_assistant_step(client, ai, monkeypatch):
    from backend import config
    from backend.services import billing

    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    monkeypatch.setattr(config, "ADMIN_EMAILS", set())
    monkeypatch.setattr(config, "AI_MODEL", "m")
    monkeypatch.setattr(config, "TOKEN_PRICES", {"m": {"in": 3.0, "out": 15.0}})
    monkeypatch.setattr(config, "AI_MARKUP", 1.0)
    client.act_as(A)
    billing.grant_credits(client.db, A, 500, "test")
    before = billing.account(client.db, A)["credit_millicents"]
    monkeypatch.setattr(ai, "step", _tool_reply("Intro.", ["Note."]))
    r = client.post("/api/reports/draft", json={"sections": [{"collection": "models",
                                                               "artifact_id": SAMPLES["models"]}]})
    assert r.status_code == 200
    # 1,000 in at $3/M + 300 out at $15/M = 7.5 millicents... charged exactly, hold released.
    spent = before - billing.account(client.db, A)["credit_millicents"]
    assert spent == billing.ai_cost_millicents("m", 1000, 300, 0)
    assert r.json()["credit_cents"] == billing.account(client.db, A)["credit_cents"]


# ---- facts --------------------------------------------------------------------------

def test_facts_round_to_three_significant_figures():
    from backend.services.report_facts import num, pct, unverified_numbers

    assert num(1273.228) == "1,270" and num(0.58371) == "0.584" and num(580.279) == "580"
    assert num(2.4952) == "2.5" and num(40.285) == "40.3" and num(1.2e-5) == "1.20e-05"
    assert num(None) is None and num(float("nan")) is None and num(True) is None
    assert pct(0.50453, 2) == "50%" and pct(0.99) == "99%"
    assert unverified_numbers("MTTF is 1,270 hours, about 2 years, 99.5% up", ["MTTF: 1,270 hours"]) == ["99.5"]


def test_a_section_read_in_the_app_names_its_item_the_share_page_doesn_t(client):
    """Reports › a report › View links each section to the model it came from (its
    item_id); the share page carries no ids, so it links nowhere."""
    client.act_as(A)
    model_id = _fit_model(client)
    rep = _report(client, [{"collection": "models", "artifact_id": model_id}]).json()
    inside = client.get(f"/api/reports/{rep['id']}/view")
    assert inside.status_code == 200, inside.text
    assert inside.json()["sections"][0]["item_id"] == model_id
    shared = _view(client, _link(client, rep["id"])["token"]).json()["artifact"]
    assert "item_id" not in shared["sections"][0]
    # An item that's gone has nothing to open.
    client.act_as(A)
    assert client.delete(f"/api/models/{model_id}").status_code == 200
    assert "item_id" not in client.get(f"/api/reports/{rep['id']}/view").json()["sections"][0]


# ---- issues: numbered copies that never change ------------------------------------------

def _issue(client, report_id, note="", expect=200):
    r = client.post(f"/api/reports/{report_id}/issues", json={"note": note})
    assert r.status_code == expect, r.text
    return r.json()


def _issues(client, report_id):
    r = client.get(f"/api/reports/{report_id}/issues")
    assert r.status_code == 200, r.text
    return r.json()


def _changed(client, report_id):
    return _issues(client, report_id)["changed"]["changes"]


def _issue_page(client, issue):
    r = client.get(f"/api/reports/{issue['report_id']}/issues/{issue['id']}")
    assert r.status_code == 200, r.text
    return r.json()


def _issue_link(client, issue):
    r = client.post("/api/public-links", json={"collection": "report_issues", "artifact_id": issue["id"]})
    assert r.status_code == 200, r.text
    return r.json()


def _every_kind(client):
    """{collection: id}: one of every kind of item a report holds, Alice's own."""
    ids = {coll: _own_copy(client.db, coll, sid) for coll, sid in {**SAMPLES, "alt_models": REPORT_ONLY["alt_models"]}.items()}
    tree = {"unit": "hours", "top": "top", "nodes": [
        {"id": "top", "type": "gate", "gate": "or", "label": "No water", "inputs": ["a", "b"]},
        {"id": "a", "type": "event", "label": "Pump A fails", "probability": 0.1},
        {"id": "b", "type": "event", "label": "Pump B fails", "probability": 0.2}]}
    lines = [{"name": "D1", "record_id": "mil-hdbk-217f-n2:6-1-general-purpose-analog", "quantity": 2}]
    skid = [{"name": "Pump", "quantity": 2, "failure_rate": 135, "mttr": 4}]
    for coll, path, body in (
            ("fault_trees", "/api/fault-trees", {"name": "Water supply", "tree": tree}),
            ("reliability_predictions", "/api/predictions", {"name": "Box", "inputs": {"lines": lines, "environment": "GF"}}),
            ("maintainability_predictions", "/api/maintainability/predictions", {"name": "Skid", "inputs": {"lines": skid}})):
        r = client.post(path, json=body)
        assert r.status_code == 200, r.text
        ids[coll] = r.json()["id"]
    return ids


def test_an_issue_stays_as_it_was_when_everything_under_it_has_gone(client):
    client.act_as(A)
    model_id = _fit_model(client)
    rep = _report(client, [{"collection": "models", "artifact_id": model_id, "note": "Fitted to 40 failures."}]).json()
    live = client.get(f"/api/reports/{rep['id']}/view").json()
    issue = _issue(client, rep["id"], "  Rev B,  sent to the customer ")
    assert issue["number"] == 1 and issue["note"] == "Rev B, sent to the customer" and issue["by"] == "Alice"
    assert issue["title"] == "Pump reliability review" and len(issue["date"]) == 10
    link = _issue_link(client, issue)
    was = _issue_page(client, issue)
    assert was["issue"] == {"number": 1, "date": issue["date"], "note": "Rev B, sent to the customer"}
    assert was["name"] == live["name"] and was["introduction"] == live["introduction"]
    assert was["sections"][0]["artifact"]["results"]["params"] == live["sections"][0]["artifact"]["results"]["params"]
    shared = _view(client, link["token"]).json()
    assert shared["collection"] == "report_issues" and shared["artifact"]["issue"] == was["issue"]
    assert "Alice" not in json.dumps(shared["artifact"]["sections"]) and "by" not in shared["artifact"]["issue"]
    assert was["by"] == "Alice" and "by" not in shared["artifact"]  # who made it is said in the app alone

    # The report is rewritten and its model deleted: the live page shows it, the issue doesn't.
    client.act_as(A)
    assert client.put(f"/api/reports/{rep['id']}", json={"title": "Rewritten", "sections": [
        {"collection": "models", "artifact_id": model_id, "note": "New words."}]}).status_code == 200
    assert client.delete(f"/api/models/{model_id}").status_code == 200
    assert client.get(f"/api/reports/{rep['id']}/view").json()["sections"][0]["artifact"] is None
    assert _issue_page(client, issue) == was
    assert _view(client, link["token"]).json() == shared


def test_numbers_count_up_and_a_deleted_one_isn_t_used_again(client):
    client.act_as(A)
    sections = [{"collection": "models", "artifact_id": SAMPLES["models"]}]
    rep, other = (_report(client, sections).json()["id"] for _ in range(2))
    first, second = _issue(client, rep), _issue(client, rep)
    assert [first["number"], second["number"]] == [1, 2]
    link = _issue_link(client, second)
    assert client.delete(f"/api/reports/{rep}/issues/{second['id']}").status_code == 200
    assert _view(client, link["token"]).status_code == 404  # its links end with it
    client.act_as(A)
    assert client.db.public_links.count_documents({}) == 0
    assert _issue(client, rep)["number"] == 3 and _issue(client, other)["number"] == 1  # each report counts its own
    assert [i["number"] for i in _issues(client, rep)["issues"]] == [3, 1]  # newest first
    # Saving the report keeps the count.
    assert client.put(f"/api/reports/{rep}", json={"title": "Again", "sections": sections}).status_code == 200
    assert _issue(client, rep)["number"] == 4
    row = next(r for r in client.get("/api/reports").json()["reports"] if r["id"] == rep)
    assert row["issues"]["count"] == 3 and row["issues"]["number"] == 4 and "issues_made" not in row


def test_what_an_issue_holds_is_found_before_it_is_deleted(client):
    client.act_as(A)
    data, model, spare = _own_copy(client.db, "datasets", SAMPLES["datasets"]), _fit_model(client), _fit_model(client, "Unused")
    client.db.models.update_one({"_id": model}, {"$set": {"dataset_id": data}})
    diagram = _own_copy(client.db, "rbds", SAMPLES["rbds"])
    block = next(n for n in client.db.rbds.find_one({"_id": diagram})["graph"]["nodes"] if n.get("type") == "component")
    client.db.rbds.update_one({"_id": diagram, "graph.nodes.id": block["id"]}, {"$set": {"graph.nodes.$.data.model": {
        "source": "saved", "kind": "distribution", "modelId": model, "distribution_id": "weibull", "params": [1000, 2]}}})
    # Two reports, one on the model and one on the diagram whose block reads it.
    first = _report(client, [{"collection": "models", "artifact_id": model}, {"collection": "datasets", "artifact_id": SAMPLES["datasets"]}]).json()["id"]
    second = _report(client, [{"collection": "rbds", "artifact_id": diagram}], title="Station").json()["id"]

    def holding(collection, item, **headers):
        r = client.get("/api/reports/issues/holding", params={"collection": collection, "artifact_id": item}, headers=headers)
        assert r.status_code == 200, r.text
        return [(i["title"], i["number"]) for i in r.json()["issues"]]

    assert holding("models", model) == []  # in a report isn't in an issue
    _issue(client, first)
    _issue(client, second)
    assert holding("models", model) == holding("datasets", data) == [("Station", 1), ("Pump reliability review", 1)]
    assert holding("rbds", diagram) == [("Station", 1)] and holding("models", spare) == []
    assert holding("datasets", SAMPLES["datasets"]) == []  # a sample isn't anybody's to delete
    # By the report's name now, and still once the report has dropped it.
    assert client.put(f"/api/reports/{first}", json={"title": "Renamed", "sections": [
        {"collection": "models", "artifact_id": spare}]}).status_code == 200
    _issue(client, first, "Sent in June")
    assert holding("models", model) == [("Station", 1), ("Renamed", 1)] and holding("models", spare) == [("Renamed", 2)]
    # Only whoever can see the report is told of it.
    client.act_as(B)
    assert holding("models", model) == []
    client.act_as(A)
    assert "holds" not in json.dumps(_issues(client, first))
    named = next(r for r in client.get("/api/reports").json()["reports"] if r["id"] == first)["issues"]["named"]
    assert named == [{"number": 2, "title": "Renamed", "note": "Sent in June"},
                     {"number": 1, "title": "Pump reliability review", "note": ""}]
    assert client.delete(f"/api/reports/{second}").status_code == 200
    assert holding("rbds", diagram) == []


def test_two_people_issuing_at_once_get_two_numbers(client):
    """Both read the report before either took a number: the count and the number are one step."""
    from datetime import date

    from backend.services import report_issues

    client.act_as(A)
    rep = _report(client, [{"collection": "models", "artifact_id": SAMPLES["models"]}]).json()
    read_by_both = client.db.reports.find_one({"_id": rep["id"]})
    page = {"name": "x", "sections": []}
    made = [report_issues.make(client.db, A, read_by_both, page, {}, "", date(2026, 1, 1), {"name": n}) for n in "ab"]
    assert [d["number"] for d in made] == [1, 2]
    # The report deleted while an issue was being made: nothing is left behind.
    client.db.reports.delete_one({"_id": rep["id"]})
    with pytest.raises(report_issues.ReportError, match="Report not found"):
        report_issues.make(client.db, A, read_by_both, page, {}, "", date(2026, 1, 1), None)
    assert client.db.report_issues.count_documents({}) == 2


def test_a_report_too_big_to_issue_says_so_and_takes_no_number(client, monkeypatch):
    from backend.services import report_issues

    client.act_as(A)
    rep = _report(client, [{"collection": "models", "artifact_id": SAMPLES["models"]}]).json()["id"]
    for limit in ("MAX_BYTES", "MAX_RAW"):
        with monkeypatch.context() as m:
            m.setattr(report_issues, limit, 100)
            assert "too big to issue" in _issue(client, rep, expect=413)["detail"]
    assert "under 200 characters" in _issue(client, rep, "x" * 201, expect=400)["detail"]
    monkeypatch.setattr(report_issues, "MAX_ISSUES", 1)
    assert _issue(client, rep)["number"] == 1
    assert "up to 1 issues" in _issue(client, rep, expect=400)["detail"]


def test_deleting_a_report_deletes_its_issues_and_their_links(client):
    client.act_as(A)
    rep, kept = (_report(client, [{"collection": "models", "artifact_id": SAMPLES["models"]}]).json()["id"] for _ in range(2))
    links = [_issue_link(client, _issue(client, rep)) for _ in range(2)]
    stays = _issue_link(client, _issue(client, kept))
    assert client.delete(f"/api/reports/{rep}").status_code == 200
    assert [d["report_id"] for d in client.db.report_issues.find({})] == [kept]
    assert [_view(client, x["token"]).status_code for x in (*links, stays)] == [404, 404, 200]


def test_a_link_says_which_issue_it_is_to(client):
    client.act_as(A)
    rep = _report(client, [{"collection": "models", "artifact_id": SAMPLES["models"]}]).json()["id"]
    live, issue = _link(client, rep), _issue(client, rep)
    link = _issue_link(client, issue)
    rows = {x["token"]: x for x in client.get("/api/public-links").json()["links"]}
    assert rows[link["token"]]["issue"] == {"report_id": rep, "number": 1, "date": issue["date"],
                                            "title": "Pump reliability review"}
    assert "issue" not in rows[live["token"]]
    # Nobody else can link it, read it or delete it.
    client.act_as(B)
    body = {"collection": "report_issues", "artifact_id": issue["id"]}
    assert client.post("/api/public-links", json=body).status_code == 404
    for method, path in (("get", ""), ("post", ""), ("get", f"/{issue['id']}"), ("delete", f"/{issue['id']}")):
        assert getattr(client, method)(f"/api/reports/{rep}/issues{path}").status_code == 404


PRICES = 9_770_213, 1_880_417, 6_650_291


def _private_items(client):
    """Alice's items holding everything a shared page leaves out: prices on a forecast and on a diagram's
    Design tab, a teammate's name, and the ids of saved work inside a diagram."""
    ids = {c: _own_copy(client.db, c, SAMPLES[c]) for c in ("models", "fleets", "rbds")}
    for coll, item in ids.items():
        client.db[coll].update_one({"_id": item}, {"$set": {"updated_by": {"uid": "user-z", "name": "Zelda"}}})
    client.db.fleets.update_one({"_id": ids["fleets"]}, {"$set": {f"settings.{k}": v for k, v in {
        "strategy": "age", "replace_at": 6000, "failure_cost": PRICES[0], "planned_cost": PRICES[1]}.items()}})
    graph = client.db.rbds.find_one({"_id": ids["rbds"]})["graph"]
    graph["tab_settings"] = {"design": {"price": PRICES[2]}}
    block = next(n for n in graph["nodes"] if n["type"] == "component")
    block["data"]["model"].update({"source": "saved", "modelId": ids["models"]})
    client.db.rbds.update_one({"_id": ids["rbds"]}, {"$set": {"graph": graph}})
    return ids


def test_an_issue_s_link_leaves_out_what_a_live_link_leaves_out(client, monkeypatch):
    from backend.services import report_issues

    client.act_as(A)
    ids = _private_items(client)
    rep = _report(client, [{"collection": c, "artifact_id": i} for c, i in ids.items()]).json()["id"]
    issue = _issue(client, rep)
    tokens = _link(client, rep)["token"], _issue_link(client, issue)["token"]
    live, kept = (_view(client, t).json()["artifact"] for t in tokens)
    for page in (live, kept):
        assert not {"owner_id", "updated_by", "item_id", "modelId", "tab_settings"} & set(_strings(page))
        assert not [x for x in ("Zelda", *map(str, PRICES)) if x in json.dumps(page["sections"])]
        assert "cost" not in json.dumps(next(s for s in page["sections"] if s["collection"] == "fleets"))
    # Section for section the same page, but for what would ask the server again.
    for a, b in zip(live["sections"], kept["sections"]):
        functions = ((a["artifact"].get("results") or {}).get("functions")) or {}
        if functions.get("confidence_path"):  # and in place of bounds at any level, why there are none
            functions["bands_note"] = report_issues.NO_BOUNDS_HERE
        for key in [k for k in functions if k.endswith("_path") or k == "model_id"]:
            del functions[key]
        assert a == b, a["collection"]
    # Read in the app, an issue has the prices its own people see there, and still no identities.
    client.act_as(A)
    inside = _issue_page(client, issue)
    assert str(PRICES[1]) in json.dumps(inside["sections"]) and "Zelda" not in json.dumps(inside["sections"])
    assert next(s for s in inside["sections"] if s["collection"] == "fleets")["artifact"]["forecast"]["strategy"]["total"]["cost"]

    # A stricter rule made later covers the issues already there.
    from backend.services import public_links

    monkeypatch.setattr(public_links, "PRIVATE_KEYS", public_links.PRIVATE_KEYS | {"distribution_id"})
    assert "distribution_id" in set(_strings(kept))
    assert "distribution_id" not in set(_strings(_view(client, tokens[1]).json()["artifact"]))


def test_an_issue_has_nothing_left_to_ask_the_server_with(client):
    """A model's page works out a new time from the live model; in an issue that model may have changed."""
    client.act_as(A)
    ids = _every_kind(client)
    rep = _report(client, [{"collection": c, "artifact_id": i} for c, i in ids.items()]).json()["id"]
    live = json.dumps(client.get(f"/api/reports/{rep}/view").json())
    assert "/api/models/" in live and "/api/alt/models/" in live
    client.db.users.update_one({"_id": A}, {"$set": {"currency_symbol": "€", "time_zone": "Australia/Brisbane"}})
    page = _issue_page(client, _issue(client, rep))
    assert "/api/" not in json.dumps(page)
    assert all(s["artifact"] for s in page["sections"]) and len(page["sections"]) == len(ids)
    # And it keeps the day, zone and currency it was read with, for what a page works out as it's drawn.
    assert page["as_of"] == {"today": page["issue"]["date"], "time_zone": "Australia/Brisbane", "currency": "€"}


def test_nothing_is_said_to_have_changed_when_nothing_has(client, monkeypatch):
    """Not a day going by, a simulation run again, a number rounded, the page's own words for it, or a
    save that changed nothing."""
    from datetime import datetime, timezone

    from backend.services import access, rbds, workspace_changes

    client.act_as(A)
    ids = _every_kind(client)
    ids["rbds"] = _own_copy(client.db, "rbds", "sample-rbd-instrument-air-availability", owner=A, name="Air") \
        if client.db.rbds.delete_one({"_id": ids["rbds"]}) else None
    sections = [{"collection": c, "artifact_id": i, "note": "As agreed."} for c, i in ids.items()]
    rep = _report(client, sections).json()["id"]
    assert _issues(client, rep)["changed"] is None  # never issued
    issue = _issue(client, rep)
    assert _changed(client, rep) == []

    # The date alone, and items heard from again with nothing new.
    later = datetime(2031, 5, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(access.AccessCtx, "today", lambda self: later.date())
    for coll, item in ids.items():
        client.db[coll].update_one({"_id": item}, {"$set": {"updated_at": later, "updated_by": {"uid": "z", "name": "Zed"}}})
    client.db.fleets.update_one({"_id": ids["fleets"]}, {"$set": {"items.0.last_reading_at": later.isoformat()}})
    # The simulation run again: other figures, over the same window.
    doc = client.db.rbds.find_one({"_id": ids["rbds"]})
    assert doc["availability_cache"]["result"]
    client.db.rbds.update_one({"_id": ids["rbds"]}, {"$set": {
        "availability_cache.result.mean_availability": 0.5, "availability_cache.result.steady_state_availability": 0.5,
        "availability_cache.computed_at": later.isoformat()}})
    rbds.clear_exact_lru()
    # The fit done again, a hair apart, with an interval worked out another way.
    model = client.db.models.find_one({"_id": ids["models"]})
    params = [{**p, "value": p["value"] * (1 + 3e-7), "ci": [0, 1]} for p in model["results"]["params"]]
    client.db.models.update_one({"_id": ids["models"]}, {"$set": {"results.params": params, "results.gof": []}})
    # Saved with nothing changed, and settings the app has added since, left empty.
    assert client.put(f"/api/reports/{rep}", json={
        "title": " Pump reliability review ", "author": "Alice, Acme Mining", "introduction": "Quarterly review.",
        "sections": sections}).status_code == 200
    client.db.rbds.update_one({"_id": ids["rbds"]}, {"$set": {"graph.new_setting": None, "graph.nodes.1.data.off": False,
                                                              "graph.nodes.1.selected": True}})
    client.db.strategy_analyses.update_one({"_id": ids["strategy_analyses"]}, {"$set": {"inputs.new_setting": ""}})
    # Read a few times over, as people do.
    assert client.get(f"/api/reports/{rep}/view").status_code == 200
    assert _changed(client, rep) == []
    assert workspace_changes.COLLECTIONS["report_issues"]
    assert _issues(client, rep)["issues"][0]["id"] == issue["id"]


def _edit_model(db, item):
    model = db.models.find_one({"_id": item})
    params = [{**p, "value": p["value"] * 1.01} for p in model["results"]["params"]]
    db.models.update_one({"_id": item}, {"$set": {"results.params": params}})


def _set(coll, **fields):
    return lambda db, item: db[coll].update_one({"_id": item}, {"$set": {k.replace("__", "."): v for k, v in fields.items()}})


EDITS = [
    ("models", _edit_model),
    ("models", _set("models", spec__unit="days")),
    ("models", _set("models", name="Renamed")),
    ("recurrent_models", _set("recurrent_models", results__params__0__value=2000.0)),
    ("degradation_models", _set("degradation_models", spec__threshold=9.0)),
    ("alt_models", _set("alt_models", results__coefficients__0__value=6.0e-26)),
    ("datasets", _set("datasets", checksum="other", n_rows=31)),
    ("rbds", _set("rbds", graph__nodes__1__data__model__params__0__value=1501.0)),
    ("rbds", _set("rbds", graph__nodes__1__data__label="Controller")),
    ("rbds", _set("rbds", graph__nodes__1__position__x=260)),
    ("rbds", _set("rbds", graph__edges=[])),
    ("rbds", _set("rbds", calc={"evaluate_at": 750})),
    ("fleets", _set("fleets", items__0__current_use=5300.0)),
    ("fleets", _set("fleets", settings__periods=24)),
    ("strategy_analyses", _set("strategy_analyses", inputs__planned_cost=250.0)),
    ("fault_trees", _set("fault_trees", tree__nodes__1__probability=0.11)),
    ("reliability_predictions", _set("reliability_predictions", inputs__environment="GB")),
    ("maintainability_predictions", _set("maintainability_predictions", inputs__lines__0__mttr=5)),
]


def test_an_edit_to_anything_in_a_report_says_it_has_changed(client):
    client.act_as(A)
    ids = _every_kind(client)
    sections = [{"collection": c, "artifact_id": i} for c, i in ids.items()]
    rep = _report(client, sections).json()["id"]
    _issue(client, rep)
    assert {c for c, _ in EDITS} == set(ids)
    for coll, edit in EDITS:
        before = client.db[coll].find_one({"_id": ids[coll]})
        edit(client.db, ids[coll])
        name = client.db[coll].find_one({"_id": ids[coll]})["name"]
        assert _changed(client, rep) == [{"what": "section", "name": name, "how": "changed"}], (coll, before["name"])
        client.db[coll].replace_one({"_id": ids[coll]}, before)
        assert _changed(client, rep) == []  # put back as it was: nothing has changed

    # The report's own words, order and sections.
    base = {"title": "Pump reliability review", "author": "Alice, Acme Mining", "introduction": "Quarterly review.",
            "sections": sections}
    model = client.db.models.find_one({"_id": ids["models"]})["name"]
    dataset = client.db.datasets.find_one({"_id": ids["datasets"]})["name"]
    for edit, told in (
            ({"title": "Another"}, [{"what": "title"}]),
            ({"author": ""}, [{"what": "author"}]),
            ({"introduction": "Rewritten."}, [{"what": "introduction"}]),
            ({"sections": [{**sections[0], "note": "Look here."}, *sections[1:]]},
             [{"what": "section", "name": model, "how": "changed"}]),
            ({"sections": [s for s in sections if s["collection"] != "datasets"]},
             [{"what": "section", "name": dataset, "how": "removed"}]),
            ({"sections": [*sections, {"collection": "models", "artifact_id": "sample-model-pumps-weibull"}]},
             [{"what": "section", "name": client.db.models.find_one({"_id": "sample-model-pumps-weibull"})["name"],
               "how": "added"}]),
            ({"sections": sections[::-1]}, [{"what": "order"}])):
        assert client.put(f"/api/reports/{rep}", json={**base, **edit}).status_code == 200
        assert _changed(client, rep) == told
    assert client.put(f"/api/reports/{rep}", json=base).status_code == 200
    assert _changed(client, rep) == []
    # An item gone since; and a new issue starts again from here.
    client.db.datasets.delete_one({"_id": ids["datasets"]})
    assert _changed(client, rep) == [{"what": "section", "name": dataset, "how": "changed"}]
    _issue(client, rep)
    assert _issues(client, rep)["changed"] == {"number": 2, "changes": []}


def test_an_edit_behind_a_diagram_or_a_forecast_says_the_report_has_changed(client):
    """A diagram's blocks follow the saved models they're linked to, and a diagram drawn inside it; a
    forecast follows its model. None of them is itself in the report."""
    client.act_as(A)
    model = _own_copy(client.db, "models", SAMPLES["models"])
    regression = copy.deepcopy(client.db.models.find_one({"_id": "sample-model-seal-weibull-ph"}))
    client.db.models.insert_one({**regression, "_id": "alice-ph", "owner_id": A, "name": "Seal"})
    inner = _own_copy(client.db, "rbds", SAMPLES["rbds"], name="Skid")
    outer = copy.deepcopy(client.db.rbds.find_one({"_id": inner}))
    parts = [n for n in outer["graph"]["nodes"] if n["type"] == "component"]
    parts[0]["data"]["model"] = {"source": "saved", "kind": "distribution", "modelId": model, "distribution_id": "weibull",
                                 "params": [{"name": "alpha", "value": 1.0}, {"name": "beta", "value": 1.0}]}
    parts[1]["data"]["model"] = {"source": "saved", "kind": "regression", "modelId": "alice-ph", "covariates": {}}
    parts[2].update({"type": "subsystem", "data": {"label": "Skid", "rbd": {"id": inner, "name": "Skid"}}})
    client.db.rbds.insert_one({**outer, "_id": "alice-outer", "name": "Plant"})
    fleet = _own_copy(client.db, "fleets", SAMPLES["fleets"])
    client.db.fleets.update_one({"_id": fleet}, {"$set": {"model_id": model}})
    rep = _report(client, [{"collection": "rbds", "artifact_id": "alice-outer"},
                           {"collection": "fleets", "artifact_id": fleet}]).json()["id"]
    _issue(client, rep)
    assert _changed(client, rep) == []
    names = {"rbds": "Plant", "fleets": client.db.fleets.find_one({"_id": fleet})["name"]}
    for coll, item, edit, moved in (
            ("models", model, _edit_model, ["rbds", "fleets"]),
            ("models", "alice-ph", _set("models", results__coefficients__0__value=0.2), ["rbds"]),
            ("rbds", inner, _set("rbds", graph__nodes__1__data__label="Other"), ["rbds"])):
        before = client.db[coll].find_one({"_id": item})
        edit(client.db, item)
        assert [c["name"] for c in _changed(client, rep)] == [names[c] for c in moved], item
        client.db[coll].replace_one({"_id": item}, before)
        assert _changed(client, rep) == []


def test_a_chance_per_demand_is_issued_like_a_life(client):
    """A one-shot model has no curves and no time, and a diagram of one-shot blocks one figure at any time."""
    client.act_as(A)
    data = _own_copy(client.db, "datasets", SAMPLES["datasets"])
    saved = client.post("/api/models/per-demand", json={"name": "Squib", "demands": 400, "failures": 3})
    assert saved.status_code == 200, saved.text
    model = saved.json()["id"]
    client.db.models.update_one({"_id": model}, {"$set": {"spec.source_dataset_id": data}})
    here = {"position": {"x": 0, "y": 0}}
    graph = {"unit": "Hours", "nodes": [
        {"id": "in", "type": "input", "data": {"label": "Input"}, **here}, {"id": "out", "type": "output", "data": {"label": "Output"}, **here},
        {"id": "a", "type": "component", "data": {"label": "Squib", "model": {
            "kind": "per_demand", "source": "saved", "modelId": model, "reliability": 0.9925, "demands": 1}}, **here}],
        "edges": [{"id": "e1", "source": "in", "target": "a"}, {"id": "e2", "source": "a", "target": "out"}]}
    diagram = client.post("/api/rbds", json={"name": "Skid", "graph": graph}).json()["id"]
    rep = _report(client, [{"collection": "models", "artifact_id": model}, {"collection": "rbds", "artifact_id": diagram}]).json()["id"]
    issue = _issue(client, rep)
    assert _changed(client, rep) == []
    page = _issue_page(client, issue)
    assert page["sections"][0]["artifact"]["results"]["per_demand"]["failures"] == 3
    found = client.get("/api/reports/issues/holding", params={"collection": "datasets", "artifact_id": data}).json()["issues"]
    assert [i["number"] for i in found] == [1]  # its counts came from the dataset's rows
    # Counted again with one more failure: the model, and the diagram whose block reads it.
    again = client.post("/api/models/per-demand", json={"name": "Squib", "demands": 400, "failures": 4}).json()["id"]
    kept = client.db.models.find_one({"_id": again})
    client.db.models.update_one({"_id": model}, {"$set": {"spec.per_demand": kept["spec"]["per_demand"], "results": kept["results"]}})
    assert [c["name"] for c in _changed(client, rep)] == ["Squib", "Skid"]
    assert _issue_page(client, issue) == page


def test_a_part_one_side_doesn_t_know_is_no_change():
    """Next year's app compares what an old issue kept with what it keeps then."""
    from backend.services import report_basis

    def basis(**item):
        return {"v": 1, "words": {"title": "T"}, "sections": [
            {"collection": "models", "artifact_id": "m", "note": "", "item": {"name": "M", **item}}]}

    assert report_basis.changes(basis(fit={"unit": "Hours"}), basis(fit={"unit": "Hours"}, added_next_year=1)) == []
    assert report_basis.changes(basis(fit={"unit": "Hours"}), basis(fit={"unit": "Days"}, added_next_year=1)) == [
        {"what": "section", "name": "M", "how": "changed"}]
    assert report_basis.same({"a": 1000}, {"a": 1000.001}) and not report_basis.same({"a": 1000}, {"a": 1000.1})
    assert not report_basis.same(True, 1.5) and report_basis.same([1, "x"], [1.0, "x"])


def test_issuing_is_pro_and_what_was_issued_outlives_it(client, monkeypatch):
    from backend import config
    from backend.services import billing

    client.act_as(A)
    rep = _report(client, [{"collection": "models", "artifact_id": SAMPLES["models"]}]).json()["id"]
    answer = _issues(client, rep)
    assert answer["can_issue"] and answer["can_delete"] and not answer["pro_needed"]  # no billing: simply there
    kept, spare = _issue(client, rep), _issue(client, rep)
    link = _issue_link(client, kept)

    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    monkeypatch.setattr(config, "ADMIN_EMAILS", set())
    assert not billing.account(client.db, A)["is_pro"]
    answer = _issues(client, rep)
    assert answer["pro_needed"] and not answer["can_issue"] and answer["can_delete"]
    refused = _issue(client, rep, expect=402)
    assert refused["code"] == "pro_required" and refused["feature"] == "report_issues" and refused["upgrade"] is True
    assert "Reports and their live links stay free" in refused["detail"]
    # What was made on Pro still opens, its link still works, and it can be deleted.
    assert _issue_page(client, kept)["issue"]["number"] == 1
    assert _view(client, link["token"]).status_code == 200
    client.act_as(A)
    assert client.delete(f"/api/reports/{rep}/issues/{spare['id']}").status_code == 200
    # On Pro, the next number.
    monkeypatch.setattr(billing, "premium_compute_allowed", lambda db, user: True)
    assert _issue(client, rep)["number"] == 3


def test_a_team_s_members_share_its_issues_and_they_go_with_the_team(client, monkeypatch):
    from backend import config
    from backend.services import teams

    client.act_as(A)
    team = teams.create_team(client.db, "Night shift", USERS[A])
    client.db.teams.update_one({"_id": team["_id"]}, {"$push": {"members": {"uid": B, "email": USERS[B]["email"], "role": "member"}}})
    here = {"X-Workspace-Id": team["_id"]}
    rep = client.post("/api/reports", headers=here, json={
        "title": "Team report", "sections": [{"collection": "models", "artifact_id": SAMPLES["models"]}]}).json()["id"]
    assert client.post(f"/api/reports/{rep}/issues", headers=here, json={"note": "First"}).status_code == 200
    assert client.get(f"/api/reports/{rep}/issues").status_code == 404  # not Personal's
    client.act_as(B)
    second = client.post(f"/api/reports/{rep}/issues", headers=here, json={"note": "Second"})
    assert second.status_code == 200 and second.json()["by"] == "Bob" and second.json()["number"] == 2
    got = client.get(f"/api/reports/{rep}/issues", headers=here).json()
    assert [(i["number"], i["by"]) for i in got["issues"]] == [(2, "Bob"), (1, "Alice")]
    assert client.get(f"/api/reports/{rep}/issues/{second.json()['id']}", headers=here).json()["issue"]["note"] == "Second"
    r = client.post("/api/public-links", headers=here, json={"collection": "report_issues", "artifact_id": second.json()["id"]})
    assert r.status_code == 400 and "Team" in r.json()["detail"]  # as a team's report: read in the app

    # The team's list of what changed, opening each issue at its report.
    client.act_as(A)
    new = client.get("/api/changes", headers=here).json()["new"]
    rows = {r["name"]: r for r in new if r["collection"] == "report_issues"}
    assert set(rows) == {"Team report, issue 1", "Team report, issue 2"}
    assert rows["Team report, issue 2"]["url"] == f"/reports?open={rep}&issue={second.json()['id']}"
    assert rows["Team report, issue 2"]["by"] == "Bob" and rows["Team report, issue 2"]["type"] == "Report issue"

    # The owner's Pro ends: the team is read-only, so its issues open, none is made or deleted, and the
    # answers say why. A member without Pro of their own can't either, and it's their plan that's said.
    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    monkeypatch.setattr(config, "ADMIN_EMAILS", set())
    one = f"/api/reports/{rep}/issues/{second.json()['id']}"
    listed, page = client.get(f"/api/reports/{rep}/issues", headers=here).json(), client.get(one, headers=here).json()
    assert len(listed["issues"]) == 2 and listed["delete_blocked"] == page["delete_blocked"] == "team_frozen"
    assert page["read_only"] and not listed["can_delete"] and not listed["can_issue"] and not listed["pro_needed"]
    refused = client.delete(one, headers=here)
    assert refused.status_code == 402 and refused.json()["code"] == "team_frozen"
    client.db.users.update_one({"_id": A}, {"$set": {"plan": "pro", "subscription_status": "active"}}, upsert=True)
    assert client.get(one, headers=here).json()["delete_blocked"] is None
    client.act_as(B)
    assert client.get(one, headers=here).json()["delete_blocked"] == "member_pro_required"

    teams.delete_team(client.db, client.db.teams.find_one({"_id": team["_id"]}))
    assert client.db.report_issues.count_documents({}) == 0


def test_an_issue_saved_by_an_earlier_version_still_opens(client):
    """The stored document of an issue made on 23 December 2026, one of every kind in it (its page is drawn from the
    same file in frontend/smoke/reportissues.spec.js)."""
    import base64
    import zlib
    from datetime import datetime
    from pathlib import Path

    kept = json.loads((Path(__file__).parent / "fixtures" / "report_issue_v1.json").read_text())["document"]
    page = json.loads(zlib.decompress(base64.b64decode(kept["page"])))
    doc = {**kept, "created_at": datetime.fromisoformat(kept["created_at"]),
           "page": base64.b64decode(kept["page"]), "basis": base64.b64decode(kept["basis"])}
    client.act_as(A)
    assert client.get("/api/reports").status_code == 200
    client.db.reports.insert_one({"_id": doc["report_id"], "owner_id": A, "name": doc["name"], "author": "", "introduction": "",
                                  "sections": [], "issues_made": 1, "created_at": doc["created_at"], "updated_at": doc["created_at"]})
    client.db.report_issues.insert_one(doc)
    issue = {"report_id": doc["report_id"], "id": doc["_id"]}
    inside = _issue_page(client, issue)
    shared = _view(client, _issue_link(client, issue)["token"]).json()["artifact"]
    for read in (inside, shared):
        assert read["issue"] == {"number": 1, "date": "2026-12-23", "note": "Rev A"} and read["as_of"] == page["as_of"]
        assert [s["collection"] for s in read["sections"]] == [s["collection"] for s in page["sections"]]
        assert all(s["artifact"] for s in read["sections"])
    client.act_as(A)
    listed = _issues(client, doc["report_id"])
    assert listed["issues"][0]["note"] == "Rev A" and listed["changed"]["number"] == 1 and listed["changed"]["changes"]
