"""Recurrent-event (repairable-system) analysis.

Where the rest of Reliafy models *time to a single failure*, this models a
*sequence* of failures and repairs per system: is the system getting better or
worse, and how often will it fail?

Wraps :mod:`surpyval.recurrent`. One module per job:

- ``models``: the minimal-repair models offered and the confidence levels.
- ``live``: the in-memory store of fitted models, and saving one.
- ``data``: an event table and a column mapping become SurPyval's inputs.
- ``panel``: failures counted at inspections.
- ``fit``: the fits and the result payload they share.
- ``duane``: a model's covariance, and Duane's intervals from its Crow-AMSAA twin.
- ``bounds``: rates, MTBF, parameter intervals and the growth parameter.
- ``diagnostics``: trend tests, goodness of fit and residuals.
- ``software_growth``: faults found and faults left.
- ``projection``: the reliability growth projection.
- ``intensity``: reading a model's cumulative intensity for the calculators.
- ``next_failure``: a system's next failure from a given age.

This module exports the names used outside the package; everything else is
imported from its own module.
"""

from __future__ import annotations

from backend.stats.recurrent.models import (
    CI_LEVEL, FINITE_FAULTS, FROM_PARAMS_MODELS, MODELS, MODEL_CHOICES, SOFTWARE_GROWTH, all_models,
)
from backend.stats.recurrent.live import get_live, restore_live, serialize_live
from backend.stats.recurrent.data import (
    ONE_STREAM_COLUMN, ONE_STREAM_NAME, _blank_ids, build_inputs, censor_flags, dataset_record_end, one_stream,
    event_free_count, parse_record_end, with_event_free, with_record_end,
)
from backend.stats.recurrent.panel import is_panel, panel_inputs
from backend.stats.recurrent.duane import crow_twin, duane_needs_twin, model_covariance
from backend.stats.recurrent.bounds import (
    _rates_at, beyond_data, end_of_observation, failure_count, growth_verdict, param_intervals, predict,
)
from backend.stats.recurrent.diagnostics import _gof, cramer_von_mises, system_residuals, trend_tests
from backend.stats.recurrent.projection import (
    DEFAULT_FEF, _mode_label, failure_modes, growth_projection, projection_basis,
)
from backend.stats.recurrent.intensity import (
    _OVERHAUL_GRID_POINTS, _as_cif_model, _cif_at, _growth_exponent, _is_log_linear, _positive, refuse_falling,
)
from backend.stats.recurrent.next_failure import next_failure
from backend.stats.recurrent.fit import BEST, BEST_CRITERION, fit_from_params, fit_spec

__all__ = [
    "BEST", "BEST_CRITERION", "CI_LEVEL", "DEFAULT_FEF", "FINITE_FAULTS", "FROM_PARAMS_MODELS", "MODELS",
    "MODEL_CHOICES", "ONE_STREAM_COLUMN", "ONE_STREAM_NAME", "SOFTWARE_GROWTH", "_OVERHAUL_GRID_POINTS",
    "_as_cif_model", "_blank_ids", "_cif_at", "_gof", "_growth_exponent", "_is_log_linear", "_mode_label",
    "_positive", "_rates_at", "all_models", "beyond_data", "build_inputs", "censor_flags", "cramer_von_mises",
    "crow_twin", "dataset_record_end", "duane_needs_twin", "end_of_observation", "event_free_count",
    "failure_count",
    "failure_modes", "fit_from_params", "fit_spec", "get_live", "growth_projection", "growth_verdict",
    "is_panel", "model_covariance", "next_failure", "one_stream", "panel_inputs", "param_intervals",
    "parse_record_end", "predict", "projection_basis", "refuse_falling", "restore_live", "serialize_live",
    "system_residuals", "trend_tests", "with_event_free", "with_record_end",
]
