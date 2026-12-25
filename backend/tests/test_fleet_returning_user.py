"""Returning-user findings on saved fleet forecasts (CAP-J07, SUP-RET-01, Dec 2026).

* A saved start date that has passed starts the forecast today: the items' use, entered for that
  start, is carried forward to today at each item's rate, so the window and the ages agree.
* A forecast whose model changed since it was last worked out says so, with the last figure.
* The fleets list works nothing out: it shows the figure each was last worked out to.
"""

import math
from datetime import date, datetime, timedelta, timezone

import pytest

from backend.tests.test_fleet import A, client, session  # noqa: F401 - fixtures

TODAY = date(2026, 12, 6)
AGES = [6.0, 9.5, 11.0, 13.2, 15.8, 17.1, 21.4, 4.2]  # years, as at 1 Nov 2026 (CAP-J07)


def _sf(t, alpha, beta):
    return math.exp(-((t / alpha) ** beta))


def _by_hand(ages, alpha=18.0, beta=2.5, window=1.0):
    return sum(1 - _sf(a + window, alpha, beta) / _sf(a, alpha, beta) for a in ages)


def _pumps(session, start="2026-11-01", items=None):
    from backend.services import fleet as fs
    from backend.services import models as ms

    model = ms.import_model(session, A, "Raw-water pump life", "weibull", "years",
                            params=[{"name": "alpha", "value": 18.0}, {"name": "beta", "value": 2.5}])
    fleet = fs.create_fleet(session, "Raw-water pumps", model.id, A)
    items = items or [{"name": f"RW-{i + 1}", "current_use": a} for i, a in enumerate(AGES)]
    settings = {"periods": 12, "period_label": "months", "default_rate": 1 / 12, "method": "single",
                "start_date": start}
    fs.replace_items(session, fleet.id, settings, items, A)
    # Entered on the start date (as the persona's fleet was): the stored day of the use is that day.
    doc = session.fleets.find_one({"_id": fleet.id})
    for it in doc["items"]:
        it["use_as_at"] = start
    session.fleets.update_one({"_id": fleet.id}, {"$set": {"items": doc["items"]}})
    return model, fs.get_fleet(session, fleet.id)


def test_a_passed_start_carries_the_ages_to_today(session):
    """CAP-J07: 1 Nov's ages, 12 months from today (6 Dec). It was 0.669 (1 Nov's ages over a window
    starting 6 Dec); now 0.676, the ages carried 35 days at 1/12 year a month."""
    from backend.services import fleet as fs

    _model, fleet = _pumps(session)
    f = fs.compute(session, fleet, A, today=TODAY)
    elapsed = 35 / 30.4375 / 12  # years of use, 1 Nov to 6 Dec at 1/12 year a month
    assert f["start_date"] == "2026-12-06"
    assert f["expected"] == pytest.approx(_by_hand([a + elapsed for a in AGES]), rel=1e-6)
    assert round(f["expected"], 3) == 0.676
    assert round(_by_hand(AGES), 3) == 0.669  # the figure it gave before
    assert f["use_as_at"] == "2026-11-01"
    row = next(r for r in f["per_item"] if r["id"] == fleet.items[0]["id"])
    assert row["use_as_at"] == "2026-11-01" and row["use_now"] == pytest.approx(6.0 + elapsed)
    assert any("carried forward to today at its usage rate" in w and "2026-11-01" in w for w in f["warnings"])


def test_a_use_entered_after_the_start_is_carried_from_that_day(session):
    from backend.services import fleet as fs

    _model, fleet = _pumps(session)
    doc = session.fleets.find_one({"_id": fleet.id})
    doc["items"][0]["use_as_at"] = "2026-12-06"  # changed today: taken as today's
    session.fleets.update_one({"_id": fleet.id}, {"$set": {"items": doc["items"]}})
    f = fs.compute(session, fs.get_fleet(session, fleet.id), A, today=TODAY)
    elapsed = 35 / 30.4375 / 12
    assert f["expected"] == pytest.approx(_by_hand([AGES[0]] + [a + elapsed for a in AGES[1:]]), rel=1e-6)
    assert f["use_as_at"] is None
    assert "use_as_at" not in f["per_item"][0]


