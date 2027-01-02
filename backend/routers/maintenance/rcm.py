"""A position's RCM: functions, functional failures, performance standards, failure
modes with their decisions and tasks, and the RCM sheet import.
"""

from __future__ import annotations

from fastapi import Body, Depends, File, Form, UploadFile
from fastapi.responses import JSONResponse, Response

from backend.auth import get_current_user
from backend.db import get_session
from backend.maintenance import decision_timing
from backend.maintenance.service import Invalid, Maintenance, NotFound
from backend.services import access as access_service
from backend.services.access import AccessCtx, get_access
from backend.errors import client_message
from backend.routers.maintenance._base import (
    maintenance, maintenance_write, remove_function, router, tree_maintenance, tree_maintenance_write, _run,
)


# ---- a position's RCM: functions, functional failures, decisions ------------------------

def _rcm_read(session, ctx: AccessCtx, fn, *args, m: Maintenance | None = None) -> JSONResponse:
    """A read of the RCM with the evidence checked as the reader sees it (with ``m``, each failure
    mode's failure rate and where it came from: rcm_graph.with_rate). An account without the rest
    of Maintenance reads the FME(C)A alone (fmea_read.py)."""
    from backend.maintenance import fmea_read, rcm_graph

    def go():
        out = fn(*args)
        if m is not None and not m.cmms:
            return fmea_read.fmea_only(out)
        if "positions" in out:
            return rcm_graph.resolve(session, out, ctx.read_owners, ctx.hidden, m=m)
        return rcm_graph.mode_status(session, out, ctx.read_owners, ctx.hidden, m=m)
    return _run(go)


@router.get("/rcm")
def workspace_rcm(within: str | None = None, rollup_only: bool = False, session=Depends(get_session),
                  ctx: AccessCtx = Depends(get_access), m: Maintenance = Depends(tree_maintenance)) -> JSONResponse:
    """Every position's RCM (those with any), for the asset tree's RCM tab, with each
    decision's evidence check as the reader sees it. within: one asset's alone (a
    position, or a place: everything the Explorer opened on it shows). rollup_only:
    the whole rollup alone, {rollup} (Home's counts), the same numbers without every
    position's worksheet."""
    if rollup_only and not m.cmms:  # counts of decisions: the rest of Maintenance's
        return JSONResponse(status_code=404, content={"detail": "Not found."})
    if rollup_only:
        return _run(lambda: {"rollup": rcm_rollup(session, ctx, m, within or None)})
    return _rcm_read(session, ctx, m.rcm_all, within or None, m=m)


def rcm_rollup(session, ctx: AccessCtx, m: Maintenance, within: str | None = None, rcm=None) -> dict:
    """The whole RCM rollup alone (Home's counts, also its summary): every decision's
    evidence check, without every position's worksheet. rcm: m.rcm_all(within) when
    the caller has already read it."""
    from backend.maintenance import rcm_graph

    rcm = rcm if rcm is not None else m.rcm_all(within, shared=True)  # resolve only reads it
    return rcm_graph.resolve(session, rcm, ctx.read_owners, ctx.hidden, m=m, rates=False)["rollup"]


@router.get("/positions/{position_id}/rcm")
def position_rcm(position_id: str, scope: str = "below", session=Depends(get_session),
                 ctx: AccessCtx = Depends(get_access), m: Maintenance = Depends(tree_maintenance)) -> JSONResponse:
    """The position's RCM from the graph (scope below: it and everything inside it; this: it alone):
    functions › functional failures › failure modes, each mode's decision, task and evidence check."""
    return _rcm_read(session, ctx, m.rcm_worksheet, position_id, scope, m=m)


