"""Does the fitted distribution describe the data at all? The Anderson-Darling
goodness-of-fit test, with SurPyval's parametric-bootstrap p-value.

AIC ranks distributions against each other; it never says whether the best
of them fits. This test does: it measures how far the data's own curve (the
Kaplan-Meier estimate of each unit's place on the fitted curve) is from the
model's, weighting the tails, and asks how often data drawn from the fitted
model would look at least that far off. SurPyval computes both
(:mod:`surpyval.diagnostics.univariate`): the statistic for censored and
truncated data (Koziol and Green's form) and the p-value from ``n_boot``
refits to data simulated from the fit, censored as the data were.

The statistic is cheap and comes with every fit (:func:`at_fit`). The p-value
refits the model up to 200 times, which takes seconds for a quick
distribution and minutes for a slow one, so it is never worked out inside a
fit: it is asked for separately (:func:`test`, behind "Calculate the p-value"
in the app and the ``model_gof_test`` tool), capped by time, and the result
says how many refits it used.

No verdict is given: the result is the statistic, the p-value, the method and
the null hypothesis, as labelled facts; what a p-value means is in the guide. Left- and interval-censored data have no such test (a
resample would need the inspection times), and the result says so.
"""

from __future__ import annotations

import math
import time
from typing import Optional

import numpy as np

from backend.warn_capture import ignore_warnings
from backend.optional import left_out

# Refits for the p-value, by the number of units, and the time it may take: a few refits are timed first,
# and the full count is cut down to what fits in TIME_BUDGET seconds (never below MIN_BOOT, or no p-value).
N_BOOT = 200
N_BOOT_LARGE = 100
LARGE = 1000
NO_P_ABOVE = 20000
PILOT = 5
MIN_BOOT = 40
TIME_BUDGET = 10.0
_clock = time.perf_counter  # (tests stand in a slow clock)
SEED = 20261201  # fixed, so the same fit always gives the same p-value
# Distributions whose ends are fitted to the smallest and largest values: their refits are slow (Beta4
# can run for minutes) and the usual bootstrap doesn't apply, so they get the statistic only.
NO_P_DISTS = ("Beta4", "Uniform")

TEST = "Anderson-Darling"
MEANING = ("Statistic: Anderson-Darling distance between the data's Kaplan-Meier estimate and the fitted "
           "curve, weighted towards the tails. p-value: parametric bootstrap (refits to data simulated from "
           "the fitted model, censored as these were). Null hypothesis: the data come from the fitted "
           "distribution.")
NOT_TESTABLE = ("No goodness-of-fit test for inspection (interval- or left-censored) data: the test simulates "
                "new data censored as these were, which needs each unit's inspection times.")
TOO_MANY = ("No p-value: with more than {n:,} units the bootstrap would take too long. The statistic is still "
            "shown; with this much data almost any small departure gives a small p-value anyway.")
ON_ASKING = ("The p-value isn't worked out with the fit: it refits the model up to {n} times. Ask for it with "
             "\"Calculate the p-value\".")
ENDS_FITTED = ("No p-value for a distribution whose ends are fitted to the smallest and largest values: its refits "
               "are slow and the usual bootstrap doesn't apply. The statistic is shown on its own.")
TOO_SLOW = ("No p-value here: each refit takes about {each:.1f} s, so even {least} of them would take longer than "
            "{budget:.0f} s. Download as Python works it out on your own computer.")
CAPPED = ("From {n} refits, not the usual {full}: each refit is slow, so the work was capped at about "
          "{budget:.0f} s. The p-value is rougher for it (to about \u00b1{pm:.2f}).")


def _plain(model) -> bool:
    data = getattr(model, "data", None)
    return hasattr(model, "dist") and isinstance(data, dict) and "c" in data and hasattr(model, "ff")


def _units(model) -> int:
    n = model.data.get("n")
    return int(np.sum(n)) if n is not None else int(np.size(model.data["x"]))


def _interval(model) -> bool:
    c = np.asarray(model.data["c"], dtype=float)
    return bool(np.isin(c, (2, -1)).any())


