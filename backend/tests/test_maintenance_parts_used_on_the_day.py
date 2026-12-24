"""Parts used on a job leave the store on the day they were used: a close that waited for a yes, one recorded late, and
a store counted in between, where what the count found missing was those parts. Made-up plant."""

from datetime import date, datetime

import pytest

from backend.maintenance import service, sync
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore, new_id
from backend.tests.approvals_support import on_the_app

M, API = "/api/maintenance", "/api/v1/maintenance"
BEFORE, SENT, COUNTED, SAID_YES = "2027-01-01", "2027-01-04", "2027-01-05", "2027-01-07"


@pytest.fixture()
def clock(monkeypatch):
    day = {"today": BEFORE}
    monkeypatch.setattr(service.time_zones, "today", lambda name=None: date.fromisoformat(day["today"]))
    monkeypatch.setattr(service.time_zones, "now", lambda: datetime.fromisoformat(f"{day['today']}T09:00+00:00"))
    return day


@pytest.fixture()
def web(monkeypatch):
    yield from on_the_app(monkeypatch)


@pytest.fixture()
def m(clock):
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-day", "alex")


class Shop:
    """A pump with a job on it, and ten seals in a store."""

    def __init__(self, m, number="S-100"):
        self.pump = m.create_position("Feed pump")["id"]
        self.store = m.create_location("Main store")["id"]
        self.seal = m.create_part(number, "Mechanical seal", unit_cost=120)["id"]
        m.adjust_stock(self.seal, self.store, 10, "bought")
        m.fit(self.pump, new_item={"name": "Seal"}, on="2026-12-01")
        self.job = m.open_work_order(self.pump, "Fix the seal")["id"]

    def close(self) -> dict:
        return {"work_order_id": self.job, "actions": [
            {"kind": "replace", "reason": "failure", "new_item": {"name": "New seal"},
             **self.used(1)}]}

    def used(self, quantity=2, **more) -> dict:
        return {"part_id": self.seal, "quantity": quantity, "from_location_id": self.store, **more}

    def shelf(self, m) -> dict:
        """What the store holds, and each change to it: (day, how many, what was counted)."""
        [stock] = [x for x in m.s.nodes(m.org, "Stock") if m.s.out(m.org, x["id"], "OF")[0]["id"] == self.seal]
        return {"on_hand": stock["quantity"], "counted": (stock.get("counted") or {}).get("quantity"),
                "moves": [(mv["on"], mv["delta"], mv.get("count")) for mv in stock["moves"]]}


def _same_after_rebuild(m) -> None:
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


@pytest.mark.parametrize("found", [None, 7, 0, 9])
def test_a_close_that_waited_leaves_the_store_as_it_would_have_been(web, clock, found):
    """Three seals used and the job closed in one batch; the store counted the day after (or not at all), before
    somebody agrees to the close."""
    now, held = Shop(web.m()), Shop(web.m(), "S-200")
    web.tools_in_the_team()

    def batch(shop) -> list[dict]:
        return [{"do": "work_orders.part_used", "args": {"work_order_id": shop.job, **shop.used()}},
                {"do": "work_orders.close", "args": shop.close()}]

    clock["today"] = SENT
    bearer = web.token("alex")
    r = web.call("POST", f"{API}/apply", "alex", {"operations": batch(now), "dry_run": False}, bearer=bearer)
    assert r.status_code == 200, r.text
    web.rule("close_job")
    r = web.call("POST", f"{API}/approvals.send", "alex", {"changes": batch(held), "reason": "Done today"}, bearer=bearer)
    assert r.status_code == 202, r.text
    asked = r.json()["sent_for_approval"]["id"]
    assert (now.shelf(web.m())["on_hand"], held.shelf(web.m())["on_hand"]) == (7, 10)
    if found is not None:
        clock["today"] = COUNTED
        for shop in (now, held):
            web.m("eli").count_stock(shop.seal, shop.store, found, by="Robin")
            assert shop.shelf(web.m())["on_hand"] == found
    clock["today"] = SAID_YES
    r = web.call("POST", f"{M}/approvals/{asked}/answer", "eli", {"answer": "approve"})
    assert r.status_code == 200 and r.json()["done"] is True, r.text

    for shop in (now, held):
        assert shop.shelf(web.m()) == {"on_hand": 7 if found is None else found, "counted": found, "moves": [
            (BEFORE, 10, None), (SENT, -2, None), (SENT, -1, None), *([] if found is None else [(COUNTED, found - 7, found)])]}
        wo = web.m().work_order(shop.job)
        assert wo["closed"] == SENT and sorted(p["quantity"] for p in wo["parts"]) == [1, 2]
        assert {web.m().s.node(web.org, p["id"])["issued_on"] for p in wo["parts"]} == {SENT}
    _same_after_rebuild(web.m())


def test_a_job_closed_late_takes_its_parts_on_the_day_of_the_work(m, clock):
    shop = Shop(m)
    clock["today"] = SAID_YES
    closing = shop.close()
    m.close_work_order(closing.pop("work_order_id"), on=SENT, **closing)
    assert shop.shelf(m) == {"on_hand": 9, "counted": None, "moves": [(BEFORE, 10, None), (SENT, -1, None)]}
    _same_after_rebuild(m)


