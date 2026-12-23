"""Overhaul every X, replace after N overhauls: the cheapest rule for a repairable unit.

In plain words: a unit is repaired at each failure (it goes on as bad as it was), overhauled
every X of its time units (an overhaul takes off part of its age but doesn't make it new) and,
after N overhauls, replaced by a new one instead of the next overhaul. Overhauls keep the
repairs in check; the replacement clears the age that overhauls leave behind. The best X and N
balance the repairs (which get more frequent as the unit ages), the overhauls and the
replacement against how long a replacement cycle lasts.

The maths is RePyability's (``Repairable.optimal_overhaul_replace_policy`` and
``overhaul_replace_cost_rate``, 0.20): failures follow the model's cumulative intensity (minimal
repair), and the long-run cost rate of K = N + 1 periods of length X per replacement cycle is::

    g(X, K) = (cr * expected repairs over the cycle + (K - 1) co + cp) / (K X)

It is exact (no simulation), so it is free. Reliafy only adds the comparisons and the table of
the best X for each N (minimising RePyability's own cost rate over X), and turns downtime into
cost: each event's cost is its price plus the hours it keeps the unit down times the cost of an
hour down. The model's clock (its unit: operating hours, flight hours, cycles) stops while the
unit is down, so downtime adds cost but not time.

Comparisons, each the best of its kind under the same costs:

* run to failure: repair each failure and replace the unit at the n-th failure (no planned
  work; RePyability's failure-limit policy, with the replacement cost);
* overhaul only: overhaul every X and never replace (RePyability's own, exact: the unit's age
  settles at ``f X / (1 - f)``);
* replace only: replace every X, no overhauls (N = 0).

Since RePyability 0.20 its policy is the cheapest of those plans and overhaul-and-replace, with
each plan's best in ``alternatives``. This page is the overhaul-and-replace rule, so its best is
the cheapest of ``"overhaul and replace"`` (N >= 1) and ``"replace only"`` (N = 0), as before;
a cheaper plan of another kind is said in a warning and the sentence, never hidden.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.optimize import brentq, minimize_scalar

from backend.fitting import FitError, _json_safe
from backend.optional import left_out
from backend.recurrent import failure_limit, renewed_at_end, repairs_only

#: The most overhauls before a replacement searched by default (RePyability's own default is
#: 20 periods; N overhauls is N + 1 periods).
DEFAULT_MAX_OVERHAULS = 19
MAX_OVERHAULS = 60
#: Lines drawn on the chart: N = 0 up to this many overhauls (plus the best N if it's beyond).
_CHART_LINES = 5
_GRID = 400
#: How near the lowest cost rate an interval must be to count in ``near_best``, in %.
_NEAR_PCT = 1.0


def _number(value, label: str, *, minimum: float = 0.0, strict: bool = False, required: bool = True):
    if value is None or value == "":
        if required:
            raise FitError(f"Enter the {label}.")
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise FitError(f"The {label} must be a number.")
    if not math.isfinite(v) or v < minimum or (strict and v <= minimum):
        raise FitError(f"The {label} must be {'more than' if strict else 'at least'} {minimum:g}.")
    return v


def _model(model_or_params):
    """A minimal-repair model exposing ``cif``: a live surpyval recurrence model or a
    ``{"model_id": form, "params": [...]}`` spec (recurrent._as_cif_model)."""
    from backend import recurrent as recurrent_fit

    model = recurrent_fit._as_cif_model(model_or_params)
    recurrent_fit.refuse_falling(model)
    return model


def _unit(model, cr: float, co: float):
    from repyability.repairable import Repairable

    rep = Repairable(model)
    rep.set_repair_and_overhaul_costs(cr, co)
    return rep


def _rate(rep, x, cycles: int, factor: float, cp: float) -> np.ndarray:
    with np.errstate(all="ignore"):
        out = rep.overhaul_replace_cost_rate(np.atleast_1d(np.asarray(x, dtype=float)), int(cycles), factor, cp)
    return np.asarray(out, dtype=float)


def best_interval(rep, cycles: int, factor: float, cp: float, scale: float) -> tuple[float, float]:
    """The interval X minimising RePyability's cost rate for ``cycles`` periods per replacement,
    and that rate: a log grid around ``scale``, widened while the minimum sits at an end, then a
    bounded refinement between the grid points either side. (inf, rate at the far end) when a
    longer interval keeps paying."""
    lo_exp, hi_exp = -2.5, 2.5
    for _ in range(6):
        grid = scale * np.logspace(lo_exp, hi_exp, _GRID)
        rates = _rate(rep, grid, cycles, factor, cp)
        rates = np.where(np.isfinite(rates), rates, np.inf)
        i = int(np.argmin(rates))
        if i == len(grid) - 1:
            if hi_exp >= 9:
                return math.inf, float(rates[-1])
            hi_exp += 2.5
            continue
        if i == 0:
            lo_exp -= 2.5
            continue
        res = minimize_scalar(lambda x: float(_rate(rep, x, cycles, factor, cp)[0]),
                              bounds=(float(grid[i - 1]), float(grid[i + 1])), method="bounded",
                              options={"xatol": 1e-9 * float(grid[i])})
        x = float(res.x)
        return x, float(_rate(rep, x, cycles, factor, cp)[0])
    return float(grid[i]), float(rates[i])


def near_best(rep, cycles: int, factor: float, cp: float, best: float, lowest: float) -> dict[str, Any]:
    """The intervals either side of ``best`` whose cost rate stays within ``_NEAR_PCT`` % of the lowest: how
    far the replacement can move for next to nothing. An end that is never reached is None."""
    limit = lowest * (1 + _NEAR_PCT / 100.0)

    def over(x: float) -> float:
        return float(_rate(rep, x, cycles, factor, cp)[0]) - limit

    def end(step: float) -> float | None:
        near, far = best, best * step
        for _ in range(80):
            v = over(far)
            if not math.isfinite(v):
                return None
            if v > 0:
                return float(brentq(over, min(near, far), max(near, far), xtol=1e-9 * best))
            near, far = far, far * step
        return None

    return {"pct": _NEAR_PCT, "from": end(0.8), "to": end(1.25)}


def _repairs_per_cycle(rep, x: float, cycles: int, factor: float, cp: float, rate: float) -> float:
    """Expected repairs over one replacement cycle, read back from the cost rate."""
    return max(0.0, (rate * cycles * x - (cycles - 1) * rep.co - cp) / rep.cr)


def _saving(other: float | None, best: float) -> float | None:
    """What the best plan saves against ``other``, as a % of ``other`` (negative: it costs more)."""
    if other is None or not math.isfinite(other) or other <= 0:
        return None
    return (other - best) / other * 100.0


def _vs_best(other: float | None, best: float) -> float | None:
    """How much more (positive) or less (negative) ``other`` costs than the best plan, as a % of the
    best plan: overhaul only at 37.34 against a best plan at 39.31 is -5.0% (5.0% less)."""
    if other is None or not math.isfinite(other) or not (best > 0):
        return None
    return (other - best) / best * 100.0


def _blank(value) -> bool:
    return value is None or value == ""


def optimal_overhaul_replace(model_or_params, *, cost_repair, cost_replace, cost_overhaul=None, overhaul_restores=None,
                             unit: str | None = "", downtime_repair=None, downtime_overhaul=None,
                             downtime_replace=None, downtime_cost=None, max_overhauls=None,
                             current_interval=None, use_per_year=None) -> dict[str, Any]:
    """The best "overhaul every X, replace after N overhauls" rule, with the comparisons, the
    best X for each N and the cost-rate curves. ``overhaul_restores`` is the share of its age an
    overhaul takes off (0–100 %: 100 is as good as new). Downtimes are hours; ``downtime_cost``
    the cost of an hour down. With neither an overhaul cost nor what it takes off, the unit isn't
    overhauled: the best interval to replace it at. ``current_interval``: how often it's replaced
    now, priced beside the others. ``use_per_year``: the model's units a unit runs a year, kept with the
    answer so its cost rates can be said a year. Raises FitError with what to do for inputs it can't use."""
    # No overhauls: the same sums with one period a cycle (an overhaul that is a replacement never comes).
    replace_only = _blank(cost_overhaul) and _blank(overhaul_restores)
    if replace_only:
        cost_overhaul, overhaul_restores, downtime_overhaul = cost_replace, 100, downtime_replace
    cr0 = _number(cost_repair, "repair cost (per failure)", strict=True)
    cp0 = _number(cost_replace, "replacement cost", strict=True)
    co0 = _number(cost_overhaul, "overhaul cost", strict=True)
    restores = _number(overhaul_restores, "share of its age an overhaul takes off (%)")
    interval_now = _number(current_interval, "interval it's replaced at now", strict=True, required=False)
    a_year = _number(use_per_year, "use a year", strict=True, required=False)
    if restores > 100:
        raise FitError("The share of its age an overhaul takes off is a percentage, 0 to 100 (100: as good as new).")
    factor = 1.0 - restores / 100.0
    if factor >= 1.0:
        raise FitError("An overhaul that takes off none of the unit's age changes nothing: enter how much it "
                       "takes off, more than 0% (100% is as good as new).")
    rate_down = _number(downtime_cost, "cost of an hour down", required=False) or 0.0
    hours = {k: _number(v, f"downtime of {k}", required=False) or 0.0
             for k, v in (("a repair", downtime_repair), ("an overhaul", downtime_overhaul),
                          ("a replacement", downtime_replace))}
    if any(hours.values()) and not rate_down:
        raise FitError("Enter the cost of an hour down too, so the downtime can be costed (or leave the downtimes "
                       "blank).")
    cr = cr0 + hours["a repair"] * rate_down
    co = co0 + hours["an overhaul"] * rate_down
    cp = cp0 + hours["a replacement"] * rate_down
    if replace_only and cp <= cr:
        raise FitError("A replacement must cost more than a repair (with its downtime): otherwise you'd replace it at "
                       "every failure instead of repairing.")
    if co <= cr:
        raise FitError("An overhaul must cost more than a repair (with its downtime): otherwise you'd overhaul at "
                       "every failure instead of repairing.")
    kmax = int(_number(max_overhauls, "most overhauls to search", required=False) or DEFAULT_MAX_OVERHAULS)
    if kmax < 1 or kmax > MAX_OVERHAULS:
        raise FitError(f"Search between 1 and {MAX_OVERHAULS} overhauls before a replacement.")
    if replace_only:
        kmax = 0
    max_cycles = kmax + 1

    model = _model(model_or_params)
    rep = _unit(model, cr, co)
    unit = str(unit or "").strip()
    try:
        with np.errstate(all="ignore"):
            policy = rep.optimal_overhaul_replace_policy(factor, cp, max_cycles=max_cycles)
    except NotImplementedError as exc:
        raise FitError(str(exc)) from exc
    except ValueError as exc:
        raise FitError(str(exc)) from exc

    base: dict[str, Any] = {
        "unit": unit,
        "method": "exact",
        "costs": {"repair": cr, "overhaul": None if replace_only else co, "replace": cp, "downtime_cost": rate_down or None,
                  "downtime_hours": {"repair": hours["a repair"], "overhaul": 0.0 if replace_only else hours["an overhaul"],
                                     "replace": hours["a replacement"]}},
        "replace_only": replace_only,
        "use_per_year": a_year,
        "overhaul_restores": None if replace_only else restores,
        "overhaul_factor": None if replace_only else factor,
        "max_overhauls": kmax,
        "assumptions": [
            "Each failure is repaired back to how it was just before (minimal repair): the model's failure "
            "rate keeps rising with the unit's age.",
            _RENEWED if replace_only
            else f"An overhaul takes off {restores:g}% of the unit's age; a replacement makes it new.",
            f"Repairs{'' if replace_only else ', overhauls'} and replacements are counted at their cost; the model's clock stops while the "
            "unit is down, so downtime adds cost, not time.",
            "Costs are long-run averages over many replacement cycles, not discounted.",
            "Run to failure replaces the unit at a failure for the replacement cost (with its downtime).",
        ],
        "warnings": [],
    }

    if policy.plan == "run to failure":
        run_to_failure = _repair_forever(model, rep, cr)
        base["assumptions"] = [*base["assumptions"][:-1],
                               "Run to failure repairs every failure and never replaces the unit."]
        return _json_safe({
            **base, "pays": False, "best": None,
            "reason": "Failures don't get more frequent as this unit ages, so overhauls and replacements don't "
                      "pay: repair it when it fails.",
            "comparisons": [run_to_failure], "by_overhauls": [], "curve": None,
            "sentence": "Repair it when it fails: its failures don't get more frequent with age, so planned "
                        "overhauls and replacements only add cost.",
        })

    run_to_failure = _run_to_failure(model, cr, cp)
    plans = {name: dict(v) for name, v in (policy.alternatives or {}).items()}
    # The best overhaul-and-replace rule, N = 0 (replace only) included, as the page has always shown.
    rules = [plans[n] for n in ("replace only", "overhaul and replace")
             if n in plans and math.isfinite(float(plans[n].get("interval", math.inf)))
             and math.isfinite(float(plans[n].get("cost_rate", math.inf)))]
    if not rules:
        raise FitError("No overhaul-and-replace rule has a finite long-run cost for this unit.")
    rule = min(rules, key=lambda r: float(r["cost_rate"]))
    x_best, k_best, g_best = float(rule["interval"]), int(rule["cycles"]), float(rule["cost_rate"])
    scale = x_best
    # The best X for each number of overhauls (N = K - 1), on RePyability's own cost rate.
    rows = []
    for k in range(1, max_cycles + 1):
        if k == k_best:
            x, g = x_best, g_best
        else:
            x, g = best_interval(rep, k, factor, cp, scale)
        rows.append({"overhauls": k - 1, "interval": x if math.isfinite(x) else None, "cost_rate": g,
                     "replace_every": k * x if math.isfinite(x) else None, "best": k == k_best})

    only = plans.get("overhaul only") or {}
    overhaul_only_x = float(only.get("interval", math.inf))
    overhaul_only_g = float(only["cost_rate"]) if "cost_rate" in only else None
    if overhaul_only_g is not None and not math.isfinite(overhaul_only_g):
        overhaul_only_g = None
    no_overhauls = rows[0]
    comparisons = [
        run_to_failure,
        {"id": "overhaul_only", "label": "Overhaul only, never replace",
         "interval": overhaul_only_x if math.isfinite(overhaul_only_x) else None, "cost_rate": overhaul_only_g},
        {"id": "replace_only", "label": "Replace only, no overhauls",
         "interval": no_overhauls["interval"], "cost_rate": no_overhauls["cost_rate"]},
    ]
    if replace_only:  # the plan itself, and overhauls it doesn't have
        comparisons = [run_to_failure]
    if interval_now is not None:
        now = float(_rate(rep, interval_now, 1, factor, cp)[0])
        comparisons.append({"id": "now", "label": "Replace at the interval now", "interval": interval_now,
                            "cost_rate": now if math.isfinite(now) else None})
    for c in comparisons:
        c["saving_pct"] = _saving(c.get("cost_rate"), g_best)
        c["vs_best_pct"] = _vs_best(c.get("cost_rate"), g_best)

    # Replaced sooner or later than the best: what an age twice as long, or half, costs, so the saving
    # can be read without an interval of one's own to compare.
    either_side = []
    if replace_only:
        for key, label, x in (("half", "Replace at half the best interval", x_best / 2),
                              ("twice", "Replace at twice the best interval", x_best * 2)):
            g = float(_rate(rep, x, 1, factor, cp)[0])
            either_side.append({"id": key, "label": label, "interval": x, "cost_rate": g if math.isfinite(g) else None,
                                "saving_pct": _saving(g, g_best), "vs_best_pct": _vs_best(g, g_best)})

    repairs = _repairs_per_cycle(rep, x_best, k_best, factor, cp, g_best)
    best = {"interval": x_best, "overhauls": k_best - 1, "cycles": k_best, "replace_every": k_best * x_best,
            "cost_rate": g_best, "repairs_per_cycle": repairs}

    if k_best == max_cycles and not replace_only:
        base["warnings"].append(
            f"The lowest cost rate found is at the most overhauls searched ({kmax}). Raise the most overhauls to "
            "search further.")
    others = [c for c in comparisons if c.get("cost_rate") is not None and math.isfinite(c["cost_rate"])]
    runner = min(others, key=lambda c: c["cost_rate"]) if others else None
    # A plan of another kind can be cheaper still: RePyability searches N up to the limit, and the
    # cost rate can dip again far beyond it (overhaul only), or a failure limit can beat any fixed
    # interval. Said plainly, never hidden.
    cheaper = runner if runner and runner["cost_rate"] < g_best * (1 - 1e-9) else None
    if cheaper:
        base["warnings"].append(
            f"{cheaper['label']}: cost rate {(-cheaper['vs_best_pct']):.1f}% lower than the best interval to replace at."
            if replace_only else
            f"{cheaper['label']}: cost rate {(-cheaper['vs_best_pct']):.1f}% lower than the best overhaul-and-replace "
            f"plan searched (up to {kmax} overhauls). Raise the most overhauls to search further.")

    # The curves: cost rate over X for N = 0 … a few (and the best N), around the best X.
    t = np.linspace(0.15 * x_best, 3.0 * x_best, 120)
    shown = sorted({*range(0, min(_CHART_LINES, kmax) + 1), k_best - 1})
    series = []
    for n in shown:
        g = _rate(rep, t, n + 1, factor, cp)
        series.append({"overhauls": n, "cost_rate": [float(v) if math.isfinite(v) else None for v in g]})

    return _json_safe({
        **base, "pays": True, "best": best, "comparisons": comparisons, "by_overhauls": rows,
        "either_side": either_side, "near_best": near_best(rep, k_best, factor, cp, x_best, g_best),
        "runner_up": runner["id"] if runner else None,
        "cheaper": cheaper["id"] if cheaper else None,
        "curve": {"t": t.tolist(), "series": series},
        "sentence": _sentence(best, unit, runner, replace_only),
    })


