"""Bringing another system's history in: saved mappings, its codes and dates, ids of its own,
and the same sheet again adding nothing."""

from __future__ import annotations

import pytest

from backend.maintenance import importer
from backend.maintenance.imports.cells import Dates, date_order
from backend.maintenance.imports.problems import ImportProblems
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance, NotFound
from backend.maintenance.store import GraphStore

ORG = "import-org"

# The same five records twice: under the app's own names, and as a plant system exports them.
PLAIN = [
    {"position": "Mill > Line 1 > Feed pump", "position class": "Centrifugal pump", "item": "KSB Etanorm 80",
     "serial": "E-1001", "manufacturer": "KSB", "fitted": "2018-03-04", "removed": "2020-11-09", "failed": "yes",
     "failure mode": "Bearing"},
    {"position": "Mill > Line 1 > Feed pump", "position class": "Centrifugal pump", "item": "KSB Etanorm 80",
     "serial": "E-1002", "manufacturer": "KSB", "fitted": "2020-11-09", "removed": "2023-02-01", "failed": "no",
     "failure mode": ""},
    {"position": "Mill > Line 1 > Feed pump", "position class": "Centrifugal pump", "item": "KSB Etanorm 80",
     "serial": "E-1003", "manufacturer": "KSB", "fitted": "2023-02-01", "removed": "", "failed": "",
     "failure mode": ""},
    {"position": "Mill > Line 1 > Fan", "position class": "Fan", "item": "Howden 21", "serial": "F-7",
     "manufacturer": "Howden", "fitted": "2019-07-12", "removed": "2021-12-03", "failed": "yes",
     "failure mode": "Unbalance"},
    {"position": "Mill > Line 1 > Fan", "position class": "Fan", "item": "Howden 21", "serial": "F-8",
     "manufacturer": "Howden", "fitted": "2021-12-03", "removed": "", "failed": "", "failure mode": ""},
]
_CODES = {("yes", "Bearing"): "B01", ("no", ""): "PM02", ("", ""): "", ("yes", "Unbalance"): "V03"}


def _dmy(day: str) -> str:
    return ".".join(reversed(day.split("-"))) if day else "31.12.9999"


ODD = [{"FunctLocation": r["position"].replace(" > ", " / "), "Description of technical object": r["item"],
        "ObjectType": r["position class"], "ManufSerialNo.": r["serial"], "Manufacturer of asset": r["manufacturer"],
        "Valid From": _dmy(r["fitted"]), "Valid To": _dmy(r["removed"]),
        "Damage code": _CODES[(r["failed"], r["failure mode"])], "Damage text": r["failure mode"],
        "Plant section": "PS1"} for r in PLAIN]
ODD_MAPPING = {
    "columns": {"position": "FunctLocation", "class": "ObjectType", "item": "Description of technical object",
                "serial": "ManufSerialNo.", "manufacturer": "Manufacturer of asset", "fitted": "Valid From",
                "removed": "Valid To", "failed": "Damage code", "failure_mode": "Damage text"},
    "values": {"failed": {"B01": "yes", "V03": "yes", "PM02": "no"}},
    "date_format": "DD.MM.YYYY",
}


def fresh(**kw) -> Maintenance:
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "someone", **kw)


@pytest.fixture()
def m() -> Maintenance:
    return fresh()


def rebuilt(m: Maintenance) -> None:
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def picture(m: Maintenance) -> list:
    """What came in, without ids: each position's path, class and what was fitted when."""
    out = []

    def walk(rows, above):
        for r in rows:
            path = [*above, r["name"]]
            fits = sorted((f["from"], f.get("to"), f.get("end_reason"),
                           (m.s.node(m.org, f["failure_mode_id"]) or {}).get("text") if f.get("failure_mode_id") else None,
                           *(m.s.inn(m.org, f["id"], "IN")[0][k] for k in ("name", "serial", "manufacturer")))
                          for f in m._fitments_at(r["id"]))
            out.append((" > ".join(path), m.s.node(m.org, r["id"])["position_class"], fits))
            walk(r["children"], path)
    walk(m.tree(), [])
    return sorted(out)


