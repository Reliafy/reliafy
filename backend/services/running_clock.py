"""A model's running time meeting the calendar at a position: through its duty.

A model in running hours (``hours``, ``operating hours``, ``running hours``,
``flight hours``) counts the time the part runs, not the calendar's. Where it
meets a calendar interval *for a position* (an RCM decision's evidence, a task's
interval, a Strategy calculation run from the position, a forecast, the spares
for the year), the hours become days at the rate that position runs (Derryn, 21
Nov 2026: "it should assume continuous use unless there is a duty against that
position"):

* with an operating plan on the position (its own, or the one it inherits from
  the position above it, as ``Maintenance.duty_of`` resolves it): at the plan's
  hours a day over the next year, worked out by RePyability
  (``DutyPlan.forecast(...).duty()``: the share of the time it runs, outages and
  utilisation included). A plan of 8 hours a day gives 1,000 h ≈ 125 days;
* with none: all the time, 24 hours a day (1,000 h ≈ 41.7 days).

The rate is the average over the year ahead, so a plan that varies (16 h on
weekdays, none at weekends) converts at its mean (about 11.4 h a day); the dates
of a task by use still come from the plan itself (``Maintenance._usage_map``).
Where a span has a start, a clock from an operating plan also carries the plan
itself (``timeline``: RePyability's ``DutyPlan``, from the day it was read), and
:func:`hours_between` and :func:`reached` read the plan's real timeline instead
of its average (Missions and Optimise, Dec 2026): a two-week campaign of 20-hour
days is 280 h, not two weeks at the year's average. RePyability computes; this
module only asks it and says which way it went.

Units of use that are not time (km, miles, cycles, starts, landings) meet the
calendar through the duty only when it gives a rate in that unit: the plan's
other meters (400 km a day, operating_plan.py's ``meters``) or the starts its
runs and shifts give. Otherwise the conversion is refused in plain words
(:func:`refusal`), never skipped silently.

With no position at all (a stand-alone Strategy calculation, an RCM study, a
diagram), :mod:`backend.services.model_units` keeps today's rule: plain hours are
calendar hours (24 a day), and other running-hour units don't convert.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional

from backend.optional import noted
from backend.units import canonical_unit, normalize_unit, unit_in_text, with_unit

#: Spellings of an hour of running (lower case, trimmed). Plain "hours" is one of them at a
#: position: a part's hours there are the hours it runs.
RUNNING_HOURS = frozenset({
    "hour", "operating hour", "operating hours", "op hr", "op hrs", "op hours", "operating hrs",
    "running hour", "running hours", "run hour", "run hours", "run hrs", "hours run",
    "flight hour", "flight hours", "fh", "engine hour", "engine hours", "service hour", "service hours",
})
#: Days in one of each calendar unit (the app's one convention: backend.units.DAYS_PER).
CALENDAR_DAYS = {"day": 1.0, "week": 7.0, "month": 365.25 / 12, "year": 365.25}
#: The span the duty's hours a day are averaged over, from today.
HORIZON_DAYS = 365


def _key(unit) -> str:
    text = str(unit or "").strip().lower().rstrip(".")
    return normalize_unit(text) or ""


def is_running_hours(unit) -> bool:
    """Whether ``unit`` is an hour of running ("hours", "operating hours", "flight hours")."""
    text = str(unit or "").strip().lower().rstrip(".")
    return bool(text) and (text in RUNNING_HOURS or _key(text) in RUNNING_HOURS)


def is_calendar(unit) -> bool:
    """Whether ``unit`` is a calendar unit of a day or more (days, weeks, months, years)."""
    return _key(unit) in CALENDAR_DAYS


_TIME_UNITS = frozenset({"second", "minute"}) | frozenset(CALENDAR_DAYS)


def is_use(unit) -> bool:
    """Whether ``unit`` counts use that isn't time (km, miles, cycles, starts, landings): known,
    not blank, not running hours and not the calendar."""
    key = _key(unit)
    return bool(key) and key not in _TIME_UNITS and not is_running_hours(unit)


def use_word(unit) -> str:
    """A unit of use for a sentence: "km", "miles", "cycles", "starts"."""
    key = _key(unit)
    if key == "km":
        return "km"
    if key == "mile":
        return "miles"
    return unit_in_text(canonical_unit(unit))


def _fmt(value: float) -> str:
    from backend.services.strategy import fmt_num

    return fmt_num(value)


@dataclass(frozen=True)
class Clock:
    """How a position runs, as hours a day: ``basis`` "duty" (from its operating plan),
    "continuous" (no plan: all the time) or "idle" (its plan gives no running in the year
    ahead: nothing converts). ``steady``: the same hours every day."""

    hours_per_day: float
    basis: str
    steady: bool = True
    plan: str = ""
    inherited_from: Optional[str] = None
    #: Use that isn't time, a day on average over the year ahead: ((meter, amount), ...).
    meters: tuple = ()
    #: The operating plan itself (RePyability's DutyPlan.to_dict, as JSON) and the day it was read
    #: (ISO): spans with a start are read on its real timeline (:func:`hours_between`, :func:`reached`).
    timeline: Optional[str] = None
    start: Optional[str] = None

    def per_day(self, unit) -> Optional[tuple]:
        """(amount a day in ``unit``, the meter it came from) for running hours or a unit of use
        the duty gives a rate in (km from a km meter, miles from it too); None otherwise."""
        from backend.units import KM_PER

        if is_running_hours(unit):
            return (self.hours_per_day, "h") if self.converts else None
        key = _key(unit)
        for name, amount in self.meters:
            if amount > 0 and _key(name) == key:
                return amount, name
        if key in KM_PER:
            for name, amount in self.meters:
                if amount > 0 and _key(name) in KM_PER:
                    return amount * KM_PER[_key(name)] / KM_PER[key], name
        return None

    @property
    def converts(self) -> bool:
        return self.hours_per_day > 0

    def rate_words(self) -> str:
        """"8 h a day", "11.4 h a day on average"."""
        words = f"{_fmt(self.hours_per_day)} h a day"
        return words if self.steady else f"{words} on average"

    def where(self, unit=None) -> str:
        """How a conversion went, to follow a number: " at this position's duty (8 h a day)",
        " at this position's duty (400 km a day)" for ``unit`` km, ", assuming it runs all the
        time (no duty set for this position)"."""
        if unit is not None and is_use(unit):
            rate = self.per_day(unit)
            words = f"{with_unit(_fmt(rate[0]), use_word(unit))} a day" if rate else ""
        else:
            words = self.rate_words()
        if self.basis == "continuous":
            return ", assuming it runs all the time (no duty set for this position)"
        if self.basis == "idle" and not (unit is not None and is_use(unit)):
            return ": its operating plan gives no running in the year ahead"
        whose = f"the duty it takes from {self.inherited_from}" if self.inherited_from else "this position's duty"
        return f" at {whose} ({words})"

    def to_dict(self) -> dict:
        import json

        out = {"hours_per_day": round(self.hours_per_day, 4), "basis": self.basis, "steady": self.steady,
               "plan": self.plan, "inherited_from": self.inherited_from, "text": self.where().lstrip(" ,:"),
               "where": self.where(), "meters": {name: round(amount, 6) for name, amount in self.meters}}
        if self.timeline:
            out["timeline"] = {"plan": json.loads(self.timeline), "start": self.start}
        return out


    @classmethod
    def from_dict(cls, data) -> Optional["Clock"]:
        """A clock saved with an analysis's inputs (:meth:`to_dict`), or None."""
        if not isinstance(data, dict):
            return None
        try:
            hours = float(data.get("hours_per_day"))
        except (TypeError, ValueError):
            return None
        basis = data.get("basis") if data.get("basis") in ("duty", "continuous", "idle") else "duty"
        meters = []
        for name, amount in (data.get("meters") or {}).items() if isinstance(data.get("meters"), dict) else ():
            try:
                meters.append((str(name), float(amount)))
            except (TypeError, ValueError):
                continue
        timeline, start = None, None
        tl = data.get("timeline")
        if isinstance(tl, dict) and isinstance(tl.get("plan"), dict) and tl.get("start"):
            import json

            timeline, start = json.dumps(tl["plan"], sort_keys=True), str(tl["start"])[:10]
        return cls(hours, basis, bool(data.get("steady", True)), str(data.get("plan") or ""),
                   data.get("inherited_from") or None, tuple(meters), timeline, start)


