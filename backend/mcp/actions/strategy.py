"""Maintenance strategy calculators: optimal replacement, calendar replacement, failure-finding
intervals, overhauls and repair or replace.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
import math
from typing import Annotated, Any, Literal, Optional

import numpy as np
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field

from backend import fitting
from backend import recurrent as recurrent_fit
from backend.errors import client_message
from backend.services import access as access_service
from backend.services import billing as billing_service
from backend.services import fleet as fleet_service
from backend.services import models as models_service
from backend.services import rbd_jobs as rbd_jobs_service
from backend.services import recurrent as recurrent_service
from backend.services import strategy_store
from backend.services import model_units
from backend.services.rbd_analysis import AnalysisError
from backend.services.strategy import StrategyError
from backend.services import strategy_calendar, strategy_calendar_api

from backend.mcp.context import _db, _reader, _url
from backend.mcp.plans import _soft_refusal, _upgrade_path

from backend.mcp.actions._shared import Param, _await_job, _job_pending, _plain_params, _sig
from backend.mcp import auth as _auth


# ---------------------------------------------------------------------------
# Strategy calculators
# ---------------------------------------------------------------------------

def _dist_inputs(db, uid: str, model_id: str | None, distribution_id: str | None,
                 params: list[Param] | None, unit: str | None) -> dict:
    """distribution_id + params (+ the fit's extras), given inline or taken from a saved plain non-repairable model."""
    if model_id and (distribution_id or params):
        raise ToolError("Give exactly one of model_id or distribution_id + params, not both.")
    if model_id:
        m = models_service.get_model(db, model_id, _auth._owners(uid))
        if m is None:
            raise ToolError("Model not found.")
        if m.kind != "distribution":
            raise ToolError(f"“{m.name}” is a {m.kind} model — the calculators need a plain life distribution.")
        r = m.results or {}
        # The fit's offset / LFP fraction / zero inflation, as the app's
        # calculators pass them: without them the answer is for another model.
        # Each parameter's fitted interval rides along, so the answers carry their bounds and ranges.
        params = [{**p, **({"ci": q["ci"]} if isinstance(q.get("ci"), list) else {})}
                  for p, q in zip(_plain_params(r), r.get("params") or [])]
        dist_id = r.get("distribution_id") or m.distribution_id
        extras = r.get("extras") or None
        # An answer asked in another unit of the model's kind (a model in days, unit=months): the
        # model is converted to it, never relabelled. Other kinds and blank units: as given.
        params, extras, conv = model_units.convert_spec(dist_id, params, extras, r.get("unit"), unit)
        out = {"distribution_id": dist_id, "params": params, "extras": extras,
               "unit": unit or r.get("unit") or ""}
        if conv is not None:
            out["unit_conversion"] = model_units.used_note(conv)
        return out
    if not distribution_id or not params:
        raise ToolError("Give a model_id, or distribution_id + params.")
    # Params are checked by SurPyval name in the strategy service (an
    # unrecognised name is refused, never read by position).
    return {"distribution_id": fitting.resolve_distribution_id(distribution_id),
            "params": [p.model_dump() for p in params], "unit": unit or ""}


def _fit_covariance(db, uid: str, model_id: Optional[str], inputs: dict) -> dict:
    """A saved model's fit covariance for the 90% interval on a Strategy optimum (strategy_uncertainty.py), when
    the parameters are the fit's own (not converted to another unit); empty otherwise."""
    from backend.services import strategy_uncertainty

    cov = strategy_uncertainty.saved_covariance(db, model_id, _auth._owners(uid), inputs.get("distribution_id"),
                                                inputs.get("params") or [])
    return {"covariance": cov} if cov is not None else {}


def _with_conversion(out: dict, note: Optional[str]) -> dict:
    """A calculator's answer with the note on the model it converted to the asked unit."""
    return {**out, "unit_conversion": note} if note else out


def _calendar_conversion(db, uid: str, model_id: Optional[str], unit: Optional[str]) -> Optional[str]:
    """The conversion note for a calendar answer on a saved model asked in another unit."""
    if not model_id or not unit:
        return None
    m = models_service.get_model(db, model_id, _auth._owners(uid))
    r = (m.results or {}) if m is not None else {}
    conv = model_units.conversion({"unit": r.get("unit")}, unit)
    if conv is None or not model_units.scalable(r.get("distribution_id") or getattr(m, "distribution_id", None)):
        return None
    return model_units.used_note(conv)


_MODEL_ID = Annotated[Optional[str], Field(description="A saved non-repairable model id (list kind models). Give this OR "
                                                        "distribution_id + params.")]
_DIST_ID = Annotated[Optional[str], Field(description="Inline distribution id, e.g. weibull.")]
_PARAMS = Annotated[Optional[list[Param]], Field(description="Inline params, e.g. [{name: alpha, value: 1200}, "
                                                             "{name: beta, value: 2.1}].")]
_UNIT = Annotated[Optional[str], Field(description="Time unit for the answer, e.g. hours.")]
_POSITION_ID = Annotated[Optional[str], Field(description="Run for a maintenance position: a model in running hours "
                                                            "meets dates at its duty (else 24 h a day).")]
_INCLUDE_CURVE = Annotated[bool, Field(description="Also return the ~200-point cost-rate curve (for plotting). "
                                                   "Off by default to keep the answer small.")]


def _position_clock(user: dict, position_id: Optional[str], unit) -> dict:
    """{hours_per_day, clock} for a calculator run for ``position_id`` with a model in running hours (the
    REST twin's, services.running_clock.position_clock): its duty, else 24 h a day; {} otherwise."""
    if not position_id:
        return {}
    from backend.services import running_clock

    try:
        return running_clock.position_clock(_reader(user), position_id, unit)
    except StrategyError as exc:
        raise ToolError(str(exc)) from None


def _maybe_curve(result: dict, include: bool) -> dict:
    """Drop a calculator's plotting curve unless asked for (the app keeps it)."""
    if include or "curve" not in result:
        return result
    return {**{k: v for k, v in result.items() if k != "curve"},
            "curve_omitted": "Pass include_curve=true for the cost-rate curve."}


def _weibull_beta_ci(db, uid: str, model_id: Optional[str], inputs: dict) -> Optional[tuple[float, float, float]]:
    """``(beta, lower, upper)``: a saved Weibull model's shape and its fit's 90%
    interval — None for inline params, another distribution, or a fit that
    gave β no interval."""
    if not model_id or inputs.get("distribution_id") != "weibull":
        return None
    m = models_service.get_model(db, model_id, _auth._owners(uid))
    beta = next((p for p in ((m.results or {}).get("params") or []) if p.get("name") == "beta"), None) if m else None
    ci = (beta or {}).get("ci")
    if not ci or len(ci) != 2 or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in ci):
        return None
    return float(beta["value"]), float(ci[0]), float(ci[1])


