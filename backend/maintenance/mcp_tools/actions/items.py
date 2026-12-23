"""``items.<action>``: an item's details, dates, cost, class attributes and placement.
"""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from pydantic import Field

from backend.maintenance.mcp_tables import ITEMS
from backend.maintenance.mcp_tools.shared import (
    AppendNote, DateText, ItemDate, ReplacementCost, WholeNote, m_for, none_is_null,
    run,
)
from backend.mcp_actions import choice as _choice


def maintenance_items(action: _choice(ITEMS), ctx: Context, item_id: str | None = None,
                      name: str | None = None, serial: str | None = None, part_number: str | None = None,
                      manufacturer: str | None = None, model: str | None = None,
                      notes: WholeNote = None, append_note: AppendNote = None,
                      nameplate: Annotated[dict[str, str] | None, Field(description=(
                          "Other fields from the nameplate, as label: value (e.g. {'Capacity': '315 L', "
                          "'Element': '3.6 kW', 'Year': '2019'}). Merged into what's there; a value of '' "
                          "removes that field."))] = None,
                      purchase_date: ItemDate = None, in_service_date: ItemDate = None,
                      manufacture_date: ItemDate = None, replacement_cost: ReplacementCost = None,
                      warranty: Annotated[dict[str, Any] | None, Field(description=(
                          "{ends_on: date, terms?: text, coverage?: what it covers, registration_required?: "
                          "bool, registered?: bool, register_by?: date}. Replaces the whole warranty."))] = None,
                      clear: Annotated[list[Literal["purchase_date", "in_service_date", "manufacture_date",
                                                    "replacement_cost", "warranty"]] | None,
                                       Field(description="Details to remove.")] = None,
                      location_id: str | None = None, on: DateText = None,
                      part_id: Annotated[str | None, Field(description=(
                          "The catalogue part (make and model); 'none' unlinks it."))] = None,
                      values: Annotated[dict[str, Any] | None, Field(description=(
                          "{attribute name: value}, e.g. {'Flow': 45, 'Head': '32 m', 'Shaft seal': "
                          "'mechanical seal'}. Numbers in the attribute's unit (convert first); '' or "
                          "null clears one."))] = None,
                      reason: str | None = None,
                      until: Annotated[str | None, Field(description=(
                          "out_of_service: the return date (none: open-ended)."))] = None,
                      start: Annotated[str | None, Field(description=(
                          "out_of_service: the first day out (default today)."))] = None,
                      dates: Annotated[Literal["keep", "carry_on", "restart"] | None, Field(description=(
                          "in_service: every task's date: keep (default: one that came due is due now), carry_on (the "
                          "time out doesn't count) or restart (those that came due: due the day it's back)."))] = None,
                      task_dates: Annotated[dict[str, str] | None, Field(description=(
                          "in_service: {task_id: keep | carry_on | restart} for the ones that differ."))] = None) -> dict[str, Any]:
    """Items: the physical, serial-numbered things. Their details, nameplate, dates, warranty and
    attributes, which catalogue part (make and model) they are, and where an unfitted one is. To
    fit, remove or move one: maintenance fitments.… The nameplate flow is in maintenance guide topic
    register. Say what you read from a plate and what you couldn't."""
    m = m_for(ctx)
    if action == "create":
        def go():
            details = {k: v for k, v in (("purchase_date", purchase_date), ("in_service_date", in_service_date),
                                         ("manufacture_date", manufacture_date),
                                         ("replacement_cost", replacement_cost), ("warranty", warranty))
                       if v is not None}
            made = m.create_item(name, serial or "", part_number or "", manufacturer or "", notes or "",
                                 model or "", nameplate, none_is_null(part_id), **details)
            if location_id:
                m.place_item(made["id"], location_id, on)
            return m.item(made["id"])
        return run(go)
    if action == "retire":
        return run(m.retire_item, item_id, reason or "")
    if action == "restore":
        return run(m.restore_item, item_id)
    if action == "out_of_service":
        return run(m.take_out_of_service, item_id, reason, until, start)
    if action == "in_service":
        return run(m.return_to_service, item_id, dates, task_dates)
    if action == "update":
        details = {k: v for k, v in (("purchase_date", purchase_date), ("in_service_date", in_service_date),
                                     ("manufacture_date", manufacture_date),
                                     ("replacement_cost", replacement_cost), ("warranty", warranty))
                   if v is not None}
        details |= {k: None for k in clear or []}
        return run(m.update_item, item_id, nameplate, append_note,
                   **{k: v for k, v in (("name", name), ("serial", serial), ("part_number", part_number),
                                        ("manufacturer", manufacturer), ("model", model), ("notes", notes))
                      if v is not None}, **details)
    if action == "place":
        return run(m.place_item, item_id, location_id, on)
    if action == "set_part":
        return run(m.set_item_part, item_id, none_is_null(part_id))
    return run(m.set_item_attributes, item_id, values)
