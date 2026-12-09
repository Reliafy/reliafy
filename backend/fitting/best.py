"""Comparing several fits: the criteria, the counts they charge for, and guidance on a close call."""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

from backend.fitting.options import CRITERIA
from backend.optional import left_out


def _criteria(gof: list) -> dict:
    """``{aic, aic_c, bic, neg_ll}`` from a goodness-of-fit list (finite ones
    only); ``neg_ll`` is the negative of the log-likelihood."""
    out = {g["id"]: float(g["value"]) for g in gof
           if g["id"] in ("aic", "aic_c", "bic") and math.isfinite(float(g["value"]))}
    ll = next((float(g["value"]) for g in gof if g["id"] == "log_likelihood"), None)
    if ll is not None and math.isfinite(ll):
        out["neg_ll"] = -ll
    return out


# Failures below this: a distribution with three or more parameters is
# fitted to very little, and its win is likely to be noise.
FEW_FAILURES = 15
# AIC-type scores this close are a tie: the data can't tell them apart.
TIE_DELTA = 2.0


def _failure_count(kwargs: dict) -> int:
    """How many units failed in the fit's inputs (counts respected)."""
    c = kwargs.get("c")
    n = np.asarray(kwargs.get("n", 1), dtype=float)
    if c is None:
        x = np.atleast_1d(kwargs.get("x", []))
        return int(np.sum(np.broadcast_to(n, x.shape)))
    c = np.asarray(c, dtype=float)
    return int(np.sum(np.broadcast_to(n, c.shape)[c != 1]))


def best_fit_guidance(ranking: list, criterion: str, failures: int, singles_only: bool = True) -> list:
    """Plain-word cautions for Best fit's ranking: a tie, a flexible
    winner on few failures, and what the chosen score does not weigh."""
    notes = []
    label = CRITERIA[criterion].split(" (")[0]
    if not ranking:
        return notes
    best = ranking[0]
    if criterion == "neg_ll":
        notes.append("The negative log-likelihood does not penalise extra parameters, so it favours the "
                     "distribution with the most freedom. Prefer AIC, AICc or BIC to choose between models.")
    near = [r for r in ranking[1:] if r.get(criterion) is not None
            and float(r[criterion]) - float(best[criterion]) < TIE_DELTA and r.get("k") is not None]
    if criterion != "neg_ll" and near:
        names = ", ".join(r["name"] for r in near[:3])
        fewer = [r for r in near if best.get("k") is not None and r["k"] < best["k"]]
        text = (f"{best['name']} and {names} are within {TIE_DELTA:g} {label} of each other: the data can't "
                "separate them.")
        text += (f" {fewer[0]['name']} has fewer parameters, so it is the safer choice."
                 if fewer else " Choose on what you know about the failure mechanism.")
        notes.append(text)
    if best.get("k") is not None and best["k"] >= 3 and failures < FEW_FAILURES:
        notes.append(f"{best['name']} has {best['k']} parameters and only {failures} "
                     f"failure{'s' if failures != 1 else ''} were observed. A flexible winner on this little "
                     "data may just be fitting noise: check it against a two-parameter distribution.")
    if criterion == "aic_c" and failures < 4:
        notes.append("AICc needs more failures than parameters to be defined; candidates it cannot score are "
                     "left out.")
    return notes


def _param_count(model, kwargs: dict) -> Optional[int]:
    """How many parameters the fitted model has (offset, cure fraction
    and zero-inflation included): the count its AIC and BIC charge for.

    SurPyval keeps the offset (gamma), cure fraction (p) and zero-inflation
    (f0) outside ``params``, so ``params.size`` undercounts an offset fit by
    one; its ``k`` counts them. A Best-fit mixture's count includes its free
    weights (``_MixtureFit._k``)."""
    for attr in ("_k", "k"):
        try:
            k = getattr(model, attr, None)
        except Exception:  # noqa: BLE001
            left_out("fitting.best._param_count")
            k = None
        if isinstance(k, (int, np.integer)) and not isinstance(k, bool) and k > 0:
            return int(k)
    try:
        return int(np.atleast_1d(model.params).size)
    except Exception:  # noqa: BLE001 - a column the table can do without
        left_out("fitting.best._param_count#2")
        return None
