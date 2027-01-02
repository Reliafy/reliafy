"""The stores: stock in its places and moved between them, parts on order, and what the work coming needs."""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse, Response

from backend.maintenance.part_needs import buy_csv
from backend.maintenance.service import Maintenance
from backend.routers.maintenance._base import WORK_ORDERS, maintenance, maintenance_write, router, _run
from backend.routers.maintenance.plans import _can_edit, _fields, _signed_in
from backend.services.access import AccessCtx, get_access

ORDER_FIELDS = ("location_id", "quantity", "supplier", "reference", "expected", "unit_cost", "note")


@router.get("/stores")
def stores(part_id: str | None = None, location_id: str | None = None, m: Maintenance = Depends(maintenance),
           ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """Every part in every store, or one part's or one store's: on hand, needed by open jobs, free and on order,
    with its shelf and levels; the stores and what their stock is worth. MCP and CLI: maintenance
    store_data.stock."""
    return _run(lambda: m.stores(part_id, location_id) | _can_edit(ctx))


@router.get("/stores/run-out")
def stores_run_out(days: int = 30, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The parts that run short for the open jobs and the visits due in the next ``days`` (1 to 365): the first
    day, how many, and for which. MCP and CLI: maintenance store_data.run_out."""
    return _run(m.run_out, days)


@router.get("/stores/to-buy")
def stores_to_buy(days: int = 30, format: str = "json", m: Maintenance = Depends(maintenance)) -> Response:
    """What to buy, counting what's on order and what the work in the next ``days`` needs. format=csv: as a
    spreadsheet. MCP and CLI: maintenance store_data.to_buy."""
    if format != "csv":
        return _run(m.to_buy, days)
    found: dict = {}
    refused = _run(lambda: found.update(csv=buy_csv(m.to_buy(days))) or {})
    if "csv" not in found:
        return refused
    return Response(found["csv"], media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="parts-to-buy.csv"'})


@router.get("/stores/visits-short")
def visits_short(subject_id: str | None = None, package_id: str | None = None,
                 m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The visits in the next year of a position's or place's plan, or of one package, that will find a part
    short. MCP and CLI: maintenance store_data.visits_short."""
    return _run(m.visits_short, subject_id, package_id)


@router.post("/parts/{part_id}/move")
def move_stock(part_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Stock from one store to another: {from_id, to_id, quantity, on?, reason?}. MCP and CLI: maintenance
    stores.move."""
    return _run(lambda: m.move_stock(part_id, **{"from_id": "", "to_id": "", "quantity": None, **_fields(body, (
        "from_id", "to_id", "quantity", "on", "reason"))}))


@router.put("/parts/{part_id}/stock-levels")
def set_stock_levels(part_id: str, body: dict = Body(...),
                     m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """How a part is kept at a store: {location_id, shelf?, keep_up_to?, reorder_point?}; what's left out stays,
    null clears a number. MCP and CLI: maintenance stores.set_levels."""
    return _run(lambda: m.set_stock_levels(part_id, **{"location_id": "", **_fields(body, (
        "location_id", "shelf", "keep_up_to", "reorder_point"))}))


@router.get("/part-orders")
def list_part_orders(status: str | None = None, part_id: str | None = None, location_id: str | None = None,
                     m: Maintenance = Depends(maintenance), ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """Parts on order, soonest first. status: open or closed. MCP and CLI: maintenance store_data.orders."""
    return _run(lambda: {"orders": m.part_orders(status, part_id, location_id), "today": m.today()} | _can_edit(ctx))


@router.post("/part-orders")
def place_part_order(body: dict = Body(...), m: Maintenance = Depends(maintenance_write),
                     ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """Note parts on order: {part_id, location_id, quantity, supplier?, reference?, expected?, unit_cost?, note?,
    on?}. MCP and CLI: maintenance stores.order."""
    return _run(lambda: _signed_in(m, ctx).place_part_order(**{
        "part_id": "", "location_id": "", "quantity": None, **_fields(body, ("part_id", *ORDER_FIELDS, "on"))}))


@router.get("/part-orders/{order_id}")
def get_part_order(order_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(m.part_order, order_id)


@router.patch("/part-orders/{order_id}")
def update_part_order(order_id: str, body: dict = Body(...),
                      m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Change an order that's still to come. MCP and CLI: maintenance stores.update_order."""
    return _run(lambda: m.update_part_order(order_id, **_fields(body, ORDER_FIELDS)))


@router.post("/part-orders/{order_id}/receive")
def receive_part_order(order_id: str, body: dict = Body(default={}), m: Maintenance = Depends(maintenance_write),
                       ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """Into stock: {quantity? (all of it), on?, unit_cost? (the price paid), set_unit_cost? (make it the part's
    cost), note?, received_before?}. MCP and CLI: maintenance stores.receive."""
    return _run(lambda: _signed_in(m, ctx).receive_part_order(order_id, **_fields(body, (
        "quantity", "on", "unit_cost", "set_unit_cost", "note", "received_before"))))


@router.post("/part-orders/{order_id}/undo-receipt")
def undo_part_receipt(order_id: str, body: dict = Body(default={}),
                      m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Take back a receipt made by mistake: {receipt_id? (the last)}. MCP and CLI: maintenance
    stores.undo_receipt."""
    return _run(m.undo_part_receipt, order_id, body.get("receipt_id"))


@router.post("/part-orders/{order_id}/cancel")
def cancel_part_order(order_id: str, body: dict = Body(default={}),
                      m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """What hasn't arrived isn't coming: {reason?}. MCP and CLI: maintenance stores.cancel_order."""
    return _run(m.cancel_part_order, order_id, body.get("reason") or "")


@router.get("/locations/{location_id}/store")
def place_store(location_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The store a place's assets draw their parts from. MCP and CLI: maintenance store_data.place."""
    return _run(m.place_store, location_id)


@router.put("/locations/{location_id}/store")
def set_place_store(location_id: str, body: dict = Body(...),
                    m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{store_id} (null: none set here). MCP and CLI: maintenance stores.set_place_store."""
    return _run(m.set_place_store, location_id, body.get("store_id"))


@router.get("/work-orders/{work_order_id}/parts-needed", dependencies=WORK_ORDERS)
def job_parts(work_order_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """A job's planned parts, what's been used, and whether its store has the rest in time. MCP and CLI:
    maintenance store_data.job."""
    return _run(m.job_parts, work_order_id)


@router.put("/work-orders/{work_order_id}/store", dependencies=WORK_ORDERS)
def set_job_store(work_order_id: str, body: dict = Body(...),
                  m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """The store a job's parts come from: {store_id} (null: the usual one). MCP and CLI: maintenance
    stores.set_job_store."""
    return _run(m.set_job_store, work_order_id, body.get("store_id"))


@router.put("/work-orders/{work_order_id}/planned-parts/{part_id}", dependencies=WORK_ORDERS)
def plan_job_part(work_order_id: str, part_id: str, body: dict = Body(...),
                  m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """How many of a part this job is planned to use: {quantity} (0: none; null: as its tasks say). MCP and CLI:
    maintenance stores.plan_part."""
    return _run(m.plan_job_part, work_order_id, part_id, body.get("quantity"))
