"""The optimal overhaul interval of a repairable system under minimal repair,
from a fitted recurrent model (split out of ``recurrent.py``, which re-exports it)."""

from __future__ import annotations

import numpy as np

from backend.optional import left_out
from backend.recurrent import (
    _OVERHAUL_GRID_POINTS, FitError, _as_cif_model, _cif_at, _growth_exponent, _is_log_linear, _json_safe,
    _positive, beyond_data, refuse_falling,
)


def renewed_at_end(rep, data_end, best: float) -> dict | None:
    """Renewed at the age its record ends at (its age now, when it's still running): the cost rate, and
    how much above the lowest it is (%)."""
    if data_end is None or not np.isfinite(float(data_end)) or float(data_end) <= 0:
        return None
    with np.errstate(all="ignore"):
        g = float(rep.cost_rate(float(data_end)))
    return {"t": float(data_end), "cost_rate": g, "above_pct": (g - best) / best * 100.0} if np.isfinite(g) else None


def repairs_only(model, cost_repair: float, horizon: float, best: float) -> dict:
    """Never renewed: the repairs' cost rate over ``horizon`` (it has no long-run value when the failures keep
    coming faster), and how much of it renewing at the best interval takes off (%)."""
    with np.errstate(all="ignore"):
        g = cost_repair * _cif_at(model, horizon) / horizon
    return {"horizon": horizon, "cost_rate": g, "saving_pct": (g - best) / g * 100.0 if g > 0 else None}


def failure_limit(rep) -> dict:
    """The best plan that counts failures instead of time: repair, then renew at the n-th failure (the best n),
    with its cost rate and when that failure comes, on average (RePyability's failure-limit policy)."""
    p = rep.optimal_failure_limit_policy()
    n = int(p.failure_count)
    at = float(rep.expected_time_to_nth_failure(n))
    return {"failure_count": n, "cost_rate": float(p.cost_rate), "expected_time": at if np.isfinite(at) else None}


def _limit_or_none(rep) -> dict | None:
    """``failure_limit``, or None where it can't be worked out: the best interval stands without it."""
    try:
        with np.errstate(all="ignore"):
            return failure_limit(rep)
    except (ValueError, ArithmeticError):
        return None


