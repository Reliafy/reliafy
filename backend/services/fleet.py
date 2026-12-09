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

import copy
import hashlib
import json
import math
import re
import threading
import uuid
from collections import OrderedDict
from datetime import date

import numpy as np
import pandas as pd
import surpyval

from backend.db import from_doc, to_doc
from backend.schema import FLEET_MODEL_COLLECTIONS, FLEET_MODEL_KINDS, Fleet
from backend.services import access
from backend.services import alt as alt_service
from backend.services import models as models_service
from backend.services import recurrent as recurrent_service
from backend.services import fleet_strategy
from backend.services import spares
from backend.services import time_zones
from backend.services.strategy import _model_from_params, StrategyError
from backend.fitting import surpyval_extras
from backend.units import unit_in_text
from backend.errors import client_message, client_reason
from backend.warn_capture import ignore_warnings
from backend.services.access import list_query as _list_query
from backend.optional import left_out


class FleetNotFound(KeyError):
    """Raised when a fleet id is unknown / not visible."""


class FleetValidationError(ValueError):
    """Raised when fleet input fails validation (HTTP 422)."""


METHODS = ("renewals", "single")
# What a fleet's model_id is (Fleet.model_kind, see backend.schema): a plain
# life distribution, a regression non-repairable model or an ALT model (first failures,
# each item at its own covariates or stress, #234), or a recurrent-event
# (repairable-system) model whose every failure is counted (#235).
MODEL_KINDS = FLEET_MODEL_KINDS
MODEL_COLLECTIONS = FLEET_MODEL_COLLECTIONS  # the collection each kind's model_id lives in
# The repairable forecast's interval: P5–P95 (90% two-sided, backend.levels), as the life-model forecasts report.
_LEVELS = (0.05, 0.95)
RATE_SOURCES = ("manual", "estimated")

# Per-item fields maintained by the ingest API's rate estimator (never taken
# from client input; carried over when the items are replaced from the UI).
ESTIMATE_KEYS = ("last_reading_use", "last_reading_at", "latest_read_at",
                 "estimated_rate", "estimated_rate_n")

# Wall-clock length of one period, in days, for the recognised period labels
# (singular or plural, any case). Other labels can't convert elapsed time to
# periods, so no usage rate is estimated for them.
PERIOD_DAYS = {
    "day": 1.0,
    "week": 7.0,
    "month": 30.4375,
    "quarter": 91.3125,
    "year": 365.25,
}


def period_days(label) -> float | None:
    """Days per period for a period label, or None when unrecognised."""
    key = str(label or "").strip().lower()
    if key in PERIOD_DAYS:
        return PERIOD_DAYS[key]
    if key.endswith("s") and key[:-1] in PERIOD_DAYS:
        return PERIOD_DAYS[key[:-1]]
    return None


def item_rate(item: dict, default_rate: float, rate_source: str) -> tuple[float, str]:
    """(usage per period, basis) for one item.

    ``estimated`` uses the item's API-estimated rate when it has one, then
    falls back like ``manual``: the item's explicit rate, then the fleet
    default.
    """
    if (rate_source == "estimated" and (item.get("estimated_rate_n") or 0) >= 1
            and item.get("estimated_rate") is not None):
        return float(item["estimated_rate"]), "estimated"
    if item.get("rate") is not None:
        return float(item["rate"]), "manual"
    return float(default_rate), "default"

_SIMS = 2000
_MAX_DRAWS = 2_000_000  # items × sims ceiling — clamp sims for huge fleets


# ---- Validation ----------------------------------------------------------------

_PERIOD_LABEL_RE = re.compile(r"[A-Za-z][A-Za-z -]{0,23}")


def _clean_settings(settings) -> dict:
    settings = settings or {}
    try:
        horizon = float(settings.get("periods", 12))
    except (TypeError, ValueError):
        raise FleetValidationError("The horizon must be a number of periods.")
    # The forecast is counted period by period, so the horizon is a whole number of them (SPC-J01:
    # 2.3 months read "must be numbers"); a shorter step is a shorter period.
    if not math.isfinite(horizon) or abs(horizon - round(horizon)) > 1e-9:
        raise FleetValidationError(
            "The horizon is a whole number of periods (1 to 120). For part of a period, pick a shorter "
            "Period, such as weeks or days.")
    periods = int(round(horizon))
    try:
        default_rate = float(settings.get("default_rate", 0))
    except (TypeError, ValueError):
        raise FleetValidationError("The usage rate must be a number.")
    if not 1 <= periods <= 120:
        raise FleetValidationError("The horizon must be between 1 and 120 periods.")
    if default_rate < 0:
        raise FleetValidationError("The usage rate can't be negative.")
    method = settings.get("method", "renewals")
    if method not in METHODS:
        raise FleetValidationError(f"Unknown forecast method '{method}'.")
    label = str(settings.get("period_label") or "months").strip() or "months"
    # A period is a word (months, weeks, or a unit of use such as cycles), never a date
    # or a number: one typed there read "Usage per 6 Dec 2026" across the page.
    if not _PERIOD_LABEL_RE.fullmatch(label):
        raise FleetValidationError(
            f"'{label[:24]}' isn't a period: use a word such as days, weeks, months, quarters or years.")
    rate_source = settings.get("rate_source") or "manual"
    if rate_source not in RATE_SOURCES:
        raise FleetValidationError(f"Unknown usage-rate source '{rate_source}'.")
    out = {
        "periods": periods,
        "period_label": label[:24],
        "default_rate": default_rate,
        "method": method,
        "rate_source": rate_source,
    }
    # #234: fleet-wide covariate values and a warranty limit, only when set
    # (a fleet without them keeps exactly the settings it had).
    covariates = _clean_covariates(settings.get("covariates"), "The fleet")
    if covariates:
        out["covariates"] = covariates
    for key, what in (("warranty_use", "use"), ("warranty_periods", "periods")):
        value = _optional_number(settings.get(key), f"The warranty limit ({what})")
        if value is not None:
            out[key] = value
    # The day the horizon starts (a calendar-year budget from 1 Jan), only when set:
    # unset, it starts today.
    start = clean_start_date(settings.get("start_date"))
    if start:
        out["start_date"] = start
    # #31: the replacement part's spares question, only when asked.
    spares_settings = _clean_spares(settings.get("spares"))
    if spares_settings:
        out["spares"] = spares_settings
    # Run to failure or planned replacement at an age, with prices: only when set.
    try:
        out.update(fleet_strategy.clean({**settings, "method": method}))
    except fleet_strategy.StrategyInputError as exc:
        raise FleetValidationError(str(exc)) from None
    return out


MAX_COVARIATES = 20
MAX_START_YEARS = 5  # how far ahead a forecast's start date may be