def _shape_uncertainty(db, uid: str, model_id: Optional[str], inputs: dict, costs: dict, point: dict) -> dict:
    """How far the replacement answer moves across a fitted Weibull's shape
    interval (#189): the optimum at each end of β's 90% CI, α held at its
    estimate, as numbers only. Only for a saved Weibull model whose fit gave
    β an interval; {} otherwise."""
    found = _weibull_beta_ci(db, uid, model_id, inputs)
    if found is None:
        return {}
    beta_hat, lo, hi = found

    def at(b: float) -> Optional[dict]:
        if b <= 0:
            return None
        params = [{**p, "value": b} if p["name"] == "beta" else p for p in inputs["params"]]
        try:
            r = strategy_store.compute("optimal_replacement", {**inputs, "params": params, **costs})
        except (StrategyError, ValueError):
            return None
        return {"beta": _sig(b), "beneficial": r["beneficial"], "optimal_time": _sig(r["optimal_time"]),
                "savings": _sig(r["savings"])}

    low, high = at(lo), at(hi)
    block = {"beta": _sig(beta_hat), "beta_ci": [_sig(lo), _sig(hi)],
             "held_fixed": "alpha at its estimate", "at_beta_lower": low, "at_beta_upper": high}
    return {"shape_uncertainty": block}


def optimal_replacement(
    ctx: Context,
    planned_cost: Annotated[float, Field(gt=0, description="Cost of a planned (preventive) replacement.")],
    unplanned_cost: Annotated[float, Field(gt=0, description="Cost of an unplanned (failure) replacement.")],
    model_id: _MODEL_ID = None,
    distribution_id: _DIST_ID = None,
    params: _PARAMS = None,
    unit: _UNIT = None,
    include_curve: _INCLUDE_CURVE = False,
    use_per_year: Annotated[Optional[float], Field(gt=0, description="Use a unit runs a year (model units): adds "
                                                                     "yearly, the saving a year.")] = None,
    units: Annotated[Optional[float], Field(gt=0, description="Units in the fleet: the saving a year for all.")] = None,
    current_interval: Annotated[Optional[float], Field(gt=0, description="The replacement age in use now (model units): "
                                                       "adds current, its cost rate and the share above the lowest.")] = None,
    position_id: _POSITION_ID = None,
) -> dict[str, Any]:
    """The cost-optimal age-replacement interval for a component with a known life
    model; beneficial=false means run to failure is cheaper. For a saved
    Weibull fitted to data, shape_uncertainty answers at each end of β's 90% interval."""
    user, db = _auth._caller(ctx), _db()
    inputs = _dist_inputs(db, user["uid"], model_id, distribution_id, params, unit)
    converted = inputs.pop("unit_conversion", None)
    costs = {"planned_cost": planned_cost, "unplanned_cost": unplanned_cost}
    out = strategy_store.compute("optimal_replacement", {**inputs, **costs, "use_per_year": use_per_year,
                                                         "units": units, "current_interval": current_interval,
                                                         **_fit_covariance(db, user["uid"], model_id, inputs),
                                                         **_position_clock(user, position_id, inputs["unit"])})
    out.update(_shape_uncertainty(db, user["uid"], model_id, inputs, costs, out))
    return _with_conversion(_maybe_curve(out, include_curve), converted)


