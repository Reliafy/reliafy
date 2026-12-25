"""A job's history: what happened on it, when and who, in plain words, newest first (Dec 2026).

Read from the event log, which has had the account and the time of everything from the start, so an old job has its
history too. Events nobody would call something that happened (parts copied from the task, a visit's own dates) are
left out, and those of one close are one row: what was done, its readings and its parts are lines under it. A close that
was put right is two: the first as it was closed, and who put what right, and why (close_corrections.py).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable

from backend.maintenance.approvals.projectors import ABOUT
from backend.maintenance.approvals.requests import APPROVE, REJECT, SEND_BACK
from backend.maintenance.close_corrections import did, put_right
from backend.maintenance.core.dates_costs import date_text
from backend.maintenance.core.helpers import _flat_events, shortened
from backend.maintenance.legal_results import said_in_words
from backend.maintenance.who_did import job_of

#: What a line of the history says of each thing an edit changes.
_FIELDS = {"title": "title", "due": "due date", "planned_for": "planned day", "type": "type", "assignee": "person", "trade": "trade"}
_DATES = {"due", "planned_for"}
_LINKS = {"waits_for": "waits for", "waited_for_by": "is waited for by", "same_cause": "has the same cause as",
          "repair_from": "is the repair from", "repair": "has its repair on"}
_ANSWERED = {APPROVE: "Approved", REJECT: "Rejected", SEND_BACK: "Sent back"}
_LONG = 400


def _who(e: dict) -> tuple[Any, Any]:
    """(account, name) of whoever an event was by: a request for approval says, whoever's change it goes with."""
    p = e["payload"]
    said = p.get("asked_by") or p.get("by")
    return (said.get("uid"), said.get("name")) if isinstance(said, dict) else (e.get("actor"), p.get("by_name"))


def _long(day: str | None) -> str:
    return (date_text(day, "exact") if day else "") or "none"


def _count(n, unit: str) -> str:
    return f"{n:g} {unit}{'' if n == 1 else 's'}"


