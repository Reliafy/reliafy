"""Helpers of the maintenance MCP tool that stand on their own: wording an answer for
an agent, and using a calculated interval as the task card's "Use" does.

The area functions (backend/maintenance/mcp_tools/actions/) and what they share
(mcp_tools/shared.py) use these; ``backend.maintenance.mcp_tools`` exposes every name here too.
"""

from backend.optional import noted
from backend.maintenance.approvals import gate


def _d(value, default):
    return default if value is None else value


def _tree_row(row: dict) -> dict:
    """A tree sheet row keyed by list.tree's field names (path, item_id) or the sheet's headings."""
    from backend.maintenance import hierarchy

    heading = {field: h for field, h, _ in hierarchy.COLUMNS}
    return {heading.get(str(k), str(k)): "" if v is None else str(v) for k, v in row.items()}


# A record's label as the tools name it, with the argument its id goes in.
_LABELS = {
    "Position": ("position", "position_id"), "Function": ("function", "function_id"),
    "Standard": ("performance standard", "standard_id"),
    "FunctionalFailure": ("functional failure", "functional_failure_id"),
    "FailureMode": ("failure mode", "failure_mode_id"), "Task": ("task", "task_id"), "Item": ("item", "item_id"),
    "Location": ("location", "location_id"), "WorkOrder": ("work order", "work_order_id"),
    "Part": ("part", "part_id"), "MeasurementPoint": ("measurement point", "point_id"),
    "Fitment": ("fitment", "fitment_id"), "Reading": ("reading", "reading_id"),
    "ItemClass": ("item class", "item_class_id"), "Manufacturer": ("manufacturer", "manufacturer_id"),
    "Condition": ("condition", "condition_id"), "Document": ("document", "document_id"),
    "Photo": ("photo", "photo_id"), "Interface": ("connection", "interface_id"),
    "WorkPackage": ("work package", "package_id"),
    "RedundancyGroup": ("redundancy group", "group_id"),
    "FailureReport": ("failure report", "report_id"), "CorrectiveAction": ("corrective action", "action_id"),
}


def _not_found(err: KeyError, m) -> str:
    """What wasn't found, in words an agent can act on: the kind of record
    wanted, and what the id is instead when it's another kind (a function's
    id given as a functional failure's)."""
    said = str(err.args[0]) if err.args else ""
    label, _, rid = said.partition(" ")
    if label not in _LABELS or not rid:
        return "Not found in your maintenance workspace."
    want = _LABELS[label][0]
    msg = f"Not found: no {want} with id {rid} in your maintenance workspace."
    try:
        node = m.s.node(m.org, rid) if m is not None else None
    except Exception:  # noqa: BLE001 - the hint is a nicety; the error stands without it
        noted("maintenance.mcp_helpers._not_found")
        node = None
    if node is not None and node.get("label") in _LABELS:
        have, arg = _LABELS[node["label"]]
        msg += f" {rid} is a {have} ({arg})."
    elif label in ("Function", "Standard", "FunctionalFailure", "FailureMode"):
        msg += " RCM ids are in maintenance get.rcm."
    return msg


def _lean_rcm(value):
    """An RCM read for an agent, without the copies the app's table uses: a
    decision's tasks are the mode's tasks (kept once, on the mode), and a
    task's text is dropped when it's its name."""
    if isinstance(value, list):
        return [_lean_rcm(v) for v in value]
    if not isinstance(value, dict):
        return value
    out = {}
    for k, v in value.items():
        if k == "decision" and isinstance(v, dict) and "tasks" in value:
            v = {dk: dv for dk, dv in v.items() if dk != "tasks"}
        out[k] = _lean_rcm(v)
    if "text" in out and out.get("name") == out["text"] and "interval" in out:
        del out["text"]
    return out


# Each tool that does several things: the argument choosing what, and its table.
def _choice_words(choice: dict) -> str:
    """A move's needs-a-choice in words: each task, what it counts now and the
    measurements it could count at the new position."""
    out = []
    for t in choice.get("tasks") or []:
        now = t.get("measurement")
        counts = "nothing yet"
        if now:
            counts = now["name"] + " on " + ((now.get("on") or {}).get("name") or "?")
        there = ", ".join(c["name"] + " on " + ((c.get("on") or {}).get("name") or "?") + " (" + c["id"] + ")"
                          for c in t.get("choices") or [])
        out.append(f"Task {t['name']} ({t['task_id']}, by {t.get('unit')}) counts {counts}; there: "
                   + (there or "no counter in " + str(t.get("unit"))) + ".")
    tasks = choice.get("tasks") or []
    pick = next((t.get("suggested_point_id") for t in tasks if t.get("suggested_point_id")), None)
    example = (f"{{choice: 'switch', point_id: '{pick}'}}" if pick
               else "{choice: 'calendar', interval: 12, unit: 'months'}")
    out.append(f"Ask the user, then send it again with measurement, e.g. {example} or {{choice: 'keep'}} "
               "(one choice for all, or {task_id: choice}).")
    return " ".join(out)


# ---- a calculated interval used, as the task card's "Use" does --------------------------

