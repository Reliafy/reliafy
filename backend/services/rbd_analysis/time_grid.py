"""The time axis of a reliability analysis: how far it runs, the default evaluation time, and
the system's reliability given it has survived to an age.
"""

from __future__ import annotations

from typing import Optional

import numpy as np

from repyability.utils.wrappers import conditional_survival

from backend.services.rbd_analysis.common import AnalysisError, AsOfNow, _GRID_POINTS
from backend.services.rbd_analysis.block_models import _is_joint_node
from backend.optional import left_out


def _joint_hi(node) -> Optional[float]:
    """A condition-based block's time bound, from now: the time by which it
    has failed with probability 0.99, or, when its survival levels off above
    0.01, ten Weibull scales on (as SurPyval's own default grid for a
    prediction does), so the curve shows it levelling off."""
    try:
        v = float(np.asarray(node.qf(0.99)).item())
    except Exception:  # noqa: BLE001
        left_out("rbd_analysis.time_grid._joint_hi")
        v = np.nan
    if np.isfinite(v) and v > 0:
        return v
    # Levels off: far enough out to show the plateau.
    try:
        jm = node.model
        return 10.0 * float(jm.params[jm.parameter_names.index("alpha")])
    except Exception:  # noqa: BLE001
        left_out("rbd_analysis.time_grid._joint_hi#2")
        return None


def _model_hi(model) -> Optional[float]:
    """A sensible upper time bound for a single node's reliability."""
    if isinstance(model, AsOfNow):
        hi = _model_hi(model.model)
        return model.s + hi if hi else None
    if _is_joint_node(model):
        return _joint_hi(model)
    hi = getattr(model, "_hi", None)
    if hi:
        return float(hi)
    qf = getattr(model, "qf", None)
    if callable(qf):
        try:
            v = float(np.asarray(qf(0.99)).item())
            if np.isfinite(v) and v > 0:
                return v
        except Exception:
            left_out("rbd_analysis.time_grid._model_hi")
            pass
    mean = getattr(model, "mean", None)
    if callable(mean):
        try:
            v = float(mean())
            if np.isfinite(v) and v > 0:
                return v * 3.0
        except Exception:
            left_out("rbd_analysis.time_grid._model_hi#2")
            pass
    return None


def _remaining_hi(model, age: float) -> Optional[float]:
    """A sensible upper bound for a block's *remaining* life at ``age``: the
    time from now its conditional reliability R(age + t) / R(age) falls to 1%.
    Shorter than the from-new bound for a worn block; longer for one whose
    hazard falls with age. None when the model can't say (the caller then
    uses the from-new bound)."""
    try:
        r_age = float(np.asarray(model.sf(age)).item())
        if not (0.0 < r_age <= 1.0):
            return None
        v = float(np.asarray(model.qf(1.0 - 0.01 * r_age)).item()) - float(age)
    except Exception:  # noqa: BLE001 - no sf/qf (a sub-system, say)
        left_out("rbd_analysis.time_grid._remaining_hi")
        return None
    return v if np.isfinite(v) and v > 0 else None


# The reliability the default evaluation time is found at.
DEFAULT_EVALUATION_RELIABILITY = 0.9


