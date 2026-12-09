"""Checks on a diagram's wiring before it is built: connections, votes, limits."""

from __future__ import annotations

import re
from typing import Optional

from backend.errors import client_message

from backend.services.rbd_analysis.common import AnalysisError


def _repyability_message(exc: Exception) -> str:
    """RePyability's structural errors, reworded where they'd mean nothing to
    a user."""
    text = client_message(exc)
    if "no paths through" in text.lower():
        return ("there's no path from the input to the output that satisfies every k-of-n (vote) node. "
                "Check each vote node's n against the branches wired into it.")
    if "not correctly structured" in text.lower():
        return "it isn't wired as a single flow from the input node to the output node"
    m = re.search(r"'([^']+)' appears in more than one CCF group", text)
    if m:
        return (f"block {m.group(1)} is in more than one common-cause group, and a block can be in only one: "
                "edit that group, or remove the extra one")
    return text


def _names_list(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def wiring_errors(nodes: list, edges: list, labels: dict) -> list[str]:
    """Every block must sit on a path from the input to the output. The one check of it, for the
    builder's badge and for Calculate alike: each block that doesn't is named, with what's
    missing (no wires at all, nothing feeding it, or leading nowhere). Empty when the diagram has
    no single input and output (:func:`_io_errors` says so)."""
    ids = [n.get("id") for n in nodes if n.get("type") not in ("input", "output", None)]
    if not ids or "input" not in {n.get("id") for n in nodes} or "output" not in {n.get("id") for n in nodes}:
        return []
    out_of: dict = {}
    into: dict = {}
    for src, tgt in edges:
        out_of.setdefault(src, set()).add(tgt)
        into.setdefault(tgt, set()).add(src)

    def reach(start, step):
        seen, todo = {start}, [start]
        while todo:
            for nxt in step.get(todo.pop(), ()):
                if nxt not in seen:
                    seen.add(nxt)
                    todo.append(nxt)
        return seen

    fed, leads = reach("input", out_of), reach("output", into)
    loose = [nid for nid in ids if nid not in fed or nid not in leads]
    if not loose:
        return []
    groups: dict[str, list[str]] = {"no wires": [], "nothing feeds it": [], "leads nowhere": []}
    for nid in loose:
        name = str(labels.get(nid) or nid)
        if nid not in out_of and nid not in into:
            groups["no wires"].append(name)
        elif nid not in fed:
            groups["nothing feeds it"].append(name)
        else:
            groups["leads nowhere"].append(name)
    words = {"no wires": "not wired in at all", "nothing feeds it": "nothing from the input reaches it",
             "leads nowhere": "it doesn't lead on to the output"}
    parts = [f"{_names_list(v)} ({words[k]})" for k, v in groups.items() if v]
    n = len(loose)
    return [f"{n} block{'s are' if n > 1 else ' is'} not wired between the input and the output, so the diagram "
            f"can't be calculated: {'; '.join(parts)}. Wire each one in, or delete it."]


def _io_errors(graph: dict) -> list[str]:
    """A diagram runs from exactly one input node to exactly one output node.
    Without them RePyability guesses the ends from the wiring, and a graph
    with no output node then fails deep in the analysis with a bare
    IndexError instead of a message."""
    nodes = graph.get("nodes") or []
    errors = []
    for kind in ("input", "output"):
        count = sum(1 for n in nodes if n.get("type") == kind)
        if count != 1:
            errors.append(
                f"The diagram needs exactly one {kind} node (it has {count}). Flow runs input -> "
                f"blocks -> output, and every block must sit on a path between them.")
    return errors


def _vote_required(node: dict):
    """A vote node's number of working inputs needed (``n``), from ``data`` or, for graphs not yet
    normalised (imports, the structure-derived RBD), the node itself; 1 when unset."""
    data = node.get("data") or {}
    raw = data.get("n") if data.get("n") is not None else node.get("n")
    return int(raw if raw is not None else 1)


def _own_label(node: dict, labels: dict) -> Optional[str]:
    # The analysis's label map falls back to the id: an id is no name the user gave.
    data = node.get("data") or {}
    nid = node.get("id")
    got = data.get("label") or node.get("label") or (labels.get(nid) if labels.get(nid) != nid else None)
    return str(got) if got else None


def _vote_label(node: dict, labels: dict, feeders: Optional[list] = None, need=None) -> tuple[str, str]:
    """``(label, subject)`` for a vote node or junction in a message. A named one is quoted
    (“Pumps vote”, subject "Vote node “Pumps vote”"); an unnamed one is described by the blocks
    feeding it ("the junction after “Pump A” and “Pump B”"), never by its internal id, which the
    user has never seen. ``feeders``: the nodes wired into it."""
    own = _own_label(node, labels)
    if own:
        return own, f"Vote node “{own}”"
    names = [f"“{x}”" for x in (_own_label(f, labels) for f in feeders or []
                                if f.get("type") not in ("input", "output")) if x]
    if not names:
        return "an unnamed vote node", "An unnamed vote node"
    if len(names) > 3:
        names = names[:2] + [f"{len(names) - 2} more"]
    what = "junction" if need == 1 else "vote node"
    joined = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
    label = f"the {what} after {joined}"
    return label, label[0].upper() + label[1:]


def all_must_work_message(label: str, need: int, subject: Optional[str] = None) -> str:
    """The note for a vote node that needs every one of its inputs (k = n, two or more): valid,
    but it adds no redundancy, so it behaves as series. ``subject`` names the node at the start
    of the sentence (the label quoted by default)."""
    who = subject or f"“{label}”"
    if need == 2:
        return (f"{who} is 2 of 2: both must work, so this pair adds no redundancy. "
                "Did you mean 1 of 2?")
    return (f"{who} is {need} of {need}: all {need} must work, so it adds no redundancy (it acts as "
            f"series). Did you mean fewer, such as 1 of {need}?")


def vote_node_notes(nodes: list, edges: list, labels: Optional[dict] = None) -> list[dict]:
    """Each k-of-n vote node whose number needed doesn't fit its wiring, checked against the
    inputs actually wired into it (never the total typed on the node)::

        {"id", "label", "need", "inputs", "kind", "message"}

    ``kind``: ``too_many`` (needs more working inputs than it has: refused), ``all_must_work``
    (needs every input, two or more: valid, but series, no redundancy), ``pass_through`` (one
    input, one output, needs 1: does nothing) or ``bad_number`` (not a whole number of at least 1:
    refused)."""
    labels = labels or {}
    by_id = {n.get("id"): n for n in nodes}
    into: dict = {}
    out_of: dict = {}
    feeders: dict = {}
    for src, tgt in edges:
        into[tgt] = into.get(tgt, 0) + 1
        out_of[src] = out_of.get(src, 0) + 1
        if src in by_id:
            feeders.setdefault(tgt, []).append(by_id[src])
    notes: list[dict] = []
    for node in nodes:
        if node.get("type") != "knode":
            continue
        nid = node.get("id")
        inputs = into.get(nid, 0)
        try:
            need = _vote_required(node)
        except (TypeError, ValueError):
            label, who = _vote_label(node, labels, feeders.get(nid))
            notes.append({"id": nid, "label": label, "inputs": inputs, "need": None, "kind": "bad_number",
                          "message": f"{who}: the number of working inputs needed must be a whole number."})
            continue
        label, who = _vote_label(node, labels, feeders.get(nid), need)
        base = {"id": nid, "label": label, "inputs": inputs, "need": need}
        if need < 1:
            notes.append({**base, "kind": "bad_number", "message":
                          f"{who} must need at least 1 working input (it's set to {need})."})
        elif need > inputs:
            has = "nothing is wired into it" if inputs == 0 else f"it has {inputs}"
            fix = (f"Wire in {need - inputs} more, or lower the number needed to {inputs}" if inputs
                   else "Wire its inputs into it")
            notes.append({**base, "kind": "too_many", "message":
                          f"{who} needs at least {need} inputs for {need}-of-n; {has}, so the "
                          f"diagram can't be calculated. {fix}."})
        elif need == inputs and need > 1:
            subject = None if _own_label(node, labels) else who
            notes.append({**base, "kind": "all_must_work", "message": all_must_work_message(label, need, subject)})
        elif need == 1 and inputs == 1 and out_of.get(nid, 0) <= 1:
            notes.append({**base, "kind": "pass_through", "message":
                          f"{who} has one input and needs 1, so it does nothing: you can delete it "
                          "and wire straight through."})
    return notes


_VOTE_ERRORS = ("too_many", "bad_number")


def _koon_checks(nodes: list, edges: list, labels: dict) -> tuple[list[str], list[str]]:
    """``(errors, warnings)`` for the k-of-n voting nodes (:func:`vote_node_notes`), checked up
    front against the wiring (RePyability's own messages are replaced: one isn't formatted, and an
    impossible gate otherwise surfaces as "RBD has no paths through!")."""
    notes = vote_node_notes(nodes, edges, labels)
    return ([x["message"] for x in notes if x["kind"] in _VOTE_ERRORS],
            [x["message"] for x in notes if x["kind"] not in _VOTE_ERRORS])


def all_must_work_notes(graph: dict) -> list[str]:
    """The result's assumptions: each vote node that needs all of its two or more inputs."""
    nodes = graph.get("nodes") or []
    edges = [(e.get("source"), e.get("target")) for e in graph.get("edges") or []
             if e.get("source") and e.get("target")]
    return [x["message"] for x in vote_node_notes(nodes, edges) if x["kind"] == "all_must_work"]


def _check_limits(graph: dict) -> None:
    """The diagram's size and unit counts, within :mod:`.rbd_graph`'s limits
    (graphs reach the analysis unsaved, and from before the limits)."""
    from backend.services.rbd_graph import GraphError, check_limits

    try:
        check_limits(graph)
    except GraphError as exc:
        raise AnalysisError(str(exc)[:1].upper() + str(exc)[1:]) from None


def require_blocks(graph: dict, error: Optional[type] = None) -> None:
    """Refuse a diagram with nothing to analyse yet — no blocks, or none on a
    path from Input to Output (#271) — in plain words (raised as ``error``,
    default :class:`AnalysisError`)."""
    from backend.services.rbd_graph import gap_message

    message = gap_message(graph)
    if message:
        raise (error or AnalysisError)(message)
