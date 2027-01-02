"""Structured logs that say what went wrong without carrying anyone's data.

Turned on with ``LOG_FORMAT=json`` (the default on a self-hosted install,
``AUTH_PROVIDER=local``). Each log record becomes one JSON line on stdout and,
with ``LOG_FILE`` set, in a rotating file. A line carries only:

* when, how bad, which logger, the app and library versions, and whether the
  performance pack is active;
* for a request: its id, the route **template** (``/api/models/{model_id}``,
  never the filled path or the query string), method, status, duration, and
  the user as an opaque hash (never an email);
* for an error: the exception type, a stable error code, the error id the user
  was shown, and the traceback as file, line and function only.

* for a calculation: what it was like, never what was in it
  (:mod:`backend.log_facts`: "a Weibull fit of 100-999 rows, some censored");
* for a crash in the browser: the error's type, its script, line and function.

What a line never carries: a log call's arguments (only its message template
is written: the templates are code, the arguments are often data), any text a
package logged (it may have put data in it: only where it was logged from),
exception messages (they often quote data: ``ValueError: x contains 3.2``, our
own refusals included; ``reason`` keeps only the part that is word for word in
our code, :mod:`backend.own_words`) unless the exception says its text is safe
(``log_safe_message``), locals, request bodies or query strings, file contents,
or any field not on :data:`ALLOWED_KEYS`.

On Cloud Run each line also has ``severity`` and ``message`` (the same event
and frames as text), which the alerts there read.

:func:`redact` is the last step before anything is written, at every level
(DEBUG included): it drops every key not on the allow-list and scrubs what's
left of email addresses, long numbers and anything that looks like a token or
a secret.
"""

from __future__ import annotations

import contextlib
import contextvars
import hashlib
import json
import logging
import logging.handlers
import os
import re
import secrets
import sys
import time
import traceback
import warnings
from datetime import datetime, timezone
from typing import Any

from backend import own_words

# ---- What may be written -------------------------------------------------------------

#: The only keys a line may have. Anything else is dropped by :func:`redact`.
ALLOWED_KEYS = frozenset({
    "ts", "level", "logger", "event", "version", "surpyval", "repyability", "performance_pack",
    "request_id", "route", "method", "status", "duration_ms", "user",
    "error_type", "error_code", "error_id", "error_message", "traceback", "caused_by",
    "where", "count", "at", "job", "step", "result", "facts", "failed_request",
    "reason",
})
#: Keys whose value is a number (everything else is a string or a list of frames).
_NUMERIC_KEYS = frozenset({"status", "duration_ms", "count"})
_FRAME_KEYS = ("file", "line", "function")

#: What stands in for the text of a message a package logged.
PACKAGE_MESSAGE = "message from a package (text left out)"

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_TOKENISH = re.compile(
    r"(?:rlfo?_|sk-|sk_|pk_|rk_|whsec_|ghp_|gho_|xox[bap]-|AKIA|ya29\.|eyJ)[A-Za-z0-9._\-]{6,}"  # known prefixes
    r"|\b[A-Fa-f0-9]{24,}\b"                       # long hex (hashes, ids, keys)
    # long runs mixing letters and digits (base64, random ids); plain words don't qualify
    r"|(?<![A-Za-z0-9_\-])(?=[A-Za-z0-9_\-+/=]*\d)(?=[A-Za-z0-9_\-+/=]*[A-Za-z])[A-Za-z0-9_\-+=]{32,}"
)
_SECRET_ASSIGN = re.compile(
    r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key|apikey|authorization|bearer|cookie|session|key)"
    r"(\s*[=:]\s*|\s+)([^\s,;&\"']+)"
)
_URI_CREDS = re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^/\s:@]+:[^/\s@]+@")
# Numbers with a fractional part or an exponent, and integers of 4 digits or more:
# data, not code. (Line numbers and statuses are separate numeric fields.)
_NUMBER = re.compile(r"(?<![A-Za-z_\d.])[-+]?(?:\d+\.\d+(?:[eE][-+]?\d+)?|\d+[eE][-+]?\d+|\d{4,})(?![A-Za-z_\d])")
_MAX_TEXT = 400
#: Fields the app makes itself: kept only when they have exactly their own shape.
_SHAPED = {
    "ts": re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?Z$"),
    "version": re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$"),
    "surpyval": re.compile(r"^[0-9][A-Za-z0-9._+-]{0,31}$"),
    "repyability": re.compile(r"^[0-9][A-Za-z0-9._+-]{0,31}$"),
    "request_id": re.compile(r"^[0-9a-f]{12}$"),
    "user": re.compile(r"^u_[0-9a-f]{12}$"),
    "error_id": re.compile(r"^E-[0-9A-Z]{5}$"),
    "error_code": re.compile(r"^X[0-9A-F]{6}$"),
    "level": re.compile(r"^[A-Z]{3,8}$"),
    "method": re.compile(r"^[A-Z]{3,7}$"),
    "job": re.compile(r"^j_[0-9a-f]{12}$"),
    "failed_request": re.compile(r"^[0-9a-f]{12}$"),
    "step": re.compile(r"^[a-z_]{1,24}$"),
    "result": re.compile(r"^(done|failed)$"),
}


