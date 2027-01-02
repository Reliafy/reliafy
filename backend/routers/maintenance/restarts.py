"""Restarts: what finishing a task restarts, a restart by hand, what closing a job would move, and a
counter's meter replaced (backend/maintenance/restart_links.py, meter_swap.py)."""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse

from backend.maintenance.service import Maintenance
from backend.routers.maintenance._base import maintenance, maintenance_write, router, _run, WORK_ORDERS


@router.get("/tasks/{task_id}/restarts")
def task_restarts(task_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """What finishing the task restarts (links), what restarts it (restarted_by), what it counts from
    now (restart) and the history of both."""
    return _run(m.task_restarts, task_id)


@router.put("/tasks/{task_id}/restarts")
def set_task_restarts(task_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """What finishing the task restarts: {links?: [{kind: task | package, id}], everything?, on_problem?,
    on_not_done?}. A field left out keeps what's stored; links [] with everything false clears it."""
    return _run(m.set_restart_links, task_id, body.get("links"), body.get("everything"), body.get("on_problem"),
                body.get("on_not_done"))


@router.get("/packages/{package_id}/steps")
def package_steps(package_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """A package's visits before they repeat, and the tasks on each: the steps it can restart at."""
    return _run(m.package_steps, package_id)


@router.post("/restarts")
def restart_schedule(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Restart a task, a package or everything on a position and inside it: {kind: task | package |
    position, id, reason, on?, reading?, step?, choices?, cancel?, dry_run?}. dry_run: what would move,
    saving nothing."""
    return _run(m.restart_schedule, body.get("kind"), body.get("id"), body.get("reason", ""), body.get("on"),
                body.get("reading"), body.get("step"), body.get("choices"), body.get("cancel"),
                bool(body.get("dry_run")))


@router.post("/work-orders/{work_order_id}/close/preview", dependencies=WORK_ORDERS)
def close_preview(work_order_id: str, body: dict = Body(default={}),
                  m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """What closing the work order with this body (as close's) would restart: each with the date before
    and after, what needs choosing, the open jobs that could be cancelled, the planned tasks here it may
    have done as well (also_did), and later: of those it did, the ones required by law whose next date falls
    late. Saves nothing."""
    return _run(m.close_preview, work_order_id, body.get("actions") or [], body.get("on"), body.get("not_done") or [],
                body.get("restarts"), body.get("count_from_done") or [])


@router.post("/points/{point_id}/meter-replaced")
def replace_meter(point_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A counter's meter was replaced: {first_reading, last_reading?, on?, started_at?, note?}. The use
    goes on from the old meter's. Returns the point."""
    return _run(m.replace_meter, point_id, body.get("first_reading"), body.get("last_reading"), body.get("on"),
                body.get("started_at"), body.get("note", ""))


@router.patch("/points/{point_id}/meter-replaced")
def correct_meter_replacement(point_id: str, body: dict = Body(...),
                              m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Put a replacement's numbers right: {last_reading?, first_reading?, started_at?, replacement_id?,
    reason}."""
    return _run(m.correct_meter_replacement, point_id, body.get("replacement_id"), body.get("last_reading"),
                body.get("first_reading"), body.get("started_at"), body.get("reason", ""))


@router.post("/points/{point_id}/meter-replaced/undo")
def undo_meter_replacement(point_id: str, body: dict = Body(...),
                           m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Take back the latest replacement, recorded by mistake, before the new meter was read again: {reason}."""
    return _run(m.undo_meter_replacement, point_id, body.get("reason", ""))
