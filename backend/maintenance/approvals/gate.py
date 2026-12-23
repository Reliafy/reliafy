"""What every change goes through before it's written: with a team's approval rules, whether somebody
has to say yes first.

Every way in calls :func:`through`: the app's routes (routers/maintenance/_gate.py), the maintenance
tool's actions, which are also the API's and the CLI's (mcp_tools/gate.py), an import, a device's queued
changes (sync.py), a draft being issued. It takes the class of the change (write_classes.py) and what
makes it.

* **No rule covers that class of change**, or this is somebody's own workspace: it is made, as before.
* **A plan change, and a rule covers those**: it's made on a throwaway copy first, and what it touched
  there is what the rules are matched on (:func:`decide`). No rule matches: it is made. One does: nothing
  is written, and :class:`Held` says which rules, who would be asked and how to send it.
* **Putting a visit off, skipping one, closing a job**: the method that does it knows what it touches, so
  it asks here itself (:meth:`GateOps.decide_one`), with no copy.
* **A batch or a draft** carries other changes: it has tried them on a copy already, and asks
  :func:`decide` with that.

Whoever gets :class:`Held` makes the same change again, saying (:data:`ASKING`) that it's to be sent for
approval, and why, or (where the rules allow it) made now and approved after. Sent, a plan change waits as
a draft holding it, and one of the others is kept on its request; the last yes makes it (kinds.py), as
whoever asked for it.

:func:`check` is underneath all of that: every event a live workspace is about to write goes past it, and
one a rule covers that nobody looked at is refused. It is there for a way in added later that forgets.
"""

from __future__ import annotations

import contextvars
import dataclasses
import logging
from typing import Any, Callable

from backend.maintenance import write_classes as _classes
from backend.maintenance.approvals import words as _words
from backend.maintenance.approvals.people import is_team
from backend.maintenance.core.errors import Invalid, NotFound

logger = logging.getLogger(__name__)

#: The kinds of change (kinds.py) a plan change can be.
PLAN_KINDS = frozenset({"plan_change", "change_legal_or_safety_task"})
#: The events one method alone writes, after asking :meth:`GateOps.decide_one`: the kinds each can be.
ALONE = {"visit.deferred": frozenset({"defer_visit", "past_limit"}),
         "visit.skipped": frozenset({"skip_visit", "past_limit"}), "work_order.closed": frozenset({"close_job"})}
SEND_ACTION = "approvals.send"
NOT_NEEDED = "No approval rule covers this, so it doesn't need approval. Nothing has been changed: go ahead and make it."
MOVED = "It has changed since this was sent for approval"


@dataclasses.dataclass
class Asking:
    """What someone told that a change needs approval says back, with the same change: send it (``reason``:
    why it's wanted), or make it ``now`` and have it approved after."""
    reason: str = ""
    now: bool = False
    settled: bool = False  # a rule covered the change, so this was needed
    request: dict | None = None  # the request it made


ASKING: contextvars.ContextVar[Asking | None] = contextvars.ContextVar("maintenance_asking", default=None)

#: The app's own changes, by route function name: ``run(m, args)`` makes one again on a Maintenance, from
#: what was kept of it. Filled by the routes as they're declared (routers/maintenance/_gate.py).
SCREENS: dict[str, Callable[[Any, dict], Any]] = {}
SCREEN_AREA = "app"


class Held(Invalid):
    """A rule covers this change: nothing was written (HTTP 409). ``answer`` is what every way in gives:
    ``{kind, rules: [{id, title}], steps: [[who, in words]], who, says, now, send}``."""

    status = 409

    def __init__(self, answer: dict):
        super().__init__(f"This needs approval: {answer['who']}. Nothing has been changed.")
        self.answer = answer
        self.agent = (f"To send it: maintenance {SEND_ACTION} {{changes: [the same change], reason}}."
                      + (" With now: true it's made at once and approved after." if answer["now"] else "")
                      + " Only a person signed in to the app can approve it.")


class Sent(Exception):
    """The change went for approval rather than being made (HTTP 202): not a refusal, so nothing that
    handles those stops it on its way out. ``request``: the request, as approvals.approval_request reads it."""

    def __init__(self, request: dict):
        super().__init__("Sent for approval.")
        self.request = request

    @property
    def answer(self) -> dict:
        return {"sent_for_approval": self.request,
                "detail": f"Sent for approval. It waits for {self.request['waiting_for']}; nothing has been changed yet."}


