"""Download as Python for repairable models: every saved kind's script runs
on its own and prints the numbers the model page shows."""

import json

import mongomock
import pytest

from backend.tests import python_scripts
from backend.tests.test_recurrent import A, _client, _events_csv

B = "user-b"
PUMP_FORM = {"i": "pump", "x": "hours", "tr": "observed_to", "unit": "hours"}
FLEET_FORM = {"i": "system", "x": "time", "t": "obs_end", "unit": "hours"}


@pytest.fixture()
def api(monkeypatch):
    from backend.auth import get_current_user

    client, app = _client(monkeypatch, mongomock.MongoClient()["reliafy_test"])
    who = {"uid": A}
    app.dependency_overrides[get_current_user] = lambda: {"uid": who["uid"], "email": "x@x.com", "name": "X"}
    client.who = who
    try:
        yield client
    finally:
        app.dependency_overrides.clear()


def _save(client, form, csv, name="M"):
    files = {"file": ("e.csv", csv, "text/csv")} if csv is not None else None
    r = client.post("/api/recurrent/models", data={**form, "name": name}, files=files)
    assert r.status_code == 200, r.text
    return client.get(f"/api/recurrent/models/{r.json()['id']}").json()


def _script(client, mid):
    r = client.get(f"/api/recurrent/models/{mid}/export.py")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/x-python")
    assert "requirements: surpyval==" in r.text
    return r.text


def _check_params(out, res, skip=()):
    for p in res["params"]:
        if p["name"] in skip:
            continue
        row = out[f"Parameter {p['name']}"]
        python_scripts.close(row["value"], p["value"])
        ci = p.get("ci")
        python_scripts.close(row["low"], ci[0] if ci else None)
        python_scripts.close(row["high"], ci[1] if ci else None)


def _check_interval(row, value, ci):
    python_scripts.close(row["value"], value)
    python_scripts.close(row["low"], ci[0] if ci else None)
    python_scripts.close(row["high"], ci[1] if ci else None)


def _check_nhpp(out, res):
    _check_params(out, res)
    if res["model"]["id"] in ("crow_amsaa", "duane"):
        _check_interval(out["Growth shape (beta)"], res["beta"], res["beta_ci"])
    if res.get("growth"):
        assert "Trend:" not in out["_stdout"] and "come faster as time goes on" in out["_stdout"]
    python_scripts.close(out["End of observation"]["value"], res["end_of_observation"])
    _check_interval(out["ROCOF at end"], res["rocof"], res.get("rocof_ci"))
    _check_interval(out["MTBF at end"], res["mtbf"], res.get("mtbf_ci"))
    demo = res.get("demonstrated_mtbf")
    if demo:
        python_scripts.close(out["Demonstrated MTBF"]["value"], demo["mtbf"])
        python_scripts.close(out["Demonstrated MTBF"]["bound"], demo["lower"])
        assert f"Bounds method: {res['bounds_method']}" in out["_stdout"]
    labels = {"laplace": "Laplace", "mil_hdbk_189c": "MIL-HDBK-189C"}
    for t in res["trend_tests"]:
        python_scripts.close(out[f"{labels[t['id']]} trend test p-value"]["value"], t["p_value"])


@pytest.mark.parametrize("model", ["crow_amsaa", "duane", "hpp", "cox_lewis"])
def test_minimal_repair_scripts_print_the_page_numbers(api, tmp_path, model):
    detail = _save(api, {**FLEET_FORM, "model": model}, _events_csv())
    out = python_scripts.run(_script(api, detail["id"]), tmp_path)
    _check_nhpp(out, detail["results"])


def test_crow_amsaa_with_observation_gaps(api, tmp_path):
    from backend.services.samples import _PUMP_REPAIRS_CSV

    windows = json.dumps({"P-01": [[0, 4000], [5000, 8760]]})
    detail = _save(api, {**PUMP_FORM, "model": "crow_amsaa", "windows": windows}, _PUMP_REPAIRS_CSV)
    assert detail["results"].get("windows")
    source = _script(api, detail["id"])
    assert "WINDOWS = " in source
    _check_nhpp(python_scripts.run(source, tmp_path), detail["results"])


