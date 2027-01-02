"""A forecast's start date: each item's use carried forward from its last
reading to the start, and the lead when the start is after today.
"""

from __future__ import annotations

from datetime import date

from backend.schema import Fleet
from backend.services import time_zones

from backend.services.decisions.fleet.validation import MAX_START_YEARS, item_rate, period_days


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
