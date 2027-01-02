"""The Calculator given a survived age: the bound on the conditional
reliability, and the mean remaining life with its bound. Each number is
checked against a value worked out another way: SurPyval's own bound where
the two must agree (from new, and the memoryless exponential), Greenwood's
formula worked by hand, and SurPyval's mrl / mrl_cb called directly."""

import matplotlib

matplotlib.use("Agg")

import math

import numpy as np
import pandas as pd
import pytest
from surpyval import Exponential, KaplanMeier, NelsonAalen, Weibull

from backend import conditional_life as cl
from backend import life_bounds
from backend.tests.test_life_bounds import _csv, client  # noqa: F401 - client is a fixture

X = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
C = [0, 0, 1, 0, 0, 1, 0, 0, 0, 1]


def test_from_new_the_bound_is_surpyvals_own_bound_on_reliability():
    w = Weibull.fit(X, C)
    for bound in ("lower", "upper", "two-sided"):
        got = cl.conditional_reliability(w, [30, 55], 0, 0.9, bound)["points"]
        want = np.asarray(w.cb([30, 55], on="sf", alpha_ci=0.1, bound=bound), dtype=float)
        for i, p in enumerate(got):
            assert p["reliability"] == pytest.approx(float(w.sf(p["further"])), rel=1e-9)
            if bound == "two-sided":
                assert [p["lower"], p["upper"]] == pytest.approx(want[i].tolist(), rel=1e-6)
            else:
                assert p[bound] == pytest.approx(float(want[i]), rel=1e-6)


def test_exponential_is_memoryless_so_its_conditional_bound_is_the_bound_from_new():
    e = Exponential.fit(X, C)
    got = cl.conditional_reliability(e, [25], 40)["points"][0]
    assert got["reliability"] == pytest.approx(float(e.sf(25)), rel=1e-9)
    # The bound from new the app shows for a constant rate is the exact chi-square one (#1158).
    from backend import exact_exponential

    info = exact_exponential.life_data(e)
    assert got["lower"] == pytest.approx(float(exact_exponential.band(info, [25.0], "sf", 0.1, "lower")[0]), rel=1e-6)
    assert got["upper"] is None


def test_weibull_given_an_age_lower_bound_is_below_the_value_and_narrows_nothing_away():
    w = Weibull.fit(X, C)
    out = cl.conditional_reliability(w, [20, 40], 50)
    assert out["bound"] == "lower" and out["confidence"] == 0.9 and out["bounds_note"] is None
    for p in out["points"]:
        assert p["reliability"] == pytest.approx(float(w.cs(p["further"], 50)), rel=1e-9)
        assert 0 < p["lower"] < p["reliability"]


def test_kaplan_meier_greenwood_by_hand():
    km = KaplanMeier.fit(X, C)
    p = cl.conditional_reliability(km, [30], 15)["points"][0]
    # Between 15 and 45: failures at 20 (9 at risk) and 40 (7 at risk).
    value = (8 / 9) * (6 / 7)
    var_log = 1 / (9 * 8) + 1 / (7 * 6)
    dh = -math.log(value)
    lower = math.exp(-dh * math.exp(1.2815515655446004 * math.sqrt(var_log) / dh))
    assert p["reliability"] == pytest.approx(value, rel=1e-9)
    assert p["lower"] == pytest.approx(lower, rel=1e-9)
    assert p["lower"] == pytest.approx(0.50714, abs=1e-4)


def test_nelson_aalen_uses_the_variance_of_the_hazard_increase():
    na = NelsonAalen.fit(X, C)
    p = cl.conditional_reliability(na, [30], 15)["points"][0]
    dh = 1 / 9 + 1 / 7
    se_log = math.sqrt(1 / 81 + 1 / 49) / dh
    assert p["reliability"] == pytest.approx(math.exp(-dh), rel=1e-9)
    assert p["lower"] == pytest.approx(math.exp(-dh * math.exp(1.2815515655446004 * se_log)), rel=1e-9)


def test_nonparametric_says_why_when_it_cant_bound():
    km = KaplanMeier.fit(X, C)
    out = cl.conditional_reliability(km, [4], 21)  # no failure between 21 and 25
    assert out["points"][0]["lower"] is None and "no unit failed between" in out["bounds_note"]
    out = cl.conditional_reliability(km, [50], 80)  # past the last observation
    assert out["points"][0]["lower"] is None and "last observation" in out["bounds_note"]


def test_not_mle_gets_the_value_and_the_reason():
    w = Weibull.fit(X, C, how="MPP")
    out = cl.conditional_reliability(w, [20], 30)
    assert out["points"][0]["reliability"] is not None and out["points"][0]["lower"] is None
    assert out["bounds_note"] == life_bounds.NOT_MLE_NOTE


