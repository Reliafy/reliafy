"""The 90% two-sided interval on a Strategy optimum, from the fitted model's parameter uncertainty (gap 1.5).

The optimal replacement age and the failure-finding interval are functions of the model's parameters.
Moving one parameter at a time to its bounds (the old "Range") shows how far the answer leans on the
fit but isn't an interval on the answer. This works one out properly:

* **One parameter** (an exponential's rate, a Rayleigh's sigma): the answer moves one way with the
  parameter, so the answer at each end of the parameter's 90% two-sided interval *is* the answer's 90%
  two-sided interval (invariance; exact when the rate's interval is exact, as a constant rate's is).
* **Optimal replacement, several parameters:** parameter sets drawn from the fit's covariance (normal on
  the log scale for a positive parameter, the scale the fit's own bounds use), the best age found again
  for each by the same library call as the answer, and the 5th and 95th percentiles taken. Where the
  cheapest policy for a draw is run to failure, that draw's best age counts as longer than any age, so an
  end of the interval can be "run to failure"; the share of such draws is reported.
* **Failure-finding interval, several parameters:** the Fisher-matrix (delta) method on the log of the
  interval, the method of SurPyval's B-life bounds: the interval's gradient in the log-parameters by
  central differences, through the fit's covariance.

Only a fit with a covariance gets one: a maximum-likelihood fit to data with a plain distribution. A
model typed in, a fit with an offset, a limited failure population, zero inflation or a hazard ratio, or
one without a covariance gets none, and the callers keep the one-at-a-time check, named as what it is.
Nothing is made up: no covariance, no interval.
"""

from __future__ import annotations

import math
from typing import Callable, Optional

import numpy as np

from backend import levels
from backend.fitting import DISTRIBUTIONS, FitError, param_values, surpyval_extras
from backend.optional import left_out

LEVEL = 0.90
DRAWS = 200
QUICK_WITHIN = 1e-3  # how near a quick look's age is to the library's, as a share of it
SEED = 20261206
_Z = levels.Z  # the 95th percentile of the standard normal: 90% two-sided

REPLACEMENT_METHOD = "parameter draws from the fit's covariance"
FFI_METHOD = "Fisher matrix (delta method) on the log of the interval"
ONE_PARAM_METHOD = "the parameter's 90% two-sided interval, carried through"


def _entry(distribution_id: str):
    return DISTRIBUTIONS.get(distribution_id)


def _values(distribution_id: str, params: list) -> Optional[np.ndarray]:
    try:
        return np.asarray(param_values(distribution_id, params), dtype=float)
    except (FitError, TypeError, ValueError):
        return None


def _positive(distribution_id: str) -> list[bool]:
    bounds = getattr(_entry(distribution_id)["dist"], "bounds", None) or ()
    return [b is not None and b[0] == 0 for b in bounds]


def plain(extras: Optional[dict]) -> bool:
    """A plain distribution: no offset, LFP share, zero inflation or hazard ratio (their fits carry an
    extra parameter in the covariance, or a fixed one outside it)."""
    return not surpyval_extras(extras)


def usable_covariance(distribution_id: str, params: list, extras: Optional[dict], covariance) -> Optional[np.ndarray]:
    """``covariance`` as a k×k array in SurPyval's parameter order, or None where it can't be used."""
    if covariance is None or not plain(extras) or _entry(distribution_id) is None:
        return None
    values = _values(distribution_id, params)
    if values is None:
        return None
    try:
        cov = np.atleast_2d(np.asarray(covariance, dtype=float))
    except (TypeError, ValueError):
        return None
    k = values.size
    if cov.shape != (k, k) or not np.all(np.isfinite(cov)):
        return None
    cov = (cov + cov.T) / 2.0
    if np.any(np.diag(cov) <= 0):
        return None
    try:
        np.linalg.cholesky(cov + np.eye(k) * 1e-15 * float(np.max(np.diag(cov))))
    except np.linalg.LinAlgError:
        return None
    return cov


