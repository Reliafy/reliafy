"""What can need approval: one entry per kind of change, and what runs on the last yes.

A part of Maintenance that makes such a change registers its handler with :func:`on_approved`; one
that brings a new kind of change adds it with :func:`add_kind`. The kinds here are the ones a rule
can name ("What" on the settings screen).
"""

from __future__ import annotations

import dataclasses
from typing import Any, Callable, Iterable


# The conditions a rule may put on a change (rules.py). All of a rule's conditions must be true.
AT, BY_LAW, SAFETY, COST, DEFERRED, JOB_TYPES = "at", "by_law", "safety", "cost_from", "deferred_days_from", "job_types"


def _nothing_else(facts: dict) -> Iterable[str]:
    return ()


@dataclasses.dataclass(frozen=True)
class Kind:
    """One kind of change a rule can cover."""
    id: str
    label: str  # as the settings screen lists it: "Changing a plan"
    short: str  # as a rule's title starts: "Plan changes"
    doing: str  # in a sentence: "Alex wants to change a plan"
    conditions: frozenset  # the conditions that can be true of it: a rule on it may use only these
    #: The other kinds the same change is, from its facts (facts.py): rules on those apply too.
    also: Callable[[dict], Iterable[str]] = _nothing_else
    #: ``handler(m, request)``, run on the last yes. None: nothing runs, and whoever asked goes ahead.
    approved: Callable[[Any, dict], Any] | None = None
    #: The handler writes everything or nothing by itself, so it isn't tried on a copy first.
    all_or_nothing: bool = False
    #: For a change kept somewhere until it's approved (a draft). ``asked(m, request)`` runs as it's sent,
    #: so what was sent can't be edited meanwhile, and raises Invalid when it can't be sent;
    #: ``ended(m, request, reason)`` when it ends without a yes; ``fresh(m, request)`` answers its context
    #: as it is now, for a request sent again.
    asked: Callable[[Any, dict], Any] | None = None
    ended: Callable[[Any, dict, str], Any] | None = None
    fresh: Callable[[Any, dict], dict] | None = None


KINDS: dict[str, Kind] = {}


def add_kind(kind: Kind) -> Kind:
    """A kind of change a rule can name. Adding one that's there already replaces it."""
    KINDS[kind.id] = kind
    return kind


def on_approved(kind_id: str, handler: Callable[[Any, dict], Any], *, all_or_nothing: bool = False) -> None:
    """What to run when a change of this kind has its last yes: ``handler(m, request)``, on the
    Maintenance of whoever gave it. ``request`` is as :meth:`approval_request` stores it: ``context``
    (as given, so a caller can keep what it needs there), ``subject``, ``draft_id``, ``asked_by``.
    It raises Invalid with the reason when the change can't be made; the request then says so.
    Unless it is ``all_or_nothing``, it runs on a throwaway copy first, so a failure writes nothing."""
    KINDS[kind_id] = dataclasses.replace(KINDS[kind_id], approved=handler, all_or_nothing=all_or_nothing)


def _make(m, request: dict):
    """What was approved: its draft is issued, all of it or none, or the one change it kept is made."""
    from backend.maintenance.approvals import gate

    return gate.make(m, request)


def _sent(m, request: dict) -> None:
    """The draft waits with its request: nobody edits what others are being asked about. Sent again, it
    starts from the plan as it is now."""
    if request.get("draft_id"):
        if request.get("replaces"):
            m._draft_from_now(request["draft_id"])
        m.mark_draft_sent(request["draft_id"], approval_id=request["id"], note=request["reason"])


def _ended(m, request: dict, reason: str) -> None:
    """Not approved: the draft is open to change again. One made only to hold a change somebody has now
    taken back (not one sent afresh) goes with it."""
    if not request.get("draft_id"):
        return
    now, draft = m._approval(request["id"]), m._get(request["draft_id"], "PlanDraft")
    taken_back = request["context"].get("one_change") and not request.get("again") and now["status"] == "withdrawn"
    if (now["withdrawn"] or {}).get("itself") and len(draft["changes"]) > 1:
        taken_back = False  # one of its changes was settled another way: the others are still somebody's to send
    if draft["status"] == "sent":
        (m.withdraw_draft if taken_back else m.return_draft)(request["draft_id"], reason)


def _fresh(m, request: dict) -> dict:
    """What the change touches now: it, or what it's to, may have changed since it was sent."""
    if not request.get("draft_id"):
        return m._context_again(request)
    draft = m._get(request["draft_id"], "PlanDraft")
    return {**m._draft_now(draft["id"])[0], "author_ids": [*request["authors"], *m._draft_authors(draft)],
            "one_change": bool(request["context"].get("one_change"))}


def _legal_or_safety(facts: dict) -> bool:
    return bool(facts["by_law"] or facts["safety"])


_EVERY = frozenset({AT, BY_LAW, SAFETY})


def _add(id: str, title: str, plural: str, doing: str, facts: frozenset, also: Callable[[dict], tuple] = lambda f: (),
         all_or_nothing: bool = False) -> None:
    add_kind(Kind(id, title, plural, doing, facts, also=also, all_or_nothing=all_or_nothing,
                  approved=_make, asked=_sent, ended=_ended, fresh=_fresh))


_add("plan_change", "Changing a plan", "Plan changes", "change a plan", _EVERY | {COST},
     also=lambda f: ("change_legal_or_safety_task",) if _legal_or_safety(f) else (), all_or_nothing=True)
_add("defer_visit", "Deferring a visit", "Deferring a visit", "defer a visit", _EVERY | {DEFERRED},
     also=lambda f: ("past_limit",) if f["past_limit"] else ())
_add("skip_visit", "Skipping a visit", "Skipping a visit", "skip a visit", _EVERY,
     also=lambda f: ("past_limit",) if f["past_limit"] else ())
_add("past_limit", "Going past a limit", "Going past a limit", "go past a limit", _EVERY | {DEFERRED},
     also=lambda f: ("defer_visit",) if f["deferred_days"] is not None else ())
_add("change_legal_or_safety_task", "Changing or retiring a legal or safety task", "Legal and safety tasks",
     "change a legal or safety task", _EVERY | {COST}, also=lambda f: ("plan_change",), all_or_nothing=True)
_add("raise_job", "Raising a job from a request", "Jobs from requests", "raise a job from a request", frozenset({AT}))
_add("close_job", "Closing a job", "Closing a job", "close a job", _EVERY | {COST, JOB_TYPES})
