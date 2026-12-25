"""A block's chance of starting on demand in a repairable diagram, outside a standby group.

Generator set A has a 98% chance to start when the mains fail. A block's data holds it as::

    "start_chance": 0.98          # the chance it starts when called on (blank or 1: it always does)

**When it counts: once, at the start of the window.** The window starts with a demand (the mains
fail, the line is started): each block with a start chance that is up then starts with that chance,
or fails to start and goes straight into repair (down from 0, its repair just begun). After any
repair in the window it is taken to start: getting it running again is part of the repair. A block
already down at the start (As of now) is in repair, so its chance doesn't apply; a block pinned
working or failed keeps its pin. The long-run figures don't depend on the start, so they don't
change.

**How it is worked out.** By the law of total probability: each combination of the blocks starting
or not is an ordinary start state (a block that failed to start is ``{"down": True, "since": 0}``),
with the product of the chances as its weight, and every window figure is the weighted sum of the
figure from each start state. That holds for every expected value over the window (A(t), the mean
availability, failures, downtime, cost) and for the chance of no stoppage, so each stays exact
wherever RePyability's own figure from a start state is exact. RePyability computes each one; this
module only weighs them. Up to :data:`MAX_BLOCKS` blocks with a start chance (``2 ** 6 = 64``
start states); more is refused with the reason.

The simulation draws the start the same way: each run's start state is drawn with those weights
(multinomial counts per state), each state's runs are simulated from it by RePyability
(``simulate_chunk``, on disjoint ranges of the run's simulations, so every run draws its own
streams), and the chunks are merged into one result (``availability_from_chunks``), which is then a
sample from the mixture, its spread and P(no outage) included.

:class:`StartChanceMix` and :func:`start_outcomes` use only numpy and RePyability's public API, and
"Download as Python" copies their source into its script (:func:`export_source`), so the script
gives the app's numbers.
"""

from __future__ import annotations

import inspect
import math
from typing import Optional

import numpy as np

KEY = "start_chance"
#: The most blocks with a start chance in one diagram (2 ** MAX_BLOCKS start states).
MAX_BLOCKS = 6
#: The rule, in the words every result carries.
RULE = ("Each start chance counts once, at the start of the window (the demand): the block starts with that "
        "chance, or fails to start and goes straight into repair. After a repair in the window it is taken to "
        "start. A block already down at the start is in repair, so its chance doesn't apply. The long-run "
        "figures don't depend on the start.")
TOO_MANY = ("{n} blocks have a chance of starting; up to {most} can (each start state is worked out on its own, "
            "{states:,} of them). Leave the chance off the blocks that always start, or put spares that may not "
            "start in a standby group.")


class StartChanceError(ValueError):
    """A start chance that can't be read (plain words, for the user)."""


def value(data: dict, label: str = "The block") -> Optional[float]:
    """The block's chance of starting (0 to 1), or None when it has none (unset, or 1)."""
    raw = (data or {}).get(KEY)
    if raw in (None, ""):
        return None
    try:
        p = float(raw)
    except (TypeError, ValueError):
        p = float("nan")
    if isinstance(raw, bool) or not math.isfinite(p) or not 0.0 <= p <= 1.0:
        raise StartChanceError(f"“{label}”: the chance it starts must be from 0 to 1 (0.98 for 98%).")
    return None if p >= 1.0 else p


def blocks(graph: dict) -> list[dict]:
    """A repairable diagram's component blocks with a start chance below 1:
    ``[{"id", "label", "chance", "pinned"}]`` (a pinned block keeps its pin, so its chance is unused)."""
    out = []
    for node in (graph or {}).get("nodes") or []:
        if node.get("type") != "component":
            continue
        data = node.get("data") or {}
        label = data.get("label") or node.get("id")
        p = value(data, label)
        if p is None:
            continue
        out.append({"id": node.get("id"), "label": label, "chance": p,
                    "pinned": data.get("state") in ("working", "failed")})
    return out


def problems(graph: dict) -> list[str]:
    """Why the diagram's start chances can't be used (empty when they can)."""
    try:
        found = [b for b in blocks(graph) if not b["pinned"]]
    except StartChanceError as exc:
        return [str(exc)]
    if len(found) > MAX_BLOCKS:
        return [TOO_MANY.format(n=len(found), most=MAX_BLOCKS, states=2 ** len(found))]
    return []


