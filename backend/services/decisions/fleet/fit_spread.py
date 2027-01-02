"""The fit's own uncertainty in a plain-life fleet forecast's ranges.

A forecast's counting (first failures, renewals) is chance with the model's
parameters taken as known. A model fitted to data knows its parameters only to
within their covariance, and over a fleet that matters more than chance: 208
failures with a chance-only 90% range of 186-232 is about 132-436 once the
fit's shape and scale vary.

Here each range is widened to chance *and* the fit's uncertainty:

* the parameters are drawn from the fit's covariance (normal on the log scale
  for a positive parameter, as the repairable forecast draws them);
* under each draw the fleet's expected count in each block (the total, a year, a
  period) is worked out: each item's chance of failing in it, exactly, plus the
  repeat failures the forecast counted beyond that, scaled by the draw's rate of
  renewal (one over its mean life). Its ratio to the same figure at the fitted
  parameters, ``R``, moves the block's mean;
* each block keeps the chance spread its own forecast gave (its variance per
  expected failure), and its count under a draw is a binomial, Poisson or
  negative binomial with that mean and variance. The range is the 5th to 95th
  percentile of the mixture over the draws, worked out from its distribution
  function: one year's count has one range, alone or inside a longer forecast.

The expected counts stay the forecast's own (the fitted parameters'). A model
with no covariance (built from parameters) keeps its chance-only ranges.
"""

from __future__ import annotations

from collections import Counter

import numpy as np

from backend.optional import noted
from backend.levels import Q_HIGH, Q_LOW
from backend.services.strategy import StrategyError, _model_from_params
from backend.services.decisions.fleet.methods import _cond_prob
from backend.warn_capture import ignore_warnings

DRAWS = 400
# Distinct items × periods × draws worked out one by one: past it, a period takes its year's ratio.
MOST_WORK = 8_000_000
SEED = 20261213
_Z90 = 1.6448536269514722  # the normal's 95th percentile: a 90% two-sided range is mean ± z sd


def covariance_of(live, k: int) -> list | None:
    """The fitted model's k × k parameter covariance as lists, or None (none, not finite, not positive)."""
    from backend.fitting.covariance import _leading_covariance

    cov = _leading_covariance(live, k)
    if cov is None:
        return None
    cov = np.asarray(cov, dtype=float)
    if cov.shape != (k, k) or not np.all(np.isfinite(cov)) or not np.all(np.diag(cov) > 0):
        return None
    return cov.tolist()


def _param_draws(values: np.ndarray, cov: np.ndarray, rng) -> np.ndarray | None:
    positive = values > 0
    jac = np.where(positive, 1.0 / np.where(positive, values, 1.0), 1.0)
    centre = np.where(positive, np.log(np.where(positive, values, 1.0)), values)
    cov_t = cov * np.outer(jac, jac)
    cov_t = (cov_t + cov_t.T) / 2.0
    try:
        z = rng.multivariate_normal(centre, cov_t, size=DRAWS, check_valid="raise", method="eigh")
    except (ValueError, np.linalg.LinAlgError):
        return None
    return np.where(positive, np.exp(z), z)


def _renewal_rate(dist, every) -> float | None:
    """How often a part in constant replacement fails: one over its mean life or, replaced at age ``every``
    too, its chance of failing by then over the mean time to either."""
    with np.errstate(all="ignore"), ignore_warnings():
        if every is None:
            rate = 1.0 / float(np.atleast_1d(dist.mean())[0])
        else:
            x, w = np.polynomial.legendre.leggauss(64)
            rate = float(dist.ff(every)) / float(w @ dist.sf((x + 1) * every / 2) * every / 2)
    return rate if np.isfinite(rate) and rate > 0 else None


