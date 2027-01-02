"""The maintenance plan from another system: its tasks, how often each is done, and the packages the
sheet puts them in."""

from __future__ import annotations

import pytest

from backend.maintenance import importer
from backend.maintenance.imports import rhythm
from backend.maintenance.imports.cells import Numbers
from backend.maintenance.imports.problems import ImportProblems
from backend.tests.test_maintenance_import_profiles import fresh, rebuilt

TODAY = "2026-12-23"
HEAD = ("Maintenance item", "Functional loc.", "Item text", "Cycle", "Unit", "Last completion", "Next planned date", "Reason",
        "Package")
PLAN = [dict(zip(HEAD, row)) for row in (
    ("100", "Mill / Pump", "Grease bearings", "1", "MON", "02/12/2026", "", "OEM", "Pump service"),
    ("101", "Mill / Pump", "Check alignment", "3", "MON", "05/10/2026", "", "OEM", "Pump service"),
    ("102", "Mill / Pump", "Overhaul", "2", "YR", "05/02/2026", "", "OEM", "Pump service"),
    ("103", "Mill / Pump", "Change oil", "500 h or 6 months", "", "05/10/2026", "", "OEM", "Pump service"),
    ("104", "Mill / Fan", "Inspect guards", "first Monday of every month", "", "", "04/01/2027", "WHS", "Fan round"),
    ("105", "Mill / Fan", "Statutory test", "1 March every year", "", "01/03/2026", "", "WHS", ""),
)]
MAPPING = {
    "columns": {"external_id": "Maintenance item", "position": "Functional loc.", "name": "Item text", "interval": "Cycle",
                "unit": "Unit", "last_done": "Last completion", "next_due": "Next planned date", "source": "Reason",
                "package": "Package"},
    "values": {"source": {"OEM": "oem", "WHS": "statutory"}}, "date_format": "day_first",
}


@pytest.fixture()
def m():
    m = fresh(as_of=TODAY)
    importer.run(m, [{"position": "Mill > Pump", "item": "KSB", "serial": "E-1", "fitted": "2018-03-04"},
                     {"position": "Mill > Fan"}])
    return m


def bring(m, rows=PLAN, profile=MAPPING, **kw) -> dict:
    return importer.run(m, rows, profile=profile, kind="plan", **kw)


def tasks(m) -> dict:
    return {t["name"]: m._task_view(t) for t in m.s.nodes(m.org, "Task")}


def plain(**row) -> dict:
    return {"position": "Mill > Pump", "task": "Service", "interval": "3 months", **row}


# ---- the tasks -------------------------------------------------------------------------------

def test_each_task_falls_due_from_when_it_was_last_done(m):
    said = bring(m)
    assert (said["new"], said["tasks_created"], said["already_there"]) == (6, 6, 0)
    here = tasks(m)
    assert {n: (t["last_done"], t["next_due"]) for n, t in here.items() if not t.get("package")} == {
        "Overhaul": ("2026-02-05", "2028-02-05"), "Change oil": ("2026-10-05", "2027-04-05"),
        "Statutory test": ("2026-03-01", "2027-03-01")}
    oil = here["Change oil"]
    assert (oil["interval"], oil["unit"], oil["also_interval"], oil["also_unit"]) == (500, "hours", 6, "months")
    assert here["Statutory test"]["rule_text"] == "1 March, every year" and here["Statutory test"]["source"] == "statutory"
    assert here["Overhaul"]["source"] == "oem" and here["Overhaul"]["external_id"] == "102"
    assert any("nothing here counts them yet" in n for n in said["notes"])
    rebuilt(m)


def test_a_task_made_in_the_app_the_same_way_falls_due_the_same_day(m):
    pump = next(p["id"] for p in m.s.nodes(m.org, "Position") if p["name"] == "Pump")
    for how, often in (("6 weeks", (6, "weeks")), ("90 days", (90, "days")), ("5 years", (5, "years"))):
        bring(m, [plain(task=f"In {how}", interval=how, **{"last done": "2026-08-31"})], None)
        m.create_task(pump, f"App {how}", *often, last_done="2026-08-31")
        assert tasks(m)[f"In {how}"]["next_due"] == tasks(m)[f"App {how}"]["next_due"]


def test_the_sheets_next_date_counts_when_it_has_one(m):
    bring(m, [plain(**{"next due": "2027-02-14"}), plain(task="Both", **{"last done": "2026-11-20", "next due": "2027-01-09"}),
              plain(task="By use", interval="500 h", **{"next due": "2027-02-14"})], None)
    here = tasks(m)
    assert here["Service"]["next_due"] == "2027-02-14" and here["Both"]["next_due"] == "2027-01-09"
    assert here["By use"]["next_due"] is None  # its counter says, not the sheet


