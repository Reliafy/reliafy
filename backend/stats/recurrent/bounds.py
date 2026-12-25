"""Rates and bounds from a fitted model: ROCOF and MTBF, their intervals, the growth parameter.

Holds the failure rate and MTBF at the end of observation with confidence bounds, the
demonstrated MTBF, the parameter intervals, the exact results for a constant rate, the growth
parameter's reading, and the expected failures by a horizon.
"""

from __future__ import annotations

import numpy as np

from backend.fitting import FitError, _json_safe
from backend.optional import left_out
from backend.stats.recurrent.duane import _duane_intervals, crow_bounds_twin, crow_twin
from backend.stats.recurrent.live import _is_regression, _is_renewal
from backend.stats.recurrent.models import CI_LEVEL, DEMONSTRATED_LEVEL, MODELS, SOFTWARE_GROWTH, _param_names
from backend.warn_capture import ignore_warnings

# Each model's growth parameter and its no-trend value. The growth verdict is
# "deteriorating" when the parameter's 90% interval lies wholly above that
# value, "improving" when wholly below, else "stable" (#81). Duane's shape is
# SurPyval's ``alpha``; Cox-Lewis's ``beta`` is a log-linear slope (0 = flat).
_GROWTH_PARAM = {
    "crow_amsaa": {"param": "beta", "symbol": "β", "what": "growth shape", "no_trend": 1.0},
    "duane": {"param": "alpha", "symbol": "β", "what": "growth shape", "no_trend": 1.0},
    "cox_lewis": {"param": "beta", "symbol": "β", "what": "log-linear slope", "no_trend": 0.0},
}


def _power_law(model_id: str, params) -> tuple:
    """(shape, scale) of the model's power-law MCF in Crow-AMSAA form,
    MCF(t) = (t/scale)^shape, whatever the fitter's own parameterisation.

    Crow-AMSAA is ``[alpha, beta]`` = (scale, shape). SurPyval's Duane is
    ``[alpha, b]`` with MCF(t) = b * t^alpha — alpha is the *shape* and b a
    rate constant, so scale = b^(-1/alpha). Reading ``params[1]`` as the shape
    for both (as this module used to) gave Duane a shape of ~0: every Duane fit
    was labelled "improving" and its ROCOF/MTBF were meaningless (#88).
    """
    p = np.asarray(params, dtype=float)
    # HPP has no shape; Cox-Lewis and the software growth models aren't power laws
    if p.size < 2 or model_id == "cox_lewis" or model_id in SOFTWARE_GROWTH:
        return None, None
    if model_id == "duane":
        shape, b = float(p[0]), float(p[1])
        scale = float(b ** (-1.0 / shape)) if b > 0 and shape > 0 else None
        return shape, scale
    return float(p[1]), float(p[0])


def _exact_hpp(payload: dict, inputs: dict, params, n_events: int, n_systems: int, t_end: float) -> None:
    """A constant rate (HPP): the exact chi-square bounds on the rate, the MTBF and the demonstrated MTBF
    (backend.exact_exponential), in place of Wald's, which are optimistic with few failures."""
    from backend import exact_exponential as ee

    x = np.asarray(inputs["x"], dtype=float)
    c = np.asarray(inputs.get("c", np.zeros(x.size, dtype=int)), dtype=int)
    failures = x[c == 0]
    last_is_failure = bool(failures.size) and float(failures.max()) >= float(t_end)
    info = ee.process_data(n_events, float(params[0]) if np.size(params) else None, n_systems, last_is_failure)
    if info is None:
        return
    lo, hi = ee.rate_interval(info, 1 - CI_LEVEL)
    for p in payload["params"]:
        p["ci"] = [lo, hi]
    payload["rocof_ci"] = [lo, hi]
    payload["mtbf_ci"] = [1.0 / hi, 1.0 / lo if lo > 0 else None]
    demonstrated = payload.get("demonstrated_mtbf") or {"at": float(t_end), "mtbf": payload.get("mtbf")}
    payload["demonstrated_mtbf"] = {**demonstrated, "lower": ee.mttf_lower(info, 1 - DEMONSTRATED_LEVEL),
                                    "confidence": DEMONSTRATED_LEVEL, "method": "chi_square"}
    payload["bounds_method"] = "chi_square"
    payload["bounds_text"] = (
        f"Rate bounds: exact (chi-square) for a constant rate, {n_events} failure{'s' if n_events != 1 else ''} in "
        f"{info['T']:,.6g} of total time, "
        + ("failure-terminated (the record stops at the last failure: 2r degrees of freedom)"
           if info["terminated"] == ee.FAILURE else
           "time-terminated (observed past the last failure: 2r + 2 degrees of freedom on the lower MTBF bound)")
        + ": 90% two-sided intervals, and a 90% one-sided lower bound on the MTBF.")


