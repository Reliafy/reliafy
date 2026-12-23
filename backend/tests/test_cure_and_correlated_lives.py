"""Non-repairable › new model, two more models (gap 4.4):

* cure regression: SurPyval's mixture-cure regression (a limited failure
  population with covariates), each coefficient per part (the chance of ever
  failing, the life) with its own ratio, against SurPyval called directly;
* correlated lives: two or more life columns of one dataset joined by a copula,
  the margins, the copula's parameter with its 90% two-sided interval, Kendall's
  tau and the joint reliability with its 90% one-sided lower bound, against
  SurPyval called directly; saved, listed on the Models page only, rebuilt from
  its saved fit, and fitted and saved through the tools and their REST twins.
"""

import io
import math

import mongomock
import numpy as np
import pandas as pd
import pytest
import surpyval as sp
from surpyval.multivariate import Clayton, Frank, Gaussian, Gumbel

from backend import correlated_lives, fitting
from backend.fitting import FitError

OWNER = "user-correlated"


# ---- cure regression -------------------------------------------------------------------

def cure_data(n: int = 300, seed: int = 1) -> pd.DataFrame:
    """Units of two kinds (z = 0, 1): z makes a unit likelier to be able to fail at all
    (logit -0.5 + 1.5 z) and shortens the life of those that can (× exp(-0.3))."""
    rng = np.random.default_rng(seed)
    z = rng.integers(0, 2, n).astype(float)
    susceptible = rng.random(n) < 1 / (1 + np.exp(-(-0.5 + 1.5 * z)))
    t = 100 * rng.weibull(2, n) * np.exp(-0.3 * z)
    failed = susceptible & (t < 250)
    return pd.DataFrame({"x": np.where(failed, t, 250.0), "c": np.where(failed, 0, 1), "z": z})


@pytest.fixture(scope="module")
def cure_fit():
    df = cure_data()
    result = fitting.fit("weibull_cure", df, {"x": "x", "c": "c"}, covariates=["z"], unit="hours")
    direct = sp.MixtureCure(sp.Weibull).fit_from_df(df, x_col="x", c_col="c", Z_cols=["z"])
    return result, direct


def test_cure_regression_matches_surpyval(cure_fit):
    result, direct = cure_fit
    params = dict(zip(direct.parameter_names, direct.params))
    base = {p["name"]: p["value"] for p in result["params"]}
    assert base["alpha"] == pytest.approx(params["alpha"], rel=1e-6)
    assert base["beta"] == pytest.approx(params["beta"], rel=1e-6)
    assert base["lfp_p"] == pytest.approx(params["lfp_p"], rel=1e-6)
    coefs = {c["part"]: c for c in result["coefficients"]}
    # One row per covariate per part (SurPyval's feature_names lists z once).
    assert set(coefs) == {"life", "incidence"} and all(c["name"] == "z" for c in coefs.values())
    assert coefs["life"]["value"] == pytest.approx(params["alpha_z"], rel=1e-6)
    assert coefs["incidence"]["value"] == pytest.approx(params["lfp_p_z"], rel=1e-6)


def test_cure_ratios_are_an_odds_ratio_of_failing_and_a_time_ratio(cure_fit):
    result, direct = cure_fit
    coefs = {c["part"]: c for c in result["coefficients"]}
    inc, life = coefs["incidence"], coefs["life"]
    assert inc["ratio_label"] == "odds ratio of ever failing"
    assert inc["ratio"] == pytest.approx(math.exp(inc["value"]), rel=1e-9)
    # The odds ratio from SurPyval's own chances of ever failing at z = 0 and z = 1.
    p0, p1 = 1 - np.asarray(direct.cure_probability(pd.DataFrame({"z": [0.0, 1.0]})), dtype=float)
    assert inc["ratio"] == pytest.approx((p1 / (1 - p1)) / (p0 / (1 - p0)), rel=1e-6)
    # The time ratio from SurPyval's scale at z = 0 and z = 1 (the life of those that can fail).
    at = np.asarray(direct.parameters_at(np.array([[0.0], [1.0]])), dtype=float)
    assert life["ratio_label"] == "time ratio"
    assert life["ratio"] == pytest.approx(at[1, 0] / at[0, 0], rel=1e-6)
    assert life["ratio"] < 1  # the simulated z shortens the life
    for c in (inc, life):  # 90% Wald intervals, the ratio's inside them
        assert c["ci"][0] < c["value"] < c["ci"][1]
        assert c["ratio_ci"][0] < c["ratio"] < c["ratio_ci"][1]
        assert c["se"] == pytest.approx(c["ci"][1] - c["value"], rel=1e-6) or c["se"] > 0


