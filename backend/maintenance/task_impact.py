"""What a change to a task touches, worked out before it's made (Dec 2026).

A task's timing is changed in several places (its own page, an RCM decision, Optimise, a proposal),
and other things follow it without being asked: the package that visits it, an open work order with
a line for it, other failure modes it's done for. :meth:`TaskImpactOps.task_impact` says what those
are, before and after, for one change or a list of them.

It's worked out by making the change on a throwaway copy of the graph (``store.scratch_copy``) with
the same operation that would make it for real, then reading both. So a refusal comes back as the
real one would, and nothing here has rules of its own about what a change does.
:func:`compare` takes any function that changes a ``Maintenance``, for callers with other changes to
try.

:meth:`TaskImpactOps.settle_task` is the follow-up, in one go: how the task sits in its package
(every Nth visit, another package, on its own) and the lines to take off work orders that haven't
started (job_lines.py). It's the package's and the work order's own events: nothing new is recorded
about the settling itself.
"""

from __future__ import annotations

import inspect
import math
from datetime import date, timedelta
from typing import Any, Callable

from backend.maintenance import how_often
from backend.maintenance.approvals.gate import rehearsing
from backend.maintenance.approvals.says import long_day
from backend.maintenance.core.dates_costs import add_interval
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.measurements import _is_calendar, _norm_unit
from backend.maintenance.decision_timing import FIELDS, _DAYS, _MONTHS, _every, _same_rule, words
from backend.maintenance.plan_dates import choice
from backend.maintenance.store import scratch_copy
from backend.maintenance.working_days import LAW

MAX_CHANGES = 100  # in one list
MAX_MONTHS = 60
MOST_MOVES = 5  # other packages offered
MOST_VISITS = 12  # of another package between one time and the next: past that it isn't the task's kind of visit

UPDATE = ("interval", "unit", "also_interval", "also_unit", "rule", "start", "point_id", "name", "instructions",
          "trade", "outcome")
SEASON = ("season", "excluding")
SETTLE = ("package", "take_off", "reason")
DECISION = ("consequence", "decision", "hidden", "add_task")
CHANGE = ("task_id", "failure_mode_id", "proposal_id", "retire", *UPDATE, *SEASON, "trigger", "counts_from", *DECISION,
          *SETTLE)

# The fields of a task change that say when it's done.
WHEN = ("interval", "unit", "also_interval", "also_unit", "rule", "start", "point_id", *SEASON, "trigger")
# What a task's own timing is, on its node.
_TIMING = ("interval", "unit", "also_interval", "also_unit", "rule", "season", "excluding", "first_due", "start",
           "trigger", "point_id", "last_done", "retired", "counts_from", "plan", "restart")
_PACKAGE_SAYS = {"every_nth": "which of its package's visits it's on changes", "move": "goes to another package",
                 "own": "taken out of its package"}
# Two intervals this close are one: 13 weeks and 3 months, 30 days and a month.
_CLOSE = 0.03
_DAYS_IN_A_MONTH = 365.25 / 12


# ---- trying a change on a copy ------------------------------------------------------------------

def copy_of(m):
    """The same workspace on a throwaway copy of its graph (its sensor feeds are read, never written):
    changes made on it never reach the log."""
    graph = scratch_copy(m.s, m.org)
    graph.series = m.s.series
    return type(m)(graph, m.org, m.actor, limited=False, time_zone=m.time_zone, as_of=m.as_of)


def _given(change: dict) -> dict:
    if not isinstance(change, dict):
        raise Invalid("A change is an object: the task_id and what changes (interval and unit, a rule, retire true), "
                      "a failure_mode_id with its decision, or a proposal_id.")
    extra = sorted(set(change) - set(CHANGE))
    if extra:
        raise Invalid(f"A change here doesn't take {', '.join(extra)}. It takes {', '.join(CHANGE)}.")
    return change


