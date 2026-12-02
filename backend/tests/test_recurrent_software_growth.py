"""Software reliability growth models on the Repairable page: Goel-Okumoto,
Yamada delayed S-shaped, inflection S-shaped and Musa-Okumoto, each a
Poisson process fitted by SurPyval.

The firmware test: 45 defects found in 400 hours of testing (drawn from a
Goel-Okumoto process with a = 60, b = 0.006, seed 11). The expected values
were worked out independently: Goel-Okumoto's own maximum likelihood
(a = n / (1 - e^(-bT)), b by a one-line root) gives a = 48.0, so about 3.0
defects left; a finding rate of 2.09 per 100 h at 400 h; 2.26 more expected
in the next 200 h; 95% of all defects found by 433 h, 33 h more.
"""

import io
import math

import mongomock
import numpy as np
import pandas as pd
import pytest
import surpyval
from scipy.optimize import brentq

from backend import recurrent as rec
from backend.tests import python_scripts
from backend.tests.test_mcp import _call, _ok, env  # noqa: F401 - env is a fixture
from backend.tests.test_recurrent import A, _client

T_END = 400.0
MAPPING = {"x": "test_hours", "one_stream": True}


def _defects() -> pd.DataFrame:
    rng = np.random.default_rng(11)
    a, b = 60.0, 0.006
    n = rng.poisson(a * (1 - math.exp(-b * T_END)))
    u = rng.uniform(size=n)
    times = np.sort(-np.log(1 - u * (1 - math.exp(-b * T_END))) / b)
    return pd.DataFrame({"defect": [f"D{k + 1:02d}" for k in range(n)], "test_hours": np.round(times, 1)})


def _csv() -> bytes:
    buf = io.StringIO()
    _defects().to_csv(buf, index=False)
    return buf.getvalue().encode()


def _own_mle(t: np.ndarray, T: float) -> tuple[float, float]:
    """Goel-Okumoto's maximum likelihood by hand: b solves
    n/b - sum(t) - n T e^(-bT) / (1 - e^(-bT)) = 0, then a = n / (1 - e^(-bT))."""
    n = len(t)

    def g(b):
        return n / b - t.sum() - n * T * math.exp(-b * T) / (1 - math.exp(-b * T))

    b = brentq(g, 1e-6, 1.0)
    return n / (1 - math.exp(-b * T)), b


@pytest.fixture(scope="module")
def go():
    payload, _ = rec.fit(_defects(), MAPPING, "goel_okumoto", "hours", gof_test=False, record_end=T_END)
    return payload


def test_the_package_version_is_the_pinned_one():
    from importlib.metadata import version

    assert version("surpyval") == "0.29"


def test_goel_okumoto_matches_the_independent_values(go):
    t = _defects().test_hours.to_numpy(dtype=float)
    a, b = _own_mle(t, T_END)
    params = {p["name"]: p["value"] for p in go["params"]}
    assert params["a"] == pytest.approx(a, rel=1e-4) and params["a"] == pytest.approx(48.018, abs=0.01)
    assert params["b"] == pytest.approx(b, rel=1e-4) and params["b"] == pytest.approx(0.006918, abs=1e-6)
    f = go["faults"]
    assert f["finite"] and f["found"] == 45 and not f["per_system"]
    assert go["beta"] is None and go["beta_ci"] is None  # not a power law: no growth shape
    assert f["remaining"] == pytest.approx(a - 45, abs=1e-3)
    assert f["remaining"] == pytest.approx(3.018, abs=0.1)
    assert f["total"] == pytest.approx(a, rel=1e-4)
    assert f["share_found"] == pytest.approx(45 / a, rel=1e-3)
    # The failure rate now: a b e^(-bT), 2.09 per 100 hours.
    assert go["rocof"] * 100 == pytest.approx(2.0876, abs=1e-3)
    assert go["rocof_ci"][0] < go["rocof"] < go["rocof_ci"][1]
    # 95% of all faults found at ln(20) / b: 433 h, 33 h more.
    to = f["to_share"]
    assert to["share"] == 0.95 and not to["reached"]
    assert to["at"] == pytest.approx(math.log(20) / b, rel=1e-4) and round(to["at"]) == 433
    assert round(to["more"]) == 33
    assert to["ci"][0] < to["at"] < to["ci"][1]


