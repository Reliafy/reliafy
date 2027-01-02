"""Persistence for saved strategy analyses.

A saved analysis is the pair (inputs, results) for one of the strategy
calculators — optimal replacement, two-model comparison, failure-finding
interval, demonstration test plan or sequential test plan. Results are ALWAYS recomputed server-side from the inputs at save
time (never taken from the client): saved analyses serve as evidence for RCM
decisions, so their integrity matters.

Owner-scoping and shared-sample semantics mirror the other stores
(:mod:`backend.services.models`, :mod:`backend.services.degradation`).
"""

from __future__ import annotations

import uuid

from backend.services import access
from backend.db import from_doc, to_doc
from backend.schema import StrategyAnalysis
from backend.services import strategy as strategy_service
from backend.services.decisions.strategy.common import fmt_needed
from backend.services.strategy import StrategyError
from backend.units import unit_in_text, with_unit
from backend.services.access import list_query as _list_query
from backend.clock import utc_now as _now

KINDS = ("optimal_replacement", "compare_two", "failure_finding", "demonstration_test",
         "on_condition_interval", "failure_finding_interval", "calendar_replacement", "overhaul_replace",
         "sequential_test", "comparison_test", "release_time")

# The best release time's inputs (a software growth model's Plan ahead), as saved with the model's name and unit.
RELEASE_INPUTS = ("test_cost", "fix_cost", "field_cost", "life", "reliability", "mission", "data_end", "per_week")

# The shutdown-calendar calculator's inputs (the endpoint body shape), as saved.
CALENDAR_INPUTS = (
    "unit", "today", "opportunities", "failure_cost", "anytime_cost", "max_age", "method", "horizon_months",
    "extras", "hours_per_day", "clock",
)

# The RCM interval calculators' inputs (backend/services/rcm_intervals.py), as saved.
ON_CONDITION_INPUTS = (
    "pf_interval", "pf_unit", "onset_rate", "inspection_cost", "found_cost", "failure_cost",
    "detection_probability", "unit", "current_interval", "current_unit", "act_time", "hours_per_day", "clock",
)
FAILURE_FINDING_INPUTS = (
    "failure_rate", "distribution_id", "params", "model_unit", "extras", "target_unavailability", "test_cost",
    "repair_cost", "demand_rate", "consequence_cost", "unit", "current_interval", "current_unit", "hours_per_day",
    "clock",
)

# The demonstration-test calculator's inputs (the endpoint body shape).
DEMO_INPUTS = (
    "method", "reliability", "confidence", "mission_time", "failures", "test_multiple",
    "shape", "units", "mtbf", "design_reliability", "design_mtbf", "unit", "producer_risk",
    "b_life", "shape_interval", "shape_model", "failure_terminated", "finished", "test_time",
)

# The sequential test's inputs (the Test planning endpoint body shape): the
# agreed rule, and optionally the failures and test so far.
SEQUENTIAL_INPUTS = (
    "method", "mtbf", "good_mtbf", "reliability", "good_reliability", "confidence", "producer_risk", "unit",
    "failures_seen", "time_seen", "units_seen",
)

# The comparison planner's inputs (Test planning › Comparison, the endpoint body shape): saved so the
# agreed plan and its stopping boundaries are on record before the first look.
COMPARISON_INPUTS = (
    "kind", "solve_for", "hazard_ratio", "event_probability", "units_per_group", "allocation_ratio", "power",
    "confidence", "one_sided", "failures_before", "exposure_before", "exposure_after", "rate_ratio", "unit",
    "looks", "boundary", "futility",
)


class AnalysisNotFound(KeyError):
    """Raised when a saved analysis id is unknown / not visible."""


