"""Teams: shared workspaces whose artifacts every member can read and write.

A team's artifacts carry ``owner_id = "team:<team_id>"`` (see
``services/access.py``). Membership lives on the team doc. Adding someone
stages an invitation there; membership starts when the invitee, signed in
with that address verified, accepts it.

A team has one owner: ``owner_uid``, also the member whose role is "owner".
Handing the team to another member is an offer on the team doc
(``offer: {id, by, to, offered_at}``) which that member accepts or
declines. Nothing in the workspace moves: it belongs to the team.
"""

from __future__ import annotations

import unicodedata
import uuid

from backend import config
from backend.services import access
from backend.services import email as email_service
from backend.services import email_trust
from backend.services import rate_limit
from backend.services import currency, time_zones
from backend.clock import utc_now as _now

# Every collection whose documents a team's workspace owns (``owner_id``),
# Maintenance aside: deleting the team deletes them.
ARTIFACT_COLLECTIONS = (
    "datasets", "models", "rbds", "degradation_models",
    "tracked_items", "tracked_fleets", "strategy_analyses", "rcm_studies", "fleets",
    "outage_logs", "recurrent_models", "alt_models", "model_refits",
    "reliability_predictions", "fault_trees", "maintainability_predictions",
    "libraries", "library_records", "reports", "report_issues", "webhook_endpoints", "webhook_deliveries",
    "maintenance_rates", "maintenance_line_rates",
)

# Files made of a workspace's Maintenance data, kept a day
# (backend/maintenance/export_jobs.py): deleted with its team, by ``org``.
EXPORT_COLLECTIONS = ("maintenance_exports", "maintenance_export_chunks")

# Records kept by the id of a team artifact rather than by owner: deleted
# with that artifact's team. ``{collection: (field, artifact collection)}``.
DEPENDENT_COLLECTIONS = {
    "rbd_jobs": ("rbd_id", "rbds"),
    "fleet_alerts": ("fleet_id", "fleets"),
    "fleet_forecasts": ("fleet_id", "fleets"),
    "fleet_alert_events": ("fleet_id", "fleets"),
}


MAX_NAME = 80
MAX_EMAIL = 254

# Invites sent (added or staged) per window: per inviting user across all
# their teams, and per team.
INVITE_WINDOW_SECONDS = 3600
INVITES_PER_USER = 30
INVITES_PER_TEAM = 20
MAX_PENDING_INVITES = 100


