"""The rules themselves: what one may say, which apply to a change, and the steps they make together.

A rule is stored as it is sent, checked:

``{name, what: [kind], when: {at: [id], by_law, safety, cost_from, deferred_days_from, job_types},
steps: [{group_id} or {people: [uid]}, each with need: any | all | a number], own, remind_days,
then_ask: {group_id} or {people} or None, after}``

* all of ``when`` must be true (left out: always);
* ``own``: whoever made the change may approve it themselves (no);
* ``remind_days``: remind those asked after this many days (3; None: never), and after as many again
  ask ``then_ask``, a second group: one of them can answer for a group that hasn't;
* ``after``: the change may be made now and approved after (no).

Everything here works on what it's given (rules, groups, a team), so it reads no store and no clock.
"""

from __future__ import annotations

from backend.maintenance.approvals import kinds as _kinds
from backend.maintenance.approvals.people import Team
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import _text
from backend.maintenance.core.terms import WORK_ORDER_TYPES

ANY, ALL = "any", "all"
MAX_STEPS = 5
MAX_RULES = 50
MAX_GROUPS = 50
MAX_PEOPLE = 100  # in one group or step
MAX_PLACES = 50  # assets and places named by one rule
REMIND_DAYS = 3
MAX_REMIND_DAYS = 90

_WHEN = (_kinds.AT, _kinds.BY_LAW, _kinds.SAFETY, _kinds.COST, _kinds.DEFERRED, _kinds.JOB_TYPES)
# A condition that can't be true of a kind of change: what it is, for the refusal.
_CONDITION_WORDS = {_kinds.COST: "a cost", _kinds.DEFERRED: "a number of days deferred",
                    _kinds.JOB_TYPES: "a job type"}


# ---- one rule, checked ---------------------------------------------------------------------

#: What a rule says, what one of its steps does, and what goes with a rule when it's saved or tried.
_RULE = ("name", "what", "when", "steps", "own", "remind_days", "then_ask", "after")
_STEP = ("group_id", "people", "need")
_WITH_IT = ("rule_id", "rev")


def only(given, takes: tuple[str, ...], where: str) -> None:
    """Refuse a field that isn't one of ``takes``, saying where it goes: left out without a word, the rule would
    be saved without a condition somebody meant it to have. ``where``: what was given, as the start of a sentence."""
    said, unknown = [], []
    for key in given if isinstance(given, dict) else ():
        if key in takes:
            continue
        if key in _WHEN:
            said.append(f"“{key}” is a condition: it goes in the rule's when.")
        elif key in _RULE:
            said.append(f"“{key}” goes on the rule itself.")
        elif key in _STEP:
            said.append(f"“{key}” goes in one of the rule's steps.")
        elif key in _WITH_IT and "rule" not in takes:
            said.append(f"“{key}” goes beside the rule, not in it.")
        else:
            unknown.append(f"“{str(key)[:60]}”")
    if unknown:
        said.append(f"{where} has no {joined(unknown, 'or')}. It takes: {', '.join(takes)}.")
    if said:
        raise Invalid(" ".join(said))


def _whole(value, what: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value) \
            or not low <= value <= high:
        raise Invalid(f"{what} is a whole number from {low} to {high}.")
    return int(value)


def _yes(value, what: str) -> bool:
    if value is None:
        return False
    if not isinstance(value, bool):
        raise Invalid(f"{what} is yes or no.")
    return value


def _names(value, what: str) -> list[str]:
    if value in (None, ""):
        return []
    if not isinstance(value, (list, tuple)):
        raise Invalid(f"{what} is a list.")
    return list(dict.fromkeys(str(v) for v in value if v))


def _who(value, where: str, takes: tuple[str, ...] = ("group_id", "people")) -> dict:
    """A group or named people, as sent: ``{group_id}`` or ``{people: [uid]}``."""
    if not isinstance(value, dict):
        raise Invalid(f"Say who {where} asks: a group, or people by name.")
    only(value, takes, where[:1].upper() + where[1:])
    group, people = value.get("group_id"), _names(value.get("people"), "The people asked")
    if bool(group) == bool(people):
        raise Invalid(f"Say who {where} asks: a group, or people by name, not both." if group else
                      f"Say who {where} asks: a group, or people by name.")
    if len(people) > MAX_PEOPLE:
        raise Invalid(f"{where[:1].upper()}{where[1:]} can name at most {MAX_PEOPLE} people. Make a group of them.")
    return {"group_id": str(group)} if group else {"people": sorted(people)}


