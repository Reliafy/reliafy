"""Checking a diagram without analysing it (``validate_graph``)."""

from __future__ import annotations

from typing import Any, Callable, Optional

from backend.services import rbd_repairable_expand, rbd_repeats
from backend.units import normalize_unit
from repyability.rbd.helper_classes import PerfectReliability
from repyability.rbd.non_repairable_rbd import NonRepairableRBD
from backend.errors import client_message

from backend.services.rbd_analysis.common import AnalysisError, in_unit
from backend.services.rbd_analysis.block_models import blocks_needing_models, needs_models_message
from backend.services.rbd_analysis.graph_checks import (
    _io_errors, _koon_checks, _repyability_message, vote_node_notes, wiring_errors,
)
from backend.services.rbd_analysis.unit_checks import (
    UNCONVERTED_MARK, _subsystem_unconverted, unconverted_blocks, unconverted_message,
)
from backend.services.rbd_analysis.design_checks import (
    _ccf_basis_checks, _ccf_symmetry_warnings, design_warnings, parallel_copies,
)
from backend.services.rbd_analysis.build import _node_reliability
from backend.services.rbd_analysis.exact import _availability_routes, common_cause_left_out
from backend.optional import left_out


def _structure_errors(sc: dict, labels: dict, wiring_checked: bool = False) -> tuple[list[str], list[str]]:
    """Turn a RePyability ``structure_check`` into user-facing messages.

    Returns ``(errors, warnings)`` — errors block analysis, warnings don't. ``wiring_checked``:
    :func:`wiring_errors` already named the blocks off the path, so the dangling and off-path
    lists aren't said again.
    """
    errors: list[str] = []
    warnings: list[str] = []

    def names(key: str) -> str:
        return ", ".join(labels.get(n, str(n)) for n in (sc.get(key) or []))

    if sc.get("has_cycles"):
        errors.append(
            "The diagram contains a loop. A reliability block diagram must "
            "flow from the input to the output without cycles."
        )
    dangling_in = [] if wiring_checked else sc.get("nodes_with_no_predecessors") or []
    if dangling_in:
        errors.append(
            "Nothing feeds into: "
            f"{names('nodes_with_no_predecessors')}. Connect them from the "
            "input side."
        )
    elif not sc.get("has_unique_input_node", True):
        errors.append("The diagram needs exactly one input node.")
    dangling_out = [] if wiring_checked else sc.get("nodes_with_no_successors") or []
    if dangling_out:
        errors.append(
            "These nodes don't lead anywhere: "
            f"{names('nodes_with_no_successors')}. Connect them to the output "
            "side."
        )
    elif not sc.get("has_unique_output_node", True):
        errors.append("The diagram needs exactly one output node.")

    if sc.get("is_missing_distributions"):
        errors.append(
            "These nodes have no non-repairable model: "
            f"{names('nodes_with_no_reliability_distribution')}."
        )
    # k-of-n problems are reported by :func:`_koon_checks` (with labels, and
    # without RePyability's unformatted / misspelt messages).
    if sc.get("has_irrelevant_nodes") and not wiring_checked:
        # Wired in, but never decisive (a repeated block absorbed by another path): :func:`wiring_errors`
        # catches blocks that aren't wired in.
        warnings.append(
            "These nodes are not on any path and don't affect the result: "
            f"{names('irrelevant_nodes')}."
        )
    return errors, warnings


