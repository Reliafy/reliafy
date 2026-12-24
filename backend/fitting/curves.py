"""The probability plot's points and the reliability functions over a grid."""

from __future__ import annotations

import numpy as np
from surpyval import ExpoWeibull

from backend import levels
from backend.warn_capture import collect_warnings
from backend.optional import left_out


# Probabilities are clipped away from 0/1 before the y-transform, which would
# otherwise map them to +/- infinity.
_EPS = 1e-12


def failure_positions_mask(model, n_points: int, plot_data: dict | None = None):
    """Mask over ``get_plot_data()``'s ``x_``/``F`` keeping only the failures.

    On probability paper only failures are plotted; censored units adjust the
    failures' plotting positions but are not points themselves. SurPyval returns
    a position for every observation, giving each censored one the *previous
    failure's* F — which would draw a duplicated, misleading point (and pull the
    apparent fit away from the line). Filter them out.

    With ``plot_data`` (what ``get_plot_data()`` returned), SurPyval's own
    ``failed`` mask is used: the rows its ``plot()`` draws. That is the only
    right answer for inspection data, whose Turnbull positions are interval
    ends, not rows with ``c == 0``: by the flags alone an all-interval data set
    plotted no points at all.
    """
    failed = plot_data.get("failed") if isinstance(plot_data, dict) else None
    if failed is not None:
        failed = np.asarray(failed, dtype=bool).ravel()
        if failed.size == n_points:
            return failed
    data = getattr(model, "data", None)
    c = None
    if isinstance(data, dict):
        c = data.get("c")
    elif data is not None:
        c = getattr(data, "c", None)
    if c is None:
        return np.ones(n_points, dtype=bool)
    c = np.asarray(c).ravel()
    if c.size != n_points:  # counts/aggregation changed the length — don't guess
        return np.ones(n_points, dtype=bool)
    return c == 0


def _expo_weibull_paper_y(p: np.ndarray, mu: float) -> np.ndarray:
    """The Exponentiated Weibull's probability-paper y, ``log(-log(1 - p**(1/mu)))``,
    computed in log space. SurPyval's ``mpp_y_transform`` raises ``p`` to
    ``1/mu`` directly, which underflows to 0 — and the point to −inf — for the
    very small ``mu`` a fit to near-uniform data can reach (SurPyval 0.21's MLE
    finds such corners where 0.20 stopped short). Identical where that is
    finite: with ``a = log(p)/mu``, ``p**(1/mu) = exp(a)`` and, once ``exp(a)``
    underflows, ``log(-log1p(-exp(a))) → a``."""
    a = np.log(p) / float(mu)
    with np.errstate(divide="ignore", over="ignore", invalid="ignore"):
        y = np.log(-np.log1p(-np.exp(a)))
    return np.where(np.isfinite(y), y, a)


def _empirical_points(model, data: dict, keep, heuristic: str) -> dict | None:
    """The failures on the time scale, for the model page's checks: each
    failure's time, the data's own estimate of the fraction failed by then
    (the plotting position, from ``heuristic``) and the model's. The fitted
    curve drawn over the data, and the P-P plot, read these. None when they
    can't be had (they are a check, never a reason for a fit to fail)."""
    try:
        gamma = float(data.get("gamma") or 0.0)
        x = np.asarray(data["x_"], dtype=float)[keep] + gamma
        F = np.asarray(data["F"], dtype=float)[keep]
        with np.errstate(all="ignore"):
            model_F = np.asarray(model.ff(x), dtype=float)
        ok = np.isfinite(x) & np.isfinite(F) & np.isfinite(model_F)
        if not ok.any():
            return None
        return {
            "x": x[ok].tolist(), "F": F[ok].tolist(), "model_F": model_F[ok].tolist(),
            "method": heuristic,
        }
    except Exception:  # noqa: BLE001 - a check, never a reason to fail the fit
        left_out("fitting.curves._empirical_points")
        return None


