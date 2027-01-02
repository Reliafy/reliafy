"""The figures: each a sum over its rows (``rows.py``), with how it's counted in a line, its parts, and an answer in
words that says how much there is behind it.

A share or an average is only given from ``ENOUGH`` of what it's of. Under that the answer is "Not enough yet" and
how much there is; with none at all it says there were none. Counts are always there beside a percentage.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from backend.maintenance.core.dates_costs import date_text
from backend.maintenance.performance import availability
from backend.maintenance.performance.facts import Facts
from backend.maintenance.performance.people import by_person, key_of
from backend.maintenance.performance.rows import Rows
from backend.maintenance.performance.visits import JUDGED, Row

#: The fewest visits, jobs or repairs a percentage or an average is given from.
ENOUGH = 5

#: Each figure's title, and its parts in order: (key, label).
TITLES = {"visits": "Done on time", "overdue": "Overdue now", "work": "Planned work", "repair": "Repair time",
          "downtime": "Downtime", "availability": "Availability and failures", "cost": "Cost", "deferred": "Deferred and skipped", "parts": "Parts used",
          "people": "Who did the work"}
PARTS: dict[str, tuple[tuple[str, str], ...]] = {
    "visits": (("on_time", "On time"), ("late", "Late"), ("deferred", "Deferred past its original window"),
               ("skipped", "Skipped"), ("waiting", "Still inside its window"), ("unjudged", "Couldn't be judged")),
    "overdue": (("to_7", "1 to 7 days"), ("to_30", "8 to 30 days"), ("to_90", "31 to 90 days"), ("over_90", "Over 90 days")),
    "work": (("planned", "Planned"), ("unplanned", "Not planned"), ("other", "Neither")),
    "repair": (("hours", "Hours logged"), ("days", "Days from raised to finished")),
    "downtime": (("unplanned", "Not planned"), ("planned", "Planned")),
    "availability": (("failures", "Failures"), ("unplanned", "Stopped, not planned"), ("planned", "Stopped, planned")),
    "cost": (("labour", "Labour"), ("parts", "Parts"), ("other", "Other")),
    "deferred": (("deferred", "Deferred"), ("skipped", "Skipped"), ("left_off", "Left off a visit")),
    "parts": (("quantity", "Quantity"), ("cost", "Cost")),
    "people": (("hours", "Hours logged"),)}
#: The parts a share is of, asked for as one: "3 of 6 visits" opens those six, and not what's beside them.
WHOLE: dict[str, dict[str, tuple[str, ...]]] = {"visits": {"due": JUDGED}, "work": {"either": ("planned", "unplanned")}}
#: What a figure doesn't count and says so, asked for by itself: its rows are in no other list.
ASIDE: dict[str, tuple[str, ...]] = {"availability": ("unnamed",)}

#: How each is counted, in a line, and what to know beside it.
HOW = {
    "visits": ("Visits due in the period and done inside their own window, as it was on the day.",
               "A visit is a task on its own, or a work package. One deferred past its original window isn't on time, "
               "whoever agreed to it; one skipped was missed."),
    "overdue": ("Late today, whatever the period: the same count as Home.",
                "Open work orders past their due date or their package's window, and tasks overdue with no work order open "
                "for them yet. One deferred is late once its new date has passed. The age is the days since each became late."),
    "work": ("Work orders closed in the period: planned, or not.",
             "Planned is work from the plan's dates, and any other preventive or inspection work order. Not planned is "
             "corrective work, and work raised by an alarm, an event or a reading."),
    "repair": ("Corrective work orders closed in the period, by the hours logged on them.",
               "They're people's hours: two people for 3 hours is 6. The days are from the day each was raised to the day it "
               "was closed, so one written up after the work was done is 0 days."),
    "downtime": ("Hours stopped in the period, from the stops recorded, counted once where they overlap.",
                 "An hour is not planned if either stop is. Time when something it's inside was stopped too counts there. Two "
                 "assets stopped at once count for each. A stop while it was out of service doesn't count."),
    "availability": ("How much of the time each asset wasn't stopped, and how often it failed: a count of what happened, not a forecast.",
                     "Availability is the share of an asset's time in service with no stop recorded on it. Its failures are its own "
                     "and those of everything inside it, as the failure ranking counts them: a repair counts once its failure mode "
                     "is named. The time between failures is its running time (by its operating plan or its hours counter, else all "
                     "the time, less what it was stopped) over how many there were. The time stopped is for each stop that wasn't "
                     f"planned. Either average is given from {availability.FEWEST}."),
    "cost": ("Work orders finished in the period, each at the total on its own page.",
             "In the month it was finished: labour is hours at their rate, parts are quantity at their price. Consumables used "
             "in the period are in Other."),
    "deferred": ("Visits due in the period that were deferred or skipped, and tasks left off one when it was closed.",
                "By the reason given. One deferred and still done inside its original window is on time all the same."),
    "parts": ("Parts on the work orders finished in the period.", "Their cost is the Parts in the cost above."),
    "people": ("Hours logged on the work orders finished in the period, by who worked them.",
               "On time, overdue and closed go by who a work order is assigned to, the first person named. Work with nobody "
               "named, or no work order yet, is nobody's. What each person's hours cost isn't shown.")}
#: The line for repair time when nobody logged any hours.
BY_DAYS = "Corrective work orders closed in the period, by the days from raised to finished: none have hours logged."
RANKING_NOTE = ("The failure ranking's downtime is a different figure: each failure times the downtime set on its failure mode or "
                "its class, whether or not a stop was recorded.")


def plural(n: float, one: str, many: str | None = None) -> str:
    return f"{number(n)} {one if n == 1 else many or one + 's'}"


def number(value: float, places: int = 1) -> str:
    text = f"{value:,.{places}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def hours_of(value: float) -> str:
    """Hours to two places, as the page's rows and tiles give them: a stop of 4 h 15 min is 4.25 h everywhere."""
    return f"{number(value, 2)} h"


