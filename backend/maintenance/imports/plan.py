"""The maintenance plan sheet: each row a task, on a position (or an item), with how often it's done.

A task goes in as one added in the app does, and falls due the same way: its next date follows from
when it was last done (or is the one the sheet gives). Its timing is read by rhythm.py.

Tasks the sheet puts in the same package, on the same asset, are done together: they share the
visits of a work package. It visits as often as the most frequent of them, counted from the last
visit, or on their rule's dates; one done two or more times less often comes on every so many
visits. A task whose own dates don't fit its package's (its interval isn't a whole number of theirs,
it goes by use, or it isn't due for some visits yet) stays on its own schedule, and the report says
which: a package never quietly moves a task's work to another time of year.

What the next one counts from (the day it was done, or the plan's dates: plan_dates.py) is the package's
for its tasks: what the most frequent of them says when it's made here. A task that says the other one, or
has a rule that sets its dates, is noted.

What's here already is left as it is, and the report says where the sheet differs.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import partial

from backend.maintenance import how_often, plan_dates
from backend.maintenance.core.dates_costs import add_interval
from backend.maintenance.core.errors import Invalid, LimitReached
from backend.maintenance.core.measurements import _is_calendar
from backend.maintenance.imports import rhythm
from backend.maintenance.imports.cells import fold, squash
from backend.maintenance.imports.places import Items, Places, adopt
from backend.maintenance.imports.problems import Said, refuse
from backend.maintenance.imports.rehearsal import Rehearsal
from backend.maintenance.imports.rhythm import Often
from backend.maintenance.imports.rows import Row as Cells
from backend.maintenance.imports.rows import Sheet

_OWN = "It stays on its own schedule."
_DAYS = {"days": 1, "weeks": 7}
_MONTHS = {"months": 1, "years": 12}


@dataclass(frozen=True)
class Planned:
    n: int
    external_id: str
    position: str
    item: str
    name: str
    often: Often
    source: str
    last_done: str
    next_due: str
    counts_from: str  # done or plan; '' when the sheet doesn't say
    package: str
    trade: str
    instructions: str
    reference: str

    def key(self) -> str:
        return f"id {fold(self.external_id)}" if self.external_id else \
            f"{fold(self.position or self.item)} {fold(self.name)}"


# ---- the rows --------------------------------------------------------------------------------

def read(sheet: Sheet, ids_needed: bool = False) -> list[Planned]:
    """Every row checked and read; what's wrong is in ``sheet.said``."""
    out: list[Planned] = []
    seen: dict[str, Planned] = {}
    for row in sheet:
        found = _planned(row)
        if ids_needed and not row.raw("external_id"):
            row.bad("external_id", "There's no task ID.")
        if found is None or not row.ok:
            continue
        first = seen.setdefault(found.key(), found)
        if first is not found and replace(found, n=first.n) == first:
            sheet.notes.add(row.n, "", "The same row again: read once.")
        elif first is not found and found.external_id:
            row.bad("external_id", f"Row {first.n} has the task ID {found.external_id} too, and they differ. A task goes "
                                   "on one row.")
        elif first is not found:
            row.bad("name", f"Row {first.n} is '{found.name}' in the same place too, and they differ. Give each its own "
                            "name (add how often), or a task ID.")
        out.append(found)
    return out


def _planned(row: Cells) -> Planned | None:
    position, item = squash(row.raw("position")), row.raw("item")
    if not position and not item:
        row.bad("position" if row.sheet.has("position") else "item", "There's no position, and no item.")
    name = row.text("name", "task's name")
    if not name:
        row.bad("name", "The task has no name.")
    often = _often(row)
    source, last_done, next_due = row.choice("source"), row.day("last_done"), row.day("next_due", past=False)
    counts_from = row.choice("counts_from")
    if often is None:
        return None
    if next_due and not any(_is_calendar(u) for _, u in often.limits):
        row.sheet.notes.add(row.n, "", f"It goes by {often.limits[0][1]}, so its next date comes from the counter's readings, "
                                       "not from the sheet's.")
        next_due = ""
    if next_due and last_done and next_due <= last_done:
        row.bad("next_due", f"It can't be next due ({next_due}) on or before it was last done ({last_done}).")
    return Planned(row.n, row.text("external_id", "task ID"), position, item, name, often, source or "manual", last_done,
                   next_due, counts_from or "", squash(row.text("package", "package's name")), row.text("trade", "trade"),
                   row.long("instructions", "instructions"), row.text("reference", "reference"))


