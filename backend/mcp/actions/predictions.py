"""Reliability prediction: a parts count.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
from typing import Annotated, Any, Optional, Union

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field

from backend.services import access as access_service
from backend.services import reliability_prediction as prediction_service
from backend.services import samples as samples_service

from backend.mcp.context import _db, _reader, _url
from backend.mcp.plans import _cap

from backend.mcp.actions.deletes import _sample_refusal
from backend.mcp.actions.workspace import _NewName
from backend.mcp import auth as _auth


# ---- Reliability prediction: a parts count (backend/services/reliability_prediction) ---------


class PredictionLine(BaseModel):
    """One line of a parts list."""
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=prediction_service.NAME_LENGTH, description="The part, as the parts list names it.")
    record_id: Optional[str] = Field(None, max_length=prediction_service.NAME_LENGTH, description=(
        "Its handbook part type: a library record id (list kind library, source mil-hdbk-217f-n2 for electronic "
        "parts, e.g. query 'capacitor ceramic', 'motor'; source nswc-11 for mechanical parts: bearings, seals, "
        "pumps...). Omit for a part the handbook has no type for: it's listed and left out of the total."))
    conditions: Optional[dict[str, Any]] = Field(None, description=(
        "With an nswc-11 record_id: its inputs by key (get kind library_record lists them with units, defaults "
        "and limits). Missing ones take the handbook's default; a line still missing one is listed and left out "
        "of the total with what it needs. Ask the user; never guess."))
    covariates: Optional[dict[str, Any]] = Field(None, description=(
        "The line's covariates by key (get kind library_record lists them): a MIL-HDBK-217F part's environment "
        "(this line's own, over the prediction's) and quality (its grade); an nswc-11 part's conditions and "
        "cycles_per_hour. Never guess one: ask the user."))
    cycles_per_hour: Optional[float] = Field(None, gt=0, le=prediction_service.MAX_CYCLES_PER_HOUR, description=(
        "With an nswc-11 record whose rate is per million cycles or operations: how many it makes an hour."))
    quantity: float = Field(1, gt=0, le=prediction_service.MAX_QUANTITY, description="How many in the system.")
    quality_factor: Optional[float] = Field(None, gt=0, description=(
        "πQ for this line (default: the record's prediction.quality_factor_default, else 1). The record's "
        "prediction.quality_factor_range is the handbook's range; "
        "outside it the result warns."))
    assembly: Optional[Union[str, list[str]]] = Field(None, description=(
        "The sub-assembly it's in: a name, a path such as 'Power › BMS board', or a list of names. The result "
        "gives the rate per assembly too."))
    reference: Optional[str] = Field(None, max_length=prediction_service.TEXT_LENGTH,
                                     description="A part number or reference designator.")
    rate_per_million_hours: Optional[float] = Field(None, gt=0, le=prediction_service.MAX_USER_RATE, description=(
        "Instead of record_id, for a part the handbook has no type for (it has no batteries): a failure rate per "
        "part, per million hours, that the user gives. Shown as user-given. Never invent one."))
    excluded: Optional[bool] = Field(None, description=(
        "True for a part that isn't electronic (airframe, propeller): left out of the total, and the result "
        "names it."))


_Environment = Annotated[Optional[str], Field(None, max_length=8, description=(
    "Where the equipment works, one handbook symbol for the whole prediction: GB ground benign, GF ground fixed "
    "(the default), GM ground mobile, NS naval sheltered, NU naval unsheltered, AIC / AIF airborne inhabited "
    "cargo / fighter, AUC / AUF airborne uninhabited, ARW rotary wing, SF space, MF / ML missile flight / launch, "
    "CL cannon launch. Ask the user; never guess."))]
_MissionTime = Annotated[Optional[float], Field(None, gt=0, le=prediction_service.MAX_MISSION_HOURS, description=(
    "The mission time in hours that R(t) is given at (default 1,000)."))]
_Lines = Annotated[Optional[list[PredictionLine]], Field(None, max_length=prediction_service.MAX_LINES, description=(
    "The parts list, one line per part type in each place. Give this, product_id, or both (then these lines "
    "replace the product's, which keeps the product as the prediction's source)."))]
_ProductId = Annotated[Optional[str], Field(None, max_length=64, description=(
    "Reliafy Maintenance users: a product (maintenance list.products). Its part's bill of materials becomes the "
    "lines, each lowest-level part under its assemblies, with no part types yet: the answer lists them to "
    "assign, then call again with lines."))]
_PredictionId = Annotated[str, Field(max_length=64, description="A prediction id (list kind predictions).")]
_PredictionNotes = Annotated[Optional[str], Field(None, max_length=2000, description="Notes kept with the prediction.")]


def _prediction_url(prediction_id: str) -> str:
    return _url(f"/predictions/{prediction_id}")


def _product_lines(db, user: dict, product_id: str) -> dict:
    """A product's parts list as lines, for a Reliafy Maintenance user."""
    from backend.maintenance.access import allowed
    from backend.maintenance.service import Invalid, Maintenance, NotFound
    from backend.maintenance.runtime import get_store
    from backend.services import time_zones

    if not allowed(user):
        raise ToolError("product_id: products aren't available on your account (Reliafy Maintenance). Give lines.")
    m = Maintenance(get_store(), user["uid"], user["uid"], time_zone=time_zones.of_owner(db, user["uid"]))
    try:
        return prediction_service.lines_from_product(m, product_id)
    except NotFound:
        raise ToolError("Product not found (maintenance list.products lists them).") from None
    except Invalid as err:
        raise ToolError(str(err)) from None


