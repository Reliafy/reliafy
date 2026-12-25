"""Measurement points and their readings, and an item's use: the helpers the projectors and the reads share."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone

from backend.maintenance.rcm_decisions import norm_unit as _norm_unit
from backend.maintenance.store import GraphStore
from backend.services import time_zones
from backend.maintenance.core import meter_life as _meter_life
from backend.maintenance.core.dates_costs import date_text
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.terms import CALENDAR_UNITS


# ---- measurements: use counters and condition, manual or automated -------------
# A measurement point counts use (run hours, cycles, km: only goes up, drives tasks
# by use) or shows condition (vibration, temperature: alarms and trends). Its
# readings are manual (entered by someone: events, in the log) or automated (a
# feed: in the time-series store, series.py).

USAGE_UNITS = ("hours", "cycles", "km", "miles", "starts", "tonnes", "litres")
# A setting (Nov 2026) is a value someone sets (output %, hours a day, a setpoint): it
# holds until the next change, has no alarm and is never "due".
POINT_KINDS = ("counter", "condition", "setting")
POINT_SOURCES = ("manual", "automated")

# How precisely a reading's time is known (#264): a reading known only to the
# month stays a month. Readings before this have a date only: "day".
READING_PRECISIONS = ("year", "month", "day", "hour", "minute", "second", "us", "ns")
_TIME_RE = re.compile(
    r"^(\d{4})(?:-(\d{2})(?:-(\d{2})(?:[T ](\d{2})(?::(\d{2})(?::(\d{2})(?:[.,](\d{1,9}))?)?)?"
    r"(Z|[+-]\d{2}:?\d{2})?)?)?)?$")


# How far ahead of the server's clock a reading's time may be. Phones, tablets and
# loggers run a few minutes fast or slow; a time this close to now was read now.
CLOCK_TOLERANCE = timedelta(minutes=10)


def _future_reading(now: datetime, tz, given: datetime | None = None, what: str = "reading") -> Invalid:
    """The refusal for a reading dated after now, saying what the workspace's clock
    reads and what to do. ``given``: the time of day asked for (None: a day only)."""
    local = now.astimezone(tz or timezone.utc)
    zone = getattr(tz, "key", None) or "UTC"
    today = date_text(local.date().isoformat(), None)
    article = "An" if what[:1] in "aeiou" else "A"
    if given is None:
        return Invalid(f"{article} {what} can't be in the future: it's {today} in this workspace ({zone}). Use that "
                       "date or an earlier one.")
    asked = given.astimezone(tz or timezone.utc)
    when = f"{asked:%H:%M}"
    if asked.date() != local.date():
        when += f" on {date_text(asked.date().isoformat(), None)}"
    return Invalid(f"{article} {what} can't be in the future: {when} is later than the time in this workspace, "
                   f"{local:%H:%M} on {today} ({zone}). Give the time on the workspace's clock, or leave the time "
                   "out to record the day only. If the workspace's clock is the wrong one for you, change its time "
                   "zone in Settings.")


def _reading_time(at, precision, tz, now: datetime, what: str = "reading") -> tuple[str, str | None, str]:
    """``(on, at, precision)`` for a reading's time. ``at`` is "2026", "2026-10",
    "2026-10-19", or a time of day ("2026-10-19T10:14", seconds and up to nine
    decimals allowed; with Z or an offset, else the workspace's zone). ``on`` is
    the workspace day it falls on (a year or month: its first day); ``at`` the
    moment in UTC, "YYYY-MM-DDTHH:MM:SS[.fff…]Z", for a time of day, else None.
    ``precision`` defaults to what was given and may only be coarser. A time of
    day up to CLOCK_TOLERANCE ahead of ``now`` (a device's clock running fast) is
    taken as now; further ahead is refused, with what the workspace's clock reads."""
    m = _TIME_RE.match(str(at).strip())
    if not m:
        raise Invalid(f"“{at}” isn't a time: write 2026-10-19T10:14 (or 2026-10-19, 2026-10 or 2026).")
    y, mo, d, hh, mi, ss, frac, off = m.groups()
    given = ("year" if mo is None else "month" if d is None else "day" if hh is None else
             "hour" if mi is None else "minute" if ss is None else "second" if not frac else
             "us" if len(frac) <= 6 else "ns")
    precision = precision or given
    if precision not in READING_PRECISIONS:
        raise Invalid(f"precision must be one of: {', '.join(READING_PRECISIONS)}.")
    if READING_PRECISIONS.index(precision) > READING_PRECISIONS.index(given):
        raise Invalid(f"“{at}” is only given to the {given}; it can't be more precise than that.")
    try:
        day = date(int(y), int(mo or 1), int(d or 1))
    except ValueError:
        raise Invalid(f"“{at}” isn't a real date.") from None
    if READING_PRECISIONS.index(precision) <= READING_PRECISIONS.index("day"):
        if precision == "year":
            day = day.replace(month=1, day=1)
        elif precision == "month":
            day = day.replace(day=1)
        # A day alone gets the same tolerance: a clock a little fast just before midnight says tomorrow.
        if day > (now + CLOCK_TOLERANCE).astimezone(tz or timezone.utc).date():
            raise _future_reading(now, tz, what=what)
        return day.isoformat(), None, precision
    zone_ = tz or timezone.utc
    if off == "Z":
        zone_ = timezone.utc
    elif off:
        sign = 1 if off[0] == "+" else -1
        digits = off[1:].replace(":", "")
        zone_ = timezone(sign * timedelta(hours=int(digits[:2]), minutes=int(digits[2:])))
    try:
        local = datetime(int(y), int(mo), int(d), int(hh), int(mi or 0), int(ss or 0), tzinfo=zone_)
    except ValueError:
        raise Invalid(f"“{at}” isn't a real time.") from None
    moment = local.astimezone(timezone.utc)
    if moment > now:
        if moment - now > CLOCK_TOLERANCE:
            raise _future_reading(now, tz, moment, what)
        # The device's clock is a little fast: it was read now (and so on today's day).
        moment, frac = now.astimezone(timezone.utc), None
    digits = {"us": 6, "ns": 9}.get(precision, 0)
    frac = ((frac or "") + "0" * 9)[:digits]
    keep = {"hour": 13, "minute": 16}.get(precision)
    stamp = moment.strftime("%Y-%m-%dT%H:%M:%S")
    if keep:  # the units it isn't known to are zero
        stamp = stamp[:keep] + ":00:00"[: 19 - keep]
    stamp += ("." + frac if frac else "") + "Z"
    return time_zones.day_of(moment, tz), stamp, precision


def _rkey(r: dict) -> tuple:
    """Readings in time order: by day, then the meter (one replaced that day), then by the time of day
    where it's known."""
    return (r["on"], r.get("meter") or 0, _meter_life.time_of_day(r), r["value"])


def _moment(r: dict) -> datetime:
    if r.get("at"):
        return datetime.fromisoformat(r["at"][:19]).replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(r["on"]).replace(tzinfo=timezone.utc)


def _elapsed_days(a: dict, b: dict) -> float:
    """Days from reading a to reading b: exact where both have a time of day."""
    if a.get("at") and b.get("at"):
        return (_moment(b) - _moment(a)).total_seconds() / 86_400
    return float((date.fromisoformat(b["on"]) - date.fromisoformat(a["on"])).days)


def _when(r: dict, tz) -> str:
    """A reading's time as people read it, to its precision, in the workspace's zone."""
    precision = r.get("precision") or "day"
    if not r.get("at"):
        return r["on"][: {"year": 4, "month": 7}.get(precision, 10)]
    local = _moment(r).astimezone(tz or timezone.utc)
    shown = local.strftime("%Y-%m-%d %H:%M:%S")[: {"hour": 13, "minute": 16}.get(precision, 19)]
    if precision == "hour":
        shown += ":00"
    if precision in ("us", "ns"):
        shown += "." + r["at"][20:-1]
    return shown


def _is_calendar(unit: str) -> bool:
    return (_norm_unit(unit) or "days") in CALENDAR_UNITS


def _manual_readings(s: GraphStore, org: str, point_id: str) -> list[dict]:
    """A manual point's readings that count, oldest first: a counter's as life when its meter has been
    replaced (core/meter_life.py)."""
    rows = [_meter_life.life(r) for r in s.inn(org, point_id, "OF") if r["label"] == "Reading" and not r.get("voided")]
    return sorted(rows, key=_rkey)


def _readings(s: GraphStore, org: str, point: dict, tz=None) -> list[dict]:
    """A point's readings, oldest first, one per day for a feed (its last that day,
    the days as they fall in ``tz``, the workspace's zone)."""
    if point.get("source") == "automated":
        return _meter_life.fed(point, s.series.daily(org, point["id"], tz=tz))
    return _manual_readings(s, org, point["id"])


def _reading_at(readings: list[dict], day: str) -> float | None:
    """The counter on ``day``: interpolated between the readings either side, the
    last one before it, or None if every reading is later."""
    before = [r for r in readings if r["on"] <= day]
    after = [r for r in readings if r["on"] > day]
    if not before:
        return None
    a = before[-1]
    if not after:
        return a["value"]
    b = after[0]
    span = (date.fromisoformat(b["on"]) - date.fromisoformat(a["on"])).days
    frac = (date.fromisoformat(day) - date.fromisoformat(a["on"])).days / span if span else 0
    return a["value"] + frac * (b["value"] - a["value"])


def _rate(readings: list[dict]) -> float | None:
    """Units per day over the last year of readings (None with fewer than two)."""
    if len(readings) < 2:
        return None
    last = readings[-1]
    cutoff = (date.fromisoformat(last["on"]) - timedelta(days=365)).isoformat()
    window = [r for r in readings if r["on"] >= cutoff]
    first = window[0] if len(window) > 1 else readings[-2]
    days = _elapsed_days(first, last)
    return (last["value"] - first["value"]) / days if days > 0 else None


def _estimate_reading(readings: list[dict], day: str) -> tuple[float | None, bool]:
    """A counter's reading on ``day`` worked out from its readings, and whether it is
    an estimate (False only for a reading taken that day): interpolated between the
    readings either side, else carried forward or back from the recent rate (never
    below 0), else the one reading there is. (None, True) with no readings."""
    if not readings:
        return None, True
    same = [r for r in readings if r["on"] == day]
    if same:
        return same[-1]["value"], False
    first, last = readings[0], readings[-1]
    if first["on"] < day < last["on"]:
        return _reading_at(readings, day), True
    rate = _rate(readings) or 0.0
    if day > last["on"]:
        days = (date.fromisoformat(day) - date.fromisoformat(last["on"])).days
        return round(last["value"] + max(rate, 0.0) * days, 2), True
    days = (date.fromisoformat(first["on"]) - date.fromisoformat(day)).days
    return round(max(0.0, first["value"] - max(rate, 0.0) * days), 2), True


def _reread_tasks(s: GraphStore, org: str, point_id: str, day: str) -> None:
    """A manual counter's readings changed on or before ``day`` (one backdated, struck
    out or corrected): each task by use that goes by it and was last done since then
    takes its last-done reading again, from the readings as they are now. So does an
    item's task whose use is counted by the counters of the positions it was fitted to,
    when this is one of them, and a task or package restarted since then by a reading
    taken from this counter (not one somebody typed)."""
    point = s.node(org, point_id)
    if point.get("source") == "automated" or point.get("kind") != "counter":
        return
    readings = None

    def read(on: str) -> float | None:
        nonlocal readings
        if readings is None:
            readings = _manual_readings(s, org, point_id)
        return _reading_at(readings, on)

    for pkg in s.nodes(org, "WorkPackage"):
        _reread_restarts(s, org, pkg, day, lambda mark: read(mark["from"]) if mark["read_by"] == point_id else None)
    for task in s.nodes(org, "Task"):
        if task.get("restarts") or task.get("restart"):
            _reread_restarts(s, org, task, day, lambda mark, task=task: read(mark["from"]) if mark["read_by"] == point_id
                             else _item_reading(s, org, task, mark, point_id))
        if not task.get("last_done") or task["last_done"] < day:
            continue
        own = _task_point(s, org, task)
        if own is None:
            subject, unit = _subject(s, org, task), _use_unit(task)
            if not (subject and subject["label"] == "Item" and unit):
                continue
            used = _item_usage(s, org, subject["id"], unit, lambda mp: None if mp.get("source") == "automated"
                               else _manual_readings(s, org, mp["id"]))
            if used is None or point_id not in used["points"]:
                continue
            value = _reading_at(used["rows"], task["last_done"])
        elif own["id"] != point_id:
            continue
        else:
            value = read(task["last_done"])
        if value != task.get("last_done_reading"):
            s.patch_node(org, task["id"], {"last_done_reading": value})


def _item_reading(s: GraphStore, org: str, task: dict, mark: dict, point_id: str) -> float | None:
    """The use an item had had when its task was restarted, when that's read by the counter ``point_id``."""
    unit = _use_unit(task)
    if not unit or (s.node(org, mark["read_by"]) or {}).get("label") != "Item":
        return None
    used = _item_usage(s, org, mark["read_by"], unit, lambda mp: None if mp.get("source") == "automated"
                       else _manual_readings(s, org, mp["id"]))
    return _reading_at(used["rows"], mark["from"]) if used and point_id in used["points"] else None


def _reread_restarts(s: GraphStore, org: str, node: dict, day: str, reading) -> None:
    """The restarts of a task or package from ``day`` on, with the readings they were read at as they are now
    (``reading(mark)``; None: not this counter's). A package by hours counts from the corrected one too."""
    def now(mark: dict | None) -> dict | None:
        if not mark or not mark.get("read_by") or mark["from"] < day:
            return mark
        value = reading(mark)
        return mark if value is None else {**mark, "reading": float(value)}

    mark, history = now(node.get("restart")), [now(x) for x in node.get("restarts") or []]
    changes: dict = {}
    if mark != node.get("restart"):
        changes["restart"] = mark
        hours = node.get("hours") or {}
        if mark and hours.get("anchor_reading") == node["restart"].get("reading"):
            changes["hours"] = {**hours, "anchor_reading": mark["reading"]}
    if history != (node.get("restarts") or []):
        changes["restarts"] = history
    if changes:
        s.patch_node(org, node["id"], changes)


def _on_event_only(task: dict) -> bool:
    """A task raised only by its trigger (an event or a reading past a limit): its
    interval is kept but doesn't run, so it's never due on a date."""
    trigger = task.get("trigger")
    return bool(trigger) and not trigger.get("with_interval")


def _short_day(day: str) -> str:
    """A day as a work order's note says it: 7 Nov 2026."""
    d = date.fromisoformat(day)
    return f"{d.day} {d.strftime('%b')} {d.year}"


def _subject(s: GraphStore, org: str, task: dict) -> dict | None:
    """What a task (or work order, or measurement point) is on: a position, an item or
    a location."""
    found = s.out(org, task["id"], "ON")
    return found[0] if found else None


def _use_unit(task: dict) -> str | None:
    """The unit of use a task by use counts (its first limit by use), or None."""
    return next((u for u in (task.get("unit"), task.get("also_unit")) if u and not _is_calendar(u)), None)


def _counter_on(s: GraphStore, org: str, node_id: str, unit: str) -> dict | None:
    """A position's (or item's) use counter in ``unit``: the first by name."""
    points = [mp for mp in s.inn(org, node_id, "ON", "MeasurementPoint")
              if mp.get("kind") == "counter" and not mp.get("retired")
              and _norm_unit(mp["unit"]) == _norm_unit(unit)]
    return sorted(points, key=lambda mp: mp["name"].lower())[0] if points else None


def _use_chain(s: GraphStore, org: str, node_id: str) -> list[str]:
    """Where ``node_id``'s use can be counted, nearest first: itself, the positions above it,
    then the location it's at (the nearest set on it or a position above it) and the
    locations around that. A counter on an asset that's a location (a generator set, an
    aircraft) so counts every position there."""
    out, seen, place = [], set(), None
    while node_id and node_id not in seen:
        seen.add(node_id)
        out.append(node_id)
        if place is None:
            located = s.out(org, node_id, "LOCATED_AT")
            place = located[0]["id"] if located else None
        parents = s.out(org, node_id, "PART_OF")
        node_id = parents[0]["id"] if parents else None
    while place and place not in seen:
        seen.add(place)
        out.append(place)
        parents = [x for x in s.out(org, place, "PART_OF") if x["label"] == "Location"]
        place = parents[0]["id"] if parents else None
    return out


def _use_counter_at(s: GraphStore, org: str, node_id: str, unit: str) -> dict | None:
    """The counter that counts ``node_id``'s use in ``unit``: its own, else the nearest
    position (or item) above it with one, else one on the location it's at or around it
    (:func:`_use_chain`). A propeller runs whenever its air vehicle flies, so its flight
    hours are the air vehicle's. Ages (``Maintenance._use_counter``), tasks by use
    (:func:`_task_point`) and the forecasts' hours maps all find their meter this way."""
    for nid in _use_chain(s, org, node_id):
        counter = _counter_on(s, org, nid, unit)
        if counter is not None:
            return counter
    return None


def _carrier_counter(s: GraphStore, org: str, position_id: str, unit: str) -> dict | None:
    """The counter on the item a position is inside, for a position with none on itself, above it or
    where it is (:func:`_use_counter_at`): a truck built from a design has its hour meter on its own
    serial, and its engine runs whenever the truck does. Only while that item is the one thing ever
    fitted there: once it has been swapped, its meter has counted hours these parts weren't in it for.
    For reading an age only; what an event projects goes by :func:`_task_point`."""
    seen, above = set(), s.out(org, position_id, "PART_OF")
    while above and above[0]["id"] not in seen:
        node = above[0]
        seen.add(node["id"])
        if node["label"] == "Position":
            fitted = [f for f in s.inn(org, node["id"], "AT") if f["label"] == "Fitment" and not f.get("voided")]
            if len(fitted) == 1 and not fitted[0].get("to"):
                held = s.inn(org, fitted[0]["id"], "IN")
                counter = _counter_on(s, org, held[0]["id"], unit) if held else None
                if counter is not None:
                    return counter
        above = s.out(org, node["id"], "PART_OF")
    return None


def _task_point(s: GraphStore, org: str, task: dict) -> dict | None:
    """The use counter a task by use goes by: the one chosen, else its subject's counter in
    the task's unit: a position's own, else the nearest above it (as ages find theirs,
    :func:`_use_counter_at`); an item's own."""
    chosen = task.get("point_id") or task.get("meter_id")
    if chosen:
        return s.node(org, chosen)
    subject = None
    for unit in (task.get("unit"), task.get("also_unit")):
        if unit and not _is_calendar(unit):
            subject = subject or _subject(s, org, task)
            if not subject:
                return None
            point = (_use_counter_at(s, org, subject["id"], unit) if subject["label"] == "Position"
                     else _counter_on(s, org, subject["id"], unit))
            if point:
                return point
    return None


# ---- an item's use: it travels with the item ------------------------------------
# An item with no counter of its own has had, in a unit of use, the sum over its
# fitments of how far its position's counter in that unit went up while it was
# fitted there: an engine's hours since overhaul follow it from truck to truck with
# no meter of its own. Out of a position (in a store, at a repairer) it adds nothing.
# Done, such a task records last_done_reading as the item's use that day (on that
# scale, starting from 0), worked out when the work order closes and carried in its
# event; a reading at one of those positions corrected later re-reads it.

def _item_usage(s: GraphStore, org: str, item_id: str, unit: str, read) -> dict | None:
    """The item's use in ``unit`` as a counter of its own would have read it:
    {"rows": [{on, value}] oldest first, starting from 0 at its first fitment with a
    counter; "points": the counters it came from; "uncounted": the positions it was
    fitted to that have no counter in that unit (their time isn't counted)}.
    ``read(point)`` gives a counter's readings, or None when they can't be read
    (a feed, while projecting): the whole answer is then None."""
    rows, points, uncounted, total = [], set(), [], 0.0
    fitments = sorted((f for f in s.out(org, item_id, "IN") if f["label"] == "Fitment" and not f.get("voided")),
                      key=lambda f: f["from"])
    for f in fitments:
        position = s.out(org, f["id"], "AT")[0]
        counter = _counter_on(s, org, position["id"], unit)
        if counter is None:
            uncounted.append({"id": position["id"], "name": position["name"]})
            continue
        readings = read(counter)
        if readings is None:
            return None
        points.add(counter["id"])
        end = f.get("to")
        within = [r for r in readings if r["on"] >= f["from"] and (end is None or r["on"] <= end)]
        start_on, start = f["from"], _reading_at(readings, f["from"])
        if start is None:
            # Read only after it went in: its use counts from the first reading.
            if not within:
                continue
            start_on, start = within[0]["on"], within[0]["value"]
        last = start
        rows.append({"on": start_on, "value": total})
        for r in within:
            if r["on"] > start_on:
                last = max(last, r["value"])
                rows.append({"on": r["on"], "value": total + last - start})
        if end:
            at_end = _reading_at(readings, end)
            if at_end is not None and at_end > last:
                last = at_end
                rows.append({"on": end, "value": total + last - start})
        total += last - start
    rows.sort(key=lambda r: (r["on"], r["value"]))
    return {"rows": rows, "points": points, "uncounted": uncounted}


def _renew_task(s: GraphStore, org: str, task: dict, day: str, reading=None) -> None:
    """The task was done (or its item renewed) on ``day``: record the date, and the
    counter reading then if it goes by use. A feed's reading comes in the event (the
    projector can't read the time-series store); a manual one is read here."""
    if task.get("last_done") and task["last_done"] >= day:
        return
    changes = {"last_done": day}
    if task.get("last_done_reading_estimated"):
        changes["last_done_reading_estimated"] = False  # read when it was done, not worked out
    if reading is not None:
        changes["last_done_reading"] = reading
    else:
        point = _task_point(s, org, task)
        if point and point.get("source") != "automated":
            changes["last_done_reading"] = _reading_at(_manual_readings(s, org, point["id"]), day)
        elif point is None and _use_unit(task) and (_subject(s, org, task) or {}).get("label") == "Item":
            used = _item_usage(s, org, _subject(s, org, task)["id"], _use_unit(task),
                               lambda mp: None if mp.get("source") == "automated"
                               else _manual_readings(s, org, mp["id"]))
            if used is not None:
                changes["last_done_reading"] = _reading_at(used["rows"], day)
    s.patch_node(org, task["id"], changes)
