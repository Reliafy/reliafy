"""What a task takes as worksheet cells: written by the exports, read back by the imports."""
import pytest

from backend.maintenance import fmea_sheet, rcm_sheet
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import excel, task_needs

ORG = "org"
# The same task and cells as frontend/src/rcmImport.test.js writes.
CHANGE = {"cost": 1800, "resources": {
    "labour": [{"trade": "Fitter", "people": 2, "hours": 1.5}, {"trade": "Electrician", "people": 1, "hours": 0.5}],
    "tools": [{"name": "Torque wrench"}, {"name": "Feeler gauge", "qty": 2}],
    "spares": [{"part_id": "p", "name": "Seal kit SK-75", "qty": 1}],
    "consumables": [{"name": "Oil; VG 68", "qty": 0.5, "unit": "L", "cost": 4.5}],
    "access": {"permits": ["Isolation", "Hot work"], "downtime_hours": 4}}}
CELLS = ["2 × 1.5; 0.5", "Fitter; Electrician", "Torque wrench; Feeler gauge × 2", "Seal kit SK-75 × 1",
         "Oil, VG 68 × 0.5 L @ 4.5", "Isolation; Hot work", 4, 1800]


def _read(**cells):
    mapping = {f["id"]: f["label"] for f in task_needs.FIELDS}
    return task_needs.read(lambda f: str(cells.get(f, "")), mapping, lambda t: t)


def test_a_task_is_written_as_cells_and_read_back():
    assert task_needs.write(CHANGE) == CELLS
    assert task_needs.write(None) == [""] * len(task_needs.COLUMNS) == task_needs.write({})
    found, problems = _read(**dict(zip(task_needs.IDS, CELLS)))
    assert not problems
    assert found == {
        "trade": "Fitter", "labour": CHANGE["resources"]["labour"], "permits": ["Isolation", "Hot work"],
        "tools": [{"name": "Torque wrench"}, {"name": "Feeler gauge", "qty": 2.0}],
        "spares": [{"name": "Seal kit SK-75", "qty": 1.0}],
        "consumables": [{"name": "Oil, VG 68", "qty": 0.5, "unit": "L", "cost": 4.5}], "downtime_hours": 4.0, "cost": 1800.0}
    # One person and one trade is a number and a word, as before.
    one = {"trade": "Fitter", "resources": {"labour": [{"trade": "", "people": 1, "hours": 0.25}]}}
    assert task_needs.write(one)[:2] == [0.25, "Fitter"]
    assert task_needs.write({"cost": {"amount": 6, "source": "lsa"}})[-1] == ""  # worked out, not typed
    assert _read(labour_hours="0.25 h", trade="Fitter")[0] == {"trade": "Fitter", "hours": 0.25}


def test_a_name_with_an_x_or_a_size_in_it_stays_a_name():
    assert _read(spares="O-ring 40 x 3; Seal kit × 2")[0]["spares"] == [{"name": "O-ring 40 x 3"}, {"name": "Seal kit", "qty": 2.0}]
    assert task_needs.write({"resources": {"tools": [{"name": "Shim × 2"}]}})[2] == "Shim × 2 × 1"
    assert _read(tools="Shim × 2 × 1")[0]["tools"] == [{"name": "Shim × 2", "qty": 1.0}]


@pytest.mark.parametrize("cells, says", [
    ({"labour_hours": "half an hour"}, "labour hours are a number of hours"),
    ({"labour_hours": "1; 2; 3", "trade": "Fitter; Electrician"}, "3 entries, and 2 trades"),
    ({"consumables": "Grease"}, "each consumable says how much"),
    ({"downtime_hours": "all day"}, "a number of hours"), ({"cost_each": "ask Sam"}, "an amount"),
])
def test_a_cell_that_cant_be_read_says_which_and_why(cells, says):
    _, problems = _read(**cells)
    assert len(problems) == 1 and says in problems[0] and list(cells.values())[0][:40] in problems[0]


def test_amounts_are_read_with_their_symbol_and_commas():
    assert _read(cost_each="$1,800")[0] == {"cost": 1800.0} and _read(cost_each="322.50")[0] == {"cost": 322.5}


HEAD = ("Position,Function,Functional failure,Failure mode,Consequence,Decision,Task,Interval,Interval unit,"
        + ",".join(task_needs.COLUMNS) + "\n")


