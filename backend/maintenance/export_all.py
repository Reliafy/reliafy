"""A workspace's Maintenance records as files: an Excel workbook with a sheet for each
kind of record, or a zip with the same tables as CSV and as JSON.

Everything is read in bulk, one kind of record at a time (a label's nodes in batches, and
the links of a type as pairs), so a workspace of 100,000 work orders comes out in minutes
and never sits in memory whole. Each table's rows are made as they're written. The one
thing worked out record by record is when a task and a package are next due, which is the
service's own answer.

Every row starts with its record's own id, the one the API and the pages use, and names
the records it points at by id and in words. Dates are written 2026-03-14 and yes/no as
TRUE/FALSE. What was struck out or retired is kept and marked; what was removed (a
document, a line of cost) is left out, as it is in the app.

:data:`TABLES` is the one list: a new table is a function and a line there. How the files
are made and kept is in ``export_jobs.py``; how cells are written in
``backend/services/table_files.py``.
"""

from __future__ import annotations

import io
import itertools
import json
import sys
import time
import zipfile
from typing import IO, Any, Callable, Iterator, NamedTuple

from backend.maintenance import failure_said, fmea, how_often, job_links, legal_results, order_views, task_season, who_did
from backend.maintenance.checklist_answers import limits_text
from backend.maintenance.core.measurements import _is_calendar, _on_event_only
from backend.maintenance.core.errors import work_management_on
from backend.maintenance.core.terms import OPEN_STATUSES
from backend.maintenance.task_costs import trade_key
from backend.maintenance.hierarchy import SEP  # a path reads as it does in the asset tree's own export
from backend.maintenance.part_orders import status_of, to_come
from backend.services import time_zones
from backend.services.table_files import MAX_CELL_TEXT, XlsxWriter, plain, write_csv

#: How far back a feed's daily readings go.
FEED_DAYS = 3660
#: Rows made between two chances for the rest of the process to run.
_BREATHE = 2_000

Row = dict[str, Any]
#: Told what's being made: the table's name, how many are done, of how many.
Progress = Callable[[str, int, int], None]


class Table(NamedTuple):
    """One sheet, and one CSV and one JSON file."""
    name: str
    file: str
    about: str
    columns: tuple[tuple[str, str], ...]  # (heading, key in the row)
    rows: Callable[["Reader"], Iterator[Row]]
    orders: bool = False  # about work orders: left out while they're turned off (WORK_MANAGEMENT)


class Reader:
    """The workspace's records as the tables read them: links by type (kept while they're
    wanted), and the few names every table repeats."""

    def __init__(self, m):
        self.m, self.s, self.org = m, m.s, m.org
        self.today = m.today()
        self._links: dict[tuple[str, bool], dict[str, list[str]]] = {}
        self._names: dict[str, tuple[str, str]] = {}  # id -> (kind, name), of what others point at
        self._paths: dict[str, str] = {}
        self._where: dict[str, str | None] = {}
        self.positions = {p["id"]: p for p in self.nodes("Position")}
        self.locations = {x["id"]: x for x in self.nodes("Location")}
        self.serials: dict[str, str] = {}
        for p in self.positions.values():
            self._names[p["id"]] = ("position", p["name"])
        for x in self.locations.values():
            self._names[x["id"]] = ("location", x["name"])
        for label, kind, name in (("Item", "item", "name"), ("Task", "task", "name"), ("Part", "part", "name"),
                                  ("FailureMode", "failure mode", "text"), ("MeasurementPoint", "point", "name"),
                                  ("WorkPackage", "package", "name"), ("PositionClass", "class", "name"),
                                  ("ItemClass", "item class", "name"), ("Manufacturer", "manufacturer", "name")):
            for n in self.nodes(label):
                self._names[sys.intern(n["id"])] = (kind, n.get(name) or "")
                if label == "Item":
                    self.serials[n["id"]] = n.get("serial") or ""

    def nodes(self, label: str) -> Iterator[dict]:
        """Every record of a kind, a batch at a time (never all in memory at once)."""
        return self.s.each(self.org, label)

    def jobs(self, keep: Callable[[dict], bool] = lambda w: True) -> Iterator[dict]:
        """Every job ``keep`` accepts, each with who did what on it (who_did.py)."""
        return self.m.signed_jobs(lambda: (w for w in self.nodes("WorkOrder") if keep(w)))

    def _by(self, type: str, back: bool) -> dict[str, list[str]]:
        key = (type, back)
        if key not in self._links:
            out: dict[str, list[str]] = {}
            for src, dst in self.s.pairs(self.org, type):
                a, b = sys.intern(src), sys.intern(dst)
                out.setdefault(b if back else a, []).append(a if back else b)
            self._links[key] = out
        return self._links[key]

    def out(self, id: str, type: str) -> list[str]:
        return self._by(type, False).get(id) or []

    def one(self, id: str, type: str) -> str | None:
        found = self.out(id, type)
        return found[0] if found else None

    def inn(self, id: str, type: str) -> list[str]:
        return self._by(type, True).get(id) or []

    def one_in(self, id: str, type: str) -> str | None:
        found = self.inn(id, type)
        return found[0] if found else None

    def name(self, id: str | None) -> str:
        return self._names.get(id or "", ("", ""))[1]

    def kind(self, id: str | None) -> str:
        return self._names.get(id or "", ("", ""))[0]

    def number(self, order_id: str | None) -> int | None:
        return self.numbers.get(order_id or "")

    @property
    def numbers(self) -> dict[str, int]:
        if not hasattr(self, "_numbers"):
            self._numbers = {sys.intern(w["id"]): w["number"] for w in self.nodes("WorkOrder")}
        return self._numbers

    def path(self, id: str | None) -> str:
        """A position's or a location's path from the top: "Site A > Pump house > Pump 3"."""
        if not id or id not in self._names:
            return ""
        if id not in self._paths:
            names: list[str] = []
            seen: set[str] = set()
            at: str | None = id
            while at and at not in seen:
                seen.add(at)
                if at in self._paths:
                    names.append(self._paths[at])
                    break
                names.append(self.name(at))
                at = self.one(at, "PART_OF")
            self._paths[id] = SEP.join(reversed(names))
        return self._paths[id]

    def location_of(self, position_id: str | None) -> str | None:
        """The location a position is at: its own, else the nearest one above it in the tree."""
        chain, at = [], position_id
        while at and at not in self._where and at not in chain:
            chain.append(at)
            own = self.one(at, "LOCATED_AT")
            if own:
                self._where[at] = own
                break
            at = self.one(at, "PART_OF")
        found = self._where.get(at or "")
        for x in chain:
            self._where[x] = found
        return found

    def subject(self, id: str | None) -> Row:
        """What a task, a work order or a point is on."""
        return {"on_kind": self.kind(id), "on_id": id,
                "on": self.path(id) if self.kind(id) in ("position", "location") else self.name(id)}


SUBJECT = (("On (kind)", "on_kind"), ("On", "on"), ("On id", "on_id"))


def _join(texts) -> str:
    return "; ".join(str(t) for t in texts if t)