def _need(value, where: str):
    if value in (None, "", ANY):
        return ANY
    if value == ALL:
        return ALL
    try:
        n = _whole(value, "", 1, MAX_PEOPLE)
    except Invalid:
        raise Invalid(f"Say how many of {where} must approve: any one, all, or a number.") from None
    return ANY if n == 1 else n


def checked(rule: dict) -> dict:
    """A rule as it's stored, from what was sent; Invalid says what to put right. Whether its people
    can meet it is :func:`problems`."""
    if not isinstance(rule, dict):
        raise Invalid("A rule says what waits, when, and who is asked.")
    only(rule, _RULE, "A rule")
    what = _names(rule.get("what"), "What the rule covers")
    unknown = [w for w in what if w not in _kinds.KINDS]
    if unknown:
        raise Invalid(f"No kind of change {unknown[0][:60]!r}. Use any of: {', '.join(_kinds.KINDS)}.")
    if not what:
        raise Invalid("Choose what the rule covers.")
    when = _checked_when(rule.get("when") or {}, what)
    steps = rule.get("steps") or []
    if not isinstance(steps, (list, tuple)) or not steps:
        raise Invalid("Add at least one step: who is asked first.")
    if len(steps) > MAX_STEPS:
        raise Invalid(f"A rule has at most {MAX_STEPS} steps.")
    out, seen = [], set()
    for i, step in enumerate(steps, start=1):
        who = _who(step, f"step {i}", _STEP)
        key = key_of(who)
        if key in seen:
            raise Invalid(f"Step {i} asks the same people as an earlier step. Each is asked once.")
        seen.add(key)
        out.append({**who, "need": _need(step.get("need"), f"step {i}")})
    remind = rule.get("remind_days", REMIND_DAYS)
    remind = None if remind in (None, "", 0) else _whole(remind, "Days before a reminder", 1, MAX_REMIND_DAYS)
    then_ask = _who(rule["then_ask"], "the second group") if rule.get("then_ask") else None
    if then_ask and remind is None:
        raise Invalid("The second group is asked some days after the reminder. Set the days before a reminder.")
    return {"name": _text(rule.get("name"), "rule's name"), "what": [k for k in _kinds.KINDS if k in what],
            "when": when, "steps": out, "own": _yes(rule.get("own"), "Approving your own"), "remind_days": remind,
            "then_ask": then_ask, "after": _yes(rule.get("after"), "Do it now, approve after")}


def _checked_when(when: dict, what: list[str]) -> dict:
    if not isinstance(when, dict):
        raise Invalid(f"A rule's conditions are: {', '.join(_WHEN)}.")
    only(when, _WHEN, "A rule's when")
    out: dict = {}
    at = _names(when.get(_kinds.AT), "Where the rule applies")
    if len(at) > MAX_PLACES:
        raise Invalid(f"A rule names at most {MAX_PLACES} assets and places. Pick one that holds them all.")
    if at:
        out[_kinds.AT] = at
    for key, words in ((_kinds.BY_LAW, "Required by law"), (_kinds.SAFETY, "Safety or environmental consequence")):
        if _yes(when.get(key), words):
            out[key] = True
    if when.get(_kinds.COST) not in (None, ""):
        cost = when[_kinds.COST]
        if isinstance(cost, bool) or not isinstance(cost, (int, float)) or not 0 < cost < 1e12:
            raise Invalid("The cost a rule starts at is a number over 0.")
        out[_kinds.COST] = float(cost)
    if when.get(_kinds.DEFERRED) not in (None, ""):
        out[_kinds.DEFERRED] = _whole(when[_kinds.DEFERRED], "Days deferred", 1, 3660)
    types = _names(when.get(_kinds.JOB_TYPES), "Job types")
    if set(types) - set(WORK_ORDER_TYPES):
        raise Invalid(f"Job types are: {', '.join(WORK_ORDER_TYPES)}.")
    if types:
        out[_kinds.JOB_TYPES] = types
    for key in out:
        never = [k for k in what if key not in _kinds.KINDS[k].conditions]
        if never:
            raise Invalid(f"{_kinds.KINDS[never[0]].label} has no {_CONDITION_WORDS[key][2:]}, so this rule would "
                          "never cover it. Take one of them out, or make two rules.")
    return out


