"""Setting an asset up many parts at once: Add several (positions from a
pattern and a count) and Fit every empty position new on a date, each previewed first and
undone while nothing has changed; the routes and the MCP actions."""

import pytest

from backend.maintenance.bulk_setup import several_names
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance, NotFound
from backend.maintenance.store import GraphStore
from backend.tests.test_maintenance_mcp import _do, _ok, _session
from backend.tests.test_maintenance_mcp import env  # noqa: F401
from backend.tests.test_maintenance_products import api  # noqa: F401

M = "/api/maintenance"


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-bulk", "tester")


def _names_inside(m, parent_id):
    return sorted(c["name"] for c in m._live_children(parent_id, "Position"))


def test_several_names():
    assert several_names("Motor {n}", 3) == ["Motor 1", "Motor 2", "Motor 3"]
    assert several_names("Leg", 2, start=0) == ["Leg 0", "Leg 1"]
    assert several_names("M{n}-A", 2, start=7) == ["M7-A", "M8-A"]
    for bad in ((0, 1), (101, 1), ("x", 1), (2, -1)):
        with pytest.raises(Invalid):
            several_names("Motor {n}", *bad)
    with pytest.raises(Invalid):
        several_names("  ", 2)


def test_add_several_previews_makes_skips_and_undoes(m):
    product = m.create_product("IN-8 drone", part_number="IN-8", rev="A")["id"]
    m.create_position("Motor 2", parent_id=product)
    before = m.s.event_count(m.org)
    dry = m.add_several_positions(product, "Motor {n}", 8, tag_pattern="M{n}", position_class="Motor")
    assert dry["dry_run"] is True and dry["count"] == 7 and dry["skipped"] == ["Motor 2"]
    assert dry["names"][0] == "Motor 1" and dry["names"][-1] == "Motor 8"
    assert m.s.event_count(m.org) == before  # a preview writes nothing
    done = m.add_several_positions(product, "Motor {n}", 8, tag_pattern="M{n}", position_class="Motor", dry_run=False)
    assert len(done["positions"]) == 7 and _names_inside(m, product) == [f"Motor {i}" for i in range(1, 9)]
    p8 = m.position(done["positions"][-1]["id"])
    assert p8["tag"] == "M8" and p8["position_class"] == "Motor"
    assert done["undo"][0] == {"do": "positions.retire", "args": {"position_id": done["positions"][-1]["id"]},
                              "confirm": "Motor 8"}
    # Run twice: nothing new.
    assert m.add_several_positions(product, "Motor {n}", 8, dry_run=False)["count"] == 0
    snap = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == snap
    out = m.undo_add_several(done["position_ids"])
    assert out["undone"] == 7 and _names_inside(m, product) == ["Motor 2"]


def test_add_several_from_a_list_of_names(m):
    product = m.create_product("TR-90 haul truck", part_number="TR-90", rev="A")["id"]
    m.create_position("Engine", parent_id=product)
    listed = ["Engine", " Transmission ", "", "Hydraulic pump"]
    dry = m.add_several_positions(product, None, None, names=listed)
    assert dry["names"] == ["Transmission", "Hydraulic pump"] and dry["skipped"] == ["Engine"]
    done = m.add_several_positions(product, None, None, names=listed, dry_run=False)
    assert [p["name"] for p in done["positions"]] == ["Transmission", "Hydraulic pump"]
    assert _names_inside(m, product) == ["Engine", "Hydraulic pump", "Transmission"]
    assert m.undo_add_several(done["position_ids"])["undone"] == 2
    with pytest.raises(Invalid, match="twice"):
        m.add_several_positions(product, None, None, names=["Pump", "pump"], dry_run=False)
    for bad in ([], ["  "], "Pump", [f"P{i}" for i in range(101)]):
        with pytest.raises(Invalid):
            m.add_several_positions(product, None, None, names=bad)
    assert _names_inside(m, product) == ["Engine"]


def test_undo_add_several_refused_once_changed(m):
    top = m.create_position("Pump station")["id"]
    done = m.add_several_positions(top, "Pump {n}", 2, dry_run=False)
    m.fit(done["position_ids"][0], new_item={"name": "Pump"}, on="2025-01-01")
    with pytest.raises(Invalid, match="changed since"):
        m.undo_add_several(done["position_ids"])
    assert len(_names_inside(m, top)) == 2  # all or nothing
    with pytest.raises(NotFound):
        m.add_several_positions("nope", "X {n}", 2, dry_run=False)


def _built_drone(m):
    product = m.create_product("IN-8 drone", part_number="IN-8", rev="A")["id"]
    m.add_several_positions(product, "Motor {n}", 3, dry_run=False)
    bay = m.create_position("Landing gear", parent_id=product)["id"]
    m.add_several_positions(bay, "Leg {n}", 2, dry_run=False)
    built = m.build_item(product, "0031", dry_run=False)
    return product, built["top_position_id"]


