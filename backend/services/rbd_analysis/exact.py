"""Exact availability over time, from new or from the current state, and which route each figure
takes.
"""

from __future__ import annotations

import re
import time
from typing import Any, Optional

import numpy as np

from backend.services import model_units, rbd_repairable_expand, rbd_unavailability, repy_compat
from backend.method_labels import route_reason
from backend.errors import client_message
from backend.warn_capture import ignore_warnings

from backend.services.rbd_analysis.common import AnalysisError, _clean, _f
from backend.services.rbd_analysis import limits as _limits
from backend.services.rbd_analysis.limits import (  # noqa: F401  (the old path of these names)
    EXACT_AUTO_MAX_BLOCKS, EXACT_MAX_BLOCKS, EXACT_WINDOW_MEAN_MAX_BLOCKS,
)
from backend.services.rbd_analysis.planned_times import planned_work, with_planned_times
from backend.services.rbd_analysis.reasons import _with_labels
from backend.services.rbd_analysis.current_state import _node_states, _start_mixed, _start_summary
from backend.services.rbd_analysis.repairable import _build_repairable_rbd, common_cause_status
from backend.services.rbd_analysis.simulation import _availability_horizon, chosen_horizon
from backend.optional import left_out


def window_mean_exact_ok(graph: dict) -> bool:
    """Whether a simulation's window mean may be the exact (or numerical)
    one: up to :data:`EXACT_WINDOW_MEAN_MAX_BLOCKS` blocks. Above it the
    simulated mean stands — in the app and in "Download as Python" alike."""
    return count_blocks(graph) <= _limits.EXACT_WINDOW_MEAN_MAX_BLOCKS


def window_routes(rbd) -> dict:
    """``{"mission_availability": route, "expected_cost": route}`` from
    RePyability's ``analysis_routes()`` (None where it has none)."""
    try:
        routes = rbd.analysis_routes()
    except Exception:  # noqa: BLE001 - no exact window figures, then
        left_out("rbd_analysis.exact.window_routes")
        return {"mission_availability": None, "expected_cost": None}
    return {key: getattr(routes.get(key), "route", None)
            for key in ("mission_availability", "expected_cost")}


def _window_exact(rbd, graph: dict, t_sim: float, overrides: dict,
                  node_states: Optional[dict]) -> tuple[Optional[float], str]:
    """``(value, basis)``: the window's mean availability from RePyability's
    ``mission_availability`` (from the same start as the simulation) when its
    route is exact or numerical, its basis that route; otherwise
    ``(None, "simulation")``. Not for a diagram above
    :data:`EXACT_WINDOW_MEAN_MAX_BLOCKS` blocks (:func:`window_mean_exact_ok`)."""
    if not window_mean_exact_ok(graph):
        return None, "simulation"
    route = window_routes(rbd)["mission_availability"]
    if route not in _OVER_TIME_OK:
        return None, "simulation"
    state_kw = {"state": node_states} if node_states else {}
    try:
        with ignore_warnings(RuntimeWarning), np.errstate(all="ignore"):
            value = _f(rbd.mission_availability(float(t_sim), **overrides, **state_kw))
    except Exception:  # noqa: BLE001 - the simulated mean stands
        left_out("rbd_analysis.exact._window_exact")
        return None, "simulation"
    if value is None:
        return None, "simulation"
    return min(1.0, max(0.0, value)), route


# ---------------------------------------------------------------------------
# Exact availability over time (#154), from new or from the current state (#155)
# ---------------------------------------------------------------------------
# RePyability computes from each block's renewal equation, with no
# simulation, what the Monte-Carlo run estimates: the availability A(t) at
# each time (``point_availability``), its mean over a window
# (``mission_availability``), and the expected system failures, planned
# outages, downtime and cost over the window (``expected_events`` /
# ``expected_cost``). ``analysis_routes()`` says, without running anything,
# whether each is exact, numerical (deterministic, to ~1e-7), simulated or
# refused for a given diagram. These figures are free for every user; the
# simulation stays paid for what only it gives (distributions, P(no outage),
# criticality indices). Everything runs through :func:`exact_availability`,
# one call the compute service (#149) can take over.