def _pairs_text(record: dict | None) -> str:
    return _join(f"{k}: {v}" for k, v in (record or {}).items() if v not in (None, "", [], {}))


# ---- the asset tree --------------------------------------------------------------------

def _positions(r: Reader) -> Iterator[Row]:
    fitted = {}
    for f in r.nodes("Fitment"):
        if f.get("to") is None and not f.get("voided"):
            at, inside = r.one(f["id"], "AT"), r.one_in(f["id"], "IN")
            if at and inside:
                fitted[at] = inside
    for p in r.positions.values():
        parent, location, item = r.one(p["id"], "PART_OF"), r.location_of(p["id"]), fitted.get(p["id"])
        yield {**p, "path": r.path(p["id"]), "parent_id": parent, "class": p.get("position_class"),
               "location_id": location, "location": r.path(location),
               "location_own": bool(r.one(p["id"], "LOCATED_AT")),
               "item_id": item, "item": r.name(item), "serial": r.serials.get(item or ""),
               "never_fails": bool(p.get("never_fails")), "retired": bool(p.get("retired")),
               "product_design": bool(p.get("design")),
               "out_of_service_from": (p.get("out_of_service") or {}).get("from"),
               "out_of_service_until": (p.get("out_of_service") or {}).get("until"),
               "out_of_service_reason": (p.get("out_of_service") or {}).get("reason")}


def _locations(r: Reader) -> Iterator[Row]:
    for x in r.locations.values():
        spot = x.get("coordinates") or {}
        store = r.one(x["id"], "DRAWS_ON")
        yield {**x, "path": r.path(x["id"]), "parent_id": r.one(x["id"], "PART_OF"), "lat": spot.get("lat"),
               "lon": spot.get("lon"), "store_id": store, "store": r.path(store), "retired": bool(x.get("retired"))}


def _items(r: Reader) -> Iterator[Row]:
    at: dict[str, str] = {}
    for label, type in (("Placement", "AT"), ("Fitment", "AT")):
        for f in r.nodes(label):
            place, item = r.one(f["id"], type), r.inn(f["id"], "IN")
            if f.get("to") is None and not f.get("voided") and place and item:
                at[item[0]] = place
    for i in r.nodes("Item"):
        where = at.get(i["id"])
        part, cls, maker = r.one(i["id"], "OF_PART"), r.one(i["id"], "CLASSED_AS"), r.one(i["id"], "MADE_BY")
        fitted = r.kind(where) == "position"
        yield {**i, "part_id": part, "item_class_id": cls, "item_class": r.name(cls), "manufacturer_id": maker,
               "nameplate_text": _pairs_text(i.get("nameplate")),
               "position_id": where if fitted else None, "position": r.path(where) if fitted else "",
               "location_id": r.location_of(where) if fitted else where,
               "location": r.path(r.location_of(where) if fitted else where),
               "retired": bool(i.get("retired"))}


def _fitments(r: Reader) -> Iterator[Row]:
    for f in r.nodes("Fitment"):
        item, at, mode = r.one_in(f["id"], "IN"), r.one(f["id"], "AT"), f.get("failure_mode_id")
        yield {**f, "item_id": item, "item": r.name(item), "serial": r.serials.get(item or ""), "position_id": at,
               "position": r.path(at), "failure_mode": r.name(mode), "entered_later": bool(f.get("past")),
               "struck_out": bool(f.get("voided"))}


def _placements(r: Reader) -> Iterator[Row]:
    for f in r.nodes("Placement"):
        item, at = r.one_in(f["id"], "IN"), r.one(f["id"], "AT")
        yield {**f, "item_id": item, "item": r.name(item), "serial": r.serials.get(item or ""), "location_id": at,
               "location": r.path(at)}


# ---- tasks and packages -----------------------------------------------------------------

def _every(n, unit) -> str:
    n = plain(n)  # 3.0 months is 3 months
    try:
        return how_often.describe({"kind": "every", "every": n, "unit": str(unit)})
    except (KeyError, TypeError, ValueError):
        return f"every {n} {unit}"


def timing_words(task: dict, package: str = "", trigger: dict | None = None) -> str:
    """When a task is done, in words: "the first Saturday of every month, October to March
    only", "every 250 hours or every 6 months, whichever comes first"."""
    if _on_event_only(task):
        return f"on event: {(trigger or {}).get('text') or ''}".strip(" :")
    rule = task.get("rule")
    words = how_often.describe(rule) if rule else _every(task.get("interval"), task.get("unit"))
    if task.get("also_interval") and task.get("also_unit"):
        words += f" or {_every(task['also_interval'], task['also_unit'])}, whichever comes first"
    season = task_season.describe(task)
    if season:
        words += f", {season}"
    if trigger:
        words += f", and on event: {trigger.get('text') or ''}"
    return f"on the visits of {package}, else {words}" if package else words


def _tasks(r: Reader) -> Iterator[Row]:
    m = r.m
    with m._read_in_bulk():
        for t in r.nodes("Task"):
            on = r.one(t["id"], "ON")
            package = next((p for p in r.inn(t["id"], "BUNDLES")), None)
            modes = r.out(t["id"], "MITIGATES")
            trigger = m._trigger_view(t.get("trigger")) if t.get("trigger") else None
            view = m._task_view(t) if not t.get("retired") and on else {}
            yield {**t, **r.subject(on), "timing": timing_words(t, r.name(package), trigger),
                   "by_use": not _is_calendar(t["unit"]), "season_text": task_season.describe(t),
                   "trigger": t.get("trigger"), "trigger_text": (trigger or {}).get("text"),
                   "next_due": view.get("next_due"), "overdue": bool(view.get("overdue")),
                   "cost_each": (view.get("cost") or {}).get("amount"),
                   "package_id": package, "package": r.name(package),
                   "failure_mode_ids": modes, "failure_modes": [r.name(x) for x in modes],
                   "usual": _names(t.get("usual_people")), "retired": bool(t.get("retired"))}


def _packages(r: Reader) -> Iterator[Row]:
    m = r.m
    for p in r.nodes("WorkPackage"):
        on = r.one(p["id"], "PLANNED_FOR") or r.one(p["id"], "PLANNED_AT")
        parent = r.one(p["id"], "LAYERED_ON")
        try:
            due = None if p.get("retired") or parent else m.package_day(p, m._package_state(p)["next_visit"])
        except Exception:  # noqa: BLE001 - one package that can't be dated still has its row
            due = None
        yield {**p, **r.subject(on), "timing_text": m._cadence_text(p), "parent_id": parent, "parent": r.name(parent),
               "season_text": m._season_text(p["season"]) if p.get("season") else "", "next_visit": due,
               "usual": _names(p.get("usual_people")), "paused": bool(p.get("paused")),
               "retired": bool(p.get("retired"))}


def _package_tasks(r: Reader) -> Iterator[Row]:
    for p in r.nodes("WorkPackage"):
        for member in p.get("members") or []:
            nth = member.get("visit_rule") == "nth" and member.get("every_nth")
            yield {**member, "package_id": p["id"], "package": p["name"], "task": r.name(member["task_id"]),
                   "visits": f"every {nth} visits, from the first" if nth else "every visit",
                   "stands_in_for": [r.name(x) for x in member.get("suppresses") or []]}


