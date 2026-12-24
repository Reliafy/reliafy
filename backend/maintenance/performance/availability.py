"""Each asset's availability, its failures and the time between them, over a period: from what was recorded.

* **Availability** is the share of the time an asset was in service that it wasn't stopped, by the stops recorded
  on it (as its own Downtime adds them up: a stop of the line it's in, or of a part of it, says when that
  stopped). In service is from when it first had an item fitted, less any time it was out of service. With no
  stop recorded there's none to give: nobody said it never stopped.
* **Failures** are the failure ranking's (``failure_ranking.py``): at the asset and everything inside it.
* **Mean time between failures** is its running time over its failures. The running time goes by the same basis as
  the ranking's: its operating plan, or its hours counter, or else all the time; less the time it was stopped,
  which a counter leaves out by itself.
* **A repair that named no failure mode** isn't one of the ranking's failures, so it's no failure here either. They
  are counted beside the figure and said, with a list of them.
* **Mean time stopped** is its unplanned stops' hours over how many there were.

A mean is given from ``FEWEST``, as the ranking judges a rate. They count what happened; none is a forecast.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Any

from backend.maintenance.core.terms import counts_as_failure
from backend.maintenance.failure_ranking import TOO_FEW, _events, _Hours, _not_reported
from backend.maintenance.performance.visits import Row
from backend.maintenance.stops import hours_of, without
from backend.services import time_zones

if TYPE_CHECKING:
    from backend.maintenance.performance.rows import Rows

#: The fewest failures, or stops, a mean is given from.
FEWEST = TOO_FEW
#: What the history says of a failure nobody reported, by the ranking's words for where it's from.
HOW = {"a repair": "Repaired", "removed for a failure": "Taken off because it failed",
       "found failed at an inspection": "Found failed at an inspection"}


class Availability:
    """The failures and stops of the assets in one read, and what each asset's come to."""

    def __init__(self, rows: Rows):
        self.rows_, self.f, self.m = rows, rows.f, rows.m
        self.hours = _Hours(self.m, None)
        self.window = self.m._days_window(self.f.start, self.f.end)
        self._failures: list[dict] | None = None
        self._unnamed: list[dict] = []
        self._at: dict[str, list[dict]] | None = None
        self._stops: dict[str, list[dict]] | None = None
        self._first: dict[str, str] | None = None

    # -- what was recorded --

    def rows(self) -> Iterator[Row]:
        """Every failure and every stop, once, where it's recorded."""
        for x in self.failures:
            yield self._row(x)
        yield from self.rows_.of("downtime")

    def rows_of(self, asset_id: str) -> list[Row]:
        """One asset's: the failures of it and everything inside it, and the stops recorded on it."""
        if self.f.group(asset_id) is None:
            return []  # not in the part asked about
        found = [self._row(x) for x in self._inside(asset_id)]
        found += self.rows_.stops_counted(asset_id, self.stops.get(asset_id) or [], self.window, [], [])
        return [{**r, "key": asset_id} for r in found]

    def rows_unnamed(self, asset_id: str | None = None) -> list[Row]:
        """The repairs that named no failure mode, with the work order each is on; one asset's, those inside it too."""
        orders = {w["id"]: w for w in self.f.r.nodes("WorkOrder")} if self.unnamed else {}
        return [{"id": x["id"], "job": orders.get(self.f.r.one_in(x["id"], "INCLUDES") or ""), "at": x["position_id"],
                 "group": self.f.group(x["position_id"]), "month": x["day"][:7], "date": x["day"], "key": asset_id,
                 "adds": {"unnamed": 1}, "text": "Repaired, with no failure mode named"}
                for x in self.unnamed if not asset_id or asset_id in self.f.chain(x["position_id"])]

    def _row(self, x: dict) -> Row:
        return {"id": x["id"], "job": None, "at": x["position_id"], "group": self.f.group(x["position_id"]), "failure": x,
                "month": x["day"][:7], "date": x["day"], "adds": {"failures": 1}, "text": x["text"]}

    @property
    def failures(self) -> list[dict]:
        """The period's failures in the part asked about: {id, position_id, day, text, report}, the reports and
        what the history says failed that no report is about, as the ranking counts them."""
        if self._failures is None:
            by_place: dict[str, list[dict]] = {}
            for r in self.f.r.nodes("FailureReport"):
                if r.get("position_id") and r.get("occurred_on") and counts_as_failure(r):
                    by_place.setdefault(r["position_id"], []).append(r)
            events: dict[str, list[dict]] = {}
            for e in _events(self.m, self._where_something_failed()):
                events.setdefault(e["position_id"], []).append(e)
            found = [{"id": r["id"], "position_id": at, "day": r["occurred_on"], "report": r,
                      "text": self._what("Failed", r.get("failure_mode_id"))} for at, reports in by_place.items() for r in reports]
            for at, its in events.items():
                reports = sorted(by_place.get(at) or [], key=lambda r: (r["occurred_on"], r["number"]))
                found += [{"id": f"failed:{e.get('fitment_id') or e['action_id']}", "position_id": at, "day": e["day"],
                           "report": None, "text": self._what(HOW[e["source"]], e["mode_id"])} for e in _not_reported(reports, its)]
            self._failures = [x for x in found if self._asked(x)]
            for at, repairs in self._repairs_unnamed().items():
                known = [*by_place.get(at, []), *({"id": id(e), "position_id": at, "occurred_on": e["day"]}
                                                  for e in events.get(at, []) if e["source"] != "a repair")]
                self._unnamed += [x for x in _not_reported(known, repairs) if self._asked(x)]
        return self._failures

    @property
    def unnamed(self) -> list[dict]:
        """The period's repairs that named no failure mode, in the part asked about: {id, position_id, day}. Not one
        whose failure is counted from a report, or from its item found failed or taken off (as the ranking matches
        a report to a repair)."""
        return self._unnamed if self.failures is not None else []

    def _asked(self, x: dict) -> bool:
        return self.f.within(x["day"]) and self.f.group(x["position_id"]) is not None

    def _repairs_unnamed(self) -> dict[str, list[dict]]:
        """By position: the one of the item repaired, or with nothing fitted there, the one its job is on."""
        r = self.f.r
        out: dict[str, list[dict]] = {}
        for a in r.nodes("Action"):
            if a.get("kind") == "repair" and not r.out(a["id"], "FOUND"):
                found = [at for on in r.out(a["id"], "ON") for at in r.out(on, "AT")] \
                    or [at for job in r.inn(a["id"], "INCLUDES") for at in r.out(job, "ON")]
                for at in {at for at in found if r.kind(at) == "position"}:
                    out.setdefault(at, []).append({"id": a["id"], "position_id": at, "day": str(a["on"])[:10]})
        return out

    def _where_something_failed(self) -> list[str]:
        """The positions whose history says something failed or was repaired."""
        r = self.f.r
        ended = [x["id"] for x in r.nodes("Fitment")
                 if not x.get("voided") and (x.get("found_failed") or x.get("end_reason") == "failure")]
        repaired = [on for a in r.nodes("Action") if a.get("kind") == "repair" for on in r.out(a["id"], "ON")]
        return sorted({at for x in (*ended, *repaired) for at in r.out(x, "AT") if r.kind(at) == "position"})

    def _what(self, how: str, mode_id: str | None) -> str:
        mode = self.f.name(mode_id)
        return f"{how}: {mode}" if mode else how

    @property
    def stops(self) -> dict[str, list[dict]]:
        if self._stops is None:
            self._stops = {}
            for x in self.f.r.nodes("Stop"):
                if not x.get("removed"):
                    self._stops.setdefault(x["position_id"], []).append(x)
        return self._stops

    def _inside(self, asset_id: str) -> list[dict]:
        if self._at is None:
            self._at = {}
            for x in self.failures:
                for at in self.f.chain(x["position_id"]):
                    self._at.setdefault(at, []).append(x)
        return self._at.get(asset_id) or []

    # -- what it comes to --

    def listed(self) -> list[dict]:
        """An asset a row: those with a stop or a failure of their own, those the table by asset has for a failure
        inside them, and the one asked about, which comes first. Then the most hours stopped and not planned."""
        scope = self.f.scope
        wanted = {r["at"] for r in self.rows_.of("downtime")} | {x["position_id"] for x in self.failures}
        wanted |= {group[1] for x in self.failures if (group := self.f.group(x["position_id"])) and group[0] == "position"}
        if scope and scope["label"] == "Position":
            wanted.add(scope["id"])
        found = [x for x in map(self.one, wanted) if x]
        return sorted(found, key=lambda x: (not scope or x["id"] != scope["id"], -x["stopped"]["unplanned"], -x["failures"], x["name"].lower(), x["id"]))

    def one(self, asset_id: str) -> dict | None:
        """What one asset's stops and failures come to; None with neither."""
        rows = self.rows_of(asset_id)
        if not rows:
            return None
        failures = sum(1 for r in rows if "failures" in r["adds"])
        stops = [r for r in rows if "failures" not in r["adds"]]
        unplanned, planned = (sum(r["adds"].get(k, 0.0) for r in stops) for k in ("unplanned", "planned"))
        sudden = len({r["id"] for r in stops if r["adds"].get("unplanned")})
        start = self._since(asset_id, min(r["date"] for r in rows))
        served, elapsed = self._in_service(asset_id, start)
        up = max(0.0, served - unplanned - planned)
        run, basis = self._ran(asset_id, start, up, elapsed) if failures >= FEWEST else (None, None)
        known = bool(stops) and served > 0
        return self.f.place(("position", asset_id)) | {
            "key": asset_id, "since": start, "in_service_hours": round(served, 2), "stops": len({r["id"] for r in stops}), "unplanned_stops": sudden,
            "stopped": {"unplanned": round(unplanned, 2), "planned": round(planned, 2)},
            "availability": up / served if known else None,
            "availability_unplanned": max(0.0, served - unplanned) / served if known else None,
            "failures": failures, "running_hours": run and round(run, 1), "running_from": basis,
            "mean_between": round(run / failures, 2) if run else None,
            "mean_stopped": round(unplanned / sudden, 2) if sudden >= FEWEST else None}

    def _since(self, asset_id: str, recorded: str) -> str:
        """The day it's counted from: when it, or something in it, first had an item fitted, or the first thing
        recorded on it if that was sooner; else the period's first."""
        if self._first is None:
            self._first = {}
            for x in self.f.r.nodes("Fitment"):
                day = "" if x.get("voided") else str(x.get("from") or "")[:10]
                for on in self.f.r.out(x["id"], "AT") if day else ():
                    for at in self.f.chain(on):
                        self._first[at] = min(day, self._first.get(at, day))
        first = self._first.get(asset_id)
        return max(self.f.start, min(first, recorded)) if first else self.f.start

    def _in_service(self, asset_id: str, start: str) -> tuple[float, float]:
        """Its hours in service from ``start`` to the period's end, or to now, and the hours there were."""
        a, b = self.m._days_window(start, self._until(asset_id))
        b = min(b, max(a, time_zones.now().astimezone(timezone.utc)))
        span: list[tuple[datetime, datetime]] = [(a, b)] if a < b else []
        return hours_of(without(span, self.m._laid_up(asset_id))), hours_of(span)

    def _until(self, asset_id: str) -> str:
        """The period's last day; for an asset that's been retired, the day its last item was taken off."""
        if not self.f.retired(asset_id):
            return self.f.end
        ends = [str(x.get("to") or "")[:10] for x in self.m._fitments_at(asset_id)]
        return min(self.f.end, max(self.f.start, *ends)) if ends and all(ends) else self.f.end

    def _ran(self, asset_id: str, start: str, up: float, elapsed: float) -> tuple[float | None, str | None]:
        """Its running time from ``start``, and what says so: "duty", "readings" or "continuous"."""
        first, last = date.fromisoformat(start), date.fromisoformat(self._until(asset_id))
        whole = hours_of([self.m._days_window(start, last.isoformat())])
        basis = self.hours.rate(asset_id)[1]
        full = self.hours.between(asset_id, first, last)
        run: float = full * (elapsed if basis == "readings" else up) / whole if whole else 0.0
        return (run, basis) if run > 0 else (None, basis)


