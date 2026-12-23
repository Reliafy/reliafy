"""RBDs: analyse rbd and what its answer carries.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
import logging
from typing import Annotated, Any, Optional, Union

import numpy as np
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field

from backend import config
from backend import fitting
from backend.services import availability_answer
from backend.services import billing as billing_service
from backend.services import rbd_network, rbd_phases
from backend.services import models as models_service
from backend.services import rbd_capacity
from backend.services import rbd_graph
from backend.services import rbd_jobs as rbd_jobs_service
from backend.services import rbds as rbds_service
from backend.services import rbd_analysis
from backend.services import rbd_costs
from backend.services.rbd_analysis import AnalysisError

from backend.mcp.context import _db, _finite, _url
from backend.mcp.plans import _billing_url, _mission_pro, _simulation_message, _soft_refusal
from backend.mcp.server import _USER_ERRORS

from backend.mcp.actions._shared import _await_job, _job_pending
from backend.mcp.actions.rbd_shapes import _get_rbd
from backend.mcp import auth as _auth

#: The MCP layer's one logger, under the name it has always had, so its log lines read as before.
logger = logging.getLogger("backend.mcp_server")


def _downsample(xs, ys, n: int = 21) -> list[dict]:
    if not xs:
        return []
    idx = sorted({round(i * (len(xs) - 1) / (n - 1)) for i in range(n)})
    return [{"t": _finite(xs[i]), "reliability": _finite(ys[i])} for i in idx]


def _band_at(xs, ys, t) -> float | None:
    """A band's value at ``t``, read off its grid (None where the band has no value there)."""
    pts = [(float(x), float(y)) for x, y in zip(xs, ys) if x is not None and y is not None]
    if not pts or t is None:
        return None
    return _finite(np.interp(float(t), [p[0] for p in pts], [p[1] for p in pts]))


def _labelled(values: dict, labels: dict) -> dict:
    return {labels.get(k, k): v for k, v in (values or {}).items()}


def _ccf_summary(result: dict, include_curves: bool) -> dict:
    """The common-cause impact for an agent (#214): the groups and the
    reliability with and without them at the importance time; the curve
    without them, as {t, reliability} at the times of `curve`, only on
    request (the app's result carries it as bare values)."""
    ccf = {k: v for k, v in result["ccf"].items() if k != "baseline_sf"}
    if include_curves:
        ccf["curve_without"] = _downsample(result.get("time") or [], result["ccf"].get("baseline_sf") or [])
    else:
        ccf["curve_omitted"] = "Pass include_curves=true for the reliability curve without common cause."
    return ccf


def _reliability_summary(result: dict, graph: dict, times: list[float] | None,
                         include_curves: bool = False) -> dict:
    t = result.get("time") or []
    sf = (result.get("system") or {}).get("sf") or []
    labels = {n.get("id"): (n.get("data") or {}).get("label") or n.get("id") for n in graph.get("nodes") or []}
    importance = result.get("importance") or {}
    out = {
        "kind": "non_repairable",
        "unit": result.get("unit", ""),
        "mttf": result.get("mttf"),
        "b_life": result.get("blife"),
        "curve": _downsample(t, sf),
        "importance": {
            **({"time": importance["time"]} if "time" in importance else {}),
            **({"time_basis": importance["time_basis"]} if "time_basis" in importance else {}),
            **{k: _labelled(v, labels) for k, v in importance.items() if isinstance(v, dict)},
        },
        "structure": result.get("structure"),
    }
    if times and result.get("at"):
        # Evaluated exactly at each time by the analysis (not read off the curve).
        at = result["at"]
        out["reliability_at"] = [{"t": x, "reliability": _finite(y)} for x, y in zip(at["t"], at["sf"])]
        bound = (result.get("band") or {}).get("sf_bound")
        if bound and len(bound) == len(t):
            # The fitted blocks' one-sided lower bound at `confidence.level` (the app's rule for a chance of
            # surviving), read off the band's grid: "at least this likely".
            for row in out["reliability_at"]:
                row["lower_bound"] = _band_at(t, bound, row["t"])
    if result.get("conditional_age"):
        out["conditional_age"] = result["conditional_age"]
    if result.get("ccf"):
        out["ccf"] = _ccf_summary(result, include_curves)
    out.update(_as_of_now_summary(result, labels))
    return out


def _as_of_now_summary(result: dict, labels: dict) -> dict:
    """A non-repairable result's as-of-now and design-life parts (#173): the
    state it ran from (with block labels), the reliability now, the design
    life and, when asked for, the confidence intervals from the fitted blocks."""
    out: dict = {}
    if result.get("current_state"):
        out["current_state"] = {
            nid: {**v, "label": labels.get(nid, nid)} for nid, v in result["current_state"].items()}
        out["reliability_now"] = result.get("reliability_now")
        out["from"] = "now"
        if result.get("mean_residual_life"):
            # The mean remaining life from now (#221), exact where RePyability gives it.
            out["mean_residual_life"] = result["mean_residual_life"]
    if result.get("design_life"):
        out["design_life"] = result["design_life"]
    band = result.get("band")
    if band:
        out["confidence"] = {
            "level": band.get("level"), "n_draws": band.get("n_draws"),
            # Lives (MTTF, B-lives, design life): quote `bound`, the one-sided lower bound at `level`.
            "lives": "quote bound (one-sided lower at level); lower-upper is the two-sided interval. "
                     "A reliability (reliability_at.lower_bound, targets.reliability bound) is one-sided lower too",
            "method": "the values are exact; each bound comes from n_draws draws of the fitted blocks' "
                      "parameters, each draw worked out exactly",
            "mttf": band.get("mttf"), "b_life": band.get("blife"),
            **({"design_life": band["design_life"]} if "design_life" in band else {}),
            # Several targets from the same draws (#325): B-lives and reliability at times.
            **({"targets": band["targets"]} if band.get("targets") else {}),
            "uncertain_blocks": [b.get("label") for b in band.get("uncertain") or []],
            "fixed_blocks": [{"label": b.get("label"), "reason": b.get("reason")}
                             for b in band.get("fixed") or []],
        }
    return out


