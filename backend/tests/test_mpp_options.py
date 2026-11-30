"""Probability-plot (MPP) fits: the plotting position and the regression
direction are the analyst's choice; the default is unchanged. Checked
against a median-rank regression worked out by hand and against SurPyval."""

import matplotlib

matplotlib.use("Agg")

import numpy as np
import pandas as pd
import pytest
from surpyval import Weibull

from backend import fitting
from backend.tests.test_mcp import A, _call, _err, _ok, env  # noqa: F401 - env is a fixture

T = [100.0, 200, 300, 400, 500, 600, 700, 800]
DF = pd.DataFrame({"t": T})


def _hand_median_rank_x_on_y(t):
    """Weibull by median ranks (Benard), ln t regressed on ln(-ln(1 - F)): what desktop tools do."""
    t = np.sort(np.asarray(t, dtype=float))
    n = t.size
    F = (np.arange(1, n + 1) - 0.3) / (n + 0.4)
    yy = np.log(-np.log(1 - F))
    slope, intercept = np.polyfit(yy, np.log(t), 1)
    return np.exp(intercept), 1.0 / slope


def _params(result):
    return {p["name"]: p["value"] for p in result["params"]}


def test_median_ranks_x_on_y_is_the_hand_worked_regression():
    r = fitting.fit("weibull", DF, {"x": "t"}, options={"how": "MPP", "heuristic": "Median", "rr": "x"})
    alpha, beta = _hand_median_rank_x_on_y(T)
    assert _params(r)["alpha"] == pytest.approx(alpha, rel=1e-6)
    assert _params(r)["beta"] == pytest.approx(beta, rel=1e-6)
    assert r["options"] == {"how": "MPP", "heuristic": "Median", "rr": "x"}
    assert r["mpp"]["words"] == "Median ranks (Benard) plotting positions, time on probability (x on y)"
    # The probability plot shows the same points the line was fitted through.
    assert r["plot"]["empirical"]["method"] == "Median"


def test_the_default_is_unchanged():
    plain = fitting.fit("weibull", DF, {"x": "t"}, options={"how": "MPP"})
    same = fitting.fit("weibull", DF, {"x": "t"}, options={"how": "MPP", "heuristic": "Nelson-Aalen", "rr": "y"})
    want = Weibull.fit(T, how="MPP")
    assert [_params(plain)["alpha"], _params(plain)["beta"]] == pytest.approx(list(want.params), rel=1e-9)
    assert _params(same) == _params(plain)
    assert same["options"] == {"how": "MPP"}  # the defaults keep the spec clean


@pytest.mark.parametrize("pos", [m["id"] for m in fitting.MPP_POSITIONS])
def test_every_offered_position_is_surpyvals_own_with_suspensions(pos):
    t = T + [850.0, 900.0]
    c = [0] * len(T) + [1, 1]
    df = pd.DataFrame({"t": t, "c": c})
    r = fitting.fit("weibull", df, {"x": "t", "c": "c"}, options={"how": "MPP", "heuristic": pos, "rr": "x"})
    want = Weibull.fit(t, c, how="MPP", heuristic=pos, rr="x")
    assert [_params(r)["alpha"], _params(r)["beta"]] == pytest.approx(list(want.params), rel=1e-9)


def test_refusals_say_what_to_do():
    with pytest.raises(fitting.FitError, match="set the fit method to MPP"):
        fitting.normalize_options("weibull", {"heuristic": "Median"})
    with pytest.raises(fitting.FitError, match="Unknown plotting position"):
        fitting.normalize_options("weibull", {"how": "MPP", "heuristic": "Tea leaves"})
    with pytest.raises(fitting.FitError, match="not Best fit"):
        fitting.normalize_options("best", {"how": "MPP", "rr": "x"})
    # Spelling is forgiven: case, spaces and underscores.
    assert fitting.normalize_options("weibull", {"how": "mpp", "heuristic": "kaplan meier", "rr": "X"}) == {
        "how": "MPP", "heuristic": "Kaplan-Meier", "rr": "x"}


@pytest.mark.usefixtures("mcp_on")
def test_mcp_fit_takes_mpp(env):  # noqa: F811 - the fixture
    out = _ok(_call(env.token[A], "analyse", {"action": "fit", "distribution": "weibull", "data": T,
                                              "method": "MPP",
                                              "mpp": {"plotting_position": "Median", "regress": "x_on_y"}}))
    alpha, beta = _hand_median_rank_x_on_y(T)
    p = {q["name"]: q["value"] for q in out["params"]}
    assert p["alpha"] == pytest.approx(alpha, rel=1e-6) and p["beta"] == pytest.approx(beta, rel=1e-6)
    assert out["mpp"]["regression"] == "x"
    assert "mpp applies" in _err(_call(env.token[A], "analyse", {"action": "fit", "distribution": "weibull",
                                                                 "data": T, "mpp": {"regress": "x_on_y"}}))


from backend.tests.test_model_export import client as export_client  # noqa: E402,F401 - a fixture


def test_saved_mpp_choice_survives_and_downloads_as_python(export_client, tmp_path):  # noqa: F811
    from backend.tests.python_scripts import close, run
    from backend.tests.test_model_export import PUMPS, _save, _script

    model = _save(export_client, PUMPS, distribution="weibull", x="months", c="censored", unit="months",
                  how="MPP", heuristic="Median", rr="x")
    results = model["results"]
    assert results["options"] == {"how": "MPP", "heuristic": "Median", "rr": "x"}
    script = _script(export_client, model["id"])
    assert "heuristic='Median'" in script and "rr='x'" in script
    printed = run(script, tmp_path)
    for p in results["params"]:
        close(printed[p["name"]]["value"], p["value"])
