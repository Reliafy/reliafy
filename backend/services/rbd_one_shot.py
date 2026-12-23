"""One-shot (per-demand) blocks: a device that works or fails each time it is called on.

An igniter, a squib, a relay, a changeover switch: its reliability is a chance per demand, not a
life in time. A block's model holds it as::

    {"kind": "per_demand",
     "source": "params" | "saved" | "library",
     "reliability": 0.9995,                 # the chance it works on one demand
     "demands": 40,                         # demands over the mission (default 1)
     # or, demanded at a steady rate through time instead of a count:
     "demand_rate": 40, "demand_rate_unit": "Days",
     # or, called on once per landing (start, cycle) a mission's phase counts:
     "demands_per": "Landings",
     # a saved per-demand fit keeps its one-sided bound (from its test counts):
     "modelId": "...", "name": "...",
     "bound": {"reliability_lower": 0.98675, "confidence": 0.9, "demands": 400, "failures": 2}}

What it is to RePyability (which takes it as it is: "RePyability computes; Reliafy records"):

* demanded ``N`` times (a count): the chance it works every time, ``r^N``, as a fixed probability
  of failing, ``1 - r^N`` (SurPyval's ``FixedEventProbability``), however long the mission;
* demanded at ``d`` per unit of time: ``r^(d·t)``, which is an exponential life of rate
  ``-d·ln r`` per unit of time (exact at every whole number of demands);
* in a phased mission whose phases say how many demands each makes (``demands`` on a phase,
  :mod:`.rbd_mission_clock`): an exponential of rate ``-ln r`` per demand, on its demands;
* called on once per a measure the phases count (``demands_per``: "Landings"): each phase's count
  of it is the phase's demands, where the phase doesn't set them itself. Outside a mission that
  counts it, once (its default count).

A one-shot block has no place in an availability (repairable) diagram: a demand that fails there
is a standby group's start chance. It is refused in plain words rather than turned into a rate.
"""

from __future__ import annotations

import math
from typing import Optional

from backend import levels
from backend.units import canonical_unit, normalize_unit, singular_unit, unit_factor, unit_in_text

KIND = "per_demand"
#: The most demands a block may make over a mission (a count, or in one phase).
MAX_DEMANDS = 10_000_000

REPAIRABLE_MESSAGE = ("{label} is a one-shot block (a chance per demand). An availability diagram repairs "
                      "blocks over time, so it has no place for one: give a standby spare its chance of starting "
                      "on the standby group instead, or analyse the mission on a non-repairable diagram.")
BOUND_NOTE = ("90% one-sided lower bound: each one-shot block from a saved per-demand fit at its own 90% upper "
              "chance of failing (from its test counts); every other block at its point values.")
BOUND_NOTE_SEVERAL = (" With more than one fitted one-shot model, each at its own bound together, the system's "
                      "bound is on the safe side (lower than an exact joint 90%).")


class OneShotError(ValueError):
    """A one-shot block's settings can't be read (plain words, for the user)."""


def is_one_shot(model) -> bool:
    """Whether a block's model is a chance per demand (a one-shot block)."""
    return isinstance(model, dict) and (model.get("kind") == KIND or (
        model.get("distribution_id") == "binomial" and model.get("kind") in (None, "", "distribution", KIND)))


def _number(value, what: str, where: str) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        out = float("nan")
    if isinstance(value, bool) or not math.isfinite(out):
        raise OneShotError(f"{where}: {what} must be a number.")
    return out


def reliability(model: dict, where: str = "The block", bounded: bool = False) -> float:
    """The chance it works on one demand (``bounded``: its 90% one-sided lower bound where it has
    one, else its point value)."""
    if bounded:
        low = (model.get("bound") or {}).get("reliability_lower")
        if low is not None:
            return _check_r(_number(low, "its lower bound", where), where)
    if model.get("reliability") not in (None, ""):
        return _check_r(_number(model.get("reliability"), "the chance it works per demand", where), where)
    # A per-demand fit or library record's own shape: p, the chance of failing on a demand.
    p = model.get("p", model.get("failure_probability"))
    if p in (None, ""):
        p = next((x.get("value") for x in model.get("params") or [] if isinstance(x, dict) and x.get("name") == "p"),
                 None)
    if p in (None, ""):
        raise OneShotError(f"{where}: give its chance of working on a demand (0.9995 for 99.95%).")
    return _check_r(1.0 - _number(p, "the chance it fails per demand", where), where)


def _check_r(r: float, where: str) -> float:
    if not 0.0 < r <= 1.0:
        raise OneShotError(f"{where}: the chance it works per demand must be above 0 and at most 1 "
                           "(0.9995 for 99.95%).")
    return r


_TIME = ("second", "minute", "hour", "day", "week", "month", "year")


def per_word(unit) -> str:
    """"landing" for "Landings": the measure a one-shot block is called on once per, in words."""
    return singular_unit(str(unit_in_text(canonical_unit(unit))).lower())


