"""RBDs: sensitivity, importance measures, allocating targets and optimising maintenance intervals.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
from typing import Annotated, Any, Literal, Optional

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend import config
from backend.services import billing as billing_service
from backend.services import rbd_jobs as rbd_jobs_service
from backend.services.rbd_analysis import AnalysisError

from backend.mcp.context import _db, _url
from backend.mcp.plans import _simulation_message, _soft_refusal

from backend.mcp.actions._shared import _await_job, _job_pending
from backend.mcp.actions.rbd_design import _intervals_hint
from backend.mcp.actions.rbd_shapes import _get_rbd
from backend.mcp import auth as _auth


# What a lever row carries in analyse rbd_sensitivity's answer (the app's row has more).
_SENSITIVITY_ROW_KEYS = ("rank", "id", "block", "name", "lever", "change", "value", "shown_value", "shown_to",
                         "effect_basis", "cost_to_change", "benefit_per_cost", "per_unit_cost", "plain",
                         "interval", "distinguishable", "unranked", "limit", "limited", "running")


def _sensitivity_summary(payload: dict, limit: int) -> dict:
    """analyse rbd_sensitivity's answer: the ranked levers with plain-words effects,
    availability effects in percentage points, and the basis."""
    status = payload.get("status")
    out: dict[str, Any] = {k: payload.get(k) for k in ("basis", "basis_reason", "unit") if k in payload}
    if status != "ok":
        return {**out, "available": False, "code": status, "message": payload.get("message")}

    def said(row: dict) -> dict:
        r = {k: row.get(k) for k in _SENSITIVITY_ROW_KEYS if row.get(k) is not None}
        effect = row.get("effect") or {}
        if effect.get("availability") is not None:
            r["availability_points"] = effect["availability"] * 100.0
        if effect.get("cost_rate") is not None:
            r["cost_rate_change"] = effect["cost_rate"]
        d = row.get("derivative") or {}
        r["derivative"] = {k: v for k, v in d.items() if v is not None}
        return r

    keep = ("of", "window", "step", "rank_by", "order", "availability", "cost_rate", "priced", "derivative_basis",
            "t_simulation", "n_simulations", "common_random_numbers", "pinned", "notes", "top")
    out.update({k: payload[k] for k in keep if payload.get(k) not in (None, [], {})})
    out["available"] = True
    out["levers"] = [said(row) for row in (payload.get("levers") or [])[:limit]]
    # Blocks that are alike, moved all at once: beside the ranking of one lever at a time.
    if payload.get("together"):
        out["together"] = [said(row) for row in payload["together"][:limit]]
    out["n_levers"] = len(payload.get("levers") or [])
    out["units_note"] = ("availability_points is the change in availability in percentage points; cost_rate_change "
                         "the change in running cost per unit of the diagram's time unit; derivative is "
                         "RePyability's, per unit of the raw parameter `lever` (for a mean lever, the "
                         "distribution's scale parameter).")
    return out


def _thin(values: list, every: int) -> list:
    return values[::every] if isinstance(values, list) else values


def _measure_summary(payload: dict) -> dict:
    """A measure's answer for an agent: the plain answer first, its figures
    (curves thinned to about 11 points), the basis and notes."""
    status = payload.get("status")
    keep = {k: payload.get(k) for k in ("measure", "question", "unit", "basis", "basis_reason") if k in payload}
    if status != "ok":
        return {**keep, "available": False, "code": status, "message": payload.get("message"),
                **({"fixed_blocks": payload["fixed"]} if payload.get("fixed") else {})}
    out: dict[str, Any] = {**keep, "available": True, "answer": payload.get("answer")}
    measure = payload.get("measure")
    every = 6
    if measure in ("over_time", "rate"):
        out["time"] = _thin(payload.get("time") or [], every)
        out["series"] = [{**{k: v for k, v in s.items() if k != "values"},
                          "values": _thin(s.get("values") or [], every)} for s in payload.get("series") or []]
        out["series_note"] = ("over_time: each block's Birnbaum importance (the probability the system works only "
                              "while it does) at each time; rate: each block's part in the availability's rate of "
                              "change per unit time (negative pulls it down).")
    for key in ("leaders", "group_by", "shares", "levers", "pairs", "rate", "jumps", "causes", "causes_window",
                "causes_basis", "causes_note", "fastest_fall", "pulling_down", "horizon", "level", "method",
                "availability", "at_times", "inputs", "fixed", "variance", "n_draws", "n_draws_sobol",
                "n_draws_over_time", "window", "pinned", "notes", "repyability_version"):
        if payload.get(key) not in (None, [], {}):
            out[key] = payload[key]
    if measure == "rate" and "rate" in out:
        out["rate"] = _thin(out["rate"], every)
    if measure == "uncertainty":
        out["shares_note"] = ("Each uncertain input's share of the long-run availability's variance: first_order "
                              "(the delta method's part, or Sobol's first-order index) and total (Sobol's, counting "
                              "interactions). Inputs are the blocks whose saved fitted model is drawn; blocks "
                              "sharing a saved model are one input. fixed lists the blocks kept fixed and why.")
    return out


def _measure_answer(db, user: dict, actx, graph: dict, rbd, owners: list, **raw) -> dict:
    """analyse rbd_sensitivity's other measures (#225): computed (or queued and
    awaited) as the app's What to improve tabs."""
    from backend.services.rbd_requests import measures_payload

    try:
        status, payload = measures_payload(db, actx, graph, rbd, owners, **raw)
    except AnalysisError as exc:
        raise ToolError(str(exc)) from None
    if status == 503:
        raise ToolError(payload.get("detail") or rbd_jobs_service.QUEUE_UNAVAILABLE)
    if status == 202:
        job = _await_job(db, payload["job"]["job_id"], config.MCP_JOB_WAIT_S)
        if job is None:
            raise ToolError("The calculation was lost. Run analyse rbd_sensitivity again.")
        if job.get("status") == "failed":
            raise ToolError(job.get("error") or rbd_jobs_service.FAILED_ERROR)
        if job.get("status") != "done":
            return {"available": False, "measure": raw.get("measure"), **_job_pending(db, job),
                    "note": "The measure is running on Reliafy's calculation service. Call get kind job with this "
                            "job_id in a few seconds for it."}
        payload = job.get("result") or {}
    if payload.get("status") == "pro_required" and user.get("mcp_plan", "pro") != "pro":
        _soft_refusal("pro_only")
    return _measure_summary(payload)


