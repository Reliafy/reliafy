"""A workspace's maintenance data as files: the tables (export_all.py), the job that makes
them (export_jobs.py), its routes, and the Orders page's own list (order_list.py)."""

import csv
import io
import json
import threading
import time
import zipfile
from datetime import timedelta

import mongomock
import pytest
from openpyxl import load_workbook

from backend.maintenance import export_all, export_jobs, order_list
from backend.maintenance import runtime as maintenance_runtime
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance, NotFound
from backend.maintenance.store import GraphStore
from backend.tests.test_api_tools import A, B, _auth, env, maint  # noqa: F401 - fixtures

ORG = "user-1"


def build(m) -> dict:
    """A small workspace with one of everything the tables read. Returns its ids by name."""
    ids = {}
    site = m.create_location("Site A")["id"]
    house = m.create_location("Pump house", parent_id=site)["id"]
    store = m.create_location("Store")["id"]
    plant = m.create_position("Cooling water", location_id=house)["id"]
    pump = m.create_position("Pump 1", parent_id=plant, tag="=P-1", position_class="Pump")["id"]
    item = m.fit(pump, new_item={"name": "Pump unit", "serial": "SN-1", "nameplate": {"kW": 11}}, on="2026-01-05")
    ids |= {"site": site, "house": house, "store": store, "plant": plant, "pump": pump,
            "item": next(i["id"] for i in m.s.nodes(m.org, "Item"))}
    assert item
    spare = m.create_item("Spare pump", serial="SN-2")["id"]
    m.place_item(spare, store, on="2026-02-01")
    ids["spare"] = spare
    mode = m.add_failure_mode(pump, "Seal leaks", consequence="operational")["id"]
    ids["mode"] = mode
    grease = m.create_task(pump, "Grease the bearings", 3, "months", failure_mode_id=mode,
                           checklist=["Isolate", "Two shots"], instructions="Use the red gun")["id"]
    m.set_task_season(grease, {"months": [10, 11, 12]}, None)
    first = m.create_task(plant, "Walk round", 1, "months")["id"]
    m.set_task_rule(first, {"kind": "monthly", "nth": 1, "weekday": "Saturday", "every": 1})
    weekly = m.create_task(pump, "Listen to it", 1, "weeks")["id"]
    package = m.create_package("Weekly round", position_id=plant, every=1, unit="weeks", tasks=[weekly])["id"]
    ids |= {"grease": grease, "first": first, "weekly": weekly, "package": package}
    part = m.create_part("G-1", "Grease", unit_cost=4.5)["id"]
    m.adjust_stock(part, store, 10, "Opening stock")
    ids["part"] = part
    m.set_trade_rate("Fitter", 95)
    m.set_trade_hours({"fitter": 76, "Rigger": 38})
    order = m.open_work_order(pump, "=Seal weeping", notes="Drive end")["id"]
    m.log_labour(order, 2, "Sam", 80)
    m.add_part_used(order, quantity=2, part_id=part, unit_cost=4.5)
    m.add_cost(order, "Crane", 100)
    m.close_work_order(order, actions=[{"kind": "repair", "failure_mode_id": mode, "notes": "New lip seal"}],
                       notes="Dry now")
    ids["order"] = order
    ids["open"] = m.open_work_order(task_id=grease, position_id=pump, title="Grease the bearings", due="2026-01-31",
                                    type="preventive")["id"]
    point = m.add_point(pump, "Vibration", unit="mm/s", alarm_above=7)["id"]
    wrong = m.record_reading(point, 60, on="2026-03-01")
    m.record_reading(point, 3, on="2026-03-02", note="after greasing")
    reading = next(r for r in m.s.nodes(m.org, "Reading") if r["value"] == 60)
    m.void_reading(reading["id"], "Missed the decimal point")
    assert wrong
    ids["point"] = point
    m.add_document("https://example.com/manual.pdf", "Manual", "manual", target_id=pump)
    gone = m.add_document("https://example.com/old.pdf", "Old manual", "manual", target_id=pump)
    m.remove_document(gone["id"])
    ids["report"] = m.file_failure_report(pump, "Seal failed early", "Third this year")["id"]
    return ids


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


def as_json(m) -> dict:
    out = io.BytesIO()
    counts = export_all.write_zip(m, out, "Demo")
    z = zipfile.ZipFile(out)
    tables = {n[5:-5]: json.loads(z.read(n)) for n in z.namelist() if n.startswith("json/")}
    assert counts == {name: len(rows) for name, rows in tables.items()}
    return tables


