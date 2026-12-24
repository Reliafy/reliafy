"""Maintenance routes: jobs on paper, copied and linked to each other, and the Orders page's saved views
(backend/maintenance/job_sheets.py, job_copy.py, job_links.py, order_views.py); and what failed, said once a job is closed
(failure_said.py)."""

from __future__ import annotations

from fastapi import Body, Depends, Query
from fastapi.responses import JSONResponse

from backend.maintenance.ops.failure_reports import report_by
from backend.maintenance.service import Maintenance
from backend.routers.maintenance._base import WORK_ORDERS, _run, maintenance, maintenance_write, router
from backend.services.access import AccessCtx, get_access


@router.get("/work-orders/sheets", dependencies=WORK_ORDERS)
def get_job_sheets(ids: str | None = None, start: str | None = None, end: str | None = None, on: str | None = None,
                   trade: str | None = None, person: str | None = None, priority: str | None = None,
                   late: bool | None = None, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """What printed jobs show, in the order they'd be done: ``ids`` (a comma between them, 50 at most), or the open
    jobs from ``start`` to ``end``, narrowed as the calendar is, with those whose day has gone when ``late``.
    MCP and CLI: maintenance job_data.sheets."""
    named = [x.strip() for x in ids.split(",") if x.strip()] if ids else None
    return _run(m.job_sheets, named, start, end, on, trade, person, priority, late)


@router.get("/work-orders/views", dependencies=WORK_ORDERS)
def get_order_views(m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The Orders page's saved views, the caller's own and everyone's. MCP and CLI: maintenance job_data.views."""
    return _run(m.order_views)


@router.post("/work-orders/views", dependencies=WORK_ORDERS)
def add_order_view(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{name, tab, filters, everyone?}: keep a tab of the page and its filters by name. MCP and CLI: maintenance
    order_views.save."""
    return _run(m.save_order_view, body.get("name"), body.get("tab"), body.get("filters"), bool(body.get("everyone")))


@router.patch("/work-orders/views/{view_id}", dependencies=WORK_ORDERS)
def update_order_view(view_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{name?, tab?, filters?, everyone?}: only what's given changes. MCP and CLI: maintenance order_views.save."""
    return _run(m.save_order_view, body.get("name"), body.get("tab"), body.get("filters"), body.get("everyone"), view_id)


@router.delete("/work-orders/views/{view_id}", dependencies=WORK_ORDERS)
def remove_order_view(view_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """MCP and CLI: maintenance order_views.remove."""
    return _run(m.remove_order_view, view_id)


@router.post("/work-orders/{work_order_id}/copy", dependencies=WORK_ORDERS)
def copy_work_order(work_order_id: str, body: dict = Body(default={}), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{title?, due?, planned_for?, notes?}: a new job like this one, for none of its tasks. MCP and CLI: maintenance
    work_orders.copy."""
    return _run(m.copy_work_order, work_order_id, **{k: body.get(k) for k in ("title", "due", "planned_for", "notes")})


@router.post("/work-orders/{work_order_id}/links", dependencies=WORK_ORDERS)
def link_work_orders(work_order_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{other_id, how: waits_for | same_cause | repair_from}: each job then shows the other. MCP and CLI: maintenance
    work_orders.link."""
    return _run(m.link_jobs, work_order_id, body.get("other_id"), body.get("how"))


@router.delete("/work-orders/{work_order_id}/links/{other_id}", dependencies=WORK_ORDERS)
def unlink_work_orders(work_order_id: str, other_id: str, how: str = Query(...),
                       m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Take the link that is ``how`` off, as the job's related list says it. MCP and CLI: maintenance
    work_orders.unlink."""
    return _run(m.unlink_jobs, work_order_id, other_id, how)


@router.post("/work-orders/{work_order_id}/what-failed", dependencies=WORK_ORDERS)
def say_what_failed(work_order_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write),
                    ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """{action_id?, failure_mode_id? | failure_mode_text?, position_id?, reason?}: name what failed on a closed job, or
    put it right ("" for not known). MCP and CLI: maintenance work_orders.what_failed."""
    m.signed_in_as = report_by(None, ctx.user)  # never a name from the request
    return _run(m.say_what_failed, work_order_id,
                **{k: body.get(k) for k in ("action_id", "failure_mode_id", "failure_mode_text", "position_id", "reason")})
