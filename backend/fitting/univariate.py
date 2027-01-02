"""Fits without covariates: a distribution, a discrete distribution, a non-parametric
estimate.
"""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from backend import fit_state, gof_test, levels, np_life, param_intervals
from backend.method_labels import note_fit
from backend.errors import client_message
from backend.warn_capture import collect_warnings

from backend.fitting.common import FitError
from backend.fitting.distributions import DISCRETE, DISTRIBUTIONS, NONPARAMETRIC
from backend.fitting.store import _store_model, surpyval_unit
from backend.fitting.censoring import check_fittable, uses_codes
from backend.fitting.messages import (
    NO_FINITE_MAXIMUM, _fit_failure_hint, _short_reason, below_zero_warning, data_warnings, local_maximum_note,
    no_maximum_notice,
    nonparametric_range_message, reissue_deprecations, without_intervals,
)
from backend.fitting.inputs import build_fit_inputs
from backend.fitting.covariance import _ensure_covariance, _params_with_uncertainty, extra_share_intervals
from backend.fitting.curves import FUNCTIONS, _function_curves, _shape_plot
from backend.fitting.metrics import _goodness_of_fit, _life_metrics, _life_table, _randomness_verdict
from backend.fitting.options import (
    CRITERIA, CRITERION_KEY, DEFAULT_CRITERION, DEFAULT_FIT_METHOD, DEFAULT_MPP_DIRECTION, DEFAULT_MPP_POSITION,
    mpp_words,
)
from backend.fitting.results import _EXTRA_LABELS, _extract_extras
from backend.fitting.best import _criteria, _failure_count, _param_count, best_fit_guidance
from backend.optional import left_out


