"""Degradation models and tracked-item (RUL) API."""

from __future__ import annotations

import json
import logging

from fastapi import APIRouter, HTTPException, Body, Depends, File, Form, UploadFile
from fastapi.responses import JSONResponse

from backend import degradation as degradation_fit
from backend.db import get_session
from backend.http_limits import read_upload
from backend.fitting import DISTRIBUTIONS, FitError
from backend.units import canonical_unit
from backend.services import billing as billing_service
from backend.services import datasets as datasets_service
from backend.services import degradation as degradation_service
from backend.services import samples as samples_service
from backend.services import access as access_service
from backend.services import shares as shares_service
from backend.services.access import AccessCtx, get_access
from backend.schema import DegradationModelDoc
from backend.errors import client_message
from backend.services.save_requests import creation_denied as _creation_denied
from backend.services.save_requests import resolve_dataset as _resolve_dataset

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

def _model_summary(doc, ctx: AccessCtx, n_items: int = 0) -> dict:
    results = doc.results or {}
    return {
        "id": doc.id,
        "name": doc.name,
        "kind": "degradation",
        "path_model": (results.get("path_model") or {}).get("name") or results.get("process_name"),
        **({"process": results["process"]} if results.get("process") else {}),
        "threshold": results.get("threshold"),
        "n_units": results.get("n_units"),
        "unit": results.get("unit", ""),
        "time_zero": degradation_service.time_zero(doc),
        "measurement_unit": results.get("measurement_unit", ""),
        "n_items": n_items,
        "dataset_id": doc.dataset_id,
        "is_sample": samples_service.is_sample(doc.owner_id),
        "read_only": not access_service.can_write(ctx, doc.owner_id),
        "updated_by": (doc.updated_by or {}).get("name"),
        "created_at": doc.created_at.isoformat(),
        "updated_at": doc.updated_at.isoformat(),
        "figures_changed_at": doc.figures_changed_at.isoformat() if doc.figures_changed_at else None,
    }


def _item_summary(item, ctx: AccessCtx, session=None, owners=None) -> dict:
    """An item for a read. With ``session``: its prediction at the life-bound level (a 90%
    one-sided lower bound), worked out again for the read if stored at another."""
    last = item.measurements[-1] if item.measurements else {}
    return {
        "id": item.id,
        "model_id": item.model_id,
        "name": item.name,
        "meta": item.meta or {},
        "n_measurements": len(item.measurements),
        "last_t": last.get("t"),
        "last_y": last.get("y"),
        "measurements": item.measurements,
        "prediction": degradation_service.at_life_level(session, item, owners) if session is not None
        else item.prediction,
        "is_sample": samples_service.is_sample(item.owner_id),
        "read_only": not access_service.can_write(ctx, item.owner_id),
        "created_at": item.created_at.isoformat(),
        "updated_at": item.updated_at.isoformat(),
    }


@router.get("/degradation/options")
def degradation_options(ctx: AccessCtx = Depends(get_access)) -> dict:
    return {
        "paths": [
            {"id": "best", "name": "Best (auto-select by AICc)"},
            *degradation_fit.PATH_MODELS.values(),
        ],
        "distributions": [
            # A bounded distribution (Beta, Uniform) can't fit crossing times.
            {"id": k, "name": v["name"]} for k, v in DISTRIBUTIONS.items() if not v.get("bounded")
        ],
        # Wear processes: one pair of parameters for the whole population (path gamma_process / wiener_process).
        "processes": [
            {"id": "gamma_process", "name": "Gamma process (wear only grows)"},
            {"id": "wiener_process", "name": "Wiener process (wear can dip)"},
        ],
        "population_methods": [
            {"id": "moments", "name": "Moments (Lu–Meeker)"},
            {"id": "reml", "name": "REML (linear paths, more robust)"},
        ],
    }


