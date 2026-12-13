"""A diagram built as RePyability's repairable RBD, the limits of its simulation, and what is
said about its common-cause groups and covariate schedules.
"""

from __future__ import annotations

import re
import weakref
from typing import Any, Optional

import numpy as np

from backend.services import model_units, rbd_one_shot, rbd_repairable_expand, rbd_repeats
from repyability.rbd.helper_classes import PerfectReliability
from repyability.rbd.repairable_rbd import RepairableRBD
from repyability.non_repairable import NonRepairable
from backend.warn_capture import ignore_warnings

from backend.services.rbd_analysis.common import AnalysisError, _f
from backend.services.rbd_analysis.limits import (  # noqa: F401  (the old path of these names)
    _AVAIL_BATCH, _AVAIL_MIN_SIMS, _AVAIL_REL_TOLERANCE, _AVAIL_SIMS, _AVAIL_TIME_BUDGET, _clock,
)
from backend.services.rbd_analysis.reasons import _with_labels, plain_reason
from backend.services.rbd_analysis.block_models import (
    JOINT_REPAIRABLE, _build_distribution, _unit_models, is_joint, require_models,
)
from backend.services.rbd_analysis.graph_checks import (
    _check_limits, _io_errors, _koon_checks, _repyability_message, require_blocks, wiring_errors,
)
from backend.services.rbd_analysis.ccf import _ccf_groups, ccf_basis
from backend.services.rbd_analysis.unit_checks import refuse_unconverted
from backend.services.rbd_analysis.current_state import _node_states
from backend.optional import left_out


# ---------------------------------------------------------------------------
# Repairable systems — availability analysis
# ---------------------------------------------------------------------------
# A repairable RBD is a distinct modelling choice: every component carries a
# failure distribution AND a repair-time (MTTR) distribution, and the system is
# characterised by its *availability* (long-run uptime), not a one-shot
# reliability curve. Built on RePyability's RepairableRBD.

# The availability simulation runs to a precision target (#104): replications
# are added in batches of _AVAIL_BATCH, in antithetic pairs, until the
# confidence interval of the window's mean availability is within the
# tolerance (see _availability_tolerance) — or the wall-clock budget runs out.
# A pilot batch measures the cost per replication to turn the budget into a
# replication limit (never below the minimum); if even the minimum wouldn't
# fit, the default horizon is shortened. The exact long-run figures don't
# depend on the simulation at all.
# The limits tests replace (_AVAIL_SIMS, _AVAIL_BATCH, _AVAIL_TIME_BUDGET, _AVAIL_MIN_SIMS,
# _AVAIL_REL_TOLERANCE and the quick run's _clock) live in ``limits`` and are read there when used.
_AVAIL_PILOT_SIMS = 20
_AVAIL_SEED = 1
# Intervals shown on simulated availability, costs and differences: 90% two-sided
# (backend.levels). The run to a precision target stops on the 95% interval, as
# before, so the number of histories (and the estimates) don't change with it.
_AVAIL_CONFIDENCE = 0.90
_AVAIL_STOP_CONFIDENCE = 0.95

# Quick (time-capped) runs (#147): a pilot block of _QUICK_BLOCK replications
# times the simulation, then one run of as many whole blocks as fit the rest of
# the budget. Since RePyability 0.12 simulation r draws the same numbers
# however many a run has, so a quick run of n replications *is* the fixed run
# of n (``n_simulations=n``), reproducible for its seed on any machine; only
# how many replications fit the budget depends on the machine.
_QUICK_BLOCK = 50
# The tolerance on the window's mean availability is relative to the unavailability
# (limits._AVAIL_REL_TOLERANCE), and never looser than 0.1 percentage point.
_AVAIL_MAX_TOLERANCE = 1e-3
_AVAIL_MIN_TOLERANCE = 1e-12  # RePyability wants > 0; a never-down system meets it at once
# A window the user chooses is kept, within bounds: at most this many times
# the longer of the default window and the longest mean life among the
# blocks (see chosen_horizon), and it is shortened too when even the minimum
# replications would take more than _AVAIL_USER_TIME_LIMIT seconds.
_AVAIL_MAX_HORIZON_FACTOR = 1000.0
_AVAIL_USER_TIME_LIMIT = 200.0
# Replications timed first for a chosen window, before the pilot batch.
_AVAIL_PROBE_SIMS = 2


class _NoSimulation(Exception):
    """Raised inside :func:`analyze_availability` to skip the simulation's
    results when it wasn't asked for (``simulate=False``)."""


