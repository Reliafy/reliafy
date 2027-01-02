"""The promise an install's owner is given: whatever goes wrong, the logs and the
diagnostic bundle hold none of their data. Made-up data goes in by every route
a failure takes, things are broken on purpose, and everything written is
searched for it. The second half checks the logs still say enough to help."""

import io
import json
import logging
import warnings
import zipfile

import mongomock
import pandas as pd
import pytest
from fastapi import HTTPException

from backend import browser_errors, diagnostics, log_facts
from backend import own_words
from backend import structured_log as sl
from backend.errors import log_refusal
from backend.optional import left_out, noted

NAMES = ["Wollongbar", "QZX-P101", "Ada Lovelace", "ada@client.example", "bearing_serial", "seized at night"]
VALUES = ["1234.5", "8765.25", "417"]
SECRET = f"{' '.join(NAMES)} {' '.join(VALUES)}"


@pytest.fixture
def log(monkeypatch, tmp_path):
    """The real formatter on a real file, at DEBUG; ``log()`` gives its lines."""
    path = tmp_path / "reliafy.log"
    monkeypatch.setenv("LOG_FILE", str(path))
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(sl.JsonFormatter())
    root, level = logging.getLogger(), logging.getLogger().level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    yield lambda: [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    root.removeHandler(handler)
    root.setLevel(level)
    handler.close()


def _bundle() -> dict[str, str]:
    z = zipfile.ZipFile(io.BytesIO(diagnostics.build(days=1, db=mongomock.MongoClient()["x"])))
    return {n: z.read(n).decode() for n in z.namelist()}


def _holds_none(text: str) -> None:
    for secret in [*NAMES, *VALUES, "Wollongbar".lower()]:
        assert secret not in text, secret


def _package_log(text: str) -> None:
    """A log call made from a package's file, its message already put together."""
    code = compile("import logging\nlogging.getLogger('apackage').error(text)", "/x/site-packages/apackage/core.py", "exec")
    exec(code, {"text": text})  # noqa: S102


def _break_everything() -> None:
    ours = logging.getLogger("backend.somewhere")
    for exc in (ValueError(SECRET), HTTPException(400, SECRET), TimeoutError(SECRET), KeyError(SECRET),
                RecursionError(SECRET)):
        try:
            try:
                raise LookupError(SECRET)
            except LookupError as first:
                raise exc from first
        except Exception as caught:
            ours.exception("It failed for %s", SECRET)
            ours.warning("It failed: %s", caught)
    _package_log(SECRET)
    sl._log_warning(UserWarning(SECRET), UserWarning, "/x/site-packages/apackage/core.py", 3)
    ours.error("client-error message=%s", SECRET, extra=browser_errors.describe(
        SECRET, f"TypeError: {SECRET}\n    at {SECRET} (https://h/assets/{SECRET}.js:1:2)\n    at draw "
        f"(https://h/assets/Page-a1.js:1:2345)\n{SECRET}", f"/models/{SECRET}", SECRET, SECRET, frozenset({"models"})))
    ours.info("request", extra={"reason": f"Provide a CSV file or a dataset_id. {SECRET}"})
    ours.info("request", extra={"reason": SECRET})
    try:
        raise ValueError(f"Some fields were refused: {SECRET}")
    except ValueError as caught:
        log_refusal(caught)
        noted("somewhere.it_fell_back")
    with log_facts.step("fit", model=SECRET, life_model=SECRET, sheet=SECRET, rows=SECRET, columns=417, censored=SECRET, file=SECRET,
                        blocks_used=[SECRET], anything=SECRET):
        pass


def test_nothing_a_client_typed_or_uploaded_reaches_the_logs_or_the_bundle(log):
    with warnings.catch_warnings():
        _break_everything()
    lines = log()
    assert len(lines) >= 14
    _holds_none(json.dumps(lines))
    bundle = _bundle()
    assert "summary.txt" in bundle and "logs/reliafy.log.jsonl" in bundle
    for name, text in bundle.items():
        _holds_none(text)


def test_nor_through_the_text_the_live_site_adds(log, monkeypatch):
    monkeypatch.setenv("K_SERVICE", "reliafy")
    _break_everything()
    lines = log()
    _holds_none(json.dumps(lines))
    failed = next(x for x in lines if x.get("error_type") == "ValueError")
    # What the alerts there look for.
    assert failed["severity"] == "ERROR" and "Traceback (most recent call last):\n  File \"/app/backend/" in failed["message"]
    assert failed["message"].endswith("ValueError")


def test_text_an_earlier_version_logged_is_left_out_of_the_bundle(log, tmp_path):
    old = {"ts": sl._ts(__import__("time").time()), "level": "ERROR", "logger": "apackage", "event": SECRET,
           "error_type": "fastapi.exceptions.HTTPException", "error_message": SECRET}
    with open(tmp_path / "reliafy.log", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(old) + "\n")
    bundle = _bundle()
    assert "HTTPException" in bundle["logs/reliafy.log.jsonl"]
    _holds_none("".join(bundle.values()))


def test_a_real_refused_fit_says_what_it_was_like_and_nothing_else(log):
    from backend import fitting

    df = pd.DataFrame({"bearing_serial": [1234.5] * 150, "state": [1] * 150})
    with pytest.raises(fitting.FitError):
        fitting.fit("weibull", df, {"x": "bearing_serial", "c": "state"})
    line = next(x for x in log() if x.get("step") == "fit")
    assert line["result"] == "failed" and line["error_type"].endswith("FitError")
    assert line["facts"]["model"] == "weibull" and line["facts"]["rows"] == "100-999"
    assert line["facts"]["censored"] is True and line["facts"]["covariates"] == "0"
    _holds_none(json.dumps(log()))


def test_a_diagram_and_its_kinds_of_block(log):
    graph = {"nodes": [{"type": "component", "data": {"label": SECRET}}, {"type": SECRET}], "edges": []}
    with log_facts.step("diagram", **log_facts.graph_facts(graph)):
        pass
    assert log()[-1]["facts"] == {"blocks": "2-9", "links": "0", "blocks_used": ["component", "other"]}


def test_facts_can_be_turned_off(log, monkeypatch):
    monkeypatch.setenv("LOG_FACTS", "false")
    with log_facts.step("fit", rows=3):
        pass
    assert log() == []


def test_only_the_outer_step_writes_a_line(log):
    with log_facts.step("diagram"):
        for _ in range(50):
            with log_facts.step("fit"):
                pass
    assert [x["step"] for x in log()] == ["diagram"]


@pytest.mark.parametrize("n,expected", [(0, "0"), (1, "1"), (2, "2-9"), (10, "10-99"), (150, "100-999"),
                                        (10**12, "1000000000+"), (-1, None), ("x", None)])
def test_sizes_are_ranges(n, expected):
    assert log_facts.band(n) == expected
    if expected:
        assert log_facts.clean({"rows": log_facts.clean({"rows": n})["rows"]}) == {"rows": expected}


def test_a_browser_crash_says_where(log):
    fields = browser_errors.describe(
        "x is undefined", "TypeError: x is undefined\n    at draw (https://h/assets/Page-a1.js:1:2345)\n"
        "    at https://h/assets/index-b2.js:9:77", "/models/m/123", "E-7F3K2", "0123456789ab", frozenset({"models"}))
    logging.getLogger("backend.x").error("client-error", extra=fields)
    line = log()[-1]
    assert line["error_type"] == "TypeError" and line["error_id"] == "E-7F3K2" and line["route"] == "/models/..."
    assert line["failed_request"] == "0123456789ab"
    assert line["traceback"][-1] == {"file": "Page-a1.js", "line": 1, "function": "draw", "column": 2345}
    assert browser_errors.frames("draw@https://h/assets/Page-a1.js:1:2")[0]["function"] == "draw"


def test_a_background_job_can_be_followed_from_the_request_that_asked_for_it(log, monkeypatch):
    from backend import compute_app

    sent = []
    monkeypatch.setattr(compute_app, "_post", lambda url, payload, timeout: sent.append(payload) or 200)
    monkeypatch.setattr(compute_app, "execute", lambda kind, request: {}[SECRET])
    compute_app.run_job("the-job", "availability", {}, "http://localhost/x")
    line = next(x for x in log() if x.get("error_type") == "KeyError")
    assert line["job"] == sl.job_ref("the-job") and line["error_id"] in sent[-1]["error"]
    _holds_none(json.dumps(log()))


def test_the_summary_counts_the_errors_and_gives_their_references(log):
    for _ in range(3):
        try:
            raise ValueError(SECRET)
        except ValueError:
            logging.getLogger("backend.x").exception("No", extra={"error_id": "E-7F3K2"})
    text = _bundle()["summary.txt"]
    assert "3 x ValueError at backend/tests/test_logs_hold_no_data.py:" in text and "E-7F3K2" in text


def test_an_app_that_cannot_start_says_why_in_the_log(log):
    try:
        raise RuntimeError(SECRET)
    except RuntimeError as exc:
        sl._log_crash(RuntimeError, exc, exc.__traceback__)
    line = log()[-1]
    assert line["level"] == "CRITICAL" and line["error_type"] == "RuntimeError" and line["error_id"]
    assert "1 x RuntimeError" in _bundle()["summary.txt"]


def test_settings_show_switches_and_numbers_but_no_ones_words(monkeypatch):
    monkeypatch.setenv("LOCAL_ORG_NAME", "Wollongbar")
    monkeypatch.setenv("LOCAL_ADMIN_EMAIL", "ada@client.example")
    monkeypatch.setenv("LOCAL_SESSION_IDLE_HOURS", "12")
    monkeypatch.setenv("LOG_FACTS", "true")
    out = diagnostics.settings()
    assert out["LOCAL_ORG_NAME"] == out["LOCAL_ADMIN_EMAIL"] == "[set]"
    assert out["LOCAL_SESSION_IDLE_HOURS"] == "12" and out["LOG_FACTS"] == "true"


@pytest.mark.parametrize("model", ["weibull", "cox_ph", "kaplan_meier", "competing_risks"])
def test_the_apps_own_models_are_named(model):
    assert log_facts.clean({"model": model}) == {"model": model}


# ---- Why something was refused, and what was fallen back from ---------------------------

def test_our_own_wording_is_kept_and_stops_where_data_begins():
    import backend.main  # noqa: F401 - its texts

    whole = "Provide a CSV file or a dataset_id."
    assert own_words.of(whole) == whole
    assert own_words.of(f"{whole}{SECRET}") == f"{whole} ..."
    assert own_words.of(SECRET) is None and own_words.of(None) is None and own_words.of(5) is None


def _client(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import db, main

    monkeypatch.setattr(db, "_db", mongomock.MongoClient()["refusals"])
    monkeypatch.setattr(db, "_simulated", True)
    return TestClient(sl.RequestLogMiddleware(main.app))


def test_a_refused_request_says_which_check_refused_it(log, monkeypatch):
    client = _client(monkeypatch)
    r = client.post("/api/fit/weibull", data={"x": "bearing_serial"})
    assert r.status_code == 422
    line = [x for x in log() if x["logger"] == "reliafy.request"][-1]
    assert line["status"] == 422 and line["reason"] == "Provide a CSV file or a dataset_id."


def test_a_refused_fit_names_the_check_and_its_place_once(log, monkeypatch):
    client = _client(monkeypatch)
    rows = "bearing_serial,state\n" + "\n".join(f"{1234.5 + i},1" for i in range(150))
    r = client.post("/api/fit/weibull", files={"file": ("Wollongbar.csv", rows, "text/csv")},
                    data={"x": "bearing_serial", "c": "state"})
    assert r.status_code == 422
    refused = [x for x in log() if x["logger"] == "reliafy.errors"]
    assert len(refused) == 1 and refused[0]["level"] == "INFO"
    assert refused[0]["error_type"].endswith("FitError") and refused[0]["traceback"][-1]["file"].startswith("backend/")
    _holds_none(json.dumps(log()))
    text = _bundle()["summary.txt"]
    section = text.split("What people were told")[1].split("\n\n")[0]
    assert section.count("1 x") == 1 and "FitError at backend/" in section


def test_fields_refused_by_the_api_say_which_checks_not_what_was_sent():
    body = json.dumps({"detail": [{"type": "missing", "loc": ["body", SECRET], "msg": SECRET, "input": SECRET},
                                  {"type": SECRET}]}).encode()
    assert sl.refusal_reason(body) == "Some fields were refused: missing"
    assert sl.refusal_reason(json.dumps({"detail": SECRET}).encode()) is None
    assert sl.refusal_reason(b"not json") is None and sl.refusal_reason(b"{broken") is None


def test_falling_back_is_logged_once_a_request_and_never_as_an_error(log):
    def work():
        for _ in range(100):
            try:
                raise TypeError(SECRET)
            except TypeError:
                noted("x.y")

    for _ in range(2):  # two requests
        token = sl._user_box.set({})
        work()
        sl._user_box.reset(token)
    lines = [x for x in log() if x.get("where") == "x.y"]
    assert [x["level"] for x in lines] == ["INFO", "INFO"] and lines[0]["error_type"] == "TypeError"
    assert "2 x x.y: TypeError" in _bundle()["summary.txt"]


def test_a_part_left_out_is_an_error_once_then_told_once_a_request(log):
    for _ in range(3):
        token = sl._user_box.set({})
        for _ in range(5):
            try:
                raise TypeError(SECRET)
            except TypeError:
                left_out("x.only_here")
        sl._user_box.reset(token)
    levels = [x["level"] for x in log() if x.get("where") == "x.only_here" and x["level"] != "DEBUG"]
    assert levels == ["ERROR", "INFO", "INFO"]


def test_other_calculations_and_imports_say_what_they_were_like(log):
    from backend.stats.recurrent.fit import fit
    from backend.services.decisions.strategy.failure_finding import failure_finding

    df = pd.DataFrame({"bearing_serial": [1, 1, 1, 2, 2, 2], "x": [10.0, 30, 70, 12, 41, 80]})
    fit(df, {"x": "x", "i": "bearing_serial"}, "crow_amsaa")
    with pytest.raises(Exception):
        failure_finding(SECRET)
    with log_facts.step("import", **log_facts.sheet("history", preview=False)(None, [{}] * 30)):
        pass
    steps = [x for x in log() if x.get("step")]
    assert steps[0]["facts"]["calculation"] == "repairable" and steps[0]["facts"]["model"] == "crow_amsaa"
    assert steps[1]["facts"] == {"calculation": "failure_finding"} and steps[1]["result"] == "failed"
    assert steps[2]["facts"] == {"sheet": "history", "rows": "10-99"}
    _holds_none(json.dumps(log()))


def test_every_logged_calculation_has_a_word_the_log_keeps():
    """A new kind left off the list would only ever show as "other"."""
    import re
    from pathlib import Path

    root = Path(log_facts.__file__).parent
    words = {"only": log_facts.FACTS["calculation"], "sheet": log_facts.FACTS["sheet"]}
    used = [m for p in root.rglob("*.py") if "tests" not in p.parts
            for m in re.findall(r'log_facts\.(only|sheet)\("(\w+)"', p.read_text(encoding="utf-8"))]
    assert len(used) > 15 and all(word in words[kind] for kind, word in used)
