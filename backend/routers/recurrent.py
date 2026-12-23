"""Recurrent-event (repairable-system) models API."""

from __future__ import annotations

import json
import logging

from fastapi import APIRouter, HTTPException, Body, Depends, File, Form, UploadFile
from fastapi.responses import JSONResponse

from backend import recurrent as recurrent_fit
from backend import recurrent_models
from backend import recurrent_systems
from backend.db import get_session
from backend.http_limits import read_upload
from backend.fitting import FitError
from backend.units import canonical_unit
from backend.services import datasets as datasets_service
from backend.services import recurrent as recurrent_service
from backend.services import samples as samples_service
from backend.services import access as access_service
from backend.services import shares as shares_service
from backend.services.access import AccessCtx, get_access
from backend.schema import RecurrentModelDoc
from backend.errors import client_message
from backend.library.entries import library_open
from backend.services.save_requests import creation_denied as _creation_denied
from backend.services.save_requests import resolve_dataset as _resolve_dataset
from backend.services.save_requests import status_meanings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


def _spec_from_form(i, x, model, unit, *, c=None, n=None, tl=None, tr=None, t=None, mode=None,
                    z=None, ws=None, we=None, windows=None, baseline=None, m=None, dist=None, record_end=None,
                    systems=None, downtime=None, cost=None, one_stream=None, panel=None,
                    c_map=None, c_invert=None, block=None, same_ids=None, event_free=None) -> dict:
    mapping = {"i": i or "", "x": x}
    # No item column: every row is one stream of events (one system).
    if not i:
        if str(one_stream or "").strip().lower() not in ("1", "true", "yes", "on"):
            raise FitError("Say which column holds i (which system each row belongs to), or that every row is one "
                           "stream of events (one_stream).")
        mapping["one_stream"] = True
    # Counts at inspections: each row an inspection, n the failures found since the one before.
    if str(panel or "").strip().lower() in ("1", "true", "yes", "on"):
        mapping["panel"] = True
    # Ids typed two ways read as one system, and the systems with no failures that have no row in the data.
    if i and str(same_ids or "").strip().lower() in ("1", "true", "yes", "on"):
        mapping["same_ids"] = True
    quiet = recurrent_fit.event_free_count(event_free)
    if quiet:
        mapping["event_free"] = quiet
    # Optional modifiers (c/n/tl/tr); ``t`` is the legacy alias for ``tr``.
    # ``mode`` is each failure's mode (or cause): a growth projection's modes
    # (#232) and the MCF by cause (#65). ``ws``/``we`` are observation-window
    # columns and ``z`` the covariate columns (#65). ``block`` names each block of success or failure trials.
    for key, val in (("c", c), ("n", n), ("tl", tl), ("tr", tr or t), ("mode", mode), ("ws", ws), ("we", we),
                     ("downtime", downtime), ("cost", cost), ("block", block)):
        if val:
            mapping[key] = val
    if c:  # what the status column's values mean, as the dataset's reading keeps them
        mapping.update(status_meanings(c_map, c_invert))
    cols = [col for item in (z or []) for col in str(item).split(",") if col.strip()]
    if cols:
        mapping["z"] = [col.strip() for col in cols]
    spec = {"mapping": mapping, "model_id": (model or "crow_amsaa"), "unit": canonical_unit(unit)}
    options = {k: v for k, v in (("baseline", baseline), ("m", m), ("dist", dist)) if v not in (None, "")}
    if options:
        spec["options"] = options
    if windows:
        try:
            parsed = json.loads(windows) if windows.strip().startswith("{") else windows
        except ValueError:
            raise FitError("Windows must be JSON ({system: [[start, end], ...]}) or one 'system, start, end' "
                           "a line.")
        spec["windows"] = recurrent_models.parse_windows(parsed)
    # One end of test for every system with no end of record of its own.
    end = recurrent_fit.parse_record_end(record_end)
    if end is not None:
        spec["record_end"] = end
    # Fit only these systems (one, or a chosen set); none: every system.
    chosen = recurrent_systems.parse_systems(systems)
    if chosen:
        spec["systems"] = chosen
    return spec


