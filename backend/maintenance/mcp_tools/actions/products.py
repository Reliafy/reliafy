"""``products.<action>``: design trees, and the items built from them.
"""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from pydantic import Field

from backend.maintenance.mcp_helpers import _d
from backend.maintenance.mcp_tables import PRODUCTS
from backend.maintenance.mcp_tools.shared import m_for, run
from backend.mcp.auth import _caller
from backend.mcp.context import _db, _reader
from backend.mcp_actions import choice as _choice


def maintenance_products(
        action: _choice(PRODUCTS), ctx: Context, name: str | None = None, part_number: str | None = None,
        part_id: Annotated[str | None, Field(description=(
            "A catalogue part's id. declare: 'none' takes the product's part off."))] = None,
        rev: Annotated[str | None, Field(description="A revision label (text, e.g. 'C').")] = None,
        description: str | None = None, position_id: str | None = None,
        product_id: Annotated[str | None, Field(description=(
            "A product's id: its design's top position (maintenance list.products)."))] = None,
        serial: str | None = None,
        on: Annotated[str | None, Field(description=(
            "build: the day it was built ('2025-06-02', '2025-06' or '2025'); ages count from it."))] = None,
        date_unknown: Annotated[bool | None, Field(description=(
            "build: true when nobody knows when it was built (instead of on)."))] = None,
        dry_run: Annotated[bool | None, Field(description="build: only list what it would make (default true).")]
        = None, items: list[str] | None = None, changes: list[str] | None = None, apply_id: str | None = None,
        note: str | None = None,
        spread_from: Annotated[str | None, Field(description=(
            "apply: spread the new tasks' first dates over the items from this date, evenly across each "
            "interval (left out: each starts today)."))] = None,
        kind: Annotated[Literal["group", "model", "task", "mission"] | None, Field(description=(
            "follow_design: what the copy is."))] = None, copy_id: str | None = None) -> dict[str, Any]:
    """Products (what the user designs and builds): a product is a design tree (its functional
    hierarchy) with its part (the bill of materials); items are built from it by serial. Read with
    maintenance get.product / get.design_rollup and list.products / product_items / items_overview.
    How-to: maintenance guide topic products."""
    m = m_for(ctx)
    if action == "create":
        return run(m.create_product, name, part_number or "", rev or "", description or "", part_id)
    if action == "declare":
        return run(m.declare_design, position_id, part_id, rev)
    if action == "clear":
        return run(m.clear_design, product_id)
    if action == "changes":
        return run(m.design_changes, product_id)
    if action == "apply":
        return run(m.apply_design, product_id, items, changes, rev, _d(dry_run, True), spread_from)
    if action == "undo":
        return run(m.undo_apply, apply_id)
    if action == "revise":
        return run(m.new_revision, product_id, rev, note or "")
    if action == "follow_design" and kind != "mission":
        return run(m.follow_design, kind or "", copy_id, _d(dry_run, True))
    from backend.maintenance import built_missions

    reader = _reader(_caller(ctx))
    if action == "follow_design":
        return run(built_missions.follow_mission, m, _db(), reader.read_owners, reader.hidden, copy_id,
                   _d(dry_run, True))
    return run(built_missions.build_item, m, _db(), reader.read_owners, reader.hidden, product_id, serial, rev,
               name, _d(dry_run, True), on, bool(date_unknown), True)
