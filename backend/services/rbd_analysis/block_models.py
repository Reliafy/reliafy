"""A block's own model: which blocks need one, the wrappers that give every kind of model
the same face (reduced groups, covariates, stress, phases, condition-based, Bayesian), and how one is built
from the block's data.
"""

from __future__ import annotations

import weakref
from typing import Any, Optional

import numpy as np
import pandas as pd

from backend.services.repy_compat import OwnLife
from backend.fitting import DISTRIBUTIONS, FitError, param_values, surpyval_extras
from backend.services import model_units, rbd_one_shot, rbd_wear
from backend.units import normalize_unit, singular_unit, unit_in_text
from repyability.rbd.helper_classes import PerfectReliability
from repyability import LoadSharingModel
from repyability.utils.wrappers import conditional_survival

from backend.services.rbd_analysis.common import AnalysisError, _DIAGRAM_UNIT, _MTTF_SAMPLES, _as_of_now, unwrap_now
from backend.optional import left_out


#: Block types whose life is a non-repairable model on the block itself.
_MODEL_BLOCKS = ("component", "series", "parallel", "standby")


#: The life "Make an RBD from this structure" used to invent for a position with no model (MTTF
#: 1,000 h, flagged placeholder). Diagrams made before it stopped still hold it: it counts as no model.
_DERIVED_PLACEHOLDER = ("exponential", 0.001)


def _invented(model: dict, data: dict) -> bool:
    """A placeholder life made up for a block with no model when a diagram was built from the tree
    (not one a user or the assistant chose as a starting point, which says so on the block)."""
    if not model.get("placeholder"):
        return False
    if str(data.get("model_source") or "").startswith("A placeholder"):
        return True
    params = model.get("params") or []
    return (model.get("distribution_id"), params[0].get("value") if len(params) == 1 and isinstance(
        params[0], dict) else None) == _DERIVED_PLACEHOLDER and not model.get("source")


def _lacks_model(model, data: dict) -> bool:
    """No life model, or only the life invented when the diagram was built from the tree."""
    return not isinstance(model, dict) or not model or _invented(model, data)


def blocks_needing_models(graph: dict) -> list[dict]:
    """The blocks with no life model of their own (or only a life invented for them when the diagram was
    built from the tree): ``[{id, label}]``.
    A block pinned working or failed (Status) needs none, nor a linked copy of another block. While
    any block is listed, no system figure is worked out: a made-up life is never put in its place."""
    from backend.services import rbd_repeats

    out = []
    for node in (graph or {}).get("nodes") or []:
        if not isinstance(node, dict) or node.get("type") not in _MODEL_BLOCKS:
            continue
        data = node.get("data") or {}
        if data.get("state") in ("working", "failed") or rbd_repeats.repeat_of(node) is not None:
            continue
        if isinstance(data.get("rbd"), dict) and data["rbd"].get("id"):
            continue  # a sub-system: its own blocks answer for it
        models = _unit_models(data) if node.get("type") == "standby" else [data.get("model")]
        if not models or any(_lacks_model(m, data) for m in models):
            out.append({"id": node.get("id"), "label": data.get("label") or node.get("id")})
    return out


def needs_models_message(blocks: list[dict]) -> str:
    """What a diagram with blocks on no life model says, naming every one."""
    names = ", ".join(str(b["label"]) for b in blocks)
    one = len(blocks) == 1
    return (f"{'This block needs' if one else 'These blocks need'} a life model before the system can be "
            f"worked out: {names}. Give {'it' if one else 'each one'} a model, or mark a block that never "
            "fails (a frame, a pipe) as Working under Status.")


class NeedsModels(AnalysisError):
    """A diagram whose blocks need life models first (``blocks``: [{id, label}])."""

    def __init__(self, blocks: list[dict]):
        super().__init__(needs_models_message(blocks))
        self.blocks = blocks


def require_models(graph: dict) -> None:
    """Refuse a diagram with any block on no life model (:func:`blocks_needing_models`)."""
    blocks = blocks_needing_models(graph)
    if blocks:
        raise NeedsModels(blocks)


class _DistName:
    """Minimal stand-in for a SurPyval ``model.dist`` so RePyability's
    fixed-probability check (``model.dist.name``) works on reduced blocks."""

    def __init__(self, name: str):
        self.name = name


