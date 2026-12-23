"""Software reliability leftovers: Jelinski-Moranda and
Littlewood-Verrall on the Repairable page, the best release time given costs
(Okumoto-Goel) with its bounds, the prediction check, and the refusals of
software growth models where they can't apply (overhauls, RBD blocks).
Numbers are checked against SurPyval called directly, and the release time
against its closed form."""

import math

import mongomock
import numpy as np
import pandas as pd
import pytest
from surpyval.recurrent import GoelOkumoto, JelinskiMoranda, LittlewoodVerrall, MusaOkumoto, compare_predictions

from backend import recurrent as rec
from backend import recurrent_software as software
from backend.tests import python_scripts
from backend.tests.test_mcp import _call, _ok, env  # noqa: F401 - env is a fixture
from backend.tests.test_recurrent import A, _client
from backend.tests.test_recurrent_software_growth import MAPPING, T_END, _csv, _defects


def _campaign():
    t = _defects().test_hours.to_numpy(dtype=float)
    return np.r_[t, T_END], np.r_[np.zeros(t.size, dtype=int), 1]


@pytest.fixture(scope="module")
def jm():
    payload, _ = rec.fit(_defects(), MAPPING, "jelinski_moranda", "hours", record_end=T_END)
    return payload


def test_jelinski_moranda_matches_surpyval(jm):
    x, c = _campaign()
    ref = JelinskiMoranda.fit(x, c=c)
    assert [p["value"] for p in jm["params"]] == pytest.approx([ref.N, ref.phi], rel=1e-9)
    assert jm["params"][0]["value"] == 47 and jm["params"][0]["ci"] == [45.0, 53.0]
    f = jm["faults"]
    assert f["finite"] and f["total"] == 47 and f["remaining"] == 2 and f["found"] == 45
    assert f["remaining_ci"] == pytest.approx(list(ref.remaining_faults_cb(alpha_ci=0.10)))
    assert jm["rocof"] == pytest.approx(ref.current_rate()) and jm["mtbf"] == pytest.approx(ref.mtbf())
    assert jm["rocof_ci"] == pytest.approx(list(ref.current_rate_cb(alpha_ci=0.10)))
    # The MTBF's upper end is unbounded (no fault left is inside the interval): no upper limit.
    assert jm["mtbf_ci"][1] is None and jm["mtbf_ci"][0] == pytest.approx(float(ref.mtbf_cb(alpha_ci=0.10)[0]))
    # 95% of the faults found by -log(0.05) / phi, its interval from phi's.
    k = -math.log(0.05)
    lo, hi = ref.param_cb("phi", alpha_ci=0.10)
    assert f["to_share"]["at"] == pytest.approx(k / ref.phi)
    assert f["to_share"]["ci"] == pytest.approx([k / hi, k / lo])
    assert jm["fault_count"] and jm["family"] == "nhpp" and jm["n_systems"] == 1
    assert jm["mcf"]["fitted"]["mcf"][-1] == pytest.approx(float(ref.cif(T_END)))


def test_littlewood_verrall_matches_surpyval():
    truth = LittlewoodVerrall.from_params([3.0, 10.0, 2.0])
    gaps = truth.random(60, random_state=1)
    df = pd.DataFrame({"t": np.cumsum(gaps)})
    payload, _ = rec.fit(df, {"x": "t", "one_stream": True}, "littlewood_verrall", "hours")
    ref = LittlewoodVerrall.fit(np.cumsum(gaps))
    assert [p["value"] for p in payload["params"]] == pytest.approx(list(ref.params), rel=1e-6)
    assert payload["mtbf"] == pytest.approx(ref.mtbf(), rel=1e-6)
    assert payload["faults"]["finite"] is False and "fixed number of faults" in payload["faults"]["reason"]


def test_littlewood_verrall_refusal_is_in_words():
    with pytest.raises(rec.FitError, match="Littlewood-Verrall can't be fitted"):
        rec.fit(_defects(), MAPPING, "littlewood_verrall", "hours", record_end=T_END)


def test_fault_count_models_take_one_campaign():
    df = pd.DataFrame({"sys": ["a"] * 5 + ["b"] * 5, "t": [10, 25, 50, 90, 150] * 2})
    with pytest.raises(rec.FitError, match="one test campaign"):
        rec.fit(df, {"i": "sys", "x": "t"}, "jelinski_moranda", "hours")


