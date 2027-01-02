"""Past failure reports from a sheet (the history import's ``failure_reports`` sheet),
and the same sheet written from the reports already here, so it round-trips.

One row per report. Columns (names matched by their words, so ``Occurred on`` and
``occurred_on`` are the same column; only position, title and occurred_on are
required):

=========================  ===========================================================
position                   the position's path (``Plant > Pump A``) or its id
title, description         what happened, and the details
occurred_on, reported_on   when it failed; when it was reported (default occurred_on)
found_by, consequence      who found it; the RCM consequence (or blank)
failure_mode               the failure mode in words (the position's of that name, else
                           a new one)
item_serial                the item's serial (default: the item fitted there that day)
reference                  its number in the old system, kept as text and searchable
status                     reported, investigating, corrective_action, verifying,
                           closed, rejected or no_fault_found (default: closed when
                           closed_on is given, else reported)
root_cause_category,       the investigation
root_cause,
investigation_notes
action_N_what, _owner,     up to five corrective actions (N = 1 to 5); status open,
_due, _status, _done_on    done or dropped (default done when done_on is given)
verification_result,       worked, not_worked or unclear, and when it was checked
verified_on
closed_on, closed_by,      when and by whom a closed, rejected or no-fault-found report
note                       ended, and the sign-off, reason or finding
to_look_at                 yes: something noticed, counted as no failure until it's confirmed
id                         written by the export: a row whose id is a report here is
                           skipped
=========================  ===========================================================

Every row is checked before anything is written; with any error nothing is, and
each error names its row and column. A closed row needs no verification: history
is history. A row whose reference (or id) is already a report here is skipped and
listed, so the same file can be run twice. Imported reports take the next FR
numbers in the order they occurred.
"""

from __future__ import annotations

import re

from backend import log_facts
from backend.maintenance import hierarchy
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import _text, _utc_now
from backend.maintenance.core.limits import LONG_TEXT, MAX_REPORTS
from backend.maintenance.core.terms import (
    ACTION_STATUSES, REPORT_CONSEQUENCES, REPORT_STATUSES, ROOT_CAUSE_CATEGORIES,
    VERIFICATION_RESULTS,
)
from backend.maintenance.importer import MAX_ROWS, check_rows
from backend.maintenance.store import new_id

SHEET = "failure_reports"
MAX_ACTIONS = 5
MAX_ERRORS = 20
_ACTION_PARTS = ("what", "owner", "due", "status", "done_on")
COLUMNS = (("position", "title", "occurred_on", "reported_on", "description", "found_by", "consequence",
            "failure_mode", "item_serial", "reference", "status", "root_cause_category", "root_cause",
            "investigation_notes")
           + tuple(f"action_{n}_{part}" for n in range(1, MAX_ACTIONS + 1) for part in _ACTION_PARTS)
           + ("verification_result", "verified_on", "closed_on", "closed_by", "note", "to_look_at", "id"))
_ENDED = ("closed", "rejected", "no_fault_found")


def _key(name) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(name or "").lower()).strip("_")


def _word(value) -> str:
    """A vocabulary word as typed ('No fault found', 'not-worked') in its stored form."""
    return _key(value)


def _date(value: str) -> str | None:
    """A day as this sheet has them: 2024-03-18 as its own export writes it, or day first.
    ValueError when it isn't one."""
    import pandas as pd

    from backend.services.excel import serial_day

    try:
        # serial_day: an Excel date stored as its number.
        return serial_day(value) or pd.to_datetime(value, dayfirst=not re.match(r"^\d{4}-", value)).date().isoformat()
    except (TypeError, OverflowError) as err:
        raise ValueError(str(err)) from None


class _Row:
    def __init__(self, n: int, raw: dict):
        self.n = n
        self.cells = {_key(k): str(v if v is not None else "").strip() for k, v in raw.items()}
        self.errors: list[str] = []

    def get(self, column: str) -> str:
        return self.cells.get(column, "")

    def problem(self, column: str, text: str) -> None:
        self.errors.append(f"Row {self.n}, {column}: {text}")

    def text(self, column: str, what: str, required: bool = False, max_len: int | None = None) -> str:
        try:
            return _text(self.get(column), what, required=required, max_len=max_len)
        except Invalid as err:
            self.problem(column, str(err))
            return ""

    def day(self, column: str, today: str, required: bool = False) -> str | None:
        value = self.get(column)
        if not value:
            if required:
                self.problem(column, "a date is needed (like 2024-03-18).")
            return None
        try:
            day = _date(value)
        except ValueError:
            self.problem(column, f"'{value[:40]}' isn't a date (use 2024-03-18).")
            return None
        if day and day > today:
            self.problem(column, f"{day} is in the future.")
        return day