class _ReducedModel(OwnLife):
    """An equivalent reliability for a series or parallel arrangement of
    independent models.

    * ``series``   — all units must survive: ``R = prod(R_i)``.
    * ``parallel`` — at least one must survive: ``R = 1 - prod(1 - R_i)``.

    Exposes the ``sf``/``ff``/``random``/``mean`` surface RePyability uses for
    analytic system probability and Monte-Carlo MTTF.
    """

    def __init__(self, models: list, kind: str):
        if not models:
            raise AnalysisError("A redundancy block needs at least one model.")
        self.models = list(models)
        self.kind = kind
        self.dist = _DistName(f"{kind.capitalize()}Block")

    def sf(self, x) -> np.ndarray:
        x = np.asarray(x, dtype=float)
        # n identical units are one model object: work it out once (a Bayesian update's posterior
        # predictive is a mixture over its posterior, costly to evaluate).
        once: dict = {}
        for m in self.models:
            if id(m) not in once:
                once[id(m)] = np.asarray(m.sf(x), dtype=float)
        sfs = [once[id(m)] for m in self.models]
        if self.kind == "series":
            out = np.ones_like(sfs[0])
            for s in sfs:
                out = out * s
            return out
        out = np.ones_like(sfs[0])
        for s in sfs:
            out = out * (1.0 - s)
        return 1.0 - out

    def ff(self, x) -> np.ndarray:
        return 1.0 - self.sf(x)

    def cs(self, x, X) -> np.ndarray:
        return conditional_survival(self, x, X)

    def random(self, size) -> np.ndarray:
        draws = np.vstack(
            [np.asarray(m.random(size), dtype=float) for m in self.models]
        )
        # Series fails at the first unit failure; parallel at the last.
        return draws.min(axis=0) if self.kind == "series" else draws.max(axis=0)

    def mean(self, mc_samples: int = _MTTF_SAMPLES) -> float:
        return float(self.random(mc_samples).mean())


class _PHModel(OwnLife):
    """Reliability of a node backed by a fitted proportional-hazards (or other
    covariate/regression) model, evaluated at a fixed set of covariate values.

    ``Z`` is a one-row DataFrame of the model's raw covariates. The fitted
    SurPyval regression model exposes ``sf(x, Z)``, which is closed form given
    the covariates, so a PH node is still analytically solvable.
    """

    def __init__(self, model, Z, name: str, hi: Optional[float] = None):
        self.model = model
        self.Z = Z
        self.dist = _DistName(name or "Proportional hazards")
        self._hi = hi

    def sf(self, x) -> np.ndarray:
        x = np.atleast_1d(np.asarray(x, dtype=float))
        with np.errstate(all="ignore"):
            return np.asarray(self.model.sf(x, self.Z), dtype=float)

    def ff(self, x) -> np.ndarray:
        return 1.0 - self.sf(x)

    def cs(self, x, X) -> np.ndarray:
        return conditional_survival(self, x, X)


def repairable_life(life, label: str):
    """``life`` as a repairable block's (RePyability's ``NonRepairable``) takes it. A PH block's
    life is the fitted regression at its covariates, ``regression.at(Z)``: the same survival curve
    the non-repairable analysis reads from :class:`_PHModel`, as the SurPyval object RePyability
    knows (it refuses a wrapper of ours). One read on another unit's clock has no such object, so
    it is refused, saying what to do; nothing is made up for it."""
    if isinstance(life, _PHModel):
        try:
            return life.model.at(life.Z)
        except Exception as exc:  # a fit from before .at, or covariates it won't take
            raise AnalysisError(f"“{label}”: its proportional-hazards model can't be used in a repairable "
                                f"diagram ({exc}). Refit the model, or use it in a non-repairable diagram.") from exc
    if isinstance(life, model_units.TimeScaled) and isinstance(life.model, _PHModel):
        raise AnalysisError(f"“{label}”: its proportional-hazards model is in another time unit, and a repairable "
                            "diagram takes one only in the diagram's own unit. Set the diagram's unit to the "
                            "model's, or refit the model in the diagram's unit.")
    return life


def _ph_reliability(model: dict, where: str, resolve_model, cov_values):
    """Build a :class:`_PHModel` for a node that references a saved regression
    model, evaluated at ``cov_values`` (falling back to the model's defaults)."""
    model_id = model.get("modelId") or model.get("model_id")
    if not model_id:
        raise AnalysisError(f"{where}: no proportional-hazards model selected.")
    if resolve_model is None:
        # Structural context (validation): the fitted model isn't needed and a
        # PH node is analytic, so stand in with a perfectly-reliable node.
        return PerfectReliability
    entry = resolve_model(model_id)
    if not entry:
        raise AnalysisError(
            f"{where}: saved model not found — re-fit it or pick another."
        )
    if getattr(cov_values, "schedules", None):  # #52: along its covariate schedule
        from backend.services import rbd_tvc

        return rbd_tvc.node(entry, cov_values, where)
    fitted = entry["model"]
    fields = entry.get("fields") or []
    row: dict = {}
    for field in fields:
        value = (cov_values or {}).get(field["name"], field.get("default"))
        if field.get("type") == "number":
            try:
                value = float(value)
            except (TypeError, ValueError):
                value = float(field.get("default") or 0.0)
        else:
            value = str(value)
        row[field["name"]] = [value]
    Z = pd.DataFrame(row) if row else None
    grid = entry.get("grid")
    hi = float(grid[-1]) if grid is not None and len(grid) else None
    name = model.get("distribution") or "Proportional hazards"
    try:
        return _PHModel(fitted, Z, name, hi)
    except Exception as exc:
        raise AnalysisError(f"{where}: {exc}") from exc


