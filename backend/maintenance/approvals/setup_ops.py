"""Setting approvals up: a team's groups, rules and stand-ins, "Try it", and who changed what.

Only the team's owner or an administrator, signed in to the app, changes groups and rules. Anyone in
the team names their own stand-in.
"""

from __future__ import annotations

import math

from backend.maintenance.approvals import kinds as _kinds
from backend.maintenance.approvals import people as _people
from backend.maintenance.approvals import rules as _rules
from backend.maintenance.approvals import words as _words
from backend.maintenance.approvals.facts import about_a_job, facts_of, judged_cost
from backend.maintenance.approvals.people import PERSONAL_WHY, Team
from backend.maintenance.approvals.requests import days_after
from backend.maintenance.core.errors import Changed, Invalid, NotFound
from backend.maintenance.core.helpers import _day, _list, _text, _utc_now
from backend.maintenance.core.terms import WORK_ORDER_TYPES
from backend.maintenance.store import new_id

MAX_AWAY_DAYS = 366
_SETUP_EVENTS = ("approval_group.saved", "approval_group.removed", "approval_rule.saved", "approval_rule.removed")
PAST_LIMIT_WHY = ("This goes past its limit. Nobody can go past a limit unless one of your team's approval rules "
                  "allows it. Change the limit itself, or choose an earlier date.")


def _together(parts: list[dict]) -> dict:
    """The facts of several changes sent as one, for people to read: true of any, and the most of any."""
    def most(key: str):
        return max((f[key] for f in parts if f[key] is not None), default=None)

    return {"kinds": list(dict.fromkeys(k for f in parts for k in f["kinds"])),
            "at": sorted({i for f in parts for i in f["at"]}), **{k: any(f[k] for f in parts) for k in (
                "by_law", "safety", "past_limit")}, "cost": most("cost"), "deferred_days": most("deferred_days"),
            "job_type": next((f["job_type"] for f in parts if f["job_type"]), None)}


class NotYours(Invalid):
    """Someone this isn't for: not signed in to the app, not an administrator, not asked (HTTP 403)."""

    status = 403


