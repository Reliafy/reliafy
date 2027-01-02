"""The fault tree of a builder RBD: a read-only view of its failure logic (#101).

A fault tree and an RBD describe one system from opposite sides — the diagram
says when it works, the tree when it fails. RePyability 0.9's
``FaultTree.from_rbd`` turns a diagram into its tree: a series block becomes
an OR gate, a parallel block an AND gate, a k-of-n block a VOTE gate on the
failures that defeat it, and a part that isn't series-parallel (a bridge) an
OR gate over its minimal cut sets. Perfect junctions (k-of-n voting nodes)
drop out.

The diagram is built exactly as the calculator builds it
(``rbd_analysis._build_rbd``), so every block keeps the non-repairable model the
calculator uses, and the top event probability is the calculator's
unreliability ``1 - R(t)``. On top of ``from_rbd``:

* a **sub-system** block is developed into its own gates (under a gate named
  after the block), rather than left as one opaque event;
* a **Series or Parallel (n identical)** block is developed into its n units,
  one event each, under an OR gate (series: the first unit to fail fails it)
  or an AND gate (parallel: all must fail), named after the block. The gate's
  probability is the block's own (the units are independent and identical),
  so the top event doesn't change; the tree only shows what the block holds;
* a **common-cause** (beta-factor) group becomes the textbook construction —
  each member fails independently OR by the group's shared cause, one event
  feeding every member's gate — which is exactly how RePyability evaluates the
  group in the diagram: on the rate basis (Reliafy's lifetime default, #210)
  the events have not occurred by ``t`` with ``R(t) ** (1 - beta)`` and
  ``R(t) ** beta``; on the probability basis they occur with ``(1 - beta) Q``
  and ``beta Q``. RePyability 0.12's ``FaultTree(ccf_groups=...)`` (#229)
  keeps the members as the basic events and folds the shared cause into the
  cut sets' probabilities; the explicit shared event gives the same top event
  and importance, and shows the shared cause as a cut set of its own, as PRA
  codes list it (the tests check the two agree). ``common_cause`` in the
  result sums up each group: the shared cause's probability and the share of
  the top event carried by the cut sets holding it;
* blocks **pinned** working/failed become events that never / always occur;
* a **repairable** diagram gets the same tree over the blocks' steady-state
  unavailabilities. Its top event is the diagram's exact long-run
  unavailability from RePyability (``mean_unavailability``), with its
  common-cause groups where the long-run chain takes them: for a safety
  function, the PFDavg the Calculator shows. Multiplying the blocks' long-run
  averages up the tree isn't that: blocks proof-tested together are down
  together more often than independent ones (a 1oo2 pair averages about
  ``(lambda T) ** 2 / 3``, not ``(lambda T / 2) ** 2``), so each gate is the
  exact long-run average of its part where RePyability can hold the rest of
  the diagram working or failed around it, and has no figure where it can't
  (next to a common-cause group's members). The importance measures are then
  RePyability's own for the diagram, as the Calculator lists them.
"""

from __future__ import annotations

import heapq
import logging
from itertools import combinations
from math import comb
from typing import Any, Callable, Optional

import numpy as np

from backend.optional import noted
from backend.services import rbd_analysis as ra
from backend.services import rbd_one_shot, repy_compat
from backend.services.rbd_analysis import AnalysisError
from backend.warn_capture import ignore_warnings
from repyability import FaultTree
from repyability.rbd.ccf import VALIDITY as CCF_VALIDITY
from repyability.rbd.helper_classes import PerfectReliability
from repyability.rbd.non_repairable_rbd import NonRepairableRBD

logger = logging.getLogger(__name__)

# Cut sets listed in the result, most likely first; the count is always given.
_LISTED_CUT_SETS = 100
# Gates beyond which a tree is too big to be worth drawing (a large core that
# isn't series-parallel becomes one AND gate per cut set).
_MAX_GATES = 3000


class _Share(repy_compat.OwnLife):
    """A fixed share of a model's failure: the two halves of a beta-factor
    group member — its independent part and the shared cause — as FaultTree
    events (anything with ``sf``/``ff``).

    On the rate basis (#210, Reliafy's lifetime default) the share is of the
    model's failure *rate*: the event has not occurred by ``t`` with
    ``R(t) ** fraction``, so the independent part (``1 - beta``) and the
    shared cause (``beta``) are independent events whose OR is the member's
    own ``1 - R(t)``. On the probability basis it is of the probability,
    ``fraction * Q(t)``."""

    def __init__(self, model, fraction: float, name: str, basis: str = "probability"):
        self.model = model
        self.fraction = float(fraction)
        self.basis = basis
        self.dist = ra._DistName(name)

    def _q(self, x) -> np.ndarray:
        if hasattr(self.model, "ff"):
            return np.asarray(self.model.ff(x), dtype=float)
        return 1.0 - np.asarray(self.model.sf(x), dtype=float)

    def ff(self, x) -> np.ndarray:
        x = np.asarray(x, dtype=float)
        q = self._q(x)
        if self.basis == "rate":
            # 1 - R ** fraction, from log1p(-Q) so a small Q keeps its precision.
            with np.errstate(divide="ignore", invalid="ignore"):
                return -np.expm1(self.fraction * np.log1p(-np.clip(q, 0.0, 1.0)))
        return self.fraction * q

    def sf(self, x) -> np.ndarray:
        return 1.0 - self.ff(x)