class _ALTStress(OwnLife):
    """A block on a saved accelerated life model at one set of stresses (fixed at its position or
    set in the RBD): the model's reliability at that stress, closed form like a PH node."""

    def __init__(self, model, Z, name: str, scale: float = 1.0):
        self.model = model
        self.Z = np.atleast_2d(np.asarray(Z, dtype=float))
        self.dist = _DistName(name or "Accelerated life")
        self.scale = scale  # model time units per diagram time unit

    def sf(self, x) -> np.ndarray:
        x = np.atleast_1d(np.asarray(x, dtype=float)) * self.scale
        with np.errstate(all="ignore"):
            return np.clip(np.asarray(self.model.sf(x, np.repeat(self.Z, x.size, axis=0)), dtype=float).ravel(), 0, 1)

    def ff(self, x) -> np.ndarray:
        return 1.0 - self.sf(x)

    def cs(self, x, X) -> np.ndarray:
        return conditional_survival(self, x, X)


class _ALTSteps(OwnLife):
    """A block on a saved accelerated life model whose stresses change at set times of the
    diagram's clock (a mission's phases, rbd_missions.py): RePyability's regression node along a
    SurPyval step schedule, so its life follows Nelson's cumulative exposure, the wear done at one
    stress carried into the next."""

    def __init__(self, model, times, rows, name: str, scale: float = 1.0):
        from repyability import RegressionNode
        from surpyval import StepSchedule

        self.scale = scale  # model time units per diagram time unit
        self.dist = _DistName(name or "Accelerated life")
        schedule = StepSchedule.from_changepoints([float(t) * scale for t in times],
                                                  np.atleast_2d(np.asarray(rows, dtype=float)))
        self.node = RegressionNode(model, schedule=schedule)

    def sf(self, x) -> np.ndarray:
        x = np.atleast_1d(np.asarray(x, dtype=float)) * self.scale
        with np.errstate(all="ignore"):
            return np.clip(np.asarray(self.node.sf(x), dtype=float).ravel(), 0, 1)

    def ff(self, x) -> np.ndarray:
        return 1.0 - self.sf(x)

    def random(self, size) -> np.ndarray:
        return np.asarray(self.node.random(size), dtype=float) / self.scale

    def cs(self, x, X) -> np.ndarray:
        return conditional_survival(self, x, X)


class _PhaseRates(OwnLife):
    """A constant failure rate that changes at set times of the diagram's clock (an NSWC-11
    covariate model under a mission's phases, rbd_missions.py): its cumulative hazard is the sum
    of each rate times the time spent at it, so R(t) = exp(-Σ λᵢ·Δtᵢ). The last rate holds on."""

    def __init__(self, starts, rates, name: str = "Exponential"):
        self.starts = np.asarray(starts, dtype=float)
        self.rates = np.asarray(rates, dtype=float)
        self.dist = _DistName(name)
        # The cumulative hazard at each step's start.
        widths = np.diff(self.starts)
        self.H0 = np.concatenate([[0.0], np.cumsum(self.rates[:-1] * widths)])

    def _H(self, x) -> np.ndarray:
        x = np.atleast_1d(np.asarray(x, dtype=float))
        i = np.clip(np.searchsorted(self.starts, x, side="right") - 1, 0, len(self.starts) - 1)
        return self.H0[i] + self.rates[i] * np.maximum(x - self.starts[i], 0.0)

    def sf(self, x) -> np.ndarray:
        return np.exp(-self._H(x))

    def ff(self, x) -> np.ndarray:
        return -np.expm1(-self._H(x))

    def hf(self, x) -> np.ndarray:
        x = np.atleast_1d(np.asarray(x, dtype=float))
        i = np.clip(np.searchsorted(self.starts, x, side="right") - 1, 0, len(self.starts) - 1)
        return self.rates[i]

    def random(self, size) -> np.ndarray:
        # Inverse of the cumulative hazard at an exponential(1) draw.
        e = np.random.standard_exponential(size)
        i = np.clip(np.searchsorted(self.H0, e, side="right") - 1, 0, len(self.H0) - 1)
        rate = self.rates[i]
        with np.errstate(divide="ignore", invalid="ignore"):
            t = self.starts[i] + np.where(rate > 0, (e - self.H0[i]) / np.where(rate > 0, rate, 1.0), np.inf)
        return t

    def cs(self, x, X) -> np.ndarray:
        return conditional_survival(self, x, X)


