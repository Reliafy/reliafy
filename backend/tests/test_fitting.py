import io
import math

import matplotlib

matplotlib.use("Agg")  # no display in CI

import numpy as np
import pytest

from backend.fitting import (
    DISCRETE,
    DISTRIBUTIONS,
    REGRESSION_MODELS,
    FitError,
    build_fit_inputs,
    extract_times,
    fit,
    preview,
    read_dataframe,
)


def _csv(text: str) -> bytes:
    return io.BytesIO(text.encode()).getvalue()


def _df(text: str):
    return read_dataframe(_csv(text))


def test_preview_returns_columns_and_rows():
    p = preview(_csv("a,b\n1,2\n3,4\n5,6\n"))
    assert p["columns"] == ["a", "b"]
    assert p["n_rows"] == 3
    assert len(p["preview"]) == 3


def test_extract_times_first_numeric_column():
    times = extract_times(_csv("time\n10\n20\n30\n40\n"))
    assert times.tolist() == [10, 20, 30, 40]


def test_build_inputs_only_maps_set_fields():
    df = _df("x,extra\n10,1\n20,2\n")
    kwargs = build_fit_inputs(df, {"x": "x", "c": "", "n": None})
    assert set(kwargs) == {"x"}
    assert kwargs["x"].tolist() == [10.0, 20.0]


def test_build_inputs_truncation_fills_infinities():
    df = _df("x,tl,tr\n10,5,\n20,,30\n")
    kwargs = build_fit_inputs(df, {"x": "x", "tl": "tl", "tr": "tr"})
    assert kwargs["tl"].tolist() == [5.0, -np.inf]
    assert kwargs["tr"].tolist() == [np.inf, 30.0]


def test_right_truncated_data_fits_and_plots():
    # SurPyval only takes right truncation with Turnbull plotting positions;
    # the Nelson-Aalen default used to fail the whole fit.
    df = _df("x,tr\n" + "".join(f"{t},{3000 if i % 2 else ''}\n" for i, t in
                                 enumerate([120, 340, 510, 700, 980, 1200, 1500, 1800, 2100, 2600])))
    result = fit("weibull", df, {"x": "x", "tr": "tr"})
    assert result["fit_ok"] and result["plot"]["scatter"]["x"]
    untruncated = fit("weibull", df, {"x": "x"})
    assert result["params"][0]["value"] != pytest.approx(untruncated["params"][0]["value"])


# x with a range is read per row (test_exact_and_ranges.py); a sheet whose
# every row gives both can't be fitted, and says so.
def test_fit_refuses_x_and_a_range_on_every_row():
    df = _df("a,b,c\n1,1,2\n2,2,3\n3,3,4\n")
    with pytest.raises(FitError, match="Every row has x"):
        fit("weibull", df, {"x": "a", "xl": "b", "xr": "c"})


def test_fit_surfaces_negative_value_error():
    df = _df("x\n-1\n2\n3\n4\n")
    with pytest.raises(FitError, match="out of range"):
        fit("weibull", df, {"x": "x"})


def test_failures_at_zero_point_to_zero_inflated_and_a_range():
    """EDU-J07: lives of 0 on a lognormal were refused, naming the rows, but pointed nowhere; units dead on
    arrival have two ways in (Zero-inflated, or a range from 0 to the first check), so the refusal names them,
    and the zero-inflated fit then takes the same rows."""
    df = _df("x\n0\n0\n500\n900\n1200\n1500\n2000\n")
    with pytest.raises(FitError) as err:
        fit("lognormal", df, {"x": "x"})
    text = str(err.value)
    assert "rows 1 and 2" in text.lower() and "Zero-inflated under Advanced fit options" in text
    assert "xl to xr" in text
    assert fit("lognormal", df, {"x": "x"}, options={"zi": True})["extra_params"]
    # A time below 0 isn't a unit dead on arrival: no pointer.
    with pytest.raises(FitError) as err:
        fit("weibull", _df("x\n-1\n2\n3\n4\n"), {"x": "x"})
    assert "Zero-inflated" not in str(err.value)