class NotLookedAt(RuntimeError):
    """A change a rule covers got as far as being written without coming through here: a mistake in the
    code that made it, so not something to show as a refusal."""


@dataclasses.dataclass(frozen=True)
class Change:
    """One change on its way in."""
    cls: str  # what it is (write_classes.py)
    run: Callable[[Any], Any]  # makes it on a Maintenance (a copy to try it on, then the workspace) and answers
    ops: Callable[[], list[dict]]  # it as a draft keeps it: [{do, args}]
    refused: Callable[[Any], bool] = lambda answer: False  # whether an answer is a refusal


# ---- which rules there are --------------------------------------------------------------------

def rehearsing(m) -> bool:
    """Whether ``m`` acts on a throwaway copy whose changes are looked at afterwards."""
    return bool(getattr(m.s, "scratch", False)) and not m.for_real


def kinds(m) -> frozenset:
    """The kinds of change the workspace's rules cover: none in somebody's own workspace, or with no rules."""
    if not is_team(m.org):
        return frozenset()
    if "rule_kinds" not in m._memo:  # forgotten at the next event, which may be a rule
        m._memo["rule_kinds"] = frozenset(k for r in m._approval_rules() for k in r["what"])
    return m._memo["rule_kinds"]


# ---- the way through ----------------------------------------------------------------------------

def through(m, change: Change):
    """Make a change, or hold it back: its answer, or :class:`Held` or :class:`Sent` raised."""
    if rehearsing(m) or m.system or not kinds(m):
        return change.run(m)
    if change.cls == _classes.PLAN and kinds(m) & PLAN_KINDS:
        return _look_first(m, change)
    # EACH: a batch or a draft, which asks decide() about what it carries. The rest: nothing a rule can
    # cover, or one of ALONE, whose method asks.
    m.let_through = m.let_through or change.cls != _classes.EACH
    return change.run(m)


def _look_first(m, change: Change):
    from backend.maintenance.plan_drafts import Trial

    copy = m._rehearsal_copy()
    answer = change.run(copy)
    if change.refused(answer) or not (copy.s.log.since(0) or copy.later):
        return answer  # refused, or it changes nothing: the same answer as making it
    ops = change.ops()
    trial = Trial(m, copy, [{"index": i, **op} for i, op in enumerate(ops)], {"results": [], "failed": None})
    return decide(m, trial, ops, lambda approval: change.run(m), refused=change.refused)


def decide(m, trial, changes: list[dict], write: Callable[[str | None], Any], draft: dict | None = None,
           refused: Callable[[Any], bool] = lambda answer: False):
    """What a trial of some changes did, matched against the rules: ``write(approval id or None)`` them, or
    hold them. ``changes``: as a draft keeps them; ``draft``: the draft they are in already."""
    if rehearsing(m) or m.system:
        return write(None)
    if not kinds(m):
        return write(None)

    def go(approval):
        m.let_through, m.all_settled, m.batch_approval = True, True, approval
        return write(approval)

    from backend.maintenance.approvals.says import plan_lines

    context = _what_it_is(m, trial)
    if context is None:
        return go(None)
    kind = context.pop("kind")
    context["says"] = (plan_lines(trial) if kind == "plan_change" else []) + [
        line for part in (context, *context.get("also", [])) for line in part.get("says") or []]
    title = (draft or {}).get("title") or _title(context["says"], trial)
    subject = {"id": draft["id"], "name": title, "label": "PlanDraft"} if draft else _subject(m, trial, title)
    context["one_change"] = draft is None
    if draft:
        context["author_ids"] = m._draft_authors(draft)

    def send(reason: str) -> dict:
        if draft:
            return m.request_approval(kind, context, subject, draft["id"], reason)
        new = m._draft_of(trial, changes, title, reason)
        if subject["id"] is None:
            subject.update(id=new["id"], label="PlanDraft")
        return m._ask(kind, context, subject, new["id"], reason, m._person(m.actor),
                      first=lambda: m._emit("plan_draft.opened", new))

    return _settle(m, kind, context, subject, go, send, draft_id=(draft or {}).get("id"), refused=refused)


def foresee(m, trial, changes: list[dict]) -> dict | None:
    """For a dry run: what :class:`Held` would say of these changes, or None when they'd be made."""
    if rehearsing(m) or m.system or not kinds(m):
        return None
    token = ASKING.set(None)
    try:
        decide(m, trial, changes, lambda approval: None)
    except Held as err:
        return err.answer
    finally:
        ASKING.reset(token)
    return None


