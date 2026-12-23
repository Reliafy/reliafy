"""Maintenance webhooks: the addresses a workspace has told when something happens
(Settings > Webhooks), and the private route the job queue calls to send them.

Making and changing them is for the app only, and only for whoever runs the
workspace: its owner, a team's owner, an administrator on a server with its own
accounts. Anyone else in the workspace sees which hosts are told what. See
``backend/services/webhooks.py`` and docs/api.md ("Webhooks").
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Body, Depends, Header
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from backend import config
from backend.db import get_session
from backend.errors import client_message
from backend.maintenance import webhook_events, webhook_runner
from backend.maintenance.runtime import get_store
from backend.maintenance.service import Maintenance
from backend.routers.maintenance import maintenance, WriteDenied
from backend.services import access as access_service
from backend.services import billing, compute_queue, oidc, teams, webhooks
from backend.services.access import AccessCtx, get_access

logger = logging.getLogger(__name__)
router = APIRouter()

PRO_REQUIRED = "Webhooks are part of Pro. Upgrade to have other systems told when maintenance work changes."
NOT_YOURS = "Only the workspace's owner or an administrator can change its webhooks."


def _manages(db, ctx: AccessCtx) -> bool:
    if ctx.is_personal:
        return True
    team = teams.get_team(db, ctx.workspace, ctx.uid)
    return team is not None and teams.role_of(team, ctx.uid) == "owner"


def reader(ctx: AccessCtx = Depends(get_access), _m: Maintenance = Depends(maintenance)) -> AccessCtx:
    """Anyone who may open this workspace's Maintenance (its own gate refuses the others)."""
    return ctx


def owner(ctx: AccessCtx = Depends(reader), db=Depends(get_session)) -> AccessCtx:
    """Whoever runs the workspace, whatever its plan: they can always delete one."""
    if not _manages(db, ctx):
        raise WriteDenied(403, {"detail": NOT_YOURS})
    return ctx


def manager(ctx: AccessCtx = Depends(owner), db=Depends(get_session)) -> AccessCtx:
    """Whoever may change the workspace's webhooks, on a plan that has them."""
    denied = access_service.workspace_write_denial(ctx)
    if denied is not None:
        raise WriteDenied(*denied)
    if not billing.api_access_allowed(db, ctx.user):
        raise WriteDenied(402, {"detail": PRO_REQUIRED, "code": "pro_required", "upgrade": True})
    return ctx


async def refused_handler(request, exc: webhooks.WebhookError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"detail": client_message(exc)})


def _changed(ctx: AccessCtx, doc: dict, **more) -> dict:
    webhook_runner.changed(ctx.write_owner)
    return {"webhook": webhooks.public(doc, manager=True), **more}


