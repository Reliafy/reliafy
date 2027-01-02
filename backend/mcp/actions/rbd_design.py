"""RBDs: the cheapest design, comparing two diagrams, and a diagram as a fault tree.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
import json
import re
from typing import Annotated, Any, Optional

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend.services import billing as billing_service
from backend.services import models as models_service
from backend.services import rbd_compare as rbd_compare_service
from backend.services import rbd_costs
from backend.services.rbd_analysis import AnalysisError

from backend.mcp.context import _db, _url
from backend.mcp.plans import PRO_PRICE, _billing_url, _soft_refusal

from backend.mcp.actions.rbd_shapes import _get_rbd
from backend.mcp import auth as _auth


# What to send to give analyse rbd_cheapest_design what it needs (#262): the app's
# messages name its Cost & maintenance section, an agent needs the fields.
_COSTS_HOW = {
    "acquisition": "With change rbd_edit: {op: 'update_node', id: <block id>, costs: {acquisition: <price>}}.",
    "horizon": "With change rbd_edit: {op: 'set', costs: {horizon: <time, diagram unit>}} — or pass horizon here.",
    "downtime_rate": ("With change rbd_edit: {op: 'set', costs: {downtime_rate: <cost per unit time the system is "
                      "down>}}."),
}


#: The app's pointers in a refusal, which an agent can't follow (#265): it
#: gets the change rbd_edit ops instead.
_APP_POINTERS = re.compile(r"\s*\((?:in its Cost & maintenance section|double-click (?:it|a block) → Cost & "
                           r"maintenance|set it in the builder's Maintenance plan|the builder's Maintenance plan, "
                           r"or double-click a block for its costs)\)")


def _without_app_pointers(message: str) -> str:
    return _APP_POINTERS.sub("", message)


def _component_ids(graph: Optional[dict], limit: int = 8) -> str:
    ids = [n.get("id") for n in (graph or {}).get("nodes") or [] if n.get("type") == "component"]
    return ", ".join(ids[:limit]) + (f" (+{len(ids) - limit} more)" if len(ids) > limit else "")


def _cheapest_design_hint(message: str, graph: Optional[dict] = None) -> str:
    """analyse rbd_cheapest_design's refusal, with the change rbd_edit op that supplies what's
    missing (and no pointer into the app)."""
    message = _without_app_pointers(message)
    if "purchase price" in message:
        ids = _component_ids(graph)
        return f"{message} {_COSTS_HOW['acquisition']}" + (f" Component block ids: {ids}." if ids else "")
    if "the horizon" in message:
        return f"{message} {_COSTS_HOW['horizon']}"
    return message


#: Stand-ins in the change rbd_edit ops a refusal gives, for the values to fill in.
_TEST_COST = "<cost per test>"
_DOWNTIME_RATE = "<cost per unit time the whole system is down>"


def _ops_text(ops: list[dict]) -> str:
    return json.dumps(ops, ensure_ascii=False)


def _intervals_hint(message: str, graph: dict) -> str:
    """analyse rbd_optimise_intervals' refusal (#265) with the exact change rbd_edit
    ops that supply what's missing — field names and the blocks' own
    schedules (update_node replaces a whole schedule, so each op carries it) —
    and no pointer into the app."""
    from backend.services import rbd_intervals

    message = _without_app_pointers(message)
    found = rbd_intervals.maintained(graph)
    nodes = {n.get("id"): (n.get("data") or {}) for n in graph.get("nodes") or []}

    def schedule_op(row: dict, key: str, extra: dict, drop=()) -> dict:
        own = (nodes.get(row["id"]) or {}).get(key)
        spec = {k: v for k, v in (own if isinstance(own, dict) else {}).items()
                if v not in (None, "") and k not in drop}
        return {"op": "update_node", "id": row["id"], key: {**spec, **extra}}

    if "Nothing is priced" in message:
        ops = [schedule_op(r, "inspection", {"cost": _TEST_COST}) for r in found["proof_test"][:6]]
        ops += [schedule_op(r, "preventive", {"cost": "<cost per replacement>"}) for r in found["replacement"][:6]]
        ops.append({"op": "set", "costs": {"downtime_rate": _DOWNTIME_RATE}})
        return (f"{message} With change rbd_edit, price the tests or replacements (each op carries the block's own "
                f"schedule, which update_node replaces whole) and/or the system downtime cost — any one is enough: "
                f"{_ops_text(ops)}. A block's repair costs are update_node costs: {{repair, replace}}.")
    if "tests miss some failures" in message:
        ops = [schedule_op(r, "inspection", {}, drop=("coverage", "full_test")) for r in found["partial"][:6]]
        return (f"{message} With change rbd_edit, full-coverage proof tests (coverage and full_test left out): "
                f"{_ops_text(ops)}.")
    if message.startswith("No block has"):
        ids = _component_ids(graph)
        ops = [{"op": "update_node", "id": "<block id>", "inspection": {"interval": "<time between tests>",
                                                                         "cost": _TEST_COST}},
               {"op": "update_node", "id": "<block id>", "preventive": {"policy": "age",
                                                                        "interval": "<replacement age>",
                                                                        "cost": "<cost per replacement>"}}]
        return (f"{message} With change rbd_edit: proof tests (hidden failures) {_ops_text(ops[:1])}, or age replacement "
                f"{_ops_text(ops[1:])}." + (f" Component block ids: {ids}." if ids else ""))
    return message


def cheapest_design(
    ctx: Context,
    rbd_id: Annotated[str, Field(description="A repairable RBD id from list kind rbds.")],
    horizon: Annotated[Optional[float], Field(gt=0, description=(
        "How long the system is owned (diagram unit); default the diagram's own horizon."))] = None,
    min_availability: Annotated[Optional[float], Field(gt=0, lt=1, description=(
        "Only designs at least this available in the long run, e.g. 0.9995."))] = None,
    blocks: Annotated[Optional[list[str]], Field(max_length=rbd_costs.MAX_BLOCKS, description=(
        "Component block ids that may be given copies one at a time; default every block with a purchase price "
        "(outside the trains). [] with trains: copy the trains alone."))] = None,
    discount_rate: Annotated[Optional[float], Field(ge=0, le=100, description=(
        "Percent a year (7 = 7%; 0 = undiscounted): the totals are present values and the design with the "
        "lowest is chosen. Default the diagram's own discount rate."))] = None,
    trains: Annotated[Optional[dict[str, list[str]]], Field(max_length=rbd_costs.MAX_TRAINS, description=(
        "Trains copied whole, {name: [block ids]}: each a chain of blocks in series (a pump with its valve and "
        "motor) whose last block feeds one node. A copy is another path alongside the train into that node, "
        "so copies of a train into a 2-out-of-3 vote make it 2-out-of-4 (\"should we add a fourth pump "
        "train?\"). Name one of identical trains; at least one of its blocks needs a purchase price."))] = None,
    horizons: Annotated[Optional[list[float]], Field(max_length=6, description=(
        "Other ownership horizons to price the choice over (diagram unit), e.g. [43800, 175200] for 5 and 20 "
        "years in hours; default 5, 10 and 20 years in a calendar unit. by_horizon gives the cheapest design "
        "at each, and for ever (the net present cost) when discounted."))] = None,
) -> dict[str, Any]:
    """The redundancy that owns a repairable diagram at the lowest total cost: active copies of
    priced blocks (and of whole trains) weighed against the downtime they save, optionally keeping
    min_availability; the design as drawn and the cheapest side by side, the copies and the saving, over several
    horizons (by_horizon). Needs block costs.acquisition prices, costs.horizon and costs.downtime_rate (change rbd_edit
    update_node / set; a refusal gives the op). Nothing is saved: add the copies with change rbd_edit. Pro."""
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    rbd = _get_rbd(db, uid, rbd_id)
    graph = rbd.graph or {}
    head = {"rbd_id": rbd.id, "name": rbd.name, "url": _url(f"/systems/b/{rbd.id}")}
    if not graph.get("repairable"):
        raise ToolError(f"“{rbd.name}” is non-repairable (analysed for reliability): the cheapest design prices "
                        "a repairable diagram's ownership. Its redundancy for reliability is the app's Design tab.")
    if not billing_service.premium_compute_allowed(db, user):
        _soft_refusal("pro_only")
        return {**head, "available": False, "code": "pro_required",
                "message": (f"The cheapest design is part of Reliafy Pro ({PRO_PRICE}), "
                            f"as in the app — upgrade at {_billing_url()} (or call get kind upgrade_link). "
                            "analyse rbd's exact availability and cost figures stay free.")}
    owners = [*_auth._owners(uid), rbd.owner_id]
    try:
        result = rbd_costs.cheapest_design(
            graph, lambda mid: models_service.get_live_model(db, mid, owners), horizon=horizon,
            min_availability=min_availability, blocks=blocks, discount_rate=discount_rate, trains=trains,
            horizons=horizons)
    except AnalysisError as exc:
        raise ToolError(_cheapest_design_hint(str(exc), graph)) from None
    keep = ("unit", "horizon", "min_availability", "discount_rate", "method", "max_copies", "current", "saving",
            "changed", "note")
    out = {**head, "available": True, **{k: result[k] for k in keep}}
    if result.get("common_cause"):
        # Whether the designs were scored with the common-cause groups (#226).
        out["common_cause"] = result["common_cause"]
    if out.get("note") and "no system downtime cost" in out["note"]:
        out["note"] += " " + _COSTS_HOW["downtime_rate"]
    out["present_value"] = result["discount_rate"] is not None
    out["design"] = {k: v for k, v in result["design"].items() if k != "units"}
    if result.get("by_horizon"):
        # The choice over several horizons (#319); horizon None is endless (the net present cost).
        out["by_horizon"] = [
            {**{k: r.get(k) for k in ("horizon", "years", "endless", "current_total", "design_total", "saving",
                                      "availability", "error") if r.get(k) is not None or k == "horizon"},
             # Block ids (a train by its name), as design.blocks and design.trains name them.
             "copies": {(c["label"] if c["train"] else c["id"]): c["copies"] for c in r.get("copies") or []}}
            for r in result["by_horizon"]["rows"]]
    return out


def compare_rbds(
    ctx: Context,
    rbd_id: Annotated[str, Field(description="Design A: a repairable RBD id from list kind rbds.")],
    other_rbd_id: Annotated[str, Field(description=(
        "Design B: another repairable RBD id — typically a copy of A with one change (change rbd_clone, then change rbd_edit)."))],
    t_max: Annotated[Optional[float], Field(gt=0, description=(
        "The window both are compared over, from new (diagram unit); default the longer of their automatic "
        "windows."))] = None,
) -> dict[str, Any]:
    """Is design B (other_rbd_id) better than A? The difference in mean availability over a
    window from new (exact where both have exact values, else paired simulations with an interval), both long-run
    availabilities and, when priced, the difference in what owning each costs. Typically B is A cloned with one
    change. Pro."""
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    a = _get_rbd(db, uid, rbd_id)
    b = _get_rbd(db, uid, other_rbd_id)
    head = {"rbd_id": a.id, "other_rbd_id": b.id, "url": _url(f"/systems/b/{a.id}")}
    for doc in (a, b):
        if not (doc.graph or {}).get("repairable"):
            raise ToolError(f"“{doc.name}” is non-repairable (analysed for reliability): only repairable "
                            "(availability) diagrams are compared.")
    if not billing_service.premium_compute_allowed(db, user):
        _soft_refusal("pro_only")
        return {**head, "available": False, "code": "pro_required",
                "message": (f"Comparing designs is part of Reliafy Pro ({PRO_PRICE}), "
                            f"as in the app — upgrade at {_billing_url()} (or call get kind upgrade_link). analyse "
                            "rbd on each design stays free.")}
    try:
        result = rbd_compare_service.compare_graphs(db, a.graph or {}, b.graph or {}, [*_auth._owners(uid), a.owner_id],
                                                    [*_auth._owners(uid), b.owner_id], t_simulation=t_max)
    except AnalysisError as exc:
        raise ToolError(str(exc)) from None
    result["designs"]["a"]["name"] = a.name
    result["designs"]["b"]["name"] = b.name
    keep = ("unit", "t_simulation", "horizon_shortened", "method", "designs", "differences", "output", "cost_note",
            "n_simulations", "common_random_numbers", "shared_blocks")
    return {**head, "available": True, **{k: result[k] for k in keep if result.get(k) is not None}}


def _fault_tree_name(row: dict) -> str:
    """An event's (or gate's) label with the sub-systems it sits in."""
    return " › ".join([*(row.get("path") or []), str(row.get("label") or row.get("id"))])


#: What a cut set's share is, and why the shares don't add up (#262).
_CUT_SET_NOTE = (
    "share_alone is one cut set's probability divided by the top event's, as if it were the only way to fail. "
    "Cut sets overlap (they share events and can occur together), so the shares don't add up to 1 and "
    "probability_sum, the rare-event approximation over the cut sets, can exceed top_event_probability. "
    "`share` is the same number under its old name.")
#: With NOT gates the cut sets are prime implicants; with dynamic gates there are none.
_PRIME_NOTE = (
    "The tree has NOT gates, so these are prime implicants, not minimal cut sets: each is the events that occur "
    "(events) with those that must NOT occur (not_occurred). Importance is Birnbaum (negative when an event "
    "occurring makes the top event less likely) and the top event given each event occurred or not.")
_DYNAMIC_NOTE = (
    "The tree has dynamic gates (PAND, SPARE, SEQ): the order of failures matters, so there are no cut sets or "
    "importance measures. The top event probability is by numerical integration over the events' distributions.")


def rbd_fault_tree(
    ctx: Context,
    rbd_id: Annotated[str, Field(description="An RBD id from list kind rbds.")],
    t: Annotated[Optional[float], Field(gt=0, description=(
        "Non-repairable diagrams: the time (diagram unit) the tree is evaluated at; default the time the "
        "system reliability falls to 90%. Ignored for a repairable diagram (steady state)."))] = None,
    max_cut_sets: Annotated[int, Field(ge=1, le=100, description="Cut sets returned, most likely first.")] = 20,
    max_events: Annotated[int, Field(ge=1, le=100, description=(
        "Basic events returned with their importance, most critical first."))] = 15,
    include_gates: Annotated[bool, Field(description=(
        "Also return the gates (AND / OR / VOTE with their inputs). Default: just the top event, cut sets, "
        "events and common causes."))] = False,
) -> dict[str, Any]:
    """The diagram as a fault tree: the top event probability (F(t) at t, or a repairable
    diagram's long-run unavailability), minimal cut sets ranked by probability with share_alone (they overlap: the
    shares don't add up to 1), basic events by criticality with Birnbaum, Fussell-Vesely, RAW and RRW, and each
    common-cause group's shared cause. Exact and free."""
    from backend.services import rbd_fault_tree as fault_tree_service

    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    rbd = _get_rbd(db, uid, rbd_id)
    graph = rbd.graph or {}
    owners = [*_auth._owners(uid), rbd.owner_id]
    res = fault_tree_service.fault_tree_for_owner(db, graph, owners, t=None if graph.get("repairable") else t)
    events = {e["id"]: e for e in res["events"]}

    def cut_row(c: dict) -> dict:
        # share_alone (#262): the cut set's own probability over the top
        # event's; `share` is the same number under its old name.
        return {"events": [_fault_tree_name(events.get(e, {"id": e})) for e in c["events"]], "order": c["order"],
                "probability": c["probability"], "share_alone": c["share"], "share": c["share"],
                "common_cause": any((events.get(e) or {}).get("node_type") == "ccf" for e in c["events"])}

    ranked = sorted(res["events"], key=lambda e: -((e.get("importance") or {}).get("criticality") or 0.0))
    cuts = res["cut_sets"]
    out: dict[str, Any] = {
        "rbd_id": rbd.id, "name": rbd.name, "url": _url(f"/systems/b/{rbd.id}"),
        "kind": res["kind"], "unit": res.get("unit") or None,
        "top_event_probability": res["top_event_probability"],
        "n_gates": res["n_gates"], "n_events": res["n_events"],
        "cut_sets": {
            "count": cuts["count"], "complete": cuts["complete"], "basis": cuts["basis"],
            **({"max_order": cuts["max_order"]} if cuts.get("max_order") else {}),
            "probability_sum": cuts["probability_sum"],
            "listed": [cut_row(c) for c in cuts["listed"][:max_cut_sets]],
            "note": _CUT_SET_NOTE,
        },
        "events": [
            {"name": _fault_tree_name(e), "kind": e.get("node_type"), "probability": e["probability"],
             **({"pinned": e["pinned"]} if e.get("pinned") else {}),
             "importance": {k: v for k, v in (e.get("importance") or {}).items() if v is not None}}
            for e in ranked[:max_events]
        ],
        "common_cause": [
            {"members": g["members"], **({"in": " › ".join(g["path"])} if g.get("path") else {}),
             "beta": g["beta"], "basis": g["basis"], "probability": g["probability"], "share": g["share"]}
            for g in res.get("common_cause") or []
        ],
        "notes": res.get("notes") or [],
    }
    if res["kind"] == "reliability":
        out["t"], out["t_default"] = res["t"], res["t_default"]
        out["reliability"] = None if res["top_event_probability"] is None else 1.0 - res["top_event_probability"]
    else:
        out["unavailability"] = res.get("unavailability")
    if include_gates:
        out["gates"] = [
            {"id": g["id"], "kind": g["kind"], "k": g["k"], **({"label": g["label"]} if g.get("label") else {}),
             "probability": g["probability"],
             "inputs": [i["id"] if i["kind"] == "gate" else _fault_tree_name(events.get(i["id"], {"id": i["id"]}))
                        for i in g["inputs"]]}
            for g in res["gates"]
        ]
    return out