def test_saving_stamps_the_day_a_use_was_entered(session):
    """A new or changed use is today's; an unchanged one keeps its day (none stored: the start date)."""
    from backend.services import fleet as fs

    _model, fleet = _pumps(session)
    items = [dict(it) for it in fleet.items]
    items[1]["current_use"] = 10.0
    saved = fs.replace_items(session, fleet.id, fleet.settings, items, A)
    today = datetime.now(timezone.utc).date().isoformat()
    assert saved.items[0]["use_as_at"] == "2026-11-01"
    assert saved.items[1]["use_as_at"] == today


def test_no_start_date_is_unchanged(session):
    from backend.services import fleet as fs

    _model, fleet = _pumps(session)
    plain = fleet.model_copy(update={"settings": {**fleet.settings, "start_date": None}})
    f = fs.compute(session, plain, A, today=TODAY)
    assert f["expected"] == pytest.approx(_by_hand(AGES), rel=1e-6)
    assert "use_as_at" not in f and not f.get("warnings")


# ---- A changed model (SUP-RET-01) -----------------------------------------------------------

BEARINGS = [1200, 2600, 3100, 4400, 5200, 800, 3900, 2200, 6100, 1500]


def _bearings(client):
    from backend.services import models as ms

    model = ms.import_model(client.db, A, "Bearing life", "weibull", "hours",
                            params=[{"name": "alpha", "value": 7000.0}, {"name": "beta", "value": 2.2}])
    fid = client.post("/api/fleet/fleets", json={"name": "Bearings", "model_id": model.id}).json()["id"]
    r = client.put(f"/api/fleet/fleets/{fid}/items", json={
        "settings": {"periods": 4, "period_label": "months", "default_rate": 500, "method": "single"},
        "items": [{"name": f"Bearing {i + 1:02d}", "current_use": a} for i, a in enumerate(BEARINGS)],
    })
    assert r.status_code == 200, r.text
    return model, fid, r.json()["forecast"]["expected"]


def test_a_refitted_model_is_said_once_with_the_last_figure(client):
    """SUP-RET-01: 2.78 on α 7,000 β 2.2; after the refit (α 6,000 β 2.6) 3.73, and the forecast
    says the model changed, from what to what, and the last figure."""
    from backend.services import models as ms

    client.act_as(A)
    model, fid, before = _bearings(client)
    assert before == pytest.approx(sum(1 - _sf(a + 2000, 7000, 2.2) / _sf(a, 7000, 2.2) for a in BEARINGS))
    assert round(before, 2) == 2.78
    # Opened again with nothing changed: no notice.
    assert "model_changed" not in client.get(f"/api/fleet/fleets/{fid}").json()["forecast"]

    ms.update_params(client.db, model.id, A, "weibull",
                     [{"name": "alpha", "value": 6000.0}, {"name": "beta", "value": 2.6}], "hours")

    f = client.get(f"/api/fleet/fleets/{fid}").json()["forecast"]
    assert round(f["expected"], 2) == 3.73
    change = f["model_changed"]
    assert change["was"]["params"] == [{"name": "alpha", "value": 7000.0}, {"name": "beta", "value": 2.2}]
    assert change["now"]["params"] == [{"name": "alpha", "value": 6000.0}, {"name": "beta", "value": 2.6}]
    assert change["last"]["expected"] == pytest.approx(before) and change["last"]["periods"] == 4
    assert change["since"]
    # Seen: the next view compares with this one.
    assert "model_changed" not in client.get(f"/api/fleet/fleets/{fid}").json()["forecast"]


