"""Download as Python for a saved life model (the ``models`` collection).

One script per model: it holds the data the model was fitted to (after the
app's own preparation), makes the same SurPyval call the app made, and prints
the numbers the model page shows, at the app's levels: B-lives and the mean
life with a 90% one-sided lower bound, parameters with a 90% two-sided
interval.

Covered here: fitted distributions (with an offset, a limited failure
population, zero-inflation, fixed parameters or another fit method; Best fit
saves its winner), mixtures, discrete distributions, non-parametric estimates,
models saved from parameters, per-demand (Binomial) models and Bayesian
updates. Regression and time-varying covariate models are built by
:mod:`backend.services.regression_export`.
"""

from __future__ import annotations

from typing import NamedTuple, Optional

import numpy as np
import pandas as pd

from backend import fitting, param_intervals
from backend.schema import Model
from backend.services import python_export as px
from backend.units import unit_in_text

#: Fit options that change the data before the fit, not the fit itself.
_PREP_KEYS = (fitting.CENSOR_INVERT_KEY, fitting.CENSOR_MAP_KEY, fitting.STRICT_INTERVALS_KEY)


class ExportError(fitting.FitError):
    """A model this download can't reproduce, said in words."""


def _surpyval_name(obj) -> Optional[str]:
    import surpyval

    for attr in sorted(dir(surpyval)):
        if getattr(surpyval, attr, None) is obj:
            return attr
    return None


def _unit_words(model: Model) -> str:
    unit = (model.results or {}).get("unit") or (model.spec or {}).get("unit") or ""
    return unit_in_text(unit) or ""


def model_unit(model: Model) -> Optional[str]:
    """The saved model's unit as SurPyval keeps it (``model.unit``): from its
    saved ``to_dict`` where it has one, else (a model saved before the unit
    went into SurPyval) the saved unit in the app's spelling; None when blank."""
    saved = ((model.serialized or {}).get("model") or {}).get("unit")
    if isinstance(saved, str) and saved.strip():
        return saved.strip()
    return fitting.surpyval_unit((model.results or {}).get("unit") or (model.spec or {}).get("unit"))


def unit_arg(model: Model) -> str:
    """``, unit='Hours'`` for the script's fit or ``from_params`` call (nothing
    without a unit), so the script's model carries the page's unit."""
    unit = model_unit(model)
    return f", unit={unit!r}" if unit else ""


def prepare(df: pd.DataFrame, spec: dict, unit: Optional[str]) -> tuple[pd.DataFrame, dict, dict, list[str]]:
    """The data and mapping as ``fitting.fit`` hands them to the fitter:
    the unit column converted, a status column of words read, a 1 = failed
    column turned round. Returns ``(df, mapping, remaining options, notes)``;
    each note says in words what was done, for the script's comments."""
    from backend import competing_risks, unit_column

    mapping = competing_risks.plain_mapping(spec.get("mapping") or {})
    options = dict(spec.get("options") or {})
    notes: list[str] = []
    u_col = options.pop(unit_column.UNIT_COLUMN_KEY, None)
    if u_col:
        try:
            df, _ = unit_column.convert(df, mapping, str(u_col), unit)
        except ValueError as exc:
            raise ExportError(str(exc)) from exc
        notes.append(f"Each row's time was converted to {unit_in_text(unit) or unit} using the "
                     f"'{u_col}' column, as the app did.")
    c_invert = bool(options.pop(fitting.CENSOR_INVERT_KEY, False)) and bool(mapping.get("c"))
    c_map = options.pop(fitting.CENSOR_MAP_KEY, None) if mapping.get("c") else None
    options.pop(fitting.CENSOR_MAP_KEY, None)
    options.pop(fitting.STRICT_INTERVALS_KEY, None)
    if c_map:
        df = fitting.map_censor_column(df, mapping["c"], c_map)
        notes.append(f"The words in '{mapping['c']}' were read as censor flags ({c_map}).")
    elif c_invert:
        df = fitting.invert_censor_column(df, mapping["c"])
        notes.append(f"'{mapping['c']}' used 1 = failed; it was turned round to 0 = failed, 1 = still running.")
    return df, mapping, options, notes


def _inputs_frame(kwargs: dict) -> pd.DataFrame:
    """SurPyval's ``x/c/n/xl/xr/tl/tr`` arrays as one table, one column each."""
    cols = {k: np.asarray(kwargs[k], dtype=float).ravel() for k in ("x", "xl", "xr", "c", "n", "tl", "tr")
            if kwargs.get(k) is not None}
    return pd.DataFrame(cols)


_DATA_WORDS = [
    "The data, one row per unit (or group of identical units):",
    "  x      the time it failed, or was last seen running",
    "  xl/xr  inspection data: seen working at xl, found failed by xr",
    "  c      0 = failed, 1 = still running, -1 = failed before x, 2 = failed between xl and xr",
    "  n      how many units the row stands for",
    "  tl/tr  delayed entry: the unit was only watched from tl (and up to tr)",
]

_READ_DATA = [
    "data = pd.read_csv(io.StringIO(DATA))",
    "fit_inputs = {column: data[column].to_numpy(dtype=float) for column in data.columns}",
]

