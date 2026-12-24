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
from dataclasses import dataclass, field, replace
from typing import Any, Optional

import numpy as np

from backend import fitting
from backend.levels import LEVEL, ONE_SIDED_WORDS
from backend.services import python_export as px
from backend.services.report_facts import num
from backend.units import canonical_unit, unit_in_text
from backend.optional import left_out

#: The model kinds that are one distribution of a value (what the interference takes).
KINDS = ("distribution", "flexible")
#: RePyability's two-sided confidence whose lower end is the 90% one-sided lower bound.
TWO_SIDED = 1.0 - 2.0 * (1.0 - LEVEL)
#: The draws of both models' parameters behind the bound: fewer where one answer takes a lot of
#: working out (:func:`_draws_for`), so the page doesn't keep people waiting.
DRAWS, FEW_DRAWS = 1000, 300
#: The distributions (SurPyval's names) whose quantiles are a formula, so quick to ask for.
QUICK = frozenset(("Weibull", "Exponential", "Normal", "LogNormal", "LogLogistic", "Gumbel", "GumbelLEV", "Logistic",
                   "Rayleigh", "Uniform"))
#: An answer that asks two QUICK models for more values than this takes FEW_DRAWS. Pairs ask for under
#: 12,000 (about 1 ms) or over 20,000 (about 10 ms).
MOST_VALUES = 16_000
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


class _Counted:
    """A model that counts the values it's asked for."""

    def __init__(self, model: Any):
        self._model, self.values = model, 0

    def __getattr__(self, name: str) -> Any:
        found = getattr(self._model, name)
        if name not in ("sf", "ff", "qf"):
            return found

        def ask(x, *args, **kwargs):
            self.values += np.size(x)
            return found(x, *args, **kwargs)
        return ask


def _draws_for(strength: Side, stress: Side, n: int) -> int:
    """How many draws the bound of this pair takes. It goes by the models and the values one answer asks
    them for, never by how long that took: a busy server would then draw fewer, and the same two models
    show another bound."""
    if any(getattr(getattr(side.model, "dist", None), "name", None) not in QUICK for side in (strength, stress)):
        return FEW_DRAWS
    counted = [replace(side, model=_Counted(side.model)) for side in (strength, stress)]
    _point(counted[0], counted[1], n)
    return DRAWS if sum(side.model.values for side in counted) <= MOST_VALUES else FEW_DRAWS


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
        n_draws = _draws_for(strength, stress, n)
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
        left_out("stress_strength._no_covariance")
        return True
    return cov is None


# ---- A strength that changes with age ------------------------------------------------------
#
# Coupons pulled at a few ages give the strength's model at each (fitted, or typed in from the
# test report); the stress doesn't change. Between two ages each parameter runs on a straight
# line (no law of decay is assumed: the ages' models are the data), and RePyability's
# stress_strength_over_time gives R(t) = P(strength at age t > stress) at any age in the range.
# It is the chance a part of that age survives one load (or n in a row), not the chance it
# survives from new to that age. Nothing is assumed beyond the last age, so nothing is answered
# outside the range. The age at which the chance of failing reaches a target is the root of
# 1 - R(t) = target, found on a fine grid and then by bisection (brentq).

#: The most ages in the table.
MAX_AGES = 20
#: Grid points across the ages' range for the first crossing of the target.
GRID = 201
#: The age's tolerance in the search (in the ages' unit).
AGE_TOL = 1e-6


@dataclass
class AgedSide:
    """The strength's model at one age."""

    age: float
    side: Side


def _check_aged(rows: list) -> list:
    """The ages sorted, each a parametric model of one distribution with no offset or shares."""
    if not isinstance(rows, list) or len(rows) < 2:
        raise StressStrengthError("Give the strength at two ages or more (for example new and 5 years).")
    if len(rows) > MAX_AGES:
        raise StressStrengthError(f"Give at most {MAX_AGES} ages.")
    ages = [r.age for r in rows]
    if any(not math.isfinite(a) or a < 0 for a in ages):
        raise StressStrengthError("Each age must be a number, 0 or more.")
    if len(set(ages)) != len(ages):
        raise StressStrengthError("Each age can appear once: two rows have the same age.")
    rows = sorted(rows, key=lambda r: r.age)
    dists = set()
    for r in rows:
        model = r.side.model
        dist = getattr(model, "dist", None)
        if dist is None or getattr(model, "params", None) is None:
            raise StressStrengthError(
                f"The strength at age {num(r.age, 4)} isn't a parametric distribution, so its parameters "
                "can't be drawn on straight lines between ages. Pick a model fitted with one distribution.")
        if _has_extras(model):
            raise StressStrengthError(
                f"The strength at age {num(r.age, 4)} has an offset or a limited-failure share, which the "
                "ages' straight lines don't carry. Pick a model with neither.")
        dists.add(dist.name)
    if len(dists) > 1:
        raise StressStrengthError(
            "Every age's strength must use the same distribution, so its parameters can run on straight "
            f"lines between them; these use {', '.join(sorted(dists))}.")
    return rows


