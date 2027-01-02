"""A part line taken off a work order puts its parts back in the store they came from (Dec 2026,
part_returns.py): once, in one event, and never by guesswork for a line that doesn't say which store."""

import pytest

from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore
from backend.tests.test_maintenance_write_access import api  # noqa: F401

ORG = "user-pr"
M = "/api/maintenance"


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


def _same_after_rebuild(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _older(m):
    """The same workspace as an older version of the app logged it: no line says which store."""
    old = Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")
    for e in m.s.log.since(0):
        if e["type"] != "work_order.part_issued":
            old.s.apply(ORG, e["type"], e["payload"], "tester")
    return old


def _on_hand(m, part, store):
    return next((s["quantity"] for s in m.part(part)["stock"] if s["location"]["id"] == store), 0)


@pytest.fixture()
def shop(m):  # a store and a van holding seals, and a job on a pump
    store = m.create_location("Main store")["id"]
    van = m.create_location("Van")["id"]
    seal = m.create_part("S-1", "Seal", unit_cost=12)["id"]
    m.adjust_stock(seal, store, 10, "received")
    m.adjust_stock(seal, van, 5, "received")
    pump = m.create_position("Pump")["id"]
    wo = m.open_work_order(pump, "Leaking")["id"]
    return {"store": store, "van": van, "seal": seal, "pump": pump, "wo": wo}


def test_removing_the_line_puts_the_parts_back_where_they_came_from(m, shop):
    used = m.add_part_used(shop["wo"], part_id=shop["seal"], quantity=2, from_location_id=shop["store"])
    assert _on_hand(m, shop["seal"], shop["store"]) == 8
    [line] = used["parts"]
    assert line["stock"] == {"location": {"id": shop["store"], "name": "Main store"}, "quantity": 2, "returns": True,
                             "text": "2 go back into Main store."}
    out = m.remove_entry(line["id"])
    assert _on_hand(m, shop["seal"], shop["store"]) == 10 and _on_hand(m, shop["seal"], shop["van"]) == 5
    assert out["parts"] == [] and out["totals"]["parts"] == 0
    assert out["removed"] == {"id": line["id"], "stock": line["stock"]}
    # The part's own history says what happened, both ways.
    stock = m.s.node(ORG, next(s["id"] for s in m.s.inn(ORG, shop["seal"], "OF") if s["label"] == "Stock"
                               and m.s.out(ORG, s["id"], "AT")[0]["id"] == shop["store"]))
    assert [(mv["delta"], mv["work_order_id"]) for mv in stock["moves"]][-2:] == [(-2, shop["wo"]), (2, shop["wo"])]
    assert stock["moves"][-1]["reason"] == "back from work order #1 (line removed)"
    _same_after_rebuild(m)


def test_it_goes_back_once(m, shop):
    line = m.add_part_used(shop["wo"], part_id=shop["seal"], quantity=2, from_location_id=shop["store"])["parts"][0]
    m.remove_entry(line["id"])
    with pytest.raises(Invalid, match="already removed"):
        m.remove_entry(line["id"])
    # Two servers taking the same line off at the same moment both write it: the second changes nothing.
    returned = next(e for e in m.s.log.since(0) if e["type"] == "work_order.part_returned")
    m.s.apply(ORG, "work_order.part_returned", returned["payload"], "tester")
    assert _on_hand(m, shop["seal"], shop["store"]) == 10
    _same_after_rebuild(m)


def test_a_part_fitted_at_close_goes_back_too(m, shop):
    m.fit(shop["pump"], new_item={"name": "Seal"}, on="2026-01-10")
    closed = m.close_work_order(shop["wo"], [{"kind": "replace", "part_id": shop["seal"], "quantity": 1,
                                              "from_location_id": shop["van"]}])
    assert _on_hand(m, shop["seal"], shop["van"]) == 4
    [line] = closed["parts"]
    assert line["stock"]["text"] == "1 goes back into Van."
    m.remove_entry(line["id"])
    assert _on_hand(m, shop["seal"], shop["van"]) == 5


def test_lines_that_took_nothing_from_stock_leave_it_alone(m, shop):
    m.add_part_used(shop["wo"], "A bolt from the bin", quantity=4, unit_cost=1)
    wo = m.add_part_used(shop["wo"], part_id=shop["seal"], quantity=2)  # already out of the store
    m.log_labour(shop["wo"], 1, rate=50)
    assert [p["stock"] for p in wo["parts"]] == [None, None]
    for line in wo["parts"]:
        assert m.remove_entry(line["id"])["removed"]["stock"] is None
    assert _on_hand(m, shop["seal"], shop["store"]) == 10
    assert [e["type"] for e in m.s.log.since(0)].count("work_order.entry_removed") == 2


def test_a_retired_store_or_part_is_left_as_it_is_and_says_so(m, shop):
    line = m.add_part_used(shop["wo"], part_id=shop["seal"], quantity=5, from_location_id=shop["van"])["parts"][0]
    m.s.apply(ORG, "location.retired", {"id": shop["van"], "on": "2026-11-01", "reason": ""}, "tester")
    [now] = m.work_order(shop["wo"])["parts"]
    assert now["stock"]["returns"] is False and now["stock"]["text"].startswith("Van has been retired")
    m.remove_entry(line["id"])
    assert _on_hand(m, shop["seal"], shop["van"]) == 0
    _same_after_rebuild(m)


def test_a_store_counted_since_says_to_check_the_shelf(m, shop):
    m.add_part_used(shop["wo"], part_id=shop["seal"], quantity=2, from_location_id=shop["store"])
    m.count_stock(shop["seal"], shop["store"], 8)
    [line] = m.work_order(shop["wo"])["parts"]
    assert line["stock"]["returns"] and "It has been counted since" in line["stock"]["text"]


# ---- lines from before the store was kept with them ---------------------------------------------

def test_an_older_line_goes_back_when_the_stock_itself_says_where_from(m, shop):
    m.add_part_used(shop["wo"], part_id=shop["seal"], quantity=2, from_location_id=shop["store"])
    old = _older(m)
    [line] = old.work_order(shop["wo"])["parts"]
    assert "issued_from" not in line and line["stock"]["returns"]
    old.remove_entry(line["id"])
    assert _on_hand(old, shop["seal"], shop["store"]) == 10
    # The same again on the same job (a line added now names its store) finds its own.
    line = old.add_part_used(shop["wo"], part_id=shop["seal"], quantity=2, from_location_id=shop["van"])["parts"][0]
    assert line["stock"]["location"]["name"] == "Van"
    _same_after_rebuild(old)


@pytest.mark.parametrize("second", ["van", None])
def test_an_older_line_that_could_be_either_changes_no_stock_and_says_so(m, shop, second):
    """Two lines of the same part and quantity, from two stores (or one from none): which is which isn't
    recorded, so nothing is guessed."""
    m.add_part_used(shop["wo"], part_id=shop["seal"], quantity=2, from_location_id=shop["store"])
    m.add_part_used(shop["wo"], part_id=shop["seal"], quantity=2, from_location_id=second and shop[second])
    old = _older(m)
    lines = old.work_order(shop["wo"])["parts"]
    before = [_on_hand(old, shop["seal"], shop[s]) for s in ("store", "van")]
    for line in lines:
        assert line["stock"]["returns"] is False and "without the store" in line["stock"]["text"]
        assert old.remove_entry(line["id"])["removed"]["stock"]["location"] is None
    assert [_on_hand(old, shop["seal"], shop[s]) for s in ("store", "van")] == before
    _same_after_rebuild(old)


def test_an_older_line_whose_stock_moves_have_gone_isnt_called_not_from_stock(m, shop):
    m.add_part_used(shop["wo"], part_id=shop["seal"], quantity=2, from_location_id=shop["store"])
    old = _older(m)
    for _ in range(200):  # a stock keeps its last 200 moves
        old.s.apply(ORG, "stock.adjusted", {"part_id": shop["seal"], "location_id": shop["store"], "delta": 0,
                                            "reason": "x", "on": "2026-11-01", "work_order_id": None}, "tester")
    [line] = old.work_order(shop["wo"])["parts"]
    assert line["stock"]["returns"] is False


# ---- who may ----------------------------------------------------------------------------------------

def test_a_view_only_member_cant_take_a_line_off(api):  # noqa: F811
    from backend.services.access import AccessCtx, get_access

    client, app = api["client"], api["app"]
    store = client.post(f"{M}/locations", json={"name": "Store"}).json()["id"]
    part = client.post(f"{M}/parts", json={"part_number": "S-1", "name": "Seal"}).json()["id"]
    assert client.post(f"{M}/parts/{part}/stock", json={"location_id": store, "delta": 10}).status_code == 200
    pump = client.post(f"{M}/positions", json={"name": "Pump"}).json()["id"]
    wo = client.post(f"{M}/work-orders", json={"position_id": pump, "title": "Leaking"}).json()["id"]
    line = client.post(f"{M}/work-orders/{wo}/parts", json={"part_id": part, "quantity": 2,
                                                           "from_location_id": store}).json()["parts"][0]
    assert line["stock"]["text"] == "2 go back into Store."

    def held():
        return client.get(f"{M}/parts/{part}").json()["stock"][0]["quantity"]

    assert held() == 8
    app.dependency_overrides[get_access] = lambda: AccessCtx(
        user=api["user"], uid=api["user"]["uid"], workspace="personal", write_owner=api["user"]["uid"],
        read_owners=[api["user"]["uid"]], list_owners=[api["user"]["uid"]], frozen=False, member_view_only=True)
    assert client.post(f"{M}/work-entries/{line['id']}/remove").status_code == 402
    app.dependency_overrides.pop(get_access)
    assert held() == 8
    assert client.post(f"{M}/work-entries/{line['id']}/remove").status_code == 200
    assert held() == 10
