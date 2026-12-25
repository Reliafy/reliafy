"""The rows behind each figure: one for each visit, job, stop, cost or part it counts.

Every row says what it adds and to which parts of its figure (``adds``: {part: amount}), the month it falls in
and what it's on. The figures (``figures.py``) are sums of these and nothing else, whole, by month and by asset,
and the lists people open are these same rows, so a list always adds up to its figure.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta, timezone

from backend.maintenance.core.dates_costs import date_text
from backend.maintenance.core.terms import OPEN_STATUSES
from backend.maintenance.performance.availability import Availability
from backend.maintenance.performance.facts import Facts
from backend.maintenance.performance.overdue import band, overdue
from backend.maintenance.performance.visits import SKIPPED, Row, Visits, due_words
from backend.maintenance.stops import Spans, _utc, hours_of, merged, without

HOUR = 3600.0
PLANNED, UNPLANNED, OTHER = "planned", "unplanned", "other"
NO_REASON = "No reason given"


def months_of(start: str, end: str) -> list[str]:
    """Each month a period touches: ["2026-01", ...]."""
    out, (y, m) = [], (int(start[:4]), int(start[5:7]))
    while f"{y:04d}-{m:02d}" <= end[:7]:
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    return out


class Rows:
    """Each figure's rows, made when they're asked for and once."""

    def __init__(self, facts: Facts):
        self.f, self.m = facts, facts.m
        self._kept: dict[str, list[Row]] = {}
        self._visits: Visits | None = None
        self._availability: Availability | None = None
        self._entries: dict[str, dict[str, list[dict]]] | None = None
        self._by_id: dict[str, dict] | None = None

    def of(self, figure: str) -> list[Row]:
        if figure not in self._kept:
            self._kept[figure] = list(FIGURES[figure](self))
        return self._kept[figure]

    @property
    def visits(self) -> Visits:
        if self._visits is None:
            self._visits = Visits(self.f)
        return self._visits

    @property
    def availability(self) -> Availability:
        if self._availability is None:
            self._availability = Availability(self)
        return self._availability

    def finished(self) -> list[dict]:
        """The jobs closed in the period."""
        return [w for w in self.f.jobs if w["status"] == "closed" and self.f.within(w["closed"])]

    def job(self, id: str | None) -> dict | None:
        """A job by its id, in the part asked about or not."""
        if self._by_id is None:
            self._by_id = {w["id"]: w for w in self.f.jobs}
        return (self._by_id.get(id) or self.m.s.node(self.m.org, id, "WorkOrder")) if id else None

    # -- the figures' rows --

    def _visit_rows(self) -> Iterator[Row]:
        for v in self.visits.rows:
            yield {**v, "id": f"{v['target']}:{v['due']}", "month": v["due"][:7], "date": v["due"],
                   "adds": {v["outcome"]: 1}, "text": due_words(v), "key": v["why"]}

    def _overdue_rows(self) -> Iterator[Row]:
        for x in overdue(self.f):
            yield {**x, "id": (x["job"] or x["task"])["id"], "target": x["task"] and x["task"]["id"], "month": None,
                   "date": x["due"], "adds": {band(x["days"]): 1}, "text": "" if x["job"] else "No job raised yet"}

    def _work_rows(self) -> Iterator[Row]:
        for w in self.finished():
            part, why = self._came_from(w)
            yield self._of_job(w, {part: 1}, why)

    def _came_from(self, w: dict) -> tuple[str, str]:
        """Whether a job was planned, and what says so."""
        if self.f.by_event(w):
            return UNPLANNED, "Raised by an alarm" if self.f.r.one(w["id"], "ALARM_FOR") else "Raised by an event or a reading"
        if w["type"] == "corrective":
            return UNPLANNED, "Corrective"
        if w["package_id"] or w["task_ids"]:
            return PLANNED, "From the plan"
        if w["type"] in ("preventive", "inspection"):
            return PLANNED, w["type"].capitalize()
        return OTHER, "Other"

    def _repair_rows(self) -> Iterator[Row]:
        for w in self.finished():
            if w["type"] == "corrective":
                hours = sum(e["hours"] for e in self.entries("Labour", w["id"]))
                days = (date.fromisoformat(w["closed"]) - date.fromisoformat(w["opened"])).days
                yield self._of_job(w, {"days": max(0, days)} | ({"hours": hours} if hours else {}),
                                   "" if hours else "No hours logged")

    def _of_job(self, w: dict, adds: dict, text: str = "") -> Row:
        return {"id": w["id"], "job": w, "at": w["at"], "group": w["group"], "month": w["closed"][:7], "date": w["closed"],
                "adds": adds, "text": text}

    def entries(self, label: str, job_id: str) -> list[dict]:
        """A job's lines of labour, parts or other costs that stand."""
        if self._entries is None:
            self._entries = {}
            for kind in ("Labour", "PartUse", "Cost"):
                found: dict[str, list[dict]] = {}
                nodes = self.f.r.nodes(kind)
                # Hours at a private rate have it only for whoever runs the workspace (assigned.py).
                for e in self.m.with_rates(nodes) if kind == "Labour" else nodes:
                    on = None if e.get("removed") else self.f.r.one(e["id"], "OF")
                    if on:
                        found.setdefault(on, []).append(e)
                self._entries[kind] = found
        return self._entries[label].get(job_id) or []

    def job_costs(self, w: dict) -> dict:
        """What a job came to, as its own page adds it up for the same reader: {labour, parts, other}, with the hours
        that have no rate, those at a rate that's private to whoever runs the workspace, and the parts with no price."""
        labour, parts, other = (self.entries(k, w["id"]) for k in ("Labour", "PartUse", "Cost"))
        return {"labour": sum((e.get("rate") or 0) * e["hours"] for e in labour),
                "parts": sum((e.get("unit_cost") or 0) * e["quantity"] for e in parts),
                "other": sum(e["amount"] for e in other),
                "hours_no_rate": sum(e["hours"] for e in labour if e.get("rate") is None and not e.get("rate_private")),
                "hours_private": sum(e["hours"] for e in labour if e.get("rate") is None and e.get("rate_private")),
                "parts_no_price": sum(1 for e in parts if e.get("unit_cost") is None)}

    def _cost_rows(self) -> Iterator[Row]:
        for w in self.f.jobs:
            if w["status"] in OPEN_STATUSES or not self.f.within(w.get("closed")):
                continue
            c = self.job_costs(w)
            adds = {k: c[k] for k in ("labour", "parts", "other") if c[k]}
            missing = [f"{c['hours_no_rate']:g} h with no rate" if c["hours_no_rate"] else "",
                       f"{c['hours_private']:g} h at a private rate" if c["hours_private"] else "",
                       f"{c['parts_no_price']} part line{'s' if c['parts_no_price'] != 1 else ''} with no price"
                       if c["parts_no_price"] else ""]
            text = ", ".join(x for x in missing if x)
            if adds or text:
                yield self._of_job(w, adds, text) | {k: c[k] for k in ("hours_no_rate", "hours_private", "parts_no_price")}
        for u in self.f.r.nodes("ConsumableUse"):
            at = self.f.r.one(u["id"], "USED_AT")
            group = self.f.group(at)
            if u.get("removed") or not self.f.within(u["on"]) or group is None or not u.get("cost"):
                continue
            yield {"id": u["id"], "job": self.job(u.get("work_order_id")), "at": at, "group": group, "month": u["on"][:7],
                   "date": u["on"], "adds": {"other": u["cost"]}, "text": f"Consumable: {u['qty']:g} {u.get('unit') or ''}".strip()
                   + f" of {u['name']}"}

    def _deferred_rows(self) -> Iterator[Row]:
        for v in self.visits.rows:
            if v["outcome"] == SKIPPED or v["times_deferred"]:
                part = "skipped" if v["outcome"] == SKIPPED else "deferred"
                yield {**v, "id": f"{v['target']}:{v['due']}", "month": v["due"][:7], "date": v["due"], "adds": {part: 1},
                       "key": v["reason"] or NO_REASON, "text": due_words(v)}
        for w in self.f.jobs:
            on = w.get("visit_on")
            if not on or w["status"] == "cancelled" or not self.f.within(on):
                continue
            for x in w.get("released") or []:
                name = self.f.name(x["task_id"]) or "A task"
                yield {"id": f"{w['id']}:{x['task_id']}", "job": w, "target": x["task_id"], "at": w["at"], "group": w["group"],
                       "due": on, "month": on[:7], "date": on, "adds": {"left_off": 1}, "key": x.get("reason") or NO_REASON,
                       "text": f"{name} not done on this visit" + (f": {x['reason']}" if x.get("reason") else "")}

    def _part_rows(self) -> Iterator[Row]:
        for w in self.f.jobs:
            if w["status"] in OPEN_STATUSES or not self.f.within(w.get("closed")):
                continue
            for e in self.entries("PartUse", w["id"]):
                priced = e.get("unit_cost") is not None
                name = " ".join(str(e["part"]).split())
                number = str(e.get("part_number") or "").strip()
                yield self._of_job(w, {"quantity": e["quantity"], "cost": (e.get("unit_cost") or 0) * e["quantity"]},
                                   "" if priced else "No price") | {
                    "id": e["id"], "key": e.get("part_id") or f"{name.lower()}|{number.lower()}", "name": name,
                    "number": number, "part_id": e.get("part_id"), "priced": priced}

    def _people_rows(self) -> Iterator[Row]:
        for w in self.f.jobs:
            if w["status"] in OPEN_STATUSES or not self.f.within(w.get("closed")):
                continue
            for e in self.entries("Labour", w["id"]):
                who = " ".join(str(e.get("who") or "").split())
                on = "" if e["on"] == w["closed"] else f"Worked {date_text(e['on'], 'exact')}"
                yield self._of_job(w, {"hours": e["hours"]}, on) | {
                    "id": e["id"], "person": {"uid": e.get("uid"), "name": who} if e.get("uid") or who else None, "name": who}

    # -- downtime --

    def _month_windows(self) -> list[tuple[str, datetime, datetime]]:
        out = []
        for key in months_of(self.f.start, self.f.end):
            last = (date(int(key[:4]) + (key[5:] == "12"), int(key[5:]) % 12 + 1, 1) - timedelta(days=1)).isoformat()
            a, b = self.m._days_window(max(self.f.start, f"{key}-01"), min(self.f.end, last))
            out.append((key, a, b))
        return out

    def _downtime_rows(self) -> Iterator[Row]:
        """Each stop's hours in the period, once: at one asset, time two stops share counts for the one that began
        first, unplanned before planned; time when something it's inside was stopped too counts there. None while
        it was out of service. A stop over two months has a row for each."""
        f, m = self.f, self.m
        window = m._days_window(f.start, f.end)
        at_each: dict[str, list[dict]] = {}
        for x in f.r.nodes("Stop"):
            if not x.get("removed") and f.group(x["position_id"]) is not None:
                at_each.setdefault(x["position_id"], []).append(x)
        raw_at: dict[str, Spans] = {}
        for at in sorted(at_each, key=lambda p: len(f.chain(p))):
            above = merged([s for p in f.chain(at)[1:] for s in raw_at.get(p, [])])
            mine: Spans = []
            yield from self.stops_counted(at, at_each[at], window, above, mine)
            raw_at[at] = merged(mine)

    def stops_counted(self, at: str, stops: list[dict], window: tuple[datetime, datetime], taken: Spans, mine: Spans) -> Iterator[Row]:
        """One asset's stops, each with the hours none before it has counted (``taken``: those already counted
        elsewhere), a row for each month. ``mine`` gathers all the time it was stopped."""
        f, m = self.f, self.m
        months, laid_up = self._month_windows(), m._laid_up(at)
        for x in sorted(stops, key=lambda x: (bool(x["planned"]), x.get("started") or f"{x['day']}T", x["id"])):
            spans, plain = m._stop_time(x, laid_up, window)
            whole, all_plain = m._stop_time(x, [], window)
            stopped = hours_of(whole) + all_plain
            if not stopped:
                continue  # not in the period
            counted = without(spans, taken)
            taken = merged([*taken, *spans])
            mine += spans
            by_month = {key: hours_of(_within_window(counted, a, b)) for key, a, b in months}
            if plain:
                by_month[x["day"][:7]] = by_month.get(x["day"][:7], 0.0) + plain
            part = PLANNED if x["planned"] else UNPLANNED
            total = hours_of(counted) + plain
            shared = hours_of(spans) + plain - total
            first = next((k for k, h in by_month.items() if h), (x.get("day") or self._local(x["started"]))[:7])
            for key, h in by_month.items():
                if h or key == max(first, months[0][0]):
                    yield {"id": x["id"], "stop": x, "job": None, "at": at, "group": f.group(at), "month": key,
                           "date": max(f.start, (x.get("day") or self._local(x["started"]))[:10]), "adds": {part: h},
                           "text": self._stop_words(x, stopped, stopped - hours_of(spans) - plain, shared)}

    def _local(self, value: str) -> str:
        return f"{_utc(value).astimezone(self.m.tz or timezone.utc):%Y-%m-%d %H:%M}"

    def _stop_words(self, x: dict, stopped: float, out: float, shared: float) -> str:
        if x.get("hours"):
            when = f"{x['hours']:g} h that day"
        else:
            day, clock = self._local(x["started"]).split(" ")
            when = f"{date_text(day, 'exact')} {clock}"
            if x.get("ended"):
                end_day, clock = self._local(x["ended"]).split(" ")
                when += f" to {clock}" if end_day == day else f" to {date_text(end_day, 'exact')} {clock}"
            else:
                when += ", still stopped"
        bits = [when]
        if out > 0.005:
            bits.append(f"{_hours(out)} h while out of service, not counted")
        if shared > 0.005:
            bits.append(f"{_hours(shared)} h counted on another stop at the same time")
        return "; ".join(bits)


def _hours(value: float) -> str:
    return f"{round(value, 2):g}"


def _within_window(spans: Spans, a: datetime, b: datetime) -> Spans:
    return [(max(x, a), min(y, b)) for x, y in spans if x < b and y > a]


FIGURES: dict[str, Callable[[Rows], Iterator[Row]]] = {
    "visits": Rows._visit_rows, "overdue": Rows._overdue_rows, "work": Rows._work_rows, "repair": Rows._repair_rows,
    "downtime": Rows._downtime_rows, "availability": lambda rows: rows.availability.rows(), "cost": Rows._cost_rows, "deferred": Rows._deferred_rows, "parts": Rows._part_rows,
    "people": Rows._people_rows}
