"""Demonstration test planning, on SurPyval's ``test_planning``: how many units
to test, for how long and with how many failures allowed, to show a target.
"""

from __future__ import annotations

from typing import Optional

import numpy as np

from backend import log_facts
from backend.units import unit_in_text, with_unit

from backend.services.decisions.strategy.common import StrategyError, fmt_num
from backend.services.decisions.strategy.demonstration_result import finished_test


def _demo_engine():
    """The functions the calculator plans with: SurPyval's ``test_planning``
    in RePyability's old signatures (:mod:`backend.services.demo_engine`). A
    function so the old-vs-new snapshot test can swap the engine."""
    from backend.services import demo_engine

    return demo_engine


DEMO_METHODS = ("attribute", "mtbf")
_DEMO_FAILURE_COLUMNS = (0, 1, 2, 3)
_DEMO_MULTIPLES = (1.0, 1.5, 2.0, 2.5, 3.0)
_DEMO_UNIT_FACTORS = (0.5, 0.75, 1.0, 1.5, 2.0)
_DEMO_MAX_FAILURES = 100
_DEMO_MAX_UNITS = 1_000_000
_DEMO_MIN_MULTIPLE = 0.01
_DEMO_MAX_MULTIPLE = 100.0
_DEMO_MAX_SHAPE = 20.0
# The operating-characteristic curve: points, and how far into each tail.
_DEMO_OC_POINTS = 81
_DEMO_OC_TAIL = 0.005


def _demo_two_risk_plan(plan, *args, **kwargs):
    """RePyability's two-risk plan (#184 there, #223 here), its refusals in
    the calculator's words."""
    try:
        return plan(*args, **kwargs)
    except ValueError as exc:
        text = str(exc)
        if text.startswith("No test of"):
            raise StrategyError(
                "No test of these units keeps both risks: test more units, allow a larger producer's "
                "risk, or give a better good design.") from None
        if text.startswith("No plan allowing"):
            raise StrategyError(
                f"No plan allowing up to {_DEMO_MAX_FAILURES} failures keeps both risks: the good design is "
                "too close to the target. Give a better good design, or allow larger risks.") from None
        raise StrategyError(text) from None


def _demo_oc_attribute(demo, R, design, n, r, ext, consumer_risk, pass_prob) -> dict:
    """The test's operating characteristic: the chance of passing against the
    design's true mission reliability, from 1 down to where it all but never
    passes (a grid even in the chance of failing a mission)."""
    q_hi = max(1.0 - R, 1.0 - design if design is not None else 0.0)
    for _ in range(60):
        if q_hi >= 1.0 - 1e-9 or float(demo.demonstration_pass_probability(1.0 - q_hi, n, r, **ext)) <= _DEMO_OC_TAIL:
            break
        q_hi *= 1.25
    q_hi = min(q_hi, 1.0 - 1e-9)
    q = np.linspace(q_hi / (_DEMO_OC_POINTS - 1), q_hi, _DEMO_OC_POINTS - 1)
    passes = np.atleast_1d(demo.demonstration_pass_probability(1.0 - q, n, r, **ext))
    points = [{"label": "Target", "x": R, "pass_probability": consumer_risk}]
    if design is not None:
        points.append({"label": "Good design", "x": design, "pass_probability": pass_prob})
    return {
        "x_kind": "reliability",
        "x": [1.0, *(1.0 - q).tolist()],
        "pass_probability": [1.0, *(float(p) for p in passes)],
        "points": points,
    }


def _demo_oc_mtbf(demo, target, design, total, r, consumer_risk, pass_prob, **ft) -> dict:
    """The MTBF test's operating characteristic: the chance of passing against
    the design's true MTBF (log-spaced), across the tails."""
    lo = target
    for _ in range(60):
        if float(demo.mtbf_pass_probability(lo, total, r, **ft)) <= _DEMO_OC_TAIL:
            break
        lo /= 1.25
    hi = max(target, design or target)
    for _ in range(60):
        if float(demo.mtbf_pass_probability(hi, total, r, **ft)) >= 1.0 - _DEMO_OC_TAIL:
            break
        hi *= 1.25
    x = np.geomspace(lo, hi, _DEMO_OC_POINTS)
    passes = np.atleast_1d(demo.mtbf_pass_probability(x, total, r, **ft))
    points = [{"label": "Target", "x": target, "pass_probability": consumer_risk}]
    if design is not None:
        points.append({"label": "Good design", "x": design, "pass_probability": pass_prob})
    return {
        "x_kind": "mtbf",
        "x": x.tolist(),
        "pass_probability": [float(p) for p in passes],
        "points": points,
    }