def test_a_rule_counts_its_months_from_the_dates_in_the_sheet(m):
    bring(m, [plain(interval="every 3 months on the 15th", **{"last done": "2026-11-15"}),
              plain(task="From next", interval="every 6 months on the 1st", **{"next due": "2027-03-01"})], None)
    assert tasks(m)["Service"]["next_due"] == "2027-02-15" and tasks(m)["From next"]["next_due"] == "2027-03-01"


def test_a_task_on_an_item_goes_with_the_item(m):
    said = bring(m, [{"serial number": "E-1", "task": "Calibrate", "interval": "1 year", "package": "Pump service"}], None)
    assert tasks(m)["Calibrate"]["subject"]["kind"] == "item"
    assert said["packaged"] == 0 and any("goes where the item goes" in n for n in said["notes"])


def test_the_same_sheet_again_adds_nothing_and_a_dry_run_writes_nothing(m):
    before = m.s.snapshot()
    assert bring(m, dry_run=True)["tasks_created"] == 6 and m.s.snapshot() == before
    bring(m)
    seen, before = m.s.event_count(m.org), m.s.snapshot()
    said = bring(m)
    assert said["new"] == 0 and said["already_there"] == 6
    assert m.s.event_count(m.org) == seen and m.s.snapshot() == before


def test_a_task_here_already_is_left_as_it_is(m):
    pump = next(p["id"] for p in m.s.nodes(m.org, "Position") if p["name"] == "Pump")
    m.create_task(pump, "Service", 6, "months", last_done="2026-10-01")
    before = tasks(m)["Service"]["next_due"]
    said = bring(m, [plain(**{"task id": "T9", "last done": "2026-12-01", "package": "Round"})], None)
    here = tasks(m)["Service"]
    assert (here["next_due"], here["interval"], here["external_id"]) == (before, 6, "T9")
    assert said["tasks_created"] == 0 and said["ids_added"] == 1 and said["packages_created"] == 0
    assert any("done every 6 months: left as it is" in n for n in said["notes"])
    assert any("another last done date" in n for n in said["notes"])
    assert any("not in the package Round" in n for n in said["notes"])


# ---- the packages ----------------------------------------------------------------------------

def test_tasks_of_one_package_share_its_visits(m):
    said = bring(m)
    assert said["packages_created"] == 2 and said["packaged"] == 3
    here = tasks(m)
    service = next(p for p in m.s.nodes(m.org, "WorkPackage") if p["name"] == "Pump service")
    # Greasing sets the visits; alignment, every 3 months and due about then, comes on every third.
    assert (service["timing"], service["every"], service["unit"]) == ("from_last_visit", 1, "months")
    visits = m._package_next_visits(service, 4)
    assert [(v["on"], v["tasks"]) for v in visits] == [("2027-01-02", 2), ("2027-02-02", 1), ("2027-03-02", 1), ("2027-04-02", 2)]
    assert here["Grease bearings"]["next_due"] == "2027-01-02"
    # The overhaul isn't due for a year, and the oil goes by hours too: each keeps its own dates.
    assert any(n.startswith("Row 4: It's done less often than its package's visits") for n in said["notes"])
    assert any(n.startswith("Row 5: It goes by use") for n in said["notes"])
    # A rule's package goes on the rule's dates.
    fan = next(p for p in m.s.nodes(m.org, "WorkPackage") if p["name"] == "Fan round")
    assert fan["timing"] == "fixed" and fan["pattern"] == {"weekday": "Monday", "nth": 1}
    assert [v["on"] for v in m._package_next_visits(fan, 2)] == ["2027-01-04", "2027-02-01"]
    rebuilt(m)


def test_a_task_late_already_stays_late_in_its_package(m):
    bring(m, [plain(package="Round", **{"last done": "2026-01-10"})], None)
    here = tasks(m)["Service"]
    assert here["package"]["name"] == "Round" and here["overdue"] is True and here["next_due"] == "2026-04-10"


def test_new_tasks_join_the_package_that_is_here(m):
    bring(m)
    said = bring(m, [plain(task="Clean strainer", interval="1 month", package="pump service"),
                     plain(task="Replace filter", interval="2 months", package="Pump service")], None)
    assert said["packages_created"] == 0 and said["packaged"] == 1
    assert tasks(m)["Clean strainer"]["package"]["name"] == "Pump service"
    assert not tasks(m)["Replace filter"].get("package") and any("isn't due on the next one" in n for n in said["notes"])


def test_a_package_is_on_one_asset(m):
    importer.run(m, [{"position": "Quarry > Crusher"}])
    said = bring(m, [plain(package="Monthly round"), plain(position="Quarry > Crusher", package="Monthly round")], None)
    assert said["packages_created"] == 2  # one on each