def _fit_distribution(
    distribution: str, df: pd.DataFrame, mapping: dict, options: Optional[dict] = None, *,
    unit: Optional[str] = None,
) -> dict:
    entry = DISTRIBUTIONS[distribution]
    dist = entry["dist"]
    options = options or {}

    try:
        kwargs = build_fit_inputs(df, mapping)
        check_fittable(kwargs, entry["name"], uses_codes(df, mapping))
        for key in ("offset", "zi", "lfp", "fixed", "how", "heuristic", "rr"):
            if options.get(key):
                kwargs[key] = options[key]
        if kwargs.get("fixed") and "p" in kwargs["fixed"]:
            # Reliafy's "p" is SurPyval 0.23's ``lfp_p`` (#608).
            kwargs["fixed"] = {("lfp_p" if k == "p" else k): v for k, v in kwargs["fixed"].items()}
        # Some fitters (MPS in particular) warn that the optimisation failed and
        # then return numbers anyway. Silently handing those to a user is worse
        # than the fit being unavailable, so capture and report it.
        with collect_warnings() as caught:
            model = note_fit(dist.fit(**kwargs, unit=surpyval_unit(unit)), kwargs.get("how"))
        reissue_deprecations(caught)
        # No finite maximum (#230): say which parameter runs off, and why.
        no_max = no_maximum_notice(model, caught)
        # SurPyval 0.22 records whether every likelihood fit reached a verified
        # maximum (``model.maximum``); its warning's wording is no longer
        # "... FAILED ...". Older fits only had the warning text.
        # Only a likelihood fit has a maximum to miss: MPS / MPP / MOM fits
        # report "not applicable" (they were flagged as failed before #230).
        unverified = getattr(model, "maximum", "verified") in ("unverified", NO_FINITE_MAXIMUM)
        fit_warning = next(
            (str(w.message) for w in caught
             if "FAILED" in str(w.message).upper() or "verified maximum" in str(w.message)), None
        )
        if unverified and not fit_warning:
            fit_warning = "The maximum-likelihood search did not reach a verified maximum."
        # Backfill the covariance when SurPyval's Hessian came out non-finite
        # (otherwise the confidence band would be all-NaN).
        _ensure_covariance(model)

        # Left (c=-1) and interval (c=2) censoring, and right truncation,
        # require the Turnbull estimator for the empirical plotting positions.
        c = np.asarray(model.data["c"])
        t = model.data.get("t")
        right_truncated = t is not None and np.any(np.isfinite(np.asarray(t, dtype=float)[..., -1]))
        heuristic = ("Turnbull" if np.any((c == -1) | (c == 2)) or right_truncated
                     else options.get("heuristic") or "Nelson-Aalen")  # an MPP fit's points are its own
        plot = _shape_plot(model, dist, heuristic=heuristic)
        curves = _function_curves(model)
        gof = _goodness_of_fit(model)
    except FitError:
        raise
    except Exception as exc:
        raise FitError(_fit_failure_hint(
            exc, kwargs, entry["name"], getattr(dist, "support", (0.0, np.inf)),
            bool(options.get("offset")), uses_codes(df, mapping))) from exc

    param_names = (
        getattr(model, "parameter_names", None)
        or getattr(dist, "parameter_names", None)
        or [f"p{i}" for i in range(len(model.params))]
    )
    params = param_intervals.without_end_intervals(
        distribution, _params_with_uncertainty(model, param_names, param_intervals.bounds_of(dist)))
    if no_max:
        params = without_intervals(params)

    # Stash the live model so its confidence bounds can be recomputed on demand
    # (configurable level / bound) over the same grid the curves use.
    cache_id = _store_model(model, np.asarray(curves["x"], dtype=float), [])
    result = {
        "distribution": entry["name"],
        "distribution_id": distribution,
        "kind": "distribution",
        "params": params,
        "n": int(np.sum(model.data["n"])),
        "plot": plot,
        "functions": {"meta": FUNCTIONS, "curves": curves, "model_id": cache_id},
        "gof": gof,
    }
    how = (options or {}).get("how")
    if how and how != DEFAULT_FIT_METHOD and gof:
        # Not a maximum-likelihood fit (MPS, MPP, MSE, MOM): its log-likelihood and the criteria on it
        # are taken at estimates the likelihood didn't choose, so they rank fits by the same method on
        # the same data only (ANA-DAT-01: an MPS fit's AIC 445.9 sat beside a Lognormal MLE's 451.8).
        gof = [{**g, "label": f"{g['label']} ({how})", "method": how} for g in gof]
        result["gof"] = gof
        result["gof_note"] = (f"Fitted by {how}, not maximum likelihood: these figures are not comparable with "
                              "maximum-likelihood fits' (compare them only with other "
                              f"{how} fits on the same data).")
    if options:
        # Extra fitted quantities ride separately from ``params`` so every
        # downstream ``from_params(values)`` reconstruction stays valid; the
        # extras are re-applied via keyword arguments where models are rebuilt.
        extras = _extract_extras(model, options)
        if extras:
            result["extras"] = extras
            shares = {} if no_max else extra_share_intervals(model)
            result["extra_params"] = [
                {"name": _EXTRA_LABELS[k], "value": v, **shares.get(k, {})} for k, v in extras.items()
            ]
        result["options"] = {
            k: options[k] for k in ("offset", "zi", "lfp", "fixed", "how", "heuristic", "rr")
            if options.get(k)
        }
        if mpp_words(options):
            result["mpp"] = {"plotting_position": options.get("heuristic") or DEFAULT_MPP_POSITION,
                             "regression": options.get("rr") or DEFAULT_MPP_DIRECTION, "words": mpp_words(options)}
    result["maximum"] = fit_state.state(model)
    if not no_max:
        # Does the distribution describe the data at all? (AIC only ranks.) The Anderson-Darling statistic only:
        # its p-value refits the model up to 200 times, so it is asked for separately, never inside a fit.
        gt = gof_test.at_fit(model)
        if gt is not None:
            result["gof_test"] = gt
    if no_max:
        result["no_finite_maximum"] = no_max
        fit_warning = f"{no_max['message']} {no_max['suggestion']}"
        result["fit_warning"] = fit_warning
        if result.get("plot"):
            # The band comes from the same meaningless covariance.
            result["plot"] = {**result["plot"], "bounds": None}
    elif fit_warning:
        result["fit_warning"] = (
            f"{fit_warning.strip()} The parameters below came back from a fit the "
            "optimiser reported as failed — check them against another method "
            "before relying on them."
        )
    # Explicit flag for programmatic callers: the headline numbers above come
    # from a fit that didn't converge (fit_warning says why).
    result["fit_ok"] = not fit_warning
    notes = data_warnings(kwargs, distribution)
    below = below_zero_warning(model, dist, entry["name"], kwargs, unit)
    if below:
        notes = [*notes, below]
    local = local_maximum_note(model, caught, entry["name"], unit)
    if local:
        notes = [*notes, local]
    if notes:
        result["warnings"] = notes
    randomness = _randomness_verdict(distribution, params)
    if randomness is not None:
        if fit_warning:
            # #215: no verdict from parameters the optimiser didn't settle on.
            randomness = {**randomness, "verdict": "inconclusive",
                          "reason": "The fit didn't converge, so its shape says nothing about the failure "
                                    "pattern."}
        result["randomness"] = randomness
    return result


