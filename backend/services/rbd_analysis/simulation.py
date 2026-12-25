"""The availability simulation's parts: the curve, importance, running to a precision or a
time budget, and the window it runs over.
"""

from __future__ import annotations

import time
from typing import Any, Optional

import numpy as np

from backend.fitting import DISTRIBUTIONS
from backend.warn_capture import ignore_warnings

from backend.services.rbd_analysis.common import _GRID_POINTS, _clean, _f
from backend.services.rbd_analysis import limits as _limits
from backend.services.rbd_analysis.structure import _fussell_vesely
from backend.services.rbd_analysis.repairable import (
    _AVAIL_CONFIDENCE, _AVAIL_MAX_HORIZON_FACTOR, _AVAIL_MAX_TOLERANCE, _AVAIL_MIN_TOLERANCE, _AVAIL_PILOT_SIMS,
    _AVAIL_PROBE_SIMS, _AVAIL_SEED, _AVAIL_STOP_CONFIDENCE, _AVAIL_USER_TIME_LIMIT, _QUICK_BLOCK,
    _build_repairable_rbd,
)
from backend.optional import left_out


def _resample_step(timeline, values, grid) -> np.ndarray:
    """Resample a right-continuous step series onto ``grid``.

    ``values[i]`` holds from ``timeline[i]`` until the next event, so the value
    at grid time ``t`` is the one at the latest timeline point <= ``t`` (grid
    times before the first event take the first value). ``timeline`` must be
    sorted ascending; it is typically irregular (Monte-Carlo event times), which
    is why it can't simply be plotted against an evenly spaced axis.
    """
    timeline = np.asarray(timeline, dtype=float)
    values = np.asarray(values, dtype=float)
    idx = np.searchsorted(timeline, np.asarray(grid, dtype=float), side="right") - 1
    idx = np.clip(idx, 0, values.size - 1)
    return values[idx]


def _availability_curve(res, t_simulation: float) -> Optional[dict]:
    """The time-dependent availability curve (with its pointwise 90% band when
    the result provides one), resampled onto a uniform grid."""
    av_series = getattr(res, "availability", None)
    timeline = getattr(res, "timeline", None)
    if av_series is None or timeline is None:
        return None
    arr = np.atleast_1d(np.asarray(av_series, dtype=float))
    tl = np.atleast_1d(np.asarray(timeline, dtype=float))
    if arr.size < 2 or tl.size != arr.size:
        return None
    grid = np.linspace(0.0, float(t_simulation), _GRID_POINTS)
    curve = {"t": grid.tolist(), "availability": _clean(_resample_step(tl, arr, grid))}
    interval = getattr(res, "availability_interval", None)
    if callable(interval):
        try:
            lower, upper = interval(_AVAIL_CONFIDENCE)
            curve["lower"] = _clean(_resample_step(tl, lower, grid))
            curve["upper"] = _clean(_resample_step(tl, upper, grid))
            curve["confidence"] = _AVAIL_CONFIDENCE
        except Exception:  # noqa: BLE001 - the band is optional
            left_out("rbd_analysis.simulation._availability_curve")
            pass
    return curve


_IMPORTANCE_METHODS = {
    # payload key -> RepairableRBD method (each evaluated at the blocks'
    # long-run availabilities)
    # (Fussell–Vesely, exact since RePyability 0.11, is taken separately, with
    # the rare-event sum over the listed cut sets as its fallback.)
    "birnbaum": "birnbaum_importance",
    "criticality": "criticality_importance",  # failure-oriented (0.9 default)
    "risk_achievement_worth": "risk_achievement_worth",
    "risk_reduction_worth": "risk_reduction_worth",
    "improvement_potential": "improvement_potential",
}


