"""Accelerated-life model definitions: the life-stress relationships and life distributions on offer,
and how each distribution's parameters relate to the characteristic life."""

from __future__ import annotations

import numpy as np
from surpyval.univariate.regression import accelerated_life as _al

from backend.fitting import DISTRIBUTIONS


_LM = _al.LIFE_MODELS


# Life-stress relationships offered, keyed by the id used in the API/URL.
# ``model`` is the SurPyval non-repairable model; ``n_stress`` is how many stress columns
# it consumes; ``log_y`` hints the life-vs-stress plot should use a log life
# axis (multiplicative acceleration). Ordered single-stress first, then dual.
#
# SurPyval ships each single-stress relationship twice, once inverted — the pairs
# ``Exponential``/``InverseExponential`` and ``Power``/``InversePower`` describe
# the *same* family of curves, reparameterised, and fit to identical likelihoods.
# Only one of each is offered: two dropdown entries that silently do the same
# thing is worse than one. We keep the parameterisation whose coefficients read
# the right way round — ``Exponential`` so Arrhenius' ``a`` is Ea/k (positive,
# life rising as temperature falls) and ``InversePower`` so ``n`` is the usual
# positive exponent — because the inverted forms drive one coefficient to
# extreme magnitudes (a ~ 1e18) for the same fit.
LIFE_MODELS = {
    "arrhenius": {
        "name": "Arrhenius",
        "model": _LM["Exponential"],
        "n_stress": 1,
        "log_y": True,
        "desc": "Thermal acceleration — life = b·exp(a / stress). Use absolute "
                "temperature (K). The classic model for chemical/thermal ageing.",
    },
    "eyring": {
        "name": "Eyring",
        "model": _LM["Eyring"],
        "n_stress": 1,
        "log_y": True,
        "desc": "Thermal model derived from reaction-rate theory — a physically "
                "grounded alternative to Arrhenius.",
    },
    "inverse_power": {
        "name": "Inverse power law",
        "model": _LM["InversePower"],
        "n_stress": 1,
        "log_y": True,
        "desc": "Life = 1/(a·stress^n). The standard model for voltage, load or "
                "pressure acceleration.",
    },
    "linear": {
        "name": "Linear",
        "model": _LM["Linear"],
        "n_stress": 1,
        "log_y": False,
        "desc": "Life = a + b·stress. A simple straight-line relationship.",
    },
    "dual_exponential": {
        "name": "Dual exponential (temp–humidity)",
        "model": _LM["DualExponential"],
        "n_stress": 2,
        "log_y": True,
        "desc": "Two stresses combined exponentially — e.g. temperature and "
                "humidity (the Peck-style model).",
    },
    "power_exponential": {
        "name": "Temperature–nonthermal",
        "model": _LM["PowerExponential"],
        "n_stress": 2,
        "log_y": True,
        "desc": "Temperature (exponential) with a second non-thermal stress "
                "(power) — e.g. temperature and voltage.",
    },
    "dual_power": {
        "name": "Dual power",
        "model": _LM["DualPower"],
        "n_stress": 2,
        "log_y": True,
        "desc": "Two stresses combined by a power law.",
    },
}


LIFE_MODEL_CHOICES = list(LIFE_MODELS)


# ALT reuses the plain continuous distributions as its life-distribution.
ALT_DISTRIBUTIONS = ("weibull", "lognormal", "normal", "exponential", "gamma")


# Which of each distribution's parameters SurPyval's AcceleratedLife sets
# from the life-stress relationship, and how it relates to the
# characteristic life phi(stress) the app shows: the Weibull's alpha and the
# normal's mu are phi itself; the lognormal's mu is log(phi); the
# exponential's failure rate and the gamma's rate beta are 1/phi. The other
# parameters are the shape, one for every stress. (test_alt_life_parameter
# checks this against SurPyval's own model at a stress.)
_LIFE_PARAM = {
    "weibull": ("alpha", None),
    "normal": ("mu", None),
    "lognormal": ("mu", "log"),
    "exponential": ("failure_rate", "reciprocal"),
    "gamma": ("beta", "reciprocal"),
}


def life_index(distribution_id: str) -> int:
    """The index (in the distribution's parameters) of the one the life-stress
    relationship sets."""
    names = list(DISTRIBUTIONS[distribution_id]["dist"].parameter_names)
    return names.index(_LIFE_PARAM[distribution_id][0])


def shape_indices(distribution_id: str) -> list:
    """The distribution's other parameters: its shape (none for the exponential)."""
    k = len(DISTRIBUTIONS[distribution_id]["dist"].parameter_names)
    return [i for i in range(k) if i != life_index(distribution_id)]


def life_to_param(distribution_id: str, life):
    """The life parameter's value for characteristic life ``life``."""
    form = _LIFE_PARAM[distribution_id][1]
    life = np.asarray(life, dtype=float)
    with np.errstate(all="ignore"):
        return np.log(life) if form == "log" else 1.0 / life if form == "reciprocal" else life


def param_to_life(distribution_id: str, value):
    """The characteristic life a value of the life parameter stands for."""
    form = _LIFE_PARAM[distribution_id][1]
    value = np.asarray(value, dtype=float)
    with np.errstate(all="ignore"):
        return np.exp(value) if form == "log" else 1.0 / value if form == "reciprocal" else value


def dist_params_at(distribution_id: str, model, life: float) -> list:
    """The plain distribution's parameters at a stress whose characteristic
    life is ``life``: the fitted shape, the life parameter from ``life``."""
    k = len(DISTRIBUTIONS[distribution_id]["dist"].parameter_names)
    params = [float(v) for v in np.asarray(model.params, dtype=float)[:k]]
    params[life_index(distribution_id)] = float(life_to_param(distribution_id, life))
    return params


def _characteristic_life(model, Z: np.ndarray) -> np.ndarray:
    """The distribution's characteristic life (substituted scale) at stresses
    ``Z`` (an n×k array) — i.e. ``phi(Z)``, flattened to 1-D."""
    with np.errstate(all="ignore"):
        return np.asarray(model.phi(np.atleast_2d(Z)), dtype=float).ravel()


def dist_of(distribution_id: str):
    return DISTRIBUTIONS[distribution_id]["dist"]


def _dist_name(dist) -> str:
    for entry in DISTRIBUTIONS.values():
        if entry["dist"] is dist:
            return entry["name"]
    return getattr(dist, "name", "")