def clean_start_date(value) -> str | None:
    """A forecast's start date as stored (an ISO day), or None for today."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        day = date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        raise FleetValidationError("The start date is a day, like 2027-01-01.") from None
    return day.isoformat()


def _with_start(db, fleet: Fleet, today: date | None = None):
    """(fleet, start) for a forecast: the fleet with ``_lead`` in its settings (the
    periods from today to its start date, 0 when it starts today) and ``start``
    (``{"start_date", "warning"?}``), or (None, a stale answer) when the start
    can't be counted in the fleet's periods."""
    settings = fleet.settings or {}
    if today is None:
        today = time_zones.today(time_zones.of_owner(db, fleet.owner_id))
    raw = settings.get("start_date")
    if not raw:
        return fleet, {"start_date": today.isoformat()}
    try:
        start = date.fromisoformat(str(raw)[:10])
    except ValueError:
        return fleet, {"start_date": today.isoformat()}
    if start <= today:
        info = {"start_date": today.isoformat()}
        if start < today:
            # The items' use was entered for that start (or on the day it was last changed, when
            # later): carried to today at each item's rate, so the window and the ages agree.
            fleet, carried = _carry_use(fleet, start, today)
            info["warning"] = (f"The start date ({start.isoformat()}) has passed, so the forecast starts "
                               f"today ({today.isoformat()}). {carried['text']}")
            info["carried"] = carried
        return fleet, info
    days = (start - today).days
    if days > MAX_START_YEARS * 366:
        return None, {"status": "stale",
                      "reason": f"The start date is at most {MAX_START_YEARS} years ahead."}
    per = period_days(settings.get("period_label", "months"))
    if per is None:
        return None, {"status": "stale",
                      "reason": "A start date after today needs periods that are a length of time (days, weeks, "
                                "months, quarters or years)."}
    lead = days / per
    return fleet.model_copy(update={"settings": {**settings, "_lead": lead}}), {"start_date": start.isoformat()}


def item_use_as_at(item: dict) -> date | None:
    """The day an item's current use was entered (``use_as_at``, set when it's saved) or last read
    through the API (``latest_read_at``), the later of the two; None when neither is stored."""
    days = []
    for key in ("use_as_at", "latest_read_at"):
        raw = item.get(key)
        if not raw:
            continue
        try:
            days.append(date.fromisoformat(str(raw)[:10]))
        except ValueError:
            continue
    return max(days) if days else None


def _carry_use(fleet: Fleet, start: date, today: date):
    """(fleet, carried) when a saved start date has passed: each item's current use as at the day
    it was entered (``item_use_as_at``; the start date when none is stored) carried forward to
    today at the item's usage rate (and its time in service by the same periods). ``carried``:
    ``{"as_at"`` (the one day, or None when the items' days differ), ``"items"`` ({id: {as_at,
    use_now}}), ``"text"``}; nothing is carried with periods that aren't a length of time."""
    settings = fleet.settings or {}
    per = period_days(settings.get("period_label", "months"))
    default_rate = float(settings.get("default_rate", 0) or 0)
    rate_source = settings.get("rate_source") or "manual"
    items, rows, days = [], {}, set()
    for it in fleet.items or []:
        as_at = item_use_as_at(it) or start
        days.add(as_at)
        elapsed = max(0, (today - as_at).days)
        if per is None or elapsed == 0:
            items.append(it)
            continue
        periods = elapsed / per
        rate, _basis = item_rate(it, default_rate, rate_source)
        moved = {**it, "current_use": float(it.get("current_use") or 0.0) + rate * periods}
        if it.get("service_periods") is not None:
            moved["service_periods"] = float(it["service_periods"]) + periods
        items.append(moved)
        rows[it.get("id")] = {"as_at": as_at.isoformat(), "use_now": moved["current_use"]}
    one = next(iter(days)) if len(days) == 1 else None
    since = one.isoformat() if one else "the day each was entered"
    if per is None:
        text = (f"The items' current use is as at {since}, not carried forward: the periods aren't a "
                "length of time.")
    elif not rows:
        text = "The items' current use is as at today."
    else:
        text = f"Each item's current use is as at {since}, carried forward to today at its usage rate."
    carried = {"as_at": one.isoformat() if one else None, "items": rows, "text": text}
    return fleet.model_copy(update={"items": items}), carried


def _lead(settings: dict) -> float:
    """The periods from today to the forecast's start (set by :func:`_with_start`)."""
    return float((settings or {}).get("_lead") or 0.0)


def _optional_number(value, label: str) -> float | None:
    """A non-negative number, or None for blank."""
    if value is None or value == "":
        return None
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise FleetValidationError(f"{label} must be a number.")
    if not math.isfinite(value) or value < 0:
        raise FleetValidationError(f"{label} must be a finite number, at least 0.")
    return value


def _clean_covariates(values, who: str) -> dict:
    """Covariate (or stress) values by name: numbers stay numbers, anything
    else is a category level; blanks are dropped (the default applies). Whether
    the names and values suit the model is checked when it is evaluated."""
    if values is None or values == "":
        return {}
    if not isinstance(values, dict):
        raise FleetValidationError(f"{who}: covariates must be an object of name: value.")
    if len(values) > MAX_COVARIATES:
        raise FleetValidationError(f"{who}: at most {MAX_COVARIATES} covariates.")
    out = {}
    for name, value in values.items():
        name = str(name).strip()[:80]
        if not name or value is None or (isinstance(value, str) and not value.strip()):
            continue
        if isinstance(value, bool):
            value = str(value).lower()
        if isinstance(value, (int, float)):
            if not math.isfinite(float(value)):
                raise FleetValidationError(f"{who}: '{name}' must be a finite number.")
            out[name] = float(value)
        else:
            out[name] = str(value).strip()[:120]
    return out


MAX_ITEMS = 500  # rows: an item can stand for many identical units (its count)
MAX_UNITS = 20_000  # units across every row: each is forecast on its own


def item_count(item: dict) -> int:
    """How many identical units an item stands for (same age, rate and
    conditions): 1 unless it says otherwise."""
    try:
        return max(1, int(item.get("count") or 1))
    except (TypeError, ValueError):
        return 1


def unit_count(items) -> int:
    """The units a fleet's items stand for: each item's count, added up."""
    return sum(item_count(it) for it in items or [])


def _clean_count(value, name: str) -> int | None:
    if value is None or value == "":
        return None
    try:
        count = float(value)
    except (TypeError, ValueError):
        raise FleetValidationError(f"'{name}': the number of units must be a whole number.")
    if not math.isfinite(count) or count < 1 or count != int(count):
        raise FleetValidationError(f"'{name}': the number of units must be a whole number of at least 1.")
    return int(count) if count > 1 else None


def _clean_items(items) -> list[dict]:
    if not isinstance(items, list):
        raise FleetValidationError("items must be a list.")
    if len(items) > MAX_ITEMS:
        raise FleetValidationError(
            f"A fleet is limited to {MAX_ITEMS} items. An item can stand for many identical units: "
            "give it the number of units instead of a row each.")
    out = []
    for item in items:
        name = str(item.get("name") or "").strip()
        if not name:
            raise FleetValidationError("Every item needs a name.")
        try:
            current = float(item.get("current_use", 0) or 0)
        except (TypeError, ValueError):
            raise FleetValidationError(f"'{name}': current use must be a number.")
        if current < 0:
            raise FleetValidationError(f"'{name}': current use can't be negative.")
        rate = item.get("rate")
        if rate is not None and rate != "":
            try:
                rate = float(rate)
            except (TypeError, ValueError):
                raise FleetValidationError(f"'{name}': the usage-rate override must be a number.")
            if rate < 0:
                raise FleetValidationError(f"'{name}': the usage rate can't be negative.")
        else:
            rate = None
        nid = item.get("id")
        cleaned = {
            "id": nid if isinstance(nid, str) and nid.strip() else uuid.uuid4().hex,
            "name": name,
            "current_use": current,
            "rate": rate,
        }
        notes = str(item.get("notes") or "").strip()
        if notes:
            cleaned["notes"] = notes
        service = item.get("next_service_at")
        if service is not None and service != "":
            # The use (age) at which the item is next serviced: a repairable
            # fleet reports the chance of a failure before it.
            try:
                service = float(service)
            except (TypeError, ValueError):
                raise FleetValidationError(f"'{name}': the next service must be a number (the use it's due at).")
            if not np.isfinite(service) or service < 0:
                raise FleetValidationError(f"'{name}': the next service can't be negative.")
            cleaned["next_service_at"] = service
        count = _clean_count(item.get("count"), name)
        if count:
            cleaned["count"] = count
        covariates = _clean_covariates(item.get("covariates"), f"'{name}'")
        if covariates:
            cleaned["covariates"] = covariates
        in_service = _optional_number(item.get("service_periods"), f"'{name}': time in service")
        if in_service is not None:
            cleaned["service_periods"] = in_service
        out.append(cleaned)
    if unit_count(out) > MAX_UNITS:
        raise FleetValidationError(
            f"A fleet is limited to {MAX_UNITS:,} units in all; these items stand for {unit_count(out):,}.")
    return out


# ---- CRUD ------------------------------------------------------------------------

def create_fleet(db, name: str, model_id: str, owner_id: str, model_kind: str | None = None) -> Fleet:
    """A new fleet on ``model_id``. ``model_kind`` says which collection it's
    in: "alt" (an ALT model), "recurrent" (a recurrent-event model), or "life"
    (the default) for a saved non-repairable model — stored as "regression" when that
    model is a regression model."""
    if not (name or "").strip():
        raise FleetValidationError("The fleet needs a name.")
    model_kind = model_kind or "life"
    if model_kind not in MODEL_KINDS:
        raise FleetValidationError(
            f"Unknown model kind '{model_kind}' (life, regression, alt or recurrent).")
    settings = _clean_settings(None)
    if model_kind == "recurrent":
        doc = recurrent_service.get_model(db, model_id, owner_id)
        if doc is None:
            raise FleetValidationError("Recurrent model not found.")
        if (doc.results or {}).get("family", "nhpp") == "regression":
            # Covariate models have no fleet forecast yet: items carry no covariates here.
            raise FleetValidationError(REPAIRABLE_FAMILIES)
    elif model_kind == "alt":
        if alt_service.get_model(db, model_id, owner_id) is None:
            raise FleetValidationError("ALT model not found.")
        # Each item is forecast at its own stress: first failures (#234).
        settings["method"] = "single"
    else:
        model = models_service.get_model(db, model_id, owner_id)
        if model is None:
            raise FleetValidationError("Non-repairable model not found.")
        if (model.results or {}).get("kind") == "regression":
            model_kind = "regression"
            settings["method"] = "single"
        else:
            model_kind = "life"
    fleet = Fleet(
        id=uuid.uuid4().hex,
        name=name.strip(),
        owner_id=owner_id,
        model_id=model_id,
        model_kind=model_kind,
        settings=settings,
        items=[],
    )
    db.fleets.insert_one(to_doc(fleet))
    return fleet