def _demo_risks_sentence(design_text: str, pass_prob: float, producer_target, consumer_risk: float,
                         c: float) -> str:
    """The plan's two risks in a sentence: what the good design's chance of
    passing means, and (for a two-risk plan) that both are kept."""
    if producer_target is None:
        return f" A design whose true {design_text} passes this test {pass_prob:.0%} of the time."
    return (
        f" The plan keeps both risks: a design at the target passes "
        f"{consumer_risk:.1%} of the time (consumer's risk, at most {_pct(1 - c)}), and one whose true "
        f"{design_text} fails {1 - pass_prob:.1%} of the time (producer's risk, at most {_pct(producer_target)})."
    )


def _pct(p: float) -> str:
    """A probability as a percentage for a sentence, as given: 0.95 -> '95%',
    0.999999 -> '99.9999%' (never rounded up to 100%, #215)."""
    return f"{float(p) * 100:.10g}%"


def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _demo_prob(value, label: str) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise StrategyError(f"{label} must be a number between 0 and 1 (e.g. 0.95).") from None
    if not (0.0 < v < 1.0):
        raise StrategyError(f"{label} must be strictly between 0 and 1 (e.g. 0.95); got {v:g}.")
    return v


def _demo_positive(value, label: str, maximum: Optional[float] = None) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise StrategyError(f"{label} must be a positive number.") from None
    if not (np.isfinite(v) and v > 0):
        raise StrategyError(f"{label} must be a positive number; got {v:g}.")
    if maximum is not None and v > maximum:
        raise StrategyError(f"{label} must be at most {fmt_num(maximum)}; got {fmt_num(v)}.")
    return v


def _demo_count(value, label: str, minimum: int, maximum: int) -> int:
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise StrategyError(f"{label} must be a whole number.") from None
    if not np.isfinite(v) or v != int(v):
        raise StrategyError(f"{label} must be a whole number; got {value}.")
    v = int(v)
    if v < minimum or v > maximum:
        raise StrategyError(f"{label} must be between {minimum} and {maximum:,}; got {v}.")
    return v


def _failures_phrase(r: int) -> str:
    if r == 0:
        return "with no failures"
    return f"with at most {r} failure{'s' if r != 1 else ''}"


def _time_phrase(t: float, unit: str) -> str:
    return with_unit(fmt_num(t), unit_in_text(unit))


def _multiple_phrase(k: float) -> str:
    return f"{float(f'{k:.3g}'):g}×"


