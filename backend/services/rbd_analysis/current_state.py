"""The state of a repairable diagram's blocks now: what the caller gave, the unit in
service judged on its readings, and the summary of a mixed start.
"""

from __future__ import annotations

from typing import Optional

import numpy as np

from backend.fitting import FitError

from backend.services.rbd_analysis.common import AnalysisError
from backend.services.rbd_analysis.block_models import is_joint, joint_reading_note, joint_unit_inputs
from backend.services.rbd_analysis.unit_checks import _runs_part_time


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