# The interval the app shows beside a parameter (backend/param_intervals.py):
# 90% two-sided, kept inside the parameter's allowed range.
_WALD = '''
Z = 1.6448536269514722  # the 90% two-sided normal quantile


def interval(value, se, lower=None, upper=None):
    """A 90% two-sided interval for a parameter from its standard error.

    A parameter that must stay above a limit (a scale or shape above 0) gets its
    interval on the log scale, so it never crosses the limit; one between two
    limits (a proportion) on the logit scale; any other is value +/- Z * se."""
    if se is None or not np.isfinite(se) or se < 0 or not np.isfinite(value):
        return None, None
    lower = lower if lower is not None and np.isfinite(lower) else None
    upper = upper if upper is not None and np.isfinite(upper) else None
    if lower is None and upper is None:
        return value - Z * se, value + Z * se
    if lower is not None and upper is not None:
        width = upper - lower
        if width <= 0 or not (lower < value < upper):
            return None, None
        u = (value - lower) / width
        k = Z * se / (width * u * (1 - u))
        logit = np.log(u / (1 - u))
        return lower + width / (1 + np.exp(-(logit - k))), lower + width / (1 + np.exp(-(logit + k)))
    if lower is not None:
        d = value - lower
        if d <= 0:
            return None, None
        return lower + d * np.exp(-Z * se / d), lower + d * np.exp(Z * se / d)
    d = upper - value
    if d <= 0:
        return None, None
    return upper - d * np.exp(Z * se / d), upper - d * np.exp(-Z * se / d)


def fill_covariance(model):
    """When SurPyval's own covariance comes out missing or not finite (a fit by
    a large scale, say), a maximum-likelihood fit's is worked out from a
    finite-difference Hessian of the log-likelihood at the fitted values. Same here.
    A fit with weights keeps SurPyval's robust covariance (or none), and only the
    covariance is filled in, never hess_inv."""
    if getattr(model, "weighted", False):
        return
    if getattr(model, "method", "MLE") != "MLE":
        return  # MPP, MSE, MPS: not the likelihood's maximum, so its Hessian there is no covariance
    try:
        cov = np.asarray(model.covariance(), dtype=float)
        if np.all(np.isfinite(cov)):
            return
    except Exception:
        pass
    if float(getattr(model, "f0", 0.0) or 0.0) != 0.0 or float(getattr(model, "lfp_p", 1.0) or 1.0) != 1.0:
        return
    try:
        params = np.asarray(model.params, dtype=float)
        gamma = float(getattr(model, "gamma", 0.0) or 0.0)
        surv_data, neg_ll = model.surv_data, model.dist._neg_ll_func

        def nll(theta):
            return float(neg_ll(surv_data, *theta, gamma, 0.0, 1.0))

        n = len(params)
        step = np.maximum(np.abs(params), 1.0) * (np.finfo(float).eps ** (1 / 3)) * 50
        hess = np.empty((n, n))
        for i in range(n):
            for j in range(n):
                ei, ej = np.zeros(n), np.zeros(n)
                ei[i], ej[j] = step[i], step[j]
                hess[i, j] = (nll(params + ei + ej) - nll(params + ei - ej) - nll(params - ei + ej)
                              + nll(params - ei - ej)) / (4 * step[i] * step[j])
        recomputed = np.linalg.inv(hess)
        if np.all(np.isfinite(recomputed)) and np.all(np.diag(recomputed) > 0):
            model._covariance = recomputed
    except Exception:
        pass


def covariance_and_names(model):
    """The fit's covariance and the name of each of its rows (names None when the
    model doesn't give them; both None without a covariance)."""
    try:
        cov = np.atleast_2d(np.asarray(model.covariance(), dtype=float))
    except Exception:
        return None, None
    try:
        names = model.covariance_names
        names = [str(n) for n in (names() if callable(names) else names)]
    except Exception:
        names = None
    if names is not None and cov.shape != (len(names), len(names)):
        names = None
    return cov, names


def standard_errors(model, n_params):
    """Each parameter's standard error from the fit's covariance (None without one).
    A limited-failure (lfp_p) or zero-inflated (f0) fit's covariance carries that
    share too, after the distribution's own parameters: their block is the leading one."""
    cov, names = covariance_and_names(model)
    if cov is None:
        return [None] * n_params
    if cov.shape != (n_params, n_params):
        if names is None or len(names) < n_params or any(n not in ("lfp_p", "f0") for n in names[n_params:]):
            return [None] * n_params
        cov = cov[:n_params, :n_params]
    if not np.all(np.isfinite(cov)):
        return [None] * n_params
    return [float(np.sqrt(d)) if d > 0 else None for d in np.diag(cov)]


def share_interval(model, name):
    """A limited-failure fit's share that can ever fail (lfp_p) or a zero-inflated
    fit's share failed at the start (f0), with its 90% two-sided interval: Wald,
    on the logit scale so it stays between 0 and 1."""
    value = float(getattr(model, name))
    cov, names = covariance_and_names(model)
    if cov is None or names is None or name not in names or not np.all(np.isfinite(cov)):
        return value, None, None
    var = float(cov[names.index(name), names.index(name)])
    if not (np.isfinite(value) and 0.0 < value < 1.0 and var > 0.0):
        return value, None, None
    return (value, *interval(value, np.sqrt(var), 0.0, 1.0))
'''.strip("\n").splitlines()

B_LIVES = "B_LIVES = [(0.01, \"B1\"), (0.05, \"B5\"), (0.10, \"B10\"), (0.50, \"B50\")]"


def _print_params_lines(dist_var: str, with_intervals: bool, exact: bool = False,
                        no_interval: tuple = ()) -> list[str]:
    lines = [
        "",
        "# The parameters, each with its 90% two-sided interval.",
        f"names = list({dist_var}.parameter_names)",
        f"limits = list({dist_var}.bounds)",
        "values = np.atleast_1d(np.asarray(model.params, dtype=float))",
    ]
    if with_intervals:
        lines.append("errors = standard_errors(model, len(values))")
        if no_interval:
            lines += [f"# No interval on the fitted ends {', '.join(no_interval)}: each is a threshold the data bound,",
                      "# so a Wald interval has no basis there (as on the page).",
                      f"errors = [None if name in {tuple(no_interval)!r} else se for name, se in zip(names, errors)]"]
    else:
        lines.append("errors = [None] * len(values)  # this fit has no usable covariance, so no intervals")
    lines += [
        "for name, value, se, (low_limit, high_limit) in zip(names, values, errors, limits):",
        "    low, high = interval(value, se, low_limit, high_limit)",
        *(["    low, high = rate_lower(0.05), rate_upper(0.05)  # the failure rate's exact interval (above)"]
          if exact else []),
        "    print_interval(name, value, low, high)",
    ]
    return lines


_EXACT_LINES = '''
# A constant failure rate fitted to failure and suspension times has exact bounds, from the
# chi-square distribution, as the app gives them (Wald's are optimistic with few failures).
# r failures in a total time on test T. Time-terminated (any unit still running: a suspension)
# puts 2r + 2 degrees of freedom on the rate's upper end (the life's lower bound);
# failure-terminated (every unit failed) 2r. The rate's lower end uses 2r either way.
from scipy.stats import chi2

x_ = np.asarray(model.data["x"], dtype=float)
c_ = np.asarray(model.data["c"], dtype=int)
n_ = np.asarray(model.data.get("n") if model.data.get("n") is not None else np.ones(x_.size), dtype=float)
r_ = float(n_[c_ == 0].sum())
T_ = float((x_ * n_).sum())
df_up = 2 * r_ + (2 if (n_[c_ == 1] > 0).any() else 0)
print("Bounds: exact (chi-square),", "time-terminated" if df_up > 2 * r_ else "failure-terminated")
'''.strip("\n").splitlines()
_RATE_BOUNDS = '''
def rate_lower(a):
    return chi2.ppf(a, 2 * r_) / (2 * T_)


def rate_upper(a):
    return chi2.ppf(1 - a, df_up) / (2 * T_)
'''.strip("\n").splitlines()
_EXACT_LINES += ["", "", *_RATE_BOUNDS]


class Asked(NamedTuple):
    """The Calculator's question when the script was downloaded: a time, and the age already survived; for
    correlated lives, one time per life (``times``)."""

    at: Optional[float] = None
    age: Optional[float] = None
    times: tuple = ()


def asked_times(text: Optional[str]) -> tuple:
    """The page's ``?times=4000,3000`` as numbers. Raises :class:`ExportError` on anything else."""
    if not text:
        return ()
    try:
        times = tuple(float(t) for t in text.split(","))
    except ValueError:
        times = (np.nan,)
    if any(not np.isfinite(t) or t < 0 for t in times):
        raise ExportError("Give the times as numbers of zero or more, separated by commas.")
    return times


