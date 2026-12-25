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
  it asks here itself (``decide_one``, gate_ops.py), with no copy.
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
from backend.maintenance.approvals.says import plan_lines
from backend.maintenance.core.errors import Invalid, NotFound
from backend.maintenance.long_work import when_settled
from backend.maintenance.rcm_decisions import SERIOUS
from backend.maintenance.store import new_id

logger = logging.getLogger(__name__)

#: The kinds of change (kinds.py) a plan change can be.
PLAN_KINDS = frozenset({"plan_change", "change_legal_or_safety_task"})
#: The events one method alone writes, after asking ``decide_one`` (gate_ops.py): the kinds each can be.
ALONE = {"visit.deferred": frozenset({"defer_visit", "past_limit"}),
         "visit.skipped": frozenset({"skip_visit", "past_limit"}), "work_order.closed": frozenset({"close_job"}),
         "work_order.reopened": frozenset({"close_job"}), "work_order.close_reworded": frozenset({"close_job"}),
         "work_order.legal_answered": frozenset({"close_job"}),
         "work_order.line_taken_off": frozenset({"skip_visit", "past_limit"}), "request.raised": frozenset({"raise_job"})}
#: What recording work can add to the plan on the way, and still be a record: a failure mode named in words.
FOUND = frozenset({"failure_mode.added"})
#: And what a sheet of past work can: the date a replacement task already had, written down so that what the sheet
#: says was fitted doesn't move it (imports/orders.py, ``_keep_dates``). The plan is the same after it as before.
KEPT = frozenset({"task.rescheduled"})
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


class Held(Invalid):
    """A rule covers this change: nothing was written (HTTP 409). ``answer`` is what every way in gives:
    ``{kind, rules: [{id, title}], steps: [[who, in words]], who, facts, says, cost_note, reason, now, waiting,
    send}``."""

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


@dataclasses.dataclass(frozen=True)
class Asked:
    """What a change asks the rules for: ``kind`` and ``context`` (facts.py), its first part, with the others in the
    context's ``also``; ``subject``, what it's to; ``title``, it in a line; ``basis``, for a draft sent again: what
    it starts from now."""
    kind: str
    context: dict
    subject: dict
    title: str = ""
    basis: dict | None = None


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
    for_real: "ForReal | None" = None  # given for a dry run whose answer says what a rule would hold


@dataclasses.dataclass(frozen=True)
class ForReal:
    """The change a dry run was of: ``run`` makes it, on a copy, and ``tell`` puts what a rule would hold of it
    (``needs_approval``) in the dry run's answer."""
    run: Callable[[Any], Any]
    tell: Callable[[Any, dict], Any]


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
    m.recording = m.recording or change.cls not in (_classes.PLAN, _classes.EACH)
    if change.cls == _classes.PLAN and kinds(m) & PLAN_KINDS and not rehearsing(m) and not m.system:
        return _look_first(m, change)
    # Another plan change: no rule covers any. EACH: a batch or a draft, which asks decide() about what it
    # carries. The rest: nothing a rule can cover, or one of ALONE, whose method asks. check() holds each to that.
    return change.run(m)


def _look_first(m, change: Change):
    from backend.maintenance.plan_drafts import Trial

    real = change.for_real

    def look() -> Callable[[], Any]:
        live, copy = m._copies()
        answer = change.run(copy)
        if change.refused(answer):
            return lambda: answer
        written = bool(copy.s.log.since(0) or copy.later)
        if real and not written:
            try:
                written = not change.refused(real.run(copy)) and bool(copy.s.log.since(0))
            except (Invalid, NotFound):
                written = False  # said when it's made
        if not written:
            return lambda: answer  # it changes nothing: the same answer as making it
        ops = change.ops()
        trial = Trial(live, copy, [{"index": i, **op} for i, op in enumerate(ops)], {"results": [], "failed": None})
        if real:
            held, tell = foresee(m, trial, ops), real.tell
            return lambda: tell(answer, held) if held else answer
        return decide(m, trial, ops, lambda approval: change.run(m), refused=change.refused)

    # Looked at with nothing locked (long_work.py), and again if somebody changed something meanwhile. Where
    # that never stops, the last look stands: the change is checked as it's made, as any other is.
    return when_settled(m, look, lambda go: go, busy=lambda go: go)()