def _always_up():
    """A repairable stand-in that never fails, for a block pinned in a
    what-if (``working_nodes`` / ``broken_nodes``) with no life or repair
    model: the override fixes its state, so the stand-in is never consulted.
    (A k-of-n voting gate is no longer one: since RePyability 0.12 it is a
    junction, ``PerfectReliability``, folded out of the structure, #224.)
    Its life and repair are exponential so that, with limited repair crews
    (#156), RePyability's Markov chain covers it as it does the blocks."""
    import surpyval as sp

    return NonRepairable(
        sp.Weibull.from_params([1e12, 1.0]),  # effectively never fails
        sp.Exponential.from_params([1.0]),
    )


def _repair_distribution(data: dict, label: str, resolve_model=None):
    """Build a component's time-to-repair distribution from its ``repair`` spec
    (same shape as a non-repairable model: distribution_id + params). Repairable
    components must have one."""
    spec = data.get("repair")
    if not spec:
        raise AnalysisError(
            f"{label}: repairable diagrams need a repair-time distribution on "
            "every component — add one (e.g. a Lognormal mean-time-to-repair)."
        )
    return _build_distribution(spec, f"{label} (repair)", resolve_model, None)


def _build_repairable_rbd(graph: dict, resolve_model=None, with_ccf=True, state: Optional[dict] = None,
                          capacity: Optional[dict] = None):
    """Translate a builder graph into a RepairableRBD (availability).

    Supports component nodes (each a non-repairable model + repair, with costs and
    maintenance), standby groups (#156) and k-of-n voting gates; other node
    types raise a clear error. The diagram's repair crews and maintenance
    groups (#156, #157) are passed on, and its common-cause groups (#226):
    with ``with_ccf`` True (the default) when RePyability takes them into
    every figure — the long run, the values over time from ``state`` (a
    canonical current state, :func:`parse_current_state`) and the simulation
    (:func:`rbd_ccf.common_cause_refusal`); with ``"long_run"`` when its
    long-run values take them (a safety function's PFDavg, #136, and the
    interval choices); never with False. Where they're refused the diagram
    is built without them: :func:`common_cause_status` says which, and why.
    Nodes pinned
    working/failed (``data.state``) are forced via RePyability's native
    ``working_nodes``/``broken_nodes`` overrides; a pinned node needs no life
    or repair model (validation doesn't ask for one), so a never-failing
    stand-in is used when it has none. A k-of-n vote is a junction
    (``PerfectReliability``, #224), anywhere in the diagram: ``gate_ids``
    names them, and they are never in ``working_nodes`` (RePyability refuses
    a junction there). Returns
    ``(rbd, labels, gate_ids, working_nodes, broken_nodes)``. ``capacity``
    (``{node id: capacity}``, see :mod:`.rbd_capacity`) is passed on for the
    production analysis (#122).
    """
    from backend.services import rbd_maintenance, rbd_policies

    current_state = state  # the blocks' states now (the loop below reads each block's pin as ``state``)
    # Sub-system and n-identical blocks drawn out; a no-op when the caller already did.
    graph = rbd_repairable_expand.expand(graph, resolve_model)
    rbd_one_shot.refuse_in_repairable(graph)  # a chance per demand has no place in an availability diagram
    from backend.services import rbd_start_chance

    start_issues = rbd_start_chance.problems(graph)  # a block's chance of starting at the window's start
    if start_issues:
        raise AnalysisError(start_issues[0])
    graph, _ = model_units.convert_graph(graph)  # blocks fitted in another unit of the same kind
    refuse_unconverted(graph)  # a model in cycles, landings or starts with no usage rate: no number
    if isinstance(graph.get("network"), dict):  # #160: a network is never an availability diagram
        from backend.services.rbd_network import NETWORK_ONLY

        raise AnalysisError(NETWORK_ONLY)
    _check_limits(graph)
    require_blocks(graph)
    # A mixture life repaired imperfectly can't be simulated in good time yet.
    from backend.services import rbd_sim_guard

    rbd_sim_guard.check(graph)
    nodes = graph.get("nodes") or []
    raw_edges = graph.get("edges") or []
    edges = [
        (e["source"], e["target"])
        for e in raw_edges
        if e.get("source") and e.get("target")
    ]
    if not edges:
        raise AnalysisError("The diagram has no connections to analyse.")
    io_errors = _io_errors(graph)
    koon_errors, _ = _koon_checks(nodes, edges, {})
    if io_errors or koon_errors:
        raise AnalysisError(" ".join(io_errors + koon_errors))

    # RePyability's RepairableRBD simulates each node as its own unit, so a
    # repeated block (#102) can't be honoured: refuse rather than approximate.
    repeats, problems = rbd_repeats.find_repeats(nodes)
    if problems:
        raise AnalysisError(next(iter(problems.values())))
    if repeats:
        raise AnalysisError(rbd_repeats.repairable_message(nodes, repeats))

    node_ids = {n.get("id") for n in nodes}
    components: dict[Any, Any] = {}
    k: dict[Any, int] = {}
    labels: dict[Any, str] = {}
    gate_ids: set = set()  # synthetic voting gates — excluded from downtime
    working_nodes: set = set()
    broken_nodes: set = set()
    schedule_notes: list = []
    require_models(graph)

    for node in nodes:
        nid = node.get("id")
        ntype = node.get("type")
        if ntype in ("input", "output"):
            continue
        data = node.get("data") or {}
        label = data.get("label") or nid
        labels[nid] = label
        state = data.get("state")
        if state == "working":
            working_nodes.add(nid)
        elif state == "failed":
            broken_nodes.add(nid)
        pinned = state in ("working", "failed")
        if ntype == "knode":
            k[nid] = max(int(data.get("n") or 1), 1)
            gate_ids.add(nid)
            if state == "failed":
                # A vote point pinned failed (a what-if): a stand-in held broken.
                components[nid] = _always_up()
                continue
            # A junction (RePyability 0.12, #224): it never fails, so it's no
            # component — folded out of every analysis and simulation, in no
            # cut or path set, and never pinned (RePyability refuses that).
            components[nid] = PerfectReliability
            working_nodes.discard(nid)
            continue
        if ntype not in ("component", "standby"):
            raise AnalysisError(
                f"{label}: “{ntype}” blocks aren't supported in repairable "
                "diagrams yet — use component and standby blocks (each with a life "
                "model and a repair time), optionally with a k-of-n voting gate."
            )
        if pinned and not (data.get("model") and (data.get("repair") or data.get("instant_repair"))):
            # The override fixes its state; the stand-in is never consulted.
            components[nid] = _always_up()
            continue
        scheduled = None
        if data.get("covariate_schedules"):  # #52/#372: the load follows the plant's clock
            from backend.services import rbd_tvc

            scheduled = rbd_tvc.repairable_schedule(data, ntype, label, resolve_model)
        if any(is_joint(m) for m in _unit_models(data)):
            raise AnalysisError(JOINT_REPAIRABLE.format(where=label))
        from backend.services import rbd_repairable_blocks

        if rbd_repairable_blocks.block_has(data) or data.get(rbd_repairable_blocks.KEY):
            # A fitted repairable model and its replacement rule (#367): the live surpyval model is the
            # component's life and repair, which RePyability takes as it is.
            process = (rbd_repairable_blocks.build(data.get("model"), f"“{label}”", resolve_model)
                       if rbd_repairable_blocks.block_has(data) else None)
            problems = rbd_repairable_blocks.check(data, label, ntype, True, process)
            if problems:
                raise AnalysisError(problems[0])
            components[nid] = rbd_maintenance.repairable_component(data, label, process, resolve_model)
            continue
        if scheduled is not None:
            # RePyability's repairable "covariates" (#372): the live regression model is the life, run
            # under the schedule on the diagram's clock; repairs reset age, never the schedule.
            live, schedule, notes = scheduled
            spec = (rbd_maintenance.repairable_component(data, label, live, resolve_model)
                    if rbd_maintenance.has_extras(data) else None)
            if not isinstance(spec, dict):
                spec = {"reliability": live, "repairability": "instant" if data.get("instant_repair")
                        else _repair_distribution(data, label, resolve_model)}
            spec["covariates"] = schedule
            components[nid] = spec
            schedule_notes.extend(notes)
            continue
        # A covariate model's life at the values set for the block (the Calculator's, folded in by
        # :func:`with_covariate_values`); a field with none takes the fit's default.
        reliability = _build_distribution(data.get("model"), label, resolve_model, data.get("covariate_values"))
        if ntype == "standby":
            # A duty unit plus spares, each repaired on its own (#156).
            repair = _repair_distribution(data, label, resolve_model)
            components[nid] = rbd_policies.standby_component(nid, data, label, reliability, repair)
            continue
        # Life + repair; plus costs, instant repair and maintenance (#99/#100,
        # #157).
        components[nid] = rbd_maintenance.repairable_component(data, label, reliability, resolve_model)

    if not components:
        raise AnalysisError("The diagram has no component nodes to analyse.")

    members: dict[str, list] = {}
    for nid, spec in components.items():
        if isinstance(spec, dict) and spec.get("group") is not None:
            members.setdefault(spec["group"], []).append(nid)
    extra: dict[str, Any] = {
        "repair_crews": rbd_policies.repair_crews(graph),
        "maintenance_groups": rbd_policies.maintenance_groups(graph, members),
    }
    groups = _ccf_groups(graph, components, repairable=True)
    input_node = "input" if "input" in node_ids else None
    output_node = "output" if "output" in node_ids else None
    loose = wiring_errors(nodes, edges, labels)
    if loose:
        raise AnalysisError(loose[0])

    def build(ccf_groups):
        try:
            return RepairableRBD(
                edges, components, k=k, input_node=input_node, output_node=output_node,
                downtime_cost_rate=rbd_maintenance.downtime_cost_rate(graph), ccf_groups=ccf_groups or None,
                capacity=capacity or None, **extra,
            )
        except ValueError as exc:
            text = str(exc)
            if text.startswith(("Component ", "Maintenance group", "maintenance_groups", "The members of a CCF",
                                "CCF group", "Common-cause")):
                # A block's settings RePyability refuses (already worded for a user).
                raise AnalysisError(_component_message(text, labels)) from exc
            raise AnalysisError(
                "The diagram isn't a valid reliability block diagram: "
                f"{_repyability_message(exc)}. Check that every component is wired between the input and output."
            ) from exc

    rbd = build(groups if with_ccf else None)
    if any(isinstance(c, dict) and "covariates" in c for c in components.values()):
        _SCHEDULED[rbd] = list(dict.fromkeys(schedule_notes))
    if groups:
        from backend.services import rbd_ccf

        reason = None
        if not with_ccf:
            reason = "Left out on request."
        elif with_ccf == "long_run":
            reason = rbd_ccf.long_run_refusal(rbd, working_nodes, broken_nodes)
        else:
            reason = rbd_ccf.common_cause_refusal(rbd, working_nodes, broken_nodes,
                                                  _node_states(current_state, labels, resolve_model))
        if reason is not None and with_ccf:
            rbd = build(None)
            reason = _with_labels(reason, labels)
        # In every figure but the exact failure frequency (#328): planned
        # outages that take time aren't worked out with the groups yet.
        frequency = rbd_ccf.frequency_refusal(rbd) if reason is None and with_ccf else None
        _CCF_STATUS[rbd] = {"groups": len(groups), "included": reason is None, "reason": reason,
                            "mode": "long_run" if with_ccf == "long_run" else "all",
                            "frequency_reason": _with_labels(frequency, labels) if frequency else None}
    return rbd, labels, gate_ids, working_nodes, broken_nodes


