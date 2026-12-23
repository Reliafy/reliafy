"""Degradation models and tracked-item RUL predictions."""

import matplotlib

matplotlib.use("Agg")

import io
import json

import mongomock
import numpy as np
import pandas as pd
import pytest

from backend import degradation


@pytest.fixture()
def session(monkeypatch):
    from backend import db

    test_db = mongomock.MongoClient()["reliafy_test"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    yield test_db


A = "user-a"
B = "user-b"


def _deg_df(n_units: int = 6) -> pd.DataFrame:
    rng = np.random.default_rng(0)
    rows = []
    for u in range(n_units):
        slope = 0.02 + 0.004 * u
        for t in np.arange(1, 9) * 50.0:
            rows.append({"item": f"item-{u}", "hours": t, "wear": 1.0 + slope * t + rng.normal(0, 0.05)})
    return pd.DataFrame(rows)


def _deg_csv(n_units: int = 6) -> bytes:
    buf = io.StringIO()
    _deg_df(n_units).to_csv(buf, index=False)
    return buf.getvalue().encode()


MAPPING = {"i": "item", "x": "hours", "y": "wear"}


# ---- Fit wrapper ------------------------------------------------------------

def test_fit_payload_shape_and_json_safety():
    from backend import degradation

    payload, cache_id = degradation.fit(_deg_df(), MAPPING, 8.0, path="best", unit="hours", measurement_unit="mm")
    json.dumps(payload, allow_nan=False)  # raises if any NaN/inf leaked

    assert payload["n_units"] == 6
    assert payload["threshold"] == 8.0
    assert payload["path_model"]["id"] in degradation.PATH_MODELS
    assert payload["path_selection"][0]["aicc"] <= payload["path_selection"][-1]["aicc"]
    for u in payload["units"]:
        assert len(u["scatter"]["x"]) == 8
        assert len(u["line"]["x"]) == len(u["line"]["y"]) == 100
        assert u["pseudo_failure_time"] is None or u["pseudo_failure_time"] > 0
    assert payload["life_model"]["distribution_id"] == "weibull"
    assert degradation.get_live(cache_id) is not None


def test_fit_payload_carries_residuals_and_path_parameter_names():
    """Each reading's residual about its item's fitted path (the model page's
    scatter check) and the path's parameter names (its Data tab)."""
    from backend import degradation

    payload, cache_id = degradation.fit(_deg_df(), MAPPING, 8.0, path="linear", unit="hours")
    live = degradation.get_live(cache_id)
    assert payload["path_model"]["param_names"] == ["a", "b"]
    assert len(payload["path_param_mean"]) == len(payload["path_model"]["param_names"])
    for u in payload["units"]:
        x = np.asarray(u["scatter"]["x"])
        y = np.asarray(u["scatter"]["y"])
        r = np.asarray(u["residuals"], dtype=float)
        assert r.shape == y.shape
        np.testing.assert_allclose(r, y - live.path(x, u["id"]), atol=1e-9)
        # A least-squares line: each item's residuals sum to zero.
        assert abs(r.sum()) < 1e-8
    # The pooled scatter about the paths is the fit's measurement variance.
    allr = np.concatenate([u["residuals"] for u in payload["units"]])
    dof = len(allr) - 2 * payload["n_units"]
    assert payload["measurement_var"] == pytest.approx(float(allr @ allr) / dof, rel=1e-6)


def test_reliability_curves_shape_and_bounds():
    from backend import degradation

    _, cache_id = degradation.fit(_deg_df(), MAPPING, 8.0, path="linear")
    live = degradation.get_live(cache_id)

    curves = degradation.reliability_curves(live, alpha_ci=0.10)
    assert curves is not None
    json.dumps(curves, allow_nan=False)  # JSON-safe (no NaN/inf)
    assert curves["alpha_ci"] == 0.10
    assert len(curves["x"]) == len(curves["sf"]) == 200
    # sf is a survival curve: monotone non-increasing, within [0, 1].
    sf = [v for v in curves["sf"] if v is not None]
    assert all(0.0 <= v <= 1.0001 for v in sf)
    assert sf == sorted(sf, reverse=True)
    # Two-stage band brackets the point curve where all three are present.
    if "lower" in curves and "upper" in curves:
        for lo, s, hi in zip(curves["lower"], curves["sf"], curves["upper"]):
            if None in (lo, s, hi):
                continue
            assert lo <= s + 1e-9 and s <= hi + 1e-9


def test_fit_errors():
    from backend import degradation
    from backend.fitting import FitError

    with pytest.raises(FitError):  # one unit only
        degradation.fit(_deg_df(1), MAPPING, 8.0)
    with pytest.raises(FitError):  # bad mapping
        degradation.fit(_deg_df(), {"i": "item", "x": "hours", "y": "nope"}, 8.0)
    with pytest.raises(FitError):  # same column twice
        degradation.fit(_deg_df(), {"i": "item", "x": "hours", "y": "hours"}, 8.0)
    with pytest.raises(FitError):  # bad threshold
        degradation.fit(_deg_df(), MAPPING, float("nan"))


def test_predict_item_shapes_and_flat_case():
    from backend import degradation

    _, cache_id = degradation.fit(_deg_df(), MAPPING, 8.0, path="linear")
    live = degradation.get_live(cache_id)

    pred = degradation.predict_item(live, [50.0, 100.0, 150.0], [2.0, 3.1, 4.2])
    json.dumps(pred, allow_nan=False)
    assert pred["method"] == "bayesian"
    lo, hi = pred["failure_time_interval"]
    assert lo <= pred["failure_time"] <= hi
    assert 0.0 <= pred["prob_failed"] <= 1.0
    assert pred["projection"] and len(pred["projection"]["x"]) > 0

    # Flat (non-degrading) measurements: JSON-safe, carries never-fails signal.
    flat = degradation.predict_item(live, [50.0, 100.0, 150.0], [1.0, 1.0, 1.0])
    json.dumps(flat, allow_nan=False)
    assert flat["method"] in ("bayesian", "point")
    if flat["method"] == "bayesian":
        assert flat["prob_never_fails"] > 0


# ---- Service round trip -----------------------------------------------------

def test_save_refit_and_track(session):
    from backend.services import datasets as ds
    from backend.services import degradation as svc

    dataset = ds.create_dataset(session, "wear.csv", _deg_csv(), A)
    spec = {"mapping": MAPPING, "threshold": 8.0, "path": "linear",
            "distribution_id": "weibull", "population_method": "moments",
            "unit": "hours", "measurement_unit": "mm"}
    doc = svc.save_model(session, "Wear model", dataset, spec, A)
    assert doc.results["n_units"] == 6

    # Clear the live cache: creating an item must transparently re-fit.
    svc._LIVE.clear()
    item = svc.create_item(session, doc.id, "asset-1", [{"t": 50, "y": 2.0}, {"t": 100, "y": 3.1}, {"t": 150, "y": 4.2}], A)
    assert item.prediction["method"] in ("bayesian", "point")
    assert item.prediction["n_measurements"] == 3

    # Append advances the prediction; non-monotonic time is rejected.
    before = item.prediction["predicted_at"]
    item = svc.append_measurement(session, doc.id, item.id, 200.0, 5.2, A)
    assert item.prediction["n_measurements"] == 4
    assert item.prediction["predicted_at"] >= before
    from backend.fitting import FitError
    with pytest.raises(FitError):
        svc.append_measurement(session, doc.id, item.id, 100.0, 9.9, A)

    # Owner isolation.
    assert svc.get_model(session, doc.id, B) is None
    assert svc.get_item(session, doc.id, item.id, B) is None
    with pytest.raises(svc.ModelNotFound):
        svc.update_model(session, doc.id, B, name="hijack")

    # Delete cascades tracked items.
    svc.delete_model(session, doc.id, A)
    assert session.tracked_items.count_documents({}) == 0


# ---- API + caps ---------------------------------------------------------------

def _client(monkeypatch, test_db):
    from fastapi.testclient import TestClient

    from backend import config, db
    from backend.main import app

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    return TestClient(app), app


def test_api_flow_and_caps(monkeypatch):
    from backend import config
    from backend.auth import get_current_user

    test_db = mongomock.MongoClient()["reliafy_test"]
    client, app = _client(monkeypatch, test_db)
    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    monkeypatch.setattr(config, "FREE_MAX_DEGRADATION_MODELS", 1)
    monkeypatch.setattr(config, "FREE_MAX_TRACKED_ITEMS", 3)

    form = {"name": "Wear", "i": "item", "x": "hours", "y": "wear",
            "threshold": "8.0", "path": "linear"}
    try:
        app.dependency_overrides[get_current_user] = lambda: {"uid": A, "email": "a@x.com", "name": "A", "email_verified": True}

        # Preview fit.
        r = client.post("/api/degradation/fit", data={k: v for k, v in form.items() if k != "name"},
                        files={"file": ("wear.csv", _deg_csv(), "text/csv")})
        assert r.status_code == 200, r.text
        assert r.json()["results"]["n_units"] == 6

        # Save (1st: ok, 2nd: capped).
        r = client.post("/api/degradation/models", data=form,
                        files={"file": ("wear.csv", _deg_csv(), "text/csv")})
        assert r.status_code == 200, r.text
        model_id = r.json()["id"]

        # Reliability endpoint: refits on demand, honours the confidence level.
        rc = client.get(f"/api/degradation/models/{model_id}/reliability?confidence=0.80")
        assert rc.status_code == 200, rc.text
        curves = rc.json()
        assert curves["alpha_ci"] == pytest.approx(0.20)
        assert len(curves["x"]) == len(curves["sf"]) == 200
        assert client.get(
            f"/api/degradation/models/{model_id}/reliability?confidence=1.5"
        ).status_code == 422
        assert client.get(
            "/api/degradation/models/does-not-exist/reliability"
        ).status_code == 404

        # The day its times count from, so they can be read as dates: kept with the model, no figure touched.
        page = client.get(f"/api/degradation/models/{model_id}").json()
        assert page["time_zero"] == ""
        r = client.patch(f"/api/degradation/models/{model_id}", json={"time_zero": "2012-03-05"})
        assert r.json()["time_zero"] == "2012-03-05" and r.json()["name"] == "Wear"
        now = client.get(f"/api/degradation/models/{model_id}").json()
        assert now["time_zero"] == "2012-03-05" and now["results"] == page["results"]
        assert now["figures_changed_at"] == page["figures_changed_at"]
        assert client.patch(f"/api/degradation/models/{model_id}", json={"time_zero": "soon"}).status_code == 422
        assert client.patch(f"/api/degradation/models/{model_id}", json={}).status_code == 422
        assert client.patch(f"/api/degradation/models/{model_id}", json={"name": "Wear"}).json()["time_zero"] == "2012-03-05"

        # Each item's chance of having got there by a time.
        got = client.get(f"/api/degradation/models/{model_id}/reached?by=1e9").json()
        assert got["any"] == pytest.approx(1.0) and len(got["items"]) == 6
        assert client.get(f"/api/degradation/models/{model_id}/reached?by=nan").status_code == 422
        assert client.get("/api/degradation/models/does-not-exist/reached?by=5").status_code == 404

        r2 = client.post("/api/degradation/models", data={**form, "name": "Wear 2"},
                         files={"file": ("wear2.csv", _deg_csv(5), "text/csv")})
        assert r2.status_code == 402 and r2.json()["code"] == "cap"

        # Items: 3 ok, 4th capped.
        for n in range(3):
            r = client.post(f"/api/degradation/models/{model_id}/items",
                            json={"name": f"asset-{n}", "measurements": [{"t": 50, "y": 2.0}, {"t": 100, "y": 3.0}]})
            assert r.status_code == 200, r.text
            assert r.json()["prediction"]["method"] in ("bayesian", "point")
        r = client.post(f"/api/degradation/models/{model_id}/items",
                        json={"name": "asset-3", "measurements": [{"t": 50, "y": 2.0}]})
        assert r.status_code == 402 and r.json()["code"] == "cap"

        # Admin bypasses both caps.
        monkeypatch.setattr(config, "ADMIN_EMAILS", {"a@x.com"})
        r = client.post(f"/api/degradation/models/{model_id}/items",
                        json={"name": "asset-admin", "measurements": [{"t": 50, "y": 2.0}]})
        assert r.status_code == 200

        # Detail includes items; measurement append updates prediction.
        detail = client.get(f"/api/degradation/models/{model_id}").json()
        assert len(detail["items"]) == 4
        item_id = detail["items"][-1]["id"]
        r = client.post(f"/api/degradation/models/{model_id}/items/{item_id}/measurements",
                        json={"t": 150.0, "y": 4.1})
        assert r.status_code == 200 and r.json()["n_measurements"] == 3

        # usage_summary carries the new keys.
        monkeypatch.setattr(config, "ADMIN_EMAILS", set())
        bill = client.get("/api/billing").json()
        assert bill["caps"]["degradation_models"] == 1
        assert bill["usage"]["tracked_items"] == 4

        # Other user sees nothing.
        app.dependency_overrides[get_current_user] = lambda: {"uid": B, "email": "b@x.com", "name": "B", "email_verified": True}
        assert client.get(f"/api/degradation/models/{model_id}").status_code == 404
        assert client.get("/api/degradation/models").json()["models"] == []
    finally:
        app.dependency_overrides.clear()


# ---- Samples ------------------------------------------------------------------

def test_degradation_samples_seed_and_are_read_only(session, monkeypatch):
    from backend.auth import get_current_user
    from backend.services import samples

    samples.seed_samples(session)
    samples.seed_samples(session)  # idempotent

    assert session.degradation_models.count_documents({}) == len(samples.SAMPLE_DEGRADATION_MODELS)
    doc = session.degradation_models.find_one({"_id": "sample-deg-brake-wear"})
    assert all("residuals" in u for u in doc["results"]["units"])
    # An older seed (no residuals) is refitted once to gain them.
    session.degradation_models.update_one(
        {"_id": "sample-deg-brake-wear"},
        {"$unset": {f"results.units.{k}.residuals": "" for k in range(len(doc["results"]["units"]))}},
    )
    samples.seed_samples(session)
    doc = session.degradation_models.find_one({"_id": "sample-deg-brake-wear"})
    assert all("residuals" in u for u in doc["results"]["units"])
    assert session.degradation_models.count_documents({}) == len(samples.SAMPLE_DEGRADATION_MODELS)
    assert session.tracked_items.count_documents({}) == len(samples.SAMPLE_TRACKED_ITEMS)
    item = session.tracked_items.find_one({"_id": "sample-item-truck-07"})
    assert item["prediction"]["method"] in ("bayesian", "point")

    from backend import config
    from backend.main import app
    from fastapi.testclient import TestClient
    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    client = TestClient(app)
    try:
        app.dependency_overrides[get_current_user] = lambda: {"uid": A, "email": "a@x.com", "name": "A", "email_verified": True}
        models = client.get("/api/degradation/models").json()["models"]
        assert any(m["id"] == "sample-deg-brake-wear" and m["is_sample"] for m in models)

        detail = client.get("/api/degradation/models/sample-deg-brake-wear").json()
        assert len(detail["items"]) == 2

        # Sample items are read-only; users can register their own on the model.
        r = client.post("/api/degradation/models/sample-deg-brake-wear/items/sample-item-truck-07/measurements",
                        json={"t": 3000.0, "y": 5.0})
        assert r.status_code == 403
        r = client.post("/api/degradation/models/sample-deg-brake-wear/items",
                        json={"name": "my pad", "measurements": [{"t": 500, "y": 1.0}, {"t": 1500, "y": 2.2}]})
        assert r.status_code == 200
        assert r.json()["prediction"]["method"] in ("bayesian", "point")

        # "Deleting" the sample model hides it for this user only.
        assert client.delete("/api/degradation/models/sample-deg-brake-wear").json()["ok"] is True
        assert client.get("/api/degradation/models/sample-deg-brake-wear").status_code == 404
        app.dependency_overrides[get_current_user] = lambda: {"uid": B, "email": "b@x.com", "name": "B", "email_verified": True}
        assert client.get("/api/degradation/models/sample-deg-brake-wear").status_code == 200
    finally:
        app.dependency_overrides.clear()


# ---- Wizard: distinct item ids over every row ------------------------------------

def test_preview_counts_distinct_values_over_every_row():
    """The sample shows only the first item; ``n_unique`` counts all six."""
    from backend.fitting import preview

    p = preview(_deg_csv(), rows=5, distinct=True)
    assert {row[0] for row in p["preview"]} == {"item-0"}
    assert p["n_unique"][p["columns"].index("item")] == 6
    assert p["n_unique"][p["columns"].index("hours")] == 8
    # Opt-in: other callers (the MCP tools, the agent) keep the old shape.
    assert "n_unique" not in preview(_deg_csv(), rows=5)


def test_columns_and_dataset_detail_carry_distinct_counts(monkeypatch):
    from backend.auth import get_current_user

    test_db = mongomock.MongoClient()["reliafy_test"]
    client, app = _client(monkeypatch, test_db)
    try:
        app.dependency_overrides[get_current_user] = lambda: {"uid": A, "email": "a@x.com", "name": "A", "email_verified": True}
        r = client.post("/api/columns", files={"file": ("wear.csv", _deg_csv(4), "text/csv")})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["n_unique"][body["columns"].index("item")] == 4

        r = client.post("/api/datasets", files={"file": ("wear.csv", _deg_csv(3), "text/csv")})
        assert r.status_code == 200, r.text
        detail = client.get(f"/api/datasets/{r.json()['id']}").json()
        assert detail["n_unique"][detail["preview_columns"].index("item")] == 3
    finally:
        app.dependency_overrides.clear()


# ---- A lognormal life's band in its far left tail --------------------------------

def _pad_wear(seed: int = 2) -> pd.DataFrame:
    """Brake pads worn linearly from 12 mm, each at a lognormal rate (median
    9 mm per 50,000 km, sigma 0.25), read every 5,000 km with 0.15 mm noise
    until under 3 mm. Seed 2's lognormal fit has rounding noise in the raw
    band where the reliability is within 1e-13 of 1."""
    rng = np.random.default_rng(seed)
    rows = []
    for u in range(15):
        rate = 9.0 / 50000 * np.exp(rng.normal(0, 0.25))
        for km in range(0, 200001, 5000):
            y = 12 - rate * km + rng.normal(0, 0.15)
            rows.append({"pad": f"P{u}", "km": km, "mm": round(y, 2)})
            if y < 3:
                break
    return pd.DataFrame(rows)


def _time_at(x, y, r):
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    i = int(np.argmax(y <= r))
    return x[i - 1] + (r - y[i - 1]) * (x[i] - x[i - 1]) / (y[i] - y[i - 1])


def test_lognormal_band_has_no_spike_and_matches_an_independent_bound():
    import surpyval as sp
    from scipy.stats import norm

    from backend import degradation

    payload, cache_id = degradation.fit(
        _pad_wear(), {"i": "pad", "x": "km", "y": "mm"}, 3.0,
        path="linear", distribution_id="lognormal", population_method="reml", unit="km",
    )
    curves = payload["life_model"]["curves"]
    x = np.asarray(curves["x"], dtype=float)
    live = degradation.get_live(cache_id)
    raw = np.asarray(live.cb(x, on="sf", alpha_ci=0.1, bound="two-sided"), dtype=float)[:, 0]
    # SurPyval 0.26's raw band dipped (to ~0) near the curve's start: what made
    # the Calculator read "90% band 6,000-41,900 km". 0.27's doesn't; the app's
    # band below holds either way.
    assert np.nanmin(raw[:60]) > 0.5
    for key in ("lower", "upper", "life_lower"):
        v = np.asarray(curves[key], dtype=float)
        assert np.all(np.diff(v) <= 1e-12), key  # never rises with distance

    # Independent: a lognormal fitted to the crossing distances alone, with
    # delta-method bounds on log B-life. The app's two-stage band also carries
    # the paths' uncertainty, so it may sit a little lower, never far lower.
    ln = sp.LogNormal.fit(np.asarray(live.pseudo_failure_times), c=np.asarray(live.c))
    mu, s = ln.params
    for q in (0.01, 0.10):
        zp = norm.ppf(q)
        g = np.array([1.0, zp])
        se = float(np.sqrt(g @ ln.hess_inv @ g))
        one_sided = np.exp(mu + zp * s - norm.ppf(0.90) * se)
        band_low = np.exp(mu + zp * s - norm.ppf(0.95) * se)
        app_one = _time_at(x, curves["life_lower"], 1 - q)
        app_band = _time_at(x, curves["lower"], 1 - q)
        assert 0.85 * one_sided < app_one < 1.02 * one_sided, (q, app_one, one_sided)
        assert 0.85 * band_low < app_band < 1.02 * band_low, (q, app_band, band_low)


def test_saved_model_header_curves_recomputed_on_read(session):
    """A model saved before the 90% one-sided curve (or with the old spiky
    band) is read back with its curves worked out afresh."""
    from backend import degradation as degradation_fit
    from backend.services import degradation as svc
    from backend.services import datasets as datasets_service

    ds = datasets_service.create_dataset(session, "wear", _deg_csv(), owner_id=A)
    spec = {"mapping": MAPPING, "threshold": 8.0, "path": "linear", "distribution_id": "weibull",
            "population_method": "moments", "unit": "hours", "measurement_unit": "mm"}
    doc = svc.save_model(session, "old", ds, spec, A)
    stale = dict(doc.results)
    lm = dict(stale["life_model"])
    lm["curves"] = {k: v for k, v in lm["curves"].items() if k not in ("life_lower", "life_level")}
    lm["curves"]["alpha_ci"] = 0.05
    session["degradation_models"].update_one({"_id": doc.id}, {"$set": {"results.life_model": lm}})
    fresh = svc.current_results(session, svc.get_model(session, doc.id, A), A)
    c = fresh["life_model"]["curves"]
    assert c["life_level"] == pytest.approx(0.9)
    assert c["alpha_ci"] == pytest.approx(degradation_fit._DEFAULT_ALPHA)
    assert "life_lower" in c


def test_induced_life_axis_stops_near_the_lives_not_at_the_slowest_path():
    """Linear wear whose drawn rates come near zero: the induced life's 99th
    percentile is ~100x its median. The chart's axis stops near the lives
    (and says what share crosses later), not out at millions of km."""
    from backend import degradation, degradation_induced

    _, cache_id = degradation.fit(_pad_wear(), {"i": "pad", "x": "km", "y": "mm"}, 3.0, path="linear", unit="km")
    live = degradation.get_live(cache_id)
    out = degradation_induced.induced_life(live)
    end = out["curve"]["x"][-1]
    assert end <= 1.2 * max(out["b10"], 1) * 10  # well within an order of magnitude of the lives
    assert end < 1.5 * max(float(live.life_model.qf(0.99)), float(live.induced_life(n_samples=10_000, random_state=0).qf(0.95)))
    assert end > out["median"]
    if "beyond" in out["curve"]:
        assert 0 < out["curve"]["beyond"] < 0.2


def _curving_walls() -> pd.DataFrame:
    """Walls thinning ever more slowly (12 − a·t + 0.09·t², readings from t = 0): a quadratic fits best
    by AICc, but for the two slowest items its path turns back up before reaching 8 mm (CMA-J01)."""
    rng = np.random.default_rng(3)
    rows = []
    for u in range(6):
        a = 0.9 + 0.25 * u
        for t in np.arange(0, 5.5, 0.5):
            rows.append({"t": t, "y": 12 - a * t + 0.09 * t * t + rng.normal(0, 0.04), "i": f"S{u}"})
    return pd.DataFrame(rows)


def test_best_leaves_out_a_path_that_turns_back_and_names_unfitted_shapes():
    """CMA-J01/J03/J06: Best picked a quadratic that turns back, so items "never" reach the limit; and the
    shapes SurPyval couldn't fit (not defined at t = 0) came through as null and were ranked as 0."""
    import warnings

    from backend import degradation as d

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        p, _ = d.fit(_curving_walls(), {"x": "t", "y": "y", "i": "i"}, 8.0, path="best", unit="years")
    sel = {r["id"]: r for r in p["path_selection"]}
    assert sel["quadratic"]["aicc"] < sel["offset-exponential"]["aicc"]  # the quadratic is lowest by AICc …
    choice = p["path_choice"]
    assert [x["id"] for x in choice["left_out"]] == ["quadratic"]  # … but turns back, so it's left out
    assert "S0" in choice["left_out"][0]["items"]
    assert p["path_model"]["id"] == "offset-exponential"  # the next lowest that keeps heading to 8 mm
    assert sel["power"]["aicc"] is None
    assert sel["power"]["not_fitted"] == "not defined at time 0, and there are readings there"
    # The check itself: the quadratic's slow items turn back; the shape used has none that do.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from surpyval.degradation import DegradationAnalysis
        df = _curving_walls()
        q = DegradationAnalysis.fit(df["t"].to_numpy(float), df["y"].to_numpy(float), df["i"].to_numpy(),
                                    threshold=8.0, path="quadratic")
    assert "S0" in d._turns_back(q)


def _linear_wear(spread, noise, seed=3):
    """Twelve items wearing from 12 towards 8 at 0.25 a year (each its own rate, ``spread`` apart),
    read at 4, 8 and 12 years with gauge noise ``noise``."""
    rng = np.random.default_rng(seed)
    rows = []
    for k in range(12):
        b = 0.25 + spread * rng.standard_normal()
        for t in (4, 8, 12):
            rows.append((f"U{k}", t, 12 - b * t + noise * rng.standard_normal()))
    return pd.DataFrame(rows, columns=["unit", "t", "y"])


def test_the_chance_an_item_has_reached_the_threshold_by_a_time():
    """From the same spread of paths as its best estimate and bound: a half at the first, a tenth at the second."""
    m = {"i": "unit", "x": "t", "y": "y"}
    payload, cid = degradation.fit(_linear_wear(0.05, 0.1), m, 8.0, path="linear")
    model = degradation.get_live(cid)
    first = payload["units"][0]
    at = lambda by: {x["id"]: x["chance"] for x in degradation.reached_by(model, by)["items"]}  # noqa: E731
    assert at(first["ahead"]["time"])[first["id"]] == pytest.approx(0.5, abs=0.02)
    assert at(first["ahead"]["lower"])[first["id"]] == pytest.approx(0.1, abs=0.02)
    out = degradation.reached_by(model, 14.0)
    none = 1.0
    for x in out["items"]:
        none *= 1 - x["chance"]
    assert out["any"] == pytest.approx(1 - none) and max(x["chance"] for x in out["items"]) <= out["any"] <= 1
    # With one item alone in having any chance, that at least one has is its own, not a rounding error under it.
    alone = degradation.reached_by(model, first["ahead"]["lower"] * 0.94)
    assert alone["any"] >= max(x["chance"] for x in alone["items"])
    # For a straight path the chance is known exactly: that its line at that time is past the threshold.
    mask = model.i == first["id"]
    pred = model.predict_rul(model.x[mask], model.y[mask], random_state=0)
    by = first["ahead"]["lower"]
    j = np.array([1.0, by])
    z = (8.0 - j @ pred.posterior_mean) / np.sqrt(j @ pred.posterior_cov @ j)
    from scipy.stats import norm

    assert at(by)[first["id"]] == pytest.approx(norm.cdf(z), abs=0.01)
    # Two readings each leave no scatter to work a chance from.
    two = _linear_wear(0.05, 0.1)
    _, cid = degradation.fit(two[two["t"] < 12], m, 8.0, path="linear")
    none = degradation.reached_by(degradation.get_live(cid), 14.0)
    assert none["any"] is None and all(x["chance"] is None for x in none["items"])


@pytest.mark.parametrize("column, day", [
    ("Years since 2012", "2012-01-01"), ("Days since 5 Mar 2012", "2012-03-05"), ("Years since 2012 (2)", "2012-01-01"),
    ("Days since the failure before", ""), ("years_in_service", "")])
def test_ages_worked_out_from_one_start_say_which_day_they_count_from(column, day):
    from backend.schema import DegradationModelDoc
    from backend.services import degradation as svc

    doc = DegradationModelDoc(id="m", name="Walls", owner_id=A, dataset_id="d", spec={"mapping": {"x": column}})
    assert svc.time_zero(doc) == day
    doc.spec["time_zero"] = ""  # cleared by hand: it stays cleared
    assert svc.time_zero(doc) == ""


def test_covariance_on_its_boundary_marks_the_life_bounds_unreliable():
    """CMA-J08: when the gauge noise swamps the between-item scatter, SurPyval clips the
    between-unit covariance (moments) or finds it singular (REML) and warns that the bounds drawn
    from it are unreliable. The results carry that caveat; a well-determined fit doesn't."""
    mapping = {"i": "unit", "x": "t", "y": "y"}
    clean, _ = degradation.fit(_linear_wear(0.05, 0.01), mapping, 8.0, path="linear")
    assert "bounds_caveat" not in clean
    for method in ("moments", "reml"):
        noisy, _ = degradation.fit(_linear_wear(0.0, 0.3), mapping, 8.0, path="linear", population_method=method)
        assert noisy["bounds_caveat"] == degradation.BOUNDS_CAVEAT
        assert "unreliable" in noisy["bounds_caveat"]


def test_readings_moving_against_the_wear_are_named():
    """CMA-J08: a wall that reads thicker at a later survey (12.0 then 12.1) moves against the wear
    towards 8; the items doing so are named. Rising wear (towards a limit above) is read the other way."""
    rows = []
    for k, (a, b, c) in enumerate([(12.0, 11.0, 10.0), (12.0, 12.1, 10.9), (11.9, 11.2, 10.4), (12.1, 11.0, 11.05)]):
        rows += [(f"S{k}", 4, a), (f"S{k}", 8, b), (f"S{k}", 12, c)]
    df = pd.DataFrame(rows, columns=["unit", "t", "y"])
    payload, _ = degradation.fit(df, {"i": "unit", "x": "t", "y": "y"}, 8.0, path="linear")
    assert payload["against_wear"] == ["S1", "S3"]
    up = df.assign(y=24 - df["y"])  # the same readings mirrored: wear rising from 12 towards 16
    payload, _ = degradation.fit(up, {"i": "unit", "x": "t", "y": "y"}, 16.0, path="linear")
    assert payload["against_wear"] == ["S1", "S3"]


def _walls() -> pd.DataFrame:
    """Four walls thinning towards 8 mm; S1's and S3's second survey reads too thick."""
    rows = []
    for k, (a, b, c) in enumerate([(12.0, 11.0, 10.0), (12.0, 12.3, 10.1), (11.9, 11.2, 10.4), (12.1, 12.4, 10.2)]):
        rows += [(4, f"S{k}", a), (8, f"S{k}", b), (12, f"S{k}", c)]
    return pd.DataFrame(rows, columns=["t", "unit", "y"]).sort_values(["t", "unit"])


def test_the_readings_say_which_way_they_go_and_which_move_away():
    """Laid out a survey at a time, so the first rows are all one date: the direction is from every item's
    first and last reading, not from the rows at the top."""
    m = {"i": "unit", "x": "t", "y": "y"}
    out = degradation.readings_check(_walls(), m)
    assert out["direction"] == "falls" and out["n_items"] == 4 and out["n_readings"] == 12
    assert out["moving_away"] == [
        {"item": "S1", "time": 8.0, "value": 12.3, "near_time": 4.0, "near_value": 12.0},
        {"item": "S3", "time": 8.0, "value": 12.4, "near_time": 4.0, "near_value": 12.1}]
    up = degradation.readings_check(_walls().assign(y=lambda d: 24 - d["y"]), m)
    assert up["direction"] == "rises" and [r["item"] for r in up["moving_away"]] == ["S1", "S3"]
    # One bad first reading is the one named, not the three good ones after it.
    odd = pd.DataFrame({"unit": ["A"] * 4, "t": [1, 2, 3, 4], "y": [9.0, 12.0, 11.0, 8.5]})
    assert degradation.readings_check(odd, m)["moving_away"] == [
        {"item": "A", "time": 1.0, "value": 9.0, "near_time": 2.0, "near_value": 12.0}]
    # Level readings tell no direction; a gauge's scatter is counted, not listed.
    assert degradation.readings_check(odd.assign(y=5.0), m) == {
        "direction": None, "n_items": 1, "n_readings": 4, "n_moving_away": 0, "moving_away": []}
    rng = np.random.default_rng(1)
    noisy = pd.DataFrame({"unit": "A", "t": np.arange(400.0), "y": rng.normal(0, 1, 400) - np.arange(400) / 200})
    noisy = degradation.readings_check(noisy, m)
    assert noisy["n_moving_away"] > 60 and noisy["moving_away"] == []
    # With two readings each, an item can't be fitted without the one that moves away: it's marked.
    two = degradation.readings_check(_walls()[lambda d: d["t"] < 12], m, "falls")["moving_away"]
    assert [(r["item"], r.get("needed")) for r in two] == [("S1", True), ("S3", True)]


def test_a_fit_can_leave_readings_out_and_the_dataset_keeps_them(session):
    from backend.services import datasets as datasets_service
    from backend.services import degradation as service
    from backend.services import degradation_export

    df, m = _walls(), {"i": "unit", "x": "t", "y": "y"}
    out = [{"item": r["item"], "time": r["time"], "value": r["value"]}
           for r in degradation.readings_check(df, m)["moving_away"]]
    payload, _ = degradation.fit(df, m, 8.0, path="linear", leave_out=out)
    assert payload["n_measurements"] == 10 and payload["left_out"] == out and "against_wear" not in payload
    # As though the two rows weren't in the file.
    rows = df[~((df["t"] == 8) & df["unit"].isin(["S1", "S3"]))]
    same, _ = degradation.fit(rows, m, 8.0, path="linear")
    assert payload["life_model"] == same["life_model"] and payload["units"] == same["units"]
    # Left with one reading, an item has no path: it's named.
    with pytest.raises(degradation.FitError, match="With only one: S1."):
        degradation.fit(df[df["t"] < 12], m, 8.0, leave_out=out[:1])
    with pytest.raises(degradation.FitError, match="With only one: S1."):
        degradation.fit(df[df["t"] < 12], m, 8.0, path="linear", leave_out=out[:1])
    with pytest.raises(degradation.FitError, match="isn't in the data: S1 at 9"):
        degradation.fit(df, m, 8.0, path="linear", leave_out=[{"item": "S1", "time": 9, "value": 12.3}])

    ds = datasets_service.create_dataset(session, "walls.csv", df.to_csv(index=False).encode(), A)
    doc = service.save_model(session, "Walls", ds, {"mapping": m, "threshold": 8.0, "path": "linear",
                                                    "leave_out": out}, A)
    assert doc.results["n_measurements"] == 10 and ds.n_rows == 12
    # Fitted again from the dataset, and in the downloaded script, without them too.
    assert len(service._refit(session, doc).x) == 10
    assert len(degradation_export.readings(session, doc)) == 10


def test_the_form_asks_for_the_readings_then_saves_without_some(monkeypatch):
    from backend.auth import get_current_user

    client, app = _client(monkeypatch, mongomock.MongoClient()["reliafy_test"])
    try:
        app.dependency_overrides[get_current_user] = lambda: {"uid": A, "email": "a@x.com", "name": "A",
                                                              "email_verified": True}
        r = client.post("/api/datasets", files={"file": ("walls.csv", _walls().to_csv(index=False), "text/csv")})
        assert r.status_code == 200, r.text
        ask = {"dataset_id": r.json()["id"], "i": "unit", "x": "t", "y": "y"}
        look = client.get("/api/degradation/readings", params=ask).json()
        assert look["direction"] == "falls" and [q["item"] for q in look["moving_away"]] == ["S1", "S3"]
        other = client.get("/api/degradation/readings", params={**ask, "direction": "rises"}).json()
        assert other["direction"] == "rises" and other["n_moving_away"] > 2
        assert client.get("/api/degradation/readings", params={**ask, "y": "nope"}).status_code == 422
        assert client.get("/api/degradation/readings", params={**ask, "dataset_id": "nope"}).status_code == 422
        form = {**ask, "name": "Walls", "threshold": "8", "path": "linear"}
        saved = client.post("/api/degradation/models", data={**form, "leave_out": json.dumps(look["moving_away"])}).json()
        assert [q["item"] for q in saved["results"]["left_out"]] == ["S1", "S3"]
        assert saved["results"]["n_measurements"] == 10
        assert client.post("/api/degradation/models", data={**form, "leave_out": "S1"}).status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_two_readings_an_item_fall_back_to_a_straight_line():
    """The default choice of path can't score any shape on two readings an item: it fits a straight line and says
    why, and with no scatter to work from there is a point for each item and no range."""
    df = _linear_wear(0.05, 0.1)
    two = df[df.t < 12]
    payload, _ = degradation.fit(two, {"i": "unit", "x": "t", "y": "y"}, 8.0)
    assert payload["path_model"]["id"] == "linear" and payload["path_choice"]["too_few"] == 2
    assert all(u["ahead"] is None for u in payload["units"])
    with pytest.raises(degradation.FitError):  # one reading each: no path at all
        degradation.fit(df[df.t < 8], {"i": "unit", "x": "t", "y": "y"}, 8.0)


def test_each_fitted_item_has_its_own_crossing_with_a_lower_bound():
    """The items the model was fitted to have what a tracked item has: the same prediction from their readings."""
    df = _linear_wear(0.05, 0.05)
    payload, cache_id = degradation.fit(df, {"i": "unit", "x": "t", "y": "y"}, 8.0, path="linear")
    live = degradation.get_live(cache_id)
    for u in payload["units"][:3]:
        p = degradation.predict_item(live, u["scatter"]["x"], u["scatter"]["y"])
        assert u["ahead"]["time"] == pytest.approx(p["failure_time"], rel=1e-9)
        assert u["ahead"]["lower"] == pytest.approx(p["failure_time_interval"][0], rel=1e-9)
        assert u["ahead"]["lower"] < u["ahead"]["time"] and u["ahead"]["level"] == pytest.approx(0.9)


def test_every_fitted_item_is_tracked_in_one_step(monkeypatch):
    """The items a model was fitted to, registered at once with their readings; asked again, only the new ones."""
    from backend import config
    from backend.auth import get_current_user

    client, app = _client(monkeypatch, mongomock.MongoClient()["reliafy_test_track"])
    app.dependency_overrides[get_current_user] = lambda: {"uid": "u-track", "email": "a@x.com", "name": "A",
                                                          "email_verified": True}
    try:
        _track_every_item(client, monkeypatch, config)
    finally:
        app.dependency_overrides.clear()


def _track_every_item(client, monkeypatch, config):
    csv_text = _linear_wear(0.05, 0.05).to_csv(index=False)
    model = client.post("/api/degradation/models", data={"name": "Wall loss", "i": "unit", "x": "t", "y": "y",
                                                         "threshold": "8", "path": "linear", "unit": "Years"},
                        files={"file": ("walls.csv", csv_text, "text/csv")}).json()
    fleet = client.post("/api/fleet/tracked", json={"name": "Circuit 7", "model_id": model["id"]}).json()
    url = f"/api/degradation/models/{model['id']}/items/from-readings"
    first = client.post(f"/api/degradation/models/{model['id']}/items",
                        json={"name": "U3", "measurements": [{"t": 4, "y": 11}], "fleet_id": fleet["id"]})
    assert first.status_code == 200
    assert client.post(url, json={"fleet_id": fleet["id"]}).json() == {"added": 11}
    items = client.get(f"/api/fleet/tracked/{fleet['id']}").json()["items"]
    assert sorted(i["name"] for i in items) == sorted(f"U{k}" for k in range(12))
    assert next(i for i in items if i["name"] == "U5")["n_measurements"] == 3
    assert client.post(url, json={"fleet_id": fleet["id"]}).json() == {"added": 0}
    assert client.post(url, json={"fleet_id": "nope"}).status_code == 404
    # On a plan with room for fewer, none are saved, and it says how many fit.
    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    monkeypatch.setattr(config, "FREE_MAX_TRACKED_ITEMS", 15)
    other = client.post("/api/fleet/tracked", json={"name": "Circuit 8", "model_id": model["id"]}).json()
    full = client.post(url, json={"fleet_id": other["id"]})
    assert full.status_code == 402 and "only 3 more fit" in full.json()["detail"]
    assert client.get(f"/api/fleet/tracked/{other['id']}").json()["items"] == []