def test_cure_fraction_at_the_covariate_means_is_surpyvals(cure_fit):
    result, direct = cure_fit
    z_mean = float(cure_data()["z"].mean())
    expected = float(np.asarray(direct.cure_probability(pd.DataFrame({"z": [round(z_mean, 4)]}))).ravel()[0])
    assert result["cure"]["cured_at_defaults"] == pytest.approx(expected, rel=1e-3)
    assert result["ratio_labels"] == {"incidence": "odds ratio of ever failing", "life": "time ratio"}


def test_cure_takes_interval_data_unlike_the_semi_parametric_models():
    df = cure_data()
    df["xl"] = np.where(df["c"] == 0, df["x"] * 0.9, df["x"])
    df["xr"] = np.where(df["c"] == 0, df["x"] * 1.1, np.nan)
    out = fitting.fit("lognormal_cure", df, {"xl": "xl", "xr": "xr", "c": "c"}, covariates=["z"])
    assert {c["part"] for c in out["coefficients"]} == {"life", "incidence"}


def test_exponential_cure_time_ratio_inverts_the_rate():
    df = cure_data()
    out = fitting.fit("exponential_cure", df, {"x": "x", "c": "c"}, covariates=["z"])
    life = next(c for c in out["coefficients"] if c["part"] == "life")
    direct = sp.MixtureCure(sp.Exponential).fit_from_df(df, x_col="x", c_col="c", Z_cols=["z"])
    rate = np.asarray(direct.parameters_at(np.array([[0.0], [1.0]])), dtype=float)[:, 0]
    assert life["ratio"] == pytest.approx(rate[0] / rate[1], rel=1e-6)


# ---- correlated lives ------------------------------------------------------------------

def brakes(n: int = 200, seed: int = 0) -> pd.DataFrame:
    """Left and right brakes of one vehicle (Clayton θ = 2, Weibull lives), followed to 220."""
    margins = [sp.Weibull.from_params([100, 2]), sp.Weibull.from_params([200, 3])]
    X = Clayton.from_params([2.0], margins).random(n, random_state=seed)
    return pd.DataFrame({"left": np.minimum(X[:, 0], 220), "left_status": (X[:, 0] > 220).astype(int),
                         "right": np.minimum(X[:, 1], 220), "right_status": (X[:, 1] > 220).astype(int)})


MAPPING = {"x": "left", "c": "left_status"}
OTHER = {"lives": [{"x": "right", "c": "right_status"}]}


def _direct(family, df=None, margins=(sp.Weibull, sp.Weibull)):
    df = brakes() if df is None else df
    return family.fit(df[["left", "right"]].to_numpy(), c=df[["left_status", "right_status"]].to_numpy(),
                      margins=list(margins))


def test_a_named_copula_matches_surpyval():
    out = fitting.fit("correlated_lives", brakes(), MAPPING, unit="hours",
                      options={"correlated": {**OTHER, "copula": "frank"}})
    direct = _direct(Frank)
    assert out["kind"] == "correlated_lives" and out["copula"]["id"] == "frank" and out["unit"] == "Hours"
    theta = out["copula"]["params"][0]
    assert theta["value"] == pytest.approx(float(direct.params[0]), rel=1e-6)
    assert theta["ci"] == pytest.approx(list(direct.param_cb("theta", alpha_ci=0.10)), rel=1e-6)
    assert out["copula"]["ci_level"] == 0.9 and out["copula"]["ci_sides"] == "two-sided"
    assert out["copula"]["kendall_tau"] == pytest.approx(float(direct.kendall_tau()), rel=1e-6)
    assert out["copula"]["kendall_tau_ci"] == pytest.approx(list(direct.kendall_tau_cb(alpha_ci=0.10)), rel=1e-6)
    for k, life in enumerate(out["lives"]):
        assert [p["value"] for p in life["params"]] == pytest.approx(list(direct.margins[k].params), rel=1e-6)
        assert life["life"]["b_lives"][2]["label"] == "B10"
    assert out["lives"][0]["column"] == "left" and out["lives"][1]["status_column"] == "right_status"
    assert out["options"]["correlated"] == {**OTHER, "margins": ["weibull", "weibull"], "copula": "frank"}


