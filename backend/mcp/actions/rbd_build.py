"""RBDs: creating, cloning and editing a diagram.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
import copy
from typing import Annotated, Any, Literal, Optional, Union

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field

from backend.optional import noted
from backend.services import access as access_service
from backend.services import availability_answer
from backend.services import rbd_network
from backend.services import models as models_service
from backend.services import rbd_capacity
from backend.services import rbd_edit
from backend.services import rbd_graph
from backend.services.rbd_import import structure as rbd_structure
from backend.services import rbds as rbds_service
from backend.services import samples as samples_service
from backend.services import rbd_analysis

from backend.mcp.context import _check_graph_refs, _db
from backend.mcp.plans import _cap

from backend.mcp.actions.rbd_shapes import (
    BlockCosts, BlockModel, CapacityLevel, CovariateSchedule, DiagramCosts, MaintenanceGroup, MissionPhase,
    NetworkTerminals, Preventive, Production, ProofTest, RbdEdge, RbdNode, RepairQuality, Replacement, Stage,
    _STAGE_BLOCK_KEYS, _get_rbd, _rbd_brief,
)
from backend.mcp import auth as _auth


def _stage_graph(db, uid: str, stages: list[Stage], repairable: bool) -> dict:
    from backend.services.reliability_agent import _build_rbd_graph

    for si, stage in enumerate(stages):
        for comp in stage.components:
            given = [k for k in _STAGE_BLOCK_KEYS if getattr(comp, k) is not None]
            if given and not repairable:
                raise ToolError(f"“{comp.label}”: {', '.join(given)} apply to repairable diagrams only — set "
                                "repairable=true.")
            if comp.preventive is not None and comp.inspection is not None:
                raise ToolError(f"“{comp.label}”: give preventive (scheduled replacement) or inspection (proof "
                                "tests), not both.")
    stage_dicts = [{**s.model_dump(exclude_none=True),
                    "components": [c.model_dump(exclude_none=True, exclude=set(_STAGE_BLOCK_KEYS))
                                   for c in s.components]} for s in stages]
    graph = _build_rbd_graph(db, uid, stage_dicts, repairable)
    for si, stage in enumerate(stages):
        for ci, comp in enumerate(stage.components):
            node = next(n for n in graph["nodes"] if n["id"] == f"s{si}c{ci}")
            if comp.placeholder:
                node["data"]["model"]["placeholder"] = True
            for key in _STAGE_BLOCK_KEYS:
                value = getattr(comp, key)
                if value is not None:
                    node["data"][key] = value.model_dump(exclude_none=True)
    return graph


def create_rbd(
    ctx: Context,
    name: Annotated[str, Field(min_length=1, description="A short name for the diagram.")],
    unit: Annotated[str, Field(description="The diagram's time unit ('Hours', 'Days', 'Cycles', …); every "
                                           "model's parameters are read in it. A known unit is stored as the "
                                           "app spells it ('hrs' → 'Hours'); others as typed.")] = "Hours",
    repairable: Annotated[bool, Field(description="True = a repairable system analysed for AVAILABILITY (uptime); "
                                                  "every block then also needs a repair model. False = reliability "
                                                  "over time.")] = False,
    nodes: Annotated[Optional[list[RbdNode]], Field(description="Graph form: the blocks. Use with edges.")] = None,
    edges: Annotated[Optional[list[RbdEdge]], Field(description="Graph form: connections, input -> … -> output.")] = None,
    stages: Annotated[Optional[list[Stage]], Field(
        description="Simple form instead of nodes/edges: stages in SERIES (left to right), each holding one or "
                    "more components in PARALLEL, with optional k_of_n voting.")] = None,
    include_graph: Annotated[bool, Field(description=(
        "Also return the full compact graph. Default: just the node ids, types and labels."))] = False,
    repair_crews: Annotated[Optional[int], Field(ge=1, description=(
        "Repairable only: how many repair crews share ALL the blocks' repairs (omit = as many as needed). With "
        "fewer crews than repair jobs, a failed block can wait; order by each block's crew_priority."))] = None,
    maintenance_groups: Annotated[Optional[dict[str, MaintenanceGroup]], Field(description=(
        "Repairable only: options per maintenance group named by blocks' maintenance_group, e.g. "
        "{\"north pumps\": {\"setup_cost\": 2000}}."))] = None,
    safety_function: Annotated[bool, Field(description=(
        "Repairable only: the diagram is a (low-demand) safety function — analyse rbd reports its PFDavg, "
        "with common cause, and its SIL band."))] = False,
    target_sil: Annotated[Optional[int], Field(ge=1, le=4, description="With safety_function: the SIL it must meet."
                                               )] = None,
    costs: Annotated[Optional[DiagramCosts], Field(description=(
        "Repairable only: the diagram's own costs — downtime_rate (lost production per unit time the whole system "
        "is down), horizon (how long it is owned) and discount_rate (% a year). Blocks carry their own costs "
        "(repair, replace, downtime, acquisition). analyse rbd_cheapest_design needs block acquisition prices, "
        "a horizon and a downtime_rate; change rbd_edit's set costs changes these later."))] = None,
    production: Annotated[Optional[Production], Field(description=(
        "The demand the blocks' capacities serve (graph-form nodes' capacity), its unit and a period: "
        "analyse rbd then reports the production availability — the share of the demand delivered — and "
        "the output lost over the period."))] = None,
    phases: Annotated[Optional[list[MissionPhase]], Field(max_length=50, description=(
        "A phased mission (on a repairable diagram: its next mission, no repairs during it) — the phases in order, each with a duration, the blocks it doesn't "
        "need and per-phase knode counts. analyse rbd then adds phased_mission (mission reliability, each "
        "phase's failure probability, the riskiest phase)."))] = None,
    conditions: Annotated[Optional[list[dict]], Field(description=(
        "The diagram's Use and Environment values, [{name, role (use or environment), unit, value}]: blocks "
        "with covariates left open at their positions take these unless they set their own."))] = None,
    network: Annotated[Optional[NetworkTerminals], Field(description=(
        "Graph form, non-repairable: read the diagram as an UNDIRECTED network — blocks are nodes that fail, "
        "edges are links that work both ways and never fail; analyse rbd gives the chance its terminals stay "
        "connected (exact) and each block's Birnbaum importance. A knode with n 1 is a junction (lines meet; never "
        "fails). No votes, repeats or common-cause groups."
    ))] = None,
) -> dict[str, Any]:
    """Build, validate and save a diagram: the graph form (nodes + edges, one input and one output
    node) or the simple stages form (stages in series, components in parallel within each). Redundancy must be
    modelled as redundancy, and guessed models marked placeholder=true (guide topic rbds). Repairable diagrams need
    a repair model on every block. Returns the node ids and structure_summary, the diagram in one line: check it
    against what the user described."""
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    owners = _auth._owners(uid)
    if (nodes is None) == (stages is None):
        raise ToolError("Give either nodes + edges (graph form) or stages (simple form) — exactly one.")
    if stages is not None and edges:
        raise ToolError("edges belong to the graph form (nodes + edges); the stages form is wired automatically. "
                        "Give exactly one form.")
    settings = _diagram_settings(repair_crews, maintenance_groups, safety_function, target_sil, costs)
    if settings and not repairable:
        raise ToolError(f"{', '.join(settings)} apply to repairable diagrams only — set repairable=true.")
    mission = _mission_settings(phases, network, repairable, stages is not None)
    if stages is not None:
        graph = _stage_graph(db, uid, stages, repairable)
        graph["unit"] = unit
        graph.update(settings)
        if conditions:
            graph["conditions"] = rbd_graph._conditions(conditions)
        rbd_graph._carry_mission(mission, graph)
    else:
        graph = rbd_graph.normalize_graph(
            {"nodes": [n.model_dump(exclude_none=True) for n in nodes],
             "edges": [e.model_dump() for e in edges or []],
             "unit": unit, "repairable": repairable, **settings, **mission,
             **({"conditions": conditions} if conditions else {})},
            resolve_saved_model=lambda mid: models_service.get_model(db, mid, owners),
        )
    if production is not None:
        demand = rbd_capacity.parse_production(production.model_dump(exclude_none=True))
        if demand:
            graph["production"] = demand
    check = rbds_service.validate_graph(db, graph, owners)
    if not check.get("valid", False):
        raise ToolError("Invalid RBD structure: " + "; ".join(check.get("errors") or ["unknown problem"]))
    _check_graph_refs(db, user, graph)
    _cap(db, user, "rbds", "RBDs")
    rbd = rbds_service.save_rbd(db, name.strip(), graph, uid)
    return {**_rbd_brief(rbd), "analytic": check.get("analytic", True), **_rbd_outline(graph, check, include_graph)}


def _mission_settings(phases, network, repairable: bool, stages: bool) -> dict:
    """change rbd_create's phased mission and network settings (#160) as graph keys."""
    out: dict[str, Any] = {}
    if network and repairable:
        raise ToolError("a network applies to non-repairable diagrams — drop repairable=true.")
    if phases and network:
        raise ToolError("A diagram is either a phased mission or a network, not both.")
    if network is not None:
        if stages:
            raise ToolError("A network is drawn with nodes + edges (the graph form), not stages.")
        out["network"] = network.model_dump(exclude_none=True)
    if phases:
        out["phases"] = [p.model_dump(exclude_none=True) for p in phases]
    return out