def scrub(text: str) -> str:
    """``text`` with emails, credentials in URLs, secrets, tokens and long
    numbers replaced. Applied to every string a line carries."""
    from backend.log_redaction import redact_secrets

    text = str(text)[:_MAX_TEXT * 2]
    text = redact_secrets(text)
    text = _URI_CREDS.sub(r"\1[redacted]@", text)
    text = _SECRET_ASSIGN.sub(lambda m: f"{m.group(1)}{m.group(2)}[redacted]", text)
    text = _EMAIL.sub("[email]", text)
    text = _TOKENISH.sub("[redacted]", text)
    text = _NUMBER.sub("[n]", text)
    return text[:_MAX_TEXT]


def _clean_frame(frame) -> dict | None:
    if not isinstance(frame, dict):
        return None
    out = {}
    file = frame.get("file")
    out["file"] = scrub(file) if isinstance(file, str) else ""
    line = frame.get("line")
    out["line"] = line if isinstance(line, int) and not isinstance(line, bool) else 0
    fn = frame.get("function")
    out["function"] = scrub(fn) if isinstance(fn, str) else ""
    column = frame.get("column")  # a browser's frame: its scripts are one long line
    if isinstance(column, int) and not isinstance(column, bool):
        out["column"] = column
    return out


def redact(record: dict) -> dict:
    """The last step before a line is written: only allow-listed keys, every
    string scrubbed, numbers only where a number belongs, frames reduced to
    file, line and function."""
    out: dict[str, Any] = {}
    for key, value in (record or {}).items():
        if key not in ALLOWED_KEYS or value is None:
            continue
        if key in _NUMERIC_KEYS:
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                out[key] = round(value, 1) if isinstance(value, float) else value
            continue
        if key == "traceback":
            if isinstance(value, list):
                frames = [f for f in (_clean_frame(v) for v in value[-40:]) if f]
                if frames:
                    out[key] = frames
            continue
        if key == "at":
            at = _clean_frame(value)
            if at:
                out[key] = at
            continue
        if key == "facts":
            from backend import log_facts

            facts = log_facts.clean(value)
            if facts:
                out[key] = facts
            continue
        if key == "caused_by":
            if isinstance(value, list):
                out[key] = [scrub(v) for v in value[:5] if isinstance(v, str)]
            continue
        if key in _SHAPED:
            if isinstance(value, str) and _SHAPED[key].match(value):
                out[key] = value
            continue
        if key == "performance_pack":
            if isinstance(value, bool):
                out[key] = value
            continue
        if isinstance(value, str):
            out[key] = scrub(value)
    return out


# ---- Context: the request a line belongs to ---------------------------------------------