def test_a_sheet_with_other_headings_codes_and_dates_imports_as_one_in_the_apps_own_names(m):
    saved = m.save_import_profile("Plant system movements", "history", **ODD_MAPPING)
    assert saved["date_format"] == "day_first"
    done = importer.run(m, ODD, profile="plant system movements")
    assert (done["new"], done["fitments"], done["failures"]) == (5, 5, 2)
    assert done["read_as"]["unused"] == ["Plant section"]
    plain = fresh()
    importer.run(plain, PLAIN)
    assert picture(m) == picture(plain)
    pump = next(p for p in m.s.nodes(ORG, "Position") if p["name"] == "Feed pump")
    assert [(r["c"], r["failure_mode"]) for r in m.life_data(pump["id"])] == [(0, "Bearing"), (1, None), (1, None)]
    rebuilt(m)


def test_a_mapping_can_be_given_in_full_instead_of_by_name(m):
    done = importer.run(m, ODD, profile=ODD_MAPPING, dry_run=True)
    assert (done["new"], done["failures"], done["dry_run"]) == (5, 2, True)
    assert m.s.event_count(ORG) == 0


def test_the_same_sheet_again_changes_nothing_and_the_dry_run_says_so(m):
    importer.run(m, ODD, profile=ODD_MAPPING)
    before, events = m.s.snapshot(), m.s.event_count(ORG)
    again = importer.run(m, ODD, profile=ODD_MAPPING, dry_run=True)
    assert (again["new"], again["already_there"]) == (0, 5)
    done = importer.run(m, ODD, profile=ODD_MAPPING)
    assert (done["new"], done["already_there"], done["positions_created"]) == (0, 5, 0)
    assert "import_id" not in done
    assert m.s.snapshot() == before and m.s.event_count(ORG) == events


def test_a_sheet_that_grew_adds_only_what_is_new(m):
    importer.run(m, PLAIN[:2])
    done = importer.run(m, PLAIN)
    assert (done["new"], done["already_there"], done["positions_created"]) == (3, 2, 1)
    plain = fresh()
    importer.run(plain, PLAIN)
    assert picture(m) == picture(plain)


def test_older_records_that_arrive_later_go_in_before_what_is_there(m):
    importer.run(m, PLAIN[1:3])
    importer.run(m, PLAIN[:1])
    plain = fresh()
    importer.run(plain, PLAIN[:3])
    assert picture(m) == picture(plain)
    rebuilt(m)


def test_a_whole_sheet_is_one_event(m):
    done = importer.run(m, PLAIN)
    [event] = m.s.events(ORG, 10)
    assert event["type"] == "import.applied" and event["payload"]["id"] == done["import_id"]
    assert event["payload"]["counts"]["fitments"] == 5
    node = m.s.node(ORG, done["import_id"], "Import")
    assert (node["kind"], node["rows"], node["events"]) == ("history", 5, len(event["payload"]["events"]))


def test_a_change_made_while_a_sheet_is_checked_is_not_written_over(m, monkeypatch):
    """The rehearsal doesn't hold the workspace; if something changed, it's done again."""
    from backend.maintenance.imports import history

    real, calls = history.rehearse, []

    def slow(copy, *args):
        calls.append(1)
        if len(calls) == 1:
            m.create_position("Mill")  # someone adds the top of the tree meanwhile
        return real(copy, *args)

    monkeypatch.setattr(history, "rehearse", slow)
    importer.run(m, PLAIN)
    assert len(calls) == 2
    assert [r["name"] for r in m.tree()] == ["Mill"]


# ---- ids of its own ---------------------------------------------------------------------------

IDS = [
    {"Path": "Mill > Pump", "Position external id": "MILL-P1", "Item": "Motor 11 kW", "External id": "10004711",
     "Serial": "M1", "Fitted": "2019-01-01", "Removed": "2021-01-01", "Failed": "no"},
    {"Path": "Mill > Fan", "Position external id": "MILL-F1", "Item": "Motor 11 kW", "External id": "10004711",
     "Serial": "M1", "Fitted": "2021-02-01", "Removed": "", "Failed": ""},
]


def test_rows_with_the_same_item_id_are_one_item_that_moved(m):
    done = importer.run(m, IDS)
    assert (done["items_created"], done["fitments"], done["positions_created"]) == (1, 2, 3)
    [item] = m.s.nodes(ORG, "Item")
    assert item["external_id"] == "10004711"
    assert {p.get("external_id") for p in m.s.nodes(ORG, "Position")} == {None, "MILL-P1", "MILL-F1"}
    rebuilt(m)


