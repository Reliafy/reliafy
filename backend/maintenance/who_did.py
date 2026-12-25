"""Who did what on a job (Dec 2026): who closed it, ticked each line, wrote each note and moved it along.

The log has always kept the account and the time of every event, but a projector sees only an event's
payload, so none of it reached the job. From now on the events that record work on a job carry it in the
payload as well (:data:`SIGNED`): ``by``, the account, and ``by_name``, the name it had then. Both are
optional, so an event written before them projects to what it always did, and a name in the log outlives
the account.

A job from before that is read back from the log when it's looked at (:meth:`WhoDidOps.signed_job`): its
page, its printed sheet, its export. Nothing is written for it, so a rebuilt graph is the same graph.

A person is shown by the name they have now while they're in the team, else by the name they had.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any, Callable, Iterable, Iterator

from backend.maintenance.core.helpers import _flat_events
from backend.maintenance.core.terms import DONE_STATUSES
from backend.services import time_zones

#: The events that say who made them in what they carry.
SIGNED = frozenset({
    "work_order.opened", "work_order.updated", "work_order.status", "work_order.check", "work_order.line_marked",
    "work_order.line_answered", "work_order.closed", "work_order.cancelled", "work_order.reopened",
    "work_order.close_reworded", "work_order.legal_answered", "note.appended", "item.updated"})
#: The daily run's own changes.
SYSTEM = "scheduler"
#: Jobs asked of the log at once, and events read at a time for a whole workspace.
AT_ONCE, BATCH = 50, 5_000
#: What moves a checklist's lines: a tick from before it can't be put to a line by its place any more.
_MOVES_LINES = frozenset({"work_order.task_released", "work_order.line_taken_off", "work_order.plan_changed"})


def job_of(event: dict) -> str | None:
    """The job an event is about."""
    p = event["payload"]
    if event["type"].startswith("work_order.") or event["type"] == "note.appended":
        return p.get("work_order_id") or p.get("id")
    return p.get("work_order_id")


def unsigned(w: dict) -> bool:
    """Whether something on a job was done by nobody it can name: it's from before the events said who."""
    if w.get("imported"):
        return False  # done in another system
    lines = w.get("checklist") or []
    return bool(
        (w.get("status") in DONE_STATUSES and not w.get("closed_by"))
        or any(c.get("done") and not (c.get("done_by") or c.get("mark") or c.get("answer")) for c in lines)
        or any(not c[k].get("by") for c in lines for k in ("mark", "answer") if c.get(k))
        or any(not e.get("by") for e in w.get("note_history") or [])
        or any(not e.get("by") for e in (w.get("status_history") or [])[1:]))


