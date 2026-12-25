"""What a repairable RBD block holds beyond its life and repair models (#99,
#100, #156, #157): costs, instant repair, scheduled preventive maintenance
(age, block or condition-based replacement, opportunistic renewal in a
maintenance group) and proof-tested hidden failures (staggered, imperfect
tests) — turned into RePyability ``RepairableRBD`` component specs.

Graph format (all optional; a block without any of them is built exactly as
before, as a plain ``NonRepairable``)::

    node.data = {
        ...,                                   # label, model, repair, state
        "instant_repair": true,                # repaired in zero time: it still
                                               #   fails (and costs), never down;
                                               #   no repair model needed
        "costs": {"repair": 200, "replace": 1500,   # charged per failure
                  "downtime": 50,                   # per unit time *this block* is down
                  "acquisition": 20000},            # purchase price (one-off)
        "preventive": {"policy": "age" | "block",   # scheduled replacement
                       "interval": 580, "duration": 7, "cost": 1000,
                       "opportunity": 400},         # age policy: renewed early, from
                                                    #   this age, at a stop of its
                                                    #   maintenance group (#108)
        "preventive": {"policy": "condition",       # replaced on condition (#96):
                       "interval": 720,             #   inspected this often, and
                       "threshold": 0.05,           #   replaced if more likely than
                       "inspection_cost": 40,       #   this to fail before the next
                       "duration": 7, "cost": 1000},
        "inspection": {"interval": 8760,            # hidden failures, found only
                       "duration": 4, "cost": 300,  #   at these proof tests (any
                       "offset": 4380,              #   life, #144); the first test
                       "coverage": 0.9,             #   (staggered), the share of
                       "full_test": 43800},         #   failures a test finds, and
                                                    #   the full test that finds
                                                    #   the rest (#136)
        "maintenance_group": "north pumps",    # shares the group's set-up cost
        "crew_priority": 2,                    # its place in the repair-crew queue
        "duty": 0.25,                          # runs a quarter of the time: its life is
                                               #   in operating time (RePyability's duty)
    }
    # A task counted in running hours ("every 500 running hours"): its times
    # (interval, opportunity, first test, full test) are in the block's running time.
    node.data["preventive"]["basis"] = "operating"     # or "calendar" (the default)
    node.data["inspection"]["basis"] = "operating"
    graph["costs"] = {"downtime_rate": 500,    # per unit time the *system* is down
                      "horizon": 87600,        # ownership horizon for the total cost
                      "discount_rate": 7}      # % a year: the total as a present value (#219)
    graph["maintenance_groups"] = {"north pumps": {"setup_cost": 2000,
                                                   "system_down": false}}

The diagram's repair crews, standby groups and safety function are in
:mod:`backend.services.rbd_policies`.

A ``duration`` is a number (a fixed time), ``0``/missing for instant, or a
life-model-like spec (``distribution_id`` + ``params``). A cost charged per
action — ``repair``, ``replace`` and the preventive and test ``cost`` — may be
a range ``{"min": 100, "max": 300}`` instead of a number: RePyability draws it
afresh at every action from a uniform distribution (surpyval's ``Uniform``), so
the simulated cost spreads while the exact cost rate takes its mean. The
downtime cost and the purchase price are single numbers (as in RePyability).
A block has either a
preventive schedule or proof tests, not both (as in RePyability). Times are in
the diagram's unit, costs in whatever currency the user works in.

A block's ``duty`` (a fraction in (0, 1]) is the share of the time it runs:
its life model is then read as operating time and RePyability stretches it onto
the diagram's clock; repairs stay on the clock. A task (a replacement or a
proof test) is counted on the calendar or in running hours (its ``basis``,
stored as entered). One in running hours goes to RePyability as written, with
``"basis": "operating"`` and the block's duty, and RePyability puts its times
onto the clock; its levers, ``with_intervals`` and interval choices then take
and give them in running hours too. A blank Runs share means the block runs
all the time, so running hours are calendar hours and the task goes as a
calendar one, with the same numbers. Blocks saved before the basis existed
carried ``preventive.operating_interval`` (the interval in running hours, with
``interval`` the app's own division by the duty): :func:`with_task_basis`
reads them as a running-hours task, giving the same numbers, with no stored
data rewritten.

This module also splits the system's downtime into what failures cause and
what planned outages (maintenance and test durations) add, and extends the
default simulation window so maintenance cycles are covered.
"""

from __future__ import annotations

import copy
import math
import re
from typing import Any, Optional

import numpy as np

from backend.errors import client_message
from backend.services.rbd_analysis import AnalysisError
from backend.optional import left_out

#: Block cost fields -> RePyability component spec keys.
COST_KEYS = {
    "repair": "repair_cost",
    "replace": "replace_cost",
    "downtime": "downtime_cost",
    "acquisition": "acquisition_cost",
}
COST_NAMES = {
    "repair": "repair cost",
    "replace": "replacement cost",
    "downtime": "downtime cost per unit time",
    "acquisition": "purchase price",
}
#: The block costs that may be a range (RePyability draws them per failure).
RANGED_COSTS = ("repair", "replace")
POLICIES = ("age", "block", "condition")
#: What a task's times are counted in (RePyability's ``"basis"``): the
#: calendar (the diagram's clock, the default) or the block's running hours.
BASES = ("calendar", "operating")
#: The times of a task that a basis applies to (RePyability converts them).
TASK_TIMES = {"preventive": ("interval", "opportunity"), "inspection": ("interval", "offset", "full_test")}
#: Block fields beyond the models that make a block a component spec.
EXTRA_KEYS = ("instant_repair", "costs", "preventive", "inspection", "maintenance_group", "crew_priority",
              "repair_quality", "duty", "replacement")
