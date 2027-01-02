"""Bringing another system's sheet in through the app's routes and an agent's tools: what its
columns are, saving how to read it, trying it and importing it."""

from __future__ import annotations

import io
import json

import pytest

from backend.maintenance import runtime
from backend.tests.test_api_tools import A, B, env, maint  # noqa: F401 - fixtures

SHEET = (
    "Functional Loc.;Equipment;Description of technical object;ManufSerialNo.;Start-up date;Date removed;Damage code\n"
    "PLT1 > U2 > P-201A;10004711;KSB Etanorm 80;E-1001;04.03.2018;09.11.2020;B01\n"
    "PLT1 > U2 > P-201A;10005120;KSB Etanorm 80;E-1002;09.11.2020;01.02.2023;PM02\n"
    "PLT1 > U2 > P-201A;10006033;KSB Etanorm 80;E-1003;01.02.2023;;\n"
).encode("cp1252")
MAPPING = {"columns": {"position": "Functional Loc.", "external_id": "Equipment",
                       "item": "Description of technical object", "serial": "ManufSerialNo.",
                       "fitted": "Start-up date", "removed": "Date removed", "failed": "Damage code"},
           "values": {"failed": {"B01": "yes", "PM02": "no"}}, "date_format": "day_first"}


@pytest.fixture()
def app(maint):  # noqa: F811 - the fixture
    from backend.auth import get_current_user
    from backend.main import app as fastapi_app
    from fastapi.testclient import TestClient

    who = {"uid": A}

    def user():
        return {"uid": who["uid"], "email": maint.db.users.find_one({"_id": who["uid"]})["email"],
                "email_verified": True}

    fastapi_app.dependency_overrides[get_current_user] = user
    try:
        yield maint, TestClient(fastapi_app), who
    finally:
        fastapi_app.dependency_overrides.pop(get_current_user, None)


def _up(client, path, data=SHEET, name="export.csv", **form):
    return client.post(f"/api/maintenance/import{path}", files={"file": (name, data)}, data=form)


def test_a_sheets_columns_come_with_examples_codes_and_a_suggestion(app):
    _, client, _ = app
    seen = _up(client, "/columns").json()
    assert seen["rows"] == 3 and seen["kind"] == "history"
    by_name = {h["name"]: h for h in seen["headings"]}
    assert by_name["Damage code"]["codes"] == [{"code": "B01", "count": 1}, {"code": "PM02", "count": 1}]
    assert by_name["Start-up date"]["samples"][0] == "04.03.2018" and by_name["Start-up date"]["two_ways"] is None
    # Suggested, for the user to confirm: "Equipment" holds numbers here, so it's the ID and the words beside it the name.
    assert seen["columns"]["position"] == "Functional Loc." and seen["columns"]["fitted"] == "Start-up date"
    assert seen["columns"]["failed"] == "Damage code" and seen["columns"]["external_id"] == "Equipment"
    assert seen["columns"]["item"] == "Description of technical object"
    failed = next(f for f in seen["fields"] if f["name"] == "failed")
    assert failed["answers"] == {"yes": "It failed", "no": "It didn't fail"} and "failure" in failed["words"]["yes"]
    assert seen["profiles"] == [] and len(seen["first_rows"]) == 3
    ways = _up(client, "/columns", b"Position,Installed\nA,03/04/2021\nB,05/06/2021\n").json()["headings"][1]
    assert ways["two_ways"] == "03/04/2021" and ways["settles"] is None
    ways = _up(client, "/columns", b"Position,Installed\nA,03/04/2021\nB,25/06/2021\n").json()["headings"][1]
    assert ways["two_ways"] is None and ways["settles"] == "day_first"
    assert _up(client, "/columns", kind="nope").status_code == 422
    assert _up(client, "/columns", b"\x00\x01garbage", "x.xlsx").status_code == 422