def outcomes(graph: dict, state: Optional[dict] = None) -> list[tuple[float, dict]]:
    """The start states and their weights: ``[(weight, extra state)]``, each extra state canonical
    (:func:`rbd_analysis.parse_current_state`'s shape), the blocks that failed to start
    ``{"down": True, "since": 0.0}``. ``[(1.0, {})]`` when nothing has a start chance that counts.
    Raises :class:`StartChanceError` (too many blocks, or a chance that can't be read)."""
    issues = problems(graph)
    if issues:
        raise StartChanceError(issues[0])
    state = state or {}
    chances = {b["id"]: b["chance"] for b in blocks(graph)
               if not b["pinned"] and not (state.get(b["id"]) or {}).get("down")}
    return start_outcomes(chances)


def start_outcomes(chances: dict) -> list[tuple[float, dict]]:
    """``[(weight, {block: {"down": True, "since": 0.0}})]`` for every combination of the blocks in
    ``chances`` ({block: chance it starts}) starting or not, the weight the product of the chances;
    combinations of weight 0 left out, the one where every block starts first."""
    import itertools  # here, so "Download as Python" can copy the function as it is

    ids = list(chances)
    out = []
    for fails in itertools.product((False, True), repeat=len(ids)):
        w = 1.0
        for nid, failed in zip(ids, fails):
            w *= (1.0 - chances[nid]) if failed else chances[nid]
        if w > 0.0:
            out.append((w, {nid: {"down": True, "since": 0.0} for nid, failed in zip(ids, fails) if failed}))
    return out or [(1.0, {})]


def summary(graph: dict, state: Optional[dict] = None) -> Optional[dict]:
    """What a result says about the start chances: ``{"blocks": [{id, label, chance, applies, note}],
    "rule", "states"}``, or None when no block has one."""
    found = blocks(graph)
    if not found:
        return None
    state = state or {}
    rows = []
    for b in found:
        note = None
        if b["pinned"]:
            note = "pinned, so its pin holds"
        elif (state.get(b["id"]) or {}).get("down"):
            note = "down at the start (in repair), so it doesn't apply"
        rows.append({"id": str(b["id"]), "label": b["label"], "chance": b["chance"], "applies": note is None,
                     "note": note})
    counted = sum(1 for r in rows if r["applies"])
    return {"blocks": rows, "rule": RULE, "when": "once_at_window_start", "states": 2 ** counted}


def mixture(graph: dict, state: Optional[dict], node_states) -> Optional[list]:
    """``[(weight, {block: NodeState})]`` for :class:`StartChanceMix`, or None when nothing has a
    start chance that counts (the diagram is analysed as it is). ``node_states`` turns a canonical
    state into RePyability ``NodeState``s (:func:`rbd_analysis._node_states`)."""
    found = outcomes(graph, state)
    if len(found) == 1 and not found[0][1]:
        return None
    return [(w, node_states(extra) or {}) for w, extra in found]


def export_source() -> str:
    """:func:`start_outcomes` and :class:`StartChanceMix`, as "Download as Python" copies them."""
    parts = (start_outcomes, StartChanceMix, _PooledTimelines, _PooledSystem)
    return "\n\n\n".join(inspect.getsource(f).rstrip() for f in parts) + "\n"


