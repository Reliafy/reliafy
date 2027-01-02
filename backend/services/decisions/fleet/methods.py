"""The counting methods behind a fleet forecast: first failures (the exact
Poisson-binomial count, with warranty limits), renewals by simulation, the
renewal events a spares answer replays, and the Poisson interval.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import surpyval

from backend.services import spares
from backend.services.strategy import StrategyError
from backend.units import unit_in_text
from backend.warn_capture import ignore_warnings


# The repairable forecast's interval: P5–P95 (90% two-sided, backend.levels), as the life-model forecasts report.
_LEVELS = (0.05, 0.95)

_SIMS = 2000
_MAX_DRAWS = 2_000_000  # items × sims ceiling — clamp sims for huge fleets


def _cond_prob(dist, age, extra):
    """P(fail within `extra` more use | survived to `age`), clamped to [0,1]."""
    age = np.asarray(age, dtype=float)
    extra = np.asarray(extra, dtype=float)
    sf = np.maximum(np.asarray(dist.sf(age), dtype=float), 1e-12)
    p = (np.asarray(dist.ff(age + extra), dtype=float) - np.asarray(dist.ff(age), dtype=float)) / sf
    return np.clip(np.nan_to_num(p, nan=0.0), 0.0, 1.0)


def own_use(ages, rates, lead: float = 0.0, limits=None, every=None) -> np.ndarray:
    """The use from now within which each item's own failure (not a replacement's) counts: up to its warranty
    end (``limits``, in periods from now) and, with planned replacement at age ``every`` from a start ``lead``
    periods from now, up to that. Infinite with neither."""
    ages, rates = np.asarray(ages, dtype=float), np.asarray(rates, dtype=float)
    out = np.full(ages.shape, np.inf) if limits is None else rates * np.asarray(limits, dtype=float)
    return out if every is None else np.minimum(out, np.maximum(rates * lead, every - ages))


# The single (first-failure) forecast's interval: P5–P95 (90% two-sided, the
# app's rule), the same level as the renewals simulation's percentile interval.
INTERVAL_LEVEL = 0.9


class _ItemClock:
    """The fleet's model with every item on its own clock (#234).

    ``surpyval.forecast`` takes one horizon for all units, but each item here
    adds its own use per period. On item ``i``'s clock, ``t`` periods from now
    is ``age_i + rate_i * t`` on the model's time scale, so its chance of
    failing within ``t`` periods is the model's conditional failure probability
    over ``rate_i * t`` more use (at its own covariates ``Z_i`` for a
    regression or ALT model). On this clock every item is at "age" 0 and the
    horizon is in periods; the probabilities, and the exact (Poisson-binomial)
    counting behind the intervals, are SurPyval's.

    ``forecast`` evaluates every unit at once, so the times passed in are one
    per item, lined up with ``age``, ``rate`` and the rows of ``Z``.
    """

    def __init__(self, model, age, rate, Z=None):
        self.model = model
        self.age = np.asarray(age, dtype=float)
        self.rate = np.asarray(rate, dtype=float)
        self._args = () if Z is None else (Z,)

    def sf(self, x):
        t = self.age + self.rate * np.asarray(x, dtype=float)
        return np.asarray(self.model.sf(t, *self._args), dtype=float)

    def cs(self, x, given):
        """Survival of ``x`` more periods given ``given`` survived: the model's
        own conditional survival (exact in the far tail) where it has one."""
        x, given = np.broadcast_arrays(np.asarray(x, dtype=float), np.asarray(given, dtype=float))
        start = self.age + self.rate * given
        if callable(getattr(self.model, "cs", None)):
            return np.asarray(self.model.cs(self.rate * x, start, *self._args), dtype=float)
        return (np.asarray(self.model.sf(start + self.rate * x, *self._args), dtype=float)
                / np.asarray(self.model.sf(start, *self._args), dtype=float))


def _period_limits(settings: dict, items, ages, rates, periods: int, lead: float = 0.0):
    """Each item's warranty end, in periods from now, or None without one.

    A use limit ends where the item's use reaches it; a calendar limit ends
    ``warranty_periods`` after it entered service (its ``service_periods``,
    else its use so far at its current rate). Whichever comes first. Past
    the horizon is clamped to just beyond it (``forecast`` takes finite
    limits); at or below 0 the item is out of warranty and counts nothing.
    """
    use_limit = settings.get("warranty_use")
    calendar = settings.get("warranty_periods")
    if use_limit is None and calendar is None:
        return None
    far = float(lead) + float(periods) + 1.0
    out = np.full(len(items), far)
    running = rates > 0
    safe_rates = np.where(running, rates, 1.0)
    if use_limit is not None:
        out = np.minimum(out, np.where(running, (float(use_limit) - ages) / safe_rates, far))
    if calendar is not None:
        served = np.array([
            float(it["service_periods"]) if it.get("service_periods") is not None
            else (float(ages[i]) / float(rates[i]) if rates[i] > 0 else 0.0)
            for i, it in enumerate(items)
        ])
        out = np.minimum(out, float(calendar) - served)
    return np.clip(out, 0.0, far)


def warranty_counts(limits, periods: int, lead: float = 0.0) -> dict:
    """What a warranty limit leaves out, in units: those out of warranty when the forecast starts
    (``out_of_warranty``) and those whose warranty ends during it (``warranty_ends``). Both 0: the limit
    takes nothing off."""
    limits = np.asarray(limits, dtype=float)
    end = float(lead) + float(periods)
    return {"out_of_warranty": int((limits <= lead).sum()),
            "warranty_ends": int(((limits > lead) & (limits < end)).sum())}


def _rows(Z, keep):
    if Z is None:
        return None
    if isinstance(Z, pd.DataFrame):
        return Z.iloc[np.flatnonzero(keep)].reset_index(drop=True)
    return np.asarray(Z)[keep]


def _forecast_single(model, ages, rates, periods, items, *, Z=None, limits=None,
                     item_periods: bool = False, unit: str = "", year_groups=None, lead: float = 0.0) -> dict:
    """First failures (each item fails at most once) from ``surpyval.forecast``:
    expected failures with an exact Poisson-binomial P5–P95 interval, the same
    per period, and each item's chance of failing (#234). ``lead`` (periods from
    today to the start date) counts only the failures from the start: an item
    that fails before then isn't counted."""
    if lead > 0:
        return _forecast_single_later(model, ages, rates, periods, items, Z=Z, limits=limits,
                                      item_periods=item_periods, year_groups=year_groups, lead=lead)
    k = len(items)
    horizon = np.arange(1, periods + 1, dtype=float)
    warranty = limits is not None
    limits = np.full(k, float(periods) + 1.0) if limits is None else np.asarray(limits, dtype=float)
    clock = _ItemClock(model, ages, rates, Z)
    # An item the model gives no chance of still running at its age (past a
    # bounded support, or a survival of exactly 0) can't be conditioned on:
    # it's counted as certain to fail in the first period, if covered.
    with np.errstate(all="ignore"), ignore_warnings():
        check = np.asarray(clock.cs(np.ones(k), np.zeros(k)), dtype=float)
    running = rates > 0
    doomed = running & ~np.isfinite(check) & (limits > 0)
    active = running & np.isfinite(check)

    prob = np.zeros((k, periods))
    prob[doomed, :] = 1.0
    n_doomed = int(doomed.sum())
    expected = np.full(periods, float(n_doomed))
    lower, upper = expected.copy(), expected.copy()
    period_expected = np.zeros(periods)
    period_expected[0] = n_doomed
    period_lower, period_upper = period_expected.copy(), period_expected.copy()
    if active.any():
        sub = _ItemClock(model, ages[active], rates[active], _rows(Z, active))
        with np.errstate(all="ignore"), ignore_warnings():
            fc = surpyval.forecast(sub, age=np.zeros(int(active.sum())), horizon=horizon,
                                   limit=limits[active], alpha_ci=1.0 - INTERVAL_LEVEL)
        if not np.all(np.isfinite(fc.expected)):
            raise StrategyError("The linked model couldn't be evaluated at these items' ages.")
        prob[active] = np.clip(fc.probability, 0.0, 1.0)
        expected += fc.expected
        lower += fc.lower
        upper += fc.upper
        period_expected += fc.period_expected
        period_lower += fc.period_lower
        period_upper += fc.period_upper

    per_item = []
    for i, it in enumerate(items):
        row = {"id": it["id"], "prob_any": float(prob[i, -1]), "expected": float(prob[i, -1])}
        if item_periods:
            row["probability_by_period"] = [float(v) for v in prob[i]]
        per_item.append(row)
    out = {
        "expected": float(expected[-1]),
        "interval": [float(lower[-1]), float(upper[-1])],
        "interval_level": INTERVAL_LEVEL,
        "interval_method": "exact",  # Poisson-binomial, from SurPyval's forecast
        "per_item": per_item,
        "per_period": [float(v) for v in period_expected],
        "per_period_interval": [[float(a), float(b)] for a, b in zip(period_lower, period_upper)],
    }
    if year_groups is not None:
        out["yearly_interval"] = _window_intervals(prob, year_groups)
    out["_variance"] = _window_variances(prob, year_groups)
    if warranty:
        out.update(warranty_counts(limits, periods))
    if n_doomed:
        names = ", ".join(list(dict.fromkeys(items[i]["name"] for i in np.flatnonzero(doomed)))[:5])
        many = n_doomed != 1
        out["warnings"] = [
            f"{n_doomed} item{'s' if many else ''} ({names}{', …' if n_doomed > 5 else ''}) "
            f"{'are' if many else 'is'} past the age the model says any unit survives to, so "
            f"{'they are' if many else 'it is'} counted as certain to fail in the first period. "
            f"Check the current use is in the model's unit{f' ({unit_in_text(unit)})' if unit else ''}."
        ]
    return out