#: The default simulation window covers at least this many of the longest
#: maintenance or test interval in the diagram.
HORIZON_INTERVALS = 10
#: Simulations of each diagram (with the plan and without it) RePyability
#: runs to split a simulated window's downtime into planned and unplanned.
SPLIT_SIMS = 2000
SPLIT_SEED = 1


def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _number(value, what: str, label: str, *, positive: bool = False) -> Optional[float]:
    """A non-negative (or positive) finite number, None when left blank."""
    if _blank(value):
        return None
    if isinstance(value, bool):  # True isn't 1 (RePyability refuses it too, since 0.13)
        raise AnalysisError(f"“{label}”: the {what} must be a number.")
    try:
        x = float(value)
    except (TypeError, ValueError):
        raise AnalysisError(f"“{label}”: the {what} must be a number.") from None
    if not np.isfinite(x) or x < 0 or (positive and x == 0):
        raise AnalysisError(
            f"“{label}”: the {what} must be {'a positive' if positive else 'a non-negative'} "
            "finite number."
        )
    return x


def _cost(value, what: str, label: str, *, ranged: bool = True):
    """A cost: a non-negative number (None when blank) or, where RePyability
    draws it afresh per action (``ranged``), a ``{"min", "max"}`` range as
    surpyval's ``Uniform`` — a range of zero width is just the number."""
    if not isinstance(value, dict):
        return _number(value, what, label)
    if not ranged:
        raise AnalysisError(f"“{label}”: the {what} must be a single number, not a range.")
    if set(value) - {"min", "max"}:
        raise AnalysisError(f"“{label}”: a {what} range takes only a min and a max.")
    low = _number(value.get("min"), f"{what} minimum", label)
    high = _number(value.get("max"), f"{what} maximum", label)
    if low is None or high is None:
        raise AnalysisError(f"“{label}”: the {what} range needs both a min and a max.")
    if low > high:
        raise AnalysisError(f"“{label}”: the {what} range's min is above its max.")
    if low == high:
        return low
    import surpyval as sp

    return sp.Uniform.from_params([low, high])


def _priced(cost) -> bool:
    """Whether a validated cost charges anything (a range always does)."""
    return cost is not None and not (isinstance(cost, float) and cost == 0.0)


def _dict(value, what: str, label: str) -> Optional[dict]:
    if value is None or value is False:
        return None
    if not isinstance(value, dict):
        raise AnalysisError(f"“{label}”: {what} must be an object.")
    return value


def block_costs(data: dict, label: str) -> dict:
    """The block's costs as RePyability spec keys (only those given)."""
    costs = _dict(data.get("costs"), "costs", label) or {}
    unknown = set(costs) - set(COST_KEYS)
    if unknown:
        raise AnalysisError(
            f"“{label}”: unknown cost field(s) {', '.join(sorted(map(str, unknown)))} — "
            f"use {', '.join(COST_KEYS)}."
        )
    out = {}
    for key, spec_key in COST_KEYS.items():
        value = _cost(costs.get(key), COST_NAMES[key], label, ranged=key in RANGED_COSTS)
        if value is not None:
            out[spec_key] = value
    return out


def _duration(raw, what: str, label: str, resolve_model):
    """``"instant"`` (blank or 0), a fixed time (a number), or a model."""
    if _blank(raw) or raw == "instant":
        return "instant"
    if isinstance(raw, dict):
        from backend.services.rbd_analysis import _build_distribution

        return _build_distribution(raw, f"{label} ({what})", resolve_model, None)
    value = _number(raw, what, label)
    if not value:
        return "instant"
    import surpyval as sp

    return sp.ExactEventTime.from_params(value)


def _probability(value, what: str, label: str) -> Optional[float]:
    """A probability in [0, 1], None when left blank."""
    x = _number(value, what, label)
    if x is not None and x > 1.0:
        raise AnalysisError(f"“{label}”: the {what} must be a probability, from 0 to 1 (0% to 100%); "
                            f"it's {x * 100:g}%.")
    return x


def duty_fraction(data: dict, label: str) -> Optional[float]:
    """The block's duty, the share of the time it runs, in (0, 1]; None when
    blank (it runs all the time)."""
    value = data.get("duty")
    if _blank(value):
        return None
    x = _number(value, "duty (the share of the time it runs)", label, positive=True)
    if x > 1.0:
        raise AnalysisError(
            f"“{label}”: Runs (duty) is the share of the time it runs, from just above 0 to 1 (100%).")
    return x


def _legacy_task(pm: dict, data: dict) -> dict:
    """A replacement saved with ``operating_interval`` (before tasks had a
    basis) as a running-hours task: the interval is that, and an early-renewal
    age, which was on the calendar, goes into running hours through the duty,
    so the numbers RePyability works out are the ones it gave then."""
    out = {k: v for k, v in pm.items() if k != "operating_interval"}
    out["basis"] = "operating"
    out["interval"] = pm["operating_interval"]
    duty = data.get("duty")
    if not _blank(pm.get("opportunity")) and not isinstance(duty, bool) and isinstance(duty, (int, float)) \
            and 0 < duty < 1:
        try:
            out["opportunity"] = float(f"{float(pm['opportunity']) * float(duty):.12g}")
        except (TypeError, ValueError):
            pass  # left as it was: preventive_spec says what's wrong with it
    return out


