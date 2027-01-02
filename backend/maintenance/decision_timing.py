"""The timing an RCM decision holds: anything its task can hold, not only "every N".

A decision (``failure_modes.decide``), a combination's member and a further task
(``failure_modes.add_task``) take the task's own timing beside ``interval`` and
``interval_unit``:

* ``rule``: a calendar pattern (how_often.py), "the first Monday of September every year";
* ``also_interval`` and ``also_unit``: a second limit, whichever comes first;
* ``season`` and ``excluding``: when in the year it's done and the dates it isn't (task_season.py);
* ``start``: the date it first falls due;
* ``point_id``: the counter a task by use goes by;
* ``trigger``: what raises it besides, or instead of, its interval.

The task owns its timing, so a decision keeps none of its own: each field is written on
the decision's task with the task's own events (``task.rule_set``, ``task.season_set``,
``task.rescheduled``, ``task.updated``, ``task.trigger_set``), after everything has been
checked and before anything is written. A field left out keeps what the task has; null
clears it. So saving a decision again, whether or not the reader knew about the pattern,
never loses it.

``rule`` and ``interval`` say the same thing twice when both are sent. A pattern sets the
interval it steps by (every 1 year). Sent back as read with only the interval changed, the
new interval is the schedule and the pattern goes, as it does on the task itself. Both
changed, and disagreeing, is refused rather than guessed.

No event and no projection is added here.
"""

from __future__ import annotations

from backend.maintenance import how_often, task_season
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import _interval
from backend.maintenance.core.measurements import _is_calendar, _subject
from backend.maintenance.rcm_decisions import SCHEDULED, RcmValidationError, norm_unit

#: What a decision (or a member, or a further task) may say about timing besides its interval.
FIELDS = ("rule", "also_interval", "also_unit", "season", "excluding", "start", "point_id", "trigger")

#: What a decision takes, and what a combination's member takes.
DECISION_FIELDS = ("outcome", "rtf_basis", "task", "interval", "interval_unit", *FIELDS, "counts_from", "on_found",
                   "evidence", "restoration", "task_id", "outcomes", "notes")
MEMBER_FIELDS = ("outcome", "task", "interval", "interval_unit", *FIELDS, "counts_from", "on_found", "evidence",
                 "restoration", "task_id")

#: What a read adds to a decision (worked out, or the task's own): sent back, it changes nothing.
READ_ONLY = frozenset((
    "tasks", "status", "summary", "reason", "ready", "refitted", "cost_changed", "expected_evidence", "evidence_kind",
    "evidence_from", "artifact_name", "artifact_link_path", "window", "window_words", "working", "linked",
    "interval_share", "unit_conversion", "rule_text", "season_text", "first_due", "next_due"))

_DAYS = {"days": 1, "weeks": 7}
_MONTHS = {"months": 1, "years": 12}


def _empty(value) -> bool:
    return value is None or value in ("", 0) or value == [] or value == {}


def check_fields(given: dict, outcome, on_tree: bool = True, member: bool = False) -> None:
    """Refuse a field a decision (or a combination's member) doesn't take, rather than dropping it
    without a word. ``on_tree`` False: a study's decision, which holds a plain interval only (it has
    no task on the asset tree, so no dates)."""
    timed = [k for k in (*FIELDS, "counts_from") if not _empty(given.get(k))
             and not (k == "trigger" and isinstance(given[k], dict) and "text" in given[k])]  # a read's, sent back
    if not on_tree:
        if timed:
            raise RcmValidationError(f"A study's decision holds a plain interval, so it can't take {', '.join(timed)}. "
                                     "Decide the failure mode on the asset tree to give its task a calendar pattern, a "
                                     "second limit, a season, a start date or a counter, or to say what its next one counts "
                                     "from.")
        return
    takes = MEMBER_FIELDS if member else DECISION_FIELDS
    extra = sorted(str(k) for k in given if k not in takes and k not in READ_ONLY)
    if extra:
        what = "A member of a combination" if member else "A decision"
        raise RcmValidationError(f"{what} doesn't take {', '.join(extra)}, so nothing was saved. It takes "
                                 f"{', '.join(takes)}.")
    if timed and outcome not in SCHEDULED:
        raise RcmValidationError(f"Only a task that schedules work takes {', '.join(timed)}: {outcome} schedules none.")


