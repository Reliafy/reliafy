"""What a webhook sends: which events of the maintenance log it can send, and
each one's body (docs/api.md, "Webhooks").

A body says what happened (from the logged event itself) and what it happened
to (names and places, from the graph as it is when the body is made), with
enough in it to raise a ticket without a second call. Everything here only
reads.

One logged event can be several webhook events: an alarm is the work order it
opened and the alarm itself; a change made on a phone (``op.applied``) and an
issued draft of a plan (``plan_draft.issued``) hold the events they made. Each has
an id of its own that never changes, however many times it's worked out, so a
receiver can drop a repeat by it. A sheet brought in (``import.applied``) is
history from another system, not something that has just happened: it sends none.
"""

from __future__ import annotations

from backend import config
from backend.maintenance.assigned import group_id_of, people_on
from backend.maintenance.core.terms import OPEN_STATUSES
from backend.maintenance.service import Maintenance

#: The events an endpoint can ask for: type -> what the app calls it.
EVENT_TYPES = {
    "work_order.opened": "Work order opened",
    "work_order.closed": "Work order closed",
    "work_order.cancelled": "Work order cancelled",
    "work_order.failure_said": "Failure mode set on a closed work order",
    "work_order.reopened": "Closed work order opened again",
    "asset.stopped": "Asset stopped",
    "asset.running": "Asset running again",
    "work_order.assigned": "Work order assigned",
    "work_order.priority_set": "Work order priority changed",
    "alarm.raised": "Alarm raised",
    "proposal.made": "Change to a task proposed",
    "proposal.decided": "Proposed change accepted or rejected",
    "request.made": "Problem reported",
    "request.answered": "Request taken up or declined",
    "part_order.placed": "Parts ordered",
    "part_order.changed": "Parts order changed",
    "part_order.received": "Parts received",
    "part_order.cancelled": "Parts order cancelled",
}
TEST_TYPE = "test"
#: The log's own types for work orders opened by hand or from a task, and by a work package.
_OPENED = ("work_order.opened", "work_order.package_opened")
#: The log's events that hold others, and what names each once, however often it's logged: a phone
#: may send its change again, and two people may issue one draft at the same moment (the first counts).
_HOLDS = {"op.applied": "op_id", "plan_draft.issued": "draft_id"}
#: What answers a request (work_requests.py), as "request.answered" says it.
_ANSWERS = {"request.raised": "job_raised", "request.linked": "added_to_job", "request.declined": "declined"}
MAX_LINES = 100   # of a work package's tasks, in a body
MAX_TEXT = 4000   # characters of notes and instructions, in a body


def of_logged(e: dict) -> list[dict]:
    """The webhook events a logged event is: ``[{id, type, at, payload}]``, in the
    order they're sent. Empty when it's nothing an endpoint can ask for."""
    if e["type"] not in _HOLDS:
        return _of_one(str(e["id"]), e["type"], e["at"], e["payload"])
    out = []
    whole = str(e["payload"].get(_HOLDS[e["type"]]) or e["id"])
    for n, inner in enumerate(e["payload"].get("events") or []):
        out += _of_one(f"{whole}.{n}", inner["type"], e["at"], inner["payload"])
    return out


def _of_one(id: str, type: str, at: str, payload: dict) -> list[dict]:
    if type in _OPENED:
        out = [{"id": id, "type": "work_order.opened", "at": at, "payload": payload}]
        if payload.get("alarm_point_id"):
            out.append({"id": f"{id}-alarm", "type": "alarm.raised", "at": at, "payload": payload})
        return out
    if type == "work_order.reopened" and payload["correcting"]:
        return []  # closed again at once: that close says it was corrected
    if type == "stop.added":
        # One recorded after the fact is both at once.
        out = [{"id": id, "type": "asset.stopped", "at": at, "payload": payload}]
        if payload.get("ended") or payload.get("hours"):
            out.append({"id": f"{id}-running", "type": "asset.running", "at": at, "payload": payload})
        return out
    if type == "stop.changed":
        # Only the end of one still going: a corrected time isn't something that has just happened.
        return [{"id": id, "type": "asset.running", "at": at, "payload": payload}] if payload.get("ran_again") else []
    if type == "work_order.updated" and "assignee" in payload.get("changes", {}):  # one typed name
        name = payload["changes"]["assignee"]
        return [{"id": id, "type": "work_order.assigned", "at": at,
                 "payload": {"id": payload["id"], "people": [{"uid": None, "name": name}] if name else []}}]
    if type in _ANSWERS:
        return [{"id": id, "type": "request.answered", "at": at, "payload": {**payload, "answer": _ANSWERS[type]}}]
    if type == "action.failure_said":
        return [{"id": id, "type": "work_order.failure_said", "at": at, "payload": payload}]
    if type == "part_order.received":  # two people may receive one delivery at the same moment: the first counts
        id = f"{payload['id']}.{payload['n']}"
    elif type == "part_order.receipt_undone":  # what was received is still to come after all
        type = "part_order.changed"
    if type in EVENT_TYPES:
        return [{"id": id, "type": type, "at": at, "payload": payload}]
    return []