def _life_lines(unit: str, *, bounds: bool, how: str = "parametric", exact: bool = False,
                asked: Asked = Asked()) -> list[str]:
    """Print B1, B5, B10, B50 and the mean life with their 90% one-sided
    lower bounds. ``how``: parametric, nonparametric, bayes or mixture."""
    u = repr(unit)
    lines = ["", "# B-lives: the time by which 1%, 5%, 10% and 50% have failed. The lower bound is the",
             "# time we can be 90% sure it is at least (a 90% one-sided bound).", B_LIVES]
    if how == "bayes":
        lines += [
            "for p, label in B_LIVES:",
            "    value = float(np.ravel(model.quantile_cri(np.array([p]), point=True))[0])",
            "    lower = float(np.ravel(model.quantile_cri(np.array([p]), alpha_ci=0.10, bound=\"lower\"))[0])",
            f"    print_bound(label, value, lower, unit={u})",
            "",
            "# The mean life, with its 90% one-sided lower (credible) bound.",
            "mean = float(model.mean())",
            "mean_lower = float(np.ravel(model.mean_cri(alpha_ci=0.10, bound=\"lower\"))[0])",
            f"print_bound(\"Mean life\", mean, mean_lower, unit={u})",
        ]
        return lines
    if how == "mixture":
        lines += [
            "for p, label in B_LIVES:",
            "    try:",
            "        lower = float(np.ravel(model.quantile_cb(np.array([p]), alpha_ci=0.10, bound=\"lower\"))[0])",
            "    except Exception:",
            "        lower = None",
            f"    print_bound(label, mixture_quantile(p), lower, unit={u})",
            "",
            "# The mean life (with its lower bound where SurPyval gives one for a mixture).",
            "try:",
            "    mean_lower = float(np.ravel(model.mean_cb(alpha_ci=0.10, bound=\"lower\"))[0])",
            "except Exception:",
            "    mean_lower = None",
            f"print_bound(\"Mean life\", model.mean(), mean_lower, unit={u})",
        ]
        return lines
    if how == "nonparametric":
        lines += [
            "# A one-sided 90% bound is one end of the two-sided 80% interval.",
            "for p, label in B_LIVES:",
            "    value = float(np.ravel(model.qf(np.array([p])))[0])",
            "    lower = float(np.asarray(model.quantile_cb(np.array([p]), alpha_ci=0.20), dtype=float).reshape(-1, 2)[0, 0])",
            f"    print_bound(label, value, lower, unit={u})",
            "",
            "# The mean life: the area under the curve up to the last observation (restricted",
            "# to that time unless the curve reaches zero), with its 90% one-sided lower bound.",
            "tau = float(np.max(np.asarray(model.x, dtype=float)[np.isfinite(np.asarray(model.x, dtype=float))]))",
            "mean = float(model.mean(tau=tau))",
            "mean_lower = max(float(np.ravel(model.mean_cb(tau=tau, alpha_ci=0.20))[0]), 0.0)",
            f"print_bound(\"Mean life\", mean, mean_lower, unit={u})",
        ]
        return lines
    lines += [
        "for p, label in B_LIVES:",
        "    value = float(np.ravel(model.qf(np.array([p])))[0])",
    ]
    if bounds:
        lines += [
            "    try:",
            "        lower = float(np.ravel(model.quantile_cb(np.array([p]), alpha_ci=0.10, bound=\"lower\"))[0])",
            "    except Exception:",
            "        lower = None",
        ]
        if exact:
            lines.append("    lower = -np.log1p(-p) / rate_upper(0.10)  # exact (chi-square), 90% one-sided")
    else:
        lines.append("    lower = None  # no bound: see the note at the top")
    lines += [
        "    f0 = float(getattr(model, \"f0\", 0.0) or 0.0)  # a zero-inflated share failed at the start",
        "    if p < f0 - 1e-9:  # more than p failed at the start: reliability starts below 1 - p",
        "        value = lower = None",
        "    elif f0 and p <= f0 + 1e-9:  # reached at the start, exactly",
        "        value = lower = 0.0",
        f"    print_bound(label, value, lower, unit={u})",
        "",
        "# The mean life (MTTF), with its 90% one-sided lower bound.",
        "mean = float(model.mean())",
    ]
    if bounds:
        lines += [
            "try:",
            "    mean_lower = float(np.ravel(model.mean_cb(alpha_ci=0.10, bound=\"lower\"))[0])",
            "except Exception:",
            "    mean_lower = None",
        ]
        if exact:
            lines.append("mean_lower = 1 / rate_upper(0.10)  # 2T / chi2(0.90; df), exactly")
    else:
        lines.append("mean_lower = None")
    lines.append(f"print_bound(\"Mean life\", mean, mean_lower, unit={u})")
    if bounds:
        lines += _GIVEN_AGE_LINES(u, exact=exact, asked=asked)
    elif asked.at and not asked.age:
        lines += ["", "# The time asked in the Calculator when this was downloaded.", f"AT = {px.num(asked.at)}",
                  f"print_bound({_label('Reliability at {fmt(AT)}', u)}, float(np.ravel(model.sf(AT))[0]), None)"]
    return lines


def _label(words: str, u: str) -> str:
    """The script's text for a printed line's label ending in the unit: ``u`` is the unit as a Python literal, so
    whatever the user named it stays text."""
    return f'(f"{words} " + {u}).strip()'


def _GIVEN_AGE_LINES(u: str, exact: bool = False, asked: Asked = Asked()) -> list[str]:  # noqa: N802 - a block of script text
    """The Calculator given a survived age (backend/conditional_life.py): the conditional reliability
    with its 90% one-sided lower bound, and the mean remaining life with its 90% lower bound. A constant
    rate forgets the age: both take the exact chi-square bounds of the life from new. ``asked`` puts the
    Calculator's own time and age in: a time on its own is also read from new."""
    from_new = [
        "# The time asked in the Calculator when this was downloaded, from new.",
        f"AT = {px.num(asked.at)}",
        "try:",
        "    r_at, r_at_lower = conditional_reliability(model, AT, 0.0)",
        "except Exception:",
        "    r_at, r_at_lower = float(np.ravel(model.sf(AT))[0]), None",
        *(["r_at_lower = float(np.exp(-AT * rate_upper(0.10)))  # exact (chi-square)"] if exact else []),
        f"print_bound({_label('Reliability at {fmt(AT)}', u)}, r_at, r_at_lower)",
        "",
    ] if asked.at and not asked.age else []
    # A constant rate forgets the age survived: R(FURTHER | AGE) = R(FURTHER) and the mean remaining
    # life is the mean life, each with the exact chi-square bound, not the delta method's.
    exact_r = ["r_given_lower = float(np.exp(-FURTHER * rate_upper(0.10)))  # exact (chi-square): R(FURTHER)"] \
        if exact else []
    tail = ["mrl_lower = 1 / rate_upper(0.10)  # exact (chi-square): the mean life's bound"] if exact else []
    return [
        "",
        "# Given a survived age (the Calculator's \"Age now\" and \"Remaining life\"): the chance a",
        "# unit that has lasted AGE survives a FURTHER time, with its 90% one-sided lower bound, and its",
        "# mean remaining life with its 90% lower bound. The bound is on the log of the cumulative hazard",
        "# still to come through, by the delta method (as SurPyval bounds R(t) from new). Put your own",
        "# AGE and FURTHER here.",
        "from scipy.stats import norm",
        "",
        f"AGE = {px.num(asked.age)}  # the age asked in the Calculator" if asked.age else "AGE = float(model.qf(0.5))",
        f"FURTHER = {px.num(asked.at)}  # the further time asked there" if asked.age and asked.at
        else "FURTHER = float(model.qf(0.1))",
        "",
        "",
        "def conditional_reliability(model, further, given, confidence=0.90):",
        "    names = list(model.covariance_names)",
        "    cov = np.asarray(model.covariance(), dtype=float)",
        "    core_names = list(model.dist.parameter_names)",
        "    theta = np.array([model.params[core_names.index(n)] if n in core_names else getattr(model, n)",
        "                      for n in names], dtype=float)",
        "",
        "    def hazard_to_come(th):",
        "        core, extra = np.asarray(model.params, dtype=float).copy(), {}",
        "        for n, v in zip(names, th):",
        "            if n in core_names:",
        "                core[core_names.index(n)] = v",
        "            else:",
        "                extra[n] = float(v)",
        "        m = model.with_params(core, **extra)",
        "        return float(m.Hf(given + further) - m.Hf(given))",
        "",
        "    dh = hazard_to_come(theta)",
        "    grad = np.zeros(len(names))",
        "    for j in range(len(names)):",
        "        h = 1e-6 * max(abs(theta[j]), 1e-3)",
        "        up, down = theta.copy(), theta.copy()",
        "        up[j] += h",
        "        down[j] -= h",
        "        grad[j] = (hazard_to_come(up) - hazard_to_come(down)) / (2 * h)",
        "    se_log = float(np.sqrt(grad @ cov @ grad)) / dh",
        "    return float(np.exp(-dh)), float(np.exp(-dh * np.exp(norm.ppf(confidence) * se_log)))",
        "",
        "",
        *from_new,
        "try:",
        "    r_given, r_given_lower = conditional_reliability(model, FURTHER, AGE)",
        "except Exception:",
        "    r_given, r_given_lower = float(model.cs(FURTHER, AGE)), None",
        *exact_r,
        f"print_bound({_label('Reliability for a further {fmt(FURTHER)} at age {fmt(AGE)}', u)}, r_given, r_given_lower)",
        "try:",
        "    mrl_lower = float(np.ravel(model.mrl_cb(AGE, alpha_ci=0.10, bound=\"lower\"))[0])",
        "except Exception:",
        "    mrl_lower = None",
        *tail,
        f"print_bound({_label('Mean remaining life at age {fmt(AGE)}', u)}, float(np.ravel(model.mrl(AGE))[0]), mrl_lower, unit={u})",
    ]


