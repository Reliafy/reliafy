"""A diagram built as RePyability's non-repairable RBD: each node's reliability, then the whole."""

from __future__ import annotations

from contextvars import ContextVar
from typing import Any, Callable, Optional

import numpy as np

from backend.services import model_units, rbd_one_shot, rbd_repeats
from repyability.rbd.helper_classes import PerfectReliability
from repyability.rbd.non_repairable_rbd import NonRepairableRBD

from backend.services.rbd_analysis.common import AnalysisError, _DIAGRAM_UNIT, _clean
from backend.services.rbd_analysis.block_models import (
    JOINT_ONE_UNIT, _ReducedModel, _build_distribution, _loadshare_model, _standby_model, _unit_models, is_joint,
)
from backend.services.rbd_analysis.graph_checks import (
    _check_limits, _io_errors, _koon_checks, _repyability_message, require_blocks, wiring_errors,
)
from backend.services.rbd_analysis.ccf import _ccf_groups
from backend.services.rbd_analysis.unit_checks import refuse_unconverted
from backend.services.rbd_analysis.time_grid import _conditional_sf
from backend.services.rbd_analysis.given_state import _GivenState
from backend.optional import left_out


def _node_reliability(
    node: dict,
    resolve_subsystem: Optional[Callable[[str], dict]],
    visited: set,
    resolve_model=None,
    covariates: Optional[dict] = None,
):
    """Return ``(reliability, k_required)`` for a single builder node.

    ``k_required`` is the k-out-of-n value for a voting node (else ``None``).
    ``covariates`` maps node id -> covariate values for nodes backed by a
    proportional-hazards model.
    """
    ntype = node.get("type")
    data = node.get("data") or {}
    label = data.get("label") or node.get("id")
    cov_values = (covariates or {}).get(node.get("id"))
    if data.get("covariate_schedules"):  # #52: covariates that follow a schedule
        from backend.services import rbd_tvc

        cov_values = rbd_tvc.attach(data, ntype, label, cov_values)

    if ntype == "component":
        model = _build_distribution(data.get("model"), label, resolve_model, cov_values)
        return model, None

    if ntype in ("series", "parallel", "standby", "loadshare") and (
            any(is_joint(m) for m in _unit_models(data))):
        raise AnalysisError(JOINT_ONE_UNIT.format(where=label))

    if ntype == "knode":
        # A pure voting gate: perfectly reliable itself, requiring `n` of the
        # branches feeding into it. RePyability's k applies to a node's
        # predecessors, which is exactly the voting branches in a left-to-right
        # diagram.
        n = int(data.get("n") or 1)
        return PerfectReliability, max(n, 1)

    if ntype in ("series", "parallel"):
        base = _build_distribution(data.get("model"), label, resolve_model, cov_values)
        count = int(data.get("n") or 1)
        return _ReducedModel([base] * max(count, 1), ntype), None

    if ntype == "standby":
        # Its units may be whole saved diagrams (subsystem_unit): built as this diagram's sub-systems are.
        token = _SUB_CONTEXT.set((resolve_subsystem, visited or set(), covariates))
        try:
            return _standby_model(data, label, resolve_model, cov_values), None
        finally:
            _SUB_CONTEXT.reset(token)

    if ntype == "loadshare":
        return _loadshare_model(data, label, resolve_model), None

    if ntype == "subsystem":
        return _subsystem_rbd(data.get("rbd"), label, resolve_subsystem, visited, resolve_model, covariates), None

    raise AnalysisError(f"{label}: unsupported node type '{ntype}'.")


#: While a diagram's blocks are built: (resolve_subsystem, visited, covariates), so a standby
#: block's sub-system units (``{"kind": "subsystem", "rbd": {...}}``) are built as its
#: sub-system blocks are.
_SUB_CONTEXT: ContextVar = ContextVar("rbd_sub_context", default=None)


def _subsystem_rbd(ref, label, resolve_subsystem, visited, resolve_model, covariates):
    """A saved diagram used as one block (a sub-system block, or a standby block's unit): its
    non-repairable RBD, on the diagram's clock."""
    if not isinstance(ref, dict) or not ref.get("id"):
        raise AnalysisError(f"{label}: no sub-system RBD selected.")
    if resolve_subsystem is None:
        raise AnalysisError(
            f"{label}: sub-systems can't be resolved in this context."
        )
    sub_id = ref["id"]
    if sub_id in visited:
        raise AnalysisError(
            f"{label}: sub-system '{ref.get('name', sub_id)}' refers to "
            "itself (cycle)."
        )
    sub_graph = resolve_subsystem(sub_id)
    if sub_graph is None:
        raise AnalysisError(
            f"{label}: sub-system '{ref.get('name', sub_id)}' was not found."
        )
    from backend.services.rbd_graph import NO_BLOCKS, diagram_gap

    gap = diagram_gap(sub_graph)
    if gap:
        name = ref.get("name", sub_id)
        raise AnalysisError(
            f"{label}: sub-system '{name}' has no blocks yet." if gap == NO_BLOCKS else
            f"{label}: sub-system '{name}' has no blocks connected from its Input to its Output yet."
        )
    rbd, *_ = _build_rbd(
        sub_graph,
        resolve_subsystem,
        visited | {sub_id},
        resolve_model,
        covariates,
    )
    return rbd


