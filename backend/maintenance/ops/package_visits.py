"""Maintenance: work packages: raising the work, and reading them."""

from __future__ import annotations

import logging

from backend.optional import noted
from backend.maintenance import how_often, next_due as _next_due
from backend.maintenance.rcm_decisions import norm_unit as _norm_unit
from backend.maintenance.store import new_id
from backend.maintenance.core.dates_costs import _MONTHS, date_text
from backend.maintenance.core.errors import Invalid, NotFound
from backend.maintenance.core.helpers import shortened
from backend.maintenance.core.measurements import _is_calendar, _on_event_only, _subject
from backend.maintenance.core.terms import DONE_STATUSES, OPEN_STATUSES, _NO_TASKS

# The same logger as service.py, where these methods were until Dec 2026: its log lines keep their name.
logger = logging.getLogger("backend.maintenance.service")


class PackageVisitOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`:
    work packages: raising the work, and reading them."""

    # -- raising the work --

    def _own_open(self, root_id: str, task_ids) -> set:
        """The tasks with an open work order that isn't this package's (left off its
        lines until that one closes or is cancelled)."""
        out = set()
        for tid in task_ids:
            for w in self.s.inn(self.org, tid, "FOR"):
                if w["label"] == "WorkOrder" and w.get("status") in OPEN_STATUSES and \
                        not any(x["id"] == root_id for x in self.s.out(self.org, w["id"], "RAISED_FROM")):
                    out.add(tid)
        return out

    def _package_line(self, task: dict, pkg: dict) -> dict:
        """A task's line on a package's work order: its instructions, steps, counter and
        trade travel with it."""
        subject = _subject(self.s, self.org, task)
        line = {"task_id": task["id"], "name": task["name"], "package_id": pkg["id"],
                "instructions": task.get("instructions", ""), "checklist": list(task.get("checklist") or [])}
        line["position_id" if subject["label"] == "Position" else "location_id"] = subject["id"]
        for k in ("trade", "point_id"):
            if task.get(k):
                line[k] = task[k]
        return line

    def _generate_package(self, root: dict, until: str, today: str, out: dict) -> None:
        """One top package's turn in generate: its next visit's work order, or lines added
        to the one still open for the visits that have come since. One linked to a bigger package goes by that
        one's visits too (visits_meet_work.py)."""
        self.settle_covers(root)
        root = self._get(root["id"], "WorkPackage")
        if self.keep_in_step(root, out):
            root = self._get(root["id"], "WorkPackage")
        subject = self._package_subject(root)
        if subject is None or subject.get("retired"):
            raise Invalid(f"What {root['name']} is on has been retired: retire the package, or restore it.")
        state = self._package_state(root)
        tree = self._package_tree(root, active_only=True)
        own_open = self._own_open(root["id"], {m["task_id"] for p in tree for m in p.get("members") or []})
        brief = {"id": root["id"], "name": root["name"]}
        wo = state["open"]
        if wo is not None:
            if root["timing"] != "fixed":
                return
            found, through = self._lines_since(root, tree, wo.get("covers_to") or wo["visit_on"], state["on_open"],
                                               own_open)
            lines = [self._package_line(task, pkg) for task, pkg, _ in found]
            if lines:
                self._emit("work_order.package_lines_added", {"id": wo["id"], "lines": lines, "through": through,
                                                              "on": today})
                self._copy_needs(wo["id"], [self._get(x["task_id"], "Task") for x in lines])
                out["lines_added"].append({"package": brief, "work_order": {"id": wo["id"], "number": wo["number"]},
                                           "lines": len(lines), "through": through})
            return
        out["covered"] += [self._covered_brief(root, row) for row in state.get("covered") or []
                           if row.due <= until and not any(x["package"]["id"] == root["id"] for x in out["covered"])]
        day = state["next_visit"]
        while day and self._to_raise(root, day, until):
            number = self._visit_number(root, day, state["raised"])
            found = self._visit_lines(root, tree, day, number, skip=own_open)
            have = {t["id"] for t, _, _ in found}
            found += [x for x in self._catch_up(root, tree, day, own_open) if x[0]["id"] not in have]
            if found:
                wid = new_id()
                hours = None
                if root["unit"] == "hours":
                    hours = self._visit_hours(root, day)
                    if root["timing"] == "fixed":  # counted from the last visit, its marks aren't its visits
                        number = next((n for n, h in self._cadence(root).marks_on(day) if h == hours), number)
                met = self._done_with(root, day)
                ref = {"position_id": subject["id"]} if subject["label"] == "Position" else \
                    {"subject": {"kind": "location", "id": subject["id"]}}
                self._emit("work_order.package_opened", {
                    "id": wid, "number": self._next_number(), "title": shortened(root["name"])[0], "type": "preventive",
                    "package_id": root["id"], **ref, "due": self.package_day(root, day), "visit_on": day,
                    "visit_number": number,
                    "notes": "", "on": today, "lines": [self._package_line(t, p) for t, p, _ in found],
                } | ({"trade": root["trade"]} if root.get("trade") else {})
                    # By operating hours: the counter reading the visit is for (the 100 h service).
                    | ({"visit_hours": hours} if root["unit"] == "hours" else {}))
                if met:
                    self._note_met(wid, root, met)
                else:
                    self.note_visit(wid, root=root, day=day)
                self._copy_needs(wid, [t for t, _, _ in found])
                self._give_usual(wid, root)
                if day < today:
                    # It had passed: the visits since are on it too, as on any open job.
                    self._generate_package(root, until, today, out)
                out["work_orders"].append(self.work_order(wid))
                out["visits"].append({"package": brief, "work_order_id": wid, "visit_on": day, "lines": len(found)})
                return
            day = self._next_root_visit(root, day)

    def _catch_up(self, root: dict, tree: list[dict], day: str, skip) -> list[tuple[dict, dict, dict]]:
        """A full visit first after a pause: the tasks due on any visit while it was paused
        (a layer's and an every-Nth task's turn included), for the first work order raised
        since it ended. Fixed dates only; none when that pause's first visit back isn't full,
        or a work order since has covered it."""
        if root["timing"] != "fixed":
            return []
        wos = [w for w in self.s.inn(self.org, root["id"], "RAISED_FROM")
               if w["label"] == "WorkOrder" and w.get("status") != "cancelled"]
        cad, settled, put_off = self._cadence(root), self._visits_dealt_with(root, None), self.package_deferral(root)
        out, seen = [], set()
        for start, end, full in self._pause_spans(root):
            if not full or end is None or end > day:
                continue
            if any((w.get("covers_to") or w.get("visit_on") or "") >= start for w in wos):
                continue
            due, visit = [], cad.on_or_after(start)
            while visit is not None and visit.isoformat() < end:
                v = visit.isoformat()
                if self._in_season(root, v) and not all(settled.covers(v, h) for h in self._visit_marks(root, v)):
                    due.append(v)
                visit = cad.after(v)
            if put_off and put_off["original_due"] < start <= put_off["to"] < end:
                due.append(put_off["original_due"])  # put off to a day it then turned out to be paused on
            for v in due:
                for x in self._visit_tasks(root, tree, v, cad.number(v), skip=skip):
                    if x[0]["id"] not in seen:
                        seen.add(x[0]["id"])
                        out.append(x)
        return out

    def raise_package_visit(self, package_id: str) -> dict:
        """Raise one package's next visit now, on its own (nothing else that's due): its work
        order, with a line per task due on that visit (and any owed), whenever the visit
        is. With its work order already open, any visits since are added to it as lines and
        that one is returned. A layer raises its top package's visit. Returns {work_order,
        raised (a new one), lines_added, package}."""
        self._need_work_management()
        pkg = self._live_package(package_id)
        root = self._package_chain(pkg)[-1]
        if self._pause_now(root):
            raise Invalid(f"{root['name']} is paused: resume it first (its tasks are held while it's paused).")
        if self._package_status(self._package_chain(pkg)) != "active":
            raise Invalid(f"{pkg['name']} isn't active: resume or restore it first.")
        today = self.today()
        self.check_can_be_raised(root)
        root = self._get(root["id"], "WorkPackage")
        state = self._package_state(root)
        out: dict = {"work_orders": [], "visits": [], "lines_added": [], "skipped": [], "covered": []}
        if state["open"] is not None:
            self._generate_package(root, today, today, out)
            wo = self.work_order(state["open"]["id"])
            return {"work_order": wo, "raised": False, "lines_added": sum(x["lines"] for x in out["lines_added"]),
                    "package": {"id": root["id"], "name": root["name"]}}
        until = self.package_day(root, state["next_visit"])
        if until is None:
            raise Invalid(f"{root['name']} has no visit to come (out of season for good, or its dates have ended).")
        self._generate_package(root, until, today, out)
        if not out["work_orders"]:
            raise Invalid(f"Nothing is due on {root['name']}'s next visit ({until}): every task on it is retired, out "
                          "of service or has a work order of its own.")
        self.visits_follow(self._get(root["id"], "WorkPackage"), out)
        wo = out["work_orders"][0]
        return {"work_order": self.work_order(wo["id"]) if len(out["work_orders"]) > 1 or out["covered"] else wo,
                "raised": True, "lines_added": sum(x["lines"] for x in out["lines_added"]),
                "package": {"id": root["id"], "name": root["name"]},
                # A bigger package's visit: the jobs of others done with it, and the ones it covers (visits_meet.py).
                "with_it": [{"id": x["id"], "number": x["number"], "title": x["title"]} for x in out["work_orders"][1:]],
                "covered": out["covered"]}

    def packages_due(self, horizon_days: int) -> int:
        """How many active top packages would get a work order within the horizon (their
        next visit inside it, none open): for a dry run's count."""
        return sum(1 for p in self.s.nodes(self.org, "WorkPackage")
                   if not p.get("retired") and not self._pause_now(p) and not self._package_parent(p["id"])
                   and (day := self._package_state(p)["next_visit"]) and self._to_raise(p, day, self.raise_until(p, horizon_days)))

    def _generate_packages(self, horizon_days: int, keep=None) -> dict:
        """Every active top package's turn in generate (``keep``: only those it accepts).
        Each stands alone: one that can't is listed in skipped, and the others go ahead. A package comes after
        those that can cover or move its visits; the visits not raised because one does are in covered."""
        out: dict = {"work_orders": [], "visits": [], "lines_added": [], "skipped": [], "covered": []}
        today = self.today()
        roots = self._biggest_first([p for p in self.s.nodes(self.org, "WorkPackage")
                                     if not p.get("retired") and not self._pause_now(p)
                                     and not self._package_parent(p["id"]) and (keep is None or keep(p))])
        for root in roots:
            try:
                self._generate_package(root, self.raise_until(root, horizon_days), today, out)
            except Invalid as err:
                logger.warning("maintenance: no work order for package %s in %s: %s", root["id"], self.org, err)
                out["skipped"].append({"package": {"id": root["id"], "name": root["name"]}, "why": str(err)})
            except Exception:  # noqa: BLE001 - one package's trouble mustn't stop the others
                logger.exception("maintenance: work order for package %s in %s failed", root["id"], self.org)
                out["skipped"].append({"package": {"id": root["id"], "name": root["name"]},
                                       "why": "Something went wrong raising its work order. We've been told; "
                                              "the rest went ahead."})
        return out

    # -- reading them --

    @staticmethod
    def _cadence_text(pkg: dict) -> str:
        """A package's cadence in words: "every Saturday", "the first Saturday of every
        3 months", "every 2 weeks, counted from the day it was done"."""
        n, unit, pattern = pkg["every"], pkg["unit"], pkg.get("pattern") or {}
        if unit == "hours":
            every = f"every {n:g} operating hour{'s' if n != 1 else ''}"
            return f"{every}, counted from the day it was done" if pkg["timing"] == "from_last_visit" else every
        every = f"every {unit[:-1]}" if n == 1 else f"every {n} {unit}"
        months = "every month" if n == 1 else f"every {n} months"
        if pkg["timing"] == "from_last_visit":
            return f"{every}, counted from the day it was done"
        if pattern.get("month") or pattern.get("nth") in (5, -5):
            # A named month each year, or a fifth weekday: the shared words (how_often.py).
            return how_often.describe(how_often.rule_of_package(pkg))
        if pattern.get("weekday") and pattern.get("nth"):
            words = {1: "first", 2: "second", 3: "third", 4: "fourth", -1: "last", -2: "second last",
                     -3: "third last", -4: "fourth last"}
            return f"the {words[pattern['nth']]} {pattern['weekday']} of {months}"
        if pattern.get("weekday"):
            return f"every {pattern['weekday']}" if n == 1 else f"every {n} weeks on {pattern['weekday']}"
        if pattern.get("day"):
            d = pattern["day"]
            suffix = "th" if 10 <= d % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(d % 10, "th")
            return f"the {d}{suffix} of {months}"
        return every

    def _package_brief(self, pkg: dict) -> dict:
        """A package in a list: what it's on, when, its status, how many tasks, and (a top
        package) its next visit or open work order with how late it is."""
        chain = self._package_chain(pkg)
        root, status = chain[-1], self._package_status(chain)
        subject = self._package_subject(pkg)
        live = [m for m in pkg.get("members") or []
                if not (self.s.node(self.org, m["task_id"]) or {"retired": True}).get("retired")]
        out = {"id": pkg["id"], "name": pkg["name"], "status": status, "timing": pkg["timing"],
               "cadence": {"every": pkg["every"], "unit": pkg["unit"], **(pkg.get("pattern") or {}),
                           "anchor": pkg["anchor"], "text": self._cadence_text(pkg),
                           # The same cadence in the shape a task's "how often" rule has (how_often.py).
                           "rule": None if pkg["unit"] == "hours" else how_often.rule_of_package(pkg)},
               "tolerance": (root.get("tolerance") and {**root["tolerance"],
                                                        "enforced": (root["tolerance"]["unit"] == "days"
                                                                     or root["unit"] == "hours")}),
               "trade": pkg.get("trade", ""), "subject": self._subject_brief(subject),
               # Where it lives is where its tasks meet (subject); the asset they're all on, which
               # any task can join from; and where it was made (its hours counter's position).
               "asset": (self._subject_brief(self.s.node(self.org, self._asset_top(subject["id"])))
                         if subject is not None and subject["label"] == "Position" else None),
               "made_on": self._subject_brief(self._package_made_on(pkg)),
               "parent": {"id": chain[1]["id"], "name": chain[1]["name"]} if len(chain) > 1 else None,
               "layers": [{"id": x["id"], "name": x["name"]} for x in self._package_layers(pkg["id"])],
               "task_count": len(live), "next_visit": None, "open_work_order": None, "owed_visit": None,
               "season": pkg.get("season") and {**pkg["season"], "text": self._season_text(pkg["season"])},
               "in_season": self._in_season(pkg, self.today()), "pause": None, "flags": []}
        if pkg["unit"] == "hours":
            out["cadence"]["by_hours"] = self._hours_view(pkg)
        # A shutdown: its visits take the position (or a set inside it) off-line (shutdowns.py).
        out["shutdown"] = self._shutdown_view(pkg)
        if pkg.get("visit_cost") is not None:  # charged once a visit, besides its tasks (visit_costs.py)
            out["visit_cost"] = pkg["visit_cost"]
        # How its visits meet other packages' on the asset (package_overlap.py, visits_meet.py).
        out["overlap"] = self._overlap_view(pkg)
        if status == "retired":
            return out
        pause = self._pause_now(pkg)
        if pause:
            out["pause"] = {**pause, "text": f"paused until {date_text(pause['until'], 'exact')}"
                            if pause["until"] else "paused, with no return date"}
            if not pause["until"]:
                out["flags"].append("no_return_date")
        elif pkg.get("paused") and pkg.get("paused_until"):
            # Back by itself on its return date; flagged until someone resumes it (acknowledges).
            out["flags"].append("past_return_date")
            out["pause"] = {"on": pkg.get("paused_on"), "until": pkg["paused_until"], "ended": True,
                            "reason": pkg.get("paused_reason", ""),
                            "text": f"back since {date_text(pkg['paused_until'], 'exact')}"}
        state = self._package_state(root)
        if state["open"]:
            w = state["open"]
            out["open_work_order"] = {"id": w["id"], "number": w["number"], "status": w["status"],
                                      "visit_on": w["visit_on"], **{k: state[k] for k in (
                                          "late", "days_late", "visits_missed", "on_time_until", "paused",
                                          "out_of_season")}, "by_meter": state.get("by_meter")}
        # Its next visit has passed and nothing was raised for it: still to do, and how late.
        out["owed_visit"] = state["owed"] if status == "active" and root["id"] == pkg["id"] else None
        if status == "paused" and pause and pause.get("until") and not state["open"]:
            # The first visit once it's back (PLN-RET-01: "None while it's paused" beside its task's
            # "Next planned 21 Dec"): the next visit as planned when that's on or after the return
            # date, else the cadence's first on or after it. Visits inside the pause are skipped.
            planned = state["next_visit"] if root["id"] == pkg["id"] else None
            if planned and planned >= pause["until"]:
                out["after_pause"] = planned
            else:
                try:
                    found = self._cadence(pkg).on_or_after(pause["until"])
                except Exception:  # noqa: BLE001 - a cadence that can't be dated leaves it unsaid
                    noted("maintenance.ops.package_visits._package_brief")
                    found = None
                out["after_pause"] = found and found.isoformat()
        if status != "active":
            return out
        if root["id"] == pkg["id"]:
            out["next_visit"] = state["next_visit"] or (self._package_upcoming(root) or [(None, None)])[0][0]
        else:
            cad = self._cadence(pkg)
            if state["open"]:
                found = cad.after(state["open"].get("covers_to") or state["open"]["visit_on"])
            else:
                found = cad.on_or_after(state["next_visit"] or self.today())
            out["next_visit"] = found and found.isoformat()
        if pkg["unit"] == "hours" and out["next_visit"]:
            out["next_visit_hours"] = self._visit_hours(pkg, out["next_visit"])
        self.package_moved(root, state, out)
        if state.get("covered") and root["id"] == pkg["id"]:
            out["covered_visits"] = [self.covered_view(row) for row in state["covered"]]  # due before next_visit
        out["next"] = self._package_next(pkg, out)
        return out

    def _package_next(self, pkg: dict, out: dict) -> dict:
        """A package's next visit, only when that's known (next_due.package_next)."""
        kind = None
        if pkg["unit"] == "hours":
            cad = self._cadence(pkg)
            if out.get("next_visit"):
                cad.on_or_after(self.today())
            kind = (cad.basis or {}).get("kind")
        return _next_due.package_next(out, kind)

    def _hours_view(self, pkg: dict) -> dict:
        """A package by operating hours: the counter it goes by, the reading it counts from,
        the latest reading, and how its visits are put on dates (basis: the readings, the
        operating plan, or the counter's recent rate)."""
        cad = self._cadence(pkg)
        last = cad.readings[-1] if cad.readings else None
        cad.on_or_after(self.today())  # dates the next visit, so the basis is known
        return {"counter": cad.counter and {"id": cad.counter["id"], "name": cad.counter.get("name", "")},
                "anchor_reading": cad.anchor_reading,
                "reading": last and {"value": last["value"], "on": last["on"][:10]},
                "basis": cad.basis, "note": cad.note,
                "text": f"every {cad.every:g} h on {cad.counter.get('name', 'the hours counter') if cad.counter else 'the hours counter'}, "
                        f"from {cad.anchor_reading:,.6g} h"}

    @staticmethod
    def _season_text(season: dict) -> str:
        if season.get("months"):
            return "in " + ", ".join(_MONTHS[mo - 1] for mo in season["months"])
        def words(md):
            return f"{int(md[3:])} {_MONTHS[int(md[:2]) - 1]}"
        return f"from {words(season['start'])} to {words(season['end'])}"

    def packages(self, status=None, position_id=None, location_id=None) -> dict:
        """Every work package (status: active, paused, retired or all; default: all but
        retired), top packages first with their layers after them, and how many work
        orders from them are open, and how many are late (a visit that has passed with no
        work order yet included). position_id / location_id: only the packages there or
        inside it, or holding a task there (a package on the site that bundles a pump's
        check shows on the pump), each top with its layers."""
        if status not in (None, "", "all", "active", "paused", "retired"):
            raise Invalid("status is active, paused, retired or all.")
        scope = self._read_scope(position_id, location_id)
        if scope is _NO_TASKS:
            return {"packages": [], "open_work_orders": 0, "late": 0}
        with self._read_in_bulk():
            return self._package_list(status, scope)

    def _package_list(self, status, scope: dict | None) -> dict:
        found = self.s.nodes(self.org, "WorkPackage")
        if scope is not None:
            found = [p for p in found if self._package_touches(self._package_chain(p)[-1], scope)]
        rows = [self._package_brief(p) | {"rollup": self._package_rollup(p)} for p in found]
        rows = [r for r in rows if (status in ("all", r["status"])) or (not status and r["status"] != "retired")]
        rows.sort(key=lambda r: ((r["parent"] or {}).get("name", r["name"]).lower(), r["parent"] is not None,
                                 r["name"].lower(), r["id"]))
        opened = [r["open_work_order"] for r in rows if r["open_work_order"] and r["parent"] is None]
        return {"packages": rows, "open_work_orders": len(opened), "late": sum(1 for r in rows if (
            r["open_work_order"] and r["parent"] is None and r["open_work_order"]["late"]) or (
            r["owed_visit"] and r["owed_visit"]["late"]))}

    def task_table(self, position_id=None, location_id=None, limit: int = 5000, within=None) -> dict:
        """Every live task on a position or location and everything inside it (the
        Explorer's LSA tab: a table to search, sort and package from), one row
        each: where it is, the failure modes it prevents (each with its function ›
        functional failure), its kind (the decision's outcome), interval or trigger,
        trade, next due, its package (if any), whether it can join one (an item's
        task, a task by use and a round can't: ``why_not``), what it needs
        (``resources``: its LSA record) and its ``instructions``. Everything inside is the
        Explorer's roll-up (``subtree_ids``), at any depth; ``within``: the asset opened, so
        nothing from another asset is listed."""
        scope = self._read_scope(position_id, location_id)
        if scope is None and within not in (None, ""):
            # The whole asset opened (the Explorer's Maintenance tab: its tree of tasks).
            scope = self._read_scope(str(within), None)
        if scope is None:
            raise Invalid("Give position_id or location_id (or within, the asset opened).")
        if scope is _NO_TASKS:
            # A row that holds no tasks (an item, a unit): an empty table, not an error.
            return {"scope": None, "tasks": [], "total": 0, "truncated": False, "design": False}
        with self._read_in_bulk():
            return self._task_rows(scope, limit, within)

    def _task_rows(self, scope: dict, limit: int, within) -> dict:
        """What ``task_table`` gives, of the tasks inside ``scope``."""
        inside = self.subtree_ids(scope["id"], within)
        index = self._rcm_index()
        modes_of: dict[str, list] = {}
        for mode_id, found in index["tasks_of"].items():
            for t in found:
                modes_of.setdefault(t["id"], []).append(index["mode"][mode_id])
        packages = self._package_index()
        rows = []
        designs = self._design_ids()
        for task in self.s.nodes(self.org, "Task"):
            if task.get("retired"):
                continue
            subject = _subject(self.s, self.org, task)
            if subject is None or subject.get("retired") or subject["label"] not in ("Position", "Location"):
                continue
            if subject["id"] not in inside:
                continue
            modes = []
            kind = task.get("outcome")
            for fm in modes_of.get(task["id"], []):
                ff_id = index["ff_of"].get(fm["id"])
                fn_id = index["ff_fn"].get(ff_id) if ff_id else index["direct_of"].get(fm["id"])
                fn, ff = index["fn"].get(fn_id) if fn_id else None, index["ff"].get(ff_id) if ff_id else None
                modes.append({"id": fm["id"], "text": fm["text"], "function": fn and fn.get("text"),
                              "failure": ff and ff.get("text")})
                if not kind:
                    member = next((o for o in fm.get("outcomes") or [] if o.get("task_id") == task["id"]), None)
                    kind = (member or {}).get("outcome") or fm.get("outcome")
            view = self._task_view(task)
            why_not = None
            if _norm_unit(task["unit"]) == "hours":
                why_not = None  # joins a package by operating hours on its position
            elif not _is_calendar(task["unit"]) or (task.get("also_unit") and not _is_calendar(task["also_unit"])):
                why_not = "by use: it goes by its counter (only operating hours have packages)"
            elif task.get("include_positions"):
                why_not = "a round: it stays on its own"
            if subject["id"] in designs:
                why_not = "a product's design: packaged on the items built from it"
            entry = packages.get(task["id"])
            pkg = None
            if entry:
                on = self._package_subject(entry["package"])
                pkg = {"id": entry["package"]["id"], "name": entry["package"]["name"],
                       "subject": self._subject_brief(on),
                       # Its visit has passed with no work order raised for it (visits_owed.py).
                       "owed_visit": (view.get("package") or {}).get("owed_visit")}
            brief = self._subject_brief(subject)
            if subject["label"] == "Position":
                brief["within"] = self._within(subject["id"])
            rows.append({"id": task["id"], "name": task["name"], "subject": brief,
                         "modes": modes, "kind": kind, "interval": task.get("interval"), "unit": task.get("unit"),
                         "also_interval": task.get("also_interval"), "also_unit": task.get("also_unit"),
                         "rule_text": task.get("rule") and how_often.describe(task["rule"]),
                         "rule_kind": (task.get("rule") or {}).get("kind"),
                         "trigger": self._trigger_view(task.get("trigger")) if task.get("trigger") else None,
                         "on_event": _on_event_only(task), "trade": task.get("trade", ""),
                         "next_due": view["next_due"], "overdue": bool(view["overdue"]), "package": pkg,
                         # Next due only when it's known: {on, at_reading, unit, basis, why, overdue}.
                         "next": view["next"],
                         # Where a date by use came from (the operating plan, or the meter's recent rate).
                         "due_basis": next((lim["basis"]["text"] for lim in view["limits"]
                                            if lim.get("basis") and lim.get("next_due") == view["next_due"]), None),
                         "why_not": why_not, "resources": view["resources"],
                         "instructions": task.get("instructions") or "",
                         # Where it came from: an RCM decision's (no source of its own) or added
                         # directly (manual, oem, statutory, other, with its reference).
                         "source": view["source"], "reference": view["reference"],
                         "cost": view["cost"],
                         # A supporting task's marker (supporting.py): "Supports × 2"; null otherwise.
                         "support": (view.get("support") or {}).get("marker")})
        rows.sort(key=lambda r: (r["subject"]["name"].lower(), r["name"].lower(), r["id"]))
        # A product's design (or one of its design locations): its programme, packaged on the built items.
        return {"scope": self._subject_brief(scope), "tasks": rows[:limit], "total": len(rows),
                "truncated": len(rows) > limit, "design": scope["id"] in designs or bool(scope.get("design_of"))}

    def _read_scope(self, position_id=None, location_id=None):
        """A read's scope (the task table, the packages list), forgiving of which name the
        id came under: a position named as location_id or the other way round is read as
        what it is; a row that holds no tasks or packages (an item, a unit) gives
        ``_NO_TASKS``, an empty answer. An id nothing has is still not found."""
        if position_id not in (None, "") and location_id not in (None, ""):
            raise Invalid("Give position_id or location_id, not both.")
        given = position_id if position_id not in (None, "") else location_id
        if given in (None, ""):
            return None
        node = self.s.node(self.org, str(given))
        if node is None:
            raise NotFound(str(given))
        if node.get("retired") or node["label"] not in ("Position", "Location"):
            return _NO_TASKS
        return node

    def _package_scope(self, position_id=None, location_id=None) -> dict | None:
        """The position or location a read is limited to (None: the whole workspace)."""
        if position_id not in (None, "") and location_id not in (None, ""):
            raise Invalid("Give position_id or location_id, not both.")
        if position_id not in (None, ""):
            return self._get(str(position_id), "Position")
        if location_id not in (None, ""):
            return self._get(str(location_id), "Location")
        return None

    def _package_touches(self, root: dict, scope: dict) -> bool:
        """Whether a top package is on ``scope`` or inside it, or one of its (or its
        layers') tasks is."""
        memo = self._memo.setdefault("package_touches", {})
        key = (root["id"], scope["id"])
        if key in memo:
            return memo[key]
        subject = self._package_subject(root)
        hit = subject is not None and self._in_area(scope, subject)
        if not hit:
            for pkg in self._package_tree(root):
                for member in pkg.get("members") or []:
                    task = self.s.node(self.org, member["task_id"], "Task")
                    on = task and _subject(self.s, self.org, task)
                    if on and self._in_area(scope, on):
                        hit = True
                        break
                if hit:
                    break
        memo[key] = hit
        return hit

    def package(self, package_id: str) -> dict:
        """A package in full: its cadence, tolerance, layers, its tasks (each with its visit
        rule, what it covers, last done and next due), its open visit and next six
        visits (a top package's, with the tasks on each) and its recent work orders (a finished one with
        what was done: done)."""
        pkg = self._get(str(package_id or ""), "WorkPackage")
        out = {**self._package_brief(pkg), "notes": pkg.get("notes", ""), "created": pkg.get("created"),
               "visit_cost": pkg.get("visit_cost"),
               "paused_reason": pkg.get("paused_reason", "") if pkg.get("paused") else "",
               "retired_reason": pkg.get("retired_reason", "") if pkg.get("retired") else ""}
        names = {}
        rows = []
        for member in pkg.get("members") or []:
            task = self.s.node(self.org, member["task_id"], "Task")
            if task is None:
                continue
            names[task["id"]] = task["name"]
            view = self._task_view(task)
            if view["subject"] and view["subject"]["kind"] == "position":
                view["subject"]["within"] = self._within(view["subject"]["id"])
            rows.append({"task_id": task["id"], "name": task["name"], "subject": view["subject"],
                         "interval": task["interval"], "unit": task["unit"], "trade": task.get("trade", ""),
                         "also_interval": task.get("also_interval"), "also_unit": task.get("also_unit"),
                         "rule_text": task.get("rule") and how_often.describe(task["rule"]),
                         "visit_rule": member.get("visit_rule", "every"), "every_nth": member.get("every_nth"),
                         "suppresses": list(member.get("suppresses") or []), "retired": bool(task.get("retired")),
                         "last_done": view["last_done"], "next_due": view["next_due"],
                         "overdue": view["overdue"], "owed": self._owed(task),
                         "overdue_before_package": view.get("overdue_before_package"),
                         "left_off": view.get("left_off"),
                         "own_limit": view.get("own_limit"), "visited_often": view.get("visited_often"),
                         "open_work_order": view["open_work_order"], "restart": view["restart"]})
        for row in rows:
            row["suppresses"] = [{"id": sid, "name": names.get(sid) or (self.s.node(self.org, sid) or {}).get("name")}
                                 for sid in row["suppresses"]]
        out["tasks"] = rows
        # What the visit needs to bring: its live tasks' LSA records added up.
        out["rollup"] = self._package_rollup(pkg)
        root = self._package_chain(pkg)[-1]
        out["work_orders"] = [self._wo_brief(w) for w in sorted(
            (w for w in self.s.inn(self.org, root["id"], "RAISED_FROM") if w["label"] == "WorkOrder"),
            key=lambda w: w["number"], reverse=True)[:10]]
        for row in out["work_orders"]:
            # A finished visit says what was done on it (its outcome).
            if row["status"] in DONE_STATUSES:
                row["done"] = self._wo_done(row["id"])
        out["next_visits"] = []
        if out["status"] == "active" and root["id"] == pkg["id"]:
            out["next_visits"] = self._package_next_visits(root, 6)
            # Those due among them that a bigger package's visit covers (visits_meet.py).
            out["covered_visits"] = self.covered_among(root, out["next_visits"])
        return out | self._package_restarts(root)  # restart, restarts, steps (restart_visits.py)
