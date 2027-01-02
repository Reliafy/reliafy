"""A mission as the app shows it: in full for its pane and the tools, what the Explorer's tree
shows under each phase, and the missions on positions.
"""

from __future__ import annotations

import logging

import json
from typing import Callable, Optional

from backend.optional import noted
from backend.services import covariate_binding as cb
from backend.services import rbd_phases
from backend.services.rbd.missions.shape import mission_of
from backend.services.rbd.missions.wiring import series_warning
from backend.services.rbd.missions.store import missions_of
from backend.services.rbd.missions.results import summary
from backend.services.rbd.missions.covariates import _inputs_cache, gather, phase_rows
from backend.services.rbd.missions.analysis import counted_measures, one_shot_blocks


# ---- a mission in full, for its pane and the tools --------------------------------------------

def detail(db, owner_id, graph: dict, mission: dict, inputs_for: Optional[Callable] = None) -> dict:
    """A mission with what its phases can set: {mission, unit, blocks (those a phase can do
    without; ``placeholder`` true for one with no model, a placeholder standing in), votes (vote nodes, the inputs feeding each and the count drawn), covariates (the rows
    of :func:`gather`), problems, phases: [{name, covariates: phase_rows, needs (block labels)}]}."""
    inputs_for = _inputs_cache(inputs_for or (lambda b: cb.inputs_of(b, db, owner_id)))
    got = gather(graph, inputs_for)
    nodes = (graph or {}).get("nodes") or []
    feeding: dict = {}
    for e in (graph or {}).get("edges") or []:
        feeding[e.get("target")] = feeding.get(e.get("target"), 0) + 1
    from backend.services import rbd_placeholders
    from backend.services import rbds as rbds_service

    # A sub-system whose blocks are all placeholders is a placeholder too (W2).
    held = rbd_placeholders.tally(graph or {}, rbds_service.resolvers(db, owner_id)[0])
    guessed = set(rbd_phases.placeholder_ids(graph or {})) | set(rbd_placeholders.all_placeholder_ids(held))
    blocks = [{"id": n.get("id"), "label": (n.get("data") or {}).get("label") or n.get("id"),
               "placeholder": n.get("id") in guessed}
              for n in nodes if n.get("type") not in ("input", "output", "knode")
              and not (n.get("data") or {}).get("repeat_of")]
    votes = [{"id": n.get("id"), "label": (n.get("data") or {}).get("label") or "Vote node",
              "n": max(int((n.get("data") or {}).get("n") or 1), 1), "inputs": feeding.get(n.get("id"), 0)}
             for n in nodes if n.get("type") == "knode"]
    phases = []
    for p in mission.get("phases") or []:
        rows = phase_rows(got["rows"], p)
        phases.append({"name": p["name"], "covariates": rows,
                       "needs": sorted({b for r in rows for b in r["missing"]})})
    return {"mission": mission, "unit": (graph or {}).get("unit") or "", "blocks": blocks, "votes": votes,
            "measures": counted_measures(graph or {}, mission), "one_shots": one_shot_blocks(graph or {}),
            "covariates": got["rows"], "problems": got["problems"], "phases": phases,
            "series_warning": series_warning(graph or {})}


# ---- what the Explorer's tree shows under each phase -------------------------------------------

#: A block's state in a phase, as its phase stores it (working is the default: no rule).
RULE_STATES = ("standby", "guaranteed", "not_needed")


def phase_rules(phase: dict, labels: dict) -> list[dict]:
    """A phase's node status rules: one per block not left Working, in the diagram's block order
    ({block, label, state, dormancy and start_probability (standby only)}); blocks no longer in the
    diagram are left out."""
    out = []
    dormancy = phase.get("dormancy") or {}
    starts = phase.get("start_probability") or {}
    states = {}
    for state in RULE_STATES:
        for b in phase.get(state) or []:
            states.setdefault(b, state)
    for b, label in labels.items():
        if b in states:
            row = {"block": b, "label": label, "state": states[b]}
            if states[b] == "standby":
                row["dormancy"] = float(dormancy.get(b) or 0.0)
                row["start_probability"] = float(starts.get(b, 1.0))
            out.append(row)
    return out


def tree_info(graph: dict, mission: dict, rows: list[dict]) -> dict:
    """What the tree hangs under a mission's phases: {blocks: [{id, label}] (those a rule can
    set), covariates: [{name, role, unit, kind, choices, feeds: [labels]}] (every covariate a life
    model of the diagram leaves open, the same list the builder sets), phase_settings: per phase
    {covariates: [{name, value (the phase's own, or None), used (what its blocks take when they
    agree), source, missing (labels of blocks with no value at all)}], rules: phase_rules,
    votes}}. Automatic: built from the diagram's models every time, never stored."""
    nodes = (graph or {}).get("nodes") or []
    labels = {n.get("id"): (n.get("data") or {}).get("label") or n.get("id") for n in nodes
              if n.get("type") not in ("input", "output", "knode") and not (n.get("data") or {}).get("repeat_of")}
    covs = [{"name": r["name"], "role": r["role"], "unit": r["unit"], "kind": r["kind"], "choices": r.get("choices"),
             "feeds": [b["label"] for b in r["blocks"]]} for r in rows]
    settings = []
    for p in mission.get("phases") or []:
        got = []
        for r in phase_rows(rows, p):
            used = {json.dumps(b["used"], default=str) for b in r["blocks"] if b["used"] is not None}
            sources = {b["source"] for b in r["blocks"] if b["source"]}
            one = len(used) == 1
            got.append({"name": r["name"], "value": r["value"],
                        "used": next((b["used"] for b in r["blocks"] if b["used"] is not None), None) if one else None,
                        "source": next(iter(sources)) if len(sources) == 1 else ("mixed" if sources else None),
                        "missing": r["missing"]})
        settings.append({"covariates": got, "rules": phase_rules(p, labels), "votes": p.get("votes") or {}})
    return {"blocks": [{"id": k, "label": v} for k, v in labels.items()], "covariates": covs,
            "phase_settings": settings}


