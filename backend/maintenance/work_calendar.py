"""The calendar: open jobs and the visits to come, by day, and the hours each week needs against the hours
each trade has.

**Where a thing is.** A job is on the day it's planned for, else the day it's due. A visit nobody has raised
a job for is on the days the plan's year gives it (plan_year.py, kept between reads by kept_year.py): its
next, then the forecast's, for the twelve months ahead. Once a visit has a job, the job stands for it.
Work whose day has gone is on no day: it's listed on its own, ``late`` when it's late by its own rule (a
visit inside its on-time days isn't), until it's done or planned for a day to come. So are open jobs with no
date at all.

**Moving things** isn't done here. A job is moved by its planned date (``update_work_order``); its due date,
and so whether it's late, stays. A visit is moved by putting it off (``defer_visit``), with its window, the
law and approvals; only the next visit of a task or a package can be, which ``movable`` says.

**Work ahead.** The hours are people times hours from what each task says it needs, by the trade on the line,
else the task's. What has no hours entered is counted beside the total and never guessed at. A trade's hours
a week are optional: with none set, nothing is compared. In a week with days off (the working days set for
the workspace, or the place being looked at), the trade has that much less; this week counts from today.
Late work isn't in any week until it's planned for one.

New event (older logs replay unchanged): ``trade.hours_set {id, trade, hours, on}``: the hours a week a trade
has (None: not set). Projectors read only the payload.
"""

from __future__ import annotations

from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Iterator

from backend.maintenance import kept_year
from backend.maintenance.assigned import PRIORITIES, people_on, priority_of
from backend.maintenance.core.errors import Invalid, NotFound
from backend.maintenance.core.helpers import _day, _number, _text
from backend.maintenance.core.terms import OPEN_STATUSES
from backend.maintenance.store import GraphStore
from backend.maintenance.task_costs import MAX_TRADE_RATES, trade_key
from backend.maintenance.working_days import LAW, USUAL_WEEK, WEEKDAYS

#: The most days one read of the calendar gives, and the most weeks of work ahead.
MAX_DAYS = 62
MAX_WEEKS = 52
WEEKS = 12
#: What a day lists before "and N more", unless asked for more.
PER_DAY = 20
MAX_PER_DAY = 5000
MAX_HOURS_A_WEEK = 100_000
#: Where work whose day has gone is listed.
PASSED = "passed"


def trade_hours_id(org: str, trade: str) -> str:
    """The node of a trade's hours a week (one per trade in the organisation)."""
    return f"trade-hours:{org}:{trade_key(trade)}"


def _hours_set(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "TradeHours", {"trade": p["trade"], "hours": p.get("hours"), "on": p["on"]})


PROJECTORS = {"trade.hours_set": _hours_set}


@dataclass
class Wanted:
    """What a reader asked to see. Each new way to narrow the calendar goes here, and in :meth:`takes`."""

    subjects: set[str] | None = None  # the assets, places and items inside what was picked; None: everything
    places: set[str] = field(default_factory=set)
    trade: str = ""
    person: str = ""  # as the Orders list takes it: "me", "nobody", a member's id, "group:<id>", "name:<as typed>"
    priority: str = ""  # "none": those with none set

    def takes(self, m, trades: set[str], work: dict) -> bool:
        """Whether work of these trades is wanted; ``work``: a job, or what a visit's job would take (_whose)."""
        return (not self.trade or self.trade in trades) and bool(m._narrowed([work], self.person, self.priority))

    @property
    def part(self) -> bool:
        """Whether this is only part of a trade's work, which the hours the trade has can't be held against."""
        return bool(self.subjects is not None or self.person or self.priority)


@dataclass
class _Visit:
    """A visit to come with no job yet: a package's (with every task on it), or a task's own."""

    on: str
    target: str
    package: dict | None
    tasks: list[dict]

    @property
    def name(self) -> str:
        return self.package["name"] if self.package else self.tasks[0]["name"]

    @property
    def late_since(self) -> str | None:
        """The day the first of its late tasks was due, or None: only the next visit can hold one. A package's may
        be still to come and do a task that's late already."""
        return min((t["next"] or self.on for t in self.tasks if t["overdue"] and t["days"][0] == self.on), default=None)

    @property
    def whose(self) -> dict:
        """Who its job would be given to, and how urgent it would be: the package's own, or the task's."""
        return self.package or self.tasks[0]

    @property
    def trades(self) -> set[str]:
        return {trade_key(x) for t in self.tasks for x in (t["trade"], *(name for name, _ in t["labour"]))} - {""}


