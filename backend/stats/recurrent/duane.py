"""A fitted model's covariance, and Duane's intervals on SurPyval 0.26 and earlier.

Duane is the Crow-AMSAA power law with other parameters, so where SurPyval's own Duane intervals
are wrong they come from a Crow-AMSAA twin fitted to the same data.
"""

from __future__ import annotations

import numpy as np
from surpyval.recurrent import CrowAMSAA

from backend.optional import left_out
from backend.stats.recurrent.models import CI_LEVEL
from backend.warn_capture import ignore_warnings

# ---- Duane intervals on SurPyval 0.26 and earlier ---------------------------
#
# WORKAROUND, remove when the app adopts the next SurPyval release. SurPyval
# 0.26's Duane fit takes its numerical Hessian with a step far larger than
# its rate constant b (about 5e-6 in hours), so its standard errors come out
# about 5x too small: on a 12-truck fleet its 90% interval on the growth
# shape read 1.51-1.59 where the likelihood gives 1.34-1.79. Duane is the
# same power-law process as Crow-AMSAA (Duane's alpha is Crow-AMSAA's beta,
# and b = scale^-beta), with the same likelihood, so the Crow-AMSAA fit to
# the same data gives Duane's covariance exactly. SurPyval's dev branch
# fixes the step; the gate below turns this off for any later release.
_DUANE_FIXED_IN = (0, 27)


def duane_needs_twin() -> bool:
    """Whether the installed SurPyval still has the Duane Hessian fault."""
    from importlib.metadata import version

    try:
        parts = tuple(int(p) for p in version("surpyval").split(".")[:2])
    except Exception:  # noqa: BLE001 - an unreadable version: keep the workaround
        left_out("recurrent.duane_needs_twin")
        return True
    return parts < _DUANE_FIXED_IN


def _attach_crow_twin(para, inputs: dict, attr: str = "_reliafy_crow_twin") -> None:
    """Keep the Crow-AMSAA fit to the same data on a Duane fit, for its
    intervals (see above), or (``attr`` "_reliafy_crow_bounds") for its rate
    and MTBF bounds only. Nothing is attached if that fit fails."""
    try:
        with ignore_warnings(), np.errstate(all="ignore"):
            twin = CrowAMSAA.fit(**inputs)
        if np.all(np.isfinite(np.asarray(twin.params, dtype=float))):
            setattr(para, attr, twin)
    except Exception:  # noqa: BLE001 - keep SurPyval's own intervals
        left_out("recurrent._attach_crow_twin")
        pass


def crow_twin(model):
    """The Crow-AMSAA twin of a Duane fit on SurPyval 0.26, else None."""
    return getattr(model, "_reliafy_crow_twin", None)


def crow_bounds_twin(model):
    """The Crow-AMSAA fit to a Duane fit's data, for the rate and MTBF bounds at
    the end of observation (ANA-RCE-04): Duane is the same power law and
    likelihood, so it takes Crow's exact bounds where they apply, as Crow-AMSAA
    does. The 0.26 twin serves too; None for a model with neither."""
    return crow_twin(model) or getattr(model, "_reliafy_crow_bounds", None)


def duane_cov_from_twin(twin) -> np.ndarray:
    """Duane's ``[alpha, b]`` covariance from the Crow-AMSAA twin's
    ``[scale, beta]`` one, by the delta method: alpha = beta and
    b = scale^-beta."""
    scale, beta = (float(v) for v in np.asarray(twin.params, dtype=float))
    b = scale ** (-beta)
    J = np.array([[0.0, 1.0], [-beta * b / scale, -b * np.log(scale)]])
    return J @ np.asarray(twin.covariance(), dtype=float) @ J.T


def model_covariance(model) -> np.ndarray | None:
    """A fit's parameter covariance (in ``parameter_names`` order), with the
    Duane workaround; None when the model has none (built from parameters,
    restored without its data)."""
    twin = crow_twin(model)
    try:
        with ignore_warnings(), np.errstate(all="ignore"):
            cov = duane_cov_from_twin(twin) if twin is not None else np.asarray(model.covariance(), dtype=float)
    except Exception:  # noqa: BLE001 - no likelihood
        left_out("recurrent.model_covariance")
        return None
    return cov if cov.ndim == 2 and cov.size else None


def _duane_intervals(twin) -> dict:
    """Duane's 90% intervals from its Crow-AMSAA twin: alpha is the twin's
    beta; b's interval is Wald on the log scale from the mapped covariance."""
    from backend.levels import Z

    out = {}
    lo, hi = (float(v) for v in np.asarray(twin.param_cb("beta", alpha_ci=1 - CI_LEVEL), dtype=float))
    out["alpha"] = [lo, hi]
    scale, beta = (float(v) for v in np.asarray(twin.params, dtype=float))
    b = scale ** (-beta)
    var = float(duane_cov_from_twin(twin)[1, 1])
    if b > 0 and np.isfinite(var) and var >= 0:
        se_log = np.sqrt(var) / b
        out["b"] = [float(b * np.exp(-Z * se_log)), float(b * np.exp(Z * se_log))]
    return out