def test_the_bounds_are_surpyvals_at_90_percent(go):
    t = _defects().test_hours.to_numpy(dtype=float)
    m = surpyval.GoelOkumoto.fit(np.r_[t, T_END], c=np.r_[np.zeros(t.size), 1], i=np.ones(t.size + 1))
    f = go["faults"]
    assert f["remaining_ci"] == pytest.approx(list(m.remaining_faults_cb(T_END, alpha_ci=0.10)), rel=1e-6)
    assert f["total_ci"] == pytest.approx(list(m.param_cb("a", alpha_ci=0.10)), rel=1e-6)
    assert f["remaining_ci"][0] < f["remaining"] < f["remaining_ci"][1]
    assert go["ci_level"] == 0.9 and f["level"] == 0.9
    assert "mle" == go["fit_method"]["id"] and "software reliability growth" in go["fit_method"]["text"]


@pytest.mark.parametrize("model_id", ["yamada_delayed_s", "inflection_s"])
def test_the_s_shaped_models_give_the_faults_left(model_id):
    payload, _ = rec.fit(_defects(), MAPPING, model_id, "hours", gof_test=False, record_end=T_END)
    t = _defects().test_hours.to_numpy(dtype=float)
    fitter = rec.MODELS[model_id]["fitter"]
    ref = fitter.fit(np.r_[t, T_END], c=np.r_[np.zeros(t.size), 1], i=np.ones(t.size + 1))
    assert [p["value"] for p in payload["params"]] == pytest.approx(list(ref.params), rel=1e-5)
    f = payload["faults"]
    assert f["finite"]
    assert f["remaining"] == pytest.approx(float(ref.remaining_faults(T_END)), rel=1e-6)
    assert f["total"] == pytest.approx(float(ref.params[0]), rel=1e-6)
    assert np.isfinite(payload["rocof"]) and payload["growth"] is None and payload["beta"] is None


def test_musa_okumoto_has_no_faults_left_and_says_why():
    payload, _ = rec.fit(_defects(), MAPPING, "musa_okumoto", "hours", gof_test=False, record_end=T_END)
    f = payload["faults"]
    assert f["finite"] is False and "total" not in f and "without limit" in f["reason"]
    assert [p["name"] for p in payload["params"]] == ["lambda0", "theta"]
    # λ(T) = λ0 / (1 + λ0 θ T)
    lam0, theta = (p["value"] for p in payload["params"])
    assert payload["rocof"] == pytest.approx(lam0 / (1 + lam0 * theta * T_END), rel=1e-9)


def test_no_growth_is_refused_in_plain_words():
    df = pd.DataFrame({"t": [100.0, 180, 240, 280, 300, 330, 350, 370, 385, 395]})
    with pytest.raises(rec.FitError, match="no reliability growth") as err:
        rec.fit(df, {"x": "t", "one_stream": True}, "goel_okumoto", "hours", gof_test=False, record_end=400)
    assert "aic()" not in str(err.value) and "Crow-AMSAA" in str(err.value)


def test_fit_best_ranks_them_and_a_tie_with_cox_lewis_goes_to_goel_okumoto():
    payload, _ = rec.fit(_defects(), MAPPING, "best", "hours", gof_test=False, record_end=T_END)
    sel = payload["selection"]
    ranked = {c["id"]: c for c in sel["candidates"]}
    assert {"goel_okumoto", "yamada_delayed_s", "inflection_s", "musa_okumoto"} <= set(ranked)
    # A falling Cox-Lewis rate is Goel-Okumoto written another way: the same likelihood.
    assert ranked["goel_okumoto"]["aic"] == pytest.approx(ranked["cox_lewis"]["aic"], abs=1e-4)
    assert sel["winner"]["id"] == "goel_okumoto" and payload["faults"]["finite"]


def test_parameter_draws_keep_psi_on_its_own_scale():
    from backend import recurrent_forecast as rf

    _, cache_id = rec.fit(_defects(), MAPPING, "inflection_s", "hours", gof_test=False, record_end=T_END)
    live = rec.get_live(cache_id)
    assert rf.nhpp_id(live) == "inflection_s"
    assert list(rf._log_scaled(live)) == [True, True, False]
    P = rf.param_draws(live)
    assert P is not None and (P[:, 2] < 0).any()  # psi's draws go either side of 0, as its interval does


