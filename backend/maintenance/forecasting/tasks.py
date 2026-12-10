"""Tasks on dates: each task as a RePyability ``schedule.Task`` (its rule, its limit, its labour)
and the rows of due dates for one position."""

from __future__ import annotations

from datetime import date

from backend.maintenance import service as svc
from backend.maintenance.service import Maintenance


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
        if rule and rule["kind"] == "shutdowns":
            # Due its interval after it was last done; done at the next shutdown (visits, _lib_task).
            return schedule.Recurrence.every(int(rule["every"]), rule["unit"], task["start"]), None
        if rule:
            return how_often.recurrence(rule, task["start"]), None
        if float(interval).is_integer() and interval >= 1:
            return schedule.Recurrence.every(int(interval), norm, task["start"]), None
        days = round(float(interval) * svc._DAYS_PER[norm])
        return schedule.Recurrence.every(max(1, days), "days", task["start"]), None
    if norm != "hours":
        return None, f"by use in {unit}: only operating hours are put on dates for now"
    if hours_map is None:
        return None, "by use: no operating plan and no hours readings to put it on dates"
    if hours_map["basis"].get("reading") is None:
        return None, "by use: no hours reading here to count from (record the hours counter)"
    return schedule.Usage(float(interval), "hours"), None


def _lib_task(m: Maintenance, task: dict, hours_map, end: date, name: str | None = None, hours_only: bool = False):
    """One task as the library's Task: ((lib, view, basis, first, by_use), None), or (None, why it
    can't be put on dates). ``hours_only`` (by operating hours with no duty): a calendar limit
    beside a limit by use is left out, as nothing turns it into hours."""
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
        last_reading = task.get("last_done_reading")
        readings = hours_map["readings"]
        if last_reading is None and readings:
            last_reading = svc._reading_at(readings, task.get("last_done") or task["start"])
        if last_reading is None:
            last_reading = float(readings[0]["value"]) if readings else 0.0
    # As the task view counts it: an interval from when it was last done, else from when it was made;
    # a date it was set to fall due (its start, or rescheduled) comes first, then its limits from there.
    first = svc._first_due(task)
    on_pattern = bool(task.get("rule")) and task["rule"]["kind"] != "shutdowns"
    last_done = first or task.get("last_done") or (None if on_pattern else task["start"])
    if last_done and last_done > end.isoformat():
        last_done = None
    cost = (view.get("cost") or {}).get("amount")
    lib = schedule.LibraryTask(name or task["name"], every=every, also=also, last_done=last_done, cost=cost,
                               duration=_labour_hours(view), last_done_reading=last_reading, visits=visits)
    basis = hours_map["basis"]["text"] if by_use else "At planned shutdowns" if visits else "On the calendar"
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
        found, why = _lib_task(m, task, hours_map, end, name, hours_only=hours_only)
        if why:
            skipped.append({"task": {"id": task["id"], "name": task["name"]}, "reason": why})
            continue
        names.add(name)
        lib, view, basis, first, by_use = found
        rows.append((lib, view, task, basis, first, by_use))
    return rows, skipped, [r[0] for r in rows]
