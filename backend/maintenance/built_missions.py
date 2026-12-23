"""A built item's copies of its product design's missions.

A product's design can carry missions ("Spraying day": the phases, the blocks each phase can do
without, the votes, the setup). An item built from it gets its own copy of each, its blocks the
item's own positions (and its copy of the design's redundancy sets, products.py), so the mission
can be flown on that item's ages ("As today"): each serial its own chance of the next day.

The rule, the same as for redundancy sets:

* a new built item gets a copy of every mission on its design (on the same position);
* a change to the design's mission reaches every copy not edited on the item;
* a copy edited on the item is its own: the design never overwrites it again. One deleted on
  the item stays deleted (the design's mission remembers it was given, ``inherited_by``).

How a copy knows: ``graph.mission_of.from_design`` = {rbd_id, position_id (the design's), design_hash
(the design mission as it was copied), copy_hash (the copy as written)}. Neither hash covers
``mission_of``. The design changed when its fingerprint isn't ``design_hash``; the copy was edited
when its own isn't ``copy_hash``.

A copy differs from its design's mission in one way on purpose: it starts "As today" (each block at
its item's age now), since that is what a built item's mission is for; the design (no items) has
nothing to read. Copies are made at the build and brought up to date wherever the item's missions
are read (:func:`sync`, from rbd_missions.position_missions and the mission read).
"""

from __future__ import annotations

import hashlib
import json
import logging

logger = logging.getLogger(__name__)


#: A copy's own starting-state what-ifs (#906, #909): the item's parts renewed before the mission and its
#: blocks' stress so far. They belong to the item, so they're kept when the design's mission is copied
#: over again, and setting them isn't editing the copy (it still follows the design).
ITEM_SETUP_KEYS = ("renew", "stress_so_far")


def _without_item_setup(graph: dict) -> dict:
    from backend.services import rbd_missions

    setup = graph.get(rbd_missions.SETUP_KEY)
    if not isinstance(setup, dict) or not any(k in setup for k in ITEM_SETUP_KEYS):
        return graph
    return {**graph, rbd_missions.SETUP_KEY: {k: v for k, v in setup.items() if k not in ITEM_SETUP_KEYS}}