def _imports(*names: str) -> list[str]:
    out = ["import io", "", "import numpy as np", "import pandas as pd"]
    if names:
        out.append(f"from surpyval import {', '.join(sorted(set(names)))}")
    return out + [""]


# ---------------------------------------------------------------------------
# One script per kind
# ---------------------------------------------------------------------------
def _distribution_script(model: Model, df: pd.DataFrame, asked: Asked = Asked()) -> str:
    spec = model.spec or {}
    results = model.results or {}
    dist_id = spec.get("distribution_id") or model.distribution_id
    unit_label = (results.get("unit") or spec.get("unit") or "")
    df, mapping, options, notes = prepare(df, spec, unit_label)
    if dist_id == fitting.MIXTURE_ID:
        return _mixture_script(model, df, mapping, options, notes)
    entry = fitting.DISTRIBUTIONS.get(dist_id)
    name = _surpyval_name(entry["dist"]) if entry else None
    if not name:
        raise ExportError(f"Download as Python isn't available for {results.get('distribution') or dist_id} "
                          "models yet.")
    options = fitting.normalize_options(dist_id, options)
    kwargs = fitting.build_fit_inputs(df, mapping)
    call = []
    for key in ("offset", "zi", "lfp", "fixed", "how", "heuristic", "rr"):
        if options.get(key):
            value = options[key]
            if key == "fixed":
                value = {("lfp_p" if k == "p" else k): v for k, v in value.items()}
            call.append(f"{key}={px.literal(value)}")
    how = options.get("how") or "MLE"
    no_max = bool(results.get("no_finite_maximum"))
    bounds = how == "MLE" and not no_max
    # A constant rate to failure and suspension times: exact chi-square bounds, as on the page.
    exact = bounds and (results.get("bounds_method") or {}).get("id") == "chi_square"
    unit = _unit_words(model)
    what = f"a {entry['name']} fitted by " + {
        "MLE": "maximum likelihood", "MPP": "probability plotting", "MPS": "maximum spacings",
        "MSE": "least squares (MSE)", "MOM": "the method of moments"}.get(how, how)
    if fitting.mpp_words(options):
        what += f" ({fitting.mpp_words(options)})"
    head_notes = list(notes)
    if not bounds:
        head_notes.append("This fit has no confidence bounds on its B-lives, as on the page: "
                          + ("only a maximum-likelihood fit has them." if how != "MLE"
                             else "the fit has no finite maximum, so its covariance means nothing."))
    extras = []
    if options.get("offset"):
        extras.append('print_value("gamma (offset)", model.gamma, UNIT)')
    # The shares with their intervals, as on the page (none when the fit has no finite maximum).
    for key, attr, label in (("lfp", "lfp_p", "p (max fraction failing)"), ("zi", "f0", "f0 (failed at t=0)")):
        if options.get(key):
            extras.append(f'print_value("{label}", model.{attr})' if no_max
                          else f'print_interval("{label}", *share_interval(model, "{attr}"))')
    body = [
        *px.comment(" ".join(_DATA_WORDS[:1])),
        *[f"# {w}" for w in _DATA_WORDS[1:]],
        *px.csv_block("DATA", _inputs_frame(kwargs)),
        f"UNIT = {unit!r}",
        "",
        *_READ_DATA,
        "",
        *px.comment(f"Fit the {entry['name']} exactly as the app did"
                    + (f" (options: {', '.join(call)})" if call else "") + "."),
        f"model = {name}.fit(**fit_inputs{''.join(', ' + c for c in call)}{unit_arg(model)})",
        "fill_covariance(model)",
        *_hazard_ratio_lines(results),
        *_life_scale_lines(results),
        "print(model)",
        "print()",
        *(_EXACT_LINES if exact else []),
        *_print_params_lines(name, with_intervals=not no_max, exact=exact,
                             no_interval=param_intervals.FITTED_ENDS.get(results.get("distribution_id") or "", ())),
        *([""] + ["# The extra fitted quantities from the fit options."] + extras if extras else []),
        *_life_lines(unit, bounds=bounds, exact=exact, asked=asked),
        *_fit_measure_lines(results),
        *_gof_test_lines(results),
    ]
    return px.assemble(
        px.header(model.name, f"a {entry['name']} life model.", notes=[what[0].upper() + what[1:] + ".",
                                                                     *_adjusted_notes(results), *head_notes], unit=unit),
        _imports(name, *(["from_dict"] if _hazard_ratio(results) else [])), px.PRINT_HELPERS, [""], _WALD,
        ["", ""], body)


def _fit_measure_lines(results: dict) -> list[str]:
    """The fit measures under the page's Diagnostics, with its labels: the log-likelihood, AIC, AICc and BIC.
    Only those the page shows (a fit with no finite maximum has none, nor has a model adjusted for conditions,
    which isn't fitted to the data)."""
    shown = {g.get("id"): g.get("label") for g in results.get("gof") or [] if g.get("value") is not None}
    if not shown or _hazard_ratio(results) is not None or _life_scale_of(results) is not None:
        return []
    lines = ["", "# How well it fits, to compare with other fits of the same data: a higher log-likelihood, or a",
             "# lower AIC, AICc or BIC, is closer. BIC and AICc count the failures."]
    if "log_likelihood" in shown:
        lines += ["ll = getattr(model, \"log_likelihood\", None)",
                  "ll = -model._neg_ll if ll is None else ll() if callable(ll) else ll",
                  f"print_value({shown['log_likelihood']!r}, float(ll))"]
    return lines + [f"print_value({shown[call]!r}, float(model.{call}()))"
                    for call in ("aic", "aic_c", "bic") if call in shown]


