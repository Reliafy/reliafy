"""A phased mission worked out: its reliability by phase and over the mission's clock, exactly
or by simulation, for the app and the agent.
"""

from __future__ import annotations

from typing import Any, Callable, Optional

import numpy as np

from backend import levels
from backend.errors import client_message
from backend.services import rbd_mission_clock
from backend.services.rbd_analysis import AnalysisError
from backend.warn_capture import ignore_warnings
from backend.services.rbd.phases.notes import (AS_OF_NOW_NOTE, GUARANTEED_NOTE, MISSION_PRO_MESSAGE,
                                               MODEL_NOTE, NOT_NEEDED_NOTE, NO_BOUND_NOTE,
                                               ONE_SHOT_NOTE, PHASE_VALUES_NOTE, REPAIRABLE_NOTE,
                                               SCHEDULE_NOTE, SIM_CONFIDENCE, SIM_MISSIONS,
                                               SIM_SEED, STANDBY_NOTE, STRESS_NOTE, WARM_NOTE)
from backend.services.rbd.phases.build import (_refuse, build_mission, has_guaranteed, has_models,
                                               has_standby, mission_graph, parallel_not_needed,
                                               with_state)
from backend.services.rbd.phases.extras import (RENEWALS_NOTE, _add_placeholders, _add_weakest,
                                                _needs_models, _renewals, _route, placeholder_note)

SIM_RANGE_NOTE = ("The range ({level}, two-sided) is the simulation's own precision ({n:,} missions), not the "
                  "uncertainty in the blocks' models, which isn't carried into a mission.")

#: Why a mission with blocks on standby was simulated, and how.
STANDBY_SIM_REASON = ("Blocks on standby take over when they're needed, and with lives that don't have a constant "
                      "failure rate that can only be simulated: {n:,} missions, seeded so the figures repeat.")


def _plain_unit(graph: dict) -> str:
    return (graph.get("unit") or "").strip()


def _grid(phases: list[dict]) -> np.ndarray:
    """The times the whole-mission curve is read at: 20 steps through each phase, every phase
    boundary included (RePyability's own default for ``summary``)."""
    start, parts = 0.0, []
    for p in phases:
        end = start + float(p["duration"])
        parts.append(np.linspace(start, end, 21))
        start = end
    return np.unique(np.concatenate(parts)) if parts else np.array([0.0])


def _clean_curve(times, values, lower=None, upper=None) -> dict:
    out = {"t": [float(t) for t in np.ravel(times)],
           "reliability": [float(min(max(v, 0.0), 1.0)) for v in np.ravel(values)]}
    if lower is not None and upper is not None:
        out["lower"] = [float(v) for v in np.ravel(lower)]
        out["upper"] = [float(v) for v in np.ravel(upper)]
    return out