_EXACT_KEYS = ("status", "message", "at_times", "from", "current_state", "window", "unit", "availability_start",
               "availability_end", "availability_min", "availability_min_at", "mission_availability",
               "expected_failures", "planned_outages", "expected_outages", "downtime", "cost", "cost_note",
               "method", "n_blocks", "cached", "mission_unavailability", "no_stoppage", "start_chance")


def _exact_summary(exact: dict | None) -> dict | None:
    """The exact block for an agent: the figures and their methods, the A(t)
    curve at 21 points, the blocks with the most expected downtime, and each
    analysis's route (exact / numerical / simulated / refused) and why."""
    if not exact:
        return None
    out = {k: exact[k] for k in _EXACT_KEYS if k in exact}
    curve = exact.get("curve") or {}
    if curve.get("t"):
        out["curve"] = [{"t": p["t"], "availability": p["reliability"]}
                        for p in _downsample(curve["t"], curve.get("availability") or [])]
        if curve.get("unavailability"):
            # A safety function's PFD(t): the library's unavailability, not 1 − A(t) (#322).
            pfd = _downsample(curve["t"], curve["unavailability"])
            for point, p in zip(out["curve"], pfd):
                point["pfd"] = p["reliability"]
    if exact.get("per_node"):
        out["blocks_by_downtime"] = exact["per_node"][:10]
    if exact.get("routes"):
        out["routes"] = {k: {"route": r.get("route"), "reason": r.get("reason")}
                         for k, r in exact["routes"].items()}
    return out


def _availability_summary(result: dict) -> dict:
    keys = ("unit", "steady_state_availability", "unavailability", "mean_up_time", "mean_down_time",
            "failure_frequency", "figures_basis", "has_simulation", "n_simulations", "t_simulation", "quick",
            "precision", "simulated_long_run",
            "per_node", "importance", "criticality", "cached", "computed_at", "can_recompute", "current_state",
            # How the long-run values were found, the repair crews, a safety
            # function's PFDavg and SIL band (#156, #157).
            "long_run_method", "repair_crews", "safety", "opportunistic_renewals")
    out = {"kind": "repairable", **{k: result.get(k) for k in keys if k in result}}
    if not result.get("has_simulation", True):
        # The simulation's own figures aren't there: don't list empty ones.
        for k in ("n_simulations", "precision", "per_node", "criticality", "cached", "computed_at"):
            out.pop(k, None)
    if out.get("per_node"):
        out["per_node"], note = _per_node_per_run(out["per_node"], result.get("n_simulations"))
        if note:
            out["per_node_note"] = note
    if isinstance(out.get("precision"), dict):
        out["precision"] = _precision_centred(out["precision"])
    out["exact"] = _exact_summary(result.get("exact"))
    if result.get("next_failure") and result.get("has_simulation", True):
        out.update(_next_failure_summary(result["next_failure"]))
    costs = _costs_summary(result.get("costs"))
    if costs:
        out["costs"] = costs
    split = _downtime_split_summary(result.get("downtime"))
    if split:
        out["downtime_split"] = split
    return out


def _downtime_split_summary(split: Optional[dict]) -> Optional[dict]:
    """The planned vs unplanned downtime the page shows (DSC-J10), for a diagram with scheduled
    maintenance or proof tests: each part as unavailability (a fraction), its share of the
    total, and hours a year where the diagram's unit is a time. None without maintenance."""
    if not isinstance(split, dict) or split.get("total") is None:
        return None
    total = float(split.get("total") or 0.0)
    per_year = split.get("units_per_year")
    out: dict[str, Any] = {"basis": split.get("basis")}
    for key, part in (("unplanned", split.get("failures")), ("planned", split.get("maintenance"))):
        if part is None:
            continue
        part = float(part)
        out[key] = {"unavailability": part, "share": (part / total) if total > 0 else None,
                    **({"hours_a_year": part * 8760.0} if per_year else {})}
    out["total_unavailability"] = total
    if split.get("planned_outages_per_window") is not None:
        out["planned_outages_per_window"] = split["planned_outages_per_window"]
    out["method"] = ("Downtime is unplanned when the system would still be down with every block in planned work "
                     "counted as up, planned otherwise (RePyability's maintenance effect). basis exact: the long "
                     "run; simulation: over the window.")
    return out


def _per_node_per_run(rows: list, n_simulations) -> tuple[list, Optional[str]]:
    """The simulation's per-block downtime (#262): RePyability sums it over
    every run, so each row gets ``downtime_per_run`` (the mean over one
    window) beside ``downtime_total_all_runs``; ``downtime`` stays the total,
    as before, for clients that read it."""
    try:
        n = int(n_simulations or 0)
    except (TypeError, ValueError):
        n = 0
    out = []
    for row in rows:
        row = dict(row)
        total = row.get("downtime")
        row["downtime_total_all_runs"] = total
        row["downtime_per_run"] = (total / n) if (n > 0 and isinstance(total, (int, float))) else None
        out.append(row)
    if n <= 0:
        return out, None
    return out, (f"downtime_per_run is each block's mean downtime in one simulated window; "
                 f"downtime_total_all_runs (and downtime, kept for older clients) is the sum over all {n:,} "
                 "runs. share is the share of the system's downtime during which the block was down (blocks down "
                 "together each count it, so shares can add to more than 100%); own_share is of the blocks' "
                 "own downtime, which a redundant block can run up without taking the system down.")


