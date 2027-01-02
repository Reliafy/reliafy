"""The live forecast of a saved fleet, whichever kind of model it runs on, and
the quick, unsaved spares forecast.
"""

from __future__ import annotations

import math
from datetime import date

from backend import log_facts
from backend.optional import noted
from backend.schema import Fleet
from backend.services import models as models_service
from backend.services.model_split import split_for_model

from backend.services.decisions.fleet.validation import (
    FleetValidationError,
    _clean_items,
    _clean_settings,
    _optional_number,
    item_count,
    unit_count,
)
from backend.services.decisions.fleet.start import _with_start
from backend.services.decisions.fleet import life as _life
from backend.services.decisions.fleet.life import _LIFE_MEMO, _LIFE_RESULT_KEYS, _LifeInputs
from backend.services.decisions.fleet.covariate import _compute_covariate
from backend.services.decisions.fleet.repairable import _compute_recurrent


@log_facts.logged("calculation", log_facts.only("fleet_forecast"))
def compute(db, fleet: Fleet, owners, *, item_periods: bool = False, spares_opts: dict | None = None,
            today: date | None = None) -> dict:
    """The live forecast for a fleet (never stored), from its start date
    (``settings.start_date``; today, in the workspace's time zone, when unset).
    A later start counts only what happens from that day: items keep running,
    failing and being replaced (or repaired) from today until then.

    ``item_periods`` adds each item's cumulative chance of failing by the end
    of every period (first-failures forecasts only). ``spares_opts`` (the
    fleet's spares settings, or a what-if) adds ``spares``: how many of the
    replacement part to hold (#31).

    An item with a ``count`` stands for that many identical units: each unit
    is forecast on its own (so nothing is scaled or approximated), and the
    item's row adds its units' expected failures up. ``prob_any`` stays one
    unit's chance."""
    fleet_at, start = _with_start(db, fleet, today)
    if fleet_at is None:
        return start
    fleet = fleet_at
    items = fleet.items or []
    if all(item_count(it) == 1 for it in items):
        out = _compute(db, fleet, owners, item_periods=item_periods, spares_opts=spares_opts)
    else:
        units = [it for it in items for _ in range(item_count(it))]
        out = _collapse_units(_compute(db, fleet.model_copy(update={"items": units}), owners,
                                       item_periods=item_periods, spares_opts=spares_opts), items)
    if out.get("status") == "ok":
        out = {**out, "start_date": start["start_date"]}
        if start.get("warning"):
            out["warnings"] = [start["warning"], *(out.get("warnings") or [])]
        carried = start.get("carried")
        if carried:
            # Each row says the day its use was entered and its use today, as the forecast took it.
            out["use_as_at"] = carried["as_at"]
            for row in out.get("per_item") or []:
                moved = carried["items"].get(row.get("id"))
                if moved:
                    row.update({"use_as_at": moved["as_at"], "use_now": moved["use_now"]})
    return out


def _collapse_units(out: dict, items: list[dict]) -> dict:
    """A forecast of expanded units back to one row per item: expected
    failures added up, everything else (one unit's chance, its rate) kept."""
    rows = out.get("per_item")
    if not rows:
        return out
    by_id: dict = {}
    for row in rows:
        key = row.get("id")
        if key not in by_id:
            by_id[key] = dict(row)
        elif row.get("expected") is not None:
            by_id[key]["expected"] = (by_id[key].get("expected") or 0.0) + row["expected"]
    collapsed = []
    for it in items:
        row = by_id.get(it.get("id"))
        if row is None:
            continue
        if item_count(it) > 1:
            row["count"] = item_count(it)
        collapsed.append(row)
    return {**out, "per_item": collapsed}


def _fit_covariance(db, model, owners, k: int) -> list | None:
    """A saved model's parameter covariance (k × k lists), or None: built from parameters, a fit
    with none, or a model whose live fit can't be read."""
    if not k or not getattr(model, "dataset_id", None):
        return None
    from backend.services.decisions.fleet import fit_spread

    try:
        entry = models_service.get_live_model(db, model.id, owners)
        live = (entry or {}).get("model")
        return fit_spread.covariance_of(live, k) if live is not None else None
    except Exception:  # noqa: BLE001 - no covariance: the ranges stay chance only
        noted("services.decisions.fleet.forecast._fit_covariance")
        return None


