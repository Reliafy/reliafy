"""Tasks on dates: each task as a RePyability ``schedule.Task`` (its rule, its limit, its labour)
and the rows of due dates for one position."""

from __future__ import annotations

from datetime import date, timedelta

from backend.maintenance import service as svc
from backend.maintenance.service import Maintenance
from backend.maintenance.package_limits import own_limits


# ---- tasks on dates ------------------------------------------------------------------------

def _labour_hours(view: dict) -> float | None:
    lines = (view.get("resources") or {}).get("labour") or []
    total = 0.0
    for line in lines:
        try:
            total += float(line.get("people") or 1) * float(line.get("hours") or 0)
        except (TypeError, ValueError):
            continue
    return total or None


def _limit(m: Maintenance, task: dict, interval, unit, rule, hours_map, main: bool = True) -> tuple[object | None, str | None]:
    """One limit of a task as the library's: a Recurrence on the calendar, or Usage by the
    position's hours map. (limit, None), or (None, why it can't be put on dates). The main limit
    on the calendar carries the task's season and excluded dates (task_season.py)."""
    from backend.maintenance import task_season
    from backend.maintenance.schedule import Recurrence

    found, why = _limit_of(m, task, interval, unit, rule, hours_map)
    if main and isinstance(found, Recurrence) and (task.get("season") or task.get("excluding")) \
            and (rule or {}).get("kind") != "shutdowns":
        found = task_season.with_limits(found, task)
    return found, why


def _limit_of(m: Maintenance, task: dict, interval, unit, rule, hours_map) -> tuple[object | None, str | None]:
    from backend.maintenance import how_often, schedule

    norm = svc._norm_unit(unit) or "days"
    if norm in svc.CALENDAR_UNITS:
        planned = task.get("plan_from")  # on the plan's dates: every interval from its first (plan_dates.py)
        start = planned["date"] if planned else task["start"]
        if rule and rule["kind"] == "shutdowns":
            # Due its interval after it was last done; done at the next shutdown (visits, _lib_task).
            return schedule.Recurrence.every(int(rule["every"]), rule["unit"], task["start"]), None
        if rule:
            return how_often.recurrence(rule, task["start"]), None
        if float(interval).is_integer() and interval >= 1:
            return schedule.Recurrence.every(int(interval), norm, start), None
        days = round(float(interval) * svc._DAYS_PER[norm])
        return schedule.Recurrence.every(max(1, days), "days", start), None
    if norm != "hours":
        return None, f"by use in {unit}: only operating hours are put on dates for now"
    if hours_map is None:
        return None, "by use: no operating plan and no hours readings to put it on dates"
    if hours_map["basis"].get("reading") is None:
        return None, "by use: no hours reading here to count from (record the hours counter)"
    return schedule.Usage(float(interval), "hours"), None


def _out_of_service_spans(m: Maintenance, task: dict) -> list[tuple[str, str | None]]:
    """The out-of-service spans on the task's position and those above it: [(from, until or None)],
    ISO days, ``until`` the day it's back (None: no return date)."""
    subject = svc._subject(m.s, m.org, task)
    if not subject or subject.get("label") != "Position":
        return []
    out = []
    for node_id in [subject["id"]] + m._ancestor_ids(subject["id"]):
        entry = (m.s.node(m.org, node_id) or {}).get("out_of_service")
        if entry and entry.get("from"):
            out.append((entry["from"][:10], (entry.get("until") or "")[:10] or None))
    return out


def _outside(spans, visits, anchor: str):
    """The days a calendar task can be done on with its position out of service in ``spans``: the
    shutdown visits it has (``visits``) outside them, or every day outside them. A due date inside
    one waits for the return, as Next due says (ops/tasks.py)."""
    from backend.maintenance.core.limits import LATEST_DAY
    from backend.maintenance.schedule import Recurrence

    if visits is not None:
        keep = [d for d in visits.dates(anchor, LATEST_DAY)
                if not any(a <= d.isoformat() and (b is None or d.isoformat() < b) for a, b in spans)]
        return Recurrence.on([d.isoformat() for d in keep]) if keep else None
    data = Recurrence.every(1, "days", anchor).to_dict()
    data["excluding"] = [[a, (date.fromisoformat(b) - timedelta(days=1)).isoformat() if b else LATEST_DAY]
                         for a, b in spans if not b or b > a]
    return Recurrence.from_dict(data)


def _numbered_visits(m: Maintenance, pkg: dict, start: date, end: date) -> list[tuple[date, int]]:
    """A package's dates in a period, each with its visit number: the same for every task in it, so read once."""
    memo = m._memo.setdefault("numbered_visits", {})
    key = (pkg["id"], start, end)
    if key not in memo:
        cad = m._cadence(pkg)
        memo[key] = [(d, cad.number(d)) for d in cad.dates(start, end, 4000)]
    return memo[key]


