"""Reliability analysis of a saved RBD graph using RePyability.

The RBD builder (``frontend/src/views/RbdBuilder.jsx``) produces a React Flow
graph — a list of ``nodes`` and ``edges`` — where each component node carries a
SurPyval non-repairable model (a distribution id plus its parameters). This module turns
that graph into a :class:`repyability.rbd.non_repairable_rbd.NonRepairableRBD`
and computes:

* the system reliability ``R(t)`` and unreliability ``F(t)`` over a time grid,
* the reliability of each node over the same grid,
* the mean time to failure (MTTF),
* the Birnbaum and Fussell-Vesely importance of each node at a representative
  time, and
* the structural reduction (minimal path sets and minimal cut sets).

Every builder node maps to exactly one RBD node so that the per-node results
line up with the diagram. Series/parallel "count" blocks and hot standby are
reduced to a single equivalent reliability node (so a parallel block of ``n``
identical units is ``1 - (1 - R)^n``); cold standby uses RePyability's
``StandbyModel``; and a sub-system node is built recursively as a nested RBD.
"""

from __future__ import annotations

import contextvars
import re
import time
import warnings
import weakref
from itertools import combinations
from math import comb
from typing import Any, Callable, Optional

import numpy as np
import pandas as pd

from backend.fitting import DISTRIBUTIONS, FitError, param_values, surpyval_extras
from backend.services import model_units, rbd_one_shot, rbd_repairable_expand, rbd_repeats, rbd_unavailability, rbd_wear, repy_compat
from backend.services.method_labels import generic_engine_fields, hide_engine_names, route_reason
from backend.units import normalize_unit, singular_unit, unit_in_text
from repyability.rbd.helper_classes import PerfectReliability
from repyability.rbd.non_repairable_rbd import NonRepairableRBD
from repyability.rbd.repairable_rbd import RepairableRBD
from repyability.rbd.ccf import CCFGroup
from repyability import LoadSharingModel
from repyability.non_repairable import NonRepairable
from repyability.rbd.standby_node import StandbyModel
from repyability.utils.wrappers import conditional_survival
from backend.errors import client_message
from backend.warn_capture import collect_warnings, ignore_warnings

# Number of points on the reliability time grid.
_GRID_POINTS = 200
# Monte-Carlo samples used for the (simulation-based) MTTF.
_MTTF_SAMPLES = 5000


#: The time unit of the diagram being built (``_build_rbd``): a one-shot block demanded at a rate
#: per day reads it on the diagram's clock.
_DIAGRAM_UNIT: contextvars.ContextVar = contextvars.ContextVar("rbd_diagram_unit", default=None)

#: The whole system's survived-to age (the Calculator's "Age now", ``conditional_age``) of the
#: analysis being built, or 0. A block already known as of now (a condition-based unit judged on its
#: readings, a wear block from its measured wear) is then built to start at that age (:class:`AsOfNow`).
_SURVIVED_TO: contextvars.ContextVar = contextvars.ContextVar("rbd_survived_to", default=0.0)

AS_OF_NOW_NOTE = ("{label} is already as of now ({why}), so the system's age of {age:g} isn't applied to it "
                  "again: it is taken as working now and runs on from its own state.")


class AsOfNow:
    """A block already known as of now, in a diagram asked about at a survived-to age ``s``.

    "Age now" conditions the whole system on having survived to ``s`` (``R(s + t) / R(s)``). A
    condition-based block's life is already from now (its readings say how its unit stands), and a
    wear block given a measured level is already from that level, so ageing them by ``s`` as well
    would condition them twice. Here such a block is working at ``s`` and its own life starts there:
    ``sf(x) = 1`` up to ``s`` and ``model.sf(x - s)`` after, so the system's ``R(s + t) / R(s)`` is
    exactly the chance the system survives ``t`` more given it works now, with this block's future
    from its own state. The block's own curve over ``t`` is then its life from now, unchanged.
    """

    def __init__(self, model, s: float, note: str):
        self.model = model
        self.s = float(s)
        self.now_note = note
        self.reading_note = getattr(model, "reading_note", None)

    def _shift(self, x):
        x = np.asarray(x, dtype=float)
        return x, np.maximum(x - self.s, 0.0)

    def sf(self, x):
        x, u = self._shift(x)
        return np.where(x <= self.s, 1.0, np.asarray(self.model.sf(u), dtype=float))

    def ff(self, x):
        return 1.0 - self.sf(x)

    def df(self, x):
        x, u = self._shift(x)
        return np.where(x <= self.s, 0.0, np.asarray(self.model.df(u), dtype=float))

    def hf(self, x):
        x, u = self._shift(x)
        return np.where(x <= self.s, 0.0, np.asarray(self.model.hf(u), dtype=float))

    def Hf(self, x):
        return -np.log(np.clip(self.sf(x), 1e-300, 1.0))

    def cs(self, x, X):
        return conditional_survival(self, x, X)

    def qf(self, p):
        return self.s + np.asarray(self.model.qf(p), dtype=float)

    def random(self, size):
        return self.s + np.asarray(self.model.random(size), dtype=float)

    def mean(self):
        return self.s + float(self.model.mean())

    @property
    def age(self):
        return getattr(self.model, "age", None)


def unwrap_now(model):
    """The block's own model under an :class:`AsOfNow` (the model itself otherwise)."""
    return model.model if isinstance(model, AsOfNow) else model


def _as_of_now(node, where: str, why: str):
    """``node`` started at the system's survived-to age when one is being asked about (else as it is)."""
    s = _SURVIVED_TO.get() or 0.0
    if s <= 0 or node is PerfectReliability:
        return node
    return AsOfNow(node, s, AS_OF_NOW_NOTE.format(label=where, why=why, age=s))


class in_unit:
    """``with in_unit(graph.get("unit")):`` blocks built inside read that diagram's time unit (a
    one-shot block demanded per day, on a diagram in hours)."""

    def __init__(self, unit):
        self.unit = unit

    def __enter__(self):
        self.token = _DIAGRAM_UNIT.set(self.unit)
        return self

    def __exit__(self, *exc):
        _DIAGRAM_UNIT.reset(self.token)
        return False


class AnalysisError(ValueError):
    """Raised when a graph can't be turned into an analysable RBD."""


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


class _ReducedModel:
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


class _PHModel:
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


class _ALTStress:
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


class _ALTSteps:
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


class _PhaseRates:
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
        return LoadSharingModel([fitted] * n, load=load, k=k)
    except Exception as exc:  # RePyability validates the AFT unit
        raise AnalysisError(
            f"{label}: {exc} — load-sharing needs an accelerated-failure-time (AFT) "
            "non-repairable model with the load as its covariate.") from exc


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


def _node_reliability(
    node: dict,
    resolve_subsystem: Optional[Callable[[str], dict]],
    visited: set,
    resolve_model=None,
    covariates: Optional[dict] = None,
):
    """Return ``(reliability, k_required)`` for a single builder node.

    ``k_required`` is the k-out-of-n value for a voting node (else ``None``).
    ``covariates`` maps node id -> covariate values for nodes backed by a
    proportional-hazards model.
    """
    ntype = node.get("type")
    data = node.get("data") or {}
    label = data.get("label") or node.get("id")
    cov_values = (covariates or {}).get(node.get("id"))
    if data.get("covariate_schedules"):  # #52: covariates that follow a schedule
        from backend.services import rbd_tvc

        cov_values = rbd_tvc.attach(data, ntype, label, cov_values)

    if ntype == "component":
        model = _build_distribution(data.get("model"), label, resolve_model, cov_values)
        return model, None

    if ntype in ("series", "parallel", "standby", "loadshare") and (
            any(is_joint(m) for m in _unit_models(data))):
        raise AnalysisError(JOINT_ONE_UNIT.format(where=label))

    if ntype == "knode":
        # A pure voting gate: perfectly reliable itself, requiring `n` of the
        # branches feeding into it. RePyability's k applies to a node's
        # predecessors, which is exactly the voting branches in a left-to-right
        # diagram.
        n = int(data.get("n") or 1)
        return PerfectReliability, max(n, 1)

    if ntype in ("series", "parallel"):
        base = _build_distribution(data.get("model"), label, resolve_model, cov_values)
        count = int(data.get("n") or 1)
        return _ReducedModel([base] * max(count, 1), ntype), None

    if ntype == "standby":
        return _standby_model(data, label, resolve_model, cov_values), None

    if ntype == "loadshare":
        return _loadshare_model(data, label, resolve_model), None

    if ntype == "subsystem":
        ref = data.get("rbd")
        if not ref or not ref.get("id"):
            raise AnalysisError(f"{label}: no sub-system RBD selected.")
        if resolve_subsystem is None:
            raise AnalysisError(
                f"{label}: sub-systems can't be resolved in this context."
            )
        sub_id = ref["id"]
        if sub_id in visited:
            raise AnalysisError(
                f"{label}: sub-system '{ref.get('name', sub_id)}' refers to "
                "itself (cycle)."
            )
        sub_graph = resolve_subsystem(sub_id)
        if sub_graph is None:
            raise AnalysisError(
                f"{label}: sub-system '{ref.get('name', sub_id)}' was not found."
            )
        from backend.services.rbd_graph import NO_BLOCKS, diagram_gap

        gap = diagram_gap(sub_graph)
        if gap:
            name = ref.get("name", sub_id)
            raise AnalysisError(
                f"{label}: sub-system '{name}' has no blocks yet." if gap == NO_BLOCKS else
                f"{label}: sub-system '{name}' has no blocks connected from its Input to its Output yet."
            )
        rbd, *_ = _build_rbd(
            sub_graph,
            resolve_subsystem,
            visited | {sub_id},
            resolve_model,
            covariates,
        )
        return rbd, None

    raise AnalysisError(f"{label}: unsupported node type '{ntype}'.")


def _repyability_message(exc: Exception) -> str:
    """RePyability's structural errors, reworded where they'd mean nothing to
    a user."""
    text = client_message(exc)
    if "no paths through" in text.lower():
        return ("there's no path from the input to the output that satisfies every k-of-n (vote) node. "
                "Check each vote node's n against the branches wired into it.")
    if "not correctly structured" in text.lower():
        return "it isn't wired as a single flow from the input node to the output node"
    m = re.search(r"'([^']+)' appears in more than one CCF group", text)
    if m:
        return (f"block {m.group(1)} is in more than one common-cause group, and a block can be in only one: "
                "edit that group, or remove the extra one")
    return text