def duplicate_fleet(db, source: Fleet, owner_id: str, name: str | None = None) -> Fleet:
    """A copy of ``source`` (its model, settings and items, each item with a
    new id) owned by ``owner_id``: another scenario to change and compare.
    Meter-reading state stays with the original."""
    name = (name or "").strip() or f"{source.name} (copy)"
    items = []
    for it in source.items or []:
        copy = {k: v for k, v in it.items() if k not in ESTIMATE_KEYS}
        copy["id"] = uuid.uuid4().hex
        items.append(copy)
    fleet = Fleet(
        id=uuid.uuid4().hex,
        name=name[:200],
        owner_id=owner_id,
        model_id=source.model_id,
        model_kind=source.model_kind,
        settings=dict(source.settings or {}),
        items=items,
    )
    db.fleets.insert_one(to_doc(fleet))
    return fleet


def list_fleets(db, owner_id, hidden=frozenset(), shared=frozenset()) -> list[Fleet]:
    return [
        from_doc(Fleet, d)
        for d in db.fleets.find(_list_query(owner_id, shared)).sort("created_at", -1)
        if d["_id"] not in hidden
    ]


def get_fleet(db, fleet_id: str, owner_id=None) -> Fleet | None:
    query = {"_id": fleet_id}
    if owner_id is not None:
        query["owner_id"] = {"$in": access.owner_in(owner_id)}
    return from_doc(Fleet, db.fleets.find_one(query))


def rename_fleet(db, fleet_id: str, name: str, owner_id: str) -> Fleet:
    fleet = get_fleet(db, fleet_id, owner_id)
    if fleet is None or fleet.owner_id != owner_id:
        raise FleetNotFound(fleet_id)
    fleet.name = name
    fleet.updated_at = access.next_updated_at(fleet.updated_at)
    db.fleets.update_one(
        {"_id": fleet_id, "owner_id": owner_id},
        {"$set": {"name": name, "updated_at": fleet.updated_at}},
    )
    return fleet


def delete_fleet(db, fleet_id: str, owner_id: str) -> None:
    result = db.fleets.delete_one({"_id": fleet_id, "owner_id": owner_id})
    if result.deleted_count == 0:
        raise FleetNotFound(fleet_id)


def replace_items(db, fleet_id: str, settings, items, owner_id: str,
                  expected_updated_at: str | None = None) -> Fleet:
    fleet = get_fleet(db, fleet_id, owner_id)
    if fleet is None or fleet.owner_id != owner_id:
        raise FleetNotFound(fleet_id)
    query = {"_id": fleet_id, "owner_id": owner_id}
    if expected_updated_at and fleet.updated_at is not None:
        if not access.timestamps_match(fleet.updated_at, expected_updated_at):
            raise access.EditConflict()
        # Conditional on the stamp checked: a save racing in between conflicts.
        query["updated_at"] = fleet.updated_at
    fleet.settings = _clean_settings(settings)
    previous = {it.get("id"): it for it in (fleet.items or [])}
    fleet.items = _clean_items(items)
    today = time_zones.today(time_zones.of_owner(db, fleet.owner_id)).isoformat()
    for it in fleet.items:
        # Rate-estimator state belongs to the server; keep it across UI saves.
        old = previous.get(it["id"]) or {}
        for key in ESTIMATE_KEYS:
            if key in old:
                it[key] = old[key]
        # The day its current use was entered: kept while the use is unchanged, today when it's new
        # or changed (a passed start date carries the use forward from it, _carry_use).
        same = old and abs(float(old.get("current_use") or 0.0) - it["current_use"]) <= 1e-12
        if same and old.get("use_as_at"):
            it["use_as_at"] = old["use_as_at"]
        elif not same:
            it["use_as_at"] = today
    fleet.updated_at = access.next_updated_at(fleet.updated_at)
    result = db.fleets.update_one(
        query,
        {"$set": {"settings": fleet.settings, "items": fleet.items,
                  "updated_at": fleet.updated_at}},
    )
    if result.matched_count == 0:
        raise access.EditConflict()
    return fleet


# ---- Forecast --------------------------------------------------------------------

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
    inputs = _LifeInputs(model.id, model.name, {k: results.get(k) for k in _LIFE_RESULT_KEYS},
                         fleet.settings or {}, fleet.items or [], item_periods, spares_opts)
    return _LIFE_MEMO.get_or_compute(inputs.key(), lambda: _compute_life(inputs))


# The saved results a plain-life forecast reads; nothing else of the model is used.
_LIFE_RESULT_KEYS = ("params", "distribution_id", "extras", "unit")


class _LifeInputs:
    """Everything a plain-life forecast depends on."""

    def __init__(self, model_id, model_name, results, settings, items, item_periods, spares_opts):
        self.model_id, self.model_name, self.results = model_id, model_name, results
        self.settings, self.items = settings, items
        self.item_periods, self.spares_opts = item_periods, spares_opts

    def key(self) -> str:
        raw = json.dumps([self.model_id, self.model_name, self.results, self.settings, self.items,
                          bool(self.item_periods), self.spares_opts], sort_keys=True, default=str)
        return hashlib.sha256(raw.encode()).hexdigest()


class _Memo:
    """A small, thread-safe, least-recently-used memo of worked-out forecasts. Each caller
    gets its own copy, so changing a result never changes the memo."""

    def __init__(self, size: int):
        self._size = size
        self._rows: OrderedDict = OrderedDict()
        self._lock = threading.Lock()

    def get_or_compute(self, key: str, work, same=None):
        """``same``: an object the answer was worked out from (a live fit), held with the
        entry; a hit counts only for that very object."""
        with self._lock:
            hit = self._rows.get(key)
            if hit is not None and hit[0] is same:
                self._rows.move_to_end(key)
                return copy.deepcopy(hit[1])
        out = work()
        with self._lock:
            self._rows[key] = (same, copy.deepcopy(out))
            self._rows.move_to_end(key)
            while len(self._rows) > self._size:
                self._rows.popitem(last=False)
        return out

    def clear(self) -> None:
        with self._lock:
            self._rows.clear()


_LIFE_MEMO = _Memo(256)


