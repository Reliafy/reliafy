"""Closed work orders from another system: past work, in as it was done. It counts in the history as
the same work closed in the app would, and changes no task, no due date and none of the app's numbers.
(Those still open: test_maintenance_import_open.py.)"""

from __future__ import annotations

import pytest

from backend.maintenance import importer
from backend.maintenance.failure_ranking import failure_ranking
from backend.maintenance.imports.problems import ImportProblems
from backend.maintenance.service import WorkManagementOff
from backend.tests.test_maintenance_import_profiles import fresh, rebuilt

TREE = [{"position": "Mill > Feed pump", "item": "KSB Etanorm 80", "serial": "E-1", "fitted": "2018-03-04"},
        {"position": "Mill > Fan"}]
# As a plant system exports them.
HEAD = ("Order", "Functional Loc.", "Order Type", "Description", "Created on", "Actual finish", "Breakdown",
        "Damage text", "Activity code", "Actual work", "Total act. costs", "Long text")
ORDERS = [dict(zip(HEAD, row)) for row in (
    ("4001100", "Mill / Feed pump", "PM02", "Six-monthly service", "02.09.2018", "03.09.2018", "", "", "", "3,5", "410,00",
     "Greased, checked alignment."),
    ("4001207", "Mill / Feed pump", "PM01", "Pump noisy", "08.11.2020", "09.11.2020", "X", "Bearing worn", "REPL", "12",
     "1.840,50", "Changed the pump."),
    ("4001390", "Mill / Feed pump", "PM01", "Seal weeping", "10.02.2022", "11.02.2022", "X", "Seal leaking", "REPA", "4", "",
     ""),
    ("4001402", "Mill / Feed pump", "PM03", "Vibration check", "01.03.2022", "01.03.2022", "", "", "", "1", "", ""),
    ("4001533", "Mill / Feed pump", "PM01", "Pump seized", "30.01.2023", "01.02.2023", "X", "Bearing worn", "REPL", "", "", ""),
    ("4001610", "Mill / Fan", "PM02", "Service the fan", "05.06.2024", "", "", "", "", "", "", ""),
)]
MAPPING = {
    "columns": {"external_id": "Order", "position": "Functional Loc.", "type": "Order Type", "title": "Description",
                "opened": "Created on", "closed": "Actual finish", "failed": "Breakdown", "failure_mode": "Damage text",
                "replaced": "Activity code", "hours": "Actual work", "cost": "Total act. costs", "done": "Long text"},
    "values": {"type": {"PM01": "corrective", "PM02": "preventive", "PM03": "inspection"}, "failed": {"X": "yes"},
               "replaced": {"REPL": "yes", "REPA": "no"}},
    "date_format": "DD.MM.YYYY",
}


@pytest.fixture()
def m():
    m = fresh()
    importer.run(m, TREE)
    return m


def bring(m, rows=ORDERS, profile=MAPPING, **kw) -> dict:
    return importer.run(m, rows, profile=profile, kind="work_orders", **kw)


def at(m, name: str) -> str:
    return next(p["id"] for p in m.s.nodes(m.org, "Position") if p["name"] == name)


def lives(m, name: str) -> list:
    return [(r["x"], r["c"], r.get("failure_mode")) for r in m.life_data(at(m, name))]


def plain(**row) -> dict:
    return {"position": "Mill > Feed pump", "title": "Work", "closed": "2020-11-09", **row}


def orders(m) -> dict:
    return {w.get("external_id") or w["title"]: w for w in m.s.nodes(m.org, "WorkOrder")}


# ---- what comes in ---------------------------------------------------------------------------

