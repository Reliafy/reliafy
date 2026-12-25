"""Back in service: what each task's date does for the time it was out (Dec 2026).

While a position or an item is out of service its tasks aren't due. When it comes back, each task on it
or inside it does one of three things:

* ``keep``: its date stays what it was, so one that came due meanwhile is due now, and late;
* ``carry_on``: the time out doesn't count: a calendar task's date moves on by the days it was out
  (counted from when it was last done, if that was while it was out);
* ``restart``: it's due on the day it came back, and counts from when it's done.

``keep`` is the default, for all of them or for any one. A task from a law, a regulation or a standard
always keeps its date. A task by use isn't changed: its meter wasn't running. One in a work package is
due on its package's visits: a turn it missed (an every-third-visit task, a layer's) goes on the next
visit. An item's task set to pause while it's stored has those days taken off already, so they
aren't taken off twice.

New event (older logs replay unchanged): ``service.dates_set {id, on, by, out: {from, to}, tasks:
[{task_id, choice, was, due, work_order_id?, owed_from?}]}``, after ``service.resumed``. Its projector
sets the task's date the way ``task.rescheduled`` does (it stands until the task is done), and an open
job's due date with it. With nothing to set there is no event, so a return that keeps every date reads
exactly as it always has.
"""

from __future__ import annotations

from datetime import date, timedelta

from backend.maintenance.core.dates_costs import date_text
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.measurements import _is_calendar, _on_event_only, _subject
from backend.maintenance.store import GraphStore
from backend.maintenance.visit_moves import LAW

CHOICES = ("keep", "carry_on", "restart")
MAX_ROWS = 2_000


def _dates_set(s: GraphStore, org: str, p: dict) -> None:
    for t in p.get("tasks") or []:
        if s.node(org, t["task_id"]) is None:
            continue
        if t["choice"] == "keep":
            if t.get("owed_from"):
                s.patch_node(org, t["task_id"], {"owed_from": t["owed_from"]})
            continue
        s.patch_node(org, t["task_id"], {"first_due": t["due"], "rescheduled_on": p["on"]})
        wo = t.get("work_order_id") and s.node(org, t["work_order_id"])
        if wo:
            was = wo.get("visit") or {}
            s.patch_node(org, wo["id"], {"due": t["due"], "visit": {
                "original_due": was.get("original_due") or t["was"], "due": t["due"], "on_time_until": t["due"],
                "moved": "returned", "deferrals": list(was.get("deferrals") or [])}})


PROJECTORS = {"service.dates_set": _dates_set}


def _plus(day: str, days: int) -> str:
    return (date.fromisoformat(day) + timedelta(days=days)).isoformat()


def _between(a: str, b: str) -> int:
    return max(0, (date.fromisoformat(b) - date.fromisoformat(a)).days)


