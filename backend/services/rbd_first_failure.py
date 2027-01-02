"""A repairable diagram's reliability: the time to its first system failure,
from new or from the blocks' states now.

The question: "how long until the system first goes down, and what is the
chance it runs a chosen time without a stoppage?" It isn't the availability
(the chance it is up *at* a time, repairs before it included): a block of a
redundant pair can fail and be repaired while its partner keeps the system up,
so a repaired pair lasts longer to its first failure than the same pair
without repairs.

RePyability (``first_failure_sf``, ``mean_time_to_first_failure``) works it
out three ways, and the result says which (``first_failure.method``):

- **A series structure** (every block alone stops the system): no repair can
  come before the first stoppage, so the answer *is* the non-repairable
  diagram's for the same lives. It is that analysis, run on the same diagram
  (:func:`rbd_analysis.analyze`), so it has everything the non-repairable tab
  has: the confidence band, B-lives, design life, importance and cut sets.
- **Exponential lives and repairs** (any redundancy, any repair crews): the
  Markov chain of the blocks' states with the system-down states absorbing,
  exact. B-lives and the design life are solved on that exact curve; the band
  comes from draws of the fitted blocks' parameters (lives and repairs), each
  draw worked out exactly.
- **Everything else** (wear-out lives in a redundant structure, standby
  groups, planned work, common-cause groups): simulated, from the histories'
  first failures (the "next failure" simulation, from new or from now). A
  simulation is Pro; without Pro the app runs the free quick one.

From today's ages: each block starts at its age now, or *in a repair* that has
run so long already (RePyability's ``NodeState(alive=False, down_for=...)``),
so a redundant block under repair now is a different start from one working.
In a series a block down now means the system is down now: the chance of no
stoppage is 0.

A block's chance of starting on demand (:mod:`.rbd_start_chance`) counts once,
at the window's start, as it does for the availability: a block that doesn't
start is down from 0, so the system's chance of no stoppage, its mean time to
the first failure and its B-lives are mixed over the start states (a start
state whose failed starts take the system down has its first failure at 0). In
a series every failed start stops the system, so the non-repairable analysis
takes each start as a one-shot block in series with its block (the chance it
starts on its one demand), which keeps every figure exact, the band included.
"""

from __future__ import annotations

from typing import Any, Callable, Optional

import numpy as np

from backend.optional import noted
from backend.services import rbd_analysis as ra
from backend.services import repy_compat
from backend.warn_capture import ignore_warnings

#: How each answer is reached, in the result's ``first_failure.method``.
SERIES, MARKOV, SIMULATED = "series", "markov", "simulated"

#: Draws of the fitted blocks' parameters for the band on the exact (Markov) answer.
BAND_DRAWS = 200
BAND_SEED = 20261
#: Points on the long grid the per-draw lives are read off.
LIFE_POINTS = 600

#: Why a simulated answer carries no band from the fitted blocks.
SIMULATED_BAND_NOTE = ("No bounds from the fitted blocks: this answer is simulated, so only its mean carries a "
                       "range, the simulation's own sampling range.")

#: The words beside an answer, by method.
METHOD_WORDS = {
    SERIES: ("Exact. In series every block alone stops the system, so no repair comes before the first "
             "stoppage: this is the non-repairable answer for the same lives."),
    MARKOV: ("Exact, from the Markov chain of the blocks' states (exponential lives and repairs): repairs of "
             "redundant blocks count."),
    SIMULATED: "Simulated: each history's first system failure, repairs of redundant blocks counted.",
}


#: Why a redundant diagram with pinned blocks has no time to the first failure.
PINNED_MESSAGE = ("Blocks pinned working or failed aren't covered by the time to the first system failure of a "
                  "redundant diagram: unpin them to work it out.")