class _Builder:
    """Accumulates one flat FaultTree from a diagram and its sub-systems.

    Names are strings: a top-level block's event is its builder node id, a
    block inside sub-system ``s`` is ``"s/<id>"`` (nested further as needed),
    and gates are ``"<prefix>#<name>"``, so nothing collides."""

    def __init__(self, resolve_subsystem, resolve_model, covariates):
        self.resolve_subsystem = resolve_subsystem
        self.resolve_model = resolve_model
        self.covariates = covariates
        self.gates: dict[str, tuple] = {}
        self.events: dict[str, Any] = {}
        self.gate_info: dict[str, dict] = {}
        self.event_info: dict[str, dict] = {}

    def add(self, tree: FaultTree, prefix: str, events: dict, info: dict) -> str:
        """Graft ``tree`` in under ``prefix``: its events are replaced by
        ``events`` (name -> model, or a gate spec to develop the event into a
        gate of the same name). Returns the grafted top gate's name."""
        def name(x) -> str:
            return f"{prefix}{x}" if x in tree.events else f"{prefix}#{x}"

        for g, spec in tree.gates.items():
            self.gates[name(g)] = (*spec[:-1], [name(x) for x in spec[-1]])
        for e in tree.events:
            model = events[e]
            if isinstance(model, tuple):  # developed into a gate
                self.gates[name(e)] = model
            else:
                self.events[name(e)] = model
                self.event_info[name(e)] = info[e]
        return name(tree.top)


def _structure_rbd(rbd: NonRepairableRBD, reliabilities: dict) -> NonRepairableRBD:
    """The diagram rebuilt with other node models and no common-cause groups:
    they're added to the tree afterwards, as explicit shared events (since
    RePyability 0.12 ``from_rbd`` would keep them as ``ccf_groups`` over the
    members instead, with no event of their own to draw or rank)."""
    args = dict(rbd._init_args)
    args["reliabilities"] = reliabilities
    args["ccf_groups"] = None
    return NonRepairableRBD(**args)


def _from_rbd(rbd: NonRepairableRBD, where: str) -> FaultTree:
    try:
        return FaultTree.from_rbd(rbd)
    except ValueError as exc:
        raise AnalysisError(
            f"{where} can't fail, so it has no fault tree: every route from "
            "input to output needs a block that never fails (or the input "
            "joins the output directly)."
        ) from exc


def _develop(
    b: _Builder,
    graph: dict,
    prefix: str,
    path: list[str],
    visited: set,
    top_level: bool,
) -> str:
    """Add a diagram's tree to ``b`` and return its top gate's name.

    Only the top-level diagram honours pinned blocks — the calculator
    evaluates a sub-system with its own blocks' non-repairable models, so the tree
    does too."""
    rbd, labels, node_types, reliabilities, working, broken, _ = ra._build_rbd(
        graph, b.resolve_subsystem, visited, b.resolve_model, b.covariates
    )
    if not top_level:
        working, broken = set(), set()
    groups = ra._ccf_groups(graph, reliabilities)
    for group in groups:
        if type(group.model).__name__ == "Shocks":
            # Shocks are causes RePyability writes into the structure, which this tree doesn't draw.
            raise AnalysisError(
                "Common-cause group (" + ", ".join(labels.get(m, str(m)) for m in group.members) + ") uses "
                "shocks at a rate, which the fault tree doesn't draw yet: it draws beta-factor groups. Its "
                "reliability, with the shocks, is on the Calculator tab.")
        pinned = [m for m in group.members if m in working or m in broken]
        if pinned:
            raise AnalysisError(
                f"{labels.get(pinned[0], pinned[0])} is pinned working/failed but "
                "belongs to a common-cause group — unpin it, or take it out of the "
                "group, to see the fault tree."
            )

    # A pinned block without a non-repairable model stands in as never-failing, which
    # from_rbd would drop as a junction: give it a model so it stays an event
    # (its probability is fixed to 0 or 1 below).
    structural = dict(rbd._init_args["reliabilities"])
    for n in working | broken:
        if structural.get(n) is PerfectReliability and node_types.get(n) != "knode":
            structural[n] = _Share(PerfectReliability, 1.0, "Pinned")
    where = "This diagram" if top_level else f"Sub-system “{path[-1]}”"
    tree = _from_rbd(_structure_rbd(rbd, structural), where)

    events: dict[Any, Any] = {}
    info: dict[Any, dict] = {}
    for e in tree.events:
        label = labels.get(e, str(e))
        info[e] = {"label": label, "path": list(path), "node_type": node_types.get(e)}
        if e in working or e in broken:
            events[e] = 0.0 if e in working else 1.0
            info[e]["pinned"] = "working" if e in working else "failed"
        else:
            events[e] = reliabilities[e]
        spec = (next((n for n in graph.get("nodes") or [] if n.get("id") == e), {}).get("data") or {}).get("model")
        if node_types.get(e) == "component" and rbd_one_shot.is_one_shot(spec) \
                and e not in working and e not in broken:
            # A one-shot block: a fixed probability over its demands (or a rate when demanded through time).
            info[e]["one_shot"] = rbd_one_shot.words(spec, graph.get("unit"))
            if spec.get("demand_rate") in (None, ""):
                info[e]["fixed_probability"] = True

    # Sub-systems: develop each into its own gates, under a gate that keeps
    # the block's name (so parent gates still point at it). One in a
    # common-cause group stays a single event, split below.
    in_groups = {m for g in groups for m in g.members}
    for e in list(tree.events):
        if node_types.get(e) != "subsystem" or isinstance(events[e], float) or e in in_groups:
            continue
        node = next(n for n in graph.get("nodes") or [] if n.get("id") == e)
        ref = (node.get("data") or {}).get("rbd") or {}
        sub_graph = b.resolve_subsystem(ref["id"]) if b.resolve_subsystem else None
        if sub_graph is None:  # _build_rbd already resolved it; defensive
            raise AnalysisError(f"{labels.get(e, e)}: sub-system not found.")
        sub_prefix = f"{prefix}{e}/"
        sub_top = _develop(
            b, sub_graph, sub_prefix, [*path, labels.get(e, str(e))],
            visited | {ref["id"]}, top_level=False,
        )
        # Take over the sub-tree's top gate under the block's own name.
        events[e] = b.gates.pop(sub_top)
        b.gate_info[f"{prefix}{e}"] = {
            "label": labels.get(e, str(e)), "path": list(path), "role": "subsystem",
        }

    # Series / Parallel (n identical): the block's n units as events of their own under a gate
    # named after it (OR for series, AND for parallel), so the tree shows the AND inside a
    # Parallel ×2 rather than one event. A block pinned working/failed stays one event.
    for e in list(tree.events):
        model = events[e]
        kind = node_types.get(e)
        if kind not in ("series", "parallel") or e in in_groups or not isinstance(model, ra._ReducedModel):
            continue
        n_units = len(model.models)
        if n_units < 2:
            continue
        units = []
        for i, unit in enumerate(model.models, start=1):
            name = f"{prefix}{e}:unit{i}"
            b.events[name] = unit
            b.event_info[name] = {**info[e], "label": f"{info[e]['label']}, unit {i} of {n_units}", "node_type": "unit"}
            units.append(name)
        events[e] = ("or" if kind == "series" else "and", units)
        b.gate_info[f"{prefix}{e}"] = {
            "label": info[e]["label"], "path": list(path), "role": "n_identical", "arrangement": kind,
        }

    # Common cause: each member fails independently OR by the shared cause.
    for i, group in enumerate(groups, start=1):
        members = [m for m in group.members if m in tree.events]
        if not members:
            continue
        if not hasattr(group.model, "beta"):
            # A multiple Greek letter group (#84) has a shared cause per set of
            # members, which this tree's one shared event per group can't draw.
            kind = {"AlphaFactor": "alpha factors", "Shocks": "shocks at a rate"}.get(
                type(group.model).__name__, "the multiple Greek letter model")
            raise AnalysisError(
                "Common-cause group (" + ", ".join(labels.get(m, str(m)) for m in members) + f") uses {kind}, "
                "which the fault tree doesn't draw yet: it draws beta-factor groups. Its "
                "reliability, with the group, is on the Calculator tab.")
        beta, basis = group.model.beta, group.model.basis
        shared = f"{prefix}ccf:{i}"
        b.events[shared] = _Share(reliabilities[members[0]], beta, "CommonCause", basis)
        b.event_info[shared] = {
            "label": "Common cause: " + ", ".join(labels.get(m, str(m)) for m in members),
            "path": list(path), "node_type": "ccf", "beta": beta, "basis": basis,
            "members": [labels.get(m, str(m)) for m in members],
        }
        for m in members:
            independent = f"{prefix}{m}:independent"
            b.events[independent] = _Share(reliabilities[m], 1.0 - beta, "Independent", basis)
            b.event_info[independent] = {
                **info[m], "label": f"{info[m]['label']} (independent)",
                "node_type": "ccf_independent",
            }
            events[m] = ("or", [independent, shared])
            b.gate_info[f"{prefix}{m}"] = {
                "label": info[m]["label"], "path": list(path), "role": "ccf_member",
                "beta": beta, "basis": basis,
            }

    top = b.add(tree, prefix, events, info)
    if len(b.gates) > _MAX_GATES:
        raise AnalysisError(
            f"This diagram's fault tree has more than {_MAX_GATES:,} gates — too "
            "large to draw. Its reliability is still on the Calculator tab."
        )
    return top