def _repair_forever(model, rep, cr: float) -> dict[str, Any]:
    """Run to failure for a unit whose failures don't get more frequent: repair every failure and never
    replace, at the long-run cost rate repair cost x failures per unit time, Λ(t) / t (constant for a
    constant rate: 1,200 a repair at one failure per 25,000 h is 0.048 an hour). Not the failure-limit
    policy: its search stops at a set number of failures, and replacing at the 30th adds cp / (30 x
    MTBF) for nothing."""
    out: dict[str, Any] = {"id": "run_to_failure", "label": "Run to failure: repair every failure, never replace"}
    try:
        with np.errstate(all="ignore"):
            t1 = float(rep.expected_time_to_nth_failure(1))
            horizon = 1e4 * t1
            rate = cr * float(np.asarray(model.cif(horizon), dtype=float).ravel()[0]) / horizon
        out["cost_rate"] = rate if math.isfinite(rate) and rate >= 0 else None
    except (ValueError, ArithmeticError, TypeError) as exc:
        out.update(cost_rate=None, reason=f"No long-run cost: {exc}")
    return out


def _run_to_failure(model, cr: float, cp: float) -> dict[str, Any]:
    """Repair each failure and replace at the n-th (the best n): RePyability's failure-limit
    policy with the replacement as the renewal. A replacement no dearer than a repair means
    replacing at every failure. ``expected_time``: when that failure comes, on average, so the plan
    can be read beside one that replaces at a time."""
    out: dict[str, Any] = {"id": "run_to_failure", "label": "Run to failure: repair, then replace at a failure"}
    try:
        with np.errstate(all="ignore"):
            if cp <= cr:
                rep = _unit(model, cp * 0.5, cp) if cp > 0 else None
                t1 = float(rep.expected_time_to_nth_failure(1)) if rep is not None else math.nan
                out.update(failure_count=1, cost_rate=cp / t1 if t1 > 0 else None,
                           expected_time=t1 if t1 > 0 and math.isfinite(t1) else None)
            else:
                out.update(failure_limit(_unit(model, cr, cp)))
    except (ValueError, ArithmeticError) as exc:
        out.update(cost_rate=None, reason=f"No long-run cost: {exc}")
    return out