def test_joint_reliability_and_its_lower_bound_are_surpyvals():
    out = fitting.fit("correlated_lives", brakes(), MAPPING, options={"correlated": {**OTHER, "copula": "frank"}})
    direct = _direct(Frank)
    live = fitting._MODEL_STORE[out["functions"]["model_id"]]["model"]
    j = correlated_lives.joint(live, [50, 150])
    assert j["reliability"] == pytest.approx(float(direct.sf([[50, 150]])[0]), rel=1e-6)
    assert j["lower"] == pytest.approx(float(np.ravel(direct.cb([[50, 150]], on="sf", bound="lower",
                                                                 alpha_ci=0.10))[0]), rel=1e-6)
    assert j["lower"] < j["reliability"]
    each = [float(direct.margins[0].sf(50)), float(direct.margins[1].sf(150))]
    assert j["each"] == pytest.approx(each, rel=1e-6)
    assert j["independent"] == pytest.approx(each[0] * each[1], rel=1e-6)
    # Positively dependent lives survive together more often than unrelated ones would.
    assert j["reliability"] > j["independent"]
    b10 = out["joint"][0]
    assert b10["each"] == pytest.approx([0.9, 0.9], abs=1e-9) and b10["independent"] == pytest.approx(0.81)
    with pytest.raises(correlated_lives.CorrelatedLivesError, match="one time per life"):
        correlated_lives.joint(live, [50])


def test_both_fail_by_t_is_the_joint_cdf_with_its_upper_bound():
    """DSC-J04: the chance both lives have failed by their times, beside the joint reliability: SurPyval's
    joint CDF, equal to F1 + F2 - 1 + R12 (inclusion-exclusion), with its 90% one-sided upper bound."""
    out = fitting.fit("correlated_lives", brakes(), MAPPING, options={"correlated": {**OTHER, "copula": "frank"}})
    direct = _direct(Frank)
    live = fitting._MODEL_STORE[out["functions"]["model_id"]]["model"]
    j = correlated_lives.joint(live, [50, 150])
    assert j["all_fail"] == pytest.approx(float(direct.ff([[50, 150]])[0]), rel=1e-6)
    f1, f2 = 1 - j["each"][0], 1 - j["each"][1]
    assert j["all_fail"] == pytest.approx(f1 + f2 - 1 + j["reliability"], abs=1e-9)
    assert j["all_fail_upper"] == pytest.approx(float(np.ravel(direct.cb([[50, 150]], on="ff", bound="upper",
                                                                       alpha_ci=0.10))[0]), rel=1e-6)
    assert j["all_fail_upper"] > j["all_fail"]
    assert j["all_fail_independent"] == pytest.approx(f1 * f2, rel=1e-9)
    # Positively dependent lives also fail together more often than unrelated ones would.
    assert j["all_fail"] > j["all_fail_independent"]


def test_best_keeps_the_lowest_aic_of_the_families_that_fit():
    out = fitting.fit("correlated_lives", brakes(), MAPPING, options={"correlated": OTHER})
    ranked = {r["id"]: r for r in out["comparison"]}
    assert set(ranked) == {"gaussian", "student_t", "frank", "clayton", "gumbel", "joe",
                           "gumbel_survival", "clayton_survival", "joe_survival", "unrelated"}
    chosen = min((r for r in ranked.values() if r["aic"] is not None and "note" not in r), key=lambda r: r["aic"])
    assert out["copula"]["id"] == chosen["id"] == "clayton"  # the family the data were drawn from
    assert ranked["clayton"]["aic"] == pytest.approx(float(_direct(Clayton).aic()), rel=1e-6)
    # Saved as the family chosen, so a refit is the same fit.
    assert out["options"]["correlated"]["copula"] == "clayton"