def _package_visits(m: Maintenance, task: dict, start: date, end: date, first: str) -> list[str] | None:
    """The visits of the active package a task is in that it's done on (its visit rule: every visit, or
    every Nth) after the one due on ``first``, from ``start`` to ``end``; None when they aren't on a
    fixed calendar (by hours, or floating from the last one done). In a package linked to a bigger one,
    whatever its timing, they're the visits that are held, on the day each is (visits_meet.py)."""
    entry = m._package_index().get(task["id"])
    if not entry or not entry["active"]:
        return None
    pkg, root, member = entry["package"], entry["root"], entry["member"]
    held = m.held_visits(task, entry, first, end.isoformat())
    if held is not None:
        return held
    if root.get("unit") == "hours" or (pkg["id"] == root["id"] and root.get("timing") != "fixed"):
        return None
    try:
        days = [d for d, number in _numbered_visits(m, pkg, start, end + timedelta(days=366))
                if m._own_turn(task, entry, member, number, d.isoformat())]
    except (ValueError, TypeError, KeyError, AttributeError):
        return None
    return [d.isoformat() for d in days if d.isoformat() > first]


def _on_every_visit(m: Maintenance, task: dict) -> bool:
    """Whether a task in a package is due about as often as its visits come, so it's counted on each of them.
    One due less often is counted by its own interval, on the first visit once it has passed."""
    entry = m._package_index()[task["id"]]
    gap = m._visit_steps(entry["package"], entry["member"])["gap_days"]
    own = [lim["n"] * svc._DAYS_PER[lim["unit"]] for lim in own_limits(task) if svc._is_calendar(lim["unit"])]
    return not gap or not own or min(own) <= 1.1 * gap


def _reading_from(m: Maintenance, task: dict, view: dict) -> float | None:
    """The reading a task by use steps on from: when it was last done; on the plan's dates, or put off to a
    reading, one interval before the one it's due at."""
    interval, unit = m._use_limit(task)
    if not task.get("plan_from") and task.get("due_reading") is None:
        return task.get("last_done_reading")
    at = next((lim["due_at_reading"] for lim in view.get("limits") or [] if lim.get("due_at_reading") is not None), None)
    return None if at is None or not unit else at - interval