def with_dataset_end(session, ctx: AccessCtx, dataset_id, spec: dict) -> dict:
    """``spec`` with the dataset's own end of record (its reading's ``record_end``) as the fit's end of test
    when none was typed: a typed end always wins."""
    if spec.get("record_end") is not None or not dataset_id:
        return spec
    dataset = datasets_service.get_dataset(session, dataset_id, owner_id=ctx.read_owners)
    end = recurrent_fit.dataset_record_end(dataset)
    return {**spec, "record_end": end} if end is not None else spec


def _model_summary(doc, ctx: AccessCtx) -> dict:
    r = doc.results or {}
    return {
        "id": doc.id,
        "name": doc.name,
        "kind": "recurrent",
        "model": (r.get("model") or {}).get("name"),
        "family": r.get("family", "nhpp"),
        "n_systems": r.get("n_systems"),
        "n_events": r.get("n_events"),
        "beta": r.get("beta"),
        "unit": r.get("unit", ""),
        "dataset_id": doc.dataset_id,
        "is_sample": samples_service.is_sample(doc.owner_id),
        **({"from_library": doc.from_library} if doc.from_library else {}),
        "read_only": not access_service.can_write(ctx, doc.owner_id),
        "updated_by": (doc.updated_by or {}).get("name"),
        "created_at": doc.created_at.isoformat(),
        "updated_at": doc.updated_at.isoformat(),
        "figures_changed_at": doc.figures_changed_at.isoformat() if doc.figures_changed_at else None,
    }


@router.get("/recurrent/options")
def recurrent_options(ctx: AccessCtx = Depends(get_access)) -> dict:
    """The models, by family (#65): ``nhpp`` (minimal repair), ``regression``
    (covariates) and ``renewal`` (imperfect repair), with the baselines the
    regression and ARI models take."""
    return {"models": recurrent_fit.all_models(),
            "baselines": [{"id": k, "name": v} for k, v in recurrent_models.BASELINE_NAMES.items()],
            "renewal_dists": [{"id": k, "name": v[:1].upper() + v[1:]}
                              for k, v in recurrent_models.RENEWAL_DIST_NAMES.items()]}