def compute(kind: str, inputs: dict, live=None, others=None) -> dict:
    """Run the calculator for ``kind`` on ``inputs`` (the endpoint body shape,
    including a fitted model's ``extras`` — offset, LFP fraction, zero
    inflation — so a saved analysis matches what the calculator showed).
    ``live``: the fitted repairable model a release time or a replacement interval is
    worked out on (its range needs the fit, not only the parameters), read by the caller, and
    ``others`` the growth models fitted beside it, for their own answers."""
    if kind == "release_time":
        from backend import recurrent_software
        from backend.fitting import FitError

        if live is None:
            raise StrategyError("A release time is worked out on a saved software growth model: open the model and "
                                "save it from Plan ahead.")
        try:
            plan = recurrent_software.release_plan(live, **{k: inputs.get(k) for k in RELEASE_INPUTS}, others=others)
        except FitError as exc:
            raise StrategyError(str(exc)) from exc
        return {**plan, "unit": inputs.get("unit") or ""}
    if kind in ("optimal_replacement", "failure_finding") and inputs.get("clock"):
        # Run from a position: its answer on the calendar too, at the position's duty (running_clock).
        from backend.services import running_clock

        plain = compute(kind, {k: v for k, v in inputs.items() if k not in ("clock", "hours_per_day")})
        key = "optimal_time" if kind == "optimal_replacement" else "interval"
        return running_clock.with_calendar(plain, key, inputs.get("unit"), inputs["clock"])
    if kind == "optimal_replacement":
        return strategy_service.optimal_replacement(
            inputs.get("distribution_id"),
            inputs.get("params") or [],
            inputs.get("planned_cost"),
            inputs.get("unplanned_cost"),
            unit=inputs.get("unit"),
            extras=inputs.get("extras"),
            use_per_year=inputs.get("use_per_year"),
            units=inputs.get("units"),
            covariance=inputs.get("covariance"),
            current_interval=inputs.get("current_interval"),
        )
    if kind == "compare_two":
        return strategy_service.compare_two(
            inputs.get("a") or {}, inputs.get("b") or {}, unit=inputs.get("unit")
        )
    if kind == "failure_finding":
        return strategy_service.failure_finding(
            inputs.get("distribution_id"),
            inputs.get("params") or [],
            inputs.get("target_availability"),
            unit=inputs.get("unit"),
            extras=inputs.get("extras"),
            test_duration=inputs.get("test_duration"),
            test_cost=inputs.get("test_cost"),
            renewed_at_test=inputs.get("renewed_at_test", True),
            covariance=inputs.get("covariance"),
        )
    if kind == "on_condition_interval":
        from backend.services import rcm_intervals

        return rcm_intervals.on_condition_interval(**{k: inputs.get(k) for k in ON_CONDITION_INPUTS if k in inputs})
    if kind == "failure_finding_interval":
        from backend.services import rcm_intervals

        return rcm_intervals.failure_finding_interval(
            **{k: inputs.get(k) for k in FAILURE_FINDING_INPUTS if k in inputs})
    if kind == "calendar_replacement":
        from backend.services import strategy_calendar

        if str(inputs.get("method") or "dp").strip().lower() == "sampling":
            raise StrategyError("A saved shutdown-calendar answer is the exact one: run it with an exact method "
                                "(the sampled one can't be recomputed the same way), then save.")
        if not inputs.get("today"):
            raise StrategyError("A saved shutdown-calendar answer needs its date (today), so the plan's dates "
                                "stay as they were.")
        return strategy_calendar.calendar_replacement(
            inputs.get("distribution_id"), inputs.get("params") or [],
            **{k: inputs.get(k) for k in CALENDAR_INPUTS if k in inputs})
    if kind == "overhaul_replace":
        from backend.fitting import FitError
        from backend.services import overhaul_replace

        try:
            return overhaul_replace.from_inputs(inputs, fit=live, data_end=inputs.get("data_end"),
                                                one_system=inputs.get("one_system"))
        except FitError as exc:
            raise StrategyError(str(exc)) from exc
    if kind == "demonstration_test":
        return strategy_service.demonstration_test(
            **{k: inputs[k] for k in DEMO_INPUTS if k in inputs}
        )
    if kind == "sequential_test":
        from backend.services import test_planning

        return test_planning.sequential_test(**{k: inputs[k] for k in SEQUENTIAL_INPUTS if k in inputs})
    if kind == "comparison_test":
        from backend.services import test_planning

        return test_planning.comparison(**{k: inputs[k] for k in COMPARISON_INPUTS if k in inputs})
    raise StrategyError(f"Unknown analysis kind '{kind}'.")


def save_analysis(db, name: str, kind: str, inputs: dict, owner_id: str, live=None,
                  others=None) -> StrategyAnalysis:
    doc = new_analysis(name, kind, inputs, owner_id, live, others)
    insert_analysis(db, doc)
    return doc


def insert_analysis(db, doc: StrategyAnalysis) -> None:
    db.strategy_analyses.insert_one(to_doc(doc))


def new_analysis(name: str, kind: str, inputs: dict, owner_id: str, live=None, others=None) -> StrategyAnalysis:
    """An analysis worked out and given its id, to be saved later (insert_analysis)."""
    if not (name or "").strip():
        raise StrategyError("The analysis needs a name.")
    if kind not in KINDS:
        raise StrategyError(f"kind must be one of: {', '.join(KINDS)}.")
    results = compute(kind, inputs or {}, live, others)
    return StrategyAnalysis(
        id=uuid.uuid4().hex,
        name=name.strip(),
        owner_id=owner_id,
        kind=kind,
        inputs=inputs or {},
        results=results,
    )


