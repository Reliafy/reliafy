"""What a change to the plan does to jobs already raised.

A job keeps its own copy of what it's for: its lines, steps, instructions and trade. When a draft
(plan_drafts.py) is issued, a job **not started** takes the change: lines for tasks added to its visit,
lines changed, and lines taken off, with the reason; one left with nothing to do is cancelled. A job
**started** is left as it is, and says on it that the plan changed. The person issuing sees every job
first and may choose the other for any of them.

Started means somebody has begun: its status says so, a line is ticked or marked, or labour, a part, a
cost or an action is recorded on it. A line already answered is never changed or taken off, whatever is
chosen.

New event (older logs replay unchanged): ``work_order.plan_changed {id, on, by, reason, draft, left,
cancelled, added, removed, changed, fields}``. ``left`` true: nothing on the job moved, it only carries the
note; ``cancelled`` true: the same, and the work_order.cancelled after it ends the job with its lines as
they were. Taking a line off this way isn't "not done" (work_order.task_released): the task owes nothing.
"""

from __future__ import annotations

from backend.maintenance.checklist_answers import asks, with_asks
from backend.maintenance.store import GraphStore
from backend.maintenance.core.errors import work_management_on
from backend.maintenance.core.helpers import derived_title, shortened
from backend.maintenance.core.terms import OPEN_STATUSES

UPDATE, LEAVE = "update", "leave"
#: What a line says about its task, and the word for each when it changes.
_LINE_WORDS = {"name": "name", "instructions": "instructions", "checklist": "steps", "trade": "trade",
               "point_id": "reading", "position_id": "where it is", "location_id": "where it is",
               "package_id": "package"}


def _plan_changed(s: GraphStore, org: str, p: dict) -> None:
    from backend.maintenance.projectors.packages import _line_record, _package_lines

    wo = s.node(org, p["id"])
    note = {"on": p["on"], "by": p.get("by"), "by_name": p.get("by_name") or "",
            "reason": p.get("reason") or "", "draft": p.get("draft"),
            "left": bool(p.get("left")), "cancelled": bool(p.get("cancelled")),
            "added": [x["name"] for x in p.get("added") or []],
            "removed": [{"name": x["name"], "reason": x.get("reason") or ""} for x in p.get("removed") or []],
            "changed": [{"name": x["name"], "what": x.get("what") or []} for x in p.get("changed") or []]}
    changes: dict = {"plan_changes": [*(wo.get("plan_changes") or []), note]}
    if not p.get("left") and not p.get("cancelled"):
        gone = {x["task_id"] for x in p.get("removed") or []}
        new = {x["task_id"]: x["line"] for x in p.get("changed") or [] if x.get("line")}
        checklist, seen = [], set()
        for c in wo.get("checklist") or []:
            tid = c.get("task_id")
            if tid in gone:
                continue
            if tid in new:
                if tid not in seen:  # its line and steps, in its place, as the task has them now
                    seen.add(tid)
                    checklist += _package_lines(s, org, [new[tid]])
                continue
            checklist.append(dict(c))
        added = p.get("added") or []
        checklist += _package_lines(s, org, added)
        if wo.get("lines") is not None:
            changes["lines"] = [_line_record(new[x["task_id"]]) if x["task_id"] in new else x
                                for x in wo["lines"] if x["task_id"] not in gone] + [_line_record(x) for x in added]
        changes["checklist"] = checklist
        changes |= p.get("fields") or {}
        for tid in gone:
            s.delete_edge(org, "FOR", p["id"], tid)
        for x in added:
            s.put_edge(org, "FOR", p["id"], x["task_id"])
    s.patch_node(org, p["id"], changes)


PROJECTORS = {"work_order.plan_changed": _plan_changed}


def _answered(wo: dict) -> set[str]:
    """The tasks whose line on the job somebody has ticked or marked (a step of one counts)."""
    return {c["task_id"] for c in wo.get("checklist") or [] if c.get("task_id") and (c.get("done") or c.get("mark"))}


def _why_gone(copy, task_id: str, package: dict | None) -> str:
    task = copy.s.node(copy.org, task_id)
    if task is None or task.get("retired"):
        said = (task or {}).get("retired_reason")
        return f"No longer in the plan{': ' + said if said else ''}"
    return f"Taken out of {package['name']}" if package else "No longer in the plan"


