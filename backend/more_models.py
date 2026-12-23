"""More non-repairable models (#179, #72, #63), in the registries' own shape.

* Bounded distributions (Beta, Beta4, Uniform): fitted like any plain
  distribution, but kept out of Best fit and the mixtures — a support that
  stops at a bound can't fit most unbounded life data, and would silently
  drop out of the ranking.
* Discretized distributions (``surpyval.Discretize``): a continuous
  distribution on the counts 1, 2, 3, … — cycles or demands to failure.
* Semi-parametric regressions: Lin and Ying's additive hazards, the
  semi-parametric proportional odds model and Buckley-James AFT — the
  additive, odds and time-scale analogues of Cox.
* Shared frailty: a proportional-hazards model with a random multiplier on
  the hazard shared by every unit of a group (a site, a batch), with the
  group column chosen as "Group by".
* Royston-Parmar: a flexible parametric (spline) model, univariate.

Every number comes from SurPyval; this module only registers the models
and shapes what they report. The registries carry no imports from
:mod:`backend.fitting` (which merges them into its own), so the functions
that need fitting's helpers import it when called.
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np
import pandas as pd
from surpyval import (
    AdditiveHazards,
    Beta,
    Beta4,
    BuckleyJames,
    CoxFrailty,
    Discretize,
    Exponential,
    ExponentialFrailty,
    Frailty,
    Gamma,
    GammaFrailty,
    LogLogistic,
    LogNormal,
    LogNormalFrailty,
    MixtureCure,
    ProportionalOdds,
    RoystonParmar,
    Uniform,
    Weibull,
    WeibullFrailty,
)
from backend.warn_capture import collect_warnings, ignore_warnings
from backend.numbers import finite_or_none as _f
from backend.optional import left_out

# ``more``: listed under "More models" in the picker, out of the way of the
# everyday ones. ``bounded``: a support with a finite end, so not a Best-fit
# or mixture candidate.
BOUNDED = {
    "beta": {"name": "Beta (0 to 1)", "dist": Beta, "offsetable": False, "bounded": True, "more": True},
    "beta4": {"name": "Beta (four-parameter)", "dist": Beta4, "offsetable": False, "bounded": True,
              "more": True},
    "uniform": {"name": "Uniform", "dist": Uniform, "offsetable": False, "bounded": True, "more": True},
}

# Discretize(Weibull) is the discrete Weibull already listed, and
# Discretize(Exponential) the geometric, so neither is repeated.
DISCRETIZED = {
    "discretized_lognormal": {"name": "Discretised lognormal", "dist": Discretize(LogNormal), "more": True},
    "discretized_gamma": {"name": "Discretised gamma", "dist": Discretize(Gamma), "more": True},
    "discretized_loglogistic": {"name": "Discretised log-logistic", "dist": Discretize(LogLogistic),
                                "more": True},
}

# ``semi``: a step-function baseline estimated from the data, as Cox's.
SEMI_PARAMETRIC = {
    "additive_hazards": {"name": "Additive hazards (Lin-Ying)", "fitter": AdditiveHazards,
                         "effect": "additive", "semi": True, "more": True},
    "proportional_odds": {"name": "Proportional odds (semi-parametric)", "fitter": ProportionalOdds,
                          "effect": "odds", "semi": True, "more": True},
    "buckley_james": {"name": "Buckley-James AFT", "fitter": BuckleyJames, "effect": "aft",
                      "semi": True, "more": True},
}

# Shared (gamma) frailty on a proportional-hazards model. ``group`` is the
# column the frailty is shared over, mapped as ``mapping["group"]``.
FRAILTY = {
    "weibull_frailty": {"name": "Weibull PH, shared frailty", "fitter": WeibullFrailty,
                        "effect": "hazard", "frailty": True, "baseline": "Weibull", "more": True},
    "exponential_frailty": {"name": "Exponential PH, shared frailty", "fitter": ExponentialFrailty,
                            "effect": "hazard", "frailty": True, "baseline": "Exponential", "more": True},
    "lognormal_frailty": {"name": "Lognormal PH, shared frailty", "fitter": LogNormalFrailty,
                          "effect": "hazard", "frailty": True, "baseline": "LogNormal", "more": True},
    "gamma_frailty": {"name": "Gamma PH, shared frailty", "fitter": GammaFrailty,
                      "effect": "hazard", "frailty": True, "baseline": "Gamma", "more": True},
    "cox_frailty": {"name": "Cox PH, shared frailty", "fitter": CoxFrailty, "effect": "hazard",
                    "frailty": True, "semi": True, "more": True},
}

# Cure regression (a mixture-cure model, a limited failure population with
# covariates): a share of the units never fails, and covariates act both on
# the chance of ever failing (``lfp_p``, logit link: exp(coefficient) is an
# odds ratio of ever failing) and on the life of the units that can fail
# (the latency's life parameter: exp(±coefficient) is a time ratio).
# ``life_param``: the latency parameter the covariates act on; ``rate``: it is
# a rate (a larger value, a shorter life), so the time ratio is its inverse.
CURE = {
    "weibull_cure": {"name": "Weibull cure regression", "fitter": MixtureCure(Weibull), "effect": "aft",
                     "cure": True, "more": True, "life_param": "alpha", "rate": False},
    "lognormal_cure": {"name": "Lognormal cure regression", "fitter": MixtureCure(LogNormal), "effect": "aft",
                       "cure": True, "more": True, "life_param": "mu", "rate": False},
    "loglogistic_cure": {"name": "LogLogistic cure regression", "fitter": MixtureCure(LogLogistic),
                         "effect": "aft", "cure": True, "more": True, "life_param": "alpha", "rate": False},
    "exponential_cure": {"name": "Exponential cure regression", "fitter": MixtureCure(Exponential),
                         "effect": "aft", "cure": True, "more": True, "life_param": "failure_rate", "rate": True},
    "gamma_cure": {"name": "Gamma cure regression", "fitter": MixtureCure(Gamma), "effect": "aft",
                   "cure": True, "more": True, "life_param": "beta", "rate": True},
}
#: The incidence part's parameter: the chance a unit can ever fail.
CURE_INCIDENCE = "lfp_p"

REGRESSION = {**SEMI_PARAMETRIC, **FRAILTY, **CURE}

# The distribution of the shared frailty itself. Gamma (mean 1, variance θ) is
# the default; log-normal (the log of the frailty is normal with variance θ,
# median 1) has heavier tails, so a few very frail groups weigh less. A Cox
# frailty has the gamma only.
FRAILTY_FAMILIES = {"gamma": "gamma", "lognormal": "log-normal"}
FAMILY_KEY = "frailty_family"


def clean_family(distribution: str, family) -> Optional[str]:
    """The frailty family asked for: None when not given or the default
    (gamma), refused where it doesn't apply. Raises
    :class:`backend.fitting.FitError`."""
    from backend.fitting import FitError

    if family in (None, ""):
        return None
    family = str(family).strip().lower().replace("-", "").replace("_", "")
    if family not in FRAILTY_FAMILIES:
        raise FitError("frailty_family must be 'gamma' or 'lognormal'.")
    entry = REGRESSION.get(distribution) or {}
    if not entry.get("frailty"):
        raise FitError("frailty_family applies to the shared-frailty models only (e.g. weibull_frailty).")
    if distribution == "cox_frailty" and family != "gamma":
        raise FitError("Cox PH with shared frailty takes the gamma frailty only. Choose a parametric "
                       "frailty model (e.g. weibull_frailty) for a log-normal frailty.")
    return None if family == "gamma" else family


def frailty_fitter(distribution: str, family: Optional[str]):
    """The fitter of a shared-frailty model with the frailty family chosen
    (the registered one, the gamma, when ``family`` is None)."""
    entry = REGRESSION[distribution]
    if not family:
        return entry["fitter"]
    import surpyval

    return Frailty(getattr(surpyval, entry["baseline"]), family=family)

# Univariate models fitted by their own fitter rather than a distribution's
# ``from_params``; their results are kind "flexible".
FLEXIBLE = {
    "royston_parmar": {"name": "Royston-Parmar (flexible spline)", "fitter": RoystonParmar, "more": True},
}
FLEXIBLE_KIND = "flexible"

GROUP_KEY = "group"

# Step-function regressions: a Cox-like baseline estimated from the data.
_STEP_MODELS = {"AdditiveHazardsModel", "ProportionalOddsModel", "BuckleyJamesModel", "CoxFrailtyModel"}

# What each of these models has no likelihood for, in words (no AIC either).
NO_LIKELIHOOD_NOTE = {
    "additive_hazards": ("Lin and Ying's estimator solves estimating equations rather than maximising a "
                         "likelihood, so there is no log-likelihood, AIC or BIC. Judge it by how well it ranks "
                         "the units (Validation)."),
    "buckley_james": ("Buckley-James iterates least squares on the log times with the error distribution "
                      "left unspecified, so there is no log-likelihood, AIC or BIC. Judge it by how well it "
                      "ranks the units (Validation)."),
}


def is_step_model(model) -> bool:
    """A regression whose baseline is a step function estimated from the data."""
    return type(model).__name__ in _STEP_MODELS


def check_group(distribution: str, mapping: dict, covariates: Optional[list] = None) -> dict:
    """The column mapping with ``group`` checked: required for a frailty
    model, refused for any other (where it would be silently ignored, or
    read as a data column). Raises :class:`backend.fitting.FitError`."""
    from backend.fitting import FitError

    mapping = dict(mapping or {})
    group = mapping.get(GROUP_KEY)
    entry = REGRESSION.get(distribution) or {}
    if entry.get("frailty"):
        if not group:
            raise FitError(f"{entry['name']} needs a Group by column — the site, batch or unit each row "
                           "belongs to, whose shared frailty it estimates.")
        if group in (covariates or []):
            raise FitError(f"'{group}' is the Group by column, so it can't be a covariate too.")
        if group in [v for k, v in mapping.items() if k != GROUP_KEY and v]:
            raise FitError(f"'{group}' is already mapped to another field; Group by needs its own column.")
    elif group:
        raise FitError("Group by applies to the shared-frailty models only — choose one (e.g. "
                       "weibull_frailty), or drop the group column.")
    return mapping


def regression_fit_kwargs(distribution: str, mapping: dict, fit_kwargs: dict) -> dict:
    """``fit_from_df`` keyword arguments for one of these regressions: the
    group column for a frailty model, and the data forms SurPyval doesn't
    take refused in words first. ``fit_kwargs`` is the generic set built by
    ``_fit_regression``."""
    from backend.fitting import FitError

    entry = REGRESSION.get(distribution)
    if entry is None or entry.get("cure"):
        # A cure regression takes every data form a parametric regression takes.
        return fit_kwargs
    name = entry["name"]
    if "xl_col" in fit_kwargs:
        raise FitError(f"{name} can't fit interval-censored (inspection) data. Choose a parametric "
                       "regression model (e.g. Weibull PH), which takes the intervals as they are.")
    allowed_trunc = {"tl_col"} if distribution == "proportional_odds" else set()
    trunc = [k for k in ("tl_col", "tr_col") if k in fit_kwargs and k not in allowed_trunc]
    if trunc:
        raise FitError(f"{name} doesn't take truncated (delayed-entry) data. Choose a parametric regression "
                       "model (e.g. Weibull PH) for truncated data.")
    out = dict(fit_kwargs)
    if entry.get("frailty"):
        out["group_col"] = mapping[GROUP_KEY]
    return out


def _attribute_values(model, name: str, k: int) -> list:
    """``model.<name>`` (a method on some models, an array on others) as
    ``k`` floats or Nones."""
    v = getattr(model, name, None)
    try:
        arr = np.asarray(v() if callable(v) else v, dtype=float).ravel()
    except Exception:  # noqa: BLE001 - not available
        left_out("more_models._attribute_values")
        return [None] * k
    return [_f(a) for a in arr] if arr.size == k else [None] * k


def _rows_from_attributes(model, ratio: bool = False) -> list[dict]:
    """The coefficient table from what the model already holds, where its
    ``summary()`` gives no table (SurPyval 0.23's additive-hazards,
    Buckley-James and Royston-Parmar models): each parameter's estimate,
    SurPyval's standard error and p-value where it has them, and the 90%
    Wald interval from that standard error, as every regression's
    coefficients get (``fitting._fit_regression``). ``ratio``: the model's
    coefficients have a ratio (exp(estimate)), as a Buckley-James AFT's do;
    an additive hazard's and a spline's don't."""
    from backend.param_intervals import wald_interval

    names = list(getattr(model, "parameter_names", None) or [])
    params = np.asarray(getattr(model, "params", []), dtype=float).ravel()
    if not names or len(names) != params.size:
        return []
    k = len(names)
    ses = _attribute_values(model, "standard_errors", k)
    ps = _attribute_values(model, "p_values", k)
    part = "parameters" if getattr(model, "knots", None) is not None else "coefficients"
    rows = []
    for name, value, se, p in zip(names, params, ses, ps):
        value = _f(value)
        ci = wald_interval(value, se) if value is not None and se is not None else None
        exp_value = _f(math.exp(value)) if ratio and value is not None and abs(value) < 700 else None
        rows.append({"part": part, "name": str(name), "value": value, "exp_value": exp_value, "se": se,
                     "ci": [_f(ci[0]), _f(ci[1])] if ci else None, "p": p})
    return rows


