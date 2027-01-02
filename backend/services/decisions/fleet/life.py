"""The forecast of a fleet on a plain life distribution: its inputs, its memo,
the exact answers where there are any, and each item's expected failures.
"""

from __future__ import annotations

import hashlib
import json
from functools import partial

import numpy as np

from backend.services import fleet_strategy, rbd_mixture
from backend.services.strategy import _model_from_params, StrategyError, fmt_num
from backend.units import unit_in_text
from backend.fitting import surpyval_extras
from backend.errors import client_message
from backend.warn_capture import ignore_warnings

from backend.services.decisions.fleet import counts
from backend.services.decisions.fleet.validation import item_rate, period_days
from backend.services.decisions.fleet.start import _lead
from backend.services.decisions.fleet.methods import (
    INTERVAL_LEVEL,
    _forecast_renewals,
    _cond_prob,
    _forecast_single,
    _period_limits,
    _poisson_interval,
    own_use,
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


def _past_data(dist, ages, start, end, data_range, unit: str) -> str | None:
    """What to say when much of the forecast's first failures (each item's own, between ``start`` and ``end``
    more use) fall at ages no unit in the model's data reached (``data_range.last_seen``): how many of them,
    and the age the data stop at."""
    last = (data_range or {}).get("last_seen")
    if last is None or not np.isfinite(float(last)) or float(last) <= 0:
        return None
    last = float(last)
    ages, start, end = (np.asarray(v, dtype=float) for v in (ages, start, end))

    def by(use) -> float:
        return float(np.sum(_cond_prob(dist, ages, use)))

    with np.errstate(all="ignore"), ignore_warnings():
        total = by(end) - by(start)
        past = by(end) - by(np.clip(last - ages, start, end))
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
        # How many failed and how many were still running in the data it was fitted to; None when it was typed in.
        "model_split": results.get("split"),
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

    lead = _lead(settings)
    if method == "single":
        limits = _period_limits(settings, items, ages, rates, periods, lead)
        groups = fleet_strategy.count_years(periods, period_days(base["period_label"]))
        try:
            out = {**base, **_forecast_single(
                dist, ages, rates, periods, items, item_periods=item_periods, unit=base["unit"],
                limits=limits, year_groups=groups, lead=lead)}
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
            if (settings.get("strategy") or "run_to_failure") == "age" or lead > 0:
                warranty_note = ("The warranty limit isn't applied with planned replacement or a later start "
                                 "date: every failure in the horizon is counted.")
                limits = None
            else:
                uses = rates * np.minimum(float(periods), limits)
        try:
            out = {**base, **fleet_strategy.renewals(dist, ages, uses, rates, periods, items, settings,
                                                     partial(_forecast_renewals, own_draws=True),
                                                     period_days(base["period_label"]))}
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
        _work_out(out, dist, ages, rates, settings, limits)
    for row, (rate, basis) in zip(out["per_item"], chosen):
        row["rate_used"] = rate
        row["rate_basis"] = basis  # "estimated" | "manual" | "default"
    every = (out.get("strategy") or {}).get("replace_at")
    stop = own_use(ages, rates, lead, limits, every)
    past = _past_data(dist, ages, np.minimum(rates * lead, stop), np.minimum(rates * (lead + periods), stop),
                      results.get("data_range"), base["unit"])
    if past:
        out["warnings"] = [*(out.get("warnings") or []), past]
    variance = out.pop("_variance", None)
    if results.get("covariance"):
        # A fitted model: its ranges allow for the fit's own uncertainty too (fit_spread.py).
        from backend.services.decisions.fleet import fit_spread

        fit_spread.widen(out, results, dist, ages, rates, stop, lead=lead, every=every, variance=variance)
    if spares_opts:
        # Under planned replacement the parts needed include the planned ones.
        opts = {**spares_opts, "_replace_at": every, "_plan_from": lead} if method == "renewals" and every \
            else spares_opts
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
    out["interval_method"] = out["yearly_method"] = out["per_period_method"] = "exact"
    out["constant_rate"] = True
    st = out.get("strategy")
    if st:
        st["total"] = block(total)
        st["per_period"] = [{"period": k + 1, **block(per_period_mean)} for k in range(periods)]
        if st.get("yearly"):
            st["yearly"] = [{**y, **block(per_period_mean * (y["to_period"] - y["from_period"] + 1))}
                            for y in st["yearly"]]


def _work_out(out: dict, dist, ages, rates, settings: dict, limits=None) -> None:
    """A renewals forecast's figures worked out instead of simulated, where that's quick (``counts``): each
    item's expected failures and planned replacements (and, from a later start or with planned replacement,
    its chance of failing), the fleet's total, its years and its periods, each with its 90% range.

    A simulation's figures could not be read side by side: an item's expected failures below its own chance
    of failing (0.095 against 0.108), a year at 3.01 on its own and 3.04 inside ten.

    Says which are exact: ``per_item_method``, ``expected_method`` and ``interval_method`` (the total),
    ``yearly_method`` and ``per_period_method``. Where the periods are too many, their shares of each year
    (or of the total) stay the simulation's, brought to it. Too many distinct items, or a life with no
    closed form: everything stays simulated, marked so with its runs (``per_item_sims``, and
    ``prob_any_method`` where the chance is a simulation's too), and never read below the item's chance of
    at least one failure."""
    rows = out.get("per_item") or []
    if out.get("constant_rate"):  # already exact (_exact_constant_rate)
        out["per_item_method"] = "exact"
        return
    st = out.get("strategy") or {}
    every = float(st["replace_at"]) if st.get("kind") == "age" and st.get("replace_at") else None
    lead, periods = _lead(settings), len(out.get("per_period") or [])
    from_today = every is None and lead <= 0  # an item's chance is then the model's own
    years = [[k - 1 for k in range(y["from_period"], y["to_period"] + 1)] for y in st.get("yearly") or []]
    got = counts.count(dist, ages, rates, periods, years, lead=lead, every=every, ends=limits)
    if got is None:
        out["per_item_method"] = "simulated"
        if not from_today:
            out["prob_any_method"] = "simulated"
        if out.get("sims"):
            out["per_item_sims"] = int(out["sims"])
        for row in rows:
            p = row.get("prob_any")
            if p is not None and row.get("expected") is not None and row["expected"] < p:
                row["expected"] = float(p)
        return
    last = np.full(len(rows), float(periods)) if limits is None else np.minimum(limits, float(periods))
    for row, a, r, end in zip(rows, ages, rates, last):
        chance, fails, plans = got.each.get((float(a), float(r), float(end)), (0.0, 0.0, 0.0))
        row["expected"] = max(fails, 0.0)
        if not from_today:
            row["prob_any"] = min(max(chance, 0.0), 1.0)
        if "planned" in row:
            row["planned"] = max(plans, 0.0)
    total = np.array([sum(row["expected"] for row in rows), sum(row.get("planned") or 0.0 for row in rows)])

    def adding_up(blocks) -> np.ndarray:  # (failures, planned) in each, 1e-6 apart from the total
        each = np.array([joint.mean() for joint in blocks])
        sums = each.sum(axis=0)
        return each * np.where(sums > 0, total / np.where(sums > 0, sums, 1.0), 1.0)

    by_year = None if got.years is None else adding_up(got.years)
    if got.periods is not None:
        by_period = adding_up(got.periods)
    else:
        ran = np.array([(b["failures"]["expected"], b["planned"]["expected"]) for b in st.get("per_period") or []])
        by_period = np.zeros(ran.shape)
        for group, share in zip(years, by_year) if by_year is not None else [(range(periods), total)]:
            part = ran[list(group)]
            sums = part.sum(axis=0)
            by_period[list(group)] = np.where(sums > 0, part * share / np.where(sums > 0, sums, 1.0),
                                              share / len(part))
    if got.periods is not None or by_year is None:
        by_year = np.array([by_period[g].sum(axis=0) for g in years])
    _set_counts(out, total, by_period, by_year, got)
    out["per_item_method"] = out["expected_method"] = out["interval_method"] = "exact"
    if got.years is not None:
        out["yearly_method"] = "exact"
    if got.periods is not None:
        out["per_period_method"] = "exact"


def _set_counts(out: dict, total, by_period, by_year, got) -> None:
    """The fleet's total, periods and years set to these expected ``(failures, planned)`` counts, with the
    parts and the cost they come to, and to the ranges of ``got`` (``counts.Counts``) where it has them."""
    st = out.get("strategy") or {}
    failure_cost, planned_cost = float(st.get("failure_cost") or 0.0), float(st.get("planned_cost") or 0.0)
    weighs = {"failures": (1.0, 0.0), "planned": (0.0, 1.0), "parts": (1.0, 1.0), "cost": (failure_cost, planned_cost)}

    def to(block: dict, expected, joint) -> None:
        for key, (a, b) in weighs.items():
            if isinstance(block.get(key), dict):
                block[key] = {**block[key], "expected": float(a * expected[0] + b * expected[1])}
                if joint is not None:
                    block[key]["interval"] = joint.interval(a, b)

    out["expected"], out["interval"] = float(total[0]), got.total.interval(1.0)
    out["per_period"] = [float(f) for f, _p in by_period]
    if isinstance(out.get("planned"), dict):
        out["planned"] = {**out["planned"], "expected": float(total[1]), "interval": got.total.interval(0.0, 1.0),
                          "per_period": [float(p) for _f, p in by_period]}
    to(st.get("total") or {}, total, got.total)
    for blocks, expected, joints in ((st.get("per_period"), by_period, got.periods),
                                     (st.get("yearly"), by_year, got.years)):
        for k, (block, value) in enumerate(zip(blocks or [], expected)):
            to(block, value, None if joints is None else joints[k])
    # The spread of each count of failures, for the fit's uncertainty (fit_spread.py); not part of the answer.
    out["_variance"] = {"total": got.total.variance(),
                        "yearly": None if got.years is None else [joint.variance() for joint in got.years],
                        "per_period": None if got.periods is None else [joint.variance() for joint in got.periods]}


def _add_count_years(out: dict, kind: str, groups, settings: dict) -> None:
    """A first-failures or repairable forecast's years and, with the cost of a
    failure, its cost: the ``strategy`` block the renewals forecast has."""
    out["strategy"] = fleet_strategy.from_counts(
        kind, out, groups, out.pop("yearly_interval", None), period_days(out.get("period_label")),
        settings.get("failure_cost"))
