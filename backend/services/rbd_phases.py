"""The old path of phased missions on a diagram. The code is in :mod:`backend.services.rbd.phases`;
this module re-exports every name it had.
"""

from __future__ import annotations

import math  # noqa: F401
from typing import Any, Callable, Optional  # noqa: F401

import numpy as np  # noqa: F401

from backend import levels  # noqa: F401
from backend.errors import client_message  # noqa: F401
from backend.services import rbd_mission_clock, rbd_repeats  # noqa: F401
from backend.services.rbd_analysis import AnalysisError  # noqa: F401
from backend.warn_capture import ignore_warnings  # noqa: F401

from backend.services.rbd.phases.notes import (  # noqa: F401
    MAX_PHASES, MAX_NAME, SIM_MISSIONS, SIM_SEED, SIM_CONFIDENCE, STRESS_NOTE, PHASE_VALUES_NOTE,
    SCHEDULE_NOTE, NOT_NEEDED_NOTE, NO_BOUND_NOTE, STANDBY_NOTE, MODEL_NOTE, MISSION_PRO_MESSAGE,
    ONE_SHOT_NOTE, WARM_NOTE, GUARANTEED_NOTE, PhaseError, AS_OF_NOW_NOTE, REPAIRABLE_NOTE
)
from backend.services.rbd.phases.parse import (  # noqa: F401
    _ids, _votes, _dormancy, _start_probability, _demands, _TIME_UNITS, _usage, _usage_rates,
    MAX_PHASE_MODELS, _models, MAX_VALUES, _value, _values, _block_values, parse_phases, carry,
    apply_set, has_phases, validation_warnings
)
from backend.services.rbd.phases.build import (  # noqa: F401
    _Aged, _aged, _constant_rate, with_state, has_guaranteed, has_standby, has_models,
    mission_graph, _refuse, _phase_model, build_mission, _on_mission_clock, _two_clock_on_clock
)
from backend.services.rbd.phases.extras import (  # noqa: F401
    MAX_WEAKEST_BLOCKS, DRIVERS_SHOWN, _route, MAX_RENEWALS, RENEWALS_NOTE, _renewals, _candidates,
    PLACEHOLDER_NOTE, PARTLY_NOTE, WEAKEST_PLACEHOLDER_NOTE, _needs_models, placeholder_ids,
    _add_placeholders, placeholder_note, _add_weakest
)
from backend.services.rbd.phases.analysis import (  # noqa: F401
    SIM_RANGE_NOTE, STANDBY_SIM_REASON, _plain_unit, _grid, _clean_curve, analyze_phases,
    analyze_for_owner, agent_summary
)
from backend.services.rbd.phases.script import (  # noqa: F401
    _MISSION_CODE, _covariate_comment, _phase_lines, COUNTED_EXPORT_NOTE, python_section
)
