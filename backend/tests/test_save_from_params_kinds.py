"""change model_save (MCP, REST /api/v1/change/model_save and the CLI) saves the three kinds the app
can make but the API couldn't (planning #968): a life on two clocks, a wear process (gamma or
Wiener) and a Crow-AMSAA model, each from its parameters. Each saved one gives the same numbers as
its app-made twin (the fitted model's parameters typed back in, or the app's own from-params route)
wherever that one is used: reliability at a rate, an RBD block, a mission, a wear block from a
measured level."""

import math

import matplotlib

matplotlib.use("Agg")

import pandas as pd
import pytest
from scipy import stats

from backend.tests.test_api_tools import A, env  # noqa: F401 - fixtures
from backend.tests.test_two_clocks import fleet

pytestmark = pytest.mark.usefixtures("mcp_on")


def _ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def _params(rows):
    return [{"name": k, "value": v} for k, v in rows.items()]


def _series(env, name, blocks, unit="Hours"):  # noqa: F811
    nodes = [{"id": "input", "type": "input"}, {"id": "output", "type": "output"}]
    nodes += [{"id": i, "type": "component", "label": i, "model": m} for i, m in blocks.items()]
    chain = ["input", *blocks, "output"]
    out = _ok(env.post("/api/v1/change/rbd_create", {
        "name": name, "unit": unit, "nodes": nodes,
        "edges": [{"source": a, "target": b} for a, b in zip(chain, chain[1:])]}))
    return out.get("rbd_id") or out.get("id")


# ---- a life on two clocks --------------------------------------------------------------------

def test_two_clock_from_params_matches_the_fitted_one(env):  # noqa: F811
    df = fleet()
    body = {"distribution": "weibull_two_clock", "data": df["hours"].tolist(), "second_clock": df["starts"].tolist(),
            "censored": df["c"].tolist(), "unit": "hours"}
    fitted = _ok(env.post("/api/v1/change/model_fit", {**body, "name": "Turbines (fitted)"}))
    doc = env.db.models.find_one({"_id": fitted["model_id"]})
    p = {r["name"]: r["value"] for r in doc["results"]["params"]}
    typed = _ok(env.post("/api/v1/change/model_save", {
        "name": "Turbines (typed)", "distribution": "weibull_two_clock", "params": _params(p), "unit": "hours",
        "usage_rate": 0.125, "notes": "From the fit."}))
    assert typed["saved"] and typed["kind"] == "two_clock" and typed["second_clock_unit"] == "starts"
    assert typed["params"]["k"] == pytest.approx(p["k"]) and typed["usage_rate"] == 0.125
    saved = env.db.models.find_one({"_id": typed["model_id"]})
    assert saved["kind"] == "two_clock" and saved["spec"]["params_only"] and saved["serialized"]

    # Reliability at a rate: the same point values (the typed one has no bounds: no data).
    def at(mid):
        return _ok(env.post("/api/v1/analyse/reliability_at", {"model_id": mid, "times": [1000, 4000],
                                                                 "usage_rate": 0.125}))["points"]
    for a, b in zip(at(fitted["model_id"]), at(typed["model_id"])):
        assert b["reliability"] == pytest.approx(a["reliability"], rel=1e-9)

    # An RBD block at a rate: the same system figure, and the hand calculation.
    figures = []
    for mid in (fitted["model_id"], typed["model_id"]):
        rid = _series(env, f"Turbine {mid[:4]}", {"t": {"saved_model_id": mid, "usage_rate": 0.125}})
        out = _ok(env.post("/api/v1/analyse/rbd", {"rbd_id": rid, "times": [1000.0]}))
        figures.append(out)
    r_fit, r_typed = (f["reliability_at"][0]["reliability"] for f in figures)
    hand = math.exp(-((1000.0 * (1 + p["k"] * 0.125) / p["alpha"]) ** p["beta"]))
    assert r_typed == pytest.approx(r_fit, rel=1e-9) and r_typed == pytest.approx(hand, rel=1e-6)


