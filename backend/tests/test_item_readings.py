"""Readings for the items built from a design, many at once: the design's Readings table, and the tree sheet's
Built items (backend/maintenance/item_readings.py)."""
import csv
import io
from types import SimpleNamespace

import pytest
from openpyxl import load_workbook

from backend.maintenance import hierarchy, item_readings
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore

LIVES = {"engine": "Hours", "tyres": "km", "frame": "years"}


def fetch(_kind, model_id):
    return SimpleNamespace(results={"unit": LIVES[model_id]}) if model_id in LIVES else None  # a saved Model


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), "org", "tester")


def fleet(m, serials=("HT-01", "HT-02"), name="Haul truck"):
    """A truck design (engine and transmission lives in hours, tyres in km, a frame in years), and its items."""
    design = m.create_product(name, part_number=f"P-{name}")["id"]
    line = m.create_position("Driveline", parent_id=design)["id"]
    for label, model, parent in (("Engine", "engine", line), ("Transmission", "engine", line),
                                 ("Tyres", "tyres", design), ("Frame", "frame", design)):
        m.link_position_model(m.create_position(label, parent_id=parent)["id"], "model", model, name=label)
    return design, {s: m.build_item(design, s, dry_run=False, date_unknown=True)["top_position_id"] for s in serials}


def part(m, top, name):
    return next(p["id"] for p in m._tree_positions(top) if p["name"] == name)


