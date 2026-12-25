"""Optimal replacement: the age-based preventive-replacement interval with the
lowest long-run cost rate, its range, and the saving against run to failure.
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

from backend.fitting import param_values, surpyval_extras
from backend.units import unit_in_text

from repyability.non_repairable import NonRepairable

from backend.optional import left_out

from backend.services.decisions.strategy.common import (
    StrategyError,
    _GRID_POINTS,
    _PARAM_BOUNDS_LEVEL,
    _clean,
    _model_from_params,
    _param_bounds,
    _scalar,
    fmt_num,
)


#: Below this share of the run-to-failure cost, a saving is too small to act on.
_MIN_SAVING = 0.005


def _replacement_point(model, cp: float, cu: float, lfp: bool) -> dict:
    """The best replacement age for one model and one pair of costs.

    The model-time maths is the reliability library's: the best age, the cost
    rate at an age and the mean life all come from it. ``candidate`` is the age
    it found whether or not it pays; ``beneficial`` says whether it beats
    running to failure by more than :data:`_MIN_SAVING`."""
    nr = NonRepairable(model)
    nr.set_costs_planned_and_unplanned(cp, cu)
    try:
        t_opt = _scalar(nr.find_optimal_replacement())
    except Exception:
        left_out("strategy._replacement_point")
        t_opt = None
    if t_opt is not None and t_opt <= 0:
        t_opt = None

    mttf = None if lfp else _scalar(model.mean())
    if lfp:
        rtf_rate = 0.0
    else:
        rtf_rate = cu / mttf if mttf and mttf > 0 else None

    opt_rate = None
    if t_opt:
        with np.errstate(all="ignore"):
            opt_rate = _scalar(nr.cost_rate(t_opt))

    savings = 0.0
    if opt_rate is not None and rtf_rate:
        savings = (rtf_rate - opt_rate) / rtf_rate
    # Preventive replacement only helps with a wear-out (increasing-hazard)
    # trend; otherwise the "optimum" is spurious (e.g. the memoryless
    # exponential) and run-to-failure is correct.
    beneficial = bool(t_opt and savings > _MIN_SAVING)
    return {
        "nr": nr,
        "candidate": t_opt,
        "candidate_savings": savings,
        "optimal_time": t_opt if beneficial else None,
        "optimal_cost_rate": opt_rate if beneficial else None,
        "run_to_failure_cost_rate": rtf_rate,
        "mttf": mttf,
        "savings": savings if beneficial else 0.0,
        "beneficial": beneficial,
    }


#: Ages the quick look tries, evenly spaced on a log scale, over this many decades below the age all but one in a
#: million have failed by.
_QUICK_AGES, _QUICK_DECADES = 2400, 8


def _quick_age(model, cp: float, cu: float) -> float:
    """About what age is best for ``model``, to well within a thousandth: inf where running to failure is, nan where it
    can't tell. The cost rate is tried at many ages in one go, which takes a hundredth of the time of
    :func:`_replacement_point`. It's for choosing which models are worth that, never an answer itself."""
    try:
        with np.errstate(all="ignore"):
            last = _scalar(model.qf(1 - 1e-6))
            ages = last * np.logspace(-_QUICK_DECADES, 0, _QUICK_AGES)
            alive = np.asarray(model.sf(ages), dtype=float)
            # The mean time to a replacement at each age: the area under the reliability, in steps.
            time = ages[0] + np.concatenate([[0.0], np.cumsum(np.diff(ages) * (alive[1:] + alive[:-1]) / 2)])
            rate = (cp * alive + cu * (1 - alive)) / time
            i, to_failure = int(np.argmin(rate)), cu / time[-1]
    except Exception:
        left_out("strategy._quick_age")
        return math.nan
    saving = 1 - rate[i] / to_failure
    if not np.all(np.isfinite(rate)) or abs(saving - _MIN_SAVING) < _MIN_SAVING / 10:
        return math.nan  # too near to say whether it pays
    if saving < _MIN_SAVING:
        return math.inf
    if not 0 < i < _QUICK_AGES - 1:
        return math.nan
    before, at, after = rate[i - 1:i + 2]  # the lowest point of the curve through the three
    bend = before - 2 * at + after
    step = math.log(ages[1] / ages[0])
    return float(ages[i] * math.exp(step * (before - after) / (2 * bend))) if bend > 0 else float(ages[i])


