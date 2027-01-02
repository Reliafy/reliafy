"""Confidence bands and B-lives of a regression model at chosen covariates (#54).

A parametric regression model (Weibull PH, Lognormal AFT, …) has a
reliability curve for every covariate row, and SurPyval bounds each one:
``cb(x, Z, on, alpha_ci, bound)`` is the Fisher-matrix (Wald) band of a
function at a row ``Z``, ``quantile_cb(p, Z, …)`` bounds its quantiles (the
B-lives) and its mean life is SurPyval's ``mean_tvc`` at that row held
constant (the integral of ``sf`` that a later SurPyval's ``mean(Z)`` runs
too). This module only picks the row and shapes those numbers; it computes
nothing itself.

Cox PH is semi-parametric: its baseline is a step curve estimated from the
failures, with no parameters to carry the uncertainty through, so
Reliafy shows no band or B-lives for it (its ``qf`` is
an event time on a curve that often stops short of 0). The app says so in
words rather than showing nothing.
"""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd
from backend.warn_capture import collect_warnings, ignore_warnings
from backend.optional import left_out

SEMI_PARAMETRIC_NOTE = (
    "No confidence band: Cox PH is semi-parametric, so its baseline is a step curve with no parameters "
    "to carry the uncertainty through.")
SEMI_PARAMETRIC_LIFE_NOTE = (
    "No B-lives: a Cox model's reliability is a step curve that often stops short of 0, so a B-life would "
    "only be one of the failure times. Fit Weibull PH (or another parametric model) on the same covariates "
    "for B-lives and a confidence band.")
STRATIFIED_NOTE = (
    "No confidence band: each stratum of a stratified Cox model has its own step-curve baseline, with no "
    "parameters to carry the uncertainty through.")
NO_MTTF_NOTE = "MTTF: none at these covariates — the model's reliability never falls to 0."
# The regressions of #179 (semi-parametric, shared frailty): the app shows
# bounds on neither their curves nor their quantiles.
NO_BOUNDS_NOTE = (
    "No confidence band: Reliafy doesn't bound this model's curves (a semi-parametric or shared-frailty "
    "regression). Fit Weibull PH (or another parametric model) on the same covariates for a band.")
NO_BOUNDS_LIFE_NOTE = (
    "No B-lives with bounds: Reliafy doesn't bound this model's quantiles (a semi-parametric or "
    "shared-frailty regression). Fit Weibull PH (or another parametric model) on the same covariates for "
    "B-lives and a confidence band.")


# A cure regression whose fit can't carry its uncertainty: the share that can
# ever fail at (or next to) 0% or 100% leaves SurPyval's covariance singular,
# and its Wald bounds come back nan or out of order. No bound, and why.
CURE_LIMIT = 1e-4
CURE_LIMIT_NOTE = ("No bound: the share that can ever fail is at its limit (about {share}), so the fit's "
                   "uncertainty can't be worked out.")
CURE_BASELINE_LIMIT_NOTE = ("No bound: the share that can ever fail with every covariate at 0 is at its limit "
                            "(about {share}), so the fit's uncertainty can't be worked out.")
CURE_SINGULAR_NOTE = ("No bound: the fit's covariance matrix is singular (often because the share that can "
                      "ever fail is at or near its limit), so the fit's uncertainty can't be worked out.")
CURE_BAND_NAN_NOTE = "No band: the fit's uncertainty can't be worked out at these covariates."
B_LIVES_OUT_OF_ORDER_NOTE = ("No bounds on the B-lives: their lower bounds don't rise with the B-level, so the "
                             "fit's uncertainty can't be worked out at these covariates.")


def _is_cure_model(model) -> bool:
    return callable(getattr(model, "susceptible_probability", None)) and callable(
        getattr(model, "cure_probability", None))


