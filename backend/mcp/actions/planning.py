"""Test planning: demonstration, sequential, life, accelerated and comparison tests.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
import inspect
from typing import Annotated, Any, Literal, Optional

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend import alt as alt_fit
from backend.services import alt as alt_service
from backend.services import models as models_service
from backend.services import strategy_store
from backend.services import rbd_export

from backend.mcp.context import _db

from backend.mcp.actions._shared import Param
from backend.mcp.actions.strategy import _UNIT, _weibull_beta_ci
from backend.mcp import auth as _auth


def _lean_demonstration(out: dict) -> dict:
    """The demonstration plan without the app's plotting fields: the trade-off
    table as {row label: values by allowed failures}."""
    keep = ("method", "solve_for", "summary", "b_life", "units", "test_time_per_unit", "total_test_time",
            "test_multiple", "failures", "unit", "shape", "shape_model", "shape_sensitivity", "consumer_risk",
            "pass_probability", "producer_risk", "producer_risk_target", "design_reliability", "design_mtbf",
            "assumptions")
    if out.get("finished"):  # a test already run: all of what it shows but the chart's points
        return {k: v for k, v in out.items() if v is not None and k != "levels"}
    lean = {k: out[k] for k in keep if out.get(k) is not None}
    t = out.get("tradeoff") or {}
    lean["tradeoff"] = {
        "cells": t.get("value_label"),
        "columns": f"allowed failures {', '.join(str(f) for f in t.get('failures', []))}",
        "rows": {row["label"]: [None if v is None else (v if isinstance(v, int) else float(f"{v:.4g}"))
                                for v in row["values"]] for row in t.get("rows", [])},
    }
    return lean


def plan_demonstration_test(
    ctx: Context,
    reliability: Annotated[Optional[float], Field(gt=0, lt=1, description="Reliability to demonstrate over one "
                                                                         "mission, e.g. 0.95. Needed unless "
                                                                         "method='mtbf'.")] = None,
    confidence: Annotated[float, Field(gt=0, lt=1, description="Confidence level, e.g. 0.9 (default) or 0.95.")] = 0.90,
    mission_time: Annotated[Optional[float], Field(gt=0, description="The mission (time, cycles) the "
                                                                     "reliability is over, e.g. 1000. Optional: "
                                                                     "without it the plan is in missions.")] = None,
    failures: Annotated[int, Field(ge=0, le=100, description="Failures the test may allow and still pass "
                                                             "(0 = success run).")] = 0,
    test_multiple: Annotated[float, Field(gt=0, le=100, description="Test each unit for this many missions "
                                                                     "(needs shape when not 1): test longer, "
                                                                     "fewer units.")] = 1.0,
    shape: Annotated[Optional[float], Field(gt=0, le=20, description="Weibull shape (beta) of the lifetime, "
                                                                     "assumed known — needed for test_multiple "
                                                                     "!= 1 or units.")] = None,
    units: Annotated[Optional[int], Field(ge=1, description="Units available: solve for the test time per unit "
                                                            "instead of the unit count (needs shape).")] = None,
    method: Annotated[Literal["attribute", "mtbf"], Field(description="'attribute' (binomial pass/fail, the "
                                                                      "default) or 'mtbf' (constant failure "
                                                                      "rate, total test time, chi-squared).")]
    = "attribute",
    mtbf: Annotated[Optional[float], Field(gt=0, description="MTBF to demonstrate (method='mtbf').")] = None,
    design_reliability: Annotated[Optional[float], Field(gt=0, lt=1, description="Optional: a good design's "
                                                                                 "true reliability, to report "
                                                                                 "its chance of passing (needed "
                                                                                 "with producer_risk).")] = None,
    unit: _UNIT = None,
    design_mtbf: Annotated[Optional[float], Field(gt=0, description="method='mtbf': a good design's true MTBF "
                                                                    "(needed with producer_risk).")] = None,
    producer_risk: Annotated[Optional[float], Field(gt=0, lt=1, description=(
        "Optional, e.g. 0.2: the most chance of FAILING the good design (design_reliability / design_mtbf). "
        "Plans the smallest test keeping BOTH risks (consumer's <= 1 - confidence, producer's <= this) and "
        "chooses the failures allowed itself (failures is ignored)."))] = None,
    b_life: Annotated[Optional[float], Field(gt=0, lt=100, description=(
        "Optional: a B-life requirement instead of `reliability` — the percent failed, e.g. 10 for "
        "'B10 >= mission_time' (= reliability 0.9 over mission_time, which is then required)."))] = None,
    shape_model_id: Annotated[Optional[str], Field(description=(
        "Optional: a saved Weibull model (list kind models, or an accelerated life one) to take the shape β from, "
        "instead of `shape`. The "
        "plan then reports shape_sensitivity across β's 90% interval, with a warning when β is too poorly "
        "known for the plan."))] = None,
    shape_bound: Annotated[Literal["estimate", "lower"], Field(description=(
        "With shape_model_id: plan with β's estimate, or its 90% interval's lower end (conservative when each unit "
        "runs longer than the mission)."))] = "estimate",
    finished: Annotated[bool, Field(description=(
        "Read a test that is OVER instead of planning one: failures = failures seen, units = units tested (or "
        "test_time for method='mtbf'). Gives the reliability or MTBF shown at the confidence, the best estimate "
        "and, with the target, the confidence in it."))] = False,
    test_time: Annotated[Optional[float], Field(gt=0, description=(
        "With finished and method='mtbf': the total test time, every unit's added up."))] = None,
) -> dict[str, Any]:
    """Plan a reliability demonstration test: units, test time per unit and failures
    allowed to show reliability R over a mission at confidence C (success run / binomial; with a known Weibull
    shape, test longer with fewer units; or an MTBF test). producer_risk with a good design keeps both risks.
    b_life takes a B-life requirement; shape_model_id takes β from a saved Weibull and warns when it's too poorly
    known: relay that warning. Returns the plan, both risks and a trade-off table. finished=true reads a test
    already run instead."""
    user = _auth._caller(ctx)
    extra: dict[str, Any] = {}
    if shape_model_id:
        if shape is not None:
            raise ToolError("Give shape or shape_model_id, not both.")
        extra = _demo_shape_from_model(_db(), user["uid"], shape_model_id, shape_bound)
        shape = extra.pop("shape")
        unit = unit or extra.pop("unit")
    extra.pop("unit", None)
    out = strategy_store.compute("demonstration_test", {
        "method": method, "reliability": reliability, "confidence": confidence, "mission_time": mission_time,
        "failures": failures, "test_multiple": test_multiple, "shape": shape, "units": units, "mtbf": mtbf,
        "design_reliability": design_reliability, "design_mtbf": design_mtbf, "producer_risk": producer_risk,
        "unit": unit or "", "b_life": b_life, "finished": finished, "test_time": test_time, **extra})
    return _lean_demonstration(out)


# ---- Test planning beyond the demonstration test (SurPyval's test_planning) -------------
# The demonstration test's own arguments, reused so each shows one description.
_DEMO_ARG = {name: p.annotation for name, p in inspect.signature(plan_demonstration_test).parameters.items()}
_PCT = Annotated[Optional[float], Field(gt=0, lt=1, description="A chance, e.g. 0.8.")]


#: The plan actions' optional Download as Python.
_PYTHON = Annotated[bool, Field(description=(
    "Also return the plan as a standalone SurPyval script (script: filename, script, run), as the app's "
    "Download as Python."))]


def _run_plan(plan: str, python: bool, /, **kw) -> dict:
    """A test-planning calculator's answer, with its script when ``python``
    (positional-only: the comparison plan has an argument called ``kind``)."""
    from backend.services import test_plan_export

    out = test_plan_export.CALCULATORS[plan](**kw)
    if python:
        filename, source = test_plan_export.export_python(plan, kw)
        out = {**out, "script": {"filename": filename, "script": source,
                                 "run": f'pip install "surpyval=={rbd_export.detect_versions()["surpyval"]}" '
                                        f"&& python {filename}"}}
    return out


def _lean_plan(out: dict, drop: tuple = ()) -> dict:
    """A test plan without the page's chart arrays."""
    return {k: v for k, v in out.items() if k not in ("oc_curve", "curve", *drop) and v is not None}