def _one_param_ci(params: list) -> Optional[tuple[float, float]]:
    """The 90% two-sided interval a one-parameter model's parameter carries (``ci``), or None."""
    if len(params or []) != 1 or not isinstance(params[0], dict):
        return None
    ci = params[0].get("ci")
    if not isinstance(ci, (list, tuple)) or len(ci) != 2:
        return None
    try:
        lo, hi = float(ci[0]), float(ci[1])
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(lo) and math.isfinite(hi) and 0 < lo < hi):
        return None
    return lo, hi


def _log_scale(distribution_id: str, values: np.ndarray, cov: np.ndarray):
    """``(theta, cov_theta, back)``: the parameters on the scale they're drawn on (log for a positive
    one), their covariance there (the delta method), and the map back."""
    flags = (_positive(distribution_id) + [False] * values.size)[: values.size]
    pos = np.array(flags, dtype=bool) & (values > 0)
    jac = np.where(pos, 1.0 / np.where(values > 0, values, 1.0), 1.0)
    theta = np.where(pos, np.log(np.where(pos, values, 1.0)), values)
    cov_t = cov * np.outer(jac, jac)

    def back(t: np.ndarray) -> np.ndarray:
        return np.where(pos, np.exp(t), t)

    return theta, cov_t, back


def _build(distribution_id: str, values) -> object:
    return _entry(distribution_id)["dist"].from_params([float(v) for v in values])


def _ages_that_matter(models: list, best: Callable[[object], float], quick: Callable[[object], float]) -> np.ndarray:
    """Each model's best age, by the library for the ones that decide the interval's ends.

    The library's optimisation takes up to 50 ms a model, so 200 of them took 10 seconds. Only two of the ages are
    the answer: the ones at the 5th and 95th percentiles. So each is looked at quickly, and the library works out
    every one near enough to either end to be it. Where the two disagree by more than they should, it does them all."""
    ages = np.array([quick(m) for m in models])
    exact = np.isnan(ages)
    ages[exact] = [best(m) for m, yes in zip(models, exact) if yes]
    looked = ages.copy()
    ends = np.quantile(ages, [(1 - LEVEL) / 2, (1 + LEVEL) / 2], method="inverted_cdf")
    for end in ends[np.isfinite(ends)]:
        near = ~exact & (np.abs(looked - end) <= 3 * QUICK_WITHIN * end)
        ages[near] = [best(m) for m, yes in zip(models, near) if yes]
        exact |= near
    off = exact & ~(np.abs(ages - looked) <= QUICK_WITHIN * looked) & ~(ages == looked)
    return np.array([best(m) for m in models]) if off.any() else ages


def replacement_interval(distribution_id: str, params: list, extras: Optional[dict], covariance,
                         point_fn: Callable[[object], dict], quick: Callable[[object], float]) -> Optional[dict]:
    """The 90% two-sided interval on the best replacement age, or None without the means to work one
    out. ``point_fn(model)`` is the answer's own calculation (``strategy._replacement_point``); ``quick(model)``
    about what it gives, in a fraction of the time (``strategy._quick_age``)."""
    if not plain(extras) or _entry(distribution_id) is None:
        return None

    def best(model) -> float:
        try:
            at = point_fn(model)
        except Exception:  # noqa: BLE001 - a draw the library refuses gives no age: run to failure
            left_out("strategy_uncertainty.replacement_interval.best")
            return math.inf
        return float(at["optimal_time"]) if at["beneficial"] and at["optimal_time"] else math.inf

    one = _one_param_ci(params)
    if one is not None:
        ages = sorted(best(_build(distribution_id, [v])) for v in one)
        return _shape(ages[0], ages[1], ONE_PARAM_METHOD, None, None)
    cov = usable_covariance(distribution_id, params, extras, covariance)
    values = _values(distribution_id, params)
    if cov is None or values is None:
        return None
    theta, cov_t, back = _log_scale(distribution_id, values, cov)
    rng = np.random.default_rng(SEED)
    draws = back(rng.multivariate_normal(theta, cov_t, size=DRAWS, method="cholesky"))
    models: list = []
    for d in draws:
        try:
            models.append(_build(distribution_id, d))
        except Exception:  # noqa: BLE001 - outside the distribution's support: no age
            left_out("strategy_uncertainty.replacement_interval")
            models.append(None)
    ages = _ages_that_matter(models, lambda m: math.inf if m is None else best(m),
                             lambda m: math.inf if m is None else quick(m))
    lo, hi = np.quantile(ages, [(1 - LEVEL) / 2, (1 + LEVEL) / 2], method="inverted_cdf")
    share = float(np.mean(~np.isfinite(ages)))
    return _shape(float(lo), float(hi), REPLACEMENT_METHOD, DRAWS, share)