class NeedsSimulation(ra.AnalysisError):
    """There's no exact route for this diagram's first failure: only the simulation gives it."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _nonrepairable_state(state: Optional[dict]) -> Optional[dict]:
    """A repairable current state in the non-repairable form: a block down now has failed (for the
    first failure, it already has), an aged one keeps its age."""
    if not state:
        return None
    out = {}
    for nid, spec in state.items():
        if spec.get("down"):
            out[nid] = {"failed": True}
        elif float(spec.get("age") or 0.0) > 0:
            out[nid] = {"age": float(spec["age"])}
    return out or None


def _as_nonrepairable(graph: dict, state: Optional[dict] = None) -> dict:
    """The diagram as non-repairable; a block whose unit now is judged by a condition and life model
    is that unit, already as of now (until its first failure, all that counts here)."""
    joint = {nid: spec["joint"] for nid, spec in (state or {}).items() if isinstance(spec, dict) and "joint" in spec}
    if not joint:
        return {**graph, "repairable": False}
    nodes = [{**n, "data": {**(n.get("data") or {}), "model": joint[n.get("id")]}} if n.get("id") in joint else n
             for n in graph.get("nodes") or []]
    return {**graph, "nodes": nodes, "repairable": False}


def _shown_state(state: Optional[dict]) -> Optional[dict]:
    """The state as the page says it: ``{"down": true, "since": …}`` or ``{"age": …}``."""
    if not state:
        return None
    return {nid: ({"down": True, "since": float(v.get("since") or 0.0)} if v.get("down")
                  else {"joint": v["joint"]} if "joint" in v
                  else {"age": float(v.get("age") or 0.0)}) for nid, v in state.items()}


def _invert(sf: Callable[[float], float], target: float, start: float) -> Optional[float]:
    """The time ``sf`` falls to ``target`` (None when it never does within 1e6 × ``start``)."""
    from scipy.optimize import brentq

    if sf(0.0) <= target:
        return 0.0
    hi = max(float(start), 1e-12)
    for _ in range(60):
        if sf(hi) <= target:
            break
        hi *= 2.0
    else:
        return None
    return float(brentq(lambda t: sf(t) - target, 0.0, hi, xtol=1e-10 * hi, rtol=1e-12))


def _design_life(sf, target: float, start: float, now: bool) -> dict:
    out: dict = {"target": target, "time": None, "from": "now" if now else "new"}
    r0 = sf(0.0)
    if r0 < target:
        where = "now" if now else "from new"
        out["message"] = f"The chance of no stoppage is already below {target * 100:.4g}% {where} ({r0 * 100:.4g}%)."
        return out
    t = _invert(sf, target, start)
    if t is None:
        out["message"] = f"The chance of no stoppage never falls to {target * 100:.4g}%."
    out["time"] = t
    return out


def _auto_end(sf_at: Callable[[np.ndarray], np.ndarray], scale: float) -> float:
    """An axis end where the chance of no stoppage has fallen to about 1%."""
    probe = scale * np.geomspace(1e-2, 1e4, 120)
    vals = sf_at(probe)
    below = np.nonzero(vals <= 0.01)[0]
    return float(probe[below[0]]) if below.size else float(probe[-1])


def first_failure(graph: dict, *, resolve_subsystem=None, resolve_model=None, covariates=None,
                  t_max: Optional[float] = None, band: Optional[dict] = None, current_state=None,
                  target_reliability: Optional[float] = None, evaluate_at: Optional[float] = None,
                  at_times=None, simulation: Optional[dict] = None) -> dict:
    """The reliability (time to the first system failure) of a repairable ``graph``, in the
    non-repairable result's shape (``time``, ``system.sf``, ``mttf``, ``blife``, ``design_life``,
    ``band``, ``nodes``, ``structure``) so the page shows it with the same view, plus
    ``kind: "first_failure"`` and ``first_failure`` (method, words, what a state now assumes).

    ``current_state`` is the repairable form (``{id: {"down": true, "since": …} | {"age": …}}``).
    ``simulation`` (``{"budget": seconds, "max_n": histories, "quick": bool}``) lets a diagram with
    no exact route be simulated; None raises :class:`NeedsSimulation` for it instead."""
    from backend.services import rbd_repairable_expand
    graph = rbd_repairable_expand.expand(graph, resolve_model, resolve_subsystem)  # sub-system and n-identical blocks
    if not graph.get("repairable"):
        raise ra.AnalysisError("The time to the first system failure is for repairable diagrams; a non-repairable "
                               "diagram's reliability already is it.")
    state = ra.parse_current_state(graph, current_state)
    target = ra.parse_target(target_reliability)
    asked_at = ra.parse_evaluate_at(evaluate_at)
    with ra.in_unit(graph.get("unit")):
        rbd, labels, gate_ids, working, broken = ra._build_repairable_rbd(graph, resolve_model, state=state)
        series = repy_compat.first_failure_is_series(rbd)
        route = rbd.analysis_routes().get("first_failure_sf")
        # RePyability's reason in the app's words: the blocks' labels, without its own Python call.
        reason = ra._stoppage_reason(ra.route_reason(route), labels) if route is not None else None
        exact = series or (route is not None and route.route in ra._OVER_TIME_OK)
        held = ra.first_failure_held(rbd, labels) if exact and not series else None
        if held:
            exact, reason = False, held
        if (working or broken) and not series:
            raise ra.AnalysisError(PINNED_MESSAGE)
        if series:
            return _series(_with_start_shots(graph, state), state, resolve_subsystem, resolve_model, covariates, t_max, band, target,
                           evaluate_at, at_times)
        if not exact:
            if simulation is None:
                raise NeedsSimulation(reason or "RePyability has no exact route for it.")
            rbd = ra._start_mixed(rbd, graph, state, labels, resolve_model)
            return _simulated(graph, rbd, labels, state, resolve_subsystem, resolve_model, covariates, t_max,
                              target, asked_at, at_times, simulation, reason, band)
        rbd = ra._start_mixed(rbd, graph, state, labels, resolve_model)
        return _markov(graph, rbd, labels, state, resolve_subsystem, resolve_model, covariates, t_max, band,
                       target, asked_at, at_times)


#: The label of the one-shot block that stands for a block's start in a series.
START_LABEL = "{label}: starts on demand"


def _with_start_shots(graph: dict, state: Optional[dict]) -> dict:
    """A series ``graph`` with each block's chance of starting (where it counts: not pinned, not down
    now) as a one-shot block in series with it, demanded once: the chance of no stoppage from the
    window's start is then that chance times the rest, exactly as the start states mix."""
    from backend.services import rbd_start_chance

    try:
        found = [b for b in rbd_start_chance.blocks(graph)
                 if not b["pinned"] and not ((state or {}).get(b["id"]) or {}).get("down")]
    except rbd_start_chance.StartChanceError as exc:
        raise ra.AnalysisError(str(exc)) from exc
    if not found:
        return graph
    nodes = list(graph.get("nodes") or [])
    edges = list(graph.get("edges") or [])
    for b in found:
        shot = f"{b['id']}__start"
        nodes.append({"id": shot, "type": "component", "data": {
            "label": START_LABEL.format(label=b["label"]),
            "model": {"kind": "per_demand", "source": "params", "reliability": b["chance"], "demands": 1}}})
        edges = [{**e, "source": shot} if e.get("source") == b["id"] else e for e in edges]
        edges.append({"id": f"{shot}__edge", "source": b["id"], "target": shot})
    return {**graph, "nodes": nodes, "edges": edges}


