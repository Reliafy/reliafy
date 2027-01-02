"""Fault trees built by hand: their own saved items (``fault_trees``).

A fault tree works down from an undesired *top event* through *gates* to the
*basic events* that cause it:

* an **OR** gate occurs when any of its inputs occurs;
* an **AND** gate occurs when all of its inputs occur;
* a **vote** gate (k of n) occurs when at least ``k`` of its ``n`` inputs occur;
* a **NOT** gate occurs while its one input has not occurred (a
  *non-coherent* tree: the cut sets are prime implicants);
* the dynamic gates, whose output depends on the order of failures:
  **PAND** (all inputs occur, left to right), **SPARE** (a primary, an event
  or a gate, and spares, basic events, switched in in turn; ``dormancy`` 0
  cold, 1 hot, between them warm) and **SEQ** (basic events that can only
  occur in order).

XOR, INHIBIT, NAND, NOR, priority-OR and the dependency gates (FDEP, PDEP)
are refused with a note saying so; NOT and dynamic gates can't share a tree
(RePyability gives the pair no meaning over time).

The stored tree (``tree``)::

    {"unit": "hours", "top": "top",
     "nodes": [
       {"id": "top", "type": "gate", "gate": "or", "label": "Loss of thrust",
        "inputs": ["arm1", "battery"]},
       {"id": "arm1", "type": "gate", "gate": "vote", "k": 2, "label": "...", "inputs": [...]},
       {"id": "battery", "type": "event", "label": "Battery pack",
        "model": {...},            # a block's non-repairable model, as the RBD block picker stores it
        "placeholder": true},      # optional: a guessed value, flagged in every result
       {"id": "check", "type": "event", "label": "...", "probability": 0.001},  # fixed (unavailability q)
       {"id": "todo", "type": "event", "label": "..."}]}                       # no data yet

A basic event under more than one gate is a *repeated* event (one event,
counted once); a gate sits under one gate only, except in imported trees.

The analysis is the RBD fault-tree view's engine (``rbd_fault_tree``): the
gates and basic events go into RePyability's ``FaultTree`` exactly as that
view builds them, each event's model built as an RBD block's is
(``rbd_analysis._build_distribution``), and the same ``_payload`` works out
the top event, gate probabilities, ranked minimal cut sets and importance.
So a tree and the RBD it converts to (:func:`to_rbd_graph`, the importers'
conversion) give the same numbers — the tests hold them to it.
"""

from __future__ import annotations

import math
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Optional
from xml.sax.saxutils import escape, quoteattr

import numpy as np
from pydantic import BaseModel, Field

from backend import log_facts
from backend.services import access, model_units
from backend.services import rbd_analysis as ra
from backend.services import rbd_fault_tree as rft
from backend.services.rbd_import import fault_tree as ft
from backend.units import conversion_note, normalize_unit

#: The most gates and basic events a tree holds. Exact analysis is quick at
#: this size; beyond it a tree is better built as an RBD of sub-systems.
MAX_NODES = 500
MAX_LABEL = 120
MAX_NOTE = 1000
STATIC_KINDS = ("or", "and", "vote")
#: The dynamic gates: their output depends on the order their inputs occur in.
DYNAMIC_KINDS = ("pand", "spare", "seq")
GATE_KINDS = STATIC_KINDS + ("not",) + DYNAMIC_KINDS
#: Other words for a gate kept: (kind, dormancy for a spare).
GATE_ALIASES = {
    "atleast": ("vote", None), "koon": ("vote", None), "k_of_n": ("vote", None), "voting": ("vote", None),
    "priority-and": ("pand", None), "priority_and": ("pand", None), "sequence": ("seq", None),
    "csp": ("spare", 0.0), "wsp": ("spare", 0.5), "hsp": ("spare", 1.0),
}
#: Gate types refused, by the words people use for them.
REFUSED_GATES = {
    "xor": "XOR", "inhibit": "INHIBIT", "nand": "NAND", "nor": "NOR", "iff": "IFF",
    "por": "priority-OR", "fdep": "functional dependency", "pdep": "probabilistic dependency",
}
REFUSED_NOTE = (
    "Reliafy's fault trees take OR, AND, k-of-n vote and NOT gates, and the dynamic gates PAND, SPARE and SEQ. "
    "Build XOR, NAND and NOR from AND, OR and NOT, and INHIBIT as an AND with its condition as a basic event; "
    "priority-OR and the dependency gates (FDEP, PDEP) aren't supported.")
GATE_NAMES = {"or": "OR", "and": "AND", "vote": "vote", "not": "NOT", "pand": "PAND", "spare": "SPARE",
              "seq": "SEQ"}
_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")


class FaultTreeError(ValueError):
    """A tree that can't be saved or analysed as it is (user-facing text)."""


class NeedsSimulation(FaultTreeError):
    """A tree whose dynamic gates share basic events with the rest of it (or
    with each other): only a simulation works it out, and simulations are
    Pro. Raised by :func:`analyse` unless it may simulate."""


#: A simulated tree's runs: ``SIM_BATCHES`` independent batches of
#: ``SIM_BATCH_SAMPLES`` each. The answer is their mean; the 90% range is the
#: t-interval on it from the spread between batches.
SIM_BATCHES = 20
SIM_BATCH_SAMPLES = 10_000


class FaultTreeDoc(BaseModel):
    """A saved fault tree. ``rbd_id`` is the RBD made from it by "Open as RBD", if any."""

    id: str
    name: str
    owner_id: Optional[str] = None
    updated_by: Optional[dict] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    tree: dict = Field(default_factory=dict)
    rbd_id: Optional[str] = None


# ---------------------------------------------------------------------------
# Shape: checking a tree as saved
# ---------------------------------------------------------------------------


def _text(value, where: str, what: str, limit: int) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise FaultTreeError(f"{where}: {what} must be text.")
    value = " ".join(value.split())
    if len(value) > limit:
        raise FaultTreeError(f"{where}: {what} is longer than {limit} characters.")
    return value


def _probability(value, where: str) -> float:
    try:
        p = float(value)
    except (TypeError, ValueError):
        raise FaultTreeError(f"{where}: the probability must be a number between 0 and 1.") from None
    if not (math.isfinite(p) and 0.0 <= p <= 1.0):
        raise FaultTreeError(f"{where}: the probability must be between 0 and 1 (got {value}).")
    return p