# ---- how often, as people write it -----------------------------------------------------------

@pytest.mark.parametrize("text, unit, limits, rule", [
    ("3", "MONTHS", ((3, "months"),), None), ("6M", "", ((6, "months"),), None), ("90", "D", ((90, "days"),), None),
    ("1,000", "H", ((1000, "hours"),), None), ("Quarterly", "", ((3, "months"),), None),
    ("6-monthly", "", ((6, "months"),), None), ("Every two weeks", "", ((2, "weeks"),), None),
    ("Annual", "", ((1, "years"),), None), ("250 operating hours", "", ((250, "hours"),), None),
    ("500 h / 6 months", "", ((500, "hours"), (6, "months")), None),
    ("every 6 months or 500 running hours, whichever comes first", "", ((6, "months"), (500, "hours")), None),
    ("first Monday of every month", "", ((1, "months"),), {"kind": "monthly", "every": 1, "weekday": "Monday", "nth": 1}),
    ("last day of each month", "", ((1, "months"),), {"kind": "monthly", "every": 1, "day": 31}),
    ("every 3 months on the 15th", "", ((3, "months"),), {"kind": "monthly", "every": 3, "day": 15}),
    ("every 2 weeks on Tuesday", "", ((2, "weeks"),), {"kind": "weekly", "every": 2, "weekdays": ["Tuesday"]}),
    ("first Tuesday of November", "", ((1, "years"),),
     {"kind": "yearly", "every": 1, "month": 11, "weekday": "Tuesday", "nth": 1}),
    ("1 March every year", "", ((1, "years"),), {"kind": "yearly", "every": 1, "month": 3, "day": 1}),
    ("12 months at the next shutdown", "", ((12, "months"),), {"kind": "shutdowns", "every": 12, "unit": "months"}),
])
def test_how_often_is_read_as_people_write_it(text, unit, limits, rule):
    found = rhythm.read(text, unit, Numbers().read)
    assert found.limits == limits
    assert (found.rule and {k: v for k, v in found.rule.items() if k != "version"}) == rule


@pytest.mark.parametrize("text, unit, says", [
    ("3", "", "'3' has no unit"), ("bimonthly", "", "can mean two things"), ("3", "fathoms", "isn't a unit we know"),
    ("0", "months", "it's more than 0"), ("3 months", "weeks", "Make them agree"), ("31 February", "", "isn't an interval"),
    ("500 h, 6 months, 2 years", "", "at most two"), ("30 days or 10 days", "", "keep the shorter"),
    ("when it squeaks", "", "first Monday of every month"), ("", "", "doesn't say how often"),
    ("500 h at a shutdown", "", "whole days, weeks, months or years"),
])
def test_how_often_that_cannot_be_read_says_what_to_write(text, unit, says):
    with pytest.raises(ValueError, match=says):
        rhythm.read(text, unit, Numbers().read)


def test_a_meters_interval_beside_a_blank_one_stands_alone(m):
    bring(m, [plain(interval="0", unit="DAYS", **{"or every": "250", "or every unit": "H"}),
              plain(task="Two", interval="6", unit="MONTHS", **{"or every": "500", "or every unit": "H"})], None)
    here = tasks(m)
    assert (here["Service"]["interval"], here["Service"]["unit"], here["Service"]["also_interval"]) == (250, "hours", None)
    assert (here["Two"]["interval"], here["Two"]["also_interval"], here["Two"]["also_unit"]) == (6, 500, "hours")


# ---- what's refused --------------------------------------------------------------------------

def test_mistakes_are_said_by_row_and_column_and_nothing_goes_in(m):
    before = m.s.snapshot()
    rows = [plain(interval="now and then"), plain(task=""), plain(**{"last done": "2027-02-01"}),
            plain(task="A", **{"last done": "2026-06-01", "next due": "2026-05-01"}), plain(task="B"),
            plain(task="B", interval="6 months"), {"task id": "7", **plain(task="C")}, {"task id": "7", **plain(task="D")},
            plain(position="", task="E"), plain(position="Mill > Pmp", task="F")]
    rows = [{**dict.fromkeys(("task id", "last done", "next due"), ""), **r} for r in rows]
    with pytest.raises(ImportProblems) as err:
        bring(m, rows, None)
    said = {(tuple(p["rows"]), p["column"]): p["text"] for p in err.value.problems}
    assert "isn't an interval we can read" in said[((2,), "interval")]
    assert "no name" in said[((3,), "task")]
    assert "in the future" in said[((4,), "last done")]
    assert "can't be next due (2026-05-01)" in said[((5,), "next due")]
    assert "Row 6 is 'B' in the same place too" in said[((7,), "task")]
    assert "Row 8 has the task ID 7 too" in said[((9,), "task id")]
    assert "no position, and no item" in said[((10,), "position")]
    # And what only the workspace can say, in the same list: all of it can be put right at once.
    assert "There's no position 'Mill > Pmp' here" in said[((11,), "position")]
    with pytest.raises(ImportProblems, match="Row 2, position: There's no position 'Mill > Pmp' here"):
        bring(m, [plain(position="Mill > Pmp")], None)
    assert m.s.snapshot() == before


