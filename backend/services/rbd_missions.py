"""The old path of missions on an RBD. The code is in :mod:`backend.services.rbd.missions`; this
module re-exports every name it had.
"""

from __future__ import annotations

import logging  # noqa: F401

import hashlib  # noqa: F401
import json  # noqa: F401
import re  # noqa: F401
import secrets  # noqa: F401
from datetime import datetime, timezone  # noqa: F401
from typing import Any, Callable, Optional  # noqa: F401

from backend.services import covariate_binding as cb  # noqa: F401
from backend.services import model_units, rbd_phases, rbd_tvc  # noqa: F401
from backend.services.rbd_analysis import AnalysisError  # noqa: F401
from backend.errors import client_message  # noqa: F401

from backend.services.rbd.missions.shape import (  # noqa: F401
    LEGACY_ID, LEGACY_NAME, MAX_MISSIONS, MAX_NAME, _ID, MissionError, _name, _phases,
    parse_missions, mission_of, duration
)
from backend.services.rbd.missions.setup import (  # noqa: F401
    START_KEY, parse_start, SETUP_KEY, OPERATING_UNITS, CALENDAR_UNITS, LENGTH_UNITS, CLOCKS,
    MAX_LABEL, clock_of, parse_setup, MAX_SETUP_BLOCKS, starting_state, with_what_ifs, setup_of
)
from backend.services.rbd.missions.simple import (  # noqa: F401
    SIMPLE_BOUND_LEVEL, _COVARIATE_KINDS, start_of, simple_block, is_simple, start_state, _live,
    conditional_lower, simple_bound
)
from backend.services.rbd.missions.wiring import (  # noqa: F401
    all_in_series, said_all_needed, series_warning, tree_wiring_note, standby_starts, standby_note
)
from backend.services.rbd.missions.store import (  # noqa: F401
    carry, keep_setup, missions_of, find, _new_id, _UNSET, save, rbd_name_after, remove
)
from backend.services.rbd.missions.results import (  # noqa: F401
    signature, summary, _saved_models, _without_saved_numbers, models_changed, result_record
)
from backend.services.rbd.missions.covariates import (  # noqa: F401
    _inputs_cache, _norm, gather, _regression_rows, regression_values, _phase_value, phase_rows,
    phase_graph, _same
)
from backend.services.rbd.missions.schedules import (  # noqa: F401
    phase_schedules, flat_steps, PAST_KEY, MAX_PAST_KEYS, clean_past, split_past, _past_feeds,
    past_bound, _later, with_past, past_note
)
from backend.services.rbd.missions.analysis import (  # noqa: F401
    _steps, combine, AGED_VARYING_NOTE, _shift, from_ages, needs_message, analyze, bind, _analyze,
    _waiting, counted_measures, one_shot_blocks
)
from backend.services.rbd.missions.views import (  # noqa: F401
    detail, RULE_STATES, phase_rules, tree_info, position_missions, mark_out_of_date, own_missions
)