def _precision_centred(precision: dict) -> dict:
    """The simulation's precision with the centre of its interval said
    (#262): where the window's mean is exact, ``lower``/``upper`` are the
    simulation's interval around its own mean
    (``simulated_window_availability``), not around the exact value."""
    out = dict(precision)
    basis = out.get("window_availability_basis")
    if basis in ("exact", "numerical"):
        out["interval_centre"] = "simulated_window_availability"
        out["note"] = (f"window_availability is {basis} (the headline value); lower and upper are the simulation's "
                       "interval around its own mean, simulated_window_availability, and show how precise the "
                       "run was.")
    elif out.get("window_availability") is not None:
        out.setdefault("simulated_window_availability", out["window_availability"])
        out["interval_centre"] = "window_availability"
    return out


_COST_KEYS = ("cost_rate", "cost_rate_basis", "downtime_cost_rate", "by_category", "acquisition_cost", "horizon",
              "horizon_basis", "running_cost", "total_cost", "discount_rate", "discount_rate_per_unit",
              "undiscounted_total_cost", "total_cost_from_new", "present_value_note")


def _by_horizon_summary(table: dict | None) -> dict | None:
    """The cost of ownership over several horizons for an agent (#319): each
    row's horizon (None: endless, the net present cost), the total at the
    long-run rate and from new."""
    if not table or not table.get("rows"):
        return None
    out = {"rows": [{k: r.get(k) for k in ("horizon", "years", "endless", "total_cost", "from_new",
                                            "undiscounted_total_cost") if r.get(k) is not None or k == "horizon"}
                    for r in table["rows"]],
           "from_new_basis": table.get("from_new_basis")}
    for k in ("from_new_note", "present_value_note"):
        if table.get(k):
            out[k] = table[k]
    return out


def _costs_summary(costs: dict | None) -> dict | None:
    """The cost of ownership for an agent (#99, #219): the long-run cost rate
    and its categories, the total over the horizon — a present value when
    discounted — the ten costliest blocks, and the window's cost."""
    if not costs:
        return None
    out = {k: costs[k] for k in _COST_KEYS if costs.get(k) is not None}
    out["present_value"] = bool(costs.get("discount_rate")) and costs.get("total_cost") is not None
    by_horizon = _by_horizon_summary(costs.get("by_horizon"))
    if by_horizon:
        out["by_horizon"] = by_horizon
    if out.get("by_category"):
        out["by_category"] = {k: v for k, v in out["by_category"].items() if v}
    blocks = [{k: b.get(k) for k in ("id", "label", "rate", "cost_share", "acquisition")}
              for b in costs.get("blocks") or []]
    if blocks:
        out["blocks"] = blocks[:10]
    sim = costs.get("simulated")
    if sim:
        out["window_cost"] = {k: sim.get(k) for k in ("mean", "mean_basis", "t_simulation", "percentiles")}
    return out


def _next_failure_summary(nf: dict) -> dict:
    """As of now with the simulation (#220, #221): the time to the next
    system failure from the blocks' states — its mean (the mean residual
    life), percentiles, P(failure) at 21 times and the blocks that cause it."""
    curve = nf.get("curve") or {}
    points = _downsample(curve.get("t") or [], curve.get("cdf") or [])
    keys = ("window", "n_simulations", "down_now", "failed_share", "mean", "mean_is_lower_bound", "mean_lower",
            "mean_upper", "confidence", "percentiles", "time_limited")
    out = {"method": "simulated", **{k: nf.get(k) for k in keys if k in nf},
           "p_failed_by": [{"t": p["t"], "p": p["reliability"]} for p in points],
           "causes": [{k: c.get(k) for k in ("label", "count", "share")} for c in nf.get("causes") or []]}
    mrl = {"value": nf.get("mean"), "method": "simulated", "lower": nf.get("mean_lower"),
           "upper": nf.get("mean_upper"), "lower_bound": bool(nf.get("mean_is_lower_bound"))}
    return {"next_failure": out, "mean_residual_life": mrl}


#: What analyse rbd's summary_only keeps (#265), besides the head fields.
_SUMMARY_KEYS = (
    "available", "kind", "unit",
    # Non-repairable.
    "mttf", "b_life", "reliability_at", "conditional_age", "from", "reliability_now", "mean_residual_life",
    "design_life", "phased_mission",
    # Network (#160).
    "terminals", "time", "reliability", "mean_time_to_disconnect",
    # Repairable.
    "availability", "steady_state_availability", "unavailability", "mean_up_time", "mean_down_time",
    "failure_frequency", "has_simulation", "cached", "needs_simulation", "code", "reason",
    "proof_test_note", "importance_note", "warnings", "start_chance", "downtime_split",
)
_SUMMARY_EXACT = ("status", "from", "window", "unit", "mission_availability", "availability_min",
                  "expected_failures", "expected_outages", "downtime", "cost", "no_stoppage", "start_chance")
_SUMMARY_SAFETY = ("common_cause_included", "pfd_avg", "sil", "target_sil", "meets_target", "basis", "proof_tests",
                   "proof_tested_blocks", "sil_optimistic", "warning")
