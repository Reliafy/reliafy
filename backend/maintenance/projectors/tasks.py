"""Projectors: tasks, operating plans, work orders, measurement points and readings."""

from __future__ import annotations

from datetime import date, timedelta

from backend.maintenance import how_often, task_season as _task_season
from backend.maintenance.checklist_answers import with_asks
from backend.maintenance.store import GraphStore
from backend.maintenance.core import meter_life as _meter_life
from backend.maintenance.core.dates_costs import add_interval
from backend.maintenance.core.measurements import _renew_task, _reread_tasks, _subject
from backend.maintenance.core.signed import signature
from backend.maintenance.imports.events import external_of
from backend.maintenance.projectors.notes import _ended_by, _flag, _note_entry


# A failure mode's RCM analysis, beyond what failure_mode.added carries.
# on_found (Nov 2026, optional): what's done when an on-condition or failure-finding check finds it.
_ANALYSIS = ("effects", "notes", "rtf_basis", "evidence", "decision_notes", "task_note", "hidden", "on_found")


# Task fields that only tasks added by hand (or edited since) carry: projected
# only when the payload has them, so older events give the same tasks.
_TASK_EXTRAS = ("source", "reference", "also_interval", "also_unit", "point_id", "instructions", "checklist",
               "trade", "while_stored", "include_positions")


def _subject_id(p: dict) -> str:
    """The node a task, work order or measurement point is on. Older events (and every
    position's since) name it by position_id; an item's or a location's carry
    subject: {kind, id}."""
    return p.get("position_id") or p["subject"]["id"]


def _task_added(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "Task", {
        "name": p["name"], "outcome": p.get("outcome"), "interval": p["interval"], "unit": p["unit"],
        "start": p["start"], "last_done": None,
    } | {k: p[k] for k in _TASK_EXTRAS if k in p} | external_of(p)
      # When it first falls due, when given (Nov 2026): it stands until the task is done.
      | ({"first_due": p["first_due"], "rescheduled_on": p["start"]} if p.get("first_due") else {}))
    s.put_edge(org, "ON", p["id"], _subject_id(p))
    # The failure modes it prevents: one (failure_mode_id, as always) and, since
    # a task could serve several, failure_mode_ids (older code reads the one).
    for mode in [p.get("failure_mode_id"), *(p.get("failure_mode_ids") or [])]:
        if mode:
            s.put_edge(org, "MITIGATES", p["id"], mode)


def _task_rescheduled(s: GraphStore, org: str, p: dict) -> None:
    """When a task next falls due, set by hand (Nov 2026): first_due, from which it goes every
    interval after; None goes back to counting from its start or last done. It stands until
    the task is done on or after the day it was set (``on``)."""
    s.patch_node(org, p["id"], {"first_due": p.get("first_due"), "rescheduled_on": p["on"]})


def _first_due(task: dict) -> str | None:
    """The date a task was set to fall due next (task.rescheduled, or a start given when it
    was made), while it stands: until the task is done on or after the day it was set."""
    due = task.get("first_due")
    if not due:
        return None
    done = task.get("last_done")
    if done and done >= (task.get("rescheduled_on") or task.get("start") or ""):
        return None
    return due


def _operating_plan_set(s: GraphStore, org: str, p: dict) -> None:
    """How a position runs from a date (Nov 2026; operating_plan.py): a plan with a background
    (all the time, a repeating week, a roster, a rate, runs only) and specific runs on top."""
    s.put_node(org, p["id"], "OperatingPlan", {
        "name": p.get("name", ""), "plan": p["plan"], "time_zone": p.get("time_zone"), "from": p["from"],
        "until": None, "notes": p.get("notes", ""), "created": p["on"]})
    s.put_edge(org, "RUNS_TO", p["position_id"], p["id"])


def _operating_plan_ended(s: GraphStore, org: str, p: dict) -> None:
    """A plan stops applying from a date (it stays in the history: the past isn't rewritten)."""
    s.patch_node(org, p["id"], {"until": p["until"]})


def _task_rule_set(s: GraphStore, org: str, p: dict) -> None:
    """A task's "how often" pattern (Nov 2026; how_often.py): the first Saturday of every
    month, the first Tuesday of November every year. None clears it (its interval alone)."""
    s.patch_node(org, p["task_id"], {"rule": p.get("rule")})


#: How far ahead a task at shutdowns looks for its shutdown (none in that time: no date).
SHUTDOWN_LOOKAHEAD_DAYS = 10 * 366


