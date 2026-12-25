"""What becomes of a work package's visits when they meet a bigger package's (Dec 2026).

A top package can say it covers, joins or needs others on its asset (package_overlap.py). This works out what
that comes to, one due date at a time, and is the one answer behind every read of a linked package's visits:
its next visit, the calendar, a plan's year, forecasts, the work orders raised and performance.

For each due date **d**, with a window of **e** days early and **l** days late (its tolerance in days):

1. **Needs.** It's done at the last visit of a package it needs on or before d + l. None since it was last
   done: it's held on d, and the row says so (``missing``).
2. **Covered.** Else, a package that covers it has a visit from d - e to d + l: this one isn't held, and its
   tasks aren't done, nor overdue. The nearest visit covers it; the earlier, on a tie.
3. **Joined.** Else, a package it joins has a visit in that window: it moves to the nearest and is done there.
4. **Held** on d.

Then its clock. ``restart``: the next one counts from the day it was covered or moved to. ``keep``: it takes
the next date of its own pattern. Every due date takes a visit number, covered ones too, so "every 3rd visit"
stays on its rhythm. A covered visit covers nothing itself.

What a bigger package's visits are (``Stop``):

* **finished**: it was held from the day its job was started to the day it was closed (a job whose every line
  was marked not done wasn't a visit). It can cover; it's too late to join;
* **open**: on the day it started or, not started, the day it's due, and today once that has passed. So a job
  nobody starts stops covering when the smaller visit's window ends, and that visit is due again;
* **coming**: on the day it will be held, put off or moved included.

One that was skipped or cancelled, or is covered itself, isn't a visit; nor are those of a package that's
retired, or paused until it's back. What was covered by it is due again.

A task required by law, or that prevents a failure with safety or environmental consequences, is never left
past its own limit: when covering a visit would, the visit is held and the row says why (``kept_for``). Such a
visit isn't moved past that limit by joining or waiting either, and one required by law never moves later.

A visit put off by hand stays on the day it was put off to; its window for being covered goes round that day.

Each package's rows are worked out once a request, only as far ahead as someone asks, the bigger package's
first by asking it. A package with no link that could move it never comes here.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from backend.maintenance.core.dates_costs import add_interval, date_text
from backend.maintenance.core.errors import work_management_on
from backend.maintenance.core.limits import LATEST_DAY
from backend.maintenance.core.measurements import _is_calendar
from backend.maintenance.firm_limits import BY_LAW
from backend.maintenance.package_limits import nth_of, own_limits
from backend.maintenance.package_overlap import KEEP, LINKS, RESTART, resolved_clock, stored
from backend.maintenance.restart_visits import in_force

HELD, COVERED, JOINED, NEEDS = "held", "covered", "joined", "needs"
#: The most of one package's visits worked out in a request (a daily one, for 13 years).
MOST = 5_000
#: How far past a day a bigger package's visits are read, for one that comes to it from a later date (a visit
#: brought forward for a day off, or to join another).
MARGIN = 31
#: Covered visits in a row read for the next one that's held; after this many, or :data:`FEW` of them and
#: two years on, every one is taken as covered.
IN_A_ROW, FEW = 60, 12
#: The visits read ahead for a task's next turn.
TURNS = 110


def _plus(day: str, days: int) -> str:
    return (date.fromisoformat(day[:10]) + timedelta(days=days)).isoformat()


def _apart(a: str, b: str) -> int:
    """The days from ``a`` to ``b``."""
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


@dataclass(frozen=True)
class Stop:
    """A bigger package's visit, as the smaller ones see it."""

    package: dict
    due: str
    #: The days it's held: from its first to its last (the same day, unless its job took longer).
    first: str
    last: str
    #: The day another visit can still be done at it: None once it's finished.
    on: str | None
    job: dict | None = None
    started: bool = False

    def near(self, day: str) -> str:
        """The day of it nearest ``day``."""
        return min(max(day, self.first), self.last)


@dataclass(frozen=True)
class Met:
    """One due date of a package, and what becomes of it."""

    due: str
    day: str
    number: int
    how: str = HELD
    hours: float | None = None
    stop: Stop | None = None
    #: The packages it needs, when none has a visit before it falls due.
    missing: tuple = ()
    #: Why a package that covers it doesn't, this time: {task, by, on, limit, words}.
    kept_for: dict | None = None
    #: Its own open job.
    job: dict | None = None
    #: It counts from a cover (or a move) that isn't on the record yet.
    ahead: bool = False

    @property
    def held(self) -> bool:
        return self.how != COVERED


