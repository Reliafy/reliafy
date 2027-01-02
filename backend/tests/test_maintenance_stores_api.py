"""The stores over the app's routes and as actions (Dec 2026): the same answers and refusals, who may change
them, work orders off, the spreadsheet and the export, and a workspace that uses none of it."""

import csv
import io

import pytest

from backend import config
from backend.maintenance import export_all, runtime
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services.access import AccessCtx, get_access
from backend.tests.test_maintenance_mcp import _ok, _session, env  # noqa: F401
from backend.tests.test_maintenance_rcm_api import UID, api  # noqa: F401

M = "/api/maintenance"


@pytest.fixture()
def world(api):  # noqa: F811
    """A pump at a site whose monthly job takes a seal, and two stores with some."""
    def made(path, body):
        r = api.post(f"{M}/{path}", json=body)
        assert r.status_code == 200, r.text
        return r.json()["id"]

    today = api.get(f"{M}/part-orders").json()["today"]
    site = made("locations", {"name": "North site"})
    out = {"today": today, "site": site, "main": made("locations", {"name": "Main store"}),
           "quarry": made("locations", {"name": "Quarry store"}),
           "pump": made("positions", {"name": "Pump 1", "location_id": site}),
           "seal": made("parts", {"part_number": "S-100", "name": "Mechanical seal", "unit_cost": 120})}
    task = api.post(f"{M}/positions/{out['pump']}/tasks", json={
        "name": "Replace the seal", "interval": 1, "unit": "months", "start": today}).json()["id"]
    r = api.patch(f"{M}/tasks/{task}", json={"resources": {"spares": [{"part_id": out["seal"], "qty": 1}]}})
    assert r.status_code == 200, r.text
    for store in ("main", "quarry"):
        api.post(f"{M}/parts/{out['seal']}/stock", json={"location_id": out[store], "delta": 2, "reason": "received"})
    return out | {"task": task}


def _row(api, world, store):  # noqa: F811
    return next(r for r in api.get(f"{M}/stores").json()["rows"]
                if r["part"]["id"] == world["seal"] and (r["location"] or {}).get("id") == world[store])


def test_the_stores_over_the_routes(api, world):  # noqa: F811
    seal, main, quarry = world["seal"], world["main"], world["quarry"]
    out = api.get(f"{M}/stores").json()
    assert out["can_edit"] is True and out["value"] == {"total": 480, "no_cost": 0} and len(out["stores"]) == 2
    moved = api.post(f"{M}/parts/{seal}/move", json={"from_id": quarry, "to_id": main, "quantity": 1})
    assert moved.status_code == 200 and _row(api, world, "main")["on_hand"] == 3
    r = api.put(f"{M}/parts/{seal}/stock-levels", json={"location_id": main, "shelf": "Rack 4", "keep_up_to": 9,
                                                        "reorder_point": 3})
    assert r.status_code == 200 and _row(api, world, "main")["shelf"] == "Rack 4"
    assert api.put(f"{M}/locations/{world['site']}/store", json={"store_id": main}).json()["how"] == "own"
    assert api.get(f"{M}/locations/{world['site']}/store").json()["store"]["id"] == main
    [job] = api.post(f"{M}/work-orders/generate", json={"horizon_days": 5}).json()["work_orders"]
    said = api.get(f"{M}/work-orders/{job['id']}/parts-needed").json()
    assert (said["store"]["how"], said["short"], said["parts"][0]["left"]) == ("place", 0, 1)
    assert _row(api, world, "main")["needed"] == 1
    said = api.put(f"{M}/work-orders/{job['id']}/planned-parts/{seal}", json={"quantity": 5}).json()
    assert said["parts"][0]["short"] == 2 and said["parts"][0]["own"] is True
    assert api.put(f"{M}/work-orders/{job['id']}/store", json={"store_id": quarry}).json()["store"]["how"] == "chosen"
    short = api.get(f"{M}/stores/visits-short?subject_id={world['pump']}").json()["visits"]
    assert short[0]["job"]["id"] == job["id"] and short[0]["parts"][0]["short"] == 4
    assert api.get(f"{M}/stores/run-out?days=30").json()["short"][0]["location"]["id"] == quarry
    buy = api.get(f"{M}/stores/to-buy?days=30").json()["rows"]
    assert {(r["location"]["id"], r["buy"]) for r in buy} >= {(quarry, 4)}
    sheet = api.get(f"{M}/stores/to-buy?days=30&format=csv")
    rows = list(csv.DictReader(io.StringIO(sheet.content.decode("utf-8-sig"))))
    assert sheet.headers["content-type"].startswith("text/csv") and len(rows) == len(buy)
    assert {r["Part number"] for r in rows} == {"S-100"}


