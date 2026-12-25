"""Projectors: failure reports."""

from __future__ import annotations

from backend.maintenance.store import GraphStore
from backend.maintenance.core.helpers import shortened
from backend.maintenance.core.terms import OPEN_REPORT_STATUSES, REPORT_STATUS_WORDS


# ---- failure reports (Nov 2026): the loop from a failure to its closure ---------------
# A FailureReport is raised at a position (REPORTED_AT, with position_id on the node:
# the key every read goes by), keeps the item that was there as a snapshot (INVOLVES
# the item while it exists; the item_* fields stay however its fitments change later)
# and names the failure mode found (FOUND). Its investigation, corrective actions,
# verification and history live on the node, as a work order keeps its notes.

_REPORT_ITEM_FIELDS = ("item_id", "item_name", "item_serial", "part_id", "part_number", "part_name",
                       "item_class_id", "item_class_name")
_REPORT_FIELDS = ("title", "description", "occurred_on", "found_by", "consequence", "failure_mode_id")
_ACTION_FIELDS = ("what", "owner", "due", "status", "done_on", "work_order_id", "work_order_ref",
                  "done_note")  # what was done and how it was checked (Dec 2026)


def _report_history(report: dict, p: dict, change: str) -> list:
    return list(report.get("history") or []) + [{"at": p["at"], "by": p["by"], "change": change}]


def _report_line(label: str, text) -> str:
    """A history line: the change, with what it was about when there's text."""
    return f"{label}: {shortened(text, 80)[0]}" if text else label


def _repoint(s: GraphStore, org: str, edge: str, src: str, old, new) -> None:
    """Move an edge from one end to another (either may be none)."""
    if old and old != new:
        s.delete_edge(org, edge, src, old)
    if new and new != old:
        s.put_edge(org, edge, src, new)


def _failure_report_filed(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "FailureReport", {
        "number": p["number"], "position_id": p["position_id"],
        **{k: p.get(k) for k in _REPORT_ITEM_FIELDS}, **{k: p.get(k) for k in _REPORT_FIELDS},
        "status": "reported", "filed_on": p["on"], "actions": [], "investigation": None, "verification": None,
        "closed": None, "rejected": None, "history": [{"at": p["at"], "by": p["by"], "change": "Reported"}],
    })
    s.put_edge(org, "REPORTED_AT", p["id"], p["position_id"])
    _repoint(s, org, "INVOLVES", p["id"], None, p.get("item_id"))
    _repoint(s, org, "FOUND", p["id"], None, p.get("failure_mode_id"))


def _failure_report_updated(s: GraphStore, org: str, p: dict) -> None:
    r = s.node(org, p["id"])
    changes = dict(p["changes"])
    if "item_id" in changes:
        _repoint(s, org, "INVOLVES", p["id"], r.get("item_id"), changes["item_id"])
    if "failure_mode_id" in changes:
        _repoint(s, org, "FOUND", p["id"], r.get("failure_mode_id"), changes["failure_mode_id"])
    s.patch_node(org, p["id"], changes | {"history": _report_history(r, p, p["change"])})


def _failure_report_status(s: GraphStore, org: str, p: dict) -> None:
    r = s.node(org, p["id"])
    status, note = p["status"], p.get("note", "")
    word = REPORT_STATUS_WORDS.get(status, status)
    if r.get("status") in ("closed", "rejected", "no_fault_found") and status in OPEN_REPORT_STATUSES:
        word = f"Reopened as {word.lower()}"
    changes = {"status": status, "closed": None, "rejected": None}
    if r.get("no_fault_found") is not None:  # only on reports that had one, so older replays are unchanged
        changes["no_fault_found"] = None
    if status == "closed":
        changes["closed"] = {"on": p["on"], "by": p["by"], "note": note}
    elif status == "rejected":
        changes["rejected"] = {"on": p["on"], "by": p["by"], "note": note, "duplicate_of": p.get("duplicate_of")}
    s.patch_node(org, p["id"], changes | {"history": _report_history(r, p, _report_line(word, note))})


def _failure_report_closed_without_check(s: GraphStore, org: str, p: dict) -> None:
    """failure_report.closed_without_check (Dec 2026): closed with no verification that says it worked.
    Why is kept beside the sign-off (without_check), with what the last one said (check; null: there was none)."""
    r = s.node(org, p["id"])
    closed = {"on": p["on"], "by": p["by"], "note": p.get("note", ""), "without_check": p["why"],
              "check": p.get("result")}
    line = _report_line("Closed without a verification that worked", p["why"])
    if p.get("note"):
        line += f" ({shortened(p['note'], 80)[0]})"
    s.patch_node(org, p["id"], {"status": "closed", "closed": closed, "rejected": None,
                                **({"no_fault_found": None} if r.get("no_fault_found") is not None else {}),
                                "history": _report_history(r, p, line)})


def _failure_report_no_fault_found(s: GraphStore, org: str, p: dict) -> None:
    """failure_report.no_fault_found (Nov 2026): the removal was tested and nothing was
    wrong. The report ends there (like a rejection) but stays as a removal: the
    finding (note) and how it was tested are kept; it never counts as a failure."""
    r = s.node(org, p["id"])
    finding = {"on": p["on"], "by": p["by"], "note": p.get("note", ""), "tested_with": p.get("tested_with", "")}
    s.patch_node(org, p["id"], {"status": "no_fault_found", "closed": None, "rejected": None,
                                "no_fault_found": finding,
                                "history": _report_history(r, p, _report_line("No fault found", p.get("note")))})