def _lib_task(m: Maintenance, task: dict, hours_map, end: date, name: str | None = None, hours_only: bool = False,
              start: date | None = None):
    """One task as the library's Task: ((lib, view, basis, first, by_use), None), or (None, why it
    can't be put on dates). ``hours_only`` (by operating hours with no duty): a calendar limit
    beside a limit by use is left out, as nothing turns it into hours. A calendar task on a position
    out of service isn't done while it's out: a date then waits for the return (from ``start``,
    default today); by use, the duty plan already stops the hours."""
    from backend.maintenance import schedule

    view = m._task_view(task)
    task = m.restarted(task)  # restart on a replacement (restart.py): counted from the item fitted
    every, why = _limit(m, task, task["interval"], task["unit"], task.get("rule"), hours_map)
    also = None
    if hours_only and task.get("also_unit") and svc._is_calendar(task["also_unit"]):
        pass
    elif why is None and task.get("also_interval") and task.get("also_unit"):
        also, why = _limit(m, task, task["also_interval"], task["also_unit"], None, hours_map, main=False)
    if why:
        return None, why
    visits = None
    if (task.get("rule") or {}).get("kind") == "shutdowns":
        from backend.maintenance.shutdowns import shutdown_dates

        subject = svc._subject(m.s, m.org, task)
        shuts = shutdown_dates(m, subject["id"], m.today(), end.isoformat()) if subject else []
        if not shuts:
            return None, "at shutdowns: no planned shutdown here in the forecast"
        visits = schedule.Recurrence.on([x["on"] for x in shuts])
    by_use = not svc._is_calendar(task["unit"]) or bool(task.get("also_unit")
                                                       and not svc._is_calendar(task["also_unit"]))
    last_reading = None
    if by_use:
        last_reading = _reading_from(m, task, view)
        readings = hours_map["readings"]
        if last_reading is None and readings:
            last_reading = svc._reading_at(readings, task.get("last_done") or task["start"])
        if last_reading is None:
            last_reading = float(readings[0]["value"]) if readings else 0.0
    # As the task view counts it: an interval from when it was last done, else from when it was made;
    # a date it was set to fall due (its start, or rescheduled) comes first, then its limits from there.
    first = m.put_off_to(task) or svc._first_due(task)
    visit_on = None  # the own date of the package's visit it's next done on, where that's held on another day
    spans = _out_of_service_spans(m, task)
    in_package = False  # done on its package's visits
    if view.get("due_by") == "package" and (not by_use or m.visits_can_move(task)):
        # In an active work package on the calendar: done on the package's visits, from the next
        # visit it's due on, as its Next due says (PLN-J10: the Cost forecast put a seal change a
        # year on, 23 Nov 2027, though its shutdown package does it on 12 Dec 2026).
        visit = view.get("visit") or {}
        # Put off, or not held on a day off: the package's other visits stay where they are, so the
        # one after isn't too soon after it.
        own = visit["original_due"] if visit.get("moved") else view.get("next_due")
        later = _package_visits(m, task, start or date.fromisoformat(m.today()), end, own) if own else None
        if later is not None and visits is None and (by_use or _on_every_visit(m, task)):
            # Exactly those: counted by its own interval, a first Monday a month on from the last is
            # sometimes a day or two short of it, and that visit would be passed over.
            later = [d for d in later if not any(a <= d and (b is None or d < b) for a, b in spans)]
            every, also, by_use, first = schedule.Recurrence.on(sorted({own, *later})), None, False, None
            in_package = True
        elif later is not None and visits is None:
            visits = schedule.Recurrence.on(sorted({own, *later}))
        if view.get("next_due") and not first and not by_use:
            first = view["next_due"]
            visit_on = visit["original_due"] if visit.get("moved") else None
    if spans and not by_use:
        day0 = (start or date.fromisoformat(m.today())).isoformat()
        for a, b in spans:
            if a <= day0 and (b is None or day0 < b):
                if b is None:
                    return None, "out of service, with no return date: not done until it's back"
                # Out now: due when it's back, unless its own date comes later (PLN-J09).
                own = [lim["next_due"] for lim in view.get("limits") or [] if lim.get("next_due")]
                if first and first < b or not first and (not own or min(own) < b):
                    first, visit_on = b, None
        visits = visits if in_package else _outside(spans, visits, min([day0] + [a for a, _b in spans]))
        if visits is None and not in_package:
            return None, "at shutdowns: no planned shutdown here while it's in service"
    on_pattern = bool(task.get("rule")) and task["rule"]["kind"] != "shutdowns"
    last_done = visit_on or first or task.get("last_done") or (None if on_pattern else task["start"])
    planned = task.get("plan_from")
    if planned and first and not by_use:  # put off or brought forward: the plan goes on from its own date
        last_done = max(first, m.own_date(task) or first)
    if last_done and last_done > end.isoformat():
        last_done = None
    cost = (view.get("cost") or {}).get("amount")
    lib = schedule.LibraryTask(name or task["name"], every=every, also=also, last_done=last_done, cost=cost,
                               duration=_labour_hours(view), last_done_reading=last_reading, visits=visits,
                               resets=False if planned else None)
    basis = hours_map["basis"]["text"] if by_use or not svc._is_calendar(task["unit"]) else "At planned shutdowns" if visits else "On the calendar"
    return (lib, view, basis, first if first and first <= end.isoformat() else None, by_use), None


def _task_rows(m: Maintenance, pos: dict, hours_map, start: date, end: date,
               only: set | None = None, hours_only: bool = False, whatif: dict | None = None) -> tuple[list, list, list]:
    """The position's tasks as the library's Tasks: (rows [(library Task, view, task, basis)],
    not on dates [{task, reason}], the library Tasks). ``only``: just these task ids. ``whatif``
    (support_whatif.py): a task dropped is left out, a task stretched counts at its new interval."""
    from backend.maintenance import support_whatif
    rows, skipped = [], []
    names: set = set()
    for task in sorted(m._tasks_on(pos["id"]), key=lambda t: (t.get("name") or "", t["id"])):
        if only is not None and task["id"] not in only:
            continue
        if (task.get("trigger") or {}).get("kind") in ("failure", "found"):
            continue  # a failure mode's response: counted on its failure lines (forecast_lines.py)
        if svc._on_event_only(task):
            skipped.append({"task": {"id": task["id"], "name": task["name"]}, "reason": "waits for its trigger"})
            continue
        plan = support_whatif.plan_of(whatif, task["id"])
        if plan and plan.get("drop"):
            continue
        if plan and plan.get("interval"):
            task = {**task, "interval": plan["interval"], "rule": None}
        name = task["name"] if task["name"] not in names else f"{task['name']} ({task['id'][:6]})"
        found, why = _lib_task(m, task, hours_map, end, name, hours_only=hours_only, start=start)
        if why:
            skipped.append({"task": {"id": task["id"], "name": task["name"]}, "reason": why})
            continue
        names.add(name)
        lib, view, basis, first, by_use = found
        rows.append((lib, view, task, basis, first, by_use))
    return rows, skipped, [r[0] for r in rows]