def test_two_clock_engine_from_parameters_and_its_refusals(env):  # noqa: F811
    """SUP-MIS-02's engine: Weibull on hours + 3 x starts, scale 8,000, shape 1.8; a unit used at
    30 starts in 420 hours ages 1 + 3/14 combined hours per hour."""
    out = _ok(env.post("/api/v1/change/model_save", {
        "name": "Engine", "distribution": "weibull_two_clock", "unit": "hours", "second_clock_unit": "start",
        "params": _params({"alpha": 8000, "beta": 1.8, "k": 3})}))
    assert out["second_clock_unit"] == "starts" and "one start wears it as much as 3 hours" in out["answer"]
    rate = 30 / 420
    got = _ok(env.post("/api/v1/analyse/reliability_at", {"model_id": out["model_id"], "times": [420],
                                                          "usage_rate": rate}))["points"][0]["reliability"]
    assert got == pytest.approx(math.exp(-((420 * (1 + 3 * rate) / 8000) ** 1.8)), rel=1e-9)
    bad = env.post("/api/v1/change/model_save", {"name": "x", "distribution": "weibull_two_clock",
                                                 "params": _params({"alpha": 8000, "beta": 1.8})})
    assert bad.status_code >= 400 and "missing k" in bad.text
    bad = env.post("/api/v1/change/model_save", {"name": "x", "distribution": "weibull_two_clock", "horizon": 10,
                                                 "params": _params({"alpha": 8000, "beta": 1.8, "k": 3})})
    assert bad.status_code >= 400 and "horizon" in bad.text
    bad = env.post("/api/v1/change/model_save", {"name": "x", "distribution": "weibull", "usage_rate": 1,
                                                 "params": _params({"alpha": 8000, "beta": 1.8})})
    assert bad.status_code >= 400 and "usage_rate" in bad.text


# ---- a wear process ----------------------------------------------------------------------------

def _wear_readings():
    import numpy as np

    rng = np.random.default_rng(7)
    rows = []
    for u in range(8):
        w = 0.0
        for k in range(1, 11):
            w += rng.gamma(0.04 * 500, 1 / 48.0)
            rows.append({"item": f"P{u + 1}", "hours": k * 500, "wear": round(w, 5)})
    return pd.DataFrame(rows)


def test_gamma_process_from_params_matches_the_fitted_one(env):  # noqa: F811
    df = _wear_readings()
    ds = _ok(env.post("/api/v1/change/dataset_upload", {"name": "Pads", "csv": df.to_csv(index=False)}))
    fitted = _ok(env.post("/api/v1/change/model_fit_degradation", {
        "name": "Pads (fitted)", "dataset_id": ds["id"], "unit_id_column": "item", "age_column": "hours",
        "value_column": "wear", "threshold": 6, "path": "gamma_process", "y0": 0, "unit": "hours",
        "measurement_unit": "mm"}))
    p = {q["name"]: q["value"] for q in env.db.degradation_models.find_one({"_id": fitted["id"]})["results"]["params"]}
    typed = _ok(env.post("/api/v1/change/model_save", {
        "name": "Pads (typed)", "distribution": "gamma_process", "params": _params(p), "threshold": 6, "y0": 0,
        "unit": "hours", "measurement_unit": "mm"}))
    assert typed["saved"] and typed["model_type"] == "degradation" and typed["process"] == "gamma"
    for key in ("B50", "B10", "B1"):
        assert typed["b_lives"][key]["value"] == pytest.approx(fitted["b_lives"][key]["value"], rel=1e-3)
    assert typed["b_lives"]["B10"]["lower_90"] is None  # no data: no bounds, never invented
    assert typed["wear_block"] == {**fitted["wear_block"]}
    got = _ok(env.post("/api/v1/get/model", {"id": typed["model_id"]}))
    assert got["model_type"] == "degradation"
    listed = _ok(env.post("/api/v1/list/models", {"model_type": "degradation"}))
    assert typed["model_id"] in [m["id"] for m in listed["degradation_models"]]

    # A diagram's wear block linked to each: the same figure from a measured level.
    figures = []
    for mid in (fitted["id"], typed["model_id"]):
        rid = _series(env, f"Pads {mid[:4]}", {"pad": {"wear_model_id": mid}})
        out = _ok(env.post("/api/v1/analyse/rbd", {"rbd_id": rid, "times": [3500.0],
                                                    "current_state": {"pad": {"level": 3.0}}}))
        figures.append(out)
    vals = [f["reliability_at"][0]["reliability"] for f in figures]
    assert vals[1] == pytest.approx(vals[0], rel=1e-9)
    room = 3.0
    assert vals[1] == pytest.approx(stats.gamma.cdf(room, a=p["alpha"] * 3500, scale=1 / p["beta"]), rel=1e-6)
    assert vals[1] < 0.9  # from the measured 3 mm, not from new