def _names_list(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def wiring_errors(nodes: list, edges: list, labels: dict) -> list[str]:
    """Every block must sit on a path from the input to the output. The one check of it, for the
    builder's badge and for Calculate alike: each block that doesn't is named, with what's
    missing (no wires at all, nothing feeding it, or leading nowhere). Empty when the diagram has
    no single input and output (:func:`_io_errors` says so)."""
    ids = [n.get("id") for n in nodes if n.get("type") not in ("input", "output", None)]
    if not ids or "input" not in {n.get("id") for n in nodes} or "output" not in {n.get("id") for n in nodes}:
        return []
    out_of: dict = {}
    into: dict = {}
    for src, tgt in edges:
        out_of.setdefault(src, set()).add(tgt)
        into.setdefault(tgt, set()).add(src)

    def reach(start, step):
        seen, todo = {start}, [start]
        while todo:
            for nxt in step.get(todo.pop(), ()):
                if nxt not in seen:
                    seen.add(nxt)
                    todo.append(nxt)
        return seen

    fed, leads = reach("input", out_of), reach("output", into)
    loose = [nid for nid in ids if nid not in fed or nid not in leads]
    if not loose:
        return []
    groups: dict[str, list[str]] = {"no wires": [], "nothing feeds it": [], "leads nowhere": []}
    for nid in loose:
        name = str(labels.get(nid) or nid)
        if nid not in out_of and nid not in into:
            groups["no wires"].append(name)
        elif nid not in fed:
            groups["nothing feeds it"].append(name)
        else:
            groups["leads nowhere"].append(name)
    words = {"no wires": "not wired in at all", "nothing feeds it": "nothing from the input reaches it",
             "leads nowhere": "it doesn't lead on to the output"}
    parts = [f"{_names_list(v)} ({words[k]})" for k, v in groups.items() if v]
    n = len(loose)
    return [f"{n} block{'s are' if n > 1 else ' is'} not wired between the input and the output, so the diagram "
            f"can't be calculated: {'; '.join(parts)}. Wire each one in, or delete it."]


def _io_errors(graph: dict) -> list[str]:
    """A diagram runs from exactly one input node to exactly one output node.
    Without them RePyability guesses the ends from the wiring, and a graph
    with no output node then fails deep in the analysis with a bare
    IndexError instead of a message."""
    nodes = graph.get("nodes") or []
    errors = []
    for kind in ("input", "output"):
        count = sum(1 for n in nodes if n.get("type") == kind)
        if count != 1:
            errors.append(
                f"The diagram needs exactly one {kind} node (it has {count}). Flow runs input -> "
                f"blocks -> output, and every block must sit on a path between them.")
    return errors


def _vote_required(node: dict):
    """A vote node's number of working inputs needed (``n``), from ``data`` or, for graphs not yet
    normalised (imports, the structure-derived RBD), the node itself; 1 when unset."""
    data = node.get("data") or {}
    raw = data.get("n") if data.get("n") is not None else node.get("n")
    return int(raw if raw is not None else 1)


def _own_label(node: dict, labels: dict) -> Optional[str]:
    # The analysis's label map falls back to the id: an id is no name the user gave.
    data = node.get("data") or {}
    nid = node.get("id")
    got = data.get("label") or node.get("label") or (labels.get(nid) if labels.get(nid) != nid else None)
    return str(got) if got else None


def _vote_label(node: dict, labels: dict, feeders: Optional[list] = None, need=None) -> tuple[str, str]:
    """``(label, subject)`` for a vote node or junction in a message. A named one is quoted
    (“Pumps vote”, subject "Vote node “Pumps vote”"); an unnamed one is described by the blocks
    feeding it ("the junction after “Pump A” and “Pump B”"), never by its internal id, which the
    user has never seen. ``feeders``: the nodes wired into it."""
    own = _own_label(node, labels)
    if own:
        return own, f"Vote node “{own}”"
    names = [f"“{x}”" for x in (_own_label(f, labels) for f in feeders or []
                                if f.get("type") not in ("input", "output")) if x]
    if not names:
        return "an unnamed vote node", "An unnamed vote node"
    if len(names) > 3:
        names = names[:2] + [f"{len(names) - 2} more"]
    what = "junction" if need == 1 else "vote node"
    joined = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
    label = f"the {what} after {joined}"
    return label, label[0].upper() + label[1:]


def all_must_work_message(label: str, need: int, subject: Optional[str] = None) -> str:
    """The note for a vote node that needs every one of its inputs (k = n, two or more): valid,
    but it adds no redundancy, so it behaves as series. ``subject`` names the node at the start
    of the sentence (the label quoted by default)."""
    who = subject or f"“{label}”"
    if need == 2:
        return (f"{who} is 2 of 2: both must work, so this pair adds no redundancy. "
                "Did you mean 1 of 2?")
    return (f"{who} is {need} of {need}: all {need} must work, so it adds no redundancy (it acts as "
            f"series). Did you mean fewer, such as 1 of {need}?")


def vote_node_notes(nodes: list, edges: list, labels: Optional[dict] = None) -> list[dict]:
    """Each k-of-n vote node whose number needed doesn't fit its wiring, checked against the
    inputs actually wired into it (never the total typed on the node)::

        {"id", "label", "need", "inputs", "kind", "message"}

    ``kind``: ``too_many`` (needs more working inputs than it has: refused), ``all_must_work``
    (needs every input, two or more: valid, but series, no redundancy), ``pass_through`` (one
    input, one output, needs 1: does nothing) or ``bad_number`` (not a whole number of at least 1:
    refused)."""
    labels = labels or {}
    by_id = {n.get("id"): n for n in nodes}
    into: dict = {}
    out_of: dict = {}
    feeders: dict = {}
    for src, tgt in edges:
        into[tgt] = into.get(tgt, 0) + 1
        out_of[src] = out_of.get(src, 0) + 1
        if src in by_id:
            feeders.setdefault(tgt, []).append(by_id[src])
    notes: list[dict] = []
    for node in nodes:
        if node.get("type") != "knode":
            continue
        nid = node.get("id")
        inputs = into.get(nid, 0)
        try:
            need = _vote_required(node)
        except (TypeError, ValueError):
            label, who = _vote_label(node, labels, feeders.get(nid))
            notes.append({"id": nid, "label": label, "inputs": inputs, "need": None, "kind": "bad_number",
                          "message": f"{who}: the number of working inputs needed must be a whole number."})
            continue
        label, who = _vote_label(node, labels, feeders.get(nid), need)
        base = {"id": nid, "label": label, "inputs": inputs, "need": need}
        if need < 1:
            notes.append({**base, "kind": "bad_number", "message":
                          f"{who} must need at least 1 working input (it's set to {need})."})
        elif need > inputs:
            has = "nothing is wired into it" if inputs == 0 else f"it has {inputs}"
            fix = (f"Wire in {need - inputs} more, or lower the number needed to {inputs}" if inputs
                   else "Wire its inputs into it")
            notes.append({**base, "kind": "too_many", "message":
                          f"{who} needs at least {need} inputs for {need}-of-n; {has}, so the "
                          f"diagram can't be calculated. {fix}."})
        elif need == inputs and need > 1:
            subject = None if _own_label(node, labels) else who
            notes.append({**base, "kind": "all_must_work", "message": all_must_work_message(label, need, subject)})
        elif need == 1 and inputs == 1 and out_of.get(nid, 0) <= 1:
            notes.append({**base, "kind": "pass_through", "message":
                          f"{who} has one input and needs 1, so it does nothing: you can delete it "
                          "and wire straight through."})
    return notes


_VOTE_ERRORS = ("too_many", "bad_number")


def _koon_checks(nodes: list, edges: list, labels: dict) -> tuple[list[str], list[str]]:
    """``(errors, warnings)`` for the k-of-n voting nodes (:func:`vote_node_notes`), checked up
    front against the wiring (RePyability's own messages are replaced: one isn't formatted, and an
    impossible gate otherwise surfaces as "RBD has no paths through!")."""
    notes = vote_node_notes(nodes, edges, labels)
    return ([x["message"] for x in notes if x["kind"] in _VOTE_ERRORS],
            [x["message"] for x in notes if x["kind"] not in _VOTE_ERRORS])


def all_must_work_notes(graph: dict) -> list[str]:
    """The result's assumptions: each vote node that needs all of its two or more inputs."""
    nodes = graph.get("nodes") or []
    edges = [(e.get("source"), e.get("target")) for e in graph.get("edges") or []
             if e.get("source") and e.get("target")]
    return [x["message"] for x in vote_node_notes(nodes, edges) if x["kind"] == "all_must_work"]


def _check_limits(graph: dict) -> None:
    """The diagram's size and unit counts, within :mod:`.rbd_graph`'s limits
    (graphs reach the analysis unsaved, and from before the limits)."""
    from backend.services.rbd_graph import GraphError, check_limits

    try:
        check_limits(graph)
    except GraphError as exc:
        raise AnalysisError(str(exc)[:1].upper() + str(exc)[1:]) from None


def require_blocks(graph: dict, error: Optional[type] = None) -> None:
    """Refuse a diagram with nothing to analyse yet — no blocks, or none on a
    path from Input to Output (#271) — in plain words (raised as ``error``,
    default :class:`AnalysisError`)."""
    from backend.services.rbd_graph import gap_message

    message = gap_message(graph)
    if message:
        raise (error or AnalysisError)(message)


ONE_SHOT_MTTF_NOTE = ("No mean life: the system's one-shot blocks fail only when called on, so a system that gets "
                      "through its demands can work for ever, and its mean life has no finite value.")


def _never_fails_in_time(rbd, graph: dict, working: set, broken: set) -> bool:
    """Whether the system keeps a chance of working at any age: its one-shot blocks with a count
    (failing only when called on) at their chance, every other block failed."""
    shots = {b["id"]: b["model"] for b in rbd_one_shot.blocks(graph)}
    counted = {nid for nid, m in shots.items() if m.get("demand_rate") in (None, "")}
    if not counted:
        return False
    probs = {}
    for n in rbd.nodes:
        if n in working:
            probs[n] = np.array([1.0])
        elif n in broken:
            probs[n] = np.array([0.0])
        elif n in counted:
            try:
                r = rbd_one_shot.reliability(shots[n]) ** (rbd_one_shot.demand_count(shots[n]) or 0.0)
            except rbd_one_shot.OneShotError:
                r = 0.0
            probs[n] = np.array([r])
        else:
            model = rbd.reliabilities.get(n) if hasattr(rbd, "reliabilities") else None
            probs[n] = np.array([1.0 if model is PerfectReliability else 0.0])
    try:
        return float(np.atleast_1d(rbd.system_probability(probs))[0]) > 0.0
    except Exception:  # noqa: BLE001 - can't tell: the mean is kept as RePyability gives it
        return False


def _one_shot_bound(graph, resolve_subsystem, resolve_model, covariates, grid, s: float, state, at) -> Optional[dict]:
    """The system's 90% one-sided lower bound from its fitted one-shot blocks (a per-demand fit's
    own bound, from its test counts; every other block at its point values), over the same grid and
    at the asked times; None without such a block. The reliability is monotone in each block's, so
    the bound carries straight through."""
    got = rbd_one_shot.bounded_graph(graph)
    if got is None:
        return None
    low_graph, names, level = got
    try:
        rbd, labels, _types, _rel, working, broken, _ = _build_rbd(low_graph, resolve_subsystem, None, resolve_model,
                                                                  covariates)
        overrides = {"working_nodes": working, "broken_nodes": broken}
        system = rbd
        if state:
            broken = broken | {nid for nid, v in state.items() if v.get("failed")}
            ages = {nid: v["age"] for nid, v in state.items() if "age" in v}
            system = _GivenState(rbd, ages, working, broken, labels)
            overrides = {}
        sf = _conditional_sf(system, np.asarray(grid, dtype=float), s, **overrides)
        out = {"level": level, "sided": "lower", "sf_lower": _clean(sf), "blocks": names,
               "note": rbd_one_shot.bound_note(graph)}
        if at is not None:
            out["at"] = {"t": at["t"], "sf_lower": _clean(_conditional_sf(system, np.asarray(at["t"], dtype=float), s,
                                                                         **overrides))}
        return out
    except Exception:  # noqa: BLE001 - the bound is extra: the answer stands without it
        return None


def _build_rbd(
    graph: dict,
    resolve_subsystem: Optional[Callable[[str], dict]] = None,
    visited: Optional[set] = None,
    resolve_model=None,
    covariates: Optional[dict] = None,
    capacity: Optional[dict] = None,
):
    """Translate a builder graph into a NonRepairableRBD.

    Returns ``(rbd, labels, node_types, reliabilities, working_nodes,
    broken_nodes)`` where ``labels`` and ``node_types`` map node id -> display
    label / builder type for the participating nodes (everything but
    input/output), and the last two are the ids pinned working/failed.
    ``capacity`` (``{node id: capacity}``, see :mod:`.rbd_capacity`) is
    passed on for the production analysis (#122).
    """
    token = _DIAGRAM_UNIT.set(graph.get("unit"))
    try:
        return _build_rbd_in_unit(graph, resolve_subsystem, visited, resolve_model, covariates, capacity)
    finally:
        _DIAGRAM_UNIT.reset(token)


def _build_rbd_in_unit(graph, resolve_subsystem, visited, resolve_model, covariates, capacity):
    visited = visited or set()
    # Blocks fitted in another unit of the same kind, converted to the diagram's (and a
    # sub-system's blocks to this diagram's, the clock they're evaluated on).
    graph, _ = model_units.convert_graph(graph)
    refuse_unconverted(graph)  # a model in cycles, landings or starts with no usage rate: no number
    resolve_subsystem = model_units.subsystem_resolver(resolve_subsystem, graph.get("unit"))
    if isinstance(graph.get("network"), dict):  # #160: an undirected network has its own analysis
        from backend.services.rbd_network import NETWORK_ONLY

        raise AnalysisError(NETWORK_ONLY)
    _check_limits(graph)
    require_blocks(graph)
    nodes = graph.get("nodes") or []
    raw_edges = graph.get("edges") or []
    edges = [
        (e["source"], e["target"])
        for e in raw_edges
        if e.get("source") and e.get("target")
    ]
    if not edges:
        raise AnalysisError("The diagram has no connections to analyse.")
    # Repeated blocks (#102): a linked copy is passed to RePyability as the
    # name of the node it repeats, so every appearance is one component. A
    # broken link is the more specific problem, so it is reported first.
    repeats, problems = rbd_repeats.find_repeats(nodes)
    if problems:
        raise AnalysisError(next(iter(problems.values())))
    io_errors = _io_errors(graph)
    koon_errors, _ = _koon_checks(nodes, edges, {})
    if io_errors or koon_errors:
        raise AnalysisError(" ".join(io_errors + koon_errors))

    node_ids = {n.get("id") for n in nodes}
    reliabilities: dict[Any, Any] = {}
    k: dict[Any, int] = {}
    labels: dict[Any, str] = {}
    node_types: dict[Any, str] = {}
    # Manual what-if overrides: nodes pinned working/failed keep their real
    # non-repairable model in the RBD but are forced perfectly reliable/unreliable via
    # RePyability's native ``working_nodes``/``broken_nodes`` arguments.
    working_nodes: set = set()
    broken_nodes: set = set()

    for node in nodes:
        nid = node.get("id")
        ntype = node.get("type")
        if ntype in ("input", "output"):
            continue
        data = node.get("data") or {}
        labels[nid] = data.get("label") or nid
        node_types[nid] = ntype
        if nid in repeats:
            # The original's model and pinned state apply to every appearance.
            reliabilities[nid] = repeats[nid]
            continue
        state = data.get("state")
        pinned = state in ("working", "failed")
        if state == "working":
            working_nodes.add(nid)
        elif state == "failed":
            broken_nodes.add(nid)
        try:
            reliability, k_required = _node_reliability(
                node, resolve_subsystem, visited, resolve_model, covariates
            )
        except AnalysisError:
            # A pinned node is overridden anyway, so it needs no non-repairable model of
            # its own — stand in with a placeholder (never actually evaluated).
            if not pinned:
                raise
            reliability, k_required = PerfectReliability, None
        reliabilities[nid] = reliability
        if k_required is not None:
            k[nid] = k_required

    if not reliabilities:
        raise AnalysisError("The diagram has no component nodes to analyse.")
    labels.update(rbd_repeats.copy_labels(nodes, repeats))

    input_node = "input" if "input" in node_ids else None
    output_node = "output" if "output" in node_ids else None

    loose = wiring_errors(nodes, edges, labels)
    if loose:
        raise AnalysisError(loose[0])
    ccf_groups = _ccf_groups(graph, reliabilities)
    if repeats and not rbd_repeats.core_search_fits(
            edges, reliabilities, repeats, k, input_node, output_node):
        raise AnalysisError(rbd_repeats.CORE_MESSAGE)

    def _make(with_ccf: bool):
        try:
            return NonRepairableRBD(
                edges,
                reliabilities,
                k=k,
                input_node=input_node,
                output_node=output_node,
                on_infeasible_rbd="raise",
                ccf_groups=ccf_groups if (with_ccf and ccf_groups) else None,
                capacity=capacity or None,
            )
        except ValueError as exc:
            raise AnalysisError(
                "The diagram isn't a valid reliability block diagram: "
                f"{_repyability_message(exc)}. Check that every component is wired between the input "
                "and output."
            ) from exc

    rbd = _make(with_ccf=True)
    # Keep a common-cause-free twin so the analysis can show the CCF impact.
    baseline = _make(with_ccf=False) if ccf_groups else None
    return rbd, labels, node_types, reliabilities, working_nodes, broken_nodes, baseline


#: What a common-cause group's beta is a fraction of (RePyability's
#: ``BetaFactor`` basis, #210): each member's failure *rate* — a lifetime
#: model, right over the whole life — or its failure *probability*, the PRA
#: basic-event split, valid only while that probability is small (a mission
#: or a proof-test interval). Both kinds of diagram default to the rate
#: (#226): a repairable diagram's groups are followed over time, and
#: RePyability's chains split a repairable component's failure rate whatever
#: the basis says, so its figures are the same on either.
CCF_BASES = ("rate", "probability")


def ccf_basis(group: dict, repairable: bool = False) -> str:
    """A common-cause group's basis: its own ``basis`` when set, else the
    rate (``repairable`` is kept for callers; both kinds default to the rate
    since #226). Raises :class:`AnalysisError` for a basis that isn't one of
    :data:`CCF_BASES`."""
    basis = (group or {}).get("basis") if isinstance(group, dict) else None
    if basis in (None, ""):
        return "rate"
    if basis not in CCF_BASES:
        raise AnalysisError(
            f"A common-cause group's basis must be 'rate' or 'probability'; got {basis!r}.")
    return basis


def is_shock_node(nid) -> bool:
    """Whether a node is one of a shock group's causes, which RePyability writes into the
    structure as ``("shock", members, first member)``: no block of the diagram."""
    return isinstance(nid, tuple) and len(nid) == 3 and nid[0] == "shock"


def shock_label(nid, labels: dict) -> str:
    """"Shock on A & B": a shock cause in words, by the members it fails."""
    return "Shock on " + " & ".join(labels.get(m, str(m)) for m in nid[1])


def _ccf_groups(graph: dict, reliabilities: dict, repairable: bool = False) -> list:
    """Build RePyability CCFGroups from ``graph['ccf_groups']`` — each a set of
    ≥2 redundant components coupled by a beta-factor shared cause, on the
    group's basis (:func:`ccf_basis`). Groups whose members aren't all
    present (or fewer than two) are skipped."""
    from backend.services import rbd_ccf_models

    overlaps = rbd_ccf_models.overlap_errors(graph)
    if overlaps:
        # Said in the blocks' names, before RePyability refuses it in its own words.
        raise AnalysisError(overlaps[0])
    out = []
    for g in graph.get("ccf_groups") or []:
        # A repeated block (its model is the name of its original) is no member.
        members = [m for m in (g.get("members") or []) if m in reliabilities
                   and not isinstance(reliabilities[m], str)]
        if len(set(members)) < 2:
            continue
        from backend.services import rbd_ccf_models

        if rbd_ccf_models.is_shocks(g):
            # Shocks at a rate of their own, added to the members' own lives: no beta.
            where = "Common-cause group (" + ", ".join(dict.fromkeys(members)) + ")"
            if repairable:
                raise AnalysisError(rbd_ccf_models.SHOCKS_REPAIRABLE.format(where=where))
            out.append(CCFGroup(members=list(dict.fromkeys(members)),
                                model=rbd_ccf_models.group_model(g, len(set(members)), "rate", where)))
            continue
        # An alpha-factor group's beta is the one its alpha factors imply.
        beta = rbd_ccf_models.effective_beta(g)
        if beta is None or not (0.0 < beta < 1.0):
            continue
        members = list(dict.fromkeys(members))
        # The beta factor, the multiple Greek letter model for 3+ (#84), or the alpha factors.

        model = rbd_ccf_models.group_model(g, len(members), ccf_basis(g, repairable))
        out.append(CCFGroup(members=members, model=model))
    return out


def _ccf_bases(rbd) -> set:
    """The bases of the common-cause groups in ``rbd`` and the diagrams
    nested in it (empty without any)."""
    out = {g.model.basis for g in getattr(rbd, "ccf_groups", None) or []}
    for model in (getattr(rbd, "reliabilities", None) or {}).values():
        if isinstance(model, NonRepairableRBD):
            out |= _ccf_bases(model)
    return out


# RePyability's warning that a probability-basis group is evaluated past the
# small probabilities it is meant for (see :func:`_ccf_warning`).
_CCF_WARNING = re.compile(r"^Common-cause group \[")


def _ccf_warning(text: str, labels: dict) -> str:
    """RePyability's common-cause validity warning in Reliafy's words: the
    blocks by label, and the fix as the group's basis rather than a call."""
    text = _with_labels(text, labels)
    text = re.sub(r"^Common-cause group \[(.*?)\] \(BetaFactor\(beta=([^,)]+)\)\)",
                  r"Common-cause group (\1; β = \2, probability basis)", text)
    # RePyability 0.20 names the basis it is about ("(basis='probability', the default)") and says
    # when a lifetime applies ("Over a lifetime (Q past 0.1, an MTTF, a simulation), ..."): both in
    # Python, so they go too.
    text = re.sub(r" \(basis='probability', the default\)", "", text)
    return re.sub(r"Over a lifetime(?: \([^)]*\))?, split the failure rate: .*$",
                  "For lifetime figures, set the group's basis to rate (Reliafy's default).", text)


def _structure_errors(sc: dict, labels: dict, wiring_checked: bool = False) -> tuple[list[str], list[str]]:
    """Turn a RePyability ``structure_check`` into user-facing messages.

    Returns ``(errors, warnings)`` — errors block analysis, warnings don't. ``wiring_checked``:
    :func:`wiring_errors` already named the blocks off the path, so the dangling and off-path
    lists aren't said again.
    """
    errors: list[str] = []
    warnings: list[str] = []

    def names(key: str) -> str:
        return ", ".join(labels.get(n, str(n)) for n in (sc.get(key) or []))

    if sc.get("has_cycles"):
        errors.append(
            "The diagram contains a loop. A reliability block diagram must "
            "flow from the input to the output without cycles."
        )
    dangling_in = [] if wiring_checked else sc.get("nodes_with_no_predecessors") or []
    if dangling_in:
        errors.append(
            "Nothing feeds into: "
            f"{names('nodes_with_no_predecessors')}. Connect them from the "
            "input side."
        )
    elif not sc.get("has_unique_input_node", True):
        errors.append("The diagram needs exactly one input node.")
    dangling_out = [] if wiring_checked else sc.get("nodes_with_no_successors") or []
    if dangling_out:
        errors.append(
            "These nodes don't lead anywhere: "
            f"{names('nodes_with_no_successors')}. Connect them to the output "
            "side."
        )
    elif not sc.get("has_unique_output_node", True):
        errors.append("The diagram needs exactly one output node.")

    if sc.get("is_missing_distributions"):
        errors.append(
            "These nodes have no non-repairable model: "
            f"{names('nodes_with_no_reliability_distribution')}."
        )
    # k-of-n problems are reported by :func:`_koon_checks` (with labels, and
    # without RePyability's unformatted / misspelt messages).
    if sc.get("has_irrelevant_nodes") and not wiring_checked:
        # Wired in, but never decisive (a repeated block absorbed by another path): :func:`wiring_errors`
        # catches blocks that aren't wired in.
        warnings.append(
            "These nodes are not on any path and don't affect the result: "
            f"{names('irrelevant_nodes')}."
        )
    return errors, warnings


def validate_graph(
    graph: dict,
    resolve_subsystem: Optional[Callable[[str], dict]] = None,
) -> dict:
    """:func:`_validate_graph`, a standby block set to be simulated taken
    for its structure (a few lifetimes) and named in a warning: it's
    simulated, with Pro, when the diagram is calculated."""
    from backend.services import rbd_standby

    with rbd_standby.simulation("check") as simulated:
        out = _validate_graph(graph, resolve_subsystem)
    out = _with_needed_models(out, graph)
    out = _with_unconverted(out, graph, resolve_subsystem)
    if not out.get("empty"):
        # The vote nodes whose number needed doesn't fit their wiring, for the builder to mark on
        # the node and offer its fix (``all_must_work``: "Make it 1 of 2").
        edges = [(e.get("source"), e.get("target")) for e in graph.get("edges") or []
                 if e.get("source") and e.get("target")]
        votes = vote_node_notes(graph.get("nodes") or [], edges)
        if votes:
            out["vote_nodes"] = votes
        # One part drawn twice on parallel paths, for the builder to offer "Make it a repeat".
        copies = parallel_copies(graph)
        if copies:
            out["parallel_copies"] = copies
    if simulated and not graph.get("repairable"):
        labels = list(dict.fromkeys(b.label for b in simulated))
        out["simulated_blocks"] = labels
        out["analytic"] = False
        out["non_analytic_nodes"] = {
            **(out.get("non_analytic_nodes") or {}),
            **{label: f"standby, simulated from {rbd_standby.SIM_LIVES:,} lifetimes with Pro" for label in labels}}
    return out


def _with_unconverted(out: dict, graph: dict, resolve_subsystem=None) -> dict:
    """A check whose blocks have models in another kind of unit and no usage rate: not valid, no
    calculation, one message naming them (``needs_rate``: [{id, label, from, to}], for the app to
    link each block), never "Valid" beside a number read in the wrong unit."""
    if out.get("empty"):
        return out
    blocks = unconverted_blocks(graph)
    if resolve_subsystem is not None:
        blocks += _subsystem_unconverted(graph, resolve_subsystem, (graph or {}).get("unit"))
    if not blocks:
        return out
    errors = [e for e in out.get("errors") or [] if UNCONVERTED_MARK not in e]
    counted = _mission_counted_units(graph)
    if counted and all(normalize_unit(b["from"]) in counted for b in blocks):
        # The diagram's missions count these measures by phase (landings): the missions are worked
        # out on them; the Calculator's answers over time have nothing to count them by.
        names = ", ".join(f"“{b['label']}”" for b in blocks)
        blocks = [{**b, "from": b["from"].lower()} for b in blocks]
        note = (f"{names}: the phased missions count {blocks[0]['from']} by phase, so they are worked out "
                f"there. The Calculator's answers over time have no {blocks[0]['from']} to count, so use a "
                "mission for this diagram's figures.")
        return {**out, "errors": errors, "warnings": [*(out.get("warnings") or []), note],
                "needs_rate": blocks, "mission_counts": sorted(counted)}
    return {**out, "valid": False, "can_calculate": False, "errors": [*errors, unconverted_message(blocks)],
            "needs_rate": blocks}


def _mission_counted_units(graph: dict) -> set:
    """The measures besides time (landings, starts) that the diagram's own phases or any of its
    missions count."""
    from backend.services import rbd_mission_clock

    out: set = set()
    for phases in [graph.get("phases")] + [(m or {}).get("phases") for m in graph.get("missions") or []
                                           if isinstance(m, dict)]:
        if isinstance(phases, list):
            out |= set(rbd_mission_clock.counted_units([p for p in phases if isinstance(p, dict)]))
    return out


def _with_needed_models(out: dict, graph: dict) -> dict:
    """A check whose blocks on no life model are named once, together (``needs_model``: [{id,
    label}], so the app can link each), in place of one error per block: the diagram isn't
    calculated until each has one."""
    if out.get("empty"):
        return out
    needs = blocks_needing_models(graph)
    if not needs:
        return out
    own = tuple(f"{b['label']} has no" for b in needs)
    errors = [e for e in out.get("errors") or []
              if not e.startswith(own) and not e.startswith("These nodes have no non-repairable model")]
    return {**out, "valid": False, "can_calculate": False, "errors": [needs_models_message(needs), *errors],
            "needs_model": needs}


def _validate_graph(
    graph: dict,
    resolve_subsystem: Optional[Callable[[str], dict]] = None,
) -> dict:
    with in_unit((graph or {}).get("unit")):
        return _validate_graph_in_unit(graph, resolve_subsystem)


def _validate_graph_in_unit(
    graph: dict,
    resolve_subsystem: Optional[Callable[[str], dict]] = None,
) -> dict:
    """Check whether a builder graph is a valid, analytically solvable RBD.

    Never raises for an *expected* problem (a malformed diagram); instead it
    reports the problems so the UI can explain them and decide whether to allow
    a calculation. The shape is::

        {
          "valid": bool,            # structurally a valid RBD
          "analytic": bool,         # solvable in closed form (no simulation)
          "can_calculate": bool,    # valid (non-analytic nodes are simulated)
          "errors": [str, ...],     # blocking problems
          "warnings": [str, ...],   # non-blocking notes
          "non_analytic_nodes": {label: model_type, ...},
        }
    """
    errors: list[str] = []
    warnings: list[str] = []
    non_analytic: dict[str, str] = {}

    # Nothing to check yet (#271): one plain prompt, flagged ``empty`` so the
    # app shows it as the next step rather than as errors.
    from backend.services.rbd_graph import GAP_MESSAGES, diagram_gap

    gap = diagram_gap(graph)
    if gap:
        empty = {"valid": False, "analytic": False, "can_calculate": False, "errors": [GAP_MESSAGES[gap]],
                 "warnings": [], "non_analytic_nodes": {}, "empty": gap}
        return {**empty, "availability_routes": None} if graph.get("repairable") else empty

    nodes = graph.get("nodes") or []
    raw_edges = graph.get("edges") or []
    edges = [
        (e["source"], e["target"])
        for e in raw_edges
        if e.get("source") and e.get("target")
    ]
    component_nodes = [
        n for n in nodes if n.get("type") not in ("input", "output", None)
    ]
    if not component_nodes:
        errors.append("Add at least one component to the diagram.")
    if not edges:
        errors.append(
            "The diagram has no connections. Wire the components between the "
            "input and output."
        )

    # Build each node's reliability, collecting per-node problems (a missing
    # non-repairable model, bad parameters, an unresolved sub-system). Failed nodes get a
    # placeholder so the structural checks below can still run.
    reliabilities: dict[Any, Any] = {}
    k: dict[Any, int] = {}
    labels: dict[Any, str] = {}
    visited: set = set()
    repeats, problems = rbd_repeats.find_repeats(nodes)
    errors.extend(problems.values())
    for node in nodes:
        ntype = node.get("type")
        if ntype in ("input", "output"):
            continue
        nid = node.get("id")
        labels[nid] = (node.get("data") or {}).get("label") or nid
        if nid in repeats:
            reliabilities[nid] = repeats[nid]  # a linked copy: no model of its own
            continue
        if rbd_repeats.repeat_of(node) is not None:
            reliabilities[nid] = PerfectReliability  # a broken copy (reported above)
            continue
        # A node pinned working/failed is overridden in analysis, so it needs
        # no non-repairable model — don't flag one as missing here.
        pinned = (node.get("data") or {}).get("state") in ("working", "failed")
        if graph.get("repairable") and ntype == "component" and \
                ((node.get("data") or {}).get("model") or {}).get("kind") == "repairable":
            # A fitted repairable model (#367): checked with the repairable blocks below, the structure
            # here with a stand-in.
            reliabilities[nid] = PerfectReliability
            continue
        try:
            reliability, k_required = _node_reliability(
                node, resolve_subsystem, visited
            )
            reliabilities[nid] = reliability
            if k_required is not None:
                k[nid] = k_required
        except AnalysisError as exc:
            # A repairable diagram's standby group is no StandbyModel: the
            # non-repairable arrangement's limits (#84) don't apply to it.
            if not pinned and not (graph.get("repairable") and getattr(exc, "nonrepairable_only", False)):
                errors.append(client_message(exc))
            reliabilities[nid] = PerfectReliability  # structural placeholder

    errors.extend(_io_errors(graph))
    from backend.services import rbd_ccf_models

    errors.extend(rbd_ccf_models.overlap_errors(graph, labels))  # a block in two groups
    errors.extend(rbd_ccf_models.errors(graph, labels))  # MGL letters (#84)
    koon_errors, koon_warnings = _koon_checks(nodes, edges, labels)
    errors.extend(koon_errors)
    warnings.extend(koon_warnings)

    labels.update(rbd_repeats.copy_labels(nodes, repeats))
    wiring = wiring_errors(nodes, edges, labels)
    errors.extend(wiring)
    node_ids = {n.get("id") for n in nodes}
    too_tied = bool(edges and reliabilities and repeats) and not rbd_repeats.core_search_fits(
        edges, reliabilities, repeats, k,
        "input" if "input" in node_ids else None, "output" if "output" in node_ids else None)
    if too_tied:
        errors.append(rbd_repeats.CORE_MESSAGE)
    # An impossible voting gate leaves no path through, which RePyability
    # reports only as "RBD has no paths through!" — already explained above.
    if edges and reliabilities and not koon_errors and not too_tied:
        try:
            rbd = NonRepairableRBD(
                edges,
                reliabilities,
                k=k,
                input_node="input" if "input" in node_ids else None,
                output_node="output" if "output" in node_ids else None,
                on_infeasible_rbd="ignore",
            )
            struct_errors, struct_warnings = _structure_errors(
                rbd.structure_check, labels, wiring_checked=bool(wiring)
            )
            errors.extend(struct_errors)
            warnings.extend(struct_warnings)
            try:
                non_analytic = {
                    labels.get(n, str(n)): t
                    for n, t in rbd.get_non_analytic_nodes().items()
                }
            except Exception:
                non_analytic = {}
        except ValueError as exc:
            # e.g. a k-out-of-n setting that leaves no path through the system.
            errors.append(f"The diagram can't be solved as drawn: {_repyability_message(exc)}")
        except Exception as exc:  # pragma: no cover - defensive
            errors.append(f"The diagram could not be analysed: {client_message(exc)}")

    warnings.extend(design_warnings(graph, labels))

    repairable = bool(graph.get("repairable"))
    if repairable:
        # Availability mode is a distinct contract: every component needs a
        # repair-time distribution and only component + k-of-n blocks are
        # supported. Check that here so the Validate step reflects what
        # Calculate will actually accept.
        if repeats:
            errors.append(rbd_repeats.repairable_message(nodes, repeats))
        # Sub-system blocks: their own blocks are checked as this diagram's, by their names
        # "Sub-system › Block"; a sub-system that can't be used says why.
        inner: list = []
        if any(n.get("type") == "subsystem" for n in nodes):
            try:
                drawn = rbd_repairable_expand.expand(
                    {**graph, "nodes": [n for n in nodes if n.get("type") != "loadshare"]},
                    resolve_subsystem=resolve_subsystem)
                canvas = {n.get("id") for n in nodes}
                inner = [n for n in drawn.get("nodes") or [] if n.get("id") not in canvas
                         and "/" in str(n.get("id")) and n.get("type") != "knode"]
            except AnalysisError as exc:
                errors.append(client_message(exc))
        for node in nodes + inner:
            ntype = node.get("type")
            if ntype in ("input", "output") or node.get("id") in repeats:
                continue
            lbl = labels.get(node.get("id")) or (node.get("data") or {}).get("label") or node.get("id")
            data = node.get("data") or {}
            if ntype in ("knode", "subsystem"):
                continue
            if ntype in ("series", "parallel"):
                ntype = "component"  # n identical units, each repaired on its own: checked as one of them
            if ntype == "loadshare":
                errors.append(rbd_repairable_expand.LOADSHARE_REPAIRABLE.format(where=f"“{lbl}”"))
            elif ntype not in ("component", "standby"):
                errors.append(
                    f"“{lbl}” isn't supported in a repairable diagram — availability "
                    "uses component and standby blocks (each with a non-repairable model and a "
                    "repair time) and k-of-n gates. Switch to a non-repairable diagram to use it.")
            elif ntype == "standby" and data.get("state") not in ("working", "failed") and not data.get("repair"):
                errors.append(
                    f"“{lbl}” has no repair-time distribution. In a repairable diagram a "
                    "standby group's units are each repaired after they fail — double-click "
                    "the block to set the repair time.")
            elif (ntype == "component" and data.get("state") not in ("working", "failed")
                  and not data.get("repair") and not data.get("instant_repair")):
                errors.append(
                    f"“{lbl}” has no repair-time distribution. Repairable diagrams "
                    "analyse availability, so every component needs one (double-click "
                    "the block to set it), or mark it as repaired instantly. Structure that doesn't "
                    "fail (a frame, a base): tick Never fails in its settings to leave it out of the model.")
        from backend.services import rbd_maintenance, rbd_policies, rbd_repairable_blocks

        errors.extend(rbd_repairable_blocks.validation_errors(graph))
        errors.extend(rbd_maintenance.validation_errors(graph))
        errors.extend(rbd_policies.validation_errors(graph))
        from backend.services import rbd_sim_guard

        errors.extend(rbd_sim_guard.errors(graph))
        warnings.extend(rbd_policies.validation_warnings(graph))
        # A repairable diagram's groups take either basis (its chain splits
        # the rate whatever it is): only a malformed one is an error.
        errors.extend(_ccf_basis_checks(graph, labels)[0])
        valid = len(errors) == 0
        # ``analytic`` describes the reliability curve and stays False here;
        # how each availability figure is computed (#154: exact, numerical or
        # only by simulation) comes from RePyability's analysis_routes().
        routes, ccf_status, refusal = _availability_routes(
            graph, with_status=True, resolve_subsystem=resolve_subsystem) if valid else (None, None, None)
        if refusal:
            # RePyability refuses the diagram as drawn (a common-cause group
            # whose members aren't identical): Calculate would fail, so the
            # check fails too, in the same words.
            errors.append(refusal)
            valid = False
        if ccf_status is not None and not ccf_status["included"]:
            warnings.append(common_cause_left_out(ccf_status["groups"], ccf_status["reason"],
                                                  bool(graph.get("safety_function"))))
        return {
            "valid": valid, "analytic": False, "can_calculate": valid,
            "errors": errors, "warnings": warnings, "non_analytic_nodes": {},
            "availability_routes": routes,
        }

    # Non-repairable (reliability): common-cause groups should couple identical
    # (symmetric) components — warn if the members' non-repairable models differ.
    for msg in _ccf_symmetry_warnings(graph, labels):
        warnings.append(msg)
    basis_errors, basis_warnings = _ccf_basis_checks(graph, labels)
    errors.extend(basis_errors)
    warnings.extend(basis_warnings)

    valid = len(errors) == 0
    analytic = valid and len(non_analytic) == 0
    # Since RePyability 0.12 no node's reliability is fitted to simulated
    # lifetimes (a standby or load-sharing model with no exact or numerical
    # one is refused); cold, warm and hot standby and identical load-sharing
    # units are exact or numerical. A valid diagram is always calculable —
    # ``analytic`` only tells the UI how to label it.
    return {
        "valid": valid,
        "analytic": analytic,
        "can_calculate": valid,
        "errors": errors,
        "warnings": warnings,
        "non_analytic_nodes": non_analytic,
    }


# A unit of running time: "flight hours", "operating hrs", "engine hours", "FH".
_OPERATING_UNIT = re.compile(
    r"^(?:flight|flying|flown|operating|operation|engine|run|running|service|power[- ]?on|machine|motor|pump"
    r"|block|air|hobbs|tach)\s+(\S.*)$", re.I)
_OPERATING_ABBREV = {"fh": "hour", "fhs": "hour", "oh": "hour", "ehrs": "hour", "eh": "hour", "rh": "hour"}


def _operating_base(unit) -> Optional[str]:
    """The clock unit a unit of running time counts in ("flight hours" →
    "hour"), or None when it isn't one."""
    text = str(unit or "").strip()[:64]  # a unit name is short; bound the match
    if text.lower().rstrip(".") in _OPERATING_ABBREV:
        return _OPERATING_ABBREV[text.lower().rstrip(".")]
    m = _OPERATING_UNIT.match(text)
    return normalize_unit(m.group(1)) if m else None


def _runs_part_time(data: dict) -> bool:
    """Whether the block's Runs share (duty) is set below 100%."""
    try:
        duty = float(data.get("duty"))
    except (TypeError, ValueError):
        return False
    return 0.0 < duty < 1.0


def unit_warnings(graph: dict, labels: Optional[dict] = None) -> list:
    """Warn when a block's saved non-repairable model was fitted in a different time unit
    of another kind from the diagram's (cycles in an hours diagram): its
    parameters are read in the diagram's unit. A unit of the same kind
    (months in an hours diagram) is converted before the analysis
    (:mod:`backend.services.model_units`), so it isn't warned about. Blank
    units on either side are unknown, not a mismatch.

    A model in running time ("flight hours") on a repairable diagram in the
    same clock unit ("hours") is no mismatch when the block's Runs share
    (duty) is set: its life is counted in operating time, which runs at that
    share of the diagram's clock. Without a Runs share it is read as if it
    ran all the time, and the warning says to set one."""
    diagram = normalize_unit(graph.get("unit"))
    if diagram is None:
        return []
    repairable = bool(graph.get("repairable"))
    out = []
    for node in graph.get("nodes") or []:
        data = node.get("data") or {}
        model = data.get("model")
        if not isinstance(model, dict):
            continue
        model_unit = normalize_unit(model.get("unit"))
        if model_unit is None or model_unit == diagram:
            continue
        if model_units.convert_model(model, graph.get("unit"))[1] is not None:
            continue  # converted to the diagram's unit before the analysis (model_units)
        running = _operating_base(model.get("unit")) == diagram
        if running and repairable and _runs_part_time(data):
            continue  # the duty turns the diagram's clock into running time
        if _needs_rate(model, graph.get("unit")):
            continue  # refused until it has a usage rate (unconverted_blocks), never read as it is
        label = (labels or {}).get(node.get("id")) or data.get("label") or node.get("id")
        name = f" “{model['name']}”" if model.get("name") else ""
        in_diagram = unit_in_text(graph.get("unit"))
        fitted = unit_in_text(model.get("unit"))
        if running and repairable:
            out.append(
                f"“{label}” uses the saved model{name}, fitted in {fitted}, on a diagram in {in_diagram}: "
                f"with no Runs share set it is read as running all the time (each of the diagram's {in_diagram} "
                f"counted as one of its {fitted}). Set the share of the time it runs (Runs, %) in the "
                "maintenance plan, or use a model in the diagram's unit.")
            continue
        out.append(
            f"“{label}” uses the saved model{name}, fitted in {fitted}, but the "
            f"diagram's unit is {in_diagram} — its parameters are read as "
            f"{in_diagram}, not converted. Use a model in the diagram's unit, or "
            "change the diagram's unit.")
    return out


def _needs_rate(model, diagram_unit) -> bool:
    """Whether a block's model counts in a unit of another kind from the diagram's (cycles,
    landings or starts in an hours diagram) with no usage rate to convert it: its numbers would be
    read as the diagram's unit, so nothing is worked out from it. A model in running time of the
    diagram's own unit ("flight hours" in hours) is a warning instead (unit_warnings)."""
    if not isinstance(model, dict) or not model_units.convertible_kind(model):
        return False
    if not model_units.other_kind(model.get("unit"), diagram_unit):
        return False
    if _operating_base(model.get("unit")) == normalize_unit(diagram_unit):
        return False
    return model_units.usage_rate(model) is None


def unconverted_blocks(graph: dict, labels: Optional[dict] = None, prefix: str = "") -> list:
    """The blocks whose model counts in a unit of another kind from the diagram's and has no usage
    rate (:func:`_needs_rate`): ``[{id, label, from, to}]``, in the diagram's order."""
    diagram = (graph or {}).get("unit")
    # A mission whose phases count this measure (landings) runs such a block on it: no rate needed.
    counted = set((graph or {}).get("_mission_counts") or [])
    out = []
    for node in (graph or {}).get("nodes") or []:
        if not isinstance(node, dict):
            continue
        data = node.get("data") or {}
        model = data.get("model")
        if not _needs_rate(model, diagram) or normalize_unit(model.get("unit")) in counted:
            continue
        label = prefix + str((labels or {}).get(node.get("id")) or data.get("label") or node.get("id"))
        out.append({"id": node.get("id"), "label": label, "from": unit_in_text(model.get("unit")),
                    "to": unit_in_text(diagram)})
    return out


#: In every :func:`unconverted_message` (so the check lists it once).
UNCONVERTED_MARK = "on the phases of a mission"


def unconverted_message(blocks: list) -> str:
    """What to do about blocks in another unit, in plain words, naming each. Usage counts are phase
    behaviour (Derryn, 1 Dec 2026): the phases' counts come first, a block's usage rate only as the
    fallback for answers over time."""
    one = blocks[0]
    per = singular_unit(one["to"]) or one["to"]
    if len(blocks) == 1:
        return (f"“{one['label']}” has a model in {one['from']}, but this diagram counts in {one['to']}, so nothing "
                f"is worked out from it yet. Count its {one['from']} on the phases of a mission (each phase's "
                f"{one['from']} box); as a fallback for answers over time, give the block a usage rate "
                f"({one['from']} per {per}), or use a model in {one['to']}.")
    names = ", ".join(f"“{b['label']}” ({b['from']})" for b in blocks)
    return (f"These blocks have models in another unit from this diagram's {one['to']}: {names}. Nothing is worked "
            f"out from them yet. Count those measures on the phases of a mission (each phase has a box for each); "
            f"as a fallback for answers over time, give each block a usage rate, or use models in {one['to']}.")


def refuse_unconverted(graph: dict, resolve_subsystem=None) -> None:
    """Raise :class:`AnalysisError` when a block (or a sub-system's block) has a model in a unit of
    another kind and no usage rate: never a number read in the wrong unit."""
    blocks = unconverted_blocks(graph)
    if resolve_subsystem is not None:
        blocks += _subsystem_unconverted(graph, resolve_subsystem, (graph or {}).get("unit"))
    if blocks:
        raise AnalysisError(unconverted_message(blocks))


def _subsystem_unconverted(graph: dict, resolve_subsystem, unit, prefix: str = "",
                           visited: frozenset = frozenset()) -> list:
    out: list = []
    for node in (graph or {}).get("nodes") or []:
        if not isinstance(node, dict) or node.get("type") != "subsystem":
            continue
        data = node.get("data") or {}
        sub_id = (data.get("rbd") or {}).get("id")
        if not sub_id or sub_id in visited:
            continue
        try:
            sub = resolve_subsystem(sub_id)
        except Exception:  # noqa: BLE001 - the analysis reports a missing sub-system itself
            sub = None
        if not isinstance(sub, dict):
            continue
        label = prefix + str(data.get("label") or node.get("id")) + " › "
        out += unconverted_blocks({**sub, "unit": unit}, prefix=label)
        out += _subsystem_unconverted(sub, resolve_subsystem, unit, label, visited | {sub_id})
    return out


def unit_conversions(graph: dict, resolve_subsystem=None) -> list:
    """Each block model the analysis converts to the diagram's unit (a model fitted in days on a
    diagram in hours), in its sub-systems too when they can be resolved: ``[{"id", "label",
    "from", "to", "factor", "repair", "note"}]`` (:mod:`backend.services.model_units`)."""
    _, out = model_units.convert_graph(graph)
    return out + model_units.subsystem_conversions(graph, resolve_subsystem)


_REDUNDANCY_WORDS = re.compile(r"\b(duty|stand-?by|spare|back-?up|redundant)\b", re.I)
# A trailing unit identifier: "Pump A", "Pump-2", "P2", "Train ii", "Fan left":
# a token after separators, or a number straight after the name.
_UNIT_TOKEN = re.compile(r"[a-h]|\d+|i{1,3}|iv|left|right|port|starboard|north|"
                         r"south|east|west|primary|secondary|upper|lower")
_UNIT_SEPARATORS = "-_#/."
_STEM_END = frozenset("abcdefghijklmnopqrstuvwxyz0123456789")
_BLOCK_TYPES = ("component", "series", "parallel", "standby", "subsystem", "loadshare")
#: The builder's own names for a new block ("Component 3"): not a user's
#: naming, so no sign of a redundant pair (#289).
_AUTO_LABEL = re.compile(r"^\s*component\s+\d+\s*$", re.I)
#: Blocks that are themselves redundancy: a "duty/standby" in their label
#: describes their own units, not a partner wired next to them (#183).
_REDUNDANT_TYPES = ("parallel", "standby", "loadshare")


def _drop_parentheticals(text: str) -> str:
    """``text`` with each "(...)" replaced by a space; an unclosed "(" stays."""
    out, i = [], 0
    while True:
        start = text.find("(", i)
        end = text.find(")", start + 1) if start >= 0 else -1
        if end < 0:
            out.append(text[i:])
            return "".join(out)
        out.append(text[i:start] + " ")
        i = end + 1


def _unit_split(s: str) -> Optional[tuple[str, str]]:
    """``(stem, unit)`` when ``s`` ends in a unit identifier (``_UNIT_TOKEN``
    after separators, or digits straight after the name), else None. The
    shortest stem ending in a letter or digit wins. Read by hand from the
    end, so the time taken grows only with the label's length."""
    def is_sep(ch: str) -> bool:
        return ch.isspace() or ch in _UNIT_SEPARATORS

    n, found, unit = len(s), None, None
    # A token after separators: the trailing run of non-separators.
    j = n
    while j > 0 and not is_sep(s[j - 1]):
        j -= 1
    i = j
    while i > 0 and is_sep(s[i - 1]):
        i -= 1
    if j < n and i < j and i > 0 and s[i - 1] in _STEM_END and _UNIT_TOKEN.fullmatch(s[j:]):
        found, unit = i, s[j:]
    # Digits straight after the name ("p2"): the earliest split leaving only digits.
    d = n
    while d > 0 and s[d - 1].isdecimal():
        d -= 1
    for k in range(max(d, 1), n):
        if found is not None and k >= found:
            break
        if s[k - 1] in _STEM_END:
            found, unit = k, s[k:]
            break
    return None if found is None else (s[:found], unit)


def _label_stem(label: str) -> tuple[str, Optional[str]]:
    """``(stem, unit suffix)`` of a block label, ignoring parentheticals and
    redundancy words: "Pump B (standby)" -> ("pump", "b")."""
    s = _drop_parentheticals(str(label or "").lower())
    s = re.sub(r"\s+", " ", _REDUNDANCY_WORDS.sub(" ", s)).strip(" -_#/.")
    split = _unit_split(s)
    if split is None:
        return s, None
    return split[0].strip(" -_#/."), split[1]


def series_redundancy_warnings(graph: dict, labels: Optional[dict] = None) -> list:
    """Warn (never block) when blocks wired directly in series look like
    redundant units — labels that differ only by a trailing A/B, 1/2, i/ii,
    left/right…, or that call one of them duty/standby/spare/backup/redundant.
    Redundancy wired in series makes the system look far less reliable than
    it is. Only directly adjacent series blocks (the one's sole output feeding
    the other's sole input) are compared, to keep false positives low; and a
    standby, parallel or load-sharing block's own "duty/standby" label
    describes its units, so it doesn't count (#183).

    One warning per run of like blocks: "Motor 1" to "Motor 4" in a row is one
    thing to check, not three pairs."""
    return [text for _, text in series_redundancy_runs(graph, labels)]


def series_redundancy_runs(graph: dict, labels: Optional[dict] = None) -> list:
    """Each :func:`series_redundancy_warnings` warning with the blocks it is
    about: ``[(node ids in order, warning text)]``."""
    nodes = {n.get("id"): n for n in graph.get("nodes") or []}
    edges = [(e.get("source"), e.get("target")) for e in graph.get("edges") or []
             if e.get("source") in nodes and e.get("target") in nodes]
    outdeg: dict = {}
    indeg: dict = {}
    for s, t in edges:
        outdeg[s] = outdeg.get(s, 0) + 1
        indeg[t] = indeg.get(t, 0) + 1

    def label(nid):
        return (labels or {}).get(nid) or (nodes[nid].get("data") or {}).get("label") or str(nid)

    # Each flagged pair, by its first block: (second block, why, what makes a run of it).
    flagged: dict = {}
    for s, t in edges:
        if s in flagged or outdeg.get(s) != 1 or indeg.get(t) != 1:
            continue
        if nodes[s].get("type") not in _BLOCK_TYPES or nodes[t].get("type") not in _BLOCK_TYPES:
            continue
        la, lb = label(s), label(t)
        # Said on the tree to be every one needed (a set where all are needed): answered, no warning.
        said = (nodes[s].get("data") or {}).get("all_needed")
        if said and said == (nodes[t].get("data") or {}).get("all_needed"):
            continue
        auto = bool(_AUTO_LABEL.match(la) or _AUTO_LABEL.match(lb))
        (stem_a, tok_a), (stem_b, tok_b) = _label_stem(la), _label_stem(lb)
        if not auto and stem_a and stem_a == stem_b and tok_a != tok_b:
            flagged[s] = (t, "named as units of one item, with a different unit suffix", ("stem", stem_a))
        elif any(_REDUNDANCY_WORDS.search(lab) and nodes[nid].get("type") not in _REDUNDANT_TYPES
                 for nid, lab in ((s, la), (t, lb))):
            flagged[s] = (t, "one is labelled duty, standby, spare, backup or redundant", ("word",))

    out = []
    follows = {(t, kind) for t, _, kind in flagged.values()}
    for s, (t, why, kind) in flagged.items():
        if (s, kind) in follows:
            continue  # inside a run: told from its first block
        run = [s, t]
        while run[-1] in flagged and flagged[run[-1]][2] == kind and flagged[run[-1]][0] not in run:
            run.append(flagged[run[-1]][0])
        names = [f"“{label(nid)}”" for nid in run]
        if len(run) == 2:
            out.append((run, (
                f"{names[0]} and {names[1]} are wired in series ({why}): are both needed? If either one can do "
                "the job, put them in parallel (or use a standby or k-of-n node); if both must work, mark them "
                "both needed and this isn't asked again.")))
        else:
            out.append((run, (
                f"{', '.join(names[:-1])} and {names[-1]} are wired in series ({why}): are all of them needed? "
                "If fewer than all of them can do the job, put them in parallel (or use a standby or k-of-n node); "
                "if every one must work, mark them all needed and this isn't asked again.")))
    return out


def _copy_named(la: str, lb: str) -> bool:
    """Whether two labels could name one part drawn twice: the same label, or one
    the other's name with a bare copy number ("Power supply", "Power supply 2").
    Labels that differ by a unit suffix ("Pump A", "Pump B"; "Motor 1", "Motor 2";
    left/right) name separate units, so they never do."""
    a = re.sub(r"\s+", " ", str(la or "").lower()).strip()
    b = re.sub(r"\s+", " ", str(lb or "").lower()).strip()
    if a == b:
        return True
    short, long_ = sorted((a, b), key=len)
    return bool(short) and re.fullmatch(re.escape(short) + r"[ _#-]*\d+", long_) is not None


def _separate_pairs(graph: dict) -> set:
    """Pairs the user has said are separate units ("They're separate units": a component's
    ``data.separate_from``, the ids it isn't a copy of), as frozensets: never asked about again."""
    out = set()
    for n in graph.get("nodes") or []:
        for other in (n.get("data") or {}).get("separate_from") or []:
            out.add(frozenset((str(n.get("id")), str(other))))
    return out


def parallel_copies(graph: dict, labels: Optional[dict] = None) -> list[dict]:
    """Components that look like one part drawn twice on parallel paths, counted as two::

        [{"ids": [original id, copy id], "labels": [..], "message": str}]

    A pair is two ordinary (not repeated) components with the same life model whose labels could
    name one part drawn twice (:func:`_copy_named`: "Power supply", "Power supply 2"; never "Pump A",
    "Pump B"), where neither feeds the other (so they're on parallel paths) but they aren't a plain
    side-by-side pair either: a pair fed by the same blocks and feeding the same blocks is ordinary
    redundancy (two of these pumps), which "Copy of it beside it" makes. A repeat block counts as
    its original when the feeds are compared, so two pumps fed by one supply drawn once plus a
    repeat are such a plain pair. One supply feeding two trains, drawn once in each train, is the
    case caught: as drawn it is two independent supplies. A question only: two identical trains
    each with their own supply are drawn the same way, and a pair the user marked as separate
    units (a component's ``data.separate_from``) is never asked again. Repeat block is the fix
    (non-repairable diagrams; a repairable diagram can't take repeats, so it isn't asked there)."""
    if graph.get("repairable") or isinstance(graph.get("network"), dict):
        return []
    import json

    nodes = {n.get("id"): n for n in graph.get("nodes") or [] if n.get("id") is not None}

    def unit(nid):
        """A repeat block stands for its original: one unit, wherever it is drawn."""
        orig = rbd_repeats.repeat_of(nodes[nid])
        return orig if orig is not None and orig in nodes else nid

    succ: dict = {}
    pred: dict = {}
    for e in graph.get("edges") or []:
        s, t = e.get("source"), e.get("target")
        if s in nodes and t in nodes:
            succ.setdefault(s, set()).add(t)
            pred.setdefault(t, set()).add(s)

    def label(nid):
        return (labels or {}).get(nid) or (nodes[nid].get("data") or {}).get("label") or str(nid)

    groups: dict = {}
    for nid, node in nodes.items():
        data = node.get("data") or {}
        if node.get("type") != "component" or rbd_repeats.repeat_of(node) is not None:
            continue
        if data.get("state") in ("working", "failed") or not data.get("model"):
            continue
        if nid not in succ or nid not in pred:
            continue  # not wired in: the "not connected" check says so
        lab = label(nid)
        if _AUTO_LABEL.match(lab):
            continue
        stem = _label_stem(lab)[0]
        if not stem:
            continue
        key = (stem, json.dumps(data.get("model"), sort_keys=True, default=str))
        groups.setdefault(key, []).append(nid)

    def reach(start):
        seen, todo = set(), [start]
        while todo:
            for nxt in succ.get(todo.pop(), ()):
                if nxt not in seen:
                    seen.add(nxt)
                    todo.append(nxt)
        return seen

    def feeds(nid, side):
        return {unit(x) for x in side.get(nid, ())}

    separate = _separate_pairs(graph)
    out = []
    for ids in groups.values():
        if len(ids) < 2:
            continue
        downstream = {nid: reach(nid) for nid in ids}
        for a, b in combinations(ids, 2):
            if frozenset((str(a), str(b))) in separate:
                continue  # the user said they're separate units
            if not _copy_named(label(a), label(b)):
                continue  # "Pump A" and "Pump B": two units by name
            if b in downstream[a] or a in downstream[b]:
                continue  # in series: the series check's business
            if feeds(a, pred) == feeds(b, pred) and feeds(a, succ) == feeds(b, succ):
                continue  # a plain side-by-side pair: ordinary redundancy
            # The original is the one named without a number ("Power supply" before "Power supply 2").
            first, second = sorted((a, b), key=lambda nid: (_label_stem(label(nid))[1] is not None, label(nid)))
            la, lb = label(first), label(second)
            out.append({"ids": [first, second], "labels": [la, lb], "message": (
                f"“{la}” and “{lb}” have the same model and sit on parallel paths, so they're counted as two "
                f"separate units that fail on their own. Are they the same part drawn twice (one supply "
                f"feeding two trains)? If so, make “{lb}” a Repeat block of “{la}”, and it counts once.")})
            break  # one question per like group is enough
    return out


def parallel_copy_warnings(graph: dict, labels: Optional[dict] = None) -> list:
    """The messages of :func:`parallel_copies`."""
    return [x["message"] for x in parallel_copies(graph, labels)]


def design_warnings(graph: dict, labels: Optional[dict] = None) -> list:
    """Non-blocking modelling warnings that need no analysis: every warning
    here also appears in :func:`validate_graph`'s list."""
    return (unit_warnings(graph, labels) + series_redundancy_warnings(graph, labels)
            + parallel_copy_warnings(graph, labels) + switch_warnings(graph))


def switch_warnings(graph: dict) -> list:
    """A one-shot block wired straight into or out of a standby group: charged on every mission even
    when no changeover happens. If it only acts at a changeover (a switch), its chance belongs in the
    group's chance a spare starts."""
    nodes = {n.get("id"): n for n in graph.get("nodes") or []}
    shots = {b["id"]: b for b in rbd_one_shot.blocks(graph)}
    out = []
    for e in graph.get("edges") or []:
        a, b = e.get("source"), e.get("target")
        pair = (a, b) if a in shots else (b, a) if b in shots else None
        if pair is None or (nodes.get(pair[1]) or {}).get("type") != "standby":
            continue
        shot = shots[pair[0]]
        group = (nodes[pair[1]].get("data") or {}).get("label") or pair[1]
        text = (f"{shot['label']} is a one-shot block in series with the standby group {group}: it is charged on "
                f"every mission, even when no changeover happens. If it only acts at a changeover (a switch), "
                f"multiply its chance into the group's Chance a spare starts instead and remove the block.")
        if text not in out:
            out.append(text)
    return out


def _ccf_symmetry_warnings(graph: dict, labels: dict) -> list:
    """Beta-factor common cause assumes symmetric groups (identical member
    models). Warn when a group's members carry different non-repairable models."""
    out = []
    by_id = {n.get("id"): (n.get("data") or {}) for n in (graph.get("nodes") or [])}

    def _model_key(nid):
        m = (by_id.get(nid) or {}).get("model") or {}
        # Compare the distribution + parameter values (a saved model by its id).
        if m.get("modelId"):
            return ("saved", m.get("modelId"))
        params = tuple(sorted((p.get("name"), round(float(p.get("value")), 6))
                              for p in (m.get("params") or []) if p.get("name") is not None))
        return (m.get("distribution_id"), params)

    for g in graph.get("ccf_groups") or []:
        members = [m for m in (g.get("members") or []) if m in by_id]
        if len(members) < 2 or isinstance(g.get("shocks"), dict):
            continue  # shocks are added to each member's own life, so the members needn't be alike
        keys = {_model_key(m) for m in members}
        if len(keys) > 1:
            names = ", ".join(labels.get(m, str(m)) for m in members)
            out.append(
                f"Common-cause group ({names}) mixes different non-repairable models. The "
                "beta-factor model assumes identical redundant components, so give "
                "them the same model for a meaningful result.")
    return out


def _ccf_basis_checks(graph: dict, labels: dict) -> tuple[list[str], list[str]]:
    """``(errors, warnings)`` on the common-cause groups' basis (#210) in a
    non-repairable diagram: a basis that isn't rate or probability is an
    error; the probability basis is warned of, since over a lifetime it
    overstates a redundant group's reliability and leaves the MTTF undefined."""
    errors, warnings_ = [], []
    for g in graph.get("ccf_groups") or []:
        if not isinstance(g, dict):
            continue
        names = ", ".join(labels.get(m, str(m)) for m in g.get("members") or [])
        try:
            basis = ccf_basis(g)
        except AnalysisError:
            errors.append(f"Common-cause group ({names}): basis must be 'rate' or 'probability'; "
                          f"got {g.get('basis')!r}.")
            continue
        if basis == "probability":
            warnings_.append(
                f"Common-cause group ({names}) splits each member's failure probability (probability "
                "basis): a rare-event model for a short mission or proof-test interval. Over a lifetime it "
                "makes the group more reliable than it is, and the MTTF isn't given — set its basis to rate "
                "for lifetime figures.")
    return errors, warnings_


def _joint_hi(node) -> Optional[float]:
    """A condition-based block's time bound, from now: the time by which it
    has failed with probability 0.99, or, when its survival levels off above
    0.01, ten Weibull scales on (as SurPyval's own default grid for a
    prediction does), so the curve shows it levelling off."""
    try:
        v = float(np.asarray(node.qf(0.99)).item())
    except Exception:  # noqa: BLE001
        v = np.nan
    if np.isfinite(v) and v > 0:
        return v
    # Levels off: far enough out to show the plateau.
    try:
        jm = node.model
        return 10.0 * float(jm.params[jm.parameter_names.index("alpha")])
    except Exception:  # noqa: BLE001
        return None


def _model_hi(model) -> Optional[float]:
    """A sensible upper time bound for a single node's reliability."""
    if isinstance(model, AsOfNow):
        hi = _model_hi(model.model)
        return model.s + hi if hi else None
    if _is_joint_node(model):
        return _joint_hi(model)
    hi = getattr(model, "_hi", None)
    if hi:
        return float(hi)
    qf = getattr(model, "qf", None)
    if callable(qf):
        try:
            v = float(np.asarray(qf(0.99)).item())
            if np.isfinite(v) and v > 0:
                return v
        except Exception:
            pass
    mean = getattr(model, "mean", None)
    if callable(mean):
        try:
            v = float(mean())
            if np.isfinite(v) and v > 0:
                return v * 3.0
        except Exception:
            pass
    return None


def _remaining_hi(model, age: float) -> Optional[float]:
    """A sensible upper bound for a block's *remaining* life at ``age``: the
    time from now its conditional reliability R(age + t) / R(age) falls to 1%.
    Shorter than the from-new bound for a worn block; longer for one whose
    hazard falls with age. None when the model can't say (the caller then
    uses the from-new bound)."""
    try:
        r_age = float(np.asarray(model.sf(age)).item())
        if not (0.0 < r_age <= 1.0):
            return None
        v = float(np.asarray(model.qf(1.0 - 0.01 * r_age)).item()) - float(age)
    except Exception:  # noqa: BLE001 - no sf/qf (a sub-system, say)
        return None
    return v if np.isfinite(v) and v > 0 else None


# The reliability the default evaluation time is found at.
DEFAULT_EVALUATION_RELIABILITY = 0.9


def parse_evaluate_at(value) -> Optional[float]:
    """The time the importance measures are asked for at, or None for the
    default. Raises :class:`AnalysisError`."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AnalysisError(f"The time to evaluate at must be a positive number; got {value!r}.")
    v = float(value)
    if not (np.isfinite(v) and v > 0.0):
        raise AnalysisError(f"The time to evaluate at must be a positive number; got {value!r}.")
    return v


def default_evaluation_time(system, grid, system_sf, s: float = 0.0, **sf_kwargs) -> tuple[float, str]:
    """The one time a diagram's read-outs default to — the importance
    measures, the common-cause comparison and the fault tree — and how it was
    chosen: ``(time, basis)``.

    It is the time the system reliability falls to 90%, solved exactly
    (``"reliability_90"``) so it doesn't move with the number of points on
    the time axis. When the reliability doesn't cross 90% on the axis (it
    starts below it as of now, or the axis ends first), it is the point on
    the axis where the reliability is closest to 90% (``"closest_to_90"``),
    or the middle of the axis when that point is a certain 0 or 1
    (``"axis_midpoint"``).
    """
    from scipy.optimize import brentq

    grid = np.asarray(grid, dtype=float)
    sf = np.asarray(system_sf, dtype=float)
    target = DEFAULT_EVALUATION_RELIABILITY
    if sf.size and np.isfinite(sf[0]) and sf[0] > target:
        below = np.nonzero(np.isfinite(sf) & (sf <= target))[0]
        if below.size:
            i = int(below[0])
            lo, hi = float(grid[i - 1]), float(grid[i])

            def gap(t):
                return float(_conditional_sf(system, np.array([float(t)]), s, **sf_kwargs)[0]) - target

            try:
                with np.errstate(all="ignore"):
                    g_lo, g_hi = gap(lo), gap(hi)
                    if g_hi == 0.0:
                        return hi, "reliability_90"
                    if g_lo > 0.0 > g_hi:
                        root = float(brentq(gap, lo, hi, xtol=1e-12 * max(hi, 1.0), rtol=1e-12))
                        if np.isfinite(root):
                            return root, "reliability_90"
            except Exception:  # noqa: BLE001 - fall back to the axis point below
                pass
    idx = int(np.argmin(np.abs(sf - target)))
    if not (0.0 < sf[idx] < 1.0):
        return float(grid[len(grid) // 2]), "axis_midpoint"
    return float(grid[idx]), "closest_to_90"


def _time_grid(reliabilities: dict, t_max: Optional[float] = None,
               ages: Optional[dict] = None) -> np.ndarray:
    """Time grid from 0 to ``t_max``. When ``t_max`` isn't given (or isn't
    positive) it is auto-derived from the nodes' own time scales — for a
    block given an age (As of now), its remaining life from that age."""
    if t_max is not None and np.isfinite(t_max) and t_max > 0:
        hi = float(t_max)
    else:
        ages = ages or {}

        def node_hi(nid, m):
            if nid in ages:
                return _remaining_hi(m, ages[nid]) or _model_hi(m)
            return _model_hi(m)

        his = [hi for nid, m in reliabilities.items() if (hi := node_hi(nid, m))]
        hi = max(his) if his else 1.0
    return np.linspace(0.0, hi, _GRID_POINTS)


def _system_horizon(rbd, ceiling: float, s: float = 0.0, **sf_kwargs) -> float:
    """An axis end sized to the *system*, not its longest-lived component.

    ``_time_grid`` bounds the axis by the nodes' own time scales, so one very
    reliable block (e.g. a pressure vessel at 1e-6/h) stretches it to millions
    of hours while the system is long dead — the curve becomes a cliff at the
    left edge and importances are read where everything has failed. Search a
    log-spaced grid up to that ceiling for where system reliability first falls
    to 1%, and end the axis a little beyond it. Falls back to the ceiling when
    the system never gets that low within it, or starts already failed.
    """
    if not (ceiling and np.isfinite(ceiling) and ceiling > 0):
        return ceiling
    probe = np.geomspace(ceiling * 1e-6, ceiling, 400)
    try:
        sf = _conditional_sf(rbd, probe, s, **sf_kwargs)
    except Exception:  # pragma: no cover - fall back to the component bound
        return ceiling
    if not np.all(np.isfinite(sf)) or sf[0] < 0.01:
        return ceiling
    below = np.nonzero(sf <= 0.01)[0]
    if below.size == 0:
        return ceiling
    return float(min(ceiling, probe[below[0]] * 1.15))


def _conditional_sf(model, times, s: float = 0.0, **sf_kwargs) -> np.ndarray:
    """Survival of a model over ``times``, conditioned on having survived to
    ``s`` when ``s > 0``.

    The RBD (``rbd.cs``) and most node reliabilities — SurPyval
    distributions, the redundancy/PH adapters, standby nodes and nested RBDs —
    expose ``cs(x, X)``, so the conditional survival ``R(t | s)`` is delegated
    to that method. A model without one (a wear process, SurPyval's
    ``GammaProcessModel``/``WienerProcessModel``, whose life is the first
    passage to its limit) gets ``R(s + t) / R(s)`` from its ``sf``: the chance
    it lasts ``t`` more given it lasted to ``s``. With ``s == 0`` this is just
    ``R(t)``. ``sf_kwargs`` (e.g. ``working_nodes``/``broken_nodes``) are
    forwarded to the RBD's ``sf``/``cs`` — pass none for a plain node model.
    """
    times = np.atleast_1d(np.asarray(times, dtype=float))
    if not s or s <= 0:
        return np.asarray(model.sf(times, **sf_kwargs), dtype=float)
    if callable(getattr(model, "cs", None)):
        out = np.asarray(model.cs(times, float(s), **sf_kwargs), dtype=float)
    else:
        out = np.asarray(conditional_survival(model, times, float(s)), dtype=float)
    out = np.where(np.isfinite(out), out, 0.0)
    return np.clip(out, 0.0, 1.0)


# ---------------------------------------------------------------------------
# Path and cut sets on large diagrams
# ---------------------------------------------------------------------------
# RePyability (0.9+) evaluates any diagram exactly and fast: series–parallel
# parts reduce to closed-form modules, so even 10^9 path sets cost
# milliseconds. What can still explode is *listing* the sets: path sets
# multiply with redundancy in series (30 duplicated stages have 2^30), cut sets
# with long chains in parallel (4 chains of 40 blocks have 40^4). They're
# counted exactly first, from the same decomposition, and enumerated only when
# that's sensible; otherwise the lowest-order cut sets are found directly —
# they're what an engineer reads cut sets for, and they dominate the
# Fussell–Vesely importance, which is a sum over cut sets.
_MAX_ENUMERATED_SETS = 20_000
_LISTED_SETS = 200  # shown in the result, smallest first; the count is always given
_LOW_ORDER_CUT_MAX = 3
_LOW_ORDER_CANDIDATES_MAX = 250_000


def _set_counts(rbd) -> tuple[Optional[int], Optional[int]]:
    """``(minimal path sets, minimal cut sets)`` counted from RePyability's
    modular decomposition without enumerating them — the recursion of its
    ``Decomposition._families`` with sizes instead of lists (series adds,
    parallel multiplies, k-of-n sums products over the needed members). Exact
    for a series–parallel diagram; an upper bound over a non-reducible core.
    ``(None, None)`` if the (private) decomposition isn't available. The sets
    are counted on the structure RePyability reads them from: since 0.12
    (#198) its junctions (voting gates) are folded in as always working, so
    they are in no cut or path set."""
    try:
        from repyability.rbd.modular import KOON, NODE, SERIES

        dec = rbd._set_structure() if hasattr(rbd, "_set_structure") else rbd._decomposition()
        if dec.always_works:
            return 1, 0

        def counts(paths: bool) -> list:
            out: list = [0] * len(dec.terms)
            for i, term in enumerate(dec.terms):
                if term[0] == NODE:
                    out[i] = 1
                    continue
                members = [out[c] for c in term[1]]
                if term[0] == KOON:
                    size = term[2] if paths else len(members) - term[2] + 1
                    out[i] = sum(_product(chosen) for chosen in combinations(members, size))
                elif (term[0] == SERIES) == paths:
                    out[i] = _product(members)
                else:
                    out[i] = sum(members)
            return out

        result = []
        for paths in (True, False):
            fam = counts(paths)
            if dec.root is not None:
                result.append(fam[dec.root])
            else:
                core = dec.core if paths else dec.core_cut_sets()
                result.append(sum(_product(fam[c] for c in chosen) for chosen in core or []))
        return result[0], result[1]
    except Exception:  # noqa: BLE001 - fall back to conservative listing
        return None, None


def _product(values) -> int:
    out = 1
    for v in values:
        out *= v
    return out


def _low_order_cut_sets(rbd, max_order: int = _LOW_ORDER_CUT_MAX) -> list:
    """Minimal cut sets of up to ``max_order`` components, found by evaluating
    the structure function: a set of components is a cut set iff the system
    fails with them failed and everything else working. Every candidate of a
    given size is one column of a single vectorised exact evaluation.
    Junctions (perfect voting gates) never fail, so they are in no cut set
    (RePyability 0.12, #198) and aren't candidates."""
    junctions = rbd._junctions() if hasattr(rbd, "_junctions") else frozenset()
    comps = sorted((n for n in rbd.nodes
                    if n not in (rbd.input_node, rbd.output_node) and n not in junctions), key=str)
    if not comps:
        return []
    found: list[int] = []  # bitmasks, for the minimality (superset) check
    out: list[frozenset] = []
    for k in range(1, max_order + 1):
        if comb(len(comps), k) > _LOW_ORDER_CANDIDATES_MAX:
            break
        cands = []
        for cand in combinations(range(len(comps)), k):
            mask = 0
            for i in cand:
                mask |= 1 << i
            if not any(f & mask == f for f in found):
                cands.append((cand, mask))
        for start in range(0, len(cands), 20_000):
            chunk = cands[start:start + 20_000]
            probs = {n: np.ones(len(chunk)) for n in rbd.nodes}
            for col, (cand, _) in enumerate(chunk):
                for i in cand:
                    probs[comps[i]][col] = 0.0
            works = np.asarray(rbd.system_probability(probs), dtype=float)
            for col, (cand, mask) in enumerate(chunk):
                if works[col] < 0.5:
                    found.append(mask)
                    out.append(frozenset(comps[i] for i in cand))
    return out


def _structure_sets(rbd) -> dict:
    """The diagram's minimal path and cut sets, within listing limits:
    ``{paths, n_paths, cuts, n_cuts, cuts_complete}`` (``n_*`` None when the
    count isn't known)."""
    n_paths, n_cuts = _set_counts(rbd)
    paths = None
    if n_paths is not None and n_paths <= _MAX_ENUMERATED_SETS:
        paths = list(rbd.get_min_path_sets(include_in_out_nodes=False))
        n_paths = len(paths)
    if n_cuts is not None and n_cuts <= _MAX_ENUMERATED_SETS:
        cuts = list(rbd.get_min_cut_sets(include_in_out_nodes=False))
        return {"paths": paths, "n_paths": n_paths, "cuts": cuts,
                "n_cuts": len(cuts), "cuts_complete": True}
    return {"paths": paths, "n_paths": n_paths, "cuts": _low_order_cut_sets(rbd),
            "n_cuts": n_cuts, "cuts_complete": False}


def block_failure_order(node: Optional[dict]) -> int:
    """How many of a block's own units must fail before the block fails: 1 for a component or a
    series block, ``n`` for ``n`` active copies (parallel), the spares plus one for a standby block,
    and ``units - k + 1`` for a load-sharing group needing ``k``. A cut set holding only blocks of
    order 1 is a single point of failure; a block with copies inside it isn't one, though it is a
    node of its own in the diagram's cut sets."""
    if not isinstance(node, dict):
        return 1
    ntype = node.get("type")
    data = node.get("data") or {}
    try:
        if ntype == "parallel":
            return max(int(data.get("n") or 1), 1)
        if ntype == "standby":
            from backend.services import rbd_standby

            return rbd_standby.spare_count(data) + 1
        if ntype == "loadshare":
            units = max(int(data.get("units") or 2), 2)
            k = max(int(data.get("k") or 1), 1)
            return max(units - k + 1, 1)
    except (TypeError, ValueError):
        return 1
    return 1


def single_points(cuts, nodes_by_id: dict) -> list:
    """The cut sets that are single points of failure: one member, and that member fails on one
    unit's failure (:func:`block_failure_order`). A common-cause group's shared cause or a shock
    alone is one too."""
    out = []
    for cut in cuts:
        if len(cut) != 1:
            continue
        (nid,) = tuple(cut)
        if is_common_cause_event(nid) or is_shock_node(nid) or block_failure_order(nodes_by_id.get(nid)) == 1:
            out.append(nid)
    return out


def is_common_cause_event(nid) -> bool:
    """Whether a cut-set member is a common-cause group's shared cause (beta factor, MGL or
    alpha factors), written ``("common cause", members)`` by :func:`_with_common_cause_cuts`."""
    return isinstance(nid, tuple) and len(nid) == 2 and nid[0] == "common cause"


def common_cause_label(nid, labels: dict) -> str:
    """"Common cause of A & B": a group's shared cause in words, by the members it fails."""
    return "Common cause of " + " & ".join(labels.get(m, str(m)) for m in nid[1])


def _with_common_cause_cuts(rbd, cuts) -> tuple[list, int]:
    """The minimal cut sets with each common-cause group's shared cause in them, and how many
    were added. A group's shared event fails all its members at once, so every cut set holding
    members of the group also has a version with those members replaced by the event (two pumps
    in a 1-of-2 pair: "Pump A · Pump B" and the order-1 "Common cause of Pump A & Pump B"); only the
    minimal ones are kept. The structure alone has none of these: RePyability applies a group to
    the probabilities, not the diagram. Shock groups are nodes of the structure already."""
    groups = []
    for g in getattr(rbd, "ccf_groups", None) or []:
        if type(getattr(g, "model", None)).__name__ == "Shocks":
            continue
        members = tuple(g.members)
        if len(set(members)) >= 2:
            groups.append((frozenset(members), ("common cause", members)))
    if not groups:
        return list(cuts), 0
    added: list = []
    for cut in cuts:
        cut = frozenset(cut)
        for members, event in groups:
            if cut & members:
                cand = (cut - members) | {event}
                if cand not in added:
                    added.append(cand)
    # An original set holds no event, so it stays minimal; keep the added ones no other added one is inside.
    minimal = [c for c in added if not any(o < c for o in added)]
    return list(cuts) + minimal, len(minimal)


def _fussell_vesely(probs: dict, cut_sets, q_sys: float) -> dict:
    """Fussell–Vesely importance from a list of minimal cut sets: the share of
    system unreliability (unavailability) from cut sets containing the node —
    the rare-event sum, the fallback when RePyability's exact measure fails."""
    num: dict = {}
    for cut in cut_sets:
        prob = 1.0
        for m in cut:
            prob *= 1.0 - float(np.atleast_1d(probs[m])[0])
        for m in cut:
            num[m] = num.get(m, 0.0) + prob
    with np.errstate(all="ignore"):
        return {n: np.float64(num.get(n, 0.0)) / np.float64(q_sys) for n in probs}


def _ccf_importance(rbd, t: float, s: float, working_nodes, broken_nodes) -> Optional[dict]:
    """The six importance measures at ``t`` with the diagram's common-cause
    groups taken in (RePyability 0.11, #140: a member is conditioned on its
    state through the groups' shocks), or None when they can't be: no groups,
    curves conditioned on an age ``s`` (the measures are RePyability's at a
    time from new), or a group member pinned working or failed."""
    if not getattr(rbd, "ccf_groups", None) or s > 0.0:
        return None
    pins = {"working_nodes": set(working_nodes), "broken_nodes": set(broken_nodes)}
    at = float(t)
    try:
        with np.errstate(all="ignore"):
            return {
                "birnbaum": rbd.birnbaum_importance(at, **pins),
                "risk_achievement_worth": rbd.risk_achievement_worth(at, **pins),
                "risk_reduction_worth": rbd.risk_reduction_worth(at, **pins),
                "criticality": rbd.criticality_importance(at, kind="failure", **pins),
                "improvement_potential": rbd.improvement_potential(at, **pins),
                "fussell_vesely": rbd.fussell_vesely(at, **pins),
            }
    except NotImplementedError:  # a group member held working or failed
        return None


def _mttf(rbd, base_hi: float, s: float = 0.0, **sf_kwargs) -> Optional[float]:
    """Mean time to failure as ``integral_0^inf R(t) dt``, or — when ``s > 0`` —
    the mean residual life ``integral_0^inf R(t | s) dt`` at age ``s``.

    Integrated numerically over a grid extended until the (conditional) system
    reliability has decayed (or a cap is hit). Exact for analytically solvable
    RBDs and avoids RePyability's Monte-Carlo path.
    """
    if base_hi <= 0:
        return None
    t_max = base_hi
    for _ in range(8):  # extend up to 2^8 = 256x the base horizon
        if _conditional_sf(rbd, np.array([t_max]), s, **sf_kwargs)[0] < 1e-4:
            break
        t_max *= 2.0
    grid = np.linspace(0.0, t_max, 4000)
    sf = _conditional_sf(rbd, grid, s, **sf_kwargs)
    if not np.all(np.isfinite(sf)):
        return None
    # np.trapz was renamed to np.trapezoid in NumPy 2.0.
    trapezoid = getattr(np, "trapezoid", None) or np.trapz
    value = float(trapezoid(sf, grid))
    return value if np.isfinite(value) and value > 0 else None


_MTTF_PROBABILITY_NOTE = (
    "The MTTF isn't given: a common-cause group splits its members' failure probability (probability "
    "basis), which doesn't hold over a whole life (RePyability refuses the MTTF for it). Set the group's "
    "basis to rate for lifetime figures.")


def _system_mttf(rbd, system, base_hi: float, s: float, overrides: dict) -> tuple[Optional[float], Optional[str]]:
    """``(MTTF or mean residual/remaining life, why it is missing)``.

    A diagram with common-cause groups (#210) takes RePyability's exact
    ``rbd.mean()`` where it applies — from new, with no block pinned — so
    its guard holds: a group on the probability basis has no MTTF (it
    doesn't describe a lifetime), and neither does the trapezoid get one
    for it. Anything else is :func:`_mttf`, integrated from the curve."""
    bases = _ccf_bases(rbd)
    if "probability" in bases:
        return None, _MTTF_PROBABILITY_NOTE
    shocks = any(is_shock_node(n) for n in getattr(rbd, "nodes", ()) or ())  # exact too with shocks
    if (bases or shocks) and system is rbd and s <= 0 and not any(overrides.values()):
        try:
            with np.errstate(all="ignore"):
                value = float(rbd.mean())
            if np.isfinite(value) and value > 0:
                return value, None
        except NotImplementedError:
            return None, _MTTF_PROBABILITY_NOTE
        except Exception:  # noqa: BLE001 - the integral of the curve below still stands
            pass
    try:
        return _mttf(system, base_hi, s, **overrides), None
    except AnalysisError as exc:  # e.g. a covariate schedule too fine to follow that far (rbd_tvc)
        return None, f"The MTTF isn't given: {exc}"
    except Exception:  # noqa: BLE001
        return None, None


def _is_joint_node(model) -> bool:
    from repyability import JointNode

    return isinstance(unwrap_now(model), JointNode)


JOINT_MEAN_NOTE = (
    "No mean life is shown: a condition-based block's reading can level off, leaving a chance it never fails, "
    "so the mean can be infinite. Read the median (B50) and the reliability curve instead.")


def _joint_mttf(system, mttf, horizon: float, s: float, overrides: dict) -> tuple[Optional[float], Optional[str]]:
    """The MTTF of a diagram with condition-based blocks, or None with why:
    where the system's reliability hasn't fallen to (near) 0 far beyond the
    axis, its mean may be infinite and is never shown as a number."""
    try:
        with np.errstate(all="ignore"):
            far = float(np.atleast_1d(_conditional_sf(system, np.array([max(horizon, 1.0) * 1e3]), s,
                                                      **overrides))[0])
    except Exception:  # noqa: BLE001 - can't tell: don't show it
        far = 1.0
    if mttf is None or not np.isfinite(mttf) or not np.isfinite(far) or far > 1e-6:
        return None, JOINT_MEAN_NOTE
    return mttf, None


def _clean(arr) -> list:
    """Coerce an array to a JSON-safe list (inf/nan -> null)."""
    out = []
    for v in np.atleast_1d(np.asarray(arr, dtype=float)):
        out.append(float(v) if np.isfinite(v) else None)
    return out


# ---------------------------------------------------------------------------
# Non-repairable diagrams "as of now" and their design life (#173)
# ---------------------------------------------------------------------------
# RePyability's condition-based evaluation (since 0.11): each block conditions on its
# own state now (``NodeState``) — a failed block contributes 0, one that has
# run ``age`` contributes ``R(age + x) / R(age)`` — and the system reliability
# over the next ``x`` follows exactly (``sf_given_state``). The design life is
# the time at which the system reliability falls to a target
# (``time_to_reliability``; from now, ``remaining_life``).

_NOW_FIELDS = {"failed", "down", "age", "level", "count"}


def parse_nonrepairable_state(graph: dict, raw) -> Optional[dict]:
    """Validate a non-repairable diagram's current state and return it
    canonical — ``{block id: {"failed": True} | {"age": <time run>}}`` — or
    None for none (every block new).

    A block is ``{"failed": true}`` (``{"down": true}``, the repairable form,
    is taken as the same) or ``{"age": <time it has run since new>}``. Only
    component blocks take a state (not a count, standby, load-sharing or
    sub-system block, whose units each have their own age), and not one
    pinned working or failed, nor a linked copy (state the original). A block
    at age 0 is new and left out. Raises :class:`AnalysisError`."""
    if raw is None or raw == {}:
        return None
    if not isinstance(raw, dict):
        raise AnalysisError(
            'current_state must be an object keyed by block id, each {"failed": true} or '
            '{"age": <time it has run>}.')
    nodes_list = [n for n in (graph or {}).get("nodes") or [] if isinstance(n, dict)]
    nodes = {n.get("id"): n for n in nodes_list}
    repeats, _ = rbd_repeats.find_repeats(nodes_list)
    out: dict[str, dict] = {}
    for nid, spec in raw.items():
        node = nodes.get(nid)
        if node is None or node.get("type") in (None, "input", "output"):
            raise AnalysisError(f"current_state names {nid!r}, which isn't a block of this diagram.")
        data = node.get("data") or {}
        label = data.get("label") or nid
        if node.get("type") != "component":
            raise AnalysisError(
                f"{label} is a {node.get('type')} block: only single component blocks take a state now "
                "(its units would each have their own age). Model the units as separate blocks to set them.")
        if nid in repeats:
            original = nodes.get(repeats[nid]) or {}
            name = (original.get("data") or {}).get("label") or repeats[nid]
            raise AnalysisError(f"{label} is a linked copy of {name}: set the state on {name}.")
        if data.get("state") in ("working", "failed"):
            raise AnalysisError(f"{label} is pinned {data['state']}, so it takes no current state.")
        if not isinstance(spec, dict):
            raise AnalysisError(f'{label}: give {{"failed": true}} or {{"age": …}}; got {spec!r}.')
        if is_joint(data.get("model")) and spec.get("age") not in (None, 0) and not spec.get("failed"):
            raise AnalysisError(
                f"{label} is a condition-based block: it is already as of now, at its unit's age from its "
                "readings, and another age would condition it again. Leave it out of the state (or mark it "
                "failed); to move it on, give the unit's newer age and readings on the block.")
        if "stress_so_far" in spec:
            raise AnalysisError(f"{label}: its stress so far (the covariate values before now) is read in a phased "
                                "mission only. Over time, give its age alone.")
        unknown = sorted(set(spec) - _NOW_FIELDS)
        if unknown:
            hint = (" (a non-repairable block isn't repaired: give failed: true)"
                    if "since" in unknown else " (use failed, or age)")
            raise AnalysisError(f"{label}: unknown current-state field(s) {', '.join(unknown)}{hint}.")
        flags = [spec.get(k) for k in ("failed", "down") if spec.get(k) is not None]
        for v in flags:
            if not isinstance(v, bool):
                raise AnalysisError(f"{label}: failed must be true or false; got {v!r}.")
        if any(flags):
            if spec.get("age") not in (None, 0):
                raise AnalysisError(f"{label} has failed, so it has no age: give failed: true alone.")
            out[str(nid)] = {"failed": True}
            continue
        if spec.get("level") is not None:
            # A wear block's measured wear now: its life is from that level (its age doesn't matter).
            if not rbd_wear.is_wear(data.get("model")):
                raise AnalysisError(f"{label}: only a wear-process block takes a measured level; give its age.")
            try:
                out[str(nid)] = {"level": rbd_wear.check_level(data["model"], spec["level"], label)}
            except rbd_wear.WearError as exc:
                raise AnalysisError(str(exc)) from None
            continue
        age = spec.get("age")
        age = 0.0 if age is None else _number(age, f"{label}: age")
        if spec.get("count") is not None:
            # A block on two clocks: its second clock's count now (starts, landings) beside its hours.
            if not (isinstance(data.get("model"), dict) and data["model"].get("kind") == "two_clock"):
                raise AnalysisError(f"{label}: a count now (starts, landings) is for a block on two clocks; "
                                    "give this block its age.")
            out[str(nid)] = {"age": age, "count": _number(spec["count"], f"{label}: count")}
            continue
        if age > 0:
            out[str(nid)] = {"age": age}
    return dict(sorted(out.items())) or None


def refuse_counts(state: Optional[dict], labels: dict) -> None:
    """A two-clock block's count now (``count``) is read on a phased mission's clock only: over time
    (the Calculator) the block runs at its usage rate, in hours."""
    for nid, v in (state or {}).items():
        if isinstance(v, dict) and "count" in v:
            raise AnalysisError(f"{labels.get(nid, nid)}: its count now (starts, landings) is read in a phased "
                                "mission. Over time, give its age in hours alone (it runs at its usage rate).")


class _GivenState:
    """A built non-repairable RBD as it is now: each aged block conditioned on
    its age (RePyability's condition-based node probabilities), failed blocks
    at 0 and the what-if pins applied. Exposes the ``sf`` / ``cs`` surface the
    analysis evaluates (``_conditional_sf``, ``_system_horizon``, ``_mttf``),
    measured from now. With no pins it is ``rbd.sf_given_state``."""

    def __init__(self, rbd, ages: dict, working: set, broken: set, labels: dict):
        from repyability import NodeState

        self.rbd = rbd
        self.working = set(working)
        self.broken = set(broken)
        self.labels = labels
        self.states = {nid: NodeState(age=float(age)) for nid, age in ages.items()
                       if nid not in self.broken and nid not in self.working}
        # RePyability's own checks (common-cause groups, an unknown node, a
        # composite model) up front, as a message for the user.
        self.node_probabilities(np.array([0.0]))

    def node_probabilities(self, x) -> dict:
        x = np.atleast_1d(np.asarray(x, dtype=float))
        try:
            probs = self.rbd._state_node_probabilities(x, self.states)
        except NotImplementedError as exc:  # common-cause groups
            raise AnalysisError(
                "As of now isn't available for a diagram with common-cause groups yet: the blocks "
                "of a group can't each be conditioned on their own age.") from exc
        except (TypeError, ValueError) as exc:
            raise AnalysisError(_with_labels(str(exc), self.labels)) from exc
        for n in self.working:
            probs[n] = np.ones_like(x)
        for n in self.broken:
            probs[n] = np.zeros_like(x)
        return probs

    def sf(self, x, **_):
        scalar = np.ndim(x) == 0
        out = np.asarray(self.rbd.system_probability(self.node_probabilities(x)), dtype=float)
        return float(out.reshape(-1)[0]) if scalar else out

    def cs(self, x, X):
        return conditional_survival(self, x, X)


def _mean_residual_life(rbd, state: dict, working: set, broken: set,
                        integrated: Optional[float]) -> Optional[dict]:
    """The mean residual life as of now (#221): ``{"value", "method"}``.

    RePyability's ``mean_residual_life(state)`` (0.12) where it takes the
    diagram as it is — every pin a failed block (``NodeState(alive=False)``),
    none held working — "exact" (the area under ``sf_given_state`` by
    quadrature, to about 1e-10); otherwise the area under the curve from now
    (``integrated``), "numerical". None when the system has already failed
    or has no remaining life to give."""
    from repyability import NodeState

    if not working:
        states = {nid: NodeState(alive=False) if v.get("failed") else NodeState(age=float(v["age"]))
                  for nid, v in state.items()}
        states.update({nid: NodeState(alive=False) for nid in broken})
        try:
            with np.errstate(all="ignore"):
                value = float(rbd.mean_residual_life(states))
        except Exception:  # noqa: BLE001 - the integral of the curve stands
            value = None
        if value is not None and np.isfinite(value):
            return {"value": value, "method": "exact"} if value > 0 else None
    if integrated is None:
        return None
    return {"value": float(integrated), "method": "numerical"}


def parse_target(value) -> Optional[float]:
    """A target reliability in (0, 1), or None. Raises :class:`AnalysisError`."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AnalysisError(f"The target reliability must be a number between 0 and 1; got {value!r}.")
    v = float(value)
    if not (np.isfinite(v) and 0.0 < v < 1.0):
        raise AnalysisError(
            f"The target reliability must be between 0 and 1 (e.g. 0.9 for 90%); got {value!r}.")
    return v


def _pct(v: float) -> str:
    return f"{v * 100:.4g}%"


def _design_life(rbd, system, target: float, s: float, overrides: dict, now: bool) -> dict:
    """The time at which the system reliability falls to ``target``: from
    new (RePyability's ``time_to_reliability``), from the survived age ``s``,
    or from now given the blocks' states (``now``: the remaining life, as
    ``remaining_life`` inverts ``sf_given_state``)."""
    out: dict = {"target": target, "time": None, "from": "now" if now else ("age" if s > 0 else "new")}

    def sf_func(t):
        return float(_conditional_sf(system, np.array([float(t)]), s, **overrides)[0])

    try:
        r0 = sf_func(0.0)
    except Exception:  # noqa: BLE001 - the main result still stands
        return {**out, "message": "The design life couldn't be found for this diagram."}
    if r0 < target:
        where = "now" if now else ("at that age" if s > 0 else "from new")
        out["message"] = f"System reliability is already below {_pct(target)} {where} ({_pct(r0)})."
        return out
    try:
        with np.errstate(all="ignore"):
            if system is rbd and s <= 0:
                t = rbd.time_to_reliability(target, **overrides)
            else:
                t = rbd._invert_reliability(sf_func, target)
    except ValueError:
        out["message"] = f"System reliability never falls to {_pct(target)}."
        return out
    out["time"] = float(t) if np.isfinite(t) else None
    return out


def analyze(
    graph: dict,
    resolve_subsystem: Optional[Callable[[str], dict]] = None,
    t_max: Optional[float] = None,
    covariates: Optional[dict] = None,
    resolve_model=None,
    conditional_age: Optional[float] = None,
    at_times=None,
    band: Optional[dict] = None,
    current_state=None,
    target_reliability: Optional[float] = None,
    evaluate_at: Optional[float] = None,
) -> dict:
    """Analyse a builder graph and return a JSON-serialisable result payload.

    ``t_max`` sets the upper limit of the time axis the curves are computed
    over; when omitted it is derived from the nodes' own time scales.
    ``covariates`` maps node id -> covariate values for nodes backed by a
    proportional-hazards model, and ``resolve_model`` loads a saved fitted
    model by id. ``conditional_age`` (``s``) conditions every curve on having
    already survived to ``s``: the time axis becomes additional time ``t`` and
    each reliability is ``R(s + t) / R(s)``; the MTTF becomes the mean residual
    life at ``s``. ``at_times`` adds ``at: {t, sf}`` — the system reliability
    evaluated exactly at those times (not read off the grid, so times past the
    axis end are still right). ``band`` (``{"level": 0.9}``) adds a
    confidence band on the reliability, MTTF and B-lives from the fitted
    blocks' parameter uncertainty (see :mod:`backend.services.rbd_uncertainty`);
    it isn't computed unless asked for. ``current_state`` (#173; see
    :func:`parse_nonrepairable_state`) analyses the diagram as of now: the
    blocks that have failed or run some time, the time axis then running
    from now and the MTTF and B-lives being the remaining life.
    ``target_reliability`` adds ``design_life``: the time the system
    reliability falls to it (from new, the survived age or now), with an
    interval in the band when one is asked for. ``evaluate_at`` is the time
    the importance measures and the common-cause comparison are worked out at
    (on the same time axis as the curves: from new, past the survived age, or
    from now); left out, they are at :func:`default_evaluation_time`.
    ``importance`` says which in ``time_basis`` (``"given"`` for a time asked
    for) with the system reliability there in ``reliability``. Raises
    :class:`AnalysisError` with a user-facing message if the graph can't be
    turned into a valid RBD.

    ``warnings`` lists RePyability's common-cause warnings (#210: a group on
    the probability basis evaluated past the small probabilities it is meant
    for), in Reliafy's words, and why the MTTF is missing when it is.
    """
    from backend.services import rbd_standby

    require_models(graph)  # no system figure while a block has no life model (nothing invented)
    # Blocks fitted in another unit of the same kind: converted to the diagram's unit, and listed.
    graph, conversions = model_units.convert_graph(graph)
    conversions += model_units.subsystem_conversions(graph, resolve_subsystem)
    resolve_subsystem = model_units.subsystem_resolver(resolve_subsystem, graph.get("unit"))
    args = (graph, resolve_subsystem, t_max, covariates, resolve_model, conditional_age, at_times, band,
            current_state, target_reliability, evaluate_at)
    survived = float(conditional_age) if conditional_age and conditional_age > 0 else 0.0
    age_token = _SURVIVED_TO.set(survived)
    try:
        with collect_warnings(UserWarning, message=_CCF_WARNING.pattern) as caught:
            # Every time, not once per place: each analysis builds its own RBD.
            with in_unit(graph.get("unit")):
                result, labels, notes = _analyze(*args)
    finally:
        _SURVIVED_TO.reset(age_token)
    # Standby blocks simulated (where the caller allows it, rbd_standby.simulation).
    simulated = rbd_standby.simulated_summary(rbd_standby.simulated_now())
    if simulated:
        result["simulated"] = simulated
        notes.append(simulated["note"])
    relayed = []
    for w in caught:
        if issubclass(w.category, UserWarning) and _CCF_WARNING.match(str(w.message)):
            relayed.append(_ccf_warning(str(w.message), labels))
        else:  # not ours to relay: let it through as it would have gone
            warnings.warn_explicit(w.message, w.category, w.filename, w.lineno, source=w.source)
    # A vote node that needs all of its inputs adds no redundancy: said with the result too.
    out = list(dict.fromkeys(relayed + notes + all_must_work_notes(graph)))
    if out:
        result["warnings"] = out
    if conversions:
        result["unit_conversions"] = conversions
    return result


def _analyze(graph, resolve_subsystem, t_max, covariates, resolve_model, conditional_age, at_times, band,
             current_state, target_reliability, evaluate_at=None) -> tuple[dict, dict, list]:
    """:func:`analyze`'s work: ``(result, block labels, notes for its warnings)``."""
    notes: list[str] = []
    state = parse_nonrepairable_state(graph, current_state)
    shown_state = state
    graph, state, level_notes = apply_levels(graph, state)
    notes.extend(level_notes)
    target = parse_target(target_reliability)
    asked_at = parse_evaluate_at(evaluate_at)
    s = float(conditional_age) if conditional_age and conditional_age > 0 else 0.0
    if state and s > 0:
        raise AnalysisError("Give either a survived-to age or the blocks' states now (As of now), not both.")
    rbd, labels, node_types, reliabilities, working_nodes, broken_nodes, baseline = _build_rbd(
        graph, resolve_subsystem, None, resolve_model, covariates
    )
    refuse_counts(state, labels)
    from backend.services import rbd_tvc  # #52: where a schedule leaves the fitted range

    notes.extend(rbd_tvc.notes_of(reliabilities))
    scheduled = rbd_tvc.info_of(reliabilities, (graph.get("unit") or "").strip())  # how each changing covariate is applied, beside the answer
    notes.extend(reading_notes(reliabilities))
    notes.extend(m.now_note for m in reliabilities.values() if isinstance(m, AsOfNow))
    # RePyability's native what-if override for the system-level calls.
    overrides = {"working_nodes": working_nodes, "broken_nodes": broken_nodes}
    sets = _structure_sets(rbd)

    # As of now (#173): failed blocks join the broken ones; the system is
    # evaluated from now, each aged block conditioned on its age.
    system = rbd
    ages: dict = {}
    pins = (set(working_nodes), set(broken_nodes))  # the what-if pins, before the failed blocks join them
    if state:
        broken_nodes = broken_nodes | {nid for nid, v in state.items() if v.get("failed")}
        ages = {nid: v["age"] for nid, v in state.items() if "age" in v}
        system = _GivenState(rbd, ages, working_nodes, broken_nodes, labels)
        overrides = {}
        baseline = None  # no common-cause groups as of now

    def _node_sf(nid, times):
        if nid in ages:
            return np.clip(np.nan_to_num(
                np.asarray(conditional_survival(reliabilities[nid], times, ages[nid]), dtype=float)), 0.0, 1.0)
        # A shock group's causes are blocks RePyability writes into the structure (rbd.reliabilities).
        model = reliabilities[nid] if nid in reliabilities else rbd.reliabilities[nid]
        return _conditional_sf(model, times, s)

    grid = _time_grid(reliabilities, t_max, ages)
    if not (t_max is not None and np.isfinite(t_max) and t_max > 0):
        # Auto axis: size it to the system, not the longest-lived block —
        # as of now, to its remaining life (searched up to the blocks'
        # remaining-life bounds), not the from-new range.
        hi = _system_horizon(system, float(grid[-1]), s, **overrides)
        if asked_at is not None and asked_at > hi:
            # The time asked about is past the automatic axis: stretch the
            # axis to show it, with a little room after it.
            hi = asked_at * 1.1
        grid = np.linspace(0.0, hi, _GRID_POINTS)
    if asked_at is not None:
        # The time asked about is always a point on the grid, so the answer at
        # it is the exact value, not read between two points (or missing when
        # it lies past a typed axis end).
        grid = np.union1d(grid, [asked_at])
    system_sf = _conditional_sf(system, grid, s, **overrides)

    # Per-node reliability over the same grid (skip pure voting gates, which
    # are perfectly reliable and not informative to plot). A pinned node shows
    # the constant it's forced to (1 working, 0 failed), not its non-repairable model.
    node_payloads = []
    for nid in rbd.nodes:
        if node_types.get(nid) == "knode" or is_shock_node(nid):
            continue  # a shock group's causes are no block of the diagram
        if nid in working_nodes:
            node_sf = np.ones_like(grid)
        elif nid in broken_nodes:
            node_sf = np.zeros_like(grid)
        else:
            node_sf = _node_sf(nid, grid)
        node_payloads.append(
            {
                "id": nid,
                "label": labels.get(nid, nid),
                "type": node_types.get(nid),
                "sf": _clean(node_sf),
                # A condition-based block runs from its unit's age now.
                **({"joint_age": float(reliabilities[nid].age)} if _is_joint_node(reliabilities.get(nid)) else {}),
            }
        )

    # Importances (and the common-cause comparison) at one time: the one
    # asked for, else the default every read-out of a diagram shares — the
    # time the system reliability falls to 90%.
    if asked_at is not None:
        t_rep, t_basis = asked_at, "given"
    else:
        t_rep, t_basis = default_evaluation_time(system, grid, system_sf, s, **overrides)
    try:
        r_rep = _f(float(_conditional_sf(system, np.array([t_rep]), s, **overrides)[0]))
    except Exception:  # noqa: BLE001 - the importances below say what they can
        r_rep = None

    importance: dict[str, dict] = {}
    try:
        # Evaluate importances at the (conditional) node reliabilities so they
        # are consistent with the displayed curves; pinned nodes sit at 1 / 0.
        def _node_prob(n):
            if n in working_nodes:
                return np.array([1.0])
            if n in broken_nodes:
                return np.array([0.0])
            return _node_sf(n, np.array([t_rep]))

        node_probs = {n: _node_prob(n) for n in rbd.nodes}

        def _imp(measure: dict) -> dict:
            out = {}
            for n, v in measure.items():
                if node_types.get(n) == "knode" or is_shock_node(n):  # voting gates and shocks aren't blocks
                    continue
                val = float(np.atleast_1d(v)[0])
                out[str(n)] = val if np.isfinite(val) else None
            return out

        # All six RePyability importance measures, at the representative time.
        # Criticality is the failure-oriented form (RePyability 0.9's
        # default): the share of system failures a block accounts for. The
        # success-oriented form it replaced is exactly 1 for every block in
        # series, however unreliable, so it couldn't rank them. Perfect
        # junctions (voting gates) are left out by RePyability itself (since
        # 0.11; since 0.12 they are in no cut or path set either, #198).
        measures = _ccf_importance(rbd, t_rep, s, working_nodes, broken_nodes)
        with_ccf = measures is not None
        fv_basis = None
        if measures is None:
            measures = {
                "birnbaum": rbd._birnbaum_importance(node_probs),
                "risk_achievement_worth": rbd._risk_achievement_worth(node_probs),
                "risk_reduction_worth": rbd._risk_reduction_worth(node_probs),
                "criticality": rbd._criticality_importance(node_probs, kind="failure"),
                "improvement_potential": rbd._improvement_potential(node_probs),
            }
            try:
                # Exact since RePyability 0.11 (#137): the probability that a
                # minimal cut set containing the block has failed, over the
                # system's unreliability — between 0 and 1.
                measures["fussell_vesely"] = rbd._fussell_vesely(node_probs, fv_type="c")
            except Exception:  # noqa: BLE001 - the rare-event sum over the listed cut sets
                q_sys = 1.0 - float(np.atleast_1d(rbd.system_probability(node_probs))[0])
                measures["fussell_vesely"] = _fussell_vesely(node_probs, sets["cuts"], q_sys)
                if not sets["cuts_complete"]:
                    fv_basis = f"cut sets of up to {_LOW_ORDER_CUT_MAX} blocks"
        try:
            # Structural importance (#68): from the diagram's structure alone,
            # the share of the other blocks' states in which this one decides.
            measures["structural"] = rbd.structural_importance(working_nodes or None, broken_nodes or None)
        except Exception:  # noqa: BLE001 - a repeated block, say: left out
            pass
        importance = {"time": t_rep, "time_basis": t_basis, "reliability": r_rep,
                      **{k: _imp(v) for k, v in measures.items()}}
        if fv_basis:
            importance["fussell_vesely_basis"] = fv_basis
        if rbd.ccf_groups:
            # Whether the measures take the common-cause groups in (not when
            # conditioned on an age, or with a group member pinned).
            importance["common_cause"] = with_ccf
    except Exception:
        importance = {}

    # Mean time to failure (or mean residual life at s): RePyability's exact
    # rbd.mean() for a diagram with common-cause groups (#210), else
    # integrated from the system reliability curve.
    mttf, mttf_note = _system_mttf(rbd, system, float(grid[-1]), s, overrides)
    if mttf_note:
        notes.append(mttf_note)
    if any(_is_joint_node(m) for m in reliabilities.values()):
        mttf, joint_note = _joint_mttf(system, mttf, float(grid[-1]), s, overrides)
        if joint_note:
            notes.append(joint_note)
    mrl = _mean_residual_life(rbd, state, *pins, mttf) if state else None
    if mrl is not None:
        mttf = mrl["value"]
    if mttf is not None and _never_fails_in_time(rbd, graph, working_nodes, broken_nodes):
        # One-shot blocks that only fail when called on: a system that survives its demands then
        # never fails, so its mean life has no finite value (none is shown, rather than a wrong one).
        mttf = None
        notes.append(ONE_SHOT_MTTF_NOTE)

    # System B-lives: time by which x% of systems have failed (R = 1 − x/100),
    # solved exactly as the design life is (not read off the grid), so B10
    # and "Design life R ≥ 90%" are the same number. 0 when the (conditional)
    # system reliability starts at or below the target; None when it never
    # falls to it.
    def _grid_blife(target: float):
        sf = np.asarray(system_sf, dtype=float)
        if not sf.size or sf[0] <= target:
            return float(grid[0]) if sf.size else None
        for i in range(1, len(grid)):
            if sf[i] <= target:
                s0, s1 = sf[i - 1], sf[i]
                if s1 == s0:
                    return float(grid[i])
                f = (s0 - target) / (s0 - s1)
                return float(grid[i - 1] + f * (grid[i] - grid[i - 1]))
        return None

    def _blife(frac: float):
        target = 1.0 - frac
        sf = np.asarray(system_sf, dtype=float)
        if sf.size and sf[0] <= target:
            return float(grid[0])
        try:
            found = _design_life(rbd, system, target, s, overrides, now=bool(state))
        except Exception:  # noqa: BLE001 - fall back to the curve
            return _grid_blife(target)
        if found.get("time") is not None:
            return found["time"]
        if "never falls" in (found.get("message") or ""):
            return None
        return _grid_blife(target)

    blife = {"b10": _blife(0.10), "b50": _blife(0.50)}

    def _set_member(n) -> str:
        if is_shock_node(n):
            return shock_label(n, labels)
        if is_common_cause_event(n):
            return common_cause_label(n, labels)
        return labels.get(n, str(n))

    def _named_sets(sets) -> list:
        return sorted((sorted(_set_member(n) for n in s_) for s_ in sets), key=len)

    nodes_by_id = {n.get("id"): n for n in graph.get("nodes") or [] if isinstance(n, dict)}

    def _named_cut_sets(sets) -> list:
        # A block drawn with copies (parallel ×n, standby, load-sharing) is one node of a cut set
        # but fails only when several of its units do: named with that count, and the sets
        # ordered by how many unit failures each takes, so the list agrees with ``single_points``.
        rows = []
        for s_ in sets:
            failures, names = 0, []
            for n in s_:
                order = 1 if is_shock_node(n) or is_common_cause_event(n) else block_failure_order(
                    nodes_by_id.get(n))
                failures += order
                names.append(_set_member(n) + (f" (needs {order} failures)" if order > 1 else ""))
            rows.append((failures, len(names), sorted(names)))
        return [names for _, _, names in sorted(rows, key=lambda r: (r[0], r[1]))]

    # The common-cause groups' shared causes join the cut sets where they're in the answer.
    cuts, n_ccf_cuts = _with_common_cause_cuts(rbd, sets["cuts"]) if baseline is not None else (sets["cuts"], 0)
    structure = {
        "min_path_sets": _named_sets(sets["paths"] or [])[:_LISTED_SETS],
        "min_cut_sets": _named_cut_sets(cuts)[:_LISTED_SETS],
        "n_min_path_sets": sets["n_paths"],
        "n_min_cut_sets": sets["n_cuts"] + n_ccf_cuts if sets["n_cuts"] is not None else None,
        "cut_sets_complete": sets["cuts_complete"],
        # Single points of failure: a cut set of one block that fails on one unit's failure. A
        # block drawn with copies (parallel ×n, standby, load-sharing) is a cut set of one node
        # but needs several failures, so it isn't one.
        "single_points": sorted(_set_member(n) for n in single_points(cuts, nodes_by_id)),
    }
    if not sets["cuts_complete"]:
        structure["cut_sets_max_order"] = _LOW_ORDER_CUT_MAX

    # Common-cause impact: system reliability WITH vs WITHOUT the coupling, at the
    # same time as the importances and across the grid — the headline "CCF cost".
    ccf = None
    if baseline is not None:
        try:
            base_sf = _conditional_sf(baseline, grid, s, **overrides)
            at_rep = np.array([t_rep])
            r_with = float(_conditional_sf(system, at_rep, s, **overrides)[0])
            r_without = float(_conditional_sf(baseline, at_rep, s, **overrides)[0])
            ccf = {
                "groups": [
                    {"members": [labels.get(m, str(m)) for m in (g.get("members") or [])],
                     "beta": _group_beta(g), "basis": ccf_basis(g),
                     **({"alpha": g["alpha"], "method": "alpha"} if g.get("alpha") else {}),
                     **({"shocks": g["shocks"], "method": "shocks"} if isinstance(g.get("shocks"), dict) else {})}
                    for g in (graph.get("ccf_groups") or [])
                    if len([m for m in (g.get("members") or []) if m in reliabilities]) >= 2
                    and (_valid_beta(_group_beta(g)) or isinstance(g.get("shocks"), dict))
                ],
                "time": t_rep,
                "time_basis": t_basis,
                "reliability_with": r_with,
                "reliability_without": r_without,
                "baseline_sf": _clean(base_sf),
            }
            # The mean life without the coupling, beside the one with it (the MTTF above).
            if mttf is not None and not any(_is_joint_node(m) for m in reliabilities.values()):
                mttf_without = _system_mttf(baseline, baseline, float(grid[-1]), s, overrides)[0]
                if mttf_without is not None:
                    ccf["mttf_without"] = mttf_without
        except Exception:  # noqa: BLE001 - the main result still stands
            ccf = None

    at = None
    if at_times is not None and len(at_times):
        at_t = np.asarray([float(v) for v in at_times], dtype=float)
        at = {"t": at_t.tolist(), "sf": _clean(_conditional_sf(system, at_t, s, **overrides))}

    result = {
        "unit": (graph.get("unit") or "").strip(),
        "time": grid.tolist(),
        "system": {"sf": _clean(system_sf), "ff": _clean(1.0 - system_sf)},
        **({"at": at} if at is not None else {}),
        "mttf": mttf,
        "blife": blife,
        "conditional_age": s,
        "nodes": node_payloads,
        "importance": importance,
        "structure": structure,
        "ccf": ccf,
        "repyability_version": _repyability_version(),
    }
    if scheduled:
        result["covariate_schedules"] = scheduled
    low = _one_shot_bound(graph, resolve_subsystem, resolve_model, covariates, grid, s, state, at)
    if low:
        result["one_shot_bound"] = low
    if state:
        # As of now (#173): the state used, and the system reliability now
        # (0 when the failed blocks cut every path).
        result["current_state"] = shown_state
        result["reliability_now"] = float(np.clip(system.sf(0.0), 0.0, 1.0))
        if mrl is not None:
            result["mean_residual_life"] = mrl
    elif shown_state:
        result["current_state"] = shown_state  # measured wear levels only: their blocks start from them
    if target is not None:
        result["design_life"] = _design_life(rbd, system, target, s, overrides, now=bool(state))
    from backend.services import rbd_standby as _rs

    if band is not None and _rs.simulated_now():
        # A simulated block rebuilt once per draw of its fitted parameters would be
        # thousands of simulations: the band is left out, and the result says so.
        notes.append("The confidence band from the fitted blocks' uncertainty isn't worked out for a diagram with "
                     "a simulated standby block. Make the block exact to see it.")
        band = None
    if band is not None:
        from backend.services import rbd_uncertainty

        fractions, band_times = rbd_uncertainty.parse_targets(band)
        result["band"] = rbd_uncertainty.system_band(
            graph, rbd, grid, s, working_nodes, broken_nodes,
            resolve_subsystem=resolve_subsystem, resolve_model=resolve_model,
            covariates=covariates, level=(band or {}).get("level"), target=target, ages=ages,
            fractions=fractions, times=band_times,
        )
        if result["band"].get("targets"):
            # The point values beside the intervals (#325): each B-life as the
            # design life is found, the reliability exactly at each time.
            targets = result["band"]["targets"]
            for row in targets["b_lives"]:
                row["value"] = _design_life(rbd, system, 1.0 - row["fraction"], s, overrides, bool(state))["time"]
            if targets["reliability"]:
                at_t = np.asarray([r["t"] for r in targets["reliability"]], dtype=float)
                for row, v in zip(targets["reliability"], _clean(_conditional_sf(system, at_t, s, **overrides))):
                    row["value"] = v
    return result, labels, notes