class TeamError(ValueError):
    """Validation / permission failure with a user-facing message."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


ORG_MANAGED_MSG = "People join and leave the organisation on the Organisation page."
OWNER_CHANGED_MSG = "This team has a new owner now. Reload the page to see who."
NOT_A_MEMBER_MSG = "That person isn't a member."
ORG_OWNER_MSG = "The organisation's administrators run its team. Choose them on the Organisation page."


def _not_organisation(team: dict, message: str = ORG_MANAGED_MSG) -> None:
    """The organisation's own team (local accounts) is managed on the
    Organisation page: it can't be deleted, left, invited to or handed over
    here."""
    if team.get("organisation"):
        raise TeamError(message, 409)


def _norm_email(email: str | None) -> str:
    return (email or "").strip().lower()


def clean_name(name, what: str = "team") -> str:
    """A team name as stored: control characters (newlines, tabs, …) become
    spaces, whitespace collapses, and it must be 1–80 characters."""
    text = "".join(" " if unicodedata.category(ch)[0] == "C" else ch for ch in str(name or ""))
    text = " ".join(text.split())
    if not text:
        raise TeamError(f"The {what} needs a name.", 422)
    if len(text) > MAX_NAME:
        raise TeamError(f"Keep the {what} name to {MAX_NAME} characters or fewer.", 422)
    return text


def _display_name(name) -> str | None:
    """A member's display name as stored (from their sign-in profile, which
    they control): control characters removed and at most 80 characters."""
    return email_service.clean_text(name, MAX_NAME) or None


def _email_trusted(db, user: dict) -> bool:
    """Whether the signed-in user's address proves who they are: the token's
    ``email_verified`` when it has one, else a lookup (email_trust)."""
    if config.AUTH_DISABLED:
        return True
    flag = user.get("email_verified")
    if flag is None:
        return email_trust.verified(db, user.get("uid"))
    return flag is True


def _member(user: dict, role: str) -> dict:
    return {
        "uid": user["uid"],
        "email": user.get("email"),
        "name": _display_name(user.get("name")),
        "role": role,
        "added_at": _now(),
    }


def create_team(db, name: str, user: dict) -> dict:
    name = clean_name(name)
    team = {
        "_id": uuid.uuid4().hex,
        "name": name,
        "owner_uid": user["uid"],
        "members": [_member(user, "owner")],
        "invites": [],
        "created_at": _now(),
        "updated_at": _now(),
    }
    db.teams.insert_one(team)
    return team


def get_team(db, team_id: str, uid: str) -> dict | None:
    """The team, but only for members."""
    return db.teams.find_one({"_id": team_id, "members.uid": uid})


def role_of(team: dict, uid: str | None) -> str | None:
    for m in team.get("members", []):
        if m["uid"] == uid:
            return m.get("role")
    return None


def _named(team: dict, uid: str | None) -> str | None:
    """A member as the others see them: their name, else their address."""
    member = next((m for m in team.get("members", []) if m.get("uid") == uid), {})
    return _display_name(member.get("name")) or member.get("email")


def _iso(when) -> str | None:
    return when.isoformat() if hasattr(when, "isoformat") else None


def rename_team(db, team: dict, name: str) -> dict:
    name = clean_name(name)
    db.teams.update_one({"_id": team["_id"]}, {"$set": {"name": name, "updated_at": _now()}})
    return {**team, "name": name}


def delete_team(db, team: dict) -> None:
    """Delete the team and every artifact in its workspace."""
    _not_organisation(team)
    principal = access.team_principal(team["_id"])
    ids = {coll: [d["_id"] for d in db[coll].find({"owner_id": principal}, {"_id": 1})]
           for coll in {parent for _, parent in DEPENDENT_COLLECTIONS.values()}}
    for coll, (field, parent) in DEPENDENT_COLLECTIONS.items():
        if ids[parent]:
            db[coll].delete_many({field: {"$in": ids[parent]}})
    for coll in ARTIFACT_COLLECTIONS:
        db[coll].delete_many({"owner_id": principal})
    for coll in EXPORT_COLLECTIONS:  # the export first: one being made stops when it's gone
        db[coll].delete_many({"org": principal})
    db.teams.delete_one({"_id": team["_id"]})


def add_member_or_invite(db, team: dict, email: str, inviter: dict | None = None) -> dict:
    """Stage an invitation to the team for an email address.

    Membership starts only when the invitee, signed in with that address
    verified, accepts (``accept_invite``). The response is the same whether
    or not the address has an account, and the owner sees only the address
    they typed until the invitee accepts. The invitee gets an email (when
    SMTP is configured). Invites are rate-limited per inviting user and per
    team (429).
    """
    _not_organisation(team)
    email_lc = _norm_email(email)
    if not email_lc or "@" not in email_lc or len(email_lc) > MAX_EMAIL:
        raise TeamError("Enter a valid email address.", 422)
    if any(_norm_email(m.get("email")) == email_lc for m in team.get("members", [])):
        raise TeamError("That person is already a member.", 409)
    if any(i.get("email") == email_lc for i in team.get("invites", [])):
        raise TeamError("That email has already been invited.", 409)
    if len(team.get("invites", [])) >= MAX_PENDING_INVITES:
        raise TeamError(f"This team has {MAX_PENDING_INVITES} pending invites — remove some first.", 409)
    _consume_invite(db, team, inviter)

    invite = {"email": email_lc, "invited_by": team["owner_uid"], "invited_at": _now()}
    db.teams.update_one(
        {"_id": team["_id"]},
        {"$push": {"invites": invite}, "$set": {"updated_at": _now()}},
    )
    email_service.team_invite_pending(
        email_lc,
        (inviter or {}).get("name") or (inviter or {}).get("email") or "A Reliafy user",
        team["name"],
    )
    return {"status": "invited", "email": email_lc}


def _consume_invite(db, team: dict, inviter: dict | None, what: str = "invites") -> None:
    """Count one invite (or one offer of the team: it sends an email too)
    against the sender and the team; 429 past either."""
    keys = [(f"invite:team:{team['_id']}", INVITES_PER_TEAM)]
    if inviter and inviter.get("uid"):
        keys.insert(0, (f"invite:user:{inviter['uid']}", INVITES_PER_USER))
    for key, limit in keys:
        if not rate_limit.consume(db, key, limit, INVITE_WINDOW_SECONDS):
            minutes = max(1, rate_limit.retry_after(INVITE_WINDOW_SECONDS) // 60)
            raise TeamError(f"That's a lot of {what} in a short time — try again in {minutes} min.", 429)


def remove_member(db, team: dict, member_uid: str) -> None:
    _not_organisation(team)
    if member_uid == team["owner_uid"]:
        raise TeamError("The team's owner can't be removed. Make another member the owner first.")
    if role_of(team, member_uid) is None:
        raise TeamError(NOT_A_MEMBER_MSG, 404)
    result = db.teams.update_one(
        {"_id": team["_id"], "owner_uid": {"$ne": member_uid}},
        {"$pull": {"members": {"uid": member_uid}}, "$set": {"updated_at": _now()}},
    )
    if result.matched_count == 0:  # they became the owner meanwhile
        raise TeamError(OWNER_CHANGED_MSG, 409)
    # An offer to hand them the team goes with them (none can be made to
    # somebody who isn't a member, so this can't take away a new one).
    db.teams.update_one({"_id": team["_id"], "offer.to": member_uid}, {"$unset": {"offer": ""}})


def remove_invite(db, team: dict, email: str) -> None:
    db.teams.update_one(
        {"_id": team["_id"]},
        {"$pull": {"invites": {"email": _norm_email(email)}}, "$set": {"updated_at": _now()}},
    )


def leave_team(db, team: dict, uid: str) -> None:
    _not_organisation(team)
    if uid == team["owner_uid"]:
        raise TeamError("The owner can't leave. Make another member the owner first, or delete the team.")
    remove_member(db, team, uid)


def pending_invites(db, user: dict) -> list[dict]:
    """The teams that have invited this user's address and await an answer.

    Only for a verified address: anyone can create an account claiming any
    email, so an unverified one sees no invitations until it's verified."""
    email_lc = _norm_email(user.get("email"))
    if not email_lc or not _email_trusted(db, user):
        return []
    out = []
    for team in db.teams.find({"invites.email": email_lc}):
        if role_of(team, user["uid"]) is not None:
            continue
        invite = next((i for i in team.get("invites", []) if i.get("email") == email_lc), {})
        # Whoever sent it, while they're in the team (it may have a new owner since); else its owner.
        sender = invite.get("invited_by") if role_of(team, invite.get("invited_by")) else team.get("owner_uid")
        out.append({
            "team_id": team["_id"],
            "team_name": team.get("name"),
            "invited_by": _named(team, sender),
            "invited_at": _iso(invite.get("invited_at")),
        })
    return out