def demands_per(model) -> Optional[str]:
    """The measure a one-shot block is called on once per (``"Landings"``), or None."""
    per = model.get("demands_per") if isinstance(model, dict) else None
    return str(per).strip() or None if per not in (None, "") else None


def demand_count(model: dict, where: str = "The block") -> Optional[float]:
    """Its demands over the mission (a whole number, default 1), or None when it is demanded at a
    rate through time instead."""
    if model.get("demand_rate") not in (None, ""):
        return None
    raw = model.get("demands")
    if raw in (None, ""):
        return 1.0
    n = _number(raw, "the number of demands", where)
    if n < 0 or n != int(n) or n > MAX_DEMANDS:
        raise OneShotError(f"{where}: the number of demands must be a whole number from 0 to {MAX_DEMANDS:,}.")
    return n


def demand_rate(model: dict, diagram_unit, where: str = "The block") -> Optional[float]:
    """Its demands per unit of the diagram's time (40 a day is 40/24 an hour on a diagram in
    hours), or None when it has a count instead."""
    raw = model.get("demand_rate")
    if raw in (None, ""):
        return None
    d = _number(raw, "the demands per unit of time", where)
    if d < 0:
        raise OneShotError(f"{where}: the demands per unit of time can't be negative.")
    per = model.get("demand_rate_unit") or diagram_unit
    if normalize_unit(per) == normalize_unit(diagram_unit) or normalize_unit(per) is None:
        return d
    c = unit_factor(per, diagram_unit)  # diagram units in one of ``per``
    if c is None:
        if normalize_unit(diagram_unit) is None:
            raise OneShotError(f"{where}: it is demanded per {singular_unit(unit_in_text(canonical_unit(per)))}; "
                               "set the diagram's time unit so that can be put on its clock.")
        raise OneShotError(f"{where}: it is demanded per {unit_in_text(canonical_unit(per))}, which doesn't convert "
                           f"to the diagram's {unit_in_text(canonical_unit(diagram_unit))}.")
    return d / c


def build(model: dict, where: str, diagram_unit=None, bounded: bool = False):
    """The block's life for RePyability: a fixed probability of failing over the mission (a count),
    or an exponential in time (a rate). Raises :class:`OneShotError`."""
    import surpyval

    from repyability.rbd.helper_classes import PerfectReliability

    r = reliability(model, where, bounded)
    rate = demand_rate(model, diagram_unit, where)
    if rate is not None:
        lam = -rate * math.log(r)
        return PerfectReliability if lam <= 0 else surpyval.Exponential.from_params([lam])
    n = demand_count(model, where)
    q = 1.0 - r ** n
    return PerfectReliability if q <= 0 else surpyval.FixedEventProbability.from_params([q])


def per_demand_life(model: dict, where: str, bounded: bool = False):
    """Its life on its own clock, the demands: an exponential of rate ``-ln r`` per demand, so that
    ``n`` demands are survived with ``r^n`` (a phased mission's demands, :mod:`.rbd_mission_clock`)."""
    import surpyval

    from repyability.rbd.helper_classes import PerfectReliability

    r = reliability(model, where, bounded)
    lam = -math.log(r)
    return PerfectReliability if lam <= 0 else surpyval.Exponential.from_params([lam])


def normalise(model: dict, where: str) -> dict:
    """A one-shot model as given (API, MCP, the builder) in its stored shape. Raises
    :class:`OneShotError`."""
    out: dict = {"kind": KIND, "source": model.get("source") if model.get("source") in ("params", "saved", "library")
                 else "params", "reliability": reliability(model, where)}
    per = demands_per(model)
    if per is not None and model.get("demand_rate") not in (None, ""):
        raise OneShotError(f"{where}: it is called on either once per {per_word(per)} or at a rate through time, "
                           "not both.")
    if per is not None:
        if normalize_unit(per) in _TIME:
            raise OneShotError(f"{where}: once per {per_word(per)} is a rate through time: give it as demands per "
                               "unit of time instead.")
        out["demands_per"] = canonical_unit(per)[:40]
    elif model.get("demand_rate") not in (None, ""):
        d = _number(model.get("demand_rate"), "the demands per unit of time", where)
        if d < 0:
            raise OneShotError(f"{where}: the demands per unit of time can't be negative.")
        out["demand_rate"] = d
        if model.get("demand_rate_unit"):
            out["demand_rate_unit"] = canonical_unit(model.get("demand_rate_unit"))
    else:
        n = demand_count(model, where)
        if n != 1.0:
            out["demands"] = int(n)
    for key in ("modelId", "name", "record_id"):
        if model.get(key):
            out[key] = str(model[key])[:120]
    bound = model.get("bound")
    if isinstance(bound, dict) and bound.get("reliability_lower") not in (None, ""):
        low = _check_r(_number(bound.get("reliability_lower"), "its lower bound", where), where)
        conf = bound.get("confidence") or levels.LEVEL
        out["bound"] = {"reliability_lower": min(low, out["reliability"]), "confidence": float(conf),
                        **{k: int(bound[k]) for k in ("demands", "failures") if bound.get(k) is not None}}
    return out


