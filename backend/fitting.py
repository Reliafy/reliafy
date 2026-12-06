"""Parametric model fitting and probability-plot data preparation.

Wraps SurPyval's parametric distributions. SurPyval does the heavy lifting
(parameter estimation, plotting positions, confidence bounds); this module
turns a CSV upload plus a column mapping into the ``x/c/n/xl/xr/tl/tr`` inputs
SurPyval expects, and shapes the plot data for a Plotly frontend.

The probability-plot axes are linearised with each distribution's own
``mpp_x_transform`` / ``mpp_y_transform`` so that a good fit plots as a straight
line. Because the transforms are applied here, the frontend can draw every
distribution on plain linear axes.

SurPyval's input model (see ``surpyval.utils.xcnt_handler``):

* ``x``    – observed values (1-D). Used for exact / right / left censored data.
* ``xl`` + ``xr`` – left and right bounds of interval-censored data. Must be
  supplied together. A sheet may map ``x`` beside them: rows with ``x`` are
  exact, the rest ranges (:func:`combine_exact_and_ranges`).
* ``c``    – censoring flag per row: 0 observed, 1 right, -1 left, 2 interval.
* ``n``    – positive-integer count of observations per row.
* ``tl`` / ``tr`` – left / right truncation bounds per row (``-inf``/``inf``
  meaning untruncated on that side).
"""

from __future__ import annotations

import io
import json
import logging
import math
import re
import warnings
import uuid
from collections import OrderedDict
from typing import Optional

import numpy as np
import pandas as pd
from surpyval import (
    Exponential,
    ExponentialPH,
    Gamma,
    GammaPH,
    LogNormal,
    LogNormalPH,
    Normal,
    NormalPH,
    Weibull,
    WeibullPH,
)
from surpyval import ExpoWeibull, Gumbel, Logistic, LogLogistic
from surpyval import GumbelLEV, Rayleigh
from surpyval import MixtureModel
from surpyval.univariate.information_criteria import corrected_aic, ic_sample_size
from surpyval import Binomial, FlemingHarrington, KaplanMeier, NelsonAalen, Turnbull
from surpyval import success_run as _success_run
from surpyval import BetaGeometric, DiscreteWeibull, Geometric, NegativeBinomial, Poisson
from surpyval import (
    ExponentialAFT,
    GammaAFT,
    GumbelAFT,
    LogisticAFT,
    LogNormalAFT,
    NormalAFT,
    WeibullAFT,
)
from surpyval import (
    ExponentialPO,
    GammaPO,
    GumbelPO,
    LogisticPO,
    LogNormalPO,
    NormalPO,
    WeibullPO,
)
from surpyval import (
    ExponentialAH,
    GammaAH,
    GumbelAH,
    LogisticAH,
    LogNormalAH,
    NormalAH,
    WeibullAH,
)
from surpyval import GumbelPH, LogisticPH
from surpyval import AFT, AH, PH, PO
from surpyval.univariate.regression import CoxPH

from backend import correlated_lives, exact_exponential, gof_test, levels, life_bounds, np_life, param_intervals
from backend import two_clocks
from backend.units import canonical_unit, unit_in_text
from backend.formula_check import FormulaRejected, check_formula
from backend.model_validation import validate_regression
from backend import regression_bands, regression_diagnostics
from backend.services.method_labels import hides_solver_names, note_fit
from backend.errors import client_message
from backend.warn_capture import collect_warnings, ignore_warnings

# Plain distributions (no covariates), keyed by the id used in the API/URL.
# ``offsetable``: supports the 3-parameter offset (failure-free period) —
# only distributions on the half real line; a location shift is meaningless
# for full-real-line supports (Normal, Gumbel, Logistic).
DISTRIBUTIONS = {
    "weibull": {"name": "Weibull", "dist": Weibull, "offsetable": True},
    "exponential": {"name": "Exponential", "dist": Exponential, "offsetable": True},
    "normal": {"name": "Normal", "dist": Normal, "offsetable": False},
    "lognormal": {"name": "Lognormal", "dist": LogNormal, "offsetable": True},
    "gamma": {"name": "Gamma", "dist": Gamma, "offsetable": True},
    "loglogistic": {"name": "LogLogistic", "dist": LogLogistic, "offsetable": True},
    "expo_weibull": {"name": "Exponentiated Weibull", "dist": ExpoWeibull, "offsetable": True},
    "gumbel": {"name": "Gumbel (smallest EV)", "dist": Gumbel, "offsetable": False},
    "gumbel_lev": {"name": "Gumbel (largest EV)", "dist": GumbelLEV, "offsetable": False},
    "logistic": {"name": "Logistic", "dist": Logistic, "offsetable": False},
    "rayleigh": {"name": "Rayleigh", "dist": Rayleigh, "offsetable": True},
}

# Discrete lifetime distributions: for life measured in whole counts — cycles,
# shocks, or demands to failure — rather than continuous time. Same x/c/n
# mapping and standard ``.fit`` interface as the continuous distributions, but
# there's no probability paper (no ``mpp`` transforms), so they produce fitted
# parameters, reliability functions and goodness-of-fit without a probability
# plot. Kept separate from ``DISTRIBUTIONS`` so they don't enter the continuous
# "best fit" comparison, which mixes incompatible supports.
DISCRETE = {
    "discrete_weibull": {"name": "Discrete Weibull", "dist": DiscreteWeibull},
    "geometric": {"name": "Geometric", "dist": Geometric},
    "beta_geometric": {"name": "Beta-Geometric", "dist": BetaGeometric},
    "negative_binomial": {"name": "Negative Binomial", "dist": NegativeBinomial},
    "poisson": {"name": "Poisson", "dist": Poisson},
}

# Non-parametric estimators (no distribution assumed): the "estimation axis"
# of the same single-event life data. Same x/c/n/xl/xr/tl/tr mapping as the
# distributions; produce an empirical survival curve, not fitted parameters.
NONPARAMETRIC = {
    "kaplan_meier": {"name": "Kaplan-Meier", "est": KaplanMeier},
    "nelson_aalen": {"name": "Nelson-Aalen", "est": NelsonAalen},
    "fleming_harrington": {"name": "Fleming-Harrington", "est": FlemingHarrington},
    # The Turnbull NPMLE: SurPyval's default turnbull_estimator is Fleming-Harrington (R = exp(-H) over
    # Turnbull's risk sets), close to but not the self-consistent estimate an analyst expects by that name.
    # The product-limit over the same sets is the NPMLE itself (0.900, not 0.9012, on 9 of 10 surviving).
    "turnbull": {"name": "Turnbull", "est": Turnbull, "fit_kwargs": {"turnbull_estimator": "Kaplan-Meier"}},
}
#: The Turnbull estimate the app shows: the NPMLE (see NONPARAMETRIC).
TURNBULL_NPMLE = {"turnbull_estimator": "Kaplan-Meier"}

# Regression models (require covariates). Each is fit with ``fitter.fit_from_df``
# using covariate columns or a formula. ``effect`` is what exp(coefficient)
# means: "hazard" (hazard ratio, proportional-hazards) or "aft" (time ratio /
# acceleration factor, accelerated-failure-time).
REGRESSION_MODELS = {
    "weibull_ph": {"name": "Weibull PH", "fitter": WeibullPH, "effect": "hazard"},
    "exponential_ph": {"name": "Exponential PH", "fitter": ExponentialPH, "effect": "hazard"},
    "lognormal_ph": {"name": "Lognormal PH", "fitter": LogNormalPH, "effect": "hazard"},
    "normal_ph": {"name": "Normal PH", "fitter": NormalPH, "effect": "hazard"},
    "gamma_ph": {"name": "Gamma PH", "fitter": GammaPH, "effect": "hazard"},
    "logistic_ph": {"name": "Logistic PH", "fitter": LogisticPH, "effect": "hazard"},
    "gumbel_ph": {"name": "Gumbel PH", "fitter": GumbelPH, "effect": "hazard"},
    "cox_ph": {"name": "Cox PH (semi-parametric)", "fitter": CoxPH, "effect": "hazard"},
    "weibull_aft": {"name": "Weibull AFT", "fitter": WeibullAFT, "effect": "aft"},
    "exponential_aft": {"name": "Exponential AFT", "fitter": ExponentialAFT, "effect": "aft"},
    "lognormal_aft": {"name": "Lognormal AFT", "fitter": LogNormalAFT, "effect": "aft"},
    "normal_aft": {"name": "Normal AFT", "fitter": NormalAFT, "effect": "aft"},
    "gamma_aft": {"name": "Gamma AFT", "fitter": GammaAFT, "effect": "aft"},
    "logistic_aft": {"name": "Logistic AFT", "fitter": LogisticAFT, "effect": "aft"},
    "gumbel_aft": {"name": "Gumbel AFT", "fitter": GumbelAFT, "effect": "aft"},
    "weibull_po": {"name": "Weibull PO", "fitter": WeibullPO, "effect": "odds"},
    "exponential_po": {"name": "Exponential PO", "fitter": ExponentialPO, "effect": "odds"},
    "lognormal_po": {"name": "Lognormal PO", "fitter": LogNormalPO, "effect": "odds"},
    "normal_po": {"name": "Normal PO", "fitter": NormalPO, "effect": "odds"},
    "gamma_po": {"name": "Gamma PO", "fitter": GammaPO, "effect": "odds"},
    "logistic_po": {"name": "Logistic PO", "fitter": LogisticPO, "effect": "odds"},
    "gumbel_po": {"name": "Gumbel PO", "fitter": GumbelPO, "effect": "odds"},
    "weibull_ah": {"name": "Weibull AH", "fitter": WeibullAH, "effect": "additive"},
    "exponential_ah": {"name": "Exponential AH", "fitter": ExponentialAH, "effect": "additive"},
    "lognormal_ah": {"name": "Lognormal AH", "fitter": LogNormalAH, "effect": "additive"},
    "normal_ah": {"name": "Normal AH", "fitter": NormalAH, "effect": "additive"},
    "gamma_ah": {"name": "Gamma AH", "fitter": GammaAH, "effect": "additive"},
    "logistic_ah": {"name": "Logistic AH", "fitter": LogisticAH, "effect": "additive"},
    "gumbel_ah": {"name": "Gumbel AH", "fitter": GumbelAH, "effect": "additive"},
    # Log-logistic baselines (SurPyval's generic PH/AFT/PO/AH on LogLogistic): the
    # usual alternative to Weibull and lognormal when the hazard rises then falls.
    # For the log-logistic, proportional odds and AFT are the same model.
    "loglogistic_ph": {"name": "LogLogistic PH", "fitter": PH(LogLogistic), "effect": "hazard"},
    "loglogistic_aft": {"name": "LogLogistic AFT", "fitter": AFT(LogLogistic), "effect": "aft"},
    "loglogistic_po": {"name": "LogLogistic PO", "fitter": PO(LogLogistic), "effect": "odds"},
    "loglogistic_ah": {"name": "LogLogistic AH", "fitter": AH(LogLogistic), "effect": "additive"},
}

# More models (#179, #72, #63) — bounded and discretized distributions, the
# semi-parametric and shared-frailty regressions, Royston-Parmar — are
# registered from their own module, into the same registries.
from backend import more_models  # noqa: E402

DISTRIBUTIONS.update(more_models.BOUNDED)
DISCRETE.update(more_models.DISCRETIZED)
REGRESSION_MODELS.update(more_models.REGRESSION)
FLEXIBLE = more_models.FLEXIBLE


def best_candidates() -> dict:
    """The plain distributions Best fit (and a mixture) can use: every one
    but the bounded ones, whose finite support can't fit most life data.
    Best fit adds those back when the data allow (:func:`bounded_candidates`)."""
    return {k: v for k, v in DISTRIBUTIONS.items() if not v.get("bounded")}


def bounded_candidates(kwargs: dict, options: Optional[dict] = None) -> tuple[dict, list]:
    """The bounded distributions Best fit can also rank on these data, and the ones left out with why:
    ``({id: entry}, [{"id", "name", "reason"}])``.

    - Beta (0 to 1) competes when every time (and every censoring or inspection time) lies in [0, 1]:
      shares, fractions, proportions.
    - Beta (four-parameter) and Uniform never compete, and say why: their ends are fitted to the data's
      own extremes, a likelihood that isn't regular, so their AIC is overstated. Ranked, the Uniform won
      9 of 20 samples of 30 Weibull lives (shape 2) it doesn't describe. Each can still be fitted on
      purpose.
    Beta (0 to 1) takes no offset, cure fraction or zero-inflation, so with any of those it sits out."""
    bounded = {k: v for k, v in DISTRIBUTIONS.items() if v.get("bounded")}
    options = options or {}
    keep, left = {}, []
    adjusted = [label for key, label in (("offset", "an offset"), ("lfp", "a limited failure population"),
                                         ("zi", "zero-inflation")) if options.get(key)]
    values = [np.asarray(kwargs[k], dtype=float).ravel() for k in ("x", "xl", "xr") if kwargs.get(k) is not None]
    allv = np.concatenate(values) if values else np.array([])
    allv = allv[np.isfinite(allv)]
    for k, entry in bounded.items():
        if k != "beta":
            reason = ("its ends are fitted to the data's extremes, which overstates its AIC, so it isn't ranked "
                      "(fit it on purpose to see it)")
        elif adjusted:
            reason = f"it can't take {' or '.join(adjusted)}"
        elif not (allv.size and allv.min() >= 0 and allv.max() <= 1):
            reason = (f"the data run outside 0 to 1 (from {allv.min():,.4g} to {allv.max():,.4g})" if allv.size
                      else "no data")
        else:
            reason = None
        if reason:
            left.append({"id": k, "name": entry["name"], "reason": reason})
        else:
            keep[k] = entry
    return keep, left


# What a coefficient's ratio means per regression effect (None = no natural
# ratio; additive-hazards coefficients are additive, shown as the coefficient
# only).
_RATIO_LABELS = {"hazard": "hazard ratio", "aft": "time ratio", "odds": "odds ratio"}
# SurPyval's sign: an AFT coefficient β accelerates the clock (the item ages
# exp(β) times as fast, so its life is multiplied by exp(-β)), and a PO
# coefficient multiplies the odds of *surviving* by exp(β). The ratio we show
# reads the same way as a hazard ratio's words: the time ratio is what the life
# is multiplied by, the odds ratio what the odds of having failed are
# multiplied by. Both are exp(-β); a hazard ratio is exp(β).
_RATIO_SIGN = {"hazard": 1.0, "aft": -1.0, "odds": -1.0}


def coefficient_ratio(effect: str, value: float, ci=None) -> tuple[float, Optional[list]]:
    """The ratio a coefficient shows and its interval, in the direction the
    words read (see ``_RATIO_SIGN``): ``(ratio, [lo, hi] or None)``."""
    sign = _RATIO_SIGN.get(effect, 1.0)
    ratio = float(np.exp(sign * float(value)))
    if not ci or ci[0] is None or ci[1] is None:
        return ratio, None
    ends = sorted(float(np.exp(sign * float(v))) for v in ci)
    return ratio, ends


# A text column with more levels than this isn't a category (an id, a note).
MAX_CATEGORY_LEVELS = 30


def covariates_as_formula(df: pd.DataFrame, covariates) -> tuple[pd.DataFrame, Optional[str]]:
    """Ticked covariate columns, ready to fit: a text column of numbers is
    read as numbers, and a text column of labels (a site, a supplier) as a
    category, each level against a base level (the first in A–Z order, named
    on the Effects tab). Returns ``(df, formula)``: ``formula`` is None when
    every column is numeric (fit with ``Z_cols``), else the columns joined
    with ``+``, which SurPyval expands into one term per level. Raises
    :class:`FitError` for a column that can't be a covariate."""
    cols = [str(c) for c in covariates or []]
    if not cols:
        return df, None
    df = df.copy()
    categorical = []
    for col in cols:
        if col not in df.columns:
            raise FitError(f"The data has no column named '{col}'.")
        series = df[col]
        if pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
            continue
        text = series.dropna().astype(str).str.strip()
        text = text[text != ""]
        numbers = pd.to_numeric(text, errors="coerce")
        if len(text) and numbers.notna().all():
            df[col] = pd.to_numeric(series.astype(str).str.strip().replace("", np.nan), errors="coerce")
            continue
        levels = text.unique()
        if len(levels) < 2:
            raise FitError(f"“{col}” has the same value in every row, so it can't explain any difference "
                           "in life: untick it.")
        if len(levels) > MAX_CATEGORY_LEVELS:
            raise FitError(f"“{col}” holds text with {len(levels):,} different values, too many to compare "
                           f"as groups (up to {MAX_CATEGORY_LEVELS}). If it names each item, untick it; if "
                           "it holds numbers, fix the rows that aren't.")
        if series.isna().any() or (series.astype(str).str.strip() == "").any():
            raise FitError(f"Some rows have no “{col}”. Fill them in, or untick it.")
        df[col] = series.astype(str).str.strip()
        categorical.append(col)
    if not categorical:
        return df, None

    def term(c: str) -> str:
        return c if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", c) else f"`{c}`"

    return df, " + ".join(term(c) for c in cols)


_LEVEL_TERM = re.compile(r"^(?P<var>.+)\[T\.(?P<level>.+)\]$")


def base_levels(names, fields) -> dict:
    """The base level each categorical covariate's effects are against: the
    one of its levels (from the calculator ``fields``) with no coefficient of
    its own. ``{"site": "East"}``; a variable whose base can't be told
    (several levels without a term, or none) is left out."""
    from backend.tvc import level_variable

    seen: dict = {}
    for n in names or []:
        m = _LEVEL_TERM.match(str(n))
        if m:
            seen.setdefault(level_variable(m["var"]), set()).add(m["level"])
    out = {}
    for f in fields or []:
        if f.get("type") != "category" or f["name"] not in seen:
            continue
        rest = [str(o) for o in f.get("options") or [] if str(o) not in seen[f["name"]]]
        if len(rest) == 1:
            out[f["name"]] = rest[0]
    return out

# Probabilities are clipped away from 0/1 before the y-transform, which would
# otherwise map them to +/- infinity.
_EPS = 1e-12

# In-memory store of fitted models so the calculator can re-evaluate the
# reliability functions at user-entered covariate values without re-fitting
# (the model handles its own encoding, including categoricals). Bounded so it
# can't grow without limit.
#
# An unsaved fit is also shared through MongoDB (``live_fits``) once it is
# bound to the account that fitted it (:func:`bind_owner`): with several
# worker processes the calculator's next request may reach another one, which
# rebuilds the fit from there (:func:`_shared_entry`), the same way a saved
# model is rebuilt from its ``serialized`` field. The shared copy expires after
# LIVE_FIT_HOURS; this store stays the cache in front of it.
_MODEL_STORE: "OrderedDict[str, dict]" = OrderedDict()
_MODEL_STORE_MAX = 64
LIVE_FIT_HOURS = 6
_LIVE_FITS = "live_fits"
# A shared copy over this is skipped (the fit stays in this process only):
# well inside MongoDB's 16 MB document limit.
_LIVE_FIT_MAX_BYTES = 8 * 1024 * 1024


class ModelNotFound(KeyError):
    """Raised when an evaluate request references an unknown/expired model."""


def _store_model(model, grid: np.ndarray, fields: list, model_id: str | None = None) -> str:
    model_id = model_id or uuid.uuid4().hex
    _MODEL_STORE[model_id] = {"model": model, "grid": grid, "fields": fields}
    while len(_MODEL_STORE) > _MODEL_STORE_MAX:
        _MODEL_STORE.popitem(last=False)
    return model_id


def store_live(model, grid) -> str:
    """Keep a model built elsewhere (from parameters, say) live for the calculator; returns its cache id."""
    return _store_model(model, np.asarray(grid, dtype=float), [])


def bind_owner(model_id: str | None, owner: str) -> None:
    """Tie a stored model to the account that fitted it, so the calculator
    endpoints only serve it back to that account, and share it with the other
    worker processes (bound to the same account)."""
    entry = _MODEL_STORE.get(model_id) if model_id else None
    if entry is not None:
        entry["owner"] = owner
        _share(model_id, entry, owner)


def _share(model_id: str, entry: dict, owner: str) -> None:
    """Write an unsaved fit to ``live_fits`` so another worker can rebuild it.
    Best effort: a fit that can't be serialised (or a database that's down)
    stays in this process only, as before."""
    serialized = _serialize_entry(entry)
    if serialized is None:
        return
    doc = {"_id": model_id, "owner": owner, "serialized": serialized}
    residuals = _residuals_payload(entry)
    if residuals is not None:
        doc["residuals"] = residuals
    try:
        if len(json.dumps(doc, default=str)) > _LIVE_FIT_MAX_BYTES:
            return
        from datetime import datetime, timedelta, timezone

        from backend.db import get_db

        now = datetime.now(timezone.utc)
        doc.update(created_at=now, expires_at=now + timedelta(hours=LIVE_FIT_HOURS))
        get_db()[_LIVE_FITS].replace_one({"_id": model_id}, doc, upsert=True)
    except Exception:  # noqa: BLE001 - sharing is an optimisation; never fail a fit on it
        logger.warning("Couldn't share an unsaved fit with the other workers", exc_info=True)


def _residuals_payload(entry: dict) -> dict | None:
    """A regression fit's residual plots, worked out now: the model they come
    from (``diag``) keeps its data, which a serialised model doesn't."""
    diag = entry.get("diag")
    if diag is None:
        return None
    try:
        from backend import regression_diagnostics

        source = "model" if diag is getattr(entry.get("model"), "inner", entry.get("model")) else "cox"
        return json.loads(json.dumps(regression_diagnostics.residuals(diag, source), default=_json_default))
    except Exception:  # noqa: BLE001 - the plots are optional
        return None


def _json_default(o):
    if isinstance(o, np.generic):
        return o.item()
    if isinstance(o, np.ndarray):
        return o.tolist()
    return str(o)


def _shared_entry(model_id: str, owner: str) -> dict | None:
    """An unsaved fit another worker shared (:func:`_share`), rebuilt into this
    process's store under the same id; ``None`` if there's none for ``owner``."""
    try:
        from datetime import datetime, timezone

        from backend.db import get_db

        doc = get_db()[_LIVE_FITS].find_one({"_id": str(model_id), "owner": owner,
                                              "expires_at": {"$gt": datetime.now(timezone.utc)}})
    except Exception:  # noqa: BLE001 - no database: not found, as before
        logger.warning("Couldn't read the shared unsaved fits", exc_info=True)
        return None
    if not doc:
        return None
    try:
        restore_live(doc["serialized"], model_id=model_id)
    except Exception:  # noqa: BLE001 - a payload this SurPyval can't read: re-fit
        logger.warning("Couldn't rebuild a shared unsaved fit", exc_info=True)
        return None
    entry = _MODEL_STORE[model_id]
    entry["owner"] = owner
    if doc.get("residuals") is not None:
        entry["residuals"] = doc["residuals"]
    return entry


def _entry_for(model_id: str, owner: str | None) -> dict:
    """The stored model, or ModelNotFound. With ``owner`` given, an entry
    bound to someone else (or to no one) is treated as not found, and one
    missing here is looked for among the fits other workers shared."""
    entry = _MODEL_STORE.get(model_id)
    if entry is None and owner is not None and model_id:
        entry = _shared_entry(model_id, owner)
    if entry is None or (owner is not None and entry.get("owner") != owner):
        raise ModelNotFound(model_id)
    return entry


def _serialize_entry(entry: dict | None) -> dict | None:
    if not entry:
        return None
    model = entry.get("model")
    if model is None or not hasattr(model, "to_dict"):
        return None
    try:
        return {
            # BSON-safe per surpyval 0.15+; a two-clock model keeps its second clock's unit too.
            "model": two_clocks.to_dict(model) if two_clocks.is_model(model) else model.to_dict(),
            "grid": np.asarray(entry.get("grid"), dtype=float).tolist(),
            "fields": entry.get("fields") or [],
        }
    except Exception:  # noqa: BLE001 - never block a save on serialisation
        return None


def serialize_live(cache_id: str) -> dict | None:
    """Serialise a stored live model (surpyval ``to_dict``) plus its evaluation
    grid and covariate fields, so it can be persisted in Mongo and rehydrated
    without re-fitting from the dataset. Returns ``None`` when there's nothing
    serialisable (e.g. a per-demand result has no surpyval model). Never raises —
    a failed serialisation just falls back to refit-on-demand."""
    return _serialize_entry(_MODEL_STORE.get(cache_id))


def restore_live(serialized: dict, model_id: str | None = None) -> str:
    """Rehydrate a serialised model (from :func:`serialize_live`) into the live
    store; returns its cache id (a fresh one unless ``model_id`` is given).
    Raises on a bad payload — callers fall back to refit-on-demand."""
    import surpyval

    model = two_clocks.from_dict(serialized["model"]) if serialized["model"].get("second_unit") \
        else surpyval.from_dict(serialized["model"])
    grid = np.asarray(serialized.get("grid") or [], dtype=float)
    return _store_model(model, grid, serialized.get("fields") or [], model_id=model_id)


def surpyval_unit(unit) -> Optional[str]:
    """The time unit as it goes into SurPyval (``unit=`` on ``fit``,
    ``fit_from_df`` and ``from_params``) and is kept as ``model.unit``: the
    app's one spelling ("hours", "hrs" -> "Hours"), free text ("operating
    hours", "landings") as typed, and None when blank (SurPyval's "unknown";
    it refuses an empty label)."""
    return canonical_unit(unit) or None