# Value-axis columns for a discrete fit (event, interval and truncation
# bounds). All must land on the positive integers; ``n`` is a repeat count and
# is integer by construction, so it's not checked here.
_DISCRETE_AXIS_KEYS = ("x", "xl", "xr", "tl", "tr")


def _validate_discrete_inputs(kwargs: dict) -> None:
    """Discrete distributions live on the positive integers {1, 2, 3, ...}.

    SurPyval accepts floating-point values without complaint and would silently
    fit nonsense, so reject non-integer or sub-1 values up front with a clear
    message (the caller can pick a continuous distribution instead).
    """
    for key in _DISCRETE_AXIS_KEYS:
        if key not in kwargs:
            continue
        arr = np.asarray(kwargs[key], dtype=float)
        arr = arr[np.isfinite(arr)]
        if arr.size == 0:
            continue
        non_integer = np.unique(arr[np.mod(arr, 1) != 0])
        if non_integer.size:
            examples = ", ".join(f"{v:g}" for v in non_integer[:3])
            raise FitError(
                "Discrete distributions need whole-number counts — cycles, shocks "
                f"or demands to failure. Found non-integer values ({examples}). "
                "Round the data to whole numbers, or choose a continuous distribution."
            )
        if np.any(arr < 1):
            raise FitError(
                "Discrete distributions count from 1 (the first cycle or demand); "
                "values below 1 aren't supported. Shift a zero-based count by 1."
            )


def _fit_discrete_best(df: pd.DataFrame, mapping: dict, options: Optional[dict] = None, *,
                       unit: Optional[str] = None) -> dict:
    """Best fit for count data: every discrete model fitted to the same counts and ranked by AIC (or the
    criterion asked for), best first, with the same table, deltas, guidance and list of what couldn't be
    fitted as Best fit for times. The winner's payload is its own discrete fit."""
    options = dict(options or {})
    criterion = options.pop(CRITERION_KEY, None) or DEFAULT_CRITERION
    if any(options.get(k) for k in ("offset", "zi", "lfp", "fixed", "how", "include_mixtures")):
        raise FitError("Best fit for counts compares the discrete models as they are: drop the fit options.")
    try:
        kwargs = build_fit_inputs(df, mapping)
        _validate_discrete_inputs(kwargs)
    except FitError:
        raise
    except Exception as exc:
        raise FitError(str(exc) or f"{type(exc).__name__}") from exc
    ranking, failed = [], []
    for dist_id, entry in DISCRETE.items():
        try:
            with collect_warnings():
                model = note_fit(entry["dist"].fit(**kwargs))
            scores = _criteria(_goodness_of_fit(model))
        except Exception as exc:  # noqa: BLE001 - skipped, and listed
            left_out("fitting.univariate._fit_discrete_best")
            failed.append({"id": dist_id, "name": entry["name"], "reason": _short_reason(
                client_message(exc).splitlines() or [type(exc).__name__])})
            continue
        if criterion not in scores:
            failed.append({"id": dist_id, "name": entry["name"], "reason": f"no finite {criterion.upper()}"})
            continue
        ranking.append({"id": dist_id, "name": entry["name"], "k": _param_count(model, kwargs), **scores})
    if not ranking:
        raise FitError("None of the discrete models could be fitted to these counts.")
    ranking.sort(key=lambda r: r[criterion])
    result = _fit_discrete(ranking[0]["id"], df, mapping, unit=unit)
    top = float(ranking[0][criterion])
    for row in ranking:
        row["delta"] = float(row[criterion]) - top
    result["selection"] = {"criterion": criterion, "criterion_label": CRITERIA[criterion], "candidates": ranking,
                           "guidance": best_fit_guidance(ranking, criterion, _failure_count(kwargs))}
    if failed:
        result["selection"]["failed"] = failed
    return result


