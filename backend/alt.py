"""Accelerated life testing: the old path of :mod:`backend.stats.alt`.

The code lives in the ``backend/stats/alt/`` package, one module per job. This module re-exports every
name the single file had, private ones too, so existing imports keep working. New code imports from
``backend.stats.alt``."""

from __future__ import annotations

# Names the single file imported, which other modules and tests reach through it.
from surpyval import AcceleratedLife  # noqa: F401
from surpyval.univariate.regression import accelerated_life as _al  # noqa: F401

from backend import levels as rule  # noqa: F401
from backend.errors import client_message  # noqa: F401
from backend.fitting import (  # noqa: F401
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
from backend.numbers import finite_or_none as _finite_or_none  # noqa: F401
from backend.optional import left_out  # noqa: F401
from backend.method_labels import hides_solver_names, note_fit  # noqa: F401
from backend.units import canonical_unit, unit_in_text  # noqa: F401
from backend.warn_capture import collect_warnings, ignore_warnings  # noqa: F401

# The module's own names, from their homes.
from backend.stats.alt.models import (  # noqa: F401
    _LM,
    LIFE_MODELS,
    LIFE_MODEL_CHOICES,
    ALT_DISTRIBUTIONS,
    _LIFE_PARAM,
    life_index,
    shape_indices,
    life_to_param,
    param_to_life,
    dist_params_at,
    _characteristic_life,
    dist_of,
    _dist_name,
)
from backend.stats.alt.store import (  # noqa: F401
    _STORE,
    _STORE_MAX,
    store_live,
    get_live,
    serialize_live,
    restore_live,
)
from backend.stats.alt.inputs import (  # noqa: F401
    _time_column,
    build_inputs,
    with_status_codes,
    is_interval,
    _lower_times,
    bounds_methods,
)
from backend.stats.alt.stress import (  # noqa: F401
    clean_stress_units,
    stress_display_label,
    _THERMAL_FIRST_STRESS,
    _RELATIVE_TEMPERATURE,
    stress_unit_warnings,
    TEMPERATURE_UNITS,
    _CELSIUS,
    _FAHRENHEIT,
    _KELVIN,
    _KELVIN_FLOOR,
    temperature_unit,
    to_kelvin,
    is_thermal,
    _TEMP_WORDS,
    _TEMP_SUFFIX,
    temperature_like,
    _says_kelvin,
    _plainly_kelvin,
    _kelvin_spec,
    _thermal_refusal,
    with_kelvin,
)
from backend.stats.alt.fit_model import fit, fit_warnings, refit, _build_payload  # noqa: F401
from backend.stats.alt.best import (  # noqa: F401
    BEST_ID,
    _THERMAL_FOR,
    is_best,
    best_candidates,
    best_kelvin,
    _sig4,
    _best_scores,
    fit_best,
)
from backend.stats.alt.plots import (  # noqa: F401
    _unique_rows,
    _level_failures,
    _MAX_OWN_FITS,
    _own_fits,
    _life_stress_plot,
    _MAX_PLOTTED_ROWS,
    _interval_observations,
    _EPS,
    _stress_label,
    _probability_plot,
    _time_ticks,
    _tick_label,
    _gof,
)
from backend.stats.alt.evaluation import evaluate  # noqa: F401
from backend.stats.alt.intervals import (  # noqa: F401
    _Z95,
    parameter_bounds,
    _bounded_coefficient,
    bounded_wald_interval,
    _bounded_wald,
    positive_coefficient_intervals,
    _rescaled,
    at_level,
    param_interval,
)
from backend.stats.alt.bounds import (  # noqa: F401
    BOUND_METHODS,
    METHOD_NAMES,
    DEFAULT_CONFIDENCE,
    DEFAULT_N_BOOT,
    MAX_N_BOOT,
    BOOTSTRAP_SEED,
    BAND_POINTS,
    FEW_FAILURES,
    MAX_ROWS_LR,
    MAX_ROWS_BOOTSTRAP,
    life_lines,
    CHART_LIVES,
    _quantile_line,
    tested_lives,
    mean_at_use,
    activation_energy,
    common_shape,
    _life_band,
    _use_row,
    _mission_time,
    check_method,
    check_confidence,
    check_n_boot,
    _quantiles,
    has_data,
    n_failures,
    _LIFE_QUANTILE,
    _NO_LIFE_RANGE,
    _METHOD_WORDS,
    _log_life_se,
    life_at_use_interval,
    use_level_bounds,
    _grid_extent,
    _invert_ff,
)
from backend.stats.alt.wording import (  # noqa: F401
    _num,
    _plain_warning,
    _PLAIN_LIFE_MODELS,
    _LIFE_MODEL_WORD,
    plain_life_model,
    _plain_text,
)
from backend.stats.alt.diagnostics import MAX_ROWS_DIAGNOSE, _test_row, diagnose  # noqa: F401