def _compute_life(inputs: _LifeInputs) -> dict:
    """A plain-life fleet's forecast (renewals or first failures) from its inputs alone."""
    results = inputs.results
    item_periods, spares_opts = inputs.item_periods, inputs.spares_opts
    if not results.get("params"):
        return {"status": "stale",
                "reason": "The linked model can't be evaluated as a plain distribution."}
    try:
        dist, _name = _model_from_params(
            results.get("distribution_id"), results.get("params"), results.get("extras")
        )
    except StrategyError as exc:
        return {"status": "stale", "reason": client_message(exc)}

    settings = inputs.settings
    periods = int(settings.get("periods", 12))
    default_rate = float(settings.get("default_rate", 0) or 0)
    method = settings.get("method", "renewals")
    if method == "renewals" and (results.get("extras") or {}).get("p") is not None:
        # LFP: a fraction of the population never fails, so there is no
        # quantile function to draw replacement lives from.
        return {"status": "stale",
                "reason": "The linked model is a limited-failure-population fit - "
                          "renewals forecasting can't sample replacement lives from it. "
                          "Switch this forecast to the 'first failures' method."}
    items = inputs.items

    base = {
        "status": "ok",
        "method": method,
        "periods": periods,
        "period_label": settings.get("period_label", "months"),
        "model_name": inputs.model_name,
        "model_id": inputs.model_id,
        "model_kind": "life",
        "unit": results.get("unit", ""),
        "n_items": len(items),
        "rate_source": settings.get("rate_source", "manual"),
        "interval_level": INTERVAL_LEVEL,
    }
    if not items:
        return {**base, "expected": 0.0, "interval": [0.0, 0.0],
                "per_item": [], "per_period": [0.0] * periods}

    chosen = [item_rate(it, default_rate, base["rate_source"]) for it in items]
    ages = np.array([float(it["current_use"]) for it in items])
    rates = np.array([rate for rate, _basis in chosen])
    uses = rates * periods  # projected additional use over the whole horizon

    if method == "single":
        groups = fleet_strategy.count_years(periods, period_days(base["period_label"]))
        try:
            out = {**base, **_forecast_single(
                dist, ages, rates, periods, items, item_periods=item_periods, unit=base["unit"],
                limits=_period_limits(settings, items, ages, rates, periods, _lead(settings)), year_groups=groups,
                lead=_lead(settings))}
        except StrategyError as exc:
            return {"status": "stale", "reason": client_message(exc)}
        _add_count_years(out, "first_failures", groups, settings)
    else:
        # A warranty limit with replacements counted: a replacement is covered for
        # the rest of the original item's term, so each item's failures are
        # counted up to its warranty end (whichever limit comes first), replacements
        # included: its use over the horizon stops there. Run to failure from today
        # only (planned replacement and a later start simulate on their own clock).
        limits = _period_limits(settings, items, ages, rates, periods)
        warranty_note = None
        if limits is not None:
            if (settings.get("strategy") or "run_to_failure") == "age" or _lead(settings) > 0:
                warranty_note = ("The warranty limit isn't applied with planned replacement or a later start "
                                 "date: every failure in the horizon is counted.")
                limits = None
            else:
                uses = rates * np.minimum(float(periods), limits)
        try:
            out = {**base, **fleet_strategy.renewals(dist, ages, uses, rates, periods, items, settings,
                                                     _forecast_renewals, period_days(base["period_label"]))}
        except fleet_strategy.StrategyInputError as exc:
            return {"status": "stale", "reason": client_message(exc)}
        if (results.get("distribution_id") == "exponential" and not surpyval_extras(results.get("extras"))
                and (out.get("strategy") or {}).get("kind") == "run_to_failure"):
            _exact_constant_rate(out, dist, uses, rates, periods, settings.get("failure_cost"))
        if limits is not None:
            out["out_of_warranty"] = int((limits <= 0).sum())
        if warranty_note:
            out["warnings"] = [*(out.get("warnings") or []), warranty_note]
    if method == "renewals":
        _item_expected(out, dist, ages, uses, settings)
    for row, (rate, basis) in zip(out["per_item"], chosen):
        row["rate_used"] = rate
        row["rate_basis"] = basis  # "estimated" | "manual" | "default"
    if spares_opts:
        # Under planned replacement the parts needed include the planned ones.
        replace_at = (out.get("strategy") or {}).get("replace_at") if method == "renewals" else None
        opts = {**spares_opts, "_replace_at": replace_at} if replace_at else spares_opts
        out["spares"] = _spares_or_reason(opts, method, dist, ages, rates, periods, base["period_label"])
    return out


def _exact_constant_rate(out: dict, dist, uses, rates, periods: int, failure_cost) -> None:
    """A constant failure rate (an exponential model, run to failure): the
    count is Poisson with mean use / MTBF, whatever each item's age, so the
    expected failures and their 90% ranges are exact, not simulated. A
    simulation gave 9.96 for an exact 10 and monthly bars that wobbled
    (0.79 to 0.88) for a flat 0.83. The spares answer keeps its own runs."""
    mtbf = float(np.atleast_1d(dist.mean())[0])
    if not np.isfinite(mtbf) or mtbf <= 0:
        return
    uses = np.asarray(uses, dtype=float)
    per_period_mean = float(np.sum(np.asarray(rates, dtype=float))) / mtbf
    total = float(np.sum(uses)) / mtbf

    def spread(mean: float) -> dict:
        lo, hi = _poisson_interval(mean)[0]
        return {"expected": float(mean), "interval": [float(lo), float(hi)]}

    def block(mean: float) -> dict:
        failures = spread(mean)
        row = {"failures": failures, "planned": {"expected": 0.0, "interval": [0.0, 0.0]}, "parts": dict(failures)}
        if failure_cost is not None:
            row["cost"] = {"expected": failures["expected"] * failure_cost,
                           "interval": [v * failure_cost for v in failures["interval"]]}
        return row

    t = spread(total)
    out["expected"], out["interval"] = t["expected"], t["interval"]
    out["per_period"] = [per_period_mean] * periods
    for row, u in zip(out.get("per_item") or [], uses):
        row["expected"] = float(u) / mtbf
    out["interval_method"] = "exact"
    st = out.get("strategy")
    if st:
        st["total"] = block(total)
        st["per_period"] = [{"period": k + 1, **block(per_period_mean)} for k in range(periods)]
        if st.get("yearly"):
            st["yearly"] = [{**y, **block(per_period_mean * (y["to_period"] - y["from_period"] + 1))}
                            for y in st["yearly"]]


# Distinct (age, use) pairs worked out exactly, and the renewals they may
# hold between them (the work grows with the renewals in each window); past
# either, each item's expected failures stay simulated, labelled so.
_EXACT_ITEM_GROUPS = 60
_EXACT_ITEM_RENEWALS = 100.0


def _item_expected(out: dict, dist, ages, uses, settings: dict) -> None:
    """Each item's expected failures in a renewals forecast, exact where it
    can be: run to failure from today, the renewal expectation from the
    item's age over its use in the horizon (RePyability's numerical count
    distribution, about 1e-6).
    A simulation's per-item mean could read below the same item's exact
    chance of failing (0.095 against 0.108 for a drive a month old), which
    can't be when replacements are counted. Otherwise (age replacement, a
    later start, too many distinct items) the figures stay simulated, are
    marked so with their run count, and never read below the item's chance
    of at least one failure. Sets ``per_item_method`` ("exact" or
    "simulated") and, when simulated, ``per_item_sims``."""
    rows = out.get("per_item") or []
    if out.get("interval_method") == "exact":  # a constant rate: already exact (_exact_constant_rate)
        out["per_item_method"] = "exact"
        return
    st = out.get("strategy") or {}
    plain = (st.get("kind") or "run_to_failure") == "run_to_failure" and not float(settings.get("_lead") or 0.0) > 0
    keys = sorted({(float(a), float(u)) for a, u in zip(ages, uses) if u > 0})
    means = None
    if plain and len(keys) <= _EXACT_ITEM_GROUPS:
        try:
            mean_life = float(np.atleast_1d(dist.mean())[0])
        except Exception:  # noqa: BLE001 - no finite mean: simulate
            left_out("fleet._item_expected")
            mean_life = float("nan")
        work = sum(u / mean_life + 1.0 for _a, u in keys) if np.isfinite(mean_life) and mean_life > 0 else np.inf
        if work <= _EXACT_ITEM_RENEWALS:
            from repyability import NonRepairable

            try:
                part = NonRepairable(dist, unplanned_cost=1.0, planned_cost=0.0)
                with np.errstate(all="ignore"), ignore_warnings():
                    means = {k: float(part.cost_distribution(k[1], age=k[0]).expected_failures) for k in keys}
            except (ValueError, TypeError, NotImplementedError, ArithmeticError, AttributeError):
                means = None
            if means is not None and not all(np.isfinite(v) and v >= 0 for v in means.values()):
                means = None
    if means is not None:
        for row, a, u in zip(rows, ages, uses):
            row["expected"] = means[(float(a), float(u))] if u > 0 else 0.0
        # The fleet's total, its months, years and range stay the simulation's (they
        # come from one set of runs, so they add up); the items' sum can differ from
        # it by the simulation's noise.
        out["per_item_method"] = "exact"
        return
    out["per_item_method"] = "simulated"
    if out.get("sims"):
        out["per_item_sims"] = int(out["sims"])
    for row in rows:
        p = row.get("prob_any")
        if p is not None and row.get("expected") is not None and row["expected"] < p:
            row["expected"] = float(p)


def _add_count_years(out: dict, kind: str, groups, settings: dict) -> None:
    """A first-failures or repairable forecast's years and, with the cost of a
    failure, its cost: the ``strategy`` block the renewals forecast has."""
    out["strategy"] = fleet_strategy.from_counts(
        kind, out, groups, out.pop("yearly_interval", None), period_days(out.get("period_label")),
        settings.get("failure_cost"))


# ---- Regression and ALT fleets (#234) ----------------------------------------------
#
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


def _cond_prob(dist, age, extra):
    """P(fail within `extra` more use | survived to `age`), clamped to [0,1]."""
    age = np.asarray(age, dtype=float)
    extra = np.asarray(extra, dtype=float)
    sf = np.maximum(np.asarray(dist.sf(age), dtype=float), 1e-12)
    p = (np.asarray(dist.ff(age + extra), dtype=float) - np.asarray(dist.ff(age), dtype=float)) / sf
    return np.clip(np.nan_to_num(p, nan=0.0), 0.0, 1.0)


# The single (first-failure) forecast's interval: P5–P95 (90% two-sided, the
# app's rule), the same level as the renewals simulation's percentile interval.
INTERVAL_LEVEL = 0.9


