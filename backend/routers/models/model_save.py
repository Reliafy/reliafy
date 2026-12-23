"""Models: the list, and making one (from a fit, a library record, a prior, parameters, an
adjustment or per-demand counts).
"""

from __future__ import annotations

import logging

from fastapi import Body, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from backend import config
from backend.db import get_session
from backend.http_limits import read_upload
from backend.fitting import FitError, covariate_units_from_form, options_from_form, per_demand_batches_from_df
from backend import regression_diagnostics
from backend.services import datasets as datasets_service
from backend.services import models as models_service
from backend.services import shares as shares_service
from backend.services import access as access_service
from backend.services.access import AccessCtx, get_access
from backend.schema import Dataset, Model
from backend.errors import client_message
from backend.services.save_requests import creation_denied as _creation_denied
from backend.routers.models._base import _model_detail, _model_summary, router

# The package's one logger (getLogger gives every module the same object), under the name the
# one file had, so log lines read as before.
logger = logging.getLogger("backend.routers.models")


@router.get("/models")
def list_models(with_correlated: bool = False, session=Depends(get_session),
                ctx: AccessCtx = Depends(get_access)) -> dict:
    """The workspace's life models. ``with_correlated``: correlated-lives models too (the
    Models page lists them; no picker of one life does)."""
    shared_by = shares_service.shared_by_map(session, ctx.uid, "models") if ctx.is_personal else {}
    return {
        "models": [
            {**_model_summary(m, ctx),
             **({"shared_by": shared_by[m.id]} if m.id in shared_by else {})}
            for m in models_service.list_models(session, ctx.list_owners, ctx.hidden, shared=set(shared_by),
                                                brief=True, with_correlated=with_correlated)
        ]
    }


