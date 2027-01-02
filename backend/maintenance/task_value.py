"""What a scheduled task is worth, and the best layered visits for a work package (Dec 2026, gap 2.7).

RePyability computes; Reliafy records. This module gathers the records the library needs and labels
its answers; nothing here is stored.

* **Value of a task** (``value``): what a replace-at-age task saves against not doing it, over a
  window from today: the expected failures with and without it and their cost, the task's own cost,
  and the difference (``repyability.schedule.task_value`` with ``Replaces(part)``: block replacement
  on the task's own dates against running to failure, exact). The part is each failure mode's life
  model with the costs Optimise uses (``task_optimise``), so the two panes agree. Money is the plain
  expected cost over the window (no discounting). Where the model's parameters carry 90% confidence
  bounds, the value is worked out again with each parameter at each end of its bounds, one at a time:
  a sensitivity range, said so.
* **Layered visits** (``layered``): a package whose visits do a cheap task every time and a deeper
  one every k-th visit (a member on every Nth visit, or a layer package). The long-run cost of the
  pattern as it is, the best visit interval and depth k, and the cost of running both to failure
  (``repyability.layered_cost_rate`` and ``optimal_layered_visits``: block replacement, each layer's
  failures an exact renewal count, a visit's own cost charged once a visit).
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any, Optional

import numpy as np
from dateutil.relativedelta import relativedelta

from backend.optional import noted
from backend.maintenance.service import Invalid

#: The window a task's value is worked out over, in months (default and limits).
MONTHS = 12
MAX_MONTHS = 120
#: The deepest layer ratio tried for layered visits.
MAX_RATIO = 12
RANGE_LEVEL = 0.90
RANGE_NOTE = ("Sensitivity: the value with each fitted parameter at each end of its 90% confidence bounds, "
              "one at a time (not a confidence interval for the value).")
YEAR_DAYS = 365.25
#: The inputs value() takes besides months (Optimise's, for a replacement).
VALUE_ARGS = ("failure_mode_id", "model", "planned_cost", "unplanned_cost")


def _num(value, digits: int = 6):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v):
        return None
    return float(f"{v:.{digits}g}")


def _months(months) -> int:
    if months in (None, ""):
        return MONTHS
    try:
        n = float(months)
    except (TypeError, ValueError):
        raise Invalid(f"months is a whole number from 1 to {MAX_MONTHS}; got {months!r}.") from None
    if not n.is_integer() or not 1 <= n <= MAX_MONTHS:
        raise Invalid(f"months is a whole number from 1 to {MAX_MONTHS}; got {months!r}.")
    return int(n)


# ---- the part a mode's task replaces --------------------------------------------------------------

def _part(life: dict, planned: Optional[float], unplanned: float, params: Optional[list] = None):
    """The mode's life as RePyability's NonRepairable with its failure cost (and the planned cost when
    given: the layered optimiser takes both on the part; task_value takes the task's own)."""
    from repyability import NonRepairable

    from backend.services.strategy import _model_from_params

    model, _name = _model_from_params(life["distribution_id"], params or life["params"], life.get("extras"))
    if planned is None:
        return NonRepairable(model, unplanned_cost=float(unplanned))
    return NonRepairable(model, planned_cost=float(planned), unplanned_cost=float(unplanned))


def _replacement_rows(m, db, owners, hidden, task_id: str, **given) -> list[dict]:
    """Optimise's reading of the task (task_optimise.optimise): each failure mode with its life model
    and costs. Reads only."""
    from backend.maintenance import task_optimise

    return task_optimise.optimise(m, db, owners, hidden, task_id, **given)["modes"]


def _why_not(row: dict) -> Optional[str]:
    """Why a mode's row can't be valued as a replacement, or None when it can."""
    if row.get("calculator") != "replacement":
        if row.get("calculator") == "ff":
            return ("A failure-finding test: its value needs the demand rate and what a demand on a failed device "
                    "costs, which aren't recorded on the task yet.")
        if row.get("calculator") == "pf":
            return "A condition check: its value needs what each check finds, which isn't modelled here yet."
        return row.get("nothing") or "Nothing this task does to the part can be valued."
    life = row.get("model")
    if not life or not life.get("usable"):
        return row.get("no_model") or "No life model is linked to this failure mode."
    inputs = row.get("inputs") or {}
    for key in ("planned_cost", "unplanned_cost"):
        if (inputs.get(key) or {}).get("value") is None:
            return (inputs.get(key) or {}).get("text") or "Enter both costs."
    return None


def _usage_and_age(m, position_id: str, life_unit: str, start: date, end_excl: date) -> tuple[Any, float, str, list]:
    """The map from dates to the part's clock over the window, the part's age today in its unit and
    the words for both: (usage, age, words, notes). Invalid when they can't be had."""
    from backend.maintenance import forecast as class_fc
    from backend.maintenance import position_forecast as pf
    from backend.maintenance import schedule
    from backend.maintenance import service as svc

    notes: list[str] = []
    unit = svc._norm_unit(life_unit) or ""
    pos = m._get(position_id, "Position")
    fitment = m.current_fitment(position_id)
    if unit in svc.CALENDAR_UNITS:
        usage = schedule.UsageForecast.calendar(start, end_excl)
        if fitment is None:
            notes.append("Nothing is fitted here: the part is taken as new today.")
            return usage, 0.0, "on the calendar", notes
        age = class_fc._calendar_age(m, position_id, fitment) / svc._DAYS_PER[unit]
        return usage, age, "on the calendar", notes
    if unit != "hours":
        raise Invalid(f"The life model is in {life_unit or 'no unit'}: a task's value is worked out for a life in "
                      "operating hours or calendar time.")
    hours_map = pf._hours_map(m, pos, None, start, end_excl, strict=True)
    if fitment is None:
        notes.append("Nothing is fitted here: the part is taken as new today.")
        return hours_map["usage"], 0.0, hours_map["basis"]["text"], notes
    use = class_fc._use_age(m, position_id, fitment, "hours", age_only=True)
    age = use.get("age")
    if age is None:
        readings = hours_map["readings"]
        fitted_at = svc._reading_at(readings, fitment["from"]) if readings else None
        if fitted_at is None:
            raise Invalid("The part's age in operating hours isn't known: record the hours counter (a reading since "
                          "the item was fitted).")
        age = max(0.0, float(readings[-1]["value"]) - fitted_at)
    return hours_map["usage"], float(age), hours_map["basis"]["text"], notes


def _library_task(m, task_id: str, cost: float, end: date, hours_usage_ok: bool):
    """The task as the library's Task, at ``cost`` each time (what Optimise's planned cost says)."""
    from backend.maintenance import position_forecast as pf
    from backend.maintenance import service as svc

    task = m._get(task_id, "Task")
    if not svc._is_calendar(task["unit"]) and not hours_usage_ok:
        raise Invalid("This task goes by use and the life model is in calendar time: the two can't be laid on "
                      "one clock. Use a life model in operating hours.")
    subject = svc._subject(m.s, m.org, task) or {}
    hours_map = None
    if not svc._is_calendar(task["unit"]) and subject.get("label") == "Position":
        start = date.fromisoformat(m.today())
        hours_map = pf._hours_map(m, subject, None, start, end + timedelta(days=1), strict=True)
    found, why = pf._lib_task(m, task, hours_map, end)
    if why:
        raise Invalid(f"The task can't be put on dates: {why}.")
    lib = found[0]
    data = lib.to_dict()
    data["cost"] = float(cost)
    return type(lib).from_dict(data)


def _bounds_cases(life: dict):
    """(param name, which end, value, params with that one moved) for each parameter with bounds."""
    from backend.services.strategy import _param_bounds

    for i, param in enumerate(life.get("params") or []):
        bounds = _param_bounds(param)
        if bounds is None:
            continue
        for which, value in zip(("lower", "upper"), bounds):
            moved = list(life["params"])
            moved[i] = {**param, "value": value}
            yield param.get("name"), which, float(value), moved


def _value_of_mode(m, task_id: str, row: dict, start: date, end: date, period: str) -> dict:
    from repyability.schedule import Replaces, task_value

    life = row["model"]
    cp = float(row["inputs"]["planned_cost"]["value"])
    cu = float(row["inputs"]["unplanned_cost"]["value"])
    end_excl = end + timedelta(days=1)
    usage, age, clock_words, notes = _usage_and_age(m, row["position_id"], life.get("unit") or "", start, end_excl)
    from backend.maintenance import service as svc

    lib_unit = svc._norm_unit(life.get("unit")) or None
    lib = _library_task(m, task_id, cp, end, hours_usage_ok=lib_unit == "hours")

    def run(params=None):
        return task_value(lib, Replaces(_part(life, None, cu, params)), usage, age=age, unit=lib_unit,
                          period=period)

    try:
        out = run()
    except (ValueError, TypeError, NotImplementedError) as exc:
        raise Invalid(f"The value can't be worked out: {exc}") from None
    total = out.total
    cases = []
    for name, which, value, moved in _bounds_cases(life):
        try:
            v = float(run(moved).total["value"])
        except Exception:  # noqa: BLE001 - a bound the model can't take is left out, never guessed
            noted("maintenance.task_value._value_of_mode")
            continue
        cases.append({"param": name, "bound": which, "value": _num(value), "task_value": _num(v)})
    rng = None
    if cases:
        values = [c["task_value"] for c in cases if c["task_value"] is not None] + [float(total["value"])]
        rng = {"lower": _num(min(values)), "upper": _num(max(values)), "level": RANGE_LEVEL, "sided": "two",
               "kind": "parameter_bounds", "note": RANGE_NOTE, "cases": cases}
    rows = [{"start": s.date().isoformat(), "end": (e - timedelta(seconds=1)).date().isoformat(),
             "value": _num(v), "failures_avoided": _num(f), "task_cost": _num(c)}
            for s, e, v, f, c in zip(out.starts, out.ends, out.value, out.failures_avoided, out.task_cost)]
    return {
        "id": row["id"], "text": row.get("text") or "", "position_id": row["position_id"],
        "position_name": row.get("position_name"),
        "model": {k: life.get(k) for k in ("type", "id", "name", "path", "unit", "words")},
        "costs": {"planned": cp, "unplanned": cu,
                  "planned_source": row["inputs"]["planned_cost"].get("source"),
                  "unplanned_source": row["inputs"]["unplanned_cost"].get("source")},
        "value": _num(total["value"]), "range": rng,
        "failures_with": _num(total["failures_with"]), "failures_without": _num(total["failures_without"]),
        "failures_avoided": _num(total["failures_avoided"]), "task_cost": _num(total["task_cost"]),
        "cost_with": _num(total["cost_with"]), "cost_without": _num(total["cost_without"]),
        "count": int(total["count"]), "dates": [d.isoformat() for d in out.dates][:60],
        "age": _num(age, 4), "unit": out.unit, "clock": clock_words, "by_period": rows,
        "method": "exact", "with_words": out.with_words, "without_words": out.without_words,
        "notes": [*notes, *out.notes],
    }


def value(m, db, owners, hidden, task_id: str, *, months=None, failure_mode_id: str | None = None,
          model: dict | None = None, planned_cost=None, unplanned_cost=None) -> dict:
    """What task ``task_id`` is worth against not doing it, over ``months`` from today (default 12),
    for each failure mode it prevents (or ``failure_mode_id`` only). ``model`` ({type, id}) and the
    costs change what it starts from, as Optimise's do. Reads only."""
    n = _months(months)
    start = date.fromisoformat(m.today())
    end = start + relativedelta(months=n) - timedelta(days=1)
    period = "month" if n <= 36 else "quarter" if n <= 72 else "year"
    rows = _replacement_rows(m, db, owners, hidden, task_id, failure_mode_id=failure_mode_id, model=model,
                             planned_cost=planned_cost, unplanned_cost=unplanned_cost)
    task = m._get(task_id, "Task")
    out_modes = []
    for row in rows:
        why = _why_not(row)
        if why:
            out_modes.append({"id": row["id"], "text": row.get("text") or "", "none": why})
            continue
        try:
            out_modes.append(_value_of_mode(m, task_id, row, start, end, period))
        except Invalid as exc:
            out_modes.append({"id": row["id"], "text": row.get("text") or "", "none": str(exc)})
    return {
        "task": {"id": task["id"], "name": task.get("name") or "", "interval": task.get("interval"),
                 "unit": task.get("unit")},
        "window": {"start": start.isoformat(), "end": end.isoformat(), "months": n, "period": period},
        "money": "Expected costs over the window, not discounted.",
        "against": "Not doing the task: the part runs to failure and is replaced when it fails.",
        "modes": out_modes,
    }


# ---- layered visits --------------------------------------------------------------------------------

def _days(every, unit) -> Optional[float]:
    from backend.maintenance import service as svc

    norm = svc._norm_unit(unit)
    per = svc._DAYS_PER.get(norm) if norm else None
    return float(every) * per if per else None


def _candidates(m, pkg: dict) -> tuple[list[dict], list[dict]]:
    """The package's tasks done at every visit (light) and those done at every k-th (deep): a member
    on every Nth visit, or a layer's task (k its cadence over the package's)."""
    light, deep = [], []
    for member in pkg.get("members") or []:
        task = m.s.node(m.org, member["task_id"], "Task")
        if task is None or task.get("retired"):
            continue
        brief = {"task_id": task["id"], "name": task.get("name") or ""}
        if member.get("visit_rule") == "nth" and member.get("every_nth"):
            deep.append({**brief, "ratio": int(member["every_nth"]), "ratio_exact": True,
                         "how": f"every {int(member['every_nth'])}th visit"})
        else:
            light.append({**brief, "ratio": 1, "how": "every visit"})
    base = _days(pkg["every"], pkg["unit"]) if pkg["unit"] != "hours" else None
    for layer in m._package_layers(pkg["id"]):
        if pkg["unit"] == "hours" or layer.get("unit") == "hours":
            continue
        days = _days(layer["every"], layer["unit"])
        if not base or not days:
            continue
        ratio = max(1, round(days / base))
        exact = abs(days / base - ratio) < 0.02 * ratio
        for member in layer.get("members") or []:
            task = m.s.node(m.org, member["task_id"], "Task")
            if task is None or task.get("retired"):
                continue
            deep.append({"task_id": task["id"], "name": task.get("name") or "", "ratio": ratio, "ratio_exact": exact,
                         "how": f"on {layer['name']} (about every {ratio}th visit)" if not exact
                         else f"on {layer['name']} (every {ratio}th visit)", "layer": {"id": layer["id"],
                                                                                       "name": layer["name"]}})
    return light, deep


def _layer_part(m, db, owners, hidden, task_id: str) -> tuple[Optional[dict], Optional[str]]:
    """The first failure mode of the task that Optimise can value as a replacement: ({row}, None), or
    (None, why not)."""
    rows = _replacement_rows(m, db, owners, hidden, task_id)
    reasons = []
    for row in rows:
        why = _why_not(row)
        if why is None:
            return row, None
        reasons.append(why)
    return None, (reasons[0] if reasons else "This task prevents no failure mode yet: link the one it prevents.")


def layered(m, db, owners, hidden, package_id: str, light_task_id: str | None = None,
            deep_task_id: str | None = None) -> dict:
    """The package's layered visits: the light task (every visit), the deep task (every k-th visit),
    the long-run cost of the pattern now, the best interval and k, and running both to failure. The
    tasks default to the first of each kind that has a life model and costs. Reads only."""
    from repyability import layered_cost_rate, optimal_layered_visits

    from backend.maintenance import service as svc
    from backend.services import running_clock

    pkg = m._get(str(package_id or ""), "WorkPackage")
    chain = m._package_chain(pkg)
    if len(chain) > 1:
        raise Invalid(f"{pkg['name']} is a layer on {chain[1]['name']}: open the top package to see its layered "
                      "visits.")
    light_c, deep_c = _candidates(m, pkg)
    out: dict = {"package": {"id": pkg["id"], "name": pkg["name"], "every": pkg["every"], "unit": pkg["unit"]},
                 "light_choices": light_c, "deep_choices": deep_c}
    if pkg["unit"] == "hours":
        return out | {"none": "A package by operating hours: layered visits are worked out for packages on the "
                              "calendar for now."}
    if not light_c or not deep_c:
        return out | {"none": "Layered visits need a task done every visit and one done every few visits (a task on "
                              "every Nth visit, or a layer's task)."}

    def pick(choices, wanted, what):
        if wanted:
            found = next((c for c in choices if c["task_id"] == wanted), None)
            if found is None:
                raise Invalid(f"That task isn't one done {what} in this package.")
            row, why = _layer_part(m, db, owners, hidden, wanted)
            return found, row, why
        first_why = None
        for c in choices:
            row, why = _layer_part(m, db, owners, hidden, c["task_id"])
            if row is not None:
                return c, row, None
            first_why = first_why or why
        return choices[0], None, first_why

    light, light_row, light_why = pick(light_c, light_task_id, "every visit")
    deep, deep_row, deep_why = pick(deep_c, deep_task_id, "every few visits")
    out |= {"light": light, "deep": deep}
    if light_row is None or deep_row is None:
        who = light["name"] if light_row is None else deep["name"]
        return out | {"none": f"{who}: {light_why if light_row is None else deep_why}"}
    lu, du = (svc._norm_unit(r["model"].get("unit")) or "" for r in (light_row, deep_row))
    if lu != du:
        return out | {"none": f"The two life models are in different units ({lu or 'none'} and {du or 'none'}): "
                              "layered visits need both in one unit."}
    clock = running_clock.for_position(m, light_row["position_id"])
    if lu == svc._norm_unit(pkg["unit"]):
        factor, converted = 1.0, None
    else:
        why = running_clock.refusal(lu, pkg["unit"], clock)
        conv = None if why else running_clock.conversion(lu, pkg["unit"], clock)
        if conv is None:
            return out | {"none": why or f"The life models are in {lu} and the package in {pkg['unit']}: they can't "
                                         "be compared."}
        factor, converted = float(conv["factor"]), running_clock.note(conv)
    # factor: package units per life unit. Cost rates come per life unit; a year is that many.
    pkg_days = _days(1, pkg["unit"])
    life_per_year = (YEAR_DAYS / pkg_days) / factor

    visit_cost = float(pkg.get("visit_cost") or 0.0)
    a, b = (_part(r["model"], r["inputs"]["planned_cost"]["value"], r["inputs"]["unplanned_cost"]["value"])
            for r in (light_row, deep_row))
    interval_life = float(pkg["every"]) / factor
    try:
        now_rate = layered_cost_rate(a, b, interval_life, deep["ratio"], visit_cost=visit_cost)
        best = optimal_layered_visits(a, b, visit_cost=visit_cost, max_ratio=MAX_RATIO)
    except (ValueError, TypeError) as exc:
        return out | {"none": f"Layered visits can't be worked out: {exc}"}
    rtf = sum(p.cu / float(np.atleast_1d(p.reliability.mean())[0]) for p in (a, b))

    def a_year(rate):
        return _num(rate * life_per_year, 6) if rate is not None and math.isfinite(rate) else None

    def in_pkg(interval):
        return _num(interval * factor, 4) if math.isfinite(interval) else None

    def described(row, choice):
        return {"task_id": choice["task_id"], "name": choice["name"], "mode": row.get("text") or "",
                "model": {k: row["model"].get(k) for k in ("type", "id", "name", "path", "unit", "words")},
                "planned_cost": row["inputs"]["planned_cost"]["value"],
                "unplanned_cost": row["inputs"]["unplanned_cost"]["value"]}

    return out | {
        "light_part": described(light_row, light), "deep_part": described(deep_row, deep),
        "visit_cost": visit_cost, "unit": pkg["unit"], "converted": converted,
        "now": {"interval": _num(pkg["every"], 4), "ratio": deep["ratio"], "ratio_exact": deep.get("ratio_exact", True),
                "cost_a_year": a_year(now_rate)},
        "best": {"interval": in_pkg(best.interval), "ratio": best.ratio,
                 "deep_interval": in_pkg(best.deep_interval), "cost_a_year": a_year(best.cost_rate),
                 "visits_a_year": a_year(best.visit_cost_rate), "light_a_year": a_year(best.light_cost_rate),
                 "deep_a_year": a_year(best.deep_cost_rate), "at_max_ratio": best.ratio == MAX_RATIO},
        "run_to_failure_a_year": a_year(rtf),
        "by_ratio": [{"ratio": c.ratio, "interval": in_pkg(c.interval), "cost_a_year": a_year(c.cost_rate)}
                     for c in best.by_ratio],
        "method": "exact",
        "assumptions": ["Visits keep to fixed dates (block replacement): a part that fails is replaced at once and "
                        "renewed again at its next visit.",
                        "Each task renews its part as new; the light task at every visit, the deep task at every "
                        "k-th.",
                        "Costs are long-run expected costs a year at today's prices, not discounted; a visit's own "
                        "cost is charged once a visit."],
    }
