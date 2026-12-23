"""The forecast of a fleet on a plain life distribution: its inputs, its memo,
the exact answers where there are any, and each item's expected failures.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter

import numpy as np

from backend.services import fleet_strategy, rbd_mixture
from backend.services.strategy import _model_from_params, StrategyError, fmt_num
from backend.units import unit_in_text
from backend.fitting import surpyval_extras
from backend.errors import client_message
from backend.warn_capture import ignore_warnings
from backend.optional import left_out

from backend.services.decisions.fleet.validation import item_rate, period_days
from backend.services.decisions.fleet.start import _lead
from backend.services.decisions.fleet.methods import (
    INTERVAL_LEVEL,
    _forecast_renewals,
    _cond_prob,
    _forecast_single,
    _period_limits,
    _poisson_interval,
    warranty_counts,
)
from backend.services.decisions.fleet.stock import _spares_or_reason
from backend.services.decisions.fleet.memo import _Memo


# The saved results a plain-life forecast reads; nothing else of the model is used.
_LIFE_RESULT_KEYS = ("params", "distribution_id", "extras", "unit", "base_distribution_id", "options", "data_range")

#: The share of the expected first failures at ages past the model's data from which the forecast says so.
PAST_DATA_SHARE = 0.1


def _life_model(results: dict):
    """The model's life: one distribution, or a mixture of two or more groups (built as a diagram's
    blocks build one, ``rbd_mixture``). Raises ``StrategyError`` for anything else."""
    if results.get("distribution_id") == rbd_mixture.MIXTURE_ID:
        try:
            return rbd_mixture.build(results, "The linked model")
        except rbd_mixture.MixtureError as exc:
            raise StrategyError(str(exc)) from None
    dist, _name = _model_from_params(results.get("distribution_id"), results.get("params"), results.get("extras"))
    return dist


def _past_data(dist, ages, uses, data_range, unit: str) -> str | None:
    """What to say when much of the forecast's first failures fall at ages no unit in the model's data
    reached (``data_range.last_seen``): how many of them, and the age the data stop at."""
    last = (data_range or {}).get("last_seen")
    if last is None or not np.isfinite(float(last)) or float(last) <= 0:
        return None
    last = float(last)
    ages, uses = np.asarray(ages, dtype=float), np.asarray(uses, dtype=float)
    with np.errstate(all="ignore"), ignore_warnings():
        total = float(np.sum(_cond_prob(dist, ages, uses)))
        inside = float(np.sum(_cond_prob(dist, ages, np.clip(last - ages, 0.0, uses))))
    past = total - inside
    if not total > 0 or past / total < PAST_DATA_SHARE:
        return None
    u = f" {unit_in_text(unit)}" if unit else ""
    return (f"{fmt_num(past)} of the {fmt_num(total)} expected first failures are at ages past the oldest in the "
            f"model's data ({fmt_num(last)}{u}). Past there the forecast rests on the fitted curve alone.")


class _LifeInputs:
    """Everything a plain-life forecast depends on."""

    def __init__(self, model_id, model_name, results, settings, items, item_periods, spares_opts):
        self.model_id, self.model_name, self.results = model_id, model_name, results
        self.settings, self.items = settings, items
        self.item_periods, self.spares_opts = item_periods, spares_opts

    def key(self) -> str:
        raw = json.dumps([self.model_id, self.model_name, self.results, self.settings, self.items,
                          bool(self.item_periods), self.spares_opts], sort_keys=True, default=str)
        return hashlib.sha256(raw.encode()).hexdigest()


_LIFE_MEMO = _Memo(256)


def _compute_life(inputs: _LifeInputs) -> dict:
    """A plain-life fleet's forecast (renewals or first failures) from its inputs alone."""
    results = inputs.results
    item_periods, spares_opts = inputs.item_periods, inputs.spares_opts
    if not results.get("params"):
        return {"status": "stale",
                "reason": "The linked model can't be evaluated as a plain distribution."}
    try:
        dist = _life_model(results)
    except StrategyError as exc:
        return {"status": "stale", "reason": client_message(exc)}

    settings = inputs.settings
    periods = int(settings.get("periods", 12))
    default_rate = float(settings.get("default_rate", 0) or 0)
    method = settings.get("method", "renewals")
    if method == "renewals" and (results.get("extras") or {}).get("p") is not None:
        # LFP: a fraction of the population never fails, so there is no
        # quantile function to draw replacement lives from.
        return {"status": "stale",
                "reason": "The linked model is a limited-failure-population fit - "
                          "renewals forecasting can't sample replacement lives from it. "
                          "Switch this forecast to the 'first failures' method."}
    items = inputs.items

    base = {
        "status": "ok",
        "method": method,
        "periods": periods,
        "period_label": settings.get("period_label", "months"),
        "model_name": inputs.model_name,
        "model_id": inputs.model_id,
        "model_kind": "life",
        "unit": results.get("unit", ""),
        "n_items": len(items),
        "rate_source": settings.get("rate_source", "manual"),
        "interval_level": INTERVAL_LEVEL,
    }
    if not items:
        return {**base, "expected": 0.0, "interval": [0.0, 0.0],
                "per_item": [], "per_period": [0.0] * periods}

    chosen = [item_rate(it, default_rate, base["rate_source"]) for it in items]
    ages = np.array([float(it["current_use"]) for it in items])
    rates = np.array([rate for rate, _basis in chosen])
    uses = rates * periods  # projected additional use over the whole horizon

    if method == "single":
        groups = fleet_strategy.count_years(periods, period_days(base["period_label"]))
        try:
            out = {**base, **_forecast_single(
                dist, ages, rates, periods, items, item_periods=item_periods, unit=base["unit"],
                limits=_period_limits(settings, items, ages, rates, periods, _lead(settings)), year_groups=groups,
                lead=_lead(settings))}
        except StrategyError as exc:
            return {"status": "stale", "reason": client_message(exc)}
        _add_count_years(out, "first_failures", groups, settings)
    else:
        # A warranty limit with replacements counted: a replacement is covered for
        # the rest of the original item's term, so each item's failures are
        # counted up to its warranty end (whichever limit comes first), replacements
        # included: its use over the horizon stops there. Run to failure from today
        # only (planned replacement and a later start simulate on their own clock).
        limits = _period_limits(settings, items, ages, rates, periods)
        warranty_note = None
        if limits is not None:
            if (settings.get("strategy") or "run_to_failure") == "age" or _lead(settings) > 0:
                warranty_note = ("The warranty limit isn't applied with planned replacement or a later start "
                                 "date: every failure in the horizon is counted.")
                limits = None
            else:
                uses = rates * np.minimum(float(periods), limits)
        try:
            out = {**base, **fleet_strategy.renewals(dist, ages, uses, rates, periods, items, settings,
                                                     _forecast_renewals, period_days(base["period_label"]))}
        except fleet_strategy.StrategyInputError as exc:
            return {"status": "stale", "reason": client_message(exc)}
        if (results.get("distribution_id") == "exponential" and not surpyval_extras(results.get("extras"))
                and (out.get("strategy") or {}).get("kind") == "run_to_failure"):
            _exact_constant_rate(out, dist, uses, rates, periods, settings.get("failure_cost"))
        if limits is not None:
            out.update(warranty_counts(limits, periods))
        if warranty_note:
            out["warnings"] = [*(out.get("warnings") or []), warranty_note]
    if method == "renewals":
        _item_expected(out, dist, ages, uses, settings, rates, limits)
    for row, (rate, basis) in zip(out["per_item"], chosen):
        row["rate_used"] = rate
        row["rate_basis"] = basis  # "estimated" | "manual" | "default"
    past = _past_data(dist, ages, uses, results.get("data_range"), base["unit"])
    if past:
        out["warnings"] = [*(out.get("warnings") or []), past]
    if results.get("covariance"):
        # A fitted model: its ranges allow for the fit's own uncertainty too (fit_spread.py).
        from backend.services.decisions.fleet import fit_spread

        exact = out.get("interval_method") == "exact"  # a constant rate (_exact_constant_rate)
        r = fit_spread.ratios(results, dist, ages, uses, [row.get("expected") for row in out["per_item"]],
                              constant_rate=exact)
        if r is not None:
            fit_spread.apply(out, r, settings.get("failure_cost"), poisson_counts=exact)
    if spares_opts:
        # Under planned replacement the parts needed include the planned ones.
        replace_at = (out.get("strategy") or {}).get("replace_at") if method == "renewals" else None
        opts = {**spares_opts, "_replace_at": replace_at} if replace_at else spares_opts
        out["spares"] = _spares_or_reason(opts, method, dist, ages, rates, periods, base["period_label"])
    return out


