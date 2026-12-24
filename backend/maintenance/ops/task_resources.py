"""Maintenance: what each task needs to be done (LSA), and what it costs each time."""

from __future__ import annotations

import logging

from backend.maintenance import task_costs as _task_costs
from backend.maintenance.store import new_id
from backend.maintenance.core.errors import Invalid, _open_work_why, work_management_on
from backend.maintenance.core.helpers import _day, _number, _text
from backend.maintenance.core.limits import MAX_AMOUNT
from backend.maintenance.core.measurements import _short_day, _subject
from backend.maintenance.core.terms import OPEN_STATUSES

# The same logger as service.py, where these methods were until Dec 2026: its log lines keep their name.
logger = logging.getLogger("backend.maintenance.service")


class TaskResourceOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`:
    what each task needs to be done (LSA), and what it costs each time."""

    # ---- LSA: what each task needs to be done (task.resources_set, Nov 2026) -------------
    #
    # The RCM says what is done and why; the logistic support analysis (LSA) says how:
    # who does it and for how long, the tools and instruments (which measuring point
    # or channel is read lives here, not on the RCM decision), the spares and
    # consumables to bring, access and downtime, and the method.

    RESOURCE_KEYS = ("labour", "tools", "spares", "consumables", "access", "method", "duration_hours")
    MAX_RESOURCE_LINES = 50

    def _resource_lines(self, value, what: str) -> list:
        if value is None:
            return []
        if not isinstance(value, list):
            raise Invalid(f"{what} must be a list of lines.")
        if len(value) > self.MAX_RESOURCE_LINES:
            raise Invalid(f"At most {self.MAX_RESOURCE_LINES} {what} lines.")
        for line in value:
            if not isinstance(line, dict):
                raise Invalid(f"Each {what} line must be an object, e.g. {self._RESOURCE_EXAMPLES[what]}.")
        return value

    _RESOURCE_EXAMPLES = {
        "labour": "{trade: 'Fitter', people: 1, hours: 0.5}", "tools": "{name: 'Torque wrench', qty: 1}",
        "spares": "{part_id: '<id>', qty: 2} or {name: 'O-ring 40 mm', qty: 2}",
        "consumables": "{name: 'Grease', qty: 0.2, unit: 'kg', cost: 4}",
    }

    def _checked_resource(self, key: str, value):
        """One section of a task's LSA record, checked; None when it's empty."""
        if value is None:
            return None
        if key == "labour":
            out = []
            for line in self._resource_lines(value, "labour"):
                people = _number(line.get("people", 1) if line.get("people") not in (None, "") else 1,
                                 "number of people", 1, 1000)
                if people != int(people):
                    raise Invalid("The number of people must be a whole number.")
                if line.get("hours") in (None, ""):
                    raise Invalid("Each labour line needs hours (per person), e.g. "
                                  + self._RESOURCE_EXAMPLES["labour"] + ".")
                out.append({"trade": _text(line.get("trade"), "trade"), "people": int(people),
                            "hours": _number(line.get("hours"), "labour hours", 0, 10000)})
            return out or None
        if key == "tools":
            out = []
            for line in self._resource_lines(value, "tools"):
                row = {"name": _text(line.get("name"), "tool's name", required=True)}
                if line.get("qty") not in (None, ""):
                    row["qty"] = _number(line["qty"], "tool quantity", 0, MAX_AMOUNT)
                if _text(line.get("note"), "note"):
                    row["note"] = _text(line.get("note"), "note")
                if line.get("point_id") not in (None, ""):
                    point = self.s.node(self.org, str(line["point_id"]))
                    if point is None or point["label"] not in ("MeasurementPoint", "SignalChannel") \
                            or point.get("retired"):
                        raise Invalid("A tool's point_id must be a live measuring point or signal channel.")
                    row["point_id"] = point["id"]
                out.append(row)
            return out or None
        if key == "spares":
            out = []
            for line in self._resource_lines(value, "spares"):
                row = {}
                if line.get("part_id") not in (None, ""):
                    part = self._get(str(line["part_id"]), "Part")
                    row["part_id"] = part["id"]
                    row["name"] = _text(line.get("name"), "spare's name") or part["name"]
                else:
                    row["name"] = _text(line.get("name"), "spare's name (or part_id)", required=True)
                row["qty"] = _number(line.get("qty", 1) if line.get("qty") not in (None, "") else 1,
                                     "spare quantity", 0, MAX_AMOUNT)
                out.append(row)
            return out or None
        if key == "consumables":
            out = []
            for line in self._resource_lines(value, "consumables"):
                if line.get("qty") in (None, ""):
                    raise Invalid("Each consumable needs a qty, e.g. " + self._RESOURCE_EXAMPLES["consumables"] + ".")
                row = {"name": _text(line.get("name"), "consumable's name", required=True),
                       "qty": _number(line["qty"], "consumable quantity", 0, MAX_AMOUNT),
                       "unit": _text(line.get("unit"), "unit")[:20]}
                if line.get("cost") not in (None, ""):
                    row["cost"] = self._amount(line["cost"], "consumable cost")
                out.append(row)
            return out or None
        if key == "access":
            if not isinstance(value, dict):
                raise Invalid("access must be an object: {downtime_hours?, permits: [..], isolation?, "
                              "access_equipment?}.")
            unknown = set(value) - {"downtime_hours", "permits", "isolation", "access_equipment"}
            if unknown:
                raise Invalid(f"access doesn't take {', '.join(sorted(unknown))}: it takes downtime_hours, permits, "
                              "isolation and access_equipment.")
            permits = value.get("permits") or []
            if not isinstance(permits, list) or len(permits) > 20:
                raise Invalid("permits must be a list of names (at most 20), e.g. ['Hot work', 'Confined space'].")
            out = {"permits": [x for x in (_text(p, "permit") for p in permits) if x],
                   "isolation": _text(value.get("isolation"), "isolation"),
                   "access_equipment": _text(value.get("access_equipment"), "access equipment")}
            if value.get("downtime_hours") not in (None, ""):
                out["downtime_hours"] = _number(value["downtime_hours"], "downtime hours", 0, 100000)
            out = {k: v for k, v in out.items() if v not in ("", [], None)}
            return out or None
        if key == "method":
            return _text(value, "method", max_len=500) or None
        return _number(value, "duration hours", 0, 100000) if value not in ("",) else None

    def set_task_resources(self, task_id: str, resources) -> dict:
        """What doing the task needs (its LSA record): each section given replaces that
        section (null clears it), the others are kept; resources null clears the lot.
        Sections: labour [{trade, people, hours}] (hours per person), tools [{name,
        qty?, note?, point_id?}] (point_id: the measuring point or signal channel the
        instrument reads), spares [{part_id? (the parts register), name, qty}],
        consumables [{name, qty, unit, cost?}] (cost: for that quantity), access
        {downtime_hours?, permits, isolation?, access_equipment?}, method (how it's
        done, short) and duration_hours (elapsed)."""
        task = self._get(task_id, "Task")
        if task.get("retired"):
            raise Invalid("That task has been retired.")
        current = dict(task.get("resources") or {})
        if resources is None:
            record = {}
        elif not isinstance(resources, dict):
            raise Invalid("resources must be an object with any of: " + ", ".join(self.RESOURCE_KEYS) + ".")
        else:
            unknown = set(resources) - set(self.RESOURCE_KEYS)
            if unknown:
                raise Invalid(f"resources doesn't take {', '.join(sorted(unknown))}: it takes "
                              + ", ".join(self.RESOURCE_KEYS) + ".")
            record = dict(current)
            for key in self.RESOURCE_KEYS:
                if key in resources:
                    checked = self._checked_resource(key, resources[key])
                    if checked is None:
                        record.pop(key, None)
                    else:
                        record[key] = checked
        if record != current:
            self._emit("task.resources_set", {"id": task_id, "resources": record or None})
        return self._task_view(self._get(task_id, "Task"))

    # ---- what a task costs each time (Nov 2026, task_costs.py) ----------------------------

    def _trade_rates(self) -> dict:
        """{trade key: {trade, rate}}: the workspace's hourly rates, read once per read."""
        if "trade_rates" not in self._memo:
            self._memo["trade_rates"] = _task_costs.rates_map(self.s.nodes(self.org, "TradeRate"))
        return self._memo["trade_rates"]

    def _task_cost(self, task: dict, resources: dict | None = None) -> dict:
        """A task's cost per occurrence and where it came from (task_costs.cost_of). A scheduled
        replacement (outcome fixed_interval) with no typed cost whose LSA prices no parts (labour
        only, or nothing) costs what its position's class says a planned replacement costs, when
        the class has one (source "class"): the labour alone leaves the part out (MNE-J01: $660 of
        labour stood for a $1,900 seal change, and Optimise gave 166 days for 253)."""
        out = _task_costs.cost_of(task, resources if resources is not None else self._resources_view(task),
                                  self._trade_rates())
        if out.get("source") == "typed" or task.get("outcome") != "fixed_interval" \
                or (out.get("lsa") or {}).get("materials_cost"):
            return out
        found = self._class_planned_cost(task)
        if found is None:
            return out
        amount, name = found
        return {**out, "amount": amount, "source": "class", "class": name}

    def _class_planned_cost(self, task: dict) -> tuple[float, str] | None:
        """(what a planned replacement costs, the class's name) for the class of the position the
        task is on, or None."""
        subject = _subject(self.s, self.org, task)
        if not subject or subject.get("label") != "Position":
            return None
        name = subject.get("position_class") or subject.get("class_key")
        if not name:
            return None
        memo = self._memo.setdefault("class_planned_cost", {})
        if name not in memo:
            from backend.maintenance.task_optimise import _class_costs

            costs = _class_costs(self, subject)
            memo[name] = ((float(costs["planned_cost"]), costs.get("class") or name)
                          if costs.get("planned_cost") is not None else None)
        return memo[name]

    def _task_reads(self, task: dict) -> dict | None:
        """The measuring point a check reads (the point one of its tool lines names): {id, name, unit,
        alarm_above?, alarm_below?}; None when it reads none, or that one has gone."""
        for line in (task.get("resources") or {}).get("tools") or []:
            point = self.s.node(self.org, line["point_id"], "MeasurementPoint") if line.get("point_id") else None
            if point is not None and not point.get("retired"):
                return {"id": point["id"], "name": point["name"], "unit": point.get("unit") or ""} | {
                    k: point[k] for k in ("alarm_above", "alarm_below") if point.get(k) is not None}
        return None

    def task_cost(self, task_id: str) -> dict:
        """One task's cost per occurrence ({task_id, name, amount, source, typed, lsa})."""
        task = self._get(str(task_id or ""), "Task")
        return {"task_id": task["id"], "name": task["name"], **self._task_cost(task)}

    def set_task_cost(self, task_id: str, cost) -> dict:
        """What the task costs each time it's done, typed (a quote, a service's price): it stands
        in place of its LSA's figure. None or '' clears it, and the LSA's figure is used again."""
        task = self._get(task_id, "Task")
        if task.get("retired"):
            raise Invalid("That task has been retired.")
        value = None if cost in (None, "") else round(_number(cost, "task's cost", 0, MAX_AMOUNT), 2)
        if value != task.get("cost"):
            self._emit("task.cost_set", {"id": task_id, "cost": value})
        return self._task_view(self._get(task_id, "Task"))

    def trade_rates(self) -> list[dict]:
        """Every trade's hourly rate, and the trades the LSA records use that have none yet:
        [{trade, rate (None: not set), tasks (how many live tasks' labour uses it)}], A–Z."""
        rates = self._trade_rates()
        used: dict[str, dict] = {}
        for task in self.s.nodes(self.org, "Task"):
            if task.get("retired"):
                continue
            for line in (task.get("resources") or {}).get("labour") or []:
                trade = line.get("trade") or task.get("trade") or ""
                if not trade.strip():
                    continue
                row = used.setdefault(_task_costs.trade_key(trade), {"trade": trade.strip(), "tasks": set()})
                row["tasks"].add(task["id"])
        out = {k: {"trade": v["trade"], "rate": v["rate"], "tasks": 0} for k, v in rates.items()}
        for k, v in used.items():
            out.setdefault(k, {"trade": v["trade"], "rate": None, "tasks": 0})["tasks"] = len(v["tasks"])
        return sorted(out.values(), key=lambda r: r["trade"].lower())

    def set_trade_rate(self, trade, rate) -> dict:
        """A trade's hourly rate, for every task whose labour uses it (None or '' clears it)."""
        name = " ".join(_text(trade, "trade", required=True).split())
        value = None if rate in (None, "") else round(_number(rate, "hourly rate", 0, MAX_AMOUNT), 2)
        key = _task_costs.trade_key(name)
        current = self._trade_rates().get(key)
        if value is not None and current is None:
            self._quota("TradeRate", _task_costs.MAX_TRADE_RATES, what="trade rates")
        if (current or {}).get("rate") != value or (current and current["trade"] != name and value is not None):
            self._emit("trade.rate_set", {"id": _task_costs.trade_rate_id(self.org, name), "trade": name,
                                          "rate": value})
        return {"trade": name, "rate": value}

    def _resources_view(self, task: dict) -> dict:
        """A task's LSA record as read: every section (empty when not set), part and
        point names looked up, and the totals: labour_hours (people × hours, summed),
        people, materials_cost (spares at their part's unit cost plus consumables'
        costs, where known) and cost_estimate (blank: a task's cost, labour at trade rates
        included, is its ``cost``, task_costs.py)."""
        r = task.get("resources") or {}
        spares = []
        for line in r.get("spares") or []:
            row = dict(line)
            part = self.s.node(self.org, line["part_id"], "Part") if line.get("part_id") else None
            if part:
                row["part_number"] = part.get("part_number")
                if part.get("unit_cost") is not None:
                    row["unit_cost"] = part["unit_cost"]
            spares.append(row)
        tools = []
        for line in r.get("tools") or []:
            row = dict(line)
            point = self.s.node(self.org, line["point_id"]) if line.get("point_id") else None
            if point:
                row["point"] = {"id": point["id"], "name": point.get("name"), "unit": point.get("unit", ""),
                                "kind": "channel" if point["label"] == "SignalChannel" else "point"}
            tools.append(row)
        labour = [dict(x) for x in r.get("labour") or []]
        costs = [s.get("unit_cost") * s["qty"] for s in spares if s.get("unit_cost") is not None] \
            + [c["cost"] for c in r.get("consumables") or [] if c.get("cost") is not None]
        return {"labour": labour, "tools": tools, "spares": spares,
                "consumables": [dict(x) for x in r.get("consumables") or []],
                "access": dict(r.get("access") or {}), "method": r.get("method", ""),
                "duration_hours": r.get("duration_hours"),
                "labour_hours": round(sum(x["people"] * x["hours"] for x in labour), 2),
                "people": sum(x["people"] for x in labour),
                "materials_cost": round(sum(costs), 2) if costs else None, "cost_estimate": None}

    @staticmethod
    def lsa_rollup(tasks: list[dict]) -> dict:
        """What a set of tasks needs together (a visit's, a package's), from each
        task's read (with ``resources``): labour hours by trade (a line with no trade
        takes its task's), the tools (each once, the most any task needs), the
        spares to stage and the consumables (quantities added up), and the permits."""
        labour, tools, spares, consumables, permits = {}, {}, {}, {}, []
        for t in tasks:
            r = t.get("resources") or {}
            for x in r.get("labour") or []:
                trade = x.get("trade") or t.get("trade") or ""
                row = labour.setdefault(trade.lower(), {"trade": trade, "hours": 0.0, "people": 0})
                row["hours"] += x["people"] * x["hours"]
                row["people"] = max(row["people"], x["people"])
            for x in r.get("tools") or []:
                row = tools.setdefault(x["name"].lower(), {"name": x["name"], "qty": None})
                if x.get("qty") is not None:
                    row["qty"] = max(row["qty"] or 0, x["qty"])
            for x in r.get("spares") or []:
                key = x.get("part_id") or x["name"].lower()
                row = spares.setdefault(key, {"part_id": x.get("part_id"), "part_number": x.get("part_number"),
                                              "name": x["name"], "qty": 0.0})
                row["qty"] += x["qty"]
            for x in r.get("consumables") or []:
                key = (x["name"].lower(), (x.get("unit") or "").lower())
                row = consumables.setdefault(key, {"name": x["name"], "unit": x.get("unit", ""), "qty": 0.0,
                                                   "cost": None})
                row["qty"] += x["qty"]
                if x.get("cost") is not None:
                    row["cost"] = (row["cost"] or 0) + x["cost"]
            for p in (r.get("access") or {}).get("permits") or []:
                if p.lower() not in (q.lower() for q in permits):
                    permits.append(p)
        tidy = lambda v: round(v, 2)  # noqa: E731
        return {"tasks": len(tasks),
                "labour_hours": tidy(sum(x["hours"] for x in labour.values())),
                "labour": sorted(({**x, "hours": tidy(x["hours"])} for x in labour.values()),
                                 key=lambda x: (-x["hours"], x["trade"].lower())),
                "tools": sorted(tools.values(), key=lambda x: x["name"].lower()),
                "spares": sorted(({**x, "qty": tidy(x["qty"])} for x in spares.values()),
                                 key=lambda x: x["name"].lower()),
                "consumables": sorted(({**x, "qty": tidy(x["qty"]), "cost": None if x["cost"] is None
                                        else tidy(x["cost"])} for x in consumables.values()),
                                      key=lambda x: x["name"].lower()),
                "permits": permits}

    def _package_rollup(self, pkg: dict) -> dict:
        """What a package's live tasks need together (lsa_rollup)."""
        tasks = []
        for member in pkg.get("members") or []:
            task = self.s.node(self.org, member["task_id"], "Task")
            if task and not task.get("retired"):
                tasks.append({"trade": task.get("trade", ""), "resources": self._resources_view(task)})
        return self.lsa_rollup(tasks)

    def task_lsa(self, task_id: str) -> dict:
        """One task's LSA page: the task (with its resources), the failure modes it
        serves (each with its function › functional failure), and what its lines can
        pick from: the measuring points and signal channels on what it's on and inside
        it (for a tool line's point_id), and the parts on those positions' parts lists.
        ``last_work``: the last work order that did it, and what it came to (job_lines.py)."""
        task = self._get(task_id, "Task")
        view = self._task_view(task)
        index = self._rcm_index()
        modes = []
        for fm in sorted(self.s.out(self.org, task["id"], "MITIGATES"), key=lambda m: (m.get("text") or "", m["id"])):
            ff_id = index["ff_of"].get(fm["id"])
            fn_id = index["ff_fn"].get(ff_id) if ff_id else index["direct_of"].get(fm["id"])
            fn, ff = index["fn"].get(fn_id) if fn_id else None, index["ff"].get(ff_id) if ff_id else None
            modes.append({"id": fm["id"], "text": fm["text"], "function": fn and fn.get("text"),
                          "failure": ff and ff.get("text")})
        subject = _subject(self.s, self.org, task)
        ids = []
        if subject and subject["label"] in ("Position", "Location"):
            ids = [p["id"] for p in self.s.nodes(self.org, "Position")
                   if not p.get("retired") and self._in_area(subject, p)][:200]
        elif subject:
            ids = [subject["id"]]
        points = []
        for nid in ids:
            on = self.s.node(self.org, nid)
            for x in self.s.inn(self.org, nid, "ON"):
                if x["label"] in ("MeasurementPoint", "SignalChannel") and not x.get("retired"):
                    points.append({"id": x["id"], "name": x.get("name", ""), "unit": x.get("unit", ""),
                                   "kind": "channel" if x["label"] == "SignalChannel" else "point",
                                   "on": on.get("name") if on else None})
        points.sort(key=lambda p: (p["on"] or "", p["name"].lower()))
        parts, seen = [], set()
        for pid in (ids if subject and subject["label"] != "Item" else []):
            for listing in self._parts_list(pid):
                if listing["part"]["id"] not in seen:
                    seen.add(listing["part"]["id"])
                    parts.append({**listing["part"], "role": listing["role"], "quantity": listing["quantity"]})
        return {"task": view, "modes": modes, "points": points, "parts": parts,
                "last_work": self.last_work(task["id"])}

    def _raise_for_trigger(self, task: dict, day: str, why: str) -> dict | None:
        """The task's work order, opened on ``day`` with what raised it in its notes;
        None when one is open already (one event, one work order) or the task or
        what it's on is retired. A work order that can't be opened is logged and
        skipped: it never stops the reading or event being recorded. Work orders off: none."""
        if task.get("retired") or not work_management_on(self):
            return None
        subject = _subject(self.s, self.org, task)
        if not subject or subject.get("retired"):
            return None
        if any(w.get("status") in OPEN_STATUSES for w in self.s.inn(self.org, task["id"], "FOR")):
            return None
        try:
            wo = self.open_work_order(None, None, type="preventive", task_id=task["id"], due=day,
                                      notes=f"Raised by: {why}", opened=day)
        except Invalid as err:
            logger.warning("maintenance: no work order for triggered task %s in %s: %s", task["id"], self.org, err)
            return None
        return {"id": wo["id"], "number": wo["number"], "title": wo["title"],
                "task": {"id": task["id"], "name": task["name"]}}

    def _raise_by_reading(self, point_id: str, value: float, day: str) -> list[dict]:
        """The work orders of tasks watching a point that a reading of ``value`` on
        ``day`` sets off (at or over an above limit, at or under a below one)."""
        point = self.s.node(self.org, point_id) or {}
        unit = f" {point['unit']}" if point.get("unit") else ""
        raised = []
        for task in sorted(self.s.inn(self.org, point_id, "WATCHES"), key=lambda t: t["id"]):
            trigger = task.get("trigger") or {}
            if task["label"] != "Task" or trigger.get("kind") != "reading" or trigger.get("point_id") != point_id:
                continue
            above, below = trigger.get("above"), trigger.get("below")
            if above is not None and value >= above:
                past = f"at or over {above:g}{unit}"
            elif below is not None and value <= below:
                past = f"at or under {below:g}{unit}"
            else:
                continue
            wo = self._raise_for_trigger(task, day, f"{value:g}{unit} on {point.get('name', '')}, "
                                                    f"{_short_day(day)} ({past})")
            if wo:
                raised.append(wo)
        return raised

    def log_position_event(self, position_id: str, event_type, note="", when=None) -> dict:
        """Something happened at a position: a storm, a lightning strike, an overflow
        (event_type, in your words), on a day (when: today by default). Every task
        on the position, or on a position inside it, whose trigger names that event
        (case aside) raises its work order, unless one is open already. Returns the
        event and work_orders_raised."""
        position = self._get(position_id, "Position")
        if position.get("retired"):
            raise Invalid("That position has been retired.")
        name = " ".join(_text(event_type, "event_type", required=True).split())
        day = _day(when, "date", today=self.today())
        if day > self.today():
            raise Invalid("An event can't be logged in the future.")
        eid = new_id()
        note = _text(note, "note")
        self._emit("position.event_logged", {"id": eid, "position_id": position["id"], "event_type": name,
                                             "note": note, "when": day})
        inside = {position["id"], *self._below_ids(position["id"])}
        why = f"{name} logged on {position['name']}, {_short_day(day)}" + (f": {note}" if note else "")
        raised = []
        for task in sorted(self.s.nodes(self.org, "Task"), key=lambda t: t["id"]):
            trigger = task.get("trigger") or {}
            if trigger.get("kind") != "event" or trigger.get("event_type", "").casefold() != name.casefold():
                continue
            subject = _subject(self.s, self.org, task)
            if not subject or subject["id"] not in inside:
                continue
            wo = self._raise_for_trigger(task, day, why)
            if wo:
                raised.append(wo)
        return {"event": {"id": eid, "position_id": position["id"], "event_type": name, "note": note, "when": day},
                "work_orders_raised": raised}

    def task_trigger_points(self, task_id: str) -> list[dict]:
        """The condition points a task's trigger can watch, nearest first: on what
        it's on, then the positions above it and inside its top position (a site's
        rain gauge), at most 200."""
        task = self._get(task_id, "Task")
        subject = _subject(self.s, self.org, task)
        out: list[dict] = []
        for nid in self._nodes_around(subject, area=False):
            node = self.s.node(self.org, nid) or {}
            for mp in sorted(self.s.inn(self.org, nid, "ON"), key=lambda m: (m.get("name") or "").lower()):
                if mp["label"] == "MeasurementPoint" and mp.get("kind") == "condition" and not mp.get("retired"):
                    out.append({"id": mp["id"], "name": mp["name"], "unit": mp.get("unit", ""),
                                "alarm_above": mp.get("alarm_above"), "alarm_below": mp.get("alarm_below"),
                                "on": {"id": nid, "name": node.get("name", "")}})
                    if len(out) >= 200:
                        return out
        return out

    def _nodes_around(self, subject: dict | None, area: bool = True) -> list[str]:
        """What a task's measurements can be on, nearest first: what it's on, then the positions above it and
        the rest of its asset; for a location (``area``), the positions there."""
        if subject is None:
            return []
        start = subject["id"]
        if subject["label"] == "Item":
            fitment = self._current_fitment_of_item(subject["id"])
            start = fitment and self.s.out(self.org, fitment["id"], "AT")[0]["id"]
        order = [subject["id"]]
        if start and subject["label"] != "Location":
            above = self._ancestor_ids(start)
            top = above[-1] if above else start
            order += [start, *above, top, *self._below_ids(top)]
        elif area and subject["label"] == "Location":
            order += [p["id"] for p in self.s.nodes(self.org, "Position")
                      if not p.get("retired") and self._in_area(subject, p)]
        return list(dict.fromkeys(order))

    def retire_task(self, task_id: str, reason="") -> None:
        task = self._get(task_id, "Task")
        if task.get("retired"):
            raise Invalid("That task was already retired.")
        self._emit("task.retired", {"id": task_id, "on": self.today(), "reason": _text(reason, "reason")})

    def restore_task(self, task_id: str) -> dict:
        """Put a retired task back on the schedule, as it was (its last-done date and
        history kept). What it's on must be in use, and so must the failure mode it
        prevents, if any."""
        task = self._get(task_id, "Task")
        self._not_retired(task)
        subject = _subject(self.s, self.org, task)
        if subject is None:
            raise Invalid("What the task was on is no longer in the workspace.")
        if subject.get("retired"):
            raise Invalid(f"{subject['name']} (what the task is on) is retired: restore that first.")
        for fm in self.s.out(self.org, task_id, "MITIGATES"):
            if fm.get("retired") or fm.get("merged_into"):
                raise Invalid(f"The failure mode it prevents, {fm['text']}, was deleted: restore that first "
                              "(maintenance failure_modes.restore), or add the task again without it.")
        self._emit("task.restored", {"id": task_id, "on": self.today()})
        return self._task_view(self._get(task_id, "Task"))

    def _live_children(self, node_id: str, label: str) -> list[dict]:
        return [c for c in self.s.inn(self.org, node_id, "PART_OF") if c["label"] == label and not c.get("retired")]

    def _position_retire_blockers(self, position_id: str, named: bool = False) -> list[str]:
        """Why a position can't be retired now (without its children counted)."""
        why = []
        p = self.s.node(self.org, position_id)
        who = f"{p['name']}: " if named else ""
        if self.current_fitment(position_id):
            why.append(f"{who}{'s' if named else 'S'}omething is still fitted. Remove or move it first.")
        if any(w["label"] == "WorkOrder" and w["status"] in OPEN_STATUSES for w in self.s.inn(self.org, position_id, "ON")):
            why.append(f"{who}{_open_work_why('it has' if named else 'It has', self)}")
        why += [f"{who}{pkg['name']} (a work package) is on it: retire the package first."
                for pkg in self.s.inn(self.org, position_id, "PLANNED_FOR") if not pkg.get("retired")]
        return why

    def retire_position(self, position_id: str, reason="", cascade: bool = False, dry_run: bool = False) -> dict:
        """Take a position out of the plant (it stays in the history). Without
        ``cascade`` nothing may be fitted to it, and no position inside it still in
        use. With ``cascade`` it's a delete (tree_delete.py): everything inside goes
        and nothing refuses: items fitted there are taken out and retired (kept,
        unfitted, only when they can't be retired), open work orders cancelled,
        tasks retired. ``dry_run`` (with
        cascade) only counts."""
        p = self._get(position_id, "Position")
        if cascade:
            return self.delete_preview("position", position_id) if dry_run else {
                **(out := self.delete_tree("position", position_id, reason)), "retired": position_id,
                "links_removed": out["links"], "also_retired": out["positions_retired"][:-1]}
        if p.get("retired"):
            raise Invalid("That position was already retired.")
        reason = _text(reason, "reason")
        if self._live_children(position_id, "Position"):
            raise Invalid("Positions inside it are still in use. Retire or move them first, or retire with "
                          "cascade true to delete them with it.")
        blockers = self._position_retire_blockers(position_id)
        if blockers:
            raise Invalid(" ".join(blockers))
        if dry_run:
            return self.delete_preview("position", position_id)
        links = sum(self._drop_links(ff["id"], causes=False)
                    for fn in self._functions_of(position_id) for ff in self._failures_of(fn["id"]))
        self._emit("position.retired", {"id": position_id, "on": self.today(), "reason": reason})
        return {"retired": position_id, "links_removed": links}

    def restore_position(self, position_id: str, cascade: bool = False) -> dict:
        """Bring a retired position back into the plant. Its parent (a position or an
        item) must be in use; the tasks and failure modes it had stay as they were.
        ``cascade``: undo its latest delete, everything that took with it."""
        if cascade:
            self._get(position_id, "Position")
            return {**self.restore_deletion(position_id), **self.position(position_id)}
        p = self._get(position_id, "Position")
        self._not_retired(p)
        parent = self._parent(position_id)
        if parent and parent.get("retired"):
            raise Invalid(f"{parent['name']} (what it sits inside) is retired: restore that first.")
        own = self._own_location(position_id)
        if own and own.get("retired"):
            raise Invalid(f"Its location {own['name']} is retired: restore that first, or clear the location "
                          "after restoring the position.")
        self._emit("position.restored", {"id": position_id, "on": self.today()})
        return self.position(position_id)

    def update_location(self, location_id: str, name=None, description=None, parent_id=...) -> dict:
        self._live_location(location_id)
        changes = {}
        if name is not None:
            changes["name"] = _text(name, "location's name", required=True)
        if description is not None:
            changes["description"] = _text(description, "description")
        if parent_id is not ...:
            if parent_id:
                parent = self._live_location(parent_id)
                if parent_id == location_id or location_id in self._ancestor_ids(parent_id):
                    raise Invalid("A location can't sit inside itself.")
                if self._location_realm(parent) != self._location_realm(self._get(location_id, "Location")):
                    raise Invalid("A location stays in its own layout: a place you look after, a product's design "
                                  "and the locations an item built from it carries are kept apart. Move it inside "
                                  "a location of the same one.")
            changes["parent_id"] = parent_id or None
        if changes:
            self._emit("location.updated", {"id": location_id, "changes": changes})
        return self.location(location_id)

    def _location_retire_blockers(self, location_id: str) -> list[str]:
        """Why a location can't be retired now (its child locations aside)."""
        loc = self.s.node(self.org, location_id)
        why = []
        positions = [n for n in self.s.inn(self.org, location_id, "LOCATED_AT")
                     if n["label"] == "Position" and not n.get("retired")]
        if positions:
            why.append(f"{len(positions)} position{'s are' if len(positions) != 1 else ' is'} located at {loc['name']}: "
                       "give them another location first (maintenance positions.update location_id, or "
                       "clear_location).")
        items = [i for i, _, _ in self._loose_items([location_id]) if not i.get("retired")]
        if items:
            why.append(f"{len(items)} item{'s are' if len(items) != 1 else ' is'} placed at {loc['name']}: place "
                       "them elsewhere first (maintenance items.place).")
        stock = [st for st in self.s.inn(self.org, location_id, "AT")
                 if st["label"] == "Stock" and (st.get("quantity") or 0) > 0]
        if stock:
            why.append(f"Stock is on hand at {loc['name']}: issue or write it off first (maintenance parts.stock "
                       "with a negative quantity).")
        if self.part_orders("open", location_id=location_id):
            why.append(f"Parts are on order for {loc['name']}: change the store on those orders, or cancel them, first.")
        if any(w["label"] == "WorkOrder" and w["status"] in OPEN_STATUSES
               for w in self.s.inn(self.org, location_id, "ON")):
            why.append(_open_work_why(f"{loc['name']} has", self))
        why += [f"{pkg['name']} (a work package) is at {loc['name']}: retire the package first."
                for pkg in self.s.inn(self.org, location_id, "PLANNED_AT") if not pkg.get("retired")]
        return why

    def retire_location(self, location_id: str, reason="", cascade: bool = False, dry_run: bool = False) -> dict:
        """Take a location out of use (it stays in the history). Without ``cascade``
        nothing may be there: no live position located at it, no item placed there,
        no stock on hand, no open work order, no location inside it in use; its own
        tasks (rounds) are retired with it and come back with it. With ``cascade``
        it's a delete (tree_delete.py): the locations inside and the positions
        located at any of them go too, with everything inside those, and nothing
        refuses; items fitted there retire (taken out first), and so does an item kept
        there that carries positions (with its positions); other stored items lose
        their place. ``dry_run`` (with cascade) only counts."""
        loc = self._get(location_id, "Location")
        if cascade:
            return self.delete_preview("location", location_id) if dry_run else {
                **(out := self.delete_tree("location", location_id, reason)), "retired": location_id,
                "also_retired": out["locations_retired"][:-1]}
        if loc.get("retired"):
            raise Invalid("That location was already retired.")
        reason = _text(reason, "reason")
        if self._live_children(location_id, "Location"):
            raise Invalid("Locations inside it are still in use. Retire or move them first, or retire with "
                          "cascade true to delete them with it.")
        blockers = self._location_retire_blockers(location_id)
        if blockers:
            raise Invalid(" ".join(blockers[:5]))
        if dry_run:
            return self.delete_preview("location", location_id)
        tasks = []
        for task in self._tasks_on(location_id):
            self._emit("task.retired", {"id": task["id"], "on": self.today(), "reason": "Its location was retired."})
            tasks.append(task["id"])
        self._emit("location.retired", {"id": location_id, "on": self.today(), "reason": reason})
        return {"retired": location_id, "tasks_retired": tasks}

    def restore_location(self, location_id: str, cascade: bool = False) -> dict:
        """Bring a retired location back, with the rounds retired with it.
        ``cascade``: undo its latest delete, everything that took with it."""
        if cascade:
            self._get(location_id, "Location")
            return {**self.restore_deletion(location_id), **self.location(location_id)}
        loc = self._get(location_id, "Location")
        self._not_retired(loc)
        parent = self._parent(location_id)
        if parent and parent.get("retired"):
            raise Invalid(f"{parent['name']} (what it sits inside) is retired: restore that first.")
        self._emit("location.restored", {"id": location_id, "on": self.today()})
        restored = self._restore_tasks_retired_with(location_id, "Its location was retired.")
        return {**self.location(location_id), "tasks_restored": restored}

    def _restore_tasks_retired_with(self, node_id: str, reason: str) -> list[str]:
        """The tasks on a node retired with it (by the reason their retire carries)
        come back with it."""
        out = []
        for t in self.s.inn(self.org, node_id, "ON"):
            if t["label"] == "Task" and t.get("retired") and t.get("retired_reason") == reason:
                self._emit("task.restored", {"id": t["id"], "on": self.today()})
                out.append(t["id"])
        return out
