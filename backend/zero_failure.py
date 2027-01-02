"""The zero-failure bound: n units ran their times with no failure, so what
can be claimed?

With no failures there is nothing to fit, but a lower bound on life still
follows, at a stated confidence, once the shape of the life distribution is
assumed:

* exponential (a constant failure rate; shape 1): the mean life is at least
  ``T / -ln(1 - C)`` where ``T`` is the total time on test, the chi-square
  bound ``2T / chi2(C; 2)`` with no failures;
* Weibull with an assumed shape ``beta``: the scale is at least
  ``(sum t_i**beta / -ln(1 - C))**(1/beta)``.

A bound on the scale is a bound on the whole curve, so the reliability at a
time, the B10 life and the mean life each get their lower bound from it.
SurPyval computes it (``surpyval.weibayes`` with every unit suspended); this
module only checks the request and words the answer. The assumed shape is
part of the answer, stated with it: a different shape gives a different
bound. With every unit tested for the same time ``t``, the reliability at
``t`` is at least ``(1 - C)**(1/n)`` whatever the shape (the success run).

Only this bound: data with failures are fitted, not bounded this way.
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

from backend import levels

MAX_SHAPE = 20.0


def _fmt(v: float) -> str:
    return f"{v:,.4g}"


def check(times, counts=None, shape=1.0, confidence=levels.LEVEL, mission=None) -> tuple:
    t = np.atleast_1d(np.asarray(times, dtype=float)).reshape(-1)
    if t.size == 0:
        raise ValueError("Give each unit's time on test (or one time with a count).")
    if not np.all(np.isfinite(t)) or np.any(t <= 0):
        raise ValueError("Each time on test must be a number above 0.")
    n = np.ones_like(t) if counts is None else np.atleast_1d(np.asarray(counts, dtype=float)).reshape(-1)
    if n.shape != t.shape:
        raise ValueError("Give one count per time.")
    if not np.all(np.isfinite(n)) or np.any(n < 1) or np.any(n != np.round(n)):
        raise ValueError("Counts must be whole numbers of 1 or more.")
    try:
        beta = float(shape)
    except (TypeError, ValueError):
        raise ValueError("The assumed shape must be a number above 0 (1 for a constant failure rate).") from None
    if not (0 < beta <= MAX_SHAPE):
        raise ValueError(f"The assumed shape must be above 0 and at most {MAX_SHAPE:g} (1 for a constant "
                         "failure rate).")
    c = float(confidence)
    if not 0 < c < 1:
        raise ValueError("Confidence must be between 0 and 1 (e.g. 0.9).")
    m = None
    if mission not in (None, ""):
        m = float(mission)
        if not math.isfinite(m) or m <= 0:
            raise ValueError("The mission time must be a number above 0.")
    return t, n, beta, c, m


def bound(times, counts=None, shape=1.0, confidence=levels.LEVEL, mission=None, unit: str = "") -> dict:
    """The zero-failure lower bounds at ``confidence`` for units that ran ``times`` (``counts`` of each)
    with no failure, assuming a Weibull of shape ``shape`` (1: exponential). ``mission``: the time to give
    the reliability at (default: the longest time on test)."""
    from surpyval import weibayes

    t, n, beta, c, m = check(times, counts, shape, confidence, mission)
    model = weibayes(t, c=np.ones_like(t), n=n, beta=beta, alpha_ci=1.0 - c)
    scale = float(model.params[0])
    units = int(n.sum())
    at = m if m is not None else float(t.max())
    r_low = float(model.sf(at))
    b10 = float(model.qf(0.10))
    mean = float(model.mean())
    u = f" {unit}" if unit else ""
    lv = levels.pct(c)
    exponential = beta == 1.0
    assumption = ("Assumes a constant failure rate (exponential: Weibull shape 1)." if exponential else
                  f"Assumes a Weibull life with shape β = {beta:g}, not estimated from these data: with no "
                  "failures they can't give one. A different shape gives a different bound.")
    if exponential:
        answer = (f"With no failures in {units:,} units ({_fmt(float((t * n).sum()))}{u} in all), we're {lv} sure "
                  f"the mean life is at least {_fmt(mean)}{u}, and the reliability over {_fmt(at)}{u} at least "
                  f"{r_low:.2%}.")
    else:
        answer = (f"With no failures in {units:,} units, and assuming shape β = {beta:g}, we're {lv} sure the "
                  f"reliability over {_fmt(at)}{u} is at least {r_low:.2%} and the B10 life at least "
                  f"{_fmt(b10)}{u}.")
    out = {
        "units": units,
        "total_time": float((t * n).sum()),
        "shape": beta,
        "assumption": assumption,
        "confidence": c,
        "bound": "lower",
        "scale_lower": scale,
        "mean_life_lower": mean,
        "failure_rate_upper": (1.0 / scale) if exponential else None,
        "mission": at,
        "reliability_lower": r_low,
        "b10_lower": b10,
        "answer": answer,
        "method": "zero-failure bound (SurPyval weibayes, every unit suspended)",
    }
    if np.ptp(t) == 0:
        out["success_run"] = (f"Every unit ran {_fmt(float(t[0]))}{u}: the reliability over that time is at least "
                              f"(1 − {c:g})^(1/{units}) = {(1 - c) ** (1 / units):.2%}, whatever the shape.")
    out["python"] = python_script(t, n, beta, c, at, unit)
    return out


def python_script(t, n, beta, c, at, unit: str = "") -> str:
    """Download as Python: the same bound from SurPyval, printed."""
    from backend.services import python_export as px

    lines = [
        *px.header("Zero-failure bound", "the lower bound on life when no unit has failed.",
                   notes=[f"Assumed Weibull shape: {beta:g}" + (" (exponential)." if beta == 1 else "."),
                          f"Confidence: {levels.pct(c)}, one-sided lower."], unit=unit,
                   lead=["Exported from Reliafy. It works out the bound from the times below and prints",
                         "the numbers the page shows."]),
        "import numpy as np",
        "from surpyval import weibayes",
        "",
        *px.PRINT_HELPERS,
        "",
        "# Each unit's time on test (all still working) and how many units ran it.",
        f"TIMES = np.array({px.array(t)})",
        f"COUNTS = np.array({px.array(n)})",
        f"SHAPE = {beta!r}  # assumed, not estimated: no failures can't give a shape",
        f"CONFIDENCE = {c!r}",
        f"MISSION = {at!r}",
        "",
        "model = weibayes(TIMES, c=np.ones_like(TIMES), n=COUNTS, beta=SHAPE, alpha_ci=1 - CONFIDENCE)",
        f"print_value(\"Scale lower bound\", model.params[0], {unit!r})",
        f"print_value(\"Mean life lower bound\", model.mean(), {unit!r})",
        "print_value(\"Reliability lower bound\", model.sf(MISSION))",
        f"print_value(\"B10 lower bound\", model.qf(0.10), {unit!r})",
    ]
    return px.assemble(lines)


def from_fit_inputs(kwargs: dict) -> tuple[np.ndarray, Optional[np.ndarray]]:
    """Times and counts from a dataset read as the fit reads it, refusing data this bound isn't for."""
    for key in ("xl", "xr", "tl", "tr"):
        if kwargs.get(key) is not None:
            raise ValueError("The zero-failure bound takes each unit's time on test, with no inspection ranges "
                             "or late entry.")
    x = np.asarray(kwargs["x"], dtype=float)
    if x.ndim != 1:
        raise ValueError("The zero-failure bound takes one time per unit, not a range.")
    c = kwargs.get("c")
    if c is None:
        raise ValueError("Without a status column every row reads as a failure. The zero-failure bound is for "
                         "units still running: map the status column (1 = still running).")
    else:
        c = np.asarray(c, dtype=float)
        if np.any(c != 1):
            raise ValueError("Some units failed. The zero-failure bound is for data with no failures: fit a "
                             "distribution to these data instead.")
    n = kwargs.get("n")
    return x, (np.asarray(n, dtype=float) if n is not None else None)
