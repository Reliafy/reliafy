"""Reading a life model: reliability at a time with its bounds, a Bayesian update, a check against
a life requirement, a goodness-of-fit test, stress-strength, and the model as Python.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
from typing import Annotated, Any, Literal, Optional

import numpy as np
import pandas as pd
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend import correlated_lives
from backend import fitting
from backend import levels
from backend import life_bounds
from backend import regression_bands
from backend import two_clocks
from backend.fitting import FitError
from backend.errors import client_message, client_reason
from backend.services import alt as alt_service
from backend.services import joint as joint_service
from backend.services import models as models_service
from backend.services import recurrent as recurrent_service
from backend.services import samples as samples_service
from backend.services import rbd_export

from backend.mcp.context import _db, _finite
from backend.mcp.plans import DATA_NOTICE
from backend.mcp.registry import _pointer

from backend.mcp.actions._shared import Param, _sig
from backend.mcp import auth as _auth


# ---- confidence bounds for reliability_at (#134) -------------------------------
# The app's band (POST /api/models/{id}/confidence) is SurPyval's ``model.cb``
# on the live fit — Fisher-matrix (Wald / delta-method) bounds. The same call
# here, but at the requested times themselves rather than on the plot grid, so
# nothing is interpolated. Where there's no covariance to propagate, no bounds:
# never invented ones.

def _cb_pairs(cb) -> list:
    arr = np.asarray(cb, dtype=float).reshape(-1, 2)
    return [[_finite(lo), _finite(hi)] for lo, hi in arr]


def _reliability_bounds(db, m, ts: list[float], owners, ev: dict, confidence: float):
    """``(reliability_bounds, failure_bounds, one_sided, note)`` at ``ts``: the two-sided intervals as
    lists of ``[lower, upper]`` and ``one_sided`` = ``(reliability_lower, failure_upper)``, the bounds to
    quote by the app's rule; all None with the note saying why."""
    level = f"{confidence * 100:g}%"
    results = m.results or {}
    dist_id = results.get("distribution_id") or m.distribution_id
    if dist_id == fitting.MIXTURE_ID:
        return None, None, None, f"No {level} bounds: a mixture fit has no covariance matrix to base them on."
    if m.kind == "nonparametric":
        return None, None, None, (f"No {level} bounds: this is a non-parametric model, whose values here are "
                            "interpolated on its stored curve, so bounds at exactly these times wouldn't match "
                            "them. The app's calculator draws its pointwise band.")
    if (m.spec or {}).get("params_only"):
        return None, None, None, (f"No {level} bounds: this model was saved from parameters alone, without the data "
                            "they were fitted to, so there's no covariance matrix to base them on. Save it "
                            "with its data (or fit it in Reliafy) for bounds.")
    if m.kind not in ("distribution", "discrete", "regression", fitting.more_models.FLEXIBLE_KIND) \
            or ev["method"] != "exact":
        return None, None, None, f"No {level} bounds: confidence bounds aren't available for this {m.kind} model."
    try:
        entry = fitting._MODEL_STORE.get(models_service._live_cache_id(db, m.id, owners))
    except (models_service.ModelNotFound, fitting.ModelNotFound, FitError):
        entry = None
    live = (entry or {}).get("model")
    if live is None:
        return None, None, None, (f"No {level} bounds: the data this model was fitted to is no longer available, "
                            "so its covariance can't be recovered.")
    if m.kind == "regression" and not regression_bands.has_bands(live):
        return None, None, None, f"No {level} bounds. {regression_bands.no_bands_note(results) or ''}".strip()
    if not hasattr(live, "cb"):
        return None, None, None, (f"No {level} bounds: this model type ({results.get('distribution') or dist_id}) "
                            "doesn't provide covariance-based confidence bounds.")
    t = np.asarray(ts, dtype=float)
    alpha = 1.0 - confidence
    args = (t,)
    if m.kind == "regression":
        args = (t, pd.DataFrame({c["name"]: [c["value"]] for c in ev.get("covariates") or []}))
        why = regression_bands.cure_bounds_reason(live, args[1])
        if why:  # a cure fit that can't carry its uncertainty: no bound rather than a wrong one
            return None, None, None, why
    try:
        with np.errstate(all="ignore"):
            r = _cb_pairs(live.cb(*args, on="sf", alpha_ci=alpha, bound="two-sided"))
            f = _cb_pairs(live.cb(*args, on="ff", alpha_ci=alpha, bound="two-sided"))
            # The bounds to quote (the app's rule): a chance of surviving one-sided lower, of failing upper.
            r1 = [_finite(v) for v in np.ravel(np.asarray(live.cb(*args, on="sf", alpha_ci=alpha, bound="lower"),
                                                          dtype=float))]
            f1 = [_finite(v) for v in np.ravel(np.asarray(live.cb(*args, on="ff", alpha_ci=alpha, bound="upper"),
                                                          dtype=float))]
    except Exception as exc:  # noqa: BLE001 - e.g. no covariance (singular fit), non-MLE fit
        reason = str(exc).strip() or type(exc).__name__
        return None, None, None, f"No {level} bounds: SurPyval can't compute them for this fit ({reason})."
    note = (f"Quote reliability_lower (a {level} one-sided lower bound: at least this likely to survive) and "
            f"failure_upper ({level} one-sided upper), the app's rule; reliability_bounds / failure_bounds are "
            f"the two-sided {level} intervals (the app's plotted band). All Fisher-matrix (Wald / delta-method) "
            "from the fit's covariance, at exactly these times.")
    if m.kind == "regression":
        note += (" For this regression model they're at the covariate values used, as the app's calculator "
                 "draws its band.")
    return r, f, (r1, f1), note