def _phase_rates_reliability(model: dict, where: str):
    """``kind: phase_rates`` — {steps: [{t, rate}]} from time 0, the rate per diagram time unit."""
    steps = model.get("steps") or []
    try:
        starts = [float(s["t"]) for s in steps]
        rates = [float(s["rate"]) for s in steps]
    except (KeyError, TypeError, ValueError):
        raise AnalysisError(f"{where}: its rates by phase can't be read.") from None
    if not steps or starts[0] != 0 or any(b < a for a, b in zip(starts, starts[1:])) or \
            any(not np.isfinite(r) or r < 0 for r in rates):
        raise AnalysisError(f"{where}: its rates by phase can't be read.")
    return _PhaseRates(starts, rates, model.get("name") or "Exponential")


def _alt_stress_reliability(model: dict, where: str, resolve_model):
    """An accelerated life model at the block's stress (``kind: alt_stress``); with ``steps``
    ([{t, stress}] from time 0) its stresses change at those times (a mission's phases)."""
    if resolve_model is None:
        return PerfectReliability
    entry = resolve_model(f"alt:{model.get('model_id')}")
    if not entry:
        raise AnalysisError(f"{where}: its accelerated life model wasn't found (deleted?).")
    from backend.services.covariate_binding import BindingError, _hours_per

    try:
        scale = _hours_per(model.get("diagram_unit") or "hours") / _hours_per(entry.get("unit") or "hours")
    except BindingError as exc:
        raise AnalysisError(f"{where}: {exc}") from None
    steps = model.get("steps") or []
    try:
        if len(steps) > 1:
            node = _ALTSteps(entry["model"], [s["t"] for s in steps], [s["stress"] for s in steps],
                             entry.get("name") or "Accelerated life", scale)
            from backend.services import rbd_tvc

            # How the changing stress is applied, beside a mission's answer (rbd_tvc.info_of).
            node.schedule_info = {"label": where, "held": [],
                                  "method": rbd_tvc.method_words(entry["model"], ["stress"], kind="accelerated_life")}
            return node
        return _ALTStress(entry["model"], model.get("stress") or [], entry.get("name") or "Accelerated life", scale)
    except Exception as exc:  # noqa: BLE001 - a stress row the model can't take
        raise AnalysisError(f"{where}: {exc}") from None


#: Why a repairable diagram (or a block of several units) takes no
#: condition-based block, for the user.
JOINT_REPAIRABLE = (
    "{where} is a condition-based block: one unit in service now, given its readings. A repairable diagram "
    "replaces a failed unit with a new one, which has none of those readings, so the block needs the life of "
    "the units that replace it: give it a life distribution fitted to the population's lives, then judge the "
    "unit in service now by its readings under Calculator › As of now (Condition and life).")
JOINT_ONE_UNIT = (
    "{where} is a condition-based block: one unit given its own readings. Use it as a single component "
    "block (one per unit, each with its own readings), not as a block of several units or a standby group.")


def is_joint(model) -> bool:
    return isinstance(model, dict) and model.get("kind") == "joint"


def joint_unit_inputs(model: dict, entry: dict, where: str) -> dict:
    """The block's unit as ``{"age", "covariates", "markers"}``: a fitted
    running unit (``joint_unit: {"id"}``) or one entered on the block
    (``{"age", "markers": [[age, value], ...], "covariates": {...}}``)."""
    unit = model.get("joint_unit")
    if not isinstance(unit, dict) or not unit:
        raise AnalysisError(f"{where}: pick the unit this block is: a running unit of the model, or enter its "
                            "age, readings and covariates.")
    if unit.get("id") not in (None, ""):
        inp = (entry.get("units") or {}).get(str(unit["id"]))
        if inp is None:
            raise AnalysisError(f"{where}: unit {unit['id']!r} isn't a running unit of model "
                                f"{entry.get('name') or ''!r} (refitted since?). Pick another.")
        return inp
    try:
        age = float(unit.get("age"))
    except (TypeError, ValueError):
        raise AnalysisError(f"{where}: give the unit's age now (since new).") from None
    markers = unit.get("markers") or []
    if isinstance(markers, dict):
        markers = [[a, v] for a, v in markers.items()]
    return {"age": age, "covariates": unit.get("covariates") or {}, "markers": markers}


def reading_notes(reliabilities: dict) -> list:
    """What each condition-based block is conditioned on (its readings, and whether they're out of date)."""
    return [m.reading_note for m in reliabilities.values() if getattr(m, "reading_note", None)]


