"""An asset's work packages read together (Dec 2026): when their visits meet, which visits are held,
which are covered or moved and by what, and what the visits cost and take, against every package on
its own. Read only: nothing is stored, and due dates, work orders and forecasts don't change.

RePyability computes (``repyability.schedule.Strategy``); this module turns the records into the
library's ``Package`` and ``PackageTask`` and labels the answer:

* each live, active top package on the asset (``package_strategy``) is one library package: its
  cadence (fixed dates: the cadence's rule; counted from the last visit: an interval from its last
  closed visit, else from its first; by operating hours: a limit by use on the position's hours
  map), its season, its window (``early_days`` before, its tolerance in days after), its clock after
  a covered or moved visit (``overlap.when_covered``, by its timing when not set), its links
  (``covers``, ``joins``, ``needs``), its visit cost, and the hours out of use (a shutdown's
  duration; else the longest of its tasks' ``access.downtime_hours``);
* its tasks and its layers' tasks are the package's tasks, each with the cost and labour hours the
  forecast uses, on the visits its visit rule (and its layer's dates) put it on, as an every-Nth
  rhythm of the package's visits, and covering the tasks its member ``suppresses``.

The library's names must be unique: packages go by their name (with a short id when two share one),
tasks by their id, and both are named back in the answer.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from dateutil.relativedelta import relativedelta

from backend.maintenance import schedule
from backend.maintenance.core.errors import Invalid
from backend.maintenance.package_overlap import LINKS, resolved_clock, stored

MAX_MONTHS = 36
#: How far past the period a layer's or an every-Nth task's visits are worked out.
_RHYTHM_YEARS = 2
_RHYTHM_DATES = 2000
#: How far the hours map reaches past the period (a late window looks past the end).
_USAGE_PAD_DAYS = 400
_NEEDS_LIBRARY = ("Reading the packages together needs a newer RePyability (Package and Strategy in "
                  "repyability.schedule) than this server has.")
_TOTAL_KEYS = ("stops", "visit_cost", "task_cost", "cost", "hours", "downtime")


def available() -> bool:
    """Whether the installed RePyability has the packages (Package, PackageTask, Strategy)."""
    return schedule.Strategy is not None


def _r(value, digits: int = 2):
    return None if value is None else round(float(value), digits)


def _with_season(rec, season: dict | None):
    """``rec`` with a package's season (the library takes it on the rule)."""
    if not season:
        return rec
    data = rec.to_dict()
    data["season"] = season
    return schedule.Recurrence.from_dict(data)


def _rhythm(numbers: list[int], total: int) -> list[tuple[int, int]]:
    """The 1-based visit numbers a task is on, out of ``total`` visits checked, as library tasks'
    (first, every_nth): one when they step evenly; else one a visit (each on that visit only), as the
    library has no task on a set of a package's visits. [] when it is on none."""
    if not numbers:
        return []
    first = numbers[0]
    step = numbers[1] - first if len(numbers) > 1 else total + 1 - first
    if numbers == list(range(first, first + step * len(numbers), step)) and numbers[-1] + step > total:
        return [(first, max(1, step))]
    return [(n, total + 1) for n in numbers]


def _first_for(already: int, every_nth: int) -> int:
    """The library's ``first`` for a task on every ``every_nth``-th visit counted the app's way, when
    ``already`` visits came before the forecast's first (its first is the app's ``already + 1``)."""
    return ((-already) % every_nth) + 1


class StrategyVisitOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: an asset's packages read together
    (RePyability's ``Strategy``); nothing stored."""

    # ---- the records as the library's packages ------------------------------------------------

    def _sv_out_of_service(self, node_id: str | None) -> list[dict]:
        """The out-of-service entries on a position or item and those it's inside."""
        out, seen = [], set()
        while node_id and node_id not in seen:
            seen.add(node_id)
            node = self.s.node(self.org, node_id)
            if node is None:
                break
            if node.get("out_of_service"):
                out.append({**node["out_of_service"], "name": node.get("name", "")})
            parent = self._parent(node_id) if node["label"] in ("Position", "Item") else None
            node_id = parent and parent["id"]
        return out

    def _sv_members(self, root: dict, start: date, end: date, notes: list[str]) -> list[tuple[dict, dict, dict]]:
        """The live members of a top package's active tree, as (task, package, member). A task whose
        position is out of service for the whole period is left out; one out for part of it is
        counted on every visit, and said."""
        from backend.maintenance.core.measurements import _subject

        out = []
        for pkg in self._package_tree(root, active_only=True):
            for member in pkg.get("members") or []:
                task = self.s.node(self.org, member["task_id"], "Task")
                if task is None or task.get("retired"):
                    continue
                subject = _subject(self.s, self.org, task)
                if not subject or subject.get("retired"):
                    continue
                spans = [x for x in self._sv_out_of_service(subject["id"])
                         if x["from"] <= end.isoformat() and not (x.get("until") and x["until"] <= start.isoformat())]
                whole = [x for x in spans if x["from"] <= start.isoformat()
                         and not (x.get("until") and x["until"] <= end.isoformat())]
                if whole:
                    notes.append(f"{task['name']} ({root['name']}) is left out: {whole[0]['name']} is out of "
                                 "service for the whole period.")
                    continue
                for x in spans:
                    notes.append(f"{task['name']} ({root['name']}) is counted on every visit, though "
                                 f"{x['name']} is out of service from {x['from']}"
                                 + (f" to {x['until']}" if x.get("until") else "") + ": the package's tasks can't "
                                 "be left off for part of the period.")
                out.append((task, pkg, member))
        return out

    def _sv_on_rule(self, root: dict, pkg: dict, member: dict, day: date, root_number: int) -> bool:
        """Whether a member's visit rule puts it on the top package's visit on ``day``, as
        ``_visit_tasks`` reads it (the top package's number; a layer's own dates and number)."""
        if pkg["id"] == root["id"]:
            on, n = True, root_number
        else:
            cad = self._cadence(pkg)
            on = cad.includes(day) and self._in_season(pkg, day.isoformat())
            n = cad.number(day) if on else 0
        return on and (member.get("visit_rule", "every") != "nth" or (n - 1) % int(member.get("every_nth") or 1) == 0)

    def _sv_rhythms(self, root: dict, rec, after: date | None, start: date, end: date,
                    members: list[tuple[dict, dict, dict]], notes: list[str]) -> dict:
        """For a package on fixed dates: each member's (first, every_nth) among the package's visits as
        the library numbers them (from 1 at the forecast's first due date, in season), worked out from
        the app's rule on the dates themselves. {task_id: [(first, every_nth)]} ([] on no visit)."""
        out: dict = {}
        plain = [(t, p, mm) for t, p, mm in members if p["id"] == root["id"] and mm.get("visit_rule", "every") != "nth"]
        for t, _p, _mm in plain:
            out[t["id"]] = [(1, 1)]
        rest = [x for x in members if x[0]["id"] not in out]
        if not rest:
            return out
        first_day = start if after is None else max(start, after + timedelta(days=1))
        horizon = end + relativedelta(years=_RHYTHM_YEARS)
        days = rec.dates(first_day, horizon)[:_RHYTHM_DATES] if first_day <= horizon else []
        cad = self._cadence(root)
        numbers = [cad.number(d) for d in days]
        for task, pkg, member in rest:
            on = [i + 1 for i, d in enumerate(days) if self._sv_on_rule(root, pkg, member, d, numbers[i])]
            out[task["id"]] = _rhythm(on, len(days))
            if not out[task["id"]]:
                notes.append(f"{task['name']} ({root['name']}) is left out: it falls on none of the package's "
                             f"visits to {horizon.isoformat()}.")
            elif len(out[task["id"]]) > 1:
                notes.append(f"{task['name']} ({pkg['name']}) isn't on every Nth of {root['name']}'s visits: it is "
                             "given to the library visit by visit.")
        return out

    def _sv_hours_package(self, root: dict, state: dict, usage, start: date):
        """A package by operating hours: (every, last_done, last_done_reading, mark of its first due)."""
        from backend.maintenance.core.cadence import HourCadence

        info = root.get("hours") or {}
        every = float(root["every"])
        anchor = float(info.get("anchor_reading") or 0.0)
        first_mark = int(info.get("first_mark", 1))
        last = state.get("last")
        if root["timing"] == "from_last_visit" and last is not None:
            reading = HourCadence(self, root).reading_on(last["closed"])
            return schedule.Usage(every, "hours"), last["closed"], float(reading), None
        now = float(usage.at(datetime.combine(start, time()))["hours"])
        k0 = max(first_mark, int((now - anchor) // every) + 1)
        return schedule.Usage(every, "hours"), None, anchor + (k0 - 1) * every, k0

    def _sv_package(self, root: dict, name: str, start: date, end: date, usage, notes: list[str]) -> dict | None:
        """One top package as the library's Package's arguments (its links added later), with what the
        answer names: {args, tasks {library name: (task, package)}}. None when it can't be read."""
        from backend.maintenance.forecasting.tasks import _labour_hours

        state = self._package_state(root)
        clock = resolved_clock(root)
        own = stored(root)
        tol = root.get("tolerance") or {}
        if tol.get("unit") == "hours" and tol.get("amount"):
            notes.append(f"{root['name']}'s tolerance is in hours ({tol['amount']:g} h): windows are whole days, so "
                         "its late side is 0 days.")
        members = self._sv_members(root, start, end, notes)
        wo = state.get("open")
        after = None
        if wo is not None:
            after = date.fromisoformat((wo.get("covers_to") or wo["visit_on"])[:10])
            notes.append(f"{root['name']}'s open work order (visit on {wo['visit_on']}) isn't counted: its visits "
                         "are those after it.")
        args: dict = {"window": (own["early_days"], self._tolerance_days(root)), "resets": clock == "restart",
                      "visit_cost": root.get("visit_cost")}
        rhythm: dict = {}
        if root.get("unit") == "hours":
            if usage is None:
                notes.append(f"{root['name']} is left out: its operating hours can't be put on dates here.")
                return None
            every, last_done, reading, k0 = self._sv_hours_package(root, state, usage, start)
            args |= {"every": every, "last_done": last_done, "last_done_reading": reading}
            # Its visits are numbered by work orders raised (from the last visit) or by mark (the anchor 1).
            already = state["raised"] if root["timing"] == "from_last_visit" or k0 is None else k0
        elif root["timing"] == "fixed":
            rec = _with_season(self._calendar_cadence(root).recurrence, root.get("season"))
            args |= {"every": rec, "last_done": after}
            rhythm = self._sv_rhythms(root, rec, after, start, end, members, notes)
            already = 0
        else:
            last = state.get("last")
            first = state.get("next_visit") or max(root["anchor"], root.get("created") or root["anchor"])
            rec = _with_season(schedule.Recurrence.every(int(root["every"]), root["unit"], first[:10]),
                               root.get("season"))
            last_done = after or (date.fromisoformat(last["closed"][:10]) if last else None)
            args |= {"every": rec, "last_done": last_done}
            already = state["raised"]
            if root.get("season"):
                notes.append(f"{root['name']} is counted from its last visit and has a season: the visit after one "
                             "that falls out of season is the interval's next date in season.")
        if args.get("last_done") is not None and args["last_done"] > end:
            notes.append(f"{root['name']} is left out: its next visit is after the period.")
            return None
        tasks, ids = [], {t["id"] for t, _p, _m in members}
        named: dict = {}
        down = []
        pieces: dict = {}
        for task, pkg, member in members:
            if root["timing"] == "fixed" and root.get("unit") != "hours":
                pieces[task["id"]] = rhythm.get(task["id"]) or []
            else:
                nth = int(member.get("every_nth") or 1) if member.get("visit_rule") == "nth" else 1
                pieces[task["id"]] = [(_first_for(already, nth), nth)]

        def lib_names(tid: str) -> list[str]:
            got = pieces.get(tid) or []
            return [tid] if len(got) == 1 else [f"{tid}#{first}" for first, _n in got]

        for task, pkg, member in members:
            if not pieces[task["id"]]:
                continue
            view = self._task_view(task)
            covers = [x for sid in member.get("suppresses") or [] if sid in ids for x in lib_names(sid)]
            for lib_name, (first_n, nth) in zip(lib_names(task["id"]), pieces[task["id"]]):
                tasks.append(schedule.PackageTask(lib_name, cost=(view.get("cost") or {}).get("amount"),
                                                  duration=_labour_hours(view), every_nth=nth, first=first_n,
                                                  covers=covers))
                named[lib_name] = (task, pkg)
            off = ((task.get("resources") or {}).get("access") or {}).get("downtime_hours")
            if off is not None:
                down.append(float(off))
        sd = root.get("shutdown") or None
        if sd:
            args["downtime"] = float(sd["duration_hours"])
            if sd.get("cost") is not None:
                notes.append(f"{root['name']}'s shutdown cost ({sd['cost']:,.2f} a shut) isn't in the totals: only "
                             "its visit cost and its tasks' costs are.")
            if sd.get("dates"):
                notes.append(f"{root['name']}'s shutdown lists its own dates; its visits here are its package dates, "
                             "as its work orders are.")
        elif down:
            args["downtime"] = max(down)
            notes.append(f"{root['name']}: out of use {max(down):g} h a visit, the longest of its tasks' downtime "
                         "(it isn't a shutdown), on every visit.")
        for p in self._package_tree(root, active_only=True)[1:]:
            if p.get("visit_cost") not in (None, 0) and (root.get("visit_cost") or 0) < p["visit_cost"]:
                notes.append(f"{p['name']}'s visit cost ({p['visit_cost']:,.2f}) isn't counted: a visit's cost is "
                             f"its top package's, {root['name']}.")
        args["tasks"] = tasks
        return {"name": name, "args": args, "tasks": named, "root": root}

    def _sv_usage(self, roots: list[dict], start: date, end: date, notes: list[str]):
        """The one hours map the strategy takes: the first package by hours's position's (its operating
        plan, else its counter's rate, else all the time). Packages by hours on another position are
        left out (returned as their ids)."""
        from backend.maintenance.forecasting.hours import _hours_map

        by_hours = [r for r in roots if r.get("unit") == "hours"]
        if not by_hours:
            return None, set()
        made = self._package_made_on(by_hours[0])
        found = _hours_map(self, made, None, start, end + timedelta(days=_USAGE_PAD_DAYS), strict=True) if made else None
        if found is None:
            return None, set()
        notes.append(f"Operating hours: {found['basis']['text']}.")
        other = set()
        for r in by_hours[1:]:
            there = self._package_made_on(r)
            if there is None or there["id"] != made["id"]:
                other.add(r["id"])
                notes.append(f"{r['name']} is left out: it counts {there['name'] if there else 'another'} position's "
                             f"hours, and the packages are read on one hours map ({made['name']}'s).")
        return found["usage"], other

    # ---- the read ------------------------------------------------------------------------------

    def package_strategy_visits(self, position_id, start=None, months=12) -> dict:
        """The visits of every live, active top package on the asset a position is in, read
        together from ``start`` (today; not before) for ``months`` (1 to 36): the stops (each date
        the asset is attended: the visits held there, those covered at it, its tasks, cost, labour
        hours and hours out of use), the totals against every package on its own, each package's
        counts and longest gap, the same by month, what the totals leave out and the rules applied.
        Nothing is stored; due dates, work orders and forecasts don't change."""
        from backend.maintenance.core.helpers import _day, _number

        if not available():
            raise Invalid(_NEEDS_LIBRARY)
        today = date.fromisoformat(self.today())
        start_day = date.fromisoformat(_day(start, "start", today.isoformat()))
        if start_day < today:
            raise Invalid("start is today or later: visits before today are work orders already, not a forecast.")
        n = _number(months if months not in (None, "") else 12, "months", 1, MAX_MONTHS)
        if not float(n).is_integer():
            raise Invalid("months is a whole number of months, 1 to 36.")
        end = start_day + relativedelta(months=int(n)) - timedelta(days=1)
        strategy = self.package_strategy(position_id)
        notes: list[str] = []
        left_out = []
        live = []
        for row in strategy["packages"]:
            if row["status"] != "active":
                left_out.append({"package": {"id": row["id"], "name": row["name"]}, "why": row["status"]})
                continue
            live.append(self.s.node(self.org, row["id"]))
        usage, other_meter = self._sv_usage(live, today, end, notes)
        counts: dict = {}
        for r in live:
            counts[r["name"]] = counts.get(r["name"], 0) + 1
        built, by_id = [], {}
        for root in live:
            if root["id"] in other_meter:
                left_out.append({"package": {"id": root["id"], "name": root["name"]}, "why": "another_hours_meter"})
                continue
            name = root["name"] if counts[root["name"]] == 1 else f"{root['name']} ({root['id'][:6]})"
            got = self._sv_package(root, name, today, end, usage, notes)
            if got is None:
                left_out.append({"package": {"id": root["id"], "name": root["name"]}, "why": "not_on_dates"})
                continue
            built.append(got)
            by_id[root["id"]] = got
        if not built:
            return {"asset": strategy["asset"], "start": start_day.isoformat(), "end": end.isoformat(),
                    "months": int(n), "packages": [], "left_out": left_out, "stops": [], "totals": None,
                    "by_package": [], "by_month": [], "not_counted": None, "notes": notes}
        for got in built:
            own = stored(got["root"])
            for link in LINKS:
                kept = []
                for ref in own[link]:
                    if ref in by_id:
                        kept.append(by_id[ref]["name"])
                    else:
                        other = (self.s.node(self.org, ref) or {}).get("name") or ref
                        notes.append(f"{got['root']['name']} {link} {other}, which isn't read here (paused, retired, "
                                     "on another asset or left out): that link is left out.")
                got["args"][link] = kept
        try:
            library = schedule.Strategy([schedule.LibraryPackage(g["name"], **g["args"]) for g in built])
            result = library.visits(today, end, usage=usage)
        except (TypeError, ValueError) as err:
            raise Invalid(f"The packages can't be read together: {err}") from None
        return self._sv_answer(strategy["asset"], built, result, start_day, end, int(n), left_out, notes)

    # ---- the answer ----------------------------------------------------------------------------

    def _sv_answer(self, asset, built, result, start: date, end: date, months: int, left_out, notes) -> dict:
        pkg_ref = {g["name"]: {"id": g["root"]["id"], "name": g["root"]["name"]} for g in built}
        task_ref = {}
        for g in built:
            for tid, (task, pkg) in g["tasks"].items():
                task_ref[tid] = {"id": task["id"], "name": task["name"],
                                 "package": {"id": pkg["id"], "name": pkg["name"]}}

        def tasks(pairs):
            return [task_ref[t] for _p, t in pairs]

        def visit(v):
            return {"package": pkg_ref[v.package], "number": v.number, "due": v.due.isoformat(),
                    "on": v.date.isoformat(), "moved_days": v.moved, "status": v.status,
                    "by": pkg_ref[v.by] if v.by else None, "tasks": [task_ref[t] for t in v.tasks],
                    "left_off": [task_ref[t] for t in v.left_off], "overdue": v.overdue}

        stops = []
        for s in result.stops:
            if not start <= s.date <= end:
                continue
            stops.append({"date": s.date.isoformat(), "held": [visit(v) for v in s.held],
                          "covered": [{"package": pkg_ref[v.package], "due": v.due.isoformat(), "days": v.moved,
                                       "by": pkg_ref[v.by]} for v in s.covered],
                          "tasks": tasks(s.tasks), "left_off": tasks(s.left_off), "visit_cost": _r(s.visit_cost),
                          "task_cost": _r(s.task_cost), "cost": _r(s.cost), "hours": _r(s.hours, 3),
                          "downtime": _r(s.downtime, 3)})
        whole = start == result.start
        days = None if whole else result.by_period("day")
        if whole:
            mine, alone = result.totals, result.separate
            summaries = result.packages
        else:
            keep = [i for i, d in enumerate(days.starts) if start <= d <= end]
            mine = _summed([days.strategy[i] for i in keep])
            alone = _summed([days.separate[i] for i in keep])
            summaries = {g["name"]: _summary(result.visits[g["name"]], g["args"].get("last_done"), start, end)
                         for g in built}
        totals = {"strategy": _totals(mine, pkg_ref, task_ref), "each_on_its_own": _totals(alone, pkg_ref, task_ref)}
        totals["difference"] = {k: (None if totals["strategy"][k] is None or totals["each_on_its_own"][k] is None
                                    else totals["strategy"][k] - totals["each_on_its_own"][k] if k == "stops"
                                    else _r(totals["strategy"][k] - totals["each_on_its_own"][k], 3))
                                for k in _TOTAL_KEYS}
        by_package = []
        for g in built:
            s = summaries[g["name"]]
            nxt = result.next_due.get(g["name"])
            by_package.append({"package": pkg_ref[g["name"]], "due": s.due if whole else s["due"],
                               **({k: getattr(s, k) for k in ("held", "covered", "joined", "needs", "unplaced")}
                                  if whole else {k: s[k] for k in ("held", "covered", "joined", "needs", "unplaced")}),
                               "most_early_days": s.most_early if whole else s["most_early"],
                               "most_late_days": s.most_late if whole else s["most_late"],
                               "longest_gap_days": s.longest_gap if whole else s["longest_gap"],
                               "next_due": nxt.isoformat() if nxt else None})
        by_month = _months(days or result.by_period("day"), start, end)
        missing = {"no_visit_cost": totals["strategy"]["no_visit_cost"], "no_cost": totals["strategy"]["no_cost"],
                   "no_hours": totals["strategy"]["no_hours"], "no_downtime": totals["strategy"]["no_downtime"]}
        for k in missing:
            seen = {x["id"] for x in missing[k]}
            missing[k] = missing[k] + [x for x in totals["each_on_its_own"][k] if x["id"] not in seen]
        for side in ("strategy", "each_on_its_own"):
            for k in missing:
                totals[side].pop(k)
        return {"asset": asset, "start": start.isoformat(), "end": end.isoformat(), "months": months,
                "packages": [{**pkg_ref[g["name"]], "window": {"early_days": g["args"]["window"][0],
                                                               "late_days": g["args"]["window"][1]},
                              "clock": "restart" if g["args"]["resets"] else "keep",
                              **{k: [pkg_ref[x] for x in g["args"][k]] for k in LINKS},
                              "visit_cost": g["args"].get("visit_cost"), "downtime": g["args"].get("downtime")}
                             for g in built],
                "left_out": left_out, "stops": stops, "totals": totals, "by_package": by_package,
                "by_month": by_month, "not_counted": missing, "notes": list(result.notes) + notes}


def _totals(t, pkg_ref: dict, task_ref: dict) -> dict:
    return {"stops": t.stops, "visit_cost": _r(t.visit_cost), "task_cost": _r(t.task_cost), "cost": _r(t.cost),
            "hours": _r(t.hours, 3), "downtime": _r(t.downtime, 3),
            "no_visit_cost": [pkg_ref[p] for p in t.no_visit_cost],
            "no_downtime": [pkg_ref[p] for p in t.no_downtime],
            "no_cost": _tasks_once(task_ref, t.no_cost), "no_hours": _tasks_once(task_ref, t.no_hours)}


def _tasks_once(task_ref: dict, pairs) -> list[dict]:
    """(package, task) pairs as tasks, each once (a task given visit by visit has several names)."""
    out: list = []
    for _p, x in pairs:
        if task_ref[x] not in out:
            out.append(task_ref[x])
    return out


def _summed(parts: list):
    """StrategyTotals of several periods as one (the library's rule: None only where there are stops
    and none gave the value)."""
    def total(key):
        values = [getattr(p, key) for p in parts if p.stops]
        given = [v for v in values if v is not None]
        return None if values and not given else float(sum(given))

    def union(key):
        out: list = []
        for p in parts:
            out += [x for x in getattr(p, key) if x not in out]
        return tuple(out)

    return schedule.StrategyTotals(stops=sum(p.stops for p in parts), visit_cost=total("visit_cost"),
                                   task_cost=total("task_cost"), cost=total("cost"), hours=total("hours"),
                                   downtime=total("downtime"), no_visit_cost=union("no_visit_cost"),
                                   no_downtime=union("no_downtime"), no_cost=union("no_cost"),
                                   no_hours=union("no_hours"))


def _plain(t) -> dict:
    return {"stops": t.stops, "visit_cost": _r(t.visit_cost), "task_cost": _r(t.task_cost), "cost": _r(t.cost),
            "hours": _r(t.hours, 3), "downtime": _r(t.downtime, 3)}


def _months(days, start: date, end: date) -> list[dict]:
    """The strategy and each on its own by calendar month, from the library's daily totals, cut to
    the period."""
    groups: dict = {}
    for i, d in enumerate(days.starts):
        if start <= d <= end:
            groups.setdefault((d.year, d.month), []).append(i)
    out = []
    for (y, mo), idx in sorted(groups.items()):
        first, last = days.starts[idx[0]], days.ends[idx[-1]]
        out.append({"month": f"{y}-{mo:02d}", "start": first.isoformat(), "end": last.isoformat(),
                    "strategy": _plain(_summed([days.strategy[i] for i in idx])),
                    "each_on_its_own": _plain(_summed([days.separate[i] for i in idx]))})
    return out


def _summary(visits, last_done, start: date, end: date) -> dict:
    """A package's visits in [start, end], counted as the library counts them (PackageSummary), when
    the period starts after the forecast does."""
    inside = [v for v in visits if start <= v.date <= end]
    count = {k: sum(v.status == k for v in inside) for k in ("held", "covered", "joined", "needs", "unplaced")}
    before = [v.date for v in visits if v.date < start]
    dates = sorted({v.date for v in inside})
    lead = max(before) if before else last_done
    if lead is not None and (not dates or lead < dates[0]):
        dates.insert(0, lead)
    gaps = [(b - a).days for a, b in zip(dates, dates[1:])]
    return {"due": len(inside), **count, "most_early": max([-v.moved for v in inside] + [0]),
            "most_late": max([v.moved for v in inside] + [0]), "longest_gap": max(gaps) if gaps else None}
