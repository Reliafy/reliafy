"""The availability analysis of a repairable diagram (``analyze_availability``)."""

from __future__ import annotations

from typing import Any, Optional

import numpy as np

from backend import log_facts
from backend.services import model_units, rbd_repairable_expand

from backend.services.rbd_analysis.common import AnalysisError, _f, _repyability_version
from backend.services.rbd_analysis import limits as _limits
from backend.services.rbd_analysis.graph_checks import all_must_work_notes
from backend.services.rbd_analysis.structure import _structure_sets
from backend.services.rbd_analysis.current_state import _node_states, _start_mixed, _start_summary, joint_now_notes
from backend.services.rbd_analysis.repairable import (
    _AVAIL_SEED, _NoSimulation, _build_repairable_rbd, _importance_gaps, common_cause_summary,
    covariate_schedule_summary,
)
from backend.services.rbd_analysis.simulation import (
    _availability_curve, _availability_horizon, _availability_tolerance, _precision, _quick_simulation,
    _run_to_precision, _simulate, _simulated_criticality, _size_simulation, _steady_importance, chosen_horizon,
    count_block_shares, system_downtime_shares,
)
from backend.services.rbd_analysis.exact import _window_exact
from backend.services.rbd_analysis.settled import LONG_RUN_COST, settled_availability
from backend.optional import left_out