def beyond_data(t: float, data_end) -> dict | None:
    """A time past the end of the data (``data_end``, the longest record the
    model was fitted to): ``{data_end, times, note}``, or None when ``t`` is
    inside the data or there is no data end (a model from parameters). A
    fitted trend says nothing about what happens after the last record, so an
    answer out there leans on the trend carrying on."""
    try:
        end = float(data_end)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(end) or end <= 0 or not np.isfinite(t) or t <= end:
        return None
    times = t / end
    past = "just past" if times < 1.05 else f"{times:.1f}×"
    return {"data_end": end, "times": times,
            "note": (f"This is {past} the longest record in the data ({end:,.0f}). The data stop there, so "
                     "the answer assumes the fitted trend carries on unchanged past them.")}


def end_of_observation(inputs: dict) -> float:
    """The latest time any system was observed: its last event (or end-of-
    test row), or its observation window (``tr``) when that's later."""
    t = float(np.max(inputs["x"])) if np.size(inputs["x"]) else 0.0
    tr = inputs.get("tr")
    if tr is not None and np.size(tr):
        t = max(t, float(np.nanmax(tr)))
    for spans in (inputs.get("windows") or {}).values():  # a gapped fit (#65)
        t = max([t, *(float(b) for _, b in spans)])
    return t


def failure_count(inputs: dict) -> int:
    """The failures in the data: the rows that are failures (``c = 0``), each
    counting its ``n``. An end-of-record row (``c = 1``) says where a system's
    record ends; it isn't a failure, so it isn't counted."""
    x = np.asarray(inputs["x"])
    c = np.asarray(inputs.get("c", np.zeros(len(x), dtype=int)), dtype=int)
    n = np.asarray(inputs.get("n", np.ones(len(x), dtype=int)), dtype=int)
    # (c = 2: a count found at an inspection, the failures between it and the one before)
    return int(n[(c == 0) | (c == 2)].sum())


def _first(values) -> float | None:
    v = float(np.asarray(values, dtype=float).ravel()[0])
    return v if np.isfinite(v) else None


def _rates_at(model, t: float) -> tuple:
    """``(rocof, mtbf)``: the fitted intensity at ``t`` and its reciprocal,
    the instantaneous MTBF (``None`` where not finite and positive)."""
    if not t or t <= 0:
        return None, None
    try:
        with np.errstate(all="ignore"):
            rocof = _first(model.iif(np.array([float(t)])))
    except Exception:  # noqa: BLE001 - no intensity: no rates
        left_out("recurrent._rates_at")
        return None, None
    if rocof is None or rocof <= 0:
        return rocof, None
    return rocof, 1.0 / rocof


def _shape_ci(model_id: str, cis: dict) -> list | None:
    """The 90% interval on the power-law growth shape β (Crow-AMSAA's
    ``beta``, Duane's ``alpha``); None for HPP and Cox-Lewis."""
    if model_id not in ("crow_amsaa", "duane"):
        return None
    return cis.get(_GROWTH_PARAM[model_id]["param"])


def growth_verdict(model_id: str, params, cis: dict | None = None) -> tuple:
    """``(growth, basis)``: improving / stable / deteriorating, and why.

    With the growth parameter's 90% interval (a fit to data), the verdict is
    whether that interval excludes the no-trend value (β = 1 for a power law,
    a slope of 0 for Cox-Lewis): wholly above is deteriorating, wholly below
    improving, and an interval that includes it is "stable" — the data don't
    show a trend. A model built from known parameters has no interval, so the
    value itself decides. ``(None, None)`` for HPP (no trend by construction)."""
    g = _GROWTH_PARAM.get(model_id)
    if g is None:
        return None, None
    names = _param_names(model_id, len(params))
    if g["param"] not in names:
        return None, None
    value = float(params[names.index(g["param"])])
    null = g["no_trend"]
    ci = (cis or {}).get(g["param"])
    basis = {"parameter": g["param"], "symbol": g["symbol"], "what": g["what"], "estimate": value,
             "no_trend": null}
    if ci:
        lo, hi = float(ci[0]), float(ci[1])
        growth = "deteriorating" if lo > null else "improving" if hi < null else "stable"
        return growth, {**basis, "ci": [lo, hi], "level": CI_LEVEL, "rule": "interval"}
    if not np.isfinite(value):
        return None, None
    growth = "deteriorating" if value > null else "improving" if value < null else "stable"
    return growth, {**basis, "ci": None, "level": None, "rule": "value"}