def _often(row: Cells) -> Often | None:
    """The row's timing: one limit or a rule, and a second limit (None: it can't be read, said)."""
    first = _limit(row, "interval", "unit")
    if not row.raw("also_interval") or row.raw("also_interval") in ("0", "0.0"):
        return first
    also = _limit(row, "also_interval", "also_unit", second=True)
    blank = row.raw("interval") in ("", "0", "0.0")  # by its second limit alone (a meter's, with no days)
    if also is None or first is None and not blank:
        return None
    if first is None:
        return also
    if len(first.limits) + len(also.limits) > 2 or also.rule:
        row.bad("also_interval", "A task has at most two limits, whichever comes first: one here and one in how often.")
        return None
    if first.limits[0][1] == also.limits[0][1]:
        row.bad("also_interval", f"Both limits are in {also.limits[0][1]}: keep the shorter.")
        return None
    return Often((*first.limits, *also.limits), first.rule)


def _limit(row: Cells, name: str, unit: str, second: bool = False) -> Often | None:
    text = row.raw(name)
    if not second and text in ("", "0", "0.0") and row.raw("also_interval") not in ("", "0", "0.0"):
        return None
    try:
        return rhythm.read(text, row.raw(unit), row.sheet.numbers.read)
    except ValueError as err:
        row.bad(name, str(err))
        return None


# ---- onto the workspace ----------------------------------------------------------------------

def rehearse(r: Rehearsal, rows: list[Planned], sheet: Sheet, notes: Said) -> dict:
    """Put the rows through the app's own methods on the copy; the report."""
    return _Run(r, sheet, notes).go(rows)


