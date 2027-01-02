"""Best fit for counts: every discrete model on the same counts, ranked as
Best fit ranks distributions, each score SurPyval's own."""

import matplotlib

matplotlib.use("Agg")

import numpy as np
import pandas as pd
import pytest
from surpyval import Geometric

from backend import fitting
from backend.tests.test_mcp import A, _call, _ok, env  # noqa: F401 - env is a fixture

RNG = np.random.default_rng(5)
K = RNG.geometric(0.01, 50)
C = (K > 300).astype(int)
K = np.minimum(K, 300)
DF = pd.DataFrame({"k": K, "c": C})
MAP = {"x": "k", "c": "c"}


def test_every_discrete_model_is_ranked_and_the_winner_is_its_own_fit():
    r = fitting.fit("best_discrete", DF, MAP)
    sel = r["selection"]
    ids = {c["id"] for c in sel["candidates"]} | {f["id"] for f in sel.get("failed", [])}
    assert ids == set(fitting.DISCRETE)
    aics = [c["aic"] for c in sel["candidates"]]
    assert aics == sorted(aics) and sel["candidates"][0]["delta"] == 0
    assert r["kind"] == "discrete" and r["distribution_id"] == sel["candidates"][0]["id"]
    geo = next(c for c in sel["candidates"] if c["id"] == "geometric")
    assert geo["aic"] == pytest.approx(float(Geometric.fit(K, C).aic()), rel=1e-9)
    assert sel["guidance"]  # the same plain-word cautions as Best fit


def test_rank_by_another_score():
    r = fitting.fit("best_discrete", DF, MAP, options={"criterion": "bic"})
    bics = [c["bic"] for c in r["selection"]["candidates"]]
    assert r["selection"]["criterion"] == "bic" and bics == sorted(bics)


def test_fit_options_are_refused():
    with pytest.raises(fitting.FitError):
        fitting.fit("best_discrete", DF, MAP, options={"how": "MPP"})


@pytest.mark.usefixtures("mcp_on")
def test_mcp_fit_best_discrete(env):  # noqa: F811
    out = _ok(_call(env.token[A], "analyse", {"action": "fit", "distribution": "best_discrete",
                                              "data": K.tolist(), "censored": C.tolist()}))
    assert out["kind"] == "discrete" and len(out["selection"]["candidates"]) >= 5


from backend.tests.test_model_export import client as export_client  # noqa: E402,F401 - a fixture


def test_a_saved_count_best_fit_keeps_its_ranking_and_downloads(export_client, tmp_path):  # noqa: F811
    from backend.tests.python_scripts import close, run
    from backend.tests.test_model_export import SHOTS, _save, _script

    model = _save(export_client, SHOTS, distribution="best_discrete", x="cycles", c="censored", unit="cycles")
    results = model["results"]
    assert results["kind"] == "discrete" and len(results["selection"]["candidates"]) > 1
    printed = run(_script(export_client, model["id"]), tmp_path)
    for p in results["params"]:
        close(printed[p["name"]]["value"], p["value"])
