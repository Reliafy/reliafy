"""What's overdue today, whatever the period: the one count of late work that Home, Orders and Assets show
(``TaskOps.late_counts``), each with how long it has been late.

Open work orders that are late, however they were raised, and tasks overdue with no work order open for them
yet. A package's visit is late once its window has passed, as its package has it now; its age counts the days
since, not those it was paused or out of season.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date

from backend.maintenance.core.measurements import _on_event_only
from backend.maintenance.core.terms import OPEN_STATUSES
from backend.maintenance.performance.facts import Facts
from backend.maintenance.performance.visits import Row

#: The age bands: (key, up to so many days).
BANDS: tuple[tuple[str, int | None], ...] = (("to_7", 7), ("to_30", 30), ("to_90", 90), ("over_90", None))


def band(days: int) -> str:
    return next(key for key, most in BANDS if most is None or days <= most)


def _days(a: str, b: str) -> int:
    return max(0, (date.fromisoformat(b[:10]) - date.fromisoformat(a[:10])).days)


def overdue(f: Facts) -> Iterator[Row]:
    """Each late job, and each task overdue with no job: {task, job, due, days, at, group}."""
    m, today = f.m, f.today
    for w in f.jobs:
        if w["status"] in OPEN_STATUSES and m._wo_overdue(w):
            yield {"job": w, "task": None, "due": w["due"], "days": _job_days(f, w), "at": w["at"], "group": w["group"]}
    index = m._package_index()
    for task in f.tasks.values():
        on = f.r.one(task["id"], "ON")
        if task.get("retired") or task["id"] in f.open_for or not on or _on_event_only(task):
            continue
        at = f.belongs(on, today)
        group = f.group(at)
        if group is None or f.retired(on) or f.out_today(on):
            continue
        found = _task_late(f, task, index.get(task["id"]))
        if found:
            yield {"job": None, "task": task, "due": found[0], "days": found[1], "at": at, "group": group}


def _job_days(f: Facts, w: dict) -> int:
    m = f.m
    root = f.packages.get(w["package_id"] or "")
    if root and w.get("visit_on") and w["due"] == m.visit_due(w):
        return m.visit_lateness(root, w, m._tolerance_days(root), f.today)["days_late"]
    visit = w.get("visit") or {}
    return _days(max(w["due"], visit["original_due"]) if visit.get("moved") == "non_working" else w["due"], f.today)


def _task_late(f: Facts, task: dict, entry: dict | None) -> tuple[str, int] | None:
    """When a task with no job open was due, and how many days it has been late; None when it isn't late."""
    due, late, days = task_now(f, task, entry)
    return (due, days) if late and due else None


def task_now(f: Facts, task: dict, entry: dict | None) -> tuple[str | None, bool, int]:
    """When a task is next due, whether it's late, and by how many days. The same answer as the task's own page
    (``_task_view``), without what else that reads, but for one on something out of service (``Facts.out_today``)."""
    m, today, by_event = f.m, f.today, _on_event_only(task)
    due, late, days = None, False, None
    entry = None if by_event else entry
    package = m._package_due(task, entry) if entry else {}
    if "next_due" in package:
        due, late = package["next_due"], package["overdue"]
        days = (package["package"].get("owed_visit") or {}).get("days_late")
    elif not by_event:
        due = f.task_due(task)
        late = bool(due and due < today)
    job = min(f.open_for.get(task["id"]) or (), key=lambda w: (w.get("due") or "9999-12-31", w["number"]), default=None)
    if job and job.get("due"):  # owed on its job: due, and late, as that is
        due, late = job["due"], m._wo_overdue(job)
        days = _job_days(f, {**job, "package_id": f.r.one(job["id"], "RAISED_FROM")}) if late else None
    carried = m._carried_overdue(task) if entry and entry["active"] else None
    if carried:
        due, late, days = min(due or carried["due"], carried["due"]), True, None
    due, late, left = m._with_left_off(task, entry, due, late)
    if not late or not due:
        return due, False, 0
    if left and left["late"]:
        days = max(days or 0, left["days_late"])
    return due, True, _days(due, today) if days is None else days
