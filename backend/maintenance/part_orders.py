"""Parts on order: what has been ordered, from whom, for which store and when it's expected (Dec 2026).

An order is one part for one store: a note of what's on its way, not a purchase order. Nothing here approves
spending or writes to a supplier. What arrives is received, all of it or some, and goes into the store's
stock in the same event; the rest can be changed, or cancelled.

New events (older logs replay unchanged):

* ``part_order.placed {id, part_id, location_id, quantity, supplier, reference, expected, unit_cost, note, on,
  by, by_name}``
* ``part_order.changed {id, changes, on, by}``: any of the fields above but the part.
* ``part_order.received {id, receipt_id, part_id, location_id, quantity, received_before, unit_cost, note, on,
  by, by_name, reason}``: into stock and onto the order at once. ``received_before`` is how many had arrived
  when the person looked: the projector takes the receipt only while that still holds, so two people
  receiving the same delivery at the same moment book it once.
* ``part_order.receipt_undone {id, receipt_id, on, by, reason}``: a receipt made by mistake comes back out of
  stock and is owed on the order again.
* ``part_order.cancelled {id, on, by, reason}``: what hadn't arrived isn't coming.

A price paid is kept on its receipt. The part's own cost stays what people set: a different price is offered
(``cost_offer``), and changes it only when the person says so.
"""

from __future__ import annotations

from backend.maintenance.core import limits as _limits
from backend.maintenance.core.errors import Changed, Invalid
from backend.maintenance.core.helpers import _day, _number, _text
from backend.maintenance.core.limits import MAX_AMOUNT
from backend.maintenance.projectors.records import _stock_adjusted, stock_id
from backend.maintenance.store import GraphStore, new_id

#: An order's states, in the order it goes through them.
OPEN, PART, RECEIVED, CANCELLED = "on_order", "part_received", "received", "cancelled"
FIELDS = ("supplier", "reference", "note")

# ---- the projectors ------------------------------------------------------------------


def _placed(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "PartOrder", {
        "quantity": p["quantity"], "received": 0.0, "supplier": p.get("supplier") or "",
        "reference": p.get("reference") or "", "expected": p.get("expected"), "unit_cost": p.get("unit_cost"),
        "note": p.get("note") or "", "placed": p["on"], "by": p.get("by"), "by_name": p.get("by_name") or "",
        "receipts": [], "cancelled": None})
    s.put_edge(org, "ORDER_OF", p["id"], p["part_id"])
    s.put_edge(org, "COMES_TO", p["id"], p["location_id"])


def _changed(s: GraphStore, org: str, p: dict) -> None:
    changes = dict(p["changes"])
    store = changes.pop("location_id", None)
    if store:
        for old in s.out(org, p["id"], "COMES_TO"):
            s.delete_edge(org, "COMES_TO", p["id"], old["id"])
        s.put_edge(org, "COMES_TO", p["id"], store)
    s.patch_node(org, p["id"], {**changes, "changed": p.get("on")})


def _received(s: GraphStore, org: str, p: dict) -> None:
    order = s.node(org, p["id"])
    if order.get("cancelled") or order["received"] != p["received_before"]:
        return  # somebody received (or cancelled) it first
    s.patch_node(org, p["id"], {
        "received": round(order["received"] + p["quantity"], 6),
        "receipts": [*order["receipts"], {k: p.get(k) for k in (
            "receipt_id", "quantity", "location_id", "unit_cost", "note", "on", "by", "by_name")}]})
    _stock_adjusted(s, org, {k: p.get(k) for k in ("part_id", "location_id", "on", "reason")} | {"delta": p["quantity"]})


def _receipt_undone(s: GraphStore, org: str, p: dict) -> None:
    order = s.node(org, p["id"])
    line = next((r for r in order["receipts"] if r["receipt_id"] == p["receipt_id"] and not r.get("undone")), None)
    if line is None:
        return
    s.patch_node(org, p["id"], {
        "received": round(order["received"] - line["quantity"], 6),
        "receipts": [{**r, "undone": p["on"]} if r is line else r for r in order["receipts"]]})
    part = s.out(org, p["id"], "ORDER_OF")[0]["id"]
    _stock_adjusted(s, org, {"part_id": part, "location_id": line["location_id"], "delta": -line["quantity"],
                             "on": p["on"], "reason": p.get("reason") or ""})
    sid = stock_id(part, line["location_id"])
    moves = s.node(org, sid)["moves"]
    s.patch_node(org, sid, {"moves": [*moves[:-1], {**moves[-1], "undone": p["receipt_id"]}]})


def _cancelled(s: GraphStore, org: str, p: dict) -> None:
    order = s.node(org, p["id"])
    if not order.get("cancelled") and order["received"] < order["quantity"]:
        s.patch_node(org, p["id"], {"cancelled": {"on": p["on"], "reason": p.get("reason") or "", "by": p.get("by"),
                                                  "quantity": round(order["quantity"] - order["received"], 6)}})


