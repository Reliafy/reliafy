"""What to improve, for blocks that are alike moved together: "all 32 a 10% shorter repair time".

:mod:`rbd_sensitivity` moves one lever at a time. For 32 identical units at one vote that is any one of the 32,
which nobody would do: a faster repair, or a better unit, is bought for them all. Each lever every block of an
alike group has is moved here on all of them at once, and the diagram worked out again with it, so the gain is
the group's own (exact where the diagram's long run is), not one block's gain times 32.

Reported beside the ranking (``together``), never in it: ``levers`` reads as it did.
"""

from __future__ import annotations

import json
from typing import Optional

from backend.services import rbd_repairable_expand
from backend.services import rbd_sensitivity as rs

#: What only says which block a block is, not how it behaves (as ``frontend/src/rbdAlike.js``).
_OWN = ("label", "name", "position_id", "item_id", "serial", "note")


def groups(graph: dict) -> list[list[str]]:
    """The ids of the blocks that are alike, group by group: the same settings, fed by and feeding the same
    blocks, and named in no setting of the diagram's own (a common-cause group, say). The units of one
    n-identical block are alike however it wires them."""
    nodes = [n for n in (graph or {}).get("nodes") or [] if isinstance(n, dict)]
    edges = [e for e in (graph or {}).get("edges") or [] if isinstance(e, dict)]
    # ``tab_settings`` is what was typed on the diagram's other tabs: no part of what it calculates.
    settings = json.dumps({k: v for k, v in (graph or {}).items() if k not in ("nodes", "edges", "tab_settings")},
                          default=str)
    into: dict = {}
    out_of: dict = {}
    for e in edges:
        into.setdefault(e.get("target"), []).append(str(e.get("source")))
        out_of.setdefault(e.get("source"), []).append(str(e.get("target")))
    found: dict = {}
    for n in nodes:
        nid = n.get("id")
        if n.get("type") != "component" or f'"{nid}"' in settings:
            continue
        data = {k: v for k, v in (n.get("data") or {}).items() if k not in _OWN}
        ends = "" if data.get("unit_of") else [sorted(into.get(nid, [])), sorted(out_of.get(nid, []))]
        found.setdefault(json.dumps([data, ends], sort_keys=True, default=str), []).append(nid)
    return [ids for ids in found.values() if len(ids) > 1]


def cache_part(graph: dict, resolve_model=None) -> str:
    """What a stored result's key gains for a diagram with alike blocks: one worked out before they were moved
    together is not this answer. Empty for any other diagram, whose stored results stand."""
    return "|together" if groups(rbd_repairable_expand.expand(graph, resolve_model)) else ""


class TogetherLever(rs._GroupLever):
    """One lever of every block in an alike group, moved to the same value on all of them."""

    def __init__(self, rbd, levers: list, labels: dict, unit: str):
        rs._Lever.__init__(self, rbd, levers[0].raw, labels, unit)
        self.members = [lv.raw for lv in levers]
        self.block_ids = [str(lv.key) for lv in levers]
        self.blocks = [lv.block for lv in levers]
        self.block_id = f"{self.block_ids[0]}+{len(levers) - 1}"
        self.id = f"{self.block_id}|{self.name}"
        n = len(self.blocks)
        names = ", ".join(self.blocks) if n <= 3 else f"{self.blocks[0]} to {self.blocks[-1]}"
        self.block = f"{'both' if n == 2 else f'all {n}'} together ({names})"

    def moves(self, value: float) -> dict:
        return {lv: value for lv in self.members}


def levers(rbd, graph: dict, found: list, labels: dict, unit: str) -> list:
    """The together levers of ``graph`` (as drawn out for the analysis): each lever in ``found`` that every
    block of an alike group has, at one value."""
    single = [lv for lv in found if type(lv) is rs._Lever and not isinstance(lv.key, tuple) and not lv.discrete]
    out = []
    for ids in groups(graph):
        members: dict = {}
        for lv in single:
            if lv.key in ids:
                members.setdefault(lv.name, []).append(lv)
        out += [TogetherLever(rbd, lvs, labels, unit) for lvs in members.values()
                if len(lvs) == len(ids) and len({lv.value for lv in lvs}) == 1]
    return out


def rows(rbd, together: list, singles: list, overrides: dict, window: Optional[float], step: float, rank_by: str,
         quantities, route: str) -> list:
    """A row for each together lever, as the ranking's own rows: the diagram rebuilt with every block of the group
    moved, against the diagram as it is (``route``: exact or numerical). Its slope is the blocks' own slopes
    added up (``singles``, the ranking's rows), which is what moving them together does to a small step."""
    if not together:
        return []
    base = rs._values(rbd, quantities, overrides, window)
    slopes = {r["id"]: r.get("derivative") or {} for r in singles}
    rank_q = "cost_rate" if rank_by == "cost" else "availability"
    out = []
    for lv in together:
        own = [slopes.get(f"{bid}|{lv.name}", {}) for bid in lv.block_ids]
        derivative = {q: None if any(d.get(q) is None for d in own) else sum(d[q] for d in own) for q in quantities}
        slope = derivative.get(rank_q)
        per_shown = lv.raw_per_shown()
        if not slope or not per_shown:
            continue
        up = (slope * per_shown > 0) == (rank_q == "availability")
        target = lv.stepped(step, up)
        changed = None if target is None else rs._rebuilt(rbd, lv, target)
        if changed is None:
            continue
        try:
            moved = rs._values(changed, quantities, overrides, window)
        except (ValueError, NotImplementedError):
            continue
        effect = {}
        if "availability" in quantities:
            effect["availability"] = base["unavailability"] - moved["unavailability"]
        if "cost_rate" in quantities:
            effect["cost_rate"] = moved["cost_rate"] - base["cost_rate"]
        effect = rs._bounded(effect, base)
        if effect.get(rank_q):
            out.append({**rs._row(lv, derivative, quantities),
                        **rs._with_step(lv, step, up, effect, route, quantities, target)})
    return out


def simulated_rows(graph: dict, rbd, together: list, singles: int, overrides: dict, window: Optional[float],
                   step: float, rank_by: str, quantities, n: int, seed: Optional[int], seconds: float) -> list:
    """The together levers' rows where only the simulation can say: as many runs of each as the ``singles`` had
    (``n``), after them, so the ranking is the one it was. None where they'd take the whole past the time a
    calculation has (``seconds``: what the ranking took)."""
    if not together or seconds * (1 + len(together) / max(singles, 1)) > rs.SIM_HARD_LIMIT_S:
        return []
    return rs._simulated(graph, rbd, together, overrides, window, step, rank_by, quantities, n, seed)["rows"]


def finish(found: list, rows_: list, rank_by: str, costs: dict, order: str) -> dict:
    """The ``together`` key of a result (none without alike blocks): the rows in order, each with the blocks it
    moves. Not numbered, as they aren't in the ranking."""
    of = {lv.id: lv for lv in found}
    ranked = rs._rank([r for r in rows_ if r.get("effect")], rank_by, costs, order)
    for row in ranked:
        row.pop("rank", None)
        row["block_ids"], row["blocks"] = of[row["id"]].block_ids, of[row["id"]].blocks
    return {"together": ranked} if ranked else {}
