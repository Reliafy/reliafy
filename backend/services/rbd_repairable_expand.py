"""Sub-system and n-identical blocks on repairable diagrams.

A repairable (availability) diagram takes the same "+ Add block" kinds as a non-repairable one:

* **Series / Parallel (n identical):** ``n`` units of one model, each repaired on its own. Worked
  out as the drawn-out diagram: ``n`` component blocks in a row (series) or side by side into a
  1-of-n junction (parallel), each a copy of the block's life, repair, costs and maintenance. The
  answer is the drawn-out diagram's, exactly, because it *is* that diagram.
* **Sub-system:** a saved repairable diagram used as one block. Its blocks are put in its place,
  wired as inside it (:func:`rbd_flatten.expand`), each named "Sub-system › Block", so its blocks
  keep their own repairs, costs and maintenance and the diagram's crews and groups cover them.
  One saved sub-system can be used more than once: each use is its own set of units.
* **Load-sharing:** refused, saying why (:data:`LOADSHARE_REPAIRABLE`).
* **Standby of sub-systems** (duty/standby pump sets from the product structure, each unit a whole
  saved diagram): a repairable diagram's standby group takes identical single units only, so the
  sub-systems are drawn side by side into a k-of-n vote, each running k/n of the time (they take
  turns), then expanded as sub-system blocks (:func:`standby_as_turns`). A non-repairable diagram
  switches them in whole (``rbd_analysis.build.subsystem_unit``).

Why expand rather than hand RePyability a nested ``RepairableRBD``: RePyability 0.20 nests one,
but its cost analyses leave out the costs declared inside it (RePyability#530, on its dev
branch) and its crews' chain doesn't take a nested diagram's events; and 0.20 has no
``identical`` / ``load_sharing`` component keys (RePyability#519, also on dev). Expanding gives the same
model with every figure the diagram already has. When the app adopts the release with those
keys, n-identical and load-sharing can map onto them.

The expansion is done once, where a repairable analysis starts (:func:`expand`), so everything
that reads the graph afterwards (costs, downtime split, maintenance plan) sees the blocks it
analyses. Sub-system graphs are read through the analysis's ``resolve_model`` as
``"rbd:<id>"`` (``models.get_live_model``), or an explicit ``resolve_subsystem``.
"""

from __future__ import annotations

from backend.optional import noted
import copy
from typing import Callable, Optional


#: The block kinds expanded on a repairable diagram.
EXPANDED = ("series", "parallel", "subsystem")

#: What a load-sharing block on a repairable diagram is told.
LOADSHARE_REPAIRABLE = (
    "{where} is a load-sharing block, which a repairable diagram can't take yet: its units would "
    "have to be repaired one by one while the others carry more load, and the calculation package "
    "(RePyability 0.20) only repairs a load-sharing group as one unit, after the whole group has "
    "failed. Use a non-repairable diagram for it, or draw its units as components with the load "
    "each carries.")

#: A sub-system diagram's own settings that a sub-system block doesn't carry into its parent.
_SUB_SETTINGS = (
    ("repair_crews", "repair crews"),
    ("maintenance_groups", "maintenance groups"),
    ("costs", "a downtime cost"),
    ("safety_function", "a safety function"),
)

PREFIX = "rbd:"


def _error(text: str) -> Exception:
    """The analysis's own error (imported late: rbd_analysis imports this module)."""
    from backend.services.rbd_analysis import AnalysisError

    return AnalysisError(text)


def needs_expanding(graph: dict) -> bool:
    """Whether a repairable graph has a block :func:`expand` would draw out."""
    if not (graph or {}).get("repairable"):
        return False
    return any(isinstance(n, dict) and (n.get("type") in EXPANDED + ("loadshare",) or _has_sub_units(n))
               for n in graph.get("nodes") or [])


def _has_sub_units(node: dict) -> bool:
    """Whether ``node`` is a standby block with a unit that is a whole saved diagram."""
    if node.get("type") != "standby":
        return False
    from backend.services import rbd_standby

    data = node.get("data") or {}
    return any((rbd_standby.get_path(data, p) or {}).get("kind") == "subsystem"
               for p in rbd_standby.model_paths(data))


