"""A finished demonstration test read back: what it showed, not what to run.

The planner (:mod:`backend.services.decisions.strategy.demonstration`) goes from a target to a test. A test that
is over goes the other way: units, time and failures in; the reliability (or MTBF) they show at a confidence, the
confidence they give in the target, and the best estimate out. Same functions, same assumptions: the binomial test
with the Weibull shape for a test longer or shorter than the mission, chi-squared for an MTBF test.
"""

from __future__ import annotations

from typing import Optional

from backend.services.decisions.strategy.common import StrategyError, fmt_num

#: The confidences the answer is given at beside the one asked for (50% to 97.5% and 99%): close enough
#: together for the chart's curve; the page's table lists a few of them.
_LEVELS = (*(round(0.5 + 0.025 * i, 3) for i in range(20)), 0.99)


#: Why the "more needed" figure isn't a free second go: said with the assumptions wherever it's given.
_ADDED_LATER = ("The extra testing is what one test planned that long would need, with no more failures. Going on "
                "after seeing a failure gives a design below the target a second chance to pass, so the confidence "
                "is a little lower than stated unless the longer test was agreed beforehand.")


def _floor_pct(p: float) -> str:
    """A lower bound as a percentage, rounded down: 0.91628 -> '91.6%'."""
    from math import floor

    digits = 1 if p < 0.99 else 3
    scale = 10 ** (digits + 2)
    return f"{floor(p * scale + 1e-9) / scale * 100:.{digits}f}%"


def finished_test(demo, *, method: str, confidence: float, failures: int, units: Optional[int], unit: str,
                  reliability: Optional[float] = None, b_life: Optional[float] = None,
                  mission_time: Optional[float] = None, test_multiple: float = 1.0, shape: Optional[float] = None,
                  mtbf: Optional[float] = None, test_time: Optional[float] = None,
                  failure_terminated: bool = False) -> dict:
    """What a finished test showed. The inputs are checked already (``demonstration_test``); the target
    (``reliability``, ``b_life``'s reliability or ``mtbf``) is optional."""
    base = {"finished": True, "method": method, "unit": unit, "confidence": confidence, "failures": failures,
            "units": units}
    levels = sorted({*_LEVELS, confidence})
    if method == "mtbf":
        return {**base, **_mtbf(demo, mtbf, confidence, failures, test_time, unit, levels, failure_terminated)}
    return {**base, **_attribute(demo, reliability, b_life, confidence, failures, units, mission_time,
                                 test_multiple, shape, unit, levels)}


