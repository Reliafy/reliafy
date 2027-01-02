"""Which pairs of parameter values fit the data? The log-likelihood of a
two-parameter fit over a grid of its two parameters, with the 90% joint
confidence region marked.

The region is every pair whose log-likelihood is within
``chi2(2, 0.90) / 2 = -ln(0.10) = 2.303`` of the maximum: the pairs a
likelihood-ratio test at the 10% level does not reject. Its boundary is
SurPyval's (:meth:`Parametric.likelihood_contour`, found along rays from the
estimate, with each parameter's extremes exact). The grid around it is the
same log-likelihood (the distribution's own, as the fit maximised it)
evaluated at each pair, shown relative to the maximum, so the region's
boundary is the contour at -2.303.

The 90% here is joint: the two parameters together. Each parameter's own
bounds on Model characteristics are one at a time, so the region reaches a
little past them. Worked out on asking (the Diagnostics tab, ``get model``
with ``contour``), never stored with the model.
"""

from __future__ import annotations

import math
from typing import Any, Optional

import numpy as np

from backend.errors import log_internal, user_facing
from backend.warn_capture import ignore_warnings

LEVEL = 0.90
ALPHA = 1 - LEVEL
#: The deviance at the region's edge: chi-squared with 2 degrees of freedom at 90%.
CRITICAL = float(-2.0 * math.log(ALPHA))
#: The log-likelihood drop (from the maximum) at the region's edge.
CUT = CRITICAL / 2.0
GRID = 31
RAYS = 48
#: The contours drawn besides the region's edge: the log-likelihood this far below its maximum.
LINES = (-0.5, -1.0, -4.0, -8.0)
#: How far the grid reaches past the region, as a fraction of the region's width each side.
PAD = 0.5

METHOD = (f"Log-likelihood over the two parameters, relative to its maximum. The 90% joint region is every pair "
          f"within {CUT:.3f} of the maximum (likelihood ratio: chi-squared, 2 degrees of freedom, "
          f"{CRITICAL:.3f}). Joint: the two parameters together, so it reaches past each parameter's own "
          f"one-at-a-time bounds.")
NOT_TWO = "The contour is for a single distribution with two fitted parameters."


def _sig(v: float, digits: int = 5) -> Optional[float]:
    if v is None or not math.isfinite(v):
        return None
    return float(f"{v:.{digits}g}")


def _refusal(reason: str) -> dict[str, Any]:
    return {"available": False, "reason": reason, "level": LEVEL}


def _grid_axis(lo: float, hi: float, est: float) -> np.ndarray:
    width = hi - lo
    if not (math.isfinite(width) and width > 0):
        width = abs(est) * 0.5 or 1.0
    start, stop = lo - PAD * width, hi + PAD * width
    if lo > 0:  # a positive parameter: the grid stays positive
        start = max(start, lo * 0.25)
    return np.linspace(start, stop, GRID)


