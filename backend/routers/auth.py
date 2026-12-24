"""Authentication-related API routes."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Body, Depends, Header
from fastapi.responses import JSONResponse

from backend.auth import current_user_doc, get_current_user
from backend.db import get_session
from backend.services import access as access_service
from backend.services import billing as billing_service
from backend.services import currency
from backend.services import roles as roles_service
from backend.services import samples as samples_service
from backend.services import shares as shares_service
from backend.services import teams as teams_service
from backend.services import time_zones
from backend.errors import client_message

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)


@router.post("/samples/restore")
def restore_samples(user: dict = Depends(current_user_doc), session=Depends(get_session)) -> dict:
    """Un-hide every dismissed sample for this user (samples are shared and
    read-only, so restoring is just clearing the per-user hide list)."""
    session.users.update_one({"_id": user["uid"]}, {"$set": {"hidden_samples": []}})
    return {"ok": True}


@router.post("/samples/remove")
def remove_samples(user: dict = Depends(current_user_doc), session=Depends(get_session)) -> dict:
    """Hide every shared sample for this user (the inverse of restore). Only the
    per-user hide list is touched; the shared samples stay for everyone else."""
    hidden = samples_service.hide_all_samples(session, user["uid"])
    return {"ok": True, "hidden": hidden}


@router.get("/me")
def me(user: dict = Depends(current_user_doc), session=Depends(get_session)) -> dict:
    """Return the signed-in user's profile (and upsert it on first login).

    Also grants the one-time free starter credit, claims shares waiting for
    this (verified) address, lists team invitations and offers of a
    team awaiting this user's answer, and attaches the plan/credit snapshot so the UI can show it
    immediately.
    """
    billing_service.ensure_starter_grant(session, user["uid"])
    shares_service.claim_pending(session, user)
    acct = billing_service.account(session, user["uid"])
    profile = session.users.find_one({"_id": user["uid"]}, {"time_zone": 1, "currency_symbol": 1}) or {}
    return {
        **user,
        "time_zone": time_zones.zone_name(profile.get("time_zone")),
        "currency_symbol": currency.symbol(profile.get("currency_symbol")),
        "plan": acct["active_plan"],
        "admin": billing_service.is_admin_user(user),
        "credit_cents": acct["credit_cents"],
        "teams": [
            teams_service.summary(session, t, user, billing_service)
            for t in access_service.user_teams(session, user["uid"])
        ],
        "team_invites": teams_service.pending_invites(session, user),
        "team_offers": teams_service.pending_offers(session, user, billing_service),
    }


@router.get("/me/bootstrap")
def bootstrap(user: dict = Depends(current_user_doc), signed_in: dict = Depends(get_current_user),
              session=Depends(get_session), x_workspace_id: str | None = Header(default=None)) -> dict:
    """Everything the app's frame reads once a session, in one request:
    ``{"parts": {...}, "errors": {...}}``. Each part is exactly what its own
    route answers (``me``, ``roles``, ``time_zone``, ``currency``, ``teams``,
    ``invites``, ``extensions``, ``maintenance_access``), so the app reads a part
    from here first and from its route after (a refresh, a workspace switch).
    A part that fails is named in ``errors`` with the rest still answered; the
    app then reads it from its own route. Those routes stay for every other caller."""
    from backend import extensions
    from backend.maintenance.access import access_payload

    parts: dict = {}
    errors: dict = {}

    def part(name, fn):
        try:
            parts[name] = fn()
        except Exception:
            logger.exception("Bootstrap: %s failed", name)
            errors[name] = "Couldn't load this part."

    part("me", lambda: me(user=user, session=session))
    if "me" in parts:
        # The profile already carries these, read the way their own routes read them.
        profile = parts["me"]
        parts["time_zone"] = {"time_zone": profile["time_zone"]}
        parts["currency"] = {"currency_symbol": profile["currency_symbol"]}
        parts["teams"] = {"teams": profile["teams"]}
        parts["invites"] = {"invites": profile["team_invites"], "offers": profile["team_offers"]}
    part("roles", lambda: get_roles(user=user, session=session, x_workspace_id=x_workspace_id))
    part("extensions", lambda: {"mounts": extensions.visible_mounts(signed_in)})
    # Of the workspace asked for, as its own route answers (a team's plan is its owner's).
    part("maintenance_access", lambda: access_payload(
        access_service.get_access(user=signed_in, session=session, x_workspace_id=x_workspace_id)))
    return {"parts": parts, "errors": errors}


@router.get("/me/time-zone")
def get_time_zone(user: dict = Depends(current_user_doc), session=Depends(get_session)) -> dict:
    """The personal workspace's time zone (an IANA name), or null: UTC."""
    doc = session.users.find_one({"_id": user["uid"]}, {"time_zone": 1}) or {}
    return {"time_zone": time_zones.zone_name(doc.get("time_zone"))}


