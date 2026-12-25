"""``work_orders.<action>``: open, progress and close work orders (refused while work management
is turned off).
"""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from pydantic import Field

from backend.maintenance.mcp_helpers import _d
from backend.maintenance.mcp_tables import WORK_ORDERS
from backend.maintenance.mcp_tools.shared import AppendNote, DateText, m_for, run, work_orders_gate
from backend.maintenance.ops.failure_reports import report_by
from backend.mcp.auth import _caller
from backend.mcp_actions import choice as _choice


def maintenance_work_orders(
        action: _choice(WORK_ORDERS), ctx: Context, work_order_id: str | None = None, title: str | None = None,
        position_id: str | None = None, item_id: str | None = None, location_id: str | None = None,
        type: Literal["corrective", "preventive", "inspection", "other"] | None = None,
        task_id: str | None = None, due: Annotated[str | None, Field(description=(
            "open / copy: a date (default: none). update: a date, or '' to clear it."))] = None,
        notes: Annotated[str | None, Field(description=(
            "open / close / copy: notes. update: replaces the WHOLE note (to add, use append_note)."))] = None,
        append_note: AppendNote = None, trade: str | None = None, include_positions: bool | None = None,
        assignee: str | None = None, planned_for: str | None = None,
        package_id: Annotated[str | None, Field(description=(
            "generate: only this work package's next visit, raised now on its own."))] = None,
        status: Literal["open", "planned", "in_progress", "waiting"] | None = None,
        note: str | None = None,
        actions: Annotated[list[dict] | None, Field(description=(
            "close: what was done, in order. Each: {kind: 'replace'|'repair'|'inspect'|'other', "
            "failure_mode_id?: a failure mode on the position, or failure_mode_text?: one in "
            "words (the position's mode of that name, else a new ad-hoc one) (for a replace, "
            "naming one means it failed that way; none means a planned replacement), "
            "finding?: 'ok'|'degraded'|'found_failed' (inspect only), "
            "cause?: why it failed, when they say: design, material, installation, operation, maintenance, wear, "
            "environment, unknown or other (a repair, a failed replacement or a found failure), "
            "new_item?: {name, serial?, part_number?, manufacturer?} or item_id? "
            "(replace: what went in), part_id?: a catalogue part used doing it (from "
            "the work order's suggested_parts; for a replace with no new_item / item_id, the new "
            "item is made from it), quantity? (default: the parts list's quantity per job, "
            "else 1), from_location_id? (issue it from stock there), position_id? (a work package's work "
            "order: one of its line_positions, where the action is), notes?}"))] = None,
        on: DateText = None,
        readings: Annotated[list[dict] | None, Field(description=(
            "close / update: readings and settings taken during the work: [{point_id, value, unit?, on?, "
            "task_id?, note?}] (an empty value records nothing)."))] = None,
        not_done: Annotated[list[dict] | None, Field(description=(
            "close, a work package's work order: each line not ticked that wasn't done, [{task_id, reason}]: "
            "it stays due and goes on the next work order. A line not ticked must be ticked or listed."))]
        = None,
        count_from_done: Annotated[list[str] | None, Field(description=(
            "close / close_preview: ids of its tasks on the plan's dates (or ones it also did) whose next one is to "
            "count from the day this was done instead, from now on (get.work_order next_by_plan, and close_preview's "
            "later for those it also did, say which are required by law and later for it)."))]
        = None,
        reason: str | None = None, horizon_days: int | None = None, hours: float | None = None,
        who: str | None = None, uid: Annotated[str | None, Field(description=(
            "labour: a member of the team, instead of who ('me'; people_data.team)."))] = None,
        rate: float | None = None, part: str | None = None,
        quantity: float | None = None, unit_cost: float | None = None, part_number: str | None = None,
        part_id: str | None = None, from_location_id: str | None = None, description: str | None = None,
        amount: float | None = None, entry_id: str | None = None,
        index: int | None = None, done: bool | None = None,
        value: Annotated[str | float | bool | None, Field(description=(
            "check: the answer to a line that asks for one (its ask on get.work_order): 'pass' or 'fail', a "
            "number, or one of its choices."))] = None,
        state: Annotated[Literal["todo", "done", "not_done", "problem"] | None, Field(description=(
            "mark: the line's state."))] = None,
        finding: Annotated[dict[str, Any] | None, Field(description=(
            "mark, state problem: what was found, as a close action at the line's position: {kind: "
            "replace|repair|inspect|other, failure_mode_id? or failure_mode_text?, finding?: ok|degraded|"
            "found_failed, new_item? or item_id?, part_id?, notes?}."))] = None,
        key: Annotated[str | None, Field(description=(
            "raise_follow_up: the finding, follow_ups[].key on maintenance get.work_order."))] = None,
        other_id: Annotated[str | None, Field(description="link / unlink: the other work order.")] = None,
        how: Annotated[Literal["waits_for", "same_cause", "repair_from", "waited_for_by", "repair"] | None, Field(description=(
            "link: waits_for, same_cause or repair_from (work_order_id is the repair). unlink: as related says it."))] = None,
        restarts: Annotated[dict[str, Any] | None, Field(description=(
            "close / close_preview: {also_did?: [ids of planned tasks this job did as well: recorded as done], "
            "choices?: {task_id: 'wait' | 'visit' | 'own_job'} for a packaged task no visit fits in time, "
            "cancel?: [{work_order_id, task_id?}] from close_preview's open_jobs}."))] = None,
        action_id: Annotated[str | None, Field(description="what_failed: which of the job's actions.")] = None,
        failure_mode_id: Annotated[str | None, Field(description="what_failed: one of the asset's failure modes.")] = None,
        failure_mode_text: Annotated[str | None, Field(description=(
            "what_failed: in words, when none of the asset's fits (it's added); '' when it isn't known after all."))] = None,
        legal: Annotated[list[dict] | None, Field(description=(
            "close / correct_close / legal_result: what is said of each task required by law (get.work_order legal lists "
            "them): [{task_id, who?: who inspected or did it, a person or a company, result?: 'passed'|'conditions' "
            "(passed with conditions)|'failed', number?: the certificate's or report's, expires?: the day the certificate "
            "runs out}]. Ask for each; never assume a pass."))] = None,
        legal_ok: Annotated[bool | None, Field(description=(
            "open, a task's visit deferred (due later than it): a law, regulation or standard requires the task, and "
            "the person responsible says it may be. Ask; never assume."))] = None) -> dict[str, Any]:
    """Work orders: the work itself, on a position, an item or a location, from open to closed with
    its labour, parts and costs. Closing one with a replace is what builds the life data. The whole
    flow is in maintenance guide topic run. Example, a pump that failed and was replaced:
    {action: 'close', work_order_id: '<id>', actions: [{kind: 'replace', failure_mode_id: '<the
    position's 'Bearing worn' mode>', new_item: {name: 'Pump', serial: 'N2'}}]}."""
    m = m_for(ctx)
    work_orders_gate(ctx)
    if action == "open":
        return run(m.raise_by_hand, position_id, title, _d(type, "corrective"), task_id, due, notes or "",
                   trade, item_id, location_id, include_positions, reason or "", bool(legal_ok))
    if action == "update":
        return run(m.update_work_order, work_order_id, title, due, notes, type, assignee, planned_for,
                   append_note, trade, readings or None)
    if action == "status":
        return run(m.set_work_status, work_order_id, status, note or "")
    if action == "close":
        return run(m.close_work_order, work_order_id, actions or [], on, notes or "", readings or [],
                   not_done or [], restarts, count_from_done=count_from_done or [], legal=legal or [])
    if action == "legal_result":
        return run(m.add_legal_result, work_order_id, legal)
    if action == "close_preview":
        return run(m.close_preview, work_order_id, actions or [], on, not_done or [], restarts, count_from_done or [])
    if action == "cancel":
        return run(m.cancel_work_order, work_order_id, reason or "")
    if action == "generate":
        if package_id:
            return run(m.raise_package_visit, package_id)
        return run(m.generate, max(0, min(_d(horizon_days, 30), 366)), location_id)
    if action == "labour":
        return run(m.log_labour, work_order_id, hours, who or "", rate, on, note or "", uid)
    if action == "part_used":
        return run(m.add_part_used, work_order_id, part, _d(quantity, 1), unit_cost, part_number or "",
                   note or "", part_id, from_location_id, on)
    if action == "cost":
        return run(m.add_cost, work_order_id, description, amount)
    if action == "remove_entry":
        return run(m.remove_entry, entry_id)
    if action == "raise_follow_up":
        return run(m.raise_follow_up, work_order_id, key)
    if action == "copy":
        return run(m.copy_work_order, work_order_id, title, due, planned_for, notes)
    if action == "link":
        return run(m.link_jobs, work_order_id, other_id, how)
    if action == "unlink":
        return run(m.unlink_jobs, work_order_id, other_id, how)
    if action == "what_failed":
        m.signed_in_as = report_by(None, _caller(ctx))
        return run(m.say_what_failed, work_order_id, action_id, failure_mode_id, failure_mode_text, position_id, reason)
    if action == "correct_close":
        return run(m.correct_close, work_order_id, reason, on, actions, notes, readings, not_done, restarts, count_from_done, legal)
    if action == "reopen":
        return run(m.reopen_work_order, work_order_id, reason)
    if action == "mark":
        return run(m.mark_line, work_order_id, task_id, state, reason, finding)
    return run(m.check_item, work_order_id, index, _d(done, True), value, note, on)