def summary_rows(model, ratio: bool = False) -> list[dict]:
    """``model.summary()`` as plain rows: the part (baseline, coefficients,
    frailty), the name, the estimate, exp(estimate), its standard error, the
    90% interval and the Wald p-value, None where SurPyval gives none. A
    model whose ``summary()`` is no table (or that has none) gets its rows
    from its own attributes (:func:`_rows_from_attributes`, with exp(estimate)
    when ``ratio``)."""
    try:
        with ignore_warnings():
            try:
                table = model.summary(alpha_ci=0.10)  # 90% two-sided (backend.levels)
            except TypeError:  # a summary that takes no level (its columns then say 95%)
                table = model.summary()
    except Exception:  # noqa: BLE001 - no table: read the attributes
        left_out("more_models.summary_rows")
        table = None
    if not isinstance(table, pd.DataFrame):
        return _rows_from_attributes(model, ratio)
    if table.empty:
        return []
    table = table.reset_index()
    lo_col = next((c for c in table.columns if str(c).startswith("coef lower")), None)
    hi_col = next((c for c in table.columns if str(c).startswith("coef upper")), None)
    rows = []
    for rec in table.to_dict("records"):
        rows.append({
            "part": str(rec.get("part") or ("coefficients" if "covariate" in rec else "parameters")),
            "name": str(rec.get("name", rec.get("covariate", ""))),
            "value": _f(rec.get("coef")),
            "exp_value": _f(rec.get("exp(coef)")),
            "se": _f(rec.get("se(coef)")),
            "ci": [_f(rec.get(lo_col)), _f(rec.get(hi_col))]
            if lo_col and _f(rec.get(lo_col)) is not None else None,
            "p": _f(rec.get("p")),
        })
    return rows


