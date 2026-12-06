"""Decision-support tools for reliability engineering ("Strategy").

Built on SurPyval + RePyability:

* ``optimal_replacement`` — the age-based preventive-replacement interval that
  minimises the long-run cost rate given planned vs. unplanned costs, with the
  saving versus a run-to-failure policy.
* ``compare_two`` — put two models side by side on the decision metrics.
* ``failure_finding`` — the inspection interval for a hidden failure.
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np
import pandas as pd

from backend.fitting import DISTRIBUTIONS, FitError, nonparametric_range_message, param_values, surpyval_extras
from backend.services import model_units
from backend.units import singular_unit, unit_in_text, with_unit
from repyability.non_repairable import NonRepairable
from surpyval import KaplanMeier, logrank

_GRID_POINTS = 200
_EPS = 1e-12
_TRAPZ = getattr(np, "trapezoid", None) or np.trapz


class StrategyError(ValueError):
    """Raised when a strategy tool can't be run with the given inputs."""


def _clean(arr) -> list:
    out = []
    for v in np.atleast_1d(np.asarray(arr, dtype=float)):
        out.append(float(v) if np.isfinite(v) else None)
    return out


def fmt_num(value) -> str:
    """A number for a sentence: 3 significant figures, with thousands
    separators for everyday magnitudes (whole units from 1,000) and scientific
    notation for very small or large ones — never rounded to "0" as a fixed
    ``,.0f`` would ("check about every 0 hours")."""
    v = float(value)
    if not np.isfinite(v) or v == 0:
        return f"{v:g}"
    if abs(v) < 1e-3 or abs(v) >= 1e9:
        return f"{v:.3g}"
    if abs(float(f"{v:.3g}")) >= 1000:
        return f"{v:,.0f}"
    return f"{v:.3g}"


def _plain(value: float, sig: int = 3) -> str:
    """A number in plain figures at any size, never scientific notation: 2.01e-7 → "0.000000201",
    50000 → "50,000"."""
    v = float(value)
    if not np.isfinite(v) or v == 0:
        return f"{v:g}"
    digits = max(0, sig - 1 - int(math.floor(math.log10(abs(v)))))
    text = f"{round(v, digits):,.{digits}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _scalar(value) -> Optional[float]:
    try:
        v = float(np.atleast_1d(value)[0])
        return v if np.isfinite(v) else None
    except Exception:
        return None


def _life_metrics(model) -> dict:
    """B10 / median / MTTF for a fitted model (the numbers engineers quote)."""
    metrics = {"b10": None, "median": None, "mttf": None}
    try:
        metrics["b10"] = _scalar(model.qf(0.10))
    except Exception:
        pass
    try:
        metrics["median"] = _scalar(model.qf(0.50))
    except Exception:
        pass
    try:
        metrics["mttf"] = _scalar(model.mean())
    except Exception:
        pass
    return metrics


def _model_from_params(distribution_id: str, params: list, extras: dict | None = None):
    entry = DISTRIBUTIONS.get(distribution_id)
    if entry is None:
        raise StrategyError(
            f"'{distribution_id}' isn't a supported parametric distribution."
        )
    dist = entry["dist"]
    if not params:
        raise StrategyError("The model is missing its parameters.")
    try:
        # By SurPyval name; an unrecognised name is refused, never read by position.
        values = param_values(distribution_id, params)
    except FitError as exc:
        raise StrategyError(str(exc)) from None
    # Extra fitted quantities from fit options (offset gamma, LFP p, ZI f0)
    # rebuild the model exactly as it was fitted (LFP p is SurPyval's lfp_p).
    try:
        return dist.from_params(values, **surpyval_extras(extras)), entry["name"]
    except Exception as exc:
        raise StrategyError(str(exc)) from exc


#: Below this share of the run-to-failure cost, a saving is too small to act on.
_MIN_SAVING = 0.005

#: The confidence level of the bounds a fitted model's parameters carry.
_PARAM_BOUNDS_LEVEL = 0.90  # two-sided, the app's rule (backend.levels); saved fits are read at it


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


