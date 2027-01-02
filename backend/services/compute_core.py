"""What the compute service runs (#146), and the self-contained requests it
runs them on.

The compute service (``backend/compute_app.py``) has no database: everything
an analysis needs travels in the request. This module builds such a request
from a builder graph on the web side, and runs one on the compute side (or
in-process). It must never import the DB layer — ``backend.db``,
``backend.services.models`` / ``rbds`` / ``access`` — and the tests check that.

What can be inlined. A repairable (availability) diagram is component blocks
— each a non-repairable model and a repair model — plus k-of-n voting gates (junctions
since RePyability 0.12), and the diagram's own settings: common-cause groups
(with their rate/probability basis), costs, repair crews, maintenance groups
and a safety function (:data:`backend.services.rbd_graph.DIAGRAM_KEYS`; every
top-level key is carried, so a new setting needs no change here). A
component's *parametric* model (distribution id + parameters, any fitted
extras) is already stored on the node, so the analysis never looks up the
saved model it came from. Its id stays on the node, never resolved (some
checks compare blocks by it, so dropping it could change a result). Models
that only exist as a re-fit of saved data — proportional-hazards /
regression (``kind: "regression"``) and non-parametric (``kind:
"nonparametric"``) models, and load-sharing groups — have no serialisable
form, and nested sub-system blocks reference other saved diagrams. A graph
with any of these is not self-contained: :func:`availability_request` returns
None and the web app runs it in-process, as before (the repairable analysis
rejects most of them anyway: a non-parametric, Kaplan–Meier block is refused
since RePyability 0.12, so the user hears it at once, not from a job).

Same seed, same result. The compute service runs exactly
:func:`rbd_analysis.analyze_availability`, the in-process path's function, on
the same image: since RePyability 0.13 every simulation's draws are a
function of the run's seed, the stream, the simulation's index and the draw
alone (counter-based), whatever the engine, so a request gives the
in-process result to the last bit. Only where a *time budget*
sizes the run (a Pro run to its precision target that the 20 s budget stops,
or a free quick run) can the count of replications differ with the
machine's speed; the result is then that of the count it reports.

Job kinds (:data:`RUNNERS`). ``availability``, and ``sensitivity`` — what
to improve (#225): a repairable diagram's levers ranked by what a step of
each gains (:mod:`backend.services.rbd_sensitivity`), when that is
numerical, over a window, simulated or large. The next failure from the
current state (#240) is not a kind of its own: the availability analysis
runs it whenever the request carries a ``state``
(:mod:`backend.services.rbd_next_failure`), so it comes back in the same
job, from the same seed. ``intervals`` (#228): a proof-test interval search
over many combinations (:mod:`backend.services.rbd_intervals`), exact. Another analysis joins by adding a request builder
here, a runner to ``RUNNERS``, and a ``KIND_…`` in
:mod:`backend.services.rbd_jobs` — e.g. the exact figures over time of a
large diagram.
"""

from __future__ import annotations

import json
import math
from typing import Any, Callable, Optional

from backend import log_facts
from backend.services import rbd_analysis, rbd_intervals, rbd_measures, rbd_sensitivity

# Node-data keys holding a life/repair model spec.
_MODEL_KEYS = ("model", "repair", "standbyModel")
# Model kinds that only exist as a re-fit of a saved model's data.
NEEDS_SAVED_MODEL = frozenset({"regression", "nonparametric", "joint"})
# Display-only node fields (React Flow), dropped from the request.
_UI_KEYS = frozenset({
    "position", "positionAbsolute", "selected", "dragging", "width", "height",
    "className", "measured", "style", "sourcePosition", "targetPosition",
    "deletable", "hidden", "zIndex",
})

# Top-level graph keys the analysis never reads (the builder's view).
_GRAPH_UI_KEYS = frozenset({"viewport", "position", "selected"})

# Request option bounds (the compute service validates what it is sent).
_MAX_SIMULATIONS = 200_000
_MAX_BUDGET_S = 120.0


class InvalidRequest(ValueError):
    """A compute request that is malformed (not a user's modelling error)."""


def _no_saved_models(model_id: str):
    """The compute path's ``resolve_model``: there is no database here."""
    raise rbd_analysis.AnalysisError(
        "This block uses a saved model that has to be re-fitted from its data, "
        "which the calculation service can't do."
    )