def _steady_importance(rbd, labels, gate_ids, overrides, steady, cut_sets) -> dict:
    """Per-block steady-state importance measures, keyed by node id, evaluated
    at the blocks' long-run availabilities (RePyability's RepairableRBD
    methods). Voting gates are not components and are left out."""
    measures: dict[str, dict] = {}
    for key, method in _IMPORTANCE_METHODS.items():
        try:
            with np.errstate(all="ignore"):
                measures[key] = getattr(rbd, method)(**overrides)
        except Exception:  # noqa: BLE001 - report what we can
            left_out("rbd_analysis.simulation._steady_importance")
            measures[key] = {}
    try:
        node_av = rbd.node_availability()
    except Exception:  # noqa: BLE001
        left_out("rbd_analysis.simulation._steady_importance#2")
        node_av = {}
    try:
        # Exact since RePyability 0.11 (#137), at the long-run availabilities.
        with np.errstate(all="ignore"):
            measures["fussell_vesely"] = {n: float(v) for n, v in rbd.fussell_vesely(**overrides).items()}
    except Exception:  # noqa: BLE001 - the rare-event sum over the listed cut sets
        left_out("rbd_analysis.simulation._steady_importance#3")
        try:
            probs = rbd._probabilities_with_overrides(
                node_av, overrides.get("working_nodes"), overrides.get("broken_nodes"))
            q_sys = (1.0 - steady) if steady is not None and np.isfinite(steady) else np.nan
            measures["fussell_vesely"] = {
                n: float(v) for n, v in _fussell_vesely(probs, cut_sets, q_sys).items()}
        except Exception:  # noqa: BLE001
            left_out("rbd_analysis.simulation._steady_importance#4")
            measures["fussell_vesely"] = {}
    working = overrides.get("working_nodes") or set()
    broken = overrides.get("broken_nodes") or set()
    try:
        # Structural importance (#68): the structure alone, so it stands where
        # the exact long run doesn't (a simulation-only diagram).
        measures["structural"] = rbd.structural_importance(working or None, broken or None)
    except Exception:  # noqa: BLE001
        left_out("rbd_analysis.simulation._steady_importance#5")
        measures["structural"] = {}
    sys_unavail = (1.0 - steady) if steady is not None and np.isfinite(steady) else None

    out: dict[str, dict] = {}
    for nid in rbd.components:
        if nid in gate_ids:
            continue
        if nid in working:
            a_i = 1.0
        elif nid in broken:
            a_i = 0.0
        else:
            a_i = _f(node_av.get(nid))
        row: dict[str, Any] = {
            "label": labels.get(nid, str(nid)),
            "availability": a_i,
            "pinned": "working" if nid in working else "failed" if nid in broken else None,
        }
        for key, vals in measures.items():
            row[key] = _f(vals[nid]) if nid in vals else None
        # Failure-oriented criticality: the share of system unavailability
        # attributable to this block, I_B·(1−A_i)/(1−A_sys) — RePyability's
        # ``criticality_importance`` default since 0.9 (the success-oriented
        # form, I_B·A_i/A_sys, is ≈1 for every series block of a
        # high-availability system and so doesn't rank them).
        b = row.get("birnbaum")
        if b is not None and a_i is not None and sys_unavail and sys_unavail > 0:
            row["unavailability_criticality"] = _f(b * (1.0 - a_i) / sys_unavail)
        else:
            row["unavailability_criticality"] = None
        out[str(nid)] = row
    return out


def count_block_shares(rbd, graph: dict, overrides: dict, steady, importance: dict) -> None:
    """A count block's share of system downtime, given once for the block (#1137).

    A series/parallel block of ``n`` identical units is worked out as ``n`` units, and each unit's
    "Share of downtime" (failure-oriented criticality) is its own: for a 1-of-3 pump set every pump
    shows the set's whole share, so the rows repeat it and add to more than 100%. The block's share
    is the same measure for the set of its units, (A(units all working) − A) / (1 − A): the share of
    the system's long-run unavailability that would go if the block never failed. For one unit
    that is exactly Birnbaum × unit unavailability ÷ system unavailability. Each unit's importance
    row gets ``block`` ({id, label, units, unavailability_criticality}), in place."""
    groups: dict[str, dict] = {}
    for node in graph.get("nodes") or []:
        of = (node.get("data") or {}).get("unit_of") if isinstance(node, dict) else None
        if not isinstance(of, dict) or int(of.get("n") or 0) < 2:
            continue
        g = groups.setdefault(str(of.get("id")), {"label": of.get("label"), "units": []})
        g["units"].append(node.get("id"))
    if not groups or steady is None or not np.isfinite(steady) or steady >= 1.0:
        return
    q_sys = 1.0 - float(steady)
    working = set(overrides.get("working_nodes") or ())
    for gid, g in groups.items():
        units = [u for u in g["units"] if str(u) in importance]
        if not units:
            continue
        try:
            with np.errstate(all="ignore"):
                a_up = float(rbd.mean_availability(**{**overrides, "working_nodes": working | set(units)}))
            share = _f(max(0.0, a_up - float(steady)) / q_sys)
        except Exception:  # noqa: BLE001 - the per-unit rows still stand
            left_out("rbd_analysis.simulation.count_block_shares")
            share = None
        block = {"id": gid, "label": g["label"], "units": len(g["units"]), "unavailability_criticality": share}
        for u in units:
            importance[str(u)]["block"] = dict(block)


