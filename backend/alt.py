"""Accelerated Life Testing (ALT).

Where the life-data models fit a single distribution to failure times at *one*
operating condition, ALT fits failure times collected at several elevated
**stress** levels (temperature, voltage, load, …) and a **life-stress
relationship** that ties the distribution's characteristic life to the stress —
so you can **extrapolate to a lower use-level stress** you'd never have time to
test at directly. That extrapolation, plus the acceleration factor between a
test stress and the field, is the whole point.

Wraps :func:`surpyval.AcceleratedLife`, which substitutes the distribution's
scale parameter with a life-stress function ``phi(stress)`` and returns a
standard ``ParametricRegressionModel`` — so the reliability functions,
confidence bounds and serialisation are shared with the regression models.

Like the other fits, live SurPyval objects can't be pickled, so a fitted model
is kept in a bounded in-memory store and can also be serialised (``to_dict``)
for persistence and rehydrated without re-fitting.
"""

from __future__ import annotations

import math
import re
import uuid
from collections import OrderedDict
from typing import Optional

import numpy as np
import pandas as pd

from backend.fitting import (
    DISTRIBUTIONS,
    FitError,
    _eval_functions,
    _json_safe,
    combine_exact_and_ranges,
    failure_positions_mask,
    no_maximum_notice,
    outside_support_message,
    reissue_deprecations,
    surpyval_unit,
    without_intervals,
)
from backend.services.method_labels import hides_solver_names, note_fit
from backend.units import canonical_unit, unit_in_text
from backend import levels as rule
from surpyval import AcceleratedLife
from surpyval.univariate.regression import accelerated_life as _al
from backend.errors import client_message
from backend.warn_capture import collect_warnings, ignore_warnings
from backend.numbers import finite_or_none as _finite_or_none
from backend.optional import left_out

_LM = _al.LIFE_MODELS


# Life-stress relationships offered, keyed by the id used in the API/URL.
# ``model`` is the SurPyval non-repairable model; ``n_stress`` is how many stress columns
# it consumes; ``log_y`` hints the life-vs-stress plot should use a log life
# axis (multiplicative acceleration). Ordered single-stress first, then dual.
#
# SurPyval ships each single-stress relationship twice, once inverted — the pairs
# ``Exponential``/``InverseExponential`` and ``Power``/``InversePower`` describe
# the *same* family of curves, reparameterised, and fit to identical likelihoods.
# Only one of each is offered: two dropdown entries that silently do the same
# thing is worse than one. We keep the parameterisation whose coefficients read
# the right way round — ``Exponential`` so Arrhenius' ``a`` is Ea/k (positive,
# life rising as temperature falls) and ``InversePower`` so ``n`` is the usual
# positive exponent — because the inverted forms drive one coefficient to
# extreme magnitudes (a ~ 1e18) for the same fit.
LIFE_MODELS = {
    "arrhenius": {
        "name": "Arrhenius",
        "model": _LM["Exponential"],
        "n_stress": 1,
        "log_y": True,
        "desc": "Thermal acceleration — life = b·exp(a / stress). Use absolute "
                "temperature (K). The classic model for chemical/thermal ageing.",
    },
    "eyring": {
        "name": "Eyring",
        "model": _LM["Eyring"],
        "n_stress": 1,
        "log_y": True,
        "desc": "Thermal model derived from reaction-rate theory — a physically "
                "grounded alternative to Arrhenius.",
    },
    "inverse_power": {
        "name": "Inverse power law",
        "model": _LM["InversePower"],
        "n_stress": 1,
        "log_y": True,
        "desc": "Life = 1/(a·stress^n). The standard model for voltage, load or "
                "pressure acceleration.",
    },
    "linear": {
        "name": "Linear",
        "model": _LM["Linear"],
        "n_stress": 1,
        "log_y": False,
        "desc": "Life = a + b·stress. A simple straight-line relationship.",
    },
    "dual_exponential": {
        "name": "Dual exponential (temp–humidity)",
        "model": _LM["DualExponential"],
        "n_stress": 2,
        "log_y": True,
        "desc": "Two stresses combined exponentially — e.g. temperature and "
                "humidity (the Peck-style model).",
    },
    "power_exponential": {
        "name": "Temperature–nonthermal",
        "model": _LM["PowerExponential"],
        "n_stress": 2,
        "log_y": True,
        "desc": "Temperature (exponential) with a second non-thermal stress "
                "(power) — e.g. temperature and voltage.",
    },
    "dual_power": {
        "name": "Dual power",
        "model": _LM["DualPower"],
        "n_stress": 2,
        "log_y": True,
        "desc": "Two stresses combined by a power law.",
    },
}
LIFE_MODEL_CHOICES = list(LIFE_MODELS)

# ALT reuses the plain continuous distributions as its life-distribution.
ALT_DISTRIBUTIONS = ("weibull", "lognormal", "normal", "exponential", "gamma")


# Which of each distribution's parameters SurPyval's AcceleratedLife sets
# from the life-stress relationship, and how it relates to the
# characteristic life phi(stress) the app shows: the Weibull's alpha and the
# normal's mu are phi itself; the lognormal's mu is log(phi); the
# exponential's failure rate and the gamma's rate beta are 1/phi. The other
# parameters are the shape, one for every stress. (test_alt_life_parameter
# checks this against SurPyval's own model at a stress.)
_LIFE_PARAM = {
    "weibull": ("alpha", None),
    "normal": ("mu", None),
    "lognormal": ("mu", "log"),
    "exponential": ("failure_rate", "reciprocal"),
    "gamma": ("beta", "reciprocal"),
}


def life_index(distribution_id: str) -> int:
    """The index (in the distribution's parameters) of the one the life-stress
    relationship sets."""
    names = list(DISTRIBUTIONS[distribution_id]["dist"].parameter_names)
    return names.index(_LIFE_PARAM[distribution_id][0])


def shape_indices(distribution_id: str) -> list:
    """The distribution's other parameters: its shape (none for the exponential)."""
    k = len(DISTRIBUTIONS[distribution_id]["dist"].parameter_names)
    return [i for i in range(k) if i != life_index(distribution_id)]


def life_to_param(distribution_id: str, life):
    """The life parameter's value for characteristic life ``life``."""
    form = _LIFE_PARAM[distribution_id][1]
    life = np.asarray(life, dtype=float)
    with np.errstate(all="ignore"):
        return np.log(life) if form == "log" else 1.0 / life if form == "reciprocal" else life


def param_to_life(distribution_id: str, value):
    """The characteristic life a value of the life parameter stands for."""
    form = _LIFE_PARAM[distribution_id][1]
    value = np.asarray(value, dtype=float)
    with np.errstate(all="ignore"):
        return np.exp(value) if form == "log" else 1.0 / value if form == "reciprocal" else value


def dist_params_at(distribution_id: str, model, life: float) -> list:
    """The plain distribution's parameters at a stress whose characteristic
    life is ``life``: the fitted shape, the life parameter from ``life``."""
    k = len(DISTRIBUTIONS[distribution_id]["dist"].parameter_names)
    params = [float(v) for v in np.asarray(model.params, dtype=float)[:k]]
    params[life_index(distribution_id)] = float(life_to_param(distribution_id, life))
    return params


_STORE: "OrderedDict[str, object]" = OrderedDict()
_STORE_MAX = 64


def store_live(model) -> str:
    cache_id = uuid.uuid4().hex
    _STORE[cache_id] = model
    while len(_STORE) > _STORE_MAX:
        _STORE.popitem(last=False)
    return cache_id


def get_live(cache_id: str):
    return _STORE.get(cache_id)


def serialize_live(cache_id: str) -> dict | None:
    """Serialise a stored ALT model for persistence; ``None`` if unavailable."""
    m = _STORE.get(cache_id)
    if m is None or not hasattr(m, "to_dict"):
        return None
    try:
        return {"model": m.to_dict()}
    except Exception:  # noqa: BLE001 - never block a save on serialisation
        left_out("alt.serialize_live")
        return None


def restore_live(serialized: dict) -> str:
    """Rehydrate a serialised ALT model into the store; returns a cache id."""
    import surpyval

    return store_live(surpyval.from_dict(serialized["model"]))


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------
def _time_column(df: pd.DataFrame, col: str) -> np.ndarray:
    if col not in df.columns:
        raise FitError(f"Column '{col}' is not in the dataset.")
    return pd.to_numeric(df[col], errors="coerce").to_numpy(float)


def build_inputs(df: pd.DataFrame, mapping: dict, stress_cols: list, kelvin_from: Optional[list] = None) -> dict:
    """Extract SurPyval ALT inputs from a DataFrame.

    ``mapping`` carries the life-data columns: the failure time ``x``, or, for
    inspection data (#237), the interval ``xl`` (the last inspection the unit
    passed) and ``xr`` (the one that found it failed; blank = still running);
    ``c``/``n`` and the truncation ``tl``/``tr`` are optional. ``stress_cols``
    is the ordered list of one or two stress columns; ``kelvin_from`` (one
    entry per stress: "°C", "°F" or "") converts a temperature typed in °C
    or °F to kelvin (:func:`with_kelvin`). Returns a kwargs dict:
    ``x`` (times, or an n×2 array of interval bounds), ``Z`` (n×k stresses),
    and optional ``c``/``n``/``t`` (an n×2 truncation window).
    """
    mapping = {k: v for k, v in (mapping or {}).items() if v}
    # x beside a range: an exact value where x is filled, the range elsewhere
    # (rows giving both are left out; the fit says so).
    df, mapping = combine_exact_and_ranges(df, mapping)
    interval = bool(mapping.get("xl") or mapping.get("xr"))
    if interval and (mapping.get("x") or not (mapping.get("xl") and mapping.get("xr"))):
        raise FitError("Map the failure time to x, or inspection data to both xl (the last inspection it "
                       "passed) and xr (the one that found it failed), not both.")
    if not interval and not mapping.get("x"):
        raise FitError("Column mapping is missing the failure-time column 'x'.")
    if not stress_cols:
        raise FitError("Select at least one stress column.")
    for s in stress_cols:
        if s not in df.columns:
            raise FitError(f"Stress column '{s}' is not in the dataset.")

    Z = np.column_stack([pd.to_numeric(df[s], errors="coerce").to_numpy(float) for s in stress_cols])
    for j, src in enumerate((kelvin_from or [])[: Z.shape[1]]):
        if src:
            Z[:, j] = to_kelvin(Z[:, j], src)
    if interval:
        lo = _time_column(df, mapping["xl"])
        hi = _time_column(df, mapping["xr"])
        # A blank (or infinite) upper bound: not found failed at any
        # inspection, so still running past the lower one — right-censored
        # there, the time repeated as SurPyval takes a censored row.
        open_ended = ~np.isfinite(hi)
        hi = np.where(open_ended, lo, hi)
        keep = np.isfinite(lo) & np.isfinite(Z).all(axis=1)
        x = np.column_stack([lo, hi])
        if not mapping.get("c"):
            # No flags: equal bounds are a failure seen at that time, unequal
            # ones an interval, an open end still running.
            inferred = np.where(open_ended, 1, np.where(lo == hi, 0, 2))
    else:
        x = _time_column(df, mapping["x"])
        keep = np.isfinite(x) & np.isfinite(Z).all(axis=1)
    if not keep.any():
        raise FitError("No usable rows: failure time and stresses must be numeric.")

    out: dict = {"x": x[keep], "Z": Z[keep]}

    def _numeric(key):
        col = mapping.get(key)
        if not col:
            return None
        if col not in df.columns:
            raise FitError(f"Column '{col}' is not in the dataset.")
        return pd.to_numeric(df[col], errors="coerce").to_numpy(float)[keep]

    c = _numeric("c")
    if c is not None:
        out["c"] = np.nan_to_num(c, nan=0.0).astype(int)  # missing -> observed
    elif interval:
        out["c"] = inferred[keep]
    n = _numeric("n")
    if n is not None:
        nn = np.nan_to_num(n, nan=1.0)
        nn[nn < 1] = 1
        out["n"] = nn.astype(int)
    # Truncation (delayed entry, or failures past an age never recorded), as
    # the life-data fits take it; a blank cell is untruncated.
    tl, tr = _numeric("tl"), _numeric("tr")
    if tl is not None or tr is not None:
        size = int(keep.sum())
        tl = np.full(size, -np.inf) if tl is None else np.where(np.isnan(tl), -np.inf, tl)
        tr = np.full(size, np.inf) if tr is None else np.where(np.isnan(tr), np.inf, tr)
        out["t"] = np.column_stack([tl, tr])
    return out


