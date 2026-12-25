"""Decision-support tools for reliability engineering ("Strategy").

Built on SurPyval + RePyability:

* ``optimal_replacement`` — the age-based preventive-replacement interval that
  minimises the long-run cost rate given planned vs. unplanned costs, with the
  saving versus a run-to-failure policy.
* ``compare_two`` — put two models side by side on the decision metrics.
* ``failure_finding`` — the inspection interval for a hidden failure.
"""

from __future__ import annotations

from backend.services.decisions.strategy.common import (
    StrategyError,
    _model_from_params,
    _param_bounds,
    fmt_num,
)
from backend.services.decisions.strategy.replacement import (
    _MIN_SAVING,
    optimal_replacement,
)
from backend.services.decisions.strategy.replacement_options import (
    replacement_options,
)
from backend.services.decisions.strategy.compare import (
    compare_headline,
    compare_two,
    with_life_bounds,
)
from backend.services.decisions.strategy.failure_finding import (
    failure_finding,
)
from backend.services.decisions.strategy.demonstration import (
    _DEMO_MAX_FAILURES,
    _blank,
    _demo_count,
    _demo_positive,
    _demo_prob,
    _pct,
    _time_phrase,
    demonstration_test,
)

__all__ = [
    "StrategyError",
    "_DEMO_MAX_FAILURES",
    "_MIN_SAVING",
    "_blank",
    "_demo_count",
    "_demo_positive",
    "_demo_prob",
    "_model_from_params",
    "_param_bounds",
    "_pct",
    "_time_phrase",
    "compare_headline",
    "compare_two",
    "demonstration_test",
    "failure_finding",
    "fmt_num",
    "optimal_replacement",
    "replacement_options",
    "with_life_bounds",
]