def test_best_for_a_life_keeps_the_distribution_with_the_lowest_aic_on_that_life():
    X = np.column_stack([sp.Gamma.from_params([2.0, 0.02]).random(300, random_state=2),
                         sp.Weibull.from_params([200, 3]).random(300, random_state=3)])
    df = pd.DataFrame(np.round(X, 1), columns=["seal", "bearing"])
    fit = lambda margins: fitting.fit("correlated_lives", df, {"x": "seal"}, unit="hours", options={  # noqa: E731
        "correlated": {"lives": [{"x": "bearing"}], "margins": margins, "copula": "gaussian"}})
    out = fit(["best", "weibull"])
    tried = out["lives"][0]["compared"]
    alone = {m: float(e["dist"].fit(df["seal"].to_numpy()).aic()) for m, e in correlated_lives.MARGINS.items()}
    assert {t["id"]: t["aic"] for t in tried} == pytest.approx(alone, rel=1e-9)
    assert out["lives"][0]["distribution_id"] == min(alone, key=alone.get) == tried[0]["id"]
    assert [t["chosen"] for t in tried] == [True] + [False] * (len(tried) - 1) and tried[0]["delta_aic"] == 0
    # The other life was named, so nothing was tried for it; a refit makes this same fit.
    assert "compared" not in out["lives"][1]
    assert out["options"]["correlated"]["margins"] == [tried[0]["id"], "weibull"]
    aic = lambda o: next(g["value"] for g in o["gof"] if g["id"] == "aic")  # noqa: E731
    assert aic(out) == pytest.approx(aic(fit([tried[0]["id"], "weibull"])), rel=1e-9)


def test_the_copulas_are_compared_with_lives_that_dont_move_together():
    """No copula: each life's own fit, so its AIC is theirs added up."""
    out = fitting.fit("correlated_lives", brakes(), MAPPING, options={"correlated": {**OTHER, "copula": "frank"}})
    direct = _direct(Frank)
    rows = {r["id"]: r for r in out["comparison"]}
    assert set(rows) == {"frank", "unrelated"} and rows["frank"]["chosen"]
    alone = sum(float(m.aic()) for m in direct.margins)
    assert rows["unrelated"]["aic"] == pytest.approx(alone, rel=1e-9)
    assert rows["unrelated"]["delta_aic"] == pytest.approx(alone - float(direct.aic()), rel=1e-6)
    assert rows["unrelated"]["delta_aic"] > 10  # these brakes do


def test_the_curve_gives_every_life_failing_too():
    out = fitting.fit("correlated_lives", brakes(), MAPPING, options={"correlated": {**OTHER, "copula": "frank"}})
    direct = _direct(Frank)
    c = out["curve"]
    k = 20
    t = c["x"][k]
    assert c["all_fail"][k] == pytest.approx(float(direct.ff([[t, t]])[0]), rel=1e-6)
    assert c["all_fail_upper"][k] == pytest.approx(
        float(np.ravel(direct.cb([[t, t]], on="ff", bound="upper", alpha_ci=0.10))[0]), rel=1e-6)
    own = [1 - float(m.sf(t)) for m in direct.margins]
    assert c["all_fail_independent"][k] == pytest.approx(own[0] * own[1], rel=1e-9)


def _inside(outline, X):
    """Which points lie inside an outline of one or more pieces."""
    from matplotlib.path import Path

    x = np.array([np.nan if v is None else v for v in outline["x"]], dtype=float)
    y = np.array([np.nan if v is None else v for v in outline["y"]], dtype=float)
    within = np.zeros(len(X), dtype=bool)
    for piece in np.split(np.arange(len(x)), np.flatnonzero(np.isnan(x))):
        piece = [i for i in piece if not np.isnan(x[i])]
        within ^= Path(np.column_stack([x[piece], y[piece]])).contains_points(X)
    return within