def is_interval(inputs: dict) -> bool:
    """Whether ``build_inputs``' times are inspection intervals (n×2)."""
    return np.ndim(inputs.get("x")) == 2


def _lower_times(inputs: dict) -> np.ndarray:
    """One time per row: the time itself, or an interval's lower bound."""
    x = np.asarray(inputs["x"], dtype=float)
    return x[:, 0] if x.ndim == 2 else x


def bounds_methods(inputs: dict) -> list:
    """The bound methods SurPyval 0.23 offers for these data: the
    bootstrap resamples exact and right-censored data only (#617), so it's
    left out for interval- and left-censored data."""
    c = inputs.get("c")
    if is_interval(inputs) or (c is not None and np.any(np.isin(c, (-1, 2)))):
        return ["wald", "lr"]
    return list(BOUND_METHODS)


# ---------------------------------------------------------------------------
# Fit
# ---------------------------------------------------------------------------
@hides_solver_names
def fit(
    df: pd.DataFrame,
    mapping: dict,
    stress_cols: list,
    distribution_id: str = "weibull",
    life_model_id: str = "arrhenius",
    unit: str = "",
    stress_labels: Optional[list] = None,
    stress_units: Optional[list] = None,
    kelvin_from: Optional[list] = None,
) -> tuple[dict, str]:
    """Fit an ALT model and build the JSON-safe results payload.

    ``stress_units`` (optional, one per stress column: "K", "kV", "°C", or
    blank) label the stresses wherever they are shown (#265).
    ``kelvin_from`` (from :func:`with_kelvin`): the temperatures typed in °C
    or °F, fitted in kelvin; the stress then reads "K" everywhere, with the
    unit the user chose kept as its ``entered_unit``. A spec without it (a
    model saved before 12 Nov 2026) fits its numbers as they are.

    Returns ``(payload, cache_id)`` addressing the live model.
    """
    if distribution_id not in ALT_DISTRIBUTIONS:
        raise FitError(
            f"Unknown ALT distribution '{distribution_id}'. Choose one of: "
            f"{', '.join(ALT_DISTRIBUTIONS)}."
        )
    if life_model_id not in LIFE_MODELS:
        raise FitError(
            f"Unknown life-stress model '{life_model_id}'. Choose one of: "
            f"{', '.join(LIFE_MODEL_CHOICES)}."
        )
    entry = LIFE_MODELS[life_model_id]
    need = entry["n_stress"]
    if len(stress_cols) != need:
        raise FitError(
            f"“{entry['name']}” needs {need} stress column"
            f"{'' if need == 1 else 's'}, but {len(stress_cols)} were mapped."
        )
    units = clean_stress_units(stress_units, len(stress_cols))
    kelvin_from = (list(kelvin_from or []) + [""] * len(stress_cols))[: len(stress_cols)]
    labels = list(stress_labels or stress_cols)
    for j, src in enumerate(kelvin_from):
        if src:
            units[j] = "K"
            if labels[j] == stress_cols[j]:
                labels[j] = "Temperature"  # "temp_C (K)" would read as Celsius
            else:
                # "Temperature (°C)" beside a value in kelvin would read as Celsius too: drop the old unit.
                labels[j] = re.sub(r"\s*[(\[]\s*(°\s*[CF]|deg\s*[CF]|[CF]|℃|℉)\s*[)\]]", "", labels[j],
                                   flags=re.I).strip() or "Temperature"

    from backend.fitting import x_and_range_rows  # the Data step's warning, on the result too

    both = x_and_range_rows(df, mapping)
    inputs = build_inputs(df, mapping, stress_cols, kelvin_from)
    dist = DISTRIBUTIONS[distribution_id]["dist"]
    try:
        with collect_warnings() as caught:
            model = note_fit(AcceleratedLife(dist, entry["model"]).fit(**inputs, unit=surpyval_unit(unit)))
        reissue_deprecations(caught)
    except FitError:
        raise
    except Exception as exc:  # noqa: BLE001 - surface SurPyval's message
        # Named by the dataset's own rows (build_inputs drops unusable ones).
        c_col = mapping.get("c")
        x_col = mapping.get("x") or mapping.get("xl")
        msg = outside_support_message(
            exc, pd.to_numeric(df[x_col], errors="coerce").to_numpy(float),
            pd.to_numeric(df[c_col], errors="coerce").fillna(0).to_numpy(float)
            if c_col in df.columns else None,
            DISTRIBUTIONS[distribution_id]["name"], getattr(dist, "support", (0.0, np.inf)))
        raise FitError(msg or str(exc) or f"{type(exc).__name__}") from exc

    payload = _build_payload(
        model, inputs, distribution_id, life_model_id, unit, stress_cols, labels,
        stress_units=units,
    )
    for j, src in enumerate(kelvin_from):
        if src:
            payload["stresses"][j]["entered_unit"] = src
    if any(units):
        warned = stress_unit_warnings(life_model_id, payload["stresses"])
        if warned:
            payload["unit_warnings"] = warned
    # No finite maximum (#230): an ALT fit with the failures at too few stress
    # levels; the use-level extrapolation of such a fit means nothing.
    pm = getattr(entry["model"], "phi_param_map", {}) or {}
    names = [n for n, _ in sorted(pm.items(), key=lambda kv: kv[1])]
    payload["maximum"] = getattr(model, "maximum", None)
    notice = no_maximum_notice(model, caught, names, kind="alt")
    if notice:
        payload["no_finite_maximum"] = notice
        payload["params"] = without_intervals(payload["params"])
        payload["coefficients"] = without_intervals(payload["coefficients"])
    else:
        # What SurPyval warned about the fit ("every stress is below 200 K…
        # did you pass degrees Celsius?"), in the app's words, on the result.
        said = fit_warnings(caught)
        if said:
            payload["fit_warnings"] = said
    if both:
        payload["fit_warnings"] = [*(payload.get("fit_warnings") or []), both["warning"]]
        payload["x_and_range_rows"] = both
    return payload, store_live(model)


# ---------------------------------------------------------------------------
# Best fit: every distribution and life-stress relationship the page offers
# ---------------------------------------------------------------------------
# The pseudo-id ("best") for either choice: fit every candidate and keep the
# lowest score, with the same table and rules as non-repairable Best fit
# (AIC unless asked, under 2 apart a tie, a flexible winner on few failures).
BEST_ID = "best"
# A thermal relationship per stress count: whether a temperature can be
# converted to kelvin for every candidate is decided as for that one.
_THERMAL_FOR = {1: "arrhenius", 2: "dual_exponential"}


def is_best(spec: dict) -> bool:
    """Whether a spec asks for Best fit (either choice "best")."""
    return BEST_ID in ((spec or {}).get("distribution_id"), (spec or {}).get("life_model_id"))


def best_candidates(distribution_id: str, life_model_id: str, n_stress: int) -> list:
    """``[(distribution_id, life_model_id)]`` Best fit tries: every offered
    distribution where it is "best" (else the one chosen) with every
    relationship taking ``n_stress`` stresses where that is "best"."""
    if distribution_id != BEST_ID and distribution_id not in ALT_DISTRIBUTIONS:
        raise FitError(f"Unknown ALT distribution '{distribution_id}'. Choose one of: "
                       f"{', '.join(ALT_DISTRIBUTIONS)}, or {BEST_ID}.")
    if life_model_id != BEST_ID and life_model_id not in LIFE_MODELS:
        raise FitError(f"Unknown life-stress model '{life_model_id}'. Choose one of: "
                       f"{', '.join(LIFE_MODEL_CHOICES)}, or {BEST_ID}.")
    dists = list(ALT_DISTRIBUTIONS) if distribution_id == BEST_ID else [distribution_id]
    if life_model_id == BEST_ID:
        lms = [k for k, v in LIFE_MODELS.items() if v["n_stress"] == n_stress]
        if not lms:
            raise FitError(f"No life-stress relationship takes {n_stress} stresses: map one or two.")
    else:
        lms = [life_model_id]
    return [(d, lm) for lm in lms for d in dists]


def best_kelvin(spec: dict, df: pd.DataFrame) -> tuple[dict, bool]:
    """Best fit's spec, ready to fit, and whether the thermal relationships
    can take part. Every candidate sees the same stresses, converted as a
    single fit converts them (:func:`with_kelvin`): a temperature in °C or
    °F is fitted in kelvin for all of them, and a temperature-named stress
    with no unit is refused with a request for it. One whose unit isn't a
    temperature (a voltage, or blank below 200) leaves the thermal
    relationships out, as their own fit would refuse it."""
    out = _kelvin_spec(spec, df)
    n = len(out.get("stress_cols") or [])
    lm = out.get("life_model_id")
    probe = _THERMAL_FOR.get(n) if lm == BEST_ID else lm
    if probe is None or not is_thermal(probe):
        return out, True
    refusal = _thermal_refusal({**out, "life_model_id": probe}, df)
    if refusal and lm != BEST_ID:
        raise FitError(refusal)
    return out, refusal is None


def _sig4(v: float) -> str:
    """A life to four significant figures, in full: "74,450", "12.35"."""
    r = float(f"{float(v):.4g}")
    return f"{r:,.0f}" if abs(r) >= 1000 else f"{r:.4g}"


def _best_scores(model) -> dict:
    out = {}
    for key, attr in (("aic", "aic"), ("aic_c", "aic_c"), ("bic", "bic"), ("neg_ll", "neg_ll")):
        try:
            v = float(getattr(model, attr)())
        except Exception:  # noqa: BLE001 - a score it can't give is left out
            left_out("alt._best_scores")
            continue
        if math.isfinite(v):
            out[key] = v
    return out