@router.get("/api/maintenance/webhooks")
def list_webhooks(ctx: AccessCtx = Depends(reader), db=Depends(get_session)) -> dict:
    """The workspace's webhooks, and whether the caller can change them. ``plan``: whether
    the workspace's plan has them."""
    manages = _manages(db, ctx)
    on_plan = billing.api_access_allowed(db, ctx.user) if manages else True
    return {"plan": on_plan, "can_manage": manages and on_plan and access_service.workspace_write_denial(ctx) is None,
            "events": [{"type": t, "label": label} for t, label in webhook_events.EVENT_TYPES.items()],
            "limit": webhooks.MAX_ENDPOINTS, "retry_minutes": [int(r.total_seconds() // 60) for r in webhooks.RETRY_AFTER],
            "webhooks": [webhooks.public(d, manages) for d in webhooks.endpoints(db, ctx.write_owner)]}


@router.post("/api/maintenance/webhooks")
def create_webhook(body: dict = Body(...), ctx: AccessCtx = Depends(manager), db=Depends(get_session)) -> dict:
    """A new webhook: ``{url, events}``. ``secret`` is in this answer and no other."""
    doc, secret = webhooks.create(db, ctx.write_owner, ctx.uid, body.get("url"), body.get("events"),
                                  webhook_events.EVENT_TYPES, webhook_runner.position(get_store()))
    return _changed(ctx, doc, secret=secret)


@router.patch("/api/maintenance/webhooks/{webhook_id}")
def update_webhook(webhook_id: str, body: dict = Body(...), ctx: AccessCtx = Depends(manager),
                   db=Depends(get_session)) -> dict:
    """Change a webhook's ``url`` or ``events``."""
    return _changed(ctx, webhooks.update(db, ctx.write_owner, webhook_id, webhook_events.EVENT_TYPES,
                                         url=body.get("url"), events=body.get("events")))


@router.delete("/api/maintenance/webhooks/{webhook_id}")
def delete_webhook(webhook_id: str, ctx: AccessCtx = Depends(owner), db=Depends(get_session)) -> dict:
    webhooks.delete(db, ctx.write_owner, webhook_id)
    return {"deleted": webhook_id}


@router.post("/api/maintenance/webhooks/{webhook_id}/pause")
def pause_webhook(webhook_id: str, ctx: AccessCtx = Depends(manager), db=Depends(get_session)) -> dict:
    return {"webhook": webhooks.public(webhooks.pause(db, ctx.write_owner, webhook_id), manager=True)}


@router.post("/api/maintenance/webhooks/{webhook_id}/resume")
def resume_webhook(webhook_id: str, body: dict = Body(...), ctx: AccessCtx = Depends(manager),
                   db=Depends(get_session)) -> dict:
    """Turn it back on: ``from`` "last" (the event it stopped at) or "now"."""
    return _changed(ctx, webhooks.resume(db, ctx.write_owner, webhook_id, body.get("from"),
                                         webhook_runner.position(get_store())))


@router.post("/api/maintenance/webhooks/{webhook_id}/secret")
def replace_webhook_secret(webhook_id: str, ctx: AccessCtx = Depends(manager), db=Depends(get_session)) -> dict:
    """Make a new signing secret, shown in this answer and no other."""
    doc, secret = webhooks.new_secret(db, ctx.write_owner, webhook_id)
    return {"webhook": webhooks.public(doc, manager=True), "secret": secret}


@router.post("/api/maintenance/webhooks/{webhook_id}/test")
def test_webhook(webhook_id: str, ctx: AccessCtx = Depends(manager), db=Depends(get_session)) -> dict:
    """Send a test event now, once: what came back."""
    workspace = webhook_runner.workspace_of(db, ctx.write_owner)
    return webhooks.send_test(db, ctx.write_owner, webhook_id,
                              lambda id, at: webhook_events.test_body(id, at, workspace))


@router.get("/api/maintenance/webhooks/{webhook_id}/deliveries")
def webhook_deliveries(webhook_id: str, limit: int = 50, ctx: AccessCtx = Depends(manager),
                       db=Depends(get_session)) -> dict:
    """What was sent, newest first, kept for 30 days."""
    return {"deliveries": webhooks.deliveries(db, ctx.write_owner, webhook_id, limit)}


@router.post(webhook_runner.PATH, include_in_schema=False)
async def run_webhooks(body: dict = Body(...), authorization: str | None = Header(default=None),
                       db=Depends(get_session)) -> JSONResponse:
    """The queue's call: send one workspace's waiting events. Accepted only with a
    Google-signed ID token of the queue's own account for this address."""
    try:
        oidc.verify(authorization, audience=compute_queue.own_url(webhook_runner.PATH),
                    service_account=config.COMPUTE_INVOKER_SA)
    except oidc.Rejected as exc:
        logger.warning("Rejected webhook run: %s", exc)
        return JSONResponse(status_code=401, content={"detail": "Unauthorized."})
    return JSONResponse(content=await run_in_threadpool(
        lambda: webhook_runner.run_queued(db, get_store(), str(body.get("workspace") or ""))))