def with_task_basis(data: dict) -> dict:
    """The block's data with each task in the current shape: a replacement
    saved with ``operating_interval`` read as a running-hours task
    (``basis: "operating"``, its interval that). Everything else as it is.
    Pure: nothing is changed in place, and stored data needn't be rewritten."""
    pm = data.get("preventive") if isinstance(data, dict) else None
    if isinstance(pm, dict) and not _blank(pm.get("operating_interval")):
        return {**data, "preventive": _legacy_task(pm, data)}
    if isinstance(pm, dict) and "operating_interval" in pm:
        return {**data, "preventive": {k: v for k, v in pm.items() if k != "operating_interval"}}
    return data


def graph_with_task_basis(graph: dict) -> dict:
    """The diagram with :func:`with_task_basis` on every block (a shallow copy
    where anything changed)."""
    nodes = (graph or {}).get("nodes") or []
    new, changed = [], False
    for n in nodes:
        data = n.get("data") if isinstance(n, dict) else None
        moved = with_task_basis(data) if isinstance(data, dict) else data
        changed = changed or moved is not data
        new.append({**n, "data": moved} if moved is not data else n)
    return {**graph, "nodes": new} if changed else graph


def task_basis(task: Optional[dict], label: str = "") -> str:
    """``"operating"`` (running hours) or ``"calendar"`` for a task's times
    (blank is the calendar); refuse any other basis."""
    basis = (task or {}).get("basis")
    if _blank(basis):
        return "operating" if not _blank((task or {}).get("operating_interval")) else "calendar"
    if basis not in BASES:
        raise AnalysisError(
            f"“{label}”: a task is counted on the calendar or in running hours (basis “calendar” or "
            "“operating”).")
    return basis


def running_hours(data: dict, key: str) -> bool:
    """Whether the block's ``key`` task (``"preventive"`` or ``"inspection"``)
    is counted in running hours."""
    task = with_task_basis(data).get(key)
    try:
        return isinstance(task, dict) and task_basis(task) == "operating"
    except AnalysisError:
        return False


def calendar_time(value, data: dict, key: str) -> Optional[float]:
    """One of a task's times on the diagram's clock: as it is for a calendar
    task, over the block's duty for one in running hours (a blank Runs share
    is all the time). None for a blank or bad value."""
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    if not running_hours(data, key):
        return x
    try:
        duty = duty_fraction(data, "")
    except AnalysisError:
        duty = None
    return x / (duty or 1.0)


def calendar_interval(pm: dict, data: dict, label: str) -> Optional[float]:
    """A replacement's interval on the diagram's clock (a running-hours one
    over the block's duty; a blank Runs share is all the time)."""
    task = with_task_basis({**data, "preventive": pm})["preventive"]
    hours = _number(task.get("interval"), "preventive-maintenance interval", label, positive=True)
    if hours is None or task_basis(task, label) != "operating":
        return hours
    duty = duty_fraction(data, label)
    return hours / (1.0 if duty is None else duty)


def _basis_entry(task: dict, data: dict, label: str) -> dict:
    """``{"basis": "operating"}`` for a running-hours task on a block that runs
    part of the time (RePyability then puts its times onto the clock through
    the duty); nothing otherwise — on the calendar, or running all the time,
    when running hours are calendar hours."""
    if task_basis(task, label) != "operating":
        return {}
    duty = duty_fraction(data, label)
    return {"basis": "operating"} if duty is not None and duty < 1.0 else {}


