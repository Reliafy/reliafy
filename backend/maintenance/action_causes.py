"""Why something failed, said when the job that fixed it is closed.

A repair, a replacement of something that failed, and an inspection that found something failed or degraded may
each say why (``cause``), from the same list of root causes a failure report's investigation uses. Always
optional: a job closes without one as it did before.

New event (older logs replay unchanged), written right after the ``action.recorded`` it's about:

* ``action.cause_set {id, cause}``: ``cause`` on the ``Action``.
"""
from __future__ import annotations

from backend.maintenance.core.dates_costs import _end_reason
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.terms import ROOT_CAUSE_CATEGORIES
from backend.maintenance.store import GraphStore


def _cause_set(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"cause": p["cause"]})


PROJECTORS = {"action.cause_set": _cause_set}


def cause_of(action: dict) -> str | None:
    """The cause an action gives, checked: one of the list, on an action about something that failed."""
    cause = action.get("cause") or None
    if cause is None:
        return None
    if cause not in ROOT_CAUSE_CATEGORIES:
        raise Invalid(f"A cause is one of {', '.join(ROOT_CAUSE_CATEGORIES)}.")
    kind = action.get("kind")
    named = action.get("failure_mode_id") or action.get("failure_mode_text")
    if kind == "repair" or (kind == "replace" and _end_reason(action.get("reason"), named) == "failure") or (
            kind == "inspect" and action.get("finding") in ("found_failed", "degraded")):
        return cause
    raise Invalid("A cause says why something failed: it goes with a repair, a replacement of something that failed, "
                  "or an inspection that found it failed or degraded.")