def _holding(tree: FaultTree, g) -> Optional[tuple[set, set]]:
    """The events to hold working and failed so that the top event occurs
    exactly when gate ``g`` does: along the path down to ``g``, an OR gate's
    other inputs never occur (working), an AND gate's always do (failed), and
    a VOTE gate needing ``k`` has ``k - 1`` of them occur. None when ``g``
    can't be isolated that way (it sits under more than one gate, or shares
    an event with what is held)."""
    gates = tree.gates
    parent: dict[Any, list] = {}
    for a, spec in gates.items():
        for x in spec[-1]:
            parent.setdefault(x, []).append(a)

    def events_under(x) -> set:
        out, stack, seen = set(), [x], set()
        while stack:
            y = stack.pop()
            if y in seen:
                continue
            seen.add(y)
            if y in gates:
                stack.extend(gates[y][-1])
            else:
                out.add(y)
        return out

    working: set = set()
    failed: set = set()
    child = g
    while child != tree.top:
        up = parent.get(child) or []
        if len(up) != 1:
            return None
        a = up[0]
        kind, others = gates[a][0], [x for x in gates[a][-1] if x != child]
        if kind == "or":
            hold_failed: list = []
        elif kind == "and":
            hold_failed = others
        else:
            hold_failed = others[: max(int(gates[a][1]) - 1, 0)]
        for x in others:
            (failed if x in hold_failed else working).update(events_under(x))
        child = a
    if working & failed or (working | failed) & events_under(g):
        return None
    return working, failed


def _long_run_figures(tree: FaultTree, rbd, working: set, broken: set) -> dict:
    """The exact long-run figures for a repairable diagram's tree from the
    built ``rbd`` (common-cause groups in it where RePyability takes them):
    the top event, each gate where it can be isolated (else None), and the
    importance measures RePyability gives the diagram."""
    with np.errstate(all="ignore"):
        top = float(rbd.mean_unavailability(working_nodes=working, broken_nodes=broken))
    gates: dict[Any, Optional[float]] = {tree.top: top}
    for g in tree.gates:
        if g == tree.top:
            continue
        held = _holding(tree, g)
        if held is None:
            gates[g] = None
            continue
        w, b = held
        if (w | b) & (working | broken):
            gates[g] = None
            continue
        try:
            with np.errstate(all="ignore"):
                gates[g] = float(rbd.mean_unavailability(working_nodes=w | working, broken_nodes=b | broken))
        except (NotImplementedError, ValueError):
            # A common-cause group's members can't be held working or failed.
            gates[g] = None
    importance: dict[Any, dict] = {}
    try:
        with np.errstate(all="ignore"):
            measures = {
                "birnbaum": rbd.birnbaum_importance(),
                "criticality": rbd.criticality_importance(),
                "fussell_vesely": rbd.fussell_vesely(),
                "risk_achievement_worth": rbd.risk_achievement_worth(),
                "risk_reduction_worth": rbd.risk_reduction_worth(),
            }
        for e in tree.events:
            importance[e] = {k: ra._f(v[e]) if e in v else None for k, v in measures.items()}
    except Exception:  # noqa: BLE001 - the top event and gates still stand
        logger.exception("Repairable fault-tree importance measures failed")
        importance = {}
    return {"top": top, "gates": gates, "importance": importance}


