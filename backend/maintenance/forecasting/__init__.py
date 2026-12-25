"""The forecast on a position: the position and everything under it, by calendar period.

Tasks on dates, work and operating hours per period, and expected failures and their cost with
a 90% range. RePyability computes every number (``repyability.schedule``); this package gathers
the records it needs and labels the answers. Nothing is stored.

* :mod:`.windows` — the limits and words, the horizon, the positions under the one opened, and
  how numbers, money and days are written.
* :mod:`.hours` — the map between dates and operating hours for one position.
* :mod:`.tasks` — tasks on dates.
* :mod:`.lives` — the life models in use on a position and what its tasks do to them.
* :mod:`.failures` — expected failures and their cost from one life model, and their ranges.
* :mod:`.costs` — planned cost by kind, visits, and the prompts for what's missing.
* :mod:`.position` — ``position_forecast``, the forecast itself.

The names below are the ones code outside the package uses. ``backend.maintenance.position_forecast``
is the earlier path and still gives every name.
"""

from backend.maintenance.forecasting.windows import (  # noqa: F401
    CONTINUOUS_NOTE, MAX_MONTHS, MAX_POSITIONS, MAX_ROWS, RANGE_LEVEL, RANGE_WORDS, _money, _num, _short, _subtree,
    horizon, window_start,
)
from backend.maintenance.forecasting.hours import _hours_map  # noqa: F401
from backend.maintenance.forecasting.tasks import _lib_task, _task_rows  # noqa: F401
from backend.maintenance.forecasting.lives import _in_life_unit, _lives_on, _lives_served  # noqa: F401
from backend.maintenance.forecasting.failures import _model_forecast, _sum_range  # noqa: F401
from backend.maintenance.forecasting.costs import _explorer_link, _planned_split, _split_each, visit_list  # noqa: F401
from backend.maintenance.forecasting.position import position_forecast, served_modes  # noqa: F401
