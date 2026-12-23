"""The forecast on a position: the position and everything under it, by calendar period.

The Explorer's Maintenance tab (its Forecast view), ``maintenance get.forecast`` and
``GET /api/maintenance/positions/{id}/forecast`` all read this. In plain words, for
the position and every position inside it (inside the asset opened, ``root``):

* **tasks on dates:** each task's due dates from today to the horizon. Calendar
  tasks by their interval or pattern; tasks by use through the position's
  operating plan (its own or the nearest above, inside the asset) anchored on the
  counter's latest reading, else the counter's recent rate. Each says which.
* **work per period:** how many tasks, their labour hours (the LSA's labour) and
  their planned cost (each task's cost each time).
* **operating hours per period:** the position's own (its plan as it really is, set
  runs first, or its hours counter's rate), and each position inside it with hours of
  its own (``hours_by_position``), so the map from dates to hours can be checked.
* **expected failures and their cost per period, with a 90% range** (the 5th to
  95th percentile of outcomes), from the life model in use on each position with
  an item fitted. A life in operating hours is laid on the calendar through the
  same map as the tasks by use; a life in calendar time runs on the calendar.

RePyability computes every number (``repyability.schedule``: ``Task.due``,
``work_by_period``, ``DutyPlan.forecast``, ``failures_by_period``); this module
gathers the records it needs and labels the answers. It assumes each task is done
on its due date (an interval counts again from then; a pattern keeps its dates)
and a failed item is replaced at once with a like one. Expected values add up over
positions; the range of a sum assumes the positions fail independently, and says
so. Nothing is stored, nothing is written as a reading.

The code is in :mod:`backend.maintenance.forecasting`; this module is the earlier path and gives every
name it had.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta  # noqa: F401

import numpy as np  # noqa: F401
from dateutil.relativedelta import relativedelta  # noqa: F401

from backend.maintenance import service as svc  # noqa: F401
from backend.maintenance.service import Invalid, Maintenance  # noqa: F401
from backend.maintenance.forecasting.windows import (  # noqa: F401
    PERIODS, MAX_MONTHS, CONTINUOUS_NOTE, ASSUMES_24H, MAX_ROWS, MAX_POSITIONS, MAX_TASKS, RANGE_LEVEL, RANGE_WORDS,
    SAMPLES, _MONTHS_OF, _LIB_UNITS, horizon, _check, window_start, _until, _subtree, _num, _money, _short,
)
from backend.maintenance.forecasting.hours import (  # noqa: F401
    _carry, _hours_map, _counters_below, _anchor_words, _period_hours, _own_hours,
)
from backend.maintenance.forecasting.tasks import (  # noqa: F401
    _labour_hours, _limit, _limit_of, _lib_task, _task_rows,
)
from backend.maintenance.forecasting.lives import (  # noqa: F401
    _cost_per_failure, _lives_on, class_link, _lives_served, _mode_tasks, _in_life_unit, _pf_of, _task_effects,
)
from backend.maintenance.forecasting.failures import (  # noqa: F401
    _Credited, _model_forecast, _own_hours_note, _NoCost, _none_of, _no_failure, _pct, _sum_range,
)
from backend.maintenance.forecasting.counts import AtAges, _count_at, _Windows, by_windows  # noqa: F401
from backend.maintenance.forecasting.costs import (  # noqa: F401
    _split_each, _planned_split, _visits, visit_list, _cost_basis_words, _explorer_link, _prompts,
)
from backend.maintenance.forecasting.position import (  # noqa: F401
    served_modes, position_forecast, later_words, _answer,
)