def test_an_order_over_the_routes(api, world):  # noqa: F811
    body = {"part_id": world["seal"], "location_id": world["main"], "quantity": 4, "supplier": "Bearing Supplies",
            "reference": "PO 881", "expected": world["today"], "unit_cost": 130}
    assert api.post(f"{M}/part-orders", json=body | {"by": "Somebody else"}).status_code == 422  # who is never sent
    order = api.post(f"{M}/part-orders", json=body).json()
    path = f"{M}/part-orders/{order['id']}"
    assert (order["status"], order["by_name"], api.get(path).json()) == ("on_order", "R", order)
    assert api.patch(path, json={"quantity": 6}).json()["to_come"] == 6
    got = api.post(f"{path}/receive", json={"quantity": 2, "received_before": 0}).json()
    assert got["cost_offer"] == {"cost_now": 120, "price": 130, "set": False} and got["receipts"][0]["by_name"] == "R"
    again = api.post(f"{path}/receive", json={"quantity": 2, "received_before": 0})
    assert again.status_code == 409 and "Look at it again" in again.json()["detail"]
    assert api.post(f"{path}/receive", json={"quantity": 9}).status_code == 422
    assert api.post(f"{path}/undo-receipt", json={}).json()["received"] == 0
    api.post(f"{path}/receive", json={"quantity": 1, "set_unit_cost": True})
    assert api.get(f"{M}/parts/{world['seal']}").json()["unit_cost"] == 130
    assert api.post(f"{path}/cancel", json={"reason": "None left"}).json()["status"] == "cancelled"
    assert api.get(f"{M}/part-orders?status=open").json()["orders"] == []
    assert len(api.get(f"{M}/part-orders?part_id={world['seal']}").json()["orders"]) == 1


@pytest.mark.parametrize("path", ["stores/run-out?days=0", "stores/to-buy?days=400", "stores/to-buy?days=0&format=csv",
                                  "part-orders?status=late"])
def test_a_question_that_makes_no_sense_is_refused(api, world, path):  # noqa: F811
    r = api.get(f"{M}/{path}")
    assert r.status_code == 422 and r.json()["detail"]


def test_somebody_who_may_only_view_reads_and_changes_nothing(api, world):  # noqa: F811
    from backend.main import app

    team = Maintenance(runtime.get_store(), "team:t1", UID)
    store = team.create_location("Main store")["id"]
    seal = team.create_part("S-100", "Mechanical seal")["id"]
    order = team.place_part_order(seal, store, 2)["id"]
    job = team.open_work_order(team.create_position("Pump")["id"], "Fix it")["id"]
    logged = team.s.event_count("team:t1")
    app.dependency_overrides[get_access] = lambda: AccessCtx(
        user={"uid": UID, "email": "r@example.org", "email_verified": True}, uid=UID, workspace="t1",
        write_owner="team:t1", read_owners=[UID, "team:t1"], list_owners=["team:t1"], member_view_only=True)
    try:
        assert api.get(f"{M}/stores").json()["can_edit"] is False
        assert api.get(f"{M}/part-orders").json()["can_edit"] is False
        for path in ("stores/run-out", "stores/to-buy", f"work-orders/{job}/parts-needed"):
            assert api.get(f"{M}/{path}").status_code == 200
        for call, path in ((api.post, f"parts/{seal}/move"), (api.put, f"parts/{seal}/stock-levels"),
                           (api.post, "part-orders"), (api.patch, f"part-orders/{order}"),
                           (api.post, f"part-orders/{order}/receive"), (api.post, f"part-orders/{order}/undo-receipt"),
                           (api.post, f"part-orders/{order}/cancel"), (api.put, f"locations/{store}/store"),
                           (api.put, f"work-orders/{job}/store"), (api.put, f"work-orders/{job}/planned-parts/{seal}")):
            assert call(f"{M}/{path}", json={}).status_code == 402, path
        assert team.s.event_count("team:t1") == logged
    finally:
        app.dependency_overrides.pop(get_access)