def _exact_constant_rate(out: dict, dist, uses, rates, periods: int, failure_cost) -> None:
    """A constant failure rate (an exponential model, run to failure): the
    count is Poisson with mean use / MTBF, whatever each item's age, so the
    expected failures and their 90% ranges are exact, not simulated. A
    simulation gave 9.96 for an exact 10 and monthly bars that wobbled
    (0.79 to 0.88) for a flat 0.83. The spares answer keeps its own runs."""
    mtbf = float(np.atleast_1d(dist.mean())[0])
    if not np.isfinite(mtbf) or mtbf <= 0:
        return
    uses = np.asarray(uses, dtype=float)
    per_period_mean = float(np.sum(np.asarray(rates, dtype=float))) / mtbf
    total = float(np.sum(uses)) / mtbf

    def spread(mean: float) -> dict:
        lo, hi = _poisson_interval(mean)[0]
        return {"expected": float(mean), "interval": [float(lo), float(hi)]}

    def block(mean: float) -> dict:
        failures = spread(mean)
        row = {"failures": failures, "planned": {"expected": 0.0, "interval": [0.0, 0.0]}, "parts": dict(failures)}
        if failure_cost is not None:
            row["cost"] = {"expected": failures["expected"] * failure_cost,
                           "interval": [v * failure_cost for v in failures["interval"]]}
        return row

    t = spread(total)
    out["expected"], out["interval"] = t["expected"], t["interval"]
    out["per_period"] = [per_period_mean] * periods
    for row, u in zip(out.get("per_item") or [], uses):
        row["expected"] = float(u) / mtbf
        row["prob_any"] = float(-np.expm1(-u / mtbf))  # a simulation's from a later start, else this already
    out["interval_method"] = "exact"
    st = out.get("strategy")
    if st:
        st["total"] = block(total)
        st["per_period"] = [{"period": k + 1, **block(per_period_mean)} for k in range(periods)]
        if st.get("yearly"):
            st["yearly"] = [{**y, **block(per_period_mean * (y["to_period"] - y["from_period"] + 1))}
                            for y in st["yearly"]]