@pytest.fixture()
def api(monkeypatch):
    from backend.auth import get_current_user

    client, app = _client(monkeypatch, mongomock.MongoClient()["reliafy_test"])
    app.dependency_overrides[get_current_user] = lambda: {"uid": A, "email": "x@x.com", "name": "X"}
    try:
        yield client
    finally:
        app.dependency_overrides.clear()


def _save(client, model="goel_okumoto"):
    form = {"x": "test_hours", "one_stream": "true", "record_end": "400", "unit": "hours", "model": model,
            "name": "PLC firmware"}
    r = client.post("/api/recurrent/models", data=form, files={"file": ("d.csv", _csv(), "text/csv")})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_saved_reopens_calculates_and_downloads_as_python(api, go, tmp_path):
    mid = _save(api)
    res = api.get(f"/api/recurrent/models/{mid}").json()["results"]
    assert res["model"]["id"] == "goel_okumoto"
    assert res["faults"]["remaining"] == pytest.approx(go["faults"]["remaining"], rel=1e-9)

    # The Calculator's window: the defects expected in the next 200 hours.
    calc = api.post(f"/api/recurrent/models/{mid}/calculate", json={"t": 600, "start": 400}).json()
    assert calc["window"]["expected"] == pytest.approx(2.261, abs=1e-3)
    lo, hi = calc["window"]["mean_ci"]
    assert lo < 2.261 < hi

    # No overhaul optimum for a rate that only falls.
    from backend import recurrent_forecast as rf
    from backend.services import recurrent as recurrent_service
    from backend import db

    live = recurrent_service.get_live_model(db.get_db(), mid, [A])
    assert rf.overhaul_range(live, 1, 10)["ci"] is None

    src = api.get(f"/api/recurrent/models/{mid}/export.py").text
    assert "GoelOkumoto" in src
    out = python_scripts.run(src, tmp_path)
    for p in res["params"]:
        python_scripts.close(out[f"Parameter {p['name']}"]["value"], p["value"])
        python_scripts.close(out[f"Parameter {p['name']}"]["low"], p["ci"][0])
        python_scripts.close(out[f"Parameter {p['name']}"]["high"], p["ci"][1])
    f = res["faults"]
    python_scripts.close(out["Faults left"]["value"], f["remaining"])
    python_scripts.close(out["Faults left"]["low"], f["remaining_ci"][0])
    python_scripts.close(out["Faults left"]["high"], f["remaining_ci"][1])
    python_scripts.close(out["Faults expected in all"]["value"], f["total"])
    python_scripts.close(out["Testing to find 95% of all faults"]["value"], f["to_share"]["at"])
    python_scripts.close(out["Testing to find 95% of all faults"]["low"], f["to_share"]["ci"][0], rel=1e-4)
    python_scripts.close(out["Testing to find 95% of all faults"]["high"], f["to_share"]["ci"][1], rel=1e-4)
    python_scripts.close(out["ROCOF at end"]["value"], res["rocof"])


def test_musa_okumoto_downloads_without_a_faults_section(api, tmp_path):
    mid = _save(api, "musa_okumoto")
    src = api.get(f"/api/recurrent/models/{mid}/export.py").text
    out = python_scripts.run(src, tmp_path)
    assert "Faults left" not in out["_stdout"] and "ROCOF at end" in out


@pytest.mark.usefixtures("mcp_on")
def test_mcp_fit_reports_the_faults(env, go):  # noqa: F811
    df = _defects()
    out = _ok(_call(env.token[A], "change", {"action": "model_fit_recurrent", "save": False,
                                             "model": "goel_okumoto", "times": df.test_hours.tolist(),
                                             "observed_to": T_END, "unit": "hours"}))
    f = out["faults"]
    assert f["remaining"] == pytest.approx(3.017, abs=1e-3) and f["total"] == pytest.approx(48.02, abs=0.01)
    assert f["time_to_95pct_found"] == pytest.approx(433.0, abs=0.1)
    assert f["more_testing_to_95pct"] == pytest.approx(33.04, abs=0.01)
    assert len(f["remaining_ci"]) == 2