def plan_sequential_test(
    ctx: Context,
    method: Annotated[Literal["mtbf", "attribute"], Field(description=(
        "'mtbf' (failures against total test time) or 'attribute' (failures against units "
        "tested)."))] = "mtbf",
    mtbf: _DEMO_ARG["mtbf"] = None,  # noqa: F821
    reliability: _DEMO_ARG["reliability"] = None,  # noqa: F821
    design_mtbf: _DEMO_ARG["design_mtbf"] = None,  # noqa: F821
    design_reliability: _DEMO_ARG["design_reliability"] = None,  # noqa: F821
    confidence: _DEMO_ARG["confidence"] = 0.9,  # noqa: F821
    producer_risk: _DEMO_ARG["producer_risk"] = 0.1,  # noqa: F821
    unit: _UNIT = None,
    failures_seen: Annotated[Optional[int], Field(ge=0, description="Failures so far, to ask what the test says "
                                                                    "now.")] = None,
    time_seen: Annotated[Optional[float], Field(ge=0, description="Total test time so far (method mtbf).")] = None,
    units_seen: Annotated[Optional[int], Field(ge=0, description="Units tested so far (method attribute).")] = None,
    python: _PYTHON = False,
) -> dict[str, Any]:
    """A truncated sequential test of an MTBF or a reliability against a good design: accept/reject lines,
    both risks as run, average length against the fixed-length test; with failures_seen, accept, reject or
    continue."""
    _auth._caller(ctx)
    out = _run_plan("sequential", python,
        method=method, mtbf=mtbf, good_mtbf=design_mtbf, reliability=reliability,
        good_reliability=design_reliability, confidence=confidence, producer_risk=producer_risk, unit=unit,
        failures_seen=failures_seen, time_seen=time_seen, units_seen=units_seen)
    b = out.pop("boundaries")
    if method == "mtbf":
        rows = [{"failures": f, "accept_at_time": a, "reject_by_time": r}
                for f, a, r in zip(b["failures"], b["accept"], b["reject"])]
    else:  # one row wherever a line steps, not one per unit
        rows, last = [], None
        for n, a, r in zip(b["units"], b["accept"], b["reject"]):
            if (a, r) != last:
                rows.append({"from_units": n, "accept_if_failures_at_most": a, "reject_at_failures": r})
                last = (a, r)
    return {**_lean_plan(out), "boundaries": rows}


