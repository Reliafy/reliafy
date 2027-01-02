"""Maintainability prediction, and analyse schedule.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
from typing import Annotated, Any, Literal, Optional

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field

from backend.optional import noted
from backend.services import time_zones
from backend.services import samples as samples_service
from backend.services import maintainability as maintainability_service

from backend.mcp.context import _db, _url
from backend.mcp.plans import _cap

from backend.mcp.actions.deletes import _sample_refusal
from backend.mcp import auth as _auth


# ---- Maintainability prediction (backend/services/maintainability.py) ------------------------


class RepairElements(BaseModel):
    """One line's repair, element by element, in the prediction's time unit."""

    isolation: Optional[float] = Field(default=None, ge=0, description="Fault isolation: finding what failed.")
    access: Optional[float] = Field(default=None, ge=0, description="Access: getting to it (disassembly).")
    replace: Optional[float] = Field(default=None, ge=0, description="Remove and replace (or repair) it.")
    restore: Optional[float] = Field(default=None, ge=0, description="Reassemble and restore.")
    checkout: Optional[float] = Field(default=None, ge=0, description="Check out and align: proving it works.")


class MaintainabilityLine(BaseModel):
    """A line of the parts list: what can fail, how often, and its repair."""

    name: Optional[str] = Field(default=None, max_length=200, description="The part or item, e.g. 'Brushless motor'.")
    ref: Optional[str] = Field(default=None, max_length=80, description=(
        "Its reference, e.g. the part number (matched against a saved reliability prediction's lines)."))
    assembly: Optional[str] = Field(default=None, max_length=300, description=(
        "The assembly it sits in, top first: 'Propulsion › Motor 1' (also with / or >), for the roll-up."))
    quantity: Optional[float] = Field(default=1, ge=0, description="How many in one system (default 1).")
    failure_rate: Optional[float] = Field(default=None, ge=0, description=(
        "Its failure rate in failure_rate_unit. Left out: a saved reliability prediction for product_id supplies "
        "it where the ref or name matches; with any line still without one, every line counts the same."))
    elements: Optional[RepairElements] = Field(default=None, description=(
        "The repair time split into its elements (their sum is the line's MTTR)."))
    mttr: Optional[float] = Field(default=None, ge=0, description=(
        "The line's mean repair time, for a line whose repair isn't split into elements."))
    sigma: Optional[float] = Field(default=None, ge=0, le=maintainability_service.MAX_SIGMA, description=(
        "The lognormal spread of its repair time (sigma of ln t; repair times usually 0.3 to 1.0), for M_max."))
    maximum: Optional[float] = Field(default=None, ge=0, description=(
        "Instead of sigma: the time by which the percentile's share (95% by default) of this line's repairs is "
        "done, e.g. twice its MTTR."))


_MaintainabilityLines = Annotated[list[MaintainabilityLine], Field(
    min_length=1, max_length=maintainability_service.MAX_LINES, description=(
        "The parts list: one {name, ref?, assembly?, quantity?, failure_rate?, elements or mttr, sigma? or "
        "maximum?} per line (maintenance list products / get product for a product's parts)."))]
_MaintainabilityUnit = Annotated[Literal["minutes", "hours"], Field(
    description="The unit of the repair times and the results (default hours).")]
_MaintainabilityRateUnit = Annotated[Literal["per_million_hours", "per_hour"], Field(
    description="The unit of the lines' failure rates (default per million hours).")]
_MaintainabilityPercentile = Annotated[float, Field(
    gt=maintainability_service.MIN_PERCENTILE, le=maintainability_service.MAX_PERCENTILE,
    description="The share of repairs M_max covers, e.g. 0.95 (default) or 0.9.")]
_MaintainabilityMtbf = Annotated[Optional[float], Field(
    gt=0, description="The system's MTBF in hours, for availability, instead of 1 / the summed failure rates.")]
_MaintainabilityProduct = Annotated[Optional[str], Field(max_length=80, description=(
    "A product's id (maintenance list products): links the prediction to it, and takes failure rates from a "
    "saved reliability prediction for it where a line's ref or name matches."))]
_MaintainabilityName = Annotated[str, Field(min_length=1, max_length=200, description="The prediction's name.")]
_MaintainabilityId = Annotated[str, Field(
    max_length=64, description="A prediction id (list kind maintainability_predictions).")]


def _maintainability_inputs(lines, unit, failure_rate_unit, percentile, mtbf, product_id, product_name) -> dict:
    return {
        "lines": [ln.model_dump(exclude_none=True) for ln in lines],
        "unit": unit, "failure_rate_unit": failure_rate_unit, "percentile": percentile, "mtbf": mtbf,
        "product_id": product_id, "product_name": product_name,
    }


def _maintainability_rates(db, uid: str, inputs: dict) -> Optional[dict]:
    return maintainability_service.prediction_rates(db, inputs.get("product_id"), _auth._owners(uid))


def _maintainability_call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except maintainability_service.MaintainabilityError as exc:
        raise ToolError(str(exc)) from None
    except maintainability_service.PredictionNotFound:
        raise ToolError("Prediction not found.") from None


def _maintainability_brief(doc) -> dict:
    r = doc.results or {}
    return {"id": doc.id, "name": doc.name, "headline": maintainability_service.headline(doc),
            "product": r.get("product"), "unit": r.get("unit"), "mct": r.get("mct"), "m_max": r.get("m_max"),
            "availability": r.get("availability"), "lines": (r.get("counts") or {}).get("lines"),
            "is_sample": samples_service.is_sample(doc.owner_id), "created_at": doc.created_at.isoformat(),
            "updated_at": doc.updated_at.isoformat(), "url": _url(f"/maintainability/{doc.id}")}


def analyse_maintainability(
    ctx: Context,
    lines: _MaintainabilityLines,
    unit: _MaintainabilityUnit = "hours",
    failure_rate_unit: _MaintainabilityRateUnit = "per_million_hours",
    percentile: _MaintainabilityPercentile = 0.95,
    mtbf: _MaintainabilityMtbf = None,
    product_id: _MaintainabilityProduct = None,
    product_name: Annotated[Optional[str], Field(max_length=200)] = None,
) -> dict[str, Any]:
    """Maintainability prediction: the system's mean corrective maintenance time Mct = Σ(λ·q·MTTR) / Σ(λ·q) from
    a parts list with each line's repair time by element (fault isolation, access, remove and replace,
    reassemble and restore, check out) and failure rate; M_max (the time the percentile's share of repairs is
    done by, from the lines' lognormal spreads), inherent availability MTBF / (MTBF + Mct), where the time goes by
    element, the Pareto of maintenance-time contributors and the roll-up by assembly. Saves nothing (change
    maintainability_save keeps it)."""
    user, db = _auth._caller(ctx), _db()
    inputs = _maintainability_inputs(lines, unit, failure_rate_unit, percentile, mtbf, product_id, product_name)
    out = _maintainability_call(maintainability_service.compute, inputs,
                                _maintainability_rates(db, user["uid"], inputs))
    return {"saved": False, **out}


def analyse_schedule(
    ctx: Context,
    rule: Annotated[Optional[dict[str, Any]], Field(description=(
        "A task's how-often rule, e.g. {kind: 'monthly', every: 1, weekday: 'Saturday', nth: 1}, {kind: 'yearly', "
        "month: 11, weekday: 'Tuesday', nth: 1}, {kind: 'weekly', weekdays: ['Monday']}, {kind: 'every', every: "
        "2, unit: 'weeks'}; anchor? (the date it counts from)."))] = None,
    plan: Annotated[Optional[dict[str, Any]], Field(description=(
        "An operating plan: {background: {kind: shifts, shifts: [{days, start, stop}]} | {kind: rate, amount, "
        "per: day|week|month|year} | {kind: roster, on, off, anchor, start, stop} | {kind: continuous} | {kind: "
        "runs, runs: [[on, off]]}, specific?: [{runs, covers?}], utilisation?}; maintenance guide topic "
        "operating_plan."))] = None,
    start: Annotated[Optional[str], Field(description="First date (default today).")] = None,
    end: Annotated[Optional[str], Field(description=(
        "Last date (default a year on for a rule, 28 days for a plan; a plan at most three years)."))] = None,
    reading: Annotated[Optional[float], Field(description="plan: the hours meter's reading at read_at.")] = None,
    read_at: Annotated[Optional[str], Field(description="plan: when it was read (default start).")] = None,
    period: Literal["day", "week", "month"] = "day",
    due_at: Annotated[Optional[float], Field(description=(
        "plan: a meter reading; the moment the meter reaches it, and the stop after."))] = None,
    time_zone: Annotated[Optional[str], Field(description=(
        "The site's zone, e.g. Australia/Sydney (default yours): plans count real hours across daylight saving."))]
    = None,
) -> dict[str, Any]:
    """A how-often rule's dates, or an operating plan's hours by date; saves nothing. Check a rule or a plan
    before saving it on a task or a position (maintenance tasks.create / positions.update)."""
    from backend.services import schedule_calc

    zone = time_zone
    if zone in (None, ""):
        try:
            zone = time_zones.of_owner(_db(), _auth._caller(ctx)["uid"])
        except Exception:  # noqa: BLE001 - no stored zone: the server's
            noted("mcp.actions.maintainability.analyse_schedule")
            zone = None
    try:
        return schedule_calc.compute(rule, plan, start, end, reading, read_at, period, due_at, zone)
    except schedule_calc.ScheduleError as err:
        raise ToolError(str(err)) from None


def save_maintainability_prediction(
    ctx: Context,
    name: _MaintainabilityName,
    lines: _MaintainabilityLines,
    unit: _MaintainabilityUnit = "hours",
    failure_rate_unit: _MaintainabilityRateUnit = "per_million_hours",
    percentile: _MaintainabilityPercentile = 0.95,
    mtbf: _MaintainabilityMtbf = None,
    product_id: _MaintainabilityProduct = None,
    product_name: Annotated[Optional[str], Field(max_length=200)] = None,
) -> dict[str, Any]:
    """Save a maintainability prediction (the arguments of analyse maintainability, plus its name): its results
    are computed here from the lines and kept with them. Returns its id, url and the results."""
    user, db = _auth._caller(ctx), _db()
    inputs = _maintainability_inputs(lines, unit, failure_rate_unit, percentile, mtbf, product_id, product_name)
    _cap(db, user, maintainability_service.COLLECTION, "maintainability predictions")
    doc = _maintainability_call(maintainability_service.save_prediction, db, name, inputs, user["uid"],
                                _maintainability_rates(db, user["uid"], inputs))
    return {"saved": True, "prediction_id": doc.id, **_maintainability_brief(doc), "results": doc.results}


def update_maintainability_prediction(
    ctx: Context,
    prediction_id: _MaintainabilityId,
    name: Annotated[Optional[str], Field(min_length=1, max_length=200, description="A new name.")] = None,
    lines: Annotated[Optional[list[MaintainabilityLine]], Field(
        min_length=1, max_length=maintainability_service.MAX_LINES,
        description="New lines: the whole parts list again (the results are recomputed).")] = None,
    unit: _MaintainabilityUnit = "hours",
    failure_rate_unit: _MaintainabilityRateUnit = "per_million_hours",
    percentile: _MaintainabilityPercentile = 0.95,
    mtbf: _MaintainabilityMtbf = None,
    product_id: _MaintainabilityProduct = None,
    product_name: Annotated[Optional[str], Field(max_length=200)] = None,
) -> dict[str, Any]:
    """Rename one of the user's own maintainability predictions, or give it new lines (with the other arguments
    of analyse maintainability; the results are recomputed). Never a sample."""
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    doc = maintainability_service.get_prediction(db, prediction_id, _auth._owners(uid))
    if doc is not None and samples_service.is_sample(doc.owner_id):
        raise ToolError(f"“{doc.name}” is a shared sample prediction, not yours — save your own with change "
                        "maintainability_save.")
    inputs = None
    if lines is not None:
        inputs = _maintainability_inputs(lines, unit, failure_rate_unit, percentile, mtbf, product_id, product_name)
    doc = _maintainability_call(maintainability_service.update_prediction, db, prediction_id, uid, name=name,
                                inputs=inputs, prediction=_maintainability_rates(db, uid, inputs) if inputs else None)
    return {"saved": True, "prediction_id": doc.id, **_maintainability_brief(doc), "results": doc.results}


def delete_maintainability_prediction(ctx: Context, prediction_id: _MaintainabilityId) -> dict[str, Any]:
    """Permanently delete one of the user's own maintainability predictions. Never a sample. Only on the user's
    explicit request, confirmed by name."""
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    doc = maintainability_service.get_prediction(db, prediction_id, _auth._owners(uid))
    if doc is not None and samples_service.is_sample(doc.owner_id):
        raise _sample_refusal("maintainability prediction", doc.name)
    _maintainability_call(maintainability_service.delete_prediction, db, prediction_id, uid)
    return {"deleted": True, "prediction_id": prediction_id}


def get_maintainability_prediction(ctx: Context, prediction_id: _MaintainabilityId) -> dict[str, Any]:
    """One saved maintainability prediction in full: its lines and the results (Mct, M_max, availability, the
    Pareto, the roll-up by assembly)."""
    user, db = _auth._caller(ctx), _db()
    doc = maintainability_service.get_prediction(db, prediction_id, _auth._owners(user["uid"]))
    if doc is None:
        raise ToolError("Prediction not found.")
    return {**_maintainability_brief(doc), "inputs": doc.inputs, "results": doc.results}


def list_maintainability_predictions(ctx: Context) -> dict[str, Any]:
    """Saved maintainability predictions (the samples included): id, name, product, Mct, M_max, availability."""
    user, db = _auth._caller(ctx), _db()
    rows = maintainability_service.list_predictions(db, _auth._owners(user["uid"]))
    return {"predictions": [_maintainability_brief(d) for d in rows]}
