"""The Calculator gives the same answer whichever worker process serves it.

With several uvicorn workers, the request after a fit can reach a process
that didn't fit the model and has nothing in memory. Each test fits, empties
the in-memory stores (as another worker's would be) and asks again:

- an unsaved fit (``/api/fit``) comes back from ``live_fits``, only for the
  account that fitted it;
- saved models (non-repairable, repairable, accelerated life, degradation)
  come back from their saved document, as before;
- a saved model another worker has since changed is rebuilt, not served stale.
"""

import io

import mongomock
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from backend import alt as alt_fit
from backend import degradation as degradation_fit
from backend import fitting
from backend import recurrent as recurrent_fit
from backend.services import alt as alt_service
from backend.services import degradation as degradation_service
from backend.services import models as models_service
from backend.services import recurrent as recurrent_service

OWNER, OTHER = "user-a", "user-b"


@pytest.fixture()
def env(monkeypatch):
    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app

    test_db = mongomock.MongoClient()["reliafy_test"]
    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    who = {"uid": OWNER}
    app.dependency_overrides[get_current_user] = lambda: {"uid": who["uid"], "email": f"{who['uid']}@x.org",
                                                          "name": who["uid"], "email_verified": True}
    try:
        yield TestClient(app), test_db, who
    finally:
        app.dependency_overrides.clear()


def _another_worker():
    """Empty every in-memory model store, as in a process that fitted nothing."""
    fitting._MODEL_STORE.clear()
    for store in (recurrent_fit._STORE, alt_fit._STORE, degradation_fit._DEG_STORE,
                  models_service._LIVE, models_service._LIVE_AT, recurrent_service._LIVE,
                  alt_service._LIVE, degradation_service._LIVE, recurrent_service._CURRENT):
        store.clear()


def _seals_csv() -> bytes:
    rng = np.random.default_rng(7)
    temp = np.repeat([60.0, 80.0, 100.0], 12)
    load = np.tile([0.5, 0.7, 0.9], 12)
    hours = 4000 * np.exp(-0.04 * (temp - 60) - 2.0 * (load - 0.5)) * rng.weibull(2.5, size=36)
    df = pd.DataFrame({"hours": hours.round(1), "censored": 0, "temp_C": temp, "load": load})
    return df.to_csv(index=False).encode()


def _calculator(client, fns: dict) -> dict:
    values = {"temp_C": 80, "load": 0.6}
    out = {
        "evaluate": client.post(f"{fns['evaluate_path']}?at=1000&at=2500", json=values),
        "confidence": client.post(f"{fns['confidence_path']}?at=1000", json={"values": values}),
        "life": client.post(fns["life_path"], json={"values": values, "reliability": [0.9]}),
        "residuals": client.get(fns["residuals_path"]),
    }
    return {k: (r.status_code, r.json()) for k, r in out.items()}


def test_an_unsaved_regression_fit_answers_from_any_worker(env):
    client, db, who = env
    r = client.post("/api/fit/weibull_ph", data={"x": "hours", "c": "censored", "z": ["temp_C", "load"],
                                                 "unit": "hours"},
                    files={"file": ("seals.csv", _seals_csv(), "text/csv")})
    assert r.status_code == 200, r.text
    fns = r.json()["functions"]
    first = _calculator(client, fns)
    assert all(status == 200 for status, _ in first.values()), first
    assert first["residuals"][1]["available"] is True
    shared = db.live_fits.find_one({"_id": fns["model_id"]})
    assert shared["owner"] == OWNER and shared["expires_at"] > shared["created_at"]

    _another_worker()
    assert _calculator(client, fns) == first

    # Never to another account, from memory or from the shared copy.
    _another_worker()
    who["uid"] = OTHER
    assert client.post(fns["evaluate_path"], json={}).status_code == 404
    assert client.get(fns["residuals_path"]).status_code == 404
    who["uid"] = OWNER
    assert client.post(fns["evaluate_path"], json={}).status_code == 200


def test_an_expired_or_unknown_unsaved_fit_still_says_refit(env):
    client, db, _ = env
    r = client.post("/api/fit/weibull", data={"x": "hours", "c": "censored", "unit": "hours"},
                    files={"file": ("seals.csv", _seals_csv(), "text/csv")})
    fns = r.json()["functions"]
    db.live_fits.update_one({"_id": fns["model_id"]}, {"$set": {"expires_at": pd.Timestamp("2000-01-01")}})
    _another_worker()
    r = client.post(fns["evaluate_path"], json={})
    assert r.status_code == 404 and "re-fit" in r.json()["detail"]
    assert client.post("/api/evaluate/nope", json={}).status_code == 404


def test_a_saved_non_repairable_model_answers_from_any_worker(env):
    client, _, _ = env
    r = client.post("/api/models", data={"name": "REVIEW-seals", "distribution": "weibull_ph", "x": "hours",
                                         "c": "censored", "z": ["temp_C", "load"], "unit": "hours"},
                    files={"file": ("seals.csv", _seals_csv(), "text/csv")})
    assert r.status_code == 200, r.text
    mid = r.json()["id"]
    ask = lambda: client.post(f"/api/models/{mid}/evaluate?at=1500", json={"temp_C": 90, "load": 0.7})  # noqa: E731
    first = ask()
    assert first.status_code == 200, first.text
    _another_worker()
    assert ask().json() == first.json()