def _settle(m, kind: str, context: dict, subject: dict, write, send, draft_id=None, refused=lambda answer: False):
    asking, plan = ASKING.get(), m._approval_plan(kind, context)
    if plan["refused"]:
        raise Invalid(plan["refused"])
    if not plan["steps"]:
        if asking:
            raise Invalid(NOT_NEEDED)
        return write(None)
    if asking is None:
        raise Held(_held(m, kind, context, plan))
    asking.settled = True
    if asking.now:
        asking.request, answer = m._ask_after(kind, context, subject, draft_id, asking.reason, write, refused)
        return answer
    asking.request = send(asking.reason)
    raise Sent(asking.request)


def _held(m, kind: str, context: dict, plan: dict) -> dict:
    team = m._need_team()
    steps = [[_words.step_text(a, a["name"]) for a in s["asks"]] for s in plan["steps"]]
    return {"kind": kind, "rules": [{"id": r["id"], "title": _words.rule_title(r, team.currency)} for r in plan["rules"]],
            "steps": steps, "who": _words.who_in_order(plan["steps"]), "facts": _words.facts_texts(plan["facts"], team.currency),
            "says": (context.get("says") or [])[:20], "now": plan["after"], "send": SEND_ACTION}


def _what_it_is(m, trial) -> dict | None:
    """What some changes come to, as the context a rule is matched on, with its ``kind``; ``also``: the
    others, for a batch that is several. None: nothing a rule can cover."""
    events = trial.copy.s.log.since(0)
    parts = []
    if any(_classes.PLAN in _classes.class_of(e) for e in events):
        parts.append({"kind": "plan_change", **m._context_of(trial)})
    parts += trial.copy.asks
    if not parts:
        return None
    first, *rest = parts
    return {**first, **({"also": rest} if rest else {})}


def _title(says: list[str], trial) -> str:
    first = says[0] if says else f"{len(trial.ops)} changes"
    more = len(says) - 1
    return (first if len(first) <= 150 else first[:149] + "…") + (f" and {more} more" if more > 0 else "")


def _subject(m, trial, title: str) -> dict:
    """What one change is to: the record it names, when it changes that and nothing else goes by it.
    ``id`` None: its draft, once there is one."""
    touched = set(trial.touched())
    if len(trial.ops) == 1:
        for value in trial.ops[0]["args"].values():
            node = m.s.node(m.org, value) if isinstance(value, str) and value in touched else None
            if node is not None and node["label"] in ("Task", "WorkPackage", "FailureMode", "WorkOrder"):
                return m._about(node["id"])
    return {"id": None, "name": title, "label": None}


# ---- underneath --------------------------------------------------------------------------------------

def check(m, type: str, payload: dict) -> None:
    """Before anything is written to a workspace (``_emit``): refuse a change a rule covers that nobody
    looked at, and one sent for approval that needs none."""
    if rehearsing(m) or m.system:
        return
    asking = ASKING.get()
    if asking and not asking.settled and _classes.class_of({"type": type, "payload": payload}) != {_classes.FREE}:
        raise Invalid(NOT_NEEDED)
    covered = kinds(m)
    if not covered:
        return
    missed = [t for t in _leaves(type, payload) if (
        ALONE[t] & covered and not (m.all_settled or ALONE[t] & m.settled) if t in ALONE else
        covered & PLAN_KINDS and _classes.EVENTS[t] == _classes.PLAN and not m.let_through)]
    if missed:
        logger.error("a maintenance change an approval rule covers wasn't looked at first, so it was refused: %s "
                     "(in %s, by %s)", ", ".join(dict.fromkeys(missed)), type, m.actor)
        raise NotLookedAt(f"{missed[0]} needs to go through approvals/gate.py before it's written.")


def _leaves(type: str, payload: dict):
    """An event's type, or, for one that carries others, each of theirs."""
    if _classes.EVENTS[type] != _classes.EACH:
        yield type
        return
    for e in payload.get("events") or []:
        yield from _leaves(e["type"], e["payload"])