def test_fit_surfaces_non_numeric_error():
    df = _df("x\n10\nabc\n30\n40\n")
    with pytest.raises(FitError, match="no number in “x”: row 2"):
        fit("weibull", df, {"x": "x"})


def test_fit_weibull_basic():
    df = _df("x\n" + "\n".join(map(str, [10, 20, 30, 40, 50, 60, 70, 80])) + "\n")
    result = fit("weibull", df, {"x": "x"})
    assert result["distribution"] == "Weibull"
    assert result["n"] == 8
    names = {p["name"] for p in result["params"]}
    assert names == {"alpha", "beta"}
    plot = result["plot"]
    assert len(plot["scatter"]["x"]) == len(plot["scatter"]["y"])
    assert len(plot["x_ticks"]["vals"]) == len(plot["x_ticks"]["labels"])


def test_fit_large_scale_weibull_is_json_safe_with_bounds():
    # Regression: SurPyval's autograd Hessian goes NaN for large-scale fits
    # (scale ~thousands), which used to make the result non-JSON-serialisable
    # (500) and the confidence band all-NaN. The result must be valid JSON and
    # the band must be finite (covariance is backfilled).
    import json

    rng = np.random.default_rng(11)
    x = 9210.0 * rng.weibull(1.84, size=200)
    df = _df("x\n" + "\n".join(map(str, x.round(1))) + "\n")
    result = fit("weibull", df, {"x": "x"})

    # Valid JSON with allow_nan=False — i.e. no NaN/Inf leaks through.
    json.dumps(result, allow_nan=False)

    bounds = result["plot"]["bounds"]
    lower, upper = bounds["lower"], bounds["upper"]
    assert lower and upper
    assert all(v is not None and np.isfinite(v) for v in lower + upper)
    assert all(lo <= up for lo, up in zip(lower, upper))


def test_fit_weibull_with_right_censoring():
    df = _df("x,c\n10,0\n20,0\n30,1\n40,0\n50,1\n60,0\n70,0\n80,1\n")
    result = fit("weibull", df, {"x": "x", "c": "c"})
    assert result["params"][1]["value"] > 0  # beta


def test_fit_weibull_with_counts():
    df = _df("x,n\n10,3\n20,5\n30,2\n40,4\n")
    result = fit("weibull", df, {"x": "x", "n": "n"})
    assert result["n"] == 14


def test_fit_weibull_interval_censored():
    df = _df("lo,hi\n9,11\n18,22\n28,33\n40,45\n55,60\n68,75\n")
    result = fit("weibull", df, {"xl": "lo", "xr": "hi"})
    assert result["params"][0]["value"] > 0  # alpha


def test_fit_includes_functions_and_gof():
    values = [10, 20, 30, 40, 50, 60, 70, 80]
    df = _df("x\n" + "\n".join(map(str, values)) + "\n")
    result = fit("weibull", df, {"x": "x"})

    curves = result["functions"]["curves"]
    ids = [f["id"] for f in result["functions"]["meta"]]
    assert ids == ["sf", "ff", "hf", "Hf", "df"]
    assert len(curves["x"]) == len(curves["sf"]) > 0
    for fn in ids:
        assert fn in curves

    gof_ids = {g["id"] for g in result["gof"]}
    assert {"log_likelihood", "aic", "bic"} <= gof_ids
    for g in result["gof"]:
        assert isinstance(g["value"], float)


def _covariate_df():
    import numpy as np
    import pandas as pd

    from surpyval import Weibull

    rng = np.random.default_rng(3)
    n = 120
    age = rng.normal(50, 10, n)
    sex = rng.choice(["M", "F"], n)
    beta = 0.04 * (age - 50) + np.where(sex == "M", 0.5, 0.0)
    x = Weibull.random(n, 12, 2.0) * np.exp(-beta / 2)
    return pd.DataFrame(
        {"time": np.round(x, 3), "age": np.round(age, 1), "sex": sex,
         "censored": np.zeros(n, dtype=int)}
    )