@log_facts.logged("diagram", log_facts.graph_facts)
def analyze_availability(
    graph: dict,
    resolve_model=None,
    t_simulation: Optional[float] = None,
    n_simulations: Optional[int] = None,
    simulate: bool = True,
    state: Optional[dict] = None,
    time_budget_s: Optional[float] = None,
    seed: Optional[int] = None,
    max_replications: Optional[int] = None,
) -> dict:
    """Availability analysis of a repairable RBD: steady-state uptime, mean up/
    down time, failure frequency, each component's share of downtime, and
    per-block importance / criticality measures.

    The simulation runs to a precision target on the window's mean
    availability (see :func:`_availability_tolerance`), bounded by the time
    budget and by :data:`_AVAIL_SIMS` replications (read at call time so tests
    can shrink it). ``n_simulations`` runs exactly that many instead (rounded
    up to whole antithetic pairs).

    ``simulate=False`` skips the simulation: the exact long-run figures,
    importance, costs and downtime split only (what every user gets for free,
    beside :func:`exact_availability`). ``state`` (canonical, from
    :func:`parse_current_state`) starts the simulation from the blocks'
    current states; the long-run figures don't depend on it.

    ``time_budget_s`` makes it a quick run instead (#147, the free tier's):
    whole blocks of :data:`_QUICK_BLOCK` replications, as many as fit that
    many seconds (see :func:`_quick_simulation`), capped at
    ``max_replications``; the result is flagged ``quick`` and is exactly the
    fixed run of its ``replications``. ``seed`` defaults to
    :data:`_AVAIL_SEED`."""
    from backend.services import rbd_costs, rbd_maintenance, rbd_policies

    # Sub-system and n-identical blocks drawn out, then blocks fitted in another unit of the
    # same kind converted to the diagram's unit, and listed.
    graph = rbd_repairable_expand.expand(graph, resolve_model)
    graph, conversions = model_units.convert_graph(graph)
    fixed_n = bool(n_simulations)
    n_sims = int(n_simulations) + int(n_simulations) % 2 if n_simulations else _limits._AVAIL_SIMS
    seed = _AVAIL_SEED if seed is None else int(seed)
    quick = bool(simulate and time_budget_s and time_budget_s > 0)
    if quick:
        fixed_n = True  # a quick run is a fixed run of what fits its budget
    rbd, labels, gate_ids, working_nodes, broken_nodes = _build_repairable_rbd(
        graph, resolve_model, state=state
    )
    # Voting gates are junctions (#224): exactly perfect, and never pinned.
    overrides = {"working_nodes": working_nodes, "broken_nodes": broken_nodes}
    # Common-cause groups (#226): in every figure below, or in none (and why).
    common_cause = common_cause_summary(rbd, overrides, graph)
    # The simulation alone takes the current state (the long-run figures and
    # importance are the same whatever the blocks' states now).
    node_states = _node_states(state, labels, resolve_model)
    sim_overrides = {**overrides, "state": node_states} if node_states else overrides
    sets = _structure_sets(rbd)
    # Blocks that may not start at the window's start: the simulation and the window's figures are
    # mixed over the start states (the long-run figures don't depend on the start).
    mixed = _start_mixed(rbd, graph, state, labels, resolve_model)

    try:
        steady = float(rbd.mean_availability(**overrides))
    except NotImplementedError:
        # No exact long-run value (limited repair crews for wear-out lives,
        # say), so the simulation gives the availability. (Proof tests whose
        # tests or repairs take time are numerical since RePyability 0.12,
        # #159; block replacement is exact since 0.10.)
        steady = None
    except Exception as exc:  # noqa: BLE001
        raise AnalysisError(f"Couldn't compute availability: {exc}") from exc

    # A simulation horizon long enough to reach steady state: a few multiples of
    # the slowest component's characteristic life, unless the user set one.
    t_chosen, horizon_shortened = chosen_horizon(t_simulation, graph)
    user_horizon = t_chosen is not None
    # From now (#155) the default window is sized to the blocks' remaining life.
    t_simulation = t_chosen if user_horizon else _availability_horizon(graph, state)
    batch = max_n = n_sims
    if simulate and not fixed_n:
        batch, max_n, t_simulation, shortened = _size_simulation(
            mixed, float(t_simulation), n_sims, sim_overrides, user_horizon)
        horizon_shortened = horizon_shortened or shortened
    if not simulate:
        tolerance = None
    elif steady is not None:
        tolerance = _availability_tolerance(1.0 - steady)
    else:
        tolerance = _availability_tolerance(
            rbd_maintenance.estimated_unavailability(rbd, float(t_simulation), overrides))
    # Only a simulation can say, and no window was chosen: the long run is what's asked for, so it's
    # simulated past its start (settled.py), out of the same time.
    long_run = None
    wants_long_run = bool(simulate and steady is None and not user_horizon)
    expect_downtime = bool(steady is None or (np.isfinite(steady) and steady < 1.0))

    res = None
    per_node = []
    sim = {"mean_up_time": None, "mean_down_time": None, "failure_frequency": None}
    curve = None
    criticality: dict = {}
    precision = None
    batches = None
    try:
        if not simulate:
            n_sims = 0
        elif quick:
            res, antithetic, batches = _quick_simulation(
                mixed, float(t_simulation), sim_overrides,
                float(time_budget_s) / (LONG_RUN_COST if wants_long_run else 1.0), max_replications, seed)
        elif fixed_n:
            res, antithetic = _simulate(mixed, float(t_simulation), sim_overrides, n_sims, seed=seed)
        else:
            res, antithetic = _run_to_precision(
                mixed, float(t_simulation), sim_overrides, batch, max_n, tolerance, expect_downtime,
                seed=seed)
        if res is None:
            raise _NoSimulation
        n_sims = int(getattr(res, "n_simulations", n_sims))
        precision = _precision(res, tolerance, antithetic, None if fixed_n else max_n,
                               expect_downtime)
        if precision is not None and quick:
            precision["mode"] = "quick"
        if precision is not None:
            # The window's mean: exact where RePyability works it out, the
            # simulated interval kept beside it as the run's precision.
            exact_window, window_basis = _window_exact(mixed, graph, float(t_simulation), overrides,
                                                       node_states)
            precision["simulated_window_availability"] = precision["window_availability"]
            if exact_window is not None:
                precision["window_availability"] = exact_window
            precision["window_availability_basis"] = window_basis
        if wants_long_run:
            long_run = settled_availability(mixed, res, float(t_simulation), sim_overrides, seed, bool(antithetic))
        sim = {
            "mean_up_time": _f(getattr(res, "mean_up_time", None)),
            "mean_down_time": _f(getattr(res, "mean_down_time", None)),
            "failure_frequency": _f(getattr(res, "failure_frequency", None)),
        }
        downtime = getattr(res, "node_downtime", None) or {}
        # Exclude synthetic voting gates (they never fail). ``share`` here is of the blocks' own
        # downtime; it becomes the share of the system's below (system_downtime_shares).
        real = {nid: dt for nid, dt in downtime.items() if nid not in gate_ids}
        total_dt = sum(v for v in real.values() if v) or 1.0
        for nid, dt in real.items():
            per_node.append({
                "id": str(nid), "label": labels.get(nid, str(nid)),
                "downtime": _f(dt),
                "share": _f((dt or 0.0) / total_dt),
            })
        per_node.sort(key=lambda r: (r["share"] or 0.0), reverse=True)
        # Time-dependent availability curve. The MC series is indexed by
        # irregular event times (``res.timeline``) — resample it onto a
        # uniform grid rather than plotting it against an even axis (#80).
        curve = _availability_curve(res, float(t_simulation))
        try:
            criticality = _simulated_criticality(res, labels, gate_ids)
        except Exception:  # noqa: BLE001
            left_out("rbd_analysis.availability.analyze_availability")
            criticality = {}
        # Each block's share of the system's downtime, not of the blocks' own (#1137).
        system_downtime_shares(per_node, criticality)
        per_node.sort(key=lambda r: (r["share"] or 0.0, r["own_share"] or 0.0), reverse=True)
    except Exception:  # noqa: BLE001 - the steady-state figure still stands
        left_out("rbd_analysis.availability.analyze_availability#2")
        pass

    # Exact steady-state MUT / MDT / failure frequency (Birnbaum/Vesely
    # formula); the finite-window simulation estimates are the fallback.
    exact: dict[str, Optional[float]] = {}
    for key, method in (("mean_up_time", "mean_up_time"),
                        ("mean_down_time", "mean_down_time"),
                        ("failure_frequency", "system_failure_frequency")):
        try:
            with np.errstate(all="ignore"):
                exact[key] = _f(getattr(rbd, method)(**overrides))
        except Exception:  # noqa: BLE001
            left_out("rbd_analysis.availability.analyze_availability#3")
            exact[key] = None
    figures = {k: (exact[k] if exact.get(k) is not None else sim[k]) for k in sim}
    figures_basis = {
        k: ("exact" if exact.get(k) is not None else "simulation") for k in sim
    }

    try:
        importance = _steady_importance(rbd, labels, gate_ids, overrides, steady, sets["cuts"])
    except Exception:  # noqa: BLE001
        left_out("rbd_analysis.availability.analyze_availability#4")
        importance = {}
    if common_cause and common_cause.get("frequency_left_out"):
        _importance_gaps(common_cause, importance)
    try:
        count_block_shares(rbd, graph, overrides, steady, importance)
    except Exception:  # noqa: BLE001
        left_out("rbd_analysis.availability.analyze_availability#count")

    # Cost of ownership (#99) and the failures/maintenance downtime split
    # (#100) — only for diagrams that price or maintain something.
    extras: dict[str, Any] = {}
    try:
        costs = rbd_costs.cost_summary(mixed, graph, labels, gate_ids, overrides, res,
                                       float(t_simulation), per_node, importance,
                                       state=node_states)
        if costs is not None:
            extras["costs"] = costs
        split = rbd_maintenance.downtime_split(graph, rbd, overrides, steady, res,
                                               float(t_simulation), state=node_states)
        if split is not None:
            extras["downtime"] = split
        # The Maintenance plan's results: planned vs unplanned (from the split
        # above) and what the scheduled replacements buy against running to failure.
        if split is not None:
            planned = rbd_maintenance.planned_unplanned(costs, split)
            if planned is not None:
                extras["planned_unplanned"] = planned
        effect = rbd_maintenance.plan_effect(graph, rbd, resolve_model, labels, overrides)
        if effect is not None:
            extras["plan_effect"] = effect
    except Exception:  # noqa: BLE001 - never lose the availability result
        import logging

        logging.getLogger("backend.services.rbd_analysis").exception("Cost/maintenance summary failed")
    if res is not None:
        # Downtime risk and an availability contract (gap 4.6), set under Costs…: the spread of
        # the window's downtime from the run's own per-simulation up times, and the contract
        # priced per simulated period.
        try:
            from backend.services import rbd_downtime_risk

            terms = rbd_downtime_risk.parse(graph)
            rate = rbd_maintenance.diagram_costs(graph)["downtime_rate"]
            # Always with a simulation: the spread of a window's downtime is what "Run simulation"
            # promises (percentiles, MGR-J14); a threshold or a downtime price adds to it.
            risk = rbd_downtime_risk.downtime_risk(res, float(t_simulation), rate, terms["threshold"],
                                                   bool(antithetic))
            if risk is not None:
                extras["downtime_risk"] = risk
            if terms["contract"] is not None:
                contract = rbd_downtime_risk.contract_risk(mixed, terms["contract"], res, float(t_simulation),
                                                           bool(antithetic), sim_overrides, seed=seed)
                if contract is not None:
                    extras["contract"] = contract
                    # With capacities, the same target counted on output beside the hours.
                    made = rbd_downtime_risk.contract_output(
                        graph, resolve_model, state, contract, sim_overrides, seed=seed,
                        budget=float(time_budget_s) if quick else None)
                    if made is not None:
                        contract["output"] = made
        except AnalysisError as exc:
            extras["downtime_risk_error"] = str(exc)
        except Exception:  # noqa: BLE001 - never lose the availability result
            import logging

            logging.getLogger("backend.services.rbd_analysis").exception("Downtime risk / contract failed")
    try:
        # How the long-run values were found, the repair crews and a safety
        # function's PFDavg / SIL (#156, #157).
        extras.update(rbd_policies.result_extras(rbd, graph, resolve_model, labels, gate_ids, overrides,
                                                 steady, res, float(t_simulation)))
    except Exception:  # noqa: BLE001
        import logging

        logging.getLogger("backend.services.rbd_analysis").exception("Crew/safety summary failed")
    if node_states and res is not None:
        # As of now, with the simulation (#220, #221): the time to the next
        # system failure from the blocks' states, its causes and its mean.
        # A quick run (#147) has no ``n_simulations``: its histories are the
        # replications that fit its budget, and the next failure keeps to
        # that budget too, so a free run stays about as quick as it says.
        try:
            from backend.services import rbd_next_failure

            nf_options = {"max_n": int(n_simulations) if n_simulations else (n_sims if fixed_n else _limits._AVAIL_SIMS)}
            if quick:
                nf_options["budget"] = min(float(time_budget_s), rbd_next_failure.NEXT_FAILURE_TIME_BUDGET)
            extras["next_failure"] = rbd_next_failure.next_failure(
                mixed, labels, overrides, node_states, float(t_simulation), **nf_options)
        except Exception:  # noqa: BLE001 - never lose the availability result
            import logging

            logging.getLogger("backend.services.rbd_analysis").exception("Next-failure simulation failed")

    return {
        "kind": "repairable",
        "unit": (graph.get("unit") or "").strip(),
        "steady_state_availability": steady,
        "availability_basis": "exact" if steady is not None else "simulation",
        "unavailability": (1.0 - steady) if steady is not None and np.isfinite(steady) else None,
        "mean_up_time": figures["mean_up_time"],
        "mean_down_time": figures["mean_down_time"],
        "failure_frequency": figures["failure_frequency"],
        "figures_basis": figures_basis,
        "simulated": sim,
        "n_simulations": n_sims,
        "replications": n_sims,
        "t_simulation": float(t_simulation),
        "seed": seed,
        "quick": quick,
        **({"time_budget_s": float(time_budget_s), "batches": batches} if quick else {}),
        "horizon_shortened": horizon_shortened,
        "precision": precision,
        # The long run of a diagram only simulation can answer: past the start, or not settled yet.
        **({"simulated_long_run": long_run} if long_run is not None else {}),
        "per_node": per_node,
        "importance": importance,
        "criticality": criticality,
        "pinned": {
            "working": sorted(str(n) for n in working_nodes),
            "failed": sorted(str(n) for n in broken_nodes),
        },
        "curve": curve,
        **extras,
        **({"common_cause": common_cause} if common_cause is not None else {}),
        **({"covariate_schedule": sched} if (sched := covariate_schedule_summary(rbd)) is not None else {}),
        # Whether the figures above include a simulation (``simulate=False``:
        # the exact long-run figures only), and the state it started from.
        "has_simulation": res is not None,
        "current_state": state or None,
        **_start_summary(graph, state),
        "repyability_version": _repyability_version(),
        **({"unit_conversions": conversions} if conversions else {}),
        # A vote node that needs all of its inputs adds no redundancy; a unit now judged by its
        # condition says what readings it's judged on.
        **({"warnings": series} if (series := all_must_work_notes(graph)
                                    + joint_now_notes(graph, state, resolve_model)) else {}),
    }
