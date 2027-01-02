"""Strategy / decision-support API: optimal replacement and decision support."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from backend.optional import noted
from backend.auth import get_current_user
from backend.db import get_session
from backend.services import samples as samples_service
from backend.services import strategy as strategy_service
from backend.services import access as access_service
from backend.services import shares as shares_service
from backend.services.access import AccessCtx, get_access
from backend.schema import StrategyAnalysis
from backend.services import strategy_store
from backend.services.strategy import StrategyError
from backend.services import billing as billing_service
from backend.services import strategy_calendar
from backend.services import strategy_calendar_api
from backend.services import running_clock
from backend.services.rbd_analysis import AnalysisError
from backend.errors import client_message

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/strategy")


def _covariance(session, ctx: AccessCtx, model_id, distribution_id, params) -> dict:
    """``{"covariance": …}`` from a saved model's live fit when ``params`` are its own (the 90% interval
    on the optimum, strategy_uncertainty.py); empty otherwise."""
    from backend.services import strategy_uncertainty

    if not model_id or not distribution_id:
        return {}
    cov = strategy_uncertainty.saved_covariance(session, model_id, ctx.read_owners, distribution_id, params or [])
    return {"covariance": cov} if cov is not None else {}


@router.post("/optimal-replacement")
def optimal_replacement_endpoint(
    distribution_id: str = Body(...),
    params: list = Body(default=[]),
    planned_cost: float | None = Body(default=None),
    unplanned_cost: float | None = Body(default=None),
    unit: str | None = Body(default=None),
    extras: dict | None = Body(default=None),
    use_per_year: float | None = Body(default=None),
    units: float | None = Body(default=None),
    current_interval: float | None = Body(default=None),
    position_id: str | None = Body(default=None, max_length=200),
    model_id: str | None = Body(default=None, max_length=200),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Compute the cost-optimal preventive-replacement interval (and the
    saving a year with ``use_per_year``). ``current_interval``: the replacement age in use now, in the
    model's unit; ``current`` then gives its cost rate and how far that is above the lowest. With ``model_id`` (the saved model the parameters are from),
    the best age gets its 90% two-sided interval from that fit's covariance. With
    ``position_id`` and a model in running hours, ``calendar`` gives the interval in days at
    the position's duty (else running all the time)."""
    try:
        return JSONResponse(
            content=strategy_store.compute("optimal_replacement", {
                "distribution_id": distribution_id, "params": params, "planned_cost": planned_cost,
                "unplanned_cost": unplanned_cost, "unit": unit, "extras": extras, "use_per_year": use_per_year,
                "units": units, "current_interval": current_interval,
                **_covariance(session, ctx, model_id, distribution_id, params),
                **running_clock.position_clock(ctx, position_id, unit)})
        )
    except StrategyError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Optimal replacement failed")
        return JSONResponse(
            status_code=500, content={"detail": "Calculation failed. The error has been logged."}
        )