# -- in words --

def up_words(share: float) -> str:
    """A share of the time, as the availability pages give it: "99.21%", never 100% if it stopped at all."""
    if share >= 1:
        return "100%"
    return "over 99.99%" if share > 0.9999 else f"{100 * share:.2f}%"


def mean_words(hours: float) -> str:
    return f"{hours:,.0f}" if hours >= 100 else f"{hours:,.1f}".rstrip("0").rstrip(".")


def figure(rows: Rows, found: list[Row], plural: Any) -> dict[str, Any]:
    """The figure's answer, its table (``listed``) and its notes."""
    av, scope = rows.availability, rows.f.scope
    listed = av.listed()
    failures = sum(1 for r in found if "failures" in r["adds"])
    stops = len({r["id"] for r in found if "failures" not in r["adds"]})
    mine = next((x for x in listed if scope and x["id"] == scope["id"]), None)
    if not found:
        answer = "No stops or failures were recorded in this period."
    elif mine:
        answer = " ".join(x for x in (_stopped_words(mine), _failed_words(mine, plural)) if x)
    else:
        said = [plural(failures, "failure") if failures else "", plural(stops, "stop") if stops else ""]
        assets = len({r["at"] for r in found})
        answer = f"{' and '.join(x for x in said if x)} recorded, on {plural(assets, 'asset')}."
    unstopped, unnamed = [x["name"] for x in listed if x["failures"] and not x["stops"]], len(av.unnamed)
    return {"answer": answer, "listed": listed, "fewest": FEWEST, "failures": failures, "stops": stops, "unnamed": unnamed, "notes": [
        f"{f'{unstopped[0]} has' if len(unstopped) == 1 else plural(len(unstopped), 'asset has', 'assets have')} failures and no stop "
        f"recorded, so no availability: it isn't known how long {'it was' if len(unstopped) == 1 else 'they were'} stopped." if unstopped else "",
        f"{plural(unnamed, 'repair')} named no failure mode, so {'it isn' if unnamed == 1 else 'they aren'}'t counted as "
        f"{'a failure' if unnamed == 1 else 'failures'} here." if unnamed else ""]}


def _stopped_words(x: dict) -> str:
    if x["availability"] is None:
        return f"No stops were recorded on {x['name']}."
    all_of = f"{x['name']} was available {up_words(x['availability'])} of the time"
    if not x["stopped"]["planned"]:
        return f"{all_of}: none of its stops were planned."
    return f"{all_of}, or {up_words(x['availability_unplanned'])} leaving out planned stops."


def _failed_words(x: dict, plural: Any) -> str:
    n = x["failures"]
    if not n:
        return "No failures were recorded."
    if n < FEWEST:
        return f"{plural(n, 'failure')}: too few to say how long between them."
    if x["mean_between"] is None:
        return f"{plural(n, 'failure')}. {x['name']}'s operating plan has no running time in the period, so there's no time between them."
    return f"{plural(n, 'failure')}: {mean_words(x['mean_between'])} h of running between them, on average."
