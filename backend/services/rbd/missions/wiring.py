"""Notes on how a mission's diagram is wired: everything in series, a tree's wiring, and the
standby blocks each phase starts.
"""

from __future__ import annotations

from typing import Optional
from backend.services.rbd.missions.shape import mission_of


def all_in_series(graph: dict) -> bool:
    """Two or more blocks, each the only one after the one before: one chain from In to Out."""
    nodes = [n for n in (graph or {}).get("nodes") or [] if isinstance(n, dict)]
    io = {n.get("id") for n in nodes if n.get("type") in ("input", "output")}
    blocks = [n for n in nodes if n.get("id") not in io]
    if len(blocks) < 2 or any(n.get("type") == "knode" for n in blocks):
        return False
    outs: dict = {}
    ins: dict = {}
    for e in (graph or {}).get("edges") or []:
        outs[e.get("source")] = outs.get(e.get("source"), 0) + 1
        ins[e.get("target")] = ins.get(e.get("target"), 0) + 1
    return all(outs.get(n.get("id"), 0) <= 1 and ins.get(n.get("id"), 0) <= 1 for n in nodes)


def said_all_needed(graph: dict) -> bool:
    """Whether the tree answered the redundancy question with an all-needed set (k = n, "No, both
    needed"; rbd_derive marks its blocks ``data.all_needed``): in series is then what the tree says, not
    a guess (FLT-J01)."""
    return any(isinstance(n, dict) and (n.get("data") or {}).get("all_needed")
               for n in (graph or {}).get("nodes") or [])


def series_warning(graph: dict) -> Optional[str]:
    """What a mission's RBD built from the tree with every block in series has to say until it's
    rewired: the tree doesn't say which positions are redundant, so the figure may be too low."""
    owner = mission_of(graph)
    if not owner or not owner.get("built_in_series") or not all_in_series(graph) or said_all_needed(graph):
        return None
    return ("Its blocks were placed in series when the mission was added: the tree doesn't say which positions "
            "are redundant (duty and standby sets, parallel trains). This figure counts every block as needed. "
            "If any are redundant, wire them so in the mission's RBD (open it) and calculate again.")


def tree_wiring_note(graph: dict) -> Optional[str]:
    """What a mission first built in series says once it has been wired as its tree's redundancy
    sets say (position_models.follow_tree_redundancy), or None."""
    sets = (mission_of(graph) or {}).get("wired_from_tree")
    if not sets:
        return None
    return ("Wired as the tree says: " + "; ".join(sets) + ". Its blocks were in series when the mission was "
            "added, before the tree said which positions are redundant.")


def standby_starts(graph: dict, phases: list) -> list[dict]:
    """Each standby block's chance of starting when called on, phase by phase, as the mission
    used it: [{phase, block, label, start_probability, set}] (``set`` False: none given, so a
    perfect start, 100%, was counted)."""
    labels = {n.get("id"): (n.get("data") or {}).get("label") or n.get("id") for n in (graph or {}).get("nodes") or []}
    out = []
    for p in phases or []:
        starts = p.get("start_probability") or {}
        for b in p.get("standby") or []:
            given = b in starts
            out.append({"phase": p.get("name") or "", "block": b, "label": labels.get(b, b),
                        "start_probability": float(starts[b]) if given else 1.0, "set": given})
    return out


def standby_note(starts: list[dict]) -> Optional[str]:
    """The start chances a mission counted, in words: "Standby start chance used: Pump B 98% in
    Winter." A block with none set says so (a perfect start), so a 100% is never silent."""
    if not starts:
        return None

    def pct(x: float) -> str:
        v = round(x * 100, 2)
        return f"{v:g}%"

    bits = [f"{s['label']} {pct(s['start_probability'])} in {s['phase']}"
            + ("" if s["set"] else " (none set: a perfect start)") for s in starts]
    return "Standby start chance used: " + "; ".join(bits) + "."