@router.put("/me/time-zone")
def put_time_zone(time_zone: str | None = Body(default=None, embed=True),
                  user: dict = Depends(current_user_doc), session=Depends(get_session)):
    """Set the personal workspace's time zone ("Australia/Brisbane"); null or ""
    clears it. Calendar days (today, due, overdue) follow it."""
    try:
        return {"time_zone": time_zones.set_personal(session, user["uid"], time_zone)}
    except time_zones.BadTimeZone as err:
        return JSONResponse(status_code=422, content={"detail": client_message(err)})


@router.get("/me/roles")
def get_roles(user: dict = Depends(current_user_doc), session=Depends(get_session),
              x_workspace_id: str | None = Header(default=None)) -> dict:
    """What the user does, and what the active workspace uses: together they
    shape the menu. ``{"roles": [...], "offer": bool, "uses": {"risk": bool}}``.
    No roles is everything shown; ``offer`` says to ask (once, new users);
    ``uses`` turns on the entries a workspace sees only once it has used them."""
    out = roles_service.of_user(session, user["uid"])
    workspace = (x_workspace_id or access_service.PERSONAL).strip() or access_service.PERSONAL
    owner = user["uid"]
    if workspace != access_service.PERSONAL:
        teams = access_service.user_teams(session, user["uid"])
        owner = access_service.team_principal(workspace) if any(t["_id"] == workspace for t in teams) else None
    out["uses"] = roles_service.uses(session, owner)
    return out


@router.put("/me/roles")
def put_roles(roles: list | None = Body(default=None, embed=True),
              user: dict = Depends(current_user_doc), session=Depends(get_session)):
    """Save the roles, in the order picked (the first is the primary role);
    ``[]`` shows everything."""
    try:
        return roles_service.save(session, user["uid"], roles)
    except roles_service.BadRoles as err:
        return JSONResponse(status_code=422, content={"detail": client_message(err)})


@router.post("/me/roles/dismiss")
def dismiss_roles_offer(user: dict = Depends(current_user_doc), session=Depends(get_session)) -> dict:
    """"Not now" to the one-time question: it isn't asked again."""
    return roles_service.dismiss_offer(session, user["uid"])


@router.get("/me/currency")
def get_currency(user: dict = Depends(current_user_doc), session=Depends(get_session)) -> dict:
    """The personal workspace's currency symbol (shown in front of costs)."""
    doc = session.users.find_one({"_id": user["uid"]}, {"currency_symbol": 1}) or {}
    return {"currency_symbol": currency.symbol(doc.get("currency_symbol"))}


@router.put("/me/currency")
def put_currency(currency_symbol: str | None = Body(default=None, embed=True),
                 user: dict = Depends(current_user_doc), session=Depends(get_session)):
    """Set the personal workspace's currency symbol ("€"); null or "" sets it
    back to "$". It labels costs only: nothing is converted."""
    try:
        return {"currency_symbol": currency.set_personal(session, user["uid"], currency_symbol)}
    except currency.BadCurrency as err:
        return JSONResponse(status_code=422, content={"detail": client_message(err)})