def accept_invite(db, team_id: str, user: dict) -> dict:
    """Join a team that invited this user's (verified) address."""
    email_lc = _norm_email(user.get("email"))
    if not email_lc or not _email_trusted(db, user):
        raise TeamError("Verify your email address to accept team invitations.", 403)
    team = db.teams.find_one({"_id": str(team_id), "invites.email": email_lc})
    if team is None:
        raise TeamError("Invitation not found.", 404)
    if role_of(team, user["uid"]) is None:
        db.teams.update_one(
            {"_id": team["_id"], "members.uid": {"$ne": user["uid"]}},
            {"$push": {"members": _member(user, "member")}, "$set": {"updated_at": _now()}},
        )
    db.teams.update_one({"_id": team["_id"]}, {"$pull": {"invites": {"email": email_lc}}})
    return db.teams.find_one({"_id": team["_id"]})


def decline_invite(db, team_id: str, user: dict) -> None:
    """Turn down a team's invitation to this user's (verified) address."""
    email_lc = _norm_email(user.get("email"))
    if not email_lc or not _email_trusted(db, user):
        raise TeamError("Verify your email address to answer team invitations.", 403)
    result = db.teams.update_one(
        {"_id": str(team_id), "invites.email": email_lc},
        {"$pull": {"invites": {"email": email_lc}}, "$set": {"updated_at": _now()}},
    )
    if result.matched_count == 0:
        raise TeamError("Invitation not found.", 404)


# ---- Handing the team to another member ------------------------------------------

NO_OFFER_MSG = ("There's no offer of this team waiting for your answer. It may have been taken back or "
                "already answered: reload the page to see.")