def make(m, change: dict) -> list[str]:
    """One change made on ``m`` with its own operation; the failure modes it was about."""
    x = _given(change)
    task_id = x.get("task_id")
    about = [x["failure_mode_id"]] if x.get("failure_mode_id") else []
    if x.get("proposal_id"):
        m.decide_proposal(x["proposal_id"], True)
    elif x.get("add_task") is not None:
        if not isinstance(x["add_task"], dict) or not x.get("failure_mode_id"):
            raise Invalid("add_task is {name, outcome, interval, unit...}, with the failure_mode_id it's for.")
        allowed = set(inspect.signature(m.add_mode_task).parameters) - {"mode_id", "strict", "timing"} | set(FIELDS)
        extra = sorted(set(x["add_task"]) - allowed)
        if extra:
            raise Invalid(f"add_task doesn't take {', '.join(extra)}. It takes {', '.join(sorted(allowed))}.")
        m.add_mode_task(x["failure_mode_id"], **{"name": "", **x["add_task"]})
    elif x.get("decision") is not None or (x.get("failure_mode_id") and not task_id):
        if not x.get("failure_mode_id"):
            raise Invalid("A decision goes with the failure_mode_id it's for.")
        m.decide_failure_mode(x["failure_mode_id"], x["consequence"] if "consequence" in x else ...,
                              x["decision"] if "decision" in x else ..., hidden=x["hidden"] if "hidden" in x else ...)
    elif not task_id:
        raise Invalid("Say what changes: the task_id and its new timing (or retire true), a failure_mode_id with its "
                      "decision, or a proposal_id.")
    elif x.get("retire"):
        m.retire_task(task_id, x.get("reason") or "")
    else:
        fields = {k: x[k] for k in UPDATE if k in x and k not in ("rule", "start", "outcome")}
        for k in ("rule", "outcome"):
            if k in x:
                fields[k] = x[k]
        if "start" in x:
            fields["start"] = "" if x["start"] is None else x["start"]
        if "trigger" in x:
            fields["trigger"] = x["trigger"]
        # What the next one counts from (plan_dates.py), in the order a save has them: the day it was done
        # first, the plan's dates last, as they go on from the date the task has then.
        counts = choice(x["counts_from"]) if x.get("counts_from") else None
        if counts == "done":
            m.set_task_counts_from(task_id, counts)
        if fields:
            m.update_task(task_id, **fields)
        if any(k in x for k in SEASON):
            m.set_task_season(task_id, x["season"] if "season" in x else ...,
                              x["excluding"] if "excluding" in x else ...)
        if counts == "plan":
            m.set_task_counts_from(task_id, counts)
    if task_id and (x.get("package") or x.get("take_off")):
        m.settle_now(task_id, x.get("package"), x.get("take_off"), x.get("reason") or "")
    return about


# ---- reading each side ---------------------------------------------------------------------------

def _place(entry: dict | None):
    """What a task's place in a package says about when it's done: compared before and after."""
    if entry is None:
        return None
    pkg, member = entry["package"], entry["member"]
    return (pkg["id"], entry["active"], member.get("visit_rule", "every"), member.get("every_nth"),
            tuple(member.get("suppresses") or ()),
            *(repr(p.get(k)) for p in (pkg, entry["root"]) for k in ("every", "unit", "pattern", "timing", "anchor",
                                                                     "hours")))


def _touched(before, after, about: set) -> list[str]:
    """The tasks the change touched, in name order: changed, retired, new, moved in or out of a package
    (or its package's dates changed), or no longer done for the failure mode decided."""
    was = {t["id"]: t for t in before.s.nodes(before.org, "Task")}
    now = {t["id"]: t for t in after.s.nodes(after.org, "Task")}
    a, b = before._package_index(), after._package_index()
    ids = {tid for tid, t in now.items() if was.get(tid) != t}
    ids |= {tid for tid in set(a) | set(b) if tid in now and _place(a.get(tid)) != _place(b.get(tid))}
    for mode_id in about:
        linked = [{t["id"] for t in side.s.inn(side.org, mode_id, "MITIGATES")} for side in (before, after)]
        ids |= linked[0] ^ linked[1]
    ids = {tid for tid in ids if tid in now and not (now[tid].get("retired") and (was.get(tid) or {}).get("retired"))}
    return sorted(ids, key=lambda tid: (now[tid].get("name", "").lower(), tid))


def _labour(view: dict) -> float | None:
    from backend.maintenance.forecasting.tasks import _labour_hours

    return _labour_hours(view)


