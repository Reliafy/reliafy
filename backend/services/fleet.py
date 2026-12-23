"""Fleet failure forecasting: the old import path.

The code lives in :mod:`backend.services.decisions.fleet`, one module per job.
This module re-exports every name it used to hold, so older imports keep
working. New code imports from the package.
"""

from __future__ import annotations

import copy  # noqa: F401
import hashlib  # noqa: F401
import json  # noqa: F401
import math  # noqa: F401
import re  # noqa: F401
import threading  # noqa: F401
import uuid  # noqa: F401
from collections import OrderedDict  # noqa: F401
from datetime import date  # noqa: F401
import numpy as np  # noqa: F401
import pandas as pd  # noqa: F401
import surpyval  # noqa: F401
from backend.db import from_doc, to_doc  # noqa: F401
from backend.schema import FLEET_MODEL_COLLECTIONS, FLEET_MODEL_KINDS, Fleet  # noqa: F401
from backend.services import access  # noqa: F401
from backend.services import alt as alt_service  # noqa: F401
from backend.services import models as models_service  # noqa: F401
from backend.services import recurrent as recurrent_service  # noqa: F401
from backend.services import fleet_strategy  # noqa: F401
from backend.services import spares  # noqa: F401
from backend.services import time_zones  # noqa: F401
from backend.services.strategy import _model_from_params, StrategyError  # noqa: F401
from backend.fitting import surpyval_extras  # noqa: F401
from backend.units import unit_in_text  # noqa: F401
from backend.errors import client_message, client_reason  # noqa: F401
from backend.warn_capture import ignore_warnings  # noqa: F401
from backend.services.access import list_query as _list_query  # noqa: F401
from backend.optional import left_out  # noqa: F401

from backend.services.decisions.fleet.validation import (  # noqa: F401
    FleetNotFound,
    FleetValidationError,
    METHODS,
    MODEL_KINDS,
    MODEL_COLLECTIONS,
    RATE_SOURCES,
    ESTIMATE_KEYS,
    PERIOD_DAYS,
    period_days,
    item_rate,
    _PERIOD_LABEL_RE,
    _clean_settings,
    MAX_COVARIATES,
    MAX_START_YEARS,
    clean_start_date,
    _optional_number,
    _clean_covariates,
    MAX_ITEMS,
    MAX_UNITS,
    item_count,
    unit_count,
    _clean_count,
    _clean_items,
    MAX_SPARES_PERIODS,
    _clean_spares,
)
from backend.services.decisions.fleet.start import (  # noqa: F401
    _with_start,
    item_use_as_at,
    _carry_use,
    _lead,
)
from backend.services.decisions.fleet.methods import (  # noqa: F401
    _LEVELS,
    _SIMS,
    _MAX_DRAWS,
    _cond_prob,
    INTERVAL_LEVEL,
    _ItemClock,
    _period_limits,
    _rows,
    _forecast_single,
    _forecast_single_later,
    _pmf_quantile,
    _window_intervals,
    _forecast_renewals,
    _EVENT_SIMS,
    _MAX_EVENT_DRAWS,
    _MAX_EVENTS,
    _renewal_events,
    _poisson_interval,
)
from backend.services.decisions.fleet.stock import (  # noqa: F401
    _spares_or_reason,
    _amount,
    spares_answer,
    _wait_in_runs,
    _year_answer,
    _period_word,
)
from backend.services.decisions.fleet.memo import (  # noqa: F401
    _Memo,
)
from backend.services.decisions.fleet.life import (  # noqa: F401
    _LIFE_RESULT_KEYS,
    _LifeInputs,
    _LIFE_MEMO,
    _compute_life,
    _exact_constant_rate,
    _EXACT_ITEM_GROUPS,
    _EXACT_ITEM_RENEWALS,
    _item_expected,
    _add_count_years,
)
from backend.services.decisions.fleet.covariate import (  # noqa: F401
    _live_covariate_model,
    _covariate_rows,
    _compute_covariate,
)
from backend.services.decisions.fleet.repairable import (  # noqa: F401
    REPAIRABLE_NOTE,
    REPAIRABLE_FAMILIES,
    RENEWAL_NOTE,
    _compute_recurrent,
    _REPAIRABLE_MEMO,
    _compute_repairable,
    _FORECAST_GROUPS,
    forecast_repairable,
)
from backend.services.decisions.fleet.store import (  # noqa: F401
    create_fleet,
    change_model,
    duplicate_fleet,
    list_fleets,
    get_fleet,
    rename_fleet,
    delete_fleet,
    replace_items,
    _STAMP_KEYS,
    model_stamp,
    models_changed_at,
    headline,
)
from backend.services.decisions.fleet.forecast import (  # noqa: F401
    compute,
    _collapse_units,
    _compute,
    MAX_SCRATCH_UNITS,
    _scratch_number,
    scratch_forecast,
)
