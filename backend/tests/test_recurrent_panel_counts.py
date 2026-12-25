"""Repairable models from counts at inspections (panel counts): each row an
inspection of a system, with the failures found since the one before. The
minimal-repair models are fitted to the counts (each interval-censored) and
the observed MCF is SurPyval's panel-count estimate. Every number is checked
against SurPyval called directly on the same data."""

import io

import mongomock
import numpy as np
import pandas as pd
import pytest
from surpyval.recurrent import CrowAMSAA, PanelCountMCF

from backend import recurrent as rec
from backend.tests import python_scripts
from backend.tests.test_mcp import _call, _ok, env  # noqa: F401 - env is a fixture
from backend.tests.test_recurrent import A, _client

MAPPING = {"i": "pump", "x": "hours", "n": "found", "panel": True}


def _inspections() -> pd.DataFrame:
    """Twelve pumps, each inspected six times at its own hours: the failures
    found since the last inspection, drawn from a Crow-AMSAA process
    (alpha 100 h, beta 1.3), seed 3."""
    rng = np.random.default_rng(3)
    rows = []
    for u in range(12):
        end = rng.uniform(800, 1500)
        prev = 0.0
        for x in np.sort(rng.uniform(0, end, 6)):
            lam = (x / 100) ** 1.3 - (prev / 100) ** 1.3
            rows.append({"pump": f"P{u:02d}", "hours": round(float(x), 1), "found": int(rng.poisson(lam))})
            prev = x
    return pd.DataFrame(rows)


def _intervals(df: pd.DataFrame):
    d = df.sort_values(["pump", "hours"], kind="stable")
    start = d.groupby("pump")["hours"].shift(1).fillna(0.0).to_numpy()
    return np.column_stack([start, d.hours.to_numpy()]), d.pump.to_numpy(), d.found.to_numpy()


@pytest.fixture(scope="module")
def crow():
    payload, _ = rec.fit(_inspections(), MAPPING, "crow_amsaa", "hours")
    return payload


def test_crow_amsaa_matches_surpyval_on_the_intervals(crow):
    x, i, n = _intervals(_inspections())
    ref = CrowAMSAA.fit(x, c=np.full(len(n), 2), n=n, i=i)
    assert [p["value"] for p in crow["params"]] == pytest.approx(list(ref.params), rel=1e-6)
    lo, hi = ref.param_cb("beta", alpha_ci=0.10)
    assert crow["beta_ci"] == pytest.approx([lo, hi], rel=1e-6)
    assert crow["n_events"] == int(n.sum()) == 236 and crow["n_systems"] == 12
    assert crow["end_of_observation"] == pytest.approx(float(x[:, 1].max()))
    assert crow["rocof"] == pytest.approx(float(ref.iif(crow["end_of_observation"])), rel=1e-9)
    assert crow["data_layout"] == "panel" and crow["termination"]["source"] == "inspections"
    assert crow["gof_test"] is None


def test_the_observed_mcf_is_the_panel_count_estimate(crow):
    df = _inspections()
    ref = PanelCountMCF.fit(df.hours, df.found, i=df.pump, how="MLE")
    obs = crow["mcf"]["observed"]
    assert obs["x"] == pytest.approx(list(ref.x)) and obs["mcf"] == pytest.approx(list(ref.mcf_hat), rel=1e-9)
    band = ref.mcf_cb(ref.x, alpha_ci=0.10, n_boot=rec.panel_boots(len(df)), random_state=rec.PANEL_SEED)
    assert obs["lower"] == pytest.approx(list(band[:, 0])) and obs["upper"] == pytest.approx(list(band[:, 1]))
    assert "Wellner and Zhang" in crow["panel"]["method"] and crow["panel"]["inspections"] == len(df)


def test_fit_best_ranks_only_the_minimal_repair_models():
    payload, _ = rec.fit(_inspections(), MAPPING, "best", "hours", gof_test=False)
    sel = payload["selection"]
    ids = {c["id"] for c in sel["candidates"]} | {f["id"] for f in sel["failed"]}
    assert ids <= set(rec.MODELS)
    assert "imperfect_repair" in {f["id"] for f in sel["left_out"]}


@pytest.mark.parametrize("model_id, words", [("grp_i", "needs each failure's time"),
                                             ("jelinski_moranda", "needs each failure's time")])
def test_models_that_need_times_are_refused(model_id, words):
    with pytest.raises(rec.FitError, match=words):
        rec.fit(_inspections(), MAPPING, model_id, "hours")


def test_bad_counts_are_refused_in_words():
    df = _inspections()
    with pytest.raises(rec.FitError, match="need n"):
        rec.fit(df, {"i": "pump", "x": "hours", "panel": True}, "crow_amsaa", "hours")
    bad = df.copy()
    bad.loc[0, "found"] = -1
    with pytest.raises(rec.FitError, match="whole number"):
        rec.fit(bad, MAPPING, "crow_amsaa", "hours")
    dup = pd.concat([df, df.head(1)])
    with pytest.raises(rec.FitError, match="two inspections"):
        rec.fit(dup, MAPPING, "crow_amsaa", "hours")


@pytest.fixture()
def api(monkeypatch):
    from backend.auth import get_current_user

    client, app = _client(monkeypatch, mongomock.MongoClient()["reliafy_test"])
    app.dependency_overrides[get_current_user] = lambda: {"uid": A, "email": "x@x.com", "name": "X"}
    try:
        yield client
    finally:
        app.dependency_overrides.clear()


def test_saved_reopens_and_downloads_as_python(api, crow, tmp_path):
    buf = io.StringIO()
    _inspections().to_csv(buf, index=False)
    form = {"i": "pump", "x": "hours", "n": "found", "panel": "true", "unit": "hours", "model": "crow_amsaa",
            "name": "Pump inspections"}
    r = api.post("/api/recurrent/models", data=form, files={"file": ("d.csv", buf.getvalue().encode(), "text/csv")})
    assert r.status_code == 200, r.text
    mid = r.json()["id"]
    res = api.get(f"/api/recurrent/models/{mid}").json()["results"]
    assert res["data_layout"] == "panel"
    assert [p["value"] for p in res["params"]] == pytest.approx([p["value"] for p in crow["params"]], rel=1e-9)
    calc = api.post(f"/api/recurrent/models/{mid}/calculate", json={"t": 1000}).json()
    assert calc  # the Calculator answers from the fitted process
    src = api.get(f"/api/recurrent/models/{mid}/export.py").text
    assert "interval-censored" in src
    out = python_scripts.run(src, tmp_path)
    for p in res["params"]:
        python_scripts.close(out[f"Parameter {p['name']}"]["value"], p["value"])
        python_scripts.close(out[f"Parameter {p['name']}"]["low"], p["ci"][0])
    python_scripts.close(out["Failures"]["value"], res["n_events"])
    python_scripts.close(out["ROCOF at end"]["value"], res["rocof"])


@pytest.mark.usefixtures("mcp_on")
def test_mcp_fits_inline_counts(env, crow):  # noqa: F811
    df = _inspections()
    out = _ok(_call(env.token[A], "change", {"action": "model_fit_recurrent", "save": False, "model": "crow_amsaa",
                                             "times": df.hours.tolist(), "systems": df.pump.tolist(),
                                             "counts": df.found.tolist(), "unit": "hours"}))
    assert out["n_events"] == 236
    assert [p["value"] for p in out["params"]] == pytest.approx([p["value"] for p in crow["params"]], rel=1e-9)
