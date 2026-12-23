"""Building the plant: ``positions.<action>`` and ``fitments.<action>`` (what is fitted where, and
when).
"""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from pydantic import Field

from backend.maintenance.mcp_helpers import _d
from backend.maintenance.mcp_tables import FITMENTS, POSITIONS
from backend.maintenance.mcp_tools.shared import Precision, RoughDate, m_for, run
from backend.mcp.context import _db
from backend.mcp_actions import choice as _choice


def maintenance_positions(action: _choice(POSITIONS), ctx: Context, position_id: str | None = None,
                          name: str | None = None,
                          parent_id: Annotated[str | None, Field(description=(
                              "create / update / copy: the position (or, for create, the item) it goes "
                              "inside. copy: default beside the original."))] = None,
                          tag: str | None = None, position_class: str | None = None,
                          description: str | None = None, operating_context: str | None = None,
                          pattern: Annotated[str | None, Field(description=(
                              "add_many: the names, {n} the number ('Motor {n}')."))] = None,
                          count: Annotated[int | None, Field(ge=1, le=100, description=(
                              "add_many: how many."))] = None,
                          tag_pattern: Annotated[str | None, Field(description=(
                              "add_many: their tags, {n} the number ('M{n}')."))] = None,
                          location_id: str | None = None, move_to_top_level: bool | None = None,
                          clear_location: bool | None = None,
                          reason: str | None = None, cascade: bool | None = None,
                          dry_run: bool | None = None,
                          until: Annotated[str | None, Field(description=(
                              "out_of_service: the return date (none: open-ended). update with "
                              "end_operating_plan: the day it stops."))] = None,
                          start: Annotated[str | None, Field(description=(
                              "out_of_service: the first day out (default today). add_many: the first "
                              "number (default 1)."))] = None,
                          event_type: str | None = None, note: str | None = None,
                          on: Annotated[str | None, Field(description=(
                              "log_event: the day it happened (default today)."))] = None,
                          operating_plan: Annotated[dict[str, Any] | None, Field(description=(
                              "update: how it runs from a date: {plan: {background: {kind: continuous | "
                              "shifts | roster | rate | runs, ...}, specific?: [{runs: [[on, off], ...]}]}, "
                              "name?, time_zone?, from?, notes?}; guide topic operating_plan."))] = None,
                          never_fails: bool | None = None,
                          end_operating_plan: Annotated[bool | None, Field(description=(
                              "update: stop its own operating plan from until (default today)."))] = None,
                          dates: Annotated[Literal["keep", "carry_on", "restart"] | None, Field(description=(
                              "in_service: every task's date: keep (default: one that came due is due now), carry_on (the "
                              "time out doesn't count) or restart (those that came due: due the day it's back)."))] = None,
                          task_dates: Annotated[dict[str, str] | None, Field(description=(
                              "in_service: {task_id: keep | carry_on | restart} for the ones that differ."))] = None
                          ) -> dict[str, Any]:
    """Positions: the functional tree (functional locations, SAP's FLOC): the slot, by what it does.
    Items are fitted to them; tasks, failure modes, parts lists and life data belong to them."""
    m = m_for(ctx)
    if action == "create":
        return run(lambda: m.position(m.create_position(name, tag or "", parent_id, position_class or "",
                                                        description or "", location_id,
                                                        operating_context or "")["id"]))
    if action == "update":
        changes = {k: v for k, v in (("name", name), ("tag", tag), ("position_class", position_class),
                                     ("description", description), ("operating_context", operating_context))
                   if v is not None}
        if parent_id or move_to_top_level:
            changes["parent_id"] = None if move_to_top_level else parent_id
        if location_id or clear_location:
            changes["location_id"] = None if clear_location else location_id

        def update():
            if never_fails is not None:
                if changes:
                    m.update_position(position_id, **changes)
                from backend.maintenance import position_models as pm

                return pm.set_never_fails(m, _db(), position_id, never_fails)
            if operating_plan is not None or end_operating_plan:
                if changes:
                    m.update_position(position_id, **changes)
                if end_operating_plan:
                    return m.end_operating_plan(position_id, until)
                given = dict(operating_plan)
                return m.set_operating_plan(position_id, given.get("plan"), given.get("name") or "",
                                            given.get("time_zone"), given.get("from"), given.get("notes") or "")
            m.update_position(position_id, **changes)
            return m.position(position_id)
        return run(update)
    if action == "copy":
        return run(m.copy_position, position_id, name, parent_id, None, bool(move_to_top_level))
    if action == "add_many":
        return run(m.add_several_positions, parent_id, pattern, count, start or 1, position_class or "",
                   tag_pattern or "", _d(dry_run, True))
    if action == "retire":
        return run(m.retire_position, position_id, reason or "", bool(cascade), bool(dry_run))
    if action == "restore":
        return run(m.restore_position, position_id, bool(cascade))
    if action == "out_of_service":
        return run(m.take_out_of_service, position_id, reason, until, start)
    if action == "in_service":
        return run(m.return_to_service, position_id, dates, task_dates)
    if action == "log_event":
        return run(m.log_position_event, position_id, event_type, note or "", on)
    return run(m.adopt_placements, _d(dry_run, True))