# ---- the tables ---------------------------------------------------------------------------

def test_every_kind_of_record_is_there_with_its_id(m):
    ids = build(m)
    before = m.s.snapshot()
    t = as_json(m)
    assert m.s.snapshot() == before  # only a read
    by = {name: {r.get("id"): r for r in rows} for name, rows in t.items()}
    pump = by["assets"][ids["pump"]]
    assert pump["path"] == "Cooling water > Pump 1" and pump["parent_id"] == ids["plant"]
    assert (pump["location"], pump["location_id"], pump["location_own"]) == ("Site A > Pump house", ids["house"], False)
    assert (pump["serial"], pump["item_id"], pump["class"]) == ("SN-1", ids["item"], "Pump")
    assert set(by["places"]) == {ids["site"], ids["house"], ids["store"]}
    assert by["items"][ids["item"]]["position_id"] == ids["pump"] and by["items"][ids["item"]]["nameplate_text"] == "kW: 11"
    assert by["items"][ids["spare"]]["location"] == "Store" and not by["items"][ids["spare"]]["position_id"]
    [fitment] = t["fitments"]
    assert (fitment["item_id"], fitment["position_id"], fitment["from"], fitment["to"]) == (
        ids["item"], ids["pump"], "2026-01-05", None)
    assert t["stored_items"][0]["location_id"] == ids["store"]
    assert by["failure_modes"][ids["mode"]]["task_ids"] == [ids["grease"]]
    assert by["failure_reports"][ids["report"]]["title"] == "Seal failed early"
    assert by["parts"][ids["part"]]["unit_cost"] == 4.5
    [stock] = t["stock"]
    assert stock["quantity"] == 10 and stock["location"] == "Store" and stock["part_id"] == ids["part"]
    assert t["stock_moves"][0]["stock_id"] == stock["id"]
    assert t["trades"] == [{"trade": "Fitter", "rate": 95, "hours": 76}, {"trade": "Rigger", "rate": None, "hours": 38}]
    # A document taken off is left out; a reading struck out is kept, and says so.
    assert [f["url"] for f in t["files"]] == ["https://example.com/manual.pdf"]
    assert {(r["value"], r["struck_out"], r["voided_reason"]) for r in t["readings"]} == {
        (60, True, "Missed the decimal point"), (3, False, None)}


def test_a_tasks_timing_is_in_words_and_as_data(m):
    ids = build(m)
    tasks = {r["id"]: r for r in as_json(m)["tasks"]}
    grease = tasks[ids["grease"]]
    assert grease["timing"].startswith("every 3 months, ") and "October" in grease["timing"]
    assert (grease["interval"], grease["unit"], grease["season"]) == (3, "months", {"months": [10, 11, 12]})
    assert grease["checklist"] == ["Isolate", "Two shots"] and grease["failure_mode_ids"] == [ids["mode"]]
    first = tasks[ids["first"]]
    assert first["timing"] == "the first Saturday of every month"
    assert first["rule"]["kind"] == "monthly" and first["rule"]["weekday"] == "Saturday"
    assert tasks[ids["weekly"]]["package_id"] == ids["package"]
    assert tasks[ids["weekly"]]["timing"] == "on the visits of Weekly round, else every week"


@pytest.mark.parametrize("task, trigger, words", [
    ({"interval": 250, "unit": "hours", "also_interval": 6, "also_unit": "months"}, None,
     "every 250 hours or every 6 months, whichever comes first"),
    ({"interval": 1, "unit": "days", "trigger": {"kind": "event"}}, {"text": "Lightning strike"},
     "on event: Lightning strike"),
    ({"interval": 1, "unit": "years", "trigger": {"kind": "event", "with_interval": True}}, {"text": "Storm"},
     "every year, and on event: Storm"),
])
def test_timing_words(task, trigger, words):
    assert export_all.timing_words(task, "", trigger) == words


def test_a_report_says_who_has_it_and_what_is_attached(m):
    ids = build(m)
    m.give_failure_report(ids["report"], "Alex", "Is the seal the right grade?", "2099-02-01")
    m.note_failure_report(ids["report"], "Third this year")
    m.attach_to_failure_report(ids["report"], "https://example.com/lab.pdf", "Lab report")
    t = as_json(m)
    [report] = t["failure_reports"]
    assert (report["with_name"], report["with_note"], report["with_due"]) == (
        "Alex", "Is the seal the right grade?", "2099-02-01")
    assert [n["text"] for n in report["notes"]] == ["Third this year"] and report["to_look_at"] is False
    link = next(f for f in t["files"] if f["name"] == "Lab report")
    assert (link["on_id"], link["url"], link["on"]) == (
        ids["report"], "https://example.com/lab.pdf", f"Failure report {report['number']}")