def _shape(lo: float, hi: float, method: str, draws: Optional[int], share: Optional[float]) -> dict:
    """The interval as the result carries it: an end where the cheapest policy is run to failure is
    None, with ``*_run_to_failure`` true."""
    out = {
        "lower": lo if math.isfinite(lo) else None,
        "upper": hi if math.isfinite(hi) else None,
        "lower_run_to_failure": not math.isfinite(lo),
        "upper_run_to_failure": not math.isfinite(hi),
        "level": LEVEL,
        "side": "two-sided",
        "method": method,
    }
    if draws is not None:
        out["draws"] = draws
        out["seed"] = SEED
        out["share_run_to_failure"] = share
    return out


def ffi_interval(distribution_id: str, params: list, extras: Optional[dict], covariance,
                 solve: Callable[[object], float]) -> Optional[dict]:
    """The 90% two-sided interval on the failure-finding interval, or None. ``solve(model)`` is the
    answer's own calculation (``strategy._solve_interval`` with the target and test settings)."""
    if not plain(extras) or _entry(distribution_id) is None:
        return None
    one = _one_param_ci(params)
    if one is not None:
        try:
            ends = sorted(solve(_build(distribution_id, [v])) for v in one)
        except Exception:  # noqa: BLE001 - an end the model refuses: no interval
            left_out("strategy_uncertainty.ffi_interval")
            return None
        return {"lower": ends[0], "upper": ends[1], "level": LEVEL, "side": "two-sided", "method": ONE_PARAM_METHOD}
    cov = usable_covariance(distribution_id, params, extras, covariance)
    values = _values(distribution_id, params)
    if cov is None or values is None:
        return None
    theta, cov_t, back = _log_scale(distribution_id, values, cov)
    try:
        log_tau = math.log(solve(_build(distribution_id, back(theta))))
        grad = np.zeros(theta.size)
        for i in range(theta.size):
            h = 1e-4 * max(1.0, abs(theta[i]))
            up, down = theta.copy(), theta.copy()
            up[i] += h
            down[i] -= h
            grad[i] = (math.log(solve(_build(distribution_id, back(up))))
                       - math.log(solve(_build(distribution_id, back(down))))) / (2 * h)
    except Exception:  # noqa: BLE001 - a nearby model the solver refuses: no interval
        left_out("strategy_uncertainty.ffi_interval#2")
        return None
    var = float(grad @ cov_t @ grad)
    if not (math.isfinite(var) and var >= 0):
        return None
    sd = math.sqrt(var)
    return {"lower": math.exp(log_tau - _Z * sd), "upper": math.exp(log_tau + _Z * sd), "level": LEVEL,
            "side": "two-sided", "method": FFI_METHOD}


def saved_covariance(db, model_id, owners, distribution_id: str, params: list) -> Optional[list]:
    """A saved life model's parameter covariance (SurPyval order), from its live fit, when that fit's
    parameters are the ones sent; None otherwise (not found, not a plain fit, no covariance, or
    parameters that aren't the saved model's)."""
    if not model_id:
        return None
    from backend import fitting
    from backend.services import models as models_service

    try:
        entry = models_service.get_live_model(db, str(model_id), owners)
    except Exception:  # noqa: BLE001 - a model that can't be refitted: no interval
        left_out("strategy_uncertainty.saved_covariance")
        return None
    live = (entry or {}).get("model") if isinstance(entry, dict) else None
    if live is None or getattr(live, "method", "MLE") != "MLE":
        return None
    cov = fitting._covariance_of(live)
    sent = _values(distribution_id, params)
    try:
        fitted = np.asarray(live.params, dtype=float)
    except (AttributeError, TypeError, ValueError):
        return None
    if cov is None or sent is None or fitted.shape != sent.shape:
        return None
    if not np.allclose(fitted, sent, rtol=1e-6, atol=0.0):
        return None
    if cov.shape != (sent.size, sent.size):
        return None
    return cov.tolist()