class _Run:
    def __init__(self, r: Rehearsal, sheet: Sheet, notes: Said):
        self.r, self.sheet, self.notes = r, sheet, notes
        self.said = Said()
        self.places, self.items = Places(r), Items(r)
        self.found: dict[str, tuple[str, str]] = {}  # what a position's cell names, or why it names nothing
        self.by_external: dict[str, dict] = {}
        self.by_name: dict[tuple[str, str], list[dict]] = {}
        on = dict(r.s.pairs(r.org, "ON"))
        for t in r.s.nodes(r.org, "Task"):
            if t.get("external_id"):
                self.by_external[fold(t["external_id"])] = t
            if not t.get("retired"):
                self.by_name.setdefault((on.get(t["id"], ""), fold(t["name"])), []).append(t)
        self.packages: dict[tuple[str, str], list[tuple[Planned, str, bool]]] = {}  # (its asset, its name): its tasks
        self.names: dict[tuple[str, str], str] = {}
        self.report = {"rows": 0, "new": 0, "already_there": 0, "tasks_created": 0, "packages_created": 0, "packaged": 0,
                       "ids_added": 0}

    def go(self, rows: list[Planned]) -> dict:
        self.report["rows"] = len(rows)
        for p in rows:
            try:
                self.r.attempt(partial(self._row, p))
            except LimitReached:
                raise
            except Invalid as err:
                self.said.add(p.n, "", str(err))
        refuse(self.said)
        for key, members in self.packages.items():
            self._package(self.names[key], key[0], members)
        refuse(self.said)
        return self.report

    def _row(self, p: Planned) -> None:
        subject = self._subject(p)
        if subject is None:
            return
        kind, node_id = subject
        task = self._already(p, node_id)
        if task is None:
            task = self._make(p, kind, node_id)
            self.report["new"] += 1
            made = True
        else:
            self._differs(p, task)
            self.report["already_there"] += 1
            made = False
        if not p.package:
            return
        if kind == "item":
            self.notes.add(p.n, "", f"An item's task goes where the item goes, so it's in no package. {_OWN}")
            return
        key = (self.r._asset_top(node_id), fold(p.package))
        self.names.setdefault(key, p.package)
        self.packages.setdefault(key, []).append((p, task["id"], made))

    def _subject(self, p: Planned) -> tuple[str, str] | None:
        if not p.position:
            item_id = self.items.find(p.item)
            if item_id is None:
                self.said.add(p.n, self.sheet.mapping.heading("item"),
                              f"There's no item '{p.item[:120]}' here (looked for as an ID and a serial number). Bring the "
                              "items in first, or give the position.")
                return None
            return "item", item_id
        if p.position not in self.found:
            try:
                self.found[p.position] = self.places.find(p.position), ""
            except ValueError as err:
                self.found[p.position] = "", str(err)
        pid, why = self.found[p.position]
        if why:
            self.said.add(p.n, self.sheet.mapping.heading("position"), why)
            return None
        return "position", pid

    # ---- a task ------------------------------------------------------------------------------

    def _already(self, p: Planned, node_id: str) -> dict | None:
        """The task here that the row is: by its ID, else the one of that name in the same place
        (which takes the ID, when it has none)."""
        found = self.by_external.get(fold(p.external_id)) if p.external_id else None
        if found is not None:
            return found
        for t in self.by_name.get((node_id, fold(p.name)), []):
            if p.external_id and t.get("external_id"):
                continue  # another task of the other system's, of the same name
            if adopt(self.r, t, p.external_id, {}, "task"):
                t["external_id"] = p.external_id
                self.by_external[fold(p.external_id)] = t
                self.report["ids_added"] += 1
            return t
        return None

    def _make(self, p: Planned, kind: str, node_id: str) -> dict:
        often = dict(p.often.args)
        rule = often.pop("rule")
        if rule and rule["kind"] != "shutdowns" and (p.next_due or p.last_done):
            rule = {**rule, "anchor": p.next_due or p.last_done}  # its months count from then, not from today
        counts = p.counts_from
        if rule and counts:
            settled = "done" if rule["kind"] == "shutdowns" else "plan"
            if counts != settled:
                self.notes.add(p.n, "", "At shutdowns it counts from the day it was done, not the plan's dates."
                               if settled == "done" else "Its pattern sets its dates, whenever it was last done.")
            counts = ""
        self.r.also("task.added", external_id=p.external_id)
        made = self.r.create_task(node_id if kind == "position" else None, p.name, item_id=node_id if kind == "item" else None,
                                  **often, rule=rule, source=p.source, reference=p.reference, trade=p.trade,
                                  instructions=p.instructions, last_done=p.last_done or None, start=p.next_due or None,
                                  counts_from=counts or None)
        self.report["tasks_created"] += 1
        self.by_name.setdefault((node_id, fold(p.name)), []).append(made)
        if p.external_id:
            self.by_external[fold(p.external_id)] = made
        for every, unit in p.often.limits:
            if not _is_calendar(unit) and self.r._due_by(made, every, unit)["next_due"] is None:
                self.notes.add(p.n, "", f"It goes by {unit}, and nothing here counts them yet: it has no date by {unit} until "
                                        "there's a counter with readings.")
        return made

    def _differs(self, p: Planned, task: dict) -> None:
        """What the sheet says differently of a task that's here (which stays as it is)."""
        here = [(float(task["interval"]), task["unit"])]
        if task.get("also_interval"):
            here.append((float(task["also_interval"]), task["also_unit"]))
        kind = (task.get("rule") or {}).get("kind")
        if sorted(here) != sorted((float(n), u) for n, u in p.often.limits) or kind != (p.often.rule or {}).get("kind"):
            self.notes.add(p.n, "", f"The task is here already, done {_in_words(task)}: left as it is. Change it on its page if "
                                    "the sheet is right.")
        if p.last_done and p.last_done != task.get("last_done"):
            self.notes.add(p.n, "", "The task is here already with another last done date: left as it is.")
        if p.counts_from and not p.package and p.counts_from != (now := self.r.counts_from(task))["value"]:
            self.notes.add(p.n, "", f"The task is here already, and its next one counts from {_counted(now['value'])}: left "
                                    "as it is. Change it on its page if the sheet is right.")

    # ---- the packages ------------------------------------------------------------------------

    def _package(self, name: str, top: str, members: list[tuple[Planned, str, bool]]) -> None:
        """The package the sheet names, made with the tasks that fit it, or the one here joined by
        the tasks this sheet brought."""
        joined = self.r._package_index()
        home = next((k["root"] for _, tid, _ in members if (k := joined.get(tid)) and fold(k["root"]["name"]) == fold(name)),
                    None) or next((pkg for pkg in self.r.s.nodes(self.r.org, "WorkPackage")
                                   if not pkg.get("retired") and fold(pkg["name"]) == fold(name)
                                   and (at := self.r._package_subject(pkg)) and at["label"] == "Position"
                                   and self.r._asset_top(at["id"]) == top), None)
        new = []
        for p, tid, made in members:
            if tid in joined:
                continue
            if made:
                new.append((p, tid))
            else:
                self.notes.add(p.n, "", f"The task is here already, and not in the package {name}: left as it is. Put it in on "
                                        "the package's page.")
        fits = [(p, tid) for p, tid in new if self._can_join(p)]
        if not fits:
            return
        try:
            self.r.attempt(lambda: self._join(home, fits) if home else self._create(name, top, fits))
        except LimitReached:
            raise
        except Invalid as err:
            self.said.add(fits[0][0].n, self.sheet.mapping.heading("package"), f"The package {name}: {err}")

    def _can_join(self, p: Planned) -> bool:
        if not p.often.by_calendar:
            why = "It goes by use, and its package by the calendar."
        elif (p.often.rule or {}).get("kind") == "shutdowns":
            why = "It's done at shutdowns, and its package isn't one."
        elif len(p.often.limits) > 1 or _whole(p.often) is None:
            why = "Its interval isn't a whole number of days, weeks, months or years."
        else:
            return True
        self.notes.add(p.n, "", f"{why} {_OWN}")
        return False

    def _create(self, name: str, top: str, fits: list[tuple[Planned, str]]) -> None:
        r = self.r
        base = min((p for p, _ in fits), key=lambda p: (_in_days(p.often), p.often.rule is None, p.n)).often
        due = {tid: r.scheduled_due(tid) for _, tid in fits}
        # The first visit: when the first of the most frequent tasks is due.
        first = min(due[tid] or r.today() for p, tid in fits if _whole(p.often) == _whole(base))
        rule = base.rule
        every, unit = how_often.interval_of(rule) if rule else (int(base.limits[0][0]), base.limits[0][1])
        pattern = {k: rule.get(k) for k in ("weekday", "nth", "day", "month")} if rule else {}
        if rule and rule["kind"] == "weekly":
            pattern["weekday"] = rule["weekdays"][0]
        # What the most frequent of its tasks counts from is what its visits do.
        said = next((p.counts_from for p in sorted((p for p, _ in fits if p.counts_from), key=lambda p: (_in_days(p.often), p.n))),
                    "done")
        counts = "plan" if rule else said
        if counts == "plan" and first < r.today():
            # Its next date from today on is its first visit; the tasks late already stay late until done.
            on = rule or {"kind": "every", "every": every, "unit": unit}
            first = how_often.cadence({**on, "anchor": first}, first).on_or_after(r.today()).isoformat()
        on_it = self._members(fits, base, max(first, r.today()), due)
        r.create_package(name, position_id=top, timing="fixed" if counts == "plan" else "from_last_visit", every=every, unit=unit,
                         anchor=first, tasks=on_it, **pattern)
        self.report["packages_created"] += 1
        self.report["packaged"] += len(on_it)
        self._follows(fits, on_it, name, counts)

    def _follows(self, fits: list[tuple[Planned, str]], on_it: list[dict], name: str, counts: str) -> None:
        """Say which of a package's tasks the sheet has counting from the other thing."""
        there = {member["task_id"] for member in on_it}
        for p, tid in fits:
            if tid in there and p.counts_from and p.counts_from != counts:
                self.notes.add(p.n, "", f"The next one counts from {_counted(counts)}, as the package {name}'s visits do.")

    def _join(self, home: dict, fits: list[tuple[Planned, str]]) -> None:
        """Into the package that's here, on its own dates."""
        r = self.r
        if home["unit"] == "hours":
            for p, _ in fits:
                self.notes.add(p.n, "", f"The package {home['name']} here goes by operating hours, and the task by the "
                                        f"calendar. {_OWN}")
            return
        rule = how_often.rule_of_package(home)
        base = Often((how_often.interval_of(rule),), rule if rule["kind"] != "every" else None)
        on_it = self._members(fits, base)
        for member in on_it:
            r.add_package_task(home["id"], **member)
            self.report["packaged"] += 1
        self._follows(fits, on_it, home["name"], plan_dates.OF_TIMING.get(home["timing"], "plan"))

    def _members(self, fits: list[tuple[Planned, str]], base: Often, first: str = "",
                 due: dict[str, str | None] | None = None) -> list[dict]:
        """The tasks that go on the package's visits, each with how many visits apart it comes.
        ``first``: a new package's first visit, and ``due``: when each task falls due by itself."""
        out = []
        step, per = _whole(base) or (1, "months")
        for p, tid in fits:
            n, unit = _whole(p.often) or (1, "")
            times = n // step if unit == per and n % step == 0 else 0
            if times and p.often.rule and not _same_dates(p.often.rule, base.rule):
                times = 0
            if not times:
                self.notes.add(p.n, "", f"Its dates don't fall on its package's visits ({_in_words(_as_task(base))}). {_OWN}")
                continue
            # One done on every Nth visit comes on the first: only when it's due about then.
            if times > 1 and (due is None or (due[tid] or first) >= (add_interval(first, *base.limits[0]) or first)):
                self.notes.add(p.n, "", f"It's done less often than its package's visits, and isn't due on the next one. {_OWN} "
                                        "Put it in on the package's page when it is.")
                continue
            out.append({"task_id": tid, **({"visit_rule": "nth", "every_nth": times} if times > 1 else {})})
        return out