# ---- what the next one counts from ------------------------------------------------------------

def done(m, clock_day, name):
    """The task's own work order closed on that day."""
    task = next(t for t in m.s.nodes(m.org, "Task") if t["name"] == name)
    m.close_work_order(m.open_work_order(None, None, "preventive", task["id"])["id"], on=clock_day)
    return m._task_view(m.s.node(m.org, task["id"]))["next_due"]


def test_what_the_next_one_counts_from_comes_with_the_task(m):
    rows = [plain(task="Relief valve", interval="1 year", **{"last done": "2026-01-02", "The next one counts from": "The plan's dates"}),
            plain(task="Filter", interval="1 year", **{"last done": "2026-01-02", "The next one counts from": "the day it was done"}),
            plain(task="Strainer", interval="1 year", **{"last done": "2026-01-02", "The next one counts from": ""}),
            plain(task="Test", interval="1 year", **{"last done": "2026-01-02", "next due": "2027-01-05",
                                                      "The next one counts from": "plan"})]
    said = bring(m, rows, None)
    assert said["tasks_created"] == 4 and not said["notes"]
    assert {n: t["counts_from"]["value"] for n, t in tasks(m).items()} == {
        "Relief valve": "plan", "Filter": "done", "Strainer": "done", "Test": "plan"}
    assert (done(m, TODAY, "Relief valve"), done(m, TODAY, "Filter")) == ("2028-01-02", "2027-12-23")
    assert done(m, TODAY, "Test") == "2028-01-05"  # on from the date in the sheet
    rebuilt(m)
    again = bring(m, [rows[0] | {"The next one counts from": "done"}], None)
    assert again["already_there"] == 1 and any("counts from the plan's dates: left as it is" in n for n in again["notes"])
    with pytest.raises(ImportProblems, match="The next one counts from"):
        bring(m, [plain(task="Other", **{"The next one counts from": "sometimes"})], None)


def test_a_package_counts_from_what_its_most_frequent_tasks_say(m):
    def on(task, interval, counts, last, package):
        return plain(task=task, interval=interval, package=package,
                     **{"last done": last, "The next one counts from": counts})

    said = bring(m, [on("Grease", "1 month", "plan", "2026-10-05", "Plan round"),
                     on("Clean", "1 month", "done", "2026-12-05", "Plan round"),
                     on("Check", "1 month", "", "2026-12-02", "Done round"),
                     on("Yearly", "first Monday of every month", "done", "", "")], None)
    here = tasks(m)
    assert m.package(here["Grease"]["package"]["id"])["timing"] == "fixed"
    assert m.package(here["Check"]["package"]["id"])["timing"] == "from_last_visit"
    # Late when it came in, it stays late; the visits owed since aren't made up.
    assert here["Grease"]["overdue"] and here["Grease"]["next_due"] == "2026-11-05"
    assert m.package(here["Grease"]["package"]["id"])["next_visit"] == "2027-01-05"
    assert [n for n in said["notes"] if "counts from" in n] == [
        "Row 3: The next one counts from the plan's dates, as the package Plan round's visits do."]
    assert any("Its pattern sets its dates" in n for n in said["notes"])
    rebuilt(m)
    joined = bring(m, [on("Strainer", "1 month", "plan", "2026-12-02", "Done round")], None)
    assert any("counts from the day it was done, as the package Done round's visits do" in n for n in joined["notes"])


def test_a_column_called_equipment_is_where_the_task_is_done_unless_it_holds_codes(m):
    from backend.maintenance.imports import preview

    def guessed(**row) -> dict:
        return preview.columns(m, importer.rows_given([{"Task": "Service", "Every": "3 months", **row}]), kind="plan")["columns"]

    named = guessed(Equipment="Mill > Pump")
    assert named["position"] == "Equipment" and "item" not in named
    # Another system's equipment number is the item's, and so are the words beside a column of places.
    numbered = guessed(Equipment="10004711")
    assert numbered["item"] == "Equipment" and "position" not in numbered
    both = guessed(Equipment="KSB 80", **{"Functional loc.": "Mill > Pump"})
    assert (both["position"], both["item"]) == ("Functional loc.", "Equipment")
