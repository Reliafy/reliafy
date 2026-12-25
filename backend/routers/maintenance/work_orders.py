"""Work orders."""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse, Response, StreamingResponse

from backend.errors import client_message
from backend.maintenance.service import Invalid, Maintenance, NotFound
from backend.routers.maintenance._base import maintenance, maintenance_write, router, _run, WORK_ORDERS
from backend.routers.maintenance.overview_tree import horizon_days_within


# ---- work orders -------------------------------------------------------------------------

@router.get("/work-orders", dependencies=WORK_ORDERS)
def list_work_orders(status: str | None = None, location_id: str | None = None, q: str | None = None,
                     limit: int | None = None, person: str | None = None, priority: str | None = None,
                     m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """Work orders, newest first; status 'open' for every one not yet done (by due date,
    the most overdue first), 'done' for the closed and cancelled ones with what was done;
    location_id for the work in that area: on positions there, items there now, and the
    location itself (or locations inside it); q to search them; limit for the first so many
    (total: how many matched). person: only one person's (a member's id, me, nobody, or name:<as
    typed>); priority: only urgent, high, normal or low ones (none: with none set)."""
    def read():
        found = m.work_orders(status, location_id, q, person, priority)
        cap = None if limit is None else max(1, min(limit, 1000))
        return {"work_orders": found if cap is None else found[:cap], "total": len(found)}
    return _run(read)


@router.get("/work-orders/export", dependencies=WORK_ORDERS)
def export_work_orders(status: str = "open", location_id: str | None = None, kind: str | None = None,
                       q: str | None = None, format: str = "xlsx", person: str | None = None,
                       priority: str | None = None, m: Maintenance = Depends(maintenance)) -> Response:
    """The Orders page's list as a file (order_list.py): its Open or Closed tab (status open or
    done) with the filters it shows, as an Excel workbook or a CSV."""
    from backend.maintenance import order_list

    try:
        file, name = order_list.write(m, format, tab=status, location_id=location_id or None, kind=kind or None, q=q,
                                      person=person or None, priority=priority or None)
    except NotFound:
        return JSONResponse(status_code=404, content={"detail": "Not found."})
    except Invalid as err:
        return JSONResponse(status_code=422, content={"detail": client_message(err)})
    return StreamingResponse(iter(lambda: file.read(1024 * 1024), b""), media_type=order_list.FORMATS[format],
                             headers={"Content-Disposition": f'attachment; filename="{name}"',
                                      "Cache-Control": "no-store"})


@router.get("/due", dependencies=WORK_ORDERS)
def due_tasks(horizon_days: int = 30, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The tasks falling due within the horizon (overdue ones too), soonest first: each with
    its due date (an open work order's own when it has one), its package and open work order."""
    days = horizon_days_within(horizon_days)
    return _run(lambda: {"due": m.due_tasks(days), "horizon_days": days, "today": m.today(),
                         "time_zone": m.time_zone})


@router.post("/work-orders", dependencies=WORK_ORDERS)
def open_work_order(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """On a position, an item or a location (exactly one of position_id, item_id, location_id;
    from a task, the task's when none is given). include_positions: a location's work order
    lists the positions there on its checklist. A task's, due later than its next visit, puts that
    visit off: {reason, legal_ok?} as /visits/{id}/defer takes them. people ([{uid} | {name}], the
    lead first) and priority: left out, who usually does the task and its priority."""
    return _run(m.with_who, lambda: m.raise_by_hand(
        body.get("position_id"), body.get("title"), body.get("type", "corrective"), body.get("task_id"),
        body.get("due"), body.get("notes", ""), body.get("trade"), body.get("item_id"), body.get("location_id"),
        body.get("include_positions"), body.get("reason"), body.get("legal_ok") is True),
        body.get("people"), body.get("priority"))


@router.post("/work-orders/generate", dependencies=WORK_ORDERS)
def generate_work_orders(horizon_days: int = Body(30, embed=True), location_id: str | None = Body(None, embed=True),
                         m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Work orders for what's due in the window; location_id: only the work in that area."""
    return _run(m.generate, horizon_days_within(horizon_days), location_id)


@router.patch("/work-orders/{work_order_id}", dependencies=WORK_ORDERS)
def update_work_order(work_order_id: str, body: dict = Body(...),
                      m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """people ([{uid} | {name}], the lead first; [] nobody) and priority ('' none) with the rest of its fields.
    assignee: the lead as a typed name, as before there were people."""
    return _run(m.with_who, lambda: m.update_work_order(
        work_order_id, body.get("title"), body.get("due"), body.get("notes"), body.get("type"),
        body.get("assignee"), body.get("planned_for"), body.get("append_note"), body.get("trade"), body.get("readings")),
        body.get("people"), body.get("priority"), work_order_id)


@router.post("/work-orders/{work_order_id}/readings", dependencies=WORK_ORDERS)
def record_work_order_readings(work_order_id: str, body: dict = Body(...),
                               m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Readings and settings taken at the work order, recorded now (the page's Record):
    readings [{point_id, value, unit?, on?, task_id?, note?}]. Returns the work order."""
    return _run(m.record_work_order_readings, work_order_id, body.get("readings") or [])


@router.post("/work-orders/{work_order_id}/status", dependencies=WORK_ORDERS)
def set_work_status(work_order_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.set_work_status, work_order_id, body.get("status"), body.get("note", ""))


@router.post("/work-orders/{work_order_id}/labour", dependencies=WORK_ORDERS)
def log_labour(work_order_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{hours, who | uid (a member of the team, priced at their usual rate), rate?, on?, note?}."""
    return _run(m.log_labour, work_order_id, body.get("hours"), body.get("who", ""), body.get("rate"),
                body.get("on"), body.get("note", ""), body.get("uid"))


@router.post("/work-orders/{work_order_id}/parts", dependencies=WORK_ORDERS)
def add_part_used(work_order_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{part | part_id, quantity?, unit_cost?, part_number?, note?, from_location_id?, on? (the day it was used)}."""
    return _run(m.add_part_used, work_order_id, body.get("part"), body.get("quantity", 1), body.get("unit_cost"),
                body.get("part_number", ""), body.get("note", ""), body.get("part_id"), body.get("from_location_id"),
                body.get("on"))