def _diagram_settings(repair_crews, maintenance_groups, safety_function, target_sil, costs=None) -> dict:
    """change rbd_create's repairable-diagram settings (#156, #157) and costs (#262)
    as graph keys, only those given (a 0 cost field is left out)."""
    out: dict[str, Any] = {}
    if costs is not None:
        given = {k: v for k, v in costs.model_dump(exclude_none=True).items() if v}
        if given:
            out["costs"] = given
    if repair_crews:
        out["repair_crews"] = {"crews": int(repair_crews)}
    if maintenance_groups:
        out["maintenance_groups"] = {name: g.model_dump(exclude_none=True)
                                     for name, g in maintenance_groups.items()}
    if safety_function:
        out["safety_function"] = True
    if target_sil:
        if not safety_function:
            raise ToolError("target_sil applies to a safety function — set safety_function=true too.")
        out["target_sil"] = int(target_sil)
    return out


def _structure_summary(graph: dict) -> str:
    """The diagram in one line (#265), e.g. "PLC → (Pump A ∥ Pump B)", so a
    wrong structure shows at once — as the import preview gives it (#195).
    A bridge (or other wiring that isn't series-parallel) says so instead."""
    if rbd_network.is_network(graph):  # #160: undirected, so no series-parallel line
        try:
            return rbd_network.summary(graph)
        except rbd_network.NetworkError:
            pass
    try:
        line = rbd_structure.structure_line(graph)
    except Exception:  # noqa: BLE001 - a summary never fails the write
        noted("mcp.actions.rbd_build._structure_summary")
        line = None
    if line:
        return line
    nodes = graph.get("nodes") or []
    n_blocks = sum(1 for n in nodes if n.get("type") not in ("input", "output", "knode"))
    if not n_blocks:
        return "No blocks yet."
    if n_blocks > rbd_structure.MAX_BLOCKS:
        return f"{n_blocks} blocks: too many to write in one line — read the edges with get kind rbd."
    return (f"Not series-parallel (e.g. a bridge): {n_blocks} blocks, {len(graph.get('edges') or [])} connections "
            "— read the edges with get kind rbd to check the wiring.")