def _frailty_block(model, mapping: dict) -> dict:
    """The shared frailty in plain terms: its variance θ with a 90% interval
    (profile likelihood for a parametric baseline, which stays finite where
    there is no frailty in the data; Wald for Cox), Kendall's τ between two
    units of a group, and each group's estimated frailty."""
    theta = _f(getattr(model, "theta", None))
    method = "lr" if type(model).__name__ == "FrailtyModel" else "wald"
    ci = None
    try:
        with ignore_warnings():
            # Wald is the default, and the only interval a Cox frailty's
            # param_cb gives in SurPyval 0.23 (it takes no ``method``).
            kw = {"method": "lr"} if method == "lr" else {}
            cb = np.asarray(model.param_cb("theta", alpha_ci=0.10, **kw), dtype=float).ravel()
        if cb.size == 2:
            ci = [_f(cb[0]), _f(cb[1])]
    except Exception:  # noqa: BLE001 - no interval rather than a wrong one
        left_out("more_models._frailty_block")
        ci = None
    tau = _f(getattr(model, "kendall_tau", None))
    frailties = getattr(model, "frailties", None) or {}
    groups = sorted(({"label": str(k), "frailty": _f(v)} for k, v in dict(frailties).items()),
                    key=lambda g: -(g["frailty"] or 0.0))
    return {
        "group_column": mapping.get(GROUP_KEY),
        "family": getattr(model, "family", "gamma"),
        "theta": theta,
        "theta_ci": ci,
        "theta_ci_level": 0.90,
        "theta_ci_method": "profile likelihood" if method == "lr" else "Wald",
        "kendall_tau": tau,
        "n_groups": int(getattr(model, "n_groups", len(groups)) or len(groups)),
        "groups": groups,
        # Plain words: is there a site effect at all?
        "reading": frailty_reading(theta, ci),
    }