CONTINUOUS = Clock(24.0, "continuous")


def from_duty(plan, start: date, plan_text: str = "", inherited_from: Optional[str] = None) -> Clock:
    """A position's clock from its duty plan (RePyability's ``DutyPlan``): its hours a day
    over the year from ``start``."""
    end = start + timedelta(days=HORIZON_DAYS)
    usage = plan.forecast(start, end)
    hours_per_day = 24.0 * float(usage.duty())
    daily = [float(h) for h in (usage.by_period("day").usage.get("hours") or ())]
    steady = bool(daily) and max(daily) - min(daily) < 1e-6
    # Its other meters (km from a rate, starts from its runs and shifts), a day over the same year.
    first, last = usage.at(start), usage.at(end)
    meters = tuple((name, (float(last[name]) - float(first[name])) / HORIZON_DAYS)
                   for name in plan.meters() if name != "hours")
    if hours_per_day <= 1e-9:
        return Clock(0.0, "idle", True, plan_text, inherited_from, meters)
    import json

    try:
        timeline = json.dumps(plan.to_dict(), sort_keys=True, default=str)
    except (TypeError, ValueError, AttributeError):  # a plan the library can't save: its average only
        timeline = None
    return Clock(hours_per_day, "duty", steady, plan_text, inherited_from, meters, timeline,
                 start.isoformat() if timeline else None)