@router.post("/overhaul-replace")
def overhaul_replace_endpoint(
    body: dict = Body(...),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Overhaul every X, replace after N overhauls: the cheapest rule for a repairable unit,
    against running to failure, overhauling only and replacing only (RePyability, exact: free).
    JSON: ``recurrent_model_id`` (a saved repairable model; its unit is used) or ``form`` +
    ``params``, with ``cost_repair``, ``cost_overhaul``, ``cost_replace``, ``overhaul_restores``
    (% of its age an overhaul takes off), optional downtimes (hours) with ``downtime_cost``,
    ``max_overhauls``, ``current_interval`` and ``use_per_year`` (what a unit runs a year, given back with
    the answer). Leave out both ``cost_overhaul`` and
    ``overhaul_restores`` for a unit that's only repaired and replaced. Read-only: nothing is saved."""
    from backend.fitting import FitError
    from backend.schema import RecurrentModelDoc
    from backend.services import overhaul_replace
    from backend.services import recurrent as recurrent_service

    inputs = dict(body or {})
    live, data_end, one = None, None, None
    try:
        mid = inputs.get("recurrent_model_id")
        if mid:
            doc, _ = access_service.fetch_readable(session, "recurrent_models", RecurrentModelDoc, str(mid), ctx)
            if doc is None or doc.id in ctx.hidden:
                return JSONResponse(status_code=404, content={"detail": "Repairable model not found."})
            live = recurrent_service.get_live_model(session, doc.id, [*ctx.read_owners, doc.owner_id])
            inputs["unit"] = (doc.results or {}).get("unit") or inputs.get("unit") or ""
            data_end = (doc.results or {}).get("end_of_observation")
            one = overhaul_replace.one_systems_failures(doc.results)
        return JSONResponse(content=overhaul_replace.from_inputs(inputs, live, data_end=data_end, one_system=one))
    except recurrent_service.ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Repairable model not found."})
    except (FitError, StrategyError, ValueError, TypeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Overhaul and replace failed")
        return JSONResponse(
            status_code=500, content={"detail": "Calculation failed. The error has been logged."}
        )


@router.post("/repair-or-replace")
def repair_or_replace_endpoint(body: dict = Body(...), ctx: AccessCtx = Depends(get_access)) -> JSONResponse:
    """Repair again or replace, for a fleet: the long-run cost rate of keeping on repairing a new
    unit until it is written off, replacing it at the best age and replacing it at the best count
    of failures, from a joint frailty model typed as parameters (RePyability, numerical: free).
    JSON: ``recurrent_scale``, ``recurrent_shape``, ``write_off_scale``, ``write_off_shape``,
    ``frailty_variance``, optional ``frailty_power`` (1), ``cost_repair``, ``cost_replace``,
    optional ``cost_failure``, ``cost_write_off``, ``max_failures`` (30) and ``unit``. Read-only."""
    from backend.fitting import FitError
    from backend.services import repair_or_replace

    try:
        return JSONResponse(content=repair_or_replace.from_inputs(dict(body or {})))
    except (FitError, ValueError, TypeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Repair or replace failed")
        return JSONResponse(
            status_code=500, content={"detail": "Calculation failed. The error has been logged."}
        )


@router.post("/calendar-replacement")
def calendar_replacement_endpoint(
    distribution_id: str = Body(...),
    params: list = Body(default=[]),
    extras: dict | None = Body(default=None),
    unit: str | None = Body(default=None),
    today: str | None = Body(default=None, max_length=10),
    opportunities: list = Body(default=[]),
    failure_cost: float | None = Body(default=None),
    anytime_cost: float | None = Body(default=None),
    max_age: float | None = Body(default=None),
    method: str = Body(default="dp", max_length=20),
    mc_samples: int | None = Body(default=None),
    seed: int | None = Body(default=None),
    horizon_months: int | None = Body(default=None),
    position_id: str | None = Body(default=None, max_length=200),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """The long-run best replacement rule over a calendar of shuts (today is
    time 0). The exact methods (``dp``, ``integration``) answer here and are
    free; ``sampling`` is Pro and runs as a job (202 with ``job`` to poll at
    ``/api/rbd-jobs/{id}``) when the compute queue is configured."""
    inputs = {
        "distribution_id": distribution_id, "params": params, "extras": extras, "unit": unit, "today": today,
        "opportunities": opportunities, "failure_cost": failure_cost, "anytime_cost": anytime_cost,
        "max_age": max_age, "method": method, "mc_samples": mc_samples, "seed": seed,
        "horizon_months": horizon_months,
    }
    user = ctx.user
    try:
        # Run from a position: its running hours meet the shut dates at its duty (running_clock).
        inputs.update(running_clock.position_clock(ctx, position_id, unit))
        code, payload = strategy_calendar_api.run(
            session, user, inputs, entitled=billing_service.premium_compute_allowed(session, user))
        return JSONResponse(status_code=code, content=payload)
    except (StrategyError, AnalysisError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Calendar replacement failed")
        return JSONResponse(
            status_code=500, content={"detail": "Calculation failed. The error has been logged."}
        )


@router.post("/calendar-next")
def calendar_next_endpoint(
    distribution_id: str = Body(...),
    params: list = Body(default=[]),
    extras: dict | None = Body(default=None),
    unit: str | None = Body(default=None),
    today: str | None = Body(default=None, max_length=10),
    opportunities: list = Body(default=[]),
    failure_cost: float | None = Body(default=None),
    anytime_cost: float | None = Body(default=None),
    max_age: float | None = Body(default=None),
    age: float | None = Body(default=None),
    now_cost: float | None = Body(default=None),
    position_id: str | None = Body(default=None, max_length=200),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """One unit in service on the calendar: replace it now, at the next shut,
    between shuts, or run it to failure, with break-even ages (exact, free). With
    ``position_id``, a model in running hours meets the dates at its duty."""
    if age is None:
        return JSONResponse(status_code=422, content={"detail": "Enter the unit's age."})
    try:
        return JSONResponse(content=strategy_calendar.calendar_next(
            distribution_id, params, age=age, now_cost=now_cost, extras=extras, unit=unit, today=today,
            opportunities=opportunities, failure_cost=failure_cost, anytime_cost=anytime_cost,
            max_age=max_age, **running_clock.position_clock(ctx, position_id, unit),
        ))
    except StrategyError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Calendar next replacement failed")
        return JSONResponse(
            status_code=500, content={"detail": "Calculation failed. The error has been logged."}
        )


@router.post("/replacement-options")
def replacement_options_endpoint(
    distribution_id: str = Body(...),
    params: list = Body(default=[]),
    extras: dict | None = Body(default=None),
    unit: str | None = Body(default=None),
    planned_cost: float | None = Body(default=None),
    unplanned_cost: float | None = Body(default=None),
    age: float | None = Body(default=None),
    due_in: float | None = Body(default=None),
    every: float | None = Body(default=None),
    delay: float | None = Body(default=None),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """One unit and its next planned replacement on a plan on fixed times: as planned, now, deferred by
    ``delay``, or skipped, each option's expected cost (exact, free); with ``delay``, what the slip adds.
    MCP: analyse next_replacement with ``every``."""
    try:
        return JSONResponse(content=strategy_service.replacement_options(
            distribution_id, params, planned_cost, unplanned_cost, age, due_in, every, delay=delay, unit=unit,
            extras=extras))
    except StrategyError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Replacement options failed")
        return JSONResponse(status_code=500, content={"detail": "Calculation failed. The error has been logged."})


def _saved_bounds(session, model_id, ctx: AccessCtx) -> dict | None:
    """A saved model's own B10, median and mean life with their lower bounds (90% one-sided),
    as its model page shows them (a Bayesian update's are posterior quantiles and credible
    bounds), or None when it can't be read (the comparison stands without them)."""
    from backend import life_bounds
    from backend.services import models as models_service

    try:
        out = models_service.life(session, str(model_id), {"confidence": 0.9}, ctx.read_owners)
    except Exception:  # noqa: BLE001 - the comparison doesn't depend on its bounds
        noted("routers.strategy._saved_bounds")
        return None
    lives = {b.get("label"): b for b in out.get("b_lives") or []}
    if "B10" not in lives or "B50" not in lives:
        return None
    b10, b50, mean = lives["B10"], lives["B50"], out.get("mttf") or {}
    return {"b10": b10.get("lower"), "median": b50.get("lower"), "mttf": mean.get("lower"),
            "values": {"b10": b10.get("value"), "median": b50.get("value"), "mttf": mean.get("value")},
            "credible": out.get("bounds_note") == life_bounds.CREDIBLE_NOTE,
            "note": out.get("bounds_note")}


def _scaled(side: dict, factor: float) -> dict:
    """A saved side's numbers converted to the comparison's unit."""
    def times(d: dict) -> dict:
        return {m: (d[m] * factor if d.get(m) is not None else None) for m in ("b10", "median", "mttf")}

    return {**side, **times(side), **({"values": times(side["values"])} if side.get("values") else {})}


@router.post("/compare-two")
def compare_two_endpoint(
    a: dict = Body(...),
    b: dict = Body(...),
    unit: str | None = Body(default=None),
    user: dict = Depends(get_current_user),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Compare two models' reliability (which item is more reliable). A side
    given as a saved model (``model_id``) also gets its B10 and median's 90%
    one-sided lower bounds from that model's own fit."""
    try:
        result = strategy_service.compare_two(a, b, unit=unit)
        bounds = {k: _saved_bounds(session, side.get("model_id"), ctx) for k, side in (("a", a), ("b", b))
                  if isinstance(side, dict) and side.get("model_id")}
        # A side converted to the comparison's unit: its saved fit's bounds are converted too.
        for k, factor in (result.get("factors") or {}).items():
            if bounds.get(k):
                bounds[k] = _scaled(bounds[k], factor)
        if any(bounds.values()):
            result = strategy_service.with_life_bounds(result, bounds)
        return JSONResponse(content=result)
    except StrategyError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Two-model comparison failed")
        return JSONResponse(
            status_code=500, content={"detail": "Comparison failed. The error has been logged."}
        )


@router.post("/failure-finding")
def failure_finding_endpoint(
    distribution_id: str = Body(...),
    params: list = Body(default=[]),
    target_availability: float = Body(...),
    unit: str | None = Body(default=None),
    extras: dict | None = Body(default=None),
    test_duration: float | None = Body(default=None),
    test_cost: float | None = Body(default=None),
    renewed_at_test: bool = Body(default=True),
    position_id: str | None = Body(default=None, max_length=200),
    model_id: str | None = Body(default=None, max_length=200),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Failure-finding interval for a hidden failure (protective device),
    from the model's curve, with its 90% one-sided bound. With ``position_id`` and a model
    in running hours, ``calendar`` gives the interval in days at the position's duty."""
    try:
        return JSONResponse(
            content=strategy_store.compute("failure_finding", {
                "distribution_id": distribution_id, "params": params, "target_availability": target_availability,
                "unit": unit, "extras": extras, "test_duration": test_duration, "test_cost": test_cost,
                "renewed_at_test": renewed_at_test,
                **_covariance(session, ctx, model_id, distribution_id, params),
                **running_clock.position_clock(ctx, position_id, unit)})
        )
    except StrategyError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failure-finding calculation failed")
        return JSONResponse(
            status_code=500, content={"detail": "Calculation failed. The error has been logged."}
        )


@router.post("/demonstration-test")
def demonstration_test_endpoint(
    method: str = Body(default="attribute"),
    reliability: float | None = Body(default=None),
    confidence: float | None = Body(default=0.90),
    mission_time: float | None = Body(default=None),
    failures: float | None = Body(default=0),
    test_multiple: float | None = Body(default=1.0),
    shape: float | None = Body(default=None),
    units: float | None = Body(default=None),
    mtbf: float | None = Body(default=None),
    design_reliability: float | None = Body(default=None),
    design_mtbf: float | None = Body(default=None),
    unit: str | None = Body(default=None),
    producer_risk: float | None = Body(default=None),
    b_life: float | None = Body(default=None),
    shape_interval: list[float] | None = Body(default=None),
    shape_model: str | None = Body(default=None, max_length=200),
    failure_terminated: bool | None = Body(default=None),
    finished: bool | None = Body(default=None),
    test_time: float | None = Body(default=None),
    user: dict = Depends(get_current_user),
) -> JSONResponse:
    """Plan a reliability demonstration test: units, test time and allowed failures, or with ``finished``
    read one that is over: what its units (or total ``test_time``) and failures show
    (with ``producer_risk`` and the good design, a plan that keeps both risks;
    with ``b_life``, for a B-life requirement; with ``shape_interval``, how far
    the plan moves across β's interval — #295)."""
    try:
        return JSONResponse(
            content=strategy_service.demonstration_test(
                reliability=reliability, confidence=confidence, mission_time=mission_time,
                failures=failures, test_multiple=test_multiple, shape=shape, units=units,
                method=method, mtbf=mtbf, design_reliability=design_reliability,
                design_mtbf=design_mtbf, unit=unit, producer_risk=producer_risk,
                b_life=b_life, shape_interval=shape_interval, shape_model=shape_model,
                failure_terminated=failure_terminated, finished=finished, test_time=test_time,
            )
        )
    except StrategyError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Demonstration test planning failed")
        return JSONResponse(
            status_code=500, content={"detail": "Calculation failed. The error has been logged."}
        )


@router.post("/{kind}/export.py")
def export_python(kind: str, body: dict = Body(default={}), session=Depends(get_session),
                  ctx: AccessCtx = Depends(get_access)):
    """Download as Python for an optimal replacement or failure-finding answer: a SurPyval and RePyability
    script that works it out from the calculator's inputs (its body) and prints the page's numbers; with
    ``model_id``, the 90% interval on the answer from that fit's covariance too. Free, like the calculators.
    ``kind``: optimal-replacement or failure-finding."""
    from backend.routers.rbds import python_download
    from backend.services import strategy_export

    fields = strategy_export.FIELDS.get(kind)
    if fields is None:
        return JSONResponse(status_code=404, content={
            "detail": f"No such Strategy download: choose one of {', '.join(strategy_export.KINDS)}."})
    if not isinstance(body, dict):
        return JSONResponse(status_code=422, content={"detail": "The body must be a JSON object."})
    unknown = sorted(set(body) - fields)
    if unknown:
        return JSONResponse(status_code=422, content={
            "detail": f"Unknown field{'s' if len(unknown) > 1 else ''}: {', '.join(unknown)}."})
    body = {k: v for k, v in body.items() if k != "covariance"}  # only ever from the saved fit itself
    body.update(_covariance(session, ctx, body.get("model_id"), body.get("distribution_id"), body.get("params")))
    try:
        filename, source = strategy_export.export_python(kind, body)
    except StrategyError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except (TypeError, ValueError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc, "Invalid inputs.")})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Strategy export (%s) failed", kind)
        return JSONResponse(status_code=500, content={"detail": "Export failed. The error has been logged."})
    return python_download(filename, source)


# ---- Saved analyses ----------------------------------------------------------

def _analysis_summary(doc, ctx: AccessCtx) -> dict:
    return {
        "id": doc.id,
        "name": doc.name,
        "kind": doc.kind,
        "headline": strategy_store.headline(doc),
        "is_sample": samples_service.is_sample(doc.owner_id),
        "read_only": not access_service.can_write(ctx, doc.owner_id),
        "updated_by": (doc.updated_by or {}).get("name"),
        "created_at": doc.created_at.isoformat(),
        "updated_at": doc.updated_at.isoformat(),
        # A strategy added for a model on a position (the Explorer's Modelling tab): the model's row on that
        # position (its link id), so the row shows a Strategy item under it once one is saved.
        **({"position_link_id": str((doc.inputs or {})["position_link_id"])}
           if (doc.inputs or {}).get("position_link_id") else {}),
    }


def _growth_model(session, ctx: AccessCtx, model_id) -> tuple | None:
    """A saved repairable model the caller can read: the fitted model, what a saved release time keeps of
    it (its id, name, unit and where its data stop), and the other growth models' fits; None when there's none."""
    from backend.schema import RecurrentModelDoc
    from backend.services import overhaul_replace
    from backend.services import recurrent as recurrent_service

    if not isinstance(model_id, str) or not model_id:
        return None
    doc, _ = access_service.fetch_readable(session, "recurrent_models", RecurrentModelDoc, model_id, ctx)
    if doc is None or doc.id in ctx.hidden:
        return None
    try:
        live = recurrent_service.get_live_model(session, doc.id, [*ctx.read_owners, doc.owner_id])
    except recurrent_service.ModelNotFound:
        return None
    results = doc.results or {}
    return live, {"model_id": doc.id, "model_name": doc.name, "unit": results.get("unit") or "",
                  "data_end": results.get("end_of_observation"),
                  "one_system": overhaul_replace.one_systems_failures(results)}, (results.get("faults") or {}).get("others")


@router.post("/analyses")
def save_analysis(
    name: str = Body(...),
    kind: str = Body(...),
    inputs: dict = Body(default={}),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Persist a strategy analysis. Results are recomputed server-side from the
    inputs — clients never supply results (saved analyses are RCM evidence)."""
    denied = access_service.workspace_write_denial(ctx)
    if denied is not None:
        status, payload = denied
        return JSONResponse(status_code=status, content=payload)
    try:
        if kind in ("optimal_replacement", "failure_finding", "calendar_replacement") and \
                (inputs or {}).get("position_id") and "clock" not in (inputs or {}):
            # Saved from a position: the duty it was run at is kept with it, so it recomputes the same.
            inputs = {**inputs, **running_clock.position_clock(ctx, inputs["position_id"], inputs.get("unit"))}
        if kind in ("optimal_replacement", "failure_finding") and "covariance" not in (inputs or {}):
            # A saved model's fit gives the optimum its 90% interval; kept with the inputs, so it recomputes the same.
            inputs = {**(inputs or {}), **_covariance(session, ctx, (inputs or {}).get("model_id"),
                                                      (inputs or {}).get("distribution_id"), (inputs or {}).get("params"))}
        live, others = None, None
        if kind == "release_time":
            found = _growth_model(session, ctx, (inputs or {}).get("model_id"))
            if found is None:
                return JSONResponse(status_code=404, content={"detail": "Repairable model not found."})
            live, about, others = found
            inputs = {**{k: v for k, v in inputs.items() if k in strategy_store.RELEASE_INPUTS},
                      **{k: v for k, v in about.items() if k != "one_system"}}
        if kind == "overhaul_replace" and (found := _growth_model(session, ctx, (inputs or {}).get("model_id"))):
            # Worked out from the parameters sent, with the range and the length of record of the fit they came from.
            live, about, _ = found
            inputs = {**inputs, "data_end": about["data_end"], "one_system": about["one_system"]}
        doc = strategy_store.save_analysis(session, name, kind, inputs, ctx.write_owner, live, others)
        access_service.stamp_editor(session, "strategy_analyses", doc.id, ctx)
    except StrategyError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    return JSONResponse(content={**_analysis_summary(doc, ctx), "inputs": doc.inputs, "results": doc.results})


@router.get("/analyses")
def list_analyses(session=Depends(get_session), ctx: AccessCtx = Depends(get_access)) -> dict:
    shared_by = shares_service.shared_by_map(session, ctx.uid, "strategy_analyses") if ctx.is_personal else {}
    return {"analyses": [
        {**_analysis_summary(d, ctx), **({"shared_by": shared_by[d.id]} if d.id in shared_by else {})}
        for d in strategy_store.list_analyses(session, ctx.list_owners, ctx.hidden, shared=set(shared_by))
    ]}


@router.get("/analyses/{analysis_id}")
def get_analysis(
    analysis_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    doc, via_share = access_service.fetch_readable(session, "strategy_analyses", StrategyAnalysis, analysis_id, ctx)
    if doc is None or doc.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Analysis not found."})
    payload = {**_analysis_summary(doc, ctx), "inputs": doc.inputs, "results": doc.results}
    # Its results are as saved: say when the model they were worked out on has changed since.
    change = strategy_store.model_change(session, doc, [*ctx.read_owners, doc.owner_id])
    if change:
        payload["model_changed"] = change
    if via_share:
        payload["shared_by"] = shares_service.shared_by_for(session, ctx.uid, doc.id)
    return JSONResponse(content=payload)


@router.patch("/analyses/{analysis_id}")
def rename_analysis(
    analysis_id: str,
    name: str = Body(..., embed=True),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    existing, _ = access_service.fetch_readable(session, "strategy_analyses", StrategyAnalysis, analysis_id, ctx)
    if existing is not None:
        denial = access_service.write_denial(ctx, existing.owner_id)
        if denial:
            status, payload = denial
            return JSONResponse(status_code=status, content=payload)
    try:
        doc = strategy_store.rename_analysis(session, analysis_id, name, ctx.write_owner)
        access_service.stamp_editor(session, "strategy_analyses", doc.id, ctx)
    except strategy_store.AnalysisNotFound:
        return JSONResponse(status_code=404, content={"detail": "Analysis not found."})
    return JSONResponse(content=_analysis_summary(doc, ctx))


@router.delete("/analyses/{analysis_id}")
def delete_analysis(
    analysis_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    doc, _ = access_service.fetch_readable(session, "strategy_analyses", StrategyAnalysis, analysis_id, ctx)
    if doc is None or doc.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Analysis not found."})
    if access_service.can_write(ctx, doc.owner_id):
        try:
            strategy_store.delete_analysis(session, analysis_id, ctx.write_owner)
        except strategy_store.AnalysisNotFound:
            return JSONResponse(status_code=404, content={"detail": "Analysis not found."})
    elif samples_service.is_sample(doc.owner_id) or access_service.is_shared_with(session, ctx.uid, analysis_id):
        samples_service.hide_sample(session, ctx.uid, analysis_id)
    else:
        status, payload = access_service.write_denial(ctx, doc.owner_id)
        return JSONResponse(status_code=status, content=payload)
    return JSONResponse(content={"ok": True})