def stamp_unit(model, unit) -> None:
    """Give a live model the app's unit where it has none: a model saved
    before the unit went into SurPyval (its ``to_dict`` has no ``unit``), or
    one built by a path that doesn't pass ``unit=``. Never overwrites a unit
    the model has, and never fails (the unit is a label)."""
    label = surpyval_unit(unit)
    if model is None or label is None:
        return
    target = vars(model).get("_model", model) if hasattr(model, "__dict__") else model  # a mixture's wrapper
    try:
        if getattr(target, "unit", None) is None:
            target.unit = label
    except Exception:  # noqa: BLE001 - a model that can't hold a unit keeps the app's
        pass


def model_unit(model, fallback=None) -> str:
    """A live model's unit in the app's spelling ("Hours"): SurPyval's
    ``model.unit``, else ``fallback`` (the unit the app was given), blank
    when neither has one."""
    held = getattr(model, "unit", None) if model is not None else None
    return canonical_unit(held if isinstance(held, str) and held.strip() else fallback)


class FitError(ValueError):
    """Raised when the uploaded data cannot be turned into a fitted model."""


def csv_width(text: str, sep: str = ",") -> int:
    """Number of fields in the first record of CSV ``text`` (0 if empty).
    Counted with the stdlib reader, before pandas builds any columns."""
    import csv

    try:
        return len(next(csv.reader(io.StringIO(text), delimiter=sep), []))
    except csv.Error:
        return 0


def check_csv_shape(width: int, n_rows: int | None = None) -> None:
    """Refuse a table wider than ``MAX_CSV_COLS`` or longer than
    ``MAX_CSV_ROWS`` with a FitError the user can act on."""
    from backend import config

    if width > config.MAX_CSV_COLS:
        raise FitError(
            f"The file has {width:,} columns; the limit is {config.MAX_CSV_COLS:,}. "
            "Remove the columns you don't need and upload it again."
        )
    if n_rows is not None and n_rows > config.MAX_CSV_ROWS:
        raise FitError(
            f"The file has more than {config.MAX_CSV_ROWS:,} rows, the limit. "
            "Split it, or summarise repeated values with a count column."
        )


def read_csv_capped(buf, *, sep: str = ",", width_text: str | None = None, **kwargs) -> pd.DataFrame:
    """``pd.read_csv`` within the shape limits: the header's width is checked
    before parsing, and at most ``MAX_CSV_ROWS`` + 1 rows are read (one more
    than allowed, to tell "at the limit" from "over it"). Raises FitError."""
    from backend import config

    if width_text is not None:
        check_csv_shape(csv_width(width_text, sep if len(sep) == 1 else ","))
    df = pd.read_csv(buf, sep=sep, nrows=config.MAX_CSV_ROWS + 1, **kwargs)
    check_csv_shape(df.shape[1], len(df))
    return df


def _head_text(file_bytes: bytes, limit: int = 1024 * 1024) -> str:
    """The start of the file as text, enough to hold its header row."""
    return bytes(file_bytes[:limit]).decode("utf-8", errors="replace")


logger = logging.getLogger(__name__)

# The start of files people upload by mistake, and what to call them.
_NOT_CSV_MAGIC = (
    (b"\x89PNG", "a PNG image"),
    (b"\xff\xd8\xff", "a JPEG image"),
    (b"GIF8", "a GIF image"),
    (b"%PDF", "a PDF"),
    (b"PK\x03\x04", "an Excel workbook or a zip file"),
    (b"\xd0\xcf\x11\xe0", "a legacy Office file (.xls or .doc)"),
)
_SAVE_AS_CSV = "Save it as CSV UTF-8 (comma delimited) and upload it again."


def not_csv_text(data: bytes) -> Optional[str]:
    """Plain words for bytes that can't be CSV text (an image, a PDF, a
    workbook, UTF-16 text), or None when they could be."""
    head = bytes(data[:8])
    if head.startswith((b"\xff\xfe", b"\xfe\xff")):
        return f"This file is saved as UTF-16 (\"Unicode text\"). {_SAVE_AS_CSV}"
    for magic, what in _NOT_CSV_MAGIC:
        if head.startswith(magic):
            if magic == b"PK\x03\x04":
                return ("This looks like an Excel workbook (or a zip file), not a CSV file. Upload it as an "
                        "Excel workbook (.xlsx), or save the sheet as CSV UTF-8 and upload that.")
            return f"This looks like {what}, not a CSV file. {_SAVE_AS_CSV}"
    if b"\x00" in bytes(data[:4096]):
        return f"This file isn't text, so it can't be read as a CSV. {_SAVE_AS_CSV}"
    return None


def _unclosed_quote_line(text: str) -> Optional[int]:
    """The 1-based line where a quote mark opens and never closes, or None."""
    in_quote, opened, line = False, 0, 1
    for ch in text:
        if ch == "\n":
            line += 1
        elif ch == '"':
            in_quote = not in_quote
            if in_quote:
                opened = line
    return opened if in_quote else None


def csv_error_message(exc: BaseException, data: bytes | str | None = None, *, what: str = "the file") -> str:
    """A parser error in plain words that say what to do; the raw error is
    logged, never shown. ``what`` names the thing read ("the file", "the
    pasted data")."""
    logger.warning("CSV parse failed (%s): %r", what, exc)
    raw = data.encode("utf-8", "replace") if isinstance(data, str) else (bytes(data) if data else b"")
    if raw:
        sniffed = not_csv_text(raw)
        if sniffed:
            return sniffed
    msg = str(exc)
    if isinstance(exc, UnicodeDecodeError):
        return f"Reliafy couldn't read the text in {what}: it isn't saved as UTF-8. {_SAVE_AS_CSV}"
    if isinstance(exc, pd.errors.EmptyDataError) or "No columns to parse" in msg or not raw.strip():
        return (f"{what[0].upper()}{what[1:]} is empty. Add a header row (the column names) "
                "and at least one row of data.")
    text = raw.decode("utf-8", "replace") if raw else ""
    quote_line = _unclosed_quote_line(text) if text else None
    if quote_line is not None and ("EOF inside string" in msg or "unexpected end of data" in msg
                                   or "expected after" in msg or not msg):
        return (f"Line {quote_line} has a quote mark (\") that is never closed. Close it, or remove it, "
                "and upload it again.")
    m = re.search(r"Expected (\d+) fields in line (\d+), saw (\d+)", msg)
    if m:
        want, line, saw = m.groups()
        return (f"Line {line} has {saw} values but the header has {want} columns. Check that line for an "
                "extra comma, or put quote marks around a value that contains a comma.")
    if quote_line is not None:
        return (f"Line {quote_line} has a quote mark (\") that is never closed. Close it, or remove it, "
                "and upload it again.")
    return (f"Reliafy couldn't read {what} as a table. Check it is comma- or tab-separated text with a "
            f"header row. {_SAVE_AS_CSV}")


def read_csv_bytes(file_bytes: bytes, *, what: str = "the file", **kwargs) -> pd.DataFrame:
    """``read_csv_capped`` on uploaded bytes: refuses what can't be CSV text,
    reads UTF-8 and falls back to Latin-1 (Excel's "CSV" on Windows), and turns
    parser errors into FitErrors in plain words."""
    sniffed = not_csv_text(file_bytes)
    if sniffed:
        logger.warning("Upload refused as not CSV text (%s)", what)
        raise FitError(sniffed)
    width_text = _head_text(file_bytes)
    try:
        try:
            return read_csv_capped(io.BytesIO(file_bytes), width_text=width_text, **kwargs)
        except UnicodeDecodeError:
            return read_csv_capped(io.BytesIO(file_bytes), width_text=width_text,
                                   encoding="latin-1", **kwargs)
    except FitError:
        raise
    except Exception as exc:  # pandas raises many types
        raise FitError(csv_error_message(exc, file_bytes, what=what)) from exc


def read_dataframe(file_bytes: bytes) -> pd.DataFrame:
    """Parse uploaded bytes as a CSV into a DataFrame, within the
    ``MAX_CSV_COLS`` / ``MAX_CSV_ROWS`` limits."""
    df = read_csv_bytes(file_bytes)

    if df.empty or df.shape[1] == 0:
        raise FitError("The uploaded CSV is empty.")
    # A row with every cell blank (a gap left in a sheet) is no unit: it's
    # skipped, and ``attrs["blank_rows"]`` says how many, for the Data step.
    blank = df.isna().all(axis=1)
    if blank.any():
        df = df.loc[~blank].reset_index(drop=True)
        if df.empty:
            raise FitError("The uploaded CSV is empty.")
    df.attrs["blank_rows"] = int(blank.sum())
    df.attrs["na_text"] = _na_text(file_bytes, df, blank)
    df.attrs["number_notes"] = read_formatted_numbers(df)
    return df


# The cells read as no number that held text ("n/a", "NA", "-"), kept to name them (DSC-J06).
_NA_TEXT_KEPT = 200


def _na_text(file_bytes: bytes, df: pd.DataFrame, blank: pd.Series) -> dict:
    """``{column: {row position: text}}`` for cells pandas read as missing that weren't blank in the
    file ("n/a", "NA", "null"), so a refusal can name what each holds; rows are positions in ``df``
    (wholly blank rows already dropped). Empty when there's none, or the file can't be re-read."""
    if not df.isna().to_numpy().any():
        return {}
    try:
        try:
            raw = read_csv_capped(io.BytesIO(file_bytes), dtype=str, keep_default_na=False)
        except UnicodeDecodeError:
            raw = read_csv_capped(io.BytesIO(file_bytes), dtype=str, keep_default_na=False, encoding="latin-1")
    except Exception:  # noqa: BLE001 - only the words of a refusal depend on it
        return {}
    if len(raw) != len(blank) or list(raw.columns) != list(df.columns):
        return {}
    raw = raw.loc[~blank.to_numpy()].reset_index(drop=True)
    out: dict = {}
    kept = 0
    for col in df.columns:
        missing = np.flatnonzero(df[col].isna().to_numpy())
        for pos in missing:
            text = str(raw[col].iat[pos]).strip()
            if text:
                out.setdefault(str(col), {})[int(pos)] = text
                kept += 1
                if kept >= _NA_TEXT_KEPT:
                    return out
    return out


# The bad rows a refusal or an upload names, at most.
_PROBLEM_ROWS_NAMED = 50


def time_row_problems(df: pd.DataFrame, column: str, na_text: Optional[dict] = None) -> list[dict]:
    """Every row of a time column that a fit can't take as it is (DSC-J06): ``[{"row", "column",
    "value", "problem"}]``, rows counted from 1 under the header as the Data step names them, in row
    order, at most :data:`_PROBLEM_ROWS_NAMED`. ``problem`` is ``"blank"``, ``"not a number"`` (with
    the cell's text) or ``"below 0"`` (a life distribution can't take it; Normal, Logistic and
    Gumbel can). Wholly blank rows were dropped on reading and aren't counted."""
    if column not in df.columns:
        return []
    na_text = (na_text if na_text is not None else df.attrs.get("na_text") or {}).get(str(column)) or {}
    raw = df[column]
    values = pd.to_numeric(raw, errors="coerce").to_numpy(dtype=float)
    out = []
    for pos, v in enumerate(values):
        if np.isnan(v):
            cell = raw.iat[pos]
            text = na_text.get(pos)
            if text is None and not (cell is None or (isinstance(cell, float) and math.isnan(cell))):
                text = str(cell).strip() or None
            out.append({"row": pos + 1, "column": str(column), "value": text,
                        "problem": "not a number" if text else "blank"})
        elif np.isfinite(v) and v < 0:
            out.append({"row": pos + 1, "column": str(column), "value": f"{v:g}", "problem": "below 0"})
        if len(out) >= _PROBLEM_ROWS_NAMED:
            break
    return out


def _problem_cell(p: dict) -> str:
    if p["problem"] == "blank":
        return f"row {p['row']:,} (blank)"
    return f"row {p['row']:,} (“{p['value']}”)"


def missing_times_message(problems: list[dict]) -> Optional[str]:
    """A fit's refusal naming every row with no number in its time column (blank or text), and the
    rows below 0 beside them, or None when every row has a number."""
    missing = [p for p in problems if p["problem"] != "below 0"]
    if not missing:
        return None
    col = missing[0]["column"]
    one = len(missing) == 1
    named = _join_names([_problem_cell(p) for p in missing])
    text = (f"{'One row has' if one else f'{len(missing):,} rows have'} no number in “{col}”: {named}. "
            f"Fill {'it' if one else 'them'} in, give {'that row' if one else 'those rows'} a range (xl to xr), "
            f"or leave {'it' if one else 'them'} out.")
    below = [p for p in problems if p["problem"] == "below 0"]
    if below:
        text += (f" Also below 0: {_join_names([_problem_cell(p) for p in below])}, which a life distribution "
                 "(Weibull, Lognormal, Gamma) can't take.")
    return text


# Thousands separators read in a number column: a comma, a space (thin, narrow no-break, no-break
# or plain) or an apostrophe (Swiss). Each column takes one, used the same way in every cell.
_THOUSANDS = {",": "commas", "\u2009": "thin spaces", "\u202f": "narrow spaces", "\u00a0": "spaces",
              " ": "spaces", "'": "apostrophes", "\u2019": "apostrophes"}
_PLAIN = re.compile(r"^[+-]?\d+(?:\.\d+)?$")
_DECIMAL_COMMA = re.compile(r"^[+-]?(?:\d{1,3}(?:[.\u2009\u202f\u00a0 ']\d{3})+|\d+)(?:,\d+)?$")


def _grouped(sep: str) -> re.Pattern:
    return re.compile(r"^[+-]?\d{1,3}(?:" + re.escape(sep) + r"\d{3})+(?:\.\d+)?$")


def _number_reading(values: list[str]) -> Optional[tuple[str, str]]:
    """How a text column's cells read as numbers, if every one does in one consistent way:
    ``(separator removed, decimal point)`` or None. A comma is a thousands separator when each
    comma is followed by three digits (14,010); a decimal point only when the whole column says so
    (some cell with other than three digits after its one comma, 12,5, and no cell with a point
    as its decimal)."""
    for sep in _THOUSANDS:
        grouped = _grouped(sep)
        if all(grouped.match(v) or _PLAIN.match(v) for v in values) and any(sep in v for v in values):
            return sep, "."
    if all(_DECIMAL_COMMA.match(v) for v in values) and any("," in v for v in values):
        if any(re.search(r",(?:\d{1,2}|\d{4,})$", v) for v in values):
            sep = next((c for c in ".\u2009\u202f\u00a0 '" if any(c in v.split(",")[0] for v in values)), "")
            return sep, ","
    return None


# A column is called a number column with a few bad cells when no more than this share of its cells
# (or three, in a short column) don't read as a number and most do.
_BAD_CELLS_SHARE = 0.1
# The bad cells named (row and value), and the distinct bad values kept (for leaving those rows out).
_BAD_CELLS_NAMED = 6
_BAD_VALUES_KEPT = 100


def _reads_as_number(cell: str) -> bool:
    """Whether one cell reads as a number on its own (plain, with a thousands separator, or with a
    decimal comma)."""
    if _PLAIN.match(cell) or _DECIMAL_COMMA.match(cell):
        return True
    if any(_grouped(sep).match(cell) for sep in _THOUSANDS):
        return True
    try:
        return math.isfinite(float(cell))
    except ValueError:
        return False


def _bad_number_cells(values: list[str]) -> list[int]:
    """The positions of the cells that keep a column of numbers from reading as one: a typo
    (``l0,740``), a note in a number cell. Empty when the column isn't mostly numbers (a text
    column: names, statuses), or when every cell reads as a number."""
    bad = [i for i, v in enumerate(values) if not _reads_as_number(v)]
    if not bad or len(bad) >= len(values) - len(bad):
        return []
    if len(bad) > max(3, int(len(values) * _BAD_CELLS_SHARE)):
        return []
    return bad


def bad_number_message(col: str, bad: dict) -> str:
    """What to do about a number column a few cells keep from reading (read_formatted_numbers):
    those cells named by row and value. Rows count from 1 under the header."""
    n = int(bad["n"])
    cells = bad.get("cells") or []
    named = ", ".join(f"row {c['row']:,} “{c['value']}”" for c in cells)
    more = n - len(cells)
    if more > 0:
        named += f" and {more:,} more"
    if n == 1:
        return f"One cell in “{col}” isn't a number: {named}. Correct it in the file, or leave that row out."
    return f"{n:,} cells in “{col}” aren't numbers: {named}. Correct them in the file, or leave those rows out."


def read_formatted_numbers(df: pd.DataFrame) -> list[str]:
    """Read number columns written with thousands separators (14,010; 14 010; 14'010), or with
    decimal commas when the whole column uses them (12,5), as numbers, in place. The file is never
    changed: each column read this way gets a note saying how (one example), for the Data step.

    A column of numbers with a few cells that aren't numbers (a typo, ``l0,740``) stays as it is,
    and ``df.attrs["bad_numbers"]`` names them per column: ``{column: {"n", "cells": [{"row",
    "value"}], "values"}}``, rows numbered from 1 under the header as the Data step names them, so
    the user can correct those cells or leave those rows out."""
    notes = []
    bad_numbers: dict = {}
    df.attrs["bad_numbers"] = bad_numbers
    for col in df.columns:
        series = df[col]
        if pd.api.types.is_numeric_dtype(series) or not (
                series.dtype == object or pd.api.types.is_string_dtype(series)):
            continue
        cells = series.dropna().astype(str).str.strip()
        cells = cells[cells != ""]
        values = cells.tolist()
        if not values:
            continue
        how = _number_reading(values)
        if how is None:
            bad = _bad_number_cells(values)
            if bad:
                positions = [series.index.get_loc(cells.index[i]) for i in bad]
                bad_numbers[str(col)] = {
                    "n": len(bad),
                    "cells": [{"row": int(p) + 1, "value": values[i]}
                              for p, i in zip(positions[:_BAD_CELLS_NAMED], bad[:_BAD_CELLS_NAMED])],
                    "values": list(dict.fromkeys(values[i] for i in bad))[:_BAD_VALUES_KEPT],
                }
            continue
        sep, point = how

        def as_number(cell, sep=sep, point=point):
            if cell is None or (isinstance(cell, float) and math.isnan(cell)):
                return cell
            text = str(cell).strip()
            if not text:
                return float("nan")
            if sep:
                text = text.replace(sep, "")
            return float(text.replace(",", ".") if point == "," else text)

        example = next(v for v in values if (sep and sep in v) or (point == "," and "," in v))
        df[col] = series.map(as_number).astype(float)
        read = as_number(example)
        shown = f"{read:.10g}"
        what = f"{_THOUSANDS[sep]} as thousands separators" if point == "." else (
            "commas as decimal points" + (f" and {_THOUSANDS.get(sep, 'points')} as thousands separators" if sep else ""))
        notes.append(f"“{col}” is read as numbers, with {what}: {example} is {shown}.")
    return notes


def _is_number(cell: str) -> bool:
    try:
        return math.isfinite(float(cell))
    except ValueError:
        return False


def first_row_is_data(text: str, sep: str = ",") -> bool:
    """Does the first non-blank row of CSV ``text`` look like data rather than
    column names? True when every cell is a number (``300,544966.3125``): a
    header with no name in it is almost always a file saved without one, whose
    first row would otherwise be lost as column names (#434)."""
    import csv

    line = next((ln for ln in text.lstrip("﻿").splitlines() if ln.strip()), "")
    try:
        cells = next(csv.reader([line], delimiter=sep), [])
    except csv.Error:
        return False
    cells = [c.strip() for c in cells]
    return bool(cells) and all(c and _is_number(c) for c in cells)


def header_guess(file_bytes: bytes, sep: str = ",") -> int:
    """The row that holds the column names, as an Excel sheet's guess is
    given: 1 (the first row) or 0 (none: the first row is data)."""
    return 0 if first_row_is_data(_head_text(file_bytes, 64 * 1024), sep) else 1


# What an agent or API caller is told when a first row of numbers was read as
# data (``no_header`` left blank). One line.
HEADER_HINT = ("The first row is all numbers, so it was read as data (columns col 1, col 2, …); "
               "send no_header=false if it really is the header.")
# The same for an Excel sheet, whose header is chosen by row number.
SHEET_HEADER_HINT = ("The sheet's first rows are all numbers, so they were read as data (columns col 1, "
                     "col 2, …); send header_row if one of them is the header.")
# The same for a preview that only reports the guess.
HEADER_PREVIEW_HINT = ("The first row is all numbers, so it looks like data, not column names: add a "
                       "header row, or save the file as a dataset (which keeps that row as data) and fit that.")


def with_generic_header(file_bytes: bytes) -> bytes:
    """A CSV with no header row, re-serialised with columns ``col 1``,
    ``col 2``, … so its first row is kept as data."""
    df = read_csv_bytes(file_bytes, header=None)
    if df.empty or df.shape[1] == 0:
        raise FitError("The uploaded CSV is empty.")
    df.columns = [f"col {i + 1}" for i in range(df.shape[1])]
    return df.to_csv(index=False).encode()


def _whole_column(series: pd.Series) -> Optional[bool]:
    """Whether a numeric column holds only whole numbers (a count can), None
    for a text column."""
    if not pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
        return None
    values = series.dropna().to_numpy(dtype=float)
    values = values[np.isfinite(values)]
    return bool(np.all(values == np.round(values)))


def preview(file_bytes: bytes, rows: int = 5, distinct: bool = False) -> dict:
    """Return column names and a small sample of rows for the mapping UI.

    ``distinct`` adds ``n_unique``: each column's count of distinct non-blank
    values over every row, not just the sample (the degradation wizard checks
    the item id column has at least two items).
    """
    df = read_dataframe(file_bytes)
    columns = [str(c) for c in df.columns]
    sample = (
        df.head(rows)
        .astype(object)
        .where(pd.notna(df.head(rows)), None)
        .values.tolist()
    )
    out = {"columns": columns, "preview": sample, "n_rows": int(df.shape[0]),
           # Rows left wholly blank, skipped (see read_dataframe).
           "blank_rows": int(df.attrs.get("blank_rows", 0)),
           # Number columns written with thousands separators or decimal commas, read as numbers.
           "number_notes": list(df.attrs.get("number_notes") or []),
           # Number columns held back by a few cells that aren't numbers, named (read_formatted_numbers).
           "bad_numbers": dict(df.attrs.get("bad_numbers") or {})}
    if distinct:
        out["n_unique"] = [int(n) for n in df.nunique(dropna=True).tolist()]
        # What the Data step needs to guess the time and status columns, map a
        # text status ("Failed" / "Running") and count failures before a fit:
        # each column's dtype, blank cells, and its values when there are few.
        out["dtypes"] = [str(t) for t in df.dtypes]
        out["blanks"] = [int(n) for n in df.isna().sum().tolist()]
        out["values"] = [_few_values(df[c]) for c in df.columns]
        # Whole numbers only (null for text): what a count column needs (#434).
        out["whole"] = [_whole_column(df[c]) for c in df.columns]
        # For a column of few values (a status), each whole-number column's total per value: the units
        # each status stands for when a count column is mapped, not just its rows.
        out["value_totals"] = _value_totals(df, out["values"], out["whole"])
        # Values at or below 0 in each numeric column (null for text): a time
        # of 0 or less can't be fitted by most distributions, so the Data step
        # says so on the time column before the fit refuses it.
        out["nonpositive"] = [
            int((pd.to_numeric(df[c], errors="coerce") <= 0).sum()) if pd.api.types.is_numeric_dtype(df[c]) else None
            for c in df.columns
        ]
        # The rows below 0 and at 0, named (data rows from 1 under the header,
        # as a fit names them), so the Data step can say which before a fit.
        out["low_rows"] = [_low_rows(df[c]) for c in df.columns]
    return out


def _low_rows(series: pd.Series, limit: int = 6) -> Optional[dict]:
    """``{"negative": n, "negative_rows": [...], "negative_values": [...],
    "zero": n, "zero_rows": [...]}`` for a numeric column (at most ``limit``
    rows named each), None for text."""
    if not pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
        return None
    v = pd.to_numeric(series, errors="coerce").to_numpy(dtype=float)
    neg = np.flatnonzero(np.isfinite(v) & (v < 0))
    zero = np.flatnonzero(v == 0)
    return {
        "negative": int(neg.size), "negative_rows": [int(i) + 1 for i in neg[:limit]],
        "negative_values": [float(v[i]) for i in neg[:limit]],
        "zero": int(zero.size), "zero_rows": [int(i) + 1 for i in zero[:limit]],
    }


def _value_totals(df: pd.DataFrame, values: list, whole: list, limit: int = 8, few: int = 4) -> list:
    """Per column: ``{count column: {value: total}}`` for a column of a status's few values (at most ``few``),
    over the whole-number columns of no negatives (at most ``limit`` of them, which a count column is),
    labelled as :func:`_few_values` labels them; None for any other column."""
    counts = []
    for c, w in zip(df.columns, whole):
        if w and len(counts) < limit:
            col = pd.to_numeric(df[c], errors="coerce")
            if not (col < 0).any():
                counts.append((str(c), col.fillna(0)))
    out: list = []
    for c, seen in zip(df.columns, values):
        if seen is None or len(seen) > few or not counts:
            out.append(None)
            continue
        present = df[c].notna()
        labels = df[c][present].map(_status_label).astype(str)
        totals = {}
        for name, col in counts:
            if name == str(c):
                continue
            sums = col[present].groupby(labels.to_numpy()).sum()
            totals[name] = {str(k): (int(v) if float(v) == int(v) else float(v)) for k, v in sums.items()}
        out.append(totals or None)
    return out


