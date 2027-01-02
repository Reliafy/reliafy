"""Working a mission out: one diagram for the whole mission from its phases' values, blocks
starting at their ages, and the analysis itself.
"""

from __future__ import annotations

from typing import Any, Callable, Optional

from backend import log_facts
from backend.services import covariate_binding as cb
from backend.services import model_units, rbd_phases, rbd_tvc
from backend.services.rbd_analysis import AnalysisError
from backend.services.rbd.missions.shape import duration
from backend.services.rbd.missions.simple import is_simple, simple_block, simple_bound, start_state
from backend.services.rbd.missions.wiring import (series_warning, standby_note, standby_starts,
                                                  tree_wiring_note)
from backend.services.rbd.missions.covariates import (_inputs_cache, _same, gather, phase_graph,
                                                      phase_rows, regression_values)
from backend.services.rbd.missions.schedules import (PAST_KEY, flat_steps, past_bound, past_note,
                                                     split_past, with_past)


# ---- one diagram for the whole mission -------------------------------------------------------

def _steps(starts: list[float], values: list) -> list[tuple[float, Any]]:
    """(time, value) from each phase's start, a phase of no length giving way to the next and a
    value the same as the one before it folded in."""
    out: list = []
    for t, v in zip(starts, values):
        if out and out[-1][0] == t:
            out[-1] = (t, v)
        elif not out or not _same(out[-1][1], v):
            out.append((t, v))
    return out


def combine(bound: list[dict], covs: list[Optional[dict]], starts: list[float]) -> tuple[dict, dict, frozenset]:
    """One diagram for the whole mission from each phase's bound diagram: a block whose model is
    the same in every phase as it is; one whose covariates change by phase as its model along the
    mission's clock. ``(graph, covariates, the blocks that change)``. Raises AnalysisError for a
    block whose kind can't change by phase."""
    first = bound[0]
    by_phase = [{n.get("id"): n for n in g.get("nodes") or []} for g in bound]
    merged_covs = dict(covs[0] or {})
    varying = set()
    nodes = []
    for n in first.get("nodes") or []:
        nid = n.get("id")
        datas = [(p.get(nid) or n).get("data") or {} for p in by_phase]
        models = [d.get("model") for d in datas]
        values = [(c or {}).get(nid) for c in covs]
        if all(_same(m, models[0]) for m in models) and all(_same(v, values[0]) for v in values):
            nodes.append(n)
            continue
        varying.add(nid)
        label = datas[0].get("label") or nid
        m0 = models[0] or {}
        data = dict(datas[0])
        if m0.get("kind") == "alt_stress":
            steps = _steps(starts, [m.get("stress") for m in models])
            data["model"] = {**m0, "steps": [{"t": t, "stress": s} for t, s in steps]}
        elif m0.get("kind") == "regression":
            rows = [dict(v or {}) for v in values]
            schedules = {}
            for key in rows[0]:
                track = _steps(starts, [r.get(key) for r in rows])
                if len(track) > 1:
                    schedules[key] = {"table": [{"t": t, "value": v} for t, v in track]}
            data["covariate_schedules"] = schedules
            data[rbd_tvc.MISSION_STEPS] = True  # one row a step: may be longer than a typed table
            merged_covs[nid] = rows[0]
        elif m0.get("distribution_id") == "exponential":
            rates = [float(((m or {}).get("params") or [{}])[0].get("value") or 0.0) for m in models]
            steps = _steps(starts, rates)
            data["model"] = {"kind": "phase_rates", "name": "Exponential", "steps": [{"t": t, "rate": r} for t, r in steps]}
        else:
            raise AnalysisError(f"{label}: its covariates can't change from phase to phase in this kind of block.")
        nodes.append({**n, "data": data})
    return {**first, "nodes": nodes}, merged_covs, frozenset(varying)


#: Said on a mission flown from today's ages when a block whose covariates change by phase has an age.
AGED_VARYING_NOTE = ("A block whose covariates change by phase starts the mission at its age, its past taken at the "
                     "first phase's values; the phases' values then apply from the mission's start.")


def _shift(rows: list, age: float) -> list:
    return [r if float(r.get("t") or 0.0) <= 0 else {**r, "t": float(r["t"]) + age} for r in rows]