def label(event: dict) -> str:
    """The event's record in a word, for the delivery log ("#1042"). Never its name or
    title: the log outlives changes to the record."""
    number = event["payload"].get("number")
    return f"#{number}" if number is not None else ""


def body(m: Maintenance, workspace: dict, event: dict) -> dict:
    """The JSON a webhook event is sent as."""
    make = {"work_order.opened": _opened, "work_order.closed": _closed, "work_order.cancelled": _cancelled,
            "work_order.failure_said": _failure_said, "work_order.reopened": _reopened,
            "work_order.assigned": _changed, "work_order.priority_set": _changed,
            "asset.stopped": _stopped, "asset.running": _stopped,
            "alarm.raised": _alarm, "proposal.made": _proposal, "proposal.decided": _proposal,
            "request.made": _request, "request.answered": _request,
            "part_order.placed": _part_order, "part_order.changed": _part_order, "part_order.received": _received,
            "part_order.cancelled": _part_order}[event["type"]]
    return _wrap(event["id"], event["type"], event["at"], workspace, make(m, event["payload"]))


def test_body(id: str, at: str, workspace: dict) -> dict:
    """The JSON of a test event."""
    return _wrap(id, TEST_TYPE, at, workspace, {"message": "A test from Reliafy Maintenance. Nothing happened."})


def _wrap(id: str, type: str, at: str, workspace: dict, data: dict) -> dict:
    return {"id": id, "type": type, "created_at": at, "test": type == TEST_TYPE,
            "workspace": {"id": workspace["id"], "name": workspace["name"]}, "data": data}


def _clip(text) -> str:
    text = str(text or "")
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT - 1] + "…"


def _url(path: str) -> str | None:
    return f"{config.PUBLIC_BASE_URL}{path}" if config.PUBLIC_BASE_URL else None


def _on(m: Maintenance, node: dict | None) -> dict | None:
    """What a record is on: its kind, id, name and tag, and the way down to it."""
    if not node:
        return None
    path = []
    if node["label"] == "Position":
        path = [a["name"] for a in m._position_path(node["id"])]
    elif node["label"] == "Location":
        path = [a["name"] for a in m._location_path(node["id"])]
    return {"kind": node["label"].lower(), "id": node["id"], "name": node.get("name", ""),
            "tag": node.get("tag") or "", "path": " › ".join([*path, node.get("name", "")])}


def _subject_of(m: Maintenance, p: dict) -> dict | None:
    """What an opening event says its work order is on, wherever the work order is now."""
    id = p.get("position_id") or (p.get("subject") or {}).get("id")
    return id and m.s.node(m.org, id) or None


def _work_order(m: Maintenance, id: str, p: dict) -> dict:
    """A work order's main fields: from the graph, with what the event says over it (an
    opening read later still says what was opened)."""
    w = m.s.node(m.org, id, "WorkOrder") or {}
    subject = m.s.out(m.org, id, "ON") if w else []
    task = m.s.out(m.org, id, "FOR") if w else []
    package = m.s.out(m.org, id, "RAISED_FROM") if w else []
    on = _subject_of(m, p) or (subject[0] if subject else None)
    area = m._wo_area(on) if on else None

    def said(key, default=""):
        return p[key] if p.get(key) is not None else w.get(key) or default
    return {
        "id": id, "number": said("number", None), "title": said("title"), "type": said("type"),
        "trade": said("trade"), "due": said("due", None), "opened": w.get("opened") or p.get("on"),
        "subject": _on(m, on),
        "location": area and {"id": area["id"], "name": area["name"], "path": area["display"]},
        "task": {"id": task[0]["id"], "name": task[0]["name"]} if task else None,
        "package": {"id": package[0]["id"], "name": package[0]["name"]} if package else None,
        "assigned_to": [{"id": x.get("uid"), "name": x["name"], "lead": n == 0,
                         **({"group_id": group_id_of(x)} if x.get("group") else {})}
                        for n, x in enumerate(p["people"] if "people" in p else people_on(w))],
        "priority": p["priority"] if "priority" in p else w.get("priority"),
        "url": _url(f"/maintenance/work-orders/{id}"),
    }