# ---- work orders ------------------------------------------------------------------------

def _money(value) -> float:
    return round(value, 2)


def _names(people: list[dict] | None) -> list[str]:
    return [x["name"] for x in people or []]


def _order_costs(r: Reader) -> dict[str, list[float]]:
    """Each work order's hours, labour, parts and other costs, and its hours whose rate is private to whoever
    runs the workspace and so isn't in any of them (assigned.py ``with_rates``)."""
    out: dict[str, list[float]] = {}
    for label, at, amount in (("Labour", 1, lambda e: (e.get("rate") or 0) * e["hours"]),
                              ("PartUse", 2, lambda e: (e.get("unit_cost") or 0) * e["quantity"]),
                              ("Cost", 3, lambda e: e["amount"])):
        for e in r.m.with_rates(r.nodes(label)):
            order = r.one(e["id"], "OF")
            if e.get("removed") or not order:
                continue
            sums = out.setdefault(order, [0.0, 0.0, 0.0, 0.0, 0.0])
            sums[at] += amount(e)
            if label == "Labour":
                sums[0] += e["hours"]
                sums[4] += e["hours"] if e.get("rate_private") and e["rate"] is None else 0
    return out


def work_order_rows(r: Reader, keep: Callable[[dict], bool] = lambda w: True, few: bool = False) -> Iterator[Row]:
    """The work orders ``keep`` accepts, as the Work orders sheet has them. The order list's
    own export (order_list.py) is these rows too. ``few``: look each one's costs up by
    itself, rather than reading every order's first."""
    costs = {} if few else _order_costs(r)
    areas: dict[str, str | None] = {}  # where an item is, asked once an item

    def area(on: str | None) -> str | None:
        if not on:
            return None
        kind = r.kind(on)
        if kind == "position":
            return r.location_of(on)
        if kind == "item" and on not in areas:
            node = r.s.node(r.org, on, "Item")
            areas[on] = (node and r.m._wo_area(node) or {}).get("id")
        return areas.get(on) if kind == "item" else on if kind == "location" else None

    for w in r.jobs(keep):
        on, package = r.one(w["id"], "ON"), r.one(w["id"], "RAISED_FROM")
        location = area(on)
        if few:
            found = r.m._wo_costs(w["id"])
            costs = {w["id"]: [*(found["totals"][k] for k in ("hours", "labour", "parts", "other")),
                               sum(x["hours"] for x in found["labour"] if x.get("rate_private") and x["rate"] is None)]}
        hours, labour, parts, other, private = costs.get(w["id"]) or (0, 0, 0, 0, 0)
        yield {**w, **r.subject(on), "location_id": location, "location": r.path(location),
               "task_ids": r.out(w["id"], "FOR"), "package_id": package, "package": r.name(package),
               "alarm_point_id": r.one(w["id"], "ALARM_FOR"), "store": r.path(w.get("parts_store")),
               "overdue": w["status"] in OPEN_STATUSES and r.m._wo_overdue(w),
               "hours": round(hours, 2), "labour_cost": _money(labour), "parts_cost": _money(parts),
               "other_cost": _money(other), "total_cost": _money(labour + parts + other),
               "others": _names((w.get("people") or [])[1:]), "private_hours": round(private, 2) or None,
               "copied_from_number": r.number(w["copied_from"]) if w.get("copied_from") else None,
               **_corrected(w["corrections"])}


def _corrected(corrections: list[dict]) -> Row:
    """The last time a close was put right (close_corrections.py)."""
    last = corrections[-1] if corrections else {}
    return {"corrected_on": last.get("on"), "corrected_by": last.get("by_name"), "corrected_reason": last.get("reason")}


def _order_lines(r: Reader) -> Iterator[Row]:
    for w in r.jobs():
        for n, c in enumerate(w.get("checklist") or [], start=1):
            mark = c.get("mark") or {}
            yield {"work_order_id": w["id"], "number": w["number"], "line": n, "text": c.get("text"),
                   "done": bool(c.get("done")), "step": bool(c.get("step")), "task_id": c.get("task_id"),
                   "position_id": c.get("position_id"), "position": r.path(c.get("position_id")),
                   "state": mark.get("state") or ("done" if c.get("done") else ""), "reason": mark.get("reason"),
                   "finding": mark.get("finding"), **_line_answer(c),
                   "answered_on": (c.get("answer") or mark).get("on") or c.get("done_on"),
                   "answered_by": (c.get("answer") or mark).get("by_name") or c.get("done_by_name")}


def _line_answer(line: dict) -> Row:
    """What a line that asks for more than a tick was answered with (checklist_answers.py)."""
    ask, answer = line.get("ask") or {}, line.get("answer") or {}
    ok = answer.get("ok")
    return {"asks": ask.get("kind"), "value": answer.get("value"), "unit": ask.get("unit"),
            "should_be": limits_text(ask) or None, "all_right": ok if ask else None,
            "note": answer.get("note"), "reading_id": answer.get("reading_id")}


def _actions(r: Reader) -> Iterator[Row]:
    for a in r.nodes("Action"):
        order, mode = r.one_in(a["id"], "INCLUDES"), r.one(a["id"], "FOUND")
        yield {**a, "work_order_id": order, "number": r.number(order), "failure_mode_id": mode,
               "failure_mode": r.name(mode), "ended_fitment_id": r.one(a["id"], "ENDS"),
               "started_fitment_id": r.one(a["id"], "STARTS")}


def _stops(r: Reader) -> Iterator[Row]:
    for x in r.nodes("Stop"):
        if not x.get("removed"):
            report = x.get("report_id") and r.s.node(r.org, x["report_id"])
            yield {**x, "position": r.path(x["position_id"]), "number": r.number(x.get("work_order_id")),
                   "report_number": report.get("number") if report else None, "hours": r.m._stop_view(x)["hours"]}


def _entries(label: str, more: Callable[[dict], Row]) -> Callable[[Reader], Iterator[Row]]:
    def rows(r: Reader) -> Iterator[Row]:
        for e in r.nodes(label):
            if not e.get("removed"):
                order = r.one(e["id"], "OF")
                yield {**e, "work_order_id": order, "number": r.number(order), **more(e)}
    return rows


_labour = _entries("Labour", lambda e: {"cost": None if e.get("rate") is None else _money(e["rate"] * e["hours"]),
                                        "rate_private": bool(e.get("rate_private")) or None})
_part_uses = _entries("PartUse", lambda e: {
    "cost": None if e.get("unit_cost") is None else _money(e["unit_cost"] * e["quantity"])})
_costs = _entries("Cost", lambda e: {})


def _planned_parts(r: Reader) -> Iterator[Row]:
    for w in r.nodes("WorkOrder"):
        for part, quantity in (w.get("planned_parts") or {}).items():
            yield {"work_order_id": w["id"], "number": w["number"], "part_id": part, "part": r.name(part),
                   "quantity": quantity}


