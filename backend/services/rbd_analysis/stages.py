"""The parts a diagram has in series, each with its reliability: a block every path goes through, or
the blocks side by side between two such places. The system's reliability is their product, so an
answer can be checked by hand (0.905 × 0.845 × 0.913) and the weakest part seen.

A part's reliability is the system's with every block outside it working, by the same calculation.
The product is checked against the system's own answer before the parts are given: where a repeated
block or a common-cause group ties two parts together it doesn't hold, and none are given.
"""

from __future__ import annotations

import re
from typing import Optional

import networkx as nx
import numpy as np

from backend.optional import left_out

from backend.services.rbd_analysis.time_grid import _conditional_sf

#: Parts worked out at most: past this the importance table reads better than a list of factors.
MAX_STAGES = 40

_STAMPED = re.compile(r"^k\d+$")  # the name the server gives a vote node that has none


def _gates_on_every_path(graph: nx.DiGraph, start, end) -> list:
    """The nodes every path from ``start`` to ``end`` goes through, in order, both ends included."""
    above = nx.immediate_dominators(graph, start)
    chain = [end]
    while chain[-1] != start:
        up = above.get(chain[-1], start)
        if up is None or up == chain[-1]:
            break
        chain.append(up)
    return chain[::-1]


def split(graph: nx.DiGraph, start, end, votes: dict) -> list[dict]:
    """The parts in series from ``start`` to ``end``: ``{"blocks": [ids], "vote": id or None,
    "need": n or None}``. ``votes``: each vote or junction node's number needed. ``need`` only
    where the part is that many of its blocks side by side."""
    on_path = (nx.descendants(graph, start) | {start}) & (nx.ancestors(graph, end) | {end})
    graph = graph.subgraph(on_path)
    if start not in graph or end not in graph:
        return []
    out = []
    gates = _gates_on_every_path(graph, start, end)
    for a, b in zip(gates, gates[1:]):
        between = (nx.descendants(graph, a) & nx.ancestors(graph, b)) - {a, b}
        blocks = [n for n in graph if n in between and n not in votes]
        if blocks:
            side_by_side = (len(blocks) == len(between) and not graph.has_edge(a, b)
                            and all(set(graph.pred[n]) == {a} and set(graph.succ[n]) == {b} for n in blocks))
            vote = b if b in votes else None
            out.append({"blocks": blocks, "vote": vote,
                        "need": (votes[vote] if vote else 1) if side_by_side else None})
        if b != end and b not in votes:
            out.append({"blocks": [b], "vote": None, "need": None})
    return out


def _copies(node: dict) -> dict:
    """``{"need", "of"}`` for a block that is several units in itself, else ``{}``."""
    data = node.get("data") or {}
    try:
        if node.get("type") == "parallel" and int(data.get("n") or 1) > 1:
            return {"need": 1, "of": int(data["n"])}
        if node.get("type") == "loadshare" and int(data.get("units") or 0) > 1:
            return {"need": int(data.get("k") or 1), "of": int(data["units"])}
    except (TypeError, ValueError):
        pass
    return {}


def _one_unit(rbd, own: list, grid, s: float, set_by_hand: set) -> Optional[list]:
    """One unit's own reliability where a part is several alike side by side (a block of n, or n blocks with the
    same life), so what the redundancy adds can be read; None where they differ, or share a load."""
    if set_by_hand & set(own):
        return None
    models: list = [rbd.reliabilities.get(b) for b in own]
    if len(models) == 1:
        units: list = (getattr(models[0], "models", None) or []) if getattr(models[0], "kind", "") == "parallel" else []
        if len({id(m) for m in units}) != 1:
            return None
        models = units[:1]
    try:
        curves = [np.clip(np.nan_to_num(_conditional_sf(m, grid, s)), 0.0, 1.0) for m in models]
    except Exception:  # noqa: BLE001 - one figure beside the part's, which stands without it
        left_out("rbd_analysis.stages._one_unit")
        return None
    if not all(np.allclose(c, curves[0], rtol=0, atol=1e-9) for c in curves):
        return None
    return [round(float(v), 12) for v in curves[0]]


def series_parts(rbd, graph: dict, node_types: dict, grid, s: float, working: set, broken: set,
                 system_sf) -> Optional[list[dict]]:
    """The parts in series and each one's reliability over ``grid``: ``[{"blocks", "name", "need",
    "of", "sf", "unit_sf"}]`` (``unit_sf``: one unit's own, where a part is several alike), or None for a diagram
    that is one part, has too many, or whose parts don't multiply to its answer."""
    try:
        nodes = {n.get("id"): n for n in graph.get("nodes") or [] if isinstance(n, dict)}
        votes = {}
        for nid, kind in node_types.items():
            if kind == "knode":
                votes[nid] = int((nodes[nid].get("data") or {}).get("n") or 1)
        parts = split(nx.DiGraph(rbd.G), rbd.input_node, rbd.output_node, votes)
        if not 2 <= len(parts) <= MAX_STAGES or any(b not in nodes for p in parts for b in p["blocks"]):
            return None
        everything = {n for n in rbd.nodes if n not in votes}
        out, product = [], np.ones(len(grid))
        for p in parts:
            own = set(p["blocks"])
            sf = _conditional_sf(rbd, grid, s, working_nodes=(everything - own) | (working & own),
                                 broken_nodes=broken & own)
            product = product * sf
            name = str((nodes[p["vote"]].get("data") or {}).get("label") or "").strip() if p["vote"] else ""
            count = _copies(nodes[p["blocks"][0]]) if len(own) == 1 else \
                {"need": p["need"], "of": len(own)} if p["need"] else {}
            alone = _one_unit(rbd, p["blocks"], grid, s, working | broken) if count.get("of", 1) > 1 else None
            out.append({"blocks": p["blocks"], "name": "" if name == p["vote"] or _STAMPED.match(name) else name,
                        **count, **({"unit_sf": alone} if alone else {}),
                        "sf": [round(float(v), 12) for v in np.clip(sf, 0.0, 1.0)]})
        return out if np.allclose(product, np.nan_to_num(system_sf), rtol=0, atol=1e-9) else None
    except Exception:  # noqa: BLE001 - a breakdown beside the answer, never a reason for it to fail
        left_out("rbd_analysis.stages.series_parts")
        return None