def _forecast_single_later(model, ages, rates, periods, items, *, Z, limits, item_periods, year_groups,
                           lead: float) -> dict:
    """:func:`_forecast_single` from a start ``lead`` periods after today. Item
    ``i`` fails in the window from the start to ``t`` periods after it with
    ``p_i(lead + t) - p_i(lead)`` (``p_i`` its chance of failing from today,
    SurPyval's), so an item that fails before the start isn't counted; the
    counts are Poisson-binomial over those chances, exact as from today."""
    k = len(items)
    warranty = limits is not None
    limits = np.full(k, float(lead) + float(periods) + 1.0) if limits is None else np.asarray(limits, dtype=float)
    prob = np.zeros((k, periods))
    running = np.asarray(rates, dtype=float) > 0
    clock = _ItemClock(model, ages, rates, Z)
    with np.errstate(all="ignore"), ignore_warnings():
        check = np.asarray(clock.cs(np.ones(k), np.zeros(k)), dtype=float)
    # An item past the age any unit survives to fails in the first period from today, before the start.
    active = running & np.isfinite(check)
    if active.any():
        sub = _ItemClock(model, ages[active], rates[active], _rows(Z, active))
        horizon = float(lead) + np.arange(0, periods + 1, dtype=float)
        with np.errstate(all="ignore"), ignore_warnings():
            fc = surpyval.forecast(sub, age=np.zeros(int(active.sum())), horizon=horizon,
                                   limit=limits[active], alpha_ci=1.0 - INTERVAL_LEVEL)
        cum = np.asarray(fc.probability, dtype=float).reshape(int(active.sum()), periods + 1)
        if not np.all(np.isfinite(cum)):
            raise StrategyError("The linked model couldn't be evaluated at these items' ages.")
        cum = np.clip(cum, 0.0, 1.0)
        prob[active] = np.clip(cum[:, 1:] - cum[:, :1], 0.0, 1.0)
    each = np.diff(np.concatenate([np.zeros((k, 1)), prob], axis=1), axis=1)
    pmfs = spares.bernoulli_sum_pmfs(np.vstack([prob[:, -1:].T, np.clip(each, 0.0, 1.0).T]))
    lo, hi = (1.0 - INTERVAL_LEVEL) / 2, 1.0 - (1.0 - INTERVAL_LEVEL) / 2
    bands = [[_pmf_quantile(pmf, lo), _pmf_quantile(pmf, hi)] for pmf in pmfs]
    per_item = []
    for i, it in enumerate(items):
        row = {"id": it["id"], "prob_any": float(prob[i, -1]), "expected": float(prob[i, -1])}
        if item_periods:
            row["probability_by_period"] = [float(v) for v in prob[i]]
        per_item.append(row)
    out = {
        "expected": float(prob[:, -1].sum()),
        "interval": bands[0],
        "interval_level": INTERVAL_LEVEL,
        "interval_method": "exact",
        "per_item": per_item,
        "per_period": [float(v) for v in each.sum(axis=0)],
        "per_period_interval": bands[1:],
    }
    if year_groups is not None:
        out["yearly_interval"] = _window_intervals(prob, year_groups)
    out["_variance"] = _window_variances(prob, year_groups)
    if warranty:
        out.update(warranty_counts(limits, periods, lead))
    return out


