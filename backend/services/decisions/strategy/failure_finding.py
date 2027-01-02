"""Failure finding: how often to test a hidden function.
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

from backend import log_facts
from backend.fitting import surpyval_extras
from backend import levels
from backend.units import singular_unit, unit_in_text
from backend.optional import left_out

from backend.services.decisions.strategy.common import (
    StrategyError,
    _model_from_params,
    _param_bounds,
    _plain,
    _scalar,
    fmt_num,
)


#: The one-sided 90% normal quantile (backend.levels: a life bound is 90% one-sided).
_Z_ONE_SIDED = levels.Z_ONE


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
                left_out("strategy._ffi_bound")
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


@log_facts.logged("calculation", log_facts.only("failure_finding"))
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
