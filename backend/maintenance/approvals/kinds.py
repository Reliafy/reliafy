"""What can need approval: one entry per kind of change, and what runs on the last yes.

A part of Maintenance that makes such a change registers its handler with :func:`on_approved`; one
that brings a new kind of change adds it with :func:`add_kind`. The kinds here are the ones a rule
can name ("What" on the settings screen).
"""

from __future__ import annotations

import dataclasses
from typing import Any, Callable, Iterable

from backend.maintenance.core.errors import Invalid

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


def _issue_draft(m, request: dict):
    """A plan change: its draft is issued (all of it, or none)."""
    if not request.get("draft_id"):
        raise Invalid("This request has no draft to put in place. Make the change again, and send that.")
    issue = getattr(m, "issue_draft", None)
    if issue is None:
        raise Invalid("Plan changes can't be put in place from an approval here yet.")
    return issue(request["draft_id"], approval_id=request["id"])


def _draft_sent(m, request: dict) -> None:
    """The draft waits with its request: nobody edits what others are being asked about."""
    mark = getattr(m, "mark_draft_sent", None)
    if request.get("draft_id") and mark:
        mark(request["draft_id"], approval_id=request["id"], note=request["reason"])


def _draft_back(m, request: dict, reason: str) -> None:
    """Not approved: the draft is open to change again."""
    back = getattr(m, "return_draft", None)
    if request.get("draft_id") and back:
        back(request["draft_id"], reason)


def _draft_context(m, request: dict) -> dict:
    """What the draft touches now: it may have been changed since it came back."""
    read = getattr(m, "draft_context", None)
    if not request.get("draft_id") or read is None:
        return request["context"]
    return {**read(m.draft(request["draft_id"])["changes"]), "author_ids": request["authors"]}


def _legal_or_safety(facts: dict) -> bool:
    return bool(facts["by_law"] or facts["safety"])


_EVERY = frozenset({AT, BY_LAW, SAFETY})

add_kind(Kind("plan_change", "Changing a plan", "Plan changes", "change a plan", _EVERY | {COST},
              also=lambda f: ("change_legal_or_safety_task",) if _legal_or_safety(f) else (),
              approved=_issue_draft, all_or_nothing=True,
              asked=_draft_sent, ended=_draft_back, fresh=_draft_context))
add_kind(Kind("defer_visit", "Deferring a visit", "Deferring a visit", "defer a visit", _EVERY | {DEFERRED},
              also=lambda f: ("past_limit",) if f["past_limit"] else ()))
add_kind(Kind("skip_visit", "Skipping a visit", "Skipping a visit", "skip a visit", _EVERY,
              also=lambda f: ("past_limit",) if f["past_limit"] else ()))
add_kind(Kind("past_limit", "Going past a limit", "Going past a limit", "go past a limit", _EVERY | {DEFERRED},
              also=lambda f: ("defer_visit",) if f["deferred_days"] is not None else ()))
add_kind(Kind("change_legal_or_safety_task", "Changing or retiring a legal or safety task",
              "Legal and safety tasks", "change a legal or safety task", _EVERY | {COST},
              also=lambda f: ("plan_change",), approved=_issue_draft, all_or_nothing=True,
              asked=_draft_sent, ended=_draft_back, fresh=_draft_context))
add_kind(Kind("close_job", "Closing a job", "Closing a job", "close a job", _EVERY | {COST, JOB_TYPES}))