def test_mean_remaining_life_is_surpyvals_with_a_one_sided_lower_bound_by_default():
    w = Weibull.fit(X, C)
    out = cl.mean_remaining_life(w, 30)
    assert out["value"] == pytest.approx(float(w.mrl(30)), rel=1e-9)
    assert out["bound"] == "lower" and out["upper"] is None
    assert out["lower"] == pytest.approx(float(np.ravel(w.mrl_cb(30, alpha_ci=0.1, bound="lower"))[0]), rel=1e-9)
    two = cl.mean_remaining_life(w, 30, 0.9, "two-sided")
    assert [two["lower"], two["upper"]] == pytest.approx(np.ravel(w.mrl_cb(30, alpha_ci=0.1)).tolist(), rel=1e-9)


def test_mean_remaining_life_of_an_exponential_is_its_mean_by_hand():
    e = Exponential.fit(X, C)
    # Seven failures in 550 hours on test: the mean life 550 / 7, at any age.
    assert cl.mean_remaining_life(e, 0)["value"] == pytest.approx(550 / 7, rel=1e-6)
    assert cl.mean_remaining_life(e, 400)["value"] == pytest.approx(550 / 7, rel=1e-6)


def test_mean_remaining_life_is_refused_where_infinite_or_unknown():
    with pytest.raises(ValueError, match="infinite"):
        cl.mean_remaining_life(Weibull.from_params([40, 2], lfp_p=0.8), 30)
    with pytest.raises(ValueError, match="non-parametric"):
        cl.mean_remaining_life(KaplanMeier.fit(X, C), 30)
    with pytest.raises(ValueError):
        cl.mean_remaining_life(Weibull.fit(X, C), -1)


def test_through_the_life_endpoints(client):  # noqa: F811 - the fixture
    t, c, csv = _csv()
    r = client.post("/api/fit/weibull", data={"x": "t", "c": "c", "unit": "hours"},
                    files={"file": ("d.csv", csv, "text/csv")}).json()
    path = r["functions"]["life_path"]
    model = Weibull.fit(t, c)
    cond = client.post(path, json={"conditional": {"further": [200], "given": 500}, "confidence": 0.9}).json()
    p = cond["points"][0]
    assert p["reliability"] == pytest.approx(float(model.cs(200, 500)), rel=1e-6)
    assert 0 < p["lower"] < p["reliability"] and cond["bound"] == "lower"
    rem = client.post(path, json={"remaining": {"age": 500}, "confidence": 0.9}).json()
    assert rem["value"] == pytest.approx(float(model.mrl(500)), rel=1e-6)
    assert rem["lower"] == pytest.approx(float(np.ravel(model.mrl_cb(500, alpha_ci=0.1, bound="lower"))[0]),
                                         rel=1e-5)
    assert client.post(path, json={"remaining": {"age": -3}}).status_code == 422

    saved = client.post("/api/models", data={"name": "Bearings", "distribution": "weibull", "x": "t", "c": "c",
                                             "unit": "hours"},
                        files={"file": ("d.csv", _csv()[2], "text/csv")}).json()
    sp = client.post(f"/api/models/{saved['id']}/life",
                     json={"conditional": {"further": [200], "given": 500, "bound": "two-sided"}}).json()
    q = sp["points"][0]
    assert q["lower"] < q["reliability"] < q["upper"]


def test_a_regression_model_gives_the_value_and_says_why_there_is_no_bound():
    rng = np.random.default_rng(3)
    load = rng.uniform(1, 3, 80)
    t = rng.weibull(2.0, 80) * 1000 / load
    df = pd.DataFrame({"t": t, "load": load})
    from backend import fitting, regression_bands

    r = fitting.fit("weibull_ph", df, {"x": "t"}, covariates=["load"])
    entry = fitting._MODEL_STORE[r["functions"]["model_id"]]
    out = regression_bands.life_answer(entry["model"], entry["fields"],
                                       {"conditional": {"further": [100], "given": 300}})
    assert out["points"][0]["reliability"] is not None and out["points"][0]["lower"] is None
    assert out["bounds_note"] == cl.REGRESSION_NOTE


# ---- the MCP action (its REST twin and the CLI are made from it) ----------------

from backend.tests.test_mcp import A as MCP_A, _call, _ok, env  # noqa: E402,F401,F811 - env is a fixture
from backend.tests.test_mcp_findings import BEARINGS, _weibull_of, samples  # noqa: E402,F401 - fixture


