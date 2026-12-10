"""The next failure of a system that has reached a given age.

Holds the chance of a failure within a further time and the time to the next failure at given
probabilities, with one-sided bounds (delta method for the minimal-repair models, draws of the
life parameters for imperfect repair).
"""

from __future__ import annotations

import numpy as np

from backend.fitting import FitError, _json_safe
from backend.optional import left_out
from backend.stats.recurrent import duane as _duane
from backend.stats.recurrent.intensity import _as_cif_model, _cif_at
from backend.stats.recurrent.live import _is_renewal
from backend.stats.recurrent.models import MODELS
from backend.warn_capture import ignore_warnings

# ---------------------------------------------------------------------------
# A system's next failure under a Poisson-process model (#235)
# ---------------------------------------------------------------------------
def next_failure(model, age, within=None, quantiles=None) -> dict:
    """The next failure of a repairable system at ``age`` under a Poisson-
    process (minimal repair) model, in closed form: the chance it fails
    within ``t`` more is ``1 − exp(−(Λ(age + t) − Λ(age)))``, the ``q``
    quantile of the time to it ``Λ⁻¹(Λ(age) − ln(1 − q)) − age``, and its mean
    ``∫ exp(−(Λ(age + t) − Λ(age))) dt``."""
    from scipy.integrate import quad

    if _is_renewal(model):
        from backend import recurrent_models as extra

        out = extra.renewal_next_failure(model, age, within=within, quantiles=quantiles)
        out["level"] = NEXT_FAILURE_LEVEL
        out["bounds_note"] = _renewal_next_failure_bounds(model, out["age"], out["within"], out["quantiles"])
        return _json_safe(out)
    age = float(age)
    if not np.isfinite(age) or age < 0:
        raise FitError("The age must be zero or a positive time.")
    within = [float(w) for w in (within or [])]
    if any(not np.isfinite(w) or w <= 0 for w in within):
        raise FitError("Each 'within' time must be a positive time ahead.")
    quantiles = [0.1, 0.5, 0.9] if quantiles is None else [float(q) for q in quantiles]
    if any(not 0 < q < 1 for q in quantiles):
        raise FitError("Quantiles must be between 0 and 1 (e.g. 0.5 for the median).")
    model = _as_cif_model(model)
    with np.errstate(all="ignore"):
        lam_a = _cif_at(model, age)
        rocof = float(np.asarray(model.iif(np.array([age])), dtype=float).ravel()[0]) if age > 0 else None

        def ahead(t):
            return _cif_at(model, age + t) - lam_a

        rows = []
        for w in within:
            mu = ahead(w)
            rows.append({"time_ahead": w, "prob_failure": float(-np.expm1(-mu)), "expected_failures": mu})
        qs = []
        targets = np.array([lam_a - np.log1p(-q) for q in quantiles])
        times = np.asarray(model.inv_cif(targets), dtype=float) - age
        for q, t in zip(quantiles, times):
            qs.append({"q": q, "time_ahead": float(t), "age_at": float(t + age)})
        with ignore_warnings():
            mean, _ = quad(lambda t: np.exp(-ahead(t)), 0.0, np.inf, limit=200)
    bounds_note = _next_failure_bounds(model, age, rows, qs)
    return _json_safe({
        "age": age,
        "rocof": rocof,
        "instantaneous_mtbf": (1.0 / rocof) if rocof else None,
        "mean_time_to_next_failure": float(mean),
        "quantiles": qs,
        "within": rows,
        "level": NEXT_FAILURE_LEVEL,
        "bounds_note": bounds_note,
        "assumption": ("Minimal repair: each failure is repaired to the state just before it, so the system's "
                       "failures follow the model's Poisson process from its current age."),
    })


#: The level of the next-failure bounds: one-sided, on the safe side (an
#: upper bound on the chance of a failure, a lower bound on the time to it),
#: as backend.levels has it for a probability of failure and a life.
NEXT_FAILURE_LEVEL = 0.90


def _next_failure_bounds(model, age: float, rows: list, qs: list) -> str:
    """Add the fit's uncertainty to a minimal-repair next failure, in place:
    each ``within`` row's 90% one-sided upper bound on the chance of a
    failure (``prob_failure_upper``) and each quantile's 90% one-sided lower
    bound on the time to it (``time_ahead_lower``). From the same parameter
    draws the Calculator's window range uses (normal on the log scale for a
    positive parameter, from the fit's covariance; a fixed seed, so a repeat
    reads the same): the chance and the time are worked out under each draw
    and the bound is their 90th or 10th percentile. Returns the note the
    result states; a model with no covariance (built from parameters) gets
    no bounds and says why."""
    from backend import recurrent_forecast as rf

    src = rf._same_curve(model)
    model_id = rf.nhpp_id(src)
    P = rf.param_draws(src) if model_id else None
    if P is None:
        return "No bounds: this model has no fit uncertainty (it was built from parameters)."
    fitter = MODELS[model_id]["fitter"]
    hi_q, lo_q = NEXT_FAILURE_LEVEL, 1.0 - NEXT_FAILURE_LEVEL
    probs = np.full((P.shape[0], len(rows)), np.nan)
    times = np.full((P.shape[0], len(qs)), np.nan)
    ahead = np.array([r["time_ahead"] for r in rows], dtype=float)
    targets = np.array([-np.log1p(-q["q"]) for q in qs], dtype=float)
    with ignore_warnings(), np.errstate(all="ignore"):
        for d, row in enumerate(P):
            m = fitter.from_params(list(row))
            lam_a = _cif_at(m, age)
            if ahead.size:
                lam = np.asarray(m.cif(age + ahead), dtype=float).ravel()
                probs[d] = -np.expm1(-(lam - lam_a))
            if targets.size:
                times[d] = np.asarray(m.inv_cif(lam_a + targets), dtype=float).ravel() - age
    for k, r in enumerate(rows):
        v = probs[:, k]
        v = v[np.isfinite(v)]
        r["prob_failure_upper"] = float(np.quantile(v, hi_q)) if v.size else None
    for k, q in enumerate(qs):
        v = times[:, k]
        v = v[np.isfinite(v)]
        q["time_ahead_lower"] = max(0.0, float(np.quantile(v, lo_q))) if v.size else None
    return ("90% one-sided bounds on the safe side (an upper bound on the chance of a failure, a lower bound on the "
            f"time to it), from {P.shape[0]:,} draws of the fitted parameters.")