def _gof_test_lines(results: dict) -> list[str]:
    """The Anderson-Darling test as the page shows it (backend/gof_test.py): SurPyval's statistic, and its
    parametric-bootstrap p-value with the same seed where the page offers one. The page works the p-value out
    only on asking, capped by time; the script always does the full count (or the count a model saved before
    Dec 2026 stored)."""
    gt = results.get("gof_test") or {}
    if gt.get("statistic") is None or _hazard_ratio(results) is not None or _life_scale_of(results) is not None:
        # A model adjusted for conditions isn't fitted to the data, so it has no test (as on its page);
        # its rebuilt model carries no data to test either.
        return []
    from backend import gof_test

    lines = [
        "",
        "# Does the distribution describe the data at all? The Anderson-Darling statistic: how far the data",
        "# sit from the fitted curve, with extra weight in the tails.",
        "from surpyval.diagnostics.univariate import bootstrap, gof_statistics, transform",
        "",
        "d = model.data",
        "t = d.get(\"t\")",
        "t = np.column_stack([np.full(len(d[\"x\"]), -np.inf), np.full(len(d[\"x\"]), np.inf)]) if t is None else t",
        "u = transform(model, np.asarray(d[\"x\"], dtype=float), np.asarray(t, dtype=float).reshape(-1, 2))",
        "print_value(\"Anderson-Darling\", gof_statistics(u, np.asarray(d[\"c\"]) == 0, d.get(\"n\"))[\"AD\"])",
    ]
    n_boot = gt.get("n_boot") or (gof_test.N_BOOT if gt.get("p_available") else None)
    if not n_boot:
        return lines
    return [
        *lines,
        "",
        "# How often data drawn from this fitted model sit at least that far off (the p-value, from refits to",
        "# simulated data). Null hypothesis: the data come from the fitted distribution. It can take a",
        "# while. The app caps it by time and says how many refits it used: set",
        "# n_boot to that number to match it exactly.",
        f"n_boot = {int(n_boot)}",
        f"gof = bootstrap(model, n_boot, random_state={gof_test.SEED})",
        "print_value(\"Anderson-Darling p-value\", gof[\"p\"][\"AD\"])",
    ]


def _hazard_ratio(results: dict) -> float | None:
    """The known hazard ratio of a model adjusted for conditions (services/model_adjust.py), or None."""
    try:
        hr = float((results.get("extras") or {}).get("hr") or 1.0)
    except (TypeError, ValueError):
        return None
    return hr if hr != 1.0 else None


def _adjusted_notes(results: dict) -> list[str]:
    """The script's opening words for a model adjusted for conditions: the factor and where it comes from, so
    the lives it prints aren't read as the test's own."""
    a = results.get("adjusted") or {}
    hr, k = _hazard_ratio(results), _life_scale_of(results)
    did = [*([f"{hr:.6g} times its hazard at every age"] if hr is not None else []),
           *([f"every life {k:.6g} times as long"] if k is not None else [])]
    if not did:
        return []
    said = f"Adjusted for conditions from '{a.get('from_name') or 'another model'}': {', and '.join(did)}. Assumed, not fitted."
    why = str(a.get("reason") or "").rstrip(".")
    return [said + (f" Where the factor comes from: {why}." if why else "")]


def _hazard_ratio_lines(results: dict) -> list[str]:
    """Set an adjusted model's hazard ratio on the fit, as the app does: the same fit, hr times the
    hazard at every age, by SurPyval's own save and load, so the bounds hold hr fixed."""
    hr = _hazard_ratio(results)
    if hr is None:
        return []
    return [
        "",
        f"# Adjusted for conditions: {px.num(hr)} times the hazard at every age, the same shape. The same fit",
        "# with a known hazard ratio: its B-life and mean life bounds hold hr fixed.",
        "fitted = model.to_dict()",
        f"fitted[\"hr\"] = {px.num(hr)}",
        "model = from_dict(fitted)",
        f'print_value("Hazard ratio, assumed", {px.num(hr)})',
    ]


def _life_scale_of(results: dict) -> float | None:
    """How many times its original's life a scaled model lasts (services/model_adjust.py), or None."""
    try:
        k = float((results.get("adjusted") or {}).get("total_life_scale") or 1.0)
    except (TypeError, ValueError):
        return None
    return k if k != 1.0 else None


def _life_scale_lines(results: dict) -> list[str]:
    """Scale the fit's life as the app does, by SurPyval's own ``rescale_time``: every life, its bounds
    and an offset k times the fit's, the same shape."""
    k = _life_scale_of(results)
    if k is None:
        return []
    why = (results.get("adjusted") or {}).get("reason")
    return [
        "",
        *px.comment(f"Adjusted for conditions: lasts {px.num(k)} times as long, the same shape. The factor is taken as "
                    f"known, not estimated from these data{f' ({why})' if why else ''}. Every life and its bounds are "
                    "the fit's times the factor."),
        f"LIFE_FACTOR = {px.num(k)}",
        "model = model.rescale_time(1 / LIFE_FACTOR)",
        'print_value("Life factor, assumed", LIFE_FACTOR)',
    ]


def _mixture_script(model: Model, df: pd.DataFrame, mapping: dict, options: dict, notes: list[str]) -> str:
    base = fitting.mixture_base(options)
    m = int(options.get("mixture") or fitting.MIXTURE_DEFAULT_COMPONENTS)
    entry = fitting.DISTRIBUTIONS[base]
    name = _surpyval_name(entry["dist"])
    kwargs = fitting.build_fit_inputs(df, mapping)
    unit = _unit_words(model)
    body = [
        *px.comment(_DATA_WORDS[0]),
        *[f"# {w}" for w in _DATA_WORDS[1:]],
        *px.csv_block("DATA", _inputs_frame(kwargs)),
        "",
        *_READ_DATA,
        "",
        f"# A mixture of {m} {entry['name']} distributions (failure modes muddled in one data set),",
        "# fitted by expectation-maximisation as the app did.",
        f"model = MixtureModel(dist={name}, m={m})",
        f"model.fit(**fit_inputs{unit_arg(model)})",
        "",
        "",
        "def mixture_quantile(p):",
        '    """The time by which a fraction p has failed, by bisection on the mixed CDF (the app\'s way)."""',
        "    hi = 1.0",
        "    for _ in range(200):",
        "        if float(np.ravel(model.ff(hi))[0]) >= p or hi > 1e12:",
        "            break",
        "        hi *= 2.0",
        "    lo = 0.0",
        "    for _ in range(100):",
        "        mid = 0.5 * (lo + hi)",
        "        if float(np.ravel(model.ff(mid))[0]) < p:",
        "            lo = mid",
        "        else:",
        "            hi = mid",
        "    return 0.5 * (lo + hi)",
        "",
        "",
        "# Each component's parameters and its weight (the share of units in it). A mixture has",
        "# no covariance, so no intervals.",
        f"names = list({name}.parameter_names)",
        "values = np.asarray(model.params, dtype=float).reshape(model.m, -1)",
        "weights = np.ravel(np.asarray(model.w, dtype=float))",
        "for j in range(model.m):",
        "    for k, name in enumerate(names):",
        "        print_value(f\"{name}{j + 1}\", values[j][k])",
        "    print_value(f\"weight{j + 1}\", weights[j])",
        *_life_lines(unit, bounds=False, how="mixture"),
        *_fit_measure_lines(model.results or {}),
    ]
    return px.assemble(
        px.header(model.name, f"a mixture of {m} {entry['name']} distributions.", notes=notes, unit=unit),
        _imports(name, "MixtureModel"), px.PRINT_HELPERS, ["", ""], body)


def _discrete_script(model: Model, df: pd.DataFrame) -> str:
    spec = model.spec or {}
    dist_id = spec.get("distribution_id") or model.distribution_id
    entry = fitting.DISCRETE.get(dist_id)
    name = _surpyval_name(entry["dist"]) if entry else None
    imports = [name]
    base = getattr(entry["dist"], "dist", None) if entry and not name else None
    base_name = _surpyval_name(base) if base is not None else None
    if base_name:
        # A discretized continuous distribution: SurPyval's Discretize(<distribution>).
        name, imports = f"Discretize({base_name})", ["Discretize", base_name]
    if not name:
        raise ExportError(f"Download as Python isn't available for {(model.results or {}).get('distribution')} "
                          "models yet.")
    df, mapping, _, notes = prepare(df, spec, spec.get("unit"))
    kwargs = fitting.build_fit_inputs(df, mapping)
    body = [
        *px.comment(_DATA_WORDS[0] + " (whole counts: cycles, demands, shots)"),
        *[f"# {w}" for w in _DATA_WORDS[1:]],
        *px.csv_block("DATA", _inputs_frame(kwargs)),
        "",
        *_READ_DATA,
        "",
        f"model = {name}.fit(**fit_inputs{unit_arg(model)})",
        "print(model)",
        "print()",
        *_print_params_lines(name, with_intervals=True),
        "",
        "# The median, the B10 (the count by which 10% have failed) and the mean.",
        'print_value("Median", np.ravel(model.qf(0.5))[0])',
        'print_value("B10", np.ravel(model.qf(0.1))[0])',
        'print_value("Mean life", model.mean())',
        *_fit_measure_lines(model.results or {}),
    ]
    return px.assemble(px.header(model.name, f"a {entry['name']} (discrete) life model.", notes=notes),
                       _imports(*imports), px.PRINT_HELPERS, [""], _WALD, ["", ""], body)