def test_fit_weibull_ph_with_covariate_columns():
    df = _covariate_df()
    result = fit("weibull_ph", df, {"x": "time", "c": "censored"}, covariates=["age"])
    assert result["kind"] == "regression"
    # Baseline alpha/beta plus one coefficient for age with a hazard ratio.
    assert {p["name"] for p in result["params"]} == {"alpha", "beta"}
    assert [c["name"] for c in result["coefficients"]] == ["age"]
    assert result["coefficients"][0]["hazard_ratio"] > 0
    assert "plot" not in result
    assert {"aic", "bic"} <= {g["id"] for g in result["gof"]}


def test_fit_weibull_ph_with_formula_expands_categoricals():
    df = _covariate_df()
    result = fit("weibull_ph", df, {"x": "time", "c": "censored"}, formula="age + sex")
    names = [c["name"] for c in result["coefficients"]]
    assert "age" in names
    assert any(name.startswith("sex") for name in names)


def test_regression_calculator_and_evaluate():
    from backend.fitting import ModelNotFound, evaluate

    df = _covariate_df()
    result = fit("weibull_ph", df, {"x": "time", "c": "censored"}, formula="age + sex")
    funcs = result["functions"]
    assert funcs is not None
    fields = {f["name"]: f for f in funcs["covariates"]}
    assert fields["age"]["type"] == "number"
    assert fields["sex"]["type"] == "category"
    assert set(fields["sex"]["options"]) == {"M", "F"}

    # Higher age + male should reduce survival relative to younger + female.
    mid = 150
    high = evaluate(funcs["model_id"], {"age": 70, "sex": "M"})["curves"]["sf"]
    low = evaluate(funcs["model_id"], {"age": 30, "sex": "F"})["curves"]["sf"]
    assert high[mid] < low[mid]

    with pytest.raises(ModelNotFound):
        evaluate("does-not-exist", {})

    # Custom x-range recomputes the curves over the new limits, keeping the
    # stored grid's resolution (point count).
    default_x = evaluate(funcs["model_id"], {"age": 50, "sex": "M"})["curves"]["x"]
    wide = evaluate(funcs["model_id"], {"age": 50, "sex": "M"}, x_max=default_x[-1] * 2)["curves"]["x"]
    assert len(wide) == len(default_x)
    assert wide[0] == 0.0
    assert abs(wide[-1] - default_x[-1] * 2) < 1e-6
    zoom = evaluate(funcs["model_id"], {"age": 50, "sex": "M"}, x_min=10, x_max=50)["curves"]["x"]
    assert abs(zoom[0] - 10) < 1e-6 and abs(zoom[-1] - 50) < 1e-6


def test_additive_hazards_negative_cumhazard_warns_not_clamps():
    """An additive-hazards fit can drive the cumulative hazard negative, where
    the reliability would rise above 1. Since SurPyval 0.25 those points are
    outside the model's support (nan); we surface that as a warning and leave
    them out rather than silently clamp them — and other model forms stay
    silent."""
    import pandas as pd
    from backend.fitting import evaluate

    rng = np.random.default_rng(0)
    z = rng.normal(0, 1, 120)
    x = rng.weibull(1.6, 120) * 900 * np.exp(-0.15 * z) + 1
    df = pd.DataFrame({"time": x, "z": z})

    ah = fit("weibull_ah", df, {"x": "time"}, covariates=["z"])
    ah_id = ah["functions"]["model_id"]
    warned = False
    for zval in (-4, -3, 3, 4):
        curves = evaluate(ah_id, {"z": zval})["curves"]
        if "warning" in curves:
            warned = True
            # Nothing is clamped: the points outside the support are left out
            # (null), and no reliability shown is above 1.
            assert None in curves["sf"]
            assert max(v for v in curves["sf"] if v is not None) <= 1.0
    assert warned, "additive-hazards fit should warn where the cumulative hazard goes negative"

    # A proportional-hazards fit keeps the hazard non-negative -> no warning.
    ph = fit("weibull_ph", df, {"x": "time"}, covariates=["z"])
    assert "warning" not in evaluate(ph["functions"]["model_id"], {"z": -4})["curves"]


