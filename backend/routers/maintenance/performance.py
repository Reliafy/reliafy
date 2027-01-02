"""How maintenance went over a period, for everything or one asset or place (backend/maintenance/performance/)."""

from __future__ import annotations

from fastapi import Depends
from fastapi.responses import JSONResponse, Response, StreamingResponse

from backend.errors import client_message
from backend.maintenance.service import Invalid, Maintenance, NotFound
from backend.routers.maintenance._base import WORK_ORDERS, _run, maintenance, router


@router.get("/performance", dependencies=WORK_ORDERS)
def get_performance(start: str | None = None, end: str | None = None, position_id: str | None = None,
                    location_id: str | None = None, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The figures from start to end (days; by default the last 12 months) for everything, or a position and what's
    inside it, or a place: done on time, overdue, planned and unplanned, repair time, downtime, cost, deferred and
    skipped, parts used, who did the work; by month and by asset, each saying how it's counted."""
    return _run(m.performance, start, end, position_id or None, location_id or None)


@router.get("/performance/rows", dependencies=WORK_ORDERS)
def get_performance_rows(figure: str, start: str | None = None, end: str | None = None, position_id: str | None = None,
                         location_id: str | None = None, part: str | None = None, month: str | None = None,
                         asset_id: str | None = None, key: str | None = None, person: str | None = None,
                         limit: int = 100, offset: int = 0, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """What's behind a figure: its jobs, visits, stops or parts, which add up to it; one part of it, one month, one row
    of the table by asset, one reason or part used (key), or one person (person: a member's id, name:<as typed>,
    group:<id> or nobody)."""
    return _run(m.performance_rows, figure, start, end, position_id or None, location_id or None, part=part or None,
                month=month or None, asset_id=asset_id or None, key=key or None, person=person or None, limit=limit,
                offset=offset)


@router.get("/performance/export", dependencies=WORK_ORDERS)
def export_performance(start: str | None = None, end: str | None = None, position_id: str | None = None,
                       location_id: str | None = None, m: Maintenance = Depends(maintenance)) -> Response:
    """The same as an Excel workbook: the figures, by month, by asset, and every row behind them."""
    from backend.maintenance.performance import sheets

    try:
        file, name = sheets.write(m, start, end, position_id or None, location_id or None)
    except NotFound:
        return JSONResponse(status_code=404, content={"detail": "Not found."})
    except Invalid as err:
        return JSONResponse(status_code=422, content={"detail": client_message(err)})
    return StreamingResponse(iter(lambda: file.read(1024 * 1024), b""), media_type=sheets.MEDIA_TYPE,
                             headers={"Content-Disposition": f'attachment; filename="{name}"',
                                      "Cache-Control": "no-store"})