def plan_life_test(
    ctx: Context,
    params: Annotated[list[Param], Field(min_length=2, max_length=2, description=(
        "Planning values in SurPyval names: weibull [alpha, beta], lognormal [mu, sigma]."))],
    distribution: Annotated[Literal["weibull", "lognormal"], Field(description=(
        "weibull or lognormal."))] = "weibull",
    solve_for: Annotated[Literal["precision", "units", "length"], Field(description=(
        "precision (of units), units (for within_pct) or length (for units and within_pct)."))]
    = "precision",
    units: _DEMO_ARG["units"] = None,  # noqa: F821
    within_pct: Annotated[Optional[float], Field(gt=0, le=1000, description=(
        "The precision wanted, as ± percent: 20 = the interval within a factor of 1.2."))] = None,
    test_end: Annotated[Literal["time", "failures", "all"], Field(description=(
        "When the test stops: at censor_time, when failure_fraction have failed, or when all have."))] = "time",
    censor_time: Annotated[Optional[float], Field(gt=0, description="When the test stops (the test length).")]
    = None,
    failure_fraction: _PCT = None,
    quantity: Annotated[Literal["b_life", "mean"], Field(description="Estimate the B-life or the mean.")]
    = "b_life",
    b_life: Annotated[Optional[float], Field(gt=0, lt=100)] = 10,
    confidence: _DEMO_ARG["confidence"] = 0.9,  # noqa: F821
    unit: _UNIT = None,
    python: _PYTHON = False,
) -> dict[str, Any]:
    """How precisely a life test estimates a B-life or the mean from planning values, or the units or test
    length for a precision."""
    _auth._caller(ctx)
    out = _run_plan("life", python,
        solve_for=solve_for, distribution=distribution, params=[p.model_dump() for p in params], units=units,
        precision=within_pct, test_end=test_end, censor_time=censor_time, failure_fraction=failure_fraction,
        quantity=quantity, b_life=b_life, confidence=confidence, unit=unit)
    return _lean_plan(out)