def optimal_overhaul(model_or_params, cost_repair, cost_overhaul, t_max=None, horizon=None,
                     data_end=None) -> dict:
    """Optimal overhaul interval for a repairable system under minimal repair.

    Between overhauls each failure is minimally repaired (cost ``cost_repair``,
    "as bad as old"); an overhaul (cost ``cost_overhaul``) restores the system
    to as-good-as-new. Overhauling every ``T`` makes each cycle a renewal cycle,
    so the long-run cost rate is ``g(T) = (cr·Λ(T) + co) / T`` with ``Λ`` the
    model's cumulative intensity. RePyability's ``Repairable`` minimises it.

    A finite optimum exists only when the system deteriorates (Λ grows
    super-linearly, β > 1); otherwise ``g`` keeps falling as ``T`` grows and
    ``optimal`` is ``None`` with a ``reason``.

    "Never overhaul" has no finite long-run rate when β > 1 — the repair rate
    grows without bound, so ``g(T) → ∞``. It is reported instead as the
    repairs-only cost rate ``cr·Λ(H)/H`` averaged over a horizon ``H``
    (``horizon`` if given, else the curve's end ``t_max``, default 3·T*).
    For β < 1 its limit is 0; for an HPP it is ``cr·λ``.
    """
    from repyability.repairable import Repairable

    cr = _positive(cost_repair, "Repair cost")
    co = _positive(cost_overhaul, "Overhaul cost")
    if co <= cr:
        # The maths only needs co > 0, but RePyability's minimal-repair policy
        # requires co > cr: if an overhaul costs no more than a repair you'd
        # simply overhaul at every failure rather than repair.
        raise FitError("Overhaul cost must be greater than the repair cost (otherwise just overhaul at every failure).")
    t_max = _positive(t_max, "Chart horizon") if t_max is not None else None
    horizon = _positive(horizon, "Horizon") if horizon is not None else None

    model = _as_cif_model(model_or_params)
    refuse_falling(model)
    shape, t_ref = _growth_exponent(model)
    base = {"cost_repair": cr, "cost_overhaul": co, "shape": shape}

    def _none(reason: str, limit):
        return _json_safe({**base, "optimal": None, "reason": reason,
                           "never_overhaul": {"limit_cost_rate": limit}})

    if _is_log_linear(model):
        # Cox-Lewis, λ(t) = exp(α + β·t): no constant shape. Its slope β decides —
        # rising intensity (β > 0) always has a finite optimum.
        slope = float(np.asarray(model.params, dtype=float)[1])
        base = {**base, "shape": None, "log_linear_slope": slope}
        if not np.isfinite(slope):
            return _none("The model's slope can't be evaluated, so no overhaul interval can be computed.", None)
        if slope < -1e-12:
            return _none(
                f"The failure intensity is decreasing (log-linear slope β = {slope:.3g} < 0): failures get rarer "
                "with age, so an overhaul never pays — the cost rate keeps falling the longer you run between "
                "overhauls.", 0.0)
        if slope <= 1e-12:
            return _none(
                "The failure intensity is constant (slope β = 0): an overhaul doesn't lower the failure rate, so it "
                "only adds cost. Repair on failure; don't overhaul.", cr * _cif_at(model, t_ref) / t_ref)
    elif not np.isfinite(shape):
        return _none("The model's cumulative intensity can't be evaluated, so no overhaul interval can be computed.", None)
    elif shape < 1.0 - 1e-6:
        return _none(
            f"The failure intensity is decreasing (β = {shape:.3g} < 1): failures get rarer with age, so an "
            "overhaul never pays — the cost rate keeps falling the longer you run between overhauls.", 0.0)
    elif shape <= 1.0 + 1e-6:
        return _none(
            "The failure intensity is constant (β = 1, e.g. HPP): an overhaul doesn't lower the failure rate, "
            "so it only adds cost. Repair on failure; don't overhaul.", cr * _cif_at(model, t_ref) / t_ref)

    rep = Repairable(model)
    rep.set_repair_and_overhaul_costs(cr, co)
    with np.errstate(all="ignore"):  # the search can overflow a log-linear Λ far out
        policy = rep.optimal_overhaul_policy()
    t_star = float(policy.interval)
    if not np.isfinite(t_star) or t_star <= 0:
        return _none("Overhauling never pays for this model: the cost rate keeps falling the longer you run.",
                     float(policy.cost_rate))
    g_star = float(rep.cost_rate(t_star))

    # Chart grid: always show the minimum and the rise after it, and start at
    # 0.1·T* so the co/T blow-up near zero doesn't flatten the curve.
    t_hi = max(t_max if t_max is not None else 3.0 * t_star, 1.5 * t_star)
    grid = np.linspace(0.1 * t_star, t_hi, _OVERHAUL_GRID_POINTS)
    with np.errstate(all="ignore"):
        curve = np.asarray(rep.cost_rate(grid), dtype=float)

    h = horizon if horizon is not None else t_hi
    never = repairs_only(model, cr, h, g_star)

    try:  # the optimum's 90% range from the fit's uncertainty (a fit to data only)
        from backend.recurrent_forecast import overhaul_range

        spread = (overhaul_range(model_or_params, cr, co) if not isinstance(model_or_params, dict)
                  else {"ci": None, "reason": "No range: built from parameters, so there's no fit uncertainty."})
    except Exception:  # noqa: BLE001 - the optimum stands without its range
        left_out("recurrent.optimal_overhaul")
        spread = {"ci": None, "reason": "No range could be worked out for this fit."}
    return _json_safe({
        **base,
        "interval_range": spread,
        "beyond_data": beyond_data(t_star, data_end),
        "at_end": renewed_at_end(rep, data_end, g_star),
        "failure_limit": _limit_or_none(rep),
        "optimal": {
            "interval": t_star,
            "cost_rate": g_star,
            "expected_failures_per_cycle": _cif_at(model, t_star),
        },
        "never_overhaul": {"horizon": h, "cost_rate": never["cost_rate"], "limit_cost_rate": None},  # unbounded as T → ∞
        "saving_pct": never["saving_pct"],
        "curve": {"t": grid.tolist(), "cost_rate": curve.tolist()},
    })