def normalize_tree(raw, resolve_saved_model: Optional[Callable[[str], object]] = None) -> dict:
    """A tree as given (API, MCP, the editor) in the stored shape, or a
    :class:`FaultTreeError` saying what to fix.

    This is the check on saving, so a tree in progress passes: a gate with no
    inputs yet, a vote asking for more inputs than it has, an event with no
    data. :func:`check_complete` is the check before analysing."""
    from backend.services import rbd_graph

    if not isinstance(raw, dict):
        raise FaultTreeError("The tree must be an object with nodes and top.")
    nodes_in = raw.get("nodes")
    if not isinstance(nodes_in, list) or not nodes_in:
        raise FaultTreeError("The tree needs nodes: at least its top event, a gate.")
    if len(nodes_in) > MAX_NODES:
        raise FaultTreeError(
            f"A fault tree holds up to {MAX_NODES} gates and basic events; this one has {len(nodes_in)}. "
            "Split it: build each branch as its own tree, or model the system as an RBD with sub-systems.")
    nodes: list[dict] = []
    seen: set[str] = set()
    for i, n in enumerate(nodes_in):
        if not isinstance(n, dict):
            raise FaultTreeError(f"Node {i + 1} must be an object.")
        nid = str(n.get("id") or "").strip()
        if not _ID.match(nid):
            raise FaultTreeError(
                f"Node {i + 1}: id “{nid}” must be 1–64 letters, digits, '_', '-', '.' or ':'.")
        if nid in seen:
            raise FaultTreeError(f"Two nodes share the id “{nid}”.")
        seen.add(nid)
        where = f"“{n.get('label') or nid}”"
        ntype = str(n.get("type") or ("gate" if n.get("gate") or n.get("inputs") else "event")).lower()
        label = _text(n.get("label"), where, "the name", MAX_LABEL) or nid
        out: dict[str, Any] = {"id": nid, "type": ntype, "label": label}
        note = _text(n.get("note"), where, "the note", MAX_NOTE)
        if note:
            out["note"] = note
        if ntype == "gate":
            kind = str(n.get("gate") or "or").strip().lower()
            kind, alias_dormancy = GATE_ALIASES.get(kind, (kind, None))
            if kind in REFUSED_GATES:
                raise FaultTreeError(f"Gate {where} is a {REFUSED_GATES[kind]} gate. {REFUSED_NOTE}")
            if kind not in GATE_KINDS:
                raise FaultTreeError(
                    f"Gate {where}: the gate must be or, and, vote, not, pand, spare or seq (got “{kind}”).")
            inputs = n.get("inputs") or []
            if not isinstance(inputs, list) or not all(isinstance(x, str) for x in inputs):
                raise FaultTreeError(f"Gate {where}: inputs must be a list of node ids.")
            if len(set(inputs)) != len(inputs):
                raise FaultTreeError(f"Gate {where} lists an input more than once.")
            out.update(gate=kind, inputs=list(inputs))
            if kind == "spare":
                given = n.get("dormancy", alias_dormancy)
                try:
                    dormancy = 0.0 if given is None else float(given)
                except (TypeError, ValueError):
                    dormancy = -1.0
                if not (math.isfinite(dormancy) and 0.0 <= dormancy <= 1.0):
                    raise FaultTreeError(
                        f"Spare gate {where}: the dormancy must be a number from 0 (cold) to 1 (hot), got “{given}”.")
                out["dormancy"] = dormancy
            if kind == "vote":
                try:
                    k = int(n.get("k"))
                except (TypeError, ValueError):
                    raise FaultTreeError(
                        f"Vote gate {where} needs k: how many of its inputs must occur.") from None
                if k < 1:
                    raise FaultTreeError(f"Vote gate {where}: k must be at least 1.")
                out["k"] = k
        elif ntype == "event":
            model, prob = n.get("model"), n.get("probability")
            if model is not None and prob is not None:
                raise FaultTreeError(
                    f"Basic event {where}: give a model OR a fixed probability, not both.")
            if model is not None:
                try:
                    out["model"] = rbd_graph.normalize_model(model, f"Basic event {where}", resolve_saved_model)
                except rbd_graph.GraphError as exc:
                    raise FaultTreeError(str(exc)) from None
                if out["model"].get("kind") == "joint":
                    raise FaultTreeError(
                        f"Basic event {where}: a condition and life model needs a block's readings — use "
                        "it in an RBD; a basic event takes a life distribution or a probability.")
            elif prob is not None:
                out["probability"] = _probability(prob, f"Basic event {where}")
            # One flag, on the event (a model's own placeholder flag moves to it).
            guessed = isinstance(out.get("model"), dict) and out["model"].pop("placeholder", False)
            if n.get("placeholder") or guessed:
                out["placeholder"] = True
        else:
            raise FaultTreeError(f"Node {where}: type must be gate or event (got “{ntype}”).")
        nodes.append(out)

    by_id = {n["id"]: n for n in nodes}
    top = str(raw.get("top") or nodes[0]["id"])
    if top not in by_id or by_id[top]["type"] != "gate":
        raise FaultTreeError("The top event must be one of the tree's gates.")
    parents: dict[str, int] = {}
    for n in nodes:
        for x in n.get("inputs") or []:
            if x not in by_id:
                raise FaultTreeError(f"Gate “{n['label']}” has an input “{x}” that isn't in the tree.")
            if x == top:
                raise FaultTreeError("The top event can't be another gate's input.")
            parents[x] = parents.get(x, 0) + 1
    # Every node under the top, and no loops.
    reached: set[str] = set()
    on_path: set[str] = set()

    def walk(nid: str, depth: int) -> None:
        if depth > ft.MAX_DEPTH:
            raise FaultTreeError(f"The tree is nested more than {ft.MAX_DEPTH} gates deep.")
        if nid in on_path:
            raise FaultTreeError(f"The tree has a loop through “{by_id[nid]['label']}”.")
        if nid in reached:
            return
        reached.add(nid)
        on_path.add(nid)
        for x in by_id[nid].get("inputs") or []:
            walk(x, depth + 1)
        on_path.discard(nid)

    walk(top, 0)
    stray = [by_id[n["id"]]["label"] for n in nodes if n["id"] not in reached]
    if stray:
        raise FaultTreeError(
            "Every gate and basic event must be under the top event; these aren't: "
            + ", ".join(f"“{s}”" for s in stray[:8]) + (" …" if len(stray) > 8 else "") + ".")
    unit = _text(raw.get("unit"), "The tree", "the time unit", 40)
    out = {"unit": unit, "top": top, "nodes": nodes}
    # The time it's evaluated at, saved with the tree (SYS-FTA-01); blank: where the top event is about 10%.
    at = raw.get("evaluate_at")
    if at not in (None, ""):
        try:
            at = float(at)
        except (TypeError, ValueError):
            raise FaultTreeError("The time to evaluate at must be a number.") from None
        if not (math.isfinite(at) and at > 0):
            raise FaultTreeError("The time to evaluate at must be a positive number.")
        out["evaluate_at"] = at
    return out


def placeholder_labels(tree: dict) -> list[str]:
    """Basic events on guessed (placeholder) data."""
    return [n["label"] for n in tree.get("nodes") or [] if n.get("type") == "event" and n.get("placeholder")]


def missing_data_labels(tree: dict) -> list[str]:
    """Basic events with no failure data yet."""
    return [n["label"] for n in tree.get("nodes") or []
            if n.get("type") == "event" and n.get("model") is None and n.get("probability") is None]