def test_confidence_bounds_custom_range():
    from backend.fitting import confidence_bounds

    df = _df("t\n" + "\n".join(str(v) for v in range(10, 210, 10)) + "\n")
    result = fit("weibull", df, {"x": "t"}, None, None, None)
    model_id = result["functions"]["model_id"]
    base = confidence_bounds(model_id, on="sf")["x"]
    wide = confidence_bounds(model_id, on="sf", x_max=base[-1] * 1.5)["x"]
    assert len(wide) == len(base)
    assert abs(wide[-1] - base[-1] * 1.5) < 1e-6


@pytest.mark.parametrize("dist_id", ["weibull_aft", "exponential_aft", "lognormal_aft", "gamma_aft"])
def test_fit_aft_models(dist_id):
    import json

    df = _covariate_df()
    result = fit(dist_id, df, {"x": "time", "c": "censored"}, formula="age + sex")
    json.dumps(result, allow_nan=False)
    assert result["kind"] == "regression"
    assert result["effect"] == "aft"
    assert result["ratio_label"] == "time ratio"
    assert any(c["name"] == "age" for c in result["coefficients"])
    # The time ratio, what the life is multiplied by, is exp(-β) (SurPyval's
    # β speeds the clock), as both the generic ratio and the legacy key.
    c0 = result["coefficients"][0]
    assert c0["ratio"] == pytest.approx(math.exp(-c0["value"]))
    assert c0["ratio"] == pytest.approx(c0["hazard_ratio"])
    assert result["functions"] is not None  # calculator curves available


@pytest.mark.parametrize("dist_id,effect,ratio_label", [
    ("weibull_po", "odds", "odds ratio"),
    ("gamma_po", "odds", "odds ratio"),
    ("weibull_ah", "additive", None),
    ("lognormal_ah", "additive", None),
])
def test_fit_po_ah_models(dist_id, effect, ratio_label):
    import json

    df = _covariate_df()
    result = fit(dist_id, df, {"x": "time", "c": "censored"}, formula="age + sex")
    json.dumps(result, allow_nan=False)
    assert result["kind"] == "regression"
    assert result["effect"] == effect
    assert result["ratio_label"] == ratio_label
    c0 = result["coefficients"][0]
    assert "value" in c0 and "ci" in c0  # coefficient + 95% CI
    if ratio_label is None:
        assert "ratio" not in c0  # additive hazards has no ratio
    else:
        assert c0["ratio"] == pytest.approx(c0["hazard_ratio"])
    # Baseline params now carry a CI too.
    assert "ci" in result["params"][0]
    assert result["functions"] is not None


def test_fit_cox_ph_has_coefficients_no_baseline():
    df = _covariate_df()
    result = fit("cox_ph", df, {"x": "time", "c": "censored"}, formula="age + sex")
    assert result["kind"] == "regression"
    assert result["params"] == []  # semi-parametric: no baseline distribution
    assert any(c["name"] == "age" for c in result["coefficients"])


