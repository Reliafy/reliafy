"""The app's defaults a script repeats: the time axis's end and the seeded run behind it."""

from __future__ import annotations

from typing import Optional

import numpy as np

from backend.optional import noted
from backend.services import rbd_analysis
from backend.services.rbd.export.models import _effective_spec, bayes_fit, bayes_recipe


# ---------------------------------------------------------------------------
# App defaults (time axis, simulation horizon)
# ---------------------------------------------------------------------------
def _default_t_max(graph: dict, resolve_model, resolve_subsystem,
                   visited: frozenset = frozenset(), unit=None) -> Optional[float]:
    """The app's default time-axis end: the largest per-block time scale
    (``rbd_analysis._model_hi``), each block in the top diagram's ``unit``
    (a model fitted in another unit of its kind converted, as the app does).
    A nested sub-system contributes the largest scale of its own blocks (the
    app estimates it by simulation)."""
    from backend.services import model_units

    unit = graph.get("unit") if unit is None else unit
    his = []
    for node in graph.get("nodes") or []:
        ntype = node.get("type")
        if ntype in ("input", "output", "knode", None):
            continue
        data = node.get("data") or {}
        if ntype == "subsystem":
            sub_id = (data.get("rbd") or {}).get("id")
            if not sub_id or sub_id in visited or resolve_subsystem is None:
                continue
            try:
                sub = resolve_subsystem(sub_id)
            except Exception:  # noqa: BLE001
                noted("services.rbd.export.defaults._default_t_max")
                sub = None
            if sub:
                hi = _default_t_max(sub, resolve_model, resolve_subsystem,
                                    visited | {sub_id}, unit)
                if hi:
                    his.append(hi)
            continue
        data = dict(data)
        fits = {}  # a saved Bayesian update: its refitted fit, so the scale is its predictive's
        for key in ("model", "standbyModel"):
            recipe = bayes_recipe(data.get(key), resolve_model)
            if recipe is not None:
                model_id = data[key].get("modelId") or data[key].get("model_id")
                try:
                    fits[model_id] = {"model": bayes_fit(recipe)}
                except Exception:  # noqa: BLE001 - the block's own parameters below
                    noted("services.rbd.export.defaults._default_t_max")
                    pass
            if data.get(key):
                data[key] = model_units.convert_model(_effective_spec(data[key], resolve_model), unit)[0]
        from backend.services import rbd_standby

        try:
            # A standby block set to be simulated: its scale from the simulation (as the app's).
            with rbd_standby.simulation("run"), rbd_analysis.in_unit(unit):
                model, _ = rbd_analysis._node_reliability(
                    {**node, "data": data}, None, set(), fits.get if fits else None, None
                )
            hi = rbd_analysis._model_hi(model)
        except Exception:  # noqa: BLE001 - the script raises for this block
            noted("services.rbd.export.defaults._default_t_max")
            continue
        if hi:
            his.append(float(hi))
    return max(his) if his else None


def _seeded(fn, *args):
    """Run ``fn`` under a fixed NumPy seed (the app's series/parallel time
    scale is a small Monte-Carlo mean), restoring the caller's RNG state."""
    state = np.random.get_state()
    np.random.seed(20240925)
    try:
        return fn(*args)
    finally:
        np.random.set_state(state)