_INTERVAL_POINTS = '''
def interval_b_lives(model, alpha=0.10):
    """Inspection data: the estimate knows how many failed between two inspection
    times, not when, so each B-life is the interval it falls in. Its lower bound is
    the start of the interval in which the curve's upper band first reaches the share."""
    xs = np.asarray(model.x, dtype=float)
    F = 1.0 - np.asarray(model.R, dtype=float)
    band = np.asarray(model.cb(xs, on="sf", alpha_ci=2 * alpha), dtype=float).reshape(-1, 2)
    upper_F = 1.0 - band[:, 0]
    for p, label in B_LIVES:
        reached = F >= p - 1e-12
        if not reached.any():
            print_bound(label, float(np.ravel(model.qf(np.array([p])))[0]), None, unit=UNIT)
            continue
        k = int(np.argmax(reached))
        start = float(xs[k - 1]) if k > 0 else 0.0
        hit = np.nonzero(upper_F >= p - 1e-12)[0]
        lower = None
        if hit.size:
            j = int(hit[0])
            if j > 0 and np.isfinite(upper_F[j - 1]) and upper_F[j - 1] > 0:
                lower = float(xs[j - 1])
        value = float(np.ravel(model.qf(np.array([p])))[0])
        if start < xs[k]:
            print(f"{label} between: {fmt(start)} and {fmt(xs[k])} {UNIT}")
            value = None
        print_bound(label, value, lower, unit=UNIT)
'''.strip("\n").splitlines()


def _nonparametric_script(model: Model, df: pd.DataFrame) -> str:
    spec = model.spec or {}
    dist_id = spec.get("distribution_id") or model.distribution_id
    entry = fitting.NONPARAMETRIC[dist_id]
    name = _surpyval_name(entry["est"])
    df, mapping, _, notes = prepare(df, spec, spec.get("unit"))
    kwargs = fitting.build_fit_inputs(df, mapping)
    unit = _unit_words(model)
    interval = np.isin(np.asarray(kwargs.get("c", []), dtype=float), (2, -1)).any()
    body = [
        *px.comment(_DATA_WORDS[0]),
        *[f"# {w}" for w in _DATA_WORDS[1:]],
        *px.csv_block("DATA", _inputs_frame(kwargs)),
        f"UNIT = {unit!r}",
        "",
        *_READ_DATA,
        "",
        f"# The {entry['name']} estimate: the data's own reliability curve, no distribution assumed.",
        *(["# Turnbull's NPMLE: the product-limit over its risk sets (SurPyval's default is Fleming-Harrington)."]
          if entry.get("fit_kwargs") else []),
        f"model = {name}.fit(**fit_inputs"
        + "".join(f", {k}={v!r}" for k, v in (entry.get("fit_kwargs") or {}).items()) + f"{unit_arg(model)})",
    ]
    if interval:
        body += ["", B_LIVES, "", *_INTERVAL_POINTS, "", "", "interval_b_lives(model)",
                 *_life_lines(unit, bounds=True, how="nonparametric")[-6:]]
    else:
        body += _life_lines(unit, bounds=True, how="nonparametric")
    return px.assemble(px.header(model.name, f"a {entry['name']} estimate of reliability.", notes=notes,
                                 unit=unit),
                       _imports(name), px.PRINT_HELPERS, ["", ""], body)


def _params_only_script(model: Model, asked: Asked = Asked()) -> str:
    results = model.results or {}
    spec = model.spec or {}
    dist_id = spec.get("distribution_id") or model.distribution_id
    entry = fitting.DISTRIBUTIONS.get(dist_id)
    name = _surpyval_name(entry["dist"]) if entry else None
    if not name:
        raise ExportError(f"Download as Python isn't available for {results.get('distribution') or dist_id} "
                          "models yet.")
    values = [p["value"] for p in results.get("params") or []]
    extras = fitting.surpyval_extras(results.get("extras"))
    unit = _unit_words(model)
    seen = results.get("rate_evidence")
    if seen:
        body = [
            f"# The rate as it was entered: failures in a total time{f' ({unit})' if unit else ''}.",
            f"r_, T_ = {px.num(seen['r'])}, {px.num(seen['T'])}",
            f"model = {name}.from_params([r_ / T_]{unit_arg(model)})",
            "",
            "# Its exact bounds, from the chi-square distribution. Watched for a set time: 2r + 2 degrees of",
            "# freedom on the rate's upper end (the life's lower bound); stopped at the last failure: 2r.",
            "from scipy.stats import chi2",
            "",
            f"df_up = 2 * r_{' + 2' if seen['terminated'] == 'time' else ''}",
            "",
            *_RATE_BOUNDS,
            "",
            f'print_interval("{name}: {results["params"][0]["name"]}", r_ / T_, rate_lower(0.05), rate_upper(0.05))',
            *_life_lines(unit, bounds=True, exact=True, asked=asked),
        ]
        return px.assemble(px.header(model.name, f"a {entry['name']} life model from failures in a total time.",
                                     notes=_adjusted_notes(results), unit=unit),
                           _imports(name), px.PRINT_HELPERS, ["", ""], body)
    call = "".join(f", {k}={px.num(v)}" for k, v in extras.items())
    body = [
        "# The parameters as they were entered (no data, so no intervals or bounds).",
        f"model = {name}.from_params([{', '.join(px.num(v) for v in values)}]{call}{unit_arg(model)})",
        "print(model)",
        "print()",
        f"for name, value in zip({name}.parameter_names, model.params):",
        "    print_value(name, value)",
        *_life_lines(unit, bounds=False, asked=asked),
    ]
    return px.assemble(px.header(model.name, f"a {entry['name']} life model from its parameters.", notes=_adjusted_notes(results), unit=unit),
                       _imports(name), px.PRINT_HELPERS, ["", ""], body)