def test_next_due_is_the_services_own_date(m):
    build(m)
    for row in as_json(m)["tasks"]:
        view = m._task_view(m._get(row["id"], "Task"))
        assert (row["next_due"], row["overdue"]) == (view["next_due"], view["overdue"])


def test_work_orders_with_their_lines_labour_parts_and_costs(m):
    ids = build(m)
    t = as_json(m)
    order = next(w for w in t["work_orders"] if w["id"] == ids["order"])
    assert (order["status"], order["on_id"], order["on"], order["on_kind"]) == (
        "closed", ids["pump"], "Cooling water > Pump 1", "position")
    totals = m._wo_costs(ids["order"])["totals"]
    assert (order["hours"], order["labour_cost"], order["parts_cost"], order["other_cost"], order["total_cost"]) == (
        totals["hours"], totals["labour"], totals["parts"], totals["other"], totals["total"]) == (2, 160, 9, 100, 269)
    assert [(x["who"], x["hours"], x["cost"], x["work_order_id"]) for x in t["labour"]] == [("Sam", 2, 160, ids["order"])]
    assert [(x["part_id"], x["quantity"], x["cost"]) for x in t["parts_used"]] == [(ids["part"], 2, 9)]
    assert [(x["description"], x["amount"]) for x in t["other_costs"]] == [("Crane", 100)]
    assert [(x["kind"], x["failure_mode_id"]) for x in t["work_done"]] == [("repair", ids["mode"])]
    open_one = next(w for w in t["work_orders"] if w["id"] == ids["open"])
    assert open_one["overdue"] and open_one["task_ids"] == [ids["grease"]]
    lines = [x for x in t["work_order_lines"] if x["work_order_id"] == ids["open"]]
    assert [(x["line"], x["text"], x["done"]) for x in lines] == [(1, "Isolate", False), (2, "Two shots", False)]
    # A line of cost taken off is out of the list and the totals.
    m.remove_entry(t["other_costs"][0]["id"])
    after = as_json(m)
    assert after["other_costs"] == []
    assert next(w for w in after["work_orders"] if w["id"] == ids["order"])["total_cost"] == 169


def test_the_workbook_and_the_csv_hold_the_same_and_no_formulas(m):
    build(m)
    out, packed = io.BytesIO(), io.BytesIO()
    counts = export_all.write_xlsx(m, out, "Demo")
    assert counts == export_all.write_zip(m, packed, "Demo")
    wb = load_workbook(io.BytesIO(out.getvalue()))
    z = zipfile.ZipFile(packed)
    assert wb.sheetnames == [t.name for t in export_all.TABLES] + ["Read me"]
    for t in export_all.TABLES:
        sheet = list(wb[t.name].iter_rows(values_only=True))
        file = list(csv.reader(io.StringIO(z.read(f"csv/{t.file}.csv").decode("utf-8-sig"), newline="")))
        assert list(sheet[0]) == file[0] == [h for h, _ in t.columns]
        assert len(sheet) == len(file) == counts[t.file] + 1
        assert all(cell.data_type != "f" for row in wb[t.name].iter_rows() for cell in row)
        for row in file[1:]:
            assert row[0], t.name  # every row has its id
    # A workbook's cell says it's text; a CSV's can't, so it has a ' in front.
    assert "=Seal weeping" in [r[2] for r in wb["Work orders"].iter_rows(values_only=True, min_row=2)]
    assert "'=Seal weeping" in z.read("csv/work_orders.csv").decode("utf-8-sig")
    raw = json.loads(z.read("json/work_orders.json"))
    assert "=Seal weeping" in [w["title"] for w in raw]
    assert "Read me.txt" in z.namelist() and "Demo" in z.read("Read me.txt").decode("utf-8-sig")


def test_an_empty_workspace_has_every_sheet(m):
    out = io.BytesIO()
    assert set(export_all.write_xlsx(m, out).values()) == {0}
    assert len(load_workbook(out).sheetnames) == len(export_all.TABLES) + 1


def test_table_names_and_files_are_each_their_own():
    names = [t.name for t in export_all.TABLES]
    assert len(set(names)) == len(names) == len({t.file for t in export_all.TABLES})
    for t in export_all.TABLES:
        assert len({h for h, _ in t.columns}) == len(t.columns), t.name
        assert len(t.name) <= 31


