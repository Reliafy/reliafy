"""What a mission's result adds beside its reliability: each part renewed in turn, blocks on
placeholder lives, and the weakest block in each phase.
"""

from __future__ import annotations

from typing import Optional

from backend.optional import noted
from backend.services import rbd_repeats, rbd_tvc
from backend.services.rbd_analysis import AnalysisError
from backend.warn_capture import ignore_warnings
from backend.services.rbd.phases.notes import PhaseError
from backend.services.rbd.phases.parse import parse_phases
from backend.services.rbd.phases.build import build_mission, with_state

#: The most blocks whose part in each phase's failures is worked out exactly (once more per
#: block): beyond it the weakest block per phase isn't given.
MAX_WEAKEST_BLOCKS = 60

#: How many blocks are named as driving each phase's failures.
DRIVERS_SHOWN = 3
#: How many blocks the whole mission's ``shares`` names.
SHARES_SHOWN = 12


def _route(mission) -> str:
    """How RePyability works the whole mission out: "exact" (the decision diagram, or the Markov chain
    for blocks on standby with constant rates), "simulated" (blocks on standby it can only simulate),
    or "refused" (the decision diagram is too large)."""
    try:
        route = mission.analysis_routes()["summary"].route
    except NotImplementedError:
        return "refused"
    return {"simulated": "simulated", "refused": "refused"}.get(route, "exact")


#: The most parts tried one at a time as renewed before the mission.
MAX_RENEWALS = 40
RENEWALS_NOTE = ("The mission's chance with that one part new (or repaired as good "
                 "as new) and every other part as it is now, best first.")


#: What ageing a block in a mission changes on it (missions/analysis.py from_ages and with_past): its
#: phase steps moved on by its age, and its stress so far put before them.
_AGED_KEYS = ("covariate_schedules", rbd_tvc.MISSION_STEPS)


def _renewed(graph: dict, covariates, nid: str, unaged: dict) -> tuple[dict, Optional[dict]]:
    """``(graph, covariates)`` with block ``nid`` as it is new: its phase values from the mission's
    start (not moved on by its age) and no stress so far (#1126). ``unaged``: {nodes: {id: node},
    covs: {id: covariates}}, the blocks as the phases bound them before they were aged."""
    fresh = (unaged.get("nodes") or {}).get(nid)
    if fresh is None:
        return graph, covariates
    fd = fresh.get("data") or {}
    nodes = []
    for n in graph.get("nodes") or []:
        if n.get("id") == nid:
            data = {k: v for k, v in (n.get("data") or {}).items() if k not in _AGED_KEYS}
            data.update({k: fd[k] for k in _AGED_KEYS if k in fd})
            if (data.get("model") or {}).get("kind") in ("alt_stress", "phase_rates") and "model" in fd:
                data["model"] = fd["model"]
            n = {**n, "data": data}
        nodes.append(n)
    covs = dict(covariates or {})
    if nid in (unaged.get("covs") or {}):
        covs[nid] = unaged["covs"][nid]
    return {**graph, "nodes": nodes}, covs or None


def _renewals(graph, resolve_subsystem, resolve_model, covariates, phases, raw_built, state, labels,
              unaged: Optional[dict] = None) -> list:
    """For each part with an age or failed now, the mission's chance with that one part renewed (new),
    every other part as it is: which single replacement helps most. Exact missions only. ``unaged``
    (:func:`_renewed`): a renewed block flies the phases from new, not from where its age put them."""
    from backend.services import rbd_analysis as ra

    out = []
    for nid in list(state)[:MAX_RENEWALS]:
        rest = {k: v for k, v in state.items() if k != nid}
        try:
            g, covs, raw = graph, covariates, raw_built
            if unaged and nid in (unaged.get("nodes") or {}):
                g, covs = _renewed(graph, covariates, nid, unaged)
                raw = ra._build_rbd(g, resolve_subsystem, None, resolve_model, covs)
            mission, *_ = build_mission(g, resolve_subsystem, resolve_model, covs, phases=phases,
                                        built=with_state(raw, rest or None), state=rest or None)
            with ignore_warnings():
                r = float(mission.reliability())
        except Exception:  # noqa: BLE001 - a what-if that can't be worked out is left out
            noted("services.rbd.phases.extras._renewals")
            continue
        out.append({"id": nid, "label": labels.get(nid, nid), "reliability": r,
                    "was": "failed" if state[nid].get("failed") else "aged"})
    return sorted(out, key=lambda x: -x["reliability"])


