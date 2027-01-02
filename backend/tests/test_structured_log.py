"""Structured logs and the diagnostic bundle carry no data: the redaction
layer, the formatter, and an end-to-end fit error."""

import io
import json
import logging
import re
import zipfile
from pathlib import Path

import mongomock
import pytest

from backend import structured_log as sl

SECRETS = [
    "ada.lovelace@example.org", "rlf_AbCdEf123456ghIJKL", "sk-ant-api03-ZZZZZZZZZZZZ1234",
    "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.abc123def456", "3f9a1c0e8b7d6a5f4e3d2c1b0a9f8e7d",
    "password=hunter2hunter2", "mongodb://admin:Sup3rS3cret@db.internal:27017/reliafy",
    "1234.5678", "98765432", "6.02e23",
]


def test_redact_drops_keys_not_on_the_allow_list():
    out = sl.redact({"event": "ok", "dataset_name": "Pump bearings", "locals": {"x": 1},
                     "body": "a,b\n1,2", "columns": ["serial"], "query": "?name=x"})
    assert out == {"event": "ok"}


@pytest.mark.parametrize("secret", SECRETS)
def test_redact_scrubs_secrets_and_numbers_from_every_string(secret):
    record = {"event": f"something about {secret} happened", "route": f"/api/x/{secret}",
              "error_message": secret, "where": secret, "logger": f"x {secret}"}
    text = json.dumps(sl.redact(record))
    assert secret not in text
    # Nor a recognisable piece of it.
    for piece in re.findall(r"[A-Za-z0-9]{6,}", secret):
        if piece not in ("password", "mongodb", "example", "internal", "reliafy", "something"):
            assert piece not in text, piece


def test_shaped_fields_keep_only_their_own_shape():
    good = {"ts": "2026-11-30T01:02:03.456Z", "version": "20261130-abc", "surpyval": "0.29",
            "request_id": "0123456789ab", "user": "u_0123456789ab", "error_id": "E-7F3K2",
            "error_code": "XABC123", "level": "ERROR", "method": "POST", "status": 500, "duration_ms": 12.34}
    assert sl.redact(good) == {**good, "duration_ms": 12.3}
    bad = {"ts": "ada@example.org", "user": "ada@example.org", "error_id": "E-7F3K2 ada", "status": "500",
           "version": "1.0 user=ada@example.org"}
    assert sl.redact(bad) == {}


def test_traceback_frames_keep_file_line_function_only():
    out = sl.redact({"traceback": [{"file": "backend/fitting.py", "line": 12, "function": "fit",
                                    "locals": {"df": "secret rows"}, "code": "x = 3.25"}]})
    assert out == {"traceback": [{"file": "backend/fitting.py", "line": 12, "function": "fit"}]}


def _line(record) -> dict:
    return json.loads(sl.JsonFormatter().format(record))


def test_formatter_writes_the_template_never_the_arguments():
    rec = logging.LogRecord("backend.x", logging.WARNING, __file__, 1,
                            "Fit refused: mapping=%s for %s", ({"x": "Hours_to_failure"}, "bob@example.org"), None)
    line = _line(rec)
    assert line["event"] == "Fit refused: mapping=%s for %s"
    dumped = json.dumps(line)
    assert "Hours_to_failure" not in dumped and "bob@example.org" not in dumped
    assert line["level"] == "WARNING" and line["logger"] == "backend.x"
    assert re.match(r"^\d{4}-\d{2}-\d{2}T.*Z$", line["ts"])


def test_an_exception_message_is_never_written():
    try:
        raise ValueError("x contains 3.2 at Pump_A17_serial")
    except ValueError:
        import sys

        rec = logging.LogRecord("backend.x", logging.ERROR, __file__, 1, "boom", (), sys.exc_info())
    line = _line(rec)
    assert line["error_type"] == "ValueError"
    assert re.match(r"^X[0-9A-F]{6}$", line["error_code"])
    assert "error_message" not in line
    assert line["traceback"][-1]["function"] == "test_an_exception_message_is_never_written"
    assert "Pump_A17" not in json.dumps(line)


def test_debug_goes_through_the_same_redaction():
    rec = logging.LogRecord("backend.x", logging.DEBUG, __file__, 1, "row %s", ("3.14159, ada@example.org",), None)
    dumped = json.dumps(_line(rec))
    assert "3.14159" not in dumped and "ada@example.org" not in dumped


def test_error_ids_look_like_references():
    ids = {sl.new_error_id() for _ in range(50)}
    assert all(re.match(r"^E-[0-9A-HJKMNP-TV-Z]{5}$", i) for i in ids) and len(ids) > 45


def test_user_hash_is_opaque_and_stable():
    a, b = sl.user_hash("lu_abc"), sl.user_hash("lu_abc")
    assert a == b and a.startswith("u_") and "abc" not in a


def test_every_log_call_passes_its_message_as_written_in_the_code():
    """The formatter writes only templates, so a call that builds its message
    first (an f-string, .format, a variable) would put data in the log."""
    import ast

    root = Path(__file__).resolve().parents[1]
    levels = {"debug", "info", "warning", "error", "exception", "critical", "log"}
    offenders = []
    for p in root.rglob("*.py"):
        if "tests" in p.parts:
            continue
        for call in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr in levels
                    and re.search(r"(?i)\blog(ger)?\b|getLogger|_log(ger)?\b", ast.unparse(call.func.value))):
                continue
            args = call.args[1:] if call.func.attr == "log" else call.args
            if not (args and isinstance(args[0], ast.Constant) and isinstance(args[0].value, str)):
                offenders.append(f"{p.relative_to(root)}:{call.lineno}")
    assert offenders == []


