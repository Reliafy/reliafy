"""The missions on a diagram: listing and finding them, saving one, removing one."""

from __future__ import annotations

import secrets
from typing import Optional

from backend.services import rbd_phases
from backend.services.rbd.missions.shape import (LEGACY_ID, LEGACY_NAME, MAX_MISSIONS, MAX_NAME,
                                                 MissionError, _name, _phases, mission_of,
                                                 parse_missions)
from backend.services.rbd.missions.setup import (SETUP_KEY, START_KEY, parse_setup, parse_start,
                                                 setup_of)
from backend.services.rbd.missions.simple import is_simple


def carry(graph: dict, out: dict) -> None:
    """Copy a graph's missions and its own mission's name, cleaned, into ``out`` (a normalised or
    compact graph). Raises :class:`MissionError`."""
    missions = parse_missions(graph.get("missions"))
    if missions:
        out["missions"] = missions
    owner = mission_of(graph)
    if owner:
        out["mission_of"] = owner
    if graph.get("mission_name") and (graph.get("phases") or owner):
        out["mission_name"] = _name(graph["mission_name"])
    start = parse_start(graph.get(START_KEY)) if owner else None
    if start:
        out[START_KEY] = start
    setup = parse_setup(graph.get(SETUP_KEY)) if owner else None
    if setup:
        out[SETUP_KEY] = setup


def keep_setup(old_graph: Optional[dict], graph: dict) -> dict:
    """``graph`` (a mission's own RBD saved from the builder) with the start, clock and starting state
    the stored diagram had, where ``graph`` leaves them out: they're set on the Missions tab, and a
    diagram saved without them would reset the mission to New (#1123). Only for the same mission's
    RBD; any other graph is returned as it is."""
    old_owner, owner = mission_of(old_graph or {}), mission_of(graph or {})
    if not old_owner or not owner or old_owner.get("position_id") != owner.get("position_id"):
        return graph
    kept = {k: old_graph[k] for k in (SETUP_KEY, START_KEY) if k not in graph and old_graph.get(k)}
    return {**graph, **kept} if kept else graph


def missions_of(graph: dict) -> list[dict]:
    """Every mission of a diagram: its own (``phases``) first, then its named ones. Each {id, name,
    phases, own (the diagram's own)}; a setting that can't be read is left out."""
    graph = graph or {}
    out = []
    if graph.get("phases") or mission_of(graph):
        try:
            phases = rbd_phases.parse_phases(graph.get("phases"))
        except rbd_phases.PhaseError:
            phases = None
        if phases or (phases is not None and mission_of(graph)):
            name = " ".join(str(graph.get("mission_name") or "").split())[:MAX_NAME] or LEGACY_NAME
            out.append({"id": LEGACY_ID, "name": name, "phases": phases, "own": True})
    try:
        named = parse_missions(graph.get("missions"))
    except MissionError:
        named = []
    out.extend({**m, "own": False} for m in named)
    return out


def find(graph: dict, mission_id: str) -> Optional[dict]:
    return next((m for m in missions_of(graph) if m["id"] == mission_id), None)


def _new_id(graph: dict) -> str:
    taken = {m["id"] for m in missions_of(graph)} | {LEGACY_ID}
    while True:
        mid = secrets.token_hex(4)
        if mid not in taken:
            return mid


_UNSET = object()


