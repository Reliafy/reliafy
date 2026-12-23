"""A fleet's spares question: how many to hold over the lead time, and the
wait for a part, read off the forecast's own demand distribution.
"""

from __future__ import annotations

import numpy as np

from backend.services import fleet_strategy
from backend.services import renewal_counts
from backend.services import spares
from backend.services.strategy import StrategyError
from backend.errors import client_message, client_reason
from backend.warn_capture import ignore_warnings
from backend.optional import left_out

from backend.services.decisions.fleet.methods import _ItemClock, _renewal_events


def _spares_or_reason(opts, method, model, ages, rates, periods, label, *, Z=None, weights=None) -> dict:
    """``spares_answer``, or why it can't be worked out (the forecast still stands)."""
    try:
        return spares_answer(opts, method, model, ages, rates, periods, label, Z=Z, weights=weights)
    except StrategyError as exc:
        return {"status": "error", "reason": client_message(exc)}
    except Exception as exc:  # noqa: BLE001 - a model refusing these values
        left_out("fleet._spares_or_reason")
        reason = client_reason(exc, "the model refused these values", where="fleet spares")
        return {"status": "error", "reason": f"The spares answer couldn't be worked out: {reason}"}


def _amount(v: float, label: str) -> str:
    word = label.rstrip("s") if v == 1 and label.endswith("s") else label
    return f"{v:g} {word}"