def allocate_targets(
    ctx: Context,
    rbd_id: Annotated[str, Field(description="An RBD id from list kind rbds.")],
    target: Annotated[float, Field(gt=0, lt=1, description=(
        "The system target: a reliability at t for a non-repairable diagram (e.g. 0.95), a long-run availability "
        "for a repairable one (e.g. 0.995)."))],
    method: Annotated[Optional[Literal["equal", "simple", "minimum_effort", "improvement", "cost_based",
                                       "availability", "mttf_mttr"]], Field(description=(
        "Non-repairable: equal (every block the same reliability; a first cut), simple (the smallest change from "
        "50/50 by the diagram's structure alone, weighted; no component data), minimum_effort (series systems "
        "only: raise the weakest blocks to one common level, the least total effort), improvement (cut every free "
        "block's unreliability by one factor, keeping their ratios; with fixed blocks) or cost_based (the cheapest "
        "way by Mettas's cost function, from each block's max and feasibility; any structure — the default). "
        "Repairable: availability (each block's availability, and the MTTF or MTTR that gives it; the default) or "
        "mttf_mttr (the cheapest MTTF and MTTR pair per block)."))] = None,
    t: Annotated[Optional[float], Field(gt=0, description=(
        "Non-repairable: the mission time (diagram unit) the target reliability is for. Required there, except for "
        "equal and simple, which read the structure alone (no block models needed)."))] = None,
    availability_method: Annotated[Optional[Literal["cost_based", "improvement", "minimum_effort", "equal"]],
                                   Field(description=(
        "method=availability: how to apportion it (default cost_based)."))] = None,
    levers: Annotated[Optional[Literal["both", "mttf", "mttr"]], Field(description=(
        "method=mttf_mttr: change both (default), only the MTTFs (reliability) or only the MTTRs "
        "(maintainability)."))] = None,
    fixed: Annotated[Optional[list[str]], Field(description=(
        "Block ids that keep what they have now (improvement, cost_based, availability, mttf_mttr)."))] = None,
    weights: Annotated[Optional[dict[str, float]], Field(description=(
        "simple or improvement (and availability with improvement): a weight per block id, default 1; a larger "
        "weight changes a block more, 0 leaves it."))] = None,
    maximum: Annotated[Optional[dict[str, float]], Field(description=(
        "cost_based (and availability with cost_based): the most each block's reliability (or availability) can "
        "reach, per block id; default approaching 1."))] = None,
    feasibility: Annotated[Optional[dict[str, float]], Field(description=(
        "cost_based: how easily each block improves, in [0, 1), default 0.5; higher is easier (cheaper)."))] = None,
    max_mttf: Annotated[Optional[dict[str, float]], Field(description=(
        "mttf_mttr: the longest MTTF each block can reach (diagram unit)."))] = None,
    min_mttr: Annotated[Optional[dict[str, float]], Field(description=(
        "mttf_mttr: the shortest MTTR each block can reach (diagram unit)."))] = None,
    mttf_feasibility: Annotated[Optional[dict[str, float]], Field(description=(
        "mttf_mttr: how easily each block's MTTF rises, in [0, 1), default 0.5."))] = None,
    mttr_feasibility: Annotated[Optional[dict[str, float]], Field(description=(
        "mttf_mttr: how easily each block's MTTR falls, in [0, 1), default 0.5."))] = None,
) -> dict[str, Any]:
    """What each block needs for the system to meet a target (a reliability at t, or a
    repairable diagram's availability with the MTTF / MTTR that give it), against what it has now, by method.
    An unreachable target returns reached=false with the reachable range. Exact and free."""
    from backend.services import rbd_allocation

    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    rbd = _get_rbd(db, uid, rbd_id)
    graph = rbd.graph or {}
    owners = [*_auth._owners(uid), rbd.owner_id]
    repairable = bool(graph.get("repairable"))
    chosen = method or ("availability" if repairable else "cost_based")
    if repairable and chosen not in rbd_allocation.REPAIRABLE_METHODS:
        raise ToolError(f"This diagram is repairable: use method availability or mttf_mttr, not {chosen}.")
    if not repairable and chosen not in rbd_allocation.NONREPAIRABLE_METHODS:
        raise ToolError(f"This diagram is non-repairable: {chosen} applies to repairable diagrams. Use equal, "
                        "simple, minimum_effort, improvement or cost_based.")
    options = {k: v for k, v in {
        "fixed": fixed, "weights": weights, "max": maximum, "feasibility": feasibility,
        "availability_method": availability_method, "levers": levers, "max_mttf": max_mttf,
        "min_mttr": min_mttr, "mttf_feasibility": mttf_feasibility, "mttr_feasibility": mttr_feasibility,
    }.items() if v is not None}
    head = {"rbd_id": rbd.id, "name": rbd.name, "url": _url(f"/systems/b/{rbd.id}"), "method": chosen,
            "target": target}
    try:
        res = rbd_allocation.allocate_for_owner(db, graph, owners, target, chosen, t=t, options=options)
    except rbd_allocation.AllocationError as exc:
        if exc.reachable is not None:
            return {**head, "reached": False, "message": str(exc), "reachable": exc.reachable}
        raise ToolError(str(exc)) from None
    out = {**head, "reached": True, "kind": res["kind"], "unit": res.get("unit") or None,
           "system": res["system"], "blocks": res["blocks"]}
    for key in ("t", "availability_method", "levers"):
        if res.get(key) is not None:
            out[key] = res[key]
    if res.get("notes"):
        out["notes"] = res["notes"]
    return out


