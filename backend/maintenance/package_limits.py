"""A task's own limits, checked against the visits of the work package it's in.

A package's visits set its tasks' dates. A task's own interval and its second limit ("500 hours
or 6 months") don't move them: they are a check on them. For each task in a package this says:

* ``own_limit``: a visit comes later than the task's own interval or second limit allows. "Due
  23 Jun 2027, before its next visit on 7 May 2028". Either its next visit is too late, or its
  visits come too far apart. The choices: take it out of the package (it's raised on its own
  again), or accept it with a reason. Accepted, it stays on record and stops asking, until the
  task's interval or the package's changes.
* ``visited_often``: the other way round. A task due every 1,000 hours on a package every 500
  hours is done twice as often as it asks: it could go on every 2nd visit (the visit rule).

How close counts as the same: a visit may come up to 10% of the limit past it (18 days on 6
months), the share within which ``propose_packages`` puts tasks on one visit. A task visited as
often as it asks is also allowed the days a weekday moves its visits (up to 6: a task due on a
Wednesday, on Fridays; the first Saturday comes 28 to 35 days apart), and counts from the visit it
was last done on, so one done a few days early isn't called late for the next. A due date in the
package's pause or out of its season is the pause's or the season's doing, and isn't reported.

None of that room is given to a limit set by law, or to a task that prevents a failure with a safety or
environmental consequence: a visit even a day, or any hours, past it is said, with why
(``firm_limits``).

New events (older logs replay unchanged; no projection changes shape):

* ``package.task_limit_accepted {id, task_id, reason, basis, on, by?}``: ``basis`` is the task's
  and the package's intervals it was accepted at;
* ``package.task_limit_reopened {id, task_id, on, by?}``: the acceptance taken back.

No due date or visit moves because of anything here.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from backend.maintenance import how_often
from backend.maintenance.core.dates_costs import add_interval
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import _text
from backend.maintenance.core.limits import _DAYS_PER
from backend.maintenance.core.measurements import _is_calendar, _subject
from backend.maintenance.firm_limits import BY_LAW, Firm
from backend.maintenance.next_due import DATED_BASES
from backend.maintenance.projectors.tasks import _first_due
from backend.maintenance.rcm_decisions import norm_unit
from backend.maintenance.restart_visits import in_force
from backend.maintenance.store import GraphStore
from backend.maintenance.visit_lateness import day_words, hours_words

#: How far past its own limit a visit may come before it's said: the share within which tasks share a visit.
CLOSE = 0.10
#: The most days a package's weekday moves a visit.
PATTERN_DAYS = 6
#: The most visits a task can skip to (the visit rule's own most).
MAX_NTH = 100


def _task_limit_accepted(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["task_id"], {"limit_accepted": {
        "package_id": p["id"], "reason": p["reason"], "basis": p["basis"], "on": p["on"], "by": p.get("by")}})


def _task_limit_reopened(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["task_id"], {"limit_accepted": None})


PROJECTORS = {"package.task_limit_accepted": _task_limit_accepted,
              "package.task_limit_reopened": _task_limit_reopened}


def amount_words(n: float, unit: str) -> str:
    """"6 months", "1 month", "1,000 hours"."""
    word = unit[:-1] if n == 1 and unit.endswith("s") else unit
    return f"{n:,.6g} {word}"


def every_words(n: float, unit: str) -> str:
    """"every 6 months", "every month", "every 1,000 hours"."""
    return f"every {unit[:-1]}" if n == 1 and unit.endswith("s") else f"every {amount_words(n, unit)}"


def nth_word(n: int) -> str:
    """"2nd", "3rd", "12th"."""
    return f"{n}" + ("th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th"))


def own_limits(task: dict) -> list[dict]:
    """A task's own limits as {n, unit, i} (``i``: its place in the task view's limits): its interval (a
    pattern's step), then its second limit. None for an interval at shutdowns: it waits for one."""
    out = []
    rule = task.get("rule")
    if not (rule and rule.get("kind") == "shutdowns"):
        n, unit = how_often.interval_of(rule) if rule else (task["interval"], task["unit"])
        out.append({"n": float(n), "unit": norm_unit(unit) or unit, "i": 0,
                    # A pattern counts from when it was last done here: the visits say which day.
                    "pattern": bool(rule and rule["kind"] != "every"
                                    and not (task.get("season") or task.get("excluding") or _first_due(task)))})
    if task.get("also_interval") and task.get("also_unit"):
        out.append({"n": float(task["also_interval"]), "unit": norm_unit(task["also_unit"]) or task["also_unit"],
                    "i": 1, "pattern": False})
    return out


def nth_of(member: dict) -> int:
    """Which visits a member is on: 1, every one; 2, every 2nd."""
    return int(member.get("every_nth") or 1) if member.get("visit_rule") == "nth" else 1


def limit_basis(task: dict, pkg: dict, member: dict, firm: bool = False) -> dict:
    """What an acceptance rests on: change any of it and the question is asked again. ``firm``: its limit
    has no room to spare, so one accepted before it was set by law is asked again."""
    rule = task.get("rule")
    return {"interval": task["interval"], "unit": task["unit"], "also_interval": task.get("also_interval"),
            "also_unit": task.get("also_unit"), "rule": how_often.describe(rule) if rule else None,
            "every": pkg["every"], "every_unit": pkg["unit"],
            "every_nth": nth_of(member), **({"no_room": True} if firm else {})}


def plus_days(day: str, days: int) -> str:
    """A day so many days on."""
    return (date.fromisoformat(day[:10]) + timedelta(days=days)).isoformat()


def _use_room(lim: dict, due: dict) -> int:
    """The days 10% of a limit by use takes, at the pace its own due date is worked out by."""
    counter = due.get("counter") or {}
    if counter.get("reading") is None or not counter.get("read_on") or due.get("due_at_reading") is None:
        return 0
    left = float(due["due_at_reading"]) - float(counter["reading"])
    days = (date.fromisoformat(due["next_due"]) - date.fromisoformat(counter["read_on"][:10])).days
    return int(CLOSE * lim["n"] * days / left) if left > 0 and days > 0 else 0


def compare(limits: list[dict], dues: list[dict], visits: dict, today: str, bases: dict | None = None,
            skip_next: bool = False, skip_day=None, firm: Firm | None = None) -> dict | None:
    """The first of a task's own ``limits`` its visits come too late for, or None.

    ``dues``: the task view's limits, where each falls due (next_due, due_at_reading). ``visits``: {n,
    unit (the step between the task's visits), weekday (they're on a weekday), gap_days (days
    between them, or None when nothing says), counter_id, on, hours (its next visit), dated}. ``bases``:
    {day, hours}: what else it counts from (the visit it was last done on). ``skip_next``: only how far
    apart the visits are. ``skip_day(day)``: a due date that isn't the visits' doing. ``firm``: its limits
    have no room to spare (firm_limits.py)."""
    close = 0.0 if firm else CLOSE
    bases = bases or {}
    found: list[dict] = []
    for lim in limits:
        due = dues[lim["i"]] if lim["i"] < len(dues) else {}
        by_day = _is_calendar(lim["unit"])
        same_meter = (lim["unit"] == "hours" and visits["unit"] == "hours" and visits.get("counter_id")
                      and (due.get("counter") or {}).get("id") == visits["counter_id"])
        size = lim["n"] * _DAYS_PER[lim["unit"]] if by_day else lim["n"]
        gap = visits.get("gap_days") if by_day else visits["n"] if same_meter else None
        apart, most = firm.apart(lim, gap) if firm else (gap is not None and gap > size * (1 + CLOSE) + 1e-9, None)
        row = {"limit": amount_words(lim["n"], lim["unit"]), "apart": apart, "ratio": gap and size / gap, "most": most,
               "due": None, "due_at_reading": None, "late": False, "known": True}
        if not skip_next:
            if same_meter and due.get("due_at_reading") is not None and visits.get("hours") is not None:
                own = float(due["due_at_reading"])
                at = max([own, *(h + lim["n"] for h in bases.get("hours") or [])])
                row |= {"due_at_reading": at, "due": due.get("next_due") if visits.get("dated") and at == own else None,
                        "late": visits["hours"] > at + close * lim["n"] + 1e-9}
            elif due.get("next_due") and (by_day or (due.get("basis") or {}).get("kind") in DATED_BASES):
                day = due["next_due"]
                if by_day and firm:
                    day = max([day, *(firm.last_day(b, lim) for b in [bases.get("done"), *(bases.get("days") or [])] if b)])
                elif by_day:
                    if lim["pattern"] and bases.get("done"):
                        day = add_interval(bases["done"], lim["n"], lim["unit"]) or day
                    day = max([day, *(x for x in (add_interval(b, lim["n"], lim["unit"])
                                                  for b in bases.get("days") or []) if x)])
                room = 0 if firm else int(size * CLOSE) if by_day else _use_room(lim, due)
                if by_day and not apart and visits.get("weekday") and not firm:
                    room += PATTERN_DAYS
                if not (skip_day and skip_day(day)):
                    row["due"] = day
                    if visits.get("on") and visits.get("dated"):
                        row["late"] = visits["on"] > plus_days(day, room)
                    elif visits.get("hours") is not None or visits.get("on"):
                        # Nothing puts its next visit on a date: late once its own date has passed.
                        row["late"] = today > plus_days(day, room)
                        row["known"] = row["late"]
        found.append(row)
    late = [r for r in found if r["late"]]
    if late:
        return min(late, key=lambda r: (r["due"] or "9999", r["due_at_reading"] or 0.0))
    apart = [r for r in found if r["apart"]]
    if apart:
        return min(apart, key=lambda r: r["ratio"])
    unknown = [r for r in found if not r["known"]]
    return min(unknown, key=lambda r: r["due"]) if unknown else None


def often(limits: list[dict], dues: list[dict], visits: dict) -> int | None:
    """How many of its visits a task could skip to and still keep every limit of its own (2: every 2nd
    visit), or None when it's visited as often as it asks, or something can't be measured."""
    ratios = []
    for lim in limits:
        due = dues[lim["i"]] if lim["i"] < len(dues) else {}
        if _is_calendar(lim["unit"]):
            gap = visits.get("gap_days")
            size = lim["n"] * _DAYS_PER[lim["unit"]]
        else:
            same = (lim["unit"] == "hours" and visits["unit"] == "hours" and visits.get("counter_id")
                    and (due.get("counter") or {}).get("id") == visits["counter_id"])
            gap, size = (visits["n"] if same else None), lim["n"]
        if not gap:
            return None
        ratios.append(size / gap)
    n = int(min(ratios) + 1e-6) if ratios else 0
    return n if n >= 2 else None


def late_words(row: dict, visits: dict, firm: Firm | None = None) -> tuple[str, str]:
    """(what it says, why): "Due 23 Jun 2027, before its next visit on 7 May 2028". A limit with no room to
    spare says so: "Its own limit is 6 months, set by law, regulation or a standard; its visits come ..."."""
    step = every_words(visits["n"], visits["unit"])
    pace = (f", about {round(visits['gap_days'])} days apart"
            if visits["unit"] == "hours" and visits.get("gap_days") and "hour" not in row["limit"]
            else f", up to {row['most']} days apart" if row.get("most") else "")
    why = f"Its own limit is {row['limit']}{firm.words if firm else ''}; its visits come {step}{pace}."
    on, hours = (visits.get("on") if visits.get("dated") else None), visits.get("hours")
    if row["due"] and (on or hours is None):
        due = f"Due {day_words(row['due'])}"
        visit = f"its next visit on {day_words(on)}" if on else "its next visit"
    elif row["due_at_reading"] is not None:
        due, visit = f"Due at {hours_words(row['due_at_reading'])}", f"its next visit at {hours_words(hours)}"
    elif row["due"]:
        due, visit = f"Due {day_words(row['due'])}", f"its next visit at {hours_words(hours)}"
    if row["late"]:
        return f"{due}, before {visit}", why
    if not row["known"]:
        return (f"Due {day_words(row['due'])}; its next visit is at {hours_words(hours)}, and no operating plan or "
                "readings say when that is"), why
    return f"Its own limit is {row['limit']}, and its visits come {step}{pace if firm else ''}", why


class PackageLimitOps:
    """A task's own limits against its package's visits (methods added to ``Maintenance``)."""

    def _visit_steps(self, pkg: dict, member: dict) -> dict:
        """How far apart a member's visits are: {n, unit, weekday, gap_days, counter_id}, by its visit rule.
        gap_days for a package by operating hours: at the pace its hours are dated by, else None."""
        nth = nth_of(member)
        memo = self._memo.setdefault("visit_steps", {})
        if (pkg["id"], nth) in memo:
            return dict(memo[(pkg["id"], nth)])
        memo[(pkg["id"], nth)] = out = self._steps(pkg, nth)
        return dict(out)

    def _steps(self, pkg: dict, nth: int) -> dict:
        n = float(pkg["every"]) * nth
        out: dict[str, Any] = {"n": n, "unit": pkg["unit"], "weekday": False, "counter_id": None, "gap_days": None}
        if pkg["unit"] != "hours":
            pattern = pkg.get("pattern") or {}
            return out | {"gap_days": n * _DAYS_PER[pkg["unit"]],
                          "weekday": bool(pattern.get("weekday"))}
        cad = self._cadence(pkg)
        out["counter_id"] = cad.counter and cad.counter["id"]
        if cad.readings:
            now = float(cad.readings[-1]["value"])
            first, dated = self._meter_day(cad, now)
            last, dated_too = self._meter_day(cad, now + n)
            if first and last and dated and dated_too:
                out["gap_days"] = float((last - first).days)
        return out

    def _covering(self, root: dict, task_id: str) -> list[dict]:
        """The live tasks that cover this one on a visit they share (it's left off it, not late for it)."""
        memo = self._memo.setdefault("covering", {})
        if root["id"] not in memo:
            found: dict[str, list] = {}
            for pkg in self._package_tree(root, active_only=True):
                for member in pkg.get("members") or []:
                    for covered in member.get("suppresses") or []:
                        node = self.s.node(self.org, member["task_id"], "Task")
                        if node and not node.get("retired"):
                            found.setdefault(covered, []).append(node)
            memo[root["id"]] = found
        return memo[root["id"]].get(task_id, [])

    def _finished_visits(self, root: dict) -> list[dict]:
        """A top package's closed visits, newest first: {on, closed, hours, done: the tasks done on it}."""
        memo = self._memo.setdefault("finished_visits", {})
        if root["id"] not in memo:
            out = []
            for w in self.s.inn(self.org, root["id"], "RAISED_FROM"):
                if w["label"] == "WorkOrder" and w.get("status") == "closed" and w.get("visit_on"):
                    left = {r["task_id"] for r in w.get("released") or []}
                    out.append({"on": w["visit_on"], "closed": w.get("closed") or "", "hours": w.get("visit_hours"),
                                "done": {x.get("task_id") for x in w.get("lines") or []} - left})
            memo[root["id"]] = sorted(out, key=lambda v: v["on"], reverse=True)
        return memo[root["id"]]

    def _limit_bases(self, task: dict, root: dict, covering: list[dict], firm: bool = False) -> dict:
        """What a task's limits count from besides its own last done: the visit it was last done on (done
        early, the next one still counts from that visit; not for a limit with no room to spare), when what
        covers it was last done, and the day its package restarted (not for a limit set by law: a restart
        doesn't record it as done)."""
        done = self.restarted(task).get("last_done")
        days = [x["last_done"] for x in covering if x.get("last_done")]
        hours = [float(x["last_done_reading"]) for x in covering if x.get("last_done_reading") is not None]
        again = in_force(root) if task.get("source") != BY_LAW else None
        if again:
            days.append(again["from"])
            if again.get("reading") is not None:
                hours.append(float(again["reading"]))
        for visit in self._finished_visits(root) if done and not firm else ():
            if visit["on"] < done:
                break
            if visit["closed"] >= done and task["id"] in visit["done"]:
                days.append(visit["on"])
                if visit["hours"] is not None:
                    hours.append(float(visit["hours"]))
        return {"done": done, "days": days, "hours": hours}

    def _next_member_visit(self, task: dict, entry: dict, covering: list[dict]) -> tuple[str | None, float | None]:
        """The visit a member is on next (its open work order's, else the next it's due on), covered on it or
        not, and its hours for a package by operating hours."""
        pkg, root = entry["package"], entry["root"]
        state = self._package_state(root)
        wo = state["open"]
        if wo and (task["id"] in state["on_open"] or any(x["id"] in state["on_open"] for x in covering)):
            return wo["visit_on"], wo.get("visit_hours")
        if covering:
            start = (wo.get("covers_to") or wo["visit_on"]) if wo else state["next_visit"]
            day = start and self._later_visit(root, pkg, entry["member"], start if wo else plus_days(start, -1))
            hours = self._cadence(root).hours_on(day) if day and root["unit"] == "hours" else None
            return day, hours
        due = self._package_due(task, entry)
        return due.get("next_due"), due.get("due_at_reading")

    def _package_check(self, task: dict, entry: dict | None, dues: list[dict] | None = None) -> dict:
        """A task in a package: {own_limit, visited_often}, each None when there's nothing to say."""
        nothing = {"own_limit": None, "visited_often": None}
        if not entry or not entry["active"] or task.get("retired"):
            return nothing
        memo = self._memo.setdefault("package_check", {})
        key = (task["id"], self.today())
        if key in memo:
            return memo[key]
        subject = _subject(self.s, self.org, task)
        if subject is None or subject.get("retired") or self._out_of_service_on(subject["id"], self.today()):
            memo[key] = nothing
            return nothing
        pkg, root, member = entry["package"], entry["root"], entry["member"]
        if dues is None:
            dues = [self._due_by(task, task["interval"], task["unit"], task.get("rule"))]
            if task.get("also_interval") and task.get("also_unit"):
                dues.append(self._due_by(task, task["also_interval"], task["also_unit"]))
        limits = own_limits(task)
        covering = self._covering(root, task["id"])
        visits = self._visit_steps(pkg, member)
        on, hours = self._next_member_visit(task, entry, covering)
        visits |= {"on": on, "hours": hours, "dated": True}
        if root["unit"] == "hours" and hours is not None:
            _, visits["dated"] = self._meter_day(self._cadence(root), float(hours))
        season, spans = self._season(root), self._pause_spans(root)
        nth = nth_of(member)
        firm = self._firm(task, self._calendar_cadence(pkg) if pkg["unit"] != "hours" else None, nth)
        bases = self._limit_bases(task, root, covering, firm is not None)

        def skip_day(day: str) -> bool:
            return (season is not None and not season.includes(day)) or any(
                a <= day and (b is None or day < b) for a, b, _ in spans)

        carried = task.get("carried_overdue")
        late_already = self._owed(task) or bool(carried and carried.get("last_done") == task.get("last_done"))
        row = compare(limits, dues, visits, self.today(), bases, skip_day=skip_day, firm=firm,
                      skip_next=late_already or (on is None and hours is None))
        out = dict(nothing)
        if row:
            out["own_limit"] = self._own_limit_view(row, visits, task, pkg, member, firm)
        else:
            more = often(limits, dues, visits)
            to = min(MAX_NTH, nth * more) if more else nth
            if to > nth and firm:
                to = self._firm_offer(task, entry, firm, dues, limits, bases, to)
            if to > nth:
                out["visited_often"] = self._often_view(limits, visits, member, to)
        memo[key] = out
        return out

    def _own_limit_view(self, row: dict, visits: dict, task: dict, pkg: dict, member: dict, firm: Firm | None) -> dict:
        text, why = late_words(row, visits, firm)
        kept = task.get("limit_accepted")
        stands = kept and kept["package_id"] == pkg["id"] and kept["basis"] == limit_basis(task, pkg, member, bool(firm))
        return {"text": text, "why": why, "limit": row["limit"], "due": row["due"],
                "due_at_reading": row["due_at_reading"], "next_visit": visits["on"] if visits["dated"] else None,
                "next_visit_hours": visits["hours"], "visits": every_words(visits["n"], visits["unit"]),
                # late: a visit comes too late for it. False: nothing says when its next visit is.
                "late": bool(row["late"] or row["apart"]),
                "accepted": {k: kept.get(k) for k in ("reason", "on", "by")} if stands else None}

    @staticmethod
    def _often_view(limits: list[dict], visits: dict, member: dict, to: int) -> dict:
        own = " or ".join(amount_words(lim["n"], lim["unit"]) for lim in limits)
        return {"text": f"It's due every {own}, and visited {every_words(visits['n'], visits['unit'])}",
                "every_nth": to, "offer": f"every {nth_word(to)} visit",
                # Ready for packages.update (tasks): the visit rule that does it.
                "setting": {"task_id": member["task_id"], "visit_rule": "nth", "every_nth": to,
                            **({"suppresses": list(member["suppresses"])} if member.get("suppresses") else {})}}

    def package_limit_alerts(self) -> list[dict]:
        """Every task a visit of its package comes too late for, not accepted: what needs someone's answer.
        Soonest due first: [{task, package, text, due}]."""
        out = []
        for task_id, entry in self._package_index().items():
            task = self.s.node(self.org, task_id, "Task") if entry["active"] else None
            if task is None:
                continue
            row = self._package_check(task, entry)["own_limit"]
            if row and row["late"] and not row["accepted"]:
                out.append({"task": {"id": task["id"], "name": task["name"]}, "text": row["text"], "due": row["due"],
                            "package": {"id": entry["package"]["id"], "name": entry["package"]["name"]}})
        return sorted(out, key=lambda x: (x["due"] or "9999", x["task"]["name"].lower(), x["task"]["id"]))

    def accept_task_limit(self, package_id: str, task_id: str, reason="", accept=True) -> dict:
        """Accept, with a reason, that a task in a package is visited later than its own limit allows. It
        stands until the task's interval or the package's changes. accept False takes it back."""
        pkg = self._live_package(package_id)
        entry = self._package_index().get(str(task_id or ""))
        if entry is None or entry["package"]["id"] != pkg["id"]:
            raise Invalid(f"That task isn't in {pkg['name']}.")
        task = self._get(str(task_id), "Task")
        stamp = {"id": pkg["id"], "task_id": task["id"], "on": self.today()} | ({"by": self.actor} if self.actor
                                                                                else {})
        if not accept:
            if not task.get("limit_accepted"):
                raise Invalid(f"Nothing has been accepted for {task['name']} in {pkg['name']}.")
            self._emit("package.task_limit_reopened", stamp)
            return self.package(pkg["id"])
        row = self._package_check(task, entry)["own_limit"]
        if not row or not row["late"]:
            raise Invalid(f"There's nothing to accept: no visit of {pkg['name']} comes later than {task['name']}'s own "
                          "limits allow.")
        self._emit("package.task_limit_accepted", {**stamp, "reason": _text(reason, "reason", required=True),
                                                   "basis": limit_basis(task, pkg, entry["member"],
                                                                        self._firm_words(task) is not None)})
        return self.package(pkg["id"])