def _rbd_outline(graph: dict, check: dict, include_graph: bool) -> dict:
    """What a write tool returns about a diagram: validation warnings,
    placeholders and a concise node list ({id, type, label}) — the full
    compact graph only on request (get kind rbd reads it any time)."""
    out = {
        "structure_summary": _structure_summary(graph),
        "warnings": [availability_answer.agent_text(w) for w in check.get("warnings") or []],
        "placeholders": rbd_graph.placeholder_labels(graph),
        "nodes": [{"id": n.get("id"), "type": n.get("type"), "label": (n.get("data") or {}).get("label")}
                  for n in graph.get("nodes") or []],
    }
    if include_graph:
        out["graph"] = rbd_graph.compact_graph(graph)
    return out


# ---- token-efficient editing --------------------------------------------------
#
# change rbd_edit changes a saved diagram with a batch of small ops instead of a whole
# new graph, so an agent never re-sends (or re-reads) a diagram to change one
# block. One tool with a discriminated union of ops, not one tool per op: every
# tool schema sits in the agent's context on every turn.

def _lean_schema(schema: dict) -> None:
    """Drop the auto-generated titles and null defaults from an op's JSON
    schema: they carry nothing for the agent but sit in its context."""
    for prop in (schema.get("properties") or {}).values():
        prop.pop("title", None)
        if "default" in prop and prop["default"] is None:
            del prop["default"]