PROJECTORS = {"part_order.placed": _placed, "part_order.changed": _changed, "part_order.received": _received,
              "part_order.receipt_undone": _receipt_undone, "part_order.cancelled": _cancelled}

# ---- reading one ---------------------------------------------------------------------------


def to_come(order: dict) -> float:
    """How many of an order are still on their way."""
    return 0.0 if order.get("cancelled") else round(max(0.0, order["quantity"] - order["received"]), 6)


def status_of(order: dict) -> str:
    if order.get("cancelled"):
        return CANCELLED
    if order["received"] >= order["quantity"]:
        return RECEIVED
    return PART if order["received"] else OPEN


class PartOrderOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: parts on order."""

    def _order_view(self, order: dict, part: dict, store: dict) -> dict:
        left = to_come(order)
        return {
            "id": order["id"], "part": {k: part.get(k) for k in ("id", "part_number", "name", "unit", "unit_cost")},
            "location": {"id": store["id"], "name": store["name"], "retired": bool(store.get("retired"))},
            **{k: order.get(k) for k in ("quantity", "received", "supplier", "reference", "expected", "unit_cost",
                                         "note", "placed", "by_name", "receipts", "cancelled")},
            "to_come": left, "status": status_of(order),
            "late": bool(left and order.get("expected") and order["expected"] < self.today())}

    def part_orders(self, status: str | None = None, part_id: str | None = None,
                    location_id: str | None = None) -> list[dict]:
        """The orders, soonest expected first, those with no date after, and then the ones that are done,
        newest first. status: ``open`` (something still to come) or ``closed``."""
        if status not in (None, "", "open", "closed"):
            raise Invalid("status is open or closed; leave it out for both.")
        nodes = self.s.nodes(self.org, "PartOrder")
        if not nodes:
            return []
        part_of, store_of = dict(self.s.pairs(self.org, "ORDER_OF")), dict(self.s.pairs(self.org, "COMES_TO"))
        known: dict[str, dict] = {}

        def named(nid: str) -> dict:
            if nid not in known:
                known[nid] = self.s.node(self.org, nid) or {"id": nid, "name": "?"}
            return known[nid]

        rows = []
        for o in nodes:
            pid, lid, left = part_of[o["id"]], store_of[o["id"]], to_come(o)
            if (status and (status == "open") != bool(left)) or (part_id and pid != part_id) or \
                    (location_id and lid != location_id):
                continue
            rows.append(self._order_view(o, named(pid), named(lid)))
        waiting = sorted((r for r in rows if r["to_come"]),
                         key=lambda r: (r["expected"] or "9999", r["placed"], r["id"]))
        done = sorted((r for r in rows if not r["to_come"]), key=lambda r: (r["placed"], r["id"]), reverse=True)
        return waiting + done

    def part_order(self, order_id: str) -> dict:
        order = self._get(order_id, "PartOrder")
        return self._order_view(order, self.s.out(self.org, order_id, "ORDER_OF")[0],
                                self.s.out(self.org, order_id, "COMES_TO")[0])

    # ---- changes ----------------------------------------------------------------------

    def _order_fields(self, given: dict) -> dict:
        out: dict = {}
        for key in FIELDS:
            if given.get(key) is not None:
                out[key] = _text(given[key], key)
        if "expected" in given:
            out["expected"] = _day(given["expected"], "expected date") if given["expected"] else None
        if "unit_cost" in given:
            out["unit_cost"] = self._amount(given["unit_cost"], "price each")
        return out

    @staticmethod
    def _order_quantity(quantity) -> float:
        qty = _number(quantity, "quantity", 0, MAX_AMOUNT)
        if qty <= 0:
            raise Invalid("The quantity must be more than 0.")
        return qty

    def place_part_order(self, part_id: str, location_id: str, quantity, supplier="", reference="", expected=None,
                         unit_cost=None, note="", on=None) -> dict:
        """Note that a part has been ordered for a store: how many, from whom, their reference, when it's
        expected and the price each."""
        self._live_part(part_id)
        self._store_place(location_id)
        self._quota("PartOrder", _limits.MAX_PART_ORDERS, what="orders for parts")
        oid = new_id()
        self._emit("part_order.placed", {
            "id": oid, "part_id": part_id, "location_id": location_id, "quantity": self._order_quantity(quantity),
            **self._order_fields({"supplier": supplier, "reference": reference, "note": note, "expected": expected,
                                  "unit_cost": unit_cost}),
            "on": _day(on, today=self.today()), **self._signed_by()})
        return self.part_order(oid)

    def _still_coming(self, order_id: str) -> dict:
        order = self._get(order_id, "PartOrder")
        if not to_come(order):
            raise Invalid("This order was cancelled." if order.get("cancelled") else "All of this order has arrived.")
        return order

    def update_part_order(self, order_id: str, **changes) -> dict:
        """Change an order that's still to come: quantity (at least what has arrived), store, supplier,
        reference, expected date, price or note."""
        order = self._still_coming(order_id)
        out = self._order_fields(changes)
        if changes.get("quantity") is not None:
            out["quantity"] = self._order_quantity(changes["quantity"])
            if out["quantity"] < order["received"]:
                raise Invalid(f"{order['received']:g} have arrived already: the quantity can't be less than that.")
        out = {k: v for k, v in out.items() if v != order.get(k)}
        store = changes.get("location_id")
        if store and store != self.s.out(self.org, order_id, "COMES_TO")[0]["id"]:
            out["location_id"] = self._store_place(store)["id"]
        if out:
            self._emit("part_order.changed", {"id": order_id, "changes": out, "on": self.today(), "by": self.actor})
        return self.part_order(order_id)

    def receive_part_order(self, order_id: str, quantity=None, on=None, unit_cost=..., note="",
                           set_unit_cost: bool = False, received_before=None) -> dict:
        """Receive an order into its store's stock: all that's still to come, or ``quantity`` of it.
        ``unit_cost``: the price paid (left out: the order's). When that isn't the part's cost each, the
        answer's ``cost_offer`` says both; ``set_unit_cost`` makes it the part's cost. ``received_before``:
        how many had arrived when the person looked, refused when that has moved on."""
        with self.s.exclusive():
            order = self._still_coming(order_id)
            if received_before is not None and received_before != order["received"]:
                raise Changed(f"Somebody has received some of this order already: {order['received']:g} of "
                              f"{order['quantity']:g} have arrived. Look at it again.")
            left = to_come(order)
            qty = left if quantity in (None, "") else self._order_quantity(quantity)
            if qty > left:
                raise Invalid(f"Only {left:g} of this order are still to come. If more arrived, change the order's "
                              "quantity first.")
            part = self._live_part(self.s.out(self.org, order_id, "ORDER_OF")[0]["id"])
            store = self.s.out(self.org, order_id, "COMES_TO")[0]
            if store.get("retired"):
                raise Invalid(f"{store['name']} has been retired: change the store on the order first.")
            price = order.get("unit_cost") if unit_cost is ... else self._amount(unit_cost, "price each")
            receipt = new_id()
            said = ", ".join(x for x in (order.get("supplier"), order.get("reference")) if x)
            self._emit("part_order.received", {
                "id": order_id, "receipt_id": receipt, "part_id": part["id"], "location_id": store["id"],
                "quantity": qty, "received_before": order["received"], "unit_cost": price, "note": _text(note, "note"),
                "on": _day(on, today=self.today()), **self._signed_by(),
                "reason": f"received on order{f' ({said})' if said else ''}"[:200]})
            out = self.part_order(order_id)
            if not any(r["receipt_id"] == receipt for r in out["receipts"]):
                raise Changed("Somebody received this order at the same moment, so nothing more was put into stock. "
                              "Look at it again.")
            offer = None
            if price is not None and price != part.get("unit_cost"):
                offer = {"cost_now": part.get("unit_cost"), "price": price, "set": bool(set_unit_cost)}
                if set_unit_cost:
                    self._emit("part.updated", {"id": part["id"], "changes": {"unit_cost": price}})
                    out = self.part_order(order_id)
        return {**out, "receipt_id": receipt, "cost_offer": offer}

    def undo_part_receipt(self, order_id: str, receipt_id: str | None = None) -> dict:
        """Take back a receipt made by mistake (left out: the last one): its parts come out of stock, and
        they're still to come on the order."""
        with self.s.exclusive():
            order = self._get(order_id, "PartOrder")
            live = [r for r in order["receipts"] if not r.get("undone")]
            line = next((r for r in live if r["receipt_id"] == receipt_id), None) if receipt_id else (live or [None])[-1]
            if line is None:
                raise Invalid("There's no receipt like that to take back on this order.")
            part = self.s.out(self.org, order_id, "ORDER_OF")[0]["id"]
            held = (self.s.node(self.org, stock_id(part, line["location_id"])) or {}).get("quantity", 0)
            if held < line["quantity"]:
                raise Invalid(f"{line['quantity']:g} were received and only {held:g} are left there, so some have been "
                              "used or moved. Put them back first, or record a stock count.")
            self._emit("part_order.receipt_undone", {"id": order_id, "receipt_id": line["receipt_id"],
                                                     "on": self.today(), "by": self.actor,
                                                     "reason": "receipt taken back"})
        return self.part_order(order_id)

    def cancel_part_order(self, order_id: str, reason="") -> dict:
        """What hasn't arrived isn't coming. What has stays in stock."""
        self._still_coming(order_id)
        self._emit("part_order.cancelled", {"id": order_id, "on": self.today(), "by": self.actor,
                                            "reason": _text(reason, "reason")})
        return self.part_order(order_id)