def test_a_position_is_found_by_its_id_after_it_was_renamed(m):
    importer.run(m, IDS[:1])
    pump = next(p for p in m.s.nodes(ORG, "Position") if p["name"] == "Pump")
    m.update_position(pump["id"], name="Feed pump")
    done = importer.run(m, [IDS[0], {**IDS[0], "External id": "10004712", "Serial": "M2", "Fitted": "2021-01-01",
                                     "Removed": "2022-01-01"}])
    assert (done["already_there"], done["new"], done["positions_created"]) == (1, 1, 0)
    assert len(m._fitments_at(pump["id"])) == 2


def test_ids_are_added_to_what_was_found_by_path_and_serial(m):
    importer.run(m, [{k: v for k, v in r.items() if "external" not in k.lower()} for r in IDS[:1]])
    done = importer.run(m, IDS[:1])
    assert (done["new"], done["already_there"], done["ids_added"]) == (0, 1, 2)
    assert [i["external_id"] for i in m.s.nodes(ORG, "Item")] == ["10004711"]
    assert importer.run(m, IDS[:1])["ids_added"] == 0
    rebuilt(m)


def test_positions_of_one_name_are_told_apart_by_their_ids(m):
    rows = [{"position": "Mill > Centrifugal pump", "position external id": f"P-{i}", "item": "Pump", "serial": f"S{i}",
             "fitted": "2020-01-01"} for i in range(3)]
    done = importer.run(m, rows)
    assert done["positions_created"] == 4 and done["items_created"] == 3
    again = importer.run(m, rows, dry_run=True)
    assert (again["new"], again["already_there"]) == (0, 3)


def test_a_code_on_its_own_finds_the_position_with_that_tag(m):
    pump = m.create_position("Feed pump", tag="P-101")
    done = importer.run(m, [{"position": "p-101", "item": "KSB", "fitted": "2020-01-01"}])
    assert done["positions_created"] == 0 and len(m._fitments_at(pump["id"])) == 1


def test_an_item_that_has_come_out_since_is_taken_out(m):
    """The same sheet exported later: its row now says the item came out, and that it failed."""
    importer.run(m, PLAIN[4:])
    fan = next(p for p in m.s.nodes(ORG, "Position") if p["name"] == "Fan")
    since = [{**PLAIN[4], "removed": "2025-01-02", "failed": "yes", "failure mode": "Bearing seized"},
             {**PLAIN[4], "item": "Howden 22", "serial": "H-22", "fitted": "2025-01-03"}]
    tried = importer.run(m, since, dry_run=True)
    assert m.current_fitment(fan["id"])["end_reason"] is None  # a dry run takes nothing out
    done = importer.run(m, since)
    assert (done["new"], done["already_there"], done["removals"], done["failures"]) == (2, 0, 1, 1)
    assert tried["summary"] == "2 new rows, 0 already here. Adds 1 item, 1 fitment, 1 removal since and 1 failure."
    first, second = sorted(m._fitments_at(fan["id"]), key=lambda f: f["from"])
    assert (first["to"], first["end_reason"]) == ("2025-01-02", "failure") and second["to"] is None
    assert m._get(first["failure_mode_id"], "FailureMode")["text"] == "Bearing seized"
    again = importer.run(m, since)
    assert (again["new"], again["already_there"]) == (0, 2) and "import_id" not in again
    rebuilt(m)


def test_what_the_sheet_says_differently_is_left_alone_and_said(m):
    row = {**PLAIN[4], "removed": "2025-01-02"}
    importer.run(m, [row])
    done = importer.run(m, [{**row, "removed": "2025-02-03"}])
    assert (done["new"], done["already_there"]) == (0, 1)
    assert done["notes"] == ["Row 2: Howden 21 at Mill > Line 1 > Fan is already here, out on 2025-01-02; the sheet has "
                             "it out on 2025-02-03. Left as it is: correct it on the position's page."]
    done = importer.run(m, [{**row, "failed": "yes"}])
    assert done["new"] == 0 and done["notes"] == [
        "Row 2: Howden 21 at Mill > Line 1 > Fan is already here, and not as a failure; the sheet says it failed. "
        "Left as it is: correct it on the position's page."]


def test_an_item_that_goes_in_over_another_says_how_that_one_was_read(m):
    importer.run(m, PLAIN[4:])
    done = importer.run(m, [{**PLAIN[4], "item": "Howden 22", "serial": "H-22", "fitted": "2025-01-03"}])
    assert done["notes"] == ["Row 2: Another item was still fitted there, so that one is read as coming out the same day, "
                             "and not as a failure. If it failed, give the day it came out and that it failed."]


