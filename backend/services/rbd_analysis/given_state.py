"""A non-repairable diagram as of now, and its design life."""

from __future__ import annotations

from typing import Optional

import numpy as np

from backend.services import rbd_repeats, rbd_wear
from repyability.utils.wrappers import conditional_survival

from backend.services.rbd_analysis.common import AnalysisError
from backend.services.rbd_analysis.reasons import _with_labels
from backend.services.rbd_analysis.block_models import is_joint
from backend.services.rbd_analysis.time_grid import _conditional_sf
from backend.services.rbd_analysis.current_state import _number
from backend.optional import left_out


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
    measured from now."""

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
        self.sf(0.0)

    def sf(self, x, **_):
        scalar = np.ndim(x) == 0
        try:
            out = np.asarray(self.rbd.sf_given_state(
                np.atleast_1d(np.asarray(x, dtype=float)), self.states,
                working_nodes=self.working or None, broken_nodes=self.broken or None), dtype=float)
        except NotImplementedError as exc:  # common-cause groups
            raise AnalysisError(
                "As of now takes a diagram with common-cause groups only where the blocks of each group are all "
                "working at one age: a shared cause isn't known for blocks of different ages.") from exc
        except (TypeError, ValueError) as exc:
            raise AnalysisError(_with_labels(str(exc), self.labels)) from exc
        return float(out.reshape(-1)[0]) if scalar else out

    def cs(self, x, X):
        return conditional_survival(self, x, X)

    def remaining_life(self, target: float) -> float:
        """The time from now at which the reliability falls to ``target``. Raises ValueError if it never does."""
        return float(self.rbd.remaining_life(target, self.states, working_nodes=self.working or None,
                                             broken_nodes=self.broken or None))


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
            left_out("rbd_analysis.given_state._mean_residual_life")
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
        left_out("rbd_analysis.given_state._design_life")
        return {**out, "message": "The design life couldn't be found for this diagram."}
    if r0 < target:
        where = "now" if now else ("at that age" if s > 0 else "from new")
        out["message"] = f"System reliability is already below {_pct(target)} {where} ({_pct(r0)})."
        return out
    try:
        with np.errstate(all="ignore"):
            if system is not rbd:
                t = system.remaining_life(target)
            elif s > 0:  # R(s + t) / R(s) = target
                survived = float(np.ravel(_conditional_sf(rbd, np.array([float(s)]), 0.0, **overrides))[0])
                t = max(rbd.time_to_reliability(target * survived, **overrides) - s, 0.0)
            else:
                t = rbd.time_to_reliability(target, **overrides)
    except ValueError:
        out["message"] = f"System reliability never falls to {_pct(target)}."
        return out
    out["time"] = float(t) if np.isfinite(t) else None
    return out
