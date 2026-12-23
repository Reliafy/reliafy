"""The RBD analyses as the app's routes and the MCP actions both run them: each
function takes plain arguments and an ``AccessCtx`` and returns ``(status,
payload)`` (or the payload), applying the same Pro gate, ownership and caching
whichever way the request came in. The routes (``backend/routers/rbds.py``,
``rbd_measures.py``, ``rbd_sensitivity.py``, ``rbd_intervals.py``,
``rbd_repair_availability.py``) and the MCP actions
(``backend/mcp/actions/rbd_analysis.py``, ``rbd_sensitivity.py``) only translate
their inputs and errors.
"""

from __future__ import annotations

import json
import logging
from typing import Optional

from backend import config
from backend.schema import Rbd
from backend.services import access as access_service
from backend.services import billing as billing_service
from backend.services import compute_core, compute_queue, runtime_quote
from backend.services import free_sims
from backend.services import free_sims as free_sims_service
from backend.services import models as models_service
from backend.services import rbd_intervals
from backend.services import rbd_jobs as rbd_jobs_service
from backend.services import rbd_measures
from backend.services import rbd_repair_availability as rra
from backend.services import rbd_runs as rbd_runs_service
from backend.services import rbd_sensitivity, rbd_sensitivity_alike
from backend.services import rbd_standby
from backend.services import rbds as rbds_service
from backend.services.access import AccessCtx
from backend.services.rbd_analysis import AnalysisError, require_blocks
from backend.errors import client_message
from backend.units import unit_factor

logger = logging.getLogger(__name__)


# ---- standby blocks that need the simulation (Pro) -----------------------------------------

def standby_simulation(session, ctx: AccessCtx):
    """Leave to simulate the standby blocks set to be simulated (those
    RePyability has no exact reliability for): Pro only, like every
    simulation; without it they're refused (:func:`standby_pro_payload`)."""
    entitled = billing_service.premium_compute_allowed(session, ctx.user)
    return rbd_standby.simulation("run" if entitled else None)


def standby_pro_payload(exc: Exception) -> dict:
    """The 402 for a diagram whose standby block needs the simulation: the
    library's plain refusal, then what Pro adds."""
    reason = client_message(exc).split(" It's set to be simulated")[0]
    return {"detail": f"{reason} {rbd_standby.PRO_MESSAGE}", "code": "pro_required", "upgrade": True,
            "simulated_block": True}



# ---- how long a simulation should take (backend/routers/rbd_runs.py) ------------------------

def quote_for(session, graph: dict, t_max=None, quick: bool = False, current_state=None) -> dict:
    """The quote for a simulation of ``graph`` as the app would run it: on
    the calculation service when it's configured and the diagram can go
    there, else in-process."""
    from backend.services import rbd_analysis

    state = rbd_analysis.parse_current_state(graph, current_state) if current_state else None
    options = compute_core.availability_options(
        t_simulation=t_max, state=state, **(free_sims.options() if quick else {}))
    in_process = not compute_queue.configured() or bool(compute_core.needs_saved_models(graph))
    machine = runtime_quote.machine_of(in_process)
    return runtime_quote.quote_runtime(graph, options, machine=machine,
                                       factor=runtime_quote.current_factor(session, machine))



# ---- availability and the time to the first failure (backend/routers/rbds.py) ----------------

# The availability simulation (repairable RBDs) runs thousands of Monte-Carlo
# replications, so running it is a paid feature. Every user gets the exact
# figures (#154: long-run, and over time where RePyability has an exact
# route), and any saved (cached) simulation result; in the app a user without
# Pro can run a quick, time-capped simulation (#147), a few a day.
AVAILABILITY_PRO_PAYLOAD = {
    "detail": (
        "Availability simulation is part of Pro. Subscribe to Pro — or download "
        "the diagram and run it locally with RePyability."
    ),
    "code": "pro_required",
    "upgrade": True,
}


def quick_sims_allowed(surface: str) -> bool:
    """Whether a user without premium compute may run quick simulations on
    this surface: always in the app; over MCP only with MCP_FREE_QUICK_SIMS."""
    if int(config.FREE_SIMS_PER_DAY) <= 0 or float(config.FREE_SIM_SECONDS) <= 0:
        return False
    return surface == "app" or config.MCP_FREE_QUICK_SIMS


SIMULATION_PRO_MESSAGE = (
    "The simulation adds what only it gives (the spread of outcomes, the chance of no outage, "
    "percentiles and criticality indices): it's part of Pro — or download the "
    "diagram and run it locally with RePyability."
)