def _consumables(r: Reader) -> Iterator[Row]:
    for u in r.nodes("ConsumableUse"):
        if not u.get("removed"):
            at = r.one(u["id"], "USED_AT")
            yield {**u, "position_id": at, "position": r.path(at), "number": r.number(u.get("work_order_id")),
                   "from_location": r.path(u.get("from_location_id"))}


# ---- readings ---------------------------------------------------------------------------

def _points(r: Reader) -> Iterator[Row]:
    for p in r.nodes("MeasurementPoint"):
        yield {**p, **r.subject(r.one(p["id"], "ON")), "retired": bool(p.get("retired"))}


def _readings(r: Reader) -> Iterator[Row]:
    points = {sys.intern(p["id"]): p for p in r.nodes("MeasurementPoint")}

    def about(point_id: str | None) -> Row:
        on = r.one(point_id or "", "ON")
        point = points.get(point_id or "") or {}
        return {"point_id": point_id, "point": point.get("name"), "unit": point.get("unit"), **r.subject(on)}

    for x in r.nodes("Reading"):
        yield {**x, **about(r.one(x["id"], "OF")), "how": "entered", "struck_out": bool(x.get("voided"))}
    zone = time_zones.zone(r.m.time_zone)
    for p in points.values():
        if (p.get("source") or "manual") == "manual":
            continue
        where = about(p["id"])
        for x in r.s.series.daily(r.org, p["id"], days=FEED_DAYS, tz=zone):
            yield {"on": x["on"], "value": x["value"], **where, "how": "from a feed: the day's last",
                   "struck_out": False}


# ---- parts and stock --------------------------------------------------------------------

def _parts(r: Reader) -> Iterator[Row]:
    for p in r.nodes("Part"):
        cls = r.one(p["id"], "CLASSED_AS")
        yield {**p, "item_class_id": cls, "item_class": r.name(cls), "superseded_by_name": r.name(p.get("superseded_by")),
               "retired": bool(p.get("retired"))}


def _stock(r: Reader) -> Iterator[Row]:
    for x in r.nodes("Stock"):
        part, at, count = r.one(x["id"], "OF"), r.one(x["id"], "AT"), x.get("counted") or {}
        yield {**x, "part_id": part, "part": r.name(part), "location_id": at, "location": r.path(at),
               "counted_on": count.get("on"), "counted_quantity": count.get("quantity")}


def _stock_moves(r: Reader) -> Iterator[Row]:
    for x in r.nodes("Stock"):
        part, at = r.one(x["id"], "OF"), r.one(x["id"], "AT")
        for move in x.get("moves") or []:
            yield {**move, "stock_id": x["id"], "part": r.name(part), "location": r.path(at),
                   "number": r.number(move.get("work_order_id"))}


def _trades(r: Reader) -> Iterator[Row]:
    """The hourly rate and the hours a week set for each trade: kept apart, written side by side."""
    found: dict[str, Row] = {}
    for label, key in (("TradeRate", "rate"), ("TradeHours", "hours")):
        for x in r.nodes(label):
            if x.get(key) is not None:
                found.setdefault(trade_key(x["trade"]), {"trade": x["trade"]})[key] = x[key]
    yield from sorted(found.values(), key=lambda row: row["trade"].lower())


def _part_orders(r: Reader) -> Iterator[Row]:
    for o in r.nodes("PartOrder"):
        part, at, over = r.one(o["id"], "ORDER_OF"), r.one(o["id"], "COMES_TO"), o.get("cancelled") or {}
        yield {**o, "part_id": part, "part": r.name(part), "location_id": at, "location": r.path(at),
               "status": status_of(o).replace("_", " "), "to_come": to_come(o), "cancelled_on": over.get("on"),
               "cancelled_reason": over.get("reason")}


def _part_receipts(r: Reader) -> Iterator[Row]:
    for o in r.nodes("PartOrder"):
        for x in o["receipts"]:
            yield {**x, "order_id": o["id"], "part": r.name(r.one(o["id"], "ORDER_OF")),
                   "location": r.path(x["location_id"])}


def _parts_lists(r: Reader) -> Iterator[Row]:
    for x in r.nodes("PartListing"):
        if not x.get("removed"):
            at, part = r.one(x["id"], "LISTED_AT"), r.one(x["id"], "LISTS")
            yield {**x, "position_id": at, "position": r.path(at), "part_id": part, "part": r.name(part)}


# ---- failure modes, decisions and reports -----------------------------------------------

_OUTCOMES = {"on_condition": "On-condition task", "fixed_interval": "Fixed-interval task", "rtf": "Run to failure",
             "failure_finding": "Failure-finding task", "redesign": "Redesign", "accept": "Accept the risk"}


def _functions(r: Reader) -> Iterator[Row]:
    for f in r.nodes("Function"):
        if not f.get("removed"):
            at = r.one_in(f["id"], "PERFORMS")
            yield {**f, "position_id": at, "position": r.path(at)}


def _functional_failures(r: Reader) -> Iterator[Row]:
    functions = {f["id"]: f for f in r.nodes("Function")}
    standards = {x["id"]: x.get("text") for x in r.nodes("Standard")}
    for f in r.nodes("FunctionalFailure"):
        fn = r.one_in(f["id"], "FAILS_AS")
        if f.get("removed") or not fn or functions.get(fn, {}).get("removed"):
            continue
        standard = r.one(f["id"], "BREACHES")
        yield {**f, "function_id": fn, "function": functions.get(fn, {}).get("text"), "standard_id": standard,
               "standard": standards.get(standard or ""), "caused_by_ids": r.out(f["id"], "RESULTS_FROM")}


def _failure_modes(r: Reader) -> Iterator[Row]:
    functions = {f["id"]: f.get("text") for f in r.nodes("Function")}
    failures = {f["id"]: f.get("text") for f in r.nodes("FunctionalFailure")}
    for x in r.nodes("FailureMode"):
        at = r.one_in(x["id"], "CAN_FAIL_AS")
        failure = r.one_in(x["id"], "CAUSED_BY")
        fn = r.one_in(failure, "FAILS_AS") if failure else r.one_in(x["id"], "FAILS_DIRECTLY_AS")
        tasks = r.inn(x["id"], "MITIGATES")
        steps = x.get("outcomes") or []
        outcome = x.get("outcome")
        yield {**x, "position_id": at, "position": r.path(at), "function_id": fn,
               "function_text": functions.get(fn or "") or x.get("function"), "functional_failure_id": failure,
               "functional_failure": failures.get(failure or "") or x.get("failure"),
               "decision": " and ".join(_OUTCOMES.get(o["outcome"], o["outcome"]) for o in steps) if steps
               else _OUTCOMES.get(outcome or "", outcome),
               "decision_data": {k: x[k] for k in ("outcome", "outcomes", "rtf_basis", "on_found", "evidence")
                                 if x.get(k)} or None,
               "task_ids": tasks, "tasks": [r.name(t) for t in tasks], "retired": bool(x.get("retired"))}


def _reports(r: Reader) -> Iterator[Row]:
    for x in r.nodes("FailureReport"):
        closed = x.get("closed") or {}
        yield {**x, "position": r.path(x.get("position_id")), "failure_mode": r.name(x.get("failure_mode_id")),
               "closed_on": closed.get("on") if isinstance(closed, dict) else closed,
               "without_check": closed.get("without_check") if isinstance(closed, dict) else None,
               "with_name": (x.get("with") or {}).get("name"), "with_note": (x.get("with") or {}).get("note"),
               "with_due": (x.get("with") or {}).get("due"), "to_look_at": bool(x.get("to_look_at"))}