class StartChanceMix:
    """A RepairableRBD whose window starts with a demand on blocks that may not start.

    ``outcomes`` is ``[(weight, {block: NodeState})]``: each start state's blocks that failed to
    start (down from 0, ``NodeState(alive=False, down_for=0.0)``), with its weight. The window
    figures (``point_availability``, ``mission_availability``, ``expected_events``,
    ``expected_cost``, ``first_failure_sf``, ``mean_time_to_first_failure`` (the mean of the mixed
    survival curve) and the unavailabilities) are the weighted sums of
    RePyability's figures from each start state, laid over the ``state`` given (the blocks' states
    now). ``availability`` simulates each start state's share of the runs (drawn multinomially from
    the weights) on disjoint ranges of the run's simulations and merges them; ``simulate_timelines``
    pools each state's histories. Anything else is the diagram's own: the long-run figures don't
    depend on the start. A window method not listed here, called with a ``state``, is refused rather
    than answered without the start."""

    _MIXED = ("point_availability", "point_unavailability", "mission_availability", "mission_unavailability",
              "first_failure_sf", "mean_time_to_first_failure", "expected_events", "expected_cost")

    def __init__(self, rbd, outcomes):
        self.rbd = rbd
        self.outcomes = [(float(w), dict(extra)) for w, extra in outcomes]
        self.weights = np.array([w for w, _ in self.outcomes], dtype=float)
        self.weights = self.weights / self.weights.sum()

    def __getattr__(self, name):
        attr = getattr(self.rbd, name)
        if name.startswith("_") or not callable(attr):
            return attr

        def call(*args, **kwargs):
            if kwargs.get("state") is not None or name in ("simulate_chunk", "cost", "shards"):
                raise NotImplementedError(f"{name} doesn't take the blocks' start chances.")
            kwargs.pop("state", None)
            return attr(*args, **kwargs)

        return call

    def _states(self, state):
        for (_, extra), w in zip(self.outcomes, self.weights):
            yield w, ({**(state or {}), **extra} or None)

    @staticmethod
    def _mix(values, weights):
        import dataclasses  # here, so "Download as Python" can copy the class as it is

        first = values[0]
        if first is None:
            return None
        if dataclasses.is_dataclass(first) and not isinstance(first, type):
            return dataclasses.replace(first, **{
                f.name: StartChanceMix._mix([getattr(v, f.name) for v in values], weights)
                for f in dataclasses.fields(first) if f.init})
        if isinstance(first, dict):
            return {k: StartChanceMix._mix([v.get(k) for v in values], weights) for k in first}
        if isinstance(first, (bool, str)) or not isinstance(first, (int, float, np.ndarray, np.number)):
            return first
        arrays = [np.asarray(v, dtype=float) for v in values]
        if all(np.array_equal(a, arrays[0], equal_nan=True) for a in arrays[1:]):
            return first  # the same in every start state (the window, a purchase price)
        with np.errstate(invalid="ignore"):
            total = sum(w * a for w, a in zip(weights, arrays))
        return float(total) if np.ndim(total) == 0 else total

    def _mixed(self, name, args, kwargs):
        state = kwargs.pop("state", None)
        method = getattr(self.rbd, name)
        values = [method(*args, **kwargs, **({"state": s} if s else {})) for _, s in self._states(state)]
        return self._mix(values, self.weights)

    def point_availability(self, *args, **kwargs):
        return self._mixed("point_availability", args, kwargs)

    def point_unavailability(self, *args, **kwargs):
        return self._mixed("point_unavailability", args, kwargs)

    def mission_availability(self, *args, **kwargs):
        return self._mixed("mission_availability", args, kwargs)

    def mission_unavailability(self, *args, **kwargs):
        return self._mixed("mission_unavailability", args, kwargs)

    def first_failure_sf(self, *args, **kwargs):
        return self._mixed("first_failure_sf", args, kwargs)

    def mean_time_to_first_failure(self, *args, **kwargs):
        return self._mixed("mean_time_to_first_failure", args, kwargs)

    def expected_events(self, *args, **kwargs):
        """The events mixed over the start states, each failure to start counted: a block that
        doesn't start has failed (one failure of that block), and where that takes the system down
        when it would otherwise be up, that is a system failure at the window's start. RePyability's
        counts from a start state are the entries into "down" after it, so they leave it out."""
        events = self._mixed("expected_events", args, dict(kwargs))
        system, nodes = self.failed_starts(state=kwargs.get("state"), **{
            k: v for k, v in kwargs.items() if k in ("working_nodes", "broken_nodes")})
        if not nodes:
            return events
        import dataclasses  # here, so "Download as Python" can copy the class as it is

        def plus(counts):
            if counts is None:
                return None
            return {n: v + nodes.get(n, 0.0) for n, v in counts.items()}

        return dataclasses.replace(events, system_failures=events.system_failures + system,
                                   node_failures=plus(events.node_failures),
                                   node_corrective=plus(events.node_corrective))

    def failed_starts(self, state=None, **overrides):
        """``(system, {block: chance})``: the expected system failures at the window's start (the
        start states whose failed starts take the system down when every block starting leaves it
        up) and each block's chance of failing to start."""
        def down(s):
            kw = {**overrides, **({"state": s} if s else {})}
            return float(np.asarray(self.rbd.point_availability(np.array([0.0]), **kw), dtype=float)[0]) < 0.5

        system, nodes = 0.0, {}
        base_down = None
        for (_, extra), (w, s) in zip(self.outcomes, self._states(state)):
            if not extra:
                continue
            for n in extra:
                nodes[n] = nodes.get(n, 0.0) + float(w)
            if base_down is None:
                base_down = down(state or None)
            if not base_down and down(s):
                system += float(w)
        return system, nodes

    def expected_cost(self, *args, **kwargs):
        return self._mixed("expected_cost", args, kwargs)

    def _counts(self, n, unit, rng):
        """Each start state's runs out of ``n`` (whole ``unit``s: antithetic pairs share a state)."""
        return rng.multinomial(int(n) // unit, self.weights) * unit

    def availability(self, t_simulation, mc_samples=None, method="p", seed=None, *, state=None,
                     working_nodes=None, broken_nodes=None, antithetic=False, tolerance=None,
                     confidence=0.95, max_samples=None, control_variate=None, conditional=None, **kwargs):
        """The availability simulation, each run from a start state drawn by the weights. Its means
        are the simulations' own (a plain run): the exact means belong to one start state."""
        from repyability import SimulationChunk

        n = int(mc_samples or 10_000)
        unit = 2 if antithetic else 1
        if seed is None:
            seed = int(np.random.randint(0, 2 ** 31 - 1))
        held = {"working_nodes": working_nodes, "broken_nodes": broken_nodes}
        chunks = []
        done = 0
        rounds = 0

        def run(count):
            nonlocal done, rounds
            rng = np.random.default_rng([int(seed), 946, rounds])
            rounds += 1
            for (_, s), k in zip(self._states(state), self._counts(count, unit, rng)):
                if k:
                    chunks.append(self.rbd.simulate_chunk(
                        float(t_simulation), done, done + int(k), seed=seed, method=method, antithetic=antithetic,
                        state=s, control_variate=False, conditional=False, **held, **kwargs))
                    done += int(k)

        def merged():
            # The chunks' runs start from different states, which their data records; with the
            # simulations' own means (control_variate and conditional False) the merge doesn't read it.
            data = [c.to_dict() for c in chunks]
            for d in data[1:]:
                d["settings"]["state"] = data[0]["settings"]["state"]
            return self.rbd.availability_from_chunks([SimulationChunk.from_dict(d) for d in data],
                                                     control_variate=False, conditional=False)

        run(n)
        res = merged()
        if tolerance is not None:
            most = int(max_samples or 100 * n)
            from scipy.stats import norm

            z = float(norm.ppf(0.5 + confidence / 2))
            while done < most:
                se = res.mean_availability_interval(confidence).standard_error
                if se is not None and z * se <= tolerance:
                    break
                run(min(n, most - done))
                res = merged()
        return res

    def simulate_timelines(self, t_simulation, mc_samples=None, seed=None, *, state=None, antithetic=False,
                           **kwargs):
        """Each start state's histories (counts drawn by the weights), pooled. Each state's runs are
        seeded on their own (``seed`` plus the state's place), so the pools don't share draws."""
        n = int(mc_samples or 10_000)
        unit = 2 if antithetic else 1
        base = int(seed if seed is not None else np.random.randint(0, 2 ** 31 - 1))
        rng = np.random.default_rng([base, 946])
        parts = []
        for i, ((_, s), k) in enumerate(zip(self._states(state), self._counts(n, unit, rng))):
            if k:
                parts.append(self.rbd.simulate_timelines(float(t_simulation), mc_samples=int(k),
                                                         seed=base + 7919 * i, state=s, antithetic=antithetic,
                                                         **kwargs))
        return _PooledTimelines(parts)


class _PooledTimelines:
    """Several ``simulate_timelines`` results read as one: ``.system`` gives every history's
    ``first_failure`` and ``up``, its length, and each history by its place."""

    def __init__(self, parts):
        self.system = _PooledSystem([p.system for p in parts])


class _PooledSystem:
    def __init__(self, systems):
        self._systems = systems
        self.first_failure = np.concatenate([np.asarray(s.first_failure, dtype=float) for s in systems])
        self.up = np.concatenate([np.asarray(s.up, dtype=bool) for s in systems])

    def __len__(self):
        return int(self.first_failure.size)

    def __getitem__(self, i):
        for s in self._systems:
            if i < len(s):
                return s[i]
            i -= len(s)
        raise IndexError(i)
