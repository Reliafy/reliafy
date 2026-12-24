"""When an asset was stopped, and its downtime over a period (backend/maintenance/stops.py)."""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse

from backend.maintenance.service import Maintenance
from backend.routers.maintenance._base import _run, router, tree_maintenance, tree_maintenance_write

_WHAT = ("started", "ended", "on", "hours", "planned", "note", "position_id")


@router.get("/positions/{position_id}/downtime")
def get_downtime(position_id: str, start: str | None = None, end: str | None = None,
                 m: Maintenance = Depends(tree_maintenance)) -> JSONResponse:
    """The hours an asset was stopped from start to end (days; by default the last year), planned and not, each
    stop, and the same for each position inside it."""
    return _run(m.downtime, position_id, start, end)


@router.post("/stops")
def add_stop(body: dict = Body(...), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Record a stop: started and ended (none: still stopped), or hours and on (the day); on a position_id, a
    work_order_id or a report_id; planned and note."""
    return _run(m.add_stop, **{k: body.get(k) for k in (*_WHAT, "work_order_id", "report_id")})


@router.patch("/stops/{stop_id}")
def update_stop(stop_id: str, body: dict = Body(...), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    return _run(m.update_stop, stop_id, **{k: body[k] for k in _WHAT if k in body})


@router.delete("/stops/{stop_id}")
def remove_stop(stop_id: str, m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    return _run(m.remove_stop, stop_id)