def _names(labels: list[str], limit: int = 8) -> str:
    shown = ", ".join(f"“{s}”" for s in labels[:limit])
    return shown + (f" and {len(labels) - limit} more" if len(labels) > limit else "")


def check_complete(tree: dict) -> None:
    """What stops a saved tree being analysed, as one :class:`FaultTreeError`."""
    problems = []
    by_id = {n["id"]: n for n in tree.get("nodes") or []}
    held_by: dict[str, str] = {}  # a spare's or sequence member's gate
    kinds = set()
    for n in tree.get("nodes") or []:
        if n.get("type") != "gate":
            continue
        kinds.add(n["gate"])
        inputs = n.get("inputs") or []
        name = GATE_NAMES.get(n["gate"], n["gate"])
        if not inputs:
            problems.append(f"gate “{n['label']}” has no inputs yet")
        elif n["gate"] == "vote" and n["k"] > len(inputs):
            problems.append(f"vote gate “{n['label']}” needs {n['k']} of its inputs but has {len(inputs)}")
        elif n["gate"] == "not" and len(inputs) > 1:
            problems.append(f"NOT gate “{n['label']}” takes one input but has {len(inputs)}")
        elif n["gate"] in DYNAMIC_KINDS and len(inputs) < 2:
            problems.append(f"{name} gate “{n['label']}” needs at least two inputs")
        if n["gate"] in ("spare", "seq"):
            held = inputs[1:] if n["gate"] == "spare" else inputs
            for x in held:
                what = "spare" if n["gate"] == "spare" else "input"
                if by_id.get(x, {}).get("type") != "event":
                    problems.append(
                        f"{name} gate “{n['label']}”: its {what} “{by_id.get(x, {}).get('label', x)}” must be a "
                        "basic event" + (" (the primary, first, may be a gate)" if n["gate"] == "spare" else ""))
                elif x in held_by:
                    problems.append(
                        f"basic event “{by_id[x]['label']}” is a spare or sequence member of both "
                        f"“{by_id[held_by[x]]['label']}” and “{n['label']}”: a unit can be held by one only")
                else:
                    held_by[x] = n["id"]
    if "not" in kinds and kinds & set(DYNAMIC_KINDS):
        problems.append("a tree can't hold both NOT gates and dynamic gates (PAND, SPARE, SEQ): a NOT gate over an "
                        "order of failures has no agreed meaning over time")
    missing = missing_data_labels(tree)
    if missing:
        problems.append(
            f"basic event{'s' if len(missing) > 1 else ''} {_names(missing)} "
            f"{'have' if len(missing) > 1 else 'has'} no failure data yet (pick a model, enter a rate, or a "
            "fixed probability; mark a guess as a placeholder)")
    if problems:
        raise FaultTreeError("Can't analyse yet: " + "; ".join(problems) + ".")


# ---------------------------------------------------------------------------
# Analysis: the RBD fault-tree view's engine
# ---------------------------------------------------------------------------


def _gate_spec(n: dict) -> tuple:
    if n["gate"] == "spare" and n.get("dormancy"):
        return ("spare", float(n["dormancy"]), list(n["inputs"]))
    if n["gate"] == "vote":
        k, size = n["k"], len(n["inputs"])
        # A vote of 1 is an OR and of all its inputs an AND: named as such,
        # as the RBD view names them.
        if k == 1:
            return ("or", list(n["inputs"]))
        if k == size:
            return ("and", list(n["inputs"]))
        return ("vote", k, list(n["inputs"]))
    return (n["gate"], list(n["inputs"]))


def _event_model(n: dict, resolve_model):
    if n.get("probability") is not None:
        return float(n["probability"])
    return ra._build_distribution(n["model"], f"Basic event “{n['label']}”", resolve_model)


def convert_units(tree: dict) -> tuple[dict, list]:
    """``(tree, conversions)``: every basic event's model whose unit converts to the tree's
    (fitted in days, the tree in hours) converted, as an RBD's blocks are
    (:func:`model_units.convert_graph`), with one ``{"id", "label", "from", "to", "factor",
    "note"}`` per conversion. The tree passed in is not changed."""
    unit = tree.get("unit")
    if not normalize_unit(unit):
        return tree, []
    nodes, conversions = [], []
    for n in tree.get("nodes") or []:
        model = n.get("model") if n.get("type") == "event" else None
        new, conv = model_units.convert_model(model, unit) if isinstance(model, dict) else (model, None)
        if conv is None:
            nodes.append(n)
            continue
        nodes.append({**n, "model": new})
        text = model_units.words(conv)
        rule = "" if conv.get("rate") else f" ({conversion_note(conv['from'], conv['to'])})"
        conversions.append({"id": n["id"], "label": n["label"], "from": conv["from"], "to": conv["to"],
                            "factor": conv["factor"], "note": f"“{n['label']}”: {text}{rule}."})
    if not conversions:
        return tree, []
    return {**tree, "nodes": nodes}, conversions


def build_engine_tree(tree: dict, resolve_model=None):
    """``(FaultTree, gate_info, event_info)`` for the RBD view's ``_payload``."""
    from repyability import FaultTree

    check_complete(tree)
    gates, events, gate_info, event_info = {}, {}, {}, {}
    for n in tree["nodes"]:
        if n["type"] == "gate":
            gates[n["id"]] = _gate_spec(n)
            gate_info[n["id"]] = {"label": n["label"], "role": "top" if n["id"] == tree["top"] else "gate"}
        else:
            events[n["id"]] = _event_model(n, resolve_model)
            event_info[n["id"]] = {"label": n["label"], "path": [], "node_type": "component"}
    try:
        engine = FaultTree(gates, events, top=tree["top"])
    except (ValueError, NotImplementedError) as exc:  # check_complete catches these first; defensive
        raise FaultTreeError(f"The tree can't be analysed: {exc}") from None
    return engine, gate_info, event_info


def _lifetime(engine) -> dict:
    return {e: m for e, m in engine.events.items() if not isinstance(m, float)}


def _top_curve(engine, grid: np.ndarray, sim: Optional[dict] = None) -> np.ndarray:
    if sim is not None:
        return _sim_curve(engine, grid, sim)[0]
    with np.errstate(all="ignore"):
        return np.asarray(engine.top_event_probability(grid), dtype=float)