def needs_saved_models(graph: dict) -> list[str]:
    """Labels of the blocks that can't be inlined (see the module docstring)."""
    out = []
    for node in (graph or {}).get("nodes") or []:
        data = node.get("data") or {}
        label = data.get("label") or node.get("id")
        if node.get("type") in ("subsystem", "loadshare"):
            out.append(label)
            continue
        specs = [data.get(key) for key in _MODEL_KEYS]
        specs += [m for key in ("runningModels", "spareModels")  # standby units' own models
                  for m in (data.get(key) if isinstance(data.get(key), list) else [])]
        if any(isinstance(spec, dict) and spec.get("kind") in NEEDS_SAVED_MODEL for spec in specs):
            out.append(label)
    return out


def inline_graph(graph: dict) -> dict:
    """The analysis-relevant graph as plain JSON: nodes reduced to id/type/data
    (no layout), edges to source/target, and every diagram-level setting."""
    graph = graph or {}
    nodes = [
        {
            "id": n.get("id"),
            "type": n.get("type"),
            "data": {k: v for k, v in (n.get("data") or {}).items() if k not in _UI_KEYS},
        }
        for n in graph.get("nodes") or []
        if isinstance(n, dict)
    ]
    edges = [
        {"source": e.get("source"), "target": e.get("target")}
        for e in graph.get("edges") or []
        if isinstance(e, dict) and e.get("source") and e.get("target")
    ]
    settings = {k: v for k, v in graph.items()
                if k not in ("nodes", "edges") and k not in _GRAPH_UI_KEYS}
    out = {
        **settings,
        "nodes": nodes,
        "edges": edges,
        "unit": (graph.get("unit") or "").strip(),
        "repairable": bool(graph.get("repairable")),
        "ccf_groups": graph.get("ccf_groups") or [],
    }
    # A JSON round trip: plain types only, exactly what the queue will carry.
    return json.loads(json.dumps(out, default=str))


def availability_options(
    t_simulation: Optional[float] = None,
    n_simulations: Optional[int] = None,
    time_budget_s: Optional[float] = None,
    seed: Optional[int] = None,
    max_replications: Optional[int] = None,
    state: Optional[dict] = None,
) -> dict:
    """The options of an availability run, without the unset ones. ``state``
    is a canonical current state (``rbd_analysis.parse_current_state``)."""
    raw = {
        "t_simulation": t_simulation,
        "n_simulations": n_simulations,
        "time_budget_s": time_budget_s,
        "seed": seed,
        "max_replications": max_replications,
        "state": state or None,
    }
    return {k: v for k, v in raw.items() if v is not None}


def availability_request(graph: dict, **options) -> Optional[dict]:
    """A self-contained availability request ``{"graph", "options"}``, or None
    when the graph needs saved models the compute service can't have."""
    if needs_saved_models(graph):
        return None
    return {"graph": inline_graph(graph), "options": availability_options(**options)}


def _number(options: dict, key: str, lo: float, hi: float, integer: bool = False):
    value = options.get(key)
    if value is None:
        return None
    try:
        value = int(value) if integer else float(value)
    except (TypeError, ValueError):
        raise InvalidRequest(f"{key} must be a number.") from None
    if not math.isfinite(value) or not lo <= value <= hi:
        raise InvalidRequest(f"{key} must be between {lo:g} and {hi:g}.")
    return value


_OPTIONS = frozenset({"t_simulation", "n_simulations", "time_budget_s", "seed", "max_replications", "state"})


def _validated_options(options: Any, graph: dict) -> dict:
    if options is None:
        options = {}
    if not isinstance(options, dict):
        raise InvalidRequest("options must be an object.")
    unknown = set(options) - _OPTIONS
    if unknown:
        raise InvalidRequest(f"Unknown options: {', '.join(sorted(unknown))}.")
    out = {
        "t_simulation": _number(options, "t_simulation", 0.0, 1e300),
        "n_simulations": _number(options, "n_simulations", 1, _MAX_SIMULATIONS, integer=True),
        "time_budget_s": _number(options, "time_budget_s", 0.0, _MAX_BUDGET_S),
        # RePyability (since 0.13) takes a whole number from 0 to 2**32 - 1.
        "seed": _number(options, "seed", 0, 2**32 - 1, integer=True),
        "max_replications": _number(options, "max_replications", 1, _MAX_SIMULATIONS, integer=True),
        # Canonical already; parsing again validates it against this graph
        # (AnalysisError: the user's input, reported as such).
        "state": rbd_analysis.parse_current_state(graph, options.get("state")),
    }
    return {k: v for k, v in out.items() if v is not None}


