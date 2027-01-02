"""Reading a fitted model's cumulative intensity, for the calculators built on it.

Holds the check that a calculation has a minimal-repair model with a closed-form intensity, the
refusal for a model whose failure rate only falls, and the small helpers that read the
cumulative intensity and its growth exponent.
"""

from __future__ import annotations

import numpy as np

from backend.fitting import FitError
from backend.optional import left_out
from backend.stats.recurrent.live import live_family
from backend.stats.recurrent.models import MODELS, SOFTWARE_GROWTH

MINIMAL_REPAIR_ONLY = ("{what} needs a minimal-repair model (Crow-AMSAA, Duane, HPP or Cox-Lewis): {why}")
_FAMILY_WHY = {
    "renewal": "this imperfect-repair model has no closed-form failure intensity.",
    "regression": "this model's failure rate depends on each system's covariates.",
}

# ---------------------------------------------------------------------------
# Optimal overhaul interval (Barlow–Hunter minimal repair + overhaul)
# ---------------------------------------------------------------------------
_OVERHAUL_GRID_POINTS = 200


def _as_cif_model(model_or_params):
    """A model exposing ``cif(t)`` from either a live surpyval recurrence model
    or a ``{"model_id", "params"}`` spec (params as floats or ``{name, value}``)."""
    fam = live_family(model_or_params)
    if fam != "nhpp" and not isinstance(model_or_params, dict):
        raise FitError(MINIMAL_REPAIR_ONLY.format(what="This", why=_FAMILY_WHY[fam]))
    if hasattr(model_or_params, "cif"):
        return model_or_params
    if isinstance(model_or_params, dict):
        model_id = model_or_params.get("model_id") or "crow_amsaa"
        if model_id not in MODELS:
            raise FitError(f"Unknown model '{model_id}'.")
        values = [float(p["value"]) if isinstance(p, dict) else float(p) for p in model_or_params.get("params") or []]
        fitter = MODELS[model_id]["fitter"]
        if not hasattr(fitter, "from_params"):
            raise FitError(f"“{MODELS[model_id]['name']}” can't be built from parameters.")
        try:
            return fitter.from_params(values)
        except Exception as exc:  # noqa: BLE001 - surface SurPyval's message
            raise FitError(str(exc)) from exc
    raise FitError("Model must be a fitted recurrence model or a parameter spec.")


FALLING_ONLY = ("{name}'s failure rate doesn't rise with age (it falls as faults are found and fixed), so an "
                "overhaul never pays: there's nothing to time. Overhauls need a model whose rate rises, such as "
                "Crow-AMSAA with β above 1.")


def refuse_falling(model) -> None:
    """A software growth or fault-count model can't be overhauled (their rate falls, or
    rises only briefly at the start of testing); said in words rather than an empty optimum."""
    from backend import recurrent_forecast as rf

    kind = rf.nhpp_id(model)
    name = getattr(getattr(model, "dist", None), "name", None)
    if kind in SOFTWARE_GROWTH or name in ("Jelinski-Moranda", "Littlewood-Verrall"):
        raise FitError(FALLING_ONLY.format(name=MODELS[kind]["name"] if kind in MODELS else name))


def _positive(value, label: str) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise FitError(f"{label} must be a number.")
    if not np.isfinite(v) or v <= 0:
        raise FitError(f"{label} must be a positive number.")
    return v


def _cif_at(model, t: float) -> float:
    return float(np.asarray(model.cif(np.array([float(t)])), dtype=float).ravel()[0])


def _is_log_linear(model) -> bool:
    """A Cox-Lewis (log-linear intensity) model."""
    return getattr(getattr(model, "dist", None), "name", None) == "Cox-Lewis"


def _growth_exponent(model) -> float:
    """Local log–log slope of the cumulative intensity, d ln Λ / d ln t, taken
    where Λ ≈ 1. For the power-law models Reliafy fits (Crow-AMSAA, Duane, HPP)
    this is the constant shape β (1 for HPP) whatever the parameterisation."""
    t_ref = 1.0
    inv = getattr(model, "inv_cif", None)
    if callable(inv):
        try:
            with np.errstate(all="ignore"):
                tr = float(np.asarray(inv(np.array([1.0])), dtype=float).ravel()[0])
            if np.isfinite(tr) and tr > 0:
                t_ref = tr
        except Exception:  # noqa: BLE001 - fall back to t = 1
            left_out("recurrent._growth_exponent")
            pass
    with np.errstate(all="ignore"):
        a, b = _cif_at(model, t_ref), _cif_at(model, 2.0 * t_ref)
    if not (np.isfinite(a) and np.isfinite(b) and a > 0 and b > 0):
        return float("nan"), t_ref
    return float(np.log(b / a) / np.log(2.0)), t_ref
