"""The first page of a diagnostic bundle: what went wrong, most often first.

Built from the redacted log lines alone (backend/structured_log.py), so it can
say nothing they don't.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

_TOP = 15


def _place(line: dict) -> str:
    """Where an error was raised: the innermost frame in our own code."""
    frames = line.get("traceback") or []
    own = [f for f in frames if str(f.get("file", "")).startswith(("backend/", "reliafy_"))]
    if not (own or frames):
        return str(line.get("logger") or "")
    f = (own or frames)[-1]
    column = f":{f['column']}" if f.get("column") else ""
    return f"{f.get('file')}:{f.get('line')}{column} {f.get('function') or ''}".strip()


class Summary:
    """Feed it the lines oldest first (:meth:`add`), then :meth:`text`."""

    def __init__(self) -> None:
        self.lines = self.requests = self.starts = 0
        self.first = self.last = ""
        self.versions: dict[str, str] = {}
        self.problems: dict[tuple, dict[str, Any]] = {}
        self.failed_routes: Counter = Counter()
        self.failed_steps: Counter = Counter()
        self.slow: dict[str, float] = {}
        self.refusals: Counter = Counter()
        self._told: set = set()
        self.carried_on: Counter = Counter()

    def add(self, line: dict) -> None:
        ts = str(line.get("ts") or "")
        self.lines += 1
        self.first, self.last = self.first or ts, ts
        version = " · ".join(f"{name} {line[key]}" for name, key in
                             (("app", "version"), ("SurPyval", "surpyval"), ("RePyability", "repyability"))
                             if line.get(key))
        if version:
            self.versions.setdefault(version, ts)
        if line.get("logger") == "reliafy.request":
            self._request(line)
        if line.get("logger") == "reliafy.start" and line.get("level") == "INFO":
            self.starts += 1
        if line.get("result") == "failed":
            facts = ", ".join(f"{k}={'+'.join(v) if isinstance(v, list) else v}"
                              for k, v in (line.get("facts") or {}).items())
            self.failed_steps[(line.get("step"), line.get("error_type") or "", facts)] += 1
        if line.get("logger") == "reliafy.errors" and line.get("level") == "INFO":
            self.refusals[(line.get("error_type") or "", _place(line), line.get("reason") or "")] += 1
            self._told.add(line.get("request_id"))
        elif line.get("logger") == "reliafy.request" and 400 <= (line.get("status") or 0) < 500 and line.get("reason") \
                and line.get("request_id") not in self._told:  # its own line already said so
            self.refusals[("", f"{line.get('method', '')} {line.get('route', '')}", line["reason"])] += 1
        if line.get("logger") == "reliafy.optional":
            self.carried_on[(line.get("where") or "", line.get("error_type") or "")] += 1
        if line.get("level") in ("ERROR", "CRITICAL"):
            self._problem(line, ts, version)

    def _request(self, line: dict) -> None:
        self.requests += 1
        route = f"{line.get('method', '')} {line.get('route', '')}".strip()
        if (line.get("status") or 0) >= 500:
            self.failed_routes[(route, line["status"])] += 1
        self.slow[route] = max(self.slow.get(route, 0), line.get("duration_ms") or 0)

    def _problem(self, line: dict, ts: str, version: str) -> None:
        place = _place(line)
        kind = line.get("error_type") or str(line.get("event") or "")
        p = self.problems.setdefault((line.get("where") == "browser", kind, place), {
            "count": 0, "first": ts, "since": version, "refs": [], "browser": line.get("where") == "browser"})
        p["count"] += 1
        p["last"] = ts
        if line.get("error_id"):
            p["refs"] = (p["refs"] + [line["error_id"]])[-5:]

    def text(self) -> str:
        out = ["What the logs show", "==================", "",
               f"{self.lines} log lines, {self.requests} requests, app started {self.starts} time(s)"
               + (f", from {self.first} to {self.last}." if self.first else "."), ""]
        self._section(out, "Errors, most frequent first", [
            f"{p['count']} x {kind} at {place}{' (in the browser)' if p['browser'] else ''}\n"
            f"      first {p['first']}, last {p['last']}" + (f"\n      first seen on {p['since']}" if p["since"] else "")
            + (f"\n      references {', '.join(p['refs'])}" if p["refs"] else "")
            for (_, kind, place), p in sorted(self.problems.items(), key=lambda kv: -kv[1]["count"])])
        self._section(out, "Requests the server failed", [
            f"{n} x {route} ({status})" for (route, status), n in self.failed_routes.most_common()])
        self._section(out, "What people were told they couldn't do, and which check said so", [
            f"{n} x {kind + ' at ' if kind else ''}{place}{': ' + reason if reason else ''}"
            for (kind, place, reason), n in self.refusals.most_common()])
        self._section(out, "Parts left out, and places that fell back to something else", [
            f"{n} x {where}: {kind}" for (where, kind), n in self.carried_on.most_common()])
        self._section(out, "Calculations and uploads that didn't finish (a refusal of the data counts)", [
            f"{n} x {name} {kind}{': ' + facts if facts else ''}"
            for (name, kind, facts), n in self.failed_steps.most_common()])
        self._section(out, "Slowest requests", [
            f"{ms / 1000:.1f} s  {route}" for route, ms in
            sorted(self.slow.items(), key=lambda kv: -kv[1])[:5] if ms >= 1000])
        self._section(out, "Versions, and when each was first seen", [f"{ts}  {v}" for v, ts in self.versions.items()])
        return "\n".join(out)

    @staticmethod
    def _section(out: list[str], title: str, rows: list[str]) -> None:
        out.append(title)
        out.extend(f"  {r}" for r in rows[:_TOP])
        if len(rows) > _TOP:
            out.append(f"  ... and {len(rows) - _TOP} more in logs/")
        if not rows:
            out.append("  none")
        out.append("")