def _standing_offer(team: dict) -> dict | None:
    """The offer to make a member the team's owner, while it stands: made by
    whoever still owns the team, to somebody still in it."""
    offer = team.get("offer")
    if not offer or offer.get("by") != team.get("owner_uid") or role_of(team, offer.get("to")) is None:
        return None
    return offer


def _read_only_under(db, team: dict, uid: str, billing_service) -> bool:
    """Whether the team would be read-only with this member as its owner."""
    return access.team_frozen(db, {**team, "owner_uid": uid}, billing_service)


def _write_to(db, team: dict, uid: str) -> str | None:
    """The address to email a member at: their account's, once it's verified."""
    doc = db.users.find_one({"_id": uid}) or {}
    member = next((m for m in team.get("members", []) if m.get("uid") == uid), {})
    address = doc.get("email") or member.get("email")
    return address if address and email_trust.profile_flag(db, uid, doc) else None


def offer_team(db, team: dict, member_uid: str, owner: dict, billing_service) -> None:
    """Offer the team to one of its members. They become the owner only if
    they accept (``accept_team``); one offer at a time. The member gets an
    email, counted with the team's invitations."""
    _not_organisation(team, ORG_OWNER_MSG)
    if member_uid == team["owner_uid"]:
        raise TeamError("You already own this team.", 409)
    if role_of(team, member_uid) is None:
        raise TeamError(NOT_A_MEMBER_MSG, 404)
    standing = _standing_offer(team)
    if standing:
        raise TeamError(f"You've already offered this team to {_named(team, standing['to'])}. "
                        "Take that offer back first.", 409)
    _consume_invite(db, team, owner, "offers")
    now = _now()
    offer = {"id": uuid.uuid4().hex, "by": team["owner_uid"], "to": member_uid, "offered_at": now}
    result = db.teams.update_one(
        # As it was read above: the same owner, the member still in it, no other offer.
        {"_id": team["_id"], "owner_uid": team["owner_uid"], "members.uid": member_uid,
         "offer.id": (team.get("offer") or {}).get("id")},
        {"$set": {"offer": offer, "updated_at": now}},
    )
    if result.matched_count == 0:
        raise TeamError("The team changed while you were doing this. Reload the page and try again.", 409)
    email_service.team_offered(
        _write_to(db, team, member_uid) or "", _named(team, team["owner_uid"]) or "A Reliafy user", team["name"],
        read_only=_read_only_under(db, team, member_uid, billing_service))


def take_back_offer(db, team: dict) -> None:
    """The owner takes back the offer, if it hasn't been answered yet."""
    offer = _standing_offer(team)
    result = offer and db.teams.update_one(
        {"_id": team["_id"], "owner_uid": team["owner_uid"], "offer.id": offer["id"]},
        {"$unset": {"offer": ""}, "$set": {"updated_at": _now()}},
    )
    if not result or result.matched_count == 0:
        raise TeamError("That offer has already been answered or taken back. Reload the page to see the team as it is.", 409)


def end_offer_to_delete(db, team: dict) -> None:
    """Before the owner deletes the team: any offer to hand it over ends, so
    nobody becomes the owner of a team that's half deleted. Refused when a
    member has just accepted: the team is theirs now."""
    result = db.teams.update_one({"_id": team["_id"], "owner_uid": team["owner_uid"]}, {"$unset": {"offer": ""}})
    if result.matched_count == 0:
        raise TeamError(OWNER_CHANGED_MSG, 409)


def _offer_to(db, team_id: str, user: dict) -> tuple[dict, dict]:
    """The team and its offer, for the one member who may answer it; anyone
    else is told there's none."""
    if not _email_trusted(db, user):
        raise TeamError("Verify your email address to answer this offer.", 403)
    team = get_team(db, str(team_id), user["uid"])
    offer = _standing_offer(team) if team else None
    if team is None or offer is None or offer["to"] != user["uid"]:
        raise TeamError(NO_OFFER_MSG, 404)
    return team, offer