@log_facts.logged("calculation", log_facts.only("demonstration_test"))
def demonstration_test(
    reliability=None,
    confidence=0.90,
    mission_time=None,
    failures=0,
    test_multiple=1.0,
    shape=None,
    units=None,
    method: str = "attribute",
    mtbf=None,
    design_reliability=None,
    design_mtbf=None,
    unit: Optional[str] = None,
    producer_risk=None,
    b_life=None,
    shape_interval=None,
    shape_model=None,
    failure_terminated=None,
    finished=None,
    test_time=None,
) -> dict:
    """Plan a reliability demonstration test (#129, SurPyval's test planning), or with ``finished=True``
    read one that is over (:mod:`.demonstration_result`): ``failures`` seen among ``units``, or in
    ``test_time`` of total test time for an MTBF test, the target optional.

    ``method='attribute'`` (binomial / success run): each unit runs for
    ``test_multiple`` missions of ``mission_time`` and passes or fails; the
    test passes with at most ``failures`` failures. Gives the units to test
    (``demonstration_sample_size``) — or, when ``units`` is given, the test
    time per unit (``demonstration_test_multiple``, which needs the Weibull
    ``shape``). A ``test_multiple`` other than 1 also needs ``shape`` (the
    extended success run, or Weibayes: a unit surviving k missions shows
    ``R ** (k ** shape)``). ``mission_time`` is optional — without it the
    plan is in missions (or cycles / demands).

    ``method='mtbf'`` (constant failure rate, chi-squared): the total
    time-terminated test time that demonstrates ``mtbf`` with at most
    ``failures`` failures (``mtbf_test_time``), split over ``units`` if given.
    ``failure_terminated=True`` plans a test that stops at its
    ``failures``-th failure instead (2r rather than 2r + 2 degrees of
    freedom; it needs at least one failure, and no producer's risk).

    ``design_reliability`` / ``design_mtbf`` (optional): the chance a design
    that good passes the planned test (its operating characteristic).

    ``producer_risk`` (optional, with the good design's ``design_reliability``
    or ``design_mtbf``): plan a test that keeps both risks (#223, RePyability
    0.12's ``demonstration_plan`` / ``mtbf_demonstration_plan``) — a design at
    the target passes at most ``1 - confidence`` of the time, and the good
    design fails at most ``producer_risk`` of the time. The plan chooses the
    failures allowed (``failures`` is ignored) and the fewest units (or, given
    ``units``, the shortest test; for an MTBF test, the least test time).

    Every plan carries its operating characteristic (``oc_curve``): the
    chance of passing against the design's true reliability (or MTBF).

    ``b_life`` (#295, the x in Bx: 10 for B10) states the requirement as a
    B-life instead: "B10 ≥ ``mission_time``" is ``reliability`` 0.9 over
    ``mission_time``. ``shape_interval`` ([lower, upper], e.g. a saved
    Weibull fit's 90% interval on β, named by ``shape_model``) adds
    ``shape_sensitivity``: the plan at each end of the interval, and a
    warning when β is too poorly known for the plan
    (:mod:`backend.services.demo_shape`).
    """
    demo = _demo_engine()

    method = (method or "attribute").strip().lower()
    if method not in DEMO_METHODS:
        raise StrategyError(f"method must be one of: {', '.join(DEMO_METHODS)}.")
    unit_s = (unit or "").strip()
    c = _demo_prob(confidence, "Confidence")
    r = _demo_count(0 if _blank(failures) else failures, "Allowed failures", 0, _DEMO_MAX_FAILURES)
    n_given = None if _blank(units) else _demo_count(units, "Units on test", 1, _DEMO_MAX_UNITS)
    pr = None if _blank(producer_risk) else _demo_prob(producer_risk, "Producer's risk")

    if method == "mtbf" and finished:
        return finished_test(
            demo, method=method, confidence=c, failures=r, units=n_given, unit=unit_s,
            mtbf=None if _blank(mtbf) else _demo_positive(mtbf, "Target MTBF"),
            test_time=None if _blank(test_time) else _demo_positive(test_time, "Total test time"),
            failure_terminated=bool(failure_terminated))
    if method == "mtbf":
        return _demo_mtbf(demo, mtbf, c, r, n_given, design_mtbf, unit_s, pr,
                          failure_terminated=bool(failure_terminated))
    if failure_terminated:
        raise StrategyError("A failure-terminated test is an MTBF test: choose the MTBF test type.")

    from backend.services import demo_shape

    b_pct = None
    if not _blank(b_life):
        R = demo_shape.b_life_reliability(b_life, StrategyError)
        b_pct = float(b_life)
        if not _blank(reliability) and abs(_demo_prob(reliability, "Target reliability") - R) > 1e-9:
            raise StrategyError(f"Give the B-life or the target reliability, not both: B{b_pct:g} is a "
                                f"reliability of {_pct(R)}.")
        if _blank(mission_time):
            raise StrategyError(f"A B-life requirement needs its life: B{b_pct:g} ≥ what? Give the life "
                                "(mission_time).")
    elif finished and _blank(reliability):
        R = None  # read back without a target: what it shows, and no confidence in one
    else:
        R = _demo_prob(reliability, "Target reliability")
    t = None if _blank(mission_time) else _demo_positive(mission_time, "Mission time")
    interval = demo_shape.check_interval(shape_interval, StrategyError)
    beta = None if _blank(shape) else _demo_positive(shape, "Weibull shape (beta)", _DEMO_MAX_SHAPE)
    k = 1.0 if _blank(test_multiple) else _demo_positive(
        test_multiple, "Test length (multiple of the mission)", _DEMO_MAX_MULTIPLE)
    if k < _DEMO_MIN_MULTIPLE:
        raise StrategyError(f"Test length must be at least {_DEMO_MIN_MULTIPLE:g} missions.")
    if finished:
        return finished_test(demo, method=method, confidence=c, failures=r, units=n_given, unit=unit_s,
                             reliability=R, b_life=b_pct, mission_time=t, test_multiple=k, shape=beta)
    design = None if _blank(design_reliability) else _demo_prob(design_reliability, "Design reliability")
    if pr is not None:
        if design is None:
            raise StrategyError(
                "A producer's risk needs the good design's reliability: the true reliability of a design "
                "that should pass (e.g. 0.99).")
        if design <= R:
            raise StrategyError(
                f"The good design's reliability ({_pct(design)}) must be above the target ({_pct(R)}): no "
                "test passes a design no better than the target more often than the target.")

    solve_for = "test_time" if n_given is not None else "units"
    if solve_for == "test_time":
        if beta is None:
            raise StrategyError(
                "To solve for the test time per unit, give the Weibull shape (beta) of the lifetime — "
                "trading test time for units depends on it."
            )
        n = n_given
        if pr is not None:
            plan = _demo_two_risk_plan(demo.demonstration_plan, R, design, c, pr, n=n, shape=beta,
                                       max_failures=_DEMO_MAX_FAILURES)
            k, r = float(plan.test_multiple), int(plan.failures)
        else:
            if n_given <= r:
                raise StrategyError(f"Units on test ({n_given}) must be more than the failures allowed ({r}).")
            k = float(demo.demonstration_test_multiple(R, n, c, r, shape=beta))
    else:
        if k != 1.0 and beta is None:
            raise StrategyError(
                "A test longer or shorter than one mission needs the Weibull shape (beta) of the "
                "lifetime: give shape, or set the test length to 1 mission."
            )
        if pr is not None:
            plan = _demo_two_risk_plan(demo.demonstration_plan, R, design, c, pr, test_multiple=k, shape=beta,
                                       max_failures=_DEMO_MAX_FAILURES)
            n, r = int(plan.n), int(plan.failures)
        else:
            n = int(demo.demonstration_sample_size(R, c, r, test_multiple=k, shape=beta))
        if pr is not None and n > _DEMO_MAX_UNITS:
            raise StrategyError(
                f"The plan needs {n:,} units, more than {_DEMO_MAX_UNITS:,}: give a better good design, allow "
                "larger risks, or test each unit for longer.")

    ext = {"test_multiple": k, "shape": beta} if k != 1.0 else {}
    demonstrated = float(demo.demonstrated_reliability(n, c, r, **ext))
    consumer_risk = float(demo.demonstration_pass_probability(R, n, r, **ext))
    pass_prob = (
        float(demo.demonstration_pass_probability(design, n, r, **ext)) if design is not None else None
    )

    per_unit = k * t if t is not None else None
    if b_pct is not None:
        target = f"B{b_pct:g} ≥ {_time_phrase(t, unit_s)}"
        duration = f"{_time_phrase(per_unit, unit_s)} each"
        if k != 1.0:
            duration += f" ({_multiple_phrase(k)} the life)"
    elif t is not None:
        target = f"R({_time_phrase(t, unit_s)}) ≥ {_pct(R)}"
        duration = f"{_time_phrase(per_unit, unit_s)} each"
        if k != 1.0:
            duration += f" ({_multiple_phrase(k)} the mission)"
    else:
        target = f"a mission reliability ≥ {_pct(R)}"
        duration = "one mission each" if k == 1.0 else f"{_multiple_phrase(k)} the mission each"
    summary = (
        f"Test {n:,} unit{'s' if n != 1 else ''} for {duration} {_failures_phrase(r)} "
        f"to show {target} at {_pct(c)} confidence"
        + (f", assuming a Weibull shape of {fmt_num(beta)}" if k != 1.0 else "")
        + "."
    )
    if pass_prob is not None:
        summary += _demo_risks_sentence(f"reliability is {_pct(design)}", pass_prob, pr, consumer_risk, c)

    assumptions = [] if b_pct is None else [
        f"B{b_pct:g} ≥ {_time_phrase(t, unit_s)} means at most {b_pct:g}% fail by then: "
        f"R({_time_phrase(t, unit_s)}) ≥ {_pct(R)}, the reliability this test shows."]
    assumptions += [
        "Each unit passes or fails independently with the same reliability (a binomial, attribute "
        "test); test units are representative of production and run under use conditions.",
        (f"The test passes only if none of the {n:,} units fails; it fails at the first failure."
         if r == 0 else
         f"The test passes if at most {r} of the {n:,} units fail; it fails at failure {r + 1}."),
    ]
    if k != 1.0:
        assumptions.append(
            f"Lifetimes are Weibull with known shape β = {fmt_num(beta)} (the extended success run, or "
            f"Weibayes): a unit that survives k = {_multiple_phrase(k)} the mission shows R^(k^β)."
        )
        assumptions.append(
            "The plan is sensitive to β: if the true shape is "
            + ("lower" if k > 1.0 else "higher")
            + " than assumed, the test demonstrates less than it claims."
        )
    assumptions.append(
        f"A design exactly at the {_pct(R)} target still passes {consumer_risk:.1%} of the time "
        f"(the consumer's risk, at most {_pct(1 - c)})."
    )
    if pass_prob is not None:
        assumptions.append(
            f"A design whose true reliability is {_pct(design)} fails {1 - pass_prob:.1%} of the time (the "
            "producer's risk" + (f", at most {_pct(pr)})." if pr is not None else ").")
        )

    sensitivity = None
    if interval is not None and beta is not None:
        sensitivity = demo_shape.shape_sensitivity(
            demo, R=R, c=c, r=r, k=k, n=n, beta=beta, interval=interval, solve_for=solve_for, t=t,
            unit=unit_s, fmt=fmt_num, time_phrase=_time_phrase)
        if sensitivity["warning"]:
            assumptions.append(sensitivity["warning"])
    shapes = demo_shape.at_other_shapes(demo, R=R, c=c, r=r, k=k, n=n, beta=beta, solve_for=solve_for, t=t)
    model_name = str(shape_model).strip()[:200] if not _blank(shape_model) and beta is not None else None

    return {
        "method": "attribute",
        "solve_for": solve_for,
        "unit": unit_s,
        "b_life": b_pct,
        "shape_interval": list(interval) if interval is not None else None,
        "shape_model": model_name,
        "shape_sensitivity": sensitivity,
        "at_other_shapes": shapes,
        "reliability": R,
        "confidence": c,
        "mission_time": t,
        "failures": r,
        "shape": beta,
        "test_multiple": k,
        "units": n,
        "test_time_per_unit": per_unit,
        "total_test_time": per_unit * n if per_unit is not None else None,
        "demonstrated_reliability": demonstrated,
        "consumer_risk": consumer_risk,
        "design_reliability": design,
        "pass_probability": pass_prob,
        "producer_risk": None if pass_prob is None else 1.0 - pass_prob,
        "producer_risk_target": pr,
        "two_risk": pr is not None,
        "summary": summary,
        "assumptions": assumptions,
        "tradeoff": _demo_attribute_tradeoff(demo, R, c, r, k, beta, t, unit_s, solve_for, n),
        "oc_curve": _demo_oc_attribute(demo, R, design, n, r, ext, consumer_risk, pass_prob),
    }