def decide(m, trial, changes: list[dict], write: Callable[[str | None], Any], draft: dict | None = None,
           refused: Callable[[Any], bool] = lambda answer: False) -> Callable[[], Any]:
    """What a trial of some changes did, matched against the rules: what to do about it, as a function to
    call. That is ``write(approval id or None)``, or, for whoever said so, sending them; otherwise a change
    a rule covers raises :class:`Held` here. Nothing is written before the function is called.
    ``changes``: as a draft keeps them; ``draft``: the draft they are in already."""
    if rehearsing(m) or m.system or not kinds(m):
        return lambda: write(None)

    def go(approval):
        m.let_through, m.all_settled, m.batch_approval = True, True, approval
        return write(approval)

    asked = asked_for(m, trial, changes, draft, one_change=draft is None)
    if asked is None:
        return lambda: go(None)
    kind, context, subject = asked.kind, asked.context, asked.subject

    def send(reason: str) -> dict:
        if draft:
            return m.request_approval(kind, context, subject, draft["id"], reason)
        trial.need_room()
        kept = [_classes.as_said(c, m.today()) for c in changes]
        new = m._new_draft(new_id(), kept, trial.basis(), asked.title, reason)
        if subject["id"] is None:
            subject.update(id=new["id"], label="PlanDraft")
        return m._ask(kind, context, subject, new["id"], reason, m._person(m.actor),
                      first=lambda: m._emit("plan_draft.opened", new))

    return settle(m, kind, context, subject, go, send, draft_id=(draft or {}).get("id"), refused=refused,
                  given=(draft or {}).get("reason") or "")


def foresee(m, trial, changes: list[dict], draft: dict | None = None) -> dict | None:
    """For a dry run: what :class:`Held` would say of these changes, or None when they'd be made (or
    refused, which whoever makes them is told)."""
    token = ASKING.set(None)
    try:
        decide(m, trial, changes, lambda approval: None, draft=draft)
    except Held as err:
        return err.answer
    except Invalid:
        return None
    finally:
        ASKING.reset(token)
    return None


def settle(m, kind: str, context: dict, subject: dict, write, send, draft_id=None,
           refused=lambda answer: False, given: str = "") -> Callable[[], Any]:
    """What to do about one kind of change, as :func:`decide` answers it. ``given``: the reason it came with
    (a deferral has one), which whoever approves it reads unless another is sent."""
    asking, plan = ASKING.get(), m._approval_plan(kind, context)
    if plan["refused"]:
        raise Invalid(plan["refused"])
    if not plan["steps"]:
        if asking:
            raise Invalid(NOT_NEEDED)
        return lambda: write(None)
    if asking is None:
        raise Held({**_held(m, kind, context, plan), "reason": given, "waiting": m._waits_already(kind, context, subject, draft_id)})
    asking.settled = True
    reason = asking.reason or given

    def now():
        asking.request, answer = m._ask_after(kind, context, subject, draft_id, reason, write, refused)
        return answer

    def later():
        asking.request = send(reason)
        raise Sent(asking.request)

    return now if asking.now else later


def _held(m, kind: str, context: dict, plan: dict) -> dict:
    team = m._need_team()
    steps = [[_words.step_text(a, a["name"]) for a in s["asks"]] for s in plan["steps"]]
    return {"kind": kind, "rules": [{"id": r["id"], "title": _words.rule_title(r, team.currency)} for r in plan["rules"]],
            "steps": steps, "who": _words.who_in_order(plan["steps"], {m.actor, *(context.get("author_ids") or [])}), "facts": _words.facts_texts(plan["facts"], team.currency),
            "says": (context.get("says") or [])[:20], "cost_note": _words.cost_note(plan["facts"], team.currency), "now": plan["after"], "send": SEND_ACTION}


def asked_for(m, trial, changes: list[dict], draft: dict | None = None, one_change: bool = False) -> Asked | None:
    """What a trial of some changes asks for: every part of what they did, whichever kind it is. The one place that
    works it out, so changes sent again ask for as much as they would the first time. None: nothing a rule can
    cover. ``one_change``: they're one change, or one save's, with nothing anyone keeps as a draft."""
    plan = plan_part(trial)
    parts = [*([plan] if plan else []), *trial.copy.asks]
    if not parts:
        return None
    kind, context = together(parts)
    title = (draft or {}).get("title") or title_of(context["says"], trial)
    # A draft only screens put changes in was opened to hold them (gather.py): it's one save, not a draft anyone keeps.
    context["one_change"] = one_change or all(c["do"].startswith(f"{_classes.SCREEN_AREA}.") for c in changes)
    subject = _subject(m, trial, title) if context["one_change"] else {"id": None, "name": title, "label": None}
    if draft:
        if subject["id"] is None:
            subject.update(id=draft["id"], label="PlanDraft")
        context["author_ids"] = m._draft_authors(draft)
    return Asked(kind, context, subject, title)


def together(parts: list[dict]) -> tuple[str, dict]:
    """The parts of a change, ``{kind, ...its context}`` each, as one: the first's kind, and its context with the
    others in ``also`` and what every one says."""
    first, *rest = parts
    context = {**first, **({"also": rest} if rest else {}), "says": [x for part in parts for x in part.get("says") or []]}
    return context.pop("kind"), context


