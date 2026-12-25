"""Requests: somebody says what's wrong, a planner turns it into work (Dec 2026).

A request is a field report (captures.py): its words are kept in the content store until the day it shows, and
its photos are ordinary photos. So what a phone sent and what somebody typed in the browser are one list. This
module adds how urgent it is and what became of it, on the report's node (new events; older logs replay
unchanged, and a report from before them is a request nobody has answered yet):

* ``request.made {id, priority, on}``: just after the report's own ``capture.created``.
* ``request.raised {id, after, work_order_id, by, by_name, on}``: the job raised for it, written just before the
  job's own ``work_order.opened``.
* ``request.linked {id, after, work_order_id, by, by_name, on}``: it's about a job that was open already.
* ``request.declined {id, after, reason, by, by_name, on}``
* ``request.reopened {id, after, by, by_name, on}``: it waits again.

``after`` is how many answers it had: the projector takes an answer only while that still holds. The log is
applied in one order everywhere, so when two people answer one request at once the first in the log stands, and
only its job is opened (the same way as follow_ups.py). A job that was cancelled, or never opened, doesn't stand.

What a job needs is copied onto it as it's raised: the words into its notes and the photos onto the job. So the
report's content can go on its day (captures.py) and the job still says everything the request did.

Making a request is the one thing somebody who may only view a workspace can write (:func:`reporter_may`).
"""

from __future__ import annotations

import hashlib
from typing import Any

from backend.maintenance import captures as _captures
from backend.maintenance.approvals.people import is_team
from backend.maintenance.assigned import PRIORITIES, priority_of
from backend.maintenance.captures import Captures, _plus, unusable_id
from backend.maintenance.core.dates_costs import _day, date_text
from backend.maintenance.core.errors import Changed, Invalid, LimitReached, NotFound, work_management_on
from backend.maintenance.core.helpers import _text, shortened
from backend.maintenance.core.limits import LONG_TEXT, MAX_NOTES
from backend.maintenance.core.terms import OPEN_STATUSES
from backend.maintenance.store import GraphStore

STATES = ("new", "taken_up", "declined")
#: What a request can be about. A field report can be about a job as well.
SUBJECTS = ("Position", "Item", "Location")
MAX_PHOTOS = 10  # sent with one request from the browser; a phone's field report holds more
MAX_WAITING = 50  # requests one person who may only view can have waiting at once
SHOWN_AFTER = 30  # days an answer stays on My work
WARN_DAYS = 14  # how long before its last day a request nobody has answered says so
MAX_ALREADY = 10  # open jobs shown while somebody types
_RANK = {p: n for n, p in enumerate(PRIORITIES)}


class _Taken(Exception):
    """Somebody else's answer got there first: this job isn't opened."""


# ---- projectors ---------------------------------------------------------------------------

def _made(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"made": True, "priority": p["priority"]})


def _answered(s: GraphStore, org: str, p: dict, answer: dict | None) -> None:
    node = s.node(org, p["id"])
    if (node.get("answers") or 0) != p["after"]:
        return  # somebody else's answer got there first
    before = (node.get("answer") or {}).get("work_order_id")
    if before:
        s.delete_edge(org, "ANSWERS", before, p["id"])
    s.patch_node(org, p["id"], {"answers": p["after"] + 1, "answer": answer and {
        **answer, **{k: p[k] for k in ("by", "by_name", "on")}}})
    if answer and answer.get("work_order_id"):
        # A job raised for it opens in the next event: until then this edge has no node at its near end.
        s.put_edge(org, "ANSWERS", answer["work_order_id"], p["id"])


def _raised(s: GraphStore, org: str, p: dict) -> None:
    _answered(s, org, p, {"kind": "raised", "work_order_id": p["work_order_id"]})


def _linked(s: GraphStore, org: str, p: dict) -> None:
    _answered(s, org, p, {"kind": "linked", "work_order_id": p["work_order_id"]})


def _declined(s: GraphStore, org: str, p: dict) -> None:
    _answered(s, org, p, {"kind": "declined", "reason": p["reason"]})


def _reopened(s: GraphStore, org: str, p: dict) -> None:
    _answered(s, org, p, None)


PROJECTORS = {"request.made": _made, "request.raised": _raised, "request.linked": _linked,
              "request.declined": _declined, "request.reopened": _reopened}


# ---- what somebody who may only view can write ----------------------------------------------