def matches_saved(doc: dict | None, graph: dict) -> bool:
    """Whether ``graph`` is the diagram as saved (layout aside)."""
    if doc is None:
        return False
    return rbds_service.availability_cache_key(graph) == rbds_service.availability_cache_key(doc.get("graph") or {})


def _availability_at(session, graph: dict, times, state, resolve_owners) -> dict:
    """Availability read at the times asked about (:func:`rbd_analysis.availability_at_times`)."""
    from backend.services import models as models_service
    from backend.services import rbd_analysis

    def resolve_model(model_id: str) -> dict | None:
        return models_service.get_live_model(session, model_id, resolve_owners)

    return rbd_analysis.availability_at_times(graph, times, resolve_model=resolve_model, state=state)


def exact_payload(session, graph: dict, t_max, state, doc, writable: bool, resolve_owners,
                  requested: bool) -> dict:
    """The free part of an availability result (#154): the exact long-run
    figures and the ``exact`` block over time, from the cache when it holds
    them. Above the size cap the figures over time wait for a request
    (``requested``), and the long-run figures come alone. A from-new result
    for the diagram as saved is kept on its document (when the caller may
    edit it); every result is kept in the process's cache."""
    from backend.services import rbd_analysis

    deferral = rbd_analysis.exact_deferral(graph, requested)
    if deferral is not None:
        return {**rbds_service.long_run_only(session, graph, resolve_owners, t_max, state), "exact": deferral}
    # The referenced saved models' fits are in the key, so a refit makes a
    # saved result stale (#92).
    models = rbds_service.model_fingerprints(session, graph, resolve_owners, state)
    keys = rbds_service.exact_cache_keys(doc, graph, t_max, state, models)
    key = keys[0]
    keep = writable and state is None and matches_saved(doc, graph)
    hit = rbds_service.cached_exact(doc, keys, resolve_owners)
    if hit is not None:
        # Worked out in this process before the diagram was saved, or for one just like it (a copy of a
        # sample): kept on this one too, or its shared page said nothing had been calculated. Asked about
        # again, it's the last one calculated, which is the one a shared page and the script read.
        if keep and not rbds_service.is_last_exact(doc, keys):
            rbds_service.store_exact(session, doc["_id"], key, hit)
        return {**hit, "exact": {**(hit.get("exact") or {}), "cached": True}}
    result = rbds_service.analyze_exact(session, graph, resolve_owners, t_max, state)
    rbds_service.remember_exact(key, result, resolve_owners)
    if keep:
        rbds_service.store_exact(session, doc["_id"], key, result)
    return {**result, "exact": {**result["exact"], "cached": False}}


#: Routes a simulation would add nothing to when they're all exact or
#: numerical; ``availability`` is the simulation's own route (always simulated).
_SIMULATION_ROUTE = "availability"


# Figures the simulation has always given and the exact route gives only for some diagrams: the chance of
# no stoppage over the window (RePyability's first_failure_sf, exact for a series structure or exponential
# lives). Where it is refused, it stays a simulation figure, like P(no outage) before it, and doesn't by
# itself make the MCP's default run a simulation (#262).
_SIMULATION_ONLY_WHEN_REFUSED = {"first_failure_sf"}


def exact_complete(payload: dict) -> bool:
    """Whether a free payload already holds every figure exactly (#262): the
    long-run values and the figures over time, each by an exact or numerical
    route — a simulation would add only their spread (percentiles, P(no
    outage), criticality)."""
    exact = payload.get("exact") or {}
    routes = exact.get("routes")
    if exact.get("status") != "ok" or not isinstance(routes, dict) or not routes:
        return False
    if payload.get("steady_state_availability") is None:
        return False
    method = (payload.get("long_run_method") or {}).get("route")
    if method is not None and method not in ("exact", "numerical"):
        return False
    return all((r or {}).get("route") in ("exact", "numerical")
               for key, r in routes.items()
               if key != _SIMULATION_ROUTE and key not in _SIMULATION_ONLY_WHEN_REFUSED)


def _has_figures(payload: dict) -> bool:
    """Whether a free payload has anything to show: the exact long-run
    availability, or the figures over time (computed, or on request)."""
    exact = payload.get("exact") or {}
    return payload.get("steady_state_availability") is not None or exact.get("status") in ("ok", "on_request")


