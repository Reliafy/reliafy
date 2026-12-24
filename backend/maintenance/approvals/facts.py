"""What a rule is judged on: a change's context, as its caller gives it, with what the workspace
already knows added (the task's source, its failure modes' consequences, where things are).

A caller says what it touches and what it can't be looked up for: a deferral's days, a cost. Anything
left out is looked up where it can be, so forgetting to say a task is required by law doesn't let it
through. The context's keys, all optional:

* ``position_ids``, ``location_ids``, ``item_ids``, ``task_ids``, ``package_ids``, ``work_order_ids``:
  what the change touches. Something new isn't in the workspace yet: give what it goes on or inside.
* ``kinds``: other kinds of change it also is (:mod:`kinds`), for one made of several.
* ``sources``, ``consequences``: of tasks not in the workspace yet, or before the change.
* ``cost`` (one amount) or ``costs`` (several, added up).
* ``private_labour``: with a job's ``cost``, its hours at private rates (assigned.private_labour), which that
  cost leaves out. No rate and no figure: :func:`judged_cost` has them priced.
* ``deferred_days``, ``past_limit``, ``job_type``.
* ``author_ids``: who made the change, when that isn't (only) whoever asks. None of them can approve
  their own.
* ``says``: the change in words, a line each ("Every 3 months, was every month"), for those asked to
  read. It is shown on the request and no rule goes by it.
"""

from __future__ import annotations

import math

from backend.maintenance import people as _people
from backend.maintenance import rcm_decisions
from backend.maintenance.approvals import kinds as _kinds
from backend.maintenance.core.errors import Invalid

STATUTORY = "statutory"  # a task's source when a law or standard asks for it (terms.TASK_SOURCES)
MAX_IDS = 5000  # of each kind of thing one change may name

IDS = ("position_ids", "location_ids", "item_ids", "task_ids", "package_ids", "work_order_ids")


def _ids(context: dict, key: str) -> list[str]:
    value = context.get(key)
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple, set)):
        raise Invalid(f"{key} is a list of ids.")
    found = sorted({str(v) for v in value if v})
    if len(found) > MAX_IDS:
        raise Invalid(f"One change can touch at most {MAX_IDS:,} things. Split it into smaller ones.")
    return found


def _amount(value) -> float | None:
    """A cost as one number: a number, or several added up. A cost before and after a change ({was, now})
    counts at the higher, so making something dear cheap is as big a change as the other way round.
    None when there's none to go by."""
    if value is None or isinstance(value, (bool, str)):
        return None
    if isinstance(value, dict) and "now" in value:
        return max((c for c in (_amount(value["now"]), _amount(value.get("was"))) if c is not None), default=None)
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, (list, tuple)):
        parts = [_amount(v) for v in value]
        known = [p for p in parts if p is not None]
        return sum(known) if known else None
    return float(value) if math.isfinite(float(value)) else None


def _task_facts(m, task: dict) -> tuple[bool, bool]:
    """Whether a task is required by law, and whether a failure it prevents could hurt someone or
    the environment."""
    serious = any(rcm_decisions.mode_consequence(fm)[1] in rcm_decisions.SERIOUS
                  for fm in m.s.out(m.org, task["id"], "MITIGATES"))
    return task.get("source") == STATUTORY, serious


def _above(m, node: dict) -> set[str]:
    """A position, location or item and everything it's in: the positions above it (through the item
    it's part of, where that's fitted) and the places they're at."""
    out: set[str] = set()
    here: dict | None = node
    while here is not None and here["id"] not in out:
        out.add(here["id"])
        if here["label"] == "Item":
            fitment = m._current_fitment_of_item(here["id"])
            here = (m.s.out(m.org, fitment["id"], "AT") or [None])[0] if fitment else None
        else:
            here = m._parent(here["id"])
    place = node if node["label"] == "Location" else m._located(node["id"])[0]
    if place is not None:
        out.add(place["id"])
        out.update(p["id"] for p in m._location_path(place["id"]))
    return out