def ratios(results: dict, point_dist, ages, rates, stop, windows, means, *, every=None,
           constant_rate: bool = False) -> np.ndarray | None:
    """``R`` (windows × draws): each parameter draw's expected count in each window over the fitted
    parameters', or None when the model has no usable covariance. ``windows``: ``[(from, to)]`` in periods
    from now; ``means`` the count the forecast expects in each; ``stop`` the use from now within which each
    item's own failure counts. With ``constant_rate`` (an exponential run to failure, whose count is use /
    MTBF exactly) it is the draw's failure rate over the fitted one."""
    cov = results.get("covariance")
    params = results.get("params") or []
    if not cov or not params:
        return None
    values = np.array([float(p.get("value")) for p in params], dtype=float)
    cov = np.asarray(cov, dtype=float)
    if cov.shape != (values.size, values.size):
        return None
    same = Counter((float(a), float(r), float(s)) for a, r, s in zip(ages, rates, stop) if r > 0)
    if not same:
        return None
    ages, rates, stop = np.array(list(same)).T
    many = np.array(list(same.values()), dtype=float)
    edges = np.unique([edge for window in windows for edge in window])
    uses = np.minimum(rates[:, None] * edges, stop[:, None])
    first, last = (np.searchsorted(edges, [w[k] for w in windows]) for k in (0, 1))
    means = np.asarray(means, dtype=float)

    def own(dist) -> np.ndarray:
        with np.errstate(all="ignore"), ignore_warnings():
            by = many @ _cond_prob(dist, ages[:, None], uses)
        return by[last] - by[first]

    at_fit = np.zeros(len(windows)) if constant_rate else own(point_dist)
    # What the forecast expects beyond the items' own failures: its replacements', which follow the renewal rate.
    others = np.where(means - at_fit > 1e-9 * means, means - at_fit, 0.0)
    base = at_fit + others
    try:
        rate = _renewal_rate(point_dist, every) if others.any() else 1.0
    except Exception:  # noqa: BLE001 - no finite mean: the items' own failures only
        noted("services.decisions.fleet.fit_spread.ratios")
        rate = None
    if rate is None:
        if constant_rate:
            return None
        others, base, rate = np.zeros_like(others), at_fit, 1.0
    draws = _param_draws(values, cov, np.random.default_rng(SEED))
    if draws is None or not np.all(np.isfinite(base)) or not base.max(initial=0.0) > 0:
        return None
    out = []
    for row in draws:
        try:
            dist, _ = _model_from_params(results.get("distribution_id"),
                                         [{"name": p.get("name"), "value": float(v)} for p, v in zip(params, row)],
                                         results.get("extras"))
        except (StrategyError, ValueError, TypeError):
            continue
        its_rate = _renewal_rate(dist, every) if others.any() else 1.0
        if its_rate is None:
            continue
        got = others * its_rate / rate + (0.0 if constant_rate else own(dist))
        if np.all(np.isfinite(got)):
            out.append(np.divide(got, base, out=np.ones_like(base), where=base > 0))
    if len(out) < DRAWS // 2:
        return None
    return np.asarray(out, dtype=float).T


def _chance_of_at_most(k, means, dispersion) -> np.ndarray:
    """The chance of ``k`` or fewer for counts with these ``means`` and variance ``dispersion × mean``:
    binomial below 1, Poisson at 1, negative binomial above."""
    from scipy.special import betainc, gammaincc

    k, means, dispersion = np.broadcast_arrays(np.asarray(k, float), np.asarray(means, float), dispersion)
    out = np.where(k >= 0, 1.0, 0.0)
    live = (k >= 0) & (means > 0)
    q = np.maximum(dispersion, 1e-6)
    low, high = live & (dispersion < 0.98), live & (dispersion > 1.02)
    poisson = live & ~low & ~high
    out[poisson] = gammaincc(k[poisson] + 1, means[poisson])
    m, c = means[low], k[low]
    n = np.maximum(np.round(m / (1.0 - q[low])), 1.0)
    out[low] = np.where(c >= n, 1.0, betainc(np.maximum(n - c, 1e-300), c + 1, 1.0 - np.minimum(1.0, m / n)))
    d = dispersion[high]
    out[high] = betainc(means[high] / (d - 1.0), k[high] + 1, 1.0 / d)
    return out


def ranges(means, dispersion, r) -> np.ndarray:
    """P5 and P95 (blocks × 2) of counts whose mean is ``mean × R`` over the draws, ``r`` (blocks × draws):
    the smallest count whose chance of not being passed, over all the draws, reaches 5% and 95%. Worked out
    from the mixture's distribution function, not sampled, so one count has one range wherever it's read."""
    each = np.asarray(means, dtype=float)[:, None] * r
    spread = np.asarray(dispersion, dtype=float)[:, None]
    top = each.max(axis=1, initial=0.0)
    wide = np.maximum(spread[:, 0], 1.0)
    out = []
    for q in (Q_LOW, Q_HIGH):
        low, high = np.full(top.shape, -1.0), np.ceil(top + 12 * np.sqrt(wide * top) + 12 * wide)
        while np.any(high - low > 1):
            middle = np.floor((low + high) / 2)
            enough = _chance_of_at_most(middle[:, None], each, spread).mean(axis=1) >= q - 1e-12
            low, high = np.where(enough, low, middle), np.where(enough, middle, high)
        out.append(high)
    return np.stack(out, axis=1)