def availability_payload(
    session, ctx: AccessCtx, graph: dict, t_max, rbd, force: bool, resolve_owners,
    *, simulate: bool | None = None, current_state=None, exact: bool = False,
    quick: bool = False, surface: str = "app", auto: bool = False, run_token: str | None = None,
    at_times: list[float] | None = None,
) -> tuple[int, dict]:
    """A repairable (availability) analysis as ``(status, payload)``.

    Every user gets the exact figures (#154): the long-run values and, where
    RePyability's ``analysis_routes()`` has an exact or numerical route, the
    availability over time and the window's expected failures, outages,
    downtime and cost (``payload["exact"]``), from new or from
    ``current_state`` (#155). The Monte-Carlo simulation stays paid (Pro):
    ``simulate`` None runs it when the user is entitled
    and no saved result matches (the API's behaviour before #154), False
    never runs it (a saved result is still served), True runs it; ``force``
    re-runs over a saved one. A user who isn't entitled gets the exact
    figures with ``simulation_status.state == "pro_required"`` — or, when
    the diagram has no exact figures at all (simulation-only), 402 +
    :data:`AVAILABILITY_PRO_PAYLOAD` as before.

    ``rbd`` is the saved diagram the request is about (None for an unsaved
    graph, whose simulation is never saved). A fresh simulation is written
    back only when the caller may edit the diagram, and never one from a
    current state; read-only viewers (samples, shares) get the computation
    without touching the owner's document. ``exact`` asks for the figures
    over time of a diagram above the automatic size cap. Shared by the REST
    endpoints below and the MCP server, so both apply the same paid gate.

    Free quick runs (#147): where quick runs are allowed (``surface``: "app",
    or "mcp" with ``MCP_FREE_QUICK_SIMS``), a user who isn't entitled sees
    ``simulation_status.quick`` (seconds, runs left today) beside the exact
    figures — or, for a simulation-only diagram, in the 402 — and asking with
    ``quick`` (and ``simulate`` not false) runs one: 429 ``free_sim_cap`` once
    the day's runs are used.

    The simulation runs in-process, or — with the compute queue configured —
    as a job (#146): then the answer is 202, the exact figures with ``job``
    ``{job_id, status, queue_position}`` to poll at
    ``GET /api/rbd-jobs/{job_id}``, whose result is the whole payload (see
    :func:`rbd_jobs.availability_out`).

    ``auto`` (the MCP's default, #262), with ``simulate`` None and no
    ``force``: run the simulation only where it adds a figure. A diagram from
    new whose figures are all exact or numerical (:func:`exact_complete`)
    gets them without one (a matching saved one is still served), and
    ``simulation_status.on_request`` says one can be asked for; otherwise it
    runs as asked for (``quick`` included). The app never passes it.
    ``run_token`` (the app's) lets the user cancel a run that computes in
    this process (see :func:`rbd_jobs.cancel_token`).
    Raises :class:`AnalysisError` for an invalid current state.
    """
    from backend.services import rbd_live_models

    graph = rbd_live_models.refresh(session, graph, resolve_owners)  # linked blocks on the model's fit
    from backend.maintenance import rbd_tree_plan
    from backend.services import rbd_analysis

    # A block standing for a position takes its planned work from the position's tasks, read now
    # (rbd_tree_plan.py): the tasks are the one source, never a copy kept in the diagram.
    graph, tree = rbd_tree_plan.for_saved_rbd(ctx, rbd, graph)
    state = rbd_analysis.parse_current_state(graph, current_state)
    doc = session.rbds.find_one({"_id": rbd.id}) if rbd is not None else None
    tasks_now = rbd_tree_plan.fingerprint(tree) if tree else {}
    tasks_changed = []
    saved_tasks = (doc or {}).get("tree_tasks") or {}
    saved_entry = (doc or {}).get("availability_cache") or {}
    if saved_entry.get("key") and saved_tasks.get("key") == saved_entry.get("key"):
        tasks_changed = rbd_tree_plan.changed_tasks(saved_tasks.get("tasks"), tasks_now,
                                                    rbd_tree_plan.task_names(tree))
    if tasks_changed and simulate is None and not force:
        simulate = False  # the saved run is out of date: said so, never rerun unasked
    writable = rbd is not None and access_service.can_write(ctx, rbd.owner_id)
    entitled = billing_service.premium_compute_allowed(session, ctx.user)
    free = exact_payload(session, graph, t_max, state, doc, writable, resolve_owners, exact)
    if at_times:
        free = {**free, "exact": {**(free.get("exact") or {}), "at_times": _availability_at(
            session, graph, at_times, state, resolve_owners)}}
    on_request = False
    if auto and simulate is None and not force:
        if state is None and exact_complete(free):
            simulate, on_request = False, True
        else:
            simulate, quick = True, True

    # The simulation: the saved one (from new only), or a run.
    models = rbds_service.model_fingerprints(session, graph, resolve_owners, state)
    keys = rbds_service.availability_cache_keys(doc, graph, t_max, models)
    key = keys[0]
    cached = rbds_service.cached_availability(doc, keys) if state is None else None
    wanted = bool(force) or (entitled if simulate is None else bool(simulate))
    run = entitled and wanted and (cached is None or bool(force))
    # A free quick run (#147): asked for, allowed here, and nothing saved to show.
    quick_ok = not entitled and quick_sims_allowed(surface)
    run_quick = quick_ok and bool(quick) and simulate is not False and cached is None
    sim = None
    job = None
    if (run or run_quick) and rbd is not None and writable and state is None:
        # Which version of each tree task this run used, so a later read can say it's out of date.
        session.rbds.update_one({"_id": rbd.id}, {"$set": {"tree_tasks": {"key": key, "tasks": tasks_now}}})
    if run or run_quick:
        code, res = rbd_jobs_service.run_availability(
            session,
            uid=ctx.uid,
            graph=graph,
            cache_key=key,
            t_max=t_max,
            resolve_owners=resolve_owners,
            rbd_id=rbd.id if rbd is not None else None,
            # Never a result from a current state on the diagram.
            store=writable and state is None,
            entitled=entitled,
            quick=run_quick,
            force=force,
            state=state,
            context={"exact": free.get("exact")},
            # Who ran it, from the app or which connector (#112).
            # How long it's kept, from their plan now (#282).
            run_info={**rbd_runs_service.run_info(ctx, surface, db=session,
                                                  rbd_owner=rbd.owner_id if rbd is not None else ctx.write_owner),
                      **({"run_token": run_token} if run_token else {})},
        )
        if code == 200:
            sim = res
            status = {"state": "done"}
        elif code == 202:
            job = res
            status = {"state": res["status"], "job_id": res["job_id"]}
        else:  # 429 (today's free runs used) or 503 (the queue is unavailable)
            return code, res
    elif cached is not None:
        sim = cached
        status = {"state": "saved"}
    elif not entitled:
        status = {"state": "pro_required", "message": SIMULATION_PRO_MESSAGE}
        if quick_ok:
            status["quick"] = free_sims_service.summary(session, ctx.uid)
    else:
        status = {"state": "not_run"}
    if on_request and sim is None:
        status["on_request"] = True
    if tasks_changed and cached is None and sim is None:
        status["tasks_changed"] = tasks_changed
        status["saved_at"] = saved_entry.get("computed_at")

    if sim is None and job is None and not entitled and not _has_figures(free):
        # Simulation-only diagram (no exact figures at all): the paywall, as
        # before — with the free quick run where it's allowed.
        if quick_ok:
            return 402, {**AVAILABILITY_PRO_PAYLOAD, "quick": free_sims_service.summary(session, ctx.uid)}
        return 402, AVAILABILITY_PRO_PAYLOAD

    out = rbd_jobs_service.availability_out(
        sim, free, status=status, state=state, entitled=entitled, graph=graph)
    if tree:
        out["tree_plan"] = {"position": tree["position"], "tasks": tasks_now}
    if sim is not None and sim.get("free_sims"):
        out["free_sims"] = sim["free_sims"]
    if job is not None:
        # With the runtime quote and the wait from the jobs ahead (#286).
        out["job"] = {k: job.get(k) for k in ("job_id", "status", "queue_position", "quick", "quote", "wait_s",
                                              "wait_text")}
        if job.get("free_sims"):
            out["free_sims"] = job["free_sims"]
        return 202, out
    return 200, out