def preventive_spec(data: dict, label: str, resolve_model=None) -> Optional[dict]:
    """RePyability's ``"preventive"`` spec for the block, or None.

    ``"age"`` and ``"block"`` replace on a schedule; ``"condition"`` (#96)
    inspects the unit every ``interval`` while it is up, in no time, and
    replaces it when it is more likely than ``threshold`` to fail before the
    next inspection. An age-replaced block in a maintenance group may also be
    renewed early, from its ``opportunity`` age, at the group's stops (#108).
    """
    pm = _dict(data.get("preventive"), "the preventive maintenance", label)
    if pm is None:
        return None
    data = with_task_basis(data)
    pm = data["preventive"]
    policy = pm.get("policy") or "age"
    if policy not in POLICIES:
        raise AnalysisError(
            f"“{label}”: the preventive-maintenance policy must be age, block or condition-based "
            "replacement."
        )
    condition = policy == "condition"
    interval = _number(pm.get("interval"),
                       "inspection interval" if condition else "preventive-maintenance interval",
                       label, positive=True)
    if interval is None:
        raise AnalysisError(
            f"“{label}”: set the inspection interval (how often its condition is checked)."
            if condition else
            f"“{label}”: set the preventive-maintenance interval (how often it's replaced).")
    spec: dict[str, Any] = {
        "interval": interval,
        "policy": policy,
        "duration": _duration(pm.get("duration"), "preventive-maintenance duration", label, resolve_model),
        **_basis_entry(pm, data, label),
    }
    cost = _cost(pm.get("cost"), "preventive-maintenance cost", label)
    if _priced(cost):
        spec["cost"] = cost
    if condition:
        threshold = _probability(pm.get("threshold"), "replacement threshold", label)
        if threshold is None:
            raise AnalysisError(
                f"“{label}”: set the replacement threshold — the chance of failing before the next "
                "inspection above which the unit is replaced (e.g. 0.05).")
        spec["threshold"] = threshold
        inspecting = _cost(pm.get("inspection_cost"), "condition inspection cost", label)
        if _priced(inspecting):
            spec["inspection_cost"] = inspecting
    else:
        for key, name in (("threshold", "a replacement threshold"), ("inspection_cost", "an inspection cost")):
            if not _blank(pm.get(key)):
                raise AnalysisError(
                    f"“{label}”: {name} applies only to condition-based replacement.")
    opportunity = pm.get("opportunity")
    if not _blank(opportunity):
        if policy != "age":
            raise AnalysisError(
                f"“{label}”: early renewal at a group stop (the opportunity age) applies only to age "
                "replacement.")
        age = _number(opportunity, "opportunity age", label)
        if age > interval:
            raise AnalysisError(
                f"“{label}”: the opportunity age must be from 0 to the replacement interval "
                f"({interval:g}).")
        if maintenance_group(data, label) is None:
            raise AnalysisError(
                f"“{label}”: early renewal needs a maintenance group whose stops give the "
                "opportunity — set the block's maintenance group.")
        spec["opportunity"] = age
    restoration = pm.get("restoration")
    if restoration is not None:
        # A task that restores the unit only partly (Kijima I or II), from the Explorer's task: the
        # tree plan writes it only where the installed RePyability takes it (rbd_tree_plan).
        from backend.services import repy_compat

        if not repy_compat.plan_supports()["restoration"]:
            raise AnalysisError(
                f"“{label}”: its maintenance restores it only partly, which needs the next library update.")
        spec["restoration"] = {"model": restoration.get("model"), "q": float(restoration.get("q"))}
        if not _blank(pm.get("replace_every")):
            spec["replace_every"] = int(pm["replace_every"])
            spec["replacement_cost"] = float(pm.get("replacement_cost") or 0.0)
    return spec


def inspection_spec(data: dict, label: str, resolve_model=None) -> Optional[dict]:
    """RePyability's ``"inspection"`` spec (hidden failures, proof-tested), or None.

    Any life distribution (#144). A test may be staggered (``offset``, the time
    of the first test) and imperfect (``coverage``, the share of failures a
    test finds; the rest wait for a ``full_test``, which finds every one)."""
    test = _dict(data.get("inspection"), "the proof test", label)
    if test is None:
        return None
    interval = _number(test.get("interval"), "proof-test interval", label, positive=True)
    if interval is None:
        raise AnalysisError(
            f"“{label}”: set the proof-test interval — a hidden failure is only found by a test."
        )
    spec: dict[str, Any] = {
        "interval": interval,
        "duration": _duration(test.get("duration"), "proof-test duration", label, resolve_model),
        **_basis_entry(test, data, label),
    }
    cost = _cost(test.get("cost"), "proof-test cost", label)
    if _priced(cost):
        spec["cost"] = cost
    offset = _number(test.get("offset"), "first proof-test time", label)
    if offset:
        if offset >= interval:
            raise AnalysisError(
                f"“{label}”: the first proof test must fall within the first interval — from 0 to "
                f"less than {interval:g}.")
        spec["offset"] = offset
    coverage = _probability(test.get("coverage"), "proof-test coverage", label)
    if coverage is not None and coverage < 1.0:
        full = _number(test.get("full_test"), "full proof-test interval", label, positive=True)
        if full is None:
            raise AnalysisError(
                f"“{label}”: a proof test that finds only {coverage:.0%} of failures needs a full test "
                "that finds the rest — set the full-test interval (a whole multiple of the test "
                "interval).")
        ratio = full / interval
        if round(ratio) < 1 or abs(ratio - round(ratio)) > 1e-9 * ratio:
            raise AnalysisError(
                f"“{label}”: the full-test interval ({full:g}) must be a whole multiple of the "
                f"proof-test interval ({interval:g}).")
        spec["coverage"] = coverage
        spec["full_test"] = interval * round(ratio)
    return spec


def maintenance_group(data: dict, label: str) -> Optional[str]:
    """The block's maintenance group name (#108), or None."""
    group = data.get("maintenance_group")
    if _blank(group):
        return None
    if not isinstance(group, str):
        raise AnalysisError(f"“{label}”: the maintenance group must be a name.")
    return group.strip()


def crew_priority(data: dict, label: str) -> Optional[float]:
    """The block's place in the repair-crew queue (higher first), or None."""
    value = data.get("crew_priority")
    if _blank(value):
        return None
    try:
        x = float(value)
    except (TypeError, ValueError):
        raise AnalysisError(f"“{label}”: the repair-crew priority must be a number.") from None
    if isinstance(value, bool) or not np.isfinite(x):
        raise AnalysisError(f"“{label}”: the repair-crew priority must be a finite number.")
    return x


