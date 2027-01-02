"""A fitted model's covariance, and the parameters' intervals from it."""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

from backend import param_intervals
from backend.optional import left_out


def _covariance_of(model):
    """A fitted model's parameter covariance as a float array, or ``None``.

    SurPyval 0.23 reads it with ``covariance()``, which raises where there is
    none (a ``from_params`` model, a singular information); ``cov_matrix``,
    its name in 0.22, warns until 0.24 (#605)."""
    method = getattr(model, "covariance", None)
    if not callable(method):
        return None
    try:
        cov = method()
    except Exception:  # noqa: BLE001 - no covariance: no bounds
        left_out("fitting.covariance._covariance_of")
        return None
    if cov is None:
        return None
    return np.atleast_2d(np.asarray(cov, dtype=float))


def _ensure_covariance(model) -> None:
    """Work around a SurPyval numerical issue so confidence bounds are available.

    For large-scale fits (e.g. a Weibull with a scale parameter in the
    thousands) SurPyval's autograd Hessian can evaluate to NaN, leaving the
    model without a covariance matrix and therefore without confidence bounds.
    When that happens, recompute the covariance as the inverse of a
    finite-difference Hessian of the model's own negative log-likelihood at the
    MLE (a maximum-likelihood fit only), using a per-parameter *relative* step so large magnitudes don't
    overflow. The point estimates are untouched — only the (missing) covariance
    is filled in. On any failure the model is left as-is and the band is simply
    omitted.

    A fit with weights is left exactly as SurPyval made it: its covariance is
    the robust (sandwich) one, which a Hessian of the unweighted likelihood
    would get wrong. With none, the band is omitted rather than wrong. Only
    ``_covariance`` is written; ``hess_inv`` stays SurPyval's inverse Hessian.
    """
    if getattr(model, "weighted", False):
        return
    if getattr(model, "method", "MLE") != "MLE":
        # MPP, MSE, MPS, MOM: the estimates aren't the likelihood's maximum, so the likelihood's
        # Hessian there isn't their covariance. No covariance, no intervals (life_bounds.NOT_MLE_NOTE).
        return
    cov = _covariance_of(model)
    if cov is not None and np.all(np.isfinite(cov)):
        return  # SurPyval already produced a usable covariance.
    # LFP/ZI fits carry the extra parameter inside the covariance (k+1 square);
    # recomputing over the base params alone would swap in a wrong-shaped
    # matrix and break the confidence bands. Leave those as-is.
    if float(getattr(model, "f0", 0.0) or 0.0) != 0.0:
        return
    if float(getattr(model, "lfp_p", 1.0) or 1.0) != 1.0:
        return
    try:
        params = np.asarray(model.params, dtype=float)
        gamma = float(getattr(model, "gamma", 0.0) or 0.0)
        f0 = float(getattr(model, "f0", 0.0) or 0.0)
        p = float(getattr(model, "lfp_p", 1.0) or 1.0)
        surv_data = model.surv_data
        neg_ll = model.dist._neg_ll_func

        def nll(theta):
            return float(neg_ll(surv_data, *theta, gamma, f0, p))

        n = len(params)
        step = np.maximum(np.abs(params), 1.0) * (np.finfo(float).eps ** (1 / 3)) * 50
        hess = np.empty((n, n))
        for i in range(n):
            for j in range(n):
                ei = np.zeros(n)
                ei[i] = step[i]
                ej = np.zeros(n)
                ej[j] = step[j]
                hess[i, j] = (
                    nll(params + ei + ej)
                    - nll(params + ei - ej)
                    - nll(params - ei + ej)
                    + nll(params - ei - ej)
                ) / (4 * step[i] * step[j])
        recomputed = np.linalg.inv(hess)
        if np.all(np.isfinite(recomputed)) and np.all(np.diag(recomputed) > 0):
            # SurPyval keeps the covariance in ``_covariance`` (read by
            # ``covariance()``, saved by ``to_dict``). ``hess_inv`` means the
            # inverse Hessian only, so it is left alone.
            model._covariance = recomputed
    except Exception:  # pragma: no cover - defensive; the band is just omitted
        left_out("fitting.covariance._ensure_covariance")
        pass


def _leading_covariance(model, k: int):
    """The covariance of the distribution's own ``k`` parameters. A limited-failure (``lfp_p``) or
    zero-inflated (``f0``) fit's covariance carries that share too, after them (SurPyval's
    ``covariance_names``, e.g. alpha, beta, lfp_p): its leading k × k block is theirs. Before, the
    shapes didn't match and every parameter of such a fit lost its interval."""
    cov = _covariance_of(model)
    if cov is None or cov.shape == (k, k) or cov.shape[0] < k or cov.shape[0] != cov.shape[1]:
        return cov
    names = _covariance_names(model)
    if names is None or len(names) != cov.shape[0] or any(n not in ("lfp_p", "f0") for n in names[k:]):
        return cov
    return cov[:k, :k]


def _covariance_names(model) -> Optional[list]:
    names = getattr(model, "covariance_names", None)
    try:
        names = names() if callable(names) else names
    except Exception:  # noqa: BLE001
        left_out("fitting.covariance._covariance_names")
        return None
    return [str(n) for n in names] if names is not None else None


def extra_share_intervals(model) -> dict:
    """``{"p" | "f0": {"se", "ci"}}``: a limited-failure fit's share that can ever fail (``lfp_p``)
    and a zero-inflated fit's share failed at the start (``f0``), each with its standard error from
    SurPyval's covariance and a 90% Wald interval on the logit scale (so it stays in 0–1)."""
    cov = _covariance_of(model)
    names = _covariance_names(model)
    if cov is None or names is None or len(names) != cov.shape[0] or not np.all(np.isfinite(cov)):
        return {}
    out = {}
    for name, key in (("lfp_p", "p"), ("f0", "f0")):
        if name not in names:
            continue
        i = names.index(name)
        value = float(getattr(model, name, float("nan")))
        var = float(cov[i, i])
        if not (math.isfinite(value) and 0.0 < value < 1.0 and var > 0.0):
            continue
        se = math.sqrt(var)
        out[key] = {"se": se, "ci": param_intervals.wald_interval(value, se, 0.0, 1.0)}
    return out


def _params_with_uncertainty(model, param_names, bounds: Optional[dict] = None) -> list[dict]:
    """Parameter estimates with standard errors and 90% Wald CIs from the
    fit's covariance matrix.

    ``bounds`` (``{name: (lower, upper)}``, SurPyval's declared parameter
    bounds) puts a positive parameter's interval on the log scale and a
    (0, 1) one's on the logit scale, so neither leaves its support: a small
    sample's Weibull shape no longer gets a negative lower bound (#265). An
    unbounded parameter keeps ``value ± 1.645·se``.
    """
    values = np.atleast_1d(np.asarray(model.params, dtype=float))
    ses = [None] * len(values)
    cov = _leading_covariance(model, len(values))
    if cov is not None:
        if cov.shape == (len(values), len(values)) and np.all(np.isfinite(cov)):
            diag = np.diag(cov)
            ses = [float(np.sqrt(d)) if d > 0 else None for d in diag]

    bounds = bounds or {}
    out = []
    for name, value, se in zip(param_names, values, ses):
        entry = {"name": name, "value": float(value)}
        if se is not None and math.isfinite(se):
            entry["se"] = se
            lower, upper = (tuple(bounds.get(name) or ()) + (None, None))[:2]
            entry["ci"] = param_intervals.wald_interval(float(value), se, lower, upper)
        else:
            entry["se"] = None
            entry["ci"] = None
        out.append(entry)
    return out
