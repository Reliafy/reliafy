"""change model_save: saving a model from parameters fitted elsewhere.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
from typing import Annotated, Any, Optional, Union

import numpy as np
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend.optional import noted
from backend import degradation as degradation_fit
from backend import fitting
from backend import two_clocks
from backend import recurrent as recurrent_fit
from backend.fitting import FitError
from backend.services import access as access_service
from backend.services import datasets as datasets_service
from backend.services import models as models_service
from backend.services import recurrent as recurrent_service

from backend.mcp.context import _db, _reader, _url
from backend.mcp.plans import _cap

from backend.mcp.actions._shared import Param, _plain_params
from backend.mcp.actions.degradation import _degradation_brief, _degradation_report
from backend.mcp.actions.fitting import _FitUnit
from backend.mcp.actions.model_summaries import _recurrent_brief
from backend.mcp import auth as _auth


_EXTRA_PARAMS = ("gamma", "p", "f0")  # offset, limited failure population, zero-inflation


def _param_list(params) -> list[Param]:
    """model_save's params as [{name, value}], from that or a plain {name: value} object (DSC-J03)."""
    if isinstance(params, dict):
        params = [Param(name=str(k), value=v) for k, v in params.items()]
    if not params:
        raise ToolError("params needs at least one parameter, e.g. {alpha: 5000, beta: 2}.")
    return params


def _given_params(params) -> dict:
    given: dict[str, float] = {}
    for p in params:
        key = p.name.strip()
        if key in given:
            raise ToolError(f"Parameter '{key}' is given twice.")
        if not np.isfinite(p.value):
            raise ToolError(f"Parameter '{key}' must be a finite number.")
        given[key] = float(p.value)
    return given


def _save_special(user, db, name, distribution, params, unit, dataset_id, notes, second_clock_unit, usage_rate,
                  threshold, y0, measurement_unit, horizon) -> Optional[dict]:
    """model_save for the kinds that aren't one distribution: on two clocks, a wear process and a
    repairable growth model, each saved as the app saves its fitted twin. None for a plain one."""
    from backend.services import degradation as degradation_service

    uid = user["uid"]
    proc = degradation_fit.PROCESS_PATHS.get(distribution)
    kind = ("two_clock" if two_clocks.is_two_clock(distribution) else "process" if proc
            else "recurrent" if distribution in recurrent_fit.FROM_PARAMS_MODELS else None)
    if kind is None:
        return None
    allowed = {"two_clock": {"second_clock_unit", "usage_rate"}, "process": {"threshold", "y0", "measurement_unit"},
               "recurrent": {"horizon"}}[kind]
    stray = [k for k, v in (("second_clock_unit", second_clock_unit), ("usage_rate", usage_rate),
                            ("threshold", threshold), ("y0", y0), ("measurement_unit", measurement_unit),
                            ("horizon", horizon)) if v not in (None, "") and k not in allowed]
    if stray:
        raise ToolError(f"{distribution} doesn't take {', '.join(stray)}.")
    if dataset_id and kind != "two_clock":
        raise ToolError("dataset_id is kept on a non-repairable or two-clock model only.")
    if dataset_id and datasets_service.get_dataset(db, dataset_id, uid) is None:
        raise ToolError("Dataset not found.")
    given = _given_params(params)
    try:
        if kind == "two_clock":
            _cap(db, user, "models", "models")
            m = models_service.save_two_clock_from_params(db, uid, name, distribution, given, unit,
                                                          second_clock_unit, usage_rate, notes)
            if dataset_id:
                db.models.update_one({"_id": m.id}, {"$set": {"spec.source_dataset_id": dataset_id}})
            access_service.stamp_editor(db, "models", m.id, _reader(user))
            r = m.results or {}
            return {"saved": True, "model_id": m.id, "name": m.name, "kind": "two_clock",
                    "distribution_id": distribution, "params": {p["name"]: p["value"] for p in r.get("params") or []},
                    "unit": r.get("unit", ""), "second_clock_unit": r.get("second_unit"),
                    "usage_rate": r.get("default_rate"), "answer": r.get("headline"),
                    "url": _url(f"/models/m/{m.id}")}
        if kind == "process":
            if threshold is None:
                raise ToolError(f"{distribution} needs threshold: the wear limit.")
            _cap(db, user, "degradation_models", "degradation models")
            doc = degradation_service.save_process_from_params(db, name, proc, given, threshold, uid, y0=y0,
                                                               unit=unit or "", measurement_unit=measurement_unit or "",
                                                               notes=notes)
            access_service.stamp_editor(db, "degradation_models", doc.id, _reader(user))
            return {"saved": True, "model_id": doc.id, **_degradation_brief(doc),
                    **_degradation_report(doc.results or {})}
        if horizon is None:
            raise ToolError(f"{distribution} needs horizon: the time its curve runs to.")
        if set(given) != {"alpha", "beta"}:
            raise ToolError(f"{distribution} takes alpha (scale) and beta (shape).")
        _cap(db, user, "models", "models")
        doc = recurrent_service.save_from_params(db, name, distribution,
                                                 [{"name": n, "value": given[n]} for n in ("alpha", "beta")],
                                                 horizon, unit or "", uid)
        access_service.stamp_editor(db, "recurrent_models", doc.id, _reader(user))
        r = doc.results or {}
        return {"saved": True, "model_id": doc.id, **_recurrent_brief(doc), "params": r.get("params"),
                "rocof": r.get("rocof"), "mtbf": r.get("mtbf"), "horizon": r.get("horizon")}
    except FitError as exc:
        raise ToolError(str(exc)) from None