def test_closed_work_comes_in_on_its_own_dates_with_what_was_done(m):
    said = bring(m)
    assert {k: said[k] for k in ("rows", "new", "already_there", "left_out", "work_orders", "failures", "replacements")} == {
        "rows": 6, "new": 6, "already_there": 0, "left_out": 0, "work_orders": 6, "failures": 3, "replacements": 2}
    assert said["summary"] == ("Brought in 5 closed work orders and 1 open one. Added 3 failures, 2 replacements and 2 items.")
    assert orders(m)["4001610"]["status"] == "open"
    w = m.work_order(orders(m)["4001207"]["id"])
    assert (w["title"], w["type"], w["status"], w["opened"], w["closed"]) == (
        "Pump noisy", "corrective", "closed", "2020-11-08", "2020-11-09")
    assert w["close_notes"] == "Changed the pump." and w["external_id"] == "4001207"
    assert w["totals"]["hours"] == 12 and w["totals"]["total"] == 1840.5
    (did,) = w["actions"]
    assert did["kind"] == "replace" and did["failure_mode"]["text"] == "Bearing worn"
    assert did["removed"]["serial"] == "E-1" and did["fitted"]["name"] == "KSB Etanorm 80"
    rebuilt(m)


def test_a_failure_counts_in_life_data_as_one_closed_in_the_app(m):
    bring(m)
    app = fresh()  # the same work, closed in the app on the same days
    importer.run(app, TREE)
    pump = at(app, "Feed pump")
    seen = {mode: app.add_failure_mode(pump, mode)["id"] for mode in ("Bearing worn", "Seal leaking")}
    for opened, closed, kind, mode in (("2020-11-08", "2020-11-09", "replace", "Bearing worn"),
                                       ("2022-02-10", "2022-02-11", "repair", "Seal leaking"),
                                       ("2023-01-30", "2023-02-01", "replace", "Bearing worn")):
        wo = app.open_work_order(pump, "x", opened=opened)
        app.close_work_order(wo["id"], actions=[{"kind": kind, "failure_mode_id": seen[mode], **(
            {"reason": "failure", "new_item": {"serial": f"N-{closed}"}} if kind == "replace" else {})}], on=closed)
    assert lives(m, "Feed pump") == lives(app, "Feed pump")
    assert [c for _, c, _ in lives(m, "Feed pump")] == [0, 0, 1]

    def ranked(ws):
        top = at(ws, "Mill")
        found = failure_ranking(ws, top, since="2018-01-01", until="2023-12-31")
        return [(g["name"], g["failures"]) for g in found["rows"]]
    assert ranked(m) == ranked(app) == [("Feed pump", 3), ("Fan", 0)]


def test_the_same_sheet_again_adds_nothing(m):
    bring(m)
    seen, before = m.s.event_count(m.org), m.s.snapshot()
    tried = bring(m, dry_run=True)
    assert tried["new"] == 0 and tried["already_there"] == 6 and tried["dry_run"] is True
    assert bring(m)["new"] == 0
    assert m.s.event_count(m.org) == seen and m.s.snapshot() == before
    # A later export that overlaps it adds only what's new.
    more = [*ORDERS, {**ORDERS[0], "Order": "4001700", "Created on": "02.09.2024", "Actual finish": "03.09.2024"}]
    assert bring(m, more)["new"] == 1


def test_without_a_number_work_is_known_by_its_place_day_and_title(m):
    rows = [plain(title="Service"), plain(title="Service", closed="2021-05-05"), plain(title="Check")]
    assert bring(m, rows, None)["new"] == 3
    assert bring(m, rows, None)["new"] == 0


def test_a_dry_run_writes_nothing(m):
    before, seen = m.s.snapshot(), m.s.event_count(m.org)
    said = bring(m, dry_run=True)
    assert said["closed_orders"] == 5 and said["dry_run"] is True
    assert m.s.snapshot() == before and m.s.event_count(m.org) == seen


# ---- what it leaves alone --------------------------------------------------------------------

