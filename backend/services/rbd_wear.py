"""Wear-process blocks: a part that fails when its measured wear reaches a limit.

A liner worn to 12 mm, a brake lining, a filter's pressure drop: its life is the time its wear,
which builds up in random steps, takes to reach the limit. A block's model holds it as::

    {"kind": "wear",
     "process": "gamma",                 # wear only grows: increments Gamma(alpha·dt, beta)
     "alpha": 1.2, "beta": 4.0,          # shape per unit of time, rate per unit of wear
     # or "process": "wiener", "mu": 0.3, "sigma": 0.2   (drift and spread per unit of time)
     "threshold": 12.0, "y0": 0.0,       # the limit, and the wear of a new part
     "unit": "Months", "level_unit": "mm"}

It reaches RePyability as SurPyval's ``GammaProcessModel`` / ``WienerProcessModel`` (a block's life
there, as any other). A measured wear level today (``{"level": 9.6}`` in a block's current state)
makes its life from now the first passage from that level: the same process started at the level
(its increments are stationary, so its age doesn't matter once the level is known).
"""

from __future__ import annotations

import math
from typing import Optional

KIND = "wear"
PROCESSES = ("gamma", "wiener")
_PARAMS = {"gamma": ("alpha", "beta"), "wiener": ("mu", "sigma")}
LEVEL_NOTE = "{label}: from its measured wear of {level:g}{u} (limit {limit:g}{u}), not its age."


class WearError(ValueError):
    """A wear block's settings can't be read (plain words, for the user)."""


def is_wear(model) -> bool:
    return isinstance(model, dict) and model.get("kind") == KIND


# A block linked to a saved wear-process model (the Degradation page's gamma or Wiener fit) holds
# its id with this prefix; every read of the diagram and every analysis puts the model's current
# fit in (rbd_live_models.current_wear).
LINK_PREFIX = "degradation:"


def linked_id(model: dict) -> str | None:
    """``degradation:<id>`` for a block linked to a saved wear-process model, else None. Takes the
    builder's ``source: saved`` + ``modelId`` or an agent's ``saved_model_id``."""
    if not isinstance(model, dict):
        return None
    ref = model.get("modelId") if model.get("source") == "saved" else None
    ref = ref or model.get("saved_model_id")
    if not isinstance(ref, str) or not ref.strip():
        return None
    ref = ref.strip()
    return ref if ref.startswith(LINK_PREFIX) else f"{LINK_PREFIX}{ref}"


def from_saved(results: dict) -> dict | None:
    """The block settings a saved wear-process model's results give (its ``wear_block``)."""
    block = (results or {}).get("wear_block")
    return dict(block) if isinstance(block, dict) and block.get("kind") == KIND else None


def _num(model: dict, key: str, what: str, where: str) -> float:
    raw = model.get(key)
    try:
        v = float(raw)
    except (TypeError, ValueError):
        v = float("nan")
    if isinstance(raw, bool) or not math.isfinite(v):
        raise WearError(f"{where}: give its {what}.")
    return v


def spec(model: dict, where: str = "The block") -> dict:
    """The process's settings, checked: ``{process, a, b, threshold, y0}`` with (a, b) its two
    parameters. Raises :class:`WearError`."""
    process = str(model.get("process") or "gamma").lower()
    if process not in PROCESSES:
        raise WearError(f"{where}: a wear process is gamma (wear only grows) or wiener (it can dip).")
    names = _PARAMS[process]
    words = {"alpha": "shape per unit of time (alpha)", "beta": "rate per unit of wear (beta)",
             "mu": "drift per unit of time (mu)", "sigma": "spread (sigma)"}
    a, b = (_num(model, n, words[n], where) for n in names)
    if b <= 0 or (process == "gamma" and a <= 0):
        raise WearError(f"{where}: its {words[names[0]]} and {words[names[1]]} must be above 0.")
    threshold = _num(model, "threshold", "wear limit (where it fails)", where)
    y0 = float(model.get("y0") or 0.0)
    if not threshold > y0:
        raise WearError(f"{where}: its wear limit must be above a new part's wear ({y0:g}).")
    return {"process": process, "a": a, "b": b, "threshold": threshold, "y0": y0}


def build(model: dict, where: str, level: Optional[float] = None, scale: float = 1.0):
    """The block's life: SurPyval's process (a gamma or Wiener wear process to the limit), started
    at ``level`` when one was measured. ``scale``: diagram units in one of the model's (a model in
    months on a diagram in hours: about 730.5), so its rates are per diagram unit."""
    from surpyval.degradation import GammaProcessModel, WienerProcessModel

    s = spec(model, where)
    start = s["y0"] if level is None else float(level)
    if s["process"] == "gamma":
        return GammaProcessModel(alpha=s["a"] / scale, beta=s["b"], threshold=s["threshold"], y0=start)
    return WienerProcessModel(mu=s["a"] / scale, sigma=s["b"] / math.sqrt(scale), threshold=s["threshold"], y0=start)


def check_level(model: dict, level, where: str) -> float:
    """A measured wear level for the block now: a number below its limit (at or above it, the part
    has failed: say so instead), and for a gamma process, at least a new part's wear."""
    try:
        v = float(level)
    except (TypeError, ValueError):
        v = float("nan")
    if isinstance(level, bool) or not math.isfinite(v):
        raise WearError(f"{where}: its measured wear must be a number.")
    s = spec(model, where)
    if v >= s["threshold"]:
        raise WearError(f"{where}: a wear of {v:g} is at or past its limit of {s['threshold']:g}: mark it failed "
                        "instead.")
    if s["process"] == "gamma" and v < s["y0"]:
        raise WearError(f"{where}: its wear only grows, so it can't be below a new part's {s['y0']:g}.")
    return v


def level_note(label: str, model: dict, level: float) -> str:
    u = f" {model['level_unit']}" if model.get("level_unit") else ""
    return LEVEL_NOTE.format(label=label, level=level, limit=float(model.get("threshold")), u=u)


def mean_rate(model: dict) -> Optional[float]:
    """Mean wear per unit of time (alpha / beta for gamma, mu for Wiener)."""
    try:
        s = spec(model)
    except WearError:
        return None
    return s["a"] / s["b"] if s["process"] == "gamma" else s["a"]


def words(model: dict) -> str:
    rate = mean_rate(model)
    u = f" {model['level_unit']}" if model.get("level_unit") else ""
    per = f" per {str(model.get('unit') or 'unit of time').lower().rstrip('s')}"
    limit = model.get("threshold")
    head = "Gamma wear" if str(model.get("process") or "gamma") == "gamma" else "Wiener wear"
    return f"{head}, {rate:g}{u}{per} on average, fails at {float(limit):g}{u}" if rate is not None else head
