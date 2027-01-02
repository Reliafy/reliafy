"""A corrective action that changes the maintenance plan (Dec 2026).

An action on a failure report is often not a job but a change to the plan: do a task more often, add one,
or decide the failure mode again. It's kept on the action as a proposal, in the shape
``task_impact`` takes a change in, so what it touches can be read before it's made. Making it uses the
operation the change has anywhere else, and the action then says when it was made, by whom, and how the
task stands now: the report shows what came of it.

A proposal is tried on a throwaway copy when it's written, so one the plan would refuse is never kept; it's
tried again when it's made, as the plan may have changed since.
"""

from __future__ import annotations

import functools

from backend.maintenance import rcm_decisions, task_impact
from backend.maintenance.core.errors import Invalid, NotFound
from backend.maintenance.core.helpers import shortened
from backend.maintenance.core.limits import SHORT_TEXT
from backend.maintenance.decision_timing import words
from backend.maintenance.projectors.failure_reports import _report_history, _report_line
from backend.maintenance.store import GraphStore

#: What a proposal can change: a task's timing, a failure mode's tasks (a new one) or its decision.
_KINDS = {"interval": "A new interval", "task": "A new task", "decision": "A new decision"}


def _alone(fn):
    """From its checks to its events with nothing between, as every change to a failure report is made."""
    @functools.wraps(fn)
    def run(self, *args, **kwargs):
        with self.s.exclusive():
            self._memo.clear()  # anything read before the wait may be out of date
            return fn(self, *args, **kwargs)
    return run


def _kind(change: dict) -> str:
    """Which of the three a change is. Refuses the changes that aren't for a report to propose."""
    task_impact._given(change)
    extra = [k for k in ("proposal_id", "package", "take_off", "reason") if change.get(k)]
    if extra:
        raise Invalid(f"A report's change to the plan doesn't take {', '.join(extra)}.")
    if change.get("retire"):
        raise Invalid("A report proposes a new timing, a new task or a new decision. To stop a task, decide its "
                      "failure mode again, or retire it on the task.")
    if change.get("add_task") is not None:
        return "task"
    if change.get("decision") is not None:
        return "decision"
    if change.get("task_id"):
        return "interval"
    raise Invalid("Say what changes: a task_id with its new timing ({task_id, interval, unit}), a new task for a "
                  "failure mode ({failure_mode_id, add_task: {name, outcome, interval, unit}}) or a new decision "
                  "({failure_mode_id, decision}).")


def _outcome_words(fm: dict, tasks: list[dict]) -> str:
    """A failure mode's decision in words: its tasks and how often, else what was decided."""
    if tasks:
        return "; ".join(", ".join(x for x in (t["name"], words(t)) if x) for t in tasks)
    if fm.get("outcome"):
        return next((o["label"] for o in rcm_decisions.OUTCOME_OPTIONS if o["id"] == fm["outcome"]), fm["outcome"])
    return "Not decided"


class ReportPlanOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: a corrective action that changes the plan."""

    def _report_action(self, r: dict, action_id: str) -> dict:
        action = next((a for a in r.get("actions") or [] if a["id"] == action_id), None)
        if action is None:
            raise NotFound(f"CorrectiveAction {action_id}")
        return action

    def _proposal_about(self, change: dict, kind: str, r: dict) -> dict:
        """What a change is about: the task or failure mode, on the report's position, above it or inside it."""
        if kind == "interval":
            node = self._get(change["task_id"], "Task")
            on = self.s.out(self.org, node["id"], "ON")
            where, name = on[0]["id"] if on else None, node["name"]
            if where == r.get("item_id"):  # a task that follows the item the report is about
                where = r["position_id"]
        else:
            if not change.get("failure_mode_id"):
                raise Invalid("Say which failure mode it's for (failure_mode_id): a task or a decision answers one.")
            node, position = self._live_mode(change["failure_mode_id"])
            where, name = position["id"], node["text"]
        here = r["position_id"]
        if where != here and (where is None or here not in self._ancestor_ids(where)) \
                and where not in self._ancestor_ids(here):
            raise Invalid(f"{name} isn't at the report's position, above it or inside it.")
        return {"id": node["id"], "name": name}

    def _plan_words(self, kind: str, about: dict) -> str:
        """How the thing a change is about stands on this graph, in words."""
        if kind == "interval":
            return words(self._get(about["id"], "Task"))
        return _outcome_words(self._get(about["id"], "FailureMode"), self._mode_tasks(about["id"]))

    @_alone
    def propose_plan_change(self, report_id: str, change: dict, action_id: str | None = None, what: str = "",
                            owner="", due=None, by=None) -> dict:
        """A change to the plan as a corrective action on an open report: change is a task's new timing
        ({task_id, interval, unit, rule...}), a new task for a failure mode ({failure_mode_id, add_task:
        {name, outcome, interval, unit...}}) or a new decision ({failure_mode_id, consequence?, decision}).
        On the action named (action_id), else on a new one (what; default the change in words). Nothing in
        the plan changes until it's made (:meth:`make_plan_change`). Returns the report."""
        r = self._open_report(report_id)
        kind = _kind(change)
        about = self._proposal_about(change, kind, r)
        action = self._report_action(r, action_id) if action_id else None
        if action and action["status"] != "open":
            raise Invalid(f"That action is {action['status']}. Reopen it first, or add another action.")
        if action and (action.get("plan") or {}).get("made"):
            raise Invalid("The change on that action has been made already. Add another action for a further change.")
        tried = task_impact.copy_of(self)
        was, had = tried._plan_words(kind, about), {t["id"] for t in tried._mode_tasks(about["id"])} if kind == "task" else set()
        task_impact.make(tried, change)
        tried._memo.clear()
        to = tried._plan_words(kind, about)
        if to == was and kind != "decision":
            raise Invalid(f"{about['name']} is {was} already: nothing would change.")
        if kind == "task":
            to = "; ".join(f"{t['name']}, {words(t)}" for t in tried._mode_tasks(about["id"]) if t["id"] not in had)
        said = what or f"{about['name']}: {to}"
        if action is None:
            before = {a["id"] for a in r.get("actions") or []}
            self.add_corrective_action(report_id, shortened(said, SHORT_TEXT)[0], owner, due, by=by)
            action = next(a for a in self._get(report_id, "FailureReport")["actions"] if a["id"] not in before)
        self._emit("failure_report.plan_proposed", {
            "id": report_id, "action_id": action["id"], "kind": kind, "change": change, "about": about, "from": was,
            "to": to, **self._report_stamp(by)})
        return self.failure_report(report_id)

    @_alone
    def withdraw_plan_change(self, report_id: str, action_id: str, by=None) -> dict:
        """Take a proposed change off its action; the action stays. Not once it's been made."""
        r = self._open_report(report_id)
        plan = self._report_action(r, action_id).get("plan")
        if not plan:
            return self.failure_report(report_id)
        if plan.get("made"):
            raise Invalid("That change has been made. Change the task again, or drop the action.")
        self._emit("failure_report.plan_withdrawn", {"id": report_id, "action_id": action_id, **self._report_stamp(by)})
        return self.failure_report(report_id)

    @_alone
    def make_plan_change(self, report_id: str, action_id: str, by=None, change: dict | None = None) -> dict:
        """Make the change an action proposes, with the operation it has anywhere else (checked on a copy first,
        so it's all made or none of it). Read ``task_impact`` with the action's plan.change to see what it
        touches, and settle_task for its package and open work orders after. ``change``: refused unless it's
        still the one the action proposes (one that waited for approval). Returns the report."""
        r = self._open_report(report_id)
        action = self._report_action(r, action_id)
        plan = action.get("plan")
        if not plan:
            raise Invalid("That action doesn't propose a change to the plan.")
        if plan.get("made"):
            raise Invalid("That change has been made already.")
        if action["status"] != "open":
            raise Invalid(f"That action is {action['status']}. Reopen it first, then make its change.")
        if change is not None and change != plan["change"]:
            raise Invalid(f"The action proposes something else now: {_about_line(plan)}. Look at it, and make that if "
                          "it's wanted.")
        kind, about, change = plan["kind"], plan["about"], plan["change"]
        task_impact.make(task_impact.copy_of(self), change)
        was = {t["id"] for t in self._mode_tasks(about["id"])} if kind != "interval" else set()
        task_impact.make(self, change)
        self._memo.clear()
        if kind == "interval":
            tasks = [about["id"]]
        else:
            now = [t["id"] for t in self._mode_tasks(about["id"])]
            tasks = [tid for tid in now if tid not in was] if kind == "task" else now
        self._emit("failure_report.plan_made", {"id": report_id, "action_id": action_id, "task_ids": tasks,
                                                **self._report_stamp(by)})
        return self.with_package_fit(self.failure_report(report_id), *tasks)

    def with_what_it_proposes(self, report_id: str, action_id: str, args: dict) -> dict:
        """``args`` for make_plan_change, with the ``change`` the action proposes now: kept while it waits for
        approval, as somebody can put another in its place."""
        report = self.s.node(self.org, report_id, "FailureReport") or {}
        plan = next((a.get("plan") for a in report.get("actions") or [] if a["id"] == action_id), None)
        return {**args, "change": plan["change"]} if plan else args

    def _action_plan_view(self, plan: dict) -> dict:
        """An action's change to the plan as it's read: proposed or made, what it's about, from and to in
        words; once made, how each of its tasks stands now (how often, when it was last done, retired)."""
        out = {**plan, "label": _KINDS[plan["kind"]], "state": "made" if plan.get("made") else "proposed"}
        if not plan.get("made"):
            node = self.s.node(self.org, plan["about"]["id"])
            out["gone"] = node is None or bool(node.get("retired"))
            out["from"] = plan["from"] if out["gone"] else self._plan_words(plan["kind"], plan["about"])
            return out
        tasks = []
        for tid in plan["made"]["task_ids"]:
            t = self.s.node(self.org, tid, "Task")
            if t:
                # Really done: a new item fitted counts a task from that day, and nobody did it.
                done = self._last_real_doing(t)[0] if self._renewed_by_fit(t) else t.get("last_done")
                tasks.append({"id": tid, "name": t["name"], "how_often": words(t), "last_done": done,
                              "done_since": bool(done and done > plan["made"]["on"]),
                              "retired": bool(t.get("retired"))})
        return {**out, "tasks": tasks}