def spares_answer(opts: dict, method: str, model, ages, rates, periods: int, label: str, *, Z=None,
                  weights=None) -> dict:
    """How many of the replacement part to hold: now, and for a window starting at
    each period. ``method``: renewals (``model`` a distribution), single (first
    failures, ``model`` a distribution or a covariate model with ``Z``) or
    repairable (a recurrent model; ``weights`` each item's rate factor from
    its own history, as the forecast uses)."""
    level = opts.get("service_level") or spares.DEFAULT_SERVICE_LEVEL
    per = float(opts.get("per_failure") or 1.0)
    review = float(opts.get("review") or 0.0)
    repairable = bool(opts.get("repairable")) and opts.get("turnaround") is not None
    lead = opts.get("lead_time")
    base = {"service_level": level, "per_failure": per, "period_label": label}
    if repairable:
        protect, lead_len = float(opts["turnaround"]), None
        window = f"the repair turnaround ({_amount(protect, label)})"
        base.update(repairable=True, turnaround=protect)
    elif lead is None:
        return {**base, "status": "needs_lead_time",
                "summary": ("Set how long a repair takes (the turnaround) to see how many to hold." if opts.get("repairable")
                            else "Set the replacement part's lead time to see how many to hold.")}
    else:
        protect, lead_len = float(lead) + review, float(lead)
        window = (f"the lead time and review period ({_amount(protect, label)})" if review
                  else f"the lead time ({_amount(protect, label)})")
        base.update(lead_time=float(lead), review=review)
    ages = np.asarray(ages, dtype=float)
    rates = np.asarray(rates, dtype=float)
    starts = np.arange(periods, dtype=float)
    bounds = [(s, s + protect) for s in starts] + ([(s, s + lead_len) for s in starts] if lead_len is not None else [])
    bounds.append((0.0, float(periods)))  # the whole horizon: the year's demand (spares_year's rule)
    horizon = max(float(periods), (periods - 1) + protect)
    split = None
    planned_in_hold = 0.0  # planned replacements in the hold's window (already in the year's demand)

    running = int(np.count_nonzero(rates > 0))
    if method == "renewals" and opts.get("_replace_at"):
        # Stock is counted from today; planned replacement begins with the forecast, which may start later.
        plan_from = float(opts.get("_plan_from") or 0.0)
        events = fleet_strategy.simulate(model, ages, rates, horizon, float(opts["_replace_at"]), plan_from=plan_from)
        demand = [spares.Demand.from_samples(spares.window_demand(events, a, b) * per) for a, b in bounds]
        fails = ~np.asarray(events["planned"], dtype=bool)
        _wait_in_runs(demand[:periods], events, bounds, per, running, repairable, fails=fails, exact=False)
        hi = int(np.searchsorted(events["t"], float(periods), side="left"))
        planned = np.asarray(events["planned"][:hi], dtype=float)
        split = float(planned.sum()) * per / max(events["sims"], 1)
        in_hold = int(np.searchsorted(events["t"], protect, side="left"))
        planned_in_hold = float(np.asarray(events["planned"][:in_hold], dtype=float).sum()) * per / max(events["sims"], 1)
        basis = (f"From {events['sims']:,} simulated runs, counting planned replacements at age "
                 f"{opts['_replace_at']:g}{' from the start of the forecast' if plan_from > 0 else ''} as well as failures.")
    elif method == "renewals" and spares.constant_hazard(model) is not None:
        # A constant rate renews to the same rate: each item's failures over a stretch are Poisson with
        # rate x use, whatever its age, so the fleet's count is Poisson and the answer exact (SPC-J02: the
        # simulation gave a 9.2% run-out chance where the exact one is 9.52%).
        lam = spares.constant_hazard(model)
        use = float(np.clip(rates, 0.0, None).sum())
        means = [lam * use * (b - a) for a, b in bounds]
        demand = [spares.Demand.from_pmf(spares.poisson_pmf(mu), per) for mu in means]
        alike = np.unique(rates[rates > 0]).size <= 1
        for k in range(periods):
            demand[k].with_waiting(spares.Waiting(
                running, per, exact=alike,
                short=lambda st, mu=means[k], units=running: spares.poisson_short(mu, units, st, per)))
        basis = "Exact, given the model: a constant failure rate, so the count, replacements included, is Poisson."
    elif method == "renewals":
        events = _renewal_events(model, ages, rates, horizon)
        demand = [spares.Demand.from_samples(spares.window_demand(events, a, b) * per) for a, b in bounds]
        # A pool's waits are exact for one constant rate, the same for each item; a shortfall is
        # counted run by run, so it is exact (given the runs) for any life.
        alike = spares.constant_hazard(model) is not None and np.unique(rates[rates > 0]).size <= 1
        _wait_in_runs(demand[:periods], events, bounds, per, running, repairable, exact=alike or not repairable)
        basis = f"From {events['sims']:,} simulated runs, counting replacements that fail again."
        now_exact = True
        for k in {0, periods} if lead_len is not None else {0}:  # the window starting now: the stock to hold now
            found = _count_from_now(model, ages, rates, bounds[k][1])
            if found is None:
                now_exact = False
                continue
            demand[k] = spares.Demand.from_pmf(found, per).with_waiting(demand[k].waiting)
        if now_exact:
            basis = ("The stock to hold now is exact, given the model; later windows and the year's demand are from "
                     f"{events['sims']:,} simulated runs. Replacements that fail again are counted.")
    elif method == "single":
        clock = _ItemClock(model, ages, rates, Z)
        cuts = sorted({x for ab in bounds for x in ab})
        running = rates > 0
        surv = {}
        for x in cuts:
            if x <= 0:
                surv[x] = np.ones(len(ages))
                continue
            with np.errstate(all="ignore"), ignore_warnings():
                s = np.asarray(clock.cs(np.full(len(ages), x), np.zeros(len(ages))), dtype=float)
            surv[x] = np.where(running, np.clip(np.nan_to_num(s, nan=0.0, posinf=0.0), 0.0, 1.0), 1.0)
        probs = np.array([np.clip(surv[a] - surv[b], 0.0, 1.0) for a, b in bounds])
        demand = [spares.Demand.from_pmf(pmf, per) for pmf in spares.bernoulli_sum_pmfs(probs)]
        basis = "Exact, given the model: each item fails at most once (first failures)."
    else:
        def cum(x):
            with np.errstate(all="ignore"):
                lam = np.asarray(model.cif(ages + rates * x), dtype=float) - np.asarray(model.cif(ages), dtype=float)
            w = np.ones(len(ages)) if weights is None else np.asarray(weights, dtype=float)
            return np.nan_to_num(lam, nan=0.0, posinf=0.0) * w

        cache: dict = {}
        means = []
        for a, b in bounds:
            for x in (a, b):
                if x not in cache:
                    cache[x] = cum(x).sum() if x > 0 else 0.0
            means.append(max(0.0, cache[b] - cache[a]))
        demand = [spares.Demand.from_pmf(spares.poisson_pmf(mu), per) for mu in means]
        for k in range(periods):
            a, b = bounds[k]
            grid = np.array([cum(x) - cum(a) for x in np.linspace(a, b, 5)])  # (5 times, items)
            units = int(np.count_nonzero(grid[-1] > 0))
            scale = max(float(np.abs(grid).max(initial=0.0)), 1e-300)
            up = grid[:, grid[-1] > 0]
            alike = up.size == 0 or float(np.abs(up - up[:, :1]).max()) <= 1e-9 * scale
            steady = alike and (up.size == 0 or float(np.abs(up[:, 0] - up[-1, 0] * np.linspace(0, 1, 5)).max())
                                <= 1e-9 * scale)
            mu = means[k]
            demand[k].with_waiting(spares.Waiting(
                units, per, exact=steady if repairable else alike,
                short=lambda st, mu=mu, units=units: spares.poisson_short(mu, units, st, per)))
        basis = "Poisson, given the model: every repeat failure is counted."
    year = demand.pop()
    protects = demand[:periods]
    leads = demand[periods:] if lead_len is not None else [None] * periods
    now = spares.answer(protects[0], leads[0], opts.get("stock"), level, opts.get("unit_cost"))
    year_out = _year_answer(year, now, opts.get("stock"), periods, label, split, repairable, planned_in_hold)
    plan = [{"period": k + 1, "hold": protects[k].hold(level, repairable),
             "reorder_at": leads[k].quantile(level) if leads[k] is not None else None,
             "expected_demand": protects[k].mean} for k in range(periods)]
    # The headline is for a window starting now; when a later one needs more
    # (items wearing out), it says so, so it agrees with the table by period.
    rising = None
    peak = max((p["hold"] for p in plan), default=now["hold"])
    if peak > now["hold"]:
        first = next(p["period"] for p in plan if p["hold"] > now["hold"])
        rising = {"hold": peak, "from_period": first,
                  "peak_period": next(p["period"] for p in plan if p["hold"] == peak)}
    words = None
    if rising is not None:
        # One step up: "from quarter 2"; more than one: "by quarter 4" (the table has each).
        one_step = rising["peak_period"] == rising["from_period"]
        words = (peak, f"{'from' if one_step else 'by'} {_period_word(label)} {rising['peak_period']}")
    return {**base, "status": "ok", "window": protect, **now, "per_period": plan, "basis": basis, "year": year_out,
            **({"hold_rising": rising} if rising else {}),
            "summary": spares.sentence(now, level, window, repairable=repairable, review=review > 0,
                                       rising=words)}