def _compute(db, fleet: Fleet, owners, *, item_periods: bool = False, spares_opts: dict | None = None) -> dict:
    kind = fleet.model_kind
    if kind == "recurrent":
        return _compute_recurrent(db, fleet, owners, spares_opts)
    if kind == "alt":
        return _compute_covariate(db, fleet, owners, None, item_periods, spares_opts)
    # "life" or "regression": a saved non-repairable model. Its own fit decides which
    # forecast runs, so a fleet stored as "life" on a model that is now a
    # regression model (or the reverse) still forecasts correctly.
    model = models_service.get_model(db, fleet.model_id, owners)
    if model is None:
        return {"status": "stale",
                "reason": "The linked non-repairable model no longer exists."}
    results = model.results or {}
    if results.get("kind") == "regression":
        return _compute_covariate(db, fleet, owners, model, item_periods, spares_opts)
    # The rest is a pure function of these inputs (seeded draws, no clock, no reads), so a
    # forecast already worked out for exactly them is handed back, not simulated again.
    life_results = {k: results.get(k) for k in _LIFE_RESULT_KEYS}
    # A mixture's parameters have no covariance: its ranges are chance only, given the model.
    cov = None if results.get("distribution_id") == "mixture" else _fit_covariance(
        db, model, owners, len(results.get("params") or []))
    if cov is not None:
        life_results["covariance"] = cov  # the ranges allow for the fit's uncertainty (fit_spread.py)
    life_results["split"] = split_for_model(db, model)  # said with the model's name, wherever the forecast is read
    inputs = _LifeInputs(model.id, model.name, life_results,
                         fleet.settings or {}, fleet.items or [], item_periods, spares_opts)
    return _LIFE_MEMO.get_or_compute(inputs.key(), lambda: _life._compute_life(inputs))


# Decisions › Forecasts › Spares forecast (Derryn, 23 Nov 2026: quick one-off work lives in the
# left menu's tools; the saved work for an asset lives in the Explorer). The same engine as a
# saved fleet's forecast (_compute_life, the spares answer), on a model picked or typed, a number
# of units at one age or a list of ages, a use rate and a replacement policy. Nothing is stored.

MAX_SCRATCH_UNITS = 2000


def _scratch_number(body: dict, key: str, label: str) -> float | None:
    value = _optional_number(body.get(key), label)
    return value