def _rule_due(task: dict, m=None) -> str | None:
    """A task's next date on its rule: the first after it was last done; else the date it
    was set to fall due; else the first on or after the day it was made. At shutdowns
    (``m`` needed): the first planned shutdown of its position once its interval has passed
    since it was last done (or made)."""
    rule = task["rule"]
    done = task.get("last_done")
    first = _first_due(task)
    if rule["kind"] == "shutdowns":
        from backend.maintenance.shutdowns import shutdown_dates

        subject = _subject(m.s, m.org, task) if m is not None else None
        if subject is None:
            return None
        ready = first or add_interval(done or task["start"], rule["every"], rule["unit"])
        if ready is None:
            return None
        until = (date.fromisoformat(ready) + timedelta(days=SHUTDOWN_LOOKAHEAD_DAYS)).isoformat()
        shuts = shutdown_dates(m, subject["id"], ready, until)
        return shuts[0]["on"] if shuts else None
    if first:
        return first
    if task.get("season") or task.get("excluding"):
        # Out of season or on an excluded date: the next of its dates that's in (task_season.py).
        rec = _task_season.with_limits(how_often.recurrence(rule, task["start"]), task)
        found = rec.after(done) if done else rec.on_or_after(task["start"])
        return found.isoformat() if found else None
    cad = how_often.cadence(rule, task["start"])
    found = cad.after(done) if done else cad.on_or_after(task["start"])
    return found.isoformat() if found else None


def _task_updated(s: GraphStore, org: str, p: dict) -> None:
    changes = dict(p["changes"])
    if "failure_mode_id" in changes:
        # Linked to a failure mode (or unlinked: None), not a field. This is
        # "the only link": every other link of the task goes, as it always has.
        mode = changes.pop("failure_mode_id")
        for old in s.out(org, p["id"], "MITIGATES"):
            s.delete_edge(org, "MITIGATES", p["id"], old["id"])
        if mode:
            s.put_edge(org, "MITIGATES", p["id"], mode)
    if "last_done" in changes:
        # Given by somebody (or an import), so it stands as a doing on a day an item was fitted too (restart.py).
        changes["last_done_given"] = changes["last_done"]
    s.patch_node(org, p["id"], changes)


# A task serving one more failure mode (its other links kept), or one fewer.
# The edge id comes from its ends, so linking twice or replaying is the same edge.

def _failure_mode_outcomes_set(s: GraphStore, org: str, p: dict) -> None:
    # A member's own evidence ({type, id}, optional: added Nov 2026) rides along when given,
    # and what's done when its check finds it (on_found, optional: added Nov 2026).
    s.patch_node(org, p["id"], {"outcomes": [{"outcome": o["outcome"], "task_id": o.get("task_id")}
                                             | ({"evidence": o["evidence"]} if o.get("evidence") else {})
                                             | ({"on_found": o["on_found"]} if o.get("on_found") else {})
                                             for o in p.get("outcomes") or []] or None})


def _task_linked(s: GraphStore, org: str, p: dict) -> None:
    s.put_edge(org, "MITIGATES", p["id"], p["failure_mode_id"])


def _task_unlinked(s: GraphStore, org: str, p: dict) -> None:
    s.delete_edge(org, "MITIGATES", p["id"], p["failure_mode_id"])


def _task_trigger_set(s: GraphStore, org: str, p: dict) -> None:
    """task.trigger_set (Nov 2026): what raises the task's work order besides (or
    instead of) its interval. trigger is {kind: reading, point_id, above | below}
    (a reading on a condition point past a limit), {kind: event, event_type, note}
    (a named event logged on its position or one above it), each with
    with_interval true when the interval still runs too; None clears it. A
    reading trigger also links the task to the point it watches (WATCHES)."""
    for point in s.out(org, p["id"], "WATCHES"):
        s.delete_edge(org, "WATCHES", p["id"], point["id"])
    trigger = p.get("trigger")
    s.patch_node(org, p["id"], {"trigger": dict(trigger) if trigger else None})
    if trigger and trigger.get("kind") == "reading":
        s.put_edge(org, "WATCHES", p["id"], trigger["point_id"])


def _task_resources_set(s: GraphStore, org: str, p: dict) -> None:
    """task.resources_set (Nov 2026): the task's logistic support record (LSA), what
    doing it needs: labour [{trade, people, hours}], tools [{name, qty, note,
    point_id}], spares [{part_id, name, qty}], consumables [{name, qty, unit,
    cost}], access {downtime_hours, permits, isolation, access_equipment}, method
    and duration_hours. The payload is the whole record: a key missing or null is
    none, and resources null clears the lot."""
    record = {k: v for k, v in (p.get("resources") or {}).items() if v not in (None, "", [], {})}
    s.patch_node(org, p["id"], {"resources": record or None})


