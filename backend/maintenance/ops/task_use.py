"""Maintenance: what a task by use counts: kept through a move, or changed."""

from __future__ import annotations

from backend.maintenance import decision_timing, failure_costs as _failure_costs, fmea, plan_dates, rcm_decisions, \
    task_season
from backend.maintenance.rcm_decisions import norm_unit as _norm_unit
from backend.maintenance.core.dates_costs import _same_text, _unit
from backend.maintenance.core.errors import Invalid, NeedsChoice
from backend.maintenance.core.helpers import _interval, _number, basis_preview, merged_notes, mode_notes, shortened
from backend.maintenance.core.measurements import (
    _counter_on, _estimate_reading, _is_calendar, _on_event_only, _reading_at, _readings, _subject, _task_point,
    _use_unit,
)
from backend.maintenance.core.rcm_links import _rcm_covered, _rcm_links, _shares
from backend.maintenance.core.terms import SCHEDULED_OUTCOMES
from backend.maintenance.projectors.rcm import _links_note, _tasks_unlinked_note
from backend.maintenance.projectors.tasks import _first_due, _rule_due
from backend.maintenance.restart_links import counted_from
from backend.maintenance.core import limits as _limits


class TaskUseOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`:
    what a task by use counts: kept through a move, or changed."""

    # ---- what a task by use counts: kept through a move, or changed ------------------
    # A measurement point belongs to the position (or item) it describes: the pool's
    # free chlorine is the pool's, a truck's engine hours the truck's. A task by use
    # counts one: the one chosen (point_id), else its subject's counter in its unit.
    # A task that moves keeps counting what it counted (the implicit one is pinned as
    # its point_id in the move event, so the meaning never changes silently) while
    # that measurement fits the new position: on it, on a position above or below it,
    # or on the item fitted to one of those. When it doesn't (Truck 12 to Truck 14),
    # the move needs a choice: keep it anyway, switch to a measurement that fits in
    # the same unit (with the last-done reading on it, given or worked out from the
    # date), or switch the task to the calendar.

    MEASUREMENT_CHOICES = ("keep", "switch", "calendar")
    # What a measurement choice may change on a task (a move's undo puts these back).
    _MEASURED = ("point_id", "last_done_reading", "last_done_reading_estimated", "unit", "interval", "also_unit",
                 "also_interval")
    _MAX_BELOW = 2000  # positions searched below one for measurements
    _MAX_CHOICES = 40
    _RELATION_ORDER = {"here": 0, "fitted item": 1, "above": 2, "below": 3}

    def _below_ids(self, node_id: str) -> list[str]:
        """The live positions inside ``node_id``, nearest first (at most _MAX_BELOW)."""
        out, queue, seen = [], [node_id], {node_id}
        while queue and len(out) < self._MAX_BELOW:
            nid = queue.pop(0)
            for c in sorted(self.s.inn(self.org, nid, "PART_OF"), key=lambda c: (c.get("name") or "").lower()):
                if c["label"] == "Position" and c["id"] not in seen and not c.get("retired"):
                    seen.add(c["id"])
                    out.append(c["id"])
                    queue.append(c["id"])
        return out

    def _measurement_zone(self, node_id: str) -> dict[str, str]:
        """Where a task on ``node_id`` may count use from: {node id: here, above or below}."""
        zone = {nid: "below" for nid in self._below_ids(node_id)}
        zone.update({nid: "above" for nid in self._ancestor_ids(node_id)})
        zone[node_id] = "here"
        return zone

    def _point_fit(self, point: dict, node_id: str, zone: dict | None = None) -> str | None:
        """How a measurement point stands to ``node_id``: here, above, below or fitted
        item (on the item fitted to one of those); None when it doesn't fit there."""
        on = _subject(self.s, self.org, point)
        if on is None:
            return None
        zone = self._measurement_zone(node_id) if zone is None else zone
        if on["id"] in zone:
            return zone[on["id"]]
        if on["label"] == "Item":
            fitted = self._current_fitment_of_item(on["id"])
            at = fitted and self.s.out(self.org, fitted["id"], "AT")
            if at and at[0]["id"] in zone:
                return "fitted item"
        return None

    def _point_brief(self, point: dict, relation: str | None = None, readings: list | None = None) -> dict:
        """A measurement point as the measurement field shows it: its name, unit, what
        it's on, its latest reading and how it stands to the task's place."""
        if readings is None:
            readings = _readings(self.s, self.org, point, self.tz)
        last = readings[-1] if readings else None
        return {"id": point["id"], "name": point.get("name", ""), "unit": point.get("unit"),
                "source": point.get("source") or "manual", "retired": bool(point.get("retired")),
                "on": self._subject_brief(_subject(self.s, self.org, point)), "relation": relation,
                "reading": last and last["value"], "read_on": last and last["on"]}

    def _measurement_choices(self, node: dict, unit: str, last_done=None) -> list[dict]:
        """The counters in ``unit`` a task on ``node`` may count: an item's own, or for a
        position its own, those above and below it and those on the items fitted
        there (nearest first). With ``last_done``, each says what it read then (or
        worked out from the date: estimated)."""
        if node["label"] == "Item":
            zone, places = {node["id"]: "here"}, [node]
        else:
            zone = self._measurement_zone(node["id"])
            places = [self.s.node(self.org, nid) for nid in zone]
        found = []
        for rank, place in enumerate(p for p in places if p):
            holders = [(place, zone[place["id"]])]
            if place["label"] == "Position":
                fitted = self.current_fitment(place["id"])
                item = fitted and self.s.inn(self.org, fitted["id"], "IN")
                if item:
                    holders.append((item[0], "fitted item"))
            for holder, relation in holders:
                for mp in self.s.inn(self.org, holder["id"], "ON"):
                    if mp["label"] == "MeasurementPoint" and mp.get("kind") == "counter" and not mp.get("retired") \
                            and _norm_unit(mp.get("unit")) == _norm_unit(unit):
                        found.append((self._RELATION_ORDER[relation], rank, mp["name"].lower(), mp, relation))
        out = []
        for *_, mp, relation in sorted(found, key=lambda x: x[:3])[:self._MAX_CHOICES]:
            readings = _readings(self.s, self.org, mp, self.tz)
            row = self._point_brief(mp, relation, readings)
            if last_done:
                value, estimated = _estimate_reading(readings, last_done)
                row["at_last_done"] = {"value": value, "estimated": estimated}
            out.append(row)
        return out

    def _measurement_view(self, task: dict, at: dict | None = None) -> dict:
        """What a task counts and what it could count instead: at its own subject, or
        at ``at`` (a position it would move to)."""
        unit = _use_unit(task)
        subject = _subject(self.s, self.org, task)
        place = at or subject
        out = {"task_id": task["id"], "name": task["name"], "by_use": bool(unit), "unit": unit,
               "interval": task.get("interval") if unit == task.get("unit") else task.get("also_interval"),
               "subject": self._subject_brief(subject), "last_done": task.get("last_done"),
               "last_done_reading": task.get("last_done_reading"),
               "last_done_reading_estimated": bool(task.get("last_done_reading_estimated")),
               "chosen": bool(task.get("point_id") or task.get("meter_id")),
               "measurement": None, "fits": True, "choices": [], "suggested_point_id": None,
               # The unit nothing here, above or below counts: until something does, the task has no date,
               # or only its other limit's (by_date).
               "needs_counter": None, "by_date": self._by_date_too(task)}
        if at is not None:
            out["position"] = self._subject_brief(at)
        if not unit or place is None or place["label"] == "Location":
            return out
        point = _task_point(self.s, self.org, task)
        if point is not None:
            relation = self._point_fit(point, place["id"]) if place["label"] == "Position" else \
                ("here" if (_subject(self.s, self.org, point) or {}).get("id") == place["id"] else None)
            out["measurement"] = self._point_brief(point, relation)
            out["fits"] = relation is not None and not point.get("retired")
        elif subject and subject["label"] == "Item":
            out["measurement"] = {"id": None, "name": f"{unit} while fitted", "unit": unit, "derived": True,
                                  "on": self._subject_brief(subject), "relation": "here"}
        out["choices"] = self._measurement_choices(place, unit, task.get("last_done"))
        own = _counter_on(self.s, self.org, place["id"], unit)
        out["suggested_point_id"] = own["id"] if own else (out["choices"][0]["id"] if out["choices"] else None)
        if not out["measurement"] and not out["choices"] and place["label"] == "Position" and place["id"] not in self._design_ids():
            out["needs_counter"] = unit
        return out

    def task_measurement(self, task_id: str, position_id=None) -> dict:
        """What a task by use counts (the measurement, what it's on, its latest
        reading, the last-done reading and whether that was worked out from the date),
        and the measurements in its unit it could count instead. position_id: a
        position the task would move to: whether its measurement fits there, and the
        choices there."""
        task = self._get(task_id, "Task")
        at = None
        if position_id:
            at = self.s.node(self.org, str(position_id), "Position")
            if at is None:
                raise Invalid("There's no position with that id in this workspace: pick one from the asset tree.")
        return self._measurement_view(task, at)

    @staticmethod
    def _by_date_too(task: dict) -> bool:
        """Whether one of a task's two limits is by the calendar, so it comes due with nothing counted."""
        return any(every and unit and _is_calendar(unit) for every, unit in (
            (task.get("interval"), task.get("unit")), (task.get("also_interval"), task.get("also_unit"))))

    def counter_need(self, position_id: str, unit: str, task_id: str | None = None) -> dict:
        """Whether an interval in ``unit`` here would get a due date: {position, unit, needs_counter, by_date},
        needs_counter the unit when it's one of use and nothing here, above or below counts it. Asked
        while an interval is being set, before there is a task to read. task_id: the task it's being set
        on, whose second limit stays: by_date when that one is by the calendar."""
        position = self._get(position_id, "Position")
        unit = _norm_unit(unit)
        counted = not unit or _is_calendar(unit) or position["id"] in self._design_ids() \
            or _counter_on(self.s, self.org, position["id"], unit) or self._measurement_choices(position, unit, None)
        second = {k: v for k, v in (self._get(task_id, "Task") if task_id else {}).items() if k.startswith("also_")}
        return {"position": self._subject_brief(position), "unit": unit, "needs_counter": None if counted else unit,
                "by_date": self._by_date_too(second)}

    def _reading_then(self, task: dict, day: str) -> tuple[float | None, bool]:
        """The reading a task by use (as ``task`` says: its point_id and unit) would
        have had on ``day``, worked out from the date, and whether it's an estimate."""
        point = _task_point(self.s, self.org, task)
        if point is not None:
            return _estimate_reading(_readings(self.s, self.org, point, self.tz), day)
        subject = _subject(self.s, self.org, task) or {}
        if subject.get("label") == "Item" and _use_unit(task):
            used = self.item_usage(subject["id"], _use_unit(task))
            return (used and _reading_at(used["rows"], day)), True
        return None, True

    def _last_done_on(self, task: dict, changes: dict, given=None) -> dict:
        """The last-done reading once ``changes`` (a new point or unit) apply: as
        given, else worked out from the last-done date and marked an estimate."""
        out = {}
        if not task.get("last_done"):
            if task.get("last_done_reading") is not None:
                out["last_done_reading"] = None
            return out
        if given not in (None, ""):
            out["last_done_reading"] = _number(given, "last-done reading", -1e12, 1e12)
            estimated = False
        else:
            out["last_done_reading"], estimated = self._reading_then({**task, **changes}, task["last_done"])
        if estimated or task.get("last_done_reading_estimated"):
            out["last_done_reading_estimated"] = estimated
        return out

    def _check_point_for(self, point_id, task: dict, place: dict, unit: str) -> dict:
        """A counter a task by use may count at ``place``: in its unit, on the place,
        above or below it, or on the item fitted there (an item's task: its own)."""
        point = self._counter(point_id)
        if _norm_unit(point.get("unit")) != _norm_unit(unit):
            raise Invalid(f"{point['name']} counts {point.get('unit')}, but {task['name']} goes by {unit}: pick a "
                          f"measurement in {unit}, or switch the task to calendar time.")
        if place["label"] == "Item":
            if (_subject(self.s, self.org, point) or {}).get("id") != place["id"]:
                raise Invalid(f"An item's task counts the item's own counter: {point['name']} isn't on "
                              f"{place['name']}. Leave it out to count the use it has had where it was fitted.")
        elif self._point_fit(point, place["id"]) is None:
            raise Invalid(f"{point['name']} isn't on {place['name']}, a position above or below it, or the item "
                          "fitted to one of those: pick one that is.")
        return point

    def _choose_measurement(self, task: dict, at: dict, choice, current: dict | None) -> dict:
        """The fields a measurement choice changes on a task by use that will count at
        ``at``: keep (pin what it counts now), switch (point_id; last_done_reading, or
        left out to work it out from the date), calendar (interval, unit) or restore
        (a move's undo: the fields as they were)."""
        if not isinstance(choice, dict):
            raise Invalid("Each measurement choice is an object: {choice: keep}, {choice: switch, point_id, "
                          "last_done_reading?} or {choice: calendar, interval, unit}.")
        kind = choice.get("choice")
        unit = _use_unit(task)
        if kind == "restore":
            fields = {k: choice[k] for k in self._MEASURED if k in choice}
            if fields.get("point_id"):
                self._get(str(fields["point_id"]), "MeasurementPoint")
            return fields
        if not unit:
            return {}
        if kind == "keep":
            return {"point_id": current["id"]} if current and task.get("point_id") != current["id"] else {}
        if kind == "switch":
            if not choice.get("point_id"):
                raise Invalid(f"Say which measurement {task['name']} should count (point_id).")
            point = self._check_point_for(str(choice["point_id"]), task, at, unit)
            changes = {"point_id": point["id"]}
            return changes | self._last_done_on(task, changes, choice.get("last_done_reading"))
        if kind == "calendar":
            cal = _unit(choice.get("unit"), "months")
            if not _is_calendar(cal):
                raise Invalid("Calendar time is days, weeks, months or years.")
            if choice.get("interval") in (None, ""):
                raise Invalid(f"Say how often {task['name']} falls due on the calendar (interval, with unit).")
            every = _interval(choice.get("interval"), cal)
            changes = {"point_id": None, "last_done_reading": None}
            if task.get("last_done_reading_estimated"):
                changes["last_done_reading_estimated"] = False
            if not _is_calendar(task["unit"]):
                changes |= {"unit": cal, "interval": every}
                if task.get("also_unit") and not _is_calendar(task["also_unit"]):
                    changes |= {"also_unit": None, "also_interval": None}
            else:
                changes |= {"also_unit": cal, "also_interval": every}
            return changes
        raise Invalid("A measurement choice is keep, switch (point_id; last_done_reading, or leave it out to work "
                      "it out from the date) or calendar (interval and unit).")

    @staticmethod
    def _measurement_arg(measurement) -> dict:
        """measurement as a move takes it: {task_id: choice} or one choice (it then
        applies to every task whose measurement doesn't fit); 'keep' alone keeps them all."""
        if measurement in (None, "", {}):
            return {}
        if measurement == "keep":
            return {"*": {"choice": "keep"}}
        if not isinstance(measurement, dict):
            raise Invalid("measurement is {task_id: choice}, or one choice for every task that needs one.")
        if "choice" in measurement:
            return {"*": measurement}
        return {str(k): ({"choice": v} if isinstance(v, str) else v) for k, v in measurement.items()}

    def _measurement_moves(self, tasks: list[dict], target: dict, measurement=None) -> tuple[dict, dict]:
        """What moving ``tasks`` to ``target`` changes on what they count: (changes,
        undo), each {task_id: fields}. A task by use keeps what it counts (pinned)
        while that fits the target; otherwise ``measurement`` must say what to do,
        or NeedsChoice lists each such task with the measurements it could count."""
        given = self._measurement_arg(measurement)
        known = {t["id"] for t in tasks}
        stray = sorted(k for k in given if k != "*" and k not in known)
        if stray:
            raise Invalid(f"measurement names a task that isn't moving: {', '.join(stray)}.")
        zone = self._measurement_zone(target["id"])
        changes, undo, asks = {}, {}, []
        for task in tasks:
            current = _task_point(self.s, self.org, task) if _use_unit(task) else None
            choice = given.get(task["id"])
            if choice is None and _use_unit(task):
                fits = (self._point_fit(current, target["id"], zone) is not None and not current.get("retired")) \
                    if current else task.get("last_done_reading") is None
                if fits:
                    choice = {"choice": "keep"}
                else:
                    choice = given.get("*")
                    if choice is None:
                        asks.append(task)
                        continue
            if choice is None:
                continue
            ch = self._choose_measurement(task, target, choice, current)
            ch = {k: v for k, v in ch.items() if task.get(k) != v}
            if ch:
                changes[task["id"]] = ch
                undo[task["id"]] = {"choice": "restore", **{k: task.get(k) for k in ch}}
        if asks:
            views = [self._measurement_view(t, target) for t in asks]
            first = views[0]
            m = first["measurement"]
            what = f"{m['name']} on {m['on']['name']}" if m and m.get("on") else "a measurement"
            text = (f"{first['name']} counts {what}, which isn't on {target['name']}, above it or below it."
                    if len(asks) == 1 else
                    f"{len(asks)} tasks count measurements that aren't on {target['name']}, above it or below it.")
            text += (" Say what to count there (measurement): keep counting the same one, switch to one there in the "
                     "same unit (with its reading when it was last done, or work it out from the date), or switch "
                     "to calendar time.")
            raise NeedsChoice(text, {"code": "measurement_choice", "position": self._subject_brief(target),
                                     "tasks": views})
        return changes, undo

    @staticmethod
    def _measurement_result(changes: dict, undo: dict) -> dict:
        """What a move's answer says about its tasks' measurements: measurement_changes
        {task_id: fields} and, so a batch can undo the move, undo_measurement."""
        return {"measurement_changes": changes, "undo_measurement": undo} if changes else {}

    def _check_mode_move(self, fm: dict, source: dict, target: dict, modes_moving: set) -> list[dict]:
        """Refuse moving a failure mode with history at its position, or one the target
        already has; returns its live tasks (they move with it), each checked."""
        text, here, there = fm["text"], source["name"], target["name"]
        failures = [f for f in self.s.inn(self.org, source["id"], "AT")
                    if f["label"] == "Fitment" and f.get("failure_mode_id") == fm["id"] and not f.get("voided")]
        if failures:
            raise Invalid(f"{len(failures)} failure{'s' if len(failures) != 1 else ''} at {here} "
                          f"{'are' if len(failures) != 1 else 'is'} recorded against {text}: moving it would "
                          f"split that history. Leave it here and add the failure mode on {there} instead.")
        if self.s.inn(self.org, fm["id"], "FOUND"):
            raise Invalid(f"Inspections at {here} found {text}: moving it would split that history. Leave it "
                          f"here and add the failure mode on {there} instead.")
        if any(m.get("merged_into") == fm["id"] for m in self.s.out(self.org, source["id"], "CAN_FAIL_AS")):
            raise Invalid(f"Other failure modes at {here} were merged into {text}, so its history is there. "
                          f"Leave it here and add the failure mode on {there} instead.")
        on_target = self.s.out(self.org, target["id"], "CAN_FAIL_AS")
        same = next((m for m in on_target if not m.get("merged_into") and not m.get("retired")
                     and _same_text(m["text"], text)), None)
        if same:
            raise Invalid(f"{there} already has the failure mode {same['text']}: rename one of them first.")
        tasks = []
        for task in self._live_tasks_of(fm["id"]):
            if any(m["id"] not in modes_moving for m in self._task_modes(task["id"])):
                continue  # it serves modes that stay: it stays too (see _links_after_move)
            self._check_task_move(task, source, target, modes_moving)
            tasks.append(task)
        return tasks

    def _links_after_move(self, modes: list[dict], moving_tasks: set, target: dict) -> list[tuple[dict, dict]]:
        """The links of the tasks that stay behind when modes move: a task on the
        target or on a position above it keeps serving the moved mode; one that
        would be on a position outside is unlinked, and the move says so."""
        above = {target["id"], *self._ancestor_ids(target["id"])}
        dropped = []
        for fm in modes:
            for task in self._live_tasks_of(fm["id"]):
                if task["id"] in moving_tasks:
                    continue
                on = self.s.out(self.org, task["id"], "ON")
                if not on or on[0]["id"] not in above:
                    dropped.append((task, fm))
        return dropped

    def move_function(self, function_id: str, position_id, measurement=None) -> dict:
        """Move a function to another position, with its functional failures, the
        failure modes under them and those modes' tasks: ids, decisions, effects,
        notes, evidence and task dates stay. The position's other failure modes
        stay where they are. measurement: what its tasks by use count there, when
        what they count now doesn't fit (see _measurement_moves)."""
        fn, source = self._live_function(function_id)
        target = self._move_target(position_id, source["id"])
        modes = [m for ff in self._failures_of(function_id) for m in self._ff_modes(ff["id"])]
        modes += self._fn_direct_modes(function_id)
        moving = {m["id"] for m in modes}
        tasks: dict[str, dict] = {}
        for fm in modes:
            for task in self._check_mode_move(fm, source, target, moving):
                tasks[task["id"]] = task
        if len(modes) + len(tasks) > _limits.MAX_COPY_NODES:
            raise Invalid(f"That function has more than {_limits.MAX_COPY_NODES} failure modes and tasks to move at "
                          "once: move some of its failure modes first.")
        counts, undo_counts = self._measurement_moves(list(tasks.values()), target, measurement)
        # Links whose other end would be on another tree go.
        leaving = self._links_off_tree({ff["id"] for ff in self._failures_of(function_id)},
                                       self._tree_root_id(target["id"]))
        for effect_id, cause_id in leaving:
            self._link_event("functional_failure.unlinked", effect_id, cause_id)
        unlinked = self._links_after_move(modes, set(tasks), target)
        for task, fm in unlinked:
            self._emit("task.unlinked", {"id": task["id"], "failure_mode_id": fm["id"], "on": self.today()})
        # A deleted or merged mode directly under the function stays on the old
        # position (it's history there), taken from under the function first, so
        # no edge crosses positions (as the move does for those under its failures).
        for stale in self.s.out(self.org, function_id, "FAILS_DIRECTLY_AS"):
            if stale["id"] not in moving:
                self._emit("failure_mode.placed", {"id": stale["id"], "function_id": None})
        wos = self._move_open_work_orders(list(tasks.values()), target)
        self._emit("function.moved", {
            "id": function_id, "position_id": target["id"], "from_position_id": source["id"],
            "order": self._next_order(self.s.out(self.org, target["id"], "PERFORMS")),
            "failure_mode_ids": sorted(moving), "task_ids": sorted(tasks), "on": self.today(),
        } | ({"task_changes": counts} if counts else {}))
        notes = [_links_note(len(leaving))] if leaving else []
        if unlinked:
            notes.append(_tasks_unlinked_note(unlinked))
        return self._with_work_orders({
            "moved": function_id, "position_id": target["id"], "from_position_id": source["id"],
            "function": self._function_view(self._get(function_id, "Function")),
            "failure_modes_moved": len(moving), "tasks_moved": len(tasks), "links_removed": len(leaving),
            "tasks_unlinked": sorted({t["id"] for t, _ in unlinked}),
            **self._measurement_result(counts, undo_counts),
            **({"note": " ".join(notes)} if notes else {})}, wos, target)

    def move_failure_mode(self, mode_id: str, position_id, functional_failure_id=None, function_id=None,
                          measurement=None) -> dict:
        """Move a failure mode to another position, with its decision and tasks, under
        one of that position's functional failures, or (function_id) directly under
        one of its functions, or under none. measurement: what its tasks by use
        count there (see _measurement_moves)."""
        fm, source = self._live_mode(mode_id)
        target = self._move_target(position_id, source["id"])
        if functional_failure_id and function_id:
            raise Invalid("Give a functional failure or a function, not both.")
        ff = fn = None
        if functional_failure_id:
            ff, _, on = self._live_ff(functional_failure_id)
            if on["id"] != target["id"]:
                raise Invalid(f"That functional failure is on {on['name']}, not {target['name']}: pick one of "
                              f"{target['name']}'s, or leave it out to move the mode unassigned.")
        if function_id:
            if self.s.node(self.org, str(function_id), "Function") is None:
                raise Invalid("There's no function with that id in this workspace: pick one from the RCM tree.")
            fn, on = self._live_function(str(function_id))
            if on["id"] != target["id"]:
                raise Invalid(f"That function is on {on['name']}, not {target['name']}: pick one of "
                              f"{target['name']}'s, or leave it out to move the mode unassigned.")
        tasks = self._check_mode_move(fm, source, target, {mode_id})
        counts, undo_counts = self._measurement_moves(tasks, target, measurement)
        unlinked = self._links_after_move([fm], {t["id"] for t in tasks}, target)
        was = [x["id"] for x in self.s.inn(self.org, mode_id, "CAUSED_BY") if not x.get("removed")]
        was_fn = self._direct_under(mode_id)
        for task, _ in unlinked:
            self._emit("task.unlinked", {"id": task["id"], "failure_mode_id": mode_id, "on": self.today()})
        wos = self._move_open_work_orders(tasks, target)
        self._emit("failure_mode.moved", {
            "id": mode_id, "position_id": target["id"], "from_position_id": source["id"],
            "functional_failure_id": ff and ff["id"], "task_ids": sorted(t["id"] for t in tasks), "on": self.today(),
        } | ({"order": self._next_order(self._ff_modes(ff["id"]))} if ff else {})
          | ({"task_changes": counts} if counts else {}))
        # Its direct placement: under the new position's function, or none (the
        # old one is on the old position, so the edge mustn't stay).
        if fn:
            self._emit("failure_mode.placed", {"id": mode_id, "function_id": fn["id"],
                                               "order": self._next_order(self._fn_direct_modes(fn["id"]))})
        elif was_fn:
            self._emit("failure_mode.placed", {"id": mode_id, "function_id": None})
        return self._with_work_orders({
            **self.rcm_mode(mode_id), "position_id": target["id"], "from_position_id": source["id"],
            # The functional failure or function it was under (None: none), so a batch can undo the move.
            "from_functional_failure_id": was[0] if was else None, "from_function_id": was_fn,
            "tasks_moved": len(tasks), "tasks_unlinked": [t["id"] for t, _ in unlinked],
            **self._measurement_result(counts, undo_counts),
            **({"note": _tasks_unlinked_note(unlinked)} if unlinked else {})}, wos, target)

    def move_task(self, task_id: str, position_id, measurement=None) -> dict:
        """Move a position's task to another position, with its open work orders.
        Its link to a failure mode is kept only when that mode is on the new
        position (or one inside it); otherwise the move is refused (move the mode,
        which takes its tasks, or unlink the task first).
        By use, it keeps counting what it counted while that fits the new position;
        otherwise measurement says what it counts there (see _measurement_moves)."""
        task = self._get(task_id, "Task")
        if task.get("retired"):
            raise Invalid("That task has been retired: add a new one on the other position instead.")
        source = _subject(self.s, self.org, task)
        if source is None or source["label"] != "Position":
            raise Invalid("Only a position's task moves to another position. An item's task follows the item; "
                          "for a location's, retire it and add a new one.")
        target = self._move_target(position_id, source["id"])
        self._check_task_move(task, source, target, set())
        counts, undo_counts = self._measurement_moves([task], target, measurement)
        wos = self._move_open_work_orders([task], target)
        self._emit("task.moved", {"id": task_id, "position_id": target["id"], "from_position_id": source["id"],
                                  "on": self.today()} | ({"task_changes": counts} if counts else {}))
        # Where it came from, so a batch can undo the move.
        return self._with_work_orders({**self._task_view(self._get(task_id, "Task")), "from_position_id": source["id"],
                                       **self._measurement_result(counts, undo_counts)}, wos, target)

    def move_functional_failure(self, ff_id: str, function_id, standard_id=None, measurement=None) -> dict:
        """Move a functional failure under another function, on the same position
        or another, with its failure modes and their tasks: ids, decisions,
        effects, notes, evidence and task dates stay. The standard it breached
        stays with its old function; standard_id names one of the new function's
        it breaches instead (left out: the whole function). Moving to another
        position follows move_function's rules: nothing with history moves, and
        links that would no longer run downwards go, saying so."""
        ff, fn_from, source = self._live_ff(ff_id)
        if not function_id:
            raise Invalid("Say which function to move it under (function_id).")
        if self.s.node(self.org, str(function_id), "Function") is None:
            raise Invalid("There's no function with that id in this workspace: pick one from the RCM tree.")
        fn_to, target = self._live_function(str(function_id))
        if fn_to["id"] == fn_from["id"]:
            raise Invalid(f"It's already under {shortened(fn_to['text'])[0]}: pick another function (to change "
                          "the order of a function's failures, reorder them).")
        if target.get("retired"):
            raise Invalid(f"{target['name']} has been retired: pick a function on a position that's still in use.")
        standard = self._standard_on(fn_to["id"], standard_id) if standard_id else None
        modes = self._ff_modes(ff_id)
        moving = {m["id"] for m in modes}
        tasks: dict[str, dict] = {}
        leaving: list[tuple[str, str]] = []
        unlinked: list[tuple[dict, dict]] = []
        wos: list[dict] = []
        counts: dict = {}
        undo_counts: dict = {}
        if target["id"] == source["id"]:
            # Same position: every mode under it (deleted and merged ones too) stays
            # under it, tasks and links are untouched.
            named = sorted(m["id"] for m in self.s.out(self.org, ff_id, "CAUSED_BY"))
        else:
            for fm in modes:
                for task in self._check_mode_move(fm, source, target, moving):
                    tasks[task["id"]] = task
            if len(modes) + len(tasks) > _limits.MAX_COPY_NODES:
                raise Invalid(f"That functional failure has more than {_limits.MAX_COPY_NODES} failure modes and tasks to "
                              "move at once: move some of its failure modes first.")
            counts, undo_counts = self._measurement_moves(list(tasks.values()), target, measurement)
            leaving = self._links_off_tree({ff_id}, self._tree_root_id(target["id"]))
            for effect_id, cause_id in leaving:
                self._link_event("functional_failure.unlinked", effect_id, cause_id)
            unlinked = self._links_after_move(modes, set(tasks), target)
            for task, fm in unlinked:
                self._emit("task.unlinked", {"id": task["id"], "failure_mode_id": fm["id"], "on": self.today()})
            wos = self._move_open_work_orders(list(tasks.values()), target)
            named = sorted(moving)
        was = [st["id"] for st in self.s.out(self.org, ff_id, "BREACHES") if not st.get("removed")]
        self._emit("functional_failure.moved", {
            "id": ff_id, "function_id": fn_to["id"], "from_function_id": fn_from["id"],
            "position_id": target["id"], "from_position_id": source["id"],
            "order": self._next_order(self._failures_of(fn_to["id"])),
            "failure_mode_ids": named, "task_ids": sorted(tasks), "on": self.today(),
        } | ({"standard_id": standard["id"]} if standard else {}) | ({"task_changes": counts} if counts else {}))
        notes = [_links_note(len(leaving))] if leaving else []
        if unlinked:
            notes.append(_tasks_unlinked_note(unlinked))
        return self._with_work_orders({
            "moved": ff_id, "function_id": fn_to["id"], "from_function_id": fn_from["id"],
            "position_id": target["id"], "from_position_id": source["id"],
            # The standard it breached before (None: the whole function), so a batch can undo the move.
            "from_standard_id": was[0] if was else None,
            "failure": self._ff_view(self._get(ff_id, "FunctionalFailure")),
            "failure_modes_moved": len(moving), "tasks_moved": len(tasks), "links_removed": len(leaving),
            "tasks_unlinked": sorted({t["id"] for t, _ in unlinked}),
            **self._measurement_result(counts, undo_counts),
            **({"note": " ".join(notes)} if notes else {})}, wos, target)

    def reorder_rcm(self, parent_id, ids) -> dict:
        """Siblings in the RCM tree in the order given: a position's functions, a
        function's functional failures (or, named instead, the failure modes
        directly under it) or a functional failure's failure modes (parent_id
        says which), every live one named once. Returns the order before too
        (previous_ids), so a batch can undo it."""
        if not parent_id:
            raise Invalid("Say whose children to reorder (parent_id: a position, a function or a functional failure).")
        node = self.s.node(self.org, str(parent_id))
        if node is None or node["label"] not in ("Position", "Function", "FunctionalFailure"):
            raise Invalid("parent_id is a position (its functions), a function (its functional failures) or a "
                          "functional failure (its failure modes).")
        wanted = [str(x) for x in (ids or [])]
        if node["label"] == "Position":
            if node.get("retired"):
                raise Invalid(f"{node['name']} has been retired.")
            have, what, event = self._functions_of(node["id"]), "functions", "function.updated"
        elif node["label"] == "Function":
            self._live_function(node["id"])
            have, what, event = self._failures_of(node["id"]), "functional failures", "functional_failure.updated"
            # The ids may be its direct failure modes instead: then those are reordered.
            direct = self._fn_direct_modes(node["id"])
            if direct and sorted(wanted) == sorted(m["id"] for m in direct):
                have, what, event = direct, "failure modes", "failure_mode.updated"
            elif direct and sorted(wanted) != sorted(n["id"] for n in have):
                raise Invalid("Name each of its functional failures once (ids), in the order wanted; or each of "
                              "the failure modes directly under it, to order those.")
        else:
            self._live_ff(node["id"])
            have, what, event = self._ff_modes(node["id"]), "failure modes", "failure_mode.updated"
        if sorted(wanted) != sorted(n["id"] for n in have):
            raise Invalid(f"Name each of its {what} once (ids), in the order wanted.")
        by_id = {n["id"]: n for n in have}
        for n, nid in enumerate(wanted, start=1):
            if (by_id[nid].get("order") or 0) != n:
                self._emit(event, {"id": nid, "changes": {"order": n}})
        return {"parent_id": node["id"], "kind": what.replace(" ", "_"), "ids": wanted,
                "previous_ids": [n["id"] for n in have]}

    def _function_view(self, fn: dict, full: bool = True, standards: list | None = None,
                       breached: dict | None = None) -> dict:
        """A function as reads show it. notes: its notes and rationale, which hold
        the working behind its standard (merged_notes: with a working written
        before the two were one section). standard_basis (full reads), has_basis
        and basis_preview (the bulk read) are the old names, kept for older
        readers: they describe those notes now.
        standards: its list (read here when not given), each with how many
        functional failures breach it (breached: standard id -> count); standard
        is the list's texts joined with '; ' when there is one, else the old
        single text, so older readers and the sheet see one line."""
        notes = merged_notes(fn.get("notes"), fn.get("standard_basis"))
        if standards is None:
            standards = self._standards_of(fn["id"])
            breached = {}
            for st in standards:
                breached[st["id"]] = sum(1 for ff in self.s.inn(self.org, st["id"], "BREACHES") if not ff.get("removed"))
        listed = [self._standard_view(st, (breached or {}).get(st["id"], 0)) for st in standards]
        out = {"id": fn["id"], "text": fn["text"],
               "standard": "; ".join(st["text"] for st in listed) if listed else (fn.get("standard") or ""),
               "standards": listed,
               # The old single text, as typed, while the list stands in for it (empty otherwise).
               "legacy_standard": (fn.get("standard") or "") if listed else "",
               "standards_without_failure": sum(1 for st in listed if not st["failures"]),
               "has_basis": bool(notes), "basis_on": fn.get("basis_on") if fn.get("standard_basis") else None,
               "notes": notes}
        return out | ({"standard_basis": notes} if full else {"basis_preview": basis_preview(notes)})

    def _ff_view(self, ff: dict, standard=...) -> dict:
        """A functional failure with the standard it breaches ({id, text}, or
        None: the whole function), read here when not given."""
        if standard is ...:
            found = [st for st in self.s.out(self.org, ff["id"], "BREACHES") if not st.get("removed")]
            standard = {"id": found[0]["id"], "text": found[0].get("text") or ""} if found else None
        return {"id": ff["id"], "text": ff["text"], "standard": standard, "notes": ff.get("notes") or ""}

    @staticmethod
    def _task_text(task: dict) -> str:
        """A task's words as the decision shows them: the whole text when the name
        was shortened from it."""
        return task.get("instructions") if str(task.get("name") or "").endswith("…") and \
            task.get("instructions") else task.get("name") or ""

    @staticmethod
    def _tasks_brief(tasks: list[dict], shares=None) -> list[dict]:
        """A mode's tasks as reads list them, each with how many other live
        modes share it (``shares(task_id)``)."""
        from backend.maintenance.service import Maintenance
        return [{"id": t["id"], "name": t["name"], "text": Maintenance._task_text(t),
                 "interval": t.get("interval"), "unit": t.get("unit"), "outcome": t.get("outcome"),
                 "instructions": t.get("instructions") or "",
                 "shared_with": shares(t["id"]) if shares else 0}
                | ({"position_id": t["position_id"]} if t.get("position_id") else {})
                # What it leaves the item as (restoration.py): the task's own, and any failure
                # mode's decision's own, so the RCM can show and change one mode's.
                | ({"restoration": t["restoration"]} if t.get("restoration") else {})
                | ({"restorations": t["restorations"]} if t.get("restorations") else {})
                # A supporting task (supporting.py): what it supports and its impact, for the RCM.
                | ({"support": t["support"]} if t.get("support") else {})
                # Its next one counts from the plan's dates, not the day it was done (plan_dates.py).
                | ({"counts_from": "plan"} if t.get("counts_from") == "plan" else {})
                # Its pattern, second limit, season and counter, where it has them, and when it was last
                # done (what its next dates count from).
                | ({"last_done": t["last_done"]} if t.get("last_done") else {})
                # How it's done, when that's recorded: its trade and its LSA record (its cost is added
                # with where it came from: _rcm_mode_view).
                | {k: t[k] for k in ("trade", "resources") if t.get(k)}
                | decision_timing.of_task(t) | Maintenance._calendar_due(t) for t in tasks]

    @staticmethod
    def _calendar_due(t: dict) -> dict:
        """A calendar task's next due date for a light read (no meter readings): next_due, and
        first_due while a date it was set to fall due stands. Empty for a task by use, and next_due
        left out at shutdowns (the position's, not the task's own dates)."""
        if not t.get("unit") or not _is_calendar(t["unit"]) or _on_event_only(t) or not t.get("start"):
            return {}
        t = counted_from(t, t)  # from a restart by another job or by hand (restart_links.py)
        first = _first_due(t)
        if t.get("rule"):
            due = _rule_due(t)  # on its pattern: the first Monday of September, not 12 months on
            return ({"next_due": due} if due else {}) | ({"first_due": first} if first else {})
        node = plan_dates.from_node(t)
        if t.get("season") or t.get("excluding"):
            due = task_season.next_due(node, t["interval"], t["unit"])
        else:
            due = first if first and node is t else plan_dates.interval_due(node, t["interval"], t["unit"])
        first = first if first == due else None  # on the plan's dates, done early for it
        return ({"next_due": due} if due else {}) | ({"first_due": first} if first else {})

    @staticmethod
    def _decision_of(fm: dict, tasks: list[dict], shares=None) -> dict | None:
        """A failure mode's decision as the worksheet shows it (outcome, rtf_basis,
        task, interval, interval_unit, task_id: its own task's; tasks: every live
        task serving it, its own first, each with how many other modes share it;
        notes, evidence), from the mode and its tasks; None when it has no outcome.
        ``shares(task_id)``: how many other live modes a task serves."""
        from backend.maintenance.service import Maintenance
        if not fm.get("outcome"):
            return None
        d = {"outcome": fm["outcome"]}
        if fm.get("rtf_basis"):
            d["rtf_basis"] = fm["rtf_basis"]
        if tasks:
            task = tasks[0]
            d["task"] = Maintenance._task_text(task)
            d["interval"] = task.get("interval")
            d["interval_unit"] = task.get("unit")
            if fm["outcome"] in SCHEDULED_OUTCOMES:
                d |= decision_timing.of_task(task)
            d["task_id"] = task["id"]
            d["tasks"] = Maintenance._tasks_brief(tasks, shares)
        elif fm.get("task_note"):
            d["task"] = fm["task_note"]
        if fm.get("on_found") and not fm.get("outcomes"):
            d["on_found"] = fm["on_found"]  # what's done when the check finds it
        # The decision's notes are the mode's notes and rationale (one place since Nov 2026):
        # kept here, as read, for readers of the decision before then.
        notes = mode_notes(fm.get("notes"), fm.get("decision_notes"))
        if notes:
            d["notes"] = notes
        d["evidence"] = fm.get("evidence") or None
        if fm.get("outcomes"):
            d["outcomes"] = Maintenance._members_of(fm, tasks)
        return d

    @staticmethod
    def _members_of(fm: dict, tasks: list[dict]) -> list[dict]:
        """A combination's members as reads show them: each outcome with its task
        (task, interval, interval_unit, task_id), task_id null when its task has
        gone (retired or unlinked) or it schedules none (a redesign); evidence:
        its own, when it has some (else the decision's stands for it); on_found: what's
        done when its check finds it, when said."""
        from backend.maintenance.service import Maintenance
        live = {t["id"]: t for t in tasks}
        out = []
        for o in fm.get("outcomes") or []:
            t = live.get(o.get("task_id"))
            out.append({"outcome": o["outcome"], "task_id": t["id"] if t else None}
                       | ({"task": Maintenance._task_text(t), "interval": t.get("interval"),
                           "interval_unit": t.get("unit")} | decision_timing.of_task(t) if t else {})
                       | ({"evidence": dict(o["evidence"])} if o.get("evidence") else {})
                       | ({"on_found": o["on_found"]} if o.get("on_found") else {}))
        return out

    @staticmethod
    def _members_without_task(fm: dict, live_ids) -> bool:
        """Whether a decision schedules work with no live task to do it: its own
        outcome, or any scheduled member of a combination of tasks."""
        if fm.get("outcomes"):
            return any(o["outcome"] in SCHEDULED_OUTCOMES and o.get("task_id") not in live_ids
                       for o in fm["outcomes"])
        return fm.get("outcome") in SCHEDULED_OUTCOMES and not live_ids

    def _working_ref(self, function_id) -> dict | None:
        """The working a decision links as its evidence (evidence type working:
        the function's notes and rationale, which hold the working behind its
        standard; {id: the function's, text, position {id, name}}), or None once
        it has gone (the function deleted, or its notes cleared)."""
        fn = self.s.node(self.org, str(function_id), "Function") if function_id else None
        if fn is None or fn.get("removed") or not merged_notes(fn.get("notes"), fn.get("standard_basis")):
            return None
        at = self.s.inn(self.org, fn["id"], "PERFORMS")
        return {"id": fn["id"], "text": fn.get("text") or "",
                "position": {"id": at[0]["id"], "name": at[0].get("name") or ""} if at else None}

    def _rcm_mode_view(self, fm: dict, tasks: list[dict], shares=None) -> dict:
        decision = self._decision_of(fm, tasks, shares)
        if decision and (decision.get("evidence") or {}).get("type") == "working":
            # A working is on the graph: the read hands it to the evidence check (rcm_decisions).
            decision["working"] = self._working_ref(decision["evidence"].get("id"))
        for member in (decision or {}).get("outcomes") or []:
            if (member.get("evidence") or {}).get("type") == "working":
                member["working"] = self._working_ref(member["evidence"].get("id"))
        for holder in [decision or {}, *((decision or {}).get("outcomes") or [])]:
            if (holder.get("evidence") or {}).get("type") in rcm_decisions.GRAPH_TYPES:
                # A failure history, readings or a failure report: on the graph too, handed over the same way.
                from backend.maintenance import rcm_evidence

                holder["linked"] = rcm_evidence.graph_ref(self, holder["evidence"])
        brief = self._tasks_brief(tasks, shares)
        # What each task costs each time (Nov 2026): the RCM reads the task's own figure, and
        # says where it came from, rather than asking for it again.
        costs = {}
        for t in tasks:
            cost = self._task_cost(t)
            costs[t["id"]] = {"amount": cost["amount"], "source": cost["source"],
                              "complete": cost["source"] in ("typed", "class") or cost["lsa"]["complete"],
                              **({"class": cost["class"]} if cost["source"] == "class" else {}),
                              # What the amount leaves out: hours of a trade with no rate, parts with no price.
                              **({k: cost["lsa"][k] for k in ("unpriced_labour", "missing_prices") if cost["lsa"].get(k)}
                                 if cost["source"] not in ("typed", "class") else {})}
        reads = {t["id"]: self._task_reads(t) for t in tasks if t.get("resources")}
        for row in [*brief, *((decision or {}).get("tasks") or [])]:
            if row.get("id") in costs:
                row["cost"] = dict(costs[row["id"]])
            if reads.get(row.get("id")):
                row["reads"] = dict(reads[row["id"]])
        # A task raised by an event: the worksheet shows "on event: …" in place of its interval.
        triggers = {t["id"]: self._trigger_view(t.get("trigger")) for t in tasks if t.get("trigger")}
        if triggers:
            for row in [*brief, *((decision or {}).get("tasks") or []), *((decision or {}).get("outcomes") or [])]:
                row["trigger"] = triggers.get(row.get("id") or row.get("task_id"))
            if decision:
                decision["trigger"] = triggers.get(decision.get("task_id"))
        # In a work package: the RCM's task cards say which (and open it on the package's position).
        index = self._package_index()
        if any(t["id"] in index for t in tasks):
            for row in [*brief, *((decision or {}).get("tasks") or [])]:
                entry = index.get(row.get("id"))
                if entry:
                    on = self._package_subject(entry["package"])
                    row["package"] = {"id": entry["package"]["id"], "name": entry["package"]["name"],
                                      "subject": self._subject_brief(on)}
        hidden, consequence = rcm_decisions.mode_consequence(fm)
        # A decision the diagram wouldn't make now is kept, with a word saying so; one that
        # breaks the rules needs a look before it counts as decided (needs_review).
        said, needs_review = rcm_decisions.review(
            consequence, (decision or {}).get("outcome"),
            [o["outcome"] for o in (decision or {}).get("outcomes") or []], hidden=hidden, tasks=len(tasks))
        return {
            "id": fm["id"], "text": fm["text"], "effects": fm.get("effects") or "",
            "notes": mode_notes(fm.get("notes"), fm.get("decision_notes")),
            "hidden": hidden, "consequence": consequence, "decision": decision,
            # What one failure costs (failure_costs.py): its own figures, else its class's.
            "costs": {k: fm.get(k) for k in _failure_costs.FIELDS},
            **({"advice": said} if said else {}),
            **({"needs_review": True} if needs_review and decision else {}),
            # Its tasks whether or not it's decided yet (a task linked before the decision).
            "tasks": brief,
            "ad_hoc": bool(fm.get("ad_hoc")),
            # Words an earlier failure mode kept for its function and failure (before
            # functions were on the positions): a hint for where it belongs.
            "was_under": " › ".join(x for x in (fm.get("function"), fm.get("failure")) if x) or None,
            # Its FME(C)A: the scored fields (null when not set) with rpn, ap and cm
            # worked out on the read, never stored.
            **fmea.mode_fields(fm),
        }

    def failure_mode_rcm(self, mode_id: str) -> dict:
        """One failure mode's RCM in full, for a reader that has only its id (an
        agent): its words, consequence, decision and tasks (rcm_mode), where it
        sits (position, functional failure and function; a mode directly under a
        function has the function and no functional failure; or none) and the
        tasks on its position or above that could serve it too (available)."""
        fm, position = self._live_mode(mode_id)
        tasks = self.mode_tasks(mode_id)
        ffs = [ff for ff in self.s.inn(self.org, mode_id, "CAUSED_BY") if not ff.get("removed")]
        ff = fn = None
        if ffs:
            ff = self._ff_view(ffs[0])
            fns = self.s.inn(self.org, ffs[0]["id"], "FAILS_AS")
            fn = {"id": fns[0]["id"], "text": fns[0]["text"]} if fns else None
        else:
            direct = self._direct_under(mode_id)
            if direct:
                node = self._get(direct, "Function")
                fn = {"id": node["id"], "text": node["text"]}
        return {**self.rcm_mode(mode_id), "position": tasks["position"], "functional_failure": ff,
                "function": fn, "available": tasks["available"]}

    def rcm_mode(self, mode_id: str) -> dict:
        fm = self._get(mode_id, "FailureMode")
        return self._rcm_mode_view(fm, self._mode_tasks(mode_id, fm), lambda tid: self._shared_with(tid, mode_id))

    def _rcm_index(self) -> dict:
        """The whole RCM spine read in bulk (a fixed number of store reads): per
        position its live functions, failure modes and, per mode, its functional
        failure and task."""
        s, org = self.s, self.org
        fns = {f["id"]: f for f in s.nodes(org, "Function") if not f.get("removed")}
        ffs = {f["id"]: f for f in s.nodes(org, "FunctionalFailure") if not f.get("removed")}
        modes = {m["id"]: m for m in s.nodes(org, "FailureMode") if not m.get("merged_into") and not m.get("retired")}
        tasks = {t["id"]: t for t in s.nodes(org, "Task") if not t.get("retired")}
        fns_of: dict[str, list] = {}
        fn_pos: dict[str, str] = {}
        for src, dst in s.pairs(org, "PERFORMS"):
            if dst in fns:
                fns_of.setdefault(src, []).append(fns[dst])
                fn_pos[dst] = src
        ffs_of: dict[str, list] = {}
        ff_fn: dict[str, str] = {}
        for src, dst in s.pairs(org, "FAILS_AS"):
            if dst in ffs and src in fns:
                ffs_of.setdefault(src, []).append(ffs[dst])
                ff_fn[dst] = src
        modes_of: dict[str, list] = {}
        for src, dst in s.pairs(org, "CAN_FAIL_AS"):
            if dst in modes:
                modes_of.setdefault(src, []).append(modes[dst])
        ff_of: dict[str, str] = {}
        own: dict[str, list] = {}
        for src, dst in s.pairs(org, "CAUSED_BY"):
            if src in ffs and dst in modes:
                ff_of[dst] = src
                own.setdefault(src, []).append(modes[dst])
        # Modes directly under a function (no functional failure between): the
        # FMEA worksheet's rows, the RCM's "no functional failure yet".
        direct_of: dict[str, str] = {}
        direct: dict[str, list] = {}
        for src, dst in s.pairs(org, "FAILS_DIRECTLY_AS"):
            if src in fns and dst in modes and dst not in ff_of:
                direct_of[dst] = src
                direct.setdefault(src, []).append(modes[dst])
        # The links between functional failures, and where each failure is.
        ff_pos = {ff: fn_pos[fn] for ff, fn in ff_fn.items() if fn in fn_pos}
        causes_of: dict[str, list] = {}
        effects_of: dict[str, list] = {}
        for src, dst in s.pairs(org, "RESULTS_FROM"):
            if src in ff_pos and dst in ff_pos:
                causes_of.setdefault(src, []).append(dst)
                effects_of.setdefault(dst, []).append(src)
        parent: dict[str, str] = {}
        for src, dst in s.pairs(org, "PART_OF"):
            parent.setdefault(src, dst)
        # Every live task serving each mode (its decision's own first), and how
        # many live modes each task serves (for "shared with n").
        # The position each task is on (the RCM tab's drag and drop works out a task's moves from it).
        positions_now = {p["id"] for p in s.nodes(org, "Position")}
        for src, dst in s.pairs(org, "ON"):
            if src in tasks and dst in positions_now:
                tasks[src] = {**tasks[src], "position_id": dst}
        tasks_of: dict[str, list] = {}
        serves: dict[str, int] = {}
        for src, dst in s.pairs(org, "MITIGATES"):
            if src in tasks and dst in modes:
                tasks_of.setdefault(dst, []).append(tasks[src])
                serves[src] = serves.get(src, 0) + 1
        for mode_id, found in tasks_of.items():
            found[:] = self._order_tasks(modes[mode_id], found)
        # Each function's performance standards (its list), and the one each
        # functional failure breaches, with how many breach each standard.
        standards = {st["id"]: st for st in s.nodes(org, "Standard") if not st.get("removed")}
        standards_of: dict[str, list] = {}
        for src, dst in s.pairs(org, "HELD_TO"):
            if src in fns and dst in standards:
                standards_of.setdefault(src, []).append(standards[dst])
        for found in standards_of.values():
            found.sort(key=lambda st: (st.get("order") or 0, str(st.get("text") or "").lower(), st["id"]))
        breach_of: dict[str, dict] = {}
        breached: dict[str, int] = {}
        for src, dst in s.pairs(org, "BREACHES"):
            if src in ffs and dst in standards:
                breach_of[src] = {"id": dst, "text": standards[dst].get("text") or ""}
                breached[dst] = breached.get(dst, 0) + 1
        docs_of: dict[str, list] = {}  # function -> its documents (the working's PDFs)
        on_fns = [(src, dst) for src, dst in s.pairs(org, "OF") if dst in fns]
        if on_fns:
            docs = {d["id"]: d for d in s.nodes(org, "Document") if not d.get("removed")}
            for src, dst in on_fns:
                if src in docs and dst in fns:
                    docs_of.setdefault(dst, []).append(docs[src])
        order = lambda x: (x.get("order") or 0, x["text"].lower())  # noqa: E731
        for d in (fns_of, ffs_of, modes_of, own, direct):
            for v in d.values():
                v.sort(key=order)
        for v in docs_of.values():
            v.sort(key=lambda d: (d["title"].lower(), d["id"]))
        return {"functions": fns_of, "failures": ffs_of, "modes": modes_of, "ff_of": ff_of, "tasks_of": tasks_of,
                "serves": serves, "documents": docs_of, "standards_of": standards_of, "breach_of": breach_of,
                "breached": breached, "direct_of": direct_of, "direct": direct,
                "own": own, "mode": modes, "ff": ffs, "fn": fns, "ff_fn": ff_fn, "ff_pos": ff_pos,
                "causes_of": causes_of, "effects_of": effects_of, "parent": parent,
                "positions": {p["id"]: p for p in s.nodes(org, "Position")}, "memo": {}}

    @staticmethod
    def _analysed(index: dict, position_id: str) -> bool:
        """A position is analysed when it has at least one function, each function
        has at least one functional failure, each functional failure is covered
        (its own failure modes decided and the lower failures it results from
        covered in turn, at least one of either: _rcm_covered), and every failure
        mode on the position (under a functional failure or not) has a decision.
        A position with no functions (a parent that only groups others, too) is
        not analysed; nor is one with a function that has failure modes directly
        under it and no functional failure yet (an FMEA row the RCM hasn't
        finished: the function has no functional failure, so it fails the check
        above whatever else is there)."""
        fns = index["functions"].get(position_id)
        if not fns:
            return False
        modes = index["modes"].get(position_id, [])
        if not all(m.get("outcome") for m in modes):
            return False
        for fn in fns:
            ffs = index["failures"].get(fn["id"], [])
            if not ffs or not all(_rcm_covered(index, ff["id"]) for ff in ffs):
                return False
        return True

    def _position_rcm(self, index: dict, pid: str, full: bool = True) -> dict:
        ff_of, direct_of, tasks_of = index["ff_of"], index["direct_of"], index["tasks_of"]
        by_ff: dict[str, list] = {}
        by_fn: dict[str, list] = {}
        unassigned = []
        views = []
        for fm in index["modes"].get(pid, []):
            view = self._rcm_mode_view(fm, tasks_of.get(fm["id"], []), _shares(index, fm["id"]))
            views.append(view)
            if fm["id"] in ff_of:
                by_ff.setdefault(ff_of[fm["id"]], []).append(view)
            elif fm["id"] in direct_of:
                by_fn.setdefault(direct_of[fm["id"]], []).append(view)
            else:
                unassigned.append(view)
        functions = []
        for fn in index["functions"].get(pid, []):
            failures = [{**self._ff_view(ff, index["breach_of"].get(ff["id"])), "modes": by_ff.get(ff["id"], []),
                         **_rcm_links(index, ff["id"])}
                        for ff in index["failures"].get(fn["id"], [])]
            docs = index["documents"].get(fn["id"], [])
            functions.append({**self._function_view(fn, full, index["standards_of"].get(fn["id"], []), index["breached"]),
                              "failures": failures,
                              # The modes directly under it (no functional failure yet), in order.
                              "modes": by_fn.get(fn["id"], []),
                              "documents": [self._document_view(d, self._DOCUMENT_FIELDS) if full else
                                            {"id": d["id"], "title": d["title"], "size": d.get("size")}
                                            for d in docs]})
        return {"functions": functions, "unassigned": unassigned, "analysed": self._analysed(index, pid),
                "fmea": fmea.position_summary(views)}

    def rcm_all(self, within: str | None = None, evidence_ids=None, shared: bool = False) -> dict:
        """The RCM of every live position that has any (functions or failure
        modes), for the asset tree's RCM tab: each position's functions ›
        functional failures › failure modes and its unassigned modes, read in
        bulk. Evidence statuses are added by the caller (rcm_graph.resolve).
        parents: {position id: the position it sits in, or None} for each
        position listed and every position above one, so a position's rollup
        can count what's inside it (a position carried by an item counts as a
        top: the asset tree places it through the item's fitment). With
        ``within`` (one asset, as positions_inside reads it): that asset's
        positions alone, the parents stopping at its edge. names: {position id: its
        name} for every position in parents, so a list can say where each one is
        (the RCM studies page's "Pumping station › Pump 1").
        evidence_ids (a set of model ids): only the positions with a failure mode whose decision
        links one of them, each read exactly as without it (what
        "What changed" needs); the parents and names then cover just those."""
        # The graph alone: kept until it changes (read_cache.py).
        from backend.maintenance.read_cache import cached

        # shared: the kept read itself, not a copy, for a caller that only reads it
        # (the rollup, What changed): never change what it returns.
        ids = frozenset(evidence_ids) if evidence_ids is not None else None
        return cached(self.s, ("rcm_all", self.org, within, ids), lambda: self._rcm_all(within, evidence_ids),
                      frozen=shared)

    def _rcm_all(self, within: str | None, evidence_ids) -> dict:
        keep = self.positions_inside(within) if within is not None else None
        index = self._rcm_index()
        out = []
        live = {}
        for p in self.s.nodes(self.org, "Position"):
            pid = p["id"]
            if p.get("retired") or (keep is not None and pid not in keep):
                continue
            live[pid] = p
            if not (index["functions"].get(pid) or index["modes"].get(pid)):
                continue
            if evidence_ids is not None and not self._links_evidence(index["modes"].get(pid, []), evidence_ids):
                continue
            # Lean: a working's preview, never its full text (that's per position, or function()).
            out.append({"id": pid, "name": p["name"], "depth": 0, **self._position_rcm(index, pid, full=False)})
        out.sort(key=lambda x: x["id"])
        part_of: dict[str, str] = {}
        for src, dst in self.s.pairs(self.org, "PART_OF"):
            part_of.setdefault(src, dst)
        parents: dict[str, str | None] = {}
        for p in out:
            pid = p["id"]
            while pid is not None and pid not in parents:
                up = part_of.get(pid)
                parents[pid] = up if up in live else None
                pid = parents[pid]
        names = {pid: live[pid]["name"] for pid in parents if pid in live}
        return {"positions": out, "parents": parents, "names": names}

    @staticmethod
    def _links_evidence(modes: list, evidence_ids) -> bool:
        """Whether any of these failure modes is decided with the evidence of one of ``evidence_ids``
        (the decision's own evidence, as _decision_of reads it from the mode)."""
        for fm in modes:
            ev = fm.get("evidence")
            if fm.get("outcome") and isinstance(ev, dict) and ev.get("id") in evidence_ids:
                return True
        return False

    def rcm_worksheet(self, position_id: str, scope: str = "below", limit: int = 2000) -> dict:
        """A position's RCM, read from the graph: for the position (scope "this")
        or it and every position inside it (scope "below", the default; at most
        ``limit`` positions, depth first as the tree shows them), each position's
        functions › functional failures › failure modes, with each mode's decision
        and task, and the modes under no functional
        failure yet (unassigned). Evidence statuses are added by the caller
        (rcm_graph.resolve): they need the saved models and analyses."""
        if scope not in ("below", "this"):
            raise Invalid("scope is below (this position and everything inside it) or this.")
        root = self._get(position_id, "Position")
        index = self._rcm_index()
        order: list[tuple[str, int]] = [(position_id, 0)]
        names = {position_id: root["name"]}
        descriptions = {position_id: root.get("description") or ""}
        if scope == "below":
            rows = self._tree_read()["positions"]
            kids, _ = self._tree_rollup(rows)
            order, stack, seen = [], [(position_id, 0)], set()
            while stack:
                pid, depth = stack.pop()
                if pid in seen:
                    continue
                seen.add(pid)
                order.append((pid, depth))
                stack.extend((c, depth + 1) for c in reversed(kids.get(pid, [])))
            names = {pid: (rows[pid]["name"] if pid in rows else root["name"]) for pid, _ in order}
            descriptions = {pid: (self.s.node(self.org, pid) or {}).get("description") or ""
                            for pid, _ in order[:1]}
        truncated = len(order) > limit
        out = []
        for pid, depth in order[:limit]:
            out.append({"id": pid, "name": names[pid], "depth": depth,
                        "description": descriptions.get(pid, ""), **self._position_rcm(index, pid)})
        design = self._design_root_of(position_id)
        return {"position": {"id": root["id"], "name": root["name"], "tag": root.get("tag") or "",
                             # A product's design: the revision this is, for what's printed and handed over.
                             **({"rev": design["design"].get("rev") or ""} if design else {}),
                             "inside": [a["name"] for a in self._position_path(position_id) if a["kind"] == "Position"]},
                "today": self.today(), "scope": scope, "positions": out,
                "truncated": truncated, "total_positions": len(order)}