def _reliability_along(db, m, times, owners, schedule, covariates, conditional_age, confidence) -> dict:
    """reliability_at along a covariate schedule (#60)."""
    from backend import tvc

    if m.kind != "regression":
        raise ToolError(f"“{m.name}” is a {m.kind} model with no covariates — a covariate_schedule needs a "
                        "regression model.")
    if covariates:
        raise ToolError("Give `covariates` (fixed values) or `covariate_schedule` (values that change), not both.")
    entry = models_service.get_live_model(db, m.id, owners)
    if entry is None:
        raise ToolError("Model not found.")
    try:
        ev = tvc.evaluate_points(entry["model"], entry.get("fields") or [], schedule, times,
                                 conditional_age=conditional_age, confidence=confidence)
    except FitError as exc:
        raise ToolError(str(exc)) from exc
    out = {"model": m.name, "model_id": m.id, "unit": (m.results or {}).get("unit", ""), "method": "exact",
           "covariate_schedule": ev["schedule"], "points": ev["points"], "mean_life": ev["mean_life"],
           "note": ("Evaluated exactly along the covariate schedule: each row's values hold from its time "
                    "until the next row's (SurPyval's sf_tvc). Hazard rate and density aren't given along a "
                    "schedule." + ("" if ev["mean_life"] is not None else
                                   " No mean life: a Cox model's baseline stops at its last failure."))}
    if conditional_age is not None:
        out["conditional_age"] = float(conditional_age)
    if confidence is not None:
        out["confidence"] = float(confidence)
        out["bounds_note"] = ev.get("bounds_note")
    return out


def bayes_update(
    ctx: Context,
    baseline: Annotated[dict[str, Any], Field(description=(
        "What it starts from: {model_id} (a saved Weibull, exponential or lognormal model, or an earlier update), "
        "{distribution, params: [{name, value}], unit} (numbers from a data sheet or handbook) or "
        "{b10: {value, low, high}, shape: {low, high}, unit} (a belief about the B10 life), or "
        "{class_power_prior: true, position_id, distribution?} (Reliafy Maintenance: that position's class's pooled "
        "history as a power prior, in days; x and c default to the position's own history)."))],
    x: Annotated[list[float], Field(max_length=10000, description="Ages, in the baseline's unit.")],
    c: Annotated[Optional[list[int]], Field(description="Per age: 0 failed, 1 still running (default all 0).")] = None,
    trust: Annotated[Optional[str], Field(description=(
        "How much to trust the baseline: close (each number within about 10%; a fitted baseline counts as all its "
        "evidence), guide (30%; half, the default) or start (60%; a fifth)."))] = None,
    age: Annotated[Optional[float], Field(gt=0, description="Optional: adds the reliability at this age.")] = None,
) -> dict[str, Any]:
    """A Bayesian update of a baseline life model with a few failures: the baseline (the prior), weighed by
    trust, moved by the data (the posterior). Returns what the prior says, the posterior medians with 90%
    credible intervals, B10 and mean life, and what moved and how far, in words. Saves nothing (maintenance
    models.link fit + baseline saves one on a position). Plenty of failures: fit instead."""
    from backend.services import bayes_life

    user, db = _auth._caller(ctx), _db()
    if (baseline or {}).get("class_power_prior"):
        return _bayes_class_prior(user, db, baseline, x, c, trust, age)
    try:
        base = bayes_life.baseline_from(db, _auth._owners(user["uid"]), samples_service.hidden_sample_ids(db, user["uid"]),
                                        baseline)
        _, result, _ = bayes_life.update(base, trust or "guide", bayes_life.given_rows(x, c), age)
    except bayes_life.BayesError as err:
        raise ToolError(str(err)) from None
    result.pop("rows", None)
    result.pop("curves", None)
    return {"data_notice": DATA_NOTICE, **result}


