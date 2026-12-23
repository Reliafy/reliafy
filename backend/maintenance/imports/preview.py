"""What a sheet's columns hold, before anyone says what they are: its headings with examples, the
codes in a column that has few enough of them, which way round its dates can be read, the
mapping its headings suggest, and which of the saved mappings fit it.
"""

from __future__ import annotations

from collections import Counter

from backend.maintenance.imports import fields as _fields
from backend.maintenance.imports.cells import Dates, squash
from backend.maintenance.imports.kinds import kind_of

SAMPLES = 3
FIRST_ROWS = 5
MAX_CODES_SHOWN = 60  # a column with more different values isn't codes


def columns(m, rows, kind: str = "history") -> dict:
    """The sheet's columns, to choose from. ``columns`` is only a suggestion."""
    sheet = kind_of(kind)
    header = [h for h in rows.header if h.strip()]
    normed = {_fields.norm(h) for h in header}
    profiles = []
    for p in m.import_profiles(sheet.name):
        missing = [h for h in p["columns"].values() if h and _fields.norm(h) not in normed]
        profiles.append({**p, "fits": not missing, "missing": missing})
    view = sheet.view()
    for f in view["fields"]:
        words = sheet.field(f["name"]).words
        if words:
            f["words"] = {answer: list(w) for answer, w in words.items()}
    return {**view, "rows": len(rows), "headings": [_heading(rows, h) for h in header],
            "columns": _fields.suggest_columns(sheet, header, lambda h: _coded(rows, h)),
            "first_rows": [dict(r) for r in rows[:FIRST_ROWS]],
            "profiles": profiles}


def _coded(rows, h: str) -> bool:
    """Whether a column holds codes: each a single word with a digit in it."""
    seen = [v for v in (squash(r.get(h)) for r in rows) if v]
    return bool(seen) and all(" " not in v and any(c.isdigit() for c in v) for v in seen)


def _heading(rows, h: str) -> dict:
    counts = Counter(squash(r.get(h)) for r in rows)
    blank = counts.pop("", 0)
    out = {"name": h, "samples": [v for v in counts][:SAMPLES], "filled": len(rows) - blank,
           "codes": None, "two_ways": None, "settles": None}
    if 0 < len(counts) <= MAX_CODES_SHOWN:
        out["codes"] = [{"code": code, "count": n} for code, n in counts.most_common()]
    dates = Dates()
    dates.settle(counts)
    if dates.settled_by:
        out["settles"] = dates.order
    else:
        out["two_ways"] = next((text for text in counts if dates.two_ways(text)), None)
    return out
