"""Access, the overview, the tree and the event log."""

from __future__ import annotations

from fastapi import Depends
from fastapi.responses import JSONResponse

from backend.maintenance.access import access_payload
from backend.maintenance.service import Maintenance, summary, work_management_on
from backend.services.access import AccessCtx, get_access
from backend.routers.maintenance._base import maintenance, tree_maintenance, router, _run


@router.get("/access")
def access(ctx: AccessCtx = Depends(get_access)) -> dict:
    """Whether the caller may use Reliafy Maintenance (the app shows it if so), the
    asset tree and its failure reports (``tree``: every signed-in account), and
    whether they have graph access (the Data model page)."""
    return access_payload(ctx)


# ---- overview ----------------------------------------------------------------------

@router.get("/overview")
def overview(tree: bool = True, horizon_days: int = 30, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """late: the late work in the counts Home, Orders and Assets share (Maintenance.late_counts).
    package_limits: tasks their work package visits later than their own limits allow, not accepted.
    tree=false leaves the asset tree out (Home shows none of it: on a large workspace it is
    most of the answer). horizon_days: how far ahead due looks (default 30, at most 366)."""
    return _run(overview_payload, m, tree, horizon_days)


# How far ahead "due" looks at most, in whole days (the due list, Generate work orders, the
# overview, Home and the Assets list). The app's Horizon control says the limit; a value past it
# here is brought within it, and every answer says the horizon_days it used.
MAX_HORIZON_DAYS = 366


def horizon_days_within(days: int) -> int:
    return max(0, min(int(days), MAX_HORIZON_DAYS))


def overview_payload(m: Maintenance, tree: bool = True, horizon_days: int = 30) -> dict:
    """The overview's answer (also Home's summary, ``backend/routers/home.py``). It
    reads the graph, the workspace's today and the latest automated readings, so it's
    kept per process until one of those changes (read_cache.py). horizon_days: how far
    ahead ``due`` looks (0–366)."""
    from backend.maintenance.read_cache import cached

    on = work_management_on(m)
    days = horizon_days_within(horizon_days)
    key = ("overview", m.org, m.actor, tree, on, m.today(), m.time_zone, days)
    return cached(m.s, key, lambda: _overview(m, tree, on, days), series=True)


def _overview(m: Maintenance, tree: bool, on: bool, days: int = 30) -> dict:
    # Work management off: no to-do list (what's due, late, open work orders).
    (due, undated), wos = (m.due_and_undated(days), m.work_orders("open")) if on else (([], []), [])
    out = {"summary": summary(m), "time_zone": m.time_zone, "today": m.today(), "horizon_days": days}
    if tree:
        out["tree"] = m.tree()
    critical = m.critical_spares()
    # undated: tasks that can't be on the due list until their counter is added or read.
    return {**out, "due": due, "undated": undated, "open_work_orders": wos, "late": m.late_counts(wos, due),
            # How many are marked critical at all: none short out of none marked isn't an all-clear.
            "proposals": m.proposals("pending"), "critical_spares": [v for v in critical if v["short"]],
            "critical_marked": len(critical),
            "alarms": m.readings_past_alarm(), "package_limits": m.package_limit_alerts(), "work_management": on}


@router.get("/tree")
def tree(within: str | None = None, m: Maintenance = Depends(tree_maintenance)) -> JSONResponse:
    """The asset trees for the app's tree pane: every position once, flat, with what
    each row shows (status, and everything inside it rolled up), the locations, the
    spares placed at them and the items with no home. within: one asset alone (a
    position, or a place), as the Explorer opened on it shows it: nothing of any
    other asset, and no workspace summary."""
    if within:
        return _run(lambda: m.tree_rows(within))
    return _run(lambda: {"summary": summary(m), **m.tree_rows()})


@router.get("/events")
def events(limit: int = 100, since: int | None = None, type: str | None = None,
           m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The workspace's recent events, newest first (each with its seq); since a
    seq reads forward from it; type keeps one event type."""
    from backend.maintenance.imports.events import brief

    return _run(lambda: {"events": brief(m.s.events(m.org, max(1, min(limit, 500)), since, type or None))})


@router.get("/skipped")
def skipped(limit: int = 5, ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """Operators only: the events a graph passed over because they couldn't be
    projected (``backend/maintenance/skip_log.py``), counted and the latest few,
    for the operator page. Read from the database, so it covers every instance
    and survives restarts."""
    from backend.db import get_db
    from backend.maintenance import skip_log
    from backend.maintenance.service import PROJECTION_VERSION
    from backend.services import billing as billing_service

    if not billing_service.is_admin_user(ctx.user):
        return JSONResponse(status_code=403, content={"detail": "Operator accounts only."})
    return JSONResponse(content=skip_log.summary(get_db(), PROJECTION_VERSION, limit))
