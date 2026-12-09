"""What every part of the RBD analysis shares: the analysis's error, the diagram's unit and
survived-to age while a diagram is built, a block already known as of now, and small helpers.
"""

from __future__ import annotations

import contextvars
from typing import Optional

import numpy as np

from repyability.rbd.helper_classes import PerfectReliability
from repyability.utils.wrappers import conditional_survival
from backend.optional import left_out


def _package():
    """This package, as its callers hold it (``rbd_analysis``). Tests and callers set limits on it
    (``rbd_analysis._AVAIL_SIMS = 20``); code that reads one of those asks for it here at the moment of
    the call, as it did when the analysis was one module. The names read this way: ``_AVAIL_SIMS``,
    ``_AVAIL_BATCH``, ``_AVAIL_TIME_BUDGET``, ``_AVAIL_MIN_SIMS``, ``_AVAIL_REL_TOLERANCE``, ``_clock``,
    ``_MAX_ENUMERATED_SETS``, ``EXACT_AUTO_MAX_BLOCKS``, ``EXACT_MAX_BLOCKS``,
    ``EXACT_WINDOW_MEAN_MAX_BLOCKS``."""
    from backend.services import rbd_analysis

    return rbd_analysis


# Number of points on the reliability time grid.
_GRID_POINTS = 200
# Monte-Carlo samples used for the (simulation-based) MTTF.
_MTTF_SAMPLES = 5000


#: The time unit of the diagram being built (``_build_rbd``): a one-shot block demanded at a rate
#: per day reads it on the diagram's clock.
_DIAGRAM_UNIT: contextvars.ContextVar = contextvars.ContextVar("rbd_diagram_unit", default=None)

#: The whole system's survived-to age (the Calculator's "Age now", ``conditional_age``) of the
#: analysis being built, or 0. A block already known as of now (a condition-based unit judged on its
#: readings, a wear block from its measured wear) is then built to start at that age (:class:`AsOfNow`).
_SURVIVED_TO: contextvars.ContextVar = contextvars.ContextVar("rbd_survived_to", default=0.0)

AS_OF_NOW_NOTE = ("{label} is already as of now ({why}), so the system's age of {age:g} isn't applied to it "
                  "again: it is taken as working now and runs on from its own state.")


class AsOfNow:
    """A block already known as of now, in a diagram asked about at a survived-to age ``s``.

    "Age now" conditions the whole system on having survived to ``s`` (``R(s + t) / R(s)``). A
    condition-based block's life is already from now (its readings say how its unit stands), and a
    wear block given a measured level is already from that level, so ageing them by ``s`` as well
    would condition them twice. Here such a block is working at ``s`` and its own life starts there:
    ``sf(x) = 1`` up to ``s`` and ``model.sf(x - s)`` after, so the system's ``R(s + t) / R(s)`` is
    exactly the chance the system survives ``t`` more given it works now, with this block's future
    from its own state. The block's own curve over ``t`` is then its life from now, unchanged.
    """

    def __init__(self, model, s: float, note: str):
        self.model = model
        self.s = float(s)
        self.now_note = note
        self.reading_note = getattr(model, "reading_note", None)

    def _shift(self, x):
        x = np.asarray(x, dtype=float)
        return x, np.maximum(x - self.s, 0.0)

    def sf(self, x):
        x, u = self._shift(x)
        return np.where(x <= self.s, 1.0, np.asarray(self.model.sf(u), dtype=float))

    def ff(self, x):
        return 1.0 - self.sf(x)

    def df(self, x):
        x, u = self._shift(x)
        return np.where(x <= self.s, 0.0, np.asarray(self.model.df(u), dtype=float))

    def hf(self, x):
        x, u = self._shift(x)
        return np.where(x <= self.s, 0.0, np.asarray(self.model.hf(u), dtype=float))

    def Hf(self, x):
        return -np.log(np.clip(self.sf(x), 1e-300, 1.0))

    def cs(self, x, X):
        return conditional_survival(self, x, X)

    def qf(self, p):
        return self.s + np.asarray(self.model.qf(p), dtype=float)

    def random(self, size):
        return self.s + np.asarray(self.model.random(size), dtype=float)

    def mean(self):
        return self.s + float(self.model.mean())

    @property
    def age(self):
        return getattr(self.model, "age", None)


def unwrap_now(model):
    """The block's own model under an :class:`AsOfNow` (the model itself otherwise)."""
    return model.model if isinstance(model, AsOfNow) else model


def _as_of_now(node, where: str, why: str):
    """``node`` started at the system's survived-to age when one is being asked about (else as it is)."""
    s = _SURVIVED_TO.get() or 0.0
    if s <= 0 or node is PerfectReliability:
        return node
    return AsOfNow(node, s, AS_OF_NOW_NOTE.format(label=where, why=why, age=s))


class in_unit:
    """``with in_unit(graph.get("unit")):`` blocks built inside read that diagram's time unit (a
    one-shot block demanded per day, on a diagram in hours)."""

    def __init__(self, unit):
        self.unit = unit

    def __enter__(self):
        self.token = _DIAGRAM_UNIT.set(self.unit)
        return self

    def __exit__(self, *exc):
        _DIAGRAM_UNIT.reset(self.token)
        return False


class AnalysisError(ValueError):
    """Raised when a graph can't be turned into an analysable RBD."""


def _clean(arr) -> list:
    """Coerce an array to a JSON-safe list (inf/nan -> null)."""
    out = []
    for v in np.atleast_1d(np.asarray(arr, dtype=float)):
        out.append(float(v) if np.isfinite(v) else None)
    return out


def _f(v) -> Optional[float]:
    try:
        v = float(np.atleast_1d(v)[0]) if hasattr(v, "__len__") else float(v)
        return v if np.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def _repyability_version() -> Optional[str]:
    try:
        import repyability

        version = getattr(repyability, "__version__", None)
        if version:
            return version
    except Exception:
        left_out("rbd_analysis.common._repyability_version")
        pass
    try:
        from importlib.metadata import version

        return version("repyability")
    except Exception:
        left_out("rbd_analysis.common._repyability_version#2")
        return None
