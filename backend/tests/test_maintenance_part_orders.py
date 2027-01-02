"""Stock in its places and parts on order (Dec 2026): moving stock between stores, shelves and levels, the
store a place and a job draw on (stock_places.py), and orders placed, changed, received and cancelled
(part_orders.py)."""

from datetime import date

import pytest

from backend.maintenance.core.errors import Changed, Invalid, NotFound
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import time_zones

ORG = "user-po"


@pytest.fixture()
def today(monkeypatch):
    class Clock:
        day = date(2026, 11, 9)

        def set(self, text):
            self.day = date.fromisoformat(text)

    clock = Clock()
    monkeypatch.setattr(time_zones, "today", lambda zone=None: clock.day)
    return clock


@pytest.fixture()
def m(today):
    m = Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")
    m.signed_in_as = "Alex Moss"
    return m


@pytest.fixture()
def seal(m):
    return m.create_part("S-100", "Mechanical seal", unit_cost=120)["id"]


@pytest.fixture()
def stores(m):
    return [m.create_location(name)["id"] for name in ("Main store", "Quarry store")]


def _same_after_rebuild(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _at(m, part_id, location_id):
    return next((x for x in m.part(part_id)["stock"] if x["location"]["id"] == location_id), None)


def _events(m, kind):
    return [e["payload"] for e in m.s.log.since(0) if e["org"] == ORG and e["type"] == kind]


# ---- moving -------------------------------------------------------------------------------


def test_a_move_takes_from_one_store_and_puts_in_the_other_in_one_event(m, seal, stores):
    main, quarry = stores
    m.adjust_stock(seal, main, 5, "received")
    out = m.move_stock(seal, main, quarry, 2, reason="for the shutdown")
    assert (_at(m, seal, main)["quantity"], _at(m, seal, quarry)["quantity"], out["on_hand"]) == (3, 2, 5)
    assert len(_events(m, "stock.moved")) == 1 and len(_events(m, "stock.adjusted")) == 1
    said = {mv["reason"] for st in m.s.nodes(ORG, "Stock") for mv in st["moves"]}
    assert said == {"received", "moved to Quarry store: for the shutdown", "moved from Main store: for the shutdown"}
    _same_after_rebuild(m)


def test_a_move_isnt_use(m, seal, stores):
    main, quarry = stores
    m.adjust_stock(seal, main, 5, "received")
    m.adjust_stock(seal, main, -1, "used")
    m.move_stock(seal, main, quarry, 3)
    assert m.part(seal)["used_last_year"] == 1


def test_a_move_is_refused_with_the_reason(m, seal, stores):
    main, quarry = stores
    m.adjust_stock(seal, main, 1, "received")
    for args, said in (((main, quarry, 2), "only 1 at Main store"), ((main, main, 1), "two different stores"),
                       ((main, quarry, 0), "more than 0"), ((quarry, main, 1), "only 0 at Quarry store")):
        with pytest.raises(Invalid, match=said):
            m.move_stock(seal, *args)
    m.retire_location(quarry)
    with pytest.raises(Invalid, match="retired"):
        m.move_stock(seal, main, quarry, 1)
    assert not _events(m, "stock.moved")


def test_two_people_moving_the_last_one_move_it_once(m, seal, stores, monkeypatch):
    """The other server's move is in the log first: this one's event finds nothing left and does nothing."""
    main, quarry = stores
    m.adjust_stock(seal, main, 1, "received")
    real = m._emit

    def after_somebody_else(kind, payload):
        if kind == "stock.moved" and payload["quantity"] == 1:
            m.s.apply(ORG, "stock.adjusted", {"part_id": seal, "location_id": main, "delta": -1, "on": "2026-11-09",
                                              "reason": "used", "work_order_id": None}, "other")
        real(kind, payload)

    monkeypatch.setattr(m, "_emit", after_somebody_else)
    with pytest.raises(Changed, match="nothing was moved"):
        m.move_stock(seal, main, quarry, 1)
    assert _at(m, seal, main)["quantity"] == 0 and _at(m, seal, quarry) is None
    _same_after_rebuild(m)


# ---- shelves and levels ---------------------------------------------------------------------


def test_a_shelf_and_a_level_are_kept_beside_the_reorder_point(m, seal, stores):
    main = stores[0]
    m.set_stock_levels(seal, main, shelf=" Rack 4, bin 2 ", keep_up_to=6, reorder_point=2)
    row = _at(m, seal, main)
    assert (row["shelf"], row["keep_up_to"], row["reorder_point"], row["quantity"]) == ("Rack 4, bin 2", 6, 2, 0)
    m.set_stock_levels(seal, main, keep_up_to=None)
    row = _at(m, seal, main)
    assert (row["shelf"], row["keep_up_to"], row["reorder_point"]) == ("Rack 4, bin 2", None, 2)
    said = len(m.s.log.since(0))
    m.set_stock_levels(seal, main, shelf="Rack 4, bin 2", reorder_point=2)
    assert len(m.s.log.since(0)) == said  # nothing changed, nothing recorded
    _same_after_rebuild(m)


def test_levels_that_make_no_sense_are_refused(m, seal, stores):
    main = stores[0]
    m.set_stock_levels(seal, main, keep_up_to=6)
    with pytest.raises(Invalid, match="less than the reorder point"):
        m.set_stock_levels(seal, main, reorder_point=8)
    with pytest.raises(Invalid, match="can't be negative"):
        m.set_stock_levels(seal, main, keep_up_to=-1)
    with pytest.raises(Invalid, match="at most 60"):
        m.set_stock_levels(seal, main, shelf="x" * 61)
    assert _at(m, seal, main)["reorder_point"] is None


# ---- which store -------------------------------------------------------------------------------


def test_a_place_draws_on_its_own_store_or_the_nearest_above_it(m, seal, stores):
    main, quarry = stores
    site = m.create_location("North site")["id"]
    shed = m.create_location("Pump shed", parent_id=site)["id"]
    m.adjust_stock(seal, main, 1, "received")
    assert m.place_store(shed) | {"location_id": None} == {
        "location_id": None, "store": None, "draws_on": {"id": main, "name": "Main store"}, "how": "only",
        "stores": [{"id": main, "name": "Main store"}]}
    m.set_place_store(site, quarry)
    out = m.place_store(shed)
    assert (out["store"], out["draws_on"]["id"], out["how"]) == (None, quarry, "above")
    assert [x["name"] for x in out["stores"]] == ["Main store", "Quarry store"]
    assert m.set_place_store(shed, main)["how"] == "own"
    assert m.set_place_store(shed, None)["draws_on"]["id"] == quarry
    _same_after_rebuild(m)


# ---- on order ------------------------------------------------------------------------------------


def _order(m, part, store, quantity=4, **more):
    return m.place_part_order(part, store, quantity, **{"supplier": "Bearing Supplies", "reference": "PO 881",
                                                        "expected": "2026-11-20", "unit_cost": 120} | more)


def test_an_order_is_placed_changed_and_received_in_parts(m, today, seal, stores):
    main, quarry = stores
    o = _order(m, seal, main)
    assert (o["status"], o["to_come"], o["late"], o["placed"], o["by_name"]) == ("on_order", 4, False, "2026-11-09", "Alex Moss")
    o = m.update_part_order(o["id"], quantity=5, expected="2026-11-25", location_id=quarry)
    assert (o["quantity"], o["expected"], o["location"]["name"], o["supplier"]) == (5, "2026-11-25", "Quarry store", "Bearing Supplies")
    today.set("2026-11-26")
    assert m.part_order(o["id"])["late"]
    o = m.receive_part_order(o["id"], 2)
    assert (o["status"], o["received"], o["to_come"], o["cost_offer"]) == ("part_received", 2, 3, None)
    o = m.receive_part_order(o["id"])
    assert (o["status"], o["to_come"], o["late"], len(o["receipts"])) == ("received", 0, False, 2)
    assert _at(m, seal, quarry)["quantity"] == 5 and _at(m, seal, main) is None
    assert [x["id"] for x in m.part_orders("closed")] == [o["id"]] and not m.part_orders("open")
    _same_after_rebuild(m)


def test_the_soonest_expected_is_first_and_those_with_no_date_after(m, seal, stores):
    a = _order(m, seal, stores[0], expected=None)
    b = _order(m, seal, stores[0], expected="2026-12-01")
    c = _order(m, seal, stores[1], expected="2026-11-15")
    done = _order(m, seal, stores[0])
    m.receive_part_order(done["id"])
    assert [x["id"] for x in m.part_orders()] == [c["id"], b["id"], a["id"], done["id"]]
    assert [x["id"] for x in m.part_orders("open", location_id=stores[1])] == [c["id"]]
    other = m.create_part("X-1", "Other")["id"]
    assert not m.part_orders(part_id=other)
    with pytest.raises(Invalid, match="open or closed"):
        m.part_orders("late")


def test_a_different_price_is_offered_and_changes_the_cost_only_when_told(m, seal, stores):
    o = _order(m, seal, stores[0])
    o = m.receive_part_order(o["id"], 1, unit_cost=135)
    assert o["cost_offer"] == {"cost_now": 120, "price": 135, "set": False}
    assert m.part(seal)["unit_cost"] == 120
    o = m.receive_part_order(o["id"], 1, unit_cost=135, set_unit_cost=True)
    assert o["cost_offer"]["set"] and m.part(seal)["unit_cost"] == 135 and o["part"]["unit_cost"] == 135
    o = m.receive_part_order(o["id"], 1)  # the order's own price
    assert o["cost_offer"] == {"cost_now": 135, "price": 120, "set": False}
    _same_after_rebuild(m)


def test_more_than_is_to_come_isnt_received(m, seal, stores):
    o = _order(m, seal, stores[0])
    with pytest.raises(Invalid, match="Only 4 of this order are still to come"):
        m.receive_part_order(o["id"], 5)
    with pytest.raises(Invalid, match="more than 0"):
        m.receive_part_order(o["id"], 0)
    m.receive_part_order(o["id"], 3)
    with pytest.raises(Invalid, match="3 have arrived already"):
        m.update_part_order(o["id"], quantity=2)
    m.receive_part_order(o["id"])
    for call in (m.receive_part_order, m.cancel_part_order, m.update_part_order):
        with pytest.raises(Invalid, match="All of this order has arrived"):
            call(o["id"])


def test_a_receipt_made_by_mistake_is_taken_back(m, seal, stores):
    main = stores[0]
    o = _order(m, seal, main)
    first = m.receive_part_order(o["id"], 1)["receipt_id"]
    m.receive_part_order(o["id"], 2)
    o = m.undo_part_receipt(o["id"], first)
    assert (o["received"], o["to_come"], _at(m, seal, main)["quantity"]) == (2, 2, 2)
    assert [bool(r.get("undone")) for r in o["receipts"]] == [True, False]
    assert m.part(seal)["used_last_year"] == 0
    with pytest.raises(Invalid, match="no receipt like that"):
        m.undo_part_receipt(o["id"], first)
    m.adjust_stock(seal, main, -1, "used")
    with pytest.raises(Invalid, match="only 1 are left there"):
        m.undo_part_receipt(o["id"])
    _same_after_rebuild(m)


def test_the_rest_of_an_order_is_cancelled_and_what_came_stays(m, seal, stores):
    o = _order(m, seal, stores[0])
    m.receive_part_order(o["id"], 1)
    o = m.cancel_part_order(o["id"], "Supplier has none")
    assert (o["status"], o["to_come"], o["received"]) == ("cancelled", 0, 1)
    assert o["cancelled"]["quantity"] == 3 and o["cancelled"]["reason"] == "Supplier has none"
    assert _at(m, seal, stores[0])["quantity"] == 1
    with pytest.raises(Invalid, match="was cancelled"):
        m.receive_part_order(o["id"])
    _same_after_rebuild(m)


def test_two_people_receiving_one_delivery_book_it_once(m, seal, stores, monkeypatch):
    """Both looked at an order with nothing received. The second is told, whichever server they're on."""
    o = _order(m, seal, stores[0])
    m.receive_part_order(o["id"], 4 - 2, received_before=0)
    with pytest.raises(Changed, match="2 of 4 have arrived"):
        m.receive_part_order(o["id"], 2, received_before=0)
    real = m._emit

    def after_somebody_else(kind, payload):
        if kind == "part_order.received":
            m.s.apply(ORG, kind, {**payload, "receipt_id": "other"}, "other")
        real(kind, payload)

    monkeypatch.setattr(m, "_emit", after_somebody_else)
    with pytest.raises(Changed, match="nothing more was put into stock"):
        m.receive_part_order(o["id"])
    assert _at(m, seal, stores[0])["quantity"] == 4
    assert m.part_order(o["id"])["received"] == 4
    _same_after_rebuild(m)


def test_a_part_or_a_store_with_parts_on_the_way_isnt_retired(m, seal, stores):
    o = _order(m, seal, stores[0])
    with pytest.raises(Invalid, match="4 are on order"):
        m.retire_part(seal)
    with pytest.raises(Invalid, match="Parts are on order for Main store"):
        m.retire_location(stores[0])
    m.cancel_part_order(o["id"])
    m.retire_location(stores[0])
    m.retire_part(seal)


def test_an_order_names_a_live_part_and_place(m, seal, stores):
    with pytest.raises(NotFound):
        m.place_part_order("nope", stores[0], 1)
    with pytest.raises(NotFound):
        m.place_part_order(seal, "nope", 1)
    with pytest.raises(Invalid, match="more than 0"):
        m.place_part_order(seal, stores[0], 0)
    with pytest.raises(Invalid, match="expected date"):
        m.place_part_order(seal, stores[0], 1, expected="soon")
    assert not m.s.nodes(ORG, "PartOrder")