class _ItemClock:
    """The fleet's model with every item on its own clock (#234).

    ``surpyval.forecast`` takes one horizon for all units, but each item here
    adds its own use per period. On item ``i``'s clock, ``t`` periods from now
    is ``age_i + rate_i * t`` on the model's time scale, so its chance of
    failing within ``t`` periods is the model's conditional failure probability
    over ``rate_i * t`` more use (at its own covariates ``Z_i`` for a
    regression or ALT model). On this clock every item is at "age" 0 and the
    horizon is in periods; the probabilities, and the exact (Poisson-binomial)
    counting behind the intervals, are SurPyval's.

    ``forecast`` evaluates every unit at once, so the times passed in are one
    per item, lined up with ``age``, ``rate`` and the rows of ``Z``.
    """

    def __init__(self, model, age, rate, Z=None):
        self.model = model
        self.age = np.asarray(age, dtype=float)
        self.rate = np.asarray(rate, dtype=float)
        self._args = () if Z is None else (Z,)

    def sf(self, x):
        t = self.age + self.rate * np.asarray(x, dtype=float)
        return np.asarray(self.model.sf(t, *self._args), dtype=float)

    def cs(self, x, given):
        """Survival of ``x`` more periods given ``given`` survived: the model's
        own conditional survival (exact in the far tail) where it has one."""
        x, given = np.broadcast_arrays(np.asarray(x, dtype=float), np.asarray(given, dtype=float))
        start = self.age + self.rate * given
        if callable(getattr(self.model, "cs", None)):
            return np.asarray(self.model.cs(self.rate * x, start, *self._args), dtype=float)
        return (np.asarray(self.model.sf(start + self.rate * x, *self._args), dtype=float)
                / np.asarray(self.model.sf(start, *self._args), dtype=float))


def _period_limits(settings: dict, items, ages, rates, periods: int, lead: float = 0.0):
    """Each item's warranty end, in periods from now, or None without one.

    A use limit ends where the item's use reaches it; a calendar limit ends
    ``warranty_periods`` after it entered service (its ``service_periods``,
    else its use so far at its current rate). Whichever comes first. Past
    the horizon is clamped to just beyond it (``forecast`` takes finite
    limits); at or below 0 the item is out of warranty and counts nothing.
    """
    use_limit = settings.get("warranty_use")
    calendar = settings.get("warranty_periods")
    if use_limit is None and calendar is None:
        return None
    far = float(lead) + float(periods) + 1.0
    out = np.full(len(items), far)
    running = rates > 0
    safe_rates = np.where(running, rates, 1.0)
    if use_limit is not None:
        out = np.minimum(out, np.where(running, (float(use_limit) - ages) / safe_rates, far))
    if calendar is not None:
        served = np.array([
            float(it["service_periods"]) if it.get("service_periods") is not None
            else (float(ages[i]) / float(rates[i]) if rates[i] > 0 else 0.0)
            for i, it in enumerate(items)
        ])
        out = np.minimum(out, float(calendar) - served)
    return np.clip(out, 0.0, far)


def _rows(Z, keep):
    if Z is None:
        return None
    if isinstance(Z, pd.DataFrame):
        return Z.iloc[np.flatnonzero(keep)].reset_index(drop=True)
    return np.asarray(Z)[keep]


def _forecast_single(model, ages, rates, periods, items, *, Z=None, limits=None,
                     item_periods: bool = False, unit: str = "", year_groups=None, lead: float = 0.0) -> dict:
    """First failures (each item fails at most once) from ``surpyval.forecast``:
    expected failures with an exact Poisson-binomial P5–P95 interval, the same
    per period, and each item's chance of failing (#234). ``lead`` (periods from
    today to the start date) counts only the failures from the start: an item
    that fails before then isn't counted."""
    if lead > 0:
        return _forecast_single_later(model, ages, rates, periods, items, Z=Z, limits=limits,
                                      item_periods=item_periods, year_groups=year_groups, lead=lead)
    k = len(items)
    horizon = np.arange(1, periods + 1, dtype=float)
    warranty = limits is not None
    limits = np.full(k, float(periods) + 1.0) if limits is None else np.asarray(limits, dtype=float)
    clock = _ItemClock(model, ages, rates, Z)
    # An item the model gives no chance of still running at its age (past a
    # bounded support, or a survival of exactly 0) can't be conditioned on:
    # it's counted as certain to fail in the first period, if covered.
    with np.errstate(all="ignore"), ignore_warnings():
        check = np.asarray(clock.cs(np.ones(k), np.zeros(k)), dtype=float)
    running = rates > 0
    doomed = running & ~np.isfinite(check) & (limits > 0)
    active = running & np.isfinite(check)

    prob = np.zeros((k, periods))
    prob[doomed, :] = 1.0
    n_doomed = int(doomed.sum())
    expected = np.full(periods, float(n_doomed))
    lower, upper = expected.copy(), expected.copy()
    period_expected = np.zeros(periods)
    period_expected[0] = n_doomed
    period_lower, period_upper = period_expected.copy(), period_expected.copy()
    if active.any():
        sub = _ItemClock(model, ages[active], rates[active], _rows(Z, active))
        with np.errstate(all="ignore"), ignore_warnings():
            fc = surpyval.forecast(sub, age=np.zeros(int(active.sum())), horizon=horizon,
                                   limit=limits[active], alpha_ci=1.0 - INTERVAL_LEVEL)
        if not np.all(np.isfinite(fc.expected)):
            raise StrategyError("The linked model couldn't be evaluated at these items' ages.")
        prob[active] = np.clip(fc.probability, 0.0, 1.0)
        expected += fc.expected
        lower += fc.lower
        upper += fc.upper
        period_expected += fc.period_expected
        period_lower += fc.period_lower
        period_upper += fc.period_upper

    per_item = []
    for i, it in enumerate(items):
        row = {"id": it["id"], "prob_any": float(prob[i, -1]), "expected": float(prob[i, -1])}
        if item_periods:
            row["probability_by_period"] = [float(v) for v in prob[i]]
        per_item.append(row)
    out = {
        "expected": float(expected[-1]),
        "interval": [float(lower[-1]), float(upper[-1])],
        "interval_level": INTERVAL_LEVEL,
        "interval_method": "exact",  # Poisson-binomial, from SurPyval's forecast
        "per_item": per_item,
        "per_period": [float(v) for v in period_expected],
        "per_period_interval": [[float(a), float(b)] for a, b in zip(period_lower, period_upper)],
    }
    if year_groups is not None:
        out["yearly_interval"] = _window_intervals(prob, year_groups)
    if warranty:
        out["out_of_warranty"] = int((limits <= 0).sum())
    if n_doomed:
        names = ", ".join(list(dict.fromkeys(items[i]["name"] for i in np.flatnonzero(doomed)))[:5])
        many = n_doomed != 1
        out["warnings"] = [
            f"{n_doomed} item{'s' if many else ''} ({names}{', …' if n_doomed > 5 else ''}) "
            f"{'are' if many else 'is'} past the age the model says any unit survives to, so "
            f"{'they are' if many else 'it is'} counted as certain to fail in the first period. "
            f"Check the current use is in the model's unit{f' ({unit_in_text(unit)})' if unit else ''}."
        ]
    return out


def _forecast_single_later(model, ages, rates, periods, items, *, Z, limits, item_periods, year_groups,
                           lead: float) -> dict:
    """:func:`_forecast_single` from a start ``lead`` periods after today. Item
    ``i`` fails in the window from the start to ``t`` periods after it with
    ``p_i(lead + t) - p_i(lead)`` (``p_i`` its chance of failing from today,
    SurPyval's), so an item that fails before the start isn't counted; the
    counts are Poisson-binomial over those chances, exact as from today."""
    k = len(items)
    warranty = limits is not None
    limits = np.full(k, float(lead) + float(periods) + 1.0) if limits is None else np.asarray(limits, dtype=float)
    prob = np.zeros((k, periods))
    running = np.asarray(rates, dtype=float) > 0
    clock = _ItemClock(model, ages, rates, Z)
    with np.errstate(all="ignore"), ignore_warnings():
        check = np.asarray(clock.cs(np.ones(k), np.zeros(k)), dtype=float)
    # An item past the age any unit survives to fails in the first period from today, before the start.
    active = running & np.isfinite(check)
    if active.any():
        sub = _ItemClock(model, ages[active], rates[active], _rows(Z, active))
        horizon = float(lead) + np.arange(0, periods + 1, dtype=float)
        with np.errstate(all="ignore"), ignore_warnings():
            fc = surpyval.forecast(sub, age=np.zeros(int(active.sum())), horizon=horizon,
                                   limit=limits[active], alpha_ci=1.0 - INTERVAL_LEVEL)
        cum = np.asarray(fc.probability, dtype=float).reshape(int(active.sum()), periods + 1)
        if not np.all(np.isfinite(cum)):
            raise StrategyError("The linked model couldn't be evaluated at these items' ages.")
        cum = np.clip(cum, 0.0, 1.0)
        prob[active] = np.clip(cum[:, 1:] - cum[:, :1], 0.0, 1.0)
    each = np.diff(np.concatenate([np.zeros((k, 1)), prob], axis=1), axis=1)
    pmfs = spares.bernoulli_sum_pmfs(np.vstack([prob[:, -1:].T, np.clip(each, 0.0, 1.0).T]))
    lo, hi = (1.0 - INTERVAL_LEVEL) / 2, 1.0 - (1.0 - INTERVAL_LEVEL) / 2
    bands = [[_pmf_quantile(pmf, lo), _pmf_quantile(pmf, hi)] for pmf in pmfs]
    per_item = []
    for i, it in enumerate(items):
        row = {"id": it["id"], "prob_any": float(prob[i, -1]), "expected": float(prob[i, -1])}
        if item_periods:
            row["probability_by_period"] = [float(v) for v in prob[i]]
        per_item.append(row)
    out = {
        "expected": float(prob[:, -1].sum()),
        "interval": bands[0],
        "interval_level": INTERVAL_LEVEL,
        "interval_method": "exact",
        "per_item": per_item,
        "per_period": [float(v) for v in each.sum(axis=0)],
        "per_period_interval": bands[1:],
    }
    if year_groups is not None:
        out["yearly_interval"] = _window_intervals(prob, year_groups)
    if warranty:
        out["out_of_warranty"] = int((limits <= lead).sum())
    return out