def from_ages(graph: dict, varying: frozenset, current_state: Optional[dict],
              skip: frozenset = frozenset()) -> tuple[dict, bool]:
    """``graph`` (from :func:`combine`) with each aged block's phase schedule moved on by its age:
    the block's model is conditioned on its age (``rbd_phases.with_state``, R(age + t) / R(age)), so
    its schedule must change at age + the phase's start, not at the phase's start, and its past is
    the first phase's values. ``skip``: blocks given a stress so far (:func:`with_past` lays their
    schedule out). ``(graph, any block moved)``."""
    ages = {}
    for nid, v in (current_state or {}).items():
        try:
            age = float((v or {}).get("age") or 0.0)
        except (TypeError, ValueError, AttributeError):
            continue
        if nid in varying and nid not in skip and age > 0 and not (v or {}).get("failed"):
            ages[nid] = age
    if not ages:
        return graph, False
    nodes = []
    for n in graph.get("nodes") or []:
        age = ages.get(n.get("id"))
        if age is None:
            nodes.append(n)
            continue
        data = dict(n.get("data") or {})
        model = data.get("model") or {}
        if model.get("kind") in ("alt_stress", "phase_rates") and model.get("steps"):
            data["model"] = {**model, "steps": _shift(model["steps"], age)}
        if data.get("covariate_schedules"):
            data["covariate_schedules"] = {
                k: {**v, "table": _shift(v["table"], age)} if isinstance(v, dict) and v.get("table") else v
                for k, v in data["covariate_schedules"].items()}
        nodes.append({**n, "data": data})
    return {**graph, "nodes": nodes}, True


def needs_message(needs: list[dict]) -> str:
    """'Set the covariates these blocks need first: Take-off: Pump A needs Temperature (…).'"""
    parts = [f"{n['phase']}: {'; '.join(n['lines'])}" for n in needs]
    return "Set the covariates these blocks need first: " + " · ".join(parts) + "."


@log_facts.logged("calculation", log_facts.mission_facts)
def analyze(db, owner_id, graph: dict, phases, covariates: Optional[dict] = None,
            inputs_for: Optional[Callable[[dict], list]] = None, weakest: bool = True,
            current_state: Optional[dict] = None, age_now: Optional[dict] = None) -> dict:
    """A mission over ``graph`` (:func:`_analyze`). A mission flown on a plain life model starts at
    its stored starting age (``age_now``: the fitted item's age now, for a mission started "now"),
    unless ``current_state`` is given, and adds its 90% one-sided lower bound (``lower_bound``) and
    ``start`` (what age it flew from)."""
    start = None
    if is_simple(graph):
        if current_state is None:
            current_state, start = start_state(graph, age_now)
        else:
            node = simple_block(graph)
            age = float(((current_state or {}).get(node["id"]) or {}).get("age") or 0.0)
            start = {"basis": "given", "age": age}
    out = _analyze(db, owner_id, graph, phases, covariates, inputs_for, weakest, current_state)
    if start is None:
        return out
    out["start"] = start
    # One block, no covariates: the RBD notes about blocks, stresses and "As of now" say nothing here.
    out["notes"] = [start["note"]] if start.get("note") else []
    if out.get("reliability") is not None and out.get("method") == "exact" \
            and not ((current_state or {}).get(simple_block(graph)["id"]) or {}).get("failed"):
        out.pop("interval", None)
        out.update(simple_bound(db, owner_id, graph, float(out.get("duration") or 0.0), float(start["age"])))
    return out


def bind(db, owner_id, graph: dict, phases, covariates: Optional[dict] = None,
         inputs_for: Optional[Callable[[dict], list]] = None) -> dict:
    """A mission's phases with their covariates bound to the blocks: {phases (clean), starts (each
    phase's start on the mission's clock), gap (how many phases, from the first, have every value
    they need), needs (what the rest wait for), bound / covs / step_starts (each step's bound
    diagram, its covariates and its start, for :func:`combine`)}. The one binding the chance of
    completing and the mission's other answers (mission_answers.py) both use. Raises AnalysisError."""
    try:
        clean = rbd_phases.parse_phases(phases or [])
    except rbd_phases.PhaseError as exc:
        raise AnalysisError(f"The mission's phases can't be read: {exc}") from None
    if not clean:
        raise AnalysisError("The mission has no phases yet. Add its phases, each with a name and a duration.")
    graph = rbd_phases.mission_graph(graph)  # a repairable diagram's next mission: no repairs during it
    inputs_for = _inputs_cache(inputs_for or (lambda b: cb.inputs_of(b, db, owner_id)))
    rows = gather(graph, inputs_for)["rows"]
    starts, t = [], 0.0
    for p in clean:
        starts.append(t)
        t += float(p["duration"])
    # Each phase as its steps (#372): a covariate given a schedule over the phase splits it into steps
    # of one value each, bound one by one; their changes are then on the mission's clock (combine).
    bound, covs, step_starts, needs = [], [], [], []
    gap = 0
    for p, start in zip(clean, starts):
        got, lines = [], None
        for offset, flat in flat_steps(p):
            g, c, lines = cb.bind_graph(phase_graph(graph, flat, rows), inputs_for, covariates)
            reg = regression_values(phase_rows(rows, flat))
            if reg:
                c = dict(c or {})
                for nid, vals in reg.items():
                    c[nid] = {**(c.get(nid) or {}), **vals}
            if lines:
                break
            got.append((g, c, start + offset))
        if lines:
            needs.append({"phase": p["name"], "lines": lines})
        if needs:
            continue
        gap += 1
        for g, c, at in got:
            bound.append(g)
            covs.append(c)
            step_starts.append(at)
    return {"phases": clean, "starts": starts, "gap": gap, "needs": needs, "bound": bound, "covs": covs,
            "step_starts": step_starts}


