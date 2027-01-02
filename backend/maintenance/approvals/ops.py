"""Asking for approval, answering, and what happens on the last yes."""

from __future__ import annotations

import json
import logging

from backend.maintenance.approvals import gate as _gate
from backend.maintenance.approvals import kinds as _kinds
from backend.maintenance.approvals.gate_ops import GateOps
from backend.maintenance.approvals import requests as _requests
from backend.maintenance.approvals import rules as _rules
from backend.maintenance.approvals import words as _words
from backend.maintenance.approvals.people import Team, is_team
from backend.maintenance.approvals.projectors import ABOUT, INBOX, WAITS
from backend.maintenance.approvals.requests import APPROVE, REJECT, SEND_BACK, WAITING, Standing
from backend.maintenance.approvals.setup_ops import ApprovalSetupOps, NotYours
from backend.maintenance.core.errors import Changed, Invalid, NotFound
from backend.maintenance.core.helpers import _text, _utc_now
from backend.maintenance.long_work import when_settled
from backend.maintenance.store import new_id

logger = logging.getLogger(__name__)

TEXT = 2000  # a reason or a comment
MAX_CONTEXT = 200_000  # characters of context one request keeps
MAX_ABOUT = 200  # the things a request shows on
SHOWN = 200  # requests one list gives
#: The changes that raise the job a request asks for, as an action and from a screen.
RAISES = ("requests.raise_job", "app.raise_request_job")
#: Why a request can't be sent again, by how the draft that held its change ended.
OVER = {"withdrawn": "This was withdrawn, so there's nothing to send again. If the change is still wanted, make it again.",
        "issued": "The change has been made since, so there's nothing to send again."}
MAX_SAYS, SAID = 100, 300  # lines saying what changes, and characters of each, shown on a request


def _same_change(r: dict, kind: str, context: dict, subject: dict, draft_id: str | None) -> bool:
    """Whether a waiting request is for the same change already: the same draft, or the same thing changed on
    its own (two changes to one task, each waiting, would undo each other)."""
    if draft_id and r["draft_id"] == draft_id:
        return True
    if context.get("one_change"):
        return bool(r["context"].get("one_change")) and r["subject"]["id"] == subject["id"]
    return not draft_id and not r["draft_id"] and r["subject"]["id"] == subject["id"] and r["kind"] == kind


def _not_covered(replaces: dict | None) -> Invalid:
    """No rule covers a change that somebody is sending, or sending again."""
    return Invalid("No approval rule covers this, so it doesn't need approval. " + (
        "Withdraw the request, then make the change." if replaces and replaces["status"] == WAITING else
        "Go ahead and make the change."))


def _says_of(r: dict) -> list[str]:
    """What a request changes, a line each."""
    says = r["context"].get("says") or []
    return [str(x)[:SAID] for x in ([says] if isinstance(says, str) else says)]


