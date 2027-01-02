"""Fleet failure forecasting.

A fleet is a set of in-service items running against one saved model.
Each item has its accumulated use (in the model's time unit); the fleet sets
a horizon (N periods, e.g. 12 months) and a default usage rate per period
(with per-item overrides). The forecast answers "how many failures should we
expect in that window?" two ways, user-selectable:

- ``single``  — each item fails at most once: the analytic conditional
  probability p = (F(a+u) − F(a)) / R(a), summed across the fleet, with the
  exact Poisson-binomial interval (``surpyval.forecast``, #234). Right for
  "which items are at risk". It also runs on a regression or ALT model, each
  item at its own covariates or stress, and can stop counting at a warranty
  limit.
- ``renewals`` — failed items are replaced and can fail again: Monte Carlo
  over conditional residual lives (T = qf(F(a) + U·R(a)) − a, then fresh
  lives), counting failures per period. Right for spares demand.

A fleet on a recurrent-event model (``model_kind`` "recurrent", #235) counts
every failure of repairable items instead: Poisson-process means from the
model's cumulative intensity, with Poisson intervals.

Like RCM evidence, the forecast is computed live on read from the referenced
model — never stored — so it always reflects the model's current fit.
"""

from __future__ import annotations

from backend.services.decisions.fleet.validation import (
    FleetNotFound,
    FleetValidationError,
    MAX_ITEMS,
    MAX_UNITS,
    MODEL_COLLECTIONS,
    _clean_items,
    _clean_settings,
    _clean_spares,
    clean_start_date,
    item_count,
    period_days,
    unit_count,
)
from backend.services.decisions.fleet.methods import (
    _cond_prob,
    _forecast_renewals,
)
from backend.services.decisions.fleet.store import (
    create_fleet,
    delete_fleet,
    change_model,
    duplicate_fleet,
    get_fleet,
    headline,
    list_fleets,
    model_stamp,
    models_changed_at,
    rename_fleet,
    replace_items,
)
from backend.services.decisions.fleet.forecast import (
    MAX_SCRATCH_UNITS,
    compute,
    scratch_forecast,
)

__all__ = [
    "FleetNotFound",
    "FleetValidationError",
    "MAX_ITEMS",
    "MAX_SCRATCH_UNITS",
    "MAX_UNITS",
    "MODEL_COLLECTIONS",
    "_clean_items",
    "_clean_settings",
    "_clean_spares",
    "_cond_prob",
    "_forecast_renewals",
    "clean_start_date",
    "compute",
    "create_fleet",
    "delete_fleet",
    "change_model",
    "duplicate_fleet",
    "get_fleet",
    "headline",
    "item_count",
    "list_fleets",
    "model_stamp",
    "models_changed_at",
    "period_days",
    "rename_fleet",
    "replace_items",
    "scratch_forecast",
    "unit_count",
]