def _sheet(cells):
    row = ",".join(f'"{c}"' for c in cells)
    return excel.read_csv((HEAD + f"Pump P-1,Pump water,Delivers none,Seal worn,Operational,Replace at age,Change the seal,24,months,{row}\n")
                          .encode(), "P RCM.csv")


@pytest.fixture
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


def test_a_worksheet_brings_how_each_task_is_done_to_a_like_position(m):
    kit = m.create_part("SK-75", "Seal kit SK-75", unit_cost=640)["id"]
    m.create_position("Pump P-1")
    two = m.create_position("Pump P-2")["id"]
    table = _sheet(CELLS)
    opts = rcm_sheet.default_options(table)
    assert {f: opts["mapping"].get(f) for f in task_needs.IDS} == dict(zip(task_needs.IDS, task_needs.COLUMNS))
    out = rcm_sheet.run(m, two, table, opts, dry_run=False)
    assert out["ok"], out
    task = m.explain_task(m._tasks_on(two)[0]["id"])["task"]
    r = task["resources"]
    assert r["labour"] == CHANGE["resources"]["labour"] and task["trade"] == "Fitter" and task["cost"]["typed"] == 1800
    # The part in the register is linked by its name, so its price comes with it.
    assert [(s["part_id"], s["qty"], s["unit_cost"]) for s in r["spares"]] == [(kit, 1, 640)]
    assert r["access"] == {"permits": ["Isolation", "Hot work"], "downtime_hours": 4}
    # And the read behind both exports carries it: the Excel file writes the same cells.
    rows = fmea_sheet.rows(m.rcm_worksheet(two, "this"))
    got = dict(zip(rows[0], rows[1]))
    assert [got[c] for c in task_needs.COLUMNS] == ["2 × 1.5; 0.5", "Fitter; Electrician", "Torque wrench; Feeler gauge × 2",
                                                    "Seal kit SK-75 × 1", "Oil, VG 68 × 0.5 L @ 4.5", "Isolation; Hot work", 4, 1800]
    assert [got[c] for c in task_needs.COST_COLUMNS] == ["", ""]  # its cost is typed
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before
    # Again: nothing to add.
    events = m.s.event_count(ORG)
    assert rcm_sheet.run(m, two, table, opts, dry_run=False)["ok"] and m.s.event_count(ORG) == events


def test_what_the_record_wont_take_is_a_row_error_and_nothing_is_written(m):
    pid = m.create_position("Pump P-1")["id"]
    events = m.s.event_count(ORG)
    cells = list(CELLS)
    cells[2] = "T" * 300
    table = _sheet(cells)
    out = rcm_sheet.run(m, pid, table, rcm_sheet.default_options(table), dry_run=False)
    assert not out["ok"] and any(e.startswith("Row 2: The tool's name is") for e in out["errors"]), out["errors"]
    assert m.s.event_count(ORG) == events


