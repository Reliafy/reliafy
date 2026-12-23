"""Maintenance routes: putting a visit off, skipping it, its notice and working days, what comes back
into service, and spreading first dates (backend/maintenance/visit_moves.py, working_days.py,
service_return.py, first_dates.py)."""

from __future__ import annotations

from fastapi import Body, Depends, HTTPException
from fastapi.responses import JSONResponse

from backend.maintenance.service import Maintenance
from backend.routers.maintenance._base import _run, maintenance, maintenance_write, router


@router.get("/visits/{target_id}")
def get_visit(target_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The next visit of a task, a work package or an open job (its id): the date it's due, its original
    date, every time it was put off, what a skip would do, what the law requires on it, and its
    settings. can false (with why) when there's nothing to move."""
    return _run(m.visit, target_id)


@router.get("/visits/{target_id}/history")
def visit_history(target_id: str, limit: int = 50, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """A task's or package's visits, newest first: done, skipped or open, each with its original date,
    every deferral, and whether it was done inside its original window."""
    return _run(m.visit_history, target_id, limit)


@router.post("/visits/{target_id}/defer")
def defer_visit(target_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Put the next visit off: {to (a date) or to_reading, reason, legal_ok? (needed when a law,
    regulation or standard requires a task on it)}."""
    return _run(m.defer_visit, target_id, body.get("to"), body.get("reason"), body.get("to_reading"),
                body.get("legal_ok") is True)


@router.post("/visits/{target_id}/skip")
def skip_visit(target_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Don't hold the next visit: {reason, legal_ok?}. The next one is the next in its pattern."""
    return _run(m.skip_visit, target_id, body.get("reason"), body.get("legal_ok") is True)


@router.post("/visits/{target_id}/put-back")
def put_visit_back(target_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Undo the last deferral or skip of the next visit."""
    return _run(m.put_visit_back, target_id)


@router.put("/visits/{target_id}/settings")
def set_visit_settings(target_id: str, body: dict = Body(...),
                       m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A task's or package's notice and non-working days: {notice_days? (null: the usual),
    non_working?: stay | before | after (null: as its place's working days say)}."""
    def go():
        out = m.visit_settings(target_id)
        if "non_working" in body:
            out = m.set_non_working(target_id, body["non_working"])
        return m.set_notice(target_id, body["notice_days"]) if "notice_days" in body else out
    return _run(go)


@router.post("/first-dates/spread")
def spread_first_dates(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """The same tasks or packages on several assets, begun evenly across their interval: {ids, start?
    (default today), dry_run? (default true: only the dates)}."""
    return _run(m.spread_first_dates, body.get("ids"), body.get("start"), body.get("dry_run", True) is not False)


@router.get("/working-days")
def get_working_days(location_id: str | None = None, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The working days, holidays and what a visit on a non-working day does, for the workspace or a place."""
    return _run(m.working_days, location_id)


@router.put("/working-days")
def set_working_days(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Set them: {days?, holidays?: [{from, to?, name?}], moves?: stay | before | after, location_id?,
    clear? (a place goes back to what it's inside uses; the workspace, to none)}."""
    return _run(m.set_working_days, body.get("days"), body.get("holidays"), body.get("moves"),
                body.get("location_id"), body.get("clear") is True)


@router.get("/{kind}/{target_id}/service-return")
def service_return(kind: str, target_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """What bringing a position or an item (kind positions or items) back into service would do to each
    task on it or inside it: its date kept, carried on, or started again."""
    if kind not in ("positions", "items"):
        raise HTTPException(status_code=404, detail="Not found.")
    return _run(m.service_return, target_id)