def _failure_report_investigated(s: GraphStore, org: str, p: dict) -> None:
    r = s.node(org, p["id"])
    investigation = {k: p.get(k) for k in ("notes", "root_cause_category", "root_cause", "whys")}
    investigation |= {"on": p["on"], "by": p["by"]}
    about = p.get("root_cause") or p.get("root_cause_category") or ""
    s.patch_node(org, p["id"], {"investigation": investigation,
                                "history": _report_history(r, p, _report_line("Investigated", about))})


def _failure_report_action_added(s: GraphStore, org: str, p: dict) -> None:
    r = s.node(org, p["id"])
    action = {"id": p["action_id"], "what": p["what"], "owner": p.get("owner", ""), "due": p.get("due"),
              "status": "open", "done_on": None, "work_order_id": p.get("work_order_id"),
              "work_order_ref": p.get("work_order_ref", ""), "added": {"on": p["on"], "by": p["by"]},
              "ended": None}
    s.patch_node(org, p["id"], {"actions": list(r.get("actions") or []) + [action],
                                "history": _report_history(r, p, _report_line("Action added", p["what"]))})


def _failure_report_action_updated(s: GraphStore, org: str, p: dict) -> None:
    r = s.node(org, p["id"])
    changes = {k: v for k, v in p["changes"].items() if k in _ACTION_FIELDS}
    actions, what = [], ""
    for a in r.get("actions") or []:
        a = dict(a)
        if a["id"] == p["action_id"]:
            a.update(changes)
            what = a.get("what", "")
            # Who marked it done or dropped, and when (Dec 2026); cleared when it's reopened.
            if changes.get("status") in ("done", "dropped"):
                a["ended"] = {"on": p["on"], "by": p["by"], "status": changes["status"]}
            elif changes.get("status") == "open":
                a["ended"] = None
        actions.append(a)
    label = {"done": "Action done", "dropped": "Action dropped", "open": "Action reopened"}.get(
        changes.get("status"), "Action changed")
    line = _report_line(label, what)
    if changes.get("done_note"):
        line += f" ({shortened(changes['done_note'], 120)[0]})"
    s.patch_node(org, p["id"], {"actions": actions, "history": _report_history(r, p, line)})


def _failure_report_verified(s: GraphStore, org: str, p: dict) -> None:
    r = s.node(org, p["id"])
    verification = {"result": p["result"], "notes": p.get("notes", ""), "verified_on": p["verified_on"],
                    "on": p["on"], "by": p["by"]}
    word = {"worked": "it worked", "not_worked": "it didn't work", "unclear": "unclear"}.get(p["result"], p["result"])
    s.patch_node(org, p["id"], {"verification": verification,
                                "history": _report_history(r, p, f"Verified: {word}")})


def _failure_report_imported(s: GraphStore, org: str, p: dict) -> None:
    """failure_report.imported (Dec 2026): a past report brought in whole from a sheet
    (report_import.py), at whatever stage it had reached, with its own dates. Its
    history says when it was reported and ended, then who imported it."""
    status = p["status"]
    ended = p.get("ended") or None
    history = [{"at": f"{p['reported_on']}T00:00:00+00:00", "by": "", "change": "Reported"}]
    closed = rejected = no_fault = None
    if ended and status in ("closed", "rejected", "no_fault_found"):
        word = REPORT_STATUS_WORDS[status]
        history.append({"at": f"{ended['on']}T00:00:00+00:00", "by": ended.get("by") or "",
                        "change": _report_line(word, ended.get("note"))})
        if status == "closed":
            closed = {"on": ended["on"], "by": ended.get("by") or "", "note": ended.get("note") or ""}
        elif status == "rejected":
            rejected = {"on": ended["on"], "by": ended.get("by") or "", "note": ended.get("note") or "",
                        "duplicate_of": None}
        else:
            no_fault = {"on": ended["on"], "by": ended.get("by") or "", "note": ended.get("note") or "",
                        "tested_with": ""}
    history.append({"at": p["at"], "by": p["by"], "change": _report_line("Imported", p.get("reference"))})
    actions = [{"id": a["id"], "what": a["what"], "owner": a.get("owner", ""), "due": a.get("due"),
                "status": a["status"], "done_on": a.get("done_on"), "work_order_id": None, "work_order_ref": "",
                "added": {"on": p["reported_on"], "by": ""}, "ended": a.get("ended")} for a in p.get("actions") or []]
    s.put_node(org, p["id"], "FailureReport", {
        "number": p["number"], "position_id": p["position_id"],
        **{k: p.get(k) for k in _REPORT_ITEM_FIELDS}, **{k: p.get(k) for k in _REPORT_FIELDS},
        "reference": p.get("reference") or "", "status": status, "filed_on": p["reported_on"], "actions": actions,
        "investigation": p.get("investigation"), "verification": p.get("verification"),
        "closed": closed, "rejected": rejected, "no_fault_found": no_fault, "history": history,
    })
    s.put_edge(org, "REPORTED_AT", p["id"], p["position_id"])
    _repoint(s, org, "INVOLVES", p["id"], None, p.get("item_id"))
    _repoint(s, org, "FOUND", p["id"], None, p.get("failure_mode_id"))
