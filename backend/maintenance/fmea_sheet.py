"""A position's FME(C)A as an Excel workbook (``GET /api/maintenance/positions/{id}/fmea.xlsx``).

One sheet, "FMECA", one row per failure mode (a second row per further task,
as the RCM tab's CSV export writes them; a combination of tasks one row per
member, in its order), the header frozen. The columns are
the RCM export's with the FME(C)A fields after Consequence, named as the
worksheet import's synonyms, so the file imports again adding nothing. A mode
directly under a function (no functional failure yet) has a blank Functional
failure cell; a mode under none has blank function cells too.

Notes and rationale: a function's (Function notes) and a functional
failure's (Functional failure notes) on its first row; a performance
standard's (Standard notes) on its own row; a failure mode's (Failure mode
notes) on its row, which also hold its decision's rationale (one place since
Nov 2026). The import reads each back. On found: what's done when an
on-condition or failure-finding check finds it. Next one counts from: what a
task's next one counts from, when it's the plan's dates (blank: the day it was
done). A function's notes hold the
working behind its standard, so the Standard working column stays blank (it
is kept so older files and this one line up). The last columns say how each task is
done (backend.services.task_needs): labour, trade, tools, spares, consumables, permits,
downtime and its cost each time; then the measuring point a check reads, with its alarm limits, and the
P-F interval and time to act its interval was worked out from; then the cost worked out for a task with
none typed, and what that leaves out (an import reads neither).
"""

from __future__ import annotations

import io
import re

from backend.maintenance import decision_timing, fmea, plan_dates, rcm_decisions
from backend.services import task_needs
from backend.services.excel import text_cells

HEADER = [
    "Position", "Function", "Function notes", "Performance standard", "Standard notes", "Standard working",
    "Functional failure", "Functional failure notes", "Caused by (below)",
    "Failure mode", "Effects", "Consequence",
    "Cause", "Local effect", "Next higher effect", "Detection method", "Severity", "Occurrence", "Detection", "RPN",
    "Action priority", "Recommended action", "Action owner", "Action due", "Action status", "Failure rate",
    "Time unit", "Rate source", "Mode ratio", "Loss probability", "Operating time", "Mode criticality",
    "Severity class",
    "Decision", "Run-to-failure basis", "Task", "Interval", "Interval unit", "On found", "Next one counts from",
    "Evidence check", "Failure mode notes", "Evidence", "What the evidence shows", *task_needs.COLUMNS,
    *task_needs.CHECK_COLUMNS, *task_needs.COST_COLUMNS,
]
SHEET = "FMECA"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# The timing in words: a pattern, a second limit or a season doesn't fit an interval and its unit. The import
# reads those two and leaves this column alone.
HEADER.insert(HEADER.index("Interval"), "How often")

_OUTCOME = {o["id"]: o["label"] for o in rcm_decisions.OUTCOME_OPTIONS}
_EVIDENCE = {"supported": "Supported", "contradicted": "Contradicted", "inconclusive": "Inconclusive",
             "stale": "Stale link", "partly": "Partly evidenced",
             "shorter_than_evidence": "Shorter than its evidence", "longer_than_evidence": "Longer than its evidence"}
# Linked, not checked: what's linked says which ("Report linked", "Notes linked": a function's notes and rationale).
_LINKED = {"report": "Report linked", "working": "Notes linked", "history": "History linked",
           "point": "Readings linked", "failure_report": "Failure report linked"}
_AP = fmea.AP_LABELS
_ACTION_STATUS = {x["id"]: x["label"] for x in fmea.ACTION_STATUS_OPTIONS}
_FILENAME_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


def _caused_by(fail: dict) -> str:
    return "; ".join(f"{(c.get('position') or {}).get('name') or ''} › {c['text']}"
                     for c in fail.get("causes") or [] if c.get("inside") is not False)


def _standard_cell(fn: dict, fail: dict | None) -> str:
    if fn.get("standards"):
        return ((fail or {}).get("standard") or {}).get("text") or ""
    return fn.get("standard") or ""


def _rate(m: dict):
    """The failure rate the mode's Cm uses: typed, else the position's (rate_from)."""
    if m.get("failure_rate") is not None:
        return m["failure_rate"]
    return (m.get("rate_from") or {}).get("value")


def _rate_source(m: dict) -> str:
    """Where that rate came from: as typed ("entered"…), else the position's ("parts count")."""
    src = (m.get("rate_from") or {}).get("source")
    if m.get("failure_rate") is None and src:
        return src
    return m.get("rate_source") or ""


