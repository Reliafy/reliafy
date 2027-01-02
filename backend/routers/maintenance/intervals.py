"""How often: the interval calculators on a failure mode's task card, and Optimise
on a task.
"""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse

from backend.optional import noted
from backend.db import get_session
from backend.maintenance.service import Maintenance
from backend.services.access import AccessCtx, get_access
from backend.errors import client_message
from backend.services.strategy import StrategyError
from backend.routers.maintenance._base import maintenance, maintenance_write, router, _run


# ---- how often: the interval calculators on a failure mode's task card ---------------
# Exact calculations, free on every plan (no Pro gate). The fixed-interval one is the
# Strategy replacement calculator (POST /api/strategy/optimal-replacement).

def _interval(fn, body: dict, names: tuple) -> JSONResponse:
    from backend.services.rcm_intervals import IntervalError

    unknown = sorted(set(body) - set(names))
    if unknown:
        return JSONResponse(status_code=422, content={"detail": f"Unknown input: {', '.join(unknown)}. "
                                                                f"It takes {', '.join(names)}."})
    try:
        return JSONResponse(content=fn(**body))
    except IntervalError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except StrategyError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})


def _interval_clock(ctx: AccessCtx, body: dict, unit_key: str) -> dict:
    """The task card's calculator on a task that belongs to a position: ``body`` without its
    ``failure_mode_id`` / ``position_id``, plus that position's ``hours_per_day`` and ``clock``
    (running_clock: its duty, else 24 h a day) when ``body[unit_key]`` is in running hours. A
    position the reader can't open, or none given: the calculation as it stands alone."""
    from backend.maintenance.rbd_tree_plan import maintenance_for
    from backend.services import running_clock

    body = dict(body)
    mode_id, position_id = body.pop("failure_mode_id", None), body.pop("position_id", None)
    unit = body.get(unit_key)
    if not (mode_id or position_id) or not (running_clock.is_running_hours(unit) or running_clock.is_use(unit)):
        return body
    m = maintenance_for(ctx)
    if m is None:
        return body
    try:
        if not position_id:
            position_id = m._live_mode(str(mode_id))[1]["id"]
        m._any(str(position_id))
    except Exception:  # noqa: BLE001 - not one the reader has: stand-alone
        noted("routers.maintenance.intervals._interval_clock")
        return body
    clock = running_clock.for_position(m, str(position_id))
    return {**body, "hours_per_day": clock.hours_per_day, "clock": clock.to_dict()}