def run_availability(request: dict) -> dict:
    """Run a self-contained availability request. Raises
    :class:`rbd_analysis.AnalysisError` for a diagram that can't be analysed
    and :class:`InvalidRequest` for a malformed request."""
    if not isinstance(request, dict) or not isinstance(request.get("graph"), dict):
        raise InvalidRequest("The request needs a graph.")
    graph = request["graph"]
    if not graph.get("repairable"):
        raise InvalidRequest("Only repairable (availability) diagrams are computed here.")
    options = _validated_options(request.get("options"), graph)
    return rbd_analysis.analyze_availability(graph, resolve_model=_no_saved_models, **options)


def sensitivity_request(graph: dict, **options) -> Optional[dict]:
    """A self-contained what-to-improve request ``{"graph", "options"}``
    (the options as :func:`rbd_sensitivity.options` validates them), or None
    when the graph needs saved models the compute service can't have."""
    if needs_saved_models(graph):
        return None
    return {"graph": inline_graph(graph), "options": rbd_sensitivity.options(**options)}


_SENSITIVITY_OPTIONS = frozenset({"window", "step", "rank_by", "order", "costs", "n_simulations", "seed", "limits"})


def run_sensitivity(request: dict) -> dict:
    """Run a self-contained what-to-improve request (#225): the levers ranked,
    simulated where there is no exact or numerical route (the web app queues
    that only for a user entitled to the simulation)."""
    if not isinstance(request, dict) or not isinstance(request.get("graph"), dict):
        raise InvalidRequest("The request needs a graph.")
    graph = request["graph"]
    if not graph.get("repairable"):
        raise InvalidRequest("Only repairable (availability) diagrams are computed here.")
    options = request.get("options") or {}
    if not isinstance(options, dict):
        raise InvalidRequest("options must be an object.")
    unknown = set(options) - _SENSITIVITY_OPTIONS
    if unknown:
        raise InvalidRequest(f"Unknown options: {', '.join(sorted(unknown))}.")
    # Validated again here (AnalysisError: the user's input, reported as such).
    checked = rbd_sensitivity.options(**options)
    return rbd_sensitivity.analyze_sensitivity(graph, resolve_model=_no_saved_models, simulate=True, **checked)


def intervals_request(graph: dict, **options) -> Optional[dict]:
    """A self-contained interval-optimisation request ``{"graph",
    "options"}`` (#228; the options as :func:`rbd_intervals.options`
    validates them), or None when the graph needs saved models the compute
    service can't have."""
    if needs_saved_models(graph):
        return None
    return {"graph": inline_graph(graph), "options": rbd_intervals.options(**options)}


_INTERVAL_OPTIONS = frozenset({"schedule", "blocks", "min_availability", "max_cost_rate", "max_pfd", "target_sil",
                               "allowed", "stagger", "assume_unlimited_crews"})


def run_intervals(request: dict) -> dict:
    """Run a self-contained interval-optimisation request (#228): a proof-test
    search over many combinations (exact, deterministic: the in-process
    answer)."""
    if not isinstance(request, dict) or not isinstance(request.get("graph"), dict):
        raise InvalidRequest("The request needs a graph.")
    graph = request["graph"]
    if not graph.get("repairable"):
        raise InvalidRequest("Only repairable (availability) diagrams are computed here.")
    options = request.get("options") or {}
    if not isinstance(options, dict):
        raise InvalidRequest("options must be an object.")
    unknown = set(options) - _INTERVAL_OPTIONS
    if unknown:
        raise InvalidRequest(f"Unknown options: {', '.join(sorted(unknown))}.")
    return rbd_intervals.optimise(graph, resolve_model=_no_saved_models, **options)


def measures_request(graph: dict, fits: dict, fixed: list, **options) -> Optional[dict]:
    """A self-contained request for one of what to improve's other measures
    (#225, #325): ``{"graph", "options", "fits", "fixed"}``, the saved
    models' fits (their parameters and covariance) inlined, as there is no
    database here; or None when the graph needs saved models re-fitted."""
    if needs_saved_models(graph):
        return None
    return {"graph": inline_graph(graph), "options": rbd_measures.options(**options),
            "fits": json.loads(json.dumps(fits or {}, default=float)), "fixed": list(fixed or [])}