def test_a_look_that_records_nothing_leaves_the_notice(client):
    from backend.services import fleet as fs
    from backend.services import models as ms
    from backend.services import workspace_changes as wc

    client.act_as(A)
    model, fid, _before = _bearings(client)
    ms.update_params(client.db, model.id, A, "weibull",
                     [{"name": "alpha", "value": 6000.0}, {"name": "beta", "value": 2.6}], "hours")
    fleet = fs.get_fleet(client.db, fid)
    forecast = fs.compute(client.db, fleet, [A])
    assert wc.seen_forecast(client.db, fleet, forecast, [A], record=False).get("model_changed")
    assert client.get(f"/api/fleet/fleets/{fid}").json()["forecast"].get("model_changed")


def test_a_figure_logged_before_fingerprints_says_only_that_it_changed(client):
    """A row from before models were fingerprinted: a refit logged since tells the change; what the
    model was isn't known, the last figure is."""
    from backend.services import models as ms

    client.act_as(A)
    model, fid, before = _bearings(client)
    client.db.fleet_forecasts.update_many({"fleet_id": fid}, {"$unset": {"model_key": "", "model": ""},
                                                              "$set": {"at": datetime.now(timezone.utc) - timedelta(days=7)}})
    ms.update_params(client.db, model.id, A, "weibull",
                     [{"name": "alpha", "value": 6000.0}, {"name": "beta", "value": 2.6}], "hours")
    change = client.get(f"/api/fleet/fleets/{fid}").json()["forecast"]["model_changed"]
    assert change["was"] is None and change["now"]["params"][0]["value"] == 6000.0
    assert change["last"]["expected"] == pytest.approx(before)


# ---- The list works nothing out (CAP-J07) ---------------------------------------------------

def test_the_list_shows_the_last_figure_without_working_it_out(client, monkeypatch):
    from backend.services import fleet as fs
    from backend.services import models as ms

    client.act_as(A)
    model, fid, before = _bearings(client)
    calls = []
    real = fs.compute
    monkeypatch.setattr(fs, "compute", lambda *a, **k: calls.append(a[1].id) or real(*a, **k))
    row = next(f for f in client.get("/api/fleet/fleets").json()["fleets"] if f["id"] == fid)
    assert fid not in calls
    assert row["forecast_status"] == "ok" and row["expected"] == pytest.approx(before) and row["figure_at"]
    assert "failures expected over 4 months" in row["headline"]

    # The model changed since: no figure until it's opened.
    ms.update_params(client.db, model.id, A, "weibull",
                     [{"name": "alpha", "value": 6000.0}, {"name": "beta", "value": 2.6}], "hours")
    row = next(f for f in client.get("/api/fleet/fleets").json()["fleets"] if f["id"] == fid)
    assert row["forecast_status"] == "pending" and row.get("expected") is None
    client.get(f"/api/fleet/fleets/{fid}")  # opening it works it out
    calls.clear()
    row = next(f for f in client.get("/api/fleet/fleets").json()["fleets"] if f["id"] == fid)
    assert row["forecast_status"] == "ok" and round(row["expected"], 2) == 3.73
    assert fid not in calls


def test_a_figure_just_worked_out_stays_in_the_list(client):
    """Saving the spares, or a new name, leaves the expected failures as they were: the list still has them."""
    client.act_as(A)
    model, fid, before = _bearings(client)
    row = lambda: next(f for f in client.get("/api/fleet/fleets").json()["fleets"] if f["id"] == fid)  # noqa: E731
    saved = client.get(f"/api/fleet/fleets/{fid}").json()
    spares = {**saved["settings"], "spares": {"lead_time": 1, "service_level": 0.95}}
    r = client.put(f"/api/fleet/fleets/{fid}/items", json={"settings": spares, "items": saved["items"]})
    assert r.status_code == 200 and r.json()["forecast"]["spares"]["status"] == "ok"
    assert row()["forecast_status"] == "ok" and row()["expected"] == pytest.approx(before)
    assert client.db.fleet_forecasts.count_documents({"fleet_id": fid}) == 1  # the same figure isn't logged twice
    assert client.patch(f"/api/fleet/fleets/{fid}", json={"name": "Bearings, renamed"}).status_code == 200
    assert row()["forecast_status"] == "ok" and row()["name"] == "Bearings, renamed"

    # A name changed while the figure was already out of date doesn't bring it back.
    client.db.fleets.update_one({"_id": fid}, {"$set": {"updated_at": datetime.now(timezone.utc) + timedelta(seconds=5)}})
    assert client.patch(f"/api/fleet/fleets/{fid}", json={"name": "Bearings again"}).status_code == 200
    assert row()["forecast_status"] == "pending"


