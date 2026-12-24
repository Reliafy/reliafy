"""Maintenance routes: the calendar, the hours each week needs, and the hours each trade has
(backend/maintenance/work_calendar.py)."""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse

from backend.maintenance.service import Maintenance
from backend.routers.maintenance._base import WORK_ORDERS, _run, maintenance, maintenance_write, router


@router.get("/calendar", dependencies=WORK_ORDERS)
def get_calendar(start: str | None = None, end: str | None = None, on: str | None = None, trade: str | None = None,
                 per_day: int | None = None, visits: bool = True, person: str | None = None, priority: str | None = None,
                 m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """Open jobs and coming visits by day, with days off and shutdowns: ``start`` to ``end`` (62 days at most),
    narrowed by ``on`` (an asset or a place), ``trade``, ``person`` and ``priority`` (as the list of work orders);
    ``visits`` false: the jobs alone, which is quick.
    MCP and CLI: maintenance calendar.show."""
    return _run(m.calendar, start, end, on, trade, per_day, visits, person, priority)


@router.get("/calendar/work-ahead", dependencies=WORK_ORDERS)
def get_work_ahead(weeks: int | None = None, on: str | None = None, trade: str | None = None,
                   person: str | None = None, priority: str | None = None, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The hours each week needs by trade, against the hours each trade has. MCP and CLI: maintenance
    calendar.work_ahead."""
    return _run(m.work_ahead, weeks, on, trade, person, priority)


@router.put("/calendar/hours", dependencies=WORK_ORDERS)
def set_trade_hours(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """The hours a week each trade has: {hours: {trade: hours, or null to clear}}. MCP and CLI: maintenance
    trade_hours.set."""
    return _run(m.set_trade_hours, body.get("hours"))