def _work(m, ids: set, until: str) -> tuple[dict, dict]:
    """Each task's dates from today to ``until`` as they'll be done: on its package's visits when it's in
    one (its open visit included), else as the forecast puts it on dates. ({task id: [dates] or None},
    {task id: why there are none}); and nothing for a task that isn't scheduled any more."""
    index = m._package_index()
    dates: dict[str, list[str] | None] = {}
    why: dict[str, str] = {}
    visits: dict[str, list[dict]] = {}
    for tid in ids:
        task = m.s.node(m.org, tid, "Task")
        if task is None or task.get("retired"):
            dates[tid] = []
            continue
        entry = index.get(tid)
        if entry and entry["held"]:
            dates[tid], why[tid] = None, f"{entry['package']['name']} is paused"
        elif entry and entry["active"]:
            root = entry["root"]
            if root["id"] not in visits:
                visits[root["id"]] = m._package_next_visits(root, 400)
            found = visits[root["id"]]
            if any(v["on"] is None for v in found):
                dates[tid], why[tid] = None, "its hours can't be put on dates: no operating plan and no hours readings"
            else:
                dates[tid] = [v["on"] for v in found if v["on"] <= until and tid in v["task_ids"]]
        else:
            dates[tid], said = _alone(m, task, until)
            if said:
                why[tid] = said
    return dates, why


def _alone(m, task: dict, until: str) -> tuple[list[str] | None, str | None]:
    """A task in no package: its dates by the position forecast."""
    from backend.maintenance.position_forecast import position_forecast

    found = m.s.out(m.org, task["id"], "ON")
    if not found or found[0]["label"] != "Position":
        return None, "only a task on a position is forecast"
    fc = position_forecast(m, found[0]["id"], None, "month", end=until, task_ids={task["id"]})
    row = next((t for t in fc["tasks"] if t["id"] == task["id"]), None)
    if row is not None:
        return list(row["dates"]), None
    left = next((x for x in fc["not_on_dates"] if x["task"]["id"] == task["id"]), None)
    return ([], None) if left is None else (None, left["reason"])


def _totals(m, ids: set, dates: dict) -> dict:
    """The work these tasks come to: times, labour hours and cost (their packages' visits included)."""
    from backend.maintenance.forecasting.costs import visit_list

    times, hours, cost, rows = 0, 0.0, 0.0, []
    no_dates, no_hours, no_cost = [], [], []
    for tid in sorted(ids):
        task = m.s.node(m.org, tid, "Task")
        if task is None or task.get("retired"):
            continue
        if dates.get(tid) is None:
            no_dates.append(task["name"])
            continue
        n = len(dates[tid])
        view = m._task_view(task)
        each, price = _labour(view), (view.get("cost") or {}).get("amount")
        times += n
        hours += n * float(each or 0)
        cost += n * float(price or 0)
        if n and not each:
            no_hours.append(task["name"])
        if n and price is None:
            no_cost.append(task["name"])
        subject = m.s.out(m.org, tid, "ON")
        rows.append({"id": tid, "position": {"id": subject[0]["id"] if subject else tid}, "dates": dates[tid],
                     "moments": []})
    visits = sum(c for c, _day in visit_list(m, rows).values())
    return {"times": times, "hours": round(hours, 2), "cost": round(cost + visits, 2), "visits_cost": round(visits, 2),
            "no_dates": no_dates, "no_hours": no_hours, "no_cost": no_cost}


def _side(m, task_id: str, dates: dict, why: dict) -> dict | None:
    """One task on one side: how often, what the next one counts from, when it's next due, how many times by
    the end of the forecast and the package that visits it. None when it isn't scheduled there."""
    task = m.s.node(m.org, task_id, "Task")
    if task is None or task.get("retired"):
        return None
    view = m._task_view(task)
    out: dict[str, Any] = {
        "how_often": words(view), "interval": view.get("interval"), "unit": view.get("unit"),
        "counts_from": view["counts_from"]["words"],
        "next_due": (view.get("next") or {}).get("on"), "next_at_reading": (view.get("next") or {}).get("at_reading"),
        "times": None if dates.get(task_id) is None else len(dates[task_id]), "package": None}
    if (view.get("next") or {}).get("overdue"):
        out["late"] = True
    if (view.get("next") or {}).get("counted"):
        out["next_counted"] = view["next"]["counted"]  # never recorded as done: the day the schedule counts to
    if why.get(task_id):
        out["times_note"] = why[task_id]
    entry = m._package_index().get(task_id)
    if entry:
        out["package"] = _package_brief(m, entry)
    return out


def _nth(entry: dict) -> int:
    return int(entry["member"].get("every_nth") or 1) if entry["member"].get("visit_rule") == "nth" else 1


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _visits_text(n: int) -> str:
    return "every visit" if n == 1 else f"every {_ordinal(n)} visit"