def _series(graph, state, resolve_subsystem, resolve_model, covariates, t_max, band, target, evaluate_at,
            at_times) -> dict:
    """In series, no repair comes before the first stoppage: the non-repairable analysis itself."""
    result = ra.analyze(
        _as_nonrepairable(graph, state), resolve_subsystem=resolve_subsystem, t_max=t_max, covariates=covariates,
        resolve_model=resolve_model, at_times=at_times, band=band, current_state=_nonrepairable_state(state),
        target_reliability=target, evaluate_at=evaluate_at)
    if state:
        result["current_state"] = _shown_state(state)
        result.setdefault("reliability_now", 1.0)
    return _finish(result, SERIES, state, graph=graph)


def _base(graph, state, resolve_subsystem, resolve_model, covariates, hi: float, asked_at) -> dict:
    """The non-repairable analysis of the same diagram over ``0..hi``, for what the first failure shares
    with it: the time grid, each block's own life curve and the path and cut sets. ``None`` where the
    diagram has blocks the non-repairable analysis doesn't take (a standby group with repairs, say)."""
    try:
        return ra.analyze(_as_nonrepairable(graph, state), resolve_subsystem=resolve_subsystem, t_max=hi,
                          covariates=covariates, resolve_model=resolve_model,
                          current_state=_nonrepairable_state(state), evaluate_at=asked_at)
    except Exception:  # noqa: BLE001 - the answer stands without the blocks' own curves
        noted("services.rbd_first_failure._base")
        return None