def quick_forecast(
    ctx: Context,
    work: Annotated[Optional[dict[str, Any]], Field(description=(
        "Work on a schedule: {name, every, unit (hours|days|weeks|months|years), effect? (none: it doesn't change "
        "the part's life; replaces: it replaces the part at that age; supports: it keeps the part on its life, with "
        "impact_k? (failure rate × k if not done), grace? (%) and whatif? {drop: true} | {interval: N}: the answer "
        "with it dropped or stretched beside it, and its worth), on_replace? (restart, the default: age replacement; "
        "keep: block replacement), hours_each?, cost_each?, spares_each?, spare_name?}. Its count is certain, assumed "
        "just done at the start."))] = None,
    part: Annotated[Optional[dict[str, Any]], Field(description=(
        "A part that fails: {age or ages (one per unit), hours_if_fails?, cost_if_fails?, spare_cost?, use_per_day? "
        "(a life in cycles, km...)} with model_id or distribution_id + params below."))] = None,
    model_id: _MODEL_ID = None,
    distribution_id: _DIST_ID = None,
    params: _PARAMS = None,
    unit: _UNIT = None,
    units: Annotated[Optional[int], Field(ge=1, description="How many units (default 1; a list of ages counts them).")] = None,
    running: Annotated[Optional[dict[str, Any]], Field(description=(
        "{hours, per: day|week} or {all_the_time: true}. Default all the time (24 h a day), said on the answer."))]
    = None,
    months: Annotated[int, Field(description="Horizon: 12, 24, 36 or 60.")] = 12,
    start: Annotated[Optional[str], Field(description="First date (default today).")] = None,
    window: Annotated[Optional[dict[str, Any]], Field(description=(
        "In place of months: {value, unit}: days, weeks, months, years, hours (operating hours, by running) "
        "or the part's own unit (landings, by part.use_per_day). With no rate it's refused, never assumed."))]
    = None,
    budget: Annotated[Optional[float], Field(gt=0, description="A budget for the window's cost: "
                                                               "totals.cost.budget.chance_above.")] = None,
) -> dict[str, Any]:
    """The quick forecast as a sentence (the app's Decisions > Forecasts): work on a schedule, a part that
    fails, or both. Lines with one owner each (the work, the part's failures): times, hours, cost and spares,
    the kind of number (certain, worked out, simulated) and what each leaves out; totals with 90% two-sided
    ranges. Saves nothing. Pro."""
    from backend.services import quick_forecast as qf

    user, db = _auth._caller(ctx), _db()
    body: dict[str, Any] = {"work": work, "units": units, "running": running, "months": months, "start": start,
                            "window": window, "budget": budget}
    if part is not None or model_id or distribution_id:
        inputs = _dist_inputs(db, user["uid"], model_id, distribution_id, params, unit)
        inputs.pop("unit_conversion", None)
        name = None
        if model_id:
            got = models_service.get_model(db, model_id, _auth._owners(user["uid"]))
            name = got.name if got else None
        body["part"] = {**(part or {}), **inputs, "name": name or (part or {}).get("name") or "Typed parameters"}
    try:
        return qf.quick_forecast(body)
    except fleet_service.FleetValidationError as exc:
        raise ToolError(client_message(exc)) from None


