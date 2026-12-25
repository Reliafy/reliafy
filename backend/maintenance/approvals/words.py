"""Rules and requests in plain words: what the settings screen, a request and its history show."""

from __future__ import annotations

from backend.maintenance.approvals import kinds as _kinds
from backend.maintenance.approvals import requests as _requests
from backend.maintenance.approvals.facts import about_a_job
from backend.maintenance.approvals.rules import ALL, ANY, asked_name, joined

STATUS_WORDS = {_requests.WAITING: "Waiting", _requests.APPROVED: "Approved", _requests.REJECTED: "Rejected",
                _requests.SENT_BACK: "Sent back", _requests.WITHDRAWN: "Withdrawn"}
ANSWER_WORDS = {_requests.APPROVE: "Approved", _requests.REJECT: "Rejected", _requests.SEND_BACK: "Sent back"}


def ended_words(r: dict) -> str:
    """How a request that isn't waiting ended: "rejected by Eli Fox"; "withdrawn, as request #12 was declined by
    Sam Lee" for one that closed by itself."""
    said, itself = STATUS_WORDS[r["status"]].lower(), (r["withdrawn"] or {}).get("itself")
    if itself:
        return f"{said}, as {r['withdrawn']['reason']} by {r['withdrawn']['by']['name']}"
    return said + (f" by {r['decided']['by']['name']}" if r["decided"] else "")


def money(amount: float, currency: str) -> str:
    return f"{currency}{amount:,.0f}" if float(amount).is_integer() else f"{currency}{amount:,.2f}"


def plural(n: int, one: str) -> str:
    return f"{n} {one}" if n == 1 else f"{n} {one}s"


def need_text(need) -> str:
    return {ANY: "any one", ALL: "all"}.get(need) or f"any {need}"


def step_text(ask: dict, name: str) -> str:
    """"Reliability (any one)"; one person by name needs no more than the name."""
    alone = not ask.get("group_id") and len(ask.get("people") or []) == 1
    return name if alone else f"{name} ({need_text(ask['need'])})"


def who_in_order(steps: list[dict], authors=()) -> str:
    """Who is asked, step by step: "Reliability, then Operations supervisors and Compliance"."""
    return ", then ".join(joined([asked_name(a, authors) for a in step["asks"]]) for step in steps)


def when_texts(rule: dict, currency: str) -> list[str]:
    """A rule's conditions besides where, each in a few words."""
    when, out = rule.get("when") or {}, []
    if when.get(_kinds.BY_LAW):
        out.append("required by law")
    if when.get(_kinds.SAFETY):
        out.append("safety or environmental consequence")
    if when.get(_kinds.COST) is not None:
        out.append(f"costing {money(when[_kinds.COST], currency)} or more")
    if when.get(_kinds.DEFERRED) is not None:
        out.append(f"by {plural(when[_kinds.DEFERRED], 'day')} or more")
    if when.get(_kinds.JOB_TYPES):
        out.append(f"{joined(when[_kinds.JOB_TYPES], 'or')} jobs")
    return out


def rule_title(rule: dict, currency: str = "$") -> str:
    """A rule as its heading: its own name, or what it covers and where: "Plan changes at North
    Plant", "Legal and safety tasks, everywhere"."""
    if rule.get("name"):
        return rule["name"]
    first, *more = [_kinds.KINDS[k].short for k in rule["what"] if k in _kinds.KINDS] or ["Changes"]
    title = joined([first, *(m[:1].lower() + m[1:] for m in more)])
    deferred = (rule.get("when") or {}).get(_kinds.DEFERRED)
    if deferred is not None:
        title += f" by {plural(deferred, 'day')} or more"
    places = [p["name"] for p in rule.get("places") or []]
    title += f" at {joined(places, 'or')}" if places else ", everywhere"
    others = when_texts({"when": {k: v for k, v in (rule.get("when") or {}).items() if k != _kinds.DEFERRED}}, currency)
    return ", ".join([title, *others])


def rule_covers(rule: dict, currency: str) -> str:
    """What a rule with its own name covers, in one line; "" for one its title already says."""
    return rule_title({**rule, "name": ""}, currency) if rule.get("name") else ""


def options_texts(rule: dict, second: str | None) -> list[str]:
    """A rule's options: "the author can't approve their own", "reminder after 3 days, then Site manager"."""
    out = ["the author can approve their own" if rule["own"] else "the author can't approve their own"]
    if rule.get("remind_days"):
        days = plural(rule["remind_days"], "day")
        out.append(f"reminder after {days}" + (f", then {second} after {rule['remind_days']} more" if second else ""))
    else:
        out.append("no reminder")
    if rule.get("after"):
        out.append("can be done now and approved after")
    return out


def rule_lines(rule: dict, currency: str, group_name) -> dict[str, str]:
    """A rule as named lines, to show what a change to it changed. ``group_name(id)``: a group's name now
    (one that's gone keeps the name it had)."""
    def who(w: dict) -> str:
        if w.get("group_id"):
            return w.get("name") or group_name(w["group_id"]) or "a group that's gone"
        return joined([p["name"] for p in w.get("people") or []])

    second = who(rule["then_ask"]) if rule.get("then_ask") else None
    return {"Name": rule.get("name") or "",
            "Covers": joined([_kinds.KINDS[k].label for k in rule["what"] if k in _kinds.KINDS], "or"),
            "Where": joined([p["name"] for p in rule.get("places") or []], "or") or "everywhere",
            "When": ", ".join(when_texts(rule, currency)) or "always",
            "Who": " → ".join(step_text(s, who(s)) for s in rule["steps"]),
            "Options": " · ".join(options_texts(rule, second))}


def changed_lines(before: dict | None, after: dict | None) -> list[dict]:
    """``[{what, before, after}]``: the lines that differ (all of them for something new or removed)."""
    before, after = before or {}, after or {}
    out = []
    for what in dict.fromkeys([*after, *before]):
        a, b = before.get(what) or None, after.get(what) or None
        if a != b:
            out.append({"what": what, "before": a, "after": b})
    return out


def cost_text(facts: dict, currency: str) -> str:
    """What a change costs, as everyone may read it. A job's hours at private rates are never in the figure, and
    the words are the same whether it has any or not: "cost $40, and with any labour at private rates it reaches
    this rule's $5,000"."""
    said, reached = f"cost {money(facts['cost'], currency)}", [money(x, currency) for x in facts.get("cost_from") or []]
    if reached:
        whose = "this rule's" if len(reached) == 1 else "these rules'"
        return f"{said}, and with any labour at private rates it reaches {whose} {joined(reached)}"
    return f"{said}, without any labour at private rates" if about_a_job(facts) else said


def cost_note(facts: dict, currency: str) -> str | None:
    """The same as a sentence, for a change that a rule starting at a cost holds; None where none does."""
    said = cost_text(facts, currency) if facts.get("cost_from") else ""
    return f"{said[0].upper()}{said[1:]}." if said else None


def facts_texts(facts: dict, currency: str) -> list[str]:
    """What a change was judged on, in words: "required by law", "deferred by 21 days"."""
    out = []
    if facts.get("by_law"):
        out.append("required by law")
    if facts.get("safety"):
        out.append("safety or environmental consequence")
    if facts.get("past_limit"):
        out.append("past its limit")
    if facts.get("deferred_days") is not None:
        out.append(f"deferred by {plural(facts['deferred_days'], 'day')}")
    if facts.get("cost") is not None:
        out.append(cost_text(facts, currency))
    if facts.get("job_type"):
        out.append(f"{facts['job_type']} job")
    return out