EXACT_POINTS = 200        # evenly spaced points of the A(t) curve over the window
EXACT_EARLY_POINTS = 40   # plus log-spaced points near the start, for the early transient
# Cost grows with the blocks. Timed on RePyability 0.12 on this service's
# Cloud Run hardware (1 CPU, 2 GiB) over a 20,000 h horizon, series-parallel and
# meshed alike: 10 blocks ~2.2 s, 20 ~4.4 s, 30 ~6.0 s, 40 ~9 s, 60 ~13 s,
# 120 ~26 s for the curve + window figures. Up to EXACT_AUTO_MAX_BLOCKS they are
# computed with every Calculate; above it only on request, and above
# EXACT_MAX_BLOCKS not on this service at all. Those two and
# EXACT_WINDOW_MEAN_MAX_BLOCKS live in ``limits`` and are read there when used.

# The routes shown with the figures, in this order.
_EXACT_ROUTE_KEYS = (
    "mean_availability", "point_availability", "mission_availability",
    "expected_failures", "expected_events", "expected_cost", "first_failure_sf", "availability",
)
_OVER_TIME_OK = ("exact", "numerical")

#: Why a diagram with work at set times has no exact chance of no stoppage in the app (RePyability 0.23 can
#: follow it from date to date, which the app doesn't take yet).
DATES_HELD = ("The exact chance of no stoppage doesn't cover scheduled maintenance or tests (work at set times). "
              "The simulation gives it.")


def first_failure_held(rbd, labels: dict) -> Optional[str]:
    """Why the app leaves a first failure to the simulation although RePyability could follow it (by
    phases, or from date to date), or None where it takes RePyability's own."""
    if repy_compat.first_failure_by_phases(rbd):
        return phases_held(rbd, labels)
    return DATES_HELD if repy_compat.first_failure_by_dates(rbd) else None


