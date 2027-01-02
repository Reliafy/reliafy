"""The people of one workspace, for Maintenance: who's in the team now, how a person is named on a job
or a report, and their usual hourly rates.

A person is named one way everywhere: a member of the team by their account's id, or a name typed
for somebody outside it (a contractor). A record keeps the id and the name as it was then, and shows
the name as it is now; an id that isn't in the team any more says so.

Usual hourly rates are the one thing about Maintenance that isn't in the event log. The log and the
graph made from it are read by everyone in the workspace (lists, exports, webhooks, graph queries),
and what somebody is paid isn't everyone's to read. So a rate is kept here, in two collections of the
app's database, and only whoever runs the workspace is given one: a personal workspace's owner, a
team's owner, an administrator on a server with its own accounts. What the log says of hours worked by
somebody with a usual rate is that their rate is private (``work_order.labour_by``, assigned.py).

``maintenance_rates``       {_id: "<workspace>|<uid>", owner_id, uid, rates: [{from (a day), rate or None}]}
``maintenance_line_rates``  {_id: a labour line's id, owner_id, rate}: what those hours cost, as logged
"""

from __future__ import annotations

from typing import Iterable

from backend.clock import utc_now
from backend.maintenance.approvals.people import ADMIN_ROLES
from backend.services.access import TEAM_PREFIX, is_team_owner

RATES, LINE_RATES = "maintenance_rates", "maintenance_line_rates"


def _name(person: dict) -> str:
    return str(person.get("name") or person.get("email") or "")