# Distinct (age, use) pairs worked out exactly, and the renewals they may
# hold between them (the work grows with the renewals in each window); past
# either, each item's expected failures stay simulated, labelled so.
_EXACT_ITEM_GROUPS = 60
_EXACT_ITEM_RENEWALS = 100.0
# The same for its months: distinct items × periods × the lives each may use up (about two seconds).
_EXACT_PERIOD_CELLS = 700.0
# And from a later start or with planned replacement, where each period takes about twice as long.
_EXACT_WINDOW_CELLS = 300.0


def _item_expected(out: dict, dist, ages, uses, settings: dict, rates=None, limits=None) -> None:
    """Each item's expected failures in a renewals forecast, exact where it
    can be: run to failure from today, the renewal expectation from the
    item's age over its use in the horizon (RePyability's numerical count
    distribution, about 1e-6).
    A simulation's per-item mean could read below the same item's exact
    chance of failing (0.095 against 0.108 for a drive a month old), which
    can't be when replacements are counted. A later start or replacement at an
    age is exact the same way (:func:`_count_windows`), the item's chance of
    failing with it. Otherwise (too many distinct items, a life with no closed
    form) the figures stay simulated, are marked so with their run count, and
    never read below the item's chance of at least one failure. Sets
    ``per_item_method`` ("exact" or "simulated") and, when simulated,
    ``per_item_sims``, and ``prob_any_method`` where the chance is a
    simulation's too. With ``rates`` (use a period) and ``limits`` (each
    item's periods of warranty left, or None), the periods are counted exactly
    too where that's quick (:func:`_periods_expected`)."""
    rows = out.get("per_item") or []
    if out.get("interval_method") == "exact":  # a constant rate: already exact (_exact_constant_rate)
        out["per_item_method"] = "exact"
        return
    st = out.get("strategy") or {}
    plain = (st.get("kind") or "run_to_failure") == "run_to_failure" and not float(settings.get("_lead") or 0.0) > 0
    if not plain and rates is not None and _count_windows(out, dist, ages, rates, _lead(settings)):
        return
    keys = sorted({(float(a), float(u)) for a, u in zip(ages, uses) if u > 0})
    means = None
    if plain and len(keys) <= _EXACT_ITEM_GROUPS:
        try:
            mean_life = float(np.atleast_1d(dist.mean())[0])
        except Exception:  # noqa: BLE001 - no finite mean: simulate
            left_out("fleet._item_expected")
            mean_life = float("nan")
        work = sum(u / mean_life + 1.0 for _a, u in keys) if np.isfinite(mean_life) and mean_life > 0 else np.inf
        if work <= _EXACT_ITEM_RENEWALS:
            from repyability import NonRepairable

            try:
                part = NonRepairable(dist, unplanned_cost=1.0, planned_cost=0.0)
                with np.errstate(all="ignore"), ignore_warnings():
                    means = {k: float(part.cost_distribution(k[1], age=k[0]).expected_failures) for k in keys}
            except (ValueError, TypeError, NotImplementedError, ArithmeticError, AttributeError):
                means = None
            if means is not None and not all(np.isfinite(v) and v >= 0 for v in means.values()):
                means = None
    if means is not None:
        for row, a, u in zip(rows, ages, uses):
            row["expected"] = means[(float(a), float(u))] if u > 0 else 0.0
        out["per_item_method"] = "exact"
        _add_up(out, sum(row["expected"] for row in rows))
        months = _periods_expected(part, mean_life, ages, rates, limits, len(out.get("per_period") or []))
        if months is not None:
            _set_periods(out, months, settings.get("failure_cost"))
        return
    out["per_item_method"] = "simulated"
    if not plain:
        out["prob_any_method"] = "simulated"
    if out.get("sims"):
        out["per_item_sims"] = int(out["sims"])
    for row in rows:
        p = row.get("prob_any")
        if p is not None and row.get("expected") is not None and row["expected"] < p:
            row["expected"] = float(p)