def _few_values(series: pd.Series, limit: int = 12) -> Optional[dict]:
    """``{value: rows}`` for a column with at most ``limit`` distinct non-blank
    values (a status column), else None. Whole numbers read as ``"1"``, not
    ``"1.0"``, and text is trimmed, as :func:`map_censor_column` matches them."""
    values = series.dropna()
    if values.nunique() > limit:
        return None
    out: dict = {}
    for value, count in values.map(_status_label).value_counts(sort=True).items():
        out[str(value)] = out.get(str(value), 0) + int(count)
    return out


def _status_label(value) -> str:
    if isinstance(value, (bool, np.bool_)):
        return str(bool(value))
    if isinstance(value, (int, float, np.integer, np.floating)):
        f = float(value)
        return str(int(f)) if math.isfinite(f) and f == int(f) else str(value)
    return str(value).strip()


def _status_key(value) -> str:
    """A status value as it is matched: its label, case-folded, with a numeric
    string read as a number (so ``1``, ``1.0`` and ``"1"`` agree)."""
    label = _status_label(value)
    try:
        f = float(label)
    except ValueError:
        return label.casefold()
    return str(int(f)) if math.isfinite(f) and f == int(f) else label.casefold()


# The censoring convention, stated once and reused in every message that needs
# to explain it. Getting this backwards is the single most common upload error:
# a spreadsheet where 1 means "this one failed" is the exact inverse of what
# SurPyval (and every other survival tool) expects.
# The last sentence is the web app's remedy; programmatic callers (the MCP
# server) swap it for their own parameter via ``CENSOR_INVERT_HINT``.
CENSOR_INVERT_HINT = (
    "If your column marks failures with a 1, invert it: tick "
    "\"My censor column uses 1 = failed\" under the column mapping."
)
CENSOR_CONVENTION = (
    "Reliafy uses the survival-analysis convention: 0 = the unit failed "
    "(an observed event), 1 = it was still running when observation stopped "
    "(right-censored). " + CENSOR_INVERT_HINT
)

# Fit option that flips a 1 = failed censor column into the convention above.
# Lives in the options dict (and so in a saved model's ``spec.options``) rather
# than the mapping, because the mapping is column *names* only.
CENSOR_INVERT_KEY = "c_invert"

# Fit option that reads a status column of words ("Failed" / "Running",
# "F" / "S", "yes" / "no") as censor codes: ``{value: 0 | 1}``, matched
# case-insensitively. Stored with the fit options like ``c_invert``.
CENSOR_MAP_KEY = "c_map"

# Censor codes SurPyval understands (see the module docstring).
_CENSOR_CODES = (0, 1, -1, 2)


def map_censor_column(df: pd.DataFrame, column: str, codes: dict) -> pd.DataFrame:
    """Return a copy of ``df`` with ``column``'s values replaced by the censor
    codes ``codes`` gives them (``{"Failed": 0, "Running": 1}``).

    Every non-blank value must be in ``codes``; a blank or unmapped value is
    refused in plain words rather than reaching SurPyval as NaN.
    """
    if column not in df.columns:
        raise FitError(f"Status column '{column}' isn't in the data.")
    lookup = {}
    for value, code in (codes or {}).items():
        try:
            code = int(code)
        except (TypeError, ValueError):
            code = None
        if code not in _CENSOR_CODES:
            raise FitError(f"'{value}' in '{column}' must mean failed (0) or still running (1).")
        lookup[_status_key(value)] = code
    blank = df[column].isna() | (df[column].astype(str).str.strip() == "")
    # A blank cell can be given a meaning too ("" in ``codes``): a failure-mode
    # column used as the status is blank for the units still running.
    blank_code = lookup.get("")
    if blank.any() and blank_code is None:
        n = int(blank.sum())
        raise FitError(
            f"{n} row{'s' if n != 1 else ''} {'have' if n != 1 else 'has'} no value in '{column}'. "
            "Say what a blank means (failed or still running), or fill each one in, then try again."
        )
    mapped = df[column].map(lambda v: lookup.get(_status_key(v)))
    if blank.any():
        mapped = mapped.where(~blank, blank_code)
    if mapped.isna().any():
        shown = ", ".join(sorted({_status_label(v) for v in df[column][mapped.isna()]})[:5])
        raise FitError(f"Say whether these values in '{column}' mean failed or still running: {shown}.")
    out = df.copy()
    out[column] = mapped.astype(int)
    return out


def status_words_map(df: pd.DataFrame, column: str) -> Optional[dict]:
    """A status column of words with no map given (``"failed"``, ``"in
    service"``): each value's censor code, read the way the dataset page reads
    it (``services.datasets.status_code``), or None when the column is
    numeric. Codes written as text ("0", "1", "-1", "2") keep their meaning.
    A value that can't be read is refused by name, with how to map it
    (ANA-API-01: an unmapped "in service" reached SurPyval as NaN)."""
    if column not in df.columns or pd.api.types.is_numeric_dtype(df[column]):
        return None
    from backend.services.datasets import status_code  # local: services import this module

    codes, unknown = {}, {}
    for v in df[column].dropna().tolist():
        label = _status_label(v)
        if not label or label in codes or label in unknown:
            if label in unknown:
                unknown[label] += 1
            continue
        key = _status_key(v)
        if key in ("0", "1", "-1", "2"):
            codes[label] = int(key)
            continue
        code = status_code(label, str(column))
        if code is None:
            unknown[label] = 1
        else:
            codes[label] = code
    if unknown:
        shown = ", ".join(f"'{k}' ({n} row{'s' if n != 1 else ''})" for k, n in sorted(unknown.items())[:5])
        example = next(iter(sorted(unknown)))
        raise FitError(
            f"Reliafy can't tell whether these values in '{column}' mean failed or still running: {shown}. "
            f"Map each one to 0 (failed) or 1 (still running), for example c_meanings "
            f'{{"{example}": 1}} when you upload the dataset (c_map on a fit), or choose its meaning on the '
            "dataset's page.")
    return codes or None


def invert_censor_column(df: pd.DataFrame, column: str) -> pd.DataFrame:
    """Return a copy of ``df`` with ``column``'s 0/1 flags swapped.

    Only the right-censoring pair is flipped (0 -> 1, 1 -> 0); left (-1) and
    interval (2) codes have no "other way round" and pass through untouched.
    Anything else in the column is refused up front — silently inverting a
    column of 3s and blanks would only move the confusion downstream.
    """
    if column not in df.columns:
        raise FitError(f"Censor column '{column}' isn't in the data.")
    raw = pd.to_numeric(df[column], errors="coerce")
    bad = df[column][raw.isna() | ~raw.isin(_CENSOR_CODES)]
    if len(bad):
        shown = ", ".join(str(v) for v in pd.unique(bad.astype(str))[:5])
        raise FitError(
            f"Censor column '{column}' can only be inverted when it holds "
            f"0/1 (with -1 or 2 for left/interval censoring); found: {shown}. "
            "Fix those values or clear the 1 = failed option."
        )
    out = df.copy()
    out[column] = raw.where(~raw.isin((0, 1)), 1 - raw)
    return out


def failure_count(kwargs: dict) -> tuple[int, int]:
    """(observed failures, total observations) from built fit inputs.

    An observation counts as a failure when its censor flag is 0. Interval and
    left censoring (2 / -1) are events too, but they enter through xl/xr and are
    counted here as observed rather than suspended.
    """
    x = kwargs.get("x")
    xl = kwargs.get("xl")
    total = int(np.size(x if x is not None else xl) or 0)
    c = kwargs.get("c")
    if c is None:
        return total, total
    c = np.asarray(c)
    n = kwargs.get("n")
    weights = np.asarray(n, dtype=float) if n is not None else np.ones_like(c, dtype=float)
    return int(np.sum(weights[c != 1])), int(np.sum(weights))


def check_fittable(kwargs: dict, distribution_name: str) -> None:
    """Refuse a fit that cannot work, with a message that names the likely cause.

    SurPyval guards the all-censored case but raises a bare ``IndexError`` when
    exactly one observation is a failure, which reaches the user as "list index
    out of range". Both cases nearly always mean an inverted censor column.
    """
    failures, total = failure_count(kwargs)
    if total and failures == 0:
        raise FitError(
            f"Every one of the {total} rows is marked as censored, so there is "
            f"nothing for {distribution_name} to fit. " + CENSOR_CONVENTION
            + " If no unit really has failed, the zero-failure bound says what you can still claim (in the "
              "app, on the Model step; over the API, analyse zero_failure)."
        )


def _short_reason(lines: list[str], limit: int = 300) -> str:
    """A candidate's failure reason for ``selection.failed``: its first line,
    cut (if it must be) at a sentence, else a word, boundary — never mid-word."""
    text = lines[0].strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = cut.rfind(". ")
    if end >= limit // 2:
        return cut[:end + 1]
    return cut[:cut.rfind(" ")].rstrip(",;:") + "…"


def data_warnings(kwargs: dict) -> list[str]:
    """Warnings about the data itself that make any fit meaningless even
    when the optimiser reports success — today: every observed failure at the
    same time (zero variance), where no spread-describing distribution is
    identifiable and a "best fit" is decided by which fitters happen to
    converge."""
    x = kwargs.get("x")
    if x is None:
        return []
    x = np.asarray(x, dtype=float)
    c = kwargs.get("c")
    failed = x[np.asarray(c) == 0] if c is not None and np.size(c) == x.size else x
    failed = failed[np.isfinite(failed)]
    if failed.size >= 2 and float(np.ptp(failed)) == 0.0:
        return [
            f"All {failed.size} failure times are identical ({failed[0]:g}): the data has no spread, so no "
            "life distribution's shape can be estimated from it. Treat the fitted parameters and metrics as "
            "meaningless — check the data (units, rounding, a copied column)."
        ]
    return []


def below_zero_warning(model, dist, name: str, kwargs: dict, unit: Optional[str] = None) -> Optional[str]:
    """A whole-line distribution (Normal, Logistic, Gumbel) fitted to times that are all 0 or more puts some
    chance on failing before time 0, which can't happen: said in words with the share, from 0.1% up, or
    None. Data with values below 0 aren't times from new, so they get nothing."""
    if np.isfinite(getattr(dist, "support", (0.0, np.inf))[0]):
        return None
    values = [np.asarray(kwargs[k], dtype=float).ravel() for k in ("x", "xl", "xr") if kwargs.get(k) is not None]
    allv = np.concatenate(values) if values else np.array([])
    allv = allv[np.isfinite(allv)]
    if not allv.size or allv.min() < 0:
        return None
    try:
        with np.errstate(all="ignore"):
            f0 = float(np.ravel(model.ff(np.array([0.0])))[0])
    except Exception:  # noqa: BLE001 - no warning rather than a wrong one
        return None
    if not np.isfinite(f0) or f0 < 0.001:
        return None
    u = f" {str(unit).strip().lower()}" if unit and str(unit).strip() else ""
    share = f"{f0:.1%}" if f0 >= 0.01 else f"{f0:.2%}"
    return (f"This {name} puts the chance of failing before 0{u} at {share}, which can't happen: it runs over "
            "the whole number line, below zero too. For life data, a distribution that starts at 0 (Weibull, "
            "Lognormal, Gamma) avoids this; Best fit compares them.")


def _rows_phrase(rows: np.ndarray, times: np.ndarray, limit: int = 6) -> str:
    """'row 3 (time -1)' / 'rows 3, 7 and 9 (times -1, -2 and inf)', data rows
    counted from 1 under the header, at most ``limit`` named."""
    shown = [int(r) + 1 for r in rows[:limit]]
    vals = [f"{float(t):g}" for t in times[:limit]]
    more = len(rows) - len(shown)

    def join(items):
        if len(items) == 1:
            return items[0]
        return ", ".join(items[:-1]) + " and " + items[-1]

    if len(shown) == 1:
        text = f"row {shown[0]} (time {vals[0]})"
    else:
        text = f"rows {join([str(r) for r in shown])} (times {join(vals)})"
    if more > 0:
        text += f" and {more} more"
    return text


def outside_support_message(
    exc: Exception, times, c, distribution_name: str, support=(0.0, np.inf),
    offset: bool = False, zero_inflated: Optional[bool] = None,
) -> Optional[str]:
    """A plain sentence naming the rows SurPyval's ``OutsideSupportError``
    refused, or ``None`` for any other error (or when no row can be named).

    SurPyval 0.23 refuses a time *censored* below the support (e.g. -1 on a
    Weibull) as it already refused an observed one (#611, #565): those rows
    used to be fitted and silently ignored. An offset fit also refuses an
    infinite time (#622). ``times``/``c`` are the fit's ``x`` and censoring,
    row for row with the data.
    """
    if type(exc).__name__ != "OutsideSupportError" or times is None:
        return None
    x = np.asarray(times, dtype=float).ravel()
    flags = np.zeros_like(x) if c is None else np.asarray(c, dtype=float).ravel()
    if flags.size != x.size:
        return None
    infinite = np.isinf(x)  # NaN (a blank cell) is another error's business
    lower = -np.inf if offset else float(support[0])
    # A right-censored time AT the lower end is fine ("still running at 0");
    # an observed or left-censored one there, or anything below, is not.
    below = np.isfinite(x) & ((x < lower) | ((x == lower) & (flags != 1)))
    bad = np.flatnonzero(infinite | below)
    if bad.size == 0:
        return None
    rows = _rows_phrase(bad, x[bad])
    one = bad.size == 1
    which = f"an offset {distribution_name}" if offset else f"a {distribution_name}"
    if np.all(infinite[bad]):
        why = ("it can't take an infinite time (a unit still running goes in "
               "as censored at the last time it was seen)")
    else:
        why = (f"it has no probability at or below {lower:g}, so a unit can't "
               "fail, or be censored, there")
    text = (f"{rows[0].upper()}{rows[1:]} {'is' if one else 'are'} out of range "
            f"for {which}: {why}. Correct or remove "
            f"{'that row' if one else 'those rows'} in the data and fit again.")
    # Failures at exactly 0 on a distribution that starts there (EDU-J07): units dead on arrival have
    # two ways in that say so, so name them. ``zero_inflated``: None when not known (no pointer).
    at_zero = not offset and lower == 0 and bool(np.all((x[bad] == 0) & (flags[bad] != 1)))
    if at_zero and zero_inflated is False:
        text += (" If those units really failed at 0 (dead on arrival), choose Zero-inflated under Advanced "
                 "fit options, which fits the share failed at 0, or give each a range from 0 to its first "
                 "check (xl to xr).")
    return text


def nonparametric_range_message(kwargs: dict, estimator_name: str, what: Optional[str] = None,
                                ranges: bool = True) -> Optional[str]:
    """A plain sentence naming the rows a non-parametric estimate can't use,
    or ``None`` when every row is usable.

    The estimators (Kaplan-Meier, Nelson-Aalen, Fleming-Harrington, Turnbull)
    assume no distribution, so nothing in the library stops a time below 0:
    it used to become the first step of the curve, and a B10 life of -50.
    Life data starts at 0, so the rows are refused the way a Weibull refuses
    them, named:

    - any time below 0 (x, the range xl to xr, or late entry tl / tr);
    - a failure recorded at exactly 0 (observed, found failed by 0, or a range
      0 to 0). In an export a 0 is far more often a missing time than a unit
      that failed the instant it started, and every distribution refuses it
      too. A unit really dead on arrival has a way in that says so: a range
      from 0 to its first check, read by Turnbull.

    A unit still running at 0 (right-censored) adds nothing and is kept, and
    a range starting at 0 (failed before the first check) is fine.

    ``what`` names the analysis in place of "a <estimator> estimate" (e.g.
    "a comparison of groups"); ``ranges=False`` for one that takes a single
    time per unit, so it isn't offered the range from 0 to the first check.
    Times that are NaN (rows the caller leaves out) are skipped.
    """
    what = what or f"a {estimator_name} estimate"

    def arr(key):
        v = kwargs.get(key)
        return None if v is None else np.asarray(v, dtype=float).ravel()

    x, xl, xr, c = arr("x"), arr("xl"), arr("xr"), arr("c")
    size = next((a.size for a in (x, xl, xr) if a is not None), 0)
    if size == 0:
        return None
    flags = c if c is not None and c.size == size else np.zeros(size)
    neg = np.zeros(size, dtype=bool)
    value = np.full(size, np.nan)
    for a in (x, xl, xr, arr("tl"), arr("tr")):
        if a is None or a.size != size:
            continue
        below = np.isfinite(a) & (a < 0)
        value = np.where(below & ~neg, a, value)
        neg |= below
    out = []
    if neg.any():
        bad = np.flatnonzero(neg)
        one = bad.size == 1
        rows = _rows_phrase(bad, value[bad])
        out.append(f"{rows[0].upper()}{rows[1:]} {'is' if one else 'are'} out of range for {what}"
                   ": a time can't be below 0, as no unit fails, or is removed, before it starts. "
                   f"Correct or remove {'that row' if one else 'those rows'} in the data and fit again.")
    if x is not None:
        at_zero = (x == 0) & (flags != 1)
    else:
        lo = xl if xl is not None else xr
        hi = xr if xr is not None else xl
        # Found failed by 0, or failed between 0 and 0.
        at_zero = (hi == 0) & (flags != 1) & ((flags == -1) | (lo == 0))
    at_zero &= ~neg
    if at_zero.any():
        bad = np.flatnonzero(at_zero)
        one = bad.size == 1
        rows = _rows_phrase(bad, np.zeros(bad.size))
        then = "" if estimator_name == "Turnbull" else " and use Turnbull"
        doa = (f"If {'the unit was' if one else 'the units were'} dead on arrival, give "
               f"{'it' if one else 'each'} a range from 0 to the first check (xl to xr){then}. ") if ranges else ""
        out.append(f"{rows[0].upper()}{rows[1:]} {'is a failure' if one else 'are failures'} at 0, which "
                   f"{what} can't use: a 0 in a time column is usually a missing value. "
                   f"If 0 stands for a missing time, correct or remove {'that row' if one else 'those rows'}. "
                   f"{doa}A unit still running at 0 is fine.")
    return " ".join(out) or None


# ---------------------------------------------------------------------------
# No finite maximum (#230)
# ---------------------------------------------------------------------------
# SurPyval 0.23 recognises fits whose likelihood keeps rising as a parameter
# runs to the edge of its allowed range -- regression and accelerated-life fits (#628), offset
# fits running to the first failure or to a limiting family (#616, #622,
# #599), univariate runaways (#584) -- sets ``model.maximum`` to this and
# warns once, "No finite maximum: <what>. <consequence>; <advice>.".
NO_FINITE_MAXIMUM = "no finite maximum"
_NO_MAXIMUM_PREFIX = "No finite maximum"


def _join_names(names: list) -> str:
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def _runaway_parameters(text: str, coefficient_names: Optional[list]) -> list:
    """The parameters SurPyval's warning says run off, by name."""
    m = re.search(r"coefficient\(s\) \[([\d,\s]+)\]", text)
    if m:  # regression / accelerated life: numbers into the coefficients
        out = []
        for tok in m.group(1).split(","):
            j = int(tok)
            names = coefficient_names or []
            out.append(str(names[j]) if j < len(names) else f"coefficient {j}")
        return out
    m = re.search(r"keeps increasing as (.+?) runs? on", text)
    if m:  # univariate: "alpha (1.2e+05), beta (0.3)" or "gamma (-177)"
        return re.findall(r"([A-Za-z_]\w*) \(", m.group(1))
    if "the offset gamma" in text:
        return ["gamma"]
    return []


def _runaway_suggestion(text: str, kind: str) -> str:
    """SurPyval's advice, in Reliafy's words."""
    m = re.search(r"fit surpyval\.(\w+) instead", text)
    if m:
        limit = m.group(1)
        return (f"Fit a {limit} distribution instead: as the offset runs off, the model "
                f"turns into a {limit}, which fits these data at least as well.")
    if "how='MPS'" in text:
        return ("Fit by maximum product of spacings (MPS), the standard remedy for an offset "
                "fit, or fit without an offset.")
    if kind == "alt":
        return ("Spread the failures across more stress levels: with the failures at too few "
                "of them, the data can't fix how life changes with stress.")
    if "removing or coarsening the covariate" in text:
        return ("A covariate separates the failures from the survivors (for example, a level "
                "with no failures): remove or coarsen it, or collect failures at every level.")
    if "a fit needs a failure observed exactly" in text:
        return "A fit needs at least one failure observed exactly, or known to lie in an interval."
    return "A simpler distribution may describe these data: compare the fits with Best fit."


def no_maximum_notice(model, caught=(), coefficient_names: Optional[list] = None,
                      kind: str = "distribution") -> Optional[dict]:
    """``{maximum, parameters, message, suggestion, detail}`` when ``model``'s
    likelihood has no finite maximum, else ``None``.

    ``caught`` are the warnings recorded during the fit (SurPyval names the
    parameter and the way out there); ``coefficient_names`` name the
    coefficients a regression or accelerated-life warning numbers.
    """
    if getattr(model, "maximum", None) != NO_FINITE_MAXIMUM:
        return None
    text = next((str(w.message) for w in caught
                 if str(w.message).startswith(_NO_MAXIMUM_PREFIX)), "")
    params = _runaway_parameters(text, coefficient_names)
    lead = "These data don't pin down the model: " + _runaway_words(params, text) + "."
    return {
        "maximum": NO_FINITE_MAXIMUM,
        "parameters": params,
        "message": lead + " The numbers below aren't estimates.",
        "suggestion": _runaway_suggestion(text, kind),
        "detail": text or None,
    }


def reissue_deprecations(caught) -> None:
    """Re-issue the deprecation warnings a ``collect_warnings()`` block
    swallowed, so a call into SurPyval through a name it has
    deprecated still reaches the warnings filter (and fails the suite run
    with ``-W error::DeprecationWarning``)."""
    for w in caught:
        if issubclass(w.category, (DeprecationWarning, FutureWarning)):
            warnings.warn_explicit(w.message, w.category, w.filename, w.lineno)


def without_intervals(params: list) -> list:
    """Parameters with their standard errors and intervals dropped: with no
    finite maximum they are meaningless (SurPyval says so), and a CI would
    read as an estimate's."""
    out = [{**p, "se": None, "ci": None} if "se" in p else {**p, "ci": None} for p in params]
    return [{**p, "ratio_ci": None} if "ratio_ci" in p else p for p in out]


def _runaway_words(params: list, text: str = "", short: bool = False) -> str:
    """What runs away, in words that are true of every case (ANA-DAT-01): a
    parameter runs to the edge of its allowed range -- an offset onto the
    first failure, a scale or coefficient without limit -- so it has no
    finite estimate. (It's the likelihood that grows without bound, not
    necessarily the parameter.)"""
    names = ["the offset gamma" if p == "gamma" else p for p in params] or ["a parameter"]
    one = len(names) == 1
    who = _join_names(names)
    words = f"{who} {'runs' if one else 'run'} to the edge of {'its' if one else 'their'} allowed range"
    m = re.search(r"ran onto the smallest observation ([-+0-9.eE]+)", text or "")
    if m and params == ["gamma"]:
        words += f" (the first failure, {float(m.group(1)):g})"
    if short:
        return words
    return words + ", so there is no finite estimate"


def no_maximum_reason(notice: dict) -> str:
    """One line for Best fit's "failed" list."""
    return "no finite maximum: " + _runaway_words(notice.get("parameters") or [], short=True)


def _fit_failure_hint(exc: Exception, kwargs: dict, distribution_name: str,
                      support=(0.0, np.inf), offset: bool = False) -> str:
    """Turn a fitter blow-up into something a user can act on."""
    support_msg = outside_support_message(
        exc, kwargs.get("x"), kwargs.get("c"), distribution_name, support, offset,
        zero_inflated=bool(kwargs.get("zi")) if float(support[0]) == 0 else None)
    if support_msg:
        return support_msg
    failures, total = failure_count(kwargs)
    # SurPyval prints the arrays it was given after its message: keep the message.
    raw = re.split(r"\n\s*x:\s*\n", str(exc))[0].strip() or type(exc).__name__
    if total and failures <= 1:
        return (
            f"Only {failures} of the {total} rows is marked as a failure — too "
            f"few for {distribution_name}, which needs at least two observed "
            f"failures to estimate its parameters. " + CENSOR_CONVENTION
        )
    if isinstance(exc, IndexError):
        return (
            f"{distribution_name} couldn't be fitted to this data ({raw}). Check "
            "the column mapping — especially the censoring column."
        )
    return raw


def _check_counts(name: str, col: np.ndarray) -> None:
    """A count column says how many units share each row, so it holds whole
    numbers: refuse one with decimals (a usage figure or a cost mapped as
    counts, #434) in words, before SurPyval does in its own."""
    finite = col[np.isfinite(col)]
    bad = finite[finite != np.round(finite)]
    if bad.size:
        raise FitError(
            f"“{name}” holds decimals (e.g. {bad[0]:.10g}), so it can't be a count: a count column says how "
            "many units share each row, in whole numbers. Leave Count empty, or pick another column."
        )


#: ``df.attrs`` key: rows left out because ``x`` and its range were both filled.
BOTH_FILLED_KEY = "x_and_range_rows"


