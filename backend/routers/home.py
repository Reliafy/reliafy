"""``GET /api/home/summary`` — everything Home shows, in one request.

Home used to read fourteen lists on load (every kind of model, the datasets,
diagrams, forecasts, strategy analyses, tracked fleets, what changed, and
Maintenance's access, overview and RCM rollup). On a slow server they queued
behind each other. This answers them all at once, each part exactly what its
own endpoint answers (the same handler or payload function, so the numbers
can't drift), read side by side in a few threads. The one exception is the
datasets: Home shows their names, rows and dates, so it reads those
(``list_datasets_brief``) and not the Data list's tags, which read every table
a fresh server hasn't seen.

``sections`` holds each part that was read; ``errors`` names each part that
failed, with a sentence, so Home shows that card's error (with Try again) and
draws the rest: one part failing is never a 500. ``maintenance`` says whether
this viewer has Reliafy Maintenance (the menu's check); without it the
Maintenance parts aren't read at all, only what an account with the asset tree
alone has: the assets and failure reports it changed, and its open reports.
"""

from __future__ import annotations

import contextvars
import logging
import time
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, Depends, Response

from backend.optional import noted
from backend.db import get_session
from backend.maintenance.access import access_of, allowed, tree_allowed
from backend.maintenance.recent_work import open_reports, recent_assets, recent_work
from backend.routers import alt, degradation, fleet, joint, maintainability, models, predictions, rbds, recurrent, reports, strategy
from backend.routers import maintenance as maintenance_router
from backend.routers import workspace_changes as changes_router
from backend.services.access import AccessCtx, get_access

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/home")

# Parts read side by side. Few: the server is small, and each part already
# makes several database reads of its own.
WORKERS = 4

# What a failed part says (Home shows it in that section's error card).
FAILED = {
    "changes": "Couldn't load what changed.",
    "maintenance_overview": "Couldn't load your maintenance work.",
    "rcm_rollup": "Couldn't load the RCM.",
    "maintenance_recent": "Couldn't load your recent maintenance work.",
    "approvals": "Couldn't load what waits for your approval.",
    "open_reports": "Couldn't load your open failure reports.",
    "requests": "Couldn't load the new requests.",
}


def _parts(session, ctx: AccessCtx, maintenance_on: bool, rcm=None, horizon_days: int = 30) -> dict:
    """Each part's name and how to read it: the endpoint's own handler or payload
    function. ``rcm``: a future of the workspace's RCM (Maintenance.rcm_all), read
    once for the RCM rollup and What changed, which both need all of it."""
    rcm_read = (lambda: rcm.result()) if rcm is not None else (lambda: None)
    parts = {
        "models": lambda: models.list_models(session=session, ctx=ctx),
        "alt_models": lambda: alt.list_models(session=session, ctx=ctx),
        "recurrent_models": lambda: recurrent.list_models(session=session, ctx=ctx),
        "degradation_models": lambda: degradation.list_models(session=session, ctx=ctx),
        "joint_models": lambda: joint.list_models(session=session, ctx=ctx),
        # Home shows a dataset's name, rows and date: not the Data list's tags.
        "datasets": lambda: models.list_datasets_brief(session, ctx),
        "rbds": lambda: rbds.list_rbds(session=session, ctx=ctx),
        "fleets": lambda: fleet.list_fleets(session=session, ctx=ctx),
        "strategy_analyses": lambda: strategy.list_analyses(session=session, ctx=ctx),
        "tracked_fleets": lambda: fleet.list_tracked_fleets(session=session, ctx=ctx),
        "predictions": lambda: predictions.list_predictions(session=session, ctx=ctx),
        "maintainability_predictions": lambda: maintainability.list_predictions(session=session, ctx=ctx),
        "reports": lambda: reports.list_reports(session=session, ctx=ctx),
        "changes": lambda: changes_router.changes_payload(session, ctx, rcm_all=_shared(ctx, rcm)),
    }
    if maintenance_on:
        # A Maintenance of its own for each part, as two requests would have.
        parts["maintenance_overview"] = lambda: maintenance_router.overview_payload(
            maintenance_router.maintenance(ctx), tree=False, horizon_days=horizon_days)
        parts["rcm_rollup"] = lambda: maintenance_router.rcm_rollup(
            session, ctx, maintenance_router.maintenance(ctx), rcm=rcm_read())
        # The packages and tasks this viewer changed lately, for Recent.
        parts["maintenance_recent"] = lambda: recent_work(maintenance_router.maintenance(ctx), ctx.uid)
        # The requests waiting for this person's answer: "Waiting for me".
        parts["approvals"] = lambda: maintenance_router.maintenance(ctx).approvals_waiting_for_me()
        parts["open_reports"] = lambda: open_reports(maintenance_router.maintenance(ctx), me=ctx.user)
        # The requests nobody has answered, for whoever can answer them (as the menu's number is).
        if access_of(ctx).edit:
            parts["requests"] = lambda: maintenance_router.maintenance(ctx).requests_waiting()
    elif tree_allowed(ctx.user):
        parts["maintenance_recent"] = lambda: recent_assets(maintenance_router.tree_maintenance(ctx), ctx.uid)
        parts["open_reports"] = lambda: open_reports(maintenance_router.tree_maintenance(ctx), me=ctx.user)
    return parts


def _shared(ctx: AccessCtx, rcm) -> dict | None:
    """The RCM read once, as What changed takes it ({organisation: it}); None (it reads
    its own) without Maintenance or when the read failed."""
    if rcm is None:
        return None
    try:
        return {ctx.write_owner: rcm.result()}
    except Exception:
        noted("routers.home._shared")
        return None


def _timed(fn, took: dict, name: str):
    def run():
        start = time.perf_counter()
        try:
            return fn()
        finally:
            took[name] = time.perf_counter() - start
    return run


def build_summary(session, ctx: AccessCtx, took: dict | None = None, horizon_days: int = 30) -> dict:
    """``took`` (optional): filled with each part's seconds, for the Server-Timing header.
    ``horizon_days``: how far ahead the maintenance overview's ``due`` looks (0–366; the
    viewer's Horizon choice on Home)."""
    maintenance_on = allowed(ctx)
    sections: dict = {}
    errors: dict = {}
    took = {} if took is None else took
    with ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="home") as pool:
        # The RCM first, so the parts waiting on it never wait on a free thread.
        rcm = pool.submit(contextvars.copy_context().run, _timed(
            lambda: maintenance_router.maintenance(ctx).rcm_all(shared=True), took, "rcm")) if maintenance_on else None
        parts = _parts(session, ctx, maintenance_on, rcm, horizon_days)
        # Each part runs in a copy of this request's context, as it would in its own request.
        futures = {name: pool.submit(contextvars.copy_context().run, _timed(fn, took, name))
                   for name, fn in parts.items()}
        for name, future in futures.items():
            try:
                sections[name] = future.result()
            except Exception:
                logger.exception("Home summary: %s failed", name)
                errors[name] = FAILED.get(name, "Couldn't load this list.")
    return {"maintenance": maintenance_on, "sections": sections, "errors": errors}


@router.get("/summary")
def home_summary(response: Response, horizon_days: int = 30, session=Depends(get_session),
                 ctx: AccessCtx = Depends(get_access)) -> dict:
    took: dict = {}
    out = build_summary(session, ctx, took, horizon_days)
    # What each part took (the browser's network panel shows it), for finding the slow one.
    response.headers["Server-Timing"] = ", ".join(
        f"{name.replace('_', '-')};dur={1000 * sec:.0f}" for name, sec in sorted(took.items()))
    return out