def for_position(m, position_id: Optional[str], root: Optional[str] = None) -> Clock:
    """The clock ``position_id`` (a position, or the item on one) runs to: its duty, else
    continuous. Memoised per read on ``m`` (a Maintenance)."""
    if not position_id or m is None:
        return CONTINUOUS
    memo = m._memo.setdefault("running_clock", {})
    key = (position_id, root)
    if key in memo:
        return memo[key]
    # The duty plan is on the graph and the clock runs from today: kept, per process,
    # until the graph changes or the day does (read_cache.py). A Clock is frozen.
    from backend.maintenance.read_cache import cached

    if getattr(m, "_plan_whatif", None):
        # An unsaved what-if plan (Maintenance.plan_whatif): never from, or into, the cache of saved plans.
        clock = _clock_of(m, position_id, root)
        memo[key] = clock
        return clock
    clock = cached(getattr(m, "s", None),
                   ("running_clock", getattr(m, "org", None), position_id, root, m.today(), getattr(m, "time_zone", None)),
                   lambda: _clock_of(m, position_id, root), frozen=True)
    memo[key] = clock
    return clock


def for_built(m, position_id: Optional[str]) -> Optional[tuple]:
    """(clock, how many) of the items built from a design's position, when the design has no duty of its
    own and every one of them runs to the same one; else None. A design is the drawing, not a machine:
    its hours meet the calendar at the duty its items run to."""
    if not position_id or m is None or for_position(m, position_id).basis != "continuous":
        return None
    memo = m._memo.setdefault("built_clock", {})
    if position_id not in memo:
        clocks = [for_position(m, p["id"]) for p in m.s.inn(m.org, position_id, "IMPLEMENTS")
                  if p.get("label") == "Position" and not p.get("retired")]
        same = {(c.basis, round(c.hours_per_day, 6), c.plan) for c in clocks}
        memo[position_id] = (clocks[0], len(clocks)) if len(same) == 1 and clocks[0].basis == "duty" else None
    return memo[position_id]


def built_conversion(from_unit, to_unit, built: Optional[tuple]) -> Optional[dict]:
    """:func:`conversion` at the duty of the items built from a design (:func:`for_built`); None with no
    such duty, or where none comes into it (days to months)."""
    conv = conversion(from_unit, to_unit, built[0]) if built is not None else None
    return conv if conv and conv.get("clock") is not None else None