def accept_team(db, team_id: str, user: dict, billing_service) -> dict:
    """Become the team's owner; the owner until now stays as a member.

    The owner and both roles change in one update, which matches only the
    team as it was read: the same offer, owner and members. So an offer taken
    back, a member removed or a second answer at the same moment can't leave
    two owners, or none. When only the members changed (somebody joined),
    it's read and tried again.
    """
    uid = user["uid"]
    for _ in range(5):
        team, offer = _offer_to(db, team_id, user)
        members = [{**m, "role": "owner" if m["uid"] == uid else "member"} for m in team["members"]]
        result = db.teams.update_one(
            {"_id": team["_id"], "owner_uid": offer["by"], "offer.id": offer["id"], "members": team["members"]},
            {"$set": {"owner_uid": uid, "members": members, "updated_at": _now()}, "$unset": {"offer": ""}},
        )
        if result.matched_count:
            break
    else:
        raise TeamError("The team is changing right now. Try again in a moment.", 409)
    email_service.team_offer_answered(
        _write_to(db, team, offer["by"]) or "", _named(team, uid) or "The member you chose", team["name"],
        accepted=True, read_only=_read_only_under(db, team, uid, billing_service))
    return db.teams.find_one({"_id": team["_id"]})


def decline_team(db, team_id: str, user: dict) -> None:
    """Turn the offer down: the owner stays the owner."""
    team, offer = _offer_to(db, team_id, user)
    result = db.teams.update_one(
        {"_id": team["_id"], "offer.id": offer["id"]},
        {"$unset": {"offer": ""}, "$set": {"updated_at": _now()}},
    )
    if result.matched_count == 0:
        raise TeamError(NO_OFFER_MSG, 404)
    email_service.team_offer_answered(
        _write_to(db, team, offer["by"]) or "", _named(team, user["uid"]) or "The member you chose", team["name"],
        accepted=False)


def pending_offers(db, user: dict, billing_service) -> list[dict]:
    """The teams this user has been offered and hasn't answered. ``read_only``:
    the team would be read-only with them as its owner, until they have Pro."""
    if not _email_trusted(db, user):
        return []
    uid = user["uid"]
    out = []
    for team in db.teams.find({"members.uid": uid, "offer.to": uid}):
        offer = _standing_offer(team)
        if offer:
            out.append({
                "team_id": team["_id"],
                "team_name": team.get("name"),
                "offered_by": _named(team, offer["by"]),
                "offered_at": _iso(offer.get("offered_at")),
                "read_only": _read_only_under(db, team, uid, billing_service),
            })
    return out


def _public_member(m: dict) -> dict:
    return {"uid": m["uid"], "email": m.get("email"), "name": m.get("name"), "role": m.get("role")}


def summary(db, team: dict, user: dict, billing_service) -> dict:
    return {
        "id": team["_id"],
        "name": team["name"],
        "role": role_of(team, user["uid"]),
        "frozen": access.team_frozen(db, team, billing_service),
        # Whether THIS member may edit in the team workspace (Pro/admin).
        "can_edit": access.member_can_edit(db, user, billing_service),
        "member_count": len(team.get("members", [])),
        # The workspace's time zone (an IANA name), or None: UTC.
        "time_zone": time_zones.zone_name(team.get("time_zone")),
        # The symbol shown in front of costs ("$" unless set).
        "currency_symbol": currency.symbol(team.get("currency_symbol")),
        "pending_invites": len(team.get("invites", [])),
        # The organisation's own team (local accounts): managed on the Organisation page.
        "organisation": bool(team.get("organisation")),
    }


def detail(db, team: dict, user: dict, billing_service) -> dict:
    """The team as a member sees it. Whether a member may edit (their plan)
    is shown to the owner and to that member only; pending invitations are
    only the address the owner typed. An offer to hand the team over is shown
    to its owner and to the member it was made to."""
    is_owner = role_of(team, user["uid"]) == "owner"
    offer = _standing_offer(team)
    members = []
    for m in team.get("members", []):
        entry = _public_member(m)
        if is_owner or m["uid"] == user["uid"]:
            member_user = {"uid": m["uid"], "email": m.get("email"),
                           "email_verified": email_trust.profile_flag(db, m["uid"])}
            entry["can_edit"] = access.member_can_edit(db, member_user, billing_service)
        members.append(entry)
    return {
        **summary(db, team, user, billing_service),
        "members": members,
        "invites": [
            {"email": i["email"], "status": "pending", "invited_at": _iso(i.get("invited_at"))}
            for i in team.get("invites", [])
        ],
        "offer": None if offer is None or user["uid"] not in (offer["by"], offer["to"]) else {
            "to": offer["to"],
            "to_name": _named(team, offer["to"]),
            "offered_by": _named(team, offer["by"]),
            "offered_at": _iso(offer.get("offered_at")),
            "read_only": _read_only_under(db, team, offer["to"], billing_service),
        },
    }
