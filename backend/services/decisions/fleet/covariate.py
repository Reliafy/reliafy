"""The forecast of a fleet on a regression or accelerated-life model.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from backend.schema import Fleet
from backend.services import alt as alt_service
from backend.services import models as models_service
from backend.services import fleet_strategy
from backend.services.strategy import StrategyError
from backend.errors import client_message, client_reason
from backend.optional import left_out

from backend.services.decisions.fleet.validation import item_rate, period_days
from backend.services.decisions.fleet.start import _lead
from backend.services.decisions.fleet.methods import INTERVAL_LEVEL, _forecast_single, _period_limits
from backend.services.decisions.fleet.stock import _spares_or_reason
from backend.services.decisions.fleet.life import _add_count_years


# Each item is forecast at its own conditions: covariate values for a
# regression model (load, site, duty), stress values for an ALT model. An
# item's own value wins, then the fleet's default, then (regression only) the
# model's default — the training-data mean of a numeric covariate, the most
# common level of a categorical one, as the model calculator uses.

def _live_covariate_model(db, fleet: Fleet, owners, model):
    """``(live model, fields, info)`` for a regression or ALT fleet, or
    ``(None, None, stale)`` when it can't be evaluated."""
    def stale(reason):
        return None, None, {"status": "stale", "reason": reason}

    if model is None:  # an ALT model
        doc = alt_service.get_model(db, fleet.model_id, owners)
        if doc is None:
            return stale("The linked ALT model no longer exists.")
        try:
            live = alt_service.get_live_model(db, doc.id, owners)
        except Exception:  # noqa: BLE001 - dataset gone, or the refit failed
            left_out("fleet._live_covariate_model")
            live = None
        if live is None:
            return stale("The linked ALT model can't be evaluated (its dataset is no longer available).")
        results = doc.results or {}
        stresses = results.get("stresses") or [
            {"column": c} for c in (doc.spec or {}).get("stress_cols") or []]
        fields = [{"name": s["column"], "label": s.get("label") or s["column"], "type": "number",
                   "default": None} for s in stresses]
        info = {"model_name": doc.name, "model_id": doc.id, "model_kind": "alt",
                "unit": results.get("unit", ""), "model_url": f"/models/alt/{doc.id}",
                "notice": results.get("no_finite_maximum")}
        return live, fields, info
    try:
        entry = models_service.get_live_model(db, model.id, owners)
    except Exception:  # noqa: BLE001 - dataset gone, or the refit failed
        left_out("fleet._live_covariate_model#2")
        entry = None
    if not entry or entry.get("model") is None:
        return stale("The linked regression model can't be evaluated (its dataset is no longer available).")
    results = model.results or {}
    info = {"model_name": model.name, "model_id": model.id, "model_kind": "regression",
            "unit": results.get("unit", ""), "model_url": f"/models/m/{model.id}",
            "notice": results.get("no_finite_maximum")}
    return entry["model"], list(entry.get("fields") or []), info


def _covariate_rows(fields: list, settings: dict, items: list) -> list[dict]:
    """Each item's covariate values (``{name: value}``, in the model's field
    order). Raises ``StrategyError`` naming what's missing or wrong."""
    defaults = settings.get("covariates") or {}
    known = [f["name"] for f in fields]
    given = set(defaults)
    for it in items:
        given |= set(it.get("covariates") or {})
    unknown = sorted(given - set(known))
    if unknown:
        raise StrategyError(
            f"Unknown covariate{'s' if len(unknown) != 1 else ''} {', '.join(unknown)}: this model takes "
            f"{', '.join(known) or 'none'}.")
    rows = []
    for it in items:
        own = it.get("covariates") or {}
        row = {}
        for f in fields:
            name, label = f["name"], f.get("label") or f["name"]
            if name in own:
                value = own[name]
            elif name in defaults:
                value = defaults[name]
            elif f.get("default") is not None:
                value = f["default"]
            else:
                raise StrategyError(f"Set {label} for the fleet, or for each item (“{it['name']}” has none).")
            if f.get("type") == "number":
                try:
                    value = float(value)
                except (TypeError, ValueError):
                    raise StrategyError(f"“{it['name']}”: {label} must be a number.") from None
                if not math.isfinite(value):
                    raise StrategyError(f"“{it['name']}”: {label} must be a finite number.")
            else:
                value = str(value)
                if f.get("options") and value not in f["options"]:
                    raise StrategyError(
                        f"“{it['name']}”: {label} must be one of {', '.join(map(str, f['options']))}.")
            row[name] = value
        rows.append(row)
    return rows


