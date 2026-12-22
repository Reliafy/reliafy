"""The fit's own uncertainty in a plain-life fleet forecast's ranges.

A forecast's counting (first failures, renewals) is chance with the model's
parameters taken as known. A model fitted to data knows its parameters only to
within their covariance, and over a fleet that matters more than chance: 208
failures with a chance-only 90% range of 186-232 is about 132-436 once the
fit's shape and scale vary.

Here each range is widened to chance *and* the fit's uncertainty:

* the parameters are drawn from the fit's covariance (normal on the log scale
  for a positive parameter, as the repairable forecast draws them);
* under each draw the fleet's expected count is worked out: each item's chance
  of failing in its use over the horizon, exactly, plus the repeat failures the
  forecast counted beyond that, scaled by the draw's rate of renewal (one over
  its mean life). Its ratio to the same figure at the fitted parameters, ``R``,
  moves every block's mean;
* each block (the total, a period, a year) keeps the chance spread its own
  forecast gave (its variance per expected failure, from its 90% range), and
  its count under a draw is drawn from a binomial, Poisson or negative binomial
  with that mean and variance. The range is the 5th to 95th percentile of the
  mixture over the draws.

The expected counts stay the forecast's own (the fitted parameters'). A model
with no covariance (built from parameters) keeps its chance-only ranges.
"""

from __future__ import annotations

import numpy as np

from backend.services.strategy import StrategyError, _model_from_params
from backend.services.decisions.fleet.methods import _cond_prob
from backend.warn_capture import ignore_warnings

DRAWS = 400
SAMPLES_PER_DRAW = 5
SEED = 20261213
_Z90 = 1.6448536269514722  # the normal's 95th percentile: a 90% two-sided range is mean ± z sd


def covariance_of(live, k: int) -> list | None:
    """The fitted model's k × k parameter covariance as lists, or None (none, not finite, not positive)."""
    from backend.fitting.covariance import _leading_covariance

    cov = _leading_covariance(live, k)
    if cov is None:
        return None
    cov = np.asarray(cov, dtype=float)
    if cov.shape != (k, k) or not np.all(np.isfinite(cov)) or not np.all(np.diag(cov) > 0):
        return None
    return cov.tolist()


def _param_draws(values: np.ndarray, cov: np.ndarray, rng) -> np.ndarray | None:
    positive = values > 0
    jac = np.where(positive, 1.0 / np.where(positive, values, 1.0), 1.0)
    centre = np.where(positive, np.log(np.where(positive, values, 1.0)), values)
    cov_t = cov * np.outer(jac, jac)
    cov_t = (cov_t + cov_t.T) / 2.0
    try:
        z = rng.multivariate_normal(centre, cov_t, size=DRAWS, check_valid="raise", method="eigh")
    except (ValueError, np.linalg.LinAlgError):
        return None
    return np.where(positive, np.exp(z), z)


def _expected_under(dist, ages, uses, extra, mean_point: float) -> float | None:
    with np.errstate(all="ignore"), ignore_warnings():
        p = _cond_prob(dist, ages, uses)
        repeat = 0.0
        if extra.sum() > 0:
            mean = float(np.atleast_1d(dist.mean())[0])
            if not np.isfinite(mean) or mean <= 0:
                return None
            repeat = float(extra.sum()) * mean_point / mean
    total = float(np.sum(p)) + repeat
    return total if np.isfinite(total) else None


