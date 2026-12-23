"""The map between dates and operating hours, for one position: its operating plan (its own or
the nearest above), else its hours counter's rate, and the hours that gives per period."""

from __future__ import annotations

from datetime import date, datetime

import numpy as np

from backend.maintenance import service as svc
from backend.maintenance.service import Maintenance
from backend.maintenance.forecasting.windows import CONTINUOUS_NOTE, MAX_POSITIONS, _num, _short


def _carry(m: Maintenance, node: dict, root, today: date, start: date, strict: bool) -> dict:
    """The hours a position runs from today to a later window's start (its map: plan, else hours
    rate, else all the time, as the forecast counts them) and the days: {hours, days, start}."""
    days = (start - today).days
    pre = _hours_map(m, node, root, today, start, strict=strict)
    if pre is None:
        hours = 24.0 * days  # no duty and no rate: it runs all the time (running_clock)
    else:
        moment = datetime.combine(start, datetime.min.time())
        hours = float(np.atleast_1d(pre["usage"].model_time([moment], unit="hours"))[0])
    return {"hours": max(0.0, hours), "days": float(days), "start": start.isoformat()}


# ---- the map between dates and operating hours, for one position ------------------------------

def _hours_map(m: Maintenance, pos: dict, root, start: date, end_excl: date, strict: bool = False) -> dict | None:
    """The position's map from dates to operating hours over the horizon: from its operating
    plan (anchored on its hours counter's latest reading, when it has one), else the hours
    counter's recent rate; {usage, basis {kind, text}, counter, reading}. None with neither.
    ``strict`` (the forecast details): with neither, running all the time, 24 h a day (Derryn,
    21 and 23 Nov 2026: duty, then the readings' rate, then 24 h a day), anchored on the latest
    hours reading, else 0 h today; basis kind "continuous" says it's assumed. The same maps as a
    task's next due (service.meter_usage), so the two agree."""
    counter = svc._counter_on(m.s, m.org, pos["id"], "hours")
    above = False
    if counter is None:
        # No counter here: the one above it counts its hours (a gearbox runs whenever its conveyor
        # does), as its age and a task's next due read them.
        counter = m._use_counter(pos["id"], "hours")
        above = counter is not None
    readings = svc._readings(m.s, m.org, counter, m.tz) if counter else []
    held_by = svc._subject(m.s, m.org, counter) if above else None

    def said(basis: dict) -> dict:
        # Counted on a meter above it: say which (the seal's hours are its pump's meter).
        if not held_by:
            return basis
        return {**basis, "text": f"{basis['text']}; {svc.meter_words(counter, held_by)}",
                "meter": {"id": counter["id"], "name": counter.get("name") or "",
                          "on": {"id": held_by["id"], "name": held_by.get("name") or ""}}}

    if counter and readings:
        mapped = m._usage_map(pos["id"], counter, readings, root, start=start.isoformat(),
                              end=end_excl.isoformat())
        if mapped is not None:
            return {"usage": mapped["usage"], "basis": said(mapped["basis"]), "counter": counter, "readings": readings,
                    "above": above}
    duty = m.duty_of(pos["id"], root)
    if duty is not None:
        usage = duty["plan"].forecast(start, end_excl)
        where = f", from {duty['inherited_from']['name']}" if duty["inherited_from"] else ""
        text = f"Hours from the operating plan ({duty['text']}{where}); {_anchor_words(m, pos)}"
        if duty["ended"]:
            text += f"; the plan ended on {_short(duty['ended'])}: nothing runs after it"
        return {"usage": usage, "counter": counter, "readings": readings,
                "basis": {"kind": "plan", "text": text, "plan": duty["text"], "inherited_from": duty["inherited_from"],
                          "ended": duty["ended"], "reading": None}}
    # No duty: the readings' rate, else (strict) running all the time, on the maps next due uses.
    last = readings[-1] if readings else None
    rate = svc._rate(readings) if counter and len(readings) >= 2 else None
    if rate and rate > 0:
        per_day = min(rate, 24.0)
        usage = svc.meter_usage(start, end_excl, last, per_day)
        text = f"{svc.rate_text(per_day)}, anchored on {float(last['value']):,.6g} h on {_short(last['on'])}"
        return {"usage": usage, "counter": counter, "readings": readings, "above": above,
                "basis": said({"kind": "rate", "text": text, "rate_per_day": _num(per_day),
                               "reading": {"value": last["value"], "on": last["on"][:10]}})}
    if strict:
        usage = svc.meter_usage(start, end_excl, last)
        value = float(last["value"]) if last else 0.0
        anchor = (f", from {value:,.6g} h on {_short(last['on'])}" if last else ", counted from 0 h today (no hours reading)")
        basis = {"kind": "continuous", "reading": {"value": value, "on": last["on"][:10] if last else start.isoformat()},
                 "text": f"{CONTINUOUS_NOTE}{anchor}"}
        return {"usage": usage, "counter": counter, "readings": readings, "above": above,
                "basis": said(basis) if last else basis}
    return None


