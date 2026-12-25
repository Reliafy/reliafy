"""Drafts: changes to the maintenance plan prepared together, looked at, then written in one go.

A draft (node ``PlanDraft``) is a stored list of write actions, the same ``{do, args, ref?, confirm?}``
that ``maintenance apply`` takes (apply.py). It is never a copy of the plan: until it's issued the plan
is what it was, and every read of it answers as if the draft weren't there.

``draft_context`` and the preview run the changes on a throwaway copy of the workspace
(store.scratch_copy), through the same actions as anywhere else (mcp_tools/write_actions.py), so what a draft shows
is what issuing it writes.

**Someone else changed the same thing.** With each save the draft keeps its *starting point*: for every
existing record the changes write to, that record's own fields as they were (what was done, read or
raised since isn't part of it: a task done meanwhile is not a change to the plan). A record that no
longer matches is a conflict: the draft shows what it was, what it is and what the draft makes it, and
can't be issued until it has been previewed again, which takes the new starting point.

**Issuing is all or nothing.** The changes run on a copy first; any refusal and nothing is written. What
they came to is then one event in the log, ``plan_draft.issued``, holding the events in order, each
carrying the ``draft_id`` (as ``op.applied`` does for a device's change, sync.py). One event is appended
whole or not at all, so a restart half way can't leave half a draft behind. ``issue_draft`` is the only
way a draft is written. Whether it needs somebody's approval first is asked there, of what the changes did
on the copy (approvals/gate.py); one that's waiting for approval is issued only with it.

**A change held for approval is a draft too**, of that one change: a tool's action as ``{do, args}``, or a
screen's own (``app.<route function>``, with what was sent), which nobody can write into a draft by hand.

Trying the changes on a large workspace takes seconds, so it's done with nothing locked, and written only
if nothing else was written to the workspace meanwhile (long_work.py).

New events (older logs replay unchanged): ``plan_draft.opened``, ``.edited``, ``.previewed``, ``.sent``,
``.returned``, ``.withdrawn`` and ``.issued``.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections import Counter

from backend.maintenance import apply as _apply
from backend.maintenance import plan_jobs as _plan_jobs
from backend.maintenance import plan_year as _plan_year
from backend.maintenance import rcm_decisions
from backend.maintenance.approvals import gate as _gate
from backend.maintenance.approvals.says import edit_words
from backend.maintenance import store as _store
from backend.maintenance.long_work import when_settled
from backend.maintenance.plan_dates import WORDS as COUNTS_FROM
from backend.maintenance.plans import OFTEN
from backend.maintenance.restart_visits import in_force
from backend.maintenance.store import GraphStore, new_id
from backend.maintenance.core.errors import Changed, Invalid
from backend.maintenance.core.helpers import _text

logger = logging.getLogger(__name__)

STATUSES = ("open", "sent", "issued", "withdrawn")
#: Drafts one workspace may keep, issued and withdrawn ones included.
MAX_DRAFTS = 5000
#: A draft's changes, and what issuing one comes to, as bytes of JSON: one record in the log each.
MAX_CHANGES_BYTES = 1_000_000
MAX_ISSUE_BYTES = 8_000_000
#: Records whose fields are kept one by one in a starting point; past this many, a fingerprint each.
MAX_DETAILED = 200
_LONG = 200  # a longer value is kept as its fingerprint

# ---- the projectors ------------------------------------------------------------------


def _history(node: dict, what: str, p: dict) -> list[dict]:
    entry = {"what": what, "on": p.get("on"), "by": p.get("by"), "by_name": p.get("by_name") or "",
             "note": p.get("note") or ""}
    return [*(node.get("history") or []), entry]


def _opened(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "PlanDraft", {
        "number": p["number"], "title": p["title"], "reason": p.get("reason") or "", "plan_id": p.get("plan_id"),
        "changes": p.get("changes") or [], "basis": p.get("basis") or {}, "jobs": {}, "status": "open",
        "by": p.get("by"), "by_name": p.get("by_name") or "", "on": p["on"], "issued_on": None,
        "history": _history({}, "opened", p)})
    if p.get("plan_id"):
        s.put_edge(org, "DRAFT_OF", p["id"], p["plan_id"])


def _edited(s: GraphStore, org: str, p: dict) -> None:
    node = s.node(org, p["id"])
    s.patch_node(org, p["id"], {k: p[k] for k in ("title", "reason", "changes", "basis", "jobs") if k in p}
                 | {"edited_on": p["on"], "edited_by": p.get("by"), "history": _history(node, "edited", p)})


def _previewed(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"basis": p["basis"], "previewed_on": p["on"], "previewed_by": p.get("by")})


def _sent(s: GraphStore, org: str, p: dict) -> None:
    node = s.node(org, p["id"])
    s.patch_node(org, p["id"], {"status": "sent", "sent_on": p["on"], "approval_id": p.get("approval_id"),
                                "history": _history(node, "sent", p)})


def _returned(s: GraphStore, org: str, p: dict) -> None:
    node = s.node(org, p["id"])
    s.patch_node(org, p["id"], {"status": "open", "sent_on": None, "approval_id": None,
                                "history": _history(node, "returned", p)})


def _withdrawn(s: GraphStore, org: str, p: dict) -> None:
    node = s.node(org, p["id"])
    s.patch_node(org, p["id"], {"status": "withdrawn", "withdrawn_on": p["on"],
                                "history": _history(node, "withdrawn", p)})


def _issued(s: GraphStore, org: str, p: dict) -> None:
    """The draft's changes, as the events they came to, in order; then the draft itself. Two people
    issuing it at the same moment: the first in the log counts and the second changes nothing."""
    from backend.maintenance.projectors.registry import PROJECTORS as every  # it imports this module

    node = s.node(org, p["id"])
    if node.get("status") in ("issued", "withdrawn"):
        return
    for e in p["events"]:
        every[e["type"]](s, org, e["payload"])
    s.patch_node(org, p["id"], {
        "status": "issued", "issued_on": p["on"], "issued_by": p.get("by"), "issued_by_name": p.get("by_name") or "",
        "issue_id": p["issue_id"],
        "approval_id": p.get("approval_id"), "note": p.get("note") or "", "result": p.get("result") or {},
        "history": _history(node, "issued", p)})


PROJECTORS = {
    "plan_draft.opened": _opened, "plan_draft.edited": _edited, "plan_draft.previewed": _previewed,
    "plan_draft.sent": _sent, "plan_draft.returned": _returned, "plan_draft.withdrawn": _withdrawn,
    "plan_draft.issued": _issued,
}

# ---- a record's own fields: what a conflict is judged by --------------------------------

#: Records of what happened, not of the plan: never part of a starting point.
_HAPPENED = {"Reading", "Action", "StruckAction", "Fitment", "Placement", "Stock", "LoggedEvent", "SyncOp",
             "PlanDraft", "Labour", "PartUse", "Cost", "PartOrder", "DesignApply", "Import", "ApprovalRequest", "ApprovalInbox"}
#: Fields that move as work is done or one visit is put off, and those kept beside another that says it
#: (``plan``, where the plan's dates began, beside ``counts_from``), by the label they're on ("": on any).
_MOVES = {
    "Task": {"last_done", "last_done_given", "last_done_reading", "last_done_reading_estimated", "owed_from",
             "carried_overdue", "done_before_fit", "done_for", "plan", "restart", "restarts", "credits", "visit_changes"},
    "WorkPackage": {"timing_changed", "joined", "windows", "restart", "restarts", "visit_changes"},
    "MeasurementPoint": {"latest_on"},
    "": {"out_of_service", "service_history", "note_history", "draft_id", "apply_id"},
}
#: A work order is worked on all the time: only what an edit of it sets counts.
_WORK_ORDER = ("title", "due", "planned_for", "assignee", "people", "priority", "trade", "type", "instructions", "notes")


def _fingerprint(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _fields(node: dict) -> dict:
    """A record's own fields (no id, nothing that moves as work is done)."""
    if node["label"] == "WorkOrder":
        return {k: node.get(k) for k in _WORK_ORDER if node.get(k) not in (None, "")}
    skip = _MOVES.get(node["label"], set()) | _MOVES[""] | {"id", "label"}
    # A field never set and one set to nothing are the same.
    return {k: v for k, v in node.items() if k not in skip and v not in (None, "", [], {}, False)}