_TASK_WORDS = {"preventive": "maintenance", "inspection": "proof test"}
_REFUSALS = (
    (re.compile(r"^Component (.+?): its (preventive|inspection) is counted in operating time, which needs the "
                r"block's duty\b.*$", re.S),
     lambda m: (f"{m.group(1)}: its {_TASK_WORDS[m.group(2)]} is counted in running hours, which needs the share "
                "of the time the block runs: set Runs in the Maintenance plan, or count the task on the calendar.")),
    (re.compile(r"^Component (.+?): a (preventive|inspection) task at a shutdown is on the calendar\b.*$", re.S),
     lambda m: (f"{m.group(1)}: its {_TASK_WORDS[m.group(2)]} is done at a shutdown, which follows the "
                "shutdown's dates, so it can't be counted in running hours: count it on the calendar.")),
    (re.compile(r"^Component (.+?): a 'calendar' policy's thresholds are its own times\b.*$", re.S),
     lambda m: (f"{m.group(1)}: a calendar policy's thresholds are calendar times, so it can't be counted in "
                "running hours: count it on the calendar.")),
    (re.compile(r"^Component (.+?): the (preventive|inspection) basis must be\b.*$", re.S),
     lambda m: (f"{m.group(1)}: its {_TASK_WORDS[m.group(2)]} is counted on the calendar or in running hours "
                "(basis “calendar” or “operating”).")),
)


def plain_refusal(text: str) -> str:
    """RePyability's refusal of a task counted in running hours (no duty, at
    a shutdown, under a calendar policy, an unknown basis), in plain words
    with what to do; any other text as it is."""
    for pattern, words in _REFUSALS:
        m = pattern.match(text)
        if m:
            return words(m)
    return text


def basis_errors(graph: dict) -> list[str]:
    """Tasks in running hours on a diagram whose clock isn't a time (cycles,
    km, no unit): running hours can't be put on it."""
    from backend.units import normalize_unit

    if UNITS_PER_YEAR.get(normalize_unit(graph.get("unit")) or "") is not None:
        return []
    out = []
    for node in graph.get("nodes") or []:
        data = node.get("data") or {}
        if node.get("type") == "component" and (running_hours(data, "preventive")
                                                or running_hours(data, "inspection")):
            shown = str(graph.get("unit") or "").strip() or "not set"
            out.append(f"“{data.get('label') or node.get('id')}”: its task is counted in running hours, which "
                       f"needs the diagram in a time unit (hours, days, …); its unit is {shown}. Change the unit, "
                       "or count the task on the calendar.")
    return out


def has_extras(data: dict) -> bool:
    """Whether a block uses anything beyond a life and a repair model."""
    return any(data.get(key) not in (None, False, "", {}) for key in EXTRA_KEYS)


def repairable_component(data: dict, label: str, reliability, resolve_model=None):
    """The RePyability component of a repairable block: a plain
    ``NonRepairable`` (life + repair), exactly as before, unless the block has
    costs, instant repair or maintenance — then a component spec dict."""
    from backend.services.rbd_analysis import NonRepairable, _repair_distribution
    from backend.services.rbd_analysis.block_models import repairable_life

    from backend.services import rbd_repairable_blocks

    reliability = repairable_life(reliability, label)
    repair = "instant" if data.get("instant_repair") else _repair_distribution(data, label, resolve_model)
    process = rbd_repairable_blocks.block_has(data)
    if not has_extras(data) and not process:
        return NonRepairable(reliability, repair)
    spec: dict[str, Any] = {"reliability": reliability, "repairability": repair}
    spec.update(block_costs(data, label))
    if process:
        # Its replacement rule (#367): after N repairs is RePyability's replace_after; at an age is the
        # block's age replacement, checked and built as any other.
        rule_keys, rule_pm = rbd_repairable_blocks.spec_entries(data, label, resolve_model)
        spec.update(rule_keys)
        if rule_pm is not None:
            data = {**data, "preventive": rule_pm}
    preventive = preventive_spec(data, label, resolve_model)
    inspection = inspection_spec(data, label, resolve_model)
    if preventive and inspection:
        raise AnalysisError(
            f"“{label}”: a block has either scheduled preventive maintenance or proof tests "
            "for hidden failures, not both."
        )
    if preventive:
        spec["preventive"] = preventive
    if inspection:
        spec["inspection"] = inspection
    group = maintenance_group(data, label)
    if group is not None:
        if inspection:
            raise AnalysisError(
                f"“{label}”: a block with hidden failures can't be in a maintenance group — nobody "
                "knows it has failed when the group stops.")
        spec["group"] = group
    priority = crew_priority(data, label)
    if priority is not None:
        spec["priority"] = priority
    duty = duty_fraction(data, label)
    if duty is not None and duty < 1.0:
        spec["duty"] = duty
    # Imperfect repair and replacement at the N-th failure (#68).
    from backend.services import rbd_repair_quality

    spec.update(rbd_repair_quality.spec_entries(data, label))
    return spec


def diagram_costs(graph: dict) -> dict:
    """``{"downtime_rate", "horizon", "discount_rate"}`` of the diagram (any
    may be None); the discount rate is a percentage a year (#219)."""
    costs = graph.get("costs")
    if costs is None:
        return {"downtime_rate": None, "horizon": None, "discount_rate": None}
    if not isinstance(costs, dict):
        raise AnalysisError("The diagram's costs must be an object.")
    return {
        "downtime_rate": _number(costs.get("downtime_rate"), "system downtime cost per unit time", "Diagram"),
        "horizon": _number(costs.get("horizon"), "ownership horizon", "Diagram", positive=True),
        "discount_rate": annual_discount(costs.get("discount_rate")),
    }