def _report_actions(r: Reader) -> Iterator[Row]:
    for x in r.nodes("FailureReport"):
        for a in x.get("actions") or []:
            yield {**a, "report_id": x["id"], "report_number": x["number"]}


# ---- files ------------------------------------------------------------------------------

def _files(r: Reader) -> Iterator[Row]:
    def on(targets) -> Row:
        first = targets[0] if targets else None
        what = r.subject(first)
        if first and not what["on_kind"] and r.number(first) is not None:
            what |= {"on_kind": "work order", "on": f"#{r.number(first)}"}
        return {**what, "target_ids": targets}

    for d in r.nodes("Document"):
        if not d.get("removed"):
            yield {**d, "what": "document" if d.get("stored") else "link", "name": d.get("title"),
                   **on(r.out(d["id"], "OF"))}
    for p in r.nodes("Photo"):
        if not p.get("removed"):
            yield {"id": p["id"], "what": "photo", "name": p.get("caption"), "added_on": p.get("uploaded_on"),
                   "taken_on": p.get("taken_on"), **on(r.out(p["id"], "OF"))}
    for x in r.nodes("FailureReport"):
        for link in x.get("links") or []:
            yield {**link, "what": "link", "name": link["title"], "added_on": link.get("on"),
                   "on": f"Failure report {x['number']}", "on_kind": "failure report", "on_id": x["id"],
                   "target_ids": [x["id"]]}


# ---- requests ---------------------------------------------------------------------------

def _requests(r: Reader) -> Iterator[Row]:
    """Problems people reported. What each says is kept beside the graph until its last day, so it's read here in
    batches."""
    from backend.maintenance.runtime import get_capture_store

    states = {"new": "waiting", "taken_up": "taken up", "declined": "declined"}
    nodes, files, jobs = r.nodes("Capture"), get_capture_store(), work_management_on(r.m)
    while batch := list(itertools.islice(nodes, 200)):
        said = files.contents([x["id"] for x in batch if not x.get("expired")], r.m.org)
        for x in batch:
            answer = x.get("answer") or {}
            job = answer.get("work_order_id") if jobs else None
            subject = r.m._request_subject(x)
            yield {**x, **r.subject(subject and subject["id"]), "words": (said.get(x["id"]) or {}).get("notes"),
                   "state": states[r.m.request_state(x)], "answered_on": answer.get("on"),
                   "answered_by": answer.get("by_name"), "declined_because": answer.get("reason"),
                   "work_order": r.number(job), "work_order_id": job}


# ---- the list ---------------------------------------------------------------------------

# Names are the app's own exports' where the content is the same: the tasks table's (lsaTab.js) and
# the RCM and FME(C)A worksheet's (fmea_sheet.py), so a sheet from either reads the same.
_FMEA_NAMES = {"cause": "Cause", "detection_method": "Detection method"}
_ID = ("Id", "id")
_ORDER = (("Work order", "number"), ("Work order id", "work_order_id"))
_POSITION = (("Position", "position"), ("Position id", "position_id"))
_RETIRED = (("Retired", "retired"), ("Retired on", "retired_on"), ("Retired because", "retired_reason"))