def _bayes_class_prior(user, db, baseline: dict, x, c, trust, age) -> dict[str, Any]:
    """analyse bayes_update with a position's class's pooled history as the power prior (Maintenance
    users only): the data given, else the position's own history."""
    from backend import config
    from backend.maintenance import fit_life
    from backend.maintenance.access import allowed
    from backend.maintenance.service import Invalid, Maintenance, NotFound
    from backend.maintenance.runtime import get_store
    from backend.services import bayes_life, time_zones

    if not (config.MAINTENANCE_ENABLED and allowed(user)):
        raise ToolError("class_power_prior needs Reliafy Maintenance, which isn't on for your account.")
    m = Maintenance(get_store(), user["uid"], user["uid"], time_zone=time_zones.of_owner(db, user["uid"]))
    owners, hidden = _auth._owners(user["uid"]), samples_service.hidden_sample_ids(db, user["uid"])
    try:
        if x:
            out = fit_life.given_with_class_prior(m, str(baseline.get("position_id") or ""), bayes_life.given_rows(x, c),
                                                  baseline.get("distribution") or "weibull", trust or "guide", age)
        else:
            out = fit_life.fit(m, db, owners, hidden, str(baseline.get("position_id") or ""), "both", "bayes",
                               {"kind": "class"}, baseline.get("distribution") or "weibull", None, (), trust or "guide",
                               age)
    except (Invalid, NotFound, bayes_life.BayesError) as err:
        raise ToolError(str(err) or "Position not found.") from None
    out.pop("rows", None)
    out.pop("curves", None)
    return {"data_notice": DATA_NOTICE, **out}


def _reliability_at_rate(db, m, times, owners, usage_rate, conditional_age) -> dict[str, Any]:
    """reliability_at on a model on two clocks: the life of a unit at ``usage_rate`` (its second clock per
    unit of the first: starts per hour, landings per flight hour; SurPyval's at_usage), R(t) with its 90% one-sided lower bound, and the B-lives."""
    if conditional_age is not None:
        raise ToolError("conditional_age isn't offered for a model on two clocks yet: drop it.")
    try:
        live = models_service.two_clock_live(db, m, owners)
        out = two_clocks.answer(live, {"rate": usage_rate, "default_rate": (m.results or {}).get("default_rate"),
                                       "times": list(times)}, (m.results or {}).get("unit") or "")
    except (two_clocks.TwoClockError, models_service.ModelNotFound) as exc:
        raise ToolError(str(exc) or "Model not found.") from None
    return {"model": m.name, "model_id": m.id, "unit": (m.results or {}).get("unit", ""), "method": "exact",
            "usage_rate": out["rate"], "usage_rate_unit": out["clocks"]["rate_unit"], "rate_words": out["rate_words"],
            "answer": out["sentence"],
            "points": [{"t": p["t"], "reliability": p["reliability"], "reliability_lower_90": p["lower"]}
                       for p in out["at_times"]],
            "life": out["life"], "as_distribution": out["as_distribution"],
            "notes": ["Exact: SurPyval's life at the usage rate; lower bounds 90% one-sided, including the "
                      f"uncertainty in what one {out['clocks']['second_one']} is worth."]}


