"""Condition and life (joint) models: fitting, saving and predicting from readings.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
from typing import Annotated, Any, Literal, Optional

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend import joint as joint_fit
from backend.fitting import FitError
from backend.services import joint as joint_service
from backend.services import datasets as datasets_service
from backend.services import models as models_service
from backend.services import rbd_jobs as rbd_jobs_service

from backend.mcp.context import _db, _finite, _url
from backend.mcp.plans import _cap

from backend.mcp.actions._shared import _await_job, _job_pending
from backend.mcp.actions.fitting import _FitCensorCol, _FitInvert, _FitUnit, _reading_unit
from backend.mcp import auth as _auth


# ---------------------------------------------------------------------------
# Condition and life: joint models of a marker's readings and units' lives
# ---------------------------------------------------------------------------

_JointDataset = Annotated[Optional[str], Field(description=(
    "The dataset (list kind datasets): its life data, one row per unit (id, age since new at failure or when last "
    "seen running, censoring flag, covariates), with its measurements (one row per reading: unit id, age, value; "
    "change dataset_add_measurements), or one table holding both."))]
_JointCol = Annotated[Optional[str], Field(description="A column of the life data (reading_* columns: of the "
                                                       "measurements).")]
_JointCovs = Annotated[Optional[list[str]], Field(description=(
    "Numeric lifetimes columns. hazard_covariates change the failure rate at a given reading; path_covariates "
    "change how the reading drifts. A covariate may be in both."))]
_JointPath = Annotated[Literal[tuple(joint_fit.PATHS)], Field(description=(
    "The reading's path with age: " + "; ".join(f"{k} ({v[2]})" for k, v in joint_fit.PATHS.items())))]
_JointLink = Annotated[Literal[tuple(joint_fit.LINKS)], Field(description=(
    "What of the reading the risk follows: value (its level), slope (its rate of change; linear, exponential or "
    "quadratic path), value_slope (both) or cumulative (its total so far: the area under its path since new)."))]
_JointExposure = Annotated[Optional[float], Field(description=(
    "link cumulative only: count the exposure above this reading level (it is taken off every reading, at the "
    "fit and in predictions), e.g. hours above a temperature limit. Leave out to count from 0."))]
_JointLate = Annotated[bool, Field(description=(
    "Fit without the readings taken after their unit's own age, which are refused otherwise; the notes name them."))]
_JOINT_WAIT_S = 25.0


def _joint_body(name, dataset_id, unit_id_column, age_column, censor_column,
                reading_unit_column, reading_age_column, reading_value_column, age_right_column,
                entry_age_column, hazard_covariates, path_covariates, path_model, unit, marker, marker_unit,
                c_invert, link="value", exposure_above=None, leave_out_late=False) -> dict:
    hazard = list(hazard_covariates or [])
    path = list(path_covariates or [])
    covariates = list(dict.fromkeys(hazard + path))
    mapping = {"id": unit_id_column, "c": censor_column, "tl": entry_age_column}
    if age_right_column:
        mapping.update(xl=age_column, xr=age_right_column)
    else:
        mapping["x"] = age_column
    return {
        "name": name, "dataset_id": dataset_id,
        "mapping": mapping,
        "readings_mapping": {"id": reading_unit_column or unit_id_column, "age": reading_age_column,
                             "value": reading_value_column},
        "covariates": covariates,
        "hazard_covariates": hazard if covariates else None,
        "path_covariates": path if covariates else None,
        "path_model": path_model, "link": link or "value", "exposure_above": exposure_above,
        "unit": unit or "", "marker": marker or reading_value_column,
        "marker_unit": marker_unit or "", "c_invert": c_invert, "leave_out_late": leave_out_late,
    }


def _joint_report(r: dict, top: int = 10) -> dict:
    """A fitted joint model's results for an agent: the parameters with 90%
    intervals, the hazard ratios said plainly, and the riskiest running
    units (no mean life: it can be infinite)."""
    h = r.get("horizons") or {}
    risk = []
    for u in (r.get("risk") or [])[:top]:
        risk.append({
            "unit_id": u.get("id"), "age": u.get("age"),
            "risk": dict(zip(h.get("labels") or [], u.get("risk") or [])),
            # 90% one-sided: the chance of failing is at most this.
            **({"risk_upper_90": dict(zip(h.get("labels") or [], u["risk_upper"]))} if u.get("risk_upper") else {}),
            "median_remaining_life": u.get("median_remaining") if u.get("median_reached") else "not reached",
            **({"median_remaining_life_lower_90": u["median_lower"]} if u.get("median_lower") is not None else {}),
        })
    return {
        "fit_ok": r.get("fit_ok"), "maximum": r.get("maximum"), "unit": r.get("unit"),
        "marker": r.get("marker"), "path_model": r.get("path_label"), "path_formula": r.get("path_formula"),
        "link": r.get("link") or "value",
        **({"exposure_above": r["exposure_above"]} if r.get("exposure_above") is not None else {}),
        "counts": {k: r.get(k) for k in ("n_items", "n_events", "n_readings", "n_running")},
        "parameters": [{k: p.get(k) for k in ("part", "name", "value", "lower", "upper")} for p in r.get("params") or []],
        "hazard_ratios": [{k: h_.get(k) for k in ("name", "hr", "lower", "upper", "text")}
                          for h_ in r.get("hazard_ratios") or []],
        "risk_horizons": h.get("labels"),
        "riskiest_running_units": risk,
        "notes": r.get("notes") or [],
        "confidence": r.get("confidence"),
    }


def _joint_fit(ctx: Context, body: dict, save: bool) -> dict:
    user, db = _auth._caller(ctx), _db()
    if not body.get("unit") and body.get("dataset_id"):
        # No unit named: the dataset's reading gives its ages' unit.
        dataset = datasets_service.get_dataset(db, body["dataset_id"], user["uid"])
        mapping = body.get("mapping") or {}
        body = {**body, "unit": _reading_unit(db, dataset, user["uid"], mapping.get("x") or mapping.get("xl"))}
    if save:
        _cap(db, user, "models", "models")
    status, payload = joint_service.start_fit(db, uid=user["uid"], owners=user["uid"], body=body, save=save,
                                              owner_id=user["uid"])
    if status == 503:
        raise ToolError(payload.get("detail") or rbd_jobs_service.QUEUE_UNAVAILABLE)
    if status == 202:
        job_id = payload["job"]["job_id"]
        job = _await_job(db, job_id, _mcp_server()._JOINT_WAIT_S)
        if job is not None and job.get("status") == "failed":
            raise ToolError(job.get("error") or rbd_jobs_service.FAILED_ERROR)
        if job is None or job.get("status") != "done":
            return {"job": {**_job_pending(db, job or {"_id": job_id}),
                            "note": "The fit is running on Reliafy's calculation service (8-40 s for a fleet). "
                                    "Call get kind job with this job_id in a few seconds for it."}}
        job = rbd_jobs_service.get(db, job_id) or job
        payload = joint_service.job_result(job)
    return _joint_answer(payload.get("model_id"), payload.get("results") or {})


def _joint_answer(model_id, results: dict) -> dict:
    out = _joint_report(results)
    if model_id:
        out = {"model_id": model_id, "url": _url(f"/models/joint/{model_id}"), **out}
    return out


def fit_joint(
    ctx: Context,
    dataset_id: _JointDataset = None,
    unit_id_column: _JointCol = None,
    age_column: _JointCol = None,
    censor_column: _FitCensorCol = None,
    reading_age_column: _JointCol = None,
    reading_value_column: _JointCol = None,
    reading_unit_column: _JointCol = None,
    age_right_column: _JointCol = None,
    entry_age_column: _JointCol = None,
    hazard_covariates: _JointCovs = None,
    path_covariates: _JointCovs = None,
    path_model: _JointPath = "linear",
    link: _JointLink = "value",
    exposure_above: _JointExposure = None,
    unit: _FitUnit = None,
    marker: Annotated[Optional[str], Field(description="What the readings are, e.g. 'vibration'.")] = None,
    marker_unit: Annotated[Optional[str], Field(description="The readings' unit, e.g. 'mm/s'.")] = None,
    c_invert: _FitInvert = False,
    leave_out_late: _JointLate = False,
) -> dict[str, Any]:
    """Fit a condition and life (joint) model: how a reading drifts with age and how it raises the failure rate,
    from one dataset of life data with measurements; reports parameters with 90% CIs, hazard ratios and the riskiest
    running units. Pro; saves nothing (change model_fit_joint keeps it). guide topic life_data."""
    _joint_needs(dataset_id, unit_id_column, age_column, censor_column, reading_age_column, reading_value_column)
    body = _joint_body(None, dataset_id, unit_id_column, age_column, censor_column,
                       reading_unit_column, reading_age_column, reading_value_column, age_right_column,
                       entry_age_column, hazard_covariates, path_covariates, path_model, unit, marker,
                       marker_unit, c_invert, link, exposure_above, leave_out_late)
    return _joint_fit(ctx, body, save=False)


def _joint_needs(dataset_id, unit_id_column, age_column, censor_column, reading_age_column, reading_value_column):
    for arg, value in (("dataset_id", dataset_id), ("unit_id_column", unit_id_column), ("age_column", age_column),
                       ("censor_column", censor_column), ("reading_age_column", reading_age_column),
                       ("reading_value_column", reading_value_column)):
        if not value:
            raise ToolError(f"fit_joint needs {arg}.")


def fit_joint_model(
    ctx: Context,
    name: Annotated[str, Field(min_length=1, description="Name for the saved model.")],
    dataset_id: _JointDataset = None,
    unit_id_column: _JointCol = None,
    age_column: _JointCol = None,
    censor_column: _FitCensorCol = None,
    reading_age_column: _JointCol = None,
    reading_value_column: _JointCol = None,
    reading_unit_column: _JointCol = None,
    age_right_column: _JointCol = None,
    entry_age_column: _JointCol = None,
    hazard_covariates: _JointCovs = None,
    path_covariates: _JointCovs = None,
    path_model: _JointPath = "linear",
    link: _JointLink = "value",
    exposure_above: _JointExposure = None,
    unit: _FitUnit = None,
    marker: Annotated[Optional[str], Field(description="What the readings are, e.g. 'vibration'.")] = None,
    marker_unit: Annotated[Optional[str], Field(description="The readings' unit, e.g. 'mm/s'.")] = None,
    c_invert: _FitInvert = False,
    leave_out_late: _JointLate = False,
) -> dict[str, Any]:
    """Fit and save a condition and life (joint) model, as analyse fit_joint does, for
    analyse predict_joint and RBD blocks. Pro."""
    _joint_needs(dataset_id, unit_id_column, age_column, censor_column, reading_age_column, reading_value_column)
    body = _joint_body(name, dataset_id, unit_id_column, age_column, censor_column,
                       reading_unit_column, reading_age_column, reading_value_column, age_right_column,
                       entry_age_column, hazard_covariates, path_covariates, path_model, unit, marker,
                       marker_unit, c_invert, link, exposure_above, leave_out_late)
    return _joint_fit(ctx, body, save=True)


def _joint_model(db, model_id: str, owners):
    m = models_service.get_model(db, model_id, owners)
    if m is None or m.kind != joint_service.KIND:
        raise ToolError("Not a condition-based (joint) model: list kind models with model_type joint.")
    return m


def predict_joint(
    ctx: Context,
    model_id: Annotated[str, Field(description="A saved joint model id (list kind models).")],
    unit_id: Annotated[Optional[str], Field(description="One of the model's running units.")] = None,
    age_now: Annotated[Optional[float], Field(description=(
        "Instead of unit_id: the unit's age now, since new, at or after its last reading."))] = None,
    readings: Annotated[Optional[list[list[float]]], Field(max_length=2000, description=(
        "Instead of unit_id: the unit's readings so far, [[age, value], ...]."))] = None,
    unit_covariates: Annotated[Optional[dict[str, float]], Field(description=(
        "Instead of unit_id: the unit's covariates, {name: value}."))] = None,
) -> dict[str, Any]:
    """A unit's updating risk from a saved joint model: survival over the model's horizons (survival_lower: 90% one-sided), and
    median remaining life ('not reached' when it never falls to a half — never a mean)."""
    user, db = _auth._caller(ctx), _db()
    m = _joint_model(db, model_id, _auth._owners(user["uid"]))
    try:
        if unit_id:
            if age_now is not None or readings or unit_covariates:
                raise ToolError("Give unit_id, or age_now with readings and unit_covariates, not both.")
            v = joint_service.unit_view(m, unit_id)
        else:
            if age_now is None:
                raise ToolError("predict_joint needs unit_id, or age_now (with readings and unit_covariates).")
            v = joint_service.predict(m, {"age": age_now, "markers": readings or [],
                                          "covariates": unit_covariates or {}})
    except FitError as exc:
        raise ToolError(str(exc)) from None
    h = v.get("horizons") or {}
    pred = v.get("prediction") or {}
    x = pred.get("x") or []
    band = {}
    if pred.get("sf_lower") and x:
        import numpy as np

        targets = [v["age"] + t for t in h.get("values") or []]
        band = {label: [float(np.interp(t, x, pred["sf_lower"])), float(np.interp(t, x, pred["sf_upper"]))]
                for label, t in zip(h.get("labels") or [], targets) if t <= x[-1]}
    rl = pred.get("remaining_life") or {}
    return {
        "model_id": m.id, "url": _url(f"/models/joint/{m.id}"), "unit_id": v.get("unit_id"),
        "unit": (m.results or {}).get("unit"), "age_now": v.get("age"), "covariates": v.get("covariates"),
        "n_readings": len(v.get("markers") or []),
        "survival": dict(zip(h.get("labels") or [], v.get("survival") or [])),
        # The bound to quote on a chance of surviving (the app's rule): 90% one-sided lower, the horizon's
        # risk_upper turned round; survival_ci is the plotted band's two-sided 90% interval.
        "survival_lower": ({label: _finite(1.0 - u) for label, u in zip(h.get("labels") or [], v["risk_upper"])
                            if u is not None} if v.get("risk_upper") else None),
        "survival_lower_level": 0.9 if v.get("risk_upper") else None,
        "survival_ci": band or None,
        "survival_ci_level": 0.9 if band else None,
        "median_remaining_life": v.get("median_remaining") if v.get("median_reached") else "not reached",
        "remaining_life_quantiles": {f"p{int(round(p * 100))}": (life if life is not None else "not reached")
                                     for p, life in zip(rl.get("p") or [], rl.get("life") or [])},
        "marker_now": v.get("marker_now"),
    }


def _joint_brief(m) -> dict:
    r = m.results or {}
    return {"id": m.id, "name": m.name, "model_type": "joint", "distribution": r.get("distribution"),
            "marker": r.get("marker"), "unit": r.get("unit"), "covariates": r.get("covariates") or [],
            "n_running": r.get("n_running"), "running_units": list(((m.serialized or {}).get("units") or {}))[:50],
            "url": _url(f"/models/joint/{m.id}")}


def _mcp_server():
    """``backend.mcp_server``, read when called: tests replace some of its names
    (PRO_ONLY_TOOLS, BEARER_RESOLVERS, _JOINT_WAIT_S). It imports this package, so
    it can't be imported at the top."""
    from backend import mcp_server

    return mcp_server