def _fit_discrete(distribution: str, df: pd.DataFrame, mapping: dict, *, unit: Optional[str] = None) -> dict:
    """Fit a discrete lifetime distribution (Discrete Weibull / Geometric /
    Negative Binomial) to whole-count data.

    Same estimation machinery as the continuous distributions — fitted
    parameters (with confidence intervals), reliability functions and
    goodness-of-fit — but discrete models carry no probability-paper
    transforms, so there's no probability plot. Life metrics (median / MTTF /
    B10) come through as for any other model.
    """
    entry = DISCRETE[distribution]
    dist = entry["dist"]
    try:
        kwargs = build_fit_inputs(df, mapping)
        _validate_discrete_inputs(kwargs)
        model = note_fit(dist.fit(**kwargs, unit=surpyval_unit(unit)))
        curves = _function_curves(model)
        gof = _goodness_of_fit(model)
        metrics = _life_metrics(model)
    except Exception as exc:
        raise FitError(str(exc) or f"{type(exc).__name__}") from exc

    param_names = (
        getattr(model, "parameter_names", None)
        or getattr(dist, "parameter_names", None)
        or [f"p{i}" for i in range(len(model.params))]
    )
    params = _params_with_uncertainty(model, param_names, param_intervals.bounds_of(dist))
    counts = _discrete_counts(model)

    cache_id = _store_model(model, np.asarray(curves["x"], dtype=float), [])
    return {
        **({"counts": counts} if counts else {}),
        "distribution": entry["name"],
        "distribution_id": distribution,
        "kind": "discrete",
        "params": params,
        "n": int(np.sum(model.data["n"])),
        "plot": None,
        "functions": {"meta": FUNCTIONS, "curves": curves, "model_id": cache_id},
        "gof": gof,
        "metrics": metrics,
    }


#: The most counts a discrete fit's count table carries; past it, only the
#: counts at which units failed.
_COUNT_TABLE_MAX = 120


def _discrete_counts(model) -> dict | None:
    """Observed against expected failures at each count, for a discrete fit's
    "Chance by count" chart and its check: at each count ``k``, the units
    still at risk (not failed or stopped before ``k``), the failures there,
    the failures the model expects (at risk times its chance of failing at
    ``k`` given it got that far), the model's chance of failing at exactly
    ``k`` and the data's own (the Kaplan-Meier step at ``k``). Right-censored
    and exact counts only; None otherwise or when it can't be had."""
    try:
        data = model.data
        x = np.asarray(data["x"], dtype=float).reshape(-1)
        c = np.asarray(data["c"], dtype=float).reshape(-1)
        n = np.asarray(data["n"], dtype=float).reshape(-1)
        if x.size == 0 or x.size != c.size or np.any(~np.isin(c, (0, 1))):
            return None
        failed_at = sorted({int(v) for v in x[c == 0]})
        top = int(np.nanmax(x))
        ks = list(range(1, top + 1)) if top <= _COUNT_TABLE_MAX else failed_at
        if not ks:
            return None
        k = np.asarray(ks, dtype=float)
        at_risk = np.array([n[x >= v].sum() for v in k])
        failed = np.array([n[(x == v) & (c == 0)].sum() for v in k])
        with np.errstate(all="ignore"):
            pmf = np.asarray(model.df(k), dtype=float)
            before = np.asarray(model.sf(k - 1), dtype=float)
            expected = np.where(before > 0, at_risk * pmf / before, np.nan)
            S = np.cumprod(np.where(at_risk > 0, 1.0 - failed / at_risk, 1.0))
        observed = np.concatenate([[1.0], S[:-1]]) - S

        def clean(arr):
            return [None if not np.isfinite(v) else float(v) for v in arr]

        return {"k": [int(v) for v in k], "at_risk": clean(at_risk), "failed": clean(failed),
                "expected": clean(expected), "pmf": clean(pmf), "observed": clean(observed)}
    except Exception:  # noqa: BLE001 - a check, never a reason to fail the fit
        left_out("fitting.univariate._discrete_counts")
        return None