def _moved(block: dict, new: list, failure_cost) -> None:
    """A strategy block ({failures, planned, parts, cost?}) with its failures' range ``new``, and its parts
    and cost moved by the same amount at each end (a failure is a part and the failure cost)."""
    f = block.get("failures")
    if not isinstance(f, dict) or not f.get("interval"):
        return
    d_lo, d_hi = new[0] - float(f["interval"][0]), new[1] - float(f["interval"][1])
    block["failures"] = {**f, "interval": list(new)}
    parts = block.get("parts")
    if isinstance(parts, dict) and parts.get("interval"):
        block["parts"] = {**parts, "interval": [max(0.0, parts["interval"][0] + d_lo), parts["interval"][1] + d_hi]}
    cost = block.get("cost")
    if isinstance(cost, dict) and cost.get("interval") and failure_cost:
        c = float(failure_cost)
        block["cost"] = {**cost, "interval": [max(0.0, cost["interval"][0] + d_lo * c), cost["interval"][1] + d_hi * c]}


def widen(out: dict, results: dict, dist, ages, rates, stop, *, lead: float = 0.0, every=None,
          variance: dict | None = None) -> None:
    """Every range in a plain-life forecast widened for the fit's uncertainty, in place, and the forecast
    marked so (``fit_uncertainty``). Each window (the total, a year, a period) is widened for its own ages,
    so a year reads the same on its own and inside a longer forecast. ``variance``: the failures' exact
    chance variance in each, where it's known; else it's read off the chance range."""
    st = out.get("strategy") or {}
    per, years = list(st.get("per_period") or []), list(st.get("yearly") or [])
    known = variance or {}
    total = {"failures": {"expected": out.get("expected"), "interval": out.get("interval")}}
    blocks = [total, *years, *per]
    windows = [(1, len(per)), *((y["from_period"], y["to_period"]) for y in years), *((p["period"],) * 2 for p in per)]
    # A large fleet over many periods: a period takes its year's ratio (or the whole horizon's).
    big = len({(float(a), float(r)) for a, r in zip(ages, rates)}) * len(per) * DRAWS > MOST_WORK
    own = 1 + len(years) if big else len(windows)
    r = ratios(results, dist, ages, rates, stop, [(lead + a - 1, lead + b) for a, b in windows[:own]],
               [b["failures"]["expected"] for b in blocks[:own]], every=every,
               constant_rate=bool(out.get("constant_rate")))
    if r is None:
        return
    if big:
        year_of = {k: n for n, (a, b) in enumerate(windows[1:own], start=1) for k in range(a, b + 1)}
        r = np.concatenate([r, r[[year_of.get(p["period"], 0) for p in per]]])
    means = np.array([float(b["failures"]["expected"]) for b in blocks])
    chance = np.array([b["failures"]["interval"] for b in blocks], dtype=float)
    given = [known.get("total"), *(known.get("yearly") or [None] * len(years)),
             *(known.get("per_period") or [None] * len(per))]
    spread = [((hi - lo) / (2.0 * _Z90)) ** 2 if v is None else v for v, (lo, hi) in zip(given, chance)]
    if out.get("constant_rate"):
        spread = means  # Poisson, given the model
    dispersion = np.array([v / m if m > 0 and v > 0 else 1.0 for v, m in zip(spread, means)])
    new = ranges(means, dispersion, r)
    # Never narrower than chance alone.
    new = np.column_stack([np.minimum(new[:, 0], chance[:, 0]), np.maximum(new[:, 1], chance[:, 1])]).tolist()
    out["interval"] = new[0]
    if out.get("per_period_interval"):
        out["per_period_interval"] = [list(v) for v in new[1 + len(years):]]
    for block, moved in zip([st.get("total") or {}, *years, *per], new):
        _moved(block, moved, st.get("failure_cost"))
    out["fit_uncertainty"] = True
    out["fit_draws"] = int(r.shape[1])
