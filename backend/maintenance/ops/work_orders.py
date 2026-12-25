"""Maintenance: work orders."""

from __future__ import annotations

import logging

from backend.maintenance.action_causes import cause_of
from backend.maintenance.store import new_id
from backend.maintenance.core.dates_costs import _end_reason, _flag_value, date_text
from backend.maintenance.core.errors import Invalid, work_management_on
from backend.maintenance.core.helpers import _day, _dicts, _list, _text, _with_first, derived_title, shortened
from backend.maintenance.core.measurements import _subject
from backend.maintenance.core.terms import ACTION_KINDS, FINDINGS, OPEN_STATUSES, WORK_ORDER_TYPES
from backend.maintenance.projectors.records import stock_id
from backend.maintenance.core import limits as _limits

# The same logger as service.py, where these methods were until Dec 2026: its log lines keep their name.
logger = logging.getLogger("backend.maintenance.service")


class WorkOrderOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: work orders."""

    # ---- work orders ------------------------------------------------------------------

    _last_number: int | None = None  # the last this Maintenance gave out

    def _next_number(self) -> int:
        """The next work order's number, from the event log's counter (so two server processes sharing
        one log never give out the same number), seeded from the highest in the graph: read once for
        a run that raises thousands, since every number after the first comes from the counter."""
        highest = self._last_number
        if highest is None:
            highest = max((w.get("number", 0) for w in self.s.nodes(self.org, "WorkOrder")), default=0)
        self._last_number = self.s.next_number(self.org, "WorkOrder", highest)
        return self._last_number

    SUBJECT_KINDS = ("position", "item", "location")

    def _subject_ref(self, what: str, position_id=None, item_id=None, location_id=None,
                     live_position: bool = True) -> tuple[dict, dict]:
        """What a task or work order is on, from a request: exactly one of a position,
        an item or a location. Returns the node and the payload naming it (a position's
        as position_id, as events always have; an item's or a location's as subject)."""
        given = [(k, v) for k, v in (("position", position_id), ("item", item_id), ("location", location_id))
                 if v not in (None, "")]
        if len(given) != 1:
            names = "position_id or item_id" if what == "signal channel" else "position_id, item_id or location_id"
            raise Invalid(f"Say what the {what} is on: exactly one of {names}.")
        kind, ref = given[0]
        node = self._get(str(ref), kind.capitalize())
        if kind == "position":
            if live_position and node.get("retired"):
                raise Invalid("That position has been retired.")
            return node, {"position_id": node["id"]}
        if node.get("retired"):
            raise Invalid(f"{node['name']} has been retired: restore it first.")
        if kind == "location":
            self._guard_design_location(node, "tasks or work")
        return node, {"subject": {"kind": kind, "id": node["id"]}}

    def _round(self, location_id: str) -> list[dict]:
        """A round's lines: one per position at a location (or a location inside it),
        set on it or inherited, by path (at most MAX_LOCATION_POSITIONS)."""
        rows = []
        for position, _, _ in self._positions_at(self._location_ids_in(location_id)):
            path = " › ".join([a["name"] for a in self._position_path(position["id"])] + [position["name"]])
            rows.append({"position_id": position["id"], "text": shortened(path)[0]})
        return sorted(rows, key=lambda r: r["text"].lower())[:_limits.MAX_LOCATION_POSITIONS]

    def open_work_order(self, position_id: str | None, title, type="corrective", task_id=None, due=None,
                        notes="", trade=None, item_id=None, location_id=None, include_positions=None,
                        opened=None, claim=None) -> dict:
        """Open a work order on a position, an item (it follows the item: a calibration, a
        certificate, an overhaul) or a location (a round, an area inspection): exactly one.
        From a task with no subject given, the task's. trade: who may do the work ("licensed
        electrician"); from a task, the task's trade unless one is given. include_positions
        (a location's work order): a checklist line for each position there, to walk down
        (by default, as the task says).

        From a task with no title given (or the task's own name), the title is the task's
        name, shortened to fit when it's long, with the full name at the top of the notes.
        ``opened`` (not a tool argument): the day it opened, when not today (a task raised by a
        reading opens on the reading's day). ``claim`` (not a tool argument): called with the new
        work order's id once the request is checked, just before it opens; it raises to stop it
        (follow_ups.py)."""
        self._need_work_management()
        task = self._get(task_id, "Task") if task_id else None
        if task and str(title or "").strip() in ("", str(task.get("name") or "").strip()):
            title, full = derived_title(task.get("name") or "Task")
            notes = _with_first(full, _text(notes, "notes"))
        if task and not any((position_id, item_id, location_id)):
            subject = _subject(self.s, self.org, task)
            kind = subject["label"].lower()
            position_id, item_id, location_id = [subject["id"] if kind == k else None for k in self.SUBJECT_KINDS]
        node, ref = self._subject_ref("work order", position_id, item_id, location_id, live_position=False)
        if node["label"] == "Position" and node["id"] in self._design_ids():
            raise Invalid(f"{node['name']} is in a product's design: work is done on the items built from it. "
                          "Open the work order on one of them.")
        if type not in WORK_ORDER_TYPES:
            raise Invalid(f"The type is one of {', '.join(WORK_ORDER_TYPES)}.")
        if include_positions is None:
            include_positions = bool(task and task.get("include_positions"))
        include_positions = _flag_value(include_positions, "include_positions")
        if include_positions and node["label"] != "Location":
            raise Invalid("Only a location's work order (a round) can list the positions there.")
        trade = _text(trade, "trade")
        wid = new_id()
        if claim is not None:
            claim(wid)
        self._emit("work_order.opened", {
            "id": wid, "number": self._next_number(), "title": _text(title, "title", required=True),
            "type": type, **ref, "task_id": task_id or None,
            "due": _day(due, "due date") if due else None, "notes": _text(notes, "notes"),
            "on": opened or self.today(),
        } | ({"trade": trade} if trade else {})
          | ({"round": self._round(node["id"])} if include_positions else {}))
        self.note_visit(wid, task=task)
        self._copy_needs(wid, [task] if task else [])
        self._give_usual(wid, task)
        return self.work_order(wid)

    def generate(self, horizon_days: int = 30, location_id: str | None = None) -> dict:
        """A work order for every task due within the horizon that has none open, on the
        task's subject: its position, its item (wherever it is) or its location.

        Each task stands alone: one that can't have its work order is skipped, and the
        others still get theirs. Returns {work_orders, skipped: [{task: {id, name}, why}]}.
        A request that can't be done as asked (Invalid) is the workspace's to fix and is
        only reported; anything else is also logged as an error, for us to look at.

        Work packages first (a workspace with any): each active top package whose next
        visit is within the horizon and has no work order open gets one, with a line per
        task due on that visit; one still open gets the tasks due on the visits since as
        lines instead. Their work orders are in work_orders too; the result adds packages
        (the visits raised), lines_added, packages_skipped and packages_covered (the visits not
        raised, as a bigger package's covers them: visits_meet.py). Every task in an active
        package is then left to it.

        location_id: only the work in that area (a site and the places inside it): tasks
        whose work is there, and packages on a position or place there."""
        if not work_management_on(self):
            # Work orders off: nothing is raised, by hand or by the daily run.
            return {"work_orders": [], "skipped": []}
        made, skipped = [], []
        inside = None
        if location_id not in (None, ""):
            self._get(str(location_id), "Location")
            inside = set(self._location_ids_in(str(location_id)))

        def there(subject) -> bool:
            where = subject and self._wo_area(subject)
            return bool(where) and where["id"] in inside
        packaged = bool(self.s.nodes(self.org, "WorkPackage"))
        members: set = set()
        if packaged:
            raised = self._generate_packages(
                horizon_days, None if inside is None else (lambda p: there(self._package_subject(p))))
            made += raised["work_orders"]
            # Every task in an active package goes on its work orders; a paused one's are held.
            members = {tid for tid, entry in self._package_index().items() if entry["active"] or entry["held"]}
        for task in self.tasks_to_raise(horizon_days):
            if task["id"] in members and task.get("due_by") != "own_job":
                continue  # on its package's visits (own_job: none fits, restart_visits.py)
            if task["open_work_order"] or not task.get("subject"):
                continue
            if inside is not None and not (task.get("location") and task["location"]["id"] in inside):
                continue
            try:
                made.append(self.open_work_order(None, None, type="preventive", task_id=task["id"],
                                                 due=task["next_due"]))
            except Invalid as err:
                logger.warning("maintenance: no work order for task %s in %s: %s", task["id"], self.org, err)
                skipped.append({"task": {"id": task["id"], "name": shortened(task["name"])[0]}, "why": str(err)})
            except Exception:  # noqa: BLE001 - one task's trouble mustn't stop the others
                logger.exception("maintenance: work order for task %s in %s failed", task["id"], self.org)
                skipped.append({"task": {"id": task["id"], "name": shortened(task["name"])[0]},
                                "why": "Something went wrong opening its work order. We've been told; "
                                       "the other tasks went ahead."})
        out = {"work_orders": made, "skipped": skipped}
        if packaged:
            out |= {"packages": raised["visits"], "lines_added": raised["lines_added"],
                    "packages_skipped": raised["skipped"], "packages_covered": raised["covered"]}
        return out

    def generate_work_orders(self, horizon_days: int = 30, location_id: str | None = None) -> list[dict]:
        """The work orders generate() opened (its skipped tasks aside)."""
        return self.generate(horizon_days, location_id)["work_orders"]

    def _work_position(self, subject: dict) -> str | None:
        """The position a work order's work is done at: its own, or for an item's, the
        position the item is fitted to now (None: not fitted, or a location's)."""
        if subject["label"] == "Position":
            return subject["id"]
        if subject["label"] == "Item":
            fitment = self._current_fitment_of_item(subject["id"])
            return fitment and self.s.out(self.org, fitment["id"], "AT")[0]["id"]
        return None

    def close_work_order(self, work_order_id: str, actions=(), on=None, notes="", readings=(),
                         not_done=(), restarts=None, rehearse=None, count_from_done=(), legal=()) -> dict:
        """Close a work order with what was done. Replacements end the fitted
        item's fitment and start the new one's. An action may name a catalogue
        part used doing it (part_id, quantity, from_location_id: issued from stock
        there): for a replacement with no other item given, the new item is made
        from the part.

        On an item's work order, a replacement and a failure mode are at the
        position the item is fitted to now (refused when it isn't fitted); on a
        location's (a round), there's no position, so only repair, inspect and other.

        A work package's work order: each task line ticked is done (renewed); each
        line not ticked must be in not_done ([{task_id, reason}]): it's taken off the
        work order (work_order.task_released), isn't renewed, and goes on the next. An
        action may name position_id, one of its lines' positions: a replacement or a
        failure found there is recorded at that position.

        Any work order on a position: an action's position_id may also be a position
        inside it (the seal inside the pump whose check this is), so a finding or a
        replacement is recorded on the thing that failed. An inspection that finds the
        fitted item failed records when it was last known good (fitment.found_failed):
        its life is then interval censored, between that check and the finding.

        A replacement's new item given only by its serial (no name, no part) is named
        after what it replaces: the outgoing item's part, its name, else the position's
        class or name.

        ``restarts`` {also_did, choices, cancel}: planned tasks this job did as well, and how what
        it restarts is settled (restart_links.py; ``rehearse``: its preview's).

        ``count_from_done``: ids of its tasks (or ones it also did) on the plan's dates whose next one is
        to count from the day this was done instead, from now on (plan_dates.py).

        ``legal`` [{task_id, who, result, number, expires}]: who inspected each task required by law, with what
        result and certificate. Never needed to close: what's left out can be given later (legal_results.py)."""
        self._need_work_management()
        wo = self._get(work_order_id, "WorkOrder")
        if wo["status"] not in OPEN_STATUSES:
            raise Invalid("This work order is already closed.")
        day = _day(on, today=self.today())
        change = {"do": "work_orders.close", "args": {
            "work_order_id": work_order_id, "actions": list(actions or ()), "on": day, "notes": notes,
            "readings": list(readings or ()), "not_done": list(not_done or ()),
            **({"restarts": restarts} if restarts else {}),
            **({"count_from_done": list(count_from_done)} if count_from_done else {}),
            **({"legal": list(legal)} if legal else {})}}
        subject = self.s.out(self.org, work_order_id, "ON")[0]
        position_id = self._work_position(subject)
        actions, readings = _dicts(actions, "actions"), _dicts(readings, "readings")
        released = self._not_done(wo, not_done)
        as_done = self._counted_as_done(work_order_id, count_from_done, restarts)
        said = _dicts(legal or (), "legal answers")
        said = self._legal_answers(wo, said, day, self._legal_tasks(
            wo, self._did_too(restarts), {x.get("task_id") for x in said} if self.correcting == wo["id"] else ()), released) if said else {}
        # Problems marked during the visit are recorded now, after the actions given, each at
        # its line's position, through the same action recording.
        actions += [{**c["mark"]["finding"], **({"position_id": c["position_id"]} if c.get("position_id") else {})}
                    for c in wo.get("checklist") or []
                    if c.get("task_id") and not c.get("step") and self._line_state(c) == "problem"
                    and (c.get("mark") or {}).get("finding")]
        line_positions = {line["position_id"] for line in wo.get("lines") or [] if line.get("position_id")}
        inside_memo: list = []

        def inside(pid: str) -> bool:
            """Whether pid is a position inside the work order's own position or one of its lines'."""
            if not inside_memo:
                found: set = set()
                for top in {position_id, *line_positions} - {None}:
                    found |= set(self._report_scope(top))
                inside_memo.append(found)
            return pid in inside_memo[0]

        # Check everything before writing anything.
        plans, issues, per_jobs, found_failed = [], {}, {}, {}

        def per_job_at(pid):
            if pid not in per_jobs:
                per_jobs[pid] = {self.s.out(self.org, x["id"], "LISTS")[0]["id"]: x["quantity"]
                                 for x in (self._listings_at(pid) if pid else [])}
            return per_jobs[pid]

        for a in actions:
            kind = a.get("kind")
            if kind not in ACTION_KINDS:
                raise Invalid(f"An action is one of {', '.join(ACTION_KINDS)}.")
            at = position_id
            if a.get("position_id") not in (None, ""):
                at = str(a["position_id"])
                if at != position_id and at not in line_positions and not inside(at):
                    raise Invalid("An action's position_id is one of the positions on this work order's lines, or "
                                  "a position inside one (maintenance get.work_order: line_positions)."
                                  if line_positions else
                                  "An action's position_id is this work order's position or a position inside it "
                                  "(maintenance get.work_order: inside_positions)." if position_id else
                                  "An action's position_id goes with a work order on a position (or a work "
                                  "package's, at one of its lines' positions); this one is on a location.")
                if self.s.node(self.org, at, "Position") is None or self.s.node(self.org, at).get("retired"):
                    raise Invalid("That position has been retired: record the work where the item is now.")
            per_job = per_job_at(at)
            if at is None and (kind == "replace" or a.get("failure_mode_id") or a.get("failure_mode_text")):
                raise Invalid(self._no_position_why(subject, kind) + (
                    " On a work package's work order, name the line's position_id." if line_positions else ""))
            if kind == "replace":
                self._not_a_design(at)
            fm = at and self._mode_ref(at, a.get("failure_mode_id") or None, a.get("failure_mode_text"))
            # A replacement says why the old item came out: reason failure (its mode named or
            # not known), planned or other. Not given: a failure if a mode is named, else planned.
            if kind == "replace":
                a = {**a, "reason": _end_reason(a.get("reason"), fm)}
            elif a.get("reason") not in (None, ""):
                raise Invalid("Only a replacement takes a reason (failure, planned or other).")
            cause_of(a)  # why it failed, when it says (action_causes.py)
            finding = a.get("finding") or None
            if kind == "inspect" and finding not in FINDINGS:
                raise Invalid("An inspection's finding is ok, degraded or found_failed.")
            used = None
            if a.get("part_id"):
                pt = self._get(a["part_id"], "Part")
                qty = self._amount(a.get("quantity") or per_job.get(pt["id"], 1), "quantity", allow_none=False)
                if qty <= 0:
                    raise Invalid("The quantity must be more than 0.")
                if a.get("from_location_id"):
                    self._get(a["from_location_id"], "Location")
                    key = (pt["id"], a["from_location_id"])
                    issues[key] = issues.get(key, 0) + qty
                    held = (self.s.node(self.org, stock_id(*key)) or {}).get("quantity", 0)
                    if issues[key] > held and not self._counted_since(*key, day):
                        raise Invalid(f"There are only {held:g} of {pt['part_number']} in stock there.")
                used = (pt, qty, a.get("from_location_id") or None)
                if kind == "replace" and not a.get("item_id"):
                    new_item = a.get("new_item") or {}
                    a = {**a, "new_item": {**new_item, "name": new_item.get("name") or pt["name"],
                                           "part_number": new_item.get("part_number") or pt["part_number"],
                                           "manufacturer": new_item.get("manufacturer") or pt.get("manufacturer", ""),
                                           "part_id": pt["id"]}}
            elif a.get("from_location_id"):
                raise Invalid("Stock is issued from the catalogue: give the part_id.")
            if kind == "replace" and not a.get("item_id") and not (a.get("new_item") or {}).get("name") \
                    and any(str(v or "").strip() for v in (a.get("new_item") or {}).values()):
                # A serial (or a part number, a maker) typed with no name: the new item is still made,
                # named after what it replaces, so what was typed is never dropped.
                a = {**a, "new_item": {**a["new_item"], "name": self._replacement_name(at)}}
            if kind == "replace" and not (a.get("item_id") or (a.get("new_item") or {}).get("name")) \
                    and not self.current_fitment(at):
                raise Invalid("A replacement needs the item that went in.")
            if kind == "inspect" and finding == "found_failed" and at and at not in found_failed:
                current = self.current_fitment(at)
                if current:
                    found_failed[at] = (current, self._last_good_check(work_order_id, current, at, day))
            plans.append((kind, fm, finding, a, used, at))
        for at in {position_id, *(p[5] for p in plans)}:
            current = at and self.current_fitment(at)
            if current and day < current["from"]:
                raise Invalid("The work can't be done before the fitted item went in.")
        reading_plans = self._work_order_reading_plans(wo, readings, day)
        restart_plan = self._close_restarts(wo, day, released, [
            (kind, at, finding, kind == "replace" and bool(a.get("item_id") or (a.get("new_item") or {}).get("name")))
            for kind, _, finding, a, _, at in plans], restarts, preview=rehearse is not None)

        def write(_approval: str | None) -> dict:
            with self._as_one_close():  # so a close put right later knows what was part of it (close_events.py)
                return self._record_close(wo, day, position_id, plans, reading_plans, found_failed, released, notes,
                                          as_done, restart_plan, rehearse, said)

        if wo["id"] in self.replacing:  # a replacement, recorded as a job opened and closed at once
            self.settled.add("close_job")
            return write(None)
        # An approval rule may ask for somebody's yes before a job is closed (approvals/gate.py).
        parts = sum((used[0].get("unit_cost") or 0) * used[1] for *_, used, _ in plans if used)
        done = [f"{len(plans)} action{'s' if len(plans) != 1 else ''} recorded"] if plans else []
        return self.decide_one("close_job", {
            "work_order_ids": [wo["id"]], "cost": self.cost_for_everyone(wo["id"]) + parts, "private_labour": self.private_labour(wo["id"]),
            "job_type": wo.get("type"), "says": [", ".join([f"Close job #{wo['number']} “{wo['title']}”, done "
                                                            f"{date_text(day, 'exact')}", *done]), *self._legal_says(said)]},
            change, wo["id"], write)

    def _record_close(self, wo: dict, day: str, position_id: str | None, plans: list, reading_plans: list,
                      found_failed: dict, released: dict, notes, as_done, restart_plan: dict,
                      rehearse: dict | None, legal: dict[str, dict]) -> dict:
        """Write a close that close_work_order has checked."""
        work_order_id = wo["id"]
        for task_id in as_done:
            self.set_task_counts_from(task_id, "done")
        planned = self.plan_visits(work_order_id, restart_plan["credited"])
        # Meter readings and settings taken during the work go in first, so a task by
        # use records the reading it was done at.
        self._record_planned_readings(reading_plans)

        for kind, ref, finding, a, used, at in plans:
            # A mode named in words is found, or added, as the action is recorded.
            fm = at and self._mode_id(at, ref)
            ends = starts = on_fitment = None
            if kind == "replace":
                current = self.current_fitment(at)
                if current:
                    self._emit("item.removed", {"fitment_id": current["id"], "on": day,
                                                "reason": a["reason"],
                                                "failure_mode_id": fm})
                    ends = current["id"]
                if a.get("item_id") or (a.get("new_item") or {}).get("name"):
                    iid = self._item_from(a.get("item_id"), a.get("new_item"))
                    starts = new_id()
                    self.note_done_before_fit(at, day)  # keep tasks read it back (restart.py)
                    self._emit("item.fitted", {"fitment_id": starts, "item_id": iid,
                                               "position_id": at, "on": day,
                                               "task_readings": self._renewal_readings(at, day)})
            elif at:
                fitted = self.current_fitment(at)
                on_fitment = fitted and fitted["id"]
            action_id = new_id()
            if kind == "inspect" and finding == "found_failed" and at in found_failed:
                on_fitment = found_failed[at][0]["id"]
            self._emit("action.recorded", {
                "id": action_id, "work_order_id": work_order_id, "kind": kind, "finding": finding,
                "failure_mode_id": fm, "notes": _text(a.get("notes"), "notes"), "on": day,
                "ends": ends, "starts": starts, "on_fitment": on_fitment,
            })
            if a.get("cause"):
                self._emit("action.cause_set", {"id": action_id, "cause": a["cause"]})
            if kind == "inspect" and finding == "found_failed" and at in found_failed:
                fitment, last_good = found_failed.pop(at)
                self._emit("fitment.found_failed", {"fitment_id": fitment["id"], "position_id": at, "on": day,
                                                    "last_good": last_good, "action_id": action_id,
                                                    "work_order_id": work_order_id})
            if used:
                pt, qty, from_location_id = used
                self.add_part_used(work_order_id, part_id=pt["id"], quantity=qty, from_location_id=from_location_id,
                                   note="fitted as the replacement" if kind == "replace" else "", on=day)
        task_readings = self._renewal_readings(position_id, day) if position_id else {}
        # An item's task by use records the use the item had had by today (its own
        # counter's reading, or its use where it was fitted).
        for task in self.s.out(self.org, work_order_id, "FOR"):
            if (_subject(self.s, self.org, task) or {}).get("label") == "Item":
                value = self._task_reading(task, day)
                if value is not None:
                    task_readings[task["id"]] = value
        # Lines not done come off first, so the close renews only the tasks done.
        for task_id, reason in released.items():
            self._emit("work_order.task_released", {"id": work_order_id, "task_id": task_id, "reason": reason,
                                                    "on": day, "visit_on": wo.get("visit_on") or day})
            task_readings.pop(task_id, None)
        self._say_legal(wo, legal, day)
        self._emit("work_order.closed", {"id": work_order_id, "on": day, "notes": _text(notes, "notes"),
                                         "task_readings": task_readings,
                                         **({"corrects": True} if self.correcting == work_order_id else {})})
        self.note_done_for(planned, day)
        done = self._apply_restarts(restart_plan | {"was_due": planned}, rehearse)
        self.met_at_close(wo["id"])  # the visits of other packages it covered (visits_meet_work.py)
        return self.work_order(work_order_id) | done

    def _replacement_name(self, position_id: str | None) -> str:
        """A name for a new item given only by its serial: the outgoing item's part, else
        its name, else the position's class, else the position's name."""
        current = position_id and self.current_fitment(position_id)
        item = current and self.s.inn(self.org, current["id"], "IN")
        if item:
            part = self._item_part(item[0]["id"])
            if part and part.get("name"):
                return part["name"]
            if item[0].get("name"):
                return item[0]["name"]
        position = position_id and self.s.node(self.org, position_id) or {}
        return (position.get("position_class") or "").strip() or position.get("name") or "Replacement item"

    def _last_good_check(self, work_order_id: str, fitment: dict, at: str, day: str) -> str | None:
        """When the item fitted at ``at`` was last known good, before ``day``: the last time
        a check on this work order (a task on ``at`` or a position it's inside, other than a
        fixed-interval replacement) was done before, or an inspection of this fitment that
        found it OK or degraded, whichever is later, and not before the item went in. None
        when nothing says so: it may have failed any time since it went in."""
        holders = {at, *(a["id"] for a in self._position_path(at))}
        item = self.s.inn(self.org, fitment["id"], "IN")
        if item:
            holders.add(item[0]["id"])
        days = [t["last_done"] for t in self.s.out(self.org, work_order_id, "FOR")
                if t.get("last_done") and t.get("outcome") != "fixed_interval"
                and (_subject(self.s, self.org, t) or {}).get("id") in holders]
        days += [a["on"] for a in self.s.inn(self.org, fitment["id"], "ON")
                 if a["label"] == "Action" and a.get("kind") == "inspect" and a.get("finding") in ("ok", "degraded")]
        days = [d for d in days if fitment["from"] <= d < day]
        return max(days, default=None)

    LINE_STATES = ("todo", "done", "not_done", "problem")

    @staticmethod
    def _line_state(line: dict) -> str:
        """A package work order's task line as marked: the tick decides done or not, the
        saved mark says which kind (a mark the tick no longer matches is ignored)."""
        mark = (line.get("mark") or {}).get("state")
        if line.get("done"):
            return "problem" if mark == "problem" else "done"
        return "not_done" if mark == "not_done" else "todo"

    def _finding_arg(self, finding, line: dict) -> dict:
        """A problem found on a line, checked as close will check it: an action
        ({kind, failure_mode_id or failure_mode_text, finding, new_item / item_id,
        part_id, quantity, from_location_id, notes}) at the line's position."""
        if not isinstance(finding, dict) or not finding:
            raise Invalid("A line marked problem needs its finding: {kind: replace|repair|inspect|other, "
                          "failure_mode_id or failure_mode_text?, finding?: ok|degraded|found_failed, new_item?, "
                          "notes?} (wear: inspect with finding degraded).")
        finding = {k: v for k, v in finding.items() if k != "position_id"}
        kind = finding.get("kind")
        if kind not in ACTION_KINDS:
            raise Invalid(f"A finding's kind is one of {', '.join(ACTION_KINDS)}.")
        if kind == "inspect" and finding.get("finding") not in FINDINGS:
            raise Invalid("An inspection's finding is ok, degraded or found_failed.")
        at = line.get("position_id")
        if at is None and (kind == "replace" or finding.get("failure_mode_id") or finding.get("failure_mode_text")):
            raise Invalid("This line is on a location, not a position: a replacement or a failure mode is recorded "
                          "at a position. Record it as repair, inspect or other, or open a work order on the position.")
        if at:
            self._mode_ref(at, finding.get("failure_mode_id") or None, finding.get("failure_mode_text"))
        if finding.get("part_id"):
            self._get(finding["part_id"], "Part")
        cause_of(finding)
        if finding.get("notes") is not None:
            finding["notes"] = _text(finding["notes"], "notes")
        return finding

    def mark_line(self, work_order_id: str, task_id: str, state: str, reason=None, finding=None) -> dict:
        """Mark a line of a work package's work order during the visit, saved at once (a
        lost signal or a refresh keeps it): done, not_done (reason), problem (done, with a
        finding recorded at that line's position when the work order closes) or todo
        (cleared). Marking again replaces the mark."""
        self._need_work_management()
        wo = self._open_wo(work_order_id)
        if not self.s.out(self.org, work_order_id, "RAISED_FROM"):
            raise Invalid("Lines are marked on a work package's work order. Tick this one's checklist with "
                          "maintenance work_orders.check.")
        if state not in self.LINE_STATES:
            raise Invalid(f"state is one of {', '.join(self.LINE_STATES)}.")
        line = next((c for c in wo.get("checklist") or [] if c.get("task_id") == task_id and not c.get("step")), None)
        if line is None or task_id not in {t["id"] for t in self.s.out(self.org, work_order_id, "FOR")}:
            raise Invalid(f"Task {task_id} isn't a line on this work order (maintenance get.work_order lists them).")
        payload = {"id": work_order_id, "task_id": task_id, "state": state, "on": self.today()}
        if state == "not_done":
            payload["reason"] = _text(reason, "reason", required=True)
        elif reason not in (None, ""):
            raise Invalid("A reason goes with not_done (why it wasn't done); a problem's detail goes in its "
                          "finding's notes.")
        if state == "problem":
            payload["finding"] = self._finding_arg(finding, line)
        elif finding not in (None, {}, ""):
            raise Invalid("A finding goes with state problem.")
        before = {"state": self._line_state(line), **{k: v for k, v in (line.get("mark") or {}).items()
                                                     if k in ("reason", "finding")}}
        now = {"state": state, **{k: payload[k] for k in ("reason", "finding") if k in payload}}
        if before != now:
            self._emit("work_order.line_marked", payload)
        return {**self.work_order(work_order_id), "marked": {"task_id": task_id, **now}, "previous": before}

    def _not_done(self, wo: dict, not_done) -> dict[str, str]:
        """At close, a package work order's lines not done: {task_id: reason}, checked.
        Every task line not ticked must be answered: ticked if done, or listed here."""
        items = _list(not_done, "not_done tasks", self.MAX_PACKAGE_TASKS * 4)
        package_wo = bool(self.s.out(self.org, wo["id"], "RAISED_FROM"))
        if not package_wo:
            if items:
                raise Invalid("not_done is for a work package's work order, whose lines are tasks. This one's "
                              "checklist is steps: close it, or cancel it if the work won't be done.")
            return {}
        on = {t["id"]: t for t in self.s.out(self.org, wo["id"], "FOR")}
        lines = [c for c in wo.get("checklist") or [] if c.get("task_id") and not c.get("step")]
        ticked = {c["task_id"] for c in lines if c.get("done")}
        # Lines already marked not done during the visit (their saved reason), unless given again here.
        saved = {c["task_id"]: c["mark"]["reason"] for c in lines
                 if c["task_id"] in on and self._line_state(c) == "not_done" and (c["mark"].get("reason"))}
        out: dict[str, str] = {}
        for x in items:
            task_id, reason = (x, None) if isinstance(x, str) else (
                (x.get("task_id"), x.get("reason")) if isinstance(x, dict) else (None, None))
            if not task_id:
                raise Invalid("Each of not_done is {task_id, reason}: a task on this work order, and why it "
                              "wasn't done.")
            task_id = str(task_id)
            if task_id not in on:
                raise Invalid(f"Task {task_id} isn't on this work order (maintenance get.work_order lists its lines).")
            if task_id in ticked:
                raise Invalid(f"{on[task_id]['name']} is ticked as done: untick it (maintenance work_orders.check, "
                              "done false) or leave it out of not_done.")
            out[task_id] = _text(reason, "reason", required=True)
        for task_id, reason in saved.items():
            out.setdefault(task_id, reason)
        unanswered = sorted({on[c["task_id"]]["name"] for c in lines
                             if c["task_id"] in on and c["task_id"] not in ticked and c["task_id"] not in out})
        if unanswered:
            raise Invalid(f"Say whether each line not ticked was done: {'; '.join(unanswered[:10])}"
                          f"{' and more' if len(unanswered) > 10 else ''}. Tick it if it was (maintenance "
                          "work_orders.check), or list it in not_done with a reason (it stays due and goes on the "
                          "next work order).")
        return out

    @staticmethod
    def _no_position_why(subject: dict, kind: str) -> str:
        """Why an item's or location's work order can't take a replacement or a failure mode."""
        what = "A replacement" if kind == "replace" else "A failure mode"
        if subject["label"] == "Item":
            return (f"{subject['name']} isn't fitted to a position now. {what} is recorded at a position: "
                    "record this work as repair, inspect or other, with what was found in the notes.")
        return (f"{subject['name']} is a location, not a position. {what} is recorded at a position: record "
                "this round's work as repair, inspect or other, and open a work order on the position for "
                "anything to replace there.")
