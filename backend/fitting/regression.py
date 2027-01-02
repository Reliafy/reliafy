"""Regression fits: covariates as a formula, the fit, its tests and its metrics."""

from __future__ import annotations

import math
import re
from typing import Optional

import numpy as np
import pandas as pd

from backend import fit_state, param_intervals
from backend.units import unit_in_text
from backend.formula_check import FormulaRejected, check_formula
from backend.model_validation import validate_regression
from backend import regression_diagnostics
from backend.method_labels import note_fit
from backend.warn_capture import collect_warnings, ignore_warnings
from backend import more_models
from backend.numbers import exp_interval, finite_or_none

from backend.fitting.common import FitError
from backend.fitting.distributions import REGRESSION_MODELS
from backend.fitting.store import _MODEL_STORE, _store_model, surpyval_unit
from backend.fitting.messages import (
    local_maximum_note, no_maximum_notice, outside_support_message, reissue_deprecations, without_intervals,
)
from backend.fitting.inputs import combine_exact_and_ranges, interval_frame, truncation_problem
from backend.fitting.curves import FUNCTIONS, _eval_functions
from backend.fitting.metrics import _goodness_of_fit
from backend.optional import left_out


# What a coefficient's ratio means per regression effect (None = no natural
# ratio; additive-hazards coefficients are additive, shown as the coefficient
# only).
_RATIO_LABELS = {"hazard": "hazard ratio", "aft": "time ratio", "odds": "odds ratio"}
# SurPyval's sign: an AFT coefficient β accelerates the clock (the item ages
# exp(β) times as fast, so its life is multiplied by exp(-β)), and a PO
# coefficient multiplies the odds of *surviving* by exp(β). The ratio we show
# reads the same way as a hazard ratio's words: the time ratio is what the life
# is multiplied by, the odds ratio what the odds of having failed are
# multiplied by. Both are exp(-β); a hazard ratio is exp(β).
_RATIO_SIGN = {"hazard": 1.0, "aft": -1.0, "odds": -1.0}


def coefficient_ratio(effect: str, value: float, ci=None) -> tuple[Optional[float], Optional[list]]:
    """The ratio a coefficient shows and its interval, in the direction the
    words read (see ``_RATIO_SIGN``): ``(ratio, [lo, hi] or None)``. Either
    is None when it has no finite number (:func:`backend.numbers.exp_interval`)."""
    sign = _RATIO_SIGN.get(effect, 1.0)
    with np.errstate(over="ignore"):
        ratio = finite_or_none(np.exp(sign * float(value)))
    return ratio, exp_interval(ci, sign)


# A text column with more levels than this isn't a category (an id, a note).
MAX_CATEGORY_LEVELS = 30


def covariates_as_formula(df: pd.DataFrame, covariates) -> tuple[pd.DataFrame, Optional[str]]:
    """Ticked covariate columns, ready to fit: a text column of numbers is
    read as numbers, and a text column of labels (a site, a supplier) as a
    category, each level against a base level (the first in A–Z order, named
    on the Effects tab). Returns ``(df, formula)``: ``formula`` is None when
    every column is numeric (fit with ``Z_cols``), else the columns joined
    with ``+``, which SurPyval expands into one term per level. Raises
    :class:`FitError` for a column that can't be a covariate."""
    cols = [str(c) for c in covariates or []]
    if not cols:
        return df, None
    df = df.copy()
    categorical = []
    for col in cols:
        if col not in df.columns:
            raise FitError(f"The data has no column named '{col}'.")
        series = df[col]
        if pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
            continue
        text = series.dropna().astype(str).str.strip()
        text = text[text != ""]
        numbers = pd.to_numeric(text, errors="coerce")
        if len(text) and numbers.notna().all():
            df[col] = pd.to_numeric(series.astype(str).str.strip().replace("", np.nan), errors="coerce")
            continue
        levels = text.unique()
        if len(levels) < 2:
            raise FitError(f"“{col}” has the same value in every row, so it can't explain any difference "
                           "in life: untick it.")
        if len(levels) > MAX_CATEGORY_LEVELS:
            raise FitError(f"“{col}” holds text with {len(levels):,} different values, too many to compare "
                           f"as groups (up to {MAX_CATEGORY_LEVELS}). If it names each item, untick it; if "
                           "it holds numbers, fix the rows that aren't.")
        if series.isna().any() or (series.astype(str).str.strip() == "").any():
            raise FitError(f"Some rows have no “{col}”. Fill them in, or untick it.")
        df[col] = series.astype(str).str.strip()
        categorical.append(col)
    if not categorical:
        return df, None

    def term(c: str) -> str:
        return c if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", c) else f"`{c}`"

    return df, " + ".join(term(c) for c in cols)


