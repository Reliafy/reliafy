"""The performance read as an Excel workbook: the figures and how each is counted, by month, by asset, and every
row behind each figure, so the workbook adds up by itself."""

from __future__ import annotations

import tempfile
from collections.abc import Iterator
from typing import IO, Any

from backend.maintenance.order_list import SPILL
from backend.maintenance.performance import report
from backend.maintenance.performance.facts import Facts, in_bulk
from backend.maintenance.performance.figures import PARTS, TITLES
from backend.maintenance.performance.rows import Rows
from backend.services.table_files import XLSX, XlsxWriter

MEDIA_TYPE = XLSX
#: What each figure's amounts are in ("" for a plain count; money is in the workspace's currency).
UNITS = {"repair": {"hours": "h", "days": "days"}, "downtime": {"unplanned": "h", "planned": "h"},
         "availability": {"unplanned": "h", "planned": "h"},
         "people": {"hours": "h"}}
#: Each list's own columns, after the ones every list has: (heading, the row's key).
OWN: dict[str, tuple[tuple[str, str], ...]] = {
    "visits": (("Due", "due"), ("On time until", "until"), ("Done", "done_on"), ("Days past its window", "days_late"),
               ("Deferred to", "moved_to"), ("Reason", "reason")),
    "overdue": (("Due", "due"), ("Days overdue", "days_late")),
    "deferred": (("Due", "due"), ("Deferred to", "moved_to"), ("Reason", "reason")),
    "parts": (("Part", "name"), ("Part number", "number")), "people": (("Person", "name"),)}


def write(m, start=None, end=None, position_id=None, location_id=None) -> tuple[IO[bytes], str]:
    """The workbook, ready to read, and its name."""
    read = report.summary(m, start, end, position_id, location_id)
    first, last, scope = read["start"], read["end"], report._scope(m, position_id, location_id)
    out = tempfile.SpooledTemporaryFile(max_size=SPILL)
    with in_bulk(m), XlsxWriter(out) as book:
        f = Facts(m, first, last, scope)
        rows = Rows(f)
        book.sheet("Summary", ["Figure", "Part", "Amount", "Unit", "In words"], _figures(read), [30, 42, 14, 10, 110])
        book.sheet("By month", ["Figure", "Part", *(x["label"] for x in read["months"])], _months(read),
                   [30, 42, *[12] * len(read["months"])])
        book.sheet("By asset", ["Asset or place", "Where", "Visits due", "On time", "Overdue now", "Planned work",
                                "Not planned work", "Other work", "Repairs", "Repairs with hours", "Repair hours",
                                "Downtime not planned, h", "Downtime planned, h", "Labour", "Parts", "Other costs", "Total cost"],
                   (_asset(f, x) for x in read["assets"]), [34, 44, *[14] * 15])
        book.sheet("Availability by asset", ["Asset", "Where", "Counted from", "Hours in service", "Stops", "Stops not planned",
                                             "Stopped not planned, h", "Stopped planned, h", "Availability", "Availability, unplanned stops only",
                                             "Failures", "Running hours", "Mean time between failures, h", "Mean time stopped, h"],
                   (_available(f, x) for x in read["figures"]["availability"]["listed"]), [34, 44, *[14] * 12])
        book.sheet("By person", ["Person", "Hours logged", "Visits due", "On time", "Overdue now", "Work orders closed"],
                   ([x["name"] + (f" ({x['note']})" if x["note"] else ""), x["hours"], x["visits"]["of"], x["visits"]["on_time"], x["overdue"], x["closed"]]
                    for x in read["figures"]["people"]["listed"]), [34, *[16] * 5])
        for figure, title in TITLES.items():
            own = OWN.get(figure, ())
            book.sheet(title, ["Date", "On", "Where", "Work order", "Title", "Type", *(h for h, _ in own),
                               *(label for _, label in PARTS[figure]), "Notes"], _list(f, rows, figure),
                       [12, 30, 40, 12, 40, 14, *[16] * (len(own) + len(PARTS[figure])), 60])
    out.seek(0)
    return out, f"Performance {first} to {last}.xlsx"


def _figures(read: dict) -> Iterator[list[Any]]:
    yield ["Period", read["scope"]["path"] or read["scope"]["name"], None, None, f"{read['start']} to {read['end']}"]
    for note in read["notes"]:
        yield ["", "", None, None, note]
    for key, x in read["figures"].items():
        yield [x["title"], "", None, None, x["answer"]]
        for p in x["parts"]:
            yield [x["title"], p["label"], p["value"], UNITS.get(key, {}).get(p["key"], ""), ""]
        yield [x["title"], "How it's counted", None, None, " ".join([x["how"], x["more"], *x["notes"]])]
        if x.get("ranking"):
            yield [x["title"], "Beside the failure ranking", x["ranking"]["hours"], "h", x["ranking"]["text"]]


def _months(read: dict) -> Iterator[list[Any]]:
    for key, x in read["figures"].items():
        if key != "overdue":  # as it stands today: it has no months
            for p in x["parts"]:
                yield [x["title"], p["label"], *(x["months"].get(k["key"], {}).get(p["key"], 0) for k in read["months"])]


def _asset(f: Facts, x: dict) -> list[Any]:
    return [x["name"], f.path(x["id"]), x["visits"]["of"], x["visits"]["on_time"], x["overdue"], x["work"]["planned"],
            x["work"]["unplanned"], x["work"]["other"], x["repair"]["repairs"], x["repair"]["with_hours"],
            x["repair"]["hours"], x["downtime"]["unplanned"], x["downtime"]["planned"], x["cost"]["labour"],
            x["cost"]["parts"], x["cost"]["other"], x["cost"]["total"]]


def _available(f: Facts, x: dict) -> list[Any]:
    return [x["name"], f.path(x["id"]), x["since"], x["in_service_hours"], x["stops"], x["unplanned_stops"], x["stopped"]["unplanned"],
            x["stopped"]["planned"], *(None if x[k] is None else round(x[k], 6) for k in ("availability", "availability_unplanned")),
            x["failures"], x["running_hours"], x["mean_between"], x["mean_stopped"]]


def _list(f: Facts, rows: Rows, figure: str) -> Iterator[list[Any]]:
    for r in sorted(report._once(rows.of(figure)), key=lambda r: (r["date"], r["id"]), reverse=True):
        x = report.shown(f, r)
        w, failed = x["work_order"] or {}, x.get("report") or {}
        yield [x["date"], x["at"]["name"], f.path(r["at"]), w.get("number"), w.get("title") or (x["plan"] or {}).get("name") or " ".join(failed[k] for k in ("label", "title") if failed),
               w.get("type"), *(x.get(k) for _, k in OWN.get(figure, ())), *(x["adds"].get(k) for k, _ in PARTS[figure]),
               x["text"]]