def rbd_sensitivity(
    ctx: Context,
    rbd_id: Annotated[str, Field(description="A repairable RBD id from list kind rbds.")],
    window: Annotated[Optional[float], Field(gt=0, description=(
        "Rank by the mean availability over [0, window) from new (diagram unit) instead of the long run "
        "(availability only; up to 60 blocks). Slower: it runs as a job."))] = None,
    step: Annotated[Optional[float], Field(ge=0.01, le=0.9, description=(
        "How far each lever moves, as a fraction: 0.1 (default) = a 10% longer mean life, a 10% shorter "
        "mean repair time or test interval; counts (repair crews, standby units) always move by one."))] = None,
    rank_by: Annotated[Literal["availability", "cost"], Field(description=(
        "What the step should improve and the levers are ranked by: availability (default), or the running "
        "cost per unit time (priced diagrams)."))] = "availability",
    costs_to_change: Annotated[Optional[dict[str, float]], Field(description=(
        "The cost of making each lever's stated change, by lever id (from a previous answer's levers[].id): "
        "each gets its benefit per unit of cost; order='benefit_per_cost' ranks by it."))] = None,
    order: Annotated[Literal["benefit", "benefit_per_cost"], Field(description=(
        "benefit (default): rank by the step's benefit alone, whether or not a lever has a cost. "
        "benefit_per_cost: the levers in costs_to_change first, by benefit per unit spent, then the rest by "
        "benefit."))] = "benefit",
    simulate: Annotated[bool, Field(description=(
        "Where RePyability has no exact route (e.g. limited repair crews for wear-out lives), simulate the "
        "effects (Pro; a minute or two). False: say so instead."))] = True,
    limit: Annotated[int, Field(ge=1, le=200, description="How many ranked levers to return.")] = 15,
    lever_limits: Annotated[Optional[dict[str, dict[str, float]]], Field(description=(
        "measure='levers': how far each lever may go, by lever id (from levers[].id), as {min, max} in the "
        "values shown (shown_value: a mean repair time in the diagram's unit, a coverage as a fraction), e.g. "
        "{\"motor|repairability.mu\": {\"min\": 4}} = the motor's mean repair time can't go below 4. A step "
        "stops at the limit (limited: 'yours'), as it stops at a lever's own range (limited: 'range', e.g. a "
        "coverage of 1)."))] = None,
    measure: Annotated[Literal["levers", "over_time", "shares", "joint", "rate", "uncertainty"], Field(
        description=(
            "levers (default): the ranked steps. over_time: which blocks matter most, and when (each block's "
            "Birnbaum importance from new over `window`, or the analysis horizon). shares: where an all-round "
            "improvement pays off (each group's share of the gain from improving every lever by the same "
            "fraction; group_by). joint: which pairs are complements (improve together) or substitutes. rate: "
            "what's moving availability now (each block's part in dA/dt over time) and who causes the system's "
            "failures (Barlow-Proschan shares). uncertainty: whose parameter uncertainty widens the answer — "
            "the long-run availability's interval over draws of the blocks' saved fitted models and each "
            "input's share of its variance."))] = "levers",
    group_by: Annotated[Literal["block", "kind"], Field(description=(
        "measure='shares': by block, or by kind of lever (lives, repair times, proof tests, ...)."))] = "block",
    uncertainty_method: Annotated[Literal["delta", "sobol"], Field(description=(
        "measure='uncertainty': delta (default; free, quick: the delta method) or sobol (first-order and total "
        "Sobol indices from draws; Pro, a compute job)."))] = "delta",
    times: Annotated[Optional[list[float]], Field(max_length=6, description=(
        "measure='uncertainty': also the availability at these times from new, and the mean availability over "
        "[0, t] for each, with their intervals, all from one run (Pro, a compute job)."))] = None,
) -> dict[str, Any]:
    """What to improve first in a repairable diagram: every lever (each block's mean life,
    mean repair time and intervals, its coverage, one more crew) moved a step (default 10%) the way that helps,
    ranked by the gain in availability (or cost), in plain words; with costs_to_change and
    order='benefit_per_cost', by benefit per cost. Quote `top` with its basis (exact or numerical: free;
    simulation: Pro, with an interval). `together` has the blocks that are alike (32 units at one vote) moved all
    at once. measure gives over_time, shares, joint, rate or uncertainty, each with a plain answer first. May
    return a job_id."""
    from backend.services.rbd_requests import sensitivity_payload
    from backend.services.access import PERSONAL, AccessCtx

    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    rbd = _get_rbd(db, uid, rbd_id)
    graph = rbd.graph or {}
    head = {"rbd_id": rbd.id, "name": rbd.name, "url": _url(f"/systems/b/{rbd.id}")}
    if not graph.get("repairable"):
        raise ToolError(f"“{rbd.name}” is non-repairable (analysed for reliability). What to improve ranks a "
                        "repairable diagram's levers; analyse rbd's importance measures rank a non-repairable "
                        "one's blocks.")
    owners = [*_auth._owners(uid), rbd.owner_id]
    actx = AccessCtx(user=user, uid=uid, workspace=PERSONAL, write_owner=uid, read_owners=_auth._owners(uid),
                     list_owners=uid, share_fallback=False)
    if measure != "levers":
        return {**head, **_measure_answer(db, user, actx, graph, rbd, owners, measure=measure, window=window,
                                          group_by=group_by, method=uncertainty_method, times=times)}
    status, payload = sensitivity_payload(db, actx, graph, rbd, owners, window=window, step=step,
                                          rank_by=rank_by, costs=costs_to_change, order=order,
                                          simulate=simulate, limits=lever_limits)
    if status == 503:
        raise ToolError(payload.get("detail") or rbd_jobs_service.QUEUE_UNAVAILABLE)
    if status == 202:
        job = _await_job(db, payload["job"]["job_id"], config.MCP_JOB_WAIT_S)
        if job is None:
            raise ToolError("The calculation was lost. Run analyse rbd_sensitivity again.")
        if job.get("status") == "failed":
            raise ToolError(job.get("error") or rbd_jobs_service.FAILED_ERROR)
        if job.get("status") != "done":
            return {**head, "available": False, "basis": payload.get("basis"), **_job_pending(db, job),
                    "note": "What to improve is running on Reliafy's calculation service. Call get kind job with this "
                            "job_id in a few seconds for the ranked levers."}
        payload = job.get("result") or {}
    if payload.get("status") == "pro_required" and user.get("mcp_plan", "pro") != "pro":
        _soft_refusal("pro_only")
    return {**head, **_sensitivity_summary(payload, limit)}