_SUMMARY_COSTS = ("cost_rate", "total_cost", "horizon", "present_value")
_TOP_BLOCKS = 3


def _top_importance(out: dict) -> Optional[dict]:
    """The blocks that matter most (#265): by Fussell–Vesely — their share of
    the system's unreliability (unavailability) — at the importance time."""
    imp = out.get("importance")
    if not isinstance(imp, dict) or not imp:
        return None
    if out.get("kind") == "non_repairable":
        for measure in ("fussell_vesely", "criticality", "birnbaum"):
            values = imp.get(measure)
            if isinstance(values, dict) and values:
                rows = [(label, v) for label, v in values.items() if isinstance(v, (int, float))]
                break
        else:
            return None
        head = {"measure": measure, **({"time": imp["time"]} if "time" in imp else {})}
    else:
        for measure in ("fussell_vesely", "criticality", "birnbaum"):
            rows = [(r.get("label") or nid, r.get(measure)) for nid, r in imp.items()
                    if isinstance(r, dict) and isinstance(r.get(measure), (int, float))]
            if rows:
                break
        else:
            return None
        head = {"measure": measure}
    rows.sort(key=lambda r: -r[1])
    return {**head, "blocks": [{"label": label, "value": v} for label, v in rows[:_TOP_BLOCKS]]}


def _production_answer(db, graph: dict, owners: list, t: Optional[float]) -> Optional[dict]:
    """analyse rbd's production availability (#122) for a diagram whose
    blocks carry capacities, or None; a figure the engine can't give comes
    back as ``{"available": false, "reason"}``."""
    if not rbd_capacity.has_capacity(graph):
        return None
    try:
        res = rbd_capacity.production_for_owner(db, graph, owners, t=t)
    except (rbd_capacity.CapacityError, AnalysisError) as exc:
        return {"available": False, "reason": str(exc)}
    if res is None:
        return None
    keep = ("basis", "t", "demand", "capacity_unit", "production_availability", "meets_demand", "availability",
            "mean_capacity", "shortfall_rate", "unlimited", "period", "uncapped")
    out = {"available": True, **{k: res[k] for k in keep if res.get(k) is not None}}
    out["levels"] = res["levels"][:30]
    if res.get("notes"):
        out["notes"] = res["notes"]
    out["note"] = (
        "production_availability is the expected share of the demand delivered (capacity-weighted, unlike the "
        "plain up/down availability); meets_demand the share of time the full demand is met; shortfall_rate the "
        "average output lost per unit time; period.lost the output lost over the period from new.")
    return out


def _summary_only(out: dict) -> dict:
    """analyse rbd's summary_only answer (#265): the headline figures without
    the curves, full importance tables and route details."""
    head = ("rbd_id", "name", "url", "placeholders", "warning")
    lean: dict[str, Any] = {k: out[k] for k in head if k in out}
    lean.update({k: out[k] for k in _SUMMARY_KEYS if k in out})
    if isinstance(out.get("safety"), dict):
        lean["safety"] = {k: out["safety"][k] for k in _SUMMARY_SAFETY if k in out["safety"]}
    if isinstance(out.get("common_cause"), dict):
        lean["common_cause"] = {k: v for k, v in out["common_cause"].items() if k != "note"}
    if isinstance(out.get("ccf"), dict):  # non-repairable common cause
        lean["ccf"] = {k: v for k, v in out["ccf"].items()
                       if k not in ("curve_without", "curve_omitted")}
    if isinstance(out.get("exact"), dict):
        lean["exact"] = {k: out["exact"][k] for k in _SUMMARY_EXACT if k in out["exact"]}
    if isinstance(out.get("costs"), dict):
        lean["costs"] = {k: out["costs"][k] for k in _SUMMARY_COSTS if k in out["costs"]}
    if isinstance(out.get("confidence"), dict):
        lean["confidence"] = {k: out["confidence"].get(k) for k in ("level", "mttf", "b_life")}
    if isinstance(out.get("simulation"), dict):
        lean["simulation"] = {k: v for k, v in out["simulation"].items() if k in ("available", "state", "code",
                                                                                 "job_id")}
    if isinstance(out.get("production"), dict):
        lean["production"] = {k: v for k, v in out["production"].items() if k != "levels"}
    top = _top_importance(out)
    if top:
        lean["top_importance"] = top
    lean["summary_only"] = ("Headline figures only: call analyse rbd again without summary_only for the "
                            "curves, the full importance tables, cut sets and how each figure was computed.")
    return lean


class BlockState(BaseModel):
    failed: Optional[bool] = Field(None, description=(
        "Non-repairable: true if the block has failed (it stays failed)."))
    down: Optional[bool] = Field(None, description="True: the block is down now (in a repair).")
    since: Optional[float] = Field(None, ge=0, description=(
        "With down: how long it has been down so far (diagram unit; 0 = just failed)."))
    age: Optional[float] = Field(None, ge=0, description=(
        "A running block: time since it was new or last renewed (diagram unit)."))
    level: Optional[float] = Field(None, description="A wear block: its measured wear now (its reading's unit).")
    count: Optional[float] = Field(None, ge=0, description=(
        "A two-clock block in a phased mission: its second clock's count now (starts, landings), beside age in "
        "hours; it starts the mission at age + k x count."))
    joint: Optional[dict] = Field(None, description=(
        "Repairable: the unit in service now as one unit of a condition and life model, {saved_model_id, "
        "joint_unit: {id} | {age, readings, covariates}}, no age with it; the block's own model is the "
        "replacements' life."))
    stress_so_far: Optional[dict[str, Union[float, str]]] = Field(None, description=(
        "A phased mission, with age: the covariate values the block ran at before it, keyed as a phase's "
        "block_values (e.g. {temp_C: 75}); default the first phase's."))