TABLES: tuple[Table, ...] = (
    Table("Assets", "assets", "Every position in the asset tree, with what's fitted there now.", (
        _ID, ("Name", "name"), ("Path", "path"), ("Tag", "tag"), ("Class", "class"), ("Parent id", "parent_id"),
        ("Location", "location"), ("Location id", "location_id"), ("Location set here", "location_own"),
        ("Fitted item", "item"), ("Serial", "serial"), ("Item id", "item_id"), ("Description", "description"),
        ("Operating context", "operating_context"), ("Never fails", "never_fails"),
        ("Out of service from", "out_of_service_from"), ("Out of service until", "out_of_service_until"),
        ("Out of service because", "out_of_service_reason"), ("Part of a product design", "product_design"),
        ("Created", "created"), *_RETIRED), _positions),
    Table("Places", "places", "Locations, inside one another.", (
        _ID, ("Name", "name"), ("Path", "path"), ("Parent id", "parent_id"), ("Description", "description"),
        ("Latitude", "lat"), ("Longitude", "lon"), ("Parts come from", "store"), ("Parts come from id", "store_id"),
        *_RETIRED), _locations),
    Table("Items", "items", "The things that are fitted: each with its serial number and where it is now.", (
        _ID, ("Name", "name"), ("Serial", "serial"), ("Part number", "part_number"), ("Part id", "part_id"),
        ("Manufacturer", "manufacturer"), ("Model", "model"), ("Item class", "item_class"),
        ("Item class id", "item_class_id"), ("Nameplate", "nameplate_text"), *_POSITION,
        ("Location", "location"), ("Location id", "location_id"), ("Notes", "notes"), ("Created", "created"),
        *_RETIRED), _items),
    Table("Fitments", "fitments", "Which item was at which position, from when to when, and why it came out.", (
        _ID, ("Item", "item"), ("Serial", "serial"), ("Item id", "item_id"), *_POSITION, ("From", "from"),
        ("To", "to"), ("Came out because", "end_reason"), ("Failure mode", "failure_mode"),
        ("Failure mode id", "failure_mode_id"), ("Entered later", "entered_later"), ("Note", "note"),
        ("Struck out", "struck_out"), ("Struck out because", "voided_reason")), _fitments),
    Table("Stored items", "stored_items", "Which item was kept at which place, from when to when.", (
        _ID, ("Item", "item"), ("Serial", "serial"), ("Item id", "item_id"), ("Location", "location"),
        ("Location id", "location_id"), ("From", "from"), ("To", "to")), _placements),
    Table("Tasks", "tasks", "Maintenance tasks: when each is done, in words (Interval) and as its parts.", (
        _ID, ("Task", "name"), *SUBJECT, ("Interval", "timing"), ("Every", "interval"), ("Unit", "unit"),
        ("Rule", "rule"), ("Or every", "also_interval"), ("Or unit", "also_unit"), ("Season", "season_text"),
        ("Season data", "season"), ("Except", "excluding"), ("Trigger", "trigger_text"), ("Trigger data", "trigger"),
        ("By use", "by_use"), ("Point id", "point_id"), ("Start", "start"), ("Last done", "last_done"),
        ("Last done at reading", "last_done_reading"), ("Next due", "next_due"), ("Overdue", "overdue"),
        ("Package", "package"), ("Package id", "package_id"), ("Kind", "outcome"), ("Source", "source"),
        ("Reference", "reference"), ("Trade", "trade"), ("Instructions", "instructions"), ("Checklist", "checklist"),
        ("What its lines ask for", "checklist_answers"),
        ("Cost each time", "cost_each"), ("Needs", "resources"), ("Failure mode", "failure_modes"),
        ("Failure mode ids", "failure_mode_ids"),
        *_RETIRED, ("Usually done by", "usual"), ("Priority", "priority")), _tasks),
    Table("Packages", "packages", "Work packages: tasks done together on one visit.", (
        _ID, ("Package", "name"), *SUBJECT, ("Interval", "timing_text"), ("Counted from", "timing"), ("Every", "every"),
        ("Unit", "unit"), ("Pattern", "pattern"), ("First visit", "anchor"), ("Season", "season_text"),
        ("Tolerance", "tolerance"), ("Next visit", "next_visit"), ("On top of", "parent"),
        ("On top of id", "parent_id"), ("Trade", "trade"), ("Notes", "notes"), ("Paused", "paused"),
        ("Paused until", "paused_until"), ("Paused because", "paused_reason"), ("Created", "created"), *_RETIRED,
        ("Usually done by", "usual"), ("Priority", "priority")), _packages),
    Table("Package tasks", "package_tasks", "Which tasks are in which package, and on which of its visits.", (
        ("Package id", "package_id"), ("Task id", "task_id"), ("Package", "package"), ("Task", "task"),
        ("Visits", "visits"), ("Every Nth visit", "every_nth"), ("Stands in for", "stands_in_for"),
        ("Stands in for ids", "suppresses")), _package_tasks),
    Table("Work orders", "work_orders", "Every work order, open, closed and cancelled, with what it cost.", (
        _ID, ("Number", "number"), ("Title", "title"), ("Type", "type"), ("Status", "status"), *SUBJECT,
        ("Location", "location"), ("Location id", "location_id"), ("Opened", "opened"), ("Due", "due"),
        ("Overdue", "overdue"), ("Planned for", "planned_for"), ("Closed", "closed"), ("Assignee", "assignee"),
        ("Trade", "trade"), ("Package", "package"), ("Package id", "package_id"), ("Visit", "visit_on"),
        ("Task ids", "task_ids"), ("Alarm point id", "alarm_point_id"), ("Hours", "hours"),
        ("Labour cost", "labour_cost"), ("Parts cost", "parts_cost"), ("Other cost", "other_cost"),
        ("Total cost", "total_cost"), ("Notes", "notes"), ("Instructions", "instructions"),
        ("Closing notes", "close_notes"), ("Cancelled because", "cancel_reason"),
        ("Priority", "priority"), ("Also assigned", "others"), ("Hours at a private rate (not in the costs)", "private_hours"),
        ("Parts chosen from", "store"), ("Parts chosen from id", "parts_store"),
        ("Copied from", "copied_from_number"), ("Copied from id", "copied_from"), ("Closed by", "closed_by_name"),
        ("Corrected", "corrected_on"), ("Corrected by", "corrected_by"), ("Corrected because", "corrected_reason")),
        work_order_rows, True),
    Table("Work order notes", "work_order_notes", "Each note on a work order, as it was written, and who wrote it.", (
        ("Work order id", "work_order_id"), ("Work order", "number"), ("On", "on"), ("By", "by_name"), ("How", "how"),
        ("Note", "text")), who_did.note_rows, True),
    Table("Work order statuses", "work_order_statuses", "Each status a work order has had, and who changed it.", (
        ("Work order id", "work_order_id"), ("Work order", "number"), ("On", "on"), ("Status", "status"),
        ("By", "by_name"), ("Note", "note")), who_did.status_rows, True),
    Table("Work order links", "work_order_links", "Work orders that have to do with each other: one waits for another, repairs "
          "what it found, or had the same cause.", (
              ("Work order id", "work_order_id"), ("Other id", "other_id"), ("Work order", "number"), ("How", "how"),
              ("Other", "other_number"), ("Linked on", "on")), job_links.export_rows, True),
    Table("Results required by law", "legal_results", "What was said, as each work order closed, of the work a law, a regulation or a "
          "standard requires.", (
              ("Work order id", "work_order_id"), ("Task id", "task_id"), ("Work order", "number"), ("Task", "task"),
              ("Required by", "law"), ("Done", "on"), ("Inspected by", "who"), ("Result", "result"),
              ("Certificate or report number", "certificate"), ("Certificate runs out", "expires")),
          legal_results.export_rows, True),
    Table("Saved views", "saved_views", "The Orders page's views saved for everyone.", (
        _ID, ("View", "name"), ("Tab", "tab"), ("Filters", "filters"), ("Saved", "on")), order_views.export_rows, True),
    Table("Work order lines", "work_order_lines", "Each work order's checklist, a row a line.", (
        ("Work order id", "work_order_id"), ("Line", "line"), ("Work order", "number"), ("Text", "text"),
        ("Done", "done"), ("Answer", "state"), ("Reason", "reason"), ("Finding", "finding"),
        ("Step of the task above", "step"), ("Task id", "task_id"), *_POSITION, ("Asks for", "asks"),
        ("Value", "value"), ("Unit", "unit"), ("Should be", "should_be"), ("All right", "all_right"),
        ("Note", "note"), ("Answered", "answered_on"), ("Reading id", "reading_id"), ("Answered by", "answered_by")),
        _order_lines, True),
    Table("Work done", "work_done", "What was done on each work order: replaced, repaired, inspected.", (
        _ID, *_ORDER, ("On", "on"), ("Done", "kind"), ("Finding", "finding"), ("Failure mode", "failure_mode"),
        ("Failure mode id", "failure_mode_id"), ("Cause", "cause"), ("Notes", "notes"), ("Fitment ended", "ended_fitment_id"),
        ("Fitment started", "started_fitment_id")), _actions, True),
    Table("What failed, changed", "what_failed_changed", "What failed, said or put right once a work order had closed.", (
        ("Work order id", "work_order_id"), ("Work done id", "action_id"), ("Work order", "number"), ("On", "on"), ("By", "by"),
        ("Failure mode", "text"), ("Came out because", "reason"), ("It said", "was_text"), ("It said it came out because", "was_reason"),
        *_POSITION), failure_said.export_rows, True),
    Table("Stops", "stops", "When each asset was stopped, planned or not, and what for.", (
        _ID, *_POSITION, ("Stopped (UTC)", "started"), ("Ran again (UTC)", "ended"), ("Day", "day"), ("Hours", "hours"),
        ("Planned", "planned"), ("Note", "note"), *_ORDER, ("Report", "report_number"), ("Report id", "report_id"),
        ("Recorded on", "on")), _stops),
    Table("Labour", "labour", "Hours booked to work orders.", (
        _ID, *_ORDER, ("On", "on"), ("Who", "who"), ("Hours", "hours"), ("Rate", "rate"), ("Cost", "cost"),
        ("Note", "note"), ("Rate is private", "rate_private")), _labour, True),
    Table("Parts used", "parts_used", "Parts used on work orders.", (
        _ID, *_ORDER, ("Part", "part"), ("Part number", "part_number"), ("Part id", "part_id"),
        ("Quantity", "quantity"), ("Cost each", "unit_cost"), ("Cost", "cost"), ("Note", "note")), _part_uses, True),
    Table("Planned parts", "planned_parts", "How many of a part a work order plans, where it says other than its tasks.", (
        ("Work order id", "work_order_id"), ("Part id", "part_id"), ("Work order", "number"), ("Part", "part"),
        ("Quantity", "quantity")), _planned_parts, True),
    Table("Other costs", "other_costs", "Anything else a work order cost.", (
        _ID, *_ORDER, ("Description", "description"), ("Amount", "amount")), _costs, True),
    Table("Consumables used", "consumables_used", "Consumables added at a position.", (
        _ID, ("On", "on"), ("Name", "name"), ("Quantity", "qty"), ("Unit", "unit"), ("Cost", "cost"), *_POSITION,
        ("Part id", "part_id"), *_ORDER, ("From", "from_location"), ("From id", "from_location_id"),
        ("Note", "note")), _consumables),
    Table("Measuring points", "measuring_points", "Counters, condition points and settings.", (
        _ID, ("Name", "name"), ("Kind", "kind"), ("Unit", "unit"), *SUBJECT, ("Alarm above", "alarm_above"),
        ("Alarm below", "alarm_below"), ("Source", "source"), ("Feed tag", "tag"), ("Created", "created"),
        *_RETIRED), _points),
    Table("Readings", "readings", "Readings entered, and for a point read by a feed the last of each day.", (
        _ID, ("Point", "point"), ("Point id", "point_id"), *SUBJECT, ("Date", "on"), ("Time", "at"),
        ("Value", "value"), ("Unit", "unit"), ("How", "how"), ("Note", "note"), ("Work order id", "work_order_id"),
        ("Struck out", "struck_out"), ("Struck out because", "voided_reason"), ("Replaced by", "replaced_by")),
        _readings),
    Table("Parts", "parts", "The parts catalogue.", (
        _ID, ("Part number", "part_number"), ("Name", "name"), ("Manufacturer", "manufacturer"), ("Unit", "unit"),
        ("Cost each", "unit_cost"), ("Item class", "item_class"), ("Item class id", "item_class_id"),
        ("Lead time (days)", "lead_time_days"), ("Repairable", "repairable"),
        ("Superseded by", "superseded_by_name"), ("Superseded by id", "superseded_by"), ("Notes", "notes"),
        ("Created", "created"), *_RETIRED), _parts),
    Table("Stock", "stock", "How many of each part are where.", (
        _ID, ("Part", "part"), ("Part id", "part_id"), ("Location", "location"), ("Location id", "location_id"),
        ("Quantity", "quantity"), ("Reorder point", "reorder_point"), ("Counted on", "counted_on"),
        ("Counted", "counted_quantity"), ("Shelf", "shelf"), ("Keep up to", "keep_up_to")), _stock),
    Table("Stock moves", "stock_moves", "The last 200 changes to each part's stock at each place.", (
        ("Stock id", "stock_id"), ("Part", "part"), ("Location", "location"), ("On", "on"), ("Change", "delta"),
        ("Reason", "reason"), *_ORDER), _stock_moves),
    Table("Trades", "trades", "The hourly rate and the hours a week set for each trade.", (
        ("Trade", "trade"), ("Hourly rate", "rate"), ("Hours a week", "hours")), _trades),
    Table("Part orders", "part_orders", "Parts ordered: from whom, for which store, and when they're expected.", (
        _ID, ("Part", "part"), ("Part id", "part_id"), ("Location", "location"), ("Location id", "location_id"),
        ("Status", "status"), ("Quantity", "quantity"), ("Received", "received"), ("Still to come", "to_come"),
        ("Supplier", "supplier"), ("Reference", "reference"), ("Ordered on", "placed"), ("Expected", "expected"),
        ("Price each", "unit_cost"), ("Note", "note"), ("Noted by", "by_name"), ("Cancelled on", "cancelled_on"),
        ("Cancelled because", "cancelled_reason")), _part_orders),
    Table("Parts received", "part_receipts", "Each time parts on order arrived.", (
        ("Receipt id", "receipt_id"), ("Part order id", "order_id"), ("Part", "part"), ("Location", "location"),
        ("Location id", "location_id"), ("On", "on"), ("Quantity", "quantity"), ("Price each", "unit_cost"),
        ("Note", "note"), ("Received by", "by_name"), ("Taken back on", "undone")), _part_receipts),
    Table("Position parts", "position_parts", "The parts listed for each position.", (
        _ID, *_POSITION, ("Part", "part"), ("Part id", "part_id"), ("Role", "role"), ("Quantity", "quantity"),
        ("Critical", "critical"), ("Keep at least", "min_on_hand"), ("Notes", "notes")), _parts_lists),
    Table("Functions", "functions", "What each position is there to do.", (
        _ID, *_POSITION, ("Function", "text"), ("Performance standard", "standard"), ("Function notes", "notes")),
        _functions),
    Table("Functional failures", "functional_failures", "The ways each function can be lost.", (
        _ID, ("Functional failure", "text"), ("Function", "function"), ("Function id", "function_id"),
        ("Performance standard", "standard"), ("Standard id", "standard_id"), ("Caused by ids", "caused_by_ids"),
        ("Functional failure notes", "notes")), _functional_failures),
    Table("Failure modes", "failure_modes", "Failure modes, with what was decided for each and why.", (
        _ID, *_POSITION, ("Failure mode", "text"), ("Function", "function_text"), ("Function id", "function_id"),
        ("Functional failure", "functional_failure"), ("Functional failure id", "functional_failure_id"),
        ("Hidden", "hidden"), ("Consequence", "consequence"), ("Effects", "effects"), ("Decision", "decision"),
        ("Run-to-failure basis", "rtf_basis"), ("On found", "on_found"), ("Action when it fails", "task_note"),
        ("Decision data", "decision_data"), ("Task", "tasks"), ("Task ids", "task_ids"),
        *((_FMEA_NAMES.get(k, fmea.LABELS[k]), k) for k in fmea.FIELDS), ("Failure mode notes", "notes"),
        ("Merged into", "merged_into"), *_RETIRED), _failure_modes),
    Table("Failure reports", "failure_reports", "Reports of failures and what came of them.", (
        _ID, ("Number", "number"), ("Title", "title"), ("Status", "status"), ("Occurred", "occurred_on"),
        ("Reported", "filed_on"), ("Found by", "found_by"), *_POSITION, ("Item", "item_name"),
        ("Serial", "item_serial"), ("Item id", "item_id"), ("Failure mode", "failure_mode"),
        ("Failure mode id", "failure_mode_id"), ("Consequence", "consequence"), ("Description", "description"),
        ("Something to look at", "to_look_at"), ("With", "with_name"), ("Asked", "with_note"),
        ("Answer due", "with_due"), ("Notes", "notes"), ("Attached", "links"), ("Investigation", "investigation"),
        ("Planned check", "check"), ("Check", "verification"), ("Earlier checks", "earlier_checks"),
        ("No fault found", "no_fault_found"),
        ("Closed on", "closed_on"), ("Closing", "closed"),
        ("Closed without a check that worked", "without_check"), ("Rejected", "rejected"), ("Reference", "reference")),
        _reports),
    Table("Report actions", "report_actions", "The corrective actions on failure reports.", (
        _ID, ("Report", "report_number"), ("Report id", "report_id"), ("Action", "what"), ("Owner", "owner"),
        ("Due", "due"), ("Status", "status"), ("Done on", "done_on"), ("What was done", "done_note"),
        ("Work order id", "work_order_id"), ("Work order elsewhere", "work_order_ref")), _report_actions),
    Table("Requests", "requests", "Problems people reported, and what became of each.", (
        _ID, ("Number", "number"), ("Reported on", "created_on"), ("Reported by", "by_name"), ("Priority", "priority"),
        ("What it says", "words"), *SUBJECT, ("State", "state"), ("Answered on", "answered_on"),
        ("Answered by", "answered_by"), ("Declined because", "declined_because"), ("Work order", "work_order"),
        ("Work order id", "work_order_id"), ("Its words are deleted on", "expires_on"),
        ("Words deleted on", "expired_on")), _requests),
    Table("Files", "files", "The documents, photos and links attached (the files aren't in here).", (
        _ID, ("What", "what"), ("Name", "name"), ("File", "file_name"), ("Kind", "kind"), ("Address", "url"),
        ("Size (bytes)", "size"), ("SHA-256", "sha256"), ("Added", "added_on"), ("Taken", "taken_on"), *SUBJECT,
        ("Attached to ids", "target_ids")), _files),
)