def run_measures(request: dict) -> dict:
    """Run a self-contained measures request (#225): the uncertainty's Sobol
    indices or its figures over time over draws, or another measure."""
    if not isinstance(request, dict) or not isinstance(request.get("graph"), dict):
        raise InvalidRequest("The request needs a graph.")
    graph = request["graph"]
    if not graph.get("repairable"):
        raise InvalidRequest("Only repairable (availability) diagrams are computed here.")
    options = request.get("options") or {}
    fits = request.get("fits") or {}
    if not isinstance(options, dict) or not isinstance(fits, dict):
        raise InvalidRequest("options and fits must be objects.")
    checked = rbd_measures.options(**options)
    return rbd_measures.analyze_measure(graph, resolve_model=_no_saved_models, fits=fits,
                                        fixed=request.get("fixed") or [], **checked)


def _wire_array(values) -> list:
    """An array as JSON: nested lists, a non-finite value as null."""
    def cell(v):
        v = float(v)
        return v if math.isfinite(v) else None
    import numpy as np

    arr = np.asarray(values, dtype=float)
    if arr.ndim == 1:
        return [cell(v) for v in arr]
    return [[cell(v) for v in row] for row in arr]


def alt_bounds_request(inputs: dict, *, distribution_id: str, life_model_id: str, use_stress: list,
                       confidence: float, mission_time: Optional[float], t_max: Optional[float],
                       n_boot: int, seed: int) -> dict:
    """A self-contained ALT bootstrap-bounds request (#231): the fit's data
    (``backend.alt.build_inputs``), the model it is refitted as, and the
    bounds wanted. The bootstrap (hundreds of refits) is the only bound
    method slow enough to queue; it takes exact and right-censored data, so
    the times here are one per row."""
    data = {"x": _wire_array(inputs["x"]), "Z": _wire_array(inputs["Z"])}
    for key in ("c", "n"):
        if inputs.get(key) is not None:
            data[key] = [int(v) for v in inputs[key]]
    if inputs.get("t") is not None:
        data["t"] = _wire_array(inputs["t"])  # null = untruncated on that side
    return {
        "data": data,
        "distribution_id": distribution_id,
        "life_model_id": life_model_id,
        "options": {
            "use_stress": [float(v) for v in use_stress],
            "method": "bootstrap",
            "confidence": float(confidence),
            "mission_time": None if mission_time is None else float(mission_time),
            "t_max": None if t_max is None else float(t_max),
            "n_boot": int(n_boot),
            "seed": int(seed),
        },
    }


def run_alt_bounds(request: dict) -> dict:
    """Refit the ALT model of a :func:`alt_bounds_request` and return its
    use-level bounds (:func:`backend.alt.use_level_bounds`). The same
    function runs in-process, so a seed gives the same bounds either way."""
    import numpy as np

    from backend import alt
    from backend.fitting import FitError

    if not isinstance(request, dict) or not isinstance(request.get("data"), dict):
        raise InvalidRequest("The request needs the fit's data.")
    data, opts = request["data"], request.get("options") or {}
    if not isinstance(opts, dict):
        raise InvalidRequest("options must be an object.")
    try:
        inputs = {"x": np.asarray(data["x"], dtype=float), "Z": np.atleast_2d(np.asarray(data["Z"], dtype=float))}
        for key in ("c", "n"):
            if data.get(key) is not None:
                inputs[key] = np.asarray(data[key], dtype=int)
        if data.get("t") is not None:
            t = np.asarray([[np.nan if v is None else v for v in row] for row in data["t"]], dtype=float)
            t[:, 0] = np.where(np.isnan(t[:, 0]), -np.inf, t[:, 0])
            t[:, 1] = np.where(np.isnan(t[:, 1]), np.inf, t[:, 1])
            inputs["t"] = t
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidRequest(f"Malformed data: {exc}") from exc
    try:
        model = alt.refit(inputs, request.get("distribution_id"), request.get("life_model_id"))
        return alt.use_level_bounds(
            model, opts.get("use_stress") or [], request.get("life_model_id"),
            method=opts.get("method", "bootstrap"), confidence=opts.get("confidence", alt.DEFAULT_CONFIDENCE),
            mission_time=opts.get("mission_time"), t_max=opts.get("t_max"),
            n_boot=opts.get("n_boot", alt.DEFAULT_N_BOOT), seed=opts.get("seed", alt.BOOTSTRAP_SEED))
    except FitError as exc:
        raise rbd_analysis.AnalysisError(str(exc)) from exc