def test_fit_best_leaves_them_out_with_why():
    payload, _ = rec.fit(_defects(), MAPPING, "best", "hours", gof_test=False, record_end=T_END)
    left = {f["id"]: f["reason"] for f in payload["selection"]["left_out"]}
    assert "Which software model predicts best?" in left["jelinski_moranda"] and "littlewood_verrall" in left


# ---- the best release time ----------------------------------------------------------------------


def test_release_time_is_the_closed_form_with_surpyvals_bounds():
    x, c = _campaign()
    _, cache_id = rec.fit(_defects(), MAPPING, "goel_okumoto", "hours", gof_test=False, record_end=T_END)
    live = rec.get_live(cache_id)
    a, b = (float(v) for v in live.params)
    plan = software.release_plan(live, 50, 10, 500, data_end=T_END)
    best = math.log(a * b * (500 - 10) / 50) / b
    assert plan["time"] == pytest.approx(best, rel=1e-9) and round(plan["time"]) == 171
    assert plan["more"] == pytest.approx(max(0.0, best - T_END)) and plan["reached"] is True
    ref = GoelOkumoto.fit(x, c=c, i=np.ones(x.size))
    assert plan["ci"] == pytest.approx(list(ref.release_time_cb(50, 10, 500, alpha_ci=0.10)), rel=1e-6)
    assert plan["ci"][0] < plan["time"] < plan["ci"][1] and plan["ci_level"] == 0.9
    assert plan["rate_at_release"] == pytest.approx(50 / 490, rel=1e-6)
    expected_cost = 10 * a * -math.expm1(-b * best) + 500 * a * math.exp(-b * best) + 50 * best
    assert plan["cost"] == pytest.approx(expected_cost, rel=1e-9)
    assert plan["binding"] == "cost" and plan["band"][0] < best < plan["band"][1]


def test_releasing_now_is_priced_beside_the_least_cost():
    """The cost curve at the end of testing and at the least cost, with what is spent by then either way."""
    live = GoelOkumoto.fit(np.sort(_defects().test_hours.to_numpy(dtype=float)), c=None)
    a, b = (float(v) for v in live.params)
    plan = software.release_plan(live, 50, 10, 500, data_end=300)
    for point, at in ((plan["now"], 300.0), (plan["at_release"], plan["time"])):
        found = a * -np.expm1(-b * at)
        assert point["left"] == pytest.approx(a - found)
        assert point["cost"] == pytest.approx(10 * found + 500 * (a - found) + 50 * at)
        assert point["rate"] == pytest.approx(a * b * np.exp(-b * at))
    assert plan["at_release"]["cost"] == pytest.approx(plan["cost"])
    assert plan["spent"] == pytest.approx(10 * plan["now"]["found"] + 50 * 300)
    assert software.release_plan(live, 50, 10, 500)["now"] is None  # no end of testing known


def test_a_least_cost_time_of_zero_has_no_range():
    live = GoelOkumoto.fit(np.sort(_defects().test_hours.to_numpy(dtype=float)), c=None)
    plan = software.release_plan(live, 1e6, 10, 500, data_end=400)
    assert plan["time"] == 0 and plan["reached"] is True and plan["ci"] is None
    assert "start of testing" in plan["ci_reason"]


def test_release_time_refusals_are_in_words():
    musa = MusaOkumoto.from_params([0.5, 0.05])
    with pytest.raises(rec.FitError, match="how long the software stays in use"):
        software.release_plan(musa, 50, 10, 500)
    plan = software.release_plan(musa, 50, 10, 500, life=2000)
    assert plan["time"] == pytest.approx((0.5 / (50 / 490) - 1) / (0.5 * 0.05), rel=1e-9)
    assert plan["ci"] is None and "built from parameters" in plan["ci_reason"]
    go = GoelOkumoto.from_params([100, 0.05])
    with pytest.raises(rec.FitError, match="must cost more"):
        software.release_plan(go, 50, 500, 10)
    with pytest.raises(rec.FitError, match="together"):
        software.release_plan(go, 50, 10, 500, reliability=0.9)
    from surpyval.recurrent import CrowAMSAA

    with pytest.raises(rec.FitError, match="software growth model"):
        software.release_plan(CrowAMSAA.from_params([10, 1.5]), 50, 10, 500)


