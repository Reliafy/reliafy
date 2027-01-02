"""Accelerated life Best fit: every distribution and life-stress relationship
the page offers, ranked with the same table and rules as non-repairable Best
fit (AIC unless asked; under 2 apart a tie). Each score is checked against
SurPyval's own AcceleratedLife fit of that pair; the winner's payload is the
direct fit's; a saved model keeps the winner and the ranking; MCP, the REST
form and Download as Python give the same ranking."""

import matplotlib

matplotlib.use("Agg")

import mongomock
import numpy as np
import pandas as pd
import pytest
import surpyval as sp
from fastapi.testclient import TestClient
from surpyval import AcceleratedLife

from backend import alt
from backend.tests.python_scripts import run
from backend.tests.test_mcp import A, _call, _err, _ok, env  # noqa: F401 - env is a fixture

OWNER = "user-alt-best"


def _celsius(seed=11):
    """Temperatures in °C, a few still running: the app fits them in kelvin."""
    np.random.seed(seed)
    rows = []
    for c in (85.0, 105.0, 125.0):
        life = 0.05 * np.exp(4500.0 / (c + 273.15))
        for i, xv in enumerate(np.abs(sp.Weibull.random(20, life, 2.0))):
            cap = life * 1.3
            rows.append({"hours": round(float(min(xv, cap)), 3), "temp_C": c, "cens": int(xv > cap)})
    return pd.DataFrame(rows)


def _volts(seed=21):
    rng = np.random.default_rng(seed)
    rows = []
    for v in (20.0, 25.0, 30.0, 35.0):
        life = 5e6 * v ** -3.0
        for t in life * rng.weibull(1.8, 12):
            rows.append({"hours": round(float(t), 3), "kV": v})
    return pd.DataFrame(rows)


SPEC = {"mapping": {"x": "hours", "c": "cens"}, "stress_cols": ["temp_C"], "stress_labels": ["temp_C"],
        "stress_units": ["°C"], "distribution_id": "best", "life_model_id": "best", "unit": "hours"}


def _own_scores(df, kelvin=True):
    """SurPyval directly, per pair: (aic, B10 at 45 °C)."""
    T = df["temp_C"].to_numpy(float) + (273.15 if kelvin else 0.0)
    out = {}
    for d in alt.ALT_DISTRIBUTIONS:
        for lm in ("arrhenius", "eyring", "inverse_power", "linear"):
            m = AcceleratedLife(alt.DISTRIBUTIONS[d]["dist"], alt.LIFE_MODELS[lm]["model"]).fit(
                x=df["hours"].to_numpy(float), Z=T.reshape(-1, 1), c=df["cens"].to_numpy(int))
            out[f"{lm}-{d}"] = (m.aic(), float(np.ravel(m.qf(0.1, np.array([[45 + 273.15]])))[0]), m.k)
    return out


def test_best_fit_ranks_every_pair_by_surpyvals_own_aic():
    df = _celsius()
    payload, _, spec = alt.fit_best(df, SPEC, use_stress=[45.0])
    sel = payload["selection"]
    own = _own_scores(df)
    rows = {r["id"]: r for r in sel["candidates"]}
    # Five distributions by the four one-stress relationships, none left out.
    assert set(rows) == set(own) and len(rows) == 20 and "failed" not in sel
    for rid, (aic, b10, k) in own.items():
        assert rows[rid]["aic"] == pytest.approx(aic, rel=1e-6)
        assert rows[rid]["b10_use"] == pytest.approx(b10, rel=1e-4)
        assert rows[rid]["k"] == k
    aics = [r["aic"] for r in sel["candidates"]]
    assert aics == sorted(aics) and sel["candidates"][0]["delta"] == 0
    best_id = min(own, key=lambda r: own[r][0])
    assert sel["candidates"][0]["id"] == best_id
    # The winner's payload is the direct fit's, and the spec keeps it (in kelvin).
    lm, d = best_id.split("-")
    assert (payload["life_model_id"], payload["distribution_id"]) == (lm, d)
    assert (spec["life_model_id"], spec["distribution_id"]) == (lm, d) and spec["kelvin_from"] == ["°C"]
    direct, _ = alt.fit(df, SPEC["mapping"], ["temp_C"], d, lm, "hours", ["temp_C"], ["°C"], ["°C"])
    assert [p["value"] for p in payload["coefficients"]] == pytest.approx([p["value"] for p in direct["coefficients"]])
    assert sel["over"] == ["distributions", "life-stress relationships"]
    assert "kelvin for every candidate" in sel["summary"]


def test_one_choice_fixed_ranks_the_other():
    df = _celsius()
    payload, _, _ = alt.fit_best(df, {**SPEC, "distribution_id": "weibull"})
    assert {r["distribution_id"] for r in payload["selection"]["candidates"]} == {"weibull"}
    assert len(payload["selection"]["candidates"]) == 4 and payload["selection"]["over"] == ["life-stress relationships"]
    payload, _, _ = alt.fit_best(df, {**SPEC, "life_model_id": "arrhenius"})
    assert {r["life_model_id"] for r in payload["selection"]["candidates"]} == {"arrhenius"}
    assert len(payload["selection"]["candidates"]) == 5 and payload["selection"]["over"] == ["distributions"]


def test_tied_candidates_say_how_far_the_choice_moves_b10_at_use():
    df = _celsius()
    payload, _, _ = alt.fit_best(df, SPEC, use_stress=[45.0])
    sel = payload["selection"]
    tied = [r for r in sel["candidates"] if r["delta"] < 2]
    assert len(tied) > 1
    lo, hi = min(r["b10_use"] for r in tied), max(r["b10_use"] for r in tied)
    note = next(g for g in sel["guidance"] if g.startswith("At the use stress"))
    assert alt._sig4(lo) in note and alt._sig4(hi) in note and "hours" in note
    assert alt._sig4(74452.3) == "74,450" and alt._sig4(12.345) == "12.35"


