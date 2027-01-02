"""A mission flown on one plain life model: whether a diagram is that simple, its starting
state, and the lower bound on its reliability.
"""

from __future__ import annotations

from typing import Optional
from backend.optional import noted
from backend.services.rbd.missions.shape import LEGACY_ID, MissionError, mission_of
from backend.services.rbd.missions.setup import SETUP_KEY, START_KEY, parse_start, setup_of

#: The one-sided level of a plain mission's bound (a chance of success: its lower bound).
SIMPLE_BOUND_LEVEL = 0.90
_COVARIATE_KINDS = frozenset({"regression", "bound", "alt_stress", "joint", "two_clock", "phase_rates"})


def start_of(graph: dict) -> Optional[dict]:
    """A plain mission's starting age (:func:`parse_start`). One with no starting age stored whose
    setup says "As today" starts at its item's age now (FLT-J08: such a mission, built from a tree of one
    part, was saved "As today" and flown from new)."""
    try:
        got = parse_start((graph or {}).get(START_KEY))
    except MissionError:
        return None
    if got is None and (graph or {}).get(SETUP_KEY) and mission_of(graph) and simple_block(graph) is not None \
            and (setup_of(graph) or {}).get("from") == "today":
        return {"now": True}
    return got


def simple_block(graph: dict) -> Optional[dict]:
    """The one block of a mission flown on a plain life model (no covariates, no phases that could
    change it): its node, or None for any other diagram."""
    nodes = [n for n in (graph or {}).get("nodes") or [] if isinstance(n, dict)]
    blocks = [n for n in nodes if n.get("type") not in ("input", "output")]
    if len(blocks) != 1 or blocks[0].get("type") != "component":
        return None
    data = blocks[0].get("data") or {}
    model = data.get("model") or {}
    if data.get("rbd") or data.get("covariate_schedules") or data.get("repeat_of") or not model:
        return None
    if model.get("placeholder") or model.get("kind") in _COVARIATE_KINDS or model.get("covariates"):
        return None
    if not (model.get("distribution_id") or model.get("modelId") or model.get("saved_model_id")):
        return None
    return blocks[0]


def is_simple(graph: dict, mission: Optional[dict] = None) -> bool:
    """A mission's own RBD of one plain life block (its phases, if any, can't change it)."""
    if not mission_of(graph) or simple_block(graph) is None:
        return False
    return mission is None or mission.get("id") == LEGACY_ID


def start_state(graph: dict, age_now: Optional[dict] = None) -> tuple[Optional[dict], Optional[dict]]:
    """(current_state, start) a plain mission flies from: its block at the stored starting age (or,
    for "now", ``age_now``: :func:`rbd_tree_plan.block_age`'s answer). ``start`` says what was
    used: {basis: "new" | "age" | "now", age, note?}. (None, None) for any other mission."""
    node = simple_block(graph) if mission_of(graph) else None
    if node is None:
        return None, None
    start = start_of(graph)
    if start is None:
        return None, {"basis": "new", "age": 0.0}
    if start.get("age") is not None:
        return {node["id"]: {"age": start["age"]}}, {"basis": "age", "age": start["age"]}
    if age_now and age_now.get("age") is not None:
        age = max(float(age_now["age"]), 0.0)
        info = {"basis": "now", "age": age, "note": age_now.get("note")}
        return ({node["id"]: {"age": age}} if age > 0 else None), info
    why = (age_now or {}).get("reason") or "its age now couldn't be read here"
    return None, {"basis": "new", "age": 0.0, "wanted": "now", "note": f"From new: {why}."}


def _live(db, owner_id, model: dict):
    """The fitted SurPyval model behind a block's saved model, or None (typed in, or gone)."""
    mid = model.get("modelId") or model.get("saved_model_id")
    if not mid:
        return None
    from backend.services import models as models_service

    doc = models_service.get_model(db, mid, owner_id)
    if doc is None or models_service.is_params_only(doc):
        return None  # typed in: no fit, so nothing to bound
    try:
        entry = models_service.get_live_model(db, mid, owner_id)
    except Exception:  # noqa: BLE001 - no fit to bound (said in the note)
        noted("services.rbd.missions.simple._live")
        return None
    return (entry or {}).get("model")


def conditional_lower(live, age: float, length: float, level: float = SIMPLE_BOUND_LEVEL) -> Optional[float]:
    """The one-sided lower bound at ``level`` on R(age + length) / R(age) for a fitted parametric
    model: the Wald bound on the log of the cumulative hazard the mission adds, log(H(age + length)
    − H(age)), by the delta method on the fit's covariance. From new it is SurPyval's own lower
    bound on the survival (the same bound, on log H). None where the model has no covariance."""
    import numpy as np
    from scipy.stats import norm

    if age <= 0:
        try:
            got = np.ravel(live.cb(np.array([float(length)]), on="sf", alpha_ci=1.0 - level, bound="lower"))
            return float(got[0]) if np.isfinite(got[0]) else None
        except Exception:  # noqa: BLE001 - fall through to the delta method
            noted("services.rbd.missions.simple.conditional_lower")
            pass
    params = getattr(live, "params", None)
    cov = getattr(live, "hess_inv", None)
    dist = getattr(live, "dist", None)
    if params is None or cov is None or dist is None:
        return None
    if getattr(live, "offset", False) or getattr(live, "lfp", False) or getattr(live, "zi", False):
        return None  # a shifted, limited-failure or zero-inflated fit: its own parameters aren't all in params
    p = np.asarray(params, dtype=float)
    cov = np.asarray(cov, dtype=float)
    if cov.shape != (p.size, p.size) or not np.all(np.isfinite(cov)):
        return None

    def g(q):
        with np.errstate(all="ignore"):
            return float(np.log(np.log(dist.sf(age, *q)) - np.log(dist.sf(age + length, *q))))

    g0 = g(p)
    if not np.isfinite(g0):
        return None
    jac = np.zeros(p.size)
    for i in range(p.size):
        h = 1e-6 * max(abs(p[i]), 1.0)
        d = np.zeros(p.size)
        d[i] = h
        jac[i] = (g(p + d) - g(p - d)) / (2 * h)
    var = float(jac @ cov @ jac)
    if not np.isfinite(var) or var < 0:
        return None
    return float(np.exp(-np.exp(g0 + norm.ppf(level) * np.sqrt(var))))


def simple_bound(db, owner_id, graph: dict, length: float, age: float) -> dict:
    """A plain mission's 90% one-sided lower bound on its chance of completing: {lower_bound:
    {lower, confidence, side}} or {bound_note} saying why there's none."""
    node = simple_block(graph)
    model = ((node or {}).get("data") or {}).get("model") or {}
    level = SIMPLE_BOUND_LEVEL
    pct = f"{round(level * 100)}%"
    live = _live(db, owner_id, model)
    lower = conditional_lower(live, age, length, level) if live is not None and length > 0 else None
    if lower is None:
        why = ("its parameters were typed in, so there's no fitted uncertainty to bound"
               if live is None else "this kind of model has no covariance to bound it with")
        return {"bound_note": f"No bound: {why}."}
    return {"lower_bound": {"lower": lower, "confidence": level, "side": "lower"},
            "bound_note": (f"The bound is {pct} one-sided: at least this chance of completing, at {pct} "
                           "confidence (the fitted model's uncertainty, by the delta method on its "
                           "cumulative hazard).")}