def test_fit_every_empty_on_a_built_item(m):
    product, top = _built_drone(m)
    with pytest.raises(Invalid, match="Say when"):
        m.fit_every_empty(top)
    with pytest.raises(Invalid, match="product's design"):
        m.fit_every_empty(product, "2025-06-02")
    before = m.s.event_count(m.org)
    dry = m.fit_every_empty(top, "2025-06-02")
    assert m.s.event_count(m.org) == before
    # The top holds the built item already; everything else is empty, top first then by name.
    assert [r["path"] for r in dry["positions"]] == [
        "Landing gear", "Landing gear › Leg 1", "Landing gear › Leg 2", "Motor 1", "Motor 2", "Motor 3"]
    leaves = m.fit_every_empty(top, "2025-06-02", leaves_only=True)
    assert leaves["count"] == 5 and leaves["left_empty"][0]["name"] == "Landing gear"
    done = m.fit_every_empty(top, "2025-06-02", leaves_only=True, dry_run=False)
    assert len(done["fitments"]) == 5
    motor = next(r for r in done["positions"] if r["position"] == "Motor 1")
    pos = m.position(motor["position_id"])
    assert pos["fitted"]["item"]["name"] == "Motor 1" and pos["fitted"]["from"] == "2025-06-02"
    assert m.fit_every_empty(top, "2025-06-02", leaves_only=True)["count"] == 0  # nothing left to fit
    snap = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == snap
    undone = m.undo_fit_every_empty(done["fitments"])
    assert undone["undone"] == 5 and m.position(motor["position_id"])["fitted"] is None
    assert all(m.s.node(m.org, f["item_id"])["retired"] for f in done["fitments"])


def test_undo_fit_every_empty_refused_after_a_replacement(m):
    _, top = _built_drone(m)
    done = m.fit_every_empty(top, "2025-06", leaves_only=True, dry_run=False)
    assert done["from_precision"] == "month"
    first = done["fitments"][0]
    m.remove(first["position_id"], "2026-03-02", "planned")
    with pytest.raises(Invalid, match="nothing was undone"):
        m.undo_fit_every_empty(done["fitments"])
    assert m.position(done["fitments"][1]["position_id"])["fitted"] is not None


def test_fit_every_empty_at_a_place(m):
    site = m.create_location("Lagoon")["id"]
    pump = m.create_position("Dredge pump", location_id=site)["id"]
    impeller = m.create_position("Impeller", parent_id=pump, position_class="Impeller")["id"]
    out = m.fit_every_empty(site, "2024-01-01", name_from="class", dry_run=False)
    assert {r["position_id"] for r in out["positions"]} == {pump, impeller}
    assert m.position(impeller)["fitted"]["item"]["name"] == "Impeller"


def test_the_routes(api):  # noqa: F811
    product = api.post(f"{M}/products", json={"name": "IN-8", "part_number": "IN-8"}).json()["id"]
    dry = api.post(f"{M}/setup/add-several", json={"parent_id": product, "pattern": "Motor {n}", "count": 8})
    assert dry.status_code == 200 and dry.json()["dry_run"] is True and dry.json()["count"] == 8
    real = api.post(f"{M}/setup/add-several", json={"parent_id": product, "pattern": "Motor {n}", "count": 8,
                                                     "dry_run": False}).json()
    assert len(real["position_ids"]) == 8
    built = api.post(f"{M}/products/{product}/build", json={"serial": "0007", "dry_run": False, "on": "2025-06-02"}).json()
    no_date = api.post(f"{M}/setup/fit-every-empty", json={"root_id": built["top_position_id"]})
    assert no_date.status_code == 422 and "Say when" in no_date.json()["detail"]
    fitted = api.post(f"{M}/setup/fit-every-empty", json={"root_id": built["top_position_id"], "on": "2025-06-02",
                                                           "dry_run": False}).json()
    assert len(fitted["fitments"]) == 8
    assert api.post(f"{M}/setup/fit-every-empty/undo", json={"fitments": fitted["fitments"]}).json()["undone"] == 8
    assert api.post(f"{M}/setup/add-several/undo", json={"position_ids": real["position_ids"]}).json()["undone"] == 8
    bad = api.post(f"{M}/setup/add-several", json={"parent_id": product, "pattern": "X", "count": 0})
    assert bad.status_code == 422


def test_over_mcp(env):  # noqa: F811
    async def flow(client):
        made = _ok(await _do(client, "maintenance", "products.create", name="IN-8", part_number="IN-8"))
        dry = _ok(await _do(client, "maintenance", "positions.add_many", parent_id=made["id"],
                            pattern="Leg {n}", count=4))
        real = _ok(await _do(client, "maintenance", "positions.add_many", parent_id=made["id"],
                             pattern="Leg {n}", count=4, start="1", dry_run=False))
        built = _ok(await _do(client, "maintenance", "products.build", product_id=made["id"], serial="1",
                              dry_run=False, on="2025-06-02"))
        fit = _ok(await _do(client, "maintenance", "fitments.fit_empty", root_id=built["top_position_id"],
                            on="2025-06-02", dry_run=False))
        undo = _ok(await client.call_tool("maintenance", {"action": "apply", "dry_run": False,
                                                          "operations": fit["undo"]}))
        return dry, real, fit, undo

    dry, real, fit, undo = _session(env["token"], flow)
    assert dry["dry_run"] is True and dry["names"] == ["Leg 1", "Leg 2", "Leg 3", "Leg 4"]
    assert len(real["positions"]) == 4 and len(fit["fitments"]) == 4
    assert undo["applied"] == 8