_request_id: contextvars.ContextVar[str | None] = contextvars.ContextVar("log_request_id", default=None)
_route: contextvars.ContextVar[str | None] = contextvars.ContextVar("log_route", default=None)
# The request's user lives in a dict the request owns: routes and their
# dependencies run in worker threads on a copy of the context, so a plain
# ContextVar set there wouldn't be seen by the request's own log line.
_user_box: contextvars.ContextVar[dict | None] = contextvars.ContextVar("log_user", default=None)


def _current_user() -> str | None:
    box = _user_box.get()
    return box.get("user") if box else None


def user_hash(uid: str | None) -> str | None:
    """An opaque id for a user: the same user gives the same id on one
    install, and nothing about them can be read back from it."""
    if not uid:
        return None
    from backend import config

    salt = getattr(config, "METRICS_SALT", "") or ""
    return "u_" + hashlib.sha256(f"{salt}:log:{uid}".encode()).hexdigest()[:12]


def note_user(uid: str | None) -> None:
    """Called once a request's user is known (backend/auth.py)."""
    try:
        box = _user_box.get()
        if box is not None:
            box["user"] = user_hash(uid)
    except Exception:  # noqa: BLE001 - quiet: logging's own code never fails or logs about itself
        pass


_seen_outside: set = set()


def first_in_request(key) -> bool:
    """Whether ``key`` comes up for the first time in this request (outside
    one: in this process), so a loop over thousands says a thing once."""
    box = _user_box.get()
    seen = _seen_outside if box is None else box.setdefault("seen", set())
    if key in seen:
        return False
    seen.add(key)
    return True


def current_request_id() -> str | None:
    return _request_id.get()


_job: contextvars.ContextVar[str | None] = contextvars.ContextVar("log_job", default=None)


def job_ref(job_id: str | None) -> str | None:
    """A background job's id in the logs: the same in the app and in the
    compute service, and not enough to fetch the job with."""
    return "j_" + hashlib.sha256(f"job:{job_id}".encode()).hexdigest()[:12] if job_id else None


@contextlib.contextmanager
def for_job(job_id: str | None):
    """Every line written inside belongs to this background job."""
    token = _job.set(job_ref(job_id))
    try:
        yield
    finally:
        _job.reset(token)


# ---- Error ids and codes ------------------------------------------------------------------

_ID_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford: no I, L, O, U


def new_error_id() -> str:
    """A short id for one error, shown to the user and written on the log line
    ("reference E-7F3K2")."""
    return "E-" + "".join(secrets.choice(_ID_ALPHABET) for _ in range(5))


def _qualname(exc_type) -> str:
    module = getattr(exc_type, "__module__", "") or ""
    name = getattr(exc_type, "__qualname__", None) or getattr(exc_type, "__name__", "Exception")
    return name if module in ("builtins", "") else f"{module}.{name}"


def _frames(tb) -> list[dict]:
    out = []
    for fs in traceback.extract_tb(tb):
        out.append({"file": _short_path(fs.filename), "line": fs.lineno or 0, "function": fs.name})
    return out


_OWN_PACKAGE = re.compile(r".*/(reliafy_[a-z_]+/.+)$")


def _short_path(path: str) -> str:
    """A source path without the machine's directories: ``backend/...``, or
    the package's path inside site-packages."""
    p = str(path or "").replace("\\", "/")
    for marker in ("/site-packages/", "/dist-packages/"):
        if marker in p:
            return p.split(marker, 1)[1]
    if "/backend/" in p:
        return "backend/" + p.split("/backend/", 1)[1]
    own = _OWN_PACKAGE.search(p)  # an extension run from its checkout
    if own:
        return own.group(1)
    return p.rsplit("/", 1)[-1]


def error_code(exc_type, frames: list[dict]) -> str:
    """A stable code for "this kind of error, raised here": the same bug gives
    the same code on every install and every version that keeps the function."""
    where = ""
    for f in reversed(frames):
        if f["file"].startswith("backend/"):
            where = f"{f['file']}:{f['function']}"
            break
    if not where and frames:
        where = f"{frames[-1]['file']}:{frames[-1]['function']}"
    digest = hashlib.sha1(f"{_qualname(exc_type)}|{where}".encode()).hexdigest()[:6].upper()
    return f"X{digest}"


