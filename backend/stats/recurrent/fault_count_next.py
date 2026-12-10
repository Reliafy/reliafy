"""The next failure under Jelinski-Moranda (a fault-count model), in closed form.

Jelinski-Moranda has ``N`` faults, each found at the rate ``phi`` and fixed when found. After the
``n`` failures found so far, ``k = N − n`` faults are left and each is found in its own exponential
time, so the time to the next failure is exponential with rate ``phi·k``: the chance of a failure
within ``t`` is ``1 − exp(−phi·k·t)``, the ``q`` quantile ``−ln(1 − q) / (phi·k)`` and the mean
``1 / (phi·k)``. After the last fault (``k = 0``) no further failure comes: the chance of none is 1,
the mean is not finite and no quantile is reached. Bounds are SurPyval's likelihood-ratio ones on the
rate now and on ``N``, 90% one-sided on the safe side.
"""

from __future__ import annotations

import numpy as np

from backend.fitting import FitError
from backend.optional import left_out
from backend.warn_capture import ignore_warnings


def is_jelinski_moranda(model) -> bool:
    return type(model).__name__ == "JelinskiMorandaModel"


def _last_found(model) -> float | None:
    """The time of the n-th (last) failure found, where the model has its data."""
    x = getattr(model, "x", None)
    n = int(model.n)
    if x is None or n < 1:
        return None
    xs = np.sort(np.asarray(x, dtype=float))
    return float(xs[n - 1]) if xs.size >= n else None


def jm_next_failure(model, age: float, within: list, quantiles: list, level: float) -> dict:
    """The next failure of software under a Jelinski-Moranda model at ``age`` (on or after the last
    failure found): the same keys as the minimal-repair answer."""
    last = _last_found(model)
    if last is not None and age < last:
        raise FitError(f"Jelinski-Moranda answers for the software after the {int(model.n)} failures found, the "
                       f"last at {last:g}: give an age of at least {last:g}.")
    phi, left = float(model.phi), int(model.N) - int(model.n)
    rate = phi * left
    rows = [{"time_ahead": w, "prob_failure": float(-np.expm1(-rate * w)),
             "expected_failures": float(left * -np.expm1(-phi * w))} for w in within]
    qs = []
    for q in quantiles:
        if left > 0:
            t = float(-np.log1p(-q) / rate)
            qs.append({"q": q, "reached": True, "time_ahead": t, "age_at": t + age})
        else:
            qs.append({"q": q, "reached": False, "time_ahead": None, "age_at": None})
    out = {
        "age": age,
        "rocof": rate,
        "instantaneous_mtbf": (1.0 / rate) if rate > 0 else None,
        "mean_time_to_next_failure": (1.0 / rate) if rate > 0 else None,
        "mean_finite": left > 0,
        "prob_no_further_failure": 0.0 if left > 0 else 1.0,
        "quantiles": qs,
        "within": rows,
        "level": level,
        "assumption": (f"Jelinski-Moranda: {int(model.N)} faults, each found at the same rate and fixed when found; "
                       f"{int(model.n)} found so far, so {left} left. "
                       + ("The time to the next failure is exponential at the rate now." if left > 0
                          else "With none left, no further failure comes.")),
    }
    out["bounds_note"] = _bounds(model, out, level)
    return out


def _bounds(model, out: dict, level: float) -> str:
    """Add SurPyval's likelihood-ratio bounds, in place: the upper bound on the rate now gives each
    chance's upper bound and each quantile's lower bound; the upper bound on ``N`` says whether a
    fault may be left (then the lower bound on the chance of no further failure is 0, else 1)."""
    if getattr(model, "how", None) != "MLE":
        return "No bounds: this model has no fit uncertainty (it was built from parameters)."
    alpha = 1.0 - level
    try:
        with ignore_warnings(), np.errstate(all="ignore"):
            rate_up = float(model.current_rate_cb(alpha_ci=alpha, bound="upper"))
            n_up = float(model.param_cb("N", alpha_ci=alpha, bound="upper"))
    except Exception:  # noqa: BLE001 - no bounds rather than a failed answer
        left_out("recurrent.jm_next_failure_bounds")
        return "No bounds: the fit's likelihood-ratio bounds couldn't be worked out."
    for r in out["within"]:
        r["prob_failure_upper"] = 1.0 if np.isinf(rate_up) else float(-np.expm1(-rate_up * r["time_ahead"]))
    for q in out["quantiles"]:
        if q["reached"]:
            q["time_ahead_lower"] = 0.0 if np.isinf(rate_up) else float(-np.log1p(-q["q"]) / rate_up)
        else:
            # A fault may still be left (the rate's upper bound is above 0): the bound is that time.
            q["time_ahead_lower"] = float(-np.log1p(-q["q"]) / rate_up) if 0 < rate_up < np.inf else None
    out["prob_no_further_failure_lower"] = 1.0 if n_up <= int(model.n) else 0.0
    return (f"{level:.0%} one-sided bounds on the safe side (an upper bound on the chance of a failure, a lower bound "
            "on the time to it), from the fit's likelihood-ratio bounds on the failure rate now and on the number "
            "of faults.")
