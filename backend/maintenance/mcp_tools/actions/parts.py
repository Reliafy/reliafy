"""``parts.<action>``: the parts catalogue, stock, positions' parts lists and parts made of parts.
"""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend.maintenance import bom
from backend.maintenance.mcp_helpers import _d
from backend.maintenance.mcp_tables import PARTS, STRUCTURE_ACTIONS
from backend.maintenance.mcp_tools.shared import DateText, m_for, run
from backend.mcp_actions import choice as _choice


PartRole = Literal["replacement", "component", "consumable"]


def parts_structure(m, action, part_id, component_id, quantity, ref, level, levels, renamed, rows, dry_run,
                    position_id):
    """maintenance_parts' product structure actions (#435)."""
    if action == "add_component":
        return run(m.add_component, part_id, component_id, _d(quantity, 1), ref or "")
    if action == "update_component":
        return run(m.update_component, part_id, component_id, quantity, ref)
    if action == "remove_component":
        return run(m.remove_component, part_id, component_id)
    if action == "set_level":
        return run(m.set_part_level, part_id, level or "")
    if action == "set_levels":
        return run(m.set_part_levels, levels, renamed)
    if action == "import_bom":
        def go():
            header, table = bom.table_from_rows(rows)
            return bom.run(m, header, table, _d(dry_run, True))
        return run(go)
    return run(m.positions_from_structure, part_id, position_id, levels, _d(dry_run, True))


def maintenance_parts(action: _choice(PARTS), ctx: Context, part_id: str | None = None,
                      part_number: str | None = None, name: str | None = None,
                      manufacturer: str | None = None, unit: str | None = None,
                      unit_cost: float | None = None, notes: str | None = None,
                      item_class_id: str | None = None, manufacturer_id: str | None = None,
                      location_id: str | None = None, quantity: float | None = None,
                      reason: str | None = None, on: DateText = None, reorder_point: float | None = None,
                      other_part_id: str | None = None,
                      relation: Literal["superseded_by", "interchangeable"] | None = None,
                      position_id: str | None = None, role: PartRole | None = None,
                      critical: bool | None = None, min_on_hand: float | None = None,
                      listing_id: str | None = None, component_id: str | None = None,
                      ref: Annotated[str | None, Field(description=(
                          "A reference designator or position-in-assembly label: 'B1' ('B1, B2' for 2)."))] = None,
                      level: str | None = None, levels: list[str] | None = None,
                      renamed: Annotated[dict[str, str] | None, Field(description=(
                          "set_levels: {old name: new name}; parts at a renamed level follow."))] = None,
                      rows: Annotated[list[dict[str, str]] | None, Field(description=(
                          "import_bom: [{'parent part number', 'part number', quantity?, nomenclature?, "
                          "'indenture level'?, manufacturer?, reference?}]; names matched loosely."))] = None,
                      dry_run: bool | None = None, lead_time_days: float | None = None,
                      service_level: float | None = None, repairable: bool | None = None,
                      turnaround_days: float | None = None,
                      clear: Annotated[list[Literal["unit_cost", "lead_time_days", "service_level",
                                                    "turnaround_days"]] | None,
                                       Field(description="update: numbers to take off the part.")] = None,
                      clear_reorder_point: bool | None = None,
                      counted: float | None = None, by: str | None = None,
                      counts: Annotated[list[dict[str, Any]] | None, Field(description=(
                          "count: a count sheet, rows {part_number or part_id, location or location_id, "
                          "counted, on, by}."))] = None) -> dict[str, Any]:
    """The parts catalogue (spares, and makes and models of equipment), stock at locations, and each
    position's parts list (its bill of materials, with critical spares). Supersession and
    interchangeable parts belong to the catalogue (link), not the parts list. Parts made of parts
    (product structure): guide topic structure."""
    m = m_for(ctx)
    if action in STRUCTURE_ACTIONS:
        return parts_structure(m, action, part_id, component_id, quantity, ref, level, levels, renamed, rows,
                               dry_run, position_id)
    if action == "create":
        return run(m.create_part, part_number, name, manufacturer or "", _d(unit, "each"), unit_cost,
                   notes or "", item_class_id, manufacturer_id)
    if action == "update":
        changes = {"name": name, "manufacturer": manufacturer, "unit": unit, "unit_cost": unit_cost,
                   "notes": notes, "lead_time_days": lead_time_days, "service_level": service_level,
                   "repairable": repairable, "turnaround_days": turnaround_days}
        changes = {k: v for k, v in changes.items() if v is not None} | {k: None for k in clear or []}
        return run(m.update_part, part_id, **changes)
    if action == "stock":
        return run(m.adjust_stock, part_id, location_id, quantity, reason or "", on)
    if action == "count":
        if counts:
            return run(m.count_stock_sheet, counts, dry_run is not False)
        if not (part_id and location_id) or counted is None:
            raise ToolError("action 'count' needs part_id, location_id and counted (or counts: a sheet).")
        return run(m.count_stock, part_id, location_id, counted, on, by or "", reason or "")
    if action == "reorder":
        if reorder_point is None and not clear_reorder_point:
            raise ToolError("action 'reorder' needs reorder_point (or clear_reorder_point true).")
        return run(m.set_reorder_point, part_id, location_id, None if clear_reorder_point else reorder_point)
    if action == "link":
        if relation == "superseded_by":
            return run(m.supersede_part, part_id, other_part_id)
        return run(m.mark_interchangeable, part_id, other_part_id)
    if action == "unlink":
        return run(m.unlink_parts, part_id, other_part_id, _d(relation, "interchangeable"))
    if action == "retire":
        return run(m.retire_part, part_id, reason or "")
    if action == "restore":
        return run(m.restore_part, part_id)
    if action == "add_to_position":
        return run(m.add_position_part, position_id, part_id, _d(role, "component"), _d(quantity, 1),
                   bool(critical), min_on_hand, notes or "")
    if action == "update_on_position":
        return run(m.update_position_part, listing_id, role, quantity, critical,
                   ... if min_on_hand is None else min_on_hand, notes)
    return run(m.remove_position_part, listing_id)