def ratios(results: dict, point_dist, ages, uses, per_item_expected, constant_rate: bool = False) -> np.ndarray | None:
    """``R``: each parameter draw's expected count over the fitted parameters', or None when the
    model has no usable covariance. With ``constant_rate`` (an exponential run to failure, whose
    count is use / MTBF exactly) it is the draw's failure rate over the fitted one."""
    cov = results.get("covariance")
    params = results.get("params") or []
    if not cov or not params:
        return None
    values = np.array([float(p.get("value")) for p in params], dtype=float)
    cov = np.asarray(cov, dtype=float)
    if cov.shape != (values.size, values.size):
        return None
    ages = np.asarray(ages, dtype=float)
    uses = np.asarray(uses, dtype=float)
    running = uses > 0
    if not running.any():
        return None
    ages, uses = ages[running], uses[running]
    with np.errstate(all="ignore"), ignore_warnings():
        p0 = _cond_prob(point_dist, ages, uses)
    expected = np.asarray(per_item_expected, dtype=float)[running] if per_item_expected is not None else p0
    extra = np.clip(np.nan_to_num(expected - p0), 0.0, None)
    try:
        mean_point = float(np.atleast_1d(point_dist.mean())[0]) if extra.sum() > 0 else 1.0
    except Exception:  # noqa: BLE001 - no finite mean: first failures only
        extra, mean_point = np.zeros_like(extra), 1.0
    base = _expected_under(point_dist, ages, uses, extra, mean_point)
    if not base or base <= 0:
        return None
    if constant_rate:
        with np.errstate(all="ignore"), ignore_warnings():
            mean_mtbf = float(np.atleast_1d(point_dist.mean())[0])
        if not np.isfinite(mean_mtbf) or mean_mtbf <= 0:
            return None
    rng = np.random.default_rng(SEED)
    draws = _param_draws(values, cov, rng)
    if draws is None:
        return None
    out = []
    for row in draws:
        try:
            dist, _ = _model_from_params(results.get("distribution_id"),
                                         [{"name": p.get("name"), "value": float(v)} for p, v in zip(params, row)],
                                         results.get("extras"))
        except (StrategyError, ValueError, TypeError):
            continue
        if constant_rate:
            with np.errstate(all="ignore"), ignore_warnings():
                mean = float(np.atleast_1d(dist.mean())[0])
            got = base * mean_mtbf / mean if np.isfinite(mean) and mean > 0 else None
        else:
            got = _expected_under(dist, ages, uses, extra, mean_point)
        if got is not None:
            out.append(got / base)
    if len(out) < DRAWS // 2:
        return None
    return np.asarray(out, dtype=float)


def _counts(mean: float, dispersion: float, size: int, rng) -> np.ndarray:
    """``size`` counts with this mean and variance ``dispersion × mean``: binomial below 1,
    Poisson at 1, negative binomial (gamma-Poisson) above."""
    if mean <= 0:
        return np.zeros(size)
    if dispersion < 0.98:
        q = max(dispersion, 1e-6)
        n = max(1, int(round(mean / (1.0 - q))))
        return rng.binomial(n, min(1.0, mean / n), size=size).astype(float)
    if dispersion <= 1.02:
        return rng.poisson(mean, size=size).astype(float)
    shape = mean / (dispersion - 1.0)
    return rng.poisson(rng.gamma(shape, dispersion - 1.0, size=size)).astype(float)


def _poisson_mixture_range(mean: float, r: np.ndarray) -> tuple[float, float]:
    """P5 and P95 of a Poisson count whose mean is ``mean × R`` over the draws, worked out from
    the mixture's distribution function (no sampling): the smallest count whose chance of not
    being exceeded reaches 5% and 95%, as ``poisson.ppf`` gives for one mean."""
    from scipy.stats import poisson

    means = mean * np.asarray(r, dtype=float)
    k = np.arange(0, int(poisson.ppf(0.999999, float(means.max()))) + 2)
    cdf = poisson.cdf(k[:, None], means[None, :]).mean(axis=1)
    return float(k[np.searchsorted(cdf, 0.05 - 1e-12)]), float(k[np.searchsorted(cdf, 0.95 - 1e-12)])