def test_the_pairs_chart_has_every_unit_and_outlines_that_hold_the_share_they_say():
    df = brakes()
    out = fitting.fit("correlated_lives", df, MAPPING, options={"correlated": {**OTHER, "copula": "frank"}})
    pairs = out["pairs"]
    assert pairs["x"][0] == pytest.approx(list(df["left"])) and pairs["running"][1] == list(df["right_status"])
    assert pairs["drawn"] == pairs["rows"] == len(df)
    live = fitting._MODEL_STORE[out["functions"]["model_id"]]["model"]
    drawn = live.random(20000, random_state=1)
    apart = np.column_stack([m.random(20000) for m in live.margins])
    assert {(r["share"], r["related"]) for r in pairs["regions"]} == {(0.5, True), (0.9, True), (0.5, False), (0.9, False)}
    for r in pairs["regions"]:
        assert _inside(r, drawn if r["related"] else apart).mean() == pytest.approx(r["share"], abs=0.02)


def test_the_pairs_chart_draws_at_most_500_units():
    big = pd.concat([brakes()] * 8, ignore_index=True)
    out = fitting.fit("correlated_lives", big, MAPPING, options={"correlated": {**OTHER, "copula": "frank"}})
    assert out["pairs"]["drawn"] == len(out["pairs"]["x"][0]) == 500 and out["pairs"]["rows"] == len(big)


def test_best_sees_lives_that_fail_early_together_through_the_survival_families():
    """MNE-COP-01: two bearings that fail early together (a Gumbel copula on their survival). Set on F
    only, Best picked Gaussian and understated the joint survival; the survival Gumbel fits better and
    is SurPyval's own Gumbel turned 180 degrees."""
    margins = [sp.Weibull.from_params([28000, 1.4]), sp.Weibull.from_params([33000, 1.4])]
    X = Gumbel.rotated(180).from_params([2.2], margins).random(400, random_state=4)
    df = pd.DataFrame({"de": X[:, 0], "nde": X[:, 1]})
    out = fitting.fit("correlated_lives", df, {"x": "de"}, options={"correlated": {"lives": [{"x": "nde"}]}})
    ranked = {r["id"]: r for r in out["comparison"]}
    assert out["copula"]["id"] == "gumbel_survival"
    assert out["copula"]["name"] == "Survival Gumbel"
    assert ranked["gumbel_survival"]["aic"] < ranked["gaussian"]["aic"]
    direct = Gumbel.rotated(180).fit(df[["de", "nde"]].to_numpy(), margins=[sp.Weibull, sp.Weibull])
    assert out["copula"]["params"][0]["value"] == pytest.approx(float(direct.params[0]), rel=1e-6)
    live = fitting._MODEL_STORE[out["functions"]["model_id"]]["model"]
    j = correlated_lives.joint(live, [10000, 10000])
    assert j["reliability"] == pytest.approx(float(direct.sf([[10000, 10000]])[0]), rel=1e-6)
    # A named survival family refits to the same model (as a saved model's refit does).
    again = fitting.fit("correlated_lives", df, {"x": "de"},
                        options={"correlated": {"lives": [{"x": "nde"}], "copula": "gumbel_survival"}})
    assert again["copula"]["params"][0]["value"] == pytest.approx(float(direct.params[0]), rel=1e-6)


def test_three_lives_take_a_gaussian_copula_and_each_their_own_distribution():
    df = brakes()
    rng = np.random.default_rng(3)
    df["hub"] = (df["left"] * 1.5 + rng.weibull(2, len(df)) * 40).round(2)
    out = fitting.fit("correlated_lives", df, MAPPING, options={"correlated": {
        "lives": [{"x": "right", "c": "right_status"}, {"x": "hub"}], "copula": "gaussian",
        "margins": ["weibull", "weibull", "lognormal"]}})
    direct = Gaussian.fit(df[["left", "right", "hub"]].to_numpy(),
                          c=np.column_stack([df["left_status"], df["right_status"], np.zeros(len(df), int)]),
                          margins=[sp.Weibull, sp.Weibull, sp.LogNormal])
    assert [p["name"] for p in out["copula"]["params"]] == ["rho_0_1", "rho_0_2", "rho_1_2"]
    assert [p["value"] for p in out["copula"]["params"]] == pytest.approx(list(direct.params), rel=1e-6)
    assert out["copula"]["params"][2]["words"] == "correlation ρ between lives 2 and 3"
    assert out["lives"][2]["distribution_id"] == "lognormal" and "kendall_tau" not in out["copula"]
    with pytest.raises(FitError, match="joins two lives"):
        fitting.fit("correlated_lives", df, MAPPING, options={"correlated": {
            "lives": [{"x": "right"}, {"x": "hub"}], "copula": "clayton"}})