def _scores(m: dict) -> list:
    return [
        m.get("cause") or "", m.get("effect_local") or "", m.get("effect_next") or "",
        m.get("detection_method") or "", m.get("severity"), m.get("occurrence"), m.get("detection"), m.get("rpn"),
        _AP.get(m.get("ap") or "", ""), m.get("action") or "", m.get("action_owner") or "", m.get("action_due") or "",
        # An action nobody has given a status is still to do: open, as the tab counts it.
        _ACTION_STATUS.get(m.get("action_status") or ("open" if m.get("action") else ""), ""),
        _rate(m), m.get("time_unit") or "",
        _rate_source(m), m.get("mode_ratio"), m.get("loss_probability"), m.get("operating_time"),
        # A product of four figures: 0.012, not the 0.012000000000000002 of floating point.
        m.get("cm") if m.get("cm") is None else float(f"{m['cm']:.6g}"), m.get("severity_class") or "",
    ]


def _interval_cells(x: dict, unit) -> list:
    """The How often, Interval and Interval unit cells: a task raised only by an event says
    so in words ("on event: 120 mm on POOL-RAIN"), its unit blank."""
    trigger = x.get("trigger") or {}
    said = decision_timing.words(x, unit)
    if trigger and not trigger.get("with_interval"):
        return [said, f"on event: {trigger.get('text', '')}", ""]
    return [said, x.get("interval") if x.get("interval") is not None else "", (unit or "") if x.get("interval") else ""]


def _task_cells(task: dict | None, holder: dict | None) -> list:
    """How a row's task is done, what it reads, what its interval was worked out from (``holder``: the
    decision, or its member), and its cost where that's worked out."""
    return [*task_needs.write(task), *task_needs.write_check(task, (holder or {}).get("check_from")), *task_needs.write_cost(task)]


# The columns that are the RCM's, left out for an account with the FME(C)A alone (fmea_read.py).
RCM_COLUMNS = frozenset((
    "Function notes", "Performance standard", "Standard notes", "Standard working", "Functional failure notes",
    "Caused by (below)", "Consequence", "Decision", "Run-to-failure basis", "Task", "How often",
    "Interval", "Interval unit", "On found", "Next one counts from", "Evidence check", "Failure mode notes", "Evidence",
    "What the evidence shows", *task_needs.COLUMNS, *task_needs.CHECK_COLUMNS, *task_needs.COST_COLUMNS,
))


def _counts_cell(decision: dict, task_id=...) -> str:
    """The Next one counts from cell of a decision's own task, or of the one named."""
    tasks = decision.get("tasks") or []
    task = (tasks or [None])[0] if task_id is ... else next((t for t in tasks if t.get("id") == task_id), None)
    return plan_dates.WORDS["plan"] if (task or {}).get("counts_from") == "plan" else ""


def rows(worksheet: dict) -> list[list]:
    """The header and one row per failure mode of a resolved RCM read
    (rcm_graph.resolve over Maintenance.rcm_worksheet); of the FME(C)A alone
    (fmea_read.fmea_only), without the RCM's columns."""
    out = _rows(worksheet)
    if not worksheet.get("fmea_only"):
        return out
    kept = [i for i, h in enumerate(HEADER) if h not in RCM_COLUMNS]
    return [[row[i] for i in kept] for row in out]