def x_and_range_warning(rows: list[int], names: tuple[str, str, str]) -> str:
    """The warning for rows with ``x`` and a range both filled (0-based ``rows``)."""
    mask = np.zeros(max(rows) + 1, dtype=bool)
    mask[rows] = True
    k = len(rows)
    x, xl, xr = names
    return (f"{k} row{'s have' if k != 1 else ' has'} x ('{x}') and a range ('{xl}' to '{xr}') both filled, "
            f"so {'they are' if k != 1 else 'it is'} left out of the fit: {_row_list(mask, 8)}.")


def combine_exact_and_ranges(df: pd.DataFrame, mapping: dict) -> tuple[pd.DataFrame, dict]:
    """Read ``x`` and an ``xl``/``xr`` range mapped together, row by row.

    A sheet can hold an exact value on some rows and only a range on others:
    a row with ``x`` filled (and its range blank) is that exact value; a row
    with ``x`` blank is read from its range, as inspection data is (see
    :func:`read_interval_rows`). Both become one ``xl``/``xr`` pair, the exact
    rows with the same value twice, so every fit reads them as SurPyval's
    ``xl``/``xr`` with ``c``. A row with ``x`` and both range cells filled
    says two things at once: it is left out, never reconciled, and its row
    numbers (0-based, in the sheet's order) go in ``df.attrs[BOTH_FILLED_KEY]``
    for the warning (:func:`x_and_range_warning`). Returns ``df`` and
    ``mapping`` unchanged unless ``x``, ``xl`` and ``xr`` are all mapped (and
    no item column, whose rows are start and stop times). A row with no value
    in any of the three is refused in plain words."""
    m = {k: v for k, v in (mapping or {}).items() if v}
    if not (m.get("x") and m.get("xl") and m.get("xr")) or m.get("i"):
        return df, mapping
    for name in (m["x"], m["xl"], m["xr"]):
        if name not in df.columns:
            raise FitError(f"The data has no column named '{name}'.")

    def numbers(name):
        return pd.to_numeric(df[name], errors="coerce").to_numpy(dtype=float)

    x, xl, xr = numbers(m["x"]), numbers(m["xl"]), numbers(m["xr"])
    exact = ~np.isnan(x)
    empty = ~exact & np.isnan(xl) & np.isnan(xr)
    if np.any(empty):
        k = int(empty.sum())
        raise FitError(f"{_row_list(empty).capitalize()} {'has' if k == 1 else 'have'} no value in "
                       f"'{m['x']}', '{m['xl']}' or '{m['xr']}'. Fill one in, or delete "
                       f"{'that row' if k == 1 else 'those rows'}.")
    both = exact & ~np.isnan(xl) & ~np.isnan(xr)
    out = df.copy()
    out[m["xl"]] = np.where(exact, x, xl)
    out[m["xr"]] = np.where(exact, x, xr)
    if both.any():
        if both.all():
            raise FitError(f"Every row has x ('{m['x']}') and a range ('{m['xl']}' to '{m['xr']}') both "
                           "filled, so none can be fitted. Clear x or the range on each row, or map only one.")
        out = out.loc[~both].reset_index(drop=True)
    out.attrs = {**df.attrs, BOTH_FILLED_KEY: [int(r) for r in np.flatnonzero(both)]}
    return out, {k: v for k, v in mapping.items() if k != "x"}


def x_and_range_rows(df: pd.DataFrame, mapping: dict) -> Optional[dict]:
    """Rows with ``x`` and its range both filled, for the Data step:
    ``{"count", "rows" (1-based, first few), "warning"}``, or None."""
    m = {k: v for k, v in (mapping or {}).items() if v}
    if not (m.get("x") and m.get("xl") and m.get("xr")) or m.get("i"):
        return None
    if any(m[k] not in df.columns for k in ("x", "xl", "xr")):
        return None
    filled = [pd.to_numeric(df[m[k]], errors="coerce").notna().to_numpy() for k in ("x", "xl", "xr")]
    rows = [int(r) for r in np.flatnonzero(filled[0] & filled[1] & filled[2])]
    if not rows:
        return None
    return {"count": len(rows), "rows": [r + 1 for r in rows[:8]],
            "warning": x_and_range_warning(rows, (m["x"], m["xl"], m["xr"]))}


def truncation_problem(df: pd.DataFrame, mapping: dict) -> Optional[dict]:
    """Rows that can't be read with their observation window, per row: a value
    (``x``, or ``xr`` / ``xl`` for a range) above the row's ``tr`` (observed
    only up to it), a unit still running at its ``tr`` or beyond (it would
    have to fail after tr), or a ``tr`` below the row's ``tl``. A blank ``tr``
    is no limit. The censor column is read as 0 = failed, 1 = running, already
    the right way round. ``{"count", "rows" (1-based, first few), "text"}`` or None. Read
    after :func:`combine_exact_and_ranges`."""
    m = {k: v for k, v in (mapping or {}).items() if v}
    if not m.get("tr") or any(m[k] not in df.columns for k in ("x", "xl", "xr", "tl", "tr") if m.get(k)):
        return None

    def numbers(name):
        return pd.to_numeric(df[name], errors="coerce").to_numpy(dtype=float)

    tr = numbers(m["tr"])
    if m.get("x"):
        value = numbers(m["x"])
    elif m.get("xr") or m.get("xl"):
        hi = numbers(m["xr"]) if m.get("xr") else np.full(len(df), np.nan)
        lo = numbers(m["xl"]) if m.get("xl") else np.full(len(df), np.nan)
        value = np.where(np.isnan(hi), lo, hi)
    else:
        value = np.full(len(df), np.nan)
    tl = numbers(m["tl"]) if m.get("tl") else np.full(len(df), np.nan)
    c = pd.to_numeric(df[m["c"]], errors="coerce").to_numpy(dtype=float) if m.get("c") else np.zeros(len(df))
    above = ~np.isnan(tr) & ~np.isnan(value) & ((value > tr) | ((c == 1) & (value >= tr)))
    below = ~np.isnan(tr) & ~np.isnan(tl) & (tr < tl)
    bad = above | below
    if not bad.any():
        return None
    parts = []
    if above.any():
        k = int(above.sum())
        parts.append(f"{k} row{'s have a value' if k != 1 else ' has a value'} above tr ('{m['tr']}'), "
                     f"or still running at it, {_row_list(above)}")
    if below.any():
        k = int(below.sum())
        parts.append(f"{k} row{'s have' if k != 1 else ' has'} tr below tl ('{m.get('tl')}'), {_row_list(below)}")
    text = ("; ".join(parts) + ". tr is the value a unit was observed up to: its value can't be above it, a "
            "unit still running must be below it, and tr can't be below tl. Correct those rows, or leave tr "
            "blank on them.")
    rows = [int(r) + 1 for r in np.flatnonzero(bad)]
    return {"count": len(rows), "rows": rows[:8], "text": text}


def build_fit_inputs(df: pd.DataFrame, mapping: dict, check_truncation: bool = True) -> dict:
    """Turn a column mapping into keyword arguments for ``<dist>.fit``.

    ``mapping`` maps any of ``x/c/n/xl/xr/tl/tr`` to a CSV column name. No
    validation is done here — SurPyval validates the combination of inputs and
    raises with a helpful message, which we surface. Columns are coerced to
    numbers (non-numeric cells become NaN, which SurPyval rejects), and blank
    truncation cells become the "untruncated" infinities. ``x`` mapped with
    an ``xl``/``xr`` range is read row by row (:func:`combine_exact_and_ranges`).
    """
    mapping = {k: v for k, v in mapping.items() if v}  # drop unset fields
    bad_numbers = df.attrs.get("bad_numbers") or {}
    for field in ("x", "xl", "xr", "n", "tl", "tr"):
        if mapping.get(field) in bad_numbers:
            raise FitError(bad_number_message(mapping[field], bad_numbers[mapping[field]]))
    df, mapping = combine_exact_and_ranges(df, mapping)
    if check_truncation:
        problem = truncation_problem(df, mapping)
        if problem:
            raise FitError(problem["text"])

    kwargs: dict = {}
    for field, name in mapping.items():
        if name not in df.columns:
            raise FitError(f"The data has no column named '{name}'.")
        col = pd.to_numeric(df[name], errors="coerce").to_numpy(dtype=float)
        if field == "tl":
            col = np.where(np.isnan(col), -np.inf, col)
        elif field == "tr":
            col = np.where(np.isnan(col), np.inf, col)
        elif field == "n":
            _check_counts(name, col)
        kwargs[field] = col

    if ("xl" in kwargs or "xr" in kwargs) and "x" not in kwargs and "i" not in kwargs:
        if "xl" in kwargs and "xr" in kwargs:
            kwargs.update(read_interval_rows(kwargs["xl"], kwargs["xr"], kwargs.get("c"),
                                             mapping["xl"], mapping["xr"], mapping.get("c")))
    return kwargs


def _row_list(mask: np.ndarray, limit: int = 5) -> str:
    """'row 3' / 'rows 3, 7 and 9 and 4 more': data rows counted from 1 under the header."""
    rows = [str(int(r) + 1) for r in np.flatnonzero(mask)]
    shown, more = rows[:limit], len(rows) - limit
    text = shown[0] if len(shown) == 1 else ", ".join(shown[:-1]) + " and " + shown[-1]
    return f"row{'s' if len(rows) != 1 else ''} {text}" + (f" and {more} more" if more > 0 else "")


def read_interval_rows(xl, xr, c=None, xl_name: str = "xl", xr_name: str = "xr",
                       c_name: Optional[str] = None) -> dict:
    """Inspection data as SurPyval takes it: ``{"xl", "xr", "c"}``.

    Each row is a unit seen working at the earliest time (``xl``) and found
    failed by the latest (``xr``). Field data also holds the units that never
    failed, written the way a spreadsheet writes them:

    - a blank latest time: the unit passed its last inspection, so it is
      still running at the earliest time (right-censored);
    - a blank earliest time: found failed at its first look (left-censored
      at the latest time);
    - a status column that says "failed" beside two different times: the
      failure lies between them (interval-censored), and "still running"
      beside one time, or the same time twice, is right-censored there.

    Rows already coded the SurPyval way (2 with two times, 1 or 0 or -1 with
    the same time twice) pass through as they are, and with no blank cell and
    no status column ``c`` stays ``None`` (SurPyval reads equal times as an
    exact failure). A row that can't be read is refused in plain words.
    """
    xl = np.array(xl, dtype=float)
    xr = np.array(xr, dtype=float)
    no_l, no_r = np.isnan(xl), np.isnan(xr)
    if np.any(no_l & no_r):
        raise FitError(f"{_row_list(no_l & no_r).capitalize()} {'has' if (no_l & no_r).sum() == 1 else 'have'} "
                       f"no value in '{xl_name}' or '{xr_name}'. Fill one in, or delete "
                       f"{'that row' if (no_l & no_r).sum() == 1 else 'those rows'}.")
    backwards = ~no_l & ~no_r & (xl > xr)
    if np.any(backwards):
        raise FitError(f"In {_row_list(backwards)} the earliest value ('{xl_name}') is after the latest "
                       f"('{xr_name}'). Check the two columns are the right way round.")
    if c is None:
        if not (no_l.any() or no_r.any()):
            return {"xl": xl, "xr": xr}
        out = np.where(no_r, 1, np.where(no_l, -1, np.where(xl == xr, 0, 2)))
    else:
        out = np.array(c, dtype=float)
        label = f"'{c_name}'" if c_name else "the status column"
        if np.any(np.isnan(out)):
            bad = np.isnan(out)
            raise FitError(f"{_row_list(bad).capitalize()} {'has' if bad.sum() == 1 else 'have'} no value in "
                           f"{label}. Fill in whether each unit failed or was still running.")
        two = ~no_l & ~no_r & (xl < xr)
        running_window = two & (out == 1)
        if np.any(running_window):
            raise FitError(f"{_row_list(running_window).capitalize()} "
                           f"{'is' if running_window.sum() == 1 else 'are'} marked still running but "
                           f"{'has' if running_window.sum() == 1 else 'have'} two different values. A unit still "
                           f"running has one value (when it was last seen working): leave '{xr_name}' blank, "
                           "or repeat the same value.")
        one_time_interval = (no_l | no_r) & (out == 2)
        if np.any(one_time_interval):
            raise FitError(f"{_row_list(one_time_interval).capitalize()} "
                           f"{'is' if one_time_interval.sum() == 1 else 'are'} marked as an interval but "
                           f"{'has' if one_time_interval.sum() == 1 else 'have'} only one value. Fill in both "
                           f"'{xl_name}' and '{xr_name}'.")
        # Failed between two different times: the failure lies in the interval.
        out = np.where(two & (out == 0), 2, out)
        # Failed with only a latest time: found failed at the first look.
        out = np.where(no_l & (out == 0), -1, out)
    xl, xr = np.where(no_l, xr, xl), np.where(no_r, xl, xr)
    return {"xl": xl, "xr": xr, "c": out.astype(int)}


#: Fit option: refuse a row whose two times differ but whose flag is 0 (see :func:`fit`).
STRICT_INTERVALS_KEY = "strict_intervals"

# Fit option: rows that follow an item over time (an item column, start and
# stop or timeline rows) read as one life per item for a model without
# covariates — its last time, and its status on that last row.
ITEM_LIVES_KEY = "item_lives"


def item_lives(df: pd.DataFrame, mapping: dict) -> tuple[pd.DataFrame, dict]:
    """One row per item (``mapping["i"]``): x = the item's last time (the end
    of its last row, xr, or its last x), c = the status on that row. The rows
    and status must be read already (c as codes). Raises FitError without an
    item column or a time."""
    item = mapping.get("i")
    time = mapping.get("xr") or mapping.get("x")
    if not item or not time:
        raise FitError("A life per item needs the item column (i) and each row's time (x, or the end of its "
                       "row, xr).")
    status = mapping.get("c")
    keep = [item, time] + ([status] if status else [])
    rows = df[keep].copy()
    rows["__t"] = pd.to_numeric(rows[time], errors="coerce")
    rows = rows[rows[item].notna() & rows["__t"].notna()]
    if rows.empty:
        raise FitError(f"No row has both an item in “{item}” and a time in “{time}”.")
    last = rows.sort_values([item, "__t"], kind="mergesort").groupby(item, sort=False).tail(1)
    out = pd.DataFrame({time: last["__t"].to_numpy(dtype=float)})
    if status:
        out[status] = last[status].to_numpy()
    return out.reset_index(drop=True), {"x": time, **({"c": status} if status else {})}


def _check_interval_flags(df: pd.DataFrame, mapping: dict) -> None:
    names = [mapping.get(k) for k in ("xl", "xr", "c")]
    if mapping.get("i"):  # start and stop rows of an item, not an inspection window
        return
    if not all(names) or any(n not in df.columns for n in names):
        return
    xl, xr, c = (pd.to_numeric(df[n], errors="coerce").to_numpy(dtype=float) for n in names)
    if np.any((c == 0) & (xl < xr)):
        raise FitError("Censor flag indicates not interval censored but has interval window.")


def interval_frame(df: pd.DataFrame, mapping: dict) -> tuple[pd.DataFrame, dict]:
    """``df`` and ``mapping`` with inspection rows read by
    :func:`read_interval_rows`, for the fitters that take columns
    (``fit_from_df``). Unchanged when the mapping holds no interval pair."""
    df, mapping = combine_exact_and_ranges(df, mapping)
    if not (mapping.get("xl") and mapping.get("xr")) or mapping.get("x") or mapping.get("i"):
        return df, mapping
    for name in (mapping["xl"], mapping["xr"], mapping.get("c")):
        if name and name not in df.columns:
            raise FitError(f"The data has no column named '{name}'.")

    def numbers(name):
        return pd.to_numeric(df[name], errors="coerce").to_numpy(dtype=float)

    read = read_interval_rows(numbers(mapping["xl"]), numbers(mapping["xr"]),
                              numbers(mapping["c"]) if mapping.get("c") else None,
                              mapping["xl"], mapping["xr"], mapping.get("c"))
    out = df.copy()
    out[mapping["xl"]], out[mapping["xr"]] = read["xl"], read["xr"]
    if "c" in read:
        c_col = mapping.get("c") or next(n for n in ("status", "_status", "__status__") if n not in df.columns)
        out[c_col] = read["c"]
        mapping = {**mapping, "c": c_col}
    return out, mapping


def data_reading(df: pd.DataFrame, mapping: dict) -> dict:
    """How a mapping reads the rows, weighted by the count column:
    ``{failed, running, left, interval, total}``. ``failed`` are exact failure
    times, ``interval`` failures between two times, ``left`` failures found
    at the first look (before the latest time, with no earlier time the unit
    was seen working), ``running`` units that hadn't failed. The censor
    column is already the right way round (``map_censor_column`` /
    ``invert_censor_column``). Raises :class:`FitError` as a fit would."""
    kwargs = build_fit_inputs(df, {k: v for k, v in (mapping or {}).items()
                                   if k in ("x", "c", "n", "xl", "xr") and v})
    combined, plain = combine_exact_and_ranges(df, mapping or {})
    window = truncation_problem(combined, plain)
    first = kwargs.get("x") if kwargs.get("x") is not None else kwargs.get("xl")
    if first is None:
        raise FitError("Pick the column that holds the time to failure or removal.")
    size = np.size(first)
    n = np.asarray(kwargs["n"], dtype=float) if kwargs.get("n") is not None else np.ones(size)
    xl, xr = kwargs.get("xl"), kwargs.get("xr")
    if kwargs.get("c") is not None:
        c = np.asarray(kwargs["c"], dtype=float)
    elif xl is not None and xr is not None:
        c = np.where(xl == xr, 0, 2).astype(float)
    else:
        c = np.zeros(size)
    keep = np.isfinite(first) & np.isfinite(c) & np.isfinite(n)
    # A window that opens at zero is a failure found at the first look.
    from_zero = (c == 2) & (np.asarray(xl) <= 0) if xl is not None else np.zeros(size, dtype=bool)

    def count(mask):
        return int(round(float(n[keep & mask].sum())))

    out = {"failed": count(c == 0), "running": count(c == 1), "left": count((c == -1) | from_zero),
           "interval": count((c == 2) & ~from_zero), "total": count(np.ones(size, dtype=bool))}
    both = x_and_range_rows(df, mapping)
    if both:
        out["x_and_range_rows"] = both
    if window:
        out["tr_problem"] = window
    return out


def reading_notes(df: pd.DataFrame, mapping: dict) -> list[str]:
    """Where a reading of the rows rests on a guess, in plain words, so the
    Data step can say so before the fit: today, inspection data with no status
    column whose two times are the same on some rows (an exact failure time,
    or a unit that was still running?)."""
    mapping = {k: v for k, v in (mapping or {}).items() if v}
    if not (mapping.get("xl") and mapping.get("xr")) or mapping.get("c"):
        return []
    if mapping.get("x"):
        # Exact values beside ranges: a range row with the same time twice
        # is the guess; the exact rows are exact anyway.
        x = pd.to_numeric(df[mapping["x"]], errors="coerce").to_numpy(dtype=float)
        df = df.loc[np.isnan(x)]
    xl = pd.to_numeric(df[mapping["xl"]], errors="coerce").to_numpy(dtype=float)
    xr = pd.to_numeric(df[mapping["xr"]], errors="coerce").to_numpy(dtype=float)
    same = int(np.sum(xl == xr))
    if not same or same == len(xl):
        return []
    return [
        f"{same} row{'s have' if same != 1 else ' has'} the same earliest and latest value, so "
        f"{'they are' if same != 1 else 'it is'} read as a failure at exactly that value. If "
        f"{'those units were' if same != 1 else 'that unit was'} still running, pick the status column that "
        f"says so, or leave '{mapping['xr']}' blank on {'those rows' if same != 1 else 'that row'}."
    ]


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
    MLE, using a per-parameter *relative* step so large magnitudes don't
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
        pass


def failure_positions_mask(model, n_points: int, plot_data: dict | None = None):
    """Mask over ``get_plot_data()``'s ``x_``/``F`` keeping only the failures.

    On probability paper only failures are plotted; censored units adjust the
    failures' plotting positions but are not points themselves. SurPyval returns
    a position for every observation, giving each censored one the *previous
    failure's* F — which would draw a duplicated, misleading point (and pull the
    apparent fit away from the line). Filter them out.

    With ``plot_data`` (what ``get_plot_data()`` returned), SurPyval's own
    ``failed`` mask is used: the rows its ``plot()`` draws. That is the only
    right answer for inspection data, whose Turnbull positions are interval
    ends, not rows with ``c == 0``: by the flags alone an all-interval data set
    plotted no points at all.
    """
    failed = plot_data.get("failed") if isinstance(plot_data, dict) else None
    if failed is not None:
        failed = np.asarray(failed, dtype=bool).ravel()
        if failed.size == n_points:
            return failed
    data = getattr(model, "data", None)
    c = None
    if isinstance(data, dict):
        c = data.get("c")
    elif data is not None:
        c = getattr(data, "c", None)
    if c is None:
        return np.ones(n_points, dtype=bool)
    c = np.asarray(c).ravel()
    if c.size != n_points:  # counts/aggregation changed the length — don't guess
        return np.ones(n_points, dtype=bool)
    return c == 0


def _expo_weibull_paper_y(p: np.ndarray, mu: float) -> np.ndarray:
    """The Exponentiated Weibull's probability-paper y, ``log(-log(1 - p**(1/mu)))``,
    computed in log space. SurPyval's ``mpp_y_transform`` raises ``p`` to
    ``1/mu`` directly, which underflows to 0 — and the point to −inf — for the
    very small ``mu`` a fit to near-uniform data can reach (SurPyval 0.21's MLE
    finds such corners where 0.20 stopped short). Identical where that is
    finite: with ``a = log(p)/mu``, ``p**(1/mu) = exp(a)`` and, once ``exp(a)``
    underflows, ``log(-log1p(-exp(a))) → a``."""
    a = np.log(p) / float(mu)
    with np.errstate(divide="ignore", over="ignore", invalid="ignore"):
        y = np.log(-np.log1p(-np.exp(a)))
    return np.where(np.isfinite(y), y, a)


def _empirical_points(model, data: dict, keep, heuristic: str) -> dict | None:
    """The failures on the time scale, for the model page's checks: each
    failure's time, the data's own estimate of the fraction failed by then
    (the plotting position, from ``heuristic``) and the model's. The fitted
    curve drawn over the data, and the P-P plot, read these. None when they
    can't be had (they are a check, never a reason for a fit to fail)."""
    try:
        gamma = float(data.get("gamma") or 0.0)
        x = np.asarray(data["x_"], dtype=float)[keep] + gamma
        F = np.asarray(data["F"], dtype=float)[keep]
        with np.errstate(all="ignore"):
            model_F = np.asarray(model.ff(x), dtype=float)
        ok = np.isfinite(x) & np.isfinite(F) & np.isfinite(model_F)
        if not ok.any():
            return None
        return {
            "x": x[ok].tolist(), "F": F[ok].tolist(), "model_F": model_F[ok].tolist(),
            "method": heuristic,
        }
    except Exception:  # noqa: BLE001 - a check, never a reason to fail the fit
        return None


def _shape_plot(model, dist, heuristic: str = "Nelson-Aalen", paper_params=None) -> dict:
    """Shape SurPyval's plot data into Plotly-ready (already-linearised) arrays.

    Both axes are transformed with the distribution's own probability-paper
    functions, so the frontend draws on plain linear axes.

    ``paper_params`` overrides the parameters handed to those transforms. It
    exists for mixtures, whose ``params`` is a 2-D (components x parameters)
    array — unpacking that gives a transform a whole row where it expects a
    scalar (Gamma reads ``params[0]`` as its shape). The paper is only a choice
    of axes, so one component's parameters define it perfectly well.
    """
    try:  # the band at the 90% rule (a mixture's plot data takes no level and has no band)
        data = model.get_plot_data(heuristic=heuristic, alpha_ci=levels.ALPHA)
    except TypeError:
        data = model.get_plot_data(heuristic=heuristic)
    params = model.params if paper_params is None else paper_params

    def ty(p):
        p = np.clip(np.asarray(p, dtype=float), _EPS, 1 - _EPS)
        if dist is ExpoWeibull:
            return _expo_weibull_paper_y(p, params[-1])
        return dist.mpp_y_transform(p, *params)

    def tx(x):
        return dist.mpp_x_transform(np.asarray(x, dtype=float))

    scatter_x = tx(data["x_"])
    scatter_y = ty(data["F"])
    keep = failure_positions_mask(model, scatter_x.size, data)
    scatter_x, scatter_y = scatter_x[keep], scatter_y[keep]

    line_x = tx(data["x_model"])
    line_y = ty(data["cdf"])

    # A mixture fit has no covariance matrix, so SurPyval returns no bounds
    # column pair — draw the fit without a confidence band rather than failing.
    bounds = np.asarray(data.get("cbs"), dtype=float) if data.get("cbs") is not None else None
    has_bounds = bounds is not None and bounds.ndim == 2 and bounds.shape[1] >= 2
    lower = ty(bounds[:, 0]) if has_bounds else None
    upper = ty(bounds[:, 1]) if has_bounds else None

    x_ticks = tx(data["x_ticks"])
    y_ticks = ty(np.asarray(data["y_ticks"], dtype=float))

    x_range = [
        float(tx(np.array([data["x_scale_min"]]))[0]),
        float(tx(np.array([data["x_scale_max"]]))[0]),
    ]
    y_range = [
        float(ty(np.array([data["y_scale_min"]]))[0]),
        float(ty(np.array([data["y_scale_max"]]))[0]),
    ]

    return {
        "scatter": {"x": scatter_x.tolist(), "y": scatter_y.tolist()},
        "empirical": _empirical_points(model, data, keep, heuristic),
        "line": {"x": line_x.tolist(), "y": line_y.tolist()},
        "bounds": None if not has_bounds else {
            "x": line_x.tolist(),
            "lower": lower.tolist(),
            "upper": upper.tolist(),
            "level": levels.LEVEL,  # two-sided
        },
        "x_range": x_range,
        "y_range": y_range,
        "x_ticks": {"vals": x_ticks.tolist(), "labels": list(data["x_ticks_labels"])},
        "y_ticks": {
            "vals": y_ticks.tolist(),
            "labels": list(data["y_ticks_labels"]),
        },
    }


