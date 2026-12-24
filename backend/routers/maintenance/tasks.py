"""Tasks (changing, moving, retiring), trade rates, and corrections to fitments."""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse

from backend.db import get_session
from backend.maintenance.plan_dates import choice
from backend.maintenance.service import Invalid, Maintenance
from backend.maintenance.task_impact import WHEN
from backend.services.access import AccessCtx, get_access
from backend.routers.maintenance._base import maintenance, maintenance_write, tree_maintenance_write, router, _run


@router.patch("/tasks/{task_id}")
def update_task(task_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Set when it was last done (a plan input; "none" clears it), and/or change its name, interval or unit, when it next falls due
    (start; null or '' goes back to one interval from last done), its trigger or what doing it
    needs (resources: its LSA record). A new timing its package doesn't follow: package_fit in the
    answer says so, with fixes for /settle."""
    def go():
        view, onto_plan = None, "counts_from" in body and choice(body["counts_from"]) == "plan"
        if "counts_from" in body and not onto_plan:
            # The day it was done: before the rest, which may need it (pausing while its item is stored).
            view = m.set_task_counts_from(task_id, body["counts_from"])
        if body.get("last_done"):
            view = m.set_last_done(task_id, body["last_done"])
        if any(k in body for k in ("name", "interval", "unit", "also_interval", "also_unit", "point_id",
                                   "instructions", "checklist", "failure_mode_id", "source", "reference",
                                   "outcome", "trade", "while_stored", "include_positions", "last_done_reading",
                                   "start")):
            view = m.update_task(task_id, body.get("name"), body.get("interval"), body.get("unit"),
                                 body.get("also_interval"), body.get("also_unit"), body.get("point_id"),
                                 body.get("instructions"), body.get("checklist"),
                                 ("" if body["failure_mode_id"] is None else body["failure_mode_id"])
                                 if "failure_mode_id" in body else None,
                                 body.get("source"), body.get("reference"),
                                 body["outcome"] if "outcome" in body else ..., body.get("trade"),
                                 body.get("while_stored"), body.get("include_positions"),
                                 body.get("last_done_reading"),
                                 start=("" if body["start"] is None else body["start"]) if "start" in body else None)
        if "rule" in body:
            # How often, as a pattern (the first Saturday of every month; how_often.py); null clears it.
            view = m.set_task_rule(task_id, body["rule"])
        if "season" in body or "excluding" in body:
            # The months it's done in and the dates it isn't (task_season.py); null clears either.
            view = m.set_task_season(task_id, body["season"] if "season" in body else ...,
                                     body["excluding"] if "excluding" in body else ...)
        if "trigger" in body:
            # What raises it besides (or instead of) its interval; null clears it.
            view = m.set_task_trigger(task_id, body["trigger"])
        if "resources" in body:
            # What doing it needs (its LSA record): each section given replaces that one.
            view = m.set_task_resources(task_id, body["resources"])
        if "cost" in body:
            # What it costs each time, typed (null: its LSA's figure again).
            view = m.set_task_cost(task_id, body["cost"])
        if "on_replace" in body:
            # When the item is replaced: restart the schedule or keep it (restart.py); null: the default.
            view = m.set_task_on_replace(task_id, body["on_replace"])
        if onto_plan:
            # The plan's dates (plan_dates.py): after the rest, as they go on from the date it has then.
            view = m.set_task_counts_from(task_id, body["counts_from"])
        if "visit_cost" in body:
            # A task in no package: its call-out and setup each time (null: none; visit_costs.py).
            view = m.set_task_visit_cost(task_id, body["visit_cost"])
        if "restoration" in body:
            # What a fixed-interval task leaves the item as (null: as new); failure_mode_id inside it:
            # that mode's decision only.
            given = dict(body["restoration"] or {})
            view = m.set_task_restoration(task_id, given or None, failure_mode_id=given.pop("failure_mode_id", None))
        if "support" in body:
            # Keeps the item on its life (a supporting task, supporting.py): {failure_mode_ids,
            # reference, impact {form: hazard_ratio, k}, grace, source, note}; null clears it.
            view = m.set_task_support(task_id, body["support"])
        if "basis" in body:
            # operating: its interval counts running hours; calendar or null: by its unit.
            view = m.set_task_basis(task_id, body["basis"])
        if "older_than" in body:
            # At a shutdown, only on an item older than {value, unit} (null: every shut).
            view = m.set_task_older_than(task_id, body["older_than"])
        if view is None:
            raise Invalid("Nothing to change.")
        return m.with_package_fit(view, task_id) if any(k in body for k in WHEN) else view
    return _run(go)


@router.get("/trade-rates")
def trade_rates(m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """Every trade's hourly rate, and the trades the tasks' labour uses with none yet
    ({rates: [{trade, rate, tasks}]}): what prices each task's labour (its cost)."""
    return _run(lambda: {"rates": m.trade_rates()})


@router.put("/trade-rates")
def set_trade_rate(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A trade's hourly rate ({trade, rate}; rate null clears it), for every task whose labour uses it.
    Also over MCP and the CLI: maintenance tasks.set_resources trade_rates."""
    return _run(m.set_trade_rate, body.get("trade"), body.get("rate"))


@router.get("/tasks/{task_id}/twins")
def task_twins(task_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The same task (by name) on identical positions: the same position class, or with no class
    the same parent and a name that differs only in its last letter or number. Each with its
    interval and unit and whether they match this task's (same)."""
    return _run(m.task_twins, task_id)


@router.get("/tasks/{task_id}/lsa")
def task_lsa(task_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """One task's LSA page: the task with its resources, the failure modes it serves,
    and the measuring points, channels and parts its lines can pick from."""
    return _run(m.task_lsa, task_id)


@router.get("/checklist-points")
def checklist_points(task_id: str = "", position_id: str = "", item_id: str = "", location_id: str = "",
                     m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The measurements a checklist line's number can be a reading of, for a task or for what a new one will be
    on: read by hand, on it or on the same asset, nearest first."""
    return _run(lambda: {"points": m.points_for_checklist(position_id or None, item_id or None, location_id or None,
                                                          task_id or None)})


@router.get("/tasks/{task_id}/trigger-points")
def task_trigger_points(task_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The condition points the task's trigger can watch: on what it's on, above it and
    inside its top position, nearest first."""
    return _run(lambda: {"points": m.task_trigger_points(task_id)})


@router.post("/positions/{position_id}/events")
def log_position_event(position_id: str, body: dict = Body(...),
                       m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Log something that happened at a position (event_type, note, when): tasks there or
    inside it triggered by that event raise their work orders (work_orders_raised)."""
    return _run(m.log_position_event, position_id, body.get("event_type"), body.get("note", ""), body.get("when"))


@router.post("/tasks/{task_id}/move")
def move_task(task_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """To another position (position_id): a position's task with no work done on it yet (its open
    work orders go with it). By use,
    it keeps counting what it counted while that fits there; otherwise measurement says what it
    counts there (keep, switch or calendar), and without it the answer is 409 with needs_choice."""
    return _run(m.move_task, task_id, body.get("position_id"), body.get("measurement"))


@router.post("/tasks/{task_id}/retire")
def retire_task(task_id: str, body: dict = Body(default={}), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(lambda: (m.retire_task(task_id, body.get("reason", "")), {"retired": task_id})[1])


@router.post("/positions/{position_id}/retire")
def retire_position(position_id: str, body: dict = Body(default={}), session=Depends(get_session),
                    ctx: AccessCtx = Depends(get_access),
                    m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    # cascade: a delete (everything inside goes, nothing refuses); dry_run: only count what would go,
    # and name the RBDs built from the tree that have blocks for it (rbds: they keep them).
    from backend.maintenance import rbd_tree_plan as tp

    def run():
        out = m.retire_position(position_id, body.get("reason", ""), bool(body.get("cascade")), bool(body.get("dry_run")))
        if body.get("dry_run") and isinstance(out, dict):
            out = {**out, "rbds": tp.rbds_holding(m, session, ctx.read_owners, ctx.hidden, position_id),
                   "missions": tp.missions_holding(m, session, ctx.read_owners, ctx.hidden, position_id)}
        return out

    return _run(run)


@router.post("/fitments/{fitment_id}/void")
def void_fitment(fitment_id: str, body: dict = Body(default={}), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    return _run(lambda: (m.void_fitment(fitment_id, body.get("reason", "")), {"voided": fitment_id})[1])


@router.patch("/fitments/{fitment_id}")
def correct_fitment(fitment_id: str, body: dict = Body(...), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    return _run(m.correct_fitment, fitment_id, body.get("start"), body.get("end"), body.get("from_precision"),
                body.get("to_precision"))