def _repairable_tree(graph: dict, resolve_model) -> tuple[FaultTree, dict, float, dict]:
    """The fault tree of a repairable diagram over its blocks' steady-state
    unavailabilities: ``(tree, event_info, long-run unavailability, exact)``,
    ``exact`` the figures :func:`_long_run_figures` gives (top event, gates,
    importance) plus ``averaged`` (they differ from multiplying the blocks'
    averages up the tree) and ``common_cause`` (whether the groups are in).
    The long-run unavailability is RePyability's, with the diagram's
    common-cause groups where its long-run chain takes them."""
    from backend.services import rbd_repairable_expand
    graph = rbd_repairable_expand.expand(graph, resolve_model)  # sub-system and n-identical blocks
    rbd, labels, gate_ids, working, broken = ra._build_repairable_rbd(graph, resolve_model, with_ccf=False)
    availability = rbd.node_availability()
    args = rbd._init_args
    structural = {
        n: (PerfectReliability if n in gate_ids and n not in broken else _Share(PerfectReliability, 1.0, "Block"))
        for n in args["components"]
    }
    structure = NonRepairableRBD(
        args["edges"], structural, k=args["k"],
        input_node=args["input_node"], output_node=args["output_node"],
    )
    tree = _from_rbd(structure, "This diagram")
    events: dict[Any, float] = {}
    info: dict[Any, dict] = {}
    for e in tree.events:
        info[e] = {"label": labels.get(e, str(e)), "path": [], "node_type": "component"}
        if e in working or e in broken:
            events[e] = 0.0 if e in working else 1.0
            info[e]["pinned"] = "working" if e in working else "failed"
        else:
            events[e] = min(max(1.0 - float(availability[e]), 0.0), 1.0)
    out_tree = FaultTree(tree.gates, events, top=tree.top)
    # The exact figures come from the diagram with its common-cause groups
    # (the PFDavg's route, rbd_policies.safety_summary), where RePyability's
    # long-run chain takes them; otherwise from the blocks alone.
    full, status = rbd, None
    if graph.get("ccf_groups"):
        full, _, _, working, broken = ra._build_repairable_rbd(graph, resolve_model, with_ccf="long_run")
        status = ra.common_cause_status(full)
    exact = _long_run_figures(out_tree, full, set(working), set(broken))
    product = _gate_probabilities(out_tree, events, 1.0)
    exact["averaged"] = any(
        p is not None and abs(p - product[g]) > 1e-9 * max(abs(p), 1e-300) for g, p in exact["gates"].items()
    )
    exact["common_cause"] = status
    if status is not None and status.get("included"):
        out_tree, exact["gate_info"], exact["not_drawn"] = _repairable_common_cause(out_tree, events, info, full,
                                                                                    labels)
    return out_tree, info, exact["top"], exact


def _repairable_common_cause(tree: FaultTree, events: dict, info: dict, rbd,
                             labels: dict) -> tuple[FaultTree, dict, list]:
    """``tree`` with each beta-factor group drawn as on a non-repairable diagram: each member fails
    independently OR by the group's shared cause, one event under every member's gate, so the
    shared cause is a cut set of its own. On the long-run averages the cut sets use, the shared
    cause is ``beta`` of a member's long-run unavailability and its own failures ``1 - beta``
    (``beta`` the share of its failure rate the shared cause carries). ``events`` and ``info`` gain
    the new events; also returns the members' gates' info and the labels of groups not drawn
    (alpha factors, the multiple Greek letter model: a shared cause per set of members)."""
    gates = dict(tree.gates)
    gate_info: dict = {}
    not_drawn = []
    for i, group in enumerate(getattr(rbd, "ccf_groups", None) or [], start=1):
        members = [m for m in group.members if m in events and m in tree.events]
        if len(members) < 2:
            continue
        names = ", ".join(labels.get(m, str(m)) for m in members)
        if type(group.model).__name__ != "BetaFactor":
            not_drawn.append(names)
            continue
        beta = float(group.model.beta)
        shared = f"ccf:{i}"
        events[shared] = beta * events[members[0]]
        info[shared] = {"label": f"Common cause: {names}", "path": [], "node_type": "ccf", "beta": beta,
                        "basis": group.model.basis, "members": [labels.get(m, str(m)) for m in members]}
        for m in members:
            independent = f"{m}:independent"
            events[independent] = (1.0 - beta) * events.pop(m)
            info[independent] = {**info.pop(m), "label": f"{labels.get(m, str(m))} (independent)",
                                 "node_type": "ccf_independent"}
            gates[m] = ("or", [independent, shared])
            gate_info[m] = {"label": labels.get(m, str(m)), "path": [], "role": "ccf_member", "beta": beta,
                            "basis": group.model.basis}
    if not gate_info:
        return tree, gate_info, not_drawn
    tree = FaultTree(gates, {e: q for e, q in events.items() if e not in gates}, top=tree.top)
    return tree, gate_info, not_drawn


def _default_time(graph: dict, resolve_subsystem, resolve_model, covariates, t_max) -> tuple[float, str]:
    """The time the tree is evaluated at when none is given, and how it was
    chosen: the calculator's own default for its importance measures
    (``rbd_analysis.default_evaluation_time``, without a conditional age) —
    the time the system reliability falls to 90%."""
    rbd, _, _, reliabilities, working, broken, _ = ra._build_rbd(
        graph, resolve_subsystem, None, resolve_model, covariates
    )
    overrides = {"working_nodes": working, "broken_nodes": broken}
    grid = ra._time_grid(reliabilities, t_max)
    if not (t_max is not None and np.isfinite(t_max) and t_max > 0):
        grid = np.linspace(
            0.0, ra._system_horizon(rbd, float(grid[-1]), 0.0, **overrides), ra._GRID_POINTS
        )
    sf = ra._conditional_sf(rbd, grid, 0.0, **overrides)
    return ra.default_evaluation_time(rbd, grid, sf, 0.0, **overrides)


