"""When an asset was stopped, and for how long: recorded on a job, on a failure report, or on the asset itself.

A stop is from one time to another, or just a number of hours on a day. It can still be going (no end yet).
It's **planned** or not: by default unplanned on a breakdown's job or a failure report, planned on any other
job. One job can have several.

There is one record of a stop, whoever asks: a failure report shows its own stops and those on the jobs its
corrective actions link, and such a job shows the report's, so the downtime of a failure is typed once and
changed in one place.

**Downtime** over a period adds up an asset's own stops. Time counted by two stops at once counts once (as
unplanned, if either is). An asset out of service (laid up, being rebuilt) isn't meant to run, so a stop then
isn't downtime. The positions inside it are listed with their own, not added in: a pump that stops doesn't say
the whole line did.

New events (older logs replay unchanged):

* ``stop.added {id, position_id, started, ended, day, hours, planned, note, work_order_id, report_id, on, by}``:
  ``started`` and ``ended`` are moments in UTC (``ended`` null: still stopped), or ``day`` and ``hours``;
* ``stop.changed {id, changes, ran_again, on, by}``: any of those, but what it was recorded on; ``ran_again``:
  it was still stopped, and this says when it ran again;
* ``stop.removed {id, on, by}``: recorded by mistake; the graph forgets it, the log doesn't.

A ``Stop`` node is ``STOPPED`` at its position, and ``DURING`` its work order or failure report.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

from backend.maintenance.core.errors import Invalid, NotFound, work_management_on
from backend.maintenance.core.helpers import _day, _number, _text
from backend.maintenance.core.limits import LONG_TEXT
from backend.maintenance.core.measurements import _reading_time
from backend.maintenance.store import GraphStore, new_id
from backend.services import time_zones

MAX_STOPS = 50_000
MAX_HOURS = 366 * 24  # one stop given in hours: a year at most
MAX_LISTED = 200      # stops, or positions inside, in one answer
#: Downtime is asked over a year when nobody says how long.
USUAL_DAYS = 365
_UTC = "%Y-%m-%dT%H:%M:%SZ"
WHEN = "started ended day hours".split()

Spans = list[tuple[datetime, datetime]]


# ---- projectors ---------------------------------------------------------------------------

def _stop_added(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "Stop", {k: p.get(k) for k in (
        "position_id", *WHEN, "planned", "note", "work_order_id", "report_id", "on", "by")})
    s.put_edge(org, "STOPPED", p["id"], p["position_id"])
    for ref in (p.get("work_order_id"), p.get("report_id")):
        if ref:
            s.put_edge(org, "DURING", p["id"], ref)


def _stop_changed(s: GraphStore, org: str, p: dict) -> None:
    node = s.node(org, p["id"])
    if node is None:
        return
    at = p["changes"].get("position_id")
    if at and at != node["position_id"]:
        s.delete_edge(org, "STOPPED", p["id"], node["position_id"])
        s.put_edge(org, "STOPPED", p["id"], at)
    s.patch_node(org, p["id"], {**p["changes"], "changed": {"on": p["on"], "by": p.get("by")}})


def _stop_removed(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"removed": p["on"]})


PROJECTORS = {"stop.added": _stop_added, "stop.changed": _stop_changed, "stop.removed": _stop_removed}


# ---- adding spans up ------------------------------------------------------------------------

def merged(spans: Spans) -> Spans:
    """The same time with nothing counted twice."""
    out: Spans = []
    for a, b in sorted(x for x in spans if x[1] > x[0]):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def without(spans: Spans, taken: Spans) -> Spans:
    """``spans`` less the time in ``taken`` (both merged)."""
    out: Spans = []
    for a, b in spans:
        for x, y in taken:
            if y <= a or x >= b:
                continue
            if x > a:
                out.append((a, x))
            a = max(a, y)
            if a >= b:
                break
        if a < b:
            out.append((a, b))
    return out


def hours_of(spans: Spans) -> float:
    return sum((b - a).total_seconds() for a, b in spans) / 3600


def _utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


# ---- recording and reading ---------------------------------------------------------------------

class StopOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: an asset's stops and its downtime."""

    if TYPE_CHECKING:
        def __getattr__(self, name: str) -> Any: ...  # the rest of Maintenance

    def _stop_moment(self, value, what: str) -> str:
        _, at, _ = _reading_time(value, None, self.tz, time_zones.now(), what="stop")
        if at is None:
            raise Invalid(f"Give the time it {what} as well as the day, or just say how many hours it was stopped.",
                          agent=f"{'started' if what == 'stopped' else 'ended'} takes a time of day, like "
                                "2026-11-02T13:20; or give on (the day) and hours instead.")
        return _utc(at).strftime(_UTC)

    def _stop_when(self, started, ended, on, hours) -> dict:
        """When a stop was, checked: from and to, or hours on a day."""
        timed = started not in (None, "") or ended not in (None, "")
        if hours not in (None, ""):
            if timed:
                raise Invalid("Say from when to when, or how many hours: not both.")
            h = round(_number(hours, "hours it was stopped", 0, MAX_HOURS), 4)
            if h <= 0:
                raise Invalid("The hours it was stopped must be more than 0.")
            day = _day(on, "day it stopped", self.today())
            if on not in (None, "") and day > self.latest_day():
                raise Invalid("The day it stopped can't be in the future.")
            return {"started": None, "ended": None, "day": day, "hours": h}
        if started in (None, ""):
            raise Invalid("Say when it stopped, or how many hours it was stopped for.")
        start = self._stop_moment(started, "stopped")
        end = None if ended in (None, "") else self._stop_moment(ended, "ran again")
        if end is not None and end <= start:
            raise Invalid("It ran again after it stopped: check the two times.")
        return {"started": start, "ended": end, "day": None, "hours": None}

    def _stop_place(self, position_id) -> str:
        node = self.s.node(self.org, str(position_id or ""), "Position")
        if node is None or node.get("retired"):
            raise Invalid("Say which asset stopped: a position in the asset tree.")
        self._not_a_design(node["id"])
        return node["id"]

    def _live_stop(self, stop_id) -> dict:
        node = self._get(str(stop_id or ""), "Stop")
        if node.get("removed"):
            raise NotFound(f"Stop {stop_id}")
        return node

    def _one_going(self, position_id: str, but: str | None = None) -> None:
        """One stop at a time is still going at an asset."""
        for s in self._stops_at(position_id):
            if s["id"] != but and s.get("started") and not s.get("ended"):
                raise Invalid("It's already down as stopped, since "
                              f"{self._moment_words(s['started'])}: say when it ran again first.")

    def _moment_words(self, value: str) -> str:
        from backend.maintenance.core.dates_costs import date_text

        local = _utc(value).astimezone(self.tz or timezone.utc)
        return f"{date_text(local.date().isoformat(), 'exact')} {local:%H:%M}"

    def add_stop(self, position_id=None, work_order_id=None, report_id=None, started=None, ended=None, on=None,
                 hours=None, planned=None, note="") -> dict:
        """An asset's stop: from ``started`` to ``ended`` (not given: still stopped), or ``hours`` on a day.
        On a work order or a failure report, the position is that one's unless another is given."""
        usual, unplanned = None, True
        if work_order_id not in (None, "") and report_id not in (None, ""):
            raise Invalid("A stop is recorded on a work order or on a failure report, not both: one linked to the "
                          "other shows it too.")
        if work_order_id not in (None, ""):
            self._need_work_management()
            if not self.cmms:
                raise Invalid("Work orders aren't available on your account: record the stop on the asset or on its "
                              "failure report.")
            wo = self._get(str(work_order_id), "WorkOrder")
            usual = self._work_position(self.s.out(self.org, wo["id"], "ON")[0])
            unplanned = wo.get("type") == "corrective"
        elif report_id not in (None, ""):
            usual = self._get(str(report_id), "FailureReport")["position_id"]
        at = self._stop_place(position_id or usual)
        when = self._stop_when(started, ended, on, hours)
        if when["started"] and not when["ended"]:
            self._one_going(at)
        self._quota("Stop", MAX_STOPS, what="stops")
        sid = new_id()
        self._emit("stop.added", {
            "id": sid, "position_id": at, **when, "planned": not unplanned if planned is None else bool(planned),
            "note": _text(note, "note", max_len=LONG_TEXT), "work_order_id": work_order_id or None,
            "report_id": report_id or None, "on": self.today(), "by": self.actor})
        return self._stop_view(self._live_stop(sid))

    def update_stop(self, stop_id, **changes) -> dict:
        """Change a stop: its times (or hours and day), planned, note, or which position stopped."""
        node = self._live_stop(stop_id)
        out: dict[str, Any] = {}
        when: dict[str, Any] = {k: changes[k] for k in ("started", "ended", "on", "hours") if k in changes}
        if when:
            timed = bool(when.get("started") or when.get("ended")) or (bool(node.get("started")) and not when.get("hours"))
            keys = {"started", "ended"} if timed else {"on", "hours"}
            day = node.get("day") or time_zones.day_of(_utc(node["started"]), self.tz)
            held: dict[str, Any] = {"started": node.get("started"), "ended": node.get("ended"), "on": day,
                                    "hours": node.get("hours")}
            if timed and when.get("hours") not in (None, ""):
                keys.add("hours")  # both given: refused
            out = self._stop_when(**{k: when.get(k, held[k]) if k in keys else None for k in held})
        if changes.get("position_id"):
            out["position_id"] = self._stop_place(changes["position_id"])
        if changes.get("planned") is not None:
            out["planned"] = bool(changes["planned"])
        if changes.get("note") is not None:
            out["note"] = _text(changes["note"], "note", max_len=LONG_TEXT)
        out = {k: v for k, v in out.items() if node.get(k) != v}
        if out:
            after = {**node, **out}
            if after.get("started") and not after.get("ended"):
                self._one_going(after["position_id"], but=node["id"])
            ran_again = bool(node.get("started")) and not node.get("ended") and bool(after.get("ended") or after.get("hours"))
            self._emit("stop.changed", {"id": node["id"], "changes": out, "ran_again": ran_again, "on": self.today(),
                                        "by": self.actor})
        return self._stop_view(self._live_stop(node["id"]))

    def remove_stop(self, stop_id) -> dict:
        """Take a stop off, recorded by mistake."""
        node = self._live_stop(stop_id)
        self._emit("stop.removed", {"id": node["id"], "on": self.today(), "by": self.actor})
        return {"removed": node["id"]}

    # -- reading --

    def _stops_at(self, position_id: str) -> list[dict]:
        return [x for x in self.s.inn(self.org, position_id, "STOPPED") if not x.get("removed")]

    def _laid_up(self, position_id: str) -> Spans:
        """When a position, or what it's inside, was out of service: whole days in the workspace's zone."""
        tz, far = self.tz or timezone.utc, date(2199, 12, 31)

        def midnight(day: str | None) -> datetime:
            d = date.fromisoformat(day) if day else far
            return datetime(d.year, d.month, d.day, tzinfo=tz).astimezone(timezone.utc)
        return merged([(midnight(a), midnight(b)) for a, b in self._out_spans(position_id)])

    def _stop_view(self, node: dict, laid_up: dict[str, Spans] | None = None) -> dict:
        """A stop as it's read: its times in the workspace's zone (started_local, ended_local) and in UTC, its
        hours so far, and counted_hours: what counts as downtime, less any time out of service."""
        at = node["position_id"]
        laid_up = {} if laid_up is None else laid_up
        if at not in laid_up:
            laid_up[at] = self._laid_up(at)
        going = bool(node.get("started")) and not node.get("ended")
        spans, plain = self._stop_time(node, laid_up[at])
        total = node["hours"] if node.get("hours") else hours_of(self._stop_time(node, [])[0])
        place = self.s.node(self.org, at) or {}
        shown = self.cmms and work_management_on(self)  # no link to a job this account couldn't open
        wo = shown and node.get("work_order_id") and self.s.node(self.org, node["work_order_id"], "WorkOrder")
        report = node.get("report_id") and self.s.node(self.org, node["report_id"], "FailureReport")

        def local(value: str | None) -> str | None:
            return f"{_utc(value).astimezone(self.tz or timezone.utc):%Y-%m-%dT%H:%M}" if value else None
        return {
            "id": node["id"], "position": {"id": at, "name": place.get("name", "")},
            "started": node.get("started"), "ended": node.get("ended"), "started_local": local(node.get("started")),
            "ended_local": local(node.get("ended")), "day": node.get("day"), "going": going,
            "hours": round(total, 2), "counted_hours": round(hours_of(spans) + plain, 2),
            "planned": bool(node.get("planned")), "note": node.get("note") or "", "by": node.get("by"), "on": node.get("on"),
            "work_order": {k: wo[k] for k in ("id", "number", "title")} if wo else None,
            "report": {"id": report["id"], "label": self._report_label(report), "title": report.get("title")}
            if report else None,
        }

    def _stop_time(self, node: dict, laid_up: Spans, window: tuple[datetime, datetime] | None = None) -> tuple[Spans, float]:
        """A stop's time that counts: its spans (from and to), or its hours on a day."""
        if node.get("hours"):
            d = date.fromisoformat(node["day"])
            noon = datetime(d.year, d.month, d.day, 12, tzinfo=self.tz or timezone.utc).astimezone(timezone.utc)
            out = any(a <= noon < b for a, b in laid_up) or (window and not window[0] <= noon < window[1])
            return [], 0.0 if out else node["hours"]
        a = _utc(node["started"])
        b = _utc(node["ended"]) if node.get("ended") else max(a, time_zones.now().astimezone(timezone.utc))
        if window:
            a, b = max(a, window[0]), min(b, window[1])
        return without([(a, b)] if a < b else [], laid_up), 0.0

    def _stops_shown(self, *owners: str) -> list[dict]:
        """The stops recorded on any of these work orders and failure reports, the latest first."""
        seen: dict[str, dict] = {}
        laid_up: dict[str, Spans] = {}
        for owner in owners:
            for x in self.s.inn(self.org, owner, "DURING"):
                if x["label"] == "Stop" and not x.get("removed"):
                    seen[x["id"]] = x
        rows = sorted(seen.values(), key=lambda x: (x.get("started") or f"{x['day']}T12", x["id"]), reverse=True)
        return [self._stop_view(x, laid_up) for x in rows[:MAX_LISTED]]

    def _work_order_stops(self, wo: dict, position_id: str | None) -> dict:
        """For a work order's read: its stops, with those of the failure reports it's a corrective action of, and
        what a new one starts from: the position (or null) and whether it's planned."""
        return {"stops": self._stops_shown(wo["id"], *(r["id"] for r in wo.get("failure_reports") or [])),
                "stop_starts": {"position_id": position_id, "planned": wo.get("type") != "corrective",
                                "above": self._above(position_id) or [
                                    {"id": x["id"], "name": x["name"]} for x in wo.get("line_positions") or []]}}

    def _report_stops(self, report: dict) -> dict:
        """The same for a failure report: its own, and those on the work orders its corrective actions link."""
        jobs = [a["work_order_id"] for a in report.get("actions") or [] if a.get("work_order_id")]
        return {"stops": self._stops_shown(report["id"], *dict.fromkeys(jobs)),
                "stop_starts": {"position_id": report["position_id"], "planned": False,
                                "above": self._above(report["position_id"])}}

    def _above(self, position_id: str | None) -> list[dict]:
        """The position and those it's inside, the nearest first: what may have stopped."""
        if not position_id:
            return []
        node = self.s.node(self.org, position_id) or {}
        return [{"id": position_id, "name": node.get("name", "")},
                *({"id": a["id"], "name": a["name"]} for a in reversed(self._position_path(position_id)))]

    def downtime(self, position_id: str, start=None, end=None) -> dict:
        """An asset's downtime from ``start`` to ``end`` (days, both included; by default the last year): the hours
        it was stopped, planned and not, each stop, when it was out of service, and the same hours for each
        position inside it that stopped."""
        node = self._get(str(position_id or ""), "Position")
        last = _day(end, "last day", self.today())
        first = _day(start, "first day", (date.fromisoformat(last) - timedelta(days=USUAL_DAYS - 1)).isoformat())
        if first > last:
            raise Invalid("The first day is after the last.")
        window = self._days_window(first, last)
        laid_up: dict[str, Spans] = {}
        rows, totals = self._downtime_at(node["id"], window, laid_up)
        inside: list[dict[str, Any]] = []
        for pid in self._report_scope(node["id"])[1:]:
            if len(inside) >= MAX_LISTED:
                break
            if not self._stops_at(pid):
                continue
            its, sums = self._downtime_at(pid, window, laid_up)
            if its:
                place = self.s.node(self.org, pid) or {}
                inside.append({"id": pid, "name": place.get("name", ""), "stops": len(its), **sums})
        inside.sort(key=lambda x: (-x["total_hours"], x["name"].lower()))
        out = [(max(x, window[0]), min(y, window[1])) for x, y in laid_up.get(node["id"], self._laid_up(node["id"]))
               if x < window[1] and y > window[0]]
        return {"position": {"id": node["id"], "name": node.get("name", "")}, "from": first, "to": last,
                "time_zone": self.time_zone, **totals,
                "stops": [self._stop_view(x, laid_up) for x in rows[:MAX_LISTED]], "stops_total": len(rows),
                "out_of_service_hours": round(hours_of(out), 2), "inside": inside}

    def _days_window(self, first: str, last: str) -> tuple[datetime, datetime]:
        """From the start of one day to the end of another, in the workspace's zone."""
        tz = self.tz or timezone.utc
        a, b = date.fromisoformat(first), date.fromisoformat(last) + timedelta(days=1)
        return (datetime(a.year, a.month, a.day, tzinfo=tz).astimezone(timezone.utc),
                datetime(b.year, b.month, b.day, tzinfo=tz).astimezone(timezone.utc))

    def _downtime_at(self, position_id: str, window, laid_up: dict[str, Spans]) -> tuple[list[dict], dict]:
        """A position's stops in the window, the latest first, and its hours."""
        if position_id not in laid_up:
            laid_up[position_id] = self._laid_up(position_id)
        rows: list[dict] = []
        spans: dict[bool, Spans] = {True: [], False: []}
        plain = {True: 0.0, False: 0.0}
        for x in self._stops_at(position_id):
            touches, given = self._stop_time(x, [], window)
            if not touches and not given:
                continue
            rows.append(x)
            counted, h = self._stop_time(x, laid_up[position_id], window)
            spans[bool(x.get("planned"))] += counted
            plain[bool(x.get("planned"))] += h
        rows.sort(key=lambda x: (x.get("started") or f"{x['day']}T12", x["id"]), reverse=True)
        unplanned = merged(spans[False])
        planned = without(merged(spans[True]), unplanned)
        un, pl = hours_of(unplanned) + plain[False], hours_of(planned) + plain[True]
        return rows, {"unplanned_hours": round(un, 2), "planned_hours": round(pl, 2), "total_hours": round(un + pl, 2)}