def joint_reading_note(label: str, inp: dict, unit=None) -> str:
    """What a condition-based block is conditioned on, and whether its latest reading is out of date:
    its readings up to their last age, against the unit's age now."""
    u = f" {unit_in_text(unit)}" if unit else ""
    try:
        age = float(inp.get("age"))
    except (TypeError, ValueError):
        age = None
    marks = []
    for m in inp.get("markers") or []:
        try:
            marks.append((float(m[0]), float(m[1])))
        except (TypeError, ValueError, IndexError):
            continue
    if not marks:
        at = "" if age is None else f" ({age:g}{u})"
        return f"{label}: no readings, so it is judged by its age{at} and covariates alone."
    last_age, last_value = max(marks)
    if age is None or age - last_age <= 1e-9:
        return f"{label}: from its readings up to its age now ({last_age:g}{u}; latest {last_value:g})."
    return (f"{label}: its latest reading ({last_value:g}) is {age - last_age:g}{u} old, taken at {last_age:g}{u}, and "
            f"it is {age:g}{u} now. Its condition since is projected from its readings' trend by the condition and "
            "life model, not measured: take a new reading to judge it on its condition today.")


def _joint_reliability(model: dict, where: str, resolve_model):
    """A condition-based block: one unit of a saved joint model, given its
    readings (RePyability's ``JointNode``): at mission time ``t`` its
    reliability is ``pred.sf(age + t)``, already conditioned on the unit
    having reached its age."""
    model_id = model.get("modelId") or model.get("model_id")
    if not model_id:
        raise AnalysisError(f"{where}: no condition-based model selected.")
    if resolve_model is None:
        # Structural context (validation): stand in with a perfect node.
        return PerfectReliability
    entry = resolve_model(model_id)
    if not entry:
        raise AnalysisError(f"{where}: saved model not found — re-fit it or pick another.")
    if entry.get("kind") != "joint":
        raise AnalysisError(f"{where}: the saved model isn't a condition-based (joint) model.")
    from repyability import JointNode

    from backend import joint as joint_fit

    inp = joint_unit_inputs(model, entry, where)
    try:
        pred = joint_fit.predict(entry["model"], inp.get("covariates"), inp.get("markers"), inp.get("age"))
        node = JointNode(pred)
        node.reading_note = joint_reading_note(where, inp, model.get("unit") or entry.get("unit"))
        return _as_of_now(node, where, "judged on its unit's readings")
    except (FitError, TypeError, ValueError) as exc:
        raise AnalysisError(f"{where}: {exc}") from None


def nonparametric_message(model: dict, where: str) -> str:
    """Why a block on a non-parametric model can't be analysed, and what to do."""
    what = model.get("distribution") or model.get("name") or "an empirical estimate"
    return (f"{where} uses a non-parametric model ({what}), which an RBD block can't take: "
            "fit a parametric distribution (Weibull, say) to the same data and use it for this block.")


def _nonparametric_reliability(model: dict, where: str, resolve_model):
    """A non-parametric (KM/NA/Turnbull) node: refused. RePyability 0.12
    refuses a non-parametric node in a diagram, so the user is told to fit a
    parametric distribution instead — in validation too, so a diagram that
    already holds one loads and says so rather than failing later."""
    raise AnalysisError(nonparametric_message(model, where))


# Per resolver (one request), each saved model id's Bayesian fit or None, so a diagram's
# blocks resolve each saved model once however often the diagram is built.
_BAYES_SEEN: "weakref.WeakKeyDictionary[Any, dict]" = weakref.WeakKeyDictionary()


def saved_bayesian_fit(model: Optional[dict], resolve_model):
    """The SurPyval Bayesian fit of the saved Bayesian-update model a block picks, or None (another
    model, a hand-entered one, or one that can't be resolved here)."""
    if not isinstance(model, dict) or model.get("source") != "saved" or resolve_model is None:
        return None
    if model.get("kind") not in (None, "distribution"):
        return None
    model_id = model.get("modelId") or model.get("model_id")
    if not model_id:
        return None
    try:
        seen = _BAYES_SEEN.setdefault(resolve_model, {})
    except TypeError:  # a resolver that can't be weakly referenced: resolve every time
        seen = {}
    if model_id not in seen:
        from backend.services import bayes_life

        try:
            entry = resolve_model(model_id)
        except Exception:  # noqa: BLE001 - an unresolvable model keeps its stored parameters
            left_out("rbd_analysis.block_models.saved_bayesian_fit")
            entry = None
        seen[model_id] = bayes_life.bayesian_fit((entry or {}).get("model"))
    return seen[model_id]


def bayesian_life(model: Optional[dict], resolve_model):
    """A block on a saved Bayesian update, as the model's posterior predictive (RePyability's
    ``PosteriorPredictive``, 0.17): the curve the model's own page shows, with the uncertainty in
    its parameters averaged in. Not the distribution at the parameters' middle values (the stored
    ``params``), which is a tidier, more optimistic curve. None for any other block."""
    fit = saved_bayesian_fit(model, resolve_model)
    if fit is None:
        return None
    from repyability import PosteriorPredictive

    return PosteriorPredictive(fit)