def widen(mean, interval, r: np.ndarray, rng, poisson_counts: bool = False) -> list | None:
    """A block's 90% range with the fit's uncertainty: ``mean`` and its chance-only ``interval``
    (whose width gives the chance spread), every draw's ratio ``r``. With ``poisson_counts`` (a
    constant rate, whose count is Poisson given the model) the mixture is worked out exactly."""
    if mean is None or interval is None or len(interval) != 2:
        return None
    mean = float(mean)
    if not np.isfinite(mean) or mean <= 0:
        return [float(interval[0]), float(interval[1])]
    lo, hi = float(interval[0]), float(interval[1])
    if poisson_counts:
        a, b = _poisson_mixture_range(mean, r)
        return [float(min(a, lo)), float(max(b, hi))]
    sd = max(hi - lo, 0.0) / (2.0 * _Z90)
    dispersion = sd * sd / mean if sd > 0 else 1.0
    samples = np.concatenate([_counts(mean * k, dispersion, SAMPLES_PER_DRAW, rng) for k in r])
    a, b = np.percentile(samples, [5, 95])
    # Never narrower than chance alone.
    return [float(min(a, lo)), float(max(b, hi))]


class _Widened:
    """The widened range of each count, worked out once: the total, a year that covers every period and
    the strategy's own total are the same count, and drawing each again gave 34–46 beside 33–46."""

    def __init__(self, r, rng, poisson_counts: bool):
        self._args = (r, rng, poisson_counts)
        self._seen: dict = {}

    def __call__(self, mean, interval) -> list | None:
        try:
            key = (f"{float(mean):.9g}", *(f"{float(v):.9g}" for v in interval))
        except (TypeError, ValueError):
            return widen(mean, interval, *self._args)
        if key not in self._seen:
            self._seen[key] = widen(mean, interval, *self._args)
        new = self._seen[key]
        return None if new is None else list(new)


def _widen_block(block: dict, widened: _Widened, failure_cost) -> None:
    """A strategy block ({failures, planned, parts, cost?}): its failures widened, and its parts and
    cost moved by the same amount at each end (a failure is a part and the failure cost)."""
    f = block.get("failures")
    if not isinstance(f, dict) or not f.get("interval"):
        return
    new = widened(f.get("expected"), f["interval"])
    if new is None:
        return
    d_lo, d_hi = new[0] - float(f["interval"][0]), new[1] - float(f["interval"][1])
    block["failures"] = {**f, "interval": new}
    parts = block.get("parts")
    if isinstance(parts, dict) and parts.get("interval"):
        block["parts"] = {**parts, "interval": [max(0.0, parts["interval"][0] + d_lo), parts["interval"][1] + d_hi]}
    cost = block.get("cost")
    if isinstance(cost, dict) and cost.get("interval") and failure_cost:
        c = float(failure_cost)
        block["cost"] = {**cost, "interval": [max(0.0, cost["interval"][0] + d_lo * c), cost["interval"][1] + d_hi * c]}


def apply(out: dict, r: np.ndarray, failure_cost=None, poisson_counts: bool = False) -> None:
    """Every range in a plain-life forecast widened for the fit's uncertainty, in place, and the
    forecast marked so (``fit_uncertainty``). ``poisson_counts``: a constant rate's exact
    forecast, whose ranges stay exact (a Poisson mixture over the draws, not sampled)."""
    widened = _Widened(r, np.random.default_rng(SEED + 1), poisson_counts)
    new = widened(out.get("expected"), out.get("interval"))
    if new is not None:
        out["interval"] = new
    if out.get("per_period_interval") and out.get("per_period"):
        out["per_period_interval"] = [widened(m, iv) or iv
                                      for m, iv in zip(out["per_period"], out["per_period_interval"])]
    st = out.get("strategy")
    if isinstance(st, dict):
        for key in ("total",):
            if isinstance(st.get(key), dict):
                _widen_block(st[key], widened, failure_cost)
        for key in ("per_period", "yearly"):
            for block in st.get(key) or []:
                if isinstance(block, dict):
                    _widen_block(block, widened, failure_cost)
    out["fit_uncertainty"] = True
    out["fit_draws"] = int(r.size)
