"""Where parts are kept: moving them between stores, a part's shelf and how many to keep up to, and which
store a job's parts come from (Dec 2026).

A **store** is any location parts are kept at: one with stock, a reorder point, a level or a shelf, one a
place is set to use, or one an order is coming to. Which store a job draws on: the one chosen on the job, else
the only store there is, else the one set for the place the work is at (or the nearest place it's inside of
that has one), else none, and the job's parts are listed with no store.

New events (older logs replay unchanged):

* ``stock.moved {id, part_id, from_id, to_id, quantity, on, out_reason, in_reason}``: out of one store and
  into another in one step. The projector does nothing when the first store no longer holds that many, so two
  people moving the last ones at the same moment move them once. Both stores' moves say ``moved``: a move
  isn't use.
* ``stock.kept {part_id, location_id, changes: {shelf?, keep_up_to?}, on}``: where on the shelves a part is in
  a store, and the number to order up to.
* ``location.store_set {id, store_id, on}``: the store the assets at a place draw on (null: none).
* ``work_order.store_set {id, store_id, on}``: the store chosen on a job (null: as it would be otherwise).
* ``work_order.part_planned {id, part_id, quantity, on, by}``: how many of a part this job is planned to
  use, whatever its tasks say (0: none; null: as its tasks say).
"""

from __future__ import annotations

from backend.maintenance.core.errors import Changed, Invalid
from backend.maintenance.core.helpers import _day, _number, _text
from backend.maintenance.core.limits import MAX_AMOUNT
from backend.maintenance.projectors.records import _stock_adjusted, stock_id
from backend.maintenance.store import GraphStore, new_id

MAX_SHELF = 60
MAX_PLANNED_PARTS = 100

# ---- the projectors ------------------------------------------------------------------


def _tag_move(s: GraphStore, org: str, part_id: str, location_id: str, tag: dict) -> None:
    """Put ``tag`` on the move just written to a part's stock at a store."""
    sid = stock_id(part_id, location_id)
    moves = list(s.node(org, sid).get("moves") or [])
    s.patch_node(org, sid, {"moves": [*moves[:-1], {**moves[-1], **tag}]})


def _stock_moved(s: GraphStore, org: str, p: dict) -> None:
    held = s.node(org, stock_id(p["part_id"], p["from_id"]))
    if held is None or held["quantity"] < p["quantity"]:
        return  # somebody took them first
    for at, other, delta, reason in ((p["from_id"], p["to_id"], -p["quantity"], p.get("out_reason")),
                                     (p["to_id"], p["from_id"], p["quantity"], p.get("in_reason"))):
        _stock_adjusted(s, org, {"part_id": p["part_id"], "location_id": at, "delta": delta, "on": p["on"],
                                 "reason": reason or ""})
        _tag_move(s, org, p["part_id"], at, {"moved": p["id"], "other_id": other})


def _stock_kept(s: GraphStore, org: str, p: dict) -> None:
    sid = stock_id(p["part_id"], p["location_id"])
    if s.node(org, sid) is None:
        s.put_node(org, sid, "Stock", {"quantity": 0.0, "reorder_point": None, "moves": []})
        s.put_edge(org, "OF", sid, p["part_id"])
        s.put_edge(org, "AT", sid, p["location_id"])
    s.patch_node(org, sid, p["changes"])


def _place_store_set(s: GraphStore, org: str, p: dict) -> None:
    for store in s.out(org, p["id"], "DRAWS_ON"):
        s.delete_edge(org, "DRAWS_ON", p["id"], store["id"])
    if p.get("store_id"):
        s.put_edge(org, "DRAWS_ON", p["id"], p["store_id"])


def _job_store_set(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"parts_store": p.get("store_id")})


def _part_planned(s: GraphStore, org: str, p: dict) -> None:
    planned = dict(s.node(org, p["id"]).get("planned_parts") or {})
    planned.pop(p["part_id"], None)
    if p.get("quantity") is not None:
        planned[p["part_id"]] = p["quantity"]
    s.patch_node(org, p["id"], {"planned_parts": planned})


PROJECTORS = {"stock.moved": _stock_moved, "stock.kept": _stock_kept, "location.store_set": _place_store_set,
              "work_order.store_set": _job_store_set, "work_order.part_planned": _part_planned}