def _joint_reliability_at(db, m, times, owners, each_life: bool) -> dict[str, Any]:
    """reliability_at on correlated lives: at each time, every life at that time; or, with ``each_life``, one
    question with a time per life. The chance every life survives and the chance every life has failed, with
    their 90% one-sided bounds, each life's own reliability, and both chances if the lives were unrelated."""
    lives = [life.get("column") for life in (m.results or {}).get("lives") or []]
    try:
        live = models_service.live_model(db, m, owners)
        asked = [list(times)] if each_life else [[t] * len(live.margins) for t in times]
        points = [correlated_lives.joint(live, at) for at in asked]
    except (correlated_lives.CorrelatedLivesError, models_service.ModelNotFound) as exc:
        raise ToolError(str(exc) or "Model not found.") from None
    return {"model": m.name, "model_id": m.id, "unit": (m.results or {}).get("unit", ""), "method": "exact",
            "lives": lives,
            "points": [{**({"times": p["at"]} if each_life else {"t": p["at"][0]}),
                        "every_life_survives": p["reliability"], "every_life_survives_lower_90": p["lower"],
                        "every_life_fails": p["all_fail"], "every_life_fails_upper_90": p["all_fail_upper"],
                        "each_life_reliability": p["each"],
                        "if_unrelated": {"every_life_survives": p["independent"],
                                         "every_life_fails": p["all_fail_independent"]}} for p in points],
            "notes": ["Exact, from each life's distribution and the copula; bounds are 90% one-sided."]}


