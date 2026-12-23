"""Persistence for saved reliability block diagrams (RBDs)."""

from __future__ import annotations

import hashlib
import json
import math
import threading
import uuid
from collections import OrderedDict
from datetime import datetime, timezone

from backend.services import access
from backend.db import from_doc, to_doc
from backend.schema import Rbd
from backend.services import models as models_service
from backend.services import rbd_analysis
from backend.units import canonical_unit
from backend.services.access import list_query as _list_query



class RbdNotFound(KeyError):
    """Raised when an RBD id is unknown."""


def _drawn(graph: dict | None) -> str:
    """What makes a diagram the one it is, to compare two: its blocks with their place and settings, its
    connections and its own settings, as the builder's own check does (``rbdSaveSnapshot``). Not what was
    typed on its Design and Targets tabs, nor what the canvas adds on a save (a block's size on screen,
    which one is selected), which made the first of those saves look like an edit."""
    graph = graph or {}

    def place(v):
        return round(v * 2) / 2 if isinstance(v, (int, float)) and math.isfinite(v) else v

    def rows(key, read):
        return [read(x) for x in graph.get(key) or [] if isinstance(x, dict)]

    nodes = rows("nodes", lambda n: [n.get("id"), n.get("type"), place((n.get("position") or {}).get("x")),
                                     place((n.get("position") or {}).get("y")), n.get("parentNode") or n.get("parentId"),
                                     n.get("data") or None])
    edges = rows("edges", lambda e: [e.get("source"), e.get("target"), e.get("sourceHandle"), e.get("targetHandle"),
                                     e.get("data") or None])
    settings = {k: v for k, v in graph.items() if k not in ("nodes", "edges", "tab_settings") and v}
    return json.dumps([nodes, edges, settings], sort_keys=True, default=str)


def last_edited(doc) -> tuple:
    """(when, by whom) the diagram itself was last changed. Prices typed on its Design tab are kept
    with it, and that save isn't an edit: a design looked changed after its review. ``doc``: the
    stored document or an :class:`Rbd`."""
    get = doc.get if isinstance(doc, dict) else lambda k: getattr(doc, k, None)
    edited, saved = get("edited"), get("updated_at")
    if edited and access.timestamps_match(saved, edited["saved_at"]):
        at = edited["at"]  # MongoDB gives it back without its zone
        return at.replace(tzinfo=timezone.utc) if at.tzinfo is None else at, edited.get("by")
    return saved, get("updated_by")


def save_rbd(db, name: str, graph: dict, owner_id: str, rbd_id: str | None = None,
             expected_updated_at: str | None = None) -> Rbd:
    """Create a new RBD or update an existing owned one (when ``rbd_id`` given).

    ``expected_updated_at`` (the isoformat the client loaded) makes the update
    optimistic: a mismatch raises :class:`access.EditConflict` instead of
    overwriting another editor's save. The write is conditional on the stamp
    it checked, so a save racing in between conflicts too. A graph over the
    size or unit-count limits raises
    :class:`backend.services.rbd_graph.GraphError`.
    """
    from backend.services.rbd_graph import check_limits, listed_params

    check_limits(graph)
    graph = listed_params(graph)
    existing = db.rbds.find_one({"_id": rbd_id, "owner_id": owner_id}) if rbd_id else None
    # One spelling per known unit (#265), keeping an existing diagram's own.
    unit = stored_unit(graph.get("unit"), (existing or {}).get("graph"))
    if unit != (graph.get("unit") or ""):
        graph = {**graph, "unit": unit}
    if rbd_id:
        if existing is not None:
            query = {"_id": rbd_id, "owner_id": owner_id}
            if expected_updated_at and existing.get("updated_at") is not None:
                if not access.timestamps_match(existing["updated_at"], expected_updated_at):
                    raise access.EditConflict()
                query["updated_at"] = existing["updated_at"]
            rbd = from_doc(Rbd, existing)
            rbd.name = name
            rbd.graph = graph
            rbd.updated_at = access.next_updated_at(existing.get("updated_at"))
            rbd.edited = None
            if name == existing.get("name") and _drawn(graph) == _drawn(existing.get("graph")):
                at, by = last_edited(existing)
                rbd.edited = {"at": at, "by": by, "saved_at": rbd.updated_at}
            result = db.rbds.update_one(
                query, {"$set": {"name": name, "graph": graph, "updated_at": rbd.updated_at, "edited": rbd.edited}},
            )
            if result.matched_count == 0:
                raise access.EditConflict()
            return rbd

    rbd = Rbd(id=uuid.uuid4().hex, name=name, owner_id=owner_id, graph=graph)
    db.rbds.insert_one(to_doc(rbd))
    return rbd


def list_rbds(db, owner_id: str | list[str], hidden=frozenset(), shared=frozenset()) -> list[Rbd]:
    """The owner's RBDs plus the shared samples, minus hidden samples."""
    return [
        from_doc(Rbd, r)
        for r in db.rbds.find(
            _list_query(owner_id, shared)
        ).sort("created_at", -1)
        if r["_id"] not in hidden
    ]


#: How a block built by "Build from what's inside" before blocks were marked names its sub-diagram.
_BUILT_SUB_SOURCE = "Its own RBD, built from"


def list_parents(rows: list[Rbd]) -> dict[str, str]:
    """For the RBD list: diagram id -> the diagram it's listed under, among ``rows``.

    A sub-diagram Build from what's inside made for a sub-assembly (its block marked
    ``sub_diagram``, or, built before that, said so in its ``model_source``) goes under the diagram
    whose block it is; a mission's own RBD copied from a position's diagram (``mission_of.from_rbd``)
    under that one. Diagrams linked as blocks by hand stay top-level. Never a loop."""
    from backend.services import rbd_missions

    ids = {r.id for r in rows}
    parent: dict[str, str] = {}
    for r in rows:
        for n in (r.graph or {}).get("nodes") or []:
            data = (n.get("data") if isinstance(n, dict) else None) or {}
            ref = data.get("rbd") if isinstance(data.get("rbd"), dict) else {}
            sub = str(ref.get("id") or "")
            built = data.get("sub_diagram") is True or str(data.get("model_source") or "").startswith(_BUILT_SUB_SOURCE)
            if sub and built and sub in ids and sub != r.id:
                parent.setdefault(sub, r.id)
        owner = rbd_missions.mission_of(r.graph or {}) or {}
        src = owner.get("from_rbd")
        if src and src in ids and src != r.id:
            parent.setdefault(r.id, src)
    looped = set()  # a loop (A under B under A) leaves every diagram in it at the top
    for rid in parent:
        seen, at = [rid], parent.get(rid)
        while at is not None and at not in seen:
            seen.append(at)
            at = parent.get(at)
        if at is not None:
            looped.update(seen[seen.index(at):])
    return {k: v for k, v in parent.items() if k not in looped}


