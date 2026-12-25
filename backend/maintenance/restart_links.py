"""Restarts: one thing done makes other tasks and packages count again from that day (Dec 2026).

Four things restart a schedule:

* **A task is done**, and it lists what finishing it restarts: tasks, work packages, or everything on
  its asset. "Overhaul engine" restarts "Inspect engine": an inspection every 6 months, due 23 Jun,
  is due 1 Oct after an overhaul done on 1 Apr. Only when it was really done: one marked not done, or
  done and found a problem, restarts nothing unless its links say so.
* **A component is replaced**: tasks on it and on the parts inside it that are set to restart
  (``on_replace``, restart.py). A task on its own does that when it's read, from the fitting; one in a
  work package is recorded here, so its package leaves it off the visits that come too soon
  (restart_visits.py).
* **An unplanned job did it** ("This also did"): the planned task is recorded as done by that job.
* **By hand**: a task, a package or everything on a position and inside it, from a day or a reading,
  a package at a step of its rhythm, with a reason.

A task required by law (its ``source`` is statutory) isn't pushed later by work that didn't do it:
"everything" leaves it out, and a whole package with one in it. Restarting it on purpose, by name, is
allowed and says what it means. A new item comes with its own certificate, so a replacement restarts
it like any other.

One step only: a restart never sets off another. A restarted task isn't recorded as done, so its last
done stays as it was and its history says what restarted it. Its open job (or its line on one) can be
cancelled at the same time, with the restart as the reason. What will move is shown first by running
the same thing on a throwaway copy of the workspace (:meth:`RestartLinkOps.close_preview`,
``restart_schedule(dry_run=True)``).

New events (older logs replay unchanged; no projection changes shape):

* ``restart.links_set {id, links: [{kind: task|package, id}], everything, on_problem, on_not_done,
  on}``: what finishing a task restarts (the whole setting; no links and not everything clears it);
* ``schedule.restarted {kind: task|package, id, from, reading?, read_by?, step?, reason, cause, on, by,
  choice?, package_id?, packages?, after_number?}``: a task (``package_id``: the package it was in; ``choice``:
  what to do when no visit fits), or a top package (``packages``: the start date each of it and its
  layers takes). ``cause``: {kind: task|replacement|by_hand, work_order_id?, number?, title?, task_id?,
  task_name?, position_id?, position_name?}. ``read_by``: the counter the reading was read from (or the
  item whose use it is), when nobody typed it: the restart follows that counter when it's put right;
* ``task.credited {id, work_order_id, on, reading?, read_by?, by, cause, package_id?, choice?}``: a planned task
  recorded as done by a job that wasn't raised for it.

A task's line taken off an open visit is job_lines.py's ``work_order.line_taken_off``.

The projectors read only the payload and write through the store.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from backend.maintenance.restart_visits import CHOICES
from backend.maintenance.store import GraphStore

#: Links one task holds, and planned tasks offered under "This also did".
MAX_LINKS = 100
MAX_ALSO_DID = 200
HISTORY = 50


# ---- projectors ---------------------------------------------------------------------------

def _links_set(s: GraphStore, org: str, p: dict) -> None:
    links = [dict(x) for x in p.get("links") or []]
    s.patch_node(org, p["id"], {"restarts_on_done": {
        "links": links, "everything": bool(p.get("everything")), "on_problem": bool(p.get("on_problem")),
        "on_not_done": bool(p.get("on_not_done"))} if links or p.get("everything") else None})


def _mark(p: dict) -> dict:
    return {k: p[k] for k in ("from", "reading", "read_by", "step", "reason", "cause", "on", "by", "choice", "package_id",
                              "after_number") if p.get(k) is not None}


def mark_key(node: dict) -> dict | None:
    """What tells a task's restart (or a package's) from any other, for what's kept beside its dates: a
    visit put off (visit_moves.py), the plan's dates as they were chosen (plan_dates.py). None: it has none.
    A reading read from a counter isn't part of it: it follows a correction, and it's the same restart."""
    mark = node.get("restart")
    keys = ("from", "step", "on", "after_number") if mark and mark.get("read_by") else \
        ("from", "reading", "step", "on", "after_number")
    return {k: mark[k] for k in keys if mark.get(k) is not None} if mark else None


def _kept(node: dict, key: str, entry: dict) -> list:
    return (list(node.get(key) or []) + [entry])[-HISTORY:]


def _on_job(s: GraphStore, org: str, p: dict, key: str, entry: dict) -> None:
    """The job that did it lists what it restarted (or was credited with)."""
    wo = s.node(org, (p.get("cause") or {}).get("work_order_id") or p.get("work_order_id") or "")
    if wo is not None:
        s.patch_node(org, wo["id"], {key: list(wo.get(key) or []) + [entry]})


def _task_counts_from(s: GraphStore, org: str, task: dict, mark: dict) -> None:
    """A task counts from a restart: whatever it was owed or set to fall due before then goes."""
    s.patch_node(org, task["id"], {"restart": mark} | {
        k: None for k in ("first_due", "rescheduled_on", "owed_from", "carried_overdue") if task.get(k)})


def _schedule_restarted(s: GraphStore, org: str, p: dict) -> None:
    node = s.node(org, p["id"])
    if node is None:
        return
    mark = _mark(p)
    s.patch_node(org, p["id"], {"restarts": _kept(node, "restarts", mark)})
    if p["kind"] == "task":
        _task_counts_from(s, org, node, mark)
    else:
        for x in p.get("packages") or []:
            s.patch_node(org, x["id"], {"anchor": x["anchor"], "restart": {
                "from": p["from"], "reading": p.get("reading"), "step": int(p.get("step") or 1), "anchor": x["anchor"],
                "first_visit": x.get("first_visit"), "after_number": p.get("after_number"),
                **({"read_by": p["read_by"]} if p.get("read_by") else {})}}
                | ({"hours": dict(x["hours"])} if x.get("hours") else {}))
    _on_job(s, org, p, "restarted", {"kind": p["kind"], "id": p["id"]})


def _task_credited(s: GraphStore, org: str, p: dict) -> None:
    from backend.maintenance.core.measurements import _renew_task

    task = s.node(org, p["id"])
    _renew_task(s, org, task, p["on"], p.get("reading"))
    entry = {"on": p["on"], "by": p.get("by"), "cause": p.get("cause"),
             **({"reading": p["reading"]} if p.get("reading") is not None else {})}
    s.patch_node(org, p["id"], {"credits": _kept(task, "credits", entry)})
    if p.get("package_id"):
        # In a work package: it counts from this job, so a visit that comes too soon leaves it off.
        _task_counts_from(s, org, s.node(org, p["id"]), _mark({**p, "from": p["on"]}))
    s.put_edge(org, "CREDITED", p["work_order_id"], p["id"])
    _on_job(s, org, p, "credited", {"kind": "task", "id": p["id"]})


def counted_from(task: dict, counted: dict) -> dict:
    """``counted`` (the task as its last doing, or a new item, has it), counted from its restart when
    that's later."""
    mark = task.get("restart")
    if not mark or (counted.get("last_done") or "") > mark["from"]:
        return counted
    out = {**counted, "last_done": mark["from"], "last_done_reading": mark.get("reading"),
           "restarted_on": mark["from"], "last_done_reading_estimated": False}
    if out.get("first_due"):
        # Set after the restart (which cleared any set before): it stands until the task is done.
        out["rescheduled_on"] = "9999-12-31"
    return out