def test_every_field_goes_by_its_own_name():
    from backend.maintenance.imports.fields import named_columns
    from backend.maintenance.imports.kinds import KINDS

    for kind in KINDS.values():
        names = [f.name for f in kind.fields]
        assert named_columns(kind, names) == {n: n for n in names}


# ---- what's wrong, by row and column --------------------------------------------------------------

def _problems(m, rows, **kw) -> ImportProblems:
    with pytest.raises(ImportProblems) as err:
        importer.run(m, rows, **kw)
    assert m.s.event_count(m.org) == 0
    return err.value


def test_every_problem_is_listed_with_its_row_and_column(m):
    rows = [dict(r) for r in ODD]
    rows[0]["Valid From"] = "04.13.2018"
    rows[1]["Damage code"] = "X99"
    rows[2]["Damage code"] = "X99"
    rows[3]["FunctLocation"] = ""
    err = _problems(m, rows, profile=ODD_MAPPING)
    assert err.problems == [
        {"rows": [2], "column": "Valid From", "text":
            "'04.13.2018' isn't a date read day first (31/12/2026). If the sheet writes them the other way round, "
            "change the date format in the mapping."},
        {"rows": [3, 4], "column": "Damage code", "text": "'X99' isn't yes or no. Say what it means in the mapping."},
        {"rows": [5], "column": "FunctLocation", "text": "The position is blank."}]
    assert err.count == 4
    assert "Rows 3 and 4, Damage code: 'X99'" in str(err)


def test_a_long_list_of_problems_says_how_many_more(m):
    rows = [{"position": "A", "item": "Pump", "fitted": f"day {i}"} for i in range(300)]
    err = _problems(m, rows)
    assert err.count == 300 and len(err.problems) == 200
    assert str(err).endswith("And 290 more like these or others.")
    same = _problems(m, [{**r, "fitted": "soon"} for r in rows])
    assert same.count == 300 and str(same).startswith("Rows 2, 3, 4, 5, 6 and 295 more, fitted: 'soon' isn't a date")


def test_what_the_workspace_cannot_take_is_a_problem_of_the_row(m):
    importer.run(m, PLAIN[:3])
    events = m.s.event_count(ORG)
    with pytest.raises(ImportProblems) as err:
        importer.run(m, [{**PLAIN[0], "serial": "E-9", "fitted": "2019-01-01", "removed": "2019-06-01"},
                         {**PLAIN[2], "fitted": "2023-02-05"}])
    lines = [p["text"] for p in err.value.problems]
    assert "it overlaps KSB Etanorm 80 (serial E-1001), fitted there from 2018-03-04 to 2020-11-09" in lines[0]
    assert "is already here, fitted at Mill > Line 1 > Feed pump since 2023-02-01" in lines[1]
    assert [p["rows"] for p in err.value.problems] == [[2], [3]]
    assert m.s.event_count(ORG) == events


def test_a_heading_the_mapping_names_must_be_in_the_sheet(m):
    m.save_import_profile("Plant system", **ODD_MAPPING)
    with pytest.raises(Invalid, match="'Plant system' reads Fitted from 'Valid From', but the sheet has no such column"):
        importer.run(m, [{k: v for k, v in r.items() if k != "Valid From"} for r in ODD], profile="Plant system")


def test_a_failure_with_no_date_out_is_said_not_counted(m):
    done = importer.run(m, [{"position": "A", "item": "Pump", "fitted": "2020-01-01", "failed": "yes"}])
    assert done["failures"] == 0
    assert done["notes"] == ["Row 2: It says it failed, but not when it came out: read as still fitted, so not "
                             "counted as a failure."]


def test_a_date_to_come_is_refused(m):
    err = _problems(m, [{"position": "A", "item": "Pump", "fitted": "2191-01-01"}])
    assert err.problems[0]["text"] == "2191-01-01 is in the future."


