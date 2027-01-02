"""The reliability analysis of a non-repairable diagram (``analyze``)."""

from __future__ import annotations

import warnings
from typing import Callable, Optional

import numpy as np

from backend import log_facts
from backend.services import model_units, rbd_one_shot
from repyability.utils.wrappers import conditional_survival
from backend.warn_capture import collect_warnings

from backend.services.rbd_analysis.common import (
    AnalysisError, AsOfNow, _GRID_POINTS, _SURVIVED_TO, _clean, _f, _repyability_version, in_unit,
)
from backend.services.rbd_analysis.block_models import _is_joint_node, apply_levels, reading_notes, require_models
from backend.services.rbd_analysis.graph_checks import all_must_work_notes
from backend.services.rbd_analysis.ccf import _CCF_WARNING, _ccf_warning, ccf_basis, is_shock_node, shock_label
from backend.services.rbd_analysis.time_grid import (
    _conditional_sf, _system_horizon, _time_grid, default_evaluation_time, parse_evaluate_at,
    with_answer_time,
)
from backend.services.rbd_analysis.structure import (
    _LISTED_SETS, _LOW_ORDER_CUT_MAX, _ccf_importance, _fussell_vesely, _joint_mttf, _structure_sets, _system_mttf,
    _with_common_cause_cuts, block_failure_order, common_cause_label, is_common_cause_event, single_points,
)
from backend.services.rbd_analysis.stages import series_parts
from backend.services.rbd_analysis.given_state import (
    _GivenState, _design_life, _mean_residual_life, parse_nonrepairable_state, parse_target, refuse_counts,
)
from backend.services.rbd_analysis.build import ONE_SHOT_MTTF_NOTE, _build_rbd, _never_fails_in_time, _one_shot_bound
from backend.optional import left_out


@log_facts.logged("diagram", log_facts.graph_facts)
def analyze(
    graph: dict,
    resolve_subsystem: Optional[Callable[[str], dict]] = None,
    t_max: Optional[float] = None,
    covariates: Optional[dict] = None,
    resolve_model=None,
    conditional_age: Optional[float] = None,
    at_times=None,
    band: Optional[dict] = None,
    current_state=None,
    target_reliability: Optional[float] = None,
    evaluate_at: Optional[float] = None,
) -> dict:
    """Analyse a builder graph and return a JSON-serialisable result payload.

    ``t_max`` sets the upper limit of the time axis the curves are computed
    over; when omitted it is derived from the nodes' own time scales.
    ``covariates`` maps node id -> covariate values for nodes backed by a
    proportional-hazards model, and ``resolve_model`` loads a saved fitted
    model by id. ``conditional_age`` (``s``) conditions every curve on having
    already survived to ``s``: the time axis becomes additional time ``t`` and
    each reliability is ``R(s + t) / R(s)``; the MTTF becomes the mean residual
    life at ``s``. ``at_times`` adds ``at: {t, sf}`` — the system reliability
    evaluated exactly at those times (not read off the grid, so times past the
    axis end are still right). ``band`` (``{"level": 0.9}``) adds a
    confidence band on the reliability, MTTF and B-lives from the fitted
    blocks' parameter uncertainty (see :mod:`backend.services.rbd_uncertainty`);
    it isn't computed unless asked for. ``current_state`` (#173; see
    :func:`parse_nonrepairable_state`) analyses the diagram as of now: the
    blocks that have failed or run some time, the time axis then running
    from now and the MTTF and B-lives being the remaining life.
    ``target_reliability`` adds ``design_life``: the time the system
    reliability falls to it (from new, the survived age or now), with an
    interval in the band when one is asked for. ``evaluate_at`` is the time
    the importance measures and the common-cause comparison are worked out at
    (on the same time axis as the curves: from new, past the survived age, or
    from now); left out, they are at :func:`default_evaluation_time`.
    ``importance`` says which in ``time_basis`` (``"given"`` for a time asked
    for) with the system reliability there in ``reliability``. Raises
    :class:`AnalysisError` with a user-facing message if the graph can't be
    turned into a valid RBD.

    ``warnings`` lists RePyability's common-cause warnings (#210: a group on
    the probability basis evaluated past the small probabilities it is meant
    for), in Reliafy's words, and why the MTTF is missing when it is.
    """
    from backend.services import rbd_standby

    require_models(graph)  # no system figure while a block has no life model (nothing invented)
    # Blocks fitted in another unit of the same kind: converted to the diagram's unit, and listed.
    graph, conversions = model_units.convert_graph(graph)
    conversions += model_units.subsystem_conversions(graph, resolve_subsystem)
    resolve_subsystem = model_units.subsystem_resolver(resolve_subsystem, graph.get("unit"))
    args = (graph, resolve_subsystem, t_max, covariates, resolve_model, conditional_age, at_times, band,
            current_state, target_reliability, evaluate_at)
    survived = float(conditional_age) if conditional_age and conditional_age > 0 else 0.0
    age_token = _SURVIVED_TO.set(survived)
    try:
        with collect_warnings(UserWarning, message=_CCF_WARNING.pattern) as caught:
            # Every time, not once per place: each analysis builds its own RBD.
            with in_unit(graph.get("unit")):
                result, labels, notes = _analyze(*args)
    finally:
        _SURVIVED_TO.reset(age_token)
    # Standby blocks simulated (where the caller allows it, rbd_standby.simulation).
    simulated = rbd_standby.simulated_summary(rbd_standby.simulated_now())
    if simulated:
        result["simulated"] = simulated
        notes.append(simulated["note"])
    relayed = []
    for w in caught:
        if issubclass(w.category, UserWarning) and _CCF_WARNING.match(str(w.message)):
            relayed.append(_ccf_warning(str(w.message), labels))
        else:  # not ours to relay: let it through as it would have gone
            warnings.warn_explicit(w.message, w.category, w.filename, w.lineno, source=w.source)
    # A vote node that needs all of its inputs adds no redundancy: said with the result too.
    out = list(dict.fromkeys(relayed + notes + all_must_work_notes(graph)))
    if out:
        result["warnings"] = out
    if conversions:
        result["unit_conversions"] = conversions
    return result