PROJECTORS = {"restart.links_set": _links_set, "schedule.restarted": _schedule_restarted,
              "task.credited": _task_credited}


# ---- words --------------------------------------------------------------------------------

def _day_words(day: str) -> str:
    from backend.maintenance.core.measurements import _short_day

    return _short_day(day[:10])


def job_words(cause: dict) -> str:
    """The job a restart came from: "job 41, Overhaul engine"."""
    return f"job {cause['number']}, {cause['title']}" if cause.get("number") else ""


def cause_words(cause: dict | None, reason: str = "") -> str:
    """What restarted something, in a few words, to follow "Restarted 1 Apr 2027"."""
    cause = cause or {}
    job = job_words(cause)
    if cause.get("kind") == "replacement":
        where = cause.get("position_name") or "the item"
        return f"when {where} was replaced" + (f" on {job}" if job else "")
    if cause.get("kind") == "covered":  # by a bigger package's visit (visits_meet_work.py)
        return f"by {job or 'another package'}, which covered its visit due {_day_words(cause['original_due'])}"
    if cause.get("kind") == "joined":
        return f"when it was done with {cause.get('title') or 'another package'}"
    if cause.get("kind") == "task":
        return f"by {job}" if job else f"by {cause.get('task_name') or 'another task'}"
    return f"by hand: {reason}" if reason else "by hand"


def _law_words(kind: str, names: list[str], kept: bool) -> str:
    """What's said beside a task required by law, or a package with some in it (``names``): why
    "everything" leaves it as it is (``kept``), or what restarting it doesn't do."""
    if kind == "task":
        return ("Required by law: it keeps its dates until it's done." if kept
                else "Required by law. A restart doesn't record it as done.")
    one = len(names) == 1
    some = names if len(names) < 4 else [*names[:2], f"{len(names) - 2} more"]
    listed = some[0] if one else f"{', '.join(some[:-1])} and {some[-1]}"
    has = f"It has {'a task' if one else 'tasks'} required by law, {listed}"
    return (f"{has}: it keeps its dates until {'that is' if one else 'they are'} done." if kept
            else f"{has}. A restart doesn't record {'it' if one else 'them'} as done.")


def _unique(rows: list[dict]) -> list[dict]:
    seen, out = set(), []
    for r in rows:
        if r["id"] not in seen:
            seen.add(r["id"])
            out.append(r)
    return out


