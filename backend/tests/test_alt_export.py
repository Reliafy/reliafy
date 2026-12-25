"""Download as Python for accelerated life models: the script refits the
saved model from its data (embedded) and prints the page's numbers, which
must equal the app's — the shape and coefficients with their 90% intervals,
the life at each tested level, and (with a use stress) the Calculator's life
and B-lives."""

import json

import matplotlib

matplotlib.use("Agg")

import mongomock
import numpy as np
import pandas as pd
import pytest
import surpyval as sp
from fastapi.testclient import TestClient

from backend.tests.python_scripts import close, run

OWNER = "user-alt-export"
OTHER = "user-alt-export-other"


@pytest.fixture()
def client(monkeypatch):
    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    test_db = mongomock.MongoClient()["reliafy_test"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    who = {"uid": OWNER}
    app.dependency_overrides[get_current_user] = lambda: {"uid": who["uid"], "email": f"{who['uid']}@x.org",
                                                          "name": who["uid"]}
    c = TestClient(app)
    c.who = who
    try:
        yield c
    finally:
        app.dependency_overrides.clear()


def _volts(seed=21):
    """One stress (kV), some still running, with a count column."""
    rng = np.random.default_rng(seed)
    rows = []
    for v in (20.0, 25.0, 30.0, 35.0):
        life = 5e6 * v ** -3.0
        times = life * rng.weibull(1.8, 12)
        for i, t in enumerate(times):
            cens = 1 if i >= 10 else 0
            rows.append({"hours": round(float(t if not cens else times.max() * 1.1), 3), "kV": v, "cens": cens,
                         "units": 1 + (i % 2)})
    return pd.DataFrame(rows)


def _celsius(seed=11):
    """Temperatures in °C: the app fits them in kelvin."""
    np.random.seed(seed)
    rows = []
    for c in (60.0, 80.0, 100.0):
        life = 0.05 * np.exp(4000.0 / (c + 273.15))
        for xv in np.abs(sp.Weibull.random(15, life, 2.2)):
            rows.append({"hours": round(float(xv), 3), "temp_C": c})
    return pd.DataFrame(rows)


def _two_stress(seed=12):
    np.random.seed(seed)
    rows = []
    for T in (330.0, 350.0, 370.0):
        for V in (10.0, 20.0):
            life = max(np.exp(3000.0 / T) * (V / 10.0) ** -2.0, 1.0)
            for xv in np.abs(sp.Weibull.random(12, life, 2.0)):
                rows.append({"h": round(float(xv), 2), "T": T, "V": V})
    return pd.DataFrame(rows)


def _inspected(seed=5):
    """Inspection data: each failure between two looks; blank upper = running."""
    df = _volts(seed)
    lo = (np.floor(df["hours"] / 50.0) * 50.0).astype(float)
    hi = lo + 50.0
    hi[df["cens"] == 1] = np.nan
    return pd.DataFrame({"lo": lo, "hi": hi, "kV": df["kV"]})


def _truncated(seed=8):
    df = _volts(seed)
    df["entered"] = np.where(np.arange(len(df)) % 5 == 0, 5.0, np.nan)
    return df


CASES = {
    "inverse_power_weibull_counts": (_volts, {"x": "hours", "c": "cens", "n": "units", "s1": "kV",
                                              "s1_label": "Voltage", "s1_unit": "kV",
                                              "life_model": "inverse_power", "distribution": "weibull"}, [12.0]),
    "arrhenius_celsius_lognormal": (_celsius, {"x": "hours", "s1": "temp_C", "s1_unit": "°C",
                                               "life_model": "arrhenius", "distribution": "lognormal"}, [313.15]),
    "eyring_kelvin_gamma": (lambda: _celsius().assign(tK=lambda d: d.temp_C + 273.15),
                            {"x": "hours", "s1": "tK", "s1_unit": "K", "life_model": "eyring",
                             "distribution": "gamma"}, None),
    "two_stress_power_exponential": (_two_stress, {"x": "h", "s1": "T", "s2": "V", "s1_unit": "K", "s2_unit": "V",
                                                   "life_model": "power_exponential", "distribution": "weibull"},
                                     [300.0, 5.0]),
    "dual_power_normal": (_two_stress, {"x": "h", "s1": "T", "s2": "V", "life_model": "dual_power",
                                        "distribution": "normal"}, None),
    "inspection_intervals": (_inspected, {"xl": "lo", "xr": "hi", "s1": "kV", "life_model": "inverse_power",
                                          "distribution": "weibull"}, [15.0]),
    "truncated_exponential_linear": (_truncated, {"x": "hours", "c": "cens", "tl": "entered", "s1": "kV",
                                                  "life_model": "linear", "distribution": "exponential"}, None),
}


def _save(client, make, form) -> dict:
    csv = make().to_csv(index=False).encode()
    r = client.post("/api/alt/models", data={**form, "name": "Bench test", "unit": "hours"},
                    files={"file": ("alt.csv", csv, "text/csv")})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("case", sorted(CASES))
def test_the_script_prints_the_pages_numbers(client, tmp_path, case):
    make, form, use = CASES[case]
    saved = _save(client, make, form)
    mid = saved["id"]
    page = client.get(f"/api/alt/models/{mid}").json()["results"]

    py = client.get(f"/api/alt/models/{mid}/export.py")
    assert py.status_code == 200, py.text
    assert py.headers["content-disposition"].endswith('.py"')
    source = py.text
    assert "requirements: surpyval==" in source and "AcceleratedLife(" in source
    if use is not None:
        source = source.replace("USE_STRESS = None", f"USE_STRESS = {use!r}", 1)
    out = run(source, tmp_path)

    for p in [*page["params"], *page["coefficients"]]:
        got = out[p["name"]]
        close(got["value"], p["value"])
        if p["ci"] is None:
            assert got["low"] is None
        else:
            close(got["low"], p["ci"][0])
            close(got["high"], p["ci"][1])
    for lvl in page["levels"]:
        names = [s["label"] for s in page["stresses"]]
        where = ", ".join(f"{n} {v:.6g}" for n, v in zip(names, lvl["stress"]))
        close(out[f"Life at {where}"]["value"], lvl["characteristic_life"])

    if use is not None:
        ev = client.post(f"/api/alt/models/{mid}/evaluate", json={"use_stress": use}).json()
        life = out["Life at the use stress"]
        close(life["value"], ev["metrics"]["characteristic_life"])
        ci = ev["bounds"]["characteristic_life"]["ci"]
        close(life["low"], ci[0])
        close(life["high"], ci[1])
        close(out["B50 at the use stress"]["value"], ev["metrics"]["b50"])
        for key, label in (("b10", "B10"), ("b1", "B1")):
            got = out[f"{label} at the use stress"]
            close(got["value"], ev["bounds"]["b_lives"][key]["value"])
            close(got["bound"], ev["bounds"]["b_lives"][key]["lower"])


def test_a_celsius_temperature_is_embedded_in_kelvin_and_says_so(client):
    make, form, _ = CASES["arrhenius_celsius_lognormal"]
    mid = _save(client, make, form)["id"]
    text = client.get(f"/api/alt/models/{mid}/export.py").text
    assert "converted from °C to kelvin" in text
    assert "333.14999" in text or "333.15" in text  # 60 °C


def test_another_users_model_is_not_found_and_a_deleted_dataset_is_refused(client):
    make, form, _ = CASES["inverse_power_weibull_counts"]
    saved = _save(client, make, form)
    client.who["uid"] = OTHER
    assert client.get(f"/api/alt/models/{saved['id']}/export.py").status_code == 404
    client.who["uid"] = OWNER
    from backend import db

    db._db.datasets.delete_many({})
    r = client.get(f"/api/alt/models/{saved['id']}/export.py")
    assert r.status_code == 422 and "deleted" in r.json()["detail"]


# ---- The unit is the model's own (SurPyval's model.unit) -------------------------------


def _doc_key(test_db, model_id):
    for name in test_db.list_collection_names():
        for key in ({"id": model_id}, {"_id": model_id}):
            if test_db[name].find_one(key):
                return test_db[name], key
    raise AssertionError(model_id)


def test_the_unit_goes_into_surpyval_the_saved_fit_and_the_script(client, tmp_path):
    from backend import db
    from backend.services import alt as alt_service

    make, form, _ = CASES["inverse_power_weibull_counts"]
    saved = _save(client, make, form)  # unit "hours"
    coll, key = _doc_key(db.get_db(), saved["id"])
    assert coll.find_one(key)["serialized"]["model"]["unit"] == "Hours"
    alt_service._LIVE.clear()
    assert alt_service.get_live_model(db.get_db(), saved["id"], OWNER).unit == "Hours"
    source = client.get(f"/api/alt/models/{saved['id']}/export.py").text
    assert "    unit='Hours'," in source
    run(source, tmp_path)


def test_an_alt_model_saved_before_the_unit_loads_with_its_saved_unit(client):
    from backend import db
    from backend.services import alt as alt_service

    make, form, _ = CASES["inverse_power_weibull_counts"]
    saved = _save(client, make, form)
    coll, key = _doc_key(db.get_db(), saved["id"])
    coll.update_one(key, {"$unset": {"serialized.model.unit": ""}})
    before = coll.find_one(key)
    alt_service._LIVE.clear()
    assert alt_service.get_live_model(db.get_db(), saved["id"], OWNER).unit == "Hours"
    assert coll.find_one(key)["serialized"] == before["serialized"]  # nothing rewritten


# ---- The use stress entered goes with the model ----------------------------------------


def test_the_use_stress_typed_on_the_model_step_is_kept_and_can_be_changed(client):
    make, form, _ = CASES["arrhenius_celsius_lognormal"]
    # As typed (°C), one per stress: the saved page opens at it.
    saved = _save(client, make, {**form, "use_stress": "[40]"})
    page = client.get(f"/api/alt/models/{saved['id']}").json()
    assert page["spec"]["use_stress"] == [40.0]
    # Changed on the page; the name is untouched.
    r = client.patch(f"/api/alt/models/{saved['id']}", json={"use_stress": [55]})
    assert r.status_code == 200 and r.json()["spec"]["use_stress"] == [55.0]
    assert client.get(f"/api/alt/models/{saved['id']}").json()["name"] == "Bench test"
    # Renaming alone keeps it; null forgets it; the wrong count is not kept.
    client.patch(f"/api/alt/models/{saved['id']}", json={"name": "Renamed"})
    assert client.get(f"/api/alt/models/{saved['id']}").json()["spec"]["use_stress"] == [55.0]
    client.patch(f"/api/alt/models/{saved['id']}", json={"use_stress": None})
    assert "use_stress" not in client.get(f"/api/alt/models/{saved['id']}").json()["spec"]
    client.patch(f"/api/alt/models/{saved['id']}", json={"use_stress": [1, 2]})
    assert "use_stress" not in client.get(f"/api/alt/models/{saved['id']}").json()["spec"]
    assert client.patch(f"/api/alt/models/{saved['id']}", json={}).status_code == 422
    # Another user can't change it.
    client.who["uid"] = OTHER
    assert client.patch(f"/api/alt/models/{saved['id']}", json={"use_stress": [30]}).status_code == 404


def test_a_use_stress_that_isnt_one_number_per_stress_is_not_kept(client):
    make, form, _ = CASES["arrhenius_celsius_lognormal"]
    for bad in ("[40, 50]", "forty", "[\"x\"]", "{}"):
        saved = _save(client, make, {**form, "use_stress": bad})
        assert "use_stress" not in client.get(f"/api/alt/models/{saved['id']}").json()["spec"]


def _numbers(results) -> list:
    return [c["value"] for c in results["coefficients"]] + [results["n"]]


def test_a_status_in_words_or_1_for_failed_fits_as_the_codes_do(client, tmp_path):
    """ "failed" and "running", or 1 = failed: the same model as 0 and 1, in the preview, the saved model, its
    bounds (which read the data again) and the script."""
    codes = _volts().rename(columns={"cens": "state"})
    base = {"x": "hours", "c": "state", "n": "units", "s1": "kV", "life_model": "inverse_power",
            "distribution": "weibull"}
    want = _save(client, lambda: codes, base)["results"]
    words = codes.assign(state=codes.state.map({0: "popped", 1: "holding"}))
    named = codes.assign(state=codes.state.map({0: "failed", 1: "running"}))
    flipped = codes.assign(state=1 - codes.state)
    meanings = {"c_map": json.dumps({"popped": 0, "holding": 1})}
    for table, extra in ((words, meanings), (named, {}), (flipped, {"c_invert": "true"})):
        csv = table.to_csv(index=False).encode()
        seen = client.post("/api/alt/fit", data={**base, **extra, "unit": "hours"},
                           files={"file": ("alt.csv", csv, "text/csv")})
        assert seen.status_code == 200, seen.text
        saved = _save(client, lambda: table, {**base, **extra})
        for got in (seen.json()["results"], saved["results"]):
            assert _numbers(got) == pytest.approx(_numbers(want), rel=1e-6)
        assert not extra or saved["spec"][next(iter(extra))]  # kept, so a refit reads it the same way
        lr = client.post(f"/api/alt/models/{saved['id']}/bounds", json={"use_stress": [15.0], "method": "lr"})
        assert lr.status_code == 200, lr.text
        script = client.get(f"/api/alt/models/{saved['id']}/export.py").text
        assert "from “state”" in script
        table_lines = [ln for ln in script.splitlines() if ln[:1].isdigit() and "," in ln]
        assert sum(int(float(ln.split(",")[2])) for ln in table_lines) == int(codes.state.sum())
    # A word with no meaning is refused by name, not read as a failure.
    odd = client.post("/api/alt/fit", data={**base, "unit": "hours"},
                      files={"file": ("alt.csv", words.to_csv(index=False).encode(), "text/csv")})
    assert odd.status_code == 422 and "popped" in odd.json()["detail"]