def test_no_task_moves_and_nothing_is_raised(m):
    pump = at(m, "Feed pump")
    m.create_task(pump, "Service", 6, "months", last_done="2026-09-01")
    m.create_task(pump, "Overhaul", 10, "years", last_done="2018-03-04")
    m.create_task(at(m, "Fan"), "Replace the fan", 5, "years", outcome="fixed_interval")
    m.create_task(at(m, "Fan"), "Grease", 1, "months")

    def dates():
        return {t["name"]: (m._task_view(t)["next_due"], m._task_view(t)["overdue"], t["last_done"])
                for t in m.s.nodes(m.org, "Task")}
    before = dates()
    fan = plain(position="Mill > Fan", title="Fan changed", closed="2015-06-01", failed="yes", replaced="yes",
                **{"failure mode": "Unbalance"})
    said = bring(m)
    said = bring(m, [fan], None)
    # A replacement never done would count from when the fan went in, 2015, and be years late.
    assert dates() == before
    assert any("Replace the fan has never been done here" in n for n in said["notes"])
    assert [w["title"] for w in m.s.nodes(m.org, "WorkOrder") if w["status"] != "closed"] == ["Service the fan"]
    assert not [e for e in m.s.pairs(m.org, "FOR")]
    rebuilt(m)


def test_they_get_the_apps_own_numbers_and_the_app_goes_on_from_there(m):
    mine = m.open_work_order(at(m, "Fan"), "Mine")
    bring(m)
    numbers = {k: w["number"] for k, w in orders(m).items()}
    assert mine["number"] == 1 and sorted(numbers.values()) == [1, 2, 3, 4, 5, 6, 7]
    # In the order they closed, then the one still open.
    assert numbers["4001100"] < numbers["4001207"] < numbers["4001533"] < numbers["4001610"]
    assert m.open_work_order(at(m, "Fan"), "Next")["number"] == 8
    # Found by the number people know it by, and listed after the app's own.
    assert [w["title"] for w in m.work_orders(q="4001207")] == ["Pump noisy"]
    listed = [w["title"] for w in m.work_orders()]
    assert listed[:4] == ["Next", "Service the fan", "Mine", "Pump seized"] and listed[-1] == "Six-monthly service"


# ---- meeting a history that's here already ---------------------------------------------------

HISTORY = [
    {"position": "Mill > Feed pump", "item": "KSB", "serial": "E-1", "fitted": "2018-03-04", "removed": "2020-11-09",
     "failed": "yes", "failure mode": "Bearing"},
    {"position": "Mill > Feed pump", "item": "KSB", "serial": "E-2", "fitted": "2020-11-09", "removed": "2023-01-31",
     "failed": "no"},
    {"position": "Mill > Feed pump", "item": "KSB", "serial": "E-3", "fitted": "2023-02-01"},
]


def test_work_orders_join_the_history_that_is_here(m):
    m = fresh()
    importer.run(m, [*HISTORY, {"position": "Mill > Fan"}])
    was = lives(m, "Feed pump")
    said = bring(m)
    assert said["items_created"] == 0 and len(m.s.nodes(m.org, "Item")) == 3
    # The history had E-2 out as planned; its work order says it had failed.
    assert [c for _, c, _ in was] == [0, 1, 1] and [c for _, c, _ in lives(m, "Feed pump")] == [0, 0, 1]
    assert [x for x, *_ in lives(m, "Feed pump")] == [x for x, *_ in was]  # no life is another length
    assert any("Row 6: The history here has the item coming out then, but not that it had failed" in n for n in said["notes"])
    did = m.work_order(orders(m)["4001207"]["id"])["actions"][0]
    assert did["removed"]["serial"] == "E-1" and did["fitted"]["serial"] == "E-2"
    rebuilt(m)


def test_a_replacement_the_history_does_not_have_leaves_the_history_alone(m):
    importer.run(m, HISTORY)
    before = lives(m, "Feed pump")
    said = bring(m, [plain(closed="2019-05-05", failed="yes", replaced="yes")], None)
    assert lives(m, "Feed pump") == before and said["work_orders"] == 1
    assert any("nothing coming out then" in n for n in said["notes"])