#: Why the time to the first failure needs the simulation: a Pro feature, as every simulation.
FIRST_FAILURE_PRO_MESSAGE = (
    "The full simulation is part of Pro: it runs to a precision target, for as long as its time budget allows. "
    "Subscribe to Pro, or download the diagram and run it yourself with RePyability."
)


def first_failure_payload(
    session, ctx: AccessCtx, graph: dict, rbd, resolve_owners, *, t_max=None, covariates=None, band=None,
    current_state=None, target_reliability=None, evaluate_at=None, at_times=None, simulate: bool | None = None,
    quick: bool = False, surface: str = "app",
) -> tuple[int, dict]:
    """A repairable diagram's reliability (the time to its first system failure) as ``(status, payload)``,
    from new or from ``current_state`` (:mod:`backend.services.rbd_first_failure`).

    The exact answer (a series structure, or exponential lives and repairs) is free for everyone. A diagram
    with no exact route needs the simulation, which is Pro: an entitled user gets it unless ``simulate`` is
    False; without Pro, where quick runs are allowed (``surface``: the app, or MCP with
    ``MCP_FREE_QUICK_SIMS``) ``quick`` runs the free, time-capped one (429 ``free_sim_cap`` once the day's
    runs are used), else 402 with the reason and the quick offer. Shared by the REST endpoint and the MCP
    server, so both apply the same gate."""
    from backend.maintenance import rbd_tree_plan
    from backend.services import rbd_first_failure, rbd_next_failure

    if not graph.get("repairable"):
        raise AnalysisError("The time to the first system failure is for repairable diagrams; a non-repairable "
                            "diagram's reliability already is it.")
    # A block standing for a position takes its planned work from the position's tasks (as availability).
    graph, _tree = rbd_tree_plan.for_saved_rbd(ctx, rbd, graph)
    kw = dict(t_max=t_max, covariates=covariates, band=band, current_state=current_state,
              target_reliability=target_reliability, evaluate_at=evaluate_at, at_times=at_times)
    try:
        return 200, rbds_service.first_failure_graph(session, graph, resolve_owners, **kw)
    except rbd_first_failure.NeedsSimulation as exc:
        reason = exc.reason
    entitled = billing_service.premium_compute_allowed(session, ctx.user)
    quick_ok = not entitled and quick_sims_allowed(surface)
    if simulate is False or (not entitled and not (quick and quick_ok)):
        out = {"detail": f"{reason} {FIRST_FAILURE_PRO_MESSAGE if not entitled else ''}".strip(),
               "code": "needs_simulation" if entitled else "pro_required", "upgrade": not entitled,
               "needs_simulation": True, "reason": reason}
        if quick_ok:
            out["quick"] = free_sims_service.summary(session, ctx.uid)
        return (422 if entitled else 402), out
    free_day = None
    if not entitled:
        free_day = free_sims_service.consume(session, ctx.uid)
        if free_day is None:
            return 429, {"detail": free_sims_service.cap_message(), "code": "free_sim_cap", "upgrade": True,
                         "quick": free_sims_service.summary(session, ctx.uid)}
        opts = free_sims_service.options()
        simulation = {"budget": opts["time_budget_s"], "quick": True,
                      "max_n": min(opts["max_replications"] or rbd_next_failure.NEXT_FAILURE_SIMS,
                                   rbd_next_failure.NEXT_FAILURE_SIMS)}
    else:
        simulation = {"budget": rbd_next_failure.NEXT_FAILURE_TIME_BUDGET, "quick": False,
                      "max_n": rbd_next_failure.NEXT_FAILURE_SIMS}
    try:
        out = rbds_service.first_failure_graph(session, graph, resolve_owners, simulation=simulation, **kw)
    except Exception:
        free_sims_service.refund(session, ctx.uid, free_day)
        raise
    if free_day is not None:
        out["free_sims"] = free_sims_service.summary(session, ctx.uid)
    return 200, out