def test_one_workspace_never_has_anothers(m):
    build(m)
    other = Maintenance(m.s, "user-2", "tester")
    other.create_position("Theirs")
    t = as_json(other)
    assert [p["name"] for p in t["assets"]] == ["Theirs"]
    assert sum(len(rows) for rows in t.values()) == 1


def test_work_orders_turned_off_are_left_out(m, monkeypatch):
    build(m)
    from backend import config

    monkeypatch.setattr(config, "WORK_MANAGEMENT", False)
    if any(t.orders for t in export_all.tables(m)):
        pytest.skip("work management isn't set by config here")
    names = {t.file for t in export_all.tables(m)}
    assert not names & {"work_orders", "labour", "work_done"} and {"assets", "tasks", "files"} <= names


def test_nor_are_they_where_the_workspace_turned_them_off(m):
    build(m)
    m.set_work_orders(False)
    assert not {"work_orders", "labour", "parts_used", "work_done"} & set(as_json(m))
    m.set_work_orders(True)
    assert as_json(m)["work_orders"]


@pytest.mark.no_rebuild_check  # writes the graph without the log on purpose
def test_reading_in_batches_gives_what_reading_at_once_does(m):
    for i in range(25):
        m.s.put_node(ORG, f"n{i}", "Position", {"name": f"P{i}"})
    m.s.put_node("other", "n1", "Position", {"name": "Theirs"})
    whole = m.s.nodes(ORG, "Position")
    for size in (1, 7, 25, 1000):
        assert list(m.s.each(ORG, "Position", size)) == whole
    assert list(m.s.each(ORG, "Item")) == []
    # One removed or changed while it's read: gone, or as it is by then.
    # (The last of them: Neo4j keeps no order between nodes written without the log.)
    reading = m.s.each(ORG, "Position", 5)
    next(reading)
    m.s.patch_node(ORG, whole[-1]["id"], {"name": "New name"})
    assert "New name" in [n["name"] for n in reading]


# ---- the order list ------------------------------------------------------------------------

def listed(m, **filters) -> list[str]:
    return [row[0] for row in order_list.rows(m, **filters)]


@pytest.fixture()
def orders(m):
    ids = build(m)
    ids["due_later"] = m.open_work_order(ids["plant"], "Paint it", due="2027-05-01")["id"]
    ids["no_date"] = m.open_work_order(ids["plant"], "Tidy up")["id"]
    ids["on_item"] = m.open_work_order(item_id=ids["spare"], position_id=None, title="Turn the shaft")["id"]
    ids["round"] = m.open_work_order(location_id=ids["site"], position_id=None, title="Site walk")["id"]
    dropped = m.open_work_order(ids["pump"], "Not needed")["id"]
    m.cancel_work_order(dropped, "Raised twice")
    ids["dropped"] = dropped
    m.generate(30)  # the package's visit
    return ids


def test_the_list_is_the_pages_list_in_its_order(m, orders):
    for tab in ("open", "done"):
        for location in (None, orders["site"], orders["house"], orders["store"]):
            assert listed(m, tab=tab, location_id=location) == [
                w["id"] for w in m.work_orders(tab, location)], (tab, location)
    assert orders["dropped"] in listed(m, tab="done")
    assert listed(m, location_id=orders["store"]) == [orders["on_item"]]


@pytest.mark.parametrize("q", ["seal", "#1", "1", "drive end", "DRY", "raised twice", "=p-1", "nothing like it", " "])
def test_the_closed_tabs_search_is_the_servers(m, orders, q):
    assert listed(m, tab="done", q=q) == [w["id"] for w in m.work_orders("done", None, q)]


def test_the_open_tabs_filters(m, orders):
    rows = m.work_orders("open")
    kind_of = {w["id"]: "package" if w.get("package") else "task" if w["type"] == "preventive" else "hand" for w in rows}
    for kind in ("task", "package", "hand"):
        assert listed(m, kind=kind) == [w["id"] for w in rows if kind_of[w["id"]] == kind]
        assert listed(m, kind=kind)
    # The page's search: number, title, what it's on, where, trade and package, any case.
    for q in ("grease", "#3", "PUMP", "store", "weekly round", "zzz"):
        want = [w["id"] for w in rows if any(q.lower() in str(f or "").lower() for f in (
            w["number"], f"#{w['number']}", w["title"], (w["subject"] or {}).get("name"),
            (w["location"] or {}).get("name"), w["trade"], (w.get("package") or {}).get("name")))]
        assert listed(m, q=q) == want, q