def get_rbd(db, rbd_id: str, owner_id: str | list[str]) -> Rbd | None:
    """Fetch an RBD by id. Shared sample RBDs are visible to every owner. Blocks linked to a saved
    model come back on the model's current fit (:mod:`backend.services.rbd_live_models`)."""
    from backend.services import rbd_live_models

    doc = db.rbds.find_one({"_id": {"$eq": str(rbd_id)}, "owner_id": {"$in": access.owner_in(owner_id)}})
    return from_doc(Rbd, rbd_live_models.refresh_doc(db, doc, access.owner_in(owner_id)))


def rename_rbd(db, rbd_id: str, name: str, owner_id: str) -> Rbd:
    rbd = get_rbd(db, rbd_id, owner_id)
    if rbd is None or rbd.owner_id != owner_id:
        raise RbdNotFound(rbd_id)
    rbd.name = name
    rbd.updated_at = access.next_updated_at(rbd.updated_at)
    db.rbds.update_one(
        {"_id": rbd_id, "owner_id": owner_id},
        {"$set": {"name": name, "updated_at": rbd.updated_at}},
    )
    return rbd


def delete_rbd(db, rbd_id: str, owner_id: str) -> None:
    result = db.rbds.delete_one({"_id": rbd_id, "owner_id": owner_id})
    if result.deleted_count == 0:
        raise RbdNotFound(rbd_id)
    # Its outage logs go with it (they mean nothing without the diagram).
    db.outage_logs.delete_many({"rbd_id": rbd_id, "owner_id": owner_id})


# Node-data keys that reference the owner's other saved artifacts by id. A
# public viewer can't open them, so the ids are dropped from the shared graph;
# the analysis (which needs them) runs server-side before the graph goes out.
_REFERENCE_KEYS = ("modelId", "model_id")


def public_graph(graph: dict) -> dict:
    """The graph as shown to an anonymous viewer.

    Life/repair models keep the distribution and parameters stored on the node
    (that is what the canvas renders) but lose their saved-model id; nested
    sub-system blocks keep the name but lose the RBD id. Proportional-hazards
    and non-parametric nodes carry no parameters on the node — the viewer sees
    their name and covariates while the analysis resolves the fit server-side.
    """

    def _model(m):
        if not isinstance(m, dict):
            return m
        return {k: v for k, v in m.items() if k not in _REFERENCE_KEYS}

    nodes = []
    for n in graph.get("nodes") or []:
        data = dict(n.get("data") or {})
        for key in ("model", "repair"):
            if key in data:
                data[key] = _model(data[key])
        if isinstance(data.get("rbd"), dict):
            data["rbd"] = {"name": data["rbd"].get("name")}
        nodes.append({**n, "data": data})
    # The Design and Targets tabs' settings (prices, targets) stay with the diagram's own people.
    return {**{k: v for k, v in graph.items() if k != "tab_settings"}, "nodes": nodes}


def resolvers(db, owner_id):
    """``(resolve_subsystem, resolve_model)`` in the caller's scope: a nested diagram's graph, and a
    saved model's live fit (``alt:<id>``: an accelerated life model, for a block at a stress)."""

    def resolve_subsystem(sub_id: str) -> dict | None:
        sub = get_rbd(db, sub_id, owner_id)
        return sub.graph if sub is not None else None

    def resolve_model(model_id: str) -> dict | None:
        if str(model_id).startswith("alt:"):  # a block on an ALT model at a stress (covariate_binding)
            from backend.services import alt as alt_service

            ref = str(model_id)[4:]
            doc = alt_service.get_model(db, ref, owner_id)
            live = alt_service.get_live_model(db, ref, owner_id) if doc is not None else None
            return {"model": live, "name": doc.name, "unit": (doc.results or {}).get("unit")} if live is not None else None
        return models_service.get_live_model(db, model_id, owner_id)

    return resolve_subsystem, resolve_model


def bind_covariates(db, owner_id, graph: dict, covariates: dict | None = None) -> tuple[dict, dict | None]:
    """Blocks whose covariates were left open at their position, made concrete from the blocks'
    and the diagram's values (backend/services/covariate_binding.py). Raises AnalysisError naming
    every block that still needs a value. Blocks linked to a saved model are put on its current
    fit first (rbd_live_models)."""
    from backend.services import covariate_binding, rbd_live_models

    # Every graph sent for analysis passes here: blocks linked to a saved model take its current fit.
    graph = rbd_live_models.refresh(db, graph, owner_id)
    graph, covariates, needs = covariate_binding.bind_graph(
        graph, lambda b: covariate_binding.inputs_of(b, db, owner_id), covariates)
    if needs:
        raise rbd_analysis.AnalysisError("Set the covariates these blocks need first: " + "; ".join(needs) + ".")
    return graph, covariates