# ---- what to improve: the other measures (backend/routers/rbd_measures.py) -------------------

MEASURES_PRO_MESSAGE = (
    "The Sobol indices and the availability over time over draws of the fitted models take thousands of "
    "evaluations of the diagram: that's part of Pro. The long-run interval and the "
    "delta method's shares are free."
)


def measures_payload(session, ctx: AccessCtx, graph: dict, rbd: Optional[Rbd], resolve_owners, **raw
                     ) -> tuple[int, dict]:
    """One measure, as ``(status, payload)``: 200 with the figures (or a
    ``status`` saying why there are none: ``refused``, ``no_uncertainty``,
    ``pro_required``, ``too_large``), 202 with a job to poll, 503 when the
    queue can't take it. Shared by the REST endpoint and the MCP server.
    Raises :class:`AnalysisError` for bad input or a diagram the availability
    analysis can't build."""
    require_blocks(graph)
    # A graph other than the diagram as saved resolves in the caller's own
    # scope: the diagram owner's saved models are only for its saved graph.
    if rbd is not None and not rbds_service.is_saved_graph(rbd, graph):
        resolve_owners = [o for o in resolve_owners if o in ctx.read_owners]
    if not (graph or {}).get("repairable"):
        raise AnalysisError("These measures are for repairable (availability) diagrams — give the blocks "
                            "repair times and mark the diagram repairable.")
    opts = rbd_measures.options(**raw)

    def resolve_model(model_id: str):
        return models_service.get_live_model(session, model_id, resolve_owners)

    if not rbd_measures.heavy(opts):
        return 200, rbd_measures.analyze_measure(graph, resolve_model, **opts)
    head = {"kind": "measure", "measure": opts["measure"], "question": rbd_measures.QUESTIONS[opts["measure"]],
            "unit": (graph.get("unit") or "").strip()}
    if not billing_service.premium_compute_allowed(session, ctx.user):
        return 200, {**head, "status": "pro_required", "upgrade": True, "message": MEASURES_PRO_MESSAGE}
    fits, fixed = rbd_measures.fits_for(graph, resolve_model)
    models = rbds_service.model_fingerprints(session, graph, resolve_owners)
    key = ("measures|" + rbds_service.availability_cache_key(graph, None, models) + "|"
           + json.dumps(opts, sort_keys=True, default=float))
    code, payload = rbd_jobs_service.run_measures(
        session, uid=ctx.uid, graph=graph, options=opts, fits=fits, fixed=fixed, cache_key=key,
        rbd_id=rbd.id if rbd is not None else None, resolve_model=resolve_model, resolve_owners=resolve_owners)
    if code == 202:
        payload = {**head, **payload}
    return code, payload



