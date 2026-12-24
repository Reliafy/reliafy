"""Teams API: create/manage shared workspaces."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from backend.auth import get_current_user
from backend.db import get_session
from backend.services import billing as billing_service
from backend.services import currency
from backend.services import teams as teams_service
from backend.services import time_zones
from backend.errors import client_message

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/teams")

_PRO_MSG = "Creating a team requires a Pro plan."


def _team_or_404(session, team_id: str, uid: str):
    team = teams_service.get_team(session, team_id, uid)
    if team is None:
        return None, JSONResponse(status_code=404, content={"detail": "Team not found."})
    return team, None


def _owner_only(team, uid: str):
    if teams_service.role_of(team, uid) != "owner":
        return JSONResponse(status_code=403, content={"detail": "Only the team owner can do that."})
    return None


@router.post("")
def create_team(
    name: str = Body(..., embed=True),
    session=Depends(get_session),
    user: dict = Depends(get_current_user),
) -> JSONResponse:
    from backend import config

    if config.BILLING_ENABLED and not billing_service.is_admin_user(user):
        if not billing_service.account(session, user["uid"])["is_pro"]:
            return JSONResponse(
                status_code=402,
                content={"detail": _PRO_MSG, "code": "pro_required", "upgrade": True},
            )
    try:
        team = teams_service.create_team(session, name, user)
    except teams_service.TeamError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": client_message(exc)})
    return JSONResponse(content=teams_service.summary(session, team, user, billing_service))


@router.get("")
def list_teams(session=Depends(get_session), user: dict = Depends(get_current_user)) -> dict:
    from backend.services import access

    return {
        "teams": [
            teams_service.summary(session, t, user, billing_service)
            for t in access.user_teams(session, user["uid"])
        ]
    }


@router.get("/invites")
def list_invites(session=Depends(get_session), user: dict = Depends(get_current_user)) -> dict:
    """What waits for the signed-in user's answer: ``invites``, the team
    invitations to their (verified) address, and ``offers``, the teams they're
    in whose owner asks them to be the owner."""
    return {
        "invites": teams_service.pending_invites(session, user),
        "offers": teams_service.pending_offers(session, user, billing_service),
    }


@router.post("/invites/{team_id}/accept")
def accept_invite(
    team_id: str, session=Depends(get_session), user: dict = Depends(get_current_user)
) -> JSONResponse:
    """Join a team that invited the signed-in user's address."""
    try:
        team = teams_service.accept_invite(session, team_id, user)
    except teams_service.TeamError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": client_message(exc)})
    return JSONResponse(content=teams_service.summary(session, team, user, billing_service))


@router.post("/invites/{team_id}/decline")
def decline_invite(
    team_id: str, session=Depends(get_session), user: dict = Depends(get_current_user)
) -> JSONResponse:
    """Turn down a team's invitation to the signed-in user's address."""
    try:
        teams_service.decline_invite(session, team_id, user)
    except teams_service.TeamError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": client_message(exc)})
    return JSONResponse(content={"ok": True})


@router.get("/{team_id}")
def get_team(
    team_id: str, session=Depends(get_session), user: dict = Depends(get_current_user)
) -> JSONResponse:
    team, err = _team_or_404(session, team_id, user["uid"])
    if err:
        return err
    return JSONResponse(content=teams_service.detail(session, team, user, billing_service))


@router.patch("/{team_id}")
def rename_team(
    team_id: str,
    name: str = Body(..., embed=True),
    session=Depends(get_session),
    user: dict = Depends(get_current_user),
) -> JSONResponse:
    team, err = _team_or_404(session, team_id, user["uid"])
    if err:
        return err
    if denied := _owner_only(team, user["uid"]):
        return denied
    try:
        team = teams_service.rename_team(session, team, name)
    except teams_service.TeamError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": client_message(exc)})
    return JSONResponse(content=teams_service.summary(session, team, user, billing_service))


@router.put("/{team_id}/time-zone")
def set_time_zone(
    team_id: str,
    time_zone: str | None = Body(default=None, embed=True),
    session=Depends(get_session),
    user: dict = Depends(get_current_user),
) -> JSONResponse:
    """Set the team workspace's time zone (an IANA name; null or "" clears it:
    UTC). The owner sets it, as with the team's name."""
    team, err = _team_or_404(session, team_id, user["uid"])
    if err:
        return err
    if denied := _owner_only(team, user["uid"]):
        return denied
    try:
        name = time_zones.set_team(session, team["_id"], time_zone)
    except time_zones.BadTimeZone as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    return JSONResponse(content=teams_service.summary(session, {**team, "time_zone": name}, user, billing_service))


@router.put("/{team_id}/currency")
def set_currency(
    team_id: str,
    currency_symbol: str | None = Body(default=None, embed=True),
    session=Depends(get_session),
    user: dict = Depends(get_current_user),
) -> JSONResponse:
    """Set the team workspace's currency symbol (null or "" sets it back to
    "$"). The owner sets it, as with the team's time zone."""
    team, err = _team_or_404(session, team_id, user["uid"])
    if err:
        return err
    if denied := _owner_only(team, user["uid"]):
        return denied
    try:
        sym = currency.set_team(session, team["_id"], currency_symbol)
    except currency.BadCurrency as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    return JSONResponse(content=teams_service.summary(session, {**team, "currency_symbol": sym}, user, billing_service))