def frailty_reading(theta: Optional[float], ci) -> str:
    """One sentence on whether the groups differ."""
    if theta is None:
        return "The spread between groups couldn't be estimated."
    if ci and ci[0] is not None and ci[0] <= 1e-3:
        return ("The groups may not differ at all: the spread between them (θ) could be zero at 90% "
                "confidence.")
    return ("The groups differ: some fail consistently sooner than others, beyond what the covariates "
            "explain (θ is above zero at 90% confidence).")


CURE_PARTS = {"incidence": "Chance of ever failing", "life": "Life of the units that can fail",
              "shape": "Shape"}


def cure_coefficients(distribution: str, model) -> list[dict]:
    """A cure regression's coefficients, one per covariate per part: the chance of ever
    failing (its ratio an odds ratio of ever failing, exp(coefficient)) and the life of
    the units that can fail (a time ratio, what that life is multiplied by). SurPyval's
    ``feature_names`` lists each covariate once, so the rows come from its
    ``parameter_names`` (``alpha_z``, ``lfp_p_z``), split at the parameter's name. Each
    row's interval is the 90% Wald interval from SurPyval's standard error; its p-value
    the two-sided Wald test of no effect."""
    from backend.fitting import wald_p
    from backend.param_intervals import wald_interval

    entry = CURE[distribution]
    names = list(getattr(model, "parameter_names", None) or [])
    params = np.asarray(getattr(model, "params", []), dtype=float).ravel()
    k_dist = int(getattr(model, "k_dist", 0) or 0)
    if len(names) != params.size:
        return []
    try:
        ses = np.asarray(model.standard_errors(), dtype=float).ravel()
        if ses.size != params.size:
            ses = None
    except Exception:  # noqa: BLE001 - no intervals rather than wrong ones
        left_out("more_models.cure_coefficients")
        ses = None
    signs = getattr(model, "coefficient_signs", None) or {}
    if callable(signs):
        signs = signs()
    dist_names = sorted(names[:k_dist], key=len, reverse=True)
    rows = []
    for i in range(k_dist, len(names)):
        param = next((p for p in dist_names if names[i].startswith(p + "_")), None)
        if param is None:
            continue
        covariate = names[i][len(param) + 1:]
        value = _f(params[i])
        se = _f(ses[i]) if ses is not None else None
        ci = wald_interval(value, se) if value is not None and se is not None else None
        ci = [_f(ci[0]), _f(ci[1])] if ci else None
        if param == CURE_INCIDENCE:
            part, ratio_label, k = "incidence", "odds ratio of ever failing", 1.0
        elif param == entry["life_param"]:
            # The sign SurPyval writes the covariate with, and a rate's inverse: life × exp(k β).
            part, ratio_label = "life", "time ratio"
            k = float(signs.get(param, 1.0)) * (-1.0 if entry["rate"] else 1.0)
        else:
            part, ratio_label, k = "shape", None, None
        row = {"name": covariate, "param": param, "part": part, "label": f"{covariate} · {CURE_PARTS[part].lower()}",
               "value": value, "se": se, "ci": ci, "p": wald_p(value, se)}
        if k is not None and value is not None and abs(value) < 700:
            row["ratio"] = _f(math.exp(k * value))
            row["ratio_ci"] = sorted([_f(math.exp(k * ci[0])), _f(math.exp(k * ci[1]))]) if ci else None
            row["ratio_label"] = ratio_label
        rows.append(row)
    return rows