class _Op(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra=_lean_schema)


class AddNodeOp(_Op):
    op: Literal["add_node"]
    node: RbdNode = Field(description="The new block (compact node, as change rbd_create). Its id must be new.")
    between: Optional[list[str]] = Field(None, min_length=2, max_length=2, description=(
        "[source, target]: splice into that existing edge (source -> new -> target)."))
    after: Optional[str] = Field(None, description="In series right after this node (takes over its outgoing edges).")
    before: Optional[str] = Field(None, description="In series right before this node (takes over its incoming edges).")
    parallel_to: Optional[str] = Field(None, description="In parallel with this block (copies its incoming and "
                                                         "outgoing edges).")


class RemoveNodeOp(_Op):
    op: Literal["remove_node"]
    id: str
    reconnect: Literal["auto", "none"] = Field("auto", description=(
        "auto = rejoin neighbours the removal disconnects (a series gap closes; removing one of parallel blocks "
        "adds nothing). none = just drop it and its edges."))


class UpdateNodeOp(_Op):
    op: Literal["update_node"]
    id: Optional[str] = None
    ids: Optional[list[str]] = Field(None, min_length=1, description="Apply the same change to several nodes.")
    label: Optional[str] = None
    model: Optional[BlockModel] = None
    repair: Optional[BlockModel] = None
    n: Optional[int] = None
    k: Optional[int] = None
    spares: Optional[int] = None
    cold: Optional[bool] = None
    subsystem_rbd_id: Optional[str] = None
    instant_repair: Optional[bool] = None
    costs: Optional[BlockCosts] = Field(None, description="Replaces the block's costs.")
    preventive: Optional[Preventive] = Field(None, description="Replaces the schedule (drops inspection).")
    inspection: Optional[ProofTest] = Field(None, description="Replaces the proof tests (drops preventive).")
    maintenance_group: Optional[str] = None
    crew_priority: Optional[float] = None
    repair_one_at_a_time: Optional[bool] = None
    duty: Optional[float] = Field(None, gt=0, le=1)
    start_chance: Optional[float] = Field(None, ge=0, le=1)
    repair_quality: Optional[RepairQuality] = Field(None, description="Replaces the block's repair quality.")
    replacement: Optional[Replacement] = Field(None, description="Replaces the block's replacement rule.")
    capacity: Optional[Union[float, list[CapacityLevel]]] = Field(None, description="Replaces the capacity.")
    covariate_schedules: Optional[dict[str, CovariateSchedule]] = Field(None, description=(
        "Replaces the block's covariate schedules (#52; see change rbd_create's node)."))
    state: Optional[Literal["working", "failed"]] = Field(None, description=(
        "Pin the block: working = never fails (a frame; needs no model), failed. clear state unpins it."))
    clear: Optional[list[Literal["costs", "preventive", "inspection", "maintenance_group", "crew_priority",
                                 "instant_repair", "repair_one_at_a_time", "repair_quality", "capacity",
                                 "covariate_schedules", "duty", "replacement", "start_chance", "state"]]] = Field(
        None, description="Remove these block settings.")


