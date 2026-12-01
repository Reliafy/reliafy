"""A position marked as never failing (planning #1008): "Doesn't fail (always works)" instead of
"No model yet". The mark, its undo and a rebuilt graph; the position and tree reads; an RBD built
from what's inside draws it as a Working block, never a placeholder; an item built from a
product's design keeps the mark; the route and the MCP action."""

import pytest

from backend.maintenance import rbd_derive
from backend.maintenance.service import PROJECTORS, Maintenance, NotFound
from backend.maintenance.store import GraphStore
from backend.tests.test_maintenance_mcp import _do, _ok, _session
from backend.tests.test_maintenance_mcp import env  # noqa: F401
from backend.tests.test_maintenance_products import api  # noqa: F401


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-nf", "tester")


def test_mark_and_unmark(m):
    skid = m.create_position("Skid")["id"]
    frame = m.create_position("Base frame", parent_id=skid)["id"]
    assert m.position(frame)["never_fails"] is False
    assert m.set_never_fails(frame, True)["never_fails"] is True
    before = m.s.event_count(m.org)
    m.set_never_fails(frame, True)  # already so: nothing written
    assert m.s.event_count(m.org) == before
    rows = {r["id"]: r for r in m.tree_rows()["positions"]}
    assert rows[frame].get("never_fails") is True and "never_fails" not in rows[skid]
    snap = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == snap
    assert m.set_never_fails(frame, False)["never_fails"] is False
    with pytest.raises(NotFound):
        m.set_never_fails("nope", True)


def test_rbd_draws_it_working(m):
    skid = m.create_position("Skid")["id"]
    frame = m.create_position("Base frame", parent_id=skid)["id"]
    m.create_position("Pump A", parent_id=skid)
    m.set_never_fails(frame, True)
    out = rbd_derive.build(m, skid)
    assert out["placeholders"] == ["Pump A"]
    block = next(n for n in out["graph"]["nodes"] if n.get("label") == "Base frame")
    assert block["data"] == {"state": "working"}


def test_built_items_keep_the_mark(m):
    product = m.create_product("PS-2 skid", part_number="PS-2")["id"]
    frame = m.create_position("Base frame", parent_id=product)["id"]
    m.set_never_fails(frame, True)
    top = m.build_item(product, "S1", dry_run=False)["top_position_id"]
    built = next(c for c in m._live_children(top, "Position") if c["name"] == "Base frame")
    assert m.position(built["id"])["never_fails"] is True


def test_route(api):  # noqa: F811
    pid = api.post("/api/maintenance/positions", json={"name": "Frame"}).json()["id"]
    r = api.post(f"/api/maintenance/positions/{pid}/never-fails", json={"never_fails": True})
    assert r.status_code == 200 and r.json()["never_fails"] is True
    r = api.post(f"/api/maintenance/positions/{pid}/never-fails", json={"never_fails": False})
    assert r.json()["never_fails"] is False


def test_over_mcp(env):  # noqa: F811
    async def flow(client):
        p = _ok(await _do(client, "maintenance", "positions.create", name="Frame"))
        return _ok(await _do(client, "maintenance", "positions.update", position_id=p["id"], never_fails=True))

    assert _session(env["token"], flow)["never_fails"] is True


def test_an_unbuilt_design_class_has_costs(m):
    """A design position's costs fold reads its class before any item is built from it."""
    product = m.create_product("PS-2 skid", part_number="PS-2")["id"]
    pump = m.create_position("Pump A", parent_id=product)["id"]
    got = m.position_class(f"design:{pump}")
    assert got["class_key"] == f"design:{pump}" and got["positions"] == 0
    m.set_class_costs(f"design:{pump}", planned_cost=3000, failure_cost=14000)
    assert m.position_class(f"design:{pump}")["costs"]["failure_cost"] == 14000
    with pytest.raises(NotFound):
        m.position_class("design:nope")
