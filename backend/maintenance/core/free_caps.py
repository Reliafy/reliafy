"""The Free plan's storage caps on the asset tree and its failure reports
(Derryn, 12 Dec 2026: the tree and failure reports open to every account).

A Free account in its own workspace may keep ``FREE_MAX_TREE_LINES`` lines in
its tree (positions, items and locations together, counted as they are now:
one deleted or retired frees its line) and ``FREE_MAX_FAILURE_REPORTS``
failure reports. Pro, operators and team workspaces (editing there needs Pro)
have no cap. The routes set ``Maintenance.free_caps`` (runtime.py); everything
else (the daily run, scripts, operators) leaves it None.
"""

from __future__ import annotations

from backend.maintenance.core.errors import LimitReached

# The labels whose nodes are lines of the tree.
TREE_LABELS = ("Position", "Item", "Location")
# What each capped label counts toward: the caps' keys (billing.CAPPED_KINDS).
KIND_OF = {**{label: "tree_lines" for label in TREE_LABELS}, "FailureReport": "failure_reports"}
_NOUNS = {"tree_lines": ("line in the asset tree", "lines in the asset tree"),
          "failure_reports": ("failure report", "failure reports")}


class FreeCapReached(LimitReached):
    """A Free account's tree or failure reports are full (HTTP 402, as every
    other Free storage limit): Pro lifts it."""

    status = 402
    code = "cap"


def _live(node: dict) -> bool:
    return not (node.get("retired") or node.get("removed"))


def in_use(store, org: str, kind: str) -> int:
    """How many lines (or failure reports) the workspace keeps now."""
    labels = [label for label, k in KIND_OF.items() if k == kind]
    return sum(1 for label in labels for n in store.nodes(org, label) if _live(n))


def cap_of(m, kind: str) -> int | None:
    """The cap this caller has on ``kind``, or None: no cap."""
    return (getattr(m, "free_caps", None) or {}).get(kind)


def room(m, kind: str, adding: int) -> dict | None:
    """How a change that adds many at once (an import) sits against the cap: {now, adding,
    max, room, fits}, or None without one. Asked before anything is written, so a change that
    doesn't fit writes nothing."""
    cap = cap_of(m, kind)
    if cap is None:
        return None
    now = in_use(m.s, m.org, kind)
    left = max(0, cap - now)
    return {"now": now, "adding": adding, "max": cap, "room": left, "fits": adding <= left}


def check(m, label: str, adding: int = 1) -> None:
    """Refuse a change that would take a Free workspace past its cap for
    ``label``'s kind; nothing for anyone without caps."""
    kind = KIND_OF.get(label)
    cap = cap_of(m, kind) if kind else None
    if cap is None or adding <= 0:
        return
    used = in_use(m.s, m.org, kind)
    if used + adding <= cap:
        return
    from backend.services.billing import delete_to_add  # as the other limits say it
    one, many = _NOUNS[kind]
    raise FreeCapReached(f"You've reached the free-plan limit of {cap} {one if cap == 1 else many}. "
                         f"Pro has unlimited {many}, or {delete_to_add(used, cap)}.")
