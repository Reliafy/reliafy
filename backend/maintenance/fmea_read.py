"""The FME(C)A alone, for an account with the asset tree but not the rest of Maintenance.

The FME(C)A and the RCM are one set of records (functions › functional failures › failure
modes) and one read. Scoring failure modes is open to every signed-in account (Derryn,
22 Dec 2026); decisions, tasks, performance standards, evidence and the working behind them
stay with those allowed all of Maintenance (access.py). So such an account's read is made here
from a list of what it may see (never by taking things away: a field added to the RCM read
later stays out until it's named here), and its deletes stop where they'd take something it
can't see or change.
"""

from __future__ import annotations

from backend.maintenance import fmea
from backend.maintenance.core.errors import Invalid

# A failure mode's words and its FME(C)A: the scored fields, with rpn, ap and cm.
MODE_KEYS = ("id", "text", "effects", *fmea.mode_fields({}))


def _mode(view: dict) -> dict:
    # decision and tasks are there, empty, for readers of the RCM's shape (the Excel sheet, the tab).
    return {**{k: view.get(k) for k in MODE_KEYS}, "decision": None, "tasks": []}


def _failure(ff: dict) -> dict:
    return {"id": ff["id"], "text": ff["text"], "standard": None, "notes": "", "causes": [], "effects": [],
            "modes": [_mode(m) for m in ff.get("modes") or []]}


def _function(fn: dict) -> dict:
    return {"id": fn["id"], "text": fn["text"], "standard": "", "standards": [], "notes": "", "documents": [],
            "failures": [_failure(ff) for ff in fn.get("failures") or []],
            "modes": [_mode(m) for m in fn.get("modes") or []]}


def fmea_only(worksheet: dict) -> dict:
    """``worksheet`` (Maintenance.rcm_worksheet or rcm_all) with its FME(C)A alone."""
    positions = []
    for p in worksheet["positions"]:
        functions = [_function(fn) for fn in p["functions"]]
        unassigned = [_mode(m) for m in p["unassigned"]]
        views = [m for fn in functions for ff in fn["failures"] for m in ff["modes"]] + \
            [m for fn in functions for m in fn["modes"]] + unassigned
        positions.append({"id": p["id"], "name": p["name"], "depth": p["depth"],
                          **({"description": p["description"]} if "description" in p else {}),
                          "functions": functions, "unassigned": unassigned, "fmea": fmea.position_summary(views)})
    kept = {k: worksheet[k] for k in ("position", "today", "scope", "truncated", "total_positions", "parents", "names")
            if k in worksheet}
    return {**kept, "positions": positions, "fmea_only": True}


def check_delete(m, kind: str, root_id) -> None:
    """Refuse a delete (or its count) by an account without the rest of Maintenance when it would
    take a decision, a task, a performance standard, a functional failure's links or a document
    with it: what this account can't see, it can't delete unknowingly."""
    if m.cmms:
        return
    plan = m._rcm_delete_plan(kind, root_id)
    taken = [what for what, n in (
        ("a maintenance decision", sum(1 for x in plan["failure_modes"]
                                       if (m.s.node(m.org, x) or {}).get("outcome"))),
        ("a maintenance task", len(plan["tasks"]) + len(plan["task_links"])),
        ("a performance standard", len(plan["standards"])),
        ("a document", len(plan["documents"]))) if n]
    if taken:
        raise Invalid(f"This can't be deleted from this account: it has {' and '.join(taken)} that would go with it. "
                      "Ask whoever looks after the maintenance plan.")


def check_restore(m, root_id) -> None:
    """The same for bringing one back: only what this account could have deleted."""
    if m.cmms:
        return
    d = m._latest_rcm_deletion(str(root_id or "")) or {}
    if d.get("tasks") or d.get("task_links") or d.get("standards") or d.get("documents"):
        raise Invalid("This can't be brought back from this account: maintenance work was deleted with it. "
                      "Ask whoever looks after the maintenance plan.")


def answer(m, out: dict) -> dict:
    """What a write gives back: as it is, or for such an account the row's FME(C)A alone."""
    if m.cmms:
        return out
    if "severity" in out:  # a scored failure mode, read back as the RCM shows it
        return _mode(out)
    return {k: out[k] for k in ("id", "text", "position_id") if k in out}


def words_only(m, body: dict) -> dict:
    """A function's body from such an account: its text alone. A performance standard or the notes
    behind one is refused, never dropped without a word."""
    if not m.cmms and any(body.get(k) for k in ("standard", "standard_basis", "notes")):
        raise Invalid("A function's performance standard and notes aren't part of this account's asset tree: "
                      "send its text alone.")
    return body