def test_overhaul_refuses_a_falling_rate_in_words():
    from backend.services import overhaul_replace

    go = GoelOkumoto.from_params([100, 0.05])
    with pytest.raises(rec.FitError, match="never pays"):
        rec.optimal_overhaul(go, 1, 10)
    with pytest.raises(rec.FitError, match="never pays"):
        overhaul_replace.optimal_overhaul_replace(go, cost_repair=1, cost_overhaul=10, cost_replace=50,
                                                  overhaul_restores=50)


def test_an_rbd_block_says_why_it_refuses_a_software_growth_model():
    from backend.services import rbd_repairable_blocks as blocks
    from backend.services.rbd_analysis import AnalysisError

    with pytest.raises(AnalysisError, match="software growth model can't be a block"):
        blocks.describe_process(GoelOkumoto.from_params([100, 0.05]))


# ---- the prediction check -----------------------------------------------------------------------


def test_prediction_check_is_surpyvals(monkeypatch):
    from surpyval.recurrent import CrowAMSAA

    # Two quick models keep the test fast; the app compares all seven.
    monkeypatch.setattr(software, "PREDICTION_MODELS", (
        ("goel_okumoto", "Goel-Okumoto", GoelOkumoto), ("jelinski_moranda", "Jelinski-Moranda", JelinskiMoranda),
        ("crow_amsaa", "Crow-AMSAA", CrowAMSAA)))
    inputs = rec.build_inputs(*rec.one_stream(_defects(), MAPPING))
    out = software.prediction_check(inputs)
    t = np.sort(_defects().test_hours.to_numpy(dtype=float))
    ref = compare_predictions(t, [GoelOkumoto, JelinskiMoranda, CrowAMSAA], start=10)
    rows = {r["id"]: r for r in out["rows"]}
    for mid, name in (("goel_okumoto", "GoelOkumoto"), ("jelinski_moranda", "JelinskiMoranda"),
                      ("crow_amsaa", "CrowAMSAA")):
        assert rows[mid]["log_likelihood"] == pytest.approx(ref.prequential_log_likelihood(name))
        assert rows[mid]["u_distance"] == pytest.approx(ref.u_plot(name)[0])
        assert rows[mid]["predicted"] == int(ref.predicted(name).sum())
    assert out["rows"][0]["delta"] == 0 and out["common"] == int(ref.common.sum())
    assert out["n_scored"] == 3 and all(r["scored"] for r in out["rows"])
    assert out["failures"] == 45 and out["start"] == 10


def test_a_model_that_never_predicted_doesnt_blank_every_score():
    """Scored on the steps the models share: one that predicted nothing left none, and no score for any."""
    n = 75
    late = np.arange(n) >= 49
    made = {"a": np.ones(n, dtype=bool), "b": late, "never": np.zeros(n, dtype=bool), "last": np.arange(n) >= 72}
    names, shared = software._scored(made)
    assert names == ["a", "b"] and int(shared.sum()) == 26
    assert software._scored({"a": made["a"], "never": made["never"]})[0] == []  # nothing to compare with
    short = np.array([True, True, False, True])
    names, shared = software._scored({"a": np.ones(4, dtype=bool), "b": short})
    assert names == ["a", "b"] and int(shared.sum()) == 3


def test_prediction_check_needs_one_stream_of_enough_failures():
    df = pd.DataFrame({"t": [10.0, 20, 30, 40, 50]})
    with pytest.raises(rec.FitError, match="at least 13"):
        software.prediction_check(rec.build_inputs(*rec.one_stream(df, {"x": "t", "one_stream": True})))


# ---- saved, over REST and MCP -------------------------------------------------------------------


@pytest.fixture()
def api(monkeypatch):
    from backend.auth import get_current_user

    client, app = _client(monkeypatch, mongomock.MongoClient()["reliafy_test"])
    app.dependency_overrides[get_current_user] = lambda: {"uid": A, "email": "x@x.com", "name": "X"}
    try:
        yield client
    finally:
        app.dependency_overrides.clear()