# Maintenance and proof-test intervals chosen together (#172, #228).
_INTERVAL_FIGURES = ("cost_rate", "availability", "pfd_avg", "sil", "meets_target")


def _interval_figures(figures: Optional[dict]) -> Optional[dict]:
    if not figures:
        return None
    return {k: figures[k] for k in _INTERVAL_FIGURES if figures.get(k) is not None}


def _interval_ops(graph: dict, rows: list[dict]) -> list[dict]:
    """change rbd_edit ops that put a plan on the saved diagram (update_node
    replaces a whole schedule, so each carries the block's own with the new
    interval and first test)."""
    from backend.services import rbd_maintenance

    # Each task in its current shape: a running-hours one keeps its basis, the interval in its unit (#365).
    nodes = {n.get("id"): rbd_maintenance.with_task_basis(n.get("data") or {}) for n in graph.get("nodes") or []}
    ops = []
    for row in rows:
        if not row.get("changed") or row["id"] not in nodes:
            continue  # a unit of an n-identical block, or a block inside a sub-system (see the note)
        data = nodes.get(row["id"]) or {}
        if row.get("never"):
            ops.append({"op": "update_node", "id": row["id"], "clear": ["preventive"]})
            continue
        key = "preventive" if isinstance(data.get("preventive"), dict) else "inspection"
        spec = {k: v for k, v in (data.get(key) or {}).items() if v not in (None, "")}
        if isinstance(spec.get("duration"), dict):
            continue  # a duration model change rbd_edit can't carry: set in the app (see the note)
        spec["interval"] = row["interval"]
        if key == "inspection":
            if row.get("offset"):
                spec["offset"] = row["offset"]
            else:
                spec.pop("offset", None)
        ops.append({"op": "update_node", "id": row["id"], key: spec})
    return ops


