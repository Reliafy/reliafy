"""Saved RBD (reliability block diagram) API."""

from __future__ import annotations

import json
import math
import logging

import os

from fastapi import APIRouter, Body, Depends, File, Form, Query, UploadFile
from fastapi.responses import JSONResponse, Response

from backend.optional import noted
from backend.auth import get_current_user
from backend.config import SAMPLE_OWNER
from backend.db import get_session
from backend.services import billing as billing_service
from backend.routers import excel as excel_router
from backend.services import import_guard
from backend.services import rbd_import
from backend.services import rbd_standby
from backend.services import rbds as rbds_service
from backend.services import reports as reports_service
from backend.services import samples as samples_service
from backend.services import access as access_service
from backend.services import shares as shares_service
from backend.services import usage as usage_service
from backend.services.access import AccessCtx, get_access
from backend.services.rbd_requests import (
    availability_payload, first_failure_payload, matches_saved, standby_pro_payload, standby_simulation,
)
from backend.schema import Rbd
from backend.services.rbd_analysis import AnalysisError, with_covariate_values
from backend.services.rbd_graph import GraphError, check_limits, normalize_graph
from backend.errors import client_message

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


#: Node types that aren't blocks: the diagram's ends and vote nodes.
_NOT_BLOCKS = {"input", "output", "knode"}


def block_count(graph: dict) -> int:
    """The diagram's blocks (components, ×n, standby, sub-systems...): its
    nodes without Input, Output and vote nodes (DES-J10: one component read
    "3 blocks")."""
    return sum(1 for n in (graph or {}).get("nodes") or [] if (n or {}).get("type") not in _NOT_BLOCKS)


def _summary(rbd, ctx: AccessCtx) -> dict:
    """``updated_at`` is the last save (what the next save names); ``edited_at`` and ``edited_by``
    are the last change to the diagram itself."""
    graph = rbd.graph or {}
    edited_at, edited_by = rbds_service.last_edited(rbd)
    return {
        "id": rbd.id,
        "name": rbd.name,
        "n_nodes": len(graph.get("nodes", [])),
        "n_blocks": block_count(graph),
        "n_edges": len(graph.get("edges", [])),
        "repairable": bool(graph.get("repairable")),
        "network": bool(graph.get("network")),
        "created_at": rbd.created_at.isoformat(),
        "updated_at": rbd.updated_at.isoformat(),
        "is_sample": samples_service.is_sample(rbd.owner_id),
        "read_only": not access_service.can_write(ctx, rbd.owner_id),
        "updated_by": (rbd.updated_by or {}).get("name"),
        "edited_at": edited_at.isoformat(),
        "edited_by": (edited_by or {}).get("name"),
    }


def _mission_of(graph: dict, positions) -> dict | None:
    """A mission's own RBD (one RBD per mission, rbd_missions.py): {name (the mission's),
    position_id, position (its name, None where it can't be read)}; None for any other diagram."""
    from backend.services import rbd_missions

    owner = rbd_missions.mission_of(graph)
    if not owner:
        return None
    return {"name": graph.get("mission_name") or rbd_missions.LEGACY_NAME, "position_id": owner["position_id"],
            "position": positions(owner["position_id"])}


def _position_nodes(ctx: AccessCtx):
    """position id -> its node in the caller's maintenance workspace (None where Maintenance is off
    for them, or the position is gone)."""
    try:
        from backend.maintenance.access import allowed
        from backend.maintenance.runtime import get_store

        if not allowed(ctx):
            return lambda pid: None
        store = get_store()
    except Exception:  # noqa: BLE001 - the list never fails for want of a name
        noted("routers.rbds._position_nodes")
        return lambda pid: None

    def node(pid: str):
        try:
            return store.node(ctx.write_owner, pid, "Position")
        except Exception:  # noqa: BLE001
            noted("routers.rbds.node")
            return None

    return node


def _mission_of_retired(graph: dict, nodes) -> bool:
    """Whether the diagram is a mission's own RBD whose position was deleted (retired). Deleting a
    position is undoable, so its missions are left out of the list rather than removed."""
    from backend.services import rbd_missions

    owner = rbd_missions.mission_of(graph)
    if not owner or not owner.get("position_id"):
        return False
    return bool((nodes(owner["position_id"]) or {}).get("retired"))


