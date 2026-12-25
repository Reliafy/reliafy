"""What every strategy tool shares: the error, numbers written for a sentence,
a model rebuilt from its saved parameters, and its parameters' bounds.
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

from backend.fitting import DISTRIBUTIONS, FitError, param_values, surpyval_extras
from backend.optional import left_out


_GRID_POINTS = 200
_EPS = 1e-12
_TRAPZ = getattr(np, "trapezoid", None) or np.trapz


class StrategyError(ValueError):
    """Raised when a strategy tool can't be run with the given inputs."""


def _clean(arr) -> list:
    out = []
    for v in np.atleast_1d(np.asarray(arr, dtype=float)):
        out.append(float(v) if np.isfinite(v) else None)
    return out


def fmt_num(value) -> str:
    """A number for a sentence: 3 significant figures, with thousands
    separators for everyday magnitudes (whole units from 1,000) and scientific
    notation for very small or large ones — never rounded to "0" as a fixed
    ``,.0f`` would ("check about every 0 hours")."""
    v = float(value)
    if not np.isfinite(v) or v == 0:
        return f"{v:g}"
    if abs(v) < 1e-3 or abs(v) >= 1e9:
        return f"{v:.3g}"
    if abs(float(f"{v:.3g}")) >= 1000:
        return f"{v:,.0f}"
    return f"{v:.3g}"


def fmt_about(value) -> str:
    """An interval for a list row, rounded as the result page shows it (3 significant figures) before it's
    written: "15,600 hours", not the "15,636" ``fmt_num`` gives beside the page's "15,600"."""
    return fmt_num(float(f"{float(value):.3g}"))


def fmt_needed(value) -> str:
    """A test time that has to be run, for a list row: 4 significant figures, rounded up, as the result page
    shows it (``REQUIRED`` in DemoTestResult.jsx). A test run a little short of it doesn't show the target."""
    v = float(value)
    if not 1e-3 <= v < 1e7:
        return fmt_num(v)
    places = 3 - math.floor(math.log10(v))
    x = v * 10.0**places
    near = round(x)
    up = (near if abs(x - near) < 1e-9 * x else math.ceil(x)) / 10.0**places
    text = f"{up:,.{max(places, 0)}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _plain(value: float, sig: int = 3) -> str:
    """A number in plain figures at any size, never scientific notation: 2.01e-7 → "0.000000201",
    50000 → "50,000"."""
    v = float(value)
    if not np.isfinite(v) or v == 0:
        return f"{v:g}"
    digits = max(0, sig - 1 - int(math.floor(math.log10(abs(v)))))
    text = f"{round(v, digits):,.{digits}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _scalar(value) -> Optional[float]:
    try:
        v = float(np.atleast_1d(value)[0])
        return v if np.isfinite(v) else None
    except Exception:
        left_out("strategy._scalar")
        return None


def _life_metrics(model) -> dict:
    """B10 / median / MTTF for a fitted model (the numbers engineers quote)."""
    metrics = {"b10": None, "median": None, "mttf": None}
    try:
        metrics["b10"] = _scalar(model.qf(0.10))
    except Exception:
        left_out("strategy._life_metrics")
        pass
    try:
        metrics["median"] = _scalar(model.qf(0.50))
    except Exception:
        left_out("strategy._life_metrics#2")
        pass
    try:
        metrics["mttf"] = _scalar(model.mean())
    except Exception:
        left_out("strategy._life_metrics#3")
        pass
    return metrics


def _model_from_params(distribution_id: str, params: list, extras: dict | None = None):
    entry = DISTRIBUTIONS.get(distribution_id)
    if entry is None:
        raise StrategyError(
            f"'{distribution_id}' isn't a supported parametric distribution."
        )
    dist = entry["dist"]
    if not params:
        raise StrategyError("The model is missing its parameters.")
    try:
        # By SurPyval name; an unrecognised name is refused, never read by position.
        values = param_values(distribution_id, params)
    except FitError as exc:
        raise StrategyError(str(exc)) from None
    # Extra fitted quantities from fit options (offset gamma, LFP p, ZI f0)
    # rebuild the model exactly as it was fitted (LFP p is SurPyval's lfp_p).
    try:
        return dist.from_params(values, **surpyval_extras(extras)), entry["name"]
    except Exception as exc:
        raise StrategyError(str(exc)) from exc

#: The confidence level of the bounds a fitted model's parameters carry.
_PARAM_BOUNDS_LEVEL = 0.90  # two-sided, the app's rule (backend.levels); saved fits are read at it


def _param_bounds(param) -> Optional[tuple[float, float]]:
    """The confidence bounds a parameter carries (``ci: [lower, upper]``), or
    None when it has none that can be used. Bounds are only ever read, never
    made up: a parameter that was typed in has none."""
    if not isinstance(param, dict):
        return None
    ci = param.get("ci")
    if not isinstance(ci, (list, tuple)) or len(ci) != 2:
        return None
    try:
        lower, upper, value = float(ci[0]), float(ci[1]), float(param["value"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (np.isfinite(lower) and np.isfinite(upper) and lower < upper):
        return None
    if not lower <= value <= upper:
        return None
    return lower, upper