# ---- projectors: kept on the action, on the report's node ----------------------------------------

def _on_action(s: GraphStore, org: str, p: dict, change, line) -> None:
    r = s.node(org, p["id"])
    actions, said = [], ""
    for a in r.get("actions") or []:
        a = dict(a)
        if a["id"] == p["action_id"]:
            said = line(a)
            change(a)
        actions.append(a)
    s.patch_node(org, p["id"], {"actions": actions, "history": _report_history(r, p, said)})


def _about_line(plan: dict) -> str:
    return f"{plan['about']['name']}: {plan['to']}"


def _plan_proposed(s: GraphStore, org: str, p: dict) -> None:
    plan = {k: p[k] for k in ("kind", "change", "about", "from", "to")} | {
        "proposed": {"on": p["on"], "by": p["by"]}, "made": None}
    _on_action(s, org, p, lambda a: a.update(plan=plan), lambda a: _report_line("Plan change proposed", _about_line(plan)))


def _plan_withdrawn(s: GraphStore, org: str, p: dict) -> None:
    _on_action(s, org, p, lambda a: a.pop("plan", None),
               lambda a: _report_line("Plan change taken back", _about_line(a["plan"])))


def _plan_made(s: GraphStore, org: str, p: dict) -> None:
    made = {"on": p["on"], "by": p["by"], "task_ids": list(p["task_ids"])}
    _on_action(s, org, p, lambda a: a.update(plan={**a["plan"], "made": made}),
               lambda a: _report_line("Plan changed", _about_line(a["plan"])))


PROJECTORS = {
    "failure_report.plan_proposed": _plan_proposed,
    "failure_report.plan_withdrawn": _plan_withdrawn,
    "failure_report.plan_made": _plan_made,
}