def test_work_orders_off_hides_the_jobs_side(api, world, monkeypatch):  # noqa: F811
    [job] = api.post(f"{M}/work-orders/generate", json={"horizon_days": 5}).json()["work_orders"]
    monkeypatch.setattr(config, "WORK_MANAGEMENT", False)
    assert api.get(f"{M}/work-orders/{job['id']}/parts-needed").status_code == 409
    assert api.put(f"{M}/work-orders/{job['id']}/store", json={"store_id": None}).status_code == 409
    assert api.put(f"{M}/work-orders/{job['id']}/planned-parts/{world['seal']}", json={"quantity": 1}).status_code == 409
    assert _row(api, world, "main")["needed"] == 0 and api.get(f"{M}/stores/run-out?days=60").status_code == 200


def test_the_stores_as_actions(env):  # noqa: F811
    async def go(client):
        async def call(action, **args):
            return await client.call_tool("maintenance", {"action": action, "args": args})

        store = _ok(await call("locations.create", name="Main store"))["id"]
        other = _ok(await call("locations.create", name="Quarry store"))["id"]
        seal = _ok(await call("parts.create", part_number="S-100", name="Seal", unit_cost=120))["id"]
        pump = _ok(await call("positions.create", name="Pump 1", location_id=store))["id"]
        _ok(await call("stores.set_levels", part_id=seal, location_id=store, reorder_point=2, keep_up_to=5, shelf="A1"))
        cleared = _ok(await call("stores.set_levels", part_id=seal, location_id=store, clear=["keep_up_to"]))
        order = _ok(await call("stores.order", part_id=seal, location_id=store, quantity=3, supplier="Bearing Supplies"))
        _ok(await call("stores.update_order", order_id=order["id"], quantity=4))
        got = _ok(await call("stores.receive", order_id=order["id"], quantity=3, unit_cost=125))
        _ok(await call("stores.undo_receipt", order_id=order["id"], receipt_id=got["receipt_id"]))
        _ok(await call("stores.receive", order_id=order["id"], quantity=3))
        # In a batch: a move and its undo; an order isn't called off without its name.
        batch = _ok(await call("apply", dry_run=False, operations=[
            {"do": "stores.move", "args": {"part_id": seal, "from_id": store, "to_id": other, "quantity": 1}}]))
        unsaid = await call("apply", dry_run=False, operations=[
            {"do": "stores.cancel_order", "args": {"order_id": order["id"]}}])
        _ok(await call("stores.cancel_order", order_id=order["id"], reason="None left"))
        _ok(await call("stores.set_place_store", location_id=store, store_id=store))
        job = _ok(await call("work_orders.open", position_id=pump, title="Fix the leak"))["id"]
        _ok(await call("stores.set_job_store", work_order_id=job, store_id=store))
        planned = _ok(await call("stores.plan_part", work_order_id=job, part_id=seal, quantity=9))
        reads = {kind: _ok(await call(f"store_data.{kind}", **args)) for kind, args in (
            ("stock", {}), ("run_out", {"days": 30}), ("to_buy", {}), ("orders", {"status": "closed"}),
            ("job", {"work_order_id": job}), ("place", {"location_id": store}), ("visits_short", {"subject_id": pump}))}
        guide = await client.call_tool("guide", {"action": "maintenance.stores.receive"})
        topic = await call("guide", topic="stores")
        return cleared, got, batch, unsaid.content[0].text, planned, reads, guide.content[0].text, topic.content[0].text

    cleared, got, batch, unsaid, planned, reads, guide, topic = _session(env["token"], go)
    assert (cleared["stock"][0]["keep_up_to"], cleared["stock"][0]["shelf"]) == (None, "A1")
    assert got["cost_offer"]["price"] == 125 and got["received"] == 3
    assert "stores.move" in str(batch["undo"]) and "confirm" in unsaid
    assert planned["short"] == 1 and reads["job"] == planned
    assert reads["run_out"]["short"][0]["short"] == 7 and reads["to_buy"]["rows"][0]["buy"] == 9
    assert reads["orders"]["orders"][0]["status"] == "cancelled" and reads["place"]["how"] == "own"
    assert {(r["location"]["name"], r["on_hand"]) for r in reads["stock"]["rows"]} == {("Main store", 2), ("Quarry store", 1)}
    assert "set_unit_cost" in guide and "store_data.run_out" in topic