def _package_brief(m, entry: dict) -> dict:
    pkg, nth = entry["package"], _nth(entry)
    return {"id": pkg["id"], "name": pkg["name"], "active": entry["active"], "how_often": m._cadence_text(pkg),
            "every_nth": nth, "visits": _visits_text(nth), "visited": _every(pkg["every"] * nth, pkg["unit"])}


# ---- does the package still suit it --------------------------------------------------------------

def _length(every, unit) -> tuple[str, float]:
    """An interval as a length to compare: in hours of use (or its counter's unit), or in months."""
    unit = _norm_unit(unit)
    if unit in _MONTHS:
        return "calendar", float(every) * _MONTHS[unit]
    if unit in _DAYS:
        return "calendar", float(every) * _DAYS[unit] / _DAYS_IN_A_MONTH
    return unit, float(every)


def _times_longer(view: dict, pkg: dict, nth: int = 1) -> float | None:
    """How many of the package's visits (every ``nth``) go into the task's interval; None when one goes by
    the calendar and the other by use."""
    kind, wants = _length(view["interval"], view["unit"])
    other, visited = _length(pkg["every"] * nth, pkg["unit"])
    return wants / visited if kind == other and visited else None


def _same(ratio: float | None) -> bool:
    return ratio is not None and abs(ratio - 1.0) <= _CLOSE


def fit_of(m, view: dict, entry: dict | None) -> dict | None:
    """How a task's own timing sits with the package that visits it: None when it matches (or there's
    nothing to say); else {kind, text}. kind: more_often or less_often (than it's wanted), unit (one by
    the calendar, one by use), pattern (it has its own dates) or second_limit."""
    if entry is None or not entry["active"] or view.get("retired") or view.get("on_event") or not view.get("interval"):
        return None
    pkg, nth = entry["package"], _nth(entry)
    name, visited = f"“{pkg['name']}”", _every(pkg["every"] * nth, pkg["unit"])
    wants = words({k: view.get(k) for k in ("interval", "unit", "rule", "also_interval", "also_unit")})
    ratio = _times_longer(view, pkg, nth)
    if ratio is None:
        by = "operating hours" if pkg["unit"] == "hours" else "the calendar"
        return {"kind": "unit", "text": f"It's wanted {wants}, but {name} visits by {by}: its dates won't follow the "
                                        "task's."}
    rule = view.get("rule")
    if rule and rule.get("kind") != "shutdowns" and pkg["unit"] != "hours" \
            and not (nth == 1 and _same_rule({k: v for k, v in rule.items() if k != "anchor"},
                                             how_often.rule_of_package(pkg))):
        return {"kind": "pattern", "text": f"It's wanted {wants}, but {name} sets its dates: {m._cadence_text(pkg)}"
                                           f"{'' if nth == 1 else f', {_visits_text(nth)}'}."}
    if ratio > 1 + _CLOSE:
        return {"kind": "more_often", "text": f"It's wanted {wants}, but {name} visits it {visited}: more often than "
                                              "it needs.", "times": round(ratio, 2)}
    if ratio < 1 - _CLOSE:
        return {"kind": "less_often", "text": f"It's wanted {wants}, but {name} visits it only {visited}: less often "
                                              "than it needs.", "times": round(ratio, 2)}
    if view.get("also_unit") and _is_calendar(view["also_unit"]) != _is_calendar(pkg["unit"]):
        also = _every(view["also_interval"], view["also_unit"])
        return {"kind": "second_limit", "text": f"Its second limit ({also}) isn't followed by {name}, which visits it "
                                                f"{visited}."}
    return None


def fixes_for(copy, task_id: str, view: dict, entry: dict, fit: dict) -> list[dict]:
    """The ways to put right a package that no longer suits the task, best first, each as ``settle_task``'s
    ``package`` plus words: every Nth visit where that fits, another package on the same asset, on its own.
    One is ``suggested``. Visited too often: every Nth visit, where that's on offer (it stays in its package;
    left alone, it's only done early). Not often enough: the first that gives the interval wanted, as leaving
    it wouldn't. ``copy`` is a throwaway: the task is taken out of its package on it to ask which others would take it."""
    pkg, out, exact = entry["package"], [], False
    if fit["kind"] in ("more_often", "less_often"):
        n = max(1, math.floor(_times_longer(view, pkg) + _CLOSE))
        if n != _nth(entry) and _times_longer(view, pkg) >= 1 - _CLOSE:
            out.append({"do": "every_nth", "every_nth": n, "text": f"Do it on {_visits_text(n)}",
                        "gives": _every(pkg["every"] * n, pkg["unit"])})
            exact = _same(_times_longer(view, pkg, n))
    copy.remove_package_task(pkg["id"], task_id)
    out += _other_packages(copy, task_id, view, pkg["id"])
    alone = copy._task_view(copy._get(task_id, "Task"))
    out.append({"do": "own", "text": "Take it out of the package", "gives": words(alone),
                "next_due": (due := _own_due(alone)[0]), "overdue": bool(due and due < copy.today()),
                # It goes on counting as its package did: said when that isn't the usual.
                **({"counts_from": "plan"} if alone["counts_from"]["choice"] and alone["counts_from"]["value"] == "plan"
                   else {})})
    if fit["kind"] == "less_often":
        next(f for f in out if f["do"] != "every_nth" or exact)["suggested"] = True
    elif out[0]["do"] == "every_nth":
        out[0]["suggested"] = True
    return out