def _shell(base: Optional[dict], graph: dict, grid: np.ndarray, state: Optional[dict]) -> dict:
    """The parts of the result the first failure shares with the non-repairable view."""
    if base is not None and len(base.get("time") or []) == len(grid):
        # Every block's own curve, as the non-repairable view shows them (a block down now as failed).
        nodes = base.get("nodes") or []
        structure = base.get("structure")
        warnings = base.get("warnings")
        conversions = base.get("unit_conversions")
    else:
        nodes, structure, warnings, conversions = [], None, None, None
    out: dict = {
        "unit": (graph.get("unit") or "").strip(),
        "time": grid.tolist(),
        "nodes": nodes,
        "importance": {},
        "structure": structure,
        "ccf": None,
        "conditional_age": 0.0,
        "repyability_version": ra._repyability_version(),
    }
    if warnings:
        out["warnings"] = warnings
    if conversions:
        out["unit_conversions"] = conversions
    return out


def _grid_for(hi: float, asked_at: Optional[float]) -> np.ndarray:
    """The grid over ``0..hi`` with the answer's time on it (as the non-repairable analysis makes it,
    so ``_shell`` can take that analysis' block curves)."""
    from backend.services.rbd_analysis.time_grid import with_answer_time

    return with_answer_time(np.linspace(0.0, hi, ra._GRID_POINTS), asked_at)[0]


def _markov(graph, rbd, labels, state, resolve_subsystem, resolve_model, covariates, t_max, band, target,
            asked_at, at_times) -> dict:
    node_states = ra._node_states(state, labels, resolve_model)
    kw = {"state": node_states} if node_states else {}

    def sf_at(t) -> np.ndarray:
        with ignore_warnings(RuntimeWarning), np.errstate(all="ignore"):
            v = np.asarray(rbd.first_failure_sf(np.asarray(t, dtype=float), **kw), dtype=float)
        return np.clip(np.nan_to_num(v), 0.0, 1.0)

    def sf1(t: float) -> float:
        return float(sf_at(np.array([float(t)]))[0])

    with ignore_warnings(RuntimeWarning), np.errstate(all="ignore"):
        mttf = ra._f(rbd.mean_time_to_first_failure(**kw))
    scale = mttf if mttf and mttf > 0 else 1.0
    if t_max is not None and np.isfinite(t_max) and t_max > 0:
        hi = float(t_max)
    else:
        hi = _auto_end(sf_at, scale)
        if asked_at is not None and asked_at > hi:
            hi = asked_at * 1.1
    grid = _grid_for(hi, asked_at)
    base = _base(graph, state, resolve_subsystem, resolve_model, covariates, hi, asked_at)
    if base is not None and asked_at is not None:
        grid = np.asarray(base.get("time") or grid, dtype=float)
    sf = sf_at(grid)
    result = _shell(base, graph, grid, state)
    result.update({
        "system": {"sf": ra._clean(sf), "ff": ra._clean(1.0 - sf)},
        "mttf": mttf,
        "blife": {"b10": _invert(sf1, 0.9, scale), "b50": _invert(sf1, 0.5, scale)},
    })
    if at_times is not None and len(at_times):
        at_t = np.asarray([float(v) for v in at_times], dtype=float)
        result["at"] = {"t": at_t.tolist(), "sf": ra._clean(sf_at(at_t))}
    if state:
        result["current_state"] = _shown_state(state)
        result["reliability_now"] = sf1(0.0)
        result["mean_residual_life"] = {"value": mttf, "method": "exact"}
    if target is not None:
        result["design_life"] = _design_life(sf1, target, scale, bool(state))
    if band is not None:
        result["band"] = _markov_band(graph, rbd, labels, state, resolve_model, grid, band, target, mttf or 1.0)
    return _finish(result, MARKOV, state, graph=graph)