def _positions(m) -> tuple[dict, dict, hierarchy.Register]:
    """Positions by id, and by path key (the tree's live positions)."""
    reg = hierarchy.Register(m)
    by_path: dict[str, list[str]] = {}
    for pid in reg.positions:
        by_path.setdefault(hierarchy._key(reg.path(pid)), []).append(pid)
    return {p["id"]: p for p in m.s.nodes(m.org, "Position")}, by_path, reg


def _items_by_serial(m) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for item in m.s.nodes(m.org, "Item"):
        serial = " ".join(str(item.get("serial") or "").split()).lower()
        if serial:
            out.setdefault(serial, []).append(item["id"])
    return out


def _check(m, rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Every row checked: the reports to make (in row order) and the rows skipped.
    Raises Invalid listing the problems, each by row and column."""
    if not rows:
        raise Invalid("The sheet has no rows.")
    if len(rows) > MAX_ROWS:
        raise Invalid(f"At most {MAX_ROWS} rows at a time.")
    check_rows(rows)
    known = set(COLUMNS)
    unknown = sorted({_key(k) for r in rows for k in r} - known - {""})
    if unknown:
        raise Invalid(f"Columns not in the failure_reports sheet: {', '.join(unknown[:10])}. The columns are "
                      f"{', '.join(COLUMNS[:14])}, action_1_what … action_5_done_on, verification_result, "
                      "verified_on, closed_on, closed_by, note, to_look_at (and id, from an export).")
    today = m.today()
    positions, by_path, _ = _positions(m)
    serials = _items_by_serial(m)
    reports = m.s.nodes(m.org, "FailureReport")
    existing_ids = {r["id"] for r in reports}
    existing_refs = {str(r.get("reference") or "").strip().lower(): r for r in reports if r.get("reference")}
    seen_refs: dict[str, int] = {}
    out, skipped, errors = [], [], []
    for n, raw in enumerate(rows, start=2):
        row = _Row(n, raw)
        if not any(row.cells.values()):
            continue
        reference = row.text("reference", "reference")
        ref_key = reference.lower()
        if row.get("id") and row.get("id") in existing_ids:
            skipped.append({"row": n, "reference": reference, "why": "this report is already here (its id)"})
            continue
        if ref_key and ref_key in existing_refs:
            had = existing_refs[ref_key]
            skipped.append({"row": n, "reference": reference,
                            "why": f"a report with this reference is already here (FR-{had['number']})"})
            continue
        if ref_key and ref_key in seen_refs:
            row.problem("reference", f"the same reference as row {seen_refs[ref_key]}.")
        elif ref_key:
            seen_refs[ref_key] = n

        # Where, and what.
        pid = None
        where = row.get("position")
        if not where:
            row.problem("position", "the position's path (Plant > Pump A) or its id is needed.")
        elif where in positions:
            pid = where
        else:
            found = by_path.get(hierarchy._key(hierarchy.split_path(where)), [])
            if len(found) == 1:
                pid = found[0]
            elif found:
                row.problem("position", f"{len(found)} positions have the path '{where[:80]}': use its id.")
            else:
                row.problem("position", f"no position '{where[:80]}' here. Use its path from the top "
                                        "(Plant > Pump A) or its id.")
        if pid and m._design_root_of(pid):
            row.problem("position", "that's a product's design: name the position of the item built from it.")
            pid = None
        title = row.text("title", "report's title", required=True)
        occurred = row.day("occurred_on", today, required=True)
        reported = row.day("reported_on", today) or occurred
        if occurred and reported and reported < occurred:
            row.problem("reported_on", f"{reported} is before it occurred ({occurred}).")
        consequence = _word(row.get("consequence")) or None
        if consequence is not None and consequence not in REPORT_CONSEQUENCES:
            row.problem("consequence", f"one of {', '.join(REPORT_CONSEQUENCES)}, or blank when not sure.")
            consequence = None
        mode_text = row.text("failure_mode", "failure mode")
        mode_ref = None
        if pid and mode_text:
            try:
                mode_ref = m._mode_ref(pid, None, mode_text, above=True)
            except Invalid as err:
                row.problem("failure_mode", str(err))
        item_id = None
        serial = " ".join(row.get("item_serial").split()).lower()
        if serial:
            found = serials.get(serial, [])
            if len(found) == 1:
                item_id = found[0]
            else:
                row.problem("item_serial", f"{'no item' if not found else f'{len(found)} items'} with serial "
                                           f"'{row.get('item_serial')[:60]}' here.")

        # Where it got to.
        closed_on = row.day("closed_on", today)
        status = _word(row.get("status")) or ("closed" if closed_on else "reported")
        if status not in REPORT_STATUSES:
            row.problem("status", f"one of {', '.join(REPORT_STATUSES)}.")
            status = "reported"
        note = row.text("note", "note")
        closed_by = row.text("closed_by", "name of who closed it")
        if status in _ENDED:
            if not closed_on:
                row.problem("closed_on", f"a {status.replace('_', ' ')} report needs the date it ended.")
            elif occurred and closed_on < occurred:
                row.problem("closed_on", f"{closed_on} is before it occurred ({occurred}).")
        else:
            for column, value in (("closed_on", closed_on), ("closed_by", closed_by), ("note", note)):
                if value:
                    row.problem(column, "goes with status closed, rejected or no_fault_found.")

        look = _word(row.get("to_look_at"))
        if look not in ("", "yes", "no", "true", "false"):
            row.problem("to_look_at", "yes (something noticed, counted as no failure until it's confirmed), or blank.")
        category = _word(row.get("root_cause_category")) or None
        if category and category not in ROOT_CAUSE_CATEGORIES:
            row.problem("root_cause_category", f"one of {', '.join(ROOT_CAUSE_CATEGORIES)}, or blank.")
            category = None
        root_cause = row.text("root_cause", "root cause", max_len=LONG_TEXT)
        notes = row.text("investigation_notes", "investigation notes", max_len=LONG_TEXT)
        investigation = ({"notes": notes, "root_cause_category": category, "root_cause": root_cause, "whys": [],
                          "on": None, "by": ""} if notes or category or root_cause else None)

        actions = []
        for k in range(1, MAX_ACTIONS + 1):
            col = {part: f"action_{k}_{part}" for part in _ACTION_PARTS}
            if not any(row.get(c) for c in col.values()):
                continue
            what = row.text(col["what"], "corrective action", required=True, max_len=LONG_TEXT)
            done_on = row.day(col["done_on"], today)
            a_status = _word(row.get(col["status"])) or ("done" if done_on else "open")
            if a_status not in ACTION_STATUSES:
                row.problem(col["status"], f"one of {', '.join(ACTION_STATUSES)}.")
                a_status = "open"
            if done_on and a_status != "done":
                row.problem(col["done_on"], "goes with status done.")
            due = row.day(col["due"], "9999-12-31")
            ended_on = done_on if a_status == "done" else closed_on if a_status == "dropped" else None
            actions.append({"id": new_id(), "what": what, "owner": row.text(col["owner"], "owner's name"),
                            "due": due, "status": a_status, "done_on": done_on if a_status == "done" else None,
                            "ended": {"on": ended_on, "by": "", "status": a_status} if a_status != "open" else None})

        verification = None
        result = _word(row.get("verification_result"))
        verified_on = row.day("verified_on", today)
        if result:
            if result not in VERIFICATION_RESULTS:
                row.problem("verification_result", f"one of {', '.join(VERIFICATION_RESULTS)}, or blank.")
            elif not verified_on:
                row.problem("verified_on", "the date it was checked goes with a verification result.")
            else:
                verification = {"result": result, "notes": "", "verified_on": verified_on, "on": verified_on,
                                "by": ""}
        elif verified_on:
            row.problem("verification_result", "a verified_on date needs its result (worked, not_worked or "
                                               "unclear).")

        if row.errors:
            errors.extend(row.errors)
            if len(errors) >= MAX_ERRORS:
                break
            continue
        out.append({"row": n, "position_id": pid, "mode_ref": mode_ref, "item_id": item_id, "title": title,
                    "description": row.text("description", "description"), "occurred_on": occurred,
                    "reported_on": reported, "found_by": row.text("found_by", "name of who found it"),
                    "consequence": consequence, "reference": reference, "status": status,
                    "investigation": investigation, "actions": actions, "verification": verification,
                    "to_look_at": look in ("yes", "true"),
                    "ended": {"on": closed_on, "by": closed_by, "note": note} if status in _ENDED else None})
    if errors:
        more = " (the first ones; fix these and check again)" if len(errors) >= MAX_ERRORS else ""
        raise Invalid(f"Nothing was imported{more}. " + " ".join(errors[:MAX_ERRORS]))
    return out, skipped


@log_facts.logged("import", log_facts.sheet("failure_reports"))
def run(m, rows: list[dict], dry_run: bool = True, by: str = "") -> dict:
    """Check the sheet, then (dry_run false) bring every report in: all or nothing."""
    parsed, skipped = _check(m, rows)
    m._quota("FailureReport", MAX_REPORTS, adding=len(parsed), what="failure reports")
    counts = {s: 0 for s in REPORT_STATUSES}
    for r in parsed:
        counts[r["status"]] += 1
    report = {"sheet": SHEET, "dry_run": dry_run, "rows": len(parsed) + len(skipped), "reports": len(parsed),
              "by_status": {k: v for k, v in counts.items() if v}, "skipped": skipped}
    if dry_run or not parsed:
        return report
    who = str(by or m.actor or "")
    imported = []
    with m.s.exclusive():
        m._memo.clear()
        # The next FR numbers, in the order they occurred.
        for r in sorted(parsed, key=lambda x: (x["occurred_on"], x["row"])):
            pid = r["position_id"]
            snapshot = m._report_item_snapshot(r["item_id"] or m._item_fitted_on(pid, r["occurred_on"]))
            rid = new_id()
            payload = {
                "id": rid, "number": m._next_report_number(), "position_id": pid, **snapshot,
                "title": r["title"], "description": r["description"], "occurred_on": r["occurred_on"],
                "reported_on": r["reported_on"], "found_by": r["found_by"], "consequence": r["consequence"],
                "failure_mode_id": m._mode_id(pid, r["mode_ref"]), "reference": r["reference"],
                "status": r["status"], "investigation": r["investigation"], "actions": r["actions"],
                "verification": r["verification"], "ended": r["ended"],
                "at": _utc_now(), "on": m.today(), "by": who,
            }
            m._emit("failure_report.imported", payload)
            if r["to_look_at"]:
                m._emit("failure_report.to_look_at", {"id": rid})
            imported.append({"row": r["row"], "id": rid, "label": f"FR-{payload['number']}"})
    return report | {"imported": sorted(imported, key=lambda x: x["row"])}


def export_rows(m, report_ids: list[str]) -> list[dict]:
    """The reports as rows of the failure_reports sheet (the columns above), in the
    order given: edit them and send them back, or bring them into another workspace."""
    _, _, reg = _positions(m)
    out = []
    for rid in report_ids:
        r = m.s.node(m.org, rid, "FailureReport")
        if r is None:
            continue
        pid = r["position_id"]
        if pid in reg.positions:
            path = hierarchy.SEP.join(reg.path(pid))
        else:
            path = pid
        fm = r.get("failure_mode_id") and m.s.node(m.org, r["failure_mode_id"], "FailureMode")
        inv = r.get("investigation") or {}
        ver = r.get("verification") or {}
        ended = r.get("closed") or r.get("rejected") or r.get("no_fault_found") or {}
        row = {c: "" for c in COLUMNS}
        row.update({
            "position": path, "title": r.get("title") or "", "occurred_on": r.get("occurred_on") or "",
            "reported_on": r.get("filed_on") or "", "description": r.get("description") or "",
            "found_by": r.get("found_by") or "", "consequence": r.get("consequence") or "",
            "failure_mode": fm["text"] if fm else "", "item_serial": r.get("item_serial") or "",
            "reference": r.get("reference") or "", "status": r["status"],
            "root_cause_category": inv.get("root_cause_category") or "", "root_cause": inv.get("root_cause") or "",
            "investigation_notes": inv.get("notes") or "",
            "verification_result": ver.get("result") or "", "verified_on": ver.get("verified_on") or "",
            "closed_on": (ended.get("on") or "") if r["status"] in _ENDED else "",
            "closed_by": (ended.get("by") or "") if r["status"] in _ENDED else "",
            "note": (ended.get("note") or "") if r["status"] in _ENDED else "",
            "to_look_at": "yes" if r.get("to_look_at") else "", "id": r["id"],
        })
        for k, a in enumerate((r.get("actions") or [])[:MAX_ACTIONS], start=1):
            row.update({f"action_{k}_what": a.get("what") or "", f"action_{k}_owner": a.get("owner") or "",
                        f"action_{k}_due": a.get("due") or "", f"action_{k}_status": a.get("status") or "",
                        f"action_{k}_done_on": a.get("done_on") or ""})
        out.append(row)
    return out