def clean_into(given: dict, cleaned: dict) -> None:
    """The timing ``given`` says, checked, into ``cleaned["timing"]``; with the interval it means."""
    try:
        said = given_timing(given)
    except ValueError as err:
        raise RcmValidationError(str(err)) from None
    if said:
        fill_interval(said, cleaned)
        cleaned["timing"] = said


def onto_first(decision: dict, first: dict) -> None:
    """Timing given on a combination itself is its first member's (the decision's own task), as its
    restoration is. One that says something else than that member does is refused, not dropped."""
    said: dict = {}
    clean_into(decision, said)
    timing = said.get("timing") or {}
    timing.pop("interval_filled", None)
    own = first.get("timing") or {}
    differs = [k for k in timing if k in own and own[k] != timing[k]]
    if differs:
        raise RcmValidationError(f"{', '.join(differs)}: the decision says one thing and the first of its outcomes "
                                 "another. Say it on the member it's for.")
    if timing and first["outcome"] in SCHEDULED:
        first["timing"] = {**timing, **own}
        fill_interval(first["timing"], first)


def same_step(every, unit, other, other_unit) -> bool:
    """Whether two intervals are the same length by the calendar's own terms: 12 months and 1 year,
    2 weeks and 14 days."""
    unit, other_unit = norm_unit(unit), norm_unit(other_unit)
    for table in (_DAYS, _MONTHS):
        if unit in table and other_unit in table:
            return abs(float(every) * table[unit] - float(other) * table[other_unit]) < 1e-9
    return unit == other_unit and float(every) == float(other)


def given_timing(given: dict) -> dict:
    """The timing fields a decision or member gives, each checked as far as it can be without its
    task; ValueError says what to change. ``rule`` in full (or None to clear it)."""
    out = {k: given[k] for k in FIELDS if k in given}
    if "rule" in out:
        out["rule"] = how_often.check_rule(out["rule"]) if out["rule"] not in (None, "", {}) else None
    if "season" in out:
        out["season"] = task_season.check_season(out["season"])
    if "excluding" in out:
        out["excluding"] = task_season.check_excluding(out["excluding"])
    if out.get("also_unit") and "also_interval" not in out:
        raise ValueError("also_unit goes with also_interval: the second limit, whichever comes first.")
    return out


def fill_interval(timing: dict, cleaned: dict) -> None:
    """The interval a decision means when it gives only a pattern (what the pattern steps by), or
    only an event that raises the task (12 months, unused, as on the task)."""
    if cleaned.get("interval"):
        if timing.get("rule") and not cleaned.get("interval_unit"):
            cleaned["interval_unit"] = how_often.interval_of(timing["rule"])[1]
        return
    if timing.get("rule"):
        cleaned["interval"], cleaned["interval_unit"] = how_often.interval_of(timing["rule"])
    elif isinstance(timing.get("trigger"), dict) and timing["trigger"] and not timing["trigger"].get("with_interval"):
        cleaned["interval"], cleaned["interval_unit"] = 12, "months"
        timing["interval_filled"] = True


def _plain_rule(rule: dict | None) -> dict | None:
    return {k: v for k, v in rule.items() if k != "anchor"} if rule else None


def _same_rule(given: dict | None, has: dict | None) -> bool:
    """Whether a pattern given is the one the task has: one with no anchor of its own keeps the task's."""
    if not given or not has:
        return not given and not has
    return given == has or ("anchor" not in given and _plain_rule(given) == _plain_rule(has))


def _asked_trigger(trigger):
    """A trigger as a request gives it, without the words a read adds to it."""
    if not isinstance(trigger, dict):
        return trigger
    said = {k: v for k, v in trigger.items() if k not in ("text", "point", "failure_mode")}
    return {k: v for k, v in said.items() if k != "with_interval" or v}


def of_request(body: dict, others: tuple) -> dict:
    """The timing fields of a request for a further task; any field it doesn't take (nor ``others``)
    refused."""
    extra = sorted(set(body) - set(FIELDS) - set(others))
    if extra:
        raise Invalid(f"A task here doesn't take {', '.join(extra)}, so nothing was saved. It takes "
                      f"{', '.join((*others, *FIELDS))}.")
    return {k: body[k] for k in FIELDS if k in body}


def of_task(task: dict) -> dict:
    """The timing a read of a decision adds beside its interval, from its task: only what's set, so a
    plain "every N" reads as it always has."""
    out = {k: task[k] for k in ("rule", "also_interval", "also_unit", "season", "excluding", "point_id")
           if task.get(k) not in (None, "", [], {})}
    if out.get("rule"):
        out["rule_text"] = how_often.describe(out["rule"])
    if out.get("season") or out.get("excluding"):
        out["season_text"] = task_season.describe(task)
    return out