class Story:
    """A package's due dates in order, worked out as they're asked for."""

    def __init__(self) -> None:
        self.rows: list[Met] = []
        self._dues: list[str] = []
        self._more: Iterator[Met] | None = None
        #: While it's being worked out, what it asks of the package itself is answered from its own dates.
        self.busy = True

    def begin(self, rows: Iterator[Met]) -> None:
        self._more, self.busy = rows, False

    def _extend(self) -> bool:
        if self.busy or self._more is None:
            return False
        self.busy = True
        try:
            row = next(self._more, None)
        finally:
            self.busy = False
        if row is None or len(self.rows) >= MOST:
            self._more = None
            return False
        self.rows.append(row)
        self._dues.append(row.due)
        return True

    def __iter__(self) -> Iterator[Met]:
        i = 0
        while i < len(self.rows) or self._extend():
            yield self.rows[i]
            i += 1

    def on(self, due: str) -> Met | None:
        """The row of the due date ``due``."""
        while (not self._dues or self._dues[-1] < due) and self._extend():
            pass
        i = bisect_right(self._dues, due) - 1
        return self.rows[i] if i >= 0 and self._dues[i] == due else None

    def after(self, due: str) -> Iterator[Met]:
        """The rows of the due dates after ``due``."""
        while (not self._dues or self._dues[-1] <= due) and self._extend():
            pass
        i = bisect_right(self._dues, due)
        while i < len(self.rows) or self._extend():
            yield self.rows[i]
            i += 1

    def first(self) -> str | None:
        return self.rows[0].due if self.rows or self._extend() else None


class _FirmTasks:
    """The tasks of a package whose own limits have no room to spare, and when each was last done, as the
    visits worked out go by."""

    def __init__(self, m: Any, root: dict):
        self.m, self.root, self.tasks = m, root, []
        for pkg in m._package_tree(root, active_only=True):
            for member in pkg.get("members") or []:
                task = m.s.node(m.org, member["task_id"], "Task")
                if task and not task.get("retired") and m._firm_words(task):
                    self.tasks.append((task, m._firm(task, None, nth_of(member))))
        self.done: dict[str, tuple[str, float | None]] = {}

    def on(self, due: str, number: int) -> list[tuple[dict, Any]]:
        """Those that a visit is for."""
        if not self.tasks:
            return []
        tree = self.m._package_tree(self.root, active_only=True)
        ids = {t["id"] for t, _, _ in self.m._visit_tasks(self.root, tree, due, number, owed=False, with_covered=True)}
        return [x for x in self.tasks if x[0]["id"] in ids]

    def did(self, row: Met) -> None:
        """A visit was held: its tasks count from it."""
        for task, _ in self.on(row.due, row.number):
            self.done[task["id"]] = (row.day, row.hours)

    def end(self, task: dict, firm: Any) -> str | None:
        """The last day a task's own limits allow it to be done by, or None: nothing says."""
        m, ends = self.m, []
        day, reading = self.done.get(task["id"]) or (None, None)
        if day is None:
            counted = m._counted(task)
            day, reading = counted.get("last_done"), counted.get("last_done_reading")
        for lim in own_limits(task):
            if not day:
                ends.append(self._first(task, lim))
            elif _is_calendar(lim["unit"]):
                ends.append(firm.last_day(day, lim))
            elif reading is not None and self.root["unit"] == "hours":
                found = m._cadence(self.root).date_of(float(reading) + lim["n"])
                ends.append(found and found.isoformat())
            elif task["id"] not in self.done:
                ends.append(self._first(task, lim))
        return min((e for e in ends if e), default=None)

    def _first(self, task: dict, lim: dict) -> str | None:
        """When a task falls due by one of its own limits, as its record stands."""
        if lim["i"]:
            return self.m._due_by(task, task["also_interval"], task["also_unit"])["next_due"]
        return self.m._due_by(task, task["interval"], task["unit"], task.get("rule"))["next_due"]