def _analyze(db, owner_id, graph: dict, phases, covariates: Optional[dict] = None,
             inputs_for: Optional[Callable[[dict], list]] = None, weakest: bool = True,
             current_state: Optional[dict] = None) -> dict:
    """A mission over ``graph``: rbd_phases.analyze_phases's result (the chance of completing it,
    each phase's failure probability, reliability at its end and weakest block), its phases' values
    reaching the blocks. A phase still missing a value: the mission is worked out up to it,
    ``reliability`` is None and ``through`` says how far it got ({phase, reliability}), each waiting
    phase is a row with ``waiting`` true, and ``needs`` says which blocks need what in each phase."""
    from backend.services import rbds as rbds_service

    current_state, past = split_past(current_state)
    inputs_for = _inputs_cache(inputs_for or (lambda b: cb.inputs_of(b, db, owner_id)))
    got = bind(db, owner_id, graph, phases, covariates, inputs_for)
    clean, starts, gap, needs = got["phases"], got["starts"], got["gap"], got["needs"]
    bound, covs, step_starts = got["bound"], got["covs"], got["step_starts"]
    if gap == 0:
        return {"unit": (graph.get("unit") or "").strip(), "method": None, "reliability": None,
                "unreliability": None, "duration": duration(clean), "riskiest": None, "through": None,
                "phases": [_waiting(p, s) for p, s in zip(clean, starts)], "needs": needs, "notes": []}
    merged, merged_covs, varying = combine(bound, covs, step_starts)
    both = sorted({b for p in clean[:gap] for b in p.get("standby", [])} & varying)
    if both:
        labels = {n.get("id"): (n.get("data") or {}).get("label") or n.get("id") for n in graph.get("nodes") or []}
        raise AnalysisError(f"{', '.join(labels.get(b, b) for b in both)}: its covariates change from phase to phase, "
                            "so it can't also stand by in a phase. Set it Working or Not needed there, or give it the "
                            "same values in every phase.")
    own = sorted({b for p in clean[:gap] for b in (p.get("models") or {})} & varying)
    if own:
        labels = {n.get("id"): (n.get("data") or {}).get("label") or n.get("id") for n in graph.get("nodes") or []}
        raise AnalysisError(f"{', '.join(labels.get(b, b) for b in own)}: its covariates change from phase to phase, "
                            "so it can't also take a life model of a phase's own. Give it one or the other.")
    resolve_subsystem, resolve_model = rbds_service.resolvers(db, owner_id)
    applied, left = [], []
    combined, combined_covs = merged, dict(merged_covs or {})
    if past:
        labels = {n.get("id"): (n.get("data") or {}).get("label") or n.get("id") for n in graph.get("nodes") or []}
        rows = gather(rbd_phases.mission_graph(graph), inputs_for)["rows"]
        bound_past = past_bound(rbd_phases.mission_graph(graph), clean[0], rows, inputs_for, covariates, past, labels)
        merged, merged_covs, applied, left = with_past(merged, merged_covs, current_state, bound_past, labels)
    merged, aged = from_ages(merged, varying, current_state, skip=frozenset(a["block"] for a in applied))
    # The aged blocks as the phases bound them, for "if renewed": a block renewed flies from new (#1126).
    moved = {a["block"] for a in applied} | (set(varying) if aged else set())
    unaged = {"nodes": {n.get("id"): n for n in combined.get("nodes") or [] if n.get("id") in moved},
              "covs": {k: v for k, v in combined_covs.items() if k in moved}} if moved else None
    out = rbd_phases.analyze_phases(merged, resolve_subsystem, resolve_model, merged_covs or None,
                                    phases=clean[:gap], varying=varying, weakest=weakest,
                                    current_state=current_state, unaged=unaged)
    if aged:
        out["notes"] = [*(out.get("notes") or []), AGED_VARYING_NOTE]
    if applied or left:
        out["notes"] = [*(out.get("notes") or []), *past_note(applied, left, (graph.get("unit") or "").strip())]
    if applied:
        out[PAST_KEY] = applied
    out["duration"] = duration(clean)
    if gap < len(clean):
        last = out["phases"][-1]
        out["through"] = {"phase": last["name"], "reliability": last["reliability_at_end"]}
        out["reliability"] = out["unreliability"] = out["riskiest"] = None
        out["without_placeholders"] = None
        out.pop("interval", None)
        out.pop("bound_note", None)
        out.pop("shares", None)  # the whole mission's: not worked out yet
        out["phases"] += [_waiting(p, s) for p, s in zip(clean[gap:], starts[gap:])]
        out["needs"] = needs
    else:
        out["through"] = None
    # The chance each standby block starts, as counted: said on the result, never a silent 100%.
    starts_used = standby_starts(graph, clean[:gap])
    if starts_used:
        out["standby_starts"] = starts_used
        out["notes"] = [*(out.get("notes") or []), standby_note(starts_used)]
    warn = series_warning(graph)
    if warn:
        out["series_warning"] = warn
        out["notes"] = [warn, *(out.get("notes") or [])]
    wired = tree_wiring_note(graph)
    if wired:
        out["notes"] = [wired, *(out.get("notes") or [])]
    return out


