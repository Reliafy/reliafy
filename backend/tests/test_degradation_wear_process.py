"""Wear processes on the Degradation page: gamma (wear only grows) and Wiener
(it can dip) fitted to readings with a limit. Each number is checked against
a value worked out independently: the gamma MLE by our own likelihood of the
increments (Gamma(alpha·dt, rate beta)), the Wiener MLE in closed form
(mu = sum dy / sum dt, sigma² = mean((dy - mu dt)² / dt)), the B-lives by the
first-passage formulas, and the B-lives' 90% one-sided lower bounds where
SurPyval's 90% upper bound on F crosses the share. Then the save, Download as
Python, tracked items (refused), MCP, and an RBD wear block linked to the
saved model (it follows a refit)."""

import matplotlib

matplotlib.use("Agg")

import mongomock
import numpy as np
import pandas as pd
import pytest
from scipy import optimize, special, stats

from backend import wear_process as wp
from backend.tests import python_scripts
from backend.tests.test_mcp import A, _call, _err, _ok, env  # noqa: F401 - env is a fixture

LIMIT = 6.0
MAP = {"i": "item", "x": "hours", "y": "wear"}


def _readings(seed=7, alpha=0.04, beta=48.0, n_items=8, step=500.0, n_reads=10):
    """Gamma-process wear from new (0 mm at 0 h), read every ``step`` hours."""
    rng = np.random.default_rng(seed)
    rows = []
    for u in range(n_items):
        w = 0.0
        for k in range(1, n_reads + 1):
            w += rng.gamma(alpha * step, 1.0 / beta)
            rows.append({"item": f"P{u + 1}", "hours": k * step, "wear": round(w, 5)})
    return pd.DataFrame(rows)


def _increments(df, with_start):
    dts, dys = [], []
    for _, g in df.groupby("item"):
        t, y = g["hours"].to_numpy(float), g["wear"].to_numpy(float)
        if with_start:
            t, y = np.r_[0.0, t], np.r_[0.0, y]
        dts += list(np.diff(t))
        dys += list(np.diff(y))
    return np.array(dts), np.array(dys)


def _own_gamma(df, with_start=True):
    dt, dy = _increments(df, with_start)

    def nll(p):
        return -np.sum(stats.gamma.logpdf(dy, a=np.exp(p[0]) * dt, scale=1.0 / np.exp(p[1])))

    r = optimize.minimize(nll, [np.log(0.04), np.log(48.0)], method="Nelder-Mead",
                          options={"xatol": 1e-11, "fatol": 1e-12, "maxiter": 10000})
    return np.exp(r.x)


def _gamma_b(alpha, beta, p, d=LIMIT):
    """First passage of a gamma process to d: F(t) = Q(alpha·t, beta·d), the regularised upper gamma."""
    return optimize.brentq(lambda t: special.gammaincc(alpha * t, beta * d) - p, 1.0, 1e7)


def _wiener_b(mu, sigma, p, d=LIMIT):
    """First passage of a Wiener process with drift: the inverse Gaussian F(t)."""
    def F(t):
        s = sigma * np.sqrt(t)
        return stats.norm.cdf((mu * t - d) / s) + np.exp(2 * mu * d / sigma**2) * stats.norm.cdf((-d - mu * t) / s)

    return optimize.brentq(lambda t: F(t) - p, 1.0, 1e7)


def test_gamma_matches_our_own_likelihood_and_first_passage():
    df = _readings()
    payload, model = wp.fit(df, MAP, LIMIT, "gamma", y0=0.0, unit="hours", measurement_unit="mm")
    a, b = _own_gamma(df, with_start=True)
    params = {p["name"]: p for p in payload["params"]}
    assert params["alpha"]["value"] == pytest.approx(a, rel=1e-4)
    assert params["beta"]["value"] == pytest.approx(b, rel=1e-4)
    assert payload["mean_rate"] == pytest.approx(a / b, rel=1e-4)
    # Every interval is 90% two-sided and holds its value.
    for p in payload["params"]:
        assert p["level"] == 0.9 and p["side"] == "two-sided" and p["ci"][0] < p["value"] < p["ci"][1]
    b_lives = {r["p"]: r for r in payload["life"]["b_lives"]}
    for p in (0.5, 0.1, 0.01):
        assert b_lives[p]["value"] == pytest.approx(_gamma_b(a, b, p), rel=1e-3)
    # The start reading at (0, y0) counts: one more increment per item.
    assert payload["n_increments"] == len(df) and payload["n_start_readings"] == 8


def test_without_a_new_parts_wear_only_the_steps_between_readings_count():
    df = _readings()
    payload, _ = wp.fit(df, MAP, LIMIT, "gamma", y0=None)
    a, b = _own_gamma(df, with_start=False)
    params = {p["name"]: p["value"] for p in payload["params"]}
    assert params["alpha"] == pytest.approx(a, rel=1e-4) and params["beta"] == pytest.approx(b, rel=1e-4)
    assert payload["y0_given"] is False and payload["n_increments"] == len(df) - 8