class People:
    """The people of the workspace ``owner`` ("<uid>" or "team:<id>") as ``user`` may see them.
    ``keeps``: whether a rate given here is written down; not on a throwaway copy."""

    def __init__(self, db, owner: str, user: dict, keeps: bool = True):
        self.db, self.owner, self.user, self.keeps = db, owner, user, keeps
        self.is_team = is_team_owner(owner)
        self._members: list[dict] | None = None
        self._once: dict[str, str | None] = {}

    def for_a_copy(self) -> "People":
        copy = People(self.db, self.owner, self.user, keeps=False)
        copy._members = self._members
        return copy

    # ---- who they are ----------------------------------------------------------------------

    def members(self) -> list[dict]:
        """Everyone in the team as it is now, read once (a personal workspace: its owner)."""
        if self._members is None:
            team = self.db.teams.find_one({"_id": self.owner[len(TEAM_PREFIX):], "members.uid": self.user.get("uid")}) \
                if self.is_team else None
            self._members = list((team or {}).get("members") or [self.user])
        return self._members

    def member(self, uid) -> dict | None:
        return next((x for x in self.members() if uid and x.get("uid") == uid), None)

    def named(self, uid) -> str | None:
        """A member's name now by their id; None for somebody who isn't in the team."""
        found = self.member(uid)
        return _name(found) or None if found else None

    def once(self, uid) -> str | None:
        """The name on an account that isn't in the team now, for what it did while it was."""
        if uid not in self._once:
            self._once[uid] = _name(self.db.users.find_one({"_id": uid}) or {}) or None
        return self._once[uid]

    def person(self, name, uid=None) -> tuple[str, str | None]:
        """(name, uid) of a member by their id, or by the name or email typed, else the name as typed."""
        given = " ".join(str(name or "").split())
        found = self.member(uid) or next(
            (x for x in self.members() if given and given.casefold() in {str(x.get(k) or "").casefold()
                                                                         for k in ("name", "email")}), None)
        return (given, None) if found is None else (_name(found) or given, found.get("uid"))

    @property
    def runs(self) -> bool:
        """Whether this person runs the workspace: only they set rates and are given one. (On a server
        with its own accounts an administrator is one of the team's owners.)"""
        if not self.is_team:
            return True
        return (self.member(self.user.get("uid")) or {}).get("role") in ADMIN_ROLES

    # ---- usual hourly rates ----------------------------------------------------------------

    def _rates_of(self, uid) -> list[dict]:
        doc = self.db[RATES].find_one({"_id": f"{self.owner}|{uid}"}) if uid else None
        return self._in_order(doc)

    @staticmethod
    def _in_order(doc) -> list[dict]:
        return sorted((doc or {}).get("rates") or [], key=lambda r: r["from"])

    @staticmethod
    def _on(rates: list[dict], day: str) -> float | None:
        """The rate in force on a day: the last one from then or before, else the first there is."""
        before = [r for r in rates if r["from"] <= day] or rates[:1]
        return before[-1]["rate"] if before else None

    def has_rate(self, uid, day: str) -> bool:
        """Whether somebody has a usual rate on a day: anyone may know that, and not what it is."""
        return self._on(self._rates_of(uid), day) is not None

    def _every_rate(self, day: str) -> dict[str, float]:
        found = {doc["uid"]: self._on(self._in_order(doc), day) for doc in self.db[RATES].find({"owner_id": self.owner})}
        return {uid: rate for uid, rate in found.items() if rate is not None}

    def with_a_rate(self, day: str) -> set[str]:
        """Who has a usual rate on a day (:meth:`has_rate`, for everyone at once)."""
        return set(self._every_rate(day))

    def rates(self, day: str) -> dict[str, float]:
        """{uid: rate} on a day, for whoever runs the workspace; nothing for anyone else."""
        return self._every_rate(day) if self.runs else {}

    def set_rate(self, uid: str, rate: float | None, day: str) -> None:
        """A member's usual rate from a day on; hours already logged keep the rate they were logged at."""
        if not self.keeps:
            return
        kept = [r for r in self._rates_of(uid) if r["from"] != day]
        if rate is None and not kept:
            self.db[RATES].delete_one({"_id": f"{self.owner}|{uid}"})
            return
        self.db[RATES].update_one({"_id": f"{self.owner}|{uid}"}, {"$set": {
            "owner_id": self.owner, "uid": uid, "updated_at": utc_now(), "updated_by": self.user.get("uid"),
            "rates": sorted([*kept, {"from": day, "rate": rate}], key=lambda r: r["from"])}}, upsert=True)

    # ---- what hours cost -------------------------------------------------------------------

    def keep_line_rate(self, line_id: str, uid: str, day: str, rate: float | None) -> None:
        """What these hours cost: ``rate``, or the person's usual one that day."""
        if self.keeps:
            self.db[LINE_RATES].update_one({"_id": line_id}, {"$set": {
                "owner_id": self.owner, "rate": self._on(self._rates_of(uid), day) if rate is None else rate}}, upsert=True)

    def drop_line_rate(self, line_id: str) -> None:
        if self.keeps:
            self.db[LINE_RATES].delete_one({"_id": line_id, "owner_id": self.owner})

    def line_rates(self, lines: Iterable[dict]) -> dict[str, float]:
        """{a labour line's id: its private rate}, for whoever runs the workspace; nothing for anyone else. A line
        whose own rate wasn't written down (it came with a change made on a copy) has the person's usual one that day."""
        return self._rates_of_lines(list(lines)) if self.runs else {}

    def _rates_of_lines(self, lines: list[dict]) -> dict[str, float]:
        found: dict[str, float | None] = {}
        for n in range(0, len(lines), 1000):
            ids = [x["id"] for x in lines[n:n + 1000]]
            found |= {d["_id"]: d["rate"] for d in self.db[LINE_RATES].find({"_id": {"$in": ids}, "owner_id": self.owner})}
        for x in lines:
            if found.get(x["id"]) is None:
                found[x["id"]] = self._on(self._rates_of(x.get("uid")), x["on"])
        return {k: v for k, v in found.items() if v is not None}


def nobodys(owner: str, keeps: bool = True) -> People:
    """A workspace's people with nobody asking: what a member costs can be kept and matched on, and is told to
    nobody."""
    from backend.db import get_db

    return People(get_db(), owner, {}, keeps)


def private_cost(owner: str, lines: list[dict]) -> float:
    """What some hours at private rates cost, whoever is asking. Only for matching a team's approval rules on a
    job's full cost (approvals/facts.judged_cost): never to be answered, shown, kept or logged."""
    rates = nobodys(owner)._rates_of_lines(lines) if lines else {}
    return sum(rates.get(x["id"], 0) * x["hours"] for x in lines)