def _group_beta(g) -> Optional[float]:
    """A group's beta, or the one its alpha factors imply (None when neither is fit to use)."""
    from backend.services import rbd_ccf_models

    try:
        return rbd_ccf_models.effective_beta(g)
    except (AnalysisError, TypeError, ValueError):
        return None


def _valid_beta(v) -> bool:
    try:
        return 0.0 < float(v) < 1.0
    except (TypeError, ValueError):
        return False


# ---------------------------------------------------------------------------
# Repairable systems — availability analysis
# ---------------------------------------------------------------------------
# A repairable RBD is a distinct modelling choice: every component carries a
# failure distribution AND a repair-time (MTTR) distribution, and the system is
# characterised by its *availability* (long-run uptime), not a one-shot
# reliability curve. Built on RePyability's RepairableRBD.

# The availability simulation runs to a precision target (#104): replications
# are added in batches of _AVAIL_BATCH, in antithetic pairs, until the
# confidence interval of the window's mean availability is within the
# tolerance (see _availability_tolerance) — or the wall-clock budget runs out.
# A pilot batch measures the cost per replication to turn the budget into a
# replication limit (never below the minimum); if even the minimum wouldn't
# fit, the default horizon is shortened. The exact long-run figures don't
# depend on the simulation at all.
_AVAIL_SIMS = 20_000  # the most replications a run makes (the budget usually binds first)
_AVAIL_BATCH = 500  # first batch and step of a run to the target; also shapes the curve's band
_AVAIL_TIME_BUDGET = 20.0
_AVAIL_MIN_SIMS = 100
_AVAIL_PILOT_SIMS = 20
_AVAIL_SEED = 1
# Intervals shown on simulated availability, costs and differences: 90% two-sided
# (backend.levels). The run to a precision target stops on the 95% interval, as
# before, so the number of histories (and the estimates) don't change with it.
_AVAIL_CONFIDENCE = 0.90
_AVAIL_STOP_CONFIDENCE = 0.95