def validate_graph(
    graph: dict,
    resolve_subsystem: Optional[Callable[[str], dict]] = None,
) -> dict:
    """:func:`_validate_graph`, a standby block set to be simulated taken
    for its structure (a few lifetimes) and named in a warning: it's
    simulated, with Pro, when the diagram is calculated."""
    from backend.services import rbd_standby

    with rbd_standby.simulation("check") as simulated:
        out = _validate_graph(graph, resolve_subsystem)
    out = _with_needed_models(out, graph)
    out = _with_unconverted(out, graph, resolve_subsystem)
    if not out.get("empty"):
        # The vote nodes whose number needed doesn't fit their wiring, for the builder to mark on
        # the node and offer its fix (``all_must_work``: "Make it 1 of 2").
        edges = [(e.get("source"), e.get("target")) for e in graph.get("edges") or []
                 if e.get("source") and e.get("target")]
        votes = vote_node_notes(graph.get("nodes") or [], edges)
        if votes:
            out["vote_nodes"] = votes
        # One part drawn twice on parallel paths, for the builder to offer "Make it a repeat".
        copies = parallel_copies(graph)
        if copies:
            out["parallel_copies"] = copies
    if simulated and not graph.get("repairable"):
        labels = list(dict.fromkeys(b.label for b in simulated))
        out["simulated_blocks"] = labels
        out["analytic"] = False
        out["non_analytic_nodes"] = {
            **(out.get("non_analytic_nodes") or {}),
            **{label: f"standby, simulated from {rbd_standby.SIM_LIVES:,} lifetimes with Pro" for label in labels}}
    return out


def _with_unconverted(out: dict, graph: dict, resolve_subsystem=None) -> dict:
    """A check whose blocks have models in another kind of unit and no usage rate: not valid, no
    calculation, one message naming them (``needs_rate``: [{id, label, from, to}], for the app to
    link each block), never "Valid" beside a number read in the wrong unit."""
    if out.get("empty"):
        return out
    blocks = unconverted_blocks(graph)
    if resolve_subsystem is not None:
        blocks += _subsystem_unconverted(graph, resolve_subsystem, (graph or {}).get("unit"))
    if not blocks:
        return out
    errors = [e for e in out.get("errors") or [] if UNCONVERTED_MARK not in e]
    counted = _mission_counted_units(graph)
    if counted and all(normalize_unit(b["from"]) in counted for b in blocks):
        # The diagram's missions count these measures by phase (landings): the missions are worked
        # out on them; the Calculator's answers over time have nothing to count them by.
        names = ", ".join(f"“{b['label']}”" for b in blocks)
        blocks = [{**b, "from": b["from"].lower()} for b in blocks]
        note = (f"{names}: the phased missions count {blocks[0]['from']} by phase, so they are worked out "
                f"there. The Calculator's answers over time have no {blocks[0]['from']} to count, so use a "
                "mission for this diagram's figures.")
        return {**out, "errors": errors, "warnings": [*(out.get("warnings") or []), note],
                "needs_rate": blocks, "mission_counts": sorted(counted)}
    return {**out, "valid": False, "can_calculate": False, "errors": [*errors, unconverted_message(blocks)],
            "needs_rate": blocks}


def _mission_counted_units(graph: dict) -> set:
    """The measures besides time (landings, starts) that the diagram's own phases or any of its
    missions count."""
    from backend.services import rbd_mission_clock

    out: set = set()
    for phases in [graph.get("phases")] + [(m or {}).get("phases") for m in graph.get("missions") or []
                                           if isinstance(m, dict)]:
        if isinstance(phases, list):
            out |= set(rbd_mission_clock.counted_units([p for p in phases if isinstance(p, dict)]))
    return out


def _with_needed_models(out: dict, graph: dict) -> dict:
    """A check whose blocks on no life model are named once, together (``needs_model``: [{id,
    label}], so the app can link each), in place of one error per block: the diagram isn't
    calculated until each has one."""
    if out.get("empty"):
        return out
    needs = blocks_needing_models(graph)
    if not needs:
        return out
    own = tuple(f"{b['label']} has no" for b in needs)
    errors = [e for e in out.get("errors") or []
              if not e.startswith(own) and not e.startswith("These nodes have no non-repairable model")]
    return {**out, "valid": False, "can_calculate": False, "errors": [needs_models_message(needs), *errors],
            "needs_model": needs}


