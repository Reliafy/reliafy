"""Time units of a diagram's blocks: running-time units, and blocks whose unit can't be
converted to the diagram's.
"""

from __future__ import annotations

import re
from typing import Optional

from backend.services import model_units
from backend.units import normalize_unit, singular_unit, unit_in_text

from backend.services.rbd_analysis.common import AnalysisError
from backend.optional import left_out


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
            left_out("rbd_analysis.unit_checks._subsystem_unconverted")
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
