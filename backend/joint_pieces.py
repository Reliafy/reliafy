"""A condition and life model's prediction, worked out a few ages at a time.

SurPyval lays out a prediction's integral for every age asked at once: ages x integration points x points
along the hazard. A repairable diagram's figures over time ask for tens of thousands of ages in one call,
which took about 10 GB, more than a server has. Each age's answer doesn't depend on the others, so asking for
them in pieces gives the same numbers in the memory of one piece.
"""
from __future__ import annotations

from typing import Any, Callable

import numpy as np

#: Ages worked out at once: some 40 MB, and no slower than all of them together.
PIECE = 200


def in_pieces(pred: Any) -> Any:
    """``pred`` (SurPyval's ``DynamicPrediction``) working in pieces, and any it makes at other parameters
    (``with_params``, the draws of an uncertainty) too."""
    pred._log_sf_hf = _pieces(pred._log_sf_hf)
    library = pred.with_params
    pred.with_params = lambda params: in_pieces(library(params))
    return pred


def _pieces(whole: Callable) -> Callable:
    """``whole(ages, hazard)``, giving ``(log sf, log hf)`` at flat ages, asked for :data:`PIECE` at a time.
    ``hazard`` false (SurPyval 0.36): the second isn't worked out, which takes half the time."""

    def log_sf_hf(x, hazard=True):
        x = np.asarray(x, dtype=float)
        if x.size <= PIECE:
            return whole(x, hazard)
        parts = [whole(x[i:i + PIECE], hazard) for i in range(0, x.size, PIECE)]
        return np.concatenate([p[0] for p in parts]), np.concatenate([p[1] for p in parts])

    return log_sf_hf