def _sim_curve(engine, grid, sim: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The simulated top event probability at each time in ``grid``, with its
    90% range: ``(mean, low, high)``. RePyability simulates the smallest
    independent part of the tree holding each shared dynamic gate and keeps
    the rest exact; each of ``SIM_BATCHES`` batches gets its own seed, drawn
    from ``sim["seed"]``, so the same seed gives the same numbers."""
    from scipy import stats

    from backend.levels import ALPHA

    grid = np.atleast_1d(np.asarray(grid, dtype=float))
    seeds = np.random.SeedSequence(int(sim["seed"])).generate_state(SIM_BATCHES)
    with np.errstate(all="ignore"):
        runs = np.array([np.atleast_1d(engine.top_event_probability(
            grid, method="simulate", mc_samples=SIM_BATCH_SAMPLES, seed=int(s))) for s in seeds], dtype=float)
    mean = runs.mean(axis=0)
    half = stats.t.ppf(1 - ALPHA / 2, SIM_BATCHES - 1) * runs.std(axis=0, ddof=1) / math.sqrt(SIM_BATCHES)
    return mean, np.clip(mean - half, 0.0, 1.0), np.clip(mean + half, 0.0, 1.0)


def new_seed() -> int:
    """A seed for a simulation the caller didn't seed: returned with the
    result, so the run can be repeated exactly."""
    return int(np.random.SeedSequence().generate_state(1)[0])


def _seed(value) -> int:
    """A caller's seed as a whole number from 0 to 2**32 - 1."""
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)) or not (0 <= int(value) < 2 ** 32):
        raise FaultTreeError("The seed must be a whole number from 0 to 4294967295.")
    return int(value)


def _default_time(engine, t_max: Optional[float], sim: Optional[dict] = None) -> tuple[float, np.ndarray]:
    """``(t, grid)``: the axis, sized as the RBD calculator sizes it (to the
    events' own time scales, then to where the top event is nearly certain),
    and the time on it where the top event probability is closest to 10%
    (system reliability about 90%, the RBD view's design point)."""
    grid = ra._time_grid(_lifetime(engine), t_max)
    if not (t_max is not None and np.isfinite(t_max) and t_max > 0):
        ceiling = float(grid[-1])
        probe = np.geomspace(ceiling * 1e-6, ceiling, 400)
        top = _top_curve(engine, probe, sim)
        if np.all(np.isfinite(top)) and top[0] < 0.99:
            over = np.nonzero(top >= 0.99)[0]
            if over.size:
                ceiling = float(min(ceiling, probe[over[0]] * 1.15))
        grid = np.linspace(0.0, ceiling, ra._GRID_POINTS)
    top = _top_curve(engine, grid, sim)
    idx = int(np.argmin(np.abs(top - 0.1)))
    if not (0.0 < top[idx] < 1.0):
        idx = len(grid) // 2
    return float(grid[idx]), grid


@log_facts.logged("calculation", log_facts.only("fault_tree"))
def analyse(tree: dict, resolve_model=None, t: Optional[float] = None, t_max: Optional[float] = None,
            *, simulate: bool = False, seed: Optional[int] = None) -> dict:
    """The top event, gates, minimal cut sets and importance of a stored tree.

    With any time-based event, evaluated at ``t`` (default: where the top
    event probability is about 10%), with the top event over time in
    ``curve``; with only fixed probabilities, ``kind`` is ``probability`` and
    time doesn't enter. Raises :class:`FaultTreeError` /
    :class:`AnalysisError` with a fixable message.

    A tree whose dynamic gates share basic events can only be simulated:
    with ``simulate`` (the caller has Pro) it is, seeded by ``seed`` (a new
    one when None), and ``method`` is ``simulation`` with the 90% range in
    ``top_event_range`` and the runs and seed in ``simulation``; without it,
    :class:`NeedsSimulation`."""
    if t is None and tree.get("evaluate_at") is not None:
        t = tree["evaluate_at"]  # the time saved with the tree
    if t is not None:
        try:
            t = float(t)
        except (TypeError, ValueError):
            raise FaultTreeError("The time must be a number.") from None
        if not (math.isfinite(t) and t > 0):
            raise FaultTreeError("The time must be a positive number.")
    # Events fitted in another unit of the tree's kind (days in an hours tree), converted first.
    tree, conversions = convert_units(tree)
    engine, gate_info, event_info = build_engine_tree(tree, resolve_model)
    logic = "dynamic" if engine.is_dynamic else ("coherent" if engine.is_coherent else "non_coherent")
    timed = bool(_lifetime(engine))
    sim = None
    if logic == "dynamic":
        try:
            _require_integrable(engine, timed)
        except NeedsSimulation:
            if not (simulate and timed):
                raise
            sim = {"seed": new_seed() if seed is None else _seed(seed)}
    curve = None
    t_default = None
    if timed:
        t_default, grid = _default_time(engine, t_max, sim)
        t_eval = t if t is not None else t_default
        if sim is not None:
            top, low, high = _sim_curve(engine, grid, sim)
        else:
            top = _top_curve(engine, grid)
        curve = {"t": [ra._f(x) for x in grid], "probability": [ra._f(x) for x in top]}
        if sim is not None:
            curve["low"], curve["high"] = [ra._f(x) for x in low], [ra._f(x) for x in high]
    else:
        t_eval = 1.0  # no event depends on time
    if logic == "coherent":
        out = rft._payload(engine, gate_info, event_info, t_eval, "reliability")
    else:
        out = _logic_payload(engine, gate_info, event_info, t_eval, logic, sim)
    out["logic"] = logic
    # How the numbers are found: exact (closed forms and the decision diagram of what repeated events
    # tie together), exact from the decision diagram (NOT gates), numerical integration of each
    # dynamic gate over its inputs' distributions (to about 1e-9 in probability), or a simulation of
    # the parts of the tree holding dynamic gates that share events.
    out["method"] = ("simulation" if sim is not None else
                     {"coherent": "exact", "non_coherent": "exact_bdd", "dynamic": "integration"}[logic])
    if sim is not None:
        from backend.levels import LEVEL

        out["top_event_range"] = {"low": out.pop("_range_low"), "high": out.pop("_range_high"),
                                  "level": LEVEL, "sides": "two"}
        out["simulation"] = {"seed": sim["seed"], "samples": SIM_BATCHES * SIM_BATCH_SAMPLES,
                             "batches": SIM_BATCHES}
    # The gates by the tree's own ids too (the payload codes them TOP, G1, …).
    code_of = rft._display_names(engine)
    node_of = {code: nid for nid, code in code_of.items()}
    by_id = {n["id"]: n for n in tree["nodes"]}
    for g in out["gates"]:
        g["node_id"] = node_of.get(g["id"])
        g["gate"] = by_id[g["node_id"]]["gate"] if g["node_id"] in by_id else g["kind"]
    for e in out["events"]:
        n = by_id.get(e["id"], {})
        e["source"] = "probability" if n.get("probability") is not None else "model"
        e["placeholder"] = bool(n.get("placeholder"))
    out["kind"] = "reliability" if timed else "probability"
    out["t"] = t_eval if timed else None
    out["t_default"] = t_default
    out["curve"] = curve
    out["unit"] = tree.get("unit") or ""
    if conversions:
        out["unit_conversions"] = conversions
    notes = []
    placeholders = placeholder_labels(tree)
    if placeholders:
        notes.append(f"Placeholder (guessed) data on {_names(placeholders)}: these results are illustrative "
                     "until the guesses are replaced.")
    out["placeholders"] = placeholders
    notes.extend(vote_notes(tree))
    out["notes"] = notes
    return out