def _susceptible_interval(model, Z, level: float = 0.90) -> Optional[list]:
    """A two-sided interval on the share that can ever fail at ``Z`` (SurPyval's
    ``susceptible_probability``): the delta method on its logit, with SurPyval's covariance of
    the parameters and the gradient by central differences (so it holds whatever the incidence
    link or the covariates' coding), mapped back through the inverse logit so it stays in (0, 1).
    None when the covariance or a finite gradient isn't available."""
    from scipy.stats import norm

    cov = getattr(model, "covariance", None)
    try:
        C = np.asarray(cov() if callable(cov) else cov, dtype=float)
        theta = np.array(model.params, dtype=float)
    except Exception:  # noqa: BLE001 - no interval rather than a wrong one
        left_out("more_models._susceptible_interval")
        return None
    if C.shape != (theta.size, theta.size) or not np.all(np.isfinite(C)):
        return None

    def logit_pi(params) -> float:
        model.params = params
        with ignore_warnings():
            p = float(np.asarray(model.susceptible_probability(Z), dtype=float).ravel()[0])
        return math.log(p / (1.0 - p)) if 0.0 < p < 1.0 else float("nan")

    try:
        centre = logit_pi(theta.copy())
        grad = np.zeros(theta.size)
        for i in range(theta.size):
            h = 1e-5 * max(1.0, abs(theta[i]))
            up, down = theta.copy(), theta.copy()
            up[i] += h
            down[i] -= h
            grad[i] = (logit_pi(up) - logit_pi(down)) / (2.0 * h)
    except Exception:  # noqa: BLE001
        left_out("more_models._susceptible_interval#2")
        return None
    finally:
        model.params = theta
    var = float(grad @ C @ grad)
    if not (math.isfinite(centre) and np.all(np.isfinite(grad)) and math.isfinite(var) and var >= 0.0):
        return None
    half = float(norm.ppf(0.5 + level / 2.0)) * math.sqrt(var)
    expit = lambda v: 1.0 / (1.0 + math.exp(-v))  # noqa: E731
    return [_f(expit(centre - half)), _f(expit(centre + half))]


