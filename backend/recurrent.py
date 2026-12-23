"""The old path of the recurrent-event (repairable-system) statistics.

The code lives in :mod:`backend.stats.recurrent`, one module per job. This
module re-exports every name the old single file had, so existing imports keep
working. New code imports from ``backend.stats.recurrent``.
"""

from __future__ import annotations

import re  # noqa: F401
import uuid  # noqa: F401
from collections import OrderedDict  # noqa: F401

import numpy as np  # noqa: F401
import pandas as pd  # noqa: F401

from backend.fitting import FitError, _json_safe, surpyval_unit  # noqa: F401
from backend.method_labels import hides_solver_names, note_fit  # noqa: F401
from backend.units import canonical_unit  # noqa: F401
from surpyval.recurrent import (  # noqa: F401
    CoxLewis, CrowAMSAA, Duane, GoelOkumoto, HPP, InflectionS, MusaOkumoto, NonParametricCounting, YamadaDelayedS,
)
from backend.errors import client_message  # noqa: F401
from backend.warn_capture import ignore_warnings  # noqa: F401
from backend.optional import left_out  # noqa: F401
from backend.stats.recurrent.models import (  # noqa: F401
    CI_LEVEL, DEMONSTRATED_LEVEL, FAULT_SHARE, FINITE_FAULTS, FROM_PARAMS_MODELS, MODELS, MODEL_CHOICES,
    SOFTWARE_GROWTH, _param_names, all_models, fit_method,
)
from backend.stats.recurrent.live import (  # noqa: F401
    _STORE, _STORE_MAX, _is_regression, _is_renewal, get_live, live_family, restore_live, serialize_live,
    store_live,
)
from backend.stats.recurrent.data import (  # noqa: F401
    GAP_WORDS, ONE_STREAM_COLUMN, ONE_STREAM_NAME, RECORD_END_COLUMN, _END_OF_RECORD_RE, _LISTED_ROWS,
    _blank_ids, _rows_text, _status_words, build_inputs, censor_flags, data_notes, dataset_record_end,
    event_free_count, gap_column_note, one_stream, parse_record_end, same_ids, with_event_free, with_record_end,
)
from backend.stats.recurrent.panel import (  # noqa: F401
    PANEL_BOOTS, PANEL_SEED, is_panel, panel_boots, panel_inputs, panel_observed,
)
from backend.stats.recurrent.duane import (  # noqa: F401
    _DUANE_FIXED_IN, _attach_crow_twin, _duane_intervals, crow_twin, duane_cov_from_twin, duane_needs_twin,
    model_covariance,
)
from backend.stats.recurrent.bounds import (  # noqa: F401
    _GROWTH_PARAM, _exact_hpp, _first, _power_law, _rates_at, _shape_ci, beyond_data, end_of_observation, failure_count,
    growth_verdict, param_intervals, predict, rate_bounds,
)
from backend.stats.recurrent.diagnostics import (  # noqa: F401
    _CVM_BUDGET, _CVM_MAX_BOOT, _CVM_MIN_BOOT, _RESIDUAL_ROWS, _TREND_TESTS, _gof, cramer_von_mises,
    system_residuals, trend_tests,
)
from backend.stats.recurrent.software_growth import (  # noqa: F401
    S_SHAPED, _cb_pair, growth_faults, no_slowing_note,
)
from backend.stats.recurrent.projection import (  # noqa: F401
    DEFAULT_FEF, _MAX_MODES, _SHORT_NAMES, _cut_words, _mode_label, clean_projection_settings, failure_modes,
    growth_projection, projection_basis, projection_inputs, projection_payload,
)
from backend.stats.recurrent.intensity import (  # noqa: F401
    FALLING_ONLY, MINIMAL_REPAIR_ONLY, _FAMILY_WHY, _OVERHAUL_GRID_POINTS, _as_cif_model, _cif_at,
    _growth_exponent, _is_log_linear, _positive, refuse_falling,
)
from backend.stats.recurrent.next_failure import (  # noqa: F401
    NEXT_FAILURE_LEVEL, _next_failure_bounds, _renewal_next_failure_bounds, next_failure,
)
from backend.stats.recurrent.fit import (  # noqa: F401
    BEST, BEST_CANDIDATES, BEST_CRITERION, BEST_LEFT_OUT, PANEL_LEFT_OUT, RECORD_END_NOTE, _LIBRARY_WORDS,
    _TIE_WORDS, _add_data_notes, _add_marks, _build_payload, _candidate_id, _candidate_name, _first_tie,
    _fit_nhpp, _fit_panel, _params_payload, _per_system, _record_end_note, _termination, fit, fit_best,
    fit_from_params, fit_spec, plain_fit_reason,
)

# Split out; imported last, as it reads this module's helpers.
from backend.recurrent_overhaul import failure_limit, optimal_overhaul, renewed_at_end, repairs_only  # noqa: E402, F401