def fit_best(
    df: pd.DataFrame,
    spec: dict,
    criterion: Optional[str] = None,
    use_stress: Optional[list] = None,
) -> tuple[dict, str, dict]:
    """Best fit for accelerated life: fit every candidate
    (:func:`best_candidates`), rank them by ``criterion`` (AIC unless asked)
    and return the winner's full payload (as :func:`fit` gives it) with the
    ranking attached as ``selection``, its cache id, and the spec resolved to
    the winner (its distribution, relationship and ``kelvin_from``), which
    is what a saved model keeps and refits from.

    ``use_stress`` (optional, in the stresses' units as typed): each
    candidate's B10 life there, so the table shows how far the choice moves
    the answer at use. The scoring pass is fits only; the winner is refit
    through :func:`fit`, so its payload is the same as a direct fit's."""
    from backend.fitting import CRITERIA, DEFAULT_CRITERION, TIE_DELTA, _failure_count, best_fit_guidance

    criterion = criterion or DEFAULT_CRITERION
    if criterion not in CRITERIA:
        raise FitError(f"criterion must be one of: {', '.join(CRITERIA)}.")
    stress_cols = list(spec.get("stress_cols") or [])
    candidates = best_candidates(spec.get("distribution_id") or BEST_ID, spec.get("life_model_id") or BEST_ID,
                                 len(stress_cols))
    spec, thermal_ok = best_kelvin(spec, df)
    kelvin_from = spec.get("kelvin_from")
    inputs = build_inputs(df, spec.get("mapping", {}), stress_cols, kelvin_from)

    zuse = None
    if use_stress is not None:
        vals = [float(v) for v in use_stress]
        if len(vals) != len(stress_cols) or not all(math.isfinite(v) for v in vals):
            raise FitError(f"Give one finite use stress per stress ({len(stress_cols)}).")
        conv = list(kelvin_from or []) + [""] * len(vals)
        zuse = np.array([[float(to_kelvin(v, conv[j])) if conv[j] else v for j, v in enumerate(vals)]])

    ranking, failed = [], []
    for dist_id, lm_id in candidates:
        entry = LIFE_MODELS[lm_id]
        name = f"{entry['name']} · {DISTRIBUTIONS[dist_id]['name']}"
        row_id = f"{lm_id}-{dist_id}"
        if is_thermal(lm_id) and not thermal_ok:
            failed.append({"id": row_id, "name": name,
                           "reason": "needs the first stress as a temperature: give its unit (°C, K or °F)"})
            continue
        try:
            with collect_warnings() as caught:
                model = AcceleratedLife(DISTRIBUTIONS[dist_id]["dist"], entry["model"]).fit(**inputs)
            reissue_deprecations(caught)
        except Exception as exc:  # noqa: BLE001 - a candidate that won't fit is skipped, and listed
            left_out("alt.fit_best")
            failed.append({"id": row_id, "name": name,
                           "reason": (client_message(exc).splitlines() or [type(exc).__name__])[0][:160]})
            continue
        pm = getattr(entry["model"], "phi_param_map", {}) or {}
        names = [n for n, _ in sorted(pm.items(), key=lambda kv: kv[1])]
        if no_maximum_notice(model, caught, names, kind="alt"):
            # Its numbers aren't estimates, so its AIC ranks nothing (#230).
            failed.append({"id": row_id, "name": name,
                           "reason": "no finite maximum: the failures sit at too few stress levels for it"})
            continue
        scores = _best_scores(model)
        if criterion not in scores:
            failed.append({"id": row_id, "name": name, "reason": f"no finite {CRITERIA[criterion].split(' (')[0]}"})
            continue
        try:
            k = int(model.k)
        except (AttributeError, TypeError, ValueError):  # a model without k: count its parameters
            k = int(np.size(model.params))
        row = {"id": row_id, "name": name, "distribution_id": dist_id, "life_model_id": lm_id, "k": k, **scores}
        if zuse is not None:
            b10 = _quantiles(model, zuse, [0.1])[0]
            row["b10_use"] = b10
        ranking.append(row)

    if not ranking:
        reasons = "; ".join(f"{f['name']} ({f['reason']})" for f in failed[:4])
        raise FitError(f"None of the candidates could be fitted to these data: {reasons}.")
    ranking.sort(key=lambda r: r[criterion])
    top = ranking[0][criterion]
    for row in ranking:
        row["delta"] = float(row[criterion]) - float(top)
    win = ranking[0]
    payload, cache_id = fit(
        df, spec.get("mapping", {}), stress_cols,
        distribution_id=win["distribution_id"], life_model_id=win["life_model_id"],
        unit=spec.get("unit", ""), stress_labels=spec.get("stress_labels"),
        stress_units=spec.get("stress_units"), kelvin_from=kelvin_from,
    )
    over = []
    if spec.get("distribution_id") == BEST_ID:
        over.append("distributions")
    if spec.get("life_model_id") == BEST_ID:
        over.append("life-stress relationships")
    guidance = best_fit_guidance(ranking, criterion, _failure_count(inputs))
    if zuse is not None and criterion != "neg_ll":
        # How far the choice moves the answer at use, among those the data
        # can't separate: the table's reason to look past the winner.
        tied = [r for r in ranking if r["delta"] < TIE_DELTA and r.get("b10_use") is not None]
        if len(tied) > 1:
            lo, hi = min(r["b10_use"] for r in tied), max(r["b10_use"] for r in tied)
            u = unit_in_text(spec.get("unit") or "") or ""
            guidance.append(
                f"At the use stress, the B10 life of the {len(tied)} candidates within {TIE_DELTA:g} of the best "
                f"runs from {_sig4(lo)} to {_sig4(hi)}{' ' + u if u else ''}: the choice moves the answer, so it "
                "should rest on the failure mechanism, not on the score.")
    summary = None
    if kelvin_from and any(kelvin_from) and spec.get("life_model_id") == BEST_ID:
        summary = (f"The temperature was typed in {kelvin_from[0]} and is fitted in kelvin for every candidate, "
                   "so the relationships are compared on the same stresses.")
    payload["selection"] = {
        "criterion": criterion,
        "criterion_label": CRITERIA[criterion],
        "candidates": ranking,
        "over": over,
        "guidance": guidance,
        **({"summary": summary} if summary else {}),
        **({"use_stress": [float(v) for v in use_stress]} if zuse is not None else {}),
        **({"failed": failed} if failed else {}),
    }
    if failed:
        payload["fit_warnings"] = [
            *(payload.get("fit_warnings") or []),
            f"Only {len(ranking)} of the {len(candidates)} candidates could be fitted "
            f"(not: {', '.join(f['name'] for f in failed)}), so the choice is among those only.",
        ]
    resolved = {**spec, "distribution_id": win["distribution_id"], "life_model_id": win["life_model_id"],
                "chosen_by": {"method": BEST_ID, "criterion": criterion,
                              "distribution": spec.get("distribution_id"),
                              "life_model": spec.get("life_model_id"),
                              # What was tried (Download as Python ranks the same set).
                              "candidates": [[d, lm] for d, lm in candidates
                                             if thermal_ok or not is_thermal(lm)]}}
    if kelvin_from and any(kelvin_from):
        resolved["kelvin_from"] = kelvin_from
    else:
        resolved.pop("kelvin_from", None)
    return _json_safe(payload), cache_id, resolved


def fit_warnings(caught) -> list:
    """The fit's own warnings worth showing, plainly worded and once each:
    not deprecations (reissued for the test suite) nor numerical noise."""
    out: list = []
    for w in caught or []:
        if issubclass(w.category, (DeprecationWarning, FutureWarning, RuntimeWarning)):
            continue
        text = _plain_warning(str(w.message).strip())
        if text and text not in out:
            out.append(text)
    return out


def clean_stress_units(stress_units, n: int) -> list:
    """One unit per stress column (#265): trimmed, case kept ("K" isn't
    "k"), blank where none was given. Not a list, or the wrong length: a
    FitError naming the stresses' count; None: all blank."""
    from backend.units import clean_label_unit

    if stress_units is None:
        return [""] * n
    if isinstance(stress_units, str) or not isinstance(stress_units, (list, tuple)):
        raise FitError("stress_units must be a list with one unit per stress column (blank for none).")
    if len(stress_units) > n:
        raise FitError(f"stress_units has {len(stress_units)} entries but the model has {n} stress "
                       f"column{'' if n == 1 else 's'}.")
    units = [clean_label_unit(u) for u in stress_units]
    return units + [""] * (n - len(units))


def stress_display_label(label: str, unit: str) -> str:
    """A stress's label with its unit, "Temperature (K)" — as it is when the
    label already names the unit ("Voltage (kV)") or there is none."""
    label, unit = str(label or ""), str(unit or "").strip()
    if not unit or f"({unit})" in label or label.strip() == unit:
        return label
    return f"{label} ({unit})"


# Life-stress models whose first stress enters as exp(a / T): it must be an
# absolute temperature.
_THERMAL_FIRST_STRESS = {"arrhenius", "eyring", "power_exponential", "dual_exponential"}
_RELATIVE_TEMPERATURE = {"°c", "c", "degc", "deg c", "celsius", "°f", "f", "degf", "deg f", "fahrenheit",
                         "℃", "℉"}


def stress_unit_warnings(life_model_id: str, stresses: list) -> list:
    """A warning when a thermal model's temperature stress is given in °C or
    °F: exp(a / T) needs absolute temperature (K), so a Celsius column fits
    the wrong curve and extrapolates wrongly."""
    if life_model_id not in _THERMAL_FIRST_STRESS or not stresses:
        return []
    first = stresses[0]
    unit = str(first.get("unit") or "").strip()
    if unit.lower() not in _RELATIVE_TEMPERATURE:
        return []
    name = LIFE_MODELS[life_model_id]["name"]
    return [f"“{first.get('label') or first.get('column')}” is in {unit}, but the {name} model's exp(a / T) "
            f"needs absolute temperature: convert it to kelvin (K = °C + 273.15) and refit, or the "
            f"coefficients and any use-level extrapolation are wrong."]


# A thermal model's temperature must be absolute: these are the units the app
# takes for it, and converts (to kelvin) before fitting.
TEMPERATURE_UNITS = ("°C", "K", "°F")
_CELSIUS = {"°c", "c", "degc", "deg c", "celsius", "℃", "degrees c", "degrees celsius"}
_FAHRENHEIT = {"°f", "f", "degf", "deg f", "fahrenheit", "℉", "degrees f", "degrees fahrenheit"}
_KELVIN = {"k", "kelvin", "°k", "degk", "deg k", "degrees k"}
#: Below this a "kelvin" temperature is colder than -73 °C: almost surely °C.
_KELVIN_FLOOR = 200.0


def temperature_unit(unit) -> str:
    """"°C", "°F" or "K" for a temperature unit however it's spelt; "" for
    anything else (blank, "V", "kV")."""
    u = str(unit or "").strip().lower()
    if u in _CELSIUS:
        return "°C"
    if u in _FAHRENHEIT:
        return "°F"
    if u in _KELVIN:
        return "K"
    return ""


def to_kelvin(values, unit: str):
    """Temperatures in ``unit`` ("°C", "°F" or "K") in kelvin."""
    v = np.asarray(values, dtype=float)
    if unit == "°C":
        return v + 273.15
    if unit == "°F":
        return (v - 32.0) * 5.0 / 9.0 + 273.15
    return v


def is_thermal(life_model_id: str) -> bool:
    """Whether the model's first stress enters as exp(a / T), a temperature."""
    return life_model_id in _THERMAL_FIRST_STRESS


_TEMP_WORDS = {"temp", "temperature", "degc", "degf", "degk", "celsius", "fahrenheit", "kelvin"}
_TEMP_SUFFIX = {"c", "f", "k"}


def temperature_like(name) -> bool:
    """Whether a stress column's name says it is a temperature ("oven_C", "temp", "Temperature (°F)")."""
    raw = str(name or "")
    if "°" in raw or "℃" in raw or "℉" in raw:
        return True
    words = [w for w in re.split(r"[^0-9a-z]+", raw.lower()) if w]
    return any(w in _TEMP_WORDS or w.startswith("temp") for w in words) or (
        len(words) >= 2 and words[-1] in _TEMP_SUFFIX)


def _says_kelvin(name) -> bool:
    """A column named as kelvin ("temp_K", "tempK", "T kelvin")."""
    words = [w for w in re.split(r"[^0-9a-z]+", str(name or "").lower()) if w]
    return any(w in ("kelvin", "degk", "tempk", "temperaturek") for w in words) or (
        len(words) >= 2 and words[-1] == "k")


def _plainly_kelvin(col, df: pd.DataFrame) -> bool:
    """A column named as kelvin whose values are all 200 or above: kelvin by its name and its numbers."""
    if not _says_kelvin(col) or col not in df.columns:
        return False
    values = pd.to_numeric(df[col], errors="coerce").to_numpy(float)
    values = values[np.isfinite(values)]
    return bool(values.size) and float(values.min()) >= _KELVIN_FLOOR


def _kelvin_spec(spec: dict, df: pd.DataFrame) -> dict:
    """The spec with ``kelvin_from`` for every stress typed in °C or °F, whatever the relationship, so a
    single fit and its row in Best fit see the same numbers. A stress whose name says it is a temperature
    but whose unit is blank is refused with a request for the unit, rather than guessed; the one exception
    is a column named as kelvin whose values are all 200 or above, which is read as kelvin (as before)."""
    spec = {k: v for k, v in (spec or {}).items() if k != "kelvin_from"}
    cols = list(spec.get("stress_cols") or [])
    units = (list(spec.get("stress_units") or []) + [""] * len(cols))[:len(cols)]
    kelvin = []
    for col, given in zip(cols, units):
        unit = temperature_unit(given)
        if not str(given or "").strip() and temperature_like(col) and not _plainly_kelvin(col, df):
            raise FitError(
                f"Say which unit “{col}” is in: °C, K or °F (or another unit if it isn't a temperature). Its "
                "name reads like a temperature, and the answer depends on it: a temperature is fitted in "
                "kelvin, so 45 °C and 45 K give very different lives. The app converts °C and °F for you.")
        kelvin.append(unit if unit in ("°C", "°F") else "")
    if any(kelvin):
        spec["kelvin_from"] = kelvin
    return spec


