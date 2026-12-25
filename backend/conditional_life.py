"""Answers about a unit that has already survived to an age: the chance it
survives a further time (conditional reliability), and how much longer it
can be expected to last (mean remaining life), each with its bound.

Conditional reliability
-----------------------
A unit that has lasted ``given`` survives a further ``further`` with
probability ``R(given + further) / R(given) = exp(-dH)``, where
``dH = H(given + further) - H(given)`` is the cumulative hazard it has to
come through. The bound is put on ``log dH`` and mapped back, the same
"log-log" bound SurPyval's ``cb(on="sf")`` puts on ``R(t)`` (at
``given = 0`` the two agree exactly):

* a parametric fit by maximum likelihood: the delta method, with the
  gradient of ``dH`` in the fitted parameters taken numerically through
  SurPyval's public ``with_params`` and ``Hf``, and the fit's covariance
  (an offset is held at its estimate, as SurPyval's own Wald bounds do);
* a Kaplan-Meier estimate: Greenwood's variance of the log of the ratio,
  ``sum d / (r (r - d))`` over the failures between the two ages;
* a Nelson-Aalen or Fleming-Harrington estimate: the variance of the
  cumulative hazard's increase, ``sum d / r**2`` over the same failures.

Mean remaining life
-------------------
SurPyval's ``mrl`` and ``mrl_cb`` (the delta method on the log of the
mean remaining life). It is refused, with the reason, where it is infinite
(a limited failure population: some units never fail) or undefined (past
the end of the model's support, or a non-parametric estimate, which ends at
the last observation and so can't say how long the survivors last).

The bound follows the app's rule (:mod:`backend.levels`): a reliability and
a life get a one-sided lower bound by default, 90%.
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np
from scipy.stats import norm

from backend import exact_exponential, levels
from backend.life_bounds import (BOUNDS, CREDIBLE_NOTE, NOT_MLE_NOTE, _is_nonparametric, _no_bounds_reason,
                                 check_confidence, is_bayesian)
from backend.warn_capture import ignore_warnings
from backend.optional import left_out

MAX_POINTS = 50

REGRESSION_NOTE = ("No bound given a survived age: for a model with covariates the app bounds the "
                   "reliability from new only. The value is the model's.")
BAYES_NOTE = ("No bound given a survived age: a Bayesian update's credible interval is on the reliability "
              "from new only. The value is the model's.")
HR_NOTE = ("No bound given a survived age: SurPyval doesn't bound a model adjusted by a hazard ratio. "
           "The value is the model's.")
INTERVAL_NOTE = ("No bound given a survived age: with inspection (interval) data the estimate doesn't know "
                 "when within each interval units failed. Fit a distribution (Weibull, say) for the bound.")
NO_FAILURES_BETWEEN = ("No bound: no unit failed between {a} and {b}, so the data can't say how likely a "
                       "failure in that span is. Fit a distribution (Weibull, say) for the bound.")
PAST_DATA = ("No bound: the estimate stops at the last observation ({end}), so it can't say what happens "
             "after it. Fit a distribution (Weibull, say) to go further.")
OFFSET_NOTE = ("The bound holds the offset (failure-free time) at its estimate, as the fit's other bounds do, "
               "so it is a little narrow near the offset.")
NO_COVARIANCE_NOTE = "No bound: the fit's covariance couldn't be used for it."

MRL_LFP = ("The mean remaining life is infinite: this model has a limited failure population, so a share of "
           "the survivors never fails. Use the reliability over a time instead.")
MRL_PAST = ("The mean remaining life isn't defined at {age}: the model says no unit survives that long.")
MRL_NONPARAMETRIC = ("No mean remaining life from a non-parametric estimate: it stops at the last observation, "
                     "so it can't say how long the survivors go on. Fit a distribution (Weibull, say) for it.")
MRL_NONE = "This model doesn't give a mean remaining life."
MRL_HR = ("No bound on the mean remaining life: SurPyval doesn't give one for a model adjusted by a hazard "
          "ratio. The value is the model's.")


def _z(confidence: float, bound: str) -> float:
    return float(norm.ppf(confidence if bound != "two-sided" else 1.0 - (1.0 - confidence) / 2.0))


def _check_bound(bound) -> str:
    bound = bound or levels.LIFE_BOUND
    if bound not in BOUNDS:
        raise ValueError(f"Unknown bound '{bound}': use lower, upper or two-sided.")
    return bound


def _times(values, name: str) -> np.ndarray:
    arr = np.atleast_1d(np.asarray(values if isinstance(values, (list, tuple)) else [values], dtype=float))
    if arr.size == 0 or arr.size > MAX_POINTS:
        raise ValueError(f"Give between 1 and {MAX_POINTS} values for {name}.")
    if not np.all(np.isfinite(arr)) or np.any(arr < 0):
        raise ValueError(f"{name.capitalize()} must be a time of 0 or more.")
    return arr


def _fmt(v: float) -> str:
    return f"{v:,.4g}"


# ---------------------------------------------------------------------------
# Conditional reliability
# ---------------------------------------------------------------------------
def _ends(dh: np.ndarray, se_log: np.ndarray, z: float, bound: str):
    """``(lower, upper)`` on the conditional reliability from a bound on ``log dH``."""
    with np.errstate(all="ignore"):
        r_lo = np.exp(-dh * np.exp(z * se_log))
        r_hi = np.exp(-dh * np.exp(-z * se_log))
    return (r_lo if bound in ("lower", "two-sided") else None,
            r_hi if bound in ("upper", "two-sided") else None)


def _parametric_cov(model):
    names = list(getattr(model, "covariance_names", None) or [])
    cov = model.covariance() if callable(getattr(model, "covariance", None)) else getattr(model, "covariance", None)
    cov = np.asarray(cov, dtype=float)
    if not names or cov.shape != (len(names), len(names)) or not np.all(np.isfinite(cov)):
        return None, None
    return names, cov


def _rebuild(model, names: list, theta: np.ndarray):
    """``model`` with the parameters in ``names`` set to ``theta`` (SurPyval's public ``with_params``)."""
    core_names = list(model.dist.parameter_names)
    core = np.asarray(model.params, dtype=float).copy()
    extras = {}
    for name, v in zip(names, theta):
        if name in core_names:
            core[core_names.index(name)] = v
        elif name in ("lfp_p", "f0"):
            extras[name] = float(v)
        else:
            raise ValueError(f"unknown parameter {name}")
    return model.with_params(core, **extras)


def _parametric_dh(model, names, theta, given, later):
    m = _rebuild(model, names, theta)
    with np.errstate(all="ignore"):
        return np.asarray(m.Hf(later), dtype=float) - np.asarray(m.Hf(given), dtype=float)


def _parametric_se_log(model, given: np.ndarray, later: np.ndarray, dh: np.ndarray) -> Optional[np.ndarray]:
    """The delta-method standard error of ``log dH`` at each point, or None."""
    names, cov = _parametric_cov(model)
    if names is None:
        return None
    theta0 = np.array([float(model.params[list(model.dist.parameter_names).index(n)])
                       if n in model.dist.parameter_names else float(getattr(model, n)) for n in names])
    jac = np.zeros((dh.size, len(names)))
    for j in range(len(names)):
        h = 1e-6 * max(abs(theta0[j]), 1e-3)
        up, down = theta0.copy(), theta0.copy()
        up[j] += h
        down[j] -= h
        try:
            f_up = _parametric_dh(model, names, up, given, later)
            step_up = h
        except Exception:  # noqa: BLE001 - at a parameter's limit (lfp_p = 1): one side only
            left_out("conditional_life._parametric_se_log")
            f_up, step_up = dh, 0.0
        try:
            f_down = _parametric_dh(model, names, down, given, later)
            step_down = h
        except Exception:  # noqa: BLE001
            left_out("conditional_life._parametric_se_log#2")
            f_down, step_down = dh, 0.0
        if step_up + step_down == 0:
            return None
        jac[:, j] = (f_up - f_down) / (step_up + step_down)
    var = np.einsum("ij,jk,ik->i", jac, cov, jac)
    with np.errstate(all="ignore"):
        se = np.sqrt(np.where(var >= 0, var, np.nan)) / dh
    return se


def _np_kind(model) -> str:
    """"KaplanMeier", "NelsonAalen", "FlemingHarrington" or "Turnbull" (SurPyval's ``model.model``)."""
    return str(getattr(model, "model", "") or type(model).__name__).replace("-", "").replace(" ", "")


def _np_window_sums(model, given: float, later: float):
    """The failures ``d`` and the numbers at risk ``r`` strictly after ``given`` and up to ``later``."""
    x = np.asarray(model.x, dtype=float)
    r = np.asarray(model.r, dtype=float)
    d = np.asarray(model.d, dtype=float)
    keep = (x > given) & (x <= later) & (d > 0)
    return d[keep], r[keep]


def _nonparametric(model, given, later, z, bound):
    kind = _np_kind(model)
    x = np.asarray(model.x, dtype=float)
    end = float(np.max(x[np.isfinite(x)])) if x.size else 0.0
    values, lows, highs, notes = [], [], [], []
    for g, b in zip(given, later):
        with np.errstate(all="ignore"):
            value = float(np.ravel(model.cs(b - g, g))[0])
        d, r = _np_window_sums(model, g, b)
        lo = hi = None
        if b > end:
            notes.append(PAST_DATA.format(end=_fmt(end)))
        elif d.size == 0:
            notes.append(NO_FAILURES_BETWEEN.format(a=_fmt(g), b=_fmt(b)))
        elif kind == "KaplanMeier" and np.any(r <= d):
            notes.append("No bound: every unit still at risk failed in that span, so the estimate reaches 0 "
                         "there and Greenwood's variance has no meaning.")
        else:
            if kind == "KaplanMeier":
                var_log = float(np.sum(d / (r * (r - d))))  # Greenwood: var of log R(b)/R(g)
                dh = -math.log(value) if value > 0 else float("inf")
                se_log = math.sqrt(var_log) / dh if dh > 0 else float("nan")
            else:
                var_h = float(np.sum(d / r ** 2))  # var of the cumulative hazard's increase
                dh = -math.log(value) if value > 0 else float("inf")
                se_log = math.sqrt(var_h) / dh if dh > 0 else float("nan")
            l_, h_ = _ends(np.array([dh]), np.array([se_log]), z, bound)
            lo = float(l_[0]) if l_ is not None and np.isfinite(l_[0]) else None
            hi = float(h_[0]) if h_ is not None and np.isfinite(h_[0]) else None
        values.append(value)
        lows.append(lo)
        highs.append(hi)
    return values, lows, highs, notes


def conditional_reliability(model, further, given, confidence: float = levels.LEVEL,
                            bound: str = levels.LIFE_BOUND) -> dict:
    """The chance a unit that has survived to ``given`` survives a further
    ``further`` (each a time, or a list of up to 50), with its bound at
    ``confidence`` (one-sided lower by default).

    ``{"given", "confidence", "bound", "method", "points": [{"further",
    "reliability", "lower", "upper"}], "bounds_note"}``; a side not asked
    for is None, and so is a bound the model can't give (``bounds_note``
    says why). Raises ValueError on a bad request."""
    confidence = check_confidence(confidence)
    bound = _check_bound(bound)
    further_arr = _times(further, "further")
    given_val = _times(given, "the age survived to")
    if given_val.size != 1:
        raise ValueError("Give one age survived to.")
    g = float(given_val[0])
    given_arr = np.full(further_arr.shape, g)
    later = given_arr + further_arr
    z = _z(confidence, bound)
    note = None
    method = None
    if model is None or not hasattr(model, "sf"):
        raise ValueError("This model has no reliability function.")

    if _is_nonparametric(model):
        method = "Greenwood" if _np_kind(model) == "KaplanMeier" else "cumulative hazard variance"
        data = getattr(model, "data", None)
        c = data.get("c") if isinstance(data, dict) else None
        if c is not None and np.isin(np.asarray(c, dtype=float), (2, -1)).any():
            with np.errstate(all="ignore"):
                values = [float(np.ravel(model.cs(f, g))[0]) for f in further_arr]
            lows = highs = [None] * len(values)
            note = INTERVAL_NOTE
        else:
            values, lows, highs, notes = _nonparametric(model, given_arr, later, z, bound)
            note = notes[0] if notes else None
    else:
        with np.errstate(all="ignore"):
            if hasattr(model, "cs"):
                values = [float(v) for v in np.ravel(np.asarray(model.cs(further_arr, given_arr), dtype=float))]
            else:
                # A regression model at one row: from its reliability.
                r_g = float(np.ravel(model.sf(np.array([g])))[0])
                r_l = np.ravel(np.asarray(model.sf(later), dtype=float))
                values = [float(v / r_g) if r_g > 0 else float("nan") for v in r_l]
        lows = highs = [None] * len(values)
        if not hasattr(model, "with_params") or not hasattr(model, "dist"):
            note = REGRESSION_NOTE
        elif is_bayesian(model):
            note = BAYES_NOTE
        elif getattr(model, "hr", 1) != 1:
            note = HR_NOTE
        else:
            note = _no_bounds_reason(model)
            exact = exact_exponential.life_data(model) if note is None else None
            if exact:
                # A constant rate forgets the age survived: R(further | given) = R(further), with the
                # exact chi-square band the curve from new has (backend.exact_exponential).
                method = "exact (chi-square)"
                band = np.asarray(exact_exponential.band(exact, further_arr, "sf", 1.0 - confidence, bound),
                                  dtype=float)
                if bound == "two-sided":
                    lows, highs = [float(v) for v in band[:, 0]], [float(v) for v in band[:, 1]]
                elif bound == "lower":
                    lows = [float(v) for v in band.reshape(-1)]
                else:
                    highs = [float(v) for v in band.reshape(-1)]
                note = exact_exponential.NOTE[exact["terminated"]]
            elif note is None:
                method = "delta method on log cumulative hazard"
                with np.errstate(all="ignore"), ignore_warnings(RuntimeWarning):
                    dh = np.asarray(model.Hf(later), dtype=float) - np.asarray(model.Hf(given_arr), dtype=float)
                    try:
                        se = _parametric_se_log(model, given_arr, later, dh)
                    except Exception:  # noqa: BLE001 - the values stand without their bounds
                        left_out("conditional_life.conditional_reliability")
                        se = None
                if se is None:
                    note = NO_COVARIANCE_NOTE
                else:
                    lo_arr, hi_arr = _ends(dh, se, z, bound)
                    zero = dh <= 0  # no hazard to come through: certain to survive
                    lows = [None if lo_arr is None else (1.0 if zero[i] else
                            (float(lo_arr[i]) if np.isfinite(lo_arr[i]) else None)) for i in range(dh.size)]
                    highs = [None if hi_arr is None else (1.0 if zero[i] else
                             (float(hi_arr[i]) if np.isfinite(hi_arr[i]) else None)) for i in range(dh.size)]
                    if getattr(model, "gamma", 0):
                        note = OFFSET_NOTE
    points = []
    for i, f in enumerate(further_arr):
        v = values[i]
        points.append({
            "further": float(f),
            "reliability": float(v) if v is not None and math.isfinite(v) else None,
            "lower": lows[i] if bound != "upper" else None,
            "upper": highs[i] if bound != "lower" else None,
        })
    if all(p["reliability"] is None for p in points):
        raise ValueError(f"The reliability isn't defined given survival to {_fmt(g)}: the model says no unit "
                         "survives that long.")
    return {"given": g, "confidence": confidence, "bound": bound, "method": method, "points": points,
            "bounds_note": note}


# ---------------------------------------------------------------------------
# Mean remaining life
# ---------------------------------------------------------------------------
def mean_remaining_life(model, age, confidence: float = levels.LEVEL, bound: str = levels.LIFE_BOUND) -> dict:
    """The expected remaining life of a unit that has survived to ``age``
    (SurPyval's ``mrl``), with its bound at ``confidence`` (``mrl_cb``;
    one-sided lower by default, as every life is).

    ``{"age", "value", "lower", "upper", "confidence", "bound",
    "bounds_note"}``. Raises ValueError, with the reason, where it is
    infinite or undefined."""
    confidence = check_confidence(confidence)
    bound = _check_bound(bound)
    a = float(_times(age, "the age")[0])
    if model is None:
        raise ValueError(MRL_NONE)
    if _is_nonparametric(model):
        raise ValueError(MRL_NONPARAMETRIC)
    if not hasattr(model, "mrl"):
        raise ValueError(MRL_NONE)
    if getattr(model, "lfp_p", 1) < 1:
        raise ValueError(MRL_LFP)
    with np.errstate(all="ignore"), ignore_warnings(RuntimeWarning):
        value = float(np.ravel(np.asarray(model.mrl(np.array([a])), dtype=float))[0])
    if math.isinf(value):
        raise ValueError(MRL_LFP)
    if not math.isfinite(value):
        raise ValueError(MRL_PAST.format(age=_fmt(a)))
    out = {"age": a, "value": value, "lower": None, "upper": None, "confidence": confidence, "bound": bound,
           "bounds_note": None}
    if is_bayesian(model):
        out["bounds_note"] = BAYES_NOTE.replace("given a survived age", "on the mean remaining life")
        return out
    if getattr(model, "hr", 1) != 1:
        out["bounds_note"] = MRL_HR
        return out
    reason = _no_bounds_reason(model)
    if reason is not None:
        out["bounds_note"] = reason
        return out
    exact = exact_exponential.life_data(model)
    if not exact and getattr(model, "method", "MLE") != "MLE":
        out["bounds_note"] = NOT_MLE_NOTE
        return out
    if exact:
        # A constant rate forgets the age survived: the mean remaining life is the mean life 1/λ,
        # with the same exact chi-square bounds (2T / χ²), not the delta method's.
        alpha = 1.0 - confidence
        a_side = alpha / 2 if bound == "two-sided" else alpha
        if bound in ("lower", "two-sided"):
            out["lower"] = 1.0 / exact_exponential.rate_upper(exact, a_side)
        if bound in ("upper", "two-sided"):
            low_rate = exact_exponential.rate_lower(exact, a_side)
            out["upper"] = 1.0 / low_rate if low_rate > 0 else None
        out["bounds_note"] = exact_exponential.NOTE[exact["terminated"]]
        return out
    try:
        with np.errstate(all="ignore"), ignore_warnings(RuntimeWarning, UserWarning):
            cb = np.ravel(np.asarray(model.mrl_cb(np.array([a]), alpha_ci=1.0 - confidence, bound=bound),
                                     dtype=float))
    except Exception as exc:  # noqa: BLE001 - the value stands without its bound
        left_out("conditional_life.mean_remaining_life")
        from backend.errors import client_reason

        out["bounds_note"] = f"No bound: {client_reason(exc)}."
        return out
    if bound == "two-sided":
        out["lower"], out["upper"] = (float(v) if math.isfinite(v) else None for v in cb[:2])
    elif bound == "lower":
        out["lower"] = float(cb[0]) if math.isfinite(cb[0]) else None
    else:
        out["upper"] = float(cb[0]) if math.isfinite(cb[0]) else None
    if getattr(model, "gamma", 0):
        out["bounds_note"] = OFFSET_NOTE
    return out


def answer(model, body: dict) -> Optional[dict]:
    """The life request's conditional parts, or None when it has neither:
    ``{"conditional": {"further": [..], "given": a, "bound"?}}`` or
    ``{"remaining": {"age": a, "bound"?}}``, at ``body["confidence"]``."""
    confidence = body.get("confidence", levels.LEVEL)
    if body.get("conditional") is not None:
        q = body["conditional"] if isinstance(body["conditional"], dict) else {}
        if q.get("further") is None or q.get("given") is None:
            raise ValueError("conditional needs further (a time, or a list) and given (the age survived to).")
        return conditional_reliability(model, q["further"], q["given"], confidence,
                                       q.get("bound") or body.get("bound") or levels.LIFE_BOUND)
    if body.get("remaining") is not None:
        q = body["remaining"] if isinstance(body["remaining"], dict) else {"age": body["remaining"]}
        if q.get("age") is None:
            raise ValueError("remaining needs age (the age the unit has survived to).")
        return mean_remaining_life(model, q["age"], confidence,
                                   q.get("bound") or body.get("bound") or levels.LIFE_BOUND)
    return None


__all__ = ["conditional_reliability", "mean_remaining_life", "answer", "CREDIBLE_NOTE"]