class EdgeOp(_Op):
    op: Literal["add_edge", "remove_edge"]
    source: str
    target: str


class SetOp(_Op):
    op: Literal["set"]
    name: Optional[str] = None
    unit: Optional[str] = Field(None, description="Relabels the unit; parameters are not rescaled.")
    repairable: Optional[bool] = None
    repair_crews: Optional[int] = Field(None, ge=0, description="Repair crews shared by all blocks; 0 = as many "
                                                                 "as needed.")
    maintenance_groups: Optional[dict[str, MaintenanceGroup]] = Field(None, description=(
        "Replaces the maintenance groups' options ({} clears them)."))
    safety_function: Optional[bool] = None
    target_sil: Optional[int] = Field(None, ge=0, le=4, description="0 clears it.")
    conditions: Optional[list[dict]] = Field(None, description=(
        "The diagram's Use and Environment values: a list of {name, role (use or environment), unit, value}. "
        "Blocks with covariates left open at their positions take these unless they set their own."))
    costs: Optional[DiagramCosts] = Field(None, description=(
        "Repairable: the diagram's own costs — downtime_rate, horizon, discount_rate; fields left out are kept, "
        "0 clears one. A block's costs (repair, replace, downtime, acquisition) are update_node costs."))
    production: Optional[Production] = Field(None, description=(
        "The demand, capacity unit and period for the production availability; fields left out are kept, 0 or "
        "\"\" clears one. Blocks' capacities are update_node capacity."))
    phases: Optional[list[MissionPhase]] = Field(None, max_length=50, description=(
        "Replaces the phased mission's phases ([] clears them); on a repairable diagram, its next mission."))
    network: Optional[Union[bool, NetworkTerminals]] = Field(None, description=(
        "true, {source, target} or {terminals}: read the diagram as an undirected network between those terminals "
        "(default input and output); false: back to a block diagram."))


class AddCcfOp(_Op):
    op: Literal["add_ccf"]
    members: list[str] = Field(min_length=2, description="2+ component block ids not already in a group.")
    beta: Optional[float] = Field(None, description=(
        "Beta factor: shared-cause fraction of each member's failures, 0 < beta < 1. Give this or alpha."))
    basis: Optional[Literal["rate", "probability"]] = Field(None, description=(
        "What beta is a fraction of: 'rate' (default) splits each member's failure rate and holds over the whole "
        "life; 'probability' is the PRA basic-event split, for small failure probabilities only (a short mission "
        "or proof-test interval) — over a lifetime it overstates the group's reliability and gives no MTTF."))
    mgl: Optional[list[float]] = Field(None, description=(
        "Groups of 3+: the multiple Greek letter model's letters after beta — [gamma] for 3 members, [gamma, "
        "delta] for 4, … — each 0 to 1 (gamma = the chance a shared failure takes at least three). Omit for the "
        "beta factor (a shared cause takes the whole group)."))
    alpha: Optional[list[float]] = Field(None, description=(
        "Instead of beta: the alpha factors as common-cause data sources publish them, [alpha_1, …, alpha_m], one "
        "per member — alpha_k is the share of the group's failure events that failed exactly k members — adding up "
        "to 1, e.g. [0.96, 0.03, 0.01] for 3."))
    testing: Optional[Literal["staggered", "non-staggered"]] = Field(None, description=(
        "With alpha: how the alpha factors were counted, staggered (default; members tested one after another) or "
        "non-staggered (all at once). Use the scheme the source gives."))
    shocks: Optional[dict[str, float]] = Field(None, description=(
        "Instead of beta or alpha, non-repairable diagrams: outside events at a rate of their own, {rate, p}: shocks "
        "per unit of the diagram's time (once every 20,000 hours = 5e-5) and the chance each fails a member "
        "(default 1); added to the members' own lives, so they needn't be alike."))
    id: Optional[str] = Field(None, description="Group id (default ccf-1, ccf-2, …).")


