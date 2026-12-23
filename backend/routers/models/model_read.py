"""One model: read it (page, where it is used, validation, Download as Python), refit it,
change its parameters, rename it and delete it.
"""

from __future__ import annotations

import logging

from fastapi import Body, Depends, Query
from fastapi.responses import JSONResponse
from backend.db import get_session
from backend.fitting import FitError
from backend.services import models as models_service
from backend.services import model_split
from backend.services import samples as samples_service
from backend.services import access as access_service
from backend.services.access import AccessCtx, get_access
from backend.schema import Model
from backend.errors import client_message
from backend.library.entries import library_open
from backend.routers.models._base import _model_detail, router

# The package's one logger (getLogger gives every module the same object), under the name the
# one file had, so log lines read as before.
logger = logging.getLogger("backend.routers.models")


@router.get("/models/{model_id}")
def get_model(
    model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    if model.kind == "competing_risks":
        # Saved before the 90% rule and the counts by the horizon: refitted from its data.
        from backend import competing_risks

        model.results = competing_risks.refreshed(session, model)
    detail = {**_model_detail(model, ctx), **library_open(session, model.from_library, ctx)}
    detail["figures_changed_at"] = models_service.figures_changed_at(session, model)
    # "5 failed, 7 running" (#303), for a model saved before fits recorded it.
    split = model_split.split_for_model(session, model)
    if split is not None:
        detail["results"]["split"] = split
    return JSONResponse(content=detail)


@router.get("/models/{model_id}/used-in")
def model_used_in(
    model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    """Where a saved non-repairable model is used, by its id (so a rename keeps them): RBD blocks,
    fleet forecasts, saved analyses and, with Reliafy Maintenance, positions."""
    from backend.services import model_uses

    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    positions = None
    from backend.maintenance.access import allowed

    if allowed(ctx.user):
        from backend.maintenance import position_models
        from backend.routers import maintenance as maintenance_router

        try:
            positions = position_models.positions_using(maintenance_router.maintenance(ctx), model.id)
        except Exception:  # noqa: BLE001 - the rest of the list stands without the positions
            logger.warning("positions using model=%s failed", model.id, exc_info=True)
    return JSONResponse(content=model_uses.model_uses(session, model.id, ctx.list_owners, ctx.hidden, positions))


@router.get("/models/{model_id}/validation")
def model_validation(
    model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    """How good is this regression model? Harrell's C, the integrated Brier
    score against a covariate-free baseline and the time-dependent AUC.
    Stored at fit time; for a model saved before that, computed now from its
    dataset and cached (#176)."""
    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    if model.kind != "regression":
        return JSONResponse(status_code=422, content={"detail": "Only regression models have these scores."})
    return JSONResponse(content=models_service.ensure_validation(session, model))


@router.get("/models/{model_id}/export.py")
def export_model_python(
    model_id: str, at: float | None = Query(default=None, gt=0, allow_inf_nan=False),
    age: float | None = Query(default=None, gt=0, allow_inf_nan=False),
    times: str | None = Query(default=None, max_length=200),
    session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
):
    """Download as Python: a script that refits the model with SurPyval from
    the data it was fitted to (embedded) and prints the numbers on its page.
    ``at`` and ``age``: the time and the age survived asked in its Calculator;
    ``times``: one per life ("4000,3000"), of a correlated-lives model.
    Free for anyone who can view the model."""
    from backend.routers.rbds import python_download
    from backend.services import model_export

    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None or model.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    try:
        filename, source = model_export.export_python(session, model, at, age, times)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to export model %s as Python", model_id)
        return JSONResponse(status_code=500,
                            content={"detail": "Couldn't build the script. The error has been logged."})
    return python_download(filename, source)


@router.put("/models/{model_id}/fit")
def update_model_fit(
    model_id: str,
    distribution: str = Body(...),
    mapping: dict = Body(default={}),
    covariates: list[str] = Body(default=[]),
    formula: str | None = Body(default=None),
    unit: str | None = Body(default=None),
    offset: bool = Body(default=False),
    zi: bool = Body(default=False),
    lfp: bool = Body(default=False),
    fixed: dict | None = Body(default=None),
    mixture: int = Body(default=0),
    mixture_distribution: str | None = Body(default=None),
    how: str | None = Body(default=None),
    c_invert: bool = Body(default=False),
    include_mixtures: bool = Body(default=False),
    criterion: str | None = Body(default=None),
    frailty_family: str | None = Body(default=None),
    c_map: dict | None = Body(default=None),
    u_col: str | None = Body(default=None),
    covariate_units: dict | None = Body(default=None),
    cox: dict | None = Body(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Refit a saved model in place with an edited fit spec (same dataset).
    ``covariate_units`` omitted keeps the model's covariate units."""
    existing, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if existing is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    denial = access_service.write_denial(ctx, existing.owner_id)
    if denial:
        status, payload = denial
        return JSONResponse(status_code=status, content=payload)
    options = {"offset": offset, "zi": zi, "lfp": lfp, "fixed": fixed or None,
               "mixture": mixture, "mixture_distribution": mixture_distribution,
               "how": how, "c_invert": bool(c_invert), "include_mixtures": bool(include_mixtures),
               "criterion": criterion or None, "frailty_family": frailty_family or None,
               "c_map": c_map or None, "cox": cox or None, "u_col": u_col or None}
    try:
        model = models_service.update_fit(
            session, model_id, existing.owner_id, distribution,
            {k: (v or None) for k, v in mapping.items()},
            covariates, formula, unit,
            options if any(options.values()) else None,
            covariate_units=covariate_units,
        )
        access_service.stamp_editor(session, "models", model.id, ctx)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except models_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    return JSONResponse(content=_model_detail(model, ctx))


@router.put("/models/{model_id}/params")
def update_model_params(
    model_id: str,
    distribution: str = Body(...),
    params: list = Body(default=[]),
    unit: str | None = Body(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Change a model saved from parameters as a new version (same id): a typed-in figure or unit put
    right; the version it replaces is kept (spec.versions, spec.version counts up)."""
    existing, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if existing is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    denial = access_service.write_denial(ctx, existing.owner_id)
    if denial:
        status, payload = denial
        return JSONResponse(status_code=status, content=payload)
    try:
        model = models_service.update_params(session, model_id, existing.owner_id, distribution, params, unit)
        access_service.stamp_editor(session, "models", model.id, ctx)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except models_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    return JSONResponse(content=_model_detail(model, ctx))


@router.patch("/models/{model_id}")
def rename_model(
    model_id: str,
    name: str = Body(..., embed=True),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    existing, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if existing is not None:
        denial = access_service.write_denial(ctx, existing.owner_id)
        if denial:
            status, payload = denial
            return JSONResponse(status_code=status, content=payload)
    try:
        model = models_service.rename_model(session, model_id, name, ctx.write_owner)
        access_service.stamp_editor(session, "models", model.id, ctx)
    except models_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    return JSONResponse(content=_model_detail(model, ctx))


@router.delete("/models/{model_id}")
def delete_model(
    model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    model, via_share = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None or model.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})

    if access_service.can_write(ctx, model.owner_id):
        try:
            models_service.delete_model(session, model_id, ctx.write_owner)
        except models_service.ModelNotFound:
            return JSONResponse(status_code=404, content={"detail": "Model not found."})
    elif samples_service.is_sample(model.owner_id) or access_service.is_shared_with(session, ctx.uid, model_id):
        # Samples and shared-with-me artifacts aren't really deleted — just
        # hidden for this user.
        samples_service.hide_sample(session, ctx.uid, model_id)
    else:
        status, payload = access_service.write_denial(ctx, model.owner_id)
        return JSONResponse(status_code=status, content=payload)
    return JSONResponse(content={"ok": True})