def cure_bounds_reason(model, Z: Optional[pd.DataFrame]) -> Optional[str]:
    """Why a cure regression has no bounds at the row ``Z``, in words, or None
    (it has them, or isn't a cure regression): the share that can ever fail
    there is at its limit, or the fit's covariance isn't positive definite."""
    if not _is_cure_model(model):
        return None
    try:
        with np.errstate(all="ignore"), ignore_warnings():
            share = float(np.ravel(np.asarray(model.susceptible_probability(Z), dtype=float))[0])
    except Exception:  # noqa: BLE001 - judged on the covariance alone
        left_out("regression_bands.cure_bounds_reason")
        share = float("nan")
    if np.isfinite(share) and (share >= 1.0 - CURE_LIMIT or share <= CURE_LIMIT):
        return CURE_LIMIT_NOTE.format(share="100%" if share >= 0.5 else "0%")
    # The share with every covariate at 0 at its limit: SurPyval (0.32 on)
    # refuses every Wald bound of the fit then, whatever the row.
    try:
        names = list(model.parameter_names)
        base = float(np.asarray(model.params, dtype=float)[names.index("lfp_p")])
    except Exception:  # noqa: BLE001 - no baseline share to name
        left_out("regression_bands.cure_bounds_reason#2")
        base = float("nan")
    if np.isfinite(base) and (base >= 1.0 - CURE_LIMIT or base <= CURE_LIMIT):
        return CURE_BASELINE_LIMIT_NOTE.format(share="100%" if base >= 0.5 else "0%")
    try:
        with ignore_warnings():
            C = np.asarray(model.covariance(), dtype=float)
        if not np.all(np.isfinite(C)):
            return CURE_SINGULAR_NOTE
        eig = np.linalg.eigvalsh((C + C.T) / 2.0)
    except Exception:  # noqa: BLE001 - no covariance at all
        left_out("regression_bands.cure_bounds_reason#3")
        return CURE_SINGULAR_NOTE
    if eig.size == 0 or eig.max() <= 0 or eig.min() <= 1e-12 * eig.max():
        return CURE_SINGULAR_NOTE
    return None


def band_reason(model, fields: list, values: Optional[dict], cb: np.ndarray) -> Optional[str]:
    """Why a regression's band (from :func:`band`) is withheld, or None. Only
    a cure regression's: its row at the share's limit or a singular
    covariance, or a band that came back nan anywhere."""
    if getattr(model, "app_bounds_reason", None):
        return model.app_bounds_reason  # set at fit time (late entry: fitting.regression.LATE_ENTRY_NOTE)
    if not _is_cure_model(model):
        return None
    reason = cure_bounds_reason(model, covariate_row(fields, values))
    if reason:
        return reason
    if not np.all(np.isfinite(np.asarray(cb, dtype=float))):
        return CURE_BAND_NAN_NOTE
    return None


def _drop_out_of_order_lower(out: dict) -> dict:
    """B-lives whose lower bounds don't rise with the B-level (B1 ≤ B5 ≤ B10 ≤
    B50) are wrong numbers: drop every one, and say why."""
    lives = out.get("b_lives") or []
    lows = [b.get("lower") for b in lives if b.get("lower") is not None]
    if all(a < b for a, b in zip(lows, lows[1:])):
        return out
    out = dict(out)
    out["b_lives"] = [dict(b, lower=None, lower_note=B_LIVES_OUT_OF_ORDER_NOTE) for b in lives]
    out["bounds_note"] = B_LIVES_OUT_OF_ORDER_NOTE
    return out


def is_regression(entry: Optional[dict]) -> bool:
    """A live fitting-cache entry of a regression model (one with covariate
    inputs)."""
    return bool(entry and entry.get("fields"))


#: The regressions the app shows no band or B-lives for (SurPyval's classes of Cox PH and of #179's).
_NO_BANDS = frozenset({"SemiParametricRegressionModel", "AdditiveHazardsModel", "ProportionalOddsModel",
                       "BuckleyJamesModel", "FrailtyModel", "CoxFrailtyModel"})


def has_bands(model) -> bool:
    """Whether SurPyval bounds this regression model's curves: the
    parametric families do; Cox PH (stratified or not) doesn't.

    From 0.36 SurPyval also bounds the semi-parametric and shared-frailty regressions. The app doesn't show
    those yet (the model page, the calculator and the notes say why there is none), so they stay without."""
    if type(model).__name__ in _NO_BANDS:
        return False
    return model is not None and callable(getattr(model, "cb", None)) and callable(
        getattr(model, "quantile_cb", None))


def _is_cox(result: dict) -> bool:
    return (result.get("distribution_id") or "") == "cox_ph"


def _unbounded(result: dict) -> bool:
    """One of the regressions of #179 (semi-parametric, shared frailty), which
    have no band either. The cure regressions are parametric: SurPyval's
    ``MixtureCureModel`` bounds the population's curves (``cb``) and quantiles
    (``quantile_cb``) like any other parametric regression, so they have a
    band and B-lives (a B-life past the share that can ever fail is none)."""
    from backend import more_models

    entry = more_models.REGRESSION.get(result.get("distribution_id") or "")
    return entry is not None and not entry.get("cure")