def _count_from_now(model, ages, rates, span: float):
    """The fleet's failures over the next ``span`` periods, each replaced by a new one, worked out
    (``renewal_counts``) rather than read off runs: a stock level is a step, and the runs' noise can
    put it on the wrong side. None when an item's count can't be."""
    each = [renewal_counts.count_pmf(model, float(age), float(rate) * span)
            for age, rate in zip(ages, rates) if rate > 0]
    return None if any(pmf is None for pmf in each) else renewal_counts.together(each)


def _wait_in_runs(demand, events, bounds, per: float, units: int, repairable: bool, *, fails=None,
                  exact: bool) -> None:
    """Each window's units waiting for a spare, from simulated runs: a pool's ``units`` items, or a
    shortfall counted run by run (a unit down once the stock is used up fails no more)."""
    t = events["t"]
    for d, (a, b) in zip(demand, bounds):
        lo, hi = np.searchsorted(t, [a, b], side="left")
        if repairable:
            d.with_waiting(spares.Waiting(units, per, exact=exact))
            continue
        sim, item = events["sim"][lo:hi], events["item"][lo:hi]
        down = None if fails is None else fails[lo:hi]
        d.with_waiting(spares.Waiting(units, per, exact=exact, short=lambda st, sim=sim, item=item, down=down:
                                      spares.runs_short(sim, item, per, events["sims"], st, down)))


def _year_answer(year, now: dict, stock, periods: int, label: str, planned, repairable: bool,
                 planned_in_hold: float = 0.0) -> dict:
    """The demand over the whole forecast and what to buy for it (``services.spares_year``'s rule):
    order now = hold - in stock; buy = expected demand + the hold's buffer (the hold less the planned
    replacements in its window, already in the demand) - in stock, rounded up, and a high case with the
    top of the demand's 90% two-sided range in place of the expected. A repairable pool isn't bought by
    the year.

    The range is the 5th to the 95th percentile (``levels``: 90% two-sided, like every other range).
    The high case never falls below the expected: a rare part's demand is skewed, so its upper
    percentile can sit below its mean (0 when the expected use is 0.1), and a "high case" under the
    base case read as a mistake (SPC-J02)."""
    from backend import levels
    from backend.services import spares_year

    mean = year.mean
    low, high = year.quantile(levels.Q_LOW), year.quantile(levels.Q_HIGH)
    out = {"periods": periods, "period_label": label, "mean": mean, "low": low, "high": high,
           "level": levels.LEVEL, "rule": spares_year.RULE}
    if planned is not None:
        out.update(planned=planned, failures=max(0.0, mean - planned))
    if stock is not None and not repairable:
        have = float(stock)
        base = spares_year.buy(mean, now["hold"], planned_in_hold, have)
        out.update(order_now=max(0.0, now["hold"] - have), buy=base,
                   buy_high_case=max(base, spares_year.buy(high, now["hold"], planned_in_hold, have)))
    return out


def _period_word(label: str) -> str:
    """'quarters' -> 'quarter': one period, in running text."""
    text = str(label or "periods").strip()
    return text[:-1] if text.endswith("s") and len(text) > 1 else text