def test_the_new_items_serial_number_is_kept_and_found(m):
    bring(m, [plain(failed="yes", replaced="yes", **{"new serial": "E-9"})], None)
    assert m.current_fitment(at(m, "Feed pump"))["from"] == "2020-11-09"
    assert [i["serial"] for i in m.s.nodes(m.org, "Item")] == ["E-1", "E-9"]
    with pytest.raises(ImportProblems, match="serial number E-9 was at Feed pump from 2020-11-09"):
        bring(m, [plain(position="Mill > Fan", closed="2021-01-01", replaced="yes", **{"new serial": "E-9"})], None)


def test_work_named_by_its_item_goes_where_the_item_was(m):
    bring(m, [{"serial number": "E-1", "title": "Calibrated", "closed": "2019-01-01"}], None)
    (w,) = m.work_orders()
    assert w["position"]["name"] == "Feed pump"


def test_a_failure_with_no_word_of_a_replacement_is_a_repair(m):
    said = bring(m, [plain(failed="yes", **{"failure mode": "Seal"})], None)
    assert [c for _, c, _ in lives(m, "Feed pump")] == [1]
    assert any("doesn't say whether the item was replaced" in n for n in said["notes"])


# ---- what's refused --------------------------------------------------------------------------

def test_mistakes_are_said_by_row_and_column_and_nothing_goes_in(m):
    before = m.s.snapshot()
    rows = [
        plain(closed="2099-01-01"),
        plain(opened="2020-11-10"),
        plain(closed="2020-11"),
        plain(position="Mill > Feed pmp"),
        plain(position="", item=""),
        plain(**{"labour hours": "three"}),
        plain(**{"labour hours": "-2"}),
        plain(type="PM77"),
        {"work order": "9", **plain(title="One")},
        {"work order": "9", **plain(title="Another")},
    ]
    with pytest.raises(ImportProblems) as err:
        bring(m, rows, None)
    said = {(tuple(p["rows"]), p["column"]): p["text"] for p in err.value.problems}
    assert "2099-01-01 is in the future" in said[((2,), "closed")]
    assert "can't be closed (2020-11-09) before it was opened (2020-11-10)" in said[((3,), "closed")]
    assert "is only a month: give the day" in said[((4,), "closed")]
    assert "no position, and no item" in said[((6,), "position")]
    assert "'three' isn't a number" in said[((7,), "labour hours")]
    assert "can't be negative" in said[((8,), "labour hours")]
    assert "PM77" in said[((9,), "type")]
    assert "Rows 10 and 11 are both work order 9, and they differ" in said[((), "work order")]
    # And what only the workspace can say, in the same list: all of it can be put right at once.
    assert "There's no position 'Mill > Feed pmp' here" in said[((5,), "position")]
    assert m.s.snapshot() == before


def test_a_sheet_that_cannot_be_work_orders_says_what_is_missing(m):
    with pytest.raises(Exception, match="There's no column that says where the work was done"):
        bring(m, [{"closed": "2020-01-01", "colour": "red"}], None)
    with pytest.raises(Exception, match="No column is mapped to Closed or Status, and a work orders sheet needs one"):
        bring(m, [{"position": "Mill > Fan", "title": "x"}], None)


def test_not_with_work_management_off(m, monkeypatch):
    monkeypatch.setattr("backend.config.WORK_MANAGEMENT", False)
    with pytest.raises(WorkManagementOff):
        bring(m)


def test_work_orders_from_an_export_with_english_headings_need_no_mapping(m):
    said = bring(m, [{"Work Order Number": "77", "Position": "Mill > Fan", "Work Type": "Breakdown", "Description": "Belt off",
                      "Date Opened": "3 May 2023", "Date Completed": "4 May 2023", "Hours Worked": "2 h", "Total Cost": "$1,200.00"}],
                 None)
    (w,) = m.work_orders()
    assert said["work_orders"] == 1 and w["closed"] == "2023-05-04" and m.work_order(w["id"])["totals"]["total"] == 1200