def _build_distribution(
    model: Optional[dict],
    where: str,
    resolve_model=None,
    cov_values: Optional[dict] = None,
):
    """Build a frozen SurPyval distribution from a node's non-repairable model.

    ``model`` is the object the picker stores on a node: ``distribution_id`` and
    an ordered list of ``{name, value}`` params. Parameters are reordered to the
    distribution's own ``parameter_names`` so the positional ``from_params`` call is
    correct regardless of the order they arrive in.
    """
    if not model:
        raise AnalysisError(f"{where} has no non-repairable model — set one to analyse.")
    # A node can reference a saved proportional-hazards / regression model,
    # whose reliability depends on covariate values supplied at calc time.
    if rbd_one_shot.is_one_shot(model):
        # A chance per demand (a one-shot block): a fixed probability over its demands, or an
        # exponential in time when it is demanded at a rate.
        try:
            return rbd_one_shot.build(model, where, _DIAGRAM_UNIT.get())
        except rbd_one_shot.OneShotError as exc:
            raise AnalysisError(str(exc)) from None
    if rbd_wear.is_wear(model):
        return _wear_reliability(model, where)
    from backend.services import rbd_degrading

    if rbd_degrading.is_degrading(model):
        # Stages of lower capacity before it fails (RePyability's DegradingNode): each stage's life
        # built as a block's.
        if any(rbd_degrading.is_degrading(s.get("model")) for s in model.get("stages") or []
               if isinstance(s, dict)):
            raise AnalysisError(f"{where}: a stage's life can't itself be a degrading block.")
        try:
            return rbd_degrading.build(
                model, where, lambda m, w: _build_distribution(m, w, resolve_model, cov_values))
        except rbd_degrading.DegradingError as exc:
            raise AnalysisError(str(exc)) from None
    if model.get("kind") == "subsystem":
        # A standby block's unit that is a whole saved diagram (a pump set: motor, pump, coupling).
        from backend.services.rbd_analysis.build import subsystem_unit

        return subsystem_unit(model, where, resolve_model)
    if model.get("kind") == "regression":
        # A model in another unit of the same kind is read on the diagram's clock (model_units).
        return model_units.wrap(_ph_reliability(model, where, resolve_model, cov_values), model)
    # Non-parametric models (KM/NA/Turnbull) have no parameters — resolve the
    # re-fitted empirical estimator (sf/ff) via the same refit-on-demand path.
    if model.get("kind") == "nonparametric":
        return _nonparametric_reliability(model, where, resolve_model)
    if model.get("kind") == "joint":
        return _joint_reliability(model, where, resolve_model)
    if model.get("kind") == "repairable":
        # A fitted repairable model (rbd_repairable_blocks): how a unit fails between replacements,
        # which only an availability (repairable) diagram takes.
        raise AnalysisError(f"{where} has a repairable model (how a unit fails between replacements), which "
                            "needs a repairable diagram — switch the diagram to availability, or pick a "
                            "non-repairable model.")
    if model.get("kind") == "bound":
        # Covariates left open at its position (covariate_binding.py): made concrete before the
        # analysis from the block's and the diagram's values. Still bound here: they're not all set.
        if resolve_model is None:
            return PerfectReliability  # structural check: the values are asked for at calculation
        raise AnalysisError(f"{where}: set its covariates first (on the block, or the diagram's Use and "
                            "Environment values).")
    if model.get("kind") == "alt_stress":
        return _alt_stress_reliability(model, where, resolve_model)
    if model.get("kind") == "two_clock":  # two clocks, at the block's usage rate
        from backend.services import rbd_two_clocks

        try:
            life = rbd_two_clocks.block_life(model, where, resolve_model)
        except rbd_two_clocks.BlockError as exc:
            raise AnalysisError(str(exc)) from None
        return PerfectReliability if life is None else life
    if model.get("kind") == "phase_rates":  # a mission's phases (rbd_missions.py)
        return _phase_rates_reliability(model, where)
    from backend.services import rbd_mixture

    if rbd_mixture.is_mixture(model):
        # Two failure modes in one population (#318): a surpyval mixture,
        # which RePyability 0.13 takes wherever a parametric life goes.
        try:
            return rbd_mixture.build(model, where)
        except rbd_mixture.MixtureError as exc:
            raise AnalysisError(str(exc)) from None
    bayesian = bayesian_life(model, resolve_model)
    if bayesian is not None:
        # Its posterior is in the saved model's unit: read it on the diagram's clock when converted.
        return model_units.wrap(bayesian, model)
    dist_id = model.get("distribution_id")
    entry = DISTRIBUTIONS.get(dist_id)
    if entry is None:
        raise AnalysisError(
            f"{where} uses an unsupported distribution "
            f"'{model.get('distribution') or dist_id}'."
        )
    dist = entry["dist"]
    params = model.get("params") or []
    if not params:
        raise AnalysisError(f"{where} is missing distribution parameters.")
    try:
        # By SurPyval name; an unrecognised name is refused, never read by position.
        values = param_values(dist_id, params, where)
    except FitError as exc:
        raise AnalysisError(str(exc)) from None
    # Extra fitted quantities (offset gamma, LFP p, ZI f0) rebuild the model
    # exactly as fitted; sf/ff are well-defined for all of them. LFP p is
    # SurPyval's lfp_p (0.23, #608).
    _check_param_bounds(dist, values, where)
    try:
        built = dist.from_params(values, **surpyval_extras(model.get("extras")))
    except Exception as exc:  # surpyval validates the parameters
        raise AnalysisError(f"{where}: {exc}") from exc
    # A family with no parameter rule for a change of unit (the 0-to-1 beta) is wrapped instead.
    return model_units.wrap(built, model) if model_units.needs_wrap(model) else built


