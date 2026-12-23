"""Projectors: a failure report passed between people (Dec 2026): who has it now, dated
notes, the analyses attached to it, the check that will show it worked, something noticed
that isn't a failure yet, and a report moved to the position it's really about. All kept on
the report node, like the rest of its loop (projectors/failure_reports.py)."""

from __future__ import annotations

from backend.maintenance.core.helpers import shortened
from backend.maintenance.projectors.failure_reports import (
    _REPORT_ITEM_FIELDS, _failure_report_filed, _failure_report_verified, _repoint, _report_history, _report_line,
)
from backend.maintenance.store import GraphStore


def _stamp(p: dict) -> dict:
    return {"on": p["on"], "at": p["at"], "by": p["by"]}


def _failure_report_given(s: GraphStore, org: str, p: dict) -> None:
    """Who has the report now, what they're asked and by when; to "" = nobody. The history keeps the whole
    question: the report shows it only while that person has it."""
    r = s.node(org, p["id"])
    had = r.get("with") or {}
    given = {"name": p["to"], "uid": p.get("to_uid"), "note": p.get("note", ""), "due": p.get("due"),
             **_stamp(p)} if p.get("to") else None
    who = f"Changed what {p['to']} is asked" if p.get("to") and p["to"] == had.get("name") else f"Given to {p['to']}"
    label = who + (f", by {p['due']}" if p.get("due") else "") if given else "Given to nobody"
    line = f"{label}: {p['note']}" if p.get("note") else label
    s.patch_node(org, p["id"], {"with": given, "history": _report_history(r, p, line)})


def _failure_report_noted(s: GraphStore, org: str, p: dict) -> None:
    r = s.node(org, p["id"])
    s.patch_node(org, p["id"], {"notes": list(r.get("notes") or []) + [{"id": p["note_id"], "text": p["text"], **_stamp(p)}],
                                "history": _report_history(r, p, _report_line("Note", p["text"]))})


def _failure_report_linked(s: GraphStore, org: str, p: dict) -> None:
    r = s.node(org, p["id"])
    link = {"id": p["link_id"], "title": p["title"], "url": p["url"], "kind": p.get("kind", ""), **_stamp(p)}
    s.patch_node(org, p["id"], {"links": list(r.get("links") or []) + [link],
                                "history": _report_history(r, p, _report_line("Attached", p["title"]))})


def _failure_report_unlinked(s: GraphStore, org: str, p: dict) -> None:
    r = s.node(org, p["id"])
    gone: dict = next((x for x in r.get("links") or [] if x["id"] == p["link_id"]), {})
    s.patch_node(org, p["id"], {"links": [x for x in r.get("links") or [] if x["id"] != p["link_id"]],
                                "history": _report_history(r, p, _report_line("Took off", gone.get("title")))})


def _failure_report_check_planned(s: GraphStore, org: str, p: dict) -> None:
    """What will show the fix worked (text), the day to look (due) and the day it counts from (since)."""
    r = s.node(org, p["id"])
    plan: dict | None = {"text": p["text"], "due": p.get("due"), "since": p.get("since"), **_stamp(p)}
    if not (p["text"] or p.get("due") or p.get("since")):
        plan = None
    dates = [f"{word} {p[k]}" for k, word in (("since", "counted from"), ("due", "to look at on")) if p.get(k)]
    label = ", ".join(["What will show it worked", *dates])
    s.patch_node(org, p["id"], {"check": plan, "history": _report_history(
        r, p, _report_line(label, p["text"]) if plan else "What will show it worked: cleared")})


def _failure_report_checked_again(s: GraphStore, org: str, p: dict) -> None:
    """A check after another: the earlier one is kept with who made it, and the new one counts."""
    r = s.node(org, p["id"])
    earlier = list(r.get("earlier_checks") or []) + [r["verification"]] if r.get("verification") else r.get("earlier_checks") or []
    s.patch_node(org, p["id"], {"earlier_checks": earlier})
    _failure_report_verified(s, org, p)


def _failure_report_to_look_at(s: GraphStore, org: str, p: dict) -> None:
    """A report brought in from a sheet that says it's something to look at: counted as no failure."""
    s.patch_node(org, p["id"], {"to_look_at": True})


def _failure_report_noticed(s: GraphStore, org: str, p: dict) -> None:
    """Something to look at, not a failure (yet): a report like any other that ends no item's life."""
    _failure_report_filed(s, org, p)
    s.patch_node(org, p["id"], {"to_look_at": True, "history": [
        {"at": p["at"], "by": p["by"], "change": "Reported as something to look at"}]})


def _failure_report_confirmed(s: GraphStore, org: str, p: dict) -> None:
    """It was a failure after all: from here it counts as one, on the day it occurred."""
    r = s.node(org, p["id"])
    s.patch_node(org, p["id"], {"to_look_at": False, "history": _report_history(r, p, "Confirmed as a failure")})


def _failure_report_moved(s: GraphStore, org: str, p: dict) -> None:
    r = s.node(org, p["id"])
    s.delete_edge(org, "REPORTED_AT", p["id"], r["position_id"])
    s.put_edge(org, "REPORTED_AT", p["id"], p["position_id"])
    _repoint(s, org, "INVOLVES", p["id"], r.get("item_id"), p.get("item_id"))
    _repoint(s, org, "FOUND", p["id"], r.get("failure_mode_id"), p.get("failure_mode_id"))
    s.patch_node(org, p["id"], {
        "position_id": p["position_id"], **{k: p.get(k) for k in _REPORT_ITEM_FIELDS},
        "failure_mode_id": p.get("failure_mode_id"),
        "history": _report_history(r, p, f"Moved from {shortened(p['from_name'], 60)[0]} to {shortened(p['to_name'], 60)[0]}")})


PROJECTORS = {
    "failure_report.given": _failure_report_given,
    "failure_report.noted": _failure_report_noted,
    "failure_report.linked": _failure_report_linked,
    "failure_report.unlinked": _failure_report_unlinked,
    "failure_report.check_planned": _failure_report_check_planned,
    "failure_report.checked_again": _failure_report_checked_again,
    "failure_report.noticed": _failure_report_noticed,
    "failure_report.to_look_at": _failure_report_to_look_at,
    "failure_report.confirmed": _failure_report_confirmed,
    "failure_report.moved": _failure_report_moved,
}
