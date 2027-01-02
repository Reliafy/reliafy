"""Maintenance: failure reports: what failed, and what was done about it."""

from __future__ import annotations

import functools

from backend import config
from backend.maintenance.store import new_id
from backend.maintenance.core.errors import Changed, Invalid, LimitReached, NotFound
from backend.maintenance.core.helpers import _day, _list, _text, _utc_now, shortened
from backend.maintenance.core.limits import LONG_TEXT, MAX_ACTIONS_PER_REPORT, MAX_WHYS, SHORT_TEXT
from backend.maintenance.core.terms import (
    ACTION_STATUSES, OPEN_REPORT_STATUSES, REPORT_CONSEQUENCES, REPORT_STATUSES, REPORT_STATUS_WORDS,
    ROOT_CAUSE_CATEGORIES, VERIFICATION_RESULTS,
)
from backend.maintenance.projectors.failure_reports import _ACTION_FIELDS, _REPORT_ITEM_FIELDS
from backend.maintenance.core import limits as _limits


def report_by(given, user: dict | None) -> str:
    """Who a change to a failure report is put down to: the signed-in person, by name
    (else email). A caller may name someone else (a report entered for a technician);
    with sign-in on, the record then says who entered it as well ("Sam (recorded by
    Frances)"), so the history and the sign-off never carry a name nobody signed in as."""
    user = user or {}
    me = str(user.get("name") or user.get("email") or "").strip()
    named = str(given or "").strip()
    if not named or named == me:
        return me
    if config.AUTH_DISABLED or not me:
        return named
    tail = f" (recorded by {me})"
    return shortened(named, max(1, SHORT_TEXT - len(tail)))[0] + tail


def one_at_a_time(fn):
    """A change to failure reports runs alone in this process, from its checks to its
    events (GraphStore.exclusive). Without it, two people filing at once read the same
    "next number" and both reports got it; two closing at once both signed off."""
    @functools.wraps(fn)
    def alone(self, /, *args, **kwargs):
        with self.s.exclusive():
            self._memo.clear()  # anything read before the wait may be out of date
            return fn(self, *args, **kwargs)
    return alone


class FailureReportOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`:
    failure reports: what failed, and what was done about it."""

    # ---- failure reports: what failed, and what was done about it (Nov 2026) -----------
    # The loop (FRACAS): a report at a position, its investigation and root cause, the
    # corrective actions, a verification (did it work?) and the sign-off. Every change
    # is an event with who and when; the report node keeps the lot (see the projectors).

    _REPORT_EDITS = ("title", "description", "occurred_on", "found_by", "consequence", "failure_mode_id",
                     "failure_mode_text", "item_id")
    _REPORT_WORDS = {"title": "what happened", "description": "the details", "occurred_on": "when",
                     "found_by": "who found it", "consequence": "the consequence", "failure_mode_id": "the failure mode",
                     **{k: "the item" for k in _REPORT_ITEM_FIELDS}}

    def _report_who(self, by) -> str:
        """Who made a change, as the caller gives it (the router and the tool pass the
        signed-in user's name or email); the acting uid when nobody is named."""
        return _text(by, "name of who did it") or str(self.actor or "")

    def _report_stamp(self, by) -> dict:
        return {"at": _utc_now(), "on": self.today(), "by": self._report_who(by)}

    @staticmethod
    def _report_label(r: dict) -> str:
        return f"FR-{r['number']}"

    def _open_report(self, report_id: str) -> dict:
        """A report that can still be changed: one in an open status."""
        r = self._get(report_id, "FailureReport")
        if r["status"] not in OPEN_REPORT_STATUSES:
            raise Invalid(f"{self._report_label(r)} is {REPORT_STATUS_WORDS[r['status']].lower()}. Reopen it first "
                          "(set its status to reported, investigating, corrective_action or verifying), then "
                          "change it.")
        return r

    def _not_future(self, value, what: str) -> str:
        today = self.today()
        day = _day(value, what, today=today)
        if day > today:
            raise Invalid(f"The {what} can't be in the future.")
        return day

    @staticmethod
    def _report_consequence(value):
        if value in (None, ""):
            return None
        if value not in REPORT_CONSEQUENCES:
            raise Invalid(f"The consequence is one of {', '.join(REPORT_CONSEQUENCES)}, or left out when not sure.")
        return value

    def _item_fitted_on(self, position_id: str, day: str) -> str | None:
        """The item in a position on the day something failed there, if any. On a day it was swapped
        for a failure, the one that came out: a report filed after the swap is about it, not the new one, and the
        life data ends that one's life (failure_report_reads._reports_by_fitment)."""
        covering = sorted((f for f in self._fitments_at(position_id)
                           if f["from"] <= day and (f.get("to") is None or f["to"] >= day)), key=lambda f: f["from"])
        if not covering:
            return None
        there = next((f for f in covering if f.get("to") == day and f.get("end_reason") == "failure"), covering[-1])
        item = self.s.inn(self.org, there["id"], "IN")
        return item[0]["id"] if item else None

    def _report_item_snapshot(self, item_id) -> dict:
        """The item on a report as plain fields, taken when it's filed (and when its
        item is changed): its name and serial, its catalogue part and its item class
        (its own, else its part's). The history keeps what was there whatever happens
        to the item or its fitments later."""
        snapshot: dict = {k: None for k in _REPORT_ITEM_FIELDS}
        if not item_id:
            return snapshot
        item = self._get(item_id, "Item")
        snapshot |= {"item_id": item["id"], "item_name": item.get("name") or "", "item_serial": item.get("serial") or ""}
        part = self._item_part(item["id"])
        if part:
            snapshot |= {"part_id": part["id"], "part_number": part.get("part_number") or "",
                         "part_name": part.get("name") or ""}
        cls, _ = self._effective_class(item)
        if cls:
            snapshot |= {"item_class_id": cls["id"], "item_class_name": cls.get("name") or ""}
        return snapshot

    @staticmethod
    def _not_checked(r: dict) -> str:
        """Why a report of a failure can't close on its latest verification: there's none, or it doesn't say
        it worked ('' when it does). A reason closes it all the same (without_check)."""
        result = (r.get("verification") or {}).get("result")
        if result == "worked":
            return ""
        if result == "unclear":
            return "The verification says it's too early to say. Verify again once there's been time to tell."
        if result:
            return ("The verification says it didn't work. Add another corrective action and verify again, or reject "
                    "the report.")
        return "Record a verification first: did the corrective action work?"

    @staticmethod
    def _actions_still_open(r: dict) -> str:
        """Why a report can't close while corrective actions on it are open ('' when none
        are): closed means every action is done or dropped. Rejecting a report, or
        finding no fault, doesn't need them finished."""
        still = [a for a in r.get("actions") or [] if a.get("status") == "open"]
        if not still:
            return ""
        first = shortened(still[0].get("what") or "", 60)[0]
        count = (f"{len(still)} corrective actions are still open ({first} and {len(still) - 1} more)" if len(still) > 1
                 else f"1 corrective action is still open ({first})")
        return f"{count}. Mark each done or dropped, then close."

    def _next_report_number(self) -> int:
        """The next FR number, from the event log's counter (so two server processes
        sharing one log never give out the same number), seeded from the highest in
        the graph."""
        highest = max((r.get("number", 0) for r in self.s.nodes(self.org, "FailureReport")), default=0)
        return self.s.next_number(self.org, "FailureReport", highest)

    def _reportable(self, position: dict) -> None:
        """Refuse a position no report can be at: a retired one, or a product's design."""
        if position.get("retired"):
            raise Invalid("That position has been retired. Restore it, or report the failure at a position in use.")
        if self._design_root_of(position["id"]):
            raise Invalid("A report is about an item: pick one of the items built from this product.")

    @one_at_a_time
    def file_failure_report(self, position_id: str, title, description="", occurred_on=None, found_by="",
                            consequence=None, failure_mode_id=None, failure_mode_text=None, item_id=None,
                            by=None, to_look_at=False) -> dict:
        """A failure report at a position: what happened (title), when (occurred_on,
        default today, never in the future), who found it, the consequence (the RCM
        vocabulary, or none when not sure), the failure mode by id or in words (the
        position's mode of that name, else a new ad-hoc one), and the item involved
        (item_id; by default the item fitted there that day), kept as a snapshot.
        Numbered FR-1, FR-2, ... in the order filed. to_look_at: something noticed that
        may not be a failure (a rattle, a smell); it counts as none until it's confirmed."""
        position = self._get(position_id, "Position")
        self._reportable(position)
        title = _text(title, "report's title", required=True)
        description = _text(description, "description")
        found_by = _text(found_by, "name of who found it")
        day = self._not_future(occurred_on, "date it occurred")
        consequence = self._report_consequence(consequence)
        ref = self._mode_ref(position_id, failure_mode_id or None, failure_mode_text, above=True)
        snapshot = self._report_item_snapshot(str(item_id) if item_id else self._item_fitted_on(position_id, day))
        self._quota("FailureReport", _limits.MAX_REPORTS, what="failure reports")
        rid = new_id()
        self._emit("failure_report.noticed" if to_look_at else "failure_report.filed", {
            "id": rid, "number": self._next_report_number(), "position_id": position_id, **snapshot,
            "title": title, "description": description, "occurred_on": day, "found_by": found_by,
            "consequence": consequence, "failure_mode_id": self._mode_id(position_id, ref), **self._report_stamp(by),
        })
        return self.failure_report(rid)

    @one_at_a_time
    def update_failure_report(self, report_id: str, /, by=None, **changes) -> dict:
        """Change a report's own fields while it's open: title, description, occurred_on,
        found_by, consequence, failure_mode_id or failure_mode_text (none clears the
        mode), item_id (none clears the item; the snapshot is taken again)."""
        r = self._open_report(report_id)
        unknown = [k for k in changes if k not in self._REPORT_EDITS]
        if unknown:
            raise Invalid(f"A report's own fields are {', '.join(self._REPORT_EDITS)}, not {', '.join(unknown)}. "
                          "Its investigation, corrective actions and verification have their own calls.")
        out: dict = {}
        if "title" in changes:
            out["title"] = _text(changes["title"], "report's title", required=True)
        if "description" in changes:
            out["description"] = _text(changes["description"], "description")
        if "found_by" in changes:
            out["found_by"] = _text(changes["found_by"], "name of who found it")
        if "occurred_on" in changes:
            out["occurred_on"] = self._not_future(changes["occurred_on"], "date it occurred")
        if "consequence" in changes:
            out["consequence"] = self._report_consequence(changes["consequence"])
        if "item_id" in changes:
            out |= self._report_item_snapshot(changes["item_id"] or None)
        naming_mode = "failure_mode_id" in changes or "failure_mode_text" in changes
        ref = naming_mode and self._mode_ref(r["position_id"], changes.get("failure_mode_id") or None,
                                             changes.get("failure_mode_text"), above=True)
        out = {k: v for k, v in out.items() if r.get(k) != v}
        if naming_mode:
            mode_id = self._mode_id(r["position_id"], ref or None)  # a mode in new words is added here
            if mode_id != r.get("failure_mode_id"):
                out["failure_mode_id"] = mode_id
        if not out:
            return self.failure_report(report_id)
        self._emit("failure_report.updated", {"id": report_id, "changes": out, "change": self._what_changed(r, out),
                                              **self._report_stamp(by)})
        return self.failure_report(report_id)

    def _what_changed(self, r: dict, out: dict) -> str:
        """An edit's line in the history: from what to what, so a reader needn't have seen the report before."""
        def said(k, v):
            if k == "failure_mode_id":
                v = (v and self.s.node(self.org, v, "FailureMode") or {}).get("text")
            return shortened(str(v), 60)[0] if v not in (None, "") else "not said"

        parts = []
        for k in ("title", "occurred_on", "found_by", "consequence", "failure_mode_id"):
            if k in out:
                parts.append(f"{self._REPORT_WORDS[k]}: {said(k, r.get(k))} → {said(k, out[k])}")
        if any(k in out for k in _REPORT_ITEM_FIELDS):
            old, new = ({**r, **out} if which else r for which in (False, True))
            parts.append(f"the item: {said('item_name', old.get('item_name'))} → {said('item_name', new.get('item_name'))}")
        if "description" in out:
            before, after = r.get("description") or "", out["description"]
            added = after[len(before):].strip().lstrip(".,; ") if before and after.startswith(before) else ""
            # Somebody else's words written over: what they said stays readable.
            parts.append(f"the details, adding: {shortened(added, 120)[0]}" if added
                         else f"the details, which were: {shortened(before, 400)[0]}" if before else "the details")
        return "Changed " + "; ".join(parts)

    @one_at_a_time
    def set_failure_report_status(self, report_id: str, status, note="", duplicate_of=None, tested_with="",
                                  by=None, without_check="") -> dict:
        """Move a report along. Among the open statuses: any direction. closed needs a
        verification that worked, or without_check: why it's closed without one (kept
        on the report); the note is the sign-off. rejected needs a note, the reason; duplicate_of names the other report. no_fault_found
        (the removal was tested and nothing was wrong) needs a note, the finding;
        tested_with says how (a test set, a bench test): kept as a removal, never
        counted as a failure. From closed, rejected or no_fault_found the only move is
        back to an open status (a reopen)."""
        r = self._get(report_id, "FailureReport")
        if status not in REPORT_STATUSES:
            raise Invalid(f"The status is one of {', '.join(REPORT_STATUSES)}.")
        note = _text(note, "note")
        label = self._report_label(r)
        if status == r["status"]:
            return self.failure_report(report_id)
        if r["status"] not in OPEN_REPORT_STATUSES and status not in OPEN_REPORT_STATUSES:
            raise Invalid(f"{label} is {REPORT_STATUS_WORDS[r['status']].lower()}. The only move from there is to "
                          "reopen it: set it to reported, investigating, corrective_action or verifying first.")
        if duplicate_of and status != "rejected":
            raise Invalid("duplicate_of goes with status rejected: a report rejected as a duplicate of another.")
        tested_with = _text(tested_with, "how it was tested")
        if tested_with and status != "no_fault_found":
            raise Invalid("tested_with goes with status no_fault_found: how the removal was tested.")
        without_check = _text(without_check, "why it's closed without a verification")
        if without_check and (status != "closed" or r.get("to_look_at")):
            raise Invalid("without_check goes with status closed, on a report of a failure: why it's closed without a "
                          "verification that worked.")
        if status == "no_fault_found":
            if not note:
                raise Invalid("Say what the test found (e.g. 'Bench tested, no fault found'): the note is the "
                              "finding.")
            self._emit("failure_report.no_fault_found", {"id": report_id, "note": note, "tested_with": tested_with,
                                                         **self._report_stamp(by)})
            return self.failure_report(report_id)
        payload = {"id": report_id, "status": status, "note": note, **self._report_stamp(by)}
        if status == "closed" and r.get("to_look_at"):
            if not note:
                raise Invalid("Say what was found or done about it: the note is what the next person reads.")
        elif status == "closed":
            unchecked = self._not_checked(r)
            if unchecked and not without_check:
                raise Invalid(f"{unchecked} Or say why it's closed without one that worked.",
                              agent=f"{unchecked} To close it anyway, give without_check: why.")
            if without_check and not unchecked:
                raise Invalid("Its verification says it worked, so it closes on that: put anything else in the sign-off note.",
                              agent="Its verification says it worked, so it closes on that: leave without_check out.")
            still_open = self._actions_still_open(r)
            if still_open:
                raise Invalid(still_open)
            if without_check:
                self._emit("failure_report.closed_without_check", {
                    "id": report_id, "note": note, "why": without_check,
                    "result": (r.get("verification") or {}).get("result"), **self._report_stamp(by)})
                return self.failure_report(report_id)
        elif status == "rejected":
            if not note:
                raise Invalid("Say why the report is rejected (not a failure, or a duplicate): the note is the reason.")
            if duplicate_of:
                if duplicate_of == report_id:
                    raise Invalid("A report can't be a duplicate of itself. Name the other report.")
                if self.s.node(self.org, duplicate_of, "FailureReport") is None:
                    raise Invalid("duplicate_of must be another failure report in this workspace (its id).")
                payload["duplicate_of"] = duplicate_of
        self._emit("failure_report.status", payload)
        return self.failure_report(report_id)

    @one_at_a_time
    def investigate_failure_report(self, report_id: str, notes=None, root_cause_category=None, root_cause=None,
                                   whys=None, by=None, base=None) -> dict:
        """The investigation, saved whole (a field left out keeps what it had): notes,
        root_cause_category (design, material, installation, operation, maintenance,
        wear, environment, unknown, other), root_cause in words, whys (the "five
        whys", up to seven lines). base: the fields being changed as the caller read
        them; when someone else has changed one of those since, nothing is saved
        (Changed) rather than their words going under an older copy."""
        r = self._open_report(report_id)
        old = r.get("investigation") or {}
        self._investigation_unchanged(old, base, {"notes": notes, "root_cause_category": root_cause_category,
                                                  "root_cause": root_cause, "whys": whys})
        if root_cause_category is None:
            root_cause_category = old.get("root_cause_category")
        elif root_cause_category == "":
            root_cause_category = None
        elif root_cause_category not in ROOT_CAUSE_CATEGORIES:
            raise Invalid(f"The root cause category is one of {', '.join(ROOT_CAUSE_CATEGORIES)}.")
        if whys is None:
            whys = old.get("whys") or []
        else:
            whys = [w for w in (_text(w, "why", max_len=LONG_TEXT) for w in _list(whys, "whys", MAX_WHYS)) if w]
        self._emit("failure_report.investigated", {
            "id": report_id, "notes": _text(old.get("notes", "") if notes is None else notes, "notes"),
            "root_cause_category": root_cause_category,
            "root_cause": _text(old.get("root_cause", "") if root_cause is None else root_cause, "root cause",
                                max_len=LONG_TEXT),
            "whys": whys, **self._report_stamp(by),
        })
        return self.failure_report(report_id)

    _INVESTIGATION_WORDS = {"notes": "what was found", "root_cause_category": "the root cause category",
                            "root_cause": "the root cause", "whys": "the whys"}

    @staticmethod
    def _investigation_value(field: str, value):
        """An investigation field in one form, to tell whether two copies say the same."""
        if field == "whys":
            return [w for w in (str(w or "").strip() for w in (value if isinstance(value, list) else [])) if w]
        return str(value or "").strip()

    def _investigation_unchanged(self, old: dict, base, given: dict) -> None:
        """Refuse a save over someone else's: a field the caller is changing (given, with
        what they read in base) that no longer holds what they read, nor what they send."""
        if base is None:
            return
        if not isinstance(base, dict):
            raise Invalid("base is the investigation as you read it: any of notes, root_cause_category, root_cause, "
                          "whys.")
        value = self._investigation_value
        clash = [k for k in self._INVESTIGATION_WORDS
                 if k in base and given.get(k) is not None
                 and value(k, old.get(k)) not in (value(k, base[k]), value(k, given[k]))]
        if clash:
            words = " and ".join(self._INVESTIGATION_WORDS[k] for k in clash)
            last = f" (the investigation was last saved by {old['by']})" if old.get("by") else ""
            raise Changed(f"{words[0].upper()}{words[1:]} changed while you had this report open{last}, so yours "
                          "wasn't saved. Copy what you typed, open the report again to see what's there now, "
                          "then add yours.")

    def _report_work_order(self, work_order_id) -> str | None:
        """A work order linked from a corrective action: one in this workspace, or none."""
        if work_order_id in (None, "", "none"):
            return None
        # Work orders off: only a reference kept elsewhere (work_order_ref) can be linked.
        self._need_work_management()
        if not self.cmms:
            raise Invalid("Work orders aren't available on your account: keep a number or link from elsewhere "
                          "in work_order_ref instead.")
        if self.s.node(self.org, work_order_id, "WorkOrder") is None:
            raise Invalid("work_order_id must be a work order in this workspace (its id); for a number or link "
                          "kept elsewhere, use work_order_ref.")
        return work_order_id

    @one_at_a_time
    def add_corrective_action(self, report_id: str, what, owner="", due=None, work_order_id=None, work_order_ref="",
                              by=None) -> dict:
        """A corrective action on an open report: what to do, who owns it, when it's
        due. work_order_id links a work order here; work_order_ref is a number or
        link kept elsewhere (text only: no integration)."""
        r = self._open_report(report_id)
        what = _text(what, "corrective action", required=True, max_len=LONG_TEXT)
        if len(r.get("actions") or []) >= MAX_ACTIONS_PER_REPORT:
            raise LimitReached(f"A failure report can hold at most {MAX_ACTIONS_PER_REPORT} corrective actions.")
        self._emit("failure_report.action_added", {
            "id": report_id, "action_id": new_id(), "what": what, "owner": _text(owner, "owner's name"),
            "due": _day(due, "due date") if due else None, "work_order_id": self._report_work_order(work_order_id),
            "work_order_ref": _text(work_order_ref, "work order reference"), **self._report_stamp(by),
        })
        return self.failure_report(report_id)

    @one_at_a_time
    def update_corrective_action(self, report_id: str, action_id: str, /, by=None, **changes) -> dict:
        """Change one corrective action: what, owner, due, status (open, done or
        dropped), done_on (default today when marked done), done_note (what was done and
        how it was checked, or why it was dropped), work_order_id, work_order_ref."""
        r = self._open_report(report_id)
        action = next((a for a in r.get("actions") or [] if a["id"] == action_id), None)
        if action is None:
            raise NotFound(f"CorrectiveAction {action_id}")
        unknown = [k for k in changes if k not in _ACTION_FIELDS]
        if unknown:
            raise Invalid(f"A corrective action's fields are {', '.join(_ACTION_FIELDS)}, not {', '.join(unknown)}.")
        out: dict = {}
        if "what" in changes:
            out["what"] = _text(changes["what"], "corrective action", required=True, max_len=LONG_TEXT)
        if "owner" in changes:
            out["owner"] = _text(changes["owner"], "owner's name")
        if "due" in changes:
            out["due"] = _day(changes["due"], "due date") if changes["due"] else None
        if "work_order_id" in changes:
            out["work_order_id"] = self._report_work_order(changes["work_order_id"])
        if "work_order_ref" in changes:
            out["work_order_ref"] = _text(changes["work_order_ref"], "work order reference")
        if "done_note" in changes:
            out["done_note"] = _text(changes["done_note"], "note")
        if "status" in changes:
            if changes["status"] not in ACTION_STATUSES:
                raise Invalid(f"An action's status is one of {', '.join(ACTION_STATUSES)}.")
            out["status"] = changes["status"]
        if "done_on" in changes:
            out["done_on"] = self._not_future(changes["done_on"], "date it was done") if changes["done_on"] else None
        status = out.get("status", action.get("status"))
        if status == "done" and not out.get("done_on", action.get("done_on")):
            out["done_on"] = self.today()
        elif status != "done" and "done_on" not in out and action.get("done_on"):
            out["done_on"] = None
        out = {k: v for k, v in out.items() if action.get(k) != v and (v or action.get(k) or k != "done_note")}
        if not out:
            return self.failure_report(report_id)
        self._emit("failure_report.action_updated", {"id": report_id, "action_id": action_id, "changes": out,
                                                     **self._report_stamp(by)})
        return self.failure_report(report_id)

    @one_at_a_time
    def raise_action_work_order(self, report_id: str, action_id: str, by=None) -> dict:
        """A corrective work order for one corrective action, on the report's position,
        linked to the action (its work_order_id), so the report and the work order name
        each other. The action keeps any reference typed before. Returns the report."""
        self._need_work_management()
        r = self._open_report(report_id)
        action = next((a for a in r.get("actions") or [] if a["id"] == action_id), None)
        if action is None:
            raise NotFound(f"CorrectiveAction {action_id}")
        if action.get("work_order_id"):
            raise Invalid("This action has a work order already: open it from the action.")
        label = self._report_label(r)
        wo = self.open_work_order(r["position_id"], shortened(f"{label}: {action['what']}")[0], type="corrective",
                                  due=action.get("due"),
                                  notes=f"Corrective action on {label} ({r.get('title') or ''}): {action['what']}")
        return self.update_corrective_action(report_id, action_id, by=by, work_order_id=wo["id"])

    @one_at_a_time
    def verify_failure_report(self, report_id: str, result, notes="", verified_on=None, by=None) -> dict:
        """Did the corrective action work? result worked, not_worked or unclear, with
        notes and the date checked (default today). Read repeat_check on the report
        for the failures at the position since. A check after another keeps the earlier
        one (earlier_checks): who looked, when and what they said."""
        r = self._open_report(report_id)
        if result not in VERIFICATION_RESULTS:
            raise Invalid(f"The result is one of {', '.join(VERIFICATION_RESULTS)}.")
        self._emit("failure_report.checked_again" if r.get("verification") else "failure_report.verified", {
            "id": report_id, "result": result, "notes": _text(notes, "notes"),
            "verified_on": self._not_future(verified_on, "verification date"), **self._report_stamp(by),
        })
        return self.failure_report(report_id)