def system_downtime_shares(per_node: list, criticality: dict) -> None:
    """Each block's simulated share of the *system's* downtime (#1137), in place.

    ``share`` is the time the system was down while this block was down, over the system's down
    time (RePyability's operational criticality index, ``down``): the simulated counterpart of the
    exact "Share of downtime". Blocks down together (a redundant pair) each count that time, so
    the shares can add to more than 100%. ``own_share`` keeps the block's share of the blocks' own
    downtime (what ``share`` was before), which a redundant block can run up without stopping the
    system. Without the simulation's criticality ``share`` is None, never the blocks' own figure."""
    for row in per_node:
        row["own_share"] = row.get("share")
        crit = criticality.get(str(row.get("id"))) or {}
        row["share"] = crit.get("operational_criticality_down")


def _simulated_criticality(res, labels, gate_ids) -> dict:
    """Per-block criticality indices observed in the availability simulation
    (``AvailabilityResult.criticalities``), keyed by node id; gates excluded."""
    crit = getattr(res, "criticalities", None)
    if crit is None:
        return {}
    oci = crit.operational_criticality_index
    fci = crit.failure_criticality_index
    rci = crit.restoration_criticality_index
    series = {
        "operational_criticality_up": oci.up,
        "operational_criticality_down": oci.down,
        "failure_criticality": fci.per_system_failure,
        "failure_criticality_per_component": fci.per_component_failure,
        "restoration_criticality": rci.by_system,
        "restoration_criticality_per_component": rci.by_component,
    }
    ids: set = set()
    for d in series.values():
        ids.update(d.keys())
    out: dict[str, dict] = {}
    for nid in ids:
        if nid in gate_ids:
            continue
        row: dict[str, Any] = {"label": labels.get(nid, str(nid))}
        for key, d in series.items():
            # A block that never failed/restored in the simulation has no
            # entry — a genuine zero share, not a missing value.
            row[key] = _f(d.get(nid, 0.0))
        out[str(nid)] = row
    return out


def _z(confidence: float) -> float:
    """The two-sided normal quantile for ``confidence``."""
    from scipy.stats import norm

    return float(norm.ppf(0.5 + confidence / 2.0))


def _even(n) -> int:
    """``n`` rounded down to an even count (antithetic runs come in pairs),
    at least 2."""
    return max(2, int(n) - int(n) % 2)


def _availability_tolerance(unavailability) -> float:
    """The half-width target for the window's mean availability:
    :data:`_AVAIL_REL_TOLERANCE` of the long-run unavailability (of the
    availability, for a system that is mostly down), never looser than
    :data:`_AVAIL_MAX_TOLERANCE`. So 99.99% is pinned to ±0.0005 percentage
    points, 98% to ±0.1."""
    try:
        u = float(unavailability)
    except (TypeError, ValueError):
        return _AVAIL_MAX_TOLERANCE
    if not np.isfinite(u):
        return _AVAIL_MAX_TOLERANCE
    scale = min(max(u, 0.0), max(1.0 - u, 0.0))
    return float(min(max(_limits._AVAIL_REL_TOLERANCE * scale, _AVAIL_MIN_TOLERANCE), _AVAIL_MAX_TOLERANCE))


