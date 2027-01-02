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
from backend import structured_log as sl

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
    with log_facts.step("fit", model=SECRET, rows=SECRET, columns=417, censored=SECRET, file=SECRET,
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