def cure_block(model, fields: list) -> Optional[dict]:
    """The share that never fails with every covariate at the calculator's defaults (each
    number at its mean, a category at its most common level): SurPyval's
    ``cure_probability``; and the share that can ever fail (its complement) with a 90%
    two-sided interval (:func:`_susceptible_interval`)."""
    susceptible_ci = None
    try:
        Z = pd.DataFrame({f["name"]: [f["default"]] for f in fields}) if fields else None
        with ignore_warnings():
            cured = _f(np.asarray(model.cure_probability(Z), dtype=float).ravel()[0]) if Z is not None else None
        if cured is not None:
            susceptible_ci = _susceptible_interval(model, Z)
    except Exception:  # noqa: BLE001
        left_out("more_models.cure_block")
        cured = None
    return {"incidence_link": getattr(model, "incidence_link", "logit"),
            "cured_at_defaults": cured,
            "susceptible_at_defaults": None if cured is None else _f(1.0 - cured),
            "susceptible_ci": susceptible_ci,
            "susceptible_ci_level": 0.90 if susceptible_ci else None,
            "covariates": [{"name": f["name"], "value": f["default"]} for f in fields or []]}


def enrich_regression(distribution: str, model, result: dict, mapping: dict) -> dict:
    """What these regressions report beyond the generic fields: the full
    coefficient table, bootstrap intervals for Buckley-James (which has no
    standard errors), the frailty block, a note where there's no likelihood,
    and the calculator's function list cut to the functions the model has."""
    entry = REGRESSION.get(distribution)
    if entry is None:
        return result
    out = dict(result)
    rows = summary_rows(model, ratio=entry.get("effect") in ("aft", "hazard", "odds"))
    if rows:
        out["coef_table"] = rows
    p_by_name = {r["name"]: r["p"] for r in rows if r["part"] in ("coefficients", "parameters")}
    coefficients = [dict(c, p=p_by_name.get(c["name"])) if p_by_name.get(c["name"]) is not None else c
                    for c in out.get("coefficients") or []]
    if distribution == "buckley_james" and coefficients and not out.get("no_finite_maximum"):
        try:
            with ignore_warnings():
                boot = np.asarray(model.param_cb(alpha_ci=0.10, n_boot=200, random_state=0), dtype=float)
            if boot.shape == (len(coefficients), 2):
                coefficients = [dict(c, ci=[_f(lo), _f(hi)]) for c, (lo, hi) in zip(coefficients, boot)]
                out["ci_method"] = "bootstrap (200 resamples)"
        except Exception:  # noqa: BLE001 - no interval rather than a wrong one
            left_out("more_models.enrich_regression")
            pass
    out["coefficients"] = coefficients
    if entry.get("frailty"):
        out["frailty"] = _frailty_block(model, mapping)
        # The baseline by its distribution's own parameter names, with
        # SurPyval's interval that stays in the parameter's support (the
        # generic path reads the names off ``model.distribution``, which a
        # frailty model calls ``dist``).
        baseline = [r for r in rows if r["part"] == "baseline"]
        if baseline and len(baseline) == len(out.get("params") or []) and not out.get("no_finite_maximum"):
            out["params"] = [{"name": r["name"], "value": r["value"], "ci": r["ci"]} for r in baseline]
    if entry.get("semi"):
        out["semi_parametric"] = True
    if entry.get("cure"):
        cure_rows = cure_coefficients(distribution, model)
        if cure_rows:
            out["coefficients"] = cure_rows
        out["cure"] = cure_block(model, ((out.get("functions") or {}).get("covariates")) or [])
        # Two kinds of ratio, one per part: each coefficient carries its own label.
        out["ratio_label"] = None
        out["ratio_labels"] = {"incidence": "odds ratio of ever failing", "life": "time ratio"}
    note = NO_LIKELIHOOD_NOTE.get(distribution)
    if note and not out.get("gof"):
        out["gof_note"] = note
    functions = out.get("functions")
    if functions and functions.get("curves"):
        curves = functions["curves"]
        functions = dict(functions)
        functions["meta"] = [m for m in functions.get("meta") or [] if curves.get(m["id"]) is not None]
        out["functions"] = functions
    return out