def _thermal_refusal(spec: dict, df: pd.DataFrame) -> Optional[str]:
    """Why a thermal relationship can't take the first stress as it stands (no temperature unit and values
    below 200, almost surely °C), or None."""
    life_model_id = spec.get("life_model_id", "arrhenius")
    cols = list(spec.get("stress_cols") or [])
    if not is_thermal(life_model_id) or not cols or cols[0] not in df.columns:
        return None
    units = list(spec.get("stress_units") or []) + [""] * len(cols)
    if temperature_unit(units[0]):
        return None
    values = pd.to_numeric(df[cols[0]], errors="coerce").to_numpy(float)
    values = values[np.isfinite(values)]
    if values.size and float(values.min()) < _KELVIN_FLOOR:
        name = LIFE_MODELS[life_model_id]["name"]
        given = f" (“{units[0]}” isn't a temperature unit)" if str(units[0]).strip() else ""
        return (f"Say which unit “{cols[0]}” is in: °C, K or °F{given}. The {name} model needs absolute "
                f"temperature, and {_num(float(values.min()))}–{_num(float(values.max()))} read as kelvin is "
                f"colder than −73 °C, so it is probably °C. The app converts °C and °F to kelvin for you.")
    return None


def with_kelvin(spec: dict, df: pd.DataFrame) -> dict:
    """A new fit's spec, ready to fit: every stress typed in °C or °F gets ``kelvin_from`` so it is fitted
    in kelvin, for every relationship (an inverse power law on a temperature too, so it matches its Best fit
    row). A stress named like a temperature with no unit is refused with a request for the unit. A thermal
    model's temperature with no temperature unit is refused when any value is below 200, as kelvin that cold
    is almost surely a Celsius column (105 °C read as 105 K extrapolates to lives a thousand times too long);
    at 200 or above it is taken as kelvin, as before."""
    out = _kelvin_spec(spec, df)
    refusal = _thermal_refusal(out, df)
    if refusal:
        raise FitError(refusal)
    return out


def refit(inputs: dict, distribution_id: str, life_model_id: str):
    """Fit the live model again from :func:`build_inputs`' arrays (the
    compute service's bootstrap job has no dataset, only these). The same
    data give the same model as :func:`fit`."""
    if distribution_id not in ALT_DISTRIBUTIONS or life_model_id not in LIFE_MODELS:
        raise FitError("Unknown ALT distribution or life-stress model.")
    dist = DISTRIBUTIONS[distribution_id]["dist"]
    try:
        with ignore_warnings():
            return note_fit(AcceleratedLife(dist, LIFE_MODELS[life_model_id]["model"]).fit(**inputs))
    except Exception as exc:  # noqa: BLE001 - surface SurPyval's message
        raise FitError(str(exc) or type(exc).__name__) from exc


_Z95 = rule.Z95  # intervals saved before the 90% rule


def _characteristic_life(model, Z: np.ndarray) -> np.ndarray:
    """The distribution's characteristic life (substituted scale) at stresses
    ``Z`` (an n×k array) — i.e. ``phi(Z)``, flattened to 1-D."""
    with np.errstate(all="ignore"):
        return np.asarray(model.phi(np.atleast_2d(Z)), dtype=float).ravel()


def _build_payload(
    model, inputs, distribution_id, life_model_id, unit, stress_cols, stress_labels, stress_units=None
) -> dict:
    entry = LIFE_MODELS[life_model_id]
    dist_name = DISTRIBUTIONS[distribution_id]["name"]
    x, Z = inputs["x"], inputs["Z"]
    k_dist = int(getattr(model, "k_dist", 1) or 1)
    params = np.asarray(model.params, dtype=float)
    try:
        ses = np.asarray(model.standard_errors(), dtype=float).ravel()
        if ses.size != params.size:
            ses = None
    except Exception:  # noqa: BLE001
        left_out("alt._build_payload")
        ses = None

    model_names = list(getattr(model, "parameter_names", []) or [])

    def _ci(i):
        if ses is None or not np.isfinite(ses[i]):
            return None
        # SurPyval's own 90% Wald interval (#231): on the log scale for a
        # positive shape parameter, so it stays inside its support; a
        # positive life-stress coefficient (Arrhenius' b) on the log scale
        # too (#262); the unbounded coefficients' is symmetric.
        if i < len(model_names):
            ci = param_interval(model, model_names[i], rule.LEVEL, "wald")
            if ci is not None:
                return ci
            if _bounded_coefficient(model, model_names[i]) is not None:
                return None  # never a symmetric interval that leaves its support
        return [float(params[i] - rule.Z * ses[i]), float(params[i] + rule.Z * ses[i])]

    # Distribution shape parameters: every one but the life parameter (a
    # fixed placeholder the life-stress relationship replaces: index 0 for
    # most, the gamma's rate beta at index 1). Names come from the distribution.
    dist_param_names = list(getattr(dist_of(distribution_id), "parameter_names", []) or [])
    shape_params = []
    for i in shape_indices(distribution_id):
        name = dist_param_names[i] if i < len(dist_param_names) else f"p{i}"
        shape_params.append({"name": name, "value": float(params[i]), "ci": _ci(i)})

    # Life-stress coefficients: the phi parameters, in map order.
    pm = getattr(entry["model"], "phi_param_map", {}) or {}
    coeffs = []
    for name, off in sorted(pm.items(), key=lambda kv: kv[1]):
        idx = k_dist + off
        if idx < params.size:
            coeffs.append({"name": name, "value": float(params[idx]), "ci": _ci(idx)})

    labels = stress_labels or list(stress_cols)
    units = list(stress_units or []) + [""] * len(stress_cols)
    stresses = [{"key": f"s{j + 1}", "column": stress_cols[j], "label": labels[j],
                 **({"unit": units[j]} if units[j] else {})}
                for j in range(len(stress_cols))]
    # The plots' axis and legend labels carry the unit (#265), unless the
    # label already names it ("Voltage (kV)").
    labels = [stress_display_label(labels[j], units[j]) for j in range(len(stress_cols))]

    # Per test-stress level: the fitted characteristic life at each unique stress
    # combination present in the data, plus the observed count.
    uniq, counts = _unique_rows(Z)
    life_at_uniq = _characteristic_life(model, uniq)
    failed = _level_failures(inputs, uniq)
    own = _own_fits(dist_of(distribution_id), inputs, uniq, failed, distribution_id)
    levels = []
    for row, cnt, life, nf, mine in zip(uniq, counts, life_at_uniq, failed, own):
        levels.append({
            "stress": [float(v) for v in row],
            "n": int(cnt),
            "failures": int(round(nf)),
            "characteristic_life": float(life) if np.isfinite(life) else None,
            **({"own": mine} if mine else {}),
        })

    payload = {
        "kind": "alt",
        "unit": canonical_unit(unit),
        "distribution": dist_name,
        "distribution_id": distribution_id,
        "life_model": entry["name"],
        "life_model_id": life_model_id,
        "n": int(np.shape(x)[0]),
        **({"interval_censored": True} if is_interval(inputs) else {}),
        "bounds_methods": bounds_methods(inputs),
        "stresses": stresses,
        "params": shape_params,
        "coefficients": coeffs,
        "ci_level": rule.LEVEL,  # every interval here, two-sided (at_level moves a fit saved before)
        "levels": levels,
        "n_failures": int(round(float(np.sum(failed)))),
        "life_stress_plot": _life_stress_plot(model, Z, uniq, life_at_uniq, entry, labels, inputs),
        # Two stresses: the same relationship read along the second stress,
        # a line for each tested level of the first (the page shows the two
        # charts side by side).
        **({"life_stress_plot_2": _life_stress_plot(model, Z, uniq, life_at_uniq, entry, labels, inputs,
                                                    primary=1)}
           if Z.shape[1] > 1 else {}),
        "probability_plot": _probability_plot(
            model, dist_of(distribution_id), inputs, k_dist, uniq, life_at_uniq, labels, distribution_id
        ),
        "gof": _gof(model),
        **({"activation_energy": ea} if (ea := activation_energy(model)) else {}),
        "functions": {"evaluate_path": None},  # filled by the service with the model id
    }
    return _json_safe(payload)


def dist_of(distribution_id: str):
    return DISTRIBUTIONS[distribution_id]["dist"]


def _unique_rows(Z: np.ndarray):
    """Unique stress rows and their counts, order-stable by first appearance."""
    Z = np.atleast_2d(Z)
    seen: "OrderedDict[tuple, int]" = OrderedDict()
    for row in Z:
        key = tuple(np.round(row, 9).tolist())
        seen[key] = seen.get(key, 0) + 1
    rows = np.array([list(k) for k in seen.keys()], dtype=float)
    counts = np.array(list(seen.values()), dtype=int)
    return rows, counts


def _level_failures(inputs: dict, uniq: np.ndarray) -> np.ndarray:
    """The failures at each tested level (``uniq``'s rows): the rows not
    right-censored (seen to fail, found failed between inspections, or
    before the first), weighted by their counts."""
    Z = np.atleast_2d(np.asarray(inputs["Z"], dtype=float))
    c = inputs.get("c")
    failed = np.ones(Z.shape[0]) if c is None else (np.asarray(c) != 1).astype(float)
    n = inputs.get("n")
    if n is not None:
        failed = failed * np.asarray(n, dtype=float)
    keys = np.round(Z, 9)
    out = np.zeros(len(uniq))
    for i, row in enumerate(np.round(np.atleast_2d(uniq), 9)):
        out[i] = float(failed[np.all(keys == row, axis=1)].sum())
    return out


#: Levels fitted on their own (:func:`_own_fits`), at most: past this the
#: stress is continuous (each unit at its own), and no level has a fit.
_MAX_OWN_FITS = 40


def _own_fits(dist, inputs: dict, uniq: np.ndarray, failed: np.ndarray, distribution_id: str = "weibull") -> list:
    """Each tested level's distribution fitted on its own data alone (as the
    probability plot's points are placed): its own characteristic life (the
    parameter the life-stress model replaces) and shape, with 90% intervals,
    for the Diagnostics tab's "is the shape the same at every stress?" and
    "do the levels follow the life model?" charts. None for a level with
    fewer than two failures or no verified fit."""
    out: list = [None] * len(uniq)
    if len(uniq) > _MAX_OWN_FITS:
        return out
    x, Z = inputs["x"], np.round(np.atleast_2d(np.asarray(inputs["Z"], dtype=float)), 9)
    names = list(getattr(dist, "param_names", None) or getattr(dist, "parameter_names", []) or [])
    for i, row in enumerate(np.round(np.atleast_2d(uniq), 9)):
        if failed[i] < 2:
            continue
        mask = np.all(Z == row, axis=1)
        kwargs = {"x": x[mask]}
        for key in ("c", "n", "t"):
            if inputs.get(key) is not None:
                kwargs[key] = np.asarray(inputs[key])[mask]
        try:
            with ignore_warnings(), np.errstate(all="ignore"):
                fit = dist.fit(**kwargs)
        except Exception:  # noqa: BLE001 - a level too small or all censored
            left_out("alt._own_fits")
            continue
        if getattr(fit, "maximum", "verified") not in (None, "verified"):
            continue
        params = np.asarray(fit.params, dtype=float)
        if not np.all(np.isfinite(params)):
            continue
        fit_names = list(getattr(fit, "param_names", None) or names or [f"p{k}" for k in range(params.size)])

        def interval(name):
            try:
                with ignore_warnings(), np.errstate(all="ignore"):
                    ci = np.asarray(fit.param_cb(name, alpha_ci=rule.ALPHA, bound="two-sided"), dtype=float).ravel()
            except Exception:  # noqa: BLE001 - no covariance
                left_out("alt._own_fits.interval")
                return None
            return [float(ci[0]), float(ci[1])] if ci.size == 2 and np.all(np.isfinite(ci)) else None

        # On the model's scale: the characteristic life the life parameter
        # stands for (a lognormal's exp(mu), a gamma's 1/beta), its interval
        # mapped the same way (the reciprocal swaps the ends).
        li = life_index(distribution_id)
        ci = interval(fit_names[li]) if li < len(fit_names) else None
        life_ci = sorted(float(v) for v in param_to_life(distribution_id, ci)) if ci else None
        out[i] = {
            "life": float(param_to_life(distribution_id, params[li])),
            "life_ci": life_ci if life_ci and all(np.isfinite(life_ci)) else None,
            "shape": [{"name": fit_names[k], "value": float(params[k]), "ci": interval(fit_names[k])}
                      for k in shape_indices(distribution_id) if k < min(params.size, len(fit_names))],
        }
    return out


