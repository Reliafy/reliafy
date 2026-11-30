"""The Anderson-Darling goodness-of-fit test on Non-repairable fits: the
statistic checked against the classical formula worked by hand, the p-value
against SurPyval's bootstrap called directly, and the test's place in Fit
best, the MCP fit and Download as Python."""

import matplotlib

matplotlib.use("Agg")

import math

import numpy as np
import pandas as pd
import pytest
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


def test_statistic_is_the_classical_formula_for_complete_data():
    model = Weibull.fit(T)
    assert gof_test.statistic(model) == pytest.approx(_hand_ad(np.asarray(model.ff(T))), rel=1e-6)


def test_fit_carries_the_test_with_surpyvals_bootstrap_p_value():
    r = fitting.fit("weibull", pd.DataFrame({"t": T}), {"x": "t"})
    gt = r["gof_test"]
    want = bootstrap(Weibull.fit(T), 200, random_state=gof_test.SEED)
    assert gt["test"] == "Anderson-Darling" and gt["n_boot"] == 200
    assert gt["statistic"] == pytest.approx(want["observed"]["AD"], rel=1e-9)
    assert gt["p_value"] == pytest.approx(want["p"]["AD"], rel=1e-9)
    assert 0 < gt["p_value"] <= 1 and "not that it is proven right" in gt["meaning"]
    # No verdict words, anywhere.
    assert not any(w in str(gt).lower() for w in ("good fit", "poor fit", "passes", "fails"))


def test_a_wrong_distribution_gets_a_small_p_value():
    # Weibull wear-out data (shape 2) are far from exponential.
    gt = gof_test.test(Exponential.fit(T))
    assert gt["p_value"] < 0.05


def test_inspection_data_says_why_there_is_no_test():
    df = pd.DataFrame({"a": [0, 500, 500, 1000, 1000], "b": [500, 1000, 1000, 1500, 1500], "c": [2] * 5})
    r = fitting.fit("weibull", df, {"xl": "a", "xr": "b", "c": "c"})
    assert r["gof_test"]["p_value"] is None and "inspection" in r["gof_test"]["note"]


def test_fit_best_lists_each_candidates_statistic():
    r = fitting.fit("best", pd.DataFrame({"t": T}), {"x": "t"})
    by_id = {c["id"]: c for c in r["selection"]["candidates"]}
    assert by_id["weibull"]["ad"] == pytest.approx(gof_test.statistic(Weibull.fit(T)), rel=1e-6)
    assert by_id["exponential"]["ad"] > by_id["weibull"]["ad"]
    assert "gof_test" in r  # the winner's own test, with its p-value


@pytest.mark.usefixtures("mcp_on")
def test_mcp_fit_reports_the_test(env):  # noqa: F811
    out = _ok(_call(env.token[A], "analyse", {"action": "fit", "distribution": "weibull", "data": T.tolist()}))
    assert out["gof_test"]["test"] == "Anderson-Darling" and math.isfinite(out["gof_test"]["p_value"])


from backend.tests.test_model_export import client as export_client  # noqa: E402,F401 - a fixture


def test_download_as_python_prints_the_same_test(export_client, tmp_path):  # noqa: F811
    from backend.tests.python_scripts import close, run
    from backend.tests.test_model_export import PUMPS, _save, _script

    model = _save(export_client, PUMPS, distribution="weibull", x="months", c="censored", unit="months")
    gt = model["results"]["gof_test"]
    printed = run(_script(export_client, model["id"]), tmp_path)
    close(printed["Anderson-Darling"]["value"], gt["statistic"])
    close(printed["Anderson-Darling p-value"]["value"], gt["p_value"])


def test_a_saved_model_can_be_tested_on_asking(export_client):  # noqa: F811
    from backend.tests.test_model_export import PUMPS, _save

    model = _save(export_client, PUMPS, distribution="weibull", x="months", c="censored", unit="months")
    got = export_client.post(f"/api/models/{model['id']}/gof-test")
    assert got.status_code == 200, got.text
    assert got.json()["p_value"] == pytest.approx(model["results"]["gof_test"]["p_value"], rel=1e-9)
    export_client.act_as("user-b")
    assert export_client.post(f"/api/models/{model['id']}/gof-test").status_code == 404