def _has_extras(model) -> bool:
    for name, plain in (("gamma", 0.0), ("f0", 0.0), ("lfp_p", 1.0)):
        try:
            value = float(getattr(model, name, plain))
        except Exception:  # noqa: BLE001 - a model with no such share
            left_out("stress_strength._has_extras")
            continue
        if value != plain:
            return True
    return False


def strength_at_age(rows: list):
    """A function of an age giving the strength's model there: each parameter on straight lines
    between the ages (``rows`` sorted, as ``_check_aged`` gives them)."""
    ages = [r.age for r in rows]
    table = np.array([np.asarray(r.side.model.params, dtype=float) for r in rows])
    dist = rows[0].side.model.dist

    def at(t: float):
        return dist.from_params([float(np.interp(t, ages, table[:, j])) for j in range(table.shape[1])])

    return at


def _crossing(strength_at, stress, lo: float, hi: float, n: int, target: float) -> tuple:
    """``(age, where)``: the first age in ``[lo, hi]`` at which the chance of failing reaches
    ``target`` and where it is: "between", "by_first" (already at the first age) or
    "not_reached" (age None)."""
    from scipy.optimize import brentq

    from backend.services import repy_compat

    grid = np.linspace(lo, hi, GRID)
    q = np.asarray(repy_compat.stress_strength_over_time(strength_at, stress, grid, n_loads=n)
                   .failure_probability, dtype=float)
    over = np.nonzero(q >= target)[0]
    if over.size == 0:
        return None, "not_reached"
    i = int(over[0])
    if i == 0:
        return float(lo), "by_first"

    def gap(t: float) -> float:
        one = repy_compat.stress_strength_over_time(strength_at, stress, [t], n_loads=n)
        return float(one.failure_probability[0]) - target

    return float(brentq(gap, float(grid[i - 1]), float(grid[i]), xtol=AGE_TOL)), "between"


def _target(value: Any) -> float:
    try:
        q = float(value)
    except (TypeError, ValueError):
        q = float("nan")
    if not (0.0 < q < 1.0):
        raise StressStrengthError("Enter the chance of failing to find the age of as a percentage above 0 "
                                  "and below 100, e.g. 1 for 1 in 100.")
    return q


def answer_over_age(rows: list, stress: Side, n_loads: Any = 1, target_failure: Any = 0.01,
                    age_unit: str = "") -> dict:
    """The interference at each age in ``rows`` (``AgedSide``s: the strength's model at that age)
    against ``stress``, and the age in their range at which the chance of failing reaches
    ``target_failure``. No bound: the ages' parameter uncertainty isn't carried between them."""
    from backend.services import repy_compat

    n = _loads(n_loads)
    target = _target(target_failure)
    rows = _check_aged(rows)
    unit_note = None
    for r in rows:
        unit_note = check_units(r.side, stress) or unit_note
    strength_at = strength_at_age(rows)
    ages = [r.age for r in rows]
    try:
        curve = repy_compat.stress_strength_over_time(strength_at, stress.model, ages, n_loads=n)
        age, where = _crossing(strength_at, stress.model, ages[0], ages[-1], n, target)
    except (TypeError, ValueError) as exc:
        raise StressStrengthError(f"These models can't be set against each other: {exc}") from exc
    age_unit = (age_unit or "").strip()[:24]
    out = {
        "mode": "over_age",
        "strength_by_age": [{"age": r.age, **r.side.brief()} for r in rows],
        "stress": stress.brief(),
        "unit": rows[0].side.unit or stress.unit,
        "age_unit": age_unit,
        "n_loads": n,
        "by_age": [{"age": a, "reliability": float(rv), "failure_probability": float(qv)}
                   for a, rv, qv in zip(ages, curve.reliability, curve.failure_probability)],
        "target_failure": target,
        "target_age": age,
        "target_where": where,
        "method": curve.method,
        "interpolation": "Each parameter on a straight line between the ages; nothing assumed outside them.",
        "bound": None,
        "bound_note": "No bound: the uncertainty in each age's parameters isn't carried between ages, so only "
                      "the values are shown.",
    }
    if unit_note:
        out["unit_note"] = unit_note
    return out