def _require_integrable(engine, timed: bool) -> None:
    """A :class:`FaultTreeError` unless every dynamic gate can be integrated
    exactly: each an independent part of the tree, its inputs sharing nothing
    with the rest. Where they share, :class:`NeedsSimulation`: RePyability
    simulates them, for Pro users (:func:`analyse` with ``simulate``)."""
    probe = float(ra._time_grid(_lifetime(engine), None)[-1]) if timed else None
    try:
        with np.errstate(all="ignore"):
            engine.top_event_probability(probe)
    except NotImplementedError:
        raise NeedsSimulation(
            "The dynamic gates here share basic events with the rest of the tree (or with each other), so they "
            "can't be worked out exactly: only a simulation can. Reliafy works out a dynamic gate exactly, by "
            "numerical integration, where nothing below it is used elsewhere in the tree; give each PAND, SPARE "
            "or SEQ gate inputs of its own for an exact answer.") from None


def _gate_probabilities(engine, t: float, sim: Optional[dict] = None) -> dict:
    """Each gate's probability of occurring by ``t``: the gate's own subtree
    evaluated as a tree (exact; dynamic gates integrated as the whole tree's
    are, or simulated with ``sim`` where they share events). None where a
    subtree can't be worked out on its own."""
    from repyability import FaultTree

    gates = engine.gates
    out: dict = {}
    for g in gates:
        sub_gates, sub_events, stack = {}, {}, [g]
        while stack:
            x = stack.pop()
            if x in sub_gates or x in sub_events:
                continue
            if x in gates:
                sub_gates[x] = gates[x]
                stack.extend(gates[x][-1])
            else:
                sub_events[x] = engine.events[x]
        try:
            with np.errstate(all="ignore"):
                sub = FaultTree(sub_gates, sub_events, top=g)
        except (ValueError, NotImplementedError):
            out[g] = None
            continue
        try:
            with np.errstate(all="ignore"):
                out[g] = float(np.atleast_1d(sub.top_event_probability(None if sub.is_fixed else t))[0])
        except NotImplementedError:
            out[g] = float(_sim_curve(sub, [t], sim)[0][0]) if sim is not None else None
        except ValueError:
            out[g] = None
    return out


def _logic_payload(engine, gate_info: dict, event_info: dict, t: float, logic: str,
                   sim: Optional[dict] = None) -> dict:
    """The result for a tree with NOT gates (``non_coherent``) or dynamic
    gates (``dynamic``), in the shape of the coherent payload
    (``rbd_fault_tree._payload``):

    * with NOT gates the cut sets are the **prime implicants**: the smallest
      combinations of events occurring and of events *not* occurring that
      make the top event occur (``not_occurred`` on each row), and the
      importance is Birnbaum's (it can be negative here: an event occurring
      can make the top event less likely) with the top event given each
      event occurred and not. Fussell–Vesely, criticality, RAW and RRW assume
      a coherent tree and aren't given;
    * with dynamic gates the order of failures matters, so there are no cut
      sets and no importance measures (``basis`` ``none``); with ``sim`` the
      top event is simulated, its 90% range in ``_range_low`` /
      ``_range_high`` for :func:`analyse` to state."""
    q = rft._event_probabilities(engine, t)
    gate_p = _gate_probabilities(engine, t, sim)
    span: dict = {}
    if sim is not None:
        mean, low, high = _sim_curve(engine, [t], sim)
        top_p = float(mean[0])
        gate_p[engine.top] = top_p
        span = {"_range_low": ra._f(low[0]), "_range_high": ra._f(high[0])}
    else:
        with np.errstate(all="ignore"):
            top_p = float(np.atleast_1d(engine.top_event_probability(None if engine.is_fixed else t))[0])
    codes = rft._display_names(engine)
    gates = engine.gates
    uses: dict = {}
    for spec in gates.values():
        for x in spec[-1]:
            uses[x] = uses.get(x, 0) + 1
    order = list(codes)
    seen_events: list = []
    for g in order:
        for x in gates[g][-1]:
            if x in engine.events and x not in seen_events:
                seen_events.append(x)

    importance: dict = {e: {} for e in engine.events}
    listed: list[dict] = []
    count = None
    if logic == "non_coherent":
        with np.errstate(all="ignore"):
            cond = engine.conditional_probabilities(None if engine.is_fixed else t)
        for e in engine.events:
            o = float(np.atleast_1d(cond.given_occurred[e])[0])
            n = float(np.atleast_1d(cond.given_not_occurred[e])[0])
            importance[e] = {"birnbaum": ra._f(o - n), "given_occurred": ra._f(o), "given_not_occurred": ra._f(n)}
        implicants = engine.prime_implicants()
        count = len(implicants)
        rows = []
        for imp in implicants:
            p = float(np.prod([q[e] for e in imp.occurred]) * np.prod([1.0 - q[e] for e in imp.not_occurred]))
            rows.append((imp, p))
        rows.sort(key=lambda r: (-r[1], len(r[0].occurred) + len(r[0].not_occurred),
                                 sorted(map(str, r[0].occurred)), sorted(map(str, r[0].not_occurred))))
        for imp, p in rows[:rft._LISTED_CUT_SETS]:
            listed.append({
                "events": sorted(imp.occurred, key=lambda e: (-q[e], str(e))),
                "not_occurred": sorted(imp.not_occurred, key=str),
                "order": len(imp.occurred) + len(imp.not_occurred),
                "probability": ra._f(p),
                "share": ra._f(p / top_p) if top_p > 0 else None,
            })

    def gate_row(g) -> dict:
        spec = gates[g]
        kind = spec[0]
        info = gate_info.get(g, {})
        row = {
            "id": codes[g],
            "kind": kind,
            "k": spec[1] if kind == "vote" else (1 if kind in ("or", "not") else len(spec[-1])),
            "inputs": [{"kind": "gate", "id": codes[x]} if x in gates else {"kind": "event", "id": x}
                       for x in spec[-1]],
            "probability": ra._f(gate_p[g]) if gate_p.get(g) is not None else None,
            "repeated": uses.get(g, 0) > 1,
        }
        if kind == "spare":
            row["dormancy"] = float(spec[1]) if len(spec) == 3 else 0.0
        for key in ("label", "role"):
            if key in info:
                row[key] = info[key]
        return row

    def event_row(e) -> dict:
        info = event_info.get(e, {})
        return {"id": e, "label": info.get("label", e), "path": info.get("path", []),
                "node_type": info.get("node_type"), "probability": ra._f(q[e]),
                "repeated": uses.get(e, 0) > 1, "importance": importance[e]}

    return {
        "kind": "reliability",
        "t": t,
        "top": "TOP",
        "top_event_probability": ra._f(top_p),
        "gates": [gate_row(g) for g in order],
        "events": [event_row(e) for e in seen_events],
        "cut_sets": {
            "listed": listed,
            "count": count,
            "complete": logic == "non_coherent" and count is not None and count <= rft._LISTED_CUT_SETS,
            # prime_implicants (NOT gates) | none (dynamic gates: the order of failures matters)
            "basis": "prime_implicants" if logic == "non_coherent" else "none",
            "max_order": None,
            "probability_sum": None,
        },
        "common_cause": [],
        "n_gates": len(gates),
        "n_events": len(engine.events),
        "repyability_version": ra._repyability_version(),
        **span,
    }