def covariate_units_from_form(text: Optional[str]) -> Optional[dict]:
    """The optional ``covariate_units`` form field (#265): a JSON object,
    ``{"temp_C": "°C"}``; blank gives None."""
    if not text or not str(text).strip():
        return None
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        raise FitError('covariate_units must be a JSON object, e.g. {"temp_C": "°C"}.')
    if not isinstance(value, dict):
        raise FitError('covariate_units must be a JSON object, e.g. {"temp_C": "°C"}.')
    return value


def options_from_form(
    offset: Optional[str] = None,
    zi: Optional[str] = None,
    lfp: Optional[str] = None,
    fixed: Optional[str] = None,
    mixture: Optional[str] = None,
    mixture_distribution: Optional[str] = None,
    how: Optional[str] = None,
    c_invert: Optional[str] = None,
    include_mixtures: Optional[str] = None,
    c_map: Optional[str] = None,
    criterion: Optional[str] = None,
    frailty_family: Optional[str] = None,
    u_col: Optional[str] = None,
    item_lives: Optional[str] = None,
    x2_unit: Optional[str] = None,
    heuristic: Optional[str] = None,
    rr: Optional[str] = None,
    correlated: Optional[str] = None,
) -> Optional[dict]:
    """Build an options dict from HTML-form string fields (both fit routers).
    ``c_map`` is a JSON object of status words to censor codes; ``x2_unit`` the
    second clock's unit of a fit on two clocks ("cycles"); ``correlated`` a JSON
    object of a correlated-lives fit's other lives, their distributions and the
    copula (``correlated_lives.clean_options``)."""

    def truthy(v):
        return str(v or "").strip().lower() in {"1", "true", "yes", "on"}

    opts = {"offset": truthy(offset), "zi": truthy(zi), "lfp": truthy(lfp)}
    if truthy(c_invert):
        opts[CENSOR_INVERT_KEY] = True
    if c_map and str(c_map).strip():
        try:
            value = json.loads(c_map)
        except json.JSONDecodeError:
            value = None
        if not isinstance(value, dict) or not value:
            raise FitError('c_map must be a JSON object, e.g. {"Failed": 0, "Running": 1}.')
        opts[CENSOR_MAP_KEY] = value
    if fixed and str(fixed).strip():
        try:
            opts["fixed"] = json.loads(fixed)
        except json.JSONDecodeError:
            raise FitError('fixed must be valid JSON, e.g. {"beta": 2}.')
    if mixture and str(mixture).strip():
        try:
            opts["mixture"] = int(str(mixture).strip())
        except ValueError:
            raise FitError("mixture must be a whole number of components.")
    if mixture_distribution and str(mixture_distribution).strip():
        opts["mixture_distribution"] = str(mixture_distribution).strip()
    if how and str(how).strip():
        opts["how"] = str(how).strip()
    if heuristic and str(heuristic).strip():
        opts["heuristic"] = str(heuristic).strip()
    if rr and str(rr).strip():
        opts["rr"] = str(rr).strip()
    if truthy(include_mixtures):
        opts["include_mixtures"] = True
    if criterion and str(criterion).strip():
        opts[CRITERION_KEY] = str(criterion).strip()
    if frailty_family and str(frailty_family).strip():
        opts[more_models.FAMILY_KEY] = str(frailty_family).strip()
    if u_col and str(u_col).strip():
        opts["u_col"] = str(u_col).strip()  # unit_column.UNIT_COLUMN_KEY
    if truthy(item_lives):
        opts[ITEM_LIVES_KEY] = True
    if x2_unit and str(x2_unit).strip():
        opts[two_clocks.UNIT_KEY] = two_clocks.clean_unit(x2_unit)
    if correlated and str(correlated).strip():
        try:
            value = json.loads(correlated)
        except json.JSONDecodeError:
            raise FitError('correlated must be a JSON object, e.g. {"lives": [{"x": "right_hours"}], '
                           '"copula": "best"}.')
        if not isinstance(value, dict):
            raise FitError("correlated must be a JSON object: lives, margins and copula.")
        opts[correlated_lives.KEY] = value
    return opts if any(opts.values()) else None


# ---------------------------------------------------------------------------
# Fit methods (SurPyval's ``how=``) and what each distribution / option allows.
#
# Every rule below is SurPyval's, read off ``_validate_fit_inputs`` and then
# confirmed by actually fitting each combination. They are DERIVED, not listed
# by hand: a hand-written capability table is exactly the kind of thing that
# drifts silently when the library moves.
# ---------------------------------------------------------------------------
FIT_METHODS = [
    {"id": "MLE", "name": "Maximum likelihood (MLE)",
     "hint": "The default. Uses all the information in the data, including censoring."},
    {"id": "MPP", "name": "Probability plot (MPP)",
     "hint": "A straight line through the plotting positions on probability paper — what a hand-drawn fit "
             "does. Choose the plotting position and the regression direction below."},
    {"id": "MPS", "name": "Maximum product spacing (MPS)",
     "hint": "Robust where MLE struggles, e.g. small samples or a threshold near the data."},
    {"id": "MSE", "name": "Mean square error (MSE)",
     "hint": "Least squares against the empirical estimate."},
    {"id": "MOM", "name": "Method of moments (MOM)",
     "hint": "Matches the distribution's moments to the sample's. No censoring or truncation."},
]
FIT_METHOD_IDS = [m["id"] for m in FIT_METHODS]
DEFAULT_FIT_METHOD = "MLE"

# A probability-plot (MPP) fit's plotting position (SurPyval's ``heuristic``) and which way the line is
# regressed (``rr``). The defaults are SurPyval's: Nelson-Aalen positions, y (probability) on x (time).
# Desktop Weibull tools usually use median ranks (Benard) and regress x on y; both are a choice here.
MPP_POSITIONS = [
    {"id": "Nelson-Aalen", "name": "Nelson-Aalen (default)",
     "hint": "From the cumulative hazard; handles suspensions directly."},
    {"id": "Median", "name": "Median ranks (Benard)",
     "hint": "(i − 0.3) / (n + 0.4), with Johnson's adjusted ranks for suspensions: the usual hand-plotted "
             "Weibull paper."},
    {"id": "Kaplan-Meier", "name": "Kaplan-Meier",
     "hint": "The product-limit estimate at each failure."},
    {"id": "Fleming-Harrington", "name": "Fleming-Harrington",
     "hint": "Nelson-Aalen with tied failures counted one at a time."},
    {"id": "Mean", "name": "Mean ranks (Herd-Johnson)", "hint": "i / (n + 1)."},
    {"id": "Blom", "name": "Blom", "hint": "(i − 0.375) / (n + 0.25)."},
    {"id": "Hazen", "name": "Hazen (midpoint)", "hint": "(i − 0.5) / n."},
    {"id": "Filliben", "name": "Filliben", "hint": "Filliben's order-statistic medians."},
]
MPP_POSITION_IDS = [m["id"] for m in MPP_POSITIONS]
DEFAULT_MPP_POSITION = "Nelson-Aalen"
MPP_DIRECTIONS = [
    {"id": "y", "name": "Probability on time (y on x, default)",
     "hint": "Minimises the vertical distances: the error is taken to be in the plotted probability."},
    {"id": "x", "name": "Time on probability (x on y)",
     "hint": "Minimises the horizontal distances: the error is taken to be in the time, as most desktop "
             "Weibull tools do."},
]
MPP_DIRECTION_IDS = [m["id"] for m in MPP_DIRECTIONS]
DEFAULT_MPP_DIRECTION = "y"


def mpp_words(options: Optional[dict]) -> Optional[str]:
    """'Median ranks (Benard), time on probability (x on y)' for an MPP fit's choices, or None."""
    options = options or {}
    if (options.get("how") or "").upper() != "MPP":
        return None
    pos = options.get("heuristic") or DEFAULT_MPP_POSITION
    rr = options.get("rr") or DEFAULT_MPP_DIRECTION
    pos_name = next(m["name"] for m in MPP_POSITIONS if m["id"] == pos).replace(" (default)", "")
    dir_name = next(m["name"] for m in MPP_DIRECTIONS if m["id"] == rr).replace(", default", "")
    return f"{pos_name} plotting positions, {dir_name[0].lower()}{dir_name[1:]}"


def _supports_offset(dist) -> bool:
    """SurPyval allows an offset only on a half-line ``[0, inf)`` support."""
    lo, hi = dist.support
    return lo == 0 and math.isinf(hi)


def _supports_zi(dist) -> bool:
    """Zero-inflation needs mass at exactly zero, so the support must start there."""
    return dist.support[0] == 0


def distribution_capabilities(dist_id: str) -> dict:
    """What a plain distribution supports, for the picker and for validation."""
    dist = DISTRIBUTIONS[dist_id]["dist"]
    return {
        "methods": [m for m in FIT_METHOD_IDS
                    if m != "MPP" or bool(getattr(dist, "supports_mpp", True))],
        "offsetable": _supports_offset(dist),
        "zi": _supports_zi(dist),
        "lfp": True,
    }


def methods_for_data(mapping: Optional[dict]) -> dict:
    """Methods the *data* rules out, keyed by method id -> why.

    MOM can't take censoring or truncation; MSE can't take truncation; MPS
    and MPP (without the Turnbull heuristic, which isn't offered) can't take
    interval bounds. Known from the column mapping alone, so the picker can
    grey them out rather than letting the fit fail.
    """
    mapping = mapping or {}
    interval = bool(mapping.get("xl") or mapping.get("xr"))
    censored = bool(mapping.get("c")) or interval
    truncated = bool(mapping.get("tl") or mapping.get("tr"))
    out = {}
    if censored:
        out["MOM"] = "Method of moments doesn't support censored data."
    if interval:
        out["MPS"] = "Maximum product spacing doesn't support interval-censored data."
        out["MPP"] = "Probability plotting doesn't support interval-censored data."
    if truncated:
        out["MOM"] = "Method of moments doesn't support truncation."
        out["MSE"] = "Mean square error doesn't support truncation."
    return out


# Pseudo-distribution id: fit every plain distribution and keep the lowest-AIC.
BEST_ID = "best"
# The same for count data (cycles, demands, shots): every discrete model, ranked the same way (#927).
DISCRETE_BEST_ID = "best_discrete"

# Best fit's score: AIC unless asked (SurPyval's fit_best metrics).
CRITERION_KEY = "criterion"
CRITERIA = {
    "aic": "AIC",
    "aic_c": "AICc (AIC corrected for few failures)",
    "bic": "BIC",
    "neg_ll": "Negative log-likelihood",
}
DEFAULT_CRITERION = "aic"


def clean_criterion(distribution: str, value) -> Optional[str]:
    """Best fit's ranking score, None for the default (AIC) or when not
    given. Refused where it doesn't apply."""
    if value in (None, ""):
        return None
    key = str(value).strip().lower().replace("-", "_").replace(" ", "_")
    key = {"aicc": "aic_c", "nll": "neg_ll", "negll": "neg_ll", "neg_log_likelihood": "neg_ll"}.get(key, key)
    if key not in CRITERIA:
        raise FitError(f"criterion must be one of: {', '.join(CRITERIA)}.")
    if distribution not in (BEST_ID, DISCRETE_BEST_ID):
        raise FitError("criterion chooses how Best fit ranks the distributions: choose Best fit "
                       "(distribution 'best', or 'best_discrete' for counts), or drop it.")
    return None if key == DEFAULT_CRITERION else key


def _normalize_mixture(value) -> int:
    """``mixture`` is the component count: absent/1 means an ordinary single fit."""
    if value in (None, "", False):
        return 0
    try:
        m = int(value)
    except (TypeError, ValueError):
        raise FitError("mixture must be a whole number of components.")
    if m <= 1:
        return 0
    if m > MIXTURE_MAX_COMPONENTS:
        raise FitError(
            f"At most {MIXTURE_MAX_COMPONENTS} mixture components — beyond that "
            "the components stop being identifiable from field data."
        )
    return m


def _clean_choice(value, allowed: list, what: str) -> Optional[str]:
    """``value`` matched (case and spaces aside) to one of ``allowed``, None when blank; FitError otherwise."""
    if value in (None, ""):
        return None
    key = str(value).strip().lower().replace(" ", "-").replace("_", "-")
    for a in allowed:
        if a.lower() == key:
            return a
    raise FitError(f"Unknown {what} '{value}'. Choose one of: {', '.join(allowed)}.")


def normalize_options(distribution: str, options: Optional[dict]) -> dict:
    """Validate/clean fit options (offset, zi, lfp, fixed) for a distribution.

    Raises :class:`FitError` on invalid combinations so both routers share the
    same messages.
    """
    opts = dict(options or {})
    out = {
        "offset": bool(opts.get("offset")),
        "zi": bool(opts.get("zi")),
        "lfp": bool(opts.get("lfp")),
        "fixed": opts.get("fixed") or None,
        "mixture": _normalize_mixture(opts.get("mixture")),
        "how": (opts.get("how") or "").strip().upper() or None,
        # Best fit only: let two-component mixtures compete (#236).
        "include_mixtures": bool(opts.get("include_mixtures")),
        # MPP only: the plotting position and the regression direction.
        "heuristic": _clean_choice(opts.get("heuristic"), MPP_POSITION_IDS, "plotting position"),
        "rr": _clean_choice(opts.get("rr"), MPP_DIRECTION_IDS, "regression direction"),
    }
    if out["heuristic"] or out["rr"]:
        if out["how"] != "MPP":
            raise FitError("The plotting position and regression direction apply to a probability-plot fit: "
                           "set the fit method to MPP, or drop them.")
        if distribution in (BEST_ID, MIXTURE_ID):
            raise FitError("The plotting position and regression direction apply to one distribution fitted by "
                           "probability plotting: choose a distribution, not Best fit or a mixture.")
    if out["heuristic"] == DEFAULT_MPP_POSITION:
        out["heuristic"] = None  # the default carries no information; keep specs clean
    if out["rr"] == DEFAULT_MPP_DIRECTION:
        out["rr"] = None
    # Shared-frailty models: the frailty's own distribution (gamma or log-normal).
    family = more_models.clean_family(distribution, opts.get(more_models.FAMILY_KEY))
    # Best fit only: the score the candidates are ranked by.
    criterion = clean_criterion(distribution, opts.get(CRITERION_KEY))
    if family:
        extra = {more_models.FAMILY_KEY: family}
        if any([out["offset"], out["zi"], out["lfp"], out["fixed"], out["how"], out["include_mixtures"],
                out["mixture"], out["heuristic"], out["rr"]]):
            raise FitError("Fit options (offset/zi/lfp/fixed/method) apply to plain distributions only, "
                           "not regression models.")
        return extra
    if criterion:
        out[CRITERION_KEY] = criterion
    if out["include_mixtures"] and distribution != BEST_ID:
        raise FitError(
            "Two-mode mixtures compete only in Best fit — choose Best fit, or the Mixture "
            "model to fit one on purpose."
        )
    if out["how"] == DEFAULT_FIT_METHOD:
        out["how"] = None  # the default carries no information; keep specs clean
    if out["how"] and out["how"] not in FIT_METHOD_IDS:
        raise FitError(
            f"Unknown fit method '{out['how']}'. Choose one of: "
            f"{', '.join(FIT_METHOD_IDS)}."
        )
    if distribution == MIXTURE_ID:
        # SurPyval's MixtureModel.fit takes the data arguments only — there is
        # nowhere to put an offset, a cure fraction or a fixed parameter, so
        # refuse the combination rather than silently dropping it.
        clashes = [k for k in ("offset", "zi", "lfp", "fixed") if out[k]]
        if clashes:
            raise FitError(
                "A mixture can't be combined with "
                f"{', '.join(sorted(clashes))} — fit those on a single distribution."
            )
        if out["how"]:
            raise FitError(
                "A mixture is always fitted by expectation-maximisation — the "
                "fit method can't be chosen for it."
            )
        base = mixture_base(opts)
        if base not in best_candidates():
            raise FitError(
                f"'{base}' can't be mixed. Choose one of: {', '.join(best_candidates())}."
            )
        return {"mixture": out["mixture"] or MIXTURE_DEFAULT_COMPONENTS,
                "mixture_distribution": base}
    if out["mixture"] or opts.get("mixture_distribution"):
        raise FitError(
            "Mixture settings only apply to the Mixture model — select it in the "
            "model list first."
        )
    if not any([out["offset"], out["zi"], out["lfp"], out["fixed"], out["how"],
                out["include_mixtures"], out["heuristic"], out["rr"]]):
        return {CRITERION_KEY: criterion} if criterion else {}
    if out["include_mixtures"]:
        # A mixture is fitted by maximum likelihood (EM) with none of these:
        # ranked beside fits that have them, it wouldn't be the same contest.
        clashes = [label for key, label in (
            ("offset", "an offset"), ("zi", "zero-inflation"), ("lfp", "a limited failure population"),
        ) if out[key]]
        if out["how"] and out["how"] != "MLE":
            clashes.append(f"the {out['how']} fit method")
        if clashes:
            raise FitError(
                "Two-mode mixtures are fitted by maximum likelihood with no offset, cure fraction or "
                f"zero-inflation, so they can't compete with {' or '.join(clashes)} — turn "
                f"{'that' if len(clashes) == 1 else 'those'} off, or the mixtures."
            )

    # SurPyval's cross-option rules, enforced here so the message is ours.
    if out["how"] and out["how"] != "MLE" and (out["lfp"] or out["zi"]):
        which = " and ".join(
            n for n, on in (("limited failure population", out["lfp"]),
                            ("zero-inflation", out["zi"])) if on)
        raise FitError(
            f"A model with {which} can only be fitted by maximum likelihood."
        )
    if out["how"] == "MPP" and out["fixed"]:
        raise FitError("Probability plotting (MPP) can't hold parameters fixed.")
    if distribution == BEST_ID:
        if out["fixed"]:
            raise FitError(
                "Fix parameters after choosing a specific distribution — "
                "'Best fit' compares models with different parameter sets."
            )
        # offset applies only to the offsetable candidates; handled per-fit.
        return {k: v for k, v in out.items() if v}
    entry = DISTRIBUTIONS.get(distribution)
    if entry is None:
        raise FitError(
            "Fit options (offset/zi/lfp/fixed) apply to plain distributions only, "
            "not regression models."
        )
    caps = distribution_capabilities(distribution)
    if out["how"] and out["how"] not in caps["methods"]:
        raise FitError(
            f"{entry['name']} can't be fitted by {out['how']}. Available: "
            f"{', '.join(caps['methods'])}."
        )
    if out["zi"] and not caps["zi"]:
        raise FitError(
            f"{entry['name']} can't be zero-inflated — zero-inflation needs a "
            "distribution whose support starts at 0."
        )
    if out["offset"] and not entry.get("offsetable"):
        raise FitError(
            f"{entry['name']} doesn't support an offset — its support is the "
            "whole real line, so a failure-free period isn't meaningful."
        )
    fixed = out["fixed"]
    if fixed is not None:
        if not isinstance(fixed, dict):
            raise FitError('fixed must be an object like {"beta": 2}.')
        names = set(getattr(entry["dist"], "parameter_names", []) or [])
        # Extras can be fixed too when their option is active.
        if out["offset"]:
            names.add("gamma")
        if out["lfp"]:
            names.add("p")
        if out["zi"]:
            names.add("f0")
        unknown = set(fixed) - names
        if unknown:
            raise FitError(
                f"Can't fix {', '.join(sorted(unknown))} — {entry['name']}'s "
                f"parameters are: {', '.join(sorted(names))}."
            )
        try:
            out["fixed"] = {k: float(v) for k, v in fixed.items()}
        except (TypeError, ValueError):
            raise FitError("Fixed parameter values must be numbers.")
    return {k: v for k, v in out.items() if v}