# ---- dates ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("written, day", [
    ("2021-04-03", "2021-04-03"), ("20210403", "2021-04-03"), ("3-Apr-21", "2021-04-03"),
    ("April 3, 2021", "2021-04-03"), ("03.04.2021", "2021-04-03"), ("25/04/2021", "2021-04-25"),
    ("04/25/2021 14:30", "2021-04-25"), ("44289", "2021-04-03"),
    # A time that carries its own offset is the day it was in the workspace.
    ("2021-04-03T23:30:00Z", "2021-04-04"), ("2021-04-03 23:30:00-05:00", "2021-04-04"),
    ("2021-04-03T10:30:00Z", "2021-04-03")])
def test_a_date_reads_as_its_day_in_the_workspace(written, day):
    from zoneinfo import ZoneInfo

    assert Dates("auto", ZoneInfo("Australia/Brisbane"), "2026-12-01").read(written) == (day, "exact")


@pytest.mark.parametrize("blank", ["", "00.00.0000", "31.12.9999", "NULL", "-"])
def test_the_ways_other_systems_write_no_date(blank):
    assert Dates().read(blank) is None


def test_a_date_that_could_be_two_is_refused_until_the_mapping_says(m):
    rows = [{"position": "A", "item": "Pump", "fitted": "03/04/2021"}]
    err = _problems(m, rows)
    assert err.problems == [{"rows": [2], "column": "fitted", "text":
                             "'03/04/2021' could be 3 April or 4 March 2021. Say in the mapping whether the day or "
                             "the month comes first."}]
    for order, day in (("day_first", "2021-04-03"), ("MM/DD/YYYY", "2021-03-04")):
        got = fresh()
        importer.run(got, rows, profile={"date_format": order})
        assert got.s.nodes(ORG, "Fitment")[0]["from"] == day


def test_another_date_in_the_sheet_settles_which_way_round_they_are(m):
    done = importer.run(m, [{"position": "A", "item": "P", "fitted": "03/04/2021", "removed": "25/04/2022"},
                            {"position": "B", "item": "P", "fitted": "05/06/2021"}])
    assert done["notes"] == ["Dates are read day first (31/12/2026): 25/04/2022 can only be read that way."]
    assert {f["from"] for f in m.s.nodes(ORG, "Fitment")} == {"2021-04-03", "2021-06-05"}
    err = None
    with pytest.raises(ImportProblems) as err:  # both ways round: neither is taken
        importer.run(m, [{"position": "C", "item": "P", "fitted": "25/04/2021", "removed": "04/25/2022"},
                         {"position": "D", "item": "P", "fitted": "03/04/2021"}])
    assert "dates both ways round: 25/04/2021 and 04/25/2022" in str(err.value)


def test_a_month_or_a_year_keeps_how_well_it_is_known(m):
    importer.run(m, [{"position": "A", "item": "P", "fitted": "2019", "removed": "Mar 2021", "failed": "yes"}])
    [f] = m.s.nodes(ORG, "Fitment")
    assert (f["from"], f["from_precision"], f["to"], f["to_precision"]) == ("2019-01-01", "year", "2021-03-01", "month")


def test_a_date_format_is_a_choice_or_a_pattern():
    assert [date_order(x) for x in ("", "Day first", "dd.mm.yy", "MM/DD/YYYY", "%Y-%m-%d")] == [
        "auto", "day_first", "day_first", "month_first", "year_first"]
    with pytest.raises(Invalid, match="or a pattern like DD/MM/YYYY"):
        date_order("whenever")


# ---- saved mappings ----------------------------------------------------------------------------------

def test_a_mapping_is_saved_changed_and_taken_away(m):
    one = m.save_import_profile("Plant system", **ODD_MAPPING)
    assert m.import_profiles() == [one] and m.import_profiles("history") == [one]
    events = m.s.event_count(ORG)
    assert m.save_import_profile("Plant system", **ODD_MAPPING) == one  # nothing changed, nothing written
    assert m.s.event_count(ORG) == events
    two = m.save_import_profile("plant system", **{**ODD_MAPPING, "date_format": "month_first"})
    assert two["id"] == one["id"] and two["date_format"] == "month_first"
    renamed = m.save_import_profile("Movements", profile_id=one["id"], **ODD_MAPPING)
    assert [p["name"] for p in m.import_profiles()] == ["Movements"] and renamed["id"] == one["id"]
    rebuilt(m)
    m.remove_import_profile("movements")
    assert m.import_profiles() == []
    with pytest.raises(Invalid, match="There's no saved mapping called 'Movements'"):
        importer.run(m, ODD, profile="Movements")
    with pytest.raises(NotFound):
        m.save_import_profile("X", profile_id=one["id"], **ODD_MAPPING)
    rebuilt(m)


