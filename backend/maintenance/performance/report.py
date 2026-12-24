"""A performance read: one period, one asset or place; the figures, and the list behind each.

A period is whole days in the workspace's time zone, the last 12 months when nobody says (from the first of the
month, 11 months back, so every month but this one is whole), and never past today: what's still to come isn't
performance. Overdue is as it stands today, whatever the period.

It reads a lot at once (every job there is), but a kind of record at a time and never holding the store, so
nobody's change waits for it.
"""

from __future__ import annotations

from typing import Any

from backend.maintenance import read_cache
from backend.maintenance.core.dates_costs import add_interval, date_text
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import _day
from backend.maintenance.core.terms import OPEN_STATUSES
from backend.maintenance.performance.facts import Facts, in_bulk
from backend.maintenance.performance.figures import (
    ASIDE, ENOUGH, PARTS, TITLES, WHOLE, Figures, _tidy, add_up, by_asset, month_label, plural,
)
from backend.maintenance.performance.people import BY_PERSON, as_named_now, matches, rates_seen
from backend.maintenance.performance.rows import Rows, months_of
from backend.maintenance.performance.visits import Row

#: Months read when nobody says, and the most in one read.
USUAL_MONTHS, MOST_MONTHS = 12, 60
#: Rows in one page of a list, unless asked, and at most; and assets in the summary's table.
PAGE, MOST_ROWS, MOST_ASSETS = 100, 500, 500


def summary(m, start=None, end=None, position_id=None, location_id=None) -> dict:
    """:meth:`~backend.maintenance.performance.ops.PerformanceOps.performance`."""
    first, last = period(m, start, end)
    scope = _scope(m, position_id, location_id)
    if _stop_going(m):  # its hours grow by the minute, so an answer isn't kept
        read = _summary(m, first, last, scope)
    else:
        key = ("performance", m.org, m.today(), str(m.tz), first, last, scope and scope["id"], rates_seen(m))
        read = read_cache.cached(m.s, key, lambda: _summary(m, first, last, scope), series=True)
    people = read["figures"]["people"]
    people["listed"] = as_named_now(m, people["listed"])
    return read


def listed(m, figure, start=None, end=None, position_id=None, location_id=None, part=None, month=None, asset_id=None,
           key=None, person=None, limit=PAGE, offset=0) -> dict:
    """:meth:`~backend.maintenance.performance.ops.PerformanceOps.performance_rows`."""
    first, last = period(m, start, end)
    if figure not in TITLES:
        raise Invalid(f"figure is one of {', '.join(TITLES)}.")
    parts = [k for k, _ in PARTS[figure]]
    whole, aside = WHOLE.get(figure, {}), ASIDE.get(figure, ())
    if part and part not in (*parts, *whole, *aside):
        raise Invalid(f"part of {figure} is one of {', '.join([*parts, *whole, *aside])}.")
    kinds = whole.get(part, (part,)) if part else ()
    if month and month not in months_of(first, last):
        raise Invalid("month is a month in the period, like 2026-11.")
    if person and figure not in BY_PERSON:
        raise Invalid(f"person narrows {', '.join(BY_PERSON)}.")
    scope = _scope(m, position_id, location_id)
    with in_bulk(m):
        f = Facts(m, first, last, scope)
        every = Rows(f)
        # One asset's failures and stops are its own list: those inside it count for it too.
        if part in aside:
            source = every.availability.rows_unnamed(key and str(key))
        else:
            source = every.availability.rows_of(str(key)) if figure == "availability" and key else every.of(figure)
        found = [r for r in source if (not kinds or any(k in r["adds"] for k in kinds)) and (not month or r["month"] == month)
                 and (not asset_id or r["group"][1] == asset_id) and (not key or _same(r.get("key"), key))
                 and (not person or matches(r, str(person)))]
        rows = sorted(_once(found, kinds), key=_order(figure, part), reverse=True)
        size, at = max(1, min(int(limit or PAGE), MOST_ROWS)), max(0, int(offset or 0))
        return {"figure": figure, "title": TITLES[figure], "part": part or None, "month": month or None, "start": first,
                "end": last, "total": len(rows), "offset": at, "limit": size, "adds": _tidy(add_up(rows)),
                "rows": [shown(f, r) for r in rows[at:at + size]]}


# -- what's asked --

def period(m, start, end) -> tuple[str, str]:
    today = m.today()
    last = min(_day(end, "last day", today), today)
    first = _day(start, "first day", add_interval(f"{last[:7]}-01", 1 - USUAL_MONTHS, "months"))
    if first > last:
        raise Invalid("The first day is in the future." if first > today else "The first day is after the last.")
    if len(months_of(first, last)) > MOST_MONTHS:
        raise Invalid(f"Ask about {MOST_MONTHS // 12} years at most.")
    return first, last