def _is_cox_model(model) -> bool:
    """A live Cox PH model (stratified or not), as opposed to another model
    without bands."""
    from backend.regression_diagnostics import StratifiedCox

    return isinstance(model, StratifiedCox) or type(model).__name__ == "SemiParametricRegressionModel"


def band_note(model) -> str:
    """Why a live regression model has no band, in words."""
    return SEMI_PARAMETRIC_NOTE if _is_cox_model(model) else NO_BOUNDS_NOTE


def life_note(model) -> str:
    """Why a live regression model has no bounded B-lives, in words."""
    return SEMI_PARAMETRIC_LIFE_NOTE if _is_cox_model(model) else NO_BOUNDS_LIFE_NOTE


def result_has_bands(result: Optional[dict]) -> bool:
    """From a fit payload alone: a regression model with a band and bounded
    B-lives (every parametric family; not Cox PH)."""
    r = result or {}
    return (r.get("kind") == "regression" and not _is_cox(r) and not _unbounded(r)
            and bool(r.get("functions")))


def no_bands_note(result: Optional[dict]) -> Optional[str]:
    """Why a regression fit has no band, in words (None when it has one)."""
    r = result or {}
    if r.get("kind") == "regression" and _unbounded(r):
        return NO_BOUNDS_NOTE
    if r.get("kind") != "regression" or not _is_cox(r):
        return None
    strata = ((r.get("options") or {}).get("cox") or {}).get("strata")
    return STRATIFIED_NOTE if strata else SEMI_PARAMETRIC_NOTE


def notes(result: Optional[dict]) -> dict:
    """``{"bands_note", "life_note"}`` for a regression fit with no band and
    no B-lives (Cox PH): what the calculator and the life card say instead
    of nothing. ``{}`` for any other fit."""
    note = no_bands_note(result)
    if not note:
        return {}
    return {"bands_note": note,
            "life_note": NO_BOUNDS_LIFE_NOTE if _unbounded(result or {}) else SEMI_PARAMETRIC_LIFE_NOTE}


def covariate_row(fields: list, values: Optional[dict]) -> Optional[pd.DataFrame]:
    """The one-row covariate frame for ``values`` (a field left out, blank or
    not a number takes the fit's default), exactly as the calculator's curves
    are evaluated (``fitting.evaluate``)."""
    if not fields:
        return None
    values = values or {}
    row = {}
    for f in fields:
        value = values.get(f["name"], f["default"])
        if value in (None, ""):
            value = f["default"]
        if f.get("type") == "number":
            try:
                value = float(value)
            except (TypeError, ValueError):
                value = float(f["default"])
            if not np.isfinite(value):
                value = float(f["default"])
        else:
            value = str(value)
        row[f["name"]] = [value]
    return pd.DataFrame(row)


def band(model, fields: list, values: Optional[dict], grid: np.ndarray, on: str, alpha_ci: float,
         bound: str) -> np.ndarray:
    """SurPyval's ``cb`` of ``on`` over ``grid`` at the covariate row of
    ``values``: an ``(n, 2)`` array for a two-sided band, else ``(n,)``.

    Where the reliability is pinned at 1 or 0 (t = 0, or before a lifetime's
    support starts) the value is certain, so the bound there is the value
    itself; asking SurPyval at those points only risks a zero variance it
    calls undefined (see ``fitting._cb_off_pinned_points``)."""
    if not has_bands(model):
        raise ValueError(band_note(model))
    Z = covariate_row(fields, values)
    grid = np.asarray(grid, dtype=float)
    shape = (grid.size, 2) if bound == "two-sided" else (grid.size,)
    cure = _is_cure_model(model)
    if cure and cure_bounds_reason(model, Z):
        return np.full(shape, np.nan)  # withheld, and band_reason says why
    with np.errstate(all="ignore"), ignore_warnings():
        sf = np.asarray(model.sf(grid, Z), dtype=float).ravel()
        free = np.isfinite(sf) & (sf > 0) & (sf < 1)
        try:
            if free.all() or not free.any():
                return np.asarray(model.cb(grid, Z, on=on, alpha_ci=alpha_ci, bound=bound), dtype=float)
            inner = np.asarray(model.cb(grid[free], Z, on=on, alpha_ci=alpha_ci, bound=bound), dtype=float)
        except ValueError:
            # SurPyval refuses a cure fit's Wald bounds that mean nothing (0.32 on):
            # no band, and band_reason says why, never an error.
            if cure:
                return np.full(shape, np.nan)
            raise
        value = np.asarray(getattr(model, on)(grid[~free], Z), dtype=float).ravel()
    out = np.empty((grid.size, 2) if inner.ndim == 2 else grid.size, dtype=float)
    out[free] = inner
    out[~free] = value[:, None] if inner.ndim == 2 else value
    return out