class VisitsMeetOps:
    """What becomes of linked packages' visits (methods added to ``Maintenance``)."""

    if TYPE_CHECKING:
        def __getattr__(self, name: str) -> Any: ...  # the rest of Maintenance

    # -- the links that can move a package's visits

    def _links(self, pkg: dict) -> dict:
        """A package's links, window and clock: as recorded or, while a change is tried, as it would leave
        them (visits_meet_work.py: preview)."""
        return self._tried_links.get(pkg["id"]) or stored(pkg)

    def _bigger(self, root: dict) -> dict[str, list[dict]]:
        """The packages whose visits can move or cover a top package's: {covers, joins, needs}, each the
        live ones on its asset, by name."""
        memo = self._memo.setdefault("bigger", {})
        if root["id"] in memo:
            return memo[root["id"]]
        own = self._links(root)
        named = {"covers": self._overlap_index().get(root["id"], {}).get("covered_by", []), "joins": own["joins"],
                 "needs": own["needs"]}
        out: dict[str, list[dict]] = {}
        for how in LINKS:
            found = [x for ref in named[how] if (x := self.s.node(self.org, ref)) and x.get("label") == "WorkPackage"
                     and not x.get("retired") and self._package_parent(ref) is None]
            if found:
                asset = self._overlap_asset(root)
                found = [x for x in found if asset is not None and self._overlap_asset(x) == asset]
            out[how] = sorted(found, key=lambda x: (x["name"].lower(), x["id"]))
        memo[root["id"]] = out
        return out

    def _smaller(self, root: dict) -> list[dict]:
        """The live packages whose visits a top package's can move or cover."""
        theirs = self._overlap_index().get(root["id"], {})
        refs = dict.fromkeys([*self._links(root)["covers"], *theirs.get("joined_by", []), *theirs.get("needed_by", [])])
        return [x for ref in refs if (x := self.s.node(self.org, ref)) and x.get("label") == "WorkPackage"
                and not x.get("retired") and any(b["id"] == root["id"] for found in self._bigger(x).values() for b in found)]

    def _moved_by_others(self, root: dict) -> bool:
        """Whether a top package has a link that could move or cover its visits."""
        own = self._links(root)
        if not (own["joins"] or own["needs"] or self._overlap_index().get(root["id"], {}).get("covered_by")):
            return False
        return not root.get("retired") and any(self._bigger(root).values())

    def _meets_clock(self, root: dict) -> str:
        """restart or keep, after a visit of it was covered or moved. One with layers keeps its dates: a
        layer has dates of its own, so it can't be brought round part way through its rhythm."""
        if len(self._package_tree(root)) > 1:
            return KEEP
        return resolved_clock({**root, "overlap": self._links(root)})

    def _biggest_first(self, roots: list[dict]) -> list[dict]:
        """Packages in the order their work is raised: one after those that can cover or move it."""
        ordered = sorted(roots, key=lambda p: (p["name"].lower(), p["id"]))
        if not self._overlap_index():
            return ordered
        by_id, out, seen = {p["id"]: p for p in ordered}, [], set()

        def visit(p: dict) -> None:
            if p["id"] in seen:
                return
            seen.add(p["id"])
            if self._moved_by_others(p):
                for x in (x for found in self._bigger(p).values() for x in found):
                    if x["id"] in by_id:
                        visit(by_id[x["id"]])
            out.append(p)

        for p in ordered:
            visit(p)
        return out

    # -- a package's story

    def _meets(self, root: dict) -> Story | None:
        """A linked top package's due dates and what becomes of each; None for one nothing can move, which
        goes by its own dates, and while they're being worked out."""
        if not self._moved_by_others(root):
            return None
        story = self._memo.setdefault("meets", {}).get((root["id"], self.today()))
        if story is None:
            self._package_state(root)  # works out what it owes first, then this (_begin_story)
            story = self._memo.setdefault("meets", {}).get((root["id"], self.today()))
        return None if story is None or story.busy else story

    def _story_sentinel(self, root: dict) -> Story | None:
        """Before a package's state is worked out: its story, not begun, so nothing asks for it meanwhile."""
        if not self._moved_by_others(root):
            return None
        story = Story()
        self._memo.setdefault("meets", {})[(root["id"], self.today())] = story
        return story

    def _begin_story(self, root: dict, state: dict, story: Story) -> None:
        """A package's state, once its own dates are known, as its bigger packages leave it: ``next_visit`` is
        the first visit that's held, and ``covered`` the ones before it."""
        pause = self._pause_now(root)
        story.begin(self._meeting(root, dict(state)) if not pause or pause["until"] else iter(()))
        self._memo.pop("own_clock", None)  # worked out on its own dates until now
        state["covered"] = []
        if state["open"] or pause:
            return
        state["next_visit"] = None
        for row in story:
            if row.held:
                state["next_visit"] = row.due
                break
            state["covered"].append(row)
            if self._always_covered(len(state["covered"]), row):
                break

    def _always_covered(self, n: int, row: Met) -> bool:
        """Whether ``n`` visits covered in a row, to ``row``, are enough to say every one is."""
        return n >= IN_A_ROW or (n >= FEW and row.due > _plus(self.today(), 731))

    def _ahead(self, root: dict) -> Story:
        """Any top package's due dates to come, linked or not."""
        story = self._meets(root)
        if story is not None:
            return story
        memo = self._memo.setdefault("ahead", {})
        key = (root["id"], self.today())
        if key not in memo:
            memo[key] = Story()
            pause = self._pause_now(root)
            state = dict(self._package_state(root))
            memo[key].begin(iter(()) if root.get("retired") or (pause and not pause["until"])
                            else self._meeting(root, state))
        return memo[key]

    def _met(self, root: dict, due: str | None) -> Met | None:
        """What becomes of a linked package's visit due on ``due``."""
        story = self._meets(root) if due else None
        return story.on(due) if story and due else None

    def _met_hours(self, root: dict, due: str) -> float | None:
        """The reading a visit to come of a package by operating hours is for."""
        met = self._met(root, due)
        return self._cadence(root).hours_on(due) if met is None else met.hours

    def visits_can_move(self, task: dict) -> bool:
        """Whether a task is in a package linked to a bigger one that can cover or move its visits."""
        entry = self._package_index().get(task["id"])
        return bool(entry and entry["active"] and self._moved_by_others(entry["root"]))

    def held_visits(self, task: dict, entry: dict, after: str, until: str) -> list[str] | None:
        """The days a task in a linked package is done on after its visit due on ``after``, to ``until``: each
        visit it's on that's held, by its own date or, moved to another package's, that one's. None: nothing
        can move its package's visits."""
        root, pkg, story = entry["root"], entry["package"], self._meets(entry["root"])
        if story is None:
            return None
        cad = None if pkg["id"] == root["id"] else self._cadence(pkg)
        out: list[str] = []
        for row in story.after(after):
            if min(row.due, row.day) > until:
                break
            number = row.number if cad is None else cad.number(row.due) if cad.includes(row.due) else 0
            if row.held and number and self._own_turn(task, entry, entry["member"], number, row.due):
                out.append(self._stop_date(row))
        return [d for d in out if d <= until]

    def days_held(self, pkg: dict, start: str, end: str, most: int) -> list[str]:
        """The days a package's visits are held on, from ``start`` (today or later) to ``end``, at most ``most``: by
        its own dates or, linked to a bigger package, as that leaves them."""
        story = None if self._package_parent(pkg["id"]) else self._meets(pkg)
        if story is None:
            days = self._cadence(pkg).dates(date.fromisoformat(start), date.fromisoformat(end), most)
            return [d.isoformat() for d in days if self._in_season(pkg, d.isoformat())]
        out: list[str] = []
        for row in story:
            if min(row.due, row.day) > end or len(out) >= most:
                break
            if row.held and start <= row.day <= end:
                out.append(row.day)
        return out

    def _stop_date(self, row: Met) -> str:
        """The date a forecast has a visit to come on: its own or, done at another's, that one's."""
        if row.stop is None:
            return row.due
        stop = row.stop
        theirs = None if stop.job else self._ahead(stop.package).on(stop.due)
        own = theirs is None or self._put_off(stop.package, stop.due) or stop.on == self.today()
        return row.day if own or theirs is None else self._stop_date(theirs)

    def _next_held(self, story: Story, root: dict, after: str) -> str | None:
        """A linked package's next visit after ``after`` that's held, by its own date. Before the first one
        still to come its dates are its own, less those on record as covered."""
        first, day = story.first(), after
        if first is None or after < first:
            gone = self.covered_marks(root)
            for _ in range(1000):
                found = self._own_next(root, day) if root["timing"] == "fixed" or first is None else first
                if found is None or (first is not None and found >= first):
                    break
                if found not in gone:
                    return found
                day = found
            if first is None:
                return None
            row = story.on(first)
            if row and row.held:
                return first
            after = first
        for n, row in enumerate(story.after(after), 1):
            if row.held:
                return row.due
            if self._always_covered(n, row):
                break
        return None

    def _own_next(self, root: dict, after: str) -> str | None:
        """The date after ``after`` by a package's own timing: the next of its pattern, or (counted from the
        last visit) ``after`` plus its interval."""
        day: str | None = after
        for _ in range(1000):
            if root["timing"] == "fixed":
                found = self._cadence(root).after(day)
                day = found and found.isoformat()
            else:
                day = self._step(root, day)
            if day is None or self._in_season(root, day):
                return day
        return None

    # -- the bigger packages' visits

    def _stops(self, host: dict, start: str, end: str) -> list[Stop]:
        """A bigger package's visits that could be held on a day from ``start`` to ``end``, oldest first."""
        memo = self._memo.setdefault("stops", {})
        key = (host["id"], self.today())
        if key not in memo:
            memo[key] = [self._stops_so_far(host), self._stops_to_come(host), ""]
        found, coming, read = memo[key]
        while coming is not None and read <= _plus(end, MARGIN):
            item = next(coming, None)
            if item is None:
                coming = memo[key][1] = None
                break
            read = memo[key][2] = item[0]
            if item[1] is not None:
                found.append(item[1])
        return [x for x in found if x.last >= start and x.first <= end]

    def _stops_so_far(self, host: dict) -> list[Stop]:
        """Its finished visits, then the one whose job is open (not while it's paused: that job is held)."""
        out, today = [], self.today()
        jobs = [w for w in self.s.inn(self.org, host["id"], "RAISED_FROM") if w["label"] == "WorkOrder"]
        for w in sorted((w for w in jobs if w.get("status") == "closed" and w.get("closed")),
                        key=lambda w: (w["closed"], w["number"])):
            left = {x["task_id"] for x in w.get("released") or []}
            if w.get("lines") and all(x["task_id"] in left for x in w["lines"]):
                continue  # nothing was done on it
            first = min(self._started_on(w) or w["closed"], w["closed"])
            out.append(Stop(host, w.get("visit_on") or w["closed"], first, w["closed"], None, w, True))
        wo = self._package_state(host)["open"]
        if wo is not None and not self._pause_now(host):
            started = bool(self._job_started(wo))
            due = max(self.visit_due(wo) or today, today)
            day = min(self._started_on(wo) or self.visit_due(wo) or today, today) if started else due
            out.append(Stop(host, wo["visit_on"], day, day, due, wo, started))
        return out

    @staticmethod
    def _started_on(w: dict) -> str | None:
        """The day a job was first marked in progress."""
        return next((x["on"][:10] for x in w.get("status_history") or [] if x.get("status") == "in_progress"), None)

    def _stops_to_come(self, host: dict) -> Iterator[tuple[str, Stop | None]]:
        """Its visits with no job yet: (its own date, the visit, or None when it isn't held)."""
        today, pause = self.today(), self._pause_now(host)
        tree = [p for p in self._package_tree(host) if p["id"] == host["id"] or not self._pause_now(p)]
        first = True
        for row in self._ahead(host):
            if row.job is not None:
                continue
            if self._package_state(host)["open"] and row.due < today:
                continue  # passed since: its open job is for it too
            day = max(row.day, today, (pause or {}).get("until") or "")
            tasks = row.held and self._visit_tasks(host, tree, row.due, row.number, owed=first)
            first = False
            yield row.due, Stop(host, row.due, day, day, day) if tasks else None

    # -- one package's due dates

    def _meeting(self, root: dict, state: dict) -> Iterator[Met]:
        """A top package's due dates from the first still to do, and what becomes of each. ``state``: as its
        own dates leave it (_package_state)."""
        turn = _Turn(self, root, state)
        row = turn.first()
        while row is not None:
            yield row
            row = turn.next(row)

    # -- what the rest of Maintenance reads

    def joined_visit(self, visit: Met) -> dict:
        """What moved a visit that's done at another package's, as a job or a coming visit says it
        (visit_moves.py: {due, original_due, moved, ...})."""
        assert visit.stop is not None
        return {"due": visit.day, "original_due": visit.due, "moved": "joined", "deferrals": [], "by_law": None,
                "skipped": None, "with": self.stop_view(visit.stop, visit.how)}

    def stop_view(self, stop: Stop, how: str) -> dict:
        """A bigger package's visit, as a read names it: {id, name, how, visit_on, work_order}."""
        return {"id": stop.package["id"], "name": stop.package["name"], "how": how, "visit_on": stop.due,
                "work_order": {"id": stop.job["id"], "number": stop.job["number"]}
                if stop.job and work_management_on(self) else None}

    def with_now(self, joined: dict) -> dict:
        """The visit a job is done with, as kept on it (``with``), as it stands: {id, name, how, visit_on,
        work_order}."""
        job = self.s.node(self.org, joined.get("work_order_id") or "")
        return {"id": joined["id"], "name": (self.s.node(self.org, joined["id"]) or {}).get("name") or "", "how": joined["how"],
                "visit_on": joined.get("visit_on"),
                "work_order": {"id": job["id"], "number": job["number"]} if job and work_management_on(self) else None}

    def cover_view(self, entry: dict) -> dict:
        """What covered a visit, from the record of it: {id, name, on, visit_on, work_order}."""
        by = entry["covered_by"]
        seen = self.with_now({"id": by["package_id"], "how": COVERED, "visit_on": by.get("visit_on"),
                              "work_order_id": by.get("work_order_id")})
        return {**seen, "on": entry["day"]}

    @staticmethod
    def held_note(row: Met) -> dict:
        """Why a visit is held on its own date though it's linked to another's: ``none_in_time`` (the packages it
        needs, none of them with a visit before it falls due) or ``kept_for`` (a limit that covering would pass)."""
        return ({"none_in_time": [{"id": x["id"], "name": x["name"]} for x in row.missing]} if row.missing else {}) | (
            {"kept_for": row.kept_for} if row.kept_for else {})

    def covered_among(self, root: dict, rows: list[dict]) -> list[dict]:
        """The visits a bigger package's covers among a package's visits to come (``rows``: its page's)."""
        story = self._meets(root)
        last = max((d for v in rows if (d := (v.get("visit") or {}).get("original_due") or v.get("on"))), default=None)
        out: list[dict] = []
        for row in story or ():
            if last is None or row.due > last:
                break
            if row.how == COVERED:
                out.append(self.covered_view(row))
        return out

    def covered_view(self, row: Met) -> dict:
        """A covered visit, for a list: {on (its own date), number, hours?, covered: {by, on, days, text}}."""
        assert row.stop is not None
        days = _apart(row.due, row.day)
        by = self.stop_view(row.stop, COVERED)
        return {"on": row.due, "number": row.number, "covered": {
            **by, "on": row.day, "days": days, "text": f"Covered by {by['name']} on {date_text(row.day, 'exact')}"}} | (
                {"hours": row.hours} if row.hours is not None else {})

    def visits_ahead(self, package_id, until=None, count=None) -> dict:
        """A top package's due dates to come and what becomes of each, linked or not: {package, visits: [{due
        (its own date), on (the day it's held, or the one that covers it is), days (from one to the other),
        how: held | covered | joined | needs, number, hours?, with: the visit it's covered by or done with,
        none_in_time: the packages it needs that have none before it, kept_for: why it's held though one
        covers it, work_order}]}, up to ``until`` (a year on; two, with ``count``) or ``count`` of them."""
        pkg = self._get(str(package_id or ""), "WorkPackage")
        root = self._package_chain(pkg)[-1]
        until = until or _plus(self.today(), 366 if count is None else 732)
        rows: list[dict] = []
        for row in self._ahead(root):
            if (row.due > until and (count is None or rows)) or (count is not None and len(rows) >= count):
                break
            rows.append({"due": row.due, "on": row.day, "days": _apart(row.due, row.day), "how": row.how,
                         "number": row.number, **({"hours": row.hours} if root["unit"] == "hours" else {}),
                         "with": self.stop_view(row.stop, row.how) if row.stop else None,
                         "none_in_time": [{"id": x["id"], "name": x["name"]} for x in row.missing],
                         "kept_for": row.kept_for,
                         "work_order": {"id": row.job["id"], "number": row.job["number"]} if row.job else None})
        return {"package": {"id": root["id"], "name": root["name"]}, "visits": rows}