@pytest.mark.usefixtures("mcp_on")
def test_reliability_at_given_an_age_adds_the_bound_and_mean_residual_life(samples):  # noqa: F811
    out = _ok(_call(samples.token[MCP_A], "analyse", {"action": "reliability_at", "model_id": BEARINGS,
                                                      "times": [300], "conditional_age": 500}))
    p = out["points"][0]
    assert 0 < p["conditional_reliability_lower"] < p["conditional_reliability"]
    assert out["conditional_bound"] == "90% one-sided lower"
    mrl = out["mean_residual_life"]
    assert mrl["value"] == pytest.approx(float(_weibull_of(samples.db, BEARINGS).mrl(500)), rel=1e-4)
    assert 0 < mrl["lower"] < mrl["value"] and mrl["bound"] == "90% one-sided lower"


def test_reliability_at_gives_the_90pct_lower_bound_without_being_asked(samples):  # noqa: F811
    """The page always shows R(t) with its 90% one-sided lower bound; the API gave none unless `confidence`
    was passed. Now it defaults to the app's rule, and the bound is the one the confidence 0.9 call gives."""
    plain = _ok(_call(samples.token[MCP_A], "analyse", {"action": "reliability_at", "model_id": BEARINGS,
                                                        "times": [300]}))
    asked = _ok(_call(samples.token[MCP_A], "analyse", {"action": "reliability_at", "model_id": BEARINGS,
                                                        "times": [300], "confidence": 0.9}))
    p, q = plain["points"][0], asked["points"][0]
    assert plain["confidence"] == 0.9
    assert 0 < p["reliability_lower"] < p["reliability"] and p["failure_upper"] > p["failure"]
    assert p["reliability_lower"] == pytest.approx(q["reliability_lower"], rel=1e-12)
    assert p["failure_upper"] == pytest.approx(q["failure_upper"], rel=1e-12)


# ---- Download as Python ---------------------------------------------------------

from backend.tests.test_model_export import client as export_client  # noqa: E402,F401 - a fixture


def test_export_answers_the_calculators_question(export_client, tmp_path):
    """?at= and ?age=: the time asked on the page is printed with its bound, from new or given the age survived."""
    from backend.tests.python_scripts import close, run
    from backend.tests.test_model_export import PUMPS, _save

    model = _save(export_client, PUMPS, distribution="weibull", x="months", c="censored", unit="months")
    url, functions = f"/api/models/{model['id']}/export.py", model["results"]["functions"]
    printed = run(export_client.get(f"{url}?at=12").text, tmp_path)
    life = functions["life_path"]
    new = export_client.post(life, json={"conditional": {"further": [12], "given": 0}}).json()["points"][0]
    close(printed["Reliability at 12 months"]["value"], new["reliability"])
    close(printed["Reliability at 12 months"]["bound"], new["lower"])
    given = export_client.get(f"{url}?at=6&age=10").text
    assert "Reliability at" not in given  # the question was of a unit already 10 months old
    printed = run(given, tmp_path)
    cond = export_client.post(life, json={"conditional": {"further": [6], "given": 10}}).json()["points"][0]
    close(printed["Reliability for a further 6 at age 10 months"]["value"], cond["reliability"])
    close(printed["Reliability for a further 6 at age 10 months"]["bound"], cond["lower"])
    assert "Mean remaining life at age 10 months" in printed
    assert export_client.get(f"{url}?at=-1").status_code == 422
    # A fit with no bounds prints the chance alone.
    plotted = _save(export_client, PUMPS, distribution="weibull", x="months", c="censored", unit="months", how="MPP")
    alone = run(export_client.get(f"/api/models/{plotted['id']}/export.py?at=12").text, tmp_path)
    assert 0 < alone["Reliability at 12 months"]["value"] < 1 and alone["Reliability at 12 months"]["bound"] is None


def test_export_given_an_age(export_client, tmp_path):
    from backend.tests.python_scripts import close, run
    from backend.tests.test_model_export import PUMPS, _save, _script

    model = _save(export_client, PUMPS, distribution="weibull", x="months", c="censored", unit="months")
    printed = run(_script(export_client, model["id"]), tmp_path)
    b50 = model["results"]["life"]["b_lives"][3]["value"]
    b10 = model["results"]["life"]["b_lives"][2]["value"]
    mid = model["results"]["functions"]["life_path"]
    cond = export_client.post(mid, json={"conditional": {"further": [b10], "given": b50}}).json()["points"][0]

    def line(words):  # the age and the time are in the line's own words
        return next(v for k, v in printed.items() if k.startswith(words))

    close(line("Reliability for a further ")["value"], cond["reliability"])
    close(line("Reliability for a further ")["bound"], cond["lower"])
    rem = export_client.post(mid, json={"remaining": {"age": b50}}).json()
    close(line("Mean remaining life at age ")["value"], rem["value"])
    close(line("Mean remaining life at age ")["bound"], rem["lower"])