def reliability_at(
    ctx: Context,
    model_id: Annotated[str, Field(description="A saved non-repairable model id (list kind models).")],
    times: Annotated[list[float], Field(min_length=1, max_length=200,
                                        description="Times to evaluate at, in the model's unit.")],
    conditional_age: Annotated[Optional[float], Field(
        description="Optional current age of a unit that is still working. Adds conditional_reliability = "
                    "R(age + t) / R(age): the chance it survives a FURTHER t, with its one-sided lower "
                    "bound (conditional_reliability_lower), and mean_residual_life at that age with its "
                    "lower bound, both at `confidence` (default 0.9).")] = None,
    covariates: Annotated[Optional[dict[str, Any]], Field(
        description="Proportional-hazards models only: covariate values by name (see get kind model). Any not "
                    "given use the fit's default (the training-data mean); the response says which.")] = None,
    confidence: Annotated[Optional[float], Field(
        gt=0, lt=1, description="Confidence level (default 0.9). Each time gets reliability_lower (one-sided "
                                "lower: quote this) and failure_upper (one-sided upper), plus the two-sided "
                                "reliability_bounds and failure_bounds [lower, upper] (the app's Fisher-matrix "
                                "bounds); null, with bounds_note saying why, where the model has none.")] = None,
    covariate_schedule: Annotated[Optional[list[dict[str, Any]]], Field(
        min_length=1, max_length=50,
        description="Regression models only: covariates that change over time, as change-points "
                    "[{\"t\": 0, \"values\": {\"load_pct\": 60}}, {\"t\": 4000, \"values\": {\"load_pct\": 90}}] "
                    "— each row's values take effect at its time t (in the model's unit) and hold until the "
                    "next; a covariate a row leaves out keeps its previous value. Evaluates along that path "
                    "(SurPyval's sf_tvc) instead of at fixed covariates, and adds mean_life along it. Use "
                    "instead of `covariates`.")] = None,
    usage_rate: Annotated[Optional[float], Field(
        ge=0, description="Two-clock models only: <second clock> per <first clock unit>, e.g. starts per hour "
                          "(0.125 = 1 every 8); default the fleet's typical rate.")] = None,
    each_life: Annotated[bool, Field(
        description="Correlated-lives models only: read times as one time per life, in the lives' order, instead "
                    "of every life at each time.")] = False,
) -> dict[str, Any]:
    """A saved non-repairable model at given times: R(t), F(t), hazard, cumulative hazard and density;
    conditional_age adds the chance a unit that age survives a further t. Parametric models are exact,
    non-parametric and mixtures interpolated (method says which). Gives R(t)'s one-sided lower bound
    and F(t)'s upper one (90% unless confidence says), with the two-sided intervals (null with bounds_note where a model has none). Regression models take covariates (or a
    covariate_schedule that changes over time) and add `life` at them: B-lives with lower bounds and the MTTF.
    Correlated lives give the chance every life survives, and every life has failed, at each time."""
    user, db = _auth._caller(ctx), _db()
    owners = _auth._owners(user["uid"])
    m = models_service.get_model(db, model_id, owners)
    if m is None:
        raise ToolError("Model not found.")
    for t in times:
        if not np.isfinite(t) or t < 0:
            raise ToolError(f"times must be finite and ≥ 0 (in the model's unit); got {t:g}.")
    if conditional_age is not None and (not np.isfinite(conditional_age) or conditional_age < 0):
        raise ToolError(f"conditional_age must be finite and ≥ 0; got {conditional_age:g}.")
    if m.kind == correlated_lives.KIND:
        given = [k for k, v in (("conditional_age", conditional_age), ("covariates", covariates),
                                ("covariate_schedule", covariate_schedule), ("usage_rate", usage_rate),
                                ("confidence", confidence if confidence != levels.LEVEL else None)) if v]
        if given:
            raise ToolError(f"“{m.name}” is correlated lives: drop {', '.join(given)}. Its bounds are 90% one-sided.")
        return _joint_reliability_at(db, m, times, owners, each_life)
    if each_life:
        raise ToolError(f"“{m.name}” is one life: drop each_life.")
    if covariates and m.kind != "regression":
        raise ToolError(f"“{m.name}” is a {m.kind} model with no covariates — drop `covariates`, or pick a "
                        "proportional-hazards model (get kind model lists its covariates).")
    if covariate_schedule is not None:
        return _reliability_along(db, m, times, owners, covariate_schedule, covariates, conditional_age,
                                  confidence)
    if m.kind == two_clocks.KIND:
        return _reliability_at_rate(db, m, times, owners, usage_rate, conditional_age)
    if usage_rate is not None:
        raise ToolError(f"“{m.name}” isn't a model on two clocks: drop usage_rate.")

    ts = [float(t) for t in times]
    later = [conditional_age + t for t in ts] if conditional_age is not None else []
    grid = ts + later + ([float(conditional_age)] if conditional_age is not None else [])
    ev = models_service.evaluate_at(db, m, grid, owners, covariates)
    vals = ev["values"]
    n = len(ts)
    exact = ev["method"] == "exact"
    x_max = ev.get("x_max")

    undefined = False
    points = []
    for i, t in enumerate(ts):
        p = {
            "t": t,
            "reliability": vals["sf"][i],
            "failure": vals["ff"][i],
            "hazard": vals["hf"][i],
            "cumulative_hazard": vals["Hf"][i],
            "density": vals["df"][i],
        }
        if conditional_age is not None:
            # R(a + t) / R(a), via the cumulative hazard where it's finite:
            # exp(-(H(a + t) - H(a))) stays accurate when both reliabilities
            # underflow to 0. Undefined only when R(a) is truly 0.
            h_age, h_later = vals["Hf"][-1], vals["Hf"][n + i]
            r_age, r_later = vals["sf"][-1], vals["sf"][n + i]
            if h_age is not None and h_later is not None:
                p["conditional_reliability"] = float(min(1.0, max(0.0, np.exp(-(h_later - h_age)))))
            elif r_age and r_later is not None:
                p["conditional_reliability"] = r_later / r_age
            else:
                p["conditional_reliability"] = None
                undefined = True
        if not exact and (t > x_max or (conditional_age is not None and conditional_age + t > x_max)):
            p["beyond_curve"] = True
        points.append(p)

    out = {"model": m.name, "model_id": m.id, "unit": (m.results or {}).get("unit", ""),
           "method": ev["method"], "points": points}
    notes = []
    if exact:
        notes.append("Evaluated exactly from the fitted distribution.")
    else:
        notes.append(f"This {m.kind} model has no closed form, so values are interpolated on its stored "
                     f"curve (0 to {x_max:g}).")
        if any(p.get("beyond_curve") for p in points):
            notes.append(f"Times beyond {x_max:g} are past that curve; values there are held at its end "
                         "(flagged beyond_curve).")
    if conditional_age is not None:
        out["conditional_age"] = float(conditional_age)
        if undefined:
            notes.append(f"conditional_reliability is null where it is undefined: the model gives "
                         f"R({conditional_age:g}) = 0, so no unit survives to that age.")
        elif vals["sf"][-1] == 0 and vals["Hf"][-1] is not None:
            # Not 0/0: R(age) is positive but below what a float can hold.
            notes.append(f"R({conditional_age:g}) = exp(-{vals['Hf'][-1]:.4g}) is too small to show "
                         "(it reads 0), but it isn't 0, so conditional_reliability is still defined: it's "
                         "computed exactly as exp(-(H(age + t) - H(age))). Values of 0 there are too small "
                         "to show, not impossible.")
    if ev.get("covariates") is not None:
        used = ev["covariates"]
        out["covariates_used"] = {c["name"]: c["value"] for c in used}
        defaulted = [c for c in used if c["source"] == "default"]
        if defaulted:
            shown = ", ".join(f"{c['name']} = {c['value']:g}" if isinstance(c["value"], float)
                              else f"{c['name']} = {c['value']}" for c in defaulted)
            out["covariate_defaults"] = [c["name"] for c in defaulted]
            notes.append(f"Proportional-hazards model evaluated at {shown} — the fit's default for each "
                         "covariate not given (the training-data mean; the most common level for a "
                         "categorical one). Pass `covariates` to evaluate other conditions.")
    out["note"] = " ".join(notes)
    # Always bounded, as the page is: at `confidence`, else the app's rule, a 90%
    # one-sided lower bound on reliability (and upper on failure probability).
    level = float(confidence) if confidence is not None else life_bounds.DEFAULT_CONFIDENCE
    r_bounds, f_bounds, one_sided, bounds_note = _reliability_bounds(db, m, ts, owners, ev, level)
    r_low, f_up = one_sided or (None, None)
    for i, p in enumerate(points):
        p["reliability_lower"] = r_low[i] if r_low else None
        p["failure_upper"] = f_up[i] if f_up else None
        p["reliability_bounds"] = r_bounds[i] if r_bounds else None
        p["failure_bounds"] = f_bounds[i] if f_bounds else None
    out["confidence"] = level
    out["bounds_note"] = bounds_note
    if conditional_age is not None:
        _conditional_extras(db, m, owners, out, ts, float(conditional_age), confidence, covariates)
    if m.kind == "regression" and not (m.results or {}).get("no_finite_maximum"):
        life = _regression_life(db, m, owners, out.get("covariates_used"), confidence)
        if life is not None:
            out["life"] = life
    return out