def fingerprint(graph: dict | None) -> str:
    """A diagram's content, ``mission_of`` and a copy's own what-ifs left out, as a short hash."""
    body = {k: v for k, v in _without_item_setup(graph or {}).items() if k != "mission_of"}
    return hashlib.sha1(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()[:20]


def _unit_maps(m, built_pid: str) -> tuple[dict[str, str], dict[str, str]]:
    """({design position id: built}, {design group id: the item's copy}) across the built unit."""
    top = m._top_of(built_pid)
    positions = m._unit_map(top["id"])
    inside = set(positions.values())
    groups = {}
    for g in m.s.nodes(m.org, "RedundancyGroup"):
        if g.get("design_group_id") and not g.get("retired") \
                and any(x["id"] in inside for x in m._members(g["id"])):
            groups[g["design_group_id"]] = g["id"]
    return positions, groups


def _remap(graph: dict, positions: dict[str, str], groups: dict[str, str]) -> dict:
    """The design's diagram with every design position and set it names put as the item's: whole
    ids (a sub-assembly's ``inline:<id>``) and the block ids made from them (``p`` / ``g`` and the
    first ten characters, rbd_derive), wherever they appear (blocks, edges, phases' not-needed lists,
    votes, block values)."""
    text = json.dumps(graph)
    pairs = list(positions.items()) + list(groups.items())
    for src, dst in pairs:
        text = text.replace(src, dst)
    # "p" and "g" aren't hex digits, so "p" + ten of an id is only ever a block id (or part of an
    # edge's id, "e-g…-p…-0").
    for src, dst in positions.items():
        text = text.replace(f"p{src[:10]}", f"p{dst[:10]}")
    for src, dst in groups.items():
        text = text.replace(f"g{src[:10]}", f"g{dst[:10]}")
    return json.loads(text)


def _copy_graph(m, design_doc: dict, built_pid: str, positions: dict, groups: dict) -> dict:
    from backend.services import rbd_missions

    design_graph = design_doc.get("graph") or {}
    owner = rbd_missions.mission_of(design_graph) or {}
    graph = _remap({k: v for k, v in design_graph.items() if k != "mission_of"}, positions, groups)
    # Flown on the item's ages: "As today" (the design has none to read).
    try:
        graph[rbd_missions.SETUP_KEY] = rbd_missions.parse_setup({**(graph.get(rbd_missions.SETUP_KEY) or {}),
                                                                  "from": "today"})
    except rbd_missions.MissionError:
        pass
    if rbd_missions.simple_block(graph) is not None and not graph.get(rbd_missions.START_KEY):
        graph[rbd_missions.START_KEY] = {"now": True}
    mine = {k: owner[k] for k in ("built_from", "built_in_series") if owner.get(k)}
    on = owner.get("on_link") and m.s.node(m.org, owner["on_link"])
    if on:
        # Flown on one of the design position's model rows: the item's row with that model.
        twin = next((x for x in m.position_models(built_pid) if x.get("model_id") == on.get("model_id")
                     and x.get("model_type") == on.get("model_type")), None)
        if twin:
            mine["on_link"] = twin["id"]
    mine |= {"position_id": built_pid,
             "from_design": {"rbd_id": design_doc["_id"], "position_id": owner.get("position_id") or "",
                             "design_hash": fingerprint(design_graph)}}
    return {**graph, "mission_of": mine}


def _write(m, db, owners, hidden, design_doc: dict, built: dict, copy_id: str | None = None) -> str | None:
    """Write the item's copy of a design mission (new, or over ``copy_id``); its id, or None where
    it can't be made (said in the log, never half-made)."""
    graph = _made(m, db, owners, hidden, design_doc, built, copy_id)
    return graph and _save(db, design_doc, built, graph, copy_id)


def _made(m, db, owners, hidden, design_doc: dict, built: dict, copy_id: str | None = None) -> dict | None:
    """The diagram of the item's copy of a design mission, ready to save; None where it can't be made."""
    from backend.maintenance.position_models import fetcher
    from backend.services.rbd_graph import GraphError, normalize_graph

    from backend.services import rbd_missions

    positions, groups = _unit_maps(m, built["id"])
    graph = _copy_graph(m, design_doc, built["id"], positions, groups)
    if copy_id:
        # The item's own what-ifs on the copy it had (its renewals, its stress so far) stay with it.
        old = ((db.rbds.find_one({"_id": copy_id}, {"graph": 1}) or {}).get("graph") or {}).get(rbd_missions.SETUP_KEY)
        mine = {k: old[k] for k in ITEM_SETUP_KEYS if isinstance(old, dict) and old.get(k)}
        if mine:
            graph[rbd_missions.SETUP_KEY] = {**(graph.get(rbd_missions.SETUP_KEY) or {}), **mine}
    fetch = fetcher(db, owners, hidden)
    try:
        return normalize_graph(graph, resolve_saved_model=lambda mid: fetch("model", mid))
    except (GraphError, ValueError, KeyError) as exc:
        logger.warning("Couldn't copy design mission %s to %s: %s", design_doc.get("_id"), built["id"], exc)
        return None


def _save(db, design_doc: dict, built: dict, graph: dict, copy_id: str | None) -> str | None:
    from backend.services import rbds as rbds_service
    from backend.services.rbd_graph import GraphError

    try:
        name = f"{built['name']} — {graph.get('mission_name') or 'Mission'}"[:200]
        rbd = rbds_service.save_rbd(db, name, graph, design_doc.get("owner_id"), rbd_id=copy_id)
    except (GraphError, ValueError, KeyError) as exc:
        logger.warning("Couldn't copy design mission %s to %s: %s", design_doc.get("_id"), built["id"], exc)
        return None
    raw = db.rbds.find_one({"_id": rbd.id}, {"graph": 1}) or {}
    db.rbds.update_one({"_id": rbd.id}, {"$set": {"graph.mission_of.from_design.copy_hash":
                                                  fingerprint(raw.get("graph"))},
                                         "$unset": {"mission_results": ""}})
    return rbd.id


def edited(graph: dict) -> bool:
    """Has this copy of a design mission been edited on the item?"""
    from backend.services import rbd_missions

    fd = (rbd_missions.mission_of(graph) or {}).get("from_design") or {}
    return bool(fd) and fingerprint(graph) != fd.get("copy_hash")


def sync(m, db, owners, hidden=frozenset(), position_ids=None) -> dict:
    """Bring the built positions' copies of their designs' missions up to date (``position_ids``:
    only these; else every built position): make the missing ones, rewrite those whose design
    mission changed and which weren't edited on the item, and delete unedited copies whose design
    mission was deleted. {made, updated, removed}."""
    from backend.services import rbds as rbds_service
    from backend.services.access import owner_in

    out = {"made": 0, "updated": 0, "removed": 0}
    if m is None or db is None:
        return out
    wanted = set(position_ids) if position_ids is not None else None
    built = [p for p in m.s.nodes(m.org, "Position") if p.get("design_position_id") and not p.get("retired")
             and (wanted is None or p["id"] in wanted)]
    if not built:
        return out
    who = {"owner_id": {"$in": owner_in(owners)}}
    designs: dict[str, list[dict]] = {}
    for d in db.rbds.find({"graph.mission_of.position_id": {"$in": sorted({p["design_position_id"] for p in built})},
                           **who}).sort("created_at", 1):
        if d["_id"] in hidden or ((d.get("graph") or {}).get("mission_of") or {}).get("from_design"):
            continue
        designs.setdefault(d["graph"]["mission_of"]["position_id"], []).append(d)
    copies = {}
    for c in db.rbds.find({"graph.mission_of.position_id": {"$in": [p["id"] for p in built]},
                           "graph.mission_of.from_design.rbd_id": {"$exists": True}, **who}):
        fd = c["graph"]["mission_of"]["from_design"]
        copies[(c["graph"]["mission_of"]["position_id"], fd["rbd_id"])] = c
    live_designs = {d["_id"] for ds in designs.values() for d in ds}
    for p in built:
        for d in designs.get(p["design_position_id"], []):
            c = copies.get((p["id"], d["_id"]))
            if c is None:
                if p["id"] in (d.get("inherited_by") or []):
                    continue  # given once and deleted on the item: stays deleted
                if _write(m, db, owners, hidden, d, p):
                    db.rbds.update_one({"_id": d["_id"]}, {"$addToSet": {"inherited_by": p["id"]}})
                    out["made"] += 1
                continue
            fd = c["graph"]["mission_of"]["from_design"]
            if fd.get("design_hash") == fingerprint(d.get("graph")) or edited(c["graph"]):
                continue
            if _write(m, db, owners, hidden, d, p, copy_id=c["_id"]):
                out["updated"] += 1
    for (pid, rid), c in copies.items():
        if rid in live_designs or edited(c["graph"]) or db.rbds.find_one({"_id": rid}, {"_id": 1}):
            continue
        try:  # its design mission was deleted, and it was never edited here: it goes too
            rbds_service.delete_rbd(db, c["_id"], c.get("owner_id"))
            out["removed"] += 1
        except rbds_service.RbdNotFound:
            pass
    return out


def delete_copies(db, design_rbd_id: str, owner_id: str) -> dict:
    """A design's mission was deleted: its built items' copies go with it, unless a copy was edited on
    its item (that one stays, a mission of the item's own, and is named). {removed, kept: [names]}.
    The same rule sync applies later; done at once so no copy is left in the RBD list (FLT-J01)."""
    from backend.services import rbds as rbds_service

    out = {"removed": 0, "kept": []}
    for c in db.rbds.find({"graph.mission_of.from_design.rbd_id": design_rbd_id, "owner_id": owner_id}):
        if edited(c.get("graph") or {}):
            out["kept"].append(c.get("name") or c["_id"])
            continue
        try:
            rbds_service.delete_rbd(db, c["_id"], owner_id)
            out["removed"] += 1
        except rbds_service.RbdNotFound:
            pass
    return out


def build_item(m, db, owners, hidden, product_id, serial, rev=None, name=None, dry_run: bool = True, on=None,
               date_unknown: bool = False, require_date: bool = False, from_precision=None) -> dict:
    """Maintenance.build_item, then (made, not a dry run) the item's copies of its design's missions:
    ``counts.missions`` says how many; a dry run counts the design's missions it would copy."""
    from backend.services.access import owner_in

    out = m.build_item(product_id, serial, rev, name, dry_run, on, date_unknown, require_date, from_precision)
    if dry_run:
        ids = [p["id"] for p in m._tree_positions(product_id)]
        out["counts"]["missions"] = db.rbds.count_documents(
            {"graph.mission_of.position_id": {"$in": ids}, "owner_id": {"$in": owner_in(owners)}}) if db is not None else 0
        return out
    ids = [p["id"] for p in m._tree_positions(out["top_position_id"])]
    out["counts"]["missions"] = 0

    def copy_missions(on) -> None:
        out["counts"]["missions"] = sync(on, db, owners, hidden, ids)["made"]

    m.afterwards(copy_missions)
    return out


def links(m, db, owners, graph: dict, rbd_id: str) -> dict:
    """The links between a design's mission and its built items' copies, for the mission read:
    on a copy, {design: {rbd_id, position_id, name, product}, follows_design}; on a design's
    mission, {built_copies: [{rbd_id, position_id, name, serial, top_position_id}]}; else {}."""
    from backend.services import rbd_missions
    from backend.services.access import owner_in

    owner = rbd_missions.mission_of(graph) or {}
    if not owner or m is None:
        return {}
    fd = owner.get("from_design")
    if fd:
        dp = m.s.node(m.org, fd.get("position_id") or "", "Position")
        root = dp and m._design_root_of(dp["id"])
        alive = db.rbds.find_one({"_id": fd["rbd_id"]}, {"_id": 1}) is not None
        return {"design": {"rbd_id": fd["rbd_id"] if alive else None, "position_id": dp["id"] if dp else None,
                           "name": (dp or {}).get("name") or "", "product": (root or {}).get("name") or "",
                           "top_position_id": (root or {}).get("id")},
                "follows_design": not edited(graph)}
    p = m.s.node(m.org, owner["position_id"], "Position")
    if not p or not m._design_root_of(p["id"]):
        return {}
    rows = []
    for c in db.rbds.find({"graph.mission_of.from_design.rbd_id": rbd_id, "owner_id": {"$in": owner_in(owners)}},
                          {"graph.mission_of": 1}):
        pid = c["graph"]["mission_of"]["position_id"]
        bp = m.s.node(m.org, pid, "Position")
        if not bp or bp.get("retired"):
            continue
        top = m._top_of(pid)
        rows.append({"rbd_id": c["_id"], "position_id": pid, "name": bp["name"],
                     "serial": m._built_serial(top), "top_position_id": top["id"]})
    rows.sort(key=lambda r: (r["serial"].lower(), r["name"].lower()))
    return {"built_copies": rows[:50]}


def follow_mission(m, db, owners, hidden, rbd_id: str, dry_run: bool = True) -> dict:
    """Follow the design again (design_apply.py) for a built item's copy of a design mission edited
    on the item: dry_run (default) names both; then the copy is written over from the design's (the
    item's own what-ifs kept) and follows it until it's edited on the item again."""
    from backend.maintenance.service import Invalid
    from backend.services import rbd_missions
    from backend.services.access import owner_in

    who = {"owner_id": {"$in": owner_in(owners)}}
    copy = db.rbds.find_one({"_id": str(rbd_id or ""), **who}) if db is not None else None
    fd = (rbd_missions.mission_of((copy or {}).get("graph") or {}) or {}).get("from_design")
    if not copy or not fd:
        raise Invalid("That isn't a built item's copy of a design mission.")
    design = db.rbds.find_one({"_id": fd["rbd_id"], **who})
    built = m.s.node(m.org, copy["graph"]["mission_of"]["position_id"], "Position")
    if not design or not built or built.get("retired"):
        raise Invalid("Its design's mission is gone: there's nothing to follow.")
    out = {"kind": "mission", "copy_id": copy["_id"], "design_id": design["_id"], "dry_run": dry_run,
           "mine": {"name": copy.get("name") or "", "edited": edited(copy["graph"])},
           "design": {"name": design.get("name") or ""}}
    if dry_run:
        return out

    graph = _made(m, db, owners, hidden, design, built, copy["_id"])
    if graph is None:
        raise Invalid("The design's mission couldn't be copied onto this item (its positions differ).")
    m.afterwards(lambda on: _save(db, design, built, graph, copy["_id"]))
    m._emit("copy.follow_reset", {"kind": "mission", "copy_id": copy["_id"], "design_id": design["_id"],
                                  "on": m.today()})
    return out | {"follows_design": True, "message": "It follows the design's again."}