# ---- what to improve: lever sensitivity (backend/routers/rbd_sensitivity.py) ------------------

SENSITIVITY_PRO_MESSAGE = (
    "This diagram has no exact long-run route (RePyability's reason is above), so each lever's effect "
    "is simulated — that's part of Pro. Or download the diagram as Python and run "
    "RePyability's parameter_sensitivity on a simplified copy locally."
)


NEEDS_SIMULATION_MESSAGE = (
    "This diagram has no exact long-run route, so each lever's effect is simulated: four paired "
    "simulations per lever, which takes a minute or two."
)


def sensitivity_payload(session, ctx: AccessCtx, graph: dict, rbd: Optional[Rbd], resolve_owners, *,
                        window=None, step=None, rank_by=None, costs=None, order=None, simulate: bool = False,
                        limits=None) -> tuple[int, dict]:
    """What to improve, as ``(status, payload)``: 200 with the ranked levers
    (or a ``status`` saying why there are none yet: ``too_large``,
    ``pro_required``, ``needs_simulation``), 202 with a job to poll, 503 when
    the queue can't take it. ``simulate`` asks for the simulated route where
    the diagram needs it (an entitled user's click). Shared by the REST
    endpoint and the MCP server. Raises :class:`AnalysisError` for bad
    input or a diagram the availability analysis can't build."""
    require_blocks(graph)
    # A graph other than the diagram as saved resolves in the caller's own
    # scope: the diagram owner's saved models are only for its saved graph.
    if rbd is not None and not rbds_service.is_saved_graph(rbd, graph):
        resolve_owners = [o for o in resolve_owners if o in ctx.read_owners]
    if not (graph or {}).get("repairable"):
        raise AnalysisError("What to improve is for repairable (availability) diagrams — give the blocks "
                            "repair times and mark the diagram repairable.")
    options = rbd_sensitivity.options(window=window, step=step, rank_by=rank_by, costs=costs, order=order,
                                      limits=limits)

    def resolve_model(model_id: str):
        return models_service.get_live_model(session, model_id, resolve_owners)

    plan = rbd_sensitivity.plan(graph, resolve_model, options.get("window"))
    head = {"kind": "sensitivity", "basis": plan["basis"], "basis_reason": plan["reason"],
            "n_blocks": plan["n_blocks"], "unit": (graph.get("unit") or "").strip()}
    if plan["too_large"]:
        return 200, {**head, "status": "too_large", "message": rbd_sensitivity.too_large_message(
            plan["n_blocks"], plan["limit"], plan["basis"], plan["window"])}
    entitled = billing_service.premium_compute_allowed(session, ctx.user)
    if plan["basis"] == "simulation":
        if not entitled:
            return 200, {**head, "status": "pro_required", "upgrade": True, "message": SENSITIVITY_PRO_MESSAGE}
        if not simulate:
            return 200, {**head, "status": "needs_simulation", "can_simulate": True,
                         "message": NEEDS_SIMULATION_MESSAGE}
    if plan["inline"]:
        result = rbd_sensitivity.analyze_sensitivity(graph, resolve_model, simulate=False, **options)
        return 200, {**result, "can_simulate": entitled}
    models = rbds_service.model_fingerprints(session, graph, resolve_owners)
    key = ("sensitivity|" + rbds_service.availability_cache_key(graph, None, models) + "|"
           + json.dumps(options, sort_keys=True, default=float) + rbd_sensitivity_alike.cache_part(graph, resolve_model))
    code, payload = rbd_jobs_service.run_sensitivity(
        session, uid=ctx.uid, graph=graph, options=options, cache_key=key,
        rbd_id=rbd.id if rbd is not None else None, resolve_model=resolve_model, resolve_owners=resolve_owners)
    if code == 200:
        payload = {**payload, "can_simulate": entitled}
    elif code == 202:
        payload = {**head, **payload, "can_simulate": entitled}
    return code, payload