def test_the_lists_file(m, orders):
    out, name = order_list.write(m, "xlsx", tab="done")
    ws = load_workbook(out)["Work orders"]
    rows = list(ws.iter_rows(values_only=True))
    assert rows[0][0] == "Id" and rows[0][-1] == "What was done" and name.startswith("Work orders closed ")
    by = {r[0]: r for r in rows[1:]}
    assert by[orders["order"]][-1] == "repair" and by[orders["order"]][2] == "=Seal weeping"
    out, name = order_list.write(m, "csv", kind="hand")
    assert name.endswith(".csv") and len(list(csv.reader(io.StringIO(out.read().decode("utf-8-sig"))))) > 1


def test_the_lists_refusals(m):
    with pytest.raises(Invalid, match="status is open"):
        order_list.rows(m, tab="closed")
    with pytest.raises(Invalid, match="kind is task"):
        order_list.rows(m, kind="other")
    with pytest.raises(Invalid, match="format is xlsx or csv"):
        order_list.write(m, "pdf")
    with pytest.raises(NotFound):
        order_list.rows(m, location_id="nowhere")


# ---- the job --------------------------------------------------------------------------------

@pytest.fixture()
def db():
    return mongomock.MongoClient()["exports_test"]


def made(db, m, fmt="xlsx", within=20.0) -> dict:
    state = export_jobs.start(db, m.s, m.org, "tester", fmt)
    end = time.monotonic() + within
    while state["status"] == "making" and time.monotonic() < end:
        time.sleep(0.02)
        state = export_jobs.current(db, m.org, fmt)
    return state


def content(db, m, fmt="xlsx") -> bytes:
    return b"".join(export_jobs.read(db, export_jobs.ready_file(db, m.org, fmt)))


def test_a_job_makes_a_file_and_keeps_it(db, m, monkeypatch):
    build(m)
    monkeypatch.setattr(export_jobs, "CHUNK", 1000)
    assert export_jobs.current(db, ORG, "xlsx")["status"] == "none"
    state = made(db, m)
    assert state["status"] == "ready" and state["file"]["rows"] > 10
    data = content(db, m)
    assert len(data) == state["file"]["size"] > 5000  # several pieces
    assert load_workbook(io.BytesIO(data)).sheetnames[0] == "Assets"
    assert state["file"]["name"] == f"Maintenance {m.today()}.xlsx"
    # The next takes its place, and the last one's pieces go.
    m.create_position("Another")
    made(db, m)
    files = {c["file"] for c in db.maintenance_export_chunks.find()}
    assert len(files) == 1 and content(db, m) != data
    assert made(db, m, "zip")["status"] == "ready" and content(db, m).startswith(b"PK")
    assert all(d.get("delete_at") for d in db.maintenance_exports.find())
    assert all(d.get("delete_at") for d in db.maintenance_export_chunks.find())


def test_asking_twice_makes_one(db, m, monkeypatch):
    m.create_position("Pump")
    go, runs = threading.Event(), []

    def slow(m_, out, workspace, progress):
        runs.append(workspace)
        progress("Assets", 3, 27)
        go.wait(10)
        out.write(b"done")
        return {"assets": 1}

    monkeypatch.setitem(export_jobs.FORMATS, "xlsx", (slow, "x"))
    first = export_jobs.start(db, m.s, ORG, "a", "xlsx")
    end = time.monotonic() + 10
    while export_jobs.current(db, ORG, "xlsx")["progress"]["of"] == 0 and time.monotonic() < end:
        time.sleep(0.01)
    second = export_jobs.start(db, m.s, ORG, "b", "xlsx")
    assert first["status"] == second["status"] == "making"
    assert second["progress"] == {"table": "Assets", "done": 3, "of": 27}
    go.set()
    while export_jobs.current(db, ORG, "xlsx")["status"] == "making" and time.monotonic() < end:
        time.sleep(0.01)
    assert runs == ["Personal"] and content(db, m) == b"done"


def test_a_failure_is_said_and_leaves_nothing_behind(db, m, monkeypatch):
    build(m)
    before = made(db, m)["file"]

    def broken(m_, out, workspace, progress):
        out.write(b"x" * (export_jobs.CHUNK + 1))
        raise RuntimeError("no such column: secret_detail")

    monkeypatch.setitem(export_jobs.FORMATS, "xlsx", (broken, "x"))
    state = made(db, m)
    assert state["status"] == "failed" and state["error"] == export_jobs.FAILED
    assert state["file"]["made_at"] == before["made_at"]  # the last good one can still be had
    assert len({c["file"] for c in db.maintenance_export_chunks.find()}) == 1


