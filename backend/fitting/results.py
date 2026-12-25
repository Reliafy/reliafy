"""A fit as a result: JSON-safe values, parameters by distribution id, a model from its
parameters, per-demand results and the extra fitted quantities.
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np
import pandas as pd
from surpyval import Binomial
from surpyval import success_run as _success_run

from backend import exact_exponential, levels, life_bounds
from backend.method_labels import hides_solver_names, note_fit

from backend.fitting.common import FitError
from backend.fitting.distributions import DISCRETE, DISTRIBUTIONS
from backend.fitting.store import model_unit, surpyval_unit
from backend.fitting.curves import FUNCTIONS, _function_curves
from backend.fitting.metrics import _randomness_verdict


def _json_safe(value):
    """Recursively replace non-finite floats (NaN, ±inf) with ``None`` so the
    payload is valid JSON (``json.dumps`` with ``allow_nan=False``)."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, np.floating):
        f = float(value)
        return f if math.isfinite(f) else None
    if isinstance(value, np.integer):
        return int(value)
    return value


def resolve_distribution_id(name: str) -> str:
    """Map a SurPyval distribution name (or a Reliafy id) to a Reliafy id.

    Accepts 'Weibull', 'weibull', 'LogNormal', 'lognormal', 'ExpoWeibull',
    'expo_weibull', etc. Raises FitError for anything unsupported.
    """
    if not name:
        raise FitError("No distribution given.")
    key = str(name).strip().lower().replace(" ", "_")
    if key in DISTRIBUTIONS:
        return key
    aliases = {
        "expoweibull": "expo_weibull",
        "exponentiatedweibull": "expo_weibull",
        "log_normal": "lognormal",
        "log_logistic": "loglogistic",
    }
    if key in aliases:
        return aliases[key]
    # Match by the human name of each distribution ("Weibull" -> "weibull").
    for did, entry in DISTRIBUTIONS.items():
        if entry["name"].lower().replace(" ", "_") == key:
            return did
    raise FitError(
        f"'{name}' isn't a supported plain distribution. Supported: "
        f"{', '.join(DISTRIBUTIONS)}."
    )


def param_values(distribution_id: str, params: list, where: str = "") -> list[float]:
    """Parameter values of ``params`` in the distribution's own SurPyval order.

    ``params`` is a list of ``{name, value}``. Named parameters must use the
    distribution's SurPyval names (any order, case-insensitive) — an
    unrecognised name such as ``mttf`` or ``scale`` is refused rather than
    read by position, which would silently put the value in the wrong slot.
    A list with no names at all is taken in order (the /api/v1 shorthand
    ``[1200, 2.5]``) but must then have exactly one value per parameter.
    Raises :class:`FitError` naming the valid parameters.
    """
    entry = DISTRIBUTIONS.get(distribution_id) or DISCRETE.get(distribution_id)
    if entry is None:
        raise FitError(
            f"'{distribution_id}' isn't a supported plain distribution. "
            f"Supported: {', '.join(DISTRIBUTIONS)}."
        )
    names = list(getattr(entry["dist"], "parameter_names", []) or [])
    prefix = f"{where}: " if where else ""
    takes = f"{entry['name']} takes the parameters {', '.join(names)}"
    params = list(params or [])
    if not params:
        raise FitError(f"{prefix}no parameter values supplied — {takes}.")

    def number(p) -> float:
        # A bare number (the shorthand [1200, 2.5]) or {"name", "value"}.
        label = p.get("name", "?") if isinstance(p, dict) else "?"
        try:
            v = float(p["value"] if isinstance(p, dict) else p)
        except (KeyError, TypeError, ValueError):
            raise FitError(f"{prefix}parameter '{label}' must be a number.") from None
        if not math.isfinite(v):
            raise FitError(f"{prefix}parameter '{label}' must be a finite number.")
        return v

    named = [p for p in params if isinstance(p, dict) and p.get("name") not in (None, "")]
    if not named:
        values = [number(p) for p in params]
        if names and len(values) != len(names):
            raise FitError(f"{prefix}{takes} ({len(names)} values), got {len(values)}.")
        return values
    if len(named) != len(params):
        raise FitError(f"{prefix}give every parameter a name, or none — {takes}.")

    lookup = {n.lower(): n for n in names}
    given: dict[str, float] = {}
    unknown = []
    for p in named:
        key = lookup.get(str(p["name"]).strip().lower())
        if key is None:
            unknown.append(str(p["name"]))
            continue
        if key in given:
            raise FitError(f"{prefix}parameter '{key}' is given twice.")
        given[key] = number(p)
    missing = [n for n in names if n not in given]
    if unknown or missing:
        problem = "; ".join(filter(None, (
            f"unknown: {', '.join(unknown)}" if unknown else "",
            f"missing: {', '.join(missing)}" if missing else "",
        )))
        raise FitError(f"{prefix}{takes} (SurPyval names) — {problem}.")
    return [given[n] for n in names]