def _position_event_logged(s: GraphStore, org: str, p: dict) -> None:
    """position.event_logged (Nov 2026): something happened at a position (a storm,
    a lightning strike, an overflow), kept as its history. The work orders it
    raised are their own work_order.opened events."""
    s.put_node(org, p["id"], "LoggedEvent", {"event_type": p["event_type"], "note": p.get("note", ""),
                                            "when": p["when"]})
    s.put_edge(org, "LOGGED_ON", p["id"], p["position_id"])


def _work_order_opened(s: GraphStore, org: str, p: dict) -> None:
    task = s.node(org, p["task_id"]) if p.get("task_id") else None
    s.put_node(org, p["id"], "WorkOrder", {
        "number": p["number"], "title": p["title"], "type": p["type"], "status": "open",
        "opened": p["on"], "due": p.get("due"), "closed": None, "notes": p.get("notes", ""),
        "note_history": _note_entry([], p["on"], "set", p.get("notes", ""), by=signature(p)),
        # A task's instructions and checklist travel with the work it raises.
        "instructions": (task or {}).get("instructions", ""),
        "checklist": with_asks(task, [{"text": t, "done": False} for t in (task or {}).get("checklist") or []])
        # A round (a location's work order): a line for each position there, to check in turn.
        + [{"text": r["text"], "done": False, "position_id": r["position_id"]} for r in p.get("round") or []],
        "status_history": [{"status": "open", "on": p["on"]} | signature(p)],
    })
    # So does the trade the work needs, unless the work order names its own.
    trade = p.get("trade") or (task or {}).get("trade")
    if trade:
        s.patch_node(org, p["id"], {"trade": trade})
    s.put_edge(org, "ON", p["id"], _subject_id(p))
    if p.get("task_id"):
        s.put_edge(org, "FOR", p["id"], p["task_id"])
    if p.get("alarm_point_id"):
        s.put_edge(org, "ALARM_FOR", p["id"], p["alarm_point_id"])


def _point_added(s: GraphStore, org: str, p: dict) -> None:
    """point.added, and the older meter.added / condition_point.added (replayed into
    the same shape: a meter counted use, a condition point showed condition)."""
    kind = p.get("kind") or ("condition" if "alarm_above" in p or "alarm_below" in p else "counter")
    s.put_node(org, p["id"], "MeasurementPoint", {
        "name": p["name"], "kind": kind, "unit": p.get("unit", ""), "source": p.get("source") or "manual",
        "tag": p.get("tag", ""), "alarm_above": p.get("alarm_above"), "alarm_below": p.get("alarm_below"),
        "created": p["on"],
        # A setting's allowed range (Nov 2026): a sanity check on what's entered, not an alarm.
        **{k: p[k] for k in ("range_min", "range_max") if p.get(k) is not None}})
    s.put_edge(org, "ON", p["id"], _subject_id(p))


def _reading_added(s: GraphStore, org: str, p: dict) -> None:
    """reading.added, and the older meter.read / condition.read: a manual reading."""
    point_id = p.get("point_id") or p.get("meter_id")
    s.put_node(org, p["id"], "Reading", {"on": p["on"], "value": p["value"], "note": p.get("note", ""),
                                         **_timed(p), **_taken_at(p), **_meter_marks(s, org, point_id, p["on"])})
    s.put_edge(org, "OF", p["id"], point_id)
    if p.get("work_order_id"):
        s.put_edge(org, "READ_DURING", p["id"], p["work_order_id"])
    point = s.node(org, point_id)
    # Up to now readings came in date order. One dated on or before the latest
    # (backdated) can change the reading a task by use was last done at.
    if point.get("latest_on") and p["on"] <= point["latest_on"]:
        _reread_tasks(s, org, point_id, p["on"])
    else:
        s.patch_node(org, point_id, {"latest_on": p["on"]})


def _meter_marks(s: GraphStore, org: str, point_id: str, day: str, old: dict | None = None) -> dict:
    """The meter a reading is from, on a point whose meter has been replaced (core/meter_life.py). A
    corrected reading still on its day (``old``) keeps its meter."""
    point = s.node(org, point_id)
    if not point.get("swaps"):
        return {}
    kept = old is not None and old["on"] == day
    return _meter_life.reading_marks(point, (old.get("meter") or 0) if kept else _meter_life.meter_on(point, day))