def _about(v: float) -> str:
    from backend.services.strategy import fmt_about

    return fmt_about(v)


def _fmt(v: float) -> str:
    from backend.services.strategy import fmt_num

    return fmt_num(v)


def _sentence(best: dict, unit: str, runner: dict | None, replace_only: bool = False) -> str:
    from backend.units import unit_in_text

    u = f" {unit_in_text(unit)}" if unit else ""
    x = f"{_fmt(best['interval'])}{u}"
    if best["overhauls"] == 0:
        plan = f"Replace every {x}" if replace_only else f"Replace every {x}; overhauls don't pay"
    else:
        n = best["overhauls"]
        plan = (f"Overhaul every {x} and replace the unit after {n} overhaul{'s' if n != 1 else ''} "
                f"(every {_fmt(best['replace_every'])}{u})")
    if runner and runner.get("vs_best_pct") is not None and runner["vs_best_pct"] < 0:
        return (f"{plan}: the cheapest {'interval' if replace_only else 'overhaul-and-replace plan searched'}. But {runner['label'].lower()} costs "
                f"{-runner['vs_best_pct']:.1f}% less than it.")
    if runner and runner.get("saving_pct") is not None and runner["saving_pct"] > 0.05:
        return f"{plan}. That costs {runner['saving_pct']:.0f}% less than the next best: {runner['label'].lower()}."
    return f"{plan}."