def result_from_params(
    distribution_id: str,
    params: list,
    extras: Optional[dict] = None,
    unit: Optional[str] = None,
    evidence: Optional[dict] = None,
) -> dict:
    """Build a result payload from parameters alone (no data).

    Used by model import when only the fitted parameters are supplied: there
    are no observations, so there's no probability plot or goodness-of-fit —
    but the reliability functions and life metrics are fully available.
    ``evidence`` (:func:`backend.exact_exponential.experience`): the failures and total time a constant
    rate was entered as, which bound it exactly.
    """
    entry = DISTRIBUTIONS.get(distribution_id)
    if entry is None:
        raise FitError(
            f"'{distribution_id}' isn't a supported plain distribution. "
            f"Supported: {', '.join(DISTRIBUTIONS)}."
        )
    dist = entry["dist"]
    values = param_values(distribution_id, params)
    kwargs = {
        k: float(v) for k, v in (extras or {}).items()
        if k in ("gamma", "p", "f0", "hr") and v is not None
    }
    try:
        model = dist.from_params(values, **surpyval_extras(kwargs), unit=surpyval_unit(unit))
    except Exception as exc:
        raise FitError(str(exc) or f"{type(exc).__name__}") from exc

    if evidence:
        if distribution_id != "exponential" or kwargs:
            raise FitError("Failures in a total time give a constant rate: an exponential, with no offset or shares.")
        model.rate_evidence = evidence
    names = list(getattr(dist, "parameter_names", []) or [f"p{i}" for i in range(len(values))])
    result = {
        "distribution": entry["name"],
        "distribution_id": distribution_id,
        "kind": "distribution",
        "params": [{"name": n, "value": v, "se": None, "ci": None} for n, v in zip(names, values)],
        "n": None,
        "plot": None,
        "functions": {"meta": FUNCTIONS, "curves": _function_curves(model)},
        "gof": [],
        "unit": model_unit(model, unit),
        "params_only": True,
    }
    if evidence:
        said = exact_exponential.rate_fields(evidence, levels.LEVEL)
        result["params"][0]["ci"] = said["ci"]
        result.update(ci_note=said["ci_note"], ci_level=levels.LEVEL, bounds_method=said["bounds_method"],
                      rate_evidence=evidence)
    if kwargs:
        result["extras"] = kwargs
        result["extra_params"] = [{"name": _EXTRA_LABELS[k], "value": v} for k, v in kwargs.items()]
    randomness = _randomness_verdict(distribution_id, result["params"])
    if randomness is not None:
        result["randomness"] = randomness
    life = life_bounds.life_for(model)  # values only: no data, no covariance
    if life:
        result["life"] = life
    return _json_safe(result)


PER_DEMAND_MAX_BATCHES = 500


def _whole(value, what: str) -> int:
    try:
        f = float(value)
    except (TypeError, ValueError):
        raise FitError(f"{what} must be a whole number.") from None
    if not math.isfinite(f) or f != int(f):
        raise FitError(f"{what} must be a whole number.")
    return int(f)


def per_demand_batches(batches) -> list[dict]:
    """Validate ``[{demands, failures, label?}, ...]``: one row per batch of
    demands (a site, a lot, a test campaign). Raises :class:`FitError`."""
    if not isinstance(batches, (list, tuple)) or not batches:
        raise FitError("Give at least one batch of demands and failures.")
    if len(batches) > PER_DEMAND_MAX_BATCHES:
        raise FitError(f"At most {PER_DEMAND_MAX_BATCHES} batches.")
    out = []
    for i, b in enumerate(batches, start=1):
        if not isinstance(b, dict):
            raise FitError(f"Batch {i} must be an object with demands and failures.")
        where = f"Batch {i}" if len(batches) > 1 else "The count"
        demands = _whole(b.get("demands"), f"{where}: demands")
        failures = _whole(b.get("failures"), f"{where}: failures")
        if demands <= 0:
            raise FitError(f"{where}: the number of demands must be a positive whole number."
                           if len(batches) > 1 else "Number of demands must be a positive integer.")
        if not 0 <= failures <= demands:
            raise FitError(f"{where}: failures must be between 0 and its number of demands."
                           if len(batches) > 1 else
                           "Failures must be between 0 and the number of demands.")
        label = str(b.get("label") or b.get("batch") or "").strip()[:80]
        out.append({"label": label or f"Batch {i}", "demands": demands, "failures": failures})
    return out


def per_demand_batches_from_df(df: pd.DataFrame, demands_col: str, failures_col: str,
                               label_col: Optional[str] = None) -> list[dict]:
    """Batches from a dataset: one row per batch. Blank rows are skipped."""
    for col in (demands_col, failures_col, label_col):
        if col and col not in df.columns:
            raise FitError(f"The data has no column named '{col}'.")
    rows = []
    for i, (_, row) in enumerate(df.iterrows(), start=1):
        d, f = row[demands_col], row[failures_col]
        if pd.isna(d) and pd.isna(f):
            continue
        rows.append({"demands": d, "failures": f,
                     "label": str(row[label_col]) if label_col and not pd.isna(row[label_col]) else f"Row {i}"})
    return per_demand_batches(rows)