# ---------------------------------------------------------------------------
# Royston-Parmar (flexible parametric, univariate)
# ---------------------------------------------------------------------------

def _km_estimate(kwargs: dict) -> Optional[dict]:
    """The data's own survival curve (Kaplan-Meier, or Turnbull for
    interval / left-censored or truncated data), for the fit to be read
    against."""
    from surpyval import KaplanMeier, Turnbull

    c = np.asarray(kwargs.get("c", []), dtype=float)
    hard = "xl" in kwargs or "tl" in kwargs or "tr" in kwargs or bool(np.any((c == -1) | (c == 2)))
    try:
        with ignore_warnings():
            # Turnbull's NPMLE (the product-limit over its sets), not SurPyval's default Fleming-Harrington.
            est = Turnbull.fit(**kwargs, turnbull_estimator="Kaplan-Meier") if hard else KaplanMeier.fit(**kwargs)
        xs = np.asarray(est.x, dtype=float)
        R = np.asarray(est.R, dtype=float)
        keep = np.isfinite(xs) & np.isfinite(R)
        return {"x": xs[keep].tolist(), "R": R[keep].tolist(), "cb_lower": [], "cb_upper": [],
                "label": "Turnbull" if hard else "Kaplan-Meier"}
    except Exception:  # noqa: BLE001 - the overlay is a convenience
        left_out("more_models._km_estimate")
        return None


