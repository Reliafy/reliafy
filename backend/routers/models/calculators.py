"""The calculators on a saved model: evaluate, confidence, life, at a rate, joint reliability,
goodness of fit, likelihood contour and compare.
"""

from __future__ import annotations

from fastapi import Body, Depends, Query
from fastapi.responses import JSONResponse
from backend.db import get_session
from backend.fitting import FitError
from backend.services import models as models_service
from backend.services import access as access_service
from backend.services.access import AccessCtx, get_access
from backend.schema import Model
from backend.errors import client_message
from backend.routers.models._base import router


@router.post("/models/{model_id}/evaluate")
def evaluate_model(
    model_id: str,
    values: dict = Body(default={}),
    x_min: float | None = None,
    x_max: float | None = None,
    at: list[float] | None = Query(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """A saved model's functions at covariate ``values`` over its grid (or
    ``x_min``..``x_max``), or with ``at`` (repeatable) at exactly those times:
    the calculator's answer, never read off the plotted grid."""
    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    try:
        return JSONResponse(
            content=models_service.evaluate(
                session, model_id, values, [*ctx.read_owners, model.owner_id],
                x_min=x_min, x_max=x_max, at=at,
            )
        )
    except models_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})


@router.post("/models/{model_id}/confidence")
def confidence_model(
    model_id: str,
    params: dict = Body(default={}),
    x_min: float | None = None,
    x_max: float | None = None,
    at: list[float] | None = Query(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Confidence bounds of a saved model's reliability function, at a
    configurable significance level and bound (two-sided / lower / upper),
    over its grid or with ``at`` at exactly those times."""
    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    try:
        return JSONResponse(
            content=models_service.confidence(
                session, model_id, params, [*ctx.read_owners, model.owner_id],
                x_min=x_min, x_max=x_max, at=at,
            )
        )
    except models_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    except (FitError, ValueError, TypeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})


@router.post("/models/{model_id}/life")
def life_model(
    model_id: str,
    body: dict = Body(default={}),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """A saved model's B-lives and MTTF with one-sided lower bounds at
    ``confidence`` — or, with ``reliability`` [R, ...], the time at each
    reliability with its ``bound`` (#288)."""
    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    try:
        return JSONResponse(
            content=models_service.life(session, model_id, body, [*ctx.read_owners, model.owner_id])
        )
    except models_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    except (FitError, ValueError, TypeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc, "Invalid life request.")})


@router.post("/models/{model_id}/at-rate")
def model_at_rate(
    model_id: str,
    body: dict = Body(default={}),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """A saved model on two clocks for a unit used at ``rate`` (its second clock per unit
    of the first: starts per hour, landings per flight hour; the fleet's typical rate when
    left out): its B-lives with 90% one-sided
    lower bounds, the curve with its band, and, with ``times`` or ``reliability``, the
    calculator's answers there. Free."""
    from backend import two_clocks

    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None or model.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    if model.kind != two_clocks.KIND:
        return JSONResponse(status_code=422, content={"detail": "Only a model on two clocks takes a usage "
                                                                "rate."})
    try:
        live = models_service.two_clock_live(session, model, [*ctx.read_owners, model.owner_id])
        body = {**(body or {}), "default_rate": (model.results or {}).get("default_rate")}
        return JSONResponse(content=two_clocks.answer(live, body, (model.results or {}).get("unit") or ""))
    except models_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    except (FitError, ValueError, TypeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc, "Invalid usage rate.")})


@router.post("/models/{model_id}/joint-reliability")
def model_joint_reliability(
    model_id: str,
    body: dict = Body(default={}),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """A saved correlated-lives model's joint reliability at ``{"at": [t1, t2, ...]}``, one
    time per life in the lives' order: the chance every life survives its own time with its
    90% one-sided lower bound, each life's own reliability and their product. Free."""
    from backend import correlated_lives

    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None or model.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    if model.kind != correlated_lives.KIND:
        return JSONResponse(status_code=422, content={"detail": "Only a correlated-lives model has a joint "
                                                                "reliability."})
    try:
        live = models_service.live_model(session, model, [*ctx.read_owners, model.owner_id])
        return JSONResponse(content=correlated_lives.joint_for(live, body))
    except models_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    except (FitError, ValueError, TypeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc, "Invalid times.")})


@router.post("/models/{model_id}/gof-test")
def gof_test_model(
    model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    """The Anderson-Darling goodness-of-fit test (backend.gof_test) of a saved non-repairable model on its
    own data, with its bootstrap p-value: asked for on its own, never inside a fit (it refits the model, capped
    by time, and says how many refits it used). Saves nothing."""
    from backend import gof_test

    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    if model.kind != "distribution" or (model.results or {}).get("no_finite_maximum"):
        return JSONResponse(status_code=422, content={
            "detail": "The goodness-of-fit test is for a single distribution fitted with a finite maximum."})
    try:
        entry = models_service.live_entry_with_data(session, model_id, [*ctx.read_owners, model.owner_id]) or {}
    except (models_service.ModelNotFound, FitError):
        entry = {}
    out = gof_test.test(entry.get("model"))
    if out is None:
        return JSONResponse(status_code=422, content={
            "detail": "This model can't be tested: it needs its data, and a single fitted distribution."})
    return JSONResponse(content=out)


@router.post("/models/{model_id}/likelihood-contour")
def likelihood_contour_model(
    model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    """The Diagnostics tab's likelihood contour of a saved two-parameter distribution
    (backend.likelihood_contour): the log-likelihood over a grid of its two parameters with the 90% joint
    region's boundary. Worked out on asking; saves nothing. ``{"available": False, "reason"}`` when the model
    has none (one parameter or more than two, no data, an open region)."""
    from backend import likelihood_contour

    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None or model.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    if model.kind != "distribution" or (model.results or {}).get("no_finite_maximum"):
        return JSONResponse(content=likelihood_contour._refusal(likelihood_contour.NOT_TWO))
    try:
        entry = models_service.live_entry_with_data(session, model_id, [*ctx.read_owners, model.owner_id]) or {}
    except (models_service.ModelNotFound, FitError):
        entry = {}
    return JSONResponse(content=likelihood_contour.contour(entry.get("model")))


@router.post("/models/{model_id}/compare")
def compare_model(
    model_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    """Best fit's ranking of every plain distribution on a saved non-repairable model's
    own data (#293), best first: a fitted distribution or a Royston-Parmar spline.
    Saves nothing."""
    model, _ = access_service.fetch_readable(session, "models", Model, model_id, ctx)
    if model is None:
        return JSONResponse(status_code=404, content={"detail": "Model not found."})
    # A Royston-Parmar spline (kind "flexible") is compared on its own data
    # too: its AIC sits beside the plain distributions' (the Diagnostics tab).
    if model.kind not in ("distribution", "flexible"):
        return JSONResponse(status_code=422, content={
            "detail": "Only a fitted life distribution can be compared with the others."})
    try:
        return JSONResponse(content=models_service.compare(session, model))
    except models_service.ModelNotFound:
        return JSONResponse(status_code=422, content={
            "detail": "This model's dataset is gone, so there's nothing to compare on."})
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
