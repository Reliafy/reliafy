"""The maintenance tool's actions on plans and drafts (plans.py, plan_drafts.py): what each takes, and its
text. Kept beside the other areas' tables (mcp_tables.py), which reads them from here."""

from __future__ import annotations

PLANS: dict[str, tuple[str, str, str]] = {
    "create": ("subject_id", "name owner reason review_every review_unit next_review", """A plan record for a
        position (an asset, or a part of one) or a location: who owns it and when it's reviewed. It covers every
        task and package there and below, except parts with a plan of their own; nothing else changes."""),
    "update": ("plan_id", "name owner reason review_every review_unit next_review reviewed", """Change the record.
        reviewed true: reviewed today, so the next is one interval on; review_every 0: no reviews."""),
    "retire": ("plan_id", "reason", "Take the record away; its tasks and packages stay."),
    "mark_version": ("plan_id", "note", "Name the plan as it stands: its next version, with no draft."),
    "open_draft": ("title", "changes plan_id reason", """Start a draft: changes prepared together and written in one
        go. changes: [{do, args, ref?}], the operations apply takes. Nothing changes until it's issued."""),
    "edit_draft": ("draft_id", "title reason changes jobs", """Change an open draft; changes replaces the whole
        list. jobs: {work order id: update | leave}, what it does to jobs already raised."""),
    "preview_draft": ("draft_id", "", """What issuing it would do: each change, the next 12 months before and after
        (due dates, visits, jobs, labour hours, cost), jobs already raised, and what somebody else has changed
        since (conflicts). Previewing takes those in, so it can be issued."""),
    "issue_draft": ("draft_id", "note approval_id", """Write it: every change or none. Refused when something it
        touches has changed since the preview. Show the user the preview, and issue only when they say so."""),
    "withdraw_draft": ("draft_id", "note", "Give it up: kept, and can't be issued."),
}

PLAN_DATA: dict[str, tuple[str, str, str]] = {
    "plan": ("id", "", """id = a position, a location or a plan. The plan there, with or without a record: every
        task and why it exists, its package, dates, and a year's hours, parts and cost; packages with their next
        visits; failure modes with no task; open drafts; versions. No figure entered = null."""),
    "plans": ("", "", "Every plan record, with its owner, version and next review."),
    "compare": ("plan_id version", "with_version wording", """What changed from a version to another (with_version
        left out: the plan as it is). wording true: the changed words of instructions, steps and needs too
        (no_words: versions whose words weren't kept)."""),
    "drafts": ("", "status plan_id", "The drafts, newest first (status: open, sent, issued, withdrawn)."),
    "draft": ("draft_id", "", "One draft: its changes, history, and conflicts with changes made since."),
}

#: Actions a batch (or a draft) can't carry: a draft is itself a batch, and a version marks a moment.
NOT_IN_A_BATCH = frozenset(f"plans.{name}" for name in PLANS)
#: Not in the maintenance tool's listing (its action list is full): guide topic plan names them.
GUIDE_ONLY = frozenset({*(f"plans.{name}" for name in PLANS), *(f"plan_data.{name}" for name in PLAN_DATA)})