def _repair_availability(db, user: dict, rbd, owners: list, repair_times, period) -> dict[str, Any]:
    """analyse rbd with_repairs: the availability of any diagram with every block repaired
    (backend/services/rbd_requests.py, the same answer as the app's)."""
    from backend.services.rbd_requests import repair_availability_payload as repair_payload
    from backend.services import rbd_repair_availability as rra
    from backend.services.access import PERSONAL, AccessCtx

    uid = user["uid"]
    actx = AccessCtx(user=user, uid=uid, workspace=PERSONAL, write_owner=uid, read_owners=_auth._owners(uid),
                     list_owners=uid, share_fallback=False)
    try:
        out = repair_payload(db, actx, rbd.graph or {}, rbd, owners, repairs=repair_times, period=period)
    except (AnalysisError, rra.RepairTimeError) as exc:
        raise ToolError(str(exc)) from None
    return {"rbd_id": rbd.id, "name": rbd.name, "url": _url(f"/systems/b/{rbd.id}"), **out}


def _first_failure_answer(db, user: dict, rbd, graph: dict, owners: list, head: dict, *, times, t_max,
                          current_state, simulate, target_reliability, evaluate_at, confidence, b_lives,
                          summary_only) -> dict[str, Any]:
    """analyse rbd first_failure: a repairable diagram's time to its first system failure
    (backend/services/rbd_requests.py first_failure_payload, the same answer and the same Pro gate as the app's)."""
    from backend.services.rbd_requests import first_failure_payload
    from backend.services.access import PERSONAL, AccessCtx

    uid = user["uid"]
    actx = AccessCtx(user=user, uid=uid, workspace=PERSONAL, write_owner=uid, read_owners=_auth._owners(uid),
                     list_owners=uid, share_fallback=False)
    state = ({nid: v.model_dump(exclude_none=True) for nid, v in current_state.items()} if current_state else None)
    band = ({"level": confidence, "b_lives": b_lives, "times": [t for t in times or [] if t > 0][:8] or None}
            if confidence is not None else None)
    # Over MCP the simulation is asked for by calling (Free gets the quick one only with MCP_FREE_QUICK_SIMS).
    status, payload = first_failure_payload(
        db, actx, graph, rbd, owners, t_max=t_max, band=band, current_state=state,
        target_reliability=target_reliability, evaluate_at=evaluate_at, at_times=list(times) if times else None,
        simulate=simulate, quick=simulate is not False, surface="mcp")
    if status != 200:
        plan = user.get("mcp_plan", "pro")
        if payload.get("code") == "pro_required" and plan != "pro":
            _soft_refusal("pro_only")
        return {**head, "kind": "first_failure", "available": False, "code": payload.get("code"),
                "needs_simulation": bool(payload.get("needs_simulation")), "reason": payload.get("reason"),
                "message": (_simulation_message(plan) if payload.get("code") == "pro_required" and plan != "pro"
                            else payload.get("detail"))}
    out = {**head, "available": True, **_reliability_summary(payload, graph, times), "kind": "first_failure",
           "first_failure": payload.get("first_failure")}
    if payload.get("simulation"):
        out["simulation"] = payload["simulation"]
    if payload.get("warnings"):
        out["warnings"] = list(dict.fromkeys([*(head.get("warnings") or []), *payload["warnings"]]))
    if not summary_only:
        return out
    return {**_summary_only(out), "kind": "first_failure", "first_failure": out["first_failure"]}