def with_covariate_values(graph: dict, covariates: Optional[dict]) -> dict:
    """``graph`` with the Calculator's covariate values (``{node id: {field: value}}``, as a
    non-repairable diagram takes them) set on its blocks as ``covariate_values``, over any the block
    holds, so every repairable figure is worked out at the values the result is labelled with.
    Returns ``graph`` itself when there are none."""
    wanted = {nid: vals for nid, vals in (covariates or {}).items() if isinstance(vals, dict) and vals}
    if not wanted or not isinstance(graph, dict):
        return graph
    nodes = []
    for node in graph.get("nodes") or []:
        vals = wanted.get(node.get("id")) if isinstance(node, dict) else None
        if vals:
            data = dict(node.get("data") or {})
            data["covariate_values"] = {**(data.get("covariate_values") or {}), **vals}
            node = {**node, "data": data}
        nodes.append(node)
    return {**graph, "nodes": nodes}


#: The built RBDs with a block on a covariate schedule (#372), and the
#: schedules' warnings (values held at the fitted range, a path held after
#: its layout); weakly keyed, so it goes with the RBD.
_SCHEDULED: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()


def covariate_schedule_summary(rbd) -> Optional[dict]:
    """``{"note", "warnings"}`` for an RBD with a block on a covariate
    schedule (the plain words every repairable result carries), else None."""
    try:
        notes = _SCHEDULED.get(rbd)
    except TypeError:
        return None
    if notes is None:
        return None
    from backend.services import rbd_tvc

    return {"note": rbd_tvc.REPAIRABLE_NOTE, "warnings": list(notes)}