class RemoveCcfOp(_Op):
    op: Literal["remove_ccf"]
    id: str


EditOp = Annotated[Union[AddNodeOp, RemoveNodeOp, UpdateNodeOp, EdgeOp, SetOp, AddCcfOp, RemoveCcfOp],
                   Field(discriminator="op")]


def _op_dict(op: BaseModel) -> dict:
    """An op as the plain dict rbd_edit applies: only the fields the caller
    gave (update_node merges exactly those), nested models dumped."""
    out = {"op": op.op}
    for key in op.model_fields_set:
        value = getattr(op, key)
        if value is None:
            continue
        if isinstance(value, BaseModel):
            value = value.model_dump(exclude_none=True)
        elif isinstance(value, dict):
            value = {k: v.model_dump(exclude_none=True) if isinstance(v, BaseModel) else v
                     for k, v in value.items()}
        elif isinstance(value, list):
            value = [v.model_dump(exclude_none=True) if isinstance(v, BaseModel) else v for v in value]
        out[key] = value
    return out


def _resolver(db, owners):
    return lambda mid: models_service.get_model(db, mid, owners)


def _check_rbd(db, graph: dict, owners: list[str], lead: str) -> dict:
    check = rbds_service.validate_graph(db, graph, owners)
    if not check.get("valid", False):
        raise ToolError(lead + "; ".join(check.get("errors") or ["unknown problem"]))
    return check


def clone_rbd(
    ctx: Context,
    rbd_id: Annotated[str, Field(description="One of the user's RBDs or a shared sample (list kind rbds).")],
    name: Annotated[Optional[str], Field(description="Name for the copy (default: “<name> (copy)”).")] = None,
) -> dict[str, Any]:
    """Copy a diagram (a shared sample or the user's own) to a new one in the user's workspace,
    to edit (samples are read-only). The diagram only: not saved results or share links."""
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    owners = _auth._owners(uid)
    src = _get_rbd(db, uid, rbd_id)
    new_name = (name or "").strip() or f"{src.name} (copy)"
    graph = copy.deepcopy(src.graph or {})
    check = rbds_service.validate_graph(db, graph, owners)
    _check_graph_refs(db, user, graph)
    _cap(db, user, "rbds", "RBDs")
    rbd = rbds_service.save_rbd(db, new_name, graph, uid)
    out = {**_rbd_brief(rbd), "cloned_from": src.id, **_rbd_outline(graph, check, False)}
    if not check.get("valid", False):
        # A draft saved unvalidated in the app copies as it is; say what to fix.
        out["errors"] = check.get("errors") or []
    return out


