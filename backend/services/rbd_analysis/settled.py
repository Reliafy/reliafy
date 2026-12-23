"""The long run of a diagram only the simulation can answer (limited repair crews over many blocks,
say): the availability once the start has worn off.

A run's own mean starts with every block new and working. Where failed blocks queue for a crew the
system takes long to settle, so that mean isn't the long run's, however long the window reads. Here
the first half of the run is the warm-up and the second half is the answer, provided its two quarters
agree; if they don't, there is no long-run figure and the result says so.
"""

from __future__ import annotations

import math
from typing import Any, Optional

import numpy as np

from backend.levels import LEVEL, Z
from backend.services.rbd_analysis.simulation import _simulate, _z

#: Crews busier than this share of their time let a queue build, so the blocks settle over their lives,
#: not over a few repair times (the default window's ten repair times cover a crew idle half the time).
BUSY = 0.5
#: How far apart the last two quarters may be: this share of the smaller of the up and the down time,
#: or what chance alone explains, whichever is more.
AGREE = 0.1

#: What :func:`settled_availability` adds to a run, in runs: one, a half of one and three quarters of one.
LONG_RUN_COST = 2.25


def crew_settling(rbd, gate_ids) -> Optional[float]:
    """How long the queue for limited, busy crews takes to settle: the longest mean life and repair among
    the blocks they serve. None without such crews (:func:`backend.services.rbd_policies.crews_summary`)."""
    from backend.services import repy_compat
    from backend.services.rbd_policies import _repair_work

    crews = getattr(rbd, "repair_crews", None)
    if not crews:
        return None
    jobs = [k for k in repy_compat.crew_served(rbd) if getattr(k, "node", k) not in gate_ids]
    if len(jobs) <= crews:
        return None
    work = _repair_work(rbd, jobs).get("work")
    if work is None or work < BUSY * crews:
        return None
    return max(float(rbd.components[k].reliability.mean()) + float(rbd.components[k].time_to_replace.mean())
               for k in jobs)


def _error(values: np.ndarray, pairs: bool) -> float:
    """The standard error of the mean, over the antithetic pairs' means when they came in pairs."""
    if pairs and values.size % 2 == 0:
        values = values.reshape(-1, 2).mean(axis=1)
    return float(np.std(values, ddof=1) / math.sqrt(values.size)) if values.size > 1 else math.inf


def settled_availability(rbd, res, window: float, overrides: dict, seed: int, pairs: bool) -> Optional[dict]:
    """The mean availability over the second half of each simulation, with its interval:
    ``{"settled", "availability", "lower", "upper", "confidence", "from", "to", "earlier", "later"}``.
    ``earlier`` and ``later`` are its two quarters' own means; where they differ by more than chance,
    ``settled`` is False and there is no ``availability``. None when it can't be worked out.

    A seeded simulation draws the same failures and repairs over a shorter window, so each one's time up
    in the second half is its time up over the whole less that of a run to halfway."""
    up = getattr(res, "uptimes", None)
    if up is None:
        return None
    up = np.asarray(up, dtype=float)
    half = float(window) / 2.0

    def to(t: float) -> Optional[np.ndarray]:
        run, _ = _simulate(rbd, t, overrides, int(up.size), seed=seed)
        times = np.asarray(run.uptimes, dtype=float)
        return times if times.shape == up.shape else None

    first, most = to(half), to(1.5 * half)
    if first is None or most is None:
        return None
    share = (up - first) / half
    if np.any(share < -1e-6) or np.any(share > 1 + 1e-6):  # not the same histories
        return None
    share = np.clip(share, 0.0, 1.0)
    earlier, later = (most - first) / (half / 2), (up - most) / (half / 2)
    mean, error = float(np.mean(share)), _error(share, pairs)
    apart = abs(float(np.mean(later - earlier)))
    settled = apart <= max(_z(0.99) * _error(later - earlier, pairs), AGREE * min(mean, 1.0 - mean))
    out: dict[str, Any] = {
        "settled": bool(settled), "basis": "simulation", "from": half, "to": float(window),
        "earlier": float(np.mean(earlier)), "later": float(np.mean(later)), "n_simulations": int(up.size),
    }
    if not settled:
        return out
    lower, upper = mean - Z * error, mean + Z * error
    if error == 0.0 and mean in (0.0, 1.0):
        # Never up (or never down) in any run: the interval is what that many runs could have missed.
        missed = 1.0 - ((1.0 - LEVEL) / 2) ** (1.0 / max(up.size // 2 if pairs else up.size, 1))
        lower, upper = (0.0, missed) if mean == 0.0 else (1.0 - missed, 1.0)
    out.update(availability=mean, lower=max(lower, 0.0), upper=min(upper, 1.0), confidence=LEVEL)
    return out