@router.get("/positions/{position_id}/fmea.xlsx")
def position_fmea_xlsx(position_id: str, scope: str = "below", session=Depends(get_session),
                       ctx: AccessCtx = Depends(get_access), m: Maintenance = Depends(tree_maintenance)) -> Response:
    """The position's FME(C)A as an Excel workbook (scope below: it and everything inside it; this:
    it alone): one row per failure mode with its scores, action priority and criticality, the
    columns named as the worksheet import reads them, so the file imports again."""
    from urllib.parse import quote

    from backend.maintenance import fmea_read, fmea_sheet, rcm_graph

    try:
        sheet = m.rcm_worksheet(position_id, scope)
        sheet = rcm_graph.resolve(session, sheet, ctx.read_owners, ctx.hidden, m=m) if m.cmms \
            else fmea_read.fmea_only(sheet)
    except NotFound:
        return JSONResponse(status_code=404, content={"detail": "Not found."})
    except Invalid as err:
        return JSONResponse(status_code=422, content={"detail": client_message(err)})
    name = fmea_sheet.filename(sheet["position"]["name"])
    ascii_name = name.encode("ascii", "ignore").decode() or "FMECA.xlsx"
    return Response(content=fmea_sheet.workbook(sheet), media_type=fmea_sheet.XLSX, headers={
        "Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}",
        "Cache-Control": "no-store",
    })