def _pmf_quantile(pmf, q: float) -> float:
    """The smallest count whose cumulative chance reaches ``q``."""
    cdf = np.cumsum(pmf)
    return float(min(int(np.searchsorted(cdf, q - 1e-12)), len(pmf) - 1))


def _in_windows(prob, groups) -> np.ndarray:
    """Each item's chance of failing in each window (windows × items): its chance by the window's end less
    its chance by the start. ``prob``: its chance (items × periods) by the end of every period; ``groups``
    the periods (0-based) in each window."""
    return np.array([np.clip(prob[:, g[-1]] - (prob[:, g[0] - 1] if g[0] > 0 else 0.0), 0.0, 1.0) for g in groups])


def _window_variances(prob, years) -> dict:
    """The variance of the count of first failures over the horizon, in each year (None without years) and in
    each period, for the fit's uncertainty (fit_spread.py); not part of the answer."""
    def of(groups) -> list[float]:
        chance = _in_windows(prob, groups)
        return (chance * (1.0 - chance)).sum(axis=1).tolist()

    periods = range(prob.shape[1])
    return {"total": of([periods])[0], "yearly": of(years) if years else None, "per_period": of([[k] for k in periods])}


def _window_intervals(prob, groups) -> list[list[float]]:
    """Each window's exact P5–P95 count of first failures (``_in_windows``): Poisson-binomial over the items."""
    prob = np.asarray(prob, dtype=float)
    if not prob.size:
        return [[0.0, 0.0] for _ in groups]
    pmfs = spares.bernoulli_sum_pmfs(_in_windows(prob, groups))
    lo, hi = (1.0 - INTERVAL_LEVEL) / 2, 1.0 - (1.0 - INTERVAL_LEVEL) / 2
    return [[_pmf_quantile(pmf, lo), _pmf_quantile(pmf, hi)] for pmf in pmfs]


