"""The Python client and the ``reliafy`` command (python/reliafy) against a
real local server: the app on a free port in a thread, auth on, API tokens."""

from backend.maintenance import runtime as maintenance_runtime
import matplotlib

matplotlib.use("Agg")

import io
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import mongomock
import pytest
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "python"))

from reliafy import Client, ServerTooOld, cli  # noqa: E402

UID, OTHER = "user-cli", "user-other"
WEIBULL = [{"name": "alpha", "value": 1200.0}, {"name": "beta", "value": 2.5}]

pytestmark = pytest.mark.usefixtures("mcp_on")


@pytest.fixture()
def server(monkeypatch, tmp_path):
    import uvicorn

    from backend import config, db
    from backend.main import app
    from backend.maintenance import documents, mcp_tools, photos
    from backend.maintenance.service import PROJECTORS
    from backend.maintenance.store import GraphStore
    from backend.routers import ingest as ingest_router
    from backend.services import tokens

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", True)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {"cli@example.org"})
    test_db = mongomock.MongoClient()["reliafy_cli"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    monkeypatch.setattr(maintenance_runtime, "_store", GraphStore(":memory:", PROJECTORS))
    monkeypatch.setattr(maintenance_runtime, "_photo_store", photos.FilePhotoStore(str(tmp_path / "photos")))
    monkeypatch.setattr(maintenance_runtime, "_document_store", documents.FileDocumentStore(str(tmp_path / "documents")))
    ingest_router._hits.clear()
    test_db.users.insert_one({"_id": UID, "email": "cli@example.org", "name": "CLI", "email_verified": True})
    test_db.users.insert_one({"_id": OTHER, "email": "o@example.org", "name": "O", "email_verified": True})
    token = tokens.create_token(test_db, UID, "cli")["token"]
    mcp_tools.register()

    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning", lifespan="on"))
    crash: list[BaseException] = []

    def _serve():
        try:
            srv.run()
        except BaseException as e:  # noqa: BLE001 - reported by the wait below
            crash.append(e)

    thread = threading.Thread(target=_serve, daemon=True)
    thread.start()
    # A loaded runner (the full suite in parallel) can take a while: wait up to 90 s, stop early if it died.
    deadline = time.monotonic() + 90
    while not srv.started:
        if not thread.is_alive() or time.monotonic() >= deadline:
            raise AssertionError(
                f"the server didn't start within 90 s (thread alive: {thread.is_alive()}, error: {crash[-1]!r})"
                if crash else f"the server didn't start within 90 s (thread alive: {thread.is_alive()})")
        time.sleep(0.05)
    port = srv.servers[0].sockets[0].getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    monkeypatch.setattr(config, "PUBLIC_BASE_URL", base)
    monkeypatch.setenv("RELIAFY_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("RELIAFY_BASE_URL", base)
    monkeypatch.setenv("RELIAFY_TOKEN", token)
    try:
        yield {"base": base, "token": token, "db": test_db, "tmp": tmp_path}
    finally:
        srv.should_exit = True
        thread.join(timeout=10)
        mcp_tools.unregister()


def run(capsys, *argv):
    code = cli.main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


def test_client_calls_any_tool(server):
    rf = Client()
    assert rf.base_url == server["base"]
    saved = rf.call("change", "model_save", name="Handbook", distribution="weibull", params=WEIBULL)
    assert saved["saved"] and saved["model_id"]
    at = rf.reliability(saved["model_id"], [500])
    assert at["model_id"] == saved["model_id"]
    fit = rf.fit([120, 340, 510, 700, 980], censored=[0, 0, 1, 0, 0], distribution="weibull")
    assert fit["distribution_id"] == "weibull" and not fit["saved"]
    assert {t["name"] for t in rf.tools()["tools"]} >= {"analyse", "change", "maintenance"}
    # The earlier tool names are gone (Nov 2026): a plain "no such tool".
    with pytest.raises(Exception) as gone:
        rf.call("models", "save", name="Old name", distribution="weibull", params=WEIBULL)
    assert gone.value.status == 404
    assert "/api/v1/list/models" in rf.spec()["paths"]
    with pytest.raises(Exception) as err:
        rf.call("get", "model", id="nope")
    assert err.value.status == 404 and err.value.detail == "Model not found."


def test_0_2_functions_still_work(server):
    import reliafy

    reliafy.configure(token=server["token"], base_url=server["base"])
    url = reliafy.push_params("weibull", [1200.0, 2.5], name="From a report", unit="hours")
    assert url.startswith(server["base"] + "/models/m/")
    assert any(m["name"] == "From a report" for m in reliafy.models.list())
    ds = reliafy.data.upload("Bearings", csv="hours,failed\n120,1\n340,1\n510,0\n700,1")
    assert ds["n_rows"] == 4
    plan = reliafy.strategy.optimal_replacement("weibull", [1200, 2.5], planned_cost=100, unplanned_cost=1000)
    assert plan["optimal_time"] > 0
    assert reliafy.call("list", "models")["life_models"]


def test_cli_login_tools_and_generic_commands(server, capsys, monkeypatch):
    monkeypatch.delenv("RELIAFY_TOKEN")
    code, out, _ = run(capsys, "login", "--token", server["token"])
    assert code == 0 and "Signed in" in out
    cfg = json.load(open(os.path.join(os.environ["RELIAFY_CONFIG_DIR"], "config.json")))
    assert cfg["token"] == server["token"]
    assert oct(os.stat(os.path.join(os.environ["RELIAFY_CONFIG_DIR"], "config.json")).st_mode)[-3:] == "600"

    code, out, _ = run(capsys, "tools")
    assert code == 0 and "analyse" in out and "fit(" in out and "API/CLI only" in out
    code, out, _ = run(capsys, "analyse", "optimal_replacement", "--distribution-id", "weibull",
                       "--params", json.dumps(WEIBULL), "--planned-cost", "100", "--unplanned-cost", "1000",
                       "--json")
    assert code == 0 and json.loads(out)["optimal_time"] > 0
    code, out, _ = run(capsys, "analyse", "fit", "--data", "120,340,510,700,980",
                       "--censored", "0,0,1,0,0")
    assert code == 0 and "distribution: " in out
    code, _, err = run(capsys, "life_data_analysis", "fit", "--data", "120,340,510,700,980")
    assert code == 2 and "reliafy tools" in err  # the earlier names are gone
    code, out, _ = run(capsys, "guide", "--topic", "units")
    assert code == 0 and "unit" in out
    code, out, _ = run(capsys, "models", "list")
    assert code == 0
    with pytest.raises(SystemExit):
        run(capsys, "analyse", "optimal_replacement", "--help")
    assert "--planned-cost" in capsys.readouterr().out
    code, _, err = run(capsys, "get", "model", "--id", "nope")
    assert code == 1 and "Model not found" in err
    code, _, err = run(capsys, "nosuch")
    assert code == 2 and "reliafy tools" in err
    code, out, _ = run(capsys, "logout")
    assert code == 0 and not os.path.exists(os.path.join(os.environ["RELIAFY_CONFIG_DIR"], "config.json"))


def test_cli_and_client_search_the_library(server, capsys):
    code, out, _ = run(capsys, "list", "library", "--query", "motor-driven pump fails to start")
    assert code == 0 and "total: 4" in out and "results (4):" in out and "nrc-inl-2020:mdp-fts-ns" in out
    code, out, _ = run(capsys, "get", "library_record", "--id", "nrc-inl-2020:mdp-fts-ns", "--json")
    rec = json.loads(out)["record"]
    assert code == 0 and rec["licence"]["id"] == "us-government-work" and rec["citation"]["table"] == "Table 1"
    code, out, _ = run(capsys, "list", "library_sources")
    assert code == 0 and "total_records: 605" in out
    code, out, _ = run(capsys, "get", "library_record", "--id", "mil-hdbk-217f-n2:9-1-rc-11", "--environment", "GF",
                       "--json")
    model = json.loads(out)["block_model"]
    assert code == 0 and model["environment"]["code"] == "GF" and abs(model["failure_rate"] - 6.8e-9) < 1e-15
    code, _, err = run(capsys, "get", "library_record", "--id", "nope")
    assert code == 1 and "not found" in err
    found = Client().call("list", "library", query="check valve", record_kind="rate", page_size=2)
    assert found["total"] == 5 and len(found["results"]) == 2
    code, out, _ = run(capsys, "list", "library", "--query", "check valve", "--record-kind", "rate")
    assert code == 0 and "total: 5" in out


def test_cli_fit_upload_import_push_ingest(server, capsys):
    tmp = server["tmp"]
    data = tmp / "bearings.csv"
    data.write_text("hours,failed\n120,1\n340,1\n510,0\n700,1\n980,1\n")
    code, _, err = run(capsys, "fit", str(data), "--dist", "weibull")
    assert code == 1 and "--censor-column failed" in err  # never guesses a flag's meaning
    code, out, _ = run(capsys, "fit", str(data), "--dist", "weibull", "--censor-column", "failed", "--c-invert",
                       "--json")
    assert code == 0 and json.loads(out)["censoring"]["n_failed"] == 4

    code, out, _ = run(capsys, "upload", str(data), "--name", "Bearings", "--json")
    assert code == 0 and json.loads(out)["n_rows"] == 5
    dataset_id = json.loads(out)["id"]
    assert json.loads(out)["reading"]["source"] == "guessed"
    # The reading named on the command line: kept, not guessed.
    code, out, _ = run(capsys, "upload", str(data), "--name", "Bearings read", "--x-col", "hours",
                       "--z-cols", "", "--unit", "hours", "--json")
    assert code == 0 and json.loads(out)["reading"]["source"] == "saved", out
    assert json.loads(out)["reading"]["x"] == "hours"
    # The same command adds a file as a dataset's measurements (its readings).
    wear = tmp / "wear.csv"
    wear.write_text("unit,hours,wear\nB1,100,0.2\nB1,200,0.5\nB2,100,0.1\n")
    code, out, _ = run(capsys, "upload", str(wear), "--measurements-for", dataset_id, "--json")
    assert code == 0 and json.loads(out)["measurements"]["n_rows"] == 3, out
    assert Client().get("dataset", dataset_id, part="measurements")["row_count"] == 3

    dft = tmp / "sys.dft"
    dft.write_text('toplevel "Sys";\n"Sys" and "A" "B";\n"A" lambda=0.001;\n"B" lambda=0.002;\n')
    code, out, _ = run(capsys, "import", "rbd", str(dft), "--name", "From DFT", "--json")
    assert code == 0 and json.loads(out)["diagrams"][0]["name"] == "From DFT"
    # ANA-API-02: the same file as a fault tree, straight from `reliafy import`.
    code, out, _ = run(capsys, "import", "rbd", str(dft), "--name", "DFT tree", "--as-fault-tree", "--json")
    assert code == 0 and json.loads(out)["fault_trees"][0]["name"] == "DFT tree", out

    model = tmp / "model.json"
    model.write_text(json.dumps({"distribution": "weibull", "params": [{"value": 1200}, {"value": 2.5}]}))
    code, out, _ = run(capsys, "push", str(model), "--name", "Pushed", "--json")
    assert code == 0 and json.loads(out)["url"].startswith(server["base"])

    readings = tmp / "readings.csv"
    readings.write_text("tag,value\nPT-1,3.2\n")
    code, out, _ = run(capsys, "ingest", "readings", str(readings), "--json")
    assert code == 0 and json.loads(out)["unknown_tags"] == {"PT-1": 1}
    code, _, err = run(capsys, "ingest", "usage", str(readings))
    assert code == 1 and "--fleet" in err

    # A signal channel's snapshot, from a JSON file (Maintenance: tool call, then the ingest push).
    code, out, _ = run(capsys, "maintenance", "positions.create", "--name", "Pump", "--json")
    assert code == 0
    code, out, _ = run(capsys, "maintenance", "signals.add_channel", "--position-id", json.loads(out)["id"],
                       "--name", "Discharge", "--unit", "kPa", "--tag", "pump.p", "--json")
    assert code == 0 and json.loads(out)["tag"] == "pump.p"
    snap = tmp / "snap.json"
    snap.write_text(json.dumps({"tag": "pump.p", "time": "2026-11-03T10:00:00Z", "value": 190}))
    code, out, _ = run(capsys, "ingest", "snapshot", str(snap), "--json")
    assert code == 0 and json.loads(out)["stored"] == 1
    code, out, _ = run(capsys, "ingest", "snapshot", str(snap), "--json")
    assert code == 0 and json.loads(out)["duplicates"] == 1


def test_cli_and_client_push_history(server, capsys):
    tmp = server["tmp"]
    sheet = tmp / "history.csv"
    sheet.write_text("Position,External id,Item,Fitted,Removed,Failed\n"
                     "Mill > Fan,00021,Howden 21,2020-01-02,2024-05-06,yes\nMill > Fan,00022,Howden 22,2024-05-07,,\n")
    code, out, _ = run(capsys, "ingest", "history", str(sheet), "--dry-run", "--json")
    assert code == 0 and json.loads(out)["dry_run"] and json.loads(out)["new"] == 2, out
    code, out, _ = run(capsys, "ingest", "history", str(sheet), "--json")
    assert code == 0 and json.loads(out)["new"] == 2 and json.loads(out)["failures"] == 1, out
    code, out, _ = run(capsys, "ingest", "history", str(sheet), "--json")
    assert code == 0 and json.loads(out)["already_there"] == 2 and json.loads(out)["new"] == 0

    rows = [{"position": "Mill > Pump", "external_id": "31", "item": "KSB 80", "fitted": "2021-03-01"}]
    as_json = tmp / "history.json"
    as_json.write_text(json.dumps({"rows": rows}))
    code, out, _ = run(capsys, "ingest", "history", str(as_json), "--dry-run", "--json")
    assert code == 0 and json.loads(out)["new"] == 1 and json.loads(out)["dry_run"]
    rf = Client()
    assert rf.push_history(rows)["new"] == 1 and rf.push_history(rows)["already_there"] == 1
    mapping = {"columns": {"position": "Where", "external_id": "Number", "item": "What", "fitted": "When"},
               "date_format": "day_first"}
    ours = "Where,Number,What,When\nMill > Pump,31,KSB 80,01/03/2021\n"
    assert rf.push_history(csv=ours, profile=mapping)["already_there"] == 1
    with pytest.raises(Exception) as err:
        rf.push_history([{**rows[0], "external_id": ""}])
    assert err.value.status == 422 and err.value.body["problems"][0]["column"] == "external_id"
    code, _, err = run(capsys, "ingest", "history", str(sheet), "--profile", "Nope")
    assert code == 1 and "Nope" in err


def _jpeg() -> bytes:
    img = Image.new("RGB", (64, 48), (200, 30, 30))
    exif = Image.Exif()
    exif[0x010F] = "PhoneCo"
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif)
    return buf.getvalue()


def test_cli_photo_add(server, capsys):
    tmp = server["tmp"]
    rf = Client()
    pid = rf.call("maintenance", "positions.create", name="Pump A")["id"]
    (tmp / "a.jpg").write_bytes(_jpeg())
    (tmp / "b.jpg").write_bytes(_jpeg())
    buf = io.BytesIO()
    Image.new("RGB", (32, 32)).save(buf, "PNG")
    (tmp / "c.png").write_bytes(buf.getvalue())
    code, out, _ = run(capsys, "photo", "add", str(tmp / "*.jpg"), str(tmp / "c.png"), "--to", pid,
                       "--caption", "Front")
    assert code == 0 and "3 of 3 added" in out, out
    (tmp / "bad.jpg").write_bytes(b"not an image")
    code, out, _ = run(capsys, "photo", "add", str(tmp / "a.jpg"), str(tmp / "bad.jpg"), "--to", pid, "--json")
    rows = json.loads(out)
    assert code == 1 and [r["ok"] for r in rows] == [True, False] and "photo" in rows[1]["detail"]
    detail = rf.call("maintenance", "get.position", id=pid)
    assert len(detail["photos"]) == 4


def test_cli_photo_heic_link_and_move(server, capsys):
    import pillow_heif

    tmp = server["tmp"]
    rf = Client()
    a = rf.call("maintenance", "positions.create", name="Pump A")["id"]
    b = rf.call("maintenance", "positions.create", name="Pump B")["id"]
    buf = io.BytesIO()
    pillow_heif.from_pillow(Image.new("RGB", (64, 48), (10, 120, 200))).save(buf, quality=80)
    (tmp / "IMG_0001.HEIC").write_bytes(buf.getvalue())
    code, out, _ = run(capsys, "photo", "add", str(tmp / "IMG_0001.HEIC"), "--to", a, "--json")
    assert code == 0, out
    photo_id = json.loads(out)[0]["photo_id"]
    code, out, _ = run(capsys, "photo", "link", photo_id, "--to", b, "--json")
    assert code == 0 and json.loads(out)[0]["on"] == "Pump A, Pump B"
    code, out, _ = run(capsys, "photo", "unlink", photo_id, "--from", a, "--json")
    assert code == 0 and json.loads(out)[0]["on"] == "Pump B"
    code, out, err = run(capsys, "photo", "unlink", photo_id, "--from", b)
    assert code == 1 and "only place" in err
    code, out, _ = run(capsys, "photo", "move", photo_id, "--to", a)
    assert code == 0 and "Pump A" in out
    assert rf.call("maintenance", "get.position", id=b)["photos"] == []
    code, _, err = run(capsys, "photo", "link", photo_id)
    assert code == 1 and "--to" in err


def test_cli_moves_rcm_between_positions(server, capsys):
    """The move actions over the REST API from the client and the command line."""
    rf = Client()
    a = rf.call("maintenance", "positions.create", name="Pump A")["id"]
    b = rf.call("maintenance", "positions.create", name="Pump B")["id"]
    fn = rf.call("maintenance", "failure_modes.add_function", position_id=a, text="Pump water")["id"]
    ff = rf.call("maintenance", "failure_modes.add_functional_failure", function_id=fn, text="No flow")["id"]
    mode = rf.call("maintenance", "failure_modes.add", position_id=a, text="Seal leaks", functional_failure_id=ff)
    task = rf.call("maintenance", "tasks.create", position_id=a, name="Grease", interval=3)["id"]

    code, out, _ = run(capsys, "maintenance", "failure_modes.move_function", "--function-id", fn,
                       "--position-id", b, "--json")
    assert code == 0 and json.loads(out)["failure_modes_moved"] == 1
    code, out, _ = run(capsys, "maintenance", "failure_modes.move", "--failure-mode-id", mode["id"],
                       "--position-id", a, "--json")
    assert code == 0 and json.loads(out)["position_id"] == a
    code, out, _ = run(capsys, "maintenance", "tasks.move", "--task-id", task, "--position-id", b, "--json")
    assert code == 0 and json.loads(out)["id"] == task
    code, _, err = run(capsys, "maintenance", "tasks.move", "--task-id", task, "--position-id", b)
    assert code == 1 and "already on Pump B" in err
    assert rf.call("maintenance", "get.rcm", id=a, scope="this")["positions"][0]["unassigned"][0]["id"] == mode["id"]


def test_cli_has_no_sample_product_actions(server, capsys):
    """No ready-made product from the command line: the sample product's and the sample truck's actions are
    gone (no alias)."""
    for action in ("products.add_sample", "positions.add_sample_truck"):
        code, _, _ = run(capsys, "maintenance", action, "--json")
        assert code != 0, action


def test_cli_and_client_add_a_worksheet_to_a_position(server, capsys):
    """An FMEA / RCM worksheet (CSV here) onto a position: the command, then the
    client's import_excel, which adds nothing the second time."""
    rf = Client()
    pid = rf.call("maintenance", "positions.create", name="Conveyor C-2")["id"]
    sheet = server["tmp"] / "conveyor.csv"
    sheet.write_text("Function,Functional failure,Failure mode,Task type,Proposed task,Interval,Unit\n"
                     "Move grain,Moves no grain,Belt torn,On-condition,Walk the belt,1,weeks\n"
                     ",,Drive bearing seizes,Fixed interval,Replace bearings,12,months\n")
    code, out, _ = run(capsys, "import", "excel", str(sheet), "--target", "rcm", "--position", pid, "--json")
    body = json.loads(out)
    assert code == 0 and body["written"] and body["counts"]["modes"] == 2 and body["counts"]["tasks"] == 2
    again = rf.import_excel(str(sheet), target="rcm", position_id=pid)
    assert again["counts"]["modes"] == 0 and again["counts"]["modes_existing"] == 2
    rcm = rf.call("maintenance", "get.rcm", id=pid, scope="this")["positions"][0]
    assert [x["text"] for x in rcm["functions"][0]["failures"][0]["modes"]] == ["Belt torn", "Drive bearing seizes"]


def test_cli_sets_and_clears_a_positions_operating_context(server, capsys):
    rf = Client()
    pid = rf.call("maintenance", "positions.create", name="Fan 3", operating_context="Dusty; runs on demand.")["id"]
    assert rf.call("maintenance", "get.position", id=pid)["operating_context"] == "Dusty; runs on demand."
    code, out, _ = run(capsys, "maintenance", "positions.update", "--position-id", pid,
                       "--operating-context", "Indoors, 8 hours a day.", "--json")
    assert code == 0 and json.loads(out)["operating_context"] == "Indoors, 8 hours a day."
    code, out, _ = run(capsys, "maintenance", "positions.update", "--position-id", pid, "--operating-context", "",
                       "--json")
    assert code == 0 and json.loads(out)["operating_context"] == ""


def test_cli_sets_a_functions_notes_and_working_from_a_file(server, capsys):
    rf = Client()
    pid = rf.call("maintenance", "positions.create", name="Tank")["id"]
    fn = rf.call("maintenance", "failure_modes.add_function", position_id=pid, text="Hold water")["id"]
    working = server["tmp"] / "working.md"
    working.write_text("## Sizing\n\n| Days | kL |\n|---|---|\n| 2 | 10 |\n", encoding="utf-8")
    code, out, _ = run(capsys, "maintenance", "failure_modes.update_function", "--function_id", fn,
                       "--notes", f"@{working}", "--json")
    assert code == 0 and json.loads(out)["notes"] == working.read_text().strip()
    code, out, _ = run(capsys, "maintenance", "get.function", "--id", fn, "--json")
    assert code == 0 and json.loads(out)["notes"].startswith("## Sizing")
    # The old flag (deprecated) still works: it adds to the notes.
    code, out, _ = run(capsys, "maintenance", "failure_modes.update_function", "--function-id", fn,
                       "--standard-basis", "35 kL / 6 h", "--json")
    assert code == 0 and json.loads(out)["notes"].endswith("Working\n\n35 kL / 6 h")
    code, out, _ = run(capsys, "maintenance", "failure_modes.update_function", "--function-id", fn,
                       "--notes", "", "--json")
    assert code == 0 and json.loads(out)["has_basis"] is False


def test_cli_document_add_and_get(server, capsys):
    from backend.tests.test_maintenance_documents import pdf

    tmp = server["tmp"]
    rf = Client()
    pid = rf.call("maintenance", "positions.create", name="Pump A", position_class="Pump")["id"]
    (tmp / "Pump manual.pdf").write_bytes(pdf())
    (tmp / "notes.pdf").write_bytes(b"<html>not a pdf</html>")
    code, out, _ = run(capsys, "document", "add", str(tmp / "Pump manual.pdf"), str(tmp / "notes.pdf"),
                       "--to", pid, "--kind", "manual", "--json")
    rows = json.loads(out)
    assert code == 1 and [r["ok"] for r in rows] == [True, False] and "isn't a PDF" in rows[1]["detail"]
    code, out, _ = run(capsys, "document", "add", str(tmp / "Pump manual.pdf"), "--class", "Pump",
                       "--title", "Pump datasheet", "--kind", "datasheet")
    assert code == 0 and "1 of 1 added" in out, out
    docs = rf.call("maintenance", "get.position", id=pid)["documents"]
    assert [(d["title"], d["kind"], d["stored"]) for d in docs] == [("Pump manual", "manual", True)]

    code, out, _ = run(capsys, "document", "get", docs[0]["id"], "-o", str(tmp / "copy.pdf"), "--json")
    assert code == 0 and json.loads(out)["saved_to"] == str(tmp / "copy.pdf")
    assert (tmp / "copy.pdf").read_bytes() == pdf()
    code, _, err = run(capsys, "document", "add", str(tmp / "Pump manual.pdf"))
    assert code == 1 and "--to" in err
    linked = rf.call("maintenance", "attachments.add_document", url="https://example.com/a.pdf", target_id=pid)
    code, _, err = run(capsys, "document", "get", linked["id"])
    assert code == 1 and "a link" in err


def test_cli_and_client_apply_a_batch_of_maintenance_changes(server, capsys):
    """reliafy apply FILE: a dry run, then --run (writing the undo file beside it);
    the generic maintenance apply command and Client.apply do the same."""
    rf = Client()
    system = rf.call("maintenance", "positions.create", name="Boiler feed")["id"]
    ops = [{"ref": "p", "do": "positions.create", "args": {"name": "Feed pump A", "parent_id": system}},
           {"ref": "f", "do": "failure_modes.add_function", "args": {"position_id": "@p", "text": "Deliver feed"}},
           {"ref": "ff", "do": "failure_modes.add_functional_failure", "args": {"function_id": "@f", "text": "No flow"}},
           {"ref": "m", "do": "failure_modes.add", "args": {"position_id": "@p", "functional_failure_id": "@ff",
                                                           "text": "Bearing worn"}},
           {"do": "failure_modes.decide", "args": {"failure_mode_id": "@m", "consequence": "operational", "decision": {
               "outcome": "on_condition", "task": "Vibration check", "interval": 3, "interval_unit": "months"}}}]
    path = server["tmp"] / "pump.json"
    path.write_text(json.dumps({"operations": ops}))
    code, out, _ = run(capsys, "apply", str(path))
    assert code == 0 and "dry_run: true" in out and "would_apply: 5" in out and "results (5):" in out
    assert rf.call("maintenance", "get.position", id=system)["children"] == []
    code, out, _ = run(capsys, "apply", str(path), "--run", "--key", "pump-a")
    assert code == 0 and "applied: 5" in out and "To undo it: reliafy apply" in out
    undo = json.loads((server["tmp"] / "pump.undo.json").read_text())["operations"]
    assert [u["do"] for u in undo] == ["failure_modes.retire", "failure_modes.remove_functional_failure",
                                       "failure_modes.remove_function", "positions.retire"]
    pump = rf.call("maintenance", "get.position", id=system)["children"][0]
    assert pump["name"] == "Feed pump A"
    assert [t["name"] for t in rf.call("maintenance", "get.position", id=pump["id"])["tasks"]] == ["Vibration check"]
    # The generic command, straight from the spec; and the client's shortcut.
    code, out, _ = run(capsys, "maintenance", "apply", "--operations", json.dumps(
        [{"do": "tasks.create", "args": {"position_id": pump["id"], "name": "Grease", "interval": 1}}]),
        "--dry-run", "false", "--json")
    assert code == 0 and json.loads(out)["applied"] == 1
    again = rf.apply(ops, idempotency_key="pump-a")
    assert again["replayed"] is True
    code, out, err = run(capsys, "apply", str(server["tmp"] / "pump.undo.json"))
    assert code == 0 and "would_apply: 4" in out
    bad = server["tmp"] / "bad.json"
    bad.write_text(json.dumps([{"do": "rockets.launch", "args": {}}]))
    code, _, err = run(capsys, "apply", str(bad))
    assert code == 1 and "no write action" in err


class _OldServer(BaseHTTPRequestHandler):
    """A Reliafy server from before the tools API: FastAPI's plain 404."""

    def _answer(self):
        body = b'{"detail":"Not Found"}'
        self.send_response(404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = _answer

    def log_message(self, *args):
        pass


def test_an_older_server_is_said_plainly(capsys, monkeypatch, tmp_path):
    httpd = HTTPServer(("127.0.0.1", 0), _OldServer)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    monkeypatch.setenv("RELIAFY_CONFIG_DIR", str(tmp_path))
    try:
        with pytest.raises(ServerTooOld) as err:
            Client(token="rlf_x", base_url=base).call("list", "models")
        assert "tools API" in str(err.value) and "0.2 functions" in str(err.value)
        code, _, out = run(capsys, "--base-url", base, "--token", "rlf_x", "tools")
        assert code == 1 and "tools API" in out
    finally:
        httpd.shutdown()


def test_fault_trees_over_rest_and_the_cli(server, capsys):
    """Fault trees built by hand have their REST twins and CLI commands, like every action."""
    rf = Client()
    nodes = [{"id": "top", "type": "gate", "gate": "or", "label": "No flow", "inputs": ["a", "b"]},
             {"id": "a", "type": "event", "label": "Pump A", "probability": 0.1},
             {"id": "b", "type": "event", "label": "Pump B", "probability": 0.2}]
    saved = rf.call("change", "fault_tree_save", name="Flow", nodes=nodes)
    assert "/api/v1/analyse/fault_tree" in rf.spec()["paths"]
    code, out, _ = run(capsys, "analyse", "fault_tree", "--fault-tree-id", saved["id"], "--json")
    assert code == 0 and abs(json.loads(out)["top_event_probability"] - 0.28) < 1e-12
    code, out, _ = run(capsys, "list", "fault_trees", "--json")
    assert code == 0 and saved["id"] in out


def test_cli_capture(server, capsys, monkeypatch):
    """A field report from the command line: notes, a photo and a sound recording
    sent in pieces; run again with the same id, nothing arrives twice."""
    from backend.maintenance import captures
    from backend.tests.test_maintenance_captures import m4a

    tmp = server["tmp"]
    monkeypatch.setattr(maintenance_runtime, "_capture_store", captures.FileCaptureStore(str(tmp / "captures")))
    monkeypatch.setattr(captures, "CHUNK_BYTES", 700)  # several pieces each
    rf = Client()
    pid = rf.call("maintenance", "positions.create", name="Pump A")["id"]
    (tmp / "notes.txt").write_text("Bearing is loud on the drive end.")
    (tmp / "a.jpg").write_bytes(_jpeg())
    (tmp / "noise.m4a").write_bytes(m4a(seconds=9, size=2500))
    rid = "0123456789abcdef0123456789abcdef"
    argv = ("capture", "new", str(tmp / "notes.txt"), str(tmp / "a.jpg"), str(tmp / "noise.m4a"), "--about", pid,
            "--id", rid)
    code, out, _ = run(capsys, *argv)
    assert code == 0 and "Field report 1" in out and "1 photos, 1 sound" in out, out
    code, out, _ = run(capsys, *argv, "--json")  # interrupted and run again: the same report, nothing doubled
    report = json.loads(out)
    assert report["id"] == rid and report["counts"] == {"photo": 1, "audio": 1, "file": 0} and report["complete"]
    assert report["notes"] == "Bearing is loud on the drive end." and report["about"][0]["id"] == pid
    code, out, _ = run(capsys, "capture", "list", "--status", "new", "--mine")
    assert code == 0 and rid in out and "Pump A" in out
    sound = next(m for m in report["media"] if m["kind"] == "audio")
    assert sound["duration_s"] == 9 and sound["name"] == "noise.m4a"
    code, out, _ = run(capsys, "capture", "download", rid, sound["id"], "-o", str(tmp / "back.m4a"))
    assert code == 0 and (tmp / "back.m4a").read_bytes() == (tmp / "noise.m4a").read_bytes()
    code, out, _ = run(capsys, "capture", "status", rid, "--status", "done", "--note", "Job opened", "--json")
    assert json.loads(out)["status"] == "done"
    code, out, _ = run(capsys, "capture", "keep", rid, "--json")
    assert json.loads(out)["keep"] is True
    code, out, _ = run(capsys, "capture", "delete", rid, "--json")
    assert json.loads(out)["expired"] == rid
    code, _, err = run(capsys, "capture", "get")
    assert code != 0 and "one report id" in err
    (tmp / "clip.xyz").write_bytes(b"?")
    with pytest.raises(Exception, match="Can't tell"):
        rf.add_capture_media(rid, str(tmp / "clip.xyz"))


def test_cli_and_client_upload_typed_lives(server, capsys):
    code, out, _ = run(capsys, "upload", "--notation", "120, 310, [400, 450], 1000+", "--name", "Typed",
                       "--unit", "hours", "--json")
    assert code == 0, out
    got = json.loads(out)
    assert got["n_rows"] == 4 and got["columns"] == ["xl", "xr", "c"] and "1 in a window" in got["read_as"]
    code, _, err = run(capsys, "upload", "--notation", "10, 20")
    assert code == 1 and "--unit" in err
    code, _, err = run(capsys, "upload")
    assert code == 1 and "--notation" in err
    made = Client().upload_notation("P1: 120, 310, 1000+", name="Pump", unit="hours")
    assert made["columns"] == ["i", "x", "c"]


def test_cli_uploads_a_warranty_table(server, capsys, tmp_path):
    table = tmp_path / "returns.csv"
    table.write_text("Shipment,Shipped,Jun,Jul,Aug\nJun,100,3,3,5\nJul,140,,2,4\nAug,150,,,4\n")
    code, out, _ = run(capsys, "upload", str(table), "--layout", "warranty", "--name", "Returns",
                       "--unit", "months", "--json")
    assert code == 0, out
    got = json.loads(out)
    assert got["columns"] == ["xl", "xr", "c", "n"] and got["read_as"].startswith("3 shipments, 390 units")
    code, _, err = run(capsys, "upload", str(table), "--layout", "warranty", "--name", "Returns")
    assert code == 1 and "--unit" in err


def test_cli_and_client_make_a_sortie_once(server, capsys):
    """reliafy mission create | list | get: a phased mission on a position, made once however often
    it's re-run, then its answers."""
    rf = Client()
    pos = rf.call("maintenance", "positions.create", name="Power module")["id"]
    model = rf.call("change", "model_save", name="Generator", distribution="weibull", params=WEIBULL)
    rf.call("maintenance", "models.link", position_id=pos, model_id=model["model_id"])
    argv = ["mission", "create", "--position", pos, "--name", "10 flight-hour sortie", "--length", "10",
            "--hours-called", "flight hours", "--phase", "Take-off:0.2", "--phase", "Transit:2",
            "--phase", "Survey:5.6", "--phase", "Return:2", "--phase", "Landing:0.2"]
    code, out, err = run(capsys, *argv)
    assert code == 0, err
    assert "Made “10 flight-hour sortie”" in out and "5 phases, 10 flight hours in all." in out and "tab=missions" in out
    code, out, err = run(capsys, *argv)
    assert code == 0 and "Changed “10 flight-hour sortie”" in out
    code, out, _ = run(capsys, "mission", "list", "--position", pos, "--json")
    rows = [x for row in json.loads(out)["links"] for x in row["missions"]]
    assert [x["name"] for x in rows] == ["10 flight-hour sortie"]
    [rbd_id] = [row["rbd"]["id"] for row in json.loads(out)["links"] if row["rbd"]["mission_rbd"]]
    assert rf.missions(pos)["links"]
    code, out, err = run(capsys, "mission", "get", rbd_id)
    assert code == 0, err
    assert "name: 10 flight-hour sortie" in out and "phases (5):" in out and "Survey" in out
    assert rf.mission_answers(rbd_id)["phases"][2]["name"] == "Survey"
    code, _, err = run(capsys, "mission", "create", "--position", pos, "--phase", "Take-off")
    assert code == 1 and "NAME:DURATION" in err


def test_cli_fit_names_blank_and_text_cells_instead_of_crashing(tmp_path):
    """DSC: `reliafy fit` on a local CSV with blank or "n/a" cells crashed with a ValueError; it now names
    the rows, as the server does (#1453). A wholly blank row is still no unit."""
    data = tmp_path / "lives.csv"
    data.write_text("hours,c\n120,0\n,0\nn/a,1\n510,1\n,\n700,x\n")
    with pytest.raises(cli.ReliafyError) as err:
        cli._read_lives(str(data), None, None, None)
    text = str(err.value)
    assert "2 rows have no number in 'hours': row 2 (blank), row 3 ('n/a')." in text
    assert "One row has no usable value in 'c': row 6 ('x')." in text
    assert "row 5" not in text  # the wholly blank row
    # The time column is still found with a bad cell in it, and clean rows read as before.
    clean = tmp_path / "clean.csv"
    clean.write_text("unit,hours,c,n\nA,120,0,2\nB,340,1,\n")
    assert cli._read_lives(str(clean), None, None, "n")[:3] == ([120.0, 340.0], [0, 1], [2, 1])


class _Refuses(BaseHTTPRequestHandler):
    def _no(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        body = json.dumps({"detail": "Invalid, expired or revoked token."}).encode()
        self.send_response(401)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = _no

    def log_message(self, *args):  # noqa: D401 - quiet
        pass


def test_a_401_names_the_server_and_where_the_token_came_from(capsys, monkeypatch, tmp_path):
    """DSC-J08: a token saved for another server gave a bare 401. The error now names the server and
    the token's source (option, environment variable or config file path), never the token."""
    from reliafy import ReliafyError
    from reliafy import config as rconfig

    httpd = HTTPServer(("127.0.0.1", 0), _Refuses)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    secret = "rlf_saved_secret_123"
    monkeypatch.setenv("RELIAFY_CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("RELIAFY_TOKEN", raising=False)
    monkeypatch.delenv("RELIAFY_BASE_URL", raising=False)
    path = rconfig.save({"token": secret, "base_url": "https://reliafy.com"})
    try:
        with pytest.raises(ReliafyError) as err:
            Client(base_url=base).request("GET", "/api/v1/account")
        text = str(err.value)
        assert f"Server: {base}" in text and f"the config file {path}" in text
        assert "saved for https://reliafy.com" in text and secret not in text
        monkeypatch.setenv("RELIAFY_TOKEN", "rlf_env_secret")
        with pytest.raises(ReliafyError) as err:
            Client(base_url=base).request("GET", "/api/v1/account")
        assert "RELIAFY_TOKEN environment variable" in str(err.value) and "rlf_env_secret" not in str(err.value)
        code, out, errtext = run(capsys, "--base-url", base, "--token", "rlf_flag_secret", "call", "get", "account")
        assert code != 0 and "Token from the --token option" in out + errtext
        assert "rlf_flag_secret" not in out + errtext
    finally:
        httpd.shutdown()
