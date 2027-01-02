"""One planned replacement of one unit: as planned, now, later or skipped.
"""

from __future__ import annotations

import math
from typing import Optional

from backend import log_facts
from backend.services.decisions.strategy.common import StrategyError, _model_from_params, fmt_num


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


@log_facts.logged("calculation", log_facts.only("replacement_options"))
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
        # The added expected cost of the slip is the deferred option's cost against as planned, the same
        # figure as the table's row (both run to the following planned replacement). RePyability's
        # ``delay_effect.added_cost`` is the added chance of failing first times (failure − planned cost):
        # it leaves out the planned cost moving later, repeat failures and the shorter following interval,
        # so it isn't the cost of the delay on the table's basis (persona MNE-OPT-01: +$835.8 vs +$310.3).
        deferred = next(o for o in options if o["kind"] == "defer")
        out["delay_effect"] = {
            "delay": late,
            "failure_probability_planned": float(de.failure_probability_planned),
            "failure_probability_delayed": float(de.failure_probability_done),
            "added_failure_probability": float(de.added_failure_probability),
            "added_cost": -deferred["saving"],
        }
        out["slack_effect"] = {
            "interval": e, "slack": late,
            "risk_on_time": float(sl.risk_on_time), "risk_at_limit": float(sl.risk_at_limit),
            "added_risk": float(sl.added_risk),
            "cost_rate_on_time": float(sl.cost_rate_on_time), "cost_rate_at_limit": float(sl.cost_rate_at_limit),
            "added_cost_rate": float(sl.added_cost_rate),
        }
    return out
