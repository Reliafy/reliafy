"""A diagnostic bundle: one zip an install's owner can read through and then
send to whoever supports it. Nothing is ever sent from here.

    python -m backend.diagnostics [--days 7] [--out reliafy-diagnostics.zip]

(``reliafy-diagnostics`` in a self-hosted image runs exactly this.) An
administrator can also download it from the Organisation page.

What's in it is listed in the README it carries (:data:`README`): the redacted
logs of the last N days (passed through the log redaction again), versions,
status reported by installed extensions (for example a licence: who it's for and
when it ends, never a key), the settings with every secret masked, health
checks (database, disk, memory, CPU level) and how many jobs are in each state.
No datasets, models, names, file contents or user details.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import platform
import re
import shutil
import sys
import zipfile
from datetime import datetime, timedelta, timezone

from backend.log_summary import Summary
from backend.optional import left_out

README = """Reliafy diagnostic bundle
=========================

Made on {made} for the last {days} day(s). Nothing was sent anywhere: this
file is yours to read through before you pass it on.

What's inside (and only this):

  README.txt     this file
  summary.txt    start here: the errors, failed requests and calculations in
                 the logs, counted
  versions.json  the app's version and the versions of its libraries, Python
                 and the operating system
  status.json    status reported by installed add-ons (e.g. the licence: who
                 it's issued to and when it ends; never a key)
  settings.json  the names of the settings this install uses. A value is
                 shown only when it's a switch, a number or one of the app's
                 own words; anything else says just that it's set
  health.json    database reachable or not, free disk, memory, CPU count and
                 instruction level (e.g. x86-64-v3)
  jobs.json      how many background jobs are in each state (counts only)
  logs/          the app's log lines from those days, already redacted when
                 written and redacted again here: times, levels, route
                 templates (never the filled address), status codes,
                 durations, error types, error codes and ids, tracebacks as
                 file, line and function. A calculation's line says what it was
                 like: the model type, rough sizes (100-999 rows) and yes/no
                 facts (some still running). LOG_FACTS=false leaves those out.
                 Users appear only as opaque ids.

What's never inside: your datasets, models, diagrams or reports, their names,
column names or any value from them; file contents; request bodies or query
strings; email addresses; passwords, keys or tokens.
"""

_SECRETISH = re.compile(r"(?i)(pass|secret|token|(^|_)key(s)?($|_)|apikey|_uri$|(^|_)url$|dsn|credential|private|salt)")
# Settings worth showing (by name). Values of anything secret-looking are masked.
_SETTING_PREFIXES = (
    "AUTH_", "LOCAL_", "SESSION_", "MONGODB_", "LOG_", "MAINTENANCE_", "WORK_MANAGEMENT", "BILLING_",
    "SMTP_", "EMAIL_", "PUBLIC_BASE_URL", "MCP_", "OAUTH_", "SEED_", "USAGE_", "COMPUTE_", "AI_",
    "RELIAFY_", "SURPYVAL_", "TRUST_", "MAX_", "EXTENSIONS_", "PYTHONHASHSEED", "WEB_CONCURRENCY",
)


# A value is shown only when it's a switch, a number or one of the app's own
# words: anything else (an organisation's name, an address, a path) is theirs.
_PLAIN_VALUE = re.compile(r"(?i)^(true|false|yes|no|on|off|auto|\d{1,9}(\.\d{1,4})?|json|plain|local|firebase|"
                          r"debug|info|warning|error|critical|mongo|neo4j|sqlite|memory)$")


def _mask(name: str, value: str) -> str:
    if not value:
        return "[empty]"
    return value if _PLAIN_VALUE.match(value) and not _SECRETISH.search(name) else "[set]"


def settings() -> dict:
    out = {}
    for name in sorted(os.environ):
        if name.startswith(_SETTING_PREFIXES):
            out[name] = _mask(name, os.environ.get(name) or "")
    return out


def versions() -> dict:
    from backend import structured_log

    v = dict(structured_log._versions())
    v.update({"python": platform.python_version(), "platform": platform.platform(terse=True),
              "machine": platform.machine()})
    return v


def cpu_level() -> str | None:
    """The x86-64 micro-architecture level this CPU supports, from /proc/cpuinfo."""
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return None
    m = re.search(r"^flags\s*:\s*(.*)$", text, re.M)
    if not m:
        return None
    flags = set(m.group(1).split())
    v2 = {"cx16", "lahf_lm", "popcnt", "sse4_1", "sse4_2", "ssse3"}
    v3 = v2 | {"avx", "avx2", "bmi1", "bmi2", "f16c", "fma", "movbe", "xsave"}
    v4 = v3 | {"avx512f", "avx512bw", "avx512cd", "avx512dq", "avx512vl"}
    for name, need in (("x86-64-v4", v4), ("x86-64-v3", v3), ("x86-64-v2", v2)):
        if need <= flags and ("lzcnt" in flags or "abm" in flags or name == "x86-64-v2"):
            return name
    return "x86-64"


def health(db=None) -> dict:
    out: dict = {}
    try:
        from backend import db as dbmod

        conn = db if db is not None else dbmod.get_db()
        conn.command("ping") if hasattr(conn, "command") else None
        out["database"] = "simulator" if dbmod.is_simulated() else "reachable"
    except Exception as exc:  # noqa: BLE001
        left_out("diagnostics.health")
        out["database"] = f"unreachable ({type(exc).__name__})"
    for label, path in (("disk_data", os.environ.get("DIAGNOSTICS_DISK_PATH") or "/"),
                        ("disk_logs", os.path.dirname(os.environ.get("LOG_FILE") or "") or None)):
        if not path:
            continue
        try:
            u = shutil.disk_usage(path)
            out[label] = {"free_gb": round(u.free / 1e9, 1), "total_gb": round(u.total / 1e9, 1)}
        except OSError:
            pass
    try:
        with open("/proc/meminfo", encoding="utf-8") as fh:
            mem = dict(line.split(":", 1) for line in fh if ":" in line)
        kb = lambda k: int(mem[k].strip().split()[0])  # noqa: E731
        out["memory"] = {"total_gb": round(kb("MemTotal") / 1e6, 1), "available_gb": round(kb("MemAvailable") / 1e6, 1)}
    except (OSError, KeyError, ValueError):
        pass
    out["cpu_count"] = os.cpu_count()
    out["cpu_level"] = cpu_level()
    return out


def jobs(db=None) -> dict:
    """Background jobs by state (counts only)."""
    try:
        from backend import db as dbmod

        conn = db if db is not None else dbmod.get_db()
        counts: dict = {}
        for doc in conn.rbd_jobs.find({}, {"status": 1}):
            key = str(doc.get("status") or "unknown")[:20]
            counts[key] = counts.get(key, 0) + 1
        return {"simulation_jobs": counts}
    except Exception as exc:  # noqa: BLE001
        left_out("diagnostics.jobs")
        return {"error": type(exc).__name__}


def status() -> dict:
    from backend import extensions

    try:
        return extensions.status()
    except Exception as exc:  # noqa: BLE001
        left_out("diagnostics.status")
        return {"error": type(exc).__name__}


def _without_package_text(rec: dict) -> dict:
    """A line written by an earlier version may hold a package's own text, or
    an error message: both are left out now."""
    from backend.structured_log import PACKAGE_MESSAGE

    if not str(rec.get("logger") or "").startswith(("backend", "reliafy")):
        rec = {**rec, "event": PACKAGE_MESSAGE}
    if not str(rec.get("error_type") or "").startswith("reliafy_"):
        rec = {k: v for k, v in rec.items() if k != "error_message"}
    return rec


def _log_lines(days: int):
    """The redacted log lines written in the last ``days`` days (re-redacted)."""
    from backend import structured_log

    since = datetime.now(timezone.utc) - timedelta(days=days)
    for path in reversed(structured_log.log_files()):  # oldest first
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                for raw in fh:
                    try:
                        rec = json.loads(raw)
                    except ValueError:
                        continue
                    if not isinstance(rec, dict):
                        continue
                    ts = rec.get("ts")
                    try:
                        when = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
                    except ValueError:
                        continue
                    if when >= since:
                        yield structured_log.redact(_without_package_text(rec))
        except OSError:
            continue


def build(days: int = 7, db=None) -> bytes:
    """The bundle, as zip bytes."""
    days = max(1, min(int(days or 7), 90))
    made = datetime.now(timezone.utc).isoformat(timespec="seconds")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("README.txt", README.format(made=made, days=days))
        for name, data in (("versions.json", versions()), ("status.json", status()),
                           ("settings.json", settings()), ("health.json", health(db)), ("jobs.json", jobs(db))):
            z.writestr(name, json.dumps(data, indent=2, default=str))
        summary = Summary()
        with z.open("logs/reliafy.log.jsonl", "w") as fh:
            for line in _log_lines(days):
                summary.add(line)
                fh.write((json.dumps(line, separators=(",", ":"), ensure_ascii=False) + "\n").encode())
        z.writestr("summary.txt", summary.text())
    return buf.getvalue()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="reliafy-diagnostics", description=__doc__.split("\n\n")[0])
    ap.add_argument("--days", type=int, default=7, help="days of logs to include (default 7, at most 90)")
    ap.add_argument("--out", default="", help="where to write the zip (default: beside the log file, or here)")
    args = ap.parse_args(argv)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    out = args.out or os.path.join(os.path.dirname(os.environ.get("LOG_FILE") or "") or ".",
                                   f"reliafy-diagnostics-{stamp}.zip")
    data = build(args.days)
    with open(out, "wb") as fh:
        fh.write(data)
    print(f"Wrote {out} ({len(data) // 1024} KB). Read README.txt inside it to see exactly what it holds; "
          "nothing has been sent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