def _name_of(node: dict) -> str:
    if node.get("number") is not None and node["label"] == "WorkOrder":
        return f"#{node['number']} {node.get('title') or ''}".strip()
    return str(node.get("name") or node.get("text") or node.get("title") or node.get("part_number") or node["id"])


def _starting(node: dict, detailed: bool) -> dict:
    """One record in a starting point: its label and name, and its fields (a long one as its fingerprint)
    or, past MAX_DETAILED records, one fingerprint of them all."""
    fields = _fields(node)
    out = {"label": node["label"], "name": _name_of(node)}
    if not detailed:
        return out | {"print": _fingerprint(fields)}
    return out | {"fields": {k: v if len(json.dumps(v, default=str)) <= _LONG else {"print": _fingerprint(v)}
                             for k, v in fields.items()}}


def _differs(then, now) -> bool:
    if isinstance(then, dict) and set(then) == {"print"}:
        return then["print"] != _fingerprint(now)
    return then != now


def _shown(value, field: str = ""):
    """A value for people to compare: a long one, kept as a fingerprint, can't be shown; what the next one
    counts from is in the setting's own words."""
    if field == "counts_from":
        return COUNTS_FROM["plan" if value == "plan" else "done"]
    return None if isinstance(value, dict) and set(value) == {"print"} else value


def _moved_since(node: dict) -> set[str]:
    """Fields of a record that a restart (its asset overhauled) has moved, not somebody changing the plan: a
    package's start, while the restart is what sets it, and the date a task was to fall due first."""
    if node["label"] == "WorkPackage" and in_force(node):
        return {"anchor", "hours"}
    return {"first_due", "rescheduled_on"} if node["label"] == "Task" and node.get("restart") \
        and not node.get("first_due") else set()


# ---- trying the changes -------------------------------------------------------------------


class _Numbers:
    """The real workspace's next numbers, for records made on a copy that's about to be written. Work done
    again after somebody else's change is given the same ones again, so none is skipped."""

    def __init__(self, store):
        self._store = store
        self._given: dict[tuple, list[int]] = {}
        self._used: dict[tuple, int] = {}

    def from_the_start(self) -> "_Numbers":
        self._used = {}
        return self

    def __call__(self, org: str, kind: str, floor: int = 0) -> int:
        given, used = self._given.setdefault((org, kind), []), self._used.get((org, kind), 0)
        if used == len(given):
            given.append(self._store.next_number(org, kind, floor))
        self._used[(org, kind)] = used + 1
        return given[used]