# -- the band on the exact (Markov) answer --------------------------------------------------------------------

def _drawn_graphs(graph: dict, resolve_model, n: int):
    """``(graphs, uncertain, fixed, kind)``: ``n`` copies of ``graph`` with each block's saved, fitted life and
    repair models replaced by one draw of their parameters (blocks sharing a saved model share its draw), and
    which blocks carried uncertainty and which stayed fixed (and why)."""
    from backend.services import rbd_uncertainty as ru
    from repyability.rbd.uncertainty import band as band_kind

    collector = ru._Collector(resolve_model, n, BAND_SEED)
    swaps: dict[str, dict[str, Any]] = {}
    uncertain, fixed = [], []
    for node in graph.get("nodes") or []:
        if node.get("type") != "component":
            continue
        data = node.get("data") or {}
        if data.get("state") in ("working", "failed"):
            continue
        label = data.get("label") or node.get("id")
        found: dict[str, Any] = {}
        reasons: list[str] = []
        for slot in ("model", "repair"):
            model = data.get(slot)
            if not isinstance(model, dict):
                continue
            model_id = ru._saved_id(model)
            if model_id is None:
                reasons.append(ru._HAND_ENTERED)
                continue
            got = collector.draws(model_id, label)
            if not isinstance(got, ru._SavedDraws) or got.two_clock:
                reasons.append(got if isinstance(got, str) else ru._UNREADABLE)
            elif got.kind != ru.CREDIBLE and not ru._matches(model, got.live):
                reasons.append(ru._STALE)
            else:
                found[slot] = got
        if not found:
            fixed.append({"id": node.get("id"), "label": label, "reason": reasons[0] if reasons else ru._HAND_ENTERED})
            continue
        swaps[node.get("id")] = found
        entry = {"id": node.get("id"), "label": label,
                 "models": sorted({(data[s].get("name") or "saved model") for s in found}),
                 "model_ids": sorted({d.model_id for d in found.values()}),
                 "kind": band_kind(d.kind for d in found.values())}
        if reasons:
            entry["partly_fixed"] = reasons[0]
        uncertain.append(entry)
    graphs = []
    if swaps:
        for i in range(n):
            nodes = []
            for node in graph.get("nodes") or []:
                found = swaps.get(node.get("id"))
                if not found:
                    nodes.append(node)
                    continue
                data = dict(node.get("data") or {})
                for slot, saved in found.items():
                    data[slot] = ru._drawn_model(data[slot], saved.params[i],
                                                 saved.extras[i] if saved.extras else None)
                nodes.append({**node, "data": data})
            graphs.append({**graph, "nodes": nodes})
    kind = band_kind(u["kind"] for u in uncertain) if uncertain else ru.CONFIDENCE
    return graphs, uncertain, fixed, kind