@router.delete("/{team_id}")
def delete_team(
    team_id: str, session=Depends(get_session), user: dict = Depends(get_current_user)
) -> JSONResponse:
    team, err = _team_or_404(session, team_id, user["uid"])
    if err:
        return err
    if denied := _owner_only(team, user["uid"]):
        return denied
    try:
        teams_service.end_offer_to_delete(session, team)
        teams_service.delete_team(session, team)
    except teams_service.TeamError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": client_message(exc)})
    return JSONResponse(content={"ok": True})


@router.post("/{team_id}/members")
def add_member(
    team_id: str,
    email: str = Body(..., embed=True),
    session=Depends(get_session),
    user: dict = Depends(get_current_user),
) -> JSONResponse:
    team, err = _team_or_404(session, team_id, user["uid"])
    if err:
        return err
    if denied := _owner_only(team, user["uid"]):
        return denied
    if (email or "").strip().lower() == (user.get("email") or "").strip().lower():
        return JSONResponse(status_code=400, content={"detail": "You're already in the team."})
    try:
        result = teams_service.add_member_or_invite(session, team, email, inviter=user)
    except teams_service.TeamError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": client_message(exc)})
    return JSONResponse(content=result)


@router.delete("/{team_id}/members/{member_uid}")
def remove_member(
    team_id: str,
    member_uid: str,
    session=Depends(get_session),
    user: dict = Depends(get_current_user),
) -> JSONResponse:
    team, err = _team_or_404(session, team_id, user["uid"])
    if err:
        return err
    if denied := _owner_only(team, user["uid"]):
        return denied
    try:
        teams_service.remove_member(session, team, member_uid)
    except teams_service.TeamError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": client_message(exc)})
    return JSONResponse(content={"ok": True})


@router.delete("/{team_id}/invites/{email}")
def remove_invite(
    team_id: str,
    email: str,
    session=Depends(get_session),
    user: dict = Depends(get_current_user),
) -> JSONResponse:
    team, err = _team_or_404(session, team_id, user["uid"])
    if err:
        return err
    if denied := _owner_only(team, user["uid"]):
        return denied
    teams_service.remove_invite(session, team, email)
    return JSONResponse(content={"ok": True})


@router.post("/{team_id}/offer")
def offer_team(
    team_id: str,
    member_uid: str = Body(..., embed=True),
    session=Depends(get_session),
    user: dict = Depends(get_current_user),
) -> JSONResponse:
    """Offer the team to one of its members: they become its owner if they
    accept. Answers with the team (``offer``: the offer as it stands)."""
    team, err = _team_or_404(session, team_id, user["uid"])
    if err:
        return err
    if denied := _owner_only(team, user["uid"]):
        return denied
    try:
        teams_service.offer_team(session, team, member_uid, user, billing_service)
    except teams_service.TeamError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": client_message(exc)})
    team, err = _team_or_404(session, team_id, user["uid"])
    return err or JSONResponse(content=teams_service.detail(session, team, user, billing_service))


@router.delete("/{team_id}/offer")
def take_back_offer(
    team_id: str, session=Depends(get_session), user: dict = Depends(get_current_user)
) -> JSONResponse:
    """The owner takes back an offer that hasn't been answered."""
    team, err = _team_or_404(session, team_id, user["uid"])
    if err:
        return err
    if denied := _owner_only(team, user["uid"]):
        return denied
    try:
        teams_service.take_back_offer(session, team)
    except teams_service.TeamError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": client_message(exc)})
    return JSONResponse(content={"ok": True})


@router.post("/{team_id}/offer/accept")
def accept_offer(
    team_id: str, session=Depends(get_session), user: dict = Depends(get_current_user)
) -> JSONResponse:
    """The member the team was offered to becomes its owner."""
    try:
        team = teams_service.accept_team(session, team_id, user, billing_service)
    except teams_service.TeamError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": client_message(exc)})
    return JSONResponse(content=teams_service.summary(session, team, user, billing_service))


@router.post("/{team_id}/offer/decline")
def decline_offer(
    team_id: str, session=Depends(get_session), user: dict = Depends(get_current_user)
) -> JSONResponse:
    """The member the team was offered to turns it down: nothing changes."""
    try:
        teams_service.decline_team(session, team_id, user)
    except teams_service.TeamError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": client_message(exc)})
    return JSONResponse(content={"ok": True})


@router.post("/{team_id}/leave")
def leave_team(
    team_id: str, session=Depends(get_session), user: dict = Depends(get_current_user)
) -> JSONResponse:
    team, err = _team_or_404(session, team_id, user["uid"])
    if err:
        return err
    try:
        teams_service.leave_team(session, team, user["uid"])
    except teams_service.TeamError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": client_message(exc)})
    return JSONResponse(content={"ok": True})