def _param_bounds(param) -> Optional[tuple[float, float]]:
    """The confidence bounds a parameter carries (``ci: [lower, upper]``), or
    None when it has none that can be used. Bounds are only ever read, never
    made up: a parameter that was typed in has none."""
    if not isinstance(param, dict):
        return None
    ci = param.get("ci")
    if not isinstance(ci, (list, tuple)) or len(ci) != 2:
        return None
    try:
        lower, upper, value = float(ci[0]), float(ci[1]), float(param["value"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (np.isfinite(lower) and np.isfinite(upper) and lower < upper):
        return None
    if not lower <= value <= upper:
        return None
    return lower, upper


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
            beta = None
        if beta is not None and beta <= 1:
            return "no_wear_out"
    if point["candidate"] and point["candidate_savings"] > 0:
        return "small_saving"
    return "no_minimum"


def _no_optimum_text(reason: str, distribution_id: str, params: list, point: dict, unit_s: str) -> str:
    lead = "Replacing on age doesn't pay for this model"
    close = "Replace on failure (run to failure)."
    if reason == "constant_failure_rate":
        return (
            f"{lead}. Its failure rate is constant: an old item is no more likely to fail "
            "than a new one, so swapping it early only adds the cost of the replacement. "
            f"{close}"
        )
    if reason == "no_wear_out":
        beta = param_values(distribution_id, params)[1]
        if beta < 1:
            why = (
                f"Its shape (beta = {fmt_num(beta)}) is below 1, so the failure rate falls with "
                "age: an item that has survived is less likely to fail than a new one."
            )
        else:
            why = (
                "Its shape (beta) is 1, so the failure rate is constant: an old item is no "
                "more likely to fail than a new one."
            )
        return f"{lead}. {why} Swapping it early only adds the cost of the replacement. {close}"
    if reason == "small_saving":
        return (
            f"{lead} at these costs. The best age (about {fmt_num(point['candidate'])}{unit_s}) "
            f"would save less than {_MIN_SAVING:.1%} against running to failure, too little to "
            "act on: the item wears out slowly, or a planned replacement costs nearly as much "
            f"as a failure. {close}"
        )
    return (
        f"{lead} at these costs. The long-run cost keeps falling the longer the item is left in "
        f"service and never drops below the cost of running to failure, so there is no best age. "
        f"{close}"
    )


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
            "costs no more than a planned replacement, replacing early can't save anything."
        )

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
        hi = None
    hi = hi or (mttf * 2 if mttf else 1.0)
    if t_opt and 0 < t_opt < hi * 5:
        hi = max(hi, t_opt * 1.6)
    if not hi or hi <= 0:
        hi = (mttf * 2) if mttf else 1.0
    grid = np.linspace(hi / 100.0, hi, _GRID_POINTS)
    with np.errstate(all="ignore"):
        cost = np.asarray(nr.cost_rate(grid), dtype=float)

    unit_s = f" {unit_in_text(unit)}" if unit else ""
    reason = None
    if lfp and not beneficial:
        reason = "some_never_fail"
        recommendation = (
            f"No replacement age pays off: {1 - p_fail:.0%} of units never fail (a limited "
            "failure population), so the longer a unit runs, the likelier it's one of them. "
            "Over the long run, replacing on failure costs next to nothing per unit time — "
            "replace on failure (run-to-failure)."
        )
    elif beneficial:
        recommendation = (
            f"Replace preventively at about {fmt_num(t_opt)}{unit_s}. "
            f"This lowers the long-run cost rate by {savings:.0%} versus "
            f"run-to-failure."
        )
    else:
        reason = _no_optimum_reason(distribution_id, params, extras, point)
        recommendation = _no_optimum_text(reason, distribution_id, params, point, unit_s)

    time_range, range_note = _replacement_range(
        distribution_id, params, extras, cp, cu, lfp, point, unit_s
    )
    from backend.services import strategy_uncertainty

    interval = None if lfp else strategy_uncertainty.replacement_interval(
        distribution_id, params, extras, covariance, lambda m: _replacement_point(m, cp, cu, False))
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

    return {
        "distribution": name,
        "unit": (unit or "").strip(),
        "planned_cost": cp,
        "unplanned_cost": cu,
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


# ---------------------------------------------------------------------------
# One planned replacement of one unit: as planned, now, later or skipped (gap 2.6, decision 005 Q8)
# ---------------------------------------------------------------------------

_OPTION_LABELS = {"replace": "As planned", "now": "Now", "defer": "Deferred", "skip": "Skipped"}


def _num_in(value, label: str, *, positive: bool = False, minimum: Optional[float] = None) -> Optional[float]:
    if value in (None, ""):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise StrategyError(f"{label} must be a number.") from None
    if not math.isfinite(v) or (positive and v <= 0) or (minimum is not None and v < minimum):
        raise StrategyError(f"{label} must be {'more than 0' if positive else f'at least {minimum:g}'}.")
    return v


def replacement_options(
    distribution_id: str,
    params: list,
    planned_cost,
    unplanned_cost,
    age,
    due_in,
    every,
    delay=None,
    unit: Optional[str] = None,
    extras: Optional[dict] = None,
) -> dict:
    """One unit and its next planned replacement: do it as planned, now, ``delay`` later, or skip it.

    The plan replaces the unit on fixed times, the next ``due_in`` from now and the following one ``every``
    after that; a failure is replaced at once at the unplanned cost. Each option's expected cost runs to the
    following planned replacement, where every option has a new unit in, so they compare like for like
    (RePyability's ``compare_replacement_options``, exact, undiscounted). With ``delay``, what the slip adds
    this time (the chance of failing first and the expected cost, ``delay_effect``) and, if every replacement
    may slip that much, to the long-run age-replacement plan at ``every`` (``slack_effect``). Labelled
    numbers only; nothing is saved."""
    from repyability.non_repairable import NonRepairable

    from backend.services import repy_compat

    cp = _num_in(planned_cost, "The planned cost", positive=True)
    cu = _num_in(unplanned_cost, "The unplanned (failure) cost", positive=True)
    if cp is None or cu is None:
        raise StrategyError("Enter both the planned and unplanned costs.")
    a = _num_in(age, "The unit's age now", minimum=0.0)
    d = _num_in(due_in, "The time to the planned replacement", positive=True)
    e = _num_in(every, "The plan's interval", positive=True)
    late = _num_in(delay, "The delay", positive=True)
    if a is None:
        raise StrategyError("Enter the unit's age now.")
    if e is None or d is None:
        raise StrategyError("Enter the plan's interval and the time to the planned replacement.")
    if d > e:
        raise StrategyError("The planned replacement must be due within one interval: the time to it can't be longer "
                            "than the plan's interval.")
    model, name = _model_from_params(distribution_id, params, extras)
    part = NonRepairable(model)
    part.set_costs_planned_and_unplanned(cp, cu)
    try:
        got = repy_compat.next_replacement_options(part, age=a, due_in=d, every=e, delay=late)
    except (ValueError, NotImplementedError) as exc:
        raise StrategyError(f"This model can't be worked out here: {exc}") from None
    comp = got["comparison"]
    options = []
    for o in comp.options:
        options.append({
            "kind": o.kind,
            "label": _OPTION_LABELS.get(o.kind, str(o.name)) + (f" by {fmt_num(late)}" if o.kind == "defer" and late else ""),
            "time": None if o.time is None else float(o.time),
            "price": None if o.price is None else float(o.price),
            "cost": float(o.cost),
            "saving": float(o.saving),
        })
    out = {
        "kind": "replacement_options",
        "distribution": name,
        "unit": (unit or "").strip(),
        "planned_cost": cp, "unplanned_cost": cu, "age": a, "due_in": d, "every": e, "delay": late,
        "horizon": float(comp.horizon),
        "options": options,
        "lowest": options[[o.kind for o in comp.options].index(comp.best.kind)]["label"],
        "method": "Exact (RePyability), not simulated; undiscounted.",
        "assumptions": [
            "The plan replaces the unit on fixed times; a failure is replaced at once at the unplanned cost.",
            "Each option's expected cost runs to the following planned replacement, where every option has a new unit.",
            "Replacing takes no time and makes the unit as good as new.",
        ],
    }
    if late:
        out["assumptions"].append("Every replacement late: the plan read as age replacement at its interval, each one "
                                  "done that much late (long-run cost rate and chance of failing first).")
        de, sl = got["delay"], got["slack"]
        out["delay_effect"] = {
            "delay": late,
            "failure_probability_planned": float(de.failure_probability_planned),
            "failure_probability_delayed": float(de.failure_probability_done),
            "added_failure_probability": float(de.added_failure_probability),
            "added_cost": float(de.added_cost),
        }
        out["slack_effect"] = {
            "interval": e, "slack": late,
            "risk_on_time": float(sl.risk_on_time), "risk_at_limit": float(sl.risk_at_limit),
            "added_risk": float(sl.added_risk),
            "cost_rate_on_time": float(sl.cost_rate_on_time), "cost_rate_at_limit": float(sl.cost_rate_at_limit),
            "added_cost_rate": float(sl.added_cost_rate),
        }
    return out


# ---------------------------------------------------------------------------
# Compare two models (which item is more reliable?)
# ---------------------------------------------------------------------------


def _crossing(grid: np.ndarray, sf: np.ndarray, level: float) -> Optional[float]:
    """First time the (decreasing) survival curve drops to ``level``."""
    sf = np.asarray(sf, dtype=float)
    below = np.where(sf <= level)[0]
    if below.size == 0:
        return None
    i = int(below[0])
    if i == 0:
        return float(grid[0])
    s0, s1, t0, t1 = sf[i - 1], sf[i], grid[i - 1], grid[i]
    if s0 == s1:
        return float(t1)
    return float(t0 + (s0 - level) / (s0 - s1) * (t1 - t0))


def _side_hi(spec: dict) -> Optional[float]:
    if spec.get("kind") == "nonparametric":
        x = np.asarray(spec.get("x") or [], dtype=float)
        x = x[np.isfinite(x)]
        return float(x.max()) if x.size else None
    model, _ = _model_from_params(spec.get("distribution_id"), spec.get("params"), spec.get("extras"))
    try:
        return _scalar(model.qf(0.99))
    except NotImplementedError:
        return None  # LFP models have no quantile function; grid falls back.


def _eval_side(spec: dict, grid: np.ndarray) -> dict:
    """Evaluate one side of a comparison (parametric model or KM of raw data)."""
    label = spec.get("label") or "Model"
    if spec.get("kind") == "nonparametric":
        raw = np.asarray(spec.get("x") or [], dtype=float)
        c = spec.get("c")
        c = None if c is None else np.asarray(c, dtype=float)
        # A time below 0, or a failure at 0, named by its place in the data:
        # the Kaplan-Meier curve would otherwise give a life below 0.
        same = c is not None and c.size == raw.size
        refused = nonparametric_range_message({"x": raw, "c": c if same else None}, "Kaplan-Meier", ranges=False)
        if refused:
            raise StrategyError(f"{label}: {refused}")
        x = raw[np.isfinite(raw)]
        if x.size == 0:
            raise StrategyError(f"{label}: no usable data values.")
        fit_kwargs: dict = {"x": x}
        if same:
            fit_kwargs["c"] = c[np.isfinite(raw)].astype(int)
        elif c is not None and c.size == x.size:
            fit_kwargs["c"] = c.astype(int)
        try:
            km = KaplanMeier.fit(**fit_kwargs)
        except Exception as exc:
            raise StrategyError(f"{label}: {exc}") from exc
        with np.errstate(all="ignore"):
            sf = np.clip(np.asarray(km.sf(grid), dtype=float), 0.0, 1.0)
        xs = np.asarray(km.x, dtype=float)
        Rs = np.asarray(km.R, dtype=float)
        return {
            "label": label,
            "kind": "nonparametric",
            "n": int(x.size),
            "sf": _clean(sf),
            "metrics": {
                "b10": _crossing(grid, sf, 0.9),
                "median": _crossing(grid, sf, 0.5),
                "mttf": float(_TRAPZ(Rs, xs)),
                "mttf_restricted": True,
            },
        }
    model, name = _model_from_params(spec.get("distribution_id"), spec.get("params"), spec.get("extras"))
    with np.errstate(all="ignore"):
        sf = np.clip(np.asarray(model.sf(grid), dtype=float), 0.0, 1.0)
    metrics = _life_metrics(model)
    metrics["mttf_restricted"] = False
    return {
        "label": spec.get("label") or name,
        "kind": "parametric",
        "distribution": name,
        "sf": _clean(sf),
        "metrics": metrics,
    }


def compare_two(spec_a: dict, spec_b: dict, unit: Optional[str] = None) -> dict:
    """Compare two models' reliability so an engineer can see which item is
    more reliable. Each side is a parametric model (distribution + params) or a
    non-parametric Kaplan-Meier fit of raw data (``x`` with optional ``c``).
    """
    # A side's model in another unit of the same kind as the comparison's (B in months, the
    # comparison in days) is converted to it, never compared as if its months were days. The
    # comparison's unit is the one asked for, else side A's, else side B's.
    target = (unit or "").strip() or str(spec_a.get("unit") or "").strip() or str(spec_b.get("unit") or "").strip()
    spec_a, conv_a = _side_in_unit(spec_a, target)
    spec_b, conv_b = _side_in_unit(spec_b, target)
    his = [h for h in (_side_hi(spec_a), _side_hi(spec_b)) if h]
    hi = max(his) if his else 1.0
    grid = np.linspace(0.0, hi, _GRID_POINTS)
    a = _eval_side(spec_a, grid)
    b = _eval_side(spec_b, grid)
    out = {
        "unit": target,
        "time": grid.tolist(),
        "a": a,
        "b": b,
        "verdict": _reliability_verdict(grid, a, b, target),
        "tests": _difference_tests(spec_a, spec_b, a["label"], b["label"]),
    }
    notes = [f"{side['label']}: {model_units.used_note(conv, 'comparison')}."
             for side, conv in ((a, conv_a), (b, conv_b)) if conv is not None]
    if notes:
        out["unit_conversions"] = notes
        out["factors"] = {k: conv["factor"] for k, conv in (("a", conv_a), ("b", conv_b)) if conv is not None}
    return out


def _side_in_unit(spec: dict, unit: str) -> tuple[dict, Optional[dict]]:
    """A comparison side's parametric model in ``unit`` when its own ``unit`` converts to it."""
    if spec.get("kind") == "nonparametric" or not spec.get("unit") or not unit:
        return spec, None
    params, extras, conv = model_units.convert_spec(spec.get("distribution_id"), spec.get("params") or [],
                                                    spec.get("extras"), spec.get("unit"), unit)
    if conv is None:
        return spec, None
    return {**spec, "params": params, "extras": extras, "unit": conv["to"]}, conv


def with_life_bounds(result: dict, bounds: dict) -> dict:
    """``compare_two``'s result with each side's B10 and median 90% one-sided
    lower bounds (``bounds``: ``{"a": {"b10": lo, "median": lo, "note"}, ...}``,
    from the saved models' own fits) and one sentence on whether the B10s are
    clearly apart: the longer one's lower bound above the other's estimate."""
    out = dict(result)
    for k in ("a", "b"):
        if bounds.get(k):
            out[k] = {**out[k], "lower": {m: bounds[k].get(m) for m in ("b10", "median")},
                      **({"bounds_note": bounds[k]["note"]} if bounds[k].get("note") else {})}
    a, b = out["a"], out["b"]
    ea, eb = a["metrics"].get("b10"), b["metrics"].get("b10")
    la, lb = (a.get("lower") or {}).get("b10"), (b.get("lower") or {}).get("b10")
    us = f" {unit_in_text(out.get('unit'))}" if out.get("unit") else ""
    if ea and eb and (la is not None or lb is not None):
        long_, short_ = (a, b) if ea >= eb else (b, a)
        lo = (long_.get("lower") or {}).get("b10")
        # Labelled numbers only: the longer B10's lower bound against the other's estimate.
        other = f"{short_['label']}'s B10 estimate ({fmt_num(short_['metrics']['b10'])}{us})"
        if lo is not None:
            side = "above" if lo > short_["metrics"]["b10"] else "below"
            text = (f"{long_['label']}'s B10 lower bound (90% one-sided): {fmt_num(lo)}{us}, {side} {other}.")
        else:
            text = (f"{long_['label']}'s B10 estimate: {fmt_num(long_['metrics']['b10'])}{us}, no bound; "
                    f"{other}.")
        out["b10_reading"] = text
    return out


_ALPHA = 0.05
_WEIGHTINGS = [
    ("log-rank", "Log-rank", "log-rank"),
    ("gehan", "Gehan–Wilcoxon", "gehan"),
    ("tarone-ware", "Tarone–Ware", "tarone-ware"),
]


def _prep_sample(spec: dict):
    """Right-censored sample (x, c) from a non-parametric spec, or None."""
    if spec.get("kind") != "nonparametric":
        return None
    x = np.asarray(spec.get("x") or [], dtype=float)
    finite = np.isfinite(x)
    x = x[finite]
    if x.size == 0:
        return None
    c = spec.get("c")
    if c is not None:
        c = np.asarray(c, dtype=float)
        c = c[finite] if c.size == finite.size else np.zeros_like(x)
    else:
        c = np.zeros_like(x)
    return x, c


def _difference_tests(spec_a: dict, spec_b: dict, la: str, lb: str) -> dict:
    """Weighted log-rank tests of whether the two samples differ significantly.

    Needs raw (right-censored) data on both sides — a parametric model alone
    has no sample to test.
    """
    sample_a = _prep_sample(spec_a)
    sample_b = _prep_sample(spec_b)
    if sample_a is None or sample_b is None:
        return {
            "available": False,
            "reason": (
                "Use raw data (non-parametric) on both sides to test whether the "
                "difference is statistically significant."
            ),
        }
    xa, ca = sample_a
    xb, cb = sample_b
    if not (np.isin(ca, [0, 1]).all() and np.isin(cb, [0, 1]).all()):
        return {
            "available": False,
            "reason": (
                "The log-rank test supports only right-censored data "
                "(censor flags 0 or 1)."
            ),
        }

    x = np.concatenate([xa, xb])
    c = np.concatenate([ca, cb]).astype(int)
    z = np.array([0] * len(xa) + [1] * len(xb))

    results = []
    for wid, label, weighting in _WEIGHTINGS:
        try:
            r = logrank(x, z, c=c, weighting=weighting)
            results.append(
                {
                    "id": wid,
                    "label": label,
                    "statistic": float(r.statistic),
                    "dof": int(r.dof),
                    "p_value": float(r.p_value),
                }
            )
        except Exception:
            continue
    if not results:
        return {"available": False, "reason": "The test could not be computed."}

    primary = next((r for r in results if r["id"] == "log-rank"), results[0])
    p = primary["p_value"]
    significant = p < _ALPHA
    failures = {"a": int(np.sum(ca == 0)), "b": int(np.sum(cb == 0))}
    if significant:
        summary = (
            f"The difference is statistically significant (log-rank p = {p:.3g} < {_ALPHA}): "
            f"a gap this large would be unusual if {la} and {lb} had the same reliability."
        )
    else:
        summary = (
            f"No statistically significant difference (log-rank p = {p:.3g} "
            f"≥ {_ALPHA}). The data don't establish that {la} and {lb} differ."
        )
    caveat = _few_failures_caveat(failures, la, lb, significant)
    if caveat:
        summary += " " + caveat
    return {
        "available": True,
        "alpha": _ALPHA,
        "primary": "log-rank",
        "significant": significant,
        "summary": summary,
        "failures": failures,
        "caveat": caveat,
        "results": results,
    }


#: Below this many failures on a side, one failure more or fewer can move a test's p across 0.05.
_FEW_FAILURES = 5


def _few_failures_caveat(failures: dict, la: str, lb: str, significant: bool) -> str | None:
    """A plain caveat when either side has only a few failures: the test rests on them."""
    few = [(n, lab) for n, lab in ((failures["a"], la), (failures["b"], lb)) if n < _FEW_FAILURES]
    if not few:
        return None
    n, lab = min(few)
    what = f"{n} failure{'s' if n != 1 else ''}"
    if significant:
        return f"This is based on {what} in {lab}: one more or fewer could change this."
    return f"This is based on {what} in {lab}: with so few, a real difference can go undetected."


def verdict_words(more, cross, la, lb, da, db, unit, early_a: bool = True) -> str:
    """The comparison's verdict in words, each side named once: "B is more reliable than A
    across the range. Median life 6,484 vs 4,310 hours." (the medians in the order the
    sentence names the sides)."""
    us = f" {unit_in_text(unit)}" if unit else ""
    first, second, d1, d2 = la, lb, da, db
    if more == "tie":
        text = f"{la} and {lb} are effectively the same."
    elif more in ("a", "b"):
        if more == "b":
            first, second, d1, d2 = lb, la, db, da
        text = f"{first} is more reliable than {second} across the range."
    else:
        if not early_a:
            first, second, d1, d2 = lb, la, db, da
        text = (
            f"The reliability curves cross at about {fmt_num(cross)}{us}: "
            f"{first} is more reliable before it, {second} after."
            if cross is not None
            else f"{la} and {lb} cross over the range."
        )
        if cross is None:
            first, second, d1, d2 = la, lb, da, db
    if d1 and d2:
        text += f" Median life {fmt_num(d1)} vs {fmt_num(d2)}{us}."
    return text


def compare_headline(results: dict) -> Optional[str]:
    """A saved comparison's verdict in words from its parts (so a comparison saved before
    the wording changed reads the same); None when the parts are missing."""
    v = (results or {}).get("verdict") or {}
    a, b = (results or {}).get("a") or {}, (results or {}).get("b") or {}
    if v.get("more_reliable") not in ("a", "b", "tie", "mixed") or not a.get("label") or not b.get("label"):
        return None
    early_a = True
    if v.get("more_reliable") == "mixed" and v.get("crossover_time") is not None:
        # Which side leads before the crossing: the stored text names it first.
        text = str(v.get("text") or "")
        ia, ib = text.find(f": {a['label']} is more"), text.find(f": {b['label']} is more")
        early_a = not (ib >= 0 and (ia < 0 or ib < ia))
    return verdict_words(v["more_reliable"], v.get("crossover_time"), a["label"], b["label"],
                         (a.get("metrics") or {}).get("median"), (b.get("metrics") or {}).get("median"),
                         results.get("unit"), early_a=early_a)


def _reliability_verdict(grid: np.ndarray, a: dict, b: dict, unit) -> dict:
    sfa = np.array([np.nan if v is None else v for v in a["sf"]])
    sfb = np.array([np.nan if v is None else v for v in b["sf"]])
    diff = sfa - sfb
    valid = np.isfinite(diff)
    g, d = grid[valid], diff[valid]
    la, lb = a["label"], b["label"]
    cross = None

    # Ignore differences smaller than 1 reliability-point so near-equal regions
    # (and floating-point noise near t=0) don't read as a crossover.
    tol = 0.01
    sig = np.where(np.abs(d) < tol, 0.0, d)
    nz = np.nonzero(sig)[0]

    if nz.size == 0:
        more = "tie"
    elif np.all(sig[nz] >= 0):
        more = "a"
    elif np.all(sig[nz] <= 0):
        more = "b"
    else:
        more = "mixed"
        s = np.sign(d)
        flips = np.where(s[:-1] * s[1:] < 0)[0]
        if flips.size:
            k = int(flips[0])
            cross = (
                float(np.interp(0.0, [d[k + 1], d[k]], [g[k + 1], g[k]]))
                if d[k] != d[k + 1]
                else float(g[k])
            )
    early_a = bool(nz.size) and bool(sig[nz][0] > 0)
    text = verdict_words(more, cross, la, lb, a["metrics"].get("median"), b["metrics"].get("median"),
                         unit, early_a=early_a)
    return {"more_reliable": more, "crossover_time": cross, "text": text}


# ---------------------------------------------------------------------------
# Failure finding: how often to test a hidden function
# ---------------------------------------------------------------------------

#: The one-sided 90% normal quantile (backend.levels: a life bound is 90% one-sided).
_Z_ONE_SIDED = 1.2815515655446004


def _hidden_unavailability(model, interval: float, renewed: bool) -> float:
    """The mean unavailability of a hidden function tested every ``interval``
    (the model's unit): the share of the time it sits failed, undetected.

    ``renewed``: each test renews the device (bench-tested and overhauled, or
    replaced), so every interval starts with a new one and the share is
    ``1 − (1/T)∫₀ᵀ R(t) dt``, worked out from the model's own curve. Otherwise
    a test leaves a working device as it was, and only a failed one is
    renewed (RCM's failure-finding calculator, ``rcm_intervals``)."""
    if not renewed:
        from backend.services import rcm_intervals

        return float(rcm_intervals._ff_numbers(model, interval, 0.0, 0.0, None, 0.0)["mean_unavailability"])
    from scipy.integrate import quad

    def ff(t: float) -> float:
        return float(np.ravel(model.ff(t))[0])

    # (1/T)∫F rather than 1 − (1/T)∫R: no cancellation for a target near 100%.
    with np.errstate(all="ignore"):
        down, _err = quad(ff, 0.0, interval, limit=200, epsabs=0.0, epsrel=1e-10)
    return float(min(max(down / interval, 0.0), 1.0))


def _solve_interval(model, target_u: float, renewed: bool, duration: float, scale: float) -> float:
    """The longest interval whose mean unavailability, with each test taking
    ``duration`` off-line, stays within ``target_u``."""
    from scipy.optimize import brentq, minimize_scalar

    if not renewed and not duration:
        # RCM's failure-finding search, which knows that unavailability's own limits.
        from backend.services import rcm_intervals

        return float(rcm_intervals._optimal_ff(model, target_u, 0.0, 0.0, None, 0.0))

    def u(t: float) -> float:
        return _hidden_unavailability(model, t, renewed) + (duration / t if duration else 0.0)

    low = max(scale * (1e-12 if renewed else 1e-3), duration * 1.0001 if duration else 0.0, 1e-300)
    if duration:
        # Testing too often keeps the device off-line: the best is in between.
        best = minimize_scalar(lambda lt: u(math.exp(lt)), bounds=(math.log(low), math.log(scale * 50)),
                               method="bounded", options={"xatol": 1e-9})
        low = math.exp(best.x)
        if u(low) > target_u:
            raise StrategyError(
                "No test interval meets this target: each test keeps the device off-line long enough that, "
                "however often it is tested, it is unavailable more than the target allows. Shorten the test "
                "or relax the target.")
    elif u(low) > target_u:
        raise StrategyError("The target is tighter than any practical test interval can meet. Check the target "
                            "and the model.")
    high = scale
    for _ in range(80):
        if u(high) > target_u:
            break
        high *= 2.0
    else:
        raise StrategyError("The device stays within the target however long between tests: it needs no testing "
                            "for this target.")
    return float(brentq(lambda t: u(t) - target_u, low, high, xtol=1e-12 * max(high, 1.0), rtol=1e-12))


def _ffi_bound(distribution_id, params, extras, target_u, renewed, duration, scale) -> tuple[Optional[dict], str]:
    """The cautious end of the test interval: each fitted parameter moved, one
    at a time, to the end of its 90% one-sided bound that shortens the
    interval (the two-sided 90% interval the fit stores, rescaled), the others
    held. With one parameter (an exponential's rate) that is the interval at
    the rate's 90% one-sided upper bound exactly."""
    from backend.levels import Z, rescale

    cases = []
    for i, param in enumerate(params or []):
        bounds = _param_bounds(param)
        if bounds is None:
            continue
        one_sided = rescale(param["value"], bounds[0], bounds[1], log=None, z_from=Z, z_to=_Z_ONE_SIDED)
        if one_sided is None:
            continue
        for which, value in zip(("lower", "upper"), one_sided):
            moved = list(params)
            moved[i] = {**param, "value": value}
            try:
                model, _name = _model_from_params(distribution_id, moved, extras)
                t = _solve_interval(model, target_u, renewed, duration, scale)
            except Exception:  # noqa: BLE001 - an end the model refuses gives no case
                continue
            cases.append({"param": param.get("name"), "bound": which, "value": float(value), "interval": t})
    if not cases:
        return None, ("No bound on the interval: the parameters came without confidence bounds (typed in, not "
                      "fitted to data).")
    worst = min(cases, key=lambda c: c["interval"])
    one = len({c["param"] for c in cases}) == 1
    said = str(worst["param"] or "the parameter").replace("_", " ")
    note = (f"At the 90% one-sided bound of the {said} ({fmt_num(worst['value'])}): the cautious end."
            if one else
            f"Shortest interval with each parameter at its 90% one-sided bound, one at a time (here {said} at "
            f"{fmt_num(worst['value'])}, the others at their estimates). A sensitivity check, not a confidence "
            "interval for the test interval.")
    return {"interval": worst["interval"], "level": 0.90, "side": "one-sided", "param": worst["param"],
            "value": worst["value"], "cases": cases, "sensitivity": not one,
            "label": ("Test interval at the rate's 90% one-sided bound" if one else
                      "Shortest with each parameter at its 90% one-sided bound"),
            "method": ("the rate at its 90% one-sided bound" if one else
                       "each parameter at its 90% one-sided bound, one at a time; the shortest")}, note


def _ffi_ci_note(ci: Optional[dict], unit: Optional[str]) -> str:
    unit_s = f" {unit_in_text(unit)}" if unit and unit.strip() else ""
    if ci is None:
        return ("No 90% interval on the test interval: it needs the fit's parameter uncertainty (a maximum-likelihood "
                "fit of a plain distribution to data, opened as a saved model).")
    how = ("the parameter's 90% two-sided interval, carried through" if ci["method"].startswith("the parameter")
           else "Fisher matrix (delta method) on the log of the interval, through the fit's covariance")
    return f"Test interval, 90% two-sided: {_plain(ci['lower'])} to {_plain(ci['upper'])}{unit_s}. Method: {how}."


def _per_year(unit: Optional[str]) -> Optional[float]:
    """Model time units in a year, for a time unit; None otherwise."""
    from backend.services.strategy_calendar import UNITS_PER_DAY
    from backend.units import normalize_unit

    key = normalize_unit(unit)
    return UNITS_PER_DAY[key] * 365.25 if key in UNITS_PER_DAY else None


def failure_finding(
    distribution_id: str,
    params: list,
    target_availability: float,
    unit: Optional[str] = None,
    extras: Optional[dict] = None,
    test_duration: Optional[float] = None,
    test_cost: Optional[float] = None,
    renewed_at_test: Optional[bool] = True,
    covariance: Optional[list] = None,
) -> dict:
    """The failure-finding (proof-test) interval for a hidden failure: the
    longest interval that keeps the protective function's mean availability at
    ``target_availability``.

    Worked out from the model's own curve, not from its mean: the share of
    each interval the device sits failed is ``1 − (1/T)∫₀ᵀ R(t) dt`` when each
    test renews it (``renewed_at_test``, the default: bench-tested and
    overhauled, or replaced); otherwise a test leaves a working device as it
    was. The textbook ``2 × (1 − A) × MTTF`` only holds for a constant failure
    rate, and only near 100%; it comes back as ``shortcut_interval`` for
    reference. ``test_duration`` (the model's unit) is time off-line per test;
    ``test_cost`` prices the tests. ``interval_bound`` is the cautious end
    from the fit's 90% one-sided bounds."""
    try:
        availability = float(target_availability)
    except (TypeError, ValueError):
        raise StrategyError("Target availability must be a number between 0 and 1.")
    if not (0.0 < availability < 1.0):
        raise StrategyError("Target availability must be strictly between 0 and 1 (e.g. 0.99).")
    duration = 0.0 if test_duration in (None, "") else float(test_duration)
    if not (math.isfinite(duration) and duration >= 0):
        raise StrategyError("The test duration must be a number, at least 0.")
    cost = None if test_cost in (None, "") else float(test_cost)
    if cost is not None and not (math.isfinite(cost) and cost >= 0):
        raise StrategyError("The cost per test must be a number, at least 0.")
    renewed = renewed_at_test is not False

    model, name = _model_from_params(distribution_id, params, extras)
    mttf = _scalar(model.mean())
    if mttf is None or not np.isfinite(mttf) or mttf <= 0:
        raise StrategyError("Couldn't compute a finite MTTF for this model.")
    target_u = 1.0 - availability
    exponential = distribution_id == "exponential" and not surpyval_extras(extras)
    interval = _solve_interval(model, target_u, renewed, duration, mttf)
    # For a constant failure rate a test renews nothing, so both answers agree.
    try:
        other = interval if exponential else _solve_interval(model, target_u, not renewed, duration, mttf)
    except (StrategyError, ValueError):
        other = None  # the other reading has no interval for this target: nothing to say beside it
    shortcut = 2.0 * target_u * mttf
    bound, bound_note = _ffi_bound(distribution_id, params, extras, target_u, renewed, duration, mttf)
    from backend.services import strategy_uncertainty

    ci = strategy_uncertainty.ffi_interval(
        distribution_id, params, extras, covariance,
        lambda m: _solve_interval(m, target_u, renewed, duration, float(np.ravel(m.mean())[0])))

    unit_s = f" {unit_in_text(unit)}" if unit and unit.strip() else ""
    a_year = _per_year(unit)
    tests_rate = None if cost is None else cost / (interval + duration)
    target_text = f"{availability * 100:.10g}%"
    renewal_text = ("each test renews the device (bench-tested and overhauled, or replaced)" if renewed else
                    "a test leaves a working device as it was; only a failed one is renewed")
    note = (f"Check the hidden function about every {_plain(interval)}{unit_s} to keep its average availability "
            f"near {target_text}. Worked out from the model's curve: the share of each interval the device sits "
            f"failed and unnoticed, assuming {renewal_text}.")
    if duration:
        note += f" Each test takes it off-line for {fmt_num(duration)}{unit_s}, counted as unavailable."
    warnings_out = []
    if mttf < 1.0:
        # A mean life under one time unit is almost always a mean life typed as a rate (#4): say so
        # first, in plain figures, so "test every 0.0000002 hours" isn't read as an answer.
        per = f"per {singular_unit(unit_in_text(unit))}" if unit_s else "per unit of time"
        one = f"one {singular_unit(unit_in_text(unit))}" if unit_s else "one unit of time"
        text = f"The mean life is {_plain(mttf)}{unit_s}, under {one}."
        if exponential:
            lam = 1.0 / mttf
            text += (f" If {_plain(lam)} is an MTBF, the failure rate is 1 ÷ MTBF = {_plain(1.0 / lam)} {per}; "
                     "enter that, or enter the MTBF as the mean life.")
        else:
            text += " Check the parameters are in the model's time unit."
        warnings_out.append(text)
    if not exponential and abs(shortcut - interval) > 0.05 * interval:
        warnings_out.append(
            f"The shortcut 2 × (1 − A) × MTTF gives {fmt_num(shortcut)}{unit_s}: it assumes a constant failure "
            f"rate, which this {name} model doesn't have.")
    if not exponential and other is not None and abs(other - interval) > 0.05 * interval:
        warnings_out.append(
            (f"If a test leaves a working device as it was (no overhaul), test every {fmt_num(other)}{unit_s} "
             "instead." if renewed else
             f"If each test renews the device (overhauled or replaced), every {fmt_num(other)}{unit_s} is enough."))
    return {
        "distribution": name,
        "unit": (unit or "").strip(),
        "mttf": float(mttf),
        "target_availability": availability,
        "interval": float(interval),
        "interval_bound": bound,
        "bound_note": bound_note,
        "interval_ci": ci,
        "interval_ci_note": _ffi_ci_note(ci, unit),
        "renewed_at_test": renewed,
        "other_interval": None if other is None else float(other),
        "shortcut_interval": float(shortcut),
        "test_duration": duration,
        "test_cost": cost,
        "tests_cost_rate": tests_rate,
        "tests_cost_per_year": None if tests_rate is None or a_year is None else tests_rate * a_year,
        "tests_per_year": None if a_year is None else a_year / (interval + duration),
        "method": "mean_unavailability",
        "warnings": warnings_out,
        "note": note,
    }


# ---------------------------------------------------------------------------
# Demonstration test planning (#129): SurPyval's ``test_planning`` (it was
# RePyability's ``demonstration`` module until SurPyval 0.25 took it over).
# ---------------------------------------------------------------------------


def _demo_engine():
    """The functions the calculator plans with: SurPyval's ``test_planning``
    in RePyability's old signatures (:mod:`backend.services.demo_engine`). A
    function so the old-vs-new snapshot test can swap the engine."""
    from backend.services import demo_engine

    return demo_engine


DEMO_METHODS = ("attribute", "mtbf")
_DEMO_FAILURE_COLUMNS = (0, 1, 2, 3)
_DEMO_MULTIPLES = (1.0, 1.5, 2.0, 2.5, 3.0)
_DEMO_UNIT_FACTORS = (0.5, 0.75, 1.0, 1.5, 2.0)
_DEMO_MAX_FAILURES = 100
_DEMO_MAX_UNITS = 1_000_000
_DEMO_MIN_MULTIPLE = 0.01
_DEMO_MAX_MULTIPLE = 100.0
_DEMO_MAX_SHAPE = 20.0
# The operating-characteristic curve: points, and how far into each tail.
_DEMO_OC_POINTS = 81
_DEMO_OC_TAIL = 0.005


def _demo_two_risk_plan(plan, *args, **kwargs):
    """RePyability's two-risk plan (#184 there, #223 here), its refusals in
    the calculator's words."""
    try:
        return plan(*args, **kwargs)
    except ValueError as exc:
        text = str(exc)
        if text.startswith("No test of"):
            raise StrategyError(
                "No test of these units keeps both risks: test more units, allow a larger producer's "
                "risk, or give a better good design.") from None
        if text.startswith("No plan allowing"):
            raise StrategyError(
                f"No plan allowing up to {_DEMO_MAX_FAILURES} failures keeps both risks: the good design is "
                "too close to the target. Give a better good design, or allow larger risks.") from None
        raise StrategyError(text) from None


def _demo_oc_attribute(demo, R, design, n, r, ext, consumer_risk, pass_prob) -> dict:
    """The test's operating characteristic: the chance of passing against the
    design's true mission reliability, from 1 down to where it all but never
    passes (a grid even in the chance of failing a mission)."""
    q_hi = max(1.0 - R, 1.0 - design if design is not None else 0.0)
    for _ in range(60):
        if q_hi >= 1.0 - 1e-9 or float(demo.demonstration_pass_probability(1.0 - q_hi, n, r, **ext)) <= _DEMO_OC_TAIL:
            break
        q_hi *= 1.25
    q_hi = min(q_hi, 1.0 - 1e-9)
    q = np.linspace(q_hi / (_DEMO_OC_POINTS - 1), q_hi, _DEMO_OC_POINTS - 1)
    passes = np.atleast_1d(demo.demonstration_pass_probability(1.0 - q, n, r, **ext))
    points = [{"label": "Target", "x": R, "pass_probability": consumer_risk}]
    if design is not None:
        points.append({"label": "Good design", "x": design, "pass_probability": pass_prob})
    return {
        "x_kind": "reliability",
        "x": [1.0, *(1.0 - q).tolist()],
        "pass_probability": [1.0, *(float(p) for p in passes)],
        "points": points,
    }


def _demo_oc_mtbf(demo, target, design, total, r, consumer_risk, pass_prob, **ft) -> dict:
    """The MTBF test's operating characteristic: the chance of passing against
    the design's true MTBF (log-spaced), across the tails."""
    lo = target
    for _ in range(60):
        if float(demo.mtbf_pass_probability(lo, total, r, **ft)) <= _DEMO_OC_TAIL:
            break
        lo /= 1.25
    hi = max(target, design or target)
    for _ in range(60):
        if float(demo.mtbf_pass_probability(hi, total, r, **ft)) >= 1.0 - _DEMO_OC_TAIL:
            break
        hi *= 1.25
    x = np.geomspace(lo, hi, _DEMO_OC_POINTS)
    passes = np.atleast_1d(demo.mtbf_pass_probability(x, total, r, **ft))
    points = [{"label": "Target", "x": target, "pass_probability": consumer_risk}]
    if design is not None:
        points.append({"label": "Good design", "x": design, "pass_probability": pass_prob})
    return {
        "x_kind": "mtbf",
        "x": x.tolist(),
        "pass_probability": [float(p) for p in passes],
        "points": points,
    }


def _demo_risks_sentence(design_text: str, pass_prob: float, producer_target, consumer_risk: float,
                         c: float) -> str:
    """The plan's two risks in a sentence: what the good design's chance of
    passing means, and (for a two-risk plan) that both are kept."""
    if producer_target is None:
        return f" A design whose true {design_text} passes this test {pass_prob:.0%} of the time."
    return (
        f" The plan keeps both risks: a design at the target passes "
        f"{consumer_risk:.1%} of the time (consumer's risk, at most {_pct(1 - c)}), and one whose true "
        f"{design_text} fails {1 - pass_prob:.1%} of the time (producer's risk, at most {_pct(producer_target)})."
    )


def _pct(p: float) -> str:
    """A probability as a percentage for a sentence, as given: 0.95 -> '95%',
    0.999999 -> '99.9999%' (never rounded up to 100%, #215)."""
    return f"{float(p) * 100:.10g}%"


def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _demo_prob(value, label: str) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise StrategyError(f"{label} must be a number between 0 and 1 (e.g. 0.95).") from None
    if not (0.0 < v < 1.0):
        raise StrategyError(f"{label} must be strictly between 0 and 1 (e.g. 0.95); got {v:g}.")
    return v


def _demo_positive(value, label: str, maximum: Optional[float] = None) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise StrategyError(f"{label} must be a positive number.") from None
    if not (np.isfinite(v) and v > 0):
        raise StrategyError(f"{label} must be a positive number; got {v:g}.")
    if maximum is not None and v > maximum:
        raise StrategyError(f"{label} must be at most {fmt_num(maximum)}; got {fmt_num(v)}.")
    return v


def _demo_count(value, label: str, minimum: int, maximum: int) -> int:
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise StrategyError(f"{label} must be a whole number.") from None
    if not np.isfinite(v) or v != int(v):
        raise StrategyError(f"{label} must be a whole number; got {value}.")
    v = int(v)
    if v < minimum or v > maximum:
        raise StrategyError(f"{label} must be between {minimum} and {maximum:,}; got {v}.")
    return v


def _failures_phrase(r: int) -> str:
    if r == 0:
        return "with no failures"
    return f"with at most {r} failure{'s' if r != 1 else ''}"


def _time_phrase(t: float, unit: str) -> str:
    return with_unit(fmt_num(t), unit_in_text(unit))


def _multiple_phrase(k: float) -> str:
    return f"{float(f'{k:.3g}'):g}×"


def demonstration_test(
    reliability=None,
    confidence=0.90,
    mission_time=None,
    failures=0,
    test_multiple=1.0,
    shape=None,
    units=None,
    method: str = "attribute",
    mtbf=None,
    design_reliability=None,
    design_mtbf=None,
    unit: Optional[str] = None,
    producer_risk=None,
    b_life=None,
    shape_interval=None,
    shape_model=None,
    failure_terminated=None,
) -> dict:
    """Plan a reliability demonstration test (#129, SurPyval's test planning).

    ``method='attribute'`` (binomial / success run): each unit runs for
    ``test_multiple`` missions of ``mission_time`` and passes or fails; the
    test passes with at most ``failures`` failures. Gives the units to test
    (``demonstration_sample_size``) — or, when ``units`` is given, the test
    time per unit (``demonstration_test_multiple``, which needs the Weibull
    ``shape``). A ``test_multiple`` other than 1 also needs ``shape`` (the
    extended success run, or Weibayes: a unit surviving k missions shows
    ``R ** (k ** shape)``). ``mission_time`` is optional — without it the
    plan is in missions (or cycles / demands).

    ``method='mtbf'`` (constant failure rate, chi-squared): the total
    time-terminated test time that demonstrates ``mtbf`` with at most
    ``failures`` failures (``mtbf_test_time``), split over ``units`` if given.
    ``failure_terminated=True`` plans a test that stops at its
    ``failures``-th failure instead (2r rather than 2r + 2 degrees of
    freedom; it needs at least one failure, and no producer's risk).

    ``design_reliability`` / ``design_mtbf`` (optional): the chance a design
    that good passes the planned test (its operating characteristic).

    ``producer_risk`` (optional, with the good design's ``design_reliability``
    or ``design_mtbf``): plan a test that keeps both risks (#223, RePyability
    0.12's ``demonstration_plan`` / ``mtbf_demonstration_plan``) — a design at
    the target passes at most ``1 - confidence`` of the time, and the good
    design fails at most ``producer_risk`` of the time. The plan chooses the
    failures allowed (``failures`` is ignored) and the fewest units (or, given
    ``units``, the shortest test; for an MTBF test, the least test time).

    Every plan carries its operating characteristic (``oc_curve``): the
    chance of passing against the design's true reliability (or MTBF).

    ``b_life`` (#295, the x in Bx: 10 for B10) states the requirement as a
    B-life instead: "B10 ≥ ``mission_time``" is ``reliability`` 0.9 over
    ``mission_time``. ``shape_interval`` ([lower, upper], e.g. a saved
    Weibull fit's 90% interval on β, named by ``shape_model``) adds
    ``shape_sensitivity``: the plan at each end of the interval, and a
    warning when β is too poorly known for the plan
    (:mod:`backend.services.demo_shape`).
    """
    demo = _demo_engine()

    method = (method or "attribute").strip().lower()
    if method not in DEMO_METHODS:
        raise StrategyError(f"method must be one of: {', '.join(DEMO_METHODS)}.")
    unit_s = (unit or "").strip()
    c = _demo_prob(confidence, "Confidence")
    r = _demo_count(0 if _blank(failures) else failures, "Allowed failures", 0, _DEMO_MAX_FAILURES)
    n_given = None if _blank(units) else _demo_count(units, "Units on test", 1, _DEMO_MAX_UNITS)
    pr = None if _blank(producer_risk) else _demo_prob(producer_risk, "Producer's risk")

    if method == "mtbf":
        return _demo_mtbf(demo, mtbf, c, r, n_given, design_mtbf, unit_s, pr,
                          failure_terminated=bool(failure_terminated))
    if failure_terminated:
        raise StrategyError("A failure-terminated test is an MTBF test: choose the MTBF test type.")

    from backend.services import demo_shape

    b_pct = None
    if not _blank(b_life):
        R = demo_shape.b_life_reliability(b_life, StrategyError)
        b_pct = float(b_life)
        if not _blank(reliability) and abs(_demo_prob(reliability, "Target reliability") - R) > 1e-9:
            raise StrategyError(f"Give the B-life or the target reliability, not both: B{b_pct:g} is a "
                                f"reliability of {_pct(R)}.")
        if _blank(mission_time):
            raise StrategyError(f"A B-life requirement needs its life: B{b_pct:g} ≥ what? Give the life "
                                "(mission_time).")
    else:
        R = _demo_prob(reliability, "Target reliability")
    t = None if _blank(mission_time) else _demo_positive(mission_time, "Mission time")
    interval = demo_shape.check_interval(shape_interval, StrategyError)
    beta = None if _blank(shape) else _demo_positive(shape, "Weibull shape (beta)", _DEMO_MAX_SHAPE)
    k = 1.0 if _blank(test_multiple) else _demo_positive(
        test_multiple, "Test length (multiple of the mission)", _DEMO_MAX_MULTIPLE)
    if k < _DEMO_MIN_MULTIPLE:
        raise StrategyError(f"Test length must be at least {_DEMO_MIN_MULTIPLE:g} missions.")
    design = None if _blank(design_reliability) else _demo_prob(design_reliability, "Design reliability")
    if pr is not None:
        if design is None:
            raise StrategyError(
                "A producer's risk needs the good design's reliability: the true reliability of a design "
                "that should pass (e.g. 0.99).")
        if design <= R:
            raise StrategyError(
                f"The good design's reliability ({_pct(design)}) must be above the target ({_pct(R)}): no "
                "test passes a design no better than the target more often than the target.")

    solve_for = "test_time" if n_given is not None else "units"
    if solve_for == "test_time":
        if beta is None:
            raise StrategyError(
                "To solve for the test time per unit, give the Weibull shape (beta) of the lifetime — "
                "trading test time for units depends on it."
            )
        n = n_given
        if pr is not None:
            plan = _demo_two_risk_plan(demo.demonstration_plan, R, design, c, pr, n=n, shape=beta,
                                       max_failures=_DEMO_MAX_FAILURES)
            k, r = float(plan.test_multiple), int(plan.failures)
        else:
            if n_given <= r:
                raise StrategyError(f"Units on test ({n_given}) must be more than the failures allowed ({r}).")
            k = float(demo.demonstration_test_multiple(R, n, c, r, shape=beta))
    else:
        if k != 1.0 and beta is None:
            raise StrategyError(
                "A test longer or shorter than one mission needs the Weibull shape (beta) of the "
                "lifetime: give shape, or set the test length to 1 mission."
            )
        if pr is not None:
            plan = _demo_two_risk_plan(demo.demonstration_plan, R, design, c, pr, test_multiple=k, shape=beta,
                                       max_failures=_DEMO_MAX_FAILURES)
            n, r = int(plan.n), int(plan.failures)
        else:
            n = int(demo.demonstration_sample_size(R, c, r, test_multiple=k, shape=beta))
        if pr is not None and n > _DEMO_MAX_UNITS:
            raise StrategyError(
                f"The plan needs {n:,} units, more than {_DEMO_MAX_UNITS:,}: give a better good design, allow "
                "larger risks, or test each unit for longer.")

    ext = {"test_multiple": k, "shape": beta} if k != 1.0 else {}
    demonstrated = float(demo.demonstrated_reliability(n, c, r, **ext))
    consumer_risk = float(demo.demonstration_pass_probability(R, n, r, **ext))
    pass_prob = (
        float(demo.demonstration_pass_probability(design, n, r, **ext)) if design is not None else None
    )

    per_unit = k * t if t is not None else None
    if b_pct is not None:
        target = f"B{b_pct:g} ≥ {_time_phrase(t, unit_s)}"
        duration = f"{_time_phrase(per_unit, unit_s)} each"
        if k != 1.0:
            duration += f" ({_multiple_phrase(k)} the life)"
    elif t is not None:
        target = f"R({_time_phrase(t, unit_s)}) ≥ {_pct(R)}"
        duration = f"{_time_phrase(per_unit, unit_s)} each"
        if k != 1.0:
            duration += f" ({_multiple_phrase(k)} the mission)"
    else:
        target = f"a mission reliability ≥ {_pct(R)}"
        duration = "one mission each" if k == 1.0 else f"{_multiple_phrase(k)} the mission each"
    summary = (
        f"Test {n:,} unit{'s' if n != 1 else ''} for {duration} {_failures_phrase(r)} "
        f"to show {target} at {_pct(c)} confidence"
        + (f", assuming a Weibull shape of {fmt_num(beta)}" if k != 1.0 else "")
        + "."
    )
    if pass_prob is not None:
        summary += _demo_risks_sentence(f"reliability is {_pct(design)}", pass_prob, pr, consumer_risk, c)

    assumptions = [] if b_pct is None else [
        f"B{b_pct:g} ≥ {_time_phrase(t, unit_s)} means at most {b_pct:g}% fail by then: "
        f"R({_time_phrase(t, unit_s)}) ≥ {_pct(R)}, the reliability this test shows."]
    assumptions += [
        "Each unit passes or fails independently with the same reliability (a binomial, attribute "
        "test); test units are representative of production and run under use conditions.",
        (f"The test passes only if none of the {n:,} units fails; it fails at the first failure."
         if r == 0 else
         f"The test passes if at most {r} of the {n:,} units fail; it fails at failure {r + 1}."),
    ]
    if k != 1.0:
        assumptions.append(
            f"Lifetimes are Weibull with known shape β = {fmt_num(beta)} (the extended success run, or "
            f"Weibayes): a unit that survives k = {_multiple_phrase(k)} the mission shows R^(k^β)."
        )
        assumptions.append(
            "The plan is sensitive to β: if the true shape is "
            + ("lower" if k > 1.0 else "higher")
            + " than assumed, the test demonstrates less than it claims."
        )
    assumptions.append(
        f"A design exactly at the {_pct(R)} target still passes {consumer_risk:.1%} of the time "
        f"(the consumer's risk, at most {_pct(1 - c)})."
    )
    if pass_prob is not None:
        assumptions.append(
            f"A design whose true reliability is {_pct(design)} fails {1 - pass_prob:.1%} of the time (the "
            "producer's risk" + (f", at most {_pct(pr)})." if pr is not None else ").")
        )

    sensitivity = None
    if interval is not None and beta is not None:
        sensitivity = demo_shape.shape_sensitivity(
            demo, R=R, c=c, r=r, k=k, n=n, beta=beta, interval=interval, solve_for=solve_for, t=t,
            unit=unit_s, fmt=fmt_num, time_phrase=_time_phrase)
        if sensitivity["warning"]:
            assumptions.append(sensitivity["warning"])
    model_name = str(shape_model).strip()[:200] if not _blank(shape_model) and beta is not None else None

    return {
        "method": "attribute",
        "solve_for": solve_for,
        "unit": unit_s,
        "b_life": b_pct,
        "shape_interval": list(interval) if interval is not None else None,
        "shape_model": model_name,
        "shape_sensitivity": sensitivity,
        "reliability": R,
        "confidence": c,
        "mission_time": t,
        "failures": r,
        "shape": beta,
        "test_multiple": k,
        "units": n,
        "test_time_per_unit": per_unit,
        "total_test_time": per_unit * n if per_unit is not None else None,
        "demonstrated_reliability": demonstrated,
        "consumer_risk": consumer_risk,
        "design_reliability": design,
        "pass_probability": pass_prob,
        "producer_risk": None if pass_prob is None else 1.0 - pass_prob,
        "producer_risk_target": pr,
        "two_risk": pr is not None,
        "summary": summary,
        "assumptions": assumptions,
        "tradeoff": _demo_attribute_tradeoff(demo, R, c, r, k, beta, t, unit_s, solve_for, n),
        "oc_curve": _demo_oc_attribute(demo, R, design, n, r, ext, consumer_risk, pass_prob),
    }


def _demo_attribute_tradeoff(demo, R, c, r, k, beta, t, unit_s, solve_for, n) -> dict:
    """Units (or test time per unit) against allowed failures 0..3 — and
    against the test length (or the units on test) when the Weibull shape is
    known. Each row is one test length (or unit count); ``values`` line up
    with ``failures``."""
    cols = sorted(set(_DEMO_FAILURE_COLUMNS) | {r})

    def length_label(m: float) -> str:
        if t is not None:
            return f"{_time_phrase(m * t, unit_s)} ({_multiple_phrase(m)})"
        return f"{_multiple_phrase(m)} mission"

    rows = []
    if solve_for == "units":
        multiples = sorted(set(_DEMO_MULTIPLES) | {k}) if beta is not None else [k]
        for m in multiples:
            ext = {"test_multiple": m, "shape": beta} if m != 1.0 else {}
            rows.append({
                "key": m,
                "x": m * t if t is not None else m,
                "label": length_label(m),
                "values": [int(demo.demonstration_sample_size(R, c, f, **ext)) for f in cols],
                "selected": m == k,
            })
        if t is None:
            x_label = "test length (missions)"
        else:
            x_label = f"test length per unit ({unit_s})" if unit_s else "test length per unit"
        return {
            "solve_for": "units",
            "row_label": "Test length per unit",
            "x_label": x_label,
            "value_label": "Units to test",
            "failures": cols,
            "rows": rows,
        }

    counts = sorted({max(1, int(round(n * f))) for f in _DEMO_UNIT_FACTORS} | {n})
    for count in counts:
        values = []
        for f in cols:
            if count <= f:
                values.append(None)
                continue
            m = float(demo.demonstration_test_multiple(R, count, c, f, shape=beta))
            values.append(m * t if t is not None else m)
        rows.append({
            "key": count,
            "x": count,
            "label": f"{count:,} unit{'s' if count != 1 else ''}",
            "values": values,
            "selected": count == n,
        })
    if t is None:
        value_label = "Test length per unit (missions)"
    else:
        value_label = f"Test time per unit ({unit_s})" if unit_s else "Test time per unit"
    out = {
        "solve_for": "test_time",
        "row_label": "Units on test",
        "x_label": "units on test",
        "value_label": value_label,
        "failures": cols,
        "rows": rows,
    }
    if any(v is None for row in rows for v in row["values"]):
        # #215: say why a cell is empty rather than leave a bare null.
        out["note"] = ("A null value is a unit count no larger than the failures allowed: with every unit "
                       "allowed to fail, no test time demonstrates anything, so the test needs more units.")
    return out


def _demo_mtbf(demo, mtbf, c, r, n_given, design_mtbf, unit_s, pr=None, failure_terminated=False) -> dict:
    """Constant-failure-rate (chi-squared) time-terminated test; with a
    producer's risk, MIL-HDBK-781's fixed-length plan keeping both risks.
    ``failure_terminated``: the test stops at its ``r``-th failure instead
    (the response then says so in ``failure_terminated``; without it the
    response is unchanged)."""
    if _blank(mtbf):
        raise StrategyError("Enter the MTBF to demonstrate.")
    target = _demo_positive(mtbf, "Target MTBF")
    design = None if _blank(design_mtbf) else _demo_positive(design_mtbf, "Design MTBF")
    ft = {"failure_terminated": True} if failure_terminated else {}
    if ft and r < 1:
        raise StrategyError(
            "A failure-terminated test stops at a failure, so it needs at least 1 failure allowed. With none "
            "allowed, plan a time-terminated test.")
    if ft and pr is not None:
        raise StrategyError(
            "A plan that keeps both risks is time-terminated (it chooses the failures allowed). Leave the "
            "producer's risk empty for a failure-terminated test.")
    if pr is not None:
        if design is None:
            raise StrategyError(
                "A producer's risk needs the good design's MTBF: the true MTBF of a design that should pass.")
        if design <= target:
            raise StrategyError(
                f"The good design's MTBF ({_time_phrase(design, unit_s)}) must be above the target "
                f"({_time_phrase(target, unit_s)}).")
        plan = _demo_two_risk_plan(demo.mtbf_demonstration_plan, target, design, c, pr,
                                   max_failures=_DEMO_MAX_FAILURES)
        r = int(plan.failures)
        total = float(plan.test_time)
    else:
        total = float(demo.mtbf_test_time(target, c, r, **ft))
    per_unit = total / n_given if n_given else None
    consumer_risk = float(demo.mtbf_pass_probability(target, total, r, **ft))
    pass_prob = float(demo.mtbf_pass_probability(design, total, r, **ft)) if design is not None else None

    if ft:
        summary = (
            f"Run until failure {r}: if it comes after {_time_phrase(total, unit_s)} of total test time, "
            f"the test shows MTBF ≥ {_time_phrase(target, unit_s)} at {_pct(c)} confidence"
            + (f" (about {_time_phrase(per_unit, unit_s)} on each of {n_given:,} units)" if per_unit else "")
            + "."
        )
    else:
        summary = (
            f"Run {_time_phrase(total, unit_s)} of total test time {_failures_phrase(r)} to show "
            f"MTBF ≥ {_time_phrase(target, unit_s)} at {_pct(c)} confidence"
            + (f" — about {_time_phrase(per_unit, unit_s)} on each of {n_given:,} units" if per_unit else "")
            + "."
        )
    if pass_prob is not None:
        summary += _demo_risks_sentence(f"MTBF is {_time_phrase(design, unit_s)}", pass_prob, pr,
                                        consumer_risk, c)
    stopping = (
        f"Failure-terminated test: failed units are repaired or replaced and testing continues until failure "
        f"{r}; the test passes if that failure comes after the total time (chi-squared bound, 2r degrees of "
        "freedom)."
        if ft else
        "Time-terminated test: failed units are repaired or replaced and testing continues; the test "
        f"passes with at most {r} failure{'s' if r != 1 else ''} in the total time (chi-squared bound)."
    )
    assumptions = [
        "Constant failure rate (exponential lifetimes): only the total unit time on test matters, "
        "not how it is split across units.",
        stopping,
        "Not for wear-out: if the failure rate rises with age, an MTBF test on young units overstates "
        "reliability — use an attribute test with a Weibull shape instead.",
        f"A design exactly at the target MTBF still passes {consumer_risk:.1%} of the time "
        f"(the consumer's risk, at most {_pct(1 - c)}).",
    ]
    if pass_prob is not None:
        assumptions.append(
            f"A design whose true MTBF is {_time_phrase(design, unit_s)} fails {1 - pass_prob:.1%} of the "
            "time (the producer's risk" + (f", at most {_pct(pr)})." if pr is not None else ").")
        )
        if pr is not None:
            assumptions.append(
                f"A fixed-length plan (MIL-HDBK-781) for a discrimination ratio of "
                f"{fmt_num(design / target)}: the shortest test keeping both risks.")
    cols = sorted(set(_DEMO_FAILURE_COLUMNS) | {r})
    if ft:
        cols = [f for f in cols if f >= 1]
    totals = [float(demo.mtbf_test_time(target, c, f, **ft)) for f in cols]
    rows = [{"key": None, "x": None, "label": "Total test time", "values": totals, "selected": True}]
    if n_given:
        rows.append({
            "key": n_given, "x": None, "label": f"Per unit ({n_given:,} units)",
            "values": [v / n_given for v in totals], "selected": False,
        })
    out = {
        "method": "mtbf",
        "solve_for": "test_time",
        "unit": unit_s,
        "mtbf": target,
        "confidence": c,
        "failures": r,
        "units": n_given,
        "total_test_time": total,
        "test_time_per_unit": per_unit,
        "consumer_risk": consumer_risk,
        "design_mtbf": design,
        "pass_probability": pass_prob,
        "producer_risk": None if pass_prob is None else 1.0 - pass_prob,
        "producer_risk_target": pr,
        "two_risk": pr is not None,
        "summary": summary,
        "assumptions": assumptions,
        "oc_curve": _demo_oc_mtbf(demo, target, design, total, r, consumer_risk, pass_prob, **ft),
        "tradeoff": {
            "solve_for": "total_test_time",
            "row_label": "",
            "x_label": "",
            "value_label": f"Test time ({unit_s})" if unit_s else "Test time",
            "failures": cols,
            "rows": rows,
        },
    }
    if ft:
        out["failure_terminated"] = True  # only when asked: the default response is unchanged
    return out
