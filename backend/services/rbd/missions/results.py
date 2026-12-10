"""A mission in a list, and whether its last result still holds: the signature of what was
worked out, the summary row, and the record kept with a result.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Optional
from backend.services.rbd.missions.shape import duration
from backend.services.rbd.missions.setup import setup_of
from backend.services.rbd.missions.simple import is_simple, start_of
from backend.services.rbd.missions.analysis import counted_measures, one_shot_blocks


# ---- a mission in a list, and whether its last result still holds ---------------------------

def signature(graph: dict, phases: list) -> str:
    """What a mission's result depends on, hashed: the blocks and their models, the wiring, the
    unit, the diagram's values and the mission's phases (a saved model refitted since isn't seen)."""
    nodes = [{"id": n.get("id"), "type": n.get("type"), "data": n.get("data")} for n in (graph or {}).get("nodes") or []]
    edges = sorted((str(e.get("source")), str(e.get("target"))) for e in (graph or {}).get("edges") or [])
    body = {"nodes": nodes, "edges": edges, "unit": (graph or {}).get("unit") or "",
            "conditions": (graph or {}).get("conditions") or [], "ccf": (graph or {}).get("ccf_groups") or [],
            "phases": phases}
    if start_of(graph):  # a plain mission's starting age (absent: new, so older results still hold)
        body["start"] = start_of(graph)
    if any(isinstance(p, dict) and p.get("standby") for p in phases or []):
        # A18 (16 Nov 2026): standby is now RePyability's true standby, so a result kept from the
        # old stand-in no longer holds (missions without standby keep theirs: same numbers).
        body["standby"] = "phased-mission"
    return hashlib.sha1(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()[:20]


def summary(graph: dict, mission: dict, results: Optional[dict] = None) -> dict:
    """A mission as a row of a list: {id, name, own, phases (how many), phase_names, phase_durations
    (each phase's own length, in the same order), duration (all of them added up), unit, result (its
    last calculation, while it still holds: reliability, method, complete, at)}."""
    phases = mission.get("phases") or []
    out = {"id": mission["id"], "name": mission["name"], "own": bool(mission.get("own")),
           "phases": len(phases), "phase_names": [p["name"] for p in phases],
           "phase_durations": [float(p.get("duration") or 0) for p in phases],
           "duration": duration(phases), "unit": (graph or {}).get("unit") or ""}
    measures = counted_measures(graph or {}, mission)
    if measures:  # the measures besides time a phase can count (a box each in the phase editor)
        out["measures"] = measures
    shots = one_shot_blocks(graph or {})
    if shots:  # the one-shot blocks a phase can count demands for (a box each in the phase editor)
        out["one_shots"] = shots
        out["phase_demands"] = [dict(p.get("demands") or {}) for p in phases]
    if any(isinstance(p.get("usage"), dict) and p["usage"] for p in phases):
        # What each phase counts besides time ({Landings: 40}), so a phase of landings only doesn't
        # read "0 flight hours".
        out["phase_usage"] = [dict(p.get("usage") or {}) for p in phases]
    if mission.get("own") and setup_of(graph):
        out["setup"] = setup_of(graph)
    if is_simple(graph, mission):
        # A plain life model's mission: a length from a starting age (phases optional).
        out["simple"] = True
        out["start"] = start_of(graph) or {"new": True}
    got = (results or {}).get(mission["id"])
    changed = models_changed(graph, phases, got) if isinstance(got, dict) else None
    if isinstance(got, dict) and (got.get("signature") == signature(graph, phases) or changed):
        out["result"] = {k: got.get(k) for k in ("reliability", "method", "complete", "at", "through")}
        if changed:
            # Worked out on a saved model since edited: kept, and said, until it's worked out again.
            out["result"]["models_changed"] = changed
        for k in ("lower_bound", "start"):
            if got.get(k):
                out["result"][k] = got[k]
        if got.get("phases"):
            out["result"]["phases"] = list(got["phases"])
        if got.get("placeholders"):  # the blocks it rests on a placeholder for, and the figure without them
            out["result"]["placeholders"] = list(got["placeholders"])
            out["result"]["without_placeholders"] = got.get("without_placeholders")
        if got.get("placeholder_blocks"):
            out["result"]["placeholder_blocks"] = dict(got["placeholder_blocks"])
    return out


def _saved_models(graph: dict) -> dict:
    """{saved model id: {name, numbers}} of the blocks on a saved model: what a kept result was
    worked out on, so an edit to one since (a new version) can be said."""
    out = {}
    for n in (graph or {}).get("nodes") or []:
        data = (n or {}).get("data") or {}
        model = data.get("model") if isinstance(data.get("model"), dict) else (n or {}).get("model")
        mid = isinstance(model, dict) and (model.get("modelId") or model.get("saved_model_id"))
        if mid:
            body = {k: model.get(k) for k in ("distribution_id", "params", "unit", "extras")}
            out[str(mid)] = {"name": model.get("name") or "", "numbers": hashlib.sha1(
                json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()[:12]}
    return out


def _without_saved_numbers(graph: dict) -> dict:
    """The diagram with each saved-model block's numbers left out (only which model it is)."""
    nodes = []
    for n in (graph or {}).get("nodes") or []:
        data = dict((n or {}).get("data") or {})
        model = data.get("model")
        if isinstance(model, dict) and (model.get("modelId") or model.get("saved_model_id")):
            data["model"] = {"modelId": model.get("modelId") or model.get("saved_model_id")}
        nodes.append({**(n or {}), "data": data})
    return {**(graph or {}), "nodes": nodes}


def models_changed(graph: dict, phases: list, got: dict) -> list | None:
    """A kept result whose only difference from the diagram now is a saved model's numbers (edited
    since: a new version): the names of those models, else None (it still holds, or something
    else changed too, when it's dropped as before)."""
    if not isinstance(got, dict) or not got.get("base") or got.get("signature") == signature(graph, phases):
        return None
    if got["base"] != signature(_without_saved_numbers(graph), phases):
        return None
    was, now = got.get("models") or {}, _saved_models(graph)
    names = [now[k]["name"] or was[k].get("name") or "a saved model" for k in now
             if k in was and was[k].get("numbers") != now[k]["numbers"]]
    return list(dict.fromkeys(names)) or None


def result_record(graph: dict, phases: list, result: dict) -> dict:
    """What's kept of a calculation on the RBD (``mission_results.<id>``) for the lists; with what it
    rests on besides (``base``, ``models``), so a saved model edited since is said, not hidden."""
    out = {"signature": signature(graph, phases), "base": signature(_without_saved_numbers(graph), phases),
           "models": _saved_models(graph), "reliability": result.get("reliability"),
           "method": result.get("method"), "complete": not result.get("needs"),
           "through": result.get("through"), "at": datetime.now(timezone.utc).isoformat()}
    for k in ("lower_bound", "start"):
        if result.get(k):
            out[k] = result[k]
    if result.get("placeholders"):
        out["placeholders"] = [p["label"] for p in result["placeholders"]]
        out["without_placeholders"] = (result.get("without_placeholders") or {}).get("reliability")
    if result.get("placeholder_blocks"):
        out["placeholder_blocks"] = {k: result["placeholder_blocks"].get(k) for k in ("basic", "placeholders", "nested", "mostly")}
    # Each phase's own: the chance of getting through it once started, and the mission's at its end
    # (for the Explorer's phase rows and their details).
    out["phases"] = [{"name": p.get("name"), "waiting": bool(p.get("waiting")),
                      "conditional_failure": p.get("conditional_failure"),
                      "reliability_at_end": p.get("reliability_at_end")} for p in result.get("phases") or []]
    return out
