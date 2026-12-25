"""Maintenance: a failure report passed between people (Dec 2026). Who has it now and what
they're asked, dated notes anyone can add, the analyses that back it up, the check that will
show the fix worked, something to look at that isn't a failure (yet), and a report moved to
the position it's really about."""

from __future__ import annotations

import re

from backend.maintenance.core import limits as _limits
from backend.maintenance.core.errors import Invalid, LimitReached, NotFound
from backend.maintenance.core.helpers import _day, _text
from backend.maintenance.core.limits import LONG_TEXT
from backend.maintenance.core.terms import counts_as_failure
from backend.maintenance.ops.failure_reports import one_at_a_time
from backend.maintenance.store import new_id

# What an attached address opens (for its label); anything else is a plain "link".
LINK_KINDS = ("model", "comparison", "dataset", "diagram", "forecast", "analysis", "test_plan", "report", "document",
              "link")
# A report's history lines (projectors/failure_reports.py) that answer what someone was given it for. Read in their
# order: two can carry the same second.
PART_DONE = {"Investigated": "investigated", "Verified": "checked"}
MAX_URL = 2000  # a comparison's address carries its settings


def same_person(name, user: dict | None, uid=None) -> bool:
    """Whether a person on a report (their uid when it was picked from the team, else the name typed) is ``user``."""
    user = user or {}
    if uid and user.get("uid"):
        return uid == user["uid"]
    given = " ".join(str(name or "").split()).casefold()
    return bool(given) and given in {" ".join(str(user.get(k) or "").split()).casefold() for k in ("name", "email")}


class ReportHandoverOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`."""

    @one_at_a_time
    def give_failure_report(self, report_id: str, to="", note="", due=None, to_uid=None, by=None) -> dict:
        """Hand an open report to a person: to (their name; "" = nobody has it), what they're
        asked (note) and by when (due). to_uid: the team member picked, so the report is
        theirs whatever their name reads. It replaces whoever had it."""
        r = self._open_report(report_id)
        to, note = _text(to, "name of who has it"), _text(note, "note")
        day = _day(due, "date it's wanted by") if due else None
        if not to and (note or day):
            raise Invalid("Say who it's for: a note or a date goes with a person.")
        had = r.get("with") or {}
        if (to, note, day) == (had.get("name", ""), had.get("note", ""), had.get("due")):
            return self.failure_report(report_id)
        self._emit("failure_report.given", {"id": report_id, "to": to, "to_uid": str(to_uid) if to and to_uid else None,
                                            "note": note, "due": day, **self._report_stamp(by)})
        return self.failure_report(report_id)

    @one_at_a_time
    def note_failure_report(self, report_id: str, text, by=None) -> dict:
        """Add a dated note, whatever the report's status: what was seen, asked or found since. Notes are kept as
        written, with who and when; the details stay the reporter's."""
        r = self._get(report_id, "FailureReport")
        text = _text(text, "note", required=True)
        if len(r.get("notes") or []) >= _limits.MAX_NOTES_PER_REPORT:
            raise LimitReached(f"A failure report can hold at most {_limits.MAX_NOTES_PER_REPORT} notes.")
        self._emit("failure_report.noted", {"id": report_id, "note_id": new_id(), "text": text, **self._report_stamp(by)})
        return self.failure_report(report_id)

    @one_at_a_time
    def attach_to_failure_report(self, report_id: str, url, title="", kind=None, by=None) -> dict:
        """Attach the analysis behind a report: url (a page in Reliafy as its path, "/models/…", or a web address
        kept elsewhere), what to call it (title) and what it is (kind)."""
        r = self._open_report(report_id)
        url = _text(url, "address", required=True, max_len=MAX_URL)
        if not re.match(r"^(/(?!/)|https?://)\S+$", url):
            raise Invalid("The address is a page in Reliafy (it starts with /) or a web address (https://…).")
        if kind not in (None, "") and kind not in LINK_KINDS:
            raise Invalid(f"kind is one of {', '.join(LINK_KINDS)}.")
        links = r.get("links") or []
        if any(x["url"] == url for x in links):
            raise Invalid("That's attached to this report already.")
        if len(links) >= _limits.MAX_LINKS_PER_REPORT:
            raise LimitReached(f"A failure report can hold at most {_limits.MAX_LINKS_PER_REPORT} attached analyses.")
        self._emit("failure_report.linked", {"id": report_id, "link_id": new_id(), "url": url, "kind": kind or "link",
                                             "title": _text(title, "title") or url[:_limits.SHORT_TEXT],
                                             **self._report_stamp(by)})
        return self.failure_report(report_id)

    @one_at_a_time
    def detach_from_failure_report(self, report_id: str, link_id: str, by=None) -> dict:
        r = self._open_report(report_id)
        if not any(x["id"] == link_id for x in r.get("links") or []):
            raise NotFound(f"Attachment {link_id}")
        self._emit("failure_report.unlinked", {"id": report_id, "link_id": link_id, **self._report_stamp(by)})
        return self.failure_report(report_id)

    @one_at_a_time
    def plan_report_check(self, report_id: str, text="", due=None, since=None, by=None) -> dict:
        """Say how anyone will know the fix worked, before it's checked: in words (how long it must run without
        failing again), the day to look (due) and the day it counts from (since: the day the fix was all in).
        Nothing given clears it. since is what the repeat check counts from, once given."""
        r = self._open_report(report_id)
        text = _text(text, "test", max_len=LONG_TEXT)
        due = _day(due, "date to look at it") if due else None
        since = _day(since, "date it counts from") if since else None
        if due and since and due < since:
            raise Invalid("The day to look at it is before the day it counts from.")
        had = r.get("check") or {}
        if (text, due, since) == (had.get("text", ""), had.get("due"), had.get("since")):
            return self.failure_report(report_id)
        self._emit("failure_report.check_planned", {"id": report_id, "text": text, "due": due, "since": since,
                                                    **self._report_stamp(by)})
        return self.failure_report(report_id)

    @one_at_a_time
    def confirm_failure_report(self, report_id: str, by=None) -> dict:
        """Something reported to look at was a failure: from here it counts as one, on the day it occurred."""
        r = self._open_report(report_id)
        if r.get("to_look_at"):
            self._emit("failure_report.confirmed", {"id": report_id, **self._report_stamp(by)})
        return self.failure_report(report_id)

    @one_at_a_time
    def move_failure_report(self, report_id: str, position_id: str, by=None) -> dict:
        """Move an open report to the position it's really about. The item becomes the one fitted there the day it
        occurred; its failure mode comes along when that position (or one above it) has it, else it's cleared."""
        r = self._open_report(report_id)
        position = self._get(position_id, "Position")
        if position_id == r["position_id"]:
            return self.failure_report(report_id)
        self._reportable(position)
        mode = None
        if r.get("failure_mode_id"):
            try:
                mode = self._mode_id(position_id, self._mode_ref(position_id, r["failure_mode_id"], None, above=True))
            except Invalid:
                mode = None
        old = self.s.node(self.org, r["position_id"]) or {}
        self._emit("failure_report.moved", {
            "id": report_id, "position_id": position_id, **self._report_item_snapshot(self._item_fitted_on(position_id, r["occurred_on"])),
            "failure_mode_id": mode, "from_name": old.get("name") or "", "to_name": position["name"], **self._report_stamp(by)})
        return self.failure_report(report_id)

    # ---- what the page and Home read from it ---------------------------------------------

    def _report_ref(self, report_id) -> dict | None:
        """Another report, enough to name and open it."""
        r = report_id and self.s.node(self.org, report_id, "FailureReport")
        return {"id": r["id"], "label": self._report_label(r), "title": r.get("title"), "status": r["status"],
                "position_id": r["position_id"]} if r else None

    def _duplicates_of(self, r: dict) -> list[dict]:
        """The reports rejected as duplicates of this one (its other half of the link)."""
        found = [x for x in self.s.nodes(self.org, "FailureReport") if x["id"] != r["id"]
                 and (x.get("rejected") or {}).get("duplicate_of") == r["id"]]
        return [self._report_ref(x["id"]) | {"found_by": x.get("found_by") or ""}
                for x in sorted(found, key=lambda x: x["number"])]

    def _earlier_here(self, r: dict, reports: list[dict]) -> dict:
        """The failures reported at the same position before this one: {count, latest: the last three, newest first}."""
        when = (r["occurred_on"], r["number"])
        before = sorted((x for x in reports if x["id"] != r["id"] and x.get("position_id") == r["position_id"]
                         and counts_as_failure(x) and (x["occurred_on"], x["number"]) < when),
                        key=lambda x: (x["occurred_on"], x["number"]), reverse=True)
        return {"count": len(before), "latest": [{**self._report_ref(x["id"]), "occurred_on": x["occurred_on"]} for x in before[:3]]}

    def _fitted_since(self, r: dict) -> dict | None:
        """What went in at the report's position after the item it's about: {item, from, fitment_id}; None when that item (or
        nothing) is still there."""
        for f in sorted(self._fitments_at(r["position_id"]), key=lambda f: f["from"]):
            item = self.s.inn(self.org, f["id"], "IN")
            if item and f["from"] >= r["occurred_on"] and item[0]["id"] != r.get("item_id"):
                return {"item": self._item_brief(item[0]), "from": f["from"], "fitment_id": f["id"]}
        return None

    @staticmethod
    def report_given(r: dict) -> dict | None:
        """Who has a report (its ``with``), with ``answered`` ({at, what}) once they've done their part: since it was given
        to them they recorded the investigation or a check, and no action of theirs is open. What they were asked, and the
        day it was wanted by, are behind them then, though the report is still theirs. Read, never recorded."""
        given = r.get("with")
        if not given:
            return None
        them = {"uid": given.get("uid"), "name": given["name"]}
        if any(a.get("status") == "open" and same_person(a.get("owner"), them, a.get("owner_uid")) for a in r.get("actions") or []):
            return given
        for h in reversed(r.get("history") or []):
            if h["change"].startswith(("Given to ", "Changed what ")):
                break
            what = next((what for word, what in PART_DONE.items() if h["change"].startswith(word)), None)
            if what and same_person(h.get("by"), them):
                return {**given, "answered": {"at": h["at"], "what": what}}
        return given

    def report_waits_on(self, r: dict, user: dict | None) -> dict:
        """What of an open report waits on ``user``: {given: it's with them, actions: [their open actions]}."""
        given = r.get("with") or {}
        return {"given": bool(given) and same_person(given.get("name"), user, given.get("uid")),
                "actions": [a for a in r.get("actions") or [] if a.get("status") == "open" and same_person(a.get("owner"), user)]}