def save(graph: dict, mission_id: Optional[str] = None, name: Optional[str] = None,
         phases: Optional[list] = None, start=_UNSET, setup=_UNSET) -> tuple[dict, dict]:
    """A new mission (no ``mission_id``) or changes to one: ``(graph, mission)``, the graph a new
    dict. A new one is named "Mission N" unless named. The diagram's own mission keeps living in
    ``phases`` (its name in ``mission_name``); giving it no phases removes it. ``start``: a plain
    mission's starting age (:func:`parse_start`: a number, "now", or None for new). Raises
    :class:`MissionError`."""
    graph = dict(graph or {})
    if setup is not _UNSET:
        if mission_id != LEGACY_ID or not mission_of(graph):
            raise MissionError("A start, calendar and starting state are set on a mission with an RBD of its own.")
        clean_setup = parse_setup(setup)
        if clean_setup:
            graph[SETUP_KEY] = clean_setup
        else:
            graph.pop(SETUP_KEY, None)
    if start is not _UNSET:
        if mission_id != LEGACY_ID or not is_simple(graph):
            raise MissionError("A starting age is set on a mission flown on a life model with no covariates; "
                               "this mission's blocks start it as new.")
        clean_start = parse_start(start)
        if clean_start:
            graph[START_KEY] = clean_start
        else:
            graph.pop(START_KEY, None)
        if graph.get(SETUP_KEY):
            # The setup's starting state follows the plain mission's own (New, An age, Its age now), so
            # the two never disagree.
            kept = setup_of(graph) or {}
            graph[SETUP_KEY] = {**kept, "from": "today" if (clean_start or {}).get("now") else "new"}
    if graph.get("network"):
        raise MissionError("A network has no missions: missions are flown on a block diagram.")
    named = parse_missions(graph.get("missions"))
    others = {m["name"].casefold() for m in missions_of(graph) if m["id"] != mission_id}
    if name is not None:
        name = _name(name)
        if name.casefold() in others:
            raise MissionError(f"There's already a mission named “{name}”: give this one its own name.")
    if mission_id == LEGACY_ID:
        if not graph.get("phases") and not mission_of(graph):
            raise MissionError("This diagram has no mission of its own.")
        if phases is not None:
            clean = _phases(phases, "the mission")
            if clean:
                graph["phases"] = clean
            elif mission_of(graph):  # a mission's own RBD keeps its mission with no phases
                graph.pop("phases", None)
            else:
                graph.pop("phases", None)
                graph.pop("mission_name", None)
                return graph, {"id": LEGACY_ID, "name": LEGACY_NAME, "phases": [], "own": True}
        if name is not None:
            if name == LEGACY_NAME:
                graph.pop("mission_name", None)
            else:
                graph["mission_name"] = name
        return graph, find(graph, LEGACY_ID)
    if mission_id is None and mission_of(graph):
        raise MissionError("This RBD is one mission's own. Add a new mission on its position: it gets an RBD "
                           "of its own.")
    if mission_id is None:
        if len(missions_of(graph)) >= MAX_MISSIONS:
            raise MissionError(f"A diagram can have at most {MAX_MISSIONS} missions.")
        if name is None:
            k = len(missions_of(graph)) + 1
            while f"mission {k}" in others:
                k += 1
            name = f"Mission {k}"
        mission = {"id": _new_id(graph), "name": name,
                   "phases": _phases(phases, f"mission “{name}”") if phases is not None else []}
        graph["missions"] = [*named, mission]
        return graph, {**mission, "own": False}
    at = next((i for i, m in enumerate(named) if m["id"] == mission_id), None)
    if at is None:
        raise MissionError("That mission isn't on this diagram (deleted?).")
    mission = dict(named[at])
    if name is not None:
        mission["name"] = name
    if phases is not None:
        mission["phases"] = _phases(phases, f"mission “{mission['name']}”")
    named[at] = mission
    graph["missions"] = named
    return graph, {**mission, "own": False}


def rbd_name_after(rbd_name: str, before: dict, after: dict) -> str:
    """A mission's own RBD is saved as "<position> — <mission>": renamed with the mission, so the
    RBDs list doesn't keep "— Mission 1". A diagram renamed by hand (no longer ending in the old
    mission name), or any other diagram, keeps its name."""
    if not mission_of(after):
        return rbd_name
    old = " ".join(str((before or {}).get("mission_name") or "").split())
    new = " ".join(str((after or {}).get("mission_name") or "").split())
    tail = f" — {old}"
    if not old or not new or old == new or not str(rbd_name or "").endswith(tail):
        return rbd_name
    return f"{rbd_name[:-len(tail)]} — {new}"[:200]


def remove(graph: dict, mission_id: str) -> dict:
    """The graph without that mission. Raises :class:`MissionError`."""
    graph = dict(graph or {})
    if mission_id == LEGACY_ID:
        if mission_of(graph):
            raise MissionError("This RBD is the mission's own: delete the mission to delete its RBD with it.")
        if not graph.get("phases"):
            raise MissionError("This diagram has no mission of its own.")
        graph.pop("phases", None)
        graph.pop("mission_name", None)
        return graph
    named = parse_missions(graph.get("missions"))
    kept = [m for m in named if m["id"] != mission_id]
    if len(kept) == len(named):
        raise MissionError("That mission isn't on this diagram (deleted?).")
    if kept:
        graph["missions"] = kept
    else:
        graph.pop("missions", None)
    return graph
