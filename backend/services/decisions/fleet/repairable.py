"""The forecast of a fleet of repairable items, on a recurrent-event model:
every failure is counted.
"""

from __future__ import annotations

import hashlib
import json

import numpy as np

from backend.schema import Fleet
from backend.services import recurrent as recurrent_service
from backend.services import fleet_strategy
from backend.optional import left_out

from backend.services.decisions.fleet.validation import item_rate, period_days
from backend.services.decisions.fleet.start import _lead
from backend.services.decisions.fleet.methods import INTERVAL_LEVEL
from backend.services.decisions.fleet.stock import _spares_or_reason
from backend.services.decisions.fleet.memo import _Memo
from backend.services.decisions.fleet.life import _add_count_years


REPAIRABLE_NOTE = (
    "Every failure is counted: each item is a repairable system, repaired to the state it was in just before "
    "the failure (minimal repair), so its failures follow the model's Poisson process. An item at age a expects "
    "Λ(a + u) − Λ(a) failures over u more use; the fleet's count is Poisson.")


REPAIRABLE_FAMILIES = (
    "A fleet forecast can't use a covariate (proportional intensity) model yet: each item would need its "
    "covariate values. Use a minimal-repair or imperfect-repair model of the same data.")

RENEWAL_NOTE = (
    "Every failure is counted: each item is a repairable system whose repairs restore part of its age, as the "
    "imperfect-repair model estimates, so its future depends on its own history; each item is simulated from "
    "its state.")


def _compute_recurrent(db, fleet: Fleet, owners, spares_opts=None) -> dict:
    """The live forecast of a fleet running on a recurrent-event model."""
    doc = recurrent_service.get_model(db, fleet.model_id, owners)
    if doc is None:
        return {"status": "stale", "reason": "The linked recurrent model no longer exists."}
    try:
        live = recurrent_service.get_live_model(db, doc.id, [*owners, doc.owner_id])
    except Exception:  # noqa: BLE001 - dataset gone / no longer fits
        left_out("fleet._compute_recurrent")
        return {"status": "stale",
                "reason": "The linked recurrent model can't be evaluated (its dataset may have been deleted)."}
    if live is None:
        return {"status": "stale", "reason": "The linked recurrent model can't be evaluated."}
    family = (doc.results or {}).get("family", "nhpp")
    if family == "regression":
        return {"status": "stale", "reason": REPAIRABLE_FAMILIES}
    # The rest reads only these, and the live fit (the same object until it is fitted again):
    # a forecast already worked out for exactly them is handed back.
    raw = json.dumps([doc.id, doc.name, family, ((doc.results or {}).get("model") or {}).get("name"),
                      (doc.results or {}).get("unit", ""), fleet.settings or {}, fleet.items or [], spares_opts],
                     sort_keys=True, default=str)
    return _REPAIRABLE_MEMO.get_or_compute(
        f"{id(live)}:{hashlib.sha256(raw.encode()).hexdigest()}",
        lambda: _compute_repairable(doc, live, family, fleet.settings or {}, fleet.items or [], spares_opts),
        same=live)


_REPAIRABLE_MEMO = _Memo(64)


