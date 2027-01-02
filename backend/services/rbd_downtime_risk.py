"""Downtime risk and availability contracts on a repairable RBD (gap 4.6), set under the
builder's **Costs…** and shown in the Calculator's results beside the cost of ownership.

* :func:`downtime_risk`: the spread of the system's downtime over the simulated window, and its
  cost at the diagram's system downtime cost: the mean, the median and the 90% band (5th to 95th
  percentile of the simulated windows), the chance of a window with no downtime at all, and, with a
  threshold, the chance a window's downtime is above it (with its 90% one-sided upper bound). Read straight off the availability run's own
  per-simulation up times (RePyability's ``AvailabilityResult.uptimes``, and its
  ``unplanned_downtimes`` for the unplanned part), so it costs no extra simulation.
* :func:`contract_risk`: an availability contract's terms (a target availability over a period,
  a penalty per point short, an optional bonus per point over and a cap per period) priced on
  each simulated period: the chance the period meets the target, and the expected penalty (and
  bonus). The payment per period is RePyability's (``AvailabilityContract.payoff``, through
  ``repy_compat``); each period's availability is the simulation's, from the same start as the
  Calculator's window (every block new, or the blocks' current states). A period other than the
  window is one more seeded run of the same size. The chance of meeting the target carries its 90%
  one-sided lower bound. It counts the hours the system is up, which with capacities on the blocks
  is the hours with any output at all.
* :func:`contract_output`: the same target counted on output, for a diagram whose blocks have
  capacities: each simulated period's delivered share of the demand (or of the full output), from
  the same periods played again with the capacities on.

All are simulated, so they come only with a simulation (never on the free exact run), and every
figure says so. Nothing here is a present value: the contract is priced per period, undiscounted.
"""

from __future__ import annotations

import math
from typing import Any, Optional

import numpy as np

from backend import levels
from backend.errors import client_message
from backend.services import repy_compat
from backend.services.rbd_analysis import AnalysisError

#: The band (two-sided) and the chances' bounds (one-sided, by the app's level rule: the chance
#: of a bad outcome gets an upper bound, the chance of meeting a target a lower one), all 90%.
LEVEL = 0.90
_Z_TWO = levels.Z  # the 95th percentile of the standard normal
_Z_ONE = levels.Z_ONE  # the 90th
#: The most simulations a contract period other than the window runs.
CONTRACT_MAX_SIMS = 4000
CONTRACT_MIN_SIMS = 200
#: Seconds the periods may take to play again for their output (a quick run: its own budget). Only
#: a diagram too slow to repeat them all counts its output on fewer.
OUTPUT_TIME_BUDGET = 10.0


def _blank(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def _num(value, what: str, *, positive: bool = False, maximum: Optional[float] = None) -> Optional[float]:
    if _blank(value):
        return None
    if isinstance(value, bool):
        raise AnalysisError(f"“Diagram costs”: the {what} must be a number.")
    try:
        x = float(value)
    except (TypeError, ValueError):
        raise AnalysisError(f"“Diagram costs”: the {what} must be a number.") from None
    if not math.isfinite(x) or x < 0 or (positive and x == 0) or (maximum is not None and x > maximum):
        bound = f" up to {maximum:g}" if maximum is not None else ""
        raise AnalysisError(f"“Diagram costs”: the {what} must be {'more than 0' if positive else '0 or more'}"
                            f"{bound}.")
    return x


def parse(graph: dict) -> dict:
    """``{"threshold", "contract"}`` from the diagram's costs: the downtime threshold (diagram
    unit, None when not set) and the contract (``{"target"`` in %, ``"penalty_per_point"``,
    ``"bonus_per_point"``, ``"cap"``, ``"period"}``, None when not set). Raises AnalysisError for
    values it can't use."""
    costs = graph.get("costs") or {}
    if not isinstance(costs, dict):
        return {"threshold": None, "contract": None}
    threshold = _num(costs.get("downtime_threshold"), "downtime threshold")
    raw = costs.get("contract")
    contract = None
    if isinstance(raw, dict) and not _blank(raw.get("target")):
        target = _num(raw.get("target"), "contracted availability (%)", positive=True, maximum=100.0)
        # Blank: no penalty, a target alone (the chance a period meets it, FLT-J07).
        penalty = _num(raw.get("penalty_per_point"), "penalty per point short") or 0.0
        contract = {
            "target": target,
            "penalty_per_point": penalty,
            "bonus_per_point": _num(raw.get("bonus_per_point"), "bonus per point over") or 0.0,
            "cap": _num(raw.get("cap"), "cap per period", positive=True),
            "period": _num(raw.get("period"), "contract period", positive=True),
        }
    return {"threshold": threshold, "contract": contract}


def wilson(k: float, n: float, one_sided: bool = False) -> tuple[float, float]:
    """The Wilson score interval of a share ``k / n`` at 90%: two-sided, or (``one_sided``) the
    ends of the two one-sided 90% bounds."""
    if n <= 0:
        return 0.0, 1.0
    z = _Z_ONE if one_sided else _Z_TWO
    p = k / n
    den = 1.0 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, centre - half), min(1.0, centre + half)