_PARAM_SHOWN = {"failure_rate": "Failure rate", "alpha": "Scale α", "beta": "Shape β", "mu": "μ",
                "sigma": "σ", "gamma": "Location γ", "mean": "Mean", "lambda": "Rate λ"}


def _check_param_bounds(dist, values, where: str) -> None:
    """Refuse a parameter outside its distribution's range in words (“Failure rate must be above 0”),
    before SurPyval does in its own (“Params failure_rate must be in bounds ((0, None),)”)."""
    names = list(getattr(dist, "parameter_names", None) or [])
    bounds = list(getattr(dist, "bounds", None) or [])
    for name, value, bound in zip(names, values, bounds):
        try:
            x = float(value)
        except (TypeError, ValueError):
            continue
        lo, hi = (tuple(bound) + (None, None))[:2] if bound is not None else (None, None)
        shown = _PARAM_SHOWN.get(name, name.replace("_", " ").capitalize())
        if lo is not None and x <= lo:
            raise AnalysisError(f"{where}: {shown} must be above {lo:g} (it's {x:g}).")
        if hi is not None and x >= hi:
            raise AnalysisError(f"{where}: {shown} must be below {hi:g} (it's {x:g}).")


def _wear_reliability(model: dict, where: str):
    """A wear-process block (:mod:`.rbd_wear`): its process on the diagram's clock (a model in months
    on a diagram in hours has its rates per hour), from its measured level when one was given
    (``_level``, put on it by :func:`apply_levels`). A model counted in another kind of unit
    (tonnes, landings) runs on it only in a mission whose phases count it (``_own_measure``)."""
    from backend.units import unit_factor

    diagram = _DIAGRAM_UNIT.get()
    scale = 1.0
    if not model.get("_own_measure") and normalize_unit(model.get("unit")) and normalize_unit(diagram) \
            and normalize_unit(model.get("unit")) != normalize_unit(diagram):
        c = unit_factor(model.get("unit"), diagram)
        if c is None:
            raise AnalysisError(f"{where}: its wear builds up per {singular_unit(unit_in_text(model.get('unit')))}, "
                                f"and this diagram counts in {unit_in_text(diagram)}. Give it rates per "
                                f"{singular_unit(unit_in_text(diagram))}, or fly it in a phased mission whose phases "
                                f"count {unit_in_text(model.get('unit'))}.")
        scale = c
    try:
        built = rbd_wear.build(model, where, model.get("_level"), scale)
    except rbd_wear.WearError as exc:
        raise AnalysisError(str(exc)) from None
    if model.get("_level") is not None:
        # Its measured wear says how it stands now; a wear block with no level is aged like any other.
        return _as_of_now(built, where, "from its measured wear")
    return built


def apply_levels(graph: dict, state: Optional[dict]) -> tuple[dict, Optional[dict], list]:
    """``(graph, state, notes)``: each wear block given a measured level now started at it (its model's
    ``_level``) and taken out of the state (its level, not its age, says how worn it is)."""
    if not state:
        return graph, state, []
    levels = {nid: v["level"] for nid, v in state.items() if isinstance(v, dict) and "level" in v}
    if not levels:
        return graph, state, []
    nodes, notes = [], []
    for n in graph.get("nodes") or []:
        if n.get("id") in levels:
            data = n.get("data") or {}
            notes.append(rbd_wear.level_note(data.get("label") or n.get("id"), data.get("model") or {},
                                             levels[n["id"]]))
            n = {**n, "data": {**data, "model": {**(data.get("model") or {}), "_level": levels[n["id"]]}}}
        nodes.append(n)
    rest = {k: v for k, v in state.items() if k not in levels}
    return {**graph, "nodes": nodes}, (rest or None), notes