@pytest.mark.parametrize("baseline", ["crow_amsaa", "duane"])
def test_proportional_intensity_script(api, tmp_path, baseline):
    from backend.services.samples import _PUMP_REPAIRS_CSV

    detail = _save(api, {**PUMP_FORM, "model": "pi_nhpp", "z": ["site", "duty_pct"], "baseline": baseline},
                   _PUMP_REPAIRS_CSV)
    res = detail["results"]
    out = python_scripts.run(_script(api, detail["id"]), tmp_path)
    _check_params(out, res)
    for c in res["coefficients"]:
        label = c["name"].replace(":", " =")
        _check_interval(out[f"Coefficient {label}"], c["coef"], c["coef_ci"])
        _check_interval(out[f"Rate ratio {label}"], c["ratio"], c["ratio_ci"])
    _check_interval(out["ROCOF at end (average system)"], res["rocof"], res["rocof_ci"])
    _check_interval(out["MTBF at end (average system)"], res["mtbf"], res["mtbf_ci"])
    assert res["rates_by_group"]
    for g in res["rates_by_group"]:
        _check_interval(out[f"MTBF at end, {g['label']}"], g["mtbf"], g["mtbf_ci"])
        if g["mtbf_lower"]:
            python_scripts.close(out[f"MTBF at end at least, {g['label']}"]["bound"], g["mtbf_lower"])


@pytest.mark.parametrize("model,extra", [("grp_i", {}), ("grp_ii", {}), ("ara", {"m": "2"}),
                                         ("ari", {"m": "1"}), ("g1", {})])
def test_imperfect_repair_scripts(api, tmp_path, model, extra):
    detail = _save(api, {**FLEET_FORM, "model": model, **extra}, _events_csv())
    res = detail["results"]
    out = python_scripts.run(_script(api, detail["id"]), tmp_path)
    _check_params(out, res)
    rest = res["restoration"]
    if model == "g1":
        _check_interval(out["Gap ratio (each gap / the one before)"], rest["ratio"], rest["ratio_ci"])
    else:
        _check_interval(out["Share restored by each repair"], rest["effectiveness"], rest["effectiveness_ci"])


@pytest.mark.parametrize("model", ["crow_amsaa", "duane"])
def test_a_model_from_parameters_is_rebuilt_from_them(api, tmp_path, model):
    r = api.post("/api/recurrent/from-params",
                 data={"name": "Typed", "model": model, "alpha": 500, "beta": 1.4, "horizon": 2000, "unit": "hours"})
    assert r.status_code == 200, r.text
    res = api.get(f"/api/recurrent/models/{r.json()['id']}").json()["results"]
    out = python_scripts.run(_script(api, r.json()["id"]), tmp_path)
    for p in res["params"]:
        python_scripts.close(out[f"Parameter {p['name']}"]["value"], p["value"])
    python_scripts.close(out["ROCOF at horizon"]["value"], res["rocof"])
    python_scripts.close(out["MTBF at horizon"]["value"], res["mtbf"])


def test_another_users_model_is_not_found(api):
    detail = _save(api, {**FLEET_FORM, "model": "crow_amsaa"}, _events_csv())
    api.who["uid"] = B
    assert api.get(f"/api/recurrent/models/{detail['id']}/export.py").status_code == 404


# ---- The unit is the model's own (SurPyval's model.unit) -------------------------------


def _doc_key(test_db, model_id):
    for name in test_db.list_collection_names():
        for key in ({"id": model_id}, {"_id": model_id}):
            if test_db[name].find_one(key):
                return test_db[name], key
    raise AssertionError(model_id)


def _fresh_live(mid):
    from backend import db
    from backend.services import recurrent as recurrent_service

    recurrent_service._LIVE.clear()
    return recurrent_service.get_live_model(db.get_db(), mid, A)


@pytest.mark.parametrize("model,extra", [("crow_amsaa", {}), ("duane", {}), ("hpp", {}), ("grp_i", {}),
                                         ("ara", {"m": "2"})])
def test_every_repairable_fit_carries_the_unit_and_its_script_passes_it(api, tmp_path, model, extra):
    detail = _save(api, {**FLEET_FORM, "model": model, **extra}, _events_csv())
    assert _fresh_live(detail["id"]).unit == "Hours"
    assert detail["results"]["unit"] == "Hours"
    source = _script(api, detail["id"])
    assert "MODEL_UNIT = 'Hours'" in source and "unit=MODEL_UNIT" in source
    python_scripts.run(source, tmp_path)


def test_proportional_intensity_carries_the_unit():
    import numpy as np
    import pandas as pd

    from backend import recurrent_models as extra
    from backend.services.samples import _PUMP_REPAIRS_CSV

    df = pd.read_csv(__import__("io").BytesIO(_PUMP_REPAIRS_CSV))
    _, live = extra.fit(df, {"i": "pump", "x": "hours", "tr": "observed_to", "z": ["duty_pct"]}, "pi_nhpp",
                        "days", gof_test=False, options={"baseline": "crow_amsaa"})
    assert live.unit == "Days"
    assert np.all(np.isfinite(np.asarray(live.params, dtype=float)))


