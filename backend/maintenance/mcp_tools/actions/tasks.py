"""``tasks.<action>`` (scheduled tasks) and ``proposals.<action>`` (a proposed plan change, accepted
or rejected).
"""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend.maintenance.mcp_helpers import _d
from backend.maintenance.mcp_tables import (
    PROPOSALS, TASKS, Measurement, OlderThan,
    Resources, Restoration, Rule, Support, Trigger,
)
from backend.maintenance.mcp_tools.shared import DateText, m_for, run
from backend.mcp_actions import choice as _choice


Outcome = Literal["fixed_interval", "failure_finding", "on_condition"]


def maintenance_tasks(action: _choice(TASKS), ctx: Context, task_id: str | None = None,
                      name: str | None = None, interval: float | None = None, unit: str | None = None,
                      position_id: str | None = None, item_id: str | None = None,
                      location_id: str | None = None, outcome: Outcome | None = None,
                      clear_outcome: bool | None = None, also_interval: float | None = None,
                      also_unit: str | None = None, point_id: str | None = None,
                      instructions: str | None = None,
                      checklist: Annotated[list[str | dict[str, Any]] | None, Field(description=(
                          "create/update: its steps, each words (a tick) or {text, kind: 'tick' | 'pass_fail' | "
                          "'number' | 'choice', unit?, lowest?, highest?, point_id? (a number that is a reading of "
                          "that measurement), choices?}. Words alone keep what that line already asks for."))] = None,
                      source: Literal["manual", "oem", "statutory", "other"] | None = None,
                      reference: str | None = None, failure_mode_id: str | None = None,
                      failure_mode_ids: list[str] | None = None,
                      unlink_failure_mode: bool | None = None, last_done: DateText = None,
                      trade: str | None = None, while_stored: Literal["run", "pause"] | None = None,
                      include_positions: bool | None = None,
                      on: Annotated[str | None, Field(description=(
                          "set_last_done: a date like 2026-10-13, or 'none' to clear it."))] = None,
                      reason: str | None = None, measurement: Measurement = None,
                      last_done_reading: float | None = None, trigger: Trigger = None,
                      clear_trigger: bool | None = None, resources: Resources = None,
                      cost: Annotated[float | None, Field(description=(
                          "update: what the task costs each time it's done (typed), e.g. 180."))] = None,
                      clear_cost: bool | None = None, restoration: Restoration = None,
                      visit_cost: Annotated[float | None, Field(ge=-1, description=(
                          "update: a task in no package, its call-out and setup each time; -1 clears it."))] = None,
                      basis: Annotated[Literal["calendar", "operating"] | None, Field(description=(
                          "update: operating counts its interval in running hours (an RBD puts it on "
                          "the calendar through the block's duty); calendar (default)."))] = None,
                      older_than: OlderThan = None, support: Support = None,
                      on_replace: Annotated[Literal["restart", "keep", ""] | None, Field(description=(
                          "update: when the item is replaced, restart the schedule (from the fitting) or "
                          "keep it; '' goes back to the default."))] = None,
                      counts_from: Annotated[Literal["done", "plan"] | None, Field(description=(
                          "create/update: what the next one counts from: done (default), the day it was done; plan, "
                          "the plan's dates, so one done early or late keeps them."))] = None,
                      trade_rates: Annotated[dict[str, float | None] | None, Field(description=(
                          "set_resources: hourly rates by trade, e.g. {'Fitter': 95}; null clears "
                          "one."))] = None,
                      start: Annotated[str | None, Field(description=(
                          "create/update: the date it (next) falls due, e.g. 2027-10-01; then every "
                          "interval. Default one interval from today; '' clears."))] = None,
                      rule: Rule = None,
                      season: Annotated[dict[str, Any] | None, Field(description=(
                          "update: the months a calendar task is done in, {months: [10, 11, 12, 1, 2, 3]} or "
                          "{start: 'MM-DD', end: 'MM-DD'}; {} clears."))] = None,
                      excluding: Annotated[list[Any] | None, Field(description=(
                          "update: dates it isn't done on, '2026-12-25' or ['2026-12-24', '2027-01-02'] "
                          "ranges; [] clears."))] = None,
                      package: Annotated[dict[str, Any] | None, Field(description=(
                          "settle: {do: 'every_nth', every_nth: 2}, {do: 'move', package_id, every_nth?} or "
                          "{do: 'own'}."))] = None,
                      take_off: Annotated[list[str] | None, Field(description=(
                          "settle: open work order ids to take its line off."))] = None,
                      legal_ok: Annotated[bool | None, Field(description=(
                          "settle: a law requires the task, and the person responsible says its visit may be "
                          "skipped. Ask; never assume."))] = None,
                      restarts: Annotated[list[dict[str, Any]] | None, Field(description=(
                          "set_restarts: what finishing it restarts, [{kind: 'task' | 'package', id}]; [] "
                          "clears."))] = None,
                      everything: Annotated[bool | None, Field(description=(
                          "set_restarts: every planned task and package on its asset."))] = None,
                      on_problem: bool | None = None, on_not_done: bool | None = None,
                      package_id: str | None = None,
                      reading: Annotated[float | None, Field(description=(
                          "restart: from this reading (a task or package by use)."))] = None,
                      step: Annotated[int | None, Field(description=(
                          "restart, a package: which step its next visit is, from 1 (default 1)."))] = None,
                      choices: Annotated[dict[str, Any] | None, Field(description=(
                          "restart: {task_id: 'wait' | 'visit' | 'own_job'} for a packaged task no visit fits "
                          "in time: the later visit, the earlier one, or a job of its own (the default)."))] = None,
                      cancel: Annotated[list[dict[str, Any]] | None, Field(description=(
                          "restart: open jobs to cancel, from dry_run's open_jobs: [{work_order_id, "
                          "task_id?}]."))] = None,
                      dry_run: bool | None = None) -> dict[str, Any]:
    """Scheduled tasks: they fall due and raise work orders (maintenance work_orders.generate). A task
    is on a position (the job; it counts again from each new item fitted), an item (follows the serial
    number, into a store too) or a location (a round). A task from an RCM decision comes with
    maintenance failure_modes.decide. Example: {action: 'create', position_id: '<id>', name: 'Grease bearings',
    interval: 500, unit: 'hours', also_interval: 6, also_unit: 'months', source: 'oem', reference:
    'Manual 7.2'}."""
    m = m_for(ctx)
    if action == "create":
        return run(m.create_task, position_id, name, interval, _d(unit, "months"), outcome, also_interval,
                   also_unit, point_id, instructions or "", checklist, _d(source, "manual"), reference or "",
                   failure_mode_id, last_done, trade or "", item_id=item_id, location_id=location_id,
                   while_stored=while_stored, include_positions=include_positions,
                   failure_mode_ids=failure_mode_ids, trigger=trigger, start=start, rule=rule, counts_from=counts_from)
    if action == "update":
        mode = "" if unlink_failure_mode else failure_mode_id

        def update():
            view = m.update_task(task_id, name, interval, unit, also_interval, also_unit, point_id,
                                 instructions, checklist, mode, source, reference,
                                 None if clear_outcome else outcome if outcome is not None else ..., trade,
                                 while_stored, include_positions, last_done_reading,
                                 None if clear_trigger else trigger if trigger is not None else ..., start=start,
                                 rule=... if rule is None else rule)
            if season is not None or excluding is not None:
                view = m.set_task_season(task_id, ... if season is None else season,
                                         ... if excluding is None else excluding)
            if clear_cost or cost is not None:
                view = m.set_task_cost(task_id, None if clear_cost else cost)
            if visit_cost is not None:
                view = m.set_task_visit_cost(task_id, None if visit_cost < 0 else visit_cost)
            if restoration is not None:
                given = dict(restoration)
                view = m.set_task_restoration(task_id, given, failure_mode_id=given.pop("failure_mode_id", None))
            if basis is not None:
                view = m.set_task_basis(task_id, basis)
            if older_than is not None:
                view = m.set_task_older_than(task_id, older_than)
            if support is not None:
                view = m.set_task_support(task_id, support or None)
            if on_replace is not None:
                view = m.set_task_on_replace(task_id, on_replace or None)
            if counts_from is not None:
                view = m.set_task_counts_from(task_id, counts_from)
            when = (interval, unit, also_interval, also_unit, point_id, start, rule, season, excluding, trigger)
            return view if all(v is None for v in when) and not clear_trigger else m.with_package_fit(view, task_id)
        return run(update)
    if action == "link":
        return run(m.link_task, task_id, failure_mode_id)
    if action == "unlink":
        return run(m.unlink_task, task_id, failure_mode_id)
    if action == "move":
        return run(m.move_task, task_id, position_id, measurement)
    if action == "retire":
        return run(lambda: (m.retire_task(task_id, reason or ""), {"retired": task_id})[1])
    if action == "restore":
        return run(m.restore_task, task_id)
    if action == "settle":
        return run(m.settle_task, task_id, package, take_off, reason or "", bool(legal_ok))
    if action == "set_resources":
        def set_resources():
            for trade_name, rate in (trade_rates or {}).items():
                m.set_trade_rate(trade_name, rate)
            return m.set_task_resources(task_id, resources)
        return run(set_resources)
    if action == "set_restarts":
        return run(m.set_restart_links, task_id, restarts, everything, on_problem, on_not_done)
    if action == "restart":
        given = [(k, v) for k, v in (("task", task_id), ("package", package_id), ("position", position_id)) if v]
        if len(given) != 1:
            raise ToolError("restart takes one of task_id, package_id or position_id.")
        return run(m.restart_schedule, *given[0], reason or "", on, reading, step, choices, cancel, bool(dry_run))
    return run(m.set_last_done, task_id, on, last_done_reading)


def maintenance_proposals(action: _choice(PROPOSALS), proposal_id: str, ctx: Context,
                          note: str | None = None) -> dict[str, Any]:
    """Decide a change the non-repairable models proposed to the maintenance plan (a task's interval, or
    retiring a task): maintenance list.proposals shows them with their reasons. The user
    decides: accept only when they have said so."""
    return run(m_for(ctx).decide_proposal, proposal_id, action == "accept", note or "")