# ---------------------------------------------------------------------------
# Discounting (#219, RePyability 0.12's ``discount_rate``)
# ---------------------------------------------------------------------------
#: The diagram's time units in a year: a year of 365 days (8760 hours, as in
#: RePyability's own example and the app's "87600 h = 10 years"), a month a
#: twelfth of it.
UNITS_PER_YEAR = {
    "second": 365 * 86400.0, "minute": 365 * 1440.0, "hour": 8760.0, "day": 365.0,
    "week": 365 / 7, "month": 12.0, "year": 1.0,
}
#: The highest discount rate taken, % a year.
MAX_DISCOUNT_RATE = 100.0


def annual_discount(value) -> Optional[float]:
    """A discount rate in % a year (0 to :data:`MAX_DISCOUNT_RATE`), None when
    blank."""
    rate = _number(value, "discount rate (% a year)", "Diagram")
    if rate is not None and rate > MAX_DISCOUNT_RATE:
        raise AnalysisError(f"“Diagram”: the discount rate is a percentage a year, at most "
                            f"{MAX_DISCOUNT_RATE:g}%.")
    return rate


def discount(graph: dict, annual=None) -> Optional[dict]:
    """The discount the total cost of ownership is taken at: ``annual`` (%
    a year) when given, else the diagram's ``costs.discount_rate``; None when
    there is none (or it is 0: undiscounted).

    RePyability's ``discount_rate`` is a continuous rate per unit time of the
    models, so ``annual`` % a year is ``log(1 + annual / 100)`` a year, over
    the diagram's time units in a year. Returns ``{"annual", "per_unit",
    "unit"}``. A diagram whose time unit isn't a calendar one (cycles, km, or
    none) can't be discounted, and the error says so."""
    from backend.units import normalize_unit

    rate = annual_discount(annual) if not _blank(annual) else diagram_costs(graph)["discount_rate"]
    if not rate:
        return None
    unit = normalize_unit(graph.get("unit"))
    per_year = UNITS_PER_YEAR.get(unit or "")
    if per_year is None:
        shown = str(graph.get("unit") or "").strip() or "not set"
        raise AnalysisError(
            "A discount rate is a percentage a year, so it needs the diagram in a calendar time unit "
            f"(hours, days, weeks, months or years); its unit is {shown}. Change the unit, or clear "
            "the discount rate.")
    return {"annual": rate, "per_unit": math.log1p(rate / 100.0) / per_year, "unit": unit}


def downtime_cost_rate(graph: dict) -> float:
    return diagram_costs(graph)["downtime_rate"] or 0.0


def validation_errors(graph: dict) -> list[str]:
    """User-facing problems with the costs and maintenance of a repairable
    diagram (the Validate step reports them before Calculate would)."""
    errors: list[str] = []
    try:
        diagram_costs(graph)
        discount(graph)
    except AnalysisError as exc:
        errors.append(client_message(exc).replace("“Diagram”: the ", "The "))
    errors.extend(basis_errors(graph))
    for node in graph.get("nodes") or []:
        if node.get("type") != "component":
            continue
        data = node.get("data") or {}
        if not has_extras(data):
            continue
        label = data.get("label") or node.get("id")
        try:
            block_costs(data, label)
            pm = preventive_spec(data, label)
            test = inspection_spec(data, label)
            if pm and test:
                raise AnalysisError(
                    f"“{label}”: a block has either scheduled preventive maintenance or proof "
                    "tests for hidden failures, not both."
                )
            if test and maintenance_group(data, label) is not None:
                raise AnalysisError(
                    f"“{label}”: a block with hidden failures can't be in a maintenance group — "
                    "nobody knows it has failed when the group stops.")
            crew_priority(data, label)
            duty_fraction(data, label)
            for key in ("preventive", "inspection"):
                if isinstance(data.get(key), dict):
                    task_basis(data[key], label)
            from backend.services import rbd_repair_quality

            errors.extend(rbd_repair_quality.errors(data, label))
        except AnalysisError as exc:
            errors.append(client_message(exc))
        except Exception:  # noqa: BLE001 - a duration model that won't build
            left_out("rbd_maintenance.validation_errors")
            errors.append(f"“{label}”: a maintenance or test duration model can't be built.")
    return errors


def maintained_blocks(graph: dict) -> list[dict]:
    """The component nodes with a preventive schedule or proof tests."""
    return [
        n for n in graph.get("nodes") or []
        if n.get("type") == "component"
        and ((n.get("data") or {}).get("preventive") or (n.get("data") or {}).get("inspection"))
    ]


def _has_outage(spec: Optional[dict]) -> bool:
    d = (spec or {}).get("duration")
    if _blank(d) or d == "instant":
        return False
    if isinstance(d, dict):
        return True
    try:
        return float(d) > 0
    except (TypeError, ValueError):
        return False


def horizon_floor(graph: dict) -> float:
    """The shortest default simulation window that covers the diagram's
    maintenance: :data:`HORIZON_INTERVALS` of its longest preventive or test
    interval (0 for a diagram without maintenance, so its window is as before)."""
    longest = 0.0
    for n in maintained_blocks(graph):
        data = n.get("data") or {}
        for key in ("preventive", "inspection"):
            task = with_task_basis(data).get(key) or {}
            # A running-hours interval is longer on the calendar: the window covers that.
            longest = max(longest, calendar_time(task.get("interval") or 0.0, data, key) or 0.0)
    return HORIZON_INTERVALS * longest if np.isfinite(longest) else 0.0