def _figure(n: float) -> str:
    """1000.0 as "1,000", 2.5 as "2.5"."""
    return f"{n:,.0f}" if n.is_integer() else f"{n:,g}"


def _every(interval, unit) -> str:
    n, unit = float(interval), str(unit or "")
    return f"every {unit[:-1] if unit.endswith('s') else unit}" if n == 1 else f"every {_figure(n)} {unit}"


def _amount(x: dict) -> str:
    n, unit = float(x["also_interval"]), str(x.get("also_unit") or "")
    return f"{_figure(n)} {unit[:-1] if n == 1 and unit.endswith('s') else unit}"


def words(x: dict, unit=None) -> str:
    """A task's (or a decision's) timing in words: "the first Monday of September, every year";
    "every 500 hours or 6 months, whichever comes first"; "" with none."""
    trigger = x.get("trigger") or {}
    raised = f"on event: {trigger.get('text') or trigger.get('event_type') or ''}".rstrip(": ") if trigger else ""
    if raised and not trigger.get("with_interval"):
        return raised
    unit = unit or x.get("interval_unit") or x.get("unit")
    if x.get("interval") in (None, ""):
        return raised
    said = how_often.describe(x["rule"]) if x.get("rule") else _every(x["interval"], unit)
    if x.get("also_interval"):
        also = _every(x["also_interval"], x.get("also_unit"))
        said += f"{', or' if x.get('rule') else ' or'} {also if x.get('rule') else _amount(x)}, whichever comes first"
    season = task_season.describe(x) if x.get("season") or x.get("excluding") else None
    if season:
        said += f"; {season}"
    return f"{said}; or {raised}" if raised else said


class DecisionTimingOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: a decision's timing, checked
    against its task before anything is written, then set on it."""

    def _decision_timing(self, timing: dict | None, task: dict | None, position: dict, interval, unit,
                         name: str = "", mode_id: str | None = None) -> tuple:
        """What a decision's timing changes on ``task`` (None: a task still to be made):
        (interval, unit, changes). Raises before anything is written when the task can't take it, or
        serves other failure modes than ``mode_id`` too. ``changes`` holds only what differs from what
        the task has: {} on a decision saved again."""
        timing = dict(timing or {})
        has = task or {}
        name = name or has.get("name") or "This task"
        now = (has.get("interval"), has.get("unit"))
        changes: dict = {}
        if timing.pop("interval_filled", False) and task is not None:
            interval, unit = now
        rule = timing.get("rule", ...)
        if rule not in (None, ...):
            step = how_often.interval_of(rule)
            if not _is_calendar(unit):
                raise Invalid(f"{name}: a calendar pattern goes with a task by days, weeks, months or years, not by "
                              f"{unit}. For whichever comes first, give the use as the second limit (also_interval "
                              "and also_unit).")
            kept = _same_rule(rule, has.get("rule"))
            if same_step(*step, interval, unit):
                interval, unit = now if kept and task is not None else step
            elif kept:
                rule = ...  # sent back as read with a new interval: that is the schedule now
            elif task is not None and same_step(interval, unit, *now):
                interval, unit = step  # the interval sent back as read with a new pattern
            else:
                raise Invalid(f"{name}: the interval says {_every(interval, unit)} and the pattern says "
                              f"{how_often.describe(rule)}. Send one of them, or make them agree.")
            if rule is not ... and not kept:
                changes["rule"] = rule
        elif rule is None and has.get("rule"):
            changes["rule"] = None
        if rule in (None, ...) and has.get("rule") and "rule" not in changes:
            if same_step(interval, unit, *now):
                interval, unit = now  # 12 months sent for a yearly pattern: the same step, kept as it is
            else:
                changes["rule"] = None  # a new interval is the schedule now, as on the task itself
        after = changes["rule"] if "rule" in changes else has.get("rule")

        if "also_interval" in timing:
            also = self._also_limit(timing["also_interval"] or 0, timing.get("also_unit"), has.get("also_unit"))
            if any(also[k] != has.get(k) for k in also):
                changes |= also
        also_unit = changes["also_unit"] if "also_unit" in changes else has.get("also_unit")
        by_use = next((u for u in (unit, also_unit) if u and not _is_calendar(u)), None)

        if "point_id" in timing and (timing["point_id"] or None) != (has.get("point_id") or None):
            if timing["point_id"]:
                if by_use is None:
                    raise Invalid(f"{name}: point_id is the counter a task by use goes by (hours, cycles, km); this "
                                  "one goes by the calendar.")
                place = (_subject(self.s, self.org, task) if task else None) or position
                self._check_point_for(str(timing["point_id"]), {"name": name}, place, by_use)
            changes["point_id"] = timing["point_id"] or ""
        if "trigger" in timing:
            trigger = _asked_trigger(timing["trigger"]) or None
            if trigger != (has.get("trigger") or None):
                trigger = self._checked_trigger(trigger)
            if trigger != (has.get("trigger") or None):
                changes["trigger"] = trigger
        trigger_now = changes["trigger"] if "trigger" in changes else has.get("trigger")
        if after and trigger_now and not trigger_now.get("with_interval"):
            raise Invalid(f"{name} waits for its trigger, with no dates of its own: give the trigger with_interval, "
                          "or leave the pattern out.")
        self._timing_dates(timing, changes, has, name, unit, also_unit, after)
        shared = self._shared_with(has["id"], mode_id) if changes and task and mode_id else 0
        if shared:
            raise Invalid(f"{has['name']} also serves {shared} other failure mode{'s' if shared != 1 else ''}, so its "
                          "timing is changed on the task itself (maintenance tasks.update), for all of them. Or give "
                          "this failure mode a task of its own.")
        return interval, unit, changes

    def _timing_dates(self, timing: dict, changes: dict, has: dict, name: str, unit, also_unit,
                      rule: dict | None) -> None:
        """The start, season and shutdown checks of _decision_timing, into ``changes``."""
        if timing.get("start") not in (None, ""):
            start = self._first_due_of(timing["start"], unit, also_unit)["first_due"]
            # The date it was given before, met since: sending it again doesn't put the task back.
            if start != has.get("first_due"):
                changes["start"] = start
        elif timing.get("start") == "" and has.get("first_due"):
            changes["start"] = ""
        season = timing.get("season", has.get("season"))
        excluding = timing.get("excluding", has.get("excluding"))
        if (season, excluding) != (has.get("season"), has.get("excluding")):
            if (season or excluding) and not _is_calendar(unit):
                raise Invalid(f"{name} goes by use ({unit}): a season and excluded dates go on a task by days, weeks, "
                              "months or years.")
            if (season or excluding) and (rule or {}).get("kind") == "shutdowns":
                raise Invalid(f"{name} is done at its position's shutdowns: give the shutdowns their dates instead.")
            if season and rule:
                try:
                    task_season.with_limits(how_often.recurrence(rule, has.get("start") or self.today()),
                                            {"season": season})
                except ValueError as err:
                    raise Invalid(str(err)) from None
            changes["season"], changes["excluding"] = season, excluding
        if (changes.get("rule") or {}).get("kind") == "shutdowns" and has.get("id"):
            home = self._package_index().get(has["id"])
            if home and not home["root"].get("shutdown"):
                raise Invalid(f"{name} is in {home['package']['name']}, which isn't a shutdown: its visits set its "
                              "dates. Take it out first, or make that package a shutdown.")

    def _set_decision_timing(self, task_id: str, changes: dict) -> None:
        """Write what _decision_timing found on the decision's task, by the task's own methods."""
        if not changes:
            return
        fields = {k: changes[k] for k in ("point_id", "trigger", "start", "rule") if k in changes}
        if "also_interval" in changes:
            fields |= {"also_interval": changes["also_interval"] or 0, "also_unit": changes["also_unit"]}
        if fields:
            self.update_task(task_id, **fields)
        if "season" in changes:
            self.set_task_season(task_id, changes["season"], changes["excluding"])

    def _new_task_timing(self, given: dict, position: dict, interval, unit, name: str) -> tuple:
        """A further task's timing (add_mode_task), checked: (interval, unit, changes). ``interval`` may
        be left out with a pattern, or with an event that raises the task."""
        said_here = of_request({k: v for k, v in given.items() if v is not None}, ())
        try:
            timing = given_timing(said_here)
        except ValueError as err:
            raise Invalid(str(err)) from None
        said = {"interval": interval, "interval_unit": unit} if interval not in (None, "") else {}
        fill_interval(timing, said)
        unit = norm_unit(said.get("interval_unit")) or "months"
        return self._decision_timing(timing, None, position,
                                     _interval(said.get("interval"), unit, f"interval for {name[:80]}"), unit, name)