def test_a_deleted_teams_exports_go_with_it(db, m, monkeypatch):
    from backend.services import teams

    db.teams.insert_one({"_id": "t1", "name": "Crew", "owner_uid": "a", "members": []})
    crew = Maintenance(m.s, "team:t1", "tester")
    crew.create_position("Pump")
    m.create_position("Fan")
    assert made(db, crew)["status"] == made(db, crew, "zip")["status"] == made(db, m)["status"] == "ready"
    go, writing = threading.Event(), threading.Event()

    def slow(m_, out, workspace, progress):
        out.write(b"x" * (export_jobs.CHUNK + 1))  # a piece is kept already
        writing.set()
        go.wait(10)
        out.write(b"x" * export_jobs.CHUNK)
        return {"assets": 1}

    monkeypatch.setitem(export_jobs.FORMATS, "xlsx", (slow, "x"))
    running = []
    real = export_jobs.threading.Thread
    monkeypatch.setattr(export_jobs.threading, "Thread", lambda **kw: running.append(real(**kw)) or running[-1])
    export_jobs.start(db, m.s, "team:t1", "a", "xlsx")
    assert writing.wait(10)

    teams.delete_team(db, db.teams.find_one({"_id": "t1"}))
    assert {d["org"] for d in db.maintenance_exports.find()} == {ORG}
    assert {d["org"] for d in db.maintenance_export_chunks.find()} == {ORG}
    go.set()  # the one being made finds its place gone and leaves nothing
    running[0].join(10)
    assert {d["org"] for d in db.maintenance_export_chunks.find()} == {ORG}
    assert load_workbook(io.BytesIO(content(db, m))).sheetnames[0] == "Assets"  # the other workspace's is still there


def test_a_job_that_died_can_be_started_again(db, m, monkeypatch):
    m.create_position("Pump")
    monkeypatch.setattr(export_jobs.threading, "Thread", lambda **kw: type("T", (), {"start": lambda self: None})())
    assert export_jobs.start(db, m.s, ORG, "a", "xlsx")["status"] == "making"
    old = db.maintenance_exports.find_one()["job"]["id"]
    now = export_jobs._now
    monkeypatch.setattr(export_jobs, "_now", lambda: now() + export_jobs.QUIET + timedelta(seconds=5))
    assert export_jobs.current(db, ORG, "xlsx")["error"] == export_jobs.STOPPED
    assert export_jobs.start(db, m.s, ORG, "a", "xlsx")["status"] == "making"
    # The old one waking late does nothing.
    assert export_jobs.run(db, m.s, ORG, "xlsx", old) is False
    job = db.maintenance_exports.find_one()["job"]["id"]
    assert export_jobs.run(db, m.s, ORG, "xlsx", job) is True
    assert export_jobs.current(db, ORG, "xlsx")["status"] == "ready"
    monkeypatch.setattr(export_jobs, "_now", lambda: now() + export_jobs.KEEP + timedelta(hours=1))
    assert export_jobs.current(db, ORG, "xlsx")["file"] is None
    assert export_jobs.ready_file(db, ORG, "xlsx") is None


def test_with_the_queue_it_goes_through_the_queue(db, m, monkeypatch):
    from backend.services import compute_queue

    m.create_position("Pump")
    queued = []
    monkeypatch.setattr(compute_queue, "own_url", lambda path: "https://app.example" + path)
    monkeypatch.setattr(compute_queue, "enqueue_own", lambda *a, **kw: queued.append((a, kw)) or True)
    assert export_jobs.start(db, m.s, ORG, "a", "zip")["status"] == "making"
    [((name, path, payload, _at), kw)] = queued
    assert path == export_jobs.PATH and name.startswith("export-") and kw["deadline_s"] == 1800
    assert export_jobs.run(db, m.s, payload["workspace"], payload["format"], payload["job"])
    assert not export_jobs.run(db, m.s, payload["workspace"], payload["format"], payload["job"])  # sent twice

    def down(*a, **kw):
        raise compute_queue.QueueError("Couldn't reach the queue.")

    monkeypatch.setattr(compute_queue, "enqueue_own", down)
    assert export_jobs.start(db, m.s, ORG, "a", "zip")["status"] == "failed"


# ---- the routes -----------------------------------------------------------------------------