#: Whether each built RBD has its diagram's common-cause groups in it (see
#: :func:`common_cause_status`); weakly keyed, so it goes with the RBD.
_CCF_STATUS: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()


def common_cause_status(rbd) -> Optional[dict]:
    """For an RBD :func:`_build_repairable_rbd` built from a diagram with
    common-cause groups: ``{"groups", "included", "reason", "mode"}`` —
    whether the groups are in it and, when not, RePyability's reason in the
    blocks' labels. None for a diagram without groups."""
    try:
        return _CCF_STATUS.get(rbd)
    except TypeError:
        return None


def common_cause_summary(rbd, overrides: Optional[dict] = None, graph: Optional[dict] = None) -> Optional[dict]:
    """The ``common_cause`` an availability result carries (#185, #226): how
    many groups, whether every figure includes them, the reason when they're
    left out and, when included, the exact long-run availability without
    them (what the groups cost). None for a diagram without groups."""
    status = common_cause_status(rbd)
    if status is None:
        return None
    out: dict[str, Any] = {"groups": status["groups"], "included": status["included"],
                           "reason": status["reason"]}
    if graph is not None:
        bases = {ccf_basis(g) for g in graph.get("ccf_groups") or []
                 if isinstance(g, dict) and len(g.get("members") or []) >= 2}
        out["basis"] = bases.pop() if len(bases) == 1 else ("mixed" if bases else "rate")
    if status["included"]:
        out["availability_without_common_cause"] = _without_groups_availability(rbd, overrides or {})
    if status.get("frequency_reason"):
        # The one figure left out (#328), and why.
        out["frequency_left_out"] = FREQUENCY_LEFT_OUT
        out["frequency_reason"] = plain_reason(status["frequency_reason"])
    return out