def _event_probabilities(tree: FaultTree, t: float) -> dict:
    """Each event's probability of having occurred by ``t``."""
    out = {}
    for e, model in tree.events.items():
        if isinstance(model, float):
            out[e] = model
        elif hasattr(model, "ff"):
            out[e] = float(np.atleast_1d(np.asarray(model.ff(np.array([t])), dtype=float))[0])
        else:
            out[e] = 1.0 - float(np.atleast_1d(np.asarray(model.sf(np.array([t])), dtype=float))[0])
    return out


def _at_least(k: int, probs: list[float]) -> float:
    """P(at least ``k`` of independent events occur), by dynamic programming."""
    dist = [1.0]  # dist[j] = P(exactly j occurred so far)
    for p in probs:
        nxt = [0.0] * (len(dist) + 1)
        for j, v in enumerate(dist):
            nxt[j] += v * (1.0 - p)
            nxt[j + 1] += v * p
        dist = nxt
    return float(sum(dist[k:]))


def _gate_probabilities(tree: FaultTree, q: dict, t: float) -> dict:
    """Each gate's probability of occurring. A gate below which nothing is
    shared with the rest of the tree is closed form from its inputs; one that
    shares events (a bridge's cut sets, a common cause) is evaluated exactly
    as a tree of its own."""
    gates = tree.gates
    parents: dict[str, int] = {}
    for spec in gates.values():
        for x in spec[-1]:
            parents[x] = parents.get(x, 0) + 1
    out: dict[str, float] = {}
    own: dict[str, bool] = {}

    def below(g) -> tuple[dict, set]:
        sub_gates, sub_events, stack = {}, set(), [g]
        while stack:
            x = stack.pop()
            if x in sub_gates or x in sub_events:
                continue
            if x in gates:
                sub_gates[x] = gates[x]
                stack.extend(gates[x][-1])
            else:
                sub_events.add(x)
        return sub_gates, sub_events

    def visit(g):
        if g in out:
            return
        inputs = gates[g][-1]
        for x in inputs:
            if x in gates:
                visit(x)
        own[g] = all(parents[x] == 1 and (x not in gates or own[x]) for x in inputs)
        if own[g]:
            probs = [out[x] if x in gates else q[x] for x in inputs]
            kind = gates[g][0]
            if kind == "or":
                out[g] = 1.0 - float(np.prod([1.0 - p for p in probs]))
            elif kind == "and":
                out[g] = float(np.prod(probs))
            else:
                out[g] = _at_least(gates[g][1], probs)
        else:
            sub_gates, sub_events = below(g)
            sub = FaultTree(sub_gates, {e: tree.events[e] for e in sub_events}, top=g)
            out[g] = float(sub.top_event_probability(t))

    visit(tree.top)
    return out


class _DecompositionOf:
    """Lets ``rbd_analysis._set_counts`` count a tree's cut sets: it only
    needs ``_decomposition()``, and a tree's decomposition is over the system
    working, exactly like a diagram's."""

    def __init__(self, tree: FaultTree):
        self._tree = tree

    def _decomposition(self):
        return self._tree._decomposition


def _low_order_cut_sets(tree: FaultTree, max_order: int = ra._LOW_ORDER_CUT_MAX) -> list:
    """Minimal cut sets of up to ``max_order`` events, found by evaluating the
    tree: a set is a cut set iff the top event occurs with exactly it
    occurred. Each candidate is one column of a vectorised exact evaluation
    (as ``rbd_analysis._low_order_cut_sets`` does for a diagram)."""
    names = sorted(tree.events, key=str)
    dec = tree._decomposition
    found: list[int] = []
    out: list[frozenset] = []
    for k in range(1, max_order + 1):
        if comb(len(names), k) > ra._LOW_ORDER_CANDIDATES_MAX:
            break
        cands = []
        for cand in combinations(range(len(names)), k):
            mask = 0
            for i in cand:
                mask |= 1 << i
            if not any(f & mask == f for f in found):
                cands.append((cand, mask))
        for start in range(0, len(cands), 20_000):
            chunk = cands[start:start + 20_000]
            p = {e: np.ones(len(chunk)) for e in names}
            for col, (cand, _) in enumerate(chunk):
                for i in cand:
                    p[names[i]][col] = 0.0
            q = {e: 1.0 - v for e, v in p.items()}
            _, fails = dec.probabilities(p, q, shape=len(chunk), works=False, fails=True)
            fails = np.broadcast_to(np.asarray(fails, dtype=float), (len(chunk),))
            for col, (cand, mask) in enumerate(chunk):
                if fails[col] > 0.5:
                    found.append(mask)
                    out.append(frozenset(names[i] for i in cand))
    return out


def _rank_key(item) -> tuple:
    cut, p = item
    return (-p, len(cut), sorted(map(str, cut)))


def _best_products(lists: list[list], k: int) -> list:
    """The ``k`` most likely unions of one cut set from each list (each list
    sorted most likely first, over disjoint events): a best-first search of
    the product, pairwise."""
    out = lists[0]
    for other in lists[1:]:
        heap = [(-(out[0][1] * other[0][1]), 0, 0)]
        seen = {(0, 0)}
        merged = []
        while heap and len(merged) < k:
            neg, i, j = heapq.heappop(heap)
            merged.append((out[i][0] | other[j][0], -neg))
            for a, c in ((i + 1, j), (i, j + 1)):
                if a < len(out) and c < len(other) and (a, c) not in seen:
                    seen.add((a, c))
                    heapq.heappush(heap, (-(out[a][1] * other[c][1]), a, c))
        out = merged
    return out