# ---- maintenance and proof-test intervals (backend/routers/rbd_intervals.py) ------------------

def intervals_payload(session, ctx: AccessCtx, graph: dict, rbd: Optional[Rbd], resolve_owners,
                      **raw) -> tuple[int, dict]:
    """The intervals, as ``(status, payload)``: 200 with the plan (or
    ``status: "crews_limited"``), 202 with a job to poll, 503 when the queue
    can't take it. Shared by the REST endpoint and the MCP server. Raises
    :class:`AnalysisError` for bad input or a diagram that can't be built."""
    require_blocks(graph)
    # A graph other than the diagram as saved resolves in the caller's own
    # scope: the diagram owner's saved models are only for its saved graph.
    if rbd is not None and not rbds_service.is_saved_graph(rbd, graph):
        resolve_owners = [o for o in resolve_owners if o in ctx.read_owners]
    if not (graph or {}).get("repairable"):
        raise AnalysisError("Interval optimisation is for repairable (availability) diagrams — give the blocks "
                            "repair times and mark the diagram repairable.")
    opts = rbd_intervals.options(**raw)

    def resolve_model(model_id: str):
        return models_service.get_live_model(session, model_id, resolve_owners)

    plan = rbd_intervals.plan(graph, resolve_model, **opts)
    if plan["inline"]:
        return 200, rbd_intervals.optimise(graph, resolve_model, **opts)
    models = rbds_service.model_fingerprints(session, graph, resolve_owners)
    key = ("intervals|" + rbds_service.availability_cache_key(graph, None, models) + "|"
           + json.dumps(opts, sort_keys=True, default=float))
    code, payload = rbd_jobs_service.run_intervals(
        session, uid=ctx.uid, graph=graph, options=opts, cache_key=key,
        rbd_id=rbd.id if rbd is not None else None, resolve_model=resolve_model, resolve_owners=resolve_owners)
    if code == 202:
        payload = {**payload, "schedule": plan["schedule"], "n_blocks": plan["n_blocks"],
                   "evaluations": plan["evaluations"], "unit": (graph.get("unit") or "").strip()}
    return code, payload



# ---- availability with repairs, any diagram (backend/routers/rbd_repair_availability.py) -------

def recorded_repairs(session, rbd, graph: dict, owners) -> dict:
    """{block id: {mean (diagram unit), count, name}}: the mean of the finished unplanned outages
    in the diagram's latest outage history, per block (its units pooled)."""
    from backend.services import outage_logs

    if rbd is None:
        return {}
    try:
        log = outage_logs.latest_log(session, rbd.id, owners)
        if not log or not log.get("rows"):
            return {}
        data = outage_logs.fit_data(graph, log)
    except Exception:  # noqa: BLE001 - an unreadable history is no source, never a failed answer
        logger.exception("Couldn't read the outage history for repair times")
        return {}
    unit_f = unit_factor(log.get("unit") or "", graph.get("unit") or "") or 1.0
    out = {}
    for nid, row in data.items():
        xs, cs = row.get("repair") or ([], [])
        done = [float(x) for x, c in zip(xs, cs) if c == 0 and x > 0]
        if done:
            out[str(nid)] = {"mean": sum(done) / len(done) * unit_f, "count": len(done),
                             "name": log.get("name") or "the outage history"}
    return out