def table(file: str) -> Table:
    return next(t for t in TABLES if t.file == file)


def cells(row: Row, keys: list[str]) -> list[Any]:
    """The row's cells in the table's order. A list of words reads "a; b"; anything with
    more shape to it is written as JSON."""
    out = []
    for k in keys:
        v = row.get(k)
        if isinstance(v, (list, tuple)):
            v = _join(v) if all(isinstance(x, (str, int)) for x in v) else list(v)
        elif isinstance(v, dict) and not v:
            v = None
        out.append(v)
    return out


def _paced(rows: Iterator[Row]) -> Iterator[Row]:
    """The rows, with a pause now and then: a long export runs beside the pages other people
    are opening."""
    for n, row in enumerate(rows, start=1):
        yield row
        if n % _BREATHE == 0:
            time.sleep(0.001)


def _readme(m, workspace: str, counts: list[tuple[Table, int]]) -> list[tuple[str, str]]:
    zone = str(m.time_zone or "UTC")
    return [
        ("Workspace", workspace), ("Made on", f"{m.today()} ({zone})"), ("", ""),
        *[(t.name, f"{n:,} rows. {t.about}") for t, n in counts], ("", ""),
        ("Ids", "Each row starts with its record's id: the one the API and the app's addresses use. "
                "Columns ending in id point at a row of another table."),
        ("Dates", f"Year-month-day, in the workspace's time zone ({zone})."),
        ("Retired, struck out", "Kept and marked. What was removed (a document, a line of cost) is left out."),
        ("Leading '", "In the CSV files, text that starts with = + - or @ has a ' put before it, so a spreadsheet "
                      "shows it as text. The workbook and the JSON files have it as it was written."),
        ("Long text", f"An Excel cell holds {MAX_CELL_TEXT:,} characters; anything longer is cut there. "
                      "The CSV and JSON files have all of it."),
        ("While it was made", "People can keep working while this is made, so a change from that minute may be on "
                              "one table and not on another."),
    ]