class _Turn:
    """One package's due dates, one after another (VisitsMeetOps._meeting)."""

    def __init__(self, m: Any, root: dict, state: dict):
        self.m, self.root, self.state, self.today = m, root, state, m.today()
        self.linked = m._moved_by_others(root)
        self.bigger = m._bigger(root) if self.linked else {how: [] for how in LINKS}
        own = m._links(root)
        self.early, self.late, self.clock = own["early_days"], m._tolerance_days(root), m._meets_clock(root)
        self.fixed, self.hourly = root["timing"] == "fixed", root["unit"] == "hours"
        #: The package as the restarts worked out so far would leave it.
        self.as_is = root
        self.firm = _FirmTasks(m, root) if self.linked else None
        last, again = state["last"], in_force(root)
        #: The last day it was held, and the last day a visit of it was covered: what comes after is new.
        self.held_on = max((last or {}).get("closed") or "", (again or {}).get("from") or "")
        self.covered_on = ""
        cover = m.last_cover(root)
        if cover:
            self.covered_on = cover["day"]
        self.passed: set = set()  # covered, with their day gone by and nothing on record yet
        pause = m._pause_now(root)
        self.back = pause and pause["until"]

    # -- its dates

    def first(self) -> Met | None:
        m, root, state, wo = self.m, self.root, self.state, self.state["open"]
        if wo is not None and not self.back:
            due, day = wo["visit_on"], m.visit_due(wo)
            visit = wo.get("visit") or {}
            number = int(wo.get("visit_number") or 0) or m._visit_number(root, due, state["raised"] - 1)
            # Counted from the end of what's on it: the visits that have passed since are too.
            return self._held(Met(due, day or due, number, JOINED if visit.get("moved") == "joined" else HELD,
                                  wo.get("visit_hours"), job=wo))
        due = state["next_visit"]
        if self.back:
            due = m._own_next(root, _plus(self.back, -1)) if self.fixed or not due or due < self.back else due
        if due is None:
            return None
        number = m._cadence(root).number(due) if self.fixed else state["raised"] + 1
        return self._decided(due, number, self._own_hours(due))

    def _own_hours(self, due: str) -> float | None:
        """The reading the first visit to come is for."""
        if not self.hourly:
            return None
        if self.fixed:
            return self.m._visit_hours(self.root, due)
        return self.m._mark_owed(self.root, self.state)

    def next(self, row: Met) -> Met | None:
        moved = row.how in (COVERED, JOINED, NEEDS)
        if self.fixed:
            due = self._after_fixed(row, moved)
            if due is None:
                return None
            return self._decided(due, self.m._cadence(self.as_is).number(due), self._hours(due))
        due, hours = self._after_last(row, moved)
        return self._decided(due, row.number + 1, hours) if due else None

    def _hours(self, due: str) -> float | None:
        return self.m._cadence(self.as_is).hours_on(due) if self.hourly else None

    def _after_fixed(self, row: Met, moved: bool) -> str | None:
        m, wo = self.m, self.state["open"]
        if row.job is not None:
            due = m._own_next(self.as_is, max(row.job.get("covers_to") or row.due, row.due))
        elif row.due < self.today and work_management_on(m) and wo is None and row.how != COVERED:
            due = m._own_next(self.as_is, self.today)  # its job is for those that have passed since too
        else:
            due = None
        if moved and self.clock == RESTART:
            self._count_from(row)
            due = self._owed_from(row.day) if row.day < self.today and row.how == COVERED else m._own_next(self.as_is, row.day)
        elif due is None and row.how == COVERED and row.due < self.today:
            self.passed.add(row.due if row.hours is None else row.hours)
            due = self._owed_from(row.due)
        elif due is None:
            due = m._own_next(self.as_is, row.due)
        # A window longer than the interval could count from before this one: its dates go forward only.
        return due if due is None or due > row.due else m._own_next(self.as_is, row.due)

    def _owed_from(self, day: str) -> str | None:
        """The next still to do when some have passed: one nobody did, else the next to come."""
        m = self.m
        if not work_management_on(m):
            return m._own_next(self.as_is, max(day, _plus(self.today, -1)))
        m._memo.setdefault("covered_ahead", {})[self.root["id"]] = self.passed
        try:
            return m._first_visit_owed(self.as_is, self.state["last"], self.today)
        finally:
            m._memo["covered_ahead"].pop(self.root["id"], None)

    def _count_from(self, row: Met) -> None:
        """The package as a restart on the day of ``row`` leaves it, that visit being the last counted."""
        self.as_is = self.m.restarted_copy(self.as_is, row.day, row.number, row.due)

    def _after_last(self, row: Met, moved: bool) -> tuple[str | None, float | None]:
        """The next of a package counted from its last visit: (its date, its reading)."""
        m, pkg = self.m, self.as_is
        kept = moved and self.clock == KEEP
        if not self.hourly:
            base = row.due if kept or (row.how == HELD and not self.linked) else row.day
            due = m._into_season(pkg, add_interval(base, pkg["every"], pkg["unit"]))
            return (due if due is None or due > row.due else m._into_season(pkg, _plus(row.due, 1))), None
        cad = m._cadence(pkg)
        if row.hours is None or not (kept or row.day == row.due):
            hours = cad.reading_at(row.day) + cad.every
        else:
            hours = row.hours + cad.every
        found = cad.date_of(hours)
        if found is None or found.isoformat() > LATEST_DAY:
            return None, None
        return m._into_season(pkg, max(found.isoformat(), _plus(row.due, 1))), hours

    # -- what becomes of one

    def _decided(self, due: str, number: int, hours: float | None) -> Met:
        m = self.m
        put_off = m._put_off(self.root, due)
        plain = Met(due, put_off["to"] if put_off else m._package_working_day(self.root, due), number, HELD, hours,
                    ahead=self.as_is is not self.root)
        row = self.decide(plain, put_off) if self.linked else plain
        if row.how == COVERED:
            self.covered_on = row.day
            return row
        return self._held(row)

    def _held(self, row: Met) -> Met:
        """What comes after ``row`` comes after the day it's held."""
        self.held_on = max(self.held_on, row.day)
        if self.firm:
            self.firm.did(row)
        return row

    def decide(self, row: Met, put_off: dict | None) -> Met:
        """What becomes of a visit, by the rules at the top of this file."""
        middle = put_off["to"] if put_off else row.due
        firm = self.firm.on(row.due, row.number) if self.firm else []
        if self.bigger["needs"] and not put_off:
            latest = self._latest(row.due, middle, firm)
            stops = [x for host in self.bigger["needs"] for x in self.m._stops(host, self.today, latest)
                     if x.on and self.held_on < x.on <= latest]
            stop = max(stops, key=lambda x: x.on or "", default=None)
            if stop is None:
                return replace(row, missing=tuple(self.bigger["needs"]))
            return replace(row, how=NEEDS, day=stop.on or row.day, stop=stop)
        if self.bigger["needs"]:
            return row
        covered, kept_for = self._covered(row, middle, firm)
        if covered:
            return covered
        if self.bigger["joins"] and not put_off:
            latest = self._latest(row.due, middle, firm)
            stops = [x for host in self.bigger["joins"] for x in self.m._stops(host, _plus(middle, -self.early), latest)
                     if x.on and self.held_on < x.on <= latest and x.on >= _plus(middle, -self.early)]
            stop = min(stops, key=lambda x: (abs(_apart(middle, x.on or middle)), x.on), default=None)
            if stop is not None:
                return replace(row, how=JOINED, day=stop.on or row.day, stop=stop, kept_for=kept_for)
        return replace(row, kept_for=kept_for)

    def _latest(self, due: str, middle: str, firm: list) -> str:
        """The last day a visit can move to: the end of its window, or of a limit with no room to spare."""
        assert self.firm is not None
        if any(task.get("source") == BY_LAW for task, _ in firm):
            return due
        ends = [e for e in (self.firm.end(task, limit) for task, limit in firm) if e]
        return max(due, min([_plus(middle, self.late), *ends]))

    def _covered(self, row: Met, middle: str, firm: list) -> tuple[Met | None, dict | None]:
        """(the visit as the nearest one that covers it leaves it, or None; why the nearest one doesn't)."""
        start, end = _plus(middle, -self.early), _plus(middle, self.late)
        near = []
        for host in self.bigger["covers"]:
            for stop in self.m._stops(host, start, end):
                day = stop.near(middle)
                # One it was already held after is behind it. Keeping its dates, one visit can cover two of them.
                fresh = day > self.covered_on or (self.clock == KEEP and day == self.covered_on)
                if start <= day <= end and day > self.held_on and fresh:
                    near.append((abs(_apart(middle, day)), day, stop.package["name"], stop))
        why = None
        for _, day, _, stop in sorted(near, key=lambda x: x[:3]):
            found = replace(row, how=COVERED, day=day, stop=stop)
            against = self._past_limit(found, firm)
            if against is None:
                return found, None
            why = why or against
        return None, why

    def _past_limit(self, row: Met, firm: list) -> dict | None:
        """Why a visit can't be covered: a task on it with no room to spare would next be done past its own
        limit. None: it can."""
        if not firm or self.firm is None:
            return None
        trial = _Turn.__new__(_Turn)
        trial.__dict__.update(self.__dict__, linked=False, firm=None, passed=set(self.passed))
        waiting = {task["id"]: (task, limit) for task, limit in firm}
        after: Met | None = row
        for _ in range(TURNS):
            after = trial.next(after) if after else None
            if after is None:
                break
            for task, limit in self.firm.on(after.due, after.number):
                if task["id"] in waiting:
                    waiting.pop(task["id"])
                    end = self.firm.end(task, limit)
                    if end is not None and max(after.day, after.due) > end:
                        return self._against(row, task, limit, end)
            if not waiting:
                return None
        task, limit = next(iter(waiting.values()))
        return self._against(row, task, limit, self.firm.end(task, limit) or row.due)

    def _against(self, row: Met, task: dict, limit: Any, end: str) -> dict:
        assert row.stop is not None
        name = row.stop.package["name"]
        return {"task": {"id": task["id"], "name": task["name"]}, "by": {"id": row.stop.package["id"], "name": name},
                "on": row.day, "limit": end,
                "text": f"Held, though {name} covers it: {task['name']} would go past its own limit on "
                        f"{date_text(end, 'exact')}{limit.words}"}
