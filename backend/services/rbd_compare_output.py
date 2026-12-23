"""What two compared repairable designs deliver (Compare with…), where the blocks have capacities.

Availability counts any output as up, so a spare inverter that saves output but no stoppage compared
as 99.800% against 99.800%. Beside it goes each design's production availability, exact in the long run
and over the window from new, and, with an availability contract set, the chance a period's output falls
below its target: counted on the Calculator's own simulated periods, which the two designs share.
"""

from __future__ import annotations

import math
from typing import Any, Optional

import numpy as np

from backend.errors import client_message
from backend.services import rbd_analysis as ra
from backend.services import rbd_capacity, rbd_downtime_risk
from backend.services.rbd_analysis import AnalysisError

#: The most periods of each design the chance is counted on.
MAX_PERIODS = 10_000


def _delivers(design: dict, window: float) -> Optional[dict]:
    """A design's exact production availability: ``long_run`` and ``window`` (from new), as shares of
    ``against``, and the average output each comes to. None without capacities; ``note`` says why a
    figure is missing."""
    graph, overrides = design["graph"], design["overrides"]
    if not rbd_capacity.has_capacity(graph):
        return None
    out: dict[str, Any] = {"long_run": None, "window": None, "average_output": None, "window_output": None,
                           "against": None, "of": "full_output",
                           "unit": rbd_capacity.parse_production(graph.get("production")).get("unit") or ""}
    try:
        rbd, *_ = ra._build_repairable_rbd(graph, design["resolve_model"],
                                           capacity=rbd_capacity.graph_capacities(graph))
        out["against"], out["of"] = rbd_capacity.measured_against(rbd, graph, overrides)
        if out["against"] is None:
            return {**out, "note": "no limit to what it can deliver: set a demand"}
        held = {k: v or None for k, v in overrides.items()}
        for share, amount, made in (
            ("long_run", "average_output", lambda: rbd.capacity_distribution(**held)),
            ("window", "window_output", lambda: rbd.mission_capacity(float(window), **held)),
        ):
            out[share] = float(made().delivered_fraction(out["against"]))
            out[amount] = out[share] * out["against"]
    except (rbd_capacity.CapacityError, NotImplementedError, ValueError) as exc:
        out["note"] = client_message(exc)
    return out


def _less(b: Optional[float], a: Optional[float]) -> Optional[float]:
    return None if a is None or b is None else b - a


def _target(a: dict, b: dict) -> tuple[Optional[dict], Optional[str]]:
    """The availability contract the chance is counted for: design A's, else design B's."""
    for design, side in ((a, "a"), (b, "b")):
        try:
            contract = rbd_downtime_risk.parse(design["graph"])["contract"]
        except AnalysisError:
            continue
        if contract:
            return contract, side
    return None, None


def _chance(a: dict, b: dict, window: float, periods: Optional[int] = None) -> Optional[dict]:
    """The chance a period's output falls below the target in each design, and the difference (B − A)
    over the periods they share, with its 90% interval. None without a target.

    ``periods``: as many as design A's own answer was counted on, which are the first ones here, so the
    two say the same; each design then has that answer's own time to play them."""
    contract, side = _target(a, b)
    if contract is None:
        return None
    period = float(contract["period"] or window)
    target = contract["target"] / 100.0
    n = min(max(int(periods), 2), MAX_PERIODS) if periods else MAX_PERIODS
    budget = rbd_downtime_risk.OUTPUT_TIME_BUDGET / (1 if periods else 2)
    made = [rbd_downtime_risk.output_shares(d["graph"], d["resolve_model"], None, period, n, d["overrides"],
                                            budget=budget) for d in (a, b)]
    counted = [m["delivered"] for m in made if m and "delivered" in m]
    if not counted:
        return None
    n = min(len(c) for c in counted)
    out: dict[str, Any] = {"target": contract["target"], "period": period, "target_from": side,
                           "n_simulations": n, "basis": "simulation", "level": rbd_downtime_risk.LEVEL}
    for key, m in (("a", made[0]), ("b", made[1])):
        if m and "delivered" in m:
            met = rbd_downtime_risk.met(m["delivered"][:n], target, m["pair"])
            out[key] = {"probability": 1.0 - met["probability"], "upper": 1.0 - met["lower"], "side": "upper"}
        else:
            out[key] = None
    if len(counted) == 2:
        short = [(c[:n] < target - 1e-9).astype(float) for c in counted]
        gaps = short[1] - short[0]
        if all(m and m["pair"] for m in made):  # antithetic pairs are correlated: a pair is one draw
            gaps = gaps[: n - n % 2].reshape(-1, 2).mean(axis=1)
        se = float(np.std(gaps, ddof=1) / math.sqrt(gaps.size)) if gaps.size > 1 else float("nan")
        half = ra._z(rbd_downtime_risk.LEVEL) * se
        estimate = float(np.mean(gaps))
        out["difference"] = {"estimate": estimate, "lower": ra._f(estimate - half), "upper": ra._f(estimate + half),
                             "confidence": rbd_downtime_risk.LEVEL}
    return out


def output_comparison(a: dict, b: dict, window: float, periods: Optional[int] = None) -> Optional[dict]:
    """``{"a", "b", "difference", "same_basis", "chance"}`` for two of :mod:`.rbd_compare`'s designs, or
    None where neither has capacities. ``same_basis``: both shares are of the same amount, so their
    difference means something; otherwise only the outputs' is given."""
    sides = [_delivers(d, window) for d in (a, b)]
    if sides == [None, None]:
        return None
    left, right = (s or {} for s in sides)
    same = bool(left and right and left["against"] is not None and left["against"] == right["against"])
    keys = ("long_run", "window", "average_output", "window_output")
    return {
        "a": sides[0], "b": sides[1], "same_basis": same,
        "difference": {k: _less(right.get(k), left.get(k)) if same or k.endswith("output") else None for k in keys},
        "chance": _chance(a, b, window, periods),
    }