@pytest.mark.parametrize("dist_id", list(REGRESSION_MODELS))
def test_fit_all_regression_models(dist_id):
    """Every regression family in the registry fits and shapes a JSON-safe
    payload with covariate coefficients — guards the Logistic/Gumbel families."""
    import json

    df = _covariate_df()
    mapping = {"x": "time", "c": "censored"}
    if REGRESSION_MODELS[dist_id].get("frailty"):
        # A shared-frailty model needs its Group by column (#179).
        df = df.assign(site=[f"S{i % 8}" for i in range(len(df))])
        mapping["group"] = "site"
    if REGRESSION_MODELS[dist_id].get("cure"):
        # A share that never fails needs units that outlast the rest: one in three, watched well past the
        # last failure (SurPyval 0.36 refuses one where every unit failed).
        last = df["time"].max() * 3
        never = np.arange(len(df)) % 3 == 0
        df = df.assign(time=np.where(never, last, df["time"]), censored=never.astype(int))
    result = fit(dist_id, df, mapping, formula="age + sex")
    json.dumps(result, allow_nan=False)
    assert result["kind"] == "regression"
    assert any(c["name"] == "age" for c in result["coefficients"])


def test_unknown_distribution_raises():
    df = _df("x\n10\n20\n30\n")
    with pytest.raises(FitError, match="Unknown model"):
        fit("not_a_distribution", df, {"x": "x"})


@pytest.mark.parametrize("dist_id", list(DISCRETE))
def test_fit_discrete_distributions(dist_id):
    import json

    # Whole-count cycles-to-failure.
    cycles = [3, 5, 5, 6, 7, 7, 8, 8, 9, 10, 11, 12, 14, 16, 20]
    df = _df("cycles\n" + "\n".join(map(str, cycles)) + "\n")
    result = fit(dist_id, df, {"x": "cycles"}, None, None, "cycles")

    assert result["kind"] == "discrete"
    assert result["distribution_id"] == dist_id
    assert result["n"] == len(cycles)
    # Discrete models carry no probability paper — no plot.
    assert result["plot"] is None
    # Fitted parameters with confidence intervals, plus goodness-of-fit.
    assert len(result["params"]) >= 1
    assert all("ci" in p for p in result["params"])
    assert {"aic", "bic"} <= {g["id"] for g in result["gof"]}
    # Reliability functions and life metrics are available for the calculator.
    assert "curves" in result["functions"]
    assert result["metrics"]["median"] is not None
    # The payload must be valid JSON (no NaN/Inf leaks).
    json.dumps(result, allow_nan=False)


def test_discrete_not_in_continuous_best_fit():
    # Discrete distributions must not compete in the continuous "best fit"
    # comparison (incompatible supports) — the two registries stay disjoint.
    assert set(DISCRETE) & set(DISTRIBUTIONS) == set()


def test_discrete_rejects_non_integer_values():
    df = _df("cycles\n3.5\n5.2\n7\n9.1\n")
    with pytest.raises(FitError, match="whole-number"):
        fit("discrete_weibull", df, {"x": "cycles"})


def test_discrete_rejects_sub_one_values():
    df = _df("cycles\n0\n1\n2\n3\n")
    with pytest.raises(FitError, match="count from 1"):
        fit("geometric", df, {"x": "cycles"})


def test_discrete_accepts_integer_valued_floats():
    # CSV parsing yields floats (3.0); those are whole numbers and must fit.
    df = _df("cycles\n3.0\n5.0\n5.0\n7.0\n9.0\n10.0\n12.0\n16.0\n20.0\n")
    result = fit("discrete_weibull", df, {"x": "cycles"})
    assert result["kind"] == "discrete"


def test_confidence_bounds_two_sided_and_one_sided():
    import json

    from backend.fitting import ModelNotFound, confidence_bounds

    df = _df("x\n" + "\n".join(map(str, range(10, 110, 10))) + "\n")
    mid = fit("weibull", df, {"x": "x"})["functions"]["model_id"]

    two = confidence_bounds(mid, on="sf", alpha_ci=0.05, bound="two-sided")
    json.dumps(two, allow_nan=False)
    assert two["lower"] and two["upper"] and len(two["x"]) == len(two["lower"])
    # Lower bound sits below the upper bound wherever both are finite.
    pairs = [(lo, up) for lo, up in zip(two["lower"], two["upper"]) if lo is not None and up is not None]
    assert pairs and all(lo <= up for lo, up in pairs)

    lower = confidence_bounds(mid, on="sf", alpha_ci=0.1, bound="lower")
    assert lower["lower"] is not None and lower["upper"] is None
    upper = confidence_bounds(mid, on="ff", alpha_ci=0.1, bound="upper")
    assert upper["lower"] is None and upper["upper"] is not None

    with pytest.raises(FitError, match="between 0"):
        confidence_bounds(mid, alpha_ci=1.5)
    with pytest.raises(ModelNotFound):
        confidence_bounds("does-not-exist")