def _pmf_quantile(pmf, q: float) -> float:
    """The smallest count whose cumulative chance reaches ``q``."""
    cdf = np.cumsum(pmf)
    return float(min(int(np.searchsorted(cdf, q - 1e-12)), len(pmf) - 1))


def _window_intervals(prob, groups) -> list[list[float]]:
    """Each window's exact P5–P95 count of first failures: ``prob`` is each
    item's chance (items × periods) of failing by the end of every period,
    ``groups`` the periods (0-based) in each window. An item fails in a window
    with its chance by the window's end less its chance by the start; the
    count is Poisson-binomial over the items."""
    prob = np.asarray(prob, dtype=float)
    if not prob.size:
        return [[0.0, 0.0] for _ in groups]
    windows = []
    for g in groups:
        start = prob[:, g[0] - 1] if g[0] > 0 else np.zeros(prob.shape[0])
        windows.append(np.clip(prob[:, g[-1]] - start, 0.0, 1.0))
    pmfs = spares.bernoulli_sum_pmfs(np.array(windows))
    lo, hi = (1.0 - INTERVAL_LEVEL) / 2, 1.0 - (1.0 - INTERVAL_LEVEL) / 2
    return [[_pmf_quantile(pmf, lo), _pmf_quantile(pmf, hi)] for pmf in pmfs]


