"""The Assets list (Maintenance.places) and the items of your products read the store in
bulk (bulk_view.py): the same answers as asking row by row, in a number of store queries
that doesn't grow with the register."""

import contextlib

import pytest

from backend.maintenance.bulk_view import BulkView
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore

ORG = "org-bulk"
READS = ("node", "nodes", "out", "inn", "pairs", "edge", "edges_written")


def _maintenance():
    """A Maintenance whose store reads in bulk (as Neo4j's does; SQLite's reads row by row)."""
    m = Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester", as_of="2026-12-01")
    m.s.bulk_reads = True
    return m


@pytest.fixture()
def m():
    return _maintenance()


def _site(m, k: int) -> None:
    """One site with an area, a plant there and one at no place, each with fitted items,
    a replaced item, tasks (overdue, by use, in a package, on an item), an open work
    order, a failure mode, a spare placed at the area and a loose item."""
    site = m.create_location(f"Site {k}")["id"]
    area = m.create_location(f"Area {k}", parent_id=site)["id"]
    for name, loc in ((f"Plant {k}", area), (f"Skid {k}", None)):
        top = m.create_position(name, location_id=loc)["id"]
        line = m.create_position(f"{name} line", parent_id=top)["id"]
        pump = m.create_position(f"{name} pump", parent_id=line, position_class="Pump")["id"]
        m.create_position(f"{name} motor", parent_id=line)
        m.fit(pump, new_item={"name": f"{name} pump unit", "serial": f"{name}-1"}, on="2025-01-01")
        old = m.create_position(f"{name} fan", parent_id=top)["id"]
        m.fit(old, new_item={"name": f"{name} fan 1"}, on="2024-01-01")
        m.remove(old, on="2025-06-01")
        m.fit(old, new_item={"name": f"{name} fan 2"}, on="2025-06-02")
        m.create_task(pump, f"{name} inspect", 6, "months", start="2026-01-01")
        m.create_task(line, f"{name} walk down", 2, "weeks", start="2026-11-20")
        meter = m.add_point(pump, f"{name} hours", kind="counter", unit="hours")["id"]
        m.record_reading(meter, 100, on="2026-10-01")
        m.record_reading(meter, 400, on="2026-11-30")
        m.create_task(pump, f"{name} overhaul", 500, "hours")
        packaged = m.create_task(top, f"{name} grease", 1, "months", start="2026-11-01")["id"]
        m.create_package(f"{name} round", position_id=top, every=1, unit="months", tasks=[packaged])
        m.open_work_order(line, f"{name} leak")
        m.add_failure_mode(pump, f"{name} seal wears")
        spare = m.create_item(f"{name} spare seal")["id"]
        m.place_item(spare, area)
    m.create_item(f"Loose {k}")


def _register(m, sites: int) -> None:
    for k in range(sites):
        _site(m, k)
    product = m.create_product("Widget", part_number="W-1")["id"]
    for k in range(sites):
        m.build_item(product, f"W{k}", dry_run=False)


def _row_by_row(m, monkeypatch):
    monkeypatch.setattr(Maintenance, "_read_in_bulk", lambda self, *a: contextlib.nullcontext())
    m.s.read_cache.clear()  # worked out again, not the kept answer


def _count_reads(m) -> list:
    n = [0]
    for name in READS:
        real = getattr(m.s, name, None)
        if real is None:
            continue

        def counted(*a, _real=real, **k):
            n[0] += 1
            return _real(*a, **k)

        setattr(m.s, name, counted)
    return n


def test_the_same_answers_as_row_by_row(m, monkeypatch):
    _register(m, 2)
    bulk = (m.places(), m.product_items_list())
    _row_by_row(m, monkeypatch)
    assert (m.places(), m.product_items_list()) == bulk
    # Real numbers, not blanks from a read that missed something.
    places, items = bulk
    assert {p["name"]: p["positions"] for p in places["places"]} == {"Site 0": 5, "Site 1": 5}
    assert all(p["due"] and p["overdue"] and p["open_work_orders"] == 1 for p in places["places"])
    assert {r["name"] for r in places["not_placed"]["roots"]} >= {"Skid 0", "Skid 1"}
    assert len(items["items"]) == 2