def save_optimal_replacement(
    ctx: Context,
    name: Annotated[str, Field(min_length=1, max_length=200, description="The analysis's name.")],
    planned_cost: Annotated[float, Field(gt=0, description="Cost of a planned (preventive) replacement.")],
    unplanned_cost: Annotated[float, Field(gt=0, description="Cost of an unplanned (failure) replacement.")],
    model_id: _MODEL_ID = None,
    distribution_id: _DIST_ID = None,
    params: _PARAMS = None,
    unit: _UNIT = None,
    use_per_year: Annotated[Optional[float], Field(gt=0, description="Use a unit runs a year (model units).")] = None,
    units: Annotated[Optional[float], Field(gt=0, description="Units in the fleet.")] = None,
    current_interval: Annotated[Optional[float], Field(gt=0, description="The replacement age in use now (model units): "
                                                       "adds current, its cost rate and the share above the lowest.")] = None,
    position_id: _POSITION_ID = None,
) -> dict[str, Any]:
    """Save an optimal-replacement analysis (Strategy > Replacement's Save analysis), worked out
    afresh from these inputs, as analyse optimal_replacement answers: a record an RCM decision can
    cite as evidence."""
    from backend.services import strategy_store as store

    user, db = _auth._caller(ctx), _db()
    inputs = _dist_inputs(db, user["uid"], model_id, distribution_id, params, unit)
    inputs.pop("unit_conversion", None)
    inputs = {**inputs, "planned_cost": planned_cost, "unplanned_cost": unplanned_cost,
              "use_per_year": use_per_year, "units": units, "current_interval": current_interval}
    if model_id:
        m = models_service.get_model(db, model_id, _auth._owners(user["uid"]))
        inputs.update(model_id=model_id, model_name=m.name if m is not None else "")
    if position_id:
        inputs = {**inputs, "position_id": position_id, **_position_clock(user, position_id, inputs["unit"])}
    doc = store.save_analysis(db, name, "optimal_replacement", inputs, user["uid"])
    access_service.stamp_editor(db, "strategy_analyses", doc.id, _reader(user))
    return {"saved": True, "id": doc.id, "name": doc.name, "kind": doc.kind, "headline": store.headline(doc),
            "url": _url(f"/strategy/analyses/{doc.id}"), "results": _maybe_curve(doc.results or {}, False)}


class CalendarShut(BaseModel):
    name: str = Field(description="The shut's name, e.g. annual shutdown.")
    cost: float = Field(ge=0, description="What replacing the part at this shut costs.")
    every: Optional[float] = Field(default=None, gt=0, description="It comes every this many every_unit...")
    every_unit: Optional[Literal["days", "weeks", "months", "years"]] = Field(default=None,
                                                                             description="... (default days)")
    start: Optional[str] = Field(default=None, description="... from this date (YYYY-MM-DD; default today).")
    dates: Optional[list[str]] = Field(default=None, description="Or its dates (YYYY-MM-DD) instead of every.")


_SHUTS = Annotated[list[CalendarShut], Field(description="The shuts (opportunities to replace cheaply), each "
                                                         "every N days/weeks/months/years from a start, or on dates.")]
_FAILURE_COST = Annotated[float, Field(gt=0, description="Cost of a replacement at a failure.")]
_ANYTIME_COST = Annotated[Optional[float], Field(ge=0, description="Cost of a planned replacement between shuts; "
                                                                   "omit when only shuts allow one.")]
_TODAY = Annotated[Optional[str], Field(description="Today's date (YYYY-MM-DD), time 0; default the server's.")]


def _calendar_inputs(db, uid: str, model_id, distribution_id, params, unit, shuts, failure_cost, anytime_cost,
                     today, max_age) -> dict:
    inputs = _dist_inputs(db, uid, model_id, distribution_id, params, unit)
    inputs.pop("unit_conversion", None)  # the callers add it back (_calendar_conversion)
    return {**inputs, "opportunities": [sh.model_dump(exclude_none=True) for sh in shuts or []],
            "failure_cost": failure_cost, "anytime_cost": anytime_cost, "today": today, "max_age": max_age}


def _calendar_summary(out: dict, include_schedule: bool) -> dict:
    """A calendar answer for an agent: the schedule's used rows unless asked
    for all of them."""
    rows = out.get("schedule") or []
    if include_schedule:
        return out
    kinds = {ln.get("kind") for ln in out.get("rule") or [] if ln.get("used")}
    used = [r for r in rows if (r.get("chance") or 0) >= 1e-3 or r.get("kind") in kinds]
    return {**{k: v for k, v in out.items() if k != "schedule"}, "schedule": used,
            "schedule_note": (f"{len(used)} of {len(rows)} shuts up to {out.get('schedule_until')}: those the rule "
                              "uses or where a replacement is likely; include_schedule=true lists them all.")}