class RestartLinkOps:
    """Links, restarts, "This also did" and their previews (methods added to ``Maintenance``)."""

    if TYPE_CHECKING:
        def __getattr__(self, name: str) -> Any: ...  # the rest of Maintenance

    # ---- what a task counts from (restart.py and _task_view call these) ------------------------

    def _from_restart(self, task: dict, counted: dict) -> dict:
        """:func:`counted_from`, as the task's own reads ask for it."""
        return counted_from(task, counted)

    def _restart_view(self, task: dict, entry: dict | None) -> dict | None:
        """What a task's dates count from, when that's a restart: {from, reading, words, cause,
        reason, by, visits?}. ``visits``, in a package: its limit, the visit that does it (or its own
        job), the visits it's left off, and whether someone needs to choose."""
        mark = task.get("restart")
        if not mark or task.get("retired"):
            return None
        cause = self._cause_shown(mark)
        out = {"from": mark["from"], "reading": mark.get("reading"), "cause": cause,
               "reason": mark.get("reason", ""), "by": mark.get("by"),
               "words": f"Counted from {_day_words(mark['from'])}, restarted "
                        f"{cause_words(cause, mark.get('reason', ''))}"}
        done = task.get("last_done") or ""
        if (cause or {}).get("kind") == "also_did":
            out["words"] = f"Counted from {_day_words(mark['from'])}, done with {job_words(cause or {}) or 'other work'}"
        if not entry:
            return None if done > mark["from"] else out
        clock = self._own_clock(task, entry) if entry["active"] else None
        if clock is None or "phase" in clock:
            return None
        if clock["from"] != mark["from"]:
            out |= {"from": clock["from"], "words": f"Counted from {_day_words(clock['from'])}, when it was done "
                                                    "on a job of its own"}
        return {**out, "visits": self._visits_view(clock, entry)}

    def _cause_shown(self, entry: dict) -> dict | None:
        """What a restart, or a job that did a task as well, came from, as the workspace shows it: with no
        work order in it while they're turned off."""
        from backend.maintenance.core.errors import work_management_on

        cause = entry.get("cause")
        if not cause or work_management_on(self):
            return cause
        return {k: v for k, v in cause.items() if k not in ("work_order_id", "number", "title")}

    def _visits_view(self, clock: dict, entry: dict) -> dict:
        """How a restarted packaged task goes on its package's visits, with it in words."""
        root, pkg = entry["root"], entry["package"]
        visit = clock["visit"]
        until = (visit or {}).get("on") or clock["limit"]
        left_off = []
        if until:
            for v in self._visits_from(root, pkg, max(clock["from"], self._day_before(self.today())), until):
                if v["on"] >= until and (visit or v["on"] > until):
                    break
                left_off.append(v["on"])
        words = []

        def at(v):
            return f"the {_day_words(v['on'])} visit" if v["on"] else f"the {v['hours']:,.10g} h visit"
        limit = _day_words(clock["limit"]) if clock["limit"] else f"{clock['limit_reading']:,.10g} h"
        if left_off:
            words.append(f"Left off {_day_words(left_off[0])}" + (
                f" and {len(left_off) - 1} more visit{'s' if len(left_off) > 2 else ''}" if len(left_off) > 1 else "")
                + ".")
        if visit:
            late = visit["on"] and clock["limit"] and visit["on"] > clock["limit"]
            words.append(f"Goes on {at(visit)}" + (
                f", {clock['days_late']} day{'s' if clock['days_late'] != 1 else ''} after its limit, {limit}." if late
                else f", before its limit, {limit}." if visit["on"] != clock["limit"] else "."))
        else:
            words.append(f"No visit fits its limit, {limit}: it gets a job of its own then.")
        return {k: clock[k] for k in ("limit", "limit_reading", "own_job", "needs_choice", "choice", "before", "after",
                                      "days_late", "window")} | {
            "visit": visit, "left_off": left_off, "package": {"id": root["id"], "name": root["name"]},
            "words": " ".join(words)}

    @staticmethod
    def _day_before(day: str) -> str:
        from datetime import date, timedelta

        return (date.fromisoformat(day) - timedelta(days=1)).isoformat()

    # ---- links on a task --------------------------------------------------------------------

    def _links_view(self, task: dict) -> dict | None:
        """What finishing a task restarts, named: {links: [{kind, id, name, subject}], everything,
        asset, on_problem, on_not_done, words}; None when nothing."""
        setting = task.get("restarts_on_done")
        if not setting:
            return None
        links = []
        for x in setting["links"]:
            node = self.s.node(self.org, x["id"])
            if node is None or node.get("retired"):
                continue
            on = self._package_subject(node) if x["kind"] == "package" else next(
                iter(self.s.out(self.org, node["id"], "ON")), None)
            links.append({"kind": x["kind"], "id": node["id"], "name": node["name"], "subject": self._subject_brief(on),
                          **self._law_note(x["kind"], node)})
        top = self._links_asset(task)
        words = (f"everything on {top['name'] if top else 'its asset'}" if setting["everything"]
                 else ", ".join(x["name"] for x in links))
        return {"links": links, "everything": setting["everything"], "asset": top and {"id": top["id"], "name": top["name"]},
                "on_problem": setting["on_problem"], "on_not_done": setting["on_not_done"],
                "words": f"Finishing it restarts {words}" if words else ""}

    def _links_asset(self, task: dict) -> dict | None:
        """The top position of the asset a task is on (an item's: where the item is fitted now)."""
        subject = next(iter(self.s.out(self.org, task["id"], "ON")), None)
        pid = subject and self._work_position(subject)
        return self.s.node(self.org, self._asset_top(pid)) if pid else None

    def set_restart_links(self, task_id: str, links=None, everything=None, on_problem=None, on_not_done=None) -> dict:
        """What finishing a task restarts: links [{kind: task|package, id}], or everything on its
        asset. It counts only when the task was really done; on_problem and on_not_done make a
        problem found, or a line marked not done, restart them too. A setting left out keeps what's
        stored; links [] with everything false clears it."""
        from backend.maintenance.core.helpers import _dicts
        from backend.maintenance.service import Invalid

        task = self._get(task_id, "Task")
        if task.get("retired"):
            raise Invalid("That task has been retired.")
        now = task.get("restarts_on_done") or {"links": [], "everything": False, "on_problem": False, "on_not_done": False}
        want = {"links": now["links"] if links is None else [], "everything": now["everything"] if everything is None
                else bool(everything), "on_problem": now["on_problem"] if on_problem is None else bool(on_problem),
                "on_not_done": now["on_not_done"] if on_not_done is None else bool(on_not_done)}
        own = self._package_index().get(task["id"])
        for x in _dicts(links or [], "links"):
            kind, ref = x.get("kind"), str(x.get("id") or "")
            if kind not in ("task", "package") or not ref:
                raise Invalid("Each link is {kind: task or package, id}.")
            node = self.s.node(self.org, ref, "Task" if kind == "task" else "WorkPackage")
            if node is None:
                raise Invalid(f"There's no {'task' if kind == 'task' else 'work package'} with id {ref} in this workspace.")
            if node.get("retired"):
                raise Invalid(f"{node['name']} has been retired: restore it first.")
            if ref == task["id"]:
                raise Invalid(f"{task['name']} counts from when it's done already: list the other tasks it restarts.")
            if kind == "package":
                root = self._package_chain(node)[-1]
                if root["id"] != node["id"]:
                    raise Invalid(f"{node['name']} visits on {root['name']}'s dates: list {root['name']} instead.")
                if own and own["root"]["id"] == root["id"]:
                    raise Invalid(f"{task['name']} is done on {root['name']}'s own visits, so finishing it can't restart "
                                  "them. List the tasks and the other packages it restarts.")
            want["links"].append({"kind": kind, "id": node["id"]})
        want["links"] = _unique(want["links"])
        if len(want["links"]) > MAX_LINKS:
            raise Invalid(f"A task restarts at most {MAX_LINKS} others: tick everything on the asset instead.")
        if want["everything"] and self._links_asset(task) is None:
            raise Invalid(f"{task['name']} isn't on a position, so there's no asset to restart: list the tasks and "
                          "packages it restarts.")
        if want["everything"]:
            want["links"] = []
        blank = not want["links"] and not want["everything"]
        if want != now and not (blank and not task.get("restarts_on_done")):
            self._emit("restart.links_set", {"id": task["id"], **want, "on": self.today()})
        return self.task_restarts(task["id"])

    def _copy_restart_links(self, copies: dict[str, str]) -> None:
        """The tasks of a copied branch (or of an item built from its design; ``copies``: {task id: its
        copy's}) restart the copies of what theirs do. A task outside the branch, or a package (never
        copied), is left out."""
        for old, new in copies.items():
            setting = (self.s.node(self.org, old, "Task") or {}).get("restarts_on_done") or {}
            links = [{"kind": "task", "id": copies[x["id"]]} for x in setting.get("links") or []
                     if x["kind"] == "task" and x["id"] in copies]
            if links or setting.get("everything"):
                self._emit("restart.links_set", {**setting, "id": new, "links": links, "on": self.today()})

    def task_restarts(self, task_id: str) -> dict:
        """A task's restarts for its page: what finishing it restarts, what could be listed (the live
        tasks and top packages on its asset; ``note`` on one required by law), what its dates count from
        now, and its history (newest first: restarted, or done with another job)."""
        task = self._get(task_id, "Task")
        entry = self._package_index().get(task["id"])
        top = self._links_asset(task)
        tasks, packages = [], []
        if top:
            inside = self._live_inside(top["id"])
            for t in self._planned_tasks(inside):
                if t["id"] != task["id"]:
                    on = next(iter(self.s.out(self.org, t["id"], "ON")))
                    tasks.append({"id": t["id"], "name": t["name"], "subject": self._subject_brief(on),
                                  **self._law_note("task", t)})
            for pkg in self._top_packages():
                on = self._package_subject(pkg)
                if on and on["id"] in inside and not (entry and entry["root"]["id"] == pkg["id"]):
                    packages.append({"id": pkg["id"], "name": pkg["name"], "subject": self._subject_brief(on),
                                     "cadence": self._cadence_text(pkg), **self._law_note("package", pkg)})
        links = self._links_view(task)
        return {"task": {"id": task["id"], "name": task["name"], "packaged": bool(entry),
                         "in_design": any(x["id"] in self._design_ids() for x in self.s.out(self.org, task["id"], "ON"))},
                "links": (links or {}).get("links", []), "everything": bool(links and links["everything"]),
                "on_problem": bool(links and links["on_problem"]), "on_not_done": bool(links and links["on_not_done"]),
                "words": (links or {}).get("words", ""), "asset": top and {"id": top["id"], "name": top["name"]},
                "candidates": {"tasks": sorted(tasks, key=lambda x: (x["name"].lower(), x["id"])),
                               "packages": sorted(packages, key=lambda x: (x["name"].lower(), x["id"]))},
                "restart": self._restart_view(task, entry), "history": self.restart_history(task)}

    def restart_history(self, node: dict) -> list[dict]:
        """What restarted a task or a package, and the jobs that did a task without being raised for
        it, newest first: [{kind: restarted|done, on, words, cause, reason, by}]."""
        marks = node.get("restarts") or []
        unit = self._counts_in(node) if any(x.get("reading") is not None for x in marks) else ""
        rows = [{"kind": "restarted", "on": x["from"], "recorded": x.get("on"), "reason": x.get("reason", ""),
                 "cause": self._cause_shown(x), "by": x.get("by"),
                 "words": f"Restarted {_day_words(x['from'])}"
                          + (f" from {x['reading']:,.10g}{unit}" if x.get("reading") is not None else "")
                          + (f" at step {x['step']}" if int(x.get("step") or 1) > 1
                             and (x.get("cause") or {}).get("kind") not in ("covered", "joined") else "")
                          + f" {cause_words(self._cause_shown(x), x.get('reason', ''))}"}
                for x in marks]
        rows += [{"kind": "done", "on": x["on"], "recorded": x["on"], "reason": "", "cause": self._cause_shown(x),
                  "by": x.get("by"),
                  "words": f"Done {_day_words(x['on'])} with {job_words(self._cause_shown(x) or {}) or 'other work'}"}
                 for x in node.get("credits") or []]
        return sorted(rows, key=lambda r: (r["on"], r["recorded"] or ""), reverse=True)

    def _counts_in(self, node: dict) -> str:
        """The unit a task's or a package's readings are in, to follow a number: " h", " km", "" when unknown."""
        from backend.maintenance.core.measurements import _task_point

        unit = node.get("unit") if node["label"] == "WorkPackage" else (_task_point(self.s, self.org, node) or {}).get("unit")
        if not unit and node["label"] == "Task":
            unit = ((self._package_index().get(node["id"]) or {}).get("root") or {}).get("unit")
        return " h" if unit in ("hours", "h") else f" {unit}" if unit else ""

    # ---- what restarts ------------------------------------------------------------------------

    def _live_inside(self, position_id: str) -> set[str]:
        """A position and every live position inside it."""
        return {position_id, *(p["id"] for p in self._positions_inside(position_id, depth=50))}

    def _planned_tasks(self, positions) -> list[dict]:
        """The live tasks on these positions that fall due (not one raised only by an event)."""
        from backend.maintenance.core.measurements import _on_event_only

        return [t for pid in sorted(positions) for t in self._tasks_on(pid) if not _on_event_only(t)]

    def _top_packages(self) -> list[dict]:
        return [p for p in self.s.nodes(self.org, "WorkPackage") if not p.get("retired")
                and not self._package_parent(p["id"])]

    def _by_law(self, kind: str, node: dict, did=()) -> list[str]:
        """The names of the tasks required by law that restarting this would move: the task itself, or
        those in a package and its layers. ``did``: the tasks this job did, which count from it anyway."""
        tasks = [node] if kind == "task" else [
            t for p in self._package_tree(node) for x in p.get("members") or []
            if (t := self.s.node(self.org, x["task_id"], "Task")) and not t.get("retired")]
        return sorted(t["name"] for t in tasks if t.get("source") == "statutory" and t["id"] not in did)

    def _law_note(self, kind: str, node: dict, did=()) -> dict:
        """{note}: what restarting something required by law on purpose means; {} for anything else."""
        names = self._by_law(kind, node, did)
        return {"note": _law_words(kind, names, kept=False)} if names else {}

    def _restarted_with(self, position_id: str, skip_tasks, skip_roots) -> dict:
        """Everything on a position and inside it, to restart: the packages that live there, and the
        tasks in none of them. {tasks, packages, kept: [{kind, id, name, why, by_law?}]}: a task set to
        keep its dates, one required by law, and a package with one of those in it, stay as they are."""
        inside = self._live_inside(position_id)
        roots, tasks, kept = [], [], []
        whole = set(skip_roots)  # packages settled as a whole: their tasks aren't looked at one by one
        for p in self._top_packages():
            on = self._package_subject(p)
            if p["id"] in whole or not on or on["id"] not in inside:
                continue
            whole.add(p["id"])
            names = self._by_law("package", p, skip_tasks)
            if names:
                kept.append({"kind": "package", "id": p["id"], "name": p["name"], "by_law": True,
                             "why": _law_words("package", names, kept=True)})
            else:
                roots.append(p["id"])
        for t in self._planned_tasks(inside):
            entry = self._package_index().get(t["id"])
            if t["id"] in skip_tasks or entry and entry["root"]["id"] in whole:
                continue
            if self._by_law("task", t):
                kept.append({"kind": "task", "id": t["id"], "name": t["name"], "by_law": True,
                             "why": _law_words("task", [t["name"]], kept=True)})
                continue
            if t.get("on_replace") == "keep":
                kept.append({"kind": "task", "id": t["id"], "name": t["name"], "why": "It keeps its dates (its own setting)."})
                continue
            tasks.append(t["id"])
        return {"tasks": tasks, "packages": roots, "kept": kept}

    def _replaced_with(self, position_id: str, skip_tasks, skip_roots) -> dict:
        """What a new item at a position restarts: the packaged tasks there and inside it set to
        restart (their whole package when that's all of its tasks), and, as they do by themselves
        when read, the tasks on their own (``by_itself``)."""
        tasks: list[dict] = []
        packages: list[dict] = []
        by_itself: list[dict] = []
        for t in self._planned_tasks(self._live_inside(position_id)):
            if t["id"] in skip_tasks or self.task_on_replace(t)["value"] != "restart":
                continue
            entry = self._package_index().get(t["id"])
            (tasks if entry else by_itself).append(t["id"])
        for root_id in {self._package_index()[tid]["root"]["id"] for tid in tasks} - set(skip_roots):
            root = self.s.node(self.org, root_id)
            live = [m["task_id"] for p in self._package_tree(root) for m in p.get("members") or []
                    if not (self.s.node(self.org, m["task_id"]) or {"retired": True}).get("retired")]
            if len(live) > 1 and set(live) <= set(tasks):
                packages.append(root_id)
                tasks = [t for t in tasks if t not in live]
        return {"tasks": tasks, "packages": packages, "by_itself": by_itself}

    def _restart_plan(self, job: dict, done: dict[str, str], replaced: list[str], credited: list[str],
                      job_roots: set[str], day: str) -> dict:
        """What a job restarts, worked out before anything is written. ``done``: how each of its tasks
        went (done, problem, not_done); ``replaced``: the positions a new item went into. {targets:
        [{kind, id, cause, note?}], by_itself, kept, skipped, quiet: [{task, why}]}."""
        targets: dict[str, dict] = {}
        out: dict = {"by_itself": [], "kept": [], "skipped": [], "quiet": []}
        finished = {tid for tid, how in done.items() if how != "not_done"} | set(credited)

        def add(kind, ref, cause):
            if ref in targets or ref in finished or ref in job_roots:
                return
            node = self.s.node(self.org, ref)
            if node is None or node.get("retired"):
                return
            why = self._restart_refusal(kind, node, day)
            if why:
                out["skipped"].append({"kind": kind, "id": ref, "name": node["name"], "why": why})
            else:
                # A new item comes with its own certificate; a link named by hand says what it doesn't do.
                note = self._law_note(kind, node, finished) if cause["kind"] == "task" else {}
                targets[ref] = {"kind": kind, "id": ref, "cause": cause, **note}

        for tid, how in [*done.items(), *((t, "done") for t in credited)]:
            task = self.s.node(self.org, tid, "Task")
            setting = task and task.get("restarts_on_done")
            if not setting:
                continue
            if how != "done" and not setting["on_problem" if how == "problem" else "on_not_done"]:
                out["quiet"].append({"task": {"id": tid, "name": task["name"]}, "why": how})
                continue
            cause = {"kind": "task", **job, "task_id": tid, "task_name": task["name"]}
            for x in setting["links"]:
                add(x["kind"], x["id"], cause)
            top = self._links_asset(task) if setting["everything"] else None
            if top:
                found = self._restarted_with(top["id"], finished, job_roots)
                out["kept"] += found["kept"]
                for ref in found["packages"]:
                    add("package", ref, cause)
                for ref in found["tasks"]:
                    add("task", ref, cause)
        for pid in dict.fromkeys(replaced):
            found = self._replaced_with(pid, finished, job_roots)
            cause = {"kind": "replacement", **job, "position_id": pid,
                     "position_name": (self.s.node(self.org, pid) or {}).get("name", "")}
            for ref in found["packages"]:
                add("package", ref, cause)
            for ref in found["tasks"]:
                add("task", ref, cause)
            out["by_itself"] += found["by_itself"]
        # A task whose whole package restarts needs no restart of its own.
        whole = {ref for ref, t in targets.items() if t["kind"] == "package"}
        index = self._package_index()
        out["targets"] = [t for t in targets.values()
                          if t["kind"] == "package" or (index.get(t["id"]) or {"root": {"id": None}})["root"]["id"] not in whole]
        out["by_itself"] = [x for x in dict.fromkeys(out["by_itself"]) if x not in targets and x not in finished]
        out["kept"] = [x for x in _unique(out["kept"]) if x["id"] not in targets]
        return out

    def _restart_refusal(self, kind: str, node: dict, day: str, step: int = 1, reading=None) -> str | None:
        """Why a task or a top package can't restart from ``day``; None: it can."""
        from backend.maintenance.core.measurements import _on_event_only
        from backend.maintenance.service import Invalid

        if kind == "package":
            last = self._package_state(node)["last"]
            if last and last["closed"] > day:
                return (f"Its last visit was finished on {_day_words(last['closed'])}, after {_day_words(day)}: it counts "
                        "from that visit. Give that day or a later one.")
            try:
                self._restart_dates(node, day, reading, step)
            except Invalid as err:
                return str(err)
            return None
        if _on_event_only(node):
            return "It's raised by an event, not on a date: there's no schedule to restart."
        subject = next(iter(self.s.out(self.org, node["id"], "ON")), None)
        if subject is None or subject.get("retired"):
            return "What it's on has been retired."
        if subject["id"] in self._design_ids():
            return "It's in a product's design: it falls due on the items built from it. Restart it there."
        done = self._counted(node).get("last_done")
        if done and done > day:
            return (f"It was done on {_day_words(done)}, after {_day_words(day)}, and counts from then. Give that day "
                    "or a later one.")
        return None

    def _emit_restart(self, target: dict, day: str, reason: str = "", reading=None, step: int = 1, choice=None) -> None:
        """One restart, recorded (checked by _restart_refusal before)."""
        node = self.s.node(self.org, target["id"])
        payload = {"kind": target["kind"], "id": node["id"], "from": day, "reason": reason, "cause": target["cause"],
                   "on": self.today(), "by": self.actor}
        if target["kind"] == "package":
            self._emit("schedule.restarted", payload | {"step": step} | self._restart_dates(
                node, day, reading, step, target.get("past")))
            return
        self._emit("schedule.restarted", payload | self._own_reading(node, day, reading)
                   | ({"choice": choice} if choice else {}))

    def _own_reading(self, task: dict, day: str, reading=None) -> dict:
        """The reading a task counts from (by use, or in a package by hours) and the package it's in,
        for a restart's payload."""
        from backend.maintenance.core.measurements import _subject, _task_point

        entry, read_by = self._package_index().get(task["id"]), None
        if reading is None and entry and entry["root"]["unit"] == "hours":
            cad = self._cadence(entry["root"])
            reading, read_by = cad.reading_on(day), (cad.counter or {}).get("id") if cad.readings else None
        elif reading is None:
            reading = self._task_reading(task, day)
            # An item with no counter of its own: the counters where it was fitted, by the item's id.
            read_by = (_task_point(self.s, self.org, task) or _subject(self.s, self.org, task) or {}).get("id")
        return ({"reading": float(reading), **({"read_by": read_by} if read_by else {})} if reading is not None else {}) | (
            {"package_id": entry["package"]["id"]} if entry else {})

    # ---- open jobs --------------------------------------------------------------------------------

    def _open_jobs_of(self, tasks, packages, leave_out=None) -> list[dict]:
        """The open jobs raised for these tasks (or by these packages), to cancel: the whole job, or
        on a visit with other work, the task's line. [{work_order_id, task_id (None: the whole job),
        number, title, status, started, tasks: [names]}]."""
        from backend.maintenance.core.errors import work_management_on
        from backend.maintenance.core.terms import OPEN_STATUSES

        if not work_management_on(self):
            return []  # hidden here, so none to offer
        out: dict = {}
        tasks = set(tasks)

        def add(wo, task, mine):
            whole = task is None
            lines = [c for c in wo.get("checklist") or [] if whole or c.get("task_id") == task["id"]]
            out[(wo["id"], None if whole else task["id"])] = {
                "work_order_id": wo["id"], "task_id": None if whole else task["id"], "number": wo["number"],
                "title": wo["title"], "status": wo["status"], "tasks": sorted(t["name"] for t in mine),
                "started": wo["status"] not in ("open", "planned") or any(c.get("done") or c.get("mark") for c in lines)}

        def live(wo):
            return wo["label"] == "WorkOrder" and wo.get("status") in OPEN_STATUSES and wo["id"] != leave_out
        for root_id in packages:
            for wo in self.s.inn(self.org, root_id, "RAISED_FROM"):
                if live(wo):
                    add(wo, None, self.s.out(self.org, wo["id"], "FOR"))
        for tid in sorted(tasks):
            for wo in self.s.inn(self.org, tid, "FOR"):
                if not live(wo) or (wo["id"], None) in out:
                    continue
                on = self.s.out(self.org, wo["id"], "FOR")
                task = next(t for t in on if t["id"] == tid)
                add(wo, None, on) if {t["id"] for t in on} <= tasks else add(wo, task, [task])
        return sorted(out.values(), key=lambda x: (x["number"], x["task_id"] or ""))

    def _drop_open_jobs(self, drop: list[dict], offered: list[dict], why: str) -> list[dict]:
        """Cancel the open jobs (or take off the lines) named in ``drop``, with what restarted them as
        the reason. Each must be one of ``offered``."""
        done = []
        for x in drop:
            found = next((o for o in offered if o["work_order_id"] == x["work_order_id"] and o["task_id"] == x["task_id"]), None)
            if found is None:
                continue
            if found["task_id"] is None:
                self.cancel_work_order(found["work_order_id"], why)
            else:
                self.settled.add("skip_visit")  # it's just been restarted, so the visit isn't skipped (approvals/gate.py)
                self._emit("work_order.line_taken_off", {"id": found["work_order_id"], "task_id": found["task_id"],
                                                         "name": found["tasks"][0], "reason": why, "on": self.today(),
                                                         "by": self.actor})
                self.update_work_order(found["work_order_id"], append_note=f"{found['tasks'][0]} taken off: {why}")
            done.append(found)
        return done

    @staticmethod
    def _drop_arg(drop) -> list[dict]:
        from backend.maintenance.core.helpers import _dicts
        from backend.maintenance.service import Invalid

        out = []
        for x in _dicts(drop or [], "open jobs to cancel"):
            if not x.get("work_order_id"):
                raise Invalid("Each open job to cancel is {work_order_id, task_id?}: task_id takes only that task's line "
                              "off a visit with other work on it.")
            out.append({"work_order_id": str(x["work_order_id"]), "task_id": x.get("task_id") or None})
        return out

    def _check_drop(self, drop: list[dict], offered: list[dict], preview: bool = False) -> list[dict]:
        """``drop``, each an open job this restarts. A preview passes over any other: a form asks again as it changes,
        with ticks this change no longer offers (its open_jobs say which are)."""
        from backend.maintenance.service import Invalid

        known = {(o["work_order_id"], o["task_id"]) for o in offered}
        if preview:
            return [x for x in drop if (x["work_order_id"], x["task_id"]) in known]
        for x in drop:
            if (x["work_order_id"], x["task_id"]) not in known:
                raise Invalid("Only an open job of something this restarts can be cancelled with it (the preview lists them "
                              "as open_jobs). Cancel any other on its own page.")
        return drop

    @staticmethod
    def _choices_arg(choices) -> dict:
        from backend.maintenance.service import Invalid

        if choices in (None, "", {}):
            return {}
        if not isinstance(choices, dict) or any(v not in (*CHOICES, None) for v in choices.values()):
            raise Invalid("choices is {task id: wait, visit or own_job}: wait for the visit after its limit, do it again on "
                          "the visit before it, or give it its own job.")
        return {str(k): v for k, v in choices.items() if v}

    # ---- closing a job ----------------------------------------------------------------------------

    def _close_restarts(self, wo: dict, day: str, released: dict, plans, restarts, preview: bool = False) -> dict:
        """What closing a job restarts and is credited with, checked before anything is written.
        ``plans``: the close's checked actions [(kind, at, what's found, whether a new item goes in)]."""
        from backend.maintenance.service import Invalid

        given = restarts or {}
        if not isinstance(given, dict):
            raise Invalid("restarts is {also_did: [task ids], choices: {task id: wait|visit|own_job}, cancel: "
                          "[{work_order_id, task_id?}]}.")
        choices, drop = self._choices_arg(given.get("choices")), self._drop_arg(given.get("cancel"))
        on_job = {t["id"] for t in self.s.out(self.org, wo["id"], "FOR")}
        subject = self.s.out(self.org, wo["id"], "ON")[0]
        credited = self._also_did_arg(given.get("also_did"), subject, on_job, day)
        roots = {x["id"] for x in self.s.out(self.org, wo["id"], "RAISED_FROM")}
        position_id = self._work_position(subject)
        lines = {c["task_id"]: self._line_state(c) for c in wo.get("checklist") or [] if c.get("task_id") and not c.get("step")}
        trouble = any(kind == "inspect" and finding in ("degraded", "found_failed") and at == position_id
                      for kind, at, finding, _ in plans)
        done = {tid: "not_done" if tid in released else
                ("problem" if lines.get(tid) == "problem" or (not roots and trouble) else "done") for tid in on_job}
        job = {"work_order_id": wo["id"], "number": wo["number"], "title": wo["title"]}
        plan = self._restart_plan(job, done, [at for _, at, _, new in plans if new], credited, roots, day)
        offered = self._open_jobs_of({*credited, *plan["by_itself"], *(t["id"] for t in plan["targets"] if t["kind"] == "task")},
                                     [t["id"] for t in plan["targets"] if t["kind"] == "package"], leave_out=wo["id"])
        drop = self._check_drop(drop, offered, preview)
        return {**plan, "credited": credited, "choices": choices, "drop": drop, "offered": offered, "job": job, "day": day}

    def _also_did_arg(self, value, subject: dict, on_job: set, day: str) -> list[str]:
        from backend.maintenance.core.helpers import _list
        from backend.maintenance.service import Invalid

        ids = list(dict.fromkeys(str(x) for x in _list(value, "tasks it also did", MAX_ALSO_DID)))
        if not ids:
            return []
        known = {t["id"]: t for t in self._also_did_tasks(subject)}
        for tid in ids:
            task = self.s.node(self.org, tid, "Task")
            if task is None or task.get("retired"):
                raise Invalid(f"There's no live task with id {tid} in this workspace.")
            if tid in on_job:
                raise Invalid(f"{task['name']} is on this job already.")
            if tid not in known:
                raise Invalid(f"{task['name']} isn't on {subject['name']} or inside it: a job can only be credited with "
                              "planned tasks where it was done.")
            if task.get("last_done") and task["last_done"] >= day:
                raise Invalid(f"{task['name']} is recorded as done on {_day_words(task['last_done'])} already.")
        return ids

    def _also_did_tasks(self, subject: dict) -> list[dict]:
        """The planned tasks a job on ``subject`` may have done as well: on its position and inside
        it (an item's: on the item and where it's fitted), or at its location."""
        from backend.maintenance.core.measurements import _on_event_only

        out = [] if subject["label"] == "Position" else [
            t for t in self.s.inn(self.org, subject["id"], "ON")
            if t["label"] == "Task" and not t.get("retired") and not _on_event_only(t)]
        position_id = self._work_position(subject)
        return out + (self._planned_tasks(self._live_inside(position_id)) if position_id else [])

    def _apply_restarts(self, plan: dict, rehearse: dict | None = None) -> dict:
        """Write what a closed job is credited with and restarts. {restarts: what was done}, for the
        answer; {} when that's nothing. ``rehearse`` (close_preview's) takes it with what was only
        worked out."""
        if rehearse is not None:
            rehearse |= {k: plan[k] for k in ("kept", "skipped", "quiet")} | {"open_jobs": plan["offered"]}
        if not plan["credited"] and not plan["targets"] and not plan["by_itself"]:
            return {}
        day, choices = plan["day"], plan["choices"]
        for tid in plan["credited"]:
            task = self.s.node(self.org, tid, "Task")
            own = self._own_reading(task, day)
            self._emit("task.credited", {
                "id": tid, "work_order_id": plan["job"]["work_order_id"], "on": day, "by": self.actor,
                "cause": {"kind": "also_did", **plan["job"]}, **own,
                **({"choice": choices[tid]} if own.get("package_id") and choices.get(tid) else {})})
        self.note_done_for({tid: plan["was_due"][tid] for tid in plan["credited"] if tid in plan["was_due"]}, day)
        dropped = self._drop_open_jobs(plan["drop"], plan["offered"], f"Restarted by {job_words(plan['job'])}")
        for target in plan["targets"]:
            self._emit_restart(target, day, choice=choices.get(target["id"]))
        out = self._restarted_answer(plan, dropped)
        if rehearse is not None:
            rehearse["restarted"] = out["restarted"]
        return {"restarts": out}

    def _restarted_answer(self, plan: dict, dropped: list[dict]) -> dict:
        """What was restarted and credited, each with what it's due next and what's left to settle."""
        gone = {(x["work_order_id"], x["task_id"]) for x in dropped}
        tasks = [*plan["credited"], *(t["id"] for t in plan["targets"] if t["kind"] == "task"), *plan["by_itself"]]
        rows = [{**self._restart_row("task", tid), "how": "done" if tid in plan["credited"] else "restarted"} for tid in tasks]
        rows += [{**self._restart_row("package", t["id"]), "how": "restarted"} for t in plan["targets"] if t["kind"] == "package"]
        notes = {t["id"]: t["note"] for t in plan["targets"] if t.get("note")}
        rows = [r | ({"note": notes[r["id"]]} if r["id"] in notes else {}) for r in rows]
        return {"restarted": rows, "cancelled": dropped,
                "open_jobs": [x for x in plan["offered"] if (x["work_order_id"], x["task_id"]) not in gone],
                "kept": plan["kept"], "skipped": plan["skipped"]}

    def _restart_row(self, kind: str, ref: str) -> dict:
        """A task or a package as a preview shows it: {kind, id, name, subject, next, visits?, coming?}."""
        if kind == "package":
            pkg = self.s.node(self.org, ref, "WorkPackage")
            brief = self._package_brief(pkg)
            coming = self._package_next_visits(pkg, 4) if brief["status"] == "active" else []
            for v in coming:
                v["names"] = sorted((self.s.node(self.org, t) or {}).get("name", "") for t in v.pop("task_ids"))
            return {"kind": kind, "id": ref, "name": pkg["name"], "subject": brief["subject"], "next": brief.get("next"),
                    "cadence": brief["cadence"]["text"], "coming": coming}
        view = self._task_view(self.s.node(self.org, ref, "Task"))
        return {"kind": kind, "id": ref, "name": view["name"], "subject": view["subject"], "next": view["next"],
                "due_by": view.get("due_by"), "package": view.get("package") and {k: view["package"][k] for k in ("id", "name")},
                "visits": (view.get("restart") or {}).get("visits")}

    # ---- a new item fitted without a job ------------------------------------------------------

    def _restart_after_fit(self, position_id: str, day: str) -> None:
        """A new item fitted with no work order: the packaged tasks there and inside set to restart
        count from it, as when a job replaces it. One that went in before their dates were set (the item's
        history brought in after the plan) is history: the dates stand."""
        plan = self._restart_plan({}, {}, [position_id], [], set(), day)
        for target in plan["targets"]:
            if day >= self._dates_set_on(target["kind"], target["id"]):
                self._emit_restart(target, day)

    def _dates_set_on(self, kind: str, ref: str) -> str:
        """The day a package's visits were last set, or a packaged task and its package were both there."""
        node = self.s.node(self.org, ref)
        if kind == "package":
            return node.get("timing_changed") or node.get("created") or ""
        entry = self._package_index().get(ref)
        return max(node.get("start") or "", (entry or {"root": {}})["root"].get("created") or "")

    # ---- by hand -----------------------------------------------------------------------------------

    def restart_schedule(self, kind: str, id: str, reason, on=None, reading=None, step=None, choices=None,
                         cancel=None, dry_run=False) -> dict:
        """Restart by hand: a task, a package (at ``step`` of its rhythm, default 1) or everything on
        a position and inside it, from a day (``on``, default today) or a ``reading`` (a task by use
        or a package by hours), with a reason. ``choices`` {task id: wait|visit|own_job} settles a
        packaged task no visit fits; ``cancel`` [{work_order_id, task_id?}] cancels its open jobs.
        ``dry_run``: nothing is written; the answer shows what would move (a ``cancel`` that isn't one of its
        open_jobs is passed over)."""
        from backend.maintenance.core.helpers import _day, _number, _text
        from backend.maintenance.service import Invalid

        label = {"task": "Task", "package": "WorkPackage", "position": "Position"}.get(kind)
        if label is None:
            raise Invalid("Restart a task, a package, or everything on a position (kind task, package or position).")
        node = self._get(str(id or ""), label)
        if node.get("retired"):
            raise Invalid(f"{node['name']} has been retired: restore it first.")
        reason = _text(reason, "reason", required=not dry_run)
        if reading not in (None, ""):
            reading = _number(reading, "reading", 0, 1e12)
            if kind == "position":
                raise Invalid("Everything on a position restarts from a day: its tasks go by different counters.")
        else:
            reading = None
        day = self._restart_day(kind, node, on, reading)
        if day > self.latest_day():
            raise Invalid("A restart is from today or an earlier day: record it when it has happened.")
        step = 1 if step in (None, "") else _number(step, "step", 1, 10_000)
        if not float(step).is_integer():
            raise Invalid("step is a whole number: 1 is the first visit of the package's rhythm.")
        if step != 1 and kind != "package":
            raise Invalid("Only a package restarts at a step.")
        day = _day(day, "date")
        cause = {"kind": "by_hand"}
        plan: dict = {"by_itself": [], "kept": [], "skipped": [], "quiet": [], "credited": [], "targets": []}
        if kind == "position":
            found = self._restarted_with(node["id"], set(), set())
            plan["kept"] = found["kept"]
            for k, ref in [*(("package", x) for x in found["packages"]), *(("task", x) for x in found["tasks"])]:
                target = self.s.node(self.org, ref)
                why = self._restart_refusal(k, target, day)
                if why:
                    plan["skipped"].append({"kind": k, "id": ref, "name": target["name"], "why": why})
                else:
                    plan["targets"].append({"kind": k, "id": ref, "cause": cause})
            if not plan["targets"]:
                first = next(iter([*plan["skipped"], *plan["kept"]]), None)
                raise Invalid(f"Nothing on {node['name']} can restart from {_day_words(day)}" + (
                    f". {first['name']} isn't restarted. {first['why']}" if first
                    else ": it has no planned tasks of its own, nor inside it."))
        else:
            if kind == "package":
                root = self._package_chain(node)[-1]
                if root["id"] != node["id"]:
                    raise Invalid(f"{node['name']} visits on {root['name']}'s dates: restart {root['name']} instead.")
            why = self._restart_refusal(kind, node, day, int(step), reading)
            if why:
                raise Invalid(why)
            plan["targets"].append({"kind": kind, "id": node["id"], "cause": cause, **self._law_note(kind, node)})
        choices, drop = self._choices_arg(choices), self._drop_arg(cancel)
        offered = self._open_jobs_of([t["id"] for t in plan["targets"] if t["kind"] == "task"],
                                     [t["id"] for t in plan["targets"] if t["kind"] == "package"])
        drop = self._check_drop(drop, offered, dry_run)
        plan |= {"offered": offered}
        if dry_run:
            m = self._rehearsal()
            after = m.restart_schedule(kind, id, reason or "preview", on, reading, step, choices, drop)
            return {**self._with_before(after), "dry_run": True, "from": day, "reading": after["reading"], "open_jobs": offered}
        dropped = self._drop_open_jobs(drop, offered, f"Restarted from {_day_words(day)}: {reason}")
        for target in plan["targets"]:
            self._emit_restart(target, day, reason, reading, int(step), choices.get(target["id"]))
        got = (self.s.node(self.org, node["id"]).get("restarts") or [{}])[-1].get("reading") if kind != "position" else None
        return {**self._restarted_answer(plan, dropped), "dry_run": False, "from": day, "reading": got}

    def _restart_day(self, kind: str, node: dict, on, reading) -> str:
        """The day a restart by hand counts from: the one given; else the day its counter reached the
        reading given; else today."""
        from backend.maintenance.core.helpers import _day
        from backend.maintenance.core.measurements import _readings, _task_point
        from backend.maintenance.service import Invalid

        today = self.today()
        if reading is None:
            return _day(on, "date", today)
        if kind == "package":
            if node["unit"] != "hours":
                raise Invalid(f"{node['name']} visits on the calendar: give the day it restarts from, not a reading.")
            rows = self._cadence(node).readings
        else:
            entry = self._package_index().get(node["id"])
            point = _task_point(self.s, self.org, node)
            if point is None and not (entry and entry["root"]["unit"] == "hours"):
                raise Invalid(f"{node['name']} doesn't go by a counter: give the day it restarts from, not a reading.")
            rows = _readings(self.s, self.org, point, self.tz) if point else self._cadence(entry["root"]).readings
        if on not in (None, ""):
            day = _day(on, "date")
            before = [r for r in rows if r["on"] <= day and r["value"] > reading + 1e-9]
            after = [r for r in rows if r["on"] > day and r["value"] < reading - 1e-9]
            wrong = before[-1] if before else after[0] if after else None
            if wrong:
                raise Invalid(f"The counter read {wrong['value']:,.10g} on {_day_words(wrong['on'])}, so it wasn't at "
                              f"{reading:,.10g} on {_day_words(day)}. Check the day and the reading.")
            return day
        if rows and reading < rows[0]["value"] - 1e-9:
            raise Invalid(f"The counter's first reading is {rows[0]['value']:,.10g}: give a reading from there on, or the day.")
        reached = next((r for r in rows if r["value"] >= reading - 1e-9), None)
        if reached is None:
            return today  # a little past the last reading: it's at that now
        if reached["value"] <= reading + 1e-9:
            return reached["on"][:10]
        before = [r for r in rows if r["value"] < reading][-1]
        from datetime import date, timedelta

        a, b = date.fromisoformat(before["on"][:10]), date.fromisoformat(reached["on"][:10])
        share = (reading - before["value"]) / (reached["value"] - before["value"])
        return (a + timedelta(days=round((b - a).days * share))).isoformat()

    # ---- previews: the same thing, on a throwaway copy ----------------------------------------------

    def _rehearsal(self):
        """This workspace on a throwaway copy, to try a change on: the same day, zone and person, its
        sensor feeds read (never written)."""
        from backend.maintenance.service import Maintenance
        from backend.maintenance.store import scratch_copy

        copy = scratch_copy(self.s, self.org)
        copy.series = self.s.series
        return Maintenance(copy, self.org, self.actor, limited=self.limited, time_zone=self.time_zone, as_of=self.today())

    def _with_before(self, after: dict) -> dict:
        """A preview's rows with what each is due next now, beside what it would be."""
        for row in after["restarted"]:
            now = self._restart_row(row["kind"], row["id"])
            row |= {"before": now["next"], "after": row.pop("next")} | (
                {"coming_before": now["coming"]} if row["kind"] == "package" else {})
        return after

    def close_preview(self, work_order_id: str, actions=(), on=None, not_done=(), restarts=None, count_from_done=()) -> dict:
        """What closing a job would restart, before it's closed (nothing is written): {day, closes_as (the
        action it most likely records, close_preset.py), restarted:
        [{kind, id, name, how, before, after, visits?, coming?, note?}], also_did (the planned tasks there
        that aren't on the job, to tick), later (of those ticked, the ones required by law whose next date
        on the plan's dates is more than an interval after it, as after_closing's: count_from_done takes
        their ids), open_jobs, kept, skipped, quiet, error (why it can't be closed as it stands; the rest is
        then what can be said without it)}."""
        from backend.maintenance.core.helpers import _day, _dicts
        from backend.maintenance.core.terms import OPEN_STATUSES
        from backend.maintenance.service import Invalid

        self._need_work_management()
        wo = self._get(work_order_id, "WorkOrder")
        if wo["status"] not in OPEN_STATUSES:
            raise Invalid("This work order is already closed.")
        day = _day(on, today=self.today())
        subject = self.s.out(self.org, wo["id"], "ON")[0]
        on_job = {t["id"] for t in self.s.out(self.org, wo["id"], "FOR")}
        out = {"day": day, "closes_as": self.work_order(wo["id"])["closes_as"],
               "restarted": [], "also_did": self._also_did_rows(subject, on_job, day),
               "later": self.later_also_did(wo["id"], restarts, day), "open_jobs": [], "kept": [], "skipped": [], "quiet": [], "error": None}
        # A form half filled in: a replacement with no item named yet, lines not answered yet.
        actions = [{**a, "new_item": a.get("new_item") or {"name": "New item"}} if a.get("kind") == "replace"
                   and not a.get("item_id") else a for a in _dicts(actions, "actions")]
        answered = {x.get("task_id") for x in _dicts(not_done or [], "not_done")}
        not_done = [*(not_done or []), *(
            {"task_id": c["task_id"], "reason": "not answered yet"} for c in wo.get("checklist") or []
            if c.get("task_id") in on_job and not c.get("step") and self._line_state(c) == "todo"
            and c["task_id"] not in answered)] if self.s.out(self.org, wo["id"], "RAISED_FROM") else not_done
        m = self._rehearsal()
        try:
            m.close_work_order(wo["id"], actions, on, "", (), not_done, restarts=restarts, rehearse=out,
                               count_from_done=count_from_done)
        except Invalid as err:
            return {**out, "restarted": [], "error": str(err)}
        return self._with_before(out)

    def _also_did_rows(self, subject: dict, on_job: set, day: str) -> list[dict]:
        """The planned tasks a job may have done as well, those at its own position first, then by
        when they're next due."""
        rows = []
        for t in self._also_did_tasks(subject):
            if t["id"] in on_job or (t.get("last_done") and t["last_done"] >= day):
                continue
            view = self._task_view(t)
            rows.append({"id": t["id"], "name": t["name"], "subject": view["subject"], "next": view["next"],
                         **({"by_law": True, "law": t.get("reference") or ""} if t.get("source") == "statutory" else {}),
                         "package": view.get("package") and {k: view["package"][k] for k in ("id", "name")}})
        rows.sort(key=lambda r: ((r["subject"] or {}).get("id") != subject["id"], (r["next"] or {}).get("on") or "9999",
                                 r["name"].lower(), r["id"]))
        return rows[:MAX_ALSO_DID]

    def _wo_restarts(self, wo: dict) -> dict:
        """What a closed job restarted and was credited with, for its page; {} for most jobs."""
        out = {}
        for key, name in (("restarted", "restarted"), ("credited", "also_did")):
            if wo.get(key):
                out[name] = [{**x, "name": (self.s.node(self.org, x["id"]) or {}).get("name", "")} for x in wo[key]]
        return out
