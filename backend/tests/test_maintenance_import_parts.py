"""The parts catalogue from another system: parts, their stores and what's on the shelf."""

from __future__ import annotations

import pytest

from backend.maintenance import importer
from backend.maintenance.imports.cells import Numbers
from backend.maintenance.imports.problems import ImportProblems
from backend.tests.test_maintenance_import_profiles import fresh, rebuilt

HEAD = ("Material", "Material Description", "Manufacturer", "Mfr Part Number", "BUn", "Moving average price", "Crcy",
        "Storage location", "Unrestricted", "Reorder Point", "ABC Indicator", "Functional loc.")
STOCK = [dict(zip(HEAD, row)) for row in (
    ("0001100200", "BEARING 6205-2RS", "SKF", "6205-2RS", "EA", "12,50", "EUR", "Main store", "4", "2", "A", "Mill / Pump"),
    ("0001100200", "BEARING 6205-2RS", "SKF", "6205-2RS", "EA", "12,50", "EUR", "Mill / Workshop", "1", "", "A", "Mill / Pump"),
    ("0001100318", "SEAL KIT T21", "John Crane", "T-21", "EA", "1.212,50", "EUR", "Main store", "0", "1", "C", ""),
    ("0001100452", "GREASE EP2", "", "", "KG", "8,2", "EUR", "", "", "", "C", ""),
)]
MAPPING = {
    "columns": {"external_id": "Material", "name": "Material Description", "manufacturer": "Manufacturer",
                "part_number": "Mfr Part Number", "unit": "BUn", "cost": "Moving average price", "currency": "Crcy",
                "store": "Storage location", "on_hand": "Unrestricted", "reorder_point": "Reorder Point",
                "critical": "ABC Indicator", "position": "Functional loc."},
    "values": {"critical": {"A": "yes", "*": "no"}},
}


@pytest.fixture()
def m():
    m = fresh()
    importer.run(m, [{"position": "Mill > Pump", "item": "KSB", "serial": "E-1", "fitted": "2018-03-04"}])
    return m


def bring(m, rows=STOCK, profile=MAPPING, **kw) -> dict:
    return importer.run(m, rows, profile=profile, kind="parts", **kw)


def catalogue(m) -> dict:
    return {p["part_number"]: p for p in m.parts()}


def test_parts_come_in_with_their_stock_and_reorder_points(m):
    said = bring(m)
    assert {k: v for k, v in said.items() if isinstance(v, int) and v and k not in ("dry_run",)} == {
        "rows": 4, "new": 4, "parts_created": 3, "stores_created": 3, "stocked": 2, "reorder_points": 2, "listed": 1}
    here = catalogue(m)
    bearing = here["6205-2RS"]
    assert (bearing["name"], bearing["manufacturer"], bearing["unit"], bearing["unit_cost"], bearing["currency"]) == (
        "BEARING 6205-2RS", "SKF", "EA", 12.5, "EUR")
    assert bearing["external_id"] == "0001100200" and bearing["on_hand"] == 5
    assert {(s["location"]["name"], s["quantity"], s["reorder_point"]) for s in bearing["stock"]} == {
        ("Main store", 4, 2), ("Workshop", 1, None)}
    assert here["T-21"]["unit_cost"] == 1212.5 and here["T-21"]["low"] is True  # none on hand, and it reorders at 1
    # Critical, for the pump: on the pump's parts list, so it counts among the critical spares.
    assert [u["position"]["name"] for u in bearing["used_at"]] == ["Pump"] and bearing["critical_min"] == 1
    assert here["0001100452"]["name"] == "GREASE EP2"  # no other part number: its own is
    rebuilt(m)


def test_the_same_sheet_again_adds_nothing_and_a_dry_run_writes_nothing(m):
    before = m.s.snapshot()
    assert bring(m, dry_run=True)["parts_created"] == 3 and m.s.snapshot() == before
    bring(m)
    seen, before = m.s.event_count(m.org), m.s.snapshot()
    assert bring(m)["new"] == 0 and m.s.event_count(m.org) == seen and m.s.snapshot() == before


def test_shelves_and_levels_come_in_where_nothing_is_set(m):
    """Another system's bin and maximum: taken for stock that has none here, and never over what somebody set."""
    bring(m)
    profile = {**MAPPING, "columns": {**MAPPING["columns"], "shelf": "Storage Bin", "keep_up_to": "Maximum stock"}}
    more = [{**row, "Storage Bin": bin, "Maximum stock": most} for row, bin, most in zip(
        STOCK, ("A-04-2", "", "B-11", ""), ("10", "0", "0,5", ""))]
    said = bring(m, more, profile)
    assert said["levels"] == 2 and any("less than the reorder point" in n for n in said["notes"])

    def held(number, store):
        row = next(s for s in catalogue(m)[number]["stock"] if s["location"]["name"] == store)
        return row["shelf"], row["keep_up_to"], row["quantity"]

    assert held("6205-2RS", "Main store") == ("A-04-2", 10, 4) and held("6205-2RS", "Workshop") == ("", None, 1)
    assert held("T-21", "Main store") == ("B-11", None, 0)
    seen = m.s.event_count(m.org)
    more[0]["Storage Bin"] = "Z-99"
    assert bring(m, more, profile)["new"] == 0 and m.s.event_count(m.org) == seen
    rebuilt(m)


