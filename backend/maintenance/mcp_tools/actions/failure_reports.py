"""``failure_reports.<action>``: from a failure's report to its closure.
"""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from pydantic import Field

from backend.maintenance.mcp_tables import FAILURE_REPORTS
from backend.maintenance.ops.failure_reports import report_by
from backend.maintenance.mcp_tools import gate as _gate
from backend.maintenance.mcp_tools.shared import DateText, m_for, run
from backend.mcp.auth import _caller
from backend.mcp.context import _db, _reader
from backend.mcp_actions import choice as _choice
from backend.maintenance.report_requests import attach, person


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
        without_check: Annotated[str | None, Field(description=(
            "set_status closed: why it's closed with no verification that says it worked, in the user's words."))] = None,
        notes: str | None = None,
        root_cause_category: Literal["design", "material", "installation", "operation", "maintenance", "wear",
                                     "environment", "unknown", "other"] | str | None = None,
        root_cause: str | None = None, whys: list[str] | None = None, what: str | None = None,
        owner: str | None = None, due: DateText = None, work_order_id: str | None = None,
        work_order_ref: str | None = None, action_id: str | None = None, done_on: DateText = None,
        result: Literal["worked", "not_worked", "unclear"] | None = None,
        verified_on: DateText = None,
        to: Annotated[str | None, Field(description="give: a team member's name or email, or anyone's name.")] = None,
        url: Annotated[str | None, Field(description="attach: a page in Reliafy ('/models/m/…') or a web address.")]
        = None, link_id: str | None = None,
        since: Annotated[DateText, Field(description="plan_check: the day the fix was all in.")] = None,
        to_look_at: bool | None = None,
        change: Annotated[dict[str, Any] | None, Field(description=(
            "propose_change: {task_id, interval, unit, rule, ...}, {failure_mode_id, add_task: {name, outcome, "
            "interval, unit, ...}} or {failure_mode_id, consequence?, decision}. make_change: only if it's still "
            "this one."))] = None) -> dict[str, Any]:
    """Failure reports (the FRACAS loop): file one at a position, investigate it with a root cause,
    add corrective actions, verify (did it work?) and close; or reject it with a reason. Give it to the
    person who has it next, add dated notes and attach the analyses behind it. Read one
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
                   consequence, failure_mode_id, failure_mode_text, item_id, by=who, to_look_at=bool(to_look_at))
    if action == "update":
        keep = ("title", "description", "occurred_on", "found_by", "consequence", "failure_mode_id",
                "failure_mode_text", "item_id")
        out = run(m.move_failure_report, report_id, position_id, by=who) if position_id else None
        if to_look_at is False:
            out = run(m.confirm_failure_report, report_id, by=who)
        fields = {k: v for k, v in edits.items() if k in keep}
        return run(m.update_failure_report, report_id, by=who, **fields) if fields or out is None else out
    if action == "set_status":
        return run(m.set_failure_report_status, report_id, status, note or "", duplicate_of, tested_with or "",
                   by=who, without_check=without_check or "")
    if action == "investigate":
        return run(m.investigate_failure_report, report_id, notes, root_cause_category, root_cause, whys, by=who)
    if action == "add_action":
        return run(m.add_corrective_action, report_id, what, owner or "", due, work_order_id, work_order_ref or "",
                   by=who)
    if action == "update_action":
        keep = ("what", "owner", "due", "status", "done_on", "work_order_id", "work_order_ref")
        return run(m.update_corrective_action, report_id, action_id, by=who,
                   **{k: v for k, v in edits.items() if k in keep}, **({} if note is None else {"done_note": note}))
    if action == "give":
        name, uid = person(_db(), _reader(user), to)
        return run(m.give_failure_report, report_id, name, note or "", due, to_uid=uid, by=who)
    if action == "add_note":
        return run(m.note_failure_report, report_id, note, by=who)
    if action == "attach":
        return run(attach, m, _db(), _reader(user), report_id, url, title or "", by=who)
    if action == "detach":
        return run(m.detach_from_failure_report, report_id, link_id, by=who)
    if action == "plan_check":
        return run(m.plan_report_check, report_id, what or "", due, since, by=who)
    if action == "propose_change":
        return run(m.propose_plan_change, report_id, change, action_id, what or "", owner or "", due, by=who)
    if action == "make_change":
        return run(m.make_plan_change, report_id, action_id, by=who, change=change)
    if action == "withdraw_change":
        return run(m.withdraw_plan_change, report_id, action_id, by=who)
    return run(m.verify_failure_report, report_id, result, notes or "", verified_on, by=who)


_gate.KEPT_AS["failure_reports.make_change"] = lambda ctx, m, args: _gate.kept(
    "failure_reports.make_change", m.with_what_it_proposes(args["report_id"], args["action_id"], args))