def test_parts_recorded_late_were_gone_when_the_shelf_was_counted(m, clock):
    shop = Shop(m)
    clock["today"] = "2027-01-20"
    m.count_stock(shop.seal, shop.store, 6, on="2027-01-10")
    m.adjust_stock(shop.seal, shop.store, 5, "bought", on="2027-01-12")
    m.count_stock(shop.seal, shop.store, 11, on="2027-01-15")
    counted = shop.shelf(m)
    # Used before both counts: the first found them missing. The number there now stands.
    m.add_part_used(shop.job, **shop.used(3, on=SENT))
    assert shop.shelf(m) == counted | {"moves": [(BEFORE, 10, None), (SENT, -3, None), ("2027-01-10", -1, 6),
                                                 ("2027-01-12", 5, None), ("2027-01-15", 0, 11)]}
    # Between the counts, it was the second.
    m.add_part_used(shop.job, **shop.used(2, on="2027-01-13"))
    assert shop.shelf(m)["on_hand"] == 11 and shop.shelf(m)["moves"][-2:] == [("2027-01-13", -2, None), ("2027-01-15", 2, 11)]
    # On the day of the last count, or since, they come off: nothing says they had gone.
    m.add_part_used(shop.job, **shop.used(1, on="2027-01-15"))
    m.add_part_used(shop.job, **shop.used(1))
    assert shop.shelf(m)["on_hand"] == 9 and shop.shelf(m)["moves"][-1] == ("2027-01-20", -1, None)
    # Another count, dated before the last one, still adds up from what was held that day: 6 there, less what's gone since.
    m.count_stock(shop.seal, shop.store, 6, on="2027-01-11")
    assert shop.shelf(m)["on_hand"] == 9
    # A line taken off puts its parts back, and says to look: it was counted after they left.
    line = next(p for p in m.work_order(shop.job)["parts"] if p["quantity"] == 3)
    assert "It has been counted since" in m.remove_entry(line["id"])["removed"]["stock"]["text"]
    assert shop.shelf(m)["on_hand"] == 12
    _same_after_rebuild(m)


def test_a_count_too_far_back_to_list_still_stands(m, clock):
    shop = Shop(m)
    clock["today"] = "2027-02-20"
    m.count_stock(shop.seal, shop.store, 10, on="2027-01-10")
    for _ in range(105):
        m.adjust_stock(shop.seal, shop.store, 1, "bought")
        m.adjust_stock(shop.seal, shop.store, -1, "lent")
    before = shop.shelf(m)
    assert len(before["moves"]) == 200 and all(count is None for *_, count in before["moves"])
    m.add_part_used(shop.job, **shop.used(2, on=SENT))
    assert shop.shelf(m) == before
    _same_after_rebuild(m)


def test_what_was_used_at_a_position_is_the_same(m, clock):
    shop = Shop(m)
    clock["today"] = SAID_YES
    m.record_consumable_use(shop.pump, 1, part_id=shop.seal, on=SENT)
    m.count_stock(shop.seal, shop.store, 8, on=COUNTED)
    m.record_consumable_use(shop.pump, 1, part_id=shop.seal, on=SENT)
    assert shop.shelf(m) == {"on_hand": 8, "counted": 8, "moves": [
        (BEFORE, 10, None), (SENT, -1, None), (SENT, -1, None), (COUNTED, 0, 8)]}
    _same_after_rebuild(m)


def test_the_day_is_asked_for_everywhere(web, clock):
    m = web.m()
    shop = Shop(m)
    clock["today"] = SAID_YES
    path = f"{M}/work-orders/{shop.job}/parts"
    assert web.call("POST", path, "alex", shop.used(1, on=SENT)).status_code == 200
    r = web.call("POST", path, "alex", shop.used(1, on="2027-01-08"))
    assert r.status_code == 422 and "can't be used in the future" in r.text
    assert web.call("POST", path, "fay", shop.used(1, on=SENT)).status_code == 402  # a free account only looks
    web.tools_in_the_team()
    r = web.call("POST", f"{API}/work_orders.part_used", "alex", {"work_order_id": shop.job, **shop.used(1, on=COUNTED)},
                 bearer=web.token("alex"))
    assert r.status_code == 200, r.text
    out = sync.push(web.m(), {"device_id": "phone-1", "device_tz": "UTC", "ops": [{
        "op_id": new_id(), "device_seq": 1, "command": "work_orders.part_used", "expects": {}, "clock_offset_ms": 0,
        "args": {"work_order_id": shop.job, **shop.used(1, on="2027-01-06")}, "device_time": f"{SAID_YES}T08:00:00Z",
        "depends_on": []}]})
    assert [op["status"] for op in out["ops"]] == ["applied"], out
    assert web.call("POST", path, "alex", shop.used(1)).status_code == 200
    assert shop.shelf(web.m())["moves"] == [(BEFORE, 10, None), *((d, -1, None) for d in (SENT, COUNTED, "2027-01-06", SAID_YES))]
    with pytest.raises(Invalid, match="future"):
        m.add_part_used(shop.job, "A bolt from the bin", on="2027-01-08")
    _same_after_rebuild(web.m())