def plan_part(trial) -> dict | None:
    """What a trial changed in the plan, as the context a rule is matched on, with its ``kind``; None: nothing."""
    if not _changes_plan(trial.copy) and not _less_serious(trial):
        return None
    return {"kind": "plan_change", **trial.live._context_of(trial), "says": plan_lines(trial)}


def not_asked_about(m, trial, request: dict) -> bool:
    """Whether changes that have been approved hold a kind of change a rule covers which ``request``, the one they were
    approved on, didn't ask about."""
    found = {part["kind"] for part in trial.copy.asks} & kinds(m)
    if kinds(m) & PLAN_KINDS and (_changes_plan(trial.copy) or _less_serious(trial)):
        found.add("plan_change")
    return bool(found - set(request["kinds"]))


def _changes_plan(copy) -> bool:
    return any(_classes.PLAN in _classes.class_of(e) for e in copy.s.log.since(0))


def is_plan_change(change: dict) -> bool:
    """Whether one change, as it's kept, is a plan change, whatever else it is."""
    return _classes.class_of_action(change["do"], change["args"]) == _classes.PLAN


def _less_serious(trial) -> bool:
    """Whether a failure mode with tasks stops being a safety or environmental one. That's a plan change though its
    tasks stay as they are: they'd no longer be ones a rule on safety tasks holds."""
    for nid in trial.touched():
        was, now = (m.s.node(m.org, nid, "FailureMode") for m in (trial.live, trial.copy))
        if was and now and was.get("consequence") in SERIOUS and now.get("consequence") not in SERIOUS \
                and any(not t.get("retired") for t in trial.live.s.inn(trial.live.org, nid, "MITIGATES")):
            return True
    return False


def title_of(says: list[str], trial) -> str:
    first = says[0] if says else f"{len(trial.ops)} changes"
    more = len(says) - 1
    return (first if len(first) <= 150 else first[:149] + "…") + (f" and {more} more" if more > 0 else "")


def _subject(m, trial, title: str) -> dict:
    """What one change, or one save's changes, are to: the record every one of them names and changes.
    ``id`` None: there isn't one, so it's their draft, once there is one."""
    touched = set(trial.touched())

    def named(op: dict) -> str | None:
        # What it's given, and what a failure report's action proposes.
        body = op["args"].get("body")
        change = (body if isinstance(body, dict) else op["args"]).get("change")
        for value in [*op["args"].values(), *(change.values() if isinstance(change, dict) else ())]:
            node = m.s.node(m.org, value) if isinstance(value, str) and value in touched else None
            if node is not None and node["label"] in ("Task", "WorkPackage", "FailureMode", "WorkOrder"):
                return node["id"]
        return None

    found = {named(op) for op in trial.ops}
    only = found.pop() if len(found) == 1 else None
    return m._about(only) if only else {"id": None, "name": title, "label": None}


# ---- underneath --------------------------------------------------------------------------------------

def with_a_record(type: str) -> frozenset:
    """The plan's events that recording work may write, in the event ``type`` that records it."""
    return FOUND | KEPT if type == "import.applied" else FOUND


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
    missed = [t for t, cls in _classes.leaves({"type": type, "payload": payload}) if (
        ALONE[t] & covered and not (m.all_settled or ALONE[t] & m.settled) if t in ALONE else
        covered & PLAN_KINDS and cls == _classes.PLAN and not (m.let_through or m.recording and t in with_a_record(type)))]
    if missed:
        logger.error("a maintenance change an approval rule covers wasn't looked at first, so it was refused: %s "
                     "(in %s, by %s)", ", ".join(dict.fromkeys(missed)), type, m.actor)
        raise NotLookedAt(f"{missed[0]} needs to go through approvals/gate.py before it's written.")


def make(m, request: dict):
    """The last yes: make what was approved, as whoever asked for it (kinds.py runs this)."""
    author = m._as_author(request)
    if request.get("draft_id"):
        return author.issue_draft(request["draft_id"], approval_id=request["id"])
    change = request["context"].get("change")
    if not change:
        raise Invalid("This request has no change to make. Make the change again, and send that.")
    # What it changes in the plan was asked about with the rest of it (_asked_again), when it was at all.
    author.let_through = bool(PLAN_KINDS & set(request["kinds"]))
    try:
        answer = author._make_kept(change)
    except NotFound:
        raise Invalid("Something it changes isn't there any more.") from None
    # Tried on a copy first (ops.py): check() would refuse this as it's written, in words for whoever wrote the code.
    if rehearsing(m) and not author.let_through and kinds(m) & PLAN_KINDS and is_plan_change(change) and _changes_plan(m):
        raise Invalid("It changes the plan too, and your team has added a rule on that since this was sent. "
                      "Make the change again, and send that: it asks everyone it should.")
    return answer
