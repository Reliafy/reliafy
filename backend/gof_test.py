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

No verdict is given: the result is the statistic, the p-value and what they
mean, in words. Left- and interval-censored data have no such test (a
resample would need the inspection times), and the result says so.
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

from backend.warn_capture import ignore_warnings

# Refits for the p-value, by the number of units: the bootstrap refits the
# model this many times, so it is kept to about a second for most data.
N_BOOT = 200
N_BOOT_LARGE = 100
LARGE = 1000
NO_P_ABOVE = 20000
SEED = 20261201  # fixed, so the same fit always gives the same p-value

TEST = "Anderson-Darling"
MEANING = ("The Anderson-Darling statistic measures how far the data sit from the fitted curve, with extra "
           "weight in the tails, where B-lives and early failures are read. The p-value is how often data "
           "drawn from this fitted model would sit at least that far off: a small one (under 0.05 or 0.10, "
           "say) is evidence the distribution doesn't describe the data; a large one means the data give no "
           "reason to doubt it, not that it is proven right.")
NOT_TESTABLE = ("No goodness-of-fit test for inspection (interval- or left-censored) data: the test simulates "
                "new data censored as these were, which needs each unit's inspection times.")
TOO_MANY = ("No p-value: with more than {n:,} units the bootstrap would take too long. The statistic is still "
            "shown; with this much data almost any small departure gives a small p-value anyway.")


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
        return None
    return float(ad) if math.isfinite(ad) else None


def test(model) -> Optional[dict]:
    """The test on a plain fit: ``{"test", "statistic", "p_value", "n_boot", "ks", "cvm", "meaning",
    "note"}``; None for a model it doesn't apply to (regression, mixture, non-parametric). Never raises."""
    if not _plain(model):
        return None
    out = {"test": TEST, "statistic": None, "p_value": None, "n_boot": None, "meaning": MEANING, "note": None}
    if _interval(model):
        out["note"] = NOT_TESTABLE
        return out
    units = _units(model)
    if units > NO_P_ABOVE:
        out["statistic"] = statistic(model)
        out["note"] = TOO_MANY.format(n=NO_P_ABOVE)
        return out
    from surpyval.diagnostics.univariate import bootstrap

    n_boot = N_BOOT if units <= LARGE else N_BOOT_LARGE
    try:
        with np.errstate(all="ignore"), ignore_warnings():
            boot = bootstrap(model, n_boot, random_state=SEED)
    except Exception:  # noqa: BLE001 - the statistic alone
        out["statistic"] = statistic(model)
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
    return out
