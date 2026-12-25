"""``failure_modes.<action>``: a position's RCM (functions, performance standards, functional
failures, failure modes, their scores and decisions).
"""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend.maintenance.mcp_helpers import _d
from backend.maintenance.mcp_tables import FAILURE_MODES, Measurement, Rule, Trigger
from backend.maintenance.mcp_tools.shared import m_for, none_is_null, remove_function_bytes, run
from backend.mcp.auth import _caller
from backend.mcp.context import _db, _reader
from backend.mcp_actions import choice as _choice
from backend.services import access as access_service


def maintenance_failure_modes(action: _choice(FAILURE_MODES), ctx: Context, position_id: str | None = None,
                              failure_mode_id: str | None = None, into_failure_mode_id: str | None = None,
                              text: str | None = None, function: str | None = None, failure: str | None = None,
                              consequence: Annotated[str | None, Field(description=(
                                  "decide: safety, environmental, operational or non_operational (for a "
                                  "hidden failure, what the multiple failure would do). 'hidden' is a "
                                  "deprecated alias for hidden: true."))] = None,
                              hidden: Annotated[bool | None, Field(description=(
                                  "decide: true when the loss of function wouldn't be evident to the crew "
                                  "in normal operation, false when it would."))] = None,
                              effects: str | None = None,
                              notes: str | None = None, function_id: str | None = None,
                              functional_failure_id: str | None = None, standard: str | None = None,
                              standard_basis: Annotated[str | None, Field(description=(
                                  "Deprecated: write the working in notes; this is added to them."))] = None,
                              decision: Annotated[dict[str, Any] | None, Field(description=(
                                  "decide: {outcome, rtf_basis, task, interval, interval_unit, on_found, "
                                  "evidence}; a combination of tasks: outcomes [{outcome, task, interval, "
                                  "interval_unit, task_id?, evidence?, on_found?}, ...] instead of outcome, "
                                  "task and interval (a member's evidence, else the decision's, is checked "
                                  "for it). Each takes a task's other timing too: rule, also_interval, "
                                  "also_unit, season, excluding, start, point_id, trigger (as tasks.update's; "
                                  "left out: kept, null: cleared; a rule needs no interval). A field it doesn't "
                                  "take is refused. on_found: what's done when an on_condition or failure_finding "
                                  "check finds it ('Replace the bearing'; left out: kept). restoration (a "
                                  "fixed_interval decision or member): what its task leaves the item as, "
                                  "as tasks.update's. counts_from (a scheduled decision or member): as "
                                  "tasks.create's. notes: deprecated, "
                                  "added to the mode's notes and rationale (one place: update notes)."))] = None,
                              cause_id: str | None = None, task_id: str | None = None,
                              name: str | None = None, interval: float | None = None,
                              unit: str | None = None, outcome: str | None = None,
                              instructions: str | None = None,
                              counts_from: Annotated[Literal["done", "plan"] | None, Field(description=(
                                  "add_task: what the next one counts from: done (default), the day it was "
                                  "done; plan, the plan's dates."))] = None,
                              standard_id: str | None = None,
                              standard_ids: list[str] | None = None, parameter: str | None = None,
                              comparator: str | None = None, value: float | str | None = None,
                              when: str | None = None, source: str | None = None,
                              standards: list[dict[str, Any]] | None = None,
                              dry_run: bool | None = None, parent_id: str | None = None,
                              ids: list[str] | None = None,
                              measurement: Measurement = None,
                              cascade: Annotated[bool | None, Field(description=(
                                  "remove_* and retire: everything under it goes too (undo_delete brings "
                                  "it back); dry_run then only counts."))] = None,
                              deleted_id: str | None = None,
                              severity: int | None = None, occurrence: int | None = None,
                              detection: int | None = None, cause: str | None = None,
                              effect_local: str | None = None, effect_next: str | None = None,
                              detection_method: str | None = None,
                              recommended_action: Annotated[str | None, Field(description=(
                                  "score: the recommended action (the record's 'action' field)."))] = None,
                              action_owner: str | None = None,
                              action_due: Annotated[str | None, Field(description="score: a date, YYYY-MM-DD.")] = None,
                              start: Annotated[str | None, Field(
                                  description="add_task: the date it first falls due, YYYY-MM-DD.")] = None,
                              rule: Rule = None, also_interval: float | None = None, also_unit: str | None = None,
                              season: Annotated[dict[str, Any] | None, Field(description=(
                                  "add_task: the months it's done in, as tasks.update's."))] = None,
                              excluding: Annotated[list[Any] | None, Field(description=(
                                  "add_task: dates it isn't done on, as tasks.update's."))] = None,
                              point_id: Annotated[str | None, Field(description=(
                                  "add_task: the counter a task by use goes by."))] = None,
                              trigger: Trigger = None,
                              action_status: Literal["open", "in_progress", "done"] | None = None,
                              failure_rate: float | None = None, time_unit: str | None = None,
                              rate_source: Literal["entered", "model", "data"] | None = None,
                              mode_ratio: float | None = None, loss_probability: float | None = None,
                              operating_time: float | None = None,
                              severity_class: Literal["I", "II", "III", "IV"] | None = None,
                              failure_cost: Annotated[float | None, Field(ge=0, description=(
                                  "update: what one failure costs to put right."))] = None,
                              downtime_hours: Annotated[float | None, Field(ge=0, description=(
                                  "update: hours out of use per failure."))] = None,
                              downtime_rate: Annotated[float | None, Field(ge=0, description=(
                                  "update: what an hour out of use costs."))] = None,
                              clear: Annotated[list[str] | None, Field(description=(
                                  "score: FME(C)A fields to unset (severity, cause, action...); update: "
                                  "failure_cost, downtime_hours, downtime_rate."))] = None
                              ) -> dict[str, Any]:
    """Failure modes and a position's RCM: functions › performance standards › functional failures (each
    breaching one standard, or the whole function) › failure modes, each with its decision. Read it with
    maintenance get.rcm (one mode: kind failure_mode; what's missing: maintenance list.rcm_gaps);
    the workflow: maintenance guide topic plan. Failures and tasks name modes by id."""
    m = m_for(ctx)
    if action == "add":
        return run(m.add_failure_mode, position_id, text, function or "", failure or "", consequence or "",
                   functional_failure_id, function_id)
    if action == "update":
        from backend.maintenance import failure_costs

        costs = {k: v for k, v in (("failure_cost", failure_cost), ("downtime_hours", downtime_hours),
                                   ("downtime_rate", downtime_rate)) if v is not None}
        costs.update({k: None for k in clear or [] if k in failure_costs.FIELDS})

        def go():
            words = (text, function, failure, consequence, effects, notes)
            out = m.update_failure_mode(failure_mode_id, *words) if any(w is not None for w in words) or not costs \
                else m._mode_view(m._get(failure_mode_id, "FailureMode"))
            if costs:
                out = {**out, "costs": m.set_mode_costs(failure_mode_id, **costs)}
            return out
        return run(go)
    if action == "score":
        from backend.maintenance import fmea

        given = {"severity": severity, "occurrence": occurrence, "detection": detection, "cause": cause,
                 "effect_local": effect_local, "effect_next": effect_next, "detection_method": detection_method,
                 "action": recommended_action, "action_owner": action_owner, "action_due": action_due,
                 "action_status": action_status, "failure_rate": failure_rate, "time_unit": time_unit,
                 "rate_source": rate_source, "mode_ratio": mode_ratio, "loss_probability": loss_probability,
                 "operating_time": operating_time, "severity_class": severity_class}
        changes = {k: v for k, v in given.items() if v is not None}
        # The end effect is the RCM's effects: the same field, so one edit shows on both tabs.
        if effects is not None:
            changes["effects"] = effects
        for name in clear or []:
            key = {"recommended_action": "action"}.get(name, name)
            if key == "effects":
                changes["effects"] = ""
            elif key not in fmea.FIELDS:
                raise ToolError(f"clear names FME(C)A fields to unset; '{name}' isn't one "
                                f"({', '.join(fmea.FIELDS)}).")
            else:
                changes[key] = None

        def go():
            if "effects" in changes:
                m.update_failure_mode(failure_mode_id, effects=changes.pop("effects"))
            return m.score_failure_mode(failure_mode_id, changes)
        return run(go)
    if action == "decide":
        user = _caller(ctx)
        reader = _reader(user)

        def go():
            if decision:
                from backend.maintenance import rcm_graph

                old = m.rcm_mode(failure_mode_id).get("decision")
                access_service.check_references(_db(), reader, rcm_graph.evidence_refs(decision),
                                                keep=rcm_graph.evidence_refs(old))
            out = m.decide_failure_mode(failure_mode_id, consequence if consequence is not None else ...,
                                        decision if decision is not None else ..., task_id=task_id,
                                        hidden=hidden if hidden is not None else ...)
            return m.with_package_fit(out, *(t["id"] for t in m._mode_tasks(failure_mode_id))) if decision else out
        try:
            mode = run(go)
        except access_service.UnreadableReference as err:
            raise ToolError(str(err)) from None
        from backend.maintenance import rcm_graph

        # The mode's read carries any advice to relay (rcm_decisions.advice).
        return rcm_graph.mode_status(_db(), mode, reader.read_owners, m=m)
    if action == "add_task":
        return run(m.add_mode_task, failure_mode_id, name, interval, _d(unit, "months"), outcome,
                   instructions or "", start=start, counts_from=counts_from, rule=rule, also_interval=also_interval,
                   also_unit=also_unit, season=season, excluding=excluding, point_id=point_id, trigger=trigger)
    if action == "assign":
        return run(m.assign_failure_mode, failure_mode_id, functional_failure_id, function_id)
    if action == "retire":
        return run(m.retire_failure_mode, failure_mode_id, bool(cascade), bool(dry_run))
    if action == "restore":
        return run(m.restore_failure_mode, failure_mode_id)
    if action == "undo_delete":
        return run(m.restore_rcm, deleted_id)
    if action == "add_function":
        return run(m.add_function, position_id, text, standard or "", standard_basis=standard_basis or "",
                   notes=notes)
    if action == "update_function":
        return run(m.update_function, function_id, text, standard, standard_basis, notes=notes)
    if action == "remove_function":
        if cascade or dry_run:
            return run(m.remove_function, function_id, bool(cascade), bool(dry_run))
        return run(remove_function_bytes, m, function_id)
    if action == "add_functional_failure":
        return run(m.add_functional_failure, function_id, text, standard_id, notes=notes)
    if action == "update_functional_failure":
        return run(m.update_functional_failure, functional_failure_id, text,
                   none_is_null(standard_id) if standard_id is not None else ..., notes=notes)
    if action == "add_standard":
        return run(m.add_standard, function_id, text, parameter, comparator, value, unit, when, source,
                   notes=notes)
    if action == "update_standard":
        return run(m.update_standard, standard_id, text, parameter, comparator, value, unit, when, source,
                   notes=notes)
    if action == "remove_standard":
        return run(m.remove_standard, standard_id, bool(cascade), bool(dry_run))
    if action == "reorder_standards":
        return run(m.reorder_standards, function_id, standard_ids)
    if action == "move_standard":
        return run(m.move_standard, standard_id, function_id, ids)
    if action == "split_standard":
        return run(m.split_standard, function_id, standards, _d(dry_run, True))
    if action == "remove_functional_failure":
        return run(m.remove_functional_failure, functional_failure_id, bool(cascade), bool(dry_run))
    if action == "link_cause":
        return run(m.link_cause, functional_failure_id, cause_id)
    if action == "unlink_cause":
        return run(m.unlink_cause, functional_failure_id, cause_id)
    if action == "move":
        return run(m.move_failure_mode, failure_mode_id, position_id, functional_failure_id, function_id,
                   measurement)
    if action == "move_function":
        return run(m.move_function, function_id, position_id, measurement)
    if action == "move_functional_failure":
        return run(m.move_functional_failure, functional_failure_id, function_id, none_is_null(standard_id),
                   measurement)
    if action == "reorder":
        return run(m.reorder_rcm, parent_id, ids)
    return run(m.merge_failure_mode, failure_mode_id, into_failure_mode_id)