# ---- End to end: a fit that fails on recognisable data -----------------------------------

COLUMN = "Pump_serial_QZX"
VALUES = ["1234.5678", "8765.4321", "4242.4242"]
DATASET = "Wollongbar_bearings_secret"


def test_a_fit_error_logs_its_traceback_and_id_but_none_of_the_data(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from backend import config, db, diagnostics, main
    from backend.auth import get_current_user

    log_file = tmp_path / "reliafy.log"
    monkeypatch.setenv("LOG_FILE", str(log_file))
    handler = logging.FileHandler(log_file, encoding="utf-8")
    handler.setFormatter(sl.JsonFormatter())
    root = logging.getLogger()
    root.addHandler(handler)
    old_level = root.level
    root.setLevel(logging.INFO)

    def failing_fit(distribution, df, mapping, **kwargs):
        # A library failing deep down, with data in its message (as real ones do).
        column = mapping["x"]
        raise KeyError(f"{column} has bad value {df[column].iloc[0]} in {DATASET}")

    monkeypatch.setattr(main, "fit", failing_fit)
    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(db, "_db", mongomock.MongoClient()["e2e_log"])
    monkeypatch.setattr(db, "_simulated", True)
    main.app.dependency_overrides[get_current_user] = lambda: {"uid": "user-e2e", "email": "e2e@example.org",
                                                               "name": "E2E"}
    try:
        client = TestClient(main.app)
        csv = f"{COLUMN},c\n" + "\n".join(f"{v},0" for v in VALUES) + "\n"
        r = client.post("/api/fit/Weibull", files={"file": (f"{DATASET}.csv", csv, "text/csv")},
                        data={"x": COLUMN, "c": "c"})
    finally:
        main.app.dependency_overrides.clear()
        root.removeHandler(handler)
        handler.close()
        root.setLevel(old_level)

    assert r.status_code == 500
    error_id = r.json()["error_id"]
    assert re.match(r"^E-[0-9A-Z]{5}$", error_id) and error_id in r.json()["detail"]

    text = log_file.read_text(encoding="utf-8")
    lines = [json.loads(x) for x in text.splitlines() if x.strip()]
    err = next(x for x in lines if x.get("error_id") == error_id)
    assert err["error_type"] == "KeyError" and err["level"] == "ERROR"
    assert any(f["function"] == "failing_fit" for f in err["traceback"])
    assert any(f["function"] == "fit_endpoint" and f["file"] == "backend/main.py" for f in err["traceback"])

    zipped = zipfile.ZipFile(io.BytesIO(diagnostics.build(days=1, db=mongomock.MongoClient()["e2e_log"])))
    assert set(zipped.namelist()) == {"README.txt", "summary.txt", "versions.json", "status.json", "settings.json",
                                      "health.json", "jobs.json", "logs/reliafy.log.jsonl"}
    bundle_logs = zipped.read("logs/reliafy.log.jsonl").decode()
    assert error_id in bundle_logs and "failing_fit" in bundle_logs

    everything = text + "".join(zipped.read(n).decode() for n in zipped.namelist())
    for secret in [COLUMN, DATASET, "e2e@example.org", "user-e2e", *VALUES]:
        assert secret not in everything, secret


def test_settings_in_the_bundle_mask_secrets(monkeypatch):
    from backend import diagnostics

    monkeypatch.setenv("MONGODB_URI", "mongodb://admin:Sup3rS3cret@db:27017")
    monkeypatch.setenv("SMTP_PASS", "hunter2hunter2")
    monkeypatch.setenv("LOCAL_ADMIN_PASSWORD", "the admin pw")
    monkeypatch.setenv("LOG_LEVEL", "INFO")
    out = diagnostics.settings()
    assert out["MONGODB_URI"] == "[set]" and out["SMTP_PASS"] == "[set]" and out["LOCAL_ADMIN_PASSWORD"] == "[set]"
    assert out["LOG_LEVEL"] == "INFO"
    assert "Sup3rS3cret" not in json.dumps(out)


def test_the_request_line_has_route_template_status_and_user_hash_not_the_path():
    from fastapi import Depends, FastAPI
    from fastapi.testclient import TestClient

    def who():  # a sync dependency: runs in a worker thread, like get_current_user
        sl.note_user("lu_secret_uid")
        return True

    app = FastAPI()

    @app.get("/api/models/{model_id}")
    def model(model_id: str, ok=Depends(who)):
        return {"ok": ok}

    app.add_middleware(sl.RequestLogMiddleware)
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(sl.JsonFormatter())
    sl.access_logger.addHandler(handler)
    sl.access_logger.setLevel(logging.INFO)
    try:
        r = TestClient(app).get("/api/models/Pump-A17?name=bob@example.org")
    finally:
        sl.access_logger.removeHandler(handler)
    line = json.loads(stream.getvalue().splitlines()[-1])
    assert r.headers["x-request-id"] == line["request_id"]
    assert line["route"] == "/api/models/{model_id}" and line["status"] == 200 and line["method"] == "GET"
    assert line["user"] == sl.user_hash("lu_secret_uid")
    assert "Pump-A17" not in stream.getvalue() and "bob@" not in stream.getvalue()