def _renewal_next_failure_bounds(model, age: float, rows: list, qs: list) -> str:
    """Add the fit's uncertainty to an imperfect-repair (or renewal) model's next failure, in place,
    as :func:`_next_failure_bounds` does for minimal repair: each ``within`` row's 90% one-sided upper
    bound on the chance of a failure and each quantile's 90% one-sided lower bound on the time to it.

    The answer is for a system that has run ``age`` since new (or since its last renewal) with no
    failure since, so no repair has happened yet and the repair parameter (Kijima q, ARA/ARI rho, G1 q)
    doesn't enter: the next failure depends on the life parameters alone. They are drawn from their
    block of the fit's covariance, which carries their correlation with the repair parameter (normal on
    the log scale for a positive parameter, the same 2,000 draws and fixed seed as the minimal-repair
    bounds), the chance and the time worked out under each draw, and the bound is their 90th or 10th
    percentile. Returns the note the result states; a model with no covariance gets no bounds."""
    from backend import recurrent_forecast as rf

    cov = _duane.model_covariance(model)
    p = np.asarray(model.params, dtype=float)
    none = "No bounds: this model has no fit uncertainty (it was built from parameters)."
    if cov is None or cov.shape != (p.size, p.size) or p.size < 2:
        return none
    life, sub = p[1:], cov[1:, 1:]  # the repair parameter leads
    if not np.all(np.isfinite(sub)) or not np.all(np.diag(sub) > 0):
        return none
    logs = life > 0
    J = np.where(logs, 1.0 / np.where(logs, life, 1.0), 1.0)
    sub = sub * np.outer(J, J)
    centre = np.where(logs, np.log(np.where(logs, life, 1.0)), life)
    try:
        z = rf._rng().multivariate_normal(centre, (sub + sub.T) / 2.0, size=rf.DRAWS, check_valid="raise",
                                          method="eigh")
    except (ValueError, np.linalg.LinAlgError):
        return "No bounds: the fit's covariance can't be sampled (it isn't positive definite)."
    draws = np.where(logs, np.exp(z), z)
    spec = model.to_dict()
    ahead = np.array([r["time_ahead"] for r in rows], dtype=float)
    targets = np.array([1.0 - q["q"] for q in qs], dtype=float)  # the survival each quantile is reached at
    probs = np.full((draws.shape[0], ahead.size), np.nan)
    times = np.full((draws.shape[0], targets.size), np.nan)
    horizon = max(float(age), 1.0)
    with ignore_warnings(), np.errstate(all="ignore"):
        for d, row in enumerate(draws):
            try:
                m = type(model).from_dict({**spec, "params": [float(v) for v in row]})
                if ahead.size:
                    sf = np.asarray(m.next_failure_sf(ahead, age=[age]), dtype=float).reshape(-1)
                    probs[d] = 1.0 - sf
                if targets.size:
                    h = horizon
                    for _ in range(40):
                        grid = np.linspace(0.0, h, 2000)
                        sf = np.asarray(m.next_failure_sf(grid, age=[age]), dtype=float).reshape(-1)
                        if sf[-1] < 1e-4:
                            break
                        h *= 2.0
                    if np.all(np.isfinite(sf)):
                        times[d] = np.interp(targets, sf[::-1], grid[::-1])
            except Exception:  # noqa: BLE001 - a draw the model can't take is left out
                left_out("recurrent._renewal_next_failure_bounds")
                continue
    hi_q, lo_q = NEXT_FAILURE_LEVEL, 1.0 - NEXT_FAILURE_LEVEL
    for k, r in enumerate(rows):
        v = probs[:, k]
        v = v[np.isfinite(v)]
        r["prob_failure_upper"] = float(np.quantile(v, hi_q)) if v.size else None
    for k, q in enumerate(qs):
        v = times[:, k]
        v = v[np.isfinite(v)]
        q["time_ahead_lower"] = max(0.0, float(np.quantile(v, lo_q))) if v.size else None
    return ("90% one-sided bounds on the safe side (an upper bound on the chance of a failure, a lower bound on the "
            f"time to it), from {draws.shape[0]:,} draws of the fitted life parameters. With no repair since that "
            "age, the repair parameter doesn't change the next failure, so only the life parameters' uncertainty "
            "enters.")