def _count_windows(out: dict, dist, ages, rates, lead: float) -> bool:
    """A renewals forecast from a later start (``lead`` periods from today) or with planned replacement,
    counted exactly from each item's age now (RePyability's ``cost_by_window``, about 1e-6): its chance of
    failing, its expected failures and its planned replacements between the start and the end of the
    horizon, and the fleet's totals, periods and cost from them. A 10-year-old pump's chance of failing in a
    year read 1.7% from the simulation's 2,000 runs, for an exact 2.0%. The ranges stay the simulation's own.
    False, with nothing changed, when it can't be done, or not quickly."""
    from repyability import NonRepairable

    st = out.get("strategy") or {}
    every = float(st["replace_at"]) if st.get("kind") == "age" and st.get("replace_at") else None
    periods = len(out.get("per_period") or [])
    ages, rates = np.asarray(ages, dtype=float), np.asarray(rates, dtype=float)
    same = Counter((float(a), float(r)) for a, r in zip(ages, rates) if r > 0)
    if periods < 1 or len(same) > _EXACT_ITEM_GROUPS:
        return False
    try:
        mean_life = float(np.atleast_1d(dist.mean())[0])
    except Exception:  # noqa: BLE001 - no finite mean: simulate
        left_out("fleet._count_windows")
        return False
    if not np.isfinite(mean_life) or mean_life <= 0:
        return False
    cycle = mean_life if every is None else min(mean_life, every)
    if sum(r * (lead + periods) / cycle + 1.0 for _a, r in same) > _EXACT_ITEM_RENEWALS:
        return False
    policy = {} if every is None else {"every": every, "resets": True}
    months = sum(periods * (1.0 + r * (lead + periods) / cycle) for _a, r in same) <= _EXACT_WINDOW_CELLS
    each: dict = {}
    failures, planned = np.zeros(periods), np.zeros(periods)

    def windows(age: float, rate: float, stops) -> list:
        with np.errstate(all="ignore"), ignore_warnings():
            found = part.cost_by_window([rate * k for k in stops if k > 0], age=age, **policy).windows
        return found[1:] if lead > 0 else found  # what happens before the start isn't counted

    try:
        part = NonRepairable(dist, unplanned_cost=1.0, planned_cost=0.0)
        for (age, rate), n in same.items():
            whole = windows(age, rate, [lead, lead + periods])[0]
            each[(age, rate)] = (1.0 - float(whole.probabilities[0].sum()), float(whole.expected_failures),
                                 float(whole.expected_planned))
            if months and periods > 1:
                counted = windows(age, rate, [lead + k for k in range(periods + 1)])
                failures += n * np.array([float(w.expected_failures) for w in counted])
                planned += n * np.array([float(w.expected_planned) for w in counted])
    except (ValueError, TypeError, NotImplementedError, ArithmeticError, AttributeError):
        return False
    if not all(np.isfinite(v) and v >= -1e-9 for got in each.values() for v in got):
        return False
    rows = out.get("per_item") or []
    for row, a, r in zip(rows, ages, rates):
        chance, fails, plans = each.get((float(a), float(r)), (0.0, 0.0, 0.0))
        row["prob_any"], row["expected"] = min(max(chance, 0.0), 1.0), max(fails, 0.0)
        if "planned" in row:
            row["planned"] = max(plans, 0.0)
    total = (sum(row["expected"] for row in rows), sum(row.get("planned") or 0.0 for row in rows))
    if periods == 1:
        by_period, exact = [total], True
    elif months:
        by_period, exact = list(zip(failures.tolist(), planned.tolist())), True
    else:  # each period's share as the simulation has it, brought to the exact totals
        ran = [(b["failures"]["expected"], b["planned"]["expected"]) for b in st.get("per_period") or []]
        f, g = (t / sum(v) if sum(v) > 0 else 0.0 for t, v in zip(total, zip(*ran)))
        by_period, exact = [(a * f, b * g) for a, b in ran], False
    _set_counts(out, total, by_period)
    out["per_item_method"] = out["expected_method"] = "exact"
    if exact:
        out["per_period_method"] = "exact"
    return True