_LEVEL_TERM = re.compile(r"^(?P<var>.+)\[T\.(?P<level>.+)\]$")


def base_levels(names, fields) -> dict:
    """The base level each categorical covariate's effects are against: the
    one of its levels (from the calculator ``fields``) with no coefficient of
    its own. ``{"site": "East"}``; a variable whose base can't be told
    (several levels without a term, or none) is left out."""
    from backend.tvc import level_variable

    seen: dict = {}
    for n in names or []:
        m = _LEVEL_TERM.match(str(n))
        if m:
            seen.setdefault(level_variable(m["var"]), set()).add(m["level"])
    out = {}
    for f in fields or []:
        if f.get("type") != "category" or f["name"] not in seen:
            continue
        rest = [str(o) for o in f.get("options") or [] if str(o) not in seen[f["name"]]]
        if len(rest) == 1:
            out[f["name"]] = rest[0]
    return out


def regression_inputs(
    distribution: str,
    df: pd.DataFrame,
    mapping: dict,
    covariates: Optional[list],
    formula: Optional[str],
    cox_opts: Optional[dict] = None,
    frailty_family: Optional[str] = None,
) -> dict:
    """What a regression fit hands SurPyval: ``{"fitter", "df", "mapping",
    "fit_kwargs", "cox_kwargs", "cox_opts", "interval"}`` — the fitter, the
    data frame as prepared (inspection rows read, text covariates as
    categories) and the ``fit_from_df`` keywords. Shared by the fit and by
    Download as Python, so the script makes the very same call. Raises
    :class:`FitError`."""
    entry = REGRESSION_MODELS[distribution]
    fitter = more_models.frailty_fitter(distribution, frailty_family) if entry.get("frailty") else entry["fitter"]
    mapping = {k: v for k, v in mapping.items() if v}
    try:
        cox_opts = regression_diagnostics.clean_cox_options(distribution, cox_opts, df.columns, covariates)
    except regression_diagnostics.CoxOptionError as exc:
        raise FitError(str(exc)) from exc

    # Only pass columns that were actually mapped — not every fitter (e.g. Cox)
    # accepts every optional column keyword. Inspection (interval-censored)
    # data maps ``xl``/``xr`` in place of ``x`` (#237): SurPyval 0.23's
    # ``fit_from_df`` takes them as ``xl_col``/``xr_col`` (#571), the same
    # model as ``fit`` with a two-column ``x``. Exact values on some rows and
    # ranges on others are read as one pair first.
    df, mapping = combine_exact_and_ranges(df, mapping)
    window = truncation_problem(df, mapping)
    if window:
        raise FitError(window["text"])
    interval = bool(mapping.get("xl") or mapping.get("xr"))
    if interval:
        if not (mapping.get("xl") and mapping.get("xr")) or mapping.get("x"):
            raise FitError("Map the failure time to x, or inspection data to both xl (the last inspection "
                           "it passed) and xr (the one that found it failed), not both.")
        if distribution == "cox_ph":
            raise FitError("Cox PH can't fit interval-censored (inspection) data: its partial likelihood "
                           "needs each failure's exact time. Choose a parametric regression model (e.g. "
                           "Weibull PH), which takes the intervals as they are.")
        # Blank bounds and a failed / still running status, read as a plain fit reads them.
        df, mapping = interval_frame(df, mapping)
        fit_kwargs = {"xl_col": mapping["xl"], "xr_col": mapping["xr"]}
    else:
        fit_kwargs = {"x_col": mapping.get("x")}
    for field, kw in (("c", "c_col"), ("n", "n_col"), ("tl", "tl_col"), ("tr", "tr_col")):
        if mapping.get(field):
            fit_kwargs[kw] = mapping[field]
    if formula:
        try:
            fit_kwargs["formula"] = check_formula(formula, df.columns)
        except FormulaRejected as exc:
            raise FitError(str(exc)) from exc
    elif covariates:
        # A ticked text column is a category: fit it as one.
        df, auto = covariates_as_formula(df, covariates)
        if auto:
            fit_kwargs["formula"] = check_formula(auto, df.columns)
        else:
            fit_kwargs["Z_cols"] = list(covariates)
    cox_kwargs = regression_diagnostics.cox_fit_kwargs(cox_opts)
    fit_kwargs = more_models.regression_fit_kwargs(distribution, mapping, fit_kwargs)

    return {"entry": entry, "fitter": fitter, "df": df, "mapping": mapping, "fit_kwargs": fit_kwargs,
            "cox_kwargs": cox_kwargs, "cox_opts": cox_opts, "interval": interval}