def calendar_replacement(
    ctx: Context,
    shuts: _SHUTS,
    failure_cost: _FAILURE_COST,
    unit: _UNIT = None,
    model_id: _MODEL_ID = None,
    distribution_id: _DIST_ID = None,
    params: _PARAMS = None,
    anytime_cost: _ANYTIME_COST = None,
    today: _TODAY = None,
    max_age: Annotated[Optional[float], Field(gt=0, description="Oldest age considered (model units).")] = None,
    method: Annotated[Literal["dp", "integration", "sampling"], Field(
        description="dp (default) or integration: exact, free; sampling: Pro, long cycles.")] = "dp",
    include_schedule: Annotated[bool, Field(description="List every shut in the next 12 months.")] = False,
    wait_seconds: Annotated[float, Field(ge=0, le=60, description="sampling: wait this long for the job.")] = 20,
    position_id: _POSITION_ID = None,
) -> dict[str, Any]:
    """The long-run best replacement rule over a calendar of shuts (today = time 0): the threshold age at each shut,
    the cost against running to failure and plain age replacement, and the next 12 months by date."""
    user, db = _auth._caller(ctx), _db()
    inputs = {**_calendar_inputs(db, user["uid"], model_id, distribution_id, params, unit, shuts, failure_cost,
                                 anytime_cost, today, max_age), "method": method}
    inputs.update(_position_clock(user, position_id, inputs["unit"]))
    entitled = billing_service.premium_compute_allowed(db, user)
    note = None
    if method == "sampling" and not entitled:
        _soft_refusal("pro_only")
        inputs["method"] = "dp"
        note = strategy_calendar_api.SAMPLING_PRO_PAYLOAD["detail"] + " This is the exact answer. " + _upgrade_path()
    try:
        code, out = strategy_calendar_api.run(db, user, inputs, entitled=entitled)
    except (StrategyError, AnalysisError) as exc:
        raise ToolError(str(exc)) from None
    if code == 202:
        job = _await_job(db, out["job"]["job_id"], wait_seconds)
        if job is None or job.get("status") != "done":
            if job is not None and job.get("status") == "failed":
                raise ToolError(job.get("error") or rbd_jobs_service.FAILED_ERROR)
            return {"available": False, **_job_pending(db, job or {"_id": out["job"]["job_id"]})}
        out = job.get("result") or {}
    elif code != 200:
        raise ToolError(out.get("detail") or "The calculation couldn't run.")
    out = _with_conversion(_calendar_summary(out, include_schedule),
                           _calendar_conversion(db, user["uid"], model_id, unit))
    return {**out, "pro_note": note} if note else out


def calendar_next_replacement(
    ctx: Context,
    age: Annotated[float, Field(ge=0, description="The unit in service's age today, in the model's unit.")],
    failure_cost: _FAILURE_COST,
    shuts: Annotated[Optional[list[CalendarShut]], Field(description="The shuts (opportunities to replace cheaply), "
                                                                     "each every N days/weeks/months/years from a "
                                                                     "start, or on dates. Or a plan: every.")] = None,
    unit: _UNIT = None,
    model_id: _MODEL_ID = None,
    distribution_id: _DIST_ID = None,
    params: _PARAMS = None,
    every: Annotated[Optional[float], Field(gt=0, description="In place of shuts: a plan replacing it every so often "
                                                              "on fixed times (model units), with due_in and "
                                                              "planned_cost.")] = None,
    due_in: Annotated[Optional[float], Field(gt=0, description="With every: time to its next planned replacement.")] = None,
    planned_cost: Annotated[Optional[float], Field(gt=0, description="With every: cost of a planned replacement.")] = None,
    delay: Annotated[Optional[float], Field(gt=0, description="With every: a slip to try (deferred option, what it "
                                                              "adds this time and on every replacement).")] = None,
    anytime_cost: _ANYTIME_COST = None,
    now_cost: Annotated[Optional[float], Field(ge=0, description="Cost of replacing it today (default the "
                                                                 "any-day cost, or a shut's falling today).")] = None,
    today: _TODAY = None,
    max_age: Annotated[Optional[float], Field(gt=0, description="Oldest age considered (model units).")] = None,
    position_id: _POSITION_ID = None,
) -> dict[str, Any]:
    """For one unit in service on a shut calendar: replace it now, at the next shut, between shuts or run it to failure,
    each choice's cost and the age from which replacing now pays. With every (a plan on fixed times) in place of
    shuts: its next planned replacement as planned, now, deferred by delay or skipped, each one's expected cost."""
    user, db = _auth._caller(ctx), _db()
    if every is not None:
        inputs = _dist_inputs(db, user["uid"], model_id, distribution_id, params, unit)
        converted = inputs.pop("unit_conversion", None)
        try:
            from backend.services import strategy as strategy_service

            out = strategy_service.replacement_options(
                inputs["distribution_id"], inputs["params"], planned_cost, failure_cost, age, due_in, every,
                delay=delay, unit=inputs["unit"], extras=inputs.get("extras"))
        except StrategyError as exc:
            raise ToolError(str(exc)) from None
        return _with_conversion(out, converted)
    if not shuts:
        raise ToolError("Give the shuts, or a plan: every with due_in and planned_cost.")
    inputs = _calendar_inputs(db, user["uid"], model_id, distribution_id, params, unit, shuts, failure_cost,
                              anytime_cost, today, max_age)
    inputs.update(_position_clock(user, position_id, inputs["unit"]))
    try:
        out = strategy_calendar.calendar_next(inputs.pop("distribution_id"), inputs.pop("params"), age=age,
                                              now_cost=now_cost, **inputs)
    except StrategyError as exc:
        raise ToolError(str(exc)) from None
    return _with_conversion(out, _calendar_conversion(db, user["uid"], model_id, unit))


