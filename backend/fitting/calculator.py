"""A stored fit evaluated at chosen points, with confidence bounds."""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from backend import exact_exponential, levels, life_bounds
from backend import regression_bands
from backend.warn_capture import ignore_warnings

from backend.fitting.common import FitError
from backend.fitting.store import _entry_for
from backend.fitting.curves import _eval_functions


def _custom_grid(grid, x_min=None, x_max=None) -> np.ndarray:
    """A grid over ``[x_min, x_max]`` at the stored grid's resolution, so the
    calculator can recompute the curves out to (or in to) a chosen x-axis limit.
    A ``None`` bound keeps the stored grid's end; an invalid range is ignored."""
    g = np.asarray(grid, dtype=float)
    if x_min is None and x_max is None:
        return g
    lo = float(x_min) if x_min is not None else float(g[0])
    hi = float(x_max) if x_max is not None else float(g[-1])
    if not (np.isfinite(lo) and np.isfinite(hi)) or hi <= lo:
        return g
    n = int(g.size) if g.size >= 2 else 300
    return np.linspace(lo, hi, n)


#: The most points ``at`` may ask for in one call (the calculator asks for one
#: or two: the time, and the age survived to).
MAX_AT_POINTS = 50


def _points_at(at) -> np.ndarray:
    """The exact times ``at`` (a number or a list) as an array, checked: the
    calculator's answer at the time typed, not read off the plotted grid."""
    values = at if isinstance(at, (list, tuple)) else [at]
    if not values or len(values) > MAX_AT_POINTS:
        raise FitError(f"Ask for between 1 and {MAX_AT_POINTS} times at once.")
    try:
        pts = np.asarray([float(v) for v in values], dtype=float)
    except (TypeError, ValueError):
        raise FitError("Each time must be a number.") from None
    if not np.isfinite(pts).all():
        raise FitError("Each time must be a finite number.")
    return pts


def evaluate(model_id: str, values: dict, x_min=None, x_max=None, *, owner: str | None = None, at=None) -> dict:
    """Re-evaluate the reliability functions at given covariate ``values``,
    optionally over a custom ``[x_min, x_max]`` grid — or, with ``at``, at
    exactly those times (the calculator's answer; the grid is only drawn).
    ``owner`` restricts the lookup to a model bound to that account (see
    :func:`bind_owner`)."""
    entry = _entry_for(model_id, owner)
    model, fields = entry["model"], entry["fields"]
    grid = _points_at(at) if at is not None else _custom_grid(entry["grid"], x_min, x_max)

    row = {}
    for f in fields:
        value = values.get(f["name"], f["default"])
        if f["type"] == "number":
            try:
                value = float(value)
            except (TypeError, ValueError):
                value = float(f["default"])
        else:
            value = str(value)
        row[f["name"]] = [value]

    df_row = pd.DataFrame(row) if row else None
    try:
        curves = _eval_functions(model, grid, df_row)
    except Exception as exc:
        raise FitError(str(exc) or f"{type(exc).__name__}") from exc
    return {"curves": curves}


# Reliability functions confidence bounds can be computed on, and the bound
# types SurPyval's ``cb`` accepts.
_CB_FUNCTIONS = {"sf", "ff", "hf", "Hf", "df"}
_CB_BOUNDS = {"two-sided", "lower", "upper"}