def _fit_nonparametric(distribution: str, df: pd.DataFrame, mapping: dict, *, unit: Optional[str] = None) -> dict:
    """Fit a non-parametric survival estimator (KM/NA/FH/Turnbull).

    Produces an empirical step survival curve with confidence bounds instead
    of fitted parameters — no probability plot, no goodness-of-fit. The
    reliability functions (sf/ff via interpolation) and life metrics are
    still available, so the model reads back like any other in the calculator.
    """
    entry = NONPARAMETRIC[distribution]
    est = entry["est"]
    try:
        kwargs = build_fit_inputs(df, mapping)
    except FitError:
        raise
    except Exception as exc:
        raise FitError(str(exc) or f"{type(exc).__name__}") from exc
    if distribution != "turnbull" and np.isin(np.asarray(kwargs.get("c", []), dtype=float), (2, -1)).any():
        # Said in plain words, not the library's "c=2".
        raise FitError(f"{entry['name']} needs exact failure times. Here some units were found failed between two "
                       "inspections (or at the first one), so use Turnbull, which reads failures between two "
                       "times, or fit a distribution such as Weibull.")
    refused = nonparametric_range_message(kwargs, entry["name"])
    if refused:
        raise FitError(refused)
    try:
        model = note_fit(est.fit(**kwargs, **entry.get("fit_kwargs", {}), unit=surpyval_unit(unit)))
        xs = np.asarray(model.x, dtype=float)
        R = np.asarray(model.R, dtype=float)
        try:
            cb = np.asarray(model.cb(model.x, on="sf", alpha_ci=levels.ALPHA), dtype=float)
            lower, upper = cb[:, 0], cb[:, 1]
        except Exception:  # not all estimators expose bounds for all data
            left_out("fitting.univariate._fit_nonparametric")
            lower = upper = np.full_like(R, np.nan)
        curves = _function_curves(model)
        metrics = _life_metrics(model)
    except Exception as exc:
        raise FitError(str(exc) or f"{type(exc).__name__}") from exc

    finite = np.isfinite(xs)
    # Stash the live estimator so downstream consumers (RBD) can resolve it via
    # the same refit-on-demand path regression models use (get_live_model).
    cache_id = _store_model(model, np.asarray(curves["x"], dtype=float), [])
    return {
        "distribution": entry["name"],
        "distribution_id": distribution,
        "kind": "nonparametric",
        "params": [],
        "n": int(np.asarray(model.data["n"]).sum()) if hasattr(model, "data") else int(finite.sum()),
        "estimate": {
            "x": [float(v) for v in xs[finite]],
            "R": [float(v) for v in R[finite]],
            "cb_lower": [None if not np.isfinite(v) else float(v) for v in lower[finite]],
            "cb_upper": [None if not np.isfinite(v) else float(v) for v in upper[finite]],
            # The life table on the model page's Data tab: units at risk and
            # failing at each time (absent where the estimator has none).
            **_life_table(model, finite),
            # #85: simultaneous 90% bands, for the plot's whole-curve toggle.
            "bands": np_life.bands(model),
            "level": levels.LEVEL,  # the pointwise and whole-curve bands, two-sided
        },
        "functions": {"meta": FUNCTIONS, "curves": curves, "model_id": cache_id},
        "gof": [],
        "metrics": metrics,
    }