def test_a_stress_that_is_not_a_temperature_leaves_the_thermal_forms_out():
    df = _volts()
    spec = {"mapping": {"x": "hours"}, "stress_cols": ["kV"], "stress_units": ["kV"],
            "distribution_id": "best", "life_model_id": "best", "unit": "hours"}
    payload, _, resolved = alt.fit_best(df, spec)
    sel = payload["selection"]
    assert {r["life_model_id"] for r in sel["candidates"]} == {"inverse_power", "linear"}
    refused = {f["id"] for f in sel["failed"]}
    assert refused == {f"{lm}-{d}" for lm in ("arrhenius", "eyring") for d in alt.ALT_DISTRIBUTIONS}
    assert all("temperature" in f["reason"] for f in sel["failed"])
    assert "kelvin_from" not in resolved
    assert [c for c in resolved["chosen_by"]["candidates"] if c[1] in ("arrhenius", "eyring")] == []


def test_bad_choices_are_refused():
    df = _celsius()
    with pytest.raises(alt.FitError, match="criterion"):
        alt.fit_best(df, SPEC, criterion="r2")
    with pytest.raises(alt.FitError, match="Unknown ALT distribution"):
        alt.fit_best(df, {**SPEC, "distribution_id": "cauchy"})
    with pytest.raises(alt.FitError, match="use stress"):
        alt.fit_best(df, SPEC, use_stress=[45.0, 3.0])


# ---- the REST form, the saved model and Download as Python -------------------

@pytest.fixture()
def client(monkeypatch):
    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    monkeypatch.setattr(db, "_db", mongomock.MongoClient()["reliafy_test"])
    monkeypatch.setattr(db, "_simulated", True)
    app.dependency_overrides[get_current_user] = lambda: {"uid": OWNER, "email": f"{OWNER}@x.org", "name": OWNER}
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


FORM = {"x": "hours", "c": "cens", "s1": "temp_C", "s1_unit": "°C", "distribution": "best",
        "life_model": "best", "unit": "hours"}


def test_preview_and_save_keep_the_winner_and_the_ranking(client, tmp_path):
    csv = _celsius().to_csv(index=False).encode()
    r = client.post("/api/alt/fit", data={**FORM, "use_stress": "[45]"}, files={"file": ("a.csv", csv, "text/csv")})
    assert r.status_code == 200, r.text
    prev = r.json()
    sel = prev["results"]["selection"]
    assert len(sel["candidates"]) == 20 and "b10_use" in sel["candidates"][0]
    assert prev["spec"]["distribution_id"] == prev["results"]["distribution_id"] != "best"

    r = client.post("/api/alt/models", data={**FORM, "name": "Caps", "use_stress": "[45]"},
                    files={"file": ("a.csv", csv, "text/csv")})
    assert r.status_code == 200, r.text
    saved = r.json()
    assert saved["spec"]["chosen_by"]["method"] == "best"
    assert saved["results"]["selection"]["candidates"][0]["id"] == sel["candidates"][0]["id"]
    # The page's checks and Calculator refit the winner, not Best fit.
    mid = saved["id"]
    ev = client.post(f"/api/alt/models/{mid}/evaluate", json={"use_stress": [318.15]})
    assert ev.status_code == 200, ev.text

    # Download as Python ranks the same candidates by the same AIC.
    src = client.get(f"/api/alt/models/{mid}/export.py").text
    out = run(src, tmp_path)["_stdout"]
    for row in saved["results"]["selection"]["candidates"]:
        assert f"{row['name']} ({row['k']} parameters): AIC {row['aic']:.3f}" in out

    # criterion is Best fit's only.
    r = client.post("/api/alt/fit", data={**FORM, "distribution": "weibull", "life_model": "arrhenius",
                                          "criterion": "bic"}, files={"file": ("a.csv", csv, "text/csv")})
    assert r.status_code == 422 and "Best fit" in r.json()["detail"]
    r = client.post("/api/alt/fit", data={**FORM, "criterion": "bic"}, files={"file": ("a.csv", csv, "text/csv")})
    assert r.status_code == 200 and r.json()["results"]["selection"]["criterion"] == "bic"


# ---- MCP (and so REST /api/v1 and the CLI) ----------------------------------

@pytest.mark.usefixtures("mcp_on")
def test_mcp_best_fit_reports_the_ranking(env):
    df = _celsius()
    out = _ok(_call(env.token[A], "change", {
        "action": "model_fit_alt", "name": "Caps best", "life_model": "best", "distribution": "best",
        "data": df["hours"].tolist(), "censored": df["cens"].tolist(), "stresses": [[t] for t in df["temp_C"]],
        "stress_units": ["°C"], "unit": "hours", "use_stress": [45]}))
    ref, _, _ = alt.fit_best(df, SPEC, use_stress=[45.0])
    ranking = out["best_fit"]["ranking"]
    assert [r["name"] for r in ranking] == [r["name"] for r in ref["selection"]["candidates"]]
    assert ranking[0]["aic"] == pytest.approx(ref["selection"]["candidates"][0]["aic"])
    assert ranking[0]["b10_at_use"] == pytest.approx(ref["selection"]["candidates"][0]["b10_use"])
    assert out["life_model"] == ref["life_model"] and out["distribution"] == ref["distribution"]
    msg = _err(_call(env.token[A], "change", {"action": "model_fit_alt", "name": "x", "criterion": "bic",
                                               "data": [1, 2, 3], "stresses": [[300], [350], [400]]}))
    assert "Best fit only" in msg