# ---- which store ---------------------------------------------------------------------------


class StoreFinder:
    """The workspace's stores, and which of them work somewhere draws on. Read once for one answer."""

    def __init__(self, m):
        self.m = m
        places = {x["id"]: x for x in m.s.nodes(m.org, "Location") if not x.get("retired")}
        self.places = places
        self.parent = {a: b for a, b in m.s.pairs(m.org, "PART_OF") if a in places}
        self.set_for = {a: b for a, b in m.s.pairs(m.org, "DRAWS_ON") if b in places}
        held = {st["id"] for st in m.s.nodes(m.org, "Stock") if keeps(st)}
        ids = {loc for sid, loc in m.s.pairs(m.org, "AT") if sid in held} | set(self.set_for.values())
        ids |= {o["location"]["id"] for o in m.part_orders("open")}
        self.stores = {i: places[i] for i in ids if i in places}
        self.only = next(iter(self.stores)) if len(self.stores) == 1 else None
        self._at: dict[str, tuple[str | None, str | None]] = {}

    def brief(self, store_id: str | None) -> dict | None:
        node = self.places.get(store_id or "")
        return node and {"id": node["id"], "name": node["name"]}

    def of_place(self, place_id: str | None) -> str | None:
        """The store set for a place, or for the nearest one it's inside of."""
        seen: set = set()
        while place_id and place_id not in seen:
            if place_id in self.set_for:
                return self.set_for[place_id]
            seen.add(place_id)
            place_id = self.parent.get(place_id)
        return None

    def at(self, subject: dict | None) -> tuple[str | None, str | None]:
        """(the store, how it was found: only | place | None) for work on a position, item or place."""
        if self.only:
            return self.only, "only"
        if subject is None or not self.set_for:
            return None, None
        if subject["id"] not in self._at:
            area = self.m._wo_area(subject)
            store = self.of_place(area["id"] if area else None)
            self._at[subject["id"]] = (store, "place" if store else None)
        return self._at[subject["id"]]

    def of_job(self, wo: dict, subject: dict | None) -> tuple[str | None, str | None]:
        """As :meth:`at`, a store chosen on the job first."""
        if wo.get("parts_store") in self.places:
            return wo["parts_store"], "chosen"
        return self.at(subject)


def keeps(stock: dict) -> bool:
    """Whether a stock record says something is kept there (one left at nothing doesn't make a store)."""
    return bool(stock.get("quantity")) or stock.get("reorder_point") is not None or \
        stock.get("keep_up_to") is not None or bool(stock.get("shelf"))


class StockPlaceOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: where parts are kept."""

    def _store_place(self, location_id: str) -> dict:
        """A location parts can be kept at: in use, and no part of a product's design."""
        loc = self._live_location(location_id)
        self._guard_design_location(loc, "stock")
        return loc

    def move_stock(self, part_id: str, from_id: str, to_id: str, quantity, on=None, reason="") -> dict:
        """Move a part's stock from one store to another, in one step."""
        pt = self._live_part(part_id)
        here, there = self._get(from_id, "Location"), self._store_place(to_id)
        if from_id == to_id:
            raise Invalid("Choose two different stores.")
        qty = _number(quantity, "quantity", 0, MAX_AMOUNT)
        if qty <= 0:
            raise Invalid("The quantity must be more than 0.")
        day = _day(on, today=self.today())
        why = _text(reason, "reason")[:200]
        with self.s.exclusive():
            held = (self.s.node(self.org, stock_id(part_id, from_id)) or {}).get("quantity", 0)
            if held < qty:
                raise Invalid(f"There are only {held:g} at {here['name']}.")
            move = new_id()
            self._emit("stock.moved", {
                "id": move, "part_id": part_id, "from_id": from_id, "to_id": to_id, "quantity": qty, "on": day,
                "out_reason": f"moved to {there['name']}{f': {why}' if why else ''}",
                "in_reason": f"moved from {here['name']}{f': {why}' if why else ''}"})
            gone = self.s.node(self.org, stock_id(part_id, from_id))
            if not any(mv.get("moved") == move for mv in gone["moves"]):
                raise Changed(f"Someone took {pt['part_number']} from {here['name']} at the same moment, so nothing was "
                              "moved. Look at what's there and try again.")
        return self.part(part_id)

    def set_stock_levels(self, part_id: str, location_id: str, shelf=..., keep_up_to=..., reorder_point=...) -> dict:
        """How a part is kept at a store: its shelf (a bin, a rack: text), the number to order up to, and the
        reorder point. What's left out stays; null clears a number."""
        self._live_part(part_id)
        self._store_place(location_id)
        held = self.s.node(self.org, stock_id(part_id, location_id)) or {}
        changes: dict = {}
        if shelf is not ...:
            text = _text(shelf, "shelf", max_len=MAX_SHELF)
            if text != (held.get("shelf") or ""):
                changes["shelf"] = text
        if keep_up_to is not ...:
            changes["keep_up_to"] = self._amount(keep_up_to, "keep up to")
        reorder = held.get("reorder_point") if reorder_point is ... else self._amount(reorder_point, "reorder point")
        up_to = changes.get("keep_up_to", held.get("keep_up_to"))
        if up_to is not None and reorder is not None and up_to < reorder:
            raise Invalid(f"Keep up to ({up_to:g}) can't be less than the reorder point ({reorder:g}).")
        changes = {k: v for k, v in changes.items() if v != held.get(k)}
        if changes:
            self._emit("stock.kept", {"part_id": part_id, "location_id": location_id, "changes": changes,
                                      "on": self.today()})
        if reorder_point is not ... and reorder != held.get("reorder_point"):
            return self.set_reorder_point(part_id, location_id, reorder)
        return self.part(part_id)

    def set_place_store(self, location_id: str, store_id: str | None) -> dict:
        """The store the assets at a place (and in the places inside it) draw their parts from; null: none."""
        place = self._live_location(location_id)
        self._guard_design_location(place, "stock")
        if store_id:
            self._store_place(store_id)
        if store_id != self._store_set_at(location_id):
            self._emit("location.store_set", {"id": location_id, "store_id": store_id or None, "on": self.today()})
        return self.place_store(location_id)

    def _store_set_at(self, location_id: str) -> str | None:
        found = [x for x in self.s.out(self.org, location_id, "DRAWS_ON") if not x.get("retired")]
        return found[0]["id"] if found else None

    def place_store(self, location_id: str) -> dict:
        """The store set for a place, the one it draws on when that comes from somewhere else, and the
        ``stores`` there are."""
        self._get(location_id, "Location")
        found = StoreFinder(self)
        own = self._store_set_at(location_id)
        used = found.only or found.of_place(location_id)
        return {"location_id": location_id, "store": found.brief(own), "draws_on": found.brief(used),
                "how": None if not used else "only" if found.only else "own" if used == own else "above",
                "stores": sorted((found.brief(i) for i in found.stores), key=lambda x: x["name"].lower())}

    def set_job_store(self, work_order_id: str, store_id: str | None) -> dict:
        """The store a job's parts come from; null: the usual one for where it is."""
        self._need_work_management()
        wo = self._open_wo(work_order_id)
        if store_id:
            self._store_place(store_id)
        if (store_id or None) != wo.get("parts_store"):
            self._emit("work_order.store_set", {"id": work_order_id, "store_id": store_id or None, "on": self.today()})
        return self.job_parts(work_order_id)

    def plan_job_part(self, work_order_id: str, part_id: str, quantity) -> dict:
        """How many of a catalogue part this job is planned to use: in place of what its tasks say, or a part
        they don't name. 0: none on this job; null: back to what its tasks say."""
        self._need_work_management()
        wo = self._open_wo(work_order_id)
        planned = wo.get("planned_parts") or {}
        qty = None if quantity in (None, "") else _number(quantity, "quantity", 0, MAX_AMOUNT)
        if qty and part_id not in planned:
            self._live_part(part_id)
            if len(planned) >= MAX_PLANNED_PARTS:
                raise Invalid(f"A job's own list holds at most {MAX_PLANNED_PARTS} parts.")
        else:
            self._get(part_id, "Part")
        if planned.get(part_id) != qty:
            self._emit("work_order.part_planned", {"id": work_order_id, "part_id": part_id, "quantity": qty,
                                                   "on": self.today(), "by": self.actor})
        return self.job_parts(work_order_id)
