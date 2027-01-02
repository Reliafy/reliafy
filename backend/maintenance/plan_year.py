"""What a year of a plan comes to: each task's dates, and the visits, jobs, labour hours and cost they
make, over any set of positions and places.

The dates and costs are the forecast's (forecasting/): the same rows a position's Cost forecast counts,
so a plan on one asset gives the same tasks, hours and planned cost as that asset's forecast with
failures left out (but for the last day, below). A plan may be on a place, or leave a part out, which a position's forecast can't, so
the rows are added up here over the ids given.

A **visit** is one date a work package comes round; a **job** is what would be raised: one for each
visit, and one each time a task in no package falls due. Nothing is made up for what can't be put on a
date (waiting for its trigger, or by use with no hours to go by): those are listed, with why.

**A year counts today's date once.** A forecast's twelve months end the day before today's date comes round,
so work done today and due every 12 months is in none of them, and monthly work done today is in eleven. A plan
says how often work is done in a year, so for a task with nothing due today the day a year on is counted too:
once for the yearly one, 12 times for the monthly one. One due today is counted today, and not again a year on.

**When a task is next due** has one answer, wherever a plan is shown: the task's own (``_task_view``),
which is its open work order's date when it has one. The forecast counts from the schedule, so its first
date can be a few days off that; it says how many times a year, and the dates after the next.

**The days a task is shown on** (``days``) are those two put together: when it's next due, then the
forecast's dates after that, each on the day it's held where the place has working days (working_days.py).
The plan's page and the calendar (work_calendar.py) both read them from here.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import NamedTuple

from dateutil.relativedelta import relativedelta

from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.measurements import _is_calendar, _on_event_only

MONTHS = 12


def _roots(m) -> dict:
    """{task id: the top package whose visits it's done on}, for active packages."""
    return {tid: entry["root"] for tid, entry in m._package_index().items() if entry["active"]}


def _by_use(task: dict) -> bool:
    """Whether a task has a limit by use, which needs the hours its position runs to be put on a date."""
    return any(unit and not _is_calendar(unit) for unit in (task.get("unit"), task.get("also_unit")))


def hours_each(task: dict) -> float | None:
    """The labour hours of doing a task once (a read of it, with its resources); None when none are entered."""
    from backend.maintenance.forecasting.tasks import _labour_hours

    return _labour_hours(task)


def visit_costs(m, tasks) -> float:
    """What the visits these tasks make cost besides the tasks, as the forecast counts it."""
    from backend.maintenance.forecasting.costs import visit_list

    return float(sum(cost for cost, _ in visit_list(m, list(tasks)).values()))


def _next_visit(m, package: dict) -> str | None:
    """When a top package's next visit is, as its own page says: its open work order's, else the next to come."""
    state = m._package_state(package)
    if state["open"]:
        return state["open"].get("due") or state["open"]["visit_on"]
    return m.package_day(package, state["next_visit"] or (m._package_upcoming(package) or [(None, None)])[0][0])


def _whose(node: dict) -> dict:
    """Who usually does a task or a package, as it's written on it, and how urgent it is: what its jobs take."""
    return {"people": node.get("usual_people") or [], "priority": node.get("priority")}


def _uses(task: dict) -> dict:
    """What doing a task takes from the stores: ``{parts: {part id: how many}, in_words: whether it names one that
    isn't in the catalogue}``. Nothing for a task that waits for its trigger: no visit is coming to count it for."""
    from backend.maintenance.part_needs import named_only, parts_of

    record = {} if _on_event_only(task) else task.get("resources") or {}
    return {"parts": parts_of(record), "in_words": bool(named_only(record))}


def _said(view: dict, task: dict) -> dict:
    """What every task of a year says of itself, on dates or not."""
    job = view["open_work_order"]
    return {"id": view["id"], "name": view["name"], "next": view["next_due"], "overdue": bool(view["overdue"]),
            "trade": view["trade"], "job": job and job["id"], **_whose(task), "uses": _uses(task),
            "labour": [(x.get("trade") or view["trade"], x["people"] * x["hours"]) for x in view["resources"]["labour"]]}


def year_of(m, ids, months: int = MONTHS, most: int | None = None) -> dict:
    """``{from, to, totals: {tasks, visits, jobs, labour_hours, cost, materials_cost, visit_cost}, tasks:
    {id: {id, name, position, next, overdue, trade, labour, people, priority, uses, job, days, dates, count, hours_each,
    cost_each, materials_each}}, undated: {id: the same without the forecast's figures}, packages: {id: {id, name, next,
    job, dates, people, priority}}, not_on_dates: [{task, position, reason}], no_cost, no_hours}`` for the positions,
    locations and items in ``ids``, from today. ``to`` is the last whole day; the day after it, a year on from today,
    counts for a task with nothing due today (the module's text says why). ``people``: who usually does it. ``next`` is when it's next due, as its own page says; ``dates`` are the
    forecast's; ``days`` the two together (above); ``job`` its open work order. Refused past ``most`` tasks
    (MAX_TASKS, unless given)."""
    from backend.maintenance import position_forecast as pf
    from backend.maintenance.forecasting.costs import _split_each
    from backend.maintenance.forecasting.windows import MAX_TASKS, horizon

    start, end = horizon(m.today(), "month", months)
    again = start + relativedelta(months=months)  # today's date, come round
    most = MAX_TASKS if most is None else most
    roots = _roots(m)
    held: dict[str, _Held] = {}
    tasks: dict[str, dict] = {}
    undated: dict[str, dict] = {}
    not_on_dates: list[dict] = []
    for nid in sorted(ids):
        node = m.s.node(m.org, nid)
        on_it = [] if node is None or node.get("retired") else m._tasks_on(nid)
        if not on_it:
            continue
        here = {"id": nid, "name": node.get("name", ""), "kind": node["label"].lower()}
        by_use = node["label"] == "Position" and any(_by_use(t) for t in on_it)
        hours = pf._hours_map(m, node, None, start, again + timedelta(days=1)) if by_use else None
        rows, skipped, _ = pf._task_rows(m, node, hours, start, again)
        not_on_dates += [{**s, "position": here} for s in skipped]
        if len(tasks) + len(rows) > most:
            raise Invalid(f"More than {most:,} tasks here: open a smaller part of it.")
        for lib, view, task, _basis, first, by_use in rows:
            due = lib.due(start, again, usage=hours["usage"] if hours else None)
            dates = [d.isoformat() for d in due.done]
            moments = [x.strftime("%Y-%m-%dT%H:%M") if x else None for x in (due.moments or ())] if by_use else []
            limits = list(due.limits) if by_use else []
            if first:
                dates.insert(0, max(date.fromisoformat(first), start).isoformat())
            if len(dates) > 1 and dates[0] == start.isoformat() and dates[-1] == again.isoformat():
                dates, moments, limits = dates[:-1], moments[:-1], limits[:-1]  # counted today
            held[task["id"]] = _Held(task, node, tuple(limits))
            tasks[task["id"]] = {
                **_said(view, task), "position": here, "dates": dates, "count": len(dates),
                "moments": moments if any(moments) else [], "hours_each": lib.duration, "cost_each": lib.cost,
                "materials_each": _split_each(view)[1]}
        for task in on_it:
            if task["id"] not in tasks:
                said = _said(m._task_view(task), task)
                undated[task["id"]] = {**said, "position": here, "days": [said["next"]] if said["next"] else []}
    packages: dict[str, dict] = {}
    for t in tasks.values():
        root = roots.get(t["id"])
        t["package_id"] = root["id"] if root else None
        if root:
            entry = packages.get(root["id"])
            if entry is None:
                job = m._package_state(root)["open"]
                entry = packages[root["id"]] = {"id": root["id"], "name": root["name"], "next": _next_visit(m, root),
                                                "job": job and job["id"], "dates": set(), **_whose(root)}
            entry["dates"].update(t["dates"])
        t["days"] = _days(m, t, root, packages.get(t["package_id"]), held[t["id"]])
    for entry in packages.values():
        entry["dates"] = sorted(entry["dates"])
    visit_cost = visit_costs(m, tasks.values())
    visits = sum(len(p["dates"]) for p in packages.values())
    alone = sum(t["count"] for t in tasks.values() if not t["package_id"])
    counted = [t for t in tasks.values() if t["count"]]
    return {
        "from": start.isoformat(), "to": end.isoformat(), "tasks": tasks, "undated": undated,
        "packages": packages, "not_on_dates": sorted(not_on_dates, key=lambda x: (x["position"]["name"], x["task"]["name"])),
        "totals": {
            "tasks": sum(t["count"] for t in tasks.values()), "visits": visits, "jobs": visits + alone,
            "labour_hours": round(sum((t["hours_each"] or 0.0) * t["count"] for t in tasks.values()), 2),
            "cost": round(sum((t["cost_each"] or 0.0) * t["count"] for t in tasks.values()) + visit_cost, 2),
            "materials_cost": round(sum(t["materials_each"] * t["count"] for t in tasks.values()), 2),
            "visit_cost": round(visit_cost, 2)},
        # How many of the tasks that fall due have no figure: a total is at least what it says.
        "no_cost": sum(1 for t in counted if t["cost_each"] is None),
        "no_hours": sum(1 for t in counted if t["hours_each"] is None)}


def _line(t: dict | None) -> dict | None:
    if t is None:
        return None
    if "dates" not in t:  # not on dates: it may still be owed on an open work order
        return {"next": t["next"], "count": None, "hours": None, "cost": None}
    return {"next": t["next"], "count": t["count"], "hours": None if t["hours_each"] is None else round(t["hours_each"] * t["count"], 2),
            "cost": None if t["cost_each"] is None else round(t["cost_each"] * t["count"], 2)}


class _Held(NamedTuple):
    """What the day a task is held goes by: itself, what it's on, and which limit set each of its dates
    (for a task by use; ``every`` its first limit, ``also`` its second)."""

    task: dict
    on: dict
    limits: tuple


def _days(m, t: dict, root: dict | None, package: dict | None, held: _Held) -> list[str]:
    """The days a task is shown on: when it's next due, then the forecast's after that, each on the day it's
    held (once, where two of its dates come to the same day). One that was already late when it went into its
    package is done on the package's next visit."""
    if t["next"] is None:
        first, later = None, t["dates"]
    else:
        first = max(t["next"], (package or {}).get("next") or "")
        later = [d for d in t["dates"][1:] if d > first]
    out = [first] if first else []
    if not m._calendars() or (held.task.get("rule") or {}).get("kind") == "shutdowns":
        return out + later
    limits = held.limits[-len(later):] if held.limits and later else ()
    for i, own in enumerate(later):
        if root:
            day = m.package_day(root, own)
        elif limits and not _is_calendar(held.task["unit" if limits[i] == "every" else "also_unit"]):
            day = own  # the day a meter is expected to reach a reading is an estimate: it never moves
        else:
            day = m.working_date(held.on, own, held.task)
        last = out[-1] if out else ""
        if day < own and (day <= last or day < m.today()):
            day = own  # brought forward to a day that's gone, or has the one before it: on its own date
        if day > last:
            out.append(day)
    return out


def before_after(before: dict, after: dict) -> dict:
    """Two years side by side: the totals of each, and every task and package whose dates, hours or cost
    differ (``before`` None: it's new; ``after`` None: it has gone). A task that doesn't fall on dates has
    no count. ``dates_move``: its dates in the year differ, which its next one alone may not show (that visit's
    job may be raised already). ``change`` {no_cost, no_hours}: how many of the tasks done more or less often have no
    figure, so that total's difference isn't what the change costs or saves."""
    was, now = ({**side["tasks"], **side["undated"]} for side in (before, after))
    rows = []
    for tid in {*was, *now}:
        a, b = was.get(tid), now.get(tid)
        if a and b and a.get("dates") == b.get("dates") and _line(a) == _line(b) and a["name"] == b["name"]:
            continue
        named = now[tid] if tid in now else was[tid]
        rows.append({"id": tid, "name": named["name"], "position": named["position"], "before": _line(a),
                     "after": _line(b), "dates_move": bool(a and b and a.get("dates") != b.get("dates"))})
    packs = []
    for pid in {*before["packages"], *after["packages"]}:
        a, b = before["packages"].get(pid), after["packages"].get(pid)
        if a and b and a["dates"] == b["dates"] and a["next"] == b["next"]:
            continue
        packs.append({"id": pid, "name": (b or a)["name"], **{
            side: {"next": p["next"], "count": len(p["dates"])} if p else None
            for side, p in (("before", a), ("after", b))}})
    def unknown(figure: str) -> int:
        """The rows whose times a year change and whose figure for them isn't known."""
        sides = [[(side or {}).get("count") or 0 for side in (r["before"], r["after"])] for r in rows]
        return sum(1 for r, (a, b) in zip(rows, sides) if a != b and any(
            n and side[figure] is None for n, side in ((a, r["before"]), (b, r["after"]))))

    keep = ("no_cost", "no_hours")
    return {"from": before["from"], "to": before["to"],
            "before": before["totals"] | {k: before[k] for k in keep},
            "after": after["totals"] | {k: after[k] for k in keep},
            "change": {"no_cost": unknown("cost"), "no_hours": unknown("hours")},
            "tasks": sorted(rows, key=lambda r: (r["position"]["name"].lower(), r["name"].lower(), r["id"])),
            "packages": sorted(packs, key=lambda r: (r["name"].lower(), r["id"])),
            "not_on_dates": after["not_on_dates"]}