@pytest.mark.parametrize("given, says", [
    ({"columns": {"colour": "Colour"}}, "has no field 'colour'. Its fields: position"),
    ({"values": {"failed": {"B01": "maybe"}}}, "'B01' can mean yes or no, not 'maybe'"),
    ({"values": {"serial": {"a": "b"}}}, "has no codes to explain"),
    ({"date_format": "soon"}, "The date format is day_first"),
    ({"heading": 1}, "doesn't take heading"),
    ({"columns": ["position"]}, "columns is {field: the sheet's heading}"),
    ({"columns": {"position": "", "position_id": ""}}, "no position column"),
])
def test_a_mapping_that_cannot_be_used_says_why(m, given, says):
    with pytest.raises(Invalid) as err:
        importer.run(m, PLAIN, profile=given)
    assert says in str(err.value)


def test_any_other_code_can_mean_one_thing(m):
    given = {**ODD_MAPPING, "values": {"failed": {"B01": "yes", "*": "no"}}}
    assert importer.run(m, ODD, profile=given)["failures"] == 1


def test_a_field_can_be_left_unread(m):
    importer.run(m, PLAIN, profile={"columns": {"class": "", "manufacturer": ""}})
    assert {p["position_class"] for p in m.s.nodes(ORG, "Position")} == {""}
    assert {i["manufacturer"] for i in m.s.nodes(ORG, "Item")} == {""}


# ---- files -------------------------------------------------------------------------------------------

def test_files_as_other_systems_save_them(m):
    head, row = ["Position", "Item", "Serial", "Fitted"], ["Mill > Pump", "Motor", "000123", "2020-01-01"]
    for sep, code in ((";", "utf-8-sig"), ("\t", "utf-16"), (",", "cp1252"), ("|", "utf-8")):
        data = "\r\n".join(sep.join(line) for line in (head, row, ["", "", "", ""], row)).encode(code)
        rows = importer.rows_from_file(data, "export.txt")
        assert rows == [dict(zip(head, row))] * 2 and rows.numbers == [2, 4]  # the row numbers of the sheet


def test_a_workbook_keeps_its_row_numbers_and_leading_zeros():
    import io

    from openpyxl import Workbook

    book = Workbook()
    book.active.append(["Equipment list"])
    book.active.append([])
    book.active.append(["Position", "Item", "Item external id", "Fitted"])
    book.active.append(["Mill > Pump", "Motor", "000123", "2020-01-01"])
    book.active.append(["Mill > Fan", "Motor", None, "soon"])
    out = io.BytesIO()
    book.save(out)
    rows = importer.rows_from_file(out.getvalue(), "list.xlsx")
    assert rows[0]["Item external id"] == "000123" and rows.numbers == [4, 5]
    err = _problems(fresh(), rows)
    assert err.problems[0]["rows"] == [5] and err.problems[0]["column"] == "Fitted"


def test_headings_there_twice_are_told_apart():
    rows = importer.rows_from_file(b"Position,Description,Description,\nA,b,c,d\n", "x.csv")
    assert rows.header == ["Position", "Description", "Description (2)", "Column 4"]


def test_a_column_of_equipment_numbers_is_suggested_as_the_id(m):
    """Another system's Equipment is a number, and the words are beside it; somebody's own sheet has a name there."""
    from backend.maintenance.imports import preview

    theirs = importer.rows_given([{"Functional Loc.": "P-201", "Equipment": "10004711", "ObjectType": "PUMP",
                                   "Description of technical object": "KSB 80", "Start-up date": "03.04.2018"}])
    columns = preview.columns(m, theirs)["columns"]
    assert (columns["external_id"], columns["item"]) == ("Equipment", "Description of technical object")
    assert columns["class"] == "ObjectType"
    ours = importer.rows_given([{"Position": "Pump", "Equipment": "KSB 80", "Description": "Runs dry in summer"}])
    columns = preview.columns(m, ours)["columns"]
    assert columns["item"] == "Equipment" and "external_id" not in columns
    # Without a mapping nothing is guessed: Equipment is the item, as it always was.
    assert importer.run(m, [{"Position": "Pump", "Equipment": "A1", "Fitted": "2020-01-01"}],
                        dry_run=True)["read_as"]["columns"]["item"] == "Equipment"