def built_note(from_unit, to_unit, built: Optional[tuple], amount: Optional[float]) -> str:
    """What ``amount`` comes to on a design whose items run to one duty: that first, then the figure with
    no duty, named as the assumption it is: "5,650 h ≈ 16.9 months at the duty of the 3 items built from
    it (about 4,000 hours a year); 7.73 months if it ran all the time". "" when there's none to say."""
    conv = built_conversion(from_unit, to_unit, built)
    always = conversion(from_unit, to_unit, CONTINUOUS)
    if conv is None or always is None or amount is None:
        return ""
    clock, n = built
    plan = clock.plan or clock.rate_words()
    words = plan[:1].lower() + plan[1:] if plan.startswith("About ") else plan
    whose = "the item built from it" if n == 1 else f"the {n} items built from it"
    return (f"{_amount(amount, conv['from'])} ≈ {_amount(amount * conv['factor'], conv['to'])} at the duty of {whose} "
            f"({words}); {_amount(amount * always['factor'], always['to'])} if it ran all the time")


def _clock_of(m, position_id: str, root: Optional[str]) -> Clock:
    try:
        duty = m.duty_of(position_id, root)
    except Exception:  # noqa: BLE001 - a position that's gone, or no plan to read: runs all the time
        noted("services.running_clock._clock_of")
        duty = None
    if duty is None:
        clock = CONTINUOUS
    else:
        try:
            clock = from_duty(duty["plan"], date.fromisoformat(m.today()), duty.get("text") or "",
                              (duty.get("inherited_from") or {}).get("name"))
        except (ValueError, TypeError):
            clock = CONTINUOUS
    return clock


# ---- the plan's real timeline (spans with a start) ---------------------------------------------

#: How far ahead a crossing is looked for on the plan's timeline.
TIMELINE_YEARS = 10


def _naive(moment):
    return moment.replace(tzinfo=None) if getattr(moment, "tzinfo", None) is not None else moment


def _duty(clock: Optional[Clock]):
    """The clock's operating plan as RePyability's DutyPlan, or None (no plan, or none saved with it)."""
    if clock is None or not clock.timeline or clock.basis != "duty":
        return None
    import json

    from repyability.schedule import DutyPlan

    try:
        return DutyPlan.from_dict(json.loads(clock.timeline))
    except (TypeError, ValueError, KeyError):
        return None


def _moment(day):
    from datetime import datetime

    if isinstance(day, datetime):
        return _naive(day)
    return datetime.combine(date.fromisoformat(str(day)[:10]), datetime.min.time())


def has_timeline(clock: Optional[Clock]) -> bool:
    """Whether spans at ``clock`` are read on its plan's real timeline: it carries its operating plan
    and the plan varies from day to day (shifts with weekends off, a campaign, set runs). A plan that
    gives the same hours every day converts at its rate, which is the same thing."""
    return clock is not None and not clock.steady and _duty(clock) is not None


def hours_between(clock: Optional[Clock], first, last) -> Optional[float]:
    """The operating hours the plan gives from ``first`` to ``last`` (days at 00:00, or moments, in
    the site's time): RePyability's ``DutyPlan.forecast`` on the plan as it really is (set runs,
    shifts, a campaign), not its average. None without a plan."""
    plan = _duty(clock)
    if plan is None:
        return None
    a, b = _moment(first), _moment(last)
    if b <= a:
        return 0.0
    usage = plan.forecast(a, b)
    return float(usage.at(b)["hours"]) - float(usage.at(a)["hours"])


def reached(clock: Optional[Clock], hours: float, first=None):
    """The moment (site time, naive) the plan has run ``hours`` operating hours from ``first``
    (default the day the clock was read): RePyability's ``UsageForecast.when``. None without a plan,
    or when it doesn't run that much within 10 years."""
    from dateutil.relativedelta import relativedelta

    plan = _duty(clock)
    if plan is None:
        return None
    a = _moment(first or clock.start)
    usage = plan.forecast(a, a + relativedelta(years=TIMELINE_YEARS))
    try:
        crossing = usage.when(hours=float(usage.at(a)["hours"]) + float(hours))
    except (ValueError, KeyError):
        return None
    moment = getattr(crossing, "moment", None)
    return _naive(moment) if moment is not None else None


def timeline_words(clock: Clock) -> str:
    """" on this position's operating plan as it runs (Mon-Fri 06:00-22:00; …)" for a span read on
    the plan's timeline."""
    whose = f"the operating plan it takes from {clock.inherited_from}" if clock.inherited_from \
        else "this position's operating plan"
    return f" on {whose} as it runs ({clock.plan})" if clock.plan else f" on {whose} as it runs"


