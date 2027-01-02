"""Maintenance: measurement points and their readings."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from backend.maintenance.rcm_decisions import norm_unit as _norm_unit
from backend.maintenance.store import new_id
from backend.services import time_zones
from backend.maintenance.core.errors import Invalid, RateLimited, work_management_on
from backend.maintenance.core.helpers import _day, _list, _number, _server_today, _text, _with_first, derived_title
from backend.maintenance.core.limits import MAX_AMOUNT, SHORT_TEXT
from backend.maintenance.core.measurements import (
    POINT_KINDS, POINT_SOURCES, USAGE_UNITS, _elapsed_days, _future_reading, _is_calendar, _manual_readings,
    _rate, _reading_at, _reading_time, _readings, _rkey, _subject, _task_point, _use_unit, _when,
)
from backend.maintenance.core.terms import OPEN_STATUSES
from backend.maintenance.core import limits as _limits, meter_life as _meter_life


#: A condition point's alarm date comes from its straight-line trend over its last 6 readings, and only
#: from 6 (as Time to the limit, progression.MIN_READINGS), with a 10-90% range.
PROJECTION_READINGS = 6
PROJECTION_RANGE = 0.8


def _projected_crossing(xs, ys, slope, mx, sxx, target, last) -> tuple[str | None, dict | None]:
    """(the date the trend reaches ``target`` from the last reading, its range): the straight line
    through the readings, its slope known only to within its standard error, so the date is given
    with the dates at the slope's 10% and 90% (Student's t, n − 2). A slope that could be flat or
    heading away leaves the late end open (None)."""
    from scipy.stats import t as student_t

    n = len(xs)
    my = sum(ys) / n
    resid = sum((y - (my + slope * (x - mx))) ** 2 for x, y in zip(xs, ys))
    se = (resid / (n - 2)) ** 0.5 / sxx ** 0.5
    q = float(student_t.ppf(0.5 + PROJECTION_RANGE / 2, n - 2))
    gap = target - last["value"]

    def on(days):
        if days is None or not 0 < days < 3650:
            return None
        try:
            return (date.fromisoformat(last["on"]) + timedelta(days=round(days))).isoformat()
        except (OverflowError, ValueError):
            return None

    def days_at(b):
        return gap / b if b and gap / b > 0 else None

    sign = 1.0 if slope > 0 else -1.0
    median = on(days_at(slope))
    if median is None:
        return None, None
    early = on(days_at(slope + sign * q * se))
    late = on(days_at(slope - sign * q * se))
    return median, {"early": early or median, "late": late, "level": PROJECTION_RANGE, "readings": n,
                    "basis": "straight-line trend"}


class MeasurementOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: measurement points and their readings."""

    # ---- measurement points ---------------------------------------------------------

    def add_point(self, position_id: str | None, name, kind="condition", unit="", source="manual", tag="",
                  alarm_above=None, alarm_below=None, item_id=None, range_min=None, range_max=None,
                  location_id=None) -> dict:
        """Something measured on a position, or on an item (item_id: it travels with the
        item, like a portable generator's own hour meter; an item's counter is what its
        tasks by use go by, ahead of the counters where it's fitted). kind 'counter'
        counts use (run hours, cycles, km: tasks by use go by it); 'condition' shows
        condition (vibration, temperature, wear: alarm limits raise inspections); 'setting'
        is a value someone sets (output %, hours a day, a setpoint): it holds until the
        next change, with an optional allowed range (range_min, range_max) checked when
        it's entered. source 'manual' (someone reads it) or 'automated' (a feed sends it,
        matched by tag). On a location (location_id), a counter only: an asset's run hours or
        landings, counting every position there that has no nearer counter in its unit."""
        _, on = self._subject_ref("measurement point", position_id, item_id, location_id, live_position=False)
        if kind not in POINT_KINDS or source not in POINT_SOURCES:
            raise Invalid("kind is counter, condition or setting; source is manual or automated.")
        if location_id not in (None, "") and kind != "counter":
            raise Invalid("A location takes a counter only (run hours, landings): measure condition on a position.")
        tag = _text(tag, "tag")[:200]
        if source == "automated" and not tag:
            raise Invalid("An automated point needs the tag its feed sends readings under.")
        if tag and any(mp.get("tag") == tag and not mp.get("retired") for mp in self.s.nodes(self.org, "MeasurementPoint")):
            raise Invalid(f"Tag {tag} is already used by another point.")
        unit = _text(unit, "unit")[:20]
        if kind == "counter":
            unit = _norm_unit(unit)
            if not unit or _is_calendar(unit):
                raise Invalid(f"A counter counts use, e.g. {', '.join(USAGE_UNITS[:4])}.")
        above, below = self._amount_or_none(alarm_above), self._amount_or_none(alarm_below)
        if above is not None and below is not None and below >= above:
            raise Invalid("The low alarm must be below the high alarm.")
        lo, hi = self._range_or_none(range_min), self._range_or_none(range_max)
        if (lo is not None or hi is not None) and kind == "counter":
            raise Invalid("A counter only goes up: it takes no allowed range.")
        if lo is not None and hi is not None and lo > hi:
            raise Invalid("The range's lowest value must not be above its highest.")
        pid = new_id()
        self._emit("point.added", {
            "id": pid, **on, "kind": kind, "source": source, "tag": tag, "unit": unit,
            "name": _text(name, "point's name")
            or {"counter": f"{unit.capitalize()} counter", "setting": "Setting"}.get(kind, "Condition"),
            "alarm_above": above, "alarm_below": below, "on": self.today(),
            **({"range_min": lo} if lo is not None else {}), **({"range_max": hi} if hi is not None else {})})
        return self.point(pid)

    @staticmethod
    def _range_or_none(value):
        if value in (None, ""):
            return None
        return _number(value, "range limit", -MAX_AMOUNT, MAX_AMOUNT)

    def _live_point(self, point_id) -> dict:
        point = self._get(str(point_id or ""), "MeasurementPoint")
        if point.get("retired"):
            raise Invalid(f"{point['name']} has been retired: restore it first (maintenance measurements.restore_point "
                          ").")
        return point

    def update_point(self, point_id: str, name=None, alarm_above=..., alarm_below=..., tag=None, kind=None,
                     range_min=..., range_max=...) -> dict:
        """Rename a point, change its alarm limits, tag, allowed range, or its kind:
        a condition point or a counter no task goes by can become a setting (the
        pool's chlorinator output, kept as readings until now), and a setting a
        condition point. Nothing becomes a counter: add one."""
        point = self._live_point(point_id)
        changes = {}
        if kind not in (None, "") and kind != point.get("kind", "counter"):
            changes["kind"] = self._kind_change(point, kind)
        new_kind = changes.get("kind", point.get("kind", "counter"))
        if range_min is not ...:
            changes["range_min"] = self._range_or_none(range_min)
        if range_max is not ...:
            changes["range_max"] = self._range_or_none(range_max)
        lo = changes.get("range_min", point.get("range_min"))
        hi = changes.get("range_max", point.get("range_max"))
        if new_kind == "counter" and (lo is not None or hi is not None) and \
                ("range_min" in changes or "range_max" in changes):
            raise Invalid("A counter only goes up: it takes no allowed range.")
        if lo is not None and hi is not None and lo > hi:
            raise Invalid("The range's lowest value must not be above its highest.")
        if name is not None:
            changes["name"] = _text(name, "point's name", required=True)
        if alarm_above is not ...:
            changes["alarm_above"] = self._amount_or_none(alarm_above)
        if alarm_below is not ...:
            changes["alarm_below"] = self._amount_or_none(alarm_below)
        if tag is not None:
            tag = _text(tag, "tag")[:200]
            if point.get("source") == "automated" and not tag:
                raise Invalid("An automated point needs a tag.")
            if tag and any(mp.get("tag") == tag and mp["id"] != point_id and not mp.get("retired")
                           for mp in self.s.nodes(self.org, "MeasurementPoint")):
                raise Invalid(f"Tag {tag} is already used by another point.")
            changes["tag"] = tag
        above = changes.get("alarm_above", point.get("alarm_above"))
        below = changes.get("alarm_below", point.get("alarm_below"))
        if above is not None and below is not None and below >= above:
            raise Invalid("The low alarm must be below the high alarm.")
        changes = {k: v for k, v in changes.items() if k not in ("range_min", "range_max") or v != point.get(k)}
        if changes:
            self._emit("point.updated", {"id": point_id, "changes": changes})
        return self.point(point_id)

    def _kind_change(self, point: dict, kind: str) -> str:
        """A point's new kind, checked: counter → condition or setting when no task
        goes by it; condition ↔ setting, except a condition point a task's trigger
        watches (a trigger watches a condition)."""
        if kind not in POINT_KINDS:
            raise Invalid("kind is counter, condition or setting.")
        if point.get("derived"):
            raise Invalid(f"{point['name']} is worked out from a signal channel's snapshots: it stays a condition "
                          "point.")
        if kind == "counter":
            raise Invalid("A point becomes a counter only when it's added as one (a counter only goes up, and "
                          "tasks by use count it): add a new counter.")
        tasks = [t for t in self.s.nodes(self.org, "Task") if not t.get("retired")]
        if point.get("kind", "counter") == "counter":
            by_it = [t for t in tasks if (_task_point(self.s, self.org, t) or {}).get("id") == point["id"]]
            if by_it:
                raise Invalid(f"{by_it[0]['name']} goes by {point['name']} (a task by use): pick another counter "
                              "for the task first.")
        if kind == "setting":
            watching = [t for t in self.s.inn(self.org, point["id"], "WATCHES")
                        if t["label"] == "Task" and not t.get("retired")]
            if watching:
                raise Invalid(f"{watching[0]['name']}'s trigger watches {point['name']}: a trigger watches a "
                              "condition point. Change or clear the trigger first.")
        return kind

    def move_point(self, point_id: str, position_id) -> dict:
        """Move a position's measurement point to another position (it was put on the
        wrong one, or the meter was moved): its readings go with it, and so does an
        open alarm work order it raised. A task by use that counted it without
        naming it (its position's counter) is pinned to it, so it counts the same
        readings; one that now counts a point away from its own branch is named in
        the note (it keeps counting it until changed)."""
        point = self._live_point(point_id)
        if point.get("derived"):
            raise Invalid(f"{point['name']} is worked out from a signal channel's snapshots: it stays with its "
                          "channel.")
        source = _subject(self.s, self.org, point)
        if source is None or source["label"] != "Position":
            raise Invalid("Only a position's measurement point moves to another position. An item's point travels "
                          "with the item.")
        target = self._move_target(position_id, source["id"])
        pins: dict[str, dict] = {}
        if point.get("kind") == "counter":
            for t in self.s.inn(self.org, source["id"], "ON"):
                if t["label"] != "Task" or t.get("retired") or t.get("point_id") or t.get("meter_id"):
                    continue
                if (_task_point(self.s, self.org, t) or {}).get("id") == point["id"]:
                    pins[t["id"]] = {"point_id": point["id"]}
        counting = [t for t in self.s.nodes(self.org, "Task") if not t.get("retired")
                    and (t["id"] in pins or (t.get("point_id") or t.get("meter_id")) == point["id"])]
        away = []
        for t in counting:
            on = _subject(self.s, self.org, t)
            if on is not None and on["label"] == "Position" and target["id"] not in self._measurement_zone(on["id"]):
                away.append(t["name"])
        moved = []
        for wo in self.s.inn(self.org, point["id"], "ALARM_FOR"):
            if wo["label"] == "WorkOrder" and wo.get("status") in OPEN_STATUSES and \
                    (_subject(self.s, self.org, wo) or {}).get("id") == source["id"]:
                self._emit("work_order.moved", {"id": wo["id"], "position_id": target["id"],
                                                "from_position_id": source["id"], "point_id": point["id"],
                                                "on": self.today()})
                moved.append({"id": wo["id"], "number": wo.get("number"), "title": wo.get("title", "")})
        self._emit("point.moved", {"id": point["id"], "position_id": target["id"], "from_position_id": source["id"],
                                   "on": self.today()} | ({"task_changes": pins} if pins else {}))
        notes = []
        if away:
            names = ", ".join(sorted(away)[:3]) + (" …" if len(away) > 3 else "")
            notes.append(f"{names} {'count' if len(away) != 1 else 'counts'} it from a position that isn't above "
                         f"or below {target['name']}: {'they keep' if len(away) != 1 else 'it keeps'} counting it "
                         "until you pick another measurement.")
        if moved:
            notes.append(f"Its open alarm work order{'s' if len(moved) != 1 else ''} "
                         f"{', '.join('#' + str(w['number']) for w in moved)} moved with it.")
        # Where it came from, so a batch can undo the move.
        return {**self.point(point["id"]), "from_position_id": source["id"], "tasks_pinned": sorted(pins),
                **({"work_orders_moved": moved} if moved else {}), **({"note": " ".join(notes)} if notes else {})}

    def retire_point(self, point_id: str, reason="") -> dict:
        """Stop measuring at a point (its readings stay in the history, its tag is
        freed). No live task may go by it, and no alarm work order may be open on it."""
        point = self._live_point(point_id)
        by_it = [t for t in self.s.nodes(self.org, "Task")
                 if not t.get("retired") and (t.get("point_id") or t.get("meter_id")) == point_id]
        if by_it:
            raise Invalid(f"{by_it[0]['name']} goes by {point['name']}: pick another counter for the task "
                          "(maintenance tasks.update point_id, or '' to clear it) first.")
        if any(w["label"] == "WorkOrder" and w["status"] in OPEN_STATUSES
               for w in self.s.inn(self.org, point_id, "ALARM_FOR")):
            raise Invalid("It has an open alarm work order. Close or cancel it first.")
        self._emit("point.retired", {"id": point_id, "on": self.today(), "reason": _text(reason, "reason")})
        return {"retired": point_id}

    def restore_point(self, point_id: str) -> dict:
        """Bring a retired measurement point back. What it's on must be in use, and its
        tag (if any) must be free."""
        point = self._get(point_id, "MeasurementPoint")
        self._not_retired(point)
        on = self.s.out(self.org, point_id, "ON")
        if on and on[0].get("retired"):
            raise Invalid(f"{on[0]['name']} (what it measures) is retired: restore that first.")
        tag = point.get("tag")
        if tag and any(mp.get("tag") == tag and mp["id"] != point_id and not mp.get("retired")
                       for mp in self.s.nodes(self.org, "MeasurementPoint")):
            raise Invalid(f"Tag {tag} is used by another point now: change that point's tag first.")
        self._emit("point.restored", {"id": point_id, "on": self.today()})
        return self.point(point_id)

    @staticmethod
    def _amount_or_none(value):
        if value in (None, ""):
            return None
        return _number(value, "alarm limit", -MAX_AMOUNT, MAX_AMOUNT)

    def record_reading(self, point_id: str, value, on=None, note="", at=None, precision=None,
                       work_order_id=None, task_id=None) -> dict:
        """A manual reading, or a setting's new value. A counter's only go up. A
        condition reading past an alarm limit opens an inspection (one at a time per
        point); a setting never does. ``at`` gives its time of day (or a coarser time),
        ``precision`` how well it's known (#264). ``work_order_id`` (and ``task_id``,
        one of the tasks it's for) say which work order it was taken or set at: the
        history then names it."""
        point, value, day, timed, links = self._reading_plan(point_id, value, on, at, precision, work_order_id,
                                                             task_id)
        self._emit("reading.added", {"id": new_id(), "point_id": point["id"], "on": day, "value": value,
                                     "note": _text(note, "note"), **timed, **links})
        if point.get("kind") == "condition":
            self._check_alarm(point["id"], value, day)
        return self.point(point["id"])

    def _reading_plan(self, point_id, value, on, at, precision, work_order_id=None, task_id=None):
        """A manual reading checked before anything is written: (point, value, day,
        timed, links), links being the work order and task it was taken at."""
        point = self._live_point(point_id)
        if point.get("derived"):
            raise Invalid(f"{point['name']} is worked out from a signal channel's snapshots; its readings come "
                          "from them.")
        if point.get("source") == "automated":
            raise Invalid(f"{point['name']} is fed automatically (tag {point.get('tag')}); its readings come in "
                          "through the feed.")
        links = self._reading_links(work_order_id, task_id)
        value, day, timed = self._checked_reading(point, value, on, at=at, precision=precision)
        # The same value at the same time again (a double save): refused, so a trend isn't skewed by a
        # reading counted twice. A correction goes through correct_reading, not here.
        when = (timed.get("at") or "")[:16]
        if any(r["on"] == day and (r.get("at") or "")[:16] == when and float(_meter_life.face(r)) == value
               for r in _manual_readings(self.s, self.org, point["id"])):
            u = f" {point['unit']}" if point.get("unit") else ""
            at_text = when.replace("T", " ") if when else day
            raise Invalid(f"{point['name']} already has a reading of {value:g}{u} at {at_text}: it's recorded once. "
                          "To change it, correct it from its ⋯ in the Readings list.")
        return point, value, day, timed, links

    def _reading_links(self, work_order_id, task_id) -> dict:
        """reading.added's work_order_id and task_id, checked: a work order not
        cancelled, and one of the tasks it's for (its only task when none is named)."""
        if work_order_id in (None, ""):
            if task_id not in (None, ""):
                raise Invalid("task_id goes with work_order_id: the work order the reading was taken at.")
            return {}
        self._need_work_management()
        wo = self._get(str(work_order_id), "WorkOrder")
        if wo["status"] == "cancelled":
            raise Invalid(f"Work order #{wo['number']} was cancelled: record the reading on its own, or on the work "
                          "order that did the work.")
        tasks = {t["id"]: t for t in self.s.out(self.org, wo["id"], "FOR")}
        out = {"work_order_id": wo["id"]}
        if task_id not in (None, ""):
            if str(task_id) not in tasks:
                raise Invalid(f"That task isn't one work order #{wo['number']} is for.")
            out["task_id"] = str(task_id)
        elif len(tasks) == 1:
            out["task_id"] = next(iter(tasks))
        return out

    def _checked_reading(self, point: dict, value, on, instead_of: str | None = None, at=None,
                         precision=None) -> tuple[float, str, dict]:
        """A manual reading's value, day and time (``{at, precision}`` when given),
        checked: not in the future, and a counter's in order with its other readings
        (leaving out ``instead_of``, the reading it would replace)."""
        value = _number(value, "reading", -MAX_AMOUNT, MAX_AMOUNT)
        timed: dict = {}
        if at not in (None, ""):
            day, stamp, prec = _reading_time(at, precision, self.tz, time_zones.now())
            if on not in (None, "") and _day(on, today=self.today()) != day:
                raise Invalid(f"on ({on}) and at ({at}) disagree: give the time in at alone.")
            timed = {"precision": prec} | ({"at": stamp} if stamp else {})
        else:
            if precision not in (None, "", "day"):
                raise Invalid("Give the time in at (e.g. 2026-10-19T10:14) to say how precisely it's known.")
            day = _day(on, today=self.today())
        if day > self.latest_day():
            raise _future_reading(time_zones.now(), self.tz)
        lo, hi = point.get("range_min"), point.get("range_max")
        if (lo is not None and value < lo) or (hi is not None and value > hi):
            u = f" {point['unit']}" if point.get("unit") else ""
            span = f"{lo:g} to {hi:g}{u}" if lo is not None and hi is not None else \
                f"at least {lo:g}{u}" if lo is not None else f"at most {hi:g}{u}"
            raise Invalid(f"{value:g}{u} is outside {point['name']}'s allowed range ({span}). Check the value; if "
                          "it's right, widen the point's range first.")
        if point.get("kind") == "counter":
            if value < 0:
                raise Invalid("A counter can't be negative.")
            old = self.s.node(self.org, instead_of) if instead_of else None
            meter = (old.get("meter") or 0) if old and old["on"] == day else _meter_life.meter_on(point, day)
            readings = [r for r in _manual_readings(self.s, self.org, point["id"])  # as that meter showed them
                        if r["id"] != instead_of and (r.get("meter") or 0) == meter]
            key = (day, timed.get("at") or "")
            before = [r for r in readings if (r["on"], _meter_life.time_of_day(r)) <= key]
            after = [r for r in readings if (r["on"], _meter_life.time_of_day(r)) > key]
            if before and value < _meter_life.face(before[-1]):
                raise Invalid(f"It's lower than the reading of {_meter_life.face(before[-1]):g} on {before[-1]['on']}. "
                              "If the meter was replaced, record that (Meter replaced): the use goes on from the old "
                              "one's.")
            if after and value > _meter_life.face(after[0]):
                raise Invalid(f"It's higher than the later reading of {_meter_life.face(after[0]):g} on "
                              f"{after[0]['on']}.")
        return value, day, timed

    def ingest(self, rows) -> dict:
        """Automated readings from a feed: rows of {tag, value, time?}. Each lands in the
        time-series store under its point; a condition point whose latest reading is past
        an alarm limit opens an inspection. Unknown tags are reported, not stored."""
        from backend.maintenance.series import MAX_BATCH, parse_time

        rows = _list(rows, "readings", MAX_BATCH)
        by_tag = {mp["tag"]: mp for mp in self.s.nodes(self.org, "MeasurementPoint")
                  if mp.get("source") == "automated" and mp.get("tag") and not mp.get("retired")}
        grouped: dict[str, list] = {}
        unknown: dict[str, int] = {}
        for i, r in enumerate(rows):
            if not isinstance(r, dict):
                raise Invalid(f"Reading {i + 1}: each reading is an object with a tag, a value and a time.")
            tag = str(r.get("tag") or "").strip()[:SHORT_TEXT]
            point = by_tag.get(tag)
            if point is None:
                if len(unknown) < 100 or tag in unknown:
                    unknown[tag] = unknown.get(tag, 0) + 1
                continue
            try:
                value = _number(r.get("value"), "value", -MAX_AMOUNT, MAX_AMOUNT)
                when = parse_time(r.get("time") or r.get("t") or r.get("timestamp"))
            except (TypeError, ValueError) as err:
                raise Invalid(f"Reading {i + 1} ({tag}): {err}") from None
            grouped.setdefault(point["id"], []).append((when, value))
        total = sum(len(pts) for pts in grouped.values())
        if total and self.limited:
            day = _server_today()  # the server's day: one counter for every workspace
            used = self.s.series_days.get((self.org, day), 0)
            if used + total > _limits.MAX_READINGS_PER_DAY:
                raise RateLimited(f"This workspace has stored {used:,} automated readings today; the limit is "
                                  f"{_limits.MAX_READINGS_PER_DAY:,} a day.")
            self.s.series_days = {k: v for k, v in self.s.series_days.items() if k[1] == day}
            self.s.series_days[(self.org, day)] = used + total
        stored, alarms = 0, []
        for pid, pts in grouped.items():
            stored += self.s.series.append(self.org, pid, sorted(pts))
            point = self.s.node(self.org, pid)
            if point.get("kind") == "condition":
                latest = self.s.series.latest(self.org, pid)
                day = time_zones.day_of(datetime.fromisoformat(latest["t"]), self.tz)
                wo = self._check_alarm(pid, latest["value"], day)
                if wo:
                    alarms.append(wo)
        return {"stored": stored, "points": len(grouped), "unknown_tags": unknown, "work_orders_raised": alarms}

    def _check_alarm(self, point_id: str, value: float, day: str) -> dict | None:
        """Past a limit with no alarm work order open: open one. Returns it, if opened.
        First, tasks whose trigger watches the point raise their work orders when the
        reading sets them off (_raise_by_reading)."""
        self._raise_by_reading(point_id, value, day)
        point = self._get(point_id, "MeasurementPoint")
        above, below = point.get("alarm_above"), point.get("alarm_below")
        status = "high" if above is not None and value >= above else "low" if below is not None and value <= below \
            else "ok"
        if status == "ok" or not work_management_on(self):
            # Work orders off: the reading is kept and the point shows its alarm; nothing is raised.
            return None
        if any(w["label"] == "WorkOrder" and w["status"] in OPEN_STATUSES
               for w in self.s.inn(self.org, point_id, "ALARM_FOR")):
            return None
        position = self.s.out(self.org, point_id, "ON")[0]  # or the item it's on
        limit = above if status == "high" else below
        wid = new_id()
        on = {"position_id": position["id"]} if position["label"] == "Position" else \
            {"subject": {"kind": position["label"].lower(), "id": position["id"]}}
        title, full = derived_title(f"{point['name']} {value:g}{(' ' + point['unit']) if point.get('unit') else ''}: "
                                    f"{'above' if status == 'high' else 'below'} the {limit:g} alarm limit")
        self._emit("work_order.opened", {
            "id": wid, "number": self._next_number(), "type": "inspection", **on, "title": title,
            "task_id": None, "due": day, "notes": _with_first(full, "Raised by a reading past an alarm limit."),
            "on": day, "alarm_point_id": point_id})
        return {"id": wid, "point": point["name"], "position": position["name"]}

    def void_reading(self, reading_id: str, reason) -> dict:
        """Strike out a manual reading entered by mistake, saying why. It stays in the
        point's readings, marked voided; rates, due dates and alarms leave it out."""
        old = self._get(reading_id, "Reading")
        if old.get("voided"):
            raise Invalid("That reading was already struck out.")
        self._not_a_swap(old)
        self._emit("reading.voided", {"id": reading_id, "on": self.today(),
                                      "reason": _text(reason, "reason", required=True)})
        return self.point(self.s.out(self.org, reading_id, "OF")[0]["id"])

    def correct_reading(self, reading_id: str, value=None, on=None, reason="", at=None, precision=None,
                        note=None) -> dict:
        """Correct a manual reading's value, or move it to the day or time it was
        really read (``at``, with its ``precision``), or fix its note: the original is
        struck out and the corrected one recorded in its place, each linked to the
        other, with the reason."""
        old = self._get(reading_id, "Reading")
        if old.get("voided"):
            raise Invalid("That reading was struck out; correct the one that replaced it.")
        self._not_a_swap(old)
        reason = _text(reason, "reason", required=True)
        point = self._get(self.s.out(self.org, reading_id, "OF")[0]["id"], "MeasurementPoint")
        if at in (None, "") and on in (None, "") and old.get("at"):
            at, precision = old["at"], precision or old.get("precision")
        new_value, day, timed = self._checked_reading(
            point, old["value"] if value in (None, "") else value, on or (None if at else old["on"]),
            instead_of=reading_id, at=at, precision=precision)
        new_note = None if note is None else _text(note, "note")
        unchanged = (new_value == old["value"] and day == old["on"] and timed.get("at") == old.get("at")
                     and (timed.get("precision") or "day") == (old.get("precision") or "day")
                     and (new_note is None or new_note == old.get("note", "")))
        if unchanged:
            raise Invalid("That's the reading as it is: give the right value, time, note, or all of them.")
        new = new_id()
        self._emit("reading.corrected", {"id": reading_id, "new_id": new, "on": day, "value": new_value,
                                         "reason": reason, "corrected_on": self.today(), **timed,
                                         **({"note": new_note} if new_note is not None else {})})
        if point.get("kind") == "condition":
            latest = _manual_readings(self.s, self.org, point["id"])[-1]
            if latest["id"] == new:
                self._check_alarm(point["id"], new_value, day)
        return self.point(point["id"])

    def _reading_trail(self, point_id: str, limit: int = 50) -> list[dict]:
        """A manual point's latest readings, newest first, struck-out ones included and
        marked: status 'ok', 'correction' (it replaces another: replaces, reason),
        'voided' (void_reason, voided_on) or 'replaced' (by a correction: replaced_by)."""
        rows = sorted((r for r in self.s.inn(self.org, point_id, "OF") if r["label"] == "Reading"),
                      key=_rkey)[-limit:]
        by_id = {r["id"]: r for r in rows}

        def brief(rid):
            r = by_id.get(rid) or self.s.node(self.org, rid) or {}
            return {"id": rid, "at": r.get("at") or r.get("on"), "when": r.get("on") and _when(r, self.tz),
                    "value": r.get("value")}

        out = []
        for r in reversed(rows):
            entry = {"id": r["id"], "at": r.get("at") or r["on"], "on": r["on"], "when": _when(r, self.tz),
                     "precision": r.get("precision") or "day", "value": r["value"], "note": r.get("note", ""),
                     **self._taken_at_view(r), **self._meter_marks(r)}
            if r.get("voided"):
                entry |= {"status": "replaced" if r.get("replaced_by") else "voided",
                          "voided_on": r.get("voided_on"), "void_reason": r.get("voided_reason", "")}
                if r.get("replaced_by"):
                    entry["replaced_by"] = brief(r["replaced_by"])
            elif r.get("replaces"):
                entry |= {"status": "correction", "replaces": brief(r["replaces"]), "reason": r.get("reason", ""),
                          "corrected_on": r.get("corrected_on")}
            else:
                entry["status"] = "ok"
            out.append(entry)
        return out

    def _taken_at_view(self, r: dict) -> dict:
        """The work order and task a reading was taken at, as reads give them: the ids
        (work_order_id, task_id) and work_order {id, number, title} / task {id, name}."""
        out: dict = {}
        if r.get("work_order_id"):
            wo = self.s.node(self.org, r["work_order_id"]) or {}
            out |= {"work_order_id": r["work_order_id"],
                    "work_order": {"id": r["work_order_id"], "number": wo.get("number"), "title": wo.get("title", "")}}
        if r.get("task_id"):
            task = self.s.node(self.org, r["task_id"]) or {}
            out |= {"task_id": r["task_id"], "task": {"id": r["task_id"], "name": task.get("name", "")}}
        return out

    def _setting_changes(self, readings: list[dict], limit: int = 50) -> list[dict]:
        """A setting's history as changes, newest first: each time its value changed
        (the first value it was given included), what it changed from, and the work
        order it was set at. A reading that repeats the value it held changes nothing."""
        out, before = [], None
        for r in readings:
            if before is None or r["value"] != before:
                entry = {"on": r["on"], "at": r.get("at") or r["on"],
                         "when": _when(r, self.tz) if r.get("id") else r["on"], "value": r["value"], "from": before}
                if r.get("id"):
                    entry["reading_id"] = r["id"]
                out.append(entry | self._taken_at_view(r))
            before = r["value"]
        return out[::-1][:limit]

    def _point_rounds(self) -> dict:
        """{point_id: {interval, unit, task {id, name}}}: each hand-read point's round, from the
        tasks (not retired, on the calendar) that read it: their LSA tool lines name it, the task
        names it as its point (``point_id``), or the task's reading trigger watches it on the task's
        own interval (``with_interval``: the round it's read on); the shortest wins."""
        memo = self._memo.get("point_rounds")
        if memo is not None:
            return memo
        out: dict = {}
        per = {"days": 1, "weeks": 7, "months": 30.4375, "years": 365.25}
        for task in self.s.nodes(self.org, "Task"):
            if task.get("retired") or task.get("unit") not in per or not task.get("interval"):
                continue
            trigger = task.get("trigger") or {}
            reads = [line.get("point_id") for line in (task.get("resources") or {}).get("tools") or []]
            reads.append(task.get("point_id"))
            if trigger.get("kind") == "reading" and trigger.get("with_interval"):
                reads.append(trigger.get("point_id"))
            for pid in dict.fromkeys(reads):
                if not pid:
                    continue
                days = float(task["interval"]) * per[task["unit"]]
                have = out.get(pid)
                if have is None or days < have["_days"]:
                    out[pid] = {"interval": task["interval"], "unit": task["unit"], "_days": days,
                                "task": {"id": task["id"], "name": task.get("name", "")}}
        for v in out.values():
            v.pop("_days")
        self._memo["point_rounds"] = out
        return out

    def point(self, point_id: str) -> dict:
        """A measurement point: its latest reading and when, the rate (a counter) or the
        trend and projected alarm date (condition), status against its limits, and its
        recent readings (a manual point's with the struck-out and corrected ones, marked)."""
        mp = self._get(point_id, "MeasurementPoint")
        readings = _readings(self.s, self.org, mp, self.tz)
        last = readings[-1] if readings else None
        if mp.get("source") == "automated":
            latest = self.s.series.latest(self.org, point_id)
            current = latest and self._fed_now(mp, latest)
            recent = [{"at": r["t"], "value": r["value"]} for r in self.s.series.recent(self.org, point_id, 50)]
        else:
            current = last and {"value": last["value"], "at": last.get("at") or last["on"],
                                "face": _meter_life.face(last),
                                "when": _when(last, self.tz), "precision": last.get("precision") or "day"}
            recent = self._reading_trail(point_id)
        above, below = mp.get("alarm_above"), mp.get("alarm_below")
        status = "ok"
        if current and above is not None and current["value"] >= above:
            status = "high"
        elif current and below is not None and current["value"] <= below:
            status = "low"
        out = {"id": point_id, "name": mp["name"], "kind": mp.get("kind", "counter"), "unit": mp.get("unit", ""),
               "source": mp.get("source", "manual"), "tag": mp.get("tag", ""), "alarm_above": above,
               "alarm_below": below, "reading": current and current["value"], "read_at": current and current["at"],
               "read_when": current and current.get("when"), "read_precision": current and current.get("precision"),
               "status": status, "readings": recent, "retired": bool(mp.get("retired")),
               "range_min": mp.get("range_min"), "range_max": mp.get("range_max"),
               **self._meter_view(mp, current)}  # its meter replaced: what it shows, and the life (meter_swap.py)
        if mp.get("derived"):
            out["derived"] = {"from": mp["derived"]["from"], "rule": mp["derived"]["rule"]}
        # How often it's read by hand: the task whose LSA reads it with a tool, on the calendar
        # (the shortest, with several). The next reading is the last plus that, never a guess.
        rounds = self._point_rounds().get(point_id)
        if rounds and out["source"] == "manual" and not mp.get("derived"):
            out["read_every"] = rounds
        on = self.s.out(self.org, point_id, "ON")
        # What it measures: a position (position), an item (item: it travels with it), or a
        # location (location: a counter for every position there).
        out["position"] = on and on[0]["label"] == "Position" and {"id": on[0]["id"], "name": on[0]["name"]} or None
        if on and on[0]["label"] in ("Item", "Location"):
            out[on[0]["label"].lower()] = {"id": on[0]["id"], "name": on[0]["name"]}
        if out["kind"] == "setting":
            # It holds until the next change: no trend, no alarm date, never due.
            out["changes"] = self._setting_changes(readings)
        elif out["kind"] == "counter":
            rate = _rate(readings)
            out["rate_per_day"] = rate and round(rate, 3)
            if rate and len(readings) >= 2 and _elapsed_days(readings[-2], readings[-1]) < 2:
                out["rate_per_hour"] = round(rate / 24, 4)  # readings hours apart: per hour reads better
        else:
            trend = projection = None
            projection_range = None
            recent_days = readings[-PROJECTION_READINGS:]
            if len(recent_days) >= 3:
                xs = [_elapsed_days(recent_days[0], r) for r in recent_days]
                ys = [r["value"] for r in recent_days]
                n = len(xs)
                mx, my = sum(xs) / n, sum(ys) / n
                sxx = sum((x - mx) ** 2 for x in xs)
                if sxx > 0:
                    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
                    trend = round(slope, 4)
                    if xs[-1] < 2:  # readings within a couple of days: give the hourly trend too
                        out["trend_per_hour"] = round(slope / 24, 4)
                    target = above if slope > 0 and above is not None else \
                        below if slope < 0 and below is not None else None
                    # A date only from as many readings as Time to the limit asks (6), with its
                    # 10-90% range: from 3 it read as a date with no range.
                    if status == "ok" and target is not None and n >= PROJECTION_READINGS:
                        projection, projection_range = _projected_crossing(
                            xs, ys, slope, mx, sxx, target, last)
            alarm_wo = next((w for w in self.s.inn(self.org, point_id, "ALARM_FOR")
                             if w["label"] == "WorkOrder" and w["status"] in OPEN_STATUSES), None) \
                if work_management_on(self) else None
            out |= {"trend_per_day": trend, "projected_alarm": projection, "projected_alarm_range": projection_range,
                    "alarm_work_order": alarm_wo and {"id": alarm_wo["id"], "number": alarm_wo["number"]}}
        return out

    def _renewal_readings(self, position_id: str, day: str) -> dict:
        """Each use-counted task on a position: its counter's reading on ``day``, to record
        with a renewal (a feed's reading can't be read when the event is replayed)."""
        out = {}
        for task in self._tasks_on(position_id):
            point = _task_point(self.s, self.org, task)
            if point and point.get("source") == "automated":
                value = _reading_at(_readings(self.s, self.org, point, self.tz), day)
                if value is not None:
                    out[task["id"]] = value
        return out

    def _task_reading(self, task: dict, day: str):
        """A task by use's counter on ``day``, to record as its last-done reading: its
        counter's reading then, or for an item's task with no counter of its own, the
        use the item had had by then (from the counters where it was fitted). None for a
        task on the calendar, or when there's no reading to give."""
        if not _use_unit(task):
            return None
        point = _task_point(self.s, self.org, task)
        if point:
            return _reading_at(_readings(self.s, self.org, point, self.tz), day)
        subject = _subject(self.s, self.org, task) or {}
        if subject.get("label") == "Item":
            used = self.item_usage(subject["id"], _use_unit(task))
            return used and _reading_at(used["rows"], day)
        return None

    LAST_DONE_DEFAULT = ("Without a last done, the plan counts from the day the task was added, or from "
                         "a new item fitted since (a renewal: last fitted), or from the first-due date set on it.")

    def set_last_done(self, task_id: str, on, reading=None) -> dict:
        """When a task was last done: a plan parameter the forecasts and simulations count
        from (its next date is one interval after it). It records no work done and
        marks nothing done. A task by use takes its counter's reading that day too (an
        item's: the use it had had by then), or ``reading`` when given. ``on`` "none"
        clears it, and the plan falls back to its default (LAST_DONE_DEFAULT)."""
        task = self._get(task_id, "Task")
        if isinstance(on, str) and on.strip().lower() == "none":
            changes = {"last_done": None}
            if _use_unit(task):
                changes |= {"last_done_reading": None, "last_done_reading_estimated": False}
            self._emit("task.updated", {"id": task_id, "changes": changes})
            return self._task_view(self._get(task_id, "Task"))
        day = _day(on, today=self.today())
        if day > self.today():
            raise Invalid("Last done can't be in the future.")
        changes = {"last_done": day}
        if _use_unit(task):
            if reading not in (None, ""):
                try:
                    changes["last_done_reading"] = float(reading)
                except (TypeError, ValueError):
                    raise Invalid("The reading at last done is a number, in the task's unit.") from None
            else:
                changes["last_done_reading"] = self._task_reading(task, day)
            if task.get("last_done_reading_estimated"):
                changes["last_done_reading_estimated"] = False
        elif reading not in (None, ""):
            raise Invalid("A reading at last done is for a task by use (hours, cycles, km); this one goes by "
                          "the calendar.")
        self._emit("task.updated", {"id": task_id, "changes": changes})
        self.plan_from_record(task_id)
        return self._task_view(self._get(task_id, "Task"))

    def due_tasks(self, horizon_days: int = 30) -> list[dict]:
        """Tasks falling due within the horizon (overdue ones too), soonest first, each
        with its subject; a position's also as position, and an item's with where the
        item is now (at: the position it's fitted to, and its location)."""
        return self.due_and_undated(horizon_days)[0]

    def due_and_undated(self, horizon_days: int = 30) -> tuple[list[dict], list[dict]]:
        """:meth:`due_tasks`, and the tasks no date can be put on for want of a record: ([...],
        [{id, name, subject {.., within}, location, why: "needs an hours counter on the position"}]),
        so a list of what's due can say what it leaves out."""
        undated = []
        until = (date.fromisoformat(self.today()) + timedelta(days=horizon_days)).isoformat()
        out = []
        for task in self.s.nodes(self.org, "Task"):
            if task.get("retired"):
                continue
            subject = _subject(self.s, self.org, task)
            if not subject or subject.get("retired"):
                continue
            view = self._task_view(task)
            needs = next((lim["note"] for lim in view["limits"] if str(lim.get("note") or "").startswith("needs ")), None)
            if not view["next_due"] and needs and not view["on_event"] and not view["open_work_order"]:
                within = {"within": self._within(subject["id"])} if subject["label"] == "Position" else {}
                undated.append({"id": view["id"], "name": view["name"], "subject": {**view["subject"], **within},
                                "location": self._wo_area(subject), "why": needs})
            if view["next_due"] and view["next_due"] <= until:
                if subject["label"] == "Position":
                    view["position"] = {"id": subject["id"], "name": subject["name"]}
                    view["subject"]["within"] = self._within(subject["id"])
                elif subject["label"] == "Item":
                    view["at"] = self._item_at(subject["id"])
                # Where the work is (the position's place, set or inherited; where the item is
                # now; or the place itself), so Due soon can be narrowed to one site.
                view["location"] = self._wo_area(subject)
                out.append(view)
        return sorted(out, key=lambda t: t["next_due"]), sorted(undated, key=lambda t: (t["name"].lower(), t["id"]))

    def _within(self, position_id: str, depth: int = 2) -> str:
        """What a position sits in, briefly: its nearest ``depth`` parents, top first
        ("Station 2 › Pump 3"), so six "Drive motor" rows can be told apart. "" at the top."""
        path = self._position_path(position_id)
        return " › ".join(a["name"] for a in path[-depth:])

    def _item_at(self, item_id: str) -> dict:
        """Where an item is now, briefly: the position it's fitted to (or None) and its
        location (where it's fitted or placed, else where it was last)."""
        fitment = self._current_fitment_of_item(item_id)
        position = fitment and self.s.out(self.org, fitment["id"], "AT")[0]
        where = self.whereabouts(item_id)
        loc = where["location"] or (where["last_at"] or {}).get("location")
        how = "fitted" if fitment else "placed" if where["location"] else "last_at" if where["last_at"] else None
        return {"position": position and {"id": position["id"], "name": position["name"]}, "how": how,
                "location": loc and {k: loc[k] for k in ("id", "name", "display")}}
