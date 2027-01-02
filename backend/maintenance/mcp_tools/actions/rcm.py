"""``rcm.<action>``: how often to do an RCM task (the interval calculators and the optimiser).
"""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend.optional import noted
from backend.maintenance.mcp_helpers import _mode_clock, rcm_apply_interval
from backend.maintenance.mcp_tables import RCM
from backend.maintenance.mcp_tools.shared import m_for, run
from backend.mcp.auth import _caller
from backend.mcp.context import _db
from backend.mcp_actions import choice as _choice


def maintenance_rcm(action: _choice(RCM), ctx: Context, pf_interval: float | None = None,
                    act_time: float | None = None,
                    pf_unit: str | None = None, onset_rate: float | None = None,
                    inspection_cost: float | None = None, found_cost: float | None = None,
                    failure_cost: float | None = None, detection_probability: float | None = None,
                    failure_rate: float | None = None, model_id: str | None = None,
                    distribution_id: str | None = None,
                    params: Annotated[list[dict[str, Any]] | None, Field(description=(
                        "SurPyval names, e.g. [{name: alpha, value: 20}, {name: beta, value: 1.5}]."))] = None,
                    model_unit: str | None = None, target_unavailability: float | None = None,
                    test_cost: float | None = None, repair_cost: float | None = None,
                    demand_rate: float | None = None, consequence_cost: float | None = None,
                    unit: str | None = None, current_interval: float | None = None,
                    current_unit: str | None = None, failure_mode_id: str | None = None,
                    task_id: str | None = None, save_evidence: bool | None = None,
                    model_type: Literal["model", "degradation_model"] | None = None,
                    planned_cost: float | None = None, unplanned_cost: float | None = None,
                    use: bool | None = None,
                    value: Annotated[bool | None, Field(description=(
                        "optimise: true for the task's value against not doing it (read only)."))] = None,
                    months: Annotated[int | None, Field(ge=1, le=120, description=(
                        "optimise with value: the window from today, in months (default 12)."))] = None,
                    as_rule: Annotated[bool | None, Field(description=(
                        "optimise with use: a task on a calendar rule keeps it, at the step nearest the "
                        "answer (its use_rule)."))] = None) -> dict[str, Any]:
    """The interval calculators on an RCM task card: on condition (the P-F calculator) and failure finding.
    save_evidence (with failure_mode_id; task_id: which of its tasks, else its first of the kind): use the
    answer as the app's "Use" does (rcm_apply_interval). optimise: the app's Optimise… on a task
    (task_optimise.py)."""
    from backend.mcp_server import _owners
    from backend.services import models as models_service
    from backend.services import rcm_intervals
    from backend.services.strategy import StrategyError

    m = m_for(ctx)  # Maintenance users only, like the rest of the tool
    if action == "optimise" and value:
        from backend.maintenance import task_value as tv
        from backend.mcp_server import _owners

        return run(tv.value, m, _db(), _owners(_caller(ctx)["uid"]), frozenset(), task_id, months=months,
                   failure_mode_id=failure_mode_id, planned_cost=planned_cost, unplanned_cost=unplanned_cost,
                   model={"type": model_type or "model", "id": model_id} if model_id else None)
    if action == "optimise":
        from backend.maintenance import task_optimise
        from backend.mcp_server import _require_scope

        owners = _owners(_caller(ctx)["uid"])
        args = {"failure_mode_id": failure_mode_id, "planned_cost": planned_cost, "unplanned_cost": unplanned_cost,
                "pf_interval": pf_interval, "pf_unit": pf_unit, "act_time": act_time,
                "target_unavailability": target_unavailability,
                "model": {"type": model_type or "model", "id": model_id} if model_id else None}
        if not use:
            return run(task_optimise.optimise, m, _db(), owners, frozenset(), task_id, **args)
        _require_scope(ctx, "write")  # the call writes: a read-only token can't
        return run(task_optimise.use, m, _db(), owners, frozenset(), _caller(ctx)["uid"], task_id,
                   as_rule=bool(as_rule), **args)
    if save_evidence and not failure_mode_id:
        raise ToolError("save_evidence needs failure_mode_id: the failure mode whose task takes the interval.")
    # The task's own cost (its position's figure, task_costs.py) where a priced call leaves it out:
    # what a check costs (P-F) or a test (failure finding). Said in the answer (task_cost_used).
    task_cost = None
    if task_id and (inspection_cost if action == "pf_interval" else test_cost) is None and (
            (found_cost is not None and failure_cost is not None) if action == "pf_interval"
            else demand_rate is not None):
        try:
            task_cost = m.task_cost(task_id)
        except Exception:  # noqa: BLE001 - an unknown task is refused where it's used, as before
            noted("maintenance.mcp_tools.actions.rcm.maintenance_rcm")
            task_cost = None
        if task_cost and task_cost["amount"] is not None:
            if action == "pf_interval":
                inspection_cost = task_cost["amount"]
            else:
                test_cost = task_cost["amount"]
        else:
            task_cost = None
    try:
        if action == "pf_interval":
            inputs = {k: v for k, v in {
                "pf_interval": pf_interval, "pf_unit": pf_unit, "onset_rate": onset_rate,
                "inspection_cost": inspection_cost, "found_cost": found_cost, "failure_cost": failure_cost,
                "detection_probability": detection_probability, "unit": unit,
                "current_interval": current_interval, "current_unit": current_unit, "act_time": act_time,
            }.items() if v is not None}
            inputs.update(_mode_clock(m, failure_mode_id, pf_unit))
            out = rcm_intervals.on_condition_interval(**inputs)
        else:
            extras = None
            if model_id:
                if distribution_id or params:
                    raise ToolError("Give model_id or distribution_id + params, not both.")
                model = models_service.get_model(_db(), model_id, _owners(_caller(ctx)["uid"]))
                if model is None:
                    raise ToolError("Model not found.")
                given = rcm_intervals.model_inputs(model)
                distribution_id, params, extras = given["distribution_id"], given["params"], given["extras"]
                model_unit = model_unit or given["unit"]
            inputs = {k: v for k, v in {
                "failure_rate": failure_rate, "distribution_id": distribution_id, "params": params,
                "model_unit": model_unit, "extras": extras, "target_unavailability": target_unavailability,
                "test_cost": test_cost, "repair_cost": repair_cost, "demand_rate": demand_rate,
                "consequence_cost": consequence_cost, "unit": unit, "current_interval": current_interval,
                "current_unit": current_unit,
            }.items() if v is not None}
            inputs.update(_mode_clock(m, failure_mode_id, model_unit))
            out = rcm_intervals.failure_finding_interval(**inputs)
    except StrategyError as exc:
        raise ToolError(str(exc)) from None
    if task_cost:
        out = {**out, "task_cost_used": {"amount": task_cost["amount"], "source": task_cost["source"]}}
    if not save_evidence:
        return out
    from backend.mcp_server import _require_scope

    _require_scope(ctx, "write")  # the call writes: a read-only token can't
    return {**out, "saved": run(rcm_apply_interval, m, failure_mode_id, task_id, action, inputs, out,
                                _caller(ctx)["uid"])}