# Quick (time-capped) runs (#147): a pilot block of _QUICK_BLOCK replications
# times the simulation, then one run of as many whole blocks as fit the rest of
# the budget. Since RePyability 0.12 simulation r draws the same numbers
# however many a run has, so a quick run of n replications *is* the fixed run
# of n (``n_simulations=n``), reproducible for its seed on any machine; only
# how many replications fit the budget depends on the machine.
_QUICK_BLOCK = 50
_clock = time.perf_counter  # the quick run's clock (tests swap in a fake one)
# Tolerance on the window's mean availability, relative to the unavailability
# (a fixed absolute tolerance is meaningless at 99.99%: ±0.001 would swamp a
# 0.0001 unavailability), and never looser than 0.1 percentage point.
_AVAIL_REL_TOLERANCE = 0.05
_AVAIL_MAX_TOLERANCE = 1e-3
_AVAIL_MIN_TOLERANCE = 1e-12  # RePyability wants > 0; a never-down system meets it at once
# A window the user chooses is kept, within bounds: at most this many times
# the longer of the default window and the longest mean life among the
# blocks (see chosen_horizon), and it is shortened too when even the minimum
# replications would take more than _AVAIL_USER_TIME_LIMIT seconds.
_AVAIL_MAX_HORIZON_FACTOR = 1000.0
_AVAIL_USER_TIME_LIMIT = 200.0
# Replications timed first for a chosen window, before the pilot batch.
_AVAIL_PROBE_SIMS = 2


