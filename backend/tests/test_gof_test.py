"""The Anderson-Darling goodness-of-fit test on Non-repairable fits: the
statistic checked against the classical formula worked by hand, the p-value
against SurPyval's bootstrap called directly, and the test's place in Fit
best, the MCP fit and Download as Python.

The p-value refits the model up to 200 times, so it is never worked out inside
a fit request (a four-parameter Beta fit once took minutes and pegged a worker):
a fit carries the statistic, and the p-value is asked for on its own, capped by
time."""

import matplotlib

matplotlib.use("Agg")

import math

import numpy as np
import pandas as pd
import pytest
import surpyval.diagnostics.univariate as univariate
from surpyval import Exponential, Weibull
from surpyval.diagnostics.univariate import bootstrap

from backend import fitting, gof_test
from backend.tests.test_mcp import A, _call, _ok, env  # noqa: F401 - env is a fixture

RNG = np.random.default_rng(1)
T = np.sort(RNG.weibull(2.0, 30) * 1000)


def _hand_ad(F):
    """The classical Anderson-Darling statistic of complete data: -n - (1/n) Σ (2i-1)[ln F_i + ln(1-F_{n+1-i})]."""
    F = np.sort(F)
    n = F.size
    i = np.arange(1, n + 1)
    return -n - np.sum((2 * i - 1) * (np.log(F) + np.log(1 - F[::-1]))) / n


@pytest.fixture
def no_bootstrap(monkeypatch):
    """Any call to SurPyval's bootstrap fails the test: a fit request must never refit for the p-value."""
    def refuse(*args, **kwargs):
        raise AssertionError("the bootstrap ran inside a fit request")

    monkeypatch.setattr(univariate, "bootstrap", refuse)


def test_statistic_is_the_classical_formula_for_complete_data():
    model = Weibull.fit(T)
    assert gof_test.statistic(model) == pytest.approx(_hand_ad(np.asarray(model.ff(T))), rel=1e-6)


@pytest.mark.parametrize("dist", ["weibull", "expo_weibull", "lognormal", "best"])
def test_a_fit_request_never_runs_the_bootstrap(no_bootstrap, dist):
    r = fitting.fit(dist, pd.DataFrame({"t": T}), {"x": "t"})
    gt = r["gof_test"]
    assert gt["test"] == "Anderson-Darling" and math.isfinite(gt["statistic"])
    assert gt["p_value"] is None and gt["n_boot"] is None
    assert gt["p_available"] is True and "Calculate the p-value" in gt["note"]


def test_the_fit_carries_the_same_statistic_as_surpyval():
    r = fitting.fit("weibull", pd.DataFrame({"t": T}), {"x": "t"})
    want = bootstrap(Weibull.fit(T), 5, random_state=gof_test.SEED)
    assert r["gof_test"]["statistic"] == pytest.approx(want["observed"]["AD"], rel=1e-6)


def test_the_p_value_on_asking_is_surpyvals_bootstrap():
    gt = gof_test.test(Weibull.fit(T), budget=600)
    want = bootstrap(Weibull.fit(T), 200, random_state=gof_test.SEED)
    assert gt["n_boot"] == 200 and gt["note"] is None
    assert gt["statistic"] == pytest.approx(want["observed"]["AD"], rel=1e-9)
    assert gt["p_value"] == pytest.approx(want["p"]["AD"], rel=1e-9)
    assert 0 < gt["p_value"] <= 1 and "Null hypothesis: the data come from the fitted distribution." in gt["meaning"]
    assert "evidence" not in gt["meaning"] and "proven" not in gt["meaning"]
    assert "p_available" not in gt
    # No verdict words, anywhere.
    assert not any(w in str(gt).lower() for w in ("good fit", "poor fit", "passes", "fails"))


class _Clock:
    """A clock for the pilot: each reading moves on ``step`` seconds, so the pilot's 5 refits take ``step``."""

    def __init__(self, step):
        self.now, self.step = 0.0, step

    def __call__(self):
        self.now += self.step
        return self.now


def test_a_slow_model_uses_fewer_refits_and_says_how_many(monkeypatch):
    # The pilot "takes" 1 s for 5 refits (0.2 s each): 10 s allows 50 refits, not 200.
    monkeypatch.setattr(gof_test, "_clock", _Clock(1.0))
    gt = gof_test.test(Weibull.fit(T))
    want = bootstrap(Weibull.fit(T), 50, random_state=gof_test.SEED)
    assert gt["n_boot"] == 50 and gt["p_value"] == pytest.approx(want["p"]["AD"], rel=1e-9)
    assert "From 50 refits, not the usual 200" in gt["note"]


def test_a_too_slow_model_gets_no_p_value_and_says_why(monkeypatch):
    monkeypatch.setattr(gof_test, "_clock", _Clock(5.0))  # 1 s a refit: under 40 in 10 s
    gt = gof_test.test(Weibull.fit(T))
    assert gt["p_value"] is None and gt["n_boot"] is None and math.isfinite(gt["statistic"])
    assert "Download as Python" in gt["note"]


def test_a_wrong_distribution_gets_a_small_p_value():
    # Weibull wear-out data (shape 2) are far from exponential.
    gt = gof_test.test(Exponential.fit(T), budget=600)
    assert gt["p_value"] < 0.05


def test_ends_fitted_to_the_data_get_the_statistic_only(no_bootstrap):
    x = pd.DataFrame({"t": np.sort(10 + 40 * np.random.default_rng(1).beta(3, 3, 40))})
    for dist in ("beta4", "uniform"):
        r = fitting.fit(dist, x, {"x": "t"})
        gt = r["gof_test"]
        assert gt["p_available"] is False and "ends are fitted" in gt["note"], dist
        model = fitting._entry_for(r["functions"]["model_id"], None)["model"]
        assert gof_test.test(model)["p_value"] is None  # asking doesn't run it either


