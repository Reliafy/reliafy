"""What a fleet may hold: its errors, limits and period lengths, and the checks
on its settings, items, covariates and spares question before they are saved.
"""

from __future__ import annotations

import math
import re
import uuid
from datetime import date

import numpy as np

from backend.schema import FLEET_MODEL_COLLECTIONS, FLEET_MODEL_KINDS
from backend.services import fleet_strategy
from backend.services import spares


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
    # ``period_days``: the quick forecast's, never kept (a saved fleet's lengths are up to 120 periods).
    spares_settings = _clean_spares(settings.get("spares"), _optional_number(settings.get("period_days"), "A period's days"))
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


# A fleet's spares question, in its own periods: the replacement part's lead time,
# a target service level, how often stock is reviewed, parts per failure, the
# stock on hand and its cost; or a repairable part's repair turnaround. The answer
# reads the demand over each window off the forecast's own distribution: the
# renewals simulation's raw runs, the exact Poisson-binomial count of first
# failures, or a repairable fleet's Poisson count.

MAX_SPARES_PERIODS = 120.0


def _clean_spares(value, days_each: float | None = None) -> dict | None:
    """The spares settings kept on a fleet, or None when none are given. ``days_each``: a period's
    days, so in short periods a length can still be up to three years (26 weeks is 182 days)."""
    most = max(MAX_SPARES_PERIODS, spares.MAX_LEAD_DAYS / days_each if days_each else 0.0)
    if value in (None, "", {}):
        return None
    if not isinstance(value, dict):
        raise FleetValidationError("The spares settings must be an object.")
    try:
        out = {"lead_time": spares.duration(value.get("lead_time"), "lead time", most),
               "service_level": spares.service_level(value.get("service_level")),
               "review": spares.duration(value.get("review"), "review period", most),
               "turnaround": spares.duration(value.get("turnaround"), "repair turnaround", most)}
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
