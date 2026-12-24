"""What a change to a task touches, worked out before it's made, and the follow-up to it
(backend/maintenance/task_impact.py)."""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse

from backend.maintenance.service import Maintenance
from backend.routers.maintenance._base import maintenance, maintenance_write, router, _run


@router.post("/tasks/{task_id}/impact")
def task_change_impact(task_id: str, body: dict = Body(default={}), m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """What changing this task touches: the body is the change, as PATCH /tasks/{task_id} takes its timing
    (interval, unit, also_interval, also_unit, rule, season, excluding, start, trigger) or {retire: true};
    with package and take_off as /settle takes them, to see it with the follow-up; months (default 12).
    The task before and after, its package and whether its visits still suit it (with fixes), the open work
    orders it's on, its other failure modes, and the planned work. Reads only."""
    body = dict(body or {})
    months = body.pop("months", None)
    return _run(m.task_impact, task_id, body, None, 12 if months is None else months)


@router.post("/plan/impact")
def plan_impact(body: dict = Body(default={}), m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The same for several changes made in order (changes): each a task's ({task_id, ...}), an RCM decision's
    ({failure_mode_id, consequence, decision}) or an accepted proposal's ({proposal_id}). Reads only."""
    body = body or {}
    return _run(m.task_impact, None, None, body.get("changes") or [], body.get("months") or 12)


@router.post("/tasks/{task_id}/settle")
def settle_task(task_id: str, body: dict = Body(default={}), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """The follow-up to a change: how the task sits in its package (package: {do: every_nth, every_nth},
    {do: move, package_id, every_nth} or {do: own}) and the open work orders to take its line off (take_off:
    ids; refused for one that has started), with a reason. All of it, or none. Off a visit the plan still has
    it on, that visit is skipped for it: legal_ok when a law requires the task."""
    body = body or {}
    return _run(m.settle_task, task_id, body.get("package"), body.get("take_off"), body.get("reason", ""),
                body.get("legal_ok") is True)