def from_saved(saved) -> dict:
    """The block model for a saved per-demand fit (a Model document of kind ``per_demand``): its
    point value and its one-sided lower bound (the fit's own, exact from the test counts)."""
    r = (saved.results or {}).get("per_demand") or {}
    out = {"kind": KIND, "source": "saved", "modelId": saved.id, "name": saved.name,
           "reliability": float(r.get("reliability", 1.0 - float(r.get("p") or 0.0)))}
    if r.get("reliability_lower") is not None:
        out["bound"] = {"reliability_lower": float(r["reliability_lower"]),
                        "confidence": float(r.get("confidence") or levels.LEVEL),
                        **{k: int(r[k]) for k in ("demands", "failures") if r.get(k) is not None}}
    return out


def refreshed(model: dict, saved) -> dict:
    """``model`` (a block linked to a saved per-demand fit) on the fit as it is now, keeping its
    demands."""
    fresh = from_saved(saved)
    keep = {k: model[k] for k in ("demands", "demand_rate", "demand_rate_unit", "demands_per") if k in model}
    return {**fresh, **keep}


def words(model: dict, diagram_unit=None) -> str:
    """"works 99.95% of demands, 40 per day" — what the block is, for notes and the fault tree."""
    try:
        r = reliability(model)
    except OneShotError:
        return "a chance per demand"
    text = f"works {_pct(r)} of demands"
    if demands_per(model):
        return f"{text}, once per {per_word(demands_per(model))}"
    if model.get("demand_rate") not in (None, ""):
        per = model.get("demand_rate_unit") or diagram_unit
        unit = singular_unit(unit_in_text(canonical_unit(per))) if per else "unit of time"
        return f"{text}, {float(model['demand_rate']):g} per {unit}"
    try:
        n = demand_count(model)
    except OneShotError:
        n = 1.0
    return text + ("" if n == 1 else f", {int(n):,} demands")


def _pct(r: float) -> str:
    text = f"{r * 100:.6f}".rstrip("0").rstrip(".")
    return f"{text}%"


def blocks(graph: dict) -> list[dict]:
    """The diagram's one-shot blocks: ``[{id, label, model}]`` (component and n-identical blocks)."""
    out = []
    for n in graph.get("nodes") or []:
        data = n.get("data") or {}
        if n.get("type") in ("component", "series", "parallel") and is_one_shot(data.get("model")):
            out.append({"id": n.get("id"), "label": data.get("label") or n.get("id"), "model": data["model"]})
    return out


def same_at_any_time(graph: dict, missing: set = frozenset()) -> bool:
    """Every block works or doesn't, however long the mission: one-shot over a number of demands. No
    running time changes such a diagram's figures. ``missing``: blocks with no model yet, passed over."""
    counted = {b["id"] for b in blocks(graph) if demand_count(b["model"]) is not None}
    drawn = {n.get("id") for n in graph.get("nodes") or []
             if n.get("type") not in ("input", "output", "knode") and not (n.get("data") or {}).get("repeat_of")}
    return bool(drawn) and drawn <= counted | set(missing)


def refuse_in_repairable(graph: dict) -> None:
    """A one-shot block in an availability diagram: refused, in plain words (AnalysisError)."""
    from backend.services.rbd_analysis import AnalysisError

    found = blocks(graph)
    if found:
        raise AnalysisError(REPAIRABLE_MESSAGE.format(label=found[0]["label"]))


def bounded_graph(graph: dict) -> Optional[tuple[dict, list[str], float]]:
    """``(graph with each fitted one-shot block at its lower bound, their labels, the level)``, or
    None when no one-shot block carries a bound."""
    labels, level, nodes = [], None, []
    for n in graph.get("nodes") or []:
        data = n.get("data") or {}
        model = data.get("model")
        if n.get("type") in ("component", "series", "parallel") and is_one_shot(model) \
                and (model.get("bound") or {}).get("reliability_lower") is not None:
            labels.append(data.get("label") or n.get("id"))
            level = float(model["bound"].get("confidence") or levels.LEVEL)
            low = {**model, "reliability": float(model["bound"]["reliability_lower"])}
            nodes.append({**n, "data": {**data, "model": low}})
        else:
            nodes.append(n)
    if not labels:
        return None
    return {**graph, "nodes": nodes}, labels, level


def bound_note(graph: dict) -> str:
    """What the one-shot bound is (one fitted model, or several at once)."""
    ids = {(n.get("data") or {}).get("model", {}).get("modelId") or id(n) for n in graph.get("nodes") or []
           if is_one_shot((n.get("data") or {}).get("model"))
           and ((n.get("data") or {}).get("model", {}).get("bound") or {}).get("reliability_lower") is not None}
    return BOUND_NOTE + (BOUND_NOTE_SEVERAL if len(ids) > 1 else "")