class ApprovalSetupOps:
    #: Who is signed in to the app and asking, ``{uid, name}``: set by the approval routes, from the
    #: session. None for everything else that acts (an API token, an agent, a script, an import, the
    #: daily run), which so can ask for approval and never give it.
    signed_in: dict | None = None

    # ---- who ---------------------------------------------------------------------

    def _approval_team(self) -> Team | None:
        if "approval_team" not in self._memo:
            self._memo["approval_team"] = _people.team_of(self.org)
        return self._memo["approval_team"]

    def _need_team(self) -> Team:
        team = self._approval_team()
        if team is None:
            raise Invalid(PERSONAL_WHY)
        return team

    def _person_here(self, doing: str) -> dict:
        """The signed-in person, ``{uid, name}``; refused for anything else that acts."""
        if not self.signed_in or self.signed_in["uid"] != self.actor:
            raise NotYours(f"Only a person signed in to Reliafy can {doing}. An API token, a script or an "
                           "assistant can ask for approval, but can't give it. Open the request in the app.")
        return self._person(self.actor)

    def _person(self, uid: str | None) -> dict:
        """Someone by id and the name the team knows them by, as a change records them."""
        team = self._approval_team()
        known = (team.person(uid) if team else None) or {}
        here = self.signed_in if self.signed_in and self.signed_in["uid"] == uid else {}
        name = known.get("name") or here.get("name") or ("Reliafy" if uid in (None, "scheduler") else "Someone")
        return {"uid": uid, "name": name}

    def _approval_admin(self, doing: str) -> dict:
        who, team = self._person_here(doing), self._need_team()
        if not team.is_admin(who["uid"]):
            raise NotYours(f"Only the team's owner or an administrator can {doing}.")
        return who

    def _signed(self, who: dict) -> dict:
        """Who, which day and when: on every approval event."""
        return {"by": who, "on": self.today(), "at": _utc_now()}

    # ---- what's stored --------------------------------------------------------------

    def _approval_groups(self) -> dict[str, dict]:
        """Every group by id, the removed ones too (a request sent before keeps its name)."""
        return {g["id"]: g for g in self.s.nodes(self.org, "ApprovalGroup")}

    def _approval_rules(self) -> list[dict]:
        rules = [r for r in self.s.nodes(self.org, "ApprovalRule") if not r.get("removed")]
        return sorted(rules, key=lambda r: r["number"])

    def _stand_ins(self) -> list[dict]:
        found = [x for x in self.s.nodes(self.org, "ApprovalStandIn") if not x.get("removed")]
        return sorted(found, key=lambda x: (x["from"], x["person"]["name"].lower(), x["id"]))

    def _saved_since(self, node: dict, rev) -> None:
        if rev is not None and int(rev) != node["rev"]:
            raise Changed(f"{node['saved_by']['name']} changed this while you had it open. Nothing was saved: "
                          "reload to see their change, then make yours.")

    # ---- what a rule means for a change ------------------------------------------------

    def _approval_plan(self, kind: str, context: dict | None, rules: list[dict] | None = None,
                       made_up: bool = False) -> dict:
        """What the rules make of a change: ``{facts, rules (those that apply), steps, after, refused}``.
        A batch can be several kinds of change at once (``also`` in its context): a rule that covers any
        of them applies. ``refused``: why it can't be done at all, when it goes past a limit and no rule
        allows that. A rule that starts at a cost goes by a job's full cost, hours at private rates and all;
        the facts have the cost without those, and ``cost_from``: the amounts it reaches with them.
        ``made_up``: a change somebody is trying (:meth:`try_approval`)."""
        context = context or {}
        changes = [(kind, context), *((x["kind"], x) for x in context.get("also") or []
                                      if isinstance(x, dict) and x.get("kind") in _kinds.KINDS)]
        parts = [facts_of(self, k, c) for k, c in changes]
        judged = [{**f, "cost": judged_cost(self, f, c, made_up)} for f, (_, c) in zip(parts, changes)]
        rules = self._approval_rules() if rules is None else rules
        found = [r for r in rules if any(_rules.applies(r, f) for f in judged)]
        past = any(f["past_limit"] and not any("past_limit" in r["what"] and _rules.applies(r, f) for r in rules)
                   for f in judged)
        facts = parts[0] if len(parts) == 1 else _together(parts)
        starts = {r["id"]: (r.get("when") or {}).get(_kinds.COST) for r in found}
        facts["cost_from"] = sorted({starts[r["id"]] for r in found if starts[r["id"]] is not None
                                     and any(about_a_job(f) and _rules.applies(r, f) for f in judged)})
        return {"facts": facts, "rules": found, "refused": context.get("past_why") or PAST_LIMIT_WHY if past else None,
                "steps": _rules.together(found, self._approval_groups(), self._approval_team()) if found else [],
                "after": bool(found) and all(r["after"] for r in found)}

    def approval_needed(self, kind: str, context: dict | None = None) -> list[dict] | None:
        """The steps a change would go through, or None when nothing waits.

        ``kind`` is one of :data:`kinds.KINDS`; ``context`` says what the change touches (facts.py).
        For ``past_limit``, None means no rule allows it, so it can't be done at all; a deferral or a
        skip that would go past a limit is refused here for the same reason."""
        if kind not in _kinds.KINDS:
            raise Invalid(f"No kind of change {str(kind)[:60]!r}. Use one of: {', '.join(_kinds.KINDS)}.")
        past = kind == "past_limit" or bool((context or {}).get("past_limit"))
        if not _people.is_team(self.org) or not self._approval_rules():
            if past and kind != "past_limit":
                raise Invalid(PAST_LIMIT_WHY)
            return None
        plan = self._approval_plan(kind, context)
        if plan["refused"]:
            if kind != "past_limit":
                raise Invalid(PAST_LIMIT_WHY)
            return None
        return plan["steps"] or None

    # ---- the settings page --------------------------------------------------------------

    def approval_settings(self) -> dict:
        """Everything the Approvals settings show: the rules and groups, what's wrong with any, who can
        be asked, stand-ins, and whether you may change them. A personal workspace answers why it has none."""
        team = self._approval_team()
        kinds = [{"id": k.id, "label": k.label, "conditions": sorted(k.conditions)} for k in _kinds.KINDS.values()]
        if team is None:
            return {"team": None, "why": PERSONAL_WHY, "can_change": False, "rules": [], "groups": [], "people": [],
                    "stand_ins": [], "kinds": kinds, "job_types": list(WORK_ORDER_TYPES)}
        groups, rules = self._approval_groups(), self._approval_rules()
        return {"team": {"id": team.id, "name": team.name}, "why": None, "me": self.actor, "today": self.today(),
                "can_change": team.is_admin(self.actor), "kinds": kinds, "job_types": list(WORK_ORDER_TYPES),
                "people": sorted(({k: p[k] for k in ("uid", "name", "email", "role", "can_answer", "why_not")}
                                  for p in team.people.values()), key=lambda p: p["name"].lower()),
                "rules": [self._rule_view(r, groups, team) for r in rules],
                "groups": [self._group_view(g, rules, team) for g in
                           sorted((g for g in groups.values() if not g["removed"]), key=lambda g: g["name"].lower())],
                "stand_ins": [self._stand_in_view(x) for x in self._stand_ins() if x["to"] >= self.today()]}

    def _rule_view(self, rule: dict, groups: dict, team: Team) -> dict:
        second = _rules.who_name(rule["then_ask"], groups, team) if rule.get("then_ask") else None
        fields = ("id", "rev", "name", "what", "when", "places", "own", "remind_days", "after")
        return {**{k: rule.get(k) for k in fields},
                "steps": [self._who_view(s, groups, team) | {"need": s["need"]} for s in rule["steps"]],
                "then_ask": self._who_view(rule["then_ask"], groups, team) if rule.get("then_ask") else None,
                "title": _words.rule_title(rule, team.currency), "covers": _words.rule_covers(rule, team.currency),
                "who": [_words.step_text(s, _rules.who_name(s, groups, team)) for s in rule["steps"]],
                "options": _words.options_texts(rule, second), "problems": _rules.problems(rule, groups, team)}

    def _who_view(self, who: dict, groups: dict, team: Team) -> dict:
        """A group or named people as the form sends them back, with their names."""
        name = _rules.who_name(who, groups, team)
        if who.get("group_id"):
            return {"group_id": who["group_id"], "name": name}
        return {"people": _rules.uids_of(who, groups), "name": name}

    def _group_view(self, group: dict, rules: list[dict], team: Team) -> dict:
        people = [team.person(u) or {"uid": u, "name": group["names"].get(u) or "Someone", "can_answer": False,
                                     "why_not": "They've left the team."} for u in group["people"]]
        used = [r for r in rules if self._uses(r, group["id"])]
        return {"id": group["id"], "rev": group["rev"], "name": group["name"],
                "people": [{k: p.get(k) for k in ("uid", "name", "can_answer", "why_not")} for p in people],
                "used_by": [{"id": r["id"], "title": _words.rule_title(r, team.currency)} for r in used],
                "empty": not any(p["can_answer"] for p in people)}

    @staticmethod
    def _uses(rule: dict, group_id: str) -> bool:
        return any(w.get("group_id") == group_id for w in [*rule["steps"], rule.get("then_ask") or {}])

    # ---- groups ----------------------------------------------------------------------------

    def save_approval_group(self, name, people, group_id: str | None = None, rev=None) -> dict:
        """Make or change a group: a name and the people in it, by id. Refused when it leaves nobody in
        it, or leaves a rule that uses it without enough people to answer."""
        who, team, groups = self._approval_admin("change approval groups"), self._need_team(), self._approval_groups()
        name = _text(name, "group's name", required=True, max_len=80)
        live = [g for g in groups.values() if not g["removed"]]
        had = self._live(groups, group_id, "group") if group_id else None
        if had:
            self._saved_since(had, rev)
        elif len(live) >= _rules.MAX_GROUPS:
            raise Invalid(f"A team can have at most {_rules.MAX_GROUPS} approval groups.")
        if any(g["name"].lower() == name.lower() and g["id"] != group_id for g in live):
            raise Invalid(f"There's already a group called {name}.")
        uids = list(dict.fromkeys(str(u) for u in _list(people, "people") if u))
        if not uids:
            raise Invalid("Add at least one person to the group.")
        if len(uids) > _rules.MAX_PEOPLE:
            raise Invalid(f"A group can have at most {_rules.MAX_PEOPLE} people.")
        self._in_team(uids, team)
        id = group_id or new_id()
        after = {**groups, id: {**(had or {}), "id": id, "name": name, "people": uids}}
        self._keeps_rules([r for r in self._approval_rules() if self._uses(r, id)], groups, after, team)
        new = [{"uid": u, "name": team.people[u]["name"]} for u in uids]
        before = {"name": had["name"], "people": [{"uid": u, "name": had["names"].get(u) or ""} for u in had["people"]]
                  } if had else None
        if before == {"name": name, "people": new}:
            return self.approval_settings()
        self._emit("approval_group.saved", {"id": id, "name": name, "people": new, "before": before, **self._signed(who)})
        self._settle_waiting()  # someone taken out may have been the last one waited for
        return {**self.approval_settings(), "id": id}

    def _keeps_rules(self, rules: list[dict], before: dict, after: dict, team: Team) -> None:
        """Refuse a change to a group that leaves a rule with too few people, where it had enough."""
        broken = [(r, p) for r in rules for p in _rules.problems(r, after, team)
                  if p and not _rules.problems(r, before, team)]
        if broken:
            rule, why = broken[0]
            raise Invalid(f"The rule “{_words.rule_title(rule, team.currency)}” uses this group. {why}")

    def _in_team(self, uids: list[str], team: Team) -> None:
        gone = [u for u in uids if u not in team.people]
        if gone:
            raise Invalid("Someone chosen here isn't in the team any more. Take them out and save again.")

    @staticmethod
    def _live(found: dict, id, what: str) -> dict:
        node = found.get(str(id or ""))
        if node is None or node.get("removed"):
            raise NotFound(f"{what} {id}")
        return node

    def remove_approval_group(self, group_id: str) -> dict:
        """Remove a group no rule uses and no waiting request asks."""
        who, groups = self._approval_admin("change approval groups"), self._approval_groups()
        group = self._live(groups, group_id, "group")
        team = self._need_team()
        using = [_words.rule_title(r, team.currency) for r in self._approval_rules() if self._uses(r, group["id"])]
        if using:
            raise Invalid(f"{group['name']} is used by {_rules.joined([f'“{t}”' for t in using])}. Change "
                          f"{'that rule' if len(using) == 1 else 'those rules'} first.")
        key = _rules.key_of({"group_id": group["id"]})
        waiting = [r for r in self._waiting_requests() if any(
            key == a["key"] or any(_rules.key_of(w) == key for w in a["then_ask"])
            for step in r["steps"][r["step"]:] for a in step["asks"])]
        if waiting:
            raise Invalid(f"{_words.plural(len(waiting), 'request')} still {'waits' if len(waiting) == 1 else 'wait'} "
                          f"for {group['name']}. Remove it once {'it is' if len(waiting) == 1 else 'they are'} answered.")
        self._emit("approval_group.removed", {
            "id": group["id"], "before": {"name": group["name"], "people": [
                {"uid": u, "name": group["names"].get(u) or ""} for u in group["people"]]}, **self._signed(who)})
        return self.approval_settings()

    # ---- rules -------------------------------------------------------------------------------

    def _checked_rule(self, rule: dict, team: Team, groups: dict) -> dict:
        """A rule as it would be stored, with the names of what it names; Invalid says what to put right."""
        rule = _rules.checked(rule)

        def named(who: dict | None) -> dict | None:
            if who is None:
                return None
            if who.get("group_id"):
                group = groups.get(who["group_id"])
                if group is None or group["removed"]:
                    raise Invalid("A group chosen here has been removed. Choose another one.")
                return {**who, "name": group["name"]}
            self._in_team(who["people"], team)
            return {**who, "people": [{"uid": u, "name": team.people[u]["name"]} for u in who["people"]]}

        rule["steps"], rule["then_ask"] = [named(s) for s in rule["steps"]], named(rule["then_ask"])
        rule["places"] = []
        for id in rule["when"].get(_kinds.AT) or []:
            node = self.s.node(self.org, id)
            if node is None or node["label"] not in ("Position", "Location"):
                raise Invalid("An asset or place chosen here isn't there any more. Choose another one.")
            rule["places"].append({"id": id, "name": node["name"], "label": node["label"]})
        return rule

    def save_approval_rule(self, rule: dict, rule_id: str | None = None, rev=None) -> dict:
        """Make or change a rule. Refused when the people it names couldn't meet it. Requests already
        sent keep the steps they were sent with."""
        who, team, groups = self._approval_admin("change approval rules"), self._need_team(), self._approval_groups()
        rules = self._approval_rules()
        had = self._live({r["id"]: r for r in rules}, rule_id, "rule") if rule_id else None
        if had:
            self._saved_since(had, rev)
        elif len(rules) >= _rules.MAX_RULES:
            raise Invalid(f"A team can have at most {_rules.MAX_RULES} approval rules.")
        new = self._checked_rule(rule, team, groups)
        wrong = _rules.problems(new, groups, team)
        if wrong:
            raise Invalid(" ".join(wrong))
        before = {k: had.get(k) for k in new} if had else None
        id = rule_id or new_id()
        if new != before:
            self._emit("approval_rule.saved", {"id": id, "rule": new, "before": before, **self._signed(who)})
        return {**self.approval_settings(), "id": id}

    def remove_approval_rule(self, rule_id: str, rev=None) -> dict:
        """Remove a rule. Requests it already sent still wait for their answers."""
        who = self._approval_admin("change approval rules")
        had = self._live({r["id"]: r for r in self._approval_rules()}, rule_id, "rule")
        self._saved_since(had, rev)
        fields = ("name", "what", "when", "steps", "own", "remind_days", "then_ask", "after", "places")
        self._emit("approval_rule.removed", {"id": had["id"], "before": {k: had.get(k) for k in fields},
                                             **self._signed(who)})
        return self.approval_settings()

    def try_approval(self, kind: str, context: dict | None = None, rule: dict | None = None,
                     rule_id: str | None = None, author: str | None = None) -> dict:
        """"Try it": which rules a made-up change would meet and who would be asked. ``rule``: one being
        written, tried with the saved ones (in place of ``rule_id``'s). ``author``: who makes the change
        (you). ``no_cost``: the rules that start at a cost and would cover it if it had one. Saves nothing."""
        team, groups = self._need_team(), self._approval_groups()
        rules, wrong = self._approval_rules(), []
        if rule is not None:
            draft = {**self._checked_rule(rule, team, groups), "id": rule_id or "this"}
            wrong = _rules.problems(draft, groups, team)
            rules = [draft if r["id"] == rule_id else r for r in rules]
            if draft not in rules:
                rules.append(draft)
            also = [x for x in (context or {}).get("also") or [] if isinstance(x, dict)] if isinstance(context, dict) else []
            if draft["when"].get(_kinds.COST) is not None and not (self.people and self.people.runs) \
                    and any(x.get("work_order_ids") for x in (context or {}, *also) if isinstance(x, dict)):
                raise NotYours("Only the team's owner or an administrator can try a rule that isn't saved on what a "
                               "job has cost. Give the made-up change a cost instead, and no job.")
        author = author or self.actor
        plan = self._approval_plan(kind, context, rules, made_up=True)
        request = {"status": "waiting" if plan["steps"] else "approved", "step": 0, "answers": [], "reminders": [], "authors": [author],
                   "steps": [{**s, "since": self.today()} for s in plan["steps"]]}

        def shown(r):
            return {"id": r["id"], "title": _words.rule_title(r, team.currency),
                    "this": r["id"] in (rule_id, "this") and rule is not None}
        facts = plan["facts"]
        no_cost = [r for r in rules if r not in plan["rules"] and _rules.applies(r, {**facts, "cost": math.inf})] \
            if facts["cost"] is None else []
        return {"kind": kind, "waits": bool(plan["steps"]), "author": self._person(author),
                "facts": _words.facts_texts(facts, team.currency), "cost_note": _words.cost_note(facts, team.currency),
                "rules": [shown(r) for r in plan["rules"]], "no_cost": [shown(r) for r in no_cost],
                "steps": self._steps_view(request, groups, team), "after": plan["after"], "problems": wrong,
                "refused": plan["refused"]}

    # ---- stand-ins ------------------------------------------------------------------------------

    def _stand_in_view(self, x: dict) -> dict:
        team = self._approval_team()
        return {"id": x["id"], "person": x["person"], "stand_in": x["stand_in"], "from": x["from"], "to": x["to"],
                "now": x["from"] <= self.today() <= x["to"], "set_by": x["set_by"],
                "mine": self.actor in (x["person"]["uid"], x["set_by"]["uid"]) or bool(team and team.is_admin(self.actor))}

    def set_stand_in(self, stand_in: str, from_day=None, to_day=None, person: str | None = None) -> dict:
        """Name who answers for you between two days (both included). An administrator can do it for
        someone else, who may already be away."""
        who, team = self._person_here("name a stand-in"), self._need_team()
        person = person or who["uid"]
        if person != who["uid"] and not team.is_admin(who["uid"]):
            raise NotYours("Only an administrator can name a stand-in for someone else.")
        self._in_team([person, str(stand_in or "")], team)
        if person == stand_in:
            raise Invalid("Choose someone else to stand in.")
        if not team.may_answer(stand_in):
            raise Invalid(f"{team.people[stand_in]['name']} can't stand in. {team.people[stand_in]['why_not']}")
        start = _day(from_day, "first day away", self.today())
        end = _day(to_day, "last day away", start)
        if end < start or end < self.today():
            raise Invalid("The last day away is before the first." if end < start else "Those dates have passed.")
        if end > days_after(start, MAX_AWAY_DAYS):
            raise Invalid("A stand-in is for a year at most.")
        clash = next((x for x in self._stand_ins() if x["person"]["uid"] == person
                      and x["from"] <= end and start <= x["to"]), None)
        if clash:
            raise Invalid(f"{clash['stand_in']['name']} already stands in from {clash['from']} to {clash['to']}. "
                          "Remove that one first, or choose other dates.")
        self._emit("approval_stand_in.set", {"id": new_id(), "person": self._person(person),
                                             "stand_in": self._person(stand_in), "from": start, "to": end,
                                             **self._signed(who)})
        return self.approval_settings()

    def remove_stand_in(self, stand_in_id: str) -> dict:
        """End a stand-in: yours, one you set, or (an administrator) anyone's."""
        who = self._person_here("change a stand-in")
        found = self._live({x["id"]: x for x in self._stand_ins()}, stand_in_id, "stand-in")
        if not self._stand_in_view(found)["mine"]:
            raise NotYours("Only the person away or an administrator can remove a stand-in.")
        self._emit("approval_stand_in.removed", {"id": found["id"], **self._signed(who)})
        return self.approval_settings()

    # ---- who changed the set-up ---------------------------------------------------------------------

    def approval_history(self, limit: int = 50) -> dict:
        """The changes to the team's groups and rules, newest first: who, when, and each thing that
        changed, before and after."""
        team = self._need_team()
        limit = max(1, min(int(limit or 50), 200))
        events = [e for t in _SETUP_EVENTS for e in self.s.events(self.org, limit, type=t)]
        events.sort(key=lambda e: e["seq"], reverse=True)
        groups = self._approval_groups()
        return {"changes": [self._history_row(e, groups, team) for e in events[:limit]]}

    def _history_row(self, event: dict, groups: dict, team: Team) -> dict:
        p, removed = event["payload"], event["type"].endswith("removed")
        before, group = p.get("before"), event["type"].startswith("approval_group")
        if group:
            after = None if removed else {"name": p["name"], "people": p["people"]}
            lines = [x and {"Name": x["name"], "People": _rules.joined([y["name"] for y in x["people"]])}
                     for x in (before, after)]
            title = (after or before)["name"]
        else:
            after = None if removed else p["rule"]
            name = lambda id: (groups.get(id) or {}).get("name")  # noqa: E731
            lines = [x and _words.rule_lines(x, team.currency, name) for x in (before, after)]
            title = _words.rule_title(after or before, team.currency)
        return {"what": "group" if group else "rule", "id": p["id"], "title": title, "by": p["by"], "on": p["on"],
                "at": p["at"], "did": "removed" if removed else "changed" if before else "added",
                "changes": _words.changed_lines(*lines) if before and after else []}