@hides_solver_names
def result_per_demand(
    demands: Optional[int] = None,
    failures: Optional[int] = None,
    confidence: float = levels.LEVEL,
    batches: Optional[list] = None,
) -> dict:
    """Per-demand (Binomial) reliability: probability of failure per demand.

    For one-shot / protective equipment where "reliability" is per demand, not
    over time. From one count (``demands``, ``failures``) or several batches
    of different sizes (``batches``: proof tests from several sites, lots of
    different sizes), pooled into one ``p``: SurPyval 0.23's ``Binomial``
    takes a number of trials per row (#608), and its ``param_cb("p")`` gives
    the **exact** Clopper-Pearson bounds (#580), which hold for unequal
    batches -- the failures in all the demands are binomial in their total.
    Pooling assumes every batch has the same ``p``.

    Reports at ``confidence``: the two-sided interval on ``p`` and on the
    per-demand reliability ``1 - p``, and the one-sided upper bound on ``p``
    (lower bound on reliability). With zero failures that one-sided bound is
    the success-run demonstration, ``R >= (1 - C)**(1/n)`` (59 clean demands
    demonstrate 95% reliability at 95% confidence) -- the same number, now
    from one method. (Before SurPyval 0.23 the interval was Wilson's, at 95%
    whatever the confidence.) The default is the app's 90% (:mod:`backend.levels`).
    """
    if batches is None:
        batches = [{"demands": demands, "failures": failures}]
    rows = per_demand_batches(batches)
    try:
        confidence = float(confidence)
    except (TypeError, ValueError):
        raise FitError("Confidence must be a number between 0 and 1.")
    if not (0.0 < confidence < 1.0):
        raise FitError("Confidence must be between 0 and 1 (e.g. 0.9).")
    alpha = 1.0 - confidence

    n_demands = int(sum(r["demands"] for r in rows))
    n_failures = int(sum(r["failures"] for r in rows))
    model = note_fit(Binomial.fit([r["failures"] for r in rows], n_trials=[r["demands"] for r in rows]))
    p = float(model.params[1])
    lo, hi = (float(v) for v in np.ravel(model.param_cb("p", alpha_ci=alpha)))
    p_upper = float(np.ravel(model.param_cb("p", alpha_ci=alpha, bound="upper"))[0])
    ci = [max(0.0, lo), min(1.0, hi)]

    per_demand = {
        "demands": n_demands, "failures": n_failures,
        "p": p, "ci": ci, "reliability": 1.0 - p,
        "reliability_ci": [1.0 - ci[1], 1.0 - ci[0]],
        "p_upper": p_upper, "reliability_lower": 1.0 - p_upper,
        "confidence": confidence, "method": "exact",
    }
    if len(rows) > 1:
        per_demand["batches"] = [
            {**r, "p": r["failures"] / r["demands"]} for r in rows]
    # Zero-failure demonstration test: the success-run lower bound on reliability.
    if n_failures == 0:
        r_lower = float(_success_run(n_demands, alpha_ci=alpha))
        per_demand["success_run"] = {
            "confidence": confidence,
            "reliability_lower": r_lower,
        }

    return _json_safe({
        "distribution": "Per-demand (Binomial)",
        "distribution_id": "binomial",
        "kind": "per_demand",
        "params": [{"name": "p", "value": p, "se": None, "ci": ci}],
        "n": n_demands,
        "per_demand": per_demand,
        "functions": None,
        "gof": [],
    })


def surpyval_extras(extras: Optional[dict]) -> dict:
    """Reliafy's stored extras as SurPyval ``from_params`` keywords.

    Reliafy keeps the limited-failure proportion as ``p`` -- in saved models,
    the API and MCP -- and SurPyval 0.23 calls it ``lfp_p`` (``p`` warns until
    0.24, then fails; #608). ``lfp_p`` is read too. Offset ``gamma`` and
    zero-inflation ``f0`` keep their names, as does a known hazard ratio ``hr``
    (SurPyval 0.29: ``hr`` times the hazard at every age; "Adjust for
    conditions", services/model_adjust.py). ``None`` values are dropped."""
    out = {}
    for key, value in (extras or {}).items():
        if value is None:
            continue
        if key in ("p", "lfp_p"):
            out["lfp_p"] = float(value)
        elif key in ("gamma", "f0", "hr"):
            out[key] = float(value)
    return out


# Extra fitted quantities from fit options: attribute name -> display label.
_EXTRA_LABELS = {
    "gamma": "gamma (offset)",
    "p": "p (max fraction failing)",
    "f0": "f0 (failed at t=0)",
    "hr": "hr (hazard ratio)",
}


def _extract_extras(model, options: dict) -> dict:
    """Pull the extra fitted quantities (offset gamma, LFP p, ZI f0)."""
    extras = {}
    if options.get("offset"):
        extras["gamma"] = float(getattr(model, "gamma"))
    if options.get("lfp"):
        # Stored as "p", Reliafy's name (API, MCP, saved models); SurPyval
        # 0.23 calls it ``lfp_p`` (#608).
        extras["p"] = float(getattr(model, "lfp_p"))
    if options.get("zi"):
        extras["f0"] = float(getattr(model, "f0"))
    return extras
