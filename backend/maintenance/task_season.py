"""Seasons and excluded dates on a task's How often (Dec 2026, gap 2.7): "monthly, but only October to
March", "weekly, except 24 December to 2 January".

A task on the calendar may carry:

* ``season``: the months it's done in ({months: [10, 11, 12, 1, 2, 3]}) or a span of the year ({start:
  'MM-DD', end: 'MM-DD'}, across the new year is fine), RePyability's ``Season``;
* ``excluding``: dates, or [first, last] ranges both ends included, it isn't done on (holidays, a shut).

Its dates are its rule's (or its interval's, counted again from when it was last done) with those left
out, worked out by RePyability's ``Recurrence`` (``season=``, ``excluding=``): a date out of season or
excluded is skipped, and the next on the rule's rhythm that's in counts (an interval: the next whole
interval from when it was last done that falls in). The same dates for next due, the tree, the preview
and the forecasts (position_forecast's library Task).

New event (older logs replay unchanged; no projection changes shape):

* ``task.season_set {id, season, excluding}``: either may be None (cleared).
"""

from __future__ import annotations

from datetime import date

from backend.maintenance.store import GraphStore

MAX_EXCLUDED = 100


def _task_season_set(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"season": p.get("season"), "excluding": p.get("excluding")})


PROJECTORS = {"task.season_set": _task_season_set}


def check_season(value) -> dict | None:
    """A season from a request, tidied, or None for none; ValueError saying what to change."""
    from backend.maintenance.schedule import Season

    if value in (None, "", {}):
        return None
    if not isinstance(value, dict):
        raise ValueError("A season is {months: [10, 11, 12, 1, 2, 3]} or {start: 'MM-DD', end: 'MM-DD'}.")
    season = Season(months=value.get("months"), start=value.get("start"), end=value.get("end"))
    return {"months": list(season.months)} if season.months else {"start": season.start, "end": season.end}


def check_excluding(value) -> list | None:
    """Excluded dates from a request: ISO dates, or [first, last] ranges, sorted; None for none."""
    if value in (None, "", []):
        return None
    if not isinstance(value, list):
        raise ValueError("excluding is a list of dates ('2026-12-25') or [first, last] ranges.")
    if len(value) > MAX_EXCLUDED:
        raise ValueError(f"At most {MAX_EXCLUDED} excluded dates or ranges.")
    out = []
    for item in value:
        try:
            if isinstance(item, (list, tuple)) and len(item) == 2:
                first, last = (date.fromisoformat(str(x)[:10]) for x in item)
                if last < first:
                    raise ValueError(f"A range's last day comes after its first; got {list(item)!r}.")
                out.append([first.isoformat(), last.isoformat()] if last != first else first.isoformat())
            elif isinstance(item, dict) and item.get("from"):
                first = date.fromisoformat(str(item["from"])[:10])
                last = date.fromisoformat(str(item.get("to") or item["from"])[:10])
                if last < first:
                    raise ValueError("A range's last day comes after its first.")
                out.append([first.isoformat(), last.isoformat()] if last != first else first.isoformat())
            else:
                out.append(date.fromisoformat(str(item)[:10]).isoformat())
        except (TypeError, ValueError) as err:
            if "range" in str(err):
                raise
            raise ValueError(f"An excluded date is a date like 2026-12-25 or a [first, last] range; got {item!r}.") \
                from None
    return sorted(out, key=lambda x: x if isinstance(x, str) else x[0])


def limits(task: dict) -> dict:
    """The task's season and excluded dates as Recurrence options ({} for neither)."""
    out = {}
    if task.get("season"):
        out["season"] = task["season"]
    if task.get("excluding"):
        out["excluding"] = [tuple(x) if isinstance(x, list) else x for x in task["excluding"]]
    return out


def with_limits(rec, task: dict):
    """``rec`` (a library Recurrence) with the task's season and excluded dates; ``rec`` itself when it
    has neither."""
    from backend.maintenance.schedule import Recurrence

    extra = limits(task)
    if not extra:
        return rec
    data = rec.to_dict()
    data["season"] = extra.get("season")
    data["excluding"] = [list(x) if isinstance(x, tuple) else x for x in extra.get("excluding") or []]
    return Recurrence.from_dict({k: v for k, v in data.items() if v not in (None, [])})