def _validate_graph(
    graph: dict,
    resolve_subsystem: Optional[Callable[[str], dict]] = None,
) -> dict:
    with in_unit((graph or {}).get("unit")):
        return _validate_graph_in_unit(graph, resolve_subsystem)


def _validate_graph_in_unit(
    graph: dict,
    resolve_subsystem: Optional[Callable[[str], dict]] = None,
) -> dict:
    """Check whether a builder graph is a valid, analytically solvable RBD.

    Never raises for an *expected* problem (a malformed diagram); instead it
    reports the problems so the UI can explain them and decide whether to allow
    a calculation. The shape is::

        {
          "valid": bool,            # structurally a valid RBD
          "analytic": bool,         # solvable in closed form (no simulation)
          "can_calculate": bool,    # valid (non-analytic nodes are simulated)
          "errors": [str, ...],     # blocking problems
          "warnings": [str, ...],   # non-blocking notes
          "non_analytic_nodes": {label: model_type, ...},
        }
    """
    errors: list[str] = []
    warnings: list[str] = []
    non_analytic: dict[str, str] = {}

    # Nothing to check yet (#271): one plain prompt, flagged ``empty`` so the
    # app shows it as the next step rather than as errors.
    from backend.services.rbd_graph import GAP_MESSAGES, diagram_gap

    gap = diagram_gap(graph)
    if gap:
        empty = {"valid": False, "analytic": False, "can_calculate": False, "errors": [GAP_MESSAGES[gap]],
                 "warnings": [], "non_analytic_nodes": {}, "empty": gap}
        return {**empty, "availability_routes": None} if graph.get("repairable") else empty

    nodes = graph.get("nodes") or []
    raw_edges = graph.get("edges") or []
    edges = [
        (e["source"], e["target"])
        for e in raw_edges
        if e.get("source") and e.get("target")
    ]
    component_nodes = [
        n for n in nodes if n.get("type") not in ("input", "output", None)
    ]
    if not component_nodes:
        errors.append("Add at least one component to the diagram.")
    if not edges:
        errors.append(
            "The diagram has no connections. Wire the components between the "
            "input and output."
        )

    # Build each node's reliability, collecting per-node problems (a missing
    # non-repairable model, bad parameters, an unresolved sub-system). Failed nodes get a
    # placeholder so the structural checks below can still run.
    reliabilities: dict[Any, Any] = {}
    k: dict[Any, int] = {}
    labels: dict[Any, str] = {}
    visited: set = set()
    repeats, problems = rbd_repeats.find_repeats(nodes)
    errors.extend(problems.values())
    for node in nodes:
        ntype = node.get("type")
        if ntype in ("input", "output"):
            continue
        nid = node.get("id")
        labels[nid] = (node.get("data") or {}).get("label") or nid
        if nid in repeats:
            reliabilities[nid] = repeats[nid]  # a linked copy: no model of its own
            continue
        if rbd_repeats.repeat_of(node) is not None:
            reliabilities[nid] = PerfectReliability  # a broken copy (reported above)
            continue
        # A node pinned working/failed is overridden in analysis, so it needs
        # no non-repairable model — don't flag one as missing here.
        pinned = (node.get("data") or {}).get("state") in ("working", "failed")
        if graph.get("repairable") and ntype == "component" and \
                ((node.get("data") or {}).get("model") or {}).get("kind") == "repairable":
            # A fitted repairable model (#367): checked with the repairable blocks below, the structure
            # here with a stand-in.
            reliabilities[nid] = PerfectReliability
            continue
        try:
            reliability, k_required = _node_reliability(
                node, resolve_subsystem, visited
            )
            reliabilities[nid] = reliability
            if k_required is not None:
                k[nid] = k_required
        except AnalysisError as exc:
            # A repairable diagram's standby group is no StandbyModel: the
            # non-repairable arrangement's limits (#84) don't apply to it.
            if not pinned and not (graph.get("repairable") and getattr(exc, "nonrepairable_only", False)):
                errors.append(client_message(exc))
            reliabilities[nid] = PerfectReliability  # structural placeholder

    errors.extend(_io_errors(graph))
    from backend.services import rbd_ccf_models

    errors.extend(rbd_ccf_models.overlap_errors(graph, labels))  # a block in two groups
    errors.extend(rbd_ccf_models.errors(graph, labels))  # MGL letters (#84)
    if not graph.get("repairable"):  # a repairable diagram's figures leave the group out, and say so
        errors.extend(rbd_ccf_models.held_errors(graph, labels))
    koon_errors, koon_warnings = _koon_checks(nodes, edges, labels)
    errors.extend(koon_errors)
    warnings.extend(koon_warnings)

    labels.update(rbd_repeats.copy_labels(nodes, repeats))
    wiring = wiring_errors(nodes, edges, labels)
    errors.extend(wiring)
    node_ids = {n.get("id") for n in nodes}
    too_tied = bool(edges and reliabilities and repeats) and not rbd_repeats.core_search_fits(
        edges, reliabilities, repeats, k,
        "input" if "input" in node_ids else None, "output" if "output" in node_ids else None)
    if too_tied:
        errors.append(rbd_repeats.CORE_MESSAGE)
    # An impossible voting gate leaves no path through, which RePyability
    # reports only as "RBD has no paths through!" — already explained above.
    if edges and reliabilities and not koon_errors and not too_tied:
        try:
            rbd = NonRepairableRBD(
                edges,
                reliabilities,
                k=k,
                input_node="input" if "input" in node_ids else None,
                output_node="output" if "output" in node_ids else None,
                on_infeasible_rbd="ignore",
            )
            struct_errors, struct_warnings = _structure_errors(
                rbd.structure_check, labels, wiring_checked=bool(wiring)
            )
            errors.extend(struct_errors)
            warnings.extend(struct_warnings)
            try:
                non_analytic = {
                    labels.get(n, str(n)): t
                    for n, t in rbd.get_non_analytic_nodes().items()
                }
            except Exception:
                left_out("rbd_analysis.validation._validate_graph_in_unit")
                non_analytic = {}
        except ValueError as exc:
            # e.g. a k-out-of-n setting that leaves no path through the system.
            errors.append(f"The diagram can't be solved as drawn: {_repyability_message(exc)}")
        except Exception as exc:  # pragma: no cover - defensive
            left_out("rbd_analysis.validation._validate_graph_in_unit#2")
            errors.append(f"The diagram could not be analysed: {client_message(exc)}")

    warnings.extend(design_warnings(graph, labels))

    repairable = bool(graph.get("repairable"))
    if repairable:
        # Availability mode is a distinct contract: every component needs a
        # repair-time distribution and only component + k-of-n blocks are
        # supported. Check that here so the Validate step reflects what
        # Calculate will actually accept.
        if repeats:
            errors.append(rbd_repeats.repairable_message(nodes, repeats))
        # Sub-system blocks: their own blocks are checked as this diagram's, by their names
        # "Sub-system › Block"; a sub-system that can't be used says why.
        inner: list = []
        if any(n.get("type") == "subsystem" for n in nodes):
            try:
                drawn = rbd_repairable_expand.expand(
                    {**graph, "nodes": [n for n in nodes if n.get("type") != "loadshare"]},
                    resolve_subsystem=resolve_subsystem)
                canvas = {n.get("id") for n in nodes}
                inner = [n for n in drawn.get("nodes") or [] if n.get("id") not in canvas
                         and "/" in str(n.get("id")) and n.get("type") != "knode"]
            except AnalysisError as exc:
                errors.append(client_message(exc))
        for node in nodes + inner:
            ntype = node.get("type")
            if ntype in ("input", "output") or node.get("id") in repeats:
                continue
            lbl = labels.get(node.get("id")) or (node.get("data") or {}).get("label") or node.get("id")
            data = node.get("data") or {}
            if ntype in ("knode", "subsystem"):
                continue
            if ntype in ("series", "parallel"):
                ntype = "component"  # n identical units, each repaired on its own: checked as one of them
            if ntype == "loadshare":
                errors.append(rbd_repairable_expand.LOADSHARE_REPAIRABLE.format(where=f"“{lbl}”"))
            elif ntype not in ("component", "standby"):
                errors.append(
                    f"“{lbl}” isn't supported in a repairable diagram — availability "
                    "uses component and standby blocks (each with a non-repairable model and a "
                    "repair time) and k-of-n gates. Switch to a non-repairable diagram to use it.")
            elif ntype == "standby" and data.get("state") not in ("working", "failed") and not data.get("repair"):
                errors.append(
                    f"“{lbl}” has no repair-time distribution. In a repairable diagram a "
                    "standby group's units are each repaired after they fail — double-click "
                    "the block to set the repair time.")
            elif (ntype == "component" and data.get("state") not in ("working", "failed")
                  and not data.get("repair") and not data.get("instant_repair")):
                errors.append(
                    f"“{lbl}” has no repair-time distribution. Repairable diagrams "
                    "analyse availability, so every component needs one (double-click "
                    "the block to set it), or mark it as repaired instantly. Structure that doesn't "
                    "fail (a frame, a base): tick Never fails in its settings to leave it out of the model.")
        from backend.services import rbd_maintenance, rbd_policies, rbd_repairable_blocks

        errors.extend(rbd_repairable_blocks.validation_errors(graph))
        errors.extend(rbd_maintenance.validation_errors(graph))
        errors.extend(rbd_policies.validation_errors(graph))
        from backend.services import rbd_sim_guard

        errors.extend(rbd_sim_guard.errors(graph))
        warnings.extend(rbd_policies.validation_warnings(graph))
        # A repairable diagram's groups take either basis (its chain splits
        # the rate whatever it is): only a malformed one is an error.
        errors.extend(_ccf_basis_checks(graph, labels)[0])
        valid = len(errors) == 0
        # ``analytic`` describes the reliability curve and stays False here;
        # how each availability figure is computed (#154: exact, numerical or
        # only by simulation) comes from RePyability's analysis_routes().
        routes, ccf_status, refusal = _availability_routes(
            graph, with_status=True, resolve_subsystem=resolve_subsystem) if valid else (None, None, None)
        if refusal:
            # RePyability refuses the diagram as drawn (a common-cause group
            # whose members aren't identical): Calculate would fail, so the
            # check fails too, in the same words.
            errors.append(refusal)
            valid = False
        if ccf_status is not None and not ccf_status["included"]:
            warnings.append(common_cause_left_out(ccf_status["groups"], ccf_status["reason"],
                                                  bool(graph.get("safety_function"))))
        return {
            "valid": valid, "analytic": False, "can_calculate": valid,
            "errors": errors, "warnings": warnings, "non_analytic_nodes": {},
            "availability_routes": routes,
        }

    # Non-repairable (reliability): common-cause groups should couple identical
    # (symmetric) components — warn if the members' non-repairable models differ.
    for msg in _ccf_symmetry_warnings(graph, labels):
        warnings.append(msg)
    basis_errors, basis_warnings = _ccf_basis_checks(graph, labels)
    errors.extend(basis_errors)
    warnings.extend(basis_warnings)

    valid = len(errors) == 0
    analytic = valid and len(non_analytic) == 0
    # Since RePyability 0.12 no node's reliability is fitted to simulated
    # lifetimes (a standby or load-sharing model with no exact or numerical
    # one is refused); cold, warm and hot standby and identical load-sharing
    # units are exact or numerical. A valid diagram is always calculable —
    # ``analytic`` only tells the UI how to label it.
    return {
        "valid": valid,
        "analytic": analytic,
        "can_calculate": valid,
        "errors": errors,
        "warnings": warnings,
        "non_analytic_nodes": non_analytic,
    }