def export_python_over_age(rows: list, stress: Side, n_loads: Any = 1, target_failure: Any = 0.01,
                           age_unit: str = "") -> tuple[str, str]:
    """``(filename, source)``: a script that rebuilds each age's strength and the stress and prints
    the figures the Calculator shows for a strength that changes with age."""
    out = answer_over_age(rows, stress, n_loads, target_failure, age_unit)
    rows = _check_aged(rows)
    n, unit, au = out["n_loads"], out["unit"], out["age_unit"]
    head = px.header("Stress-strength over age",
                     "the chance a part of each age fails at a load, as its strength changes with age, with "
                     "RePyability.",
                     notes=["Strength and stress must be in the same unit; RePyability doesn't check.",
                            "Each parameter runs on a straight line between the ages; nothing is assumed "
                            "outside them."],
                     unit="", needs_repyability=True,
                     lead=("Exported from Reliafy. It rebuilds the models the app used and works out the",
                           "interference at each age with the same RePyability call, printing the numbers",
                           "the Calculator shows."))
    code = [f"# Both sides are in {unit_in_text(unit)}." if unit else "# Strength and stress share one unit.",
            *_side_lines("stress", stress), "", "# The strength at each age."]
    ages = []
    for i, r in enumerate(rows):
        code += _side_lines(f"strength_{i}", r.side)
        ages.append(f"({px.num(r.age)}, strength_{i})")
    code += [
        f"AGED = [{', '.join(ages)}]",
        "AGES = [age for age, _ in AGED]",
        "TABLE = np.array([np.asarray(model.params, dtype=float) for _, model in AGED])",
        "DIST = AGED[0][1].dist",
        "",
        "",
        "def strength_at(t):",
        '    """The strength at age t: each parameter on a straight line between the ages."""',
        "    return DIST.from_params([float(np.interp(t, AGES, TABLE[:, j])) for j in range(TABLE.shape[1])])",
        "",
        "",
        f"N_LOADS = {n}",
        f"TARGET = {px.num(out['target_failure'])}  # the chance of failing to find the age of",
        "curve = repyability.stress_strength_over_time(strength_at, stress, AGES, n_loads=N_LOADS)",
        "loads = 'one load' if N_LOADS == 1 else f'{N_LOADS} loads'",
        "for age, q in zip(AGES, curve.failure_probability):",
        "    print_value(f'Chance of failing {loads}, age {fmt(age)}', q)",
        "",
        "# The first age at which the chance of failing reaches TARGET: a fine grid, then brentq.",
        f"grid = np.linspace(AGES[0], AGES[-1], {GRID})",
        "q = np.asarray(repyability.stress_strength_over_time(strength_at, stress, grid, n_loads=N_LOADS)"
        ".failure_probability)",
        "over = np.nonzero(q >= TARGET)[0]",
        "if over.size == 0:",
        "    print('Not reached by the last age.')",
        "elif over[0] == 0:",
        "    print_value('Age reached by', AGES[0])",
        "else:",
        "    def gap(t):",
        "        return float(repyability.stress_strength_over_time(strength_at, stress, [t], n_loads=N_LOADS)"
        ".failure_probability[0]) - TARGET",
        "",
        f"    print_value('Age at the target', brentq(gap, grid[over[0] - 1], grid[over[0]], xtol={AGE_TOL!r})"
        f"{', ' + repr(au) if au else ''})",
    ]
    source = px.assemble(
        head,
        ["import json", "", "import numpy as np", "import repyability", "import surpyval",
         "from scipy.optimize import brentq", ""],
        px.PRINT_HELPERS,
        ["", ""],
        code,
    )
    return px.filename(f"{stress.label} stress-strength over age", "stress_strength_over_age"), source


# ---- Download as Python ---------------------------------------------------------------------

def _side_lines(var: str, side: Side) -> list[str]:
    if side.model_id:
        text = json.dumps(side.model.to_dict(), sort_keys=True).replace("\\", "\\\\").replace("'''", "\\'\\'\\'")
        return [f"# {side.label}: the saved model as Reliafy holds it (SurPyval's to_dict).",
                f"{var} = surpyval.from_dict(json.loads('''{text}'''))"]
    dist = fitting.DISTRIBUTIONS[side.distribution_id]["dist"].name  # SurPyval's name: surpyval.<name>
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
            "bounded = repyability.stress_strength(strength, stress, n_loads=N_LOADS, uncertainty=\"fit\",",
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