def estimated_unavailability(rbd, t_sim: float, overrides: dict) -> Optional[float]:
    """A quick simulated unavailability, to set the precision target when the
    exact long-run availability isn't known (limited repair crews for
    wear-out lives, say)."""
    from backend.services import rbd_analysis as ra

    try:
        res, _ = ra._simulate(rbd, t_sim, overrides, 5 * ra._AVAIL_PILOT_SIMS)
        window = float(res.system_uptime) / (res.n_simulations * t_sim)
    except Exception:  # noqa: BLE001
        left_out("rbd_maintenance.estimated_unavailability")
        return None
    return 1.0 - window if np.isfinite(window) else None


def downtime_split(graph: dict, rbd, overrides: dict, steady, res, t_sim: float,
                   state: Optional[dict] = None) -> Optional[dict]:
    """The system's downtime split into what failures cause (unplanned) and
    what the planned outages (maintenance and test durations) cause, for a
    diagram with preventive maintenance or proof tests; None otherwise.

    RePyability works the split out (``maintenance_effect``, through
    :func:`repy_compat.maintenance_split`): the system is down unplanned when
    it would still be down with every block in planned work counted as up,
    and planned for the rest. Exact in the long run where RePyability has an
    exact route; otherwise over the simulation window, where its shares are
    applied to the main run's unavailability so the parts add up to the
    figure the result shows.

    (Until December 2026 Reliafy worked the failures' part out itself, as the
    unavailability of a copy of the diagram whose planned work took no time.
    That copy's cycles are shorter, so it put too much of the downtime on
    failures: about 1% for short tasks and 8% or more for long ones.)
    """
    from backend.services import repy_compat
    from backend.units import normalize_unit

    blocks = maintained_blocks(graph)
    if not blocks:
        return None
    data = [(n.get("data") or {}) for n in blocks]
    planned = None
    if res is not None and getattr(res, "n_simulations", 0):
        planned = float(getattr(res, "system_planned_outages", 0) or 0) / res.n_simulations
    out: dict[str, Any] = {
        "planned_outages_per_window": planned,
        "preventive_blocks": sum(1 for d in data if d.get("preventive")),
        "tested_blocks": sum(1 for d in data if d.get("inspection")),
        "method": "repyability_maintenance_effect",
        # So the shares can be said in time a year too, where the diagram's unit is a time (ANA-RBD-31).
        "units_per_year": UNITS_PER_YEAR.get(normalize_unit(graph.get("unit")) or ""),
    }
    outages = any(_has_outage(d.get("preventive")) or _has_outage(d.get("inspection")) for d in data)
    pins = {k: overrides.get(k) for k in ("working_nodes", "broken_nodes") if overrides.get(k)}

    if steady is not None:
        total = 1.0 - steady
        if not outages:
            return {**out, "basis": "exact", "total": total, "failures": total, "maintenance": 0.0}
        try:
            with np.errstate(all="ignore"):
                split = repy_compat.maintenance_split(rbd, **pins)
            return {**out, "basis": "exact", "total": split["total"],
                    "failures": split["unplanned"], "maintenance": split["planned"]}
        except NotImplementedError:
            pass

    uptimes = np.asarray(getattr(res, "uptimes", None) if res is not None else [], dtype=float)
    if uptimes.size == 0:
        return None
    total = 1.0 - float(np.mean(uptimes)) / t_sim
    if not outages:
        return {**out, "basis": "simulation", "total": total, "failures": total, "maintenance": 0.0}
    kwargs: dict[str, Any] = {**pins, "mc_samples": SPLIT_SIMS, "seed": SPLIT_SEED}
    if state:
        kwargs["state"] = state
    with np.errstate(all="ignore"):
        split = repy_compat.maintenance_split(rbd, float(t_sim), **kwargs)
    share = split["planned"] / split["total"] if split["total"] > 0 else 0.0
    maintenance = max(total, 0.0) * share
    return {**out, "basis": "simulation", "split_method": split["method"],
            "total": total, "failures": max(total - maintenance, 0.0), "maintenance": maintenance,
            "split_simulations": split.get("mc_samples")}


# ---------------------------------------------------------------------------
# Planned vs unplanned, and what the plan buys (the Maintenance plan's results)
# ---------------------------------------------------------------------------
#: Cost categories that planned work causes, and those failures cause. A
#: group's set-up (charged at failures and at planned work alike) and a block's
#: own downtime are neither: they're reported as "not split".
PLANNED_COSTS = ("preventive", "inspection")
UNPLANNED_COSTS = ("repair", "replace")
UNSPLIT_COSTS = ("setup", "component_downtime")