def plan_accelerated_test(
    ctx: Context,
    life_params: Annotated[list[Param], Field(min_length=2, max_length=2, description=(
        "The non-repairable model's planning values: arrhenius and eyring [a, b], inverse_power [a, n]."))],
    shape: _DEMO_ARG["shape"],  # noqa: F821
    use_stress: Annotated[list[float], Field(min_length=1, max_length=1, description=(
        "The use stress, e.g. [323] (kelvin for the thermal models)."))],
    censor_time: Annotated[float, Field(gt=0, description="When the test stops (the test length).")],
    life_model: Annotated[Literal["arrhenius", "eyring", "inverse_power"], Field(
        description="The life-stress model.")] = "arrhenius",
    distribution: Annotated[Literal["weibull", "lognormal"], Field(description=(
        "weibull or lognormal."))] = "weibull",
    high_stress: Annotated[Optional[float], Field(description="The highest stress the test may use.")] = None,
    units: _DEMO_ARG["units"] = None,  # noqa: F821
    levels: Annotated[Optional[int], Field(ge=2, le=6, description=(
        "Stress levels: 2 the optimum plan, 3+ a compromise plan."))] = 2,
    stresses: Annotated[Optional[list[float]], Field(min_length=1, max_length=10, description=(
        "A test of your own: its stresses (with units_at) instead of high_stress and units."))] = None,
    units_at: Annotated[Optional[list[int]], Field(min_length=1, max_length=10)] = None,
    b_life: Annotated[Optional[float], Field(gt=0, lt=100)] = 10,
    confidence: _DEMO_ARG["confidence"] = 0.9,  # noqa: F821
    unit: _UNIT = None,
    python: _PYTHON = False,
) -> dict[str, Any]:
    """An accelerated life test plan from planning values: stresses, units at each, expected failures and the
    B-life's precision at the use stress (or the precision of your own test)."""
    _auth._caller(ctx)
    check = stresses is not None or units_at is not None
    out = _run_plan("accelerated", python,
        mode="check" if check else "plan", distribution=distribution, life_model=life_model,
        life_params=[p.model_dump() for p in life_params], shape=shape, use_stress=use_stress[0],
        high_stress=high_stress, units=units, censor_time=censor_time, levels=levels, stresses=stresses,
        units_at=units_at, b_life=b_life, confidence=confidence, unit=unit)
    return _lean_plan(out, ("stresses", "units", "fractions", "expected_failures", "life_params"))


def plan_comparison(
    ctx: Context,
    kind: Annotated[Literal["logrank", "rate_ratio"], Field(description=(
        "logrank: old and new units side by side; rate_ratio: one fleet's failure rate before and after a "
        "change."))],
    solve_for: Annotated[Literal["sample_size", "power", "exposure", "detectable"], Field(description=(
        "logrank sample_size or power; rate_ratio exposure, detectable or power."))],
    hazard_ratio: Annotated[Optional[float], Field(gt=0, description="New over old failure rate, e.g. 0.6.")]
    = None,
    event_probability: _PCT = None,
    units_per_group: Annotated[Optional[int], Field(ge=2)] = None,
    allocation_ratio: Annotated[Optional[float], Field(gt=0, description="logrank: new units per old (2 = 2:1); "
                                                                          "default 1.")] = None,
    failures_before: Annotated[Optional[int], Field(ge=1)] = None,
    exposure_before: Annotated[Optional[float], Field(gt=0, description="Operating time the failures_before "
                                                                         "came in.")] = None,
    exposure_after: Annotated[Optional[float], Field(gt=0)] = None,
    rate_ratio: Annotated[Optional[float], Field(gt=0, description="The change to detect: rate after over "
                                                                   "before, e.g. 0.5.")] = None,
    power: _PCT = 0.8,
    confidence: _DEMO_ARG["confidence"] = 0.90,  # noqa: F821
    one_sided: Optional[bool] = False,
    unit: _UNIT = None,
    looks: Annotated[Optional[int], Field(ge=1, le=10, description=(
        "logrank sample_size: the number of analyses, including the final one (1 = one analysis at the end; "
        "2-10, at equal shares of the failures, make it group-sequential)."))] = None,
    boundary: Annotated[Optional[Literal["obrien_fleming", "pocock"]], Field(description=(
        "With looks: the stopping boundary's spending function."))] = None,
    futility: Annotated[Optional[bool], Field(description="With looks and one_sided: also stop for futility "
                                                           "(non-binding).")] = False,
    python: _PYTHON = False,
) -> dict[str, Any]:
    """Did the change work? A log-rank test's failures, units and power (or, with looks, a group-sequential
    one's boundaries, most and expected failures), or a before/after failure-rate test's exposure, smallest
    detectable change and power."""
    _auth._caller(ctx)
    out = _run_plan("comparison", python,
        kind=kind, solve_for=solve_for, hazard_ratio=hazard_ratio, event_probability=event_probability,
        units_per_group=units_per_group, allocation_ratio=allocation_ratio, power=power, confidence=confidence,
        one_sided=bool(one_sided), failures_before=failures_before, exposure_before=exposure_before, exposure_after=exposure_after,
        rate_ratio=rate_ratio, unit=unit, looks=looks, boundary=boundary, futility=bool(futility))
    return _lean_plan(out)