RP_PARAM_LABELS = "Spline coefficient"


def fit_flexible(distribution: str, df: pd.DataFrame, mapping: dict) -> dict:
    """Fit a Royston-Parmar model (three spline terms on the log cumulative
    hazard, proportional-hazards scale) and build its payload: parameters
    with their intervals, the fitted curves beside the data's own
    Kaplan-Meier curve, the goodness of fit (comparable with the plain
    distributions' AIC on the same data), and B-lives with bounds."""
    from backend import fitting, life_bounds
    from backend.method_labels import note_fit

    entry = FLEXIBLE[distribution]
    try:
        kwargs = fitting.build_fit_inputs(df, mapping)
        fitting.check_fittable(kwargs, entry["name"], fitting.uses_codes(df, mapping))
        with collect_warnings() as caught:
            model = note_fit(entry["fitter"].fit(**kwargs))
        fitting.reissue_deprecations(caught)
        curves = fitting._function_curves(model)
        gof = fitting._goodness_of_fit(model)
    except fitting.FitError:
        raise
    except Exception as exc:
        raise fitting.FitError(str(exc) or type(exc).__name__) from exc

    names = list(getattr(model, "parameter_names", None) or [f"gamma_{i}" for i in range(len(model.params))])
    params = fitting._params_with_uncertainty(model, names)
    unverified = getattr(model, "maximum", "verified") != "verified"
    cache_id = fitting._store_model(model, np.asarray(curves["x"], dtype=float), [])
    result = {
        "distribution": entry["name"],
        "distribution_id": distribution,
        "kind": FLEXIBLE_KIND,
        "params": params,
        "n": int(getattr(model, "n", 0) or len(df)),
        "plot": None,
        "estimate": _km_estimate(kwargs),
        "functions": {"meta": fitting.FUNCTIONS, "curves": curves, "model_id": cache_id},
        "gof": gof,
        "spline": {"knots": [float(k) for k in np.asarray(getattr(model, "knots", []), dtype=float)],
                   "scale": getattr(model, "scale", "hazard"),
                   "n_terms": max(len(params) - 1, 0)},
        "maximum": getattr(model, "maximum", None),
        "fit_ok": not unverified,
    }
    rows = summary_rows(model)
    if rows:
        result["coef_table"] = rows
    if unverified:
        result["fit_warning"] = ("The maximum-likelihood search did not reach a verified maximum; check the "
                                 "curve against the data before relying on it.")
    life = life_bounds.life_for(model)
    if life:
        result["life"] = life
    return result


def picker_flags(entry: dict) -> dict:
    """The model list's flags for one registry entry (``/api/distributions``):
    ``more`` (tucked under "More models"), ``bounded``, ``frailty`` (asks for
    a Group by column) and ``semi`` (a step-function baseline)."""
    return {k: True for k in ("more", "bounded", "frailty", "semi") if entry.get(k)}


def flexible_listing() -> list[dict]:
    """``/api/distributions`` entries for the univariate flexible models."""
    return [{"id": key, "name": entry["name"], "covariates": False, "flexible": True, "params": [],
             **picker_flags(entry)} for key, entry in FLEXIBLE.items()]