def _set_counts(out: dict, total, by_period) -> None:
    """The fleet's total, periods and years set to these expected ``(failures, planned)`` counts, with the
    parts and the cost they come to. The ranges stay as they are."""
    st = out.get("strategy") or {}
    failure_cost, planned_cost = float(st.get("failure_cost") or 0.0), float(st.get("planned_cost") or 0.0)

    def to(block: dict, fails: float, plans: float) -> None:
        for key, value in (("failures", fails), ("planned", plans), ("parts", fails + plans),
                           ("cost", fails * failure_cost + plans * planned_cost)):
            if isinstance(block.get(key), dict):
                block[key] = {**block[key], "expected": float(value)}

    out["expected"] = float(total[0])
    out["per_period"] = [float(f) for f, _p in by_period]
    if isinstance(out.get("planned"), dict):
        out["planned"] = {**out["planned"], "expected": float(total[1]), "per_period": [float(p) for _f, p in by_period]}
    to(st.get("total") or {}, *total)
    for block, (fails, plans) in zip(st.get("per_period") or [], by_period):
        to(block, fails, plans)
    for year in st.get("yearly") or []:
        inside = by_period[int(year["from_period"]) - 1:int(year["to_period"])]
        to(year, sum(f for f, _p in inside), sum(p for _f, p in inside))