def analyze_graph(
    db,
    graph: dict,
    owner_id: str,
    t_max: float | None = None,
    covariates: dict | None = None,
    conditional_age: float | None = None,
    n_simulations: int | None = None,
    at_times=None,
    band: dict | None = None,
    state: dict | None = None,
    current_state: dict | None = None,
    target_reliability: float | None = None,
    time_budget_s: float | None = None,
    seed: int | None = None,
    max_replications: int | None = None,
    evaluate_at: float | None = None,
) -> dict:
    """Run the RePyability reliability analysis for a graph.

    Sub-system nodes are resolved against the caller's saved RBDs, so a diagram
    can embed previously saved diagrams as nested blocks. Resolution is scoped
    to ``owner_id`` so a graph can't reference another user's RBDs/models.
    ``t_max`` is the upper limit of the time axis. ``covariates`` maps node id ->
    covariate values for proportional-hazards nodes. ``conditional_age``
    conditions the curves on having already survived to that age.
    ``at_times`` (non-repairable) adds the system reliability evaluated
    exactly at those times. ``band`` (``{"level": 0.9}``) adds a confidence band from the fitted blocks'
    parameter uncertainty (non-repairable diagrams only). ``state`` (repairable, canonical: see
    :func:`rbd_analysis.parse_current_state`) starts the availability simulation from the blocks'
    current states. ``current_state`` (non-repairable, raw: see
    :func:`rbd_analysis.parse_nonrepairable_state`) analyses the diagram as of
    now — failed and aged blocks — and ``target_reliability`` adds its design
    life (#173). ``time_budget_s`` / ``seed`` / ``max_replications``
    (repairable) make a quick, time-capped availability run (#147).
    ``evaluate_at`` (non-repairable) is the time the importance measures and
    the common-cause comparison are worked out at; left out, the default
    (the time the system reliability falls to 90%).
    """

    resolve_subsystem, resolve_model = resolvers(db, owner_id)
    graph, covariates = bind_covariates(db, owner_id, graph, covariates)

    # A repairable diagram is a distinct modelling choice: it reports
    # availability (uptime) rather than a reliability curve.
    if graph.get("repairable"):
        return rbd_analysis.analyze_availability(
            graph, resolve_model=resolve_model, t_simulation=t_max,
            n_simulations=n_simulations, state=state, time_budget_s=time_budget_s,
            seed=seed, max_replications=max_replications,
        )

    return rbd_analysis.analyze(
        graph,
        resolve_subsystem=resolve_subsystem,
        t_max=t_max,
        covariates=covariates,
        resolve_model=resolve_model,
        conditional_age=conditional_age,
        at_times=at_times,
        band=band,
        current_state=current_state,
        target_reliability=target_reliability,
        evaluate_at=evaluate_at,
    )


def first_failure_graph(
    db,
    graph: dict,
    owner_id,
    t_max: float | None = None,
    covariates: dict | None = None,
    band: dict | None = None,
    current_state: dict | None = None,
    target_reliability: float | None = None,
    evaluate_at: float | None = None,
    at_times=None,
    simulation: dict | None = None,
) -> dict:
    """A repairable diagram's reliability: the time to its first system failure, from new or from
    ``current_state`` (:func:`rbd_first_failure.first_failure`), resolved in ``owner_id``'s scope as
    :func:`analyze_graph` resolves a diagram. ``simulation`` lets a diagram with no exact route be
    simulated; None raises :class:`rbd_first_failure.NeedsSimulation` for it."""
    from backend.services import rbd_first_failure

    resolve_subsystem, resolve_model = resolvers(db, owner_id)
    graph, covariates = bind_covariates(db, owner_id, graph, covariates)
    return rbd_first_failure.first_failure(
        graph, resolve_subsystem=resolve_subsystem, resolve_model=resolve_model, covariates=covariates,
        t_max=t_max, band=band, current_state=current_state, target_reliability=target_reliability,
        evaluate_at=evaluate_at, at_times=at_times, simulation=simulation)


def analyze_rbd(
    db,
    rbd_id: str,
    owner_id: str,
    t_max: float | None = None,
    covariates: dict | None = None,
    conditional_age: float | None = None,
) -> dict:
    """Load a saved owned RBD and analyse it."""
    rbd = get_rbd(db, rbd_id, owner_id)
    if rbd is None:
        raise RbdNotFound(rbd_id)
    return analyze_graph(
        db,
        rbd.graph or {},
        owner_id,
        t_max=t_max,
        covariates=covariates,
        conditional_age=conditional_age,
    )


def _export_resolvers(db, owner_id):
    """``(resolve_model, resolve_subsystem)`` for the exports, scoped to
    ``owner_id``: a saved model as its stored fit summary (no re-fit), a
    sub-system as its graph."""

    def resolve_subsystem(sub_id: str) -> dict | None:
        sub = get_rbd(db, sub_id, owner_id)
        return sub.graph if sub is not None else None

    def resolve_model(model_id: str) -> dict | None:
        model = models_service.get_model(db, model_id, owner_id)
        if model is None:
            return None
        results = model.results or {}
        spec = model.spec or {}
        return {
            "name": model.name,
            "kind": results.get("kind") or model.kind,
            "distribution_id": results.get("distribution_id") or model.distribution_id,
            "distribution": results.get("distribution"),
            "params": results.get("params") or [],
            "extras": results.get("extras"),
            "unit": results.get("unit"),
            "base_distribution_id": results.get("base_distribution_id"),
            # A Bayesian update's recipe (the history and the prior): the downloads refit it and
            # use its posterior predictive, as the analysis does, not its parameters' middle values.
            **({"bayes": {"distribution_id": spec.get("distribution_id") or model.distribution_id,
                          "unit": spec.get("unit") or None, **spec["bayes"]}}
               if spec.get("method") == "bayesian_update" and spec.get("bayes") else {}),
        }

    return resolve_model, resolve_subsystem


def export_json(db, name: str, graph: dict, owner_id) -> tuple[str, str]:
    """Render a diagram as RePyability JSON (``rbd_from_json`` loads it; a
    Reliafy import restores it). Returns ``(filename, text)``; raises
    :class:`backend.services.rbd_json.ExportError` (user-facing) for blocks
    the format can't hold. Resolution as in :func:`export_python`."""
    from backend.services import rbd_json

    resolve_model, resolve_subsystem = _export_resolvers(db, owner_id)
    doc = rbd_json.to_document(graph or {}, name, resolve_model=resolve_model,
                               resolve_subsystem=resolve_subsystem)
    return rbd_json.filename(name), rbd_json.to_json(doc)


def export_python(db, name: str, graph: dict, owner_id, evaluate_at=None, window=None) -> tuple[str, str]:
    """Render a diagram as a standalone SurPyval + RePyability script.

    Returns ``(filename, source)``. Sub-systems and saved-model references
    resolve exactly as :func:`analyze_graph` resolves them — scoped to
    ``owner_id`` — so the script rebuilds what the viewer's analysis uses.
    Saved models are read from their stored fit summary (no re-fit): the
    block's own stored parameters are what the analysis uses, and the summary
    only fills in what a block lacks. ``window`` is the one an availability diagram's figures cover
    (:func:`last_window`).
    """
    from backend.services import rbd_export

    resolve_model, resolve_subsystem = _export_resolvers(db, owner_id)
    source = rbd_export.to_python(
        graph or {},
        name,
        resolve_model=resolve_model,
        resolve_subsystem=resolve_subsystem,
        evaluate_at=evaluate_at,
        window=window,
    )
    return rbd_export.filename(name), source