def _markov_band(graph, rbd, labels, state, resolve_model, grid, band: dict, target, scale: float) -> dict:
    """The band on the exact answer: per draw of the fitted blocks' parameters, the chance of no stoppage over
    the grid, the mean time to the first failure, its B-lives and design life, each worked out exactly."""
    from backend.services import rbd_uncertainty as ru
    from repyability import UncertaintyResult

    try:
        level = float((band or {}).get("level") or ru.DEFAULT_LEVEL)
    except (TypeError, ValueError):
        level = ru.DEFAULT_LEVEL
    if not 0.5 <= level < 1.0:
        raise ra.AnalysisError("The confidence level must be from 50% up to (not including) 100%.")
    fractions, times = ru.parse_targets(band)
    graphs, uncertain, fixed, kind = _drawn_graphs(graph, resolve_model, BAND_DRAWS)
    out: dict = {"level": level, "kind": kind, "n_draws": len(graphs) or BAND_DRAWS, "seed": BAND_SEED,
                 "uncertain": uncertain, "fixed": fixed, "sf_lower": None, "sf_upper": None,
                 "sf_bound": None, "sf_bound_side": ru.LIFE_BOUND, "mttf": None,
                 "blife": None, **({"design_life": None} if target is not None else {})}
    if not graphs:
        return out
    node_states = ra._node_states(state, labels, resolve_model)
    kw = {"state": node_states} if node_states else {}
    life = np.linspace(0.0, max(float(grid[-1]), scale) * 8.0, LIFE_POINTS)
    at = np.asarray(times or [], dtype=float)
    every = np.concatenate([grid, life, at])
    rows, means = [], []
    with ignore_warnings(RuntimeWarning), np.errstate(all="ignore"):
        for g in graphs:
            drawn, *_ = ra._build_repairable_rbd(g, resolve_model, state=state)
            drawn = ra._start_mixed(drawn, g, state, labels, resolve_model)
            rows.append(np.clip(np.nan_to_num(np.asarray(drawn.first_failure_sf(every, **kw), dtype=float)), 0, 1))
            means.append(float(drawn.mean_time_to_first_failure(**kw)))
    samples = np.vstack(rows)
    n_grid, n_life = len(grid), len(life)
    on_grid, on_life, on_at = samples[:, :n_grid], samples[:, n_grid:n_grid + n_life], samples[:, n_grid + n_life:]
    drawn_grid = UncertaintyResult(samples=on_grid, nominal=None, n_draws=len(graphs))
    lower, upper = drawn_grid.interval(level)
    out["sf_lower"], out["sf_upper"] = ra._clean(lower), ra._clean(upper)
    # The stated chance of no stoppage gets a one-sided lower bound (the app's rule); the band stays two-sided.
    out["sf_bound"] = ru.sf_bound(drawn_grid, level)
    out["mttf"] = ru._interval(np.asarray(means), level, life=True)
    out["blife"] = {"b10": ru._interval(ru._b_lives(life, on_life, 0.10), level, life=True),
                    "b50": ru._interval(ru._b_lives(life, on_life, 0.50), level, life=True)}
    if target is not None:
        out["design_life"] = ru._interval(ru._b_lives(life, on_life, 1.0 - target), level, life=True)
    if fractions or times:
        point = rbd

        def sf1(t):
            return float(np.asarray(point.first_failure_sf(np.array([float(t)]), **kw), dtype=float)[0])

        out["targets"] = {
            "b_lives": [{"fraction": float(f), **ru._interval(ru._b_lives(life, on_life, float(f)), level, life=True),
                         "value": _invert(sf1, 1.0 - float(f), scale)} for f in fractions or []],
            "reliability": [],
        }
        if times:
            lo, hi = UncertaintyResult(samples=on_at, nominal=None, n_draws=len(graphs)).interval(level)
            bound = np.percentile(on_at, 100.0 * (1.0 - level), axis=0, method="inverted_cdf")
            out["targets"]["reliability"] = [
                {"t": float(t), "lower": ra._f(np.asarray(lo)[i]), "upper": ra._f(np.asarray(hi)[i]),
                 "bound": ra._f(np.asarray(bound)[i]), "bound_side": ru.LIFE_BOUND, "value": sf1(t)}
                for i, t in enumerate(at)]
    return out


# -- simulated --------------------------------------------------------------------------------------------------