class GateOps:
    """Mixed into Maintenance (through ApprovalOps): where one change stands with the rules."""

    #: Reliafy's own work (the daily run raising jobs, a script an operator runs), not somebody's change:
    #: no rule holds it.
    system = False
    #: On a copy whose events go into the log as they are (sync.py), so what happens there is for real.
    for_real = False
    #: The rules have been looked at for what this Maintenance is about to write.
    let_through = False
    #: The same, for a whole batch or draft: each of ALONE in it too (with the request it was made under).
    all_settled = False
    batch_approval: str | None = None
    #: The request whose approval a change is being made with.
    approval_in_hand: str | None = None

    def _gate_state(self) -> None:
        self.settled: set = set()  # the kinds of ALONE looked at
        self.replacing: set = set()  # jobs a replacement opened, to be closed with it at once
        self.asks: list[dict] = []  # on a copy: what each of ALONE done there was, for whoever tried it
        self.later: list = []  # on a copy: what to do outside the log once it's written for real

    def afterwards(self, do: Callable[[Any], Any]) -> None:
        """Something a change does outside the log (a saved analysis, a mission's diagram): ``do(m)`` now, or,
        on a copy, once whoever tried it writes it for real."""
        if rehearsing(self):
            self.later.append(do)
        else:
            do(self)

    def decide_one(self, kind: str, context: dict, change: dict, subject, write: Callable[[str | None], Any],
                   past: str | None = None):
        """One of ALONE, just before its first event: ``write(approval id or None)`` it, or hold it.

        ``change``: it as ``{do, args}``, kept on the request and made on the last yes. ``context`` as
        facts.py takes it, with ``still``: what has to be the same then as it is now, by name. ``past``: why
        it goes past a limit, when it does: refused unless a rule allows that."""
        if past:
            context = {**context, "past_limit": True, "past_why": past}

        def go(approval):
            self.settled |= {kind, "past_limit"}
            return write(approval)

        if self.approval_in_hand:
            self._still_so(context)
            return go(self.approval_in_hand)
        if rehearsing(self):
            self.asks.append({"kind": kind, **context, "change": change})
            return go(None)
        if self.all_settled:
            return go(self.batch_approval)
        if past and "past_limit" not in kinds(self):
            raise Invalid(past)
        if self.system or not kinds(self) & {kind, *(("past_limit",) if past else ())}:
            return go(None)

        context, subject = {**context, "change": change}, self._about(subject)
        return _settle(self, kind, context, subject, go, lambda reason: self._ask(
            kind, context, subject, None, reason, self._person(self.actor)))

    def _still_so(self, context: dict) -> None:
        """An approved deferral is of the visit it was asked for: refused when that has been done or moved."""
        request = self.s.node(self.org, self.approval_in_hand, "ApprovalRequest") or {}
        asked = (request.get("context") or {}).get("still")
        if asked is not None and asked != context.get("still"):
            raise Invalid(f"{MOVED}, so it wasn't done. Look at where it is now, and ask again if it's still wanted.")

    def _as_author(self, request: dict):
        """A Maintenance acting as whoever asked for a change, with its approval in hand: what the last yes
        makes is theirs. Nobody is signed in on it, so it can answer nothing."""
        who = request["asked_by"]
        m = type(self)(self.s, self.org, who["uid"], limited=self.limited, time_zone=self.time_zone, as_of=self.as_of)
        m.cmms, m.free_caps, m.signed_in_as = self.cmms, self.free_caps, who["name"]
        m.approval_in_hand = request["id"]
        return m

    def _make_kept(self, change: dict):
        """Make the one change a request kept, on this Maintenance."""
        from backend.maintenance.mcp_tools import write_actions

        passed = write_actions.run(self, write_actions.parse([change], kept=[change]), dry=rehearsing(self))
        if passed["failed"]:
            raise Invalid(passed["failed"]["error"].split("): ", 1)[-1])
        return passed["results"][0]["result"]

    def _context_again(self, request: dict) -> dict:
        """The context of the change a request kept, as it is now, for one sent again."""
        change = request["context"].get("change")
        if not change:
            return request["context"]
        copy = self._rehearsal_copy()
        copy._make_kept(change)
        if not copy.asks:
            raise Invalid("There's nothing to send again: make the change afresh.")
        return {k: v for k, v in copy.asks[0].items() if k != "kind"}


def make(m, request: dict):
    """The last yes: make what was approved, as whoever asked for it (kinds.py runs this)."""
    author = m._as_author(request)
    if request.get("draft_id"):
        return author.issue_draft(request["draft_id"], approval_id=request["id"])
    change = request["context"].get("change")
    if not change:
        raise Invalid("This request has no change to make. Make the change again, and send that.")
    try:
        return author._make_kept(change)
    except NotFound:
        raise Invalid("Something it changes isn't there any more.") from None