def scratch_forecast(body: dict) -> dict:
    """{distribution_id, params, extras?, unit?, name?, units?, ages (one or a list), rate (use per
    period, in the model's unit), periods, period_label, strategy (run_to_failure | age),
    replace_at?, failure_cost?, planned_cost?, planned_hours?, corrective_hours?, spare_cost?,
    spares?}: the forecast a fleet with those items and settings would show, worked out once and
    not saved, with its three answers: spares (the parts, and how many to hold), labour hours
    (planned task hours plus corrective hours) and costs (planned plus corrective plus spares),
    each by period with its 90% two-sided range from the same simulated runs."""
    body = body or {}
    distribution_id = body.get("distribution_id")
    if not distribution_id or not body.get("params"):
        raise FleetValidationError("Pick a saved model, or choose a distribution and type its parameters.")
    raw_ages = body.get("ages")
    if raw_ages in (None, "", []):
        raise FleetValidationError("Give the units' age now: one age for them all, or one per unit.")
    ages = raw_ages if isinstance(raw_ages, list) else [raw_ages]
    try:
        ages = [float(a) for a in ages]
    except (TypeError, ValueError):
        raise FleetValidationError("Each age must be a number, in the model's unit.") from None
    if any(not math.isfinite(a) or a < 0 for a in ages):
        raise FleetValidationError("An age can't be negative.")
    if len(ages) == 1:
        try:
            raw = body.get("units")
            units = 1 if raw in (None, "") else int(raw)
        except (TypeError, ValueError):
            raise FleetValidationError("The number of units must be a whole number.") from None
        if units < 1:
            raise FleetValidationError("The number of units must be at least 1.")
        items = [{"name": "Each unit", "current_use": ages[0], "count": units}] if units > 1 else [
            {"name": "Unit 1", "current_use": ages[0]}]
    else:
        items = [{"name": f"Unit {i + 1}", "current_use": a} for i, a in enumerate(ages)]
    items = _clean_items(items)
    if unit_count(items) > MAX_SCRATCH_UNITS:
        raise FleetValidationError(f"A quick forecast takes up to {MAX_SCRATCH_UNITS:,} units: save a fleet for more.")
    failure_cost = _scratch_number(body, "failure_cost", "The cost of a failure")
    planned_cost = _scratch_number(body, "planned_cost", "The cost of a planned replacement")
    planned_hours = _scratch_number(body, "planned_hours", "The hours a planned replacement takes")
    corrective_hours = _scratch_number(body, "corrective_hours", "The hours a failure takes to put right")
    spare_cost = _scratch_number(body, "spare_cost", "The cost of a spare")
    base = {"periods": body.get("periods", 12), "period_label": body.get("period_label") or "months",
            "default_rate": body.get("rate", 0), "method": "renewals",
            "strategy": body.get("strategy") or "run_to_failure", "replace_at": body.get("replace_at"),
            "spares": body.get("spares"), "period_days": body.get("period_days")}
    results = {"params": body.get("params"), "distribution_id": distribution_id,
               "extras": body.get("extras") or None, "unit": body.get("unit") or ""}
    units_list = [it for it in items for _ in range(item_count(it))]
    name = str(body.get("name") or "Typed parameters")[:120]

    def run(per_failure, per_planned, spares=True):
        # The same seeded runs every time, so each answer counts the same failures and replacements.
        settings = _clean_settings({**base, "failure_cost": per_failure, "planned_cost": per_planned,
                                    **({} if spares else {"spares": None})})
        inputs = _LifeInputs(None, name, results, settings, units_list, False, settings.get("spares"))
        return settings, _collapse_units(_LIFE_MEMO.get_or_compute(inputs.key(), lambda: _life._compute_life(inputs)), items)

    settings, out = run(failure_cost, planned_cost)
    out = {**out, "settings": settings, "items": items, "saved": False}
    st = out.get("strategy")
    if out.get("status") != "ok" or not st:
        return out
    age = st.get("kind") == "age"
    views = {"spares": {"spare_cost": spare_cost}}
    # Labour hours: each failure's corrective hours, each planned replacement's task hours.
    if corrective_hours is not None or (age and planned_hours is not None):
        _s, h = run(corrective_hours if corrective_hours is not None else 0.0, planned_hours if age else None, spares=False)
        hs = h.get("strategy") or {}
        views["hours"] = {"planned_hours": planned_hours if age else None, "corrective_hours": corrective_hours,
                          "total": (hs.get("total") or {}).get("cost"),
                          "per_period": [{"period": r["period"], "hours": r.get("cost"),
                                          "planned": r["planned"]["expected"] * (planned_hours or 0.0) if age else 0.0,
                                          "corrective": r["failures"]["expected"] * (corrective_hours or 0.0)}
                                         for r in hs.get("per_period") or []],
                          "yearly": [{**{k: y[k] for k in ("year", "from_period", "to_period", "complete")}, "hours": y.get("cost")}
                                     for y in hs.get("yearly") or []] or None}
    else:
        views["hours"] = None
    # Costs: planned work, corrective work and the spares each uses.
    if any(v is not None for v in (failure_cost, spare_cost)) or (age and planned_cost is not None):
        fc, pc, sc = failure_cost or 0.0, planned_cost or 0.0, spare_cost or 0.0
        _s, c = run(fc + sc, (pc + sc) if age else None, spares=False)
        cs = c.get("strategy") or {}
        views["costs"] = {"failure_cost": failure_cost, "planned_cost": planned_cost if age else None, "spare_cost": spare_cost,
                          "total": (cs.get("total") or {}).get("cost"),
                          "per_period": [{"period": r["period"], "cost": r.get("cost"),
                                          "planned": r["planned"]["expected"] * pc if age else 0.0,
                                          "corrective": r["failures"]["expected"] * fc,
                                          "spares": r["parts"]["expected"] * sc}
                                         for r in cs.get("per_period") or []],
                          "yearly": [{**{k: y[k] for k in ("year", "from_period", "to_period", "complete")}, "cost": y.get("cost")}
                                     for y in cs.get("yearly") or []] or None}
    else:
        views["costs"] = None
    return {**out, "views": views}