class Trial:
    """The changes run on a throwaway copy: ``copy`` (a Maintenance on it), ``failed`` (the first change
    refused, or None), ``results``, and what they wrote. ``live``: the workspace as it is, to compare with."""

    def __init__(self, live, copy, ops: list[dict], passed: dict):
        self.live, self.copy, self.ops = live, copy, ops
        self.results, self.failed = passed["results"], passed["failed"]
        self._touched: list[str] | None = None

    def events(self, draft_id: str) -> list[dict]:
        """The events the changes came to, in order, each with the draft's id."""
        return [{"type": e["type"], "payload": {**e["payload"], "draft_id": draft_id}}
                for e in self.copy.s.log.since(0)]

    def need_room(self) -> None:
        """Refused when it comes to more than one record of the log can hold (a version is held to its own
        size, plans.py): said before it's sent for approval, not after everybody has agreed."""
        events = [e for e in self.copy.s.log.since(0) if e["type"] != "plan.issued"]
        if len(json.dumps([e["payload"] for e in events], default=str)) > MAX_ISSUE_BYTES:
            raise Invalid("This comes to too much to write in one go: split it into two.")

    def touched(self) -> list[str]:
        """The records the changes wrote to (new ones too), by id: those whose fields were written, and
        both ends of every link made or taken off."""
        if self._touched is None:
            wrote = self.copy.s.org_changes(self.copy.org, 0)
            ids = dict.fromkeys(row[0] for row in wrote["nodes"])
            for row in [*wrote["edges"], *wrote["gone"]]:
                ids.setdefault(row[2])  # the thing linked from: a task to its position, a package to its task
            self._touched = list(ids)
        return self._touched

    def existing(self) -> list[dict]:
        """Those that were there before, as they are now in the workspace, with what happened left out."""
        found = (self.live.s.node(self.live.org, nid) for nid in self.touched())
        return [n for n in found if n is not None and n["label"] not in _HAPPENED and n["id"] not in self.noted()]

    def noted(self) -> set[str]:
        """Failure reports that only have it noted on them that the change an action proposed was made: that's no
        edit of the report, which goes on being worked on."""
        said = [(e["type"], e["payload"].get("id")) for e in self.copy.s.log.since(0) if e["type"].startswith("failure_report.")]
        return {i for t, i in said if t == "failure_report.plan_made"} - {i for t, i in said if t != "failure_report.plan_made"}

    def links(self) -> dict[str, bool]:
        """Every link between records already there that the changes make or take off:
        {'["TYPE", from, to]': whether it's there now}."""
        wrote = self.copy.s.org_changes(self.copy.org, 0)
        out = {}
        for _, kind, src, dst, *_ in [*wrote["edges"], *wrote["gone"]]:
            ends = [self.live.s.node(self.live.org, x) for x in (src, dst)]
            if any(n is None or n["label"] in _HAPPENED for n in ends) or ends[0]["label"] == "WorkOrder":
                continue
            out[json.dumps([kind, src, dst])] = self.live.s.edge(self.live.org, kind, src, dst) is not None
        return out

    def basis(self) -> dict:
        """The starting point: ``{records: {id: ...}, links: {...}}`` as the workspace is now."""
        nodes = self.existing()
        detailed = len(nodes) <= MAX_DETAILED
        return {"records": {n["id"]: _starting(n, detailed) for n in nodes}, "links": self.links()}


#: What each change does, in one word, for an approval rule to match on. An action not named here goes by
#: what it is: a create, a retire (anything a batch asks to be confirmed), else a change.
_KINDS = {
    "work_orders.close": "close", "work_orders.open": "raise", "work_orders.generate": "raise",
    "work_orders.cancel": "cancel", "packages.pause": "pause", "packages.resume": "resume",
    "positions.out_of_service": "pause", "items.out_of_service": "pause",
    "positions.in_service": "resume", "items.in_service": "resume",
}


def kind_of(do: str) -> str:
    """One word for what a write action does: create, change, retire, restore, pause, resume, raise, close
    or cancel."""
    if do in _KINDS:
        return _KINDS[do]
    if do in _apply.RETIRES:
        return "restore"
    return {"create": "create", "delete": "retire"}.get(_apply.classify(do), "change")


#: Where a record is: the link to follow from it, and which way ("out": from it, "in": to it).
_WHERE = {
    "Task": (("ON", "out"),), "MeasurementPoint": (("ON", "out"),), "WorkOrder": (("ON", "out"),),
    "OperatingPlan": (("RUNS_TO", "in"),), "FailureMode": (("CAN_FAIL_AS", "in"),), "Function": (("PERFORMS", "in"),),
    "FunctionalFailure": (("FAILS_AS", "in"),), "Standard": (("HELD_TO", "in"),),
}


class PlanDraftOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: drafts of changes to the plan."""

    #: The signed-in person's name, for people to read (the routes and tools set it from the session, never
    #: from what's sent). ``actor`` is their account's id.
    signed_in_as = ""

    def _signed_by(self) -> dict:
        return {"by": self.actor, "by_name": self.signed_in_as}

    # -- reading ----------------------------------------------------------------------------

    def _draft_view(self, d: dict, full: bool = True) -> dict:
        out = {k: d.get(k) for k in (
            "id", "number", "title", "reason", "plan_id", "status", "by", "by_name", "on", "issued_on", "issued_by",
            "issued_by_name", "edited_on", "edited_by", "previewed_on", "sent_on", "approval_id", "withdrawn_on", "note")}
        changes = d.get("changes") or []
        out["count"] = len(changes)
        plan = self.s.node(self.org, d["plan_id"]) if d.get("plan_id") else None
        out["plan"] = {"id": plan["id"], "name": plan.get("name")} if plan else None
        if full:
            out |= {"changes": changes, "names": self._names_in(changes), "jobs": d.get("jobs") or {},
                    "history": d.get("history") or [], "result": d.get("result") or None}
        return out

    def _names_in(self, changes) -> dict[str, str]:
        """{id: its name}, for every record the changes name: for people to read them by."""
        out = {}
        for op in changes:
            args = op.get("args") or {}
            body = args.get("body")  # what a screen sent, beside the ids in its address
            for v in (*args.values(), *(body.values() if isinstance(body, dict) else ())):
                node = self.s.node(self.org, v) if isinstance(v, str) and v not in out else None
                if node is not None:
                    out[v] = _name_of(node)
        return out

    def drafts(self, status: str | None = None, plan_id: str | None = None) -> list[dict]:
        """The drafts, newest first (each without its changes: count says how many)."""
        if status not in (None, "", *STATUSES):
            raise Invalid(f"status is one of {', '.join(STATUSES)}, or left out for every draft.")
        found = [d for d in self.s.nodes(self.org, "PlanDraft")
                 if (not status or d["status"] == status) and (not plan_id or d.get("plan_id") == plan_id)]
        return [self._draft_view(d, full=False) for d in sorted(found, key=lambda d: d["number"], reverse=True)]

    def draft(self, draft_id: str) -> dict:
        """One draft with its changes, and what somebody else has changed since it was saved or previewed
        (conflicts: empty unless it's still to be issued). ``approval``: the last request that sent it for
        approval, and where that stands."""
        d = self._get(str(draft_id or ""), "PlanDraft")
        waiting = d["status"] in ("open", "sent")
        return self._draft_view(d) | {"conflicts": self._draft_conflicts(d) if waiting else [],
                                      "approval": self.approval_of_draft(d["id"])}

    def _draft_conflicts(self, d: dict, trial: Trial | None = None) -> list[dict]:
        """What no longer matches the draft's starting point: ``[{id, kind, name, gone?, fields: [{field,
        then, now, draft?}], often?}]``. With a trial, each field also says what the draft makes it, and a record
        the changes now write to that they didn't before is listed too."""
        basis = d.get("basis") or {}
        out = []
        for nid, then in (basis.get("records") or {}).items():
            node = self.s.node(self.org, nid)
            row = {"id": nid, "kind": then["label"], "name": then["name"]}
            if node is None:
                out.append({**row, "gone": True, "fields": []})
                continue
            now = _fields(node)
            if "print" in then:
                if then["print"] != _fingerprint(now):
                    out.append({**row, "name": _name_of(node), "fields": []})
                continue
            was = then["fields"]
            after = trial.copy.s.node(self.org, nid) if trial is not None else None
            mine = _fields(after) if after else {}
            fields = [{"field": k, "then": _shown(was.get(k), k), "now": _shown(now.get(k), k)}
                      | ({"draft": _shown(mine.get(k), k)} if trial is not None else {})
                      for k in sorted({*was, *now} - _moved_since(node)) if _differs(was.get(k), now.get(k))]
            if fields:
                often = [f["field"] for f in fields if f["field"] in OFTEN.get(node["label"], ())]
                if often:  # an interval without its unit says nothing: the whole of it, in words
                    said = {"then": was, "now": now} | ({"draft": mine} if trial is not None else {})
                    row["often"] = {"fields": often,
                                    **{k: self._often_words(node["label"], v) for k, v in said.items()}}
                out.append({**row, "name": _name_of(node), "fields": fields})
        listed = {c["id"] for c in out}
        links: dict[str, list] = {}
        for link, there in (basis.get("links") or {}).items():
            kind, src, dst = json.loads(link)
            if (self.s.edge(self.org, kind, src, dst) is not None) != there:
                links.setdefault(src, []).append({"field": "links", "then": there, "now": not there, "to": dst})
        for src, changed in links.items():
            node = self.s.node(self.org, src)
            if src in listed or node is None:
                continue
            ends = {c["to"]: self.s.node(self.org, c["to"]) for c in changed}
            out.append({"id": src, "kind": node["label"], "name": _name_of(node), "fields": [
                {**c, "to": {"id": c["to"], "name": _name_of(ends[c["to"]]) if ends[c["to"]] else None}}
                for c in changed]})
        if trial is not None and not trial.failed and basis.get("records") is not None:
            known = {*basis["records"], *(c["id"] for c in out)}
            out += [{"id": n["id"], "kind": n["label"], "name": _name_of(n), "new": True, "fields": []}
                    for n in trial.existing() if n["id"] not in known]
        return out

    # -- trying them ---------------------------------------------------------------------------

    def _on_a_copy(self, store):
        """A Maintenance on a throwaway copy of the workspace in ``store``."""
        copy = type(self)(_store.scratch_copy(store, self.org), self.org, self.actor, limited=self.limited,
                          time_zone=self.time_zone, as_of=self.as_of)
        copy.free_caps, copy.cmms, copy.signed_in_as = self.free_caps, self.cmms, self.signed_in_as
        copy.people = self.people and self.people.for_a_copy()
        copy._checked = True  # the caller's own limits were checked on the way in
        # Readings from feeds aren't in the graph: the copy reads the real ones.
        copy.s.past = getattr(self.s, "past", self.s)  # what has happened, for one that reads the log (close_events.py)
        for shared in ("series", "snapshots"):
            if hasattr(self.s, shared):
                setattr(copy.s, shared, getattr(self.s, shared))
        return copy

    def _copies(self):
        """The workspace as it is, to compare with, and a throwaway copy of it to try something on. Where every
        read is a round trip, the first is a copy too, read once."""
        live = self._on_a_copy(self.s) if getattr(self.s, "bulk_reads", False) else self
        return live, self._on_a_copy(live.s)

    def _try_changes(self, changes, numbers: _Numbers | None = None, kept=(), approval: str | None = None) -> Trial:
        """The changes tried on a copy. numbers: what gives the records made there theirs (issuing).
        ``kept``: those the draft holds already, so they were let in then. ``approval``: the draft's own request,
        which may still be waiting."""
        from backend.maintenance.mcp_tools import write_actions

        live, copy = self._copies()
        copy.trying_for = approval
        if numbers is not None:
            copy.s.next_number = numbers.from_the_start()
        if not changes:
            return Trial(live, copy, [], {"results": [], "failed": None})
        try:
            ops = write_actions.parse(changes, kept=kept)
            for op in ops:
                if op["confirm"] is not None:  # not needed in a draft; checked when it's given
                    _apply.check_confirm(live, op)
        except _apply.BatchRefused as err:
            raise Invalid(_in_words(str(err))) from None
        return Trial(live, copy, ops, write_actions.run(copy, ops))

    @staticmethod
    def _need_clean(trial: Trial) -> None:
        if trial.failed:
            raise Invalid(_in_words(trial.failed["error"]))

    def _draft_changes(self, changes) -> list[dict]:
        """A draft's changes as stored: {do, args, ref?, confirm?} each, small enough for one record."""
        if changes is None or changes == ():
            return []
        if not isinstance(changes, (list, tuple)):
            raise Invalid("changes is a list of {do, args, ref?}.")
        stored = [{k: op[k] for k in ("do", "args", "ref", "confirm") if op.get(k) is not None}
                  if isinstance(op, dict) and set(op) <= {"do", "args", "ref", "confirm"} else op for op in changes]
        try:
            size = len(json.dumps(stored))
        except (TypeError, ValueError):
            raise Invalid("changes is a list of {do, args, ref?} in plain JSON.") from None
        if size > MAX_CHANGES_BYTES:
            raise Invalid("These changes are too much for one draft (over 1 MB): split them into two.")
        return stored

    # -- writing them down -------------------------------------------------------------------------

    def open_draft(self, title: str, changes=(), plan_id: str | None = None, reason: str = "") -> dict:
        """Start a draft: nothing in the plan changes. Each change is checked on a copy first, so one
        that couldn't be made is refused here."""
        title = _text(title, "title", required=True)
        reason = _text(reason, "reason")
        if plan_id:
            self._plan_node(plan_id)
        stored = self._draft_changes(changes)
        did = new_id()

        def tried() -> dict:
            if not stored:
                return {"records": {}, "links": {}}
            trial = self._try_changes(stored)
            self._need_clean(trial)
            return trial.basis()

        when_settled(self, tried, lambda basis: self._emit(
            "plan_draft.opened", self._new_draft(did, stored, basis, title, reason, plan_id)))
        return self.draft(did)

    def _new_draft(self, did: str, changes: list[dict], basis: dict, title: str, reason: str,
                   plan_id: str | None = None) -> dict:
        """A new draft of changes already tried, ready to write (plan_draft.opened)."""
        self._quota("PlanDraft", MAX_DRAFTS, what="drafts")
        floor = max((d["number"] for d in self.s.nodes(self.org, "PlanDraft")), default=0)
        return {"id": did, "number": self.s.next_number(self.org, "PlanDraft", floor),
                "title": _text(title, "title", required=True), "reason": _text(reason, "reason"),
                "plan_id": plan_id or None, "changes": self._draft_changes(changes), "basis": basis,
                **self._signed_by(), "on": self.today()}

    def _open_draft(self, draft_id: str) -> dict:
        d = self._get(str(draft_id or ""), "PlanDraft")
        if d["status"] == "sent" and self._approved_not_made(d):  # changed, it's a new change: its yes is gone
            return self._get(self.return_draft(d["id"], "It couldn't be made as it was approved.")["id"], "PlanDraft")
        if d["status"] == "sent":
            raise Invalid("This draft is waiting for approval. Withdraw it, or have it sent back, to change it.")
        if d["status"] != "open":
            raise Invalid(f"This draft has been {d['status']}: start a new one.")
        return d

    def edit_draft(self, draft_id: str, changes=None, title: str | None = None, reason: str | None = None,
                   jobs: dict | None = None) -> dict:
        """Change an open draft: its title or reason, its whole list of changes, or what it does to a job
        already raised (jobs: {work order id: "update" | "leave"}; None there: back to the usual)."""
        def worked_out() -> tuple[str, dict]:
            d = self._open_draft(draft_id)
            said: dict = {}
            if title is not None:
                said["title"] = _text(title, "title", required=True)
            if reason is not None:
                said["reason"] = _text(reason, "reason")
            if changes is not None:
                said["changes"] = self._draft_changes(changes)
            if jobs is not None:
                said["jobs"] = self._job_choices(d, jobs)
            said = {k: v for k, v in said.items() if v != d.get(k)}
            if "changes" in said:
                trial = self._try_changes(said["changes"], kept=d.get("changes") or [])
                self._need_clean(trial)
                # What it already started from stays: somebody else's change isn't lost by editing the draft.
                now, before = trial.basis(), d.get("basis") or {}
                said["basis"] = {part: {k: (before.get(part) or {}).get(k, v) for k, v in now[part].items()}
                                 for part in ("records", "links")}
            return d["id"], said

        def write(worked: tuple[str, dict]) -> str:
            did, said = worked
            if said:
                self._emit("plan_draft.edited", {"id": did, **said, **self._signed_by(), "on": self.today()})
            return did

        return self.draft(when_settled(self, worked_out, write))

    def _job_choices(self, d: dict, jobs) -> dict:
        if not isinstance(jobs, dict):
            raise Invalid('jobs is {work order id: "update" or "leave"}.')
        out = dict(d.get("jobs") or {})
        for wid, choice in jobs.items():
            wo = self._get(str(wid), "WorkOrder")
            if choice is None:
                out.pop(wid, None)
            elif choice in ("update", "leave"):
                # With whether it was started then: work begun since isn't changed under anybody.
                out[wid] = {"choice": choice, "started": bool(self._job_started(wo))}
            else:
                raise Invalid('A job is "update" (take this draft\'s changes) or "leave" (as it is).')
        return out

    def withdraw_draft(self, draft_id: str, note: str = "") -> dict:
        """Give a draft up: it's kept, and can't be issued. One waiting for approval takes its request with it,
        which only whoever sent it, or an administrator, can do."""
        d = self._get(str(draft_id or ""), "PlanDraft")
        if d["status"] not in ("open", "sent"):
            raise Invalid(f"This draft has been {d['status']} already.")
        if d["status"] == "sent":
            self._withdraw_request_of(d, note)
        self._emit("plan_draft.withdrawn", {"id": d["id"], "note": _text(note, "reason"), **self._signed_by(),
                                            "on": self.today()})
        return self.draft(d["id"])

    def mark_draft_sent(self, draft_id: str, approval_id: str | None = None, note: str = "") -> dict:
        """The draft has gone for approval (``approval_id``: the request): it can't be edited meanwhile,
        and is issued with that approval."""
        d = self._open_draft(draft_id)
        if not d.get("changes"):
            raise Invalid("There's nothing in this draft yet: add a change first.")
        self._emit("plan_draft.sent", {"id": d["id"], "approval_id": approval_id, "note": _text(note, "reason"),
                                       **self._signed_by(), "on": self.today()})
        return self.draft(d["id"])

    def return_draft(self, draft_id: str, note: str = "") -> dict:
        """A draft sent for approval comes back to be changed: open again, with why."""
        d = self._get(str(draft_id or ""), "PlanDraft")
        if d["status"] != "sent":
            raise Invalid("Only a draft waiting for approval can be sent back.")
        self._emit("plan_draft.returned", {"id": d["id"], "note": _text(note, "reason"), **self._signed_by(),
                                           "on": self.today()})
        return self.draft(d["id"])

    # -- looking at it before it's written ------------------------------------------------------------

    def preview_draft(self, draft_id: str, record: bool = True) -> dict:
        """What issuing the draft would do, worked out on a copy: each change with what it comes to
        (or the first that can't be made any more, and why), what it touches, and what somebody else has
        changed since. ``record``: take the plan as it is now as the draft's starting point, so it can be
        issued; False for someone who may only look."""
        def worked_out() -> tuple[dict, dict | None]:
            d = self._get(str(draft_id or ""), "PlanDraft")
            if d["status"] not in ("open", "sent"):
                raise Invalid(f"This draft has been {d['status']}: there's nothing left to preview.")
            trial = self._try_changes(d.get("changes") or [], kept=d.get("changes") or [], approval=d.get("approval_id"))
            live = trial.live
            conflicts = live._draft_conflicts(d, trial)
            out = {"draft": live._draft_view(d) | {"conflicts": conflicts}, "ok": trial.failed is None,
                   "conflicts": conflicts, "changes": _outcomes(trial)}
            if trial.failed:
                out["failed"] = {"index": trial.failed["index"], "do": trial.failed["do"],
                                 "error": _in_words(trial.failed["error"])}
                return out, None
            out["context"] = live._context_of(trial)
            out["needs_approval"] = _gate.foresee(self, trial, d.get("changes") or [], d) if d["status"] == "open" else None
            basis = trial.basis()
            out |= live._draft_effects(trial, d)
            # One waiting for approval keeps the plan it was sent from: a change since then is said, not taken in.
            taken = d["status"] == "open" or live._approved_not_made(d)
            return out, basis if taken and basis != (d.get("basis") or {}) else None

        def write(worked: tuple[dict, dict | None]) -> dict:
            out, basis = worked
            if basis is not None:
                self._emit("plan_draft.previewed", {"id": out["draft"]["id"], "basis": basis, **self._signed_by(),
                                                    "on": self.today()})
            return out

        if not record:
            return worked_out()[0]
        # On a workspace that never holds still it's shown, and what it started from stays as it was: a
        # change nobody has seen yet still stops the draft being issued.
        return when_settled(self, worked_out, write, busy=lambda worked: worked[0])

    def _draft_effects(self, trial: Trial, d: dict) -> dict:
        """What the draft does to the next 12 months (due dates, visits, jobs, labour hours and cost, before
        and after), over the plan it's for or, with none, the whole of each asset it touches; and to every
        job already raised, as issuing it would leave them. year is None, with year_note saying why, when
        there's too much to add up."""
        jobs = _plan_jobs.jobs_touched(self, trial.copy, trial.touched(), d.get("jobs"))
        _plan_jobs.write(trial.copy, jobs, d)  # a task put on an open job is due when that job is
        out: dict = {"jobs": _plan_jobs.shown(jobs), "year": None}
        try:
            before, after = (_plan_year.year_of(m, self._draft_scope(m, trial, d)) for m in (self, trial.copy))
            out["year"] = _plan_year.before_after(before, after)
        except Invalid as err:
            out["year_note"] = str(err)
        return out

    def _draft_scope(self, m, trial: Trial, d: dict) -> set[str]:
        """The positions and places a preview's year is over, on ``m`` (the workspace or the copy)."""
        if d.get("plan_id"):
            return m._plan_scope(m._plan_subject(d["plan_id"]))[0]
        tops = set()
        for nid in trial.touched():
            for side in (self, trial.copy):
                node = side.s.node(side.org, nid)
                for place in _places(side, node) if node else []:
                    tops.add(side._asset_top(place["id"]) if place["label"] == "Position" else place["id"])
        ids: set[str] = set()
        for top in tops:
            node = m.s.node(m.org, top)
            if node is not None and not node.get("retired"):
                ids |= m.subtree_ids(top)
        return ids

    def draft_context(self, changes) -> dict:
        """What a list of changes touches, for a rule to match on, worked out by trying them on a copy:

        ``{position_ids, location_ids, task_ids, package_ids}``: the records there already that change,
        and where they are (before and after, for one that moves); ``kinds``: what the changes do (create,
        change, retire, restore, pause, resume, raise, close, cancel); ``sources``: why the tasks they
        touch exist (rcm, manual, oem, statutory, other); ``consequences``: of the failure modes behind
        them (safety, environmental, operational, non_operational); ``costs``: ``[{id, kind: task |
        package, name, was, now}]``, each time it's done or each visit, None where there's no cost."""
        trial = self._try_changes(self._draft_changes(changes))
        self._need_clean(trial)
        return trial.live._context_of(trial)

    def _draft_now(self, draft: dict) -> Trial:
        """A draft that's sent again, tried on the plan as it is now."""
        if not draft.get("changes"):
            raise Invalid("There's nothing in this draft yet: add a change first.")
        trial = self._try_changes(draft["changes"], kept=draft["changes"], approval=draft.get("approval_id"))
        self._need_clean(trial)
        return trial

    def _draft_from_now(self, draft_id: str, basis: dict) -> None:
        """Take the plan as it is now (``basis``) as what a draft starts from, as previewing it does."""
        self._emit("plan_draft.previewed", {"id": draft_id, "basis": basis, **self._signed_by(), "on": self.today()})

    def _draft_authors(self, d: dict) -> list[str]:
        """Everyone who put something in a draft: none of them approves it, whoever sends it."""
        return list(dict.fromkeys(e["by"] for e in d.get("history") or []
                                  if e.get("by") and e["what"] in ("opened", "edited")))

    def _approved_not_made(self, d: dict) -> bool:
        """Whether a draft was approved and couldn't be made then: it's back with whoever made it."""
        r = self.s.node(self.org, d.get("approval_id") or "", "ApprovalRequest")
        return bool(r) and r["status"] == "approved" and not (r.get("carried") or {}).get("ok")

    def _draft_approval(self, d: dict, approval_id: str | None) -> bool:
        """Whether a draft has its approval: given for it as it is, and not used yet. One that's waiting
        isn't issued without. It only reads: it's asked as the changes are worked out, and as they're written."""
        waiting = d["status"] == "sent"
        given = self.approval_allows(approval_id, None, draft_id=d["id"]) and (
            # Changed since it was sent (it's open again), it needs a new one: an open draft has one only when
            # it's being made now, to be approved after.
            d.get("approval_id") == approval_id if waiting else self._get(approval_id, "ApprovalRequest")["after"])
        if waiting and not given:
            raise Invalid("This draft is waiting for approval.")
        return bool(given)

    def _context_of(self, trial: Trial) -> dict:
        ids: dict[str, set] = {k: set() for k in ("position_ids", "location_ids", "task_ids", "package_ids")}
        sources, consequences, costs = set(), set(), []
        for nid in trial.touched():
            seen = [(m, m.s.node(m.org, nid)) for m in (self, trial.copy)]
            was, now = seen[0][1], seen[1][1]
            for m, node in seen:
                if node is None:
                    continue
                for place in _places(m, node):
                    ids["position_ids" if place["label"] == "Position" else "location_ids"].add(place["id"])
                sources |= _source_of(m, node)
                consequences |= _consequences_of(m, node)
            label = (now or was or {}).get("label")
            if label not in ("Task", "WorkPackage"):
                continue
            if was is not None:
                ids["task_ids" if label == "Task" else "package_ids"].add(nid)
            before, after = (_cost_of(m, node) for m, node in seen)
            if before is not None or after is not None:
                costs.append({"id": nid, "kind": "task" if label == "Task" else "package",
                              "name": _name_of(now or was), "was": before, "now": after})
        # Only what's there already has an id anyone else can look up.
        real = {k: sorted(i for i in v if self.s.node(self.org, i) is not None) for k, v in ids.items()}
        return {**real, "kinds": sorted({kind_of(op["do"]) for op in trial.ops}), "sources": sorted(sources),
                "consequences": sorted(consequences), "costs": sorted(costs, key=lambda c: (c["name"], c["id"]))}

    # -- issuing it ---------------------------------------------------------------------------------------

    def issue_draft(self, draft_id: str, approval_id: str | None = None, note: str = "") -> dict:
        """Write a draft's changes into the plan: all of them, or none. Refused when something it touches
        has changed since it was saved or previewed (preview it again first). One an approval rule covers
        isn't written until it's approved: ``approval_id`` is the request it was approved on."""
        self.check_limits()
        note, numbers = _text(note, "note", max_len=2000), _Numbers(self.s)

        def worked_out():
            d = self._get(str(draft_id or ""), "PlanDraft")
            if d["status"] not in ("open", "sent"):
                raise Invalid(f"This draft has been {d['status']} already.")
            if not d.get("changes"):
                raise Invalid("There's nothing in this draft yet: add a change first.")
            approved = self._draft_approval(d, approval_id)
            trial = self._try_changes(d["changes"], numbers, kept=d["changes"], approval=approval_id if approved else None)
            conflicts = trial.live._draft_conflicts(d, trial)
            if conflicts:
                names = ", ".join(f"“{c['name']}”" for c in conflicts[:3])
                more = f" and {len(conflicts) - 3} more" if len(conflicts) > 3 else ""
                raise Changed(f"Somebody has changed {names}{more} since this draft was previewed. "
                              "Preview it again before issuing it.")
            self._need_clean(trial)
            if approved and _gate.not_asked_about(self, trial, self._approval(approval_id)):
                return lambda: self._ask_about_it_all(d)
            payload: dict = {}

            def write(approval: str | None) -> tuple[Trial, dict]:
                payload["approval_id"] = approval
                self._emit("plan_draft.issued", payload)
                return trial, payload

            # With its approval in hand it's written; without, it's held or sent, if a rule covers it.
            decision = (lambda: self._issue_approved(d, approval_id, write)) if approved else \
                _gate.decide(self, trial, d["changes"], write, draft=d)
            payload.update(self._issue_payload(trial, d, note))
            return decision

        trial, payload = when_settled(self, worked_out, lambda decision: decision())
        if self._get(payload["id"], "PlanDraft").get("issue_id") != payload["issue_id"]:
            raise Changed("This draft was issued by somebody else a moment ago.")
        _tidy_files(payload["events"])
        for do in trial.copy.later:
            do(self)
        return self.draft(payload["id"])

    def _ask_about_it_all(self, d: dict):
        """Approved, but not all of it was asked about: none of it is made, and it's back to be sent whole."""
        why = ("It holds a change that nobody was asked about when it was sent, so none of it was made. Its draft is "
               "open again: send that, and everyone who should be is asked.")
        if d["status"] == "sent":
            self.return_draft(d["id"], why)
        raise Invalid(why)

    def _issue_approved(self, d: dict, approval_id: str, write):
        self._draft_approval(self._get(d["id"], "PlanDraft"), approval_id)
        self.let_through = self.all_settled = True
        answer = write(approval_id)
        if not self.approval_in_hand:  # the last yes says so itself (approvals/ops.py)
            self.approval_used(approval_id)
        return answer

    def _issue_payload(self, trial: Trial, d: dict, note: str) -> dict:
        result = trial.live._before_issue(trial, d, note)
        events = trial.events(d["id"])
        # A version is held to its own size (plans.py).
        if len(json.dumps([e for e in events if e["type"] != "plan.issued"], default=str)) > MAX_ISSUE_BYTES:
            raise Invalid("This draft comes to too much to write in one go: split it into two drafts.")
        return {"id": d["id"], "draft_id": d["id"], "issue_id": new_id(), "note": note, **self._signed_by(),
                "on": self.today(), "result": result, "events": events}

    def _before_issue(self, trial: Trial, d: dict, note: str) -> dict:
        """The last things done on the copy before a draft is written, and the summary the draft keeps."""
        jobs = _plan_jobs.jobs_touched(self, trial.copy, trial.touched(), d.get("jobs"))
        _plan_jobs.write(trial.copy, jobs, d)
        out = {"counts": _counts(trial), "jobs": [
            {"id": j["id"], "number": j["number"], "title": j["title"],
             "did": "left" if j["choice"] == _plan_jobs.LEAVE else "cancelled" if j["cancel"] else "updated"}
            for j in jobs]}
        if d.get("plan_id"):
            out["version"] = trial.copy._issue_version(trial.copy._get(d["plan_id"], "Plan"), note, d)
        return out


