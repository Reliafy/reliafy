"""Accelerated Life Testing (ALT) models API."""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Body, Depends, File, Form, UploadFile
from fastapi.responses import JSONResponse

from backend import alt as alt_fit
from backend.db import get_session
from backend.http_limits import read_upload
from backend.fitting import FitError
from backend.units import canonical_unit
from backend.services import datasets as datasets_service
from backend.services import alt as alt_service
from backend.services import billing as billing_service
from backend.services import samples as samples_service
from backend.services import access as access_service
from backend.services import shares as shares_service
from backend.services.access import AccessCtx, get_access
from backend.schema import AltModelDoc
from backend.errors import client_message

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


def _spec_from_form(x, s1, s2, distribution, life_model, unit, *, c=None, n=None,
                    xl=None, xr=None, tl=None, tr=None, s1_label=None, s2_label=None,
                    s1_unit=None, s2_unit=None) -> dict:
    # The failure time ``x``, or inspection data's interval ``xl``/``xr``
    # (#237); build_inputs checks it's one or the other.
    mapping = {"x": x} if x else {}
    for key, val in (("xl", xl), ("xr", xr), ("c", c), ("n", n), ("tl", tl), ("tr", tr)):
        if val:
            mapping[key] = val
    stress_cols = [s1] + ([s2] if s2 else [])
    stress_labels = [s1_label or s1] + ([s2_label or s2] if s2 else [])
    # Optional stress units (#265): "K", "kV", … — kept only when one is given.
    stress_units = [(s1_unit or "").strip()] + ([(s2_unit or "").strip()] if s2 else [])
    return {
        "mapping": mapping,
        "stress_cols": stress_cols,
        "stress_labels": stress_labels,
        **({"stress_units": stress_units} if any(stress_units) else {}),
        "distribution_id": (distribution or "weibull"),
        "life_model_id": (life_model or "arrhenius"),
        "unit": canonical_unit(unit),
    }


def _criterion(value):
    """Best fit's ranking score from a form field (AIC when blank)."""
    from backend.fitting import clean_criterion

    return clean_criterion("best", value)


def _json_list(text):
    """A form field holding a JSON list, or None (absent, blank or not a list)."""
    import json

    if not text:
        return None
    try:
        v = json.loads(text)
    except ValueError:
        return None
    return v if isinstance(v, list) else None


def _model_summary(doc, ctx: AccessCtx) -> dict:
    r = doc.results or {}
    return {
        "id": doc.id,
        "name": doc.name,
        "kind": "alt",
        "distribution": r.get("distribution"),
        "life_model": r.get("life_model"),
        "n": r.get("n"),
        "n_stresses": len(r.get("stresses") or []),
        **({"no_finite_maximum": True} if r.get("no_finite_maximum") else {}),  # #230
        "unit": r.get("unit", ""),
        "dataset_id": doc.dataset_id,
        "is_sample": samples_service.is_sample(doc.owner_id),
        **({"from_library": doc.from_library} if doc.from_library else {}),
        "read_only": not access_service.can_write(ctx, doc.owner_id),
        "updated_by": (doc.updated_by or {}).get("name"),
        "created_at": doc.created_at.isoformat(),
        "updated_at": doc.updated_at.isoformat(),
    }


def _resolve_dataset(session, ctx: AccessCtx, dataset_id, file):
    if dataset_id:
        dataset = datasets_service.get_dataset(session, dataset_id, owner_id=ctx.write_owner)
        if dataset is None:
            raise FitError("Dataset not found.")
        return dataset
    if file is not None:
        return datasets_service.create_dataset(
            session, file.filename or "dataset.csv", read_upload(file), ctx.write_owner
        )
    raise FitError("Provide a CSV file or a dataset_id.")


@router.get("/alt/options")
def alt_options(ctx: AccessCtx = Depends(get_access)) -> dict:
    """Life-stress relationships (with stress count) and the distributions ALT
    supports — drives the New-model picker."""
    return {
        "life_models": [
            {"id": k, "name": v["name"], "n_stress": v["n_stress"], "desc": v["desc"]}
            for k, v in alt_fit.LIFE_MODELS.items()
        ],
        "distributions": [
            {"id": k, "name": alt_fit.DISTRIBUTIONS[k]["name"]}
            for k in alt_fit.ALT_DISTRIBUTIONS
        ],
        # Either choice may be this: fit every candidate and keep the best.
        "best_id": alt_fit.BEST_ID,
    }