def _plan_simulation(per_rep: float, n_max: int, t_sim: float,
                     user_horizon: bool) -> tuple[int, int, float, bool]:
    """``(batch, max_n, horizon, shortened)`` fitting :data:`_AVAIL_TIME_BUDGET`
    at ``per_rep`` seconds per replication.

    ``max_n`` is the most replications that fit the budget, capped at
    ``n_max`` and floored at :data:`_AVAIL_MIN_SIMS`, and rounded down to
    whole batches so it moves in coarse steps (a run that reaches its target
    doesn't depend on it at all). When even the floor won't fit, a *default*
    horizon is shortened in proportion (simulation cost is proportional to the
    number of failure events, i.e. to the horizon); a horizon the user chose is
    kept unless the floor would take over :data:`_AVAIL_USER_TIME_LIMIT`
    seconds, when it is shortened to fit that.
    """
    n_max = _even(n_max)
    n_floor = _even(min(_limits._AVAIL_MIN_SIMS, n_max))
    if per_rep * n_floor > _limits._AVAIL_TIME_BUDGET:
        budget = _limits._AVAIL_TIME_BUDGET
        if user_horizon:
            budget = max(budget, _AVAIL_USER_TIME_LIMIT)
            if per_rep * n_floor <= budget:
                return n_floor, n_floor, t_sim, False
        return n_floor, n_floor, t_sim * budget / (per_rep * n_floor), True
    max_n = _even(min(n_max, max(n_floor, _limits._AVAIL_TIME_BUDGET / per_rep)))
    batch = _even(min(_limits._AVAIL_BATCH, max_n))
    return batch, batch * (max_n // batch), t_sim, False


def _simulate(rbd, t_sim: float, overrides: dict, n: int, seed: int = _AVAIL_SEED, **kwargs):
    """``(result, antithetic)``: RePyability's availability simulation, seeded,
    in antithetic pairs when every block's draws can be replayed (surpyval
    parametric models) and plain otherwise. ``kwargs`` pass the stopping rule
    through; its "did not converge" warning is reported in the result's
    precision instead.

    A plain simulation (``control_variate=False, conditional=False``): since
    RePyability 0.12 a run's mean intervals are by default the exact (or
    conditional) mean with no error where the exact methods give it, so a run
    to a tolerance would stop after one batch. Here the simulations' own
    intervals drive the stopping rule, the curve and the criticality indices;
    the exact window mean is reported beside them (:func:`_window_exact`)."""
    plain = {"control_variate": False, "conditional": False}
    with ignore_warnings(RuntimeWarning):
        try:
            res = rbd.availability(t_simulation=t_sim, mc_samples=_even(n), method="c", seed=seed,
                                   antithetic=True, **plain, **kwargs, **overrides)
            return res, True
        except NotImplementedError:
            return rbd.availability(t_simulation=t_sim, mc_samples=n, method="c", seed=seed,
                                    **plain, **kwargs, **overrides), False


def _size_simulation(rbd, t_sim: float, n_max: int, overrides: dict,
                     user_horizon: bool) -> tuple[int, int, float, bool]:
    """``(batch, max_n, horizon, shortened)`` for a run to the precision
    target: a pilot batch times one replication and :func:`_plan_simulation`
    turns the time budget into a replication limit. For a window the user
    chose, :data:`_AVAIL_PROBE_SIMS` replications are timed first, and the
    pilot batch is skipped when it alone would overrun the budget."""
    if n_max <= _AVAIL_PILOT_SIMS:
        n = _even(n_max)
        return n, n, t_sim, False

    def timed(n: int) -> float:
        start = time.perf_counter()
        _simulate(rbd, t_sim, overrides, n)
        return max((time.perf_counter() - start) / n, 1e-9)

    try:
        per_rep = timed(_AVAIL_PROBE_SIMS) if user_horizon else None
        if per_rep is None or per_rep * _AVAIL_PILOT_SIMS <= _limits._AVAIL_TIME_BUDGET:
            per_rep = timed(_AVAIL_PILOT_SIMS)
    except Exception:  # noqa: BLE001 - the real run reports the problem
        left_out("rbd_analysis.simulation._size_simulation")
        n = _even(min(_limits._AVAIL_BATCH, n_max))
        return n, n, t_sim, False
    return _plan_simulation(per_rep, n_max, t_sim, user_horizon)


def _life_scale(graph: dict) -> float:
    """The longest mean life among the diagram's blocks (0 when none is
    known without a model resolver)."""
    best = 0.0
    for node in graph.get("nodes") or []:
        model = (node.get("data") or {}).get("model")
        if isinstance(model, dict):
            mean = _spec_mean(model)
            if mean:
                best = max(best, mean)
    return best


def chosen_horizon(t_simulation, *graphs: dict) -> tuple[Optional[float], bool]:
    """``(window, capped)`` for a simulation window the user chose.

    ``window`` is None when ``t_simulation`` isn't a finite positive number
    (the default window applies). Otherwise it is kept up to
    :data:`_AVAIL_MAX_HORIZON_FACTOR` times the longer of the diagrams'
    default window (:func:`_availability_horizon`) and their longest mean
    block life — a thousand lifetimes covers any steady state or ownership
    period — and capped there (``capped`` true; results report it as a
    shortened window)."""
    try:
        t = float(t_simulation)
    except (TypeError, ValueError):
        return None, False
    if not np.isfinite(t) or t <= 0:
        return None, False
    reference = max((max(_availability_horizon(g), _life_scale(g)) for g in graphs), default=0.0)
    cap = _AVAIL_MAX_HORIZON_FACTOR * reference
    if cap > 0 and t > cap:
        return float(cap), True
    return t, False


def _run_to_precision(rbd, t_sim: float, overrides: dict, batch: int, max_n: int,
                      tolerance: float, expect_downtime: bool, seed: int = _AVAIL_SEED):
    """``(result, antithetic)`` of a run to ``tolerance`` on the window's mean
    availability. RePyability stops as soon as the interval is narrow enough,
    and one batch that saw no system downtime at all has a zero-width
    interval — for a system that does go down that is a lack of evidence, not
    precision, so the run is then repeated at ``max_n``."""
    kwargs = {"confidence": _AVAIL_STOP_CONFIDENCE}
    if max_n > batch:
        kwargs.update(tolerance=tolerance, max_samples=max_n)
    res, antithetic = _simulate(rbd, t_sim, overrides, batch, seed=seed, **kwargs)
    if (expect_downtime and max_n > getattr(res, "n_simulations", max_n)
            and not float(getattr(res, "system_downtime", 1.0) or 0.0) > 0.0):
        res, antithetic = _simulate(rbd, t_sim, overrides, max_n, seed=seed)
    return res, antithetic


def _quick_simulation(rbd, t_sim: float, overrides: dict, time_budget_s: float,
                      max_replications: Optional[int], seed: int = _AVAIL_SEED, **kwargs):
    """``(result, antithetic, blocks)`` of a time-capped availability run
    (#147): a pilot block of :data:`_QUICK_BLOCK` replications is timed, then
    one run of as many whole blocks as the rest of ``time_budget_s`` pays for,
    capped at ``max_replications`` (the pilot alone when that is one or none).

    Since RePyability 0.12 simulation ``r`` of a seeded run draws the same
    numbers however many simulations the run has, so the result is exactly
    :func:`_simulate`'s fixed run of its ``n_simulations`` (the in-process and
    compute paths agree for a seed, whatever the machine), and its first
    block is the pilot. Plain simulations, as every run here
    (:func:`_simulate`); ``rbd.shards`` / ``availability_from_chunks`` would
    save the pilot's rework but apply the default (exact) means. ``kwargs`` go to each run
    (:func:`_simulate`), a ``demand``, say."""
    cap = _even(max_replications) if max_replications else None
    block = _QUICK_BLOCK if cap is None else min(_QUICK_BLOCK, cap)
    start = _limits._clock()
    res, antithetic = _simulate(rbd, t_sim, overrides, block, seed=seed, **kwargs)
    elapsed = max(_limits._clock() - start, 1e-9)
    # Whole blocks that fit what is left of the budget (the rerun repeats the
    # pilot's block, so the run takes about the budget in all), then the cap.
    n = block * max(int((float(time_budget_s) - elapsed) // elapsed), 1)
    if cap is not None:
        n = min(n, cap)
    if n > block:
        res, antithetic = _simulate(rbd, t_sim, overrides, n, seed=seed, **kwargs)
    return res, antithetic, -(-n // block)


def _precision(res, tolerance: float, antithetic: bool, max_n: Optional[int],
               expect_downtime: bool) -> Optional[dict]:
    """How precisely the simulation pinned down the window's mean availability:
    its confidence interval, the target it was run to, and whether it got
    there (``max_n`` is None for a fixed replication count)."""
    try:
        ci = res.mean_availability_interval(_AVAIL_CONFIDENCE)
    except Exception:  # noqa: BLE001 - a result without per-run up times
        left_out("rbd_analysis.simulation._precision")
        return None
    se = _f(ci.standard_error)
    # z·SE, unclipped: the interval is clipped to [0, 1], its precision isn't.
    half = None if se is None else _z(_AVAIL_CONFIDENCE) * se
    # Reached on the stopping rule's own (95%) interval, the one the run was made to.
    reached = se is not None and _z(_AVAIL_STOP_CONFIDENCE) * se <= tolerance and (se > 0.0 or not expect_downtime)
    return {
        "window_availability": _f(ci.estimate),
        "lower": _f(ci.lower),
        "upper": _f(ci.upper),
        "half_width": half,
        "standard_error": se,
        "confidence": _AVAIL_CONFIDENCE,
        "tolerance": tolerance,
        "reached": bool(reached),
        "n_simulations": int(res.n_simulations),
        "max_simulations": max_n,
        "antithetic": bool(antithetic),
        "mode": "fixed" if max_n is None else "tolerance",
    }


def _frozen_spec(spec):
    """The plain distribution of an inline/saved spec by its parameters in
    order, or a mixture life's surpyval mixture (#318)."""
    from backend.services import rbd_mixture

    if rbd_mixture.is_mixture(spec):
        return rbd_mixture.build(spec, "the block")
    entry = DISTRIBUTIONS[spec["distribution_id"]]
    return entry["dist"].from_params([float(p["value"]) for p in spec.get("params") or []])


def _spec_mean(spec) -> Optional[float]:
    """Mean of an inline/saved life or repair spec (``distribution_id`` +
    ``params``), or None when it can't be built without more context."""
    try:
        mean = float(np.ravel(_frozen_spec(spec).mean())[0])
    except Exception:  # noqa: BLE001 - covariate models, odd specs: skip
        left_out("rbd_analysis.simulation._spec_mean")
        return None
    return mean if np.isfinite(mean) and mean > 0 else None


def _residual_mean(spec, t: float) -> Optional[float]:
    """Mean remaining time of an inline/saved life or repair spec that has
    already lasted ``t``: ∫ₜ^∞ R(u) du / R(t). None when it can't be built
    or integrated (the caller falls back to the plain mean)."""
    if not t or t <= 0:
        return _spec_mean(spec)
    try:
        from scipy.integrate import quad

        dist = _frozen_spec(spec)

        def sf(u):
            return float(np.asarray(dist.sf(u), dtype=float).reshape(-1)[0])

        r_t = sf(t)
        if not (np.isfinite(r_t) and r_t > 0):
            return None
        with ignore_warnings(), np.errstate(all="ignore"):
            area, _ = quad(sf, t, np.inf, limit=200)
        mean = area / r_t
    except Exception:  # noqa: BLE001 - covariate models, odd specs: skip
        left_out("rbd_analysis.simulation._residual_mean")
        return None
    return mean if np.isfinite(mean) and mean > 0 else None


def _settling_time(model: dict, repair: Optional[dict], now: Optional[dict] = None) -> Optional[float]:
    """How long a component's point availability takes to settle, roughly: a
    few failure-repair cycles for a wear-out (non-exponential) life, but only a
    few repair times for an exponential one — its availability relaxes at rate
    λ + μ, however rare the failures.

    ``now`` (a canonical current-state entry, #155) measures it from the
    block's state now: a running block of age ``a`` has its remaining life
    (the mean residual life at ``a``) left to run instead of a whole one; a
    block down for ``since`` has its remaining repair to finish first."""
    if model.get("kind") == "repairable":  # a fitted repairable model (#367): one replacement cycle
        from backend.services import rbd_repairable_blocks

        mttr = _spec_mean(repair) if isinstance(repair, dict) else None
        return rbd_repairable_blocks.settling_time({"model": model}, mttr)
    life = _spec_mean(model)
    if life is None:
        return None
    mttr = _spec_mean(repair) if isinstance(repair, dict) else None
    wait = 0.0
    if now and now.get("down") and isinstance(repair, dict):
        wait = _residual_mean(repair, float(now.get("since") or 0.0)) or (mttr or 0.0)
    if model.get("distribution_id") == "exponential":
        return (wait + mttr) if mttr is not None else None
    if now and now.get("age"):
        life = _residual_mean(model, float(now["age"])) or life
    return wait + life + (mttr or 0.0)


def _repairable_settling(data: dict) -> Optional[float]:
    """A block on a fitted repairable model (#367): one replacement cycle and a repair."""
    from backend.services import rbd_repairable_blocks

    repair = data.get("repair")
    return rbd_repairable_blocks.settling_time(data, _spec_mean(repair) if isinstance(repair, dict) else None)


def _availability_horizon(graph: dict, state: Optional[dict] = None) -> float:
    """A simulation length that reaches steady state: 10× the slowest settling
    time among the components that matter — those carrying ≥1% of the largest
    downtime weight (Birnbaum importance × unavailability). A reliable block
    off in a redundant corner, or an exponential block that rarely fails, no
    longer stretches the simulation for every other block. Fallback 1000.
    Where busy repair crews let a queue build, the blocks settle over their
    lives instead (:func:`~backend.services.rbd_analysis.settled.crew_settling`).

    With a current state (As of now, #155) each block's settling time runs
    from its state now (:func:`_settling_time`), so the window is sized to
    the blocks' remaining life rather than the from-new range.
    """
    from backend.services.rbd_analysis.settled import crew_settling
    from backend.services.rbd_maintenance import horizon_floor

    # Maintenance cycles (#100): cover a few of the longest interval.
    floor = horizon_floor(graph)
    nodes = {n.get("id"): (n.get("data") or {}) for n in graph.get("nodes") or []}
    state = state or {}
    settle = {
        nid: t for nid, data in nodes.items()
        if isinstance(data.get("model"), dict)
        and (t := (_repairable_settling(data) if (data["model"].get("kind") == "repairable")
                   else _settling_time(data["model"], data.get("repair"), state.get(nid)))) is not None
    }
    if not settle:
        return max(1000.0, floor)
    keep = set(settle)
    queue = None
    try:
        # Graph only (no model resolver), so the exported script computes the
        # very same horizon; saved non-repairable models carry their parameters inline.
        rbd, _, gates, working, broken = _build_repairable_rbd(graph)
        queue = crew_settling(rbd, gates)
        probs = rbd._probabilities_with_overrides(
            rbd.node_availability(), working, broken)
        birnbaum = rbd._birnbaum_importance(probs)
        weight = {
            nid: float(np.atleast_1d(birnbaum.get(nid, 0.0))[0]) * (1.0 - float(np.atleast_1d(probs[nid])[0]))
            for nid in settle if nid in probs
        }
        top = max(weight.values(), default=0.0)
        if top > 0:
            keep = {nid for nid, w in weight.items() if w >= 0.01 * top}
    except Exception:  # noqa: BLE001 - fall back to every component
        left_out("rbd_analysis.simulation._availability_horizon")
        pass
    hi = max((settle[nid] for nid in keep), default=0.0)
    hi = max(hi, queue or 0.0)
    return max((hi * 10.0) if hi > 0 else 1000.0, floor)