def _analyze(graph, resolve_subsystem, t_max, covariates, resolve_model, conditional_age, at_times, band,
             current_state, target_reliability, evaluate_at=None) -> tuple[dict, dict, list]:
    """:func:`analyze`'s work: ``(result, block labels, notes for its warnings)``."""
    notes: list[str] = []
    state = parse_nonrepairable_state(graph, current_state)
    shown_state = state
    graph, state, level_notes = apply_levels(graph, state)
    notes.extend(level_notes)
    target = parse_target(target_reliability)
    asked_at = parse_evaluate_at(evaluate_at)
    s = float(conditional_age) if conditional_age and conditional_age > 0 else 0.0
    if state and s > 0:
        raise AnalysisError("Give either a survived-to age or the blocks' states now (As of now), not both.")
    rbd, labels, node_types, reliabilities, working_nodes, broken_nodes, baseline = _build_rbd(
        graph, resolve_subsystem, None, resolve_model, covariates
    )
    refuse_counts(state, labels)
    if (working_nodes or broken_nodes) and getattr(rbd, "ccf_groups", None):
        from backend.services import rbd_ccf_models

        held = rbd_ccf_models.held_errors(graph, labels)
        if held:
            raise AnalysisError(held[0])
    from backend.services import rbd_tvc  # #52: where a schedule leaves the fitted range

    notes.extend(rbd_tvc.notes_of(reliabilities))
    scheduled = rbd_tvc.info_of(reliabilities, (graph.get("unit") or "").strip())  # how each changing covariate is applied, beside the answer
    notes.extend(reading_notes(reliabilities))
    notes.extend(m.now_note for m in reliabilities.values() if isinstance(m, AsOfNow))
    # RePyability's native what-if override for the system-level calls.
    overrides = {"working_nodes": working_nodes, "broken_nodes": broken_nodes}
    sets = _structure_sets(rbd)

    # As of now (#173): failed blocks join the broken ones; the system is
    # evaluated from now, each aged block conditioned on its age.
    system = rbd
    ages: dict = {}
    pins = (set(working_nodes), set(broken_nodes))  # the what-if pins, before the failed blocks join them
    if state:
        broken_nodes = broken_nodes | {nid for nid, v in state.items() if v.get("failed")}
        ages = {nid: v["age"] for nid, v in state.items() if "age" in v}
        system = _GivenState(rbd, ages, working_nodes, broken_nodes, labels)
        overrides = {}
        baseline = None  # no common-cause groups as of now

    def _node_sf(nid, times):
        if nid in ages:
            return np.clip(np.nan_to_num(
                np.asarray(conditional_survival(reliabilities[nid], times, ages[nid]), dtype=float)), 0.0, 1.0)
        # A shock group's causes are blocks RePyability writes into the structure (rbd.reliabilities).
        model = reliabilities[nid] if nid in reliabilities else rbd.reliabilities[nid]
        return _conditional_sf(model, times, s)

    grid = _time_grid(reliabilities, t_max, ages)
    if not (t_max is not None and np.isfinite(t_max) and t_max > 0):
        # Auto axis: size it to the system, not the longest-lived block —
        # as of now, to its remaining life (searched up to the blocks'
        # remaining-life bounds), not the from-new range.
        hi = _system_horizon(system, float(grid[-1]), s, **overrides)
        if asked_at is not None and asked_at > hi:
            # The time asked about is past the automatic axis: stretch the
            # axis to show it, with a little room after it.
            hi = asked_at * 1.1
        grid = np.linspace(0.0, hi, _GRID_POINTS)
    # The time asked about (else half the axis) is always a point on the grid, so the answer at it
    # is the exact value, not read between two points.
    grid, answer_time = with_answer_time(grid, asked_at)
    system_sf = _conditional_sf(system, grid, s, **overrides)

    # Per-node reliability over the same grid (skip pure voting gates, which
    # are perfectly reliable and not informative to plot). A pinned node shows
    # the constant it's forced to (1 working, 0 failed), not its non-repairable model.
    node_payloads = []
    for nid in rbd.nodes:
        if node_types.get(nid) == "knode" or is_shock_node(nid):
            continue  # a shock group's causes are no block of the diagram
        if nid in working_nodes:
            node_sf = np.ones_like(grid)
        elif nid in broken_nodes:
            node_sf = np.zeros_like(grid)
        else:
            node_sf = _node_sf(nid, grid)
        node_payloads.append(
            {
                "id": nid,
                "label": labels.get(nid, nid),
                "type": node_types.get(nid),
                "sf": _clean(node_sf),
                # Set as working or failed on the diagram: its model isn't what's drawn.
                **({"pinned": "working" if nid in working_nodes else "failed"} if nid in pins[0] | pins[1] else {}),
                # A condition-based block runs from its unit's age now.
                **({"joint_age": float(reliabilities[nid].age)} if _is_joint_node(reliabilities.get(nid)) else {}),
            }
        )

    # Importances (and the common-cause comparison) at one time: the one
    # asked for, else the default every read-out of a diagram shares — the
    # time the system reliability falls to 90%.
    if asked_at is not None:
        t_rep, t_basis = asked_at, "given"
    else:
        t_rep, t_basis = default_evaluation_time(system, grid, system_sf, s, **overrides)
    try:
        r_rep = _f(float(_conditional_sf(system, np.array([t_rep]), s, **overrides)[0]))
    except Exception:  # noqa: BLE001 - the importances below say what they can
        left_out("rbd_analysis.reliability._analyze")
        r_rep = None

    importance: dict[str, dict] = {}
    try:
        # Evaluate importances at the (conditional) node reliabilities so they
        # are consistent with the displayed curves; pinned nodes sit at 1 / 0.
        def _node_prob(n):
            if n in working_nodes:
                return np.array([1.0])
            if n in broken_nodes:
                return np.array([0.0])
            return _node_sf(n, np.array([t_rep]))

        node_probs = {n: _node_prob(n) for n in rbd.nodes}

        def _imp(measure: dict) -> dict:
            out = {}
            for n, v in measure.items():
                if node_types.get(n) == "knode" or is_shock_node(n):  # voting gates and shocks aren't blocks
                    continue
                val = float(np.atleast_1d(v)[0])
                out[str(n)] = val if np.isfinite(val) else None
            return out

        # All six RePyability importance measures, at the representative time.
        # Criticality is the failure-oriented form (RePyability 0.9's
        # default): the share of system failures a block accounts for. The
        # success-oriented form it replaced is exactly 1 for every block in
        # series, however unreliable, so it couldn't rank them. Perfect
        # junctions (voting gates) are left out by RePyability itself (since
        # 0.11; since 0.12 they are in no cut or path set either, #198).
        measures = _ccf_importance(rbd, t_rep, s, working_nodes, broken_nodes)
        with_ccf = measures is not None
        fv_basis = None
        if measures is None:
            measures = {
                "birnbaum": rbd._birnbaum_importance(node_probs),
                "risk_achievement_worth": rbd._risk_achievement_worth(node_probs),
                "risk_reduction_worth": rbd._risk_reduction_worth(node_probs),
                "criticality": rbd._criticality_importance(node_probs, kind="failure"),
                "improvement_potential": rbd._improvement_potential(node_probs),
            }
            try:
                # Exact since RePyability 0.11 (#137): the probability that a
                # minimal cut set containing the block has failed, over the
                # system's unreliability — between 0 and 1.
                measures["fussell_vesely"] = rbd._fussell_vesely(node_probs, fv_type="c")
            except Exception:  # noqa: BLE001 - the rare-event sum over the listed cut sets
                left_out("rbd_analysis.reliability._analyze#2")
                q_sys = 1.0 - float(np.atleast_1d(rbd.system_probability(node_probs))[0])
                measures["fussell_vesely"] = _fussell_vesely(node_probs, sets["cuts"], q_sys)
                if not sets["cuts_complete"]:
                    fv_basis = f"cut sets of up to {_LOW_ORDER_CUT_MAX} blocks"
        try:
            # Structural importance (#68): from the diagram's structure alone,
            # the share of the other blocks' states in which this one decides.
            measures["structural"] = rbd.structural_importance(working_nodes or None, broken_nodes or None)
        except Exception:  # noqa: BLE001 - a repeated block, say: left out
            left_out("rbd_analysis.reliability._analyze#3")
            pass
        importance = {"time": t_rep, "time_basis": t_basis, "reliability": r_rep,
                      **{k: _imp(v) for k, v in measures.items()}}
        if fv_basis:
            importance["fussell_vesely_basis"] = fv_basis
        if rbd.ccf_groups:
            # Whether the measures take the common-cause groups in (not when
            # conditioned on an age, or with a group member pinned).
            importance["common_cause"] = with_ccf
    except Exception:
        left_out("rbd_analysis.reliability._analyze#4")
        importance = {}

    # Mean time to failure (or mean residual life at s): RePyability's exact
    # rbd.mean() for a diagram with common-cause groups (#210), else
    # integrated from the system reliability curve.
    mttf, mttf_note = _system_mttf(rbd, system, float(grid[-1]), s, overrides)
    if mttf_note:
        notes.append(mttf_note)
    if any(_is_joint_node(m) for m in reliabilities.values()):
        mttf, joint_note = _joint_mttf(system, mttf, float(grid[-1]), s, overrides)
        if joint_note:
            notes.append(joint_note)
    mrl = _mean_residual_life(rbd, state, *pins, mttf) if state else None
    if mrl is not None:
        mttf = mrl["value"]
    if mttf is not None and _never_fails_in_time(rbd, graph, working_nodes, broken_nodes):
        # One-shot blocks that only fail when called on: a system that survives its demands then
        # never fails, so its mean life has no finite value (none is shown, rather than a wrong one).
        mttf = None
        notes.append(ONE_SHOT_MTTF_NOTE)

    # System B-lives: time by which x% of systems have failed (R = 1 − x/100),
    # solved exactly as the design life is (not read off the grid), so B10
    # and "Design life R ≥ 90%" are the same number. 0 when the (conditional)
    # system reliability starts at or below the target; None when it never
    # falls to it.
    def _grid_blife(target: float):
        sf = np.asarray(system_sf, dtype=float)
        if not sf.size or sf[0] <= target:
            return float(grid[0]) if sf.size else None
        for i in range(1, len(grid)):
            if sf[i] <= target:
                s0, s1 = sf[i - 1], sf[i]
                if s1 == s0:
                    return float(grid[i])
                f = (s0 - target) / (s0 - s1)
                return float(grid[i - 1] + f * (grid[i] - grid[i - 1]))
        return None

    def _blife(frac: float):
        target = 1.0 - frac
        sf = np.asarray(system_sf, dtype=float)
        if sf.size and sf[0] <= target:
            return float(grid[0])
        try:
            found = _design_life(rbd, system, target, s, overrides, now=bool(state))
        except Exception:  # noqa: BLE001 - fall back to the curve
            left_out("rbd_analysis.reliability._analyze._blife")
            return _grid_blife(target)
        if found.get("time") is not None:
            return found["time"]
        if "never falls" in (found.get("message") or ""):
            return None
        return _grid_blife(target)

    blife = {"b10": _blife(0.10), "b50": _blife(0.50)}

    def _set_member(n) -> str:
        if is_shock_node(n):
            return shock_label(n, labels)
        if is_common_cause_event(n):
            return common_cause_label(n, labels)
        return labels.get(n, str(n))

    def _named_sets(sets) -> list:
        return sorted((sorted(_set_member(n) for n in s_) for s_ in sets), key=len)

    nodes_by_id = {n.get("id"): n for n in graph.get("nodes") or [] if isinstance(n, dict)}

    def _named_cut_sets(sets) -> list:
        # A block drawn with copies (parallel ×n, standby, load-sharing) is one node of a cut set
        # but fails only when several of its units do: named with that count, and the sets
        # ordered by how many unit failures each takes, so the list agrees with ``single_points``.
        rows = []
        for s_ in sets:
            failures, names = 0, []
            for n in s_:
                order = 1 if is_shock_node(n) or is_common_cause_event(n) else block_failure_order(
                    nodes_by_id.get(n))
                failures += order
                names.append(_set_member(n) + (f" (needs {order} failures)" if order > 1 else ""))
            rows.append((failures, len(names), sorted(names)))
        return [names for _, _, names in sorted(rows, key=lambda r: (r[0], r[1]))]

    # The common-cause groups' shared causes join the cut sets where they're in the answer.
    cuts, n_ccf_cuts = _with_common_cause_cuts(rbd, sets["cuts"]) if baseline is not None else (sets["cuts"], 0)
    structure = {
        "min_path_sets": _named_sets(sets["paths"] or [])[:_LISTED_SETS],
        "min_cut_sets": _named_cut_sets(cuts)[:_LISTED_SETS],
        "n_min_path_sets": sets["n_paths"],
        "n_min_cut_sets": sets["n_cuts"] + n_ccf_cuts if sets["n_cuts"] is not None else None,
        "cut_sets_complete": sets["cuts_complete"],
        # Single points of failure: a cut set of one block that fails on one unit's failure. A
        # block drawn with copies (parallel ×n, standby, load-sharing) is a cut set of one node
        # but needs several failures, so it isn't one.
        "single_points": sorted(_set_member(n) for n in single_points(cuts, nodes_by_id)),
    }
    if not sets["cuts_complete"]:
        structure["cut_sets_max_order"] = _LOW_ORDER_CUT_MAX

    # Common-cause impact: system reliability WITH vs WITHOUT the coupling, at the
    # same time as the importances and across the grid — the headline "CCF cost".
    ccf = None
    if baseline is not None:
        try:
            base_sf = _conditional_sf(baseline, grid, s, **overrides)
            at_rep = np.array([t_rep])
            r_with = float(_conditional_sf(system, at_rep, s, **overrides)[0])
            r_without = float(_conditional_sf(baseline, at_rep, s, **overrides)[0])
            ccf = {
                "groups": [
                    {"members": [labels.get(m, str(m)) for m in (g.get("members") or [])],
                     "beta": _group_beta(g), "basis": ccf_basis(g),
                     **({"alpha": g["alpha"], "method": "alpha"} if g.get("alpha") else {}),
                     **({"shocks": g["shocks"], "method": "shocks"} if isinstance(g.get("shocks"), dict) else {})}
                    for g in (graph.get("ccf_groups") or [])
                    if len([m for m in (g.get("members") or []) if m in reliabilities]) >= 2
                    and (_valid_beta(_group_beta(g)) or isinstance(g.get("shocks"), dict))
                ],
                "time": t_rep,
                "time_basis": t_basis,
                "reliability_with": r_with,
                "reliability_without": r_without,
                "baseline_sf": _clean(base_sf),
            }
            # The mean life without the coupling, beside the one with it (the MTTF above).
            if mttf is not None and not any(_is_joint_node(m) for m in reliabilities.values()):
                mttf_without = _system_mttf(baseline, baseline, float(grid[-1]), s, overrides)[0]
                if mttf_without is not None:
                    ccf["mttf_without"] = mttf_without
        except Exception:  # noqa: BLE001 - the main result still stands
            left_out("rbd_analysis.reliability._analyze#5")
            ccf = None

    at = None
    if at_times is not None and len(at_times):
        at_t = np.asarray([float(v) for v in at_times], dtype=float)
        at = {"t": at_t.tolist(), "sf": _clean(_conditional_sf(system, at_t, s, **overrides))}

    result = {
        "unit": (graph.get("unit") or "").strip(),
        "time": grid.tolist(),
        # The time the answer is given at (the one asked, else half the axis), a point on ``time``.
        "answer_time": answer_time,
        "system": {"sf": _clean(system_sf), "ff": _clean(1.0 - system_sf)},
        **({"at": at} if at is not None else {}),
        "mttf": mttf,
        "blife": blife,
        "conditional_age": s,
        "nodes": node_payloads,
        "importance": importance,
        "structure": structure,
        "ccf": ccf,
        "repyability_version": _repyability_version(),
    }
    parts = None if state else series_parts(rbd, graph, node_types, grid, s, working_nodes, broken_nodes, system_sf)
    if parts:
        result["parts"] = parts
    if scheduled:
        result["covariate_schedules"] = scheduled
    if not state and rbd_one_shot.same_at_any_time(graph):
        result["any_time"] = True  # one-shot blocks alone: one chance, whatever the running time
    low = _one_shot_bound(graph, resolve_subsystem, resolve_model, covariates, grid, s, state, at)
    if low:
        result["one_shot_bound"] = low
    if state:
        # As of now (#173): the state used, and the system reliability now
        # (0 when the failed blocks cut every path).
        result["current_state"] = shown_state
        result["reliability_now"] = float(np.clip(system.sf(0.0), 0.0, 1.0))
        if mrl is not None:
            result["mean_residual_life"] = mrl
    elif shown_state:
        result["current_state"] = shown_state  # measured wear levels only: their blocks start from them
    if target is not None:
        result["design_life"] = _design_life(rbd, system, target, s, overrides, now=bool(state))
    from backend.services import rbd_standby as _rs

    if band is not None and _rs.simulated_now():
        # A simulated block rebuilt once per draw of its fitted parameters would be
        # thousands of simulations: the band is left out, and the result says so.
        notes.append("The confidence band from the fitted blocks' uncertainty isn't worked out for a diagram with "
                     "a simulated standby block. Make the block exact to see it.")
        band = None
    if band is not None:
        from backend.services import rbd_uncertainty

        fractions, band_times = rbd_uncertainty.parse_targets(band)
        result["band"] = rbd_uncertainty.system_band(
            graph, rbd, grid, s, working_nodes, broken_nodes,
            resolve_subsystem=resolve_subsystem, resolve_model=resolve_model,
            covariates=covariates, level=(band or {}).get("level"), target=target, ages=ages,
            fractions=fractions, times=band_times,
        )
        if result["band"].get("targets"):
            # The point values beside the intervals (#325): each B-life as the
            # design life is found, the reliability exactly at each time.
            targets = result["band"]["targets"]
            for row in targets["b_lives"]:
                row["value"] = _design_life(rbd, system, 1.0 - row["fraction"], s, overrides, bool(state))["time"]
            if targets["reliability"]:
                at_t = np.asarray([r["t"] for r in targets["reliability"]], dtype=float)
                for row, v in zip(targets["reliability"], _clean(_conditional_sf(system, at_t, s, **overrides))):
                    row["value"] = v
    return result, labels, notes


def _group_beta(g) -> Optional[float]:
    """A group's beta, or the one its alpha factors imply (None when neither is fit to use)."""
    from backend.services import rbd_ccf_models

    try:
        return rbd_ccf_models.effective_beta(g)
    except (AnalysisError, TypeError, ValueError):
        return None


def _valid_beta(v) -> bool:
    try:
        return 0.0 < float(v) < 1.0
    except (TypeError, ValueError):
        return False