def validate_graph(db, graph: dict, owner_id: str) -> dict:
    """Check whether a graph is a valid, analytically solvable RBD."""

    def resolve_subsystem(sub_id: str) -> dict | None:
        sub = get_rbd(db, sub_id, owner_id)
        return sub.graph if sub is not None else None

    # #160: a network has its own check; a phased mission's problems are warnings.
    from backend.services import rbd_live_models, rbd_network, rbd_phases

    # A block linked by id alone (an agent's wear_model_id) is checked on its model's current fit.
    graph = rbd_live_models.refresh(db, graph, owner_id)

    if rbd_network.is_network(graph):
        return _with_placeholders(rbd_network.validate(graph, resolve_subsystem=resolve_subsystem), graph,
                                  resolve_subsystem)
    out = rbd_analysis.validate_graph(graph, resolve_subsystem=resolve_subsystem)
    extra = rbd_phases.validation_warnings(graph)
    out = {**out, "warnings": [*(out.get("warnings") or []), *extra]} if extra else out
    return _with_placeholders(out, graph, resolve_subsystem)


def _with_placeholders(check: dict, graph: dict, resolve_subsystem) -> dict:
    """A check plus ``placeholder_blocks`` (rbd_placeholders.summary: the basic blocks, at any
    depth, that are placeholders) where there are any, so the Calculator counts the blocks inside
    sub-systems too."""
    from backend.services import rbd_placeholders

    held = rbd_placeholders.summary(rbd_placeholders.tally(graph, resolve_subsystem))
    return {**check, "placeholder_blocks": held} if held else check


def with_series_hints(check: dict, graph: dict) -> dict:
    """A check plus ``series_hints``: which of its warnings are the "like blocks wired in series"
    hints, so the app can fold several of them into one line, and ``series_runs`` ([{ids, message}]):
    each hint's blocks, for the builder's "Both needed" answer. Left out where there are none."""
    runs = rbd_analysis.series_redundancy_runs(graph or {})
    hints = {text for _, text in runs}
    found = [w for w in check.get("warnings") or [] if w in hints]
    if not found:
        return check
    # Each hint's blocks, in order: the builder offers "Both needed" on it (data.all_needed).
    told = [{"ids": list(ids), "message": text} for ids, text in runs if text in found]
    return {**check, "series_hints": found, "series_runs": told}


def validate_rbd(db, rbd_id: str, owner_id: str) -> dict:
    """Load a saved owned RBD and validate it."""
    rbd = get_rbd(db, rbd_id, owner_id)
    if rbd is None:
        raise RbdNotFound(rbd_id)
    return validate_graph(db, rbd.graph or {}, owner_id)


# ---- Saved availability results -------------------------------------------
#
# The Monte-Carlo availability simulation (repairable diagrams) is CPU-heavy
# and a paid feature, so its result is saved on the RBD document as
#
#     availability_cache = {"key", "result", "computed_at", "computed_by"}
#
# ``key`` is a hash of everything the analysis depends on; moving a block on
# the canvas (or any other UI-only change) leaves it unchanged, while editing
# a parameter, a label, or a connection invalidates it. Free users and public
# links only ever *read* a matching entry.

# Node fields React Flow / the builder add for display only. Nodes are reduced
# to id/type/data, so these matter only if they turn up inside ``data``.
_UI_ONLY_KEYS = frozenset({
    "position", "positionAbsolute", "selected", "dragging", "width", "height",
    "className", "measured", "style", "sourcePosition", "targetPosition",
    "deletable", "hidden", "zIndex",
    # Whether a one-shot block's chance was typed as one of failing: how its dialog reopens.
    "typed_as",
})

AVAILABILITY_CACHE_VERSION = 1


def _strip_ui(value):
    if isinstance(value, dict):
        return {k: _strip_ui(v) for k, v in value.items() if k not in _UI_ONLY_KEYS}
    if isinstance(value, list):
        return [_strip_ui(v) for v in value]
    return value


def _analysis_data(data: dict) -> dict:
    return _strip_ui(dict(data))


def _key_unit(graph: dict, spelling: str | None = None) -> str:
    """The unit a cache key holds: the canonical spelling (#265: "hours" and
    "Hours" are one unit), or ``spelling`` — a diagram's stored spelling from
    before units were normalised — when it is the same unit, so results saved
    under it keep matching (see :func:`_stored_spellings`)."""
    canon = canonical_unit(graph.get("unit"))
    if spelling is not None and canonical_unit(spelling) == canon:
        return str(spelling).strip()
    return canon


def _stored_spellings(doc: dict | None, graph: dict | None = None) -> list:
    """The unit spellings to key a saved diagram's results with: None (the
    canonical one) and, for a diagram stored with a known unit spelt otherwise
    ("hours"), that spelling — its results were saved under it."""
    raw = str(((doc or {}).get("graph") or {}).get("unit") or "").strip()
    out: list = [None]
    if raw and raw != canonical_unit(raw) and (
            graph is None or canonical_unit(graph.get("unit")) == canonical_unit(raw)):
        out.append(raw)
    return out


def stored_unit(unit, existing_graph: dict | None = None) -> str:
    """The unit to store (#265): the canonical spelling — except that a
    diagram already stored with the same unit spelt otherwise keeps its
    spelling, so its saved results' keys still match (stored units are never
    rewritten in bulk; reads show the canonical one)."""
    canon = canonical_unit(unit)
    old = str((existing_graph or {}).get("unit") or "").strip()
    if old and canonical_unit(old) == canon:
        return old
    return canon


def display_graph(graph: dict | None) -> dict:
    """A stored graph as shown (#265): its unit in the canonical spelling, its parameters listed."""
    from backend.services.rbd_graph import listed_params

    graph = listed_params(graph or {})
    unit = canonical_unit(graph.get("unit"))
    return graph if unit == (graph.get("unit") or "") else {**graph, "unit": unit}