def _demo_shape_from_model(db, uid: str, model_id: str, bound: str) -> dict:
    """A saved Weibull model's β for a demonstration plan (#295): ``shape``
    (the estimate or its 90% interval's lower end), ``shape_interval``, ``shape_model``
    (its name) and its ``unit``."""
    m = models_service.get_model(db, model_id, _auth._owners(uid))
    if m is None:
        # An accelerated life fit's Weibull shape is the same at every stress, use included.
        alt_doc = alt_service.get_model(db, model_id, _auth._owners(uid))
        if alt_doc is None:
            raise ToolError("Model not found.")
        return _demo_shape_from_alt(alt_doc, bound)
    r = m.results or {}
    if m.kind != "distribution" or (r.get("distribution_id") or m.distribution_id) != "weibull":
        raise ToolError(f"“{m.name}” isn't a Weibull non-repairable model, so it has no shape β to plan with.")
    found = _weibull_beta_ci(db, uid, model_id, {"distribution_id": "weibull"})
    beta = next((p["value"] for p in r.get("params") or [] if p.get("name") == "beta"), None)
    if found is None:
        if bound == "lower":
            raise ToolError(f"“{m.name}” has no interval on β (it wasn't fitted to data by maximum "
                            "likelihood), so it has no lower bound: use shape_bound='estimate'.")
        return {"shape": float(beta), "shape_model": m.name, "unit": r.get("unit") or ""}
    est, lo, hi = found
    return {"shape": lo if bound == "lower" else est, "shape_interval": [lo, hi], "shape_model": m.name,
            "unit": r.get("unit") or ""}


def _demo_shape_from_alt(doc, bound: str) -> dict:
    """An accelerated life model's Weibull β (and its 90% interval) for a
    demonstration plan, as :func:`_demo_shape_from_model` gives a life model's."""
    r = alt_fit.at_level(doc.results or {})
    if r.get("distribution_id") != "weibull":
        raise ToolError(f"“{doc.name}” isn't a Weibull accelerated life model, so it has no shape β to plan with.")
    beta = next((p for p in r.get("params") or [] if p.get("name") == "beta"), None)
    if beta is None or beta.get("value") is None:
        raise ToolError(f"“{doc.name}” has no shape β.")
    ci = beta.get("ci")
    if not (isinstance(ci, (list, tuple)) and len(ci) == 2 and all(v is not None for v in ci)):
        if bound == "lower":
            raise ToolError(f"“{doc.name}” has no interval on β, so it has no lower bound: use shape_bound='estimate'.")
        return {"shape": float(beta["value"]), "shape_model": doc.name, "unit": r.get("unit") or ""}
    lo, hi = float(ci[0]), float(ci[1])
    return {"shape": lo if bound == "lower" else float(beta["value"]), "shape_interval": [lo, hi],
            "shape_model": doc.name, "unit": r.get("unit") or ""}
