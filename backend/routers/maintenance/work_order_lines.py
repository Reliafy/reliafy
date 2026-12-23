"""What is recorded on a work order: costs, its checklist and lines, closing it."""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse

from backend.maintenance.service import Maintenance
from backend.routers.maintenance._base import maintenance, maintenance_write, router, _run, WORK_ORDERS


@router.post("/work-orders/{work_order_id}/costs", dependencies=WORK_ORDERS)
def add_cost(work_order_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.add_cost, work_order_id, body.get("description"), body.get("amount"))


@router.post("/work-orders/{work_order_id}/checklist/{index}", dependencies=WORK_ORDERS)
def check_item(work_order_id: str, index: int, body: dict = Body(default={}),
               m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.check_item, work_order_id, index, bool(body.get("done", True)))


@router.post("/work-entries/{entry_id}/remove", dependencies=WORK_ORDERS)
def remove_entry(entry_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.remove_entry, entry_id)


@router.post("/work-orders/{work_order_id}/cancel", dependencies=WORK_ORDERS)
def cancel_work_order(work_order_id: str, body: dict = Body(default={}),
                      m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.cancel_work_order, work_order_id, body.get("reason", ""))


@router.get("/work-orders/{work_order_id}", dependencies=WORK_ORDERS)
def get_work_order(work_order_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(m.work_order, work_order_id)


@router.post("/work-orders/{work_order_id}/close", dependencies=WORK_ORDERS)
def close_work_order(work_order_id: str, body: dict = Body(...),
                     m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.close_work_order, work_order_id, body.get("actions") or [], body.get("on"), body.get("notes", ""),
                body.get("readings") or [], body.get("not_done") or [], body.get("restarts"))


@router.post("/work-orders/{work_order_id}/follow-ups", dependencies=WORK_ORDERS)
def raise_follow_up(work_order_id: str, body: dict = Body(...),
                    m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """The repair job a closed work order's finding still needs (key: one of its follow_ups), raised
    once: asked again, the job already raised, with already_raised true and a message."""
    return _run(m.raise_follow_up, work_order_id, body.get("key"))


@router.put("/work-orders/{work_order_id}/lines/{task_id}", dependencies=WORK_ORDERS)
def mark_line(work_order_id: str, task_id: str, body: dict = Body(...),
              m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A work package's line marked during the visit, saved at once: state todo, done, not_done
    (reason) or problem (finding: an action recorded at the line's position when it closes)."""
    return _run(m.mark_line, work_order_id, task_id, body.get("state"), body.get("reason"), body.get("finding"))