def canonical_analysis_graph(graph: dict, unit: str | None = None) -> dict:
    """The analysis-relevant part of a graph, in a canonical order (its unit
    canonical, or ``unit``: see :func:`_key_unit`)."""
    graph = graph or {}
    nodes = [
        {
            "id": n.get("id"),
            "type": n.get("type"),
            "data": _analysis_data(n.get("data") or {}),
        }
        for n in graph.get("nodes") or []
        if isinstance(n, dict)
    ]
    nodes.sort(key=lambda n: str(n["id"]))
    edges = sorted(
        {
            (str(e.get("source")), str(e.get("target")))
            for e in graph.get("edges") or []
            if isinstance(e, dict) and e.get("source") and e.get("target")
        }
    )
    out = {
        "nodes": nodes,
        "edges": [list(e) for e in edges],
        "unit": _key_unit(graph, unit),
        "repairable": bool(graph.get("repairable")),
        "ccf_groups": graph.get("ccf_groups") or [],
    }
    # Diagram-level costs (#99: system downtime cost, ownership horizon).
    # Block costs and maintenance live in node data, already covered above.
    # Only present when set, so diagrams without costs keep their saved key.
    if graph.get("costs"):
        out["costs"] = graph["costs"]
    # Repair crews, maintenance groups and a safety function (#156, #157):
    # likewise only when set.
    for key in ("repair_crews", "maintenance_groups", "safety_function", "target_sil"):
        if graph.get(key):
            out[key] = graph[key]
    # A repairable diagram's common-cause groups are followed over time since
    # #226: its results saved before then left them out, so they're redone.
    if out["repairable"] and any(len((g or {}).get("members") or []) >= 2 for g in out["ccf_groups"]
                                 if isinstance(g, dict)):
        out["ccf_over_time"] = 1
    return out


def _t_sim(t_simulation) -> float | None:
    try:
        t = float(t_simulation)
    except (TypeError, ValueError):
        return None
    return t if t > 0 else None


# Saved-model kinds the analysis resolves by id, from the live fit, rather
# than from the parameters stored on the block (rbd_analysis._build_distribution):
# proportional-hazards / regression models. (Non-parametric blocks are refused,
# so never analysed.) A load-sharing block's load-life model is resolved too.
_RESOLVED_KINDS = frozenset({"regression", "joint", "repairable"})


def _ref_id(model) -> str | None:
    if not isinstance(model, dict):
        return None
    ref = model.get("modelId") or model.get("model_id")
    return ref if isinstance(ref, str) and ref else None


def _resolved_refs(value, out: set) -> set:
    """The ids of the regression models referenced anywhere in ``value``
    (node data: life, spare, repair and maintenance models)."""
    if isinstance(value, dict):
        if value.get("kind") in _RESOLVED_KINDS and _ref_id(value):
            out.add(_ref_id(value))
        for v in value.values():
            _resolved_refs(v, out)
    elif isinstance(value, list):
        for v in value:
            _resolved_refs(v, out)
    return out


def linked_model_names(db, graph: dict, owner_id) -> dict:
    """``{model id: its name now}`` for every saved model a block of ``graph``
    links to (its life, repair or spare model, at any depth), read in
    ``owner_id``'s scope: the canvas names each block's model as it's called
    now, not as it was when linked. A model that doesn't resolve is left out."""
    refs: set = set()

    def walk(value):
        if isinstance(value, dict):
            ref = _ref_id(value)
            if ref and ":" not in ref:  # "degradation:<id>" and the like name another collection
                refs.add(ref)
            for v in value.values():
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)

    for n in (graph or {}).get("nodes") or []:
        if isinstance(n, dict):
            walk(n.get("data") or {})
    if not refs or db is None:
        return {}
    owners = list(owner_id) if isinstance(owner_id, (tuple, set, frozenset)) else owner_id
    scope = {"owner_id": {"$in": access.owner_in(owners)}}
    out = {}
    for coll in ("models", "recurrent_models"):
        missing = sorted(refs - set(out))
        if not missing:
            break
        for d in db[coll].find({"_id": {"$in": missing}, **scope}, {"name": 1}):
            if d.get("name"):
                out[d["_id"]] = d["name"]
    return out