def _package_job(live, copy, wo: dict, root: dict) -> dict:
    """A package's job: its lines against what the package would put on that visit after the change."""
    index_was, index_now = live._package_index(), copy._package_index()
    after = copy.s.node(copy.org, root["id"])
    done = _answered(wo)
    out: dict = {"added": [], "removed": [], "changed": [], "fields": {}}
    on_job = {x["task_id"] for x in wo.get("lines") or []}

    def in_root(index, tid):
        entry = index.get(tid)
        return entry is not None and entry["root"]["id"] == root["id"]

    for line in wo.get("lines") or []:
        tid = line["task_id"]
        if tid in done or not in_root(index_was, tid):
            continue  # answered, or the package let it go before this change: not this change's business
        if not in_root(index_now, tid) or (copy.s.node(copy.org, tid) or {"retired": True}).get("retired"):
            out["removed"].append({"task_id": tid, "name": line["name"], "reason": _why_gone(copy, tid, root)})
            continue
        was = live._package_line(live.s.node(live.org, tid), index_was[tid]["package"])
        now = copy._package_line(copy.s.node(copy.org, tid), index_now[tid]["package"])
        what = [_LINE_WORDS[k] for k in _LINE_WORDS if was.get(k) != now.get(k)]
        if asks(live.s.node(live.org, tid)) != asks(copy.s.node(copy.org, tid)):
            what.append(_LINE_WORDS["checklist"])  # the same words, asking for something else
        if what:
            out["changed"].append({"task_id": tid, "name": now["name"], "what": list(dict.fromkeys(what)), "line": now})
    if after is not None and not after.get("retired") and wo.get("visit_on"):
        tree = copy._package_tree(after, active_only=True)
        members = [m for p in tree for m in p.get("members") or [] if m["task_id"] in on_job]
        number = int(wo.get("visit_number") or 1)
        found = copy._visit_tasks(after, tree, wo["visit_on"], number,
                                  skip=on_job | copy._own_open(root["id"], set(index_now)), covered_by=members, owed=False)
        # New to the package, or in it and now due on this visit (every 2nd instead of every 3rd). One the visit was
        # for already isn't on the job because somebody left it off: this change doesn't put it back.
        before = {task["id"] for task, _, _ in live._visit_tasks(
            root, live._package_tree(root, active_only=True), wo["visit_on"], number, owed=False, with_covered=True)}
        out["added"] = [copy._package_line(task, pkg) for task, pkg, _ in found
                        if not in_root(index_was, task["id"]) or task["id"] not in before]
    if after is not None:
        if wo.get("title") == shortened(root["name"])[0] and after["name"] != root["name"]:
            out["fields"]["title"] = shortened(after["name"])[0]
        if (wo.get("trade") or "") == (root.get("trade") or "") != (after.get("trade") or ""):
            out["fields"]["trade"] = after.get("trade") or ""
    left = on_job - {x["task_id"] for x in out["removed"]}
    out["cancel"] = bool(out["removed"]) and not left and not out["added"]
    return out


def _task_job(live, copy, wo: dict, task: dict) -> dict:
    """A job raised for one task: its title, instructions, steps and trade against the task's."""
    out: dict = {"added": [], "removed": [], "changed": [], "fields": {}, "cancel": False}
    now = copy.s.node(copy.org, task["id"])
    if now is None or now.get("retired"):
        out["removed"] = [{"task_id": task["id"], "name": task["name"], "reason": _why_gone(copy, task["id"], None)}]
        out["cancel"] = True
        return out
    what = []
    # Each only where the job still says what the task said: words changed on the job itself stay.
    if now["name"] != task["name"] and wo.get("title") == derived_title(task["name"])[0]:
        out["fields"]["title"] = derived_title(now["name"])[0]
        what.append("name")
    if (now.get("instructions") or "") != (task.get("instructions") or "") \
            and (wo.get("instructions") or "") == (task.get("instructions") or ""):
        out["fields"]["instructions"] = now.get("instructions") or ""
        what.append("instructions")
    if (now.get("trade") or "") != (task.get("trade") or "") and (wo.get("trade") or "") == (task.get("trade") or ""):
        out["fields"]["trade"] = now.get("trade") or ""
        what.append("trade")
    steps_was, steps_now = list(task.get("checklist") or []), list(now.get("checklist") or [])
    own = [c for c in wo.get("checklist") or [] if not c.get("position_id")]
    if (steps_was != steps_now or asks(task) != asks(now)) and [c["text"] for c in own] == steps_was:
        out["fields"]["checklist"] = with_asks(now, [{"text": t, "done": False} for t in steps_now]) + [
            dict(c) for c in wo.get("checklist") or [] if c.get("position_id")]
        what.append("steps")
    if what:
        out["changed"] = [{"task_id": task["id"], "name": now["name"], "what": what}]
    return out