def planned_unplanned(costs: Optional[dict], split: Optional[dict]) -> Optional[dict]:
    """The running cost (per unit time) and the system's downtime split into
    planned (maintenance and tests) and unplanned (failures), from what the
    result already has: the cost categories and the downtime split. Lost
    production is divided in the downtime split's proportions. None when
    there's neither.

    The downtime split is RePyability's (:func:`downtime_split`), so its
    basis is that split's."""
    if not split and not (costs or {}).get("by_category"):
        return None
    out: dict[str, Any] = {"method": "repyability_maintenance_effect"}
    if split:
        out["downtime"] = {"planned": split.get("maintenance"), "unplanned": split.get("failures"),
                           "total": split.get("total"), "basis": split.get("basis")}
    cats = (costs or {}).get("by_category") or None
    if cats:
        planned = math.fsum(float(cats.get(k) or 0.0) for k in PLANNED_COSTS)
        unplanned = math.fsum(float(cats.get(k) or 0.0) for k in UNPLANNED_COSTS)
        unsplit = math.fsum(float(cats.get(k) or 0.0) for k in UNSPLIT_COSTS)
        lost = float(cats.get("system_downtime") or 0.0)
        lost_planned = lost_unplanned = None
        total_down = (split or {}).get("total") or 0.0
        if lost and split and total_down > 0:
            lost_planned = lost * float(split.get("maintenance") or 0.0) / total_down
            lost_unplanned = lost - lost_planned
        elif lost and not split:
            lost_unplanned = lost  # nothing planned takes the system down
            lost_planned = 0.0
        out["cost"] = {
            "planned": planned + (lost_planned or 0.0),
            "unplanned": unplanned + (lost_unplanned or 0.0),
            "not_split": unsplit + (lost if lost and lost_planned is None else 0.0),
            "lost_production": {"planned": lost_planned, "unplanned": lost_unplanned} if lost else None,
            "basis": (costs or {}).get("cost_rate_basis"),
        }
    return out


def without_preventive(graph: dict) -> dict:
    """The diagram run to failure: every scheduled replacement taken off (proof
    tests stay, as they find failures rather than prevent them)."""
    out = copy.deepcopy(graph)
    for n in out.get("nodes") or []:
        data = n.get("data") or {}
        if isinstance(data.get("preventive"), dict):
            data.pop("preventive", None)
    return out


def plan_effect(graph: dict, rbd, resolve_model, labels: dict, overrides: dict) -> Optional[dict]:
    """What the scheduled replacements buy against running to failure, exact
    long-run values only: each replaced block's failures per unit time with and
    without its schedule, and the system's failures, unavailability and running
    cost with and without. None when no block has a scheduled replacement;
    ``{"available": False, "reason"}`` where RePyability has no exact long-run
    values for the diagram or its run-to-failure copy (limited crews with
    scheduled work, imperfect repair, ...)."""
    from backend.services import rbd_analysis as ra
    from backend.services import repy_compat

    replaced = [n.get("id") for n in graph.get("nodes") or []
                if n.get("type") == "component" and isinstance((n.get("data") or {}).get("preventive"), dict)]
    if not replaced:
        return None
    working = set(overrides.get("working_nodes") or ())
    broken = set(overrides.get("broken_nodes") or ())
    try:
        twin = ra._build_repairable_rbd(without_preventive(graph), resolve_model)[0]
        with np.errstate(all="ignore"):
            def figures(model):
                availability = repy_compat.long_run_node_availability(model, working, broken)
                per_block = {}
                for nid in replaced:
                    if nid in working or nid in broken or nid not in availability:
                        continue
                    per_block[nid] = float(repy_compat.node_actions(model, nid, availability[nid])[0])
                cost = float(model.expected_cost_rate(**overrides)) if model.has_costs else None
                return {
                    "blocks": per_block,
                    "system_failures": float(model.system_failure_frequency(**overrides)),
                    "unavailability": 1.0 - float(model.mean_availability(**overrides)),
                    "cost_rate": cost,
                }

            with_plan = figures(rbd)
            run_to_failure = figures(twin)
    except (NotImplementedError, ValueError) as exc:
        return {"available": False,
                "reason": "No exact long-run figures for this diagram with or without its scheduled "
                          "replacements, so what they buy isn't worked out" + (f" ({exc})" if str(exc) else "") + "."}
    except Exception:  # noqa: BLE001 - never lose the availability result
        left_out("rbd_maintenance.plan_effect")
        return {"available": False, "reason": "What the plan buys couldn't be worked out for this diagram."}

    def ok(v):
        return v is not None and np.isfinite(v)

    blocks = []
    for nid in replaced:
        a, b = with_plan["blocks"].get(nid), run_to_failure["blocks"].get(nid)
        if not (ok(a) and ok(b)):
            continue
        blocks.append({"id": str(nid), "label": labels.get(nid, str(nid)),
                       "failures_with_plan": a, "failures_run_to_failure": b, "failures_avoided": b - a})
    blocks.sort(key=lambda r: -r["failures_avoided"])
    pair = {k: (with_plan[k], run_to_failure[k]) for k in ("system_failures", "unavailability", "cost_rate")}
    from backend.units import normalize_unit

    return {
        "available": True,
        "basis": "exact",
        "blocks": blocks,
        "block_failures_avoided": math.fsum(r["failures_avoided"] for r in blocks),
        "system_failures": {"with_plan": pair["system_failures"][0], "run_to_failure": pair["system_failures"][1]},
        "unavailability": {"with_plan": pair["unavailability"][0], "run_to_failure": pair["unavailability"][1]},
        "cost_rate": ({"with_plan": pair["cost_rate"][0], "run_to_failure": pair["cost_rate"][1]}
                      if ok(pair["cost_rate"][0]) and ok(pair["cost_rate"][1]) else None),
        "units_per_year": UNITS_PER_YEAR.get(normalize_unit(graph.get("unit")) or ""),
    }