def _conditional_extras(db, m, owners, out: dict, ts: list, age: float, confidence: Optional[float],
                        covariates: Optional[dict]) -> None:
    """reliability_at given a survived age: each point's conditional reliability lower bound and the
    mean residual life at that age with its lower bound (backend.conditional_life, as the
    Calculator's), at ``confidence`` (90% when not given). One-sided lower, as every reliability and
    life is; a bound the model can't give is null with the reason."""
    level = confidence if confidence is not None else life_bounds.DEFAULT_CONFIDENCE
    base = {"confidence": level, **({"covariates": covariates} if m.kind == "regression" else {})}
    try:
        cond = models_service.life(db, m.id, {**base, "conditional": {"further": ts, "given": age}}, owners)
    except (ValueError, TypeError, models_service.ModelNotFound) as exc:
        out["conditional_bounds_note"] = client_reason(exc) + "."
    else:
        for p, q in zip(out["points"], cond.get("points") or []):
            p["conditional_reliability_lower"] = q.get("lower")
        out["conditional_bound"] = f"{levels.pct(level)} one-sided lower"
        if cond.get("bounds_note"):
            out["conditional_bounds_note"] = cond["bounds_note"]
    try:
        rem = models_service.life(db, m.id, {**base, "remaining": {"age": age}}, owners)
    except (ValueError, TypeError, models_service.ModelNotFound) as exc:
        out["mean_residual_life"] = {"value": None, "note": client_reason(exc) + "."}
    else:
        out["mean_residual_life"] = {"value": rem["value"], "lower": rem["lower"],
                                     "bound": f"{levels.pct(level)} one-sided lower",
                                     **({"note": rem["bounds_note"]} if rem.get("bounds_note") else {})}