def _most_likely_cut_sets(tree: FaultTree, q: dict, k: int) -> Optional[list]:
    """The ``k`` most likely minimal cut sets without listing them all, for a
    tree with no repeated events or gates (so every gate is independent of
    the rest, and its cut sets are exactly its inputs' combined: an OR's are
    its inputs' together, an AND's one from each input, a VOTE's one from
    each of any ``k`` inputs). None when that doesn't hold, or a vote has
    too many input combinations to search."""
    gates = tree.gates
    uses: dict[Any, int] = {}
    for spec in gates.values():
        for x in spec[-1]:
            uses[x] = uses.get(x, 0) + 1
    if any(n > 1 for n in uses.values()):
        return None
    best: dict[Any, list] = {e: [(frozenset([e]), q[e])] for e in tree.events}
    for g in repy_compat.fault_tree_order(tree):
        if g not in gates:
            continue
        kind, inputs = gates[g][0], gates[g][-1]
        lists = [best[x] for x in inputs]
        if kind == "or":
            best[g] = sorted((c for lst in lists for c in lst), key=_rank_key)[:k]
        elif kind == "and":
            best[g] = _best_products(lists, k)
        else:
            needed = gates[g][1]
            if comb(len(lists), needed) > 2000:
                return None
            found = [c for chosen in combinations(lists, needed) for c in _best_products(list(chosen), k)]
            best[g] = sorted(found, key=_rank_key)[:k]
    return sorted(best[tree.top], key=_rank_key)


def _elementary(values: list[float], k: int) -> float:
    """The elementary symmetric polynomial ``e_k`` of ``values``."""
    e = [1.0] + [0.0] * k
    for v in values:
        for j in range(k, 0, -1):
            e[j] += e[j - 1] * v
    return e[k]


def _module_fussell_vesely(tree: FaultTree, q: dict) -> dict:
    """Each event's summed cut-set probability (Fussell–Vesely's numerator)
    without listing the cut sets, for a tree with no repeated events or
    gates. The sum over a gate's cut sets is closed form — an OR's is its
    inputs' sums added, an AND's multiplied, a VOTE's the elementary
    symmetric polynomial of them — and an event's share is ``q_e dS/dq_e``
    (every cut set holds it at most once), found in one backward pass."""
    gates = tree.gates
    order = [x for x in repy_compat.fault_tree_order(tree) if x in gates]
    total: dict[Any, float] = dict(q)
    for g in order:
        kind, inputs = gates[g][0], [total[x] for x in gates[g][-1]]
        if kind == "or":
            total[g] = sum(inputs)
        elif kind == "and":
            total[g] = float(np.prod(inputs))
        else:
            total[g] = _elementary(inputs, gates[g][1])
    grad: dict[Any, float] = {tree.top: 1.0}
    for g in reversed(order):
        kind, inputs = gates[g][0], gates[g][-1]
        for i, x in enumerate(inputs):
            others = [total[y] for j, y in enumerate(inputs) if j != i]
            if kind == "or":
                d = 1.0
            elif kind == "and":
                d = float(np.prod(others))
            else:
                d = _elementary(others, gates[g][1] - 1)
            grad[x] = grad.get(x, 0.0) + grad[g] * d
    return {e: q[e] * grad.get(e, 0.0) for e in tree.events}


def _ranked_cut_sets(tree: FaultTree, q: dict, t: float) -> dict:
    """``{ranked: [(set, p)], count, complete, basis}``: every minimal cut
    set when there are few enough to list; else the most likely ones when the
    tree allows finding them directly, else the lowest-order ones (the count
    is then RePyability's, exact or an upper bound)."""
    _, n_cuts = ra._set_counts(_DecompositionOf(tree))
    if n_cuts is not None and n_cuts <= ra._MAX_ENUMERATED_SETS:
        ranked = tree.ranked_cut_sets(t)
        return {"ranked": ranked, "count": len(ranked), "complete": True, "basis": "all"}
    ranked = _most_likely_cut_sets(tree, q, _LISTED_CUT_SETS)
    if ranked is not None:
        return {"ranked": ranked, "count": n_cuts, "complete": False, "basis": "most_likely"}
    cuts = _low_order_cut_sets(tree)
    ranked = sorted(((c, float(np.prod([q[e] for e in c]))) for c in cuts), key=_rank_key)
    return {"ranked": ranked, "count": n_cuts, "complete": False, "basis": "low_order"}


def _display_names(tree: FaultTree) -> dict:
    """Gate codes for display, top-down: the top event ``TOP``, then ``G1``,
    ``G2``, ... in breadth-first order."""
    codes = {tree.top: "TOP"}
    queue = [tree.top]
    gates = tree.gates
    while queue:
        g = queue.pop(0)
        for x in gates[g][-1]:
            if x in gates and x not in codes:
                codes[x] = f"G{len(codes)}"
                queue.append(x)
    return codes