def _fit_regression(
    distribution: str,
    df: pd.DataFrame,
    mapping: dict,
    covariates: Optional[list],
    formula: Optional[str],
    covariate_units: Optional[dict] = None,
    cox_opts: Optional[dict] = None,
    frailty_family: Optional[str] = None,
    unit: Optional[str] = None,
) -> dict:
    inputs = regression_inputs(distribution, df, mapping, covariates, formula, cox_opts, frailty_family)
    entry, fitter, df, mapping = inputs["entry"], inputs["fitter"], inputs["df"], inputs["mapping"]
    fit_kwargs, cox_kwargs, cox_opts, interval = (inputs["fit_kwargs"], inputs["cox_kwargs"],
                                                  inputs["cox_opts"], inputs["interval"])

    try:
        with collect_warnings() as caught:
            model = note_fit(fitter.fit_from_df(df, **fit_kwargs, **cox_kwargs, unit=surpyval_unit(unit)))
        # A stratified Cox model reads its stratum from the covariate row.
        model = regression_diagnostics.stratify(model, cox_opts)
        reissue_deprecations(caught)
        gof = _goodness_of_fit(model)
    except Exception as exc:
        x_col, c_col = mapping.get("x") or mapping.get("xl"), mapping.get("c")
        msg = None
        if x_col in df.columns:
            base = getattr(fitter, "distribution", None)
            msg = outside_support_message(
                exc, pd.to_numeric(df[x_col], errors="coerce").to_numpy(dtype=float),
                pd.to_numeric(df[c_col], errors="coerce").to_numpy(dtype=float)
                if c_col in df.columns else None,
                entry["name"], getattr(base, "support", (0.0, np.inf)))
        raise FitError(msg or fit_state.reason(exc) or f"{type(exc).__name__}") from exc

    params_arr = np.asarray(model.params, dtype=float)
    k_dist = int(getattr(model, "k_dist", 0) or 0)

    # Standard errors (baseline params then coefficients) for 90% Wald intervals.
    # Unavailable for semi-parametric Cox / when the Hessian is singular.
    try:
        ses = np.asarray(model.standard_errors(), dtype=float).ravel()
        if ses.size != params_arr.size:
            ses = None
    except Exception:  # noqa: BLE001
        left_out("fitting.regression._fit_regression")
        ses = None

    late_entry = k_dist > 0 and _has_late_entry(df, mapping)
    if late_entry:
        # SurPyval's covariance for a parametric regression with late entry is wrong (#1150): on
        # HWF-J01's drives the KV-10 coefficient's SE came back 0.0038 (row file) or 0.038 (counts)
        # against 0.041 from the likelihood by hand, and TS-12's nan or 0.024 against 0.042. A wrong
        # interval is worse than none: no SEs, intervals, p-values or bounds, and the reason said.
        ses = None
        model.app_bounds_reason = LATE_ENTRY_NOTE

    def _ci(i, bounds=(None, None)):
        if ses is None or not np.isfinite(ses[i]):
            return None
        # A positive baseline parameter's interval on the log scale (#265);
        # the coefficients are unbounded, so theirs is symmetric.
        return param_intervals.wald_interval(float(params_arr[i]), float(ses[i]), *bounds[:2])

    # Baseline distribution parameters (empty for semi-parametric Cox).
    base_dist = getattr(model, "distribution", None)
    base_names = getattr(base_dist, "parameter_names", None) or [
        f"p{i}" for i in range(k_dist)
    ]
    base_bounds = param_intervals.bounds_of(base_dist)
    def _se(i):
        return float(ses[i]) if ses is not None and np.isfinite(ses[i]) else None

    baseline = [
        {"name": name, "value": float(params_arr[i]), "se": _se(i),
         "ci": _ci(i, tuple(base_bounds.get(name) or (None, None)))}
        for i, name in enumerate(base_names)
    ]

    # Regression coefficients with a 90% CI. The ratio is a hazard ratio (PH,
    # exp(β)), a time ratio (AFT: what the life is multiplied by, exp(-β)) or
    # an odds ratio (PO: what the odds of having failed are multiplied by,
    # exp(-β)), with ``ratio_ci``; additive-hazards coefficients have no
    # natural ratio, so ``ratio``/``ratio_label`` are omitted for AH.
    # ``ratio_label`` in the payload tells the UI which; ``hazard_ratio`` is kept
    # for backward compatibility with saved models.
    effect = entry.get("effect", "hazard")
    ratio_label = _RATIO_LABELS.get(effect)  # None for additive hazards
    feature_names = getattr(model, "feature_names", None) or [
        f"b{i}" for i in range(len(params_arr) - k_dist)
    ]
    coefficients = []
    for j, name in enumerate(feature_names):
        value = float(params_arr[k_dist + j])
        coef = {"name": name, "value": value, "se": _se(k_dist + j), "ci": _ci(k_dist + j)}
        # The Wald test of "no effect" (β = 0), two-sided, from the same
        # standard error the interval uses.
        coef["p"] = wald_p(value, coef["se"])
        if ratio_label is not None:
            coef["ratio"], coef["ratio_ci"] = coefficient_ratio(effect, value, coef["ci"])
            coef["hazard_ratio"] = coef["ratio"]  # backward compat
        coefficients.append(coef)

    x_col = mapping.get("x") or mapping.get("xl")
    x_vals = (
        pd.to_numeric(df[x_col], errors="coerce").dropna().to_numpy()
        if x_col
        else np.array([])
    )
    n = int(x_vals.size)
    if interval:
        # The calculator's grid reaches the latest finite inspection bound.
        upper = pd.to_numeric(df[mapping["xr"]], errors="coerce").to_numpy(dtype=float)
        x_vals = np.concatenate([x_vals[np.isfinite(x_vals)], upper[np.isfinite(upper)]])

    # Build the calculator: derive the raw covariate input fields, a time grid,
    # and the function curves at the default covariate values. Stash the model
    # so the frontend can re-evaluate at other covariate values.
    raw_vars = _raw_covariates(model, covariates)
    fields = _covariate_fields(df, raw_vars)
    if cox_opts.get("strata"):
        # The stratum is a calculator input like a categorical covariate.
        raw_vars = [*raw_vars, cox_opts["strata"]]
        fields = [*fields, regression_diagnostics.strata_field(df, cox_opts["strata"])]
    units = clean_covariate_units(covariate_units, raw_vars)
    if units:
        # Optional units (#265): on each calculator input and on the
        # coefficient of a covariate entered as it is (per unit of it).
        fields = [{**f, "unit": units[f["name"]]} if f["name"] in units else f for f in fields]
        coefficients = [{**c, "covariate_unit": units[c["name"]]} if c["name"] in units else c
                        for c in coefficients]
    hi = float(x_vals.max()) * 1.2 if x_vals.size else 1.0
    grid = np.linspace(0.0, hi, 300)
    default_row = pd.DataFrame({f["name"]: [f["default"]] for f in fields})
    try:
        curves = _eval_functions(model, grid, default_row if fields else None)
    except Exception:
        left_out("fitting.regression._fit_regression#2")
        curves = None
    model_id = _store_model(model, grid, fields)
    # Does the model's assumption hold? (#61) The Cox model the checks ran on
    # is kept for the residual plots.
    diagnostics, diag_model = regression_diagnostics.diagnose(
        model, df, mapping, fit_kwargs, distribution, entry.get("effect", "hazard"), cox_opts)
    _MODEL_STORE[model_id]["diag"] = diag_model
    group_test = None if interval or cox_opts.get("strata") or mapping.get("tl") or mapping.get("tr") \
        else regression_group_test(df, mapping, fields, unit)

    functions = None
    if curves is not None:
        functions = {
            "meta": FUNCTIONS,
            "curves": curves,
            "covariates": fields,
            "model_id": model_id,
        }

    no_max = no_maximum_notice(model, caught, list(feature_names), kind="regression")
    extra = {"no_finite_maximum": no_max} if no_max else {}
    local = local_maximum_note(model, caught, entry["name"], unit)
    if local:
        extra["warnings"] = [local]
    if no_max:
        baseline, coefficients = without_intervals(baseline), without_intervals(coefficients)
    if distribution == "cox_ph" and gof:
        # SurPyval 0.23 gives Cox its maximised *partial* likelihood, with AIC
        # and BIC on it (R's logLik.coxph; #604). Those compare Cox models on
        # the same data only, never a Cox model with a parametric one: say so
        # on every number.
        partial = {"log_likelihood": "Log partial likelihood"}
        gof = [{**g, "label": partial.get(g["id"], f"{g['label']} (partial)"), "partial": True}
               for g in gof]
        extra["gof_note"] = (
            "A Cox model's log-likelihood, AIC and BIC are on its partial likelihood: compare them "
            "only with other Cox models on the same data, never with a parametric model's.")
    # #265: a regression model has no single median / B10 / MTTF — they
    # depend on the covariates. Say so, and give them at the covariate means
    # (the calculator's defaults), clearly labelled.
    extra["metrics_note"] = REGRESSION_METRICS_NOTE
    if not no_max:
        at_means = regression_metrics_at_defaults(model, fields)
        if at_means is not None:
            extra["at_covariate_means"] = at_means
    if units:
        extra["covariate_units"] = units
    if group_test:
        extra["group_test"] = group_test
    bases = base_levels(feature_names, fields)
    if bases:
        extra["base_levels"] = bases
    if late_entry:
        extra["se_note"] = LATE_ENTRY_NOTE
    if cox_opts:
        extra["options"] = {regression_diagnostics.COX_KEY: cox_opts}
    if frailty_family:
        extra["options"] = {**extra.get("options", {}), more_models.FAMILY_KEY: frailty_family}
    return more_models.enrich_regression(distribution, model, {
        **extra,
        "maximum": fit_state.state(model),
        "distribution": entry["name"],
        "distribution_id": distribution,
        "kind": "regression",
        "effect": effect,
        "ratio_label": ratio_label,
        "params": baseline,
        "coefficients": coefficients,
        "n": n,
        **({"interval_censored": True} if interval else {}),
        "gof": gof,
        "functions": functions,
        # How good is this model? Harrell's C, Brier score, AUC (#176).
        "validation": validate_regression(model, df, mapping, raw_vars),
        "diagnostics": diagnostics,
    }, mapping)