def vote_notes(tree: dict) -> list[str]:
    """Vote gates that are likely set wrong, in words: a vote of 1 is an OR
    gate (any one input sets it off) — what switching a gate to Vote once
    left behind, so each pump counted as a single point of failure."""
    out = []
    for n in tree.get("nodes") or []:
        if n.get("type") == "gate" and n.get("gate") == "vote" and n.get("k") == 1 \
                and len(n.get("inputs") or []) > 1:
            size = len(n["inputs"])
            out.append(f"Vote gate “{n['label']}” is 1 of {size}: that's an OR gate, so any one of its inputs "
                       f"sets it off. Set k (e.g. 2 of {size}) if more must occur.")
    return out


def analyse_for_owner(db, tree: dict, owner_id, t: Optional[float] = None, t_max: Optional[float] = None,
                      *, simulate: bool = False, seed: Optional[int] = None) -> dict:
    """:func:`analyse` with saved models resolved in the caller's scope, as an RBD's are."""
    from backend.services import models as models_service

    def resolve_model(model_id: str) -> dict | None:
        return models_service.get_live_model(db, model_id, owner_id)

    return analyse(tree, resolve_model=resolve_model, t=t, t_max=t_max, simulate=simulate, seed=seed)


# ---------------------------------------------------------------------------
# To and from the importers' gate tree, the RBD and Open-PSA
# ---------------------------------------------------------------------------


def _spare_standby(n: dict, by_id: dict, parents: dict) -> dict:
    """A SPARE gate as an RBD standby block's data, where the conversion is
    exact: its primary and spares are basic events with life models, used
    nowhere else in the tree. Otherwise a :class:`FaultTreeError` saying why.

    The gate's ``dormancy`` is the block's (0 cold, 1 hot, between warm: an
    idle spare fails at that fraction of its running rate), both being
    RePyability's; spares are switched in in the gate's order and always
    start, as the gate assumes."""
    from backend.services.rbd_import import fault_tree as ftmod
    from backend.services.rbd_standby import MAX_OWN_UNITS

    where = f"SPARE gate “{n['label']}”"
    units = [by_id[x] for x in n["inputs"]]
    if units[0]["type"] != "event":
        raise FaultTreeError(
            f"{where} has a gate (“{units[0]['label']}”) as its primary. An RBD standby block's units are single "
            "blocks, so this tree can't be drawn as an RBD exactly. Analyse the tree here instead.")
    shared = [u["label"] for u in units if parents.get(u["id"], 0) > 1]
    if shared:
        raise FaultTreeError(
            f"{where}: {_names(shared)} {'are' if len(shared) > 1 else 'is'} also used under another gate. A "
            "standby block's units can't be shared with the rest of the diagram, so this tree can't be drawn as "
            "an RBD exactly. Analyse the tree here instead.")
    fixed = [u["label"] for u in units if u.get("probability") is not None]
    if fixed:
        raise FaultTreeError(
            f"{where}: {_names(fixed)} {'have' if len(fixed) > 1 else 'has'} a fixed probability. A standby block "
            "needs each unit's failure distribution (e.g. a failure rate), so this tree can't be drawn as an RBD "
            "exactly.")
    models = []
    for u in units:
        model = dict(u["model"])
        if u.get("placeholder"):
            model["placeholder"] = True
        models.append(model)
    primary, spares = models[0], models[1:]
    pkey = ftmod.model_key(primary)
    spare_keys = {ftmod.model_key(m) for m in spares}
    if len(spare_keys) > 1 and len(units) > MAX_OWN_UNITS:
        raise FaultTreeError(
            f"{where} has spares with different models and {len(units)} units. A standby block gives units "
            f"their own models only up to {MAX_OWN_UNITS}, so this tree can't be drawn as an RBD exactly.")
    dormancy = float(n.get("dormancy") or 0.0)
    data: dict[str, Any] = {"type": "standby", "model": primary, "spares": len(spares),
                            "cold": dormancy == 0.0, "dormancy": dormancy}
    if len(spare_keys) > 1:
        data["spareModels"] = [None if ftmod.model_key(m) == pkey else m for m in spares]
    elif ftmod.model_key(spares[0]) != pkey:
        data["standbyModel"] = spares[0]
    return data


def to_import_tree(tree: dict) -> tuple[ft.FaultTree, list[str]]:
    """The importers' ``FaultTree`` (Leaf / Gate) for a stored tree, and the
    labels of fixed-probability events (an RBD block has no fixed-probability
    model, so they become blocks without one, as an import makes them).

    A SPARE gate becomes one standby block (:func:`_spare_standby`) where
    that is exact, and is refused otherwise; NOT, PAND and SEQ gates have no
    block-diagram form."""
    check_complete(tree)
    other = sorted({GATE_NAMES[n["gate"]] for n in tree["nodes"]
                    if n["type"] == "gate" and n["gate"] not in STATIC_KINDS + ("spare",)})
    if other:
        raise FaultTreeError(
            f"An RBD is made from OR, AND and vote gates, and SPARE gates as standby blocks; this tree has "
            f"{' and '.join(other)} gates, which a block diagram can't draw. Analyse the tree here instead.")
    by_id = {n["id"]: n for n in tree["nodes"]}
    parents: dict[str, int] = {}
    for n in tree["nodes"]:
        for x in n.get("inputs") or []:
            parents[x] = parents.get(x, 0) + 1
    in_standby: set[str] = set()
    nodes: dict[str, ft.Node] = {}
    for n in tree["nodes"]:
        if n["type"] == "gate" and n["gate"] == "spare":
            nodes[n["id"]] = ft.Leaf(n["id"], _spare_standby(n, by_id, parents), label=n["label"])
            in_standby.update(n["inputs"])
    fixed: list[str] = []
    for n in tree["nodes"]:
        if n["id"] in nodes or n["id"] in in_standby:
            continue
        if n["type"] == "gate":
            op = {"or": "or", "and": "and", "vote": "atleast"}[n["gate"]]
            nodes[n["id"]] = ft.Gate(n["id"], op, list(n["inputs"]), k=n.get("k"), label=n["label"])
        elif n.get("probability") is not None:
            p = float(n["probability"])
            if p in (0.0, 1.0):
                nodes[n["id"]] = ft.Leaf(n["id"], constant=p == 1.0, label=n["label"])
            else:
                fixed.append(n["label"])
                nodes[n["id"]] = ft.Leaf(n["id"], {"type": "component"}, label=n["label"])
        else:
            model = dict(n["model"])
            if n.get("placeholder"):
                model["placeholder"] = True
            nodes[n["id"]] = ft.Leaf(n["id"], {"type": "component", "model": model}, label=n["label"])
    return ft.FaultTree(nodes, tree["top"]), fixed