def _near(copy, task_id: str, home: dict | None) -> bool:
    """Whether a package lives where the task is, above it or inside it: one on the machine beside it could
    take the task too, but isn't a visit to it."""
    if home is None or home["label"] != "Position":
        return home is not None
    here = copy.s.out(copy.org, task_id, "ON")[0]["id"]
    return home["id"] == here or home["id"] in copy._ancestor_ids(here) or here in copy._ancestor_ids(home["id"])


def _other_packages(copy, task_id: str, view: dict, leaving: str) -> list[dict]:
    """The other packages that would take the task and visit it as often as it's wanted: those whose visits
    match first, then those where every Nth visit does."""
    found = []
    for pkg in copy.s.nodes(copy.org, "WorkPackage"):
        if pkg["id"] == leaving or pkg.get("retired") or pkg.get("shutdown") or view.get("rule"):
            continue
        ratio = _times_longer(view, pkg)
        n = round(ratio) if ratio else 0
        if not 1 <= n <= MOST_VISITS or abs(ratio / n - 1.0) > _CLOSE or copy._package_status(copy._package_chain(pkg)) != "active":
            continue
        home = copy._package_subject(pkg)
        if not _near(copy, task_id, home):
            continue
        try:
            copy._package_task(task_id, home, joining=pkg["id"],
                               by_hours=copy._package_chain(pkg)[-1].get("unit") == "hours")
        except (Invalid, KeyError, TypeError):
            continue
        found.append({"do": "move", "package_id": pkg["id"], "every_nth": n, "text": f"Move it to “{pkg['name']}”"
                      + ("" if n == 1 else f", {_visits_text(n)}"), "gives": _every(pkg["every"] * n, pkg["unit"])})
    return sorted(found, key=lambda x: (x["every_nth"], x["text"].lower()))[:MOST_MOVES]


# ---- open work orders ----------------------------------------------------------------------------

def _own_due(view: dict | None) -> tuple[str | None, float | None]:
    """When a task's own timing next has it due, whatever its package does: (date, or counter reading)."""
    limits = (view or {}).get("limits") or []
    days = [x["next_due"] for x in limits if x.get("next_due")]
    marks = [x["due_at_reading"] for x in limits if x.get("due_at_reading") is not None]
    return (min(days) if days else None), (min(marks) if marks else None)


def _day_words(day: str) -> str:
    d = date.fromisoformat(day[:10])
    return f"{d.day} {d.strftime('%b')} {d.year}"


def _timing_kept(before, after, task_id: str) -> bool:
    """Whether a change left the task's timing and its place in a package as they were."""
    was, now = (side.s.node(side.org, task_id, "Task") or {} for side in (before, after))
    return all(was.get(k) == now.get(k) for k in _TIMING) \
        and _place(before._package_index().get(task_id)) == _place(after._package_index().get(task_id))


def _as_often(was: dict, now: dict) -> bool:
    """Whether a task is done at least as often as before, where the two intervals can be compared."""
    if was.get("rule") or now.get("rule") or not was.get("interval") or not now.get("interval"):
        return False
    (kind, a), (other, b) = _length(was["interval"], was["unit"]), _length(now["interval"], now["unit"])
    return kind == other and b <= a * (1 + _CLOSE)


