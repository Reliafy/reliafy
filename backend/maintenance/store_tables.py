"""The maintenance tool's actions on the stores (stock_places.py, part_orders.py, part_needs.py): what each
takes, and its text. Kept beside the other areas' tables (mcp_tables.py), which reads them from here."""

from __future__ import annotations

STORES: dict[str, tuple[str, str, str]] = {
    "move": ("part_id from_id to_id quantity", "on reason", """Stock from one store to another in one step: not a
        use of the part."""),
    "set_levels": ("part_id location_id", "shelf keep_up_to reorder_point clear", """How a part is kept at a store:
        shelf (text: a rack, a bin), the number to keep up to when buying, the reorder point. Left out stays;
        clear names those to empty."""),
    "set_place_store": ("location_id", "store_id", """The store the assets at a place, and in the places inside it,
        draw their parts from. store_id left out: none set here."""),
    "set_job_store": ("work_order_id", "store_id", """The store a job's parts come from; left out: the usual one for
        where it is."""),
    "plan_part": ("work_order_id part_id", "quantity", """How many of a part a job is planned to use, whatever its
        tasks say, or a part they don't name (a repair's). 0: none; left out: back to what its tasks say."""),
    "order": ("part_id location_id quantity", "supplier reference expected unit_cost note on", """Note that parts
        have been ordered for a store. It writes to nobody and approves no spending."""),
    "update_order": ("order_id", "quantity location_id supplier reference expected unit_cost note clear", """Change
        an order still to come: quantity at least what has arrived; clear: expected, unit_cost."""),
    "receive": ("order_id", "quantity on unit_cost set_unit_cost note", """An order into its store's stock: all that's
        to come, or quantity of it. unit_cost: the price paid. When it isn't the part's cost, cost_offer says so;
        set_unit_cost true makes it the part's cost: ask the user first."""),
    "undo_receipt": ("order_id", "receipt_id", """Take back a receipt made by mistake (left out: the last): out of
        stock, and still to come."""),
    "cancel_order": ("order_id", "reason", "What hasn't arrived isn't coming; what has stays in stock."),
}

STORE_DATA: dict[str, tuple[str, str, str]] = {
    "stock": ("", "part_id location_id", """Every part in every store (or one of either): on_hand, needed (by
        open jobs), free, short, on_order, shelf, reorder_point, keep_up_to, value; location null: needed by a job with
        no store chosen, or kept nowhere."""),
    "run_out": ("", "days", """Will the stores run out? The parts short for open jobs and the visits due in the next
        days (1 to 365, 30 if left out): first day, how many, for which. no_store: work with no store to look in."""),
    "to_buy": ("", "days", """What to buy and how many, counting what's on order and what the work in the next days
        needs: up to keep_up_to, else back to the reorder point."""),
    "orders": ("", "status part_id location_id", "Parts on order, soonest first (status: open or closed)."),
    "job": ("work_order_id", "", "A job's planned parts, what's been used, and what its store is short of."),
    "place": ("location_id", "", "The store a place draws on, and whether it's set there or above."),
    "visits_short": ("", "subject_id package_id", """The visits in the next year of an asset's or place's plan, or of
        one package, that will find a part short."""),
}

#: Creates and what undoes each, deletes and what names them, as apply.py lists the other areas'.
CREATES = {"stores.order": ("stores.cancel_order", "order_id")}
DELETES = {"stores.cancel_order": "order_id"}
MOVES = {
    "stores.move": lambda a, r: {"do": "stores.move", "args": {
        "part_id": a.get("part_id"), "from_id": a.get("to_id"), "to_id": a.get("from_id"),
        "quantity": a.get("quantity")}},
    "stores.receive": lambda a, r: {"do": "stores.undo_receipt", "args": {
        "order_id": a.get("order_id"), "receipt_id": r.get("receipt_id")}},
}
#: About a job, so refused while work orders are off.
WORK_MANAGEMENT = frozenset({"stores.set_job_store", "stores.plan_part", "store_data.job"})
#: Not in the maintenance tool's listing (its action list is full): guide topic stores names them.
GUIDE_ONLY = frozenset({*(f"stores.{name}" for name in STORES), *(f"store_data.{name}" for name in STORE_DATA)})