@router.post("/rcm/interval/on-condition")
def rcm_interval_on_condition(body: dict = Body(...), ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """How often to check for a warning that comes a P-F interval (pf_interval in pf_unit) before the
    failure: from the P-F interval alone, half of it, or the net P-F interval (less act_time, the time needed
    to act) when tighter. Costs are optional: with the cost of a check, of fixing a warning found (found_cost)
    and of a failure, and the onset rate (failures a year), cost_optimal adds the cheapest interval and whether
    the check pays. detection_probability: the chance a check finds the warning (default 1). With
    current_interval and current_unit, the task's numbers now too; unit: the unit to answer in. With
    failure_mode_id (or position_id), a P-F interval in running hours meets the calendar at the position's
    duty, else 24 h a day (unit_conversion says which)."""
    from backend.services import rcm_intervals
    from backend.services.strategy_store import ON_CONDITION_INPUTS

    return _interval(rcm_intervals.on_condition_interval, _interval_clock(ctx, body, "pf_unit"), ON_CONDITION_INPUTS)


@router.post("/rcm/interval/failure-finding")
def rcm_interval_failure_finding(body: dict = Body(...), session=Depends(get_session),
                                 ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """How often to test a protective device whose failure is hidden: the longest interval that keeps its
    mean unavailability within target_unavailability, or without one the cheapest (test_cost, repair_cost,
    demand_rate a year, consequence_cost). The device: failure_rate (a year), a saved model (model_id) or
    distribution_id + params with model_unit. With current_interval and current_unit, the numbers at the
    task's interval now too. With failure_mode_id (or position_id), a model in running hours meets the
    calendar at the position's duty, else 24 h a day (unit_conversion says which)."""
    from backend.services import models as models_service
    from backend.services import rcm_intervals
    from backend.services.strategy_store import FAILURE_FINDING_INPUTS

    body = dict(body)
    model_id = body.pop("model_id", None)
    where = {k: body.pop(k) for k in ("failure_mode_id", "position_id") if k in body}
    if model_id:
        model = models_service.get_model(session, model_id, ctx.read_owners)
        if model is None or model.id in ctx.hidden:
            return JSONResponse(status_code=404, content={"detail": "Model not found."})
        try:
            given = rcm_intervals.model_inputs(model)
        except rcm_intervals.IntervalError as exc:
            return JSONResponse(status_code=422, content={"detail": client_message(exc)})
        body.update({"distribution_id": given["distribution_id"], "params": given["params"],
                     "extras": given["extras"], "model_unit": body.get("model_unit") or given["unit"]})
    body = _interval_clock(ctx, {**body, **where}, "model_unit")
    return _interval(rcm_intervals.failure_finding_interval, body, FAILURE_FINDING_INPUTS)


def _attached_models(m: Maintenance, session, ctx: AccessCtx, position: dict | None, mode_id: str) -> list:
    """The models on a failure mode's position the reader can open, as [(model_type, doc)]: those
    attached for this mode first, then those for every failure there (one for other modes only is left out)."""
    from backend.maintenance import position_models as pm

    if not position:
        return []
    fetch = pm.fetcher(session, ctx.read_owners, ctx.hidden)
    links = m.position_models(position["id"])
    rank = lambda x: 0 if any(f["id"] == mode_id for f in x["failure_modes"]) else 1 if not x["failure_modes"] else 2  # noqa: E731
    out = []
    for link in sorted(links, key=rank):
        if rank(link) == 2:
            continue  # a model for other failure modes isn't this one's
        doc = fetch(link["model_type"], link["model_id"])
        if doc is not None:
            out.append((link["model_type"], doc))
    return out


@router.get("/failure-modes/{mode_id}/interval-inputs")
def failure_mode_interval_inputs(mode_id: str, task_id: str | None = None, session=Depends(get_session),
                                 ctx: AccessCtx = Depends(get_access),
                                 m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """What the task card's interval calculators start from for this failure mode: its linked evidence
    (a non-repairable model, a saved analysis, a degradation model) and its position's failure history,
    each value with where it came from; null where the user has to type it."""
    from backend.maintenance import rcm_decisions
    from backend.services import rcm_intervals

    def go():
        mode = m.rcm_mode(mode_id)
        _, position = m._live_mode(mode_id)
        rows = m.life_data(position["id"]) if position else []
        fetch = rcm_decisions.evidence_fetcher(session, ctx.read_owners, ctx.hidden)
        out = rcm_intervals.starting_inputs(mode, rows, fetch, _attached_models(m, session, ctx, position, mode_id),
                                             task_id=task_id)
        # The task's own cost per occurrence (its position's figure, typed or from its LSA): what a
        # check, a test or a planned replacement costs, so the calculator doesn't ask for it again.
        out["task_cost"] = m.task_cost(task_id) if task_id else None
        # Its notes, where a calculation writes its working: a copy from a worksheet has that and no evidence.
        out["notes"] = mode.get("notes") or ""
        return out
    return _run(go)


# ---- Optimise… on a task: how often, from the life model of the modes it prevents ------------
# (task_optimise.py). Exact calculations, free on every plan, like the task card's calculators.

_OPTIMISE_KEYS = ("failure_mode_id", "model_type", "model_id", "planned_cost", "unplanned_cost", "pf_interval",
                  "pf_unit", "act_time", "target_unavailability")


def _optimise_args(body: dict) -> dict:
    from backend.maintenance.task_optimise import OptimiseError

    unknown = sorted(set(body) - set(_OPTIMISE_KEYS))
    if unknown:
        raise OptimiseError(f"Unknown input: {', '.join(unknown)}. It takes {', '.join(_OPTIMISE_KEYS)}.")
    for key in ("failure_mode_id", "model_type", "model_id"):
        if body.get(key) and not isinstance(body[key], str):
            raise OptimiseError(f"{key} must be text.")
    args = {k: body.get(k) for k in _OPTIMISE_KEYS if k not in ("model_type", "model_id")}
    if body.get("model_id"):
        args["model"] = {"type": body.get("model_type") or "model", "id": body["model_id"]}
    return args


@router.post("/tasks/{task_id}/optimise")
def optimise_task(task_id: str, body: dict = Body(default={}), session=Depends(get_session),
                  ctx: AccessCtx = Depends(get_access), m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """How often to do this task, for each failure mode it prevents, from that mode's life model: the
    cost-optimal replacement age (a replace or restore task, with its range across the model's 90%
    parameter bounds), half the P-F interval (a condition check) or the failure-finding interval for a
    target (a hidden function). model_type + model_id, the costs, pf_interval (+ pf_unit, act_time) or
    target_unavailability change what it starts from; with failure_mode_id, for that mode only. Reads only."""
    from backend.maintenance import task_optimise as to

    return _run(lambda: to.optimise(m, session, ctx.read_owners, ctx.hidden, task_id, **_optimise_args(body or {})))


@router.post("/tasks/{task_id}/optimise/use")
def optimise_task_use(task_id: str, body: dict = Body(default={}), session=Depends(get_session),
                      ctx: AccessCtx = Depends(get_access), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Optimise's "Use every N": the task takes the interval worked out for failure_mode_id (left out when
    it prevents one), the calculation is saved as a strategy analysis and linked as the mode's evidence,
    and a line on it goes in the mode's notes. Takes the same inputs as /optimise, and as_rule (a task on
    a calendar rule keeps it, at the step nearest the answer: its use_rule)."""
    from backend.maintenance import task_optimise as to

    body = dict(body or {})
    as_rule = bool(body.pop("as_rule", False))
    return _run(lambda: to.use(m, session, ctx.read_owners, ctx.hidden, ctx.write_owner, task_id,
                               as_rule=as_rule, **_optimise_args(body)))


@router.post("/tasks/{task_id}/value")
def task_value(task_id: str, body: dict = Body(default={}), session=Depends(get_session),
               ctx: AccessCtx = Depends(get_access), m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """What this task is worth against not doing it, over months from today (default 12), for each failure
    mode it replaces the part for: expected failures with and without it, their cost, the task's own cost
    and the difference (RePyability's task_value, exact; a sensitivity range across the model's 90%
    parameter bounds). Takes Optimise's inputs (failure_mode_id, model_type + model_id, planned_cost,
    unplanned_cost) and months. Reads only."""
    from backend.maintenance import task_value as tv

    body = dict(body or {})
    months = body.pop("months", None)

    def value() -> dict:
        args = {k: v for k, v in _optimise_args(body).items() if k in tv.VALUE_ARGS}
        return tv.value(m, session, ctx.read_owners, ctx.hidden, task_id, months=months, **args)

    return _run(value)


@router.get("/packages/{package_id}/layered")
def package_layered(package_id: str, light_task_id: str | None = None, deep_task_id: str | None = None,
                    session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
                    m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The package's layered visits: a task done every visit (light_task_id) and one every k-th visit
    (deep_task_id), the long-run cost a year of the pattern now, the best visit interval and k, and running
    both to failure (RePyability's optimal_layered_visits, exact). Reads only."""
    from backend.maintenance import task_value as tv

    return _run(lambda: tv.layered(m, session, ctx.read_owners, ctx.hidden, package_id, light_task_id, deep_task_id))


@router.post("/schedule/dates")
def schedule_dates(body: dict = Body(default={}), m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The next dates a "how often" gives (the task panel's and a package's preview; nothing saved): rule
    (a how-often rule; {kind: every, every, unit} for a plain interval, {kind: shutdowns, every, unit}
    with position_id), start (default today), after (done that day: only later dates), also ({every,
    unit}: whichever comes first), season and excluding (a task's, task_season.py) and count (default 5);
    or until (a date): every date from start to it, by the same rule. The dates are RePyability's."""
    return _run(m.schedule_dates, body.get("rule"), start=body.get("start"), count=body.get("count") or 5,
                after=bool(body.get("after")), position_id=body.get("position_id"), also=body.get("also"),
                season=body.get("season"), excluding=body.get("excluding"), until=body.get("until"))


@router.get("/tasks/{task_id}/interval-basis")
def task_interval_basis(task_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
                        m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """What this task's interval rests on, mode by mode: the Optimise analysis that set it, its model,
    and whether that model has been refitted since (moved: its optimum may have moved)."""
    from backend.maintenance import task_optimise as to

    return _run(to.basis, m, session, ctx.read_owners, ctx.hidden, task_id)


@router.get("/model-tasks")
def model_tasks(model_ids: str = "", session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
                m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The tasks whose interval Optimise rests on each model (model_ids, comma-separated): {model id:
    [{task_id, name, interval, unit, failure_mode_id, mode, position_id, analysis_id, moved}]}."""
    from backend.maintenance import task_optimise as to

    ids = [x for x in model_ids.split(",") if x][:50]
    return _run(lambda: {"tasks": to.tasks_set_by(m, session, ctx.read_owners, ctx.hidden, ids)})