def list_analyses(db, owner_id: str | list[str], hidden=frozenset(), shared=frozenset()) -> list[StrategyAnalysis]:
    return [
        from_doc(StrategyAnalysis, d)
        for d in db.strategy_analyses.find(
            _list_query(owner_id, shared)
        ).sort("created_at", -1)
        if d["_id"] not in hidden
    ]


def get_analysis(db, analysis_id: str, owner_id: str | list[str] | None = None) -> StrategyAnalysis | None:
    query = {"_id": analysis_id}
    if owner_id is not None:
        query["owner_id"] = {"$in": access.owner_in(owner_id)}
    return from_doc(StrategyAnalysis, db.strategy_analyses.find_one(query))


def rename_analysis(db, analysis_id: str, name: str, owner_id: str) -> StrategyAnalysis:
    doc = get_analysis(db, analysis_id, owner_id)
    if doc is None or doc.owner_id != owner_id:
        raise AnalysisNotFound(analysis_id)  # unknown, not owned, or sample
    doc.name = name
    doc.updated_at = _now()
    db.strategy_analyses.update_one(
        {"_id": analysis_id, "owner_id": owner_id},
        {"$set": {"name": name, "updated_at": doc.updated_at}},
    )
    return doc


def delete_analysis(db, analysis_id: str, owner_id: str) -> None:
    result = db.strategy_analyses.delete_one({"_id": analysis_id, "owner_id": owner_id})
    if result.deleted_count == 0:
        raise AnalysisNotFound(analysis_id)


def headline(doc: StrategyAnalysis) -> str:
    """One line for list rows: the key figure as a label and its value ("Optimal replacement
    age: 580 hours"), or a factual state ("Lowest-cost plan: Run to failure"). Never advice."""
    r = doc.results or {}
    if doc.kind == "optimal_replacement":
        if r.get("beneficial"):
            unit = f" {unit_in_text(r['unit'])}" if r.get("unit") else ""
            t = r.get("optimal_time")
            return f"Optimal replacement age: {strategy_service.fmt_about(t)}{unit}" if t is not None else "Optimal replacement age"
        return "Lowest-cost plan: Run to failure"
    if doc.kind == "compare_two":
        return strategy_service.compare_headline(r) or "Comparison"
    if doc.kind == "failure_finding":
        unit = f" {unit_in_text(r['unit'])}" if r.get("unit") else ""
        i = r.get("interval")
        return f"Check interval: {strategy_service.fmt_about(i)}{unit}" if i is not None else "Failure finding"
    if doc.kind == "demonstration_test":
        return demonstration_headline(r)
    if doc.kind == "sequential_test":
        return sequential_headline(r)
    if doc.kind == "comparison_test":
        return comparison_headline(r)
    if doc.kind == "calendar_replacement":
        text = str(r.get("recommendation") or "Shutdown calendar")
        return text.split(". ")[0].rstrip(".") + "."
    if doc.kind == "overhaul_replace":
        from backend.services import overhaul_replace

        return overhaul_replace.headline(r)
    if doc.kind == "release_time":
        unit = f" {unit_in_text(r['unit'])}" if r.get("unit") else ""
        if r.get("reached"):
            return f"Least-cost release time: before the {strategy_service.fmt_about(r['data_end'])}{unit} tested"
        return f"Release time: {strategy_service.fmt_about(r['time'])}{unit}" if r.get("time") is not None else "Release time"
    if doc.kind in ("on_condition_interval", "failure_finding_interval"):
        rec = r.get("recommended")
        what = "Check interval" if doc.kind == "on_condition_interval" else "Test interval"
        if not rec:
            return f"{what}: none found"
        return f"{what}: {strategy_service.fmt_num(rec['value'])} {unit_in_text(rec['unit'])}"
    return doc.kind


def comparison_headline(r: dict) -> str:
    """The plan in a few words: 'Comparison: at most 230 failures, 144 / 144 units, 4 looks' (a
    side-by-side plan), or the operating time after a change for a before-and-after one."""
    fmt = strategy_service.fmt_num
    gs = r.get("group_sequential") or {}
    if gs.get("max_events") is not None:
        units = (f", {fmt(r['units_new'])} / {fmt(r['units_old'])} units"
                 if r.get("units_new") is not None and r.get("units_old") is not None else "")
        looks = f", {gs['looks']} looks" if gs.get("looks") else ""
        return f"Comparison: at most {fmt(gs['max_events'])} failures{units}{looks}"
    if r.get("kind") == "logrank":
        if r.get("solve_for") == "power" and r.get("power") is not None:
            return f"Comparison: power {fmt(100 * float(r['power']))}%"
        if r.get("events") is not None:
            return f"Comparison: {fmt(r['events'])} failures, {fmt(r['units_new'])} / {fmt(r['units_old'])} units"
    if r.get("exposure_after") is not None:
        unit = unit_in_text(r["unit"]) if r.get("unit") else ""
        return f"Comparison: operating time after {with_unit(fmt(r['exposure_after']), unit)}"
    return "Comparison"