def test_save_a_mapping_try_the_sheet_and_import_it_twice(app):
    _, client, _ = app
    saved = client.post("/api/maintenance/import/profiles", json={"name": "Plant system", **MAPPING})
    assert saved.status_code == 200, saved.text
    listed = client.get("/api/maintenance/import/profiles").json()
    assert [p["name"] for p in listed["profiles"]] == ["Plant system"] and listed["kinds"][0]["kind"] == "history"
    fits = _up(client, "/columns").json()["profiles"][0]
    assert fits["fits"] and fits["missing"] == []
    other = _up(client, "/columns", b"Position,Item\nA,B\n").json()["profiles"][0]
    assert not other["fits"] and "Functional Loc." in other["missing"]

    tried = _up(client, "", dry_run="true", profile="plant system").json()
    assert tried["dry_run"] and tried["new"] == 3 and tried["failures"] == 1 and tried["positions_created"] == 3
    assert tried["read_as"]["profile"] == "Plant system"
    assert tried["summary"] == ("3 new rows, 0 already here. Adds 3 positions, 3 items, 3 fitments and 1 failure.")
    assert client.get("/api/maintenance/overview").json()["summary"]["positions"] == 0
    done = _up(client, "", profile="Plant system").json()
    assert done["new"] == 3 and not done["dry_run"] and done["import_id"]
    again = _up(client, "", profile=json.dumps(MAPPING)).json()  # the same, given in full
    assert again["summary"] == "0 new rows, 3 already here."
    assert again["new"] == 0 and again["already_there"] == 3 and "import_id" not in again

    found = client.get("/api/maintenance/search?q=10004711").json()
    assert found["items_total"] == 1
    item = client.get(f"/api/maintenance/items/{found['items'][0]['id']}").json()
    assert item["external_id"] == "10004711" and item["history"][0]["end_reason"] == "failure"
    # The log says how many changes the sheet came to, without listing thousands of them.
    event = client.get("/api/maintenance/events?type=import.applied").json()["events"][0]
    assert event["payload"]["events"] > 5 and event["payload"]["profile"] == "Plant system"

    pid = listed["profiles"][0]["id"]
    renamed = client.post("/api/maintenance/import/profiles", json={"id": pid, "name": "Mill export", **MAPPING})
    assert renamed.json()["name"] == "Mill export"
    assert client.delete(f"/api/maintenance/import/profiles/{pid}").json()["removed"]
    assert client.get("/api/maintenance/import/profiles").json()["profiles"] == []
    assert _up(client, "", profile="Mill export").status_code == 422


def test_problems_come_as_a_list_and_nothing_is_written(app):
    _, client, _ = app
    bad = SHEET.replace(b"04.03.2018", b"31.02.2018").replace(b"PM02", b"X99")
    r = _up(client, "", bad, profile=json.dumps(MAPPING))
    assert r.status_code == 422 and r.json()["count"] == 2
    assert [(p["rows"], p["column"]) for p in r.json()["problems"]] == [([2], "Start-up date"), ([3], "Damage code")]
    assert "Row 2, Start-up date: '31.02.2018' isn't a date" in r.json()["detail"]
    assert _up(client, "", profile="{nope").status_code == 422
    assert client.get("/api/maintenance/overview").json()["summary"]["positions"] == 0
    # However many there are, the message stays one that can be shown.
    many = "Position,Item,Fitted\n" + "".join(f"P{i},{'x' * 400},{i} {'y' * 300}\n" for i in range(400))
    r = _up(client, "", many.encode())
    assert r.json()["count"] == 800 and len(r.json()["problems"]) == 200 and "more like these" in r.json()["detail"]