def statistic(model) -> Optional[float]:
    """The Anderson-Darling statistic of a plain fit on its own data (cheap: no refits), or None."""
    if not _plain(model) or _interval(model):
        return None
    from surpyval.diagnostics.univariate import gof_statistics, transform

    data = model.data
    x = np.asarray(data["x"], dtype=float)
    t = data.get("t")
    t = (np.column_stack([np.full(x.size, -np.inf), np.full(x.size, np.inf)]) if t is None
         else np.asarray(t, dtype=float).reshape(-1, 2))
    try:
        with np.errstate(all="ignore"), ignore_warnings():
            u = transform(model, x, t)
            ad = gof_statistics(u, np.asarray(data["c"]) == 0, data.get("n"))["AD"]
    except Exception:  # noqa: BLE001 - a fit without the statistic is still a fit
        left_out("gof_test.statistic")
        return None
    return float(ad) if math.isfinite(ad) else None


def _dist_name(model) -> str:
    dist = getattr(model, "dist", None)
    return str(getattr(dist, "name", "") or type(dist).__name__)


def _full_boot(model) -> int:
    return N_BOOT if _units(model) <= LARGE else N_BOOT_LARGE


def at_fit(model) -> Optional[dict]:
    """What a fit carries: the statistic alone (no refits), with ``p_available`` saying whether the
    p-value can be asked for. None for a model the test doesn't apply to. Never raises."""
    if not _plain(model):
        return None
    out = {"test": TEST, "statistic": None, "p_value": None, "n_boot": None, "meaning": MEANING,
           "note": None, "p_available": False}
    if _interval(model):
        out["note"] = NOT_TESTABLE
        return out
    out["statistic"] = statistic(model)
    if _dist_name(model) in NO_P_DISTS:
        out["note"] = ENDS_FITTED
    elif _units(model) > NO_P_ABOVE:
        out["note"] = TOO_MANY.format(n=NO_P_ABOVE)
    else:
        out["p_available"] = True
        out["note"] = ON_ASKING.format(n=_full_boot(model))
    return out


def test(model, budget: float = TIME_BUDGET) -> Optional[dict]:
    """The test with its p-value, on asking: ``{"test", "statistic", "p_value", "n_boot", "ks", "cvm",
    "meaning", "note"}``; None for a model it doesn't apply to (regression, mixture, non-parametric).

    A few refits are timed first; the full count is then cut to what fits in ``budget`` seconds, and the
    result says how many it used. Never raises."""
    out = at_fit(model)
    if out is None or not out.pop("p_available"):
        return out
    out["note"] = None
    from surpyval.diagnostics.univariate import bootstrap

    full = _full_boot(model)
    try:
        with np.errstate(all="ignore"), ignore_warnings():
            start = _clock()
            bootstrap(model, PILOT, random_state=SEED)
            each = (_clock() - start) / PILOT
            n_boot = full if each * full <= budget else int(budget / max(each, 1e-9))
            if n_boot < MIN_BOOT:
                out["note"] = TOO_SLOW.format(each=each, least=MIN_BOOT, budget=budget)
                return out
            boot = bootstrap(model, n_boot, random_state=SEED)
    except Exception:  # noqa: BLE001 - the statistic alone
        left_out("gof_test.test")
        out["note"] = "No p-value: the refits for it failed on this data."
        return out
    obs = boot["observed"]
    p = boot["p"].get("AD")
    out.update({
        "statistic": float(obs["AD"]),
        "p_value": float(p) if p is not None and math.isfinite(p) else None,
        "n_boot": int(boot["n_boot"]),
        "ks": float(obs["KS"]),
        "cvm": float(obs["CvM"]),
    })
    if out["p_value"] is None:
        out["note"] = "No p-value: fewer than half the refits for it could be fitted."
    elif n_boot < full:
        pm = 1.645 * math.sqrt(max(out["p_value"] * (1 - out["p_value"]), 0.25 / n_boot) / n_boot)
        out["note"] = CAPPED.format(n=n_boot, full=full, budget=budget, pm=pm)
    return out