def _readings_frame(session, ctx: AccessCtx, dataset_id, contents):
    """``preview_frame`` reading a saved dataset's measurements part when it
    has one (its readings), else its one table."""
    if dataset_id:
        dataset = datasets_service.get_dataset(session, dataset_id, owner_id=ctx.write_owner)
        if dataset is None:
            raise FitError("Dataset not found.")
        return datasets_service.load_measurements(dataset), dataset.id
    return datasets_service.preview_frame(session, ctx.write_owner, None, contents)


_MAX_LEFT_OUT = 200


def _left_out_from_form(text: str | None) -> list[dict]:
    """The readings to fit without: a JSON list of ``{item, time, value}``."""
    if not (text or "").strip():
        return []
    try:
        rows = json.loads(text or "")
        out = [{"item": str(r["item"]), "time": float(r["time"]), "value": float(r["value"])} for r in rows]
    except (TypeError, ValueError, KeyError):
        raise FitError("leave_out must be a JSON list of readings, each {item, time, value}.") from None
    if len(out) > _MAX_LEFT_OUT:
        raise FitError(f"At most {_MAX_LEFT_OUT} readings can be left out of a fit: correct the dataset instead.")
    return out


def _spec_from_form(i, x, y, threshold, path, distribution, population_method, unit, measurement_unit,
                    y0=None, leave_out=None) -> dict:
    spec = {
        "mapping": {"i": i, "x": x, "y": y},
        "threshold": threshold,
        "path": path or "best",
        "distribution_id": distribution or "weibull",
        "population_method": population_method or "moments",
        "unit": canonical_unit(unit),
        "measurement_unit": (measurement_unit or "").strip(),
    }
    left_out = _left_out_from_form(leave_out)
    if left_out:
        spec["leave_out"] = left_out
    if degradation_fit.is_process(spec):
        # A wear process: a new part's wear (every item starts there at time 0), when known.
        if y0 not in (None, ""):
            try:
                spec["y0"] = float(y0)
            except ValueError:
                raise FitError("A new part's wear must be a number.") from None
        spec.pop("distribution_id")
        spec.pop("population_method")
    elif y0 not in (None, ""):
        raise FitError("A new part's wear (y0) applies to a wear process only (path gamma_process or "
                       "wiener_process).")
    return spec