def _fit_fingerprint(doc: dict) -> str:
    """A hash of a saved model's fit (what the analysis resolves), so a
    refit changes it but a rename or a note doesn't; ``updated_at`` for a
    model with no stored fit."""
    spec = {k: v for k, v in (doc.get("spec") or {}).items() if k != "notes"}
    fit = {k: doc.get(k) for k in ("kind", "distribution_id", "results", "serialized")}
    if not any(fit.values()):
        return f"updated:{doc.get('updated_at')}"
    blob = json.dumps({**fit, "spec": spec}, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def model_fingerprints(db, graph: dict, owner_id, state: dict | None = None) -> dict:
    """``{model_id: fit fingerprint}`` for every saved fitted model the graph
    resolves by id (proportional-hazards models, wherever they're used, and a
    load-sharing block's load-life model), in ``owner_id``'s scope as the
    analysis resolves them; None for one that doesn't resolve (#92). Those
    blocks carry only the id, so without these a refit wouldn't change a
    saved result's key. Parametric blocks carry their parameters, already in
    the key, so a diagram with none of these gets ``{}`` and keeps its key."""
    refs: set = set()
    for n in (graph or {}).get("nodes") or []:
        if not isinstance(n, dict):
            continue
        data = n.get("data") or {}
        _resolved_refs(data, refs)
        if n.get("type") == "loadshare" and _ref_id(data.get("model")):
            refs.add(_ref_id(data["model"]))
    # A unit in service now judged by a condition and life model (As of now).
    _resolved_refs(state or {}, refs)
    # A repairable diagram's sub-system blocks are drawn out from their saved diagrams, so
    # an edit there changes the parent's figures: their contents (and their own models) are keyed.
    subs = _subsystem_fingerprints(db, graph, owner_id) if (graph or {}).get("repairable") and db is not None else {}
    if not refs or db is None:
        return subs
    owners = list(owner_id) if isinstance(owner_id, (tuple, set, frozenset)) else owner_id
    docs = {
        d["_id"]: d
        for d in db.models.find({"_id": {"$in": sorted(refs)}, "owner_id": {"$in": access.owner_in(owners)}})
    }
    # Blocks on saved repairable models (#367): their fits live in their own collection.
    docs.update({
        d["_id"]: d
        for d in db.recurrent_models.find({"_id": {"$in": sorted(refs - set(docs))},
                                           "owner_id": {"$in": access.owner_in(owners)}})
    })
    return {**subs, **{mid: (_fit_fingerprint(docs[mid]) if mid in docs else None) for mid in sorted(refs)}}


def _subsystem_fingerprints(db, graph: dict, owner_id, depth: int = 0, seen: frozenset = frozenset()) -> dict:
    """``{"rbd:<id>": hash}`` for each sub-system a repairable graph draws out (nested ones too):
    its saved graph's analysis part and the fits of the models it resolves; None for one that
    doesn't resolve."""
    out: dict = {}
    if depth > 6:
        return out
    owners = list(owner_id) if isinstance(owner_id, (tuple, set, frozenset)) else owner_id
    for n in (graph or {}).get("nodes") or []:
        if not isinstance(n, dict) or n.get("type") != "subsystem":
            continue
        sub_id = ((n.get("data") or {}).get("rbd") or {}).get("id")
        if not sub_id or sub_id in seen:
            continue
        doc = get_rbd(db, sub_id, owners)
        if doc is None:
            out[f"rbd:{sub_id}"] = None
            continue
        sub = doc.graph or {}
        blob = json.dumps({"graph": canonical_analysis_graph(sub),
                           "models": model_fingerprints(db, {**sub, "repairable": False}, owner_id)},
                          sort_keys=True, separators=(",", ":"), default=str)
        out[f"rbd:{sub_id}"] = hashlib.sha256(blob.encode("utf-8")).hexdigest()
        out.update(_subsystem_fingerprints(db, {**sub, "repairable": True}, owner_id, depth + 1, seen | {sub_id}))
    return out


def availability_cache_key(graph: dict, t_simulation: float | None = None,
                           models: dict | None = None, unit: str | None = None) -> str:
    """Deterministic key for an availability result: sha256 of the canonical
    JSON of the analysis graph plus the simulation settings, and the fits of
    the saved models it references (``models``: :func:`model_fingerprints`).
    ``unit``: a stored spelling of the graph's unit to key with (see
    :func:`_key_unit`); the canonical one by default."""
    payload = {
        "v": AVAILABILITY_CACHE_VERSION,
        "graph": canonical_analysis_graph(graph, unit),
        "t_simulation": _t_sim(t_simulation),
    }
    # Only when the graph references saved models, so other keys are unchanged.
    if models:
        payload["models"] = models
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def is_saved_graph(rbd, graph: dict | None) -> bool:
    """Whether ``graph`` is the diagram ``rbd`` (an :class:`Rbd` or a raw
    doc) as saved, layout aside."""
    if rbd is None:
        return False
    saved = rbd.get("graph") if isinstance(rbd, dict) else getattr(rbd, "graph", None)
    return availability_cache_key(graph or {}) == availability_cache_key(saved or {})


def graph_owners(read_owners, rbd, graph: dict | None) -> list[str]:
    """The owners whose saved models a posted ``graph`` may reference: the
    caller's own read scope, plus the owner of the diagram ``rbd`` only when
    ``graph`` is that diagram as saved. A graph that differs from the saved
    one resolves in the caller's scope alone."""
    owners = list(read_owners or [])
    if rbd is None or not is_saved_graph(rbd, graph):
        return owners
    owner_id = rbd.get("owner_id") if isinstance(rbd, dict) else getattr(rbd, "owner_id", None)
    return [*owners, owner_id] if owner_id and owner_id not in owners else owners


def availability_cache_keys(doc: dict | None, graph: dict, t_simulation: float | None = None,
                            models: dict | None = None) -> list[str]:
    """The keys a saved result for ``graph`` may be under on ``doc``: the
    canonical one first, then the one with the doc's own unit spelling when it
    isn't canonical (a diagram saved as "hours" before #265)."""
    return [availability_cache_key(graph, t_simulation, models, unit)
            for unit in _stored_spellings(doc, graph)]


def cached_availability(doc: dict | None, key) -> dict | None:
    """The saved result on a raw RBD doc if its key matches (``key``: one key,
    or a list of them — :func:`availability_cache_keys`), as a response
    payload (``cached: True`` + ``computed_at``); else None."""
    keys = [key] if isinstance(key, str) else list(key or [])
    entry = (doc or {}).get("availability_cache") or {}
    if not entry or entry.get("key") not in keys or not isinstance(entry.get("result"), dict):
        return None
    return {**entry["result"], "cached": True, "computed_at": entry.get("computed_at")}


def _saved_windows(doc: dict | None) -> list:
    """The windows a diagram's saved results may be keyed with: the default (None), then the one its
    saved simulation was run over, then those its saved exact figures were worked out over (a window
    picked in the Calculator keys a result with that window)."""
    out: list = [None]
    entry = (doc or {}).get("availability_cache") or {}
    for t in [((entry.get("result") or {}).get("t_simulation")),
              *(((((e or {}).get("result") or {}).get("exact")) or {}).get("window")
                for e in ((doc or {}).get("exact_cache") or {}).values() if isinstance(e, dict))]:
        t = _t_sim(t)
        if t is not None and t not in out:
            out.append(t)
    return out


def saved_availability(doc: dict | None, graph: dict, models: dict | None = None) -> tuple:
    """``(simulation, exact)``: the owner's saved availability result and exact figures for ``graph``
    as saved, each None when there is none, over whichever window they were worked out over (a
    shared page or report reads them; it never computes). The exact figures are the simulation's
    window's, so both are over the same one; with no simulation, the last ones calculated."""
    sim, sim_window = None, None
    for t in _saved_windows(doc):
        sim = cached_availability(doc, availability_cache_keys(doc, graph, t, models=models))
        if sim is not None:
            sim_window = t
            break
    if sim is None:
        return None, _last_exact(doc, graph, models)
    for t in [sim_window, _t_sim(sim.get("t_simulation")), *_saved_windows(doc)]:
        exact = cached_exact(doc, exact_cache_keys(doc, graph, t, None, models))
        if exact is not None:
            return sim, exact
    return sim, None


def _last_exact(doc: dict | None, graph: dict, models: dict | None) -> dict | None:
    """The exact figures last calculated for ``graph`` as saved, whichever window they cover: the
    default window's hid the year the owner had just asked about."""
    entries = [(k, e) for k, e in ((doc or {}).get("exact_cache") or {}).items()
               if isinstance(e, dict) and isinstance(e.get("result"), dict)]
    default = set(exact_cache_keys(doc, graph, None, None, models)) if entries else set()
    for key, entry in sorted(entries, key=lambda kv: kv[1].get("computed_at") or "", reverse=True):
        window = _t_sim(((entry["result"].get("exact")) or {}).get("window"))
        if key in default or (window is not None and key in exact_cache_keys(doc, graph, window, None, models)):
            return entry["result"]
    return None


def last_window(doc: dict | None, graph: dict, models: dict | None = None) -> float | None:
    """The window an availability diagram's figures were last calculated over, for ``graph`` as saved
    (what its downloaded script runs over), or None when nothing has been calculated for it."""
    exact = _last_exact(doc, graph, models)
    if exact is not None:
        return _t_sim((exact.get("exact") or {}).get("window"))
    return _t_sim((saved_availability(doc, graph, models)[0] or {}).get("t_simulation"))


def availability_kept(doc: dict | None, graph: dict, models: dict | None = None) -> str:
    """Whether a shared page has figures to show for ``graph`` as saved: ``"kept"``, ``"changed"``
    (some were worked out, for the diagram as it was then) or ``"none"``."""
    if any(found is not None for found in saved_availability(doc, graph, models)):
        return "kept"
    doc = doc or {}
    return "changed" if doc.get("exact_cache") or doc.get("availability_cache") else "none"


def availability_outdated_by(doc: dict | None, old_graph: dict, new_graph: dict,
                             db=None, owner_id=None) -> bool:
    """Whether changing a diagram from ``old_graph`` to ``new_graph`` puts its
    saved availability simulation out of date: the saved result matched the
    old diagram (over the default window, or the window it was run over) and
    doesn't match the new one. A result already out of date, or a change the
    analysis doesn't see (a block moved on the canvas), gives False. With
    ``db``, the keys include the referenced saved models' fits (#92), resolved
    in ``owner_id``'s scope, as the saved key does."""
    entry = (doc or {}).get("availability_cache") or {}
    key = entry.get("key")
    if not key:
        return False
    old_models = model_fingerprints(db, old_graph or {}, owner_id)
    new_models = model_fingerprints(db, new_graph or {}, owner_id)
    windows = [None, ((entry.get("result") or {}).get("t_simulation"))]
    for t in windows:
        for unit in _stored_spellings(doc, old_graph or {}):
            if availability_cache_key(old_graph or {}, t, old_models, unit) == key:
                return availability_cache_key(new_graph or {}, t, new_models, unit) != key
    return False


def store_availability(db, rbd_id: str, key: str, result: dict, uid: str | None) -> str:
    """Save an availability result on the RBD doc. Returns ``computed_at``."""
    computed_at = datetime.now(timezone.utc).isoformat()
    clean = {k: v for k, v in result.items() if k not in ("cached", "computed_at")}
    # JSON round-trip: plain types only (no numpy scalars) in the document.
    clean = json.loads(json.dumps(clean, default=float))
    db.rbds.update_one(
        {"_id": rbd_id},
        {"$set": {"availability_cache": {
            "key": key,
            "result": clean,
            "computed_at": computed_at,
            "computed_by": uid,
        }}},
    )
    return computed_at


def availability_state_key(graph: dict, t_simulation: float | None, state: dict | None,
                           models: dict | None = None) -> str:
    """The key of a simulation from a current state (#155): never the saved
    from-new key, so such a run can't be served as, or replace, the saved
    result."""
    payload = {"base": availability_cache_key(graph, t_simulation, models), "state": state or {}}
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


# ---- Exact availability results (#154 / #155) --------------------------------
#
# The exact figures over time (rbd_analysis.exact_availability) take from a
# fraction of a second to a minute, so they are cached by a hash of the graph,
# the window and the current state: on the RBD document (``exact_cache``, a
# few entries, newest kept) when the caller may edit it, and in a small
# per-process LRU (scoped to the caller's read owners, as saved models resolve
# in that scope) for unsaved graphs, viewers and samples. They never touch
# ``availability_cache``, the saved simulation.

# 2: the figures carry the chance of no stoppage over the window (``no_stoppage``).
EXACT_CACHE_VERSION = 2
EXACT_DOC_ENTRIES = 6
_EXACT_LRU_SIZE = 64
_exact_lru: "OrderedDict[tuple, dict]" = OrderedDict()
_exact_lock = threading.Lock()


def exact_cache_key(graph: dict, horizon: float | None, state: dict | None,
                    models: dict | None = None, unit: str | None = None) -> str:
    """sha256 of the canonical analysis graph, the window (None: the default
    horizon), the canonical current state and the referenced models' fits
    (``models``, as for :func:`availability_cache_key`)."""
    payload = {
        "v": EXACT_CACHE_VERSION,
        "graph": canonical_analysis_graph(graph, unit),
        "horizon": _t_sim(horizon),
        "state": state or {},
    }
    if models:
        payload["models"] = models
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _scope(owner_id) -> tuple:
    return tuple(sorted(str(o) for o in (owner_id if isinstance(owner_id, (list, tuple, set)) else [owner_id])))


def exact_cache_keys(doc: dict | None, graph: dict, horizon: float | None, state: dict | None,
                     models: dict | None = None) -> list[str]:
    """As :func:`availability_cache_keys`, for the exact figures."""
    return [exact_cache_key(graph, horizon, state, models, unit) for unit in _stored_spellings(doc, graph)]


def cached_exact(doc: dict | None, key, owner_id=None) -> dict | None:
    """A cached exact payload for ``key`` (one key, or a list: the first is
    the canonical one, the LRU's): from the RBD doc, else this process's LRU
    (in ``owner_id``'s scope; None reads the doc only)."""
    keys = [key] if isinstance(key, str) else list(key or [])
    if not keys:
        return None
    for k in keys:
        entry = ((doc or {}).get("exact_cache") or {}).get(k)
        if isinstance(entry, dict) and isinstance(entry.get("result"), dict):
            return entry["result"]
    key = keys[0]
    if owner_id is None:
        return None
    with _exact_lock:
        hit = _exact_lru.get((_scope(owner_id), key))
        if hit is not None:
            _exact_lru.move_to_end((_scope(owner_id), key))
        return hit


def is_last_exact(doc: dict | None, keys: list) -> bool:
    """Whether the exact figures kept under one of ``keys`` are the last the diagram had calculated."""
    entries = (doc or {}).get("exact_cache") or {}
    last = max(entries, key=lambda k: (entries[k] or {}).get("computed_at") or "", default=None)
    return last is not None and last in keys


def remember_exact(key: str, result: dict, owner_id=None) -> None:
    """Keep an exact payload in this process's LRU."""
    with _exact_lock:
        _exact_lru[(_scope(owner_id), key)] = result
        _exact_lru.move_to_end((_scope(owner_id), key))
        while len(_exact_lru) > _EXACT_LRU_SIZE:
            _exact_lru.popitem(last=False)


def clear_exact_lru() -> None:
    with _exact_lock:
        _exact_lru.clear()


def saved_calc(doc: dict | None) -> dict:
    """The settings shared pages and reports show the saved diagram with (non-repairable):
    ``{"evaluate_at", "band", "set_by", "set_at"}``, each None when not set. A shared page or a
    report shows the diagram at that time, with its band when it was on (:func:`remember_calc`);
    ``set_by`` / ``set_at`` say who kept it and when. A network's is the time typed on its Calculator
    tab, saved with the diagram."""
    calc = (doc or {}).get("calc") or {}
    graph = (doc or {}).get("graph") or {}
    if graph.get("network"):
        try:  # kept as typed
            calc = {"evaluate_at": float(((graph.get("tab_settings") or {}).get("network") or {}).get("t") or 0)}
        except (TypeError, ValueError, AttributeError):
            calc = {}
    t = calc.get("evaluate_at")
    t = float(t) if isinstance(t, (int, float)) and not isinstance(t, bool) and math.isfinite(t) and t > 0 else None
    band = calc.get("band") if isinstance(calc.get("band"), dict) else None
    return {"evaluate_at": t, "band": band, "set_by": calc.get("set_by") or None, "set_at": calc.get("set_at") or None}


def remember_calc(db, doc: dict, evaluate_at, band, by: str | None = None, only_if_none: bool = False) -> bool:
    """Keep the time (and band) shared pages and reports show the saved diagram at, when it changed;
    True when it was written. A time is needed: one with no time (the page's own Calculate on
    opening, or a plain Calculate with "Running time" left automatic) keeps what was kept.
    ``only_if_none``: only when no time is kept yet (a Calculate: a later one never moves it; a save or
    "Show … on shared pages" does, and says who)."""
    t = (float(evaluate_at) if isinstance(evaluate_at, (int, float)) and not isinstance(evaluate_at, bool)
         and math.isfinite(evaluate_at) and evaluate_at > 0 else None)
    if t is None:
        return False
    kept = saved_calc(doc)
    if only_if_none and kept["evaluate_at"] is not None:
        return False
    band = band if isinstance(band, dict) else None
    if (kept["evaluate_at"], kept["band"]) == (t, band):
        return False
    calc = {"evaluate_at": t, "band": band, "set_by": by,
            "set_at": datetime.now(timezone.utc).isoformat()}
    db.rbds.update_one({"_id": doc["_id"]}, {"$set": {"calc": calc}})
    return True


def store_exact(db, rbd_id: str, key: str, result: dict) -> None:
    """Save an exact payload on the RBD doc, keeping the newest
    :data:`EXACT_DOC_ENTRIES` entries."""
    doc = db.rbds.find_one({"_id": rbd_id}, {"exact_cache": 1}) or {}
    entries = dict(doc.get("exact_cache") or {})
    entries[key] = {
        "result": json.loads(json.dumps(result, default=float)),
        "computed_at": datetime.now(timezone.utc).isoformat(),
    }
    newest = sorted(entries.items(), key=lambda kv: kv[1].get("computed_at") or "", reverse=True)
    db.rbds.update_one({"_id": rbd_id}, {"$set": {"exact_cache": dict(newest[:EXACT_DOC_ENTRIES])}})


def analyze_exact(db, graph: dict, owner_id, horizon: float | None = None,
                  state: dict | None = None) -> dict:
    """The free (no simulation) availability payload: the exact long-run
    figures, importance and costs (:func:`rbd_analysis.analyze_availability`
    with ``simulate=False``) plus the ``exact`` block over time
    (:func:`rbd_analysis.exact_availability`). Saved models resolve in
    ``owner_id``'s scope, as for :func:`analyze_graph`."""

    def resolve_model(model_id: str) -> dict | None:
        return models_service.get_live_model(db, model_id, owner_id)

    # The state sizes the default window from now (#155) the same way for both.
    base = rbd_analysis.analyze_availability(
        graph, resolve_model=resolve_model, t_simulation=horizon, simulate=False, state=state)
    exact = rbd_analysis.exact_availability(graph, resolve_model=resolve_model, horizon=horizon, state=state)
    return {**base, "exact": exact}


def long_run_only(db, graph: dict, owner_id, horizon: float | None = None,
                  state: dict | None = None) -> dict:
    """The free payload without the figures over time (they're deferred)."""

    def resolve_model(model_id: str) -> dict | None:
        return models_service.get_live_model(db, model_id, owner_id)

    return rbd_analysis.analyze_availability(
        graph, resolve_model=resolve_model, t_simulation=horizon, simulate=False, state=state)


def should_store_availability(doc: dict | None, key: str, db=None, owner_id=None) -> bool:
    """Whether a freshly computed result for ``key`` should replace the saved
    one. Always when it's for the diagram as saved; for an unsaved what-if
    variation only when the saved entry is already stale (so exploring edits
    never clobbers the result public links and free viewers rely on). With
    ``db``, the saved diagram's key includes its referenced models' fits
    (resolved in ``owner_id``'s scope), as ``key`` should (#92)."""
    if doc is None:
        return False
    graph = doc.get("graph") or {}
    saved_keys = availability_cache_keys(doc, graph, models=model_fingerprints(db, graph, owner_id))
    if key == saved_keys[0]:
        return True
    entry = doc.get("availability_cache") or {}
    return entry.get("key") not in saved_keys


def save_availability_result(db, rbd_id: str, key: str, result: dict, uid: str | None,
                             resolve_owners=None) -> str | None:
    """Store a freshly computed result on the diagram when it should be
    (:func:`should_store_availability`), but never let a quick (time-capped)
    run replace a full result for the same inputs. Returns ``computed_at``
    when stored, else None.

    ``resolve_owners`` is the scope ``key`` was built in (the analysis's): the
    saved diagram's key is rebuilt with its referenced models' fits in that
    scope (#92), so an unsaved what-if run is told apart from the diagram as
    saved and never replaces its result. None falls back to ``uid``."""
    doc = db.rbds.find_one({"_id": rbd_id})
    scope = resolve_owners if resolve_owners is not None else uid
    if not should_store_availability(doc, key, db, scope):
        return None
    entry = (doc or {}).get("availability_cache") or {}
    same = entry.get("key") == key
    if not same and result.get("quick") and entry.get("key"):
        # A full result saved under the diagram's own unit spelling (#265).
        graph = (doc or {}).get("graph") or {}
        keys = availability_cache_keys(doc, graph, models=model_fingerprints(db, graph, scope))
        same = key == keys[0] and entry.get("key") in keys
    if result.get("quick") and same and not (entry.get("result") or {}).get("quick"):
        return None
    return store_availability(db, rbd_id, key, result, uid)
