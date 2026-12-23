"""Exact (chi-square) bounds for a constant failure rate: the Exponential life
model and the homogeneous Poisson process (HPP).

With a constant rate, r failures in a total time on test T carry all the
information there is, and the bounds on the rate come straight from the
chi-square distribution, exactly, at any number of failures. The Wald bounds
used for other models lean on a large sample: with few failures they're too
narrow (one failure in 10,000 hours gave an MTTF of at least 2,776 hours by
Wald, against an exact 2,571).

How the test ended changes the upper end of the rate (the lower end of the
life):

* **time-terminated** (any unit still running when its record ended: units ran
  on past the last failure, field or fleet data with suspensions at any age,
  or a record that ends at a set time): upper rate ``χ²(1 − α; 2r + 2) / 2T``;
* **failure-terminated** (every unit failed, so the record stops at the last
  failure: complete data): upper rate ``χ²(1 − α; 2r) / 2T``.

With suspensions the record can't be shown to have stopped at a failure, so it
is taken as time-terminated, the wider (safe) bound.

The lower end of the rate is ``χ²(α; 2r) / 2T`` either way (0 with no
failures). Life bounds are the rate bounds turned over: the MTTF ``1/λ`` and
each B-life ``−ln(1 − p)/λ``. Two-sided intervals put α/2 in each tail;
one-sided ones (the life bounds) put all of α in one.

The exact bounds apply only to a maximum-likelihood Exponential fit to failure
and right-censored times, with no offset, zero-inflation, limited failure
population, hazard ratio or truncation; anything else keeps its Wald bounds.
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np
from scipy.stats import chi2

TIME = "time"
FAILURE = "failure"

NOTE = {
    TIME: ("Exact (chi-square) bounds for a constant failure rate, time-terminated: some units were still running "
           "when the record ended, so the lower life bound uses 2r + 2 degrees of freedom (r failures)."),
    FAILURE: ("Exact (chi-square) bounds for a constant failure rate, failure-terminated: every unit failed, so "
              "the record stops at the last failure, and the lower life bound uses 2r degrees of freedom "
              "(r failures)."),
}


def _plain_exponential(model) -> bool:
    dist = getattr(model, "dist", None)
    if str(getattr(dist, "name", "")) != "Exponential" or getattr(model, "method", None) != "MLE":
        return False
    if hasattr(model, "posterior"):  # a Bayesian update: credible intervals, not these
        return False
    if (getattr(model, "gamma", 0) or 0) != 0 or getattr(model, "zi", False) or getattr(model, "lfp", False):
        return False
    try:
        if float(getattr(model, "hr", 1) or 1) != 1.0:
            return False
    except (TypeError, ValueError):
        return False
    return isinstance(getattr(model, "data", None), dict)


def experience(failures, total_time, terminated: str = TIME, none_ok: bool = False) -> dict:
    """``{"r", "T", "terminated"}`` for a constant rate known as ``failures`` in ``total_time`` on test or in
    service (11 failures in 9.1 million unit-hours): all the information a constant rate's data holds.
    With no failures (``none_ok``) only the rate's upper end is known. Raises ValueError in words."""
    try:
        r, t = float(failures), float(total_time)
    except (TypeError, ValueError):
        raise ValueError("Give the failures and the total time as numbers.") from None
    if r != int(r) or r < 0 or not math.isfinite(t) or t <= 0:
        raise ValueError("The failures must be a whole number, and the total time a number above 0.")
    if r < 1 and not none_ok:
        raise ValueError("With no failures there's no rate to estimate, only a limit on it: a finished demonstration "
                         "test gives the MTBF the time shows.")
    if terminated not in (TIME, FAILURE):
        raise ValueError(f"terminated must be '{TIME}' (watched for a set time) or '{FAILURE}' (stopped at the last failure).")
    return {"r": r, "T": t, "terminated": terminated}


def rate_fields(info: dict, level: float) -> dict:
    """What a model's results say of its rate's exact interval: ``{"ci", "ci_note", "bounds_method"}``."""
    note = NOTE[info["terminated"]]
    return {"ci": rate_interval(info, 1 - level), "ci_note": note,
            "bounds_method": {"id": "chi_square", "terminated": info["terminated"], "failures": info["r"],
                              "total_time": info["T"], "text": note}}


def life_data(model) -> Optional[dict]:
    """``{"r", "T", "terminated"}`` for an Exponential fit the exact bounds apply to, else None.

    Failure-terminated only for complete data (every unit failed); any suspension, at whatever age,
    makes it time-terminated (field data whose units stopped being watched at a set date). A rate entered
    as failures in a total time carries them itself (``rate_evidence``)."""
    entered = getattr(model, "rate_evidence", None)
    if entered:
        return entered
    if not _plain_exponential(model):
        return None
    data = model.data
    try:
        x = np.asarray(data["x"], dtype=float).ravel()
        c = np.asarray(data["c"], dtype=float).ravel()
        n = data.get("n")
        n = np.ones(x.size) if n is None else np.asarray(n, dtype=float).ravel()
        t = data.get("t")
    except (KeyError, TypeError, ValueError):
        return None
    if x.size == 0 or x.ndim != 1 or c.size != x.size or n.size != x.size or not np.isin(c, (0, 1)).all():
        return None
    if t is not None:
        t = np.asarray(t, dtype=float).reshape(-1, 2)
        tl, tr = t[:, 0], t[:, 1]
        if (np.isfinite(tl) & (tl > 0)).any() or np.isfinite(tr).any():
            return None  # truncated data: Wald bounds
    failed = c == 0
    r = float(n[failed].sum())
    T = float((x * n).sum())
    if r < 1 or not (T > 0 and math.isfinite(T)):
        return None
    terminated = TIME if (~failed & (n > 0)).any() else FAILURE
    return {"r": r, "T": T, "terminated": terminated}


