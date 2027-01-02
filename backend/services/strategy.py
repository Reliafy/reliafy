"""Decision-support tools ("Strategy"): the old import path.

The code lives in :mod:`backend.services.decisions.strategy`, one module per
tool. This module re-exports every name it used to hold, so older imports keep
working. New code imports from the package.
"""

from __future__ import annotations

import math  # noqa: F401
from typing import Optional  # noqa: F401
import numpy as np  # noqa: F401
from backend.fitting import DISTRIBUTIONS, FitError, nonparametric_range_message, param_values, surpyval_extras  # noqa: F401
from backend import levels  # noqa: F401
from backend.services import model_units  # noqa: F401
from backend.units import singular_unit, unit_in_text, with_unit  # noqa: F401
from repyability.non_repairable import NonRepairable  # noqa: F401
from surpyval import KaplanMeier, logrank  # noqa: F401
from backend.optional import left_out  # noqa: F401

from backend.services.decisions.strategy.common import (  # noqa: F401
    _GRID_POINTS,
    _EPS,
    _TRAPZ,
    StrategyError,
    _clean,
    fmt_about,
    fmt_num,
    _plain,
    _scalar,
    _life_metrics,
    _model_from_params,
    _PARAM_BOUNDS_LEVEL,
    _param_bounds,
)
from backend.services.decisions.strategy.replacement import (  # noqa: F401
    _MIN_SAVING,
    _replacement_point,
    _no_optimum_reason,
    _no_optimum_text,
    _replacement_range,
    optimal_replacement,
    _interval_note,
    _positive_or_none,
)
from backend.services.decisions.strategy.replacement_options import (  # noqa: F401
    _OPTION_LABELS,
    _num_in,
    replacement_options,
)
from backend.services.decisions.strategy.compare import (  # noqa: F401
    _crossing,
    _side_hi,
    _eval_side,
    compare_two,
    _side_in_unit,
    with_life_bounds,
    _ALPHA,
    _WEIGHTINGS,
    _prep_sample,
    _difference_tests,
    _FEW_FAILURES,
    _few_failures_caveat,
    verdict_words,
    compare_headline,
    _reliability_verdict,
)
from backend.services.decisions.strategy.failure_finding import (  # noqa: F401
    _Z_ONE_SIDED,
    _hidden_unavailability,
    _solve_interval,
    _ffi_bound,
    _ffi_ci_note,
    _per_year,
    failure_finding,
)
from backend.services.decisions.strategy.demonstration import (  # noqa: F401
    _demo_engine,
    DEMO_METHODS,
    _DEMO_FAILURE_COLUMNS,
    _DEMO_MULTIPLES,
    _DEMO_UNIT_FACTORS,
    _DEMO_MAX_FAILURES,
    _DEMO_MAX_UNITS,
    _DEMO_MIN_MULTIPLE,
    _DEMO_MAX_MULTIPLE,
    _DEMO_MAX_SHAPE,
    _DEMO_OC_POINTS,
    _DEMO_OC_TAIL,
    _demo_two_risk_plan,
    _demo_oc_attribute,
    _demo_oc_mtbf,
    _demo_risks_sentence,
    _pct,
    _blank,
    _demo_prob,
    _demo_positive,
    _demo_count,
    _failures_phrase,
    _time_phrase,
    _multiple_phrase,
    demonstration_test,
    _demo_attribute_tradeoff,
    _demo_mtbf,
)