def analyze_phases(
    graph: dict,
    resolve_subsystem: Optional[Callable[[str], dict]] = None,
    resolve_model=None,
    covariates: Optional[dict] = None,
    phases: Optional[list] = None,
    varying: frozenset = frozenset(),
    weakest: bool = False,
    current_state: Optional[dict] = None,
    unaged: Optional[dict] = None,
) -> dict:
    """The mission's reliability, its reliability over the mission's clock (one curve), each
    phase's chance of being where the mission fails, the reliability at the end of each phase, the
    riskiest phase and (``weakest``) the blocks that drive each phase's failures. Exact where
    RePyability is; a mission with blocks on standby it can only simulate is simulated (seeded) for
    a caller allowed to simulate (Pro, :func:`rbd_standby.simulation`), else refused with
    :class:`rbd_standby.SimulationNeedsPro`; a mission too large to work out exactly is simulated
    (with an interval). The result says which. ``phases``: these instead of the diagram's own;
    ``varying``: the blocks whose covariates change by phase (for the notes); ``current_state``:
    the blocks' states now (as analyse rbd takes them), so the mission flies from their ages;
    ``unaged``: the aged blocks before their age moved their phase values on ({nodes, covs}), for
    the "if renewed" what-ifs."""
    from backend.services import rbd_analysis as ra
    from backend.services import rbd_standby

    graph = mission_graph(graph)
    from_repairable = bool(graph.get("_from_repairable"))
    if from_repairable and isinstance(current_state, dict):
        # The availability diagram's state (a block down since some time): down is failed for the mission.
        current_state = {nid: ({"failed": True} if isinstance(v, dict) and v.get("down")
                               else {k: x for k, x in v.items() if k != "since"} if isinstance(v, dict) else v)
                         for nid, v in current_state.items()}
    _refuse(graph)
    # Blocks whose life is counted in a unit the phases count (landings): on their own measure.
    graph = rbd_mission_clock.counted_graph(graph, phases if phases is not None else graph.get("phases"))
    graph, held = _needs_models(graph, phases)
    state = ra.parse_nonrepairable_state(graph, current_state)
    shown_state = state
    graph, state, level_notes = ra.apply_levels(graph, state)  # wear blocks from their measured level
    raw_built = ra._build_rbd(graph, resolve_subsystem, None, resolve_model, covariates)
    built = with_state(raw_built, state)
    mission, phases, labels, schedule_notes = build_mission(graph, resolve_subsystem, resolve_model, covariates,
                                                            phases=phases, built=built, state=state)
    interval = None
    reason = None
    curve = None
    drivers = None
    route = _route(mission)
    on_clock = getattr(mission, "reliafy_clock", None) is not None
    grid = rbd_mission_clock.grid(phases) if on_clock else _grid(phases)
    if route == "simulated":
        if not rbd_standby.simulation_allowed():
            raise rbd_standby.SimulationNeedsPro(MISSION_PRO_MESSAGE)
        try:
            with ignore_warnings():
                summary = mission.summary(grid, method="simulate", mc_samples=SIM_MISSIONS, seed=SIM_SEED,
                                          confidence=SIM_CONFIDENCE)
        except (NotImplementedError, AttributeError, TypeError, ValueError) as exc:
            raise AnalysisError("The mission can only be simulated, and one of its blocks can't be simulated "
                                f"({client_message(exc)}).") from None
        reliability = float(summary.reliability)
        unreliability = float(summary.unreliability)
        failing = {p.name: float(p.failure_probability) for p in summary.phases}
        ci = summary.interval
        interval = {"lower": float(ci.lower), "upper": float(ci.upper), "confidence": float(ci.confidence),
                    "n_samples": int(ci.n_samples)}
        curve = _clean_curve(summary.times, summary.reliability_over_time, summary.lower, summary.upper)
        drivers = summary.drivers
        reason = STANDBY_SIM_REASON.format(n=SIM_MISSIONS)
        method = "simulated"
    elif route == "exact":
        with ignore_warnings():
            reliability = float(mission.reliability())
            unreliability = float(mission.unreliability())
            failing = mission.phase_failure_probabilities()
            curve = _clean_curve(grid, mission.reliability_over_time(grid, method="exact"))
        method = "exact"
    else:
        reason = ("The mission is too large to work out exactly, so it was simulated "
                  f"({SIM_MISSIONS:,} missions).")
        try:
            with ignore_warnings():
                ci = mission.reliability_interval(SIM_MISSIONS, seed=SIM_SEED, confidence=SIM_CONFIDENCE)
                failing = mission.phase_failure_probabilities("simulate", mc_samples=SIM_MISSIONS, seed=SIM_SEED)
        except (NotImplementedError, AttributeError, TypeError) as exc:
            raise AnalysisError("The mission is too large to work out exactly, and one of its blocks can't be "
                                f"simulated ({exc}).") from None
        reliability = float(ci.estimate)
        unreliability = 1.0 - reliability
        interval = {"lower": float(ci.lower), "upper": float(ci.upper), "confidence": float(ci.confidence),
                    "n_samples": int(ci.n_samples)}
        method = "simulated"

    if on_clock and curve is not None:  # back on the diagram's time clock
        curve["t"] = [float(v) for v in rbd_mission_clock.to_time(curve["t"], phases)]
    rows = []
    start = 0.0
    reached = 1.0  # the chance the mission reaches the phase's start
    for phase, engine_phase in zip(phases, mission.phases):
        end = start + float(phase["duration"]) if on_clock else float(engine_phase.end)
        fail = float(max(failing.get(phase["name"], 0.0), 0.0))
        row = {
            "name": phase["name"],
            "duration": phase["duration"],
            "start": start,
            "end": end,
            "failure_probability": fail,
            # The share of the mission's failures that happen in this phase.
            "share": fail / unreliability if unreliability > 0 else 0.0,
            # Given the mission reached the phase, the chance it fails in it.
            "conditional_failure": fail / reached if reached > 0 else None,
            "reliability_at_end": float(min(max(reached - fail, 0.0), 1.0)),
        }
        nn = [labels.get(n, n) for n in phase.get("not_needed", []) if n in labels]
        if nn:
            row["not_needed"] = nn
        sb = [labels.get(n, n) for n in phase.get("standby", []) if n in labels]
        if sb:
            row["standby"] = sb
        gu = [labels.get(n, n) for n in phase.get("guaranteed", []) if n in labels]
        if gu:
            row["guaranteed"] = gu
        own = [labels.get(n, n) for n in (phase.get("models") or {}) if n in labels]
        if own:
            row["own_models"] = own
        votes = [{"id": n, "label": labels.get(n, n), "n": v} for n, v in (phase.get("votes") or {}).items()
                 if n in labels]
        if votes:
            row["votes"] = votes
        rows.append(row)
        dem = [{"label": labels.get(n, n), "n": v} for n, v in (phase.get("demands") or {}).items() if n in labels]
        if dem:
            row["demands"] = dem
        if phase.get("usage"):
            row["usage"] = dict(phase["usage"])
        reached = row["reliability_at_end"]
        start = end
    riskiest = max(rows, key=lambda r: r["failure_probability"]) if unreliability > 0 else None
    out = {
        "unit": _plain_unit(graph),
        "method": method,
        "reliability": reliability,
        "unreliability": unreliability,
        "duration": float(sum(float(p["duration"]) for p in phases)) if on_clock else float(mission.duration),
        "phases": rows,
        "riskiest": ({"name": riskiest["name"], "failure_probability": riskiest["failure_probability"],
                      "share": riskiest["share"]} if riskiest else None),
        "notes": ([SCHEDULE_NOTE, *schedule_notes] if any((n.get("data") or {}).get("covariate_schedules")
                                                          for n in graph.get("nodes") or [] if n.get("id") not in varying)
                  else [] if varying else [STRESS_NOTE]) + ([PHASE_VALUES_NOTE, *schedule_notes] if varying else []),
    }
    if curve is not None:
        out["curve"] = curve
    from backend.services import rbd_tvc

    # How each block's changing covariate is applied (proportional hazards or cumulative wear) and what is
    # held at the edge of its model's data: the RBD Calculator's lines (rbd_analysis), for the mission's cards.
    scheduled = rbd_tvc.info_of(raw_built[3], (graph.get("unit") or "").strip())
    if scheduled:
        out["covariate_schedules"] = scheduled
    if shown_state:
        out["current_state"] = shown_state
        out["notes"].insert(0, AS_OF_NOW_NOTE)
    if any(p.get("not_needed") for p in phases):
        out["notes"].append(NOT_NEEDED_NOTE)
        out["notes"].extend(parallel_not_needed(graph, phases))
    if has_standby(phases):
        out["notes"].append(STANDBY_NOTE)
        if any(p.get("dormancy") for p in phases):
            out["notes"].append(WARM_NOTE)
    if has_guaranteed(phases):
        out["notes"].append(GUARANTEED_NOTE)
    if has_models(phases):
        out["notes"].append(MODEL_NOTE)
    from backend.services import rbd_one_shot

    if from_repairable:
        out["notes"].insert(0, REPAIRABLE_NOTE)
    out["notes"].extend(level_notes + ra.reading_notes(built[3]))
    if on_clock and any(p.get("demands") for p in phases):
        out["notes"].append(rbd_mission_clock.NOTE)
    counted = rbd_mission_clock.counted_units(phases)
    if counted:
        out["notes"].append(rbd_mission_clock.usage_note(counted))
        from backend.units import normalize_unit

        per = sorted({rbd_one_shot.per_word(rbd_one_shot.demands_per(b["model"])) for b in rbd_one_shot.blocks(graph)
                      if normalize_unit(rbd_one_shot.demands_per(b["model"]) or "") in counted})
        if per:
            out["notes"].append(rbd_mission_clock.PER_MEASURE_NOTE.format(words=" or ".join(per)))
    elif rbd_one_shot.blocks(graph):
        out["notes"].append(ONE_SHOT_NOTE)
    if interval is not None:
        out["interval"] = interval
        out["bound_note"] = SIM_RANGE_NOTE.format(n=interval["n_samples"], level=levels.pct(interval.get("confidence") or SIM_CONFIDENCE))
    else:
        out["bound_note"] = NO_BOUND_NOTE
    if reason:
        out["method_reason"] = reason
    guessed = _add_placeholders(out, graph, resolve_subsystem, resolve_model, covariates, phases, built, labels,
                                state)
    if held:  # blocks with no model that no phase needs: left out, and said
        out["placeholders_left_out"] = [*(out.get("placeholders_left_out") or []), *held]
    if weakest:
        _add_weakest(out, mission, graph, built, labels, drivers, skip=frozenset(guessed))
    if state and method == "exact":
        renewals = _renewals(graph, resolve_subsystem, resolve_model, covariates, phases, raw_built, state, labels,
                             unaged)
        if renewals:
            out["renewals"] = renewals
            out["renewals_note"] = RENEWALS_NOTE
    return out