def share_words(part: float, whole: float) -> str:
    """A share as a whole percentage, never 0% or 100% unless it's exactly none or all."""
    pct = 100 * part / whole
    if part and pct < 1:
        return "under 1%"
    if part != whole and pct > 99:
        return "over 99%"
    return f"{pct:.0f}%"


def add_up(rows: Iterable[Row]) -> dict[str, float]:
    out: dict[str, float] = {}
    for r in rows:
        for k, v in r["adds"].items():
            out[k] = out.get(k, 0) + v
    return out


def _tidy(sums: dict[str, float], places: int = 2) -> dict[str, float]:
    return {k: round(v, places) if isinstance(v, float) else v for k, v in sums.items()}


class Figures:
    """Every figure for one period and place."""

    def __init__(self, facts: Facts, rows: Rows, months: list[str]):
        self.f, self.rows, self.months = facts, rows, months

    def one(self, figure: str) -> dict[str, Any]:
        found = self.rows.of(figure)
        sums = add_up(found)
        by_month: dict[str, dict[str, float]] = {}
        for r in found:
            if r["month"]:
                into = by_month.setdefault(r["month"], {})
                for k, v in r["adds"].items():
                    into[k] = into.get(k, 0) + v
        parts = [{"key": k, "label": label, "value": _tidy(sums).get(k, 0)} for k, label in PARTS[figure]]
        out: dict[str, Any] = {"key": figure, "title": TITLES[figure], "how": HOW[figure][0],
                               "more": HOW[figure][1], "parts": parts, "notes": [],
               "count": len({r["id"] for r in found}), "months": {k: _tidy(v) for k, v in sorted(by_month.items())}}
        out |= getattr(self, f"_{figure}")(found, sums)
        out["notes"] = [n for n in out["notes"] if n]
        return out

    # -- the answers --

    def _visits(self, rows: list[Row], sums: dict) -> dict:
        due = int(sum(sums.get(k, 0) for k in JUDGED))
        on_time = int(sums.get("on_time", 0))
        waiting, unjudged = int(sums.get("waiting", 0)), int(sums.get("unjudged", 0))
        missed_new = sum(1 for r in rows if r["outcome"] == "deferred" and r["missed_new"])
        to_come = sum(1 for r in rows if r["outcome"] == "deferred" and not r["done_on"] and not r["missed_new"])
        why: dict[str, int] = {}
        for r in rows:
            if r["outcome"] == "unjudged":
                why[r["why"]] = why.get(r["why"], 0) + 1
        own_only = self.rows.visits.own_visit_only
        if not due:
            answer = "No visits were due in this period." if not waiting else "Nothing to judge yet."
        elif due < ENOUGH:
            answer = f"Not enough yet: {plural(due, 'visit')} due, {on_time} on time. A percentage is given from {ENOUGH}."
        else:
            answer = f"{number(on_time)} of {plural(due, 'visit')} on time: {share_words(on_time, due)}."
        return {"answer": answer, "of": due, "value": on_time, "share": on_time / due if due >= ENOUGH else None,
                "unjudged": [{"reason": k, "visits": n} for k, n in sorted(why.items(), key=lambda x: (-x[1], x[0]))],
                "notes": [
                    f"{plural(waiting, 'more visit is', 'more visits are')} still inside "
                    f"{'its window' if waiting == 1 else 'their windows'}: counted once that's over." if waiting else "",
                    f"{plural(unjudged, 'visit')} couldn't be judged and {'isn' if unjudged == 1 else 'aren'}'t counted: "
                    + "; ".join(f"{k[0].lower() + k[1:]} ({n})" for k, n in why.items()) + "." if unjudged else "",
                    f"Of the deferred, {plural(to_come, 'is', 'are')} still to do, and {'its new date hasn' if to_come == 1 else 'their new dates haven'}'t "
                    "passed." if to_come else "",
                    f"Of the deferred, {plural(missed_new, 'missed its', 'missed their')} new {'date' if missed_new == 1 else 'dates'} too." if missed_new else "",
                    f"{plural(own_only, 'work order was', 'work orders were')} raised before the plan's dates last changed: only the "
                    "visit each was raised for is counted, not any that passed while it was open." if own_only else ""]}

    def _overdue(self, rows: list[Row], sums: dict) -> dict:
        jobs = sum(1 for r in rows if r["job"])
        if not rows:
            return {"answer": "Nothing is overdue.", "work_orders": 0, "tasks": 0, "oldest": None}
        oldest = max(rows, key=lambda r: (r["days"], r["id"]))
        said = [plural(jobs, "work order") if jobs else "",
                plural(len(rows) - jobs, "task with no work order yet", "tasks with no work order yet") if len(rows) > jobs else ""]
        return {"answer": f"{' and '.join(x for x in said if x)} overdue. The oldest has been late for "
                          f"{plural(oldest['days'], 'day')}.",
                "work_orders": jobs, "tasks": len(rows) - jobs, "oldest": {"days": oldest["days"], "due": oldest["due"]}}

    def _work(self, rows: list[Row], sums: dict) -> dict:
        planned, unplanned, other = (int(sums.get(k, 0)) for k in ("planned", "unplanned", "other"))
        of = planned + unplanned
        if not rows:
            answer = "No work orders were closed in this period."
        elif of < ENOUGH:
            answer = (f"Not enough yet: {number(planned)} planned and {number(unplanned)} not planned. A percentage is given "
                      f"from {ENOUGH}.")
        else:
            answer = f"{number(planned)} of {plural(of, 'work order')} planned: {share_words(planned, of)}."
        return {"answer": answer, "of": of, "value": planned, "share": planned / of if of >= ENOUGH else None,
                "notes": [f"{plural(other, 'work order is', 'work orders are')} of the type Other, so neither: not in the "
                          "percentage." if other else ""]}

    def _repair(self, rows: list[Row], sums: dict) -> dict:
        timed = [r for r in rows if "hours" in r["adds"]]
        n, none = len(rows), len(rows) - len(timed)
        hours, days = sums.get("hours", 0), sums.get("days", 0)
        basis = "hours" if timed else "days" if rows else None
        if not rows:
            answer = "No corrective work orders were closed in this period."
        elif timed:
            of = f"{number(len(timed))} of {plural(n, 'repair')} with hours logged" if none else plural(n, "repair")
            answer = (f"Not enough yet: {of}, {hours_of(hours)} in all. An average is given from {ENOUGH}." if len(timed) < ENOUGH
                      else f"{hours_of(hours / len(timed))} a repair, over {of}.")
        else:
            answer = (f"Not enough yet: {plural(n, 'repair')}, none with hours logged. An average is given from {ENOUGH}."
                      if n < ENOUGH else f"{number(days / n)} days a repair from raised to finished, over {plural(n, 'repair')}: "
                                         "none have hours logged.")
        enough = len(timed) >= ENOUGH if timed else n >= ENOUGH
        return {"answer": answer, "how": BY_DAYS if basis == "days" else HOW["repair"][0], "basis": basis, "repairs": n, "with_hours": len(timed),
                "average_hours": round(hours / len(timed), 2) if len(timed) >= ENOUGH else None,
                "average_days": round(days / n, 2) if n >= ENOUGH else None, "of": len(timed) if timed else n,
                "value": (hours / len(timed) if timed else days / n) if enough else None,
                "notes": [f"{plural(none, 'repair has', 'repairs have')} no hours logged: not in the average of hours."
                          if none and timed else "",
                          f"From raised to finished: {number(days / n)} days a repair, over {plural(n, 'repair')}."
                          if timed and n >= ENOUGH else ""]}

    def _downtime(self, rows: list[Row], sums: dict) -> dict:
        unplanned, planned = sums.get("unplanned", 0), sums.get("planned", 0)
        stops = len({r["id"] for r in rows})
        going = len({r["id"] for r in rows if r["stop"].get("started") and not r["stop"].get("ended")})
        untimed = len({r["id"] for r in rows if r["stop"].get("hours")})
        sudden = len({r["id"] for r in rows if "unplanned" in r["adds"]})
        answer = "No stops were recorded in this period." if not stops else (
            f"{hours_of(unplanned)} not planned and {hours_of(planned)} planned, from {plural(stops, 'stop')}.")
        return {"answer": answer, "stops": stops, "unplanned_stops": sudden, "notes": [
            f"{plural(going, 'is', 'are')} still going, counted to now." if going else "",
            f"{plural(untimed, 'stop gives', 'stops give')} hours but no times, so an overlap with another can't be seen."
            if untimed else ""], "ranking": self._ranking(unplanned + planned)}

    def _availability(self, rows: list[Row], sums: dict) -> dict:
        return availability.figure(self.rows, rows, plural)

    def _ranking(self, here: float) -> dict:
        """The failure ranking's own downtime, beside this one, and why they aren't the same number."""
        out: dict[str, Any] = {"text": RANKING_NOTE, "hours": None, "failures": None}
        scope = self.f.scope
        if scope and scope["label"] == "Position":
            from backend.maintenance.failure_ranking import failure_ranking

            found = failure_ranking(self.f.m, scope["id"], window="range", since=self.f.start, until=self.f.end)
            hours, n = found["totals"]["downtime_hours"], found["totals"]["failures"]
            out |= {"hours": round(hours, 2), "failures": n,
                    "text": f"{RANKING_NOTE} For this period it has {hours_of(hours)} from {plural(n, 'failure')}."}
        return out

    def _cost(self, rows: list[Row], sums: dict) -> dict:
        total = sum(sums.values())
        jobs = [r for r in rows if "hours_no_rate" in r]
        no_rate = sum(r["hours_no_rate"] for r in jobs)
        private = sum(r["hours_private"] for r in jobs)
        no_price = sum(r["parts_no_price"] for r in jobs)
        so_far = [sum(self.rows.job_costs(w)[k] for k in ("labour", "parts", "other")) for w in self.f.jobs
                  if w["status"] not in ("closed", "cancelled")]
        so_far = [x for x in so_far if x]
        answer = "No costs were recorded on work finished in this period." if not total else (
            f"{number(total, 0)} on {plural(sum(1 for r in jobs if r['adds']), 'work order')}: "
            f"{number(sums.get('labour', 0), 0)} labour, {number(sums.get('parts', 0), 0)} parts, {number(sums.get('other', 0), 0)} other.")
        used = sum(r["adds"]["other"] for r in rows if "hours_no_rate" not in r)
        return {"answer": answer, "total": round(total, 2), "notes": [
            f"{number(used, 0)} of it is consumables, which aren't in a work order's own total." if used else "",
            f"{hours_of(no_rate)} have no rate, so they add nothing." if no_rate else "",
            f"Leaves out {hours_of(private)} at private rates, which only whoever runs the workspace is told." if private else "",
            f"{plural(no_price, 'line of parts has', 'lines of parts have')} no price, so {'it adds' if no_price == 1 else 'they add'} "
            "nothing." if no_price else "",
            f"{number(sum(so_far), 0)} so far on {plural(len(so_far), 'work order')} still open isn't in here." if so_far else ""]}

    def _deferred(self, rows: list[Row], sums: dict) -> dict:
        reasons: dict[str, dict[str, int]] = {}
        said: dict[str, str] = {}
        for r in rows:
            key = " ".join(r["key"].lower().split())
            said.setdefault(key, r["key"])
            into = reasons.setdefault(key, {})
            for k in r["adds"]:
                into[k] = into.get(k, 0) + 1
        deferred, skipped, left = (int(sums.get(k, 0)) for k in ("deferred", "skipped", "left_off"))
        anyway = sum(1 for r in rows if r.get("times_deferred") and r.get("outcome") == "on_time")
        waiting = sum(1 for r in rows if r.get("times_deferred") and r.get("outcome") == "waiting")
        said_of = [f"{plural(deferred, 'visit')} deferred" if deferred else "", f"{plural(skipped, 'visit')} skipped" if skipped else "",
                   f"{plural(left, 'task')} left off a visit" if left else ""]
        answer = "Nothing due in this period was deferred, skipped or left off." if not rows else (
            "; ".join(x for x in said_of if x) + ".")
        listed: list[dict[str, Any]] = [
            {"key": k, "reason": said[k], **{p: n.get(p, 0) for p, _ in PARTS["deferred"]}} for k, n in reasons.items()]
        listed.sort(key=lambda x: (-sum(x[p] for p, _ in PARTS["deferred"]), x["reason"].lower()))
        return {"answer": answer, "reasons": listed, "notes": [
            f"{plural(anyway, 'was', 'were')} deferred and done inside the original window all the same, so on time." if anyway else "",
            f"{plural(waiting, 'is', 'are')} still inside the original window." if waiting else ""]}

    def _parts(self, rows: list[Row], sums: dict) -> dict:
        by_part: dict[str, dict] = {}
        for r in rows:
            x = by_part.setdefault(r["key"], {"key": r["key"], "part_id": r["part_id"], "name": r["name"], "number": r["number"],
                                              "quantity": 0, "cost": 0.0, "jobs": set(), "no_price": 0})
            x["quantity"] += r["adds"]["quantity"]
            x["cost"] += r["adds"]["cost"]
            x["jobs"].add(r["job"]["id"])
            x["no_price"] += not r["priced"]
        listed = [{**x, "quantity": round(x["quantity"], 4), "cost": round(x["cost"], 2), "jobs": len(x["jobs"])}
                  for x in by_part.values()]
        listed.sort(key=lambda x: (-x["cost"], -x["quantity"], x["name"].lower()))
        answer = "No parts were used on work finished in this period." if not rows else (
            f"{plural(len(listed), 'different part')} on {plural(len({r['job']['id'] for r in rows}), 'work order')}, "
            f"{number(sums.get('cost', 0), 0)} in all.")
        return {"answer": answer, "listed": listed, "total": round(sums.get("cost", 0), 2)}

    def _people(self, rows: list[Row], sums: dict) -> dict:
        listed = by_person(self.rows.of)
        named = {key_of(r["person"]) for r in rows if r["person"]}
        by_nobody = sum(r["adds"]["hours"] for r in rows if not r["person"])
        jobs = len({r["job"]["id"] for r in rows})
        answer = "No hours were logged on work finished in this period." if not rows else (
            f"{hours_of(sums['hours'])} logged on {plural(jobs, 'work order')}"
            + (f" by {plural(len(named), 'person', 'people')}." if named else ", by nobody named."))
        return {"answer": answer, "listed": listed, "notes": [
            f"{hours_of(by_nobody)} have no name with them." if by_nobody and named else ""]}