def _payload(
    tree: FaultTree,
    gate_info: dict,
    event_info: dict,
    t: float,
    kind: str,
    exact: Optional[dict] = None,
) -> dict:
    """The JSON result for a built tree evaluated at ``t`` (``kind`` is
    ``"reliability"``, or ``"availability"`` for steady-state events).
    ``exact`` (a repairable diagram's, see :func:`_repairable_tree`) replaces
    the gates' figures and the importance measures when ``averaged``."""
    q = _event_probabilities(tree, t)
    gate_p: dict[Any, Optional[float]] = dict(_gate_probabilities(tree, q, t))
    averaged = bool(exact and exact.get("averaged"))
    if averaged:
        gate_p.update(exact["gates"])
    top_p = gate_p[tree.top]
    codes = _display_names(tree)
    gates = tree.gates
    uses: dict[str, int] = {}
    for spec in gates.values():
        for x in spec[-1]:
            uses[x] = uses.get(x, 0) + 1

    # Importance: every measure from one pass of conditioning on each event.
    importance: dict[str, dict] = {e: {} for e in tree.events}
    try:
        with np.errstate(all="ignore"):
            top, occurred, not_occurred = repy_compat.fault_tree_conditioned(tree, t)
            for e in tree.events:
                o, n = float(occurred[e][0]), float(not_occurred[e][0])
                importance[e] = {
                    "birnbaum": ra._f(o - n),
                    "criticality": ra._f((o - n) * q[e] / top[0]),
                    "risk_achievement_worth": ra._f(o / top[0]),
                    "risk_reduction_worth": ra._f(top[0] / n),
                }
    except Exception:  # noqa: BLE001 - the tree and cut sets still stand
        # Logged, not silent: a library change once dropped every measure
        # here without a trace (RePyability 0.14's ``_conditioned``).
        logger.exception("Fault-tree importance measures failed")

    cuts = _ranked_cut_sets(tree, q, t)
    # Fussell–Vesely: the share of the top event carried by the cut sets
    # containing the event. Exact since RePyability 0.11 (#137): the
    # probability that one of them has occurred, as the calculator reports
    # it. Should that fail, the rare-event sum stands in: in closed form
    # without repeated events, else over the listed cut sets (only the
    # lowest-order ones when there are too many to list).
    try:
        with np.errstate(all="ignore"):
            fv_exact = tree.fussell_vesely(t)
        for e in tree.events:
            importance[e]["fussell_vesely"] = ra._f(float(np.atleast_1d(fv_exact[e])[0])) if top_p > 0 else None
    except Exception:  # noqa: BLE001
        noted("services.rbd_fault_tree._payload")
        fv: dict[str, float] = {}
        if cuts["basis"] == "most_likely":  # no repeats: closed form without the list
            fv = _module_fussell_vesely(tree, q)
        else:
            for cut, p in cuts["ranked"]:
                for e in cut:
                    fv[e] = fv.get(e, 0.0) + p
        for e in tree.events:
            importance[e]["fussell_vesely"] = ra._f(fv.get(e, 0.0) / top_p) if top_p > 0 else None
    if averaged and exact.get("importance"):
        # RePyability's own measures for the diagram, as the Calculator lists them; a common-cause
        # group's shared cause and its members' own failures, which are no blocks of the diagram,
        # keep the tree's.
        for e in tree.events:
            if e in exact["importance"]:
                importance[e] = exact["importance"][e] or {}

    order = list(codes)  # gates top-down; events in first-seen order under them
    seen_events: list[str] = []
    for g in order:
        for x in gates[g][-1]:
            if x in tree.events and x not in seen_events:
                seen_events.append(x)

    def gate_row(g) -> dict:
        spec = gates[g]
        info = gate_info.get(g, {})
        row = {
            "id": codes[g],
            "kind": spec[0],
            "k": spec[1] if spec[0] == "vote" else (1 if spec[0] == "or" else len(spec[-1])),
            "inputs": [
                {"kind": "gate", "id": codes[x]} if x in gates else {"kind": "event", "id": x}
                for x in spec[-1]
            ],
            "probability": ra._f(gate_p[g]),
            "repeated": uses.get(g, 0) > 1,
        }
        for key in ("label", "role", "path", "beta", "basis", "arrangement"):
            if key in info:
                row[key] = info[key]
        return row

    def event_row(e) -> dict:
        info = event_info.get(e, {})
        return {
            "id": e,
            "label": info.get("label", e),
            "path": info.get("path", []),
            "node_type": info.get("node_type"),
            "pinned": info.get("pinned"),
            "beta": info.get("beta"),
            "basis": info.get("basis"),
            **({"one_shot": info["one_shot"], "fixed_probability": bool(info.get("fixed_probability"))}
               if info.get("one_shot") else {}),
            "probability": ra._f(q[e]),
            "repeated": uses.get(e, 0) > 1,
            "importance": importance[e],
        }

    ranked = cuts["ranked"]
    listed = [
        {
            "events": sorted(c, key=lambda e: (-q[e], str(e))),
            "order": len(c),
            "probability": ra._f(p),
            "share": ra._f(p / top_p) if top_p > 0 else None,
        }
        for c, p in ranked[:_LISTED_CUT_SETS]
    ]
    # Each common-cause group's shared event (#229): its probability, and the
    # share of the top event carried by the cut sets holding it (its exact
    # Fussell–Vesely), with how many of the listed cut sets hold it.
    common_cause = []
    for e in seen_events:
        info = event_info.get(e, {})
        if info.get("node_type") != "ccf":
            continue
        common_cause.append({
            "event": e,
            "label": info.get("label", e),
            "path": info.get("path", []),
            "members": info.get("members", []),
            "beta": info.get("beta"),
            "basis": info.get("basis"),
            "probability": ra._f(q[e]),
            "share": importance[e].get("fussell_vesely"),
            "cut_sets_listed": sum(1 for row in listed if e in row["events"]),
        })
    return {
        "kind": kind,
        "t": t if kind == "reliability" else None,
        "top": "TOP",
        "top_event_probability": ra._f(top_p),
        "gates": [gate_row(g) for g in order],
        "events": [event_row(e) for e in seen_events],
        "cut_sets": {
            "listed": listed,
            "count": cuts["count"],
            "complete": cuts["complete"],
            # all | most_likely (the likeliest, found directly) | low_order
            # (every one of up to max_order events)
            "basis": cuts["basis"],
            "max_order": ra._LOW_ORDER_CUT_MAX if cuts["basis"] == "low_order" else None,
            # Rare-event (sum) approximation over the cut sets found — an
            # upper bound on the top event when the list is complete.
            "probability_sum": ra._f(sum(p for _, p in ranked)),
        },
        "common_cause": common_cause,
        "n_gates": len(gates),
        "n_events": len(tree.events),
        "repyability_version": ra._repyability_version(),
    }


