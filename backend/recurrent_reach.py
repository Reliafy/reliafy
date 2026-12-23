"""A repairable model's MTBF against time, and when it gets to a target: how long a test, or how many trials, it
takes.

The inverse of the Calculator's MTBF at a time, in closed form for every minimal-repair model, with ranges from
the same parameter draws the other forecasts use (:func:`backend.recurrent_forecast.param_draws`), so where nearly
every draw shows growth the curve's range meets the target where the time's own range ends.
"""

from __future__ import annotations

import numpy as np
from scipy.special import lambertw

from backend import levels
from backend.fitting import FitError, _json_safe
from backend.recurrent_forecast import nhpp_id, param_draws
from backend.warn_capture import ignore_warnings

#: Points on the MTBF curve.
POINTS = 120


def _second(P: np.ndarray) -> np.ndarray:
    return P[:, 1] if P.shape[1] > 1 else np.full(len(P), np.nan)


def _rates(model_id: str, P: np.ndarray, t: np.ndarray) -> np.ndarray:
    """``(rows, len(t))``: the failure rate at each time for each row of parameters."""
    a, b, t = P[:, :1], _second(P)[:, None], np.asarray(t, dtype=float)[None, :]
    with np.errstate(all="ignore"):
        if model_id == "crow_amsaa":
            return b / a * (t / a) ** (b - 1)
        if model_id == "duane":  # MCF(t) = b·t^a
            return a * b * t ** (a - 1)
        if model_id == "cox_lewis":
            return np.exp(a + b * t)
        if model_id == "goel_okumoto":
            return a * b * np.exp(-b * t)
        if model_id == "musa_okumoto":
            return a / (1 + a * b * t)
        if model_id == "yamada_delayed_s":
            return a * b * b * t * np.exp(-b * t)
        if model_id == "inflection_s":
            u = np.exp(-b * t)
            return a * b * (1 + P[:, 2:3]) * u / (1 + P[:, 2:3] * u) ** 2
    if model_id == "hpp":
        return np.broadcast_to(a, (len(P), t.shape[1])).astype(float)
    raise FitError(NOT_THIS_MODEL)


NOT_THIS_MODEL = ("An MTBF against time is worked out for the minimal-repair models; this model's failure rate depends "
                  "on more than the time.")


def _times(model_id: str, P: np.ndarray, rate: float) -> tuple[np.ndarray, np.ndarray]:
    """``(t, falling)`` for each row of parameters: when the failure rate gets to ``rate`` for good, and whether
    the rate is falling there (the MTBF rising). Below 0: it is past it from the start. nan: it never gets there."""
    a, b = P[:, 0], _second(P)
    falling: np.ndarray = np.ones(len(P), dtype=bool)
    with ignore_warnings(), np.errstate(all="ignore"):
        if model_id == "crow_amsaa":  # (b/a)(t/a)^(b−1); a shape of 1 is a constant rate
            return a * (rate * a / b) ** (1.0 / (b - 1.0)), b < 1
        if model_id == "duane":
            return (rate / (a * b)) ** (1.0 / (a - 1.0)), a < 1
        if model_id == "cox_lewis":
            return (np.log(rate) - a) / b, b < 0
        if model_id == "goel_okumoto":
            return np.log(a * b / rate) / b, falling
        if model_id == "musa_okumoto":
            return (a / rate - 1.0) / (a * b), falling
        if model_id == "yamada_delayed_s":  # it rises and then falls: the later crossing
            w = np.real(lambertw(-np.minimum(rate / (a * b), 1 / np.e), k=-1))
            return np.where(rate >= a * b / np.e, -1.0, -w / b), falling
        if model_id == "inflection_s":  # a quadratic in u = exp(−b·t): the smaller u is the later time
            psi = P[:, 2]
            q = 2 * rate * psi - a * b * (1 + psi)
            root = np.sqrt(q * q - 4 * rate * rate * psi * psi)
            u = 2 * rate / (-q + root)
            return np.where(np.isfinite(root), -np.log(u) / b, -1.0), falling
    raise FitError(NOT_THIS_MODEL)