LATE_ENTRY_NOTE = ("No standard errors, intervals, p-values or bounds: with late entry (units watched from an "
                   "entry age) SurPyval's covariance for this model isn't right yet, so they would be too narrow. "
                   "The estimates themselves are right.")


def _has_late_entry(df: pd.DataFrame, mapping: dict) -> bool:
    """Whether any row enters late (a finite entry age above 0 in the mapped ``tl`` column)."""
    col = mapping.get("tl")
    if not col or col not in df.columns:
        return False
    tl = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=float)
    return bool((np.isfinite(tl) & (tl > 0)).any())


def wald_p(value: Optional[float], se: Optional[float]) -> Optional[float]:
    """Two-sided p-value of the Wald test that a coefficient is 0."""
    if value is None or se is None or not (np.isfinite(value) and np.isfinite(se)) or se <= 0:
        return None
    return float(math.erfc(abs(value / se) / math.sqrt(2.0)))


def regression_group_test(df: pd.DataFrame, mapping: dict, fields: list, unit: Optional[str]) -> Optional[dict]:
    """Where a regression's only covariate splits the data into groups (a
    text column, or a 0/1 flag), the log-rank test of whether the groups'
    lives differ, with each group's median life from its own Kaplan-Meier
    curve: the answer to "are these groups really different?" that the
    hazard ratio alone doesn't give. Nothing is fitted; None where the test
    doesn't apply (several covariates, a measurement, or data it can't read)."""
    if len(fields) != 1:
        return None
    field = fields[0]
    if not (field.get("type") == "category" or field.get("flag")):
        return None
    from backend.services import compare_groups as cg

    column = field["name"]
    try:
        data = cg.prepare(df, time_column=mapping.get("x"), group_column=column,
                          censor_column=mapping.get("c"), count_column=mapping.get("n"))
        groups = cg._natural_order(data["group"].tolist())
        if not 2 <= len(groups) <= cg.MAX_GROUPS:
            return None
        out = cg.compare_groups(data, unit=unit, group_column=column)
    except Exception:  # noqa: BLE001 - no test rather than a wrong one
        left_out("fitting.regression.regression_group_test")
        return None
    test = out["logrank"]
    if not out.get("comparable", True):
        return None
    p = test["p_value"]
    name = cg._named(column)
    us = f" {unit_in_text(unit)}" if unit and unit.strip() else ""
    p_text = "p < 0.001" if p < 0.001 else f"p = {p:.2g}"
    rows = [{"group": g["group"], "units": g["units"], "failures": g["failures"], "median": g["median"]}
            for g in out["groups"]]
    significant = p < cg.ALPHA
    text = f"Log-rank test {p_text}."
    medians = [f"{name(r['group'])} {fmt_median(r['median'])}{us if r['median'] is not None else ''}" for r in rows]
    text += " Median life, from each group's own data: " + ", ".join(medians) + "."
    return {
        "column": column, "test": test["label"], "statistic": test["statistic"], "dof": test["dof"],
        "p_value": p, "alpha": cg.ALPHA, "significant": significant, "groups": rows, "text": text,
        "method": ("Log-rank test on the data (no model assumed); medians from each group's Kaplan-Meier "
                   "curve. Test level 0.05."),
    }