def subsystem_unit(model: dict, where: str, resolve_model=None):
    """A standby unit that is a saved diagram (``{"kind": "subsystem", "rbd": {"id", "name"}}``,
    e.g. duty/standby pump sets from the product structure): its non-repairable RBD, so the
    standby block switches whole sub-systems in. Outside a diagram being built, the sub-system is
    read through ``resolve_model`` (``"rbd:<id>"``)."""
    resolve_subsystem, visited, covariates = _SUB_CONTEXT.get() or (None, set(), None)
    if resolve_subsystem is None:
        from backend.services import rbd_repairable_expand

        resolve_subsystem = model_units.subsystem_resolver(
            rbd_repairable_expand.subsystem_resolver(resolve_model), _DIAGRAM_UNIT.get())
    return _subsystem_rbd(model.get("rbd"), where, resolve_subsystem, visited, resolve_model, covariates)


ONE_SHOT_MTTF_NOTE = ("No mean life: the system's one-shot blocks fail only when called on, so a system that gets "
                      "through its demands can work for ever, and its mean life has no finite value.")


def _never_fails_in_time(rbd, graph: dict, working: set, broken: set) -> bool:
    """Whether the system keeps a chance of working at any age: its one-shot blocks with a count
    (failing only when called on) at their chance, every other block failed."""
    shots = {b["id"]: b["model"] for b in rbd_one_shot.blocks(graph)}
    counted = {nid for nid, m in shots.items() if m.get("demand_rate") in (None, "")}
    if not counted:
        return False
    probs = {}
    for n in rbd.nodes:
        if n in working:
            probs[n] = np.array([1.0])
        elif n in broken:
            probs[n] = np.array([0.0])
        elif n in counted:
            try:
                r = rbd_one_shot.reliability(shots[n]) ** (rbd_one_shot.demand_count(shots[n]) or 0.0)
            except rbd_one_shot.OneShotError:
                r = 0.0
            probs[n] = np.array([r])
        else:
            model = rbd.reliabilities.get(n) if hasattr(rbd, "reliabilities") else None
            probs[n] = np.array([1.0 if model is PerfectReliability else 0.0])
    try:
        return float(np.atleast_1d(rbd.system_probability(probs))[0]) > 0.0
    except Exception:  # noqa: BLE001 - can't tell: the mean is kept as RePyability gives it
        left_out("rbd_analysis.build._never_fails_in_time")
        return False


def _one_shot_bound(graph, resolve_subsystem, resolve_model, covariates, grid, s: float, state, at) -> Optional[dict]:
    """The system's 90% one-sided lower bound from its fitted one-shot blocks (a per-demand fit's
    own bound, from its test counts; every other block at its point values), over the same grid and
    at the asked times; None without such a block. The reliability is monotone in each block's, so
    the bound carries straight through."""
    got = rbd_one_shot.bounded_graph(graph)
    if got is None:
        return None
    low_graph, names, level = got
    try:
        rbd, labels, _types, _rel, working, broken, _ = _build_rbd(low_graph, resolve_subsystem, None, resolve_model,
                                                                  covariates)
        overrides = {"working_nodes": working, "broken_nodes": broken}
        system = rbd
        if state:
            broken = broken | {nid for nid, v in state.items() if v.get("failed")}
            ages = {nid: v["age"] for nid, v in state.items() if "age" in v}
            system = _GivenState(rbd, ages, working, broken, labels)
            overrides = {}
        sf = _conditional_sf(system, np.asarray(grid, dtype=float), s, **overrides)
        out = {"level": level, "sided": "lower", "sf_lower": _clean(sf), "blocks": names,
               "note": rbd_one_shot.bound_note(graph)}
        if at is not None:
            out["at"] = {"t": at["t"], "sf_lower": _clean(_conditional_sf(system, np.asarray(at["t"], dtype=float), s,
                                                                         **overrides))}
        return out
    except Exception:  # noqa: BLE001 - the bound is extra: the answer stands without it
        left_out("rbd_analysis.build._one_shot_bound")
        return None


def _build_rbd(
    graph: dict,
    resolve_subsystem: Optional[Callable[[str], dict]] = None,
    visited: Optional[set] = None,
    resolve_model=None,
    covariates: Optional[dict] = None,
    capacity: Optional[dict] = None,
):
    """Translate a builder graph into a NonRepairableRBD.

    Returns ``(rbd, labels, node_types, reliabilities, working_nodes,
    broken_nodes)`` where ``labels`` and ``node_types`` map node id -> display
    label / builder type for the participating nodes (everything but
    input/output), and the last two are the ids pinned working/failed.
    ``capacity`` (``{node id: capacity}``, see :mod:`.rbd_capacity`) is
    passed on for the production analysis (#122).
    """
    token = _DIAGRAM_UNIT.set(graph.get("unit"))
    try:
        return _build_rbd_in_unit(graph, resolve_subsystem, visited, resolve_model, covariates, capacity)
    finally:
        _DIAGRAM_UNIT.reset(token)