@pytest.fixture()
def api(db, monkeypatch):
    from fastapi.testclient import TestClient

    from backend import config, db as db_module
    from backend.auth import get_current_user
    from backend.main import app

    monkeypatch.setattr(db_module, "_db", db)
    monkeypatch.setattr(db_module, "_simulated", True)
    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", True)
    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    monkeypatch.setattr(config, "COMPUTE_QUEUE", None)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {f"{n}@example.org" for n in ("owner", "viewer", "other")})
    store = GraphStore(":memory:", PROJECTORS)
    monkeypatch.setattr(maintenance_runtime, "_store", store)
    who = {"uid": "owner"}
    for n in ("owner", "viewer", "other", "free"):
        db.users.insert_one({"_id": n, "email": f"{n}@example.org", "email_verified": True,
                             "plan": "free" if n == "free" else "pro"})
    db.teams.insert_one({"_id": "t1", "name": "Crew", "owner_uid": "owner", "invites": [], "members": [
        {"uid": "owner", "email": "owner@example.org", "role": "owner"},
        {"uid": "viewer", "email": "viewer@example.org", "role": "viewer"}]})
    app.dependency_overrides[get_current_user] = lambda: {
        "uid": who["uid"], "email": f"{who['uid']}@example.org", "name": who["uid"], "email_verified": True}
    try:
        yield {"client": TestClient(app), "as": lambda uid: who.update(uid=uid), "store": store, "app": app}
    finally:
        app.dependency_overrides.clear()


TEAM = {"X-Workspace-Id": "t1"}
E_ = "/api/maintenance/export"


def ready(c, fmt="xlsx", **kw) -> dict:
    assert c.post(E_, json={"format": fmt}, **kw).status_code == 202
    end = time.monotonic() + 20
    while time.monotonic() < end:
        state = next(x for x in c.get(E_, **kw).json()["exports"] if x["format"] == fmt)
        if state["status"] != "making":
            return state
        time.sleep(0.02)
    raise AssertionError("still being made")


def test_ask_then_download(api):
    build(Maintenance(api["store"], "owner"))
    c = api["client"]
    assert [x["status"] for x in c.get(E_).json()["exports"]] == ["none", "none"]
    missing = c.get(f"{E_}/xlsx")
    assert missing.status_code == 404 and "Make one first" in missing.json()["detail"]
    state = ready(c)
    file = c.get(f"{E_}/xlsx")
    assert file.status_code == 200 and int(file.headers["content-length"]) == len(file.content) == state["file"]["size"]
    assert state["file"]["name"] in file.headers["content-disposition"]
    assert file.headers["cache-control"] == "no-store"
    assert load_workbook(io.BytesIO(file.content))["Assets"].max_row == 3
    for bad in (c.post(E_, json={"format": "pdf"}), c.get(f"{E_}/pdf")):
        assert bad.status_code == 422 and "xlsx" in bad.json()["detail"]


def test_each_workspace_downloads_its_own(api):
    team = Maintenance(api["store"], "team:t1")
    team.create_position("Crew pump")
    Maintenance(api["store"], "owner").create_position("Own pump")
    c = api["client"]
    # Someone who may only look can take out what they can see.
    api["as"]("viewer")
    ready(c, "zip", headers=TEAM)
    z = zipfile.ZipFile(io.BytesIO(c.get(f"{E_}/zip", headers=TEAM).content))
    assert [p["name"] for p in json.loads(z.read("json/assets.json"))] == ["Crew pump"]
    assert c.get(f"{E_}/zip").status_code == 404  # none of their own
    api["as"]("other")
    assert c.get(E_, headers=TEAM).status_code in (403, 404) or \
        all(x["file"] is None for x in c.get(E_, headers=TEAM).json()["exports"])


def test_a_team_member_with_only_the_tree_does_not_get_the_rest_in_an_export(api, monkeypatch):
    monkeypatch.setattr("backend.config.MAINTENANCE_EMAILS", {"owner@example.org"})
    team, c = Maintenance(api["store"], "team:t1"), api["client"]
    pump = team.create_position("Crew pump")["id"]
    api["as"]("viewer")
    assert ready(c, headers=TEAM)["file"]["rows"] == 1  # the tree is all there is
    team.create_task(pump, "Grease", 1, "months")
    for got in (c.get(E_, headers=TEAM), c.post(E_, json={}, headers=TEAM), c.get(f"{E_}/xlsx", headers=TEAM)):
        assert got.status_code == 404 and "all of its Maintenance" in got.json()["detail"]
    api["as"]("owner")
    assert ready(c, headers=TEAM)["file"]["rows"] == 2