@router.get("/rbds")
def list_rbds(session=Depends(get_session), ctx: AccessCtx = Depends(get_access)) -> dict:
    """The caller's diagrams (and shared samples). A mission's own RBD carries ``mission``: {name,
    position_id, position} so the list can show it under its position; a diagram built for
    another (a sub-assembly's, or a mission's copy) carries ``parent_id``, the one it's listed under."""
    shared_by = shares_service.shared_by_map(session, ctx.uid, "rbds") if ctx.is_personal else {}
    rows = rbds_service.list_rbds(session, ctx.list_owners, ctx.hidden, shared=set(shared_by))
    nodes = _position_nodes(ctx) if any((r.graph or {}).get("mission_of") for r in rows) else (lambda pid: None)

    def positions(pid):
        return (nodes(pid) or {}).get("name") or None

    parents = rbds_service.list_parents(rows)
    out = []
    for r in rows:
        if _mission_of_retired(r.graph or {}, nodes):
            # A deleted position's (or product's) missions go with it, and come back if it's restored.
            continue
        row = {**_summary(r, ctx), **({"shared_by": shared_by[r.id]} if r.id in shared_by else {})}
        if r.id in parents:
            row["parent_id"] = parents[r.id]
        mission = _mission_of(r.graph or {}, positions)
        if mission:
            row["mission"] = mission
        out.append(row)
    return {"rbds": out}