def reporter_may(m, type: str, payload: dict) -> bool:
    """Whether an event is one that somebody who may only view the workspace can still write: a request they
    make, and the photos they send with it. Nothing else, on anybody's record or on their own."""
    if type == "capture.created":
        return payload.get("by") == m.actor and m.s.node(m.org, payload["id"]) is None
    if type == "request.made":
        return _their_own(m, payload["id"]) and not m.s.node(m.org, payload["id"]).get("made")
    if type == "photo.added":
        return _their_own(m, payload["target_id"])
    return False


def _their_own(m, id: str) -> bool:
    node = m.s.node(m.org, id, "Capture")
    return bool(node and m.actor and node.get("by") == m.actor and not node.get("expired"))


# ---- the words, for a job --------------------------------------------------------------------

def title_of(words: str, number) -> str:
    """A request's title: its first line, shortened to fit; with no words, its number."""
    first = next((line.strip() for line in (words or "").splitlines() if line.strip()), "")
    return shortened(first)[0] or f"Request {number}"


def _in_pieces(text: str) -> list[str]:
    """Text as pieces that each fit one note, cut at a line or a word where there is one."""
    out = []
    while len(text) > LONG_TEXT:
        room = text[:LONG_TEXT]
        cut = max(room.rfind("\n"), room.rfind(" "))
        cut = cut if cut > LONG_TEXT // 2 else LONG_TEXT
        out.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    return [*out, text]


def _who(m) -> str:
    """The name of whoever is acting, as an answer keeps it."""
    known = m.people.named(m.actor) if m.people and m.actor else None
    return str(known or m.signed_in_as or m._person(m.actor)["name"])[:120]


# ---- the operations on the graph (a mixin of Maintenance) -------------------------------------

class RequestOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: what becomes of a request. What it says is
    kept outside the graph, so :class:`Requests` reads it and hands it to these."""

    def request_made(self, capture_id: str, priority=None) -> None:
        """A report that has just arrived is a request, this urgent (once: sent again, nothing changes)."""
        node = self._capture(capture_id)
        if not node.get("made"):
            self._emit("request.made", {"id": node["id"], "priority": priority_of(priority) or "normal",
                                        "on": self.today()})

    def _request(self, request_id) -> dict:
        return self._get(str(request_id or ""), "Capture")

    def _answer_job(self, node: dict) -> dict | None:
        """The job that answers a request, if it was ever opened."""
        held = (node.get("answer") or {}).get("work_order_id")
        return self.s.node(self.org, held, "WorkOrder") if held else None

    def _stands(self, node: dict) -> bool:
        """Whether a request's answer holds: declined, or on a job that wasn't cancelled."""
        answer = node.get("answer")
        if not answer or answer["kind"] == "declined":
            return bool(answer)
        job = self._answer_job(node)
        return job is not None and job["status"] != "cancelled"

    def request_state(self, node: dict) -> str:
        """new: nobody has answered it; taken_up: it's on a job, or was marked read or done with none (a job
        that was cancelled is shown as that, until somebody answers it again); declined."""
        answer = node.get("answer")
        if answer:
            if answer["kind"] == "declined":
                return "declined"
            if self._answer_job(node) is not None:
                return "taken_up"
        return "new" if answer or node["status"] == "new" else "taken_up"

    def _deletes_soon_on(self, node: dict) -> str | None:
        """The day a request nobody has answered loses what it says, from WARN_DAYS before it; None sooner than that,
        once it's answered, and while it's kept."""
        day = node.get("expires_on")
        if not day or node.get("keep") or node.get("expired") or day > _plus(self.today(), WARN_DAYS):
            return None
        return day if self.request_state(node) == "new" else None

    def _request_subject(self, node: dict) -> dict | None:
        """The asset or place a request is about: the first it names, or what the job it names is on."""
        about = self.s.out(self.org, node["id"], "ABOUT")
        for kind in SUBJECTS:
            for n in about:
                if n["label"] == kind:
                    return n
        job = next((n for n in about if n["label"] == "WorkOrder"), None)
        return next((n for n in self.s.out(self.org, job["id"], "ON") if n["label"] in SUBJECTS), None) if job else None

    def _not_answered(self, node: dict) -> None:
        """Refused where somebody has answered it already, with how."""
        if not self._stands(node):
            return
        answer, job = node["answer"], self._answer_job(node)
        who = f"{answer['by_name']} " if answer.get("by_name") else ""
        if answer["kind"] == "declined":
            raise Invalid(f"{who or 'Somebody '}declined this request on {date_text(answer['on'], 'exact')}. Open it "
                          "again first.")
        done = f"This request is on job #{job['number']} already."
        raise Invalid(done if answer["kind"] == "raised" else f"{done} Open it again first to answer it another way.")

    def _record_answer(self, node: dict, kind: str, **more) -> None:
        """Write an answer, and check that it's the one that stands."""
        said = {**more, "by": self.actor, "by_name": _who(self), "on": self.today()}
        self._emit(f"request.{kind}", {"id": node["id"], "after": node.get("answers") or 0, **said})
        if self._request(node["id"]).get("answer") != (None if kind == "reopened" else {"kind": kind, **said}):
            raise _Taken

    def _mark_dealt_with(self, node: dict, status: str) -> None:
        """The report's own status follows: done starts its shorter keep time."""
        if node["status"] != status:
            self.set_capture_status(node["id"], status, node.get("status_note") or "")

    def _photos_onto(self, node: dict, work_order_id: str) -> None:
        for photo in self.photos_of(node["id"]):
            if self.s.edge(self.org, "OF", photo["id"], work_order_id) is None:
                self._emit("photo.linked", {"id": photo["id"], "target_id": work_order_id, "on": self.today()})

    def keep_on_job(self, node: dict) -> None:
        """Before a report's content goes: any photo that came after its job was raised goes onto the job."""
        if self._stands(node) and node["answer"].get("work_order_id"):
            self._photos_onto(node, node["answer"]["work_order_id"])

    def raise_request(self, request_id, title, notes, on_id=None, priority=None, due=None, people=None) -> dict:
        """Raise the job a request asks for: this title and these notes (what it said), on the asset or place it
        is about unless ``on_id`` says another, as urgent as it said unless ``priority`` does ('' none). Its photos
        go onto the job, and the two are linked both ways. A request has one job: asked again, or by two people at
        once, the first is given back with ``already_raised``. An approval rule may hold it."""
        self._need_work_management()
        node = self._request(request_id)
        if self._stands(node) and node["answer"]["kind"] == "raised":
            self.not_asked_for()
            job = self._answer_job(node)
            return {**self.work_order(job["id"]), "already_raised": True,
                    "message": f"#{job['number']} was already raised for this, so no second job was made."}
        self._not_answered(node)
        title, pieces = _text(title, "title", required=True), _in_pieces(str(notes or "").strip())
        if sum(len(x) + len("2026-01-01: \n") for x in pieces) > MAX_NOTES:
            raise Invalid(f"That's more than a job's notes can hold ({MAX_NOTES:,} characters). Shorten the notes.")
        subject = self.s.node(self.org, str(on_id)) if on_id else self._request_subject(node)
        if on_id and (subject is None or subject["label"] not in SUBJECTS):
            raise NotFound(on_id)
        if subject is None:
            raise Invalid("The request doesn't say what it's about. Say which asset or place the job is on.",
                          agent="on_id: a position, an item or a location.")
        urgency = priority_of(node.get("priority") if priority is None else priority)
        due = _day(due, "due date") if due else None
        given = None if people is None else self._people_given(people)

        def write(approval) -> dict:
            if approval is None:  # no rule holds this one, but one raised another way may be waiting
                self._no_job_waits(node)
            elif node["status"] == "done" and self._done_since(approval):
                self.not_asked_for()
            return self._raise(node, subject, title, pieces, urgency, due, given)

        self.try_before_asking("raise_job", lambda copy: copy._raise(node, subject, title, pieces, urgency, due, given))
        change = {"do": "requests.raise_job", "args": {
            "request_id": node["id"], "title": title, "notes": "\n".join(pieces), "on_id": subject["id"],
            "priority": urgency or "", **({"due": due} if due else {}), **({"people": given} if given is not None else {})}}
        where = {"Position": "position_ids", "Item": "item_ids", "Location": "location_ids"}[subject["label"]]
        return self.decide_one("raise_job", {
            where: [subject["id"]], "still": {"answers": node.get("answers") or 0}, "was_done": node["status"] == "done",
            "says": [f"Raise a job on {subject['name']} from request {node['number']}: “{title}”"]},
            change, {"id": node["id"], "name": title}, write)

    def jobs_waiting(self, request_ids) -> dict[str, dict]:
        """The jobs raised from these requests that wait for approval, so aren't open yet: by request, what each waits
        for (the approval's row), on its own or as one of a draft's changes. Not one made already and approved after."""
        ids, out = set(request_ids), {}
        for r in self._waiting_requests() if ids and is_team(self.org) else ():
            found = set() if r["after"] else ids & self._raises(r)
            out.update(dict.fromkeys(found, self._request_row(r)) if found else {})
        return out

    def _done_since(self, approval_id: str) -> bool:
        """Whether a request that's done now wasn't when its job was sent for approval: two people at the same moment,
        as the approval closes by itself."""
        return not self._get(approval_id, "ApprovalRequest")["context"].get("was_done", True)

    def _settled(self, node: dict, how: str) -> None:
        """A request has just been answered, or marked done (``how``: "request #12 was declined"). An approval still
        waiting to raise a job from it asks for something that can't happen now, so it closes by itself, saying so."""
        for r in self._waiting_requests():
            if not r["after"] and r["id"] != self.trying_for and node["id"] in self._raises(r):
                self._overtake(r, how)

    def _no_job_waits(self, node: dict) -> None:
        """Refused while a job raised from this request waits for approval, unless this one has been approved."""
        waits, own = self.jobs_waiting([node["id"]]).get(node["id"]), self.trying_for
        if waits and waits["id"] != own and not (own and self._approval(own)["status"] == "approved"):
            raise Changed(f"A job for this request is waiting for approval already, sent by {waits['asked_by']['name']}. "
                          "Withdraw that request for approval first.")

    def _raise(self, asked: dict, subject: dict, title: str, pieces: list[str], priority: str | None, due: str | None,
               people: list[dict] | None) -> dict:
        with self.s.exclusive():  # one at a time in this process; the claim settles it between processes
            self._memo.clear()
            node = self._request(asked["id"])
            if (node.get("answers") or 0) != (asked.get("answers") or 0):
                raise Changed(ANSWERED_MEANWHILE)
            on = {f"{subject['label'].lower()}_id": subject["id"]}
            try:
                job = self.with_who(lambda: self.open_work_order(
                    on.pop("position_id", None), title, type="corrective", due=due, notes=pieces[0], **on,
                    claim=lambda job_id: self._record_answer(node, "raised", work_order_id=job_id)), people, priority or "")
            except _Taken:
                raise Changed(ANSWERED_MEANWHILE) from None
            for more in pieces[1:]:
                self._emit("note.appended", {"id": job["id"], "on": self.today(), "text": more})
            self._photos_onto(node, job["id"])
            self._settled(node, f"job #{job['number']} was raised for request #{node['number']}")
            self._mark_dealt_with(node, "done")
        return {**self.work_order(job["id"]), "already_raised": False, "message": ""}

    def link_request(self, request_id, work_order_id, notes) -> dict:
        """A request about a job that's open already: what it says is added to the job's notes, with its photos."""
        self._need_work_management()
        with self.s.exclusive():
            self._memo.clear()
            node, job = self._request(request_id), self._get(str(work_order_id or ""), "WorkOrder")
            if self._stands(node) and node["answer"].get("work_order_id") == job["id"]:
                return self.work_order(job["id"])
            self._not_answered(node)
            if job["status"] not in OPEN_STATUSES:
                raise Invalid(f"Job #{job['number']} is {job['status']}. Pick one that's open, or raise a job.")
            pieces = _in_pieces(str(notes or "").strip())
            if len(job.get("notes") or "") + sum(len(x) + len("2026-01-01: \n") for x in pieces) > MAX_NOTES:
                raise Invalid(f"What it says won't fit in the notes of job #{job['number']}: they hold {MAX_NOTES:,} "
                              "characters. Shorten them first, or raise a job of its own.")
            try:
                self._record_answer(node, "linked", work_order_id=job["id"])
            except _Taken:
                raise Changed(ANSWERED_MEANWHILE) from None
            for text in filter(None, pieces):
                self._emit("note.appended", {"id": job["id"], "on": self.today(), "text": text})
            self._photos_onto(node, job["id"])
            self._settled(node, f"request #{node['number']} was added to job #{job['number']}")
            self._mark_dealt_with(node, "done")
        return self.work_order(job["id"])

    def decline_request(self, request_id, reason) -> dict:
        """Say no to a request, and why: whoever made it reads the reason."""
        reason = _text(reason, "reason", required=True)
        with self.s.exclusive():
            self._memo.clear()
            node = self._request(request_id)
            self._not_answered(node)
            try:
                self._record_answer(node, "declined", reason=reason)
            except _Taken:
                raise Changed(ANSWERED_MEANWHILE) from None
            self._settled(node, f"request #{node['number']} was declined")
            self._mark_dealt_with(node, "done")
        return self._request(request_id)

    def reopen_request(self, request_id) -> dict:
        """Put a request back with the new ones: it was declined, or linked to a job it isn't about, or its job
        was cancelled, or it was marked read or done. One with a job of its own waits on that job instead."""
        with self.s.exclusive():
            self._memo.clear()
            node = self._request(request_id)
            job = self._answer_job(node)
            if node.get("answer"):
                if node["answer"]["kind"] == "raised" and self._stands(node):
                    raise Invalid(f"Job #{job['number']} was raised for this. " + (
                        "Cancel the job first." if job["status"] in OPEN_STATUSES else
                        "That job is closed: if the problem is back, report it again."))
                try:
                    self._record_answer(node, "reopened")
                except _Taken:
                    raise Changed(ANSWERED_MEANWHILE) from None
            self._mark_dealt_with(node, "new")
        return self._request(request_id)

    # ---- reading ---------------------------------------------------------------------------

    def requests_new(self) -> int:
        """How many requests nobody has answered yet: the number on the menu."""
        return self.requests_waiting()["new"]

    def requests_waiting(self) -> dict:
        """The requests nobody has answered yet, for Home: {new, urgent, high}, how many and how many of them
        were sent as urgent and as high priority."""
        waiting = [n.get("priority") for n in self.s.nodes(self.org, "Capture")
                   if not n.get("expired") and self.request_state(n) == "new"]
        return {"new": len(waiting), "urgent": waiting.count("urgent"), "high": waiting.count("high")}

    def _requests_view(self, work_order_id: str) -> dict:
        """For a job's read: ``requests``, those it answers, where there are any."""
        found = sorted(self.s.out(self.org, work_order_id, "ANSWERS"), key=lambda n: n["number"])
        rows = [{"id": n["id"], "number": n["number"], "how": n["answer"]["kind"], "by": n.get("by"),
                 "by_name": n.get("by_name") or "", "made_on": n["created_on"], "expired": bool(n.get("expired"))}
                for n in found if n["label"] == "Capture" and n.get("answer")]
        return {"requests": rows} if rows else {}

    def _answer_view(self, node: dict) -> dict | None:
        """What became of a request: how, who, when, why it was declined, and its job as it stands now."""
        answer = node.get("answer")
        if not answer:
            return None
        job = self._answer_job(node)
        if answer["kind"] != "declined" and job is None:
            return None  # raised, and the job never opened
        out: dict[str, Any] = {k: answer.get(k) for k in ("kind", "by_name", "on", "reason")}
        if job and work_management_on(self):  # off: jobs are hidden
            out["work_order"] = {k: job.get(k) for k in ("id", "number", "title", "status", "planned_for", "due", "closed",
                                                         "cancel_reason")}
        return out

    def already_reported(self, on_id) -> dict:
        """What's open on an asset or place already, for somebody about to report a problem there: ``jobs`` (on it,
        on what's fitted there, or on something inside it) and the requests ``waiting`` for an answer: about the same,
        and about what it's part of and the place it's in, so nobody sends one again. Each is {id, on: {id, name},
        where}: ``here``, ``inside`` or ``around``."""
        node = self.s.node(self.org, str(on_id or ""))
        if node is None or node["label"] not in SUBJECTS:
            raise NotFound(on_id)
        ids = self._with_inside(node)
        rows: list[dict] = []
        if work_management_on(self):
            for w in self.s.nodes(self.org, "WorkOrder"):
                on = next((n for n in self.s.out(self.org, w["id"], "ON")), None) if w["status"] in OPEN_STATUSES else None
                if on is not None and on["id"] in ids:
                    rows.append({**{k: w.get(k) for k in ("id", "number", "title", "type", "status", "planned_for", "due")},
                                 "on": {"id": on["id"], "name": on["name"]}, "here": on["id"] == node["id"]})
        rows.sort(key=lambda r: (r["type"] == "preventive", not r["here"], -r["number"]))
        around = self._around(node)
        waiting: list[dict] = []
        for n in self.s.nodes(self.org, "Capture"):
            if n.get("expired") or self.request_state(n) != "new":
                continue
            on = self._request_subject(n)
            if on is not None and (on["id"] in ids or on["id"] in around):
                waiting.append({"id": n["id"], "number": n["number"], "on": {"id": on["id"], "name": on["name"]},
                                "where": "here" if on["id"] == node["id"] else "inside" if on["id"] in ids else "around"})
        waiting.sort(key=lambda r: (("here", "inside", "around").index(r["where"]), -r["number"]))
        return {"jobs": rows[:MAX_ALREADY], "more_jobs": max(0, len(rows) - MAX_ALREADY),
                "waiting": waiting[:MAX_ALREADY], "more_waiting": max(0, len(waiting) - MAX_ALREADY)}

    def _around(self, node: dict) -> set[str]:
        """What an asset is part of, up to the top, with what's fitted at each, and the place it's in; nothing for a place."""
        if node["label"] == "Location":
            return set()
        at = node["id"]
        ids: set[str] = set()
        if node["label"] == "Item":
            fitment = self._current_fitment_of_item(at)
            fitted = self.s.out(self.org, fitment["id"], "AT") if fitment else []
            if not fitted:
                return ids
            at = fitted[0]["id"]
            ids.add(at)
        ids |= {a["id"] for a in self._position_path(at)}
        ids |= self._fitted_at(ids)
        place = self._located(at)[0]
        return ids | ({place["id"]} if place else set())

    def _with_inside(self, node: dict) -> set[str]:
        """An asset with what's in it (its parts, and the items fitted to them); a place with nothing more."""
        ids = {node["id"]}
        if node["label"] == "Item":
            fitment = self._current_fitment_of_item(node["id"])
            at = self.s.out(self.org, fitment["id"], "AT") if fitment else []
            return ids | {n["id"] for n in at[:1]}
        if node["label"] == "Position":
            ids |= set(self._report_scope(node["id"]))
            ids |= self._fitted_at(ids)
        return ids

    def _fitted_at(self, ids: set[str]) -> set[str]:
        """The items fitted now at the positions among ``ids``."""
        fitments = [self.current_fitment(i) for i in ids if self.s.node(self.org, i, "Position")]
        return {n["id"] for f in fitments if f and f.get("id") for n in self.s.inn(self.org, f["id"], "IN")}