def _forecast_renewals(dist, ages, uses, rates, periods, items, *, weights=None) -> dict:
    """Failures with renewals, by Monte Carlo. ``weights`` (items × columns,
    optional) also tallies, per simulation and period, what each failure
    weighs in each column: a column of ones counts failures, a column of an
    item's parts per job counts the parts its failures use. The tally
    (sims × periods × columns) comes back as ``tally``, for per-period
    distributions (a class's spares demand, #407)."""
    n = len(items)
    sims = max(200, min(_SIMS, _MAX_DRAWS // max(n, 1)))
    rng = np.random.default_rng(12345)  # deterministic: same fleet -> same forecast

    counts = np.zeros(sims)
    per_item_counts = np.zeros(n)
    per_period = np.zeros(periods)
    tally = None
    if weights is not None:
        weights = np.asarray(weights, dtype=float).reshape(n, -1)
        tally = np.zeros((sims, periods, weights.shape[1]), dtype=np.float32)

    for i in range(n):
        a, u, rate = float(ages[i]), float(uses[i]), float(rates[i])
        if u <= 0:
            continue
        sf_a = max(float(dist.sf(a)), 1e-12)
        ff_a = float(dist.ff(a))
        remaining = np.full(sims, u)
        # First failure: conditional residual life given survival to age a.
        draws = np.asarray(dist.qf(ff_a + rng.uniform(size=sims) * sf_a), dtype=float) - a
        draws = np.nan_to_num(draws, nan=np.inf, posinf=np.inf)
        alive = draws < remaining
        item_total = 0.0
        elapsed = np.where(alive, draws, np.inf)
        while alive.any():
            counts[alive] += 1
            item_total += float(alive.sum())
            if rate > 0:
                idx = np.minimum((elapsed[alive] / rate).astype(int), periods - 1)
                np.add.at(per_period, idx, 1.0)
                if tally is not None:
                    np.add.at(tally, (np.flatnonzero(alive), idx), weights[i])
            # Replacement: a fresh unit's full life.
            fresh = np.asarray(dist.qf(rng.uniform(size=int(alive.sum()))), dtype=float)
            fresh = np.nan_to_num(fresh, nan=np.inf, posinf=np.inf)
            nxt = elapsed[alive] + fresh
            elapsed[alive] = nxt
            alive_idx = np.flatnonzero(alive)
            still = nxt < u
            alive[alive_idx] = still
        per_item_counts[i] = item_total / sims

    expected = float(counts.mean())
    p_lo, p_hi = np.percentile(counts, [5, 95])
    prob_any = _cond_prob(dist, ages, uses)
    out = {
        "expected": expected,
        "interval": [float(p_lo), float(p_hi)],
        "sims": sims,
        "per_item": [
            {"id": it["id"], "expected": float(per_item_counts[i]),
             "prob_any": float(prob_any[i])}
            for i, it in enumerate(items)
        ],
        "per_period": [float(x / sims) for x in per_period],
    }
    if tally is not None:
        out["tally"] = tally
    return out


_EVENT_SIMS = 4000
_MAX_EVENT_DRAWS = 4_000_000  # items × runs
_MAX_EVENTS = 20_000_000


def _renewal_events(dist, ages, rates, horizon: float) -> dict:
    """Every failure, with renewals, in a simulation over ``horizon`` periods:
    each failure's run (``sim``), time in periods from now (``t``, ascending) and
    item (``item``), for demand over any window (the spares stock levels, #31).

    Each item draws from its own seeded stream, a fixed number of draws per
    round, so a longer horizon only adds failures after the shorter one's: the
    same failures fall in the same window whatever the horizon (a longer lead
    time on one part leaves the others' answers as they were)."""
    n = len(ages)
    sims = max(500, min(_EVENT_SIMS, _MAX_EVENT_DRAWS // max(n, 1)))
    runs, times, which, total = [], [], [], 0
    for i in range(n):
        a, rate = float(ages[i]), float(rates[i])
        if rate <= 0 or horizon <= 0:
            continue
        use = rate * horizon
        rng = np.random.default_rng([12345, i])
        sf_a = max(float(dist.sf(a)), 1e-12)
        ff_a = float(dist.ff(a))
        elapsed = np.asarray(dist.qf(ff_a + rng.uniform(size=sims) * sf_a), dtype=float) - a
        elapsed = np.nan_to_num(elapsed, nan=np.inf, posinf=np.inf)
        alive = elapsed < use
        while alive.any():
            idx = np.flatnonzero(alive)
            runs.append(idx.astype(np.int32))
            times.append(elapsed[idx] / rate)
            which.append(np.full(idx.size, i, dtype=np.int32))
            total += idx.size
            if total > _MAX_EVENTS:
                raise StrategyError("Too many failures to simulate over this window: the lives are very short "
                                    "for the horizon.")
            fresh = np.asarray(dist.qf(rng.uniform(size=sims)[idx]), dtype=float)
            elapsed[idx] += np.maximum(np.nan_to_num(fresh, nan=np.inf, posinf=np.inf), 0.0)
            alive[idx] = elapsed[idx] < use
    if not runs:
        return {"sims": sims, "sim": np.zeros(0, np.int32), "t": np.zeros(0), "item": np.zeros(0, np.int32)}
    t = np.concatenate(times)
    order = np.argsort(t, kind="stable")
    return {"sims": sims, "sim": np.concatenate(runs)[order], "t": t[order], "item": np.concatenate(which)[order]}


# ---- Spares: how many to hold (#31, #297) -----------------------------------------
#
# A fleet's spares question, in its own periods: the replacement part's lead time,
# a target service level, how often stock is reviewed, parts per failure, the
# stock on hand and its cost; or a repairable part's repair turnaround. The answer
# reads the demand over each window off the forecast's own distribution: the
# renewals simulation's raw runs, the exact Poisson-binomial count of first
# failures, or a repairable fleet's Poisson count.

MAX_SPARES_PERIODS = 120.0


def _clean_spares(value) -> dict | None:
    """The spares settings kept on a fleet, or None when none are given."""
    if value in (None, "", {}):
        return None
    if not isinstance(value, dict):
        raise FleetValidationError("The spares settings must be an object.")
    try:
        out = {"lead_time": spares.duration(value.get("lead_time"), "lead time", MAX_SPARES_PERIODS),
               "service_level": spares.service_level(value.get("service_level")),
               "review": spares.duration(value.get("review"), "review period", MAX_SPARES_PERIODS),
               "turnaround": spares.duration(value.get("turnaround"), "repair turnaround", MAX_SPARES_PERIODS)}
    except spares.SparesError as exc:
        raise FleetValidationError(str(exc)) from None
    out["per_failure"] = _optional_number(value.get("per_failure"), "Parts per failure")
    if out["per_failure"] is not None and out["per_failure"] <= 0:
        raise FleetValidationError("Parts per failure must be more than 0.")
    out["stock"] = _optional_number(value.get("stock"), "The stock on hand")
    out["unit_cost"] = _optional_number(value.get("unit_cost"), "The cost each")
    if value.get("repairable"):
        out["repairable"] = True
    out = {k: v for k, v in out.items() if v is not None}
    return out or None


def _spares_or_reason(opts, method, model, ages, rates, periods, label, *, Z=None, weights=None) -> dict:
    """``spares_answer``, or why it can't be worked out (the forecast still stands)."""
    try:
        return spares_answer(opts, method, model, ages, rates, periods, label, Z=Z, weights=weights)
    except StrategyError as exc:
        return {"status": "error", "reason": client_message(exc)}
    except Exception as exc:  # noqa: BLE001 - a model refusing these values
        left_out("fleet._spares_or_reason")
        reason = client_reason(exc, "the model refused these values", where="fleet spares")
        return {"status": "error", "reason": f"The spares answer couldn't be worked out: {reason}"}


def _amount(v: float, label: str) -> str:
    word = label.rstrip("s") if v == 1 and label.endswith("s") else label
    return f"{v:g} {word}"


def spares_answer(opts: dict, method: str, model, ages, rates, periods: int, label: str, *, Z=None,
                  weights=None) -> dict:
    """How many of the replacement part to hold: now, and for a window starting at
    each period. ``method``: renewals (``model`` a distribution), single (first
    failures, ``model`` a distribution or a covariate model with ``Z``) or
    repairable (a recurrent model; ``weights`` each item's rate factor from
    its own history, as the forecast uses)."""
    level = opts.get("service_level") or spares.DEFAULT_SERVICE_LEVEL
    per = float(opts.get("per_failure") or 1.0)
    review = float(opts.get("review") or 0.0)
    repairable = bool(opts.get("repairable")) and opts.get("turnaround") is not None
    lead = opts.get("lead_time")
    base = {"service_level": level, "per_failure": per, "period_label": label}
    if repairable:
        protect, lead_len = float(opts["turnaround"]), None
        window = f"the repair turnaround ({_amount(protect, label)})"
        base.update(repairable=True, turnaround=protect)
    elif lead is None:
        return {**base, "status": "needs_lead_time",
                "summary": "Set the replacement part's lead time to see how many to hold."}
    else:
        protect, lead_len = float(lead) + review, float(lead)
        window = (f"the lead time and review period ({_amount(protect, label)})" if review
                  else f"the lead time ({_amount(protect, label)})")
        base.update(lead_time=float(lead), review=review)
    ages = np.asarray(ages, dtype=float)
    rates = np.asarray(rates, dtype=float)
    starts = np.arange(periods, dtype=float)
    bounds = [(s, s + protect) for s in starts] + ([(s, s + lead_len) for s in starts] if lead_len is not None else [])
    bounds.append((0.0, float(periods)))  # the whole horizon: the year's demand (spares_year's rule)
    horizon = max(float(periods), (periods - 1) + protect)
    split = None
    planned_in_hold = 0.0  # planned replacements in the hold's window (already in the year's demand)

    running = int(np.count_nonzero(rates > 0))
    if method == "renewals" and opts.get("_replace_at"):
        events = fleet_strategy.simulate(model, ages, rates, horizon, float(opts["_replace_at"]))
        demand = [spares.Demand.from_samples(spares.window_demand(events, a, b) * per) for a, b in bounds]
        fails = ~np.asarray(events["planned"], dtype=bool)
        _wait_in_runs(demand[:periods], events, bounds, per, running, repairable, fails=fails, exact=False)
        hi = int(np.searchsorted(events["t"], float(periods), side="left"))
        planned = np.asarray(events["planned"][:hi], dtype=float)
        split = float(planned.sum()) * per / max(events["sims"], 1)
        in_hold = int(np.searchsorted(events["t"], protect, side="left"))
        planned_in_hold = float(np.asarray(events["planned"][:in_hold], dtype=float).sum()) * per / max(events["sims"], 1)
        basis = (f"From {events['sims']:,} simulated runs, counting planned replacements at age "
                 f"{opts['_replace_at']:g} as well as failures.")
    elif method == "renewals" and spares.constant_hazard(model) is not None:
        # A constant rate renews to the same rate: each item's failures over a stretch are Poisson with
        # rate x use, whatever its age, so the fleet's count is Poisson and the answer exact (SPC-J02: the
        # simulation gave a 9.2% run-out chance where the exact one is 9.52%).
        lam = spares.constant_hazard(model)
        use = float(np.clip(rates, 0.0, None).sum())
        means = [lam * use * (b - a) for a, b in bounds]
        demand = [spares.Demand.from_pmf(spares.poisson_pmf(mu), per) for mu in means]
        alike = np.unique(rates[rates > 0]).size <= 1
        for k in range(periods):
            demand[k].with_waiting(spares.Waiting(
                running, per, exact=alike,
                short=lambda st, mu=means[k], units=running: spares.poisson_short(mu, units, st, per)))
        basis = "Exact, given the model: a constant failure rate, so the count, replacements included, is Poisson."
    elif method == "renewals":
        events = _renewal_events(model, ages, rates, horizon)
        demand = [spares.Demand.from_samples(spares.window_demand(events, a, b) * per) for a, b in bounds]
        # A pool's waits are exact for one constant rate, the same for each item; a shortfall is
        # counted run by run, so it is exact (given the runs) for any life.
        alike = spares.constant_hazard(model) is not None and np.unique(rates[rates > 0]).size <= 1
        _wait_in_runs(demand[:periods], events, bounds, per, running, repairable, exact=alike or not repairable)
        basis = f"From {events['sims']:,} simulated runs, counting replacements that fail again."
    elif method == "single":
        clock = _ItemClock(model, ages, rates, Z)
        cuts = sorted({x for ab in bounds for x in ab})
        running = rates > 0
        surv = {}
        for x in cuts:
            if x <= 0:
                surv[x] = np.ones(len(ages))
                continue
            with np.errstate(all="ignore"), ignore_warnings():
                s = np.asarray(clock.cs(np.full(len(ages), x), np.zeros(len(ages))), dtype=float)
            surv[x] = np.where(running, np.clip(np.nan_to_num(s, nan=0.0, posinf=0.0), 0.0, 1.0), 1.0)
        probs = np.array([np.clip(surv[a] - surv[b], 0.0, 1.0) for a, b in bounds])
        demand = [spares.Demand.from_pmf(pmf, per) for pmf in spares.bernoulli_sum_pmfs(probs)]
        basis = "Exact, given the model: each item fails at most once (first failures)."
    else:
        def cum(x):
            with np.errstate(all="ignore"):
                lam = np.asarray(model.cif(ages + rates * x), dtype=float) - np.asarray(model.cif(ages), dtype=float)
            w = np.ones(len(ages)) if weights is None else np.asarray(weights, dtype=float)
            return np.nan_to_num(lam, nan=0.0, posinf=0.0) * w

        cache: dict = {}
        means = []
        for a, b in bounds:
            for x in (a, b):
                if x not in cache:
                    cache[x] = cum(x).sum() if x > 0 else 0.0
            means.append(max(0.0, cache[b] - cache[a]))
        demand = [spares.Demand.from_pmf(spares.poisson_pmf(mu), per) for mu in means]
        for k in range(periods):
            a, b = bounds[k]
            grid = np.array([cum(x) - cum(a) for x in np.linspace(a, b, 5)])  # (5 times, items)
            units = int(np.count_nonzero(grid[-1] > 0))
            scale = max(float(np.abs(grid).max(initial=0.0)), 1e-300)
            up = grid[:, grid[-1] > 0]
            alike = up.size == 0 or float(np.abs(up - up[:, :1]).max()) <= 1e-9 * scale
            steady = alike and (up.size == 0 or float(np.abs(up[:, 0] - up[-1, 0] * np.linspace(0, 1, 5)).max())
                                <= 1e-9 * scale)
            mu = means[k]
            demand[k].with_waiting(spares.Waiting(
                units, per, exact=steady if repairable else alike,
                short=lambda st, mu=mu, units=units: spares.poisson_short(mu, units, st, per)))
        basis = "Poisson, given the model: every repeat failure is counted."
    year = demand.pop()
    protects = demand[:periods]
    leads = demand[periods:] if lead_len is not None else [None] * periods
    now = spares.answer(protects[0], leads[0], opts.get("stock"), level, opts.get("unit_cost"))
    year_out = _year_answer(year, now, opts.get("stock"), periods, label, split, repairable, planned_in_hold)
    plan = [{"period": k + 1, "hold": protects[k].hold(level, repairable),
             "reorder_at": leads[k].quantile(level) if leads[k] is not None else None,
             "expected_demand": protects[k].mean} for k in range(periods)]
    # The headline is for a window starting now; when a later one needs more
    # (items wearing out), it says so, so it agrees with the table by period.
    rising = None
    peak = max((p["hold"] for p in plan), default=now["hold"])
    if peak > now["hold"]:
        first = next(p["period"] for p in plan if p["hold"] > now["hold"])
        rising = {"hold": peak, "from_period": first,
                  "peak_period": next(p["period"] for p in plan if p["hold"] == peak)}
    words = None
    if rising is not None:
        # One step up: "from quarter 2"; more than one: "by quarter 4" (the table has each).
        one_step = rising["peak_period"] == rising["from_period"]
        words = (peak, f"{'from' if one_step else 'by'} {_period_word(label)} {rising['peak_period']}")
    return {**base, "status": "ok", "window": protect, **now, "per_period": plan, "basis": basis, "year": year_out,
            **({"hold_rising": rising} if rising else {}),
            "summary": spares.sentence(now, level, window, repairable=repairable, review=review > 0,
                                       rising=words)}


def _wait_in_runs(demand, events, bounds, per: float, units: int, repairable: bool, *, fails=None,
                  exact: bool) -> None:
    """Each window's units waiting for a spare, from simulated runs: a pool's ``units`` items, or a
    shortfall counted run by run (a unit down once the stock is used up fails no more)."""
    t = events["t"]
    for d, (a, b) in zip(demand, bounds):
        lo, hi = np.searchsorted(t, [a, b], side="left")
        if repairable:
            d.with_waiting(spares.Waiting(units, per, exact=exact))
            continue
        sim, item = events["sim"][lo:hi], events["item"][lo:hi]
        down = None if fails is None else fails[lo:hi]
        d.with_waiting(spares.Waiting(units, per, exact=exact, short=lambda st, sim=sim, item=item, down=down:
                                      spares.runs_short(sim, item, per, events["sims"], st, down)))


def _year_answer(year, now: dict, stock, periods: int, label: str, planned, repairable: bool,
                 planned_in_hold: float = 0.0) -> dict:
    """The demand over the whole forecast and what to buy for it (``services.spares_year``'s rule):
    order now = hold - in stock; buy = expected demand + the hold's buffer (the hold less the planned
    replacements in its window, already in the demand) - in stock, rounded up, and a high case with the
    top of the demand's 90% two-sided range in place of the expected. A repairable pool isn't bought by
    the year.

    The range is the 5th to the 95th percentile (``levels``: 90% two-sided, like every other range).
    The high case never falls below the expected: a rare part's demand is skewed, so its upper
    percentile can sit below its mean (0 when the expected use is 0.1), and a "high case" under the
    base case read as a mistake (SPC-J02)."""
    from backend import levels
    from backend.services import spares_year

    mean = year.mean
    low, high = year.quantile(levels.Q_LOW), year.quantile(levels.Q_HIGH)
    out = {"periods": periods, "period_label": label, "mean": mean, "low": low, "high": high,
           "level": levels.LEVEL, "rule": spares_year.RULE}
    if planned is not None:
        out.update(planned=planned, failures=max(0.0, mean - planned))
    if stock is not None and not repairable:
        have = float(stock)
        base = spares_year.buy(mean, now["hold"], planned_in_hold, have)
        out.update(order_now=max(0.0, now["hold"] - have), buy=base,
                   buy_high_case=max(base, spares_year.buy(high, now["hold"], planned_in_hold, have)))
    return out


def _period_word(label: str) -> str:
    """'quarters' -> 'quarter': one period, in running text."""
    text = str(label or "periods").strip()
    return text[:-1] if text.endswith("s") and len(text) > 1 else text


# ---- Repairable fleets: a recurrent-event model (#235) ----------------------------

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


def _poisson_interval(mean) -> np.ndarray:
    """``[[lower, upper], ...]``: the P5–P95 interval of Poisson counts."""
    from scipy.stats import poisson

    mean = np.atleast_1d(np.asarray(mean, dtype=float))
    ends = [np.where(mean > 0, poisson.ppf(q, np.maximum(mean, 1e-300)), 0.0) for q in _LEVELS]
    return np.column_stack(ends)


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


# ---- The model a forecast was worked out from ---------------------------------------

# The saved results a forecast reads from any kind of model: a change in any of them is a change of
# model (a refit, new parameters), a rename isn't.
_STAMP_KEYS = ("kind", "family", "distribution_id", "distribution", "params", "extras", "coefficients", "unit")


def model_stamp(db, fleet: Fleet, owners=None) -> dict | None:
    """The fleet's model as it is now, to tell later whether it changed: ``{"key"`` (a fingerprint
    of what the forecast reads), ``"model"`` ({name, distribution, distribution_id, unit, params:
    [{name, value}]}, a short summary to show)}``; None when the model is gone."""
    kind = fleet.model_kind
    if kind == "recurrent":
        doc = recurrent_service.get_model(db, fleet.model_id, owners)
    elif kind == "alt":
        doc = alt_service.get_model(db, fleet.model_id, owners)
    else:
        doc = models_service.get_model(db, fleet.model_id, owners)
    if doc is None:
        return None
    results = doc.results or {}
    raw = json.dumps({k: results.get(k) for k in _STAMP_KEYS}, sort_keys=True, default=str)
    params = [{"name": str(p.get("name") or ""), "value": float(p["value"])}
              for p in results.get("params") or []
              if isinstance(p, dict) and isinstance(p.get("value"), (int, float)) and math.isfinite(p["value"])]
    return {
        "key": hashlib.sha256(raw.encode()).hexdigest()[:24],
        "model": {"name": doc.name, "distribution": results.get("distribution"),
                  "distribution_id": results.get("distribution_id"), "unit": results.get("unit") or "",
                  "params": params[:6]},
    }


def models_changed_at(db, fleets) -> dict:
    """{model id: when it last changed (aware UTC; None when unknown)} for the fleets' models that
    still exist, one read per kind of model."""
    from backend.services.workspace_changes import aware

    by_collection: dict = {}
    for f in fleets or []:
        by_collection.setdefault(MODEL_COLLECTIONS.get(f.model_kind, "models"), set()).add(f.model_id)
    out = {}
    for collection, ids in by_collection.items():
        for doc in db[collection].find({"_id": {"$in": sorted(i for i in ids if isinstance(i, str))}},
                                       {"updated_at": 1}):
            out[doc["_id"]] = aware(doc.get("updated_at"))
    return out


# ---- API shaping ------------------------------------------------------------------

def headline(fleet: Fleet, forecast: dict) -> str:
    if forecast.get("status") != "ok":
        return "Needs attention — the linked model is unavailable."
    label = forecast.get("period_label", "periods")
    return (
        f"≈ {forecast.get('expected', 0):.1f} failures expected over "
        f"{forecast.get('periods', 0)} {label} ({unit_count(fleet.items)} items)"
    )


# ---- A quick spares forecast (unsaved) ---------------------------------------------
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
            "spares": body.get("spares")}
    results = {"params": body.get("params"), "distribution_id": distribution_id,
               "extras": body.get("extras") or None, "unit": body.get("unit") or ""}
    units_list = [it for it in items for _ in range(item_count(it))]
    name = str(body.get("name") or "Typed parameters")[:120]

    def run(per_failure, per_planned, spares=True):
        # The same seeded runs every time, so each answer counts the same failures and replacements.
        settings = _clean_settings({**base, "failure_cost": per_failure, "planned_cost": per_planned,
                                    **({} if spares else {"spares": None})})
        inputs = _LifeInputs(None, name, results, settings, units_list, False, settings.get("spares"))
        return settings, _collapse_units(_LIFE_MEMO.get_or_compute(inputs.key(), lambda: _compute_life(inputs)), items)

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