def _spread(values: np.ndarray) -> dict:
    """Mean, median, the 5th to 95th percentile band and the 90th percentile (``p90``: the worst 1
    window in 10, MGR-J14)."""
    return {"mean": float(np.mean(values)), "median": float(np.percentile(values, 50)),
            "lower": float(np.percentile(values, 5)), "upper": float(np.percentile(values, 95)),
            "p90": float(np.percentile(values, 90))}


def _share(hit: np.ndarray, antithetic: bool, side: str) -> dict:
    """A share of the simulations with its 90% one-sided Wilson bound on ``side`` ("upper" for
    the chance of a bad outcome, "lower" for the chance of meeting a target). Antithetic pairs are
    correlated, so the bound counts the pairs, not the simulations (wider: on the safe side)."""
    n = int(hit.size)
    k = float(np.count_nonzero(hit))
    n_eff = n // 2 if antithetic and n >= 2 else n
    lo, hi = wilson(k / n * n_eff if n else 0.0, n_eff, one_sided=True)
    return {"probability": k / n if n else None, side: lo if side == "lower" else hi, "side": side,
            "level": LEVEL}


def _periods(availability: np.ndarray, target: float, bars: int = 24) -> dict:
    """The periods' availabilities as bars, for a chart against the target: ``edges`` (one more than
    ``shares``, the target always one of them, so no bar straddles it) and each bar's share of the
    periods. The worst half a percent go in the first bar when they'd stretch the axis
    (``first_and_below``)."""
    top = 1.0
    low = min(float(np.percentile(availability, 0.5)), target)
    width = max((top - low) / bars, 1e-6)
    below = max(1, math.ceil((target - low) / width - 1e-9))
    # A 100% target: the periods with no downtime get a bar of their own, just past it.
    above = max(1, math.ceil((top - target) / width - 1e-9))
    edges = target + width * np.arange(-below, above + 1)
    edges = np.clip(edges, 0.0, top if target < top else None)
    edges[below] = target
    edges = np.unique(edges)
    which = np.clip(np.searchsorted(edges, availability + 1e-12, side="right") - 1, 0, edges.size - 2)
    counts = np.bincount(which, minlength=edges.size - 1)
    return {"edges": [float(e) for e in edges], "shares": [float(c) / availability.size for c in counts],
            "first_and_below": bool(np.any(availability < edges[0] - 1e-12))}


def downtime_risk(res, t_sim: float, downtime_rate: Optional[float], threshold: Optional[float],
                  antithetic: bool) -> Optional[dict]:
    """The spread of the window's downtime (and its cost), from the run's per-simulation up
    times; None when the run has none."""
    uptimes = getattr(res, "uptimes", None) if res is not None else None
    if uptimes is None or not len(uptimes):
        return None
    t_sim = float(t_sim)
    down = np.clip(t_sim - np.asarray(uptimes, dtype=float), 0.0, t_sim)
    out: dict[str, Any] = {
        "window": t_sim, "n_simulations": int(down.size), "level": LEVEL, "basis": "simulation",
        "downtime": _spread(down),
        # The chance of a window with no downtime at all (rounding in the up times aside).
        "none": {**_share(down <= 1e-9 * t_sim, antithetic, "lower"),
                 "count": int(np.count_nonzero(down <= 1e-9 * t_sim))},
    }
    unplanned = getattr(res, "unplanned_downtimes", None)
    if unplanned is not None and len(unplanned) == down.size:
        out["unplanned"] = _spread(np.clip(np.asarray(unplanned, dtype=float), 0.0, t_sim))
    rate = float(downtime_rate or 0.0)
    if rate > 0:
        out["downtime_rate"] = rate
        out["cost"] = _spread(down * rate)
    if threshold is not None:
        out["threshold"] = float(threshold)
        out["above"] = _share(down > threshold, antithetic, "upper")
        if rate > 0:
            out["threshold_cost"] = float(threshold) * rate
    return out