@router.post("/alt/fit")
def fit_preview(
    file: UploadFile | None = File(default=None),
    dataset_id: str | None = Form(default=None),
    x: str | None = Form(default=None),
    s1: str = Form(...),
    s2: str | None = Form(default=None),
    s1_label: str | None = Form(default=None),
    s2_label: str | None = Form(default=None),
    c: str | None = Form(default=None),
    n: str | None = Form(default=None),
    xl: str | None = Form(default=None),
    xr: str | None = Form(default=None),
    tl: str | None = Form(default=None),
    tr: str | None = Form(default=None),
    distribution: str = Form(default="weibull"),
    life_model: str = Form(default="arrhenius"),
    unit: str | None = Form(default=None),
    s1_unit: str | None = Form(default=None),
    s2_unit: str | None = Form(default=None),
    criterion: str | None = Form(default=None),
    use_stress: str | None = Form(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Fit an ALT model for preview. Nothing is stored: an uploaded CSV is
    parsed in memory (``dataset_id`` is null) and stored on save.

    ``distribution`` and/or ``life_model`` "best" runs Best fit: every
    candidate ranked by ``criterion`` (AIC unless given), the winner's
    results with the ranking as ``selection``. ``use_stress`` (a JSON list,
    the stresses' units as typed) adds each candidate's B10 life there."""
    try:
        contents = read_upload(file) if (file is not None and not dataset_id) else None
        df, preview_dataset_id = datasets_service.preview_frame(session, ctx.write_owner, dataset_id, contents)
        spec = _spec_from_form(x, s1, s2, distribution, life_model, unit,
                               c=c, n=n, xl=xl, xr=xr, tl=tl, tr=tr,
                               s1_label=s1_label, s2_label=s2_label,
                               s1_unit=s1_unit, s2_unit=s2_unit)
        if alt_fit.is_best(spec):
            use = alt_service.clean_use_stress(_json_list(use_stress), len(spec["stress_cols"]))
            payload, _, spec = alt_fit.fit_best(df, spec, criterion=_criterion(criterion), use_stress=use)
        else:
            if criterion:
                raise FitError("criterion chooses how Best fit ranks the candidates: choose Best fit, or drop it.")
            spec = alt_fit.with_kelvin(spec, df)
            payload, _ = alt_fit.fit(
                df, spec["mapping"], spec["stress_cols"],
                distribution_id=spec["distribution_id"], life_model_id=spec["life_model_id"],
                unit=spec["unit"], stress_labels=spec["stress_labels"],
                stress_units=spec.get("stress_units"), kelvin_from=spec.get("kelvin_from"),
            )
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except HTTPException:
        raise
    except Exception:  # pragma: no cover - defensive
        logger.exception("ALT fit failed")
        return JSONResponse(status_code=500, content={"detail": "Fit failed. The error has been logged."})
    return JSONResponse(content={"dataset_id": preview_dataset_id, "spec": spec, "results": payload})


@router.post("/alt/models")
def save_model(
    name: str = Form(...),
    file: UploadFile | None = File(default=None),
    dataset_id: str | None = Form(default=None),
    x: str | None = Form(default=None),
    s1: str = Form(...),
    s2: str | None = Form(default=None),
    s1_label: str | None = Form(default=None),
    s2_label: str | None = Form(default=None),
    c: str | None = Form(default=None),
    n: str | None = Form(default=None),
    xl: str | None = Form(default=None),
    xr: str | None = Form(default=None),
    tl: str | None = Form(default=None),
    tr: str | None = Form(default=None),
    distribution: str = Form(default="weibull"),
    life_model: str = Form(default="arrhenius"),
    unit: str | None = Form(default=None),
    s1_unit: str | None = Form(default=None),
    s2_unit: str | None = Form(default=None),
    use_stress: str | None = Form(default=None),
    criterion: str | None = Form(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    denied = access_service.workspace_write_denial(ctx)
    if denied is not None:
        status, payload = denied
        return JSONResponse(status_code=status, content=payload)
    if (ctx.is_personal and not billing_service.is_admin_user(ctx.user)
            and billing_service.would_exceed_cap(session, ctx.uid, "models")):
        return JSONResponse(status_code=402, content={
            "detail": billing_service.cap_message(session, ctx.uid, "models"), "code": "cap", "upgrade": True})
    denied = datasets_service.upload_denial(session, ctx, dataset_id, file)
    if denied is not None:
        status, payload = denied
        return JSONResponse(status_code=status, content=payload)
    try:
        dataset = _resolve_dataset(session, ctx, dataset_id, file)
        spec = _spec_from_form(x, s1, s2, distribution, life_model, unit,
                               c=c, n=n, xl=xl, xr=xr, tl=tl, tr=tr,
                               s1_label=s1_label, s2_label=s2_label,
                               s1_unit=s1_unit, s2_unit=s2_unit)
        # The use stress typed on the Model step (the user's units), so the saved page opens at it.
        use = alt_service.clean_use_stress(_json_list(use_stress), len(spec["stress_cols"]))
        if use is not None:
            spec["use_stress"] = use
        if criterion and not alt_fit.is_best(spec):
            raise FitError("criterion chooses how Best fit ranks the candidates: choose Best fit, or drop it.")
        doc = alt_service.save_model(session, name, dataset, spec, ctx.write_owner,
                                     criterion=_criterion(criterion))
        access_service.stamp_editor(session, "alt_models", doc.id, ctx)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except HTTPException:
        raise
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to save ALT model")
        return JSONResponse(status_code=500, content={"detail": "Failed to save. The error has been logged."})
    return JSONResponse(content={**_model_summary(doc, ctx), "spec": doc.spec, "results": doc.results})


@router.get("/alt/models")
def list_models(session=Depends(get_session), ctx: AccessCtx = Depends(get_access)) -> dict:
    shared_by = shares_service.shared_by_map(session, ctx.uid, "alt_models") if ctx.is_personal else {}
    models = alt_service.list_models(session, ctx.list_owners, ctx.hidden, shared=set(shared_by))
    return {"models": [
        {**_model_summary(m, ctx), **({"shared_by": shared_by[m.id]} if m.id in shared_by else {})}
        for m in models
    ]}


@router.get("/alt/models/{model_id}")
def get_model(model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    doc, _ = access_service.fetch_readable(session, "alt_models", AltModelDoc, model_id, ctx)
    if doc is None or doc.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    # A fit saved before #262 gets its positive coefficients' intervals on the log scale.
    results = alt_fit.positive_coefficient_intervals(doc.results)
    return JSONResponse(content={**_model_summary(doc, ctx), "spec": doc.spec, "results": results})


@router.get("/alt/models/{model_id}/export.py")
def export_python(model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)):
    """Download as Python: a script that refits the model with SurPyval from
    the data it was fitted to (embedded) and prints the page's numbers. Free
    for anyone who can view the model."""
    from backend.routers.rbds import python_download
    from backend.services import alt_export

    doc, _ = access_service.fetch_readable(session, "alt_models", AltModelDoc, model_id, ctx)
    if doc is None or doc.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    try:
        filename, source = alt_export.export_python(session, doc, [*ctx.read_owners, doc.owner_id])
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to export ALT model %s as Python", model_id)
        return JSONResponse(status_code=500, content={"detail": "Export failed. The error has been logged."})
    return python_download(filename, source)


@router.patch("/alt/models/{model_id}")
def rename_model(
    model_id: str, body: dict = Body(...),
    session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Rename (``name``) and/or keep the use stress entered on the page (``use_stress``: a number per
    stress in the user's units, or null to forget it), so the page reopens at it."""
    existing = alt_service.get_model(session, model_id, ctx.read_owners)
    if existing is not None:
        denial = access_service.write_denial(ctx, existing.owner_id)
        if denial:
            status, payload = denial
            return JSONResponse(status_code=status, content=payload)
    name = body.get("name")
    if name is None and "use_stress" not in body:
        return JSONResponse(status_code=422, content={"detail": "Give a name or a use stress."})
    try:
        doc = None
        if name is not None:
            doc = alt_service.rename_model(session, model_id, str(name), ctx.write_owner)
        if "use_stress" in body:
            doc = alt_service.set_use_stress(session, model_id, body.get("use_stress"), ctx.write_owner)
        access_service.stamp_editor(session, "alt_models", doc.id, ctx)
    except alt_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    return JSONResponse(content={**_model_summary(doc, ctx), "spec": doc.spec})


@router.delete("/alt/models/{model_id}")
def delete_model(model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    doc, _ = access_service.fetch_readable(session, "alt_models", AltModelDoc, model_id, ctx)
    if doc is None or doc.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    if access_service.can_write(ctx, doc.owner_id):
        try:
            alt_service.delete_model(session, model_id, ctx.write_owner)
        except alt_service.ModelNotFound:
            return JSONResponse(status_code=404, content={"detail": "Model not found."})
    elif samples_service.is_sample(doc.owner_id) or access_service.is_shared_with(session, ctx.uid, model_id):
        samples_service.hide_sample(session, ctx.uid, model_id)
    else:
        status, payload = access_service.write_denial(ctx, doc.owner_id)
        return JSONResponse(status_code=status, content=payload)
    return JSONResponse(content={"ok": True})


@router.post("/alt/models/{model_id}/evaluate")
def evaluate(
    model_id: str,
    use_stress: list[float] = Body(..., embed=True),
    ref_stress: list[float] | None = Body(default=None, embed=True),
    mission_time: float | None = Body(default=None, embed=True),
    confidence: float = Body(default=alt_fit.DEFAULT_CONFIDENCE, embed=True),
    session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Reliability at a use-level stress (with optional acceleration factor vs a
    reference/test stress, and the reliability over a mission) for the saved
    ALT model, with its Wald confidence bounds (#231)."""
    doc, _ = access_service.fetch_readable(session, "alt_models", AltModelDoc, model_id, ctx)
    if doc is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    try:
        result = alt_service.evaluate(
            session, model_id, list(use_stress), [*ctx.read_owners, doc.owner_id],
            ref_stress=list(ref_stress) if ref_stress else None,
            mission_time=mission_time, confidence=confidence,
        )
        return JSONResponse(content=result)
    except alt_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    except (FitError, ValueError, TypeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})


@router.post("/alt/models/{model_id}/bounds")
def bounds(
    model_id: str,
    use_stress: list[float] = Body(..., embed=True),
    method: str = Body(default="wald", embed=True),
    confidence: float = Body(default=alt_fit.DEFAULT_CONFIDENCE, embed=True),
    mission_time: float | None = Body(default=None, embed=True),
    t_max: float | None = Body(default=None, embed=True),
    session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Confidence bounds at a use stress (#231): a band on the reliability,
    lower bounds on B10, B1 and the mission reliability, and intervals on the
    coefficients, by ``method`` — ``wald`` and ``lr`` (likelihood ratio,
    a second or two) answer at once and are free; ``bootstrap`` (200 refits)
    is a paid feature that runs as a job (202 with ``job`` to poll at
    ``/api/rbd-jobs/{id}``) when the compute queue is configured."""
    doc, _ = access_service.fetch_readable(session, "alt_models", AltModelDoc, model_id, ctx)
    if doc is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    try:
        code, payload = alt_service.bounds(
            session, model_id, [*ctx.read_owners, doc.owner_id], uid=ctx.uid, use_stress=list(use_stress),
            method=method, confidence=confidence, mission_time=mission_time, t_max=t_max,
            entitled=billing_service.premium_compute_allowed(session, ctx.user),
        )
        return JSONResponse(status_code=code, content=payload)
    except alt_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    except (FitError, ValueError, TypeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})


@router.post("/alt/models/{model_id}/diagnostics")
def diagnostics(
    model_id: str,
    use_stress: list[float] | None = Body(default=None, embed=True),
    session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """The model page's Diagnostics checks for a saved ALT model: whether the
    shape is the same at every tested level, whether the levels follow the
    life model, how the other life models compare (AIC) and how far
    ``use_stress`` (optional) lies from the tested stresses. About half a
    second (the model is refitted several times); nothing resamples."""
    doc, _ = access_service.fetch_readable(session, "alt_models", AltModelDoc, model_id, ctx)
    if doc is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    try:
        out = alt_service.diagnose(session, model_id, [*ctx.read_owners, doc.owner_id],
                                   use_stress=list(use_stress) if use_stress else None)
        return JSONResponse(content=out)
    except alt_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    except (FitError, ValueError, TypeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