def _save(client, model):
    form = {"x": "test_hours", "one_stream": "true", "record_end": "400", "unit": "hours", "model": model,
            "name": "PLC firmware"}
    r = client.post("/api/recurrent/models", data=form, files={"file": ("d.csv", _csv(), "text/csv")})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_saved_jelinski_moranda_reopens_and_downloads_as_python(api, jm, tmp_path):
    mid = _save(api, "jelinski_moranda")
    res = api.get(f"/api/recurrent/models/{mid}").json()["results"]
    assert res["faults"]["remaining"] == jm["faults"]["remaining"]
    out = python_scripts.run(api.get(f"/api/recurrent/models/{mid}/export.py").text, tmp_path)
    python_scripts.close(out["Parameter N"]["value"], 47)
    python_scripts.close(out["Faults left"]["value"], 2)
    python_scripts.close(out["Faults left"]["high"], jm["faults"]["remaining_ci"][1])
    python_scripts.close(out["Testing to find 95% of all faults"]["value"], jm["faults"]["to_share"]["at"])


def test_release_time_over_rest(api):
    mid = _save(api, "goel_okumoto")
    r = api.post(f"/api/recurrent/models/{mid}/release-time", json={"test_cost": 50, "fix_cost": 10,
                                                                     "field_cost": 500})
    assert r.status_code == 200, r.text
    assert round(r.json()["time"]) == 171 and len(r.json()["ci"]) == 2
    bad = api.post(f"/api/recurrent/models/{mid}/release-time", json={"test_cost": 50, "fix_cost": 600,
                                                                       "field_cost": 500})
    assert bad.status_code == 422 and "must cost more" in bad.json()["detail"]


def test_a_release_time_is_saved_from_the_model_and_goes_in_a_report(api):
    """Worked out again on the server from the saved fit (its range needs the fit), and kept with the model's
    name, unit and where its testing stops."""
    mid = _save(api, "goel_okumoto")
    costs = {"test_cost": 50, "fix_cost": 10, "field_cost": 500}
    live = api.post(f"/api/recurrent/models/{mid}/release-time", json=costs).json()
    r = api.post("/api/strategy/analyses", json={"name": "When to release", "kind": "release_time",
                                                 "inputs": {"model_id": mid, **costs, "time": 5}})
    assert r.status_code == 200, r.text
    doc = r.json()
    assert doc["results"]["time"] == pytest.approx(live["time"]) and doc["results"]["ci"] == pytest.approx(live["ci"])
    assert doc["inputs"] == {**costs, "model_id": mid, "model_name": "PLC firmware", "unit": "Hours", "data_end": 400.0}
    assert [o["id"] for o in doc["results"]["others"]] == [o["id"] for o in live["others"]] and live["others"]
    assert doc["headline"] == "Least-cost release time: before the 400 hours tested"  # 171 hours: passed already
    later = api.post("/api/strategy/analyses", json={"name": "Dear faults", "kind": "release_time", "inputs": {
        "model_id": mid, **costs, "field_cost": 50000}}).json()
    assert later["headline"].startswith("Release time: ") and later["headline"].endswith(" hours")
    rep = api.post("/api/reports", json={"title": "Release", "sections": [
        {"collection": "strategy_analyses", "artifact_id": doc["id"]}]})
    assert rep.status_code == 200, rep.text
    for bad, status in (({"model_id": "nope", **costs}, 404), (costs, 404), ({"model_id": mid, "test_cost": 5}, 422)):
        got = api.post("/api/strategy/analyses", json={"name": "x", "kind": "release_time", "inputs": bad})
        assert got.status_code == status, got.text


@pytest.mark.usefixtures("mcp_on")
def test_mcp_fit_reports_the_release_time(env):  # noqa: F811
    df = _defects()
    out = _ok(_call(env.token[A], "change", {"action": "model_fit_recurrent", "save": False,
                                             "model": "goel_okumoto", "times": df.test_hours.tolist(),
                                             "observed_to": T_END, "unit": "hours",
                                             "release_costs": {"test": 50, "fix": 10, "field": 500}}))
    assert round(out["release"]["time"]) == 171 and len(out["release"]["ci"]) == 2
    out = _ok(_call(env.token[A], "change", {"action": "model_fit_recurrent", "save": False,
                                             "model": "jelinski_moranda", "times": df.test_hours.tolist(),
                                             "observed_to": T_END, "unit": "hours"}))
    assert out["faults"]["remaining"] == 2 and out["faults"]["total"] == 47