def failure_finding_interval(
    ctx: Context,
    target_availability: Annotated[float, Field(gt=0, lt=1, description="Required availability of the hidden "
                                                                        "function, e.g. 0.99.")],
    model_id: _MODEL_ID = None,
    distribution_id: _DIST_ID = None,
    params: _PARAMS = None,
    unit: _UNIT = None,
    test_duration: Annotated[Optional[float], Field(ge=0, description="Time off-line per test (model units).")] = None,
    test_cost: Annotated[Optional[float], Field(ge=0, description="Cost per test.")] = None,
    renewed_at_test: Annotated[bool, Field(description="Each test renews the device (overhauled or replaced); "
                                                       "false: a working one is left as it was.")] = True,
    position_id: _POSITION_ID = None,
) -> dict[str, Any]:
    """The proof-test interval keeping a hidden protective function (relief valve,
    trip, standby unit) at a target availability, from the model's curve; interval_ci is its 90% two-sided
    interval from a saved fit. For a saved Weibull fitted to data, shape_uncertainty answers at
    each end of β's interval."""
    user, db = _auth._caller(ctx), _db()
    inputs = _dist_inputs(db, user["uid"], model_id, distribution_id, params, unit)
    converted = inputs.pop("unit_conversion", None)
    target = {"target_availability": target_availability, "test_duration": test_duration, "test_cost": test_cost,
              "renewed_at_test": renewed_at_test}
    out = strategy_store.compute("failure_finding", {**inputs, **target, **_fit_covariance(db, user["uid"], model_id, inputs),
                                                     **_position_clock(user, position_id, inputs["unit"])})
    out.update(_ffi_shape_uncertainty(db, user["uid"], model_id, inputs, target, out))
    return _with_conversion(out, converted)


def _ffi_shape_uncertainty(db, uid: str, model_id: Optional[str], inputs: dict, target: dict,
                           point: dict) -> dict:
    """``analyse optimal_replacement``'s shape treatment (#189) for the failure-finding
    interval: the interval at each end of a fitted Weibull's β 90% CI, α held
    at its estimate, and a note when either end asks for a test interval at
    least 20% shorter than the estimate's — testing less often than needed is
    the unsafe side for a hidden protective function. {} for inline params or
    a fit that gave β no interval."""
    found = _weibull_beta_ci(db, uid, model_id, inputs)
    if found is None:
        return {}
    beta_hat, lo, hi = found

    def at(b: float) -> Optional[dict]:
        if b <= 0:
            return None
        params = [{**p, "value": b} if p["name"] == "beta" else p for p in inputs["params"]]
        try:
            r = strategy_store.compute("failure_finding", {**inputs, "params": params, **target})
        except (StrategyError, ValueError):
            return None
        return {"beta": _sig(b), "interval": _sig(r["interval"]), "mttf": _sig(r["mttf"])}

    low, high = at(lo), at(hi)
    block = {"beta": _sig(beta_hat), "beta_ci": [_sig(lo), _sig(hi)],
             "held_fixed": "alpha at its estimate", "at_beta_lower": low, "at_beta_upper": high}
    return {"shape_uncertainty": block}


def optimal_overhaul(
    ctx: Context,
    model_id: Annotated[str, Field(description="A saved RECURRENT model id (list kind models, model_type recurrent).")],
    cost_repair: Annotated[float, Field(gt=0, description="Cost of one minimal repair (fix a failure, "
                                                          "'as bad as old').")],
    cost_overhaul: Annotated[float, Field(gt=0, description="Cost of an overhaul that restores the system to "
                                                            "'as good as new'. Must exceed cost_repair.")],
    t_max: Annotated[Optional[float], Field(description="Optional upper limit of the interval search.")] = None,
    include_curve: _INCLUDE_CURVE = False,
) -> dict[str, Any]:
    """The optimal overhaul interval of a repairable system (minimal repair between
    overhauls) from a saved minimal-repair recurrent model; only a deteriorating system (β > 1) has one. For a
    Crow-AMSAA fit, shape_uncertainty answers at each end of β's interval; relay
    beyond_data.note when the interval is past the longest record."""
    user, db = _auth._caller(ctx), _db()
    owners = _auth._owners(user["uid"])
    if t_max is not None and (not np.isfinite(t_max) or t_max <= 0):
        raise ToolError(f"t_max must be a positive time; got {t_max:g}. Omit it to search automatically.")
    doc = recurrent_service.get_model(db, model_id, owners)
    if doc is None:
        raise ToolError("Recurrent model not found — analyse optimal_overhaul needs a recurrent (repairable-system) "
                        "model id from list kind models (model_type recurrent).")
    live = recurrent_service.get_live_model(db, model_id, owners)
    out = recurrent_fit.optimal_overhaul(live, cost_repair, cost_overhaul, t_max=t_max,
                                         data_end=(getattr(doc, "results", None) or {}).get("end_of_observation"))
    out.update(_overhaul_shape_uncertainty(db, doc, cost_repair, cost_overhaul, t_max, out))
    return _maybe_curve(out, include_curve)