def _candidates(graph: dict, built: tuple) -> list[str]:
    """The blocks that can fail: every component the diagram built a model for (not its vote
    nodes, junctions, repeated copies, or blocks pinned working or failed)."""
    _, _, node_types, reliabilities, working, broken, _ = built
    repeats, _ = rbd_repeats.find_repeats(graph.get("nodes") or [])
    out = []
    for n in graph.get("nodes") or []:
        nid = n.get("id")
        if (nid not in reliabilities or nid in repeats or nid in working or nid in broken
                or node_types.get(nid) in ("knode", "input", "output")):
            continue
        out.append(nid)
    return out


PLACEHOLDER_NOTE = ("{names} {have} no model: a placeholder life stands in, so the result is not a real figure "
                    "until {they} {have} one.")
PARTLY_NOTE = ("{names} rest partly on placeholders inside: the result carries invented lives until they have "
               "models.")
WEAKEST_PLACEHOLDER_NOTE = ("The weakest block in each phase is the weakest of the blocks with a model: a block "
                            "with a placeholder isn't ranked.")


def _needs_models(graph: dict, phases=None) -> tuple[dict, list]:
    """No mission figure while a block some phase needs has no life model (nothing is invented for
    it): :class:`rbd_analysis.NeedsModels` names them. A block no phase needs (Not needed
    throughout) doesn't touch the result, so it may have none: it's held working here, and
    returned ([{id, label}]) to be listed as left out."""
    from backend.services import rbd_analysis as ra

    missing = ra.blocks_needing_models(graph)
    if not missing:
        return graph, []
    try:
        parsed = parse_phases(graph.get("phases") if phases is None else phases)
    except PhaseError:
        parsed = []
    never = set.intersection(*(set(p.get("not_needed", [])) for p in parsed)) if parsed else set()
    needed = [b for b in missing if b["id"] not in never]
    if needed:
        raise ra.NeedsModels(needed)
    held = {b["id"] for b in missing}
    nodes = [{**n, "data": {**(n.get("data") or {}), "state": "working"}} if n.get("id") in held else n
             for n in graph.get("nodes") or []]
    return {**graph, "nodes": nodes}, missing


def placeholder_ids(graph: dict) -> list[str]:
    """The blocks whose model is a placeholder (a guessed life standing in for none)."""
    return [n.get("id") for n in graph.get("nodes") or []
            if isinstance((n.get("data") or {}).get("model"), dict) and n["data"]["model"].get("placeholder")]


def _add_placeholders(out: dict, graph: dict, resolve_subsystem, resolve_model, covariates, phases, built,
                      labels, state=None) -> list[str]:
    """Say which blocks the result rests on a placeholder for, and what it is without them.

    ``placeholders``: the blocks with a placeholder model that some phase needs ({id, label});
    ``placeholders_left_out``: those no phase needs (Not needed throughout: they don't touch the
    result); ``blocks``: how many blocks can fail; ``without_placeholders``: the mission with
    every placeholder block never failing ({reliability, unreliability}; None where that can't be
    worked out exactly). Returns the placeholder ids that count."""
    from backend.services import rbd_placeholders

    blocks = _candidates(graph, built)
    out["blocks"] = len(blocks)
    # Counted through every sub-system (W2): a sub-system whose blocks are all placeholders is a
    # placeholder itself, never "a block with a model"; one with some is partly placeholders.
    t = rbd_placeholders.tally(graph, resolve_subsystem)
    whole = set(placeholder_ids(graph)) | set(rbd_placeholders.all_placeholder_ids(t))
    partly = set(rbd_placeholders.partly_placeholder_ids(t))
    guessed = [nid for nid in blocks if nid in whole]
    never = set.intersection(*(set(p.get("not_needed", [])) for p in phases)) if phases else set()
    counted = [nid for nid in guessed if nid not in never]
    out["placeholders"] = [{"id": nid, "label": labels.get(nid, nid)} for nid in counted]
    out["placeholders_left_out"] = [{"id": nid, "label": labels.get(nid, nid)} for nid in guessed if nid in never]
    partly_needed = [nid for nid in blocks if nid in partly and nid not in never]
    if partly_needed:
        out["partly_placeholders"] = [{"id": nid, "label": labels.get(nid, nid),
                                       "basic": t["by_node"][nid]["basic"],
                                       "placeholders": t["by_node"][nid]["placeholders"]} for nid in partly_needed]
    needed = [nid for nid in blocks if nid not in never]
    basic = sum((t["by_node"].get(nid) or {"basic": 1})["basic"] for nid in needed)
    guessed_basic = sum((t["by_node"].get(nid) or {"placeholders": 0})["placeholders"] for nid in needed)
    if guessed_basic:
        tt = {"basic": basic, "placeholders": guessed_basic, "names": [], "by_node": {
            nid: t["by_node"][nid] for nid in needed if nid in t["by_node"]}}
        nested = any((t["by_node"].get(nid) or {}).get("subsystem") for nid in needed)
        out["placeholder_blocks"] = {"basic": basic, "placeholders": guessed_basic, "nested": nested,
                                     "mostly": rbd_placeholders.mostly(tt), "words": rbd_placeholders.words(tt)}
    out["without_placeholders"] = None
    if not counted:
        return counted
    # With no block left that has a model, "without them" would be a certain 100%: not a figure.
    # Nor while a block still needed rests partly on placeholders inside it: that figure would
    # still carry invented lives.
    if len(guessed) < len(blocks) and out["method"] == "exact" and not partly_needed:
        try:
            mission, _, _, _ = build_mission(graph, resolve_subsystem, resolve_model, covariates, phases=phases,
                                             perfect=frozenset(counted), built=built, state=state)
            if _route(mission) == "exact":
                with ignore_warnings():
                    r = float(mission.reliability())
                out["without_placeholders"] = {"reliability": r, "unreliability": 1.0 - r}
        except (AnalysisError, NotImplementedError, ValueError):
            pass
    return counted