def test_what_is_here_already_is_left_as_it_is(m):
    pid = m.create_part("6205-2rs", "Deep groove bearing", manufacturer="skf", unit_cost=10)["id"]
    lid = m.create_location("Main store")["id"]
    m.adjust_stock(pid, lid, 9)
    said = bring(m)
    part = m.part(pid)
    assert part["name"] == "Deep groove bearing" and part["unit_cost"] == 10 and part["external_id"] == "0001100200"
    assert {(s["location"]["name"], s["quantity"]) for s in part["stock"]} == {("Main store", 9), ("Workshop", 1)}
    assert said["ids_added"] == 1 and said["parts_created"] == 2
    assert any("another unit cost, left as it is" in n for n in said["notes"])
    assert any("another quantity" in n and "stock count" in n for n in said["notes"])


def test_a_part_number_is_one_part_whoever_makes_it(m):
    m.create_part("6205", "Bearing", manufacturer="SKF")
    assert bring(m, [{"part number": "6205", "description": "Bearing"}], None)["already_there"] == 1  # no maker said
    with pytest.raises(ImportProblems, match="6205 is already in the catalogue, made by SKF; this row's is made by NSK"):
        bring(m, [{"part number": "6205", "maker": "NSK"}], None)


def test_a_critical_part_with_no_position_keeps_the_mark(m):
    said = bring(m, [{"part number": "X1", "description": "Rotor", "critical": "yes"}], None)
    assert catalogue(m)["X1"]["critical"] is True and catalogue(m)["X1"]["critical_min"] is None
    assert any("with no position it's for" in n for n in said["notes"])


def test_mistakes_are_said_by_row_and_column_and_nothing_goes_in(m):
    before = m.s.snapshot()
    rows = [
        {"part number": "A", "unit cost": "cheap"},
        {"part number": "", "description": "No number"},
        {"part number": "B", "on hand": "3"},
        {"part number": "C", "on hand": "-3", "store": "Main"},
        {"part number": "D", "currency": "Dollars"},
        {"part number": "E", "description": "One"},
        {"part number": "E", "description": "Another"},
        {"part number": "F", "store": "Main", "on hand": "3"},
        {"part number": "F", "store": "main", "on hand": "4"},
        {"part number": "G", "unit cost": "1", "currency": "AUD"},
        {"part number": "H", "unit cost": "1", "currency": "USD"},
    ]
    rows = [{**dict.fromkeys(("part number", "description", "unit cost", "currency", "store", "on hand"), ""), **r} for r in rows]
    with pytest.raises(ImportProblems) as err:
        bring(m, rows, None)
    said = [(p["rows"], p["column"], p["text"]) for p in err.value.problems]

    def has(rows, column, part):
        assert any(r == rows and c == column and part in t for r, c, t in said), (rows, column, said)
    has([2], "unit cost", "'cheap' isn't a number")
    has([3], "part number", "no part number")
    has([4], "store", "a quantity but no store")
    has([5], "on hand", "can't be negative")
    has([6], "currency", "three-letter code")
    has([], "description", "Rows 7 and 8 are both part E, and they differ")
    has([], "store", "Rows 9 and 10 are both part F in main, with different quantities")
    has([], "currency", "AUD (1 rows), USD (1 rows)")
    assert m.s.snapshot() == before


def test_costs_stay_in_one_currency(m):
    bring(m)
    with pytest.raises(ImportProblems, match="The costs are in AUD, and those of the parts here in EUR"):
        bring(m, [{"part number": "Z", "cost": "3", "currency": "AUD"}], None)


def test_a_store_is_found_by_its_name_or_its_path(m):
    site = m.create_location("Site A")["id"]
    m.create_location("Store", parent_id=site)
    m.create_location("Store", parent_id=m.create_location("Site B")["id"])
    with pytest.raises(ImportProblems, match="2 locations called Store here: give the store's path"):
        bring(m, [{"part number": "A", "store": "Store", "on hand": "1"}], None)
    assert bring(m, [{"part number": "A", "store": "Site A > Store", "on hand": "1"}], None)["stores_created"] == 0


@pytest.mark.parametrize("cells, read", [
    (["1,234", "0.5"], [1234, 0.5]), (["1.234", "12,5"], [1234, 12.5]), (["1.234,50", "1.234"], [1234.5, 1234]),
    (["1,234"], [1234]), (["1.234"], [1.234]), (["$1,200.00", "3.5 h", "AUD 7"], [1200, 3.5, 7]),
    (["1 234,5", "1'200.5"], [1234.5, 1200.5]), (["", "-", "n/a"], [None, None, None]),
])
def test_a_number_reads_as_the_sheet_writes_them(cells, read):
    numbers = Numbers()
    numbers.settle(cells)
    assert [numbers.read(c) for c in cells] == read