def _counters_below(m: Maintenance, pos: dict, limit: int = 3) -> list[tuple[dict, dict, dict]]:
    """The hours counters with a reading on positions inside ``pos`` (nearest first, at most
    ``limit``): [(position, counter, last reading)]. Each counts its own position's age, and the
    plan above projects it from its latest reading."""
    found, queue, seen = [], [pos["id"]], {pos["id"]}
    while queue and len(found) < limit and len(seen) <= MAX_POSITIONS:
        kids = [c for c in m.s.inn(m.org, queue.pop(0), "PART_OF") if c["label"] == "Position" and not c.get("retired")]
        for kid in sorted(kids, key=lambda c: c.get("name", "").lower()):
            if kid["id"] in seen:
                continue
            seen.add(kid["id"])
            queue.append(kid["id"])
            counter = svc._counter_on(m.s, m.org, kid["id"], "hours")
            readings = svc._readings(m.s, m.org, counter, m.tz) if counter else []
            if readings and len(found) < limit:
                found.append((kid, counter, readings[-1]))
    return found


def _anchor_words(m: Maintenance, pos: dict) -> str:
    """Where a position's ages are counted from when it has no hours counter of its own: the
    counters below it ("the age of Impeller is projected by the plan from its hours counter: 2,610 h
    on 1 Dec 2026"), else that there's none here or below."""
    below = _counters_below(m, pos, 4)
    if not below:
        return "no hours counter reading here or below to count ages from"
    if len(below) == 1:
        kid, _counter, last = below[0]
        return (f"the age of {kid.get('name') or 'the position below'} is projected by the plan from its hours "
                f"counter ({float(last['value']):,.6g} h on {_short(last['on'])})")
    shown = [kid for kid, _c, _r in below[:3]]
    alike = len({kid.get("name") for kid in shown}) < len(shown)  # twelve drives' "Drive bearing": say whose

    def words(kid):
        name = kid.get("name") or "a position"
        over = next((p for p in m.s.out(m.org, kid["id"], "PART_OF") if p.get("name")), None) if alike else None
        return f"{over['name']} › {name}" if over else name

    names = ", ".join(map(words, shown)) + (" and others" if len(below) > 3 else "")
    return f"ages below are projected by the plan from each one's own hours counter ({names})"


def _period_hours(hours_map: dict | None, period: str, n: int) -> list[float] | None:
    """The operating hours in each calendar period of the horizon from a position's map
    (RePyability's ``UsageForecast.by_period``), or None with no map."""
    if hours_map is None:
        return None
    got = hours_map["usage"].by_period(period).usage.get("hours")
    return [float(x) for x in got][:n] if got is not None else None


def _own_hours(hours_map: dict | None) -> bool:
    """Whether a position's hours are its own to show: from its own plan, its own counter's
    rate, or a plan above it anchored on its own counter. Hours taken unchanged from the plan
    above (a child with no counter) or assumed (running all the time) are the parent's or no
    one's, so a table of hours by position leaves them out."""
    if hours_map is None or hours_map.get("above"):
        return False  # the counter above it counts these hours: they're that position's
    basis = hours_map["basis"]
    if basis["kind"] == "continuous":
        return False
    return not (basis.get("inherited_from") and basis.get("reading") is None)
