"""What a proposed work package may hold, and how it keeps its tasks' own schedules (``propose_packages``).

* **A calendar rule is kept as it is.** Tasks on a pattern ("the first Monday of September, every
  year") are drafted together only when they share it, in a package with that same pattern, on the
  dates they had. The same for a season. What a package can't hold (dates left out, an interval at
  shutdowns) stays on its own, with the reason.
* **Tasks by operating hours are drafted together** when they go by the same hours counter: the
  shortest interval sets the visits, and a longer one that is a whole number of them goes on every
  Nth visit. They count from the reading that puts their first visits where the tasks are due.
* **No task is drafted into visits that come too far apart for a limit of its own** ("500 hours or
  6 months" at an hour a day): it's left out, with the reason. One whose first visit alone would be
  late is drafted with a warning. A limit set by law, or on a task that prevents a failure with a safety
  or environmental consequence, has no room to spare (firm_limits.py): it's drafted at its own interval
  where the closest one (every 30 days as monthly) would run past it.

Nothing here is saved: no events.
"""

from __future__ import annotations

import json
import math
from datetime import date

from backend.maintenance import how_often
from backend.maintenance import task_season as _task_season
from backend.maintenance.core.cadence import HourCadence
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import shortened
from backend.maintenance.core.limits import LATEST_DAY, _DAYS_PER
from backend.maintenance.core.measurements import _counter_on, _is_calendar, _on_event_only, _subject, _task_point
from backend.maintenance.firm_limits import Firm, shortest_days
from backend.maintenance.package_limits import MAX_NTH, compare, every_words, late_words, nth_word, own_limits, plus_days
from backend.maintenance.rcm_decisions import norm_unit
from backend.maintenance.schedule import Cadence

#: How many of a pattern's dates a draft's are checked against.
CHECK_DATES = 24
#: How much shorter than a task's own interval its visits may come (the ±10% its cadence is grouped by).
EARLY = 0.10


def pattern_fields(rule: dict) -> dict:
    """A task's calendar rule as a package's cadence arguments (every, unit, weekday, nth, day, month)."""
    every, unit = how_often.interval_of(rule)
    out = {"every": every, "unit": unit}
    if rule["kind"] == "weekly":
        out["weekday"] = rule["weekdays"][0].lower()
    for key in ("nth", "day", "month"):
        if rule.get(key) is not None:
            out[key] = rule[key]
    if rule.get("weekday"):
        out["weekday"] = rule["weekday"].lower()
    return out


def rule_name(rule: dict) -> str:
    """A rule as part of a package's name: "first Monday of September"."""
    return how_often.describe(rule).removeprefix("the ").removesuffix(", every year")