def _jobs(before, after, task_id: str) -> list[dict]:
    """The open work orders the task is on: whether each has started (and why), whether the change leaves
    the task still wanted on it, and whether its line can come off."""
    task = after.s.node(after.org, task_id, "Task") or {}
    kept = _timing_kept(before, after, task_id)
    gone = bool(task.get("retired"))
    view = None if gone else after._task_view(task)
    entry = None if gone else after._package_index().get(task_id)
    out = []
    for wo in before._open_jobs_for(task_id):
        on, now = wo.get("visit_on") or wo.get("due"), after.s.node(after.org, wo["id"], "WorkOrder") or {}
        off = now.get("status") == "cancelled" or after.s.edge(after.org, "FOR", wo["id"], task_id) is None
        started = before._job_started(wo)
        alone = len(before.s.out(before.org, wo["id"], "FOR")) == 1
        needed = not gone and (kept or _still_wanted(before, after, task_id, view or {}, entry, wo, on))
        skips = None if gone or started or alone else after.visit_missed_by(task_id, wo)
        name = f"Work order #{wo['number']}" + (f" (due {_day_words(on)})" if on else "")
        if started:
            text = f"{name} has started: {started}. The task stays on it."
        elif gone:
            text = f"{name} hasn't started and still has this task on it."
        elif needed:
            text = f"{name} hasn't started. The task is still due on it."
        elif _by_turn(after, entry, wo):
            text = f"{name} hasn't started. On {_visits_text(_nth(entry))}, the task isn't on this one."
        else:
            due = _own_due(view)[0]
            text = f"{name} hasn't started. The task isn't due by then" + (f": it's due {_day_words(due)}." if due else ".")
        out.append({"id": wo["id"], "number": wo["number"], "title": wo.get("title", ""), "status": wo["status"],
                    "due": on, "started": bool(started), "why": started, "alone": alone, "needed": needed,
                    "can_take_off": not started and not off, "taken_off": off, "text": text,
                    # Off it, and the plan still has the task on that visit: it's skipped, which a law may not allow.
                    "skips": skips, "by_law": bool(skips and task.get("source") == LAW)})
    return out


def _by_turn(after, entry: dict | None, wo: dict) -> bool:
    """Whether an open work order is a numbered visit of the package that has the task on every Nth: the
    visit's number says whether it's wanted there."""
    raised = after.s.out(after.org, wo["id"], "RAISED_FROM")
    return bool(entry and entry["active"] and raised and raised[0]["id"] == entry["root"]["id"]
                and entry["package"]["id"] == entry["root"]["id"] and _nth(entry) > 1 and wo.get("visit_number"))


def _still_wanted(before, after, task_id: str, view: dict, entry: dict | None, wo: dict, on: str | None) -> bool:
    """Whether the task is still wanted on an open work order: by its visit rule when it's on every Nth
    visit; when it's done as often as before, or more; else by its own timing (due by the work order's
    date or reading)."""
    if _by_turn(after, entry, wo):
        return (int(wo["visit_number"]) - 1) % _nth(entry) == 0
    if _as_often(before.s.node(before.org, task_id, "Task") or {}, view):
        return True
    day, mark = _own_due(view)
    if mark is not None and wo.get("visit_hours") is not None and not (view.get("also_interval")):
        return mark <= float(wo["visit_hours"]) + 1e-9
    return day is None or on is None or day <= on


# ---- the comparison ------------------------------------------------------------------------------