def exception_fields(exc_info) -> dict:
    """The fields a line carries for an exception: never its message unless
    the exception says its text is ours and value-free."""
    exc_type, exc, tb = exc_info
    if exc_type is None:
        return {}
    frames = _frames(tb)
    fields: dict[str, Any] = {"error_type": _qualname(exc_type), "traceback": frames,
                              "error_code": error_code(exc_type, frames)}
    if getattr(exc, "log_safe_message", False) and exc.args and isinstance(exc.args[0], str):
        fields["error_message"] = exc.args[0]
    reason = own_words.of(exc.args[0]) if exc is not None and exc.args else None
    if reason:
        fields["reason"] = reason
    chain = []
    seen = exc
    while seen is not None and len(chain) < 5:
        seen = seen.__cause__ or seen.__context__
        if seen is not None:
            chain.append(_qualname(type(seen)))
    if chain:
        fields["caused_by"] = chain
    return fields


# ---- Static fields ------------------------------------------------------------------------------

_static: dict | None = None
_pack: bool | None = None


def _versions() -> dict:
    global _static
    if _static is None:
        from importlib.metadata import PackageNotFoundError, version

        def v(name):
            try:
                return version(name)
            except PackageNotFoundError:
                return None

        _static = {"version": app_version(), "surpyval": v("surpyval"), "repyability": v("repyability")}
    return _static


def app_version() -> str | None:
    """The app's version: ``RELIAFY_VERSION``, else the build id baked in the image."""
    env = (os.environ.get("RELIAFY_VERSION") or "").strip()
    if env:
        return env
    try:
        from backend.build_id import current_build_id

        return current_build_id() or None
    except Exception:  # noqa: BLE001 - quiet: logging's own code never fails or logs about itself
        return None


def performance_pack() -> bool | None:
    """Whether the performance pack is active, as an installed extension
    reports it (``status["performance_pack"]``); None when none reports it.
    Settled once true (the libraries load lazily, so it can start false)."""
    global _pack
    if _pack:
        return _pack
    try:
        from backend import extensions

        for ext in extensions.installed():
            fn = ext.status.get("performance_pack")
            if fn is not None:
                value = fn()
                _pack = bool(value.get("active") if isinstance(value, dict) else value)
                return _pack
    except Exception:  # noqa: BLE001 - quiet: logging's own code never fails or logs about itself
        return None
    return None


# ---- The formatter --------------------------------------------------------------------------------

def own_text(record: logging.LogRecord) -> str:
    """A record's message as written in our code, without what was put into it;
    a fixed phrase for one a package logged."""
    if not _short_path(record.pathname).startswith(("backend/", "reliafy_")):
        return PACKAGE_MESSAGE
    return record.msg if isinstance(record.msg, str) else type(record.msg).__name__


class JsonFormatter(logging.Formatter):
    """One redacted JSON object per record."""

    def format(self, record: logging.LogRecord) -> str:  # noqa: A003
        try:
            line = self._fields(record)
        except Exception:  # noqa: BLE001 - quiet: logging's own code never fails or logs about itself
            line = {"ts": _ts(time.time()), "level": record.levelname, "logger": "logging",
                    "event": "log record could not be formatted"}
        line = redact(line)
        if os.environ.get("K_SERVICE"):
            line = {"severity": _SEVERITY.get(line.get("level", ""), "DEFAULT"), "message": as_text(line), **line}
        return json.dumps(line, separators=(",", ":"), ensure_ascii=False)

    def _fields(self, record: logging.LogRecord) -> dict:
        # The message TEMPLATE, never the formatted message: arguments are data.
        # Our own calls only ever pass a literal (test_structured_log.py); a
        # package may have built its text from data, so only its place is kept.
        source = _short_path(record.pathname)
        event = own_text(record)
        ours = event != PACKAGE_MESSAGE
        line: dict[str, Any] = {
            "ts": _ts(record.created), "level": record.levelname, "logger": record.name,
            "event": event, **_versions(), "performance_pack": performance_pack(),
            "request_id": _request_id.get(), "route": _route.get(), "user": _current_user(), "job": _job.get(),
        }
        if not ours:
            line["at"] = {"file": source, "line": record.lineno, "function": record.funcName}
        for key in ("method", "status", "duration_ms", "error_id", "where", "count", "at", "job", "step", "result",
                    "facts", "failed_request", "error_type", "traceback"):
            value = getattr(record, key, None)
            if value is not None:
                line[key] = value
        route = getattr(record, "route", None)
        if route:
            line["route"] = route
        reason = getattr(record, "reason", None)
        if not _FIELDS_REASON.match(str(reason)):
            reason = own_words.of(reason)
        if reason:
            line["reason"] = reason
        if record.exc_info and record.exc_info[0] is not None:
            line.update(exception_fields(record.exc_info))
        elif "error_type" not in line:
            # "…failed: %s" with the exception as an argument: its type and place.
            args = record.args if isinstance(record.args, tuple) else ()
            exc = getattr(record, "failure", None) or next((a for a in args if isinstance(a, BaseException)), None)
            if exc is not None:
                line.update(exception_fields((type(exc), exc, exc.__traceback__)))
        return line