def _intervals_summary(payload: dict, graph: Optional[dict] = None) -> dict:
    """analyse rbd_optimise_intervals' answer: the plan beside the diagram as
    drawn (and the best with every test together), per block, lean."""
    if payload.get("status") == "crews_limited":
        return {"available": False, "code": "crews_limited", "schedule": payload.get("schedule"),
                "crews": payload.get("crews"), "message": payload.get("message")
                + " Call again with assume_unlimited_crews=true (and simulate_with_crews=true to see the effect)."}
    rows = [{k: r.get(k) for k in ("id", "label", "interval_now", "interval", "never", "offset_now", "offset",
                                   "changed", "coverage", "full_test", "unit_words", "n", "inside") if k in r}
            for r in payload.get("blocks") or []]
    out: dict[str, Any] = {
        "available": True,
        **{k: payload.get(k) for k in ("schedule", "unit", "safety_function", "target", "basis", "stagger",
                                       "changed", "notes")},
        "blocks": rows,
        "plan": _interval_figures(payload.get("plan")),
        "as_drawn": _interval_figures(payload.get("current")),
    }
    if payload.get("run_to_failure"):
        out["run_to_failure"] = _interval_figures(payload["run_to_failure"])
    if payload.get("current_note"):
        out["as_drawn_note"] = payload["current_note"]
    together = payload.get("together")
    if together:
        out["tested_together"] = (
            {**_interval_figures(together), "blocks": [{k: r.get(k) for k in ("id", "interval")}
                                                       for r in together.get("blocks") or []]}
            if together.get("met") else {"met": False, "message": together.get("message")})
    if payload.get("allowed"):
        out["allowed"] = payload["allowed"]
    if payload.get("fixed"):
        # The blocks with this schedule left out of `blocks` (#257): kept as drawn.
        out["fixed_blocks"] = payload["fixed"]
    if payload.get("untested"):
        # What each partly-covering block's untested fraction costs in the plan (#323).
        out["untested"] = [{**{k: u.get(k) for k in ("id", "label", "coverage", "full_test", "pfd_cost",
                                                      "availability_cost", "cost_rate_change") if k in u},
                            "with_full_coverage": _interval_figures(u.get("with_full_coverage"))}
                           for u in payload["untested"]]
    for key in ("crews", "common_cause"):
        if payload.get(key):
            out[key] = payload[key]
    if graph is not None and payload.get("changed"):
        out["edit_rbd_ops"] = _interval_ops(graph, payload.get("blocks") or [])
        done = {op["id"] for op in out["edit_rbd_ops"]}
        left = [r for r in payload.get("blocks") or [] if r.get("changed") and r["id"] not in done]
        model = [r["label"] for r in left if not r.get("unit_of") and not r.get("inside")]
        notes = [f"{r['label']} is inside the sub-system {r['inside']}: set its interval in that diagram."
                 for r in left if r.get("inside")]
        if model:
            notes.append(f"{', '.join(model)}: the schedule's duration is a model, which change rbd_edit can't "
                         "carry — set the new interval in the app (Design tab → Apply to diagram).")
        if any(r.get("unit_of") and not r.get("inside") for r in left):
            notes.append("Units of one block tested at different times: the app's Design tab → Apply to diagram "
                         "draws them as separate blocks.")
        if notes:
            out["edit_rbd_note"] = " ".join(notes)
    return out