def test_the_liner_from_its_measured_wear(env):  # noqa: F811
    """ANA-CVR-06: gamma wear 0.004 an hour, rate 4 per mm, limit 12 mm, read 9.6 mm, in series with
    a motor of MTBF 20,000 h: the next 1,000 hours 0.93808 (the app's typed wear block gives the same)."""
    liner = _ok(env.post("/api/v1/change/model_save", {
        "name": "Liner", "distribution": "gamma_process", "params": _params({"alpha": 0.004, "beta": 4}),
        "threshold": 12, "unit": "hours", "measurement_unit": "mm"}))
    assert liner["mean_rate"] == pytest.approx(0.001)
    motor = {"distribution_id": "exponential", "params": [{"name": "failure_rate", "value": 1 / 20000}]}
    rid = _series(env, "Mill", {"liner": {"wear_model_id": liner["model_id"]}, "motor": motor})
    out = _ok(env.post("/api/v1/analyse/rbd", {"rbd_id": rid, "times": [1000.0],
                                                "current_state": {"liner": {"level": 9.6}}}))
    sf = out["reliability_at"][0]["reliability"]
    assert sf == pytest.approx(0.93807785, abs=1e-6)
    # A falling signal (a thickness worn down to a minimum) is wear lost, as a fit counts it.
    pad = _ok(env.post("/api/v1/change/model_save", {
        "name": "Pad", "distribution": "gamma_process", "params": _params({"alpha": 0.004, "beta": 4}),
        "threshold": 3, "y0": 15, "unit": "hours", "measurement_unit": "mm"}))
    assert pad["wear_block"]["threshold"] == 12 and pad["b_lives"]["B50"]["value"] == pytest.approx(
        liner["b_lives"]["B50"]["value"], rel=1e-9)
    bad = env.post("/api/v1/change/model_save", {"name": "x", "distribution": "gamma_process",
                                                 "params": _params({"alpha": 0.004, "beta": 4})})
    assert bad.status_code >= 400 and "threshold" in bad.text
    from backend.services import degradation as degradation_service
    from backend.services import degradation_export

    doc = degradation_service.get_model(env.db, liner["model_id"], A)
    _, script = degradation_export.export_python(env.db, doc, [A])
    assert "GammaProcessModel(0.004, 4.0" in script
    run = {}
    exec(compile(script, "liner.py", "exec"), run)  # noqa: S102 - our own script
    assert run["model"].mean() == pytest.approx(liner["mean_life"], rel=1e-3)


# ---- Crow-AMSAA ----------------------------------------------------------------------------------

