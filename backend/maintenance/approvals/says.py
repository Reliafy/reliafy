"""A change in words, a line for each thing it changes: what those asked to approve it read, and what the
draft holding it is called. "“Grease the bearings”: every 3 months, was every month"."""

from __future__ import annotations

from datetime import date

from backend.maintenance.approvals.rules import joined
from backend.maintenance.plan_dates import WORDS as COUNTS_FROM
from backend.maintenance.plans import OFTEN
from backend.maintenance.rcm_decisions import CONSEQUENCE_OPTIONS

MOST = 100  # lines said of one change; the rest are counted
_THINGS = {"Task": "task", "WorkPackage": "package", "FailureMode": "failure mode", "Position": "position",
           "Location": "location", "Item": "item", "Function": "function", "FunctionalFailure": "functional failure",
           "MeasurementPoint": "measurement point", "OperatingPlan": "operating plan", "WorkOrder": "job"}
# A field as people know it; one not here is said as it's stored.
_FIELDS = {"trade": "who may do it", "checklist": "steps", "checklist_answers": "steps", "text": "name", "outcome": "kind of task", "cost": "cost",
           "resources": "what it needs", "tolerance": "window", "tolerance_unit": "window", "source": "where it comes from",
           "decision": "decision", "last_done": "last done", "first_due": "first due date", "notice_days": "notice",
           "rule": "calendar rule", "non_working": "what a non-working day does"}


_CONSEQUENCES = {c["id"]: c["label"] for c in CONSEQUENCE_OPTIONS}
MOST_MEMBERS = 4  # of a package's tasks, said one by one


def long_day(day: str | None) -> str:
    """"3 Jan 2027"."""
    if not day:
        return ""
    d = date.fromisoformat(str(day)[:10])
    return f"{d.day} {d.strftime('%b %Y')}"


def plan_lines(trial) -> list[str]:
    """What a trial of some plan changes did (plan_drafts.Trial), a line each, the tasks and packages first."""
    from backend.maintenance.plan_drafts import _HAPPENED, _fields, _name_of

    live, copy = trial.live, trial.copy
    first: list[str] = []
    rest: list[str] = []
    said, noted = set(), trial.noted()
    for nid in trial.touched():
        if nid in noted:
            report = live.s.node(live.org, nid)
            rest.append(f"Proposed on failure report #{report['number']} “{_name_of(report)}”")
            continue
        was, now = live.s.node(live.org, nid), copy.s.node(copy.org, nid)
        node = now or was
        if node is None or node["label"] in _HAPPENED:
            continue
        line = _line(copy, was, now, _name_of(node), _fields)
        if line:
            said.add(nid)
            (first if node["label"] in ("Task", "WorkPackage") else rest).append(line)
    for link in _links(trial, said, _name_of):
        rest.append(link)
    rest += _taken_off(trial)
    lines = first + rest
    return lines if len(lines) <= MOST else [*lines[:MOST - 1], f"and {len(lines) - MOST + 1} more changes"]


def edit_words(trial, node_id: str) -> str | None:
    """What some plan changes make of one record there already, without its name: "every 6 months, was every
    3 months". None when they leave it as it is, make it or delete it."""
    from backend.maintenance.plan_drafts import _fields, _name_of

    was, now = trial.live.s.node(trial.live.org, node_id), trial.copy.s.node(trial.copy.org, node_id)
    if not was or not now:
        return None
    line, named = _line(trial.copy, was, now, _name_of(now), _fields), f"“{_name_of(now)}”: "
    return line[len(named):] if line and line.startswith(named) else None