def fmt_median(v: Optional[float]) -> str:
    """A median life for a sentence; 'not reached' when fewer than half failed."""
    if v is None:
        return "not reached (fewer than half failed)"
    from backend.services.strategy import fmt_num

    return fmt_num(v)


def _raw_covariates(model, covariates: Optional[list]) -> list:
    """Names of the raw covariate columns the model was fit on."""
    spec = getattr(model, "_model_spec", None)
    required = getattr(spec, "required_variables", None)
    if required:
        return list(required)
    return list(covariates or [])


REGRESSION_METRICS_NOTE = (
    "Regression model: life metrics depend on the covariates; use analyse reliability_at with "
    "covariates, or the model's covariate means.")


def clean_covariate_units(units, names=None) -> dict:
    """``{covariate: unit}`` from an optional mapping (#265): units trimmed,
    blanks dropped and, when ``names`` is given, only the model's own
    covariates kept. Not a dict (or empty): {}."""
    from backend.units import clean_label_unit

    if not isinstance(units, dict):
        return {}
    keep = set(names) if names is not None else None
    out = {}
    for name, unit in units.items():
        name, unit = str(name).strip(), clean_label_unit(unit)
        if name and unit and (keep is None or name in keep):
            out[name] = unit
    return out


def _is_step_regression(model) -> bool:
    """A semi-parametric regression (Cox): a step-function baseline."""
    try:
        from surpyval.univariate.regression.semi_parametric_regression_model import (
            SemiParametricRegressionModel,
        )
    except ImportError:  # pragma: no cover - a SurPyval that moved it
        return type(model).__name__ == "SemiParametricRegressionModel" or more_models.is_step_model(model)
    return isinstance(model, SemiParametricRegressionModel) or more_models.is_step_model(model)


