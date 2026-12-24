"""Who can be asked: the people of a team's workspace, read from the team itself.

A person's account is the only proof of who they are, so nothing here is stored with the rules but
their id and the name they had. Someone who leaves the team, or whose account is switched off, stops
being asked from that moment: every read asks the team again.
"""

from __future__ import annotations

import dataclasses

from backend import config

PERSONAL_WHY = ("Approvals are for teams. In your personal workspace there's nobody else to ask, so nothing waits. "
                "Switch to a team, or create one, to set them up.")
#: The roles in a team that may change its groups and rules. (With local accounts every administrator is an owner.)
ADMIN_ROLES = ("owner", "admin")


@dataclasses.dataclass(frozen=True)
class Team:
    """A team as approvals need it: its people now, by id."""
    id: str
    name: str
    people: dict  # {uid: {uid, name, email, role, can_change, can_answer, why_not}}
    currency: str = "$"

    def person(self, uid) -> dict | None:
        return self.people.get(uid)

    def may_answer(self, uid) -> bool:
        return may_answer(self.people.get(uid))

    def is_admin(self, uid) -> bool:
        person = self.people.get(uid)
        return bool(person and person.get("role") in ADMIN_ROLES)

    def admins(self) -> list[dict]:
        return [p for p in self.people.values() if p.get("role") in ADMIN_ROLES]


def may_answer(person: dict | None) -> bool:
    """Whether someone a rule names may answer: anyone in the team who can sign in, someone who can
    only view included. This is the one place that says so."""
    return bool(person and person.get("can_answer"))


def is_team(org: str) -> bool:
    """Whether a workspace is a team's. A personal one has nobody to ask, so its changes never wait."""
    from backend.services import access

    return access.is_team_owner(org)


def team_of(org: str) -> Team | None:
    """The team a workspace belongs to, or None for a personal workspace."""
    from backend.db import get_db
    from backend.maintenance.access import opens_in
    from backend.services import access, currency

    if not access.is_team_owner(org):
        return None
    db = get_db()
    team_id = org[len(access.TEAM_PREFIX):]
    doc = db.teams.find_one({"_id": team_id})
    if doc is None:
        return Team(team_id, "", {})
    members = doc.get("members") or []
    profiles = {u["_id"]: u for u in db.users.find({"_id": {"$in": [m["uid"] for m in members]}})}
    accounts = {a["_id"]: a for a in db.local_accounts.find({}, {"disabled": 1, "role": 1})} if config.LOCAL_AUTH else {}
    people, opens = {}, opens_in(db, doc)
    for m in members:
        account = accounts.get(m["uid"]) or {}
        why = _why_not(db, m, profiles.get(m["uid"]), bool(account.get("disabled")), opens)
        people[m["uid"]] = {"uid": m["uid"], "name": m.get("name") or m.get("email") or "Someone",
                            "email": m.get("email"), "role": m.get("role") or "member",
                            # Someone who can only view never makes a change, so is never its author.
                            "can_change": account.get("role") != "read_only",
                            "can_answer": why is None, "why_not": why}
    return Team(team_id, doc.get("name") or "", people, currency.symbol(doc.get("currency_symbol")))


def _why_not(db, member: dict, profile: dict | None, off: bool, opens) -> str | None:
    """Why this member couldn't answer if asked, or None: their account is off, or they can't open Maintenance."""
    from backend.services import email_trust

    if off:
        return "Their account is disabled."
    if config.AUTH_DISABLED:
        return None
    user = {"uid": member["uid"], "email": member.get("email"),
            "email_verified": config.LOCAL_AUTH or email_trust.profile_flag(db, member["uid"], profile or {})}
    return None if opens(user) else "They can't open Maintenance."