def tables(m) -> list[Table]:
    """The tables an export of the workspace has: none of its work orders while they're turned off."""
    return [t for t in TABLES if work_management_on(m) or not t.orders]


def _no_progress(name: str, done: int, of: int) -> None:
    pass


def write_xlsx(m, out: IO[bytes], workspace: str = "", progress: Progress = _no_progress) -> dict[str, int]:
    """The whole workspace as a workbook: a sheet a table, and a Read me. Returns each
    table's row count."""
    reader, counts, every = Reader(m), [], tables(m)
    with XlsxWriter(out) as book:
        for i, t in enumerate(every):
            progress(t.name, i, len(every))
            keys = [k for _, k in t.columns]
            n = book.sheet(t.name, [h for h, _ in t.columns], (cells(row, keys) for row in _paced(t.rows(reader))),
                           [width(h, k) for h, k in t.columns])
            counts.append((t, n))
        book.sheet("Read me", ["About", "This file"], _readme(m, workspace, counts), [24, 100], wrap=True)
    return {t.file: n for t, n in counts}


_WIDE = {"path", "on", "position", "location", "name", "title", "text", "timing", "timing_text", "notes",
         "description", "instructions", "close_notes", "function", "function_text", "functional_failure", "tasks"}


def width(heading: str, key: str) -> int:
    if key == "on" and heading == "On":
        return 40
    if key == "id" or key.endswith("_id"):
        return 14
    return 32 if key in _WIDE else max(12, len(heading) + 2)


def write_zip(m, out: IO[bytes], workspace: str = "", progress: Progress = _no_progress) -> dict[str, int]:
    """The same tables as ``csv/<table>.csv`` and ``json/<table>.json`` (a list, one record a
    line, with rules and checklists as they are rather than as text). Returns each table's
    row count."""
    reader, counts, every = Reader(m), [], tables(m)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=4) as z:
        for i, t in enumerate(every):
            progress(t.name, i, len(every))
            counts.append((t, _zip_table(z, t, reader)))
        text = "\r\n".join(f"{a}: {b}" if a else "" for a, b in _readme(m, workspace, counts))
        z.writestr("Read me.txt", text.encode("utf-8-sig"))
    return {t.file: n for t, n in counts}


def _zip_table(z: zipfile.ZipFile, t: Table, reader: Reader) -> int:
    """One table into the zip, both ways, its rows made once: the zip takes one file at a
    time, so the JSON waits in a compressed scratch file meanwhile."""
    import gzip
    import shutil
    import tempfile

    keys = [k for _, k in t.columns]
    with tempfile.TemporaryFile() as scratch:
        with gzip.GzipFile(fileobj=scratch, mode="wb", compresslevel=1) as pack:
            lines = io.TextIOWrapper(pack, encoding="utf-8", errors="replace", write_through=False)

            def both() -> Iterator[list[Any]]:
                for n, row in enumerate(_paced(t.rows(reader))):
                    lines.write((",\n" if n else "\n") + json.dumps(
                        {k: row.get(k) for k in keys}, ensure_ascii=False, default=str, allow_nan=False))
                    yield cells(row, keys)

            lines.write("[")
            with z.open(f"csv/{t.file}.csv", "w") as f:
                count = write_csv(f, [h for h, _ in t.columns], both())
            lines.write("\n]\n")
            lines.flush()
            lines.detach()
        scratch.seek(0)
        with gzip.GzipFile(fileobj=scratch, mode="rb") as pack, \
                z.open(f"json/{t.file}.json", "w") as f:
            shutil.copyfileobj(pack, f, 1 << 20)
    return count


def filename(workspace: str, fmt: str, today: str) -> str:
    """"Maintenance <workspace> 2026-03-14.xlsx": letters, digits and spaces only."""
    import re

    stem = re.sub(r"[^A-Za-z0-9 _-]+", "", workspace or "").strip()[:60]
    return " ".join(x for x in ("Maintenance", stem, today) if x) + f".{fmt}"
