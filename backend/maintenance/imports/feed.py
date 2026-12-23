"""History sent by another system as it happens (``POST /api/ingest/maintenance/history``): the
rows of a history sheet, in a request a script may send again.

It is the sheet import (importer.py), so the same fields, mappings, checks and matching, with one
rule more: every row carries an ID, because that is how a row sent twice is known to be one.
"""

from __future__ import annotations

import json

from backend.maintenance import importer
from backend.maintenance.core.errors import Invalid

KEYS = ("rows", "history")


def read_body(content_type: str, body: bytes, profile: str | None = None,
              dry_run: bool | None = None) -> tuple[importer.SheetRows, str | dict | None, bool]:
    """(the rows, how to read them, whether it's a dry run). A CSV body is the rows alone, so its
    ``profile`` and ``dry_run`` are in the address; a JSON body may hold them, and the address wins."""
    if "csv" in (content_type or "").lower():
        # The sheet import's own reader: an ID like 00012 keeps its zeros.
        return importer.rows_from_file(body, "history.csv"), _mapping(profile), bool(dry_run)
    try:
        given = json.loads(body or b"{}")
    except (ValueError, UnicodeDecodeError):
        raise Invalid("The body must be JSON, or CSV sent as text/csv.") from None
    asked = given if isinstance(given, dict) else {}
    rows = given if isinstance(given, list) else next((asked[k] for k in KEYS if isinstance(asked.get(k), list)), None)
    if rows is None:
        raise Invalid('Send the rows as a JSON list, or as {"rows": [...]}, or as CSV (text/csv).')
    how = _mapping(profile or asked.get("profile"))
    dry = asked.get("dry_run", False) if dry_run is None else dry_run
    if not isinstance(dry, bool):
        raise Invalid("dry_run is true or false.")  # "false" would read as yes
    return importer.rows_given(rows, first=1), how, dry


def _mapping(profile) -> str | dict | None:
    """A saved mapping's name, or one in full (as JSON text when it's in the address)."""
    if isinstance(profile, str) and profile.lstrip().startswith("{"):
        try:
            profile = json.loads(profile)
        except ValueError:
            raise Invalid("The mapping isn't valid JSON.") from None
    if profile and not isinstance(profile, (str, dict)):
        raise Invalid("profile is a saved mapping's name, or a mapping {columns, values, date_format}.")
    return profile or None


def take_in(m, content_type: str, body: bytes, profile: str | None = None, dry_run: bool | None = None) -> dict:
    """What the request came to: what was made, what was already here, and ``refused`` (none:
    with anything wrong the whole request is refused, and ImportProblems says what)."""
    rows, how, dry = read_body(content_type, body, profile, dry_run)
    if not rows:
        return {"kind": "history", "rows": 0, "new": 0, "already_there": 0, "refused": 0, "dry_run": dry, "notes": [],
                "summary": "No rows were sent."}
    return {**importer.run(m, rows, dry, how, "history", ids_needed=True), "refused": 0}