def _periods_expected(part, mean_life: float, ages, rates, limits, periods: int) -> list[float] | None:
    """The fleet's expected failures in each period, exact: each distinct item's from its age, run to
    failure, counted up to its warranty end (RePyability's ``cost_by_window``). None when there are too
    many to count quickly: the months then stay the simulation's, brought to the exact total. A month
    of a 12-month forecast read 78.4 and the same month of a 24-month one 78.9, for an exact 78.3."""
    if rates is None or periods < 1:
        return None
    ends = np.full(len(ages), float(periods)) if limits is None else np.minimum(float(periods), limits)
    same = Counter((float(a), float(r), float(e)) for a, r, e in zip(ages, rates, ends) if r > 0 and e > 0)
    if sum(np.ceil(e) * (1.0 + r * e / mean_life) for _a, r, e in same) > _EXACT_PERIOD_CELLS:
        return None
    total = np.zeros(periods)
    try:
        for (age, rate, end), n in same.items():
            stops = [float(k) for k in range(1, int(np.ceil(end)))] + [end]
            with np.errstate(all="ignore"), ignore_warnings():
                counted = part.cost_by_window([rate * k for k in stops], age=age).windows
            total[:len(stops)] += n * np.array([float(w.expected_failures) for w in counted])
    except (ValueError, TypeError, NotImplementedError, ArithmeticError, AttributeError):
        return None
    return total.tolist() if np.all(np.isfinite(total)) and np.all(total >= 0) else None


def _set_periods(out: dict, months: list[float], failure_cost) -> None:
    """The periods' and years' expected failures, parts and cost set to the exact ``months``, which add
    up to the total already set. Run to failure, every failure is a part and a failure's cost. The
    ranges stay the simulation's own."""
    counted = sum(months)
    months = [m * float(out["expected"]) / counted for m in months] if counted > 0 else months  # 1e-6 apart

    def to(block: dict, exact: float) -> None:
        for key, value in (("failures", exact), ("parts", exact), ("cost", exact * float(failure_cost or 0.0))):
            if isinstance(block.get(key), dict) and block[key].get("expected") is not None:
                block[key] = {**block[key], "expected": value}

    out["per_period"] = list(months)
    out["per_period_method"] = "exact"
    st = out.get("strategy") or {}
    for block, exact in zip(st.get("per_period") or [], months):
        to(block, exact)
    for year in st.get("yearly") or []:
        to(year, sum(months[int(year["from_period"]) - 1:int(year["to_period"])]))


def _add_up(out: dict, exact: float) -> None:
    """The fleet's total, months, years and cost brought to the items' exact sum, so a budget's lines add
    up: the simulation's total differs from it by its noise (1,154 for an exact 1,149.9), and its months
    share that noise. The ranges stay the simulation's own."""
    ran = float(out.get("expected") or 0.0)
    if not (ran > 0 and exact > 0):
        return
    f = exact / ran
    out["expected"] = float(exact)
    out["per_period"] = [v * f for v in out.get("per_period") or []]
    out["expected_method"] = "exact"
    st = out.get("strategy") or {}
    for block in [st.get("total") or {}, *(st.get("per_period") or []), *(st.get("yearly") or [])]:
        for key in ("failures", "parts", "cost"):
            if isinstance(block.get(key), dict) and block[key].get("expected") is not None:
                block[key] = {**block[key], "expected": block[key]["expected"] * f}


def _add_count_years(out: dict, kind: str, groups, settings: dict) -> None:
    """A first-failures or repairable forecast's years and, with the cost of a
    failure, its cost: the ``strategy`` block the renewals forecast has."""
    out["strategy"] = fleet_strategy.from_counts(
        kind, out, groups, out.pop("yearly_interval", None), period_days(out.get("period_label")),
        settings.get("failure_cost"))
