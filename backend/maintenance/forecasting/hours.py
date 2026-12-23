"""The map between dates and operating hours, for one position: its operating plan (its own or
the nearest above), else its hours counter's rate, and the hours that gives per period. And the same
for a unit of use that isn't hours (km, landings): what the plan drives of it, else its counter's rate."""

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


def _on_dates(m: Maintenance, plan, start: date, end_excl: date):
    """An operating plan laid on dates (its ``UsageForecast``), once per read for the positions that share it."""
    memo = m._memo.setdefault("duty_on_dates", {})
    key = (id(plan), start, end_excl)
    if key not in memo:
        memo[key] = (plan, plan.forecast(start, end_excl))  # the plan is kept, so its id stays its own
    return memo[key][1]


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
        usage = _on_dates(m, duty["plan"], start, end_excl)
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


def runs_words(basis: dict) -> dict:
    """How a position runs ahead, as a fact beside the figures that rest on it: {kind, text}, from its map's
    ``basis``: its duty ("About 7,000 hours a year"), its hours counter's rate, or all the time, 24 h a day."""
    kind = basis.get("kind")
    if kind == "plan":
        text = basis["plan"] + (f", until {_short(basis['ended'])}" if basis.get("ended") else "")
    elif kind == "rate" and basis.get("rate_per_day"):
        text = f"About {basis['rate_per_day']:,.3g} h a day, from the hours readings (no duty set)"
    else:
        text = "All the time, 24 h a day (no duty set)"
    return {"kind": kind or "continuous", "text": text}


# ---- the map between dates and a unit of use that isn't hours (km, cycles, landings) -----------

def _amount_a_day(per_day: float, unit: str) -> str:
    return f"{per_day:,.4g} {unit} a day"


def _counter_at(m: Maintenance, pos: dict, counter: dict) -> str:
    """A counter by name, and what it's on when that isn't the position: "Landings on Survey aircraft"."""
    held = m.s.out(m.org, counter["id"], "ON")
    return counter["name"] + (f" on {held[0]['name']}" if held and held[0]["id"] != pos["id"] else "")


def _use_map(m: Maintenance, pos: dict, unit: str, root, start: date, end_excl: date) -> dict | None:
    """The position's map from dates to ``unit`` over the window: what its operating plan drives of it (its
    own or the nearest above: "about 3,220 km a week"), else its counter's recent rate; {usage, unit (the
    meter to read it from), basis {kind, text}}. None with neither: nothing says how fast it adds up, and it
    is never assumed."""
    from backend.maintenance import forecast as class_fc
    from backend.maintenance import schedule

    duty = m.duty_of(pos["id"], root)
    if duty is not None:
        usage = _on_dates(m, duty["plan"], start, end_excl)
        try:
            usage.reading(unit)
        except (ValueError, TypeError):
            usage = None  # the plan has no meter of it (hours alone)
        if usage is not None and usage.duty() > 0 and not usage.model_time([_start_of(end_excl)], unit=unit)[0] > 0:
            usage = None  # it runs, and says nothing of this: starts, on a plan that runs all the time
        if usage is not None:
            where = f", from {duty['inherited_from']['name']}" if duty["inherited_from"] else ""
            text = f"{unit} from the operating plan ({duty['text']}{where})"
            if duty["ended"]:
                text += f"; the plan ended on {_short(duty['ended'])}: nothing runs after it"
            return {"usage": usage, "unit": unit, "basis": {"kind": "plan", "text": text}}
    counter = m._use_counter(pos["id"], unit)
    readings = svc._readings(m.s, m.org, counter, m.tz) if counter else []
    rate, _n = class_fc._counter_rate(readings)
    if not rate:
        return None
    # Under a name of its own: RePyability counts "starts" from a plan's runs alone.
    meter = f"counted {unit}"
    usage = schedule.DutyPlan(schedule.Rate(rate, per="day", meter=meter)).forecast(start, end_excl)
    return {"usage": usage, "unit": meter, "basis": {
        "kind": "rate", "text": f"{unit} from the readings of {_counter_at(m, pos, counter)}, about "
                                f"{_amount_a_day(rate, unit)} (no duty in {unit} set)"}}


def _use_now(m: Maintenance, pos: dict, fitment: dict, unit: str, root) -> dict:
    """What the item fitted has run in ``unit`` by today: {age, note} or {reason}. Read some days ago with
    only the plan to say how fast it adds up, it's carried to today through the plan."""
    from backend.maintenance import forecast as class_fc

    use = class_fc._use_age(m, pos["id"], fitment, unit)
    if use.get("age") is None:
        alone = class_fc._use_age(m, pos["id"], fitment, unit, age_only=True)
        use = alone if alone.get("age") is not None else use
    if use.get("age") is None:
        return {"reason": use.get("reason") or f"its age in {unit} isn't known"}
    age, note = float(use["age"]), ""
    since = max(str(use.get("as_of") or "")[:10], str(fitment.get("from") or "")[:10]) if use.get("as_of") else None
    if since and since < m.today():
        today = date.fromisoformat(m.today())
        mapped = _use_map(m, pos, unit, root, date.fromisoformat(since), today)
        if mapped is not None:
            added = float(np.atleast_1d(mapped["usage"].model_time([_start_of(today)], unit=mapped["unit"]))[0])
            how = "by its duty" if mapped["basis"]["kind"] == "plan" else "at the rate of its readings"
            note = f" ({age:,.6g} read on {_short(use['as_of'])}, {added:,.4g} since {how})"
            age += added
    return {"age": age, "note": note}


def _start_of(day: date) -> datetime:
    return datetime.combine(day, datetime.min.time())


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