def _attribute(demo, target, b_life, c, r, n, t, k, beta, unit, levels) -> dict:
    from backend.services.decisions.strategy.demonstration import _pct, _time_phrase

    if n is None:
        raise StrategyError("Enter how many units were tested.")
    if r > n:
        raise StrategyError(f"More failures ({r}) than units tested ({n:,}).")
    if r == n:
        raise StrategyError(f"All {n:,} units failed, so the test shows no reliability at any confidence. Their "
                            "failure times, fitted as a model, say more.")
    if k != 1.0 and beta is None:
        raise StrategyError("A test longer or shorter than one mission needs the Weibull shape (beta) of the "
                            "lifetime to read it over the mission: give shape, or set the test length to 1 mission.")
    ext = {"test_multiple": k, "shape": beta} if k != 1.0 else {}
    shown = {level: float(demo.demonstrated_reliability(n, level, r, **ext)) for level in levels}
    estimate = (1.0 - r / n) ** (1.0 / k ** beta) if k != 1.0 else 1.0 - r / n
    in_target = 1.0 - float(demo.demonstration_pass_probability(target, n, r, **ext)) if target is not None else None
    per_unit = k * t if t is not None else None
    over = f"R({_time_phrase(t, unit)})" if t is not None else "a mission reliability"
    each = f" for {_time_phrase(per_unit, unit)} each" if per_unit is not None else ""
    summary = (f"{n:,} unit{'s' if n != 1 else ''} tested{each}, {r} failed: shows {over} ≥ {_floor_pct(shown[c])} "
               f"at {_pct(c)} confidence.")
    if in_target is not None:
        summary += f" Confidence in the target of {_pct(target)}: {_floor_pct(in_target)}."
    assumptions = [
        "Each unit passed or failed independently with the same reliability (a binomial, attribute test), and the "
        "test units are representative of production and ran under use conditions.",
        "The lower bound is exact (Clopper-Pearson): the reliability at which a test this good would happen "
        f"{_pct(1 - c)} of the time.",
    ]
    if k != 1.0:
        assumptions.append(
            f"Lifetimes are Weibull with known shape β = {fmt_num(beta)}: the test's own length, {fmt_num(k)} × the "
            "mission, is read back to one mission through it.")
    met = None if target is None else shown[c] >= target
    more = None
    if met is False:
        whole = int(demo.demonstration_sample_size(target, c, r, **ext))
        more = {"units": whole - n, "in_all": whole} if whole > n else None
    if more:
        assumptions.append(_ADDED_LATER)
    return {
        "reliability": target, "b_life": b_life, "mission_time": t, "test_multiple": k, "shape": beta,
        "test_time_per_unit": per_unit, "total_test_time": None,
        "demonstrated_reliability": shown[c], "best_estimate": estimate, "confidence_in_target": in_target,
        "met": met, **({"more_needed": more} if more else {}),
        "levels": {"confidence": levels, "shown": [shown[level] for level in levels]},
        "summary": summary, "assumptions": assumptions,
    }


def _mtbf(demo, target, c, r, total, unit, levels, failure_terminated) -> dict:
    from backend.services.decisions.strategy.demonstration import _pct, _time_phrase

    if total is None:
        raise StrategyError("Enter the total test time: every unit's time on test added up.")
    if failure_terminated and r < 1:
        raise StrategyError("A test that stopped at a failure has at least 1 failure.")
    ft = {"failure_terminated": True} if failure_terminated else {}
    shown = {level: float(demo.demonstrated_mtbf(total, level, r, **ft)) for level in levels}
    in_target = 1.0 - float(demo.mtbf_pass_probability(target, total, r, **ft)) if target is not None else None
    summary = (f"{_time_phrase(total, unit)} of total test time with {r} failure{'s' if r != 1 else ''}: shows MTBF ≥ "
               f"{_time_phrase(shown[c], unit)} at {_pct(c)} confidence.")
    if in_target is not None:
        summary += f" Confidence in the target of {_time_phrase(target, unit)}: {_floor_pct(in_target)}."
    met = None if target is None else shown[c] >= target
    more = None
    if met is False:
        # Run on to a set time, with no more failures.
        whole = float(demo.mtbf_test_time(target, c, r))
        more = {"test_time": whole - total, "in_all": whole} if whole > total else None
    out = {
        "mtbf": target, "total_test_time": total, "test_time_per_unit": None,
        "demonstrated_mtbf": shown[c], "best_estimate": total / r if r else None, "confidence_in_target": in_target,
        "met": met, **({"more_needed": more} if more else {}),
        "levels": {"confidence": levels, "shown": [shown[level] for level in levels]},
        "summary": summary,
        "assumptions": [
            "Constant failure rate (exponential lifetimes): only the total unit time on test matters, not how it was "
            "split across units.",
            ("The test stopped at its last failure (chi-squared bound, 2r degrees of freedom)." if failure_terminated
             else "The test stopped at a set time (chi-squared bound, 2r + 2 degrees of freedom)."),
            "Not for wear-out: if the failure rate rises with age, an MTBF from young units overstates reliability.",
            *([_ADDED_LATER] if more else []),
        ],
    }
    if failure_terminated:
        out["failure_terminated"] = True
    return out