def _build_rbd_in_unit(graph, resolve_subsystem, visited, resolve_model, covariates, capacity):
    visited = visited or set()
    # Blocks fitted in another unit of the same kind, converted to the diagram's (and a
    # sub-system's blocks to this diagram's, the clock they're evaluated on).
    graph, _ = model_units.convert_graph(graph)
    refuse_unconverted(graph)  # a model in cycles, landings or starts with no usage rate: no number
    resolve_subsystem = model_units.subsystem_resolver(resolve_subsystem, graph.get("unit"))
    if isinstance(graph.get("network"), dict):  # #160: an undirected network has its own analysis
        from backend.services.rbd_network import NETWORK_ONLY

        raise AnalysisError(NETWORK_ONLY)
    _check_limits(graph)
    require_blocks(graph)
    nodes = graph.get("nodes") or []
    raw_edges = graph.get("edges") or []
    edges = [
        (e["source"], e["target"])
        for e in raw_edges
        if e.get("source") and e.get("target")
    ]
    if not edges:
        raise AnalysisError("The diagram has no connections to analyse.")
    # Repeated blocks (#102): a linked copy is passed to RePyability as the
    # name of the node it repeats, so every appearance is one component. A
    # broken link is the more specific problem, so it is reported first.
    repeats, problems = rbd_repeats.find_repeats(nodes)
    if problems:
        raise AnalysisError(next(iter(problems.values())))
    io_errors = _io_errors(graph)
    koon_errors, _ = _koon_checks(nodes, edges, {})
    if io_errors or koon_errors:
        raise AnalysisError(" ".join(io_errors + koon_errors))

    node_ids = {n.get("id") for n in nodes}
    reliabilities: dict[Any, Any] = {}
    k: dict[Any, int] = {}
    labels: dict[Any, str] = {}
    node_types: dict[Any, str] = {}
    # Manual what-if overrides: nodes pinned working/failed keep their real
    # non-repairable model in the RBD but are forced perfectly reliable/unreliable via
    # RePyability's native ``working_nodes``/``broken_nodes`` arguments.
    working_nodes: set = set()
    broken_nodes: set = set()

    for node in nodes:
        nid = node.get("id")
        ntype = node.get("type")
        if ntype in ("input", "output"):
            continue
        data = node.get("data") or {}
        labels[nid] = data.get("label") or nid
        node_types[nid] = ntype
        if nid in repeats:
            # The original's model and pinned state apply to every appearance.
            reliabilities[nid] = repeats[nid]
            continue
        state = data.get("state")
        pinned = state in ("working", "failed")
        if state == "working":
            working_nodes.add(nid)
        elif state == "failed":
            broken_nodes.add(nid)
        try:
            reliability, k_required = _node_reliability(
                node, resolve_subsystem, visited, resolve_model, covariates
            )
        except AnalysisError:
            # A pinned node is overridden anyway, so it needs no non-repairable model of
            # its own — stand in with a placeholder (never actually evaluated).
            if not pinned:
                raise
            reliability, k_required = PerfectReliability, None
        reliabilities[nid] = reliability
        if k_required is not None:
            k[nid] = k_required

    if not reliabilities:
        raise AnalysisError("The diagram has no component nodes to analyse.")
    labels.update(rbd_repeats.copy_labels(nodes, repeats))

    input_node = "input" if "input" in node_ids else None
    output_node = "output" if "output" in node_ids else None

    loose = wiring_errors(nodes, edges, labels)
    if loose:
        raise AnalysisError(loose[0])
    ccf_groups = _ccf_groups(graph, reliabilities)
    if repeats and not rbd_repeats.core_search_fits(
            edges, reliabilities, repeats, k, input_node, output_node):
        raise AnalysisError(rbd_repeats.CORE_MESSAGE)

    def _make(with_ccf: bool):
        try:
            return NonRepairableRBD(
                edges,
                reliabilities,
                k=k,
                input_node=input_node,
                output_node=output_node,
                on_infeasible_rbd="raise",
                ccf_groups=ccf_groups if (with_ccf and ccf_groups) else None,
                capacity=capacity or None,
            )
        except ValueError as exc:
            raise AnalysisError(
                "The diagram isn't a valid reliability block diagram: "
                f"{_repyability_message(exc)}. Check that every component is wired between the input "
                "and output."
            ) from exc

    rbd = _make(with_ccf=True)
    # Keep a common-cause-free twin so the analysis can show the CCF impact.
    baseline = _make(with_ccf=False) if ccf_groups else None
    return rbd, labels, node_types, reliabilities, working_nodes, broken_nodes, baseline