def contour(model: Any) -> dict[str, Any]:
    """The contour of a fitted SurPyval distribution: ``{"available": True, "distribution", "params" (the two
    names: x then y), "estimate", "log_likelihood" (the maximum), "level", "critical_value", "cut" (the
    relative log-likelihood at the region's edge, -2.303), "x", "y" (the grid's values), "z" (rows by y:
    the log-likelihood minus its maximum, None where it can't be computed), "region": {"x", "y"} (its
    boundary, SurPyval's), "bounds" (each parameter's least and greatest value in the region), "method"}``;
    or ``{"available": False, "reason"}`` saying why there's none."""
    if model is None or not hasattr(model, "likelihood_contour") or getattr(model, "data", None) is None:
        return _refusal("This model has no data to draw the likelihood from: refit it to see the contour.")
    names = list(getattr(getattr(model, "dist", None), "parameter_names", []) or [])
    if len(names) < 2:
        return _refusal(NOT_TWO)
    try:
        with ignore_warnings():
            region = model.likelihood_contour(alpha_ci=ALPHA, n_points=RAYS)
    except (ValueError, TypeError, AttributeError, NotImplementedError) as exc:
        if not user_facing(exc):  # a fault of ours, not a refusal: its text is for the log
            log_internal(exc, "likelihood contour")
            return _refusal(NOT_TWO)
        return _refusal(f"{NOT_TWO} {exc}".strip())
    pts = np.asarray(region.points, dtype=float)
    bounds = np.asarray(region.bounds, dtype=float)
    if not region.closed or not np.all(np.isfinite(bounds)) or not np.all(np.isfinite(pts)):
        return _refusal("The 90% joint region runs on to the edge of the parameters' space, so it has no closed "
                        "contour. Each parameter's own bounds are on Model characteristics.")
    free = [names.index(p) for p in region.params]
    params = np.asarray(model.params, dtype=float)
    gamma = float(getattr(model, "gamma", 0.0) or 0.0)
    f0 = float(getattr(model, "f0", 0.0) or 0.0)
    p = float(getattr(model, "lfp_p", 1.0) or 1.0)
    neg_ll = model.dist._neg_ll_func
    surv = model.surv_data
    ll_max = float(region.log_likelihood)
    xs = _grid_axis(bounds[0, 0], bounds[0, 1], params[free[0]])
    ys = _grid_axis(bounds[1, 0], bounds[1, 1], params[free[1]])
    z: list[list[Optional[float]]] = []
    theta = params.copy()
    with np.errstate(all="ignore"), ignore_warnings():
        for yv in ys:
            row: list[Optional[float]] = []
            for xv in xs:
                theta[free[0]], theta[free[1]] = xv, yv
                try:
                    v = -float(neg_ll(surv, *theta, gamma, f0, p)) - ll_max
                except (ValueError, FloatingPointError, ZeroDivisionError, OverflowError):
                    v = float("nan")
                row.append(_sig(v, 4))
            z.append(row)
    est = params[free]
    return {
        **_lines(xs, ys, z),
        "available": True,
        "distribution": str(region.distribution),
        "params": list(region.params),
        "estimate": [_sig(v, 6) for v in est],
        "log_likelihood": _sig(ll_max, 8),
        "level": LEVEL,
        "critical_value": round(CRITICAL, 4),
        "cut": -round(CUT, 4),
        "x": [_sig(v) for v in xs],
        "y": [_sig(v) for v in ys],
        "z": z,
        "region": {"x": [_sig(v) for v in pts[:, 0]] + [_sig(pts[0, 0])],
                   "y": [_sig(v) for v in pts[:, 1]] + [_sig(pts[0, 1])]},
        "bounds": [[_sig(v) for v in b] for b in bounds],
        "method": METHOD,
    }


def _lines(xs: np.ndarray, ys: np.ndarray, z: list) -> dict[str, Any]:
    """``{"lines": [{"level", "x", "y"}]}``: the grid's contours at each of ``LINES`` (relative
    log-likelihood), each as one polyline with ``None`` between its pieces, for a chart that draws lines
    only. Empty when contourpy (matplotlib's) isn't there."""
    try:
        import contourpy
    except ImportError:  # pragma: no cover - matplotlib brings it
        return {"lines": []}
    grid = np.array([[np.nan if v is None else v for v in row] for row in z], dtype=float)
    gen = contourpy.contour_generator(xs, ys, grid, line_type=contourpy.LineType.Separate)
    out = []
    for level in LINES:
        lx: list[Optional[float]] = []
        ly: list[Optional[float]] = []
        for seg in gen.lines(level):
            if lx:
                lx.append(None)
                ly.append(None)
            lx += [_sig(v) for v in seg[:, 0]]
            ly += [_sig(v) for v in seg[:, 1]]
        if lx:
            out.append({"level": level, "x": lx, "y": ly})
    return {"lines": out}


def brief(out: dict[str, Any]) -> dict[str, Any]:
    """The contour for ``get model``: the region's boundary (thinned to every other point), its bounds and
    the method, without the grid (which only the chart needs)."""
    if not out.get("available"):
        return out
    keep = {k: out[k] for k in ("available", "distribution", "params", "estimate", "log_likelihood", "level",
                                "critical_value", "bounds", "method")}
    keep["region"] = {"x": out["region"]["x"][::2], "y": out["region"]["y"][::2]}
    return keep
