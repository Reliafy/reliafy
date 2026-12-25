"""Work packages, with out of service, operating plans and the forecasts."""

from __future__ import annotations

from fastapi import Body, Depends, HTTPException
from fastapi.responses import JSONResponse

from backend.db import get_session
from backend.maintenance.service import Maintenance
from backend.services.access import AccessCtx, get_access
from backend.routers.maintenance._base import maintenance, maintenance_write, router, _run


# ---- work packages: tasks done on one visit, one work order per visit ---------------------

@router.get("/packages")
def list_packages(status: str | None = None, position_id: str | None = None, location_id: str | None = None,
                  m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """Every work package (status active, paused, retired or all; default: not retired), with
    its next visit and open work order, or owed_visit when its day passed with none raised
    (late, days_late, visits_missed). position_id or
    location_id: those there or inside it, or holding a task there (the Explorer's Packages tab)."""
    return _run(m.packages, status, position_id, location_id)


@router.get("/task-table")
def task_table(position_id: str | None = None, location_id: str | None = None, within: str | None = None,
               m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """Every task on a position or location and on everything below it at any depth, one row
    each, for the Explorer's Maintenance tab: where, failure modes, kind, interval, trade, next
    due, package. within: the asset opened (the Explorer's ?root=): only what's inside it."""
    return _run(lambda: m.task_table(position_id, location_id, within=within or None))


@router.get("/packages/propose")
def propose_packages(position_id: str | None = None, location_id: str | None = None, weekday: str | None = None,
                     m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """Drafts of packages from the tasks in none, by cadence, area and trade; weekday: visits on
    that day, the longer cadences as layers on the shortest. Saves nothing."""
    return _run(m.propose_packages, position_id, location_id, weekday)


@router.get("/packages/strategy")
def package_strategy(position_id: str | None = None, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """Every live top package on the asset a position is in, longest interval first, with its
    window and links to the others, and flags about those links. No dates. Also over MCP and the
    CLI: maintenance get.package_strategy."""
    return _run(m.package_strategy, position_id)


@router.post("/packages/batch")
def create_packages(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Several packages at once (Package the tasks…): packages [{ref?, ...a create's fields}], a
    layer's parent_id '@<an earlier one's ref>'. All or nothing."""
    return _run(m.create_packages, body.get("packages"))


@router.get("/packages/{package_id}")
def get_package(package_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(m.package, package_id)


_PACKAGE_FIELDS = ("name", "timing", "every", "unit", "weekday", "nth", "day", "anchor", "tolerance", "tolerance_unit",
                   "trade", "notes", "tasks", "month", "anchor_reading")


@router.post("/packages")
def create_package(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """On exactly one of position_id or location_id, or a layer on parent_id; tasks: task ids or
    {task_id, visit_rule, every_nth, suppresses}."""
    def go():
        m.check_shutdown(body.get("shutdown"))
        made = m.create_package(body.get("name"), body.get("position_id"), body.get("location_id"),
                                body.get("parent_id"), body.get("timing") or "fixed", body.get("every", 1),
                                body.get("unit") or "weeks", body.get("weekday"), body.get("nth"), body.get("day"),
                                body.get("anchor"), body.get("tolerance"), body.get("tolerance_unit"),
                                body.get("trade", ""), body.get("notes", ""), body.get("tasks"), body.get("season"),
                                body.get("month"), body.get("anchor_reading"))
        # A shutdown: its visits are planned outages (shutdowns.py).
        return m.set_package_shutdown(made["id"], body["shutdown"]) if body.get("shutdown") else made
    return _run(go)


@router.patch("/packages/{package_id}")
def update_package(package_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Change its name, cadence, tolerance, trade, notes, or members' visit rules (tasks);
    clear_pattern true removes its pattern."""
    def go():
        if "shutdown" in body:
            m.check_shutdown(body["shutdown"])
        out = m.update_package(package_id, clear_pattern=bool(body.get("clear_pattern")),
                               season=body["season"] if "season" in body else ..., **{k: body.get(k) for k in _PACKAGE_FIELDS})
        if "visit_cost" in body:
            # Each visit's cost besides its tasks (call-out, setup); null: none (visit_costs.py).
            out = m.set_package_visit_cost(package_id, body["visit_cost"])
        # shutdown: its visits are planned outages; null makes it an ordinary package again.
        return m.set_package_shutdown(package_id, body["shutdown"]) if "shutdown" in body else out
    return _run(go)


@router.put("/packages/{package_id}/overlap")
def set_package_overlap(package_id: str, body: dict = Body(...),
                        m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """How a top package's visits meet others' on its asset: {covers?, joins?, needs?: [package ids],
    early_days?, when_covered?: restart | keep | by_timing (null too), dry_run?}. A field left out keeps what's
    stored; [] clears a list. The packages' next visits follow it; ``warnings`` says where one won't. dry_run true
    saves nothing and answers with the next visits as they'd be: {package, visits, others, warnings}. Also over
    MCP and the CLI: maintenance packages.set_overlap."""
    when = body.get("when_covered")
    if "when_covered" in body and when is None:
        when = "by_timing"
    go = m.preview_package_overlap if body.get("dry_run") else m.set_package_overlap
    return _run(go, package_id, body.get("covers"), body.get("joins"), body.get("needs"), body.get("early_days"), when)


@router.post("/{kind}/{target_id}/out-of-service")
def out_of_service(kind: str, target_id: str, body: dict = Body(...),
                   m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A position or an item (kind positions or items) out of service until a date (or
    open-ended), with a reason: its tasks aren't due or late meanwhile."""
    if kind not in ("positions", "items"):
        raise HTTPException(status_code=404, detail="Not found.")
    return _run(m.take_out_of_service, target_id, body.get("reason"), body.get("until"), body.get("start"))


@router.get("/operations")
def operations(root: str | None = None, position_id: str | None = None,
               m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The Explorer's Operations tab in one read: each position's duty (its own, or the one it
    takes from above it), other use, shutdown and outage windows (own and inherited) and time
    zone, inside root (the asset opened). Also over MCP and the CLI: maintenance get.operations."""
    return _run(m.operations, root or None, position_id or None)


@router.get("/positions/{position_id}/shutdown-windows")
def shutdown_windows(position_id: str, start: str | None = None, end: str | None = None, root: str | None = None,
                     m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The windows that take a position off-line (shutdowns and outages, its own and inherited)
    from start to end (default the year from today)."""
    return _run(m.operation_windows, position_id, start, end, root or None)


@router.get("/{kind}/{target_id}/operating-plan")
def get_operating_plan(kind: str, target_id: str, root: str | None = None, days_from: str | None = None,
                       m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """How a position (or the item fitted to one) runs: its own plan, or the nearest above it
    inside root (the asset opened). days_from: the first of the 14 days given day by day (default today).
    Also over MCP and the CLI: maintenance get.operating_plan."""
    if kind not in ("positions", "items"):
        raise HTTPException(status_code=404, detail="Not found.")
    return _run(m.operating_plan, target_id, root or None, days_from or None)


@router.get("/positions/{position_id}/forecast-start")
def position_forecast_start(position_id: str, root: str | None = None, session=Depends(get_session),
                            ctx: AccessCtx = Depends(get_access), m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """What the quick forecast tool (Decisions › Forecasts) and Optimal replacement take from a
    position and everything below it (the Explorer's Open in ›): its model in use, the units with
    their ages from fitments, hours a day from its duty, a task's interval, hours and cost, and a
    failure's cost, only where recorded. Nothing is written."""
    from backend.maintenance import position_models as pm
    from backend.maintenance.forecast_start import position_start

    return _run(position_start, m, pm.fetcher(session, ctx.read_owners, ctx.hidden), position_id, root or None)


@router.get("/tasks/{task_id}/support-fit")
def task_support_fit(task_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """A supporting task's impact fitted from its history (support_fit.py): k with its 90% two-sided range,
    "not shown to matter", or why it can't be estimated; ``use`` is what to send as its support. Reads only.
    Also over MCP and the CLI: maintenance get.support_fit."""
    return _run(m.fit_support, task_id)


@router.get("/tasks/{task_id}/forecast-start")
def task_forecast_start(task_id: str, root: str | None = None, session=Depends(get_session),
                        ctx: AccessCtx = Depends(get_access), m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The same from one task: the position it's on, with the task's interval, hours and cost."""
    from backend.maintenance import position_models as pm
    from backend.maintenance.forecast_start import task_start

    return _run(task_start, m, pm.fetcher(session, ctx.read_owners, ctx.hidden), task_id, root or None)


@router.get("/packages/{package_id}/forecast-start")
def package_forecast_start(package_id: str, root: str | None = None, session=Depends(get_session),
                           ctx: AccessCtx = Depends(get_access), m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The same from a work package: the positions its tasks are on, and its tasks."""
    from backend.maintenance import position_models as pm
    from backend.maintenance.forecast_start import package_start

    return _run(package_start, m, pm.fetcher(session, ctx.read_owners, ctx.hidden), package_id, root or None)


@router.get("/{kind}/{node_id}/forecast-lines")
def node_forecast_lines(kind: str, node_id: str, root: str | None = None, months: int = 12, whatif: str | None = None,
                        window: float | None = None, window_unit: str | None = None, start: str | None = None,
                        plan_whatif: str | None = None, working_at_start: bool = False,
                        session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
                        m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The forecast by owner for an Explorer node (Open in › in the quick forecast tool): a position
    and everything below it, a task or a work package, from today for months (12, 24, 36 or 60), or
    for window so many window_unit (days, weeks, months, or hours: operating hours, put on dates by the
    opened position's duty or hours rate and said; refused with neither). start (an ISO date, today
    or later): a window that starts in the future, counting what falls inside it of the forecast from today (an
    item that fails before it is replaced then); working_at_start: every item in place today is taken to be
    working at the start instead. plan_whatif (JSON {plan, from?, position_id?}): the same with that position (default
    the one opened) on an unsaved operating plan from a date, beside it; nothing is saved.
    Each task's line (certain), each failure mode's corrective and follow-on lines (worked out, with
    90% two-sided ranges), totals and what's not counted; each supporting task's worth; with whatif
    (JSON {task_id: {drop: true} | {interval: N}}), the same with those supporting tasks changed. Also
    over MCP and the CLI: maintenance get.forecast with months (or window {value, unit}) and whatif."""
    from backend.maintenance import forecast_lines
    from backend.maintenance import position_models as pm

    of = {"positions": "position", "tasks": "task", "packages": "package"}.get(kind)
    if of is None:
        raise HTTPException(status_code=404, detail="Not found.")
    plan = None
    if whatif:
        # A what-if on supporting tasks (JSON): {task_id: {drop: true} | {interval: N}}. Nothing is written.
        import json

        try:
            plan = json.loads(whatif)
        except ValueError:
            raise HTTPException(status_code=422, detail="whatif is JSON: {task_id: {drop: true} or {interval: N}}.")
    alt = None
    if plan_whatif:
        import json

        try:
            alt = json.loads(plan_whatif)
        except ValueError:
            raise HTTPException(status_code=422, detail="plan_whatif is JSON: {plan: {background, specific?}, from?}.")
    fetch = pm.fetcher(session, ctx.read_owners, ctx.hidden)
    span = {"value": window, "unit": window_unit or "days"} if window is not None else None
    return _run(forecast_lines.node_forecast, m, fetch, of, node_id, root or None, months, plan, span, start or None,
                alt, working_at_start)


@router.get("/positions/{position_id}/forecast")
def position_forecast(position_id: str, root: str | None = None, period: str = "month", periods: int = 12,
                      end: str | None = None, strict: bool = False,
                      session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
                      m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The forecast for a position and everything inside it (inside root, the asset opened): tasks
    on dates, work per period, expected failures and cost per period with a 90% range, each saying
    what it rests on. period: day, week, month, quarter or year; end (a date): the last day instead
    of periods; strict: hours by a duty only (no meter rate, no running all day). Also over MCP and
    the CLI: maintenance get.forecast."""
    from backend.maintenance import position_forecast as pf
    from backend.maintenance import position_models as pm

    fetch = pm.fetcher(session, ctx.read_owners, ctx.hidden)
    return _run(pf.position_forecast, m, position_id, root or None, period, periods, fetch, end or None, None, strict)


@router.get("/positions/{position_id}/forecast/details")
def position_forecast_details(position_id: str, root: str | None = None, basis: str | None = None,
                              period: str = "month", end: str | None = None, months: int | None = None,
                              hours: float | None = None,
                              every: float | None = None, reading: float | None = None,
                              task_id: str | None = None, package_id: str | None = None,
                              session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
                              m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """A forecast's details (the Explorer's Forecast rows and Forecast…): the position and everything
    inside it, or one task (task_id) or a package (package_id) there. basis calendar (period: day,
    week, month, quarter or year; end: the last day, default a year on; or months: to the end of a month,
    this one counted) or hours (hours ahead, grouped
    every so many hours, from reading); left out, the calendar when there's a duty. Rows of counts and
    costs, expected failures with their 90% range, each time it's done (occurrences) and what couldn't
    be placed and why."""
    from backend.maintenance import forecast_details as fd
    from backend.maintenance import position_models as pm

    fetch = pm.fetcher(session, ctx.read_owners, ctx.hidden)
    return _run(fd.forecast_details, m, position_id, root or None, basis or None, period, end or None, hours,
                every, reading, [task_id] if task_id else None, package_id or None, fetch, months)


@router.put("/positions/{position_id}/operating-plan")
def set_operating_plan(position_id: str, body: dict = Body(...),
                       m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{plan, name?, time_zone?, from?, notes?}: how it runs from a date (default today).
    Also: maintenance positions.set_operating_plan."""
    return _run(m.set_operating_plan, position_id, body.get("plan"), body.get("name") or "", body.get("time_zone"),
                body.get("from"), body.get("notes") or "")


@router.post("/positions/{position_id}/operating-plan/end")
def end_operating_plan(position_id: str, body: dict = Body(default={}),
                       m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{until?}: stop its own plan (default today). Also: maintenance positions.end_operating_plan."""
    return _run(m.end_operating_plan, position_id, (body or {}).get("until"))


@router.post("/{kind}/{target_id}/back-in-service")
def back_in_service(kind: str, target_id: str, body: dict | None = Body(default=None),
                    m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Back in service now: {choice?: keep (default) | carry_on | restart, tasks?: {task id: choice}}, what
    its tasks' dates do (GET .../service-return lists them)."""
    if kind not in ("positions", "items"):
        raise HTTPException(status_code=404, detail="Not found.")
    return _run(m.return_to_service, target_id, (body or {}).get("choice"), (body or {}).get("tasks"))


@router.post("/packages/{package_id}/tasks")
def add_package_task(package_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.add_package_task, package_id, body.get("task_id"), body.get("visit_rule"), body.get("every_nth"),
                body.get("suppresses"))


@router.delete("/packages/{package_id}/tasks/{task_id}")
def remove_package_task(package_id: str, task_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.remove_package_task, package_id, task_id)


@router.post("/packages/{package_id}/tasks/{task_id}/accept-limit")
def accept_task_limit(package_id: str, task_id: str, body: dict = Body(...),
                      m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Accept, with a reason, that the package visits a task later than the task's own interval or second
    limit allows (its own_limit): {reason}. {accept: false} takes it back. No date moves; it stands until
    the task's interval or the package's changes. Also over MCP and the CLI: maintenance
    packages.accept_limit."""
    return _run(m.accept_task_limit, package_id, task_id, body.get("reason"), body.get("accept", True) is not False)


@router.post("/packages/{package_id}/{change}")
def change_package(package_id: str, change: str, body: dict = Body(default={}),
                   m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """pause, resume, retire, restore, or raise (its next visit's work order, now and on its own)."""
    if change == "raise":
        return _run(m.raise_package_visit, package_id)
    if change == "pause":
        return _run(m.pause_package, package_id, body.get("reason", ""), body.get("until"), body.get("full_visit"))
    if change == "retire":
        return _run(m.retire_package, package_id, body.get("reason", ""))
    if change == "resume":
        return _run(m.resume_package, package_id, body.get("full_visit"))
    if change == "restore":
        return _run(m.restore_package, package_id)
    raise HTTPException(status_code=404, detail="Not found.")