def phases_held(rbd, labels: dict) -> str:
    """Why a diagram with a redundant part and a life or repair that isn't exponential has no exact
    first failure in the app, naming those blocks: RePyability 0.21 can follow it as phases, which the
    app doesn't take yet (simulated as before). The blocks may well be in series themselves."""
    names = [labels.get(n, str(n)) for n in repy_compat.not_exponential(rbd)]
    shown = ", ".join(f"“{n}”" for n in names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
    here = (f"Here part of the diagram is redundant, and the life or repair of {shown} isn't exponential."
            if names else "Here part of the diagram is redundant, and a life or repair isn't exponential.")
    return ("The exact chance needs every block in series, or every life and repair exponential. "
            f"{here} The simulation gives it.")


def count_blocks(graph: dict) -> int:
    """The blocks of a diagram — components and standby groups; voting gates,
    input and output aren't blocks: what the exact figures' cost scales with,
    and the count the rest of a result uses (#186)."""
    return sum(1 for n in (graph or {}).get("nodes") or []
               if n.get("type") not in ("input", "output", "knode"))


def exact_deferral(graph: dict, requested: bool) -> Optional[dict]:
    """None when the exact figures should be computed now; otherwise the
    ``exact`` block saying why not: ``on_request`` for a diagram above
    :data:`EXACT_AUTO_MAX_BLOCKS` blocks (unless ``requested``), and
    ``too_large`` above :data:`EXACT_MAX_BLOCKS`."""
    n = count_blocks(graph)
    if n > _limits.EXACT_MAX_BLOCKS:
        return {
            "status": "too_large", "n_blocks": n,
            "message": (
                f"This diagram has {n} blocks; the exact figures over time are computed here for up to "
                f"{_limits.EXACT_MAX_BLOCKS}. Download it as Python to compute them locally (the script makes the "
                "same calls), or run the simulation."),
        }
    if n > _limits.EXACT_AUTO_MAX_BLOCKS and not requested:
        return {
            "status": "on_request", "n_blocks": n,
            "message": (
                f"This diagram has {n} blocks, so the exact availability over time and the window figures "
                "take a while to compute (from several seconds to a minute or so): they're computed on "
                "request."),
        }
    return None


def _priced(rbd) -> bool:
    """Whether anything in a repairable diagram is priced (a running cost or
    an acquisition cost): RePyability's cost analyses refuse one that isn't."""
    return bool(getattr(rbd, "has_costs", False) or getattr(rbd, "acquisition_cost", None))


def _routes_summary(routes: dict, labels: dict, priced: bool = True) -> dict:
    """The routes of the analyses behind the availability figures: how each
    is computed (exact / numerical / simulated / refused), why, and the
    blocks that decide it. A diagram with nothing priced has no cost figure,
    so no cost route: RePyability (0.14 on) refuses its cost analyses, where
    0.13 called them exact, and a refused route would read as a figure the
    exact analysis can't give (and ask for a simulation)."""
    out = {}
    for key in _EXACT_ROUTE_KEYS:
        r = routes.get(key)
        if r is None or (key == "expected_cost" and not priced):
            continue
        out[key] = {
            "route": r.route,
            "reason": _with_labels(route_reason(r), labels),
            "blocks": [labels.get(n, str(n)) for n in r.nodes],
        }
    return out


def _availability_routes(graph: dict, with_status: bool = False, resolve_subsystem=None):
    """For the Validate panel: how a repairable diagram's long-run figures,
    figures over time and simulation are computed (route + reason), or None
    when the diagram can't be built from the graph alone (a saved model
    that needs resolving, say). ``with_status``: ``(routes, common-cause
    status, refusal)`` (:func:`common_cause_status`); ``refusal`` is
    RePyability's refusal of a common-cause group whose members aren't
    identical, in the user's words, else None."""
    try:
        graph = rbd_repairable_expand.expand(graph, resolve_subsystem=resolve_subsystem)
        rbd, labels, *_ = _build_repairable_rbd(graph)
        summary = _routes_summary(rbd.analysis_routes(), labels, _priced(rbd))
    except AnalysisError as exc:
        refusal = client_message(exc) if _is_ccf_identity_refusal(exc) else None
        return (None, None, refusal) if with_status else None
    except Exception:  # noqa: BLE001 - only a label; Calculate reports problems
        left_out("rbd_analysis.exact._availability_routes")
        return (None, None, None) if with_status else None
    routes = {
        "long_run": summary.get("mean_availability"),
        "over_time": summary.get("point_availability"),
        "window": summary.get("expected_events"),
        "simulation": summary.get("availability"),
    }
    return (routes, common_cause_status(rbd), None) if with_status else routes


def _is_ccf_identity_refusal(exc: Exception) -> bool:
    """Whether ``exc`` is RePyability refusing a common-cause group because
    its members aren't identical (the same life and repair models, compared
    exactly), raised when the diagram is built."""
    cause = getattr(exc, "__cause__", None)
    return isinstance(cause, ValueError) and str(cause).startswith(_CCF_IDENTITY_REFUSALS)


#: How RePyability's refusals of a group whose members differ begin.
_CCF_IDENTITY_REFUSALS = ("The members of a CCF group",)


def common_cause_left_out(groups: int, reason: Optional[str], safety: bool = False) -> str:
    """Why a repairable diagram's figures leave its common-cause groups out
    (#226): RePyability's reason, and what that means for the figures."""
    them = f"{groups} common-cause group{'s' if groups != 1 else ''}"
    why = (reason or "").strip()
    # "Common-cause group [“A”, “B”]: its chain needs …" — the group once.
    named = re.match(r"^Common-cause group \[(.*?)\]:\s*(.*)$", why, re.S)
    if named:
        them += f" ({named.group(1)})"
        why = named.group(2)
    if why and not why.endswith("."):
        why += "."
    why = why[:1].upper() + why[1:] if named else why
    return (f"The availability figures leave out the diagram's {them}. {why} They're optimistic by the groups' "
            "contribution" + ("; the safety function's PFDavg still takes them in where RePyability's long-run "
                              "chain covers them." if safety else "."))


#: Why a diagram with pinned blocks has no exact chance of no stoppage.
NO_STOPPAGE_PINNED = ("Blocks pinned working or failed aren't covered by the exact chance of no stoppage; "
                      "the simulation gives it.")


#: RePyability's pointer to its own simulate option, which the app's simulation stands for.
_SIMULATE_TAIL = re.compile(r"\s*Estimate it with method='simulate'.*$", re.S)


def _stoppage_reason(text: Optional[str], labels: dict) -> Optional[str]:
    """RePyability's reason for the chance of no stoppage, in the app's words, ending in a full stop."""
    if not text:
        return text
    text = _with_labels(_SIMULATE_TAIL.sub("", text), labels).strip()
    # RePyability says "The exact values do not cover …" of the first failure only; on the result it sat
    # beside exact figures (the downtime split, from maintenance_effect, is exact), so it names its figure
    # (ANA-RBD-31).
    text = re.sub(r"^The exact values do not cover\b", "The exact chance of no stoppage doesn't cover", text)
    return text if text.endswith(".") else text + "."


def no_stoppage(rbd, window: float, labels: dict, node_states: Optional[dict] = None,
                working_nodes=None, broken_nodes=None, times=None) -> dict:
    """The chance the system runs through the window with no system failure (no stoppage), with
    no simulation, from RePyability's ``first_failure_sf``, from new or from the blocks' states now.

    Repairs count: in a redundant structure a block can fail and be repaired while its partner keeps
    the system up. RePyability works it out where the model allows: a series structure (every block
    alone stops the system, so no repair comes before the first stoppage: the product of each block's
    survival from its age, any life distributions), or exponential lives and repairs (the blocks'
    Markov chain, the states the system is down in made absorbing). A block already down in a series
    makes it 0. Everything else (wear-out lives in a redundant structure, standby groups, planned
    work, common-cause groups) is refused with RePyability's reason, and only the simulation gives it.

    ``times`` (optional): also the chance at each of those times (``at``)."""
    base: dict[str, Any] = {"window": float(window), "from": "now" if node_states else "new"}
    if working_nodes or broken_nodes:
        return {**base, "status": "simulation_only", "value": None, "method": None, "reason": NO_STOPPAGE_PINNED}
    route = rbd.analysis_routes().get("first_failure_sf")
    reason = _stoppage_reason(route_reason(route), labels) if route is not None else None
    held = first_failure_held(rbd, labels) if route is not None and route.route in _OVER_TIME_OK else None
    if held:
        return {**base, "status": "simulation_only", "value": None, "method": None, "reason": held}
    if route is None or route.route not in _OVER_TIME_OK:
        return {**base, "status": "simulation_only", "value": None, "method": None,
                "reason": reason or "RePyability has no exact route for it."}
    state_kw = {"state": node_states} if node_states else {}
    try:
        with ignore_warnings(RuntimeWarning), np.errstate(all="ignore"):
            value = float(np.asarray(rbd.first_failure_sf(float(window), **state_kw), dtype=float).reshape(-1)[0])
            at = None
            if times is not None and len(times):
                ts = np.asarray([max(0.0, float(t)) for t in times], dtype=float)
                at = [_f(min(1.0, max(0.0, v)))
                      for v in np.asarray(rbd.first_failure_sf(ts, **state_kw), dtype=float).reshape(-1)]
    except NotImplementedError as exc:
        return {**base, "status": "simulation_only", "value": None, "method": None,
                "reason": _stoppage_reason(client_message(exc), labels)}
    out = {**base, "status": "ok", "value": _f(min(1.0, max(0.0, value))), "method": route.route,
           "reason": reason}
    if at is not None:
        out["at"] = at
    return out


def _exact_grid(horizon: float) -> np.ndarray:
    """The A(t) curve's times: evenly spaced over the window, plus log-spaced
    points near the start, where the curve moves fastest (a block down now
    recovers within a repair time)."""
    even = np.linspace(0.0, horizon, EXACT_POINTS)
    early = np.geomspace(horizon * 1e-4, horizon * 0.05, EXACT_EARLY_POINTS)
    return np.unique(np.concatenate([even, early]))


def availability_at_times(graph: dict, times, resolve_model=None, state: Optional[dict] = None) -> dict:
    """Availability read at the times asked about, exact (no simulation): for each ``t`` the point
    availability A(t) (the chance it's up at that moment), the mean availability over 0 to ``t``
    (the mission availability), and the expected system failures and downtime by ``t``. All from
    RePyability (``point_availability``, ``mission_availability``, ``expected_events``) for the
    diagram as the exact figures build it. ``status`` is ``simulation_only`` when RePyability has
    no exact or numerical route for one of them, and nothing is computed then."""
    graph = rbd_repairable_expand.expand(graph, resolve_model)  # sub-system and n-identical blocks
    graph, _ = model_units.convert_graph(graph)
    rbd, labels, _gates, working_nodes, broken_nodes = _build_repairable_rbd(graph, resolve_model, state=state)
    overrides = {"working_nodes": working_nodes, "broken_nodes": broken_nodes}
    node_states = _node_states(state, labels, resolve_model)
    state_kw = {"state": node_states} if node_states else {}
    summary = _routes_summary(rbd.analysis_routes(), labels, _priced(rbd))
    ccf_status = common_cause_status(rbd)
    rbd = _start_mixed(rbd, graph, state, labels, resolve_model)  # blocks that may not start at the window's start
    ts = [float(t) for t in times]
    base: dict[str, Any] = {"from": "now" if node_states else "new", "unit": (graph.get("unit") or "").strip(),
                            "times": ts, **_start_summary(graph, state)}
    for key in ("point_availability", "mission_availability", "expected_events"):
        route = summary.get(key) or {}
        if route.get("route") not in _OVER_TIME_OK:
            return {**base, "status": "simulation_only", "rows": [],
                    "message": ("The exact availability at a time isn't available for this diagram, so only the "
                                f"simulation gives it. {route.get('reason') or ''}").strip()}
    rows = []
    plain = getattr(rbd, "rbd", rbd)
    try:
        stoppage = no_stoppage(rbd, max(ts) if ts else 0.0, labels, node_states, working_nodes, broken_nodes,
                               times=ts)
    except (ValueError, TypeError):
        stoppage = None
    try:
        with ignore_warnings(RuntimeWarning), np.errstate(all="ignore"):
            # Failures to start happen at the window's start, so they count from t = 0 on.
            at_start = rbd.failed_starts(**overrides, **state_kw)[0] if rbd is not plain else 0.0
            for t in ts:
                if t <= 0:
                    rows.append({"t": t, "availability": 1.0 if not node_states and rbd is plain else None,
                                 "no_stoppage": (stoppage or {}).get("at", [None] * len(ts))[len(rows)],
                                 "mission_availability": None, "expected_failures": at_start, "downtime": 0.0})
                    continue
                point = float(np.asarray(rbd.point_availability(np.array([t]), **overrides, **state_kw),
                                         dtype=float)[0])
                events = rbd.expected_events(t, **overrides, **state_kw)
                rows.append({
                    "t": t,
                    "no_stoppage": (stoppage or {}).get("at", [None] * len(ts))[len(rows)],
                    "availability": _f(point),
                    "mission_availability": _f(rbd.mission_availability(t, **overrides, **state_kw)),
                    "expected_failures": _f(events.system_failures),
                    "downtime": _f(events.system_downtime),
                })
    except NotImplementedError as exc:
        return {**base, "status": "simulation_only", "rows": [], "message": _with_labels(client_message(exc), labels)}
    if ccf_status is not None:
        base["common_cause_included"] = ccf_status["included"]
    if graph.get("safety_function"):
        # A safety function reads its PFD at each time (one less A(t), worked
        # out in its own right so a small one keeps its digits) and the
        # highest PFD, just before a proof test (FSE-J01).
        base.update(_safety_pfd_at(rbd, graph, ts, rows, overrides, state_kw))
    return {**base, "status": "ok", "rows": rows, "method": "exact",
            "methods": {**{k: (summary.get(k) or {}).get("route")
                           for k in ("point_availability", "mission_availability", "expected_events")},
                        "no_stoppage": (stoppage or {}).get("method")},
            **({"no_stoppage_reason": stoppage.get("reason")}
               if stoppage and stoppage.get("status") != "ok" else {})}


#: Proof tests looked at for the peak PFD: beyond this many, the latest are left out.
_PEAK_TESTS = 2000


def _test_times(graph: dict, until: float) -> list[float]:
    """Every proof test's time in ``(0, until]``: a block tested every ``I``
    with offset ``o`` is tested at ``o, o + I, ...`` (at ``I, 2I, ...`` for no
    offset), as RePyability schedules it."""
    times: set[float] = set()
    for n in graph.get("nodes") or []:
        if n.get("type") != "component":
            continue
        spec = (n.get("data") or {}).get("inspection") or {}
        try:
            interval = float(spec.get("interval"))
            offset = float(spec.get("offset") or 0.0)
        except (TypeError, ValueError):
            continue
        if not (np.isfinite(interval) and interval > 0):
            continue
        t = offset if offset > 0 else interval
        while t <= until * (1 + 1e-12) and len(times) < _PEAK_TESTS:
            times.add(t)
            t += interval
    return sorted(times)


def _longest_test_cycle(graph: dict) -> float:
    """The longest time after which every block's proof tests repeat: its test interval, or its
    full-test interval when a test finds only part of the failures (``coverage`` below 1), as
    the failures a partial test misses build up until the full test finds them."""
    longest = 0.0
    for n in graph.get("nodes") or []:
        spec = (n.get("data") or {}).get("inspection") or {}
        try:
            cycle = float(spec.get("interval"))
        except (TypeError, ValueError):
            continue
        try:
            coverage = float(spec.get("coverage")) if spec.get("coverage") not in (None, "") else 1.0
            full = float(spec.get("full_test")) if spec.get("full_test") not in (None, "") else 0.0
        except (TypeError, ValueError):
            coverage, full = 1.0, 0.0
        if coverage < 1.0 and np.isfinite(full):
            cycle = max(cycle, full)
        if np.isfinite(cycle):
            longest = max(longest, cycle)
    return longest


def _safety_pfd_at(rbd, graph: dict, ts: list, rows: list, overrides: dict, state_kw: dict) -> dict:
    """``pfd`` on each row (PFD(t), the chance the safety function is down at
    ``t``) and ``peak_pfd``: the highest PFD(t) from 0 to the latest time
    asked about (at least the longest test cycle: the full-test interval of
    a test that finds only part of the failures), reached just before a
    proof test or at the window's end. PFD(t) climbs between tests and drops
    at each, so its peak is at one of the instants just before a test, or
    at the end of the window. A time at a test reads just after it, as A(t)
    does."""
    out: dict[str, Any] = {}

    def down(x):
        if hasattr(rbd, "point_unavailability"):
            return np.asarray(rbd.point_unavailability(x, **overrides, **state_kw), dtype=float)
        return 1.0 - np.asarray(rbd.point_availability(x, **overrides, **state_kw), dtype=float)

    try:
        with ignore_warnings(RuntimeWarning), np.errstate(all="ignore"):
            asked = [r for r in rows if r.get("t") and r["t"] > 0]
            if asked:
                pfd = down(np.array([r["t"] for r in asked]))
                for r, v in zip(asked, pfd):
                    r["pfd"] = _f(v)
            for r in rows:
                if r.get("t") is not None and r["t"] <= 0:
                    r["pfd"] = None if r.get("availability") is None else _f(1.0 - r["availability"])
            until = max([*ts, _longest_test_cycle(graph), 0.0])
            tests = _test_times(graph, until)
            if tests:
                # Just before each test, and the window's end itself (PFD still climbing there when
                # the latest time asked falls between tests).
                at = [t * (1 - 1e-9) for t in tests]
                if until > tests[-1] * (1 + 1e-12):
                    at.append(until)
                values = down(np.array(at))
                i = int(np.nanargmax(values))
                peak_t = float(tests[i]) if i < len(tests) else float(until)
                out["peak_pfd"] = {"value": _f(values[i]), "t": peak_t, "until": float(until)}
    except (NotImplementedError, ValueError) as exc:
        out["peak_pfd_reason"] = client_message(exc)
    return out


def exact_availability(graph: dict, resolve_model=None, horizon: Optional[float] = None,
                       state: Optional[dict] = None) -> dict:
    """The exact availability over time and the window's figures for a
    repairable diagram, with no simulation: the ``exact`` block of an
    availability result.

    ``horizon`` is the window (default: the simulation's default horizon,
    long enough to settle); ``state`` a canonical current state
    (:func:`parse_current_state`), the window then running from now. When
    ``analysis_routes()`` says the figures over time aren't exact or
    numerical for this diagram (e.g. limited repair crews for wear-out lives), the block
    says so (``status: "simulation_only"``) and nothing is computed.

    This is the one function the compute service (#149) will run: it takes
    the graph and returns plain JSON."""
    started = time.perf_counter()
    graph = rbd_repairable_expand.expand(graph, resolve_model)  # sub-system and n-identical blocks
    graph, _ = model_units.convert_graph(graph)  # blocks fitted in another unit of the same kind
    rbd, labels, gate_ids, working_nodes, broken_nodes = _build_repairable_rbd(graph, resolve_model, state=state)
    overrides = {"working_nodes": working_nodes, "broken_nodes": broken_nodes}
    node_states = _node_states(state, labels, resolve_model)
    ccf_status = common_cause_status(rbd)
    rbd = _start_mixed(rbd, graph, state, labels, resolve_model)  # blocks that may not start at the window's start
    chosen, _ = chosen_horizon(horizon, graph)
    window = chosen if chosen is not None else float(_availability_horizon(graph, state))
    routes = rbd.analysis_routes()
    summary = _routes_summary(routes, labels, _priced(rbd))
    base: dict[str, Any] = {
        "from": "now" if node_states else "new",
        "current_state": state or None,
        "window": window,
        "unit": (graph.get("unit") or "").strip(),
        "n_blocks": count_blocks(graph),
        "routes": summary,
        **_start_summary(graph, state),
    }
    if ccf_status is not None:
        # Whether these figures take the diagram's common-cause groups (#226).
        base["common_cause_included"] = ccf_status["included"]

    def simulation_only(reason: str) -> dict:
        # The chance of no stoppage can be exact where the availability over time isn't.
        try:
            stoppage = no_stoppage(rbd, window, labels, node_states, working_nodes, broken_nodes)
        except (ValueError, TypeError):
            stoppage = None
        return {
            **base, "status": "simulation_only",
            **({"no_stoppage": stoppage} if stoppage else {}),
            "message": ("The exact availability over time isn't available for this diagram, so only the "
                        f"simulation gives it. {reason}"),
            "compute_seconds": time.perf_counter() - started,
        }

    for key in ("point_availability", "expected_events"):
        route = summary.get(key) or {}
        if route.get("route") not in _OVER_TIME_OK:
            return simulation_only(route.get("reason") or "RePyability has no exact route for it.")

    work = planned_work(graph, node_states, resolve_model)
    grid = with_planned_times(_exact_grid(window), work, window)
    state_kw = {"state": node_states} if node_states else {}
    cost = None
    cost_note = None
    try:
        with ignore_warnings(RuntimeWarning), np.errstate(all="ignore"):
            curve = np.asarray(rbd.point_availability(grid, **overrides, **state_kw), dtype=float)
            # A safety function's PFD(t) from the library's unavailability (#322).
            pfd = (rbd_unavailability.over_time(rbd, grid, window, overrides, state_kw)
                   if graph.get("safety_function") else None)
            events = rbd.expected_events(window, **overrides, **state_kw)
            stoppage = no_stoppage(rbd, window, labels, node_states, working_nodes, broken_nodes)
            if rbd.has_costs:
                if (summary.get("expected_cost") or {}).get("route") in _OVER_TIME_OK:
                    cost = rbd.expected_cost(window, **overrides, **state_kw)
                else:
                    cost_note = (summary.get("expected_cost") or {}).get("reason")
    except NotImplementedError as exc:
        return simulation_only(_with_labels(client_message(exc), labels))
    except (ValueError, TypeError) as exc:
        # A current state the blocks can't be in (a repair longer than it can
        # last, say): the user's input, not a bug.
        if node_states:
            raise AnalysisError(f"That current state can't be used: {_with_labels(str(exc), labels)}") from exc
        raise

    downtime = _f(events.system_downtime)
    failures = _f(events.system_failures)
    planned = _f(events.system_planned_outages)
    mission = None if downtime is None else max(0.0, min(1.0, 1.0 - downtime / window))
    finite = np.where(np.isfinite(curve), curve, np.nan)
    i_min = int(np.nanargmin(finite)) if np.isfinite(finite).any() else None

    node_down = {n: _f(v) for n, v in (events.node_downtime or {}).items() if n not in gate_ids}
    total_down = sum(v for v in node_down.values() if v) or 0.0
    per_node = sorted(
        (
            {
                "id": str(n), "label": labels.get(n, str(n)),
                "failures": _f((events.node_failures or {}).get(n)),
                "downtime": d,
                "share": (d / total_down) if (d is not None and total_down > 0) else 0.0,
            }
            for n, d in node_down.items()
        ),
        key=lambda r: (-(r["downtime"] or 0.0), r["label"]),
    )

    cost_out = None
    if cost is not None:
        cost_out = {
            "mean": _f(cost.mean),
            "by_category": {k: _f(v) for k, v in (cost.by_category or {}).items()},
            "acquisition_cost": _f(cost.acquisition_cost),
        }

    def method(key: str) -> Optional[str]:
        return (summary.get(key) or {}).get("route")

    return {
        **base,
        "status": "ok",
        "message": None,
        "curve": {"t": _clean(grid), "availability": _clean(curve),
                  **({"unavailability": pfd["unavailability"]} if pfd else {})},
        # Whether the curve has the short dips of planned work that takes time.
        "planned_dips": any(first <= window for first, _, _ in planned_work(graph, node_states, resolve_model, False)),
        **({"mission_unavailability": pfd["mission_unavailability"]} if pfd else {}),
        # A safety function's highest PFD(t), just before a proof test (FSE-J01).
        **(_safety_pfd_at(rbd, graph, [], [], overrides, state_kw) if pfd else {}),
        "availability_start": _f(curve[0]),
        "availability_end": _f(curve[-1]),
        "availability_min": None if i_min is None else _f(curve[i_min]),
        "availability_min_at": None if i_min is None else float(grid[i_min]),
        "mission_availability": mission,
        "expected_failures": failures,
        "planned_outages": planned,
        "expected_outages": None if failures is None else failures + (planned or 0.0),
        "downtime": downtime,
        # The chance of no system failure over the window (#936): exact or numerical, or why not.
        "no_stoppage": stoppage,
        "cost": cost_out,
        "cost_note": cost_note,
        "per_node": per_node,
        "method": {
            "steady_state": method("mean_availability"),
            "curve": method("point_availability"),
            "mission_availability": method("mission_availability"),
            "expected_failures": method("expected_failures"),
            "expected_outages": method("expected_events"),
            "downtime": method("expected_events"),
            "no_stoppage": stoppage.get("method"),
            "cost": method("expected_cost") if cost_out is not None else None,
        },
        "compute_seconds": time.perf_counter() - started,
    }
