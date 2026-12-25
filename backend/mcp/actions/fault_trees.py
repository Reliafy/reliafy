"""Fault trees: list, get, analyse, save and delete.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
from typing import Annotated, Any, Literal, Optional

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field

from backend.services import access as access_service
from backend.services import billing as billing_service
from backend.services import rbd_graph
from backend.services import rbds as rbds_service
from backend.services import samples as samples_service
from backend.services import rbd_analysis

from backend.mcp.context import _db, _reader, _url
from backend.mcp.plans import PRO_PRICE, _billing_url, _cap, _soft_refusal

from backend.mcp.actions.deletes import _sample_refusal
from backend.mcp.actions.rbd_build import _resolver
from backend.mcp.actions.rbd_design import _CUT_SET_NOTE, _DYNAMIC_NOTE, _PRIME_NOTE
from backend.mcp.actions.rbd_shapes import BlockModel
from backend.mcp import auth as _auth


# ---------------------------------------------------------------------------
# Fault trees built by hand (backend/services/fault_trees.py)
# ---------------------------------------------------------------------------


def _ft_brief(doc) -> dict:
    from backend.services import fault_trees as ft_service

    tree = doc.tree or {}
    return {"id": doc.id, "name": doc.name, **ft_service.counts(tree), "unit": tree.get("unit") or "",
            "is_sample": samples_service.is_sample(doc.owner_id), "updated_at": doc.updated_at.isoformat(),
            **({"rbd_id": doc.rbd_id} if doc.rbd_id else {}), "url": _url(f"/systems/fault-trees/{doc.id}")}


def _get_ft(db, uid: str, tree_id: str):
    from backend.services import fault_trees as ft_service

    doc = ft_service.get_tree(db, tree_id, _auth._owners(uid))
    if doc is None:
        raise ToolError("Fault tree not found (list kind fault_trees).")
    return doc


_SIMULATED_NOTE = (
    "The tree has dynamic gates (PAND, SPARE, SEQ) that share basic events: the order of failures matters, so "
    "there are no cut sets or importance measures. The top event probability is simulated (see simulation).")


def _ft_call(fn, *args, **kwargs):
    from backend.services import fault_trees as ft_service

    try:
        return fn(*args, **kwargs)
    except ft_service.FaultTreeError as exc:
        raise ToolError(str(exc)) from None


def list_fault_trees(ctx: Context) -> dict[str, Any]:
    """Saved fault trees: id, name, gate and basic-event counts, unit."""
    from backend.services import fault_trees as ft_service

    user, db = _auth._caller(ctx), _db()
    return {"fault_trees": [_ft_brief(d) for d in ft_service.list_trees(db, _auth._owners(user["uid"]))]}


def get_fault_tree(
    ctx: Context,
    fault_tree_id: Annotated[str, Field(description="A fault tree id from list kind fault_trees.")],
) -> dict[str, Any]:
    """A fault tree in the form change fault_tree_save takes (top, nodes, unit), with the basic events on
    placeholder (guessed) data and those with no data yet."""
    from backend.services import fault_trees as ft_service

    user, db = _auth._caller(ctx), _db()
    doc = _get_ft(db, user["uid"], fault_tree_id)
    return {**_ft_brief(doc), "tree": doc.tree, "placeholders": ft_service.placeholder_labels(doc.tree),
            "no_data": ft_service.missing_data_labels(doc.tree)}


def analyse_fault_tree(
    ctx: Context,
    fault_tree_id: Annotated[str, Field(description="A fault tree id from list kind fault_trees.")],
    t: Annotated[Optional[float], Field(gt=0, description=(
        "The time (the tree's unit) the tree is evaluated at; default where the top event probability is about "
        "10%. Ignored when every basic event is a fixed probability."))] = None,
    max_cut_sets: Annotated[int, Field(ge=1, le=100, description="Cut sets returned, most likely first.")] = 20,
    max_events: Annotated[int, Field(ge=1, le=100, description=(
        "Basic events returned with their importance, most critical first."))] = 15,
    include_gates: Annotated[bool, Field(description="Also return each gate's probability.")] = False,
    export_openpsa: Annotated[bool, Field(description=(
        "Also return the tree as Open-PSA MEF XML (openpsa_xml). Exponential and Weibull events keep their "
        "models; other models are written as their probability at t."))] = False,
    seed: Annotated[Optional[int], Field(ge=0, le=4294967295, description=(
        "Repeats a simulation exactly (only trees whose dynamic gates share basic events are simulated)."))] = None,
) -> dict[str, Any]:
    """A saved fault tree's top event probability (at t), minimal cut sets ranked by probability with
    share_alone (they overlap: the shares don't add up to 1), basic events by criticality with Birnbaum,
    Fussell-Vesely, RAW and RRW. The RBD fault-tree engine; exact and free. Dynamic gates (PAND, SPARE,
    SEQ) sharing basic events can only be simulated: Pro, with method simulation, a 90% range
    (top_event_range) and the seed."""
    from backend.services import fault_trees as ft_service

    user, db = _auth._caller(ctx), _db()
    doc = _get_ft(db, user["uid"], fault_tree_id)
    owners = [*_auth._owners(user["uid"]), doc.owner_id]
    entitled = billing_service.premium_compute_allowed(db, user)
    try:
        res = ft_service.analyse_for_owner(db, doc.tree, owners, t=t, simulate=entitled, seed=seed)
    except ft_service.NeedsSimulation as exc:
        if entitled:
            raise ToolError(str(exc)) from None
        _soft_refusal("pro_only")
        return {"fault_tree_id": doc.id, "name": doc.name, "url": _url(f"/systems/fault-trees/{doc.id}"),
                "available": False, "code": "pro_required",
                "message": (f"{exc} Simulating it is part of Reliafy Pro ({PRO_PRICE}), as in the app: 200,000 "
                            "simulations, the top event probability with its 90% range. Upgrade at "
                            f"{_billing_url()} (or call get kind upgrade_link). Exact trees stay free.")}
    except ft_service.FaultTreeError as exc:
        raise ToolError(str(exc)) from None
    except rbd_analysis.AnalysisError as exc:
        raise ToolError(str(exc)) from None
    events = {e["id"]: e for e in res["events"]}

    def name(eid: str) -> str:
        return str((events.get(eid) or {}).get("label") or eid)

    cuts = res["cut_sets"]
    logic = res.get("logic", "coherent")
    if logic == "non_coherent":
        ranked = sorted(res["events"], key=lambda e: -abs((e.get("importance") or {}).get("birnbaum") or 0.0))
    else:
        ranked = sorted(res["events"], key=lambda e: -((e.get("importance") or {}).get("criticality") or 0.0))
    out: dict[str, Any] = {
        "fault_tree_id": doc.id, "name": doc.name, "url": _url(f"/systems/fault-trees/{doc.id}"),
        "kind": res["kind"], "unit": res.get("unit") or None, "t": res["t"], "t_default": res["t_default"],
        "top_event_probability": res["top_event_probability"],
        "logic": logic, "method": res.get("method", "exact"),
        **({"top_event_range": res["top_event_range"], "simulation": res["simulation"]}
           if res.get("simulation") else {}),
        "n_gates": res["n_gates"], "n_events": res["n_events"],
        "cut_sets": {
            "count": cuts["count"], "complete": cuts["complete"], "basis": cuts["basis"],
            **({"max_order": cuts["max_order"]} if cuts.get("max_order") else {}),
            "probability_sum": cuts["probability_sum"],
            "listed": [{"events": [name(e) for e in c["events"]],
                        **({"not_occurred": [name(e) for e in c["not_occurred"]]} if "not_occurred" in c else {}),
                        "order": c["order"], "probability": c["probability"], "share_alone": c["share"]}
                       for c in cuts["listed"][:max_cut_sets]],
            "note": (_SIMULATED_NOTE if res.get("simulation") else
                     {"non_coherent": _PRIME_NOTE, "dynamic": _DYNAMIC_NOTE}.get(logic, _CUT_SET_NOTE)),
        },
        "events": [
            {"name": e["label"], "probability": e["probability"], "data": e.get("source"),
             **({"placeholder": True} if e.get("placeholder") else {}),
             "importance": {k: v for k, v in (e.get("importance") or {}).items() if v is not None}}
            for e in ranked[:max_events]
        ],
        "notes": res.get("notes") or [],
    }
    if res.get("placeholders"):
        out["placeholders"] = res["placeholders"]
        out["warning"] = "Some basic events use placeholder (guessed) data — results are illustrative until replaced."
    if include_gates:
        out["gates"] = [{"name": g.get("label") or g["id"], "kind": g["kind"], "k": g["k"],
                         **({"dormancy": g["dormancy"]} if "dormancy" in g else {}),
                         "probability": g["probability"]} for g in res["gates"]]
    if export_openpsa:
        from backend.services import models as models_service

        xml, notes = _ft_call(ft_service.to_openpsa, doc.name, doc.tree,
                              lambda mid: models_service.get_live_model(db, mid, owners), t=res["t"])
        out["openpsa_xml"] = xml
        out["notes"] += notes
    return out


class FtNode(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(description="Unique within the tree: letters, digits, _ - . :")
    type: Literal["gate", "event"]
    label: Optional[str] = Field(None, max_length=120, description="What it means, e.g. 'Pump A fails'.")
    gate: Optional[str] = Field(None, description=(
        "type gate: or (any input), and (all), vote (at least k), not (its one input hasn't occurred), pand (all, "
        "left to right), spare (primary then spares, basic events) or seq (basic events, in order)."))
    k: Optional[int] = Field(None, ge=1, description="gate vote: how many inputs must occur.")
    dormancy: Optional[float] = Field(None, ge=0, le=1, description="gate spare: 0 cold (default) to 1 hot.")
    inputs: Optional[list[str]] = Field(None, description=(
        "type gate: the ids of its inputs. A basic event may be under several gates (a repeated event, counted "
        "once)."))
    model: Optional[BlockModel] = Field(None, description=(
        "type event: its time to failure, as an RBD block's model (saved_model_id, or distribution_id + params)."))
    probability: Optional[float] = Field(None, ge=0, le=1, description=(
        "type event, instead of model: a fixed probability (an unavailability q)."))
    placeholder: bool = Field(False, description="True ONLY when the event's data is a guess the user must replace.")
    note: Optional[str] = Field(None, max_length=1000)


def save_fault_tree(
    ctx: Context,
    fault_tree_id: Annotated[Optional[str], Field(description=(
        "One of the user's own fault trees to replace; omit to create one."))] = None,
    name: Annotated[Optional[str], Field(max_length=200, description="The tree's name (needed to create one).")] = None,
    top: Annotated[Optional[str], Field(description="The id of the top event's gate (default the first node).")] = None,
    nodes: Annotated[Optional[list[FtNode]], Field(description=(
        "Every gate and basic event (needed to create one; replaces them all on an update)."))] = None,
    unit: Annotated[Optional[str], Field(max_length=40, description="The time unit of the models, e.g. 'hours'.")] = None,
    make_rbd: Annotated[bool, Field(description=(
        "Also save the tree as a new RBD (OR = series, AND = parallel, k of n failed = n-k+1 of n working) and "
        "link it; fixed-probability events become blocks without a model."))] = False,
) -> dict[str, Any]:
    """Create or replace a fault tree: a top event, gates (AND, OR, vote, NOT, PAND, SPARE, SEQ) and basic events, each with
    a life model or a fixed probability (guesses marked placeholder). A tree may be saved unfinished; analyse
    fault_tree says what it still needs. guide topic fault_trees has the rules."""
    from backend.services import fault_trees as ft_service

    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    existing = None
    if fault_tree_id:
        existing = _get_ft(db, uid, fault_tree_id)
        if existing.owner_id != uid:
            raise ToolError(f"“{existing.name}” is a shared sample, not yours: save a copy instead (omit fault_tree_id).")
    if existing is None and (not name or not nodes):
        raise ToolError("To create a fault tree give name and nodes (with top: the top event's gate id).")
    raw = dict(existing.tree) if existing is not None else {}
    if nodes is not None:
        raw["nodes"] = [n.model_dump(exclude_none=True) for n in nodes]
        raw["top"] = top or raw["nodes"][0]["id"]
    elif top:
        raw["top"] = top
    if unit is not None:
        raw["unit"] = unit
    owners = _auth._owners(uid)
    try:
        tree = _ft_call(ft_service.normalize_tree, raw, _resolver(db, owners))
    except rbd_graph.GraphError as exc:
        raise ToolError(str(exc)) from None
    if existing is None:
        _cap(db, user, "fault_trees", "fault trees")
    access_service.check_references(db, _reader(user), [("models", n["model"]["modelId"]) for n in tree["nodes"]
                                                        if isinstance(n.get("model"), dict)
                                                        and n["model"].get("modelId")])
    doc = ft_service.save_tree(db, name or existing.name, tree, uid,
                               tree_id=existing.id if existing is not None else None)
    out = {**_ft_brief(doc), "placeholders": ft_service.placeholder_labels(tree),
           "no_data": ft_service.missing_data_labels(tree)}
    if make_rbd:
        _cap(db, user, "rbds", "RBDs")
        graph, notes = _ft_call(ft_service.to_rbd_graph, tree, _resolver(db, owners))
        rbd = rbds_service.save_rbd(db, f"{doc.name} (from fault tree)"[:200], graph, uid)
        ft_service.link_rbd(db, doc.id, rbd.id, uid)
        out["rbd"] = {"rbd_id": rbd.id, "name": rbd.name, "url": _url(f"/systems/b/{rbd.id}"), "notes": notes}
    return out


def delete_fault_tree(
    ctx: Context,
    fault_tree_id: Annotated[str, Field(description="One of the user's own fault tree ids (list kind fault_trees).")],
) -> dict[str, Any]:
    """Permanently delete one of the user's own fault trees (an RBD made from it stays). Only on the user's
    explicit request, confirmed by name."""
    from backend.services import fault_trees as ft_service

    user, db = _auth._caller(ctx), _db()
    doc = _get_ft(db, user["uid"], fault_tree_id)
    if samples_service.is_sample(doc.owner_id):
        raise _sample_refusal("fault tree", doc.name)
    ft_service.delete_tree(db, doc.id, user["uid"])
    return {"deleted": True, "fault_tree_id": doc.id, "name": doc.name}


def _save_imported_trees(db, user, diagrams, name, save, only) -> dict[str, Any]:
    """import_rbd with as_fault_tree: each Open-PSA / Galileo top event as a fault tree."""
    from backend.services import fault_trees as ft_service

    picked = [d for d in diagrams if not only or d.name in only]
    rows, ready = [], []
    for d in picked:
        if not d.fault_tree:
            rows.append({"name": d.name, "error": "Only Open-PSA and Galileo files import as fault trees."})
            continue
        gate_tree, fixed, notes = d.fault_tree
        try:
            raw, more = ft_service.from_imported(gate_tree, fixed, str(d.graph.get("unit") or ""))
            tree = ft_service.normalize_tree(raw)
        except ft_service.FaultTreeError as exc:
            rows.append({"name": d.name, "error": str(exc)})
            continue
        title = (f"{name} — {d.name}" if name and len(picked) > 1 else name or d.name)[:200]
        ready.append((title, tree))
        rows.append({"name": title, **ft_service.counts(tree), "unit": tree["unit"] or None,
                     **({"unit_warning": "The file states no time unit: set it (change fault_tree_save unit)."}
                        if not tree["unit"] else {}), "notes": list(notes) + more})
    if save and ready:
        _cap(db, user, "fault_trees", "fault trees", n=len(ready))
        for row, (title, tree) in zip([r for r in rows if "error" not in r], ready):
            doc = ft_service.save_tree(db, title, tree, user["uid"])
            row.update(fault_tree_id=doc.id, url=_url(f"/systems/fault-trees/{doc.id}"))
    return {"saved": bool(save and ready), "fault_trees": rows}