def describe(task: dict) -> str | None:
    """The season and exclusions in words ("October to March only; except 24 Dec 2026 to 2 Jan 2027"),
    or None."""
    from backend.maintenance.schedule import Season

    bits = []
    if task.get("season"):
        s = task["season"]
        bits.append(f"{Season(months=s.get('months'), start=s.get('start'), end=s.get('end')).describe()} only")
    ex = task.get("excluding") or []
    if ex:
        def day(text):
            d = date.fromisoformat(text)
            return f"{d.day} {d.strftime('%b %Y')}"

        words = [day(x) if isinstance(x, str) else f"{day(x[0])} to {day(x[1])}" for x in ex[:3]]
        more = f" and {len(ex) - 3} more" if len(ex) > 3 else ""
        bits.append(f"except {', '.join(words)}{more}")
    return "; ".join(bits) or None


def next_due(task: dict, interval, unit) -> str | None:
    """A calendar task's next date with its season and excluded dates: on its rule, the first after
    it was last done (else on or after it was made); on an interval, the first whole interval from
    when it was last done (else made), or of the plan's dates, that falls in. A date it was set to
    fall due on comes first."""
    from backend.maintenance import how_often, plan_dates, schedule
    from backend.maintenance import service as sv

    first = sv._first_due(task)
    if first:
        return first
    done = task.get("last_done")
    rule = task.get("rule")
    if rule and rule.get("kind") in how_often.RECURRENCE_KINDS:
        rec = with_limits(how_often.recurrence(rule, task["start"]), task)
        found = rec.after(done) if done else rec.on_or_after(task["start"])
    else:
        plan = task.get("plan_from")
        base = plan["date"] if plan else done or task["start"]
        norm = sv._norm_unit(unit) or "days"
        if float(interval).is_integer() and interval >= 1:
            rec = schedule.Recurrence.every(int(interval), norm, base)
        else:
            rec = schedule.Recurrence.every(max(1, round(float(interval) * sv._DAYS_PER[norm])), "days", base)
        rec = with_limits(rec, task)
        found = rec.after(plan_dates.dealt_with(plan, interval, unit) or base) if plan else rec.after(base)
    return found.isoformat() if found else None


class TaskSeasonOps:
    """Setting a task's season and excluded dates, and its next date with them (added to ``Maintenance``)."""

    def set_task_season(self, task_id: str, season=..., excluding=...) -> dict:
        """The months (or span of the year) a calendar task is done in, and dates it isn't done on.
        ``...`` keeps what it has; None or {} / [] clears it."""
        from backend.maintenance import service as sv

        task = self._get(task_id, "Task")
        if task.get("retired"):
            raise sv.Invalid("That task has been retired.")
        try:
            new_season = task.get("season") if season is ... else check_season(season)
            new_ex = task.get("excluding") if excluding is ... else check_excluding(excluding)
        except ValueError as err:
            raise sv.Invalid(str(err)) from None
        if (new_season or new_ex) and not sv._is_calendar(task["unit"]):
            raise sv.Invalid(f"This task goes by use ({task['unit']}): a season and excluded dates go on a task by "
                             "days, weeks, months or years.")
        if (new_season or new_ex) and (task.get("rule") or {}).get("kind") == "shutdowns":
            raise sv.Invalid("A task at shutdowns is done on its position's shutdowns: give the shutdowns their "
                             "dates instead.")
        if new_season and task.get("rule"):
            from backend.maintenance import how_often

            try:
                with_limits(how_often.recurrence(task["rule"], task["start"]), {"season": new_season})
            except ValueError as err:
                raise sv.Invalid(str(err)) from None
        if (new_season, new_ex) != (task.get("season"), task.get("excluding")):
            self._emit("task.season_set", {"id": task["id"], "season": new_season, "excluding": new_ex})
        return self._task_view(self._get(task["id"], "Task"))

    def seasonal_due(self, task: dict, interval, unit) -> str | None:
        """:func:`next_due`, as the task's own reads ask for it."""
        return next_due(task, interval, unit)