ANSWERED_MEANWHILE = "Somebody else has just answered this request. Reload the page to see how."


# ---- requests with what they say ----------------------------------------------------------------

class Requests:
    """One workspace's requests, words and all: the graph (``m``) and its field reports' content."""

    def __init__(self, m, captures: Captures):
        self.m, self.captures = m, captures

    # -- making one

    def make(self, key, words, on_id=None, priority=None, by_name: str = "") -> dict:
        """A new request. ``key``: made by whoever sends it, so sending it again gives the same one. ``words``: what's
        wrong, the one thing it needs. ``on_id``: the asset, item or place it's about."""
        m = self.m
        words = str(words or "").replace("\r\n", "\n").replace("\r", "\n").strip()
        if not words:
            raise Invalid("Say what's wrong.")
        if len(words) > LONG_TEXT:
            raise Invalid(f"That's {len(words):,} characters; a request holds {LONG_TEXT:,}. Shorten it.")
        priority = priority_of(priority) or "normal"
        id = self._id_of(m.actor or "", key)
        if m.s.node(m.org, id, "Capture") is None:
            self._check_subject(on_id)
            self._room()
        made = self.captures.create(id, notes=words, about=[on_id] if on_id else None, by_name=by_name, via="app",
                                    priority=priority)
        return {**self.get(id), "created": made["created"]}

    def _id_of(self, *parts) -> str:
        """An id of this workspace's own, from what the sender made: nobody can name another workspace's record."""
        key = str(parts[-1] or "")
        if not 8 <= len(key) <= 100:
            raise Invalid("A request's key is 8 to 100 characters its sender makes up, such as a UUID.")
        return hashlib.sha256("\n".join([self.m.org, *parts[:-1], key]).encode()).hexdigest()[:32]

    def _check_subject(self, on_id) -> None:
        if not on_id:
            return
        node = self.m.s.node(self.m.org, str(on_id))
        if node is None or node["label"] not in SUBJECTS:
            raise Invalid("That asset or place isn't there any more. Pick another, or leave it out and say where it is.")
        if node["label"] == "Position" and node["id"] in self.m._design_ids():
            raise Invalid(f"{node['name']} is in a product's design. Report it on one of the items built from it.")

    def _room(self) -> None:
        """Somebody who may only view has a limit, so one person can't fill the list for everyone."""
        m = self.m
        if m.may_still is None:
            return
        waiting = sum(1 for n in m.s.nodes(m.org, "Capture")
                      if n.get("by") == m.actor and not n.get("expired") and m.request_state(n) == "new")
        if waiting >= MAX_WAITING:
            raise LimitReached(f"You have {waiting} requests waiting for an answer, the most one person can. Ask the "
                               "people who plan the work to look at them.")

    def add_photo(self, request_id, key, raw: bytes) -> dict:
        """One photo for a request, by whoever made it or a planner. ``key``: as :meth:`make`'s."""
        from backend.maintenance import photos as photos_mod

        m = self.m
        node = m._capture(str(request_id or ""), live=True)
        photo_id = self._id_of(node["id"], key)
        if m.s.node(m.org, photo_id, "Photo") is None:
            if m.may_still is not None and not _their_own(m, node["id"]):
                m._may_write()  # refused, before anything is kept
            if len(m.photos_of(node["id"])) >= MAX_PHOTOS:
                raise LimitReached(f"A request holds at most {MAX_PHOTOS} photos.")
            m.check_limits()
            m.check_photo_quota()
            cleaned, store = photos_mod.clean(raw), self.captures.photos
            if not self.captures.files.claim(photo_id, m.org):
                raise unusable_id(key, "photo's key")
            store.put(photo_id, "full", cleaned["full"])
            store.put(photo_id, "thumb", cleaned["thumb"])
            try:
                m.record_capture_photo(node["id"], photo_id, cleaned)
            except Exception:
                if m.s.node(m.org, photo_id, "Photo") is None:
                    store.delete(photo_id)
                raise
            if m.may_still is None:  # the job is a planner's to change; else expire_capture sees to it
                m.keep_on_job(m._capture(node["id"]))
        return {"id": photo_id}

    # -- answering one

    def _content(self, node: dict) -> str:
        return "" if node.get("expired") else str((self.captures.files.content(node["id"], self.m.org) or {}).get("notes") or "")

    def _as_said(self, node: dict, words: str) -> str:
        """What a job's notes take from a request: who asked, when, and all of it."""
        who = f" from {node['by_name']}" if node.get("by_name") else ""
        return f"Request {node['number']}{who}, {date_text(node['created_on'], 'exact')}" + (f":\n{words}" if words else ".")

    def raise_job(self, request_id, title=None, notes=None, on_id=None, priority=None, due=None, people=None) -> dict:
        node = self.m._request(request_id)
        words = self._content(node)
        return self.m.raise_request(
            node["id"], title_of(words, node["number"]) if title is None else title,
            self._as_said(node, words) if notes is None else notes, on_id, priority, due, people)

    def link(self, request_id, work_order_id) -> dict:
        node = self.m._request(request_id)
        return self.m.link_request(node["id"], work_order_id, self._as_said(node, self._content(node)))

    def decline(self, request_id, reason) -> dict:
        return self.get(self.m.decline_request(request_id, reason)["id"])

    def reopen(self, request_id) -> dict:
        return self.get(self.m.reopen_request(request_id)["id"])

    # -- reading

    def _row(self, node: dict, words: str) -> dict:
        m, subject = self.m, self.m._request_subject(node)
        media = [] if node.get("expired") else self.captures._media(node)
        answer = m._answer_view(node)
        job = (answer or {}).get("work_order")
        title = title_of(words, node["number"]) if words else (job or {}).get("title") or title_of("", node["number"])
        return {
            "id": node["id"], "number": node["number"], "title": title, "state": m.request_state(node),
            "words": shortened(words, 300)[0], "priority": node.get("priority"), "by": node.get("by"),
            "by_name": node.get("by_name") or "", "made_on": node["created_on"], "made_at": node["received_at"],
            "taken_at": node["taken_at"], "on": self._subject_view(subject),
            "photos": [x["id"] for x in media if x["kind"] == "photo"],
            "sounds": sum(1 for x in media if x["kind"] == "audio"), "files": sum(1 for x in media if x["kind"] == "file"),
            "answer": answer, "status": node["status"], "status_note": node.get("status_note") or "",
            "status_on": node.get("status_on"), "keep": bool(node.get("keep")), "expires_on": node.get("expires_on"),
            "expired": bool(node.get("expired")), "expired_on": node.get("expired_on"),
            "deletes_soon_on": m._deletes_soon_on(node),
        }

    def _subject_view(self, node: dict | None) -> dict | None:
        if node is None:
            return None
        m = self.m
        above = m._position_path(node["id"]) if node["label"] == "Position" else \
            m._location_path(node["id"]) if node["label"] == "Location" else []
        return {"id": node["id"], "kind": node["label"].lower(), "name": node["name"],
                "path": " › ".join(a["name"] for a in above), "retired": bool(node.get("retired"))}

    def get(self, request_id) -> dict:
        """One request: everything it says, what's attached, and what became of it."""
        node = self.m._request(request_id)
        words = self._content(node)
        whole = self.captures._view(node, None if node.get("expired") else self.captures.files.content(node["id"], self.m.org),
                                    full=True)
        waiting = [r for r in self.m.approvals_about(node["id"]) if r["status"] == "waiting"]
        return {**{k: whole[k] for k in ("media", "location", "clock_suspect", "device_tz", "about", "about_missing",
                                         "media_expected", "media_arrived", "complete")},
                **self._row(node, words), "words": words, "approval": waiting[0] if waiting else None}

    def list(self, state: str | None = None, mine: bool = False, on_id: str | None = None, limit: int = 100) -> dict:
        """Requests: the new ones first the most urgent, then the newest; the answered ones by when they were
        answered. ``counts``: how many of each state, and ``deletes_soon``: how many nobody has answered lose what
        they say within WARN_DAYS, and the first day one does; both whatever ``state`` was asked for."""
        if state and state not in STATES:
            raise Invalid(f"The state is one of {', '.join(STATES)}.")
        m = self.m
        nodes = [n for n in (m.s.inn(m.org, str(on_id), "ABOUT") if on_id else m.s.nodes(m.org, "Capture"))
                 if n["label"] == "Capture" and not n.get("expired") and (not mine or n.get("by") == m.actor)]
        states = {n["id"]: m.request_state(n) for n in nodes}
        found = [n for n in nodes if not state or states[n["id"]] == state]
        found.sort(key=lambda n: (n["received_at"], n["number"]), reverse=True)
        found.sort(key=lambda n: (n.get("answer") or {}).get("on") or n.get("status_on") or "", reverse=True)
        found.sort(key=lambda n: (STATES.index(states[n["id"]]),
                                  _RANK[n.get("priority") or "normal"] if states[n["id"]] == "new" else 0))
        limit = max(1, min(int(limit or 100), 500))
        soon = sorted(filter(None, map(m._deletes_soon_on, nodes)))
        return {"requests": self._rows(found[:limit]), "total": len(found),
                "counts": {s: sum(1 for x in states.values() if x == s) for s in STATES},
                "deletes_soon": {"count": len(soon), "first_on": soon[0] if soon else None},
                "keep_days": _captures.KEEP_DAYS, "keep_days_done": _captures.KEEP_DAYS_DONE}

    def _rows(self, nodes: list[dict]) -> list[dict]:
        said = self.captures.files.contents([n["id"] for n in nodes if not n.get("expired")], self.m.org)
        waiting = self.m.jobs_waiting(n["id"] for n in nodes)
        return [{**self._row(n, str((said.get(n["id"]) or {}).get("notes") or "")), "approval": waiting.get(n["id"])}
                for n in nodes]

    def mine(self) -> list[dict]:
        """What became of what the reader reported, for My work: all that wait, those on a job that's open, and the
        rest until SHOWN_AFTER days after they were answered. One whose words have gone by then has its job's title."""
        m, today = self.m, self.m.today()
        if not m.actor:
            return []

        def still(n: dict) -> bool:
            state, job = m.request_state(n), m._answer_job(n)
            if state == "new":
                return not n.get("expired")
            if job is not None and job["status"] in OPEN_STATUSES:
                return True
            ended = (job or {}).get("closed") or (n.get("answer") or {}).get("on") or n.get("status_on") or n["created_on"]
            return _plus(ended, SHOWN_AFTER) >= today

        found = [n for n in m.s.nodes(m.org, "Capture") if n.get("by") == m.actor and still(n)]
        found.sort(key=lambda n: (n["received_at"], n["number"]), reverse=True)
        return self._rows(found[:100])

    def already(self, on_id) -> dict:
        """:meth:`RequestOps.already_reported`, with what the waiting requests say."""
        out = self.m.already_reported(on_id)
        rows = self._rows([self.m._request(w["id"]) for w in out["waiting"]])
        return {**out, "waiting": [{**{k: r[k] for k in ("id", "number", "title", "by_name", "made_on", "priority")}, **w}
                                   for r, w in zip(rows, out["waiting"])]}