#: Marks for still-running units a plot carries at most; more ages than this are an even pick.
RUNNING_MARKS = 200


def _running_points(model, data: dict, tx) -> dict | None:
    """The units still running (right-censored), which have no plotting position: each age ``t`` on
    the time scale, ``x`` on the plot's own axis and ``n`` units, with ``total`` of them. A plot of
    the failures alone doesn't say how many units it leaves out. None when every unit failed."""
    held = getattr(model, "data", None)
    if held is None:
        return None
    try:
        gamma = float(data.get("gamma") or 0.0)
        x, c, n = ((held[k] for k in "xcn") if isinstance(held, dict)
                   else (getattr(held, k) for k in "xcn"))  # a mixture keeps SurPyval's own data object
        t, c, n = np.asarray(x, dtype=float), np.asarray(c), np.asarray(n, dtype=float)
        if t.ndim > 1:  # windows of time: both ends of a running unit are the age it was last seen
            t = t[:, 0]
        with np.errstate(all="ignore"):
            x = np.asarray(tx(t - gamma), dtype=float)
        ok = (c == 1) & (n > 0) & np.isfinite(t) & np.isfinite(x)
        if not ok.any():
            return None
        t, x, n = t[ok], x[ok], n[ok]
        total = int(round(float(n.sum())))
        if t.size > RUNNING_MARKS:
            pick = np.unique(np.linspace(0, t.size - 1, RUNNING_MARKS).round().astype(int))
            t, x, n = t[pick], x[pick], n[pick]
        return {"t": t.tolist(), "x": x.tolist(), "n": [int(round(v)) for v in n], "total": total}
    except Exception:  # noqa: BLE001 - a mark on a chart, never a reason to fail the fit
        left_out("fitting.curves._running_points")
        return None


#: Fractions failed that make round tick labels on a plot with its own axes.
_TICKS = (0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.3, 0.5, 0.7, 0.9, 0.99)


def plot_data(model, heuristic: str) -> dict:
    """SurPyval's plot data, with the band at the 90% rule. Where every failure is at one time (each found
    at the same proof test, the others run no further or hardly) its axis has next to no width and the line
    can't be read, so the curve is drawn from nought (a quarter of that time on a log axis) to twice it."""
    try:  # a mixture's plot data takes no level and has no band
        data = model.get_plot_data(heuristic=heuristic, alpha_ci=levels.ALPHA)
    except TypeError:
        data = model.get_plot_data(heuristic=heuristic)
    at, low = float(data["x_scale_max"]), float(data["x_scale_min"])
    failed = data.get("failed")
    times = np.unique(np.asarray(data["x_"], dtype=float)[np.asarray(failed, dtype=bool)]) if failed is not None else []
    one = len(times) == 1 and at - low < 0.05 * at
    if not at > 0 or (low < at and not one):
        return data
    if one:
        at = float(times[0])
    log = str(data.get("x_scale")) == "log"
    start = at / 4 if log else 0.0
    grid = np.linspace(start, 2 * at, 101)[0 if log else 1:]
    ff = np.asarray(model.ff(grid), dtype=float)
    top = float(ff[-1])
    band = None
    if data.get("cbs") is not None:
        band = np.asarray(model.cb(grid, on="ff", alpha_ci=levels.ALPHA), dtype=float)
        top = max(top, float(np.nanmax(band)))
    top = min(max(top, float(np.nanmax(data["F"]))) * 1.1, 0.999)
    if getattr(getattr(model, "dist", None), "name", "") == "Exponential":
        # The four highest that fit: on this paper the low ones crowd together at the foot.
        foot, ticks = 0.0, [p for p in _TICKS if p <= top][-4:]
    else:  # nought is off the foot of any other paper
        foot = max(min(float(ff[0]), float(np.nanmin(data["F"]))) / 3, 1e-4)
        ticks = [p for p in _TICKS if foot <= p <= top]
    marks = [at / 4, at / 2, at, 2 * at] if log else [at / 2, at, 1.5 * at, 2 * at]
    return {
        **data, "x_model": grid, "cdf": ff, "cbs": band,
        "x_scale_min": start, "x_scale_max": 2 * at,
        "x_ticks": marks, "x_ticks_labels": [f"{float(f'{m:.4g}'):.12g}" for m in marks],
        "y_scale_min": foot, "y_scale_max": top,
        "y_ticks": ticks, "y_ticks_labels": [f"{100 * p:.3g}%" for p in ticks],
    }