_FAILURE_TAIL = re.compile(r"\s+(?:fails|failed|failure|faults?|is failed|has failed)\s*$", re.IGNORECASE)
_FAILURE_HEAD = re.compile(r"^\s*failure\s+of\s+(?:the\s+)?", re.IGNORECASE)


def block_name(label: str) -> str:
    """An RBD block's name from a basic event's: the failure words dropped
    ("Dosing pump fails" → "Dosing pump", "Failure of the UV reactor" → "UV
    reactor"), since a block is the part that works. Anything else, or a name
    that would end up empty, is kept as it is."""
    text = str(label or "")
    out = _FAILURE_TAIL.sub("", _FAILURE_HEAD.sub("", text)).strip()
    if not out:
        return text
    return out[0].upper() + out[1:] if _FAILURE_HEAD.match(text) else out


def to_rbd_graph(tree: dict, resolve_saved_model=None) -> tuple[dict, list[str]]:
    """The RBD for a stored tree, by the importers' conversion (OR → series,
    AND → parallel, k of n failed → n − k + 1 of n working), in the builder's
    saved shape: ``(graph, notes)``."""
    from backend.services import rbd_graph
    from backend.services.rbd_import.types import RbdImportError

    imported, fixed = to_import_tree(tree)
    try:
        compact, notes = ft.to_graph(imported, unit=tree.get("unit") or "")
    except RbdImportError as exc:
        raise FaultTreeError(str(exc)) from None
    # A basic event names a failure ("Dosing pump fails"); its block is the thing that works.
    for node in compact.get("nodes") or []:
        if node.get("type") not in ("input", "output", "knode") and node.get("label"):
            node["label"] = block_name(node["label"])
    if fixed:
        notes.append(
            f"{_names(fixed)} {'have' if len(fixed) > 1 else 'has'} a fixed probability, which an RBD block "
            f"can't hold: {'they are blocks' if len(fixed) > 1 else 'it is a block'} WITHOUT a non-repairable "
            "model — set one (e.g. a failure rate) before analysing the RBD. Nothing was assumed.")
    try:
        graph = rbd_graph.normalize_graph(compact, resolve_saved_model=resolve_saved_model)
    except rbd_graph.GraphError as exc:
        raise FaultTreeError(f"The RBD couldn't be built: {exc}") from None
    return graph, notes


def from_imported(tree: ft.FaultTree, fixed: Optional[dict] = None, unit: str = "") -> tuple[dict, list[str]]:
    """A stored tree from an importer's gate tree (Open-PSA, Galileo):
    ``(tree, notes)``. Raises :class:`FaultTreeError` for what a fault tree
    here can't hold. A Galileo file read for a fault tree keeps its dynamic
    gates as gates (``pand``, ``seq``, ``spare`` with its ``dormancy``: see
    :func:`backend.services.rbd_import.galileo.parse`); read for an RBD, a
    spare gate is a standby block, refused here."""
    fixed = fixed or {}
    notes: list[str] = []
    ids: dict[str, str] = {}
    used: set[str] = set()

    def new_id(name: str) -> str:
        if name in ids:
            return ids[name]
        slug = re.sub(r"[^A-Za-z0-9_.:-]+", "_", name).strip("_")[:56] or "node"
        nid, i = slug, 2
        while nid in used:
            nid = f"{slug}_{i}"
            i += 1
        used.add(nid)
        ids[name] = nid
        return nid

    out: list[dict] = []
    reached: set[str] = set()
    stack = [tree.top]
    order: list[str] = []
    while stack:
        name = stack.pop()
        if name in reached:
            continue
        reached.add(name)
        order.append(name)
        node = tree.nodes.get(name)
        if isinstance(node, ft.Gate):
            stack.extend(reversed(node.children))
    dropped_repair = []
    for name in order:
        node = tree.nodes[name]
        label = (node.label or name)[:MAX_LABEL]
        if isinstance(node, ft.Gate):
            gate = {"or": "or", "and": "and", "atleast": "vote"}.get(node.op, node.op)
            row = {"id": new_id(name), "type": "gate", "gate": gate, "label": label,
                   "inputs": [new_id(c) for c in node.children]}
            if gate == "vote":
                row["k"] = int(node.k or 1)
            if gate == "spare":
                row["dormancy"] = float(node.dormancy or 0.0)
            out.append(row)
            continue
        row = {"id": new_id(name), "type": "event", "label": label}
        if node.constant is not None:
            row["probability"] = 1.0 if node.constant else 0.0
        elif name in fixed:
            row["probability"] = float(fixed[name])
        else:
            block = node.node or {}
            if block.get("type", "component") != "component":
                raise FaultTreeError(
                    f"“{label}” is a standby block, which a fault tree here has no basic event for. Import the "
                    "file as a fault tree (its spare gates stay SPARE gates) or as an RBD.")
            if block.get("repair"):
                dropped_repair.append(label)
            if block.get("model"):
                row["model"] = block["model"]
        out.append(row)
    if dropped_repair:
        notes.append(f"Repair data on {_names(dropped_repair)} was left out: a fault tree here works over "
                     "time to failure (and fixed probabilities), not repair.")
    if len(out) > MAX_NODES:
        raise FaultTreeError(
            f"The tree has {len(out)} gates and basic events — more than the {MAX_NODES} a fault tree holds. "
            "Import it as an RBD instead.")
    return {"unit": unit or "", "top": ids[tree.top], "nodes": out}, notes


def _param(model: dict, name: str) -> Optional[float]:
    for p in model.get("params") or []:
        if p.get("name") == name:
            try:
                return float(p.get("value"))
            except (TypeError, ValueError):
                return None
    return None