_SEVERITY = {"DEBUG": "DEBUG", "INFO": "INFO", "WARNING": "WARNING", "ERROR": "ERROR", "CRITICAL": "CRITICAL"}


def _full_path(file: str) -> str:
    """A frame's file as the readers of a live traceback know it."""
    if file.startswith("backend/"):
        return f"/app/{file}"
    return f"/site-packages/{file}" if "/" in file else file


def as_text(line: dict) -> str:
    """A redacted line as text, its frames laid out as a Python traceback."""
    text = str(line.get("event") or "")
    if line.get("traceback") and line.get("error_type"):
        frames = "".join(f'  File "{_full_path(f["file"])}", line {f["line"]}, in {f["function"]}\n' for f in line["traceback"])
        text += f"\nTraceback (most recent call last):\n{frames}{line['error_type']}"
    return text


def _ts(created: float) -> str:
    return datetime.fromtimestamp(created, tz=timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


# ---- The request line ------------------------------------------------------------------------------

access_logger = logging.getLogger("reliafy.request")


def route_template(scope) -> str:
    """The matched route's template (``/api/models/{model_id}``); "unmatched" otherwise."""
    route = scope.get("route")
    path = getattr(route, "path", None) or getattr(route, "path_format", None)
    if isinstance(path, str) and path:
        return path
    return "unmatched"


_CHECK = re.compile(r"^[a-z_]{1,40}$")


def refusal_reason(body: bytes) -> str | None:
    """Why a request was refused, from its answer: our own wording
    (backend/own_words.py), or which checks its fields failed."""
    if not body.startswith(b"{") or len(body) > 20_000:
        return None
    try:
        detail = json.loads(body).get("detail")
    except ValueError:
        return None
    if isinstance(detail, list):  # FastAPI's: each has a fixed type ("missing"), and may quote the input
        kinds = {d["type"] for d in detail if isinstance(d, dict) and _CHECK.match(str(d.get("type")))}
        return f"{FIELDS_REFUSED}{', '.join(sorted(kinds)[:5])}" if kinds else None
    return own_words.of(detail)


FIELDS_REFUSED = "Some fields were refused: "
_FIELDS_REASON = re.compile(rf"^{FIELDS_REFUSED}[a-z_]{{1,40}}(, [a-z_]{{1,40}}){{0,4}}$")


class RequestLogMiddleware:
    """Pure ASGI: gives each request an id (``X-Request-Id`` on the response)
    and writes one line when it's answered: route template, method, status,
    duration, user hash. Static files and the health check aren't logged."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            return await self.app(scope, receive, send)
        rid = secrets.token_hex(6)
        t_rid = _request_id.set(rid)
        t_route = _route.set(None)
        t_user = _user_box.set({})
        started = time.perf_counter()
        status = {"code": 500}
        reason: list[str | None] = [None]

        async def _send(message):
            if message.get("type") == "http.response.body" and status["code"] >= 400 and reason[0] is None:
                reason[0] = refusal_reason(message.get("body") or b"")
            if message.get("type") == "http.response.start":
                status["code"] = message.get("status", 500)
                headers = list(message.get("headers") or [])
                headers.append((b"x-request-id", rid.encode()))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, _send)
        finally:
            path = scope.get("path") or ""
            template = route_template(scope)
            _route.set(template)
            if path.startswith("/api/") or path.startswith("/mcp") or path.startswith("/oauth") or status["code"] >= 500:
                if path not in ("/api/health",):
                    access_logger.info(
                        "request", extra={"method": scope.get("method"), "status": status["code"],
                                          "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                                          "route": template, "reason": reason[0]})
            _request_id.reset(t_rid)
            _route.reset(t_route)
            _user_box.reset(t_user)


# ---- Setting it up ----------------------------------------------------------------------------------

_configured = False


def _log_warning(message, category, filename, lineno, file=None, line=None) -> None:
    """A Python warning: its type and place (its text may quote data)."""
    logging.getLogger("py.warnings").warning("Python warning", extra={
        "error_type": _qualname(category), "at": {"file": _short_path(filename), "line": lineno, "function": ""}})


def _log_crash(exc_type, exc, tb) -> None:
    """The process is ending on an exception (the app couldn't start, say)."""
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc, tb)
        return
    logging.getLogger("reliafy.start").critical("Process stopped by an error", exc_info=(exc_type, exc, tb),
                                                extra={"error_id": new_error_id()})


def enabled() -> bool:
    from backend import config

    safe = config.SELF_HOSTED or os.environ.get("K_SERVICE")  # other people's data: an install, or the live site
    fmt = (os.environ.get("LOG_FORMAT") or ("json" if safe else "plain")).strip().lower()
    return fmt == "json"


def log_files() -> list[str]:
    """The log file and its rotated copies, newest first."""
    path = (os.environ.get("LOG_FILE") or "").strip()
    if not path:
        return []
    out = [path] if os.path.exists(path) else []
    i = 1
    while os.path.exists(f"{path}.{i}"):
        out.append(f"{path}.{i}")
        i += 1
    return out


def configure() -> bool:
    """Route every logger through the JSON formatter (stdout, and LOG_FILE
    when set). LOG_LEVEL picks the level (INFO by default; DEBUG goes through
    the same redaction). Returns whether JSON logging is on."""
    global _configured
    if not enabled():
        return False
    if _configured:
        return True
    level = getattr(logging, (os.environ.get("LOG_LEVEL") or "INFO").strip().upper(), logging.INFO)
    fmt = JsonFormatter()
    handlers: list[logging.Handler] = []
    out = logging.StreamHandler(sys.stdout)
    out.setFormatter(fmt)
    handlers.append(out)
    path = (os.environ.get("LOG_FILE") or "").strip()
    if path:
        try:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            fh = logging.handlers.RotatingFileHandler(
                path, maxBytes=int(float(os.environ.get("LOG_FILE_MAX_MB") or 20) * 1024 * 1024),
                backupCount=int(os.environ.get("LOG_FILE_BACKUPS") or 10), encoding="utf-8")
            fh.setFormatter(fmt)
            handlers.append(fh)
        except OSError:
            sys.stderr.write("LOG_FILE can't be written; logging to stdout only\n")
    root = logging.getLogger()
    for h in list(root.handlers):
        root.removeHandler(h)
    for h in handlers:
        root.addHandler(h)
    root.setLevel(level)
    # uvicorn's own loggers go through the same handlers; its access log is
    # replaced by RequestLogMiddleware's line (it would write the filled path
    # and query string).
    for name in ("uvicorn", "uvicorn.error"):
        lg = logging.getLogger(name)
        lg.handlers = []
        lg.propagate = True
    access = logging.getLogger("uvicorn.access")
    access.handlers = []
    access.propagate = False
    access.disabled = True
    warnings.showwarning = _log_warning
    sys.excepthook = _log_crash
    _configured = True
    logging.getLogger("reliafy.start").info("Process started")
    return True
