"""Accelerated life testing (ALT).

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

One module per job: ``models`` (the relationships and distributions on offer), ``inputs`` (the data),
``stress`` (units and temperature), ``fit_model`` and ``best`` (fitting), ``plots`` (charts and tables), ``evaluation``
(answers at a use stress), ``intervals`` and ``bounds`` (confidence), ``diagnostics`` (SurPyval's checks),
``store`` (the live models) and ``wording``. The names below are the ones code outside the package uses.
"""

from backend.stats.alt.models import (
    _LM,
    LIFE_MODELS,
    LIFE_MODEL_CHOICES,
    ALT_DISTRIBUTIONS,
    life_index,
    life_to_param,
    param_to_life,
    dist_params_at,
    _characteristic_life,
)
from backend.stats.alt.store import _STORE, get_live, serialize_live, restore_live
from backend.stats.alt.inputs import build_inputs, bounds_methods
from backend.stats.alt.stress import clean_stress_units, temperature_unit, to_kelvin, temperature_like, with_kelvin
from backend.stats.alt.fit_model import fit, refit
from backend.stats.alt.best import BEST_ID, is_best, _sig4, fit_best
from backend.stats.alt.evaluation import evaluate
from backend.stats.alt.intervals import (
    bounded_wald_interval,
    positive_coefficient_intervals,
    at_level,
    param_interval,
)
from backend.stats.alt.bounds import (
    BOUND_METHODS,
    DEFAULT_CONFIDENCE,
    DEFAULT_N_BOOT,
    BOOTSTRAP_SEED,
    BAND_POINTS,
    FEW_FAILURES,
    MAX_ROWS_LR,
    MAX_ROWS_BOOTSTRAP,
    life_lines,
    mean_at_use,
    common_shape,
    _use_row,
    check_method,
    check_confidence,
    check_n_boot,
    has_data,
    life_at_use_interval,
    use_level_bounds,
)
from backend.stats.alt.wording import _plain_text
from backend.stats.alt.diagnostics import MAX_ROWS_DIAGNOSE, diagnose

__all__ = [
    "ALT_DISTRIBUTIONS",
    "BAND_POINTS",
    "BEST_ID",
    "BOOTSTRAP_SEED",
    "BOUND_METHODS",
    "DEFAULT_CONFIDENCE",
    "DEFAULT_N_BOOT",
    "FEW_FAILURES",
    "LIFE_MODELS",
    "LIFE_MODEL_CHOICES",
    "MAX_ROWS_BOOTSTRAP",
    "MAX_ROWS_DIAGNOSE",
    "MAX_ROWS_LR",
    "_LM",
    "_STORE",
    "_characteristic_life",
    "_plain_text",
    "_sig4",
    "_use_row",
    "at_level",
    "bounded_wald_interval",
    "bounds_methods",
    "build_inputs",
    "check_confidence",
    "check_method",
    "check_n_boot",
    "clean_stress_units",
    "common_shape",
    "diagnose",
    "dist_params_at",
    "evaluate",
    "fit",
    "fit_best",
    "get_live",
    "has_data",
    "is_best",
    "life_at_use_interval",
    "life_index",
    "life_lines",
    "life_to_param",
    "mean_at_use",
    "param_interval",
    "param_to_life",
    "positive_coefficient_intervals",
    "refit",
    "restore_live",
    "serialize_live",
    "temperature_like",
    "temperature_unit",
    "to_kelvin",
    "use_level_bounds",
    "with_kelvin",
]