class _NoSimulation(Exception):
    """Raised inside :func:`analyze_availability` to skip the simulation's
    results when it wasn't asked for (``simulate=False``)."""


def _always_up():
    """A repairable stand-in that never fails, for a block pinned in a
    what-if (``working_nodes`` / ``broken_nodes``) with no life or repair
    model: the override fixes its state, so the stand-in is never consulted.
    (A k-of-n voting gate is no longer one: since RePyability 0.12 it is a
    junction, ``PerfectReliability``, folded out of the structure, #224.)
    Its life and repair are exponential so that, with limited repair crews
    (#156), RePyability's Markov chain covers it as it does the blocks."""
    import surpyval as sp

    return NonRepairable(
        sp.Weibull.from_params([1e12, 1.0]),  # effectively never fails
        sp.Exponential.from_params([1.0]),
    )


def _repair_distribution(data: dict, label: str, resolve_model=None):
    """Build a component's time-to-repair distribution from its ``repair`` spec
    (same shape as a non-repairable model: distribution_id + params). Repairable
    components must have one."""
    spec = data.get("repair")
    if not spec:
        raise AnalysisError(
            f"{label}: repairable diagrams need a repair-time distribution on "
            "every component — add one (e.g. a Lognormal mean-time-to-repair)."
        )
    return _build_distribution(spec, f"{label} (repair)", resolve_model, None)


def _build_repairable_rbd(graph: dict, resolve_model=None, with_ccf=True, state: Optional[dict] = None,
                          capacity: Optional[dict] = None):
    """Translate a builder graph into a RepairableRBD (availability).

    Supports component nodes (each a non-repairable model + repair, with costs and
    maintenance), standby groups (#156) and k-of-n voting gates; other node
    types raise a clear error. The diagram's repair crews and maintenance
    groups (#156, #157) are passed on, and its common-cause groups (#226):
    with ``with_ccf`` True (the default) when RePyability takes them into
    every figure — the long run, the values over time from ``state`` (a
    canonical current state, :func:`parse_current_state`) and the simulation
    (:func:`rbd_ccf.common_cause_refusal`); with ``"long_run"`` when its
    long-run values take them (a safety function's PFDavg, #136, and the
    interval choices); never with False. Where they're refused the diagram
    is built without them: :func:`common_cause_status` says which, and why.
    Nodes pinned
    working/failed (``data.state``) are forced via RePyability's native
    ``working_nodes``/``broken_nodes`` overrides; a pinned node needs no life
    or repair model (validation doesn't ask for one), so a never-failing
    stand-in is used when it has none. A k-of-n vote is a junction
    (``PerfectReliability``, #224), anywhere in the diagram: ``gate_ids``
    names them, and they are never in ``working_nodes`` (RePyability refuses
    a junction there). Returns
    ``(rbd, labels, gate_ids, working_nodes, broken_nodes)``. ``capacity``
    (``{node id: capacity}``, see :mod:`.rbd_capacity`) is passed on for the
    production analysis (#122).
    """
    from backend.services import rbd_maintenance, rbd_policies

    current_state = state  # the blocks' states now (the loop below reads each block's pin as ``state``)
    # Sub-system and n-identical blocks drawn out; a no-op when the caller already did.
    graph = rbd_repairable_expand.expand(graph, resolve_model)
    rbd_one_shot.refuse_in_repairable(graph)  # a chance per demand has no place in an availability diagram
    from backend.services import rbd_start_chance

    start_issues = rbd_start_chance.problems(graph)  # a block's chance of starting at the window's start
    if start_issues:
        raise AnalysisError(start_issues[0])
    graph, _ = model_units.convert_graph(graph)  # blocks fitted in another unit of the same kind
    refuse_unconverted(graph)  # a model in cycles, landings or starts with no usage rate: no number
    if isinstance(graph.get("network"), dict):  # #160: a network is never an availability diagram
        from backend.services.rbd_network import NETWORK_ONLY

        raise AnalysisError(NETWORK_ONLY)
    _check_limits(graph)
    require_blocks(graph)
    # A mixture life repaired imperfectly can't be simulated in good time yet.
    from backend.services import rbd_sim_guard

    rbd_sim_guard.check(graph)
    nodes = graph.get("nodes") or []
    raw_edges = graph.get("edges") or []
    edges = [
        (e["source"], e["target"])
        for e in raw_edges
        if e.get("source") and e.get("target")
    ]
    if not edges:
        raise AnalysisError("The diagram has no connections to analyse.")
    io_errors = _io_errors(graph)
    koon_errors, _ = _koon_checks(nodes, edges, {})
    if io_errors or koon_errors:
        raise AnalysisError(" ".join(io_errors + koon_errors))

    # RePyability's RepairableRBD simulates each node as its own unit, so a
    # repeated block (#102) can't be honoured: refuse rather than approximate.
    repeats, problems = rbd_repeats.find_repeats(nodes)
    if problems:
        raise AnalysisError(next(iter(problems.values())))
    if repeats:
        raise AnalysisError(rbd_repeats.repairable_message(nodes, repeats))

    node_ids = {n.get("id") for n in nodes}
    components: dict[Any, Any] = {}
    k: dict[Any, int] = {}
    labels: dict[Any, str] = {}
    gate_ids: set = set()  # synthetic voting gates — excluded from downtime
    working_nodes: set = set()
    broken_nodes: set = set()
    schedule_notes: list = []
    require_models(graph)

    for node in nodes:
        nid = node.get("id")
        ntype = node.get("type")
        if ntype in ("input", "output"):
            continue
        data = node.get("data") or {}
        label = data.get("label") or nid
        labels[nid] = label
        state = data.get("state")
        if state == "working":
            working_nodes.add(nid)
        elif state == "failed":
            broken_nodes.add(nid)
        pinned = state in ("working", "failed")
        if ntype == "knode":
            k[nid] = max(int(data.get("n") or 1), 1)
            gate_ids.add(nid)
            if state == "failed":
                # A vote point pinned failed (a what-if): a stand-in held broken.
                components[nid] = _always_up()
                continue
            # A junction (RePyability 0.12, #224): it never fails, so it's no
            # component — folded out of every analysis and simulation, in no
            # cut or path set, and never pinned (RePyability refuses that).
            components[nid] = PerfectReliability
            working_nodes.discard(nid)
            continue
        if ntype not in ("component", "standby"):
            raise AnalysisError(
                f"{label}: “{ntype}” blocks aren't supported in repairable "
                "diagrams yet — use component and standby blocks (each with a life "
                "model and a repair time), optionally with a k-of-n voting gate."
            )
        if pinned and not (data.get("model") and (data.get("repair") or data.get("instant_repair"))):
            # The override fixes its state; the stand-in is never consulted.
            components[nid] = _always_up()
            continue
        scheduled = None
        if data.get("covariate_schedules"):  # #52/#372: the load follows the plant's clock
            from backend.services import rbd_tvc

            scheduled = rbd_tvc.repairable_schedule(data, ntype, label, resolve_model)
        if any(is_joint(m) for m in _unit_models(data)):
            raise AnalysisError(JOINT_REPAIRABLE.format(where=label))
        from backend.services import rbd_repairable_blocks

        if rbd_repairable_blocks.block_has(data) or data.get(rbd_repairable_blocks.KEY):
            # A fitted repairable model and its replacement rule (#367): the live surpyval model is the
            # component's life and repair, which RePyability takes as it is.
            process = (rbd_repairable_blocks.build(data.get("model"), f"“{label}”", resolve_model)
                       if rbd_repairable_blocks.block_has(data) else None)
            problems = rbd_repairable_blocks.check(data, label, ntype, True, process)
            if problems:
                raise AnalysisError(problems[0])
            components[nid] = rbd_maintenance.repairable_component(data, label, process, resolve_model)
            continue
        if scheduled is not None:
            # RePyability's repairable "covariates" (#372): the live regression model is the life, run
            # under the schedule on the diagram's clock; repairs reset age, never the schedule.
            live, schedule, notes = scheduled
            spec = (rbd_maintenance.repairable_component(data, label, live, resolve_model)
                    if rbd_maintenance.has_extras(data) else None)
            if not isinstance(spec, dict):
                spec = {"reliability": live, "repairability": "instant" if data.get("instant_repair")
                        else _repair_distribution(data, label, resolve_model)}
            spec["covariates"] = schedule
            components[nid] = spec
            schedule_notes.extend(notes)
            continue
        reliability = _build_distribution(data.get("model"), label, resolve_model, None)
        if ntype == "standby":
            # A duty unit plus spares, each repaired on its own (#156).
            repair = _repair_distribution(data, label, resolve_model)
            components[nid] = rbd_policies.standby_component(nid, data, label, reliability, repair)
            continue
        # Life + repair; plus costs, instant repair and maintenance (#99/#100,
        # #157).
        components[nid] = rbd_maintenance.repairable_component(data, label, reliability, resolve_model)

    if not components:
        raise AnalysisError("The diagram has no component nodes to analyse.")

    members: dict[str, list] = {}
    for nid, spec in components.items():
        if isinstance(spec, dict) and spec.get("group") is not None:
            members.setdefault(spec["group"], []).append(nid)
    extra: dict[str, Any] = {
        "repair_crews": rbd_policies.repair_crews(graph),
        "maintenance_groups": rbd_policies.maintenance_groups(graph, members),
    }
    groups = _ccf_groups(graph, components, repairable=True)
    input_node = "input" if "input" in node_ids else None
    output_node = "output" if "output" in node_ids else None
    loose = wiring_errors(nodes, edges, labels)
    if loose:
        raise AnalysisError(loose[0])

    def build(ccf_groups):
        try:
            return RepairableRBD(
                edges, components, k=k, input_node=input_node, output_node=output_node,
                downtime_cost_rate=rbd_maintenance.downtime_cost_rate(graph), ccf_groups=ccf_groups or None,
                capacity=capacity or None, **extra,
            )
        except ValueError as exc:
            text = str(exc)
            if text.startswith(("Component ", "Maintenance group", "maintenance_groups", "The members of a CCF",
                                "CCF group", "Common-cause")):
                # A block's settings RePyability refuses (already worded for a user).
                raise AnalysisError(_component_message(text, labels)) from exc
            raise AnalysisError(
                "The diagram isn't a valid reliability block diagram: "
                f"{_repyability_message(exc)}. Check that every component is wired between the input and output."
            ) from exc

    rbd = build(groups if with_ccf else None)
    if any(isinstance(c, dict) and "covariates" in c for c in components.values()):
        _SCHEDULED[rbd] = list(dict.fromkeys(schedule_notes))
    if groups:
        from backend.services import rbd_ccf

        reason = None
        if not with_ccf:
            reason = "Left out on request."
        elif with_ccf == "long_run":
            reason = rbd_ccf.long_run_refusal(rbd, working_nodes, broken_nodes)
        else:
            reason = rbd_ccf.common_cause_refusal(rbd, working_nodes, broken_nodes,
                                                  _node_states(current_state, labels, resolve_model))
        if reason is not None and with_ccf:
            rbd = build(None)
            reason = _with_labels(reason, labels)
        # In every figure but the exact failure frequency (#328): planned
        # outages that take time aren't worked out with the groups yet.
        frequency = rbd_ccf.frequency_refusal(rbd) if reason is None and with_ccf else None
        _CCF_STATUS[rbd] = {"groups": len(groups), "included": reason is None, "reason": reason,
                            "mode": "long_run" if with_ccf == "long_run" else "all",
                            "frequency_reason": _with_labels(frequency, labels) if frequency else None}
    return rbd, labels, gate_ids, working_nodes, broken_nodes