def _line(m, was: dict | None, now: dict | None, name: str, fields_of) -> str | None:
    label = (now or was or {})["label"]
    thing = _THINGS.get(label, "")
    if was is None:
        often = m._often_words(label, fields_of(now)) if label in OFTEN else None
        return f"New {thing or label.lower()} “{name}”" + (f": {often}" if often else "")
    if now is None:
        return f"“{name}” deleted"
    if bool(was.get("retired")) != bool(now.get("retired")):
        what = "the plan" if label in ("Task", "WorkPackage") else "use"
        return f"“{name}” taken {'off' if what == 'the plan' else 'out of'} {what}" if now.get("retired") else f"“{name}” put back"
    before, after = fields_of(was), fields_of(now)
    changed = [k for k in {**before, **after} if before.get(k) != after.get(k)]
    if not changed:
        return None
    out, how = [], [k for k in changed if k in OFTEN.get(label, ())]
    if how:
        new, old = m._often_words(label, after), m._often_words(label, before)
        out.append(f"{new or 'no interval'}, was {old or 'none'}" if new != old else "its timing")
    if "name" in changed:
        out.append(f"called that, was “{before.get('name')}”")
    if "counts_from" in changed:
        out.append(f"the next one counts from {COUNTS_FROM[after.get('counts_from') or 'done'].lower()}")
    if "limit_accepted" in changed:
        out.append("may be done later than its own limit" if after.get("limit_accepted") else "no later than its own limit again")
    if "consequence" in changed:
        new, old = (_CONSEQUENCES.get(side.get("consequence"), "none").lower() for side in (after, before))
        out.append(f"consequence {new}, was {old}")
    if "members" in changed:
        out += _members(m, before.get("members") or [], after.get("members") or [])
    others = dict.fromkeys(_FIELDS.get(k) or k.replace("_", " ") for k in changed
                           if k not in how and k not in ("name", "counts_from", "limit_accepted", "members", "consequence")
                           and not k.endswith("_id"))
    if others:
        out.append(f"{joined(list(others))} changed")
    return f"“{name}”: {'; '.join(out)}" if out else f"“{name}” changed"


def _members(m, before: list[dict], after: list[dict]) -> list[str]:
    """What changed among a package's tasks: put in, taken out, or on other visits of it."""
    from backend.maintenance.task_impact import _visits_text

    was, now = ({x["task_id"]: x for x in side} for side in (before, after))
    out = []
    for tid in {**was, **now}:
        if was.get(tid) == now.get(tid):
            continue
        name = f"“{(m.s.node(m.org, tid, 'Task') or {}).get('name') or 'a task'}”"
        if tid not in now:
            out.append(f"{name} taken out")
            continue
        on, old = (_visits_text(int(x.get("every_nth") or 1)) if x else None for x in (now[tid], was.get(tid)))
        out.append(f"{name} put in, on {on}" if old is None else f"{name} on {on}, was {old}" if on != old else
                   f"what {name} takes the place of")
    return out if len(out) <= MOST_MEMBERS else [*out[:MOST_MEMBERS - 1], f"{len(out) - MOST_MEMBERS + 1} more of its tasks changed"]


def _taken_off(trial) -> list[str]:
    """The tasks whose line comes off an open job, but one whose visit is skipped by it: that asks for itself."""
    skipped = {t for a in trial.copy.asks if a["kind"] == "skip_visit" for t in a.get("task_ids") or []}
    return [f"“{e['payload']['name']}” taken off job #{trial.live.s.node(trial.live.org, e['payload']['id'])['number']}"
            for e in trial.copy.s.log.since(0) if e["type"] == "work_order.line_taken_off"
            and e["payload"]["task_id"] not in skipped]


def _links(trial, said: set, name_of) -> list[str]:
    """The links made or taken off between things there already that nothing else is said of."""
    import json

    live, copy, out = trial.live, trial.copy, []
    for link, there in trial.links().items():
        kind, src, dst = json.loads(link)
        now = copy.s.edge(copy.org, kind, src, dst) is not None
        ends = [live.s.node(live.org, x) for x in (src, dst)]
        if there == now or src in said or dst in said or any(n["label"] not in _THINGS for n in ends):
            continue
        out.append(f"“{name_of(ends[1])}” {'put with' if now else 'taken from'} “{name_of(ends[0])}”")
    return out