def test_a_free_account_can_take_its_data_out(api):
    api["as"]("free")
    Maintenance(api["store"], "free").create_position("Pump")
    assert ready(api["client"])["file"]["rows"] == 1


def test_signed_out_and_the_queues_route(api, monkeypatch):
    c = api["client"]
    assert c.post(export_jobs.PATH, json={}).status_code == 404  # no queue here
    from backend.services import compute_queue

    monkeypatch.setattr(compute_queue, "own_url", lambda path: "https://app.example" + path)
    for headers in ({}, {"Authorization": "Bearer nonsense"}):
        assert c.post(export_jobs.PATH, json={"workspace": "owner"}, headers=headers).status_code == 401
    api["app"].dependency_overrides.clear()
    for method, path in (("get", E_), ("post", E_), ("get", f"{E_}/xlsx"), ("get", "/api/v1/maintenance/export"),
                         ("get", "/api/maintenance/work-orders/export")):
        assert getattr(c, method)(path).status_code == 401, path


def test_the_order_list_over_http(api):
    m = Maintenance(api["store"], "owner")
    ids = build(m)
    c = api["client"]
    path = "/api/maintenance/work-orders/export"
    r = c.get(path, params={"status": "open", "format": "csv", "q": "grease"})
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert r.status_code == 200 and [x[0] for x in rows[1:]] == [ids["open"]]
    assert "attachment" in r.headers["content-disposition"]
    # The other open one: the inspection its reading past the alarm limit opened.
    assert load_workbook(io.BytesIO(c.get(path).content))["Work orders"].max_row == 3
    assert c.get(path, params={"status": "nope"}).status_code == 422
    assert c.get(path, params={"location_id": "nowhere"}).status_code == 404
    assert c.get("/api/maintenance/work-orders/export-me").status_code == 404


# ---- the API --------------------------------------------------------------------------------

V1 = "/api/v1/maintenance/export"


@pytest.mark.usefixtures("mcp_on")
def test_one_api_call_gives_the_file(maint):  # noqa: F811 - the fixture
    maint.post("/api/v1/maintenance/positions.create", {"name": "Pump A"})
    c = maint.client
    r = c.get(V1, headers=_auth(maint.read_only))
    assert r.status_code == 200 and load_workbook(io.BytesIO(r.content))["Assets"]["B2"].value == "Pump A"
    # Within a quarter of an hour it's the same file; each format is its own.
    maint.post("/api/v1/maintenance/positions.create", {"name": "Pump B"})
    assert c.get(V1, params={"format": "xlsx"}, headers=_auth(maint.token[A])).content == r.content
    z = zipfile.ZipFile(io.BytesIO(c.get(V1, params={"format": "zip"}, headers=_auth(maint.token[A])).content))
    assert [p["name"] for p in json.loads(z.read("json/assets.json"))] == ["Pump A", "Pump B"]
    assert c.get(V1, params={"format": "csv"}, headers=_auth(maint.token[A])).status_code == 422
    assert c.get(V1, headers=_auth(maint.ingest_only)).status_code == 403
    assert c.get(V1, headers=_auth(maint.token[B])).status_code == 404  # no use of Maintenance
    spec = c.get("/api/v1/openapi.json", headers=_auth(maint.token[A])).json()
    assert "202" in spec["paths"][V1]["get"]["responses"]
    assert V1 not in c.get("/api/v1/openapi.json", headers=_auth(maint.token[B])).json()["paths"]


@pytest.mark.usefixtures("mcp_on")
def test_the_api_says_to_ask_again_while_its_made(maint, monkeypatch):  # noqa: F811 - the fixture
    from backend.routers import maintenance_exports

    monkeypatch.setattr(maintenance_exports, "WAIT_S", 0.3)
    go = threading.Event()

    def slow(m_, out, workspace, progress):
        go.wait(20)
        out.write(b"done")
        return {}

    monkeypatch.setitem(export_jobs.FORMATS, "xlsx", (slow, "x/y"))
    r = maint.client.get(V1, headers=_auth(maint.token[A]))
    assert r.status_code == 202 and r.headers["retry-after"] == "10" and r.json()["status"] == "making"
    go.set()
    monkeypatch.setattr(maintenance_exports, "WAIT_S", 20.0)
    assert maint.client.get(V1, headers=_auth(maint.token[A])).content == b"done"