_IMPORTANCE_NAMES = {"birnbaum": "Birnbaum", "unavailability_criticality": "share of downtime",
                     "risk_achievement_worth": "risk achievement worth",
                     "risk_reduction_worth": "risk reduction worth",
                     "improvement_potential": "improvement potential", "fussell_vesely": "Fussell-Vesely"}


def _importance_gaps(common_cause: dict, importance: dict) -> None:
    """Say which importance measures the engine gives no value for with
    common-cause groups whose tests take time (#328), rather than show a
    blank column without a reason."""
    rows = [r for r in (importance or {}).values() if isinstance(r, dict) and not r.get("pinned")]
    missing = [name for key, name in _IMPORTANCE_NAMES.items()
               if rows and all(r.get(key) is None for r in rows)]
    if missing:
        common_cause["importance_left_out"] = (
            f"{', '.join(missing).capitalize()} {'is' if len(missing) == 1 else 'are'} left out: "
            "not worked out yet with common-cause groups when proof tests or replacements take time.")


#: Why the exact failure frequency (and mean up and down times) is left out
#: of a diagram whose common-cause groups are in every other figure (#328).
FREQUENCY_LEFT_OUT = (
    "The exact failure frequency, and the mean up and down times built on it, are left out: they aren't worked "
    "out yet with common-cause groups when proof tests or replacements take time. Every other figure includes "
    "the groups; a simulation estimates these three, groups included.")


def _without_groups_availability(rbd, overrides: dict) -> Optional[float]:
    """The exact long-run availability of ``rbd`` without its common-cause
    groups (None where there's no exact value)."""
    try:
        twin = RepairableRBD(**{**rbd._init_args, "ccf_groups": None})
        with np.errstate(all="ignore"), ignore_warnings(RuntimeWarning):
            return _f(twin.mean_availability(**overrides))
    except Exception:  # noqa: BLE001 - only a comparison figure
        left_out("rbd_analysis.repairable._without_groups_availability")
        return None


def _component_message(text: str, labels: dict) -> str:
    """RePyability's message about a component, naming blocks by label."""
    for nid, label in labels.items():
        text = text.replace(f"'{nid}'", f"“{label}”")
    from backend.services import rbd_tvc  # a block on a covariate schedule (#372): the library's words, no code

    text = rbd_tvc.plain_refusal(text)
    from backend.services import rbd_maintenance  # a task in running hours it can't take (#365)

    text = rbd_maintenance.plain_refusal(text)
    # A common-cause group whose members differ, in plain words.
    same = _CCF_NOT_IDENTICAL.match(text)
    if same:
        text = (f"The common-cause group [{same.group(1)}] needs identical blocks: give its members exactly "
                "the same life and repair models.")
    return plain_reason(text)


_CCF_NOT_IDENTICAL = re.compile(r"^The members of a CCF group, \[(.*?)\], must be identical components\b")
