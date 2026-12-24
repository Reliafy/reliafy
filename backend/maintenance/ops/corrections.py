"""Maintenance: corrections and edits."""

from __future__ import annotations

from backend.maintenance.store import new_id
from backend.services import time_zones
from backend.maintenance.core import meter_life as _meter_life
from backend.maintenance.core.dates_costs import (
    _check_order, _cost_value, _dated_value, _end_reason, _warranty_value, dated,
)
from backend.maintenance.core.errors import Invalid, NotFound, _open_work_why
from backend.maintenance.core.helpers import _day, _dicts, _text
from backend.maintenance.core.limits import MAX_AMOUNT, MAX_NOTES
from backend.maintenance.core.measurements import (
    _manual_readings, _reading_time, _rkey, _subject, _task_point, _use_unit, _when,
)
from backend.maintenance.core.terms import OPEN_STATUSES, WORK_ORDER_TYPES


class CorrectionOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: corrections and edits."""

    # ---- corrections and edits ------------------------------------------------------
    # Mistakes are fixed with events too, so the history shows what changed.

    ITEM_FIELDS = ("name", "serial", "part_number", "manufacturer", "model", "notes")
    # Structured details, each checked by its function; None (or {}) clears one.
    ITEM_DETAILS = {
        "purchase_date": lambda v, today: _dated_value(v, "purchase date", today),
        "in_service_date": lambda v, today: _dated_value(v, "in-service date", today),
        "manufacture_date": lambda v, today: _dated_value(v, "manufacture date", today),
        "replacement_cost": lambda v, today: _cost_value(v, today=today),
        "warranty": lambda v, today: _warranty_value(v),
    }

    def update_item(self, item_id: str, nameplate: dict | None = None, append_note=None, **changes) -> dict:
        """Change an item's details: name, serial, part number, manufacturer, model,
        notes, and nameplate fields (ratings, year, anything on the plate: merged in;
        a field set to "" is removed). ``notes`` replaces the whole note; ``append_note``
        adds a dated line to the end of it. Every version is kept in note_history.
        And its structured details (ITEM_DETAILS): purchase, in-service and manufacture
        dates with their precision and source, replacement cost, warranty; given as
        None, each is cleared."""
        item = self._get(item_id, "Item")
        if changes.get("notes") is not None and str(changes["notes"]).strip() == (item.get("notes") or ""):
            changes.pop("notes")  # unchanged (a form sending everything back)
        out = {k: _text(v, "item's name" if k == "name" else k) for k, v in changes.items()
               if k in self.ITEM_FIELDS and v is not None}
        for key, check in self.ITEM_DETAILS.items():
            if key in changes:
                value = check(changes[key], self.today())
                if value != item.get(key):
                    out[key] = value
        if "name" in out and not out["name"]:
            raise Invalid("The item's name is required.")
        if nameplate:
            if not isinstance(nameplate, dict):
                raise Invalid("Nameplate fields are name: value pairs.")
            plate = dict(item.get("nameplate") or {})
            for k, v in nameplate.items():
                key = _text(k, "nameplate field")[:60]
                value = _text(v, "nameplate value")[:200]
                if key and value:
                    plate[key] = value
                elif key:
                    plate.pop(key, None)
            if len(plate) > 60:
                raise Invalid("At most 60 nameplate fields.")
            out["nameplate"] = plate
        appended = self._note_to_append(item if "notes" not in out else {**item, **out}, append_note)
        if out:
            self._emit("item.updated", {"id": item_id, "changes": out, "on": self.today()})
        if appended:
            self._emit("note.appended", appended)
        return self.item(item_id)

    def retire_item(self, item_id: str, reason="") -> dict:
        """Take an item out of use for good (disposed of, scrapped, sold): it stays in
        the history and in every fitment it had. It can't be fitted anywhere, have no
        open work order, and no live position inside it (an engine's turbo slots). Its
        own tasks are retired with it (reported) and come back with it."""
        item = self._get(item_id, "Item")
        if item.get("retired"):
            raise Invalid("That item was already retired.")
        fitted = self._current_fitment_of_item(item_id)
        if fitted:
            position = self.s.out(self.org, fitted["id"], "AT")[0]
            raise Invalid(f"{item['name']} is fitted to {position['name']}: remove it first (maintenance fitments.remove "
                          ", or a work order's replace), then retire it.")
        if self._live_children(item_id, "Position"):
            raise Invalid("Positions inside it are still in use. Retire or move them first.")
        if any(w["label"] == "WorkOrder" and w["status"] in OPEN_STATUSES for w in self.s.inn(self.org, item_id, "ON")):
            raise Invalid(_open_work_why("It has", self))
        tasks = []
        for task in self._tasks_on(item_id):
            self._emit("task.retired", {"id": task["id"], "on": self.today(), "reason": "Its item was retired."})
            tasks.append(task["id"])
        self._emit("item.retired", {"id": item_id, "on": self.today(), "reason": _text(reason, "reason")})
        return {"retired": item_id, "tasks_retired": tasks}

    def restore_item(self, item_id: str) -> dict:
        """Bring a retired item back (not fitted anywhere: fit or place it next), with
        the tasks retired with it."""
        item = self._get(item_id, "Item")
        self._not_retired(item)
        self._emit("item.restored", {"id": item_id, "on": self.today()})
        restored = self._restore_tasks_retired_with(item_id, "Its item was retired.")
        return {**self.item(item_id), "tasks_restored": restored}

    def _note_to_append(self, node: dict, text, at=None) -> dict | None:
        """The note.appended payload for adding ``text`` as a dated line to a node's
        notes (checked before anything is written), or None with no text. ``at``: when
        it was written, if not now (a time with Z or an offset: a note made on a phone
        with no signal and sent later). The line is dated the workspace day ``at`` falls
        on, and the moment is kept (UTC) beside it."""
        if text is None or not str(text).strip():
            return None
        text = _text(text, "note")
        on, timed = self.today(), {}
        if at not in (None, ""):
            on, stamp = self._note_time(at)
            timed = {"at": stamp}
        if len(node.get("notes") or "") + len(on) + len(text) + 3 > MAX_NOTES:
            raise Invalid(f"The notes would be over {MAX_NOTES:,} characters. Replace them with a shorter "
                          "summary first.")
        return {"id": node["id"], "on": on, "text": text, **timed}

    def _note_time(self, at) -> tuple[str, str]:
        """``(on, at)`` for a note written at ``at``: the workspace day and the moment in
        UTC to the second. A time of day is needed (a note's day alone is its ``on``).
        Up to CLOCK_TOLERANCE ahead of the server it was written now; past that it's
        refused, like a reading's."""
        day, stamp, _precision = _reading_time(at, None, self.tz, time_zones.now(), what="note")
        if stamp is None:
            raise Invalid(f"“{at}” needs its time of day: write 2026-10-19T10:14:05+10:00.")
        return day, stamp[:19] + "Z"

    def move_item(self, item_id: str, to_position_id: str, on=None) -> dict:
        """Move an item from wherever it's fitted to an empty position (a planned
        removal there, a fit here): a rotable going round."""
        self._live_item(item_id)
        self._get(to_position_id, "Position")
        self._not_a_design(to_position_id)
        if self.current_fitment(to_position_id):
            raise Invalid("Something is already fitted there. Move or remove it first.")
        day = _day(on, today=self.today())
        current = self._current_fitment_of_item(item_id)
        if current:
            if current["id"] and self.s.out(self.org, current["id"], "AT")[0]["id"] == to_position_id:
                raise Invalid("It's already fitted there.")
            if day < current["from"]:
                raise Invalid("It can't move before it was fitted where it is.")
            self._emit("item.removed", {"fitment_id": current["id"], "on": day, "reason": "planned",
                                        "failure_mode_id": None})
        self.note_done_before_fit(to_position_id, day)  # keep tasks read it back (restart.py)
        self._emit("item.fitted", {"fitment_id": new_id(), "item_id": item_id,
                                   "position_id": to_position_id, "on": day,
                                   "task_readings": self._renewal_readings(to_position_id, day)})
        self._restart_after_fit(to_position_id, day)  # packaged tasks set to restart (restart_links.py)
        return self.item(item_id)

    def void_fitment(self, fitment_id: str, reason="") -> None:
        """Strike out a fitment recorded by mistake: it leaves the life data and the
        position's history (the event log keeps it)."""
        f = self._get(fitment_id, "Fitment")
        if f.get("voided"):
            raise Invalid("That fitment was already struck out.")
        self._emit("fitment.voided", {"id": fitment_id, "on": self.today(),
                                      "reason": _text(reason, "reason")})

    def correct_fitment(self, fitment_id: str, start=None, end=None, from_precision=None, to_precision=None) -> dict:
        """Correct the dates an item went in (start) or came out (end), and how well
        each is known (from_precision, to_precision: exact, month, year, estimated).
        A precision on its own re-reads the date already there at that precision."""
        f = self._get(fitment_id, "Fitment")
        changes = {}
        if start or from_precision:
            changes["from"], changes["from_precision"] = dated(start or f["from"], from_precision, "start date",
                                                               today=self.today())
        if end or to_precision:
            if f.get("to") is None:
                raise Invalid("It's still fitted: remove it, or close a work order, to end it.")
            changes["to"], changes["to_precision"] = dated(end or f["to"], to_precision, "end date",
                                                           today=self.today())
        new_from, new_to = changes.get("from", f["from"]), changes.get("to", f.get("to"))
        if new_to:
            _check_order(new_from, changes.get("from_precision", f.get("from_precision")),
                         new_to, changes.get("to_precision", f.get("to_precision")))
        if changes:
            self._emit("fitment.corrected", {"id": fitment_id, **changes})
        return self._fitment_view(self._get(fitment_id, "Fitment"))

    def add_past_fitment(self, position_id: str, start, end, reason=None, item_id=None, new_item=None,
                         failure_mode_id=None, failure_mode_text=None, from_precision=None, to_precision=None,
                         note="") -> dict:
        """Put a past fitment into a position's history (migrating an old CMMS's
        records): an item that went in on ``start`` and came out on ``end``, for a
        reason (failure, with its mode by id or in words; planned; other). An
        existing item (item_id) or a new one (new_item). It can sit before the
        current fitment, never across another one, and changes nothing else: the
        current item and the tasks stay as they are. from_precision / to_precision
        say how well each date is known (exact, month, year, estimated)."""
        self._not_a_design(position_id)
        self._get(position_id, "Position")
        if start in (None, "") or end in (None, ""):
            raise Invalid("A past fitment needs the date it went in (start) and the date it came out (end).")
        start, from_precision = dated(start, from_precision, "start date", today=self.today())
        end, to_precision = dated(end, to_precision, "end date", today=self.today())
        _check_order(start, from_precision, end, to_precision)
        if end > self.today():
            raise Invalid("A past fitment has ended: the end date can't be in the future.")
        precisions = {k: v for k, v in (("from_precision", from_precision), ("to_precision", to_precision))
                      if v != "exact"}
        ref = self._mode_ref(position_id, failure_mode_id, failure_mode_text)
        reason = _end_reason(reason, ref)
        clash = self._overlapping(self._fitments_at(position_id), start, end)
        if clash:
            raise Invalid(f"It overlaps {self._fitment_text(clash, 'here')}. Correct or strike out that "
                          "fitment first, or change these dates.")
        if item_id:
            self._get(item_id, "Item")
            clash = self._overlapping(self._fitments_of(item_id), start, end)
            if clash:
                where = self._fitment_view(clash)["position"]
                raise Invalid(f"That item was fitted elsewhere then: "
                              f"{self._fitment_text(clash, 'at ' + (where['name'] if where else 'another position'))}.")
        elif not (new_item or {}).get("name"):
            raise Invalid("Say which item: an existing one (item_id), or a new one with a name.")
        note = _text(note, "note")
        iid = item_id or self.create_item(**{k: new_item.get(k) for k in
                                             ("name", "serial", "part_number", "manufacturer", "notes", "model",
                                              "nameplate")})["id"]
        self._emit("fitment.added", {
            "fitment_id": new_id(), "item_id": iid, "position_id": position_id, "from": start, "to": end,
            "reason": reason, "failure_mode_id": self._mode_id(position_id, ref), "note": note, **precisions,
        })
        return self.position(position_id)

    @staticmethod
    def _overlapping(fitments: list[dict], start: str, end: str) -> dict | None:
        """The first fitment sharing time with start..end (meeting at a day is fine:
        one came out and the next went in that day)."""
        for f in sorted(fitments, key=lambda f: f["from"]):
            if start < (f.get("to") or "9999-12-31") and f["from"] < end:
                return f
        return None

    def _fitment_text(self, f: dict, where: str) -> str:
        item = self._fitment_view(f)["item"] or {}
        name = item.get("name") or "an item"
        serial = f" (serial {item['serial']})" if item.get("serial") else ""
        when = f"from {f['from']} to {f['to']}" if f.get("to") else f"since {f['from']}, still fitted"
        return f"{name}{serial}, fitted {where} {when}"

    def update_work_order(self, work_order_id: str, title=None, due=None, notes=None, type=None,
                          assignee=None, planned_for=None, append_note=None, trade=None, readings=None,
                          note_at=None) -> dict:
        """Change an open work order. ``notes`` replaces the whole note; ``append_note``
        adds a dated line to the end of it (on any work order, closed or cancelled too).
        ``note_at``: when the appended note was written, if not now (see _note_to_append).
        Every version is kept in note_history. trade: who may do the work. ``readings``
        records readings and settings taken at it now (as close does; a closed one
        too), each linked to the work order."""
        self._need_work_management()
        wo = self._get(work_order_id, "WorkOrder")
        reading_plans = self._work_order_reading_plans(wo, readings, None) if readings else []
        if notes is not None and str(notes).strip() == (wo.get("notes") or ""):
            notes = None  # unchanged (a form sending everything back)
        editing = any(v is not None for v in (title, due, notes, type, assignee, planned_for))
        if editing and wo["status"] not in OPEN_STATUSES:
            raise Invalid("Only an open work order can be changed. A closed or cancelled one can still "
                          "take an appended note.")
        changes = {}
        if title is not None:
            changes["title"] = _text(title, "title", required=True)
        if due is not None:
            changes["due"] = _day(due, "due date") if due else None
            self.check_new_due(wo, changes["due"])  # a planned visit's goes later by Defer: visit_moves.py
        if notes is not None:
            changes["notes"] = _text(notes, "notes")
        if type is not None:
            if type not in WORK_ORDER_TYPES:
                raise Invalid(f"The type is one of {', '.join(WORK_ORDER_TYPES)}.")
            changes["type"] = type
        people = self._typed_lead(wo, assignee)  # None: nobody was picked for it (assigned.py)
        if assignee is not None and people is None:
            changes["assignee"] = _text(assignee, "assignee")[:120]
        if planned_for is not None:
            changes["planned_for"] = _day(planned_for, "planned date") if planned_for else None
        if trade is not None:
            changes["trade"] = _text(trade, "trade")
        if note_at not in (None, "") and (append_note is None or not str(append_note).strip()):
            raise Invalid("note_at goes with append_note: the time that note was written.")
        appended = self._note_to_append({**wo, **changes}, append_note, note_at)
        if changes:
            self._emit("work_order.updated", {"id": work_order_id, "changes": changes,
                                              "on": self.today()})
        if people is not None:
            self.assign_work_orders([work_order_id], people)
        if appended:
            self._emit("note.appended", appended)
        self._record_planned_readings(reading_plans)
        return self.work_order(work_order_id)

    def record_work_order_readings(self, work_order_id: str, readings) -> dict:
        """Readings and settings taken at a work order, recorded now (its page's
        Record): [{point_id, value, unit?, on?, at?, task_id?, note?}], an empty value
        skipped. All are checked before any is written. Returns the work order."""
        self._need_work_management()
        wo = self._get(work_order_id, "WorkOrder")
        plans = self._work_order_reading_plans(wo, readings, None)
        if not plans:
            raise Invalid("Give at least one value to record.")
        self._record_planned_readings(plans)
        return self.work_order(work_order_id)

    def _work_order_reading_plans(self, wo: dict, readings, day) -> list[dict]:
        """A work order's readings ([{point_id, value, unit?, on?, at?, task_id?,
        note?}]) checked, none written: each linked to the work order (and the task
        given, else the task that names the point, else its only task). ``day`` is the
        default day (close: the day the work was done; else today). A row with no value
        is skipped: nothing is forced."""
        if wo["status"] == "cancelled":
            raise Invalid(f"Work order #{wo['number']} was cancelled: it takes no readings.")
        rows = _dicts(readings, "readings")
        named = {p["id"]: p.get("task_id") for p in self._wo_reading_points(wo)}
        plans, seen = [], set()
        for i, r in enumerate(rows):
            if r.get("value") in (None, ""):
                continue
            pid = str(r.get("point_id") or r.get("meter_id") or "")
            if pid in seen:
                raise Invalid(f"Reading {i + 1}: that point is given twice.")
            seen.add(pid)
            point = self._get(pid, "MeasurementPoint")
            unit = _text(r.get("unit"), "unit")
            if unit and unit.lower() != (point.get("unit") or "").strip().lower():
                raise Invalid(f"{point['name']} is in {point.get('unit') or 'no unit'}, not {unit}: give its value "
                              "in that.")
            task_id = r.get("task_id") or named.get(pid)
            on = r.get("on") if r.get("on") not in (None, "") else (None if r.get("at") else day)
            point, value, rday, timed, links = self._reading_plan(pid, r.get("value"), on, r.get("at"),
                                                                  r.get("precision"), wo["id"], task_id)
            plans.append({"point": point, "value": value, "day": rday, "timed": timed, "links": links,
                          "note": _text(r.get("note"), "note")})
        return plans

    def _record_planned_readings(self, plans: list[dict]) -> None:
        for p in plans:
            self._emit("reading.added", {"id": new_id(), "point_id": p["point"]["id"], "on": p["day"],
                                         "value": p["value"], "note": p["note"], **p["timed"], **p["links"]})
            if p["point"].get("kind") == "condition":
                self._check_alarm(p["point"]["id"], p["value"], p["day"])

    def _wo_reading_points(self, wo: dict) -> list[dict]:
        """The points a work order asks to be read or set, nearest reason first: the
        ones its tasks' LSA tools read (resources.tools[].point_id), the condition point
        a task's trigger watches, a task by use's counter, and every setting on what
        the task is on (or the work order, with no task). Only hand-read points; each
        once, with the task that named it and why (tool, trigger, counter, setting)."""
        found: dict[str, dict] = {}

        def add(point, task, why):
            if not point or point.get("label") != "MeasurementPoint" or point.get("retired") \
                    or point.get("source") == "automated" or point.get("derived"):
                return
            entry = found.setdefault(point["id"], {"point": point, "task": task, "why": []})
            if why not in entry["why"]:
                entry["why"].append(why)

        def settings_on(node):
            if not node:
                return []
            nodes = [node]
            if node["label"] == "Item":
                fitted = self._work_position(node)
                if fitted:
                    nodes.append(self.s.node(self.org, fitted))
            return [mp for n in nodes if n for mp in self.s.inn(self.org, n["id"], "ON")
                    if mp["label"] == "MeasurementPoint" and mp.get("kind") == "setting"]

        tasks = sorted(self.s.out(self.org, wo["id"], "FOR"), key=lambda t: t["name"].lower())
        for task in tasks:
            for line in (task.get("resources") or {}).get("tools") or []:
                if line.get("point_id"):
                    add(self.s.node(self.org, line["point_id"]), task, "tool")
            trigger = task.get("trigger") or {}
            if trigger.get("kind") == "reading" and trigger.get("point_id"):
                add(self.s.node(self.org, trigger["point_id"]), task, "trigger")
            if _use_unit(task):
                add(_task_point(self.s, self.org, task), task, "counter")
        for task in tasks:
            for mp in settings_on(_subject(self.s, self.org, task)):
                add(mp, task, "setting")
        on = self.s.out(self.org, wo["id"], "ON")
        for mp in settings_on(on[0] if on else None):
            add(mp, None, "setting")
        taken = {}
        for r in self.s.inn(self.org, wo["id"], "READ_DURING"):
            if r["label"] == "Reading" and not r.get("voided"):
                point = self.s.out(self.org, r["id"], "OF")[0]
                taken.setdefault(point["id"], r)
        out = []
        for pid, e in found.items():
            mp, task = e["point"], e["task"]
            last = (_manual_readings(self.s, self.org, pid) or [None])[-1]
            r = taken.get(pid)
            out.append({"id": pid, "name": mp["name"], "kind": mp.get("kind", "counter"), "unit": mp.get("unit", ""),
                        "reading": last and _meter_life.face(last), "read_on": last and last["on"],
                        "range_min": mp.get("range_min"), "range_max": mp.get("range_max"),
                        "task_id": task and task["id"], "task": task and {"id": task["id"], "name": task["name"]},
                        "why": e["why"], "recorded": r and {"id": r["id"], "value": r["value"], "on": r["on"]}})
        return out

    @staticmethod
    def _readings_by_task(points: list[dict]) -> dict:
        """Per task, how many of the points it names have a value taken at the work
        order ({task_id: {asked, recorded}}): a line's "Readings: 2 of 3 recorded"."""
        out: dict[str, dict] = {}
        for p in points:
            if p.get("task_id"):
                row = out.setdefault(p["task_id"], {"asked": 0, "recorded": 0})
                row["asked"] += 1
                row["recorded"] += bool(p.get("recorded"))
        return out

    def _wo_readings_taken(self, work_order_id: str) -> list[dict]:
        """The readings and settings taken at a work order, oldest first: the point,
        the value (a setting's: what it changed from), the day and the task."""
        out = []
        for r in self.s.inn(self.org, work_order_id, "READ_DURING"):
            if r["label"] != "Reading" or r.get("voided"):
                continue
            point = self.s.out(self.org, r["id"], "OF")[0]
            row = {"id": r["id"], "point": {"id": point["id"], "name": point["name"], "unit": point.get("unit", ""),
                                            "kind": point.get("kind", "counter")},
                   "value": r["value"], "on": r["on"], "when": _when(r, self.tz), "note": r.get("note", ""),
                   **self._taken_at_view(r)}
            if point.get("kind") == "setting":
                before = [x for x in _manual_readings(self.s, self.org, point["id"]) if _rkey(x) < _rkey(r)]
                row["from"] = before[-1]["value"] if before else None
            out.append(row)
        return sorted(out, key=lambda x: (x["on"], x["point"]["name"].lower()))

    WORK_STATUSES = {"open": "Open", "planned": "Planned", "in_progress": "In progress",
                     "waiting": "Waiting (parts or access)"}

    def _open_wo(self, work_order_id: str) -> dict:
        wo = self._get(work_order_id, "WorkOrder")
        if wo["status"] not in OPEN_STATUSES:
            raise Invalid("This work order is already closed or cancelled.")
        return wo

    def set_work_status(self, work_order_id: str, status: str, note="") -> dict:
        """Move an open work order along: open, planned, in_progress, waiting. (Close it
        with close_work_order, or cancel it.)"""
        self._need_work_management()
        wo = self._open_wo(work_order_id)
        if status not in self.WORK_STATUSES:
            raise Invalid(f"The status is one of {', '.join(self.WORK_STATUSES)}.")
        if status != wo["status"]:
            if status == "in_progress":
                self._started_by(wo)  # one of the group it's for: it's theirs now (assigned.py)
            self._emit("work_order.status", {"id": work_order_id, "status": status,
                                             "on": self.today(), "note": _text(note, "note")})
        return self.work_order(work_order_id)

    @staticmethod
    def _amount(value, what: str, allow_none=True):
        if value in (None, ""):
            if allow_none:
                return None
            raise Invalid(f"The {what} is required.")
        try:
            value = float(value)
        except (TypeError, ValueError, OverflowError):
            raise Invalid(f"The {what} must be a number.")
        if value != value:
            raise Invalid(f"The {what} must be a number.")
        if value < 0:
            raise Invalid(f"The {what} can't be negative.")
        if value > MAX_AMOUNT:
            raise Invalid(f"The {what} is at most {MAX_AMOUNT:g}.")
        return value

    def log_labour(self, work_order_id: str, hours, who="", rate=None, on=None, note="", uid=None) -> dict:
        """Hours worked: by a member of the team (``uid``), whose usual rate prices them, or by the name typed."""
        self._need_work_management()
        self._open_or_closed(work_order_id)
        hours = self._amount(hours, "hours", allow_none=False)
        if hours <= 0 or hours > 1000:
            raise Invalid("Hours must be more than 0 (and at most 1000).")
        if uid:
            return self._labour_by(work_order_id, uid, hours, self._amount(rate, "rate"), _day(on, today=self.today()),
                                   _text(note, "note"))
        self._emit("work_order.labour", {"id": new_id(), "work_order_id": work_order_id, "hours": hours,
                                         "who": _text(who, "who")[:120], "rate": self._amount(rate, "rate"),
                                         "on": _day(on, today=self.today()), "note": _text(note, "note")})
        return self.work_order(work_order_id)

    def add_part_used(self, work_order_id: str, part=None, quantity=1, unit_cost=None, part_number="", note="",
                      part_id=None, from_location_id=None) -> dict:
        """A part used on a work order: free text, or a catalogue part (part_id), issued from
        stock at a location (from_location_id) if given."""
        self._need_work_management()
        self._open_or_closed(work_order_id)
        qty = self._amount(quantity, "quantity", allow_none=False)
        if qty <= 0:
            raise Invalid("The quantity must be more than 0.")
        if part_id:
            catalogue = self._live_part(part_id)
            part = part or catalogue["name"]
            part_number = part_number or catalogue["part_number"]
            if unit_cost in (None, ""):
                unit_cost = catalogue.get("unit_cost")
            if from_location_id:
                self.adjust_stock(part_id, from_location_id, -qty, "used on a work order",
                                  work_order_id=work_order_id)
        elif from_location_id:
            raise Invalid("Stock is issued from the catalogue: give the part_id.")
        entry_id = new_id()
        self._emit("work_order.part_used", {"id": entry_id, "work_order_id": work_order_id,
                                             "part": _text(part, "part", required=True)[:200],
                                             "part_number": _text(part_number, "part number")[:120],
                                             "quantity": qty, "unit_cost": self._amount(unit_cost, "unit cost"),
                                             "note": _text(note, "note"), "part_id": part_id or None})
        if part_id and from_location_id:
            self._record_issue(entry_id, work_order_id, part_id, from_location_id, qty)
        return self.work_order(work_order_id)

    def add_cost(self, work_order_id: str, description, amount) -> dict:
        self._need_work_management()
        self._open_or_closed(work_order_id)
        self._emit("work_order.cost", {"id": new_id(), "work_order_id": work_order_id,
                                       "description": _text(description, "description", required=True)[:200],
                                       "amount": self._amount(amount, "amount", allow_none=False)})
        return self.work_order(work_order_id)

    def remove_entry(self, entry_id: str) -> dict:
        """Take a labour, part or cost line off a work order. A part line whose parts came from
        stock puts them back in that store (part_returns.py); ``removed.stock`` says what happened."""
        self._need_work_management()
        node = self.s.node(self.org, entry_id)
        if node is None or node["label"] not in ("Labour", "PartUse", "Cost"):
            raise NotFound(entry_id)
        if node.get("removed"):
            raise Invalid("That entry was already removed.")
        wo = self.s.out(self.org, entry_id, "OF")[0]
        stock = self._take_back(node, wo)
        if node.get("rate_private") and self.people:
            self.people.drop_line_rate(entry_id)
        return {**self.work_order(wo["id"]), "removed": {"id": entry_id, "stock": stock}}

    def check_item(self, work_order_id: str, index: int, done: bool = True) -> dict:
        self._need_work_management()
        wo = self._open_wo(work_order_id)
        if not 0 <= int(index) < len(wo.get("checklist") or []):
            raise Invalid("There's no checklist item with that number.")
        self._emit("work_order.check", {"id": work_order_id, "index": int(index), "done": bool(done)})
        return self.work_order(work_order_id)

    def _open_or_closed(self, work_order_id: str) -> dict:
        """Labour, parts and costs can be added after closing (timesheets come late),
        but not to a cancelled work order."""
        wo = self._get(work_order_id, "WorkOrder")
        if wo["status"] == "cancelled":
            raise Invalid("This work order was cancelled.")
        return wo

    def _wo_costs(self, work_order_id: str, for_everyone: bool = False) -> dict:
        entries = [e for e in self.s.inn(self.org, work_order_id, "OF")
                   if e["label"] in ("Labour", "PartUse", "Cost") and not e.get("removed")]
        labour = [e for e in entries if e["label"] == "Labour"]
        labour = labour if for_everyone else self.with_rates(labour)
        hidden = sum(1 for e in labour if e.get("rate_private") and e["rate"] is None)
        parts = [e for e in entries if e["label"] == "PartUse"]
        other = [e for e in entries if e["label"] == "Cost"]
        labour_cost = sum((e.get("rate") or 0) * e["hours"] for e in labour)
        parts_cost = sum((e.get("unit_cost") or 0) * e["quantity"] for e in parts)
        other_cost = sum(e["amount"] for e in other)
        strip = lambda e: {k: v for k, v in e.items() if k not in ("label", "removed")}
        return {
            "labour": [strip(e) for e in sorted(labour, key=lambda e: e["on"])],
            # Each part line with what removing it does to stock (None: its parts didn't come from stock).
            "parts": [strip(e) | {"stock": self._stock_back(e, work_order_id)} for e in parts],
            "other_costs": [strip(e) for e in other],
            "totals": {"hours": round(sum(e["hours"] for e in labour), 2), "labour": round(labour_cost, 2),
                       "parts": round(parts_cost, 2), "other": round(other_cost, 2),
                       "total": round(labour_cost + parts_cost + other_cost, 2)}
            # Lines whose rate isn't this reader's to see: neither total has them (people.py).
            | ({"private_rates": hidden} if hidden else {}),
        }

    def cancel_work_order(self, work_order_id: str, reason="") -> dict:
        self._need_work_management()
        wo = self._get(work_order_id, "WorkOrder")
        if wo["status"] not in OPEN_STATUSES:
            raise Invalid("Only an open work order can be cancelled.")
        self._emit("work_order.cancelled", {"id": work_order_id, "on": self.today(),
                                            "reason": _text(reason, "reason")})
        return self.work_order(work_order_id)
