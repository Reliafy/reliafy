"""Maintenance: tasks raised by an event, and operating plans."""

from __future__ import annotations

import logging
from contextlib import contextmanager
from datetime import date, datetime, timedelta

from dateutil.relativedelta import relativedelta

from backend.maintenance import how_often
from backend.maintenance.store import new_id
from backend.services import time_zones
from backend.maintenance.core.dates_costs import _flag_value
from backend.maintenance.core.errors import Invalid, NotFound
from backend.maintenance.core.helpers import _day, _number, _text
from backend.maintenance.core.limits import LATEST_DAY, MAX_AMOUNT
from backend.maintenance.core.measurements import (
    _counter_on, _is_calendar, _on_event_only, _rate, _reading_at, _readings, _short_day, _subject,
    _use_counter_at,
)


class OperatingPlanOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: tasks raised by an event, and operating plans."""

    # ---- tasks raised by an event (Nov 2026) ----------------------------------------
    #
    # A task may be raised by an event as well as (or instead of) its interval: a
    # reading on a condition point past a limit (120 mm of rain in 24 h), or a
    # named event someone logs on a position (a lightning strike, an overflow).
    # Either opens the task's work order once; another while it's open doesn't.

    TRIGGER_KINDS = ("reading", "event")

    def _trigger_view(self, trigger: dict | None) -> dict | None:
        """A task's trigger as reads show it, with text: "120 mm on POOL-RAIN" or
        "Lightning strike" (the worksheet's interval column says "on event: …")."""
        if not trigger:
            return None
        out = dict(trigger)
        out["with_interval"] = bool(trigger.get("with_interval"))
        if trigger.get("kind") == "reading":
            point = self.s.node(self.org, trigger["point_id"]) or {}
            unit = f" {point['unit']}" if point.get("unit") else ""
            limit = trigger.get("above") if trigger.get("above") is not None else trigger.get("below")
            word = "" if trigger.get("above") is not None else "below "
            out["point"] = {"id": trigger["point_id"], "name": point.get("name", ""), "unit": point.get("unit", "")}
            out["text"] = f"{word}{limit:g}{unit} on {point.get('name') or 'its point'}"
        elif trigger.get("kind") in ("failure", "found"):
            fm = self.s.node(self.org, trigger.get("failure_mode_id") or "") or {}
            what = fm.get("text") or "its failure mode"
            out["text"] = f"if {what} fails" if trigger["kind"] == "failure" else f"when an inspection finds {what}"
            out["failure_mode"] = {"id": fm.get("id"), "text": fm.get("text") or ""}
        else:
            out["text"] = trigger.get("event_type", "")
        return out

    def _checked_trigger(self, trigger) -> dict | None:
        """A trigger from a request, checked; None (or {}) clears it."""
        if trigger in (None, "", {}):
            return None
        if not isinstance(trigger, dict):
            raise Invalid("trigger is {kind: 'reading', point_id, above or below} or {kind: 'event', event_type, "
                          "note?}, with with_interval true to keep the interval running too; or {kind: 'failure' | "
                          "'found', failure_mode_id} (a failure mode's response); null clears it.")
        kind = trigger.get("kind")
        if kind in ("failure", "found"):
            # A failure mode's corrective response (failure) or follow-on (found): responses.py.
            extra = sorted(set(trigger) - {"kind", "failure_mode_id"})
            if extra:
                raise Invalid(f"A {kind} trigger takes only failure_mode_id (not {', '.join(extra)}).")
            fm, _pos = self._live_mode(trigger.get("failure_mode_id"))
            return {"kind": kind, "failure_mode_id": fm["id"]}
        takes = {"reading": {"kind", "point_id", "above", "below", "with_interval"},
                 "event": {"kind", "event_type", "note", "with_interval"}}.get(kind)
        if takes is None:
            raise Invalid("A trigger's kind is reading (a reading on a condition point past a limit) or event (a "
                          "named event logged on the position, or one above it).")
        extra = sorted(set(trigger) - takes)
        if extra:
            raise Invalid(f"A {kind} trigger doesn't take {', '.join(extra)} (it takes {', '.join(sorted(takes))}).")
        if kind == "reading":
            point = self._live_point(trigger.get("point_id"))
            if point.get("kind") != "condition":
                raise Invalid(f"{point['name']} is a counter: a task by use goes by it with an interval in its unit. "
                              "A trigger watches a condition point (rainfall, level, temperature).")
            given = [(k, trigger[k]) for k in ("above", "below") if trigger.get(k) not in (None, "")]
            if len(given) != 1:
                raise Invalid("A reading trigger needs one limit: above (a reading at or over it) or below (at or "
                              "under it).")
            limit, value = given[0]
            out = {"kind": "reading", "point_id": point["id"], limit: _number(value, "trigger limit", -MAX_AMOUNT,
                                                                             MAX_AMOUNT)}
        else:
            out = {"kind": "event", "event_type": " ".join(_text(trigger.get("event_type"), "event_type",
                                                                required=True).split()),
                   "note": _text(trigger.get("note"), "note")}
        if _flag_value(trigger.get("with_interval"), "with_interval"):
            out["with_interval"] = True
        return out

    # ---- operating plans (Nov 2026) ---------------------------------------------------
    #
    # How a position runs (operating_plan.py), dated: a new plan from a date ends the one
    # before it there, and ending one keeps it in the history. A position with none of its
    # own runs to the nearest plan above it, looked for only inside the asset opened (root);
    # an item has none of its own and runs as the position it's fitted to.

    def _plans_on(self, position_id: str) -> list[dict]:
        """A position's own plans, oldest first (inside :meth:`plan_whatif`, the what-if's for its
        position: nothing stored)."""
        whatif = getattr(self, "_plan_whatif", None)
        if whatif and position_id in whatif:
            return whatif[position_id]
        return sorted((p for p in self.s.out(self.org, position_id, "RUNS_TO") if p["label"] == "OperatingPlan"),
                      key=lambda p: (p["from"], p.get("created") or "", p["id"]))

    @contextmanager
    def plan_whatif(self, position_id: str, plan, from_=None, time_zone=None, root=None):
        """Read the records as if ``position_id`` ran to ``plan`` from ``from_`` (default today), as
        :meth:`set_operating_plan` would save it (the plan in force there ends that day; a plan of its
        own that starts later is left out), without saving anything: an unsaved what-if. A position
        with no plan of its own runs to the one above it (inside ``root``) until that day, and to the
        what-if from it: the inherited plans are copied onto it up to that day, so the days before
        the what-if stay as they are. Yields {position {id, name}, from, plan (checked), text, ended
        [the plans it cuts short, own or inherited], inherited_from {id, name} or None}."""
        from backend.maintenance import operating_plan as op

        node = self._any(position_id)
        if node["label"] != "Position":
            raise Invalid("A what-if plan goes on a position: an item runs as the position it's fitted to.")
        try:
            checked = op.check_plan(plan)
        except op.PlanError as err:
            raise Invalid(f"The what-if plan: {err}") from None
        start = _day(from_, "what-if from date", self.today()) if from_ not in (None, "") else self.today()
        if start < self.today():
            raise Invalid("A what-if plan starts today or later: the past isn't rewritten.")
        zone = time_zones.zone_name(time_zone) if time_zone not in (None, "") else None
        if time_zone not in (None, "") and zone is None:
            raise Invalid(f"{str(time_zone)[:60]!r} isn't a time zone: give one like Australia/Brisbane.")
        own = self._plans_on(position_id)
        inherited = None
        if not any(not (p.get("until") and p["until"] <= p["from"]) for p in own):
            # No plan of its own: it runs as the position above it does until the what-if starts
            # (without this the what-if would sit unread behind the inherited plan in force today).
            for day in (self.today(), start):
                _holder, found, source = self._plan_source(position_id, root, day)
                if found is not None and source is not None:
                    inherited = source
                    break
            if inherited is not None:
                own = [{**p, "name": p.get("name") or inherited["name"]} for p in self._plans_on(inherited["id"])]
        kept, cut, dropped = [], [], []
        for p in own:
            if p["from"] > start and not (p.get("until") and p["until"] <= p["from"]):
                dropped.append(self._plan_brief(p, self.today()))
                continue
            if not p.get("until") or p["until"] > start:
                cut.append(self._plan_brief(p, self.today()))
                p = {**p, "until": max(start, p["from"])}
            kept.append(p)
        record = {"id": "whatif", "label": "OperatingPlan", "name": "What-if", "plan": checked,
                  "time_zone": zone or (own[-1].get("time_zone") if own else None) or self.time_zone,
                  "from": start, "until": None, "notes": "", "created": "~whatif"}
        before = getattr(self, "_plan_whatif", None)
        self._plan_whatif = {**(before or {}), position_id: kept + [record]}
        self._memo.clear()
        try:
            yield {"position": {"id": node["id"], "name": node.get("name", "")}, "from": start, "plan": checked,
                   "text": op.describe(checked), "ended": cut, "left_out": dropped, "inherited_from": inherited}
        finally:
            self._plan_whatif = before
            self._memo.clear()

    def _plan_on(self, position_id: str, day: str) -> dict | None:
        """The position's own plan that applies on ``day``."""
        found = None
        for p in self._plans_on(position_id):
            if p["from"] <= day and not (p.get("until") and p["until"] <= day):
                found = p
        return found

    def _plan_brief(self, plan: dict, today: str) -> dict:
        from backend.maintenance import operating_plan as op

        return {"id": plan["id"], "name": plan.get("name", ""), "plan": plan["plan"],
                "time_zone": plan.get("time_zone") or self.time_zone, "from": plan["from"],
                "until": plan.get("until"), "notes": plan.get("notes", ""), "text": op.describe(plan["plan"]),
                "hours_per_week": (lambda h: None if h is None else round(h, 1))(op.typical_week(plan["plan"])),
                "status": ("ended" if plan.get("until") and plan["until"] <= today
                           else "planned" if plan["from"] > today else "current")}

    def _any(self, node_id: str) -> dict:
        node = self.s.node(self.org, node_id)
        if node is None or node["label"] not in ("Position", "Item"):
            raise NotFound(f"Position {node_id}")
        return node

    def _plan_holder(self, node_id: str, root: str | None) -> str | None:
        """The position whose plans ``node_id`` runs to: itself; an item's, the position it's
        fitted to. None when it isn't on a position."""
        node = self._any(node_id)
        if node["label"] == "Position":
            return node_id
        if node["label"] == "Item":
            if root and node_id == root:
                return None
            fit = self._current_fitment_of_item(node_id)
            at = fit and self.s.out(self.org, fit["id"], "AT")
            return at[0]["id"] if at else None
        raise Invalid("An operating plan goes on a position (an item runs as the position it's fitted to).")

    def _plan_source(self, node_id: str, root: str | None = None, day: str | None = None):
        """Which plan ``node_id`` runs to on ``day`` (default today): (holder: the position
        whose own plans are its own, the plan record in force or None, inherited_from {id,
        name}: the position above it the plan is on, or None). Its own when it has
        one in force; else the nearest position above with one in
        force, looked for only inside ``root`` (the asset opened)."""
        day = day or self.today()
        holder = self._plan_holder(node_id, root)
        if holder is None:
            return None, None, None
        current = self._plan_on(holder, day)
        if current is not None:
            return holder, current, None
        node_id, seen = holder, {holder}
        while not (root and node_id == root):
            parent = self._parent(node_id)
            if parent is None or (root and parent["id"] == root and parent["label"] == "Item"):
                break
            if parent["label"] == "Item":
                node_id = self._plan_holder(parent["id"], root)  # the position it's fitted to
            elif parent["label"] == "Position":
                node_id = parent["id"]
            else:
                break
            if not node_id or node_id in seen:
                break
            seen.add(node_id)
            found = self._plan_on(node_id, day)
            if found:
                return holder, found, {"id": node_id, "name": self._any(node_id).get("name", "")}
        return holder, None, None

    def _outages_of(self, position_id: str) -> list:
        """The position's (and those above it) current out-of-service spans, and the planned
        shutdowns that take it off-line (operations.py: their windows from two years back to ten
        on), as (start, end) wall-clock moments, overlaps merged: no running then (open-ended: to
        the calendar's end). Before Dec 2026 a shutdown's hours were still counted as running
        (PLN-J03: 24 h on the day of a 36 h shut)."""
        out = []
        for node_id in [position_id] + self._ancestor_ids(position_id):
            entry = (self.s.node(self.org, node_id) or {}).get("out_of_service")
            if entry and entry.get("from"):
                end = entry.get("until") or LATEST_DAY
                out.append((datetime.fromisoformat(entry["from"][:10]), datetime.fromisoformat(end[:10])))
        out += self._shutdown_spans(position_id)
        merged: list = []
        for a, b in sorted(out):
            if merged and a <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], b))
            elif b > a:
                merged.append((a, b))
        return merged

    def _shutdown_spans(self, position_id: str) -> list:
        """The planned shutdown windows that take the position off-line, as (start, end) moments."""
        if getattr(self, "_reading_shutdowns", False):
            return []  # a shutdown package by operating hours reads the duty to date its visits
        today = date.fromisoformat(self.today())
        self._reading_shutdowns = True
        try:
            entries = self._ops_shutdown_packages(today - timedelta(days=731), today + timedelta(days=3653 + 366))
        except (ValueError, TypeError, KeyError, NotFound, Invalid):
            return []
        finally:
            self._reading_shutdowns = False
        return [(datetime.fromisoformat(w["start"]), datetime.fromisoformat(w["end"]))
                for e in entries if position_id in e["covers"] for w in e["windows"]]

    def duty_of(self, node_id: str, root: str | None = None) -> dict | None:
        """The library's duty plan a position (or the item on one) runs to: {plan (DutyPlan),
        holder, current (the record in force today, or None), inherited_from, records (the
        holder's dated plans), time_zone, text, ended (the day its last plan ended, when none
        runs now or later)}; None when no plan applies. Memoised per read."""
        from backend.maintenance import operating_plan as op
        from backend.maintenance import schedule

        memo = self._memo.setdefault("duty", {})
        key = (node_id, root)
        if key in memo:
            return memo[key]
        holder, current, source = self._plan_source(node_id, root)
        out = None
        if holder is not None:
            records = self._plans_on(source["id"] if source else holder)
            if records:
                today = self.today()
                live = [r for r in records if not (r.get("until") and r["until"] <= r["from"])]
                zone = (current or live[-1] if live else records[-1]).get("time_zone") or self.time_zone
                ended = None
                if current is None and not any(r["from"] > today for r in live):
                    ended = max((r.get("until") or "") for r in records) or None
                try:
                    # One plan for every position that runs to it (a fleet of 500 on the fleet's own): laid on
                    # dates once (forecasting/hours.py).
                    outages = self._outages_of(holder)
                    shared = self._memo.setdefault("duty_plans", {})
                    same = (source["id"] if source else holder, zone, repr(outages))
                    if same not in shared:
                        shared[same] = schedule.duty_plan(live, zone, outages)
                    dp = shared[same]
                except (ValueError, TypeError) as err:  # a plan the library can't take: say so, use the rate
                    dp, ended = None, None
                    logging.getLogger(__name__).warning("operating plan not usable: %s", err)
                if dp is not None:
                    out = {"plan": dp, "holder": holder, "current": current, "inherited_from": source,
                           "records": live, "time_zone": zone, "ended": ended,
                           "text": op.describe(current["plan"]) if current else
                           op.describe(live[-1]["plan"]) if live else ""}
        memo[key] = out
        return out

    def operating_plan(self, position_id: str, root: str | None = None, days_from=None) -> dict:
        """How a position (or the item fitted to one) runs: its own plan today, or the
        nearest above it inside the asset opened (``root``), saying where it came from;
        its own plans past and planned; the hours from it in a typical week and a strip of
        the next 14 days (RePyability's UsageForecast, in the plan's time zone: real hours,
        and where set runs hand over to a rate, only the time they leave, pro rata), or from
        ``days_from``; its hours each month for 12 months, this month whole; and, with an hours
        counter here, plan against actual over the last 90 days."""
        today = self.today()
        asked = self._any(position_id)
        holder, current, source = self._plan_source(position_id, root)
        own = self._plans_on(holder) if holder else []
        out = {"position": {"id": asked["id"], "name": asked.get("name", ""), "kind": asked["label"].lower()},
               "plan": current and self._plan_brief(current, today),
               "inherited_from": source,
               "own": [self._plan_brief(p, today) for p in own],
               "time_zone": self.time_zone, "today": today, "days": [], "months": [], "against_actual": None}
        if asked["label"] == "Item":
            out["note"] = "An item runs as the position it's fitted to." if holder else \
                "Not fitted anywhere: it runs to no plan."
        out["meter"] = self._meter_brief(holder) if holder else None
        duty = self.duty_of(position_id, root) if current else None
        if current and duty:
            start = date.fromisoformat(_day(days_from, "days_from", today) if days_from not in (None, "") else today)
            usage = duty["plan"].forecast(start, start + timedelta(days=14))
            hours = usage.by_period("day").usage.get("hours") or ()
            out["days"] = [{**d, "hours": round(float(hours[k]) if k < len(hours) else d["hours"], 2)}
                           for k, d in enumerate(self._plan_days(duty["records"], start, 14))]
            out["hours_basis"] = usage.describe()
            out["months"] = self._plan_months(duty, date.fromisoformat(today))
            if holder is not None and asked["label"] == "Position":
                out["against_actual"] = self._plan_against_actual(position_id, duty)
        return out

    def _plan_days(self, records: list[dict], start: date, days: int) -> list[dict]:
        """Each day's runs (op.day_runs) by the plan in force that day; none on a day before the first."""
        from backend.maintenance import operating_plan as op

        out = []
        for day in (start + timedelta(days=k) for k in range(days)):
            on = day.isoformat()
            rec = next((r for r in reversed(records) if r["from"] <= on and not (r.get("until") and r["until"] <= on)), None)
            out.append(op.day_runs(rec["plan"], day) if rec else {"date": on, "spread": 0, "runs": [], "hours": 0})
        return out

    def _plan_months(self, duty: dict, today: date, months: int = 12) -> list[dict]:
        """The plan's hours in each of 12 calendar months from this one, the days gone included (a campaign
        that has passed is still this month's running): [{start, hours}]. The first starts on the plan's
        own first day when that's later in the month."""
        first = today.replace(day=1)
        starts = [first + relativedelta(months=k) for k in range(months + 1)]
        # Hours added up to each month's end, so nothing is lost where one meets the next.
        usage = duty["plan"].forecast(first, starts[-1])
        upto = [0.0] + [float(usage.at(s).get("hours") or 0.0) for s in starts[1:]]
        began = date.fromisoformat(min(r["from"] for r in duty["records"]))
        return [{"start": max(s, min(began, today)).isoformat() if k == 0 else s.isoformat(),
                 "hours": round(upto[k + 1] - upto[k], 2)} for k, s in enumerate(starts[:-1])]

    def _meter_brief(self, position_id: str) -> dict | None:
        """The hours counter a position's ages and dates by use count on (its own, else the nearest
        above it), with its latest reading: so a summary can show the age a forecast starts from.
        ``rate_per_day`` is the readings' recent rate (what a date by use rests on with no duty).
        None without an hours counter."""
        counter = _use_counter_at(self.s, self.org, position_id, "hours")
        if counter is None:
            return None
        on = self.s.out(self.org, counter["id"], "ON")
        holder = on[0] if on else None
        readings = _readings(self.s, self.org, counter, self.tz)
        last = readings[-1] if readings else None
        rate = _rate(readings) if len(readings) > 1 else None
        return {"id": counter["id"], "name": counter.get("name", ""), "unit": counter.get("unit") or "hours",
                "reading": float(last["value"]) if last else None, "read_on": last["on"][:10] if last else None,
                "rate_per_day": round(rate, 3) if rate else None,
                # Where it's kept, when that's a position above this one.
                "on": ({"id": holder["id"], "name": holder.get("name", "")}
                       if holder and holder["id"] != position_id else None)}

    def _plan_against_actual(self, position_id: str, duty: dict) -> dict | None:
        """The plan against the position's hours counter over the last 90 days: the hours it
        ran (from the readings) as a share of the hours the plan gives over the same days.
        Offered as the plan's utilisation, never applied: {from, to, planned_hours,
        actual_hours, share, text, proposal {utilisation}}; None without two readings 14 days
        or more apart in that window, or when the plan gives no hours there."""
        counter = _counter_on(self.s, self.org, position_id, "hours")
        if counter is None:
            return None
        readings = _readings(self.s, self.org, counter, self.tz)
        today = self.today()
        lo = (date.fromisoformat(today) - timedelta(days=90)).isoformat()
        inside = [r for r in readings if lo <= r["on"] <= today]
        before = [r for r in readings if r["on"] < lo]
        if before:
            inside = [before[-1]] + inside
        if len(inside) < 2:
            return None
        a, b = max(inside[0]["on"], lo), inside[-1]["on"]
        if (date.fromisoformat(b) - date.fromisoformat(a)).days < 14:
            return None
        start_value = _reading_at(readings, a)
        actual = float(inside[-1]["value"]) - float(start_value if start_value is not None else inside[0]["value"])
        try:
            planned = float(duty["plan"].forecast(a, b).at(b).get("hours") or 0.0)
        except (KeyError, ValueError):
            return None
        if planned <= 0:
            return None
        share = max(0.0, actual / planned)
        text = (f"Ran {share:.0%} of the plan from {_short_day(a)} to {_short_day(b)}: {actual:,.0f} h against "
                f"{planned:,.0f} h planned.")
        out = {"from": a, "to": b, "planned_hours": round(planned, 1), "actual_hours": round(actual, 1),
               "share": round(share, 3), "text": text, "proposal": None}
        current_u = (duty["current"] or {}).get("plan", {}).get("utilisation") or 1.0
        if 0.05 <= share < 0.97 and abs(share - current_u) >= 0.03:
            out["proposal"] = {"utilisation": round(min(share, 1.0), 2),
                               "text": f"Use {min(share, 1.0):.0%} as the plan's utilisation (each planned hour "
                                       f"counts {min(share, 1.0):.2f})? Nothing changes until you save it."}
        return out

    def set_operating_plan(self, position_id: str, plan, name="", time_zone=None, from_=None, notes="") -> dict:
        """How a position runs from a date (default today): ``plan`` is {background, specific}
        (operating_plan.py). The plan in force there before ends that day; an earlier date
        than its own plan's start isn't allowed (the past isn't rewritten: end it first)."""
        from backend.maintenance import operating_plan as op

        node = self._any(position_id)
        if node["label"] != "Position":
            raise Invalid("An operating plan goes on a position: an item runs as the position it's fitted to.")
        if node.get("retired"):
            raise Invalid(f"{node.get('name', 'That position')} has been retired: restore it first.")
        try:
            checked = op.check_plan(plan)
        except op.PlanError as err:
            raise Invalid(str(err)) from None
        start = _day(from_, "from date", self.today()) if from_ not in (None, "") else self.today()
        zone = time_zones.zone_name(time_zone) if time_zone not in (None, "") else self.time_zone
        if time_zone not in (None, "") and zone is None:
            raise Invalid(f"{str(time_zone)[:60]!r} isn't a time zone: give one like Australia/Brisbane.")
        own = self._plans_on(position_id)
        later = [p for p in own if p["from"] > start and not (p.get("until") and p["until"] <= p["from"])]
        if later:
            raise Invalid(f"A plan here starts later, on {later[-1]['from']}: end it first, or start this one on or "
                          "after it.")
        for p in own:
            if not p.get("until") or p["until"] > start:
                self._emit("operating_plan.ended", {"id": p["id"], "until": max(start, p["from"]),
                                                     "on": self.today()})
        pid = new_id()
        self._emit("operating_plan.set", {"id": pid, "position_id": position_id, "name": _text(name, "name")[:200],
                                          "plan": checked, "time_zone": zone, "from": start,
                                          "notes": _text(notes, "notes"), "on": self.today()})
        return self.operating_plan(position_id)

    def end_operating_plan(self, position_id: str, until=None) -> dict:
        """Stop a position's own plan from a date (default today): it runs to the nearest plan
        above it again. The plan stays in the history."""
        self._get(position_id, "Position")
        day = _day(until, "until date", self.today()) if until not in (None, "") else self.today()
        open_ = [p for p in self._plans_on(position_id) if not p.get("until") or p["until"] > day]
        if not open_:
            raise Invalid("This position has no plan of its own running then.")
        for p in open_:
            self._emit("operating_plan.ended", {"id": p["id"], "until": max(day, p["from"]), "on": self.today()})
        return self.operating_plan(position_id)

    def set_task_rule(self, task_id: str, rule) -> dict:
        """How often a task falls due, as a pattern its interval can't say (how_often.py): a
        weekday every so many weeks, the nth weekday or a day of every so many months, or of a
        named month every so many years ({kind: 'yearly', month: 11, weekday: 'Tuesday',
        nth: 1}). Its interval and unit follow the rule (every 1 month, every 1 year), for
        whatever reads them. A rule of kind 'every' is a plain interval: it sets the interval
        and clears any pattern. None or {} clears the pattern (the interval alone)."""
        task = self._get(task_id, "Task")
        if task.get("retired"):
            raise Invalid("That task has been retired.")
        if rule in (None, "", {}):
            if task.get("rule"):
                self._emit("task.rule_set", {"task_id": task_id, "rule": None})
            return self._task_view(self._get(task_id, "Task"))
        try:
            checked = how_often.check_rule(rule)
        except ValueError as err:
            raise Invalid(str(err)) from None
        if _on_event_only(task):
            raise Invalid("This task waits for its trigger, with no dates: give it with_interval first, or clear "
                          "the trigger.")
        if not _is_calendar(task["unit"]):
            raise Invalid(f"This task goes by use ({task['unit']}): a calendar pattern goes on a task by days, "
                          "weeks, months or years.")
        if checked["kind"] == "shutdowns":
            subject = _subject(self.s, self.org, task) or {}
            if subject.get("label") not in ("Position", "Item"):
                raise Invalid("A task at shutdowns goes on a position (or an item on one): a shutdown takes a "
                              "position off-line.")
            home = self._package_index().get(task_id)
            if home and not home["root"].get("shutdown"):
                raise Invalid(f"{task['name']} is in {home['package']['name']}, which isn't a shutdown: its visits "
                              "set its dates. Take it out first, or make that package a shutdown.")
        if checked["kind"] not in ("every", "shutdowns") and "anchor" not in checked:
            # Weeks, months and years counted from when the task was made, unless the rule says.
            checked["anchor"] = task["start"]
        interval, unit = how_often.interval_of(checked)
        if (interval, unit) != (task["interval"], task["unit"]):
            self._emit("task.updated", {"id": task_id, "changes": {"interval": interval, "unit": unit}})
        if checked["kind"] == "every":
            if task.get("rule"):
                self._emit("task.rule_set", {"task_id": task_id, "rule": None})
        elif checked != task.get("rule"):
            self._emit("task.rule_set", {"task_id": task_id, "rule": checked})
        return self._task_view(self._get(task_id, "Task"))

    def set_task_trigger(self, task_id: str, trigger) -> dict:
        """Raise the task's work order when an event happens: a reading past a limit
        ({kind: reading, point_id, above | below}) or a named event logged on its
        position or one above it ({kind: event, event_type, note}). On its own it
        replaces the interval (the task waits for the event, never overdue);
        with_interval true keeps the interval running too. None clears it: the
        interval runs again as before."""
        task = self._get(task_id, "Task")
        if task.get("retired"):
            raise Invalid("That task has been retired.")
        checked = self._checked_trigger(trigger)
        if checked != (task.get("trigger") or None):
            self._emit("task.trigger_set", {"id": task_id, "trigger": checked})
        return self._task_view(self._get(task_id, "Task"))