def _shape_plot(model, dist, heuristic: str = "Nelson-Aalen", paper_params=None) -> dict:
    """Shape SurPyval's plot data into Plotly-ready (already-linearised) arrays.

    Both axes are transformed with the distribution's own probability-paper
    functions, so the frontend draws on plain linear axes.

    ``paper_params`` overrides the parameters handed to those transforms. It
    exists for mixtures, whose ``params`` is a 2-D (components x parameters)
    array — unpacking that gives a transform a whole row where it expects a
    scalar (Gamma reads ``params[0]`` as its shape). The paper is only a choice
    of axes, so one component's parameters define it perfectly well.
    """
    data = plot_data(model, heuristic)
    params = model.params if paper_params is None else paper_params

    def ty(p):
        p = np.clip(np.asarray(p, dtype=float), _EPS, 1 - _EPS)
        if dist is ExpoWeibull:
            return _expo_weibull_paper_y(p, params[-1])
        return dist.mpp_y_transform(p, *params)

    def tx(x):
        return dist.mpp_x_transform(np.asarray(x, dtype=float))

    scatter_x = tx(data["x_"])
    scatter_y = ty(data["F"])
    keep = failure_positions_mask(model, scatter_x.size, data)
    scatter_x, scatter_y = scatter_x[keep], scatter_y[keep]

    line_x = tx(data["x_model"])
    line_y = ty(data["cdf"])

    # A mixture fit has no covariance matrix, so SurPyval returns no bounds
    # column pair — draw the fit without a confidence band rather than failing.
    bounds = np.asarray(data.get("cbs"), dtype=float) if data.get("cbs") is not None else None
    has_bounds = bounds is not None and bounds.ndim == 2 and bounds.shape[1] >= 2
    lower = ty(bounds[:, 0]) if has_bounds else None
    upper = ty(bounds[:, 1]) if has_bounds else None

    x_ticks = tx(data["x_ticks"])
    y_ticks = ty(np.asarray(data["y_ticks"], dtype=float))

    x_range = [
        float(tx(np.array([data["x_scale_min"]]))[0]),
        float(tx(np.array([data["x_scale_max"]]))[0]),
    ]
    y_range = [
        float(ty(np.array([data["y_scale_min"]]))[0]),
        float(ty(np.array([data["y_scale_max"]]))[0]),
    ]

    return {
        "scatter": {"x": scatter_x.tolist(), "y": scatter_y.tolist()},
        "empirical": _empirical_points(model, data, keep, heuristic),
        "running": _running_points(model, data, tx),
        "line": {"x": line_x.tolist(), "y": line_y.tolist()},
        "bounds": None if not has_bounds else {
            "x": line_x.tolist(),
            "lower": lower.tolist(),
            "upper": upper.tolist(),
            "level": levels.LEVEL,  # two-sided
        },
        "x_range": x_range,
        "y_range": y_range,
        "x_ticks": {"vals": x_ticks.tolist(), "labels": list(data["x_ticks_labels"])},
        "y_ticks": {
            "vals": y_ticks.tolist(),
            "labels": list(data["y_ticks_labels"]),
        },
    }


# The reliability functions exposed in the calculator tab, with display labels.
FUNCTIONS = [
    {"id": "sf", "label": "Survival / reliability, R(t)"},
    {"id": "ff", "label": "Unreliability / CDF, F(t)"},
    {"id": "hf", "label": "Hazard rate, h(t)"},
    {"id": "Hf", "label": "Cumulative hazard, H(t)"},
    {"id": "df", "label": "Density, f(t)"},
]