def save_model(
    ctx: Context,
    name: Annotated[str, Field(min_length=1, description="Name for the saved model.")],
    distribution: Annotated[str, Field(description=(
        "Distribution id: weibull, exponential, normal, lognormal, gamma, loglogistic, expo_weibull, "
        "gumbel, gumbel_lev, logistic, rayleigh (SurPyval class names such as 'Weibull' work too). Also: "
        "weibull_two_clock / lognormal_two_clock / exponential_two_clock (life on two clocks), gamma_process / "
        "wiener_process (wear to a limit; needs threshold), crow_amsaa / duane (repairable; needs horizon)."))],
    params: Annotated[Union[list[Param], dict[str, float], None], Field(description=(
        "Every fitted parameter by SurPyval name, as {alpha: 5000, beta: 2} or [{name, value}]: weibull "
        "[alpha (scale), beta (shape)], exponential "
        "[failure_rate], normal/lognormal [mu, sigma], gamma [alpha, beta], expo_weibull [alpha, beta, mu]. "
        "Optional extras from a SurPyval fit: gamma (offset / failure-free life), p (limited failure "
        "population), f0 (zero-inflation). *_two_clock: the distribution's plus k (one second-clock unit is "
        "worth k first-clock units: age = hours + k x starts). gamma_process [alpha (shape per unit time), "
        "beta (rate per unit wear)], wiener_process [mu, sigma]. crow_amsaa/duane [alpha (scale), beta (shape)]."))] = None,
    failures: Annotated[Optional[int], Field(ge=1, description=(
        "exponential, in place of params: a constant rate known as this many failures in total_time. Its bounds are "
        "exact (chi-square)."))] = None,
    total_time: Annotated[Optional[float], Field(gt=0, description=(
        "With failures: the running time of every unit added up, in unit."))] = None,
    stopped_at_failure: Annotated[bool, Field(description=(
        "With failures: the test stopped at the last failure (default: watched for a set time)."))] = False,
    unit: _FitUnit = None,
    dataset_id: Annotated[Optional[str], Field(description=(
        "Optional: the saved dataset (list kind datasets / change dataset_upload) the parameters were fitted to, "
        "kept on the model as a reference."))] = None,
    notes: Annotated[Optional[str], Field(max_length=2000, description=(
        "Optional notes kept with the model, e.g. how it was fitted (method, censoring, SurPyval "
        "version)."))] = None,
    second_clock_unit: Annotated[Optional[str], Field(max_length=40, description=(
        "*_two_clock: the second clock's unit (starts, cycles, landings); default starts."))] = None,
    usage_rate: Annotated[Optional[float], Field(ge=0, description=(
        "*_two_clock, optional: the typical second clock per first (0.125 = 1 start every 8 hours)."))] = None,
    threshold: Annotated[Optional[float], Field(description=(
        "*_process: the wear limit (fails on reaching it); below y0 = a falling signal (thickness)."))] = None,
    y0: Annotated[Optional[float], Field(description="*_process: a new part's wear (default 0).")] = None,
    measurement_unit: Annotated[Optional[str], Field(max_length=40, description=(
        "*_process: the wear reading's unit, e.g. mm."))] = None,
    horizon: Annotated[Optional[float], Field(gt=0, description=(
        "crow_amsaa/duane: the time its curve runs to and its rates are given at."))] = None,
) -> dict[str, Any]:
    """Save a model from parameters fitted elsewhere (e.g. locally with SurPyval: surpyval.Weibull.fit(x=times,
    c=censored), then its params), by SurPyval names, in the unit they were fitted in: non-repairable, on two
    clocks, a wear process or a repairable (Crow-AMSAA). It works wherever a fitted model does (missions, RBD
    blocks, positions, forecasts), but without its data it has no confidence bounds (a constant rate from failures
    in a total time has)."""
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    evidence = None
    if failures is not None or total_time is not None:
        if params or failures is None or total_time is None:
            raise ToolError("Give params, or failures and total_time together, not both.")
        if fitting.resolve_distribution_id(distribution) != "exponential":
            raise ToolError("failures and total_time give a constant rate: use distribution exponential.")
        evidence = {"failures": failures, "total_time": total_time, "terminated": "failure" if stopped_at_failure else "time"}
        params = {"failure_rate": failures / total_time}
    params = _param_list(params)
    special = _save_special(user, db, name.strip(), distribution.strip().lower(), params, unit, dataset_id, notes,
                            second_clock_unit, usage_rate, threshold, y0, measurement_unit, horizon)
    if special is not None:
        return special
    stray = [k for k, v in (("second_clock_unit", second_clock_unit), ("usage_rate", usage_rate),
                            ("threshold", threshold), ("y0", y0), ("measurement_unit", measurement_unit),
                            ("horizon", horizon)) if v not in (None, "")]
    if stray:
        raise ToolError(f"{', '.join(stray)} apply to a two-clock, wear-process or repairable distribution only.")
    dist_id = fitting.resolve_distribution_id(distribution)  # FitError -> tool error listing the options
    entry = fitting.DISTRIBUTIONS[dist_id]
    names = list(getattr(entry["dist"], "parameter_names", []) or [])

    given = _given_params(params)
    extras = {k: given.pop(k) for k in _EXTRA_PARAMS if k in given and k not in names}
    unknown, missing = sorted(set(given) - set(names)), [n for n in names if n not in given]
    if unknown or missing:
        problem = "; ".join(filter(None, (
            f"unknown: {', '.join(unknown)}" if unknown else "",
            f"missing: {', '.join(missing)}" if missing else "",
        )))
        raise ToolError(f"{entry['name']} takes the parameters {', '.join(names)} (plus optional extras "
                        f"{', '.join(_EXTRA_PARAMS)}) — {problem}.")
    if "gamma" in extras and not entry.get("offsetable"):
        raise ToolError(f"{entry['name']} doesn't take an offset (gamma) — its support is the whole real line.")

    if dataset_id and datasets_service.get_dataset(db, dataset_id, uid) is None:
        raise ToolError("Dataset not found.")
    _cap(db, user, "models", "models")
    model = models_service.import_model(
        db, uid, name.strip(), distribution=dist_id, unit=unit,
        params=[{"name": n, "value": given[n]} for n in names], extras=extras,
        notes=notes, source_dataset_id=dataset_id or None, evidence=evidence,
    )
    try:
        live = entry["dist"].from_params([given[n] for n in names], **fitting.surpyval_extras(extras))
        metrics = fitting._life_metrics(live)
    except Exception:  # noqa: BLE001 - metrics are a convenience
        noted("mcp.actions.model_save.save_model")
        metrics = None
    r = model.results or {}
    out = {
        "saved": True,
        "model_id": model.id,
        "name": model.name,
        "distribution": r.get("distribution"),
        "distribution_id": dist_id,
        "params": _plain_params(r),
        "unit": r.get("unit", ""),
        "metrics": metrics,
        "url": _url(f"/models/m/{model.id}"),
    }
    if evidence:
        out["params"] = [{**p, "ci": q.get("ci")} for p, q in zip(out["params"], r["params"])]
        out["ci_note"] = r.get("ci_note")
    if r.get("extra_params"):
        out["extra_params"] = r["extra_params"]
    if dataset_id:
        out["dataset_id"] = dataset_id
    return out