def _life_stress_plot(model, Z, uniq, life_at_uniq, entry, labels, inputs=None, primary: int = 0) -> dict:
    """Characteristic-life-vs-stress data: fitted line(s) over the stress range
    (extended below the lowest tested stress toward use level), plus the fitted
    point at each tested level. For two stresses we draw one line per unique
    level of the other stress, plotted against the ``primary`` one (0: the
    first stress, 1: the second)."""
    two = Z.shape[1] > 1
    other = 1 - primary if two else None
    zc = Z[:, primary]
    lo, hi = float(np.min(zc)), float(np.max(zc))
    span = hi - lo or max(abs(hi), 1.0)
    grid = np.linspace(lo - 0.4 * span, hi + 0.1 * span, 120)

    def line_for(secondary_val):
        if not two:
            G = grid.reshape(-1, 1)
        else:
            G = np.empty((grid.size, 2))
            G[:, primary] = grid
            G[:, other] = secondary_val
        life = _characteristic_life(model, G)
        keep = np.isfinite(life) & (life > 0)
        return {
            "stress": grid[keep].tolist(),
            "life": life[keep].tolist(),
            "secondary": None if not two else float(secondary_val),
        }

    if not two:
        lines = [line_for(None)]
    else:
        sec_levels = sorted({float(v) for v in np.round(uniq[:, other], 9)})
        lines = [line_for(s) for s in sec_levels]

    points = [
        {"stress": float(row[primary]),
         "life": float(life) if np.isfinite(life) else None,
         "secondary": None if not two else float(row[other])}
        for row, life in zip(uniq, life_at_uniq)
    ]
    out = {
        "x_label": labels[primary],
        "y_label": "Characteristic life",
        "log_y": bool(entry["log_y"]),
        "lines": lines,
        "points": points,
        "secondary_label": labels[other] if two else None,
    }
    if inputs is not None and is_interval(inputs):
        out["observations"] = _interval_observations(inputs, primary)
    return out


# Rows drawn on the life-stress plot for inspection data, at most.
_MAX_PLOTTED_ROWS = 2000