# ---- helpers ---------------------------------------------------------------------------------------------


def _in_words(text: str) -> str:
    """apply.py counts operations from 0 ("op 0 (tasks.update): …"): a draft's list counts from 1. A change
    made on a screen is named by nothing but its place."""
    if text.startswith("op "):
        n, _, rest = text[3:].partition(" ")
        if n.rstrip(":").isdigit():
            if rest.startswith("(app."):
                rest, n = rest.partition("): ")[2], n.rstrip(":") + ":"
            return f"Change {int(n.rstrip(':')) + 1}{':' if n.endswith(':') else ''} {rest}"
    return text


def _counts(trial: Trial) -> dict:
    out: dict[str, int] = {}
    for op in trial.ops:
        kind = kind_of(op["do"])
        out[kind] = out.get(kind, 0) + 1
    return out


def _outcomes(trial: Trial) -> list[dict]:
    """Each change with whether it can be made: {index, do, kind, status: would | failed | skipped, id, name,
    says?}. ``says``: what it makes of the record, "every 6 months, was every 3 months", where it's the one
    change to it."""
    out = []
    for op, r in zip(trial.ops, trial.results):
        row = {"index": op["index"], "do": op["do"], "kind": kind_of(op["do"]), "status": r["status"]}
        node = trial.copy.s.node(trial.copy.org, r["id"]) if r.get("id") else None
        arg = next((v for k, v in op["args"].items() if k.endswith("_id") and isinstance(v, str)), None)
        node = node or (trial.live.s.node(trial.live.org, arg) if arg else None)
        if node:
            row |= {"id": node["id"], "name": _name_of(node), "label": node["label"]}
        if r.get("error"):
            row["error"] = _in_words(r["error"])
        out.append(row)
    often = Counter(row.get("id") for row in out)
    for row in out:
        if row.get("id") and often[row["id"]] == 1:
            row["says"] = edit_words(trial, row["id"])
    return out