class ServiceReturnOps:
    """The choices on a return to service (methods added to ``Maintenance``)."""

    def _out_now(self, target_id) -> tuple[dict, dict, str | None]:
        """What's out of service: (the node, its entry, the day it's back: today, or its return date once
        that has passed; None when it hasn't gone out yet)."""
        node = self.s.node(self.org, str(target_id or ""))
        if node is None or node["label"] not in ("Position", "Item"):
            raise Invalid("Out of service is for a position or an item: give its id.")
        entry = node.get("out_of_service")
        if not entry:
            raise Invalid(f"{node['name']} isn't marked out of service.")
        today = self.today()
        if entry["from"] > today:
            return node, entry, None
        return node, entry, min(entry.get("until") or today, today)

    def _inside(self, node_id: str, target_id: str) -> bool:
        """Whether ``target_id`` being out holds ``node_id``: it, or something it's inside."""
        return node_id == target_id or target_id in self._ancestor_ids(node_id)

    def service_return(self, target_id) -> dict:
        """What bringing a position or an item back would do to each task on it or inside it: {id, name,
        from, back, days, tasks: [{task_id, name, subject, due, due_now, choices: {keep, carry_on?,
        restart?}, only_keep (why there's no choice), law, reference, package, work_order}], due_now,
        later}. Soonest first; nothing is written."""
        node, entry, back = self._out_now(target_id)
        rows = [] if back is None else self._return_rows(node, entry["from"], back)
        hidden = ("owed_from", "set")
        return {"id": node["id"], "name": node["name"], "from": entry["from"], "until": entry.get("until"),
                "reason": entry.get("reason", ""), "back": back, "days": _between(entry["from"], back) if back else 0,
                "tasks": [{k: v for k, v in r.items() if k not in hidden} for r in rows],
                "due_now": sum(1 for r in rows if r["due_now"]), "later": sum(1 for r in rows if not r["due_now"])}

    def _return_rows(self, node: dict, start: str, back: str) -> list[dict]:
        rows = []
        for task in self.s.nodes(self.org, "Task"):
            if task.get("retired") or _on_event_only(task):
                continue
            subject = _subject(self.s, self.org, task)
            if not subject or subject.get("retired") or not self._inside(subject["id"], node["id"]):
                continue
            row = self._return_row(task, subject, start, back)
            if row["due"] or row["package"]:
                rows.append(row)
        rows.sort(key=lambda r: (not r["due_now"], r["due"] or "9999", r["name"].lower(), r["task_id"]))
        return rows[:MAX_ROWS]

    def _return_row(self, task: dict, subject: dict, start: str, back: str) -> dict:
        law = task.get("source") == LAW
        row = {"task_id": task["id"], "name": task["name"], "subject": self._subject_brief(subject), "law": law,
               "reference": task.get("reference", ""), "package": None, "work_order": None, "owed_from": None}
        entry = self._package_index().get(task["id"])
        if entry:
            return row | self._return_in_package(task, entry, start, back)
        limits = self._task_limits(task)
        units = (task["unit"], task.get("also_unit"))
        visit = self.task_visit(task, limits)
        dues = [lim["next_due"] for lim in limits if lim["next_due"]]
        due = visit["due"] if visit else min(dues) if dues else None
        by_use = [lim["next_due"] for i, lim in enumerate(limits) if not _is_calendar(units[i])]
        calendar = next((lim for i, lim in enumerate(limits) if _is_calendar(units[i])), None)
        wo = self._open_wo_for(self.s.inn(self.org, task["id"], "FOR"))
        if wo and wo.get("due"):
            due = wo["due"]
        row |= {"due": due, "due_now": bool(due and due <= back), "choices": {"keep": due} if due else {},
                "work_order": wo and {"id": wo["id"], "number": wo["number"]}}
        only = None
        if law:
            only = "Required by law, a regulation or a standard: it keeps its date."
        elif calendar is None:
            only = "By use: its meter wasn't running."
        elif not calendar["next_due"]:
            only = "It isn't counting: " + (calendar.get("note") or "it has no date") + "."
        elif (task.get("rule") or {}).get("kind") == "shutdowns":
            only = "Done at the planned shutdowns."
        row["only_keep"] = only
        if only is None:
            own = visit["due"] if visit and visit["moved"] == "deferred" else calendar["next_due"]
            use = min([d for d in by_use if d], default=None)
            for choice, day in (("carry_on", self._carried_on(task, subject, own, start, back)), ("restart", back)):
                held = self.working_date(subject, day, task)
                row["choices"][choice] = min(held, use) if use else held
                row.setdefault("set", {})[choice] = day
        return row

    def _carried_on(self, task: dict, subject: dict, due: str, start: str, back: str) -> str:
        """A calendar task's date with the days it was out added; on a pattern or in a season, its next
        date from there."""
        from backend.maintenance import how_often, task_season
        from backend.maintenance.schedule import Recurrence

        counted = self.restarted(task)
        plan = counted.get("plan_from") or {}
        first = max(start, plan.get("through") or counted.get("last_done") or counted["start"])
        days = _between(first, back)
        if subject["label"] == "Item" and task.get("while_stored") == "pause":
            days -= self._out_of_service_days(subject["id"], first, back)
        day = _plus(due, max(0, days))
        rule = task.get("rule")
        if rule and rule.get("kind") in how_often.RECURRENCE_KINDS:
            found = task_season.with_limits(how_often.recurrence(rule, task["start"]), task).on_or_after(
                date.fromisoformat(day))
        elif task.get("season") or task.get("excluding"):
            found = task_season.with_limits(Recurrence.every(1, "days", day), task).on_or_after(date.fromisoformat(day))
        else:
            return day
        return found.isoformat() if found else day

    def _return_in_package(self, task: dict, entry: dict, start: str, back: str) -> dict:
        """A packaged task's row: its package's visits set its dates, and a turn missed while it was out goes
        on the next one."""
        pkg, root, member = entry["package"], entry["root"], entry["member"]
        out = {"package": {"id": root["id"], "name": root["name"]}, "due": None, "due_now": False, "choices": {},
               "only_keep": f"Done on the visits of {root['name']}."}
        if not entry["active"]:
            return {**out, "only_keep": f"{root['name']} is paused: it's due again when that's resumed."}
        state = self._package_state(root)
        wo = state["open"]
        if task["id"] in state["on_open"]:
            due = self.visit_due(wo)
            return {**out, "due": due, "due_now": due <= back, "choices": {"keep": due},
                    "work_order": {"id": wo["id"], "number": wo["number"]}}
        coming = self._next_root_visit(root, wo.get("covers_to") or wo["visit_on"]) if wo else state["next_visit"]
        missed = self._missed_turn(task, pkg, root, member, start, back)
        if not missed and coming and (pkg["id"] != root["id"] or member.get("visit_rule") == "nth"):
            coming = self._later_visit(root, pkg, member, _plus(max(back, coming), -1)) or coming
        due = self.package_day(root, coming)
        in_turn = pkg["id"] == root["id"] and member.get("visit_rule") != "nth"
        return {**out, "due": due, "due_now": bool(due and due <= back), "choices": {"keep": due} if due else {},
                "owed_from": None if in_turn else missed,
                "only_keep": f"On the next visit of {root['name']}" + (
                    f": it missed its turn on {date_text(missed, 'exact')}." if missed else ".")}

    def _missed_turn(self, task: dict, pkg: dict, root: dict, member: dict, start: str, back: str) -> str | None:
        """The first of a packaged task's own visits that went by while it was out, not done since; None
        when it missed none (or its package is by operating hours, or counted from its last visit:
        those waited for it)."""
        if root.get("unit") == "hours" or root["timing"] != "fixed":
            return None
        cad = self._cadence(pkg)
        nth = int(member.get("every_nth") or 1) if member.get("visit_rule") == "nth" else 1
        spans, covered = self._pause_spans(root), self.covered_marks(root)  # one covered wasn't missed
        for day in cad.dates(max(start, task.get("start") or start), _plus(back, -1)):
            on = day.isoformat()
            if (cad.number(day) - 1) % nth == 0 and self._in_season(pkg, on) and on not in covered \
                    and not (task.get("last_done") and task["last_done"] >= on) \
                    and not any(a <= on and (b is None or on < b) for a, b, _ in spans):
                return on
        return None

    def return_dates(self, target_id, choice=None, tasks=None) -> dict | None:
        """What a return sets, checked before anything is written: service.dates_set's payload, or None when
        every date stays. ``choice``: for all of them (carry on moves every calendar task's date on; start
        again is for those that came due meanwhile); ``tasks``: {task id: choice}, its own."""
        choice = choice or "keep"
        own = tasks or {}
        if not isinstance(own, dict):
            raise Invalid("tasks is {task id: keep, carry_on or restart}.")
        for value in (choice, *own.values()):
            if value not in CHOICES:
                raise Invalid("Each task keeps its date (keep), carries on (carry_on: the time out doesn't count) or "
                              "starts again (restart).")
        node, entry, back = self._out_now(target_id)
        rows = [] if back is None else self._return_rows(node, entry["from"], back)
        stray = set(own) - {r["task_id"] for r in rows}
        if stray:
            raise Invalid(f"{len(stray)} of the tasks named isn't on {node['name']} or inside it.")
        sets = []
        for r in rows:
            picked = own.get(r["task_id"])
            if picked not in (None, "keep") and r["only_keep"]:
                raise Invalid(f"{r['name']} keeps its date. {r['only_keep']}")
            what = picked or (choice if choice != "restart" or r["due_now"] else "keep")
            if what != "keep" and not r["only_keep"]:
                due = r["set"][what]
                if due != r["due"] or what == "restart":
                    sets.append({"task_id": r["task_id"], "choice": what, "was": r["due"], "due": due}
                                | ({"work_order_id": r["work_order"]["id"]} if r["work_order"] else {}))
            elif r["owed_from"]:
                sets.append({"task_id": r["task_id"], "choice": "keep", "was": r["due"], "due": r["due"],
                             "owed_from": r["owed_from"]})
        if not sets:
            return None
        return {"id": node["id"], "on": self.today(), "by": self.actor, "out": {"from": entry["from"], "to": back},
                "tasks": sets}