def _interval_observations(inputs: dict, primary: int = 0) -> dict:
    """Inspection data on the life-stress plot (#237): each unit found failed
    between two inspections as a vertical range at its stress, and each one
    seen to fail at a known time as a point. Units still running aren't drawn
    (they have no failure time). Past ``_MAX_PLOTTED_ROWS`` rows an evenly
    spaced subset is drawn and ``shown`` says how many."""
    x = np.asarray(inputs["x"], dtype=float)
    s = np.asarray(inputs["Z"], dtype=float)[:, primary]
    c = inputs.get("c")
    lo, hi = x[:, 0], x[:, 1]
    if c is None:
        c = np.where(lo == hi, 0, np.where(np.isfinite(hi), 2, 1))
    c = np.asarray(c)
    ranged = (c == 2) & np.isfinite(hi) & (hi > lo)
    exact = (c == 0) & np.isfinite(lo)
    idx_r, idx_e = np.flatnonzero(ranged), np.flatnonzero(exact)
    total = idx_r.size + idx_e.size
    if total > _MAX_PLOTTED_ROWS:
        idx_r = idx_r[np.linspace(0, idx_r.size - 1, _MAX_PLOTTED_ROWS * idx_r.size // total).astype(int)] \
            if idx_r.size else idx_r
        idx_e = idx_e[np.linspace(0, idx_e.size - 1, _MAX_PLOTTED_ROWS * idx_e.size // total).astype(int)] \
            if idx_e.size else idx_e
    ranges = {"stress": [], "time": []}
    for i in idx_r:
        # One trace, segments split by gaps (null), so the plot stays light.
        ranges["stress"] += [float(s[i]), float(s[i]), None]
        # A lower bound of 0 (failed before the first inspection) is kept: the
        # app draws it to the foot of a logarithmic axis.
        ranges["time"] += [float(max(lo[i], 0.0)), float(hi[i]), None]
    return {
        "ranges": ranges,
        "failures": {"stress": s[idx_e].tolist(), "time": lo[idx_e].tolist()},
        "n_ranges": int(ranged.sum()),
        "n_failures": int(exact.sum()),
        "shown": int(idx_r.size + idx_e.size),
    }


_EPS = 1e-6


def _stress_label(row, labels) -> str:
    """Legend label for a stress level, e.g. ``Voltage (kV)=30`` or, for two
    stresses, ``Temperature (°C)=80 · Load=0.9``."""
    return " · ".join(f"{labels[j]}={_num(float(v))}" for j, v in enumerate(row))


def _num(v: float) -> str:
    return f"{v:g}"


def _probability_plot(model, dist, inputs, k_dist, uniq, life_at_uniq, labels,
                      distribution_id: str = "weibull") -> dict | None:
    """Per-stress-level probability plot on the distribution's own paper.

    For each tested stress level: the failure points (empirical plotting
    positions) as a scatter, and the model's fitted CDF for that level as a
    line — all linearised with the distribution's ``mpp`` transforms, so a good
    fit at every level plots as parallel straight lines (common shape) and the
    data hugging them confirms the fit. Returns ``None`` if the distribution has
    no probability paper.
    """
    if not (hasattr(dist, "mpp_x_transform") and hasattr(dist, "mpp_y_transform")):
        return None
    x, Z = inputs["x"], inputs["Z"]
    c = inputs.get("c")
    n = inputs.get("n")
    t = inputs.get("t")
    shape = [float(np.asarray(model.params, dtype=float)[i]) for i in shape_indices(distribution_id)]

    def tx(vals):
        return np.asarray(dist.mpp_x_transform(np.asarray(vals, dtype=float)), dtype=float)

    def ty(p):
        p = np.clip(np.asarray(p, dtype=float), _EPS, 1 - _EPS)
        return np.asarray(dist.mpp_y_transform(p, *shape), dtype=float)

    series = []
    all_x, all_t = [], []
    for row, life in zip(uniq, life_at_uniq):
        if not np.isfinite(life) or life <= 0:
            continue
        mask = np.all(np.isclose(Z, row, rtol=0, atol=0), axis=1)
        xs = x[mask]
        if xs.size == 0:
            continue
        cs = c[mask] if c is not None else None
        ns = n[mask] if n is not None else None

        # Empirical plotting positions from a quick per-level fit of the base
        # distribution (positions are the data's median ranks — the line we draw
        # is the ALT model's, not this throwaway fit).
        scatter = None
        try:
            fit_kwargs = {"x": xs}
            if cs is not None:
                fit_kwargs["c"] = cs
            if ns is not None:
                fit_kwargs["n"] = ns
            if t is not None:
                fit_kwargs["t"] = t[mask]
            per_level = note_fit(dist.fit(**fit_kwargs))
            # Inspection (interval) and left-censored data have no exact
            # failure times to rank: the Turnbull estimate places them (#237).
            turnbull = xs.ndim == 2 or (cs is not None and np.any(np.isin(cs, (-1, 2))))
            pdata = per_level.get_plot_data(heuristic="Turnbull" if turnbull else "Nelson-Aalen")
            sx = np.asarray(pdata["x_"], dtype=float)
            sF = np.asarray(pdata["F"], dtype=float)
            # Only failures are plotted; censored units adjust the positions.
            keep = (np.ones(sx.size, dtype=bool) if turnbull
                    else failure_positions_mask(per_level, sx.size))
            keep &= np.isfinite(sx) & (sx > 0) & np.isfinite(sF) & (sF > 0)
            if keep.any():
                scatter = {"x": tx(sx[keep]).tolist(), "y": ty(sF[keep]).tolist()}
                all_t.extend(sx[keep].tolist())
        except Exception:  # noqa: BLE001 - a level may be too small / all-censored
            left_out("alt._probability_plot")
            scatter = None

        # Fitted line for this level: the base distribution at (characteristic
        # life, shape) evaluated over the level's time range.
        lv = dist.from_params(dist_params_at(distribution_id, model, float(life)))
        obs = np.asarray(xs, dtype=float).ravel()
        obs = obs[np.isfinite(obs) & (obs > 0)]
        lo = float(obs.min()) * 0.6 if obs.size else float(life) * 0.1
        hi = float(obs.max()) * 1.4 if obs.size else float(life) * 2.0
        grid = np.linspace(max(lo, _EPS), hi, 80)
        with np.errstate(all="ignore"):
            cdf = np.asarray(lv.ff(grid), dtype=float)
        lk = np.isfinite(cdf) & (cdf > _EPS) & (cdf < 1 - _EPS)
        line = {"x": tx(grid[lk]).tolist(), "y": ty(cdf[lk]).tolist()}
        all_t.extend(grid[lk].tolist())

        series.append({
            "label": _stress_label(row, labels),
            "stress": [float(v) for v in row],
            "scatter": scatter,
            "line": line,
        })
        all_x.extend(line["x"])

    if not series:
        return None

    # Axis ticks: real times on the (transformed) x-axis, standard probability
    # levels on the y-axis.
    t_arr = np.asarray(all_t, dtype=float)
    x_ticks = _time_ticks(dist, t_arr, tx)
    probs = [0.01, 0.05, 0.1, 0.25, 0.5, 0.9, 0.99]
    y_ticks = {
        "vals": ty(np.asarray(probs)).tolist(),
        "labels": [f"{int(p * 100)}%" if p * 100 >= 1 else f"{p * 100:g}%" for p in probs],
    }
    return {
        "distribution": _dist_name(dist),
        "series": series,
        "x_ticks": x_ticks,
        "y_ticks": y_ticks,
    }


def _dist_name(dist) -> str:
    for entry in DISTRIBUTIONS.values():
        if entry["dist"] is dist:
            return entry["name"]
    return getattr(dist, "name", "")


def _time_ticks(dist, times: np.ndarray, tx) -> dict:
    """Nice real-time ticks placed on the transformed x-axis. Uses decades when
    the x-transform is logarithmic (Weibull/Lognormal/…), else linear ticks."""
    times = times[np.isfinite(times) & (times > 0)]
    if times.size == 0:
        return {"vals": [], "labels": []}
    lo, hi = float(times.min()), float(times.max())
    # Detect a log-like transform: ln stretches [1,10] by ~2.30.
    d1 = float(tx(np.array([1.0, 10.0]))[1] - tx(np.array([1.0, 10.0]))[0])
    log_like = abs(d1 - np.log(10.0)) < 1e-6
    if log_like:
        # 1-2-5 steps per decade, clipped to the data range: plain decades often
        # put only a single tick inside the plotted span.
        import math
        e0, e1 = math.floor(math.log10(lo)), math.ceil(math.log10(hi))
        vals = [m * 10.0 ** e for e in range(e0, e1 + 1) for m in (1, 2, 5)]
        vals = [v for v in vals if lo * 0.95 <= v <= hi * 1.05]
        if len(vals) < 2:  # very narrow span — fall back to the endpoints
            vals = [lo, hi]
    else:
        vals = list(np.linspace(lo, hi, 6))
    vals = sorted(v for v in vals if v > 0)
    return {"vals": tx(np.asarray(vals)).tolist(), "labels": [_tick_label(v) for v in vals]}


def _tick_label(v: float) -> str:
    """Readable axis label: plain integers with separators up to 1e7, else 1e/sci."""
    if v >= 1 and v < 1e7 and abs(v - round(v)) < 1e-6:
        return f"{int(round(v)):,}"
    return f"{v:g}"


def _gof(model) -> list:
    out = []
    for attr, label in (("aic", "AIC"), ("bic", "BIC"), ("neg_ll", "Neg. log-likelihood")):
        v = getattr(model, attr, None)
        if callable(v):
            try:
                v = v()
            except Exception:
                left_out("alt._gof")
                v = None
        if v is not None and np.isfinite(float(v)):
            out.append({"id": attr, "label": label, "value": float(v)})
    return out


# ---------------------------------------------------------------------------
# Evaluate at a use-level stress
# ---------------------------------------------------------------------------
def evaluate(
    model,
    use_stress: list,
    life_model_id: str,
    ref_stress: Optional[list] = None,
    points: int = 300,
    *,
    mission_time: Optional[float] = None,
    confidence: float = rule.LEVEL,
    bounds_method: Optional[str] = "wald",
    tested=None,
) -> dict:
    """Reliability at a *use-level* stress: sf/ff/hf/… over a time grid, key
    metrics, the extrapolated characteristic life, and — when a reference (test)
    stress is given — the acceleration factor between them. ``mission_time``
    adds the reliability over that mission. With ``bounds_method`` (Wald by
    default, instant; None for none) it carries the confidence bounds of
    :func:`use_level_bounds` too (#231). ``tested`` (the tested levels'
    stress rows; the model's own data when it has them) adds ``life_lines``:
    the life-stress line along each stress from the tested range to the use
    stress, the other stress held at its use value (:func:`life_lines`).
    """
    Zuse = _use_row(use_stress, life_model_id)
    if mission_time is not None:
        mission_time = _mission_time(mission_time)

    life_use = float(_characteristic_life(model, Zuse)[0])
    # A fine grid at the use stress, extended until failure is (nearly)
    # certain: it backs up the B-lives where SurPyval's quantile function
    # (qf, 0.23) gives none.
    hi = _grid_extent(model, Zuse, life_use, target=0.9999)
    fine = np.linspace(0.0, hi, 4000)
    Zfine = np.repeat(Zuse, fine.size, axis=0)
    with np.errstate(all="ignore"):
        ff_fine = np.clip(np.nan_to_num(np.asarray(model.ff(fine, Zfine), dtype=float), nan=0.0), 0.0, 1.0)

    # Curves for the calculator over a display grid to the 0.999 life.
    hi_disp = _grid_extent(model, Zuse, life_use, target=0.999)
    grid = np.linspace(0.0, hi_disp, points)
    curves = _eval_functions(model, grid, np.repeat(Zuse, grid.size, axis=0))

    # The mean life is SurPyval's (``mean``), with its two-sided interval
    # (``mean_cb``); None where it is infinite.
    mean = mean_at_use(model, Zuse, confidence)
    metrics = {
        "characteristic_life": life_use if np.isfinite(life_use) else None,
        "mean_life": mean["value"] if mean else None,
    }
    exact_q = _quantiles(model, Zuse, [0.5, 0.1, 0.01])
    for q, key, v in zip((0.5, 0.1, 0.01), ("b50", "b10", "b1"), exact_q):
        metrics[key] = v if v is not None else _invert_ff(fine, ff_fine, q)
    if mission_time is not None:
        with np.errstate(all="ignore"):
            r = float(np.asarray(model.sf(np.array([mission_time]), Zuse), dtype=float).ravel()[0])
        metrics["mission_time"] = mission_time
        metrics["mission_reliability"] = r if np.isfinite(r) else None

    af = None
    if ref_stress is not None:
        Zref = np.atleast_2d(np.asarray(ref_stress, dtype=float))
        life_ref = float(_characteristic_life(model, Zref)[0])
        if np.isfinite(life_ref) and life_ref > 0 and np.isfinite(life_use):
            af = {"ref_stress": [float(v) for v in Zref.ravel()],
                  "value": life_use / life_ref}

    out = {
        "use_stress": [float(v) for v in Zuse.ravel()],
        "curves": curves,
        "metrics": metrics,
        "acceleration_factor": af,
        "t_max": float(hi_disp),
        "mean_life": mean,
        "activation_energy": activation_energy(model),
    }
    if tested is None and getattr(model, "data", None) is not None:
        tested = getattr(model.data, "Z", None)
    if tested is not None and len(tested):
        out["life_lines"] = life_lines(model, Zuse, tested)
        uniq, _ = _unique_rows(np.atleast_2d(np.asarray(tested, dtype=float)))
        out["tested_lives"] = tested_lives(model, uniq.tolist())
    if bounds_method is not None:
        try:
            out["bounds"] = use_level_bounds(
                model, use_stress, life_model_id, method=bounds_method, confidence=confidence,
                mission_time=mission_time, t_max=hi_disp)
        except FitError as exc:
            out["bounds"] = None
            out["bounds_note"] = client_message(exc)
    return _json_safe(out)


# ---------------------------------------------------------------------------
# Confidence bounds at the use stress (#231)
# ---------------------------------------------------------------------------
#: SurPyval 0.23's bound methods on a regression model: Wald (delta method,
#: instant), likelihood ratio (#583: a search of the likelihood, about a
#: second or two) and the conditional parametric bootstrap (#617: BCa
#: interval over ``n_boot`` refits; tens of seconds, so a compute job).
BOUND_METHODS = ("wald", "lr", "bootstrap")
METHOD_NAMES = {"wald": "Wald (Fisher matrix)", "lr": "Likelihood ratio", "bootstrap": "Bootstrap (BCa)"}
DEFAULT_CONFIDENCE = rule.LEVEL  # the app's 90% (two-sided band, one-sided life bounds)
#: Bootstrap refits: SurPyval's default. 1000 is steadier at a 5% tail, at
#: five times the cost.
DEFAULT_N_BOOT = 200
MAX_N_BOOT = 1000
#: The bootstrap's seed: fixed, so a model's bootstrap bounds are the same
#: on every run (and the refits are shared by the band, the B-lives and the
#: coefficients, as SurPyval keeps them per integer seed).
BOOTSTRAP_SEED = 231
#: Points of the band on the reliability curve. The likelihood-ratio band
#: searches the likelihood at each one (~30 ms a point), so it gets fewer.
BAND_POINTS = {"wald": 120, "lr": 41, "bootstrap": 120}
#: Fewer failures than this and no method holds its nominal coverage when
#: extrapolating (SurPyval's study, #583/#617: 90% bounds covered 0.71-0.87
#: with 11 failures, 0.88-0.90 with 46).
FEW_FAILURES = 20
#: Rows the likelihood-ratio and bootstrap bounds take in one request.
MAX_ROWS_LR = 5_000
MAX_ROWS_BOOTSTRAP = 5_000


def life_lines(model, Zuse: np.ndarray, tested) -> list:
    """The life-stress line along each stress, through the use stress: one
    per stress column, over that stress from below the tested range (or the
    use stress, if lower) to above it (or the use stress, if higher), the
    other stress held at its use value. The model page draws it to the use
    point on the life-stress charts."""
    T = np.atleast_2d(np.asarray(tested, dtype=float))
    use = np.atleast_2d(np.asarray(Zuse, dtype=float))
    out = []
    for j in range(use.shape[1]):
        lo, hi = float(np.nanmin(T[:, j])), float(np.nanmax(T[:, j]))
        span = hi - lo or max(abs(hi), 1.0)
        a = min(lo - 0.4 * span, float(use[0, j]))
        b = max(hi + 0.1 * span, float(use[0, j]))
        grid = np.linspace(a, b, 120)
        G = np.repeat(use, grid.size, axis=0)
        G[:, j] = grid
        life = _characteristic_life(model, G)
        keep = np.isfinite(life) & (life > 0)
        line = {"stress": grid[keep].tolist(), "life": life[keep].tolist()}
        band = _life_band(model, G[keep], life[keep])
        if band:
            line.update(band)
        line["quantiles"] = _quantile_line(model, G[keep])
        out.append(line)
    return out


#: The lives the life-stress chart can draw beside the characteristic life:
#: the median (B50) and the B10, each with its one-sided lower bound.
CHART_LIVES = (("b50", 0.5), ("b10", 0.1))


def _quantile_line(model, G: np.ndarray, confidence: float = rule.LEVEL) -> dict:
    """SurPyval's median and B10 life at each stress row of ``G``
    (``qf``) with their one-sided lower bounds (``quantile_cb``, Wald), for
    the life-stress chart: ``{"b50": {"life", "lower"}, "b10": {...},
    "level", "bound": "lower"}``. A life or bound SurPyval can't give is
    None; a whole line it can't give is left out."""
    out: dict = {"level": confidence, "bound": rule.LIFE_BOUND}
    for key, p in CHART_LIVES:
        probs = np.full(G.shape[0], p)
        try:
            with np.errstate(all="ignore"), ignore_warnings():
                life = np.asarray(model.qf(probs, G), dtype=float).ravel()
                lower = np.asarray(model.quantile_cb(probs, G, alpha_ci=1.0 - confidence, bound="lower"),
                                   dtype=float).ravel()
        except Exception:  # noqa: BLE001 - no covariance: the line without it, or none
            left_out("alt._quantile_line")
            continue
        if life.size != G.shape[0] or lower.size != G.shape[0]:
            continue
        out[key] = {"life": [_finite_or_none(v) for v in life], "lower": [_finite_or_none(v) for v in lower]}
    return out


def tested_lives(model, tested, confidence: float = rule.LEVEL) -> list:
    """The median and B10 life (with their one-sided lower bounds) at each
    tested level's stress row, in the order given: the tested-level marks
    on the life-stress chart when it shows the median or the B10."""
    rows = [list(map(float, r)) for r in (tested or [])]
    if not rows:
        return []
    T = np.atleast_2d(np.asarray(rows, dtype=float))
    lives = _quantile_line(model, T, confidence)
    out = []
    for i, row in enumerate(rows):
        entry: dict = {"stress": row}
        for key, _ in CHART_LIVES:
            if key in lives:
                entry[key] = lives[key]["life"][i]
                entry[f"{key}_lower"] = lives[key]["lower"][i]
        out.append(entry)
    return out


def mean_at_use(model, Zuse: np.ndarray, confidence: float = rule.LEVEL) -> Optional[dict]:
    """SurPyval's mean life (MTTF) at the use stress (``mean``) with its
    two-sided interval (``mean_cb``, the delta method on the log of the
    mean): ``{"value", "ci", "level", "bound": "two-sided", "method":
    "wald"}``. None where the mean is infinite or can't be had (a mean is
    never shown where it can be infinite); ``ci`` None where it has no
    finite interval."""
    try:
        with np.errstate(all="ignore"), ignore_warnings():
            value = float(np.asarray(model.mean(Zuse), dtype=float).ravel()[0])
    except Exception:  # noqa: BLE001 - no mean
        left_out("alt.mean_at_use")
        return None
    if not math.isfinite(value):
        return None
    ci = None
    try:
        with np.errstate(all="ignore"), ignore_warnings():
            b = np.asarray(model.mean_cb(Zuse, alpha_ci=1.0 - confidence, bound="two-sided"),
                           dtype=float).ravel()
        if b.size == 2 and np.all(np.isfinite(b)):
            ci = [float(min(b)), float(max(b))]
    except Exception:  # noqa: BLE001 - no covariance: the mean without its interval
        left_out("alt.mean_at_use#2")
        ci = None
    return {"value": value, "ci": ci, "level": confidence, "bound": "two-sided", "method": "wald"}


def activation_energy(model, confidence: float = rule.LEVEL) -> Optional[dict]:
    """SurPyval's activation energy of a thermally activated model
    (``activation_energy()``: Arrhenius and Eyring), in eV with its
    two-sided Wald interval, and ``E_a / k_B`` in kelvin: ``{"value", "ci",
    "kelvin", "level", "method"}``. None for a life model SurPyval gives
    none for."""
    try:
        with np.errstate(all="ignore"), ignore_warnings():
            e = model.activation_energy(alpha_ci=1.0 - confidence)
    except Exception:  # noqa: BLE001 - not thermal, or no covariance
        left_out("alt.activation_energy")
        return None
    value = _finite_or_none(e.get("activation_energy"))
    if value is None:
        return None
    lo, hi = _finite_or_none(e.get("lower")), _finite_or_none(e.get("upper"))
    return {
        "value": value,
        "ci": [lo, hi] if lo is not None and hi is not None else None,
        "kelvin": _finite_or_none(e.get("kelvin")),
        "level": confidence,
        "method": "wald",
    }


def common_shape(model) -> Optional[dict]:
    """SurPyval's likelihood-ratio test that the shape is the same at every
    tested stress (``common_shape_test()``, Nelson 1990: each level's own
    shape against one shape for all, chi-squared on k - 1 degrees of
    freedom; a level with fewer than two failures is left out). ``{"computed":
    True, "statistic", "df", "p", "parameter", "common_shape", "shapes":
    [{"stress", "shape"}], "left_out": [{"stress", "failures"}]}``; ``{"computed":
    False, "detail"}`` where SurPyval can't run it (it says why); None for a
    distribution with no shape (the exponential)."""
    if len(list(getattr(model.distribution, "parameter_names", []) or [])) < 2:
        return None
    try:
        with np.errstate(all="ignore"), ignore_warnings():
            t = model.common_shape_test()
    except ValueError as exc:
        return {"computed": False, "detail": _plain_text(str(exc)).rstrip(".")}
    return {
        "computed": True,
        "statistic": _finite_or_none(t.get("statistic")),
        "df": int(t.get("df")),
        "p": _finite_or_none(t.get("p_value")),
        "parameter": t.get("parameter"),
        "common_shape": _finite_or_none(t.get("common_shape")),
        "shapes": [{"stress": [float(v) for v in k], "shape": _finite_or_none(v)}
                   for k, v in (t.get("shapes") or {}).items()],
        "left_out": [{"stress": [float(v) for v in k], "failures": int(v)}
                     for k, v in (t.get("left_out") or {}).items()],
    }


def _life_band(model, G: np.ndarray, life: np.ndarray, confidence: float = rule.LEVEL) -> dict | None:
    """A two-sided Wald band on the life along a life-stress line (the delta
    method on the log life at each point, as :func:`life_at_use_interval`),
    so the chart shows how soft the extrapolated end is: ``{lower, upper,
    level}``, or None where the fit has no usable covariance."""
    from scipy.stats import norm

    z = float(norm.ppf(0.5 + confidence / 2.0))
    lower, upper = [], []
    for row, value in zip(G, life):
        se = _log_life_se(model, np.atleast_2d(row), float(value))
        if se is None:
            return None
        with np.errstate(all="ignore"):
            lo, hi = float(value * np.exp(-z * se)), float(value * np.exp(z * se))
        lower.append(lo if np.isfinite(lo) else None)
        upper.append(hi if np.isfinite(hi) else None)
    return {"lower": lower, "upper": upper, "level": confidence}


def _use_row(use_stress, life_model_id: str) -> np.ndarray:
    Zuse = np.atleast_2d(np.asarray(use_stress, dtype=float))
    if Zuse.shape[0] != 1 or Zuse.shape[1] != LIFE_MODELS[life_model_id]["n_stress"]:
        raise FitError("Use-stress dimensions don't match the fitted model.")
    if not np.all(np.isfinite(Zuse)):
        raise FitError("Use-level stresses must be finite numbers.")
    return Zuse


def _mission_time(value) -> float:
    try:
        t = float(value)
    except (TypeError, ValueError):
        raise FitError("The mission time must be a number.") from None
    if not np.isfinite(t) or t <= 0:
        raise FitError("The mission time must be a positive number.")
    return t


def check_method(method: Optional[str]) -> str:
    m = (method or "wald").strip().lower()
    if m not in BOUND_METHODS:
        raise FitError(f"Unknown bounds method '{method}'. Choose one of: {', '.join(BOUND_METHODS)}.")
    return m


def check_confidence(confidence) -> float:
    try:
        c = float(confidence)
    except (TypeError, ValueError):
        raise FitError("The confidence level must be a number between 0 and 1.") from None
    if not 0.5 <= c < 1.0:
        raise FitError("The confidence level must be at least 0.5 and below 1 (e.g. 0.9 or 0.95).")
    return c


def check_n_boot(n_boot) -> int:
    try:
        n = int(n_boot)
    except (TypeError, ValueError):
        raise FitError("n_boot must be a whole number.") from None
    if not 100 <= n <= MAX_N_BOOT:
        raise FitError(f"n_boot must be between 100 and {MAX_N_BOOT}.")
    return n


def _quantiles(model, Zuse: np.ndarray, probs: list) -> list:
    """B-lives from SurPyval's quantile function (``qf``, 0.23), None where it
    gives none."""
    try:
        with np.errstate(all="ignore"), ignore_warnings():
            q = np.asarray(model.qf(np.asarray(probs, dtype=float), Zuse), dtype=float).ravel()
    except Exception:  # noqa: BLE001 - fall back to the grid
        left_out("alt._quantiles")
        return [None] * len(probs)
    return [float(v) if np.isfinite(v) else None for v in q]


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


def has_data(model) -> bool:
    """Whether a live model still holds the data it was fitted to: the
    likelihood-ratio and bootstrap bounds need it; a model rehydrated from
    its saved dict doesn't keep it."""
    return getattr(model, "data", None) is not None


def n_failures(model) -> Optional[float]:
    """Failures (and inspection-interval failures) the model was fitted to."""
    data = getattr(model, "data", None)
    try:
        c = np.asarray(data.c if hasattr(data, "c") else data["c"]).ravel()
        n = np.asarray(data.n if hasattr(data, "n") else data["n"], dtype=float).ravel()
        return float(n[np.isin(c, (0, 2))].sum())
    except Exception:  # noqa: BLE001
        left_out("alt.n_failures")
        return None


def _plain_warning(text: str) -> str:
    """A SurPyval warning in the app's words (it names its own arguments)."""
    return (text.replace("method='lr'", "the likelihood-ratio method")
                .replace("method='wald'", "the Wald method")
                .replace("cb()", "the reliability bounds"))


#: The probability at which each distribution's quantile *is* its
#: characteristic life (the scale the life-stress model replaces), whatever
#: the shape: 1 - 1/e for the Weibull and the exponential, the median for the
#: lognormal and the normal. The gamma's depends on its fitted shape, so it
#: has none.
_LIFE_QUANTILE = {
    "Weibull": 1.0 - math.exp(-1.0),
    "Exponential": 1.0 - math.exp(-1.0),
    "LogNormal": 0.5,
    "Normal": 0.5,
}
_NO_LIFE_RANGE = "No range on the life at the use stress: "
_METHOD_WORDS = {"wald": "Wald", "lr": "likelihood-ratio", "bootstrap": "bootstrap"}


def _log_life_se(model, Zuse: np.ndarray, life_use: float) -> Optional[float]:
    """The standard error of ``ln(life at the use stress)`` by the delta
    method: ``sqrt(g' V g)``, with ``V`` the fit's covariance of the
    life-stress coefficients (:meth:`covariance`, the one the Wald intervals
    on the coefficients use) and ``g`` the gradient of the log life in them
    (central differences, each step relative to its coefficient: SurPyval
    reports Arrhenius' ``b`` near 1e-6). None where there is no usable
    covariance or the life isn't a positive number."""
    phi = getattr(getattr(model, "reg_model", None), "phi", None)
    if not callable(phi) or not np.isfinite(life_use) or life_use <= 0:
        return None
    k_dist = int(getattr(model, "k_dist", 1) or 1)
    try:
        with np.errstate(all="ignore"), ignore_warnings():
            coeffs = np.asarray(model.params, dtype=float)[k_dist:]
            cov = np.asarray(model.covariance(), dtype=float)[k_dist:, k_dist:]

            def log_life(q):
                return math.log(float(np.asarray(phi(Zuse, *q), dtype=float).ravel()[0]))

            # The life model alone must give the life the page shows: it
            # wouldn't for a model that keeps its coefficients on another
            # footing, and then there is no range rather than a wrong one.
            if cov.shape != (coeffs.size, coeffs.size) or not math.isclose(
                    log_life(coeffs), math.log(life_use), rel_tol=1e-9, abs_tol=1e-9):
                return None
            grad = np.zeros(coeffs.size)
            for i, value in enumerate(coeffs):
                h = float(np.finfo(float).eps) ** (1.0 / 3.0) * (abs(float(value)) or 1.0)
                up, down = coeffs.copy(), coeffs.copy()
                up[i], down[i] = value + h, value - h
                grad[i] = (log_life(up) - log_life(down)) / (2.0 * h)
            var = float(grad @ cov @ grad)
    except Exception:  # noqa: BLE001 - no covariance, or a life that isn't positive beside the estimate
        left_out("alt._log_life_se")
        return None
    return math.sqrt(var) if np.isfinite(var) and var >= 0 else None


def life_at_use_interval(model, Zuse: np.ndarray, life_use: float, confidence: float,
                         method: str = "wald", **boot) -> tuple:
    """A two-sided interval on the life at the use stress (the characteristic
    life :func:`_characteristic_life` gives there), as ``(ci, note)``:
    ``[lower, upper]`` and None, or None and the reason there is none.

    * ``wald``: the delta method on the log of the life, so both limits stay
      positive: ``life · exp(± z · se)``, ``se`` from :func:`_log_life_se`.
    * ``lr`` and ``bootstrap``: SurPyval's ``quantile_cb`` (as the B-lives)
      at the probability whose quantile is the characteristic life
      (:data:`_LIFE_QUANTILE`); a gamma model has no such probability, so no
      range by these two.
    """
    from scipy.stats import norm

    if not np.isfinite(life_use) or life_use <= 0:
        return None, _NO_LIFE_RANGE + "the life there isn't a positive number."
    if method == "wald":
        se = _log_life_se(model, Zuse, life_use)
        if se is None:
            return None, _NO_LIFE_RANGE + "the fit has no usable covariance for its life-stress coefficients."
        half = float(norm.ppf(0.5 + confidence / 2.0)) * se
        with np.errstate(all="ignore"):
            ci = [float(life_use * np.exp(-half)), float(life_use * np.exp(half))]
        if not (np.all(np.isfinite(ci)) and ci[0] > 0):
            return None, _NO_LIFE_RANGE + "it is too wide to state."
        return ci, None
    p = _LIFE_QUANTILE.get(getattr(getattr(model, "distribution", None), "name", None))
    if p is not None:
        # Only where that quantile is the life shown, to the last digits.
        q = _quantiles(model, Zuse, [p])[0]
        if q is None or not math.isclose(q, life_use, rel_tol=1e-6):
            p = None
    if p is None:
        return None, (_NO_LIFE_RANGE + f"the {_METHOD_WORDS[method]} method has none for this distribution. "
                      "The Wald method gives one.")
    try:
        with np.errstate(all="ignore"):
            ci = np.asarray(model.quantile_cb(np.array([p]), Zuse, alpha_ci=1.0 - confidence, bound="two-sided",
                                              method=method, **boot), dtype=float).ravel()
    except Exception as exc:  # noqa: BLE001 - SurPyval's reason, in the app's words
        left_out("alt.life_at_use_interval")
        return None, _NO_LIFE_RANGE + _plain_warning(str(exc).strip() or type(exc).__name__)
    if ci.size != 2 or not np.all(np.isfinite(ci)) or not 0 < ci[0] <= ci[1]:
        return None, _NO_LIFE_RANGE + f"the {_METHOD_WORDS[method]} method found none."
    return [float(ci[0]), float(ci[1])], None


def use_level_bounds(
    model,
    use_stress: list,
    life_model_id: str,
    *,
    method: str = "wald",
    confidence: float = DEFAULT_CONFIDENCE,
    mission_time: Optional[float] = None,
    t_max: Optional[float] = None,
    n_boot: int = DEFAULT_N_BOOT,
    seed: int = BOOTSTRAP_SEED,
) -> dict:
    """Confidence bounds at a use-level stress from SurPyval 0.23 (#231):

    * ``band``: a two-sided band on the reliability R(t) over ``[0, t_max]``
      (``cb``);
    * ``b_lives``: the B10 and B1 lives with a one-sided *lower* bound
      (``quantile_cb``): the life that, with this confidence, at least 90%
      (99%) of units reach;
    * ``mission``: R(mission_time) with its one-sided lower bound (``cb``);
    * ``coefficients``: two-sided intervals on the distribution's shape and
      the life-stress coefficients (``param_cb``);
    * ``characteristic_life``: the life at the use stress with a two-sided
      interval, ``ci`` (:func:`life_at_use_interval`); where it has none,
      ``ci`` is null and ``note`` says why.

    ``method`` is ``wald`` (default), ``lr`` or ``bootstrap``; the last two
    need the data the model was fitted to (:func:`has_data`), and the
    bootstrap can't take left- or interval-censored data. Raises
    :class:`FitError` with a plain reason when the bounds can't be had.
    """
    method = check_method(method)
    confidence = check_confidence(confidence)
    Zuse = _use_row(use_stress, life_model_id)
    if mission_time is not None:
        mission_time = _mission_time(mission_time)
    alpha = 1.0 - confidence
    boot = {}
    if method == "bootstrap":
        boot = {"n_boot": check_n_boot(n_boot), "random_state": int(seed)}
    if method != "wald" and not has_data(model):
        raise FitError(f"{METHOD_NAMES[method]} bounds need the data the model was fitted to.")
    if method == "bootstrap" and getattr(model, "data", None) is not None:
        c = np.asarray(getattr(model.data, "c", None) if hasattr(model.data, "c") else model.data["c"])
        if np.any(np.isin(c, (-1, 2))):
            raise FitError("Bootstrap bounds aren't available for inspection (interval-censored) or "
                           "left-censored data: a resample would need inspection times the data don't "
                           "record. Use the Wald or likelihood-ratio method.")
    life_use = float(_characteristic_life(model, Zuse)[0])
    if t_max is None:
        t_max = _grid_extent(model, Zuse, life_use, target=0.999)
    grid = np.linspace(0.0, float(t_max), BAND_POINTS[method])

    caught_all = []
    try:
        with np.errstate(all="ignore"), collect_warnings() as caught:
            band = np.asarray(model.cb(grid, Zuse, on="sf", alpha_ci=alpha, bound="two-sided",
                                       method=method, **boot), dtype=float).reshape(-1, 2)
            probs = np.array([0.1, 0.01])
            q_hat = np.asarray(model.qf(probs, Zuse), dtype=float).ravel()
            q_lo = np.asarray(model.quantile_cb(probs, Zuse, alpha_ci=alpha, bound="lower",
                                                method=method, **boot), dtype=float).ravel()
            mission = None
            if mission_time is not None:
                r_hat = float(np.asarray(model.sf(np.array([mission_time]), Zuse), dtype=float).ravel()[0])
                r_lo = float(np.asarray(model.cb(np.array([mission_time]), Zuse, on="sf", alpha_ci=alpha,
                                                 bound="lower", method=method, **boot),
                                        dtype=float).ravel()[0])
                mission = {"time": mission_time, "reliability": r_hat, "lower": r_lo}
        caught_all.extend(caught)
    except FitError:
        raise
    except Exception as exc:  # noqa: BLE001 - SurPyval's reason, in the app's words
        reason = _plain_warning(str(exc).strip() or type(exc).__name__)
        raise FitError(f"No {METHOD_NAMES[method].lower()} bounds for this model: {reason}") from exc

    names = list(getattr(model, "parameter_names", []) or [])
    k_dist = int(getattr(model, "k_dist", 1) or 1)
    with collect_warnings() as caught:
        coefficients = []
        life_name = getattr(model, "life_parameter", None) or (names[0] if names else None)
        for i, name in enumerate(names):
            if i < k_dist and name == life_name:
                continue  # the substituted scale: the life-stress relation itself (the gamma's is beta)
            coefficients.append({
                "name": name,
                "value": float(np.asarray(model.params, dtype=float)[i]),
                "kind": "shape" if i < k_dist else "life_stress",
                "ci": param_interval(model, name, confidence, method, **boot),
            })
        life_ci, life_note = life_at_use_interval(model, Zuse, life_use, confidence, method, **boot)
    caught_all.extend(caught)

    warnings_out = []
    for w in caught_all:
        text = _plain_warning(str(w.message))
        if issubclass(w.category, (DeprecationWarning, FutureWarning)) or text in warnings_out:
            continue
        if issubclass(w.category, RuntimeWarning) and "invalid value" in text:
            continue
        warnings_out.append(text)
    fails = n_failures(model)
    if fails is not None and fails < FEW_FAILURES:
        warnings_out.insert(0, (
            f"Only {fails:g} failures. With this few, no bound method holds its stated confidence when "
            "extrapolating to the use stress: in SurPyval's study of an accelerated test extrapolated 40 °C "
            "below its coolest cell, 90% bounds covered 71-87% of the time with 11 failures, against "
            "88-90% with 46. Read these bounds as optimistic."))

    def _f(v):
        v = float(v)
        return v if np.isfinite(v) else None

    return _json_safe({
        "method": method,
        "method_name": METHOD_NAMES[method],
        "confidence": confidence,
        **({"n_boot": boot["n_boot"], "seed": boot["random_state"]} if boot else {}),
        "use_stress": [float(v) for v in Zuse.ravel()],
        "band": {"x": grid.tolist(), "lower": [_f(v) for v in band[:, 0]],
                 "upper": [_f(v) for v in band[:, 1]], "two_sided": True},
        "b_lives": {
            "b10": {"value": _f(q_hat[0]), "lower": _f(q_lo[0])},
            "b1": {"value": _f(q_hat[1]), "lower": _f(q_lo[1])},
        },
        "mission": mission,
        "coefficients": coefficients,
        "characteristic_life": {"value": _f(life_use), "ci": life_ci,
                                **({"note": life_note} if life_note else {})},
        "warnings": warnings_out,
        "note": (f"Two-sided {confidence * 100:g}% band on R(t); B-lives and the mission reliability "
                 f"carry one-sided {confidence * 100:g}% lower bounds; intervals on the parameters are "
                 f"two-sided {confidence * 100:g}%. Method: {METHOD_NAMES[method]}."),
    })


def _grid_extent(model, Z: np.ndarray, life: float, target: float) -> float:
    """A time span at stress ``Z`` that reaches ``ff = target`` — start from the
    characteristic life and double until the tail is covered (capped)."""
    hi = life * 4.0 if np.isfinite(life) and life > 0 else 1.0
    Z = np.atleast_2d(Z)
    for _ in range(8):
        grid = np.linspace(0.0, hi, 256)
        with np.errstate(all="ignore"):
            ff = np.asarray(model.ff(grid, np.repeat(Z, grid.size, axis=0)), dtype=float)
        if np.nanmax(ff) >= target:
            break
        hi *= 2.0
    return float(hi)


def _invert_ff(grid: np.ndarray, ff: np.ndarray, p: float):
    """The time at which ff first reaches ``p`` (a BX life), by grid inversion."""
    idx = int(np.searchsorted(ff, p))
    if idx <= 0 or idx >= grid.size:
        return None
    # Linear interpolation between the bracketing grid points.
    f0, f1 = ff[idx - 1], ff[idx]
    if f1 == f0:
        return float(grid[idx])
    frac = (p - f0) / (f1 - f0)
    return float(grid[idx - 1] + frac * (grid[idx] - grid[idx - 1]))


# ---------------------------------------------------------------------------
# Diagnostics: can the model be trusted? (SurPyval's diagnose())
# ---------------------------------------------------------------------------
#: SurPyval's life-model names as the app names them; ``id`` is the app's
#: life model (None: one the app doesn't offer).
_PLAIN_LIFE_MODELS = {
    "PowerExponential": ("Temperature–nonthermal", "power_exponential"),
    "DualExponential": ("Dual exponential (temp–humidity)", "dual_exponential"),
    "DualPower": ("Dual power", "dual_power"),
    "InverseExponential": ("Arrhenius", "arrhenius"),
    "Exponential": ("Arrhenius", "arrhenius"),
    "InversePower": ("Inverse power law", "inverse_power"),
    "Power": ("Inverse power law", "inverse_power"),
    "InverseEyring": ("Inverse Eyring", None),
    "Eyring": ("Eyring", "eyring"),
    "GeneralLogLinear": ("General log-linear", None),
    "Linear": ("Linear", "linear"),
}
#: Rows the checks take in one request: they refit the model several times.
MAX_ROWS_DIAGNOSE = 5_000


_LIFE_MODEL_WORD = re.compile(r"\b(" + "|".join(sorted(_PLAIN_LIFE_MODELS, key=len, reverse=True)) + r")\b")


def plain_life_model(name: str) -> str:
    return _PLAIN_LIFE_MODELS.get(str(name), (str(name), None))[0]


def _plain_text(text: str) -> str:
    """SurPyval's words with the app's names for the life models."""
    return _LIFE_MODEL_WORD.sub(lambda m: plain_life_model(m.group(1)), str(text or ""))


def _test_row(row: Optional[dict]) -> Optional[dict]:
    if row is None:
        return None
    detail = str(row.get("detail") or "")
    computed = _finite_or_none(row.get("p")) is not None
    return {
        "verdict": row.get("verdict"),
        "computed": computed,
        "p": _finite_or_none(row.get("p")),
        "statistic": _finite_or_none(row.get("statistic")),
        "df": _finite_or_none(row.get("df")),
        # "not computed: <why>" → the why.
        "detail": _plain_text(detail.split("not computed: ", 1)[1] if detail.startswith("not computed: ")
                              else detail),
    }


def diagnose(model, life_model_id: str, stresses: list, use_stress: Optional[list] = None) -> dict:
    """SurPyval's checks of an accelerated life model (``diagnose()``), as
    the Diagnostics tab reads them: whether the shape is the same at every
    tested level (a likelihood-ratio test), whether the levels follow the
    life model (its lack-of-fit test), every other life model for the same
    number of stresses refitted with its AIC (and its life at the use
    stress), and how many levels each stress was tested at and how far the
    use stress lies from them. Nothing resamples. ``model`` must carry its
    data (a fitted model, not one restored from a dict)."""
    if getattr(model, "data", None) is None:
        raise FitError("The checks need the data the model was fitted to.")
    n_rows = int(np.asarray(model.data.x).shape[0])
    if n_rows > MAX_ROWS_DIAGNOSE:
        raise FitError(f"The checks refit the model several times, so they take up to "
                       f"{MAX_ROWS_DIAGNOSE:,} rows; this model has {n_rows:,}.")
    use = None
    if use_stress is not None:
        use = _use_row(use_stress, life_model_id).ravel()
    try:
        with ignore_warnings(), np.errstate(all="ignore"):
            d = model.diagnose(**({"use_stress": use.tolist() if use.size > 1 else float(use[0])}
                                  if use is not None else {}))
    except ValueError as exc:
        raise FitError(_plain_text(str(exc))) from exc
    table = d.table
    rows = table.to_dict("records") if hasattr(table, "to_dict") else list(table)
    columns = list(getattr(d, "columns", []) or [])

    def of(check):
        return [r for r in rows if r.get("check") == check]

    def stress_index(row) -> Optional[int]:
        cov = tuple(row.get("covariates") or ())
        if cov and cov[0] in columns:
            return columns.index(cov[0])
        return None

    shape = of("common_shape")
    life = of("life_stress")
    # The comparison: the fitted model first, then the others by AIC.
    comparison = []
    own_aic = None
    own_name = None
    for r in of("life_model_comparison"):
        aic = _finite_or_none(r.get("statistic"))
        name = str(r.get("life_model") or "")
        if own_aic is None:
            own_aic, own_name = aic, name
        detail = str(r.get("detail") or "")
        at_use = None
        marker = "life at the use stress "
        if marker in detail:
            at_use = _finite_or_none(detail.split(marker, 1)[1].split(";")[0].strip())
        plain, app_id = _PLAIN_LIFE_MODELS.get(name, (name, None))
        comparison.append({
            "name": plain,
            "life_model_id": app_id,
            "current": name == own_name,
            "aic": aic,
            "delta": None if aic is None or own_aic is None else aic - own_aic,
            "verdict": r.get("verdict"),
            "life_at_use": at_use,
        })
    extrapolation = []
    for j, stress in enumerate(stresses):
        label = stress_display_label(stress.get("label") or stress.get("column") or f"Stress {j + 1}",
                                     stress.get("unit") or "")
        entry: dict = {"stress": j, "label": label}
        for r in of("extrapolation"):
            if stress_index(r) != j:
                continue
            if str(r.get("test") or "").startswith("stress levels"):
                entry["levels"] = int(_finite_or_none(r.get("statistic")) or 0)
                entry["levels_verdict"] = r.get("verdict")
            else:
                entry["distance"] = _finite_or_none(r.get("statistic"))
                entry["use_verdict"] = r.get("verdict")
                entry["use"] = float(use[j]) if use is not None else None
        Z = np.asarray(model.data.Z, dtype=float)[:, j]
        entry["low"], entry["high"] = float(np.nanmin(Z)), float(np.nanmax(Z))
        extrapolation.append(entry)
    generic = ("Common shape: the likelihood", "Life-model comparison:", "Extrapolation")
    notes = [_plain_text(n) for n in (d.notes or []) if not str(n).startswith(generic)]
    return _json_safe({
        "alpha": float(getattr(d, "alpha", 0.05)),
        "use_stress": None if use is None else [float(v) for v in use],
        "shape": _test_row(shape[0]) if shape else None,
        # The same test from SurPyval's own common_shape_test(), with each
        # level's shape and the levels left out (fewer than two failures).
        "common_shape": common_shape(model),
        "life_stress": _test_row(life[0]) if life else None,
        "comparison": comparison,
        "extrapolation": extrapolation,
        "notes": notes,
    })
