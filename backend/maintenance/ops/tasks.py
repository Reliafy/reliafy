"""Maintenance: tasks and when they're due."""

from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta, timezone

from backend.maintenance import checklist_answers, how_often, next_due as _next_due, plan_dates, task_season as _task_season
from backend.maintenance.rcm_decisions import norm_unit as _norm_unit
from backend.services import time_zones
from backend.maintenance.core.cadence import _meter_map, meter_words
from backend.maintenance.core.dates_costs import add_interval
from backend.maintenance.core.errors import work_management_on
from backend.maintenance.core.helpers import _a
from backend.maintenance.core.limits import MAX_LIST
from backend.maintenance.core.measurements import (
    _is_calendar, _item_usage, _moment, _on_event_only, _rate, _reading_at, _readings, _short_day, _subject,
    _task_point,
)
from backend.maintenance.core.terms import OPEN_STATUSES
from backend.maintenance.projectors.tasks import _first_due, _rule_due


class TaskOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: tasks and when they're due."""

    # ---- tasks and when they're due ------------------------------------------------

    @staticmethod
    def _name_stem(name: str) -> str:
        """A position's name without its last token when that token only tells identical
        positions apart ("Pump A", "Pump 2", "Pump #2", "Pump-B" → "pump")."""
        text = " ".join(str(name or "").lower().split())
        return re.sub(r"(?:[\s\-_#]+(?:[a-z]|\d+[a-z]?)|\d+[a-z]?)$", "", text).strip() or text

    def task_twins(self, task_id: str) -> dict:
        """The same task on identical positions (Nov 2026: change a pump's interval, and its
        twin keeps the old one): live tasks with the same name on other positions of the same
        position class, or, where it has no class, on positions inside the same parent whose
        names differ only in their last letter or number. Each with its interval and unit, so
        the page can offer to bring them in line. {task, twins: [{id, name, interval, unit,
        outcome, position {id, name, path}, same}]}; same: its interval and unit match."""
        task = self._get(str(task_id or ""), "Task")
        here = _subject(self.s, self.org, task)
        out = {"task": {"id": task["id"], "name": task["name"], "interval": task.get("interval"),
                        "unit": task.get("unit")}, "twins": []}
        if not here or here["label"] != "Position":
            return out
        cls = " ".join(self._class_key(here).lower().split())
        designs = self._design_classes()
        parent = self._parent(here["id"])
        stem = self._name_stem(here["name"])
        want = " ".join(str(task["name"] or "").lower().split())

        def alike(p: dict) -> bool:
            if p["id"] == here["id"] or p.get("retired") or p["id"] in designs:
                return False
            mine = " ".join(self._class_key(p).lower().split())
            if cls:
                return mine == cls
            if mine:
                return False
            mine = self._parent(p["id"])
            return bool(parent and mine and mine["id"] == parent["id"] and stem != " ".join(p["name"].lower().split())
                        and self._name_stem(p["name"]) == stem)

        for p in self.s.nodes(self.org, "Position"):
            if not alike(p):
                continue
            for t in self._tasks_on(p["id"]):
                if " ".join(str(t["name"] or "").lower().split()) != want:
                    continue
                way = self._position_path(p["id"])
                path = [x["name"] for x in way]
                out["twins"].append({
                    "id": t["id"], "name": t["name"], "interval": t.get("interval"), "unit": t.get("unit"),
                    "outcome": t.get("outcome"),
                    "position": {"id": p["id"], "name": p["name"], "path": " › ".join(path + [p["name"]])},
                    **self._twin_built(way, p),
                    "same": t.get("interval") == task.get("interval") and t.get("unit") == task.get("unit")})
        out["twins"].sort(key=lambda x: x["position"]["path"].lower())
        out["twins"] = out["twins"][:MAX_LIST]
        return out

    def _twin_built(self, way: list[dict], p: dict) -> dict:
        """{"built": {id, name, serial}} for a twin on an item built from a product design (its tree's
        top is a built item's), so the offer names which item it changes (PLN-HND-01: "Plate heat
        exchanger" was also the design's own position); {} otherwise."""
        top = self.s.node(self.org, way[0]["id"]) if way and way[0].get("kind") == "Position" else p
        if not top or not top.get("design_position_id"):
            return {}
        return {"built": {"id": top["id"], "name": top["name"], "serial": self._built_serial(top)}}

    def _tasks_on(self, position_id: str) -> list[dict]:
        return [t for t in self.s.inn(self.org, position_id, "ON", "Task") if not t.get("retired")]

    def _due_by(self, task: dict, interval: float, unit: str, rule: dict | None = None) -> dict:
        """When one limit of a task falls due: on the calendar, or by use from its
        meter (projected from the meter's recent rate). An item's task by use with no
        counter of its own goes by the use it has had wherever it was fitted; an item's
        calendar task set to pause while stored doesn't count the days it spent out of
        a position."""
        # Restart on a replacement (restart.py): counted from the item fitted since it was last done.
        task = self.restarted(task)
        base = task.get("last_done") or task["start"]
        limit = f"{interval:g} {unit}"
        subject = _subject(self.s, self.org, task) or {}
        if subject.get("id") in self._design_ids():
            return {"limit": limit, "next_due": None, "note": "a design's task: due on the items built from it"}
        if rule and _is_calendar(unit):
            # On a pattern (the first Saturday of every month): its dates, not an interval's. At
            # shutdowns: the first planned shutdown once its interval has passed.
            due = _rule_due(task, self)
            if due is None and rule["kind"] == "shutdowns":
                return {"limit": how_often.describe(rule), "next_due": None,
                        "note": "no planned shutdown here once it's due: add a shutdown on this position or above it"}
            words = how_often.describe(rule)
            if task.get("season") or task.get("excluding"):
                words = f"{words}, {_task_season.describe(task)}"
            return {"limit": words, "next_due": due}
        if _is_calendar(unit):
            first = _first_due(task)
            if first:
                # Set to fall due on a date (a summer task first due in October): that, then every interval.
                return {"limit": limit, "next_due": first, "first_due": first}
            if subject.get("label") == "Item" and task.get("while_stored") == "pause":
                return {"limit": limit, **self._paused_due(subject, base, interval, unit)}
            planned = {"on_plan": True} if task.get("plan_from") else {}
            if task.get("season") or task.get("excluding"):
                return {"limit": f"{limit}, {_task_season.describe(task)}", "next_due": self.seasonal_due(task, interval, unit), **planned}
            return {"limit": limit, "next_due": plan_dates.interval_due(task, interval, unit), **planned}
        meter = _task_point(self.s, self.org, task)
        if meter is None and subject.get("label") == "Item":
            return {"limit": limit, **self._item_use_due(task, subject, interval, unit, base)}
        if meter is None:
            # needs_counter: the unit, so a page can offer to add one there and then.
            return {"limit": limit, "next_due": None, "note": f"needs {_a(unit)} counter on the position", "needs_counter": unit}
        readings = _readings(self.s, self.org, meter, self.tz)
        if not readings:
            return {"limit": limit, "next_due": None, "note": "needs counter readings"}
        holder = subject if subject.get("label") == "Position" else None
        mapped = self._usage_map(holder["id"], meter, readings) if holder else None
        brief = {"id": meter["id"], "name": meter["name"], "unit": meter["unit"]}
        on = _subject(self.s, self.org, meter)
        if holder and on and on["id"] != holder["id"]:
            # Counted on a meter above it (the pump's, for its seal): say which.
            brief["on"] = {"id": on["id"], "name": on.get("name") or ""}
        due = self._due_from(task, interval, readings, base, brief, mapped=mapped, target=self._put_off_reading(task, unit))
        if brief.get("on") and isinstance(due.get("basis"), dict) and due["basis"].get("text"):
            due["basis"] = {**due["basis"], "text": f"{due['basis']['text']}; {meter_words(meter, on)}"}
        return {"limit": limit, **due}

    def _reading_moment(self, r: dict, zone: str | None) -> datetime:
        """When a reading was taken, as wall-clock time at the site: its time of day where it
        has one, else the start of its day."""
        if r.get("at"):
            tz = time_zones.zone(zone) if zone else self.tz
            return _moment(r).astimezone(tz or timezone.utc).replace(tzinfo=None, second=0, microsecond=0)
        return datetime.fromisoformat(r["on"][:10])

    def _usage_map(self, position_id: str, counter: dict, readings: list[dict], root: str | None = None,
                   start: str | None = None, end: str | None = None) -> dict | None:
        """The map between dates and a counter's readings from the position's operating plan
        (its own or the nearest above, inside ``root``), anchored on the counter's latest
        reading: {usage (RePyability's UsageForecast), meter, basis {kind: plan, text, plan,
        inherited_from, reading {value, on}, ended}}. None when no plan applies, or the plan
        doesn't drive this counter (it drives hours, and starts for runs). Ten years ahead
        unless ``end`` is given; from the reading (or ``start``, if earlier)."""
        from backend.maintenance.schedule import Rate

        duty = self.duty_of(position_id, root)
        if duty is None or not readings:
            return None
        unit = _norm_unit(counter.get("unit"))
        meter = "hours" if unit == "hours" else "starts" if unit in ("starts", "start") else None
        if meter is None or meter not in duty["plan"].meters():
            return None
        memo = self._memo.setdefault("usage_map", {})
        key = (position_id, root, counter.get("id"), start, end, len(readings), readings[-1]["value"])
        if key in memo:
            return memo[key]
        last = readings[-1]
        read_at = self._reading_moment(last, duty["time_zone"])
        value, carried = float(last["value"]), None
        first_from = datetime.fromisoformat(duty["records"][0]["from"][:10])
        if read_at < first_from:
            # Read before the plan starts: carried to the plan's first day at the recent rate. With
            # no rate (one reading, or no rise) an hours counter runs all the time until a plan
            # says otherwise, as it would with no plan at all (Derryn, 21 Nov 2026), so the days
            # between the reading and the plan aren't dropped (PLN-J17: a reading on 16 Nov and a
            # plan from 12 Dec lost 624 h, due 10 Apr 2027 instead of 15 Mar).
            rate = _rate(readings)
            assumed = not (rate and rate > 0) and meter == "hours"
            if assumed:
                rate = 24.0
            if rate and rate > 0:
                value += rate * (first_from - read_at).total_seconds() / 86_400
                carried = {"to": first_from.date().isoformat(), "rate_per_day": round(rate, 3),
                           "continuous": assumed}
            read_at = first_from
        today = datetime.fromisoformat(self.today())
        # From ``start`` exactly when given (a forecast's "now"); else from the reading, so a
        # crossing between it and today shows as overdue.
        lo = datetime.fromisoformat(start) if start else min(read_at, today)
        hi = datetime.fromisoformat(end) if end else max(today, read_at) + timedelta(days=round(10 * 365.25))
        try:
            usage = duty["plan"].forecast(lo, hi, readings={meter: value}, read_at=read_at)
        except (ValueError, TypeError) as err:
            logging.getLogger(__name__).warning("operating plan forecast failed: %s", err)
            memo[key] = None
            return None
        where = f", from {duty['inherited_from']['name']}" if duty["inherited_from"] else ""
        unit_word = " h" if meter == "hours" else " starts"
        reading_text = f"{float(last['value']):,.6g}{unit_word} on {_short_day(last['on'][:10])}"
        text = f"{'Hours' if meter == 'hours' else 'Starts'} from the operating plan ({duty['text']}{where}), " \
               f"anchored on the reading of {reading_text}"
        if carried and carried["continuous"]:
            text += f", carried to {_short_day(carried['to'])} at 24 h a day (no plan before it)"
        elif carried:
            text += f", carried to {_short_day(carried['to'])} at the recent rate"
        if duty["ended"]:
            text += f"; the plan ended on {_short_day(duty['ended'])}: nothing runs after it"
        out = {"usage": usage, "meter": meter, "duty": duty,
               "basis": {"kind": "plan", "text": text, "plan": duty["text"],
                         "inherited_from": duty["inherited_from"], "ended": duty["ended"],
                         "reading": {"value": last["value"], "on": last["on"][:10]}, "carried": carried,
                         # A rate is an assumption; runs, shifts and rosters are exact.
                         "exact": not any(isinstance(p, Rate) for p in duty["plan"].background)}}
        memo[key] = out
        return out

    @staticmethod
    def _due_from(task: dict, interval: float, readings: list[dict], base: str, counter: dict,
                  accruing: bool = True, mapped: dict | None = None, target: float | None = None) -> dict:
        """A limit by use from a counter's readings: the reading it falls due at, and the
        day it was crossed or will be: through the position's operating plan where it has
        one (``mapped``: the moment the meter crosses it and the stop after), else from the
        recent rate the readings give; an hours counter with neither (one reading, or no rise)
        runs all the time, 24 h a day from its latest reading (Derryn, 21 Nov 2026: "assume
        continuous use unless there is a duty against that position"; basis kind
        "continuous", the screens link it to Operations), rather than having no date. Not
        while ``accruing`` is False: an item out of service adds no use. ``basis`` says which.
        ``target``: the reading it was put off to, in place of its own."""
        plan = task.get("plan_from")
        if target is None and plan:
            target = plan_dates.next_reading(plan, interval, readings)
        elif target is None:
            start = task.get("last_done_reading")
            if start is None:
                start = _reading_at(readings, base)
            if start is None:
                start = readings[0]["value"]
            target = start + interval
        last, rate = readings[-1], _rate(readings)
        out = {"due_at_reading": round(target, 2), **({"on_plan": True} if plan else {}),
               "counter": {**counter, "reading": last["value"], "read_on": last["on"],
                           "rate_per_day": rate and round(rate, 3)}}
        if last["value"] >= target:
            crossed = next((r["on"] for r in readings if r["value"] >= target), last["on"])
            return {**out, "next_due": crossed, "basis": {"kind": "readings", "text": "Already reached by the readings"}}
        if not accruing:
            return {**out, "next_due": None, "note": "not fitted anywhere: it adds no use until it's fitted again"}
        if mapped is None and _norm_unit(counter.get("unit")) == "hours":
            # No duty: the readings' rate, else running all the time (never "no date"), on the
            # same RePyability map the forecast uses, so the two agree.
            mapped = _meter_map(last, target, rate)
        if mapped is not None:
            crossing = mapped["usage"].when(**{mapped["meter"]: target})
            out["basis"] = mapped["basis"]
            if crossing.moment is None:
                return {**out, "next_due": None,
                        "note": ("the operating plan has ended before then" if mapped["basis"]["ended"]
                                 else "not reached within 10 years on the operating plan")}
            stop = crossing.next_stop_after
            out |= {"next_due": crossing.moment.date().isoformat(),
                    "due_moment": crossing.moment.strftime("%Y-%m-%dT%H:%M"),
                    "stop_after": stop.strftime("%Y-%m-%dT%H:%M") if stop else None}
            if crossing.earliest and crossing.latest and crossing.earliest != crossing.latest:
                out["due_range"] = [crossing.earliest.date().isoformat(), crossing.latest.date().isoformat()]
            return out
        if not rate or rate <= 0:
            return {**out, "next_due": None, "note": "needs two readings to project a date"}
        days = (target - last["value"]) / rate
        try:
            next_due = (date.fromisoformat(last["on"]) + timedelta(days=round(days))).isoformat()
        except (OverflowError, ValueError):
            return {**out, "next_due": None, "note": "too far ahead to put a date on"}
        return {**out, "next_due": next_due,
                "basis": {"kind": "rate", "text": f"From the recent meter rate ({rate:,.3g} {counter['unit']} a day; "
                                                  "no operating plan here)"}}

    def item_usage(self, item_id: str, unit: str) -> dict | None:
        """The use an item has had in ``unit``, from the counters of the positions it
        was fitted to (see _item_usage), or None if a counter's readings can't be read."""
        return _item_usage(self.s, self.org, item_id, unit, lambda mp: _readings(self.s, self.org, mp, self.tz))

    def _item_use_due(self, task: dict, item: dict, interval: float, unit: str, base: str) -> dict:
        """An item's limit by use with no counter of its own: from its use where it was
        fitted (the counter is "derived")."""
        used = self.item_usage(item["id"], unit) or {"rows": [], "uncounted": []}
        fitted = self._current_fitment_of_item(item["id"])
        if not used["rows"]:
            return {"next_due": None,
                    "note": f"needs {_a(unit)} counter on the item, or on the position it's fitted to (with readings)"}
        out = self._due_from(task, interval, used["rows"], base,
                             {"id": None, "name": f"{unit} while fitted", "unit": unit, "derived": True},
                             accruing=bool(fitted), target=self._put_off_reading(task, unit))
        if used["uncounted"]:
            names = ", ".join(sorted({p["name"] for p in used["uncounted"]}))
            out["uncounted"] = used["uncounted"]
            out.setdefault("note", f"time at {names} isn't counted: no {unit} counter there")
        return out

    def _out_of_service_days(self, item_id: str, start: str, end: str) -> int:
        """Days from ``start`` to ``end`` the item spent fitted to no position."""
        a, b = date.fromisoformat(start), date.fromisoformat(end)
        if b <= a:
            return 0
        fitted = 0
        for f in self._fitments_of(item_id):
            lo = max(a, date.fromisoformat(f["from"]))
            hi = min(b, date.fromisoformat(f["to"]) if f.get("to") else b)
            fitted += max(0, (hi - lo).days)
        return max(0, (b - a).days - fitted)

    def _paused_due(self, item: dict, base: str, interval: float, unit: str) -> dict:
        """A calendar limit on an item that pauses while stored: the days since ``base``
        spent out of a position (in a store, at a repairer) don't count, and it doesn't
        fall due while it's out."""
        today = self.today()
        if not self._current_fitment_of_item(item["id"]):
            return {"next_due": None, "paused": True,
                    "note": "paused: not fitted anywhere (in a store, or away); it counts again once fitted"}
        due = add_interval(base, interval, unit)
        stored = self._out_of_service_days(item["id"], base, today)
        if due and stored:
            try:
                due = (date.fromisoformat(due) + timedelta(days=stored)).isoformat()
            except (OverflowError, ValueError):
                due = None
        return {"next_due": due, "paused_days": stored}

    def _subject_brief(self, node: dict | None) -> dict | None:
        """What a task or work order is on: {kind: position, item or location, id, name}."""
        if not node:
            return None
        return {"kind": node["label"].lower(), "id": node["id"], "name": node.get("name", "")}

    def _task_view(self, task: dict) -> dict:
        on_event = _on_event_only(task)
        # A task raised only by its trigger is never due on a date (nor late): it waits for the event.
        limits = [] if on_event else [self._due_by(task, task["interval"], task["unit"], task.get("rule"))]
        if not on_event and task.get("also_interval") and task.get("also_unit"):
            limits.append(self._due_by(task, task["also_interval"], task["also_unit"]))
        dues = [lim["next_due"] for lim in limits if lim["next_due"]]
        # On the day it's held: put off, or moved off a non-working day (visit_moves.py).
        visit = self.task_visit(task, limits)
        nxt = visit["due"] if visit else min(dues) if dues else None
        open_wo = self._open_wo_for(self.s.inn(self.org, task["id"], "FOR"))
        mode = sorted(self.s.out(self.org, task["id"], "MITIGATES"), key=lambda m: (m.get("text") or "", m["id"]))
        subject = _subject(self.s, self.org, task)
        out = {
            "id": task["id"], "name": task["name"], "outcome": task.get("outcome"),
            # Retired: off the schedule (its decision dropped it, or it was retired by hand), with when and why.
            "retired": bool(task.get("retired")),
            "retired_on": task.get("retired_on") if task.get("retired") else None,
            "retired_reason": (task.get("retired_reason") or "") if task.get("retired") else "",
            # What it's on: a position (its job), an item (it follows the serial number) or a location.
            "subject": self._subject_brief(subject),
            # A task with no source of its own is a decision's (maintenance failure_modes.decide).
            "source": task.get("source") or ("rcm" if mode else "manual"),
            "reference": task.get("reference", ""), "point_id": task.get("point_id"),
            # What a visit of its own costs besides the task (in no package; visit_costs.py).
            "visit_cost": task.get("visit_cost"),
            # The failure modes it prevents (several, since one task may serve many);
            # failure_mode is the first, as older readers expect.
            "failure_mode": {"id": mode[0]["id"], "text": mode[0]["text"]} if mode else None,
            "failure_modes": [{"id": m["id"], "text": m["text"]} for m in mode],
            "interval": task["interval"], "unit": task["unit"],
            # A pattern its dates follow (how_often.py), with it in words; null: the interval alone.
            "rule": task.get("rule"), "rule_text": task.get("rule") and how_often.describe(task["rule"]),
            # What the next one counts from: the day it was done, or the plan's dates (plan_dates.py).
            "counts_from": {**self.counts_from(task), "later": self.later_by_plan(task)},
            # Months it's done in and dates it isn't (task_season.py), with them in words.
            "season": task.get("season"), "excluding": task.get("excluding"),
            "season_text": _task_season.describe(task),
            "also_interval": task.get("also_interval"), "also_unit": task.get("also_unit"),
            "instructions": task.get("instructions", ""), "checklist": task.get("checklist") or [],
            **checklist_answers.task_view(task),  # what its lines ask besides a tick, only when some do
            "trade": task.get("trade", ""), "external_id": task.get("external_id", ""), **self.last_doing(task),
            # True when the last-done reading was worked out from the date (a measurement changed).
            "last_done_reading_estimated": bool(task.get("last_done_reading_estimated")),
            "limits": limits, "next_due": nxt, "by_use": not _is_calendar(task["unit"]),
            # The date it was set to fall due next (start), while that stands; else null.
            "first_due": _first_due(self.restarted(task) if task.get("counts_from") == "plan" else task),
            "overdue": bool(nxt and nxt < self.today()),
            # Its open work order, with that work order's own due date and whether it's overdue.
            "open_work_order": open_wo and {"id": open_wo["id"], "number": open_wo["number"],
                                            "due": open_wo.get("due"), "overdue": self._wo_overdue(open_wo)},
            "proposal": next(({"id": p["id"], "proposed": p.get("proposed"), "kind": p.get("kind")}
                              for p in self.s.inn(self.org, task["id"], "ABOUT")
                              if p["label"] == "Proposal" and p.get("status") == "pending"), None),
            # What raises it besides (or instead of) the interval: null when only the interval does.
            "trigger": self._trigger_view(task.get("trigger")), "on_event": on_event,
            "on_replace": {**self.task_on_replace(task), "restarted_on": self.restarted(task).get("restarted_on")},
            # What finishing it restarts, and what restarted it, while its dates count from that
            # (restart_links.py); null for most tasks.
            "restarts_on_done": self._links_view(task),
            "restart": self._restart_view(task, self._package_index().get(task["id"])),
            # What doing it needs (its LSA record: labour, tools, spares, consumables, access, method).
            "resources": self._resources_view(task),
        }
        # What it costs each time it's done (typed on it, or from its LSA at trade rates).
        out["cost"] = self._task_cost(task, out["resources"])
        # What it leaves the item as, how its interval is counted, its age limit at a shutdown
        # (restoration.py): what the RBD plan reads.
        out |= self._restoration_view(task, out["by_use"])
        # Whether it keeps the item on its life (a supporting task, supporting.py): what it supports,
        # its reference interval, the impact if it isn't done, grace and source.
        out |= self._support_view(task)
        if on_event and not open_wo:
            out["status"] = "Waiting for the event"
        if subject and subject["label"] == "Item":
            out["while_stored"] = task.get("while_stored") or "run"
        if subject and subject["label"] == "Location":
            out["include_positions"] = bool(task.get("include_positions"))
        # In a work package: due on the package's visits (its own interval aside) while
        # the package is active; a paused one's are raised on their own as before.
        entry = self._package_index().get(task["id"]) if not task.get("retired") and not on_event else None
        if entry:
            out |= self._package_due(task, entry)
        # The schedule's own date, whatever is open for it (forecasts and package drafts go by it).
        scheduled = out["next_due"]
        if open_wo and open_wo.get("due"):
            # Owed on an open work order: due when the work order is, and overdue when it
            # is, so the task's row and the work order's page give one date.
            out["next_due"], out["overdue"] = open_wo["due"], self._wo_overdue(open_wo)
            if not open_wo.get("visit_on"):
                out["due_by"] = "work_order"
        # Overdue when it went into its package (Nov 2026): still overdue from its own due
        # date until it's done or restarted, whenever the package's visit is.
        carried = self._carried_overdue(task) if entry and entry["active"] else None
        if carried:
            out["next_due"] = min(out["next_due"] or carried["due"], carried["due"])
            out["overdue"] = True
            out["overdue_before_package"] = {"due": carried["due"], "since": carried.get("on")}
        # Left off a visit and not done since: due from that visit still (visit_lateness.py).
        out["next_due"], out["overdue"], left = self._with_left_off(task, entry, out["next_due"], out["overdue"])
        if left:
            out["left_off"] = left
        if entry:
            # Its own limits, a check on the package's visits (package_limits.py).
            out |= self._package_check(task, entry, limits)
        # On something out of service: not due (nor late) until it's back.
        held = subject and not task.get("retired") and self._out_of_service_on(subject["id"], self.today())
        if held:
            out["out_of_service"] = {k: held.get(k) for k in ("id", "name", "from", "until", "reason")}
            out["overdue"] = False
            if out["next_due"] and (not held.get("until") or out["next_due"] < held["until"]):
                out["next_due"] = held.get("until")
            if scheduled and (not held.get("until") or scheduled < held["until"]):
                scheduled = held.get("until")
        out["scheduled_due"] = scheduled
        if not work_management_on(self):
            # A hypothetical plan has no to-do: its next date is planned, never overdue.
            out["overdue"] = False
            out.pop("overdue_before_package", None)
        if entry and entry["root"].get("unit") == "hours" and out.get("package"):
            # A package by hours dates its visits from a duty or readings, or assumes all day.
            basis = self._cadence(entry["root"]).basis or {}
            out["package"] = {**out["package"], "dated": basis.get("kind") in _next_due.DATED_BASES}
        # When it's next due, only when that's known (blank otherwise, never from "now").
        out["next"] = _next_due.task_next(task, out, self.today(), work_management_on(self))
        self.show_visit(out, visit, open_wo)
        return out

    def _open_wo_for(self, work_orders) -> dict | None:
        """A task's open work order, of the work orders raised for it: the one due first
        (one with no due date last), then the lowest number. None while work orders are
        turned off: the ones raised before are hidden."""
        if not work_management_on(self):
            return None
        return min((w for w in work_orders if w.get("status") in OPEN_STATUSES),
                   key=lambda w: (w.get("due") or "9999-12-31", w["number"]), default=None)

    @staticmethod
    def late_counts(work_orders, tasks) -> dict:
        """The one count of late work that Home, Orders and Assets all show: open work
        orders past their due date, however they were raised (from a task, a package's
        visit or by hand), and tasks overdue with no work order open for them yet. A task
        with a work order open counts once, as its work order. ``work_orders``: open work
        orders, each with ``overdue`` (_wo_brief); ``tasks``: task views (_task_view)."""
        return {"work_orders_late": sum(1 for w in work_orders if w.get("overdue")),
                "tasks_overdue_without_work_order": sum(
                    1 for t in tasks if t.get("overdue") and not t.get("open_work_order"))}

    def _wo_overdue(self, w: dict) -> bool:
        """Whether a work order is overdue: it's open and its due date is before today.
        The one rule behind every list, count and badge. A work package's visit keeps its
        on-time days, pauses and season (_lateness), so its work order is overdue once
        the visit is late; with its due date changed by hand, that date is what counts."""
        if w.get("status") not in OPEN_STATUSES or not w.get("due"):
            return False
        today = self.today()
        if w.get("visit_on") and w["due"] == self.visit_due(w):
            memo = self._memo.setdefault("wo_late", {})
            key = (w["id"], today)
            if key not in memo:
                raised = self.s.out(self.org, w["id"], "RAISED_FROM")
                memo[key] = (self.visit_lateness(raised[0], w, self._tolerance_days(raised[0]), today)["late"]
                             if raised else w["due"] < today)
            return memo[key]
        return self.job_late(w)