class PackageDraftOps:
    """The parts of ``propose_packages`` that keep a task's own schedule (added to ``Maintenance``)."""

    def _why_not_drafted(self, task: dict) -> str | None:
        """Why a task can't be in any proposed package by how it's scheduled, or None."""
        if _on_event_only(task):
            return "raised by an event, not on a date"
        if (task.get("rule") or {}).get("kind") == "shutdowns":
            return "done at a planned shutdown: it waits for its position's next one"
        if task.get("excluding"):
            return (f"{_task_season.describe({'excluding': task['excluding']})}: a package can't leave dates out, so it "
                    "keeps them on its own")
        unit = norm_unit(task["unit"])
        if _is_calendar(task["unit"]):
            if task.get("also_unit") and not _is_calendar(task["also_unit"]):
                return (f"by use as well ({task['also_interval']:g} {task['also_unit']}): a calendar package holds "
                        "tasks by the calendar alone")
            return None
        if unit != "hours":
            return f"by use, in {task['unit']}: packages go by the calendar or by operating hours"
        return None

    # -- a calendar rule, and a season --

    def _kept_pattern(self, task: dict) -> dict:
        """What a calendar task's package must keep: {fields (cadence arguments, from its first date),
        first, rule_text, name, season} for a task on a rule; only season (or None) for a plain interval.
        ValueError when a package's dates wouldn't be the rule's."""
        out = {"season": task.get("season") or None, "season_text": _task_season.describe({"season": task.get("season")})}
        rule = task.get("rule")
        if not rule:
            return out
        today = self.today()
        own = how_often.cadence(rule, task["start"])
        found = own.on_or_after(today)
        if found is None:
            raise ValueError("its pattern has no date to come")
        fields = pattern_fields(rule)
        drafted = Cadence(fields["every"], fields["unit"], found.isoformat(), weekday=fields.get("weekday"),
                          nth=fields.get("nth"), day=fields.get("day"), month=fields.get("month"))
        if drafted.dates(found, LATEST_DAY, limit=CHECK_DATES) != own.dates(found, LATEST_DAY, limit=CHECK_DATES):
            raise ValueError(f"{how_often.describe(rule)}: a package can't keep those dates")
        return {**out, "fields": fields, "first": found.isoformat(), "rule_text": how_often.describe(rule),
                "name": rule_name(rule)}

    @staticmethod
    def _pattern_key(kept: dict) -> str:
        """Tasks share a visit only when they keep the same pattern, on the same dates, in the same season."""
        return json.dumps([kept.get("fields"), kept.get("first"), kept.get("season")], sort_keys=True)

    # -- by operating hours --

    def _hours_home(self, task: dict, subject: dict) -> tuple[dict | None, dict | None, str | None]:
        """Where a task by operating hours could be packaged: (its counter, the position that's on, None),
        or (None, None, why not)."""
        point = _task_point(self.s, self.org, task)
        if point is None:
            return None, None, "by use: no hours counter to go by"
        home = _subject(self.s, self.org, point)
        counted = home and home["label"] == "Position" and _counter_on(self.s, self.org, home["id"], "hours")
        if not counted or counted["id"] != point["id"] or not self._in_area(home, subject):
            return None, None, (f"by use, on {point.get('name') or 'its own counter'}: a package goes by the hours counter "
                                "of a position its tasks are on or inside")
        return point, home, None

    def _hours_drafts(self, group: dict) -> tuple[list[dict], list[dict]]:
        """(drafts, left out) for tasks by operating hours on one counter and trade. group: {point, home,
        trade, tasks: [{row, task, limits}]}."""
        drafts, left_out = [], []
        remaining = []
        for x in sorted(group["tasks"], key=lambda x: (x["task"]["interval"], x["row"]["name"].lower(), x["row"]["id"])):
            if x["limits"][0].get("due_at_reading") is None:
                left_out.append({**_brief(x["row"]), "why": "by use: its hours counter needs a reading first"})
            else:
                remaining.append(x)
        while remaining:
            every = max(1, math.floor(remaining[0]["task"]["interval"] + 1e-9))
            on, rest = [], []
            for x in remaining:
                own = float(x["task"]["interval"])
                nth = min(MAX_NTH, math.floor(own / every + 1e-9))
                (on if nth and nth * every >= own * (1 - EARLY) - 1e-9 else rest).append((x, nth))
            if not on:  # a fraction of an hour: no package can hold it
                left_out.append({**_brief(remaining[0]["row"]), "why": "by use: its interval isn't a whole number of hours"})
                remaining = remaining[1:]
                continue
            fields = self._hours_draft_fields(group, every, on)
            kept = []
            for x, nth in on:
                row, words = self._draft_check(x["task"], x["limits"], self._hours_visits(fields, group, nth),
                                               self._firm(x["task"]))
                if row and row["apart"]:
                    left_out.append({**_brief(x["row"]), "why": _apart_words(row, words)})
                else:
                    kept.append((x, nth, words[0] if row and row["late"] else None))
            if len(kept) < len(on):
                # Without them the visits may be others' to set: draft what's left again.
                remaining = [x for x, _, _ in kept] + [x for x, _ in rest]
                remaining.sort(key=lambda x: (x["task"]["interval"], x["row"]["name"].lower(), x["row"]["id"]))
                continue
            drafts.append(self._hours_draft(group, fields, kept))
            remaining = [x for x, _ in rest]
        return drafts, left_out

    def _hours_draft_fields(self, group: dict, every: int, on: list[tuple]) -> dict:
        """The package's cadence: every ``every`` hours from the reading that puts the first visits closest
        to where the tasks are due, and none after it if that can be."""
        cad = self._hours_cad(group, every, 0.0)
        now, today = float(cad.readings[-1]["value"]), self.today()
        dues = [(max(float(x["limits"][0]["due_at_reading"]), now), nth) for x, nth in on]
        first = max(math.floor(min(d for d, _ in dues)), math.floor(now) + 1)
        # Visits the counter has passed come before the first. Passed on today's reading, they'd be due
        # today: the package then starts tomorrow (or, with its first visit today, has none before it).
        read_today = cad.readings[-1]["on"][:10] == today
        first_day, _ = self._meter_day(cad, first)
        most = 1 if read_today and (first_day is None or first_day.isoformat() <= today) else max(n for _, n in on)
        best = None
        for back in range(1, most + 1):
            anchor = first - back * every
            if anchor < 0 and back > 1:
                break
            late = early = 0.0
            for due, nth in dues:
                k = max(1, math.ceil((first - anchor) / (every * nth) - 1e-9))
                visit = anchor + k * every * nth
                late, early = late + max(0.0, visit - due), early + max(0.0, due - visit)
            if best is None or (late, early) < best[0]:
                best = ((late, early), anchor, back)
        starts = plus_days(today, 1) if read_today and best[2] > 1 else today
        return {"every": every, "anchor_reading": float(max(0, best[1])), "anchor": starts, "now": now}

    def _hours_cad(self, group: dict, every: int, anchor_reading: float) -> HourCadence:
        return HourCadence(self, {"id": None, "every": every, "anchor": self.today(), "hours": {
            "counter_id": group["point"]["id"], "anchor_reading": anchor_reading, "first_mark": 1}}, group["home"])

    def _hours_visits(self, fields: dict, group: dict, nth: int) -> dict:
        """A drafted task's visits, for ``package_limits.compare``."""
        cad = self._hours_cad(group, fields["every"], fields["anchor_reading"])
        step = fields["every"] * nth
        k = max(1, math.floor((fields["now"] - fields["anchor_reading"]) / step + 1e-9) + 1)
        hours = fields["anchor_reading"] + k * step
        on, dated = self._meter_day(cad, hours)
        after, dated_too = self._meter_day(cad, hours + step)
        return {"n": float(step), "unit": "hours", "weekday": False, "counter_id": group["point"]["id"], "hours": hours,
                "on": on and on.isoformat(), "dated": dated,
                "gap_days": float((after - on).days) if on and after and dated and dated_too else None}

    def _hours_draft(self, group: dict, fields: dict, kept: list[tuple]) -> dict:
        every, home, trade = fields["every"], group["home"], group["trade"]
        name = shortened(f"{home['name']} {every:,} h service" + (f" ({trade})" if trade else ""))[0]
        rows, members, warnings = [], [], []
        for x, nth, late in kept:
            rows.append({**x["row"], "why": f"{every_words(x['task']['interval'], 'hours')}: "
                                            + ("every visit" if nth == 1 else f"every {nth_word(nth)} visit")})
            members.append(x["row"]["id"] if nth == 1 else {"task_id": x["row"]["id"], "visit_rule": "nth",
                                                            "every_nth": nth})
            if late:
                warnings.append(f"{x['row']['name']}: {late[0].lower()}{late[1:]}.")
        return {"name": name, "cadence": f"every {every:,} h", "trade": trade,
                "area": {"kind": "position", "id": home["id"], "name": home["name"]}, "tasks": rows,
                "warnings": self._open_job_warnings(rows) + warnings,
                "create": {"name": name, "position_id": home["id"], "timing": "fixed", "every": every, "unit": "hours",
                           "anchor": fields["anchor"], "anchor_reading": fields["anchor_reading"], "tasks": members,
                           **({"trade": trade} if trade else {})}}

    # -- checks on a draft --

    @staticmethod
    def _open_job_warnings(rows: list[dict]) -> list[str]:
        return [f"{t['name']} has its own open work order #{t['open_work_order']['number']}: it joins the package's "
                "visits once that closes or is cancelled." for t in rows if t["open_work_order"]]

    def _draft_check(self, task: dict, dues: list[dict], visits: dict,
                     firm: Firm | None) -> tuple[dict | None, tuple[str, str]]:
        """``package_limits.compare`` for a drafted task (one overdue already stays overdue once it joins:
        only how far apart its visits come), with its words."""
        today = self.today()
        overdue = any(d.get("next_due") and d["next_due"] < today for d in dues)
        row = compare(own_limits(task), dues, visits, today, {"done": task.get("last_done")}, skip_next=overdue,
                      firm=firm)
        return row, late_words(row, visits, firm) if row else ("", "")

    def _draft_step(self, task: dict, dues: list[dict], bucket: tuple[str, int, str], kept: dict,
                    weekday: str | None) -> tuple[tuple[str, int, str], str | None]:
        """How often a calendar task's draft visits, (its name, every, unit), and why it can't be on those
        visits (they're too far apart for a limit of its own; None: it can). ``bucket``: the closest usual
        interval, within 10%; a limit with no room to spare keeps its own where that runs past it."""
        if kept.get("fields"):
            bucket = (bucket[0], kept["fields"]["every"], kept["fields"]["unit"])
            return bucket, self._calendar_apart(task, dues, bucket, kept["fields"])
        why = self._calendar_apart(task, dues, bucket, None, weekday)
        if why and self._firm_words(task):
            n, unit = task["interval"], norm_unit(task["unit"])
            own = ((f"every {n:g} {unit}", int(n), unit) if float(n).is_integer()
                   else (f"every {n:g} {unit}", max(1, shortest_days(n, unit)), "days"))
            if not self._calendar_apart(task, dues, own, None, weekday):
                return own, None
        return bucket, why

    def _calendar_apart(self, task: dict, dues: list[dict], bucket: tuple[str, int, str], fields: dict | None,
                        weekday: str | None = None) -> str | None:
        """Why a calendar task can't be on visits that often: they're too far apart for a limit of its own.
        None: it can. ``weekday``: the day the drafts' visits are put on."""
        _, every, unit = bucket
        visits = {"n": float(every), "unit": unit, "gap_days": every * _DAYS_PER[unit], "on": None, "hours": None,
                  "dated": True, "weekday": bool((fields or {}).get("weekday"))}
        firm = None
        if self._firm_words(task):
            on = fields or (weekday and self._on_weekday(every, unit, weekday)) or {"every": every, "unit": unit}
            firm = self._firm(task, self._drafted_cadence({**on, "anchor": self.today()}))
        row, words = self._draft_check(task, dues, visits, firm)
        return _apart_words(row, words) if row and row["apart"] else None

    def _drafted_cadence(self, c: dict) -> Cadence:
        return self._calendar_cadence(self._cadence_fields(
            "fixed", c["every"], c["unit"], c.get("weekday"), c.get("nth"), c.get("day"), c["anchor"], c.get("month")))

    def _late_first_visits(self, drafts: list[dict]) -> None:
        """A warning on each calendar draft for each task its first visit is too late for."""
        for d in drafts:
            c = d["create"]
            if c["unit"] == "hours":
                continue
            try:
                cad = self._drafted_cadence(c)
            except Invalid:
                continue
            first = cad.on_or_after(max(date.fromisoformat(c["anchor"]), date.fromisoformat(self.today())))
            if first is None:
                continue
            visits = {"n": float(c["every"]), "unit": c["unit"], "gap_days": c["every"] * _DAYS_PER[c["unit"]],
                      "weekday": bool(c.get("weekday")), "on": first.isoformat(), "hours": None, "dated": True}
            for t in d["tasks"]:
                task = self._get(t["id"], "Task")
                row, words = self._draft_check(task, self._task_view(task)["limits"], visits, self._firm(task, cad))
                if row and row["late"]:
                    text = words[0].replace("its next visit", "its first visit")
                    d["warnings"] = [*d["warnings"], f"{t['name']}: {text[0].lower()}{text[1:]}."]


def _brief(row: dict) -> dict:
    return {k: row[k] for k in ("id", "name", "subject")}


def _apart_words(row: dict, words: tuple[str, str]) -> str:
    why = words[1].rstrip(".")
    return f"its visits would be too far apart: {why[0].lower()}{why[1:]}"