def _top_position(m, rbd, graph: dict) -> Optional[str]:
    """The position a diagram stands for: the one it's linked to (built from the tree), else the
    position whose mission it is."""
    from backend.maintenance import rbd_tree_plan

    if rbd is not None:
        linked = rbd_tree_plan.positions_of_rbd(m, rbd.id)
        if linked:
            return linked[0]["id"]
    owner = (graph or {}).get("mission_of") or ((getattr(rbd, "graph", None) or {}).get("mission_of") if rbd else None) or {}
    pid = owner.get("position_id") if isinstance(owner, dict) else None
    return pid if pid and m.s.node(m.org, pid, "Position") is not None else None


def tree_context(ctx, rbd, graph: dict):
    """(Maintenance, {block id: position}) for a diagram that stands for a position, or (None, {})."""
    from backend.maintenance import rbd_tree_plan

    m = rbd_tree_plan.maintenance_for(ctx) if ctx is not None else None
    if m is None:
        return None, {}
    try:
        top = _top_position(m, rbd, graph)
        if not top:
            return m, {}
        blocks = [{"id": b["id"], "label": b["label"]} for b in rra.blocks_of(graph)]
        return m, rbd_tree_plan.block_positions(m, top, blocks)
    except Exception:  # noqa: BLE001 - the tree never keeps a diagram from its answer
        logger.exception("Couldn't map an RBD's blocks to positions")
        return m, {}


def prediction_repairs(session, mapped: dict, owners) -> dict:
    """{block id: {hours, name, position}}: the newest maintainability prediction saved for the
    position each block stands for (its Mct)."""
    from backend.services import maintainability

    if not mapped:
        return {}
    by_position = {str(p["id"]): bid for bid, p in mapped.items()}
    docs = session[maintainability.COLLECTION].find(
        {"owner_id": {"$in": list(owners)}, "inputs.product_id": {"$in": sorted(by_position)}},
        {"name": 1, "inputs.product_id": 1, "results.mct_hours": 1, "created_at": 1}).sort("created_at", -1)
    out: dict = {}
    for d in docs:
        pid = str((d.get("inputs") or {}).get("product_id") or "")
        bid = by_position.get(pid)
        hours = (d.get("results") or {}).get("mct_hours")
        if bid and bid not in out and isinstance(hours, (int, float)) and hours > 0:
            out[bid] = {"hours": float(hours), "name": d.get("name") or "", "position": mapped[bid].get("name")}
    return out


def plan_reader(m, mapped: dict, unit: str):
    """The repairable graph with each tree-linked block's planned work read from its position's
    tasks (as the repairable Calculator reads it), or None where no block stands for a position."""
    from backend.maintenance import rbd_tree_plan

    if m is None or not mapped:
        return None

    def read(rgraph: dict) -> dict:
        can = rbd_tree_plan.supports()
        rows = {bid: rbd_tree_plan.position_plan(m, p, unit, can) for bid, p in mapped.items()}
        rows = {k: v for k, v in rows.items() if v.get("plan")}
        return rbd_tree_plan.apply(rgraph, {"blocks": rows, "supports": can}) if rows else rgraph

    return read


def repair_availability_payload(session, ctx: Optional[AccessCtx], graph: dict, rbd, owners, *, repairs=None,
                         period=None, planned: bool = True) -> dict:
    """The answer (REST and MCP alike). Raises AnalysisError / RepairTimeError for bad input."""
    require_blocks(graph)
    graph, _ = rbds_service.bind_covariates(session, owners, graph)
    resolve_subsystem, _ = rbds_service.resolvers(session, owners)

    def resolve_model(model_id: str):
        return models_service.get_live_model(session, model_id, owners)

    typed = rra.parse_typed(repairs)
    m, mapped = tree_context(ctx, rbd, graph)
    rows = rra.repair_rows(graph, resolve_model, typed=typed, recorded=recorded_repairs(session, rbd, graph, owners),
                           predictions=prediction_repairs(session, mapped, owners))
    for row in rows:
        p = mapped.get(row["id"])
        if p is not None:
            row["position"] = {"id": p["id"], "name": p.get("name") or ""}
    if period is not None:
        try:
            period = float(period)
        except (TypeError, ValueError):
            raise AnalysisError("The period must be a number, in the diagram's time unit.") from None
    return rra.analyse(graph, rows, resolve_model, period=period, resolve_subsystem=resolve_subsystem,
                       plan_graph=plan_reader(m, mapped, graph.get("unit") or "") if planned else None)