def days_in(unit, clock: Optional[Clock] = None) -> Optional[float]:
    """Days in one of ``unit``: a calendar unit's, an hour of running's at ``clock``. With
    no clock (no position), a plain hour is a calendar hour (1/24) and other running-hour
    units have none; None for units of use (cycles, km) and an idle clock."""
    key = _key(unit)
    if key in CALENDAR_DAYS:
        return CALENDAR_DAYS[key]
    if clock is None:
        return 1 / 24 if key == "hour" else None
    rate = clock.per_day(unit)
    return 1.0 / rate[0] if rate else None


def conversion(from_unit, to_unit, clock: Optional[Clock]) -> Optional[dict]:
    """``{"from", "to", "factor", "clock"}`` (``factor``: ``to_unit`` per ``from_unit``) when
    one side is running hours and the other the calendar, at ``clock``; otherwise
    :func:`backend.services.model_units.conversion` (days to months, km to miles: no clock),
    or None. With ``clock`` None this is ``model_units``' rule exactly."""
    from backend.services import model_units

    if clock is not None and _meets(from_unit, to_unit):
        a, b = days_in(from_unit, clock), days_in(to_unit, clock)
        if a is None or b is None:
            return None
        use = from_unit if not is_calendar(from_unit) else to_unit
        return {"from": canonical_unit(from_unit), "to": canonical_unit(to_unit), "factor": a / b, "clock": clock,
                "use": use}
    return model_units.conversion({"unit": from_unit}, to_unit)


def _meets(a, b) -> bool:
    """Whether one unit is running hours or use and the other the calendar."""
    def counts(u):
        return is_running_hours(u) or is_use(u)

    return (counts(a) and is_calendar(b)) or (is_calendar(a) and counts(b))


def refusal(from_unit, to_unit, clock: Optional[Clock], what: str = "model") -> Optional[str]:
    """Why ``from_unit`` can't meet ``to_unit`` at a position (``clock``), in plain words, or None
    when it can (or nothing meets the calendar, or there's no position): a unit of use (km,
    cycles) with no rate in it in the duty; running hours on a plan that gives no running."""
    if clock is None or not _meets(from_unit, to_unit):
        return None
    use, cal = (from_unit, to_unit) if not is_calendar(from_unit) else (to_unit, from_unit)
    if clock.per_day(use) is not None:
        return None
    word, cal_word = use_word(use), unit_in_text(canonical_unit(cal))
    if is_running_hours(use):
        return (f"This {what} is in {word}, but this position's operating plan gives no running in the year ahead, "
                f"so its hours can't be read against {cal_word}. Change the plan for this position.")
    from backend.units import KM_PER

    how = "how far it goes" if _key(use) in KM_PER else f"how many {word} it does"
    return (f"This {what} is in {word}, so it can't be read against {cal_word} without knowing {how}. "
            f"Set a duty in {word} per day for this position.")


def same_clock(a, b) -> bool:
    """Whether two units count the same thing: both hours of running ("flight hours" and
    "hours" at a position), or the same unit."""
    if is_running_hours(a) and is_running_hours(b):
        return True
    ka, kb = _key(a), _key(b)
    return bool(ka) and ka == kb


def _amount(value: float, unit) -> str:
    if is_running_hours(unit):
        return f"{_fmt(value)} h"
    if is_use(unit):
        return with_unit(_fmt(value), use_word(unit))
    return with_unit(_fmt(value), unit_in_text(canonical_unit(unit)))


def note(conv: dict, amount: Optional[float] = None, what: str = "answer", source: str = "model") -> str:
    """What a conversion did, in words. At a position: "1,000 h ≈ 125 days at this
    position's duty (8 h a day)" with ``amount`` (in the ``from`` unit), else "model in
    hours, answer in days: converted at this position's duty (8 h a day)". Without a
    clock, model_units' note ("… converted at 1 day = 24 hours, running all the time")."""
    clock = conv.get("clock")
    if clock is None:
        from backend.services import model_units

        return model_units.used_note(conv, what, source)
    where = clock.where(conv.get("use"))
    if amount is not None:
        return f"{_amount(amount, conv['from'])} ≈ {_amount(amount * conv['factor'], conv['to'])}{where}"
    return f"{source} in {unit_in_text(conv['from'])}, {what} in {unit_in_text(conv['to'])}: converted{where}"


