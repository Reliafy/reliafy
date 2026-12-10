"""``locations.<action>``: the physical places.
"""
from typing import Annotated, Any

from mcp.server.mcpserver import Context
from pydantic import Field

from backend.maintenance.mcp_tables import LOCATIONS
from backend.maintenance.mcp_tools.shared import m_for, run
from backend.mcp_actions import choice as _choice


def maintenance_locations(action: _choice(LOCATIONS), ctx: Context, location_id: str | None = None,
                          name: str | None = None, parent_id: str | None = None,
                          description: str | None = None, move_to_top_level: bool | None = None,
                          reason: str | None = None, cascade: bool | None = None,
                          dry_run: bool | None = None,
                          design_of: Annotated[str | None, Field(description=(
                              "create: a product's id (its design's top position)."))] = None) -> dict[str, Any]:
    """Locations: the physical tree (sites, areas, buildings, rooms, substations, stores), separate
    from the positions (the functional tree). Positions get a location_id; unfitted items are placed
    at one (maintenance items.place)."""
    m = m_for(ctx)
    if action == "create":
        return run(m.create_location, name, parent_id, description or "", design_of)
    if action == "retire":
        return run(m.retire_location, location_id, reason or "", bool(cascade), bool(dry_run))
    if action == "restore":
        return run(m.restore_location, location_id, bool(cascade))
    kwargs = {k: v for k, v in (("name", name), ("description", description)) if v is not None}
    if parent_id or move_to_top_level:
        kwargs["parent_id"] = None if move_to_top_level else parent_id
    return run(m.update_location, location_id, **kwargs)