def test_who_may_import(app):
    from backend.main import app as fastapi_app
    from backend.services.access import AccessCtx, get_access

    _, client, who = app
    body = {"name": "Plant system", **MAPPING}
    ctx = AccessCtx(user={"uid": A, "email": "a@example.org", "email_verified": True}, uid=A, workspace="t1", write_owner="team:t1",
                    read_owners=[A, "team:t1"], list_owners=["team:t1"], frozen=False, member_view_only=True)
    fastapi_app.dependency_overrides[get_access] = lambda: ctx
    try:
        assert _up(client, "").status_code == 402 and _up(client, "/columns").status_code == 402
        assert client.post("/api/maintenance/import/profiles", json=body).status_code == 402
        assert client.delete("/api/maintenance/import/profiles/x").status_code == 402
        assert client.get("/api/maintenance/import/profiles").status_code == 200  # reading still works
    finally:
        fastapi_app.dependency_overrides.pop(get_access)
    who["uid"] = B  # no Maintenance on this account
    assert _up(client, "").status_code == 404 and _up(client, "/columns").status_code == 404
    assert client.post("/api/maintenance/import/profiles", json=body).status_code == 404
    assert client.get("/api/maintenance/import/profiles").status_code == 404


def test_an_agent_sends_the_file_saves_a_mapping_and_imports(app):
    env, client, _ = app  # noqa: F811 - the fixture's value
    link = env.post("/api/v1/change/upload_create", {"purpose": "dataset", "filename": "export.csv"}).json()
    assert client.put(link["url"].split("testserver", 1)[-1], content=SHEET).status_code == 200
    call = "/api/v1/maintenance/workspace."
    assert env.post(call + "save_import_profile", {"name": "Plant system", **MAPPING}).status_code == 200
    kinds = env.post("/api/v1/maintenance/list.import_profiles").json()
    assert [p["name"] for p in kinds["profiles"]] == ["Plant system"] and kinds["kinds"][0]["fields"]
    tried = env.post(call + "import_history", {"upload_id": link["upload_id"], "profile": "Plant system"})
    assert tried.status_code == 200, tried.text
    assert tried.json()["dry_run"] and tried.json()["new"] == 3
    done = env.post(call + "import_history", {"upload_id": link["upload_id"], "profile": "Plant system",
                                              "dry_run": False}).json()
    assert done["new"] == 3
    gone = env.post(call + "import_history", {"upload_id": link["upload_id"], "profile": "Plant system"})
    assert gone.status_code == 404  # the file is dropped once it's in
    rows = [{"Functional Loc.": "PLT1 > U2 > P-201A", "Equipment": "10006033", "ManufSerialNo.": "E-1003",
             "Description of technical object": "KSB Etanorm 80", "Start-up date": "01.02.2023"}]
    columns = {k: v for k, v in MAPPING["columns"].items() if v in rows[0]}
    again = env.post(call + "import_history", {"rows": rows, "profile": {**MAPPING, "columns": columns}}).json()
    assert again["already_there"] == 1 and again["new"] == 0
    for args, says in (({}, "Give rows"), ({"rows": rows, "upload_id": "x"}, "one of them"),
                       ({"upload_id": "x", "sheet": "tree"}, "given as rows"),
                       ({"rows": rows, "profile": "Nope"}, "Saved for this kind of sheet: Plant system")):
        r = env.post(call + "import_history", args)
        assert r.status_code == 422 and says in r.json()["detail"], r.text
    assert env.post(call + "remove_import_profile", {"name": "Plant system"}).json()["removed"]


def test_the_import_replays_to_the_same_graph(app):
    _, client, _ = app
    client.post("/api/maintenance/import/profiles", json={"name": "Plant system", **MAPPING})
    assert _up(client, "", profile="Plant system").status_code == 200
    s = runtime.get_store()
    before = s.snapshot()
    s.rebuild()
    assert s.snapshot() == before