def placeholder_note(result: dict) -> Optional[str]:
    """The sentence that goes with a result resting on placeholders, or None."""
    names = [p["label"] for p in result.get("placeholders") or []]
    partly = [p["label"] for p in result.get("partly_placeholders") or []]
    held = result.get("placeholder_blocks") or {}
    if not names and not partly:
        return None
    one = len(names) == 1
    text = (PLACEHOLDER_NOTE.format(names=", ".join(names), have="has" if one else "have", they="it" if one else "they")
            if names else "")
    if partly:
        text = (text + " " if text else "") + PARTLY_NOTE.format(names=", ".join(partly))
    if held.get("words") and held.get("nested"):
        text = f"{held['words'][0].upper()}{held['words'][1:]}. " + text
    without = (result.get("without_placeholders") or {}).get("reliability")
    if without is not None and result.get("reliability") is not None:
        text += f" With {'that block' if one else 'those blocks'} left out, the mission's reliability is {without:.4g}."
    return text


def _add_weakest(out: dict, mission, graph: dict, built, labels, drivers=None,
                 skip: frozenset = frozenset()) -> None:
    """What drives each phase's failures: RePyability's ``failure_drivers``, for each block the fall
    in the phase's failure probability if it never failed (those falls add up, over the phases, to
    how much the mission's reliability would rise). ``drivers``: already worked out (a simulated
    mission's, from the same missions); else worked out exactly. Each phase gets its ``drivers``
    (the top few, {id, label, part, share}) and its ``weakest`` (the first). ``skip``: blocks not
    ranked (those with a placeholder model: a guessed life is never named the weakest).

    The mission gets ``shares``: every block's part of its whole chance of not completing ({id, label,
    share}, the largest first, up to ``SHARES_SHOWN``), its falls added up over the phases."""
    rows = out["phases"]
    if out["unreliability"] <= 0:
        return
    blocks = [nid for nid in _candidates(graph, built) if nid not in skip]
    if skip:
        out["weakest_note"] = WEAKEST_PLACEHOLDER_NOTE
    if drivers is None:
        if out["method"] != "exact":
            out["weakest_note"] = "The weakest block per phase is worked out for missions solved exactly."
            return
        if len(blocks) > MAX_WEAKEST_BLOCKS:
            out["weakest_note"] = (f"The weakest block per phase is worked out for up to {MAX_WEAKEST_BLOCKS} "
                                   f"blocks; this diagram has {len(blocks)}.")
            return
        try:
            with ignore_warnings():
                drivers = mission.failure_drivers(method="exact")
        except (NotImplementedError, ValueError):
            return
    keep = set(blocks)
    for row in rows:
        name = row["name"]
        base = row["failure_probability"]
        parts = sorted(((float(falls.get(name, 0.0)), nid) for nid, falls in drivers.falls.items() if nid in keep),
                       key=lambda pn: -pn[0])
        top = [{"id": nid, "label": labels.get(nid, nid), "part": part, "share": part / base if base > 0 else 0.0}
               for part, nid in parts if part > 1e-15][:DRIVERS_SHOWN]
        row["weakest"] = top[0] if top else None
        if top:
            row["drivers"] = top
    whole = sorted(((sum(float(falls.get(r["name"], 0.0)) for r in rows), nid)
                    for nid, falls in drivers.falls.items() if nid in keep), key=lambda pn: -pn[0])
    out["shares"] = [{"id": nid, "label": labels.get(nid, nid), "share": part / out["unreliability"]}
                     for part, nid in whole if part > 1e-15][:SHARES_SHOWN]
    if drivers.method != "exact":
        out["drivers_note"] = ("What drives each phase's failures comes from the same simulated missions, played "
                               "again with each block never failing.")