_RENEWED = "A replacement makes it new; it isn't overhauled."
_RENEWED_EITHER = "An overhaul or a replacement makes it as good as new."

#: The inputs a call, and a saved analysis, takes (besides the model).
INPUTS = ("cost_repair", "cost_overhaul", "cost_replace", "overhaul_restores", "unit", "downtime_repair",
          "downtime_overhaul", "downtime_replace", "downtime_cost", "max_overhauls", "current_interval", "use_per_year")


def one_systems_failures(results: dict | None) -> int | None:
    """The failures in the record of a fit of one system (``one_system``), or None for a fleet's."""
    r = results or {}
    return int(r["n_events"]) if r.get("n_systems") == 1 and r.get("n_events") else None


def _from_the_fit(out: dict, fit, data_end, one_system: int | None = None) -> dict[str, Any]:
    """What the fit says about the answer, as Plan ahead › Overhaul interval gives it: how far the
    replacement is past the longest record (``beyond_data``) and, for a unit that's only replaced, the
    interval's 90% range from the fit's uncertainty (``interval_range``) and, when the fit is of one
    system (``one_system``: the failures in its record), where its record ends against the interval (``at_end``)."""
    from backend.recurrent import beyond_data
    from backend.recurrent_forecast import overhaul_range

    if not out.get("best"):
        return out
    more: dict[str, Any] = {"beyond_data": beyond_data(out["best"]["replace_every"], data_end)}
    if out["replace_only"]:
        try:
            more["interval_range"] = overhaul_range(fit, out["costs"]["repair"], out["costs"]["replace"])
        except Exception:  # noqa: BLE001 - the interval stands without its range
            left_out("overhaul_replace._from_the_fit")
            more["interval_range"] = {"ci": None, "reason": "No range could be worked out for this fit."}
        if one_system:
            rep = _unit(_model(fit), out["costs"]["repair"], out["costs"]["replace"])
            end = renewed_at_end(rep, data_end, out["best"]["cost_rate"])
            more["at_end"] = end and {**end, "failures": one_system}
    return {**out, **more}