def _hours(tasks) -> dict[str, float]:
    """{trade: hours} of these tasks' labour lines (rows of the plan's year)."""
    out: dict[str, float] = {}
    for t in tasks:
        for trade, hours in t["labour"]:
            out[trade] = out.get(trade, 0.0) + hours
    return out


class CalendarOps:
    """The calendar's reads, and the hours each trade has."""

    # -- what's asked for

    def _calendar_wanted(self, on=None, trade=None, person=None, priority=None) -> tuple[Wanted, dict | None]:
        priority_of(priority)  # refused, unless it's one there is
        wanted = Wanted(trade=trade_key(trade or ""), person=str(person or ""), priority=str(priority or ""))
        node = None
        if on not in (None, ""):
            node = self.s.node(self.org, str(on))
            if node is None or node["label"] not in ("Position", "Location") or node.get("retired"):
                raise NotFound(on)
            wanted.subjects = self.subtree_ids(node["id"])
            wanted.places = set(self._location_ids_in(node["id"])) if node["label"] == "Location" else set()
        return wanted, node

    def _is_wanted_subject(self, wanted: Wanted, subject_id: str) -> bool:
        """Whether something is inside what was picked: itself, or, for an item, where it's fitted or kept."""
        if wanted.subjects is None or subject_id in wanted.subjects:
            return True
        memo = self._memo.setdefault("calendar_item_at", {})
        if subject_id not in memo:
            node = self.s.node(self.org, subject_id)
            at = node and node["label"] == "Item"
            place = at and self._wo_area(node)
            memo[subject_id] = (self._work_position(node), place and place["id"]) if at else (None, None)
        position, place = memo[subject_id]
        return position in wanted.subjects or place in wanted.places

    # -- the jobs and the visits

    def _calendar_jobs(self, wanted: Wanted) -> Iterator[tuple[dict, str | None, list[dict]]]:
        """Every open job wanted: (the job, the day it's on, its tasks as rows)."""
        for w in self.s.nodes(self.org, "WorkOrder"):
            if w["status"] not in OPEN_STATUSES:
                continue
            subject = self.s.out(self.org, w["id"], "ON")
            if wanted.subjects is not None and not (subject and self._is_wanted_subject(wanted, subject[0]["id"])):
                continue
            tasks = [{"trade": t.get("trade") or "", "by_law": t.get("source") == LAW, "labour": [
                (x.get("trade") or t.get("trade") or "", x["people"] * x["hours"])
                for x in (t.get("resources") or {}).get("labour") or []]} for t in self.s.out(self.org, w["id"], "FOR")]
            if wanted.takes(self, {trade_key(w.get("trade") or "")} | _Visit("", "", None, tasks).trades, w):
                yield w, w.get("planned_for") or w.get("due"), tasks

    def _calendar_visits(self, year: kept_year.Kept, wanted: Wanted, start: str, end: str) -> list[_Visit]:
        """The visits with no job held from ``start`` to ``end``, by day."""
        found: dict[tuple[str, str], _Visit] = {}
        for t in year.tasks.values():
            days = t["days"][1:] if t["job"] else t["days"]
            i = bisect_left(days, start)
            if i == len(days) or days[i] > end or not self._is_wanted_subject(wanted, t["position"]["id"]):
                continue
            package = year.packages.get(t["package_id"]) if t["package_id"] else None
            target = package["id"] if package else t["id"]
            while i < len(days) and days[i] <= end:
                visit = found.setdefault((days[i], target), _Visit(days[i], target, package, []))
                visit.tasks.append(t)
                i += 1
        return [found[k] for k in sorted(found) if wanted.takes(self, found[k].trades, found[k].whose)]

    def _calendar_subject(self, node: dict | None) -> dict | None:
        """What an entry is on, with what that's inside, so six motors can be told apart."""
        if node is None:
            return None
        return self._subject_brief(node) | ({"within": self._within(node["id"])} if node["label"] == "Position" else {})

    def _job_card(self, w: dict, on: str | None, tasks: list[dict]) -> dict:
        subject = self.s.out(self.org, w["id"], "ON")
        package = self.s.out(self.org, w["id"], "RAISED_FROM")
        hours = _hours(tasks)
        return {"kind": "job", "id": w["id"], "number": w["number"], "name": w["title"], "status": w["status"], "on": on,
                "due": w.get("due"), "planned_for": w.get("planned_for"), "late": self._wo_overdue(w),
                "trade": w.get("trade") or "", "subject": self._calendar_subject(subject[0] if subject else None),
                "package": {"id": package[0]["id"], "name": package[0]["name"]} if package else None,
                "hours": round(sum(hours.values()), 2) if hours else None, "movable": True,
                **_marked(any(t["by_law"] for t in tasks)), **self._who_and_priority(w)}

    def _visit_card(self, v: _Visit) -> dict:
        first = v.tasks[0]
        root = self.s.node(self.org, v.target) if v.package else None
        subject = self._package_subject(root) if root else self.s.node(self.org, first["position"]["id"])
        coming = v.package["next"] if v.package else first["next"]
        hours = _hours(v.tasks)
        trades = {trade_key(t["trade"]): t["trade"] for t in v.tasks if t["trade"]}
        return {"kind": "visit", "id": v.target, "name": v.name, "on": v.on, "due": v.late_since or v.on,
                "package": bool(v.package), "tasks": len(v.tasks), "late": v.late_since is not None,
                "trade": next(iter(trades.values())) if len(trades) == 1 else "",
                "subject": self._calendar_subject(subject),
                **_marked(any((self.s.node(self.org, t["id"]) or {}).get("source") == LAW for t in v.tasks)),
                "hours": round(sum(hours.values()), 2) if hours else None, **self._who_and_priority(v.whose),
                # Only the next visit can be put off, and none while its job is open: that job is the next.
                "movable": v.on == coming and not (v.package or first)["job"]}

    # -- the calendar

    def calendar(self, start=None, end=None, on=None, trade=None, per_day=None, visits: bool = True, person=None,
                 priority=None) -> dict:
        """The days from ``start`` to ``end`` (from today, for four weeks, unless given): ``{from, to, today, until,
        days: [{on, off, shutdowns, count, entries}], late: {count, entries}, no_date: {count, entries}, visits}``.
        ``on``: only what's at that asset or place, or inside it; ``trade``: only that trade's; ``person`` and
        ``priority``: as the list of work orders takes them (:meth:`_narrowed`), a visit going by who usually does its
        task or package and how urgent that is. ``trades``, ``people``, ``priorities``: those of the work there, whatever
        it's narrowed to. ``per_day``: how many a day lists (its count is all of them). ``visits`` false leaves the
        visits out, which is quick however large the plan. ``until``: the last day visits are worked out to. With the
        visits, an entry the stores won't have the parts for by its day, in the next 30 days, has ``short_parts``
        [{part, short, lands}] (part_needs.py)."""
        self._need_work_management()
        first = _day(start, "start") if start else self.today()
        last = _day(end, "end") if end else (date.fromisoformat(first) + timedelta(days=27)).isoformat()
        if not 1 <= (length := (date.fromisoformat(last) - date.fromisoformat(first)).days + 1) <= MAX_DAYS:
            raise Invalid(f"Ask for 1 to {MAX_DAYS} days: from {first} to {last} is {length:,}.")
        most = PER_DAY if per_day in (None, "") else int(_number(per_day, "number each day lists", 1, MAX_PER_DAY))
        year = kept_year.year(self) if visits else None
        short = self.work_short() if visits else {}
        with self._read_in_bulk():
            return self._calendar_read(first, last, self._calendar_wanted(on, trade, person, priority), most, year, short)

    def _calendar_read(self, first: str, last: str, asked: tuple[Wanted, dict | None], most: int,
                       year: kept_year.Kept | None, short: dict[tuple[str, str | None], list[dict]]) -> dict:
        today = self.today()
        wanted, node = asked
        #: {a day, PASSED or None (no date): [(its place in the list, what makes its entry)]}
        by_day: dict[str | None, list[tuple[tuple, Any]]] = {}

        def job(w: dict, day: str | None, tasks: list[dict]) -> dict:
            return with_short(self._job_card(w, day, tasks), None)

        def with_short(card: dict, visit_on: str | None) -> dict:
            parts = short.get((card["id"], visit_on))
            return card | {"short_parts": parts} if parts else card

        def put(day: str | None, late: bool, kind: int, whose: dict, name: tuple, card) -> None:
            gone = day is not None and day < today
            rank = PRIORITIES.index(whose.get("priority") or "normal")
            place = (not late, day, kind, rank, name) if gone else (kind, not late, rank, name)
            by_day.setdefault(PASSED if gone else day, []).append((place, card))

        for w, day, tasks in self._calendar_jobs(wanted):
            if day is None or day < today or first <= day <= last:
                put(day, self._wo_overdue(w), 0, w, (w["number"],), lambda w=w, day=day, tasks=tasks: job(w, day, tasks))
        if year:
            for v in [*self._calendar_visits(year, wanted, "", _before(today)),
                      *self._calendar_visits(year, wanted, max(first, today), last)]:
                put(v.on, v.late_since is not None, 1, v.whose, (v.name.lower(), v.target), lambda v=v: with_short(self._visit_card(v), v.on))

        def listed(key: str | None) -> dict:
            rows = sorted(by_day.get(key, []), key=lambda r: r[0])
            return {"count": len(rows), "entries": [card() for _, card in rows[:most]]}

        days = _days(first, last)
        off, shut = self._days_off(node, days), self._shutdown_days(wanted, days)
        return {"from": first, "to": last, "today": today, "until": year.to if year else None, "visits": year is not None,
                "days": [{"on": d, "off": off.get(d), "shutdowns": shut.get(d, []), **listed(d)} for d in days],
                "late": listed(PASSED), "no_date": listed(None), **self._calendar_choices(wanted, year)}

    def _calendar_choices(self, wanted: Wanted, year: kept_year.Kept | None) -> dict:
        """What the work at the place looked at can be narrowed to, whatever it's narrowed to now: {trades: [name],
        people: [as on a job, without who leads], priorities: [the most urgent first]}."""
        here = Wanted(wanted.subjects, wanted.places)
        spelt: dict[str, Counter[str]] = {}
        people: dict[tuple, dict] = {}
        urgent: set[str] = set()

        def add(trades, whose: dict) -> None:
            for name in filter(None, trades):
                spelt.setdefault(trade_key(name), Counter())[name] += 1
            for x in people_on(whose):
                people.setdefault((x.get("group"), x.get("uid"), "" if x.get("uid") or x.get("group") else x["name"].casefold()), x)
            urgent.add(whose.get("priority") or "")

        for t in (year.tasks if year else {}).values():
            if t["days"] and self._is_wanted_subject(here, t["position"]["id"]):
                add((t["trade"], *(line for line, _ in t["labour"])), year.packages.get(t["package_id"]) or t)
        for w, _, tasks in self._calendar_jobs(here):
            add((w.get("trade"), *(x for t in tasks for x in (t["trade"], *(line for line, _ in t["labour"])))), w)
        shown = [{k: v for k, v in x.items() if k != "lead"} for x in self._people_view(list(people.values()))]
        return {"trades": sorted((_most_used(c) for c in spelt.values()), key=str.lower),
                "people": sorted(shown, key=lambda x: x["name"].casefold()), "priorities": [p for p in PRIORITIES if p in urgent]}

    def _days_off(self, node: dict | None, days: list[str]) -> dict[str, dict]:
        """Which of these days aren't worked, {day: {name}} (a holiday's name, or ""), by the working days of the
        place looked at, else the workspace's; none until they're set."""
        place = node and self._wo_area(node)
        calendar, _ = self._calendar_at(place and place["id"])
        if calendar is None:
            return {}
        names = {}
        for h in calendar["holidays"]:
            names.update({d: h.get("name") or "" for d in days if h["from"] <= d <= (h.get("to") or h["from"])})
        return {d: {"name": names.get(d, "")} for d in days if self._shifted(calendar, d, "after") != d}

    def _shutdown_days(self, wanted: Wanted, days: list[str]) -> dict[str, list[dict]]:
        """The planned shutdowns on each of these days: {day: [{id, name, subject, hours}]}."""
        out: dict[str, list[dict]] = {}
        # From a week before, for one that's still on when the first day starts.
        first = date.fromisoformat(days[0]) - timedelta(days=7)
        for row in self._ops_shutdown_packages(first, date.fromisoformat(days[-1])):
            subject = row["subject"]
            if wanted.subjects is not None and not (row["covers"] | {subject["id"]}) & wanted.subjects:
                continue
            for w in row["windows"]:
                until = w["end"][:10] if w["end"][11:16] != "00:00" else _before(w["end"][:10])
                for d in days[bisect_left(days, w["start"][:10]):]:
                    if d > max(until, w["start"][:10]):
                        break
                    out.setdefault(d, []).append({"id": row["package"]["id"], "name": row["package"]["name"],
                                                  "subject": self._subject_brief(subject), "hours": w["hours"]})
        return out

    # -- the hours ahead

    def _trade_hours(self) -> dict[str, dict]:
        """{trade key: {trade, hours}}: the hours a week each trade has, where they're set."""
        return {trade_key(n["trade"]): n for n in self.s.nodes(self.org, "TradeHours") if n.get("hours") is not None}

    def set_trade_hours(self, hours) -> dict:
        """The hours a week each trade given has, for everyone in it together: {trade: hours} (None or '' clears
        one). Trades left out are kept. {trades: [{trade, hours}]}."""
        if not isinstance(hours, dict) or not hours:
            raise Invalid("Say how many hours a week each trade has: {\"Fitter\": 76}.")
        now = self._trade_hours()
        checked = []
        for trade, value in hours.items():
            name = " ".join(_text(trade, "trade", required=True).split())
            amount = None if value in (None, "") else round(_number(value, f"{name}'s hours a week", 0, MAX_HOURS_A_WEEK), 2)
            checked.append((name, amount))
        new = {trade_key(name) for name, amount in checked if amount is not None} - set(now)
        if new:
            self._quota("TradeHours", MAX_TRADE_RATES, adding=len(new), what="trades with hours")
        for name, amount in checked:
            was = now.get(trade_key(name))
            if amount != (was and was["hours"]) or (was and amount is not None and was["trade"] != name):
                self._emit("trade.hours_set", {"id": trade_hours_id(self.org, name), "trade": name, "hours": amount,
                                               "on": self.today()})
        return self.trade_hours()

    def trade_hours(self) -> dict:
        """The hours a week each trade has, A to Z: {trades: [{trade, hours}]}, those that are set."""
        return {"trades": sorted(({"trade": n["trade"], "hours": n["hours"]} for n in self._trade_hours().values()),
                                 key=lambda r: r["trade"].lower())}

    def work_ahead(self, weeks=None, on=None, trade=None, person=None, priority=None) -> dict:
        """The hours each week needs, by trade, against the hours each trade has: ``{today, weeks: [{from, to,
        days_off, jobs, visits, no_hours, hours: {trade: n}, has: {trade: n}, over: [trade]}], late: {jobs, visits,
        no_hours, hours}, no_date: the same, trades: [{trade, hours}], people, priorities, until}``. Weeks run Monday to Sunday, the first
        from today. ``no_hours``: how many of its jobs and visits have a task with no hours entered. ``has`` leaves out
        a trade whose hours aren't set, and is empty for one asset or place, person or priority: its hours are for all
        the work. A job counts whole for each person on it. ``trades``: every trade with work or hours here, "" for work
        with none."""
        self._need_work_management()
        many = WEEKS if weeks in (None, "") else int(_number(weeks, "number of weeks", 1, MAX_WEEKS))
        today = date.fromisoformat(self.today())
        monday = today - timedelta(days=today.weekday())
        year = kept_year.year(self)
        with self._read_in_bulk():
            return self._work_ahead_read(today, monday, many, self._calendar_wanted(on, trade, person, priority), year)

    def _work_ahead_read(self, today: date, monday: date, many: int, asked: tuple[Wanted, dict | None],
                         year: kept_year.Kept) -> dict:
        wanted, node = asked
        spelt: dict[str, Counter[str]] = {}  # {trade key: how often it's written each way}

        def empty() -> dict:
            return {"jobs": 0, "visits": 0, "no_hours": 0, "hours": {}}

        def add(to: dict, what: str, tasks: list[dict]) -> None:
            to[what] += 1
            to["no_hours"] += not tasks or any(not t["labour"] for t in tasks)
            for name, hours in _hours(tasks).items():
                key = trade_key(name)
                if wanted.trade and key != wanted.trade:
                    continue
                spelt.setdefault(key, Counter())[name] += 1
                to["hours"][key] = to["hours"].get(key, 0.0) + hours

        rows = [empty() for _ in range(many)]
        late, no_date = empty(), empty()
        last = min(year.to, (monday + timedelta(days=7 * many - 1)).isoformat())

        def week_of(day: str) -> dict | None:
            i = (date.fromisoformat(day) - monday).days // 7
            return rows[i] if 0 <= i < many else None

        for w, day, tasks in self._calendar_jobs(wanted):
            row = no_date if day is None else late if day < today.isoformat() else week_of(day)
            if row is not None:
                add(row, "jobs", tasks)
        for v in self._calendar_visits(year, wanted, "", last):
            row = late if v.on < today.isoformat() else week_of(v.on)
            if row is not None:
                add(row, "visits", v.tasks)
        has = {k: n for k, n in self._trade_hours().items() if not wanted.trade or k == wanted.trade}
        # A trade reads as its hours have it, else as it's written most.
        names = {k: _most_used(c) for k, c in spelt.items()} | {k: n["trade"] for k, n in has.items()}

        def named(row: dict) -> dict:
            return row | {"hours": {names[k]: round(v, 2) for k, v in row["hours"].items()}}

        out = []
        for i, row in enumerate(rows):
            start = monday + timedelta(days=7 * i)
            worked, off, usual = self._week_worked(node, max(start, today), start + timedelta(days=6))
            can = {n["trade"]: round(n["hours"] * worked / usual, 2) for n in has.values()} if not wanted.part else {}
            out.append({"from": max(start, today).isoformat(), "to": (start + timedelta(days=6)).isoformat(), "days_off": off,
                        **named(row), "has": can,
                        "over": sorted(t for t, n in can.items() if round(row["hours"].get(trade_key(t), 0), 2) > n)})
        choices = self._calendar_choices(wanted, year)
        return {"today": today.isoformat(), "until": year.to, "people": choices["people"], "priorities": choices["priorities"],
                "weeks": out, "late": named(late), "no_date": named(no_date),
                "trades": sorted(({"trade": n, "hours": has[k]["hours"] if k in has else None} for k, n in names.items()),
                                 key=lambda r: (not r["trade"], r["trade"].lower()))}

    def _week_worked(self, node: dict | None, start: date, end: date) -> tuple[int, int, int]:
        """(the days worked from ``start`` to ``end``, how many usually worked are off, the days a usual week
        has), by the working days of the place looked at, else the workspace's, else Monday to Friday."""
        place = node and self._wo_area(node)
        calendar, _ = self._calendar_at(place and place["id"])
        usual = tuple(calendar["days"]) if calendar else USUAL_WEEK
        days = [date.fromisoformat(d) for d in _days(start.isoformat(), end.isoformat())]
        expected = [d for d in days if WEEKDAYS[d.weekday()] in usual]
        worked = [d for d in expected if calendar is None or self._shifted(calendar, d.isoformat(), "after") == d.isoformat()]
        return len(worked), len(expected) - len(worked), len(usual) or 7


def _most_used(spelt: Counter[str]) -> str:
    """The way a trade is written most (the first of them, A to Z, when it's a tie)."""
    return min(spelt, key=lambda n: (-spelt[n], n))


def _marked(by_law: bool) -> dict:
    """An entry's mark when it does work required by law; nothing on the rest."""
    return {"by_law": True} if by_law else {}


def _before(day: str) -> str:
    return (date.fromisoformat(day) - timedelta(days=1)).isoformat()


def _days(first: str, last: str) -> list[str]:
    """Every day from ``first`` to ``last``."""
    start = date.fromisoformat(first)
    return [(start + timedelta(days=i)).isoformat() for i in range((date.fromisoformat(last) - start).days + 1)]