@router.post("/rbds")
def save_rbd(
    name: str = Body(...),
    graph: dict = Body(...),
    id: str | None = Body(default=None),
    expected_updated_at: str | None = Body(default=None),
    calc: dict | None = Body(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """``calc`` (optional, ``{"evaluate_at", "band"}``): the time the builder's last calculation was
    typed at, and its band. Kept as the diagram's calculation settings (:func:`_remember_calc`), so a
    calculation made a moment before the diagram was first saved still sets its shared page's time."""
    denied = access_service.workspace_write_denial(ctx)
    if denied is not None:
        status, payload = denied
        return JSONResponse(status_code=status, content=payload)
    try:
        check_limits(graph)
    except GraphError as exc:
        return JSONResponse(status_code=422, content={"detail": f"Can't save: {client_message(exc)}"})
    # Free-plan cap applies only when creating a new diagram (updating one you
    # own, or forking a sample, is checked by whether you already own it).
    existing = rbds_service.get_rbd(session, id, ctx.read_owners) if id else None
    creating = existing is None or existing.owner_id != ctx.write_owner
    if (
        creating
        and ctx.is_personal
        and not billing_service.is_admin_user(ctx.user)
        and billing_service.would_exceed_cap(session, ctx.uid, "rbds")
    ):
        return JSONResponse(
            status_code=402,
            content={"detail": billing_service.cap_message(session, ctx.uid, "rbds"), "code": "cap", "upgrade": True},
        )
    # Saved models and sub-system diagrams on the blocks must be ones the
    # writer can open (links the diagram already had are kept as they are).
    kept = access_service.graph_refs(existing.graph) if not creating else ()
    try:
        access_service.check_references(session, ctx, access_service.graph_refs(graph), keep=kept)
    except access_service.UnreadableReference as exc:
        return JSONResponse(status_code=exc.status, content={"detail": client_message(exc), "code": "unreadable_reference"})
    if not creating:
        # A mission's own RBD keeps its Missions-tab setup when a client saves it without (#1123).
        from backend.services import rbd_missions

        graph = rbd_missions.keep_setup(existing.graph, graph)
    try:
        rbd = rbds_service.save_rbd(
            session, name, graph, ctx.write_owner, rbd_id=id,
            expected_updated_at=expected_updated_at,
        )
    except access_service.EditConflict:
        return JSONResponse(status_code=409, content={"detail": access_service.CONFLICT_MSG, "code": "conflict"})
    access_service.stamp_editor(session, "rbds", rbd.id, ctx)
    rbd.updated_by = access_service.editor_of(ctx)
    if isinstance(calc, dict) and not graph.get("repairable"):
        _remember_calc(session, ctx, rbd.id, graph, calc.get("evaluate_at"), _saved_band(calc.get("band")))
    return JSONResponse(content=_summary(rbd, ctx))


@router.get("/rbds/import/template.xlsx")
def rbd_import_template(user: dict = Depends(get_current_user)) -> Response:
    """The Excel template for importing a diagram: a README sheet, and Blocks
    + Connections sheets holding a small worked example."""
    from backend.services.rbd_import import excel as rbd_excel

    return Response(
        content=rbd_excel.build_template(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="reliafy-rbd-template.xlsx"',
            "Cache-Control": "no-store",
        },
    )


def import_links(session, ctx: AccessCtx):
    """``(saved_model, saved_rbd, named)``: id -> the saved model / diagram in the
    active workspace (or a sample), else None, and a name -> the ids of the
    workspace's models called that (see
    :func:`backend.services.rbd_import.link_references`).

    This workspace's only, whatever else the person can open: a diagram brought
    from one team into another kept its links to the first one's models, which
    nobody in the second could see and the block's own list didn't show."""
    from backend.services import models as models_service

    owners = [ctx.write_owner, SAMPLE_OWNER]

    def saved_model(model_id: str):
        return models_service.get_model(session, model_id, owners)

    def saved_rbd(rbd_id: str):
        rbd = rbds_service.get_rbd(session, rbd_id, owners)
        return rbd if rbd is not None and rbd.id not in ctx.hidden else None

    def named(name: str) -> list[str]:
        found = session.models.find({"name": name, "owner_id": ctx.write_owner}, {"_id": 1})
        return [d["_id"] for d in found.sort("created_at", -1).limit(20)]

    return saved_model, saved_rbd, named


@router.post("/rbds/import")
def import_rbd_file(
    file: UploadFile = File(...),
    mapping: str | None = Form(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Parse another tool's diagram file into builder graphs — nothing is saved.

    The builder opens the chosen diagram unsaved, so the usual save (and the
    free-plan cap) applies when the user keeps it.

    ``mapping`` (JSON, Excel workbooks only) names the sheets and columns
    holding the blocks and connections. Without it a workbook must follow the
    template; one that doesn't is refused with ``code: "excel_mapping"`` so
    the frontend can ask the user to map its columns.
    """
    data = file.file.read(rbd_import.MAX_UPLOAD_BYTES + 1)
    ext = os.path.splitext(file.filename or "")[1].lower()[:12]
    kwargs = {}
    if mapping:
        try:
            kwargs["excel_mapping"] = json.loads(mapping)
        except ValueError:
            return JSONResponse(status_code=422, content={"detail": "The column mapping isn't valid JSON."})
    saved_model, saved_rbd, named = import_links(session, ctx)

    def parse():
        found = rbd_import.import_file(data, file.filename or "", **kwargs)
        # RePyability JSON from Reliafy: links back to what this user can open.
        rbd_import.link_references(found, saved_model, saved_rbd, named)
        return found

    try:
        diagrams = excel_router.guarded(ctx.uid, parse)
    except (import_guard.ImportBusy, import_guard.ImportBudgetExceeded) as exc:
        return excel_router.guard_error(exc)
    except rbd_import.RbdImportError as exc:
        logger.info("RBD import refused: ext=%s bytes=%d — %s", ext, len(data), exc)
        content = {"detail": client_message(exc)}
        if getattr(exc, "code", None):
            content["code"] = exc.code
        return JSONResponse(status_code=422, content=content)
    except Exception:  # untrusted input: never 500 on a malformed file
        logger.exception("RBD import failed: ext=%s bytes=%d", ext, len(data))
        return JSONResponse(
            status_code=422,
            content={"detail": "Couldn't read this file — it may be damaged or from an unsupported version."},
        )

    out = []
    for d in diagrams:
        try:
            graph = normalize_graph(d.graph, resolve_saved_model=saved_model)
        except GraphError as exc:
            out.append({"name": d.name, "source_format": d.source_format, "error": client_message(exc), "warnings": d.warnings})
            continue
        out.append({
            "name": d.name,
            "source_format": d.source_format,
            "warnings": d.warnings,
            "non_repairable_notes": d.non_repairable_notes,
            "graph": graph,
            "n_nodes": len(graph["nodes"]),
            "n_edges": len(graph["edges"]),
        })
    logger.info(
        "RBD import: format=%s ext=%s diagrams=%d ok=%d",
        diagrams[0].source_format, ext, len(out), sum(1 for d in out if "graph" in d),
    )
    return JSONResponse(content={"diagrams": out})


@router.get("/rbds/{rbd_id}")
def get_rbd(
    rbd_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    rbd, _ = access_service.fetch_readable(session, "rbds", Rbd, rbd_id, ctx)
    if rbd is None or rbd.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "RBD not found."})
    # Its unit in the one spelling the app shows (#265); the stored one is kept.
    # The saved models its blocks link to, by their names now (a block keeps the name it was linked with).
    names = rbds_service.linked_model_names(session, rbd.graph or {}, [*ctx.read_owners, rbd.owner_id])
    # The time it was last calculated at (what its shared page is read at): the Calculator opens there.
    calc = rbds_service.saved_calc(session.rbds.find_one({"_id": rbd.id}))
    return JSONResponse(content={**_summary(rbd, ctx), "graph": rbds_service.display_graph(rbd.graph),
                                 "model_names": names, "calc_time": calc["evaluate_at"]})


@router.patch("/rbds/{rbd_id}")
def rename_rbd(
    rbd_id: str,
    name: str = Body(..., embed=True),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    existing, _ = access_service.fetch_readable(session, "rbds", Rbd, rbd_id, ctx)
    if existing is not None:
        denial = access_service.write_denial(ctx, existing.owner_id)
        if denial:
            status, payload = denial
            return JSONResponse(status_code=status, content=payload)
    try:
        rbd = rbds_service.rename_rbd(session, rbd_id, name, ctx.write_owner)
        access_service.stamp_editor(session, "rbds", rbd.id, ctx)
    except rbds_service.RbdNotFound:
        return JSONResponse(status_code=404, content={"detail": "RBD not found."})
    return JSONResponse(content=_summary(rbd, ctx))


@router.delete("/rbds/{rbd_id}")
def delete_rbd(
    rbd_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    rbd, _ = access_service.fetch_readable(session, "rbds", Rbd, rbd_id, ctx)
    if rbd is None or rbd.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "RBD not found."})

    if access_service.can_write(ctx, rbd.owner_id):
        try:
            rbds_service.delete_rbd(session, rbd_id, ctx.write_owner)
        except rbds_service.RbdNotFound:
            return JSONResponse(status_code=404, content={"detail": "RBD not found."})
        if ((rbd.graph or {}).get("mission_of") or {}).get("position_id"):
            # A design's mission RBD: its built items' unedited copies go with it.
            from backend.maintenance import built_missions

            built_missions.delete_copies(session, rbd_id, ctx.write_owner)
    elif samples_service.is_sample(rbd.owner_id) or access_service.is_shared_with(session, ctx.uid, rbd_id):
        # Samples and shared-with-me diagrams are hidden, not deleted.
        samples_service.hide_sample(session, ctx.uid, rbd_id)
    else:
        status, payload = access_service.write_denial(ctx, rbd.owner_id)
        return JSONResponse(status_code=status, content=payload)
    return JSONResponse(content={"ok": True})


def _remember_calc(session, ctx: AccessCtx, rbd_id: str, graph: dict, evaluate_at, band,
                   only_if_none: bool = False) -> None:
    """A non-repairable diagram calculated (or saved) as saved, by someone who may edit it: keep the
    time and band, so its shared page and report sections show it at that time, and who kept it.
    ``only_if_none`` (a Calculate): only when none is kept yet. A diagram that has a public link, or is in a
    report, keeps the time it has (none included) either way: what somebody was sent changes only when
    "Show … on shared pages" is pressed (:func:`set_rbd_calc`)."""
    try:
        doc = session.rbds.find_one({"_id": rbd_id})
        if doc is None or not access_service.can_write(ctx, doc.get("owner_id")) or not matches_saved(doc, graph):
            return
        if any(reports_service.shown_on(session, "rbds", doc).values()):
            return
        rbds_service.remember_calc(session, doc, evaluate_at, band, by=access_service.editor_of(ctx).get("name"),
                                   only_if_none=only_if_none)
    except Exception:  # noqa: BLE001 - remembering the settings never fails a calculation
        logger.exception("Couldn't keep the RBD's calculation settings")


def _shared_graph(session, ctx: AccessCtx, rbd: Rbd) -> tuple[dict, dict]:
    """An availability diagram as its shared page reads it (with the planned work of the positions its
    blocks come from), and its models: what its saved figures are looked up by."""
    from backend.maintenance import rbd_tree_plan

    graph = rbd_tree_plan.for_shared_rbd(session, ctx.uid, rbd.owner_id, rbd.id, rbd.graph)
    return graph, rbds_service.model_fingerprints(session, graph, [*ctx.read_owners, rbd.owner_id])


@router.get("/rbds/{rbd_id}/calc")
def get_rbd_calc(rbd_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """The time (and band) the diagram's shared pages and report sections show it at, and who kept
    it: ``{"evaluate_at", "band", "set_by", "set_at"}`` (None each when not kept), and ``shared``,
    how many public links and reports show it at that time. An availability diagram has no time to
    keep: ``availability`` says whether its page has figures to show ("kept", "changed" since they
    were calculated, or "none")."""
    rbd, _ = access_service.fetch_readable(session, "rbds", Rbd, rbd_id, ctx)
    if rbd is None or rbd.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "RBD not found."})
    doc = session.rbds.find_one({"_id": rbd_id})
    kept = {**rbds_service.saved_calc(doc), "shared": reports_service.shown_on(session, "rbds", doc)}
    if (rbd.graph or {}).get("repairable"):
        graph, models = _shared_graph(session, ctx, rbd)
        kept = {**kept, "availability": rbds_service.availability_kept(doc, graph, models)}
    return JSONResponse(content=kept)


def _last_window(session, ctx: AccessCtx, rbd: Rbd) -> float | None:
    if not (rbd.graph or {}).get("repairable"):
        return None
    graph, models = _shared_graph(session, ctx, rbd)
    return rbds_service.last_window(session.rbds.find_one({"_id": rbd.id}), graph, models)


@router.put("/rbds/{rbd_id}/calc")
def set_rbd_calc(
    rbd_id: str,
    evaluate_at: float = Body(...),
    band: dict | None = Body(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Use a time (and band) for the saved diagram's shared pages and report sections (non-repairable):
    the Calculator's "Show … on shared pages". Kept with who set it and when."""
    rbd, _ = access_service.fetch_readable(session, "rbds", Rbd, rbd_id, ctx)
    if rbd is None or rbd.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "RBD not found."})
    denial = access_service.write_denial(ctx, rbd.owner_id)
    if denial:
        status, payload = denial
        return JSONResponse(status_code=status, content=payload)
    if (rbd.graph or {}).get("repairable"):
        return JSONResponse(status_code=422, content={"detail": "An availability diagram has no time to keep: "
                                                                "its shared page shows the saved simulation."})
    if isinstance(evaluate_at, bool) or not math.isfinite(evaluate_at) or evaluate_at <= 0:
        return JSONResponse(status_code=422, content={"detail": "The time must be a positive number, in the "
                                                                "diagram's unit."})
    doc = session.rbds.find_one({"_id": rbd_id})
    rbds_service.remember_calc(session, doc, evaluate_at, _saved_band(band), by=access_service.editor_of(ctx).get("name"))
    return JSONResponse(content={**rbds_service.saved_calc(session.rbds.find_one({"_id": rbd_id}, {"calc": 1})),
                                 "shared": reports_service.shown_on(session, "rbds", doc)})


def _saved_band(band) -> dict | None:
    """A band sent with a save, kept only in the shape a calculation takes (a level, and B-lives and
    times :func:`rbd_uncertainty.parse_targets` accepts); anything else keeps no band."""
    from backend.services import rbd_uncertainty

    if not isinstance(band, dict):
        return None
    level = band.get("level", rbd_uncertainty.DEFAULT_LEVEL)
    if isinstance(level, bool) or not isinstance(level, (int, float)) or not 0.5 <= float(level) < 1.0:
        return None
    try:
        rbd_uncertainty.parse_targets(band)
    except AnalysisError:
        return None
    return {"level": float(level), "b_lives": band.get("b_lives"), "times": band.get("times")}


def _check_times(times):
    """The times to read a repairable diagram's availability at: finite and not negative."""
    out = [float(t) for t in (times or [])]
    if any(not math.isfinite(t) or t < 0 for t in out):
        raise AnalysisError("times must be finite and 0 or more, in the diagram's unit.")
    return out or None


def _availability(
    session, ctx: AccessCtx, graph: dict, t_max, rbd, force: bool, resolve_owners,
    simulate: bool | None = None, current_state=None, exact: bool = False, quick: bool = False,
    run_token: str | None = None, at_times: list[float] | None = None,
) -> JSONResponse:
    # The exact figures (free) unless the simulation runs or meets the paywall.
    usage_service.set_feature("availability_exact")
    # Blocks with covariates left open at their positions, made concrete (covariate_binding.py).
    graph, _ = rbds_service.bind_covariates(session, resolve_owners, graph)
    status, payload = availability_payload(
        session, ctx, graph, t_max, rbd, force, resolve_owners,
        simulate=simulate, current_state=current_state, exact=exact, quick=quick, surface="app",
        run_token=run_token, at_times=at_times)
    sim_state = (payload.get("simulation_status") or {}).get("state")
    if status in (202, 402) or sim_state == "done":
        usage_service.set_feature("availability_sim")
    return JSONResponse(status_code=status, content=payload)


@router.post("/rbds/binding-inputs")
def binding_inputs(binding: dict = Body(..., embed=True), session=Depends(get_session),
                   ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """A covariate model's inputs (NSWC-11, ALT or PH; covariate_binding.py), the same shape for
    each: what a position fixes and what a bound RBD block or the diagram sets. Also says which the
    binding fixes and which it leaves open."""
    from backend.services import covariate_binding as cb

    try:
        b = cb.normalise(binding, session, ctx.read_owners)
        inputs = cb.inputs_of(b, session, ctx.read_owners)
    except cb.BindingError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    return JSONResponse(content={"binding": b, "inputs": inputs,
                                 "open": [i["key"] for i in inputs if i["key"] not in b["fixed"]]})


@router.post("/rbds/bound-blocks")
def bound_blocks(graph: dict = Body(..., embed=True), session=Depends(get_session),
                 ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """The blocks whose covariates were left open at their positions: for each, the inputs still
    open, the value each takes and where it came from (the block, the diagram's Use or Environment
    value, a default), and what's missing (covariate_binding.py)."""
    from backend.services import covariate_binding as cb

    blocks = cb.bound_blocks(graph or {}, lambda b: cb.inputs_of(b, session, ctx.read_owners))
    return JSONResponse(content={"blocks": blocks, "conditions": (graph or {}).get("conditions") or []})


@router.post("/rbds/analyze")
def analyze_graph(
    graph: dict = Body(..., embed=True),
    t_max: float | None = Body(default=None),
    covariates: dict = Body(default={}),
    conditional_age: float | None = Body(default=None),
    band: dict | None = Body(default=None),
    rbd_id: str | None = Body(default=None),
    force: bool = Body(default=False),
    simulate: bool | None = Body(default=None),
    current_state: dict | None = Body(default=None),
    exact: bool = Body(default=False),
    target_reliability: float | None = Body(default=None),
    quick: bool = Body(default=False),
    run_token: str | None = Body(default=None),
    evaluate_at: float | None = Body(default=None),
    times: list[float] | None = Body(default=None, max_length=20),
    first_failure: bool = Body(default=False),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Analyse an (unsaved) RBD graph with RePyability and return the results.

    ``t_max`` is the upper limit of the time axis to compute over.
    ``covariates`` maps node id -> covariate values for proportional-hazards
    nodes. ``conditional_age`` conditions the curves on having already survived
    to that age (so the result is the conditional survival). ``band``
    (``{"level": 0.9}``) adds a confidence band from the fitted blocks'
    parameter uncertainty.

    Repairable graphs get the exact availability figures (free) and the
    availability simulation (paid; see :func:`availability_payload`).
    ``rbd_id`` names the saved diagram being edited so a saved result can be
    served / stored (a non-repairable one calculated as saved keeps its
    ``evaluate_at`` and ``band``, which its shared page and report sections use); ``force`` re-runs even when a saved result matches
    (entitled users only); ``simulate`` false skips the simulation, true asks
    for it; ``current_state`` (``{node_id: {"down": true, "since": …} |
    {"age": …}}``) starts the figures from now, over ``t_max``; ``exact``
    computes the figures over time of a diagram above the automatic size cap;
    ``quick`` runs a free, time-capped simulation (users without Pro, #147);
    ``run_token`` lets the app cancel a run computing in this process.

    Non-repairable graphs (#173): ``current_state`` (``{node_id: {"failed":
    true} | {"age": …}}``) analyses the diagram as of now — the curves, MTTF
    and B-lives run from now — and ``target_reliability`` (e.g. 0.9) adds the
    design life, the time the system reliability falls to it (with an
    interval when ``band`` is asked for). Both are exact, free for everyone.
    ``evaluate_at`` is the time the importance measures and the common-cause
    comparison are worked out at (default: the time the system reliability
    falls to 90%).

    ``first_failure`` (repairable graphs): instead of the availability, the
    reliability: the time to the first system failure, in the non-repairable
    result's shape (``kind: "first_failure"``), from new or from
    ``current_state``, with ``target_reliability``, ``evaluate_at``, ``band``
    and ``times`` as for a non-repairable diagram (see
    :func:`first_failure_payload`; ``quick`` runs the free quick simulation
    where only the simulation gives it).
    """
    try:
        if graph.get("repairable"):
            # The Calculator's covariate values onto their blocks: every repairable figure is worked out
            # at the values the result is labelled with, not the fit's defaults.
            graph = with_covariate_values(graph, covariates)
        if graph.get("repairable") and first_failure:
            rbd = None
            if rbd_id:
                rbd, _ = access_service.fetch_readable(session, "rbds", Rbd, rbd_id, ctx)
            usage_service.set_feature("rbd_first_failure")
            status, payload = first_failure_payload(
                session, ctx, graph, rbd, ctx.read_owners, t_max=t_max, covariates=covariates, band=band,
                current_state=current_state, target_reliability=target_reliability, evaluate_at=evaluate_at,
                at_times=_check_times(times), quick=quick, surface="app")
            return JSONResponse(status_code=status, content=payload)
        if graph.get("repairable"):
            rbd = None
            if rbd_id:
                rbd, _ = access_service.fetch_readable(session, "rbds", Rbd, rbd_id, ctx)
            return _availability(session, ctx, graph, t_max, rbd, force, ctx.read_owners,
                                 simulate=simulate, current_state=current_state, exact=exact,
                                 quick=quick, run_token=run_token, at_times=_check_times(times))
        with standby_simulation(session, ctx):
            content = rbds_service.analyze_graph(
                session,
                graph,
                ctx.read_owners,
                t_max=t_max,
                covariates=covariates,
                conditional_age=conditional_age,
                band=band,
                current_state=current_state,
                target_reliability=target_reliability,
                evaluate_at=evaluate_at,
            )
        if rbd_id and current_state is None and not conditional_age:
            _remember_calc(session, ctx, rbd_id, graph, evaluate_at, band, only_if_none=True)
        return JSONResponse(content=content)
    except rbd_standby.SimulationNeedsPro as exc:
        return JSONResponse(status_code=402, content=standby_pro_payload(exc))
    except AnalysisError as exc:
        needs = {"needs_model": exc.blocks} if getattr(exc, "blocks", None) else {}
        return JSONResponse(status_code=422, content={"detail": client_message(exc), **needs})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to analyse RBD graph")
        return JSONResponse(
            status_code=500, content={"detail": "Failed to analyse RBD. The error has been logged."}
        )


@router.get("/rbds/{rbd_id}/analyze")
def analyze_rbd(
    rbd_id: str,
    t_max: float | None = None,
    force: bool = False,
    simulate: bool | None = None,
    exact: bool = False,
    quick: bool = False,
    run_token: str | None = None,
    times: list[float] | None = Query(default=None, max_length=20),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Analyse a saved RBD with RePyability and return the results (for a
    repairable one, ``simulate`` and ``exact`` as for ``POST /rbds/analyze``)."""
    rbd, _ = access_service.fetch_readable(session, "rbds", Rbd, rbd_id, ctx)
    if rbd is None:
        return JSONResponse(status_code=404, content={"detail": "RBD not found."})
    graph = rbd.graph or {}
    owners = [*ctx.read_owners, rbd.owner_id]
    try:
        if graph.get("repairable"):
            return _availability(session, ctx, graph, t_max, rbd, force, owners,
                                 simulate=simulate, exact=exact, quick=quick, run_token=run_token,
                                 at_times=_check_times(times))
        with standby_simulation(session, ctx):
            content = rbds_service.analyze_graph(session, graph, owners, t_max=t_max)
        return JSONResponse(content=content)
    except rbd_standby.SimulationNeedsPro as exc:
        return JSONResponse(status_code=402, content=standby_pro_payload(exc))
    except rbds_service.RbdNotFound:
        return JSONResponse(status_code=404, content={"detail": "RBD not found."})
    except AnalysisError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to analyse RBD %s", rbd_id)
        return JSONResponse(
            status_code=500, content={"detail": "Failed to analyse RBD. The error has been logged."}
        )


def python_download(filename: str, source: str) -> Response:
    """A generated script as a file download, its run line naming the file."""
    from backend.services import python_export

    return Response(
        content=python_export.with_name(source, filename),
        media_type="text/x-python; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/rbds/{rbd_id}/export.py")
def export_rbd_python(
    rbd_id: str, t: float | None = None, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> Response:
    """Download a saved RBD as a standalone SurPyval + RePyability script.

    Free for anyone who can view the diagram (owner, team, share recipient,
    samples) — not metered and not plan-gated. Sub-systems and saved models
    resolve in the same scope as the diagram's analysis. ``t`` (the
    Calculator's "Running time") is the time the script ranks importance at; an availability diagram's
    script covers the window it was last calculated over.
    """
    rbd, _ = access_service.fetch_readable(session, "rbds", Rbd, rbd_id, ctx)
    if rbd is None or rbd.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "RBD not found."})
    try:
        filename, source = rbds_service.export_python(
            session, rbd.name, rbd.graph or {}, [*ctx.read_owners, rbd.owner_id], evaluate_at=t,
            window=_last_window(session, ctx, rbd),
        )
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to export RBD %s as Python", rbd_id)
        return JSONResponse(
            status_code=500, content={"detail": "Failed to export RBD. The error has been logged."}
        )
    return python_download(filename, source)


@router.get("/rbds/{rbd_id}/export.json")
def export_rbd_json(
    rbd_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> Response:
    """Download a saved RBD as RePyability JSON (#174): ``rbd_from_json``
    loads it as the RBD the app analyses, and Reliafy's RBD import restores
    the diagram from it. Free for anyone who can view the diagram, like
    Download as Python; resolution in the same scope. A block whose model
    lives only in the workspace (a fitted proportional-hazards,
    non-parametric or load-sharing model) is refused by name (422)."""
    from backend.services import rbd_json

    rbd, _ = access_service.fetch_readable(session, "rbds", Rbd, rbd_id, ctx)
    if rbd is None or rbd.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "RBD not found."})
    try:
        filename, text = rbds_service.export_json(
            session, rbd.name, rbd.graph or {}, [*ctx.read_owners, rbd.owner_id]
        )
    except rbd_json.ExportError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to export RBD %s as RePyability JSON", rbd_id)
        return JSONResponse(
            status_code=500, content={"detail": "Failed to export RBD. The error has been logged."}
        )
    return Response(
        content=text,
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/rbds/expand-subsystems")
def expand_subsystems(
    graph: dict = Body(..., embed=True),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """An (unsaved) graph with each sub-system block replaced by its own blocks, wired as inside it
    (rbd_flatten.py): what a repairable diagram needs. Nothing is saved: {graph, expanded, notes}."""
    from backend.services import rbd_flatten
    from backend.services.rbd_graph import GraphError

    try:
        out = rbd_flatten.expand_saved(session, graph, ctx.read_owners)
    except (rbd_flatten.FlattenError, GraphError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    return JSONResponse(content=out)


@router.post("/rbds/validate")
def validate_graph(
    graph: dict = Body(..., embed=True),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Check whether an (unsaved) graph is a valid, analytically solvable RBD."""
    check = rbds_service.validate_graph(session, graph, ctx.read_owners)
    return JSONResponse(content=rbds_service.with_series_hints(check, graph))


@router.get("/rbds/{rbd_id}/validate")
def validate_rbd(
    rbd_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    """Check whether a saved RBD is valid and analytically solvable."""
    rbd, _ = access_service.fetch_readable(session, "rbds", Rbd, rbd_id, ctx)
    if rbd is None:
        return JSONResponse(status_code=404, content={"detail": "RBD not found."})
    check = rbds_service.validate_graph(session, rbd.graph or {}, [*ctx.read_owners, rbd.owner_id])
    return JSONResponse(content=rbds_service.with_series_hints(check, rbd.graph or {}))