def _forecast_renewals(dist, ages, uses, rates, periods, items, *, weights=None, own_draws: bool = False) -> dict:
    """Failures with renewals, by Monte Carlo. ``weights`` (items × columns,
    optional) also tallies, per simulation and period, what each failure
    weighs in each column: a column of ones counts failures, a column of an
    item's parts per job counts the parts its failures use. The tally
    (sims × periods × columns) comes back as ``tally``, for per-period
    distributions (a class's spares demand, #407). ``own_draws``: each item draws from its own seeded
    stream, a fixed number a round, so a longer horizon only adds failures after the shorter one's and the
    first year reads the same in both."""
    n = len(items)
    sims = max(200, min(_SIMS, _MAX_DRAWS // max(n, 1)))
    rng = np.random.default_rng(12345)  # deterministic: same fleet -> same forecast

    counts = np.zeros(sims)
    per_item_counts = np.zeros(n)
    per_period = np.zeros(periods)
    tally = None
    if weights is not None:
        weights = np.asarray(weights, dtype=float).reshape(n, -1)
        tally = np.zeros((sims, periods, weights.shape[1]), dtype=np.float32)

    for i in range(n):
        a, u, rate = float(ages[i]), float(uses[i]), float(rates[i])
        if u <= 0:
            continue
        if own_draws:
            rng = np.random.default_rng([12345, i])
        sf_a = max(float(dist.sf(a)), 1e-12)
        ff_a = float(dist.ff(a))
        remaining = np.full(sims, u)
        # First failure: conditional residual life given survival to age a.
        draws = np.asarray(dist.qf(ff_a + rng.uniform(size=sims) * sf_a), dtype=float) - a
        draws = np.nan_to_num(draws, nan=np.inf, posinf=np.inf)
        alive = draws < remaining
        item_total = 0.0
        elapsed = np.where(alive, draws, np.inf)
        while alive.any():
            counts[alive] += 1
            item_total += float(alive.sum())
            if rate > 0:
                idx = np.minimum((elapsed[alive] / rate).astype(int), periods - 1)
                np.add.at(per_period, idx, 1.0)
                if tally is not None:
                    np.add.at(tally, (np.flatnonzero(alive), idx), weights[i])
            # Replacement: a fresh unit's full life.
            chance = rng.uniform(size=sims)[alive] if own_draws else rng.uniform(size=int(alive.sum()))
            fresh = np.asarray(dist.qf(chance), dtype=float)
            fresh = np.nan_to_num(fresh, nan=np.inf, posinf=np.inf)
            nxt = elapsed[alive] + fresh
            elapsed[alive] = nxt
            alive_idx = np.flatnonzero(alive)
            still = nxt < u
            alive[alive_idx] = still
        per_item_counts[i] = item_total / sims

    expected = float(counts.mean())
    p_lo, p_hi = np.percentile(counts, [5, 95])
    prob_any = _cond_prob(dist, ages, uses)
    out = {
        "expected": expected,
        "interval": [float(p_lo), float(p_hi)],
        "sims": sims,
        "per_item": [
            {"id": it["id"], "expected": float(per_item_counts[i]),
             "prob_any": float(prob_any[i])}
            for i, it in enumerate(items)
        ],
        "per_period": [float(x / sims) for x in per_period],
    }
    if tally is not None:
        out["tally"] = tally
    return out


_EVENT_SIMS = 4000
_MAX_EVENT_DRAWS = 4_000_000  # items × runs
_MAX_EVENTS = 20_000_000


def _renewal_events(dist, ages, rates, horizon: float) -> dict:
    """Every failure, with renewals, in a simulation over ``horizon`` periods:
    each failure's run (``sim``), time in periods from now (``t``, ascending) and
    item (``item``), for demand over any window (the spares stock levels, #31).

    Each item draws from its own seeded stream, a fixed number of draws per
    round, so a longer horizon only adds failures after the shorter one's: the
    same failures fall in the same window whatever the horizon (a longer lead
    time on one part leaves the others' answers as they were)."""
    n = len(ages)
    sims = max(500, min(_EVENT_SIMS, _MAX_EVENT_DRAWS // max(n, 1)))
    runs, times, which, total = [], [], [], 0
    for i in range(n):
        a, rate = float(ages[i]), float(rates[i])
        if rate <= 0 or horizon <= 0:
            continue
        use = rate * horizon
        rng = np.random.default_rng([12345, i])
        sf_a = max(float(dist.sf(a)), 1e-12)
        ff_a = float(dist.ff(a))
        elapsed = np.asarray(dist.qf(ff_a + rng.uniform(size=sims) * sf_a), dtype=float) - a
        elapsed = np.nan_to_num(elapsed, nan=np.inf, posinf=np.inf)
        alive = elapsed < use
        while alive.any():
            idx = np.flatnonzero(alive)
            runs.append(idx.astype(np.int32))
            times.append(elapsed[idx] / rate)
            which.append(np.full(idx.size, i, dtype=np.int32))
            total += idx.size
            if total > _MAX_EVENTS:
                raise StrategyError("Too many failures to simulate over this window: the lives are very short "
                                    "for the horizon.")
            fresh = np.asarray(dist.qf(rng.uniform(size=sims)[idx]), dtype=float)
            elapsed[idx] += np.maximum(np.nan_to_num(fresh, nan=np.inf, posinf=np.inf), 0.0)
            alive[idx] = elapsed[idx] < use
    if not runs:
        return {"sims": sims, "sim": np.zeros(0, np.int32), "t": np.zeros(0), "item": np.zeros(0, np.int32)}
    t = np.concatenate(times)
    order = np.argsort(t, kind="stable")
    return {"sims": sims, "sim": np.concatenate(runs)[order], "t": t[order], "item": np.concatenate(which)[order]}


def _poisson_interval(mean) -> np.ndarray:
    """``[[lower, upper], ...]``: the P5–P95 interval of Poisson counts."""
    from scipy.stats import poisson

    mean = np.atleast_1d(np.asarray(mean, dtype=float))
    ends = [np.where(mean > 0, poisson.ppf(q, np.maximum(mean, 1e-300)), 0.0) for q in _LEVELS]
    return np.column_stack(ends)