def _waiting(phase: dict, start: float) -> dict:
    return {"name": phase["name"], "duration": phase["duration"], "start": start,
            "end": start + float(phase["duration"]), "waiting": True}


def counted_measures(graph: dict, mission: Optional[dict] = None) -> list[str]:
    """The measures besides time (landings, starts) a phase of this mission can count, as written:
    each block's model in a unit of another kind from the diagram's, a two-clock block's second clock
    (its starts), then any measure the mission's phases already count. The Explorer's phase editor
    shows a box for each, as the builder's does. (A one-shot block's demands are counted per block:
    :func:`one_shot_blocks`.)"""
    from backend.services import rbd_mission_clock
    from backend.services.rbd_analysis import _operating_base
    from backend.units import normalize_unit

    diagram = (graph or {}).get("unit")
    seen: dict[str, str] = {}
    for node in (graph or {}).get("nodes") or []:
        if not isinstance(node, dict) or node.get("type") not in ("component", "series", "parallel"):
            continue
        model = (node.get("data") or {}).get("model")
        if node.get("type") == "component" and isinstance(model, dict) and model.get("kind") == "per_demand" \
                and model.get("demands_per"):
            # A one-shot block called on once per landing: each phase counts its landings.
            per = str(model["demands_per"]).strip()
            if per and normalize_unit(per) != normalize_unit(diagram):
                seen.setdefault(normalize_unit(per) or per.lower(), per[:1].upper() + per[1:])
            continue
        if node.get("type") == "component" and isinstance(model, dict) and model.get("kind") == "two_clock":
            # A life on two clocks (hours and starts): each phase counts its second clock.
            second = str(((model.get("clocks") or {}).get("second_word")) or "starts").strip()
            if second and normalize_unit(second) != normalize_unit(diagram):
                seen.setdefault(normalize_unit(second) or second.lower(), second[:1].upper() + second[1:])
            continue
        if not model_units.convertible_kind(model) or model.get("kind") in ("per_demand", "two_clock"):
            continue
        unit = str(model.get("unit") or "").strip()
        if not model_units.other_kind(unit, diagram) or _operating_base(unit) == normalize_unit(diagram):
            continue
        seen.setdefault(normalize_unit(unit), unit)
    for key, unit in rbd_mission_clock.counted_units((mission or {}).get("phases") or []).items():
        seen.setdefault(key, unit)
    return list(seen.values())


def one_shot_blocks(graph: dict) -> list[dict]:
    """The blocks a phase can count demands for: one-shot blocks (a chance per demand) called on a
    number of times, not at a rate. [{id, label}], in the diagram's order."""
    from backend.services import rbd_one_shot

    out = []
    for node in (graph or {}).get("nodes") or []:
        if not isinstance(node, dict) or node.get("type") != "component":
            continue
        data = node.get("data") or {}
        model = data.get("model")
        if rbd_one_shot.is_one_shot(model) and model.get("demand_rate") in (None, "") and not data.get("repeat_of"):
            out.append({"id": node.get("id"), "label": data.get("label") or node.get("id")})
    return out