def _compute_covariate(db, fleet: Fleet, owners, model, item_periods: bool, spares_opts=None) -> dict:
    """The live first-failure forecast of a regression or ALT fleet."""
    live, fields, info = _live_covariate_model(db, fleet, owners, model)
    if live is None:
        return info
    if not fields:
        return {"status": "stale", "reason": "The linked model has no covariates to evaluate it at."}
    settings = fleet.settings or {}
    periods = int(settings.get("periods", 12))
    default_rate = float(settings.get("default_rate", 0) or 0)
    method = settings.get("method", "single")
    items = fleet.items or []
    kind = "an ALT" if info["model_kind"] == "alt" else "a regression"
    if method != "single":
        return {"status": "stale",
                "reason": f"The linked model is {kind} model: each item is forecast at its own conditions, "
                          "counting first failures. Switch this forecast to the 'first failures' method."}
    base = {
        "status": "ok",
        "method": method,
        "periods": periods,
        "period_label": settings.get("period_label", "months"),
        "model_name": info["model_name"],
        "model_id": info["model_id"],
        "model_kind": info["model_kind"],
        "model_url": info["model_url"],
        "unit": info["unit"],
        "n_items": len(items),
        "rate_source": settings.get("rate_source", "manual"),
        "covariate_fields": fields,
    }
    notes = []
    if info.get("notice"):
        notes.append(f"{info['notice'].get('message', '')} The forecast extrapolates from that fit, so "
                     "don't rely on it.".strip())
    try:
        rows = _covariate_rows(fields, settings, items)
    except StrategyError as exc:
        return {**base, "status": "stale", "reason": client_message(exc)}
    if not items:
        return {**base, "expected": 0.0, "interval": [0.0, 0.0], "interval_level": INTERVAL_LEVEL,
                "per_item": [], "per_period": [0.0] * periods,
                **({"warnings": notes} if notes else {})}

    chosen = [item_rate(it, default_rate, base["rate_source"]) for it in items]
    ages = np.array([float(it["current_use"]) for it in items])
    rates = np.array([rate for rate, _basis in chosen])
    names = [f["name"] for f in fields]
    if info["model_kind"] == "alt":
        Z = np.array([[row[n] for n in names] for row in rows], dtype=float).reshape(len(items), len(names))
    else:
        Z = pd.DataFrame(rows, columns=names)
    groups = fleet_strategy.count_years(periods, period_days(base["period_label"]))
    try:
        out = {**base, **_forecast_single(
            live, ages, rates, periods, items, Z=Z, item_periods=item_periods, unit=info["unit"],
            limits=_period_limits(settings, items, ages, rates, periods, _lead(settings)), year_groups=groups,
            lead=_lead(settings))}
    except StrategyError as exc:
        return {**base, "status": "stale", "reason": client_message(exc)}
    except Exception as exc:  # noqa: BLE001 - SurPyval refusing these values
        left_out("fleet._compute_covariate")
        reason = client_reason(exc, "the model refused these values", where="fleet forecast")
        return {**base, "status": "stale",
                "reason": f"The linked model couldn't be evaluated at these items' conditions: {reason}"}
    out.pop("_variance", None)
    _add_count_years(out, "first_failures", groups, settings)
    if notes:
        out["warnings"] = [*notes, *(out.get("warnings") or [])]
    for row, values, (rate, basis) in zip(out["per_item"], rows, chosen):
        row["covariates"] = values
        row["rate_used"] = rate
        row["rate_basis"] = basis
    if spares_opts:
        out["spares"] = _spares_or_reason(spares_opts, "single", live, ages, rates, periods, base["period_label"],
                                          Z=Z)
    return out