def test_crow_amsaa_from_params_matches_the_app_route(env):  # noqa: F811
    typed = _ok(env.post("/api/v1/change/model_save", {
        "name": "K-2 (typed)", "distribution": "crow_amsaa", "params": _params({"alpha": 502.144, "beta": 1.27174}),
        "horizon": 4000, "unit": "hours"}))
    assert typed["saved"] and typed["kind"] == "recurrent" and typed["beta"] == pytest.approx(1.27174)
    from backend.services import recurrent as recurrent_service

    app_doc = recurrent_service.save_from_params(  # what POST /api/recurrent/from-params saves
        env.db, "K-2 (app)", "crow_amsaa", [{"name": "alpha", "value": 502.144}, {"name": "beta", "value": 1.27174}],
        4000, "hours", A)
    a = env.db.recurrent_models.find_one({"_id": app_doc.id})["results"]
    b = env.db.recurrent_models.find_one({"_id": typed["model_id"]})["results"]
    for key in ("params", "beta", "rocof", "mtbf", "mcf", "horizon", "unit"):
        assert b[key] == a[key], key
    nxt = [_ok(env.post("/api/v1/analyse/next_failure", {"model_id": mid, "age": 4000}))
           for mid in (app_doc.id, typed["model_id"])]
    assert nxt[0] == {**nxt[1], **{k: nxt[0][k] for k in nxt[0] if k in ("model_id", "name", "url")}}
    bad = env.post("/api/v1/change/model_save", {"name": "x", "distribution": "crow_amsaa",
                                                 "params": _params({"alpha": 1, "beta": 1})})
    assert bad.status_code >= 400 and "horizon" in bad.text


def test_a_typed_two_clock_pump_in_a_phased_mission(env):  # noqa: F811
    """SYS-MIS-06: seal life Weibull on hours + 20 x starts (9,000, shape 1.5) on both pumps, either will
    do except in the peak fortnight (336 h, both, 6 starts a day each) then the shoulder (1,824 h, 2 a
    day), the controller exponential MTBF 20,000 h: the summer chance 0.59178."""
    seal = _ok(env.post("/api/v1/change/model_save", {
        "name": "PS-2 seal", "distribution": "weibull_two_clock", "unit": "hours",
        "params": _params({"alpha": 9000, "beta": 1.5, "k": 20})}))["model_id"]
    ctl = {"distribution_id": "exponential", "params": [{"name": "failure_rate", "value": 1 / 20000}]}
    pump = {"saved_model_id": seal, "usage_rate": 0.1093}
    nodes = [{"id": "input", "type": "input"}, {"id": "output", "type": "output"},
             {"id": "ctl", "type": "component", "label": "Controller", "model": ctl},
             {"id": "a", "type": "component", "label": "Pump A", "model": pump},
             {"id": "b", "type": "component", "label": "Pump B", "model": pump},
             {"id": "v", "type": "knode", "label": "Either", "n": 1}]
    edges = [("input", "ctl"), ("ctl", "a"), ("ctl", "b"), ("a", "v"), ("b", "v"), ("v", "output")]
    rid = _ok(env.post("/api/v1/change/rbd_create", {
        "name": "PS-2", "unit": "Hours", "nodes": nodes,
        "edges": [{"source": s, "target": t} for s, t in edges]}))
    rid = rid.get("rbd_id") or rid.get("id")
    m = _ok(env.post("/api/v1/change/rbd_mission", {"rbd_id": rid, "name": "Summer peak", "phases": [
        {"name": "Peak fortnight", "duration": 336, "votes": {"v": 2}, "usage": {"starts": 336 * 6 / 24}},
        {"name": "Shoulder", "duration": 1824, "votes": {"v": 1}, "usage": {"starts": 1824 * 2 / 24}}]}))
    mid = m.get("mission_id") or (m.get("mission") or {}).get("id")
    out = _ok(env.post("/api/v1/analyse/rbd_mission", {"rbd_id": rid, "mission_id": mid}))
    s1 = math.exp(-((336 * (1 + 20 * 0.25) / 9000) ** 1.5))
    s2 = math.exp(-(((336 * 6 + 1824 * (1 + 20 / 12)) / 9000) ** 1.5))
    hand = (s1 ** 2 - (s1 - s2) ** 2) * math.exp(-2160 / 20000)
    got = out["result"]["mission_reliability"]
    assert hand == pytest.approx(0.59178, abs=5e-6)
    assert got == pytest.approx(hand, rel=1e-6), out
