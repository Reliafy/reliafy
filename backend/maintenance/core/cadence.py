"""Dates by running hours: what a meter gives, and a package's visits by operating hours."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from backend.maintenance.core.limits import LATEST_DAY
from backend.maintenance.core.measurements import _rate, _reading_at, _readings
from backend.maintenance.restart_visits import step_shift


#: What a date by running hours rests on where the position has no duty: the order everywhere is
#: the duty, then the rate its running-hours readings give, then running all the time (Derryn, 21
#: and 23 Nov 2026). The forecast (position_forecast._hours_map) uses the same maps and words.
CONTINUOUS_TEXT = "No duty or readings: assuming it runs all the time (24 h a day)"


def meter_words(counter: dict, on: dict | None) -> str:
    """Which meter a number was counted on, when it's on a position above: "counted on BP-2
    hours (on Booster pump BP-2)"."""
    name = counter.get("name") or "its hours counter"
    return f"counted on {name} (on {on.get('name') or 'the position above'})" if on else f"counted on {name}"


def rate_text(per_day: float) -> str:
    return f"From its running-hours readings, about {per_day:,.3g} h a day (no duty set)"


def reading_moment(r: dict) -> datetime:
    """When a reading was taken (its time where it has one, else the start of its day), naive."""
    return datetime.fromisoformat(r["at"][:16]) if r.get("at") else datetime.fromisoformat(r["on"][:10])


def meter_usage(start, end, last: dict | None, per_day: float | None = None):
    """RePyability's map between dates and an hours counter with no duty: at ``per_day`` hours a day
    (the readings' rate), else all the time (``DutyPlan(Continuous())``), anchored on ``last`` (the
    latest reading; None: 0 h at ``start``)."""
    from backend.maintenance import schedule

    plan = schedule.DutyPlan(schedule.Continuous() if per_day is None else schedule.Rate(per_day, per="day"))
    value = float(last["value"]) if last else 0.0
    read_at = reading_moment(last) if last else start
    return plan.forecast(start, end, readings={"hours": value}, read_at=read_at)


def _meter_map(last: dict, target: float, rate: float | None) -> dict | None:
    """An hours counter with no operating plan, from its latest reading: at the readings' rate
    (capped at 24 h a day) where they give one, else all the time: the ``mapped`` shape
    ``_due_from`` reads. None when it's too far ahead to map (over 10 years)."""
    per_day = min(float(rate), 24.0) if rate and rate > 0 else None
    read_at = reading_moment(last)
    days = max(0.0, (float(target) - float(last["value"])) / (per_day or 24.0))
    if days > 3653:
        return None
    try:
        usage = meter_usage(read_at, read_at + timedelta(days=days + 2), last, per_day)
    except (ValueError, TypeError, OverflowError):
        return None
    kind, text = ("rate", rate_text(per_day)) if per_day else ("continuous", CONTINUOUS_TEXT)
    return {"usage": usage, "meter": "hours",
            "basis": {"kind": kind, "text": text, "ended": None, "exact": False, "rate_per_day": per_day,
                      "reading": {"value": last["value"], "on": last["on"][:10]}}}