def jobs_touched(live, copy, touched, choices: dict | None = None) -> list[dict]:
    """Every open job the change would alter, in number order: ``[{id, number, title, status, due,
    assignee, started (why, or None), default, choice, added, removed, changed, cancel}]``, with
    ``_change``: what to write on it. ``touched``: the records the change writes to. ``choices``: {work
    order id: {choice, started}}, as the author left them; one made before the job was started no longer
    counts, so work begun since isn't changed under anybody."""
    if not work_management_on(live):
        return []
    touched, found = set(touched), []
    for wo in live.s.nodes(live.org, "WorkOrder"):
        if wo["status"] not in OPEN_STATUSES:
            continue
        after = copy.s.node(copy.org, wo["id"])
        if after is None or after["status"] not in OPEN_STATUSES:
            continue  # the draft itself closes or cancels it
        roots = live.s.out(live.org, wo["id"], "RAISED_FROM")
        tasks = live.s.out(live.org, wo["id"], "FOR")
        if roots:
            tree = {p["id"] for m in (live, copy) for p in m._package_tree(m.s.node(m.org, roots[0]["id"]))}
            if not touched & (tree | {t["id"] for t in tasks}):
                continue
            change = _package_job(live, copy, wo, roots[0])
        elif tasks and tasks[0]["id"] in touched:
            change = _task_job(live, copy, wo, tasks[0])
        else:
            continue
        if not any(change.values()):
            continue
        started = live._job_started(wo)  # job_lines.py: why, in words, or None
        default = LEAVE if started else UPDATE
        chosen = (choices or {}).get(wo["id"]) or {}
        stands = chosen.get("choice") in (UPDATE, LEAVE) and bool(chosen.get("started")) == bool(started)
        found.append({
            "id": wo["id"], "number": wo["number"], "title": wo["title"], "status": wo["status"], "due": wo.get("due"),
            "assignee": wo.get("assignee") or "", "started": started, "default": default,
            "choice": chosen["choice"] if stands else default,
            "added": [{"task_id": x["task_id"], "name": x["name"]} for x in change["added"]],
            "removed": change["removed"],
            "changed": [{k: x[k] for k in ("task_id", "name", "what")} for x in change["changed"]],
            "renamed": change["fields"].get("title"), "cancel": change["cancel"], "_change": change})
    return sorted(found, key=lambda j: j["number"])


def shown(jobs: list[dict]) -> list[dict]:
    return [{k: v for k, v in j.items() if k != "_change"} for j in jobs]


def write(m, jobs: list[dict], draft: dict) -> None:
    """Put each job's choice on it (on the copy a draft is about to be written from)."""
    reason = f"Plan changed: {draft['title']}"
    for j in jobs:
        change, left = j["_change"], j["choice"] == LEAVE
        cancel = change["cancel"] and not left
        m._emit("work_order.plan_changed", {
            "id": j["id"], "on": m.today(), **m._signed_by(), "reason": draft.get("reason") or "",
            "draft": {"id": draft["id"], "number": draft["number"], "title": draft["title"]}, "left": left,
            "cancelled": cancel,
            "added": change["added"], "removed": change["removed"], "changed": change["changed"],
            "fields": change["fields"]})
        if cancel:
            m._emit("work_order.cancelled", {"id": j["id"], "on": m.today(), "reason": reason})