def mean_at(model, Z: Optional[pd.DataFrame]):
    """The mean life of a parametric regression model at one covariate row:
    ``model.mean(Z)`` where SurPyval has it, else ``mean_tvc`` along that row
    held constant (SurPyval 0.23 has the path integral, not ``mean(Z)``)."""
    mean = getattr(model, "mean", None)
    if callable(mean):
        return mean(Z)
    from surpyval.univariate.regression.tvc_schedule import StepSchedule

    row = np.asarray(model._prepare_Z(Z), dtype=float).reshape(1, -1)[0]
    return model.mean_tvc(StepSchedule.constant(row))


class AtCovariates:
    """A regression model held at one covariate row, with the univariate
    quantile interface :mod:`backend.life_bounds` reads (``qf``,
    ``quantile_cb``, ``mean``), so the B-lives, MTTF and time at a
    reliability come from the same code as a plain distribution's — each
    value SurPyval's, at that row. A regression model has no ``mean_cb``, so
    its MTTF comes without a bound."""

    method = "MLE"

    def __init__(self, model, Z: Optional[pd.DataFrame]):
        self._model = model
        self._Z = Z
        # Read by backend.life_bounds: a cure fit that can't carry its uncertainty has no bounds.
        self.app_bounds_reason = cure_bounds_reason(model, Z) or getattr(model, "app_bounds_reason", None)

    def qf(self, p):
        return self._model.qf(np.atleast_1d(np.asarray(p, dtype=float)), self._Z)

    def sf(self, x):
        """Reliability at this row (the conditional reliability given a survived age reads it)."""
        return self._model.sf(np.atleast_1d(np.asarray(x, dtype=float)), self._Z)

    def quantile_cb(self, p, alpha_ci=0.05, bound="two-sided"):
        p = np.atleast_1d(np.asarray(p, dtype=float))
        try:
            return self._model.quantile_cb(p, self._Z, alpha_ci=alpha_ci, bound=bound)
        except ValueError:
            # SurPyval refuses a cure fit's Wald bounds that mean nothing: no bound, and why.
            if not _is_cure_model(self._model):
                raise
            self.app_bounds_reason = self.app_bounds_reason or CURE_BAND_NAN_NOTE
            return np.full((p.size, 2) if bound == "two-sided" else p.size, np.nan)

    def mean(self):
        with collect_warnings() as caught:
            value = float(np.ravel(np.asarray(mean_at(self._model, self._Z), dtype=float))[0])
        # An additive-hazards row whose reliability never reaches 0 has no
        # finite mean, whatever number the integral stopped at.
        if any("has not fallen to 0" in str(w.message) for w in caught):
            return float("inf")
        return value


def life_answer(model, fields: list, body: Optional[dict], no_finite_maximum: bool = False) -> dict:
    """:func:`backend.life_bounds.answer` for a regression model at the
    covariate row ``body["covariates"]`` (the fit's defaults for any left
    out), echoed back as ``covariates``. Raises ValueError for Cox PH (no
    B-lives, by design) and on a bad request."""
    from backend import life_bounds

    if not has_bands(model):
        raise ValueError(life_note(model))
    body = dict(body or {})
    Z = covariate_row(fields, body.pop("covariates", None))
    out = life_bounds.answer(AtCovariates(model, Z), body, no_finite_maximum=no_finite_maximum)
    if Z is not None:
        out["covariates"] = {k: (v[0].item() if hasattr(v[0], "item") else v[0])
                             for k, v in Z.to_dict("list").items()}
    if out.get("b_lives"):
        out = _drop_out_of_order_lower(out)
    mttf = out.get("mttf")
    if mttf is not None and mttf.get("value") is None and out.get("b_lives"):
        out["mttf_note"] = NO_MTTF_NOTE
    return out