def test_a_saved_model_changed_by_another_worker_is_rebuilt(env):
    _, db, _ = env
    model = models_service.import_model(db, OWNER, "REVIEW-pump", "weibull", "hours",
                                        params=[{"name": "alpha", "value": 1000.0}, {"name": "beta", "value": 2.0}])
    before = models_service.evaluate(db, model.id, {}, OWNER, at=[500.0])["curves"]["sf"][0]
    stale_cache = models_service._LIVE[model.id]
    # Another worker changes the parameters; this one still holds the old fit.
    models_service.update_params(db, model.id, OWNER, "weibull",
                                 [{"name": "alpha", "value": 2000.0}, {"name": "beta", "value": 2.0}], "hours")
    models_service._LIVE[model.id] = stale_cache
    models_service._LIVE_AT[model.id] = "an older version"
    after = models_service.evaluate(db, model.id, {}, OWNER, at=[500.0])["curves"]["sf"][0]
    assert after == pytest.approx(np.exp(-(500 / 2000) ** 2)) and after != before
    # A rename leaves the fit alone: the live model this worker holds still stands.
    held = models_service._LIVE[model.id]
    models_service.rename_model(db, model.id, "REVIEW-pump 2", OWNER)
    models_service.evaluate(db, model.id, {}, OWNER, at=[500.0])
    assert models_service._LIVE[model.id] == held


def test_a_saved_repairable_model_answers_from_any_worker(env):
    from backend.services.samples import _PUMP_REPAIRS_CSV

    client, _, _ = env
    r = client.post("/api/recurrent/models", data={"name": "REVIEW-pumps", "i": "pump", "x": "hours",
                                                   "tr": "observed_to", "model": "crow_amsaa", "unit": "hours"},
                    files={"file": ("pumps.csv", _PUMP_REPAIRS_CSV, "text/csv")})
    assert r.status_code == 200, r.text
    mid = r.json()["id"]
    ask = lambda: client.post(f"/api/recurrent/models/{mid}/calculate", json={"t": 4000, "start": 1000})  # noqa: E731
    first = ask()
    assert first.status_code == 200, first.text
    _another_worker()
    assert ask().json() == first.json()


def test_a_saved_accelerated_life_model_answers_from_any_worker(env):
    client, _, _ = env
    rng = np.random.default_rng(11)
    rows = []
    for c in (85.0, 105.0, 125.0):
        life = 0.05 * np.exp(4500.0 / (c + 273.15))
        for xv in life * rng.weibull(2.0, 20):
            rows.append({"hours": round(float(min(xv, life * 1.3)), 3), "temp_C": c, "cens": int(xv > life * 1.3)})
    csv = pd.DataFrame(rows).to_csv(index=False).encode()
    r = client.post("/api/alt/models", data={"name": "REVIEW-caps", "x": "hours", "c": "cens", "s1": "temp_C",
                                             "s1_unit": "°C", "distribution": "weibull", "life_model": "arrhenius",
                                             "unit": "hours", "use_stress": "[45]"},
                    files={"file": ("a.csv", csv, "text/csv")})
    assert r.status_code == 200, r.text
    mid = r.json()["id"]
    ask = lambda: client.post(f"/api/alt/models/{mid}/evaluate", json={"use_stress": [45], "mission_time": 500})  # noqa: E731
    first = ask()
    assert first.status_code == 200, first.text
    _another_worker()
    assert ask().json() == first.json()


def test_a_saved_degradation_model_answers_from_any_worker(env):
    client, _, _ = env
    rng = np.random.default_rng(0)
    rows = [{"item": f"item-{u}", "hours": t, "wear": 1.0 + (0.02 + 0.004 * u) * t + rng.normal(0, 0.05)}
            for u in range(6) for t in np.arange(1, 9) * 50.0]
    buf = io.StringIO()
    pd.DataFrame(rows).to_csv(buf, index=False)
    r = client.post("/api/degradation/models", data={"name": "REVIEW-wear", "i": "item", "x": "hours", "y": "wear",
                                                     "threshold": "8.0", "path": "linear"},
                    files={"file": ("wear.csv", buf.getvalue().encode(), "text/csv")})
    assert r.status_code == 200, r.text
    mid = r.json()["id"]
    ask = lambda: client.get(f"/api/degradation/models/{mid}/reliability?confidence=0.9")  # noqa: E731
    first = ask()
    assert first.status_code == 200, first.text
    _another_worker()
    assert ask().json() == first.json()


def test_startup_work_runs_in_one_worker_at_a_time(tmp_path, monkeypatch):
    import threading
    import time

    from backend import startup_once

    monkeypatch.setattr("backend.config.MONGODB_URI", "mongodb://shared")  # one database for them all
    monkeypatch.setattr(startup_once, "_lock_path", lambda name: str(tmp_path / f"{name}.lock"))
    ran, inside, gate = [], threading.Event(), threading.Event()

    def worker(i):
        with startup_once.once("seed") as first:
            if first:
                inside.set()
                gate.wait(5)
                ran.append(i)
            else:
                ran.append(f"skipped {i}")

    a = threading.Thread(target=worker, args=(1,))
    a.start()
    inside.wait(5)
    b = threading.Thread(target=worker, args=(2,))
    b.start()
    time.sleep(0.3)  # b reaches the lock while a holds it
    gate.set()
    a.join(5)
    b.join(5)
    # flock is per open file, so a second handle in this process waits like another worker would.
    assert ran == [1, "skipped 2"]
    with startup_once.once("seed") as first:  # nobody holding it: this one does the work
        assert first is True


def test_a_process_with_its_own_in_memory_database_seeds_it_whatever_another_does(tmp_path, monkeypatch):
    """Two single-user installs started at the same moment: the second waited for the first and then came up
    with no samples, though the first had only written them to its own memory."""
    from backend import startup_once

    monkeypatch.setattr("backend.config.MONGODB_URI", None)
    monkeypatch.setattr(startup_once, "_lock_path", lambda name: str(tmp_path / f"{name}.lock"))
    with startup_once.once("seed") as first, startup_once.once("seed") as second:
        assert first is True and second is True