@hides_solver_names
def fit(
    distribution: str,
    df: pd.DataFrame,
    mapping: dict,
    covariates: Optional[list] = None,
    formula: Optional[str] = None,
    unit: Optional[str] = None,
    options: Optional[dict] = None,
    covariate_units: Optional[dict] = None,
) -> dict:
    """Fit ``distribution`` (plain or proportional hazards) and build the payload.

    If ``distribution`` is a regression model it is fit with covariate columns
    (``covariates``) or a ``formula``; otherwise the plain distribution path is
    used. ``unit`` is the (optional) unit of ``x`` carried through for display;
    ``covariate_units`` (optional, regression only) the unit of each covariate,
    ``{"temp_C": "°C"}``, shown with its calculator input and coefficient.
    ``options`` (plain distributions only) may hold ``offset``/``zi``/``lfp``
    booleans and a ``fixed`` mapping. ``options["c_invert"]`` applies to every
    model kind: it flips a 1 = failed censor column into the convention before
    anything (including the all-censored guard) looks at it, and
    ``options["c_map"]`` (``{"Failed": 0, "Running": 1}``) reads a status column
    of words the same way, in place of ``c_invert``. Any SurPyval
    error is wrapped in :class:`FitError`.
    """
    from backend import competing_risks  # local: it imports services that import this module

    # Failure modes (#177) don't combine with covariates that change over time
    # (#60) or with Cox PH's own options (#61): refuse rather than drop one.
    by_mode = competing_risks.is_competing_risks(distribution) or any(
        (mapping or {}).get(k) for k in competing_risks.EXTRA_KEYS)
    if by_mode and (mapping or {}).get("i"):
        raise FitError("Failure modes (competing risks) can't be fitted with covariates that change over time. "
                       "Drop the item column to fit by failure mode, or drop the failure-mode and group "
                       "columns to fit the covariates over time.")
    if by_mode and (options or {}).get(regression_diagnostics.COX_KEY):
        raise FitError("Tie methods, strata and clusters apply to a single Cox PH fit, not to failure modes. "
                       "Drop them to fit by failure mode, or drop the failure-mode and group columns.")
    if not competing_risks.is_competing_risks(distribution):
        # The failure-mode and group columns (#177) are read by competing risks only.
        mapping = competing_risks.plain_mapping(mapping)
    options = dict(options or {})
    # The text of cells read as no number ("n/a"), before the frame is copied (DSC-J06).
    na_text = df.attrs.get("na_text") or {}
    # A column giving each row's time unit (hrs / days): every time to ``unit`` first.
    from backend import unit_column  # local: it imports services that import this module

    u_col = options.pop(unit_column.UNIT_COLUMN_KEY, None)
    unit_conversion = None
    if u_col:
        try:
            df, unit_conversion = unit_column.convert(df, mapping, str(u_col), unit)
        except ValueError as exc:
            raise FitError(str(exc)) from exc
    c_invert = bool(options.pop(CENSOR_INVERT_KEY, False)) and bool(mapping.get("c"))
    c_map = options.pop(CENSOR_MAP_KEY, None) if mapping.get("c") else None
    options.pop(CENSOR_MAP_KEY, None)
    if not c_map and mapping.get("c") and not c_invert:
        # Status words with no map ("failed", "in service"): read as the dataset page reads them,
        # and kept with the fit's options so the result says how each was read (ANA-API-01).
        c_map = status_words_map(df, mapping["c"])
    if c_map:
        # The map already says which way round each value is.
        df = map_censor_column(df, mapping["c"], c_map)
        c_invert = False
    if c_invert:
        df = invert_censor_column(df, mapping["c"])
    # Rows that follow an item over time, read as one life per item.
    per_item = bool(options.pop(ITEM_LIVES_KEY, False))
    if per_item:
        df, mapping = item_lives(df, mapping)
    # An exact value on some rows and only a range on others: one xl/xr pair.
    x_and_range = x_and_range_rows(df, mapping)
    df, mapping = combine_exact_and_ranges(df, mapping)
    if mapping.get("x") and not (mapping.get("xl") or mapping.get("xr") or mapping.get("i") or per_item):
        # Every row with no number in the time column named, not the library's bare "Variable 'x'
        # cannot contain NaN values" (DSC-J06).
        refused = missing_times_message(time_row_problems(df, mapping["x"], na_text))
        if refused:
            raise FitError(refused)
    # Callers that send censor codes themselves (the API and MCP tools) keep
    # the strict reading: a row with two different times must be flagged 2.
    # The pages read "failed" beside two times as failed between them.
    if options.pop(STRICT_INTERVALS_KEY, False):
        _check_interval_flags(df, mapping)
    # Cox PH's tie method, strata and cluster columns (#61): regression only.
    cox_opts = options.pop(regression_diagnostics.COX_KEY, None)
    # #179: the Group by column is a frailty model's alone.
    mapping = more_models.check_group(distribution, mapping, covariates)
    # The second clock's unit ("cycles"): read by a fit on two clocks only.
    second_unit = options.pop(two_clocks.UNIT_KEY, None)
    if two_clocks.is_two_clock(distribution) or mapping.get(two_clocks.X2):
        # Two clocks (hours and starts, cycles, landings...): its own fit, and none of the options below.
        return _json_safe(_fit_two_clock(distribution, df, mapping, unit, options, covariates, formula,
                                         c_invert, c_map, second_unit))
    # Correlated lives (a copula): its own options (the other lives, their distributions, the copula).
    correlated = options.pop(correlated_lives.KEY, None)
    if correlated is not None and not correlated_lives.is_correlated(distribution):
        raise FitError("The other lives, their distributions and the copula apply to correlated_lives only.")
    if correlated_lives.is_correlated(distribution):
        leftover = [k for k, v in options.items() if v]
        if leftover or covariates or formula or cox_opts:
            raise FitError("Correlated lives take the lives' columns, their distributions and the copula only: "
                           "no covariates or other fit options.")
        try:
            result = correlated_lives.fit(df, mapping, correlated, unit, c_invert=c_invert, c_map=c_map)
        except correlated_lives.CorrelatedLivesError as exc:
            raise FitError(str(exc)) from exc
        result["unit"] = canonical_unit(unit)
        if c_invert:
            result["options"] = {**result["options"], CENSOR_INVERT_KEY: True}
        if c_map:
            result["options"] = {**result["options"], CENSOR_MAP_KEY: c_map}
        return _json_safe(result)
    options = normalize_options(distribution, options)
    if mapping.get("i"):
        # #60: an item column means covariates that change over time.
        from backend import tvc

        if cox_opts:
            raise FitError("Tie methods, strata and clusters aren't available with covariates that change over "
                           "time. Drop them, or fit without the item column.")
        result = tvc.fit(distribution, df, mapping, covariates, formula, covariate_units)
    elif distribution in REGRESSION_MODELS:
        result = _fit_regression(distribution, df, mapping, covariates, formula, covariate_units, cox_opts,
                                 frailty_family=options.get(more_models.FAMILY_KEY), unit=unit)
    elif cox_opts:
        raise FitError("Tie methods, strata and clusters apply to Cox PH only. Choose Cox PH, or drop them.")
    elif distribution == BEST_ID:
        result = _fit_best(df, mapping, options, unit=unit)
    elif distribution in NONPARAMETRIC:
        result = _fit_nonparametric(distribution, df, mapping, unit=unit)
    elif distribution in DISCRETE:
        result = _fit_discrete(distribution, df, mapping, unit=unit)
    elif distribution == DISCRETE_BEST_ID:
        result = _fit_discrete_best(df, mapping, options, unit=unit)
    elif distribution == MIXTURE_ID:
        result = _fit_mixture(mixture_base(options), df, mapping,
                              options.get("mixture") or MIXTURE_DEFAULT_COMPONENTS, unit=unit)
    elif distribution in DISTRIBUTIONS:
        result = _fit_distribution(distribution, df, mapping, options, unit=unit)
    elif competing_risks.is_competing_risks(distribution):
        # Life data by failure mode (#177).
        if formula:
            raise FitError("A regression by failure mode takes covariate columns, not a formula.")
        if options:
            raise FitError("Fit options apply to a single distribution, not to failure modes.")
        try:
            result = competing_risks.fit(distribution, df, mapping, covariates, unit)
        except competing_risks.CompetingRisksError as exc:
            raise FitError(str(exc)) from exc
    elif distribution in FLEXIBLE:
        result = more_models.fit_flexible(distribution, df, mapping)
    else:
        available = ", ".join([BEST_ID, *DISTRIBUTIONS, MIXTURE_ID, *DISCRETE, *NONPARAMETRIC, *REGRESSION_MODELS,
                               *FLEXIBLE, *competing_risks.CR_MODELS, correlated_lives.ID])
        raise FitError(f"Unknown model '{distribution}'. Available: {available}.")
    # The unit is the model's own (SurPyval's ``model.unit``), in the app's
    # spelling (#265: "hours", "hrs" → "Hours"). A path that made its model
    # without ``unit=`` gets it here, so every live (and saved) model has it.
    live = (_MODEL_STORE.get((result.get("functions") or {}).get("model_id")) or {}).get("model")
    stamp_unit(live, unit)
    result["unit"] = model_unit(live, unit)
    if result.get("kind") in ("distribution", "discrete", "regression") and param_intervals.note_for(
            result.get("params")):
        result["ci_note"] = param_intervals.CI_NOTE
    if result.get("kind") in ("distribution", "discrete", "regression"):
        result["ci_level"] = levels.LEVEL  # every interval 90% two-sided (param_intervals.at_level)
    if result.get("kind") == "distribution" and not result.get("no_finite_maximum"):
        # A constant rate: the exact chi-square interval on λ, not Wald (optimistic with few failures).
        exact = exact_exponential.life_data(live)
        if exact:
            for p in (result.get("params") or [])[:1]:  # its one parameter, the failure rate λ
                p["ci"] = exact_exponential.rate_interval(exact, 1 - levels.LEVEL)
            result["ci_note"] = exact_exponential.NOTE[exact["terminated"]]
            result["bounds_method"] = {"id": "chi_square", "terminated": exact["terminated"],
                                       "failures": exact["r"], "total_time": exact["T"],
                                       "text": exact_exponential.NOTE[exact["terminated"]]}
    if result.get("mixture_summary") and result["unit"]:
        result["mixture_summary"] = (mixture_summary(result, unit_in_text(result["unit"]))
                                     or result["mixture_summary"])
    if result.get("kind") in ("distribution", "nonparametric"):
        # B-lives and MTTF with their 90% lower bounds (#288); a
        # non-parametric estimate's mean life is restricted (#85).
        entry = _MODEL_STORE.get((result.get("functions") or {}).get("model_id"))
        life = life_bounds.life_for(entry and entry.get("model"), bool(result.get("no_finite_maximum")))
        if life:
            result["life"] = life
    if c_invert:
        # Persist alongside the other fit options so a saved model's spec
        # re-fits the data the same way round (see models_service._refit).
        result["options"] = {**(result.get("options") or {}), CENSOR_INVERT_KEY: True}
    if c_map:
        result["options"] = {**(result.get("options") or {}), CENSOR_MAP_KEY: c_map}
    if per_item:
        result["options"] = {**(result.get("options") or {}), ITEM_LIVES_KEY: True}
        result["item_lives"] = int(len(df))
    if unit_conversion:
        result["options"] = {**(result.get("options") or {}), unit_column.UNIT_COLUMN_KEY: unit_conversion["column"]}
        result["unit_conversion"] = unit_conversion
        if unit_conversion["note"]:
            result["warnings"] = [*(result.get("warnings") or []), unit_conversion["note"]]
    else:
        # A column says the rows are in different units, and nothing read it.
        ignored = unit_column.ignored_warning(df, mapping, unit)
        if ignored:
            result["warnings"] = [*(result.get("warnings") or []), ignored]
    if x_and_range:
        # Rows that gave x and a range both were left out (never reconciled).
        result["warnings"] = [*(result.get("warnings") or []), x_and_range["warning"]]
        result["x_and_range_rows"] = x_and_range
    # The data in words, "5 failed, 7 running" (#303), kept with a saved model.
    from backend.services import model_split  # local: services import this module

    if not mapping.get("i") and result.get("kind") in model_split.SPLIT_KINDS and "split" not in result:
        split = model_split.data_split(df, mapping)
        if split is not None:
            result["split"] = split
    if not mapping.get("i") and result.get("kind") in (*model_split.SPLIT_KINDS, "regression"):
        # Where the data sit in time: an answer before the first failure or past the
        # oldest unit says it is an extrapolation (the Calculator's note).
        span = model_split.data_range(df, mapping)
        if span is not None:
            result["data_range"] = span
    if result.get("kind") in model_split.SPLIT_KINDS:
        if (mapping.get("xl") or mapping.get("xr")) and "interval_censored" not in result:
            result["interval_censored"] = True
        late = late_entry(df, mapping)
        if late:
            # Said on the result: "20 units entered late (observed from ...): accounted for".
            result["late_entry"] = late
    # Confidence bounds and probability-paper transforms can produce non-finite
    # values at the extremes (e.g. a Weibull bound that maps to ±inf/NaN). These
    # are not valid JSON, so coerce them to null — Plotly renders them as gaps.
    return _json_safe(result)


def _fit_two_clock(distribution, df, mapping, unit, options, covariates, formula, c_invert, c_map,
                   second_unit=None) -> dict:
    """A life on two clocks (:mod:`backend.two_clocks`): SurPyval's equivalent-time-scale
    fit, kept live like any other fit so a saved model rehydrates from its ``to_dict``.
    ``second_unit``: the second clock's unit ("cycles"; from its column's name if blank)."""
    if not two_clocks.is_two_clock(distribution):
        raise FitError("A second clock column needs a model on two clocks: pick "
                       f"{', '.join(e['name'] for e in two_clocks.MODELS.values())}, or clear the second clock.")
    if not mapping.get(two_clocks.X2):
        raise FitError("A model on two clocks needs the second clock's column: give each unit's second measure "
                       "of use (starts, cycles, landings...) beside its first.")
    if covariates or formula:
        raise FitError("A model on two clocks takes no covariates.")
    stray = sorted(k for k, v in (options or {}).items() if v)
    if stray:
        raise FitError(f"A model on two clocks takes no fit options ({', '.join(stray)}).")
    try:
        model, result = two_clocks.fit(distribution, df, mapping, canonical_unit(unit), second_unit or "")
    except two_clocks.TwoClockError as exc:
        raise FitError(str(exc)) from None
    cache_id = _store_model(model, np.asarray(result["at_rate"]["curves"]["x"]
                                              if result.get("at_rate") else [0.0, 1.0], dtype=float), [])
    result["functions"] = {"model_id": cache_id}
    stamp_unit(model, unit)
    result["unit"] = model_unit(model, unit)
    # The second clock's unit rides in the options, so a saved model's refit keeps it.
    result["options"] = {two_clocks.UNIT_KEY: result["second_unit"]}
    if c_invert:
        result["options"][CENSOR_INVERT_KEY] = True
    if c_map:
        result["options"][CENSOR_MAP_KEY] = c_map
    return result


def late_entry(df: pd.DataFrame, mapping: dict) -> Optional[dict]:
    """Units that entered observation late (left truncation, the ``tl``
    column): ``{"column", "units"}`` (rows entering after 0, weighted by the
    count column), or None without a ``tl`` column."""
    col = (mapping or {}).get("tl")
    if not col or col not in df.columns:
        return None
    tl = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=float)
    n = np.ones_like(tl)
    if mapping.get("n") and mapping["n"] in df.columns:
        n = pd.to_numeric(df[mapping["n"]], errors="coerce").fillna(1).to_numpy(dtype=float)
    late = np.isfinite(tl) & (tl > 0)
    return {"column": str(col), "units": int(round(float(n[late].sum())))}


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
) -> dict:
    """Build a result payload from parameters alone (no data).

    Used by model import when only the fitted parameters are supplied: there
    are no observations, so there's no probability plot or goodness-of-fit —
    but the reliability functions and life metrics are fully available.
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


# Best fit's mixture candidates (#236): two components of each, opt-in.
BEST_MIXTURE_BASES = ("weibull", "lognormal")
BEST_MIXTURE_COMPONENTS = 2
MIXTURE_CRITERION = "bic"  # decides only whether the best mixture beats the best single


def _criteria(gof: list) -> dict:
    """``{aic, aic_c, bic, neg_ll}`` from a goodness-of-fit list (finite ones
    only); ``neg_ll`` is the negative of the log-likelihood."""
    out = {g["id"]: float(g["value"]) for g in gof
           if g["id"] in ("aic", "aic_c", "bic") and math.isfinite(float(g["value"]))}
    ll = next((float(g["value"]) for g in gof if g["id"] == "log_likelihood"), None)
    if ll is not None and math.isfinite(ll):
        out["neg_ll"] = -ll
    return out


# Failures below this: a distribution with three or more parameters is
# fitted to very little, and its win is likely to be noise.
FEW_FAILURES = 15
# AIC-type scores this close are a tie: the data can't tell them apart.
TIE_DELTA = 2.0


def _failure_count(kwargs: dict) -> int:
    """How many units failed in the fit's inputs (counts respected)."""
    c = kwargs.get("c")
    n = np.asarray(kwargs.get("n", 1), dtype=float)
    if c is None:
        x = np.atleast_1d(kwargs.get("x", []))
        return int(np.sum(np.broadcast_to(n, x.shape)))
    c = np.asarray(c, dtype=float)
    return int(np.sum(np.broadcast_to(n, c.shape)[c != 1]))


def best_fit_guidance(ranking: list, criterion: str, failures: int, singles_only: bool = True) -> list:
    """Plain-word cautions for Best fit's ranking: a tie, a flexible
    winner on few failures, and what the chosen score does not weigh."""
    notes = []
    label = CRITERIA[criterion].split(" (")[0]
    if not ranking:
        return notes
    best = ranking[0]
    if criterion == "neg_ll":
        notes.append("The negative log-likelihood does not penalise extra parameters, so it favours the "
                     "distribution with the most freedom. Prefer AIC, AICc or BIC to choose between models.")
    near = [r for r in ranking[1:] if r.get(criterion) is not None
            and float(r[criterion]) - float(best[criterion]) < TIE_DELTA and r.get("k") is not None]
    if criterion != "neg_ll" and near:
        names = ", ".join(r["name"] for r in near[:3])
        fewer = [r for r in near if best.get("k") is not None and r["k"] < best["k"]]
        text = (f"{best['name']} and {names} are within {TIE_DELTA:g} {label} of each other: the data can't "
                "separate them.")
        text += (f" {fewer[0]['name']} has fewer parameters, so it is the safer choice."
                 if fewer else " Choose on what you know about the failure mechanism.")
        notes.append(text)
    if best.get("k") is not None and best["k"] >= 3 and failures < FEW_FAILURES:
        notes.append(f"{best['name']} has {best['k']} parameters and only {failures} "
                     f"failure{'s' if failures != 1 else ''} were observed. A flexible winner on this little "
                     "data may just be fitting noise: check it against a two-parameter distribution.")
    if criterion == "aic_c" and failures < 4:
        notes.append("AICc needs more failures than parameters to be defined; candidates it cannot score are "
                     "left out.")
    return notes


def _fit_best(df: pd.DataFrame, mapping: dict, options: Optional[dict] = None, *,
              unit: Optional[str] = None) -> dict:
    """Fit every plain distribution and return the full result for the
    lowest-AIC winner, with the ranking attached as ``selection``.

    The scoring pass is fits-only (no plots); the winner is then refit through
    the normal path so its payload is identical to a direct fit. Options apply
    per candidate where valid (offset only on offsetable distributions).

    With ``include_mixtures`` (#236), two-component Weibull and LogNormal
    mixtures compete too. The single distributions are ranked exactly as
    without them (by AIC); BIC decides only whether the best mixture beats
    the best single distribution — a mixture has more than twice the
    parameters, and AIC's penalty is too light to stop one fitting noise.
    A mixture that wins is listed first; otherwise the singles' ranking
    stands and the mixtures follow it. ``selection.decision`` says which
    criterion decided, in plain words too. A winning mixture's payload is
    the Mixture model's, built from the candidate fit itself.
    """
    options = dict(options or {})
    with_mixtures = bool(options.pop("include_mixtures", False))
    # The single distributions' ranking, mixtures or not (AIC unless asked).
    criterion = options.pop(CRITERION_KEY, None) or DEFAULT_CRITERION
    try:
        base_kwargs = build_fit_inputs(df, mapping)
    except Exception as exc:
        raise FitError(str(exc) or f"{type(exc).__name__}") from exc

    ranking = []
    failed = []
    support_msg = None  # rows every candidate refused (SurPyval 0.23)
    # The bounded distributions compete too when the data sit inside what they can describe (#926).
    extra, left_out = bounded_candidates(base_kwargs, options)
    candidates = {**best_candidates(), **extra}
    for dist_id, entry in candidates.items():
        kwargs = dict(base_kwargs)
        for key in ("zi", "lfp"):
            if options.get(key):
                kwargs[key] = True
        if options.get("offset") and entry.get("offsetable"):
            kwargs["offset"] = True
        if options.get("how"):
            # Every candidate by the one method chosen: an AIC ranks fits by the same method only, so
            # an MPS winner is never chosen from maximum-likelihood scores (or the other way round).
            if options["how"] == "MPP" and not getattr(entry["dist"], "supports_mpp", True):
                failed.append({"id": dist_id, "name": entry["name"],
                               "reason": f"can't be fitted by {options['how']}"})
                continue
            kwargs["how"] = options["how"]
        try:
            with collect_warnings() as caught:
                model = note_fit(entry["dist"].fit(**kwargs), kwargs.get("how"))
            reissue_deprecations(caught)
            scores = _criteria(_goodness_of_fit(model))
        except Exception as exc:
            # A distribution that won't fit this data is skipped — and listed.
            refused = outside_support_message(
                exc, kwargs.get("x"), kwargs.get("c"), entry["name"],
                getattr(entry["dist"], "support", (0.0, np.inf)), bool(kwargs.get("offset")))
            if refused and not support_msg:
                # The refusal shown when every candidate refuses: with the pointer to zero-inflation.
                support = getattr(entry["dist"], "support", (0.0, np.inf))
                support_msg = outside_support_message(
                    exc, kwargs.get("x"), kwargs.get("c"), entry["name"], support, bool(kwargs.get("offset")),
                    zero_inflated=bool(kwargs.get("zi")) if float(support[0]) == 0 else None)
            failed.append({"id": dist_id, "name": entry["name"],
                           "reason": refused or _short_reason(
                               client_message(exc).splitlines() or [type(exc).__name__])})
            continue
        no_max = no_maximum_notice(model, caught)
        if no_max:
            # Its numbers aren't estimates, so its AIC ranks nothing (#230).
            failed.append({"id": dist_id, "name": entry["name"],
                           "reason": no_maximum_reason(no_max)})
            continue
        if criterion not in scores:
            failed.append({"id": dist_id, "name": entry["name"],
                           "reason": f"no finite {criterion.upper()}"})
            continue
        # The Anderson-Darling statistic beside the AIC: how far the data sit from this candidate's curve
        # (the statistic only: its p-value is asked for separately, never inside a fit).
        ad = gof_test.statistic(model)
        ranking.append({"id": dist_id, "name": entry["name"], "k": _param_count(model, kwargs), **scores,
                        **({"ad": ad} if ad is not None else {})})

    mixtures = {}  # candidate id -> (base id, fitted SurPyval mixture)
    mixture_ranking = []
    bases = BEST_MIXTURE_BASES if with_mixtures else ()
    for base in bases:
        entry = DISTRIBUTIONS[base]
        cid = f"{MIXTURE_ID}:{base}"
        label = f"{entry['name']} mixture ({BEST_MIXTURE_COMPONENTS} components)"
        try:
            check_fittable(dict(base_kwargs), f"a {entry['name']} mixture")
            with ignore_warnings():
                raw = _fit_raw_mixture(entry["dist"], BEST_MIXTURE_COMPONENTS, dict(base_kwargs), unit=unit)
        except Exception as exc:  # noqa: BLE001 - skipped, and listed
            failed.append({"id": cid, "name": label, "reason": _short_reason(
                client_message(exc).splitlines() or [type(exc).__name__])})
            continue
        if getattr(raw, "maximum", "verified") != "verified":
            # As SurPyval's fit_best sets it aside: a likelihood with no
            # maximum, or a search that stopped short, ranks nothing.
            failed.append({"id": cid, "name": label,
                           "reason": "no finite maximum: a component collapsed onto a point"
                           if raw.maximum == NO_FINITE_MAXIMUM else
                           "its fit is not a verified maximum"})
            continue
        c = np.asarray(raw.data.c, dtype=float)
        nn = np.asarray(raw.data.n, dtype=float)
        fit = _MixtureFit(raw, n_obs=int(nn.sum()), log_likelihood=_mixture_log_likelihood(raw),
                          ic_n=ic_sample_size(c, nn))
        scores = _criteria(_goodness_of_fit(fit))
        if MIXTURE_CRITERION not in scores:
            failed.append({"id": cid, "name": label, "reason": f"no finite {MIXTURE_CRITERION.upper()}"})
            continue
        mixtures[cid] = (base, raw)
        mixture_ranking.append({"id": cid, "name": label, "mixture": BEST_MIXTURE_COMPONENTS,
                                "base_distribution_id": base, "k": _param_count(fit, {}), **scores})

    if not ranking and not mixture_ranking:
        if support_msg:
            raise FitError(support_msg)
        raise FitError("None of the distributions could be fit to this data.")
    ranking.sort(key=lambda r: r[criterion])
    mixture_ranking.sort(key=lambda r: r[MIXTURE_CRITERION])
    decision = mixture_decision(ranking, mixture_ranking) if with_mixtures else None
    if decision and decision["mixture_wins"]:
        ranking = [mixture_ranking[0], *ranking, *mixture_ranking[1:]]
    else:
        ranking = [*ranking, *mixture_ranking]

    winner = ranking[0]["id"]
    if winner in mixtures:
        base, raw = mixtures[winner]
        result = _fit_mixture(base, df, mapping, BEST_MIXTURE_COMPONENTS, raw=raw, unit=unit)
        summary = mixture_summary(result)
        if summary:
            result["mixture_summary"] = summary
    else:
        win_options = dict(options)
        if win_options.get("offset") and not DISTRIBUTIONS[winner].get("offsetable"):
            win_options.pop("offset")
        result = _fit_distribution(winner, df, mapping, win_options, unit=unit)
    # Each candidate's distance from the best on the chosen score (mixtures
    # are scored by BIC, but their rows carry every score).
    scored = [float(r[criterion]) for r in ranking if r.get(criterion) is not None]
    top = min(scored) if scored else None
    for row in ranking:
        row["delta"] = (float(row[criterion]) - float(top)
                        if top is not None and row.get(criterion) is not None else None)
    result["selection"] = {"criterion": criterion, "criterion_label": CRITERIA[criterion],
                           "candidates": ranking,
                           "guidance": best_fit_guidance(ranking, criterion, _failure_count(base_kwargs))}
    if with_mixtures:
        result["selection"].update({"include_mixtures": True, "mixture_criterion": MIXTURE_CRITERION,
                                    "decision": decision, "summary": decision["summary"]})
    if left_out:
        # Not fitted, by rule (their support or ends can't describe these data): said, not hidden.
        result["selection"]["left_out"] = left_out
    if failed:
        result["selection"]["failed"] = failed
        result["warnings"] = [
            *(result.get("warnings") or []),
            f"Only {len(ranking)} of the {len(candidates) + len(bases)} candidates could be fitted "
            f"(failed: {', '.join(f['name'] for f in failed)}), so the choice is among those only.",
        ]
    return result


def _param_count(model, kwargs: dict) -> Optional[int]:
    """How many parameters the fitted model has (offset, cure fraction
    and zero-inflation included): the count its AIC and BIC charge for.

    SurPyval keeps the offset (gamma), cure fraction (p) and zero-inflation
    (f0) outside ``params``, so ``params.size`` undercounts an offset fit by
    one; its ``k`` counts them. A Best-fit mixture's count includes its free
    weights (``_MixtureFit._k``)."""
    for attr in ("_k", "k"):
        try:
            k = getattr(model, attr, None)
        except Exception:  # noqa: BLE001
            k = None
        if isinstance(k, (int, np.integer)) and not isinstance(k, bool) and k > 0:
            return int(k)
    try:
        return int(np.atleast_1d(model.params).size)
    except Exception:  # noqa: BLE001 - a column the table can do without
        return None


def _ic(value: float) -> str:
    return f"{float(value):,.1f}"


def mixture_decision(singles: list, mixtures: list) -> dict:
    """Whether Best fit's best two-mode mixture beats its best single
    distribution (#236), on BIC only: ``{criterion, mixture_wins, mixture,
    single, margin, summary}``, ``margin`` the single's BIC less the
    mixture's (positive when the mixture wins). ``singles`` are ranked by
    AIC, ``mixtures`` by BIC, best first."""
    single = singles[0] if singles else None
    mix = mixtures[0] if mixtures else None
    out = {"criterion": MIXTURE_CRITERION, "mixture_wins": False,
           "mixture": mix["id"] if mix else None, "single": single["id"] if single else None, "margin": None}
    rule = ("The single distributions are ranked by AIC, as without mixtures; BIC decides only whether "
            "a mixture beats the best of them.")
    if mix is None:
        out["summary"] = ("No two-mode mixture could be fitted, so the single distributions are ranked by AIC "
                          "as usual.")
    elif single is None:
        out["mixture_wins"] = True
        out["summary"] = (f"No single distribution could be fitted, so the best two-mode mixture by BIC, "
                          f"the {mix['name']}, is kept.")
    elif MIXTURE_CRITERION not in single:
        out["summary"] = (f"The best single distribution, {single['name']}, has no finite BIC to compare a "
                          f"mixture with, so it is kept. {rule}")
    else:
        margin = float(single[MIXTURE_CRITERION]) - float(mix[MIXTURE_CRITERION])
        out["margin"] = margin
        out["mixture_wins"] = margin > 0
        if margin > 0:
            out["summary"] = (f"A two-mode mixture beats the best single distribution by {_ic(margin)} on BIC: "
                              f"the {mix['name']}, BIC {_ic(mix['bic'])}, against {single['name']}, "
                              f"BIC {_ic(single['bic'])}. {rule}")
        else:
            out["summary"] = (f"No two-mode mixture beats the best single distribution on BIC: "
                              f"{single['name']}, BIC {_ic(single['bic'])}, is ahead of the {mix['name']}, "
                              f"BIC {_ic(mix['bic'])}, by {_ic(-margin)}, so it is kept. {rule}")
    return out