def standby_as_turns(graph: dict) -> dict:
    """``graph`` with each standby block whose units are sub-systems drawn as those units side by
    side into a k-of-n vote, each running k/n of the time (its Runs share); single units keep the
    block's repair. What a repairable diagram works out for it (see the module notes)."""
    nodes = [n for n in graph.get("nodes") or [] if isinstance(n, dict)]
    if not any(_has_sub_units(n) for n in nodes):
        return graph
    from backend.services import rbd_standby

    edges = [e for e in graph.get("edges") or [] if isinstance(e, dict)]
    for node in [n for n in nodes if _has_sub_units(n)]:
        nid, data = node["id"], node.get("data") or {}
        label = _label(node)
        k = rbd_standby.operating(data, label)
        specs = rbd_standby.unit_specs(data, label)
        share = float(f"{k / len(specs):.6g}")
        units = []
        for i, (spec, name) in enumerate(zip(specs, rbd_standby.unit_names(data, label))):
            uid = f"{nid}/{i + 1}"
            if (spec or {}).get("kind") == "subsystem":
                units.append({"id": uid, "type": "subsystem", "data": {
                    "label": (spec.get("rbd") or {}).get("name") or name, "rbd": dict(spec["rbd"]), "duty": share}})
            else:
                units.append({"id": uid, "type": "component", "data": {
                    "label": name, "model": copy.deepcopy(spec), "duty": share,
                    **({"repair": copy.deepcopy(data["repair"])} if data.get("repair") else {}),
                    **({"instant_repair": data["instant_repair"]} if data.get("instant_repair") else {})}})
        vote = {"id": f"{nid}/vote", "type": "knode", "data": {"n": k, "k": len(units), "label": label}}
        ins = [e["source"] for e in edges if e.get("target") == nid]
        outs = [e["target"] for e in edges if e.get("source") == nid]
        edges = [e for e in edges if nid not in (e.get("source"), e.get("target"))]
        edges += [{"source": s, "target": u["id"]} for u in units for s in ins]
        edges += [{"source": u["id"], "target": vote["id"]} for u in units]
        edges += [{"source": vote["id"], "target": t} for t in outs]
        nodes = [x for x in nodes if x.get("id") != nid] + units + [vote]
    return {**graph, "nodes": nodes, "edges": edges}


def _label(node: dict) -> str:
    return (node.get("data") or {}).get("label") or node.get("id") or "a block"


def _count(node: dict, where: str) -> int:
    raw = (node.get("data") or {}).get("n")
    try:
        n = int(raw if raw is not None else 2)
    except (TypeError, ValueError):
        raise _error(f"{where}: the number of identical units must be a whole number.") from None
    if n < 1:
        raise _error(f"{where}: the number of identical units must be 1 or more.")
    return n


def drawn_out(nodes: list, edges: list, node: dict) -> tuple[list, list]:
    """``node`` (series or parallel, ``n`` identical) as ``n`` component blocks, wired as the
    builder's "Split into n blocks" draws them."""
    nid = node["id"]
    label = _label(node)
    n = _count(node, f"“{label}”")
    data = {k: v for k, v in (node.get("data") or {}).items() if k not in ("kind", "n", "label")}
    # ``unit_of`` names the drawn block each unit came from, so a result can give the block's own
    # figure (its share of system downtime) once rather than repeat a unit's per unit.
    unit_of = {"id": nid, "label": label, "n": n}
    units = [{"id": f"{nid}/{i}", "type": "component",
              "data": {**copy.deepcopy(data), "label": f"{label} {i}", "unit_of": dict(unit_of)}}
             for i in range(1, n + 1)]
    ins = [e["source"] for e in edges if e["target"] == nid]
    outs = [e["target"] for e in edges if e["source"] == nid]
    kept = [e for e in edges if nid not in (e["source"], e["target"])]
    added: list = []
    extra: list = []
    if node.get("type") == "parallel" and n > 1:
        jid = f"{nid}/any"
        extra = [{"id": jid, "type": "knode", "data": {"n": 1, "k": n, "label": f"Any of {label}"}}]
        added += [{"source": s, "target": u["id"]} for u in units for s in ins]
        added += [{"source": u["id"], "target": jid} for u in units]
        added += [{"source": jid, "target": t} for t in outs]
    else:
        added += [{"source": s, "target": units[0]["id"]} for s in ins]
        added += [{"source": a["id"], "target": b["id"]} for a, b in zip(units, units[1:])]
        added += [{"source": units[-1]["id"], "target": t} for t in outs]
    out_nodes = [x for x in nodes if x.get("id") != nid] + units + extra
    return out_nodes, kept + added