def rate_bounds(model_id: str, model, t_end: float) -> dict:
    """Confidence bounds at the end of observation (#81): the 90% intervals on
    the ROCOF and the instantaneous MTBF, and the demonstrated MTBF's one-
    sided 90% lower bound ("demonstrated MTBF ≥ X at 90%").

    A Crow-AMSAA fit to a time-terminated test (every system observed from 0
    to the same end) or a failure-terminated test of one system gets Crow's
    exact bounds, as MIL-HDBK-189C tabulates; any other data, or another
    model, gets Wald (delta-method) bounds. ``bounds_method`` says which."""
    out = {"rocof_ci": None, "mtbf_ci": None, "demonstrated_mtbf": None, "bounds_method": None}
    if not t_end or t_end <= 0:
        return out
    t = np.array([float(t_end)])
    # A Duane fit takes its bounds from the Crow-AMSAA fit to the same data: the same
    # power law and likelihood, so Crow's exact bounds where they apply, as Crow-AMSAA
    # gets (ANA-RCE-04; on SurPyval 0.26 also for the right covariance, duane_needs_twin).
    twin = crow_bounds_twin(model) if model_id == "duane" else None
    own, model = model, twin or model  # the point estimate stays the model's own
    # The app's name for a method, and SurPyval's: Crow's exact bounds are "exact" there (0.33 on).
    # The app keeps "crow", which saved results and the API already carry.
    methods = {"wald": "wald"}
    if model_id == "crow_amsaa" or twin is not None:
        methods = {"crow": "exact", "wald": "wald"}
    for method, theirs in methods.items():
        try:
            with ignore_warnings(), np.errstate(all="ignore"):
                mtbf_ci = np.asarray(model.mtbf_cb(t, alpha_ci=1 - CI_LEVEL, method=theirs), dtype=float).ravel()
                rocof_ci = np.asarray(model.iif_cb(t, alpha_ci=1 - CI_LEVEL, method=theirs), dtype=float).ravel()
                lower = _first(model.mtbf_cb(t, alpha_ci=1 - DEMONSTRATED_LEVEL, bound="lower", method=theirs))
        except Exception:  # noqa: BLE001 - Crow's bounds don't apply here (or no likelihood): next method
            left_out("recurrent.rate_bounds")
            continue
        point = _rates_at(own, t_end)[1]
        return {
            "rocof_ci": [float(rocof_ci[0]), float(rocof_ci[1])],
            "mtbf_ci": [float(mtbf_ci[0]), float(mtbf_ci[1])],
            "demonstrated_mtbf": {"at": float(t_end), "mtbf": point, "lower": lower,
                                  "confidence": DEMONSTRATED_LEVEL, "method": method},
            "bounds_method": method,
        }
    return out


def param_intervals(model_id: str, model) -> dict:
    """``{name: [lower, upper]}``: the 90% confidence interval on each of a
    fit's parameters (SurPyval's Wald bounds from the observed information,
    kept inside each parameter's support). Only a maximum-likelihood fit to
    data has them: {} for a model built from its parameters or one restored
    without its data."""
    if model_id not in MODELS:
        return {}
    twin = crow_twin(model)
    if twin is not None:  # SurPyval 0.26's Duane intervals (see duane_needs_twin)
        try:
            with ignore_warnings(), np.errstate(all="ignore"):
                return _duane_intervals(twin)
        except Exception:  # noqa: BLE001 - fall back to SurPyval's own
            left_out("recurrent.param_intervals")
            pass
    out = {}
    for name in getattr(model, "parameter_names", None) or []:
        try:
            with ignore_warnings(), np.errstate(all="ignore"):
                lo, hi = (float(v) for v in np.asarray(model.param_cb(name, alpha_ci=1 - CI_LEVEL), dtype=float))
        except Exception:  # noqa: BLE001 - no likelihood (from params / restored): no interval
            left_out("recurrent.param_intervals#2")
            return {}
        if np.isfinite(lo) and np.isfinite(hi) and lo <= hi:
            out[name] = [lo, hi]
    return out


def predict(model, horizon: float) -> dict:
    """Expected cumulative failures by ``horizon`` from a fitted model (an
    imperfect-repair model's by simulation, with a fixed seed)."""
    if _is_regression(model):
        raise FitError("This model's failure rate depends on each system's covariates: read the expected "
                       "failures off its chart for the average system, or per level.")
    with np.errstate(all="ignore"):
        x = np.array([float(horizon)])
        values = model.mcf(x, random_state=0) if _is_renewal(model) else model.mcf(x)
        expected = float(np.asarray(values, dtype=float).ravel()[0])
    return _json_safe({"horizon": float(horizon), "expected_events": expected})