def _same_model(params_or_model, fit) -> bool:
    """Whether a saved analysis's own parameters are still the fit's (it may have been fitted again since)."""
    a, b = _model(params_or_model), _model(fit)
    with np.errstate(all="ignore"):
        t = float(_unit(b, 1.0, 2.0).expected_time_to_nth_failure(1))
        x = np.array([0.5, 1.0, 5.0]) * t
        got, own = (np.asarray(m.cif(x), dtype=float).ravel() for m in (a, b))
    return bool(np.allclose(got, own, rtol=1e-4, atol=0.0))


def from_inputs(inputs: dict, live=None, *, fit=None, data_end=None, one_system: int | None = None) -> dict[str, Any]:
    """Run it from an endpoint body or a saved analysis's inputs: the model is ``live`` (a saved
    repairable model, read by the caller) or ``form`` + ``params`` (crow_amsaa, duane, hpp,
    cox_lewis; params as numbers or ``{name, value}``). ``fit``: the fitted model those parameters came
    from (``live`` is its own), for the interval's range; ``data_end`` where its record stops, ``one_system`` when it's one
    system's: the failures in it. ``either`` in the inputs: the renewal is an overhaul or a replacement (Plan
    ahead › Overhaul interval, the same sums), kept with the answer so it's worded as it was, with what
    repairs alone cost (``repairs_only``) as that page gives it."""
    if live is not None:
        fit = live
    else:
        form = str(inputs.get("form") or "").strip()
        params = inputs.get("params") or []
        if not form or not params:
            raise FitError("Choose a saved repairable model, or enter the model's form and parameters.")
        live = {"model_id": form, "params": params}
        if fit is not None and not _same_model(live, fit):
            fit = None
    out = optimal_overhaul_replace(live, **{k: inputs.get(k) for k in INPUTS})
    if inputs.get("either") and out.get("replace_only"):
        out["either"] = True
        out["assumptions"] = [_RENEWED_EITHER if a == _RENEWED else a for a in out["assumptions"]]
        if out["pays"]:
            out["repairs_only"] = _json_safe(repairs_only(
                _model(live), out["costs"]["repair"], 3.0 * out["best"]["interval"], out["best"]["cost_rate"]))
    return out if fit is None else _from_the_fit(out, fit, data_end, one_system)


def headline(results: dict) -> str:
    """One line for a saved analysis' list row."""
    from backend.units import unit_in_text

    best = (results or {}).get("best")
    if not best:
        return "Lowest-cost plan: Repair on failure"
    u = f" {unit_in_text(results.get('unit'))}" if results.get("unit") else ""
    if best["overhauls"] == 0:
        return f"Optimal replacement interval: {_about(best['interval'])}{u}"
    n = best["overhauls"]
    return (f"Optimal overhaul interval: {_about(best['interval'])}{u} · "
            f"Overhauls before replacement: {n}")