# ---- the missions on positions (the Explorer's Models tab, under the model each is flown on) ---------------------------------

def position_missions(m, db, owners, hidden=frozenset(), position_ids=None) -> list[dict]:
    """For each RBD linked to a position (its own, never a parent's): {position_id, link_id,
    in_use, rbd: {id, name, unit, repairable, network, mission_rbd} (None for one that's gone),
    missions: [summary]}; then each mission's own RBD (``mission_of``) as a row of its position
    with no link (``link_id`` None) and that one mission."""
    from backend.services import rbds as rbds_service

    from backend.maintenance import built_missions

    try:  # a built item's copies of its design's missions, made or brought up to date first (#967)
        built_missions.sync(m, db, owners, hidden, position_ids)
    except Exception:  # noqa: BLE001 - the missions as they are still list
        logging.getLogger(__name__).exception("Couldn't bring built items' design missions up to date")
    inputs_for = _inputs_cache(lambda b: cb.inputs_of(b, db, owners))

    def with_tree(graph, x, results) -> dict:
        out = summary(graph, x, results)
        try:
            out.update(tree_info(graph, x, gather(graph, inputs_for)["rows"]))
        except Exception:  # pragma: no cover - a diagram the tree can't read still lists its missions
            noted("services.rbd.missions.views.with_tree")
            pass
        return out

    def brief(rbd, graph) -> dict:
        owner = mission_of(graph) or {}
        # from_rbd, on_link, built_from: the model a mission's own RBD was started from, so the
        # Explorer shows the mission under that model's row (Models tab).
        return {"id": rbd.id, "name": rbd.name, "unit": graph.get("unit") or "",
                "repairable": bool(graph.get("repairable")), "network": bool(graph.get("network")),
                "mission_rbd": bool(owner), "from_rbd": owner.get("from_rbd"), "on_link": owner.get("on_link"),
                "built_from": owner.get("built_from")}

    out = []
    for link in m.all_position_models(position_ids):
        if link.get("model_type") != "rbd":
            continue
        rbd = rbds_service.get_rbd(db, link.get("model_id"), owners) if link.get("model_id") else None
        row = {"position_id": link["position_id"], "link_id": link["id"], "in_use": bool(link.get("in_use")),
               "rbd": None, "missions": []}
        if rbd is not None and rbd.id not in hidden:
            graph = rbd.graph or {}
            doc = db.rbds.find_one({"_id": rbd.id}, {"mission_results": 1}) or {}
            row["rbd"] = brief(rbd, graph)
            row["missions"] = [with_tree(graph, x, doc.get("mission_results") or {}) for x in missions_of(graph)]
        out.append(row)
    live = {p["id"] for p in m.s.nodes(m.org, "Position") if not p.get("retired")}
    wanted = live & set(position_ids) if position_ids is not None else live
    if not wanted:
        return out
    from backend.services.access import owner_in

    from backend.maintenance import position_models as pm

    query = {"graph.mission_of.position_id": {"$in": sorted(wanted)}, "owner_id": {"$in": owner_in(owners)}}
    fresh: dict = {}  # what a mission built from a position would be built as now, once per position
    for doc in db.rbds.find(query).sort("created_at", 1):
        if doc["_id"] in hidden:
            continue
        rbd = rbds_service.get_rbd(db, doc["_id"], owners)
        if rbd is None:
            continue
        graph = rbd.graph or {}
        missions = [with_tree(graph, x, doc.get("mission_results") or {}) for x in missions_of(graph)]
        owner = mission_of(graph) or {}
        key = (owner.get("position_id"), owner.get("built_from"), owner.get("on_link"))
        if key not in fresh:
            fresh[key] = pm._fresh_mission_graph(m, db, owners, hidden, graph)
        stale = pm.mission_out_of_date(m, db, owners, hidden, graph, fresh[key]) if fresh[key] else None
        if stale:
            for x in missions:
                mark_out_of_date(x, stale)
        out.append({"position_id": owner["position_id"], "link_id": None, "in_use": False,
                    "rbd": brief(rbd, graph), "missions": missions})
    return out


def mark_out_of_date(payload: dict, stale: dict, key: str = "result") -> dict:
    """A mission's summary, result or answers when a position's model in use changed since it was
    built (position_models.mission_out_of_date): ``out_of_date`` said, and no figure called exact
    (its method reads "out_of_date") until it's refreshed."""
    payload["out_of_date"] = stale
    got = payload.get(key)
    if isinstance(got, dict) and got.get("method"):
        got["method"] = "out_of_date"
    if key is None and payload.get("method"):
        payload["method"] = "out_of_date"
    return payload


def own_missions(m, db, owners, position_id: str) -> list[dict]:
    """The missions on one position (every RBD of its own, and each mission's own RBD), as
    summaries: for naming a new one."""
    return [x for row in position_missions(m, db, owners, position_ids=[position_id]) for x in row["missions"]]