_CALCULATOR = {"pf_interval": ("on_condition", "on_condition_interval", "P-F calculator", "check interval"),
               "ff_interval": ("failure_finding", "failure_finding_interval",
                                            "failure-finding calculator", "test interval")}


def _mode_clock(m, failure_mode_id, unit) -> dict:
    """{hours_per_day, clock} of the failure mode's position (running_clock: its duty, else 24 h a
    day) when ``unit`` is in running hours; {} otherwise, or with no failure mode."""
    from backend.services import running_clock

    if not failure_mode_id or not (running_clock.is_running_hours(unit) or running_clock.is_use(unit)):
        return {}
    try:
        position_id = m._live_mode(str(failure_mode_id))[1]["id"]
    except Exception:  # noqa: BLE001 - an unknown mode is refused where it's used
        noted("maintenance.mcp_helpers._mode_clock")
        return {}
    clock = running_clock.for_position(m, position_id)
    return {"hours_per_day": clock.hours_per_day, "clock": clock.to_dict()}


def rcm_apply_interval(m, failure_mode_id: str, task_id, action: str, inputs: dict, out: dict, owner_id) -> dict:
    """What maintenance rcm.interval_* with save_evidence does with its answer, as
    the app's "Use N" (RcmModeTasks.jsx useInterval): the task (task_id, else the
    mode's first task of the calculator's kind) takes the recommended interval;
    one line on how it was worked out goes at the end of the mode's notes and
    rationale; the calculation is saved as a strategy analysis and linked as
    evidence where the decision has none (a combination: on the task's member,
    when it has none of its own; every other member keeps its own). On a copy the analysis is
    only named: it's saved when the change is made for real (Maintenance.afterwards)."""
    from backend.maintenance.service import Invalid
    from backend.services import strategy_store

    outcome, kind, calculator, word = _CALCULATOR[action]
    mode = m.rcm_mode(failure_mode_id)
    tasks = mode.get("tasks") or []
    decision = mode.get("decision") or {}
    if task_id:
        task = next((t for t in tasks if t["id"] == task_id), None)
        if task is None:
            raise Invalid("That task doesn't serve this failure mode (task_id: one of the mode's tasks).")
    else:
        kind_of = {o.get("task_id"): o["outcome"] for o in decision.get("outcomes") or [] if o.get("task_id")}
        if decision.get("task_id") and not decision.get("outcomes"):
            kind_of[decision["task_id"]] = decision.get("outcome")
        task = next((t for t in tasks if (kind_of.get(t["id"]) or t.get("outcome")) == outcome), None)
        if task is None:
            raise Invalid(f"This failure mode has no {outcome.replace('_', ' ')} task to take the interval: decide it "
                          "(failure_modes.decide) or add one (failure_modes.add_task) first, or name task_id.")
    rec = out.get("recommended") or {}
    if not rec.get("value"):
        raise Invalid("The calculation gave no interval to use.")
    m.update_task(task["id"], interval=rec["value"], unit=rec["unit"])
    from datetime import date

    on = date.fromisoformat(str(m.today())[:10])
    when = f"{on.day} {on.strftime('%b %Y')}"
    line = f"Interval from the {calculator} ({when}): {out.get('summary') or ''}".strip()
    notes = str(mode.get("notes") or "").rstrip()
    m.update_failure_mode(failure_mode_id, notes=f"{notes}\n\n{line}" if notes else line)
    text = str(mode.get("text") or "Failure mode").strip()
    name = f"{text}: {word}" if len(text) + len(word) + 2 <= 120 else f"{text[:120 - len(word) - 3]}…: {word}"
    analysis = strategy_store.new_analysis(name, kind, inputs, owner_id)
    m.afterwards(lambda on: strategy_store.insert_analysis(_db_handle(), analysis))
    linked = False
    evidence = {"type": "strategy_analysis", "id": analysis.id}
    members = decision.get("outcomes") or []
    body, adopt = None, None
    if members:
        from backend.maintenance.rcm_decisions import task_evidence, with_task_evidence

        mine = next((o for o in members if o.get("task_id") == task["id"]), None)
        # The task's own working (an older record's decision-level one is its first task's only).
        if mine is not None and not task_evidence(decision, task["id"]):
            body = with_task_evidence(decision, task["id"], evidence)
    elif decision.get("outcome") and not decision.get("evidence") and decision.get("task_id") == task["id"]:
        body = {"outcome": decision["outcome"], "evidence": evidence}
        adopt = task["id"]  # the decision's own task, named so decide keeps it
    if body is not None:
        if decision.get("rtf_basis"):
            body["rtf_basis"] = decision["rtf_basis"]
        try:
            m.decide_failure_mode(failure_mode_id, decision=body, task_id=adopt)
            linked = True
        except Invalid:
            linked = False  # a decision the rules now refuse keeps its evidence as it was
    return m.with_package_fit(
        {"task_id": task["id"], "interval": rec["value"], "unit": rec["unit"], "notes_added": line,
         "analysis": {"id": None if gate.rehearsing(m) else analysis.id, "name": name, "kind": kind},
         "evidence_linked": linked}, task["id"])


def _db_handle():
    from backend.mcp_server import _db

    return _db()