def test_a_repairable_model_from_parameters_carries_the_unit(api, tmp_path):
    r = api.post("/api/recurrent/from-params",
                 data={"name": "Typed", "model": "crow_amsaa", "alpha": 500, "beta": 1.4, "horizon": 2000,
                       "unit": "cycles"})
    assert r.status_code == 200, r.text
    assert _fresh_live(r.json()["id"]).unit == "Cycles"
    source = _script(api, r.json()["id"])
    assert "MODEL_UNIT = 'Cycles'" in source and "from_params(params, unit=MODEL_UNIT)" in source
    python_scripts.run(source, tmp_path)


def test_a_repairable_model_saved_before_the_unit_loads_with_its_saved_unit(api):
    from backend import db

    detail = _save(api, {**FLEET_FORM, "model": "crow_amsaa"}, _events_csv())
    coll, key = _doc_key(db.get_db(), detail["id"])
    coll.update_one(key, {"$unset": {"serialized.model.unit": ""}})
    before = coll.find_one(key)
    assert "unit" not in (before["serialized"].get("model") or {})
    assert _fresh_live(detail["id"]).unit == "Hours"
    assert coll.find_one(key)["serialized"] == before["serialized"]


@pytest.mark.parametrize("model", ["crow_amsaa", "duane", "hpp", "cox_lewis"])
def test_the_script_prints_the_next_failure_the_calculator_gives(api, tmp_path, model):
    detail = _save(api, {**FLEET_FORM, "model": model}, _events_csv())
    res = detail["results"]
    age = float(res["end_of_observation"])
    nf = api.post(f"/api/recurrent/models/{detail['id']}/next-failure",
                  json={"age": age, "within": [age / 10], "quantiles": [0.5]}).json()
    out = python_scripts.run(_script(api, detail["id"]), tmp_path)
    row = out[f"Chance of a failure in the next {age / 10:g}"]
    python_scripts.close(row["value"], nf["within"][0]["prob_failure"])
    python_scripts.close(row["bound"], nf["within"][0]["prob_failure_upper"])
    med = out["Median time to the next failure"]
    python_scripts.close(med["value"], nf["quantiles"][0]["time_ahead"])
    python_scripts.close(med["bound"], nf["quantiles"][0]["time_ahead_lower"])


@pytest.mark.parametrize("model", ["grp_i", "grp_ii", "ara", "ari", "g1", "renewal"])
def test_the_script_prints_an_imperfect_repair_next_failure_with_its_bounds(api, tmp_path, model):
    import re

    form = {**FLEET_FORM, "model": model, **({"dist": "weibull"} if model == "renewal" else {})}
    detail = _save(api, form, _events_csv())
    source = _script(api, detail["id"])
    age = float(re.search(r"^AGE = (.+)$", source, re.M).group(1))
    ahead = float(re.search(r"^AHEAD = (.+)$", source, re.M).group(1))
    nf = api.post(f"/api/recurrent/models/{detail['id']}/next-failure",
                  json={"age": age, "within": [ahead], "quantiles": [0.5]}).json()
    assert nf["within"][0]["prob_failure_upper"] is not None
    out = python_scripts.run(source, tmp_path)
    row = out[f"Chance of a failure in the next {ahead:g}"]
    python_scripts.close(row["value"], nf["within"][0]["prob_failure"])
    python_scripts.close(row["bound"], nf["within"][0]["prob_failure_upper"])
    med = out["Median time to the next failure"]
    python_scripts.close(med["value"], nf["quantiles"][0]["time_ahead"])
    python_scripts.close(med["bound"], nf["quantiles"][0]["time_ahead_lower"])


def test_blank_failure_modes_script_counts_what_the_page_counts(api, tmp_path):
    """SUP-J15: rows with a blank failure mode (no status column) aren't failures on the page, so
    the script's data leaves them out the same way and prints the same numbers."""
    csv = ("system,time,obs_end,mode\nA,100,1000,seal\nA,300,1000,\nA,500,1000,pump\nB,200,1000,\n"
           "B,800,1000,seal\nB,950,1000,\nC,400,1000,\nC,600,1000,seal\n").encode()
    detail = _save(api, {**FLEET_FORM, "mode": "mode", "model": "crow_amsaa"}, csv)
    assert detail["results"]["n_events"] == 4
    out = python_scripts.run(_script(api, detail["id"]), tmp_path)
    _check_nhpp(out, detail["results"])