def _compute_repairable(doc, live, family: str, settings: dict, items: list, spares_opts) -> dict:
    """A repairable fleet's forecast from its model's live fit and its own settings and items."""
    periods = int(settings.get("periods", 12))
    default_rate = float(settings.get("default_rate", 0) or 0)
    base = {
        "status": "ok",
        "method": "repairable",
        "model_kind": "recurrent",
        "periods": periods,
        "period_label": settings.get("period_label", "months"),
        "model_name": doc.name,
        "model_id": doc.id,
        "model": ((doc.results or {}).get("model") or {}).get("name"),
        "unit": (doc.results or {}).get("unit", ""),
        "n_items": len(items),
        "rate_source": settings.get("rate_source", "manual"),
        "interval_level": INTERVAL_LEVEL,
        "family": family,
        "note": RENEWAL_NOTE if family == "renewal" else REPAIRABLE_NOTE,
    }
    if not items:
        return {**base, "expected": 0.0, "interval": [0.0, 0.0], "per_item": [],
                "per_period": [0.0] * periods, "per_period_interval": [[0.0, 0.0]] * periods}
    chosen = [item_rate(it, default_rate, base["rate_source"]) for it in items]
    ages = np.array([float(it["current_use"]) for it in items])
    rates = np.array([rate for rate, _basis in chosen])
    services = [it.get("next_service_at") for it in items]
    groups = fleet_strategy.count_years(periods, period_days(base["period_label"]))
    lead = _lead(settings)
    if lead > 0 and family == "renewal":
        return {**base, "status": "stale",
                "reason": "A start date after today isn't available for an imperfect-repair model yet: each item's "
                          "state at the start depends on its repairs until then. Start the forecast today, or use a "
                          "minimal-repair model."}
    out = {**base, **forecast_repairable(live, ages, rates, periods, items, services, year_groups=groups,
                                         lead=lead)}
    _add_count_years(out, "repairable", groups, settings)
    for row, (rate, basis) in zip(out["per_item"], chosen):
        row["rate_used"] = rate
        row["rate_basis"] = basis
    if spares_opts and family == "renewal":
        out["spares"] = {"status": "error", "reason": "Spares from an imperfect-repair model aren't available yet: "
                                                      "use the forecast's range, or a minimal-repair model."}
    elif spares_opts:
        out["spares"] = _spares_or_reason(spares_opts, "repairable", live, ages, rates, periods,
                                          base["period_label"],
                                          weights=[r.get("rate_factor", 1.0) for r in out["per_item"]])
    return out


_FORECAST_GROUPS = 16  # kept for callers and tests; every rate is now one vectorised pass


def forecast_repairable(model, ages, rates, periods: int, items, services=None, names=None,
                        year_groups=None, lead: float = 0.0) -> dict:
    """Expected failures of repairable items under a recurrent-event fit.

    A minimal-repair (Poisson-process) model: item ``i`` at age ``a_i`` using
    ``r_i`` per period expects ``w_i·(Λ(a_i + k·r_i) − Λ(a_i))`` failures
    within ``k`` periods, ``w_i`` its rate factor from its own history when
    its name is a system in the model's data (else 1). An imperfect-repair
    model: simulated from each item's state. The ranges carry the fit's own
    uncertainty as well as chance (:mod:`backend.recurrent_forecast`); a
    model built from parameters has only chance (Poisson). ``services[i]``
    (the age the item is next serviced at, or None) adds its chance of at
    least one failure before then, ``1 − exp(−w·(Λ(s) − Λ(a)))``. ``lead``: the
    forecast starts that many periods after today; a minimal repair leaves an
    item as old as it was, so from the start it is ``a_i + lead·r_i`` old
    whatever failed before then (minimal-repair models only)."""
    from backend import recurrent_forecast as rf

    ages = np.asarray(ages, dtype=float)
    rates = np.asarray(rates, dtype=float)
    k = ages.size
    names = list(names) if names is not None else [it.get("name") for it in items]
    renewal = type(model).__name__ == "RenewalModel"
    if lead > 0 and renewal:
        raise ValueError("A start after today needs a minimal-repair model.")
    at_start = ages + rates * float(lead) if lead > 0 else ages
    core = (rf.renewal_forecast if renewal else rf.nhpp_forecast)(model, at_start, rates, periods, names=names,
                                                                  year_groups=year_groups)
    per_item = []
    for i, it in enumerate(items):
        row = {"id": it["id"], **core["per_item"][i]}
        s = (services or [None] * k)[i]
        if s is not None:
            s = float(s)
            row["next_service_at"] = s
            if s <= ages[i]:
                row["service_overdue"] = True
                row["expected_before_service"] = row["prob_before_service"] = None
            elif renewal:
                row["expected_before_service"] = row["prob_before_service"] = None
            else:
                with np.errstate(all="ignore"):
                    lam = np.asarray(model.cif(np.array([ages[i], s])), dtype=float)
                m_s = float(lam[1] - lam[0]) * row.get("rate_factor", 1.0) if np.all(np.isfinite(lam)) else None
                row["expected_before_service"] = m_s
                row["prob_before_service"] = float(-np.expm1(-m_s)) if m_s is not None else None
        per_item.append(row)
    return {
        "expected": core["expected"],
        "interval": core["interval"],
        "per_item": per_item,
        "per_period": core["per_period"],
        "per_period_interval": core["per_period_interval"],
        "interval_method": core["interval_method"],
        "units": core["units"],
        **({"yearly_interval": core["yearly_interval"]} if core.get("yearly_interval") is not None else {}),
    }