def _prediction_inputs(db, user: dict, lines, product_id, environment, mission_time, notes=None,
                       base: dict | None = None) -> tuple[dict, dict | None]:
    """A prediction's inputs from a call's arguments over ``base`` (a saved
    prediction's, for an update): (inputs, the product read, if any)."""
    inputs = dict(base or {})
    product = None
    if product_id:
        product = _product_lines(db, user, product_id)
        inputs["product"] = product["product"]
        if lines is None:
            inputs["lines"] = product["lines"]
    if lines is not None:
        inputs["lines"] = [ln.model_dump() for ln in lines]
    if environment is not None:
        inputs["environment"] = environment
    if mission_time is not None:
        inputs["mission_time"] = mission_time
    if notes is not None:
        inputs["notes"] = notes
    if not inputs.get("lines"):
        raise ToolError("Give lines (the parts list) or product_id (a product whose parts list to use).")
    return inputs, product


def _prediction_result(doc) -> dict:
    r = doc.results or {}
    return {"prediction_id": doc.id, "name": doc.name, "url": _prediction_url(doc.id),
            "headline": prediction_service.headline(doc),
            "failure_rate_per_million_hours": r.get("failure_rate_per_million_hours"),
            "failure_rate_per_hour": r.get("failure_rate_per_hour"), "mtbf_hours": r.get("mtbf_hours"),
            "mission_time_hours": r.get("mission_time_hours"),
            "reliability_at_mission": r.get("reliability_at_mission"), "warnings": r.get("warnings") or []}


def predict_parts_count(
    ctx: Context,
    lines: _Lines = None,
    product_id: _ProductId = None,
    environment: _Environment = None,
    mission_time: _MissionTime = None,
) -> dict[str, Any]:
    """A reliability prediction by parts count: each line's failure rate is the handbook's base rate λb (its
    library record) × πE for the environment × πQ (per line, 1 unless given) × quantity; the system is the
    sum (every part in series), with MTBF, R(t) at the mission time, the rate per assembly and a Pareto by
    line and by part category. Says which handbook factors aren't applied. Exact and free; saves nothing."""
    user, db = _auth._caller(ctx), _db()
    inputs, product = _prediction_inputs(db, user, lines, product_id, environment, mission_time)
    out = prediction_service.compute(inputs["lines"], inputs.get("environment") or prediction_service.DEFAULT_ENVIRONMENT,
                                     inputs.get("mission_time") or prediction_service.DEFAULT_MISSION_HOURS)
    if product:
        out["product"] = product["product"]
        out["warnings"] = [*product["warnings"], *out["warnings"]]
        if lines is None:
            out["lines_to_assign"] = product["lines"]
            out["warnings"].append("These are the product's parts with no part types yet: search the library for "
                                   "each (list kind library, source mil-hdbk-217f-n2) and call again with lines.")
    return out


