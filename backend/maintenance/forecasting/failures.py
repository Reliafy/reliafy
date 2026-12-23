"""Expected failures and their cost from one life model, by calendar period or by windows of
operating time, with the 90% range; the chance of no failure; and the range of a sum over
positions."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import numpy as np

from backend.maintenance import service as svc
from backend.maintenance.service import Maintenance
from backend.maintenance.forecasting.hours import _counter_at, _start_of, _use_map, _use_now
from backend.maintenance.forecasting.windows import SAMPLES, _LIB_UNITS, _money, _num, _short
from backend.maintenance.forecasting.lives import _cost_per_failure, _in_life_unit, _task_effects


class _Credited:
    """A forecast with on-condition checks counted: the library's failures thinned by the share
    of warnings the checks miss (expected values only; no ranges or chances, which the library
    doesn't give for checks yet)."""

    def __init__(self, fc, miss: float):
        self.base = fc  # the failures if nothing found them (forecast_lines splits found and missed)
        self.miss = miss
        self.method = fc.method
        self.notes = fc.notes
        self.expected_failures = np.asarray(fc.expected_failures, dtype=float) * miss
        self.expected_cost = None if fc.expected_cost is None else np.asarray(fc.expected_cost, dtype=float) * miss
        self.failures_low = self.failures_high = self.cost_low = self.cost_high = None
        cost = fc.total.get("expected_cost")
        self.total = {"expected_failures": float(fc.total["expected_failures"]) * miss,
                      "expected_cost": None if cost is None else float(cost) * miss,
                      "probability": None}


def _model_forecast(m: Maintenance, fetch, pos: dict, hours_map, start: date, end_excl: date, period: str,
                    link: dict | None = ..., mode_ids=None, windows=None, supporting=None, whatif=None,
                    carry: dict | None = None, root=None, each_range: bool = True):
    """A life on the position (``link``; by default the model in use), forecast by period with
    the tasks of the failure modes it's for (``mode_ids``; None: all the position's) counted:
    (found, None) or (None, reason). ``windows(life_unit, usage)``: forecast in these windows
    instead of calendar periods (the forecast details by operating hours): their ends in the
    life's unit from now, or a reason they can't be had. ``carry`` (a window that starts after
    today: {hours, days, start}): the item in place today is aged by the hours its plan gives (or the
    days) until the window starts, and taken to be working then. A life in a unit of use that isn't
    hours (km, landings) is laid on dates by what its duty (``root``: inside the asset opened) or its
    counter's readings give of it a day. ``each_range`` False: only the whole horizon's range is wanted,
    not each period's (several lives added up), which is most of the work (``_whole_range``)."""
    from repyability import NonRepairable

    from backend.maintenance import forecast as class_fc
    from backend.maintenance import schedule
    from backend.services.strategy import StrategyError, _model_from_params

    if link is ...:
        link = m.in_use_link(pos["id"])
    if link is None:
        return None, None
    brief = {"link_id": link["id"], "name": link.get("name") or "", "model_type": link["model_type"]}
    if link.get("class_model"):
        brief["class_model"] = link["class_model"]  # the class's, not attached here
    if mode_ids:
        brief["failure_modes"] = [{"id": i, "text": (m.s.node(m.org, i) or {}).get("text", "")} for i in mode_ids]
    if link["model_type"] == "rbd":
        return None, {**brief, "reason": "a system diagram (RBD): its blocks' positions are forecast instead"}
    limit = link["model_type"] == "degradation_model"
    if link["model_type"] != "model" and not (limit and mode_ids):
        return None, {**brief, "reason": "not a non-repairable life model: not laid on dates yet" if not limit else
                      "a degradation model counts for the failure modes it's linked for: link it to a failure mode"}
    doc = fetch(link["model_type"], link["model_id"])
    if doc is None:
        return None, {**brief, "reason": "the model can't be opened (deleted, or not shared with you)"}
    r = dict(getattr(doc, "results", None) or {})
    if limit:
        # Its time to the limit (the fitted distribution of when each path crosses it): a crossing is
        # the mode's failure, charged its failure cost (task_optimise.life_of reads the same).
        life = r.get("life_model") or {}
        if not life.get("distribution_id"):
            return None, {**brief, "reason": "this degradation model has no time-to-limit distribution yet: refit it"}
        r = {**r, "distribution_id": life["distribution_id"], "params": life.get("params") or [], "extras": None}
    kind = "distribution" if limit else getattr(doc, "kind", "distribution")
    if kind != "distribution" or (r.get("extras") or {}).get("p") is not None:
        return None, {**brief, "reason": "a covariate, joint or limited-failure model: not laid on dates yet"}
    dist_id = r.get("distribution_id") or getattr(doc, "distribution_id", "")
    try:
        dist, label = _model_from_params(dist_id, r.get("params") or [], r.get("extras"))
    except StrategyError as exc:
        return None, {**brief, "reason": f"the model can't be evaluated: {exc}"}
    if limit:
        thr = r.get("threshold")
        mu = f" {r['measurement_unit']}" if r.get("measurement_unit") else ""
        label = f"time to the limit ({_num(thr, 4):g}{mu}), {label}" if thr is not None else f"time to the limit, {label}"
    unit = svc._norm_unit(r.get("unit") or (getattr(doc, "spec", None) or {}).get("unit")) or ""
    fitment = m.current_fitment(pos["id"])
    if fitment is None:
        return None, {**brief, "reason": "nothing fitted here"}
    # A supporting task's impact (support_whatif.py): dropped, stretched, or the plan past its reference.
    support_hr = None
    if supporting:
        from backend.maintenance import support_whatif

        try:
            mean = float(np.atleast_1d(dist.mean())[0])
        except Exception:  # noqa: BLE001 - no finite mean: no "approximate" judgement
            mean = None
        support_hr = support_whatif.life_ratio(m, supporting, pos["id"], mode_ids, whatif,
                                               lambda v, u: _in_life_unit(v, u, unit), mean)
        if support_hr is not None:
            extras = dict(r.get("extras") or {})
            extras["hr"] = float(extras.get("hr") or 1.0) * support_hr["mult"]
            try:
                dist, label = _model_from_params(dist_id, r.get("params") or [], extras)
            except StrategyError as exc:
                return None, {**brief, "reason": f"the model can't take the supporting task's impact: {exc}"}
    placeholder = not getattr(doc, "dataset_id", "")
    use_basis = None  # how a unit of use that isn't hours is laid on dates, in words
    assumes_24h = False
    lib_unit = _LIB_UNITS.get(unit)
    if unit in svc.CALENDAR_UNITS and lib_unit:
        usage = schedule.UsageForecast.calendar(start, end_excl)
        age = class_fc._calendar_age(m, pos["id"], fitment) / svc._DAYS_PER[unit]
        hours_text = "on the calendar (a life in calendar time)"
        age_text = f"{_num(age, 3):g} {unit} {svc.fitted_words(fitment)}"
        added = (carry["days"] / svc._DAYS_PER[unit]) if carry else 0.0
    elif unit == "hours":
        if hours_map is None:
            # No plan and no counter rate: it runs all the time, 24 h a day (running_clock; Derryn, 21 Nov 2026).
            hours_map = {"usage": schedule.DutyPlan(schedule.Continuous()).forecast(start, end_excl), "counter": None,
                         "readings": [],
                         "basis": {"kind": "continuous", "reading": None,
                                   "text": "Hours assuming it runs all the time (no duty set for this position)"}}
        use = class_fc._use_age(m, pos["id"], fitment, "hours")
        age = use.get("age")
        if age is None:
            # The age alone, read as a mission flown as today reads it (one reading today is the age;
            # a counter with no reading at fitting counts from 0 when the item went in new): the window's
            # hours come from hours_map, so no counter rate is needed for it (FLT-J04).
            alone = class_fc._use_age(m, pos["id"], fitment, "hours", age_only=True)
            if alone.get("age") is not None:
                use, age = alone, alone["age"]
        if age is None:
            counter_value = None
            readings = hours_map["readings"]
            if not readings:
                # No counter here: the one above it (a deck spindle's hours are its mower's).
                above = m._use_counter(pos["id"], "hours")
                readings = svc._readings(m.s, m.org, above, m.tz) if above else []
            if readings:
                fitted_at = svc._reading_at(readings, fitment["from"])
                counter_value = (float(readings[-1]["value"]) - fitted_at) if fitted_at is not None else None
            if counter_value is None:
                return None, {**brief, "reason": "its age in operating hours isn't known: record the hours counter "
                                                 "(a reading since the item was fitted)"}
            age = max(0.0, counter_value)
        usage, hours_text = hours_map["usage"], hours_map["basis"]["text"]
        # No duty and no hours counter: its hours ahead, and its age since fitted, are 24 h a day (#1010).
        assumes_24h = hours_map["basis"].get("kind") == "continuous" or use.get("basis") == "continuous"
        age_text = f"{age:,.0f} h {svc.fitted_words(fitment)}"
        lib_unit = "hours"
        added = float(carry["hours"]) if carry else 0.0
    else:
        from backend.services import running_clock

        if not (unit and running_clock.is_use(unit)):
            what = unit or "a unit not given"
            return None, {**brief, "reason": (f"this life is in {what}: no {what} counter here, and only lives in "
                                              "operating hours, use (km, landings) or calendar time are laid on dates")}
        # Use that isn't hours: laid on dates by the use a day its duty gives, else its counter's readings.
        mapped = _use_map(m, pos, unit, root, start, end_excl)
        if mapped is None:
            # Its counter in that unit (its own, one above it, or the asset's): said, as it gives the age.
            counter = m._use_counter(pos["id"], unit)
            if counter is None:
                return None, {**brief, "reason": running_clock.refusal(
                    unit, "days", running_clock.for_position(m, pos["id"])) or f"nothing gives its {unit} a day"}
            return None, {**brief, "reason": (f"this life is in {unit}: {_counter_at(m, pos, counter)} gives its age, but "
                                              f"not how fast it adds up. Set a duty in {unit} per day for this "
                                              "position, or record a second reading on another day")}
        now = _use_now(m, pos, fitment, unit, root)
        if now.get("age") is None:
            return None, {**brief, "reason": f"this life is in {unit}: {now['reason']}"}
        usage, hours_text, age, lib_unit = mapped["usage"], mapped["basis"]["text"], now["age"], mapped["unit"]
        use_basis = {"unit": unit, "text": hours_text}
        age_text = f"{age:,.6g} {unit}{now['note']} {svc.fitted_words(fitment)}"
        added = 0.0
        if carry:
            # From today to the window's start, on the same map.
            today = date.fromisoformat(m.today())
            ahead = _use_map(m, pos, unit, root, today, start)
            added = float(np.atleast_1d(ahead["usage"].model_time([_start_of(start)], unit=ahead["unit"]))[0])
    cost, cost_basis, consequence = _cost_per_failure(m, pos, mode_ids)
    end = end_excl - timedelta(days=1)
    effects = _task_effects(m, fetch, pos, mode_ids, unit, usage, hours_map, start, end)
    age_now = float(age)
    if carry:
        # A window that starts later: today's item aged to the window's start, given it hasn't failed by
        # then; a planned replacement due before the start renews it (age replacement counts from it).
        age = age_now + added
        if effects["every"] is not None:
            if effects["resets"]:
                age = age % effects["every"]
            elif effects["since_renewal"] is not None and effects["since_renewal"] < added:
                age = min(age, effects["since_renewal"])
        word = "h" if lib_unit == "hours" else unit if use_basis else lib_unit
        age_text += (f"; {_num(added, 6):,g} {word} more by the window's start on {_short(carry['start'])}, so "
                     f"{_num(age, 6):,g} {word} then, given it's still working (no failure before the start)")
    policy = {}
    if effects["every"] is not None:
        # A planned replacement's own cost is the task's, counted with the tasks: none here.
        # With no failure cost set, a nominal one (the library needs it; the costs are dropped after).
        part = NonRepairable(dist, unplanned_cost=cost if cost else 1.0, planned_cost=0.0)
        policy = ({"every": effects["every"], "resets": True} if effects["resets"] else
                  {"every": effects["every"], "resets": False, "since_renewal": effects["since_renewal"]})
    else:
        # With no failure cost set, a nominal one, so the count still comes with its distribution and
        # range (the costs are dropped after, _NoCost): a gap in the cost never loses the failures' range.
        part = NonRepairable(dist, unplanned_cost=cost if cost is not None else 1.0)
    try:
        if windows is not None:
            ends = windows(lib_unit, usage)
            if isinstance(ends, str):
                return None, {**brief, "reason": ends}
            fc = by_windows(part, ends, float(age), policy)
        else:
            fc = None if each_range or policy else _whole_range(part, dist, usage, period, float(age), lib_unit)
            if fc is None:
                fc = schedule.failures_by_period(part, usage, period, age=float(age), unit=lib_unit, **policy)
    except (ValueError, TypeError, NotImplementedError) as exc:
        return None, {**brief, "reason": f"couldn't be forecast: {exc}"}
    if cost is None:
        fc = _NoCost(fc)
    if effects["miss"] < 1.0:
        fc = _Credited(fc, effects["miss"])
    joint = None
    if effects["resets"] and effects.get("renew_task") is not None and windows is None:
        # Age replacement: the planned replacements are a chance too. Their joint distribution with the
        # failures over the horizon (worked_part.py) gives the task's line and the totals' range.
        from backend.services import worked_part

        try:
            span = float(np.atleast_1d(usage.model_time([datetime.combine(end_excl, datetime.min.time())],
                                                         unit=lib_unit))[0])
            joint = worked_part.forecast(dist, [(float(age), 1)], [max(span, 1e-9)], effects["every"], True)["total"]
        except (ValueError, TypeError, NotImplementedError):
            joint = None
    try:
        mean_life = float(np.atleast_1d(dist.mean())[0])
    except Exception:  # noqa: BLE001 - a life with no finite mean says nothing here
        mean_life = None
    quality = "typed in, not fitted from data" if placeholder else "fitted from data"
    if link.get("class_model"):
        quality += f"; the class model of {link['class_model']['position_class']}, not attached to this position"
    # A model edited since it was saved says so (its version, when, what it was): never silently new numbers.
    from backend.maintenance.position_models import edited_words

    edited = edited_words(getattr(doc, "spec", None) or {}) if doc is not None else None
    total = fc.total
    tasks_words = "; ".join(f"{c['task']['name']}: {c['effect']}" for c in effects["credited"])
    row = {
        **brief, "position": {"id": pos["id"], "name": pos.get("name", "")},
        "distribution": label, "unit": unit, "age": _num(age), "placeholder": placeholder,
        "assumes_24h": assumes_24h,
        "age_today": _num(age_now) if carry else None,
        "fitted_date_unknown": fitment.get("from_precision") == svc.UNKNOWN,
        "cost_per_failure": cost, "cost_basis": cost_basis,
        "failure_cost_each": consequence["failure_cost"], "downtime_hours_each": consequence["downtime_hours"],
        "downtime_rate": consequence["downtime_rate"], "response": consequence.get("response"),
        "response_mode": (consequence.get("mode") or {}).get("id"),
        "expected_downtime_hours": _num(total["expected_failures"] * consequence["downtime_hours"])
        if consequence["downtime_hours"] else None,
        "expected_failures": _num(total["expected_failures"]),
        "probability": _num(total["probability"], 3) if total.get("probability") is not None else None,
        "failures_range": [total.get("failures_low"), total.get("failures_high")],
        "expected_cost": _money(total.get("expected_cost")),
        "cost_range": [_money(total.get("cost_low")), _money(total.get("cost_high"))],
        "model_edited": edited,
        **({"use_basis": use_basis} if use_basis else {}),
        "rests_on": f"{label} life ({quality}{'; ' + edited['text'].lower() if edited else ''}), {age_text}; "
                    f"{hours_text[0].lower() + hours_text[1:]}"
                    + (f"; each failure costs {cost_basis}" if cost is not None else f"; {cost_basis}")
                    + (f"; with the maintenance: {tasks_words}" if tasks_words else "; run to failure")
                    + "".join(f"; not counted: {x['task']['name']} ({x['reason']})" for x in effects["not_credited"]),
        "tasks_counted": effects["credited"], "tasks_not_counted": effects["not_credited"],
        "found_share": _num(1.0 - effects["miss"], 6) if effects["miss"] < 1.0 else None,
        "mean_life": _num(mean_life) if mean_life and np.isfinite(mean_life) else None,
        "support_hr": support_hr,
        "replacing_task": ({"id": effects["renew_task"]["id"], "resets": effects["resets"]}
                           if effects.get("renew_task") is not None else None),
        "method": fc.method, "notes": _own_hours_note(fc.notes, hours_text) + (
            ["The checks' share of warnings missed is applied to the expected failures and cost; no range is "
             "given for them yet."] if effects["miss"] < 1.0 else []),
    }
    return {"row": row, "fc": fc, "joint": joint}, None


def _own_hours_note(notes, hours_text: str) -> list[str]:
    """The forecast's notes with RePyability's "Operating time comes from the duty plan (about
    9.52555 h a day)" said as the app knows it: the hours' own basis (a duty, the hour-meter
    readings' rate, or all the time), since the readings' rate reaches the package as a plan. The same
    for a life in km."""
    out = []
    for n in notes or []:
        if hours_text and str(n).startswith("Operating time comes from the duty plan"):
            n = f"Operating time: {hours_text[0].lower() + hours_text[1:]}; the part's age is at the forecast's start."
        elif hours_text and str(n).startswith("The life is counted in"):
            n = f"The life is counted in {hours_text}; the part's age is at the forecast's start."
        out.append(n)
    return out


def _count_at(counts, probabilities, q: float) -> float:
    """The smallest count whose chance of that many or fewer reaches ``q`` (a percentile of a count)."""
    cum = np.cumsum(np.asarray(probabilities, dtype=float))
    at = int(np.searchsorted(cum, q / 100.0 - 1e-12))
    return float(counts[min(at, len(counts) - 1)])


class _Windows:
    """A life forecast over windows in operating time (not calendar periods), the shape the rows
    read from ``failures_by_period``."""

    def __init__(self, **kw):
        self.__dict__.update(kw)


def _whole_range(part, dist, usage, period: str, age: float, unit: str) -> _Windows | None:
    """``schedule.failures_by_period`` run to failure without each period's own range: the expected failures
    by period from RePyability's exact count, and the whole horizon's distribution of failures and cost from
    ``NonRepairable.cost_distribution``. The same figures (the count's to 9 decimals) for a third of the work:
    a fleet's hundreds of lives are added up, and only the total has a range. None when it can't be had so."""
    from repyability import NonRepairable

    from backend.maintenance import schedule

    found = schedule.failures_by_period(NonRepairable(dist), usage, period, age=age, unit=unit)
    span = float(found.model_ends[-1]) if len(found.model_ends) else 0.0
    if span <= 0.0:
        return None
    try:
        whole = part.cost_distribution(span, age=age, levels=(5.0, 95.0))
    except (ValueError, NotImplementedError):
        return None
    chances = [float(p) for p in whole.failure_probabilities]
    counts = np.arange(len(chances))
    return _Windows(
        method="numerical", notes=[*(n for n in found.notes if not str(n).startswith("No cost or ranges")),
                                   f"Ranges are {found.range}."],
        expected_failures=np.asarray(found.expected_failures, dtype=float),
        expected_cost=np.asarray(found.expected_failures, dtype=float) * float(part.cu),
        failures_low=None, failures_high=None, cost_low=None, cost_high=None,
        total={"expected_failures": float(whole.expected_failures), "expected_cost": float(whole.mean),
               "cost_low": float(whole.percentiles[0]), "cost_high": float(whole.percentiles[1]),
               "failures_low": _count_at(counts, chances, 5.0), "failures_high": _count_at(counts, chances, 95.0),
               "failure_probabilities": chances, "probability": found.total["probability"]})


def by_windows(part, ends, age: float, policy: dict) -> _Windows:
    """A part's expected failures, cost and their 90% range (the 5th to 95th percentile) in each of
    a run of windows from now, ``ends`` in the life's unit: RePyability's
    ``NonRepairable.cost_by_window`` (or, run to failure with no cost, its exact ``failures``).
    What ``schedule.failures_by_period`` does for calendar periods, for windows of running hours."""
    ends = np.maximum.accumulate(np.asarray(ends, dtype=float))
    n = len(ends)
    has_cost = getattr(part, "cu", None) is not None
    found = None
    try:
        found = part.cost_by_window(ends, policy.get("every"), resets=policy.get("resets"), age=age,
                                    since_renewal=policy.get("since_renewal"), levels=(5.0, 95.0))
    except (ValueError, NotImplementedError):
        if policy.get("every") is not None:
            raise
    if found is not None:
        ws = list(found.windows)
        expected = np.array([float(w.expected_failures) for w in ws])
        cost = np.array([float(w.mean) for w in ws])
        low = np.array([float(w.percentiles[0]) for w in ws])
        high = np.array([float(w.percentiles[1]) for w in ws])
        f_low = np.array([_count_at(np.arange(len(w.failure_probabilities)), w.failure_probabilities, 5.0) for w in ws])
        f_high = np.array([_count_at(np.arange(len(w.failure_probabilities)), w.failure_probabilities, 95.0) for w in ws])
        whole = found.total
        probs = [float(p) for p in whole.failure_probabilities]
        counts = np.arange(len(probs))
        total = {"expected_failures": float(whole.expected_failures), "expected_cost": float(whole.mean),
                 "cost_low": float(whole.percentiles[0]), "cost_high": float(whole.percentiles[1]),
                 "failures_low": _count_at(counts, probs, 5.0), "failures_high": _count_at(counts, probs, 95.0),
                 "failure_probabilities": probs, "probability": 1.0 - probs[0] if probs else 0.0}
        return _Windows(method="numerical", notes=(), expected_failures=expected,
                        expected_cost=cost if has_cost else None, cost_low=low if has_cost else None,
                        cost_high=high if has_cost else None, failures_low=f_low, failures_high=f_high, total=total)
    got = part.failures(ends, age=age)
    cumulative = np.asarray(got.expected_failures, dtype=float)
    expected = np.diff(cumulative, prepend=0.0)
    total = {"expected_failures": float(cumulative[-1]) if n else 0.0,
             "expected_cost": float(cumulative[-1] * part.cu) if has_cost and n else None,
             "probability": float(np.asarray(got.probability, dtype=float)[-1]) if n else 0.0}
    return _Windows(method="exact", notes=("No ranges: the part has no cost the windows can be worked out with.",),
                    expected_failures=expected, expected_cost=expected * part.cu if has_cost else None,
                    cost_low=None, cost_high=None, failures_low=None, failures_high=None, total=total)


class _NoCost:
    """A forecast run with a policy at no failure cost (the library needs one): its costs dropped."""

    def __init__(self, fc):
        self.method, self.notes = fc.method, fc.notes
        self.expected_failures = fc.expected_failures
        self.expected_cost = None
        self.failures_low, self.failures_high = fc.failures_low, fc.failures_high
        self.cost_low = self.cost_high = None
        self.total = {k: v for k, v in fc.total.items() if k not in ("expected_cost", "cost_low", "cost_high")}


def _none_of(fc) -> float | None:
    """One life's chance of no failure over the horizon: RePyability's chance of none (1 − the
    chance of one or more); with checks counted (``_Credited``), the chance that every failure
    there would have been is found in time, Σ P(k failures) × miss^k, from the count's
    distribution. None when neither is known."""
    if isinstance(fc, _Credited):
        probs = fc.base.total.get("failure_probabilities")
        if not probs:
            return None
        return float(sum(float(p) * fc.miss ** k for k, p in enumerate(probs)))
    p = fc.total.get("probability")
    return None if p is None else 1.0 - float(p)


def _no_failure(model_rows: list[dict], start: date, end: date) -> dict | None:
    """The chance of no failure at all across every life forecast here over the horizon: the
    product of each life's chance of none, assuming the lives fail independently (said). None
    with no lives; {probability: None, text} when one life's chance isn't known."""
    if not model_rows:
        return None
    n = len(model_rows)
    span = f"from {_short(start)} to {_short(end)}"
    chances = [_none_of(r["fc"]) for r in model_rows]
    if any(c is None for c in chances):
        return {"probability": None, "lives": n, "independent": n > 1,
                "text": "The chance of no failure at all isn't given: a life here has no chance of none worked out "
                        "(a check with no distribution of its finds)."}
    p = float(np.prod(chances))
    names = sorted({r["row"]["position"]["name"] for r in model_rows})
    where = names[0] if len(names) == 1 else f"{len(names)} positions"
    words = (f"{_pct(p)} chance of no failure at all {span}" + (f" across the {n} lives here ({where})" if n > 1 else "")
             + (", assuming they fail independently (each life's chance of none, multiplied)" if n > 1 else ""))
    # "percent": the one rounding of this chance, for every place that shows it (the sentence and the tile).
    return {"probability": _num(p, 4), "percent": _pct(p), "lives": n, "positions": len(names), "independent": n > 1,
            "text": words[0].upper() + words[1:] + "."}


def _pct(p: float) -> str:
    """A chance as a percentage to 3 figures ("90.5%", "3.23%"); a very small one "under 0.1%"."""
    if p < 0.001:
        return "under 0.1%"
    if p > 0.999 and p < 1.0:
        return "over 99.9%"
    return f"{float(f'{p * 100:.3g}'):g}%"


def _sum_range(rows: list[dict]) -> tuple[float, float, float, float]:
    """P5 and P95 of the total failures and their cost over positions, assuming the
    positions fail independently: each position's count of failures drawn from its own
    distribution (``failure_probabilities``), at its cost."""
    rng = np.random.default_rng(20261114)
    failures, cost = np.zeros(SAMPLES), np.zeros(SAMPLES)
    for r in rows:
        probs = np.asarray(r["fc"].total.get("failure_probabilities") or [], dtype=float)
        if probs.size == 0:
            continue
        probs = np.clip(probs, 0, None)
        probs = probs / probs.sum()
        draws = rng.choice(probs.size, size=SAMPLES, p=probs)
        failures += draws
        cost += draws * (r["row"]["cost_per_failure"] or 0.0)
    return (float(np.quantile(failures, 0.05, method="inverted_cdf")),
            float(np.quantile(failures, 0.95, method="inverted_cdf")),
            float(np.quantile(cost, 0.05, method="inverted_cdf")), float(np.quantile(cost, 0.95, method="inverted_cdf")))