@router.post("/models")
def save_model(
    name: str = Form(...),
    distribution: str = Form(...),
    file: UploadFile | None = File(default=None),
    dataset_id: str | None = Form(default=None),
    x: str | None = Form(default=None),
    c: str | None = Form(default=None),
    n: str | None = Form(default=None),
    xl: str | None = Form(default=None),
    xr: str | None = Form(default=None),
    tl: str | None = Form(default=None),
    tr: str | None = Form(default=None),
    x2: str | None = Form(default=None),
    x2_unit: str | None = Form(default=None),
    # Correlated lives: the other lives, their distributions and the copula, as JSON.
    correlated: str | None = Form(default=None),
    i: str | None = Form(default=None),
    e: str | None = Form(default=None),
    g: str | None = Form(default=None),
    group: str | None = Form(default=None),
    z: list[str] = Form(default=[]),
    formula: str | None = Form(default=None),
    unit: str | None = Form(default=None),
    offset: str | None = Form(default=None),
    zi: str | None = Form(default=None),
    lfp: str | None = Form(default=None),
    fixed: str | None = Form(default=None),
    mixture: str | None = Form(default=None),
    mixture_distribution: str | None = Form(default=None),
    how: str | None = Form(default=None),
    heuristic: str | None = Form(default=None),
    rr: str | None = Form(default=None),
    c_invert: str | None = Form(default=None),
    include_mixtures: str | None = Form(default=None),
    criterion: str | None = Form(default=None),
    frailty_family: str | None = Form(default=None),
    c_map: str | None = Form(default=None),
    u_col: str | None = Form(default=None),
    item_lives: str | None = Form(default=None),
    covariate_units: str | None = Form(default=None),
    cox: str | None = Form(default=None),
    reading_once: str | None = Form(default=None),
    one_period: str | None = Form(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Fit and persist a model from a fit spec and either an uploaded CSV
    (``file``) or an existing saved dataset (``dataset_id``).
    ``reading_once``: "true" when the columns were read another way for this
    fit only, so later fits from the dataset don't start from it.
    ``covariate_units`` (optional, regression): a JSON object of each
    covariate's unit, ``{"temp_C": "°C"}``.
    ``one_period``: what the fit page asked of rows that may be one period's failures and
    what was in service at its end: "unanswered", or "yes" with every unit still counted from
    new. Kept with the results, so the model's page says it too."""
    denied = _creation_denied(session, ctx, "models")
    if denied is not None:
        return denied
    # ``i`` (#60): an item column, for covariates that change over time.
    # e / g: the failure-mode and group columns of a competing-risks fit (#177).
    # ``group`` (#179): the Group by column of a shared-frailty model.
    mapping = {
        "x": x, "c": c, "n": n, "xl": xl, "xr": xr, "tl": tl, "tr": tr,
        "i": i, "e": e, "g": g, "group": group,
        # Two clocks: the second clock's column (its unit, x2_unit, goes in the options).
        "x2": x2,
    }
    try:
        if dataset_id:
            # Scope to the workspace principal (+samples) so the saved model
            # only ever references a dataset its own owner can re-fetch.
            dataset = datasets_service.get_dataset(session, dataset_id, owner_id=ctx.write_owner)
            if dataset is None:
                return JSONResponse(
                    status_code=404, content={"detail": "Dataset not found."}
                )
        elif file is not None:
            dataset = datasets_service.create_dataset(
                session, datasets_service.default_name(file.filename), read_upload(file), ctx.write_owner
            )
        else:
            return JSONResponse(
                status_code=422,
                content={"detail": "Provide a CSV file or a dataset_id."},
            )
        model = models_service.save_model(
            session, name, dataset, distribution, mapping, z, formula, unit,
            owner_id=ctx.write_owner,
            options=regression_diagnostics.with_cox_form(options_from_form(
                offset, zi, lfp, fixed, mixture, mixture_distribution, how, c_invert=c_invert,
                include_mixtures=include_mixtures, c_map=c_map, criterion=criterion,
            frailty_family=frailty_family, u_col=u_col, item_lives=item_lives, x2_unit=x2_unit,
            heuristic=heuristic, rr=rr, correlated=correlated,
            ), cox),
            covariate_units=covariate_units_from_form(covariate_units),
            reading_once=str(reading_once or "").lower() in ("true", "1"),
            one_period=one_period,
        )
        access_service.stamp_editor(session, "models", model.id, ctx)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except HTTPException:
        raise
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to save model")
        return JSONResponse(
            status_code=500, content={"detail": "Failed to save the model. The error has been logged."}
        )
    return JSONResponse(content=_model_detail(model, ctx))


@router.post("/models/from-library")
def create_from_library(record_id: str = Body(..., embed=True), name: str | None = Body(default=None, embed=True),
                        length_ft: float | None = Body(default=None, embed=True),
                        covariates: dict | None = Body(default=None, embed=True),
                        session=Depends(get_session), ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """A record of the reliability data library saved as a model in the user's models, under its
    ``covariates`` (a pipe's length, the clock and running hours a year, the demands a year for a
    probability per demand, a handbook part's environment and quality; get the record's
    ``covariates`` for the list): an exponential that keeps the record's gamma (or lognormal) on the
    rate, its 5–95% range as the interval (the spread across plants), the record id, citation and
    covariates kept. ``length_ft`` is the old name of the pipe's length. A covariate with no value
    and no default is refused in words. Counts against the model cap."""
    from backend.maintenance import library_models

    denied = _creation_denied(session, ctx, "models")
    if denied is not None:
        return denied
    try:
        model, _ = library_models.save_record_model(session, ctx.write_owner, record_id, name, owners=ctx.read_owners,
                                                    length_ft=length_ft, covariates=covariates)
        access_service.stamp_editor(session, "models", model.id, ctx)
    except ValueError as exc:  # Invalid
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    return JSONResponse(content=_model_detail(model, ctx))


@router.get("/library/used")
def library_used(session=Depends(get_session), ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """The data library records behind the user's latest models from the library."""
    from backend.maintenance import library_models

    return JSONResponse(content={"records": library_models.recently_used(session, ctx.read_owners)})


@router.post("/models/fit-with-prior")
def fit_with_prior(body: dict = Body(...), session=Depends(get_session), ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """Life data fitted with a prior (New model's "With a prior", the Library page's Use as a prior…):
    dataset_id (a saved dataset) or content (the table as CSV text: values pasted or a file),
    time_column, censor_column (0 failed, 1 still running, -1 found failed some time before; c_invert flips
    0 and 1, c_map {value: 0 | 1 | -1} maps other values), xl_column and xr_column (last seen working and
    found failed, for the rows with no time_column value, or for every row without one), unit (the times' unit), distribution (exponential, weibull, lognormal), prior {kind:
    library, record_id, covariates?, shape?} (the record's covariates: a pipe's length, the clock, the
    demands a year...), {kind: model, model_id}, {kind: params, distribution, params, unit}, {kind:
    around, distribution, params, unit} or {kind: b10, b10, shape, unit}: the priors the Explorer's
    "Fit a life model…" takes, but the class's history), trust, age (adds the reliability there), need (a
    required B10: adds the chance it is met), one_period (as POST /models takes it).
    Previewed (a refusal comes back as {refused}); with save true, saved as a model (counts against the
    model cap)."""
    from backend.maintenance import library_models
    from backend.services import bayes_life

    content = body.get("content")
    if content is not None:
        content = str(content).encode()
        if len(content) > config.MAX_UPLOAD_BYTES:
            return JSONResponse(status_code=413, content={"detail": "That table is over the 5 MB limit."})
    try:
        model, result = library_models.fit_dataset(
            session, ctx.read_owners, str(body.get("dataset_id") or ""), str(body.get("time_column") or ""),
            body.get("censor_column") or None, body.get("unit") or "hours", body.get("prior") or {},
            body.get("distribution") or "exponential", body.get("trust") or "guide", bool(body.get("c_invert")),
            hidden=ctx.hidden, content=content,
            c_map=body.get("c_map") if isinstance(body.get("c_map"), dict) else None, age=body.get("age"),
            need=body.get("need"), xl_column=body.get("xl_column") or None, xr_column=body.get("xr_column") or None)
    except KeyError:
        return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
    except ValueError as exc:
        return JSONResponse(content={"refused": client_message(exc)})
    result["one_period"] = body.get("one_period")
    if not body.get("save"):
        result.pop("one_period")
        result.pop("rows", None)
        return JSONResponse(content=result)
    denied = _creation_denied(session, ctx, "models")
    if denied is not None:
        return denied
    # The user's own table and columns go with the model (not a table of
    # shortest / longest times), so a refit from it starts from the same reading.
    dataset = None
    if body.get("dataset_id"):
        dataset = datasets_service.get_dataset(session, str(body["dataset_id"]), ctx.read_owners)
    elif content is not None:
        label = str(body.get("name") or result.get("label") or "Life data").strip()[:150]
        dataset = datasets_service.create_dataset(session, f"{label}: data", content, ctx.write_owner)
    mapping = {"x": str(body.get("time_column") or ""), "c": body.get("censor_column") or "",
               **{k: str(body[f"{k}_column"]) for k in ("xl", "xr") if body.get(f"{k}_column")}}
    options = {"c_invert": bool(body.get("c_invert")) or None,
               "c_map": body.get("c_map") if isinstance(body.get("c_map"), dict) else None}
    doc = bayes_life.save(session, ctx.write_owner, model, result, None, body.get("name"),
                          dataset=dataset, mapping=mapping if mapping["x"] or mapping.get("xl") else None, options=options)
    access_service.stamp_editor(session, "models", doc.id, ctx)
    return JSONResponse(content=_model_detail(doc, ctx))


@router.post("/models/from-params")
def create_from_params(
    name: str = Body(...),
    distribution: str = Body(...),
    params: list = Body(default=[]),
    unit: str | None = Body(default=None),
    extras: dict | None = Body(default=None),
    notes: str | None = Body(default=None),
    evidence: dict | None = Body(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Create a parameters-only model (no data) — reliability functions and
    life metrics, but no probability plot. ``notes``: where the numbers come
    from ("Supplier's figure: data sheet DS-200"), kept with the model and
    shown as its source where it's attached. ``evidence`` in place of
    ``params``, for an exponential: ``{"failures", "total_time",
    "terminated": "time" | "failure"}``, a constant rate with its exact
    bounds. Counts against the model cap."""
    denied = _creation_denied(session, ctx, "models")
    if denied is not None:
        return denied
    if not (name or "").strip():
        return JSONResponse(status_code=422, content={"detail": "A name is required."})
    try:
        model = models_service.import_model(
            session, ctx.write_owner, name.strip(),
            distribution=distribution, unit=unit, params=params, extras=extras,
            notes=(notes or "")[:500] or None, evidence=evidence,
        )
        access_service.stamp_editor(session, "models", model.id, ctx)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    return JSONResponse(content=_model_detail(model, ctx))


@router.post("/models/{model_id}/adjust")
def adjust_model(
    model_id: str,
    hazard_ratio: float | None = Body(default=None),
    life_scale: float | None = Body(default=None),
    name: str | None = Body(default=None),
    reason: str | None = Body(default=None),
    save: bool = Body(default=False),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Adjust for conditions: the model with a known hazard ratio (``hazard_ratio`` times the hazard at
    every age, the same shape), or with every life ``life_scale`` times as long (an assumed acceleration
    factor: 8, and its bounds are 8 times this one's). Without ``save``: what it does, B10 and mean life
    before and after, nothing saved. With ``save``: a new model (``name``, default "<name> (×1.5 hazard)" or
    "<name> (life ×8)") that records this one, the factor and its ``reason``; this one is unchanged. Counts
    against the model cap."""
    from backend.services import model_adjust

    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    try:
        if not save:
            return JSONResponse(content=model_adjust.preview(session, model, ctx.read_owners, hazard_ratio, life_scale))
        denied = _creation_denied(session, ctx, "models")
        if denied is not None:
            return denied
        doc = model_adjust.adjust(session, model, ctx.read_owners, ctx.write_owner, hazard_ratio, life_scale, name,
                                  reason)
        access_service.stamp_editor(session, "models", doc.id, ctx)
    except (model_adjust.AdjustError, FitError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    return JSONResponse(content=_model_detail(doc, ctx))


@router.post("/models/per-demand")
def create_per_demand(
    name: str = Body(...),
    demands: int | None = Body(default=None),
    failures: int | None = Body(default=None),
    confidence: float = Body(default=0.90),
    batches: list[dict] | None = Body(default=None),
    dataset_id: str | None = Body(default=None),
    demands_column: str | None = Body(default=None),
    failures_column: str | None = Body(default=None),
    batch_column: str | None = Body(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Create a per-demand (Binomial) model: a one-shot / protective-device
    reliability, from one demands/failures count, several ``batches``
    (``[{label, demands, failures}]``), or a dataset with one row per batch
    (``dataset_id`` + ``demands_column`` + ``failures_column``, optionally
    ``batch_column``). Bounds are exact (Clopper-Pearson) at ``confidence``;
    with zero failures the lower bound is the success-run demonstration
    (#233). Counts against the model cap."""
    denied = _creation_denied(session, ctx, "models")
    if denied is not None:
        return denied
    if not (name or "").strip():
        return JSONResponse(status_code=422, content={"detail": "A name is required."})
    try:
        if dataset_id:
            dataset, _ = access_service.fetch_readable(session, "datasets", Dataset, dataset_id, ctx)
            if dataset is None:
                return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
            if not (demands_column and failures_column):
                raise FitError("Say which columns hold the demands and the failures.")
            batches = per_demand_batches_from_df(
                datasets_service.load_dataframe(dataset), demands_column, failures_column, batch_column)
        elif batches is None and (demands is None or failures is None):
            raise FitError("Give the demands and failures, or a list of batches.")
        model = models_service.create_per_demand(session, ctx.write_owner, name.strip(), demands, failures,
                                                 confidence, batches=batches,
                                                 source_dataset_id=dataset_id or None)
        access_service.stamp_editor(session, "models", model.id, ctx)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    return JSONResponse(content=_model_detail(model, ctx))