def _counted(value: str) -> str:
    words = plan_dates.WORDS[value]
    return words[0].lower() + words[1:]


def _whole(often: Often) -> tuple[int, str] | None:
    """The interval as a whole number of days or of months, to compare one with another."""
    every, unit = often.limits[0]
    for per, units in (("days", _DAYS), ("months", _MONTHS)):
        if unit in units and float(every * units[unit]).is_integer():
            return int(every * units[unit]), per
    return None


def _in_days(often: Often) -> float:
    n, per = _whole(often) or (0, "days")
    return n * (30.4 if per == "months" else 1)


def _same_dates(a: dict, b: dict | None) -> bool:
    """Whether two rules fall on the same day of the week, month or year (however often)."""
    return b is not None and all(a.get(k) == b.get(k) for k in ("kind", "weekday", "weekdays", "nth", "day", "month"))


def _as_task(often: Often) -> dict:
    return {"interval": often.limits[0][0], "unit": often.limits[0][1], "rule": often.rule}


def _in_words(task: dict) -> str:
    """How often a task is done: "every 3 months", "every 500 hours or 6 months"."""
    if task.get("rule"):
        return how_often.describe(task["rule"])
    also = f" or {task['also_interval']:g} {task['also_unit']}" if task.get("also_interval") else ""
    return f"every {task['interval']:g} {task['unit']}{also}"