def _per_demand_script(model: Model) -> str:
    stored = (model.spec or {}).get("per_demand") or {}
    batches = stored.get("batches") or [{"demands": stored.get("demands"), "failures": stored.get("failures")}]
    confidence = float(stored.get("confidence") or 0.90)
    failures = [int(b["failures"]) for b in batches]
    demands = [int(b["demands"]) for b in batches]
    body = [
        "# Failures and demands (one pair per batch: a site, a lot, a test campaign).",
        f"FAILURES = {failures!r}",
        f"DEMANDS = {demands!r}",
        f"CONFIDENCE = {confidence!r}",
        "ALPHA = 1 - CONFIDENCE",
        "",
        "# The chance of failing on demand, pooled over every batch (Binomial).",
        "model = Binomial.fit(FAILURES, n_trials=DEMANDS)",
        "p = float(model.params[1])",
        "# Exact (Clopper-Pearson) bounds.",
        'low, high = (float(v) for v in np.ravel(model.param_cb("p", alpha_ci=ALPHA)))',
        "low, high = max(0.0, low), min(1.0, high)",
        'p_upper = float(np.ravel(model.param_cb("p", alpha_ci=ALPHA, bound="upper"))[0])',
        'print_interval("Failure probability per demand", p, low, high)',
        'print_bound("Failure probability per demand", p, p_upper, side="upper")',
        'print_interval("Reliability per demand", 1 - p, 1 - high, 1 - low)',
        'print_bound("Reliability per demand", 1 - p, 1 - p_upper)',
        "if sum(FAILURES) == 0:",
        "    # No failures: the success-run demonstration.",
        '    print_value("Demonstrated reliability (success run)", success_run(sum(DEMANDS), alpha_ci=ALPHA))',
    ]
    note = (f"The intervals are at {confidence:.0%}, the level the model was saved with."
            if abs(confidence - 0.90) > 1e-9 else "")
    lines = px.PRINT_HELPERS
    if abs(confidence - 0.90) > 1e-9:
        lines = [ln.replace("90% two-sided", f"{confidence:.0%} two-sided").replace("90% one-sided",
                                                                                     f"{confidence:.0%} one-sided")
                 for ln in lines]
    return px.assemble(px.header(model.name, "a per-demand (Binomial) reliability model.",
                                 notes=[note] if note else []),
                       ["import numpy as np", "from surpyval import Binomial, success_run", ""], lines,
                       ["", ""], body)


def _bayes_script(model: Model) -> str:
    spec = model.spec or {}
    b = spec.get("bayes") or {}
    dist_id = spec.get("distribution_id")
    from backend.services import bayes_life

    dist = bayes_life.DISTS.get(dist_id)
    name = _surpyval_name(dist) if dist is not None else None
    if not name or not b:
        raise ExportError("This Bayesian update can't be downloaded as Python: its recipe isn't saved with it.")
    x = np.asarray(b["x"], dtype=float).reshape(-1, 2)
    unit = _unit_words(model)
    frame = pd.DataFrame({"shortest": x[:, 0], "longest": x[:, 1], "c": np.asarray(b["c"], dtype=int)})
    body = [
        "# The history: each row's time (shortest = longest for an exact time; a span for",
        "# inspection data) and c (0 = failed, 1 = still running, -1 = found failed, some time",
        "# before that row's time, 2 = failed between the two).",
        *px.csv_block("DATA", frame),
        "",
        "# The prior: the baseline, weighed by how much it was trusted (SurPyval's prior spec).",
        f"PRIORS = {px.literal(b['priors'])}",
        "",
        "data = pd.read_csv(io.StringIO(DATA))",
        'x = data[["shortest", "longest"]].to_numpy(dtype=float)',
        'c = data["c"].to_numpy(dtype=int)',
        "",
        "# The Bayesian update: the baseline moved by this history.",
        f"model = {name}.fit_bayes(x, c, priors=PriorSpec.from_dict(PRIORS), unit={model_unit(model)!r})",
        "",
        "# The parameters: posterior medians with 90% two-sided credible intervals.",
        f"for name, median in zip({name}.parameter_names, model.params):",
        "    low, high = model.param_cri(name, alpha_ci=0.10)",
        "    print_interval(name, median, low, high)",
        *_life_lines(unit, bounds=True, how="bayes"),
    ]
    return px.assemble(
        px.header(model.name, f"a Bayesian update of a {bayes_life.LABELS[dist_id]} baseline.",
                  notes=["The bounds are credible intervals, as on the page, not confidence bounds."], unit=unit),
        _imports(name), ["from surpyval.bayes.prior import PriorSpec", ""], px.PRINT_HELPERS, ["", ""], body)


def _two_clock_script(model: Model, df: pd.DataFrame) -> str:
    """A life on two clocks: SurPyval's equivalent-time-scale fit, then the life of a
    unit at the fleet's typical rate (the page's numbers), worded in the model's units."""
    from backend import two_clocks

    spec = model.spec or {}
    results = model.results or {}
    dist_id = spec.get("distribution_id") or model.distribution_id
    if dist_id not in two_clocks.MODELS:
        raise ExportError("Download as Python isn't available for this model on two clocks.")
    unit_label = results.get("unit") or spec.get("unit") or ""
    df, mapping, _, notes = prepare(df, spec, unit_label)
    unit = _unit_words(model)
    rate = results.get("default_rate")
    second = two_clocks.unit_of(None, results)
    body = two_clocks.python_script(model.name, df, mapping, dist_id, unit, rate, second)
    # The script's model carries the first clock's unit, as the app's does.
    body = [line[:-1] + unit_arg(model) + ")" if line.startswith("model = ") and ".fit_from_df(" in line
            and line.endswith(")") else line for line in body]
    entry = two_clocks.MODELS[dist_id]
    words = two_clocks.clock_words(None, unit, second)
    what = (f"a {entry['dist']} life on two clocks ({words['first_word']} + k x {words['second_word']}), fitted "
            f"by maximum likelihood, and the life of a unit used at RATE {words['rate_unit']}.")
    return px.assemble(
        px.header(model.name, what, notes=notes, unit=unit),
        _imports(entry["fitter"].dist.name + "Equivalence"), px.PRINT_HELPERS, [""], body)