def test_status_words_and_flipped_flags_read_as_the_first_lifes():
    df = brakes()
    flipped = df.assign(left_status=1 - df["left_status"], right_status=1 - df["right_status"])
    a = fitting.fit("correlated_lives", df, MAPPING, options={"correlated": {**OTHER, "copula": "frank"}})
    b = fitting.fit("correlated_lives", flipped, MAPPING, options={"correlated": {**OTHER, "copula": "frank"},
                                                                    fitting.CENSOR_INVERT_KEY: True})
    assert b["copula"]["params"][0]["value"] == pytest.approx(a["copula"]["params"][0]["value"], rel=1e-9)
    assert b["options"][fitting.CENSOR_INVERT_KEY] is True
    words = df.assign(left_status=np.where(df["left_status"] == 0, "Failed", "Running"),
                      right_status=np.where(df["right_status"] == 0, "Failed", "Running"))
    c = fitting.fit("correlated_lives", words, MAPPING, options={
        "correlated": {**OTHER, "copula": "frank"}, fitting.CENSOR_MAP_KEY: {"Failed": 0, "Running": 1}})
    assert c["copula"]["params"][0]["value"] == pytest.approx(a["copula"]["params"][0]["value"], rel=1e-9)


@pytest.mark.parametrize("mapping, options, words", [
    ({"x": "left"}, {}, "two or more life columns"),
    ({"x": "left", "i": "right_status"}, OTHER, "an item timeline"),
    ({"x": "left"}, {"lives": [{"x": "left"}]}, "its own column"),
    ({"x": "left"}, {"lives": [{"x": "nope"}]}, "isn't in the dataset"),
    ({"x": "left"}, {**OTHER, "copula": "vine"}, "Unknown copula"),
    ({"x": "left"}, {**OTHER, "margins": ["weibull", "beta"]}, "Unknown life distribution"),
    ({"x": "left"}, {**OTHER, "margins": ["weibull"] * 3}, "one life distribution for every life"),
])
def test_requests_it_cant_do_are_refused_in_words(mapping, options, words):
    with pytest.raises(FitError, match=words):
        fitting.fit("correlated_lives", brakes(), mapping, options={"correlated": options})


def test_covariates_and_other_options_are_refused():
    with pytest.raises(FitError, match="no covariates"):
        fitting.fit("correlated_lives", brakes(), MAPPING, covariates=["right"], options={"correlated": OTHER})
    with pytest.raises(FitError, match="correlated_lives only"):
        fitting.fit("weibull", brakes(), MAPPING, options={"correlated": OTHER})


def test_a_blank_life_leaves_its_row_out_and_says_so():
    df = brakes()
    df.loc[3, "right"] = np.nan
    out = fitting.fit("correlated_lives", df, MAPPING, options={"correlated": {**OTHER, "copula": "frank"}})
    assert out["n"] == len(df) - 1
    assert any("1 row with a blank life was left out" in w for w in out["warnings"])


# ---- the app's routes ------------------------------------------------------------------

