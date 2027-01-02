"""Where a request for approval stands: whose turn it is, who can answer now, who hasn't been
heard from, and why it's stuck.

A request keeps the steps it was sent with (rules.together). Who is in a group is read now, so
someone who leaves stops being asked and someone who joins an emptied group can answer. Nothing here
writes; :mod:`ops` does, from what this says.
"""

from __future__ import annotations

from datetime import date, timedelta

from backend.maintenance.approvals.people import Team
from backend.maintenance.approvals.rules import ALL, asked_name, joined, met, uids_of

WAITING, APPROVED, REJECTED, SENT_BACK, WITHDRAWN = "waiting", "approved", "rejected", "sent_back", "withdrawn"
STATUSES = (WAITING, APPROVED, REJECTED, SENT_BACK, WITHDRAWN)
APPROVE, REJECT, SEND_BACK = "approve", "reject", "send_back"
ANSWERS = (APPROVE, REJECT, SEND_BACK)


def days_after(day: str, days: int) -> str:
    return (date.fromisoformat(day) + timedelta(days=days)).isoformat()


def standing_in(stand_ins: list[dict], day: str) -> dict[str, str]:
    """Who stands in for whom on a day: ``{the person away: their stand-in}``."""
    return {s["person"]["uid"]: s["stand_in"]["uid"] for s in stand_ins if s["from"] <= day <= s["to"]}


class Standing:
    """One waiting request, seen with the team, groups and stand-ins as they are today."""

    def __init__(self, request: dict, groups: dict, team: Team, stand_ins: list[dict], today: str):
        self.request, self.groups, self.team, self.today = request, groups, team, today
        self.away = standing_in(stand_ins, today)
        # The step it's at; {} once it is over.
        self.step: dict = request["steps"][request["step"]] if request["status"] == WAITING else {}
        self.answers = [a for a in request["answers"] if a["answer"] == APPROVE and a["step"] == request["step"]
                        and not a.get("late")]

    # ---- who is asked -----------------------------------------------------------

    def _may(self, ask: dict, uid: str) -> bool:
        """Whether someone may answer an ask: they can sign in, and it isn't their own change (unless
        the rule lets them)."""
        return self.team.may_answer(uid) and (ask["own"] or uid not in self.request["authors"])

    def asked(self, ask: dict) -> list[str]:
        """The people an ask is for who can answer it now."""
        return [u for u in uids_of(ask, self.groups) if self._may(ask, u)]

    def second_from(self, ask: dict) -> str | None:
        """The day the second group is asked too: as long after the reminder as the reminder was after
        the step began. None: no second group."""
        if not ask["then_ask"] or not ask["remind_days"]:
            return None
        return days_after(self.step["since"], 2 * ask["remind_days"])

    def second(self, ask: dict) -> list[str]:
        """The second group's people who can answer, once it is asked."""
        from_day = self.second_from(ask)
        if from_day is None or self.today < from_day:
            return []
        out = [u for who in ask["then_ask"] for u in uids_of(who, self.groups) if self._may(ask, u)]
        return list(dict.fromkeys(out))

    def everyone(self) -> dict[str, list[str]]:
        """For each ask that needs all of them: who must be heard from, as things stand now."""
        return {a["key"]: self.asked(a) for a in self.step["asks"] if a["need"] == ALL}

    def open_asks(self) -> list[dict]:
        """The asks of the current step still without the yeses they need."""
        everyone = self.everyone()
        return [a for a in self.step["asks"] if not met(a, self.answers, everyone.get(a["key"]))]

    def heard(self, ask: dict) -> tuple[set[str], set[str]]:
        """(the people an ask has heard from, or for; the people who answered it themselves)."""
        yes = [a for a in self.answers if ask["key"] in a["asks"]]
        return {(a.get("for") or a["by"])["uid"] for a in yes}, {a["by"]["uid"] for a in yes}

    def ways(self, uid: str) -> list[dict]:
        """How someone can answer now: ``[{for: None or the uid they stand in for, asks, second}]``,
        for themselves first. Empty: they aren't being asked."""
        found: dict[str | None, dict] = {}

        def add(for_uid: str | None, field: str, key: str) -> None:
            way = found.setdefault(for_uid, {"for": for_uid, "asks": [], "second": []})
            if key not in way["asks"] + way["second"]:
                way[field].append(key)

        for ask in self.open_asks():
            covered, answered = self.heard(ask)
            for field, people in (("asks", self.asked(ask)), ("second", self.second(ask))):
                if uid in people and uid not in covered:
                    add(None, field, ask["key"])
                for person in people:
                    # A stand-in answers as themselves, so the author's rule and "2 of them" hold for them too.
                    if self.away.get(person) == uid and person not in covered and person != uid \
                            and self._may(ask, uid) and (ask["need"] == ALL or uid not in answered):
                        add(person, field, ask["key"])
        return sorted(found.values(), key=lambda w: (w["for"] is not None, w["for"] or ""))

    def awaited(self, ask: dict) -> list[str]:
        """Who could still answer an ask: those asked and not heard from, their stand-ins, and the
        second group once it's asked."""
        covered, _ = self.heard(ask)
        out = [u for u in self.asked(ask) if u not in covered] + self.second(ask)
        out += [self.away[u] for u in out if u in self.away and self._may(ask, self.away[u])]
        return list(dict.fromkeys(out))

    # ---- what's wrong, and what's due --------------------------------------------

    def settled(self) -> bool:
        """Whether the step has all it needs without another answer: the only people not heard from
        have left."""
        return bool(self.step) and not self.open_asks()

    def stuck(self) -> list[str]:
        """Why the current step can't be finished by the people there are, for the owner to put right."""
        out = []
        for ask in self.open_asks():
            covered, answered = self.heard(ask)
            backup = [u for who in ask["then_ask"] for u in uids_of(who, self.groups) if self._may(ask, u)]
            can = self.asked(ask)
            if backup:
                continue
            if not can:
                authors_only = [u for u in uids_of(ask, self.groups) if self.team.may_answer(u)]
                out.append(f"Only the author is in {ask['name']}, and can't approve their own." if authors_only else
                           f"Nobody in {ask['name']} can answer.")
            elif isinstance(ask["need"], int) and len(answered | set(can)) < ask["need"]:
                out.append(f"{ask['need']} of {ask['name']} must approve, and only {len(answered | set(can))} can.")
        return out

    def due(self) -> list[dict]:
        """The reminders to give today: ``[{key, kind: "reminder" or "second", people: [uid]}]``. Each is
        given once a step; the second group's is its first notice."""
        given = {(r["key"], r["kind"]) for x in self.request["reminders"] if x["step"] == self.request["step"]
                 for r in x["asked"]}
        out = []
        for ask in self.open_asks():
            if not ask["remind_days"]:
                continue
            covered, _ = self.heard(ask)
            first = [u for u in self.asked(ask) if u not in covered]
            first += [self.away[u] for u in first if u in self.away and self._may(ask, self.away[u])]
            for kind, day, people in (("reminder", days_after(self.step["since"], ask["remind_days"]), first),
                                      ("second", self.second_from(ask), self.second(ask))):
                if day and self.today >= day and people and (ask["key"], kind) not in given:
                    out.append({"key": ask["key"], "kind": kind, "people": list(dict.fromkeys(people))})
        return out

    def waiting_for(self) -> str:
        """Who it's waiting for, by name: "Operations supervisors and Compliance". Not whoever's change it is, when
        the rule doesn't let them approve their own."""
        return joined([asked_name(a, self.request["authors"]) for a in self.open_asks()])