def analyze_rbd(
    ctx: Context,
    rbd_id: Annotated[str, Field(description="An RBD id from list kind rbds or change rbd_create.")],
    times: Annotated[Optional[list[float]], Field(max_length=200, description=(
        "Repairable: times (diagram unit) to read the availability at, each exact (no simulation), in "
        "exact.at_times: A(t), the mean availability over 0 to t, and the expected failures and downtime by t. "
        "Non-repairable: times (diagram unit) to report system reliability at, each evaluated exactly, in "
        "reliability_at. They don't change `curve`, which is always ~21 points over an automatic axis (sized to "
        "the system; t_max sets its end): to read the curve at given times, pass them here."))] = None,
    t_max: Annotated[Optional[float], Field(description=(
        "Non-repairable: end of the time axis (default sized to the system; with current_state, to its "
        "remaining life). Repairable: the window and simulated horizon (default long enough to settle; with "
        "current_state, sized to the blocks' remaining life)."))] = None,
    conditional_age: Annotated[Optional[float], Field(description=(
        "Non-repairable: condition on the system having already survived to this age."))] = None,
    recompute: Annotated[bool, Field(description=(
        "Repairable: re-run the simulation even when a saved result matches (paid feature)."))] = False,
    simulate: Annotated[Optional[bool], Field(description=(
        "Repairable: the Monte-Carlo simulation (Pro), for distributions, P(no outage), "
        "percentiles and criticality. Omitted: only where a figure needs it — when every figure from new is "
        "exact or numerical, none runs (a matching saved one is still served) and simulation.on_request says "
        "so. true = run it; false = the exact figures only. Ignored without entitlement: the exact figures "
        "come anyway."))] = None,
    current_state: Annotated[Optional[dict[str, BlockState]], Field(description=(
        "Blocks' states now, keyed by node id; blocks left out are new. Repairable: {down: true, since: "
        "<time into the repair>} or {age: <time since new>}; the figures then run from now over t_max "
        "(e.g. the next 720 hours); with the simulation, next_failure gives the time to the next system "
        "failure from now (its mean is mean_residual_life) and the blocks that cause it. Never replaces the "
        "saved from-new result. Non-repairable: {failed: "
        "true} or {age: <time it has run>} on component blocks; the reliability curve, MTTF, B-lives and "
        "design life are then the remaining life from now (mean_residual_life: exact)."))] = None,
    compute_exact: Annotated[bool, Field(description=(
        f"Repairable diagrams over {rbd_analysis.EXACT_AUTO_MAX_BLOCKS} blocks: compute the exact figures "
        "over time anyway (from several seconds to a minute or so)."))] = False,
    target_reliability: Annotated[Optional[float], Field(gt=0, lt=1, description=(
        "Non-repairable: the design life at this reliability, e.g. 0.9 — the time the system reliability "
        "falls to it (from now with current_state)."))] = None,
    evaluate_at: Annotated[Optional[float], Field(gt=0, description=(
        "Non-repairable: the time (diagram unit) to rank importance at, e.g. the mission the user asks about. "
        "Default: where the system reliability falls to 90% (importance.time_basis says which). The ranking "
        "can change with time."))] = None,
    confidence: Annotated[Optional[float], Field(ge=0.5, lt=1, description=(
        "Non-repairable: also give confidence intervals at this level (e.g. 0.9) on the MTTF, B-lives and "
        "design life, from the parameter uncertainty of blocks that use saved fitted models; with `times` "
        "(up to 8) also on the reliability at each, and with b_lives on each of those B-lives — all from one "
        "run of draws (confidence.targets)."))] = None,
    b_lives: Annotated[Optional[list[float]], Field(max_length=8, description=(
        "Non-repairable, with confidence: the B-lives to give intervals on, as percent failed (e.g. [1, 10, "
        "50] for B1, B10, B50), each with its point value."))] = None,
    include_curves: Annotated[bool, Field(description=(
        "Non-repairable with common-cause groups: also return ccf.curve_without, the system reliability without "
        "the groups at the times of `curve`. Off by default to keep the answer small."))] = False,
    discount_rate: Annotated[Optional[float], Field(ge=0, le=100, description=(
        "Repairable with costs: price costs.total_cost as a present value at this percent a year (7 = 7%; 0 = "
        "undiscounted) instead of the diagram's own discount rate. Nothing is saved or re-run."))] = None,
    summary_only: Annotated[bool, Field(description=(
        "Only the headline figures: availability (or reliability_at), MTTF or mean up/down time, PFDavg and SIL, "
        "B-lives, the top blocks by importance, costs' totals and the warnings — no curves, full importance "
        "tables or how each figure was computed. For a quick answer, or a big repairable diagram."))] = False,
    with_repairs: Annotated[bool, Field(description=(
        "Any diagram, non-repairable included (a mission's, one built from the tree): instead, its availability "
        "with every block repaired after it fails, in the long run and over `period`, with the blocks that "
        "drive the downtime. Each block's mean time to repair comes from repair_times, else its own repair "
        "model, the diagram's outage history or its position's maintainability prediction (repairs[].source "
        "says which); a block with none is listed in needs and nothing is worked out. Exact, free."))] = False,
    repair_times: Annotated[Optional[dict[str, float]], Field(description=(
        "With with_repairs: {node id: mean time to repair}, in hours where the diagram's clock is a time "
        "(else its unit), e.g. {\"cv-02\": 12}. Overrides the other sources."))] = None,
    period: Annotated[Optional[float], Field(gt=0, description=(
        "With with_repairs: the period (diagram unit) for the availability and downtime over it. Default: the "
        "mission's length where the diagram has phases, else a year."))] = None,
    first_failure: Annotated[bool, Field(description=(
        "Repairable: instead of availability, the reliability: the time to the first system failure (repairs "
        "of redundant blocks before it count), from new or from current_state, in the non-repairable shape "
        "(curve, mttf = mean time to first failure, b_life, reliability_at `times`, design_life with "
        "target_reliability, confidence). first_failure.method: series or markov (exact, free) or simulated "
        "(Pro)."))] = False,
) -> dict[str, Any]:
    """Analyse a saved diagram. Non-repairable: the reliability curve (~21 points; `times` for
    exact values), MTTF, B-lives, importance and cut sets; current_state for the remaining life from now,
    target_reliability for the design life, confidence for intervals from fitted blocks. Repairable, on every plan:
    exact or numerical long-run availability, mean up/down time and failure frequency, and in `exact` A(t), the
    mission availability and the window's expected failures, outages, downtime and cost, from new or from
    current_state over t_max; safety functions add PFDavg and SIL, priced diagrams costs, capacities the
    production availability, phases the mission, a network its terminals' reliability. The Monte-Carlo simulation
    (spread, criticality; from now the next failure) is Pro and runs only where a figure needs it unless
    simulate=true; without it, relay simulation's message and offer export_python. With simulate=false a
    simulation-only diagram returns available=false, needs_simulation=true, code 'needs_simulation' and the
    reason: call again with simulate=true (Pro) or offer export_python. A long run returns a job_id (get kind
    job). summary_only: headline figures only. with_repairs: any diagram's availability with each block repaired
    (repairs, needs, drivers, answer). guide topic rbd_analysis has more."""
    from backend.services.rbd_requests import availability_payload
    from backend.services.access import PERSONAL, AccessCtx

    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    rbd = _get_rbd(db, uid, rbd_id)
    graph = rbd.graph or {}
    owners = [*_auth._owners(uid), rbd.owner_id]
    if t_max is not None and (not np.isfinite(t_max) or t_max <= 0):
        raise ToolError(f"t_max must be a positive time in the diagram's unit; got {t_max:g}. Omit it for the "
                        "automatic axis.")
    for t in times or []:
        if not np.isfinite(t) or t < 0:
            raise ToolError(f"times must be finite and ≥ 0 (in the diagram's unit); got {t:g}.")
    if conditional_age is not None and (not np.isfinite(conditional_age) or conditional_age < 0):
        raise ToolError(f"conditional_age must be finite and ≥ 0; got {conditional_age:g}.")
    if graph.get("repairable") and conditional_age is not None:
        raise ToolError("conditional_age applies to non-repairable diagrams; this one is repairable "
                        "(analysed for availability). Drop it — t_max sets the window (and the simulated "
                        "horizon); current_state starts it from now.")
    if first_failure and not graph.get("repairable"):
        raise ToolError("first_failure is for repairable diagrams; a non-repairable diagram's reliability already "
                        "is the time to its first failure. Drop it.")
    if graph.get("repairable") and not first_failure and (target_reliability is not None or confidence is not None
                                                          or evaluate_at is not None):
        raise ToolError("target_reliability, confidence and evaluate_at apply to non-repairable diagrams; this "
                        "one is repairable (analysed for availability).")
    if discount_rate is not None and not graph.get("repairable"):
        raise ToolError("discount_rate prices a repairable diagram's total cost of ownership; this diagram is "
                        "non-repairable (analysed for reliability) and has no costs.")
    if current_state and conditional_age and not graph.get("repairable"):
        raise ToolError("Give either conditional_age (the whole system's age) or current_state (each block's "
                        "state now), not both.")
    if with_repairs:
        return _repair_availability(db, user, rbd, owners, repair_times, period)
    if repair_times or period is not None:
        raise ToolError("repair_times and period go with with_repairs=true (the availability with repairs).")
    if first_failure and (with_repairs or discount_rate is not None):
        raise ToolError("first_failure gives the time to the first system failure; with_repairs and discount_rate "
                        "belong to the availability. Drop them.")
    placeholders = rbd_graph.placeholder_labels(graph)
    head = {"rbd_id": rbd.id, "name": rbd.name, "url": _url(f"/systems/b/{rbd.id}")}
    if placeholders:
        head["placeholders"] = placeholders
        head["warning"] = "Some blocks use placeholder (guessed) models — results are illustrative until replaced."
    # Modelling warnings the analysis can't catch (e.g. a saved model fitted in
    # another time unit) — the same ones change rbd_create and the app's Validate show.
    design = rbd_analysis.design_warnings(graph)
    if design:
        head["warnings"] = design
    # Blocks fitted in another unit of the same kind, converted to the diagram's before the analysis.
    converted = rbd_analysis.unit_conversions(graph)
    if converted:
        head["unit_conversions"] = [c["note"] for c in converted]

    if rbd_network.is_network(graph):  # #160: two-terminal reliability of an undirected network
        if (conditional_age is not None or current_state or target_reliability is not None or confidence is not None
                or evaluate_at is not None):
            raise ToolError("conditional_age, current_state, target_reliability, confidence and evaluate_at apply "
                            "to block diagrams; this one is a network (its terminals' connection reliability). Drop them.")
        result = rbd_network.analyze_for_owner(db, graph, owners, t_max=t_max, at_times=times)
        out = {**head, "available": True, **rbd_network.agent_summary(result)}
        if summary_only:
            out.pop("curve", None)
            out["importance"] = out["importance"][:_TOP_BLOCKS]
        return out
    try:
        if graph.get("repairable") and first_failure:
            return _first_failure_answer(db, user, rbd, graph, owners, head, times=times, t_max=t_max,
                                         current_state=current_state, simulate=simulate,
                                         target_reliability=target_reliability, evaluate_at=evaluate_at,
                                         confidence=confidence, b_lives=b_lives, summary_only=summary_only)
        if graph.get("repairable"):
            actx = AccessCtx(user=user, uid=uid, workspace=PERSONAL, write_owner=uid,
                             read_owners=_auth._owners(uid), list_owners=uid, share_fallback=False)
            state = ({nid: v.model_dump(exclude_none=True) for nid, v in current_state.items()}
                     if current_state else None)
            plan = user.get("mcp_plan", "pro")
            # quick=True: where the plan allows only quick runs (Free with
            # MCP_FREE_QUICK_SIMS on; off in production), an agent can't click
            # "Run quick simulation", so asking for the simulation is the click.
            # Entitled users get full runs.
            # simulate omitted (#262): only where a figure needs it.
            asked = bool(simulate or recompute)
            status, payload = availability_payload(db, actx, graph, t_max, rbd, recompute, owners,
                                                   simulate=True if asked else simulate, current_state=state,
                                                   exact=compute_exact, quick=asked, surface="mcp",
                                                   auto=simulate is None, at_times=list(times) if times else None)
            pending = None
            if status == 202:
                # Queued on the calculation service: wait a little, then hand
                # back a job id (the exact figures come now either way).
                job = _await_job(db, payload["job"]["job_id"], config.MCP_JOB_WAIT_S)
                if job is None:
                    raise ToolError("The simulation job was lost. Run analyse rbd again.")
                if job.get("status") == "failed":
                    raise ToolError(job.get("error") or rbd_jobs_service.FAILED_ERROR)
                if job.get("status") == "done":
                    payload = rbd_jobs_service.view(db, job, billing_service.premium_compute_allowed(db, user))[
                        "result"]
                else:
                    pending = _job_pending(db, job)
                status = 200
            if status == 503:
                raise ToolError(payload.get("detail") or rbd_jobs_service.QUEUE_UNAVAILABLE)
            if status != 200:
                # A simulation-only diagram, without entitlement: nothing to give.
                if plan != "pro":
                    _soft_refusal("pro_only")
                message = _simulation_message(plan) if plan != "pro" else payload.get("detail")
                return {**head, "kind": "repairable", "available": False, "code": payload.get("code"),
                        "message": message}
            if pending is not None and not availability_answer.has_figures(payload):
                # Simulation-only diagram: nothing to show until the job is done.
                return {**head, "kind": "repairable", "available": False, **pending}
            if discount_rate is not None and payload.get("costs"):
                payload = {**payload, "costs": rbd_costs.with_discount(
                    payload["costs"], graph, discount_rate,
                    lambda mid: models_service.get_live_model(db, mid, owners))}
            out = {**head, "available": True, **_availability_summary(payload)}
            sim_status = payload.get("simulation_status") or {}
            sim_state = sim_status.get("state")
            on_request = bool(sim_status.get("on_request")) and not payload.get("has_simulation")
            if pending is not None:
                out["simulation"] = {"available": False, "state": pending["status"], **pending}
            elif on_request:
                # Every figure is exact (#262): no simulation ran; say how to ask.
                lead = ("Every figure here is exact or numerical, so no simulation was run: it would add only the "
                        "spread (percentiles, P(no outage), criticality). Call analyse rbd with "
                        "simulate=true for it.")
                out["simulation"] = {"available": False, "state": sim_state, "on_request": True, "message": lead}
                if sim_state == "pro_required":
                    out["simulation"].update(code="pro_required", message=lead + " " + (
                        _simulation_message(plan) if plan != "pro" else (sim_status.get("message") or "")).strip())
            elif sim_state == "pro_required" and (asked or simulate is None):
                out["simulation"] = {
                    "available": False, "code": "pro_required",
                    "message": (_simulation_message(plan) if plan != "pro"
                                else (payload.get("simulation_status") or {}).get("message")),
                }
            else:
                out["simulation"] = {"available": bool(payload.get("has_simulation")), "state": sim_state}
            produced = None if current_state else _production_answer(db, graph, owners, t_max)
            if produced is not None:
                out["production"] = produced
            done = availability_answer.finish(out, payload)
            return _summary_only(done) if summary_only else done

        state = ({nid: v.model_dump(exclude_none=True) for nid, v in current_state.items()}
                 if current_state else None)
        from backend.services import rbd_standby

        # A standby block set to be simulated (no exact reliability): Pro, like every simulation.
        entitled = billing_service.premium_compute_allowed(db, user)
        try:
            with rbd_standby.simulation("run" if entitled else None):
                result = rbds_service.analyze_graph(
                    db, graph, owners, t_max=t_max, conditional_age=conditional_age,
                    at_times=times, current_state=state,
                    target_reliability=target_reliability, evaluate_at=evaluate_at,
                    band=({"level": confidence, "b_lives": b_lives,
                           "times": [t for t in times or [] if t > 0][:8] or None}
                          if confidence is not None else None))
        except rbd_standby.SimulationNeedsPro as exc:
            _soft_refusal("pro_only")
            reason = str(exc).split(" It's set to be simulated")[0]
            return {**head, "kind": "reliability", "available": False, "code": "pro_required",
                    "message": f"{reason} {rbd_standby.PRO_MESSAGE} Upgrade at {_billing_url()}."}
        out = {**head, "available": True, **_reliability_summary(result, graph, times, include_curves)}
        if result.get("simulated"):
            out["simulated"] = result["simulated"]
        produced = None if current_state else _production_answer(db, graph, owners, times[-1] if times else None)
        if produced is not None:
            out["production"] = produced
        if result.get("warnings"):
            # RePyability's common-cause warnings, and why the MTTF is missing (#210).
            out["warnings"] = list(dict.fromkeys([*(head.get("warnings") or []), *result["warnings"]]))
        if rbd_phases.has_phases(graph):  # #160: the phased mission, alongside
            try:
                # From the blocks' ages now, like the rest of the answer (as of now). Simulated
                # (standby without constant rates) for Pro only, like every simulation.
                with rbd_standby.simulation("run" if entitled else None):
                    out["phased_mission"] = rbd_phases.agent_summary(
                        rbd_phases.analyze_for_owner(db, graph, owners, current_state=state))
            except rbd_standby.SimulationNeedsPro as exc:
                out["phased_mission"] = _mission_pro(exc)
            except AnalysisError as exc:
                out["phased_mission"] = {"available": False, "message": str(exc)}
        return _summary_only(out) if summary_only else out
    except (ToolError, *_USER_ERRORS, models_service.ModelNotFound, fitting.ModelNotFound,
            rbds_service.RbdNotFound):
        raise
    except Exception as exc:
        # Never a bare "Error executing tool" (e.g. an IndexError from a
        # malformed saved diagram): say what failed and what to check.
        logger.exception("analyse rbd failed for %s", rbd.id)
        raise ToolError(f"Reliafy couldn't analyse “{rbd.name}” ({type(exc).__name__}). Check its structure "
                        "with get kind rbd: exactly one input and one output node, every block on a path between "
                        "them, and a non-repairable model on every block.") from exc