class HourCadence:
    """A work package's visits by operating hours (Nov 2026): every ``every`` hours on its
    position's hours counter, counted from ``anchor_reading``. Visit 1 is the anchor itself, so
    with every_nth 2 a task on a 50 h package comes at the anchor plus 100 h, 200 h, ... Each
    mark is put on a date as a task by use is (``Maintenance._due_from``): the reading that
    reached it, else through the position's operating plan (anchored on the latest reading),
    else the counter's recent rate; ``basis`` says which. It answers the same reads as
    ``schedule.Cadence`` (on_or_after, after, includes, dates, number), so the package code runs
    on it unchanged, plus ``hours_on`` (a visit's hours). Marks that fall on one day are one
    visit, numbered by the last of them."""

    MAX_MARKS = 2000

    def __init__(self, m, pkg: dict, made_on: dict | None = None):
        info = pkg.get("hours") or {}
        self.every = float(pkg["every"])
        self.anchor = date.fromisoformat(pkg["anchor"][:10])
        self.anchor_reading = float(info.get("anchor_reading") or 0.0)
        self.first = int(info.get("first_mark", 1))
        self.shift = step_shift(pkg)  # restarted at a later step: its visits are numbered from there
        self.counter = m.s.node(m.org, info["counter_id"]) if info.get("counter_id") else None
        self.readings = _readings(m.s, m.org, self.counter, m.tz) if self.counter else []
        # The hours counter's own position (where the package was made): its usage map.
        subject = made_on or m._package_made_on(pkg)  # made_on: a package not made yet
        self.mapped = (m._usage_map(subject["id"], self.counter, self.readings)
                       if subject is not None and self.counter and self.readings else None)
        self._due_from = m._due_from
        self.basis = None
        self.note = None if self.readings else (
            "needs an hours counter with readings on its position" if self.counter is None else "needs counter readings")
        self._marks: list[tuple[int, float, date | None]] = []

    def date_of(self, hours: float) -> date | None:
        """The day the counter reaches ``hours`` (reached, or projected), or None."""
        if not self.readings:
            return None
        counter = {"id": self.counter["id"], "name": self.counter.get("name", ""), "unit": self.counter.get("unit")}
        out = self._due_from({"last_done_reading": hours}, 0.0, self.readings, self.anchor.isoformat(), counter,
                             mapped=self.mapped)
        if out.get("basis") and (self.basis is None or out["basis"].get("kind") != "readings"):
            self.basis = out["basis"]
        if out.get("note"):
            self.note = out["note"]
        day = out.get("next_due")
        return date.fromisoformat(day[:10]) if day and day <= LATEST_DAY else None

    def _mark(self, i: int):
        """The i-th mark from the first (k, hours, day), or None past the last one dated."""
        while len(self._marks) <= i:
            if len(self._marks) >= self.MAX_MARKS or (self._marks and self._marks[-1][2] is None):
                return None
            k = self.first + len(self._marks)
            hours = self.anchor_reading + k * self.every
            self._marks.append((k, hours, self.date_of(hours)))
        found = self._marks[i]
        return found if found[2] is not None else None

    def _iter(self):
        i = 0
        while True:
            found = self._mark(i)
            if found is None:
                return
            yield found
            i += 1

    @staticmethod
    def _as_date(day) -> date:
        return day if isinstance(day, date) else date.fromisoformat(str(day)[:10])

    def on_or_after(self, day) -> date | None:
        day = max(self._as_date(day), self.anchor)
        return next((d for _, _, d in self._iter() if d >= day), None)

    def after(self, day) -> date | None:
        return self.on_or_after(self._as_date(day) + timedelta(days=1))

    def includes(self, day) -> bool:
        day = self._as_date(day)
        return self.on_or_after(day) == day

    def dates(self, start, end, limit: int = 2000) -> tuple:
        start, end = max(self._as_date(start), self.anchor), self._as_date(end)
        out = []
        for _, _, d in self._iter():
            if d > end or len(out) >= limit:
                break
            if d >= start and (not out or out[-1] != d):
                out.append(d)
        return tuple(out)

    def _last_on(self, day):
        day = self._as_date(day)
        last = None
        for mark in self._iter():
            if mark[2] > day:
                break
            last = mark
        return last

    def number(self, day) -> int:
        """A visit's number: the anchor is visit 1, each mark after it one more."""
        last = self._last_on(day)
        if last is None:
            return (1 if self.first >= 1 else 0) + self.shift
        return last[0] + 1 + self.shift

    def hours_on(self, day) -> float | None:
        """The hours of the visit on ``day`` (its last mark that day), or None."""
        last = self._last_on(day)
        return None if last is None or last[2] != self._as_date(day) else last[1]

    def marks(self):
        """Each dated visit from the first, as (k, hours, day)."""
        return self._iter()

    def marks_on(self, day) -> list[tuple[int, float]]:
        """The visits that fall on ``day``, as (number, hours): several when one reading passed them all."""
        day = self._as_date(day)
        out = []
        for k, hours, on in self._iter():
            if on > day:
                break
            if on == day:
                out.append((k + 1 + self.shift, hours))
        return out

    def coming_marks(self, count: int) -> list[tuple[int, float]]:
        """The next ``count`` marks past the latest reading (k, hours), dated or not: what an
        hours package is due at when nothing puts its hours on dates (no duty, no rate)."""
        now = float(self.readings[-1]["value"]) if self.readings else self.anchor_reading
        k = max(self.first, int((now - self.anchor_reading) // self.every) + 1)
        return [(k + i, self.anchor_reading + (k + i) * self.every) for i in range(count)]

    def reading_on(self, day) -> float | None:
        """The counter on ``day``: from its readings, else the anchor reading."""
        found = _reading_at(self.readings, self._as_date(day).isoformat()) if self.readings else None
        return self.anchor_reading if found is None else float(found)

    def reading_at(self, day) -> float | None:
        """The counter at the start of ``day``: as ``reading_on``, and past its last reading carried on the way
        its visits are put on dates (the operating plan, else the readings' rate, else all the time)."""
        day = self._as_date(day)
        if not self.readings or day.isoformat() <= self.readings[-1]["on"][:10]:
            return self.reading_on(day)
        last, rate = self.readings[-1], _rate(self.readings)
        ahead = (day - date.fromisoformat(last["on"][:10])).days + 1
        mapped = self.mapped or _meter_map(last, float(last["value"]) + ahead * (min(rate, 24.0) if rate and rate > 0
                                                                                else 24.0), rate)
        if mapped is None:
            return self.reading_on(day)
        try:
            found = mapped["usage"].at(datetime.combine(day, datetime.min.time()))[mapped["meter"]]
        except (ValueError, KeyError, TypeError):  # past the end of its map
            return self.reading_on(day)
        return max(float(found), float(last["value"]))