# ---- the export, and a workspace that uses none of it -------------------------------------------------


def _tables(m):
    reader = export_all.Reader(m)
    return {t.file: [dict(zip([h for h, _ in t.columns], export_all.cells(row, [k for _, k in t.columns])))
                     for row in t.rows(reader)] for t in export_all.tables(m)}


def _plain_workspace():
    m = Maintenance(GraphStore(":memory:", PROJECTORS), "user-x", "tester")
    store, seal = m.create_location("Main store")["id"], m.create_part("S-100", "Seal", unit_cost=120)["id"]
    pump = m.create_position("Pump 1", location_id=store)["id"]
    m.adjust_stock(seal, store, 5, "received")
    return m, store, seal, pump, m.open_work_order(pump, "Fix the leak")["id"]


def test_the_export_has_it_all(api):  # noqa: F811
    m, store, seal, pump, job = _plain_workspace()
    m.signed_in_as = "Alex Moss"
    other = m.create_location("Quarry store")["id"]
    m.set_place_store(store, other)
    m.set_stock_levels(seal, store, shelf="Rack 4", keep_up_to=9)
    m.set_job_store(job, store)
    m.plan_job_part(job, seal, 2)
    order = m.place_part_order(seal, store, 3, supplier="Bearing Supplies", unit_cost=125)["id"]
    m.receive_part_order(order, 1)
    m.cancel_part_order(order, "None left")
    t = _tables(m)
    assert [(x["Shelf"], x["Keep up to"], x["Quantity"]) for x in t["stock"]] == [("Rack 4", 9, 6)]
    assert next(x for x in t["places"] if x["Id"] == store)["Parts come from"] == "Quarry store"
    assert t["work_orders"][0]["Parts chosen from"] == "Main store"
    assert [(x["Part id"], x["Quantity"]) for x in t["planned_parts"]] == [(seal, 2)]
    [row] = t["part_orders"]
    assert (row["Status"], row["Received"], row["Still to come"], row["Supplier"], row["Cancelled because"],
            row["Noted by"]) == ("cancelled", 1, 0, "Bearing Supplies", "None left", "Alex Moss")
    assert [(x["Part order id"], x["Quantity"], x["Price each"]) for x in t["part_receipts"]] == [(order, 1, 125)]


def test_a_workspace_that_uses_none_of_it_is_as_it_was():
    m, store, seal, pump, job = _plain_workspace()
    said, graph = len(m.s.log.since(0)), m.s.snapshot()
    pages = [m.part(seal), m.work_order(job), m.location(store), m.parts()]
    m.stores(), m.run_out(365), m.to_buy(365), m.job_parts(job), m.visits_short(pump)
    assert len(m.s.log.since(0)) == said and m.s.snapshot() == graph  # reading keeps nothing
    assert [m.part(seal), m.work_order(job), m.location(store), m.parts()] == pages
    assert m.run_out(365)["short"] == m.to_buy(365)["rows"] == []
    row = pages[0]["stock"][0]
    assert (row["quantity"], row["low"], row["shelf"], row["keep_up_to"]) == (5, False, "", None)
    t = _tables(m)
    assert t["part_orders"] == t["part_receipts"] == t["planned_parts"] == []