def optimal_overhaul_replace(
    ctx: Context,
    cost_repair: Annotated[Optional[float], Field(gt=0, description="Cost of one repair at a failure (minimal "
                                                                    "repair). Required.")] = None,
    cost_overhaul: Annotated[Optional[float], Field(gt=0, description="Cost of one overhaul; more than a repair. "
                                                                      "Required.")] = None,
    cost_replace: Annotated[Optional[float], Field(gt=0, description="Cost of replacing the unit with a new one. "
                                                                     "Required.")] = None,
    overhaul_restores: Annotated[Optional[float], Field(ge=0, le=100, description="Share of its age an overhaul "
                                                        "takes off, in % (100 = as good as new). Required.")] = None,
    model_id: Annotated[Optional[str], Field(description="A saved RECURRENT model id (minimal repair: Crow-AMSAA, "
                                                         "Duane, HPP, Cox-Lewis). Give this OR form + params.")] = None,
    form: Annotated[Optional[Literal["crow_amsaa", "duane", "hpp", "cox_lewis"]],
                    Field(description="Inline model form, with params.")] = None,
    params: Annotated[Optional[list[float]], Field(description="Inline params in the form's order, e.g. crow_amsaa "
                                                               "[alpha, beta].")] = None,
    unit: _UNIT = None,
    downtime_repair: Annotated[Optional[float], Field(ge=0, description="Hours down per repair.")] = None,
    downtime_overhaul: Annotated[Optional[float], Field(ge=0, description="Hours down per overhaul.")] = None,
    downtime_replace: Annotated[Optional[float], Field(ge=0, description="Hours down per replacement.")] = None,
    downtime_cost: Annotated[Optional[float], Field(ge=0, description="Cost of an hour down (with downtimes).")] = None,
    max_overhauls: Annotated[Optional[int], Field(ge=1, le=60, description="Most overhauls before a replacement "
                                                                           "searched (default 19).")] = None,
    include_curve: _INCLUDE_CURVE = False,
) -> dict[str, Any]:
    """Overhaul every X, replace after N overhauls: the cheapest rule for a repairable unit (minimal repair
    between overhauls), with run to failure, overhaul only and replace only compared and the best X for each N.
    Exact; times in the model's unit. Relay warnings (a cheaper plan of another kind is said there)."""
    from backend.services import overhaul_replace

    missing = [n for n, v in (("cost_repair", cost_repair), ("cost_overhaul", cost_overhaul),
                              ("cost_replace", cost_replace), ("overhaul_restores", overhaul_restores)) if v is None]
    if missing:
        raise ToolError(f"analyse optimal_overhaul_replace needs {', '.join(missing)}: see "
                        "guide(action='analyse.optimal_overhaul_replace').")
    inputs = {"cost_repair": cost_repair, "cost_overhaul": cost_overhaul, "cost_replace": cost_replace,
              "overhaul_restores": overhaul_restores, "unit": unit, "downtime_repair": downtime_repair,
              "downtime_overhaul": downtime_overhaul, "downtime_replace": downtime_replace,
              "downtime_cost": downtime_cost, "max_overhauls": max_overhauls, "form": form, "params": params}
    live, data_end, one = None, None, None
    if model_id:
        user, db = _auth._caller(ctx), _db()
        owners = _auth._owners(user["uid"])
        doc = recurrent_service.get_model(db, model_id, owners)
        if doc is None:
            raise ToolError("Recurrent model not found: analyse optimal_overhaul_replace needs a recurrent "
                            "(repairable-system) model id from list kind models (model_type recurrent).")
        live = recurrent_service.get_live_model(db, model_id, owners)
        inputs["unit"] = (doc.results or {}).get("unit") or unit or ""
        data_end = (doc.results or {}).get("end_of_observation")
        one = overhaul_replace.one_systems_failures(doc.results)
    elif not (form and params):
        raise ToolError("Give model_id (a saved recurrent model) or form + params.")
    try:
        out = overhaul_replace.from_inputs(inputs, live, data_end=data_end, one_system=one)
    except fitting.FitError as exc:
        raise ToolError(str(exc)) from exc
    return _maybe_curve(out, include_curve)


