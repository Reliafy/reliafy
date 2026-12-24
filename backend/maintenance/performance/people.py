"""Who did the work: the hours each person logged, beside what they had to do.

Hours go by who worked them. Everything else goes by who a work order is assigned to, the first person named on it
(assigned.py ``people_on``); work with nobody named, or no work order yet, is nobody's. So each column adds up to its
own figure. What somebody's hours cost isn't here: with the hours beside it that's their rate, which only whoever runs
the workspace is told (people.py).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable

from backend.maintenance.assigned import GROUP, IN_GROUP, NOBODY, TYPED, people_on
from backend.maintenance.performance.visits import JUDGED, Row

#: The figures there's a column for, which a list can be narrowed to one person in. (Stops, costs and parts are an
#: asset's: who had the job didn't choose them.)
BY_PERSON = ("visits", "overdue", "work", "repair", "deferred", "people")
NO_NAME = "Nobody named"


def key_of(person: dict | None) -> str:
    """A person as a list is narrowed to one: a member's id, "name:<as typed>", "group:<its id>" or "nobody"."""
    if not person:
        return NOBODY
    if person.get("group"):
        return IN_GROUP + str(person["group"])[len(GROUP):]
    name = " ".join(str(person.get("name") or "").split())
    return str(person["uid"]) if person.get("uid") else TYPED + name.casefold() if name else NOBODY


def person_of(r: Row) -> dict | None:
    """Whose a row is: who worked the hours, else the first person named on its work order."""
    return r["person"] if "person" in r else next(iter(people_on(r["job"] or {})), None)


def matches(r: Row, person: str) -> bool:
    asked = person if not person.startswith(TYPED) else key_of({"name": person[len(TYPED):]})
    return key_of(person_of(r)) == asked


def by_person(of: Callable[[str], Iterable[Row]]) -> list[dict]:
    """[{key, uid, name, group, hours, visits: {on_time, of}, overdue, closed}], the most hours first, nobody last."""
    out: dict[str, dict] = {}

    def row(r: Row) -> dict:
        person = person_of(r) or {}
        key = key_of(person)
        return out.setdefault(key, {
            "key": key, "uid": person.get("uid"), "group": person.get("group"),
            "name": NO_NAME if key == NOBODY else " ".join(str(person["name"]).split()),
            "hours": 0.0, "visits": {"on_time": 0, "of": 0}, "overdue": 0, "closed": 0})

    for r in of("people"):
        row(r)["hours"] += r["adds"]["hours"]
    for r in of("visits"):
        if r["outcome"] in JUDGED:
            into = row(r)["visits"]
            into["of"] += 1
            into["on_time"] += r["outcome"] == "on_time"
    for r in of("overdue"):
        row(r)["overdue"] += 1
    for r in of("work"):
        row(r)["closed"] += 1
    listed = [x | {"hours": round(x["hours"], 2)} for x in out.values()]
    listed.sort(key=lambda x: (x["key"] == NOBODY, -x["hours"], -x["closed"], -x["visits"]["of"], x["name"].casefold(), x["key"]))
    return listed


def as_named_now(m, listed: list[dict]) -> list[dict]:
    """The same people by the name each has now, with a ``note`` where the name isn't enough: they've left the team, or
    it's a typed name the same as a member's (never taken for them). Not kept with the figures: a name and who's in
    the team aren't in the event log."""
    out = []
    for x in listed:
        if x["uid"] or x["group"]:
            [now] = m._people_view([{"uid": x["uid"], "name": x["name"], **({"group": x["group"]} if x["group"] else {})}])
            x = x | {"name": now["name"], "left": bool(now.get("left"))}
        out.append({k: v for k, v in x.items() if k != "group"} | {"is_group": bool(x["group"])})
    members = {x["name"].casefold() for x in out if x["uid"]}
    for x in out:
        typed = x["key"].startswith(TYPED) and x["name"].casefold() in members
        x["note"] = "typed name" if typed else ("no longer a group" if x["is_group"] else "left the team") if x.get("left") else ""
    return out


def rates_seen(m) -> str:
    """What the reader is told of private rates, as a mark an answer can be kept under: the rates aren't in the event
    log, so a change to one doesn't move the graph. The same for everyone who isn't told any."""
    if not (m.people and m.people.runs):
        return ""
    private = [x for x in m.s.nodes(m.org, "Labour") if x.get("rate_private") and not x.get("removed")]
    if not private:
        return ""
    return hashlib.sha256(json.dumps(sorted(m.people.line_rates(private).items())).encode()).hexdigest()
