"""Saved RBD (reliability block diagram) API."""

from __future__ import annotations

import json
import math
import logging

import os

from fastapi import APIRouter, Body, Depends, File, Form, Query, UploadFile
from fastapi.responses import JSONResponse, Response

from backend import config
from backend.auth import get_current_user
from backend.db import get_session
from backend.services import billing as billing_service
from backend.routers import excel as excel_router
from backend.services import free_sims as free_sims_service
from backend.services import import_guard
from backend.services import rbd_import
from backend.services import rbd_jobs as rbd_jobs_service
from backend.services import rbd_runs as rbd_runs_service
from backend.services import rbd_standby
from backend.services import rbds as rbds_service
from backend.services import samples as samples_service
from backend.services import access as access_service
from backend.services import shares as shares_service
from backend.services import usage as usage_service
from backend.services.access import AccessCtx, get_access
from backend.schema import Rbd
from backend.services.rbd_analysis import AnalysisError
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
    graph = rbd.graph or {}
    return {
        "id": rbd.id,
        "name": rbd.name,
        "n_nodes": len(graph.get("nodes", [])),
        "n_blocks": block_count(graph),
        "n_edges": len(graph.get("edges", [])),
        "repairable": bool(graph.get("repairable")),
        "created_at": rbd.created_at.isoformat(),
        "updated_at": rbd.updated_at.isoformat(),
        "is_sample": samples_service.is_sample(rbd.owner_id),
        "read_only": not access_service.can_write(ctx, rbd.owner_id),
        "updated_by": (rbd.updated_by or {}).get("name"),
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
        from backend.routers.maintenance import get_store

        if not allowed(ctx.user):
            return lambda pid: None
        store = get_store()
    except Exception:  # noqa: BLE001 - the list never fails for want of a name
        return lambda pid: None

    def node(pid: str):
        try:
            return store.node(ctx.write_owner, pid, "Position")
        except Exception:  # noqa: BLE001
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
    """``(saved_model, saved_rbd)``: id -> the saved model / diagram the
    importing user can open, else None (see
    :func:`backend.services.rbd_import.link_references`)."""
    from backend.services import models as models_service

    def saved_model(model_id: str):
        return models_service.get_model(session, model_id, ctx.read_owners)

    def saved_rbd(rbd_id: str):
        rbd = rbds_service.get_rbd(session, rbd_id, ctx.read_owners)
        return rbd if rbd is not None and rbd.id not in ctx.hidden else None

    return saved_model, saved_rbd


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
    saved_model, saved_rbd = import_links(session, ctx)

    def parse():
        found = rbd_import.import_file(data, file.filename or "", **kwargs)
        # RePyability JSON from Reliafy: links back to what this user can open.
        rbd_import.link_references(found, saved_model, saved_rbd)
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
    return JSONResponse(content={**_summary(rbd, ctx), "graph": rbds_service.display_graph(rbd.graph)})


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


# The availability simulation (repairable RBDs) runs thousands of Monte-Carlo
# replications, so running it is a paid feature. Every user gets the exact
# figures (#154: long-run, and over time where RePyability has an exact
# route), and any saved (cached) simulation result; in the app a user without
# Pro can run a quick, time-capped simulation (#147), a few a day.
AVAILABILITY_PRO_PAYLOAD = {
    "detail": (
        "Availability simulation is part of Pro. Subscribe to Pro — or download "
        "the diagram and run it locally with RePyability."
    ),
    "code": "pro_required",
    "upgrade": True,
}


def quick_sims_allowed(surface: str) -> bool:
    """Whether a user without premium compute may run quick simulations on
    this surface: always in the app; over MCP only with MCP_FREE_QUICK_SIMS."""
    if int(config.FREE_SIMS_PER_DAY) <= 0 or float(config.FREE_SIM_SECONDS) <= 0:
        return False
    return surface == "app" or config.MCP_FREE_QUICK_SIMS


SIMULATION_PRO_MESSAGE = (
    "The simulation adds what only it gives (the spread of outcomes, the chance of no outage, "
    "percentiles and criticality indices): it's part of Pro — or download the "
    "diagram and run it locally with RePyability."
)


def _remember_calc(session, ctx: AccessCtx, rbd_id: str, graph: dict, evaluate_at, band) -> None:
    """A non-repairable diagram calculated as saved, by someone who may edit it: keep the time and
    band it was calculated with, so its shared page and report sections show it at that time."""
    try:
        doc = session.rbds.find_one({"_id": rbd_id})
        if doc is None or not access_service.can_write(ctx, doc.get("owner_id")) or not _matches_saved(doc, graph):
            return
        rbds_service.remember_calc(session, doc, evaluate_at, band)
    except Exception:  # noqa: BLE001 - remembering the settings never fails a calculation
        logger.exception("Couldn't keep the RBD's calculation settings")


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


def _matches_saved(doc: dict | None, graph: dict) -> bool:
    """Whether ``graph`` is the diagram as saved (layout aside)."""
    if doc is None:
        return False
    return rbds_service.availability_cache_key(graph) == rbds_service.availability_cache_key(doc.get("graph") or {})


def _availability_at(session, graph: dict, times, state, resolve_owners) -> dict:
    """Availability read at the times asked about (:func:`rbd_analysis.availability_at_times`)."""
    from backend.services import models as models_service
    from backend.services import rbd_analysis

    def resolve_model(model_id: str) -> dict | None:
        return models_service.get_live_model(session, model_id, resolve_owners)

    return rbd_analysis.availability_at_times(graph, times, resolve_model=resolve_model, state=state)


def exact_payload(session, graph: dict, t_max, state, doc, writable: bool, resolve_owners,
                  requested: bool) -> dict:
    """The free part of an availability result (#154): the exact long-run
    figures and the ``exact`` block over time, from the cache when it holds
    them. Above the size cap the figures over time wait for a request
    (``requested``), and the long-run figures come alone. A from-new result
    for the diagram as saved is kept on its document (when the caller may
    edit it); every result is kept in the process's cache."""
    from backend.services import rbd_analysis

    deferral = rbd_analysis.exact_deferral(graph, requested)
    if deferral is not None:
        return {**rbds_service.long_run_only(session, graph, resolve_owners, t_max, state), "exact": deferral}
    # The referenced saved models' fits are in the key, so a refit makes a
    # saved result stale (#92).
    models = rbds_service.model_fingerprints(session, graph, resolve_owners, state)
    keys = rbds_service.exact_cache_keys(doc, graph, t_max, state, models)
    key = keys[0]
    hit = rbds_service.cached_exact(doc, keys, resolve_owners)
    if hit is not None:
        return {**hit, "exact": {**(hit.get("exact") or {}), "cached": True}}
    result = rbds_service.analyze_exact(session, graph, resolve_owners, t_max, state)
    rbds_service.remember_exact(key, result, resolve_owners)
    if writable and state is None and _matches_saved(doc, graph):
        rbds_service.store_exact(session, doc["_id"], key, result)
    return {**result, "exact": {**result["exact"], "cached": False}}


#: Routes a simulation would add nothing to when they're all exact or
#: numerical; ``availability`` is the simulation's own route (always simulated).
_SIMULATION_ROUTE = "availability"
# Figures the simulation has always given and the exact route gives only for some diagrams: the chance of
# no stoppage over the window (RePyability's first_failure_sf, exact for a series structure or exponential
# lives). Where it is refused, it stays a simulation figure, like P(no outage) before it, and doesn't by
# itself make the MCP's default run a simulation (#262).
_SIMULATION_ONLY_WHEN_REFUSED = {"first_failure_sf"}


def exact_complete(payload: dict) -> bool:
    """Whether a free payload already holds every figure exactly (#262): the
    long-run values and the figures over time, each by an exact or numerical
    route — a simulation would add only their spread (percentiles, P(no
    outage), criticality)."""
    exact = payload.get("exact") or {}
    routes = exact.get("routes")
    if exact.get("status") != "ok" or not isinstance(routes, dict) or not routes:
        return False
    if payload.get("steady_state_availability") is None:
        return False
    method = (payload.get("long_run_method") or {}).get("route")
    if method is not None and method not in ("exact", "numerical"):
        return False
    return all((r or {}).get("route") in ("exact", "numerical")
               for key, r in routes.items()
               if key != _SIMULATION_ROUTE and key not in _SIMULATION_ONLY_WHEN_REFUSED)


def _has_figures(payload: dict) -> bool:
    """Whether a free payload has anything to show: the exact long-run
    availability, or the figures over time (computed, or on request)."""
    exact = payload.get("exact") or {}
    return payload.get("steady_state_availability") is not None or exact.get("status") in ("ok", "on_request")


def availability_payload(
    session, ctx: AccessCtx, graph: dict, t_max, rbd, force: bool, resolve_owners,
    *, simulate: bool | None = None, current_state=None, exact: bool = False,
    quick: bool = False, surface: str = "app", auto: bool = False, run_token: str | None = None,
    at_times: list[float] | None = None,
) -> tuple[int, dict]:
    """A repairable (availability) analysis as ``(status, payload)``.

    Every user gets the exact figures (#154): the long-run values and, where
    RePyability's ``analysis_routes()`` has an exact or numerical route, the
    availability over time and the window's expected failures, outages,
    downtime and cost (``payload["exact"]``), from new or from
    ``current_state`` (#155). The Monte-Carlo simulation stays paid (Pro):
    ``simulate`` None runs it when the user is entitled
    and no saved result matches (the API's behaviour before #154), False
    never runs it (a saved result is still served), True runs it; ``force``
    re-runs over a saved one. A user who isn't entitled gets the exact
    figures with ``simulation_status.state == "pro_required"`` — or, when
    the diagram has no exact figures at all (simulation-only), 402 +
    :data:`AVAILABILITY_PRO_PAYLOAD` as before.

    ``rbd`` is the saved diagram the request is about (None for an unsaved
    graph, whose simulation is never saved). A fresh simulation is written
    back only when the caller may edit the diagram, and never one from a
    current state; read-only viewers (samples, shares) get the computation
    without touching the owner's document. ``exact`` asks for the figures
    over time of a diagram above the automatic size cap. Shared by the REST
    endpoints below and the MCP server, so both apply the same paid gate.

    Free quick runs (#147): where quick runs are allowed (``surface``: "app",
    or "mcp" with ``MCP_FREE_QUICK_SIMS``), a user who isn't entitled sees
    ``simulation_status.quick`` (seconds, runs left today) beside the exact
    figures — or, for a simulation-only diagram, in the 402 — and asking with
    ``quick`` (and ``simulate`` not false) runs one: 429 ``free_sim_cap`` once
    the day's runs are used.

    The simulation runs in-process, or — with the compute queue configured —
    as a job (#146): then the answer is 202, the exact figures with ``job``
    ``{job_id, status, queue_position}`` to poll at
    ``GET /api/rbd-jobs/{job_id}``, whose result is the whole payload (see
    :func:`rbd_jobs.availability_out`).

    ``auto`` (the MCP's default, #262), with ``simulate`` None and no
    ``force``: run the simulation only where it adds a figure. A diagram from
    new whose figures are all exact or numerical (:func:`exact_complete`)
    gets them without one (a matching saved one is still served), and
    ``simulation_status.on_request`` says one can be asked for; otherwise it
    runs as asked for (``quick`` included). The app never passes it.
    ``run_token`` (the app's) lets the user cancel a run that computes in
    this process (see :func:`rbd_jobs.cancel_token`).
    Raises :class:`AnalysisError` for an invalid current state.
    """
    from backend.services import rbd_live_models

    graph = rbd_live_models.refresh(session, graph, resolve_owners)  # linked blocks on the model's fit
    from backend.maintenance import rbd_tree_plan
    from backend.services import rbd_analysis

    # A block standing for a position takes its planned work from the position's tasks, read now
    # (rbd_tree_plan.py): the tasks are the one source, never a copy kept in the diagram.
    graph, tree = rbd_tree_plan.for_saved_rbd(ctx, rbd, graph)
    state = rbd_analysis.parse_current_state(graph, current_state)
    doc = session.rbds.find_one({"_id": rbd.id}) if rbd is not None else None
    tasks_now = rbd_tree_plan.fingerprint(tree) if tree else {}
    tasks_changed = []
    saved_tasks = (doc or {}).get("tree_tasks") or {}
    saved_entry = (doc or {}).get("availability_cache") or {}
    if saved_entry.get("key") and saved_tasks.get("key") == saved_entry.get("key"):
        tasks_changed = rbd_tree_plan.changed_tasks(saved_tasks.get("tasks"), tasks_now,
                                                    rbd_tree_plan.task_names(tree))
    if tasks_changed and simulate is None and not force:
        simulate = False  # the saved run is out of date: said so, never rerun unasked
    writable = rbd is not None and access_service.can_write(ctx, rbd.owner_id)
    entitled = billing_service.premium_compute_allowed(session, ctx.user)
    free = exact_payload(session, graph, t_max, state, doc, writable, resolve_owners, exact)
    if at_times:
        free = {**free, "exact": {**(free.get("exact") or {}), "at_times": _availability_at(
            session, graph, at_times, state, resolve_owners)}}
    on_request = False
    if auto and simulate is None and not force:
        if state is None and exact_complete(free):
            simulate, on_request = False, True
        else:
            simulate, quick = True, True

    # The simulation: the saved one (from new only), or a run.
    models = rbds_service.model_fingerprints(session, graph, resolve_owners, state)
    keys = rbds_service.availability_cache_keys(doc, graph, t_max, models)
    key = keys[0]
    cached = rbds_service.cached_availability(doc, keys) if state is None else None
    wanted = bool(force) or (entitled if simulate is None else bool(simulate))
    run = entitled and wanted and (cached is None or bool(force))
    # A free quick run (#147): asked for, allowed here, and nothing saved to show.
    quick_ok = not entitled and quick_sims_allowed(surface)
    run_quick = quick_ok and bool(quick) and simulate is not False and cached is None
    sim = None
    job = None
    if (run or run_quick) and rbd is not None and writable and state is None:
        # Which version of each tree task this run used, so a later read can say it's out of date.
        session.rbds.update_one({"_id": rbd.id}, {"$set": {"tree_tasks": {"key": key, "tasks": tasks_now}}})
    if run or run_quick:
        code, res = rbd_jobs_service.run_availability(
            session,
            uid=ctx.uid,
            graph=graph,
            cache_key=key,
            t_max=t_max,
            resolve_owners=resolve_owners,
            rbd_id=rbd.id if rbd is not None else None,
            # Never a result from a current state on the diagram.
            store=writable and state is None,
            entitled=entitled,
            quick=run_quick,
            force=force,
            state=state,
            context={"exact": free.get("exact")},
            # Who ran it, from the app or which connector (#112).
            # How long it's kept, from their plan now (#282).
            run_info={**rbd_runs_service.run_info(ctx, surface, db=session,
                                                  rbd_owner=rbd.owner_id if rbd is not None else ctx.write_owner),
                      **({"run_token": run_token} if run_token else {})},
        )
        if code == 200:
            sim = res
            status = {"state": "done"}
        elif code == 202:
            job = res
            status = {"state": res["status"], "job_id": res["job_id"]}
        else:  # 429 (today's free runs used) or 503 (the queue is unavailable)
            return code, res
    elif cached is not None:
        sim = cached
        status = {"state": "saved"}
    elif not entitled:
        status = {"state": "pro_required", "message": SIMULATION_PRO_MESSAGE}
        if quick_ok:
            status["quick"] = free_sims_service.summary(session, ctx.uid)
    else:
        status = {"state": "not_run"}
    if on_request and sim is None:
        status["on_request"] = True
    if tasks_changed and cached is None and sim is None:
        status["tasks_changed"] = tasks_changed
        status["saved_at"] = saved_entry.get("computed_at")

    if sim is None and job is None and not entitled and not _has_figures(free):
        # Simulation-only diagram (no exact figures at all): the paywall, as
        # before — with the free quick run where it's allowed.
        if quick_ok:
            return 402, {**AVAILABILITY_PRO_PAYLOAD, "quick": free_sims_service.summary(session, ctx.uid)}
        return 402, AVAILABILITY_PRO_PAYLOAD

    out = rbd_jobs_service.availability_out(
        sim, free, status=status, state=state, entitled=entitled, graph=graph)
    if tree:
        out["tree_plan"] = {"position": tree["position"], "tasks": tasks_now}
    if sim is not None and sim.get("free_sims"):
        out["free_sims"] = sim["free_sims"]
    if job is not None:
        # With the runtime quote and the wait from the jobs ahead (#286).
        out["job"] = {k: job.get(k) for k in ("job_id", "status", "queue_position", "quick", "quote", "wait_s",
                                              "wait_text")}
        if job.get("free_sims"):
            out["free_sims"] = job["free_sims"]
        return 202, out
    return 200, out


#: Why the time to the first failure needs the simulation: a Pro feature, as every simulation.
FIRST_FAILURE_PRO_MESSAGE = (
    "The simulation runs thousands of histories: it's part of Pro. Subscribe to Pro, or download the diagram "
    "and run it locally with RePyability."
)


def first_failure_payload(
    session, ctx: AccessCtx, graph: dict, rbd, resolve_owners, *, t_max=None, covariates=None, band=None,
    current_state=None, target_reliability=None, evaluate_at=None, at_times=None, simulate: bool | None = None,
    quick: bool = False, surface: str = "app",
) -> tuple[int, dict]:
    """A repairable diagram's reliability (the time to its first system failure) as ``(status, payload)``,
    from new or from ``current_state`` (:mod:`backend.services.rbd_first_failure`).

    The exact answer (a series structure, or exponential lives and repairs) is free for everyone. A diagram
    with no exact route needs the simulation, which is Pro: an entitled user gets it unless ``simulate`` is
    False; without Pro, where quick runs are allowed (``surface``: the app, or MCP with
    ``MCP_FREE_QUICK_SIMS``) ``quick`` runs the free, time-capped one (429 ``free_sim_cap`` once the day's
    runs are used), else 402 with the reason and the quick offer. Shared by the REST endpoint and the MCP
    server, so both apply the same gate."""
    from backend.maintenance import rbd_tree_plan
    from backend.services import rbd_first_failure, rbd_next_failure

    if not graph.get("repairable"):
        raise AnalysisError("The time to the first system failure is for repairable diagrams; a non-repairable "
                            "diagram's reliability already is it.")
    # A block standing for a position takes its planned work from the position's tasks (as availability).
    graph, _tree = rbd_tree_plan.for_saved_rbd(ctx, rbd, graph)
    kw = dict(t_max=t_max, covariates=covariates, band=band, current_state=current_state,
              target_reliability=target_reliability, evaluate_at=evaluate_at, at_times=at_times)
    try:
        return 200, rbds_service.first_failure_graph(session, graph, resolve_owners, **kw)
    except rbd_first_failure.NeedsSimulation as exc:
        reason = exc.reason
    entitled = billing_service.premium_compute_allowed(session, ctx.user)
    quick_ok = not entitled and quick_sims_allowed(surface)
    if simulate is False or (not entitled and not (quick and quick_ok)):
        out = {"detail": f"{reason} {FIRST_FAILURE_PRO_MESSAGE if not entitled else ''}".strip(),
               "code": "needs_simulation" if entitled else "pro_required", "upgrade": not entitled,
               "needs_simulation": True, "reason": reason}
        if quick_ok:
            out["quick"] = free_sims_service.summary(session, ctx.uid)
        return (422 if entitled else 402), out
    free_day = None
    if not entitled:
        free_day = free_sims_service.consume(session, ctx.uid)
        if free_day is None:
            return 429, {"detail": free_sims_service.cap_message(), "code": "free_sim_cap", "upgrade": True,
                         "quick": free_sims_service.summary(session, ctx.uid)}
        opts = free_sims_service.options()
        simulation = {"budget": opts["time_budget_s"], "quick": True,
                      "max_n": min(opts["max_replications"] or rbd_next_failure.NEXT_FAILURE_SIMS,
                                   rbd_next_failure.NEXT_FAILURE_SIMS)}
    else:
        simulation = {"budget": rbd_next_failure.NEXT_FAILURE_TIME_BUDGET, "quick": False,
                      "max_n": rbd_next_failure.NEXT_FAILURE_SIMS}
    try:
        out = rbds_service.first_failure_graph(session, graph, resolve_owners, simulation=simulation, **kw)
    except Exception:
        free_sims_service.refund(session, ctx.uid, free_day)
        raise
    if free_day is not None:
        out["free_sims"] = free_sims_service.summary(session, ctx.uid)
    return 200, out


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


def standby_simulation(session, ctx: AccessCtx):
    """Leave to simulate the standby blocks set to be simulated (those
    RePyability has no exact reliability for): Pro only, like every
    simulation; without it they're refused (:func:`standby_pro_payload`)."""
    entitled = billing_service.premium_compute_allowed(session, ctx.user)
    return rbd_standby.simulation("run" if entitled else None)


def standby_pro_payload(exc: Exception) -> dict:
    """The 402 for a diagram whose standby block needs the simulation: the
    library's plain refusal, then what Pro adds."""
    reason = client_message(exc).split(" It's set to be simulated")[0]
    return {"detail": f"{reason} {rbd_standby.PRO_MESSAGE}", "code": "pro_required", "upgrade": True,
            "simulated_block": True}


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
            _remember_calc(session, ctx, rbd_id, graph, evaluate_at, band)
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
    """A generated script as a file download."""
    return Response(
        content=source,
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
    Calculator's "Evaluate at t") is the time the script ranks importance at.
    """
    rbd, _ = access_service.fetch_readable(session, "rbds", Rbd, rbd_id, ctx)
    if rbd is None or rbd.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "RBD not found."})
    try:
        filename, source = rbds_service.export_python(
            session, rbd.name, rbd.graph or {}, [*ctx.read_owners, rbd.owner_id], evaluate_at=t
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