def subsystem_resolver(resolve_model=None, resolve_subsystem=None) -> Optional[Callable[[str], Optional[dict]]]:
    """A sub-system's graph by id: ``resolve_subsystem`` itself, else through ``resolve_model``
    (``"rbd:<id>"`` answers ``{"graph": ...}``); None when neither can."""
    if resolve_subsystem is not None:
        return resolve_subsystem
    if resolve_model is None:
        return None

    def resolve(sub_id: str) -> Optional[dict]:
        try:
            entry = resolve_model(PREFIX + str(sub_id))
        except Exception:  # noqa: BLE001 - a resolver that doesn't know sub-systems
            noted("services.rbd_repairable_expand.resolve")
            return None
        return entry.get("graph") if isinstance(entry, dict) else None

    return resolve


def _check_sub(sub: dict, label: str) -> None:
    """A sub-system's own diagram, as a repairable block: repairable, and none of the settings that
    belong to a whole diagram."""
    if not sub.get("repairable"):
        raise _error(
            f"“{label}” uses a non-repairable diagram as its sub-system. A repairable diagram needs a "
            "repairable sub-system (each block with a repair time): pick one, switch that diagram to "
            "repairable and give its blocks repair times, or expand it into this diagram (Maintenance "
            "plan › Expand sub-systems) and give the blocks repair times here.")
    given = [words for key, words in _SUB_SETTINGS if sub.get(key)]
    if given:
        joined = given[0] if len(given) == 1 else ", ".join(given[:-1]) + " and " + given[-1]
        raise _error(
            f"“{label}”: its sub-system diagram sets {joined} of its own. As a block, its blocks follow "
            "this diagram's settings: remove them from the sub-system, or expand it into this diagram "
            "(Maintenance plan › Expand sub-systems) and set them here.")


def expand(graph: dict, resolve_model=None, resolve_subsystem=None) -> dict:
    """``graph`` with its n-identical and sub-system blocks drawn out (see the module notes);
    the graph itself when it has none, or isn't repairable. Raises :class:`AnalysisError` for a
    load-sharing block, a sub-system that can't be read, and one that isn't a repairable diagram."""
    if not needs_expanding(graph):
        return graph
    from backend.services import rbd_flatten

    graph = standby_as_turns(graph)
    nodes = [dict(n) for n in graph.get("nodes") or [] if isinstance(n, dict)]
    edges = [{"source": e.get("source"), "target": e.get("target")} for e in graph.get("edges") or []
             if isinstance(e, dict) and e.get("source") and e.get("target")]
    # Sub-systems first: a sub-system's own n-identical blocks are drawn out with them below.
    subs = [n for n in nodes if n.get("type") == "subsystem"]
    out = {**graph, "nodes": nodes, "edges": edges}
    if subs:
        resolve = subsystem_resolver(resolve_model, resolve_subsystem)
        if resolve is None:
            raise _error(f"“{_label(subs[0])}” is a sub-system, which this calculation can't open.")
        try:
            flat, _ = rbd_flatten.expand(out, resolve, qualify=True, check=_check_sub)
        except rbd_flatten.FlattenError as exc:
            raise _error(str(exc)) from None
        ccf = list(out.get("ccf_groups") or [])
        for node in subs:
            ccf += _renamed_ccf(resolve, node)
        out = {**flat, "nodes": list(flat["nodes"]), "edges": list(flat["edges"])}
        if ccf:
            out["ccf_groups"] = ccf
    for node in [n for n in out["nodes"] if n.get("type") == "loadshare"]:
        raise _error(LOADSHARE_REPAIRABLE.format(where=f"“{_label(node)}”"))
    while True:
        block = next((n for n in out["nodes"] if n.get("type") in ("series", "parallel")), None)
        if block is None:
            break
        nodes2, edges2 = drawn_out(out["nodes"], out["edges"], block)
        out = {**out, "nodes": nodes2, "edges": edges2}
    return out


def _renamed_ccf(resolve, node: dict) -> list:
    """The sub-system's own common-cause groups, their members renamed as expanded."""
    sub_id = ((node.get("data") or {}).get("rbd") or {}).get("id") or (node.get("data") or {}).get("subsystem_rbd_id")
    sub = resolve(sub_id) if sub_id else None
    out = []
    for g in (sub or {}).get("ccf_groups") or []:
        if isinstance(g, dict) and len(g.get("members") or []) >= 2:
            out.append({**g, "members": [f"{node['id']}/{m}" for m in g["members"]]})
    return out