def _correlated_script(model: Model, df: pd.DataFrame, asked: Asked = Asked()) -> str:
    """Correlated lives (a copula, DSC-J04): each life's distribution fitted on its own, then the
    copula on the fitted lives (SurPyval's ``fit_from_df``, IFM), and the page's figures: each life's
    parameters, the copula's parameters and Kendall's tau with their 90% two-sided intervals, and at
    each life's B10 and median the joint reliability (90% one-sided lower bound) and the chance every
    life has failed (90% one-sided upper bound), each beside its product if the lives were unrelated."""
    from backend import correlated_lives as cl

    spec = model.spec or {}
    results = model.results or {}
    raw_opts = dict(spec.get("options") or {})
    c_invert = bool(raw_opts.get(fitting.CENSOR_INVERT_KEY))
    c_map = raw_opts.get(fitting.CENSOR_MAP_KEY)
    df, mapping, options, notes = prepare(df, spec, results.get("unit") or spec.get("unit"))
    saved = options.get(cl.KEY) or (results.get("options") or {}).get(cl.KEY) or {}
    try:
        opts = cl.clean_options(saved)
        family = opts["copula"] if opts["copula"] != cl.BEST else (results.get("copula") or {}).get("id")
        if family not in cl.FAMILIES:
            raise ExportError("Download as Python needs the copula this model kept; fit it again first.")
        # Every life after the first reads its status the way the first did (prepare already read the first).
        data = cl.prepare(df, mapping, opts, c_invert=c_invert, c_map=c_map)
    except cl.CorrelatedLivesError as exc:
        raise ExportError(str(exc)) from exc
    margins = cl._margins_for(len(data["names"]), opts["margins"])
    margin_names = [_surpyval_name(cl.MARGINS[m]["dist"]) for m in margins]
    fam = family.split("_survival")[0]
    base = {"gaussian": "Gaussian", "student_t": "StudentT", "frank": "Frank", "clayton": "Clayton",
            "gumbel": "Gumbel", "joe": "Joe"}[fam]
    copula_expr = f"{base}.rotated(180)" if family.endswith("_survival") else base
    unit = _unit_words(model)
    times = [int(t) if t == int(t) else t for t in asked.times]
    if len(times) == 1:
        times = times * len(data["names"])
    if times and len(times) != len(data["names"]):
        raise ExportError(f"Give one time per life: {len(data['names'])} times, in the lives' order.")
    frame = data["frame"].copy()
    frame.columns = [str(c) for c in frame.columns]
    n_kw = f", n_col={data['n_col']!r}" if data["n_col"] else ""
    if opts["copula"] == cl.BEST or saved.get("copula") in (None, cl.BEST):
        notes.append(f"The app compared the copula families by AIC and kept {cl.FAMILIES[family]['name']}; "
                     "this script fits that family.")
    body = [
        *px.comment("The data, one row per unit (or group of identical units): x0, x1, ... each life's time "
                    "(when it failed, or was last seen running); c0, c1, ... its status (0 = failed, "
                    "1 = still running, -1 = failed before this time)" + ("; n how many units the row stands for."
                                                                         if data["n_col"] else ".")),
        f"# The lives, in order: {', '.join(data['names'])}.",
        *px.csv_block("DATA", frame),
        f"LIVES = {list(data['names'])!r}",
        f"UNIT = {unit!r}",
        "",
        "data = pd.read_csv(io.StringIO(DATA))",
        "",
        "# Each life's distribution fitted on its own, then the copula on the fitted lives (IFM, two-stage",
        "# maximum likelihood). Intervals: Wald, from the two-stage (Godambe) covariance.",
        f"model = {copula_expr}.fit_from_df(data, x_cols={data['x_cols']!r}, c_cols={data['c_cols']!r}, "
        f"margins=[{', '.join(margin_names)}]{n_kw}{unit_arg(model)})",
        "",
        "# Each life on its own: its parameters, each with its 90% two-sided interval.",
        f"for life, margin, dist in zip(LIVES, model.margins, [{', '.join(margin_names)}]):",
        "    fill_covariance(margin)",
        "    values = np.atleast_1d(np.asarray(margin.params, dtype=float))",
        "    errors = standard_errors(margin, len(values))",
        "    for name, value, se, (low_limit, high_limit) in zip(dist.parameter_names, values, errors, dist.bounds):",
        "        low, high = interval(value, se, low_limit, high_limit)",
        "        print_interval(f\"{life} {name}\", value, low, high)",
        "",
        "# The copula: its parameters, and Kendall's tau (two lives), with 90% two-sided intervals.",
        "for name, value in zip(model.parameter_names, np.atleast_1d(model.params)):",
        "    low, high = np.ravel(model.param_cb(name, alpha_ci=0.10))",
        "    print_interval(name, value, low, high)",
        "if len(model.margins) == 2:",
        "    low, high = np.ravel(model.kendall_tau_cb(alpha_ci=0.10))",
        "    print_interval(\"Kendall's tau\", model.kendall_tau(), low, high)",
        "ll = model.log_likelihood",
        "print_value(\"Log-likelihood\", ll() if callable(ll) else ll)",
        "print_value(\"AIC\", model.aic())",
        "",
        "",
        "def joint_at(when, short, at):",
        "    \"\"\"One time per life: the joint reliability (every life survives its time) with its 90% one-sided",
        "    lower bound, and every life failed by its time (the joint CDF) with its 90% one-sided upper bound,",
        "    each beside the product of the lives' own figures (what it would be if unrelated).\"\"\"",
        "    each = [float(np.ravel(m.sf(t))[0]) for m, t in zip(model.margins, at)]",
        "    r = float(np.ravel(model.sf([at]))[0])",
        "    r_low = float(np.ravel(model.cb([at], on=\"sf\", bound=\"lower\", alpha_ci=0.10))[0])",
        "    f = float(np.ravel(model.ff([at]))[0])",
        "    f_up = float(np.ravel(model.cb([at], on=\"ff\", bound=\"upper\", alpha_ci=0.10))[0])",
        "    print(f\"{when}: \" + \", \".join(f\"{n} {fmt(t)}\" for n, t in zip(LIVES, at))"
        " + (f\" {UNIT}\" if UNIT else \"\"))",
        "    print_bound(f\"Joint reliability at {short}\", r, r_low)",
        "    print_value(f\"Product of each life's reliability at {short}\", float(np.prod(each)))",
        "    print_bound(f\"Every life failed at {short}\", f, f_up, side=\"upper\")",
        "    print_value(f\"Product of each life's failure probability at {short}\","
        " float(np.prod([1 - e for e in each])))",
        "",
        "",
        "for name, p in ((\"B10\", 0.10), (\"median\", 0.50)):",
        "    joint_at(f\"Each life at its own {name}\", f\"the {name}s\", [float(np.ravel(m.qf(p))[0]) for m in model.margins])",
        "",
        *(["# The times asked for on the page: one per life, in the order above. Add more to the list."] if times else
          ["# At times of your own: one time per life, in the order above. For example, every life at 1,000:",
           "# ASKED = [[1000] * len(LIVES)]"]),
        f"ASKED = {[times] if times else []!r}",
        "for i, at in enumerate(ASKED, 1):",
        "    joint_at(f\"Your times {i}\", f\"your times {i}\", [float(t) for t in at])",
    ]
    what = (f"{len(data['names'])} correlated lives ({', '.join(cl.MARGINS[m]['name'] for m in margins)}) joined "
            f"by a {cl.FAMILIES[family]['name']} copula.")
    imports = ["import io", "", "import numpy as np", "import pandas as pd",
               f"from surpyval import {', '.join(sorted(set(margin_names)))}",
               f"from surpyval.multivariate import {base}", ""]
    return px.assemble(px.header(model.name, what, notes=notes, unit=unit), imports, px.PRINT_HELPERS, [""],
                       _WALD, ["", ""], body)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def source_for(db, model: Model, asked: Asked = Asked()) -> str:
    """The script for ``model``. Raises :class:`ExportError` (a FitError)
    when it can't be reproduced."""
    from backend.services import datasets as datasets_service

    spec = model.spec or {}
    results = model.results or {}
    if spec.get("method") == "bayesian_update":
        return _bayes_script(model)
    if model.kind == "per_demand" or spec.get("per_demand"):
        return _per_demand_script(model)
    if spec.get("params_only") or results.get("params_only"):
        return _params_only_script(model, asked)
    if model.kind in ("joint",):
        raise ExportError("Use the condition and life page's own download for this model.")
    supported = ("distribution", "discrete", "nonparametric", "regression", "two_clock", "correlated_lives",
                 "competing_risks")
    if model.kind not in supported:
        raise ExportError(f"Download as Python isn't available for {results.get('distribution') or model.kind} "
                          "models yet.")
    dataset = datasets_service.get_dataset(db, model.dataset_id, owner_id=model.owner_id) \
        if model.dataset_id else None
    if dataset is None:
        raise ExportError("The data this model was fitted to isn't there any more, so it can't be refitted.")
    df = datasets_service.load_dataframe(dataset)
    if model.kind == "regression":
        from backend.services import regression_export

        return regression_export.script(model, df)
    if model.kind == "competing_risks":
        from backend.services import competing_risks_export

        return competing_risks_export.script(model, df)
    if model.kind == "two_clock":
        return _two_clock_script(model, df)
    if model.kind == "correlated_lives":
        return _correlated_script(model, df, asked)
    if model.kind == "discrete":
        return _discrete_script(model, df)
    if model.kind == "nonparametric":
        return _nonparametric_script(model, df)
    return _distribution_script(model, df, asked)


def export_python(db, model: Model, at: Optional[float] = None, age: Optional[float] = None,
                  times: Optional[str] = None) -> tuple[str, str]:
    """``(filename, source)`` of the model's Download as Python. ``at`` and ``age``: what the page's
    Calculator is asking, printed by a single distribution's script; ``times``, one per life ("4000,3000"),
    by correlated lives'."""
    return px.filename(model.name, "life_model"), source_for(db, model, Asked(at, age, asked_times(times)))
