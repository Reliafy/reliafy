"""Maintenance routes: putting a visit off, skipping it, its notice and working days, what comes back
into service, and spreading first dates (backend/maintenance/visit_moves.py, working_days.py,
service_return.py, first_dates.py)."""

from __future__ import annotations

from fastapi import Body, Depends, HTTPException
from fastapi.responses import JSONResponse

from backend.db import get_session
from backend.maintenance.report_requests import named
from backend.maintenance.service import Maintenance
from backend.routers.maintenance._base import _run, maintenance, maintenance_write, router
from backend.services.access import AccessCtx, get_access


class _Names:
    """Who moved a visit, by name (``by_name`` beside each ``by``): the member's in this workspace, or None
    for somebody no longer in it."""

    def __init__(self, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)):
        self.session, self.ctx, self.found = session, ctx, {}

    def _of(self, row: dict) -> dict:
        uid = row["by"]
        if uid not in self.found:
            self.found[uid] = named(self.session, self.ctx, uid) if uid else None
        return {**row, "by_name": self.found[uid]}

    def on(self, view):
        if isinstance(view, list):
            return [self.on(x) for x in view]
        if not isinstance(view, dict):
            return view
        out = {k: self.on(v) for k, v in view.items()}
        return self._of(out) if "by" in out else out

    def run(self, fn, *args) -> JSONResponse:
        return _run(lambda: self.on(fn(*args)))


@router.get("/visits/{target_id}")
def get_visit(target_id: str, m: Maintenance = Depends(maintenance), who: _Names = Depends()) -> JSONResponse:
    """The next visit of a task, a work package or an open job (its id): the date it's due, its original
    date, every time it was put off, what a skip would do, what the law requires on it, and its
    settings. can false (with why) when there's nothing to move."""
    return who.run(m.visit, target_id)


@router.get("/visits/{target_id}/history")
def visit_history(target_id: str, limit: int = 50, m: Maintenance = Depends(maintenance),
                  who: _Names = Depends()) -> JSONResponse:
    """A task's or package's visits, newest first: done, skipped or open, each with its original date,
    every deferral, and whether it was done inside its original window."""
    return who.run(m.visit_history, target_id, limit)


@router.post("/visits/{target_id}/defer")
def defer_visit(target_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write),
                who: _Names = Depends()) -> JSONResponse:
    """Put the next visit off: {to (a date) or to_reading, reason, legal_ok? (needed when a law,
    regulation or standard requires a task on it)}."""
    return who.run(m.defer_visit, target_id, body.get("to"), body.get("reason"), body.get("to_reading"),
                   body.get("legal_ok") is True)


@router.post("/visits/{target_id}/skip")
def skip_visit(target_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write),
               who: _Names = Depends()) -> JSONResponse:
    """Don't hold the next visit: {reason, legal_ok?, passed_too?}. The next one is the next in its
    pattern. A package's others that have passed stay owed, unless passed_too."""
    return who.run(m.skip_visit, target_id, body.get("reason"), body.get("legal_ok") is True,
                   body.get("passed_too") is True)


@router.post("/visits/{target_id}/put-back")
def put_visit_back(target_id: str, m: Maintenance = Depends(maintenance_write),
                   who: _Names = Depends()) -> JSONResponse:
    """Undo the last deferral or skip of the next visit."""
    return who.run(m.put_visit_back, target_id)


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