def regression_metrics_at_defaults(model, fields: list) -> Optional[dict]:
    """A parametric regression model's median, B10 and MTTF at the covariate
    row the calculator opens on (each numeric covariate at its training-data
    mean, a categorical one at its most common level), labelled with that
    row; None for a model without a quantile function or when they can't be
    computed. A Cox model is left out even where SurPyval gives it a ``qf``:
    its curve is a step function that often stops short of 0, so a B10 would
    be an event time and the mean has no tail to integrate."""
    qf = getattr(model, "qf", None)
    if not callable(qf) or _is_step_regression(model):
        return None
    Z = pd.DataFrame({f["name"]: [f["default"]] for f in fields}) if fields else None
    try:
        with np.errstate(all="ignore"), ignore_warnings():
            q = np.asarray(qf(np.array([0.5, 0.1, 1e-6, 1.0 - 1e-9]), Z), dtype=float).ravel()
            median, b10, lo, hi = (float(v) for v in q[:4])
            mttf = None
            if np.isfinite(lo) and np.isfinite(hi) and 0 < lo < hi:
                # The mean life, ∫ S(t) dt, on a geometric grid to where
                # S ≈ 1e-9 (fine near 0 and over a long tail alike).
                t = np.concatenate([[0.0], np.geomspace(lo, hi, 4000)])
                s = np.asarray(model.sf(t, Z), dtype=float).ravel()
                if s.size == t.size and np.all(np.isfinite(s)):
                    mttf = float(np.trapezoid(s, t)) if hasattr(np, "trapezoid") else float(np.trapz(s, t))
    except Exception:  # noqa: BLE001 - a convenience: absent rather than wrong
        left_out("fitting.regression.regression_metrics_at_defaults")
        return None

    def _ok(v):
        return v if v is not None and np.isfinite(v) and v >= 0 else None

    return {
        "median": _ok(median), "b10": _ok(b10), "mttf": _ok(mttf),
        "covariates": [{"name": f["name"], "value": f["default"],
                        "basis": "mean" if f.get("type") == "number" else "most common level",
                        **({"unit": f["unit"]} if f.get("unit") else {})} for f in fields],
        "label": "At the training data's covariate means (a categorical covariate at its most common level).",
    }


def _covariate_fields(df: pd.DataFrame, raw_vars) -> list:
    """Describe each covariate input for the calculator (type + default)."""
    raw = set(raw_vars)
    fields = []
    for col in df.columns:  # df order for stable presentation
        if col not in raw:
            continue
        series = df[col]
        if pd.api.types.is_numeric_dtype(series):
            nums = pd.to_numeric(series, errors="coerce").dropna()
            mean = nums.mean()
            field = {
                "name": str(col),
                "type": "number",
                "default": round(float(mean), 4) if pd.notna(mean) else 0.0,
            }
            if len(nums):
                # The data's range, so an effect can be read over it, not
                # only per +1; a yes/no (0/1) column is a flag.
                field["min"] = float(nums.min())
                field["max"] = float(nums.max())
                if set(nums.unique().tolist()) <= {0, 1}:
                    field["flag"] = True
            fields.append(field)
        else:
            values = series.dropna().astype(str)
            options = sorted(values.unique().tolist())
            mode = values.mode()
            default = str(mode.iloc[0]) if len(mode) else (options[0] if options else "")
            fields.append(
                {
                    "name": str(col),
                    "type": "category",
                    "options": options,
                    "default": default,
                }
            )
    return fields