def to_openpsa(name: str, tree: dict, resolve_model=None, t: Optional[float] = None) -> tuple[str, list[str]]:
    """The tree as Open-PSA Model Exchange Format XML: ``(xml, notes)``.

    Exponential and Weibull events keep their models (over the system mission
    time); a fixed probability is a number. Any other model has no Open-PSA
    form, so it is written as its probability at ``t`` (the analysis time)
    and listed in ``notes`` and in a comment in the file."""
    check_complete(tree)
    # The file states one time unit, so every event's model is written in it.
    tree, conversions = convert_units(tree)
    notes: list[str] = [c["note"] for c in conversions]
    dynamic = sorted({GATE_NAMES[n["gate"]] for n in tree["nodes"]
                      if n["type"] == "gate" and n["gate"] in DYNAMIC_KINDS})
    if dynamic:
        raise FaultTreeError(
            f"Open-PSA has no dynamic gates, so a tree with {' and '.join(dynamic)} gates can't be written as "
            "Open-PSA.")
    by_id = {n["id"]: n for n in tree["nodes"]}
    gates, events = [], []
    approximated = []
    ref = (lambda x: f'<gate name={quoteattr(x)}/>' if by_id[x]["type"] == "gate"
           else f'<basic-event name={quoteattr(x)}/>')
    for n in tree["nodes"]:
        label = f"\n      <label>{escape(n['label'])}</label>" if n["label"] != n["id"] else ""
        if n["type"] == "gate":
            kids = "".join(f"\n        {ref(x)}" for x in n["inputs"])
            head = {"or": "<or>", "and": "<and>", "not": "<not>", "vote": f'<atleast min="{n.get("k")}">'}[n["gate"]]
            tail = {"or": "</or>", "and": "</and>", "not": "</not>", "vote": "</atleast>"}[n["gate"]]
            gates.append(f'    <define-gate name={quoteattr(n["id"])}>{label}\n      {head}{kids}\n      {tail}\n'
                         "    </define-gate>")
            continue
        if n.get("probability") is not None:
            expr = f'<float value="{float(n["probability"])!r}"/>'
        else:
            model = n["model"]
            dist = model.get("distribution_id")
            rate, alpha, beta = _param(model, "failure_rate"), _param(model, "alpha"), _param(model, "beta")
            if dist == "exponential" and rate is not None and not model.get("extras"):
                expr = f'<exponential><float value="{rate!r}"/><system-mission-time/></exponential>'
            elif dist == "weibull" and alpha is not None and beta is not None and not model.get("extras"):
                expr = (f'<Weibull><float value="{alpha!r}"/><float value="{beta!r}"/><float value="0.0"/>'
                        "<system-mission-time/></Weibull>")
            else:
                if t is None:
                    raise FaultTreeError(
                        f"“{n['label']}” uses a model Open-PSA can't express; give a time to export its "
                        "probability at.")
                m = ra._build_distribution(model, n["label"], resolve_model)
                q = float(np.atleast_1d(np.asarray(m.ff(np.array([t])), dtype=float))[0])
                expr = f'<float value="{q!r}"/>'
                approximated.append(n["label"])
        events.append(f'    <define-basic-event name={quoteattr(n["id"])}>{label}\n      {expr}\n'
                      "    </define-basic-event>")
    if approximated:
        notes.append(f"{_names(approximated)} {'use models' if len(approximated) > 1 else 'uses a model'} Open-PSA "
                     f"can't express, so {'their probabilities' if len(approximated) > 1 else 'its probability'} "
                     f"at t = {t:g} {tree.get('unit') or ''} {'are' if len(approximated) > 1 else 'is'} written "
                     "as fixed numbers.".replace("  ", " "))
    unit = tree.get("unit") or ""
    comment = ""
    if unit or notes:
        lines = ([f"Time unit: {unit}."] if unit else []) + notes
        comment = "\n<!-- " + " ".join(lines).replace("--", "-") + " -->"
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>' + comment + "\n"
        "<opsa-mef>\n"
        f"  <define-fault-tree name={quoteattr(name or 'Fault tree')}>\n"
        + "\n".join(gates + events) + "\n"
        "  </define-fault-tree>\n"
        "</opsa-mef>\n"
    )
    return xml, notes


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------


class FaultTreeNotFound(KeyError):
    """Raised when a fault tree id is unknown (or not the caller's)."""


def _from(doc: dict | None) -> Optional[FaultTreeDoc]:
    from backend.db import from_doc

    return from_doc(FaultTreeDoc, doc)


def save_tree(db, name: str, tree: dict, owner_id: str, tree_id: str | None = None,
              expected_updated_at: str | None = None) -> FaultTreeDoc:
    """Create a tree, or update one ``owner_id`` owns (``tree_id``), with an
    optimistic check on ``expected_updated_at`` as RBDs have."""
    from backend.db import to_doc

    name = (name or "").strip()[:200] or "Untitled fault tree"
    existing = db.fault_trees.find_one({"_id": tree_id, "owner_id": owner_id}) if tree_id else None
    if existing is not None:
        query = {"_id": tree_id, "owner_id": owner_id}
        if expected_updated_at and existing.get("updated_at") is not None:
            if not access.timestamps_match(existing["updated_at"], expected_updated_at):
                raise access.EditConflict()
            query["updated_at"] = existing["updated_at"]
        doc = _from(existing)
        doc.name, doc.tree = name, tree
        doc.updated_at = access.next_updated_at(existing.get("updated_at"))
        result = db.fault_trees.update_one(
            query, {"$set": {"name": name, "tree": tree, "updated_at": doc.updated_at}})
        if result.matched_count == 0:
            raise access.EditConflict()
        return doc
    doc = FaultTreeDoc(id=uuid.uuid4().hex, name=name, owner_id=owner_id, tree=tree)
    db.fault_trees.insert_one(to_doc(doc))
    return doc


def list_trees(db, owner_id, hidden=frozenset()) -> list[FaultTreeDoc]:
    """The owner's trees plus the shared samples, newest first, minus hidden samples."""
    return [
        _from(d) for d in db.fault_trees.find({"owner_id": {"$in": access.owner_in(owner_id)}}).sort("created_at", -1)
        if d["_id"] not in hidden
    ]


def get_tree(db, tree_id: str, owner_id) -> Optional[FaultTreeDoc]:
    return _from(db.fault_trees.find_one({"_id": tree_id, "owner_id": {"$in": access.owner_in(owner_id)}}))


def rename_tree(db, tree_id: str, name: str, owner_id: str) -> FaultTreeDoc:
    doc = get_tree(db, tree_id, owner_id)
    if doc is None or doc.owner_id != owner_id:
        raise FaultTreeNotFound(tree_id)
    doc.name = (name or "").strip()[:200] or doc.name
    doc.updated_at = access.next_updated_at(doc.updated_at)
    db.fault_trees.update_one({"_id": tree_id, "owner_id": owner_id},
                              {"$set": {"name": doc.name, "updated_at": doc.updated_at}})
    return doc


def link_rbd(db, tree_id: str, rbd_id: str, owner_id: str) -> None:
    db.fault_trees.update_one({"_id": tree_id, "owner_id": owner_id}, {"$set": {"rbd_id": rbd_id}})


def delete_tree(db, tree_id: str, owner_id: str) -> None:
    if db.fault_trees.delete_one({"_id": tree_id, "owner_id": owner_id}).deleted_count == 0:
        raise FaultTreeNotFound(tree_id)


def counts(tree: dict) -> dict:
    nodes = tree.get("nodes") or []
    return {"n_gates": sum(1 for n in nodes if n.get("type") == "gate"),
            "n_events": sum(1 for n in nodes if n.get("type") == "event")}
