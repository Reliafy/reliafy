"""Projectors: RCM on the positions (functions, functional failures, failure modes)."""

from __future__ import annotations

from backend.maintenance.store import GraphStore
from backend.maintenance.projectors.notes import _flag, _patch


# ---- RCM on the positions: functions, functional failures, failure modes ----------
# A position performs functions (PERFORMS); a function fails as functional
# failures (FAILS_AS); a functional failure is caused by failure modes
# (CAUSED_BY), the position's own (CAN_FAIL_AS). `order` keeps the order they
# were written in.

def _function_added(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "Function", {
        "text": p["text"], "standard": p.get("standard", ""), "order": p.get("order", 0),
    } | ({"standard_basis": p["standard_basis"], "basis_on": p.get("on")} if p.get("standard_basis") else {}))
    s.put_edge(org, "PERFORMS", p["position_id"], p["id"])


def _function_updated(s: GraphStore, org: str, p: dict) -> None:
    """function.updated: field changes; a change to the working behind the
    standard keeps the day it was made (the event's ``on``, when it has one)."""
    _patch(s, org, p)
    if "standard_basis" in p["changes"]:
        s.patch_node(org, p["id"], {"basis_on": p.get("on")})


def _functional_failure_added(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "FunctionalFailure", {"text": p["text"], "order": p.get("order", 0)})
    s.put_edge(org, "FAILS_AS", p["function_id"], p["id"])
    # The standard it breaches, when the event names one (older events don't).
    if p.get("standard_id"):
        s.put_edge(org, "BREACHES", p["id"], p["standard_id"])


def _functional_failure_updated(s: GraphStore, org: str, p: dict) -> None:
    """functional_failure.updated: its text; standard_id in changes re-points the
    standard it breaches (None: the whole function). Code from before standards
    stored the key on the node, unused."""
    changes = dict(p["changes"])
    if "standard_id" in changes:
        standard = changes.pop("standard_id")
        for old in s.out(org, p["id"], "BREACHES"):
            s.delete_edge(org, "BREACHES", p["id"], old["id"])
        if standard:
            s.put_edge(org, "BREACHES", p["id"], standard)
    if changes:
        s.patch_node(org, p["id"], changes)


def _notes_set(s: GraphStore, org: str, p: dict) -> None:
    """function.notes_set, standard.notes_set, functional_failure.notes_set: the
    row's notes and rationale (its long description), replaced whole ("" clears it)."""
    s.patch_node(org, p["id"], {"notes": p["notes"]})


def _function_working_merged(s: GraphStore, org: str, p: dict) -> None:
    """function.working_merged: the function's notes and rationale replaced
    whole by ``notes`` (the text saved, which took in the working), and the
    separate working behind its standard (``standard_basis``) absorbed into
    them: cleared on the node, never rewritten in the log."""
    s.patch_node(org, p["id"], {"notes": p["notes"], "standard_basis": "", "working_merged": True})


def _failure_mode_decision_notes_merged(s: GraphStore, org: str, p: dict) -> None:
    """failure_mode.decision_notes_merged (Nov 2026): the mode's notes and
    rationale replaced whole by ``notes`` (the text saved, which took in the
    decision's notes), and the decision's separate notes (``decision_notes``)
    absorbed into them: cleared on the node, never rewritten in the log."""
    s.patch_node(org, p["id"], {"notes": p["notes"], "decision_notes": ""})


# A function's performance standards as a list: each one parameter and one
# limit ("pH 7.2-7.8"), optionally structured (parameter, comparator, value,
# unit), with when it applies and where it comes from. The function is HELD_TO
# each; a functional failure may BREACH one (none: the whole function).
_STANDARD_FIELDS = ("parameter", "comparator", "value", "unit", "when", "source")


def _standard_added(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "Standard", {"text": p["text"], "order": p.get("order", 0), "created": p.get("on")}
               | {k: p[k] for k in _STANDARD_FIELDS if k in p})
    s.put_edge(org, "HELD_TO", p["function_id"], p["id"])