def compare(m, run: Callable, months: int = 12) -> dict:
    """What ``run`` (a function that changes the ``Maintenance`` it's given, and may return the failure
    modes it was about) touches: each task before and after with its package, open work orders and other
    failure modes, and the work over the next ``months``. Nothing is saved."""
    if isinstance(months, bool) or not isinstance(months, (int, float)) or not 1 <= months <= MAX_MONTHS \
            or months != int(months):
        raise Invalid(f"months is a whole number from 1 to {MAX_MONTHS}.")
    after = copy_of(m)
    about = set(run(after) or ())
    after._memo.clear()
    ids = _touched(m, after, about)
    today = m.today()
    until = (date.fromisoformat(add_interval(today, int(months), "months")) - timedelta(days=1)).isoformat()
    # The work of the tasks touched and of those on the same visits: a visit's own cost is shared.
    counted = set(ids)
    for side in (m, after):
        index = side._package_index()
        roots = {index[t]["root"]["id"] for t in ids if t in index}
        counted |= {t for t, e in index.items() if e["root"]["id"] in roots}
    was, was_why = _work(m, counted, until)
    now, now_why = _work(after, counted, until)
    rows = []
    for tid in ids:
        task = after.s.node(after.org, tid, "Task")
        a, b = _side(m, tid, was, was_why), _side(after, tid, now, now_why)
        entry = after._package_index().get(tid) if b else None
        view = after._task_view(task) if b else {}
        fit = fit_of(after, view, entry) if entry else None
        subject = after.s.out(after.org, tid, "ON")
        rows.append({
            "task": {"id": tid, "name": task["name"],
                     "position": {"id": subject[0]["id"], "name": subject[0].get("name", "")} if subject else None},
            "what": "new" if a is None and m.s.node(m.org, tid) is None else "restored" if a is None else
                    "retired" if b is None else
                    "kept" if m.s.node(m.org, tid) == task and _timing_kept(m, after, tid) else "changed",
            "before": a, "after": b, "fit": fit, "jobs": _jobs(m, after, tid),
            "modes": [{"id": x["id"], "text": x.get("text", "")} for x in m._task_modes(tid) if x["id"] not in about]
            if a is not None else [],
            "fixes": [], "_ask": (view, entry, fit) if fit else None})
    totals = {"before": _totals(m, counted, was), "after": _totals(after, counted, now)}
    # Last, as it takes the tasks out of their packages on the copy.
    for row in rows:
        asked = row.pop("_ask")
        if asked:
            row["fixes"] = fixes_for(after, row["task"]["id"], *asked)
    others = len(counted) - len(ids)
    return {"from": today, "until": until, "months": int(months), "tasks": rows, "totals": totals,
            "counts": {"tasks": len(ids), "same_visits": others},
            "note": "Worked out on a copy: nothing is saved. Hours and cost are the planned work of these tasks"
                    + (f" and the {others} on the same visits" if others else "") + "."}


class TaskImpactOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: what a change to a task touches, and the
    follow-up to it."""

    def task_impact(self, task_id: str | None = None, change: dict | None = None, changes: list | None = None,
                    months: int = 12) -> dict:
        """What changing a task's timing, or retiring it, touches: how often it's done, what the next one
        counts from and when that is, the
        package that visits it (and whether its visits still suit it, with ways to put that right), the open
        work orders it's on (started or not), the other failure modes it's done for, and the planned times,
        hours and cost over ``months``, before and after. Reads only.

        ``change``: the fields a task change takes ({interval, unit, also_interval, also_unit, rule, season,
        excluding, start, trigger, counts_from}, or {retire: true}), an RCM decision ({failure_mode_id, consequence?,
        decision}), a new task for one ({failure_mode_id, add_task}) or a proposal accepted ({proposal_id});
        with package and take_off as settle_task takes them, to see the change with its follow-up.
        ``changes``: several, made in order."""
        todo = list(changes or [])
        if change is not None or (task_id and not todo):
            todo.insert(0, {**(change or {}), **({"task_id": task_id} if task_id else {})})
        if not todo:
            raise Invalid("Say what changes: a task_id with its new timing (or retire true), a failure_mode_id with "
                          "its decision, a proposal_id, or a list of these in changes.")
        if len(todo) > MAX_CHANGES:
            raise Invalid(f"At most {MAX_CHANGES} changes at a time.")
        for x in todo:
            tid = _given(x).get("task_id")
            if tid:
                self._get(tid, "Task")
        return compare(self, lambda copy: [mode for x in todo for mode in make(copy, x)], months)

    def with_package_fit(self, out: dict, *task_ids: str) -> dict:
        """The answer to a change to these tasks' timing, for a caller nothing asked first (the API, MCP): with
        ``package_fit``, a row for each whose package doesn't visit it as it's wanted ({task, package, kind,
        text, fixes}; settle_task takes a fix). ``out`` as it was when they all do."""
        rows = []
        for tid in dict.fromkeys(task_ids) if self.cmms else ():
            entry, task = self._package_index().get(tid), self.s.node(self.org, tid, "Task")
            view = self._task_view(task) if entry and task and not task.get("retired") else None
            fit = fit_of(self, view, entry) if view else None
            if fit:
                rows.append({"task": {"id": tid, "name": task["name"]}, "package": _package_brief(self, entry), **fit,
                             "fixes": fixes_for(copy_of(self), tid, view, entry, fit)})
        return {**out, "package_fit": rows} if rows else out

    def settle_task(self, task_id: str, package: dict | None = None, take_off=None, reason="", legal_ok=False) -> dict:
        """The follow-up to a change: how a task sits in its package (``package``: {do: every_nth, every_nth},
        {do: move, package_id, every_nth?} or {do: own}) and the open work orders to take its line off
        (``take_off``: their ids; refused for one that has started). Checked on a copy first, so it all
        happens or none of it does. Returns {task_id, package, taken_off}.

        A line taken off a visit the plan still has the task on is that visit skipped for it. So a task a
        law requires needs ``legal_ok``, as skipping any visit does, and an approval rule on skipping holds
        all of it until somebody agrees (approvals/gate.py)."""
        task = self._get(task_id, "Task")
        if not package and not take_off:
            raise Invalid("Say what to do: package ({do: every_nth, every_nth: 2}, {do: move, package_id} or {do: "
                          "own}), take_off (work order ids), or both.")
        copy = copy_of(self)
        skips = sorted({x["skips"] for x in copy.settle_now(task_id, package, take_off, reason)["taken_off"] if x["skips"]})

        def write(_approval: str | None) -> dict:
            return self.settle_now(task_id, package, take_off, reason)

        if not skips:
            self.settled.add("skip_visit")
            return write(None)
        by_law = task.get("source") == LAW
        self._law_check({"law": [task] if by_law else []}, legal_ok, "skipped")
        following = copy._task_view(copy._get(task_id, "Task")).get("next_due")
        past = self._past_limit("skip_visit", {"kind": "task", "node": task, "tasks": [task], "original_due": skips[0],
                                               "to": following, "reason": reason})
        says = [f"“{task['name']}”: the visit due {long_day(day)} isn't held for it" for day in skips]
        says[-1] += f"; the next is {long_day(following)}" if following else ""
        if package and not rehearsing(self):  # tried on a copy, what it does to the package is said there
            says.append(f"“{task['name']}”: " + _PACKAGE_SAYS[package["do"]])
        return self.decide_one("skip_visit", {
            "task_ids": [task_id], "says": says,
            "still": {"visits": skips, "work_orders": sorted(str(x) for x in take_off)},
        }, {"do": "tasks.settle", "args": {
            "task_id": task_id, **({"package": package} if package else {}), "take_off": list(take_off),
            "reason": reason, **({"legal_ok": True} if by_law else {})}}, task_id, write, past)

    def settle_now(self, task_id: str, package: dict | None, take_off, reason="") -> dict:
        """:meth:`settle_task` without the check on a copy first (its caller has made one)."""
        if package:
            self._settle_package(task_id, package)
        if take_off is not None and not isinstance(take_off, (list, tuple)):
            raise Invalid("take_off is a list of work order ids.")
        off = [self.take_line_off(wid, task_id, reason) for wid in dict.fromkeys(take_off or [])]
        entry = self._package_index().get(task_id)
        return {"task_id": task_id, "package": _package_brief(self, entry) if entry else None, "taken_off": off}

    def _settle_package(self, task_id: str, package: dict) -> None:
        if not isinstance(package, dict) or package.get("do") not in ("every_nth", "move", "own") \
                or set(package) - {"do", "every_nth", "package_id", "text", "gives", "next_due", "overdue", "suggested",
                                   "counts_from"}:
            raise Invalid("package is {do: every_nth, every_nth: 2} (on every 2nd visit; 1 for every visit), {do: "
                          "move, package_id, every_nth?} or {do: own} (out of the package).")
        entry = self._package_index().get(task_id)
        do, nth = package["do"], package.get("every_nth")
        rule = {} if nth in (None, "", 1) else {"visit_rule": "nth", "every_nth": nth}
        if do == "every_nth":
            if entry is None:
                raise Invalid("That task isn't in a package, so it has no visits to count.")
            if nth in (None, ""):
                raise Invalid("every_nth is a whole number of visits: 2 for every 2nd visit, 1 for every visit.")
            covers = entry["member"].get("suppresses")
            self.update_package(entry["package"]["id"], tasks=[{"task_id": task_id, **rule,
                                                                **({"suppresses": covers} if covers else {})}])
            return
        if do == "move" and not package.get("package_id"):
            raise Invalid("Moving it needs the package_id it goes to.")
        if entry is not None:
            if do == "move" and package["package_id"] == entry["package"]["id"]:
                raise Invalid(f"It's in {entry['package']['name']} already.")
            self.remove_package_task(entry["package"]["id"], task_id)
        elif do == "own":
            raise Invalid("That task isn't in a package: it's on its own already.")
        if do == "move":
            self.add_package_task(package["package_id"], task_id, rule.get("visit_rule"), rule.get("every_nth"))