def _num(value: float) -> str:
    """A number for a sentence: two or three significant figures."""
    v = float(value)
    if abs(v) >= 100:
        return f"{v:,.0f}"
    return f"{v:.2g}" if abs(v) < 1 else f"{v:.3g}"


def mixture_summary(result: dict, unit: Optional[str] = None) -> Optional[str]:
    """A two-component mixture in plain words (#236): what share fails early
    and how, and how the rest fail. For a Weibull mixture the shapes say
    whether each mode is early failures, random or wear-out; for any mixture
    each mode's median life is given."""
    if result.get("mixture") != 2:
        return None
    by = {p["name"]: float(p["value"]) for p in result.get("params") or []}
    base = result.get("base_distribution_id")
    unit = f" {unit}" if unit else ""
    try:
        dist = DISTRIBUTIONS[base]["dist"]
        names = list(getattr(dist, "parameter_names", []) or [])
        comps = []
        for j in (1, 2):
            values = [by[f"{name}{j}"] for name in names]
            median = float(np.ravel(dist.qf(0.5, *values))[0])
            comps.append({"w": by[f"weight{j}"], "values": dict(zip(names, values)), "median": median})
    except (KeyError, TypeError, ValueError, IndexError):
        return None
    early, late = sorted(comps, key=lambda comp: comp["median"])
    share = round(100 * early["w"])
    if base == "weibull":
        def mode(beta: float) -> str:
            if beta < 0.95:
                return "early failures"
            if beta <= 1.05:
                return "random failures"
            return "wear-out"
        b_early, b_late = early["values"]["beta"], late["values"]["beta"]
        text = (f"Two failure modes: about {share}% {mode(b_early)} with β ≈ {_num(b_early)} "
                f"(median life {_num(early['median'])}{unit}), the rest {mode(b_late)} with "
                f"β ≈ {_num(b_late)} (median {_num(late['median'])}{unit}).")
    else:
        text = (f"Two failure modes: about {share}% fail early (median life {_num(early['median'])}{unit}), "
                f"the rest later (median {_num(late['median'])}{unit}).")
    return (f"{text} If your records say which mode each failure was, split the data by failure mode "
            "and fit each mode on its own.")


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


# Mixtures beyond three components are rarely identifiable from field data —
# the extra weights soak up noise and the components stop meaning anything.
MIXTURE_MAX_COMPONENTS = 4
MIXTURE_DEFAULT_COMPONENTS = 2
MIXTURE_DEFAULT_DISTRIBUTION = "weibull"

# Pseudo-distribution id, like BEST_ID: one entry in the model list. Which
# distribution to mix and how many components are fit *options*, so the picker
# stays one line per concept instead of gaining a near-duplicate of every
# continuous distribution.
MIXTURE_ID = "mixture"


def mixture_base(options: Optional[dict]) -> str:
    """The distribution being mixed, defaulting to Weibull."""
    return (options or {}).get("mixture_distribution") or MIXTURE_DEFAULT_DISTRIBUTION


def _mixture_log_likelihood(model, x=None, c=None, n=None) -> float:
    """Observed-data log-likelihood of a fitted mixture.

    SurPyval's ``MixtureModel.loglike`` was the **EM objective**, not this — it
    is not comparable with a single distribution's log-likelihood, and using it
    for AIC makes a mixture look better than a single fit even on single-mode
    data. So we compute the real thing: each observation contributes the mixed
    density (exact), the mixed survival (right-censored), the mixed CDF
    (left-censored) or the mixed probability of its interval
    (interval-censored), and a truncated observation is conditioned on the
    mixed probability of its truncation window.

    SurPyval 0.23's ``MixtureModel.log_likelihood`` is this same quantity
    (#572); a test holds the two together on every kind of data, so Best fit
    can rank a mixture beside single distributions (#236). With ``x`` omitted
    the data are the ones the mixture was fitted to (with their truncation);
    given ``x`` (``c``, ``n``), the rows are exact / right / left-censored.
    """
    if x is None:
        data = model.data
        x = np.asarray(data.x, dtype=float)
        c = np.asarray(data.c, dtype=float)
        n = np.asarray(data.n, dtype=float)
        t = np.asarray(data.t, dtype=float)
    else:
        x = np.asarray(x, dtype=float)
        c = np.zeros(x.shape[0]) if c is None else np.asarray(c, dtype=float)
        n = np.ones(x.shape[0]) if n is None else np.asarray(n, dtype=float)
        t = None
    rows = x.shape[0]
    lead = x[:, 0] if x.ndim == 2 else x
    trail = x[:, -1] if x.ndim == 2 else x
    tl = np.full(rows, -np.inf) if t is None else t[:, 0]
    tr = np.full(rows, np.inf) if t is None else t[:, 1]
    # As SurPyval reads the rows (#310): a censored row with a finite
    # truncation bound on its censored side is the interval up to that bound.
    left_iv = (c == -1) & np.isfinite(tl)
    right_iv = (c == 1) & np.isfinite(tr)
    interval = (c == 2) | left_iv | right_iv
    lo = np.where(left_iv, tl, lead)
    hi = np.where(right_iv, tr, np.where(c == 2, trail, lead))
    truncated = np.isfinite(tl) | np.isfinite(tr)

    params = np.asarray(model.params, dtype=float).reshape(model.m, -1)
    weights = np.ravel(np.asarray(model.w, dtype=float))
    dist = model.dist

    def cdf_at(v, pj):  # F(v), with F(-inf) = 0 and F(inf) = 1
        finite = np.isfinite(v)
        inner = np.ravel(dist.ff(np.where(finite, v, 0.0), *pj))
        return np.where(finite, inner, np.where(v > 0, 1.0, 0.0))

    dens, surv, cdf, window, kept = (np.zeros(rows) for _ in range(5))
    with np.errstate(all="ignore"):
        for wj, pj in zip(weights, params):
            dens += wj * np.ravel(dist.df(lead, *pj))
            surv += wj * np.ravel(dist.sf(lead, *pj))
            cdf += wj * np.ravel(dist.ff(lead, *pj))
            if interval.any():
                window += wj * (cdf_at(hi, pj) - cdf_at(lo, pj))
            if truncated.any():
                kept += wj * (cdf_at(tr, pj) - cdf_at(tl, pj))
        floor = 1e-300
        like = np.where(interval, window,
                        np.where(c == 0, dens, np.where(c == 1, surv, cdf)))
        ll = np.log(np.clip(like, floor, None))
        if truncated.any():
            ll = ll - np.where(truncated, np.log(np.clip(kept, floor, None)), 0.0)
    total = float(np.sum(n * ll))
    return total if math.isfinite(total) else float("nan")


class _MixtureFit:
    """Gives SurPyval's ``MixtureModel`` the surface the payload builders expect.

    A ``MixtureModel`` has sf/ff/df/mean/get_plot_data but no ``hf`` (derived
    here as f/R), no ``qf`` (inverted numerically, so B-life still works), no
    ``aic``/``bic`` (computed from the real log-likelihood above) and no
    covariance — so parameters come back without confidence intervals, which is
    honest: the fit doesn't produce them.
    """

    def __init__(self, model, n_obs: int, log_likelihood: float, ic_n: float | None = None):
        self._model = model
        self.log_likelihood = log_likelihood
        self._n_obs = int(n_obs)
        # BIC's and AICc's sample size: the observed failures, as SurPyval
        # counts it for every model (ic_sample_size), so a mixture's BIC sits
        # on the same scale as a single distribution's in Best fit (#236).
        self._ic_n = float(n_obs) if ic_n is None else float(ic_n)
        # m components x per-component params, plus m-1 free weights.
        self._k = int(model.m) * int(np.asarray(model.params).reshape(model.m, -1).shape[1]) \
            + int(model.m) - 1

    def __getattr__(self, name):  # delegate everything not overridden
        return getattr(self._model, name)

    def hf(self, x):
        with np.errstate(all="ignore"):
            sf = np.asarray(self._model.sf(x), dtype=float)
            return np.asarray(self._model.df(x), dtype=float) / np.where(sf > 0, sf, np.nan)

    def qf(self, p):
        """Quantiles by bisection on the (monotone) mixed CDF."""
        p = np.atleast_1d(np.asarray(p, dtype=float))
        hi = np.full(p.shape, 1.0)
        with np.errstate(all="ignore"):
            for _ in range(200):  # grow until the CDF exceeds every target
                if np.all(np.ravel(self._model.ff(hi)) >= p) or np.all(hi > 1e12):
                    break
                hi = hi * 2.0
            lo = np.zeros_like(hi)
            for _ in range(100):
                mid = 0.5 * (lo + hi)
                too_low = np.ravel(self._model.ff(mid)) < p
                lo = np.where(too_low, mid, lo)
                hi = np.where(too_low, hi, mid)
        out = 0.5 * (lo + hi)
        return out if out.size > 1 else float(out[0])

    def aic(self) -> float:
        return 2 * self._k - 2 * self.log_likelihood

    def aic_c(self) -> float:
        return corrected_aic(self.aic(), self._k, self._ic_n)

    def bic(self) -> float:
        return self._k * math.log(max(self._ic_n, 1)) - 2 * self.log_likelihood


def _fit_raw_mixture(dist, m: int, kwargs: dict, unit: Optional[str] = None):
    """A SurPyval mixture of ``m`` copies of ``dist`` fitted to ``kwargs``, in ``unit``."""
    raw = MixtureModel(dist=dist, m=int(m))
    raw.fit(**kwargs, unit=surpyval_unit(unit))
    return note_fit(raw)


def _fit_mixture(distribution: str, df: pd.DataFrame, mapping: dict, m: int, raw=None, *,
                 unit: Optional[str] = None) -> dict:
    """Fit a mixture of ``m`` copies of a plain distribution — two or more
    failure modes muddled into one dataset, which on probability paper is the
    classic S-curve that no single distribution can follow.

    ``distribution`` is the base distribution id whose copies form the mixture.
    ``raw``, a SurPyval mixture already fitted to these data (Best fit's
    candidate), is used as it is rather than fitted again.
    """
    base = distribution
    entry = DISTRIBUTIONS[base]
    dist = entry["dist"]
    kwargs = {}
    try:
        kwargs = build_fit_inputs(df, mapping)
        check_fittable(kwargs, f"a {entry['name']} mixture")
        if raw is None:
            raw = _fit_raw_mixture(dist, m, kwargs, unit=unit)
        # MixtureModel exposes a SurpyvalData object (attribute access), unlike a
        # plain Parametric whose .data is a dict.
        x = np.asarray(raw.data.x, dtype=float)
        nn = np.asarray(raw.data.n, dtype=float) if getattr(raw.data, "n", None) is not None else None
        c = np.asarray(raw.data.c, dtype=float)
        model = _MixtureFit(raw, n_obs=int(np.sum(nn)) if nn is not None else x.shape[0],
                            log_likelihood=_mixture_log_likelihood(raw),
                            ic_n=ic_sample_size(c, nn if nn is not None else np.ones(c.shape[0])))
        # Draw on the paper of the first component — see _shape_plot.
        paper = np.asarray(raw.params, dtype=float).reshape(raw.m, -1)[0]
        # Inspection windows (interval or left censoring) and right truncation take Turnbull's
        # plotting positions, as a single fit's do; Nelson-Aalen refuses them.
        t = getattr(raw.data, "t", None)
        right_truncated = t is not None and np.any(np.isfinite(np.asarray(t, dtype=float)[..., -1]))
        heuristic = "Turnbull" if np.any((c == -1) | (c == 2)) or right_truncated else "Nelson-Aalen"
        plot = _shape_plot(model, dist, heuristic=heuristic, paper_params=paper)
        curves = _function_curves(model)
        gof = _goodness_of_fit(model)
    except FitError:
        raise
    except Exception as exc:
        raise FitError(_fit_failure_hint(exc, kwargs, f"a {entry['name']} mixture")) from exc

    base_names = list(getattr(dist, "parameter_names", []) or [])
    values = np.asarray(raw.params, dtype=float).reshape(raw.m, -1)
    weights = np.ravel(np.asarray(raw.w, dtype=float))
    params = []
    for j in range(raw.m):
        for k, name in enumerate(base_names or [f"p{k}" for k in range(values.shape[1])]):
            params.append({"name": f"{name}{j + 1}", "value": float(values[j][k])})
        params.append({"name": f"weight{j + 1}", "value": float(weights[j])})

    cache_id = _store_model(model, np.asarray(curves["x"], dtype=float), [])
    return {
        "distribution": f"{entry['name']} mixture ({raw.m} components)",
        "distribution_id": MIXTURE_ID,
        "base_distribution_id": base,
        "kind": "distribution",
        "mixture": int(raw.m),
        "params": params,
        "n": int(np.sum(nn)) if nn is not None else int(x.shape[0]),
        "plot": plot,
        "functions": {"meta": FUNCTIONS, "curves": curves, "model_id": cache_id},
        "gof": gof,
        # Echoed so the saved spec carries it — models.save_model persists
        # result["options"], and without this a saved mixture would silently
        # refit as a single distribution when reopened.
        "options": {"mixture": int(raw.m), "mixture_distribution": base},
    }


def _fit_distribution(
    distribution: str, df: pd.DataFrame, mapping: dict, options: Optional[dict] = None, *,
    unit: Optional[str] = None,
) -> dict:
    entry = DISTRIBUTIONS[distribution]
    dist = entry["dist"]
    options = options or {}

    try:
        kwargs = build_fit_inputs(df, mapping)
        check_fittable(kwargs, entry["name"])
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
            bool(options.get("offset")))) from exc

    param_names = (
        getattr(model, "parameter_names", None)
        or getattr(dist, "parameter_names", None)
        or [f"p{i}" for i in range(len(model.params))]
    )
    params = _params_with_uncertainty(model, param_names, param_intervals.bounds_of(dist))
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
    result["maximum"] = getattr(model, "maximum", None)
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
    notes = data_warnings(kwargs)
    below = below_zero_warning(model, dist, entry["name"], kwargs, unit)
    if below:
        notes = [*notes, below]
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


def _life_table(model, finite) -> dict:
    """``at_risk`` and ``failed`` beside a non-parametric estimate's times
    (Kaplan-Meier, Nelson-Aalen, Fleming-Harrington); {} for an estimator
    without them (Turnbull's are fractional and on intervals)."""
    try:
        r = np.asarray(model.r, dtype=float)[finite]
        d = np.asarray(model.d, dtype=float)[finite]
        if r.size != int(np.sum(finite)) or not (np.all(np.isfinite(r)) and np.all(np.isfinite(d))):
            return {}
        return {"at_risk": r.tolist(), "failed": d.tolist()}
    except Exception:  # noqa: BLE001
        return {}


def _life_metrics(model) -> dict:
    """Median / MTTF / B10 from any model exposing qf() and mean()."""
    def q(p):
        try:
            v = float(np.asarray(model.qf(p)).ravel()[0])
            return v if np.isfinite(v) else None
        except Exception:
            return None
    try:
        mttf = float(model.mean())
        mttf = mttf if np.isfinite(mttf) else None
    except Exception:
        mttf = None
    return {"median": q(0.5), "b10": q(0.1), "mttf": mttf}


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


def _randomness_verdict(distribution_id: str, params: list[dict]) -> dict | None:
    """Whether the fitted model is consistent with random (constant-rate)
    failures — the statistical evidence behind a run-to-failure decision.

    Weibull: read the shape parameter's 90% CI against 1. Exponential: random
    by construction (memoryless). Other distributions can't establish this and
    return no block.
    """
    if distribution_id == "exponential":
        return {"verdict": "random", "basis": "memoryless"}
    if distribution_id == "rayleigh":
        # A Weibull with β fixed at 2: wear-out by assumption.
        return {"verdict": "wear_out", "basis": "rayleigh"}
    if distribution_id != "weibull":
        return None

    beta = next((p for p in params if p["name"] == "beta"), None)
    if beta is None:
        return None
    block = {"basis": "beta_ci", "beta": beta["value"], "beta_ci": beta.get("ci")}
    ci = beta.get("ci")
    if not ci:
        block["verdict"] = "inconclusive"
    elif ci[0] <= 1.0 <= ci[1]:
        block["verdict"] = "random"
    elif ci[0] > 1.0:
        block["verdict"] = "wear_out"
    else:
        block["verdict"] = "infant_mortality"
    return block


def regression_inputs(
    distribution: str,
    df: pd.DataFrame,
    mapping: dict,
    covariates: Optional[list],
    formula: Optional[str],
    cox_opts: Optional[dict] = None,
    frailty_family: Optional[str] = None,
) -> dict:
    """What a regression fit hands SurPyval: ``{"fitter", "df", "mapping",
    "fit_kwargs", "cox_kwargs", "cox_opts", "interval"}`` — the fitter, the
    data frame as prepared (inspection rows read, text covariates as
    categories) and the ``fit_from_df`` keywords. Shared by the fit and by
    Download as Python, so the script makes the very same call. Raises
    :class:`FitError`."""
    entry = REGRESSION_MODELS[distribution]
    fitter = more_models.frailty_fitter(distribution, frailty_family) if entry.get("frailty") else entry["fitter"]
    mapping = {k: v for k, v in mapping.items() if v}
    try:
        cox_opts = regression_diagnostics.clean_cox_options(distribution, cox_opts, df.columns, covariates)
    except regression_diagnostics.CoxOptionError as exc:
        raise FitError(str(exc)) from exc

    # Only pass columns that were actually mapped — not every fitter (e.g. Cox)
    # accepts every optional column keyword. Inspection (interval-censored)
    # data maps ``xl``/``xr`` in place of ``x`` (#237): SurPyval 0.23's
    # ``fit_from_df`` takes them as ``xl_col``/``xr_col`` (#571), the same
    # model as ``fit`` with a two-column ``x``. Exact values on some rows and
    # ranges on others are read as one pair first.
    df, mapping = combine_exact_and_ranges(df, mapping)
    window = truncation_problem(df, mapping)
    if window:
        raise FitError(window["text"])
    interval = bool(mapping.get("xl") or mapping.get("xr"))
    if interval:
        if not (mapping.get("xl") and mapping.get("xr")) or mapping.get("x"):
            raise FitError("Map the failure time to x, or inspection data to both xl (the last inspection "
                           "it passed) and xr (the one that found it failed), not both.")
        if distribution == "cox_ph":
            raise FitError("Cox PH can't fit interval-censored (inspection) data: its partial likelihood "
                           "needs each failure's exact time. Choose a parametric regression model (e.g. "
                           "Weibull PH), which takes the intervals as they are.")
        # Blank bounds and a failed / still running status, read as a plain fit reads them.
        df, mapping = interval_frame(df, mapping)
        fit_kwargs = {"xl_col": mapping["xl"], "xr_col": mapping["xr"]}
    else:
        fit_kwargs = {"x_col": mapping.get("x")}
    for field, kw in (("c", "c_col"), ("n", "n_col"), ("tl", "tl_col"), ("tr", "tr_col")):
        if mapping.get(field):
            fit_kwargs[kw] = mapping[field]
    if formula:
        try:
            fit_kwargs["formula"] = check_formula(formula, df.columns)
        except FormulaRejected as exc:
            raise FitError(str(exc)) from exc
    elif covariates:
        # A ticked text column is a category: fit it as one.
        df, auto = covariates_as_formula(df, covariates)
        if auto:
            fit_kwargs["formula"] = check_formula(auto, df.columns)
        else:
            fit_kwargs["Z_cols"] = list(covariates)
    cox_kwargs = regression_diagnostics.cox_fit_kwargs(cox_opts)
    fit_kwargs = more_models.regression_fit_kwargs(distribution, mapping, fit_kwargs)

    return {"entry": entry, "fitter": fitter, "df": df, "mapping": mapping, "fit_kwargs": fit_kwargs,
            "cox_kwargs": cox_kwargs, "cox_opts": cox_opts, "interval": interval}


def _fit_regression(
    distribution: str,
    df: pd.DataFrame,
    mapping: dict,
    covariates: Optional[list],
    formula: Optional[str],
    covariate_units: Optional[dict] = None,
    cox_opts: Optional[dict] = None,
    frailty_family: Optional[str] = None,
    unit: Optional[str] = None,
) -> dict:
    inputs = regression_inputs(distribution, df, mapping, covariates, formula, cox_opts, frailty_family)
    entry, fitter, df, mapping = inputs["entry"], inputs["fitter"], inputs["df"], inputs["mapping"]
    fit_kwargs, cox_kwargs, cox_opts, interval = (inputs["fit_kwargs"], inputs["cox_kwargs"],
                                                  inputs["cox_opts"], inputs["interval"])

    try:
        with collect_warnings() as caught:
            model = note_fit(fitter.fit_from_df(df, **fit_kwargs, **cox_kwargs, unit=surpyval_unit(unit)))
        # A stratified Cox model reads its stratum from the covariate row.
        model = regression_diagnostics.stratify(model, cox_opts)
        reissue_deprecations(caught)
        gof = _goodness_of_fit(model)
    except Exception as exc:
        x_col, c_col = mapping.get("x") or mapping.get("xl"), mapping.get("c")
        msg = None
        if x_col in df.columns:
            base = getattr(fitter, "distribution", None)
            msg = outside_support_message(
                exc, pd.to_numeric(df[x_col], errors="coerce").to_numpy(dtype=float),
                pd.to_numeric(df[c_col], errors="coerce").to_numpy(dtype=float)
                if c_col in df.columns else None,
                entry["name"], getattr(base, "support", (0.0, np.inf)))
        raise FitError(msg or str(exc) or f"{type(exc).__name__}") from exc

    params_arr = np.asarray(model.params, dtype=float)
    k_dist = int(getattr(model, "k_dist", 0) or 0)

    # Standard errors (baseline params then coefficients) for 90% Wald intervals.
    # Unavailable for semi-parametric Cox / when the Hessian is singular.
    try:
        ses = np.asarray(model.standard_errors(), dtype=float).ravel()
        if ses.size != params_arr.size:
            ses = None
    except Exception:  # noqa: BLE001
        ses = None

    def _ci(i, bounds=(None, None)):
        if ses is None or not np.isfinite(ses[i]):
            return None
        # A positive baseline parameter's interval on the log scale (#265);
        # the coefficients are unbounded, so theirs is symmetric.
        return param_intervals.wald_interval(float(params_arr[i]), float(ses[i]), *bounds[:2])

    # Baseline distribution parameters (empty for semi-parametric Cox).
    base_dist = getattr(model, "distribution", None)
    base_names = getattr(base_dist, "parameter_names", None) or [
        f"p{i}" for i in range(k_dist)
    ]
    base_bounds = param_intervals.bounds_of(base_dist)
    def _se(i):
        return float(ses[i]) if ses is not None and np.isfinite(ses[i]) else None

    baseline = [
        {"name": name, "value": float(params_arr[i]), "se": _se(i),
         "ci": _ci(i, tuple(base_bounds.get(name) or (None, None)))}
        for i, name in enumerate(base_names)
    ]

    # Regression coefficients with a 90% CI. The ratio is a hazard ratio (PH,
    # exp(β)), a time ratio (AFT: what the life is multiplied by, exp(-β)) or
    # an odds ratio (PO: what the odds of having failed are multiplied by,
    # exp(-β)), with ``ratio_ci``; additive-hazards coefficients have no
    # natural ratio, so ``ratio``/``ratio_label`` are omitted for AH.
    # ``ratio_label`` in the payload tells the UI which; ``hazard_ratio`` is kept
    # for backward compatibility with saved models.
    effect = entry.get("effect", "hazard")
    ratio_label = _RATIO_LABELS.get(effect)  # None for additive hazards
    feature_names = getattr(model, "feature_names", None) or [
        f"b{i}" for i in range(len(params_arr) - k_dist)
    ]
    coefficients = []
    for j, name in enumerate(feature_names):
        value = float(params_arr[k_dist + j])
        coef = {"name": name, "value": value, "se": _se(k_dist + j), "ci": _ci(k_dist + j)}
        # The Wald test of "no effect" (β = 0), two-sided, from the same
        # standard error the interval uses.
        coef["p"] = wald_p(value, coef["se"])
        if ratio_label is not None:
            coef["ratio"], coef["ratio_ci"] = coefficient_ratio(effect, value, coef["ci"])
            coef["hazard_ratio"] = coef["ratio"]  # backward compat
        coefficients.append(coef)

    x_col = mapping.get("x") or mapping.get("xl")
    x_vals = (
        pd.to_numeric(df[x_col], errors="coerce").dropna().to_numpy()
        if x_col
        else np.array([])
    )
    n = int(x_vals.size)
    if interval:
        # The calculator's grid reaches the latest finite inspection bound.
        upper = pd.to_numeric(df[mapping["xr"]], errors="coerce").to_numpy(dtype=float)
        x_vals = np.concatenate([x_vals[np.isfinite(x_vals)], upper[np.isfinite(upper)]])

    # Build the calculator: derive the raw covariate input fields, a time grid,
    # and the function curves at the default covariate values. Stash the model
    # so the frontend can re-evaluate at other covariate values.
    raw_vars = _raw_covariates(model, covariates)
    fields = _covariate_fields(df, raw_vars)
    if cox_opts.get("strata"):
        # The stratum is a calculator input like a categorical covariate.
        raw_vars = [*raw_vars, cox_opts["strata"]]
        fields = [*fields, regression_diagnostics.strata_field(df, cox_opts["strata"])]
    units = clean_covariate_units(covariate_units, raw_vars)
    if units:
        # Optional units (#265): on each calculator input and on the
        # coefficient of a covariate entered as it is (per unit of it).
        fields = [{**f, "unit": units[f["name"]]} if f["name"] in units else f for f in fields]
        coefficients = [{**c, "covariate_unit": units[c["name"]]} if c["name"] in units else c
                        for c in coefficients]
    hi = float(x_vals.max()) * 1.2 if x_vals.size else 1.0
    grid = np.linspace(0.0, hi, 300)
    default_row = pd.DataFrame({f["name"]: [f["default"]] for f in fields})
    try:
        curves = _eval_functions(model, grid, default_row if fields else None)
    except Exception:
        curves = None
    model_id = _store_model(model, grid, fields)
    # Does the model's assumption hold? (#61) The Cox model the checks ran on
    # is kept for the residual plots.
    diagnostics, diag_model = regression_diagnostics.diagnose(
        model, df, mapping, fit_kwargs, distribution, entry.get("effect", "hazard"), cox_opts)
    _MODEL_STORE[model_id]["diag"] = diag_model
    group_test = None if interval or cox_opts.get("strata") or mapping.get("tl") or mapping.get("tr") \
        else regression_group_test(df, mapping, fields, unit)

    functions = None
    if curves is not None:
        functions = {
            "meta": FUNCTIONS,
            "curves": curves,
            "covariates": fields,
            "model_id": model_id,
        }

    no_max = no_maximum_notice(model, caught, list(feature_names), kind="regression")
    extra = {"no_finite_maximum": no_max} if no_max else {}
    if no_max:
        baseline, coefficients = without_intervals(baseline), without_intervals(coefficients)
    if distribution == "cox_ph" and gof:
        # SurPyval 0.23 gives Cox its maximised *partial* likelihood, with AIC
        # and BIC on it (R's logLik.coxph; #604). Those compare Cox models on
        # the same data only, never a Cox model with a parametric one: say so
        # on every number.
        partial = {"log_likelihood": "Log partial likelihood"}
        gof = [{**g, "label": partial.get(g["id"], f"{g['label']} (partial)"), "partial": True}
               for g in gof]
        extra["gof_note"] = (
            "A Cox model's log-likelihood, AIC and BIC are on its partial likelihood: compare them "
            "only with other Cox models on the same data, never with a parametric model's.")
    # #265: a regression model has no single median / B10 / MTTF — they
    # depend on the covariates. Say so, and give them at the covariate means
    # (the calculator's defaults), clearly labelled.
    extra["metrics_note"] = REGRESSION_METRICS_NOTE
    if not no_max:
        at_means = regression_metrics_at_defaults(model, fields)
        if at_means is not None:
            extra["at_covariate_means"] = at_means
    if units:
        extra["covariate_units"] = units
    if group_test:
        extra["group_test"] = group_test
    bases = base_levels(feature_names, fields)
    if bases:
        extra["base_levels"] = bases
    if cox_opts:
        extra["options"] = {regression_diagnostics.COX_KEY: cox_opts}
    if frailty_family:
        extra["options"] = {**extra.get("options", {}), more_models.FAMILY_KEY: frailty_family}
    return more_models.enrich_regression(distribution, model, {
        **extra,
        "maximum": getattr(model, "maximum", None),
        "distribution": entry["name"],
        "distribution_id": distribution,
        "kind": "regression",
        "effect": effect,
        "ratio_label": ratio_label,
        "params": baseline,
        "coefficients": coefficients,
        "n": n,
        **({"interval_censored": True} if interval else {}),
        "gof": gof,
        "functions": functions,
        # How good is this model? Harrell's C, Brier score, AUC (#176).
        "validation": validate_regression(model, df, mapping, raw_vars),
        "diagnostics": diagnostics,
    }, mapping)