def _simulated(graph, rbd, labels, state, resolve_subsystem, resolve_model, covariates, t_max, target, asked_at,
               at_times, simulation: dict, reason, band=None) -> dict:
    """The histories' first system failures (the next-failure simulation, from new or from now)."""
    from backend.services import rbd_next_failure as nf

    node_states = ra._node_states(state, labels, resolve_model)
    overrides = {"state": node_states} if node_states else {}
    start = float(t_max) if t_max is not None and np.isfinite(t_max) and t_max > 0 else \
        float(ra._availability_horizon(graph, state))
    with ignore_warnings(RuntimeWarning), np.errstate(all="ignore"):
        runs, antithetic, window, n, limited = nf.next_failure_simulation(
            rbd, start, overrides, max_n=int(simulation.get("max_n") or nf.NEXT_FAILURE_SIMS),
            budget=simulation.get("budget", nf.NEXT_FAILURE_TIME_BUDGET))
    times, _causes, _up = nf.first_failures(runs)
    times = np.asarray(times, dtype=float)
    # A history whose system is down now has already stopped: its first failure is now, not the one
    # after the repair (RePyability's simulated ``first_failure_sf`` reads the latter).
    times = np.where(np.asarray(_up, dtype=bool), times, 0.0)
    summary = nf.next_failure_summary(times, _causes, _up, window, antithetic, labels)
    ordered = np.sort(times)
    total = ordered.size

    def sf_at(t) -> np.ndarray:
        return 1.0 - np.searchsorted(ordered, np.asarray(t, dtype=float), side="right") / total

    def quantile(frac: float) -> Optional[float]:
        v = ordered[max(int(np.ceil(frac * total)) - 1, 0)]
        return float(v) if np.isfinite(v) else None

    if t_max is not None and np.isfinite(t_max) and t_max > 0:
        hi = float(t_max)
    else:
        hi = quantile(nf.NEXT_FAILURE_CURVE_END) or float(window)
        if asked_at is not None and asked_at > hi:
            hi = asked_at * 1.1
    base = _base(graph, state, resolve_subsystem, resolve_model, covariates, hi, asked_at)
    grid = _grid_for(hi, asked_at)
    if base is not None and asked_at is not None:
        grid = np.asarray(base.get("time") or grid, dtype=float)
    sf = sf_at(grid)
    result = _shell(base, graph, grid, state)
    mean = summary.get("mean")
    result.update({
        "system": {"sf": ra._clean(sf), "ff": ra._clean(1.0 - sf)},
        "mttf": None if summary.get("mean_is_lower_bound") else mean,
        "blife": {"b10": quantile(0.10), "b50": quantile(0.50)},
        "simulation": {
            "n_simulations": int(n), "window": float(window), "antithetic": bool(antithetic),
            "time_limited": bool(limited), "quick": bool(simulation.get("quick")),
            "mean": mean, "mean_is_lower_bound": bool(summary.get("mean_is_lower_bound")),
            "mean_lower": summary.get("mean_lower"), "mean_upper": summary.get("mean_upper"),
            "confidence": summary.get("confidence"), "failed_share": summary.get("failed_share"),
        },
    })
    if band is not None:  # asked for: why a simulated answer has none
        result.setdefault("warnings", []).append(SIMULATED_BAND_NOTE)
    if summary.get("mean_is_lower_bound") and mean:
        result.setdefault("warnings", []).append(
            f"Some simulated histories had no system failure in {window:.4g} {result['unit'] or 'time units'}: the "
            f"mean time to the first failure is at least {mean:.4g}, so it isn't shown as a value.")
    if at_times is not None and len(at_times):
        at_t = np.asarray([float(v) for v in at_times], dtype=float)
        result["at"] = {"t": at_t.tolist(), "sf": ra._clean(sf_at(at_t))}
    if state:
        result["current_state"] = _shown_state(state)
        result["reliability_now"] = float(sf_at(np.array([0.0]))[0])
        result["mean_residual_life"] = {"value": result["mttf"], "method": "simulated"}
    if target is not None:
        t = quantile(1.0 - target)
        result["design_life"] = {"target": target, "time": t, "from": "now" if state else "new",
                                 **({} if t is not None else {"message": "Not reached in the simulated window."})}
    return _finish(result, SIMULATED, state, reason=reason, graph=graph)


def _finish(result: dict, method: str, state: Optional[dict], reason: Optional[str] = None,
            graph: Optional[dict] = None) -> dict:
    down = sorted(nid for nid, v in (state or {}).items() if v.get("down"))
    if graph is not None:
        result.update(ra._start_summary(graph, state))  # the blocks' start chances, and when they count
    result["kind"] = "first_failure"
    result["first_failure"] = {
        "method": method,
        "exact": method != SIMULATED,
        "words": METHOD_WORDS[method],
        "from": "now" if state else "new",
        **({"blocks_down_now": down} if down else {}),
        **({"why_simulated": reason} if method == SIMULATED and reason else {}),
    }
    return result
