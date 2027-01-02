"""``stores.<action>`` and ``store_data.<action>``: stock in its places, parts on order, and what the work coming
needs."""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from pydantic import Field

from backend.maintenance.mcp_tools.shared import DateText, m_for, run
from backend.maintenance.ops.failure_reports import report_by
from backend.maintenance.store_tables import STORE_DATA, STORES
from backend.mcp.auth import _caller
from backend.mcp_actions import choice as _choice


def maintenance_stores(
        action: _choice(STORES), ctx: Context, part_id: str | None = None, order_id: str | None = None,
        location_id: Annotated[str | None, Field(description="The store: a location's id.")] = None,
        store_id: Annotated[str | None, Field(description="The store to draw on: a location's id.")] = None,
        work_order_id: str | None = None, from_id: Annotated[str | None, Field(description="The store it leaves.")] = None,
        to_id: Annotated[str | None, Field(description="The store it goes to.")] = None,
        quantity: float | None = None, shelf: str | None = None, keep_up_to: float | None = None,
        reorder_point: float | None = None, supplier: str | None = None,
        reference: Annotated[str | None, Field(description="Your order number, or theirs.")] = None,
        expected: DateText = None, unit_cost: Annotated[float | None, Field(description="The price each.")] = None,
        set_unit_cost: bool | None = None, receipt_id: str | None = None, on: DateText = None, note: str | None = None,
        reason: str | None = None,
        clear: Annotated[list[Literal["shelf", "keep_up_to", "reorder_point", "expected", "unit_cost"]] | None, Field(
            description="What to empty.")] = None) -> dict[str, Any]:
    """The stores: stock moved between them, a part's shelf and levels, which store a place or a job draws on, a
    job's planned parts, and parts on order. Reads: store_data. How-to: guide topic stores."""
    m = m_for(ctx)
    m.signed_in_as = report_by(None, _caller(ctx))
    given = {k: v for k, v in {"shelf": shelf, "keep_up_to": keep_up_to, "reorder_point": reorder_point,
                               "expected": expected, "unit_cost": unit_cost}.items() if v is not None}
    emptied = {k: "" if k == "shelf" else None for k in clear or ()}
    levels = {k: v for k, v in {**given, **emptied}.items() if k in ("shelf", "keep_up_to", "reorder_point")}
    ordered = {k: v for k, v in {**given, **emptied}.items() if k in ("expected", "unit_cost")}
    if action == "move":
        return run(m.move_stock, part_id, from_id, to_id, quantity, on, reason or "")
    if action == "set_levels":
        return run(m.set_stock_levels, part_id, location_id, **levels)
    if action == "set_place_store":
        return run(m.set_place_store, location_id, store_id)
    if action == "set_job_store":
        return run(m.set_job_store, work_order_id, store_id)
    if action == "plan_part":
        return run(m.plan_job_part, work_order_id, part_id, quantity)
    if action == "order":
        return run(m.place_part_order, part_id, location_id, quantity, supplier or "", reference or "", expected,
                   unit_cost, note or "", on)
    if action == "update_order":
        return run(m.update_part_order, order_id, quantity=quantity, location_id=location_id, supplier=supplier,
                   reference=reference, note=note, **ordered)
    if action == "receive":
        return run(m.receive_part_order, order_id, quantity, on, ... if unit_cost is None else unit_cost, note or "",
                   bool(set_unit_cost))
    if action == "undo_receipt":
        return run(m.undo_part_receipt, order_id, receipt_id)
    return run(m.cancel_part_order, order_id, reason or "")


def maintenance_store_data(
        action: _choice(STORE_DATA), ctx: Context,
        days: Annotated[int | None, Field(description="How far ahead to look, 1 to 365 days.")] = None,
        status: Literal["open", "closed"] | None = None, part_id: str | None = None, location_id: str | None = None,
        work_order_id: str | None = None,
        subject_id: Annotated[str | None, Field(description="A position's id or a location's.")] = None,
        package_id: str | None = None) -> dict[str, Any]:
    """Read the stores: stock and what's free, whether it runs out, what to buy, and parts on order."""
    m = m_for(ctx)
    if action == "stock":
        return run(m.stores, part_id, location_id)
    if action == "run_out":
        return run(m.run_out, days)
    if action == "to_buy":
        return run(m.to_buy, days)
    if action == "orders":
        return {"orders": run(m.part_orders, status, part_id, location_id)}
    if action == "job":
        return run(m.job_parts, work_order_id)
    if action == "place":
        return run(m.place_store, location_id)
    return run(m.visits_short, subject_id, package_id)