def test_wiener_matches_the_closed_form_mle_and_first_passage():
    df = _readings(seed=11)
    payload, _ = wp.fit(df, MAP, LIMIT, "wiener", y0=0.0)
    dt, dy = _increments(df, True)
    mu = dy.sum() / dt.sum()
    sigma = np.sqrt(np.mean((dy - mu * dt) ** 2 / dt))
    params = {p["name"]: p["value"] for p in payload["params"]}
    assert params["mu"] == pytest.approx(mu, rel=1e-6)
    assert params["sigma"] == pytest.approx(sigma, rel=1e-4)
    b10 = next(r for r in payload["life"]["b_lives"] if r["p"] == 0.1)
    assert b10["value"] == pytest.approx(_wiener_b(mu, sigma, 0.1), rel=1e-3)


@pytest.mark.parametrize("process", ["gamma", "wiener"])
def test_b_life_lower_bounds_are_where_the_90pc_upper_bound_on_f_crosses(process):
    df = _readings(seed=3)
    payload, model = wp.fit(df, MAP, LIMIT, process, y0=0.0)
    for row in payload["life"]["b_lives"]:
        if row["p"] == 0.5:
            assert "lower" not in row
            continue
        assert row["level"] == 0.9 and row["side"] == "lower"
        assert row["lower"] < row["value"]
        f_up = float(np.ravel(model.cb(np.array([row["lower"]]), on="ff", alpha_ci=0.1, bound="upper"))[0])
        assert f_up == pytest.approx(row["p"], rel=0.02)
    curves = payload["life"]["curves"]
    assert curves["level"] == 0.9 and curves["side"] == "two-sided"
    assert all(lo <= s + 1e-12 and s <= up + 1e-12
               for lo, s, up in zip(curves["lower"], curves["sf"], curves["upper"]))


@pytest.mark.parametrize("process", ["gamma", "wiener"])
@pytest.mark.parametrize("seed", [1, 3, 7])
def test_the_band_holds_its_digits_where_the_limit_is_almost_never_reached(process, seed):
    """SurPyval 0.32 differences the smaller of sf and ff, so where F is tiny
    the Wald band no longer reads 1 (or 0) at isolated times; the page uses it
    as is (the old F < 1e-9 workaround is gone). There the band hugs the curve
    and every point is finite and ordered."""
    payload, model = wp.fit(_readings(seed=seed), MAP, LIMIT, process, y0=0.0)
    curves = payload["life"]["curves"]
    sf = np.array(curves["sf"], dtype=float)
    lo, up = np.array(curves["lower"], dtype=float), np.array(curves["upper"], dtype=float)
    tiny = (1.0 - sf) < 1e-9
    assert tiny.sum() > 50
    raw = np.asarray(model.cb(np.array(curves["x"]), on="sf", alpha_ci=0.1, bound="two-sided"), dtype=float)
    assert np.all(np.isfinite(raw[tiny]))
    assert np.all((raw[tiny, 0] <= sf[tiny] + 1e-12) & (sf[tiny] <= raw[tiny, 1] + 1e-12))
    assert np.all(1.0 - lo[tiny] < 1e-5) and np.all(np.abs(up[tiny] - sf[tiny]) < 1e-8)


def test_a_falling_signal_is_fitted_as_wear_lost():
    df = _readings(seed=5)
    up, _ = wp.fit(df, MAP, LIMIT, "gamma", y0=0.0)
    down_df = df.assign(wear=10.0 - df["wear"])
    down, _ = wp.fit(down_df, MAP, 10.0 - LIMIT, "gamma", y0=10.0)
    assert down["falling"] is True
    assert [p["value"] for p in down["params"]] == pytest.approx([p["value"] for p in up["params"]], rel=1e-6)
    assert down["life"]["b_lives"][1]["value"] == pytest.approx(up["life"]["b_lives"][1]["value"], rel=1e-6)
    # Its RBD block counts wear lost from new: 4 mm to the limit, from 0.
    assert down["wear_block"]["threshold"] == pytest.approx(LIMIT) and "y0" not in down["wear_block"]


def test_a_gamma_process_refuses_wear_that_goes_down():
    df = _readings()
    df.loc[3, "wear"] = df.loc[2, "wear"] - 0.2
    with pytest.raises(wp.FitError, match="Wiener"):
        wp.fit(df, MAP, LIMIT, "gamma", y0=0.0)


# ---- the page's API, Download as Python, tracked items ----------------------