def sequential_headline(r: dict) -> str:
    """The rule's verdict so far when it has one ("Accept"), else its limits:
    'Sequential test: at most 1,397,885 hours or 17 failures'."""
    fmt = strategy_service.fmt_num
    d = r.get("decision") or {}
    verdict = {"accept": "Accept", "reject": "Reject", "continue": "Keep testing"}.get(d.get("verdict"))
    if r.get("method") == "mtbf":
        unit = unit_in_text(r["unit"]) if r.get("unit") else ""
        limit = with_unit(fmt(r["max_time"]), unit) if r.get("max_time") is not None else None
    else:
        limit = f"{fmt(r['max_units'])} units" if r.get("max_units") is not None else None
    most = r.get("max_failures")
    limits = " or ".join(x for x in (limit, f"{most} failures" if most is not None else None) if x)
    rule = f"Sequential test: at most {limits}" if limits else "Sequential test"
    return f"{verdict} so far · {rule}" if verdict else rule


def demonstration_headline(r: dict) -> str:
    """'59 units × 1,000 hours, 0 failures' — the plan in a few words; a finished test's result."""
    fmt = strategy_service.fmt_num
    if r.get("finished"):
        return str(r.get("summary") or "Finished test").split(": shows ")[-1].split(". ")[0].rstrip(".")
    unit = unit_in_text(r["unit"]) if r.get("unit") else ""
    failures = r.get("failures") or 0
    allowed = (
        f"≤{failures} failure{'s' if failures != 1 else ''}"
        if failures
        else "0 failures"
    )
    if r.get("method") == "mtbf":
        total = r.get("total_test_time")
        return (
            f"{with_unit(fmt_needed(total), unit)} total test time, {allowed}"
            if total is not None
            else "MTBF test"
        )
    n = r.get("units")
    if n is None:
        return "Demonstration test"
    per_unit = r.get("test_time_per_unit")
    k = r.get("test_multiple") or 1
    length = (
        with_unit(fmt_needed(per_unit), unit)
        if per_unit is not None
        else f"{fmt(k)} mission{'s' if k != 1 else ''}"
    )
    return f"{n:,} units × {length}, {allowed}"


def _param_map(params) -> dict:
    """{name: value} of a parameter list ({name, value} or bare numbers in order)."""
    out = {}
    for i, p in enumerate(params or []):
        if isinstance(p, dict):
            name, value = str(p.get("name") or i), p.get("value")
        else:
            name, value = str(i), p
        try:
            out[name] = float(value)
        except (TypeError, ValueError):
            continue
    return out


def model_change(db, doc: StrategyAnalysis, owners) -> dict | None:
    """Whether the saved model an analysis was worked out on (``inputs.model_id``) has changed
    since it was saved (NEW-J16): ``{"since"`` (when it was saved), ``"was"`` ({distribution_id,
    params} it used), ``"now"`` (the model's summary, as ``fleet.model_stamp`` gives it)}``, else
    None (no linked model, the model gone, or the same numbers)."""
    from backend.services import models as models_service

    inputs = doc.inputs or {}
    model_id = inputs.get("model_id")
    if not isinstance(model_id, str) or not model_id or not inputs.get("params"):
        return None
    model = models_service.get_model(db, model_id, owners)
    if model is None:
        return None
    results = model.results or {}
    was, now = _param_map(inputs.get("params")), _param_map(results.get("params"))
    same_dist = not inputs.get("distribution_id") or inputs.get("distribution_id") == results.get("distribution_id")
    if not now or (same_dist and set(was) == set(now)
                   and all(abs(was[k] - now[k]) <= 1e-9 * max(1.0, abs(now[k])) for k in now)):
        return None
    return {
        "since": doc.created_at.isoformat(),
        "was": {"distribution_id": inputs.get("distribution_id"), "unit": inputs.get("model_unit") or "",
                "params": [{"name": k, "value": v} for k, v in was.items()]},
        "now": {"name": model.name, "distribution": results.get("distribution"),
                "distribution_id": results.get("distribution_id"), "unit": results.get("unit") or "",
                "params": [{"name": k, "value": v} for k, v in now.items()]},
    }