def _rows(worksheet: dict) -> list[list]:
    out = [list(HEADER)]
    blank_scores = [""] * len(_scores({}))
    path: list[str] = []
    for p in worksheet.get("positions") or []:
        del path[p.get("depth") or 0:]
        path.append(p["name"])
        where = " › ".join(path)
        written: set = set()

        def first_row(fn) -> bool:
            if not fn or fn["id"] in written:
                return False
            written.add(fn["id"])
            return True

        def task_of(m: dict, task_id) -> dict | None:
            """A failure mode's task as the read lists it (how it's done goes in its row's last cells)."""
            return next((t for t in (m.get("decision") or {}).get("tasks") or [] if task_id and t.get("id") == task_id), None)

        def mode_row(fn, fail, m) -> list:
            first = first_row(fn)
            first_fail = first_row(fail)
            d = (m or {}).get("decision") or {}
            status = d.get("status")
            return [
                where, (fn or {}).get("text") or "", (first and (fn or {}).get("notes")) or "",
                _standard_cell(fn or {}, fail), "",
                "", (fail or {}).get("text") or "",
                (first_fail and (fail or {}).get("notes")) or "",
                _caused_by(fail or {}), (m or {}).get("text") or "", (m or {}).get("effects") or "",
                rcm_decisions.consequence_label(*rcm_decisions.mode_consequence(m)) if m else "",
                *(_scores(m) if m else blank_scores),
                _OUTCOME.get(d.get("outcome") or "", ""), d.get("rtf_basis") or "", d.get("task") or "",
                *_interval_cells(d, d.get("interval_unit")),
                ((d.get("outcomes") or [{}])[0].get("on_found") if d.get("outcomes") else d.get("on_found")) or "",
                _counts_cell(d),
                (_LINKED.get(d.get("evidence_kind"), "Linked") if status == "linked" else _EVIDENCE.get(status, status))
                if status and status != "unevidenced" else "",
                (m or {}).get("notes") or "",
                # What's linked to the decision and what it shows, as the RCM tab's columns say them.
                d.get("artifact_name") or "", d.get("summary") or d.get("reason") or "",
                *_task_cells(task_of(m or {}, d.get("task_id")), (d.get("outcomes") or [d])[0]),
            ]

        def task_row(fn, fail, m, t) -> list:
            return [
                where, (fn or {}).get("text") or "", "", _standard_cell(fn or {}, fail), "", "",
                (fail or {}).get("text") or "", "", _caused_by(fail or {}), m.get("text") or "", "", "", *blank_scores,
                _OUTCOME.get(t.get("outcome") or (m.get("decision") or {}).get("outcome") or "", ""), "",
                t.get("text") or t.get("name") or "", *_interval_cells(t, t.get("unit")), t.get("on_found") or "",
                _counts_cell(m.get("decision") or {}, t.get("id") or t.get("task_id")), "", "", "", "",
                *_task_cells(t if t.get("id") else task_of(m, t.get("task_id")), t),
            ]

        def mode_rows(fn, fail, m) -> None:
            out.append(mode_row(fn, fail, m))
            d = m.get("decision") or {}
            members = d.get("outcomes") or []
            # A combination of tasks: a row per further member, in its order (a redesign
            # with no task too), so the import builds the same combination; then any
            # task outside the decision.
            for o in members[1:]:
                out.append(task_row(fn, fail, m, {"outcome": o["outcome"], "text": o.get("task") or "",
                                                  "interval": o.get("interval"), "unit": o.get("interval_unit"),
                                                  "on_found": o.get("on_found"), "task_id": o.get("task_id"),
                                                  "check_from": o.get("check_from"),
                                                  **{k: o[k] for k in decision_timing.FIELDS if o.get(k)}}))
            in_members = {o.get("task_id") for o in members}
            for t in (d.get("tasks") or [])[1:]:
                if t.get("id") not in in_members:
                    out.append(task_row(fn, fail, m, t))

        for m in p.get("unassigned") or []:
            mode_rows(None, None, m)
        for fn in p.get("functions") or []:
            if fn.get("standards"):
                first = first_row(fn)
                for i, st in enumerate(fn["standards"]):
                    out.append([where, fn.get("text") or "", (first and i == 0 and fn.get("notes")) or "",
                                st.get("text") or "", st.get("notes") or "",
                                "", "", "", "", "", "", "",
                                *blank_scores])
            for m in fn.get("modes") or []:  # directly under the function: no functional failure yet
                mode_rows(fn, None, m)
            if not fn.get("failures") and not fn.get("modes") and not fn.get("standards"):
                out.append(mode_row(fn, None, None))
            for fail in fn.get("failures") or []:
                if not fail.get("modes"):
                    out.append(mode_row(fn, fail, None))
                for m in fail.get("modes") or []:
                    mode_rows(fn, fail, m)
    return [row + [""] * (len(HEADER) - len(row)) for row in out]


def workbook(worksheet: dict) -> bytes:
    """The rows as an .xlsx: one sheet, the header row frozen and bold."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = SHEET
    for row in rows(worksheet):
        ws.append(row)
    text_cells(ws)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def filename(name) -> str:
    """"Conveyor C-2 FMECA.xlsx": the position's name without characters a file name can't have."""
    safe = " ".join(_FILENAME_BAD.sub(" ", str(name or "Position")).split()).strip()
    return f"{safe[:80] or 'Position'} FMECA.xlsx"