def list_reliability_predictions(ctx: Context) -> dict[str, Any]:
    """Saved reliability predictions (parts counts): name, environment, lines, failure rate and MTBF."""
    user, db = _auth._caller(ctx), _db()
    return {"predictions": [
        {**prediction_service.brief(d), "is_sample": samples_service.is_sample(d.owner_id),
         "url": _prediction_url(d.id)}
        for d in prediction_service.list_predictions(db, _auth._owners(user["uid"]))]}


def _get_prediction(db, uid: str, prediction_id: str):
    doc = prediction_service.get_prediction(db, prediction_id, _auth._owners(uid))
    if doc is None:
        raise ToolError("Prediction not found.")
    return doc


def get_reliability_prediction(ctx: Context, prediction_id: _PredictionId) -> dict[str, Any]:
    """A saved reliability prediction in full: its parts list and conditions (inputs) and the results
    computed when it was saved (lines, assemblies, Pareto, the factors applied and not)."""
    user, db = _auth._caller(ctx), _db()
    doc = _get_prediction(db, user["uid"], prediction_id)
    return {**prediction_service.brief(doc), "is_sample": samples_service.is_sample(doc.owner_id),
            "url": _prediction_url(doc.id), "inputs": doc.inputs, "results": doc.results}


def save_reliability_prediction(
    ctx: Context,
    name: Annotated[str, Field(max_length=prediction_service.NAME_LENGTH, description="The prediction's name.")],
    lines: _Lines = None,
    product_id: _ProductId = None,
    environment: _Environment = None,
    mission_time: _MissionTime = None,
    notes: _PredictionNotes = None,
) -> dict[str, Any]:
    """Save a reliability prediction (the parts count of analyse prediction) with its parts list,
    environment and mission time; the results are computed on save and kept as they were."""
    user, db = _auth._caller(ctx), _db()
    inputs, _ = _prediction_inputs(db, user, lines, product_id, environment, mission_time, notes)
    _cap(db, user, prediction_service.COLLECTION, "reliability predictions")
    doc = prediction_service.save_prediction(db, name, inputs, user["uid"])
    access_service.stamp_editor(db, prediction_service.COLLECTION, doc.id, _reader(user))
    return {"saved": True, **_prediction_result(doc)}


def update_reliability_prediction(
    ctx: Context,
    prediction_id: _PredictionId,
    name: _NewName = None,
    lines: _Lines = None,
    product_id: _ProductId = None,
    environment: _Environment = None,
    mission_time: _MissionTime = None,
    notes: _PredictionNotes = None,
) -> dict[str, Any]:
    """Rename one of the user's own predictions, or change its parts list, environment, mission time or notes
    (the results are computed again). Never a sample."""
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    doc = _get_prediction(db, uid, prediction_id)
    if samples_service.is_sample(doc.owner_id):
        raise ToolError(f"“{doc.name}” is a shared sample prediction, not yours — it can't be changed.")
    changes = [k for k, v in (("name", name), ("lines", lines), ("product_id", product_id),
                              ("environment", environment), ("mission_time", mission_time), ("notes", notes))
               if v is not None]
    if not changes:
        raise ToolError("Nothing to change: give a new name, lines, environment, mission_time or notes.")
    if name is not None and not name.strip():
        raise ToolError("The name can't be blank.")
    inputs = None
    if changes != ["name"]:
        inputs, _ = _prediction_inputs(db, user, lines, product_id, environment, mission_time, notes,
                                       base=doc.inputs)
    doc = prediction_service.update_prediction(db, prediction_id, uid, name=name, inputs=inputs)
    access_service.stamp_editor(db, prediction_service.COLLECTION, doc.id, _reader(user))
    return {"updated": changes, **_prediction_result(doc)}


def delete_reliability_prediction(ctx: Context, prediction_id: _PredictionId) -> dict[str, Any]:
    """Permanently delete one of the user's own predictions. Only on the user's explicit request, confirmed
    by name."""
    user, db = _auth._caller(ctx), _db()
    doc = _get_prediction(db, user["uid"], prediction_id)
    if samples_service.is_sample(doc.owner_id):
        raise _sample_refusal("prediction", doc.name)
    prediction_service.delete_prediction(db, doc.id, user["uid"])
    return {"deleted": True, "prediction_id": doc.id, "name": doc.name}