def test_inspection_data_says_why_there_is_no_test():
    df = pd.DataFrame({"a": [0, 500, 500, 1000, 1000], "b": [500, 1000, 1000, 1500, 1500], "c": [2] * 5})
    r = fitting.fit("weibull", df, {"xl": "a", "xr": "b", "c": "c"})
    assert r["gof_test"]["p_value"] is None and "inspection" in r["gof_test"]["note"]
    assert r["gof_test"]["p_available"] is False


def test_fit_best_lists_each_candidates_statistic_only(no_bootstrap):
    r = fitting.fit("best", pd.DataFrame({"t": T}), {"x": "t"})
    by_id = {c["id"]: c for c in r["selection"]["candidates"]}
    assert by_id["weibull"]["ad"] == pytest.approx(gof_test.statistic(Weibull.fit(T)), rel=1e-6)
    assert by_id["exponential"]["ad"] > by_id["weibull"]["ad"]
    assert not any("p_value" in c for c in r["selection"]["candidates"])
    assert r["gof_test"]["p_value"] is None


@pytest.mark.usefixtures("mcp_on")
def test_mcp_fit_reports_the_statistic_and_a_saved_model_its_p_value(env, monkeypatch):  # noqa: F811
    # The full count of refits whatever the machine's speed (a slow one was capped at 66; the cap has its own test).
    monkeypatch.setattr(gof_test.test, "__defaults__", (600.0,))
    out = _ok(_call(env.token[A], "analyse", {"action": "fit", "distribution": "weibull", "data": T.tolist()}))
    assert out["gof_test"]["test"] == "Anderson-Darling" and math.isfinite(out["gof_test"]["statistic"])
    assert out["gof_test"]["p_value"] is None
    saved = _ok(_call(env.token[A], "change", {"action": "model_fit", "name": "Wear", "distribution": "weibull",
                                               "data": T.tolist()}))
    got = _ok(_call(env.token[A], "analyse", {"action": "model_gof_test", "model_id": saved["model_id"]}))
    want = bootstrap(Weibull.fit(T), 200, random_state=gof_test.SEED)
    assert got["n_boot"] == 200 and got["p_value"] == pytest.approx(want["p"]["AD"], rel=1e-3)


from backend.tests.test_model_export import client as export_client  # noqa: E402,F401 - a fixture


def test_download_as_python_prints_the_same_test(export_client, tmp_path):  # noqa: F811
    from backend.tests.python_scripts import close, run
    from backend.tests.test_model_export import PUMPS, _save, _script

    model = _save(export_client, PUMPS, distribution="weibull", x="months", c="censored", unit="months")
    gt = model["results"]["gof_test"]
    asked = export_client.post(f"/api/models/{model['id']}/gof-test").json()
    printed = run(_script(export_client, model["id"]), tmp_path)
    close(printed["Anderson-Darling"]["value"], gt["statistic"])
    if asked["n_boot"] == gof_test.N_BOOT:  # the app wasn't time-capped on this machine
        close(printed["Anderson-Darling p-value"]["value"], asked["p_value"])


def test_a_saved_model_can_be_tested_on_asking(export_client):  # noqa: F811
    from backend.tests.test_model_export import PUMPS, _save

    model = _save(export_client, PUMPS, distribution="weibull", x="months", c="censored", unit="months")
    assert model["results"]["gof_test"]["p_value"] is None
    got = export_client.post(f"/api/models/{model['id']}/gof-test")
    assert got.status_code == 200, got.text
    assert got.json()["p_value"] is not None and got.json()["n_boot"] > 0
    export_client.act_as("user-b")
    assert export_client.post(f"/api/models/{model['id']}/gof-test").status_code == 404


def test_an_unsaved_fit_is_tested_at_its_own_path(export_client):  # noqa: F811
    from backend.tests.test_model_export import PUMPS

    res = export_client.post("/api/fit/weibull", data={"x": "months", "c": "censored"},
                             files={"file": ("data.csv", PUMPS.encode(), "text/csv")})
    assert res.status_code == 200, res.text
    path = res.json()["functions"]["gof_test_path"]
    got = export_client.post(path)
    assert got.status_code == 200, got.text
    assert got.json()["statistic"] == pytest.approx(res.json()["gof_test"]["statistic"], rel=1e-9)
    assert got.json()["p_value"] is not None
    export_client.act_as("user-b")
    assert export_client.post(path).status_code == 404


def test_bic_and_aicc_say_their_n_is_the_failures_not_the_rows():
    """SurPyval's BIC and AICc use n = observed failures; the fit says so on those two entries
    (the card shows it beside "Observations"), and the numbers are unchanged."""
    c = np.array([0] * 10 + [1] * 20)
    df = pd.DataFrame({"t": T, "c": c})
    r = fitting.fit("weibull", df, {"x": "t", "c": "c"})
    gof = {g["id"]: g for g in r["gof"]}
    assert r["n"] == 30
    assert gof["bic"]["n"] == 10 and gof["aic_c"]["n"] == 10
    assert "n" not in gof["aic"] and "n" not in gof["log_likelihood"]
    model = Weibull.fit(T, c=c)
    assert gof["bic"]["value"] == pytest.approx(model.bic(), rel=1e-9)
    assert gof["bic"]["value"] == pytest.approx(-2 * model.log_likelihood + 2 * math.log(10), rel=1e-6)