@router.post("/recurrent/fit")
def fit_preview(
    file: UploadFile | None = File(default=None),
    dataset_id: str | None = Form(default=None),
    i: str = Form(default=""),
    one_stream: str | None = Form(default=None),
    panel: str | None = Form(default=None),
    x: str = Form(...),
    c: str | None = Form(default=None),
    n: str | None = Form(default=None),
    tl: str | None = Form(default=None),
    tr: str | None = Form(default=None),
    t: str | None = Form(default=None),
    mode: str | None = Form(default=None),
    z: list[str] | None = Form(default=None),
    ws: str | None = Form(default=None),
    we: str | None = Form(default=None),
    windows: str | None = Form(default=None),
    record_end: str | None = Form(default=None),
    systems: list[str] | None = Form(default=None),
    downtime: str | None = Form(default=None),
    cost: str | None = Form(default=None),
    baseline: str | None = Form(default=None),
    dist: str | None = Form(default=None),
    m: str | None = Form(default=None),
    model: str = Form(default="crow_amsaa"),
    unit: str | None = Form(default=None),
    c_map: str | None = Form(default=None),
    c_invert: str | None = Form(default=None),
    block: str | None = Form(default=None),
    same_ids: str | None = Form(default=None),
    event_free: str | None = Form(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Fit a recurrent model for preview. Nothing is stored: an uploaded CSV
    is parsed in memory (``dataset_id`` is null) and stored on save."""
    try:
        contents = read_upload(file) if (file is not None and not dataset_id) else None
        df, preview_dataset_id = datasets_service.preview_frame(session, ctx.write_owner, dataset_id, contents)
        spec = _spec_from_form(i, x, model, unit, c=c, n=n, tl=tl, tr=tr, t=t, mode=mode, z=z, ws=ws, we=we,
                               windows=windows, baseline=baseline, m=m, dist=dist, record_end=record_end,
                               systems=systems, downtime=downtime, cost=cost, one_stream=one_stream,
                               panel=panel, c_map=c_map, c_invert=c_invert, block=block,
                               same_ids=same_ids, event_free=event_free)
        spec = with_dataset_end(session, ctx, dataset_id, spec)
        payload, _ = recurrent_fit.fit_spec(df, spec)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except HTTPException:
        raise
    except Exception:  # pragma: no cover - defensive
        logger.exception("Recurrent fit failed")
        return JSONResponse(status_code=500, content={"detail": "Fit failed. The error has been logged."})
    return JSONResponse(content={"dataset_id": preview_dataset_id, "spec": spec, "results": payload})


@router.post("/recurrent/models")
def save_model(
    name: str = Form(...),
    file: UploadFile | None = File(default=None),
    dataset_id: str | None = Form(default=None),
    i: str = Form(default=""),
    one_stream: str | None = Form(default=None),
    panel: str | None = Form(default=None),
    x: str = Form(...),
    c: str | None = Form(default=None),
    n: str | None = Form(default=None),
    tl: str | None = Form(default=None),
    tr: str | None = Form(default=None),
    t: str | None = Form(default=None),
    mode: str | None = Form(default=None),
    z: list[str] | None = Form(default=None),
    ws: str | None = Form(default=None),
    we: str | None = Form(default=None),
    windows: str | None = Form(default=None),
    record_end: str | None = Form(default=None),
    systems: list[str] | None = Form(default=None),
    downtime: str | None = Form(default=None),
    cost: str | None = Form(default=None),
    baseline: str | None = Form(default=None),
    dist: str | None = Form(default=None),
    m: str | None = Form(default=None),
    model: str = Form(default="crow_amsaa"),
    unit: str | None = Form(default=None),
    c_map: str | None = Form(default=None),
    c_invert: str | None = Form(default=None),
    block: str | None = Form(default=None),
    same_ids: str | None = Form(default=None),
    event_free: str | None = Form(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    denied = _creation_denied(session, ctx, "models")
    if denied is not None:
        return denied
    denied = datasets_service.upload_denial(session, ctx, dataset_id, file)
    if denied is not None:
        status, payload = denied
        return JSONResponse(status_code=status, content=payload)
    try:
        dataset = _resolve_dataset(session, ctx, dataset_id, file)
        spec = _spec_from_form(i, x, model, unit, c=c, n=n, tl=tl, tr=tr, t=t, mode=mode, z=z, ws=ws, we=we,
                               windows=windows, baseline=baseline, m=m, dist=dist, record_end=record_end,
                               systems=systems, downtime=downtime, cost=cost, one_stream=one_stream,
                               panel=panel, c_map=c_map, c_invert=c_invert, block=block,
                               same_ids=same_ids, event_free=event_free)
        spec = with_dataset_end(session, ctx, dataset.id, spec)
        doc = recurrent_service.save_model(session, name, dataset, spec, ctx.write_owner)
        access_service.stamp_editor(session, "recurrent_models", doc.id, ctx)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except HTTPException:
        raise
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to save recurrent model")
        return JSONResponse(status_code=500, content={"detail": "Failed to save. The error has been logged."})
    return JSONResponse(content={**_model_summary(doc, ctx), "spec": doc.spec, "results": doc.results})


@router.post("/recurrent/from-params")
def save_from_params(
    name: str = Form(...),
    model: str = Form(default="crow_amsaa"),
    alpha: float = Form(...),
    beta: float = Form(...),
    horizon: float = Form(...),
    unit: str | None = Form(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Build and save a recurrent model from known parameters — no dataset."""
    denied = _creation_denied(session, ctx, "models")
    if denied is not None:
        return denied
    try:
        params = [{"name": "alpha", "value": alpha}, {"name": "beta", "value": beta}]
        doc = recurrent_service.save_from_params(session, name, model, params, horizon, unit or "", ctx.write_owner)
        access_service.stamp_editor(session, "recurrent_models", doc.id, ctx)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except HTTPException:
        raise
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to save recurrent model from params")
        return JSONResponse(status_code=500, content={"detail": "Failed to save. The error has been logged."})
    return JSONResponse(content={**_model_summary(doc, ctx), "spec": doc.spec, "results": doc.results})


@router.get("/recurrent/models")
def list_models(session=Depends(get_session), ctx: AccessCtx = Depends(get_access)) -> dict:
    shared_by = shares_service.shared_by_map(session, ctx.uid, "recurrent_models") if ctx.is_personal else {}
    models = recurrent_service.list_models(session, ctx.list_owners, ctx.hidden, shared=set(shared_by))
    return {"models": [
        {**_model_summary(m, ctx), **({"shared_by": shared_by[m.id]} if m.id in shared_by else {})}
        for m in models
    ]}


@router.get("/recurrent/models/{model_id}")
def get_model(model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    doc, _ = access_service.fetch_readable(session, "recurrent_models", RecurrentModelDoc, model_id, ctx)
    if doc is None or doc.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    doc = recurrent_service.ensure_diagnostics(session, doc)  # #81: bounds and tests for older saves
    doc = recurrent_service.current_results(session, doc)  # 90% intervals and today's verdicts, on read
    return JSONResponse(content={**_model_summary(doc, ctx), "spec": doc.spec, "results": doc.results,
                                 **library_open(session, doc.from_library, ctx)})


@router.get("/recurrent/models/{model_id}/export.py")
def export_python(model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)):
    """Download as Python: a script that refits the model with SurPyval from
    the events it was fitted to (embedded) and prints the page's numbers.
    Free for anyone who can view the model."""
    from backend.routers.rbds import python_download
    from backend.services import recurrent_export

    doc, _ = access_service.fetch_readable(session, "recurrent_models", RecurrentModelDoc, model_id, ctx)
    if doc is None or doc.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    try:
        filename, source = recurrent_export.export_python(session, doc, [*ctx.read_owners, doc.owner_id])
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to export recurrent model %s as Python", model_id)
        return JSONResponse(status_code=500, content={"detail": "Failed to export. The error has been logged."})
    return python_download(filename, source)


@router.patch("/recurrent/models/{model_id}")
def rename_model(
    model_id: str, name: str = Body(..., embed=True),
    session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    existing, _ = access_service.fetch_readable(session, "recurrent_models", RecurrentModelDoc, model_id, ctx)
    if existing is not None:
        denial = access_service.write_denial(ctx, existing.owner_id)
        if denial:
            status, payload = denial
            return JSONResponse(status_code=status, content=payload)
    try:
        doc = recurrent_service.rename_model(session, model_id, name, ctx.write_owner)
        access_service.stamp_editor(session, "recurrent_models", doc.id, ctx)
    except recurrent_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    return JSONResponse(content=_model_summary(doc, ctx))


@router.delete("/recurrent/models/{model_id}")
def delete_model(model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    doc, _ = access_service.fetch_readable(session, "recurrent_models", RecurrentModelDoc, model_id, ctx)
    if doc is None or doc.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    if access_service.can_write(ctx, doc.owner_id):
        try:
            recurrent_service.delete_model(session, model_id, ctx.write_owner)
        except recurrent_service.ModelNotFound:
            return JSONResponse(status_code=404, content={"detail": "Model not found."})
    elif samples_service.is_sample(doc.owner_id) or access_service.is_shared_with(session, ctx.uid, model_id):
        samples_service.hide_sample(session, ctx.uid, model_id)
    else:
        status, payload = access_service.write_denial(ctx, doc.owner_id)
        return JSONResponse(status_code=status, content=payload)
    return JSONResponse(content={"ok": True})


@router.post("/recurrent/models/{model_id}/predict")
def predict(
    model_id: str, horizon: float = Body(..., embed=True),
    session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Expected cumulative failures by a future time, from the saved model."""
    doc, _ = access_service.fetch_readable(session, "recurrent_models", RecurrentModelDoc, model_id, ctx)
    if doc is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    try:
        live = recurrent_service.get_live_model(session, model_id, [*ctx.read_owners, doc.owner_id])
        return JSONResponse(content=recurrent_fit.predict(live, float(horizon)))
    except recurrent_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    except (FitError, ValueError, TypeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})


@router.get("/recurrent/models/{model_id}/projection")
def projection_view(
    model_id: str, mode_column: str | None = None,
    session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """The growth-projection panel's inputs: the dataset's columns, the
    failure modes in the chosen column, and the saved settings and result."""
    doc, _ = access_service.fetch_readable(session, "recurrent_models", RecurrentModelDoc, model_id, ctx)
    if doc is None or doc.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    view = recurrent_service.projection_view(session, doc, mode_column)
    return JSONResponse(content={**view, "can_save": access_service.can_write(ctx, doc.owner_id)})


@router.post("/recurrent/models/{model_id}/projection")
def projection(
    model_id: str, body: dict = Body(...),
    session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Reliability growth projection (AMSAA-Crow; SurPyval's
    ``CrowAMSAA.projection``) from the model's event data. JSON
    ``{fef: {mode: factor}, bc?: [mode], test_end?, mode_column?, save?}``.
    Exact and quick, not metered. Saved with the model (settings and result)
    when the caller can edit it and ``save`` isn't false; a viewer gets the
    numbers without saving."""
    doc, _ = access_service.fetch_readable(session, "recurrent_models", RecurrentModelDoc, model_id, ctx)
    if doc is None or doc.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    try:
        payload = recurrent_service.run_projection(
            session, doc, fef=body.get("fef"), bc=body.get("bc"), test_end=body.get("test_end"),
            mode_column=body.get("mode_column"))
    except (FitError, ValueError, TypeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    saved = False
    if body.get("save", True) and access_service.can_write(ctx, doc.owner_id):
        recurrent_service.save_projection(session, doc, payload, body.get("mode_column"), doc.owner_id)
        access_service.stamp_editor(session, "recurrent_models", doc.id, ctx)
        saved = True
    return JSONResponse(content={"result": payload, "saved": saved})


@router.post("/recurrent/models/{model_id}/overhaul")
def overhaul(
    model_id: str, body: dict = Body(...),
    session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Optimal overhaul interval (minimal repair between overhauls) from the
    saved model. JSON ``{cost_repair, cost_overhaul, t_max?}``. Read-only: a
    shared viewer may compute it, and nothing is written. Not metered."""
    doc, _ = access_service.fetch_readable(session, "recurrent_models", RecurrentModelDoc, model_id, ctx)
    if doc is None or doc.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    if body.get("cost_repair") is None or body.get("cost_overhaul") is None:
        return JSONResponse(status_code=422, content={"detail": "Provide both the repair and overhaul costs."})
    try:
        live = recurrent_service.get_live_model(session, model_id, [*ctx.read_owners, doc.owner_id])
        return JSONResponse(content=recurrent_fit.optimal_overhaul(
            live, body["cost_repair"], body["cost_overhaul"], t_max=body.get("t_max"),
            data_end=(doc.results or {}).get("end_of_observation")))
    except recurrent_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    except (FitError, ValueError, TypeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})


@router.post("/recurrent/models/{model_id}/release-time")
def release_time(
    model_id: str, body: dict = Body(...),
    session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """The best time to stop testing and release (Okumoto and Goel) from a
    saved software growth model. JSON ``{test_cost, fix_cost, field_cost,
    life?, reliability?, mission?, per_week?}``. Read-only, like the overhaul interval."""
    from backend import recurrent_software as software

    doc, _ = access_service.fetch_readable(session, "recurrent_models", RecurrentModelDoc, model_id, ctx)
    if doc is None or doc.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    try:
        live = recurrent_service.get_live_model(session, model_id, [*ctx.read_owners, doc.owner_id])
        return JSONResponse(content=software.release_plan(
            live, body.get("test_cost"), body.get("fix_cost"), body.get("field_cost"), life=body.get("life"),
            reliability=body.get("reliability"), mission=body.get("mission"),
            data_end=(doc.results or {}).get("end_of_observation"), per_week=body.get("per_week"),
            others=((doc.results or {}).get("faults") or {}).get("others")))
    except recurrent_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    except (FitError, ValueError, TypeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})


@router.post("/recurrent/models/{model_id}/prediction-check")
def prediction_check(
    model_id: str,
    session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Run the prediction check on a saved model's data (one stream of
    failures) and keep it with the model. Takes up to a minute; it writes,
    so it needs edit access (a viewer sees the kept result)."""

    doc, _ = access_service.fetch_readable(session, "recurrent_models", RecurrentModelDoc, model_id, ctx)
    if doc is None or doc.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    if not access_service.can_write(ctx, doc.owner_id):
        return JSONResponse(status_code=403, content={"detail": "Only someone who can edit this model can run the "
                                                                "prediction check."})
    try:
        result = recurrent_service.prediction_check(session, doc)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    access_service.stamp_editor(session, "recurrent_models", doc.id, ctx)
    return JSONResponse(content={"result": result})


@router.post("/recurrent/models/{model_id}/calculate")
def calculate(
    model_id: str, body: dict = Body(...),
    session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """The Calculator's values with their 90% bounds, from the saved model.
    JSON ``{t, start?, profile?, service_level?}``: expected failures per
    system from new at ``t``, the failure rate and MTBF there, and over
    ``[start, t]`` the expected failures with the count's range and the
    stock to hold at ``service_level`` (90% unless given); ``profile`` the
    covariate values for a covariate model (``{column: level or number}``). An imperfect-repair model is simulated,
    beyond the data too. Read-only, not metered."""
    from backend import recurrent_forecast

    doc, _ = access_service.fetch_readable(session, "recurrent_models", RecurrentModelDoc, model_id, ctx)
    if doc is None or doc.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    try:
        live = recurrent_service.get_live_model(session, model_id, [*ctx.read_owners, doc.owner_id])
        return JSONResponse(content=recurrent_forecast.calculate(
            live, doc.results or {}, body.get("t"), start=body.get("start"), profile=body.get("profile"),
            service_level=body.get("service_level")))
    except recurrent_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    except (FitError, ValueError, TypeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})


@router.post("/recurrent/models/{model_id}/mtbf-target")
def mtbf_target(
    model_id: str, body: dict = Body(...),
    session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """The model's MTBF against time with its 90% range, and when it gets to a target. JSON ``{target?, until?,
    at?}``: ``target`` the MTBF, ``until`` how far the curve goes, ``at`` a time to give the MTBF at. Read-only,
    not metered."""
    from backend import recurrent_reach

    doc, _ = access_service.fetch_readable(session, "recurrent_models", RecurrentModelDoc, model_id, ctx)
    if doc is None or doc.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    try:
        live = recurrent_service.get_live_model(session, model_id, [*ctx.read_owners, doc.owner_id])
        return JSONResponse(content=recurrent_reach.mtbf_target(
            live, doc.results or {}, body.get("target"), until=body.get("until"), at=body.get("at")))
    except recurrent_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    except (FitError, ValueError, TypeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})


@router.post("/recurrent/models/{model_id}/next-failure")
def next_failure(
    model_id: str, body: dict = Body(...),
    session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """A system's next failure at its age, from the saved model (the same
    numbers as the ``analyse next_failure`` tool). JSON ``{age, within?,
    quantiles?}``: the failure rate and MTBF now, the chance of a failure
    within each time ahead with its 90% one-sided upper bound, and the
    quantiles of the time to the next failure with their 90% one-sided lower
    bounds (minimal repair). Read-only, not metered."""
    doc, _ = access_service.fetch_readable(session, "recurrent_models", RecurrentModelDoc, model_id, ctx)
    if doc is None or doc.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    if body.get("age") is None:
        return JSONResponse(status_code=422, content={"detail": "Give the system's age now."})
    try:
        live = recurrent_service.get_live_model(session, model_id, [*ctx.read_owners, doc.owner_id])
        out = recurrent_fit.next_failure(live, body["age"], within=body.get("within"),
                                         quantiles=body.get("quantiles"))
        return JSONResponse(content={**out, "unit": (doc.results or {}).get("unit", "")})
    except recurrent_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    except (FitError, ValueError, TypeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})


@router.post("/recurrent/models/{model_id}/from-now")
def from_now(
    model_id: str, horizon: float = Body(..., embed=True), service_level: float | None = Body(None, embed=True),
    session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """The fleet's failures over the next ``horizon`` from where each of the
    model's systems is now (the end of its record), with a 90% range of the
    count (chance and the fit's uncertainty), the expected number's own range,
    and the stock to hold for ``service_level`` (the chance of not running
    out, 90% unless given); imperfect repair by simulation."""
    from backend import recurrent_forecast

    doc, _ = access_service.fetch_readable(session, "recurrent_models", RecurrentModelDoc, model_id, ctx)
    if doc is None or doc.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    try:
        live = recurrent_service.get_live_model(session, model_id, [*ctx.read_owners, doc.owner_id])
        return JSONResponse(content=recurrent_forecast.from_now(live, horizon, service_level, doc.results or {}))
    except recurrent_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    except (FitError, ValueError, TypeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