def wald_p(value: Optional[float], se: Optional[float]) -> Optional[float]:
    """Two-sided p-value of the Wald test that a coefficient is 0."""
    if value is None or se is None or not (np.isfinite(value) and np.isfinite(se)) or se <= 0:
        return None
    return float(math.erfc(abs(value / se) / math.sqrt(2.0)))


def regression_group_test(df: pd.DataFrame, mapping: dict, fields: list, unit: Optional[str]) -> Optional[dict]:
    """Where a regression's only covariate splits the data into groups (a
    text column, or a 0/1 flag), the log-rank test of whether the groups'
    lives differ, with each group's median life from its own Kaplan-Meier
    curve: the answer to "are these groups really different?" that the
    hazard ratio alone doesn't give. Nothing is fitted; None where the test
    doesn't apply (several covariates, a measurement, or data it can't read)."""
    if len(fields) != 1:
        return None
    field = fields[0]
    if not (field.get("type") == "category" or field.get("flag")):
        return None
    from backend.services import compare_groups as cg

    column = field["name"]
    try:
        data = cg.prepare(df, time_column=mapping.get("x"), group_column=column,
                          censor_column=mapping.get("c"), count_column=mapping.get("n"))
        groups = cg._natural_order(data["group"].tolist())
        if not 2 <= len(groups) <= cg.MAX_GROUPS:
            return None
        out = cg.compare_groups(data, unit=unit, group_column=column)
    except Exception:  # noqa: BLE001 - no test rather than a wrong one
        return None
    test = out["logrank"]
    if not out.get("comparable", True):
        return None
    p = test["p_value"]
    name = cg._named(column)
    us = f" {unit_in_text(unit)}" if unit and unit.strip() else ""
    p_text = "p < 0.001" if p < 0.001 else f"p = {p:.2g}"
    rows = [{"group": g["group"], "units": g["units"], "failures": g["failures"], "median": g["median"]}
            for g in out["groups"]]
    significant = p < cg.ALPHA
    text = f"Log-rank test {p_text}."
    medians = [f"{name(r['group'])} {fmt_median(r['median'])}{us if r['median'] is not None else ''}" for r in rows]
    text += " Median life, from each group's own data: " + ", ".join(medians) + "."
    return {
        "column": column, "test": test["label"], "statistic": test["statistic"], "dof": test["dof"],
        "p_value": p, "alpha": cg.ALPHA, "significant": significant, "groups": rows, "text": text,
        "method": ("Log-rank test on the data (no model assumed); medians from each group's Kaplan-Meier "
                   "curve. Test level 0.05."),
    }


def fmt_median(v: Optional[float]) -> str:
    """A median life for a sentence; 'not reached' when fewer than half failed."""
    if v is None:
        return "not reached (fewer than half failed)"
    from backend.services.strategy import fmt_num

    return fmt_num(v)


def _raw_covariates(model, covariates: Optional[list]) -> list:
    """Names of the raw covariate columns the model was fit on."""
    spec = getattr(model, "_model_spec", None)
    required = getattr(spec, "required_variables", None)
    if required:
        return list(required)
    return list(covariates or [])


REGRESSION_METRICS_NOTE = (
    "Regression model: life metrics depend on the covariates; use analyse reliability_at with "
    "covariates, or the model's covariate means.")


def clean_covariate_units(units, names=None) -> dict:
    """``{covariate: unit}`` from an optional mapping (#265): units trimmed,
    blanks dropped and, when ``names`` is given, only the model's own
    covariates kept. Not a dict (or empty): {}."""
    from backend.units import clean_label_unit

    if not isinstance(units, dict):
        return {}
    keep = set(names) if names is not None else None
    out = {}
    for name, unit in units.items():
        name, unit = str(name).strip(), clean_label_unit(unit)
        if name and unit and (keep is None or name in keep):
            out[name] = unit
    return out


def _is_step_regression(model) -> bool:
    """A semi-parametric regression (Cox): a step-function baseline."""
    try:
        from surpyval.univariate.regression.semi_parametric_regression_model import (
            SemiParametricRegressionModel,
        )
    except ImportError:  # pragma: no cover - a SurPyval that moved it
        return type(model).__name__ == "SemiParametricRegressionModel" or more_models.is_step_model(model)
    return isinstance(model, SemiParametricRegressionModel) or more_models.is_step_model(model)


def regression_metrics_at_defaults(model, fields: list) -> Optional[dict]:
    """A parametric regression model's median, B10 and MTTF at the covariate
    row the calculator opens on (each numeric covariate at its training-data
    mean, a categorical one at its most common level), labelled with that
    row; None for a model without a quantile function or when they can't be
    computed. A Cox model is left out even where SurPyval gives it a ``qf``:
    its curve is a step function that often stops short of 0, so a B10 would
    be an event time and the mean has no tail to integrate."""
    qf = getattr(model, "qf", None)
    if not callable(qf) or _is_step_regression(model):
        return None
    Z = pd.DataFrame({f["name"]: [f["default"]] for f in fields}) if fields else None
    try:
        with np.errstate(all="ignore"), ignore_warnings():
            q = np.asarray(qf(np.array([0.5, 0.1, 1e-6, 1.0 - 1e-9]), Z), dtype=float).ravel()
            median, b10, lo, hi = (float(v) for v in q[:4])
            mttf = None
            if np.isfinite(lo) and np.isfinite(hi) and 0 < lo < hi:
                # The mean life, ∫ S(t) dt, on a geometric grid to where
                # S ≈ 1e-9 (fine near 0 and over a long tail alike).
                t = np.concatenate([[0.0], np.geomspace(lo, hi, 4000)])
                s = np.asarray(model.sf(t, Z), dtype=float).ravel()
                if s.size == t.size and np.all(np.isfinite(s)):
                    mttf = float(np.trapezoid(s, t)) if hasattr(np, "trapezoid") else float(np.trapz(s, t))
    except Exception:  # noqa: BLE001 - a convenience: absent rather than wrong
        return None

    def _ok(v):
        return v if v is not None and np.isfinite(v) and v >= 0 else None

    return {
        "median": _ok(median), "b10": _ok(b10), "mttf": _ok(mttf),
        "covariates": [{"name": f["name"], "value": f["default"],
                        "basis": "mean" if f.get("type") == "number" else "most common level",
                        **({"unit": f["unit"]} if f.get("unit") else {})} for f in fields],
        "label": "At the training data's covariate means (a categorical covariate at its most common level).",
    }


def _covariate_fields(df: pd.DataFrame, raw_vars) -> list:
    """Describe each covariate input for the calculator (type + default)."""
    raw = set(raw_vars)
    fields = []
    for col in df.columns:  # df order for stable presentation
        if col not in raw:
            continue
        series = df[col]
        if pd.api.types.is_numeric_dtype(series):
            nums = pd.to_numeric(series, errors="coerce").dropna()
            mean = nums.mean()
            field = {
                "name": str(col),
                "type": "number",
                "default": round(float(mean), 4) if pd.notna(mean) else 0.0,
            }
            if len(nums):
                # The data's range, so an effect can be read over it, not
                # only per +1; a yes/no (0/1) column is a flag.
                field["min"] = float(nums.min())
                field["max"] = float(nums.max())
                if set(nums.unique().tolist()) <= {0, 1}:
                    field["flag"] = True
            fields.append(field)
        else:
            values = series.dropna().astype(str)
            options = sorted(values.unique().tolist())
            mode = values.mode()
            default = str(mode.iloc[0]) if len(mode) else (options[0] if options else "")
            fields.append(
                {
                    "name": str(col),
                    "type": "category",
                    "options": options,
                    "default": default,
                }
            )
    return fields


def _custom_grid(grid, x_min=None, x_max=None) -> np.ndarray:
    """A grid over ``[x_min, x_max]`` at the stored grid's resolution, so the
    calculator can recompute the curves out to (or in to) a chosen x-axis limit.
    A ``None`` bound keeps the stored grid's end; an invalid range is ignored."""
    g = np.asarray(grid, dtype=float)
    if x_min is None and x_max is None:
        return g
    lo = float(x_min) if x_min is not None else float(g[0])
    hi = float(x_max) if x_max is not None else float(g[-1])
    if not (np.isfinite(lo) and np.isfinite(hi)) or hi <= lo:
        return g
    n = int(g.size) if g.size >= 2 else 300
    return np.linspace(lo, hi, n)


#: The most points ``at`` may ask for in one call (the calculator asks for one
#: or two: the time, and the age survived to).
MAX_AT_POINTS = 50


def _points_at(at) -> np.ndarray:
    """The exact times ``at`` (a number or a list) as an array, checked: the
    calculator's answer at the time typed, not read off the plotted grid."""
    values = at if isinstance(at, (list, tuple)) else [at]
    if not values or len(values) > MAX_AT_POINTS:
        raise FitError(f"Ask for between 1 and {MAX_AT_POINTS} times at once.")
    try:
        pts = np.asarray([float(v) for v in values], dtype=float)
    except (TypeError, ValueError):
        raise FitError("Each time must be a number.") from None
    if not np.isfinite(pts).all():
        raise FitError("Each time must be a finite number.")
    return pts


def evaluate(model_id: str, values: dict, x_min=None, x_max=None, *, owner: str | None = None, at=None) -> dict:
    """Re-evaluate the reliability functions at given covariate ``values``,
    optionally over a custom ``[x_min, x_max]`` grid — or, with ``at``, at
    exactly those times (the calculator's answer; the grid is only drawn).
    ``owner`` restricts the lookup to a model bound to that account (see
    :func:`bind_owner`)."""
    entry = _entry_for(model_id, owner)
    model, fields = entry["model"], entry["fields"]
    grid = _points_at(at) if at is not None else _custom_grid(entry["grid"], x_min, x_max)

    row = {}
    for f in fields:
        value = values.get(f["name"], f["default"])
        if f["type"] == "number":
            try:
                value = float(value)
            except (TypeError, ValueError):
                value = float(f["default"])
        else:
            value = str(value)
        row[f["name"]] = [value]

    df_row = pd.DataFrame(row) if row else None
    try:
        curves = _eval_functions(model, grid, df_row)
    except Exception as exc:
        raise FitError(str(exc) or f"{type(exc).__name__}") from exc
    return {"curves": curves}


# Reliability functions confidence bounds can be computed on, and the bound
# types SurPyval's ``cb`` accepts.
_CB_FUNCTIONS = {"sf", "ff", "hf", "Hf", "df"}
_CB_BOUNDS = {"two-sided", "lower", "upper"}


def confidence_bounds(
    model_id: str,
    on: str = "sf",
    alpha_ci: float = levels.ALPHA,
    bound: str = "two-sided",
    x_min=None,
    x_max=None,
    *,
    owner: str | None = None,
    values: Optional[dict] = None,
    at=None,
) -> dict:
    """Confidence bounds of a fitted model's ``on`` function over its grid,
    or with ``at`` at exactly those times (the calculator's answer).

    Wraps SurPyval's ``model.cb`` — configurable significance ``alpha_ci`` and
    ``bound`` (two-sided / lower / upper). Available for plain, discrete and
    non-parametric models, and for parametric regression models at the
    covariate ``values`` (#54; the fit's defaults for any left out); Cox PH
    has none. Two-sided returns both arrays; a one-sided bound returns just
    the relevant side (the other is ``None``).
    """
    if on not in _CB_FUNCTIONS:
        raise FitError(f"Can't compute confidence bounds on '{on}'.")
    if bound not in _CB_BOUNDS:
        raise FitError(f"Unknown bound '{bound}' — use two-sided, lower or upper.")
    if not 0.0 < alpha_ci < 1.0:
        raise FitError("Confidence level must be between 0% and 100% (exclusive).")

    entry = _entry_for(model_id, owner)
    model = entry["model"]
    grid = _points_at(at) if at is not None else _custom_grid(entry["grid"], x_min, x_max)
    regression = regression_bands.is_regression(entry)
    if regression and not regression_bands.has_bands(model):
        raise FitError(regression_bands.band_note(model))
    if not hasattr(model, "cb"):
        raise FitError("This model type doesn't provide confidence bounds.")

    try:
        with np.errstate(all="ignore"), ignore_warnings(RuntimeWarning):
            if regression:
                cb = regression_bands.band(model, entry["fields"], values, grid, on, alpha_ci, bound)
            elif life_bounds.is_bayesian(model):
                # A Bayesian update: the credible band (its cb refuses).
                cb = np.asarray(model.cri(grid, on=on, alpha_ci=alpha_ci, bound=bound), dtype=float)
            else:
                # A constant rate (Exponential) to failure and suspension times: the exact chi-square band.
                info = exact_exponential.life_data(model)
                cb = exact_exponential.band(info, grid, on, alpha_ci, bound) if info else None
                if cb is None:
                    cb = _cb_off_pinned_points(model, grid, on, alpha_ci, bound)
    except Exception as exc:
        raise FitError(str(exc) or f"{type(exc).__name__}") from exc

    def _col(a):
        return [None if not np.isfinite(v) else float(v) for v in np.asarray(a, dtype=float)]

    bounds_note = regression_bands.band_reason(model, entry["fields"], values, cb) if regression else None
    if bounds_note:  # a wrong band is worse than none: withhold all of it, and say why
        cb = np.full(cb.shape, np.nan)

    if cb.ndim == 2:  # two-sided → columns [lower, upper]
        lower, upper = _col(cb[:, 0]), _col(cb[:, 1])
    elif bound == "lower":
        lower, upper = _col(cb), None
    else:  # upper
        lower, upper = None, _col(cb)

    return {
        "x": grid.tolist(),
        "on": on,
        "alpha_ci": alpha_ci,
        "bound": bound,
        "lower": lower,
        "upper": upper,
        **({"bounds_note": bounds_note} if bounds_note else {}),
    }


def _cb_off_pinned_points(model, grid, on, alpha_ci, bound) -> np.ndarray:
    """``model.cb`` over ``grid``, leaving out the points where a parametric
    model's reliability is pinned at 1 or 0 (before a lifetime's support
    starts, at t = 0): its value there is certain, so the bound is the value
    itself. Asked there, SurPyval 0.23's Wald bound has a zero variance it
    calls undefined, and returns nan at every point of the call — a lognormal's
    calculator lost its whole band to the grid's t = 0."""
    if not hasattr(model, "dist"):
        return np.asarray(model.cb(grid, on=on, alpha_ci=alpha_ci, bound=bound), dtype=float)
    sf = np.asarray(model.sf(grid), dtype=float)
    free = np.isfinite(sf) & (sf > 0) & (sf < 1)
    if free.all() or not free.any():
        return np.asarray(model.cb(grid, on=on, alpha_ci=alpha_ci, bound=bound), dtype=float)
    inner = np.asarray(model.cb(grid[free], on=on, alpha_ci=alpha_ci, bound=bound), dtype=float)
    value = np.asarray(getattr(model, on)(grid[~free]), dtype=float)
    out = np.empty((grid.size, 2) if inner.ndim == 2 else grid.size, dtype=float)
    out[free] = inner
    out[~free] = value[:, None] if inner.ndim == 2 else value
    return out


# The reliability functions exposed in the calculator tab, with display labels.
FUNCTIONS = [
    {"id": "sf", "label": "Survival / reliability, R(t)"},
    {"id": "ff", "label": "Unreliability / CDF, F(t)"},
    {"id": "hf", "label": "Hazard rate, h(t)"},
    {"id": "Hf", "label": "Cumulative hazard, H(t)"},
    {"id": "df", "label": "Density, f(t)"},
]


#: SurPyval's warning (0.25) for an additive-hazards model asked about points
#: outside its support, where it returns nan.
_OUTSIDE_SUPPORT = "outside the model's support"


def _eval_functions(model, grid, Z=None) -> dict:
    """Evaluate sf/ff/hf/Hf/df over ``grid`` (optionally at covariates ``Z``).

    Additive-hazards models allow the hazard — and thus the cumulative hazard —
    to go negative, which would make sf = exp(-H) exceed 1 (an impossible
    reliability). Since SurPyval 0.25 those points are outside the model's
    support and come back ``nan`` with a warning (they used to come back as
    sf > 1). We don't clamp either: we flag it with ``curves["warning"]`` so
    the calculator can show it, and leave the points out (or, from a model
    that still returns them, the out-of-range values).
    """
    grid = np.asarray(grid, dtype=float)
    curves = {"x": grid.tolist()}
    raw = {}
    outside = False
    for fn in ("sf", "ff", "hf", "Hf", "df"):
        func = getattr(model, fn, None)
        if func is None:
            # Buckley-James has no hazard or density (#179): those are absent.
            curves[fn] = None
            continue
        with np.errstate(all="ignore"), collect_warnings(RuntimeWarning) as caught:
            y = np.asarray(func(grid) if Z is None else func(grid, Z), dtype=float)
        outside = outside or any(_OUTSIDE_SUPPORT in str(w.message) for w in caught)
        raw[fn] = y
        # JSON can't carry inf/nan; null them so the frontend skips those points.
        curves[fn] = [None if not np.isfinite(v) else float(v) for v in y]

    Hf, sf = raw["Hf"], raw["sf"]
    negative_hazard = outside or bool(
        (np.isfinite(Hf) & (Hf < -1e-9)).any() or (np.isfinite(sf) & (sf > 1.0 + 1e-6)).any()
    )
    if negative_hazard:
        curves["warning"] = (
            "The cumulative hazard would go negative here, so the reliability would "
            "rise above 1 — which is impossible. This additive-hazards fit isn't a "
            "distribution at these covariate values, and those points aren't shown; "
            "try a proportional-hazards (…_ph / cox_ph) or accelerated-failure-time "
            "(…_aft) model instead."
        )
    return curves


def _function_curves(model, points: int = 300) -> dict:
    """Evaluate sf/ff/hf/Hf/df over a grid from 0 to the 99th quantile."""
    try:
        hi = float(model.qf(0.99))
    except Exception:
        hi = None
    lfp = float(getattr(model, "lfp_p", 1.0) or 1.0)
    if (hi is None or not np.isfinite(hi)) and lfp < 1.0:
        # A limited failure population never reaches F = 0.99 (only lfp_p
        # ever fails): span 99% of the failures that do happen. Without
        # this a params-only LFP model (no data to fall back on) failed.
        try:
            hi = float(model.qf(0.99 * lfp))
        except Exception:
            hi = None
    if (hi is None or not np.isfinite(hi) or hi <= 0) and getattr(model, "data", None) is None:
        hi = 1.0
    if hi is None or not np.isfinite(hi) or hi <= 0:
        # Fall back to the data range if the quantile is unavailable.
        xd = np.asarray(model.data["x"], dtype=float)
        xd = xd[np.isfinite(xd)]
        hi = float(xd.max()) * 1.5 if xd.size else 1.0
    return _eval_functions(model, np.linspace(0.0, hi, points))


def _goodness_of_fit(model) -> list:
    """Collect goodness-of-fit metrics as labelled, ordered entries."""

    def _value(attr):
        v = getattr(model, attr, None)
        if callable(v):  # aic/aic_c/bic are methods; log_likelihood is not
            try:
                v = v()
            except Exception:
                return None
        return v

    # Plain distributions expose log_likelihood; regression models expose the
    # negative log-likelihood instead, so fall back to that.
    ll = _value("log_likelihood")
    if ll is None:
        nll = _value("_neg_ll")
        ll = -nll if nll is not None else None

    candidates = [
        ("log_likelihood", "Log-likelihood", ll),
        ("aic", "AIC", _value("aic")),
        ("aic_c", "AICc", _value("aic_c")),
        ("bic", "BIC", _value("bic")),
    ]

    # BIC's and AICc's sample size: SurPyval's, the number of observed failures (right-censored
    # rows add nothing), so the card can say which n they use rather than leave the row count
    # beside them. Only where the fit's data is SurPyval's plain xcnt dict.
    ic_n = None
    data = getattr(model, "data", None)
    if isinstance(data, dict) and data.get("c") is not None:
        try:
            from surpyval.univariate.information_criteria import ic_sample_size

            c = np.asarray(data["c"])
            n = data.get("n")
            v = float(ic_sample_size(c, np.ones(c.shape[0]) if n is None else np.asarray(n)))
            ic_n = v if np.isfinite(v) else None
        except Exception:  # noqa: BLE001 - an older SurPyval or odd data: no n said, as before
            ic_n = None

    out = []
    for id_, label, value in candidates:
        if value is None:
            continue
        try:
            value = float(value)
        except (TypeError, ValueError):
            continue
        if np.isfinite(value):
            entry = {"id": id_, "label": label, "value": value}
            if ic_n is not None and id_ in ("aic_c", "bic"):
                entry["n"] = int(ic_n) if float(ic_n).is_integer() else ic_n
            out.append(entry)
    return out


# Backwards-compatible helper used in tests / simple callers.
def extract_times(file_bytes: bytes, column: Optional[str] = None) -> np.ndarray:
    """Read a CSV and pull out a single column of failure times as ``x``."""
    df = read_dataframe(file_bytes)
    if column is None:
        for name in df.columns:
            coerced = pd.to_numeric(df[name], errors="coerce")
            if coerced.notna().any():
                column = name
                break
        if column is None:
            raise FitError("No numeric column found in the CSV.")
    kwargs = build_fit_inputs(df, {"x": column})
    return kwargs["x"]