def fault_tree(
    graph: dict,
    resolve_subsystem: Optional[Callable[[str], dict]] = None,
    resolve_model=None,
    covariates: Optional[dict] = None,
    t: Optional[float] = None,
    t_max: Optional[float] = None,
) -> dict:
    """The fault tree of a builder graph, evaluated at time ``t``.

    ``t`` defaults to the calculator's importance time (see
    :func:`_default_time`; ``t_max`` is the calculator's axis limit, if set);
    ``t_default_basis`` says how that default was chosen and ``t_basis`` is
    ``"given"`` when a time was asked for.
    A repairable diagram is evaluated at steady state and ``t`` is ignored.
    Raises :class:`AnalysisError` with a user-facing message when the diagram
    can't be converted.
    """
    unit = (graph.get("unit") or "").strip()
    if graph.get("repairable"):
        try:
            tree, event_info, unavailability, exact = _repairable_tree(graph, resolve_model)
        except NotImplementedError:
            # No exact long-run values (one repair crew for wear-out lives,
            # say). Proof tests whose tests or repairs take time have them
            # since RePyability 0.12 (#159).
            raise AnalysisError(
                "The fault tree uses the blocks' exact long-run unavailabilities, which "
                "RePyability doesn't have for this diagram (limited repair crews for "
                "wear-out lives, say) — the Calculator tab simulates it."
            ) from None
        out = _payload(tree, {**exact.get("gate_info", {}), tree.top: {"label": None, "role": "top"}}, event_info,
                       1.0, "availability", exact=exact)
        out["unavailability"] = ra._f(unavailability)
        out["unit"] = unit
        out["averaged"] = bool(exact.get("averaged"))
        notes = []
        status = exact.get("common_cause")
        if status is not None:
            out["common_cause_included"] = bool(status.get("included"))
            if status.get("included"):
                notes.append("The top event takes in the diagram's common-cause groups, as the Calculator's "
                             "long-run unavailability does. Each beta-factor group's shared cause is a basic "
                             "event of its own, β of a member's long-run unavailability (its own failures "
                             "1 − β). The importance of these events is the tree's; the other blocks' is "
                             "RePyability's.")
                if exact.get("not_drawn"):
                    notes.append("Common-cause groups (" + "; ".join(exact["not_drawn"]) + ") use alpha factors "
                                 "or the multiple Greek letter model, which the tree doesn't draw as events: "
                                 "they are in the top event, not in the cut sets.")
            else:
                notes.append("The common-cause groups aren't in this tree's figures: "
                             f"{status.get('reason') or 'RePyability refuses them here'}")
        if out["averaged"]:
            missing = sum(1 for g in out["gates"] if g.get("probability") is None)
            notes.append(
                "The top event is the exact long-run average over the proof-test cycle, not the product of "
                "the blocks' averages: blocks tested together are down together more often than independent "
                "ones. Cut-set figures multiply their blocks' averages, so use them to rank the cut sets."
                + (f" {missing} gate{'s have' if missing != 1 else ' has'} no figure: RePyability can't hold "
                   "the members of a common-cause group working or failed to isolate it." if missing else ""))
        out["notes"] = notes
        return out

    if t is not None:
        try:
            t = float(t)
        except (TypeError, ValueError):
            raise AnalysisError("The time must be a number.") from None
        if not (np.isfinite(t) and t > 0):
            raise AnalysisError("The time must be a positive number.")
    b = _Builder(resolve_subsystem, resolve_model, covariates)
    top = _develop(b, graph, "", [], set(), top_level=True)
    with ignore_warnings(message=r"Common-cause group \["):
        # A probability-basis group past its range is noted below at the
        # tree's own time, not over the calculator's whole time axis.
        t_default, t_default_basis = _default_time(graph, resolve_subsystem, resolve_model, covariates, t_max)
    b.gate_info[top] = {"label": None, "role": "top"}
    tree = FaultTree(b.gates, b.events, top=top)
    t_eval = t if t is not None else t_default
    out = _payload(tree, b.gate_info, b.event_info, t_eval, "reliability")
    out["t_default"] = t_default
    out["t_default_basis"] = t_default_basis
    out["t_basis"] = "given" if t is not None else t_default_basis
    out["unit"] = unit
    out["notes"] = _ccf_notes(out["common_cause"])
    n_blocks = [g["label"] for g in out["gates"] if g.get("role") == "n_identical"]
    if n_blocks:
        out["notes"].append(
            f"The units of {', '.join(n_blocks)} fail independently here. For a cause they share, split "
            "the block into separate blocks (right-click › Split into n blocks) and make them a "
            "common-cause group.")
    return out


def _ccf_notes(groups: list) -> list[str]:
    """A note for each probability-basis group whose members' probability of
    failing is past the small values the split is meant for (RePyability's
    ``VALIDITY``), as the calculator relays RePyability's warning (#210)."""
    notes = []
    for g in groups:
        beta, p = g.get("beta"), g.get("probability")
        if g.get("basis") != "probability" or not beta or p is None:
            continue
        q = p / beta  # the shared cause occurs with beta * Q
        if q > CCF_VALIDITY:
            notes.append(
                f"{g['label']} (β = {beta:g}, probability basis): its members' probability of failing is "
                f"{q:.3g} here, beyond the {CCF_VALIDITY:g} the probability split is meant for — a rare-event "
                "model, which understates the common cause over a lifetime. Set the group's basis to rate "
                "(Reliafy's default) for lifetime figures.")
    return notes


def fault_tree_for_owner(
    db,
    graph: dict,
    owner_id,
    t: Optional[float] = None,
    t_max: Optional[float] = None,
    covariates: Optional[dict] = None,
) -> dict:
    """:func:`fault_tree` with sub-systems and saved models resolved in the
    caller's scope, exactly as ``rbds.analyze_graph`` resolves them."""
    from backend.services import models as models_service
    from backend.services import rbds as rbds_service

    def resolve_subsystem(sub_id: str) -> dict | None:
        sub = rbds_service.get_rbd(db, sub_id, owner_id)
        return sub.graph if sub is not None else None

    def resolve_model(model_id: str) -> dict | None:
        return models_service.get_live_model(db, model_id, owner_id)

    return fault_tree(
        graph,
        resolve_subsystem=resolve_subsystem,
        resolve_model=resolve_model,
        covariates=covariates,
        t=t,
        t_max=t_max,
    )