class ApprovalOps(GateOps, ApprovalSetupOps):

    # ---- reading them ---------------------------------------------------------------

    def _approval(self, request_id) -> dict:
        return self._get(str(request_id or ""), "ApprovalRequest")

    def _waiting_requests(self) -> list[dict]:
        return sorted(self.s.out(self.org, INBOX, WAITS), key=lambda r: r["number"])

    def _standing(self, request: dict) -> Standing:
        return Standing(request, self._approval_groups(), self._need_team(), self._stand_ins(), self.today())

    def approvals(self, status: str | None = None, limit: int = 100) -> dict:
        """The team's requests, newest first: every one, or those with one status (waiting, approved,
        rejected, sent_back, withdrawn)."""
        if status and status not in _requests.STATUSES:
            raise Invalid(f"The status is one of: {', '.join(_requests.STATUSES)}.")
        if not is_team(self.org):
            return {"requests": [], "total": 0}
        found = (self._waiting_requests() if status == WAITING else
                 [r for r in self.s.nodes(self.org, "ApprovalRequest") if not status or r["status"] == status])
        found.sort(key=lambda r: r["number"], reverse=True)
        limit = max(1, min(int(limit or 100), SHOWN))
        return {"requests": [self._request_row(r) for r in found[:limit]], "total": len(found)}

    def approvals_waiting_for_me(self) -> dict:
        """What waits for whoever is asking: ``count``, the requests they can answer now (oldest first),
        the ones they sent that still wait, and, for an administrator, what nobody can answer."""
        if not is_team(self.org):
            return {"count": 0, "requests": [], "sent": [], "problems": []}
        waiting = self._waiting_requests()
        standing = [(r, self._standing(r)) for r in waiting]
        mine = [r for r, st in standing if st.ways(self.actor)]
        stuck = [(r, st.stuck()) for r, st in standing] if waiting and self._need_team().is_admin(self.actor) else []
        return {"count": len(mine), "requests": [self._request_row(r) for r in mine],
                "sent": [self._request_row(r) for r in waiting if self.actor in (r["asked_by"]["uid"], *r["authors"])],
                "problems": [{**self._request_row(r), "stuck": why} for r, why in stuck if why]}

    def approvals_waiting_count(self) -> int:
        """How many requests wait for whoever is asking (the menu's number)."""
        if not is_team(self.org):
            return 0
        return sum(1 for r in self._waiting_requests() if self._standing(r).ways(self.actor))

    def approvals_used(self) -> bool:
        """Whether this workspace uses approvals: a team with a rule, or with a request ever sent. The
        app shows their page only then."""
        return is_team(self.org) and bool(self._approval_rules() or self.s.node(self.org, INBOX))

    def approvals_about(self, node_id: str) -> list[dict]:
        """The requests about a task, package, job, asset or draft, newest first; those waiting come first."""
        if not is_team(self.org):
            return []
        found = self.s.inn(self.org, node_id, ABOUT, label="ApprovalRequest")
        found.sort(key=lambda r: r["number"], reverse=True)
        found.sort(key=lambda r: r["status"] != WAITING)
        return [self._request_row(r) for r in found[:20]]

    def approval_of_draft(self, draft_id: str) -> dict | None:
        """The latest request that sent a draft for approval, or None: while its status is "waiting",
        the draft is what people are being asked about, so it shouldn't change."""
        if not is_team(self.org):
            return None
        found = [r for r in self.s.inn(self.org, draft_id, ABOUT, label="ApprovalRequest") if r.get("draft_id") == draft_id]
        return self._request_row(max(found, key=lambda r: r["number"])) if found else None

    def approval_request(self, request_id: str) -> dict:
        """One request in full: what was asked, each step with who has answered and who hasn't, and what
        whoever is asking can do with it."""
        r = self._approval(request_id)
        team, groups = self._need_team(), self._approval_groups()
        standing = self._standing(r)
        kind = _kinds.KINDS.get(r["kind"])
        ways, mine = standing.ways(self.actor) if standing.step else [], self._sent_by_me(r)
        failed = bool(r["status"] == _requests.APPROVED and kind and kind.approved and not r["after"]
                      and not (r["carried"] or {}).get("ok"))
        again = not r["after"] and r["status"] != _requests.APPROVED and (mine or team.is_admin(self.actor))
        over = self._over(r) if again else None
        return {**self._request_row(r), "to": self._asked_of(r), "says": _says_of(r)[:MAX_SAYS],
                "facts": _words.facts_texts(r["facts"], team.currency),
                "rules": r["rules"], "steps": self._steps_view(r, groups, team),
                "answers": [{**{k: a[k] for k in ("answer", "by", "for", "text", "on", "at")},
                             "said": _words.ANSWER_WORDS[a["answer"]], "late": bool(a.get("late"))}
                            for a in r["answers"]],
                "reminders": [{"on": x["on"], "people": [p["name"] for a in x["asked"] for p in a["people"]]}
                              for x in r["reminders"]],
                "replaces": r["replaces"], "stuck": standing.stuck() if standing.step else [],
                "can": {"answer": [{"for": self._person(w["for"]) if w["for"] else None} for w in ways],
                        "send_back": bool(ways) and not r["after"],
                        "withdraw": r["status"] == WAITING and not r["after"] and (mine or team.is_admin(self.actor)),
                        "ask_again": again and not over, "retry": failed},
                # Said where sending it again would be. And before it's withdrawn: whether its change goes with it.
                "why_not_again": over, "goes_with_it": bool(r["draft_id"] and r["context"].get("one_change"))}

    def _asked_of(self, r: dict) -> list[dict]:
        """What a request's change is to, ``[{id, name, label}]``: its subject; for a draft, whose title says what
        changes and not on what, its plan, else the assets and places its changes are on."""
        if r["subject"].get("label") != "PlanDraft":
            return [r["subject"]]
        draft = self.s.node(self.org, r["draft_id"] or "", "PlanDraft") or {}
        ids = [draft["plan_id"]] if draft.get("plan_id") else [
            *(r["context"].get("position_ids") or []), *(r["context"].get("location_ids") or [])]
        found = [self.s.node(self.org, i) for i in ids]
        return [{"id": n["id"], "name": n["name"], "label": n["label"]} for n in found if n]

    def _over(self, r: dict) -> str | None:
        """Why a request can't be sent again, when the draft that held its change is over; None: it isn't."""
        draft = self.s.node(self.org, r["draft_id"], "PlanDraft") if r["draft_id"] else None
        return OVER.get(draft["status"]) if draft else None

    def _sent_by_me(self, r: dict) -> bool:
        return self.actor in (r["asked_by"]["uid"], *r["authors"])

    def _request_row(self, r: dict) -> dict:
        """A request in a list, and as the line shown on what it's about: "Waiting for Operations
        supervisors, sent 3 Jan by Alex"."""
        kind, waiting = _kinds.KINDS.get(r["kind"]), r["status"] == WAITING
        standing = self._standing(r) if waiting else None
        carried, says = r["carried"] or {}, _says_of(r)
        return {"id": r["id"], "kind": r["kind"], "kind_label": kind.label if kind else r["kind"], "subject": r["subject"],
                "draft_id": r["draft_id"], "reason": r["reason"], "asked_by": r["asked_by"], "on": r["on"],
                "what": says[0] if says else None, "whats": len(says),
                "status": r["status"], "status_label": _words.STATUS_WORDS[r["status"]],
                "waiting_for": standing.waiting_for() if standing else None,
                "since": r["steps"][r["step"]]["since"] if waiting else None,
                "step": r["step"] + 1 if waiting else None, "of": len(r["steps"]),
                # Made already, and approved after: rejecting it changes the record, not what was done.
                "after": bool(r["after"]),
                "decided": {k: r["decided"][k] for k in ("by", "on")} if r["decided"] else None,
                # ``itself``: nobody took it back. Something else settled what it asked for: ``reason``, by whom.
                "withdrawn": r["withdrawn"],
                "done": carried.get("ok"), "why_not_done": carried.get("why") or None}

    def _steps_view(self, r: dict, groups: dict, team: Team) -> list[dict]:
        """Each step of a request: who is asked, how many are needed, and how each person stands. ``state``:
        "done", "now", "later"; once it ended without a yes, how it ended for the step it was at
        ("rejected", "sent_back", "withdrawn") and "stopped" for those never asked."""
        out = []
        standing = Standing(r, groups, team, self._stand_ins(), self.today())
        for i, step in enumerate(r["steps"]):
            at = r["status"] if i == r["step"] else None
            given = [a for a in r["answers"] if a["step"] == i and not a.get("late")]
            out.append({"step": i + 1, "state": "done" if step.get("done") else "now" if at == WAITING else at or
                        ("later" if r["status"] == WAITING else "stopped"),
                        "since": step.get("since"), "done": step.get("done"),
                        "asks": [self._ask_view(a, given, standing, groups, team) for a in step["asks"]]})
        return out

    def _ask_view(self, ask: dict, given: list[dict], standing: Standing, groups: dict, team: Team) -> dict:
        name = ask["name"]
        answers = [a for a in given if ask["key"] in a["asks"] + a["second"]]
        by_person = {(a.get("for") or a["by"])["uid"]: a for a in answers if ask["key"] in a["asks"]}
        people = []
        for uid in dict.fromkeys([*_rules.uids_of(ask, groups), *by_person]):
            a = by_person.get(uid)
            person = team.person(uid) or {}
            state = (a["answer"] if a else "left" if not team.may_answer(uid) else
                     "author" if not standing._may(ask, uid) else "asked")
            away = standing.away.get(uid)
            people.append({"uid": uid, "name": person.get("name") or (a and (a.get("for") or a["by"])["name"])
                           or next((p.get("name") for p in ask.get("people") or [] if p["uid"] == uid), None)
                           or "Someone who has left", "state": state, "on": a["on"] if a else None,
                           "by": a["by"]["name"] if a and a.get("for") else None,
                           "stand_in": self._person(away)["name"] if away and state == "asked" else None})
        since = standing.request["steps"]
        begun = next((s.get("since") for s in since if ask in s["asks"]), None)
        second = [{"name": w["name"], "from": _requests.days_after(begun, 2 * ask["remind_days"])
                   if begun and ask["remind_days"] else None,
                   "answered_by": next((a["by"]["name"] for a in answers if ask["key"] in a["second"]), None)}
                  for w in ask["then_ask"]]
        return {"name": name, "text": _words.step_text(ask, name), "need": ask["need"], "own": ask["own"],
                "remind_days": ask["remind_days"], "people": people, "second": second}

    # ---- asking ------------------------------------------------------------------------

    def request_approval(self, kind: str, context: dict | None, subject, draft_id: str | None = None, reason: str = "",
                         after: bool = False) -> dict:
        """Send a change for approval; the request's id and where it stands.

        ``subject`` is what the change is to, by id, or ``{id, name}`` for something the workspace
        doesn't hold as a record of its own. ``context`` as :meth:`approval_needed` takes it. ``after``:
        make the change now and have it approved after, where every rule that applies allows it.

        On the last yes the kind's handler runs (kinds.on_approved). Anyone who can make the change can
        ask, a script or an assistant included."""
        self._need_team()
        return self._ask(kind, context, self._about(subject), draft_id, _text(reason, "reason", max_len=TEXT),
                         self._person(self.actor), after=after)

    def _about(self, subject) -> dict:
        """What a request is about, by id and name as it's called now."""
        given = subject if isinstance(subject, dict) else {"id": subject}
        id = str(given.get("id") or "")
        node = self.s.node(self.org, id) if id else None
        name = given.get("name") or next((node[k] for k in ("name", "title", "text", "part_number") if node and node.get(k)), None)
        if not id or not name:
            raise Invalid("Say what the approval is for: its id, and a name if it isn't a record of its own.")
        return {"id": id, "name": str(name)[:200], "label": node["label"] if node else given.get("label")}

    def _ask(self, kind, context, subject: dict, draft_id, reason: str, asked_by: dict, after: bool = False,
             replaces: dict | None = None, first=None, do=None) -> dict:
        """``first()`` runs once everything is checked, just before the request is written (opening the
        draft it sends); ``do(request id)`` makes a change that is approved after, else its kind's handler."""
        context, reason = context or {}, _text(reason, "reason", max_len=TEXT)
        plan = self._approval_plan(kind, context)
        facts = plan["facts"]
        if plan["refused"]:
            raise Invalid(plan["refused"])
        if not plan["steps"]:
            raise _not_covered(replaces)
        if after and not plan["after"]:
            raise Invalid("This can't be done before it's approved: a rule that covers it doesn't allow "
                          "“do it now, approve after”.")
        same = self._same_waiting(kind, context, subject, draft_id, but=(replaces or {}).get("id"))
        if same and not (after and same["after"]):
            raise Changed(f"{same['subject']['name']} is already waiting for approval, sent by "
                          f"{same['asked_by']['name']}. Withdraw that request first.")
        try:
            kept = json.loads(json.dumps(context, default=list))
        except (TypeError, ValueError):
            raise Invalid("The context has something in it that can't be kept with the request.") from None
        if len(json.dumps(kept)) > MAX_CONTEXT:
            raise Invalid("This change touches too much for one request. Split it into smaller ones.")
        authors = list(dict.fromkeys(str(u) for u in [asked_by["uid"], *(context.get("author_ids") or [])] if u))
        if replaces is not None:
            authors = list(dict.fromkeys([*replaces["authors"], *authors]))
            if replaces["status"] == WAITING:
                self._end_request({**replaces, "again": True}, "Sent again.")
        team, id = self._need_team(), new_id()
        asked = _kinds.KINDS[kind].asked
        if first:
            first()
        if asked and not after:
            asked(self, {"id": id, "draft_id": draft_id, "subject": subject, "context": kept, "reason": reason,
                         "replaces": (replaces or {}).get("id")})
        about = [subject["id"], draft_id, *(i for part in (kept, *(x for x in kept.get("also") or [] if isinstance(x, dict)))
                                            for key in ("task_ids", "package_ids", "work_order_ids", "position_ids",
                                                        "location_ids", "item_ids") for i in part.get(key) or []),
                 *sorted(self._raises({"kind": kind, "subject": subject, "draft_id": draft_id}))]
        self._emit("approval.requested", {
            "id": id, "kind": kind, "kinds": facts["kinds"], "facts": {k: v for k, v in facts.items() if k != "at"},
            "context": kept, "subject": subject, "draft_id": draft_id, "reason": reason, "steps": plan["steps"],
            "rules": [{"id": r["id"], "title": _words.rule_title(r, team.currency)} for r in plan["rules"]],
            "asked_by": asked_by, "authors": authors, "after": bool(after), "through": "app" if self.signed_in else "tool",
            "replaces": (replaces or {}).get("id"), "about": list(dict.fromkeys(a for a in about if a))[:MAX_ABOUT],
            "sent_by": self._person(self.actor), "on": self.today(), "at": _utc_now()})
        if after:
            self._do_now(id, do)
        return self.approval_request(id)

    def _same_waiting(self, kind, context, subject: dict, draft_id, but: str | None = None) -> dict | None:
        """The request already waiting for the same change, if there is one."""
        return next((r for r in self._waiting_requests() if r["id"] != but
                     and _same_change(r, kind, context, subject, draft_id)), None)

    def _waits_already(self, kind, context, subject: dict, draft_id) -> dict | None:
        """That request, as whoever is about to send another is told of it."""
        same = self._same_waiting(kind, context, subject, draft_id)
        return self._request_row(same) if same else None

    def _do_now(self, id: str, do) -> None:
        """Make a change whose approval comes after. One that can't be made takes its request back, so
        nobody is asked about something that never happened."""
        def undone(why: str) -> None:
            self._emit("approval.withdrawn", {"id": id, "reason": f"It couldn't be done: {why}"[:TEXT],
                                              **self._signed(self._person(self.actor))})
        if do is None:
            why = self._carry_out(self._approval(id))
            if why:
                undone(why)
                raise Invalid(why)
            return
        try:
            do(id)
        except Exception as err:  # noqa: BLE001 - whatever stopped it is still what's answered
            undone(str(err) if isinstance(err, Invalid) else "something went wrong.")
            raise
        self._emit("approval.finished", {"id": id, "ok": True, "why": "", **self._signed(self._person(self.actor))})

    def _ask_after(self, kind, context: dict, subject: dict, draft_id, reason: str, write, refused) -> tuple[dict, object]:
        """Make a change now and ask for its approval: (the request, the change's own answer)."""
        class Refused(Exception):
            pass

        told: dict = {}

        def do(id: str) -> None:
            told["answer"] = write(id)
            if refused(told["answer"]):
                raise Refused

        if subject.get("id") is None:  # something new, with no draft to be about: by its name
            subject = {**subject, "id": new_id()}
        try:
            request = self._ask(kind, context, subject, draft_id, reason, self._person(self.actor), after=True, do=do)
        except Refused:
            return {}, told["answer"]
        return request, told["answer"]

    def _end_request(self, r: dict, reason: str) -> None:
        self._emit("approval.withdrawn", {"id": r["id"], "reason": reason, **self._signed(self._person(self.actor))})
        self._ended(r, reason)

    def _withdraw_request_of(self, draft: dict, note: str) -> None:
        """A draft waiting for approval is being given up: so is its request."""
        r = self.s.node(self.org, draft.get("approval_id") or "", "ApprovalRequest")
        if r is None or r["status"] != WAITING:
            return
        if not self._sent_by_me(r):
            self._approval_admin("withdraw someone else's request")
        self._emit("approval.withdrawn", {"id": r["id"], "reason": _text(note, "reason", max_len=TEXT),
                                          **self._signed(self._person(self.actor))})

    def _raises(self, r: dict) -> set[str]:
        """The requests an approval would raise jobs from: the one it's for, or those among its draft's changes."""
        if not r["draft_id"]:
            return {r["subject"]["id"]} if r["kind"] == "raise_job" else set()
        draft = self.s.node(self.org, r["draft_id"], "PlanDraft") or {}
        return {str(c["args"].get("request_id")) for c in draft.get("changes") or [] if c["do"] in RAISES}

    def _overtake(self, r: dict, reason: str) -> None:
        """What a waiting request would do has just been settled another way (``reason``, by whoever is acting), so it
        closes by itself and nobody is left to answer it. A draft it holds goes back to whoever made it."""
        who = self._person(self.actor)
        self._emit("approval.overtaken", {"id": r["id"], "reason": reason, **self._signed(who)})
        self._ended(r, f"{reason[:1].upper()}{reason[1:]} by {who['name']}.")

    def _ended(self, r: dict, reason: str) -> None:
        """A request ended without a yes: tell whatever holds the change (a draft opens again)."""
        kind = _kinds.KINDS.get(r["kind"])
        if kind is None or kind.ended is None or r["after"]:
            return
        try:
            kind.ended(self, r, reason)
        except (Invalid, NotFound) as err:  # gone, or open already: the answer stands all the same
            logger.info("a request ended with nothing to give back (%s): %s", r["kind"], err)

    def ask_approval_again(self, request_id: str, reason: str | None = None) -> dict:
        """Send a request again: one sent back or rejected, or one still waiting whose rules have changed. It asks for
        everything the change does now, under every one of today's rules, as sending it for the first time would.
        Whoever made the change is still its author, whoever sends it."""
        said = None if reason is None else _text(reason, "reason", max_len=TEXT)

        def look() -> tuple[dict, _gate.Asked]:
            r = self._approval(request_id)
            if not self._sent_by_me(r):
                self._approval_admin("send someone else's request again")
            if r["status"] == _requests.APPROVED or r["after"]:
                raise Invalid("This was approved: there's nothing to send again." if not r["after"] else
                              "This is done already, so it can't be sent again. It still waits for its answer."
                              if r["status"] == WAITING else "This is done already, so it can't be sent again.")
            kind, over = _kinds.KINDS.get(r["kind"]), self._over(r)
            if over:
                raise Invalid(over)
            if kind is None:
                raise Invalid("This kind of change can't be sent for approval any more.")
            asked = kind.fresh(self, r) if kind.fresh else _gate.Asked(r["kind"], r["context"], r["subject"])
            if asked is None:
                raise _not_covered(r)
            return r, asked

        def send(found: tuple[dict, _gate.Asked]) -> dict:
            r, asked = found
            return self._ask(asked.kind, asked.context, asked.subject, r["draft_id"], r["reason"] if said is None else said,
                             r["asked_by"], replaces=r,
                             first=asked.basis and (lambda: self._draft_from_now(r["draft_id"], asked.basis)))

        # Looked at again if somebody changes something meanwhile: a change added to the draft just then is asked about too.
        return when_settled(self, look, send)

    def withdraw_approval(self, request_id: str, reason: str = "") -> dict:
        """Take back a request that's still waiting: whoever sent it, or an administrator."""
        r = self._approval(request_id)
        if not self._sent_by_me(r):
            self._approval_admin("withdraw someone else's request")
        if r["status"] != WAITING:
            raise Invalid(f"This isn't waiting any more: it was {_words.ended_words(r)}.")
        if r["after"]:
            raise Invalid("The change is made already, so its request can't be withdrawn. Undo the change, and ask "
                          "whoever is waited for to reject it with that reason.")
        self._end_request(r, _text(reason, "reason", max_len=TEXT))
        return self.approval_request(r["id"])

    # ---- answering ------------------------------------------------------------------------

    def answer_approval(self, request_id: str, answer: str, text: str = "", for_person: str | None = None) -> dict:
        """Approve, reject or send back a request, as the person signed in. ``for_person``: whoever they
        stand in for. Rejecting needs a reason and sending back a comment. The last yes makes the
        change; if it can't be made, the request says why and nothing is written."""
        who = self._person_here("answer a request for approval")
        if answer not in _requests.ANSWERS:
            raise Invalid("Answer approve, reject or send_back.")
        r = self._approval(request_id)
        if r["status"] != WAITING:
            raise Changed(("This isn't waiting any more: " if (r["withdrawn"] or {}).get("itself") else
                           "This has been answered already: ") + f"{_words.ended_words(r)}.")
        standing = self._standing(r)
        ways = standing.ways(who["uid"])
        way = next((w for w in ways if w["for"] == for_person), None) if for_person else ways[0] if ways else None
        if way is None:
            raise NotYours(self._why_not_you(r, standing, who["uid"]))
        text = _text(text, "reason" if answer == REJECT else "comment", max_len=TEXT)
        if answer == REJECT and not text:
            raise Invalid("Say why you're rejecting it, so whoever sent it knows what to do.")
        if answer == SEND_BACK and not text:
            raise Invalid("Say what should change, so whoever sent it knows what to do.")
        if answer == SEND_BACK and r["after"]:
            raise Invalid("This is done already, so it can't be sent back. Approve it, or reject it with a reason.")
        answer_id = new_id()
        self._emit("approval.answered", {
            "id": r["id"], "answer_id": answer_id, "answer": answer, "step": r["step"], "asks": way["asks"],
            "second": way["second"], "for": self._person(way["for"]) if way["for"] else None, "text": text,
            "everyone": standing.everyone() if answer == APPROVE else {}, **self._signed(who)})
        if answer == APPROVE:
            self._after_last_yes(r["id"], answer_id)
        elif (self._approval(r["id"])["decided"] or {}).get("id") == answer_id:
            self._ended(r, text)
        return self.approval_request(r["id"])

    def _why_not_you(self, r: dict, standing: Standing, uid: str) -> str:
        """Why someone can't answer a waiting request, in words."""
        if any(uid in standing.heard(a)[1] for a in standing.step["asks"]):
            return f"You've answered this already. It still waits for {standing.waiting_for()}."
        named = any(uid in _rules.uids_of(a, standing.groups) for step in r["steps"] for a in step["asks"])
        if named and uid in r["authors"]:
            return "This is your own change, so someone else has to approve it."
        return f"This isn't waiting for you. It waits for {standing.waiting_for()}."

    def _after_last_yes(self, request_id: str, by_id: str) -> None:
        """Make the change, when the answer (or step) ``by_id`` is the one that approved it: two people
        answering at once can't make it twice."""
        r = self._approval(request_id)
        if r["status"] == _requests.APPROVED and (r["decided"] or {}).get("id") == by_id and not r["after"]:
            self._carry_out(r)

    def _carry_out(self, r: dict) -> str | None:
        """Run the kind's handler for a request; what stopped it, or None. The request keeps either answer."""
        kind = _kinds.KINDS.get(r["kind"])
        if kind is None or kind.approved is None:
            return None  # nothing runs: whoever asked goes ahead (approval_allows)
        why, tried = None, kind.all_or_nothing or bool(r["draft_id"])  # a draft is issued whole, or not at all
        try:
            if not tried:
                kind.approved(self._on_a_copy(self.s), r)  # what fails on a throwaway copy is never tried for real
                tried = True
            kind.approved(self, r)
        except NotFound:
            why = "Something it changes isn't there any more."
        except Invalid as err:
            why = str(err)
        except Exception:  # noqa: BLE001 - the yes is recorded: say the change wasn't made, and let it be tried again
            logger.exception("an approved change couldn't be made (%s)", r["kind"])
            why = "Something went wrong while making the change. " + (
                "Look at what it changes before you try again." if tried and not (kind.all_or_nothing or r["draft_id"]) else
                "Nothing was changed. Try again.")
        self._emit("approval.finished", {"id": r["id"], "ok": why is None, "why": why or "",
                                         **self._signed(self._person(self.actor))})
        return why

    def retry_approved(self, request_id: str) -> dict:
        """Make an approved change that couldn't be made when it was approved (what stopped it has been
        put right). It needs no new approval: it's the change people said yes to."""
        r = self._approval(request_id)
        self._person_here("put an approved change in place")
        kind = _kinds.KINDS.get(r["kind"])
        if r["status"] != _requests.APPROVED or r["after"] or not (kind and kind.approved):
            raise Invalid("There's nothing to try again: this isn't an approved change waiting to be made.")
        if (r["carried"] or {}).get("ok"):
            raise Invalid("This change is made already.")
        self._carry_out(r)
        return self.approval_request(r["id"])

    def approval_allows(self, approval_id: str | None, kind: str | None, draft_id: str | None = None,
                        subject_id: str | None = None) -> bool:
        """Whether an approval covers what is about to be done: given for this kind of change, to this
        draft or subject, and not used yet. For whoever writes the change, as the last check before it.
        ``kind`` None: whatever its draft holds."""
        r = self.s.node(self.org, str(approval_id or ""), "ApprovalRequest")
        if r is None or (kind and kind not in r["kinds"]) or (r["carried"] or {}).get("ok"):
            return False
        if r["status"] != _requests.APPROVED and not (r["after"] and r["status"] == WAITING):
            return False
        return r["draft_id"] == draft_id if draft_id else bool(subject_id) and r["subject"]["id"] == subject_id

    def approval_used(self, approval_id: str) -> None:
        """Mark an approval as used, for a kind nothing runs for: the change it was for has been made."""
        r = self._approval(approval_id)
        if r["status"] == _requests.APPROVED and not (r["carried"] or {}).get("ok"):
            self._emit("approval.finished", {"id": r["id"], "ok": True, "why": "",
                                             **self._signed(self._person(self.actor))})

    # ---- when nobody answers -----------------------------------------------------------------

    def _settle_waiting(self) -> int:
        """Move on the requests that now have all they need because someone they waited for has left. A
        step nobody has approved never moves on."""
        moved = 0
        for r in self._waiting_requests():
            # A later step can be in the same state, so look again until it isn't.
            for _ in r["steps"]:
                standing = self._standing(r)
                if not standing.settled():
                    break
                move_id = new_id()
                self._emit("approval.moved_on", {"id": r["id"], "move_id": move_id, "everyone": standing.everyone(),
                                                 **self._signed(self._person(self.actor))})
                self._after_last_yes(r["id"], move_id)
                moved, r = moved + 1, self._approval(r["id"])
        return moved

    def remind_approvals(self) -> list[dict]:
        """The daily look at waiting requests: move on what a leaver held up, and work out who is due a
        reminder (or, for a second group, its first notice). Each is recorded as given, so none is given
        twice; nothing is sent from here. ``[{request, kind, people: [{uid, name, email}]}]``."""
        if not is_team(self.org) or not self._waiting_requests():
            return []
        self._settle_waiting()
        team, out = self._need_team(), []
        for r in self._waiting_requests():
            due = self._standing(r).due()
            if not due:
                continue
            asked = [{**d, "people": [self._person(u) for u in d["people"]]} for d in due]
            self._emit("approval.reminded", {"id": r["id"], "step": r["step"], "asked": asked,
                                             "on": self.today(), "at": _utc_now()})
            row = self._request_row(self._approval(r["id"]))
            out += [{"request": row, "kind": d["kind"],
                     "people": [{**p, "email": (team.person(p["uid"]) or {}).get("email")} for p in d["people"]]}
                    for d in asked]
        return out