def maintenance_fitments(action: _choice(FITMENTS), ctx: Context, position_id: str | None = None,
                         item_id: str | None = None, item_name: str | None = None, serial: str | None = None,
                         part_number: str | None = None, manufacturer: str | None = None,
                         model: str | None = None, part_id: str | None = None, on: RoughDate = None,
                         start: RoughDate = None, end: RoughDate = None,
                         from_precision: Precision | None = None, to_precision: Precision | None = None,
                         reason: Annotated[str | None, Field(description=(
                             "remove / add_past: planned, failure or other. void: why it was a "
                             "mistake."))] = None,
                         failure_mode_id: str | None = None,
                         failure_mode_text: Annotated[str | None, Field(description=(
                             "How it failed, in words: the position's mode of that name, else a new "
                             "ad-hoc one."))] = None,
                         fitment_id: str | None = None, note: str | None = None,
                         root_id: Annotated[str | None, Field(description=(
                             "fit_empty: the built item's top position, a position or a place."))] = None,
                         leaves_only: bool | None = None,
                         name_from: Literal["position", "class"] | None = None,
                         dry_run: bool | None = None,
                         date_unknown: Annotated[bool | None, Field(description=(
                             "fit: true when when it went in isn't known (instead of on): its age "
                             "counts from today as the least it can be, and results say so."))] = None,
                         ) -> dict[str, Any]:
    """Fitments: an item in a position from one date to another, and how it ended. They are the
    history every non-repairable model is fitted to, so name a failure mode whenever an item failed:
    recording a failure as planned corrupts the life data. Replacing an item as part of work goes
    through maintenance work_orders.close (a replace action), not here. Example, a pump fitted
    sometime in 2022: {action: 'fit', position_id: '<id>', item_name: 'Pool pump', manufacturer:
    'Astral', serial: 'AX-1', on: '2022'}."""
    m = m_for(ctx)
    if action == "fit":
        new_item = {"name": item_name, "serial": serial or "", "part_number": part_number or "",
                    "manufacturer": manufacturer or "", "model": model or "",
                    "part_id": part_id} if item_name or part_id else None
        return run(m.fit, position_id, item_id, new_item, on, from_precision, bool(date_unknown), True)
    if action == "fit_empty":
        return run(m.fit_every_empty, root_id, on, from_precision, bool(leaves_only), name_from or "position",
                   _d(dry_run, True))
    if action == "remove":
        return run(m.remove, position_id, on, reason, failure_mode_id, failure_mode_text, to_precision)
    if action == "move":
        return run(m.move_item, item_id, position_id, on)
    if action == "add_past":
        new_item = {"name": item_name, "serial": serial or "", "part_number": part_number or "",
                    "manufacturer": manufacturer or "", "model": model or ""} if item_name else None
        return run(m.add_past_fitment, position_id, start, end, reason, item_id, new_item,
                   failure_mode_id, failure_mode_text, from_precision, to_precision, note or "")
    if action == "void":
        return run(lambda: (m.void_fitment(fitment_id, reason or ""), {"voided": fitment_id})[1])
    return run(m.correct_fitment, fitment_id, start, end, from_precision, to_precision)