def _places(m, node: dict) -> list[dict]:
    """The positions and locations a record is on: itself, for one of those."""
    label = node["label"]
    if label in ("Position", "Location"):
        return [node]
    if label == "WorkPackage":
        home = m._package_subject(node)
        return [home] if home else []
    if label == "FunctionalFailure" or label == "Standard":
        kind = "FAILS_AS" if label == "FunctionalFailure" else "HELD_TO"
        return [p for fn in m.s.inn(m.org, node["id"], kind) for p in m.s.inn(m.org, fn["id"], "PERFORMS")]
    out = []
    for kind, way in _WHERE.get(label, ()):
        found = m.s.out(m.org, node["id"], kind) if way == "out" else m.s.inn(m.org, node["id"], kind)
        out += [n for n in found if n["label"] in ("Position", "Location")]
    return out


def _source_of(m, node: dict) -> set[str]:
    if node["label"] != "Task":
        return set()
    return {node.get("source") or ("rcm" if m.s.out(m.org, node["id"], "MITIGATES") else "manual")}


def _consequences_of(m, node: dict) -> set[str]:
    modes = [node] if node["label"] == "FailureMode" else \
        m.s.out(m.org, node["id"], "MITIGATES") if node["label"] == "Task" else []
    return {c for c in (rcm_decisions.mode_consequence(fm)[1] for fm in modes) if c}


def _cost_of(m, node: dict | None) -> float | None:
    if node is None or node.get("retired"):
        return None
    if node["label"] == "WorkPackage":
        return node.get("visit_cost")
    return m._task_cost(node).get("amount")


def _tidy_files(events: list[dict]) -> None:
    """The stored bytes of photos and PDFs a draft removed, deleted once it's in the log, as removing one
    on its own does (runtime.py). A file that won't go is left: the plan is already written."""
    gone = [(e["type"], e["payload"]["id"]) for e in events if e["type"] in ("photo.removed", "document.removed")]
    if not gone or any(e["type"] == "rcm.deleted" for e in events):  # a delete with an undo keeps them
        return
    from backend.maintenance.runtime import get_document_store, get_photo_store

    for kind, fid in gone:
        try:
            (get_photo_store() if kind == "photo.removed" else get_document_store()).delete(fid)
        except Exception:  # noqa: BLE001 - never undo a draft that's been written for a leftover file
            logger.warning("a file removed by a draft couldn't be deleted", exc_info=True)