@router.get("/degradation/readings")
def check_readings(
    dataset_id: str,
    i: str,
    x: str,
    y: str,
    direction: str | None = None,
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """A dataset's readings before a fit: the way they go to failure, and the ones that move away from it."""
    try:
        df, _ = _readings_frame(session, ctx, dataset_id, None)
        out = degradation_fit.readings_check(df, {"i": i, "x": x, "y": y}, direction)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    return JSONResponse(content=out)


@router.post("/degradation/fit")
def fit_preview(
    file: UploadFile | None = File(default=None),
    dataset_id: str | None = Form(default=None),
    i: str = Form(...),
    x: str = Form(...),
    y: str = Form(...),
    threshold: float = Form(...),
    path: str = Form(default="best"),
    distribution: str = Form(default="weibull"),
    population_method: str = Form(default="moments"),
    unit: str | None = Form(default=None),
    measurement_unit: str | None = Form(default=None),
    y0: str | None = Form(default=None),
    leave_out: str | None = Form(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Fit a degradation model for preview. Nothing is stored: an uploaded
    CSV is parsed in memory (``dataset_id`` is null) and stored on save.
    ``path`` gamma_process / wiener_process fits a wear process (``y0``: a
    new part's wear, optional). ``leave_out``: a JSON list of readings
    ``{item, time, value}`` to fit without."""
    try:
        contents = read_upload(file) if (file is not None and not dataset_id) else None
        df, preview_dataset_id = _readings_frame(session, ctx, dataset_id, contents)
        spec = _spec_from_form(i, x, y, threshold, path, distribution, population_method, unit, measurement_unit,
                               y0, leave_out)
        payload, _ = degradation_fit.fit(
            df, spec["mapping"], spec["threshold"], spec["path"],
            spec.get("distribution_id", "weibull"), spec.get("population_method", "moments"),
            spec["unit"], spec["measurement_unit"], y0=spec.get("y0"), leave_out=spec.get("leave_out"),
        )
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except HTTPException:
        raise
    except Exception:  # pragma: no cover - defensive
        logger.exception("Degradation fit failed")
        return JSONResponse(status_code=500, content={"detail": "Fit failed. The error has been logged."})
    return JSONResponse(content={"dataset_id": preview_dataset_id, "spec": spec, "results": payload})


@router.post("/degradation/models")
def save_model(
    name: str = Form(...),
    file: UploadFile | None = File(default=None),
    dataset_id: str | None = Form(default=None),
    i: str = Form(...),
    x: str = Form(...),
    y: str = Form(...),
    threshold: float = Form(...),
    path: str = Form(default="best"),
    distribution: str = Form(default="weibull"),
    population_method: str = Form(default="moments"),
    unit: str | None = Form(default=None),
    measurement_unit: str | None = Form(default=None),
    y0: str | None = Form(default=None),
    leave_out: str | None = Form(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    denied = _creation_denied(session, ctx, "degradation_models")
    if denied is not None:
        return denied
    denied = datasets_service.upload_denial(session, ctx, dataset_id, file)
    if denied is not None:
        status, payload = denied
        return JSONResponse(status_code=status, content=payload)
    try:
        dataset = _resolve_dataset(session, ctx, dataset_id, file)
        spec = _spec_from_form(i, x, y, threshold, path, distribution, population_method, unit, measurement_unit,
                               y0, leave_out)
        doc = degradation_service.save_model(session, name, dataset, spec, ctx.write_owner)
        access_service.stamp_editor(session, "degradation_models", doc.id, ctx)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except HTTPException:
        raise
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to save degradation model")
        return JSONResponse(status_code=500, content={"detail": "Failed to save. The error has been logged."})
    return JSONResponse(content={**_model_summary(doc, ctx), "spec": doc.spec, "results": doc.results})


@router.post("/degradation/models/from-params")
def save_process_from_params(
    name: str = Body(...),
    process: str = Body(default="gamma"),
    params: dict = Body(default={}),
    threshold: float | None = Body(default=None),
    y0: float | None = Body(default=None),
    unit: str | None = Body(default=None),
    measurement_unit: str | None = Body(default=None),
    notes: str | None = Body(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """A wear process typed in from its parameters (no data): ``process`` gamma (params alpha, the
    shape per unit of time, and beta, the rate per unit of wear) or wiener (mu, sigma), the wear
    limit ``threshold`` and a new part's wear ``y0`` (0 when blank). The REST twin of MCP
    ``change.model_save`` with a gamma_process or wiener_process distribution. Counts against the
    degradation model cap."""
    denied = _creation_denied(session, ctx, "degradation_models")
    if denied is not None:
        return denied
    if not (name or "").strip():
        return JSONResponse(status_code=422, content={"detail": "A name is required."})
    if threshold is None:
        return JSONResponse(status_code=422, content={"detail": "A wear process needs its wear limit (threshold)."})
    try:
        doc = degradation_service.save_process_from_params(
            session, name.strip()[:200], str(process or "").strip().lower(), params or {}, threshold, ctx.write_owner,
            y0=y0, unit=canonical_unit(unit) if unit else "", measurement_unit=(measurement_unit or "").strip()[:20],
            notes=(notes or "")[:500] or None)
        access_service.stamp_editor(session, "degradation_models", doc.id, ctx)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    return JSONResponse(content={**_model_summary(doc, ctx), "spec": doc.spec, "results": doc.results})


@router.get("/degradation/models")
def list_models(session=Depends(get_session), ctx: AccessCtx = Depends(get_access)) -> dict:
    shared_by = shares_service.shared_by_map(session, ctx.uid, "degradation_models") if ctx.is_personal else {}
    models = degradation_service.list_models(session, ctx.list_owners, ctx.hidden, shared=set(shared_by))
    # Every model's items in one query, without their readings (a count and the health rollup).
    items_by_model = degradation_service.items_by_model(session, models, ctx.read_owners, ctx.hidden)
    return {"models": [
        {**_model_summary(m, ctx, len(items_by_model[m.id])),
         "tracking": degradation_service.tracking_rollup(items_by_model[m.id]),
         **({"shared_by": shared_by[m.id]} if m.id in shared_by else {})}
        for m in models
    ]}


@router.get("/degradation/models/{model_id}")
def get_model(
    model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    doc, _ = access_service.fetch_readable(session, "degradation_models", DegradationModelDoc, model_id, ctx)
    if doc is None or doc.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    # The owner's tracked items ride along with a shared model (read-only).
    owners = [*ctx.read_owners, doc.owner_id]
    items = degradation_service.list_items(session, model_id, owners, ctx.hidden)
    return JSONResponse(content={
        **_model_summary(doc, ctx, len(items)),
        "spec": doc.spec,
        "results": degradation_service.current_results(session, doc, owners),
        "items": [_item_summary(it, ctx, session, owners) for it in items],
    })


@router.get("/degradation/models/{model_id}/export.py")
def export_python(
    model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
):
    """Download as Python: a script that refits the model with SurPyval from
    the readings it was fitted to (embedded) and prints the page's numbers.
    Free for anyone who can view the model."""
    from backend.routers.rbds import python_download
    from backend.services import degradation_export

    doc, _ = access_service.fetch_readable(session, "degradation_models", DegradationModelDoc, model_id, ctx)
    if doc is None or doc.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    try:
        filename, source = degradation_export.export_python(session, doc, [*ctx.read_owners, doc.owner_id])
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to export degradation model %s as Python", model_id)
        return JSONResponse(status_code=500, content={"detail": "Failed to export. The error has been logged."})
    return python_download(filename, source)


@router.get("/degradation/models/{model_id}/reliability")
def reliability(
    model_id: str,
    confidence: float = 0.90,
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Population reliability curve with two-stage confidence bounds at the
    requested confidence level (re-fitting the model on demand)."""
    from backend import degradation as degradation_fit

    doc, _ = access_service.fetch_readable(session, "degradation_models", DegradationModelDoc, model_id, ctx)
    if doc is None or doc.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    if not 0.0 < confidence < 1.0:
        return JSONResponse(status_code=422, content={"detail": "Confidence must be between 0 and 1 (exclusive)."})
    live = degradation_service.get_live_model(session, model_id, [*ctx.read_owners, doc.owner_id])
    if live is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    curves = degradation_fit.reliability_curves(live, alpha_ci=1.0 - confidence)
    if curves is None:
        return JSONResponse(status_code=422, content={"detail": "This model has no reliability curve."})
    return JSONResponse(content=degradation_fit._json_safe(curves))


@router.get("/degradation/models/{model_id}/reached")
def reached(
    model_id: str, by: float, session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """The chance each item the model was fitted to has reached the threshold by the time ``by`` (in the
    model's unit), and that at least one has: ``{by, items: [{id, chance}], any}``."""
    from backend import degradation as degradation_fit

    doc, _ = access_service.fetch_readable(session, "degradation_models", DegradationModelDoc, model_id, ctx)
    if doc is None or doc.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    if degradation_fit.is_process(doc.results or {}):
        return JSONResponse(status_code=422, content={"detail": "A wear process has no path for each item."})
    live = degradation_service.get_live_model(session, model_id, [*ctx.read_owners, doc.owner_id])
    if live is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    try:
        return JSONResponse(content=degradation_fit._json_safe(degradation_fit.reached_by(live, by)))
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})


@router.patch("/degradation/models/{model_id}")
def rename_model(
    model_id: str,
    name: str | None = Body(default=None, embed=True),
    time_zero: str | None = Body(default=None, embed=True),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Rename a model (``name``), or give the day every item's times count from (``time_zero``, an ISO day;
    "" for none) so its times can be read as dates."""
    if name is None and time_zero is None:
        return JSONResponse(status_code=422, content={"detail": "Give a name or a time_zero."})
    existing, _ = access_service.fetch_readable(session, "degradation_models", DegradationModelDoc, model_id, ctx)
    if existing is not None:
        denial = access_service.write_denial(ctx, existing.owner_id)
        if denial:
            status, payload = denial
            return JSONResponse(status_code=status, content=payload)
    try:
        doc = degradation_service.update_model(session, model_id, ctx.write_owner, name=name, zero=time_zero)
    except degradation_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    return JSONResponse(content=_model_summary(doc, ctx))


@router.delete("/degradation/models/{model_id}")
def delete_model(
    model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    doc, _ = access_service.fetch_readable(session, "degradation_models", DegradationModelDoc, model_id, ctx)
    if doc is None or doc.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    if access_service.can_write(ctx, doc.owner_id):
        try:
            degradation_service.delete_model(session, model_id, ctx.write_owner)
        except degradation_service.ModelNotFound:
            return JSONResponse(status_code=404, content={"detail": "Model not found."})
    elif samples_service.is_sample(doc.owner_id) or access_service.is_shared_with(session, ctx.uid, model_id):
        samples_service.hide_sample(session, ctx.uid, model_id)
    else:
        status, payload = access_service.write_denial(ctx, doc.owner_id)
        return JSONResponse(status_code=status, content=payload)
    return JSONResponse(content={"ok": True})


# ---- Tracked items ----------------------------------------------------------

@router.post("/degradation/models/{model_id}/items")
def create_item(
    model_id: str,
    name: str = Body(...),
    measurements: list = Body(default=[]),
    meta: dict = Body(default={}),
    fleet_id: str | None = Body(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    denied = _creation_denied(session, ctx, "tracked_items")
    if denied is not None:
        return denied
    try:
        item = degradation_service.create_item(
            session, model_id, name, measurements, ctx.write_owner, meta, fleet_id=fleet_id
        )
        access_service.stamp_editor(session, "tracked_items", item.id, ctx)
    except degradation_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    return JSONResponse(content=_item_summary(item, ctx))


@router.post("/degradation/models/{model_id}/items/from-readings")
def track_fitted_items(
    model_id: str,
    fleet_id: str = Body(..., embed=True),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Track every item the model was fitted to that the fleet doesn't hold yet, each with its readings."""
    denied = _creation_denied(session, ctx, "tracked_items")
    if denied is not None:
        return denied
    doc = degradation_service.get_model(session, model_id, ctx.write_owner)
    fleet = degradation_service.get_tracked_fleet(session, fleet_id, ctx.write_owner)
    if doc is None or fleet is None or fleet.model_id != model_id:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    try:
        units = degradation_service.untracked_units(session, doc, fleet_id, ctx.write_owner)
        room = billing_service.room_left(session, ctx.uid, "tracked_items") if ctx.is_personal else None
        if room is not None and room < len(units) and not billing_service.is_admin_user(ctx.user):
            return JSONResponse(status_code=402, content={
                "detail": billing_service.cap_room_message(session, ctx.uid, "tracked_items", len(units)),
                "code": "cap", "upgrade": True})
        for u in units:
            item = degradation_service.create_item(session, model_id, u["name"], u["measurements"], ctx.write_owner,
                                                   fleet_id=fleet_id)
            access_service.stamp_editor(session, "tracked_items", item.id, ctx)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    return JSONResponse(content={"added": len(units)})


@router.get("/degradation/models/{model_id}/items")
def list_items(
    model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    doc, _ = access_service.fetch_readable(session, "degradation_models", DegradationModelDoc, model_id, ctx)
    if doc is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    owners = [*ctx.read_owners, doc.owner_id]
    items = degradation_service.list_items(session, model_id, owners, ctx.hidden)
    return JSONResponse(content={"items": [_item_summary(it, ctx, session, owners) for it in items]})


@router.get("/degradation/models/{model_id}/items/{item_id}")
def get_item(
    model_id: str,
    item_id: str,
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    doc, _ = access_service.fetch_readable(session, "degradation_models", DegradationModelDoc, model_id, ctx)
    if doc is None:
        return JSONResponse(status_code=404, content={"detail": "Item not found."})
    owners = [*ctx.read_owners, doc.owner_id]
    item = degradation_service.get_item(session, model_id, item_id, owners)
    if item is None:
        return JSONResponse(status_code=404, content={"detail": "Item not found."})
    if not item.prediction or item.prediction.get("method") == "error":
        # A model refit may have fixed it (e.g. dataset was briefly missing).
        item = degradation_service.refresh_prediction(session, model_id, item, owners)
    return JSONResponse(content=_item_summary(item, ctx, session, owners))


@router.get("/degradation/models/{model_id}/items/{item_id}/prediction")
def item_prediction_at_confidence(
    model_id: str,
    item_id: str,
    confidence: float = 0.80,  # two-sided: its lower end is the 90% one-sided bound (the rule)
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Recompute one item's crossing prediction at a chosen confidence level
    (view-only — the stored prediction is unchanged). Lets the projection show
    the expected crossing and the crossing time at that confidence."""
    doc, _ = access_service.fetch_readable(session, "degradation_models", DegradationModelDoc, model_id, ctx)
    if doc is None:
        return JSONResponse(status_code=404, content={"detail": "Item not found."})
    owners = [*ctx.read_owners, doc.owner_id]
    try:
        pred = degradation_service.predict_item_at(session, model_id, item_id, confidence, owners)
    except degradation_service.ItemNotFound:
        return JSONResponse(status_code=404, content={"detail": "Item not found."})
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    return JSONResponse(content=pred)


@router.post("/degradation/models/{model_id}/items/{item_id}/measurements")
def add_measurement(
    model_id: str,
    item_id: str,
    t: float = Body(...),
    y: float = Body(...),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    existing = degradation_service.get_item(session, model_id, item_id, ctx.read_owners)
    if existing is not None:
        denial = access_service.write_denial(ctx, existing.owner_id)
        if denial:
            status, payload = denial
            return JSONResponse(status_code=status, content=payload)
    try:
        item = degradation_service.append_measurement(session, model_id, item_id, t, y, ctx.write_owner)
        access_service.stamp_editor(session, "tracked_items", item.id, ctx)
    except degradation_service.ItemNotFound:
        return JSONResponse(status_code=404, content={"detail": "Item not found."})
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    return JSONResponse(content=_item_summary(item, ctx))


@router.delete("/degradation/models/{model_id}/items/{item_id}")
def delete_item(
    model_id: str,
    item_id: str,
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    item = degradation_service.get_item(session, model_id, item_id, ctx.read_owners)
    if item is None:
        return JSONResponse(status_code=404, content={"detail": "Item not found."})
    if access_service.can_write(ctx, item.owner_id):
        try:
            degradation_service.delete_item(session, model_id, item_id, ctx.write_owner)
        except degradation_service.ItemNotFound:
            return JSONResponse(status_code=404, content={"detail": "Item not found."})
    elif samples_service.is_sample(item.owner_id):
        samples_service.hide_sample(session, ctx.uid, item_id)
    else:
        status, payload = access_service.write_denial(ctx, item.owner_id)
        return JSONResponse(status_code=status, content=payload)
    return JSONResponse(content={"ok": True})