def _reach(model_id: str, P0: np.ndarray, P: np.ndarray | None, target: float, end: float | None) -> dict:
    """When the MTBF gets to ``target`` (see :func:`mtbf_target`)."""
    out: dict = {"target": target, "at": None, "ci": None}
    rate = 1.0 / target
    if model_id == "hpp":
        out["reason"] = f"A constant failure rate: its MTBF is {1.0 / float(P0[0, 0]):.4g} at every time."
        return out
    t, falling = _times(model_id, P0, rate)
    if not np.isfinite(t[0]):
        out["reason"] = "This model's MTBF never gets there."
        return out
    at = max(float(t[0]), 0.0)
    out |= {"at": at, "rising": bool(falling[0])}
    if P is not None:
        drawn, down = _times(model_id, P, rate)
        # A draw whose MTBF goes the other way never gets there.
        drawn = np.sort(np.where((down == falling[0]) & np.isfinite(drawn), np.maximum(drawn, 0.0), np.inf))
        lo, hi = (float(drawn[round(q * (len(drawn) - 1))]) for q in (levels.Q_LOW, levels.Q_HIGH))
        out["ci"] = [lo if np.isfinite(lo) else None, hi if np.isfinite(hi) else None]
    if end is not None:
        out["more"] = max(0.0, at - end)
        if out["ci"]:
            out["more_ci"] = [None if v is None else max(0.0, v - end) for v in out["ci"]]
    return out


def _positive(value, name: str) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise FitError(f"{name} must be a number.") from None
    if not np.isfinite(v) or v <= 0:
        raise FitError(f"{name} must be above 0.")
    return v


def mtbf_target(model, results: dict, target=None, until=None, at=None) -> dict:
    """The model's MTBF against time, with its range where the model was fitted to data, and with a ``target``
    MTBF ``reach``: ``at``, when it gets there (from the start), its two-sided range ``ci`` (no upper end when too
    many of the draws never get there), and ``more``, how much further that is than the end of the record;
    ``rising`` says whether the MTBF climbs to the target or falls to it, and ``at`` is None with a ``reason``
    where it never gets there. ``until``: how far the curve goes, else past the record and the target. ``at``: a
    time to give the MTBF at too (``mtbf_at``)."""
    model_id = nhpp_id(model)
    if model_id is None:
        raise FitError(NOT_THIS_MODEL)
    results = results or {}
    fitted = not results.get("from_params")
    drawn_to = ((results.get("mcf") or {}).get("fitted") or {}).get("x") or []
    end = results.get("end_of_observation") if fitted else (drawn_to[-1] if drawn_to else None)
    end = float(end) if end else None
    P0 = np.atleast_2d(np.asarray(model.params, dtype=float))
    P = param_draws(model) if fitted else None
    out: dict = {"level": levels.LEVEL, "end": end, "fitted": fitted}
    if target is not None:
        out["reach"] = _reach(model_id, P0, P, _positive(target, "The target MTBF"), end if fitted else None)
    if until is None:
        until = 1.15 * max(end or 0.0, (out.get("reach") or {}).get("at") or 0.0) or 1.0
    grid = np.linspace(0.0, _positive(until, "The curve's end"), POINTS + 1)[1:]
    with np.errstate(all="ignore"):
        curve: dict = {"t": grid.tolist(), "mtbf": (1 / _rates(model_id, P0, grid)[0]).tolist()}
        if end is not None:
            out["mtbf_at_end"] = float(1 / _rates(model_id, P0, np.array([end]))[0, 0])
        if at is not None:
            out["mtbf_at"] = float(1 / _rates(model_id, P0, np.array([_positive(at, "The time")]))[0, 0])
        if P is not None:
            lo, hi = np.nanquantile(1 / _rates(model_id, P, grid), [levels.Q_LOW, levels.Q_HIGH], axis=0)
            curve |= {"lower": lo.tolist(), "upper": hi.tolist()}
            out["method"] = f"Ranges: the middle 90% of {len(P):,} draws of the fit's parameters."
    out["curve"] = curve
    return _json_safe(out)