def parse_evaluate_at(value) -> Optional[float]:
    """The time the importance measures are asked for at, or None for the
    default. Raises :class:`AnalysisError`."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AnalysisError(f"The time to evaluate at must be a positive number; got {value!r}.")
    v = float(value)
    if not (np.isfinite(v) and v > 0.0):
        raise AnalysisError(f"The time to evaluate at must be a positive number; got {value!r}.")
    return v


def with_answer_time(grid: np.ndarray, asked_at: Optional[float]) -> tuple[np.ndarray, Optional[float]]:
    """``(grid, answer_time)``: the time the answer is given at (the one asked, else half the axis to
    4 significant figures, as the Calculator shows it) made a point of the grid, so the answer there
    is the exact value, not read between two points (or missing past a typed axis end)."""
    if asked_at is not None:
        return np.union1d(grid, [asked_at]), asked_at
    half = float(f"{float(grid[-1]) / 2.0:.4g}") if len(grid) else 0.0
    if not (np.isfinite(half) and half > 0):
        return grid, None
    return np.union1d(grid, [half]), half


def default_evaluation_time(system, grid, system_sf, s: float = 0.0, **sf_kwargs) -> tuple[float, str]:
    """The one time a diagram's read-outs default to — the importance
    measures, the common-cause comparison and the fault tree — and how it was
    chosen: ``(time, basis)``.

    It is the time the system reliability falls to 90%, solved exactly
    (``"reliability_90"``) so it doesn't move with the number of points on
    the time axis. When the reliability doesn't cross 90% on the axis (it
    starts below it as of now, or the axis ends first), it is the point on
    the axis where the reliability is closest to 90% (``"closest_to_90"``),
    or the middle of the axis when that point is a certain 0 or 1
    (``"axis_midpoint"``).
    """
    from scipy.optimize import brentq

    grid = np.asarray(grid, dtype=float)
    sf = np.asarray(system_sf, dtype=float)
    target = DEFAULT_EVALUATION_RELIABILITY
    if sf.size and np.isfinite(sf[0]) and sf[0] > target:
        below = np.nonzero(np.isfinite(sf) & (sf <= target))[0]
        if below.size:
            i = int(below[0])
            lo, hi = float(grid[i - 1]), float(grid[i])

            def gap(t):
                return float(_conditional_sf(system, np.array([float(t)]), s, **sf_kwargs)[0]) - target

            try:
                with np.errstate(all="ignore"):
                    g_lo, g_hi = gap(lo), gap(hi)
                    if g_hi == 0.0:
                        return hi, "reliability_90"
                    if g_lo > 0.0 > g_hi:
                        root = float(brentq(gap, lo, hi, xtol=1e-12 * max(hi, 1.0), rtol=1e-12))
                        if np.isfinite(root):
                            return root, "reliability_90"
            except Exception:  # noqa: BLE001 - fall back to the axis point below
                left_out("rbd_analysis.time_grid.default_evaluation_time")
                pass
    idx = int(np.argmin(np.abs(sf - target)))
    if not (0.0 < sf[idx] < 1.0):
        return float(grid[len(grid) // 2]), "axis_midpoint"
    return float(grid[idx]), "closest_to_90"


def _time_grid(reliabilities: dict, t_max: Optional[float] = None,
               ages: Optional[dict] = None) -> np.ndarray:
    """Time grid from 0 to ``t_max``. When ``t_max`` isn't given (or isn't
    positive) it is auto-derived from the nodes' own time scales — for a
    block given an age (As of now), its remaining life from that age."""
    if t_max is not None and np.isfinite(t_max) and t_max > 0:
        hi = float(t_max)
    else:
        ages = ages or {}

        def node_hi(nid, m):
            if nid in ages:
                return _remaining_hi(m, ages[nid]) or _model_hi(m)
            return _model_hi(m)

        his = [hi for nid, m in reliabilities.items() if (hi := node_hi(nid, m))]
        hi = max(his) if his else 1.0
    return np.linspace(0.0, hi, _GRID_POINTS)


def _system_horizon(rbd, ceiling: float, s: float = 0.0, **sf_kwargs) -> float:
    """An axis end sized to the *system*, not its longest-lived component.

    ``_time_grid`` bounds the axis by the nodes' own time scales, so one very
    reliable block (e.g. a pressure vessel at 1e-6/h) stretches it to millions
    of hours while the system is long dead — the curve becomes a cliff at the
    left edge and importances are read where everything has failed. Search a
    log-spaced grid up to that ceiling for where system reliability first falls
    to 1%, and end the axis a little beyond it. Falls back to the ceiling when
    the system never gets that low within it, or starts already failed.
    """
    if not (ceiling and np.isfinite(ceiling) and ceiling > 0):
        return ceiling
    probe = np.geomspace(ceiling * 1e-6, ceiling, 400)
    try:
        sf = _conditional_sf(rbd, probe, s, **sf_kwargs)
    except Exception:  # pragma: no cover - fall back to the component bound
        left_out("rbd_analysis.time_grid._system_horizon")
        return ceiling
    if not np.all(np.isfinite(sf)) or sf[0] < 0.01:
        return ceiling
    below = np.nonzero(sf <= 0.01)[0]
    if below.size == 0:
        return ceiling
    return float(min(ceiling, probe[below[0]] * 1.15))


def _conditional_sf(model, times, s: float = 0.0, **sf_kwargs) -> np.ndarray:
    """Survival of a model over ``times``, conditioned on having survived to
    ``s`` when ``s > 0``.

    The RBD (``rbd.cs``) and most node reliabilities — SurPyval
    distributions, the redundancy/PH adapters, standby nodes and nested RBDs —
    expose ``cs(x, X)``, so the conditional survival ``R(t | s)`` is delegated
    to that method. A model without one (a wear process, SurPyval's
    ``GammaProcessModel``/``WienerProcessModel``, whose life is the first
    passage to its limit) gets ``R(s + t) / R(s)`` from its ``sf``: the chance
    it lasts ``t`` more given it lasted to ``s``. With ``s == 0`` this is just
    ``R(t)``. ``sf_kwargs`` (e.g. ``working_nodes``/``broken_nodes``) are
    forwarded to the RBD's ``sf``/``cs`` — pass none for a plain node model.
    """
    times = np.atleast_1d(np.asarray(times, dtype=float))
    if not s or s <= 0:
        return np.asarray(model.sf(times, **sf_kwargs), dtype=float)
    if callable(getattr(model, "cs", None)):
        out = np.asarray(model.cs(times, float(s), **sf_kwargs), dtype=float)
    else:
        out = np.asarray(conditional_survival(model, times, float(s)), dtype=float)
    out = np.where(np.isfinite(out), out, 0.0)
    return np.clip(out, 0.0, 1.0)