def run_test_precision(request: dict) -> dict:
    """Simulate a planned life or accelerated test (a request from
    :func:`backend.services.test_planning.simulation_request`)."""
    from backend.services import test_planning
    from backend.services.strategy import StrategyError

    try:
        return test_planning.simulate_precision(request)
    except StrategyError as exc:
        raise InvalidRequest(str(exc)) from exc


def calendar_request(inputs: dict) -> dict:
    """A self-contained calendar-replacement request (Strategy › Replacement,
    shutdown calendar, sampled): the model's distribution and parameters, the
    shuts as dates and prices, and the options, exactly the keyword arguments
    of :func:`strategy_calendar.calendar_replacement`."""
    return json.loads(json.dumps({k: inputs.get(k) for k in _CALENDAR_KEYS}, default=str))


_CALENDAR_KEYS = ("distribution_id", "params", "extras", "unit", "today", "opportunities", "failure_cost",
                  "anytime_cost", "max_age", "method", "mc_samples", "seed", "horizon_months", "hours_per_day",
                  "clock")


def run_calendar(request: dict) -> dict:
    """Run a self-contained calendar-replacement request: the sampled cost
    rate over a long calendar cycle (the exact methods answer on the web)."""
    from backend.services import strategy_calendar
    from backend.services.strategy import StrategyError

    if not isinstance(request, dict):
        raise InvalidRequest("The request must be an object.")
    unknown = set(request) - set(_CALENDAR_KEYS)
    if unknown:
        raise InvalidRequest(f"Unknown fields: {', '.join(sorted(unknown))}.")
    args = {k: request.get(k) for k in _CALENDAR_KEYS if k not in ("distribution_id", "params")}
    try:
        return strategy_calendar.calendar_replacement(request.get("distribution_id"), request.get("params") or [],
                                                      **args)
    except StrategyError as exc:
        raise rbd_analysis.AnalysisError(str(exc)) from exc


def run_joint_fit(request: dict) -> dict:
    """Fit a condition-based (joint) model of a :func:`backend.joint.fit_request`
    and return the model, its results and its running units' inputs. The
    same function runs in-process when no queue is configured."""
    from backend import joint
    from backend.fitting import FitError

    if not isinstance(request, dict) or not isinstance(request.get("items"), list):
        raise InvalidRequest("The request needs the units.")
    try:
        return joint.run_fit(request)
    except FitError as exc:
        raise rbd_analysis.AnalysisError(str(exc)) from exc


# What the compute service runs, by job kind. A new analysis adds its runner
# here; the web side adds a request builder above and a KIND_ in rbd_jobs.
# (#240's next failure rides in ``availability`` when a state is given.)
RUNNERS: dict[str, Callable[[dict], dict]] = {
    "availability": run_availability,
    "sensitivity": run_sensitivity,
    "intervals": run_intervals,
    # ALT bootstrap confidence bounds at a use stress (#231).
    "alt_bounds": run_alt_bounds,
    # What to improve's other measures (#225): heavy uncertainty runs.
    "measures": run_measures,
    # Test planning: a life or accelerated test plan checked by simulation.
    "test_precision": run_test_precision,
    # Replacement over a shutdown calendar, sampled over a long cycle (Pro).
    "calendar_replacement": run_calendar,
    # A condition-based (joint) model's fit: 8-40 s for a real fleet.
    "joint_fit": run_joint_fit,
}
KINDS = tuple(RUNNERS)


def to_wire(result: dict) -> dict:
    """A result as it crosses the wire: plain JSON types only (no numpy
    scalars), exactly what the callback carries and the job stores."""
    return json.loads(json.dumps(result, default=float))


@log_facts.logged("calculation", log_facts.calculation_facts)
def run(kind: str, request: dict) -> dict:
    """Run one compute request of ``kind`` and return its JSON-able result."""
    runner = RUNNERS.get(kind)
    if runner is None:
        raise InvalidRequest(f"Unknown kind {kind!r}.")
    return to_wire(runner(request))