def _no_optimum_reason(distribution_id: str, params: list, extras: Optional[dict], point: dict) -> str:
    """Why no replacement age pays, as a short code:

    * ``constant_failure_rate`` — an Exponential model (no ageing at all);
    * ``no_wear_out`` — a Weibull with shape (beta) of 1 or less;
    * ``small_saving`` — a best age exists but saves next to nothing;
    * ``no_minimum`` — the cost rate never dips below run-to-failure.
    """
    plain = not surpyval_extras(extras)
    if distribution_id == "exponential" and plain:
        return "constant_failure_rate"
    if distribution_id == "weibull" and plain:
        try:
            beta = param_values(distribution_id, params)[1]
        except Exception:
            left_out("strategy._no_optimum_reason")
            beta = None
        if beta is not None and beta <= 1:
            return "no_wear_out"
    if point["candidate"] and point["candidate_savings"] > 0:
        return "small_saving"
    return "no_minimum"


def _no_optimum_text(reason: str, distribution_id: str, params: list, point: dict, unit_s: str) -> str:
    """The no-optimum answer as labelled numbers and the reason code's fact, no advice."""
    lead = "Optimal replacement age: none; minimum cost rate: run to failure"
    if reason == "constant_failure_rate":
        return f"{lead}. Failure rate: constant (exponential)."
    if reason == "no_wear_out":
        beta = param_values(distribution_id, params)[1]
        trend = "falls with age" if beta < 1 else "failure rate is constant"
        return f"{lead}. Shape β = {fmt_num(beta)} ({trend})."
    if reason == "small_saving":
        return (f"{lead}. Best age about {fmt_num(point['candidate'])}{unit_s}: cost-rate saving vs run to failure "
                f"below the {_MIN_SAVING:.1%} threshold.")
    return f"{lead}. Cost rate: no minimum below run to failure."


def _replacement_range(
    distribution_id: str,
    params: list,
    extras: Optional[dict],
    cp: float,
    cu: float,
    lfp: bool,
    point: dict,
    unit_s: str,
) -> tuple[Optional[dict], str]:
    """How far the best age moves across the parameters' confidence bounds.

    Each parameter that carries bounds is moved to its lower and then its upper
    bound, the others held at their estimates, and the best age is found again
    (by the same library call as the answer itself). That is a sensitivity
    range, not a confidence interval for the age: it is said so in the note.
    Returns ``(range, note)``; the range is None when no parameter has bounds.
    """
    cases = []
    for i, param in enumerate(params or []):
        bounds = _param_bounds(param)
        if bounds is None:
            continue
        for which, value in zip(("lower", "upper"), bounds):
            moved = list(params)
            moved[i] = {**param, "value": value}
            try:
                model, _name = _model_from_params(distribution_id, moved, extras)
                at = _replacement_point(model, cp, cu, lfp)
            except Exception:
                left_out("strategy._replacement_range")
                continue
            cases.append({
                "param": param.get("name"),
                "bound": which,
                "value": float(value),
                "beneficial": at["beneficial"],
                "optimal_time": at["optimal_time"],
                "savings": at["savings"],
            })
    if not cases:
        return None, (
            "No range for the best age: the parameters came without confidence bounds, so "
            "there is nothing to show how far it could move."
        )

    ages = [c["optimal_time"] for c in cases if c["beneficial"]]
    if point["beneficial"]:
        ages.append(point["optimal_time"])
    lower, upper = (min(ages), max(ages)) if ages else (None, None)
    pct = f"{_PARAM_BOUNDS_LEVEL:.0%}"

    def named(case: dict) -> str:
        return f"{case['param']} at its {case['bound']} bound ({fmt_num(case['value'])})"

    pays = [c for c in cases if c["beneficial"]]
    fails = [c for c in cases if not c["beneficial"]]
    # Labelled values only (no reading of them): the best age, or the minimum-cost
    # policy, with each parameter at the ends of its bounds.
    if point["beneficial"]:
        note = (
            f"Optimum with each parameter at its {pct} bounds, one at a time: "
            f"{fmt_num(lower)} to {fmt_num(upper)}{unit_s}."
        )
        if fails:
            note += (
                f" Minimum cost rate with {' or '.join(named(c) for c in fails)}: run to failure."
            )
    elif pays:
        best = "; ".join(
            f"with {named(c)}, best age {fmt_num(c['optimal_time'])}{unit_s}, cost rate "
            f"−{c['savings']:.0%} vs run to failure" for c in pays
        )
        note = f"Optimum with each parameter at its {pct} bounds, one at a time: {best}."
    else:
        note = (
            f"Optimum with each parameter at its {pct} bounds, one at a time: run to failure at every end."
        )
    note += " A sensitivity check, not a confidence interval for the age."
    return {
        "lower": lower,
        "upper": upper,
        "level": _PARAM_BOUNDS_LEVEL,
        "label": f"Optimum with each parameter at its {pct} bounds",
        "method": "each parameter at its lower and upper confidence bound, one at a time (sensitivity)",
        "always_beneficial": bool(point["beneficial"] and not fails),
        "cases": cases,
    }, note


