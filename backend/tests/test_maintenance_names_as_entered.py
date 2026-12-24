"""A name exported and imported again is the name that was entered, whatever it starts
with (=, +, -, @, a tab or an apostrophe), and a figure stays a figure, in every file
Maintenance writes and reads back: Excel and CSV."""

import csv
import io

import pytest
from openpyxl import Workbook, load_workbook

from backend.maintenance import (
    bom, conditions, fmea_sheet, hierarchy, importer, order_list, rcm_graph, rcm_sheet, spares_year, taxonomy,
)
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import excel

NAMES = ["=1+1 pump", "+24 V supply", "-2 level pump", "@home pump", "\t=tabbed pump", "'A' pump", "-", "-5",
         "=SUM(A1:A2)", "Pump, \"big\"", "0012"]
#: What the app keeps of each: names are trimmed as they're entered.
KEPT = [n.strip() for n in NAMES]


def _m(org="org-names"):
    return Maintenance(GraphStore(":memory:", PROJECTORS), org, "tester")


@pytest.fixture()
def m():
    return _m()


def _csv_rows(text):
    return list(csv.reader(io.StringIO(text)))


def _book(*rows) -> bytes:
    """A workbook somebody made: each cell with the value given, text kept as text."""
    wb = Workbook()
    for row in rows:
        wb.active.append(row)
    excel.text_cells(wb.active)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ---- the asset tree ------------------------------------------------------------------------

def _tree(m):
    for i, name in enumerate(NAMES):
        place = m.create_location(f"{name} place {i}", description=name)
        cls = m.create_item_class(f"{name} class {i}", code=name, description=name)
        top = m.create_position(name, tag=f"{name} {i}", description=name, position_class=name, location_id=place["id"])
        inside = m.create_position(name, parent_id=top["id"])
        fitted = m.fit(inside["id"], new_item={"name": name, "serial": f"{name} {i}", "manufacturer": name, "model": name},
                       on="2024-03-15")
        m.assign_item_class(fitted["fitted"]["item"]["id"], cls["id"])


def _told(m, *sheets):
    """The export's rows without the ids, which are each workspace's own."""
    data = hierarchy.export(m)
    return {s: [{k: v for k, v in r.items() if k not in ("id", "parent_id", "item_id")} for r in data[s]] for s in sheets}


@pytest.mark.parametrize("fmt", ["xlsx", "csv"])
def test_a_trees_names_come_back_the_same(m, fmt):
    _tree(m)
    data = hierarchy.export(m)
    raw = hierarchy.to_xlsx(data) if fmt == "xlsx" else hierarchy.to_csv(data)
    other = _m("org-other")
    out = hierarchy.run(other, hierarchy.read_file(raw, f"tree.{fmt}"), dry_run=False)
    assert out["ok"], out["problems"]
    sheets = ("hierarchy",) if fmt == "csv" else ("hierarchy", "locations", "classes")  # a CSV has the tree alone
    assert _told(other, *sheets) == _told(m, *sheets)
    assert sorted({p["name"] for p in other.s.nodes("org-other", "Position")}) == sorted(set(KEPT))
    # Into the workspace it came from, nothing changes.
    before = m.s.event_count("org-names")
    assert hierarchy.run(m, hierarchy.read_file(raw, f"tree.{fmt}"), dry_run=False)["ok"]
    assert m.s.event_count("org-names") == before


def test_a_trees_workbook_holds_each_name_as_text_with_nothing_in_front(m):
    _tree(m)
    ws = load_workbook(io.BytesIO(hierarchy.to_xlsx(hierarchy.export(m))))["Hierarchy"]
    name, described = (next(c.column for c in ws[1] if c.value == h) for h in ("Name", "Description"))
    assert {row[name - 1].value for row in ws.iter_rows(min_row=2)} == set(KEPT)
    assert {row[described - 1].data_type for row in ws.iter_rows(min_row=2) if row[described - 1].value} == {"s"}


def test_a_csv_opened_and_saved_as_a_workbook_comes_back_the_same_too(m):
    _tree(m)
    rows = _csv_rows(hierarchy.to_csv(hierarchy.export(m)).decode("utf-8-sig"))
    other = _m("org-other")
    out = hierarchy.run(other, hierarchy.read_file(_book(*rows), "tree.xlsx"), dry_run=False)
    assert out["ok"], out["problems"]
    assert _told(other, "hierarchy") == _told(m, "hierarchy")