class _Read:
    """What the log says of one job, its events taken oldest first: who, for each thing on it."""

    def __init__(self, day_of) -> None:
        self._day_of = day_of
        self.ended: dict | None = None
        self.ticks: dict[int, dict] = {}
        self.marks: dict[str, dict] = {}
        self.answers: dict[str, dict] = {}
        self.notes: list[tuple[tuple, dict]] = []
        self.moves: list[tuple[tuple, dict]] = []

    def take(self, e: dict) -> None:
        p, kind = e["payload"], e["type"].split(".", 1)[1]
        who = {"by": e.get("actor"), "by_name": p.get("by_name") or "", "on": p.get("on") or self._day_of(e["at"])}
        if e["type"] in _MOVES_LINES:
            self.ticks.clear()
        elif kind == "check":
            if p["done"]:
                self.ticks[p["index"]] = who
            else:
                self.ticks.pop(p["index"], None)
        elif kind == "line_marked":
            self.marks[p["task_id"]] = who
        elif kind == "line_answered":
            self.answers[p["key"]] = who
        elif kind == "appended":
            self.notes.append((("appended", p["on"], p["text"]), who))
        elif kind in ("opened", "package_opened"):
            self.moves.append((("open", p["on"]), who))
            if p.get("notes"):
                self.notes.append((("set", p["on"], p["notes"]), who))
        elif kind == "updated" and "notes" in p["changes"]:
            self.notes.append((("set", p.get("on"), p["changes"]["notes"]), who))
        elif kind in ("closed", "cancelled"):
            self.ended = self.ended if p.get("corrects") else who
        elif kind == "uncancelled" or (kind == "reopened" and not p["correcting"]):
            self.ended = None
        if kind in ("status", "cancelled", "uncancelled"):
            self.moves.append(((p.get("status") or "cancelled", p["on"]), who))

    def on_to(self, w: dict) -> dict:
        """The job with who did what from here, wherever it doesn't say so itself."""
        lines = []
        for i, c in enumerate(w.get("checklist") or []):
            c = dict(c)
            mark, answer = c.get("mark"), c.get("answer")
            if mark:
                c["mark"] = _signed(mark, self.marks.get(c.get("task_id") or ""))
            if answer:
                c["answer"] = _signed(answer, self.answers.get(c.get("key") or ""))
            if c.get("done") and not mark and not answer and not c.get("done_by"):
                marked = self.marks.get(c.get("task_id") or "") if not c.get("step") else None
                who = marked or self.ticks.get(i)
                if who:
                    c |= {"done_by": who["by"], "done_by_name": who["by_name"], "done_on": who["on"]}
            lines.append(c)
        out = {**w, "checklist": lines,
               "note_history": _in_order(w.get("note_history"), self.notes,
                                         lambda x: (x.get("change"), x.get("on"), x.get("text"))),
               "status_history": _in_order(w.get("status_history"), self.moves, lambda x: (x["status"], x["on"]))}
        if self.ended and not w.get("closed_by") and w.get("status") in DONE_STATUSES:
            out |= {"closed_by": self.ended["by"], "closed_by_name": self.ended["by_name"]}
        return out


def _signed(entry: dict, who: dict | None) -> dict:
    return entry if entry.get("by") or not who else {**entry, "by": who["by"], "by_name": who["by_name"]}


def _in_order(entries, said: list[tuple[tuple, dict]], key) -> list[dict]:
    """Each entry that doesn't say who, with the first event not used yet that says the same."""
    left, out = list(said), []
    for x in entries or []:
        at = next((i for i, (what, _) in enumerate(left) if what == key(x)), None)
        out.append(_signed(x, left.pop(at)[1]) if at is not None else x)
    return out


def note_lines(w: dict) -> list[dict]:
    """A job's note as it stands, in the pieces it was written in, each with who and when: ``[{text, on, by_name}]``.
    One piece, by nobody, where its history doesn't add up to it. ``w``: as :meth:`WhoDidOps.signed_job` gives it."""
    said, note = w.get("note_history") or [], w.get("notes") or ""
    first = max((i for i, x in enumerate(said) if x.get("change") == "set"), default=0)
    pieces = [x for x in said[first:] if x.get("text")]
    if not note:
        return []
    if not pieces or any(x["text"] not in note for x in pieces):
        return [{"text": note, "on": None, "by_name": ""}]
    return [{"text": x["text"], "on": x.get("on"), "by_name": x.get("by_name") or ""} for x in pieces]


def note_rows(r) -> Iterator[dict]:
    """Each note on a job, as it was written, for the full export (export_all.py)."""
    for w in r.jobs():
        for x in w["note_history"]:
            yield {**x, "work_order_id": w["id"], "number": w["number"], "how": _HOW.get(x.get("change") or "", "")}


def status_rows(r) -> Iterator[dict]:
    """Each status a job has had, for the full export: closed is on the work order itself."""
    for w in r.jobs():
        for x in w["status_history"]:
            yield {**x, "work_order_id": w["id"], "number": w["number"]}


_HOW = {"set": "written", "appended": "added"}


class WhoDidOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: who did what on a job."""

    if TYPE_CHECKING:
        def __getattr__(self, name: str) -> Any: ...  # the rest of Maintenance

    # ---- writing it ----------------------------------------------------------------------

    def _by_whom(self) -> dict:
        """Who this change is by, as an event keeps it: the account, and its name now. Never taken from
        what was sent."""
        if not self.actor:
            return {}
        if self.actor == SYSTEM:
            return {"by": SYSTEM, "by_name": "Reliafy"}
        return {"by": self.actor, "by_name": (self.people.named(self.actor) if self.people else None)
                or self.signed_in_as or ""}

    # ---- reading it ----------------------------------------------------------------------

    def name_of(self, by, by_name="") -> str:
        """The name somebody has now, else the one they had. "" for nobody, or with nobody to ask."""
        if by == SYSTEM:
            return "Reliafy"
        if not by or not self.people:
            return by_name or ""
        if self.people.member(by):
            return self.people.named(by) or by_name or ""
        return by_name or self.people.once(by) or "Someone who has left"

    def signed_job(self, w: dict) -> dict:
        """A job as it's shown: who did each thing on it, by name, from the log where it's older than that."""
        if unsigned(w):
            w = self._from_log([w["id"]])[w["id"]].on_to(w)
        lines = []
        for c in w.get("checklist") or []:
            c = dict(c)
            for k in ("mark", "answer"):
                if c.get(k):
                    c[k] = self._shown(c[k])
            name = self.name_of(c.pop("done_by", None), c.pop("done_by_name", ""))
            if name:
                c["done_by_name"] = name
            lines.append(c)
        out = {**w, "checklist": lines,
               "note_history": [self._shown(x) for x in w.get("note_history") or []],
               "status_history": [self._shown(x) for x in w.get("status_history") or []],
               "corrections": [self._correction_shown(x) for x in w.get("corrections") or []]}
        if w.get("closed_by") or w.get("closed_by_name"):
            out["closed_by_name"] = self.name_of(w.get("closed_by"), w.get("closed_by_name"))
        return out

    def _shown(self, entry: dict) -> dict:
        name = self.name_of(entry.get("by"), entry.get("by_name"))
        return {k: v for k, v in entry.items() if k not in ("by", "by_name")} | ({"by_name": name} if name else {})

    def _correction_shown(self, entry: dict) -> dict:
        """A close put right, with who, and who had closed it."""
        return self._shown(entry) | {"was": self._shown(entry.get("was") or {})}

    def _day_of(self, at: str) -> str:
        return time_zones.day_of(datetime.fromisoformat(at), self.tz)

    def _from_log(self, ids: Iterable[str]) -> dict[str, _Read]:
        """What the log says of these jobs, asked for once a request."""
        held = self._memo.setdefault("who_did", {})
        wanted = [x for x in dict.fromkeys(ids) if x not in held]
        for n in range(0, len(wanted), AT_ONCE):
            some = wanted[n:n + AT_ONCE]
            held.update({x: _Read(self._day_of) for x in some})
            for e in reversed(_flat_events(self.s.events_about(self.org, some))):
                if (job := job_of(e)) in some:
                    held[str(job)].take(e)
        return held

    def look_up_who(self, jobs: list[dict]) -> None:
        """Before several jobs are read one at a time: what the log says of the older ones, asked for together."""
        self._from_log([w["id"] for w in jobs if unsigned(w)])

    def signed_jobs(self, jobs: Callable[[], Iterable[dict]]) -> Iterator[dict]:
        """:meth:`signed_job` for each of many (``jobs`` gives them, as often as it's asked): the log is read
        through once for them all, if any of them needs it."""
        older = {w["id"] for w in jobs() if unsigned(w)}
        if len(older) > AT_ONCE:
            held: dict[str, _Read] = {x: _Read(self._day_of) for x in older}
            since = 0
            while batch := self.s.events(self.org, BATCH, since=since):
                since = batch[-1]["seq"]
                for one in reversed(_flat_events(batch[::-1])):
                    if one["type"].startswith(("work_order.", "note.")) and (job := job_of(one)) in held:
                        held[str(job)].take(one)
            self._memo["who_did"] = held
        elif older:
            self._from_log(older)
        for w in jobs():
            yield self.signed_job(w)

