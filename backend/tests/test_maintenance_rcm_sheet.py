"""An FMEA / RCM worksheet (Excel or CSV) added to a position's RCM
(backend/maintenance/rcm_sheet.py): read and mapped by backend/services/rcm_import.py,
written only through the service's methods, only ever adding, checked
first and all or nothing; over REST (preview and import) and MCP (change import_excel target=rcm position_id). Invented worksheets only."""

from backend.maintenance import runtime as maintenance_runtime
import io

import mongomock
import pytest

from backend.maintenance import photos, rcm_sheet
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance, NotFound
from backend.maintenance.store import GraphStore
from backend.services import excel, rcm_import

ORG = "user-r"

HEADER = ["Function", "Performance standard", "Functional failure", "Failure mode", "Effect", "Consequence",
          "Task type", "Proposed task", "Interval", "Unit", "Severity"]
ROWS = [
    ["Move grain from the pit to the silo", "At least 40 t/h", "Moves no grain", "Belt torn", "Line stops",
     "Operational", "On-condition", "Walk the belt and look for damage", 1, "weeks", 7],
    [None, None, None, "Head pulley bearing seizes", "Line stops, belt may burn", "Safety", "Fixed interval",
     "Replace head pulley bearings", 12, "months", 9],
    [None, None, "Moves less than 40 t/h", "Belt slips on the drive drum", "Slower filling", "Non-operational",
     "Run to failure", "Re-tension when it slips", None, None, 3],
    ["Stop the belt when someone pulls the lanyard", None, "Doesn't stop the belt", "Pull-wire switch stuck",
     "Belt keeps running", "Hidden", "Failure finding", "Test the pull-wire switch", 3, "months", 10],
    [None, None, None, None, None, None, None, None, None, None, None],
    [None, None, None, None, "an effect with no failure mode", None, None, None, None, None, None],
]
MAPPING = {"function": "Function", "standard": "Performance standard", "failure": "Functional failure",
           "mode": "Failure mode", "effects": "Effect", "consequence": "Consequence", "outcome": "Task type",
           "task": "Proposed task", "interval": "Interval", "interval_unit": "Unit"}
OPTIONS = {"mapping": MAPPING, "outcome_map": {"Run to failure": "rtf:uneconomic"}, "extra_columns": ["Severity"]}


def _xlsx(header=HEADER, rows=ROWS) -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "FMEA"
    ws.append(["Conveyor C-2 FMEA (invented example)"])
    ws.append(header)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _csv(header=HEADER, rows=ROWS) -> bytes:
    import csv

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    for r in rows:
        w.writerow(["" if v is None else v for v in r])
    return buf.getvalue().encode()


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


def _table(data=None, filename="conveyor.xlsx"):
    return rcm_sheet.read_table(data if data is not None else _xlsx(), filename, None, 2 if filename.endswith("x") else None)


