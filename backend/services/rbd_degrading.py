"""Degrading blocks: a part that passes through stages, each with its own capacity, before it fails.

A pump runs at full output until it wears, then at half output until it fails. A block's model
holds it as::

    {"kind": "degrading",
     "stages": [{"capacity": 100, "model": {"distribution_id": "weibull", "params": [...]}},
                {"capacity": 50,  "model": {"source": "saved", "modelId": "...", ...}}]}

Each stage's ``model`` is any life model a block takes (typed parameters or a saved fit), for the
time the part spends in that stage. It reaches RePyability (v0.20) as ``DegradingNode([(capacity,
model), ...])``: its reliability is the chance its last stage hasn't ended (the stages' times add
up, as a cold standby's do), worked out exactly, so it goes wherever a block's life goes — a
non-repairable diagram's block, or a repairable diagram's component, repaired back to its first
stage. Its capacity is the stage it is in, which the production availability uses ("RePyability
computes; Reliafy records"), unless a capacity is given on the block, which isn't allowed: the
stages say it.
"""

from __future__ import annotations

import math
from typing import Callable

KIND = "degrading"
#: The most stages a block takes.
MAX_STAGES = 6


class DegradingError(ValueError):
    """A degrading block's settings can't be read (plain words, for the user)."""


def is_degrading(model) -> bool:
    return isinstance(model, dict) and model.get("kind") == KIND


def stages(model: dict, where: str) -> list[dict]:
    """The stages, checked: 1 to :data:`MAX_STAGES` of ``{capacity, model}``, each capacity a
    positive number and each with a life model."""
    raw = model.get("stages")
    if not isinstance(raw, list) or not raw:
        raise DegradingError(f"{where}: a degrading block needs its stages, each a capacity and a life.")
    if len(raw) > MAX_STAGES:
        raise DegradingError(f"{where}: a degrading block takes at most {MAX_STAGES} stages.")
    out = []
    for i, stage in enumerate(raw, start=1):
        if not isinstance(stage, dict):
            raise DegradingError(f"{where}: stage {i} needs a capacity and a life model.")
        cap = stage.get("capacity")
        try:
            value = float(cap)
        except (TypeError, ValueError):
            value = float("nan")
        if isinstance(cap, bool) or not math.isfinite(value) or value <= 0:
            raise DegradingError(f"{where}: stage {i}'s capacity must be a positive number "
                                 "(its output in that stage, e.g. 100 for full and 50 for half).")
        if not isinstance(stage.get("model"), dict) or not stage["model"]:
            raise DegradingError(f"{where}: stage {i} needs a life model (how long the part stays in it).")
        out.append({"capacity": value, "model": stage["model"]})
    return out


def normalise(model: dict, where: str, normalise_life: Callable[[dict, str], dict]) -> dict:
    """The persisted shape: each stage's capacity checked and its life model normalised by
    ``normalise_life`` (the graph's own model normaliser), stages in order."""
    out = {"kind": KIND, "stages": [
        {"capacity": s["capacity"], "model": normalise_life(s["model"], f"{where} stage {i}")}
        for i, s in enumerate(stages(model, where), start=1)]}
    for key in ("name",):
        if model.get(key):
            out[key] = str(model[key])[:80]
    return out


def build(model: dict, where: str, build_life: Callable[[dict, str], object]):
    """RePyability's ``DegradingNode`` of the block, each stage's life built by ``build_life``."""
    from repyability import DegradingNode

    parts = [(s["capacity"], build_life(s["model"], f"{where} stage {i}"))
             for i, s in enumerate(stages(model, where), start=1)]
    try:
        return DegradingNode(parts)
    except ValueError as exc:
        raise DegradingError(f"{where}: {exc}") from None


def capacities(model: dict) -> list[float]:
    """The stages' capacities, in order (empty when they can't be read)."""
    try:
        return [s["capacity"] for s in stages(model, "")]
    except DegradingError:
        return []


def words(model: dict, describe_life: Callable[[dict], str]) -> str:
    """"degrading: capacity 100 for Weibull …, then 50 for Exponential …"."""
    try:
        parts = stages(model, "")
    except DegradingError:
        return "degrading (stages not set)"
    return "degrading: " + ", then ".join(
        f"capacity {s['capacity']:g} for {describe_life(s['model'])}" for s in parts)