def analyze_for_owner(db, graph: dict, owner_id, covariates: Optional[dict] = None,
                      current_state: Optional[dict] = None) -> dict:
    """The diagram's own phased mission (``phases``) for the caller: sub-systems and saved models
    resolved in their scope, as ``rbds.analyze_graph`` resolves them, and blocks whose covariates
    were left open at their positions given the phases' values (:mod:`.rbd_missions`). A phase
    still missing a value stops it, saying which blocks need what."""
    from backend.services import rbd_missions

    result = rbd_missions.analyze(db, owner_id, graph, graph.get("phases"), covariates=covariates,
                                  current_state=current_state)
    if result.get("needs"):
        raise AnalysisError(rbd_missions.needs_message(result["needs"]))
    return result


def agent_summary(result: dict) -> dict:
    """The mission result for the MCP tools: the same figures, compactly."""
    out: dict[str, Any] = {
        "method": result["method"],
        "mission_reliability": result["reliability"],
        "mission_duration": result["duration"],
        "phases": [{**{k: r[k] for k in ("name", "duration", "end", "failure_probability", "reliability_at_end",
                                         "conditional_failure", "waiting") if k in r},
                    **({"weakest_block": r["weakest"]["label"], "weakest_share": r["weakest"]["share"]}
                       if r.get("weakest") else {}),
                    **({"drivers": [{"block": d["label"], "share": d["share"]} for d in r["drivers"]]}
                       if len(r.get("drivers") or []) > 1 else {})} for r in result["phases"]],
        "riskiest_phase": (result.get("riskiest") or {}).get("name"),
        "notes": list(result.get("notes") or []),
    }
    if result.get("needs"):
        out["needs"] = result["needs"]
        out["through"] = result.get("through")
    if result.get("interval"):
        out["interval"] = result["interval"]
    # A plain life model's bound and start (rbd_missions.analyze); each standby block's start chance as counted.
    for k in ("lower_bound", "start", "standby_starts"):
        if result.get(k):
            out[k] = result[k]
    if result.get("bound_note") and result.get("reliability") is not None:
        out["bound_note"] = result["bound_note"]
    if result.get("method_reason"):
        out["notes"].insert(0, result["method_reason"])
    note = placeholder_note(result)
    if note:
        out["placeholders"] = [p["label"] for p in result.get("placeholders") or []]
        if result.get("partly_placeholders"):
            out["partly_placeholders"] = [p["label"] for p in result["partly_placeholders"]]
        if result.get("placeholder_blocks"):
            out["placeholder_blocks"] = {k: result["placeholder_blocks"].get(k) for k in ("basic", "placeholders")}
        without = (result.get("without_placeholders") or {}).get("reliability")
        if without is not None and result.get("reliability") is not None:
            out["mission_reliability_without_placeholders"] = without
        out["notes"].insert(0, note)
    return out