# ---- who can meet it ------------------------------------------------------------------------

def key_of(who: dict) -> str:
    """The same people by the same name: a group's id, or the named people's."""
    return f"group:{who['group_id']}" if who.get("group_id") else "people:" + ",".join(sorted(_ids(who)))


def _ids(who: dict) -> list[str]:
    """The ids of named people, whether or not they're stored with their names."""
    return [p["uid"] if isinstance(p, dict) else p for p in who.get("people") or []]


def uids_of(who: dict | None, groups: dict) -> list[str]:
    """The ids of a group's people now, or of the named people."""
    if not who:
        return []
    if who.get("group_id"):
        return list((groups.get(who["group_id"]) or {}).get("people") or [])
    return _ids(who)


def who_name(who: dict, groups: dict, team: Team | None) -> str:
    """Who a step asks, by name: the group's, or "Sam Lee and Ana Ruiz"."""
    if who.get("group_id"):
        return (groups.get(who["group_id"]) or {}).get("name") or who.get("name") or "A group that's gone"
    names = []
    for p in who.get("people") or []:
        uid, kept = (p["uid"], p.get("name")) if isinstance(p, dict) else (p, None)
        person = team.person(uid) if team else None
        names.append((person or {}).get("name") or kept or "Someone who has left")
    return joined(names)


def joined(names: list[str], last: str = "and") -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} {last} {names[-1]}" if names else ""


def asked_name(ask: dict, authors=()) -> str:
    """Who an ask of a step is to, in a sentence: the group, or people by name ("Eli or Fay" when either will do).
    ``authors``: whose change it is, who aren't named unless the rule lets them approve their own."""
    named = [] if ask.get("group_id") else ask.get("people") or []
    others = [p for p in named if ask.get("own") or p["uid"] not in authors]
    if not others or (len(others) == len(named) and (len(named) == 1 or ask["need"] != ANY)):
        return ask["name"]  # with nobody else to name, the request says it's stuck (requests.stuck)
    return joined([p["name"] or "Someone who has left" for p in others], "or" if ask["need"] == ANY else "and")


def problems(rule: dict, groups: dict, team: Team) -> list[str]:
    """Why a rule can't be met by the people it names now: each a sentence saying what to do."""
    out = []
    second = [u for u in uids_of(rule.get("then_ask"), groups) if team.may_answer(u)]
    if rule.get("then_ask") and not second:
        out.append(f"Nobody in {who_name(rule['then_ask'], groups, team)} can answer. Add someone, or choose "
                   "another second group.")
    for i, step in enumerate(rule["steps"], start=1):
        name = who_name(step, groups, team)
        can = [u for u in uids_of(step, groups) if team.may_answer(u)]
        if not can:
            out.append(f"Nobody in {name} can answer step {i}. Add someone to it.")
            continue
        need = step["need"] if isinstance(step["need"], int) else 1
        if len(can) < need:
            out.append(f"Step {i} needs {need} of {name}, and only {len(can)} can answer.")
            continue
        if rule["own"]:
            continue
        # The change may be made by one of them, who then can't answer.
        for uid in [u for u in can if team.people[u].get("can_change", True)]:
            if len(can) - 1 >= need or set(second) - {uid}:
                continue
            who = team.people[uid]["name"]
            out.append(f"Step {i} can't be met when {who} makes the change: only {who} can answer it, and the author "
                       "can't approve their own. Add another person, choose a second group, or let the author "
                       "approve their own." if len(can) == 1 else
                       f"Step {i} needs {need} of {name}, which is everyone in it, and one of them may be the "
                       "author, who can't approve their own. Add another person, or ask fewer of them.")
            break
    return out