def _demo_attribute_tradeoff(demo, R, c, r, k, beta, t, unit_s, solve_for, n) -> dict:
    """Units (or test time per unit) against allowed failures 0..3 — and
    against the test length (or the units on test) when the Weibull shape is
    known. Each row is one test length (or unit count); ``values`` line up
    with ``failures``."""
    cols = sorted(set(_DEMO_FAILURE_COLUMNS) | {r})

    def length_label(m: float) -> str:
        if t is not None:
            return f"{_time_phrase(m * t, unit_s)} ({_multiple_phrase(m)})"
        return f"{_multiple_phrase(m)} mission"

    rows = []
    if solve_for == "units":
        multiples = sorted(set(_DEMO_MULTIPLES) | {k}) if beta is not None else [k]
        for m in multiples:
            ext = {"test_multiple": m, "shape": beta} if m != 1.0 else {}
            rows.append({
                "key": m,
                "x": m * t if t is not None else m,
                "label": length_label(m),
                "values": [int(demo.demonstration_sample_size(R, c, f, **ext)) for f in cols],
                "selected": m == k,
            })
        if t is None:
            x_label = "test length (missions)"
        else:
            x_label = f"test length per unit ({unit_s})" if unit_s else "test length per unit"
        return {
            "solve_for": "units",
            "row_label": "Test length per unit",
            "x_label": x_label,
            "value_label": "Units to test",
            "failures": cols,
            "rows": rows,
        }

    counts = sorted({max(1, int(round(n * f))) for f in _DEMO_UNIT_FACTORS} | {n})
    for count in counts:
        values = []
        for f in cols:
            if count <= f:
                values.append(None)
                continue
            m = float(demo.demonstration_test_multiple(R, count, c, f, shape=beta))
            values.append(m * t if t is not None else m)
        rows.append({
            "key": count,
            "x": count,
            "label": f"{count:,} unit{'s' if count != 1 else ''}",
            "values": values,
            "selected": count == n,
        })
    if t is None:
        value_label = "Test length per unit (missions)"
    else:
        value_label = f"Test time per unit ({unit_s})" if unit_s else "Test time per unit"
    out = {
        "solve_for": "test_time",
        "row_label": "Units on test",
        "x_label": "units on test",
        "value_label": value_label,
        "failures": cols,
        "rows": rows,
    }
    if any(v is None for row in rows for v in row["values"]):
        # #215: say why a cell is empty rather than leave a bare null.
        out["note"] = ("A null value is a unit count no larger than the failures allowed: with every unit "
                       "allowed to fail, no test time demonstrates anything, so the test needs more units.")
    return out


