"""What a year of a plan comes to: each task's dates, and the visits, jobs, labour hours and cost they
make, over any set of positions and places.

The dates and costs are the forecast's (forecasting/): the same rows a position's Cost forecast counts,
so a plan on one asset gives the same tasks, hours and planned cost as that asset's forecast with
failures left out. A plan may be on a place, or leave a part out, which a position's forecast can't, so
the rows are added up here over the ids given.

A **visit** is one date a work package comes round; a **job** is what would be raised: one for each
visit, and one each time a task in no package falls due. Nothing is made up for what can't be put on a
date (waiting for its trigger, or by use with no hours to go by): those are listed, with why.

**When a task is next due** has one answer, wherever a plan is shown: the task's own (``_task_view``),
which is its open work order's date when it has one. The forecast counts from the schedule, so its first
date can be a few days off that; it says how many times a year, and the dates after the next.
"""

from __future__ import annotations

from datetime import date, timedelta

from backend.maintenance.core.errors import Invalid

MONTHS = 12


def _roots(m) -> dict:
    """{task id: the top package whose visits it's done on}, for active packages."""
    return {tid: entry["root"] for tid, entry in m._package_index().items() if entry["active"]}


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
    return state["next_visit"] or (m._package_upcoming(package) or [(None, None)])[0][0]


def year_of(m, ids, months: int = MONTHS) -> dict:
    """``{from, to, totals: {tasks, visits, jobs, labour_hours, cost, materials_cost, visit_cost}, tasks:
    {id: {id, name, position, next, overdue, dates, count, hours_each, cost_each, materials_each}}, undated:
    {id: {id, name, position, next, overdue}}, packages: {id: {id, name, next, dates}}, not_on_dates: [{task,
    position, reason}], no_cost, no_hours}`` for the positions and locations in ``ids``, from today. ``next``
    is when it's next due, as its own page says; ``dates`` are the forecast's."""
    from backend.maintenance import position_forecast as pf
    from backend.maintenance.forecasting.costs import _split_each
    from backend.maintenance.forecasting.windows import MAX_TASKS, horizon

    start, end = horizon(m.today(), "month", months)
    roots = _roots(m)
    tasks: dict[str, dict] = {}
    undated: dict[str, dict] = {}
    not_on_dates: list[dict] = []
    for nid in sorted(ids):
        node = m.s.node(m.org, nid)
        on_it = [] if node is None or node.get("retired") else m._tasks_on(nid)
        if not on_it:
            continue
        here = {"id": nid, "name": node.get("name", ""), "kind": node["label"].lower()}
        hours = pf._hours_map(m, node, None, start, end + timedelta(days=1)) if node["label"] == "Position" else None
        rows, skipped, _ = pf._task_rows(m, node, hours, start, end)
        not_on_dates += [{**s, "position": here} for s in skipped]
        if len(tasks) + len(rows) > MAX_TASKS:
            raise Invalid(f"More than {MAX_TASKS:,} tasks here: open a smaller part of it.")
        for lib, view, task, _basis, first, by_use in rows:
            due = lib.due(start, end, usage=hours["usage"] if hours else None)
            dates = [d.isoformat() for d in due.done]
            moments = [x.strftime("%Y-%m-%dT%H:%M") if x else None for x in (due.moments or ())] if by_use else []
            if first:
                dates.insert(0, max(date.fromisoformat(first), start).isoformat())
            tasks[task["id"]] = {
                "id": task["id"], "name": task["name"], "position": here, "next": view["next_due"],
                "overdue": bool(view["overdue"]), "dates": dates, "count": len(dates),
                "moments": moments if any(moments) else [], "hours_each": lib.duration, "cost_each": lib.cost,
                "materials_each": _split_each(view)[1]}
        for task in on_it:
            if task["id"] not in tasks:
                view = m._task_view(task)
                undated[task["id"]] = {"id": task["id"], "name": task["name"], "position": here,
                                       "next": view["next_due"], "overdue": bool(view["overdue"])}
    packages: dict[str, dict] = {}
    for t in tasks.values():
        root = roots.get(t["id"])
        t["package_id"] = root["id"] if root else None
        if root:
            entry = packages.get(root["id"])
            if entry is None:
                entry = packages[root["id"]] = {"id": root["id"], "name": root["name"],
                                                "next": _next_visit(m, root), "dates": set()}
            entry["dates"].update(t["dates"])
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


def coming(t: dict, package: dict | None = None) -> list[str]:
    """The dates a task is shown on: when it's next due, then the forecast's after that. One that was
    already late when it went into its package is done on the package's next visit."""
    if t["next"] is None:
        return t.get("dates") or []
    first = max(t["next"], (package or {}).get("next") or "")
    return [first, *(d for d in (t.get("dates") or [])[1:] if d > first)]


def before_after(before: dict, after: dict) -> dict:
    """Two years side by side: the totals of each, and every task and package whose dates, hours or cost
    differ (``before`` None: it's new; ``after`` None: it has gone). A task that doesn't fall on dates has
    no count."""
    was, now = ({**side["tasks"], **side["undated"]} for side in (before, after))
    rows = []
    for tid in {*was, *now}:
        a, b = was.get(tid), now.get(tid)
        if a and b and a.get("dates") == b.get("dates") and _line(a) == _line(b) and a["name"] == b["name"]:
            continue
        named = now[tid] if tid in now else was[tid]
        rows.append({"id": tid, "name": named["name"], "position": named["position"], "before": _line(a),
                     "after": _line(b)})
    packs = []
    for pid in {*before["packages"], *after["packages"]}:
        a, b = before["packages"].get(pid), after["packages"].get(pid)
        if a and b and a["dates"] == b["dates"] and a["next"] == b["next"]:
            continue
        packs.append({"id": pid, "name": (b or a)["name"], **{
            side: {"next": p["next"], "count": len(p["dates"])} if p else None
            for side, p in (("before", a), ("after", b))}})
    keep = ("no_cost", "no_hours")
    return {"from": before["from"], "to": before["to"],
            "before": before["totals"] | {k: before[k] for k in keep},
            "after": after["totals"] | {k: after[k] for k in keep},
            "tasks": sorted(rows, key=lambda r: (r["position"]["name"].lower(), r["name"].lower(), r["id"])),
            "packages": sorted(packs, key=lambda r: (r["name"].lower(), r["id"])),
            "not_on_dates": after["not_on_dates"]}