def _timed(p: dict) -> dict:
    """A reading's time of day and precision (#264). Events before them carry
    neither: a date, known to the day."""
    return {k: p[k] for k in ("at", "precision") if p.get(k)}


def _taken_at(p: dict) -> dict:
    """The work order (and its task) a reading was taken or a setting changed at
    (Nov 2026: reading.added's work_order_id and task_id). Readings before then,
    and any taken outside a work order, carry neither."""
    return {k: p[k] for k in ("work_order_id", "task_id") if p.get(k)}


def _reading_voided(s: GraphStore, org: str, p: dict) -> None:
    _flag("voided")(s, org, p)
    point = s.out(org, p["id"], "OF")[0]
    _reread_tasks(s, org, point["id"], s.node(org, p["id"])["on"])


def _reading_corrected(s: GraphStore, org: str, p: dict) -> None:
    """A reading struck out and replaced by one with the right value or date,
    each pointing at the other."""
    old = s.node(org, p["id"])
    point_id = s.out(org, p["id"], "OF")[0]["id"]
    s.patch_node(org, p["id"], {"voided": True, "voided_on": p["corrected_on"], "voided_reason": p["reason"],
                                "replaced_by": p["new_id"]})
    s.put_node(org, p["new_id"], "Reading", {"on": p["on"], "value": p["value"],
                                             "note": p["note"] if "note" in p else old.get("note", ""),
                                             "replaces": p["id"], "reason": p["reason"],
                                             "corrected_on": p["corrected_on"], **_timed(p), **_taken_at(old),
                                             **_meter_marks(s, org, point_id, p["on"], old)})
    s.put_edge(org, "OF", p["new_id"], point_id)
    if old.get("work_order_id"):
        s.put_edge(org, "READ_DURING", p["new_id"], old["work_order_id"])
    point = s.node(org, point_id)
    if p["on"] > (point.get("latest_on") or ""):
        s.patch_node(org, point_id, {"latest_on": p["on"]})
    _reread_tasks(s, org, point_id, min(old["on"], p["on"]))


def _work_order_status(s: GraphStore, org: str, p: dict) -> None:
    wo = s.node(org, p["id"])
    history = list(wo.get("status_history") or []) + [{"status": p["status"], "on": p["on"], "note": p.get("note", "")}
                                                      | signature(p)]
    s.patch_node(org, p["id"], {"status": p["status"], "status_history": history})


def _work_order_entry(label: str):
    def project(s: GraphStore, org: str, p: dict) -> None:
        s.put_node(org, p["id"], label, {k: v for k, v in p.items() if k not in ("id", "work_order_id")}
                   | {"removed": False})
        s.put_edge(org, "OF", p["id"], p["work_order_id"])
    return project


def _work_order_check(s: GraphStore, org: str, p: dict) -> None:
    wo = s.node(org, p["id"])
    checklist = [dict(c) for c in wo.get("checklist") or []]
    if 0 <= p["index"] < len(checklist):
        line = checklist[p["index"]]
        line["done"] = p["done"]
        for k in ("done_by", "done_by_name", "done_on"):
            line.pop(k, None)
        if p["done"]:  # who ticked it, and when: said from Dec 2026
            line |= {f"done_{k}": v for k, v in (signature(p) | ({"on": p["on"]} if p.get("on") else {})).items()}
    s.patch_node(org, p["id"], {"checklist": checklist})


def _action_recorded(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "Action", {
        "kind": p["kind"], "finding": p.get("finding"), "notes": p.get("notes", ""), "on": p["on"],
    })
    s.put_edge(org, "INCLUDES", p["work_order_id"], p["id"])
    if p.get("failure_mode_id"):
        s.put_edge(org, "FOUND", p["id"], p["failure_mode_id"])
    if p.get("ends"):
        s.put_edge(org, "ENDS", p["id"], p["ends"])
    if p.get("starts"):
        s.put_edge(org, "STARTS", p["id"], p["starts"])
    if p.get("on_fitment"):
        s.put_edge(org, "ON", p["id"], p["on_fitment"])


def _work_order_closed(s: GraphStore, org: str, p: dict) -> None:
    wo = s.node(org, p["id"])
    # Work recorded after the fact: it was opened no later than it was done.
    opened = min(wo["opened"], p["on"])
    # Closing notes are their own field: the notes from before stay.
    s.patch_node(org, p["id"], {"status": "closed", "closed": p["on"], "opened": opened,
                                "close_notes": p.get("notes", "")} | _ended_by(p, wo))
    for task in s.out(org, p["id"], "FOR"):
        _renew_task(s, org, task, p["on"], (p.get("task_readings") or {}).get(task["id"]))