def test_the_list_says_when_the_model_is_gone(client):
    client.act_as(A)
    model, fid, _before = _bearings(client)
    client.db.models.delete_one({"_id": model.id})
    row = next(f for f in client.get("/api/fleet/fleets").json()["fleets"] if f["id"] == fid)
    assert row["forecast_status"] == "stale"


# ---- A saved analysis on a changed model (NEW-J16), and where a model is used (ANA-RET-01) ---

def _seals(client):
    from backend.services import models as ms

    model = ms.import_model(client.db, A, "Seals", "weibull", "hours",
                            params=[{"name": "alpha", "value": 5200.0}, {"name": "beta", "value": 2.1}])
    r = client.post("/api/strategy/analyses", json={"name": "Seals replacement interval", "kind": "optimal_replacement",
                                                    "inputs": {"model_id": model.id, "distribution_id": "weibull",
                                                               "params": [{"name": "alpha", "value": 5200.0},
                                                                          {"name": "beta", "value": 2.1}],
                                                               "planned_cost": 300, "unplanned_cost": 2500}})
    assert r.status_code == 200, r.text
    return model, r.json()["id"]


def test_a_saved_analysis_says_when_its_model_changed(client):
    from backend.services import models as ms

    client.act_as(A)
    model, aid = _seals(client)
    assert "model_changed" not in client.get(f"/api/strategy/analyses/{aid}").json()
    ms.update_params(client.db, model.id, A, "weibull",
                     [{"name": "alpha", "value": 4000.0}, {"name": "beta", "value": 2.1}], "hours")
    change = client.get(f"/api/strategy/analyses/{aid}").json()["model_changed"]
    assert change["was"]["params"] == [{"name": "alpha", "value": 5200.0}, {"name": "beta", "value": 2.1}]
    assert change["now"]["params"][0] == {"name": "alpha", "value": 4000.0} and change["since"]
    # Its results stay as saved.
    assert client.get(f"/api/strategy/analyses/{aid}").json()["results"]


def test_a_model_page_lists_where_it_is_used_after_a_rename(client):
    client.act_as(A)
    model, aid = _seals(client)
    fid = client.post("/api/fleet/fleets", json={"name": "Seal fleet", "model_id": model.id}).json()["id"]
    client.db.rbds.insert_one({"_id": "r1", "name": "Hydraulic unit", "owner_id": A, "graph": {"nodes": [
        {"id": "n1", "data": {"label": "Supply hose", "model": {"modelId": model.id, "name": "Seals"}}},
        {"id": "n2", "data": {"label": "Return hose", "model": {"modelId": model.id}, "repair": {"model_id": "x"}}},
        {"id": "n3", "data": {"label": "Pump", "model": {"modelId": "other"}}}]}})
    client.db.rbds.insert_one({"_id": "r2", "name": "Not mine", "owner_id": "user-b", "graph": {"nodes": [
        {"id": "n1", "data": {"label": "Hose", "model": {"modelId": model.id}}}]}})
    client.db.models.update_one({"_id": model.id}, {"$set": {"name": "Line 2 seals"}})
    uses = client.get(f"/api/models/{model.id}/used-in").json()
    assert uses["rbds"] == [{"id": "r1", "name": "Hydraulic unit", "blocks": ["Supply hose", "Return hose"]}]
    assert uses["fleets"] == [{"id": fid, "name": "Seal fleet"}]
    assert uses["analyses"] == [{"id": aid, "name": "Seals replacement interval", "kind": "optimal_replacement"}]
    assert uses["positions"] is None  # no Reliafy Maintenance
    assert client.get("/api/models/nope/used-in").status_code == 404