def _opened(m: Maintenance, p: dict) -> dict:
    out = _work_order(m, p["id"], p) | {"status": OPEN_STATUSES[0], "notes": _clip(p.get("notes"))}
    lines = p.get("lines") or []
    if lines:
        out["lines"] = [{"task_id": x.get("task_id"), "name": x.get("name", ""),
                         "subject": _on(m, m.s.node(m.org, x.get("position_id") or x.get("location_id") or ""))}
                        for x in lines[:MAX_LINES]]
        out["lines_total"] = len(lines)
    return {"work_order": out}


def _done(m: Maintenance, work_order_id: str) -> list[dict]:
    """What was done on a work order, as it says now."""
    actions = []
    for a in sorted(m.s.out(m.org, work_order_id, "INCLUDES"), key=lambda a: a["on"]):
        mode = m.s.out(m.org, a["id"], "FOUND")
        actions.append({"id": a["id"], "kind": a["kind"], "finding": a.get("finding"),
                        "failure_mode": mode[0].get("text") if mode else None, "notes": _clip(a.get("notes")),
                        **({"cause": a["cause"]} if a.get("cause") else {})})
    return actions


def _failure_said(m: Maintenance, p: dict) -> dict:
    """What failed on a work order that had closed, as somebody has said since: now, and before."""
    order = m.s.node(m.org, p["work_order_id"], "WorkOrder") or {}
    return {"work_order": _work_order(m, p["work_order_id"], {}) | {
        "status": order.get("status"), "closed": order.get("closed"), "actions": _done(m, p["work_order_id"])},
        "changed": {"action_id": p["id"], "failure_mode": p.get("text"), "reason": p.get("reason"),
                    "was": {"failure_mode": p["was"].get("text"), "reason": p["was"].get("reason")},
                    "asset": _on(m, m.s.node(m.org, p["position_id"])), "on": p["on"], "by": p.get("by_name") or ""}}


def _closed(m: Maintenance, p: dict) -> dict:
    # Its checklist's answers, when its lines ask for more than a tick (checklist_answers.py).
    checklist = (m.s.node(m.org, p["id"], "WorkOrder") or {}).get("checklist") or []
    answers = [{"text": c["text"], "value": c["answer"]["value"], "unit": c["ask"].get("unit") or "",
                "ok": c["answer"].get("ok"), "note": _clip(c["answer"].get("note"))}
               for c in checklist if c.get("ask") and c.get("answer")]
    return {"work_order": _work_order(m, p["id"], {}) | {
        "status": "closed", "closed": p["on"], "close_notes": _clip(p.get("notes")), "actions": _done(m, p["id"]),
        **({"answers": answers[:MAX_LINES]} if answers else {}),
        **({"corrected": True} if p.get("corrects") else {})}}


def _reopened(m: Maintenance, p: dict) -> dict:
    """A closed work order opened again: its close was a mistake, and is undone."""
    order = m.s.node(m.org, p["id"], "WorkOrder") or {}
    return {"work_order": _work_order(m, p["id"], {}) | {"status": order.get("status"), "closed": None},
            "reopened": {"on": p["on"], "by": p.get("by_name") or "", "reason": _clip(p["reason"])}}


def _cancelled(m: Maintenance, p: dict) -> dict:
    return {"work_order": _work_order(m, p["id"], {}) | {
        "status": "cancelled", "closed": p["on"], "cancel_reason": _clip(p.get("reason"))}}


def _stopped(m: Maintenance, p: dict) -> dict:
    """An asset's stop as it is now (what the event says, when it has been taken off since)."""
    node = m.s.node(m.org, p["id"], "Stop") or p
    order, report = node.get("work_order_id"), node.get("report_id")
    found = report and m.s.node(m.org, report, "FailureReport")
    return {"stop": {
        "id": p["id"], "started": node.get("started"), "ended": node.get("ended"), "day": node.get("day"),
        "hours": m._stop_view(node)["hours"], "planned": bool(node.get("planned")), "note": _clip(node.get("note")),
        "subject": _on(m, m.s.node(m.org, node["position_id"])),
        "work_order": _work_order(m, order, {}) if order else None,
        "failure_report": {"id": report, "label": m._report_label(found), "title": found.get("title")} if found else None,
    }}