def repair_or_replace(
    ctx: Context,
    recurrent_scale: Annotated[Optional[float], Field(gt=0, description="Repeat failures (power law): a typical "
                                                      "unit expects (t/scale)^shape by age t. Required.")] = None,
    recurrent_shape: Annotated[Optional[float], Field(gt=0, description="Repeat failures' shape. Required.")] = None,
    write_off_scale: Annotated[Optional[float], Field(gt=0, description="Write-offs' Weibull scale. Required.")] = None,
    write_off_shape: Annotated[Optional[float], Field(gt=0, description="Write-offs' Weibull shape. Required.")] = None,
    frailty_variance: Annotated[Optional[float], Field(ge=0, description="Variance of the gamma frailty (mean 1): "
                                                       "how much units differ. Required.")] = None,
    frailty_power: Annotated[Optional[float], Field(description="Power of the frailty on the write-off hazard "
                                                    "(default 1).")] = None,
    cost_repair: Annotated[Optional[float], Field(ge=0, description="Cost of each repair. Required.")] = None,
    cost_replace: Annotated[Optional[float], Field(gt=0, description="Cost of a planned replacement. "
                                                   "Required.")] = None,
    cost_failure: Annotated[Optional[float], Field(ge=0, description="Cost of each failure besides its repair "
                                                   "(downtime); default 0.")] = None,
    cost_write_off: Annotated[Optional[float], Field(ge=0, description="Cost of a write-off; default replacement "
                                                     "+ failure cost.")] = None,
    max_failures: Annotated[Optional[int], Field(ge=1, le=100, description="Most failures searched (default "
                                                                           "30).")] = None,
    unit: _UNIT = None,
) -> dict[str, Any]:
    """Repair again or replace, for a fleet: long-run cost rate of keeping on repairing a new unit until
    written off, replacing at the best age and at the best failure count, from a joint frailty model (typed
    parameters). Numerical; times in the model's unit."""
    from backend.services import repair_or_replace as ror

    args = {"recurrent_scale": recurrent_scale, "recurrent_shape": recurrent_shape,
            "write_off_scale": write_off_scale, "write_off_shape": write_off_shape,
            "frailty_variance": frailty_variance, "frailty_power": frailty_power, "cost_repair": cost_repair,
            "cost_replace": cost_replace, "cost_failure": cost_failure, "cost_write_off": cost_write_off,
            "max_failures": max_failures, "unit": unit}
    missing = [k for k in ("recurrent_scale", "recurrent_shape", "write_off_scale", "write_off_shape",
                           "frailty_variance", "cost_repair", "cost_replace") if args[k] is None]
    if missing:
        raise ToolError(f"analyse repair_or_replace needs {', '.join(missing)}: see "
                        "guide(action='analyse.repair_or_replace').")
    try:
        return ror.from_inputs(args)
    except fitting.FitError as exc:
        raise ToolError(str(exc)) from exc


def _overhaul_shape_uncertainty(db, doc, cost_repair: float, cost_overhaul: float, t_max: Optional[float],
                                point: dict) -> dict:
    """``analyse optimal_replacement``'s shape treatment (#189) for the overhaul
    interval: the optimum at each end of a Crow-AMSAA fit's β 90% interval,
    α held at its estimate, and a note when the interval includes 1 (the data
    don't clearly show deterioration, and without it an overhaul never pays)
    or the saving at the lower end is under half the estimate's. Each end is
    the tool's own answer for that β — its saving against never overhauling
    over that end's horizon (``t_max``, else 3× its own interval), as the
    estimate's is. Never overhauling has no finite long-run cost when β > 1,
    so one shared horizon would favour whichever β it suits. {} for a model
    built from parameters or another model family."""
    found = recurrent_service.shape_interval(db, doc)
    if found is None:
        return {}
    alpha, (lo, hi) = found["alpha"], found["ci"]

    def at(b: float) -> Optional[dict]:
        if b <= 0:
            return None
        try:
            r = recurrent_fit.optimal_overhaul({"model_id": "crow_amsaa", "params": [alpha, b]}, cost_repair,
                                               cost_overhaul, t_max=t_max)
        except (fitting.FitError, ValueError):
            return None
        opt = r.get("optimal")
        return {"beta": _sig(b), "pays": opt is not None,
                "optimal_interval": _sig(opt["interval"]) if opt else None,
                "saving_pct": _sig(r.get("saving_pct")) if opt else None,
                "horizon": _sig((r.get("never_overhaul") or {}).get("horizon")) if opt else None}

    low, high = at(lo), at(hi)
    block = {"beta": _sig(found["beta"]), "beta_ci": [_sig(lo), _sig(hi)],
             "held_fixed": "alpha at its estimate", "at_beta_lower": low, "at_beta_upper": high}
    return {"shape_uncertainty": block}