def _regression_life(db, m, owners, covariates: Optional[dict], confidence: Optional[float]) -> Optional[dict]:
    """A regression model's B1, B5, B10, B50 and MTTF at the covariates used
    (#54), each B-life with its one-sided lower bound at ``confidence`` (90%
    when not given) — SurPyval's qf / quantile_cb / mean at that row. Cox PH
    has none: ``{"note"}`` says why. None when it can't be had."""
    try:
        entry = models_service.get_live_model(db, m.id, owners)
    except Exception:  # noqa: BLE001 - B-lives are a convenience here
        return None
    if not entry or entry.get("model") is None:
        return None
    if not regression_bands.has_bands(entry["model"]):
        return {"note": regression_bands.life_note(entry["model"])}
    level = confidence if confidence is not None else life_bounds.DEFAULT_CONFIDENCE
    try:
        life = regression_bands.life_answer(entry["model"], entry.get("fields") or [],
                                            {"covariates": covariates or {}, "confidence": level})
    except (ValueError, TypeError):
        return None
    life.pop("covariates", None)  # the same as covariates_used
    return life


def check_life_requirement(
    ctx: Context,
    model_id: Annotated[str, Field(description="A saved life distribution model id (list kind models).")],
    b_life: Annotated[float, Field(gt=0, lt=100, description="The B-life's percent failed: 10 for B10, 1 for B1, "
                                                             "0.1 for B0.1.")],
    life: Annotated[float, Field(gt=0, description="The life required, in the model's unit: 'B10 >= life'.")],
    confidence: Annotated[float, Field(gt=0, lt=1, description="The confidence the requirement must be shown "
                                                               "at, e.g. 0.9.")] = 0.9,
) -> dict[str, Any]:
    """Does a saved non-repairable model meet a B-life requirement ('B10 >= 50,000 cycles at 90%
    confidence')? The verdict (meets / does_not_meet / unknown without bounds) turns on the B-life's one-sided
    lower bound, never the estimate; relay its summary. Not met on the bound: plan_demonstration_test sizes a
    test to show it."""
    user, db = _auth._caller(ctx), _db()
    owners = _auth._owners(user["uid"])
    m = models_service.get_model(db, model_id, owners)
    if m is None:
        raise ToolError("Model not found.")
    results = m.results or {}
    if m.kind not in ("distribution", "nonparametric", fitting.more_models.FLEXIBLE_KIND):
        raise ToolError(f"“{m.name}” is a {m.kind} model — a B-life requirement needs a life distribution "
                        "(or a non-parametric estimate or a Royston-Parmar spline).")
    unit = results.get("unit") or ""
    try:
        out = models_service.life(db, m.id, {"requirement": {"b": b_life, "life": life},
                                             "confidence": confidence, "unit": unit}, owners)
    except models_service.ModelNotFound:
        raise ToolError("Model not found.") from None
    return {"model": m.name, "model_id": m.id, "unit": unit,
            **{k: (_sig(v) if isinstance(v, float) and k in ("estimate", "lower") else v)
               for k, v in out.items()}}


def model_gof_test(
    ctx: Context,
    model_id: Annotated[str, Field(description="A saved single-distribution model id from list kind models.")],
) -> dict[str, Any]:
    """The Anderson-Darling goodness-of-fit test of a saved non-repairable model on its own data, with its
    parametric-bootstrap p-value (capped at about 10 s; n_boot says how many refits it used). Null hypothesis: the
    data come from the fitted distribution. Saves nothing. Free."""
    from backend import gof_test

    user, db = _auth._caller(ctx), _db()
    owners = _auth._owners(user["uid"])
    m = models_service.get_model(db, model_id, owners)
    if m is None:
        raise ToolError("Model not found.")
    if m.kind != "distribution" or (m.results or {}).get("no_finite_maximum"):
        raise ToolError("The goodness-of-fit test is for a single distribution fitted with a finite maximum.")
    try:
        entry = models_service.live_entry_with_data(db, m.id, [*owners, m.owner_id]) or {}
    except (models_service.ModelNotFound, FitError):
        entry = {}
    out = gof_test.test(entry.get("model"))
    if out is None:
        raise ToolError("This model can't be tested: it needs its data, and a single fitted distribution.")
    return {k: (_sig(v) if isinstance(v, float) else v) for k, v in out.items() if k != "meaning"}