#: The built RBDs with a block on a covariate schedule (#372), and the
#: schedules' warnings (values held at the fitted range, a path held after
#: its layout); weakly keyed, so it goes with the RBD.
_SCHEDULED: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()


def covariate_schedule_summary(rbd) -> Optional[dict]:
    """``{"note", "warnings"}`` for an RBD with a block on a covariate
    schedule (the plain words every repairable result carries), else None."""
    try:
        notes = _SCHEDULED.get(rbd)
    except TypeError:
        return None
    if notes is None:
        return None
    from backend.services import rbd_tvc

    return {"note": rbd_tvc.REPAIRABLE_NOTE, "warnings": list(notes)}


#: Whether each built RBD has its diagram's common-cause groups in it (see
#: :func:`common_cause_status`); weakly keyed, so it goes with the RBD.
_CCF_STATUS: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()


def common_cause_status(rbd) -> Optional[dict]:
    """For an RBD :func:`_build_repairable_rbd` built from a diagram with
    common-cause groups: ``{"groups", "included", "reason", "mode"}`` —
    whether the groups are in it and, when not, RePyability's reason in the
    blocks' labels. None for a diagram without groups."""
    try:
        return _CCF_STATUS.get(rbd)
    except TypeError:
        return None


def common_cause_summary(rbd, overrides: Optional[dict] = None, graph: Optional[dict] = None) -> Optional[dict]:
    """The ``common_cause`` an availability result carries (#185, #226): how
    many groups, whether every figure includes them, the reason when they're
    left out and, when included, the exact long-run availability without
    them (what the groups cost). None for a diagram without groups."""
    status = common_cause_status(rbd)
    if status is None:
        return None
    out: dict[str, Any] = {"groups": status["groups"], "included": status["included"],
                           "reason": status["reason"]}
    if graph is not None:
        bases = {ccf_basis(g) for g in graph.get("ccf_groups") or []
                 if isinstance(g, dict) and len(g.get("members") or []) >= 2}
        out["basis"] = bases.pop() if len(bases) == 1 else ("mixed" if bases else "rate")
    if status["included"]:
        out["availability_without_common_cause"] = _without_groups_availability(rbd, overrides or {})
    if status.get("frequency_reason"):
        # The one figure left out (#328), and why.
        out["frequency_left_out"] = FREQUENCY_LEFT_OUT
        out["frequency_reason"] = plain_reason(status["frequency_reason"])
    return out


_IMPORTANCE_NAMES = {"birnbaum": "Birnbaum", "unavailability_criticality": "share of downtime",
                     "risk_achievement_worth": "risk achievement worth",
                     "risk_reduction_worth": "risk reduction worth",
                     "improvement_potential": "improvement potential", "fussell_vesely": "Fussell-Vesely"}


def _importance_gaps(common_cause: dict, importance: dict) -> None:
    """Say which importance measures the engine gives no value for with
    common-cause groups whose tests take time (#328), rather than show a
    blank column without a reason."""
    rows = [r for r in (importance or {}).values() if isinstance(r, dict) and not r.get("pinned")]
    missing = [name for key, name in _IMPORTANCE_NAMES.items()
               if rows and all(r.get(key) is None for r in rows)]
    if missing:
        common_cause["importance_left_out"] = (
            f"{', '.join(missing).capitalize()} {'is' if len(missing) == 1 else 'are'} left out: "
            "not worked out yet with common-cause groups when proof tests or replacements take time.")


#: Why the exact failure frequency (and mean up and down times) is left out
#: of a diagram whose common-cause groups are in every other figure (#328).
FREQUENCY_LEFT_OUT = (
    "The exact failure frequency, and the mean up and down times built on it, are left out: they aren't worked "
    "out yet with common-cause groups when proof tests or replacements take time. Every other figure includes "
    "the groups; a simulation estimates these three, groups included.")


def _without_groups_availability(rbd, overrides: dict) -> Optional[float]:
    """The exact long-run availability of ``rbd`` without its common-cause
    groups (None where there's no exact value)."""
    try:
        twin = RepairableRBD(**{**rbd._init_args, "ccf_groups": None})
        with np.errstate(all="ignore"), ignore_warnings(RuntimeWarning):
            return _f(twin.mean_availability(**overrides))
    except Exception:  # noqa: BLE001 - only a comparison figure
        return None


def _component_message(text: str, labels: dict) -> str:
    """RePyability's message about a component, naming blocks by label."""
    for nid, label in labels.items():
        text = text.replace(f"'{nid}'", f"“{label}”")
    from backend.services import rbd_tvc  # a block on a covariate schedule (#372): the library's words, no code

    text = rbd_tvc.plain_refusal(text)
    from backend.services import rbd_maintenance  # a task in running hours it can't take (#365)

    text = rbd_maintenance.plain_refusal(text)
    # A common-cause group whose members differ, in plain words.
    same = _CCF_NOT_IDENTICAL.match(text)
    if same:
        text = (f"The common-cause group [{same.group(1)}] needs identical blocks: give its members exactly "
                "the same life and repair models.")
    return plain_reason(text)


_CCF_NOT_IDENTICAL = re.compile(r"^The members of a CCF group, \[(.*?)\], must be identical components\b")


# RePyability's reasons end with the Python call that would simulate the
# system ("… Simulate the system with availability() or cost().") — calls a
# Reliafy user can't make (#186) — and count a crew's jobs as "components"
# (each unit of a standby group is one). Relayed without the call, and
# naming what the count is.
# Matched from the literal "with", then widened by hand over the whitespace
# (and one comma) before it, so the time taken grows only with the text's length.
_PY_CALL = re.compile(r"with\s+availability\((?:demand=\.\.\.)?\)(?:\s+or\s+cost\(\))?")
# What followed the call, still agreeing with it ("by simulation, with
# availability() or cost(), which take any"): one simulation takes it.
_WHICH_TAKE = re.compile(r"\bsimulation, which take\b")
# Matched from the literal text; the crew count before it is read by hand.
_CREW_JOBS = re.compile(r" repair crew\(s\) for (\d+) components\b")


def plain_reason(text):
    """A RePyability reason in Reliafy's words (see ``_PY_CALL``), naming no
    simulation engine (:func:`hide_engine_names`); anything but a string is
    returned as is. Idempotent, so saved results can be cleaned again."""
    if not isinstance(text, str):
        return text
    text = hide_engine_names(_WHICH_TAKE.sub("simulation, which takes", _drop_py_calls(text)))
    return _crew_jobs(text)


def _drop_py_calls(text: str) -> str:
    """``text`` without RePyability's ", with availability() or cost()" (the
    whitespace before "with" is required; a comma before that goes too)."""
    out, pos = [], 0
    for m in _PY_CALL.finditer(text):
        start = m.start()
        while start > pos and text[start - 1].isspace():
            start -= 1
        if start == m.start():
            continue
        if start > pos and text[start - 1] == ",":
            start -= 1
        out.append(text[pos:start])
        pos = m.end()
    out.append(text[pos:])
    return "".join(out)


def _crew_jobs(text: str) -> str:
    """"N repair crew(s) for M components" as "N repair crews for M repair jobs
    (each unit of a standby group is one)"."""
    out, pos = [], 0
    for m in _CREW_JOBS.finditer(text):
        start = m.start()
        while start > pos and text[start - 1].isdecimal():
            start -= 1
        if start == m.start():
            continue
        crews = text[start:m.start()]
        out.append(text[pos:start])
        out.append(f"{crews} repair crew{'s' if crews != '1' else ''} for "
                   f"{m.group(1)} repair jobs (each unit of a standby group is one)")
        pos = m.end()
    out.append(text[pos:])
    return "".join(out)


def plain_reasons(payload: dict) -> dict:
    """An availability payload with RePyability's reasons in Reliafy's words
    (:func:`plain_reason`) and no simulation engine named
    (:func:`generic_engine_fields`), also those of a result saved before
    (#186)."""
    if not isinstance(payload, dict):
        return payload
    out = generic_engine_fields(payload)
    for key in ("long_run_method", "safety"):
        if isinstance(out.get(key), dict):
            out[key] = {k: plain_reason(v) if k in ("reason", "note") else v for k, v in out[key].items()}
    exact = out.get("exact")
    if isinstance(exact, dict):
        exact = {**exact, "message": plain_reason(exact.get("message")),
                 **({"cost_note": plain_reason(exact["cost_note"])} if "cost_note" in exact else {})}
        if isinstance(exact.get("routes"), dict):
            exact["routes"] = {k: ({**r, "reason": plain_reason(r.get("reason"))} if isinstance(r, dict) else r)
                               for k, r in exact["routes"].items()}
        out["exact"] = exact
    return out


def _resample_step(timeline, values, grid) -> np.ndarray:
    """Resample a right-continuous step series onto ``grid``.

    ``values[i]`` holds from ``timeline[i]`` until the next event, so the value
    at grid time ``t`` is the one at the latest timeline point <= ``t`` (grid
    times before the first event take the first value). ``timeline`` must be
    sorted ascending; it is typically irregular (Monte-Carlo event times), which
    is why it can't simply be plotted against an evenly spaced axis.
    """
    timeline = np.asarray(timeline, dtype=float)
    values = np.asarray(values, dtype=float)
    idx = np.searchsorted(timeline, np.asarray(grid, dtype=float), side="right") - 1
    idx = np.clip(idx, 0, values.size - 1)
    return values[idx]


def _availability_curve(res, t_simulation: float) -> Optional[dict]:
    """The time-dependent availability curve (with its pointwise 90% band when
    the result provides one), resampled onto a uniform grid."""
    av_series = getattr(res, "availability", None)
    timeline = getattr(res, "timeline", None)
    if av_series is None or timeline is None:
        return None
    arr = np.atleast_1d(np.asarray(av_series, dtype=float))
    tl = np.atleast_1d(np.asarray(timeline, dtype=float))
    if arr.size < 2 or tl.size != arr.size:
        return None
    grid = np.linspace(0.0, float(t_simulation), _GRID_POINTS)
    curve = {"t": grid.tolist(), "availability": _clean(_resample_step(tl, arr, grid))}
    interval = getattr(res, "availability_interval", None)
    if callable(interval):
        try:
            lower, upper = interval(_AVAIL_CONFIDENCE)
            curve["lower"] = _clean(_resample_step(tl, lower, grid))
            curve["upper"] = _clean(_resample_step(tl, upper, grid))
            curve["confidence"] = _AVAIL_CONFIDENCE
        except Exception:  # noqa: BLE001 - the band is optional
            pass
    return curve


_IMPORTANCE_METHODS = {
    # payload key -> RepairableRBD method (each evaluated at the blocks'
    # long-run availabilities)
    # (Fussell–Vesely, exact since RePyability 0.11, is taken separately, with
    # the rare-event sum over the listed cut sets as its fallback.)
    "birnbaum": "birnbaum_importance",
    "criticality": "criticality_importance",  # failure-oriented (0.9 default)
    "risk_achievement_worth": "risk_achievement_worth",
    "risk_reduction_worth": "risk_reduction_worth",
    "improvement_potential": "improvement_potential",
}


def _steady_importance(rbd, labels, gate_ids, overrides, steady, cut_sets) -> dict:
    """Per-block steady-state importance measures, keyed by node id, evaluated
    at the blocks' long-run availabilities (RePyability's RepairableRBD
    methods). Voting gates are not components and are left out."""
    measures: dict[str, dict] = {}
    for key, method in _IMPORTANCE_METHODS.items():
        try:
            with np.errstate(all="ignore"):
                measures[key] = getattr(rbd, method)(**overrides)
        except Exception:  # noqa: BLE001 - report what we can
            measures[key] = {}
    try:
        node_av = rbd.node_availability()
    except Exception:  # noqa: BLE001
        node_av = {}
    try:
        # Exact since RePyability 0.11 (#137), at the long-run availabilities.
        with np.errstate(all="ignore"):
            measures["fussell_vesely"] = {n: float(v) for n, v in rbd.fussell_vesely(**overrides).items()}
    except Exception:  # noqa: BLE001 - the rare-event sum over the listed cut sets
        try:
            probs = rbd._probabilities_with_overrides(
                node_av, overrides.get("working_nodes"), overrides.get("broken_nodes"))
            q_sys = (1.0 - steady) if steady is not None and np.isfinite(steady) else np.nan
            measures["fussell_vesely"] = {
                n: float(v) for n, v in _fussell_vesely(probs, cut_sets, q_sys).items()}
        except Exception:  # noqa: BLE001
            measures["fussell_vesely"] = {}
    working = overrides.get("working_nodes") or set()
    broken = overrides.get("broken_nodes") or set()
    try:
        # Structural importance (#68): the structure alone, so it stands where
        # the exact long run doesn't (a simulation-only diagram).
        measures["structural"] = rbd.structural_importance(working or None, broken or None)
    except Exception:  # noqa: BLE001
        measures["structural"] = {}
    sys_unavail = (1.0 - steady) if steady is not None and np.isfinite(steady) else None

    out: dict[str, dict] = {}
    for nid in rbd.components:
        if nid in gate_ids:
            continue
        if nid in working:
            a_i = 1.0
        elif nid in broken:
            a_i = 0.0
        else:
            a_i = _f(node_av.get(nid))
        row: dict[str, Any] = {
            "label": labels.get(nid, str(nid)),
            "availability": a_i,
            "pinned": "working" if nid in working else "failed" if nid in broken else None,
        }
        for key, vals in measures.items():
            row[key] = _f(vals[nid]) if nid in vals else None
        # Failure-oriented criticality: the share of system unavailability
        # attributable to this block, I_B·(1−A_i)/(1−A_sys) — RePyability's
        # ``criticality_importance`` default since 0.9 (the success-oriented
        # form, I_B·A_i/A_sys, is ≈1 for every series block of a
        # high-availability system and so doesn't rank them).
        b = row.get("birnbaum")
        if b is not None and a_i is not None and sys_unavail and sys_unavail > 0:
            row["unavailability_criticality"] = _f(b * (1.0 - a_i) / sys_unavail)
        else:
            row["unavailability_criticality"] = None
        out[str(nid)] = row
    return out


def _simulated_criticality(res, labels, gate_ids) -> dict:
    """Per-block criticality indices observed in the availability simulation
    (``AvailabilityResult.criticalities``), keyed by node id; gates excluded."""
    crit = getattr(res, "criticalities", None)
    if crit is None:
        return {}
    oci = crit.operational_criticality_index
    fci = crit.failure_criticality_index
    rci = crit.restoration_criticality_index
    series = {
        "operational_criticality_up": oci.up,
        "operational_criticality_down": oci.down,
        "failure_criticality": fci.per_system_failure,
        "failure_criticality_per_component": fci.per_component_failure,
        "restoration_criticality": rci.by_system,
        "restoration_criticality_per_component": rci.by_component,
    }
    ids: set = set()
    for d in series.values():
        ids.update(d.keys())
    out: dict[str, dict] = {}
    for nid in ids:
        if nid in gate_ids:
            continue
        row: dict[str, Any] = {"label": labels.get(nid, str(nid))}
        for key, d in series.items():
            # A block that never failed/restored in the simulation has no
            # entry — a genuine zero share, not a missing value.
            row[key] = _f(d.get(nid, 0.0))
        out[str(nid)] = row
    return out


def _z(confidence: float) -> float:
    """The two-sided normal quantile for ``confidence``."""
    from scipy.stats import norm

    return float(norm.ppf(0.5 + confidence / 2.0))


def _even(n) -> int:
    """``n`` rounded down to an even count (antithetic runs come in pairs),
    at least 2."""
    return max(2, int(n) - int(n) % 2)


def _availability_tolerance(unavailability) -> float:
    """The half-width target for the window's mean availability:
    :data:`_AVAIL_REL_TOLERANCE` of the long-run unavailability (of the
    availability, for a system that is mostly down), never looser than
    :data:`_AVAIL_MAX_TOLERANCE`. So 99.99% is pinned to ±0.0005 percentage
    points, 98% to ±0.1."""
    try:
        u = float(unavailability)
    except (TypeError, ValueError):
        return _AVAIL_MAX_TOLERANCE
    if not np.isfinite(u):
        return _AVAIL_MAX_TOLERANCE
    scale = min(max(u, 0.0), max(1.0 - u, 0.0))
    return float(min(max(_AVAIL_REL_TOLERANCE * scale, _AVAIL_MIN_TOLERANCE), _AVAIL_MAX_TOLERANCE))


