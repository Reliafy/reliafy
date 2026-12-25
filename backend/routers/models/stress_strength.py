"""Stress-strength interference between a saved model and another: the result, over age, and
Download as Python.
"""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse
from backend.db import get_session
from backend.fitting import FitError
from backend.services import models as models_service
from backend.services import access as access_service
from backend.services.access import AccessCtx, get_access
from backend.schema import Model
from backend.routers.models._base import router


def _stress_strength_saved(session, ctx: AccessCtx, mid: str, label: str):
    """A saved model the caller can read, as one side of the Calculator's Stress-strength
    (ModelNotFound(label) when it isn't there or isn't theirs)."""
    from backend.services import stress_strength as ss

    model, _ = access_service.fetch_readable(session, "models", Model, mid, ctx)
    if model is None or model.id in ctx.hidden:
        raise models_service.ModelNotFound(label)
    try:
        entry = models_service.get_live_model(session, model.id, [*ctx.read_owners, model.owner_id])
    except FitError:
        entry = None
    return ss.saved_side(model, entry)


def _stress_strength_sides(session, ctx: AccessCtx, model_id: str, body: dict):
    """The (strength, stress) sides for the Calculator's Stress-strength: the open model in ``role``
    ("strength", the default, or "stress") and the other side as ``other_model_id`` (a saved
    model) or ``other`` ({distribution_id, params}: typed in, in the open model's unit). Answers a
    JSONResponse instead when something is missing or not allowed."""
    from backend.services import stress_strength as ss

    body = body or {}
    role = body.get("role") or "strength"
    if role not in ss.ROLES:
        return JSONResponse(status_code=422, content={"detail": "role must be strength or stress."})

    def side_of(mid: str, label: str):
        return _stress_strength_saved(session, ctx, mid, label)

    try:
        mine = side_of(model_id, "open")
        other_id, typed = body.get("other_model_id"), body.get("other")
        if other_id:
            other = side_of(str(other_id), "other")
        elif isinstance(typed, dict) and typed.get("distribution_id"):
            other = ss.typed_side(str(typed["distribution_id"]), typed.get("params") or [], mine.unit)
        else:
            return JSONResponse(status_code=422, content={
                "detail": f"Pick the {'stress' if role == 'strength' else 'strength'} model, or type its "
                          "parameters."})
    except models_service.ModelNotFound as exc:
        which = "This model" if str(exc).strip("'") == "open" else "The other model"
        return JSONResponse(status_code=404, content={"detail": f"{which} wasn't found."})
    except ss.StressStrengthError as exc:
        return JSONResponse(status_code=422, content={"detail": str(exc)})
    return (mine, other) if role == "strength" else (other, mine)