class _Telling:
    """One job's events, told oldest first as rows."""

    def __init__(self, m: Any, job: dict, requests: list[dict], own: set[str]):
        self.m, self.job = m, job
        self.own = own  # its closes: what another job's close wrote on it is a row of its own
        self.late = {a["id"] for r in requests for a in r["answers"] if a.get("late")}
        self.rows: list[dict] = []
        self.lines = [c.get("text") or "" for c in job.get("checklist") or []]
        self.names: dict[str, str] = {c["task_id"]: c.get("text") or "" for c in job.get("checklist") or [] if c.get("task_id")}
        said = job.get("corrections") or []
        # Every version of its close, the first first: those put right since, and the one that stands.
        self.closes = [x["was"] for x in said] + ([m.close_said(job)] if job["status"] == "closed" else [])
        self.at_close = 0
        self.entries: dict[str, str] = {}  # what a labour, part or cost line was, by its id
        self.closing: dict[str, list[str]] = {}  # lines of a close, before the close itself
        self.correcting: dict | None = None

    def tell(self, e: dict) -> None:
        name = e["type"].replace(".", "_")
        teller: Callable[[dict], Any] | None = getattr(self, f"_{name}", None)
        if teller is None:
            return
        told = teller(e["payload"])
        if not told:
            return
        text, more = told if isinstance(told, tuple) else (told, [])
        held = e["payload"].get("close_id")
        if held in self.own and e["type"] != "work_order.closed":
            self.closing.setdefault(held, []).append(text)
            if e["type"] == "work_order.legal_answered":
                self.closing[held] += more
            return
        day, (by, by_name) = e["payload"].get("on"), _who(e)
        self._add(e["at"], by, by_name, text, more,
                  on=day if day != self.m._day_of(e["at"]) and not e["type"].startswith("work_order.close") else None)

    def _add(self, at: str, by, by_name, text: str, more: list, on: str | None = None) -> None:
        self.rows.append({"at": at, "on": on, "by_name": self.m.name_of(by, by_name or ""), "text": text,
                          "more": [x for x in more if x]})

    # ---- what was asked of others about it, and what they said (approvals/projectors.py) ----

    def _approval_requested(self, p: dict):
        return "Sent for approval", [*((p.get("context") or {}).get("says") or []), self._note(p.get("reason"))]

    def _approval_answered(self, p: dict):
        if p["answer_id"] in self.late:
            return None  # somebody else's came first, so it changed nothing
        return _ANSWERED[p["answer"]], [self._note(p.get("text"))]

    def _approval_withdrawn(self, p: dict):
        return "Approval no longer asked for", [self._note(p.get("reason"))]

    _approval_overtaken = _approval_withdrawn

    # ---- raised, moved along -----------------------------------------------------------

    def _work_order_opened(self, p: dict):
        why = "Raised by a reading past an alarm limit" if p.get("alarm_point_id") else "Raised"
        return why + (f", due {_long(p['due'])}" if p.get("due") else ""), [self._note(p.get("notes"))]

    def _work_order_package_opened(self, p: dict):
        return f"Raised for the visit on {_long(p.get('visit_on'))}"

    def _work_order_imported(self, p: dict):
        return "Brought in with an import"

    def _work_order_copied(self, p: dict):
        return "Copied from another job"

    def _work_order_package_lines_added(self, p: dict):
        return "Lines added for a later visit", [x.get("text") or x.get("name") for x in p.get("lines") or []]

    def _work_order_status(self, p: dict):
        return {"in_progress": "Started", "waiting": "Waiting", "planned": "Planned", "open": "Back to open"}.get(
            p["status"], p["status"]), [self._note(p.get("note"))]

    def _work_order_cancelled(self, p: dict):
        return "Cancelled", [self._note(p.get("reason"))]

    def _work_order_uncancelled(self, p: dict):
        return "Put back: its cancelling was undone"

    def _work_order_updated(self, p: dict):
        said = []
        for k, v in p["changes"].items():
            if k == "notes":
                said.append("Note rewritten" if v else "Note cleared")
            elif k in _FIELDS:
                said.append(f"{_FIELDS[k][:1].upper()}{_FIELDS[k][1:]} set to {_long(v) if k in _DATES else v or 'none'}")
        if not said:
            return None
        return ("; ".join(said), [self._note(p["changes"].get("notes"))])

    def _work_order_assigned(self, p: dict):
        people = [x.get("name") or "" for x in p.get("people") or []]
        return f"Given to {', '.join(filter(None, people))}" if people else "Given to nobody"

    def _work_order_priority_set(self, p: dict):
        return f"Priority set to {p['priority']}" if p.get("priority") else "Priority cleared"

    def _visit_deferred(self, p: dict):
        return f"Deferred to {_long(p.get('to'))}", [self._note(p.get("reason"))]

    def _visit_put_back(self, p: dict):
        return "Deferral taken back"

    def _note_appended(self, p: dict):
        return "Note added", [self._note(p["text"])]

    # ---- its lines ---------------------------------------------------------------------

    def _line(self, index: int) -> str:
        return shortened(self.lines[index], 120)[0] if 0 <= index < len(self.lines) else f"line {index + 1}"

    def _work_order_check(self, p: dict):
        return f"{'Ticked' if p['done'] else 'Unticked'}: {self._line(p['index'])}"

    def _work_order_line_marked(self, p: dict):
        line = self.names.get(p["task_id"]) or self._task(p["task_id"])
        said = {"done": "Done", "not_done": "Not done", "problem": "Problem found", "todo": "Mark cleared"}[p["state"]]
        return f"{said}: {line}", [self._note(p.get("reason") or (p.get("finding") or {}).get("notes"))]

    def _work_order_line_answered(self, p: dict):
        if not p.get("done", True) or p.get("value") is None:
            return f"Answer taken back: {self._line(p['index'])}"
        ask = ((self.job.get("checklist") or [{}])[p["index"]] if p["index"] < len(self.lines) else {}).get("ask") or {}
        value = {"pass": "pass", "fail": "fail"}.get(p["value"], p["value"]) if isinstance(p["value"], str) else f"{p['value']:g}"
        return f"{self._line(p['index'])}: {value} {ask.get('unit') or ''}".strip(), [self._note(p.get("note"))]

    def _work_order_line_taken_off(self, p: dict):
        return f"Taken off: {p.get('name') or self._task(p.get('task_id'))}", [self._note(p.get("reason"))]

    def _work_order_task_released(self, p: dict):
        return f"Not done: {self._task(p['task_id'])} ({p['reason']})"

    def _work_order_plan_changed(self, p: dict):
        return "Changed with the plan", [self._note(p.get("reason"))]

    def _task(self, task_id: str | None) -> str:
        return (self.m.s.node(self.m.org, task_id or "") or {}).get("name") or "a line"

    # ---- what went into it -------------------------------------------------------------

    def _work_order_labour(self, p: dict):
        return self._entry(p, _count(p["hours"], "hour") + (f" by {p['who']}" if p.get("who") else ""))

    _work_order_labour_by = _work_order_labour

    def _work_order_part_used(self, p: dict):
        return self._entry(p, f"{p['quantity']:g} × {p['part']}")

    def _work_order_cost(self, p: dict):
        return self._entry(p, p["description"])

    def _entry(self, p: dict, words: str) -> tuple[str, list]:
        self.entries[p["id"]] = words
        return f"Recorded: {words}", [self._note(p.get("note"))]

    def _work_order_entry_removed(self, p: dict):
        return f"Took off: {self.entries[p['id']]}" if p["id"] in self.entries else None

    def _work_order_part_returned(self, p: dict):
        return f"Took off, back into stock: {self.entries[p['id']]}" if p["id"] in self.entries else None

    def _reading_added(self, p: dict):
        point = self.m.s.node(self.m.org, p.get("point_id") or p.get("meter_id") or "") or {}
        return f"{point.get('name', 'Reading')}: {p['value']:g} {point.get('unit') or ''}".strip()

    def _photo_added(self, p: dict):
        return "Photo added", [self._note(p.get("caption"))]

    def _document_added(self, p: dict):
        self.entries[p["id"]] = p.get("title") or p.get("file_name") or p.get("url") or "a file"
        return f"{'File' if p.get('file_name') else 'Link'} added: {self.entries[p['id']]}"

    _document_uploaded = _document_added

    def _document_updated(self, p: dict):
        was, now = self.entries.get(p["id"], "a file"), p["changes"].get("title")
        if not now:
            return None
        self.entries[p["id"]] = now
        return f"Renamed the file or link: {now}, not {was}"

    def _document_removed(self, p: dict):
        return f"Took off the file or link: {self.entries.get(p['id'], 'a file')}"

    def _document_restored(self, p: dict):
        return f"Put back: {self.entries.get(p['id'], 'a link')}"

    def _stop_added(self, p: dict):
        return "Stop recorded", [self._note(p.get("note"))]

    # ---- other jobs --------------------------------------------------------------------

    def _work_order_linked(self, p: dict):
        return f"Linked: {_LINKS.get(p['how'], 'goes with')} {self._other(p)}"

    def _work_order_unlinked(self, p: dict):
        return f"No longer linked to {self._other(p)}"

    def _other(self, p: dict) -> str:
        job = self.m.s.node(self.m.org, str(p.get("other") or "").removeprefix("job_"))
        return f"#{job['number']}" if job else "another job"

    def _work_order_follow_up_raised(self, p: dict):
        job = self.m.s.node(self.m.org, p.get("work_order_id") or "")
        return f"Repair job raised: #{job['number']}" if job and p["id"] == self.job["id"] else None

    # ---- closing -----------------------------------------------------------------------

    def _work_order_closed(self, p: dict):
        said = self.closes[self.at_close] if self.at_close < len(self.closes) else {"on": p["on"], "notes": p.get("notes"), "actions": []}
        self.at_close += 1
        lines = [*(did(a) for a in said["actions"]), *self.closing.pop(p.get("close_id") or "", []), self._note(said.get("notes"))]
        was, self.correcting = self.correcting, None
        if was:
            return f"Close corrected: {'; '.join(put_right(was['was'], said))}", [f"Why: {was['reason']}", *lines]
        return f"Closed, done {_long(p['on'])}", lines

    def _work_order_reopened(self, p: dict):
        if p["correcting"]:
            self.correcting = p  # closed again at once: told as one
            return None
        return "Opened again", [f"Why: {p['reason']}"]

    def _work_order_close_reworded(self, p: dict):
        said = self.closes[self.at_close] if self.at_close < len(self.closes) else {**p["was"], "notes": p["notes"]}
        self.at_close += 1
        return f"Close corrected: {'; '.join(put_right(p['was'], said))}", [f"Why: {p['reason']}", self._note(p["notes"])]

    def _work_order_legal_answered(self, p: dict):
        said = [said_in_words(a, self._task(a["task_id"])) for a in p["answers"]]
        return (said[0], said[1:]) if p.get("close_id") else ("Added what the law requires", said)

    def _action_failure_said(self, p: dict):
        return f"What failed: {p.get('text') or 'not known'}", [f"Was: {p['was']['text']}" if p["was"].get("text") else None]

    @staticmethod
    def _note(text) -> str | None:
        return shortened(str(text).strip(), _LONG)[0] if text and str(text).strip() else None


class JobHistoryOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: a job's history."""

    if TYPE_CHECKING:
        def __getattr__(self, name: str) -> Any: ...  # the rest of Maintenance

    def job_history(self, work_order_id: str) -> dict:
        """What happened on a job, newest first: ``{rows: [{at, on, by_name, text, more: [lines]}]}``. ``at``: when it was
        put in, to the second; ``on``: the day it's for, where that's another one."""
        job = self._get(work_order_id, "WorkOrder")
        requests = self.s.inn(self.org, job["id"], ABOUT, label="ApprovalRequest")
        asked = {r["id"] for r in requests}
        events = _flat_events(self.s.events_about(self.org, [job["id"], *asked]))
        own = {e["payload"].get("close_id") for e in events if e["type"] == "work_order.closed" and job_of(e) == job["id"]}
        telling = _Telling(self, job, requests, own - {None})
        for e in reversed(events):
            if job["id"] in (job_of(e), e["payload"].get("target_id")) or e["payload"].get("id") in asked:
                telling.tell(e)
        return {"rows": sorted(reversed(telling.rows), key=lambda r: r["at"], reverse=True)}
