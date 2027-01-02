"""The forecast itself: ``position_forecast`` gathers the position's tree, hours, tasks and
life models, has RePyability work out each number, and labels the answer."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from functools import partial

import numpy as np

from backend import log_facts
from backend.maintenance import service as svc
from backend.maintenance.decision_timing import words as timing_words
from backend.maintenance.service import Invalid, Maintenance
from backend.maintenance.forecasting.windows import (
    ASSUMES_24H, MAX_POSITIONS, MAX_ROWS, MAX_TASKS, RANGE_LEVEL, RANGE_WORDS, _check, _money, _num, _short,
    _subtree, _until, cut_short, horizon, window_start,
)
from backend.maintenance.forecasting.hours import _carry, _hours_map, _own_hours, _period_hours
from backend.maintenance.forecasting.tasks import _task_rows
from backend.maintenance.forecasting.lives import _lives_on, _lives_served
from backend.maintenance.forecasting.failures import _model_forecast, _no_failure, _sum_range
from backend.maintenance.forecasting.counts import use_by_period
from backend.maintenance.forecasting.costs import _cost_basis_words, _planned_split, _prompts, _split_each, _visits


# ---- the forecast ----------------------------------------------------------------------------

def served_modes(m: Maintenance, task_ids) -> set:
    """The failure modes the tasks serve (MITIGATES): a task's or a package's forecast counts the
    failures of these only."""
    out = set()
    for tid in task_ids or ():
        for fm in m.s.out(m.org, tid, "MITIGATES"):
            if fm.get("label") == "FailureMode" and not fm.get("retired"):
                out.add(fm["id"])
    return out


@log_facts.logged("calculation", log_facts.only("position_forecast"))
def position_forecast(m: Maintenance, position_id: str, root: str | None = None, period="month", periods=12,
                      fetch=None, end=None, task_ids=None, strict: bool = False, whatif: dict | None = None,
                      start=None, working_at_start: bool = False) -> dict:
    """The forecast for a position and everything under it: see the module docstring.
    ``fetch(model_type, model_id)`` opens a saved model (position_models.fetcher); without
    it, no failures are forecast. ``end`` (an ISO date): the horizon's last day instead of
    ``periods``. ``task_ids``: only these tasks, and the failures of the modes they serve (a
    task's or a package's forecast). ``strict``: hours by a duty only (``_hours_map``).
    ``start`` (an ISO date, today or later; with ``end``): a window that starts in the future
    (a campaign on its own). It is the part of the forecast from today that falls inside it: the
    work due then, and the failures then, those of the items that replaced one that failed sooner
    among them. ``working_at_start``: each item in place today is taken to be working at the start
    instead, aged to it through its position's hours (its plan, else its hours rate, else all the time)."""
    from backend.maintenance import schedule

    period, periods = _check(period, periods)
    only = set(task_ids) if task_ids is not None else None
    served = served_modes(m, only) if only is not None else None
    pos = m._get(position_id, "Position")
    within = m.forecast_within(pos["id"], root)
    today = m.today()
    first = window_start(today, start)
    if end not in (None, ""):
        start = first
        end = _until(start, end)
        periods = None
    elif first > date.fromisoformat(today):
        raise Invalid("A window that starts later needs its end (or a window) too.")
    else:
        start, end = horizon(today, period, periods)
    now = date.fromisoformat(today)
    later = start > now
    end_excl = end + timedelta(days=1)
    calendar = schedule.UsageForecast.calendar(start, end_excl).by_period(period)
    starts = [d.date() if isinstance(d, datetime) else d for d in calendar.starts]
    n = len(starts)
    if n > MAX_ROWS:
        raise Invalid(f"That's {n:,} {period}s: group by a longer period, or forecast a shorter time "
                      f"(at most {MAX_ROWS} rows).")
    periods = periods or n
    zeros = lambda: np.zeros(n)  # noqa: E731
    count, labour, planned = zeros(), zeros(), zeros()
    labour_cost, materials_cost = zeros(), zeros()
    fail_exp, fail_cost = zeros(), zeros()
    down_hours, down_cost = zeros(), zeros()
    tasks_out, not_on_dates, models, not_forecast, by_position, states = [], [], [], [], [], []
    due_in: list[list[dict]] = [[] for _ in range(n)]
    slot = lambda d: max(0, min(n - 1, int(np.searchsorted(np.array(starts), d, side="right")) - 1))  # noqa: E731
    stops, curves = list(calendar.ends), {}
    no_cost_tasks, no_hours_tasks = set(), set()
    model_rows = []
    hours_by_position = []  # each position with hours of its own (not taken from above): by period
    tree = _subtree(m, position_id, within)
    from backend.maintenance import support_whatif

    supporting = support_whatif.supporting_tasks(m, [n["id"] for n, _d in tree]) if fetch is not None else []
    own_map = None
    n_tasks = 0
    for node, depth in tree:
        hours_map = _hours_map(m, node, root, start, end_excl, strict=strict)
        if node["id"] == position_id:
            own_map = hours_map
        node_hours = _period_hours(hours_map, period, n)
        if node_hours is not None and _own_hours(hours_map):
            hours_by_position.append({"position": {"id": node["id"], "name": node.get("name", "")},
                                      "basis": hours_map["basis"]["text"], "kind": hours_map["basis"]["kind"],
                                      "hours": [_num(h) for h in node_hours], "total": _num(sum(node_hours))})
        # A window that starts later is cut out of the forecast from today: each task from when it was last
        # done, each part from its age now.
        from_now = _hours_map(m, node, root, now, end_excl, strict=strict) if later else hours_map
        rows, skipped, lib_tasks = _task_rows(m, node, from_now, now if later else start, end, only, whatif=whatif)
        n_tasks += len(rows)
        if n_tasks > MAX_TASKS:
            raise Invalid(f"More than {MAX_TASKS} tasks under this position: open a smaller branch.")
        for s in skipped:
            not_on_dates.append({**s, "position": {"id": node["id"], "name": node.get("name", "")}})
        mine = {"count": 0, "labour": 0.0, "planned": 0.0, "failures": 0.0, "failure_cost": 0.0}
        if lib_tasks:
            first_day = now if later else start
            usage = from_now["usage"] if from_now else None
            work = schedule.work_by_period(lib_tasks, period, first_day, end, usage=usage)
            no_cost_tasks.update((node["id"], t) for t in work.no_cost)
            no_hours_tasks.update((node["id"], t) for t in work.no_hours)
            if not later:
                count += np.asarray(work.count, dtype=float)
                labour += np.asarray(work.hours, dtype=float)
                planned += np.asarray(work.cost, dtype=float)
                mine.update(count=int(sum(work.count)), labour=float(sum(work.hours)), planned=float(sum(work.cost)))
            for lib, view, task, basis, first, by_use in rows:
                due = lib.due(first_day, end, usage=usage)
                done = list(due.done)
                moments = list(due.moments or ())
                overdue = bool(due.overdue)
                counted = []  # the dates the library's count above leaves out
                if first:
                    # The date set by hand: done then (at the start, when it's already past), counted here.
                    day = max(date.fromisoformat(first), first_day)
                    overdue = date.fromisoformat(first) < first_day
                    done.insert(0, day)
                    counted = [day]
                if later:
                    # Only what falls in the window; what was due before it was done then.
                    moments = [None] * (len(done) - len(moments)) + moments
                    kept = [k for k, d in enumerate(done) if d >= start]
                    done, moments, overdue = [done[k] for k in kept], [moments[k] for k in kept], False
                    counted = done
                for d in counted:
                    count[slot(d)] += 1
                    labour[slot(d)] += lib.duration or 0.0
                    planned[slot(d)] += lib.cost or 0.0
                mine.update(count=mine["count"] + len(counted),
                            labour=mine["labour"] + len(counted) * (lib.duration or 0.0),
                            planned=mine["planned"] + len(counted) * (lib.cost or 0.0))
                dates = [d.isoformat() for d in done]
                lab_each, mat_each = _split_each(view)
                for k, d in enumerate(done):
                    idx = slot(d)
                    labour_cost[idx] += lab_each
                    materials_cost[idx] += mat_each
                    due_in[idx].append({"task_id": task["id"], "name": task["name"], "date": d.isoformat(),
                                        "position": {"id": node["id"], "name": node.get("name", "")},
                                        "overdue": bool(overdue and k == 0)})
                # The moment the meter reaches each one (by use only: a calendar date has no time).
                moments = [x.strftime("%Y-%m-%dT%H:%M") if x else None for x in moments] if by_use else []
                tasks_out.append({
                    "id": task["id"], "name": task["name"],
                    "position": {"id": node["id"], "name": node.get("name", "")},
                    "how_often": timing_words(view),
                    "by_use": by_use, "dates": dates, "moments": moments if any(moments) else [],
                    "limits": list(due.limits),
                    "overdue": overdue, "count": len(done),
                    "cost_each": (view.get("cost") or {}).get("amount"), "labour_each": lib.duration,
                    "labour_cost_each": _money(lab_each), "materials_cost_each": _money(mat_each),
                    "next_due": view.get("next_due"), "rests_on": basis, "notes": list(due.notes)})
        if fetch is not None:
            here = {"id": node["id"], "name": node.get("name", "")}
            carry = None
            lives, left_out = _lives_on(m, node)
            not_forecast.extend({**x, "position": here} for x in left_out)
            if served is not None:
                lives = _lives_served(m, node, lives, served)
            for link, mode_ids in lives:
                # A life in hours with no duty runs all the time (running_clock), strict or not.
                if later and carry is None:
                    carry = {**_carry(m, node, root, now, start, strict), "working": bool(working_at_start)}
                asked = partial(_model_forecast, m, fetch, node, hours_map if working_at_start else from_now, start,
                                end_excl, period, link, mode_ids, supporting=supporting, whatif=whatif, carry=carry,
                                root=root, stops=stops, curves=curves)
                found, why = asked(each_range=len(tree) == 1)
                if why:
                    not_forecast.append({**why, "position": here})
                if found:
                    last_asked = asked
                    fc = found["fc"]
                    expected = np.asarray(fc.expected_failures, dtype=float)[:n]
                    fail_exp += expected
                    if fc.expected_cost is not None:
                        fail_cost += np.asarray(fc.expected_cost, dtype=float)[:n]
                    row_ = found["row"]
                    if row_["downtime_hours_each"]:
                        down_hours += expected * row_["downtime_hours_each"]
                        if row_["cost_per_failure"] is not None and row_["downtime_rate"]:
                            down_cost += expected * row_["downtime_hours_each"] * row_["downtime_rate"]
                    model_rows.append(found)
                    models.append(found["row"])
                    mine["failures"] += float(found["row"]["expected_failures"] or 0)
                    mine["failure_cost"] += float(found["row"]["expected_cost"] or 0)
        by_position.append({"position": {"id": node["id"], "name": node.get("name", "")}, "depth": depth,
                            "tasks": mine["count"], "labour_hours": _num(mine["labour"]),
                            "planned_cost": _money(mine["planned"]), "failures": _num(mine["failures"]),
                            "failure_cost": _money(mine["failure_cost"]),
                            "hours": _num(sum(node_hours)) if node_hours is not None else None,
                            "hours_basis": hours_map["basis"]["text"] if hours_map else None})

    # The range: one model, its own (exact) per period; several, the total assuming independence.
    if len(model_rows) == 1 and len(tree) > 1:
        model_rows[0]["fc"] = last_asked(each_range=True)[0]["fc"]
    single = model_rows[0]["fc"] if len(model_rows) == 1 else None
    # A life with checks counted has no range yet (the library gives none for checks): the total has none either.
    ranged = all(r["fc"].total.get("failure_probabilities") for r in model_rows)
    if model_rows and (single is not None or ranged):
        if single is not None:
            f_lo, f_hi = single.total.get("failures_low"), single.total.get("failures_high")
            c_lo, c_hi = single.total.get("cost_low"), single.total.get("cost_high")
        else:
            f_lo, f_hi, c_lo, c_hi = _sum_range(model_rows)
    else:
        f_lo = f_hi = c_lo = c_hi = None
    prob_any = None
    if model_rows and all(r["fc"].total.get("probability") is not None for r in model_rows):
        none = 1.0
        for r in model_rows:
            none *= 1.0 - float(r["fc"].total["probability"])
        prob_any = 1.0 - none
    no_failure = _no_failure(model_rows, start, end)
    hours = _period_hours(own_map, period, n)
    visit_cost, visit_count = _visits(m, tasks_out, starts, n)
    planned = planned + visit_cost
    priced = bool(model_rows) and any(r["row"]["cost_per_failure"] for r in model_rows)
    any_downtime = any(r["row"]["downtime_hours_each"] for r in model_rows)
    rows = []
    for k in range(n):
        p_end = (starts[k + 1] - timedelta(days=1)) if k + 1 < n else end
        unplanned = _money(fail_cost[k]) if priced else None
        row = {"start": starts[k].isoformat(), "end": p_end.isoformat(),
               "hours": _num(hours[k]) if hours and k < len(hours) else None,
               "tasks": int(count[k]), "labour_hours": _num(labour[k]), "planned_cost": _money(planned[k]),
               **_planned_split(planned[k], labour_cost[k], materials_cost[k], visit_cost[k]),
               "visits": int(visit_count[k]),
               "failures": _num(fail_exp[k]) if model_rows else None,
               "failure_cost": unplanned, "unplanned_cost": unplanned,
               "downtime_hours": _num(down_hours[k]) if any_downtime else None,
               "downtime_cost": _money(down_cost[k]) if any_downtime and priced else None,
               "total_cost": _money(planned[k] + (fail_cost[k] if priced else 0.0)),
               "due": sorted(due_in[k], key=lambda d: (d["date"], d["name"]))}
        if single is not None:
            row["failures_range"] = [_num(single.failures_low[k]) if single.failures_low is not None else None,
                                     _num(single.failures_high[k]) if single.failures_high is not None else None]
            row["cost_range"] = [_money(single.cost_low[k]) if single.cost_low is not None else None,
                                 _money(single.cost_high[k]) if single.cost_high is not None else None]
        rows.append(row)

    total_cost = float(fail_cost.sum()) if model_rows else None
    unpriced = [r["row"] for r in model_rows if r["row"]["cost_per_failure"] is None]
    totals = {"tasks": int(count.sum()), "labour_hours": _num(labour.sum()), "planned_cost": _money(planned.sum()),
              **_planned_split(planned.sum(), labour_cost.sum(), materials_cost.sum(), visit_cost.sum()),
              "visits": int(visit_count.sum()),
              "failures": _num(fail_exp.sum()) if model_rows else None,
              "failures_range": [f_lo, f_hi] if model_rows else None,
              "failure_cost": _money(total_cost) if priced else None,
              "unplanned_cost": _money(total_cost) if priced else None,
              "cost_range": [_money(c_lo), _money(c_hi)] if model_rows and c_lo is not None else None,
              "downtime_hours": _num(down_hours.sum()) if any_downtime else None,
              "downtime_cost": _money(down_cost.sum()) if any_downtime and priced else None,
              "total_cost": _money(planned.sum() + (total_cost if priced else 0.0)),
              # Every failure forecast has a cost: the total is planned plus unplanned in full.
              "total_complete": not unpriced,
              "hours": _num(sum(hours)) if hours is not None else None,
              "probability": _num(prob_any, 3),
              "no_failure": no_failure,
              # Some failures counted assume running 24 h a day (no duty, no hours counter): said on the number.
              "assumes_24h": any(r["row"].get("assumes_24h") for r in model_rows)}
    cost_basis = _cost_basis_words(totals, unpriced)

    # States (plan 4.3): what's missing, said plainly with what to do.
    if len(tree) >= MAX_POSITIONS:
        states.append({"kind": "truncated", "text": f"{cut_short()}."})
    if not_on_dates and any("no operating plan and no hours readings" in x["reason"] for x in not_on_dates):
        states.append({"kind": "no_plan_no_readings",
                       "text": "Say how this runs (an operating plan), or record an hours reading, to put the tasks "
                               "by use on dates."})
    if own_map and own_map["basis"].get("ended"):
        states.append({"kind": "plan_ended",
                       "text": f"The operating plan ended on {_short(own_map['basis']['ended'])}: nothing runs after "
                               "it, so no hours are added. Give it a new plan if it still runs."})
    for x in not_forecast:
        if x["reason"].startswith(("this life is in", "This model is in")):
            states.append({"kind": "unit_not_measured", "position": x["position"],
                           "text": f"{x['position']['name']}: {x['reason'].rstrip('.')}."})
    assumed_at = [r["position"]["name"] for r in models if r.get("assumes_24h")]
    if assumed_at:
        names = ", ".join(assumed_at[:3]) + (f" and {len(assumed_at) - 3} more" if len(assumed_at) > 3 else "")
        states.append({"kind": "assumes_24h",
                       "text": f"{names}: no duty and no hours counter, so its failures assume it runs 24 h a day, "
                               "since it was fitted and through the forecast. Set its duty in Operations, or record "
                               "an hours reading."})
    from backend.maintenance import position_models as pmodels

    for r in models:
        # A model fitted on other records than today's (model_basis.py): said, never refitted for them.
        try:
            if r.get("class_model"):
                behind = pmodels.stale(m, {"role": "class", "source": r["class_model"]})
            else:
                behind = pmodels.stale(m, m.model_link(r["link_id"])) if r.get("link_id") else None
        except (svc.NotFound, svc.Invalid):
            behind = None
        if behind:
            r["out_of_date"] = behind
            states.append({"kind": "model_out_of_date", "position": r["position"],
                           "text": f"{r['position']['name']}: its life model, {r['name']}. {behind}."})
        if r["placeholder"]:
            states.append({"kind": "placeholder", "position": r["position"],
                           "text": f"{r['position']['name']}: its life model, {r['name']}, was typed in, not fitted "
                                   "from data. Treat its failures as a placeholder until it's fitted."})

    prompts = _prompts(m, fetch, tree, tasks_out, models, root)
    if prompts["no_failure_cost"]:
        counted = sum(1 for x in prompts["no_failure_cost"] if x["counted"])
        if counted:
            states.append({"kind": "no_failure_cost",
                           "text": f"{counted} failure mode{'s' if counted != 1 else ''} forecast here "
                                   f"{'have' if counted != 1 else 'has'} no failure cost: the unplanned cost leaves "
                                   "their failures out. Enter what a failure costs (listed under What to enter)."})
    answer = _answer(end, totals, len(not_on_dates), start if later else None,
                     inferred=(own_map["basis"].get("rate_per_day")
                               if own_map and own_map["basis"].get("kind") == "rate" else None),
                     nothing=not tasks_out and not model_rows)
    words = (f"{len(tree)} position{'s' if len(tree) != 1 else ''} ({pos.get('name', '')} and everything inside "
             "it)" if len(tree) > 1 else pos.get("name", ""))
    notes = ["Each task is assumed done on its due date: an interval counts again from then; a pattern keeps its "
             "own dates.",
             *([later_words(start, working_at_start)] if later else []),
             "A failed item is assumed replaced at once with a like one.",
             "Expected failures count the maintenance on the failure modes each life is for: a replacement at "
             "its interval, and an on-condition check against its P-F interval (the warnings it misses fail)."]
    if len(model_rows) > 1:
        notes.append("Expected failures and costs add up over positions; the total's range assumes the positions "
                     "fail independently. Ranges by period are per position.")
    if no_cost_tasks:
        notes.append(f"{len(no_cost_tasks)} task{'s have' if len(no_cost_tasks) != 1 else ' has'} no cost: the "
                     "planned cost leaves them out.")
    if no_hours_tasks:
        notes.append(f"{len(no_hours_tasks)} task{'s have' if len(no_hours_tasks) != 1 else ' has'} no labour in "
                     "its LSA: the labour hours leave them out.")
    unknown_note = svc.unknown_fit_note(sorted({r["position"]["name"] for r in models if r.get("fitted_date_unknown")}))
    if unknown_note:
        notes.append(unknown_note)
    out = {
        "position": {"id": pos["id"], "name": pos.get("name", "")}, "root": root, "today": today,
        "period": period, "periods": periods, "start": start.isoformat(), "end": end.isoformat(),
        "starts_later": later, **({"working_at_start": bool(working_at_start)} if later else {}),
        "covers": words, "answer": answer, "range": RANGE_WORDS, "range_level": RANGE_LEVEL,
        "hours_basis": own_map["basis"]["text"] if own_map else None,
        "hours_source": own_map["basis"]["kind"] if own_map else None,
        "hours_rate_per_day": own_map["basis"].get("rate_per_day") if own_map else None,
        # Lives in a unit of use that isn't hours (km): each way they're laid on dates, in words, and
        # whether every life here is one (then the hours say nothing about the failures).
        "use_basis": sorted({r["use_basis"]["text"] for r in models if r.get("use_basis")}),
        "use_only": bool(models) and all(r.get("use_basis") for r in models),
        "rows": rows, "totals": totals, "hours_by_position": hours_by_position,
        "use_by_period": use_by_period(model_rows),
        "tasks": tasks_out, "not_on_dates": not_on_dates,
        "models": models, "not_forecast": not_forecast, "by_position": by_position,
        "states": states, "notes": notes, "prompts": prompts, "cost_basis": cost_basis,
        "truncated": len(tree) >= MAX_POSITIONS,
    }
    from backend.maintenance import forecast_lines

    out["lines"] = forecast_lines.build(m, out, model_rows, tree, root)
    return out