def _things(m, context: dict) -> tuple[list[dict], list[dict], list[dict]]:
    """(tasks, jobs, what they and the rest are on) of a context, read from the workspace."""
    def read(key: str, label: str) -> list[dict]:
        return [n for n in (m.s.node(m.org, i, label) for i in _ids(context, key)) if n]

    tasks = {t["id"]: t for t in read("task_ids", "Task")}
    jobs = read("work_order_ids", "WorkOrder")
    places = read("position_ids", "Position") + read("location_ids", "Location") + read("item_ids", "Item")
    for pkg in read("package_ids", "WorkPackage"):
        home = m._package_subject(pkg)
        places += [home] if home else []
        for part in m._package_tree(pkg):
            for member in part.get("members") or []:
                task = m.s.node(m.org, member["task_id"], "Task")
                if task and not task.get("retired"):
                    tasks[task["id"]] = task
    for job in jobs:
        tasks.update({t["id"]: t for t in m.s.out(m.org, job["id"], "FOR") if t["label"] == "Task"})
    for thing in [*tasks.values(), *jobs]:
        places += m.s.out(m.org, thing["id"], "ON")
    return list(tasks.values()), jobs, places


def about_a_job(facts: dict) -> bool:
    """Whether what a change costs is what a job has cost, which can have hours at private rates in it."""
    return "close_job" in facts["kinds"] or bool(facts.get("job_type"))


def judged_cost(m, facts: dict, context: dict, made_up: bool = False) -> float | None:
    """What a rule that starts at a cost is matched on: the cost the facts say, and the job's hours at private
    rates that it leaves out. Everyone reads the facts, so this goes nowhere but into the matching.
    ``made_up``: a change somebody is trying, whose own figures are taken as they are."""
    if facts["cost"] is None:
        return None
    given = not all(_amount(context.get(k)) is None for k in ("cost", "costs"))
    if given:
        lines = [] if made_up else context.get("private_labour") or []
    else:
        lines = [x for id in _ids(context, "work_order_ids") if m.s.node(m.org, id, "WorkOrder") for x in m.private_labour(id)]
    return round(facts["cost"] + _people.private_cost(m.org, lines), 2)


def facts_of(m, kind_id: str, context: dict | None) -> dict:
    """A change's facts: ``kinds`` (what it counts as, the one asked first), ``at`` (every asset and
    place it is on or inside), ``by_law``, ``safety`` (or environmental), ``cost``, ``deferred_days``,
    ``past_limit`` and ``job_type``."""
    if kind_id not in _kinds.KINDS:
        raise Invalid(f"No kind of change {str(kind_id)[:60]!r}. Use one of: {', '.join(_kinds.KINDS)}.")
    context = context or {}
    if not isinstance(context, dict):
        raise Invalid("The context says what the change touches: an object such as {\"task_ids\": [...]}.")
    tasks, jobs, places = _things(m, context)
    law = STATUTORY in (context.get("sources") or [])
    safety = bool(set(context.get("consequences") or []) & set(rcm_decisions.SERIOUS))
    for task in tasks:
        by_law, serious = _task_facts(m, task)
        law, safety = law or by_law, safety or serious
    at: set[str] = set()
    for node in {p["id"]: p for p in places}.values():
        if node["id"] not in at:
            at |= _above(m, node)
    cost = _amount(context.get("cost"))
    if cost is None:
        cost = _amount(context.get("costs"))
    if cost is None and jobs:
        cost = sum(m.cost_for_everyone(j["id"]) for j in jobs)
    days = _amount(context.get("deferred_days"))
    kinds: list[str] = []
    facts = {"kinds": kinds, "at": sorted(at), "by_law": law, "safety": safety, "cost": cost,
             "deferred_days": None if days is None else int(days), "past_limit": bool(context.get("past_limit"))
             or kind_id == "past_limit",
             "job_type": context.get("job_type") or (jobs[0].get("type") if jobs else None)}
    queue = [kind_id] + [k for k in context.get("kinds") or [] if k in _kinds.KINDS]
    while queue:
        kind = queue.pop(0)
        if kind not in kinds:
            kinds.append(kind)
            queue += _kinds.KINDS[kind].also(facts)
    return facts
