"""The Orders page's list as a file: the work orders its tab and filters show, with the
columns the workspace's export has for them (``export_all.py``) and what was done.

The page filters its open orders itself and has the server search its closed ones, so the
two tabs search different fields; :func:`rows` keeps to each tab's rule, and a test holds
it to the page's own list.
"""

from __future__ import annotations

import tempfile
from typing import Any, IO

from backend.maintenance import export_all
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.terms import DONE_STATUSES, OPEN_STATUSES
from backend.maintenance.export_all import Reader, Row
from backend.maintenance.working_days import LAW
from backend.services.table_files import XLSX, XlsxWriter, write_csv

TABS = {"open": OPEN_STATUSES, "done": DONE_STATUSES}
KINDS = ("task", "package", "hand", "law")
FORMATS = {"xlsx": XLSX, "csv": "text/csv; charset=utf-8"}
#: Past this a file spills from memory to disk while it's made.
SPILL = 8 * 1024 * 1024
COLUMNS = (*export_all.table("work_orders").columns, ("What was done", "done"))


def _kind(row: Row) -> str:
    """Where a work order came from, as the page's Kind filter has it."""
    return "package" if row["package_id"] else "task" if row.get("type") == "preventive" else "hand"


def _is_kind(row: Row, kind: str | None, by_law: set[str]) -> bool:
    return not kind or (not by_law.isdisjoint(row["task_ids"]) if kind == "law" else _kind(row) == kind)


def _found(r: Reader, row: Row, tab: str, needle: str) -> bool:
    if not needle:
        return True
    on = row["on_id"]
    number, name = str(row["number"]), r.name(on)
    if tab == "open":
        fields = (number, f"#{number}", row.get("title"), name, r.name(row["location_id"]), row.get("trade"),
                  row["package"], row.get("external_id"))
        return any(needle in str(f or "").lower() for f in fields)
    tag = (r.positions.get(on) or {}).get("tag")
    text = " ".join(str(x) for x in (number, row.get("title"), row.get("notes"), row.get("close_notes"),
                                     row.get("cancel_reason"), name, tag, row.get("external_id")) if x)
    return needle in text.lower() or needle.lstrip("#") == number


def _done(r: Reader, wanted: set[str]) -> dict[str, str]:
    """What each finished work order's actions did, in words."""
    out: dict[str, list[tuple[str, str]]] = {}
    for a in r.nodes("Action"):
        for order in r.inn(a["id"], "INCLUDES"):
            if order in wanted:
                said = a["kind"] + (f": {a['finding']}" if a.get("finding") else "")
                out.setdefault(order, []).append((a["on"], said))
    return {order: "; ".join(said for _, said in sorted(what)) for order, what in out.items()}


def rows(m, tab: str = "open", location_id: str | None = None, kind: str | None = None,
         q: str | None = None, person: str | None = None, priority: str | None = None) -> list[list[Any]]:
    """The list's rows in the page's order: open ones by due date (those with none last),
    done ones newest first."""
    if tab not in TABS:
        raise Invalid("status is open (not yet done) or done (closed and cancelled).")
    if kind and kind not in KINDS:
        raise Invalid("kind is task (from a task), package (from a package), hand (added by hand) or law (it does a task "
                      "required by law).")
    inside = None
    if location_id:
        m._get(location_id, "Location")
        inside = set(m._location_ids_in(location_id))
    r, needle, statuses = Reader(m), (q or "").strip().lower(), TABS[tab]
    keys = [k for _, k in COLUMNS]
    kept: list[tuple[Any, str, list[Any]]] = []
    by_law = {t["id"] for t in r.nodes("Task") if t.get("source") == LAW} if kind == "law" else set()
    chosen = {w["id"] for w in m._narrowed(r.nodes("WorkOrder"), person, priority)} if person or priority else None
    for row in export_all.work_order_rows(r, lambda w: w["status"] in statuses and (chosen is None or w["id"] in chosen),
                                          few=tab == "open"):
        if (inside is not None and row["location_id"] not in inside) or not _is_kind(row, kind, by_law) \
                or not _found(r, row, tab, needle):
            continue
        order = (row.get("due") or "9999-12-31", row["number"]) if tab == "open" else (-row["number"],)
        kept.append((order, row["id"], export_all.cells(row, keys)))
    kept.sort(key=lambda x: x[0])
    done = _done(r, {id for _, id, _ in kept}) if tab == "done" else {}
    return [[*row[:-1], done.get(id)] for _, id, row in kept]


def write(m, fmt: str = "xlsx", **filters) -> tuple[IO[bytes], str]:
    """The list as a file, ready to read, and its name."""
    if fmt not in FORMATS:
        raise Invalid("format is xlsx or csv.")
    found = rows(m, **filters)
    headings = [h for h, _ in COLUMNS]
    out = tempfile.SpooledTemporaryFile(max_size=SPILL)
    if fmt == "csv":
        write_csv(out, headings, found)
    else:
        with XlsxWriter(out) as book:
            book.sheet("Work orders", headings, found, [export_all.width(h, k) for h, k in COLUMNS])
    out.seek(0)
    tab = "closed" if filters.get("tab") == "done" else "open"
    return out, f"Work orders {tab} {m.today()}.{fmt}"