def _demo_mtbf(demo, mtbf, c, r, n_given, design_mtbf, unit_s, pr=None, failure_terminated=False) -> dict:
    """Constant-failure-rate (chi-squared) time-terminated test; with a
    producer's risk, MIL-HDBK-781's fixed-length plan keeping both risks.
    ``failure_terminated``: the test stops at its ``r``-th failure instead
    (the response then says so in ``failure_terminated``; without it the
    response is unchanged)."""
    if _blank(mtbf):
        raise StrategyError("Enter the MTBF to demonstrate.")
    target = _demo_positive(mtbf, "Target MTBF")
    design = None if _blank(design_mtbf) else _demo_positive(design_mtbf, "Design MTBF")
    ft = {"failure_terminated": True} if failure_terminated else {}
    if ft and r < 1:
        raise StrategyError(
            "A failure-terminated test stops at a failure, so it needs at least 1 failure allowed. With none "
            "allowed, plan a time-terminated test.")
    if ft and pr is not None:
        raise StrategyError(
            "A plan that keeps both risks is time-terminated (it chooses the failures allowed). Leave the "
            "producer's risk empty for a failure-terminated test.")
    if pr is not None:
        if design is None:
            raise StrategyError(
                "A producer's risk needs the good design's MTBF: the true MTBF of a design that should pass.")
        if design <= target:
            raise StrategyError(
                f"The good design's MTBF ({_time_phrase(design, unit_s)}) must be above the target "
                f"({_time_phrase(target, unit_s)}).")
        plan = _demo_two_risk_plan(demo.mtbf_demonstration_plan, target, design, c, pr,
                                   max_failures=_DEMO_MAX_FAILURES)
        r = int(plan.failures)
        total = float(plan.test_time)
    else:
        total = float(demo.mtbf_test_time(target, c, r, **ft))
    per_unit = total / n_given if n_given else None
    consumer_risk = float(demo.mtbf_pass_probability(target, total, r, **ft))
    pass_prob = float(demo.mtbf_pass_probability(design, total, r, **ft)) if design is not None else None

    if ft:
        summary = (
            f"Run until failure {r}: if it comes after {_time_phrase(total, unit_s)} of total test time, "
            f"the test shows MTBF ≥ {_time_phrase(target, unit_s)} at {_pct(c)} confidence"
            + (f" (about {_time_phrase(per_unit, unit_s)} on each of {n_given:,} units)" if per_unit else "")
            + "."
        )
    else:
        summary = (
            f"Run {_time_phrase(total, unit_s)} of total test time {_failures_phrase(r)} to show "
            f"MTBF ≥ {_time_phrase(target, unit_s)} at {_pct(c)} confidence"
            + (f" — about {_time_phrase(per_unit, unit_s)} on each of {n_given:,} units" if per_unit else "")
            + "."
        )
    if pass_prob is not None:
        summary += _demo_risks_sentence(f"MTBF is {_time_phrase(design, unit_s)}", pass_prob, pr,
                                        consumer_risk, c)
    stopping = (
        f"Failure-terminated test: failed units are repaired or replaced and testing continues until failure "
        f"{r}; the test passes if that failure comes after the total time (chi-squared bound, 2r degrees of "
        "freedom)."
        if ft else
        "Time-terminated test: failed units are repaired or replaced and testing continues; the test "
        f"passes with at most {r} failure{'s' if r != 1 else ''} in the total time (chi-squared bound)."
    )
    assumptions = [
        "Constant failure rate (exponential lifetimes): only the total unit time on test matters, "
        "not how it is split across units.",
        stopping,
        "Not for wear-out: if the failure rate rises with age, an MTBF test on young units overstates "
        "reliability — use an attribute test with a Weibull shape instead.",
        f"A design exactly at the target MTBF still passes {consumer_risk:.1%} of the time "
        f"(the consumer's risk, at most {_pct(1 - c)}).",
    ]
    if pass_prob is not None:
        assumptions.append(
            f"A design whose true MTBF is {_time_phrase(design, unit_s)} fails {1 - pass_prob:.1%} of the "
            "time (the producer's risk" + (f", at most {_pct(pr)})." if pr is not None else ").")
        )
        if pr is not None:
            assumptions.append(
                f"A fixed-length plan (MIL-HDBK-781) for a discrimination ratio of "
                f"{fmt_num(design / target)}: the shortest test keeping both risks.")
    cols = sorted(set(_DEMO_FAILURE_COLUMNS) | {r})
    if ft:
        cols = [f for f in cols if f >= 1]
    totals = [float(demo.mtbf_test_time(target, c, f, **ft)) for f in cols]
    rows = [{"key": None, "x": None, "label": "Total test time", "values": totals, "selected": True}]
    if n_given:
        rows.append({
            "key": n_given, "x": None, "label": f"Per unit ({n_given:,} units)",
            "values": [v / n_given for v in totals], "selected": False,
        })
    out = {
        "method": "mtbf",
        "solve_for": "test_time",
        "unit": unit_s,
        "mtbf": target,
        "confidence": c,
        "failures": r,
        "units": n_given,
        "total_test_time": total,
        "test_time_per_unit": per_unit,
        "consumer_risk": consumer_risk,
        "design_mtbf": design,
        "pass_probability": pass_prob,
        "producer_risk": None if pass_prob is None else 1.0 - pass_prob,
        "producer_risk_target": pr,
        "two_risk": pr is not None,
        "summary": summary,
        "assumptions": assumptions,
        "oc_curve": _demo_oc_mtbf(demo, target, design, total, r, consumer_risk, pass_prob, **ft),
        "tradeoff": {
            "solve_for": "total_test_time",
            "row_label": "",
            "x_label": "",
            "value_label": f"Test time ({unit_s})" if unit_s else "Test time",
            "failures": cols,
            "rows": rows,
        },
    }
    if ft:
        out["failure_terminated"] = True  # only when asked: the default response is unchanged
    return out