def _plan_with_crews(db, user: dict, actx, graph: dict, owners: list) -> dict:
    """The plan simulated with the diagram's own repair crews (the paid
    availability simulation of the diagram with the plan on it): what the
    waiting costs."""
    from backend.services.rbd_requests import availability_payload

    plan = user.get("mcp_plan", "pro")
    status, payload = availability_payload(db, actx, graph, None, None, False, owners, simulate=True, quick=True,
                                           surface="mcp")
    if status == 202:
        job = _await_job(db, payload["job"]["job_id"], config.MCP_JOB_WAIT_S)
        if job is None or job.get("status") == "failed":
            return {"available": False, "message": (job or {}).get("error") or rbd_jobs_service.FAILED_ERROR}
        if job.get("status") != "done":
            return {"available": False, **_job_pending(db, job),
                    "note": "The simulation with the crews is running: call get kind job with this job_id for the "
                            "diagram-with-the-plan's availability (and PFDavg) with the crews."}
        payload = rbd_jobs_service.view(db, job, billing_service.premium_compute_allowed(db, user))["result"]
        status = 200
    if status == 503:
        return {"available": False, "message": payload.get("detail") or rbd_jobs_service.QUEUE_UNAVAILABLE}
    if status != 200 or not payload.get("has_simulation"):
        if plan != "pro":
            _soft_refusal("pro_only")
        return {"available": False, "code": "pro_required",
                "message": _simulation_message(plan) if plan != "pro" else (
                    (payload.get("simulation_status") or {}).get("message") or payload.get("detail"))}
    precision = payload.get("precision") or {}
    out: dict[str, Any] = {
        "available": True, "basis": "simulation", "t_simulation": payload.get("t_simulation"),
        "n_simulations": payload.get("n_simulations"),
        "availability": precision.get("window_availability"),
        "availability_interval": [precision.get("lower"), precision.get("upper")],
    }
    long_run = payload.get("simulated_long_run") or {}
    if long_run.get("settled"):  # past its start, not the first weeks from new
        out["availability"] = long_run["availability"]
        out["availability_interval"] = [long_run["lower"], long_run["upper"]]
        out["availability_over"] = [long_run["from"], long_run["to"]]
    safety = payload.get("safety") or {}
    if safety.get("pfd_avg") is not None:
        out["pfd_avg"], out["sil"] = safety["pfd_avg"], safety.get("sil")
    costs = payload.get("costs") or {}
    if costs.get("cost_rate") is not None:
        out["cost_rate"], out["cost_rate_basis"] = costs["cost_rate"], costs.get("cost_rate_basis")
    return out