@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", True)  # Free plan: both models are free
    test_db = mongomock.MongoClient()["reliafy_correlated"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    app.dependency_overrides[get_current_user] = lambda: {"uid": OWNER, "email": "t@example.org", "name": "T"}
    tc = TestClient(app)
    tc.db = test_db
    try:
        yield tc
    finally:
        app.dependency_overrides.clear()


def _files(df):
    return {"file": ("brakes.csv", io.BytesIO(df.to_csv(index=False).encode()), "text/csv")}


def test_listed_fitted_saved_listed_on_models_only_and_rebuilt(client):
    import json

    listed = {d["id"]: d for d in client.get("/api/distributions").json()["distributions"]}
    entry = listed["correlated_lives"]
    assert entry["correlated"] and entry["more"] and not entry["covariates"]
    assert {f["id"] for f in entry["families"]} >= {"best", "gaussian", "frank", "clayton"}
    assert listed["weibull_cure"]["covariates"] and listed["weibull_cure"]["more"]
    assert listed["weibull_cure"]["tvc"] is False

    form = {"x": "left", "c": "left_status", "unit": "hours", "correlated": json.dumps({**OTHER, "copula": "frank"})}
    r = client.post("/api/fit/correlated_lives", data=form, files=_files(brakes()))
    assert r.status_code == 200, r.text
    fresh = r.json()
    at = client.post(fresh["functions"]["joint_path"], json={"at": [50, 150]}).json()
    assert at["reliability"] == pytest.approx(float(_direct(Frank).sf([[50, 150]])[0]), rel=1e-6)

    r = client.post("/api/models", data={"name": "Brakes", "distribution": "correlated_lives", **form},
                    files=_files(brakes()))
    assert r.status_code == 200, r.text
    saved = r.json()
    assert saved["kind"] == "correlated_lives"
    # Never in a list a picker of one life reads; on the Models page's list only.
    assert saved["id"] not in {m["id"] for m in client.get("/api/models").json()["models"]}
    assert saved["id"] in {m["id"] for m in client.get("/api/models?with_correlated=true").json()["models"]}
    detail = client.get(f"/api/models/{saved['id']}").json()
    path = detail["results"]["functions"]["joint_path"]
    assert path == f"/api/models/{saved['id']}/joint-reliability"
    assert "confidence_path" not in detail["results"]["functions"]
    # Brought back from its saved fit (no refit): the same answer.
    from backend.services import models as models_service

    models_service._LIVE.clear()
    again = client.post(path, json={"at": [50, 150]}).json()
    assert again["reliability"] == pytest.approx(at["reliability"], rel=1e-9)
    assert again["lower"] == pytest.approx(at["lower"], rel=1e-6)
    bad = client.post(path, json={"at": [50]})
    assert bad.status_code == 422 and "one time per life" in bad.json()["detail"]


# ---- tools: MCP and its REST twin --------------------------------------------------------

@pytest.mark.usefixtures("mcp_on")
def test_tools_fit_and_save_correlated_lives_and_a_cure_regression(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import config, db
    from backend.routers import ingest as ingest_router
    from backend.services import tokens

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    test_db = mongomock.MongoClient()["reliafy_correlated_tools"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    ingest_router._hits.clear()
    test_db.users.insert_one({"_id": OWNER, "email": "t@example.org", "name": "T", "plan": "pro",
                              "email_verified": True})
    head = {"Authorization": f"Bearer {tokens.create_token(test_db, OWNER, 'api')['token']}"}
    client = TestClient(__import__("backend.main", fromlist=["app"]).app)
    ds = client.post("/api/v1/change/dataset_upload", json={"name": "Brakes", "csv": brakes().to_csv(index=False)},
                     headers=head)
    assert ds.status_code == 200, ds.text
    body = {"distribution": "correlated_lives", "dataset_id": ds.json()["id"], "unit": "hours", "copula": "frank",
            "lives": [{"column": "left", "censor_column": "left_status"},
                      {"column": "right", "censor_column": "right_status"}]}
    r = client.post("/api/v1/analyse/fit", json=body, headers=head)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["kind"] == "correlated_lives" and out["saved"] is False
    assert out["copula"]["params"][0]["value"] == pytest.approx(float(_direct(Frank).params[0]), rel=1e-6)
    assert out["joint_reliability"][0]["label"] == "Each life at its own B10 life"
    r = client.post("/api/v1/change/model_fit", json={**body, "name": "Brakes"}, headers=head)
    assert r.status_code == 200, r.text
    mid = r.json()["model_id"]
    got = client.post("/api/v1/get/model", json={"id": mid}, headers=head).json()
    assert got["kind"] == "correlated_lives" and len(got["lives"]) == 2
    listed = client.post("/api/v1/list/models", json={}, headers=head).json()
    assert mid in {m["id"] for m in listed.get("correlated_lives_models", [])}
    assert mid not in {m["id"] for m in listed["life_models"]}
    # The joint chances at times of one's own: every life at each time, or one time per life.
    direct = _direct(Frank)
    at = lambda **kw: client.post("/api/v1/analyse/reliability_at", json={"model_id": mid, **kw}, headers=head)  # noqa: E731
    r = at(times=[50, 120])
    assert r.status_code == 200, r.text
    assert r.json()["lives"] == ["left", "right"] and [p["t"] for p in r.json()["points"]] == [50, 120]
    p = r.json()["points"][1]
    assert p["every_life_survives"] == pytest.approx(float(direct.sf([[120, 120]])[0]), rel=1e-5)
    assert p["every_life_fails"] == pytest.approx(float(direct.ff([[120, 120]])[0]), rel=1e-5)
    assert p["every_life_survives_lower_90"] < p["every_life_survives"]
    assert p["every_life_fails_upper_90"] > p["every_life_fails"] > p["if_unrelated"]["every_life_fails"]
    each = at(times=[50, 120], each_life=True).json()["points"]
    assert len(each) == 1 and each[0]["times"] == [50, 120]
    assert each[0]["every_life_fails"] == pytest.approx(float(direct.ff([[50, 120]])[0]), rel=1e-5)
    assert "one time per life" in at(times=[50], each_life=True).text
    assert "drop conditional_age" in at(times=[50], conditional_age=10).text
    # Refused in words: one life, or lives with another model.
    one = client.post("/api/v1/analyse/fit", json={**body, "lives": body["lives"][:1]}, headers=head)
    assert one.status_code >= 400
    other = client.post("/api/v1/analyse/fit", json={**body, "distribution": "weibull"}, headers=head)
    assert other.status_code >= 400 and "apply to distribution" in other.text

    ds2 = client.post("/api/v1/change/dataset_upload", json={"name": "Cure", "csv": cure_data().to_csv(index=False)},
                      headers=head).json()
    r = client.post("/api/v1/analyse/fit", json={"distribution": "weibull_cure", "dataset_id": ds2["id"],
                                                 "time_column": "x", "censor_column": "c", "covariates": ["z"]},
                    headers=head)
    assert r.status_code == 200, r.text
    cure = r.json()
    assert {c["part"] for c in cure["coefficients"]} == {"life", "incidence"}
    assert cure["cure"]["cured_at_defaults"] is not None


def test_the_share_that_can_ever_fail_has_a_90pct_interval_by_the_delta_method(cure_fit):
    # c1207 WQA-J06: the share had no interval. Worked by hand: logit π(z) = logit(p) + b·z, so its
    # gradient is (1 / (p (1 − p)), z) on (lfp_p, lfp_p_z); var = g' Σ g from SurPyval's covariance.
    from scipy.stats import norm

    result, direct = cure_fit
    cure = result["cure"]
    z = float(cure["covariates"][0]["value"])
    names = list(direct.parameter_names)
    i, j = names.index("lfp_p"), names.index("lfp_p_z")
    p, b = float(direct.params[i]), float(direct.params[j])
    C = np.asarray(direct.covariance(), dtype=float)
    g = np.array([1 / (p * (1 - p)), z])
    se = math.sqrt(g @ C[np.ix_([i, j], [i, j])] @ g)
    centre = math.log(p / (1 - p)) + b * z
    want = [1 / (1 + math.exp(-(centre + s * norm.ppf(0.95) * se))) for s in (-1, 1)]
    assert cure["susceptible_at_defaults"] == pytest.approx(1 - cure["cured_at_defaults"], rel=1e-9)
    assert cure["susceptible_ci"] == pytest.approx(want, rel=1e-4)
    assert cure["susceptible_ci_level"] == 0.90
    assert cure["susceptible_ci"][0] < cure["susceptible_at_defaults"] < cure["susceptible_ci"][1]