def _rebuilds_the_same(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _rcm(m, pid):
    return m.rcm_worksheet(pid, "this")["positions"][0]


# ---- reading and mapping: the study import's parser ---------------------------------------

def test_the_study_parser_says_each_modes_row_only_when_asked():
    table = _table()
    plain = rcm_import.build_tree(table.header, table.rows, OPTIONS, table.row_numbers)
    rows = rcm_import.build_tree(table.header, table.rows, OPTIONS, table.row_numbers, keep_rows=True)
    modes = [mo for f in plain["functions"] for x in f["failures"] for mo in x["modes"]]
    assert all("row" not in mo and "_row" not in mo for mo in modes)  # the study import is as it was
    assert [mo["row"] for f in rows["functions"] for x in f["failures"] for mo in x["modes"]] == [3, 4, 5, 6]


def test_csv_reads_as_the_same_table_as_the_sheet():
    sheet, text = _table(), _table(_csv(), "conveyor.csv")
    assert text.header == sheet.header and len(text.rows) == len(sheet.rows) == 5
    assert text.rows[0][3] == "Belt torn" and text.rows[0][8] == "1" and text.row_numbers[0] == 2
    with pytest.raises(excel.ExcelError, match="no data"):
        excel.read_csv(b"Failure mode\n\n", "x.csv")
    dup = excel.read_csv(b"Mode,Mode,\nA,B,C\n", "x.csv")
    assert dup.header == ["Mode", "Mode (2)", "col 3"]


# ---- what it adds, and how it groups --------------------------------------------------------

def test_rows_group_into_functions_failures_and_modes_with_decisions_and_tasks(m):
    pid = m.create_position("Conveyor C-2")["id"]
    out = rcm_sheet.run(m, pid, _table(), OPTIONS, dry_run=False)
    assert out["ok"] and not out["dry_run"] and out["errors"] == []
    want = {"functions": 2, "failures": 3, "modes": 4, "decisions": 4, "tasks": 3, "functions_existing": 0,
            "modes_existing": 0, "skipped_rows": 1, "rows": 5, "errors": 0}
    assert {k: out["counts"][k] for k in want} == want
    p = _rcm(m, pid)
    [move, stop] = p["functions"]
    assert move["text"] == "Move grain from the pit to the silo" and move["standard"] == "At least 40 t/h"
    assert [f["text"] for f in move["failures"]] == ["Moves no grain", "Moves less than 40 t/h"]
    torn, bearing = move["failures"][0]["modes"]
    assert torn["text"] == "Belt torn" and torn["effects"] == "Line stops" and torn["consequence"] == "operational"
    assert torn["notes"] == "Severity 7"
    assert torn["decision"]["outcome"] == "on_condition" and torn["decision"]["interval"] == 1
    assert torn["decision"]["interval_unit"] == "weeks"
    assert bearing["decision"]["outcome"] == "fixed_interval" and bearing["consequence"] == "safety"
    slip = move["failures"][1]["modes"][0]
    assert slip["decision"]["outcome"] == "rtf" and slip["decision"]["rtf_basis"] == "uneconomic"
    assert slip["decision"].get("task_id") is None
    switch = stop["failures"][0]["modes"][0]
    assert switch["hidden"] is True and switch["decision"]["outcome"] == "failure_finding"
    tasks = m._tasks_on(pid)
    assert sorted(t["name"] for t in tasks) == ["Replace head pulley bearings", "Test the pull-wire switch",
                                               "Walk the belt and look for damage"]
    assert {t["unit"] for t in tasks} == {"weeks", "months"}
    assert any("row 8" in w for w in out["warnings"])  # the row with an effect but no failure mode
    _rebuilds_the_same(m)


def test_importing_the_same_sheet_again_adds_nothing(m):
    pid = m.create_position("Conveyor C-2")["id"]
    rcm_sheet.run(m, pid, _table(), OPTIONS, dry_run=False)
    events = m.s.event_count(ORG)
    again = rcm_sheet.run(m, pid, _table(_csv(), "same.csv"), OPTIONS, dry_run=False)
    assert again["ok"] and m.s.event_count(ORG) == events
    c = again["counts"]
    assert (c["functions"], c["failures"], c["modes"], c["tasks"]) == (0, 0, 0, 0)
    assert (c["functions_existing"], c["failures_existing"], c["modes_existing"]) == (2, 3, 4)
    assert "4 failure modes are on Conveyor C-2 already" in again["warnings"][-1]


def test_it_only_adds_reusing_what_matches_and_changing_nothing(m):
    pid = m.create_position("Conveyor C-2")["id"]
    fn = m.add_function(pid, "move grain from the PIT to the silo", "At least 30 t/h")  # case and spacing aside
    ff = m.add_functional_failure(fn["id"], "Moves no grain")
    torn = m.add_failure_mode(pid, "Belt torn", functional_failure_id=ff["id"])
    m.decide_failure_mode(torn["id"], "safety", {"outcome": "redesign", "notes": "Our own decision"})
    loose = m.add_failure_mode(pid, "Pull-wire switch stuck")  # on the position, under no functional failure
    out = rcm_sheet.run(m, pid, _table(), OPTIONS, dry_run=False)
    assert out["counts"]["functions"] == 1 and out["counts"]["functions_existing"] == 1  # "Stop the belt…" is new
    assert out["counts"]["failures"] == 2 and out["counts"]["failures_existing"] == 1
    assert out["counts"]["modes"] == 2 and out["counts"]["modes_existing"] == 2
    assert any("went beside it, in its list of performance standards" in w for w in out["warnings"])
    p = _rcm(m, pid)
    move = p["functions"][0]
    # Its own standard stays, first; the sheet's joins the list beside it.
    assert move["id"] == fn["id"] and move["standard"] == "At least 30 t/h; At least 40 t/h"
    assert [st["text"] for st in move["standards"]] == ["At least 30 t/h", "At least 40 t/h"]
    assert [x["text"] for x in move["failures"][0]["modes"]] == ["Belt torn", "Head pulley bearing seizes"]
    kept = move["failures"][0]["modes"][0]
    assert kept["consequence"] == "safety" and kept["decision"]["outcome"] == "redesign"
    # The one that was under nothing goes under the failure its row names: the same mode, not a second one.
    stop = p["functions"][1]
    assert stop["failures"][0]["text"] == "Doesn't stop the belt" and p["unassigned"] == []
    assert [mo["id"] for mo in stop["failures"][0]["modes"]] == [loose["id"]] and out["counts"]["modes_placed"] == 1
    assert any("is under nothing yet, so it goes where the sheet puts it (row 6)" in w for w in out["warnings"])
    # With nothing decided on it, it takes the sheet's decision; a decided one (the belt) keeps its own.
    assert out["counts"]["modes_decided"] == 1 and stop["failures"][0]["modes"][0]["decision"]["outcome"] == "failure_finding"
    assert any("has no decision, so it takes the sheet's (row 6)" in w for w in out["warnings"])
    _rebuilds_the_same(m)


def test_the_preview_writes_nothing_and_says_what_the_import_does(m):
    pid = m.create_position("Conveyor C-2")["id"]
    events = m.s.event_count(ORG)
    preview = rcm_sheet.run(m, pid, _table(), OPTIONS, dry_run=True)
    assert preview["dry_run"] and m.s.event_count(ORG) == events and _rcm(m, pid)["functions"] == []
    done = rcm_sheet.run(m, pid, _table(), OPTIONS, dry_run=False)
    assert {k: v for k, v in preview.items() if k != "dry_run"} == {k: v for k, v in done.items() if k != "dry_run"}
    assert preview["functions"][0] == {"text": "Move grain from the pit to the silo", "new": True, "modes": 0, "failures": [
        {"text": "Moves no grain", "new": True, "modes": 2}, {"text": "Moves less than 40 t/h", "new": True, "modes": 1}]}
    assert preview["values"]["consequence"][0] == {"value": "Operational", "count": 1, "guess": "operational"}


# ---- limits, errors and warnings -------------------------------------------------------------

def test_a_row_in_error_stops_the_whole_import(m):
    pid = m.create_position("Conveyor C-2")["id"]
    rows = [list(r) for r in ROWS]
    rows[1][8], rows[1][9] = 200, "years"
    out = rcm_sheet.run(m, pid, _table(_xlsx(rows=rows)), OPTIONS, dry_run=False)
    assert not out["ok"] and out["dry_run"]
    assert out["errors"] == ["Row 4: The interval is at most 100 years. Change it in the sheet and try again."]
    assert _rcm(m, pid)["functions"] == [] and m._tasks_on(pid) == []


def test_long_text_repeats_and_missing_units_are_warned_about(m):
    pid = m.create_position("Conveyor C-2")["id"]
    long_mode = "Belt torn " + "by a sharp rock falling from the feed chute " * 6
    rows = [list(r) for r in ROWS[:4]]
    rows[0][3] = long_mode
    rows[0][9] = None
    rows.append([None, None, None, "Head pulley bearing seizes", None, None, None, None, None, None, None])
    out = rcm_sheet.run(m, pid, _table(_xlsx(rows=rows)), OPTIONS, dry_run=False)
    assert out["ok"] and out["counts"]["modes"] == 4
    text = " ".join(out["warnings"])
    assert "1 failure mode is over 200 characters" in text and "(row 3)" in text
    assert "1 row repeats a failure mode from earlier in the sheet; only the first is added (row 7)" in text
    assert "1 interval has no unit, so its task is in days (row 3)" in text
    torn = _rcm(m, pid)["functions"][0]["failures"][0]["modes"][0]
    assert len(torn["text"]) <= 200 and torn["text"].endswith("…")
    assert torn["notes"].startswith("Failure mode in full: " + long_mode.strip())
    assert torn["decision"]["interval_unit"] == "days"


def test_sheets_too_big_or_unmapped_are_refused(m, monkeypatch):
    pid = m.create_position("Conveyor C-2")["id"]
    monkeypatch.setattr(rcm_sheet, "MAX_MODES", 3)
    with pytest.raises(Invalid, match="would add 4 failure modes; one import adds at most 3"):
        rcm_sheet.run(m, pid, _table(), OPTIONS)
    monkeypatch.setattr(rcm_sheet, "MAX_ROWS", 3)
    with pytest.raises(excel.ExcelError, match="more than 3 rows"):
        _table()
    with pytest.raises(Invalid, match="Map a column to Failure mode"):
        rcm_sheet.run(m, pid, excel.read_csv(_csv(), "x.csv"), {"mapping": {"function": "Function"}})
    with pytest.raises(Invalid, match="no column “Mode”"):
        rcm_sheet.run(m, pid, excel.read_csv(_csv(), "x.csv"), {"mapping": {"mode": "Mode"}})


def test_only_a_live_position_in_this_workspace(m):
    with pytest.raises(NotFound):
        rcm_sheet.run(m, "nope", _table(), OPTIONS)
    other = Maintenance(m.s, "someone-else", "them")
    theirs = other.create_position("Their conveyor")["id"]
    with pytest.raises(NotFound):
        rcm_sheet.run(m, theirs, _table(), OPTIONS)
    pid = m.create_position("Old conveyor")["id"]
    m.retire_position(pid)
    with pytest.raises(Invalid, match="has been retired"):
        rcm_sheet.run(m, pid, _table(), OPTIONS)


def test_the_guessed_mapping_imports_a_typical_sheet(m):
    """The guess maps the Severity column to the FMEA score (nothing is left for
    the notes); the explicit OPTIONS above leave it unmapped and tick it as an
    extra column, so it goes to the notes as "Severity 7" instead."""
    pid = m.create_position("Conveyor C-2")["id"]
    table = _table()
    opts = rcm_sheet.default_options(table)
    assert opts["mapping"]["mode"] == "Failure mode" and opts["mapping"]["severity"] == "Severity"
    assert opts["extra_columns"] == []
    out = rcm_sheet.run(m, pid, table, opts, dry_run=False)
    assert out["ok"] and out["counts"]["modes"] == 4 and out["counts"]["scored"] == 4
    torn = _rcm(m, pid)["functions"][0]["failures"][0]["modes"][0]
    assert torn["severity"] == 7 and torn["notes"] == "" and torn["rpn"] is None  # no occurrence or detection yet


# ---- REST ---------------------------------------------------------------------------------------

UID, OTHER = "user-r", "user-s"


@pytest.fixture()
def api(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app
    from backend.routers import maintenance as router

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", True)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {"r@example.org", "s@example.org"})
    test_db = mongomock.MongoClient()["maint_rcm_sheet"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    monkeypatch.setattr(maintenance_runtime, "_store", GraphStore(":memory:", PROJECTORS))
    monkeypatch.setattr(maintenance_runtime, "_photo_store", photos.FilePhotoStore(str(tmp_path)))
    users = {UID: {"uid": UID, "email": "r@example.org", "name": "R", "email_verified": True},
             OTHER: {"uid": OTHER, "email": "s@example.org", "name": "S", "email_verified": True},
             "user-t": {"uid": "user-t", "email": "t@example.org", "name": "T", "email_verified": True}}
    for u in users.values():
        test_db.users.insert_one({"_id": u["uid"], **{k: v for k, v in u.items() if k != "uid"}})
    who = {"uid": UID}
    app.dependency_overrides[get_current_user] = lambda: users[who["uid"]]
    try:
        yield {"client": TestClient(app), "who": who, "app": app, "router": router}
    finally:
        app.dependency_overrides.clear()


def _post(client, pid, path="rcm/import", data=None, filename="c2.xlsx", options=OPTIONS, **form):
    import json

    body = {"header_row": "2" if filename.endswith("x") else "", **form}
    if options is not None:
        body["options"] = json.dumps(options)
    return client.post(f"/api/maintenance/positions/{pid}/{path}",
                       files={"file": (filename, data if data is not None else _xlsx())}, data=body)


def test_rest_preview_then_import_and_again(api):
    c = api["client"]
    pid = c.post("/api/maintenance/positions", json={"name": "Conveyor C-2"}).json()["id"]
    preview = _post(c, pid, "rcm/import/preview")
    assert preview.status_code == 200, preview.text
    assert preview.json()["dry_run"] and preview.json()["counts"]["modes"] == 4
    assert c.get(f"/api/maintenance/positions/{pid}/rcm?scope=this").json()["positions"][0]["functions"] == []
    done = _post(c, pid)
    assert done.status_code == 200 and not done.json()["dry_run"] and done.json()["counts"]["tasks"] == 3
    rcm = c.get(f"/api/maintenance/positions/{pid}/rcm?scope=this").json()["positions"][0]
    assert len(rcm["functions"]) == 2 and rcm["functions"][0]["failures"][0]["modes"][0]["text"] == "Belt torn"
    again = _post(c, pid, data=_csv(), filename="c2.csv")  # the same rows as CSV
    assert again.status_code == 200 and again.json()["counts"]["modes"] == 0
    assert again.json()["counts"]["modes_existing"] == 4
    guessed = _post(c, pid, "rcm/import/preview", options=None)  # no options: the guessed mapping
    assert guessed.status_code == 200 and guessed.json()["counts"]["modes_existing"] == 4


def test_rest_refusals_are_plain(api):
    c = api["client"]
    pid = c.post("/api/maintenance/positions", json={"name": "Conveyor C-2"}).json()["id"]
    r = c.post(f"/api/maintenance/positions/{pid}/rcm/import", files={"file": ("c2.xlsx", _xlsx())},
               data={"options": "{nope"})
    assert r.status_code == 422 and r.json()["detail"] == "The import options aren't valid JSON."
    r = _post(c, pid, data=b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 64, filename="old.xls")
    assert r.status_code == 422 and "xlsx" in r.json()["detail"].lower()
    r = _post(c, pid, options={"mapping": {"function": "Function"}})
    assert r.status_code == 422 and "Failure mode" in r.json()["detail"]
    assert _post(c, "nope").status_code == 404
    rows = [list(x) for x in ROWS]
    rows[0][8], rows[0][9] = "every 300 years", None  # the unit from the text
    r = _post(c, pid, data=_xlsx(rows=rows))
    assert r.status_code == 200 and not r.json()["ok"] and r.json()["dry_run"]
    assert r.json()["errors"][0].startswith("Row 3: The interval is at most 100 years.")


def test_rest_is_scoped_to_the_workspace_and_its_writers(api):
    from backend.services.access import AccessCtx, get_access

    c, who, app = api["client"], api["who"], api["app"]
    pid = c.post("/api/maintenance/positions", json={"name": "Conveyor C-2"}).json()["id"]
    who["uid"] = OTHER  # another workspace: no such position there
    assert _post(c, pid, "rcm/import/preview").status_code == 404
    assert _post(c, pid).status_code == 404
    who["uid"] = "user-t"  # Maintenance isn't on for them
    assert _post(c, pid, "rcm/import/preview").status_code == 404
    who["uid"] = UID

    def view_only():
        return AccessCtx(user={"uid": UID, "email": "r@example.org", "email_verified": True}, uid=UID,
                         workspace="t1", write_owner="team:t1", read_owners=[UID, "team:t1"],
                         list_owners=["team:t1"], member_view_only=True)
    app.dependency_overrides[get_access] = view_only
    try:
        assert _post(c, pid).status_code == 402
    finally:
        app.dependency_overrides.pop(get_access)


def test_the_column_mapper_reads_csv_too(api):
    r = api["client"].post("/api/excel/table", files={"file": ("c2.csv", _csv())}, data={"target": "rcm"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["columns"] == HEADER and body["guess"]["mode"] == "Failure mode"
    assert body["guess"]["severity"] == "Severity" and body["extra_columns"] == [] and body["n_rows"] == 5
    # The mapper's field list carries the FME(C)A columns with their labels and help.
    fields = {f["id"]: f for f in body["fields"]}
    assert fields["severity"]["label"] == "Severity" and "1" in fields["severity"]["help"]
    assert {"cause", "effect_local", "effect_next", "detection_method", "occurrence", "detection", "rpn", "action",
            "action_owner", "action_due", "severity_class"} <= set(fields)


def test_the_column_mapper_shows_a_cell_as_the_import_will_read_it(api):
    sheet = {"file": ("c2.csv", b"Function,Failure mode\n'+24 V supply,'A' seal\n")}
    shown = lambda **data: api["client"].post("/api/excel/table", files=sheet, data=data).json()["rows"]  # noqa: E731
    assert shown(target="rcm") == [["+24 V supply", "'A' seal"]]
    assert shown() == [["'+24 V supply", "'A' seal"]]  # any other sheet: as it's written


def test_the_routes_take_a_workbooks_size():
    from backend import http_limits

    assert http_limits.body_limit("/api/maintenance/positions/abc/rcm/import") > 20 * 1024 * 1024
    assert http_limits.body_limit("/api/maintenance/positions/abc/rcm/import/preview") > 20 * 1024 * 1024
    assert http_limits.body_limit("/api/maintenance/positions/abc/rcm/importx") < 20 * 1024 * 1024


def test_usage_names_the_import():
    from backend.services import usage

    assert usage.app_feature("POST", "/api/maintenance/positions/p1/rcm/import") == "rcm_import"
    assert usage.app_feature("POST", "/api/maintenance/positions/p1/rcm/import/preview") == "rcm_import_preview"


# ---- MCP: change import_excel target=rcm position_id ------------------------------------------

@pytest.fixture()
def mcp(monkeypatch, mcp_on):
    from backend import config
    from backend.tests import test_mcp_uploads as up

    env = up.env.__wrapped__(monkeypatch)
    env.db.users.update_many({}, {"$set": {"email_verified": True}})  # Maintenance needs a verified address
    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", True)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {f"{up.A}@example.org"})
    store = GraphStore(":memory:", PROJECTORS)
    monkeypatch.setattr(maintenance_runtime, "_store", store)
    env.store, env.up = store, up
    return env


def test_mcp_adds_a_worksheet_to_a_position_once(mcp):
    from backend.tests.test_mcp import _err, _ok

    up = mcp.up
    m = Maintenance(mcp.store, up.A, up.A)
    pid = m.create_position("Conveyor C-2")["id"]
    link, _ = up._upload(mcp, _xlsx(), "c2.xlsx", purpose="excel")
    out = _ok(up._call(mcp.token[up.A], "change", {"action": "import_excel", "upload_id": link["upload_id"],
                                                     "target": "rcm", "position_id": pid, "header_row": 2}))
    assert out["ok"] and out["written"] and out["position_id"] == pid
    assert out["counts"]["modes"] == 4 and out["counts"]["tasks"] == 3
    assert out["mapping"]["mode"] == "Failure mode" and out["mapping"]["severity"] == "Severity"
    assert out["extra_columns"] == []
    assert out["url"].endswith(f"/asset-register/explorer?arrange=positions&tab=rcm&sel={pid}")
    assert up._no_uploads_left(mcp.db)
    assert len(m.rcm_worksheet(pid, "this")["positions"][0]["functions"]) == 2

    # The same rows again, as CSV: nothing more.
    link2, _ = up._upload(mcp, _csv(), "c2.csv", purpose="excel")
    again = _ok(up._call(mcp.token[up.A], "change", {"action": "import_excel", "upload_id": link2["upload_id"],
                                                       "target": "rcm", "position_id": pid}))
    assert again["counts"]["modes"] == 0 and again["counts"]["modes_existing"] == 4

    # A row in error: nothing written, the upload kept to try again.
    fresh = m.create_position("Conveyor C-3")["id"]
    rows = [list(r) for r in ROWS]
    rows[0][8], rows[0][9] = 101, "years"
    link3, _ = up._upload(mcp, _xlsx(rows=rows), "bad.xlsx", purpose="excel")
    bad = _ok(up._call(mcp.token[up.A], "change", {"action": "import_excel", "upload_id": link3["upload_id"],
                                                     "target": "rcm", "position_id": fresh, "header_row": 2}))
    assert not bad["ok"] and not bad["written"] and "Nothing was added" in bad["note"]
    assert bad["errors"] == ["Row 3: The interval is at most 100 years. Change it in the sheet and try again."]
    assert mcp.db.uploads.count_documents({"_id": link3["upload_id"]}) == 1
    assert m.rcm_worksheet(fresh, "this")["positions"][0]["functions"] == []

    # Arguments that don't go together, a position that isn't there, someone without Maintenance.
    msg = _err(up._call(mcp.token[up.A], "change", {"action": "import_excel", "upload_id": link3["upload_id"],
                                                      "target": "dataset", "position_id": pid}))
    assert "position_id applies to target rcm" in msg
    msg = _err(up._call(mcp.token[up.A], "change", {"action": "import_excel", "upload_id": link3["upload_id"],
                                                      "target": "rcm", "position_id": "nope"}))
    assert "Position not found" in msg
    link4, _ = up._upload(mcp, _xlsx(), "c2.xlsx", purpose="excel", uid=up.B)
    msg = _err(up._call(mcp.token[up.B], "change", {"action": "import_excel", "upload_id": link4["upload_id"],
                                                      "target": "rcm", "position_id": pid}))
    assert "positions aren't available" in msg


def test_mcp_previews_a_worksheet_and_maps_unknown_words_before_writing(mcp):
    """dry_run true: what it would add, nothing written, the upload kept; the
    maps alone (no column mapping) keep the mapping guessed from the header."""
    from backend.tests.test_mcp import _err, _ok

    up = mcp.up
    m = Maintenance(mcp.store, up.A, up.A)
    pid = m.create_position("Conveyor C-4")["id"]
    rows = [list(r) for r in ROWS]
    rows[2][6] = "Breakdown OK"  # a decision word it can't place
    link, _ = up._upload(mcp, _csv(rows=rows), "c4.csv", purpose="excel")
    call = {"action": "import_excel", "upload_id": link["upload_id"], "target": "rcm", "position_id": pid}
    preview = _ok(up._call(mcp.token[up.A], "change", {**call, "dry_run": True}))
    assert preview["ok"] and not preview["written"] and "A preview" in preview["note"]
    assert preview["counts"]["modes"] == 4 and preview["functions"][0]["new"]
    assert preview["unmapped_values"]["outcome"][0]["value"] == "Breakdown OK"
    assert "rtf:random" in preview["unmapped_note"] and "preview again" in preview["unmapped_note"]
    assert mcp.db.uploads.count_documents({"_id": link["upload_id"]}) == 1
    assert m.rcm_worksheet(pid, "this")["positions"][0]["functions"] == []

    mapped = _ok(up._call(mcp.token[up.A], "change", {**call, "dry_run": True,
                                                        "mapping": {"outcome_map": {"Breakdown OK": "rtf:random"}}}))
    assert mapped["mapping"]["mode"] == "Failure mode" and "unmapped_values" not in mapped
    assert "dry_run applies to target rcm" in _err(up._call(mcp.token[up.A], "change", {
        "action": "import_excel", "upload_id": link["upload_id"], "target": "dataset", "dry_run": True}))
    out = _ok(up._call(mcp.token[up.A], "change", {**call, "dry_run": False,
                                                     "mapping": {"outcome_map": {"Breakdown OK": "rtf:random"}}}))
    assert out["written"] and out["counts"]["decisions"] == 4
    slipping = next(mode for fn in m.rcm_worksheet(pid, "this")["positions"][0]["functions"]
                    for ff in fn["failures"] for mode in ff["modes"] if mode["text"] == "Belt slips on the drive drum")
    assert slipping["decision"]["outcome"] == "rtf" and slipping["decision"]["rtf_basis"] == "random"


def test_mcp_says_how_to_finish_values_it_left_unset_after_writing(mcp):
    from backend.tests.test_mcp import _ok

    up = mcp.up
    m = Maintenance(mcp.store, up.A, up.A)
    pid = m.create_position("Conveyor C-5")["id"]
    rows = [list(r) for r in ROWS]
    rows[2][6] = "Breakdown OK"
    link, _ = up._upload(mcp, _csv(rows=rows), "c5.csv", purpose="excel")
    out = _ok(up._call(mcp.token[up.A], "change", {"action": "import_excel", "upload_id": link["upload_id"],
                                                     "target": "rcm", "position_id": pid}))
    assert out["written"] and "importing again won't change them" in out["unmapped_note"]
    assert "maintenance failure_modes.decide" in out["unmapped_note"]


def test_the_tabs_csv_export_imports_again_adding_nothing(m):
    """The RCM tab's Export CSV (frontend/src/rcmImport.js) names its columns as
    the import reads them: a mode under no functional failure comes first with
    blank function cells, and a function with no failures has a row of its own."""
    pid = m.create_position("Conveyor C-2")["id"]
    rcm_sheet.run(m, pid, _table(), OPTIONS, dry_run=False)
    m.add_failure_mode(pid, "Motor hums")
    m.add_function(pid, "Keep the dust down")
    events = m.s.event_count(ORG)
    exported = (
        "Position,Function,Performance standard,Functional failure,Failure mode,Effects,Consequence,Decision,"
        "Run-to-failure basis,Task,Interval,Interval unit,Evidence check,Notes\n"
        "Conveyor C-2,,,,Motor hums,,,,,,,,,\n"
        "Conveyor C-2,Move grain from the pit to the silo,At least 40 t/h,Moves no grain,Belt torn,Line stops,"
        "Operational,On-condition,,Walk the belt and look for damage,1,weeks,,Severity 7\n"
        "Conveyor C-2,Keep the dust down,,,,,,,,,,,,\n")
    table = excel.read_csv(exported.encode(), "Conveyor C-2 RCM.csv")
    opts = rcm_sheet.default_options(table)
    assert set(opts["mapping"]) >= {"function", "standard", "failure", "mode", "effects", "consequence", "outcome",
                                    "task", "interval", "interval_unit", "notes"}
    out = rcm_sheet.run(m, pid, table, opts, dry_run=False)
    assert out["ok"] and m.s.event_count(ORG) == events
    assert (out["counts"]["functions"], out["counts"]["failures"], out["counts"]["modes"]) == (0, 0, 0)


# ---- the working behind a performance standard ---------------------------------------------

WORKING = "## Demand\n\n150 g ÷ 35,000 L = 4.3 ppm/day\n\n- 0.1 ppm per swim"
BASIS_HEADER = ["Function", "Performance standard", "Standard working", "Functional failure", "Failure mode"]


def _basis_csv(rows) -> bytes:
    import csv

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(BASIS_HEADER)
    w.writerows(rows)
    return buf.getvalue().encode()


def test_a_standard_working_column_is_mapped_and_carried_down_a_function(m):
    pid = m.create_position("Pool")["id"]
    table = excel.read_csv(_basis_csv([
        ["Keep the water safe", "1-3 ppm chlorine", WORKING, "Too little chlorine", "Dosing pump fails"],
        ["", "", "", "", "Chlorinator trips"],
        ["Keep the water clear", "", "", "Cloudy", "Filter blocked"],
    ]), "pool.csv")
    opts = rcm_sheet.default_options(table)
    assert opts["mapping"]["standard_basis"] == "Standard working"
    assert opts["mapping"]["standard"] == "Performance standard"
    out = rcm_sheet.run(m, pid, table, opts, dry_run=False)
    assert out["ok"], out["errors"]
    safe, clear = _rcm(m, pid)["functions"]
    assert safe["standard_basis"] == WORKING and safe["standard"] == "1-3 ppm chlorine"
    assert not clear["has_basis"] and clear["standard_basis"] == ""
    _rebuilds_the_same(m)


def test_a_working_over_the_cap_is_a_row_error_and_nothing_is_written(m):
    pid = m.create_position("Pool")["id"]
    table = excel.read_csv(_basis_csv([["Keep the water safe", "", "x" * 20_001, "Too little", "Pump fails"]]), "p.csv")
    out = rcm_sheet.run(m, pid, table, rcm_sheet.default_options(table), dry_run=False)
    assert not out["ok"] and "20,000" in out["errors"][0] and "PDF" in out["errors"][0]
    assert _rcm(m, pid)["functions"] == []


def test_a_different_working_on_an_existing_function_is_left_as_it_is(m):
    pid = m.create_position("Pool")["id"]
    fn = m.add_function(pid, "Keep the water safe", "1-3 ppm", standard_basis="Our own sums")
    table = excel.read_csv(_basis_csv([["Keep the water safe", "1-3 ppm", WORKING, "Too little", "Pump fails"]]), "p.csv")
    out = rcm_sheet.run(m, pid, table, rcm_sheet.default_options(table), dry_run=False)
    assert out["ok"] and any("working" in w for w in out["warnings"])
    [safe] = _rcm(m, pid)["functions"]
    assert safe["id"] == fn["id"] and safe["standard_basis"] == "Our own sums"


# ---- "Caused by (below)": links between functional failures -------------------------------

def _pool(m):
    """Pool > Pump (a failure "No flow") and Pool > Plant room > Cell (a failure "No output")."""
    pool = m.create_position("Pool")["id"]
    pump = m.create_position("Pump", parent_id=pool)["id"]
    room = m.create_position("Plant room", parent_id=pool)["id"]
    cell = m.create_position("Cell", parent_id=room, tag="CELL-1")["id"]
    for pos, fn, ff in ((pump, "Move water", "No flow"), (cell, "Make chlorine", "No output")):
        fid = m.add_function(pos, fn)["id"]
        m.add_functional_failure(fid, ff)
    return pool, pump, cell


def _links_csv(rows):
    head = "Function,Functional failure,Caused by (below),Failure mode\n"
    return excel.read_csv((head + "\n".join(rows) + "\n").encode(), "links.csv")


def test_the_caused_by_column_is_guessed_and_links_a_failure_with_no_modes_of_its_own(m):
    pool, pump, cell = _pool(m)
    table = _links_csv(['Keep the water clear,Water is dull,"Pump › No flow; CELL-1 › No output",'])
    opts = rcm_sheet.default_options(table)
    assert opts["mapping"]["causes"] == "Caused by (below)"
    dry = rcm_sheet.run(m, pool, table, opts, dry_run=True)
    assert dry["ok"] and dry["counts"]["links"] == 2 and dry["counts"]["modes"] == 0
    events = m.s.event_count(ORG)
    assert m.s.event_count(ORG) == events  # the dry run wrote nothing
    out = rcm_sheet.run(m, pool, table, opts, dry_run=False)
    assert out["ok"] and out["counts"]["failures"] == 1
    ff = _rcm(m, pool)["functions"][0]["failures"][0]
    assert ff["explained_below"] is True and ff["covered"] is False  # linked, but the causes have no modes yet
    assert sorted(c["position"]["name"] for c in ff["causes"]) == ["Cell", "Pump"]
    assert m.s.event_count(ORG) > events
    _rebuilds_the_same(m)
    # Again: nothing to add.
    events = m.s.event_count(ORG)
    again = rcm_sheet.run(m, pool, table, opts, dry_run=False)
    assert again["ok"] and again["counts"]["links"] == 0 and again["counts"]["links_existing"] == 2
    assert m.s.event_count(ORG) == events


def test_a_mode_row_can_carry_its_failures_causes_too(m):
    pool, pump, cell = _pool(m)
    table = _links_csv(['Keep the water clear,Water is dull,Pump › No flow,Dust on the sensor'])
    out = rcm_sheet.run(m, pool, table, rcm_sheet.default_options(table), dry_run=False)
    assert out["ok"] and out["counts"]["modes"] == 1 and out["counts"]["links"] == 1


def test_causes_that_cant_be_found_stop_the_whole_import(m):
    pool, pump, cell = _pool(m)
    m.create_position("Pump", parent_id=m.create_position("Spare", parent_id=pool)["id"])  # a second "Pump" inside
    rows = ['F,Water is dull,Filter › No flow,', 'F,Water is dull,Pump › Nothing like it,', 'F,Water is dull,Pool › No flow,',
            'F,Water is dull,Elsewhere › No flow,', 'F,Water is dull,no separator,']
    table = _links_csv(rows)
    events = m.s.event_count(ORG)
    out = rcm_sheet.run(m, pool, table, rcm_sheet.default_options(table), dry_run=False)
    assert not out["ok"] and m.s.event_count(ORG) == events
    text = " ".join(out["errors"])
    assert "there is no position “Filter” inside Pool" in text
    assert "two positions inside the target are called “Pump”" in text
    assert "no functional failure ‘Nothing like it’ on" not in text  # ambiguous first
    assert "is the position this sheet is imported onto" in text
    assert "there is no position “Elsewhere”" in text
    assert "should read Position › Functional failure" in text
    # A position that exists but has no such failure.
    table = _links_csv(['F,Water is dull,Cell › Nothing like it,'])
    out = rcm_sheet.run(m, pool, table, rcm_sheet.default_options(table), dry_run=True)
    assert "no functional failure ‘Nothing like it’ on Cell yet. Import that position's rows first" in out["errors"][0]
    assert out["errors"][0].startswith("Row 2:")


def test_the_tabs_csv_with_the_causes_column_imports_again_adding_nothing(m):
    pool, pump, cell = _pool(m)
    table = _links_csv(['Keep the water clear,Water is dull,Pump › No flow,'])
    rcm_sheet.run(m, pool, table, rcm_sheet.default_options(table), dry_run=False)
    events = m.s.event_count(ORG)
    exported = (
        "Position,Function,Performance standard,Functional failure,Caused by (below),Failure mode,Effects\n"
        "Pool,Keep the water clear,,Water is dull,Pump › No flow,,\n")
    t = excel.read_csv(exported.encode(), "Pool RCM.csv")
    out = rcm_sheet.run(m, pool, t, rcm_sheet.default_options(t), dry_run=False)
    assert out["ok"] and m.s.event_count(ORG) == events
    assert out["counts"]["links_existing"] == 1


def test_the_exports_run_to_failure_basis_column_reads_back_as_the_decision(m):
    """The export writes run to failure as Decision "Run to failure" plus its basis in its own
    column: imported onto another position, that's the same decision, not a note asking for a map."""
    pid = m.create_position("Feed pump")["id"]
    exported = ("Position,Function,Functional failure,Failure mode,Consequence,Decision,Run-to-failure basis,Task\n"
                "Feed pump,Pump slurry,Pumps none,Suction blocked,Operational,Run to failure,random,\n"
                "Feed pump,,,Casing worn through,Operational,Run to failure,uneconomic,\n").encode()
    table = rcm_sheet.read_table(exported, "Feed pump RCM.csv")
    opts = rcm_sheet.default_options(table)
    assert opts["mapping"]["rtf_basis"] == "Run-to-failure basis"
    out = rcm_sheet.run(m, pid, table, opts, dry_run=False)
    assert out["ok"] and out["counts"]["decisions"] == 2 and not out["warnings"], out
    ws = m.rcm_worksheet(pid, "this")["positions"][0]
    decided = {fm["text"]: fm["decision"] for fn in ws["functions"] for f in fn["failures"] for fm in f["modes"]}
    assert decided["Suction blocked"]["rtf_basis"] == "random"
    assert decided["Casing worn through"]["rtf_basis"] == "uneconomic"


def test_an_aiag_style_fmea_maps_its_abbreviated_columns(m):
    """A typical FMEA form: title rows above the header, Sev / Occur / Detec / R.P.N. and one
    "Responsibility & Target Completion Date" column."""
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["POTENTIAL FAILURE MODE AND EFFECTS ANALYSIS"])
    ws.append(["System: Slurry pump", None, "FMEA Number: 1450"])
    ws.append([])
    ws.append(["Item / Function", "Potential Failure Mode", "Potential Effect(s) of Failure", "Sev",
               "Potential Cause(s)/ Mechanism(s) of Failure", "Occur", "Current Design Controls Prevention",
               "Current Design Controls Detection", "Detec", "R.P.N.", "Recommended Action(s)",
               "Responsibility & Target Completion Date", "Action due"])
    ws.append(["Impeller", "Impeller worn", "Reduced flow", 7, "Abrasion", 6, "Hard liner", "Flow trend", 4, 168,
               "Monthly flow check", "Planner 30/06/2024", "30/06/2024"])
    ws.append([None, "Impeller cracked", "Pump trips", 8, "Cavitation", 3, None, "Vibration", 5, 120,
               None, None, "next June"])
    buf = io.BytesIO()
    wb.save(buf)
    table = rcm_sheet.read_table(buf.getvalue(), "fmea.xlsx")
    mapping = rcm_sheet.default_options(table)["mapping"]
    assert (mapping["detection"], mapping["occurrence"], mapping["rpn"], mapping["detection_method"],
            mapping["action_owner"]) == ("Detec", "Occur", "R.P.N.", "Current Design Controls Detection",
                                         "Responsibility & Target Completion Date")
    pid = m.create_position("Slurry pump")["id"]
    out = rcm_sheet.run(m, pid, table, rcm_sheet.default_options(table), dry_run=True)
    # Only the unreadable date is a problem (30/06/2024 reads day first), and the message says
    # which column and what's in it.
    assert out["errors"] == ["Row 6, Action due “next June”: The due date is a date (YYYY-MM-DD)."]


def test_task_id_labour_hours_and_trade_go_on_the_tasks(m):
    """A maintenance system's plan with Task ID, Labour hours and Trade columns: the
    default mapping finds them, and each task the import makes carries its reference,
    its trade and one labour line (one person, those hours). A combination's second
    row puts its own on its own task. A row with no task to put them on keeps them in
    the mode's notes; labour hours that aren't a number are a row error."""
    header = ["Task ID", "Component", "Task", "Task type", "Interval", "Interval unit", "Labour hours", "Trade",
              "Function", "Functional failure", "Failure mode", "Consequence"]
    rows = [
        ["PM-01", "Engine", "Change engine oil", "Fixed interval", 25, "hours", 0.4, "Mechanic",
         "Provide power", "Loses power", "Oil oxidised", "Operational"],
        ["PM-08", "Engine", "Daily operator check", "On condition", 6, "hours", "0.25 h", "Operator",
         "Provide power", "Overheats", "Fins blocked", "Operational"],
        ["PM-04", "Engine", "Clean cooling fins", "Fixed interval", 25, "hours", 0.4, "Mechanic",
         "Provide power", "Overheats", "Fins blocked", "Operational"],
        ["PM-09", "Engine", "", "Run to failure", "", "", 1, "Mechanic",
         "Provide power", "Loses power", "Starter worn", "Operational"],
    ]
    table = rcm_sheet.read_table(_csv(header, rows), "plan.csv")
    options = rcm_sheet.default_options(table)
    assert {k: options["mapping"].get(k) for k in ("task_ref", "labour_hours", "trade")} == {
        "task_ref": "Task ID", "labour_hours": "Labour hours", "trade": "Trade"}
    options["outcome_map"] = {"Run to failure": "rtf:uneconomic"}
    pid = m.create_position("Mower")["id"]
    out = rcm_sheet.run(m, pid, table, options, dry_run=False)
    assert out["ok"], out["errors"]
    tasks = {t["name"]: m.explain_task(t["id"])["task"] for t in m._tasks_on(pid)}
    oil = tasks["Change engine oil"]
    assert (oil["reference"], oil["trade"]) == ("PM-01", "Mechanic")
    assert oil["resources"]["labour"] == [{"trade": "Mechanic", "people": 1, "hours": 0.4}]
    check, fins = tasks["Daily operator check"], tasks["Clean cooling fins"]
    assert (check["reference"], check["trade"], check["resources"]["labour"][0]["hours"]) == ("PM-08", "Operator", 0.25)
    assert (fins["reference"], fins["trade"], fins["resources"]["labour"][0]["hours"]) == ("PM-04", "Mechanic", 0.4)
    starter = next(md for fn in _rcm(m, pid)["functions"] for ff in fn["failures"] for md in ff["modes"]
                   if md["text"] == "Starter worn")
    assert "Task ID: PM-09 · Trade: Mechanic · Labour hours: 1" in (starter.get("notes") or "")
    _rebuilds_the_same(m)

    rows[0][6] = "half an hour"
    bad = rcm_sheet.run(m, m.create_position("Mower 2")["id"], rcm_sheet.read_table(_csv(header, rows), "plan.csv"),
                        options, dry_run=True)
    assert not bad["ok"] and any("Labour hours" in e and "half an hour" in e for e in bad["errors"])


PLAN_HEADER = ["Task ID", "Component", "Task", "Task type", "Interval", "Interval unit", "Labour hours", "Trade",
               "Function", "Functional failure", "Failure mode", "Consequence", "Notes"]
PLAN_ROWS = [
    ["PM-25-01", "Exhaust muffler", "Inspect muffler for cracks", "On condition", 25, "hours", 0.3, "Technician",
     "", "", "", "", "Set after early weld cracking."],
    ["PM-50-01", "Generator belt", "Measure generator belt tension", "On condition", 50, "hours", 0.4, "Technician",
     "", "", "", "", ""],
    ["PM-100-01", "Spark plug", "Replace spark plugs", "Fixed interval", 100, "hours", 0.5, "Technician",
     "", "", "", "", ""],
]


def test_a_plain_plan_with_no_failure_modes_imports_as_tasks(m):
    """A maintenance plan exported from another system: tasks only, the failure-mode cells
    blank. Each row becomes a plain task on the position (serving no failure mode yet), with
    its interval, unit, task type, Task ID, trade and labour; the same plan again adds nothing."""
    table = rcm_sheet.read_table(_csv(PLAN_HEADER, PLAN_ROWS), "plan.csv")
    options = rcm_sheet.default_options(table)
    pid = m.create_position("Power module")["id"]
    preview = rcm_sheet.run(m, pid, table, options, dry_run=True)
    assert preview["ok"], preview["errors"]
    assert (preview["counts"]["plain_tasks"], preview["counts"]["modes"]) == (3, 0)
    assert [t["reference"] for t in preview["tasks"]] == ["PM-25-01", "PM-50-01", "PM-100-01"]
    assert not m._tasks_on(pid)
    out = rcm_sheet.run(m, pid, table, options, dry_run=False)
    assert out["ok"] and out["counts"]["plain_tasks"] == 3
    tasks = {t["reference"]: m.explain_task(t["id"])["task"] for t in m._tasks_on(pid)}
    muffler = tasks["PM-25-01"]
    assert (muffler["name"], muffler["interval"], muffler["unit"], muffler["outcome"]) == (
        "Inspect muffler for cracks", 25, "hours", "on_condition")
    assert muffler["trade"] == "Technician" and muffler["resources"]["labour"][0]["hours"] == 0.3
    assert tasks["PM-100-01"]["outcome"] == "fixed_interval"
    assert not any(t["modes"] for t in m.task_table(pid)["tasks"])
    assert not _rcm(m, pid)["functions"]
    _rebuilds_the_same(m)

    events = m.s.event_count(ORG)
    again = rcm_sheet.run(m, pid, table, options, dry_run=False)
    assert again["ok"] and m.s.event_count(ORG) == events
    assert (again["counts"]["plain_tasks"], again["counts"]["plain_tasks_existing"]) == (0, 3)


def test_a_mixed_sheet_imports_modes_and_plain_tasks(m):
    rows = [list(r) for r in PLAN_ROWS]
    rows[2][8:12] = ["Provide power", "No spark", "Plug electrodes worn", "Operational"]
    table = rcm_sheet.read_table(_csv(PLAN_HEADER, rows), "mixed.csv")
    pid = m.create_position("Power module")["id"]
    out = rcm_sheet.run(m, pid, table, rcm_sheet.default_options(table), dry_run=False)
    assert out["ok"], out["errors"]
    assert (out["counts"]["plain_tasks"], out["counts"]["modes"], out["counts"]["tasks"]) == (2, 1, 1)
    linked = {t["name"]: bool(t["modes"]) for t in m.task_table(pid)["tasks"]}
    assert linked == {"Inspect muffler for cracks": False, "Measure generator belt tension": False,
                      "Replace spark plugs": True}


def test_a_plan_with_no_failure_mode_column_needs_a_task_column(m):
    header = ["Task ID", "Task", "Interval", "Interval unit"]
    table = rcm_sheet.read_table(_csv(header, [["A-1", "Grease the bearings", 3, "months"], ["A-2", "Look", "", ""]]),
                                 "p.csv")
    pid = m.create_position("Fan")["id"]
    out = rcm_sheet.run(m, pid, table, rcm_sheet.default_options(table), dry_run=False)
    assert out["ok"] and out["counts"]["plain_tasks"] == 1
    assert any("no interval" in w and "row 3" in w for w in out["warnings"])
    with pytest.raises(Invalid):
        rcm_sheet.run(m, pid, table, {"mapping": {"interval": "Interval"}}, dry_run=True)


PLAN_FIELDS = ("task", "interval", "interval_unit", "outcome", "task_ref", "trade", "labour_hours")


def _plan_options(table):
    """What the Maintenance tab's Import maintenance plan… sends: only a task's columns mapped."""
    options = rcm_sheet.default_options(table)
    return {**options, "extra_columns": [], "mapping": {k: v for k, v in options["mapping"].items() if k in PLAN_FIELDS}}


def test_a_plan_import_maps_only_task_columns_so_every_row_is_a_task(m):
    """The Maintenance tab's import of a mixed sheet: the Failure mode column isn't mapped,
    so all three rows become plain tasks and nothing goes into the RCM."""
    rows = [list(r) for r in PLAN_ROWS]
    rows[2][8:12] = ["Provide power", "No spark", "Plug electrodes worn", "Operational"]
    table = rcm_sheet.read_table(_csv(PLAN_HEADER, rows), "mixed.csv")
    pid = m.create_position("Power module")["id"]
    out = rcm_sheet.run(m, pid, table, _plan_options(table), dry_run=False)
    assert out["ok"], out["errors"]
    assert (out["counts"]["plain_tasks"], out["counts"]["modes"]) == (3, 0)
    assert not _rcm(m, pid)["functions"]


def test_a_plan_with_no_tasks_says_so_in_task_words(m):
    rows = [[*r[:2], "", *r[3:]] for r in PLAN_ROWS]
    table = rcm_sheet.read_table(_csv(PLAN_HEADER, rows), "empty.csv")
    pid = m.create_position("Power module")["id"]
    with pytest.raises(Exception, match="No tasks found"):
        rcm_sheet.run(m, pid, table, _plan_options(table), dry_run=True)


# ---- the Position column: one sheet for a position and what's inside it ---------------------

def _pumps(m):
    """Two like pump sets, each a pump with its seal and bearing; the seals already have a mode (from history)."""
    hall = m.create_position("Pump hall")["id"]
    out = {}
    for n in (1, 2):
        top = m.create_position(f"Pump set P-{n}", tag=f"P-{n}", parent_id=hall)["id"]
        pump = m.create_position("Pump", parent_id=top)["id"]
        seal = m.create_position("Mechanical seal", parent_id=pump, tag=f"P-{n}-MS")["id"]
        bearing = m.create_position("Drive-end bearing", parent_id=pump)["id"]
        worn = m.add_failure_mode(seal, "Seal faces worn")["id"]
        out[n] = {"top": top, "pump": pump, "seal": seal, "bearing": bearing, "worn": worn}
    return hall, out


PLACED = ("Position,Function,Performance standard,Functional failure,Caused by (below),Failure mode,Consequence,Decision,"
          "Task,Interval,Interval unit,Failure mode notes\n"
          "{at},Pump water,180 L/s,Delivers less,Drive-end bearing › Doesn't carry the shaft,,,,,,,\n"
          "{at} › Pump › Mechanical seal,,,,,Seal faces worn,Operational,On condition,Check the seal,11,days,Cheap to look at\n"
          "{at} › Pump › Drive-end bearing,Carry the shaft,,Doesn't carry the shaft,,Bearing spalls,Operational,On condition,"
          "Measure vibration,4,weeks,\n")


def _placed(at, header=None):
    text = PLACED.format(at=at)
    return excel.read_csv((text.replace("Position,", f"{header},", 1) if header else text).encode(), "P RCM.csv")


def test_each_row_goes_on_the_position_its_cell_names(m):
    hall, pumps = _pumps(m)
    one = pumps[1]
    t = _placed("Pump hall › Pump set P-1")  # as exported from above
    opts = rcm_sheet.default_options(t)
    assert opts["mapping"]["position"] == "Position"
    dry = rcm_sheet.run(m, one["top"], t, opts)
    assert dry["ok"] and dry["dry_run"] and not dry["errors"], dry
    assert [(p["name"], p["modes"], p["decisions"], p["tasks"]) for p in dry["positions"]] == [
        ("Pump set P-1", 0, 0, 0), ("Mechanical seal", 0, 1, 1), ("Drive-end bearing", 1, 1, 1)]
    assert [(f["text"], f["position"]["name"]) for f in dry["functions"]] == [
        ("Pump water", "Pump set P-1"), ("Carry the shaft", "Drive-end bearing")]
    assert not any("Imported" in w for w in dry["warnings"])  # the seal's row goes under no stand-in
    out = rcm_sheet.run(m, one["top"], t, opts, dry_run=False)
    assert out["ok"] and out["counts"] == dry["counts"] | {"errors": 0}
    seal, bearing, top = _rcm(m, one["seal"]), _rcm(m, one["bearing"]), _rcm(m, one["top"])
    # The seal's own mode, there with nothing decided, took the decision and stayed where it was.
    assert [(x["id"], x["decision"]["task"], x["decision"]["interval"], x["notes"]) for x in seal["unassigned"]] == [
        (one["worn"], "Check the seal", 11, "Cheap to look at")]
    assert seal["functions"] == []  # no stand-in function made for it
    assert bearing["functions"][0]["failures"][0]["modes"][0]["text"] == "Bearing spalls"
    # The pump's failure is caused by the bearing's, which the same sheet made.
    assert [c["text"] for c in top["functions"][0]["failures"][0]["causes"]] == ["Doesn't carry the shaft"]
    assert [t["name"] for t in m._tasks_on(pumps[2]["seal"])] == []
    events = m.s.event_count(ORG)
    again = rcm_sheet.run(m, one["top"], t, opts, dry_run=False)
    assert again["ok"] and m.s.event_count(ORG) == events and again["counts"]["modes_decided"] == 0
    # One file for the hall reaches each pump by its path; a tag alone does too.
    both = rcm_sheet.run(m, hall, _placed("P-2"), opts, dry_run=False)
    assert both["ok"], both
    assert _rcm(m, pumps[2]["seal"])["unassigned"][0]["decision"]["interval"] == 11
    _rebuilds_the_same(m)


def test_a_like_positions_sheet_goes_on_the_same_places_here(m):
    _, pumps = _pumps(m)
    for at in ("Pump set P-1", "Works › Pump hall › Pump set P-1"):
        t = _placed(at)
        out = rcm_sheet.run(m, pumps[2]["top"], t, rcm_sheet.default_options(t))
        assert out["ok"], out
        assert "The sheet is for “Pump set P-1”: each row goes on the same place in Pump set P-2." in out["warnings"]
        assert [p["id"] for p in out["positions"]] == [pumps[2]["top"], pumps[2]["seal"], pumps[2]["bearing"]]


def test_a_place_the_target_hasnt_got_is_a_row_error_and_nothing_is_written(m):
    _, pumps = _pumps(m)
    m.retire_position(pumps[2]["bearing"])
    t = _placed("Pump set P-1")
    events = m.s.event_count(ORG)
    out = rcm_sheet.run(m, pumps[2]["top"], t, rcm_sheet.default_options(t), dry_run=False)
    assert not out["ok"] and m.s.event_count(ORG) == events
    assert "Row 4: there is no position “Drive-end bearing” inside Pump." in out["errors"]
    # Two of one name: which one isn't guessed.
    m.create_position("Mechanical seal", parent_id=pumps[1]["pump"])
    out = rcm_sheet.run(m, pumps[1]["top"], t, rcm_sheet.default_options(t))
    assert any("two positions inside Pump are called “Mechanical seal”: put the tag in the cell" in e for e in out["errors"])


def test_a_position_column_that_names_nothing_here_is_left_out_and_said(m):
    pid = m.create_position("Conveyor C-9")["id"]
    t = excel.read_csv(b"Position,Function,Failure mode\n1,Move grain,Belt torn\n2,,Belt slips\n", "x.csv")
    out = rcm_sheet.run(m, pid, t, rcm_sheet.default_options(t), dry_run=False)
    assert out["ok"] and "positions" not in out and out["counts"]["modes"] == 2
    assert any("The Position column names no position in Conveyor C-9, so it isn't used" in w for w in out["warnings"])


def test_a_like_positions_sheet_puts_a_waiting_mode_under_the_failure_it_names(m):
    """The seal's mode came from its history, under nothing. The like pump's sheet has it under a functional
    failure, which the pump's own failure is caused by: it goes there, and the pump's analysis is whole."""
    _, pumps = _pumps(m)
    two = pumps[2]
    sheet = (b"Position,Function,Functional failure,Caused by (below),Failure mode,Consequence,Decision,Task,Interval,Interval unit\n"
             b"Pump set P-1,Pump water,Delivers less,Mechanical seal \xe2\x80\xba Leaks at the shaft,,,,,,\n"
             b"Pump set P-1 \xe2\x80\xba Pump \xe2\x80\xba Mechanical seal,Hold the water in,Leaks at the shaft,,Seal faces worn,Operational,"
             b"On condition,Check the seal,2,weeks\n")
    t = excel.read_csv(sheet, "P RCM.csv")
    opts = rcm_sheet.default_options(t)
    dry = rcm_sheet.run(m, two["top"], t, opts)
    assert dry["ok"] and dry["counts"]["modes_placed"] == 1 and _rcm(m, two["seal"])["functions"] == []
    out = rcm_sheet.run(m, two["top"], t, opts, dry_run=False)
    assert out["ok"], out
    seal = _rcm(m, two["seal"])
    assert seal["unassigned"] == [] and seal["functions"][0]["failures"][0]["modes"][0]["id"] == two["worn"]
    assert seal["functions"][0]["failures"][0]["modes"][0]["decision"]["task"] == "Check the seal"
    # Where someone has put it since, it stays; and the same sheet again adds nothing.
    events = m.s.event_count(ORG)
    again = rcm_sheet.run(m, two["top"], t, opts, dry_run=False)
    assert again["ok"] and again["counts"]["modes_placed"] == 0 and m.s.event_count(ORG) == events
    _rebuilds_the_same(m)


def test_a_mode_under_a_function_alone_in_the_sheet_goes_under_it_and_a_stand_in_takes_none(m):
    pid = m.create_position("Conveyor C-9")["id"]
    torn = m.add_failure_mode(pid, "Belt torn")["id"]
    m.decide_failure_mode(torn, "operational", {"outcome": "rtf", "rtf_basis": "random"})
    t = excel.read_csv(b"Failure mode,Decision,Consequence\nBelt torn,Run to failure,Operational\n", "x.csv")
    out = rcm_sheet.run(m, pid, t, rcm_sheet.default_options(t), dry_run=False)
    assert out["counts"]["modes_placed"] == 0 and _rcm(m, pid)["unassigned"][0]["id"] == torn
    t = excel.read_csv(b"Function,Failure mode\nMove grain,Belt torn\n", "x.csv")
    out = rcm_sheet.run(m, pid, t, rcm_sheet.default_options(t), dry_run=False)
    assert out["ok"] and out["counts"]["modes_placed"] == 1 and not any("left as it is" in w for w in out["warnings"])
    p = _rcm(m, pid)
    assert p["unassigned"] == [] and [x["id"] for x in p["functions"][0]["modes"]] == [torn]
    _rebuilds_the_same(m)