def test_confidence_bounds_available_for_discrete():
    from backend.fitting import confidence_bounds

    mid = fit("geometric", _df("c\n3\n5\n6\n7\n8\n9\n10\n12\n16\n20\n"), {"x": "c"})["functions"]["model_id"]
    cb = confidence_bounds(mid, on="sf", alpha_ci=0.05, bound="two-sided")
    assert cb["lower"] and cb["upper"]


def test_probability_plot_excludes_censored_points():
    """Only failures are plotted on probability paper. Censored units adjust the
    failures' plotting positions but must not be drawn as points — SurPyval hands
    back a position for every observation, reusing the previous failure's F."""
    # 5 failures + 1 suspension.
    df = _df("t,c\n1350,0\n1620,0\n1780,0\n2050,0\n2200,0\n2420,1\n")
    result = fit("weibull", df, {"x": "t", "c": "c"})
    scatter = result["plot"]["scatter"]

    assert len(scatter["x"]) == 5, "the suspension must not be plotted"
    # The suspension's time is absent from the plotted points...
    times = [round(float(np.exp(v)), 3) for v in scatter["x"]]
    assert not any(abs(t - 2420) < 1 for t in times)
    # ...and no duplicated plotting position sneaks in.
    assert len(set(scatter["y"])) == len(scatter["y"])


@pytest.mark.parametrize("dist_id", list(DISTRIBUTIONS))
def test_fit_all_distributions(dist_id):
    values = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
    if dist_id == "beta":
        values = [v / 101 for v in values]  # the Beta lives on (0, 1)
    df = _df("x\n" + "\n".join(map(str, values)) + "\n")
    result = fit(dist_id, df, {"x": "x"})
    assert result["distribution_id"] == dist_id
    assert result["n"] == len(values)
    assert len(result["params"]) >= 1
    plot = result["plot"]
    # Every transformed coordinate must be finite for Plotly to render it.
    for key in ("x", "y"):
        assert np.isfinite(plot["scatter"][key]).all()
        assert np.isfinite(plot["line"][key]).all()
    assert np.isfinite(plot["x_range"]).all()
    assert np.isfinite(plot["y_range"]).all()


def test_params_carry_confidence_intervals():
    import json

    import numpy as np
    import pandas as pd

    from backend import fitting

    rng = np.random.default_rng(1)
    df = pd.DataFrame({"t": np.round(rng.weibull(2.0, 60) * 100, 2)})
    r = fitting.fit("weibull", df, {"x": "t"}, None, None, None)
    json.dumps(r, allow_nan=False)
    for p in r["params"]:
        assert p["se"] is not None and p["se"] > 0
        lo, hi = p["ci"]
        assert lo < p["value"] < hi


def test_randomness_verdicts():
    import numpy as np
    import pandas as pd

    from backend import fitting

    rng = np.random.default_rng(2)
    wear = pd.DataFrame({"t": np.round(rng.weibull(3.0, 80) * 100, 2)})
    r = fitting.fit("weibull", wear, {"x": "t"}, None, None, None)
    assert r["randomness"]["verdict"] == "wear_out"
    assert r["randomness"]["beta_ci"][0] > 1

    rand = pd.DataFrame({"t": np.round(rng.exponential(100, 80), 2)})
    r2 = fitting.fit("weibull", rand, {"x": "t"}, None, None, None)
    assert r2["randomness"]["verdict"] == "random"

    r3 = fitting.fit("exponential", rand, {"x": "t"}, None, None, None)
    assert r3["randomness"] == {"verdict": "random", "basis": "memoryless"}

    r4 = fitting.fit("lognormal", wear, {"x": "t"}, None, None, None)
    assert "randomness" not in r4