def edit_rbd(
    ctx: Context,
    rbd_id: Annotated[str, Field(description="One of the user's own RBD ids (change rbd_clone a sample first).")],
    ops: Annotated[list[EditOp], Field(min_length=1, max_length=rbd_edit.MAX_OPS, description=(
        "Applied in order, all or nothing."))],
    if_updated_at: Annotated[Optional[str], Field(description=(
        "The updated_at you last saw: refuse if the diagram changed since (e.g. edited in the app)."))] = None,
    dry_run: Annotated[bool, Field(description="Validate and report without saving.")] = False,
    include_graph: Annotated[bool, Field(description="Also return the full compact graph.")] = False,
) -> dict[str, Any]:
    """Change a saved diagram with a batch of ops, all or nothing (a failed op is named:
    ops[i]). Ops (field op): add_node {node, between | after | before | parallel_to}; remove_node {id, reconnect};
    update_node {id | ids, fields to change, clear}; add_edge / remove_edge {source, target}; set {name, unit,
    repairable, repair_crews, maintenance_groups, safety_function, target_sil, costs, production, phases,
    network}; add_ccf {members, beta | alpha | shocks, basis, mgl, testing, id} / remove_ccf {id}. dry_run checks without saving;
    if_updated_at refuses if it changed since. Returns a line per op, structure_summary and the warnings this
    edit added."""
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    owners = _auth._owners(uid)
    rbd = _get_rbd(db, uid, rbd_id)
    if samples_service.is_sample(rbd.owner_id) or rbd.owner_id != uid:
        raise ToolError(f"“{rbd.name}” is a shared sample: samples are read-only — change rbd_clone it first, then "
                        "edit the copy.")
    if if_updated_at and not access_service.timestamps_match(rbd.updated_at, if_updated_at):
        raise ToolError(f"“{rbd.name}” has changed since {if_updated_at} (now updated_at "
                        f"{rbd.updated_at.isoformat()}), e.g. edited in the app. Nothing was saved: re-read it with "
                        "get kind rbd and retry with the new updated_at.")
    try:
        result = rbd_edit.apply_ops(rbd.graph or {}, [_op_dict(op) for op in ops], rbd.name,
                                    resolve_saved_model=_resolver(db, owners), self_id=rbd.id)
    except rbd_edit.EditError as exc:
        raise ToolError(f"Nothing was saved — {exc}") from None
    graph = result.graph
    check = _check_rbd(db, graph, owners, f"Nothing was saved — after all {len(ops)} op(s) the diagram is "
                                          "invalid: ")
    try:
        _check_graph_refs(db, user, graph, keep_graph=rbd.graph or {})
    except access_service.UnreadableReference as exc:
        raise ToolError(f"Nothing was saved — {exc}") from None
    out_rbd = rbd
    if not dry_run:
        try:
            out_rbd = rbds_service.save_rbd(db, result.name, graph, uid, rbd_id=rbd.id,
                                            expected_updated_at=rbd.updated_at.isoformat())
        except access_service.EditConflict:
            raise ToolError(f"“{rbd.name}” was saved by someone else while this edit ran. Nothing was saved: "
                            "re-read it with get kind rbd and retry.") from None
    else:
        out_rbd = rbd.model_copy(update={"name": result.name, "graph": graph})
    out = {**_rbd_brief(out_rbd)}
    if dry_run:
        out["dry_run"] = True
        out["saved"] = False
    out["applied"] = result.applied
    out.update(_rbd_outline(graph, check, include_graph))
    # Only the warnings this edit introduced: the rest were reported when the
    # diagram was created, cloned or last edited, and repeating them on every
    # small edit would cost more tokens than the edit itself.
    try:
        known = {availability_answer.agent_text(w)
                 for w in rbds_service.validate_graph(db, rbd.graph or {}, owners).get("warnings") or []}
    except Exception:  # pragma: no cover - a malformed saved draft: report everything
        noted("mcp.actions.rbd_build.edit_rbd")
        known = set()
    # A run of like blocks in series is one warning naming every block, so an
    # edit that renames or removes one block rewords it (or splits it in two).
    # Where every neighbouring pair it names was already flagged, it tells the
    # agent nothing new.
    was_flagged = {pair for ids, _ in rbd_analysis.series_redundancy_runs(rbd.graph or {})
                   for pair in zip(ids, ids[1:])}
    known |= {availability_answer.agent_text(text) for ids, text in rbd_analysis.series_redundancy_runs(graph)
              if all(pair in was_flagged for pair in zip(ids, ids[1:]))}
    unchanged = [w for w in out["warnings"] if w in known]
    if unchanged:
        out["warnings"] = [w for w in out["warnings"] if w not in known]
        out["warnings_unchanged"] = len(unchanged)
    # A saved availability simulation that matched the diagram before this
    # edit no longer does: say so once, briefly.
    saved_sim = db.rbds.find_one({"_id": rbd.id}, {"availability_cache": 1, "graph.unit": 1})
    if rbds_service.availability_outdated_by(saved_sim, rbd.graph or {}, graph, db, owners):
        out["simulation_note"] = (
            ("Saving this edit would put" if dry_run else "This edit puts")
            + " the saved availability simulation out of date; analyse rbd gives the exact figures, with "
            "simulate=true a new simulation.")
    return out