@pytest.mark.parametrize("fmt", ["xlsx", "csv"])
def test_a_tag_thats_a_signed_number_keeps_its_own_apostrophe(m, fmt):
    m.create_position("Low level", tag="-5")
    m.create_position("Lower level", tag="'-5")
    data = hierarchy.export(m)
    raw = hierarchy.to_xlsx(data) if fmt == "xlsx" else hierarchy.to_csv(data)
    other = _m("org-other")
    assert hierarchy.run(other, hierarchy.read_file(raw, f"tree.{fmt}"), dry_run=False)["ok"]
    assert {p["name"]: p["tag"] for p in other.s.nodes("org-other", "Position")} == {"Low level": "-5", "Lower level": "'-5"}


def test_figures_in_a_trees_file_read_as_they_were():
    row = {f: "" for f, _, _ in hierarchy.COLUMNS} | {"path": "Tank", "name": "Tank", "counter": "°C", "reading": -5}
    data = {"hierarchy": [row], "built_items": [], "locations": [], "classes": [], "branch": None}
    text = hierarchy.to_csv(data).decode("utf-8-sig")
    assert ",-5," in text and "'" not in text
    for raw, name in ((hierarchy.to_csv(data), "t.csv"), (hierarchy.to_xlsx(data), "t.xlsx"),
                      (_book(["Path", "Reading"], ["Tank", -5]), "made by hand.xlsx")):
        (_, read), = hierarchy.read_file(raw, name)["hierarchy"]
        assert read["Reading"] == "-5", name


# ---- the registers --------------------------------------------------------------------------

def test_a_condition_registers_names_come_back_the_same(m):
    for i, name in enumerate(NAMES):
        top = m.create_condition(f"{name} {i}" if i else name, code=name, description=name)
        m.create_condition(name, parent_id=top["id"], kind="value", unit="-")
    text = conditions.export_csv(m)
    other = _m("org-other")
    out = conditions.run(other, conditions.rows_from_csv(text), dry_run=False)
    assert out["ok"], out["errors"]
    assert conditions.export_rows(other) == conditions.export_rows(m)
    assert "'=1+1 pump" in {r[0] for r in _csv_rows(text)}


def test_a_class_lists_names_come_back_the_same(m):
    for i, name in enumerate(NAMES):
        plain = "".join(c for c in name if c not in "()[]|;")
        top = m.create_item_class(f"{name} {i}" if i else name, code=name, level=name, description=name,
                                  attributes=[{"name": f"{plain} size {i}", "unit": "mm", "kind": "number"}])
        m.create_item_class(name, parent_id=top["id"])
    text = taxonomy.export_csv(m)
    other = _m("org-other")
    out = taxonomy.run(other, taxonomy.rows_from_csv(text), dry_run=False)
    assert out["ok"], out["errors"]
    assert taxonomy.export_rows(other) == taxonomy.export_rows(m)


# ---- the FME(C)A ----------------------------------------------------------------------------

def _rcm(m, pid):
    """What was entered on a position: its functions, functional failures and failure modes."""
    page = rcm_graph.resolve(m, m.rcm_worksheet(pid, "this"), None)["positions"][0]
    return [(fn["text"], fn.get("notes") or "", [
        (ff["text"], [(mo["text"], mo.get("effects") or "", mo.get("cause") or "", mo.get("severity"), mo.get("notes") or "")
                      for mo in ff["modes"]]) for ff in fn["failures"]]) for fn in page["functions"]]


