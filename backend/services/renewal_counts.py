"""How many times a part fails in a window that starts now, each failure replaced by a new one, worked
out rather than simulated.

A stock level is a step: "hold 1" turns into "hold 2" when the chance of needing more than one passes
5%. Read off a few thousand simulated runs, a true 4.5% came out as 5.1% and the answer said to hold one
too many. The count itself can be worked out, so the stock to hold and the chance of running out are:

* a constant failure rate: a Poisson count, whatever the age;
* any other life: the chance of a first failure in the window is the life's own, given its age; of a
  second, the first's chances over the window with a new part's life after each (a convolution on a fine
  grid), and so on until a further failure is negligible.

Units are independent, so a fleet's count is its units' counts added together (``together``).
"""

from __future__ import annotations

import numpy as np

from backend.services import spares

GRID = 256  # steps across the window
MAX_FAILURES = 60  # of one unit in the window; past it the caller simulates
_NEGLIGIBLE = 1e-10
_CUT = 1e-13


def count_pmf(dist, age: float, use: float) -> np.ndarray | None:
    """pmf[k] = the chance a unit ``age`` old (in the life's unit) fails k times over the next ``use``,
    replaced by a new one at each failure. None when it can't be worked out this way (a life that gives
    no figures here, or too many failures to follow)."""
    use = float(use)
    if not use > 0:
        return np.array([1.0])
    rate = spares.constant_hazard(dist)
    if rate is not None:
        return spares.poisson_pmf(rate * use)
    step = use / GRID
    with np.errstate(all="ignore"):
        alive = float(dist.sf(float(age)))
        if not alive > 1e-12:
            return None  # older than its life allows
        reached = 1.0 - np.asarray(dist.sf(float(age) + step * np.arange(GRID + 1)), dtype=float) / alive
        fresh = np.asarray(dist.ff(step * (np.arange(GRID) + 0.5)), dtype=float)
    if not (np.all(np.isfinite(reached)) and np.all(np.isfinite(fresh))):
        return None
    reached = np.clip(np.maximum.accumulate(reached), 0.0, 1.0)
    reached[0] = 0.0
    at_least = [1.0]
    while reached[-1] > _NEGLIGIBLE:
        if len(at_least) > MAX_FAILURES:
            return None
        at_least.append(float(reached[-1]))
        reached = np.concatenate(([0.0], np.convolve(np.diff(reached), fresh)[:GRID]))
    return np.clip(-np.diff(np.append(at_least, 0.0)), 0.0, 1.0)


def together(pmfs) -> np.ndarray:
    """The total of independent counts: their distributions convolved, cut where the tail is negligible."""
    total = np.array([1.0])
    for pmf in pmfs:
        total = np.convolve(total, pmf)
        keep = np.flatnonzero(np.cumsum(total[::-1])[::-1] > _CUT)
        total = total[:int(keep[-1]) + 1] if keep.size else total[:1]
    return total