def test_a_checks_point_and_its_p_f_interval_are_columns_and_an_import_says_what_it_leaves(m):
    one, two = m.create_position("Pump P-1")["id"], m.create_position("Pump P-2")["id"]
    fn = m.add_function(one, "Pump water")["id"]
    ff = m.add_functional_failure(fn, "Delivers none")["id"]
    fm = m.add_failure_mode(one, "Bearing wears", functional_failure_id=ff)["id"]
    m.decide_failure_mode(fm, "operational", {"outcome": "on_condition", "task": "Vibration check", "interval": 4, "interval_unit": "weeks"})
    check = m._tasks_on(one)[0]["id"]
    point = m.add_point(one, "P-1-VIB", unit="mm/s", alarm_above=7.1)
    m.set_task_resources(check, {"tools": [{"name": "Analyser", "qty": 1}, {"name": "P-1-VIB", "qty": 1, "point_id": point["id"]}]})

    def sheet():
        read = m.rcm_worksheet(one, "this")
        mode = read["positions"][0]["functions"][0]["failures"][0]["modes"][0]
        # What the read adds from the saved P-F calculation (rcm_decisions), and that calculation's name.
        mode["decision"] |= {"check_from": {"pf_interval": 8, "pf_unit": "weeks", "act_time": 1}, "artifact_name": "Bearing: check interval"}
        rows = fmea_sheet.rows(read)
        return rows, excel.read_csv("\n".join(",".join('"%s"' % ("" if c is None else c) for c in row) for row in rows).encode(), "P-1 RCM.csv")

    rows, table = sheet()
    got = dict(zip(rows[0], rows[1]))
    assert [got[c] for c in task_needs.CHECK_COLUMNS] == ["P-1-VIB", "mm/s", 7.1, "", "8 weeks", "1 week"]
    assert got["Tools"] == "Analyser × 1"  # the point isn't a tool a like position would get
    opts = rcm_sheet.default_options(table)
    assert {f: opts["mapping"].get(f) for f in task_needs.CHECK_IDS} == dict(zip(task_needs.CHECK_IDS, task_needs.CHECK_COLUMNS))
    left = {"name": "P-1-VIB", "unit": "mm/s", "alarm_above": 7.1, "task": "Vibration check",
            "position": {"id": two, "name": "Pump P-2"}, "row": 2}
    assert rcm_sheet.run(m, two, table, opts, dry_run=True)["left"] == {"points": [left], "evidence": ["Bearing: check interval"]}
    out = rcm_sheet.run(m, two, table, opts, dry_run=False)
    assert out["ok"], out["errors"]
    made = m._tasks_on(two)[0]["id"]
    assert out["left"]["points"] == [left | {"task_id": made}]
    # Nothing is made by itself: no point, no evidence; the working goes in the notes, once.
    assert not m._points_on(two) and [x["name"] for x in m._get(made, "Task")["resources"]["tools"]] == ["Analyser"]
    mode = m.rcm_worksheet(two, "this")["positions"][0]["functions"][0]["failures"][0]["modes"][0]
    assert mode["notes"] == "Interval from the worksheet: P-F 8 weeks, time to act 1 week → 4 weeks." and not mode["decision"].get("evidence")
    again = rcm_sheet.run(m, two, table, opts, dry_run=False)
    assert again["left"] == {"points": [], "evidence": []} and len(m._tasks_on(two)) == 1
    # Notes that hold it already (a calculation's own paragraph) don't get it twice.
    m.update_failure_mode(fm, notes="Interval from the P-F calculator (1 Dec 2026): P-F 8 weeks, time to act 1 week → 4 weeks (half the P-F interval).")
    three = m.create_position("Pump P-3")["id"]
    _, table = sheet()
    assert rcm_sheet.run(m, three, table, opts, dry_run=False)["ok"]
    notes = m.rcm_worksheet(three, "this")["positions"][0]["functions"][0]["failures"][0]["modes"][0]["notes"]
    assert notes.count("Interval from the") == 1
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def test_a_cost_worked_out_has_its_own_columns_with_the_hours_it_leaves_out(m):
    pid = m.create_position("Pump P-1")["id"]
    fm = m.add_failure_mode(pid, "Seal worn")["id"]
    m.decide_failure_mode(fm, "operational", {"outcome": "fixed_interval", "task": "Change the seal", "interval": 12, "interval_unit": "months"})
    task = m._tasks_on(pid)[0]["id"]
    m.set_task_resources(task, {"labour": [{"trade": "Fitter", "people": 1, "hours": 1.5}],
                                "consumables": [{"name": "Seal kit", "qty": 1, "unit": "", "cost": 180}]})
    assert m.task_cost(task)["lsa"]["unpriced_labour"] == [{"trade": "Fitter", "hours": 1.5}]

    def row():
        rows = fmea_sheet.rows(m.rcm_worksheet(pid, "this"))
        return dict(zip(rows[0], rows[1]))

    # The screen's $180, and what isn't in it; Cost each time stays for one typed (an import reads that back).
    assert [row()[c] for c in ("Cost each time", *task_needs.COST_COLUMNS)] == ["", 180, "1.5 h Fitter (no rate)"]
    m.set_trade_rate("Fitter", 100)
    assert [row()[c] for c in task_needs.COST_COLUMNS] == [330, ""]
    head = [*task_needs.COLUMNS, *task_needs.COST_COLUMNS]
    table = excel.read_csv((",".join(["Failure mode", *head]) + "\n" + ",".join(["Seal worn", *(["1"] * len(head))]) + "\n").encode(), "x.csv")
    assert not set(rcm_sheet.default_options(table)["mapping"].values()) & set(task_needs.COST_COLUMNS)
