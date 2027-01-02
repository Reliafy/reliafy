"""The days a place works, and how early a job is raised (Dec 2026).

**Working days and holidays.** The workspace has one list (its working weekdays, its holidays and
where a visit that falls on another day goes); a place can have its own, which it and everything
inside it use instead. ``moves`` says where: ``stay`` (it's done on its day all the same, the
default), ``before`` (the last working day before it) or ``after`` (the next one). A task or a
package can say otherwise for itself (``non_working``): a Saturday round stays on Saturdays while
the rest of the site's work moves to Monday.

Only the day a visit is held moves. Its own date is kept beside it (visit_moves.py), it isn't late
for having moved, and the plan's dates don't move with it (plan_dates.py). A date by use (the day a
meter is expected to reach a reading) is an estimate and never moves.

**Required by law.** A task that a law, a regulation or a standard requires (source ``statutory``), and
a package's visit with one on it, never moves later: ``after`` is the working day before for it,
whoever set it. Where that day has already gone, it stays on its own date.

A visit brought forward stays on its own date too when the working day before already has the one
before it: a daily check isn't done twice on a Friday for the weekend.

With no working days set, nothing here moves anything: every date is as it was.

**Notice.** How many days before it's due a job is raised by the daily run, on a task or a package.
None is the usual :data:`DEFAULT_NOTICE_DAYS`.

New events (older logs replay unchanged):

* ``workspace.working_days_set {location_id, days, holidays, moves, on}``: the whole setting each
  time (``location_id`` None: the workspace's own);
* ``workspace.working_days_cleared {location_id, on}``: back to what the place is inside uses;
* ``task.non_working_set`` / ``package.non_working_set {id, moves}`` (None: as its place);
* ``task.notice_set`` / ``package.notice_set {id, days}`` (None: the usual).

The dates are the library's (``Recurrence`` on the working weekdays, less the holidays).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta

from backend.maintenance.core.errors import Invalid, NotFound
from backend.maintenance.core.helpers import _day, _list, _text
from backend.maintenance.core.measurements import _subject
from backend.maintenance.store import GraphStore

#: The source of a task that a law, a regulation or a standard requires.
LAW = "statutory"
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
USUAL_WEEK = WEEKDAYS[:5]
MOVES = ("stay", "before", "after")
#: How many days before it's due a job is raised, unless its task or package says.
DEFAULT_NOTICE_DAYS = 14
MAX_NOTICE_DAYS = 366
MAX_HOLIDAYS = 500
#: How far either side of a visit a working day is looked for.
LOOK_DAYS = 400


def node_id(location_id: str | None) -> str:
    return f"working_days:{location_id or 'workspace'}"


def _working_days_set(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, node_id(p.get("location_id")), "WorkingDays", {
        "location_id": p.get("location_id"), "days": list(p["days"]), "holidays": list(p.get("holidays") or []),
        "moves": p.get("moves") or "stay", "on": p.get("on"), "by": p.get("by"), "cleared": False})


def _working_days_cleared(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, node_id(p.get("location_id")), {"cleared": True, "on": p.get("on"), "by": p.get("by")})


def _non_working_set(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"non_working": p.get("moves")})


def _notice_set(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"notice_days": p.get("days")})


PROJECTORS = {
    "workspace.working_days_set": _working_days_set, "workspace.working_days_cleared": _working_days_cleared,
    "task.non_working_set": _non_working_set, "package.non_working_set": _non_working_set,
    "task.notice_set": _notice_set, "package.notice_set": _notice_set,
}


def _weekday(value) -> str:
    text = str(value or "").strip().capitalize()
    found = [d for d in WEEKDAYS if len(text) >= 3 and d.startswith(text)]
    if len(found) != 1:
        raise Invalid(f"A working day is a day of the week, like Monday; got {value!r}.")
    return found[0]


def check_days(value) -> list[str]:
    """Working weekdays from a request, in week order; at least one."""
    days = {_weekday(x) for x in _list(value, "working days", 7)}
    if not days:
        raise Invalid("Pick at least one working day.")
    return [d for d in WEEKDAYS if d in days]


def check_holidays(value) -> list[dict]:
    """Holidays from a request: dates, or {from, to?, name?}; in date order."""
    out = []
    for item in _list(value, "holidays", MAX_HOLIDAYS):
        if not isinstance(item, dict):
            item = {"from": item}
        first = _day(item.get("from") or item.get("on"), "holiday") if (item.get("from") or item.get("on")) else None
        if first is None:
            raise Invalid("A holiday needs its date: {from, to?, name?}.")
        last = _day(item["to"], "holiday's last day") if item.get("to") else first
        if last < first:
            raise Invalid("A holiday's last day comes after its first.")
        if (date.fromisoformat(last) - date.fromisoformat(first)).days > 366:
            raise Invalid("A holiday is at most a year long.")
        out.append({"from": first, "to": last, "name": _text(item.get("name"), "holiday's name")[:80]})
    return sorted(out, key=lambda h: (h["from"], h["to"], h["name"]))


def check_moves(value, blank: bool = False) -> str | None:
    if blank and value in (None, ""):
        return None
    if value == "nearest":
        raise Invalid("The nearest working day isn't available: pick the working day before or after.")
    if value not in MOVES:
        raise Invalid("A visit on a non-working day stays (stay), or moves to the working day before (before) or "
                      "after (after).")
    return value


def shift(calendar: dict, day: str, moves: str) -> str:
    """The day a visit due on ``day`` is held: ``day`` itself when it's worked (or nothing near is),
    else the working day before or after."""
    from backend.maintenance.schedule import Recurrence

    on = date.fromisoformat(day[:10])
    first, last = on - timedelta(days=LOOK_DAYS), on + timedelta(days=LOOK_DAYS)
    away = [(h["from"], h["to"]) for h in calendar.get("holidays") or []
            if h["to"] >= first.isoformat() and h["from"] <= last.isoformat()]
    worked = Recurrence.weekly(list(calendar["days"]), anchor=first, excluding=away or None)
    if worked.includes(on):
        return day
    if moves == "after":
        found = worked.on_or_after(on)
    else:
        earlier = worked.dates(first, on)
        found = earlier[-1] if earlier else None
    return found.isoformat() if found is not None and found <= last else day


class WorkingDaysOps:
    """Working days, holidays and notice (methods added to ``Maintenance``)."""

    #: Set by the daily run (daily.py): jobs are raised by each task's and package's own notice, not
    #: only by the days asked for, which is what someone raising them by hand means.
    by_notice = False

    # -- the calendars

    def _calendars(self) -> dict:
        """{location id (None: the workspace's): its working days}, once per read."""
        memo = self._memo.get("working_days")
        if memo is None:
            memo = self._memo["working_days"] = {
                n.get("location_id"): n for n in self.s.nodes(self.org, "WorkingDays") if not n.get("cleared")}
        return memo

    def _calendar_at(self, location_id: str | None) -> tuple[dict | None, str | None]:
        """The working days in force at a place, and whose they are (None: the workspace's)."""
        found = self._calendars()
        if location_id:
            for lid in [location_id, *(x["id"] for x in reversed(self._location_path(location_id)))]:
                if lid in found:
                    return found[lid], lid
        return found.get(None), None

    def _moves_at(self, subject: dict | None, owner: dict) -> tuple[dict | None, str]:
        """The working days in force where ``owner`` (a task or a package) is, and where its visits go by
        them: its own setting, else the place's."""
        place = self._wo_area(subject) if subject else None
        calendar, _ = self._calendar_at(place and place["id"])
        return calendar, (owner.get("non_working") or calendar["moves"]) if calendar else "stay"

    def working_date(self, subject: dict | None, day: str | None, owner: dict,
                     by_law: Callable[[], bool] | None = None) -> str | None:
        """The day a visit of ``owner`` (a task or a package) on ``subject`` due on ``day`` is held. One
        required by law never moves later: it goes to the working day before instead. ``by_law`` says so
        for a package's visit (asked only when it would move later); a task's own source says for it."""
        if day is None or not self._calendars():
            return day
        calendar, moves = self._moves_at(subject, owner)
        if calendar is None or moves == "stay":
            return day
        held = self._shifted(calendar, day, moves)
        if held > day and (by_law() if by_law else owner.get("source") == LAW):
            held = self._shifted(calendar, day, "before")
        return held

    def moved_by_law(self, subject: dict | None, owner: dict, own: str, held: str) -> str | None:
        """Whether it's the law that put a visit on the day before (its place, or its own setting, says the
        day after): "task" (the task itself is required), "package" (one on the visit is), or None."""
        if held >= own or self._moves_at(subject, owner)[1] != "after":
            return None
        return "task" if owner["label"] == "Task" else "package"

    def _shifted(self, calendar: dict, day: str, moves: str) -> str:
        memo = self._memo.setdefault("working_date", {})
        key = (calendar["id"], day, moves)
        if key not in memo:
            memo[key] = shift(calendar, day, moves)
        return memo[key]

    def working_days(self, location_id=None) -> dict:
        """The working days in force for the workspace or a place: {days, holidays, moves, set (its own,
        or None), from (whose are in force: None nothing is set, "workspace" or a place)}, and the
        places with their own."""
        loc = self._get(str(location_id), "Location") if location_id not in (None, "") else None
        calendar, whose = self._calendar_at(loc and loc["id"])
        own = self._calendars().get(loc and loc["id"])

        def view(c: dict) -> dict:
            return {"days": list(c["days"]), "holidays": list(c["holidays"]), "moves": c["moves"]}

        shown = view(calendar) if calendar else {"days": list(USUAL_WEEK), "holidays": [], "moves": "stay"}
        places = [{"id": lid, "name": (self.s.node(self.org, lid) or {}).get("name", "")}
                  for lid in self._calendars() if lid]
        return {"location": self._location_brief(loc), **shown, "set": bool(own),
                "from": None if calendar is None else (
                    {"kind": "location", "id": whose, "name": (self.s.node(self.org, whose) or {}).get("name", "")}
                    if whose else {"kind": "workspace"}),
                "places": sorted(places, key=lambda x: x["name"].lower())}

    def set_working_days(self, days=None, holidays=None, moves=None, location_id=None, clear=False) -> dict:
        """Set the workspace's working days, or a place's own (location_id): days (weekday names),
        holidays ([{from, to?, name?}]) and moves (stay, before, after). Left out keeps what's in force
        there. ``clear``: a place goes back to what it's inside uses; the workspace, to none."""
        loc = self._live_location(location_id) if location_id not in (None, "") else None
        lid = loc and loc["id"]
        stamp = {"location_id": lid, "on": self.today()} | ({"by": self.actor} if self.actor else {})
        if clear:
            if lid in self._calendars():
                self._emit("workspace.working_days_cleared", stamp)
            return self.working_days(lid)
        now = self.working_days(lid)
        payload = {"days": now["days"] if days is None else check_days(days),
                   "holidays": now["holidays"] if holidays is None else check_holidays(holidays),
                   "moves": now["moves"] if moves is None else check_moves(moves)}
        if not now["set"] or payload != {k: now[k] for k in payload}:
            self._emit("workspace.working_days_set", {**payload, **stamp})
        return self.working_days(lid)

    # -- a task's or a package's own settings

    def _visit_owner(self, target_id) -> dict:
        """The task or top package a visit setting goes on (a layer's visits are its top package's)."""
        node = self.s.node(self.org, str(target_id or ""))
        if node is None:
            raise NotFound(str(target_id))
        if node["label"] == "Task":
            if node.get("retired"):
                raise Invalid(f"{node['name']} has been retired: restore it first.")
            entry = self._package_index().get(node["id"])
            if entry:
                raise Invalid(f"{node['name']} is done on the visits of {entry['root']['name']}: set it on that "
                              "package.")
            return node
        if node["label"] == "WorkPackage":
            return self._package_chain(self._live_package(node["id"]))[-1]
        raise Invalid("Give a task or a work package.")

    def set_non_working(self, target_id, moves=None) -> dict:
        """What a task's or package's visit does on a non-working day: stay, before, after, or None (as
        its place's working days say)."""
        node = self._visit_owner(target_id)
        value = check_moves(moves, blank=True)
        kind = "task" if node["label"] == "Task" else "package"
        if value != node.get("non_working"):
            self._emit(f"{kind}.non_working_set", {"id": node["id"], "moves": value})
        return self.visit_settings(node["id"])

    def set_notice(self, target_id, days=None) -> dict:
        """How many days before it's due the daily run raises a task's or package's job (0: on the day);
        None: the usual."""
        node = self._visit_owner(target_id)
        value = None
        if days not in (None, ""):
            try:
                number = float(days) if not isinstance(days, bool) else -1.0
            except (TypeError, ValueError, OverflowError):
                number = -1.0
            if not number.is_integer() or not 0 <= number <= MAX_NOTICE_DAYS:
                raise Invalid(f"Notice is a whole number of days from 0 to {MAX_NOTICE_DAYS}, or blank for the usual "
                              f"{DEFAULT_NOTICE_DAYS}.")
            value = int(number)
        kind = "task" if node["label"] == "Task" else "package"
        if value != node.get("notice_days"):
            self._emit(f"{kind}.notice_set", {"id": node["id"], "days": value})
        return self.visit_settings(node["id"])

    def visit_settings(self, target_id) -> dict:
        """A task's or package's notice and what its visits do on a non-working day, with what's in
        force at its place, and its tasks that are required by law (their visits never move later)."""
        node = self._visit_owner(target_id)
        subject = self._package_subject(node) if node["label"] == "WorkPackage" else _subject(self.s, self.org, node)
        place = self._wo_area(subject) if subject else None
        calendar, _ = self._calendar_at(place and place["id"])
        there = calendar["moves"] if calendar else "stay"
        ids = [node["id"]] if node["label"] == "Task" else [
            m["task_id"] for p in self._package_tree(node) for m in p.get("members") or []]
        found = [t for t in (self.s.node(self.org, tid) for tid in ids) if t and t.get("source") == LAW and not t.get("retired")]
        return {"id": node["id"], "name": node["name"], "kind": "task" if node["label"] == "Task" else "package",
                "notice_days": node.get("notice_days"), "notice_default": DEFAULT_NOTICE_DAYS,
                "non_working": node.get("non_working"), "non_working_there": there,
                "working_days_set": calendar is not None,
                "law": [{"id": t["id"], "name": t["name"], "reference": t.get("reference", "")} for t in found]}

    # -- notice in the daily run

    def raise_until(self, node: dict, horizon_days: int) -> str:
        """The last due date a job is raised for now: today plus the horizon asked for, or (the daily
        run) plus the task's or package's own notice."""
        own = node.get("notice_days") if self.by_notice else None
        return (date.fromisoformat(self.today()) + timedelta(days=horizon_days if own is None else own)).isoformat()

    def tasks_to_raise(self, horizon_days: int) -> list[dict]:
        """The task views due within the horizon, or (the daily run) within each one's own notice."""
        if not self.by_notice:
            return self.due_tasks(horizon_days)
        nodes = {t["id"]: t for t in self.s.nodes(self.org, "Task") if t.get("notice_days") is not None}
        furthest = max([horizon_days, *(t["notice_days"] for t in nodes.values())])
        return [v for v in self.due_tasks(furthest)
                if v["next_due"] <= self.raise_until(nodes.get(v["id"]) or {}, horizon_days)]