@router.post("/positions/{position_id}/functions")
def add_function(position_id: str, body: dict = Body(...),
                 m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """A function with its performance standard and its notes and rationale (which hold
    the working behind the standard; standard_basis, deprecated, is added to them)."""
    from backend.maintenance.fmea_read import answer, words_only

    return _run(lambda: answer(m, m.add_function(
        position_id, words_only(m, body).get("text"), body.get("standard", ""),
        standard_basis=body.get("standard_basis", ""), notes=body.get("notes"))))


@router.get("/functions/{function_id}")
def get_function(function_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """One function in full: its notes and rationale (with the working behind its standard) and documents."""
    return _run(m.function, function_id)


@router.patch("/functions/{function_id}")
def update_function(function_id: str, body: dict = Body(...),
                    m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """text, standard or notes (its rationale and the working behind the standard; standard_basis,
    deprecated, is added to them); "" clears one."""
    from backend.maintenance.fmea_read import answer, words_only

    return _run(lambda: answer(m, m.update_function(
        function_id, words_only(m, body).get("text"), body.get("standard"), body.get("standard_basis"),
        notes=body.get("notes"))))


@router.delete("/functions/{function_id}")
def delete_function(function_id: str, cascade: bool = False, dry_run: bool = False,
                    m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Delete a function and its functional failures (their failure modes stay, unassigned)
    and the documents on it. cascade: everything under it goes too (POST /rcm/{id}/restore
    undoes it); dry_run: only count what that would take."""
    from backend.maintenance.fmea_read import check_delete

    def go():
        check_delete(m, "function", function_id)
        return remove_function(m, function_id, cascade, dry_run)
    return _run(go)


@router.post("/rcm/{root_id}/restore")
def restore_rcm(root_id: str, m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Undo the latest delete with cascade of a function, performance standard, functional failure
    or failure mode (root_id: the one deleted): everything it took comes back."""
    from backend.maintenance.fmea_read import check_restore

    def go():
        check_restore(m, root_id)
        return m.restore_rcm(root_id)
    return _run(go)


@router.post("/functions/{function_id}/failures")
def add_functional_failure(function_id: str, body: dict = Body(...),
                           m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """standard_id: the function's standard it breaches (left out: the whole function);
    notes: its rationale."""
    return _run(m.add_functional_failure, function_id, body.get("text"), body.get("standard_id"),
                notes=body.get("notes"))


@router.patch("/functional-failures/{ff_id}")
def update_functional_failure(ff_id: str, body: dict = Body(...),
                              m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """text, standard_id (null: the whole function) and/or notes ("" clears them)."""
    return _run(m.update_functional_failure, ff_id, body.get("text"),
                body["standard_id"] if "standard_id" in body else ..., notes=body.get("notes"))


# ---- a function's performance standards, as a list -----------------------------------------

_STANDARD_KEYS = ("text", "parameter", "comparator", "value", "unit", "when", "source", "notes")


@router.post("/functions/{function_id}/standards")
def add_standard(function_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """One performance standard: text (one parameter, one limit), and optionally parameter, comparator,
    value, unit, when, source. The function's old single text becomes the list's first item."""
    return _run(m.add_standard, function_id, **{k: body.get(k) for k in _STANDARD_KEYS})


@router.patch("/standards/{standard_id}")
def update_standard(standard_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.update_standard, standard_id, **{k: body[k] for k in _STANDARD_KEYS if k in body})


@router.delete("/standards/{standard_id}")
def remove_standard(standard_id: str, cascade: bool = False, dry_run: bool = False,
                    m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """cascade: the functional failures breaching it go too, with their modes and tasks."""
    return _run(m.remove_standard, standard_id, cascade, dry_run)


@router.put("/functions/{function_id}/standards/order")
def reorder_standards(function_id: str, body: dict = Body(...),
                      m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """standard_ids: every one of the function's standards, in the order wanted."""
    return _run(m.reorder_standards, function_id, body.get("standard_ids"))


@router.post("/standards/{standard_id}/move")
def move_standard(standard_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """To another function (function_id), on the same position or another, alone: the functional
    failures that breached it stay with their function, under no performance standard. functional_failure_ids:
    failures of the new function that breach it from now on."""
    return _run(m.move_standard, standard_id, body.get("function_id"), body.get("functional_failure_ids"))


@router.post("/functions/{function_id}/standards/split")
def split_standard(function_id: str, body: dict | None = Body(None),
                   m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """The function's single performance standard text as a list: proposed (dry_run true, the default, or no
    standards given), or written from standards [{text, when?, source?}] with dry_run false."""
    body = body or {}
    return _run(m.split_standard, function_id, body.get("standards"), bool(body.get("dry_run", True)))


@router.delete("/functional-failures/{ff_id}")
def remove_functional_failure(ff_id: str, cascade: bool = False, dry_run: bool = False,
                              m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """cascade: its failure modes and their tasks go too."""
    return _run(m.remove_functional_failure, ff_id, cascade, dry_run)


@router.post("/functional-failures/{ff_id}/causes")
def link_functional_failure_cause(ff_id: str, body: dict = Body(...),
                                  m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """It results from cause_id, a functional failure on a position inside its own; returns
    the functional failure with its causes and effects."""
    return _run(m.link_cause, ff_id, body.get("cause_id"))


@router.delete("/functional-failures/{ff_id}/causes/{cause_id}")
def unlink_functional_failure_cause(ff_id: str, cause_id: str,
                                    m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.unlink_cause, ff_id, cause_id)


@router.post("/failure-modes/{mode_id}/assign")
def assign_failure_mode(mode_id: str, body: dict = Body(...),
                        m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Under one of its position's functional failures (functional_failure_id), directly under one of its
    functions (function_id, no functional failure between), or none (both null)."""
    return _run(m.assign_failure_mode, mode_id, body.get("functional_failure_id"), body.get("function_id"))


@router.put("/failure-modes/{mode_id}/decision")
def decide_failure_mode(mode_id: str, body: dict = Body(...), session=Depends(get_session),
                        ctx: AccessCtx = Depends(get_access),
                        m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """The mode's two answers (hidden: true when the failure can't be seen in normal operation; consequence:
    safety, environmental, operational or non_operational, "hidden" a deprecated alias for hidden true) and its
    decision ({outcome, rtf_basis, task, interval, interval_unit, on_found, evidence}; null clears it), checked by
    the RCM decision rules and diagram; the evidence must be one the writer can open.
    A combination of tasks: decision.outcomes [{outcome, task, interval, interval_unit, task_id, evidence,
    on_found}, ...] in place of outcome, task and interval, each scheduled member with a task of its own and
    checked against its own evidence, else the decision's.
    The rest of its timing goes in the decision too (or in each member): rule (a calendar pattern, as a task's:
    {kind: yearly, month: 9, weekday: Monday, nth: 1}), also_interval and also_unit (whichever comes first), season,
    excluding, start (the date it first falls due), point_id (the counter it goes by) and trigger. Left out, each is
    kept as the task has it; null clears it. A field the decision doesn't take is refused.
    package_fit in the answer: a task whose package doesn't visit it as it's now wanted, with fixes for /settle.
    on_found: what's done when an on-condition or failure-finding check finds it ("" clears it; left out, it is
    kept while the kind of task stays). decision.notes is deprecated: it is added to the failure mode's notes
    and rationale (PATCH the failure mode's notes instead); reads return the mode's notes there."""
    from backend.maintenance import rcm_graph

    def go():
        extra = sorted(set(body) - {"hidden", "consequence", "decision", "task_id"})
        if extra:
            raise Invalid(f"This takes hidden, consequence, decision and task_id, not {', '.join(extra)}: a task's "
                          "timing goes inside decision.")
        if "decision" in body and body["decision"]:
            old = m.rcm_mode(mode_id).get("decision")
            access_service.check_references(session, ctx, rcm_graph.evidence_refs(body["decision"]),
                                            keep=rcm_graph.evidence_refs(old))
        out = m.decide_failure_mode(mode_id, body["consequence"] if "consequence" in body else ...,
                                    body["decision"] if "decision" in body else ..., task_id=body.get("task_id"),
                                    hidden=body["hidden"] if "hidden" in body else ...)
        return m.with_package_fit(out, *(t["id"] for t in m._mode_tasks(mode_id))) if body.get("decision") else out
    try:
        return _rcm_read(session, ctx, go, m=m)
    except access_service.UnreadableReference as exc:
        return JSONResponse(status_code=exc.status, content={"detail": client_message(exc), "code": "unreadable_reference"})


# ---- a failure mode's tasks: several may serve one mode, one may serve several ---------

@router.get("/failure-modes/{mode_id}/tasks")
def failure_mode_tasks(mode_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The mode's live tasks (its decision's own first) and the tasks on its position, or on
    positions above it, that could serve it too (available)."""
    return _run(m.mode_tasks, mode_id)


@router.post("/failure-modes/{mode_id}/tasks")
def add_failure_mode_task(mode_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Another task for the failure mode: name, interval, unit (default months), outcome (default: the
    decision's, when it schedules work), instructions, start (the date it first falls due; default one
    interval from today), counts_from (what the next one counts from: done, the day it was done, or plan,
    the plan's dates), and the rest of a task's timing: rule (the interval may then be left out),
    also_interval, also_unit, season, excluding, point_id, trigger. Another field is refused."""
    def go():
        timing = decision_timing.of_request(body, ("name", "interval", "unit", "outcome", "instructions", "counts_from"))
        return m.add_mode_task(mode_id, body.get("name"), body.get("interval"), body.get("unit") or "months",
                               body.get("outcome"), body.get("instructions", ""),
                               counts_from=body.get("counts_from"), **timing)
    return _run(go)


@router.post("/tasks/{task_id}/failure-modes/{mode_id}")
def link_task_failure_mode(task_id: str, mode_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """The task also prevents that failure mode (on its position, or on a position inside it)."""
    return _run(m.link_task, task_id, mode_id)


@router.delete("/tasks/{task_id}/failure-modes/{mode_id}")
def unlink_task_failure_mode(task_id: str, mode_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Take that one failure mode off the task (its other links stay)."""
    return _run(m.unlink_task, task_id, mode_id)


@router.put("/failure-modes/{mode_id}/response/{kind}")
def set_mode_response(mode_id: str, kind: str, body: dict = Body(default={}),
                      m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A failure mode's response: kind failure ("If it fails anyway", its corrective response) or found
    ("If an inspection finds it", its follow-on). {name?, labour? [{trade, people, hours}], cost? (each
    time; null: from its LSA), spares? [{name, qty, part_id?}]}; what's left out is kept. It's a task
    raised by that event (trigger {kind, failure_mode_id}): also over MCP and the CLI as maintenance
    tasks.create / tasks.update with that trigger."""
    return _run(m.set_mode_response, mode_id, kind, body.get("name"),
                body["labour"] if "labour" in body else ..., body["cost"] if "cost" in body else ...,
                body["spares"] if "spares" in body else ...)


@router.delete("/failure-modes/{mode_id}/response/{kind}")
def clear_mode_response(mode_id: str, kind: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """No response of that kind any more (its task is retired, kept in the history)."""
    return _run(m.clear_mode_response, mode_id, kind)


@router.get("/failure-modes/{mode_id}/costs")
def failure_mode_costs(mode_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """What one failure of the mode costs: its own figures, its class's, and those in force (each the
    mode's own, else its class's: failure_costs.py)."""
    return _run(m.mode_costs, mode_id)


@router.delete("/failure-modes/{mode_id}")
def retire_failure_mode(mode_id: str, cascade: bool = False, dry_run: bool = False,
                        m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Delete it from the position's RCM, with its task (failures recorded against it keep it).
    cascade: recorded so POST /rcm/{id}/restore brings it back with its tasks and their links."""
    from backend.maintenance.fmea_read import check_delete

    def go():
        check_delete(m, "failure_mode", mode_id)
        return m.retire_failure_mode(mode_id, cascade, dry_run)
    return _run(go)


@router.post("/failure-modes/{mode_id}/move")
def move_failure_mode(mode_id: str, body: dict = Body(...),
                      m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """To another position (position_id), with its decision and tasks, under one of that
    position's functional failures (functional_failure_id), directly under one of its functions
    (function_id) or none. measurement: what its tasks by use count there when what they count
    now doesn't fit (409 needs_choice asks)."""
    return _run(m.move_failure_mode, mode_id, body.get("position_id"), body.get("functional_failure_id"),
                body.get("function_id"), body.get("measurement"))


@router.post("/functions/{function_id}/move")
def move_function(function_id: str, body: dict = Body(...),
                  m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """To another position (position_id), with its functional failures, their failure
    modes and those modes' tasks. measurement: as for a failure mode's move."""
    return _run(m.move_function, function_id, body.get("position_id"), body.get("measurement"))


@router.post("/functional-failures/{ff_id}/move")
def move_functional_failure(ff_id: str, body: dict = Body(...),
                            m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Under another function (function_id), on the same position or another, with its failure
    modes and their tasks; standard_id: one of that function's standards it breaches there.
    measurement: as for a failure mode's move."""
    return _run(m.move_functional_failure, ff_id, body.get("function_id"), body.get("standard_id"),
                body.get("measurement"))


@router.put("/rcm/order")
def reorder_rcm(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """ids: the children of parent_id (a position's functions, a function's functional failures or a
    functional failure's failure modes) in the order wanted, every live one named once."""
    return _run(m.reorder_rcm, body.get("parent_id"), body.get("ids"))


@router.post("/rcm/apply")
def rcm_apply(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """The RCM tab's drag and drop: operations [{do, args}] (the maintenance apply shape, arranging
    actions only: assign, move, move_function, move_functional_failure, update_functional_failure,
    reorder, reorder_standards, move_standard, tasks link / unlink / move) run as one batch. Every operation is
    first checked on a throwaway copy of the workspace: with any refusal nothing is written (422,
    detail says which operation and why). The answer is maintenance apply's: each operation's
    result, counts and undo (the operations that put everything back, newest first; send them here
    as a batch). dry_run true checks only."""
    from backend.maintenance import apply as apply_mod
    from backend.maintenance.approvals import gate
    from backend.maintenance.plan_drafts import Trial
    from backend.maintenance.store import scratch_copy

    try:
        ops = apply_mod.parse_arranging(body.get("operations"))
    except apply_mod.BatchRefused as err:
        return JSONResponse(status_code=422, content={"detail": client_message(err)})

    def call(area, action, args):
        return apply_mod.arrange(apply_mod.ACTIVE_M.get(), f"{area}.{action}", args)

    copy = Maintenance(scratch_copy(m.s, m.org), m.org, m.actor, time_zone=m.time_zone)
    rehearsal = apply_mod.run_pass(ops, call, copy, "stop", dry=True)
    if rehearsal["failed"]:
        out = apply_mod.summarise(ops, rehearsal, True, 0)
        if rehearsal["failed"].get("needs_choice"):
            # Not a refusal: say what its tasks count there (that operation's measurement) and send it again.
            out["detail"] = rehearsal["failed"]["error"].split(": ", 1)[-1]
            out["needs_choice"] = {**rehearsal["failed"]["needs_choice"], "op_index": rehearsal["failed"]["index"]}
            return JSONResponse(status_code=409, content=out)
        out["detail"] = f"Nothing was changed: {rehearsal['failed']['error']}"
        return JSONResponse(status_code=422, content=out)
    if body.get("dry_run"):
        return JSONResponse(content=apply_mod.summarise(ops, rehearsal, True, copy.s.event_count(m.org)))

    def write(approval):
        before = m.s.event_count(m.org)
        real = apply_mod.run_pass(ops, call, m, "stop", dry=False)
        return real, m.s.event_count(m.org) - before

    # Written, unless an approval rule holds what the dry pass did (approvals/gate.py).
    real, events = gate.decide(m, Trial(m, copy, ops, rehearsal), [{"do": "app.rcm_apply", "args": {"body": body}}], write)()
    out = apply_mod.summarise(ops, real, False, events)
    if real["failed"]:
        out["detail"] = (f"Stopped at {real['failed']['error']} The operations before it were applied (undo lists "
                         "their reverse); the rest were skipped.")
    return JSONResponse(content=out)


@router.post("/failure-modes/{mode_id}/merge")
def merge_failure_mode(mode_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Fold this mode into another on the same position (into_id)."""
    return _run(m.merge_failure_mode, mode_id, body.get("into_id"))


def _rcm_sheet(m: Maintenance, ctx: AccessCtx, position_id: str, file: UploadFile, sheet, header_row, options,
               dry_run: bool) -> JSONResponse:
    """Read the uploaded worksheet and add it to the position's RCM (or, with
    dry_run, say what it would add)."""
    import json

    from backend.maintenance import rcm_sheet
    from backend.routers import excel as excel_router

    try:
        opts = json.loads(options) if options else None
    except ValueError:
        return JSONResponse(status_code=422, content={"detail": "The import options aren't valid JSON."})
    if opts is not None and not isinstance(opts, dict):
        return JSONResponse(status_code=422, content={"detail": "The import options must be an object."})
    data = excel_router.read_upload(file)
    filename = file.filename or ""
    try:
        table = excel_router.guarded(ctx.uid, rcm_sheet.read_table, data, filename, sheet or None,
                                     excel_router.header_row_param(header_row))
    except Exception as exc:  # noqa: BLE001 - untrusted file: a 422 that says why, never a 500
        return excel_router.excel_error(exc, "rcm sheet", data, filename)
    if opts is None:
        opts = rcm_sheet.default_options(table)
    return _run(rcm_sheet.run, m, position_id, table, opts, dry_run)


@router.post("/positions/{position_id}/rcm/import/preview")
def preview_rcm_sheet(position_id: str, file: UploadFile = File(...), sheet: str | None = Form(None),
                      header_row: str | None = Form(None), options: str | None = Form(None),
                      ctx: AccessCtx = Depends(get_access), m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """What an FMEA / RCM worksheet (Excel or CSV, one row per failure mode) would add to the position's RCM:
    functions, functional failures, failure modes and tasks, what's there already and rows skipped. Nothing is
    written. ``options`` is JSON ``{mapping, consequence_map, outcome_map, extra_columns}``
    (:func:`backend.services.rcm_import.build_tree`; left out: the mapping guessed from the header)."""
    return _rcm_sheet(m, ctx, position_id, file, sheet, header_row, options, dry_run=True)


@router.post("/positions/{position_id}/rcm/import")
def import_rcm_sheet(position_id: str, file: UploadFile = File(...), sheet: str | None = Form(None),
                     header_row: str | None = Form(None), options: str | None = Form(None),
                     ctx: AccessCtx = Depends(get_access),
                     m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Add the worksheet to the position's RCM, as the preview says. Only adds: a function or functional failure
    with the same text is used as it is, a failure mode already on the position is left as it is, so the same
    sheet imported again adds nothing. With any row in error nothing is written (``ok`` false)."""
    return _rcm_sheet(m, ctx, position_id, file, sheet, header_row, options, dry_run=False)


@router.get("/rcm/evidence-candidates")
def rcm_evidence_candidates(position_id: str, mode_id: str | None = None, q: str = "", kind: str | None = None,
                            limit: int = 200, session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
                            m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """What a decision on a position (for a failure mode) could link as its evidence, best first: life
    models (this mode's, the position's, its class's), saved analyses on them, the failure history
    (the position's and its class's), condition readings and failure reports; q searches, kind
    (model, analysis, history, readings, failure_report, degradation_model) filters. Links nothing."""
    from backend.maintenance import rcm_evidence

    return _run(rcm_evidence.candidates, m, session, ctx.read_owners, ctx.hidden, position_id, mode_id, q, kind, limit)


@router.get("/rcm/options")
def rcm_options(user: dict = Depends(get_current_user)) -> dict:
    """The RCM decision vocabulary with its hints (consequences, outcomes and
    run-to-failure bases), for the decision dialog, and the FME(C)A vocabulary
    (fmea: the action priority table and bands, the choice lists, the scale
    hints) for the FME(C)A tab."""
    from backend.maintenance import fmea, rcm_decisions

    return {**rcm_decisions.options(), "fmea": fmea.options()}