def process_data(r: float, rate: float, n_systems: int, last_is_failure: bool) -> Optional[dict]:
    """``{"r", "T", "terminated"}`` for an HPP fit: ``T`` is the exposure (``r / λ̂``: the HPP's maximum
    likelihood rate is the failures over the total time observed). Failure-terminated only for one system
    whose record ends at its last failure; anything else is taken as time-terminated, the wider bound."""
    try:
        r, rate = float(r), float(rate)
    except (TypeError, ValueError):
        return None
    if r < 1 or not (rate > 0 and math.isfinite(rate)):
        return None
    terminated = FAILURE if n_systems == 1 and last_is_failure else TIME
    return {"r": r, "T": r / rate, "terminated": terminated}


def _upper_df(info: dict) -> float:
    return 2 * info["r"] + (2 if info["terminated"] == TIME else 0)


def rate_lower(info: dict, alpha: float) -> float:
    """The rate's lower bound with α in the lower tail (one-sided ``1 − α``)."""
    return float(chi2.ppf(alpha, 2 * info["r"]) / (2 * info["T"])) if info["r"] > 0 else 0.0


def rate_upper(info: dict, alpha: float) -> float:
    """The rate's upper bound with α in the upper tail (one-sided ``1 − α``)."""
    return float(chi2.ppf(1 - alpha, _upper_df(info)) / (2 * info["T"]))


def rate_interval(info: dict, alpha: float) -> list:
    """The two-sided ``1 − α`` interval on the rate."""
    return [rate_lower(info, alpha / 2), rate_upper(info, alpha / 2)]


class RateSpread:
    """The rates a fit's failures and time on test leave open, as a distribution to draw from: whatever
    is worked out from one drawn rate alone gets that rate's exact bounds, at every level. The lower half
    is the lower bounds and the upper half the upper ones (``χ²(u; 2r) / 2T``, then with the upper
    degrees of freedom), so they are read off one set of draws. For a system of such blocks, whose rates
    are each drawn from theirs."""

    def __init__(self, info: dict):
        self.info = info

    def ppf(self, u):
        u = np.asarray(u, dtype=float)
        df = np.where(u < 0.5, 2 * self.info["r"], _upper_df(self.info))
        return chi2.ppf(u, df) / (2 * self.info["T"])

    def var(self) -> float:
        """The estimate's own variance (``λ² / r``), for shares of a spread worked out from variances."""
        return self.info["r"] / self.info["T"] ** 2

    def draws(self, n: int, rng) -> np.ndarray:
        """``n`` rates in a random order, one from each nth of the distribution, so a percentile over
        them is the bound itself and not one draw's luck away from it."""
        return self.ppf((rng.permutation(n) + rng.random(n)) / n)


def life_bounds(info: dict, probs, alpha: float, bound: str):
    """``(lower, upper)`` arrays of the B-lives at failure fractions ``probs`` (None for a side not asked
    for), as :func:`backend.life_bounds._quantile_bounds` returns them."""
    k = -np.log1p(-np.asarray(probs, dtype=float))
    a = alpha / 2 if bound == "two-sided" else alpha
    lo = k / rate_upper(info, a) if bound in ("lower", "two-sided") else None
    hi = None
    if bound in ("upper", "two-sided"):
        low_rate = rate_lower(info, a)
        hi = k / low_rate if low_rate > 0 else np.full(k.shape, np.nan)
    return lo, hi


def mttf_lower(info: dict, alpha: float) -> float:
    """The MTTF's one-sided ``1 − α`` lower bound, ``2T / χ²(1 − α; df)``."""
    return 1.0 / rate_upper(info, alpha)


def band(info: dict, grid, on: str, alpha: float, bound: str) -> Optional[np.ndarray]:
    """The exact band on R(t), F(t), h(t) or H(t) over ``grid``, laid out as SurPyval's ``cb`` returns it
    (two-sided: columns lower, upper). None for the density, which isn't monotone in the rate."""
    if on not in ("sf", "ff", "hf", "Hf"):
        return None
    t = np.asarray(grid, dtype=float)
    a = alpha / 2 if bound == "two-sided" else alpha

    def at(rate):
        return {"sf": np.exp(-rate * t), "ff": -np.expm1(-rate * t), "hf": np.full(t.shape, rate),
                "Hf": rate * t}[on]

    lo_rate, hi_rate = rate_lower(info, a), rate_upper(info, a)
    falls = on == "sf"  # R(t) falls as the rate rises; the others rise with it
    lower = at(hi_rate if falls else lo_rate)
    upper = at(lo_rate if falls else hi_rate)
    if bound == "two-sided":
        return np.column_stack([lower, upper])
    return lower if bound == "lower" else upper