def optimal_replacement(
    distribution_id: str,
    params: list,
    planned_cost: Optional[float],
    unplanned_cost: Optional[float],
    unit: Optional[str] = None,
    extras: Optional[dict] = None,
    use_per_year: Optional[float] = None,
    units: Optional[float] = None,
    covariance: Optional[list] = None,
    current_interval: Optional[float] = None,
) -> dict:
    """Age-based preventive-replacement interval that minimises the cost rate.

    ``planned_cost`` (cp) is the cost of a planned replacement, ``unplanned_cost``
    (cu) the cost of an unplanned (failure) replacement; 0 < cp < cu.

    The answer assumes the costs are fixed, a replacement makes the item as
    good as new, and replacing takes no time. Where the parameters carry
    confidence bounds (``ci`` on each, as a fitted model's do),
    ``optimal_time_range`` says how far the best age moves across them; where
    they carry none it is None and ``optimal_time_range_note`` says so. When
    no age pays, ``reason`` says why in a word and ``recommendation`` in a
    sentence. ``optimal_time_interval`` is the 90% two-sided interval on the
    best age from the fit's parameter uncertainty (``covariance``, the fit's,
    in SurPyval's parameter order; a one-parameter model needs only its
    bounds), with its method (strategy_uncertainty.py); None without one,
    when ``optimal_time_range`` (each parameter at its bounds, one at a time)
    is the sensitivity check left.

    ``block`` is the other policy engineers compare: every unit replaced at
    fixed times (block or group replacement), failures replaced as they
    come; its best interval and cost rate use the reliability library's
    renewal count (``NonRepairable.failures``). With ``use_per_year`` (model
    time units a unit runs in a year) the saving comes back a year, per unit
    and, with ``units``, for the fleet.

    With ``current_interval`` (the replacement age in use now, in the model's unit)
    ``current`` gives the cost rate at it and how far that is above the lowest
    cost rate (:func:`_current_point`), and the curve reaches it. Without one
    there is no ``current`` and every other number is the same.
    """
    if planned_cost is None or unplanned_cost is None:
        raise StrategyError("Enter both the planned and unplanned costs.")
    cp, cu = float(planned_cost), float(unplanned_cost)
    if not (np.isfinite(cp) and np.isfinite(cu)):
        raise StrategyError("Enter both the planned and unplanned costs as numbers.")
    if cp < 0 or cu < 0:
        raise StrategyError("A cost can't be negative. Enter each cost as an amount above 0.")
    if cp == 0:
        raise StrategyError(
            "Enter a planned cost above 0. If a planned replacement cost nothing it would always "
            "be worth doing straight away, so there is no best age to find."
        )
    if cp >= cu:
        raise StrategyError(
            "The unplanned (failure) cost must be higher than the planned cost. If a failure "
            "costs no more than a planned replacement, replacing early can't save anything. For equipment "
            "that's repaired when it fails, a repairable model gives the best overhaul interval."
        )

    now = _positive_or_none(current_interval, "The interval now")
    model, name = _model_from_params(distribution_id, params, extras)
    # A limited failure population: a fraction 1 - p never fails. RePyability
    # (0.9+) handles it: no replacement age beats running to failure, whose
    # long-run cost rate is 0 — the units still running are, more and more,
    # the ones that never will fail.
    # Read as the model was built (``p`` or SurPyval 0.23's ``lfp_p``).
    p_fail = surpyval_extras(extras).get("lfp_p", 1.0)
    lfp = p_fail < 1.0
    point = _replacement_point(model, cp, cu, lfp)
    nr, t_opt, mttf = point["nr"], point["candidate"], point["mttf"]
    beneficial, savings = point["beneficial"], point["savings"]

    # Time grid for the cost-rate curve: focus around the optimum / 95th pct
    # (of the units that fail, for a limited failure population).
    try:
        hi = _scalar(model.qf(0.95 * p_fail))
    except Exception:
        left_out("strategy.optimal_replacement")
        hi = None
    hi = hi or (mttf * 2 if mttf else 1.0)
    if t_opt and 0 < t_opt < hi * 5:
        hi = max(hi, t_opt * 1.6)
    if not hi or hi <= 0:
        hi = (mttf * 2) if mttf else 1.0
    if now is not None:
        hi = max(hi, now * 1.05)
    grid = np.linspace(hi / 100.0, hi, _GRID_POINTS)
    with np.errstate(all="ignore"):
        cost = np.asarray(nr.cost_rate(grid), dtype=float)

    unit_s = f" {unit_in_text(unit)}" if unit else ""
    reason = None
    if lfp and not beneficial:
        reason = "some_never_fail"
        recommendation = (
            "Optimal replacement age: none; minimum cost rate: run to failure. "
            f"Limited failure population: {1 - p_fail:.0%} of units never fail."
        )
    elif beneficial:
        recommendation = (
            f"Optimal replacement age: about {fmt_num(t_opt)}{unit_s}. "
            f"Cost-rate saving vs run to failure: {savings:.0%}."
        )
    else:
        reason = _no_optimum_reason(distribution_id, params, extras, point)
        recommendation = _no_optimum_text(reason, distribution_id, params, point, unit_s)

    time_range, range_note = _replacement_range(
        distribution_id, params, extras, cp, cu, lfp, point, unit_s
    )
    from backend.services import strategy_uncertainty

    interval = None if lfp else strategy_uncertainty.replacement_interval(
        distribution_id, params, extras, covariance, lambda m: _replacement_point(m, cp, cu, False),
        lambda m: _quick_age(m, cp, cu))
    interval_note = _interval_note(interval, unit_s)
    a_year = _positive_or_none(use_per_year, "The use a year")
    fleet = _positive_or_none(units, "The number of units")
    yearly = None
    if a_year is not None:
        rtf = point["run_to_failure_cost_rate"]
        best = point["optimal_cost_rate"] if beneficial else rtf
        yearly = {
            "use_per_year": a_year,
            "units": fleet,
            "cost_per_year": None if best is None else best * a_year,
            "run_to_failure_per_year": None if rtf is None else rtf * a_year,
            "saving_per_year": None if best is None or rtf is None else (rtf - best) * a_year,
        }
        if fleet is not None:
            for key in ("cost_per_year", "run_to_failure_per_year", "saving_per_year"):
                yearly[f"fleet_{key}"] = None if yearly[key] is None else yearly[key] * fleet

    current = {} if now is None else {"current": _current_point(nr, now, point, a_year)}
    return {
        "distribution": name,
        "unit": (unit or "").strip(),
        "planned_cost": cp,
        "unplanned_cost": cu,
        **current,
        "mttf": mttf,
        "beneficial": beneficial,
        "optimal_time": point["optimal_time"],
        "optimal_cost_rate": point["optimal_cost_rate"],
        "run_to_failure_cost_rate": point["run_to_failure_cost_rate"],
        "savings": savings,
        "reason": reason,
        "recommendation": recommendation,
        "optimal_time_range": time_range,
        "optimal_time_range_note": range_note,
        "optimal_time_interval": interval,
        "optimal_time_interval_note": interval_note,
        "yearly": yearly,
        "curve": {"t": grid.tolist(), "cost_rate": _clean(cost)},
    }