def contract_risk(rbd, contract: dict, res, t_sim: float, antithetic: bool, overrides: dict,
                  seed: Optional[int] = None) -> Optional[dict]:
    """The contract priced on each simulated period: the chance a period meets the target and the
    expected penalty (and bonus) per period; None without a simulation. ``overrides`` are the
    simulation's (held blocks, and the blocks' current ``state`` when it starts from them)."""
    from backend.services import rbd_analysis as ra

    if res is None or getattr(res, "uptimes", None) is None:
        return None
    period = float(contract.get("period") or t_sim)
    same = math.isclose(period, float(t_sim), rel_tol=1e-9)
    if same:
        uptimes = np.asarray(res.uptimes, dtype=float)
        pair = antithetic
    else:
        n = int(min(CONTRACT_MAX_SIMS, max(CONTRACT_MIN_SIMS, int(res.n_simulations))))
        run, pair = ra._simulate(rbd, period, overrides, n, seed=ra._AVAIL_SEED if seed is None else seed)
        if getattr(run, "uptimes", None) is None:
            return None
        uptimes = np.asarray(run.uptimes, dtype=float)
    availability = np.clip(uptimes / period, 0.0, 1.0)
    target = contract["target"] / 100.0
    pay = np.asarray(repy_compat.contract_payoff(
        availability, period=period, target=target, penalty_per_point=contract["penalty_per_point"],
        bonus_per_point=contract["bonus_per_point"], cap=contract["cap"]), dtype=float)
    penalty = np.maximum(-pay, 0.0)
    out: dict[str, Any] = {
        **contract, "period": period, "period_basis": "window" if same else "set",
        "n_simulations": int(availability.size), "level": LEVEL, "basis": "simulation",
        # What the figures below count: the hours up. A period's output is in ``output`` beside them.
        "counts": "hours",
        "availability": _spread(availability),
        "met": _share(availability >= target - 1e-12, pair, "lower"),
        "expected_penalty": float(np.mean(penalty)),
        "penalty_upper": float(np.percentile(penalty, 95)),
        "expected_payment": float(np.mean(pay)),
        "periods": _periods(availability, target),
    }
    if contract["bonus_per_point"] > 0:
        out["expected_bonus"] = float(np.mean(np.maximum(pay, 0.0)))
    return out


def output_shares(graph: dict, resolve_model, state: Optional[dict], period: float, n: int, overrides: dict,
                  seed: Optional[int] = None, budget: Optional[float] = None) -> Optional[dict]:
    """Each simulated period's output as a share of the demand (of the full output with no demand
    set): ``{"delivered" (an array), "pair", "against", "of", "unit"}``. None where no block has a
    capacity; ``{"note"}`` where the output can't be counted.

    A seeded run draws the same failures and repairs with the capacities on as without, so its
    periods are the ones the availability run counted from that seed, and two designs' runs share
    the draws of the blocks they have in common. Slower than the plain run, so it has a time
    ``budget`` in seconds and plays fewer than ``n`` periods when they don't all fit."""
    from backend.services import rbd_analysis as ra
    from backend.services import rbd_capacity
    from backend.services.rbd_analysis.current_state import _start_mixed
    from backend.services.rbd_analysis.simulation import _quick_simulation

    if not rbd_capacity.has_capacity(graph):
        return None
    try:
        rbd, labels, *_ = ra._build_repairable_rbd(
            graph, resolve_model, state=state, capacity=rbd_capacity.graph_capacities(graph))
        against, of = rbd_capacity.measured_against(rbd, graph, overrides)
        run, pair, _ = _quick_simulation(
            _start_mixed(rbd, graph, state, labels, resolve_model), float(period), overrides,
            OUTPUT_TIME_BUDGET if budget is None else float(budget), int(n),
            ra._AVAIL_SEED if seed is None else seed, demand=against)
    except (rbd_capacity.CapacityError, NotImplementedError, ValueError) as exc:
        return {"note": f"The output of each period can't be counted: {client_message(exc)}"}
    if getattr(run, "delivered", None) is None:
        return {"note": "The most this diagram can deliver has no limit: set a demand to count each period's output."}
    return {"delivered": np.clip(np.asarray(run.delivered, dtype=float), 0.0, 1.0), "pair": pair,
            "against": float(run.demand), "of": of,
            "unit": rbd_capacity.parse_production(graph.get("production")).get("unit") or ""}


def met(shares: np.ndarray, target: float, pair: bool) -> dict:
    """The chance a period's share is at least ``target`` (a fraction), with its 90% lower bound."""
    return _share(shares >= target - 1e-9, pair, "lower")


def contract_output(graph: dict, resolve_model, state: Optional[dict], contract: dict, overrides: dict,
                    seed: Optional[int] = None, budget: Optional[float] = None) -> Optional[dict]:
    """The contract's target counted on output (:func:`output_shares`), on the periods of
    :func:`contract_risk`'s answer ``contract``: the chance a period delivers at least that share.
    None without capacities, ``{"note"}`` where it can't be counted."""
    made = output_shares(graph, resolve_model, state, contract["period"], contract["n_simulations"], overrides,
                         seed, budget)
    if made is None or "note" in made:
        return made
    delivered = made["delivered"]
    target = contract["target"] / 100.0
    return {
        "counts": "output", "against": made["against"], "of": made["of"], "unit": made["unit"],
        "n_simulations": int(delivered.size), "level": LEVEL, "basis": "simulation",
        "share": _spread(delivered),
        "met": met(delivered, target, made["pair"]),
        "periods": _periods(delivered, target),
    }