def _stress_strength_over_age(session, ctx: AccessCtx, model_id: str, body: dict):
    """``(rows, stress)`` for a strength that changes with age: ``strength_by_age`` lists
    ``{age, this_model: true}`` (the open model, when it is the strength), ``{age, model_id}`` (a
    saved model) or ``{age, distribution_id, params}`` (typed in, in the open model's unit). The
    stress is the open model (``role`` "stress") or ``other_model_id`` / ``other``. Answers a
    JSONResponse instead when something is missing or not allowed."""
    from backend.services import stress_strength as ss

    role = body.get("role") or "strength"
    if role not in ss.ROLES:
        return JSONResponse(status_code=422, content={"detail": "role must be strength or stress."})
    listed = body.get("strength_by_age")
    if not isinstance(listed, list):
        return JSONResponse(status_code=422, content={"detail": "strength_by_age must be a list of ages."})

    def side_of(mid: str, label: str):
        return _stress_strength_saved(session, ctx, mid, label)

    try:
        mine = side_of(model_id, "open")
        if role == "stress":
            stress = mine
        else:
            other_id, typed = body.get("other_model_id"), body.get("other")
            if other_id:
                stress = side_of(str(other_id), "other")
            elif isinstance(typed, dict) and typed.get("distribution_id"):
                stress = ss.typed_side(str(typed["distribution_id"]), typed.get("params") or [], mine.unit)
            else:
                return JSONResponse(status_code=422, content={
                    "detail": "Pick the stress model, or type its parameters."})
        rows = []
        for row in listed[:ss.MAX_AGES + 1]:
            if not isinstance(row, dict):
                raise ss.StressStrengthError("Each age needs its age and its strength model.")
            try:
                age = float(row.get("age"))
            except (TypeError, ValueError):
                raise ss.StressStrengthError("Each age must be a number, 0 or more.") from None
            if row.get("this_model"):
                if role == "stress":
                    raise ss.StressStrengthError(
                        "This model is the stress, so it can't also be a strength: type each age's strength.")
                side = mine
            elif row.get("model_id"):
                side = side_of(str(row["model_id"]), "other")
            elif row.get("distribution_id"):
                side = ss.typed_side(str(row["distribution_id"]), row.get("params") or [], mine.unit)
            else:
                raise ss.StressStrengthError(f"Give the strength's model at age {age:g}.")
            rows.append(ss.AgedSide(age=age, side=side))
    except models_service.ModelNotFound as exc:
        which = "This model" if str(exc).strip("'") == "open" else "The other model"
        return JSONResponse(status_code=404, content={"detail": f"{which} wasn't found."})
    except ss.StressStrengthError as exc:
        return JSONResponse(status_code=422, content={"detail": str(exc)})
    return rows, stress


def _over_age_args(body: dict) -> dict:
    return {"n_loads": body.get("n_loads", 1), "target_failure": body.get("target_failure", 0.01),
            "age_unit": str(body.get("age_unit") or "")}


@router.post("/models/{model_id}/stress-strength")
def stress_strength_model(
    model_id: str,
    body: dict = Body(default={}),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """The Calculator's Stress-strength: the chance a part's strength beats the stress it sees
    (over ``n_loads`` loads, default 1), with its 90% one-sided lower bound where both models have
    a fitted covariance. The two models must share a unit. With ``strength_by_age`` (the strength
    at two ages or more, ``_stress_strength_over_age``), the chance at each age and the age at
    which the chance of failing reaches ``target_failure`` (default 0.01). Exact or numerical, so
    Free; saves nothing."""
    from backend.services import stress_strength as ss

    body = body or {}
    if "strength_by_age" in body:
        aged = _stress_strength_over_age(session, ctx, model_id, body)
        if isinstance(aged, JSONResponse):
            return aged
        try:
            return JSONResponse(content=ss.answer_over_age(*aged, **_over_age_args(body)))
        except ss.StressStrengthError as exc:
            return JSONResponse(status_code=422, content={"detail": str(exc)})
    sides = _stress_strength_sides(session, ctx, model_id, body)
    if isinstance(sides, JSONResponse):
        return sides
    try:
        return JSONResponse(content=ss.answer(*sides, body.get("n_loads", 1)))
    except ss.StressStrengthError as exc:
        return JSONResponse(status_code=422, content={"detail": str(exc)})


@router.post("/models/{model_id}/stress-strength/export.py")
def stress_strength_python(
    model_id: str,
    body: dict = Body(default={}),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
):
    """Download as Python for the Calculator's Stress-strength: a RePyability script that
    rebuilds both models and prints the numbers the section shows. Free."""
    from backend.routers.rbds import python_download
    from backend.services import stress_strength as ss

    body = body or {}
    try:
        if "strength_by_age" in body:
            aged = _stress_strength_over_age(session, ctx, model_id, body)
            if isinstance(aged, JSONResponse):
                return aged
            filename, source = ss.export_python_over_age(*aged, **_over_age_args(body))
        else:
            sides = _stress_strength_sides(session, ctx, model_id, body)
            if isinstance(sides, JSONResponse):
                return sides
            filename, source = ss.export_python(*sides, body.get("n_loads", 1))
    except ss.StressStrengthError as exc:
        return JSONResponse(status_code=422, content={"detail": str(exc)})
    return python_download(filename, source)