def test_store_queries_dont_grow_with_the_register(m):
    _register(m, 1)
    n = _count_reads(m)
    m.places()
    small = n[0]
    m.product_items_list()
    small_items = n[0] - small

    big = _maintenance()
    _register(big, 4)
    n = _count_reads(big)
    big.places()
    assert n[0] == small, "the Assets list asks the store more often in a bigger register"
    assert n[0] < 40
    before = n[0]
    big.product_items_list()
    assert n[0] - before == small_items


def test_bulk_view_gives_the_stores_ends_in_its_order(m):
    """Several ends of one edge type (an item's fitments, a position's) come back in the
    store's own order; ends of a label not read go to the store."""
    _register(m, 1)
    view = BulkView(m.s, ORG, Maintenance.BULK_LABELS, Maintenance.BULK_TYPES)
    ids = [p["id"] for p in m.s.nodes(ORG, "Position")] + [i["id"] for i in m.s.nodes(ORG, "Item")]
    for nid in ids:
        for type in ("PART_OF", "AT", "IN", "ON", "LOCATED_AT"):
            assert view.out(ORG, nid, type) == m.s.out(ORG, nid, type)
            assert view.inn(ORG, nid, type) == m.s.inn(ORG, nid, type)
        assert view.node(ORG, nid) == m.s.node(ORG, nid)
    assert any(len(view.inn(ORG, nid, "AT")) > 1 for nid in ids)
    # Measurement points aren't read in bulk: a position's ON ends then come from the store.
    pump = next(p["id"] for p in m.s.nodes(ORG, "Position") if p["name"] == "Plant 0 pump")
    assert {n["label"] for n in view.inn(ORG, pump, "ON")} >= {"MeasurementPoint", "Task"}
    # A copy each time: changing one answer doesn't change the next.
    view.node(ORG, pump)["name"] = "changed"
    assert view.node(ORG, pump)["name"] == "Plant 0 pump"


def test_ends_of_one_label_are_the_ends_with_the_others_left_out(m):
    """``inn(..., label)``: from the store, from a bulk view, and inside an event, where what it has just
    written counts."""
    _register(m, 1)
    pumps = [p["id"] for p in m.s.nodes(ORG, "Position")]
    # One view with the measurement points read, one that has to ask the store for them.
    few = tuple(x for x in Maintenance.BULK_LABELS if x != "MeasurementPoint")
    views = [BulkView(m.s, ORG, labels, Maintenance.BULK_TYPES) for labels in (Maintenance.BULK_LABELS, few)]
    seen = set()
    for pid in pumps:
        every = m.s.inn(ORG, pid, "ON")
        for label in ("Task", "MeasurementPoint", "WorkOrder", "Reading"):
            wanted = [n for n in every if n["label"] == label]
            seen |= {label} if wanted else set()
            assert all(at.inn(ORG, pid, "ON", label) == wanted for at in (m.s, *views))
    assert seen == {"Task", "MeasurementPoint", "WorkOrder"}

    found = {}

    def project(s, org, p):
        s.put_node(org, "new", "Task", {"name": "New"})
        s.put_edge(org, "ON", "new", p["id"])
        found.update({label: [n["id"] for n in s.inn(org, p["id"], "ON", label)] for label in ("Task", "WorkOrder")})

    s = GraphStore(":memory:", {**PROJECTORS, "test.wrote": project})
    top = Maintenance(s, ORG, "tester").create_position("Pump")["id"]
    old = Maintenance(s, ORG, "tester").open_work_order(top, "Leak")["id"]
    s.apply(ORG, "test.wrote", {"id": top})
    assert found == {"Task": ["new"], "WorkOrder": [old]}


def test_the_list_is_kept_until_the_graph_changes(m):
    """A second load in the same day is the kept answer, asking the store nothing; any
    change works it out again."""
    _register(m, 1)
    first = m.places()
    n = _count_reads(m)
    assert m.places() == first
    assert n[0] <= 2  # the read token only
    m.create_location("Site new")
    assert "Site new" in [p["name"] for p in m.places()["places"]]
    # Another day: worked out again for that day.
    now = {p["name"]: p["overdue"] for p in m.places()["places"]}
    later = {p["name"]: p["overdue"] for p in Maintenance(m.s, ORG, "tester", as_of="2027-06-01").places()["places"]}
    assert later["Site 0"] > now["Site 0"]