#: SurPyval's warning (0.25) for an additive-hazards model asked about points
#: outside its support, where it returns nan.
_OUTSIDE_SUPPORT = "outside the model's support"


def _eval_functions(model, grid, Z=None) -> dict:
    """Evaluate sf/ff/hf/Hf/df over ``grid`` (optionally at covariates ``Z``).

    Additive-hazards models allow the hazard — and thus the cumulative hazard —
    to go negative, which would make sf = exp(-H) exceed 1 (an impossible
    reliability). Since SurPyval 0.25 those points are outside the model's
    support and come back ``nan`` with a warning (they used to come back as
    sf > 1). We don't clamp either: we flag it with ``curves["warning"]`` so
    the calculator can show it, and leave the points out (or, from a model
    that still returns them, the out-of-range values).
    """
    grid = np.asarray(grid, dtype=float)
    curves = {"x": grid.tolist()}
    raw = {}
    outside = False
    # A non-parametric estimate's hf and df are the jumps at its steps (a share per step), not a rate
    # per unit time: shown or exported as a rate they read ~1,000 times too large on a 1,000 h step
    # (ANA-NRP-04). They are left out, as a model with no hazard's are.
    from backend import np_life

    per_step = np_life.is_nonparametric(model)
    for fn in ("sf", "ff", "hf", "Hf", "df"):
        func = None if per_step and fn in ("hf", "df") else getattr(model, fn, None)
        if func is None:
            # Buckley-James has no hazard or density (#179): those are absent.
            curves[fn] = None
            continue
        with np.errstate(all="ignore"), collect_warnings(RuntimeWarning) as caught:
            y = np.asarray(func(grid) if Z is None else func(grid, Z), dtype=float)
        outside = outside or any(_OUTSIDE_SUPPORT in str(w.message) for w in caught)
        raw[fn] = y
        # JSON can't carry inf/nan; null them so the frontend skips those points.
        curves[fn] = [None if not np.isfinite(v) else float(v) for v in y]

    Hf, sf = raw["Hf"], raw["sf"]
    negative_hazard = outside or bool(
        (np.isfinite(Hf) & (Hf < -1e-9)).any() or (np.isfinite(sf) & (sf > 1.0 + 1e-6)).any()
    )
    if negative_hazard:
        curves["warning"] = (
            "The cumulative hazard would go negative here, so the reliability would "
            "rise above 1 — which is impossible. This additive-hazards fit isn't a "
            "distribution at these covariate values, and those points aren't shown; "
            "try a proportional-hazards (…_ph / cox_ph) or accelerated-failure-time "
            "(…_aft) model instead."
        )
    return curves


def _function_curves(model, points: int = 300) -> dict:
    """Evaluate sf/ff/hf/Hf/df over a grid from 0 to the 99th quantile."""
    try:
        hi = float(model.qf(0.99))
    except Exception:
        left_out("fitting.curves._function_curves")
        hi = None
    lfp = float(getattr(model, "lfp_p", 1.0) or 1.0)
    if (hi is None or not np.isfinite(hi)) and lfp < 1.0:
        # A limited failure population never reaches F = 0.99 (only lfp_p
        # ever fails): span 99% of the failures that do happen. Without
        # this a params-only LFP model (no data to fall back on) failed.
        try:
            hi = float(model.qf(0.99 * lfp))
        except Exception:
            left_out("fitting.curves._function_curves#2")
            hi = None
    if (hi is None or not np.isfinite(hi) or hi <= 0) and getattr(model, "data", None) is None:
        hi = 1.0
    if hi is None or not np.isfinite(hi) or hi <= 0:
        # Fall back to the data range if the quantile is unavailable.
        xd = np.asarray(model.data["x"], dtype=float)
        xd = xd[np.isfinite(xd)]
        hi = float(xd.max()) * 1.5 if xd.size else 1.0
    return _eval_functions(model, np.linspace(0.0, hi, points))
