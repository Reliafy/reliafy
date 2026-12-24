"""Maintenance: work packages: proposing them from the decided tasks."""

from __future__ import annotations

from backend.maintenance import how_often, plan_dates
from backend.maintenance.rcm_decisions import norm_unit as _norm_unit
from backend.maintenance.store import new_id
from backend.maintenance.core.dates_costs import _WEEKDAY_NAMES, _flag_value, _unit
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import _day, _interval, _list, _text, shortened
from backend.maintenance.core.limits import MAX_TASKS, _DAYS_PER
from backend.maintenance.core.measurements import _is_calendar, _subject, _task_point, _use_unit
from backend.maintenance.core.terms import SCHEDULED_OUTCOMES, TASK_SOURCES
from backend.maintenance.projectors.tasks import _first_due


def _amount(task: dict) -> str:
    return f"{task['interval']:g} {task['unit']}"


class PackageProposalOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`:
    work packages: proposing them from the decided tasks."""

    # -- proposing packages from the decided tasks --

    _BUCKETS = (("weekly", 7.0, 1, "weeks"), ("fortnightly", 14.0, 2, "weeks"), ("monthly", 30.4375, 1, "months"),
                ("quarterly", 91.3125, 3, "months"), ("6-monthly", 182.625, 6, "months"),
                ("yearly", 365.25, 1, "years"))

    def _bucket(self, task: dict) -> tuple[str, int, str]:
        """A calendar task's cadence bucket, within ±10%: (name, every, unit)."""
        unit = _norm_unit(task["unit"])
        days = task["interval"] * _DAYS_PER[unit]
        for name, length, every, bucket_unit in self._BUCKETS:
            if abs(days - length) <= 0.1 * length:
                return name, every, bucket_unit
        years = days / 365.25
        if years > 1.5 and abs(years - round(years)) <= 0.1 * round(years):
            return f"{round(years)}-yearly", round(years), "years"
        if float(task["interval"]).is_integer():
            return f"every {task['interval']:g} {unit}", int(task["interval"]), unit
        return f"every {task['interval']:g} {unit}", max(1, round(days)), "days"

    def _area_of(self, subject: dict) -> dict:
        """Where a task is, for grouping: its location (set or inherited), else the top of
        its position tree."""
        if subject["label"] == "Location":
            return subject
        loc = self._located(subject["id"])[0]
        if loc:
            return loc
        top = subject
        for aid in self._ancestor_ids(subject["id"]):
            node = self.s.node(self.org, aid)
            if node and node["label"] == "Position":
                top = node
        return top

    def _common_position(self, position_ids: list[str]) -> str:
        """The lowest position every one of these is (or is inside)."""
        chains = [[pid, *self._ancestor_ids(pid)] for pid in position_ids]
        shared = set(chains[0]).intersection(*map(set, chains[1:]))
        return next((pid for pid in chains[0] if pid in shared
                     and (self.s.node(self.org, pid) or {}).get("label") == "Position"), position_ids[0])

    def propose_packages(self, position_id=None, location_id=None, weekday=None) -> dict:
        """Drafts of work packages from the live tasks on positions and locations that are
        in no package (an item's task follows its item: left out): grouped by cadence
        (within ±10%: weekly, fortnightly, monthly, quarterly, 6-monthly, yearly,
        multi-year), area (the location, else the top of the position tree) and trade,
        each named, with a ready create and warnings. A task on a calendar rule keeps it,
        and tasks by operating hours on one counter make packages by hours; a schedule no
        package can keep is left out with the reason (package_drafts.py).
        position_id / location_id: only that branch or area.
        weekday: visits on that day, with the longer cadences as layers on the
        shortest in each area and trade (see _layered). Saves nothing."""
        scope = self._package_scope(position_id, location_id)
        if weekday not in (None, ""):
            weekday = str(weekday).strip().lower()
            if weekday not in _WEEKDAY_NAMES:
                raise Invalid("weekday is a day of the week: monday to sunday.")
        index = self._package_index()
        today = self.today()
        groups: dict = {}
        by_hours: dict = {}
        left_out, packaged = [], 0
        designs = self._design_ids()
        for task in sorted(self.s.nodes(self.org, "Task"), key=lambda t: (t["name"].lower(), t["id"])):
            subject = _subject(self.s, self.org, task)
            if task.get("retired") or subject is None or subject.get("retired"):
                continue
            if scope is not None and not self._in_area(scope, subject):
                continue
            if task["id"] in index:
                packaged += 1
                continue
            brief = {"id": task["id"], "name": task["name"], "subject": self._subject_brief(subject)}
            if subject["label"] == "Item":
                left_out.append({**brief, "why": "an item's task: it follows the serial number"})
                continue
            if subject["id"] in designs:
                left_out.append({**brief, "why": "a product's design: packaged on the items built from it"})
                continue
            why = self._why_not_drafted(task)
            if why:
                left_out.append({**brief, "why": why})
                continue
            if task.get("include_positions"):
                left_out.append({**brief, "why": "a round: it stays on its own"})
                continue
            view = self._task_view(task)
            row = {**brief, "interval": task["interval"], "unit": task["unit"], "next_due": view["scheduled_due"],
                   "open_work_order": view["open_work_order"]}
            if not _is_calendar(task["unit"]):
                point, home, why = self._hours_home(task, subject)
                if why:
                    left_out.append({**brief, "why": why})
                    continue
                by_hours.setdefault((home["name"].lower(), point["id"], task.get("trade", "")), {
                    "point": point, "home": home, "trade": task.get("trade", ""), "tasks": []})["tasks"].append(
                        {"row": row, "task": task, "limits": view["limits"]})
                continue
            bucket, every, unit = self._bucket(task)
            try:
                kept = self._kept_pattern(task)
            except ValueError as err:
                left_out.append({**brief, "why": str(err)})
                continue
            (bucket, every, unit), why = self._draft_step(task, view["limits"], (bucket, every, unit), kept, weekday)
            if why:
                left_out.append({**brief, "why": why})
                continue
            area = self._area_of(subject)
            key = (bucket, area["id"], task.get("trade", ""), self._pattern_key(kept))
            group = groups.setdefault(key, {"bucket": bucket, "every": every, "unit": unit, "area": area,
                                            "trade": task.get("trade", ""), "kept": kept, "tasks": []})
            group["tasks"].append({**row, "why": f"{kept.get('rule_text') or 'every ' + _amount(task)}: {bucket}"})
        order = {name: i for i, (name, *_rest) in enumerate(self._BUCKETS)}
        drafts = []
        for key in sorted(groups, key=lambda k: (groups[k]["area"]["name"].lower(), order.get(k[0], 99), k[0], k[2],
                                                 k[3])):
            g = groups[key]
            area, kept = g["area"], g["kept"]
            shapes = sorted({f"{t['interval']:g} {t['unit']}" for t in g["tasks"]})
            warnings = []
            if len(shapes) > 1:
                warnings.append(f"Mixes {', '.join(shapes)}: they drift apart (a month is 28 to 31 days), so on one "
                                "visit some would be early or late by their own interval. Consider giving them the "
                                "same interval.")
            warnings += self._open_job_warnings(g["tasks"])
            dues = sorted(t["next_due"] for t in g["tasks"] if t["next_due"])
            anchor = max(dues[0], today) if dues else today
            if kept.get("fields"):
                anchor = max(anchor, kept["first"])  # on its pattern, from its next date
            said = ", ".join(x for x in (kept.get("name"), kept.get("season_text")) if x)
            name = shortened(f"{area['name']} {g['bucket']} check" + (f", {said}" if said else "")
                             + (f" ({g['trade']})" if g["trade"] else ""))[0]
            where = {"location_id": area["id"]} if area["label"] == "Location" else {
                "position_id": self._common_position([t["subject"]["id"] for t in g["tasks"]])}
            drafts.append({"name": name, "cadence": g["bucket"], "trade": g["trade"],
                           # Its tasks' own pattern and season, kept as they are.
                           **({"rule_text": kept["rule_text"]} if kept.get("fields") else {}),
                           "area": {"kind": area["label"].lower(), "id": area["id"], "name": area["name"]},
                           "tasks": g["tasks"], "warnings": warnings,
                           "create": {"name": name, **where, "timing": "fixed", "every": g["every"],
                                      "unit": g["unit"], "anchor": anchor,
                                      **{k: v for k, v in (kept.get("fields") or {}).items() if k not in ("every", "unit")},
                                      **({"season": kept["season"]} if kept["season"] else {}),
                                      "tasks": [t["id"] for t in g["tasks"]],
                                      **({"trade": g["trade"]} if g["trade"] else {})}})
        for key in sorted(by_hours):
            made, alone = self._hours_drafts(by_hours[key])
            drafts += made
            left_out += alone
        if weekday:
            drafts = self._layered(drafts, weekday)
            self._late_first_visits(drafts)
            return {"drafts": drafts, "left_out": left_out, "already_in_packages": packaged, "saved": False,
                    "weekday": weekday,
                    "note": "Nothing was saved. Show the drafts to the user. A layer's create has parent_id "
                            "'@<its top's ref>': send the agreed ones as one maintenance apply, each operation "
                            "with ref set to its draft's ref, tops before their layers."}
        self._late_first_visits(drafts)
        return {"drafts": drafts, "left_out": left_out, "already_in_packages": packaged, "saved": False,
                "note": "Nothing was saved. Show the drafts to the user; each create is ready for maintenance "
                        "packages.create once they've agreed it (several at once: maintenance apply)."}

    @staticmethod
    def _on_weekday(every: int, unit: str, weekday: str) -> dict | None:
        """A draft's cadence on a weekday: weeks on it (every 4 weeks on Saturday),
        months and years on its first in the month (the first Saturday of every 3
        months). None for one that can't be (every 10 days)."""
        if unit == "days":
            if every % 7:
                return None
            every, unit = every // 7, "weeks"
        if unit == "weeks":
            return {"every": every, "unit": "weeks", "weekday": weekday}
        months = every * (12 if unit == "years" else 1)
        return {"every": months, "unit": "months", "weekday": weekday, "nth": 1}

    def _layered(self, drafts: list[dict], weekday: str) -> list[dict]:
        """Flat drafts as visits on ``weekday``: in each area and trade, the shortest
        cadence is a top package and each longer one that falls on its visits is a
        layer on it (weekly on Saturdays; monthly on the first Saturday; quarterly,
        yearly on the first Saturday of every 3 or 12 months). A cadence that doesn't
        fall on them (monthly on a fortnightly package) is a top of its own, with
        its own layers. Each draft gets ref, layer_of (its top's ref or None) and
        cadence (in words); a layer's create has parent_id '@<ref>'."""
        groups: dict = {}
        for d in drafts:
            groups.setdefault((d["area"]["id"], d["trade"]), []).append(d)
        out: list[dict] = []
        n = 0
        for group in groups.values():
            shaped = []
            for d in group:
                c = d["create"]
                # By hours, or on a pattern of its tasks' own: it keeps its visits, whatever the weekday.
                own = {k: c[k] for k in ("every", "unit", "weekday", "nth", "day", "month") if k in c}
                on = (None if c["unit"] == "hours" else own if d.get("rule_text")
                      else self._on_weekday(c["every"], c["unit"], weekday))
                fields = None
                if on:
                    fields = self._cadence_fields("fixed", on["every"], on["unit"], on.get("weekday"),
                                                  on.get("nth"), on.get("day"), c["anchor"], on.get("month"))
                shaped.append((d, on, fields))
            # Shortest first: a fixed visit length per draft, by its cadence.
            per = {"hours": 1 / 24, "days": 1, "weeks": 7, "months": 30.4375, "years": 365.25}
            shaped.sort(key=lambda x: x[0]["create"]["every"] * per[x[0]["create"]["unit"]])
            remaining = shaped
            while remaining:
                (top, on, fields), rest = remaining[0], remaining[1:]
                n += 1
                ref = f"p{n}"
                create = {**top["create"], **(on or {})}
                if fields:
                    create["anchor"] = fields["anchor"]
                top_pkg = {"name": top["name"], **fields} if fields else None
                out.append({**top, "ref": ref, "layer_of": None, "create": create,
                            "cadence_text": self._cadence_text(top_pkg or {**create, "timing": "fixed"})})
                left = []
                visit = [t["subject"]["id"] for t in top["tasks"]]
                for d, d_on, d_fields in rest:
                    if top_pkg is None or d_fields is None or (
                            create.get("season") and create["season"] != d["create"].get("season")):
                        left.append((d, d_on, d_fields))
                        continue
                    # Anchored on the top's first visit on or after its own first due date, so its
                    # cycle starts on one of the top's visits (never a cycle later).
                    due = max(d_fields["anchor"], top_pkg["anchor"])
                    first = self._calendar_cadence(top_pkg).on_or_after(due)
                    layer = {**d_fields, "anchor": first.isoformat() if first is not None else due}
                    try:
                        self._check_layer_dates(layer, top_pkg, d["name"])
                    except Invalid:
                        left.append((d, d_on, d_fields))
                        continue
                    n += 1
                    c = {k: v for k, v in d["create"].items() if k not in ("position_id", "location_id")}
                    out.append({**d, "ref": f"p{n}", "layer_of": ref,
                                "create": {**c, **d_on, "anchor": layer["anchor"], "parent_id": f"@{ref}"},
                                "cadence_text": self._cadence_text({**layer, "name": d["name"]})})
                    visit += [t["subject"]["id"] for t in d["tasks"]]
                # A layer's tasks must be on its top's position or inside it: the top goes
                # on the lowest position that holds the whole visit, not only its own tasks.
                if "position_id" in create and len(visit) > len(top["tasks"]):
                    create["position_id"] = self._common_position(visit)
                remaining = left
        return out

    MAX_BATCH_PACKAGES = 50

    def create_packages(self, packages) -> dict:
        """Several packages in one go (the drafts of propose_packages with a weekday,
        as the user ticked and named them): [{ref?, ...create_package's arguments}],
        where a layer's parent_id may be '@<an earlier one's ref>'. Every one is first
        made on a throwaway copy of the workspace: with any refusal nothing is written
        and the error names which. Returns {created: [{ref, id, name, layer_of}]}."""
        from backend.maintenance.service import Maintenance
        items = _list(packages, "packages", self.MAX_BATCH_PACKAGES)
        if not items:
            raise Invalid("Tick at least one package to make.")
        from backend.maintenance.store import scratch_copy

        rehearsal = Maintenance(scratch_copy(self.s, self.org), self.org, self.actor, limited=self.limited,
                                time_zone=self.time_zone)
        rehearsal._create_package_batch(items)
        return {"created": self._create_package_batch(items)}

    _BATCH_FIELDS = ("name", "position_id", "location_id", "parent_id", "timing", "every", "unit", "weekday", "nth",
                     "day", "month", "anchor", "tolerance", "tolerance_unit", "trade", "notes", "tasks", "season",
                     "anchor_reading")

    def _create_package_batch(self, items: list) -> list[dict]:
        made: dict = {}
        out = []
        for i, item in enumerate(items, 1):
            if not isinstance(item, dict):
                raise Invalid("Each package is an object: {ref?, name, position_id or location_id or parent_id, ...}.")
            args = {k: item.get(k) for k in self._BATCH_FIELDS if item.get(k) not in (None, "")}
            parent = args.get("parent_id")
            if isinstance(parent, str) and parent.startswith("@"):
                if parent[1:] not in made:
                    raise Invalid(f"Package {i} ({item.get('name') or 'no name'}) is a layer on {parent}, which "
                                  "isn't an earlier package in the list: put its top package first.")
                args["parent_id"] = made[parent[1:]]
            try:
                pkg = self.create_package(**args)
            except Invalid as err:
                raise Invalid(f"Nothing was made: package {i} ({item.get('name') or 'no name'}): {err}") from None
            if item.get("ref"):
                made[str(item["ref"])] = pkg["id"]
            out.append({"ref": item.get("ref"), "id": pkg["id"], "name": pkg["name"],
                        "layer_of": parent if isinstance(parent, str) and parent.startswith("@") else None})
        return out

    def _also_limit(self, also_interval, also_unit, current_unit=None) -> dict:
        """A task's second limit, whichever comes first: {} with none given, both
        None to remove it (0 or less)."""
        if also_interval is None:
            return {}
        try:
            also_number = float(also_interval)
        except (TypeError, ValueError, OverflowError):
            raise Invalid("The second limit must be a number.")
        if also_number <= 0:
            return {"also_interval": None, "also_unit": None}
        unit = _unit(also_unit or current_unit, "months")
        return {"also_unit": unit, "also_interval": _interval(also_number, unit, "second limit")}

    def _counter(self, point_id: str) -> dict:
        point = self._live_point(point_id)
        if point.get("kind") != "counter":
            raise Invalid("A task by use goes by a counter, not a condition point.")
        return point

    def _mode_served_from(self, position_id: str, failure_mode_id) -> dict:
        """A live failure mode a task on ``position_id`` may serve: on that
        position, or on a position inside it."""
        if self.s.node(self.org, str(failure_mode_id), "FailureMode") is None:
            raise Invalid("There's no failure mode with that id in this workspace.")
        fm, on = self._live_mode(str(failure_mode_id))
        if on["id"] != position_id and position_id not in self._ancestor_ids(on["id"]):
            here = self.s.node(self.org, position_id) or {}
            raise Invalid(f"{fm['text']} is on {on['name']}: a task on {here.get('name') or 'this position'} can "
                          "prevent a failure mode on it or on a position inside it, not that one.")
        return fm

    def _task_link(self, position_id: str, failure_mode_id, task: dict | None = None) -> dict:
        """The changes that link a task to a failure mode on its position (or on a
        position inside it), as its only link; or unlink it: ''."""
        if not failure_mode_id:
            return {"failure_mode_id": None}
        return {"failure_mode_id": self._mode_served_from(position_id, failure_mode_id)["id"]}

    def _task_links(self, position_id: str, failure_mode_ids) -> list[str]:
        """The failure modes a new task prevents (each on the position or inside it)."""
        if not isinstance(failure_mode_ids, (list, tuple)):
            raise Invalid("failure_mode_ids is a list of failure mode ids.")
        out: list[str] = []
        for mode_id in failure_mode_ids:
            fid = self._mode_served_from(position_id, mode_id)["id"]
            if fid not in out:
                out.append(fid)
        return out

    WHILE_STORED = ("run", "pause")

    def _subject_checks(self, node: dict, unit: str, also_unit, failure_mode_id=None, while_stored=None,
                        include_positions=None, planned: bool = False) -> dict:
        """The settings that depend on what a task is on, checked: an item's task may pause
        while the item is stored; a location's goes by the calendar (a place counts no use)
        and may list the positions there on its work orders; only a position's task can
        prevent one of its failure modes. Returns the payload fields."""
        kind = node["label"]
        if failure_mode_id and kind != "Position":
            raise Invalid("Failure modes are on positions: only a position's task can prevent one.")
        if kind == "Location" and any(u and not _is_calendar(u) for u in (unit, also_unit)):
            raise Invalid("A location's task goes by the calendar (days, weeks, months, years): a place "
                          "counts no use. Put a task by use on the position or the item.")
        out = {}
        if while_stored not in (None, ""):
            if kind != "Item":
                raise Invalid("while_stored is for an item's task (what happens while the item is in a store).")
            if while_stored not in self.WHILE_STORED:
                raise Invalid("while_stored is run (it keeps falling due) or pause (the days out of a "
                              "position don't count).")
            if while_stored == "pause" and planned:
                raise Invalid("This task counts from the plan's dates, which don't wait for its item: set it to count "
                              "from the day it was done first.", agent="counts_from: 'done'")
            out["while_stored"] = while_stored
        if include_positions not in (None, ""):
            flag = _flag_value(include_positions, "include_positions")
            if flag and kind != "Location":
                raise Invalid("include_positions is for a location's task (a round of the positions there).")
            if kind == "Location":
                out["include_positions"] = flag
        return out

    def _first_due_of(self, start, unit, also_unit=None) -> dict:
        """A task's start (the date it first falls due) checked: {first_due} or {} when not given.
        Only a calendar task has one: a task by use falls due on its counter."""
        if start in (None, ""):
            return {}
        if not _is_calendar(unit) and not (also_unit and _is_calendar(also_unit)):
            raise Invalid(f"A start date is for a task by the calendar; this one goes by {unit}.")
        return {"first_due": _day(start, "start date")}

    def _task_counter(self, point_id: str, node: dict, units) -> dict:
        """A counter chosen for a task, checked, in its unit: a position's task may
        count one on the position, a position above or below it, or the item fitted
        to one of those (as tasks.update and a move allow); an item's task its own."""
        point = self._counter(point_id)
        on = self.s.out(self.org, point_id, "ON")
        if node["label"] == "Position":
            if self._point_fit(point, node["id"]) is None:
                raise Invalid(f"{point['name']} isn't on {node['name']}, a position above or below it, or the item "
                              "fitted to one of those: pick one that is.")
        elif not on or on[0]["id"] != node["id"]:
            raise Invalid(f"The counter must be on the same {node['label'].lower()} as the task.")
        if _norm_unit(point.get("unit")) not in units:
            by_use = [u for u in units if u and not _is_calendar(u)]
            raise Invalid(f"{point['name']} counts {point.get('unit')}, but the task goes by "
                          f"{' or '.join(by_use) if by_use else 'the calendar'}.")
        return point

    def create_task(self, position_id: str | None, name, interval, unit="months", outcome=None, also_interval=None,
                    also_unit=None, point_id=None, instructions="", checklist=None, source="manual", reference="",
                    failure_mode_id=None, last_done=None, trade="", item_id=None, location_id=None,
                    while_stored=None, include_positions=None, failure_mode_ids=None, trigger=None,
                    start=None, rule=None, counts_from=None) -> dict:
        """A scheduled task added directly (not an RCM decision's): from the maker's manual (source 'oem'),
        a law or standard ('statutory'), your own practice ('manual') or elsewhere
        ('other'). It's scheduled and raises work orders like a task from RCM. outcome
        says what kind of task it is (as an RCM decision would): fixed_interval (replace
        or restore: the class's non-repairable model proposes its interval and plan_economics costs
        it), failure_finding, on_condition, or None for other routine work.

        What it's on (exactly one):
        * position_id: the job (a functional location). It stays with the slot and counts
          again from each new item fitted. The default, and what RCM gives.
        * item_id: the serial-numbered thing, wherever it goes (statutory inspection of a
          pressure vessel or lifting gear, calibration, warranty servicing, a rotable's
          overhaul, preserving a spare in store). By use, it counts the item's own counter,
          else the use it has had at each position it was fitted to. while_stored: run
          (default: calendar time keeps counting in a store) or pause.
        * location_id: a place (an inspection round, Ex inspections, a building check). By
          the calendar only; include_positions puts a line for each position there on the
          checklist of the work orders it raises.

        trigger: raised by an event as well as, or instead of, the interval (set_task_trigger).
        A task raised only by its trigger needs no interval (it keeps 12 months, unused).

        start: the date it first falls due (a summer task made in November, first due in
        October), then every interval after; left out, one interval from today (or from
        last_done).

        counts_from: what the next one counts from: done (the default: the day it was done) or plan
        (the plan's dates; plan_dates.py)."""
        node, ref = self._subject_ref("task", position_id, item_id, location_id)
        name = _text(name, "task's name", required=True)
        want = plan_dates.choice(counts_from)
        checked_trigger = self._checked_trigger(trigger)
        if interval in (None, "") and checked_trigger and not checked_trigger.get("with_interval"):
            interval, unit = 12, "months"
        if rule not in (None, "", {}):
            # A pattern (how_often.py): its interval and unit follow it.
            try:
                interval, unit = how_often.interval_of(how_often.check_rule(rule))
            except ValueError as err:
                raise Invalid(str(err)) from None
        unit = _unit(unit, "months")
        interval = _interval(interval, unit)
        if outcome in ("", None):
            outcome = None
        elif outcome not in SCHEDULED_OUTCOMES:
            raise Invalid(f"The outcome is one of {', '.join(SCHEDULED_OUTCOMES)}, or none.")
        if source not in TASK_SOURCES:
            raise Invalid(f"The source is one of {', '.join(TASK_SOURCES)}.")
        steps, answers = self._checklist_given(checklist, node)  # what each line takes (checklist_answers.py)
        payload = {"id": new_id(), **ref, "name": name, "outcome": outcome,
                   "interval": interval, "unit": unit, "start": self.today(),
                   "source": source, "reference": _text(reference, "reference"),
                   "instructions": _text(instructions, "instructions"), "checklist": steps,
                   "trade": _text(trade, "trade")}
        payload |= {k: v for k, v in self._also_limit(also_interval, also_unit).items() if v is not None}
        payload |= self._subject_checks(node, unit, payload.get("also_unit"), failure_mode_id, while_stored,
                                        include_positions, planned=want == "plan")
        payload |= self._first_due_of(start, unit, payload.get("also_unit"))
        if point_id:
            self._task_counter(point_id, node, (unit, payload.get("also_unit")))
            payload["point_id"] = point_id
        if node["label"] == "Position":
            # The failure modes it prevents: one (failure_mode_id), or several
            # (failure_mode_ids; the first is failure_mode_id too, for older code).
            linked = self._task_links(node["id"], failure_mode_ids) if failure_mode_ids else []
            if failure_mode_id:
                one = self._task_link(node["id"], failure_mode_id)["failure_mode_id"]
                linked = [one, *(x for x in linked if x != one)]
            payload["failure_mode_id"] = linked[0] if linked else None
            if len(linked) > 1:
                payload["failure_mode_ids"] = linked
        elif failure_mode_ids:
            raise Invalid("Failure modes are on positions: only a position's task can prevent one.")
        done = None
        if last_done not in (None, ""):
            done = _day(last_done, "last done date")
            if done > self.today():
                raise Invalid("Last done can't be in the future.")
        self._quota("Task", MAX_TASKS)
        self._emit("task.added", payload)
        self._set_checklist_answers(payload["id"], answers)
        if checked_trigger:
            self._emit("task.trigger_set", {"id": payload["id"], "trigger": checked_trigger})
        if rule not in (None, "", {}):
            self.set_task_rule(payload["id"], rule)
        if done:
            self.set_last_done(payload["id"], done)
        if want == "plan":
            self.set_task_counts_from(payload["id"], want)
        return self._task_view(self._get(payload["id"], "Task"))

    def update_task(self, task_id: str, name=None, interval=None, unit=None, also_interval=None,
                    also_unit=None, point_id=None, instructions=None, checklist=None, failure_mode_id=None,
                    source=None, reference=None, outcome=..., trade=None, while_stored=None,
                    include_positions=None, last_done_reading=None, trigger=..., start=None, rule=...) -> dict:
        """Change a task. start: the date it next falls due, then every interval after ('' goes
        back to one interval from when it was last done, or made). trigger: what raises it besides its interval (set_task_trigger); None
        clears it. also_interval / also_unit add a second limit, whichever comes
        first (500 hours or 6 months); also_interval 0 removes it. point_id picks the
        measurement a task by use counts ('' : its position's, or item's, counter in its
        unit): for a position's task, one in its unit on the position, above or below
        it, or on the item fitted to one of those; for an item's, its own. A task done
        before takes its last-done reading on the new one: last_done_reading, or left
        out, worked out from the last-done date (marked an estimate). failure_mode_id links a position's task to one of the position's failure
        modes ('' unlinks). trade: who may do it ("licensed electrician"); its work orders
        carry it. while_stored (an item's task): run or pause. include_positions (a
        location's task): list the positions there on its work orders."""
        task = self._get(task_id, "Task")
        if task.get("retired"):
            raise Invalid("That task has been retired.")
        subject = _subject(self.s, self.org, task)
        changes = self._also_limit(also_interval, also_unit, task.get("also_unit"))
        if instructions is not None:
            changes["instructions"] = _text(instructions, "instructions")[:4000]
        if checklist is not None:
            changes["checklist"], answers = self._checklist_given(checklist, subject, task)
        if trade is not None:
            changes["trade"] = _text(trade, "trade")
        if name is not None:
            changes["name"] = _text(name, "task's name", required=True)
        if unit is not None:
            changes["unit"] = _unit(unit, "days")
        if interval is not None:
            changes["interval"] = _interval(interval, changes.get("unit", task["unit"]))
        elif "unit" in changes:
            _interval(task["interval"], changes["unit"])  # the interval must still make sense in the new unit
        new_unit, new_also = changes.get("unit", task["unit"]), changes.get("also_unit", task.get("also_unit"))
        changes |= self._subject_checks(subject, new_unit, new_also, None, while_stored, include_positions,
                                        planned=task.get("counts_from") == "plan")
        if point_id is not None:
            use = next((u for u in (new_unit, new_also) if u and not _is_calendar(u)), None)
            if point_id:
                if subject["label"] == "Position" and use:
                    self._check_point_for(point_id, task, subject, use)
                elif subject["label"] == "Position":
                    self._counter(point_id)
                else:
                    self._task_counter(point_id, subject, (new_unit, new_also))
            changes["point_id"] = point_id or None
            before = _task_point(self.s, self.org, task) if _use_unit(task) else None
            after = _task_point(self.s, self.org, {**task, **changes}) if use else None
            if use and ((before or {}).get("id") != (after or {}).get("id") or last_done_reading not in (None, "")):
                # Counting another measurement: the last-done reading is on that one now.
                changes |= self._last_done_on(task, changes, last_done_reading)
        elif last_done_reading not in (None, ""):
            raise Invalid("last_done_reading goes with point_id: the reading on that measurement when the task was "
                          "last done.")
        if source is not None:
            if source not in TASK_SOURCES:
                raise Invalid(f"The source is one of {', '.join(TASK_SOURCES)}.")
            changes["source"] = source
        if reference is not None:
            changes["reference"] = _text(reference, "reference")
        if outcome is not ...:
            if outcome not in (None, "") and outcome not in SCHEDULED_OUTCOMES:
                raise Invalid(f"The outcome is one of {', '.join(SCHEDULED_OUTCOMES)}, or none.")
            changes["outcome"] = outcome or None
        if failure_mode_id is not None:
            # "The only link": every other failure mode comes off it (maintenance tasks.link
            #  adds one without touching the rest).
            linked = [m["id"] for m in self.s.out(self.org, task_id, "MITIGATES")]
            if linked != ([failure_mode_id] if failure_mode_id else []):
                if subject["label"] != "Position":
                    raise Invalid("Failure modes are on positions: only a position's task can prevent one.")
                changes |= self._task_link(subject["id"], failure_mode_id, task)
        changes = {k: v for k, v in changes.items() if k not in ("while_stored", "include_positions")
                   or v != task.get(k)}
        checked_trigger = self._checked_trigger(trigger) if trigger is not ... else ...
        rescheduled = None
        if start is not None:
            rescheduled = self._first_due_of(start, new_unit, new_also).get("first_due")
            if rescheduled == _first_due(task):
                rescheduled = ...
        if changes:
            self._emit("task.updated", {"id": task_id, "changes": changes})
        if checklist is not None:
            self._set_checklist_answers(task_id, answers)
        if start is not None and rescheduled is not ...:
            self._emit("task.rescheduled", {"id": task_id, "first_due": rescheduled, "on": self.today()})
        if checked_trigger is not ... and checked_trigger != (task.get("trigger") or None):
            self._emit("task.trigger_set", {"id": task_id, "trigger": checked_trigger})
        if rule is not ...:
            return self.set_task_rule(task_id, rule)
        if task.get("rule") and any(k in changes for k in ("interval", "unit")) \
                and (changes.get("interval", task["interval"]), changes.get("unit", task["unit"])) \
                != (task["interval"], task["unit"]):
            # A new interval is the task's schedule now: its pattern goes.
            self._emit("task.rule_set", {"task_id": task_id, "rule": None})
        return self._task_view(self._get(task_id, "Task"))
