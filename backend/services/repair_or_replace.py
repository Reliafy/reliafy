"""Repair again or replace? The cheapest rule for a new unit in a fleet (gap 4.6).

In plain words: units that fail often also tend to be written off sooner. A joint frailty model
describes a fleet's repeat failures and its write-offs together, and gives each unit a frailty: a
score of how much more often than a typical unit it fails (1 is typical; 2 fails twice as often).
For a new unit, whose frailty isn't known yet, three rules are priced:

* keep repairing: repair every failure until the unit is written off;
* replace at an age: as above, but replace a unit that reaches the best age;
* replace at a failure: repair the first k - 1 failures and replace at the k-th (a count of
  failures is how a fleet finds its worst units).

The maths is RePyability's (``RepairOrReplace.fleet_policy``, 0.20), called through
``repy_compat``: each rule's long-run cost per unit of the model's time, by the renewal-reward
theorem, worked out numerically from the model (no simulation), so it is free. The model is a
surpyval joint frailty model built from typed parameters (``JointFrailty.from_params``): Weibull
baselines, a gamma frailty, on the calendar time scale. A model built from parameters carries no
covariance, so there are no bands on the cost rates. Undiscounted (no discount rate is taken).
Reliafy adds only each rule against the lowest one, as a %.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from backend.fitting import FitError, _json_safe

DEFAULT_MAX_FAILURES = 30
MAX_FAILURES = 100

#: The inputs a call takes.
INPUTS = ("recurrent_scale", "recurrent_shape", "write_off_scale", "write_off_shape", "frailty_variance",
          "frailty_power", "cost_repair", "cost_replace", "cost_failure", "cost_write_off", "max_failures", "unit")

_RULES = (("keep repairing", "keep_repairing", "Keep repairing until written off"),
          ("replace at age", "replace_at_age", "Replace at an age"),
          ("replace at failure", "replace_at_failure", "Replace at a failure"))


def _number(value, label: str, *, minimum: float = 0.0, strict: bool = False, required: bool = True,
            default: float | None = None):
    if value is None or value == "":
        if required:
            raise FitError(f"Enter the {label}.")
        return default
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise FitError(f"The {label} must be a number.")
    if not math.isfinite(v) or v < minimum or (strict and v <= minimum):
        raise FitError(f"The {label} must be {'more than' if strict else 'at least'} {minimum:g}.")
    return v


def _model(scale_r: float, shape_r: float, scale_w: float, shape_w: float, theta: float, power: float):
    from surpyval import JointFrailty

    try:
        return JointFrailty.from_params((scale_r, shape_r), (scale_w, shape_w), theta, power)
    except (ValueError, TypeError) as exc:
        raise FitError(f"The joint frailty model can't be built from these parameters: {exc}") from exc


def _finite(v) -> float | None:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def repair_or_replace(*, recurrent_scale, recurrent_shape, write_off_scale, write_off_shape, frailty_variance,
                      frailty_power=None, cost_repair, cost_replace, cost_failure=None, cost_write_off=None,
                      max_failures=None, unit: str | None = "") -> dict[str, Any]:
    """The three rules' long-run cost rates for a new unit of the fleet, and the lowest. Raises
    FitError with what to do for inputs it can't use."""
    from backend.services import repy_compat

    scale_r = _number(recurrent_scale, "repeat failures' scale", strict=True)
    shape_r = _number(recurrent_shape, "repeat failures' shape", strict=True)
    scale_w = _number(write_off_scale, "write-offs' scale", strict=True)
    shape_w = _number(write_off_shape, "write-offs' shape", strict=True)
    theta = _number(frailty_variance, "frailty variance")
    power = _number(frailty_power, "frailty's power on write-offs", required=False, default=1.0, minimum=-1e9)
    cr = _number(cost_repair, "repair cost (per failure)")
    cp = _number(cost_replace, "replacement cost", strict=True)
    cf = _number(cost_failure, "cost of each failure besides its repair", required=False, default=0.0)
    cw = _number(cost_write_off, "write-off cost", required=False)
    kmax = int(_number(max_failures, "most failures to search", required=False, default=DEFAULT_MAX_FAILURES,
                       minimum=1))
    if kmax > MAX_FAILURES:
        raise FitError(f"Search between 1 and {MAX_FAILURES} failures before a replacement.")
    unit = str(unit or "").strip()

    model = _model(scale_r, shape_r, scale_w, shape_w, theta, power)
    try:
        with np.errstate(all="ignore"):
            policy = repy_compat.repair_or_replace_policy(model, repair_cost=cr, replacement_cost=cp,
                                                          failure_cost=cf, write_off_cost=cw,
                                                          max_failures=kmax, uncertainty=False)
    except (ValueError, NotImplementedError, ArithmeticError) as exc:
        raise FitError(str(exc)) from exc

    best_age = _finite(policy.best_age)
    rates = {"keep repairing": _finite(policy.keep_repairing_cost_rate),
             "replace at age": _finite(policy.age_cost_rate) if best_age is not None else None,
             "replace at failure": _finite(policy.failure_count_cost_rate)}
    lowest = _finite(policy.cost_rate)
    rules = []
    for name, rid, label in _RULES:
        g = rates[name]
        row: dict[str, Any] = {"id": rid, "label": label, "cost_rate": g, "lowest": name == policy.recommended,
                               "vs_lowest_pct": ((g - lowest) / lowest * 100.0
                                                 if g is not None and lowest and lowest > 0 else None)}
        if rid == "replace_at_age":
            row["age"] = best_age
        if rid == "replace_at_failure":
            row["failure_count"] = int(policy.best_failure_count)
        rules.append(row)

    warnings = []
    if int(policy.best_failure_count) == kmax and policy.recommended == "replace at failure":
        warnings.append(f"The lowest cost rate is at the most failures searched ({kmax}). Raise the most "
                        "failures to search further.")
    if rates["keep repairing"] is None:
        warnings.append("Keep repairing has no finite long-run cost rate here: a new unit's expected life or "
                        "repairs before write-off are unbounded (a frailty variance large against the write-offs' "
                        "shape).")

    write_off = cw if cw is not None else cp + cf
    return _json_safe({
        "unit": unit,
        "method": "numerical",
        "model": {"family": "gamma frailty", "recurrent": [scale_r, shape_r], "write_off": [scale_w, shape_w],
                  "frailty_variance": theta, "frailty_power": power},
        "costs": {"repair": cr, "replace": cp, "failure": cf, "write_off": write_off},
        "max_failures": kmax,
        "lowest": {"id": next(r["id"] for r in rules if r["lowest"]), "cost_rate": lowest},
        "rules": rules,
        "bounds": "None: a model built from typed parameters carries no covariance.",
        "notes": list(policy.notes or ()),
        "warnings": warnings,
        "assumptions": [
            "A unit's failures are minimal repairs at its frailty times the fleet's baseline rate "
            "(a typical unit expects (t / scale)^shape failures by age t).",
            "A unit is written off at a Weibull hazard times its frailty to the given power; a new unit's "
            "frailty is drawn from a gamma distribution with mean 1 and the given variance.",
            "Each failure costs its repair plus the failure cost; a write-off costs the write-off cost "
            "(default: replacement plus failure cost); a planned replacement costs the replacement cost.",
            "Long-run cost per unit of the model's time over many replacement cycles, undiscounted.",
        ],
    })


def from_inputs(inputs: dict) -> dict[str, Any]:
    """Run it from an endpoint body or a tool call's arguments."""
    return repair_or_replace(**{k: inputs.get(k) for k in INPUTS})