def confidence_bounds(
    model_id: str,
    on: str = "sf",
    alpha_ci: float = levels.ALPHA,
    bound: str = "two-sided",
    x_min=None,
    x_max=None,
    *,
    owner: str | None = None,
    values: Optional[dict] = None,
    at=None,
) -> dict:
    """Confidence bounds of a fitted model's ``on`` function over its grid,
    or with ``at`` at exactly those times (the calculator's answer).

    Wraps SurPyval's ``model.cb`` — configurable significance ``alpha_ci`` and
    ``bound`` (two-sided / lower / upper). Available for plain, discrete and
    non-parametric models, and for parametric regression models at the
    covariate ``values`` (#54; the fit's defaults for any left out); Cox PH
    has none. Two-sided returns both arrays; a one-sided bound returns just
    the relevant side (the other is ``None``).
    """
    if on not in _CB_FUNCTIONS:
        raise FitError(f"Can't compute confidence bounds on '{on}'.")
    if bound not in _CB_BOUNDS:
        raise FitError(f"Unknown bound '{bound}' — use two-sided, lower or upper.")
    if not 0.0 < alpha_ci < 1.0:
        raise FitError("Confidence level must be between 0% and 100% (exclusive).")

    entry = _entry_for(model_id, owner)
    model = entry["model"]
    grid = _points_at(at) if at is not None else _custom_grid(entry["grid"], x_min, x_max)
    regression = regression_bands.is_regression(entry)
    if regression and not regression_bands.has_bands(model):
        raise FitError(regression_bands.band_note(model))
    if not hasattr(model, "cb"):
        raise FitError("This model type doesn't provide confidence bounds.")

    try:
        with np.errstate(all="ignore"), ignore_warnings(RuntimeWarning):
            if regression:
                cb = regression_bands.band(model, entry["fields"], values, grid, on, alpha_ci, bound)
            elif life_bounds.is_bayesian(model):
                # A Bayesian update: the credible band (its cb refuses).
                cb = np.asarray(model.cri(grid, on=on, alpha_ci=alpha_ci, bound=bound), dtype=float)
            else:
                # A constant rate (Exponential) to failure and suspension times: the exact chi-square band.
                info = exact_exponential.life_data(model)
                cb = exact_exponential.band(info, grid, on, alpha_ci, bound) if info else None
                if cb is None:
                    cb = _cb_off_pinned_points(model, grid, on, alpha_ci, bound)
    except Exception as exc:
        raise FitError(str(exc) or f"{type(exc).__name__}") from exc

    def _col(a):
        return [None if not np.isfinite(v) else float(v) for v in np.asarray(a, dtype=float)]

    bounds_note = regression_bands.band_reason(model, entry["fields"], values, cb) if regression else None
    if bounds_note:  # a wrong band is worse than none: withhold all of it, and say why
        cb = np.full(cb.shape, np.nan)

    if cb.ndim == 2:  # two-sided → columns [lower, upper]
        lower, upper = _col(cb[:, 0]), _col(cb[:, 1])
    elif bound == "lower":
        lower, upper = _col(cb), None
    else:  # upper
        lower, upper = None, _col(cb)

    return {
        "x": grid.tolist(),
        "on": on,
        "alpha_ci": alpha_ci,
        "bound": bound,
        "lower": lower,
        "upper": upper,
        **({"bounds_note": bounds_note} if bounds_note else {}),
    }


def _cb_off_pinned_points(model, grid, on, alpha_ci, bound) -> np.ndarray:
    """``model.cb`` over ``grid``, leaving out the points where a parametric
    model's reliability is pinned at 1 or 0 (before a lifetime's support
    starts, at t = 0): its value there is certain, so the bound is the value
    itself. Asked there, SurPyval 0.23's Wald bound has a zero variance it
    calls undefined, and returns nan at every point of the call — a lognormal's
    calculator lost its whole band to the grid's t = 0."""
    if not hasattr(model, "dist"):
        return np.asarray(model.cb(grid, on=on, alpha_ci=alpha_ci, bound=bound), dtype=float)
    sf = np.asarray(model.sf(grid), dtype=float)
    free = np.isfinite(sf) & (sf > 0) & (sf < 1)
    if free.all() or not free.any():
        return np.asarray(model.cb(grid, on=on, alpha_ci=alpha_ci, bound=bound), dtype=float)
    inner = np.asarray(model.cb(grid[free], on=on, alpha_ci=alpha_ci, bound=bound), dtype=float)
    value = np.asarray(getattr(model, on)(grid[~free]), dtype=float)
    out = np.empty((grid.size, 2) if inner.ndim == 2 else grid.size, dtype=float)
    out[free] = inner
    out[~free] = value[:, None] if inner.ndim == 2 else value
    return out
