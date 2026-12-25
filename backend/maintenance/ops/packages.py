"""Maintenance: work packages: making and changing them."""

from __future__ import annotations

from datetime import date, timedelta

from backend.maintenance.firm_limits import BY_LAW
from backend.maintenance.rcm_decisions import norm_unit as _norm_unit
from backend.maintenance.restart_visits import in_force, restarted_cadence
from backend.maintenance.schedule import Cadence, Season
from backend.maintenance.store import new_id
from backend.maintenance.core.cadence import HourCadence
from backend.maintenance.core.dates_costs import _flag_value, add_interval
from backend.maintenance.core.errors import Invalid, work_management_on
from backend.maintenance.core.helpers import _day, _interval, _list, _number, _text
from backend.maintenance.core.limits import LATEST_DAY, MAX_USE_INTERVAL
from backend.maintenance.core.measurements import _counter_on, _is_calendar, _reading_at, _readings, _subject
from backend.maintenance.core.terms import CALENDAR_UNITS, OPEN_STATUSES


class PackageOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: work packages: making and changing them."""

    # ---- work packages ----------------------------------------------------------------
    # A work package bundles tasks done together on one visit, on a position or a
    # location, and raises one work order per visit. Its visits are on fixed dates
    # (its cadence from its anchor: every Saturday, the first Saturday of the month) or
    # counted from the last visit (the close date plus the interval). A visit that passes
    # stays owed until it's dealt with (visits_owed.py). A member task is due on the package's visits by its visit rule
    # (every visit, or the first and every Nth after), not on its own interval: that
    # stays for tasks outside a package. A layer (a package on another) visits on some
    # of its parent's visits and its tasks join the same work order. A task on a visit
    # may cover others (suppresses): they're left off that visit, not done, and not
    # overdue because of it. A task not done at close is owed from that visit: it goes
    # on the next work order. Only one work order is open per package: tasks coming due
    # on later visits while it's open are added to it as lines. Tolerance: a visit is on
    # time until its date plus the tolerance in days, or (by operating hours) until a
    # reading is past its hours plus the tolerance (visit_lateness.py).

    PACKAGE_TIMINGS = ("fixed", "from_last_visit")
    VISIT_RULES = ("every", "nth")
    TOLERANCE_UNITS = ("days", "hours")
    MAX_PACKAGES = 5_000
    MAX_PACKAGE_TASKS = 200  # in one package (its layers have their own)
    MAX_LAYER_DEPTH = 3  # layers on layers below a top package
    _LOOKAHEAD_VISITS = 60  # visits read ahead for members' next due dates
    _LOOKAHEAD_DAYS = 400
    _CHECK_LAYER_DATES = 24  # a layer's next dates checked against its parent's
    _NO_HOURS_LAYERS = ("Layers go on calendar packages. On a package by operating hours, put a longer task on every "
                        "Nth visit instead (visit_rule nth: every_nth 2 puts a 100 h task on every second 50 h "
                        "service).")

    def _live_package(self, package_id) -> dict:
        pkg = self._get(str(package_id or ""), "WorkPackage")
        if pkg.get("retired"):
            raise Invalid(f"{pkg['name']} has been retired: restore it first (maintenance packages.restore).")
        return pkg

    def _package_parent(self, package_id: str) -> dict | None:
        found = self.s.out(self.org, package_id, "LAYERED_ON")
        return found[0] if found else None

    def _package_chain(self, pkg: dict) -> list[dict]:
        """The package and those it's layered on: itself first, its top package last."""
        chain, seen = [pkg], {pkg["id"]}
        parent = self._package_parent(pkg["id"])
        while parent and parent["id"] not in seen:
            seen.add(parent["id"])
            chain.append(parent)
            parent = self._package_parent(parent["id"])
        return chain

    def _package_layers(self, package_id: str) -> list[dict]:
        return sorted((x for x in self.s.inn(self.org, package_id, "LAYERED_ON")
                       if x["label"] == "WorkPackage" and not x.get("retired")),
                      key=lambda x: (x["name"].lower(), x["id"]))

    def _package_tree(self, root: dict, active_only: bool = False) -> list[dict]:
        """A top package and its live layers (and theirs), top first; active_only: not
        the paused ones (nor what's layered on them)."""
        out, queue, seen = [], [root], set()
        while queue:
            pkg = queue.pop(0)
            if pkg["id"] in seen or (active_only and self._pause_now(pkg)):
                continue
            seen.add(pkg["id"])
            out.append(pkg)
            queue += self._package_layers(pkg["id"])
        return out

    def _package_made_on(self, pkg: dict) -> dict | None:
        """The position or location a package (its top package) was made on: the edge its
        create wrote. Its hours counter and a shutdown's outage go by this; where it lives is
        _package_subject."""
        root = self._package_chain(pkg)[-1]
        found = self.s.out(self.org, root["id"], "PLANNED_FOR") or self.s.out(self.org, root["id"], "PLANNED_AT")
        return found[0] if found else None

    def _package_subject(self, pkg: dict) -> dict | None:
        """Where a package lives (Derryn, 22 Nov 2026: "at the lowest point in the tree that all
        the tasks meet"). A package made on a position lives at the deepest position that every
        live task in it (and its layers) is on or inside, worked out on read, so a task added or
        taken out moves it; none yet: where it was made. A package on a location stays there.
        Its tasks are all on one asset (_package_task), so the meeting point is inside it."""
        made = self._package_made_on(pkg)
        if made is None or made["label"] != "Position":
            return made
        root = self._package_chain(pkg)[-1]
        memo = self._memo.setdefault("package_home", {})
        if root["id"] in memo:
            return memo[root["id"]]
        common = None
        for p in self._package_tree(root):
            for member in p.get("members") or []:
                task = self.s.node(self.org, member["task_id"], "Task")
                on = task and not task.get("retired") and _subject(self.s, self.org, task)
                if not on or on["label"] != "Position":
                    continue
                path = [*reversed(self._ancestor_ids(on["id"])), on["id"]]
                if common is None:
                    common = path
                    continue
                i = 0
                while i < len(common) and i < len(path) and common[i] == path[i]:
                    i += 1
                common = common[:i]
        home = self.s.node(self.org, common[-1]) if common else made
        memo[root["id"]] = home or made
        return memo[root["id"]]

    def _asset_top(self, position_id: str) -> str:
        """The top of the position tree a position is in: its asset (the tree the Explorer
        opens on its own)."""
        up = self._ancestor_ids(position_id)
        return up[-1] if up else position_id

    def _package_status(self, chain: list[dict]) -> str:
        """active, paused (it or a package it's layered on, now) or retired."""
        if chain[0].get("retired"):
            return "retired"
        return "paused" if any(self._pause_now(x) or x.get("retired") for x in chain) else "active"

    def _pause_now(self, pkg: dict, day: str | None = None) -> dict | None:
        """The package's pause on ``day`` (today): None once its return date has come,
        when it's back by itself."""
        if not pkg.get("paused"):
            return None
        day = day or self.today()
        if pkg.get("paused_until") and day >= pkg["paused_until"]:
            return None
        return {"on": pkg.get("paused_on"), "until": pkg.get("paused_until"), "reason": pkg.get("paused_reason", ""),
                "by": pkg.get("paused_by")}

    @staticmethod
    def _pause_spans(pkg: dict) -> list[tuple[str, str | None, bool]]:
        """Each pause: (first day, the day it ended (its return date or the resume,
        whichever came first; None while open-ended), whether its first visit back is full)."""
        out = []
        for x in pkg.get("pauses") or []:
            ends = [e for e in (x.get("until"), x.get("ended")) if e]
            out.append((x["on"], min(ends) if ends else None, x.get("full_visit", True)))
        return out

    @staticmethod
    def _season(pkg: dict) -> Season | None:
        season = pkg.get("season")
        if not season:
            return None
        return Season(months=season.get("months"), start=season.get("start"), end=season.get("end"))

    def _in_season(self, pkg: dict, day: str) -> bool:
        season = self._season(pkg)
        return season is None or season.includes(day)

    def _season_arg(self, value) -> dict | None:
        """A season from a request: {months: [4, ..., 10]} or {start: 'MM-DD', end: 'MM-DD'};
        {} or null: all year."""
        if value in (None, "", {}):
            return None
        if not isinstance(value, dict):
            raise Invalid("season is {months: [month numbers]} or {start: 'MM-DD', end: 'MM-DD'}.")
        try:
            season = Season(months=value.get("months"), start=value.get("start"), end=value.get("end"))
        except (TypeError, ValueError) as err:
            raise Invalid(str(err)) from None
        return {"months": list(season.months)} if season.months else {"start": season.start, "end": season.end}

    def _out_of_service_on(self, node_id: str | None, day: str) -> dict | None:
        """The out-of-service entry that holds a position or an item (or the position or
        item it's inside) on ``day``: from its first day to the day before its return."""
        seen: set = set()
        while node_id and node_id not in seen:
            seen.add(node_id)
            node = self.s.node(self.org, node_id)
            if node is None:
                return None
            entry = node.get("out_of_service")
            if entry and entry["from"] <= day and not (entry.get("until") and day >= entry["until"]):
                return {**entry, "id": node["id"], "name": node.get("name", "")}
            parent = self._parent(node_id) if node["label"] in ("Position", "Item") else None
            node_id = parent and parent["id"]
        return None

    def _cadence(self, pkg: dict):
        """A package's dates: a ``Cadence`` on the calendar, or an ``HourCadence`` (a package
        by operating hours), the same per read."""
        if pkg.get("unit") == "hours":
            memo = self._memo.setdefault("hour_cadence", {})
            key = (pkg["id"], pkg["every"], pkg["anchor"], repr(pkg.get("hours")), repr(pkg.get("restart")), self.today())
            if key not in memo:
                memo[key] = HourCadence(self, pkg)
            return memo[key]
        return self._calendar_cadence(pkg)

    @staticmethod
    def _calendar_cadence(pkg: dict) -> Cadence:
        pattern = pkg.get("pattern") or {}
        cad = Cadence(pkg["every"], pkg["unit"], pkg["anchor"], weekday=pattern.get("weekday"),
                      nth=pattern.get("nth"), day=pattern.get("day"), month=pattern.get("month"))
        return restarted_cadence(pkg, cad)  # counted from its restart, if it has one (restart_visits.py)

    @staticmethod
    def _tolerance_days(pkg: dict) -> int:
        """The days after a visit's date it's still on time (none for a tolerance in hours:
        a package by operating hours goes by its readings, visit_lateness.py)."""
        tol = pkg.get("tolerance") or {}
        return int(tol.get("amount") or 0) if tol.get("unit", "days") == "days" else 0

    def _package_index(self) -> dict:
        """Each task in a package that isn't retired: {task_id: {package, root, member,
        active}}; active when neither it nor a package it's layered on is paused."""
        return self._until_written("package_index", ("WorkPackage", "LAYERED_ON"), self._packaged_tasks)

    def _packaged_tasks(self) -> dict:
        out: dict = {}
        for pkg in self.s.nodes(self.org, "WorkPackage"):
            if pkg.get("retired"):
                continue
            chain = self._package_chain(pkg)
            status = self._package_status(chain)
            for member in pkg.get("members") or []:
                out[member["task_id"]] = {"package": pkg, "root": chain[-1], "member": member,
                                          "active": status == "active", "held": status == "paused"}
        return out

    def _owed(self, task: dict) -> bool:
        """Not done on a visit it was on (released at close), and not done since."""
        owed = task.get("owed_from")
        return bool(owed) and owed > self._owed_since(task)

    def _owed_since(self, task: dict) -> str:
        """The day after which a visit a packaged task was left off is still owed: when it was last done, or
        it or its package restarted since. A task required by law stays owed when its package restarts: that
        doesn't record it as done."""
        done = self.restarted(task).get("last_done") or ""
        entry = self._package_index().get(task["id"]) if task.get("source") != BY_LAW else None
        again = entry and in_force(entry["root"])
        return max(done, again["from"]) if again else done

    def _carried_overdue(self, task: dict) -> dict | None:
        """What a task was overdue by when it joined its package ({due, on, last_done}): until it's done, or
        it or its package restarts (as a visit it was left off, _owed_since)."""
        carried = task.get("carried_overdue")
        if not carried or carried.get("last_done") != task.get("last_done"):
            return None
        return carried if carried["due"] > self._owed_since(task) else None

    def _step(self, pkg: dict, day: str | None) -> str | None:
        """``day`` plus the package's interval: calendar units, or (by operating hours) the day
        the counter reaches its reading on ``day`` plus the interval (a day later at least)."""
        if day is None:
            return None
        if pkg.get("unit") != "hours":
            return add_interval(day, pkg["every"], pkg["unit"])
        cad = self._cadence(pkg)
        found = cad.date_of(cad.reading_at(day) + cad.every)
        if found is None:
            return None
        return max(found, date.fromisoformat(day[:10]) + timedelta(days=1)).isoformat()

    def _next_root_visit(self, root: dict, after: str) -> str | None:
        """The top package's visit after ``after``: the next fixed date, or (counted from
        the last visit) ``after`` plus the interval. For one linked to a bigger package, the next
        that's held: not one that's covered (visits_meet.py)."""
        story = self._meets(root)
        return self._own_next(root, after) if story is None else self._next_held(story, root, after)

    def _into_season(self, pkg: dict, day: str | None) -> str | None:
        """``day``, or the first day on or after it in the package's season."""
        for _ in range(367):
            if day is None or self._in_season(pkg, day):
                return day
            day = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
        return None

    def _visit_number(self, root: dict, visit_on: str, raised: int) -> int:
        """A visit's number, the first being 1: by the calendar (fixed dates), or the
        work orders raised before it (counted from the last visit). Covered visits have theirs too."""
        met = self._met(root, visit_on)
        if met is not None:
            return met.number
        if root["timing"] == "fixed":
            return self._cadence(root).number(visit_on)
        return raised + 1

    def _visit_tasks(self, root: dict, tree: list[dict], visit_on: str, number: int, skip=frozenset(),
                     covered_by=(), owed: bool = True, with_covered: bool = False) -> list[tuple[dict, dict, dict]]:
        """The tasks due on one visit of a top package, in order, as (task, package,
        member): the top package's by their visit rule, each layer's on its own visits,
        and (owed) any owed task. skip: tasks left off (on the work order already, or with a
        work order of their own). A task covered by another on the visit (or by
        ``covered_by``: members already on its work order) is left off (not when
        ``with_covered``)."""
        due = []
        for pkg in tree:
            if pkg["id"] == root["id"]:
                on_visit, n = True, number
            else:
                cad = self._cadence(pkg)
                on_visit = cad.includes(visit_on) and self._in_season(pkg, visit_on)
                n = cad.number(visit_on) if on_visit else 0
            for member in pkg.get("members") or []:
                task = self.s.node(self.org, member["task_id"], "Task")
                if task is None or task.get("retired") or task["id"] in skip:
                    continue
                subject = _subject(self.s, self.org, task)
                if not subject or subject.get("retired") or self._out_of_service_on(subject["id"], visit_on):
                    continue
                by_rule = on_visit and self._own_turn(task, self._package_index().get(task["id"]), member, n, visit_on)
                if by_rule or (owed and self._owed(task)):
                    due.append((task, pkg, member))
        covering = {sid for member in [*(m for _, _, m in due), *covered_by] for sid in member.get("suppresses") or []}
        return [x for x in due if with_covered or x[0]["id"] not in covering]

    def _package_state(self, root: dict) -> dict:
        """A top package's work orders and visits now: open (its open work order, with
        on_open: the tasks on it, and lateness), last (the last closed), raised (how many,
        cancelled aside), next_visit (when none is open), owed (that visit's lateness, once its day has
        passed), tolerance_days. Linked to a bigger package, next_visit is the next one held, and
        covered lists the ones before it that aren't (visits_meet.py: Met)."""
        today = self.today()
        memo = self._memo.setdefault("package_state", {})
        if (root["id"], today) in memo:
            return memo[(root["id"], today)]
        tol, story = self._tolerance_days(root), self._story_sentinel(root)
        wos = sorted((w for w in self.s.inn(self.org, root["id"], "RAISED_FROM")
                      if w["label"] == "WorkOrder" and w.get("status") != "cancelled"),
                     key=lambda w: (w.get("visit_on") or "", w["number"]))
        # Work orders off: one left open from before is hidden, and the visits go on as planned.
        open_wo = next((w for w in wos if w["status"] in OPEN_STATUSES), None) if work_management_on(self) else None
        last = max((w for w in wos if w["status"] == "closed"), key=lambda w: (w.get("closed") or "", w["number"]),
                   default=None)
        state = {"open": open_wo, "last": last, "raised": (
                     self._raised_since(root, wos) + self.visits_skipped(root) + len(self._covers_kept(root))),
                 "tolerance_days": tol, "next_visit": None, "owed": None, "on_open": set()}
        memo[(root["id"], today)] = state  # before it's filled in: how late a visit is asks for the day it's held
        if open_wo:
            state["on_open"] = {t["id"] for t in self.s.out(self.org, open_wo["id"], "FOR")}
            state |= self.visit_lateness(root, open_wo, tol, today)
        else:
            state |= self.next_package_visit(root, last, tol, today)  # visits put off or skipped: visit_moves.py
        if story is not None:
            self._begin_story(root, state, story)
        if not open_wo:
            state["owed"] = self._owed_visit(root, state["next_visit"], today)
        return state

    def _first_visit(self, root: dict, last: dict | None, tol: int, today: str) -> str | None:
        """The next visit when no work order is open: on fixed dates the first one owed, passed or to
        come (visits_owed.py); counted from the last visit, its close date plus the interval, else
        the first from the anchor. With work orders switched off, a fixed visit past its
        tolerance is passed over."""
        start = max(root["anchor"], root.get("created") or root["anchor"])
        again = self._restarted_first(root, last)
        if again:
            return again
        if root["timing"] == "from_last_visit":
            if last is None and root.get("unit") == "hours":
                found = self._cadence(root).on_or_after(start)
                return found and found.isoformat()
            return self._into_season(root, start if last is None else self._after_job(root, last))
        if work_management_on(self):
            return self._first_visit_owed(root, last, today)
        cad = self._cadence(root)
        if last is not None:
            found = cad.after(max(last["closed"], last.get("visit_on") or last["closed"]))
        else:
            found = cad.on_or_after(start)
        floor = (date.fromisoformat(today) - timedelta(days=tol)).isoformat()
        if found is not None and found.isoformat() < floor:
            found = self._meter_visit(root, found, floor) or cad.on_or_after(floor)
        day = found and found.isoformat()
        if day and not self._in_season(root, day):
            day = self._next_root_visit(root, day)
        return day

    def _lateness(self, root: dict, visit_on: str, tol: int, today: str, hours: float | None = None) -> dict:
        """How late an open work order is: late once today is past its visit's date plus
        the tolerance, counting only days its package was neither paused nor out of season
        (the clock stops then, and carries on from the day it's back). While paused, or out
        of season today, it isn't late at all. visits_missed counts the visits (its own
        included), not in a pause or out of service, whose on-time days have passed while it's been open.
        With a tolerance in hours it goes by the counter's readings instead, from the
        visit's ``hours`` (visit_lateness.py)."""
        by_meter = self._meter_lateness(root, visit_on, hours, today)
        if by_meter is not None:
            return by_meter
        spans = self._pause_spans(root)
        season = self._season(root)

        def stopped(day: str) -> bool:
            return any(a <= day and (b is None or day < b) for a, b, _ in spans) or (
                season is not None and not season.includes(day))

        on_time_until = (date.fromisoformat(visit_on) + timedelta(days=tol)).isoformat()
        paused = bool(self._pause_now(root, today))
        out_of_season = season is not None and not season.includes(today)
        days, day = 0, date.fromisoformat(on_time_until) + timedelta(days=1)
        end = date.fromisoformat(today)
        if (end - day).days > 3660:
            day = end - timedelta(days=3660)
        while day <= end:
            days += not stopped(day.isoformat())
            day += timedelta(days=1)
        late = days > 0 and not paused and not out_of_season
        missed, visit = 0, visit_on
        while late and visit and missed < 1000:
            if (date.fromisoformat(visit) + timedelta(days=tol)).isoformat() >= today:
                break
            missed += not stopped(visit) and not self._was_out(root, visit)
            visit = self._next_root_visit(root, visit)
        return {"late": late, "on_time_until": on_time_until, "visits_missed": missed if late else 0,
                "days_late": days if late else 0, "paused": paused, "out_of_season": out_of_season}

    def _package_upcoming(self, root: dict) -> list[tuple[str, set]]:
        """The top package's coming visits (after its open work order's, else from the
        next) with the tasks due on each, until every member has one (at most
        _LOOKAHEAD_VISITS visits, _LOOKAHEAD_DAYS days)."""
        memo = self._memo.setdefault("package_upcoming", {})
        key = (root["id"], self.today())
        if key in memo:
            return memo[key]
        state = self._package_state(root)
        tree = self._package_tree(root, active_only=True)
        wanted = {m["task_id"] for pkg in tree for m in pkg.get("members") or []} - state["on_open"]
        if state["open"]:
            day = self._next_root_visit(root, state["open"].get("covers_to") or state["open"]["visit_on"])
        else:
            day = state["next_visit"]
        until = (date.fromisoformat(self.today()) + timedelta(days=self._LOOKAHEAD_DAYS)).isoformat()
        out: list[tuple[str, set]] = []
        while day and day <= until and len(out) < self._LOOKAHEAD_VISITS and wanted:
            number = self._visit_number(root, day, state["raised"] + len(out))
            due = self._visit_tasks if state["open"] else self._visit_lines
            ids = {t["id"] for t, _, _ in due(root, tree, day, number, skip=state["on_open"])}
            out.append((day, ids))
            wanted -= ids
            day = self._next_root_visit(root, day)
        memo[key] = out
        return out

    def _hours_due_at(self, root: dict, count: int) -> list[dict]:
        """A package by operating hours whose hours can't be put on dates (no operating plan and
        no counter rate; running_clock's rule: no duty, it stays in hours): its next visits by
        the reading each is due at ("due at 150 h"), never a made-up date."""
        out = []
        for k, hours in self._cadence(root).coming_marks(count):
            number = k + 1 + self._cadence(root).shift
            ids = sorted(m["task_id"] for m in root.get("members") or []
                         if (task := self.s.node(self.org, m["task_id"])) and task.get("retired") is not True
                         and self._own_turn(task, self._package_index().get(task["id"]), m, number, None))
            out.append({"on": None, "hours": hours, "due_at": f"due at {hours:,.6g} h", "task_ids": ids})
        return out

    def _after_job(self, root: dict, last: dict) -> str | None:
        """The visit after a finished one of a package counted from its last visit: from the day it was done
        or, moved to a bigger package's and keeping its dates, from its own date."""
        visit = last.get("visit") or {}
        if visit.get("moved") != "joined" or visit.get("clock") != "keep":
            return self._step(root, last["closed"])
        if root.get("unit") != "hours" or last.get("visit_hours") is None:
            return self._step(root, last["visit_on"])
        found = self._cadence(root).date_of(float(last["visit_hours"]) + float(root["every"]))
        return found and max(found.isoformat(), last["closed"])

    def _package_next_visits(self, root: dict, count: int) -> list[dict]:
        """The top package's visits to come, for its page: the open visit first (its work
        order's tasks, its number and whether it's late), then the next ``count`` visits,
        each with the tasks its visit rules put on it (every task on every visit, an every-Nth
        task on its visits). A task on the open work order still falls on the later visits by
        its rule; one owed from the last visit goes on the first visit to come only. One a bigger package's
        visit covers isn't among them (covered_among)."""
        state = self._package_state(root)
        tree = self._package_tree(root, active_only=True)
        out: list[dict] = []
        wo = state["open"]
        if wo:
            out.append({"on": wo["visit_on"], "task_ids": sorted(state["on_open"]),
                        **({"hours": wo.get("visit_hours")} if root["unit"] == "hours" else {}),
                        "open_work_order": {"id": wo["id"], "number": wo["number"], "late": bool(state.get("late"))}})
            day = self._next_root_visit(root, wo.get("covers_to") or wo["visit_on"])
        else:
            day = state["next_visit"]
        until = (date.fromisoformat(self.today()) + timedelta(days=self._LOOKAHEAD_DAYS)).isoformat()
        coming = 0
        owed = state["owed"]
        if day and not wo and day < self.today() and root["timing"] == "fixed" and work_management_on(self):
            # Passed with no work order: one job is still to do, for it and the visits passed since (on the day
            # it was put off to, when that's still to come).
            lines = self._visit_lines(root, tree, day, 0)
            on = {t["id"] for t, _, _ in lines}
            ids = on | {t["id"] for t, _, _ in self._lines_since(root, tree, day, on, frozenset())[0]}
            out.append({"on": day, "task_ids": sorted(ids)}
                       | ({"owed": True, "late": owed["late"], "visits_missed": owed["visits_missed"]} if owed else {})
                       | ({"hours": self._visit_hours(root, day)} if root["unit"] == "hours" else {}))
            coming, day = 1, self._after_visit(root, day)
        # The first is listed however far off it is (every 5 years; 500 h at an hour a day).
        while day and (day <= until or (coming == 0 and not wo)) and coming < count:
            number = self._visit_number(root, day, state["raised"] + coming)
            ids = {t["id"] for t, _, _ in self._visit_tasks(root, tree, day, number, owed=not wo and coming == 0)}
            if wo and root["timing"] == "fixed" and day < self.today() and ids <= state["on_open"]:
                # Passed since, and all its tasks are on the open job: that job does them, once.
                day = self._next_root_visit(root, day)
                continue
            out.append({"on": day, "task_ids": sorted(ids)}
                       | ({"owed": True, "late": owed["late"], "visits_missed": owed["visits_missed"]}
                          if owed and coming == 0 else {})
                       | ({"hours": self._met_hours(root, day)} if root["unit"] == "hours" else {}))
            coming += 1
            day = self._next_root_visit(root, day)
        if root["unit"] == "hours" and coming == 0 and not wo and self._pause_now(root) is None:
            out += self._hours_due_at(root, count)
        return [self.package_visit_row(root, {**v, "tasks": len(v["task_ids"])}) for v in out]

    def _later_visit(self, root: dict, pkg: dict, member: dict, after: str) -> str | None:
        """A member's next visit past the look-ahead: its own package's next date by its
        visit rule (covering by other tasks aside)."""
        task = self.s.node(self.org, member["task_id"], "Task") or {"id": member["task_id"]}
        entry = self._package_index().get(task["id"])
        cad = self._cadence(pkg) if pkg["id"] != root["id"] or root["timing"] == "fixed" else None
        met = self._meets(root) if pkg["id"] == root["id"] else None  # linked: on the visits that are held
        day: str | None = after
        for _ in range(200):
            if met is not None:
                day = self._next_held(met, root, day)
            elif cad is not None:
                found = cad.after(day)
                day = found and found.isoformat()
            else:
                day = self._step(root, day)
            if day is None:
                return None
            if self._own_turn(task, entry, member, self._visit_number(root, day, 0) if met else cad and cad.number(day),
                              day):
                return day
        return None

    def _far_visit(self, root: dict, state: dict, task: dict) -> str | None:
        """A member's next visit when the package has none within the look-ahead (every 5
        years; 500 h at an hour a day): the first of its visits to come that it's due on."""
        if state["open"]:
            day = self._next_root_visit(root, state["open"].get("covers_to") or state["open"]["visit_on"])
        else:
            day = state["next_visit"]
        tree = self._package_tree(root, active_only=True)
        for i in range(100):
            if day is None:
                return None
            number = self._visit_number(root, day, state["raised"] + i)
            if any(t["id"] == task["id"] for t, _, _ in self._visit_tasks(root, tree, day, number)):
                return day
            day = self._next_root_visit(root, day)
        return None

    def _package_due(self, task: dict, entry: dict) -> dict:
        """A member task's due date from its package: the visit of the open work order
        it's on, else the next visit it's due on. Overdue once that visit is late."""
        pkg, root = entry["package"], entry["root"]
        brief = {"id": pkg["id"], "name": pkg["name"], "active": entry["active"]}
        if not entry["active"]:
            # Paused: held, not raised on its own, and not overdue. Due again on the first
            # visit on or after the return date (none while open-ended).
            pauses = [x for x in (self._pause_now(p) for p in self._package_chain(pkg)) if x]
            if not pauses:
                return {"package": brief}
            until = None if any(not x["until"] for x in pauses) else max(x["until"] for x in pauses)
            nxt = None
            if until:
                before = (date.fromisoformat(until) - timedelta(days=1)).isoformat()
                nxt = self._next_root_visit(root, before)
            return {"package": {**brief, "paused_until": until}, "next_due": nxt, "overdue": False,
                    "due_by": "package", "held": True}
        state = self._package_state(root)
        if state["open"]:  # the visit being done now: the next is raised once it's closed
            brief["open_work_order"] = {k: state["open"][k] for k in ("id", "number")}
        if task["id"] in state["on_open"]:
            nxt = self.visit_due(state["open"])
            return {"package": brief, "next_due": nxt, "overdue": bool(state.get("late")), "due_by": "package"}
        elif own := self._own_job_due(task, entry):
            return own  # counted from its own day, and no visit fits: a job of its own (restart_visits.py)
        else:
            upcoming = self._package_upcoming(root)
            nxt = next((d for d, ids in upcoming if task["id"] in ids), None)
            if nxt is None and upcoming:
                nxt = self._later_visit(root, pkg, entry["member"], upcoming[-1][0])
            elif nxt is None:
                nxt = self._far_visit(root, state, task)
        late = self._owed_visit(root, nxt, self.today())
        if state.get("covered"):
            brief["covered"] = [self.covered_view(row) for row in state["covered"]]
        out = {"package": brief, "next_due": nxt, "overdue": bool(late and late["late"]), "due_by": "package"}
        if late:
            brief["owed_visit"] = late
        if root.get("unit") == "hours" and nxt is None:
            # No date to put it on (no duty, no counter rate): due at a reading instead.
            due = next((v for v in self._hours_due_at(root, 100) if task["id"] in v["task_ids"]), None)
            if due:
                out |= {"due_at_reading": due["hours"], "due_at": due["due_at"]}
        elif root.get("unit") == "hours" and nxt:
            out["due_at_reading"] = self._visit_hours(root, nxt)
        return self.package_task_due(root, out)

    # -- making and changing packages --

    def _in_area(self, area: dict, subject: dict) -> bool:
        """Whether a task's subject is inside a package's area: its position or a position
        inside it; or at its location (a position there, set or inherited, or the
        location or one inside it)."""
        if area["label"] == "Position":
            return subject["label"] == "Position" and (
                subject["id"] == area["id"] or area["id"] in self._ancestor_ids(subject["id"]))
        inside = set(self._location_ids_in(area["id"]))
        if subject["label"] == "Location":
            return subject["id"] in inside
        if subject["label"] != "Position":
            return False
        loc = self._located(subject["id"])[0]
        return bool(loc) and loc["id"] in inside

    def _package_task(self, task_id, area: dict, joining: str | None = None, by_hours: bool = False) -> dict:
        """A live task that can join a package on ``area`` (``joining``: the package it's
        joining, which may hold it already). ``by_hours``: a package by operating hours, which
        holds tasks by operating hours (a calendar package holds calendar tasks)."""
        task = self.s.node(self.org, str(task_id or ""), "Task")
        if task is None:
            raise Invalid(f"There's no task with id {task_id} in this workspace.")
        if task.get("retired"):
            raise Invalid(f"{task['name']} has been retired: restore it first.")
        subject = _subject(self.s, self.org, task)
        if subject is None or subject.get("retired"):
            raise Invalid(f"What {task['name']} is on has been retired.")
        if subject["label"] == "Item":
            raise Invalid(f"{task['name']} is an item's task: it follows the serial number, so it stays on its own.")
        if subject["id"] in self._design_ids():
            raise Invalid(f"{task['name']} is in a product's design: package it on the items built from it.")
        if by_hours:
            if _norm_unit(task["unit"]) != "hours":
                raise Invalid(f"{task['name']} goes by {task['unit']}: a package by operating hours holds tasks by "
                              "operating hours.")
        elif not _is_calendar(task["unit"]) or (task.get("also_unit") and not _is_calendar(task["also_unit"])):
            raise Invalid(f"{task['name']} goes by use: a calendar package holds calendar tasks. Put it in a package "
                          "by operating hours (unit hours) on its position, or leave it on its own.")
        if task.get("include_positions"):
            raise Invalid(f"{task['name']} is a round (a line for each position at its location): it stays on its own.")
        if (task.get("rule") or {}).get("kind") == "shutdowns":
            # Done at the shutdowns: only a shutdown's visits are those (how_often.py).
            pkg = self.s.node(self.org, joining, "WorkPackage") if joining else None
            if not (pkg and self._package_chain(pkg)[-1].get("shutdown")):
                raise Invalid(f"{task['name']} is done at planned shutdowns: it joins a shutdown package only. Make "
                              "the package a shutdown first, or give the task a calendar rule.")
        if area["label"] == "Position":
            # Any task on the same asset (Derryn, 22 Nov 2026): the package then lives where its
            # tasks meet (_package_subject), which moves up when a task from another branch joins.
            if subject["label"] != "Position" or self._asset_top(subject["id"]) != self._asset_top(area["id"]):
                there = (self.s.node(self.org, self._asset_top(subject["id"])) or subject) if subject["label"] == "Position" else subject
                here = self.s.node(self.org, self._asset_top(area["id"])) or area
                raise Invalid(f"{task['name']} is on {there['name']}, another asset: a package's tasks are all on "
                              f"one asset, and this one's are on {here['name']}. Make a package on "
                              f"{there['name']} for it.")
        elif not self._in_area(area, subject):
            raise Invalid(f"{task['name']} is on {subject['name']}, which isn't {area['name']} or inside it: a "
                          "package on a location holds the tasks at it (positions located there, or the location "
                          "itself).")
        home = self._package_index().get(task["id"])
        if home and home["package"]["id"] != joining:
            raise Invalid(f"{task['name']} is already in {home['package']['name']}: a task has one home package. "
                          "Remove it from there first, or add a second task for the other schedule.")
        return task

    def _member_arg(self, value) -> dict:
        """A member's settings from a request: a task id, or {task_id, visit_rule?,
        every_nth?, suppresses?}."""
        if isinstance(value, str):
            value = {"task_id": value}
        if not isinstance(value, dict) or not value.get("task_id"):
            raise Invalid("Each task is a task id, or {task_id, visit_rule?, every_nth?, suppresses?}.")
        rule = value.get("visit_rule") or "every"
        if rule not in self.VISIT_RULES:
            raise Invalid("visit_rule is every (on every visit) or nth (on the first visit and every Nth after: "
                          "every_nth).")
        out = {"task_id": str(value["task_id"]), "visit_rule": rule}
        if rule == "nth":
            n = _number(value.get("every_nth"), "every_nth (every how many visits)", 2, 100)
            if not float(n).is_integer():
                raise Invalid("every_nth is a whole number of visits, 2 or more.")
            out["every_nth"] = int(n)
        elif value.get("every_nth") not in (None, ""):
            raise Invalid("every_nth goes with visit_rule nth.")
        suppresses = [str(x) for x in _list(value.get("suppresses"), "tasks it covers")]
        if out["task_id"] in suppresses:
            raise Invalid("A task can't cover itself.")
        if suppresses:
            out["suppresses"] = list(dict.fromkeys(suppresses))
        return out

    def _check_suppresses(self, members: list[dict], tree_ids: set) -> None:
        """Each task a member covers is in the same package or its layers."""
        for member in members:
            for sid in member.get("suppresses") or []:
                if sid not in tree_ids:
                    raise Invalid(f"A task can cover only tasks in the same package or its layers; {sid} isn't "
                                  "one of them.")

    def _tree_task_ids(self, pkg: dict | None) -> set:
        if pkg is None:
            return set()
        root = self._package_chain(pkg)[-1]
        return {m["task_id"] for p in self._package_tree(root) for m in p.get("members") or []}

    def _tolerance_arg(self, amount, unit) -> dict | None:
        if amount in (None, ""):
            return None
        unit = unit or "days"
        if unit not in self.TOLERANCE_UNITS:
            raise Invalid("tolerance_unit is days or hours.")
        if unit == "hours":
            return {"amount": _number(amount, "tolerance", 0, MAX_USE_INTERVAL), "unit": "hours"}
        days = _number(amount, "tolerance", 0, 366)
        if not float(days).is_integer():
            raise Invalid("A tolerance in days is a whole number (on Saturdays with Sunday still on time: 1).")
        return {"amount": int(days), "unit": "days"}

    def _cadence_fields(self, timing, every, unit, weekday, nth, day, anchor, month=None) -> dict:
        """A package's timing and cadence, checked: the payload's fields."""
        if timing not in self.PACKAGE_TIMINGS:
            raise Invalid("The next one counts from the plan's dates (timing fixed: every Saturday) or the day it was "
                          "done (timing from_last_visit: the interval after the last visit closed).")
        unit = _norm_unit(unit) or "weeks"
        if unit == "hours":
            # By operating hours (Nov 2026): every so many hours on the position's hours counter.
            n = _interval(every, unit, "package's interval (every)")
            if not float(n).is_integer():
                raise Invalid("every is a whole number of operating hours (a 50 h service: 50).")
            if any(v not in (None, "") for v in (weekday, nth, day, month)):
                raise Invalid("A package by operating hours has no weekday, nth, day or month: its visits come every "
                              "so many hours the position runs.")
            return {"timing": timing, "every": int(n), "unit": "hours", "pattern": None,
                    "anchor": _day(anchor, "anchor date", self.today())}
        if unit not in CALENDAR_UNITS:
            raise Invalid("A package's unit is days, weeks, months or years, or hours (operating hours, on the "
                          "position's hours counter).")
        n = _interval(every, unit, "package's interval (every)")
        if not float(n).is_integer():
            raise Invalid("every is a whole number of days, weeks, months or years.")
        pattern = {k: v for k, v in (("weekday", weekday), ("nth", nth), ("day", day), ("month", month))
                   if v not in (None, "")}
        if pattern and timing != "fixed":
            raise Invalid("A pattern (weekday, nth, day, month) goes with the plan's dates (timing fixed): counted "
                          "from the day it was done, the next is the close date plus the interval.")
        anchor = _day(anchor, "anchor date", self.today())
        try:
            cad = Cadence(int(n), unit, anchor, weekday=pattern.get("weekday"), nth=pattern.get("nth"),
                          day=pattern.get("day"), month=pattern.get("month"))
        except (TypeError, ValueError) as err:
            raise Invalid(str(err)) from None
        pattern = {k: v for k, v in (("weekday", cad.weekday), ("nth", cad.nth), ("day", cad.day),
                                     ("month", cad.month)) if v is not None}
        return {"timing": timing, "every": int(n), "unit": unit, "pattern": pattern or None, "anchor": anchor}

    def _hours_fields(self, area: dict, anchor_day: str, anchor_reading=None) -> dict:
        """A package by operating hours: the hours counter on its position it goes by, the reading
        it counts from (default the counter on the anchor date, else 0) and whether the anchor is
        itself a visit (only when it's still ahead of the counter)."""
        if area["label"] != "Position":
            raise Invalid("A package by operating hours goes on a position, by its hours counter: give position_id.")
        counter = _counter_on(self.s, self.org, area["id"], "hours")
        if counter is None:
            raise Invalid(f"{area['name']} has no hours counter: add one (maintenance measurements.add_point, kind "
                          "counter, unit hours) and record its reading, then make the package.")
        readings = _readings(self.s, self.org, counter, self.tz)
        now = _reading_at(readings, anchor_day) if readings else None
        if now is None:
            now = float(readings[0]["value"]) if readings else 0.0
        start = float(now) if anchor_reading in (None, "") else _number(anchor_reading, "anchor reading", 0,
                                                                          MAX_USE_INTERVAL)
        return {"counter_id": counter["id"], "anchor_reading": start, "first_mark": 0 if start > now + 1e-9 else 1}

    def _check_layer_dates(self, fields: dict, parent: dict, name: str) -> None:
        """A layer visits on its parent's visits: each of its next dates must be one."""
        cad = self._cadence(fields)
        parent_cad = self._cadence(parent)
        start = max(fields["anchor"], self.today())
        for d in cad.dates(start, LATEST_DAY, limit=self._CHECK_LAYER_DATES):
            if not parent_cad.includes(d):
                raise Invalid(f"A layer visits on its parent's visits, and {d.isoformat()} isn't one of "
                              f"{parent['name']}'s: give {name} dates that fall on them (on a package every "
                              "Saturday: the first Saturday of the month, every 3 months on it for a quarterly).")

    def create_package(self, name, position_id=None, location_id=None, parent_id=None, timing="fixed", every=1,
                       unit="weeks", weekday=None, nth=None, day=None, anchor=None, tolerance=None,
                       tolerance_unit=None, trade="", notes="", tasks=None, season=None, month=None,
                       anchor_reading=None) -> dict:
        """A work package: tasks done together on one visit, raising one work order per
        visit. On exactly one of a position (its tasks on it or on positions inside it)
        or a location (tasks at it); a layer (parent_id) is on its parent's. Timing fixed
        (every ``every`` ``unit`` from ``anchor``, on a pattern if given: weekday every so
        many weeks; weekday with nth, or day, every so many months) or from_last_visit.
        tasks: task ids, or {task_id, visit_rule, every_nth, suppresses}. Unit hours: every so
        many operating hours on the position's hours counter, from ``anchor_reading`` (default
        its reading on the anchor date), holding tasks by operating hours."""
        name = _text(name, "package's name", required=True)
        given = [(k, v) for k, v in (("Position", position_id), ("Location", location_id)) if v not in (None, "")]
        parent = None
        if parent_id not in (None, ""):
            if given:
                raise Invalid("A layer is on its parent's position or location: leave position_id and location_id "
                              "out.")
            parent = self._live_package(parent_id)
            chain = self._package_chain(parent)
            if _norm_unit(unit) == "hours" or chain[-1].get("unit") == "hours":
                raise Invalid(self._NO_HOURS_LAYERS)
            if len(chain) > self.MAX_LAYER_DEPTH:
                raise Invalid(f"Layers go at most {self.MAX_LAYER_DEPTH} deep.")
            if chain[-1]["timing"] != "fixed" or timing != "fixed":
                raise Invalid("Layers go on packages with fixed dates, and have fixed dates themselves: they visit "
                              "on some of their parent's visits.")
            if tolerance not in (None, ""):
                raise Invalid("A layer's tasks go on its top package's work orders: set the tolerance there.")
            area = self._package_subject(parent)
            ref = {"parent_id": parent["id"]}
        else:
            if len(given) != 1:
                raise Invalid("Say what the package is on: exactly one of position_id or location_id (an item's "
                              "tasks stay on their own).")
            kind, rid = given[0]
            area = self._get(str(rid), kind)
            if area.get("retired"):
                raise Invalid(f"{area['name']} has been retired: restore it first.")
            if area["id"] in self._design_ids() or area.get("design_of"):
                raise Invalid(f"{area['name']} is in a product's design: tasks are packaged into visits on the "
                              "items built from it.")
            ref = {"position_id": area["id"]} if kind == "Position" else {"subject": {"kind": "location",
                                                                                         "id": area["id"]}}
        fields = self._cadence_fields(timing or "fixed", 1 if every in (None, "") else every, unit, weekday, nth,
                                      day, anchor, month)
        if parent is not None:
            self._check_layer_dates(fields, parent, name)
        by_hours = fields["unit"] == "hours"
        hours = self._hours_fields(area, fields["anchor"], anchor_reading) if by_hours else None
        if not by_hours and anchor_reading not in (None, ""):
            raise Invalid("anchor_reading goes with a package by operating hours (unit hours).")
        if by_hours and season not in (None, "", {}):
            raise Invalid("A package by operating hours has no season: its visits come as the position runs.")
        members = [self._member_arg(t) for t in _list(tasks, "tasks", self.MAX_PACKAGE_TASKS)]
        ids = [mm["task_id"] for mm in members]
        if len(set(ids)) != len(ids):
            raise Invalid("A task is listed twice.")
        for mm in members:
            self._package_task(mm["task_id"], area, by_hours=by_hours)
        self._check_suppresses(members, self._tree_task_ids(parent) | set(ids))
        self._quota("WorkPackage", self.MAX_PACKAGES, what="work packages")
        pid = new_id()
        tol = self._tolerance_arg(tolerance, tolerance_unit)
        months = self._season_arg(season)
        late = self._overdue_before_packaging(ids)
        self._emit("package.created", {
            "id": pid, "name": name, **ref, **fields, "trade": _text(trade, "trade"), "notes": _text(notes, "notes"),
            "tasks": members, "on": self.today()} | ({"tolerance": tol} if tol else {})
            | ({"season": months} if months else {}) | ({"hours": hours} if hours else {}))
        self._carry_overdue(pid, late)
        return self.package(pid)

    def _overdue_before_packaging(self, task_ids) -> dict[str, dict]:
        """The tasks overdue now on their own schedule (or their open work order's), before
        they join a package: {task_id: {due, last_done}}."""
        out = {}
        for tid in task_ids:
            task = self.s.node(self.org, tid, "Task")
            view = task and self._task_view(task)
            if view and view["overdue"] and view["next_due"]:
                out[tid] = {"due": view["next_due"], "last_done": task.get("last_done")}
        return out

    def _carry_overdue(self, package_id: str, late: dict[str, dict]) -> None:
        """Tasks that were overdue when they joined the package stay overdue, from their own
        due date, until they're done: the package's next visit doesn't make them on time."""
        for tid, was in late.items():
            self._emit("task.overdue_carried", {"id": package_id, "task_id": tid, "due": was["due"],
                                                "last_done": was["last_done"], "on": self.today()})

    def update_package(self, package_id: str, name=None, timing=None, every=None, unit=None, weekday=None, nth=None,
                       day=None, clear_pattern=False, anchor=None, tolerance=None, tolerance_unit=None, trade=None,
                       notes=None, tasks=None, season=..., month=None, anchor_reading=None) -> dict:
        """Change a package: its name, timing and cadence (a weekday, nth or day replaces
        the pattern; clear_pattern removes it), anchor, tolerance (0 removes it), trade,
        notes, or members' visit rules (tasks: [{task_id, visit_rule, every_nth,
        suppresses}] for tasks in it already). Its work orders already raised stay as
        they are."""
        pkg = self._live_package(package_id)
        chain = self._package_chain(pkg)
        parent = chain[1] if len(chain) > 1 else None
        changes: dict = {}
        if name is not None:
            changes["name"] = _text(name, "package's name", required=True)
        if trade is not None:
            changes["trade"] = _text(trade, "trade")
        if notes is not None:
            changes["notes"] = _text(notes, "notes")
        timing_given = any(v not in (None, "") for v in (timing, every, unit, weekday, nth, day, anchor, month)) \
            or clear_pattern
        by_hours = pkg.get("unit") == "hours"
        if unit not in (None, "") and (_norm_unit(unit) == "hours") != by_hours:
            raise Invalid("A package goes by the calendar or by operating hours for good: make a new package for the "
                          "other kind (its tasks can move to it).")
        if anchor_reading not in (None, "") and not by_hours:
            raise Invalid("anchor_reading goes with a package by operating hours (unit hours).")
        if by_hours and season not in (..., None, {}):
            raise Invalid("A package by operating hours has no season: its visits come as the position runs.")
        if timing_given or anchor_reading not in (None, ""):
            pattern = dict(pkg.get("pattern") or {})
            if clear_pattern or any(v not in (None, "") for v in (weekday, nth, day, month)):
                pattern = {k: v for k, v in (("weekday", weekday), ("nth", nth), ("day", day), ("month", month))
                           if v not in (None, "")}
            fields = self._cadence_fields(timing or pkg["timing"], pkg["every"] if every in (None, "") else every,
                                          unit or pkg["unit"], pattern.get("weekday"), pattern.get("nth"),
                                          pattern.get("day"), anchor or pkg["anchor"], pattern.get("month"))
            layers = self._package_layers(pkg["id"])
            if parent is not None:
                if fields["timing"] != "fixed":
                    raise Invalid("A layer has fixed dates: it visits on some of its parent's visits.")
                self._check_layer_dates(fields, parent, pkg["name"])
            if layers and fields["timing"] != "fixed":
                raise Invalid(f"{pkg['name']} has layers, which visit on its fixed dates: keep it fixed, or retire "
                              "them first.")
            for layer in layers:
                self._check_layer_dates(layer, {**pkg, **fields}, layer["name"])
            changes |= {k: v for k, v in fields.items() if v != pkg.get(k)}
            if by_hours:
                area = self._package_made_on(pkg)
                kept = (pkg.get("hours") or {}).get("anchor_reading") if anchor in (None, "") else None
                hours = self._hours_fields(area, fields["anchor"], anchor_reading if anchor_reading not in (None, "")
                                           else kept)
                if hours != pkg.get("hours"):
                    changes["hours"] = hours
        if tolerance not in (None, ""):
            if parent is not None:
                raise Invalid("A layer's tasks go on its top package's work orders: set the tolerance there.")
            tol = self._tolerance_arg(tolerance, tolerance_unit)
            changes["tolerance"] = tol if tol and tol["amount"] else None
        if season is not ...:
            changes["season"] = self._season_arg(season)
        if tasks not in (None, ""):
            members = {m["task_id"]: dict(m) for m in pkg.get("members") or []}
            for value in _list(tasks, "tasks", self.MAX_PACKAGE_TASKS):
                setting = self._member_arg(value)
                if setting["task_id"] not in members:
                    raise Invalid(f"Task {setting['task_id']} isn't in {pkg['name']}: add it with "
                                  "maintenance packages.add_task.")
                members[setting["task_id"]] = setting
            new = [members[m["task_id"]] for m in pkg.get("members") or []]
            self._check_suppresses(new, self._tree_task_ids(pkg))
            if new != (pkg.get("members") or []):
                changes["members"] = new
        changes = {k: v for k, v in changes.items() if v != pkg.get(k) or k == "members"}
        if changes:
            self._emit("package.updated", {"id": pkg["id"], "changes": changes, "on": self.today()})
        return self.package(pkg["id"])

    def add_package_task(self, package_id: str, task_id: str, visit_rule=None, every_nth=None, suppresses=None) -> dict:
        """A task into a package, on its visits by visit_rule (every, or nth with
        every_nth); suppresses: tasks in the package (or its layers) it covers on a visit."""
        pkg = self._live_package(package_id)
        if sum(1 for m in pkg.get("members") or []) >= self.MAX_PACKAGE_TASKS:
            raise Invalid(f"A package holds at most {self.MAX_PACKAGE_TASKS} tasks: add a layer, or another package.")
        member = self._member_arg({"task_id": task_id, "visit_rule": visit_rule, "every_nth": every_nth,
                                   "suppresses": suppresses})
        task = self._package_task(member["task_id"], self._package_subject(pkg), joining=pkg["id"],
                                  by_hours=self._package_chain(pkg)[-1].get("unit") == "hours")
        if any(m["task_id"] == task["id"] for m in pkg.get("members") or []):
            raise Invalid(f"{task['name']} is in {pkg['name']} already: change its visit rule with "
                          "maintenance packages.update (tasks).")
        self._check_suppresses([member], self._tree_task_ids(pkg) | {task["id"]})
        late = self._overdue_before_packaging([task["id"]])
        self._emit("package.task_added", {"id": pkg["id"], **member, "on": self.today()})
        self._carry_overdue(pkg["id"], late)
        return self.package(pkg["id"])

    def remove_package_task(self, package_id: str, task_id: str) -> dict:
        """Take a task out of a package: it's raised on its own again, by its own
        interval, counted from what the package's visits were (plan_dates.py), and by the date its
        next visit was put off to; a line already on an open work order stays there."""
        pkg = self._live_package(package_id)
        member = next((m for m in pkg.get("members") or [] if m["task_id"] == task_id), None)
        if member is None:
            raise Invalid(f"That task isn't in {pkg['name']}.")
        root = self._package_chain(pkg)[-1]
        skipped, put_off = self.skipped_on_visits(root, [task_id]), self.deferred_on_visits(root, [task_id])
        self._emit("package.task_removed", {"id": pkg["id"], "task_id": task_id, "on": self.today()})
        self.count_as_packaged(root, [task_id], skipped)
        self.carry_deferrals(put_off)
        return {**self.package(pkg["id"]), "removed": member}

    def pause_package(self, package_id: str, reason="", until=None, full_visit=True) -> dict:
        """Pause a package (and its layers): it raises nothing and its tasks are held (not
        raised on their own, not overdue) until ``until``, when it comes back by itself; no
        until is open-ended (allowed, and flagged). An open work order from it is frozen:
        it stays open and isn't late while paused. full_visit (default true): its first
        visit back carries every task that fell due while it was paused; false: it carries
        on from its next visit. A visit during it is never owed."""
        pkg = self._live_package(package_id)
        if self._pause_now(pkg):
            raise Invalid(f"{pkg['name']} is paused already" + (f" until {pkg['paused_until']}" if
                                                                pkg.get("paused_until") else "") +
                          ": resume it first, or change nothing.")
        reason = _text(reason, "reason", required=True)
        payload = {"id": pkg["id"], "on": self.today(), "reason": reason,
                   "full_visit": _flag_value(True if full_visit is None else full_visit, "full_visit")}
        if until not in (None, ""):
            payload["until"] = _day(until, "return date")
            if payload["until"] <= self.today():
                raise Invalid("The return date (until) is after today.")
        if self.actor:
            payload["by"] = self.actor
        self._emit("package.paused", payload)
        return self.package(pkg["id"])

    def resume_package(self, package_id: str, full_visit=None) -> dict:
        """Resume a paused package now (before its return date, or an open-ended pause), or
        acknowledge one that came back by itself. full_visit, when given, changes what its
        first visit back carries."""
        pkg = self._live_package(package_id)
        if not pkg.get("paused"):
            raise Invalid(f"{pkg['name']} isn't paused.")
        payload = {"id": pkg["id"], "on": self.today()}
        if full_visit is not None:
            payload["full_visit"] = _flag_value(full_visit, "full_visit")
        if self.actor:
            payload["by"] = self.actor
        previous = {"reason": pkg.get("paused_reason", ""), "until": pkg.get("paused_until")}
        self._emit("package.resumed", payload)
        return {**self.package(pkg["id"]), "previous": previous}

    def take_out_of_service(self, target_id: str, reason="", until=None, start=None) -> dict:
        """A position or an item out of service (a pump being rebuilt, a pool drained): from
        ``start`` (today) until ``until`` (or open-ended), with why. Tasks on it, or on a
        position inside it, aren't due, raised or late meanwhile, and a work package leaves
        their lines off its visits; they come back on the return date."""
        node = self.s.node(self.org, str(target_id or ""))
        if node is None or node["label"] not in ("Position", "Item"):
            raise Invalid("Out of service is for a position or an item: give its id.")
        self._not_retired_now(node)
        start = _day(start, "start date", self.today())
        payload = {"id": node["id"], "from": start, "reason": _text(reason, "reason", required=True),
                   "on": self.today()}
        if until not in (None, ""):
            payload["until"] = _day(until, "return date")
            if payload["until"] <= start:
                raise Invalid("The return date (until) is after the day it goes out of service.")
        if self.actor:
            payload["by"] = self.actor
        previous = node.get("out_of_service")
        self._emit("service.stopped", payload)
        return {"id": node["id"], "name": node["name"], "out_of_service": self._service_view(node["id"]),
                "previous": previous}

    def return_to_service(self, target_id: str, choice=None, tasks=None) -> dict:
        """Back in service now: its tasks are due again. ``choice`` says what their dates do for the time it
        was out (keep, the default; carry_on; restart), and ``tasks`` {task id: choice} any one's own
        (service_return.py; service_return lists what each would do)."""
        node = self.s.node(self.org, str(target_id or ""))
        if node is None or node["label"] not in ("Position", "Item"):
            raise Invalid("Out of service is for a position or an item: give its id.")
        if not node.get("out_of_service"):
            raise Invalid(f"{node['name']} isn't marked out of service.")
        dates = self.return_dates(node["id"], choice, tasks)
        previous = node["out_of_service"]
        self._emit("service.resumed", {"id": node["id"], "on": self.today()} | ({"by": self.actor} if self.actor else {}))
        if dates:
            self._emit("service.dates_set", dates)
        return {"id": node["id"], "name": node["name"], "out_of_service": None, "previous": previous,
                "dates": dates["tasks"] if dates else []}

    def _service_view(self, node_id: str) -> dict | None:
        """A position's or item's out-of-service mark, if any: whether it holds today, until
        when, and a flag when it's open-ended or past its date."""
        node = self.s.node(self.org, node_id) or {}
        entry = node.get("out_of_service")
        if not entry:
            return None
        today = self.today()
        now = entry["from"] <= today and not (entry.get("until") and today >= entry["until"])
        flag = "no_return_date" if not entry.get("until") else (
            "past_return_date" if today >= entry["until"] else None)
        return {**entry, "now": now, "flag": flag}

    def _not_retired_now(self, node: dict) -> None:
        if node.get("retired"):
            raise Invalid(f"{node.get('name', 'It')} has been retired.")

    def retire_package(self, package_id: str, reason="") -> dict:
        """Retire a package, with its layers: its tasks are raised on their own again and
        may join another package. Not while its work order is open."""
        pkg = self._live_package(package_id)
        if not self._package_parent(pkg["id"]):
            open_wo = self._package_state(pkg)["open"]
            if open_wo:
                raise Invalid(f"Work order #{open_wo['number']} from {pkg['name']} is still open: close or cancel "
                              "it first.")
        reason = _text(reason, "reason")
        root, tree = self._package_chain(pkg)[-1], self._package_tree(pkg)
        ids = [member["task_id"] for p in tree for member in p.get("members") or []]
        skipped, put_off = self.skipped_on_visits(root, ids), self.deferred_on_visits(root, ids)
        for layer in reversed(tree[1:]):
            self._emit("package.retired", {"id": layer["id"], "on": self.today(),
                                           "reason": reason or f"retired with {pkg['name']}"})
        self._emit("package.retired", {"id": pkg["id"], "on": self.today(), "reason": reason})
        self.count_as_packaged(root, ids, skipped)
        self.carry_deferrals(put_off)
        return {"retired": pkg["id"], "name": pkg["name"]}

    def restore_package(self, package_id: str) -> dict:
        """Bring a retired package back (not its layers: restore each). Refused when one
        of its tasks has joined another package since, or its parent is retired."""
        pkg = self._get(str(package_id or ""), "WorkPackage")
        self._not_retired(pkg)
        parent = self._package_parent(pkg["id"])
        if parent is not None and parent.get("retired"):
            raise Invalid(f"It's layered on {parent['name']}, which is retired: restore that first.")
        subject = self._package_subject(pkg)
        if subject is None or subject.get("retired"):
            raise Invalid("What the package is on has been retired: restore that first.")
        index = self._package_index()
        for member in pkg.get("members") or []:
            home = index.get(member["task_id"])
            if home and home["package"]["id"] != pkg["id"]:
                raise Invalid(f"{(self.s.node(self.org, member['task_id']) or {}).get('name', 'A task')} has joined "
                              f"{home['package']['name']} since: remove it from there first.")
        self._emit("package.restored", {"id": pkg["id"], "on": self.today()})
        return self.package(pkg["id"])