# ---- which apply, and the steps they make ----------------------------------------------------

def applies(rule: dict, facts: dict) -> bool:
    """Whether a rule covers a change: one of its kinds, and every one of its conditions."""
    if not set(rule["what"]) & set(facts["kinds"]):
        return False
    when = rule.get("when") or {}
    return ((not when.get(_kinds.AT) or bool(set(when[_kinds.AT]) & set(facts["at"])))
            and (not when.get(_kinds.BY_LAW) or facts["by_law"])
            and (not when.get(_kinds.SAFETY) or facts["safety"])
            and (when.get(_kinds.COST) is None or (facts["cost"] is not None and facts["cost"] >= when[_kinds.COST]))
            and (when.get(_kinds.DEFERRED) is None or (facts["deferred_days"] is not None
                                                       and facts["deferred_days"] >= when[_kinds.DEFERRED]))
            and (not when.get(_kinds.JOB_TYPES) or facts["job_type"] in when[_kinds.JOB_TYPES]))


def _stricter(a, b):
    """The stricter of two needs: all, then the larger number, then any one."""
    if ALL in (a, b):
        return ALL
    return max((x for x in (a, b) if isinstance(x, int)), default=ANY)


def together(rules: list[dict], groups: dict, team: Team | None) -> list[dict]:
    """The steps several rules make together: ``[{asks: [ask]}]``. Every rule's first step is asked
    first, then every second step. People asked by two rules are asked once, at the earlier step, and
    the stricter of the two holds: more of them, not their own, the sooner reminder.

    An ask is ``{key, group_id or people, name, need, own, remind_days, then_ask: [who], rules: [id]}``,
    with the names as they are now, so a request reads the same later."""
    asks: dict[str, dict] = {}
    for rule in rules:
        for at, step in enumerate(rule["steps"]):
            key = key_of(step)
            second = [_named(rule["then_ask"], groups, team)] if rule.get("then_ask") else []
            new = {"key": key, **_named(step, groups, team), "need": step["need"], "own": rule["own"],
                   "remind_days": rule.get("remind_days"), "then_ask": second, "rules": [rule["id"]], "at": at}
            had = asks.get(key)
            if had is None:
                asks[key] = new
                continue
            days = [d for d in (had["remind_days"], new["remind_days"]) if d is not None]
            known = {key_of(w) for w in had["then_ask"]}
            had.update({"need": _stricter(had["need"], new["need"]), "own": had["own"] and new["own"],
                        "remind_days": min(days) if days else None, "at": min(had["at"], at),
                        "then_ask": had["then_ask"] + [w for w in second if key_of(w) not in known],
                        "rules": list(dict.fromkeys(had["rules"] + new["rules"]))})
    steps = [[{k: v for k, v in a.items() if k != "at"} for a in asks.values() if a["at"] == at]
             for at in range(MAX_STEPS)]
    return [{"asks": found} for found in steps if found]


def _named(who: dict, groups: dict, team: Team | None) -> dict:
    """A group or people with their names now."""
    if who.get("group_id"):
        return {"group_id": who["group_id"], "name": who_name(who, groups, team)}
    people = [{"uid": u, "name": ((team.person(u) if team else None) or {}).get("name") or ""}
              for u in uids_of(who, groups)]
    return {"people": people, "name": joined([p["name"] or "Someone who has left" for p in people])}


# ---- whether an ask is answered ---------------------------------------------------------------

def met(ask: dict, answers: list[dict], everyone: list[str] | None) -> bool:
    """Whether one ask has the yeses it needs. ``answers``: the approvals given at its step.
    ``everyone``: for "all", the people who must be covered as things stood at the last answer."""
    if any(ask["key"] in (a.get("second") or []) for a in answers):
        return True
    yes = [a for a in answers if ask["key"] in (a.get("asks") or [])]
    if not yes:
        return False
    if ask["need"] == ALL:
        return set(everyone or []) <= {(a.get("for") or a["by"])["uid"] for a in yes}
    return ask["need"] == ANY or len({a["by"]["uid"] for a in yes}) >= ask["need"]
