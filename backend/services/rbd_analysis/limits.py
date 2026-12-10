"""The limits of the RBD analysis that tests replace, and the quick run's clock.

Code reads each one here at the moment it is used (``_limits._AVAIL_SIMS``), so a test that
replaces one on this module (``monkeypatch.setattr(limits, "_AVAIL_SIMS", 20)``) reaches every
reader in the package. The modules that used to define them, and the package, still export the
names; a replacement made there reaches nothing in this package.
"""

from __future__ import annotations

import time

# --- The availability simulation (see ``repairable`` and ``simulation``) -------------------
# The simulation runs to a precision target (#104): replications are added in
# batches of _AVAIL_BATCH, in antithetic pairs, until the confidence interval
# of the window's mean availability is within the tolerance (see
# simulation._availability_tolerance), or the wall-clock budget runs out. A
# pilot batch measures the cost per replication to turn the budget into a
# replication limit (never below the minimum).
_AVAIL_SIMS = 20_000  # the most replications a run makes (the budget usually binds first)
_AVAIL_BATCH = 500  # first batch and step of a run to the target; also shapes the curve's band
_AVAIL_TIME_BUDGET = 20.0
_AVAIL_MIN_SIMS = 100
# Tolerance on the window's mean availability, relative to the unavailability
# (a fixed absolute tolerance is meaningless at 99.99%: ±0.001 would swamp a
# 0.0001 unavailability), and never looser than 0.1 percentage point.
_AVAIL_REL_TOLERANCE = 0.05
_clock = time.perf_counter  # the quick run's clock (tests swap in a fake one)

# --- Path and cut sets (see ``structure``) --------------------------------------------------
# Sets are counted exactly first and listed only up to this many.
_MAX_ENUMERATED_SETS = 20_000

# --- Exact availability (see ``exact``) -----------------------------------------------------
# Up to EXACT_AUTO_MAX_BLOCKS the exact figures are computed with every
# Calculate; above it only on request, and above EXACT_MAX_BLOCKS not on this
# service at all.
EXACT_AUTO_MAX_BLOCKS = 30
EXACT_MAX_BLOCKS = 120
# Up to this many blocks a simulation's window mean (availability and cost)
# is RePyability's exact or numerical value, the simulated interval beside it;
# above it the simulated mean stands, so a large diagram's run isn't held up.
# "Download as Python" applies the same limit, so the script reports the same
# numbers. The window mean alone costs less than the curve: on the same
# Cloud Run benchmark 30 blocks ~2.9 s, 40 ~3.9 s, 60 ~5.7 s, 80 ~7.5 s, 120 ~11.6 s.
EXACT_WINDOW_MEAN_MAX_BLOCKS = 60