def test_expo_weibull_paper_transform_is_stable_and_matches_surpyval():
    """Reliafy's log-space Exponentiated Weibull paper transform equals
    SurPyval's wherever SurPyval's is finite, and stays finite for the tiny
    ``mu`` a near-uniform sample's MLE can reach (where ``p ** (1/mu)``
    underflows)."""
    from surpyval import ExpoWeibull

    from backend.fitting import _expo_weibull_paper_y

    p = np.linspace(0.01, 0.99, 25)
    for mu in (0.3, 1.0, 4.0):
        ref = ExpoWeibull.mpp_y_transform(p, 50.0, 1.5, mu)
        assert np.allclose(_expo_weibull_paper_y(p, mu), ref, rtol=1e-12, atol=1e-12)
    tiny = _expo_weibull_paper_y(p, 5e-4)
    assert np.isfinite(tiny).all() and np.all(np.diff(tiny) > 0)  # still monotone


def test_a_plot_of_failures_all_at_one_time_has_an_axis_to_draw_on():
    """Four failures found at the same yearly proof test: the axis ran from 365 to 365, so the
    fitted line and its band were a dot. It runs from 0 to twice that time instead."""
    import surpyval

    from backend.fitting import _shape_plot

    model = surpyval.Exponential.fit([365.0] * 120, [0] * 4 + [1] * 116)
    plot = _shape_plot(model, surpyval.Exponential)
    assert plot["x_range"] == [0.0, 730.0]
    assert plot["scatter"]["x"] == [365.0]
    # On exponential paper y is the cumulative hazard: λt, a straight line through the point's height.
    at = dict(zip(plot["line"]["x"], plot["line"]["y"]))
    assert at[730.0] == pytest.approx(730 * model.params[0])
    assert plot["y_range"][1] > plot["bounds"]["upper"][-1] > at[730.0] > plot["bounds"]["lower"][-1]
    assert plot["y_ticks"]["labels"] == ["1%", "2%", "5%", "10%"]


def test_a_plot_of_one_failure_among_units_run_hardly_further_keeps_its_axis():
    """One found leaking at 500 hours, one unit run to 501: the axis ran from 500 to 501. It runs from a quarter
    of the failure's time to twice it on a log axis, and from nought on a plain one."""
    import surpyval

    from backend.fitting import _shape_plot

    x, c = [500.0] * 30 + [501.0], [-1] + [1] * 30
    plot = _shape_plot(surpyval.Weibull.fit(x, c, fixed={"beta": 2.0}), surpyval.Weibull, "Turnbull")
    assert np.exp(plot["x_range"]) == pytest.approx([125, 1000])
    assert plot["x_ticks"]["labels"] == ["125", "250", "500", "1000"]
    assert plot["y_range"][0] < plot["line"]["y"][0] < plot["line"]["y"][-1] < plot["y_range"][1]
    plain = _shape_plot(surpyval.Exponential.fit(x, c), surpyval.Exponential, "Turnbull")
    assert plain["x_range"] == [0.0, 1000.0]
    # Failures at two times, or units run well past the one: the data's own range.
    for more in ([500.0] * 30 + [900.0], [500.0] * 29 + [502.0, 501.0]):
        flags = c if more[-1] == 900 else [0] + [1] * 28 + [0, 1]
        got = _shape_plot(surpyval.Weibull.fit(more, flags, fixed={"beta": 2.0}), surpyval.Weibull, "Turnbull")
        assert np.exp(got["x_range"][0]) > 450