def rebuilt(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def last(m, top, name, unit="hours"):
    point = item_readings.Meters(m).find(part(m, top, name) if name else top, unit)
    got = point and item_readings.Meters(m).last(point)
    return got and (got["value"], got["on"])


# ---- the design's table ----------------------------------------------------------------------

def test_the_table_has_a_row_an_item_and_a_column_a_meter(m):
    design, tops = fleet(m)
    m.add_point(part(m, tops["HT-01"], "Engine"), "Hour meter", kind="counter", unit="hours")
    m.record_reading(m.s.nodes("org", "MeasurementPoint")[0]["id"], 8000, on="2026-01-05")
    out = item_readings.table(m, fetch, design)
    # The whole truck first, in each unit its parts' lives count; then each part that has one. The frame's life is in
    # years: its age comes from its dates, not a meter.
    assert [(x["whole"], x["path"], x["unit"]) for x in out["meters"]] == [
        (True, "", "hours"), (True, "", "km"), (False, "Driveline > Engine", "hours"),
        (False, "Driveline > Transmission", "hours"), (False, "Tyres", "km")]
    assert [i["serial"] for i in out["items"]] == ["HT-01", "HT-02"] and out["left_out"] == 0
    engine = out["meters"][2]["key"]
    assert out["items"][0]["cells"][engine] == {"position_id": part(m, tops["HT-01"], "Engine"), "value": 8000.0,
                                                "on": "2026-01-05", "fed": False}
    assert out["items"][1]["cells"][engine]["value"] is None


def test_readings_go_on_every_item_at_once_and_a_same_day_one_corrects(m):
    design, tops = fleet(m)
    rows = [{"position_id": tops["HT-01"], "unit": "hours", "value": "8,000"},
            {"position_id": tops["HT-02"], "unit": "hours", "value": 14600},
            {"position_id": part(m, tops["HT-02"], "Engine"), "unit": "Hours", "value": 200}]
    out = item_readings.save(m, design, rows, on="2026-03-02")
    assert (out["ok"], out["saved"], out["counters"], out["problems"]) == (True, 3, 3, [])
    assert last(m, tops["HT-01"], None) == (8000.0, "2026-03-02")
    assert last(m, tops["HT-02"], "Engine") == (200.0, "2026-03-02")
    # A slip put right the same day replaces the reading; the same figure again does nothing.
    out = item_readings.save(m, design, [rows[0] | {"value": 8100}, rows[1]], on="2026-03-02")
    assert (out["saved"], out["counters"]) == (1, 0)
    assert last(m, tops["HT-01"], None) == (8100.0, "2026-03-02")
    out = item_readings.save(m, design, [rows[0] | {"value": 8300}], on="2026-04-02")
    assert out["saved"] == 1 and last(m, tops["HT-01"], None) == (8300.0, "2026-04-02")
    assert len(m.s.nodes("org", "MeasurementPoint")) == 3  # never a second counter
    rebuilt(m)


def test_one_wrong_reading_and_nothing_is_written(m):
    design, tops = fleet(m)
    item_readings.save(m, design, [{"position_id": tops["HT-01"], "unit": "hours", "value": 8000}], on="2026-03-02")
    log = len(m.s.nodes("org", "Reading"))
    lone = m.create_position("Somewhere else")["id"]
    out = item_readings.save(m, design, [
        {"position_id": tops["HT-02"], "unit": "hours", "value": 100},
        {"position_id": tops["HT-01"], "unit": "hours", "value": 7000},
        {"position_id": lone, "unit": "hours", "value": 1},
        {"position_id": part(m, tops["HT-01"], "Engine"), "unit": "years", "value": 3},
        {"position_id": part(m, tops["HT-01"], "Tyres"), "unit": "km", "value": "lots"}], on="2026-03-09")
    assert not out["ok"] and out["saved"] == 0 and len(m.s.nodes("org", "Reading")) == log
    said = [p["text"] for p in out["problems"]]
    assert "a counter only goes up" in said[0] and "8000 on 2026-03-02" in said[0]
    assert "on an item built from Haul truck" in said[1]
    assert "A counter counts use" in said[2] and "isn't a number" in said[3]
    early = item_readings.save(m, design, [{"position_id": tops["HT-01"], "unit": "hours", "value": 7000}], on="2026-01-01")
    assert "was read on 2026-03-02 (8000), after 2026-01-01" in early["problems"][0]["text"]
    with pytest.raises(Invalid, match="isn't a product"):
        item_readings.table(m, fetch, lone)


def test_a_replaced_meters_readings_are_typed_and_shown_as_the_new_one_shows_them(m):
    design, tops = fleet(m)
    top = tops["HT-01"]
    row = {"position_id": top, "unit": "hours"}
    item_readings.save(m, design, [row | {"value": 9000}], on="2026-03-02")
    point = item_readings.Meters(m).find(top, "hours")
    low = item_readings.save(m, design, [row | {"value": 40}], on="2026-03-09")
    assert "Meter replaced" in low["problems"][0]["text"]
    m.replace_meter(point["id"], 3, last_reading=9000, on="2026-03-05")
    key = f"{design}:hours"
    shown = item_readings.table(m, fetch, design)["items"][0]["cells"][key]
    assert (shown["value"], shown["on"]) == (3.0, "2026-03-05")
    # The day it was replaced, another figure is a replacement to correct, not a reading; nothing is written.
    again = item_readings.save(m, design, [row | {"value": 5}, {"position_id": tops["HT-02"], "unit": "hours", "value": 7}],
                               on="2026-03-05")
    assert not again["ok"] and "was replaced on 2026-03-05" in again["problems"][0]["text"]
    assert item_readings.Meters(m).find(tops["HT-02"], "hours") is None
    assert item_readings.save(m, design, [row | {"value": 40}], on="2026-03-09")["ok"]
    assert last(m, top, None) == (40.0, "2026-03-09")
    assert m.point(point["id"])["reading"] == 9040  # its life goes on from the old meter's
    # The Built items sheet gives what the meter shows, so a file sent straight back changes nothing.
    sheet = next(r for r in item_readings.export_rows(m, fetch) if r["id"] == top)
    assert (sheet["reading"], sheet["read_on"]) == ("40", "2026-03-09")
    rebuilt(m)


# ---- the sheet, both ways ----------------------------------------------------------------------

def _book(data, edit=None):
    """An export as the workbook, its Built items sheet's cells changed by ``edit(ws)``, read back in."""
    wb = load_workbook(io.BytesIO(hierarchy.to_xlsx(data)))
    if edit:
        edit(wb["Built items"])
    out = io.BytesIO()
    wb.save(out)
    return hierarchy.read_file(out.getvalue(), "tree.xlsx"), wb


def test_built_items_are_exported_and_their_readings_come_back(m):
    design, tops = fleet(m)
    item_readings.save(m, design, [{"position_id": tops["HT-01"], "unit": "hours", "value": 8000}], on="2026-03-02")
    data = hierarchy.export(m, None, fetch)
    assert data["hierarchy"] == []  # no positions outside a product: once, the whole file
    rows = {r["path"]: r for r in data["built_items"]}
    assert len(rows) == 12 and rows["Haul truck · HT-01"] == {
        "id": tops["HT-01"], "path": "Haul truck · HT-01", "serial": "HT-01", "counter": "hours", "reading": "8000",
        "read_on": "2026-03-02"}
    # A meter still to be read has the unit its life counts, ready for the figure.
    assert [rows[f"Haul truck · HT-02 > {x}"]["counter"] for x in ("Driveline > Engine", "Tyres", "Frame")] == [
        "hours", "km", ""]

    def edit(ws):
        for row in ws.iter_rows(min_row=2):
            if row[1].value.endswith("HT-02 > Driveline > Engine"):
                row[4].value, row[5].value = 14600, "2026-03-05"
            if row[1].value == "Haul truck · HT-01":
                row[4].value, row[5].value = "8,120", "2026-03-05"

    same, wb = _book(data)
    assert wb.active.title == "Built items" and "Items built from a design" in [r[0].value for r in wb["Read me"]]
    out = hierarchy.run(m, same)
    assert out["ok"] and out["summary"].startswith("Nothing to change") and out["built_rows"] == 12
    changed, _ = _book(data, edit)
    out = hierarchy.run(m, changed)
    assert out["ok"] and out["summary"] == "Will create 1 counter and record 2 readings."
    hierarchy.run(m, changed, dry_run=False)
    assert last(m, tops["HT-01"], None) == (8120.0, "2026-03-05")
    assert last(m, tops["HT-02"], "Engine") == (14600.0, "2026-03-05")
    assert len(m.s.nodes("org", "Position")) == 6 * 3  # nothing made or moved
    rebuilt(m)


def test_a_branch_of_a_built_item_or_of_its_design_is_its_items_rows(m):
    design, tops = fleet(m)
    fleet(m, ("X-1",), name="Loader")
    one = hierarchy.export(m, tops["HT-02"], fetch)
    assert {r["serial"] for r in one["built_items"]} == {"HT-02"} and one["branch"]["path"] == "Haul truck · HT-02"
    assert [r["path"] for r in hierarchy.export(m, part(m, tops["HT-02"], "Driveline"), fetch)["built_items"]] == [
        "Haul truck · HT-02 > Driveline", "Haul truck · HT-02 > Driveline > Engine",
        "Haul truck · HT-02 > Driveline > Transmission"]
    every = hierarchy.export(m, design, fetch)
    assert {r["serial"] for r in every["built_items"]} == {"HT-01", "HT-02"}
    # As a CSV it holds those rows, and reads back the same way.
    text = hierarchy.to_csv(one)
    assert next(csv.reader(io.StringIO(text.decode("utf-8-sig")))) == ["ID", "Path", "Item serial", "Counter", "Reading",
                                                                       "Read on"]
    assert hierarchy.run(m, hierarchy.read_file(text, "b.csv"))["ok"]
    m.create_position("Plant")
    assert "Plant" in hierarchy.to_csv(hierarchy.export(m)).decode() and "HT-01" not in hierarchy.to_csv(
        hierarchy.export(m)).decode()
    bare = m.create_product("Not built yet", part_number="N")["id"]
    with pytest.raises(Invalid, match="no items built from it"):
        hierarchy.export(m, bare)


def _rows(*rows):
    return {"hierarchy": hierarchy.rows_from_records(list(rows))}


def test_rows_find_a_built_item_by_its_serial_and_its_parts_by_name(m):
    design, tops = fleet(m)
    sheet = _rows({"Path": "HT-01", "Counter": "hours", "Reading": "8000", "Read on": "2026-03-02"},
                  {"Path": "Haul truck · HT-02 > Driveline > Engine", "Counter": "h", "Reading": "14600", "Tag": "E-2"},
                  {"Path": "ht-02 > Tyres", "Counter": "km", "Reading": "61000"},
                  {"Path": "HT-02 > Transmission", "Counter": "hours", "Reading": ""},
                  {"Path": "Workshop", "Tag": "W-1"})
    out = hierarchy.run(m, sheet)
    assert out["ok"], out["problems"]
    assert (out["positions_created"], out["readings_added"], out["built_rows"]) == (1, 3, 4)
    assert any("1 row is about items built from a design" in x["text"] for x in out["notes"])
    hierarchy.run(m, sheet, dry_run=False)
    assert last(m, tops["HT-01"], None) == (8000.0, "2026-03-02")
    assert last(m, tops["HT-02"], "Engine")[0] == 14600.0 and last(m, tops["HT-02"], "Tyres", "km")[0] == 61000.0


def test_a_part_the_item_hasnt_got_is_said_with_the_ones_it_has(m):
    design, tops = fleet(m)
    fleet(m, ("HT-01",), name="Water cart")
    out = hierarchy.run(m, _rows(
        {"Path": "Haul truck · HT-01 > Driveline > Engin", "Counter": "hours", "Reading": "1"},
        {"Path": "HT-02 > Gearbox", "Counter": "hours", "Reading": "1"},
        {"Path": "HT-01 > Engine", "Counter": "hours", "Reading": "1"},
        {"Path": "HT-02 > Engine", "Reading": "1"},
        {"Path": "HT-02 > Tyres", "Counter": "km", "Reading": "5"}, {"Path": "HT-02 > Tyres", "Counter": "km", "Reading": "6"}))
    said = [p["text"] for p in out["problems"]]
    assert "Did you mean Haul truck · HT-01 > Driveline > Engine?" in said[0]
    assert "Its parts: Driveline, Driveline > Engine, Driveline > Transmission, Frame, Tyres." in said[1]
    assert "2 built items are HT-01" in said[2] and "Say what the reading counts" in said[3]
    assert "Row 6 gives this meter's reading too" in said[4] and len(said) == 5


def test_a_new_asset_with_a_built_items_serial_is_still_a_new_asset(m):
    fleet(m)
    out = hierarchy.run(m, _rows({"Path": "HT-01", "Tag": "HT-01"}, {"Path": "HT-01 > Cab"}))
    assert out["ok"] and out["positions_created"] == 2 and out["built_rows"] == 0


# ---- the design's own meters ---------------------------------------------------------------------

def test_a_designs_meters_go_on_each_item_built_from_it(m):
    design, tops = fleet(m, ("HT-01",))
    engine = part(m, design, "Engine")
    assert m.design_meters(design) == []
    m.add_design_meter(design, unit="Hours")
    got = m.add_design_meter(design, engine, "hours", "Engine hour meter")
    assert [(x["position"], x["whole"], x["unit"], x["name"]) for x in got] == [
        ("Haul truck", True, "hours", "Hour meter"), ("Engine", False, "hours", "Engine hour meter")]
    assert m.s.nodes("org", "MeasurementPoint") == []  # a design isn't run: it has no counter of its own
    for bad, words in (((design, "days"), "A counter counts use"), ((engine, "h"), "Engine has a meter in hours already"),
                       ((tops["HT-01"], "hours"), "isn't a part of Haul truck's design")):
        with pytest.raises(Invalid, match=words):
            m.add_design_meter(design, *bad)
    look = m.build_item(design, "HT-02")
    assert look["meters"] == 2 and "meters" not in look["counts"]
    top = m.build_item(design, "HT-02", dry_run=False, date_unknown=True)["top_position_id"]
    meters = item_readings.Meters(m)
    assert [(p["name"], p["source"]) for p in meters.at(top)] == [("Hour meter", "manual")]
    assert [p["name"] for p in meters.at(part(m, top, "Engine"))] == ["Engine hour meter"]
    assert meters.at(tops["HT-01"]) == []  # built before: it takes one with its first reading, in the same table
    out = item_readings.table(m, fetch, design)
    assert [x["name"] for x in out["design_meters"]] == ["Hour meter", "Engine hour meter"]
    assert out["parts"][0] == {"id": design, "path": "", "unit": None}
    assert {p["path"]: p["unit"] for p in out["parts"]}["Driveline > Engine"] == "hours"
    # Taken off the design, the items built keep theirs; the next one built has only what's left.
    m.remove_design_meter(design, got[1]["id"])
    third = m.build_item(design, "HT-03", dry_run=False, date_unknown=True)["top_position_id"]
    meters = item_readings.Meters(m)
    assert meters.at(part(m, third, "Engine")) == [] and len(meters.at(part(m, top, "Engine"))) == 1
    with pytest.raises(Exception, match="Meter nope"):
        m.remove_design_meter(design, "nope")
    rebuilt(m)


def test_a_design_says_which_items_a_mission_on_it_reaches(m):
    design, tops = fleet(m, ("HT-02", "HT-01"))
    assert item_readings.built_serials(m, design) == ["HT-01", "HT-02"]
    assert item_readings.built_serials(m, part(m, design, "Engine")) == ["HT-01", "HT-02"]
    assert item_readings.built_serials(m, tops["HT-01"]) == []  # an item, not a design


def test_a_design_whose_items_have_meters_starts_its_missions_as_today(m):
    design, tops = fleet(m, ("HT-01",))
    engine = part(m, design, "Engine")
    assert not item_readings.counted(m, design) and not item_readings.counted(m, engine)
    meter = m.add_design_meter(design, engine, "hours")[0]
    assert item_readings.counted(m, design) and item_readings.counted(m, engine)
    m.remove_design_meter(design, meter["id"])
    assert not item_readings.counted(m, design)
    item_readings.save(m, design, [{"position_id": tops["HT-01"], "unit": "hours", "value": 10}])
    assert item_readings.counted(m, design)
    assert not item_readings.counted(m, tops["HT-01"])  # an item, not a design: what's fitted says


def test_a_part_a_design_change_adds_brings_its_meter_and_can_be_undone(m):
    design, tops = fleet(m, ("HT-01",))
    retarder = m.create_position("Retarder", parent_id=design)["id"]
    m.add_design_meter(design, retarder, "hours")
    done = m.apply_design(design, items=[tops["HT-01"]], dry_run=False)
    new = part(m, tops["HT-01"], "Retarder")
    assert [p["name"] for p in item_readings.Meters(m).at(new)] == ["Hour meter"]
    rebuilt(m)
    m.undo_apply(done["apply_id"])  # a counter nobody has read doesn't hold it there
    assert not [p for p in m._tree_positions(tops["HT-01"]) if p["name"] == "Retarder" and not p.get("retired")]