def stress_strength(
    ctx: Context,
    model_id: Annotated[str, Field(description="A saved non-repairable model (one distribution): the strength, or "
                                               "the stress with model_is='stress'.")],
    other_model_id: Annotated[Optional[str], Field(description=(
        "The other side as a saved non-repairable model, in the same unit. Or give distribution and params."))] = None,
    distribution: Annotated[Optional[str], Field(description=(
        "The other side typed in: a plain distribution id (normal, lognormal, weibull, ...), in model_id's unit."))]
    = None,
    params: Annotated[Optional[list[Param]], Field(description="The typed side's parameters, SurPyval names.")]
    = None,
    model_is: Annotated[Literal["strength", "stress"], Field(description="What model_id is.")] = "strength",
    n_loads: Annotated[int, Field(ge=1, le=1_000_000, description=(
        "Loads in a row the part must survive (its strength fixed, each load drawn afresh)."))] = 1,
    python: Annotated[bool, Field(description=(
        "Also return a standalone RePyability script that reproduces the numbers (script: filename, script, "
        "run), as the app's Download as Python."))] = False,
) -> dict[str, Any]:
    """Stress-strength interference: the chance a part's strength beats the stress it sees, R = P(strength >
    stress), over n_loads loads, with R's 90% one-sided lower bound (the chance of failing's upper) where both
    models were fitted by maximum likelihood. Strength and stress must be in the same unit: different units
    are refused. Exact or numerical, Free; saves nothing."""
    from backend.services import stress_strength as ss

    user, db = _auth._caller(ctx), _db()
    owners = _auth._owners(user["uid"])

    def saved(mid: str):
        m = models_service.get_model(db, mid, owners)
        if m is None:
            raise ToolError(f"Model {mid} not found.")
        try:
            entry = models_service.get_live_model(db, m.id, [*owners, m.owner_id])
        except FitError:
            entry = None
        return ss.saved_side(m, entry)

    try:
        mine = saved(model_id)
        if other_model_id:
            other = saved(other_model_id)
        elif distribution and params:
            other = ss.typed_side(distribution, [p.model_dump() for p in params], mine.unit)
        else:
            raise ToolError("Give the other side: other_model_id, or distribution and params."
                            + _pointer("analyse", "stress_strength"))
        sides = (mine, other) if model_is == "strength" else (other, mine)
        out = ss.answer(*sides, n_loads)
        if python:
            filename, source = ss.export_python(*sides, n_loads)
            out["script"] = {"filename": filename, "script": source, "run": rbd_export.run_command(filename)}
    except ss.StressStrengthError as exc:
        raise ToolError(str(exc)) from exc
    return out


def export_model_python(
    ctx: Context,
    model_id: Annotated[str, Field(description="A model id from list kind models: any kind.")],
) -> dict[str, Any]:
    """A standalone SurPyval script that refits the model from its data (embedded) and prints the numbers its
    page shows, with the command to run it. Free."""
    from backend.services import alt_export, degradation_export, model_export, recurrent_export
    from backend.services import degradation as degradation_service

    user, db = _auth._caller(ctx), _db()
    owners = _auth._owners(user["uid"])
    try:
        m = models_service.get_model(db, model_id, owners)
        if m is not None and m.kind == joint_service.KIND:
            filename, source = joint_service.export_python(db, m, [*owners, m.owner_id])
        elif m is not None:
            filename, source = model_export.export_python(db, m)
        elif (doc := recurrent_service.get_model(db, model_id, owners)) is not None:
            filename, source = recurrent_export.export_python(db, doc, owners)
        elif (doc := alt_service.get_model(db, model_id, owners)) is not None:
            filename, source = alt_export.export_python(db, doc, owners)
        elif (doc := degradation_service.get_model(db, model_id, owners)) is not None:
            filename, source = degradation_export.export_python(db, doc, owners)
        else:
            raise ToolError("Model not found.")
    except FitError as exc:
        raise ToolError(client_message(exc)) from None
    return {"filename": filename, "script": source,
            "run": f'pip install "surpyval=={rbd_export.detect_versions()["surpyval"]}" && python {filename}'}