def _plan_simulation(per_rep: float, n_max: int, t_sim: float,
                     user_horizon: bool) -> tuple[int, int, float, bool]:
    """``(batch, max_n, horizon, shortened)`` fitting :data:`_AVAIL_TIME_BUDGET`
    at ``per_rep`` seconds per replication.

    ``max_n`` is the most replications that fit the budget, capped at
    ``n_max`` and floored at :data:`_AVAIL_MIN_SIMS`, and rounded down to
    whole batches so it moves in coarse steps (a run that reaches its target
    doesn't depend on it at all). When even the floor won't fit, a *default*
    horizon is shortened in proportion (simulation cost is proportional to the
    number of failure events, i.e. to the horizon); a horizon the user chose is
    kept unless the floor would take over :data:`_AVAIL_USER_TIME_LIMIT`
    seconds, when it is shortened to fit that.
    """
    n_max = _even(n_max)
    n_floor = _even(min(_AVAIL_MIN_SIMS, n_max))
    if per_rep * n_floor > _AVAIL_TIME_BUDGET:
        budget = _AVAIL_TIME_BUDGET
        if user_horizon:
            budget = max(budget, _AVAIL_USER_TIME_LIMIT)
            if per_rep * n_floor <= budget:
                return n_floor, n_floor, t_sim, False
        return n_floor, n_floor, t_sim * budget / (per_rep * n_floor), True
    max_n = _even(min(n_max, max(n_floor, _AVAIL_TIME_BUDGET / per_rep)))
    batch = _even(min(_AVAIL_BATCH, max_n))
    return batch, batch * (max_n // batch), t_sim, False


def _simulate(rbd, t_sim: float, overrides: dict, n: int, seed: int = _AVAIL_SEED, **kwargs):
    """``(result, antithetic)``: RePyability's availability simulation, seeded,
    in antithetic pairs when every block's draws can be replayed (surpyval
    parametric models) and plain otherwise. ``kwargs`` pass the stopping rule
    through; its "did not converge" warning is reported in the result's
    precision instead.

    A plain simulation (``control_variate=False, conditional=False``): since
    RePyability 0.12 a run's mean intervals are by default the exact (or
    conditional) mean with no error where the exact methods give it, so a run
    to a tolerance would stop after one batch. Here the simulations' own
    intervals drive the stopping rule, the curve and the criticality indices;
    the exact window mean is reported beside them (:func:`_window_exact`)."""
    plain = {"control_variate": False, "conditional": False}
    with ignore_warnings(RuntimeWarning):
        try:
            res = rbd.availability(t_simulation=t_sim, mc_samples=_even(n), method="c", seed=seed,
                                   antithetic=True, **plain, **kwargs, **overrides)
            return res, True
        except NotImplementedError:
            return rbd.availability(t_simulation=t_sim, mc_samples=n, method="c", seed=seed,
                                    **plain, **kwargs, **overrides), False


def window_mean_exact_ok(graph: dict) -> bool:
    """Whether a simulation's window mean may be the exact (or numerical)
    one: up to :data:`EXACT_WINDOW_MEAN_MAX_BLOCKS` blocks. Above it the
    simulated mean stands — in the app and in "Download as Python" alike."""
    return count_blocks(graph) <= EXACT_WINDOW_MEAN_MAX_BLOCKS


def window_routes(rbd) -> dict:
    """``{"mission_availability": route, "expected_cost": route}`` from
    RePyability's ``analysis_routes()`` (None where it has none)."""
    try:
        routes = rbd.analysis_routes()
    except Exception:  # noqa: BLE001 - no exact window figures, then
        return {"mission_availability": None, "expected_cost": None}
    return {key: getattr(routes.get(key), "route", None)
            for key in ("mission_availability", "expected_cost")}


def _window_exact(rbd, graph: dict, t_sim: float, overrides: dict,
                  node_states: Optional[dict]) -> tuple[Optional[float], str]:
    """``(value, basis)``: the window's mean availability from RePyability's
    ``mission_availability`` (from the same start as the simulation) when its
    route is exact or numerical, its basis that route; otherwise
    ``(None, "simulation")``. Not for a diagram above
    :data:`EXACT_WINDOW_MEAN_MAX_BLOCKS` blocks (:func:`window_mean_exact_ok`)."""
    if not window_mean_exact_ok(graph):
        return None, "simulation"
    route = window_routes(rbd)["mission_availability"]
    if route not in _OVER_TIME_OK:
        return None, "simulation"
    state_kw = {"state": node_states} if node_states else {}
    try:
        with ignore_warnings(RuntimeWarning), np.errstate(all="ignore"):
            value = _f(rbd.mission_availability(float(t_sim), **overrides, **state_kw))
    except Exception:  # noqa: BLE001 - the simulated mean stands
        return None, "simulation"
    if value is None:
        return None, "simulation"
    return min(1.0, max(0.0, value)), route


def _size_simulation(rbd, t_sim: float, n_max: int, overrides: dict,
                     user_horizon: bool) -> tuple[int, int, float, bool]:
    """``(batch, max_n, horizon, shortened)`` for a run to the precision
    target: a pilot batch times one replication and :func:`_plan_simulation`
    turns the time budget into a replication limit. For a window the user
    chose, :data:`_AVAIL_PROBE_SIMS` replications are timed first, and the
    pilot batch is skipped when it alone would overrun the budget."""
    if n_max <= _AVAIL_PILOT_SIMS:
        n = _even(n_max)
        return n, n, t_sim, False

    def timed(n: int) -> float:
        start = time.perf_counter()
        _simulate(rbd, t_sim, overrides, n)
        return max((time.perf_counter() - start) / n, 1e-9)

    try:
        per_rep = timed(_AVAIL_PROBE_SIMS) if user_horizon else None
        if per_rep is None or per_rep * _AVAIL_PILOT_SIMS <= _AVAIL_TIME_BUDGET:
            per_rep = timed(_AVAIL_PILOT_SIMS)
    except Exception:  # noqa: BLE001 - the real run reports the problem
        n = _even(min(_AVAIL_BATCH, n_max))
        return n, n, t_sim, False
    return _plan_simulation(per_rep, n_max, t_sim, user_horizon)


def _life_scale(graph: dict) -> float:
    """The longest mean life among the diagram's blocks (0 when none is
    known without a model resolver)."""
    best = 0.0
    for node in graph.get("nodes") or []:
        model = (node.get("data") or {}).get("model")
        if isinstance(model, dict):
            mean = _spec_mean(model)
            if mean:
                best = max(best, mean)
    return best


def chosen_horizon(t_simulation, *graphs: dict) -> tuple[Optional[float], bool]:
    """``(window, capped)`` for a simulation window the user chose.

    ``window`` is None when ``t_simulation`` isn't a finite positive number
    (the default window applies). Otherwise it is kept up to
    :data:`_AVAIL_MAX_HORIZON_FACTOR` times the longer of the diagrams'
    default window (:func:`_availability_horizon`) and their longest mean
    block life — a thousand lifetimes covers any steady state or ownership
    period — and capped there (``capped`` true; results report it as a
    shortened window)."""
    try:
        t = float(t_simulation)
    except (TypeError, ValueError):
        return None, False
    if not np.isfinite(t) or t <= 0:
        return None, False
    reference = max((max(_availability_horizon(g), _life_scale(g)) for g in graphs), default=0.0)
    cap = _AVAIL_MAX_HORIZON_FACTOR * reference
    if cap > 0 and t > cap:
        return float(cap), True
    return t, False


def _run_to_precision(rbd, t_sim: float, overrides: dict, batch: int, max_n: int,
                      tolerance: float, expect_downtime: bool, seed: int = _AVAIL_SEED):
    """``(result, antithetic)`` of a run to ``tolerance`` on the window's mean
    availability. RePyability stops as soon as the interval is narrow enough,
    and one batch that saw no system downtime at all has a zero-width
    interval — for a system that does go down that is a lack of evidence, not
    precision, so the run is then repeated at ``max_n``."""
    kwargs = {"confidence": _AVAIL_STOP_CONFIDENCE}
    if max_n > batch:
        kwargs.update(tolerance=tolerance, max_samples=max_n)
    res, antithetic = _simulate(rbd, t_sim, overrides, batch, seed=seed, **kwargs)
    if (expect_downtime and max_n > getattr(res, "n_simulations", max_n)
            and not float(getattr(res, "system_downtime", 1.0) or 0.0) > 0.0):
        res, antithetic = _simulate(rbd, t_sim, overrides, max_n, seed=seed)
    return res, antithetic


def _quick_simulation(rbd, t_sim: float, overrides: dict, time_budget_s: float,
                      max_replications: Optional[int], seed: int = _AVAIL_SEED):
    """``(result, antithetic, blocks)`` of a time-capped availability run
    (#147): a pilot block of :data:`_QUICK_BLOCK` replications is timed, then
    one run of as many whole blocks as the rest of ``time_budget_s`` pays for,
    capped at ``max_replications`` (the pilot alone when that is one or none).

    Since RePyability 0.12 simulation ``r`` of a seeded run draws the same
    numbers however many simulations the run has, so the result is exactly
    :func:`_simulate`'s fixed run of its ``n_simulations`` (the in-process and
    compute paths agree for a seed, whatever the machine), and its first
    block is the pilot. Plain simulations, as every run here
    (:func:`_simulate`); ``rbd.shards`` / ``availability_from_chunks`` would
    save the pilot's rework but apply the default (exact) means."""
    cap = _even(max_replications) if max_replications else None
    block = _QUICK_BLOCK if cap is None else min(_QUICK_BLOCK, cap)
    start = _clock()
    res, antithetic = _simulate(rbd, t_sim, overrides, block, seed=seed)
    elapsed = max(_clock() - start, 1e-9)
    # Whole blocks that fit what is left of the budget (the rerun repeats the
    # pilot's block, so the run takes about the budget in all), then the cap.
    n = block * max(int((float(time_budget_s) - elapsed) // elapsed), 1)
    if cap is not None:
        n = min(n, cap)
    if n > block:
        res, antithetic = _simulate(rbd, t_sim, overrides, n, seed=seed)
    return res, antithetic, -(-n // block)


def _precision(res, tolerance: float, antithetic: bool, max_n: Optional[int],
               expect_downtime: bool) -> Optional[dict]:
    """How precisely the simulation pinned down the window's mean availability:
    its confidence interval, the target it was run to, and whether it got
    there (``max_n`` is None for a fixed replication count)."""
    try:
        ci = res.mean_availability_interval(_AVAIL_CONFIDENCE)
    except Exception:  # noqa: BLE001 - a result without per-run up times
        return None
    se = _f(ci.standard_error)
    # z·SE, unclipped: the interval is clipped to [0, 1], its precision isn't.
    half = None if se is None else _z(_AVAIL_CONFIDENCE) * se
    # Reached on the stopping rule's own (95%) interval, the one the run was made to.
    reached = se is not None and _z(_AVAIL_STOP_CONFIDENCE) * se <= tolerance and (se > 0.0 or not expect_downtime)
    return {
        "window_availability": _f(ci.estimate),
        "lower": _f(ci.lower),
        "upper": _f(ci.upper),
        "half_width": half,
        "standard_error": se,
        "confidence": _AVAIL_CONFIDENCE,
        "tolerance": tolerance,
        "reached": bool(reached),
        "n_simulations": int(res.n_simulations),
        "max_simulations": max_n,
        "antithetic": bool(antithetic),
        "mode": "fixed" if max_n is None else "tolerance",
    }


def analyze_availability(
    graph: dict,
    resolve_model=None,
    t_simulation: Optional[float] = None,
    n_simulations: Optional[int] = None,
    simulate: bool = True,
    state: Optional[dict] = None,
    time_budget_s: Optional[float] = None,
    seed: Optional[int] = None,
    max_replications: Optional[int] = None,
) -> dict:
    """Availability analysis of a repairable RBD: steady-state uptime, mean up/
    down time, failure frequency, each component's share of downtime, and
    per-block importance / criticality measures.

    The simulation runs to a precision target on the window's mean
    availability (see :func:`_availability_tolerance`), bounded by the time
    budget and by :data:`_AVAIL_SIMS` replications (read at call time so tests
    can shrink it). ``n_simulations`` runs exactly that many instead (rounded
    up to whole antithetic pairs).

    ``simulate=False`` skips the simulation: the exact long-run figures,
    importance, costs and downtime split only (what every user gets for free,
    beside :func:`exact_availability`). ``state`` (canonical, from
    :func:`parse_current_state`) starts the simulation from the blocks'
    current states; the long-run figures don't depend on it.

    ``time_budget_s`` makes it a quick run instead (#147, the free tier's):
    whole blocks of :data:`_QUICK_BLOCK` replications, as many as fit that
    many seconds (see :func:`_quick_simulation`), capped at
    ``max_replications``; the result is flagged ``quick`` and is exactly the
    fixed run of its ``replications``. ``seed`` defaults to
    :data:`_AVAIL_SEED`."""
    from backend.services import rbd_costs, rbd_maintenance, rbd_policies

    # Sub-system and n-identical blocks drawn out, then blocks fitted in another unit of the
    # same kind converted to the diagram's unit, and listed.
    graph = rbd_repairable_expand.expand(graph, resolve_model)
    graph, conversions = model_units.convert_graph(graph)
    fixed_n = bool(n_simulations)
    n_sims = int(n_simulations) + int(n_simulations) % 2 if n_simulations else _AVAIL_SIMS
    seed = _AVAIL_SEED if seed is None else int(seed)
    quick = bool(simulate and time_budget_s and time_budget_s > 0)
    if quick:
        fixed_n = True  # a quick run is a fixed run of what fits its budget
    rbd, labels, gate_ids, working_nodes, broken_nodes = _build_repairable_rbd(
        graph, resolve_model, state=state
    )
    # Voting gates are junctions (#224): exactly perfect, and never pinned.
    overrides = {"working_nodes": working_nodes, "broken_nodes": broken_nodes}
    # Common-cause groups (#226): in every figure below, or in none (and why).
    common_cause = common_cause_summary(rbd, overrides, graph)
    # The simulation alone takes the current state (the long-run figures and
    # importance are the same whatever the blocks' states now).
    node_states = _node_states(state, labels, resolve_model)
    sim_overrides = {**overrides, "state": node_states} if node_states else overrides
    sets = _structure_sets(rbd)
    # Blocks that may not start at the window's start: the simulation and the window's figures are
    # mixed over the start states (the long-run figures don't depend on the start).
    mixed = _start_mixed(rbd, graph, state, labels, resolve_model)

    try:
        steady = float(rbd.mean_availability(**overrides))
    except NotImplementedError:
        # No exact long-run value (limited repair crews for wear-out lives,
        # say), so the simulation gives the availability. (Proof tests whose
        # tests or repairs take time are numerical since RePyability 0.12,
        # #159; block replacement is exact since 0.10.)
        steady = None
    except Exception as exc:  # noqa: BLE001
        raise AnalysisError(f"Couldn't compute availability: {exc}") from exc

    # A simulation horizon long enough to reach steady state: a few multiples of
    # the slowest component's characteristic life, unless the user set one.
    t_chosen, horizon_shortened = chosen_horizon(t_simulation, graph)
    user_horizon = t_chosen is not None
    # From now (#155) the default window is sized to the blocks' remaining life.
    t_simulation = t_chosen if user_horizon else _availability_horizon(graph, state)
    batch = max_n = n_sims
    if simulate and not fixed_n:
        batch, max_n, t_simulation, shortened = _size_simulation(
            mixed, float(t_simulation), n_sims, sim_overrides, user_horizon)
        horizon_shortened = horizon_shortened or shortened
    if not simulate:
        tolerance = None
    elif steady is not None:
        tolerance = _availability_tolerance(1.0 - steady)
    else:
        tolerance = _availability_tolerance(
            rbd_maintenance.estimated_unavailability(rbd, float(t_simulation), overrides))
    expect_downtime = bool(steady is None or (np.isfinite(steady) and steady < 1.0))

    res = None
    per_node = []
    sim = {"mean_up_time": None, "mean_down_time": None, "failure_frequency": None}
    curve = None
    criticality: dict = {}
    precision = None
    batches = None
    try:
        if not simulate:
            n_sims = 0
        elif quick:
            res, antithetic, batches = _quick_simulation(
                mixed, float(t_simulation), sim_overrides, float(time_budget_s),
                max_replications, seed)
        elif fixed_n:
            res, antithetic = _simulate(mixed, float(t_simulation), sim_overrides, n_sims, seed=seed)
        else:
            res, antithetic = _run_to_precision(
                mixed, float(t_simulation), sim_overrides, batch, max_n, tolerance, expect_downtime,
                seed=seed)
        if res is None:
            raise _NoSimulation
        n_sims = int(getattr(res, "n_simulations", n_sims))
        precision = _precision(res, tolerance, antithetic, None if fixed_n else max_n,
                               expect_downtime)
        if precision is not None and quick:
            precision["mode"] = "quick"
        if precision is not None:
            # The window's mean: exact where RePyability works it out, the
            # simulated interval kept beside it as the run's precision.
            exact_window, window_basis = _window_exact(mixed, graph, float(t_simulation), overrides,
                                                       node_states)
            precision["simulated_window_availability"] = precision["window_availability"]
            if exact_window is not None:
                precision["window_availability"] = exact_window
            precision["window_availability_basis"] = window_basis
        sim = {
            "mean_up_time": _f(getattr(res, "mean_up_time", None)),
            "mean_down_time": _f(getattr(res, "mean_down_time", None)),
            "failure_frequency": _f(getattr(res, "failure_frequency", None)),
        }
        downtime = getattr(res, "node_downtime", None) or {}
        # Exclude synthetic voting gates (they never fail); share is over real
        # components only.
        real = {nid: dt for nid, dt in downtime.items() if nid not in gate_ids}
        total_dt = sum(v for v in real.values() if v) or 1.0
        for nid, dt in real.items():
            per_node.append({
                "id": str(nid), "label": labels.get(nid, str(nid)),
                "downtime": _f(dt),
                "share": _f((dt or 0.0) / total_dt),
            })
        per_node.sort(key=lambda r: (r["share"] or 0.0), reverse=True)
        # Time-dependent availability curve. The MC series is indexed by
        # irregular event times (``res.timeline``) — resample it onto a
        # uniform grid rather than plotting it against an even axis (#80).
        curve = _availability_curve(res, float(t_simulation))
        try:
            criticality = _simulated_criticality(res, labels, gate_ids)
        except Exception:  # noqa: BLE001
            criticality = {}
    except Exception:  # noqa: BLE001 - the steady-state figure still stands
        pass

    # Exact steady-state MUT / MDT / failure frequency (Birnbaum/Vesely
    # formula); the finite-window simulation estimates are the fallback.
    exact: dict[str, Optional[float]] = {}
    for key, method in (("mean_up_time", "mean_up_time"),
                        ("mean_down_time", "mean_down_time"),
                        ("failure_frequency", "system_failure_frequency")):
        try:
            with np.errstate(all="ignore"):
                exact[key] = _f(getattr(rbd, method)(**overrides))
        except Exception:  # noqa: BLE001
            exact[key] = None
    figures = {k: (exact[k] if exact.get(k) is not None else sim[k]) for k in sim}
    figures_basis = {
        k: ("exact" if exact.get(k) is not None else "simulation") for k in sim
    }

    try:
        importance = _steady_importance(rbd, labels, gate_ids, overrides, steady, sets["cuts"])
    except Exception:  # noqa: BLE001
        importance = {}
    if common_cause and common_cause.get("frequency_left_out"):
        _importance_gaps(common_cause, importance)

    # Cost of ownership (#99) and the failures/maintenance downtime split
    # (#100) — only for diagrams that price or maintain something.
    extras: dict[str, Any] = {}
    try:
        costs = rbd_costs.cost_summary(mixed, graph, labels, gate_ids, overrides, res,
                                       float(t_simulation), per_node, importance,
                                       state=node_states)
        if costs is not None:
            extras["costs"] = costs
        split = rbd_maintenance.downtime_split(graph, rbd, overrides, steady, res,
                                               float(t_simulation), state=node_states)
        if split is not None:
            extras["downtime"] = split
        # The Maintenance plan's results: planned vs unplanned (from the split
        # above) and what the scheduled replacements buy against running to failure.
        if split is not None:
            planned = rbd_maintenance.planned_unplanned(costs, split)
            if planned is not None:
                extras["planned_unplanned"] = planned
        effect = rbd_maintenance.plan_effect(graph, rbd, resolve_model, labels, overrides)
        if effect is not None:
            extras["plan_effect"] = effect
    except Exception:  # noqa: BLE001 - never lose the availability result
        import logging

        logging.getLogger(__name__).exception("Cost/maintenance summary failed")
    if res is not None:
        # Downtime risk and an availability contract (gap 4.6), set under Costs…: the spread of
        # the window's downtime from the run's own per-simulation up times, and the contract
        # priced per simulated period.
        try:
            from backend.services import rbd_downtime_risk

            terms = rbd_downtime_risk.parse(graph)
            rate = rbd_maintenance.diagram_costs(graph)["downtime_rate"]
            # Always with a simulation: the spread of a window's downtime is what "Run simulation"
            # promises (percentiles, MGR-J14); a threshold or a downtime price adds to it.
            risk = rbd_downtime_risk.downtime_risk(res, float(t_simulation), rate, terms["threshold"],
                                                   bool(antithetic))
            if risk is not None:
                extras["downtime_risk"] = risk
            if terms["contract"] is not None:
                contract = rbd_downtime_risk.contract_risk(mixed, terms["contract"], res, float(t_simulation),
                                                           bool(antithetic), sim_overrides, seed=seed)
                if contract is not None:
                    extras["contract"] = contract
        except AnalysisError as exc:
            extras["downtime_risk_error"] = str(exc)
        except Exception:  # noqa: BLE001 - never lose the availability result
            import logging

            logging.getLogger(__name__).exception("Downtime risk / contract failed")
    try:
        # How the long-run values were found, the repair crews and a safety
        # function's PFDavg / SIL (#156, #157).
        extras.update(rbd_policies.result_extras(rbd, graph, resolve_model, labels, gate_ids, overrides,
                                                 steady, res, float(t_simulation)))
    except Exception:  # noqa: BLE001
        import logging

        logging.getLogger(__name__).exception("Crew/safety summary failed")
    if node_states and res is not None:
        # As of now, with the simulation (#220, #221): the time to the next
        # system failure from the blocks' states, its causes and its mean.
        # A quick run (#147) has no ``n_simulations``: its histories are the
        # replications that fit its budget, and the next failure keeps to
        # that budget too, so a free run stays about as quick as it says.
        try:
            from backend.services import rbd_next_failure

            nf_options = {"max_n": int(n_simulations) if n_simulations else (n_sims if fixed_n else _AVAIL_SIMS)}
            if quick:
                nf_options["budget"] = min(float(time_budget_s), rbd_next_failure.NEXT_FAILURE_TIME_BUDGET)
            extras["next_failure"] = rbd_next_failure.next_failure(
                mixed, labels, overrides, node_states, float(t_simulation), **nf_options)
        except Exception:  # noqa: BLE001 - never lose the availability result
            import logging

            logging.getLogger(__name__).exception("Next-failure simulation failed")

    return {
        "kind": "repairable",
        "unit": (graph.get("unit") or "").strip(),
        "steady_state_availability": steady,
        "availability_basis": "exact" if steady is not None else "simulation",
        "unavailability": (1.0 - steady) if steady is not None and np.isfinite(steady) else None,
        "mean_up_time": figures["mean_up_time"],
        "mean_down_time": figures["mean_down_time"],
        "failure_frequency": figures["failure_frequency"],
        "figures_basis": figures_basis,
        "simulated": sim,
        "n_simulations": n_sims,
        "replications": n_sims,
        "t_simulation": float(t_simulation),
        "seed": seed,
        "quick": quick,
        **({"time_budget_s": float(time_budget_s), "batches": batches} if quick else {}),
        "horizon_shortened": horizon_shortened,
        "precision": precision,
        "per_node": per_node,
        "importance": importance,
        "criticality": criticality,
        "pinned": {
            "working": sorted(str(n) for n in working_nodes),
            "failed": sorted(str(n) for n in broken_nodes),
        },
        "curve": curve,
        **extras,
        **({"common_cause": common_cause} if common_cause is not None else {}),
        **({"covariate_schedule": sched} if (sched := covariate_schedule_summary(rbd)) is not None else {}),
        # Whether the figures above include a simulation (``simulate=False``:
        # the exact long-run figures only), and the state it started from.
        "has_simulation": res is not None,
        "current_state": state or None,
        **_start_summary(graph, state),
        "repyability_version": _repyability_version(),
        **({"unit_conversions": conversions} if conversions else {}),
        # A vote node that needs all of its inputs adds no redundancy; a unit now judged by its
        # condition says what readings it's judged on.
        **({"warnings": series} if (series := all_must_work_notes(graph)
                                    + joint_now_notes(graph, state, resolve_model)) else {}),
    }


def _f(v) -> Optional[float]:
    try:
        v = float(np.atleast_1d(v)[0]) if hasattr(v, "__len__") else float(v)
        return v if np.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def _frozen_spec(spec):
    """The plain distribution of an inline/saved spec by its parameters in
    order, or a mixture life's surpyval mixture (#318)."""
    from backend.services import rbd_mixture

    if rbd_mixture.is_mixture(spec):
        return rbd_mixture.build(spec, "the block")
    entry = DISTRIBUTIONS[spec["distribution_id"]]
    return entry["dist"].from_params([float(p["value"]) for p in spec.get("params") or []])


def _spec_mean(spec) -> Optional[float]:
    """Mean of an inline/saved life or repair spec (``distribution_id`` +
    ``params``), or None when it can't be built without more context."""
    try:
        mean = float(np.ravel(_frozen_spec(spec).mean())[0])
    except Exception:  # noqa: BLE001 - covariate models, odd specs: skip
        return None
    return mean if np.isfinite(mean) and mean > 0 else None


def _residual_mean(spec, t: float) -> Optional[float]:
    """Mean remaining time of an inline/saved life or repair spec that has
    already lasted ``t``: ∫ₜ^∞ R(u) du / R(t). None when it can't be built
    or integrated (the caller falls back to the plain mean)."""
    if not t or t <= 0:
        return _spec_mean(spec)
    try:
        from scipy.integrate import quad

        dist = _frozen_spec(spec)

        def sf(u):
            return float(np.asarray(dist.sf(u), dtype=float).reshape(-1)[0])

        r_t = sf(t)
        if not (np.isfinite(r_t) and r_t > 0):
            return None
        with ignore_warnings(), np.errstate(all="ignore"):
            area, _ = quad(sf, t, np.inf, limit=200)
        mean = area / r_t
    except Exception:  # noqa: BLE001 - covariate models, odd specs: skip
        return None
    return mean if np.isfinite(mean) and mean > 0 else None


def _settling_time(model: dict, repair: Optional[dict], now: Optional[dict] = None) -> Optional[float]:
    """How long a component's point availability takes to settle, roughly: a
    few failure-repair cycles for a wear-out (non-exponential) life, but only a
    few repair times for an exponential one — its availability relaxes at rate
    λ + μ, however rare the failures.

    ``now`` (a canonical current-state entry, #155) measures it from the
    block's state now: a running block of age ``a`` has its remaining life
    (the mean residual life at ``a``) left to run instead of a whole one; a
    block down for ``since`` has its remaining repair to finish first."""
    if model.get("kind") == "repairable":  # a fitted repairable model (#367): one replacement cycle
        from backend.services import rbd_repairable_blocks

        mttr = _spec_mean(repair) if isinstance(repair, dict) else None
        return rbd_repairable_blocks.settling_time({"model": model}, mttr)
    life = _spec_mean(model)
    if life is None:
        return None
    mttr = _spec_mean(repair) if isinstance(repair, dict) else None
    wait = 0.0
    if now and now.get("down") and isinstance(repair, dict):
        wait = _residual_mean(repair, float(now.get("since") or 0.0)) or (mttr or 0.0)
    if model.get("distribution_id") == "exponential":
        return (wait + mttr) if mttr is not None else None
    if now and now.get("age"):
        life = _residual_mean(model, float(now["age"])) or life
    return wait + life + (mttr or 0.0)


def _repairable_settling(data: dict) -> Optional[float]:
    """A block on a fitted repairable model (#367): one replacement cycle and a repair."""
    from backend.services import rbd_repairable_blocks

    repair = data.get("repair")
    return rbd_repairable_blocks.settling_time(data, _spec_mean(repair) if isinstance(repair, dict) else None)


def _availability_horizon(graph: dict, state: Optional[dict] = None) -> float:
    """A simulation length that reaches steady state: 10× the slowest settling
    time among the components that matter — those carrying ≥1% of the largest
    downtime weight (Birnbaum importance × unavailability). A reliable block
    off in a redundant corner, or an exponential block that rarely fails, no
    longer stretches the simulation for every other block. Fallback 1000.

    With a current state (As of now, #155) each block's settling time runs
    from its state now (:func:`_settling_time`), so the window is sized to
    the blocks' remaining life rather than the from-new range.
    """
    from backend.services.rbd_maintenance import horizon_floor

    # Maintenance cycles (#100): cover a few of the longest interval.
    floor = horizon_floor(graph)
    nodes = {n.get("id"): (n.get("data") or {}) for n in graph.get("nodes") or []}
    state = state or {}
    settle = {
        nid: t for nid, data in nodes.items()
        if isinstance(data.get("model"), dict)
        and (t := (_repairable_settling(data) if (data["model"].get("kind") == "repairable")
                   else _settling_time(data["model"], data.get("repair"), state.get(nid)))) is not None
    }
    if not settle:
        return max(1000.0, floor)
    keep = set(settle)
    try:
        # Graph only (no model resolver), so the exported script computes the
        # very same horizon; saved non-repairable models carry their parameters inline.
        rbd, _, _, working, broken = _build_repairable_rbd(graph)
        probs = rbd._probabilities_with_overrides(
            rbd.node_availability(), working, broken)
        birnbaum = rbd._birnbaum_importance(probs)
        weight = {
            nid: float(np.atleast_1d(birnbaum.get(nid, 0.0))[0]) * (1.0 - float(np.atleast_1d(probs[nid])[0]))
            for nid in settle if nid in probs
        }
        top = max(weight.values(), default=0.0)
        if top > 0:
            keep = {nid for nid, w in weight.items() if w >= 0.01 * top}
    except Exception:  # noqa: BLE001 - fall back to every component
        pass
    hi = max((settle[nid] for nid in keep), default=0.0)
    return max((hi * 10.0) if hi > 0 else 1000.0, floor)


def _repyability_version() -> Optional[str]:
    try:
        import repyability

        version = getattr(repyability, "__version__", None)
        if version:
            return version
    except Exception:
        pass
    try:
        from importlib.metadata import version

        return version("repyability")
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Exact availability over time (#154), from new or from the current state (#155)
# ---------------------------------------------------------------------------
# RePyability computes from each block's renewal equation, with no
# simulation, what the Monte-Carlo run estimates: the availability A(t) at
# each time (``point_availability``), its mean over a window
# (``mission_availability``), and the expected system failures, planned
# outages, downtime and cost over the window (``expected_events`` /
# ``expected_cost``). ``analysis_routes()`` says, without running anything,
# whether each is exact, numerical (deterministic, to ~1e-7), simulated or
# refused for a given diagram. These figures are free for every user; the
# simulation stays paid for what only it gives (distributions, P(no outage),
# criticality indices). Everything runs through :func:`exact_availability`,
# one call the compute service (#149) can take over.

EXACT_POINTS = 200        # evenly spaced points of the A(t) curve over the window
EXACT_EARLY_POINTS = 40   # plus log-spaced points near the start, for the early transient
# Cost grows with the blocks. Timed on RePyability 0.12 on this service's
# Cloud Run hardware (1 CPU, 2 GiB) over a 20,000 h horizon, series-parallel and
# meshed alike: 10 blocks ~2.2 s, 20 ~4.4 s, 30 ~6.0 s, 40 ~9 s, 60 ~13 s,
# 120 ~26 s for the curve + window figures. Up to EXACT_AUTO_MAX_BLOCKS they are
# computed with every Calculate; above it only on request, and above
# EXACT_MAX_BLOCKS not on this service at all.
EXACT_AUTO_MAX_BLOCKS = 30
EXACT_MAX_BLOCKS = 120
# Up to this many blocks a simulation's window mean (availability and cost)
# is RePyability's exact or numerical value, the simulated interval beside it;
# above it the simulated mean stands, so a large diagram's run isn't held up.
# "Download as Python" applies the same limit, so the script reports the same
# numbers. The window mean alone costs less than the curve: on the same
# Cloud Run benchmark 30 blocks ~2.9 s, 40 ~3.9 s, 60 ~5.7 s, 80 ~7.5 s, 120 ~11.6 s.
EXACT_WINDOW_MEAN_MAX_BLOCKS = 60

# The routes shown with the figures, in this order.
_EXACT_ROUTE_KEYS = (
    "mean_availability", "point_availability", "mission_availability",
    "expected_failures", "expected_events", "expected_cost", "first_failure_sf", "availability",
)
_OVER_TIME_OK = ("exact", "numerical")

#: Why a redundant diagram whose lives or repairs aren't exponential has no exact first failure in the
#: app: RePyability 0.21 can follow it as phases, which the app doesn't take yet (simulated as before).
PHASES_HELD = ("The exact time to the first stoppage is worked out for blocks in series, or for a redundant "
               "structure whose lives and repairs are all exponential. Here some lives or repairs in a redundant "
               "part aren't exponential, so only the simulation gives it.")


def count_blocks(graph: dict) -> int:
    """The blocks of a diagram — components and standby groups; voting gates,
    input and output aren't blocks: what the exact figures' cost scales with,
    and the count the rest of a result uses (#186)."""
    return sum(1 for n in (graph or {}).get("nodes") or []
               if n.get("type") not in ("input", "output", "knode"))


def exact_deferral(graph: dict, requested: bool) -> Optional[dict]:
    """None when the exact figures should be computed now; otherwise the
    ``exact`` block saying why not: ``on_request`` for a diagram above
    :data:`EXACT_AUTO_MAX_BLOCKS` blocks (unless ``requested``), and
    ``too_large`` above :data:`EXACT_MAX_BLOCKS`."""
    n = count_blocks(graph)
    if n > EXACT_MAX_BLOCKS:
        return {
            "status": "too_large", "n_blocks": n,
            "message": (
                f"This diagram has {n} blocks; the exact figures over time are computed here for up to "
                f"{EXACT_MAX_BLOCKS}. Download it as Python to compute them locally (the script makes the "
                "same calls), or run the simulation."),
        }
    if n > EXACT_AUTO_MAX_BLOCKS and not requested:
        return {
            "status": "on_request", "n_blocks": n,
            "message": (
                f"This diagram has {n} blocks, so the exact availability over time and the window figures "
                "take a while to compute (from several seconds to a minute or so): they're computed on "
                "request."),
        }
    return None


def _number(value, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AnalysisError(f"{what} must be a number (in the diagram's time unit); got {value!r}.")
    v = float(value)
    if not np.isfinite(v) or v < 0:
        raise AnalysisError(f"{what} must be finite and ≥ 0 (in the diagram's time unit); got {value!r}.")
    return v


def parse_current_state(graph: dict, raw) -> Optional[dict]:
    """Validate a current state (#155) and return it canonical — or None for
    none (every block new).

    ``raw`` maps block ids to ``{"down": true, "since": <time into its
    repair>}`` or ``{"age": <time since new or its last renewal>}``. A block
    at age 0 is new and left out, so equal states give equal cache keys.
    Raises :class:`AnalysisError` with a message for the user."""
    if raw is None or raw == {}:
        return None
    if not isinstance(raw, dict):
        raise AnalysisError(
            "current_state must be an object keyed by block id, each "
            '{"down": true, "since": <time into the repair>} or {"age": <time since new>}.')
    nodes = {n.get("id"): n for n in (graph or {}).get("nodes") or [] if isinstance(n, dict)}
    out: dict[str, dict] = {}
    for nid, spec in raw.items():
        node = nodes.get(nid)
        if node is None or node.get("type") != "component":
            raise AnalysisError(f"current_state names {nid!r}, which isn't a component block of this diagram.")
        data = node.get("data") or {}
        label = data.get("label") or nid
        if data.get("state") in ("working", "failed"):
            raise AnalysisError(f"{label} is pinned {data['state']}, so it takes no current state.")
        if not isinstance(spec, dict):
            raise AnalysisError(f'{label}: give {{"down": true, "since": …}} or {{"age": …}}; got {spec!r}.')
        unknown = sorted(set(spec) - {"down", "since", "age", "joint"})
        if unknown:
            raise AnalysisError(f"{label}: unknown current-state field(s) {', '.join(unknown)} "
                                "(use down + since, age, or joint).")
        if spec.get("joint") is not None:
            out[str(nid)] = {"joint": _joint_now_spec(spec, data, label)}
            continue
        down = spec.get("down", False)
        if not isinstance(down, bool):
            raise AnalysisError(f"{label}: down must be true or false; got {down!r}.")
        if down:
            if spec.get("age") not in (None, 0):
                raise AnalysisError(f"{label} is down, so it has no age: give since, the time into its repair.")
            since = spec.get("since")
            out[str(nid)] = {"down": True, "since": 0.0 if since is None else _number(since, f"{label}: since")}
        else:
            if spec.get("since") is not None:
                raise AnalysisError(f"{label}: since is the time into a repair — set down: true with it, "
                                    "or give age for a running block.")
            age = spec.get("age")
            age = 0.0 if age is None else _number(age, f"{label}: age")
            if age > 0:
                out[str(nid)] = {"age": age}
    return dict(sorted(out.items())) or None


#: Why a repairable block's unit in service now can't be a condition and life unit.
JOINT_NOW_REFUSED = (
    "{where}: the unit in service now can be judged by a condition and life model only on a component "
    "block with a life distribution of its own (the life of the units that replace it){why}.")


def _joint_now_spec(spec: dict, data: dict, label: str) -> dict:
    """A repairable block's unit in service now as one unit of a condition and life (joint) model:
    ``{"joint": {"kind": "joint", "modelId", "joint_unit", "unit"?}}``, checked and
    canonical. The block's own life model is the replacements' life."""
    joint = spec.get("joint")
    if spec.get("down") or spec.get("since") is not None or spec.get("age") not in (None, 0):
        raise AnalysisError(f"{label}: a unit judged by its condition takes its age from its readings: give "
                            "joint alone (no down, since or age).")
    model_id = joint.get("modelId") or joint.get("model_id") or joint.get("saved_model_id") if isinstance(joint, dict) else None
    if not model_id:
        raise AnalysisError(f"{label}: joint must name a condition and life model (modelId) and its unit "
                            "(joint_unit: a running unit's id, or age, markers and covariates).")
    model = data.get("model")
    why = None
    if not isinstance(model, dict) or not model:
        why = ": give the block one first"
    elif is_joint(model):
        why = ", not a condition and life model"
    elif model.get("kind") in ("repairable", "regression", "wear", "degrading"):
        why = ", not a fitted repairable, covariate or wear model"
    elif data.get("covariate_schedules") or data.get("standby") or data.get("repair_quality"):
        why = ", with no load schedule or imperfect repair"
    elif _runs_part_time(data):
        why = ", running all the time (not part of it)"
    if why:
        raise AnalysisError(JOINT_NOW_REFUSED.format(where=label, why=why))
    unit = joint.get("joint_unit")
    if not isinstance(unit, dict) or not unit:
        raise AnalysisError(f"{label}: pick the unit in service now: a running unit of the model, or enter its "
                            "age, readings and covariates.")
    if "readings" in unit and "markers" not in unit:  # the tools' word for them
        unit = {**{k: v for k, v in unit.items() if k != "readings"}, "markers": unit["readings"]}
    out = {"kind": "joint", "modelId": str(model_id), "joint_unit": unit}
    if joint.get("unit"):
        out["unit"] = joint["unit"]
    return out


def _joint_now_state(spec: dict, label: str, resolve_model):
    """The ``NodeState`` of a unit in service now judged by a condition and life model: its age from
    its readings, its life the model's prediction from them (RePyability's ``JointNode``, taken by a
    ``RepairableRBD`` for the unit now; the units that replace it have the block's own life)."""
    from repyability import JointNode, NodeState

    from backend import joint as joint_fit

    model = spec["joint"]
    where = f"{label} (its unit now)"
    if resolve_model is None:
        raise AnalysisError(f"{where} is judged by a condition and life model, which this calculation can't open.")
    entry = resolve_model(model["modelId"])
    if not entry:
        raise AnalysisError(f"{where}: saved condition and life model not found — re-fit it or pick another.")
    if entry.get("kind") != "joint":
        raise AnalysisError(f"{where}: the saved model isn't a condition and life (joint) model.")
    inp = joint_unit_inputs(model, entry, where)
    try:
        pred = joint_fit.predict(entry["model"], inp.get("covariates"), inp.get("markers"), inp.get("age"))
        return NodeState(age=float(inp.get("age") or 0.0), model=JointNode(pred))
    except (FitError, TypeError, ValueError) as exc:
        raise AnalysisError(f"{where}: {exc}") from None


def joint_now_notes(graph: dict, state: Optional[dict], resolve_model) -> list:
    """What each repairable block's condition-judged unit now is conditioned on (its readings, and
    whether they're out of date), as a non-repairable condition block says it."""
    out = []
    labels = {n.get("id"): (n.get("data") or {}).get("label") or n.get("id") for n in (graph or {}).get("nodes") or []}
    for nid, spec in (state or {}).items():
        if not isinstance(spec, dict) or "joint" not in spec or resolve_model is None:
            continue
        entry = resolve_model(spec["joint"]["modelId"]) or {}
        try:
            inp = joint_unit_inputs(spec["joint"], entry, labels.get(nid, nid))
        except AnalysisError:
            continue
        out.append(joint_reading_note(f"{labels.get(nid, nid)} (its unit now)", inp,
                                      spec["joint"].get("unit") or entry.get("unit")))
    return out


def _node_states(state: Optional[dict], labels: Optional[dict] = None, resolve_model=None) -> Optional[dict]:
    """A canonical current state as RePyability ``NodeState``s, by node id (a unit judged by a
    condition and life model resolves through ``resolve_model``)."""
    if not state:
        return None
    from repyability import NodeState

    out = {}
    for nid, spec in state.items():
        if "joint" in spec:
            out[nid] = _joint_now_state(spec, (labels or {}).get(nid, nid), resolve_model)
            continue
        try:
            if spec.get("down"):
                out[nid] = NodeState(alive=False, down_for=float(spec.get("since") or 0.0))
            else:
                out[nid] = NodeState(age=float(spec.get("age") or 0.0))
        except ValueError as exc:
            label = (labels or {}).get(nid, nid)
            raise AnalysisError(f"{label}: {exc}") from exc
    return out


def _with_labels(text: str, labels: dict) -> str:
    """RePyability's message with the node ids it quotes replaced by the
    blocks' labels (and its Python calls left out: :func:`plain_reason`)."""
    for nid, label in sorted(labels.items(), key=lambda kv: -len(str(kv[0]))):
        text = text.replace(repr(nid), f"“{label}”")
    return plain_reason(text)


def _priced(rbd) -> bool:
    """Whether anything in a repairable diagram is priced (a running cost or
    an acquisition cost): RePyability's cost analyses refuse one that isn't."""
    return bool(getattr(rbd, "has_costs", False) or getattr(rbd, "acquisition_cost", None))


def _routes_summary(routes: dict, labels: dict, priced: bool = True) -> dict:
    """The routes of the analyses behind the availability figures: how each
    is computed (exact / numerical / simulated / refused), why, and the
    blocks that decide it. A diagram with nothing priced has no cost figure,
    so no cost route: RePyability (0.14 on) refuses its cost analyses, where
    0.13 called them exact, and a refused route would read as a figure the
    exact analysis can't give (and ask for a simulation)."""
    out = {}
    for key in _EXACT_ROUTE_KEYS:
        r = routes.get(key)
        if r is None or (key == "expected_cost" and not priced):
            continue
        out[key] = {
            "route": r.route,
            "reason": _with_labels(route_reason(r), labels),
            "blocks": [labels.get(n, str(n)) for n in r.nodes],
        }
    return out


def _availability_routes(graph: dict, with_status: bool = False, resolve_subsystem=None):
    """For the Validate panel: how a repairable diagram's long-run figures,
    figures over time and simulation are computed (route + reason), or None
    when the diagram can't be built from the graph alone (a saved model
    that needs resolving, say). ``with_status``: ``(routes, common-cause
    status, refusal)`` (:func:`common_cause_status`); ``refusal`` is
    RePyability's refusal of a common-cause group whose members aren't
    identical, in the user's words, else None."""
    try:
        graph = rbd_repairable_expand.expand(graph, resolve_subsystem=resolve_subsystem)
        rbd, labels, *_ = _build_repairable_rbd(graph)
        summary = _routes_summary(rbd.analysis_routes(), labels, _priced(rbd))
    except AnalysisError as exc:
        refusal = client_message(exc) if _is_ccf_identity_refusal(exc) else None
        return (None, None, refusal) if with_status else None
    except Exception:  # noqa: BLE001 - only a label; Calculate reports problems
        return (None, None, None) if with_status else None
    routes = {
        "long_run": summary.get("mean_availability"),
        "over_time": summary.get("point_availability"),
        "window": summary.get("expected_events"),
        "simulation": summary.get("availability"),
    }
    return (routes, common_cause_status(rbd), None) if with_status else routes


def _is_ccf_identity_refusal(exc: Exception) -> bool:
    """Whether ``exc`` is RePyability refusing a common-cause group because
    its members aren't identical (the same life and repair models, compared
    exactly), raised when the diagram is built."""
    cause = getattr(exc, "__cause__", None)
    return isinstance(cause, ValueError) and str(cause).startswith(_CCF_IDENTITY_REFUSALS)


#: How RePyability's refusals of a group whose members differ begin.
_CCF_IDENTITY_REFUSALS = ("The members of a CCF group",)


def common_cause_left_out(groups: int, reason: Optional[str], safety: bool = False) -> str:
    """Why a repairable diagram's figures leave its common-cause groups out
    (#226): RePyability's reason, and what that means for the figures."""
    them = f"{groups} common-cause group{'s' if groups != 1 else ''}"
    why = (reason or "").strip()
    # "Common-cause group [“A”, “B”]: its chain needs …" — the group once.
    named = re.match(r"^Common-cause group \[(.*?)\]:\s*(.*)$", why, re.S)
    if named:
        them += f" ({named.group(1)})"
        why = named.group(2)
    if why and not why.endswith("."):
        why += "."
    why = why[:1].upper() + why[1:] if named else why
    return (f"The availability figures leave out the diagram's {them}. {why} They're optimistic by the groups' "
            "contribution" + ("; the safety function's PFDavg still takes them in where RePyability's long-run "
                              "chain covers them." if safety else "."))


#: Why a diagram with pinned blocks has no exact chance of no stoppage.
NO_STOPPAGE_PINNED = ("Blocks pinned working or failed aren't covered by the exact chance of no stoppage; "
                      "the simulation gives it.")


#: RePyability's pointer to its own simulate option, which the app's simulation stands for.
_SIMULATE_TAIL = re.compile(r"\s*Estimate it with method='simulate'.*$", re.S)


def _stoppage_reason(text: Optional[str], labels: dict) -> Optional[str]:
    """RePyability's reason for the chance of no stoppage, in the app's words, ending in a full stop."""
    if not text:
        return text
    text = _with_labels(_SIMULATE_TAIL.sub("", text), labels).strip()
    # RePyability says "The exact values do not cover …" of the first failure only; on the result it sat
    # beside exact figures (the downtime split, from maintenance_effect, is exact), so it names its figure
    # (ANA-RBD-31).
    text = re.sub(r"^The exact values do not cover\b", "The exact chance of no stoppage doesn't cover", text)
    return text if text.endswith(".") else text + "."


def no_stoppage(rbd, window: float, labels: dict, node_states: Optional[dict] = None,
                working_nodes=None, broken_nodes=None, times=None) -> dict:
    """The chance the system runs through the window with no system failure (no stoppage), with
    no simulation, from RePyability's ``first_failure_sf``, from new or from the blocks' states now.

    Repairs count: in a redundant structure a block can fail and be repaired while its partner keeps
    the system up. RePyability works it out where the model allows: a series structure (every block
    alone stops the system, so no repair comes before the first stoppage: the product of each block's
    survival from its age, any life distributions), or exponential lives and repairs (the blocks'
    Markov chain, the states the system is down in made absorbing). A block already down in a series
    makes it 0. Everything else (wear-out lives in a redundant structure, standby groups, planned
    work, common-cause groups) is refused with RePyability's reason, and only the simulation gives it.

    ``times`` (optional): also the chance at each of those times (``at``)."""
    base: dict[str, Any] = {"window": float(window), "from": "now" if node_states else "new"}
    if working_nodes or broken_nodes:
        return {**base, "status": "simulation_only", "value": None, "method": None, "reason": NO_STOPPAGE_PINNED}
    route = rbd.analysis_routes().get("first_failure_sf")
    reason = _stoppage_reason(route_reason(route), labels) if route is not None else None
    if route is not None and route.route in _OVER_TIME_OK and repy_compat.first_failure_by_phases(rbd):
        return {**base, "status": "simulation_only", "value": None, "method": None, "reason": PHASES_HELD}
    if route is None or route.route not in _OVER_TIME_OK:
        return {**base, "status": "simulation_only", "value": None, "method": None,
                "reason": reason or "RePyability has no exact route for it."}
    state_kw = {"state": node_states} if node_states else {}
    try:
        with ignore_warnings(RuntimeWarning), np.errstate(all="ignore"):
            value = float(np.asarray(rbd.first_failure_sf(float(window), **state_kw), dtype=float).reshape(-1)[0])
            at = None
            if times is not None and len(times):
                ts = np.asarray([max(0.0, float(t)) for t in times], dtype=float)
                at = [_f(min(1.0, max(0.0, v)))
                      for v in np.asarray(rbd.first_failure_sf(ts, **state_kw), dtype=float).reshape(-1)]
    except NotImplementedError as exc:
        return {**base, "status": "simulation_only", "value": None, "method": None,
                "reason": _stoppage_reason(client_message(exc), labels)}
    out = {**base, "status": "ok", "value": _f(min(1.0, max(0.0, value))), "method": route.route,
           "reason": reason}
    if at is not None:
        out["at"] = at
    return out


def _start_mixed(rbd, graph: dict, state: Optional[dict], labels: dict, resolve_model=None):
    """``rbd`` with its blocks' start chances (a block's chance of starting on demand,
    :mod:`.rbd_start_chance`): its window figures and simulation mixed over the start states, or
    ``rbd`` itself when no block has a start chance that counts."""
    from backend.services import rbd_start_chance

    try:
        mix = rbd_start_chance.mixture(graph, state, lambda s: _node_states(s, labels, resolve_model))
    except rbd_start_chance.StartChanceError as exc:
        raise AnalysisError(str(exc)) from exc
    return rbd if mix is None else rbd_start_chance.StartChanceMix(rbd, mix)


def _start_summary(graph: dict, state: Optional[dict]) -> dict:
    """``{"start_chance": ...}`` for a result whose diagram has blocks with a start chance, else {}."""
    from backend.services import rbd_start_chance

    try:
        found = rbd_start_chance.summary(graph, state)
    except rbd_start_chance.StartChanceError:
        return {}
    return {"start_chance": found} if found else {}


def _exact_grid(horizon: float) -> np.ndarray:
    """The A(t) curve's times: evenly spaced over the window, plus log-spaced
    points near the start, where the curve moves fastest (a block down now
    recovers within a repair time)."""
    even = np.linspace(0.0, horizon, EXACT_POINTS)
    early = np.geomspace(horizon * 1e-4, horizon * 0.05, EXACT_EARLY_POINTS)
    return np.unique(np.concatenate([even, early]))


def availability_at_times(graph: dict, times, resolve_model=None, state: Optional[dict] = None) -> dict:
    """Availability read at the times asked about, exact (no simulation): for each ``t`` the point
    availability A(t) (the chance it's up at that moment), the mean availability over 0 to ``t``
    (the mission availability), and the expected system failures and downtime by ``t``. All from
    RePyability (``point_availability``, ``mission_availability``, ``expected_events``) for the
    diagram as the exact figures build it. ``status`` is ``simulation_only`` when RePyability has
    no exact or numerical route for one of them, and nothing is computed then."""
    graph = rbd_repairable_expand.expand(graph, resolve_model)  # sub-system and n-identical blocks
    graph, _ = model_units.convert_graph(graph)
    rbd, labels, _gates, working_nodes, broken_nodes = _build_repairable_rbd(graph, resolve_model, state=state)
    overrides = {"working_nodes": working_nodes, "broken_nodes": broken_nodes}
    node_states = _node_states(state, labels, resolve_model)
    state_kw = {"state": node_states} if node_states else {}
    summary = _routes_summary(rbd.analysis_routes(), labels, _priced(rbd))
    ccf_status = common_cause_status(rbd)
    rbd = _start_mixed(rbd, graph, state, labels, resolve_model)  # blocks that may not start at the window's start
    ts = [float(t) for t in times]
    base: dict[str, Any] = {"from": "now" if node_states else "new", "unit": (graph.get("unit") or "").strip(),
                            "times": ts, **_start_summary(graph, state)}
    for key in ("point_availability", "mission_availability", "expected_events"):
        route = summary.get(key) or {}
        if route.get("route") not in _OVER_TIME_OK:
            return {**base, "status": "simulation_only", "rows": [],
                    "message": ("The exact availability at a time isn't available for this diagram, so only the "
                                f"simulation gives it. {route.get('reason') or ''}").strip()}
    rows = []
    plain = getattr(rbd, "rbd", rbd)
    try:
        stoppage = no_stoppage(rbd, max(ts) if ts else 0.0, labels, node_states, working_nodes, broken_nodes,
                               times=ts)
    except (ValueError, TypeError):
        stoppage = None
    try:
        with ignore_warnings(RuntimeWarning), np.errstate(all="ignore"):
            for t in ts:
                if t <= 0:
                    rows.append({"t": t, "availability": 1.0 if not node_states and rbd is plain else None,
                                 "no_stoppage": (stoppage or {}).get("at", [None] * len(ts))[len(rows)],
                                 "mission_availability": None, "expected_failures": 0.0, "downtime": 0.0})
                    continue
                point = float(np.asarray(rbd.point_availability(np.array([t]), **overrides, **state_kw),
                                         dtype=float)[0])
                events = rbd.expected_events(t, **overrides, **state_kw)
                rows.append({
                    "t": t,
                    "no_stoppage": (stoppage or {}).get("at", [None] * len(ts))[len(rows)],
                    "availability": _f(point),
                    "mission_availability": _f(rbd.mission_availability(t, **overrides, **state_kw)),
                    "expected_failures": _f(events.system_failures),
                    "downtime": _f(events.system_downtime),
                })
    except NotImplementedError as exc:
        return {**base, "status": "simulation_only", "rows": [], "message": _with_labels(client_message(exc), labels)}
    if ccf_status is not None:
        base["common_cause_included"] = ccf_status["included"]
    if graph.get("safety_function"):
        # A safety function reads its PFD at each time (one less A(t), worked
        # out in its own right so a small one keeps its digits) and the
        # highest PFD, just before a proof test (FSE-J01).
        base.update(_safety_pfd_at(rbd, graph, ts, rows, overrides, state_kw))
    return {**base, "status": "ok", "rows": rows, "method": "exact",
            "methods": {**{k: (summary.get(k) or {}).get("route")
                           for k in ("point_availability", "mission_availability", "expected_events")},
                        "no_stoppage": (stoppage or {}).get("method")},
            **({"no_stoppage_reason": stoppage.get("reason")}
               if stoppage and stoppage.get("status") != "ok" else {})}


#: Proof tests looked at for the peak PFD: beyond this many, the latest are left out.
_PEAK_TESTS = 2000


def _test_times(graph: dict, until: float) -> list[float]:
    """Every proof test's time in ``(0, until]``: a block tested every ``I``
    with offset ``o`` is tested at ``o, o + I, ...`` (at ``I, 2I, ...`` for no
    offset), as RePyability schedules it."""
    times: set[float] = set()
    for n in graph.get("nodes") or []:
        if n.get("type") != "component":
            continue
        spec = (n.get("data") or {}).get("inspection") or {}
        try:
            interval = float(spec.get("interval"))
            offset = float(spec.get("offset") or 0.0)
        except (TypeError, ValueError):
            continue
        if not (np.isfinite(interval) and interval > 0):
            continue
        t = offset if offset > 0 else interval
        while t <= until * (1 + 1e-12) and len(times) < _PEAK_TESTS:
            times.add(t)
            t += interval
    return sorted(times)


def _safety_pfd_at(rbd, graph: dict, ts: list, rows: list, overrides: dict, state_kw: dict) -> dict:
    """``pfd`` on each row (PFD(t), the chance the safety function is down at
    ``t``) and ``peak_pfd``: the highest PFD(t) from 0 to the latest time
    asked about (at least the longest test interval), reached just before a
    proof test. PFD(t) climbs between tests and drops at each, so its peak
    is at one of the instants just before a test. A time at a test reads
    just after it, as A(t) does."""
    out: dict[str, Any] = {}

    def down(x):
        if hasattr(rbd, "point_unavailability"):
            return np.asarray(rbd.point_unavailability(x, **overrides, **state_kw), dtype=float)
        return 1.0 - np.asarray(rbd.point_availability(x, **overrides, **state_kw), dtype=float)

    try:
        with ignore_warnings(RuntimeWarning), np.errstate(all="ignore"):
            asked = [r for r in rows if r.get("t") and r["t"] > 0]
            if asked:
                pfd = down(np.array([r["t"] for r in asked]))
                for r, v in zip(asked, pfd):
                    r["pfd"] = _f(v)
            for r in rows:
                if r.get("t") is not None and r["t"] <= 0:
                    r["pfd"] = None if r.get("availability") is None else _f(1.0 - r["availability"])
            longest = 0.0
            for n in graph.get("nodes") or []:
                try:
                    longest = max(longest, float(((n.get("data") or {}).get("inspection") or {}).get("interval")))
                except (TypeError, ValueError):
                    pass
            until = max([*ts, longest, 0.0])
            tests = _test_times(graph, until)
            if tests:
                before = np.array([t * (1 - 1e-9) for t in tests])
                values = down(before)
                i = int(np.nanargmax(values))
                out["peak_pfd"] = {"value": _f(values[i]), "t": float(tests[i]), "until": float(until)}
    except (NotImplementedError, ValueError) as exc:
        out["peak_pfd_reason"] = client_message(exc)
    return out


def exact_availability(graph: dict, resolve_model=None, horizon: Optional[float] = None,
                       state: Optional[dict] = None) -> dict:
    """The exact availability over time and the window's figures for a
    repairable diagram, with no simulation: the ``exact`` block of an
    availability result.

    ``horizon`` is the window (default: the simulation's default horizon,
    long enough to settle); ``state`` a canonical current state
    (:func:`parse_current_state`), the window then running from now. When
    ``analysis_routes()`` says the figures over time aren't exact or
    numerical for this diagram (e.g. limited repair crews for wear-out lives), the block
    says so (``status: "simulation_only"``) and nothing is computed.

    This is the one function the compute service (#149) will run: it takes
    the graph and returns plain JSON."""
    started = time.perf_counter()
    graph = rbd_repairable_expand.expand(graph, resolve_model)  # sub-system and n-identical blocks
    graph, _ = model_units.convert_graph(graph)  # blocks fitted in another unit of the same kind
    rbd, labels, gate_ids, working_nodes, broken_nodes = _build_repairable_rbd(graph, resolve_model, state=state)
    overrides = {"working_nodes": working_nodes, "broken_nodes": broken_nodes}
    node_states = _node_states(state, labels, resolve_model)
    ccf_status = common_cause_status(rbd)
    rbd = _start_mixed(rbd, graph, state, labels, resolve_model)  # blocks that may not start at the window's start
    chosen, _ = chosen_horizon(horizon, graph)
    window = chosen if chosen is not None else float(_availability_horizon(graph, state))
    routes = rbd.analysis_routes()
    summary = _routes_summary(routes, labels, _priced(rbd))
    base: dict[str, Any] = {
        "from": "now" if node_states else "new",
        "current_state": state or None,
        "window": window,
        "unit": (graph.get("unit") or "").strip(),
        "n_blocks": count_blocks(graph),
        "routes": summary,
        **_start_summary(graph, state),
    }
    if ccf_status is not None:
        # Whether these figures take the diagram's common-cause groups (#226).
        base["common_cause_included"] = ccf_status["included"]

    def simulation_only(reason: str) -> dict:
        # The chance of no stoppage can be exact where the availability over time isn't.
        try:
            stoppage = no_stoppage(rbd, window, labels, node_states, working_nodes, broken_nodes)
        except (ValueError, TypeError):
            stoppage = None
        return {
            **base, "status": "simulation_only",
            **({"no_stoppage": stoppage} if stoppage else {}),
            "message": ("The exact availability over time isn't available for this diagram, so only the "
                        f"simulation gives it. {reason}"),
            "compute_seconds": time.perf_counter() - started,
        }

    for key in ("point_availability", "expected_events"):
        route = summary.get(key) or {}
        if route.get("route") not in _OVER_TIME_OK:
            return simulation_only(route.get("reason") or "RePyability has no exact route for it.")

    grid = _exact_grid(window)
    state_kw = {"state": node_states} if node_states else {}
    cost = None
    cost_note = None
    try:
        with ignore_warnings(RuntimeWarning), np.errstate(all="ignore"):
            curve = np.asarray(rbd.point_availability(grid, **overrides, **state_kw), dtype=float)
            # A safety function's PFD(t) from the library's unavailability (#322).
            pfd = (rbd_unavailability.over_time(rbd, grid, window, overrides, state_kw)
                   if graph.get("safety_function") else None)
            events = rbd.expected_events(window, **overrides, **state_kw)
            stoppage = no_stoppage(rbd, window, labels, node_states, working_nodes, broken_nodes)
            if rbd.has_costs:
                if (summary.get("expected_cost") or {}).get("route") in _OVER_TIME_OK:
                    cost = rbd.expected_cost(window, **overrides, **state_kw)
                else:
                    cost_note = (summary.get("expected_cost") or {}).get("reason")
    except NotImplementedError as exc:
        return simulation_only(_with_labels(client_message(exc), labels))
    except (ValueError, TypeError) as exc:
        # A current state the blocks can't be in (a repair longer than it can
        # last, say): the user's input, not a bug.
        if node_states:
            raise AnalysisError(f"That current state can't be used: {_with_labels(str(exc), labels)}") from exc
        raise

    downtime = _f(events.system_downtime)
    failures = _f(events.system_failures)
    planned = _f(events.system_planned_outages)
    mission = None if downtime is None else max(0.0, min(1.0, 1.0 - downtime / window))
    finite = np.where(np.isfinite(curve), curve, np.nan)
    i_min = int(np.nanargmin(finite)) if np.isfinite(finite).any() else None

    node_down = {n: _f(v) for n, v in (events.node_downtime or {}).items() if n not in gate_ids}
    total_down = sum(v for v in node_down.values() if v) or 0.0
    per_node = sorted(
        (
            {
                "id": str(n), "label": labels.get(n, str(n)),
                "failures": _f((events.node_failures or {}).get(n)),
                "downtime": d,
                "share": (d / total_down) if (d is not None and total_down > 0) else 0.0,
            }
            for n, d in node_down.items()
        ),
        key=lambda r: (-(r["downtime"] or 0.0), r["label"]),
    )

    cost_out = None
    if cost is not None:
        cost_out = {
            "mean": _f(cost.mean),
            "by_category": {k: _f(v) for k, v in (cost.by_category or {}).items()},
            "acquisition_cost": _f(cost.acquisition_cost),
        }

    def method(key: str) -> Optional[str]:
        return (summary.get(key) or {}).get("route")

    return {
        **base,
        "status": "ok",
        "message": None,
        "curve": {"t": _clean(grid), "availability": _clean(curve),
                  **({"unavailability": pfd["unavailability"]} if pfd else {})},
        **({"mission_unavailability": pfd["mission_unavailability"]} if pfd else {}),
        # A safety function's highest PFD(t), just before a proof test (FSE-J01).
        **(_safety_pfd_at(rbd, graph, [], [], overrides, state_kw) if pfd else {}),
        "availability_start": _f(curve[0]),
        "availability_end": _f(curve[-1]),
        "availability_min": None if i_min is None else _f(curve[i_min]),
        "availability_min_at": None if i_min is None else float(grid[i_min]),
        "mission_availability": mission,
        "expected_failures": failures,
        "planned_outages": planned,
        "expected_outages": None if failures is None else failures + (planned or 0.0),
        "downtime": downtime,
        # The chance of no system failure over the window (#936): exact or numerical, or why not.
        "no_stoppage": stoppage,
        "cost": cost_out,
        "cost_note": cost_note,
        "per_node": per_node,
        "method": {
            "steady_state": method("mean_availability"),
            "curve": method("point_availability"),
            "mission_availability": method("mission_availability"),
            "expected_failures": method("expected_failures"),
            "expected_outages": method("expected_events"),
            "downtime": method("expected_events"),
            "no_stoppage": stoppage.get("method"),
            "cost": method("expected_cost") if cost_out is not None else None,
        },
        "compute_seconds": time.perf_counter() - started,
    }