def _scope(m, position_id, location_id) -> dict | None:
    m._need_work_management()
    if position_id and location_id:
        raise Invalid("Give an asset or a place, not both.")
    if not position_id and not location_id:
        return None
    node = m._get(position_id or location_id, "Position" if position_id else "Location")
    if position_id and m._design_root_of(node["id"]):
        raise Invalid("This is a product's design: no work is done on it. Ask about an item built from it.")
    return node


def _stop_going(m) -> bool:
    return any(x.get("started") and not x.get("ended") and not x.get("removed") for x in m.s.nodes(m.org, "Stop"))


# -- the read --

def _summary(m, first: str, last: str, scope: dict | None) -> dict:
    with in_bulk(m):
        f = Facts(m, first, last, scope)
        rows, months = Rows(f), months_of(first, last)
        by_key = Figures(f, rows, months)
        figures = {k: by_key.one(k) for k in TITLES}
        assets = by_asset(f, rows)
        elsewhere = f.jobs_elsewhere
        return {
            "start": first, "end": last, "today": f.today, "enough": ENOUGH,
            "scope": {"kind": scope["label"].lower() if scope else "all", "id": scope and scope["id"],
                      "name": scope["name"] if scope else "Everything", "path": f.words(scope["id"]) if scope else "",
                      "above": f.above(scope["id"]) if scope else []},
            "months": [{"key": k, "label": month_label(k), "whole": _whole(k, first, last)} for k in months],
            "figures": figures,
            "assets": assets[:MOST_ASSETS], "assets_total": len(assets),
            "notes": [f"{plural(elsewhere, 'work order')} closed in the period on something outside {scope['name']} had lines "
                      "for it too (a round, or a package on what it's inside): counted there, not here."]
            if elsewhere and scope else [],
            "empty": not any(x["count"] for x in figures.values())}


def _whole(month: str, first: str, last: str) -> bool:
    """Whether a month is all in the period (it can still have days to go: the last one is cut at today)."""
    after = add_interval(f"{month}-01", 1, "months") or ""
    return first <= f"{month}-01" and (add_interval(after, -1, "days") or "") <= last


def _same(a, b) -> bool:
    return " ".join(str(a or "").lower().split()) == " ".join(str(b or "").lower().split())


def _once(rows: list[Row], kinds: tuple[str, ...] = ()) -> list[Row]:
    """A row for each thing: a stop over two months is one, with the hours of both."""
    out: dict[str, Row] = {}
    for r in rows:
        was = out.get(r["id"])
        adds = {k: v for k, v in r["adds"].items() if not kinds or k in kinds}
        if was is None:
            out[r["id"]] = {**r, "adds": dict(adds)}
            continue
        for k, v in adds.items():
            was["adds"][k] = was["adds"].get(k, 0) + v
    return list(out.values())


def _order(figure: str, part: str | None):
    """The biggest first where a row has a size, else the latest."""
    if figure == "overdue":
        return lambda r: (r["days"], r["id"])
    if figure == "downtime" or figure == "cost" or (figure == "repair" and part):
        return lambda r: (sum(r["adds"].values()), r["date"], r["id"])
    return lambda r: (r["date"], r["id"])


def shown(f: Facts, r: Row) -> dict:
    """A row as it's read: what it is, where, its job, what it adds and why."""
    w, target = r["job"], r.get("target")
    if r.get("stop"):
        stop = r["stop"]
        if stop.get("work_order_id"):
            w = f.m.s.node(f.m.org, stop["work_order_id"], "WorkOrder")
    out: dict[str, Any] = {
        "id": r["id"], "date": r["date"], "date_text": date_text(r["date"], "exact"),
        "at": {"kind": f.r.kind(r["at"]), "id": r["at"], "name": f.name(r["at"]), "path": f.words(r["at"])},
        "work_order": w and {"id": w["id"], "number": w["number"], "title": w["title"], "type": w["type"], "status": w["status"],
                             "open": w["status"] in OPEN_STATUSES, "opened": w["opened"], "closed": w.get("closed")},
        "plan": target and {"kind": f.r.kind(target), "id": target, "name": f.name(target)},
        "adds": _tidy(r["adds"]), "text": r["text"]}
    if r.get("failure"):
        report = r["failure"]["report"]
        out["report"] = report and {"id": report["id"], "label": f.m._report_label(report), "title": report["title"]}
    if "outcome" in r:
        out |= {k: r[k] for k in ("outcome", "due", "until", "done_on", "moved_to", "reason", "days_late", "missed_new")}
    if "days" in r:
        out |= {"due": r["due"], "days_late": r["days"]}
    for k in ("name", "number"):
        if k in r:
            out[k] = r[k]
    if r.get("person"):
        [now] = f.m._people_view([r["person"]])  # by the name they have now
        out["name"] = now["name"]
    return out
