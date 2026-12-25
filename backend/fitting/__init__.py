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
from backend.method_labels import hides_solver_names, note_fit
from backend.errors import client_message
from backend.warn_capture import collect_warnings, ignore_warnings

# This package was one module. It keeps every name that module had, public and private, so
# ``fitting.<name>`` and ``from backend.fitting import <name>`` work as before; the code is in the
# modules below, each importing only from the ones above it.
# ruff: noqa: F401

from backend.fitting.common import ModelNotFound, FitError, logger, _join_names
from backend.fitting.distributions import (
    DISTRIBUTIONS, DISCRETE, NONPARAMETRIC, TURNBULL_NPMLE, REGRESSION_MODELS, more_models, FLEXIBLE,
    best_candidates, bounded_candidates,
)
from backend.fitting.store import (
    _MODEL_STORE, _MODEL_STORE_MAX, LIVE_FIT_HOURS, _LIVE_FITS, _LIVE_FIT_MAX_BYTES, _store_model, store_live,
    bind_owner, _share, _residuals_payload, _json_default, _shared_entry, _entry_for, _serialize_entry,
    serialize_live, restore_live, surpyval_unit, stamp_unit, model_unit,
)
from backend.fitting.files import (
    csv_width, check_csv_shape, read_csv_capped, _head_text, _NOT_CSV_MAGIC, _SAVE_AS_CSV, not_csv_text,
    _unclosed_quote_line, csv_error_message, read_csv_bytes, read_dataframe, _NA_TEXT_KEPT, _na_text,
    _PROBLEM_ROWS_NAMED, time_row_problems, _problem_cell, missing_times_message, _THOUSANDS, _PLAIN,
    _DECIMAL_COMMA, _grouped, _number_reading, _BAD_CELLS_SHARE, _BAD_CELLS_NAMED, _BAD_VALUES_KEPT,
    _reads_as_number, _bad_number_cells, bad_number_message, read_formatted_numbers, _is_number, first_row_is_data,
    header_guess, HEADER_HINT, SHEET_HEADER_HINT, HEADER_PREVIEW_HINT, with_generic_header, _whole_column, calendar_years, preview,
    _low_rows, _value_totals, _few_values, _status_label, _status_key,
)
from backend.fitting.censoring import (
    CENSOR_INVERT_HINT, CENSOR_CONVENTION, CENSOR_INVERT_KEY, CENSOR_MAP_KEY, _CENSOR_CODES, map_censor_column,
    status_words_map, invert_censor_column, failure_count, check_fittable, uses_codes,
    PER_CHECK_WAY, PRIOR_WAY,
)
from backend.fitting.messages import (
    _short_reason, data_warnings, below_zero_warning, _rows_phrase, outside_support_message,
    nonparametric_range_message, NO_FINITE_MAXIMUM, _NO_MAXIMUM_PREFIX, _runaway_parameters, _runaway_suggestion,
    no_maximum_notice, LOCAL_MAXIMUM, local_maximum_note, reissue_deprecations, without_intervals, _runaway_words,
    no_maximum_reason,
    _fit_failure_hint,
)
from backend.fitting.inputs import (
    _check_counts, BOTH_FILLED_KEY, x_and_range_warning, combine_exact_and_ranges, x_and_range_rows,
    truncation_problem, build_fit_inputs, _row_list, read_interval_rows, STRICT_INTERVALS_KEY, ITEM_LIVES_KEY,
    item_lives, _check_interval_flags, interval_frame, data_reading, reading_notes, extract_times,
)
from backend.fitting.covariance import (
    _covariance_of, _ensure_covariance, _leading_covariance, _covariance_names, extra_share_intervals,
    _params_with_uncertainty,
)
from backend.fitting.curves import (
    _EPS, failure_positions_mask, _expo_weibull_paper_y, _empirical_points, _running_points, plot_data, _shape_plot, FUNCTIONS,
    _OUTSIDE_SUPPORT, _eval_functions, _function_curves,
)
from backend.fitting.metrics import _life_table, _life_metrics, _randomness_verdict, _goodness_of_fit
from backend.fitting.mixtures import (
    BEST_MIXTURE_BASES, BEST_MIXTURE_COMPONENTS, MIXTURE_CRITERION, _ic, mixture_decision, _num, mixture_summary,
    MIXTURE_MAX_COMPONENTS, MIXTURE_DEFAULT_COMPONENTS, MIXTURE_DEFAULT_DISTRIBUTION, MIXTURE_ID, mixture_base,
    _mixture_log_likelihood, _MixtureFit, _fit_raw_mixture, _fit_mixture,
)
from backend.fitting.options import (
    covariate_units_from_form, options_from_form, FIT_METHODS, FIT_METHOD_IDS, DEFAULT_FIT_METHOD, MPP_POSITIONS,
    MPP_POSITION_IDS, DEFAULT_MPP_POSITION, MPP_DIRECTIONS, MPP_DIRECTION_IDS, DEFAULT_MPP_DIRECTION, mpp_words,
    _supports_offset, _supports_zi, distribution_capabilities, methods_for_data, BEST_ID, DISCRETE_BEST_ID,
    CRITERION_KEY, CRITERIA, DEFAULT_CRITERION, clean_criterion, _normalize_mixture, _clean_choice,
    normalize_options,
)
from backend.fitting.results import (
    _json_safe, resolve_distribution_id, param_values, result_from_params, PER_DEMAND_MAX_BATCHES, _whole,
    per_demand_batches, per_demand_batches_from_df, result_per_demand, surpyval_extras, _EXTRA_LABELS,
    _extract_extras,
)
from backend.fitting.best import _criteria, FEW_FAILURES, TIE_DELTA, _failure_count, best_fit_guidance, _param_count
from backend.fitting.univariate import (
    _fit_distribution, _DISCRETE_AXIS_KEYS, _validate_discrete_inputs, _fit_discrete_best, _fit_discrete,
    _COUNT_TABLE_MAX, _discrete_counts, _fit_nonparametric,
)
from backend.fitting.regression import (
    _RATIO_LABELS, _RATIO_SIGN, coefficient_ratio, MAX_CATEGORY_LEVELS, covariates_as_formula, _LEVEL_TERM,
    base_levels, regression_inputs, _fit_regression, wald_p, regression_group_test, fmt_median, _raw_covariates,
    REGRESSION_METRICS_NOTE, clean_covariate_units, _is_step_regression, regression_metrics_at_defaults,
    _covariate_fields,
)
from backend.fitting.calculator import (
    _custom_grid, MAX_AT_POINTS, _points_at, evaluate, _CB_FUNCTIONS, _CB_BOUNDS, confidence_bounds,
    _cb_off_pinned_points,
)
from backend.fitting.dispatch import fit, _fit_two_clock, late_entry, _fit_best