def _loadshare_model(data: dict, label: str, resolve_model=None):
    """Build a load-sharing group's reliability. The units share a total load L;
    each of ``s`` survivors carries ``L / s``, so survivors fail faster. The unit
    is a saved accelerated-failure-time (AFT) model with the load as its single
    covariate (``phi(load)``). ``units`` identical units, ``k`` required."""
    model = data.get("model") or {}
    model_id = model.get("modelId") or model.get("model_id")
    if not model_id:
        raise AnalysisError(f"{label}: pick the load-life (AFT) model for the units.")
    if resolve_model is None:
        # Structural/validation context: a load-sharing node is analytic; stand
        # in with a perfectly-reliable node (the real fit isn't needed here).
        return PerfectReliability
    entry = resolve_model(model_id)
    if not entry:
        raise AnalysisError(f"{label}: saved load-life model not found — re-fit it or pick another.")
    fitted = entry["model"]
    fields = entry.get("fields") or []
    if len(fields) != 1:
        raise AnalysisError(
            f"{label}: the load-life model must be an AFT model with exactly one "
            "covariate — the load. Fit an accelerated-failure-time model (e.g. "
            "weibull_aft) with a single load column.")
    try:
        n = max(int(data.get("units") or 2), 2)
        k = max(int(data.get("k") or 1), 1)
        load = float(data.get("load"))
    except (TypeError, ValueError):
        raise AnalysisError(f"{label}: set the total load, the number of units, and k.")
    if load <= 0:
        raise AnalysisError(f"{label}: the total load must be a positive number.")
    if k > n:
        raise AnalysisError(f"{label}: k ({k}) can't exceed the number of units ({n}).")
    try:
        # Identical units: numerical reliability since RePyability 0.12 (the
        # simulation-count and seed arguments are deprecated).
        group = LoadSharingModel([fitted] * n, load=load, k=k)
    except Exception as exc:  # RePyability validates the AFT unit
        raise AnalysisError(
            f"{label}: {exc} — load-sharing needs an accelerated-failure-time (AFT) "
            "non-repairable model with the load as its covariate.") from exc
    c = _loadshare_factor(model, fitted, label)
    return group if c == 1.0 else model_units.TimeScaled(group, c)


def _loadshare_factor(model: dict, fitted, label: str) -> float:
    """How many of the diagram's units make one of the load-life model's (days on an hours diagram: 24).
    A diagram saved before the block kept its model's unit has only the fit's own (``model.unit``)."""
    from backend.units import unit_factor

    done = model.get("converted") or {}
    if done.get("factor"):
        return float(done["factor"])
    own, diagram = model.get("unit") or getattr(fitted, "unit", None), _DIAGRAM_UNIT.get()
    if model_units.other_kind(own, diagram):
        raise AnalysisError(f"“{label}” has a load-life model in {unit_in_text(own)}, but this diagram counts in "
                            f"{unit_in_text(diagram)}. Use a model in {unit_in_text(diagram)}.")
    return unit_factor(own, diagram) or 1.0


def _standby_model(data: dict, label: str, resolve_model=None, cov_values=None):
    """Build the reliability of a standby node from its builder data: its
    ``k`` running units and its spares, each on the block's model or one of
    its own (:func:`backend.services.rbd_standby.unit_specs`)."""
    from backend.services import rbd_standby

    units = rbd_standby.build_units(
        data, label, lambda spec, where: _build_distribution(spec, where, resolve_model, cov_values))
    dormancy = _standby_dormancy(data, label)
    start = rbd_standby.start_probability(data)
    if rbd_standby.operating(data, label) == 1 and dormancy >= 1.0 and start == 1.0:
        # Hot standby whose spares always start: every unit runs from t=0 ->
        # active parallel redundancy.
        return _ReducedModel(units, "parallel")
    # Cold (dormant until switched in), warm (an idle spare ages at `dormancy` x
    # its operating rate and can fail latent) or hot, k units running (#84), each
    # spare starting with the block's "Chance a spare starts": one that fails to
    # start is skipped and the next tried (RePyability 0.17's start_probability).
    # Where RePyability only simulates it, refused, or simulated when asked for.
    return rbd_standby.nonrepairable_model(data, label, units, dormancy, start)


def _unit_models(data: dict) -> list:
    """Every non-repairable model on a block's data (a standby block's
    spare and per-unit models included)."""
    from backend.services import rbd_standby

    return [rbd_standby.get_path(data, p) for p in rbd_standby.model_paths(data)]


def _standby_dormancy(data: dict, label: str) -> float:
    """A standby node's dormancy factor: 0 cold, 1 hot, in between warm.

    ``dormancy`` wins when set; older diagrams carry only ``cold`` (true =
    cold, otherwise hot)."""
    raw = data.get("dormancy")
    if raw is None or raw == "":
        return 0.0 if data.get("cold") else 1.0
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise AnalysisError(f"{label}: the dormancy factor must be a number from 0 (cold) to 1 (hot).") from None
    if not 0.0 <= value <= 1.0:
        raise AnalysisError(f"{label}: the dormancy factor must be between 0 (cold) and 1 (hot).")
    return value


def _is_joint_node(model) -> bool:
    from repyability import JointNode

    return isinstance(unwrap_now(model), JointNode)