@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    test_db = mongomock.MongoClient()["reliafy_test"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    app.dependency_overrides[get_current_user] = lambda: {"uid": "user-wp", "email": "wp@x.org", "name": "wp"}
    c = TestClient(app)
    c.db = test_db
    try:
        yield c
    finally:
        app.dependency_overrides.clear()


FORM = {"i": "item", "x": "hours", "y": "wear", "threshold": str(LIMIT), "path": "gamma_process", "y0": "0",
        "unit": "hours", "measurement_unit": "mm"}


def test_save_export_and_tracked_items(client, tmp_path):
    df = _readings()
    csv = df.to_csv(index=False).encode()
    r = client.post("/api/degradation/fit", data=FORM, files={"file": ("w.csv", csv, "text/csv")})
    assert r.status_code == 200, r.text
    prev = r.json()
    assert prev["results"]["model_type"] == "process" and prev["spec"]["y0"] == 0.0
    assert "distribution_id" not in prev["spec"]

    r = client.post("/api/degradation/models", data={**FORM, "name": "Pad wear"},
                    files={"file": ("w.csv", csv, "text/csv")})
    assert r.status_code == 200, r.text
    mid = r.json()["id"]
    got = client.get(f"/api/degradation/models/{mid}").json()
    res = got.get("results", got)
    a, b = _own_gamma(df)
    assert {p["name"]: p["value"] for p in res["params"]}["alpha"] == pytest.approx(a, rel=1e-4)

    # Download as Python prints the same numbers.
    src = client.get(f"/api/degradation/models/{mid}/export.py").text
    out = python_scripts.run(src, tmp_path)
    b_lives = {r["p"]: r for r in res["life"]["b_lives"]}
    assert out["alpha"]["value"] == pytest.approx(a, rel=1e-4)
    assert out["B10"]["value"] == pytest.approx(b_lives[0.1]["value"], rel=1e-5)
    assert out["B10"]["bound"] == pytest.approx(b_lives[0.1]["lower"], rel=1e-5)
    assert out["Mean wear rate"]["value"] == pytest.approx(res["mean_rate"], rel=1e-5)

    # Tracked items need a path model: refused, plainly.
    r = client.post(f"/api/degradation/models/{mid}/items", json={"name": "Pad 9", "measurements": [{"t": 500, "y": 0.4}]})
    assert r.status_code in (400, 422) and "path model" in r.json()["detail"]

    # A wear block linked to it takes its current fit, on every read and analysis.
    from backend.services import rbd_live_models

    graph = {"nodes": [{"id": "pad", "type": "component",
                        "data": {"label": "Pad", "model": {"kind": "wear", "source": "saved",
                                                           "modelId": f"degradation:{mid}"}}}], "edges": []}
    fresh = rbd_live_models.refresh(client.db, graph, ["user-wp"])
    m = fresh["nodes"][0]["data"]["model"]
    assert m["process"] == "gamma" and m["alpha"] == pytest.approx(a, rel=1e-4)
    assert m["threshold"] == LIMIT and m["level_unit"] == "mm" and m["name"] == "Pad wear"
    assert m["source"] == "saved" and m["modelId"] == f"degradation:{mid}"


def test_a_linked_block_normalises_and_builds():
    from backend.services import rbd_graph, rbd_wear

    payload, _ = wp.fit(_readings(), MAP, LIMIT, "gamma", y0=0.0, unit="hours", measurement_unit="mm")
    block = {**payload["wear_block"], "source": "saved", "modelId": "degradation:abc"}
    norm = rbd_graph.normalize_model(block, "Pad")
    assert norm["source"] == "saved" and norm["modelId"] == "degradation:abc" and norm["process"] == "gamma"
    # An agent's saved_model_id alone: linked, filled on the next read.
    bare = rbd_graph.normalize_model({"kind": "wear", "saved_model_id": "abc"}, "Pad")
    assert bare == {"kind": "wear", "source": "saved", "modelId": "degradation:abc"}
    life = rbd_wear.build(block, "Pad")
    b10 = next(r for r in payload["life"]["b_lives"] if r["p"] == 0.1)["value"]
    assert float(np.ravel(life.ff(np.array([b10])))[0]) == pytest.approx(0.1, rel=1e-3)
    assert rbd_wear.linked_id({"kind": "wear", "saved_model_id": "abc"}) == "degradation:abc"


# ---- MCP (and so REST /api/v1 and the CLI) ----------------------------------

@pytest.mark.usefixtures("mcp_on")
def test_mcp_fits_a_gamma_process(env):
    df = _readings()
    ds = _ok(_call(env.token[A], "change", {"action": "dataset_upload", "name": "Pads", "csv": df.to_csv(index=False)}))
    out = _ok(_call(env.token[A], "change", {
        "action": "model_fit_degradation", "name": "Pads", "dataset_id": ds["id"], "unit_id_column": "item",
        "age_column": "hours", "value_column": "wear", "threshold": LIMIT, "path": "gamma_process", "y0": 0,
        "unit": "hours", "measurement_unit": "mm", "dry_run": True}))
    a, b = _own_gamma(df)
    params = {p["name"]: p["value"] for p in out["params"]}
    assert params["alpha"] == pytest.approx(a, rel=1e-3) and out["wear_block"]["kind"] == "wear"
    assert out["b_lives"]["B10"]["lower_90"] < out["b_lives"]["B10"]["value"]
    msg = _err(_call(env.token[A], "change", {
        "action": "model_fit_degradation", "name": "x", "dataset_id": ds["id"], "unit_id_column": "item",
        "age_column": "hours", "value_column": "wear", "threshold": LIMIT, "y0": 0, "dry_run": True}))
    assert "wear process" in msg
