"""Intervals on an accelerated-life model's coefficients: Wald, likelihood-ratio and bootstrap, kept
inside each coefficient's bounds, and saved intervals brought to the app's confidence level."""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

from backend import levels as rule
from backend.optional import left_out
from backend.warn_capture import ignore_warnings
from backend.stats.alt.models import LIFE_MODELS


_Z95 = rule.Z95  # intervals saved before the 90% rule


def parameter_bounds(model) -> list:
    """``(lower, upper)`` for every entry of ``model.params``: the
    distribution's support bounds, then the bounds SurPyval's non-repairable model
    declares for its coefficients (``phi_bounds``: Arrhenius' ``b``, the
    inverse power law's ``a`` and the dual models' constants are positive).
    Unknown entries are unbounded."""
    names = list(getattr(model, "parameter_names", []) or [])
    try:
        dist_bounds = list(model.distribution.bounds)
        phi = getattr(getattr(model, "reg_model", None), "phi_bounds", None)
        if callable(phi):
            phi = phi(np.asarray(model.data.Z))
        bounds = dist_bounds + list(phi or [])
    except Exception:  # noqa: BLE001 - e.g. a model without a non-repairable model
        left_out("alt.parameter_bounds")
        bounds = []
    bounds = [tuple(b) if b is not None else (None, None) for b in bounds]
    return (bounds + [(None, None)] * len(names))[:max(len(names), len(bounds))]


def _bounded_coefficient(model, name: str) -> Optional[tuple]:
    """A life-stress coefficient's ``(lower, upper)`` when SurPyval declares
    it bounded (e.g. positive), else None. Distribution parameters are left
    to SurPyval's own ``param_cb``, which already keeps them in support."""
    names = list(getattr(model, "parameter_names", []) or [])
    if name not in names:
        return None
    idx = names.index(name)
    if idx < int(getattr(model, "k_dist", 1) or 1):
        return None
    lower, upper = parameter_bounds(model)[idx]
    return None if lower is None and upper is None else (lower, upper)


def bounded_wald_interval(value: float, se: float, lower, upper, confidence: float) -> Optional[list]:
    """A two-sided Wald interval computed on the log of the distance to a
    one-sided bound and transformed back (#262), so a positive coefficient's
    interval never leaves its support: ``lower + d·exp(±z·se/d)`` with
    ``d = value - lower`` (mirrored for an upper bound). None when the
    estimate sits on the bound or the standard error isn't usable; an
    interval-bounded parameter (both bounds) isn't handled here. The
    distribution fits use the same helper,
    :func:`backend.param_intervals.wald_interval` (#265)."""
    from scipy.stats import norm

    from backend.param_intervals import wald_interval

    if lower is not None and upper is not None:
        return None
    if lower is None and upper is None:
        return None
    z = float(norm.ppf(0.5 + confidence / 2.0))
    return wald_interval(value, se, lower, upper, z=z)


def _bounded_wald(model, name: str, confidence: float):
    """The log-scale Wald interval of a bounded life-stress coefficient, or
    the string ``"unbounded"`` when the coefficient isn't bounded (SurPyval's
    own symmetric interval then stands)."""
    support = _bounded_coefficient(model, name)
    if support is None:
        return "unbounded"
    names = list(model.parameter_names)
    idx = names.index(name)
    try:
        with np.errstate(all="ignore"), ignore_warnings():
            var = float(np.asarray(model.covariance(), dtype=float)[idx, idx])
    except Exception:  # noqa: BLE001 - no covariance
        left_out("alt._bounded_wald")
        return None
    if not np.isfinite(var) or var < 0:
        return None
    return bounded_wald_interval(float(np.asarray(model.params, dtype=float)[idx]), math.sqrt(var),
                                 support[0], support[1], confidence)


def positive_coefficient_intervals(results: dict) -> dict:
    """A saved fit's results with its bounded life-stress coefficients'
    intervals on the log scale (#262), and every interval at 90% (:func:`at_level`). Fits saved before then hold
    SurPyval's symmetric Wald interval, ``value ± z·se``, which can go below
    zero for a positive coefficient (Arrhenius' ``b``): the standard error is
    read back from its width and the interval rebuilt as a new fit gives it.
    Anything else is returned unchanged."""
    entry = LIFE_MODELS.get((results or {}).get("life_model_id"))
    coeffs = (results or {}).get("coefficients")
    if entry is None or not isinstance(coeffs, list):
        return at_level(results)
    pm = getattr(entry["model"], "phi_param_map", {}) or {}
    declared = getattr(entry["model"], "phi_bounds", None)
    if not pm or callable(declared) or not declared:
        return at_level(results)
    changed = False
    fixed = []
    for c in coeffs:
        off = pm.get(c.get("name")) if isinstance(c, dict) else None
        ci = c.get("ci") if isinstance(c, dict) else None
        if off is None or off >= len(declared) or not (isinstance(ci, list) and len(ci) == 2):
            fixed.append(c)
            continue
        lower, upper = declared[off]
        try:
            value, lo, hi = float(c["value"]), float(ci[0]), float(ci[1])
        except (TypeError, ValueError, KeyError):
            fixed.append(c)
            continue
        symmetric = abs((lo + hi) / 2.0 - value) <= 1e-9 * max(abs(value), abs(hi - lo), 1e-300)
        if (lower is None and upper is None) or not symmetric or hi <= lo:
            fixed.append(c)
            continue
        new = bounded_wald_interval(value, (hi - lo) / (2.0 * _Z95), lower, upper, 0.95)
        # A coefficient tiny next to its standard error overflows on the log
        # scale: that end is unbounded, sent as null (JSON has no infinity).
        if new is not None:
            new = [v if v is not None and math.isfinite(v) else None for v in new]
        fixed.append({**c, "ci": new})
        changed = True
    return at_level({**results, "coefficients": fixed} if changed else results)


