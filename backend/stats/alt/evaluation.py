"""Evaluating a fitted accelerated-life model at a use stress: reliability functions, B-lives,
acceleration factors and the life lines."""

from __future__ import annotations

from typing import Optional

import numpy as np

from backend import levels as rule
from backend.errors import client_message
from backend.fitting import FitError, _eval_functions, _json_safe
from backend.stats.alt.bounds import (
    _grid_extent,
    _invert_ff,
    _mission_time,
    _quantiles,
    _use_row,
    activation_energy,
    life_lines,
    mean_at_use,
    tested_lives,
    use_level_bounds,
)
from backend.stats.alt.models import _characteristic_life
from backend.stats.alt.plots import _unique_rows


def evaluate(
    model,
    use_stress: list,
    life_model_id: str,
    ref_stress: Optional[list] = None,
    points: int = 300,
    *,
    mission_time: Optional[float] = None,
    confidence: float = rule.LEVEL,
    bounds_method: Optional[str] = "wald",
    tested=None,
) -> dict:
    """Reliability at a *use-level* stress: sf/ff/hf/… over a time grid, key
    metrics, the extrapolated characteristic life, and — when a reference (test)
    stress is given — the acceleration factor between them. ``mission_time``
    adds the reliability over that mission. With ``bounds_method`` (Wald by
    default, instant; None for none) it carries the confidence bounds of
    :func:`use_level_bounds` too (#231). ``tested`` (the tested levels'
    stress rows; the model's own data when it has them) adds ``life_lines``:
    the life-stress line along each stress from the tested range to the use
    stress, the other stress held at its use value (:func:`life_lines`).
    """
    Zuse = _use_row(use_stress, life_model_id)
    if mission_time is not None:
        mission_time = _mission_time(mission_time)

    life_use = float(_characteristic_life(model, Zuse)[0])
    # A fine grid at the use stress, extended until failure is (nearly)
    # certain: it backs up the B-lives where SurPyval's quantile function
    # (qf, 0.23) gives none.
    hi = _grid_extent(model, Zuse, life_use, target=0.9999)
    fine = np.linspace(0.0, hi, 4000)
    Zfine = np.repeat(Zuse, fine.size, axis=0)
    with np.errstate(all="ignore"):
        ff_fine = np.clip(np.nan_to_num(np.asarray(model.ff(fine, Zfine), dtype=float), nan=0.0), 0.0, 1.0)

    # Curves for the calculator over a display grid to the 0.999 life.
    hi_disp = _grid_extent(model, Zuse, life_use, target=0.999)
    grid = np.linspace(0.0, hi_disp, points)
    curves = _eval_functions(model, grid, np.repeat(Zuse, grid.size, axis=0))

    # The mean life is SurPyval's (``mean``), with its two-sided interval
    # (``mean_cb``); None where it is infinite.
    mean = mean_at_use(model, Zuse, confidence)
    metrics = {
        "characteristic_life": life_use if np.isfinite(life_use) else None,
        "mean_life": mean["value"] if mean else None,
    }
    exact_q = _quantiles(model, Zuse, [0.5, 0.1, 0.01])
    for q, key, v in zip((0.5, 0.1, 0.01), ("b50", "b10", "b1"), exact_q):
        metrics[key] = v if v is not None else _invert_ff(fine, ff_fine, q)
    if mission_time is not None:
        with np.errstate(all="ignore"):
            r = float(np.asarray(model.sf(np.array([mission_time]), Zuse), dtype=float).ravel()[0])
        metrics["mission_time"] = mission_time
        metrics["mission_reliability"] = r if np.isfinite(r) else None

    af = None
    if ref_stress is not None:
        Zref = np.atleast_2d(np.asarray(ref_stress, dtype=float))
        life_ref = float(_characteristic_life(model, Zref)[0])
        if np.isfinite(life_ref) and life_ref > 0 and np.isfinite(life_use):
            af = {"ref_stress": [float(v) for v in Zref.ravel()],
                  "value": life_use / life_ref}

    out = {
        "use_stress": [float(v) for v in Zuse.ravel()],
        "curves": curves,
        "metrics": metrics,
        "acceleration_factor": af,
        "t_max": float(hi_disp),
        "mean_life": mean,
        "activation_energy": activation_energy(model),
    }
    if tested is None and getattr(model, "data", None) is not None:
        tested = getattr(model.data, "Z", None)
    if tested is not None and len(tested):
        out["life_lines"] = life_lines(model, Zuse, tested)
        uniq, _ = _unique_rows(np.atleast_2d(np.asarray(tested, dtype=float)))
        out["tested_lives"] = tested_lives(model, uniq.tolist())
    if bounds_method is not None:
        try:
            out["bounds"] = use_level_bounds(
                model, use_stress, life_model_id, method=bounds_method, confidence=confidence,
                mission_time=mission_time, t_max=hi_disp)
        except FitError as exc:
            out["bounds"] = None
            out["bounds_note"] = client_message(exc)
    return _json_safe(out)