def optimise_maintenance_intervals(
    ctx: Context,
    rbd_id: Annotated[str, Field(description="A repairable RBD id from list kind rbds.")],
    schedule: Annotated[Optional[Literal["replacement", "proof_test"]], Field(description=(
        "replacement: the age-replacement intervals of blocks under age replacement; proof_test: the proof-test "
        "intervals of blocks with hidden failures. Default: whichever the diagram has."))] = None,
    blocks: Annotated[Optional[list[str]], Field(max_length=12, description=(
        "Block ids whose intervals to choose; default every block with that schedule."))] = None,
    min_availability: Annotated[Optional[float], Field(gt=0, lt=1, description=(
        "The cheapest intervals keeping the long-run availability at least this."))] = None,
    max_pfd: Annotated[Optional[float], Field(gt=0, lt=1, description=(
        "Safety function: the cheapest intervals keeping PFDavg at most this, e.g. 1e-3."))] = None,
    target_sil: Annotated[Optional[int], Field(ge=1, le=4, description=(
        "Safety function: the cheapest intervals reaching this SIL (PFDavg below the band's top)."))] = None,
    max_cost_rate: Annotated[Optional[float], Field(gt=0, description=(
        "The most available intervals costing at most this per unit time."))] = None,
    allowed_intervals: Annotated[Optional[list[float]], Field(max_length=8, description=(
        "proof_test: the intervals every block chooses from (diagram unit). Default a calendar: 1, 3, 6, 12, "
        "24, 36 and 48 months in the diagram's unit, plus each block's own interval."))] = None,
    stagger_tests: Annotated[bool, Field(description=(
        "proof_test: choose the first tests' times too (even shares of the interval): testing redundant "
        "channels apart finds a common-cause failure sooner. The best plan with all tests together comes back "
        "beside it."))] = False,
    assume_unlimited_crews: Annotated[bool, Field(description=(
        "Needed when the diagram has fewer repair crews than repair jobs: choose the intervals as if every "
        "repair started at once (the exact values can't include waiting for a crew)."))] = False,
    simulate_with_crews: Annotated[bool, Field(description=(
        "With limited crews: also simulate the diagram with the plan on it with its own crews, to show what "
        "the waiting costs in availability (and PFDavg). Pro, as analyse rbd's simulation."))] = False,
) -> dict[str, Any]:
    """Choose a repairable diagram's age-replacement or proof-test intervals
    together: the lowest cost, the cheapest meeting min_availability (safety function: max_pfd or target_sil), or
    the most available within max_cost_rate. Each block's interval now and in the plan, the plan's cost rate,
    availability (PFDavg, SIL) beside the diagram as drawn, and edit_rbd_ops to apply it with change rbd_edit. A refusal
    gives the ops that add what's missing. With limited crews: assume_unlimited_crews (and simulate_with_crews,
    Pro). May return a job_id."""
    from backend.services.rbd_requests import intervals_payload
    from backend.services import rbd_intervals
    from backend.services.access import PERSONAL, AccessCtx

    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    rbd = _get_rbd(db, uid, rbd_id)
    graph = rbd.graph or {}
    head = {"rbd_id": rbd.id, "name": rbd.name, "url": _url(f"/systems/b/{rbd.id}")}
    if not graph.get("repairable"):
        raise ToolError(f"“{rbd.name}” is non-repairable (analysed for reliability): maintenance and proof-test "
                        "intervals are chosen on a repairable diagram. For one component's replacement age use "
                        "analyse optimal_replacement; for its test interval, analyse failure_finding_interval.")
    owners = [*_auth._owners(uid), rbd.owner_id]
    actx = AccessCtx(user=user, uid=uid, workspace=PERSONAL, write_owner=uid, read_owners=_auth._owners(uid),
                     list_owners=uid, share_fallback=False)
    try:
        status, payload = intervals_payload(
            db, actx, graph, rbd, owners, schedule=schedule, blocks=blocks, min_availability=min_availability,
            max_cost_rate=max_cost_rate, max_pfd=max_pfd, target_sil=target_sil, allowed=allowed_intervals,
            stagger=stagger_tests, assume_unlimited_crews=assume_unlimited_crews)
    except AnalysisError as exc:
        # The change rbd_edit ops that supply what's missing, not the app's buttons (#265).
        raise ToolError(_intervals_hint(str(exc), graph)) from None
    if status == 503:
        raise ToolError(payload.get("detail") or rbd_jobs_service.QUEUE_UNAVAILABLE)
    if status == 202:
        job = _await_job(db, payload["job"]["job_id"], config.MCP_JOB_WAIT_S)
        if job is None:
            raise ToolError("The calculation was lost. Run analyse rbd_optimise_intervals again.")
        if job.get("status") == "failed":
            raise ToolError(_intervals_hint(job.get("error") or rbd_jobs_service.FAILED_ERROR, graph))
        if job.get("status") != "done":
            return {**head, "available": False, **_job_pending(db, job),
                    "note": "The interval search is running on Reliafy's calculation service. Call get kind job with "
                            "this job_id in a few seconds for the plan."}
        payload = job.get("result") or {}
    out = {**head, **_intervals_summary(payload, graph)}
    crews = payload.get("crews") or {}
    if simulate_with_crews and crews.get("waits") and payload.get("status") == "ok":
        applied = rbd_intervals.apply_plan(graph, payload.get("blocks") or [])
        out["with_crews"] = _plan_with_crews(db, user, actx, applied, owners)
    elif crews.get("assumed_unlimited"):
        out["with_crews"] = {"available": False, "note": (
            "These figures assume no repair waits for a crew; call again with simulate_with_crews=true to "
            "simulate the plan with the diagram's crews.")}
    return out