def _rescaled(ci, value, lower=None):
    """A stored 95% interval moved to 90%: on the log of the distance to
    ``lower`` (a positive parameter, a bounded coefficient), else symmetric."""
    if not (isinstance(ci, list) and len(ci) == 2) or any(v is None for v in ci):
        return ci
    try:
        off = float(lower) if lower is not None else None
        v, lo, hi = float(value), float(ci[0]), float(ci[1])
    except (TypeError, ValueError):
        return ci
    if off is not None:
        new = rule.rescale(v - off, lo - off, hi - off, log=True)
        return [new[0] + off, new[1] + off] if new else ci
    return rule.rescale(v, lo, hi) or ci


def at_level(results: dict) -> dict:
    """A saved fit's parameter, coefficient and per-level intervals at 90%
    two-sided (``ci_level``). One saved before the rule holds 95% Wald
    intervals: each is moved to 90% on the scale it was taken on (the shape
    and the levels' own fits on the log scale; a bounded coefficient on the
    log of its distance to the bound; any other coefficient symmetric). The
    stored document is left as it is."""
    if not isinstance(results, dict) or results.get("ci_level") is not None or results.get("kind") != "alt":
        return results
    entry = LIFE_MODELS.get(results.get("life_model_id")) or {}
    pm = getattr(entry.get("model"), "phi_param_map", {}) or {}
    declared = getattr(entry.get("model"), "phi_bounds", None)
    declared = declared if isinstance(declared, (list, tuple)) else []
    out = dict(results)
    out["params"] = [{**p, "ci": _rescaled(p.get("ci"), p.get("value"), 0.0)} if isinstance(p, dict) else p
                     for p in results.get("params") or []]
    coeffs = []
    for c in results.get("coefficients") or []:
        if not isinstance(c, dict):
            coeffs.append(c)
            continue
        off = pm.get(c.get("name"))
        lower = declared[off][0] if off is not None and off < len(declared) and declared[off] else None
        symmetric = isinstance(c.get("ci"), list) and len(c["ci"]) == 2 and None not in c["ci"] and abs(
            (float(c["ci"][0]) + float(c["ci"][1])) / 2.0 - float(c.get("value") or 0)) <= 1e-9 * max(
            abs(float(c.get("value") or 0)), abs(float(c["ci"][1]) - float(c["ci"][0])), 1e-300)
        coeffs.append({**c, "ci": _rescaled(c.get("ci"), c.get("value"), None if symmetric else lower)})
    out["coefficients"] = coeffs
    lv = []
    for row in results.get("levels") or []:
        own = row.get("own") if isinstance(row, dict) else None
        if isinstance(own, dict):
            own = {**own, "life_ci": _rescaled(own.get("life_ci"), own.get("life"), 0.0),
                   "shape": [{**s, "ci": _rescaled(s.get("ci"), s.get("value"), 0.0)} for s in own.get("shape") or []]}
            row = {**row, "own": own}
        lv.append(row)
    out["levels"] = lv
    out["ci_level"] = rule.LEVEL
    return out


def param_interval(model, name: str, confidence: float, method: str = "wald", **boot) -> Optional[list]:
    """A two-sided interval on one fitted parameter from SurPyval's
    ``param_cb``, or None where it has none. A Wald interval on a life-stress
    coefficient SurPyval declares positive (Arrhenius' ``b``, say) is taken
    on the log scale and transformed back, so it stays positive (#262);
    SurPyval's Wald treats every coefficient as unbounded."""
    if method == "wald":
        bounded = _bounded_wald(model, name, confidence)
        if bounded != "unbounded":
            return bounded
    try:
        with np.errstate(all="ignore"), ignore_warnings():
            ci = np.asarray(model.param_cb(name, alpha_ci=1.0 - confidence, bound="two-sided",
                                           method=method, **boot), dtype=float).ravel()
    except Exception:  # noqa: BLE001 - e.g. no covariance
        left_out("alt.param_interval")
        return None
    if ci.size != 2 or not np.all(np.isfinite(ci)):
        return None
    return [float(ci[0]), float(ci[1])]