def _standard_removed(s: GraphStore, org: str, p: dict) -> None:
    """A standard taken off its function: flagged (history kept), and no
    functional failure breaches it any more."""
    _flag("removed")(s, org, p)
    for ff in s.inn(org, p["id"], "BREACHES"):
        s.delete_edge(org, "BREACHES", ff["id"], p["id"])

def _standard_moved(s: GraphStore, org: str, p: dict) -> None:
    """A performance standard moved to another function (on the same position
    or another), alone. No functional failure breaches it any more (the ones
    that did stay with their function, under no standard), except those the
    event names (functional_failure_ids, failures of the new function), which
    now breach it instead of whatever they breached before."""
    for fn in s.inn(org, p["id"], "HELD_TO"):
        if fn["id"] != p["function_id"]:
            s.delete_edge(org, "HELD_TO", fn["id"], p["id"])
    s.put_edge(org, "HELD_TO", p["function_id"], p["id"])
    s.patch_node(org, p["id"], {"order": p.get("order", 0)})
    for ff in s.inn(org, p["id"], "BREACHES"):
        s.delete_edge(org, "BREACHES", ff["id"], p["id"])
    for ff_id in p.get("functional_failure_ids") or []:
        for old in s.out(org, ff_id, "BREACHES"):
            s.delete_edge(org, "BREACHES", ff_id, old["id"])
        s.put_edge(org, "BREACHES", ff_id, p["id"])


def _failure_mode_assigned(s: GraphStore, org: str, p: dict) -> None:
    """A failure mode put under a functional failure (or under none: null)."""
    for ff in s.inn(org, p["id"], "CAUSED_BY"):
        s.delete_edge(org, "CAUSED_BY", ff["id"], p["id"])
    if p.get("functional_failure_id"):
        s.put_edge(org, "CAUSED_BY", p["functional_failure_id"], p["id"])
        s.patch_node(org, p["id"], {"order": p.get("order", 0)})


def _failure_mode_placed(s: GraphStore, org: str, p: dict) -> None:
    """failure_mode.placed: a failure mode directly under a function, with no
    functional failure between (FAILS_DIRECTLY_AS, the way an FMEA worksheet
    reads: function › failure mode), or under none (function_id null)."""
    for fn in s.inn(org, p["id"], "FAILS_DIRECTLY_AS"):
        s.delete_edge(org, "FAILS_DIRECTLY_AS", fn["id"], p["id"])
    if p.get("function_id"):
        s.put_edge(org, "FAILS_DIRECTLY_AS", p["function_id"], p["id"])
        s.patch_node(org, p["id"], {"order": p.get("order", 0)})


# A functional failure results from other functional failures on the same tree
# (RESULTS_FROM, effect -> cause, the same direction as CAUSED_BY): usually on
# positions inside its own, but also beside it (the pool's chlorine from the
# chlorinator next to it) or on the same position. The edge id comes from its
# ends, so linking twice or replaying gives the same edge.

def _functional_failure_linked(s: GraphStore, org: str, p: dict) -> None:
    s.put_edge(org, "RESULTS_FROM", p["id"], p["cause_id"])


def _functional_failure_unlinked(s: GraphStore, org: str, p: dict) -> None:
    s.delete_edge(org, "RESULTS_FROM", p["id"], p["cause_id"])


def _links_note(n: int) -> str:
    return (f"{n} link{'s' if n != 1 else ''} between functional failures {'were' if n != 1 else 'was'} removed: "
            f"{'their ends are' if n != 1 else 'its two ends are'} no longer on the same tree.")


def _tasks_unlinked_note(pairs: list) -> str:
    """Tasks that stayed behind (they serve other modes too) and no longer reach
    a moved mode: named, so nothing is unlinked silently."""
    names = sorted({t["name"] for t, _ in pairs})
    shown = ", ".join(names[:3]) + (" …" if len(names) > 3 else "")
    return (f"{shown} {'stay' if len(names) != 1 else 'stays'} behind (serving other failure modes) and no "
            f"longer {'prevent' if len(names) != 1 else 'prevents'} the moved "
            f"{'mode' if len(pairs) == 1 else 'modes'}: {'they are' if len(names) != 1 else 'it is'} on a "
            "position outside the new one. Link a task on the new position instead.")
