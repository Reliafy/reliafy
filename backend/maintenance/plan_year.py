"""What a year of a plan comes to: each task's dates, and the visits, jobs, labour hours and cost they
make, over any set of positions and places.

The dates and costs are the forecast's (forecasting/): the same rows a position's Cost forecast counts,
so a plan on one asset gives the same tasks, hours and planned cost as that asset's forecast with
failures left out. A plan may be on a place, or leave a part out, which a position's forecast can't, so
the rows are added up here over the ids given.

A **visit** is one date a work package comes round; a **job** is what would be raised: one for each
visit, and one each time a task in no package falls due. Nothing is made up for what can't be put on a
date (waiting for its trigger, or by use with no hours to go by): those are listed, with why.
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


def year_of(m, ids, months: int = MONTHS) -> dict:
    """``{from, to, totals: {tasks, visits, jobs, labour_hours, cost, materials_cost, visit_cost}, tasks:
    {id: {id, name, position, dates, count, hours_each, cost_each, materials_each}}, packages: {id: {id,
    name, dates}}, not_on_dates: [{task, position, reason}], no_cost, no_hours}`` for the positions and
    locations in ``ids``, from today."""
    from backend.maintenance import position_forecast as pf
    from backend.maintenance.forecasting.costs import _split_each
    from backend.maintenance.forecasting.windows import MAX_TASKS, horizon

    start, end = horizon(m.today(), "month", months)
    roots = _roots(m)
    tasks: dict[str, dict] = {}
    undated: list[dict] = []
    for nid in sorted(ids):
        node = m.s.node(m.org, nid)
        if node is None or node.get("retired") or not m._tasks_on(nid):
            continue
        here = {"id": nid, "name": node.get("name", ""), "kind": node["label"].lower()}
        hours = pf._hours_map(m, node, None, start, end + timedelta(days=1)) if node["label"] == "Position" else None
        rows, skipped, _ = pf._task_rows(m, node, hours, start, end)
        undated += [{**s, "position": here} for s in skipped]
        if len(tasks) + len(rows) > MAX_TASKS:
            raise Invalid(f"More than {MAX_TASKS:,} tasks here: open a smaller part of it.")
        for lib, view, task, _basis, first, by_use in rows:
            due = lib.due(start, end, usage=hours["usage"] if hours else None)
            dates = [d.isoformat() for d in due.done]
            moments = [x.strftime("%Y-%m-%dT%H:%M") if x else None for x in (due.moments or ())] if by_use else []
            if first:
                dates.insert(0, max(date.fromisoformat(first), start).isoformat())
            tasks[task["id"]] = {
                "id": task["id"], "name": task["name"], "position": here, "dates": dates, "count": len(dates),
                "moments": moments if any(moments) else [], "hours_each": lib.duration, "cost_each": lib.cost,
                "materials_each": _split_each(view)[1]}
    packages: dict[str, dict] = {}
    for t in tasks.values():
        root = roots.get(t["id"])
        t["package_id"] = root["id"] if root else None
        if root:
            entry = packages.setdefault(root["id"], {"id": root["id"], "name": root["name"], "dates": set()})
            entry["dates"].update(t["dates"])
    for entry in packages.values():
        entry["dates"] = sorted(entry["dates"])
    visit_cost = visit_costs(m, tasks.values())
    visits = sum(len(p["dates"]) for p in packages.values())
    alone = sum(t["count"] for t in tasks.values() if not t["package_id"])
    counted = [t for t in tasks.values() if t["count"]]
    return {
        "from": start.isoformat(), "to": end.isoformat(), "tasks": tasks, "packages": packages,
        "not_on_dates": sorted(undated, key=lambda x: (x["position"]["name"], x["task"]["name"])),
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
    each = {"next": t["dates"][0] if t["dates"] else None, "count": t["count"]}
    return {**each, "hours": None if t["hours_each"] is None else round(t["hours_each"] * t["count"], 2),
            "cost": None if t["cost_each"] is None else round(t["cost_each"] * t["count"], 2)}


def before_after(before: dict, after: dict) -> dict:
    """Two years side by side: the totals of each, and every task and package whose dates, hours or cost
    differ (``before`` None: it's new; ``after`` None: it has gone, or no longer falls on a date)."""
    rows = []
    for tid in {*before["tasks"], *after["tasks"]}:
        a, b = before["tasks"].get(tid), after["tasks"].get(tid)
        if a and b and a["dates"] == b["dates"] and _line(a) == _line(b) and a["name"] == b["name"]:
            continue
        named = b or a
        rows.append({"id": tid, "name": named["name"], "position": named["position"], "before": _line(a),
                     "after": _line(b)})
    packs = []
    for pid in {*before["packages"], *after["packages"]}:
        a, b = before["packages"].get(pid), after["packages"].get(pid)
        if a and b and a["dates"] == b["dates"]:
            continue
        packs.append({"id": pid, "name": (b or a)["name"], **{
            side: {"next": p["dates"][0] if p["dates"] else None, "count": len(p["dates"])} if p else None
            for side, p in (("before", a), ("after", b))}})
    keep = ("no_cost", "no_hours")
    return {"from": before["from"], "to": before["to"],
            "before": before["totals"] | {k: before[k] for k in keep},
            "after": after["totals"] | {k: after[k] for k in keep},
            "tasks": sorted(rows, key=lambda r: (r["position"]["name"].lower(), r["name"].lower(), r["id"])),
            "packages": sorted(packs, key=lambda r: (r["name"].lower(), r["id"])),
            "not_on_dates": after["not_on_dates"]}
