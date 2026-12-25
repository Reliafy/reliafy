"""What is recorded on a work order: costs, its checklist and lines, closing it."""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse

from backend.maintenance import close_corrections
from backend.maintenance.service import Maintenance
from backend.routers.maintenance._base import maintenance, maintenance_write, router, _run, WORK_ORDERS


@router.post("/work-orders/{work_order_id}/costs", dependencies=WORK_ORDERS)
def add_cost(work_order_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.add_cost, work_order_id, body.get("description"), body.get("amount"))


@router.post("/work-orders/{work_order_id}/checklist/{index}", dependencies=WORK_ORDERS)
def check_item(work_order_id: str, index: int, body: dict = Body(default={}),
               m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Tick a checklist line, or untick it (done false). One that asks for more: value (pass or fail, a number,
    one of its choices) and an optional note; done false takes the answer back. on: the day it was answered
    (default today)."""
    return _run(m.check_item, work_order_id, index, bool(body.get("done", True)), body.get("value"), body.get("note"),
                body.get("on"))


@router.post("/work-entries/{entry_id}/remove", dependencies=WORK_ORDERS)
def remove_entry(entry_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.remove_entry, entry_id)


@router.post("/work-orders/{work_order_id}/cancel", dependencies=WORK_ORDERS)
def cancel_work_order(work_order_id: str, body: dict = Body(default={}),
                      m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.cancel_work_order, work_order_id, body.get("reason", ""))


@router.get("/work-orders/{work_order_id}", dependencies=WORK_ORDERS)
def get_work_order(work_order_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(m.work_order, work_order_id)


@router.post("/work-orders/{work_order_id}/close", dependencies=WORK_ORDERS)
def close_work_order(work_order_id: str, body: dict = Body(...),
                     m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.close_work_order, work_order_id, body.get("actions") or [], body.get("on"), body.get("notes", ""),
                body.get("readings") or [], body.get("not_done") or [], body.get("restarts"),
                count_from_done=body.get("count_from_done") or [], legal=body.get("legal") or [])


@router.post("/work-orders/{work_order_id}/legal", dependencies=WORK_ORDERS)
def add_legal_result(work_order_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{legal: [{task_id, who?, result?: passed|conditions|failed, number?, expires?}]}: what a closed job left out about
    work required by law. Only what's blank: correct-close changes what was said. MCP and CLI: maintenance
    work_orders.legal_result."""
    return _run(m.add_legal_result, work_order_id, body.get("legal"))


@router.get("/work-orders/{work_order_id}/close-answers", dependencies=WORK_ORDERS)
def close_answers(work_order_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """What a closed job was closed with, for the form that puts it right: {can, in_the_way: [{text, work_order?}],
    answers (as correct-close takes them), said (the same in words), names: {id: name}}. can false: only its closing notes can be, and what was said of work required by law."""
    return _run(m.close_answers, work_order_id)


@router.post("/work-orders/{work_order_id}/correct-close", dependencies=WORK_ORDERS)
def correct_close(work_order_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{reason, on?, actions?, notes?, readings?, not_done?, restarts?, count_from_done?, legal?}: put a closed job's close right,
    each as close takes it; one left out stays as it was. MCP and CLI: maintenance work_orders.correct_close."""
    return _run(m.correct_close, work_order_id, body.get("reason"), *(body.get(k) for k in close_corrections.PARTS))


@router.post("/work-orders/{work_order_id}/reopen", dependencies=WORK_ORDERS)
def reopen_work_order(work_order_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{reason}: open a job again that was closed by mistake; all its close did is undone. MCP and CLI: maintenance
    work_orders.reopen."""
    return _run(m.reopen_work_order, work_order_id, body.get("reason"))


@router.get("/work-orders/{work_order_id}/history", dependencies=WORK_ORDERS)
def job_history(work_order_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """What happened on a job, newest first: {rows: [{at, on, by_name, text, more: [lines]}]}."""
    return _run(m.job_history, work_order_id)


@router.get("/work-orders/{work_order_id}/after-closing", dependencies=WORK_ORDERS)
def after_closing(work_order_id: str, on: str | None = None, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """Its tasks required by law whose next date would be more than an interval after ``on`` (the day it's
    done, default today): {on, later: [{task_id, name, text, next_due, if_done, package}]}. The close's
    count_from_done takes the ids of those to count from the day it was done instead."""
    return _run(m.after_closing, work_order_id, on)


@router.post("/work-orders/{work_order_id}/follow-ups", dependencies=WORK_ORDERS)
def raise_follow_up(work_order_id: str, body: dict = Body(...),
                    m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """The repair job a closed work order's finding still needs (key: one of its follow_ups), raised
    once: asked again, the job already raised, with already_raised true and a message."""
    return _run(m.raise_follow_up, work_order_id, body.get("key"))


@router.put("/work-orders/{work_order_id}/lines/{task_id}", dependencies=WORK_ORDERS)
def mark_line(work_order_id: str, task_id: str, body: dict = Body(...),
              m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A work package's line marked during the visit, saved at once: state todo, done, not_done
    (reason) or problem (finding: an action recorded at the line's position when it closes)."""
    return _run(m.mark_line, work_order_id, task_id, body.get("state"), body.get("reason"), body.get("finding"))