def later_words(start: date, working: bool) -> str:
    """What a window that starts after today counts, in words."""
    if working:
        return (f"The window starts on {_short(start)}: each item in place today is aged to then by the hours its "
                "position runs (its operating plan, else its hours rate, else all the time) and taken to be working "
                "then, so a chance of no failure is the chance of getting through the window given it starts "
                "working.")
    return (f"The window starts on {_short(start)}: it is the forecast from today, counting only what falls inside it. "
            "An item that fails before it starts is replaced then, by a like one that runs in the window, and work due "
            "before it is done then.")


def _answer(end: date, t: dict, left_out: int = 0, start: date | None = None, inferred: float | None = None,
            nothing: bool = False) -> str:
    """The answer first: "To 30 Nov 2027: 58 tasks, about 46 labour hours, $2,800 planned;
    0.62 failures expected (0 to 1), about $2,990." (a window that starts later: "From 7 Dec
    2026 to 20 Dec 2026: …"). ``inferred``: the hours a day worked out from the hour meter's
    readings (no duty set), said on the failures that rest on it. ``nothing``: no task and no
    item fitted with a life here, said as not enough to forecast, never "0 tasks"."""
    when = f"From {_short(start)} to {_short(end)}: " if start else f"To {_short(end)}: "
    if nothing and not t["tasks"] and t["failures"] is None:
        return (when + "not enough to forecast: nothing here has a task, or an item fitted with a life model"
                + (f". {left_out} task{'s' if left_out != 1 else ''} can't be put on dates yet (see Left out)"
                   if left_out else "") + ".")
    parts = [f"{t['tasks']} task{'s' if t['tasks'] != 1 else ''}"]
    if t["labour_hours"]:
        parts.append(f"about {t['labour_hours']:,.0f} labour hours")
    if t["planned_cost"]:
        parts.append(f"${t['planned_cost']:,.0f} planned")
    text = when + ", ".join(parts)
    if t["failures"] is not None:
        lo, hi = t["failures_range"] or (None, None)
        rng = f" ({lo:g} to {hi:g}, 90% range)" if lo is not None and hi is not None else ""
        text += f"; {t['failures']:.2g} failures expected{rng}"
        if t.get("assumes_24h"):
            text += f" ({ASSUMES_24H})"
        elif inferred:
            text += f" (at about {inferred:,.3g} h a day, worked out from its hour-meter readings: no duty set)"
        if t["failure_cost"] is not None:
            text += f", about ${t['failure_cost']:,.0f}"
    if t.get("failure_cost") is not None:
        text += (f"; about ${t['total_cost']:,.0f} in all (${t['planned_cost'] or 0:,.0f} planned, "
                 f"${t['failure_cost']:,.0f} unplanned)")
    if left_out:
        text += f". {left_out} task{'s' if left_out != 1 else ''} can't be put on dates yet (see Left out)"
    return text + "."