def by_asset(f: Facts, rows: Rows) -> list[dict]:
    """The same figures for each asset, place or item: {kind, id, name, retired, visits: {on_time, of}, overdue,
    work: {planned, unplanned, other}, repair: {repairs, with_hours, hours}, downtime, cost}. The ones with the most
    unplanned downtime first, then the most overdue, then the dearest."""
    out: dict[tuple[str, str], dict] = {}
    for figure in ("visits", "overdue", "work", "repair", "downtime", "cost"):
        for r in rows.of(figure):
            row = out.setdefault(r["group"], {})
            into = row.setdefault(figure, {})
            for k, v in r["adds"].items():
                into[k] = into.get(k, 0) + v
            if figure == "repair":
                into["repairs"] = into.get("repairs", 0) + 1
                into["with_hours"] = into.get("with_hours", 0) + ("hours" in r["adds"])
    listed = []
    for group, x in out.items():
        visits, cost = x.get("visits", {}), _tidy(x.get("cost", {}))
        repair, down = x.get("repair", {}), _tidy(x.get("downtime", {}))
        listed.append(f.place(group) | {
            "visits": {"on_time": visits.get("on_time", 0), "of": sum(visits.get(k, 0) for k in JUDGED)},
            "overdue": sum(x.get("overdue", {}).values()),
            "work": {k: x.get("work", {}).get(k, 0) for k in ("planned", "unplanned", "other")},
            "repair": {"repairs": repair.get("repairs", 0), "with_hours": repair.get("with_hours", 0),
                       "hours": round(repair.get("hours", 0), 2)},
            "downtime": {k: down.get(k, 0) for k in ("unplanned", "planned")},
            "cost": {k: cost.get(k, 0) for k in ("labour", "parts", "other")} | {"total": round(sum(cost.values()), 2)}})
    listed.sort(key=lambda x: (-x["downtime"]["unplanned"], -x["overdue"], -x["cost"]["total"], x["name"].lower(), x["id"]))
    return listed


def month_label(key: str) -> str:
    return date_text(f"{key}-01", "month") or key
