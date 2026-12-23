"""``failure_reports.<action>``: from a failure's report to its closure.
"""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from pydantic import Field

from backend.maintenance.mcp_tables import FAILURE_REPORTS
from backend.maintenance.ops.failure_reports import report_by
from backend.maintenance.mcp_tools.shared import DateText, m_for, run
from backend.mcp.auth import _caller
from backend.mcp_actions import choice as _choice


def maintenance_failure_reports(
        action: _choice(FAILURE_REPORTS), ctx: Context, report_id: str | None = None,
        position_id: str | None = None, title: str | None = None, description: str | None = None,
        occurred_on: DateText = None, found_by: str | None = None,
        consequence: Annotated[Literal["safety", "environmental", "operational", "non_operational", "hidden"]
                               | str | None, Field(description="The RCM vocabulary; '' = not sure.")] = None,
        failure_mode_id: str | None = None, failure_mode_text: str | None = None, item_id: str | None = None,
        by: Annotated[str | None, Field(description="Who did it, when not you (kept with your name).")] = None,
        status: Annotated[Literal["reported", "investigating", "corrective_action", "verifying", "closed",
                                  "rejected", "no_fault_found", "open", "done", "dropped"] | None,
                          Field(description=(
            "set_status: the report's (reported, investigating, corrective_action, verifying, closed, "
            "rejected, no_fault_found). update_action: the action's (open, done, dropped)."))] = None,
        note: str | None = None, duplicate_of: str | None = None, tested_with: str | None = None,
        notes: str | None = None,
        root_cause_category: Literal["design", "material", "installation", "operation", "maintenance", "wear",
                                     "environment", "unknown", "other"] | str | None = None,
        root_cause: str | None = None, whys: list[str] | None = None, what: str | None = None,
        owner: str | None = None, due: DateText = None, work_order_id: str | None = None,
        work_order_ref: str | None = None, action_id: str | None = None, done_on: DateText = None,
        result: Literal["worked", "not_worked", "unclear"] | None = None,
        verified_on: DateText = None,
        change: Annotated[dict[str, Any] | None, Field(description=(
            "propose_change: {task_id, interval, unit, rule, ...}, {failure_mode_id, add_task: {name, outcome, "
            "interval, unit, ...}} or {failure_mode_id, consequence?, decision}."))] = None) -> dict[str, Any]:
    """Failure reports (the FRACAS loop): file one at a position, investigate it with a root cause,
    add corrective actions, verify (did it work?) and close; or reject it with a reason. Read one
    with maintenance get.failure_report; list them with list.failure_reports (a position and
    everything inside it, a location, an item or a part). How-to: maintenance guide topic failures."""
    m = m_for(ctx)
    user = _caller(ctx)
    who = report_by(by, user)
    # The edits an update carries: only the fields given (null = leave it as it is).
    edits = {k: v for k, v in {
        "title": title, "description": description, "occurred_on": occurred_on, "found_by": found_by,
        "consequence": consequence, "failure_mode_id": failure_mode_id, "failure_mode_text": failure_mode_text,
        "item_id": item_id, "what": what, "owner": owner, "due": due, "status": status, "done_on": done_on,
        "work_order_id": work_order_id, "work_order_ref": work_order_ref}.items() if v is not None}
    if action == "file":
        return run(m.file_failure_report, position_id, title, description or "", occurred_on, found_by or "",
                   consequence, failure_mode_id, failure_mode_text, item_id, by=who)
    if action == "update":
        keep = ("title", "description", "occurred_on", "found_by", "consequence", "failure_mode_id",
                "failure_mode_text", "item_id")
        return run(m.update_failure_report, report_id, by=who, **{k: v for k, v in edits.items() if k in keep})
    if action == "set_status":
        return run(m.set_failure_report_status, report_id, status, note or "", duplicate_of, tested_with or "",
                   by=who)
    if action == "investigate":
        return run(m.investigate_failure_report, report_id, notes, root_cause_category, root_cause, whys, by=who)
    if action == "add_action":
        return run(m.add_corrective_action, report_id, what, owner or "", due, work_order_id, work_order_ref or "",
                   by=who)
    if action == "update_action":
        keep = ("what", "owner", "due", "status", "done_on", "work_order_id", "work_order_ref")
        return run(m.update_corrective_action, report_id, action_id, by=who,
                   **{k: v for k, v in edits.items() if k in keep})
    if action == "propose_change":
        return run(m.propose_plan_change, report_id, change, action_id, what or "", owner or "", due, by=who)
    if action == "make_change":
        return run(m.make_plan_change, report_id, action_id, by=who)
    if action == "withdraw_change":
        return run(m.withdraw_plan_change, report_id, action_id, by=who)
    return run(m.verify_failure_report, report_id, result, notes or "", verified_on, by=who)