SHEETS = {
    "parts": ("Part number;Description;Maker;Store;On hand;Reorder point\n"
              "6205-2RS;Bearing;SKF;Main store;4;2\nT-21;Seal kit;John Crane;Main store;0;1\n"),
    "plan": ("PMNUM;Position;Task;Frequency;Last done\n"
             "PM-1;PLT1 > U2 > P-201A;Grease bearings;1 month;2026-12-01\n"
             "PM-2;PLT1 > U2 > P-201A;Overhaul;5 years;2023-02-01\n"),
    "work_orders": ("WONUM;Position;Title;Date opened;Date closed;Failed;Failure mode;Replaced\n"
                    "W-1;PLT1 > U2 > P-201A;Pump noisy;2020-11-08;2020-11-09;yes;Bearing;yes\n"
                    "W-2;PLT1 > U2 > P-201A;Still going;2026-12-01;;;;\n"),
}
READS = {"plan": {"columns": {"external_id": "PMNUM"}}, "work_orders": {"columns": {"external_id": "WONUM"}}}


def test_every_kind_of_sheet_goes_through_the_route(app):
    _, client, _ = app
    assert _up(client, "", profile=json.dumps(MAPPING)).json()["new"] == 3
    made = {"parts": "parts_created", "plan": "tasks_created", "work_orders": "work_orders"}
    for kind, text in SHEETS.items():
        seen = _up(client, "/columns", text.encode(), kind=kind).json()
        assert seen["kind"] == kind and seen["first_rows"] and seen["columns"]
        how = json.dumps(READS.get(kind) or {"columns": {}})
        tried = _up(client, "", text.encode(), kind=kind, profile=how, dry_run="true").json()
        done = _up(client, "", text.encode(), kind=kind, profile=how).json()
        assert tried["new"] == done["new"] == done[made[kind]] == len(text.splitlines()) - 1, done
        assert _up(client, "", text.encode(), kind=kind, profile=how).json()["new"] == 0
    (order,) = client.get("/api/maintenance/work-orders?status=done").json()["work_orders"]
    assert order["external_id"] == "W-1" and order["number"] == 1
    (still,) = client.get("/api/maintenance/work-orders?status=open").json()["work_orders"]
    assert still["external_id"] == "W-2" and still["title"] == "Still going" and still["opened"] == "2026-12-01"
    found = client.get("/api/maintenance/work-orders?status=done&q=w-1").json()["work_orders"]
    assert [w["id"] for w in found] == [order["id"]]
    assert _up(client, "", kind="invoices").status_code == 422
    s = runtime.get_store()
    before = s.snapshot()
    s.rebuild()
    assert s.snapshot() == before


def test_an_agent_brings_every_kind_of_sheet(app):
    import csv

    env, client, _ = app  # noqa: F811 - the fixture's value
    call = "/api/v1/maintenance/workspace."
    assert _up(client, "", profile=json.dumps(MAPPING)).json()["new"] == 3
    for kind, text in SHEETS.items():
        rows = list(csv.DictReader(io.StringIO(text), delimiter=";"))
        assert env.post(call + "save_import_profile", {"name": f"Ours, {kind}", "sheet": kind, "date_format": "auto",
                                                       "columns": (READS.get(kind) or {}).get("columns") or {}}).status_code == 200
        args = {"rows": rows, "sheet": kind, "profile": f"Ours, {kind}"}
        tried = env.post(call + "import_history", args).json()
        assert tried["dry_run"] and tried["new"] == len(rows), tried
        assert env.post(call + "import_history", {**args, "dry_run": False}).json()["new"] == tried["new"]
        assert env.post(call + "import_history", args).json()["new"] == 0
    wrong = env.post(call + "import_history", {**args, "sheet": "parts"})
    assert wrong.status_code == 422 and "Ours, parts" in wrong.json()["detail"]


def test_a_workbook_through_the_route(app):
    from openpyxl import Workbook

    _, client, _ = app
    wb = Workbook()
    ws = wb.active
    for line in SHEET.decode("cp1252").splitlines():
        ws.append(line.split(";"))
    out = io.BytesIO()
    wb.save(out)
    done = _up(client, "", out.getvalue(), "export.xlsx", profile=json.dumps(MAPPING))
    assert done.status_code == 200 and done.json()["new"] == 3
