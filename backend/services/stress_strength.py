"""Stress-strength interference: the chance a part's strength beats the
stress it sees, from two non-repairable models (RePyability's
``stress_strength``).

The strength varies from part to part and the stress from use to use. A part
fails in a use whose stress is above its strength, so its reliability is
``R = P(strength > stress)``; over ``n_loads`` uses in a row (the strength
fixed for the part) it survives when its strength is above the largest
stress. RePyability works ``R`` out exactly (a closed form, or quadrature);
nothing is simulated, so it is Free like the other exact analyses.

The bound follows the app's one rule (``backend/levels.py``): a reliability
gets a 90% one-sided lower bound (so the chance of failing a 90% one-sided
upper bound). RePyability gives a two-sided interval over draws of both
models' fitted parameters; its 80% two-sided lower end is the 90% one-sided
lower bound. A model with no parameter covariance (typed in, from a library
record) has no bound, and the answer says why.

**Units.** Strength and stress must be in the same unit. RePyability doesn't
check, so the app does: two different units are refused, and a model with no
unit is answered with a note to check.
"""

from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from typing import Any, Optional

from backend import fitting
from backend.levels import LEVEL, ONE_SIDED_WORDS
from backend.services import python_export as px
from backend.services.report_facts import num
from backend.units import canonical_unit, unit_in_text

#: The model kinds that are one distribution of a value (what the interference takes).
KINDS = ("distribution", "flexible")
#: RePyability's two-sided confidence whose lower end is the 90% one-sided lower bound.
TWO_SIDED = 1.0 - 2.0 * (1.0 - LEVEL)
#: The draws of both models' parameters behind the bound: fewer where one answer is slow
#: (a pair with no closed form and a slow quadrature), so the page answers in a few seconds.
DRAWS, FEW_DRAWS = 1000, 300
#: One answer slower than this (seconds) takes FEW_DRAWS.
SLOW = 0.002
#: The seed of the draws: the same models give the same bound every time, and the script repeats it.
SEED = 1
#: The most loads in a row.
MAX_LOADS = 1_000_000

ROLES = ("strength", "stress")


class StressStrengthError(ValueError):
    """An input the interference can't take, in words that say what to do."""


@dataclass
class Side:
    """One side of the interference: a saved model or a typed distribution."""

    label: str
    unit: str
    model: Any
    model_id: Optional[str] = None
    distribution_id: Optional[str] = None
    params: list = field(default_factory=list)

    def brief(self) -> dict:
        out = {"name": self.label, "unit": self.unit}
        if self.model_id:
            out["model_id"] = self.model_id
        else:
            out["distribution"] = self.distribution_id
            out["params"] = [{"name": p["name"], "value": float(p["value"])} for p in self.params]
        return out


def saved_side(model, entry: Optional[dict]) -> Side:
    """A saved non-repairable model as a side. ``entry`` is its live entry
    (``models_service.get_live_model``). Raises StressStrengthError for a kind
    that isn't one distribution."""
    results = model.results or {}
    name = model.name or "Saved model"
    if model.kind not in KINDS or results.get("per_demand") or results.get("discrete"):
        raise StressStrengthError(
            f"“{name}” isn't a single fitted distribution, so it can't be a strength or a stress. Pick a "
            "non-repairable model fitted with one distribution (Weibull, Normal, Lognormal, ...).")
    live = (entry or {}).get("model")
    if live is None or (entry or {}).get("fields"):
        raise StressStrengthError(
            f"“{name}” needs covariate values, so it isn't one distribution. Pick a model with no covariates.")
    unit = canonical_unit(fitting.model_unit(live, results.get("unit")))
    return Side(label=name, unit=unit, model=live, model_id=model.id)