@pytest.mark.parametrize("fmt", ["xlsx", "csv"])
def test_an_fmecas_text_comes_back_the_same_and_its_scores_stay_numbers(m, fmt):
    pump = m.create_position("Pump")
    for i, name in enumerate(NAMES):
        fn = m.add_function(pump["id"], f"{name} {i}", notes=name)
        ff = m.add_functional_failure(fn["id"], f"{name} {i}")
        mode = m.add_failure_mode(pump["id"], f"{name} {i}", functional_failure_id=ff["id"])
        m.update_failure_mode(mode["id"], effects=name, notes=name)
        m.score_failure_mode(mode["id"], {"severity": 9, "occurrence": 4, "detection": 6, "cause": name})
    ws = rcm_graph.resolve(m, m.rcm_worksheet(pump["id"], "this"), None)
    raw = fmea_sheet.workbook(ws)
    if fmt == "csv":  # as the RCM tab's Export CSV writes the same rows
        buf = io.StringIO()
        csv.writer(buf).writerows([[excel.download_cell(v) for v in row] for row in fmea_sheet.rows(ws)])
        raw = buf.getvalue().encode()
    else:
        sheet = load_workbook(io.BytesIO(raw))["FMECA"]
        first = dict(zip([c.value for c in sheet[1]], sheet[2]))
        assert (first["Failure mode"].value, first["Failure mode"].data_type) == ("=1+1 pump 0", "s")
        assert (first["RPN"].value, first["RPN"].data_type) == (216, "n")
    other = _m("org-other")
    like = other.create_position("Pump")
    table = rcm_sheet.read_table(raw, f"Pump.{fmt}")
    out = rcm_sheet.run(other, like["id"], table, rcm_sheet.default_options(table), dry_run=False)
    assert out["ok"], out["errors"]
    assert _rcm(other, like["id"]) == _rcm(m, pump["id"])


# ---- parts and jobs --------------------------------------------------------------------------

def test_the_years_spares_keep_part_names_as_text_and_figures_as_figures():
    out = {"parts": [{"part": {"part_number": n, "name": n}, "critical": True, "service_level": 0.95,
                      "demand": {"mean": -5, "low": -0.5, "high": 3, "failures": 1, "planned": 0}, "lead_time_days": 30,
                      "hold": 2, "reorder_at": None, "usable_now": -5.0, "counted_on": "2026-12-01", "order_now": 0,
                      "order_by": [], "buy_for_year": 4, "buy_high_case": 6} for n in KEPT]}
    head, *rows = [r for r in _csv_rows(spares_year.csv_text(out))]
    assert [excel.entered_cell(r[0]) for r in rows] == [excel.entered_cell(r[1]) for r in rows] == KEPT
    assert rows[0][0] == "'=1+1 pump" and rows[KEPT.index("-5")][0] == "-5"
    figures = dict(zip(head, rows[0]))
    assert (figures["demand_mean"], figures["demand_p5"], figures["usable_now"]) == ("-5", "-0.5", "-5")


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_the_other_imports_read_a_cell_as_it_was_entered(fmt):
    head, rows = ["PN", "Nomenclature", "Qty"], [[f"{n} {i}", n, -5] for i, n in enumerate(KEPT)]
    if fmt == "csv":
        buf = io.StringIO()
        csv.writer(buf).writerows([head, *([excel.download_cell(v) for v in r] for r in rows)])
        raw = buf.getvalue().encode()
    else:
        raw = _book(head, *rows)
    want = [dict(zip(head, [r[0], r[1], "-5"])) for r in rows]
    assert [r["cells"] for r in bom.table_from_file(raw, f"list.{fmt}")[1]] == want
    assert list(importer.rows_from_file(raw, f"list.{fmt}")) == want


@pytest.mark.parametrize("fmt", ["csv", "xlsx"])
def test_a_list_of_jobs_comes_back_with_its_titles(m, fmt):
    pump = m.create_position("Pump")
    for name in KEPT:
        m.open_work_order(pump["id"], name, type="corrective", due="2026-12-30")
    out, name = order_list.write(m, fmt)
    titles = [r["Title"] for r in importer.rows_from_file(out.read(), name)]
    assert sorted(titles) == sorted(KEPT)


# ---- the one that doesn't --------------------------------------------------------------------

@pytest.mark.parametrize("fmt", ["xlsx", "csv"])
def test_a_name_that_really_is_an_apostrophe_and_then_a_sign_loses_the_apostrophe(m, fmt):
    # "'=1+1 pump" in a file is what a CSV holds for "=1+1 pump", so it's read as that.
    m.create_position("'=1+1 pump")
    m.create_position("'A' pump")
    data = hierarchy.export(m)
    raw = hierarchy.to_xlsx(data) if fmt == "xlsx" else hierarchy.to_csv(data)
    other = _m("org-other")
    assert hierarchy.run(other, hierarchy.read_file(raw, f"tree.{fmt}"), dry_run=False)["ok"]
    assert {p["name"] for p in other.s.nodes("org-other", "Position")} == {"=1+1 pump", "'A' pump"}