def _changed(m: Maintenance, p: dict) -> dict:
    """A work order given to somebody, or its priority changed."""
    status = (m.s.node(m.org, p["id"], "WorkOrder") or {}).get("status")
    return {"work_order": _work_order(m, p["id"], p) | {"status": status}}


def _request(m: Maintenance, p: dict) -> dict:
    """A problem somebody reported, and, once it's answered, how. What it says is kept until its delete-by day, so
    one sent again after that has no words."""
    from backend.maintenance.runtime import requests_for

    r = requests_for(m).get(p["id"])
    answer = p.get("answer")
    out = {"id": r["id"], "number": r["number"], "words": _clip(r["words"]), "priority": r["priority"],
           "reported_by": {"id": r["by"], "name": r["by_name"]}, "reported_at": r["made_at"], "photos": len(r["photos"]),
           "subject": _on(m, m.s.node(m.org, r["on"]["id"]) if r["on"] else None),
           "url": _url(f"/maintenance/inbox/{r['id']}")}
    if answer:
        out |= {"answer": answer, "answered_by": p.get("by_name") or "", "reason": _clip(p.get("reason"))}
        if p.get("work_order_id"):
            out["work_order"] = _work_order(m, p["work_order_id"], {})
    return {"request": out}


def _alarm(m: Maintenance, p: dict) -> dict:
    point = m.s.node(m.org, p["alarm_point_id"], "MeasurementPoint") or {}
    return {
        "alarm": {
            # The reading and the limit it passed, in words, as the work order's title says them.
            "message": p.get("title", ""), "on": p["on"],
            "point": {"id": p["alarm_point_id"], "name": point.get("name", ""), "tag": point.get("tag") or "",
                      "unit": point.get("unit") or "", "alarm_above": point.get("alarm_above"),
                      "alarm_below": point.get("alarm_below")},
            "subject": _on(m, _subject_of(m, p)),
        },
        "work_order": _work_order(m, p["id"], p),
    }


def _proposal(m: Maintenance, p: dict) -> dict:
    from backend.maintenance.loop import plain_reason

    pr = m.s.node(m.org, p["id"], "Proposal") or {}
    about = m.s.out(m.org, p["id"], "ABOUT") if pr else []
    task = about[0] if about else p.get("task_id") and m.s.node(m.org, p["task_id"]) or None
    on = m.s.out(m.org, task["id"], "ON") if task else []

    def said(key):
        return p[key] if key in p else pr.get(key)
    decision = p.get("decision")
    return {"proposal": {
        "id": p["id"], "kind": said("kind"), "current": said("current"), "proposed": said("proposed"),
        "reason": _clip(plain_reason(said("reason"))), "made_on": said("made_on"),
        "status": decision or "pending", "decided_on": p.get("on") if decision else None,
        "note": _clip(p.get("note")) if decision else "",
        "task": {"id": task["id"], "name": task.get("name", "")} if task else None,
        "subject": _on(m, on[0]) if on else None,
        "url": _url("/maintenance/work-orders"),
    }}


def _part_order(m: Maintenance, p: dict) -> dict:
    """An order for parts as it stands: what, how many, for which store, and what's still to come."""
    o = m.part_order(p["id"])
    part = m.s.node(m.org, o["part"]["id"], "Part") or {}
    return {"part_order": {
        "id": o["id"], "status": o["status"], "part": {
            "id": o["part"]["id"], "part_number": o["part"]["part_number"], "name": o["part"]["name"],
            "unit": o["part"]["unit"] or "", "manufacturer": part.get("manufacturer") or ""},
        "store": _on(m, m.s.node(m.org, o["location"]["id"])),
        **{k: o[k] for k in ("quantity", "received", "to_come", "supplier", "reference", "expected", "unit_cost",
                             "placed")},
        "note": _clip(o["note"]), "cancel_reason": _clip((o["cancelled"] or {}).get("reason")),
        "url": _url("/maintenance/stores?tab=orders"),
    }}


def _received(m: Maintenance, p: dict) -> dict:
    return _part_order(m, p) | {"receipt": {"quantity": p["quantity"], "on": p["on"], "unit_cost": p.get("unit_cost"),
                                            "note": _clip(p.get("note"))}}