def typed_side(distribution_id: str, params: list, unit: str = "") -> Side:
    """A distribution typed in as its parameters (SurPyval names), in ``unit``."""
    entry = fitting.DISTRIBUTIONS.get(distribution_id)
    if entry is None:
        raise StressStrengthError(
            f"'{distribution_id}' isn't a distribution the interference takes. Use one of: "
            f"{', '.join(fitting.DISTRIBUTIONS)}.")
    try:
        values = fitting.param_values(distribution_id, params)
        live = entry["dist"].from_params(values)
    except fitting.FitError as exc:
        raise StressStrengthError(str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - parameters that make no model
        raise StressStrengthError(
            f"Those parameters don't make a {entry['name']} distribution: check each is in range.") from exc
    names = list(getattr(entry["dist"], "parameter_names", []) or [])
    typed = [{"name": n, "value": float(v)} for n, v in zip(names, values)]
    return Side(label=f"{entry['name']} (typed in)", unit=canonical_unit(unit), model=live,
                distribution_id=distribution_id, params=typed)


def check_units(strength: Side, stress: Side) -> Optional[str]:
    """Refuse two different units; the note to show when one is unknown (None when both match)."""
    a, b = strength.unit, stress.unit
    if a and b and a.casefold() != b.casefold():
        raise StressStrengthError(
            f"The strength is in {unit_in_text(a)} and the stress in {unit_in_text(b)}: they must be in the "
            f"same unit. Pick a stress model fitted in {unit_in_text(a)}, or refit one of them so both are in "
            "one unit.")
    if not a or not b:
        missing = " and ".join(s for s, u in (("the strength", a), ("the stress", b)) if not u)
        return (f"No unit is saved for {missing}: check both models are in the same unit, or the answer "
                "is wrong.")
    return None


def _loads(n_loads: Any) -> int:
    try:
        n = int(n_loads)
    except (TypeError, ValueError):
        n = 0
    if n < 1 or n > MAX_LOADS or (isinstance(n_loads, float) and n_loads != n):
        raise StressStrengthError(f"Enter a whole number of loads from 1 to {MAX_LOADS:,}.")
    return n


def _point(strength: Side, stress: Side, n: int):
    import repyability

    try:
        return repyability.stress_strength(strength.model, stress.model, n_loads=n)
    except (TypeError, ValueError) as exc:
        raise StressStrengthError(
            f"These two models can't be set against each other: {exc}") from exc


def _chance(p: float) -> str:
    """A chance as a percentage with three significant figures of its smaller side (99.97%, never
    100.0%; 0.0275%), as the page's ``formatChanceSig``."""
    if p <= 0:
        return "0%"
    if p >= 1:
        return "100%"
    small = min(p, 1.0 - p) * 100
    decimals = min(12, max(0, 2 - math.floor(math.log10(small))))
    text = f"{p * 100:.{decimals}f}"
    return (text.rstrip("0").rstrip(".") if decimals else text) + "%"


def _one_in(p: float) -> Optional[str]:
    if not p or p <= 0 or p >= 0.5:
        return None
    return f"about 1 in {num(1.0 / p, 3)}"


def summary(n: int, reliability: float, failure: float, lower: Optional[float]) -> str:
    """The answer in words: the chance of surviving, its bound, then the chance of failing."""
    loads = "one load" if n == 1 else f"{n:,} loads in a row"
    bound = f" (at least {_chance(lower)}, {ONE_SIDED_WORDS})" if lower is not None else ""
    lead = f"A part survives {loads} with a chance of {_chance(reliability)}{bound}."
    odds = _one_in(failure)
    if n == 1:
        tail = f" It fails at {odds} loads." if odds else f" It fails at a load with a chance of {_chance(failure)}."
    else:
        tail = f" {_chance(failure)} of parts fail by then."
    return lead + tail


def answer(strength: Side, stress: Side, n_loads: Any = 1, n_draws: Optional[int] = None) -> dict:
    """``R = P(strength > stress)`` over ``n_loads`` loads, its 90% one-sided
    lower bound where both models have a fitted covariance, and the words."""
    import repyability

    n = _loads(n_loads)
    unit_note = check_units(strength, stress)
    point = _point(strength, stress, n)
    if n_draws is None:
        # Timed warm (the first call loads code): a fast pair takes ~0.2 ms, a slow quadrature ~20 ms,
        # each a decade from SLOW, so the same models get the same draws every time.
        started = time.perf_counter()
        _point(strength, stress, n)
        n_draws = FEW_DRAWS if time.perf_counter() - started > SLOW else DRAWS
    lower = bound_note = None
    try:
        bounded = repyability.stress_strength(strength.model, stress.model, n_loads=n, uncertainty="fit",
                                              n_draws=n_draws, confidence=TWO_SIDED, seed=SEED)
        lower = float(bounded.lower)
    except (TypeError, ValueError):
        no_cov = [s for s, side in (("strength", strength), ("stress", stress)) if _no_covariance(side.model)]
        which = " and ".join(no_cov) or "one of the models"
        bound_note = (f"No bound: the {which} has no fitted parameter uncertainty (typed in, from a library "
                      "record, or not fitted by maximum likelihood), so only the value is shown.")
    reliability, failure = float(point.reliability), float(point.failure_probability)
    out = {
        "strength": strength.brief(),
        "stress": stress.brief(),
        "unit": strength.unit or stress.unit,
        "n_loads": n,
        "reliability": reliability,
        "failure_probability": failure,
        "reliability_index": float(point.reliability_index),
        "method": point.method,
        "bound": None if lower is None else {
            "reliability_lower": lower,
            "failure_upper": min(1.0, max(0.0, 1.0 - lower)),
            "level": LEVEL, "side": "one-sided", "n_draws": n_draws, "seed": SEED,
        },
        "summary": summary(n, reliability, failure, lower),
    }
    if bound_note:
        out["bound_note"] = bound_note
    if unit_note:
        out["unit_note"] = unit_note
    return out


def _no_covariance(model) -> bool:
    """True when ``model`` has no fitted parameter covariance (RePyability's draws need one)."""
    try:
        cov = model.covariance()
    except Exception:  # noqa: BLE001 - no covariance at all
        return True
    return cov is None


# ---- Download as Python ---------------------------------------------------------------------

def _side_lines(var: str, side: Side) -> list[str]:
    if side.model_id:
        text = json.dumps(side.model.to_dict(), sort_keys=True).replace("\\", "\\\\").replace("'''", "\\'\\'\\'")
        return [f"# {side.label}: the saved model as Reliafy holds it (SurPyval's to_dict).",
                f"{var} = surpyval.from_dict(json.loads('''{text}'''))"]
    dist = fitting.DISTRIBUTIONS[side.distribution_id]["dist"].__name__
    values = ", ".join(px.num(p["value"]) for p in side.params)
    return [f"# {side.label}: typed in as its parameters.", f"{var} = surpyval.{dist}.from_params([{values}])"]


def export_python(strength: Side, stress: Side, n_loads: Any = 1) -> tuple[str, str]:
    """``(filename, source)``: a script that rebuilds both models and prints
    the interference numbers the Calculator shows, with RePyability."""
    out = answer(strength, stress, n_loads)
    n = out["n_loads"]
    unit = out["unit"]
    notes = ["Strength and stress must be in the same unit; RePyability doesn't check."]
    head = px.header("Stress-strength interference",
                     "the chance a part's strength beats the stress it sees, with RePyability.",
                     notes=notes, unit="", needs_repyability=True,
                     lead=("Exported from Reliafy. It rebuilds the two models the app used and works out",
                           "the interference with the same RePyability call, printing the numbers the",
                           "Calculator shows."))
    code = [
        *_side_lines("strength", strength),
        *_side_lines("stress", stress),
        "",
        f"N_LOADS = {n}",
        "result = repyability.stress_strength(strength, stress, n_loads=N_LOADS)",
    ]
    label = "Reliability, one load" if n == 1 else f"Reliability, {n} loads"
    fail = "Chance of failing, one load" if n == 1 else f"Chance of failing, {n} loads"
    if out["bound"]:
        b = out["bound"]
        code += [
            "# The 90% one-sided lower bound on R: the lower end of RePyability's 80% two-sided",
            "# interval over draws of both models' fitted parameters.",
            f"bounded = repyability.stress_strength(strength, stress, n_loads=N_LOADS, uncertainty=\"fit\",",
            f"                                      n_draws={b['n_draws']}, confidence={px.num(TWO_SIDED)}, "
            f"seed={b['seed']})",
            "",
            f'print_bound("{label}", result.reliability, bounded.lower, "lower")',
            f'print_bound("{fail}", result.failure_probability, 1 - bounded.lower, "upper")',
        ]
    else:
        code += ["", f'print_value("{label}", result.reliability)',
                 f'print_value("{fail}", result.failure_probability)']
    code += ['print(f"How: {result.method}")']
    if unit:
        code.insert(0, f"# Both models are in {unit_in_text(unit)}.")
    source = px.assemble(
        head,
        ["import json", "", "import numpy as np", "import repyability", "import surpyval", ""],
        px.PRINT_HELPERS,
        ["", ""],
        code,
    )
    return px.filename(f"{strength.label} vs {stress.label} stress-strength", "stress_strength"), source