def _current_point(nr, now: float, point: dict, use_per_year: Optional[float]) -> dict:
    """The replacement age in use now: its long-run ``cost_rate`` (the same library call as the curve's),
    and ``above_minimum``, the share by which that is above the lowest cost rate. ``minimum`` says what
    the lowest one is: ``optimum``, or ``run_to_failure`` where no age pays. ``above_minimum`` is None
    where the lowest is 0 (some units never fail). With a use a year, ``cost_per_year`` too."""
    with np.errstate(all="ignore"):
        rate = _scalar(nr.cost_rate(now))
    minimum = "optimum" if point["beneficial"] else "run_to_failure"
    lowest = point["optimal_cost_rate"] if point["beneficial"] else point["run_to_failure_cost_rate"]
    out = {"interval": now, "cost_rate": rate, "minimum": minimum,
           "above_minimum": (rate - lowest) / lowest if rate is not None and lowest else None}
    if use_per_year is not None:
        out["cost_per_year"] = None if rate is None else rate * use_per_year
    return out


def _interval_note(interval: Optional[dict], unit_s: str) -> str:
    """The interval on the best age in labelled values, with its method; or why there is none."""
    if interval is None:
        return ("No 90% interval on the best age: it needs the fit's parameter uncertainty (a maximum-likelihood "
                "fit of a plain distribution to data, opened as a saved model).")

    def end(key: str) -> str:
        return "run to failure" if interval[f"{key}_run_to_failure"] else f"{fmt_num(interval[key])}{unit_s}"

    text = f"Best age, 90% two-sided: {end('lower')} to {end('upper')}."
    if interval.get("draws"):
        text += (f" Method: {interval['draws']} parameter sets drawn from the fit's covariance (normal on the log "
                 "scale), the best age found for each, 5th to 95th percentile; a set whose minimum-cost policy is "
                 "run to failure counts as longer than any age")
        share = interval.get("share_run_to_failure") or 0
        text += f" ({share:.0%} of sets)." if share else "."
    else:
        text += " Method: the parameter's 90% two-sided interval, carried through."
    return text


def _positive_or_none(value, label: str) -> Optional[float]:
    if value in (None, ""):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise StrategyError(f"{label} must be a number.") from None
    if not (math.isfinite(v) and v > 0):
        raise StrategyError(f"{label} must be more than 0.")
    return v