def public(conv: Optional[dict]) -> Optional[dict]:
    """A conversion for a JSON answer: its clock as a dict."""
    if not conv:
        return conv
    out = {k: v for k, v in conv.items() if k != "clock"}
    if conv.get("clock") is not None:
        out["clock"] = conv["clock"].to_dict()
    return out


def with_calendar(result: dict, key: str, unit, clock) -> dict:
    """A Strategy answer run from a position with its ``key`` (an interval in running hours)
    also on the calendar: ``calendar`` {value, unit: "days", note: "1,000 h ≈ 125 days at this
    position's duty (8 h a day)", clock}. ``clock``: a Clock or its dict; as it is otherwise."""
    clock = clock if isinstance(clock, Clock) else Clock.from_dict(clock)
    try:
        value = float(result.get(key))
    except (TypeError, ValueError):
        return result
    if clock is None or not (is_running_hours(unit) or is_use(unit)):
        return result
    why = refusal(unit, "days", clock)
    if why:
        return {**result, "calendar": {"value": None, "unit": "days", "note": why, "refused": True,
                                       "clock": clock.to_dict()}}
    conv = conversion(unit, "days", clock)
    if conv is None:
        return result
    if is_running_hours(unit) and has_timeline(clock):
        # The plan as it runs from the day it was read, not its yearly average (Dec 2026).
        days, words = timeline_days(clock, value)
        if days is not None:
            return {**result, "calendar": {"value": days, "unit": "days", "note": words, "clock": clock.to_dict(),
                                           "timeline": True}}
    return {**result, "calendar": {"value": value * conv["factor"], "unit": "days", "note": note(conv, value),
                                   "clock": clock.to_dict()}}


def timeline_days(clock: Clock, hours: float, first=None) -> tuple:
    """(days, words) for ``hours`` operating hours from ``first`` (default the day the clock was read)
    on the plan's real timeline: "1,000 h ≈ 87.6 days on this position's operating plan as it runs
    (…), from 1 Dec 2026 to 26 Feb 2027 14:00 (the yearly average, 11.8 h a day, would give 85
    days)". (None, why) when the plan doesn't run that much within 10 years."""
    a = _moment(first or clock.start)
    end = reached(clock, hours, a)
    if end is None:
        return None, (f"{_amount(hours, 'hours')} isn't reached within {TIMELINE_YEARS} years"
                      f"{timeline_words(clock)}.")
    days = (end - a).total_seconds() / 86_400
    at = f"{end.day} {end:%b %Y}" + (f" {end:%H:%M}" if (end.hour, end.minute) != (0, 0) else "")
    avg = hours / clock.hours_per_day if clock.hours_per_day > 0 else None
    words = (f"{_amount(hours, 'hours')} ≈ {_fmt(days)} days{timeline_words(clock)}, from {a.day} {a:%b %Y} to {at}"
             + (f" (its yearly average, {_fmt(clock.hours_per_day)} h a day, would give {_fmt(avg)} days)"
                if avg is not None and abs(avg - days) > 0.05 * max(days, 1e-9) else ""))
    return days, words


def position_clock(ctx, position_id, unit) -> dict:
    """The app's strategy routes and their MCP twins share this. Run from a position (the Explorer's Strategy pane, or MCP analyse with position_id) with a
    model in running hours or in use (km, cycles): the position's clock, ``{"clock"}``, and
    ``"hours_per_day"`` (the model's units a day there: its duty's hours, else 24; its km a day)
    when the duty gives a rate in that unit (running_clock). Without one, the clock alone: the
    calculators then say plainly why the model can't meet the calendar. Empty otherwise (no
    position, a calendar or blank unit, or a position the reader can't read)."""
    from backend.maintenance.rbd_tree_plan import maintenance_for

    if not position_id or not (is_running_hours(unit) or is_use(unit)):
        return {}
    m = maintenance_for(ctx)
    if m is None:
        return {}
    try:
        m._any(str(position_id))
    except Exception:  # noqa: BLE001 - not a position the reader has: stand-alone
        noted("services.running_clock.position_clock")
        return {}
    clock = for_position(m, str(position_id))
    rate = clock.per_day(unit)
    return {"clock": clock.to_dict(), **({"hours_per_day": rate[0]} if rate else {})}

