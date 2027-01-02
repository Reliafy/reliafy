"""A phased mission on its own clock: each phase one unit long, each block using its own measure.

On the diagram's time clock a phase of no duration (a launch, a recovery, a restart) is an
instant: a block can't fail *in* it, only before or after, so a one-shot device called on in
that phase would be charged to the wrong phase. So where a mission says how many demands a
one-shot block makes in each phase (``demands`` on a phase), the mission is put on a clock where
phase ``j`` runs from ``j`` to ``j + 1``, and each block is given how much of its own measure it
uses in each phase:

* a block whose life is in time uses the phase's duration (spread evenly over the phase);
* a one-shot block uses its demands in the phase, on a life of ``-ln r`` per demand, so ``n``
  demands are survived with ``r^n``.

Each block's life on that clock is :class:`OnMissionClock`: its own life read at the share of its
measure used by then. RePyability's ``PhasedMission`` then does the phase logic as it does on
the time clock (Esary and Ziehms), and every phase's chance of being where the mission fails is
exact whatever the phases' durations. The answers are put back on the diagram's time clock for
the curve and each phase's start and end.

(Blocks on standby in a phase are idle for a part of a phase that depends on when they're called
on, so their age isn't the mission's position: they're refused on this clock rather than
approximated.)
"""

from __future__ import annotations

from typing import Optional

import numpy as np

from backend.optional import noted
from backend.services.repy_compat import OwnLife

STANDBY_MESSAGE = ("This mission counts a one-shot block's demands by phase, and a block on standby in a phase "
                   "can't be put on that clock yet: {names}. Leave the demands to the blocks' own counts (each "
                   "one-shot is then called on once at the mission's start), or set the standby blocks to "
                   "working.")
NOTE = ("One-shot blocks are called on in the phases the mission says, each demand a yes-or-no trial at the "
        "block's chance: n demands in a phase are survived with that chance to the power n.")


class _Name:
    def __init__(self, name: str):
        self.name = name


def _hazard(life, x: np.ndarray) -> np.ndarray:
    """The cumulative hazard of ``life`` at the ages ``x``: its own where it has one, else -ln R."""
    with np.errstate(all="ignore"):
        if callable(getattr(life, "Hf", None)):
            return np.asarray(life.Hf(x), dtype=float)
        return -np.log(np.clip(np.asarray(life.sf(x), dtype=float), 0.0, 1.0))


class OnMissionClock(OwnLife):
    """A block's life on the mission's clock (phase ``j`` from ``j`` to ``j + 1``): ``base`` (its
    life on its own measure) read at the measure used by then, ``exposure[j]`` of it over phase
    ``j``, evenly. Past the last phase it goes on at the last phase's pace (one unit a unit when
    the last phase used none), which no mission reads."""

    def __init__(self, base, exposure):
        self.base = base
        self.exposure = np.asarray([max(float(u), 0.0) for u in exposure], dtype=float)
        self.cum = np.concatenate([[0.0], np.cumsum(self.exposure)])
        inner = getattr(base, "dist", None)
        self.dist = inner if getattr(inner, "name", None) else _Name(type(base).__name__)

    def used(self, x) -> np.ndarray:
        """The block's measure used by mission-clock ``x``."""
        x = np.asarray(x, dtype=float)
        n = len(self.exposure)
        xc = np.clip(x, 0.0, n)
        j = np.minimum(np.floor(xc).astype(int), n - 1)
        u = self.cum[j] + (xc - j) * self.exposure[j]
        tail = self.exposure[-1] if self.exposure[-1] > 0 else 1.0
        return np.where(x > n, self.cum[-1] + (x - n) * tail, u)

    def sf(self, x, *args, **kwargs) -> np.ndarray:
        x = np.asarray(x, dtype=float)
        out = np.asarray(self.base.sf(np.ravel(self.used(x))), dtype=float)
        return np.clip(np.reshape(out, x.shape) if x.shape else out.reshape(()), 0.0, 1.0)

    def ff(self, x, *args, **kwargs) -> np.ndarray:
        return 1.0 - self.sf(x)

    def Hf(self, x, *args, **kwargs) -> np.ndarray:
        x = np.asarray(x, dtype=float)
        return np.reshape(_hazard(self.base, np.ravel(self.used(x))), x.shape)

    def random(self, size, *args, **kwargs) -> np.ndarray:
        """Draws of the base life on its own measure, put on the mission's clock (the first phase
        in which the measure used reaches the draw)."""
        lives = np.ravel(np.asarray(self.base.random(size), dtype=float))
        out = np.empty(lives.shape)
        n = len(self.exposure)
        tail = self.exposure[-1] if self.exposure[-1] > 0 else 1.0
        for i, life in enumerate(lives):
            if life <= 0:
                out[i] = 0.0
                continue
            j = int(np.searchsorted(self.cum, life, side="left")) - 1
            if j >= n:
                out[i] = n + (life - self.cum[-1]) / tail
                continue
            j = max(j, 0)
            while j < n and self.exposure[j] <= 0:  # reached inside a phase that uses some of it
                j += 1
            out[i] = j + (life - self.cum[j]) / self.exposure[j] if j < n else n + (life - self.cum[-1]) / tail
        return out

    def cs(self, x, X, *args, **kwargs) -> np.ndarray:
        from repyability.utils.wrappers import conditional_survival

        return conditional_survival(self, x, X)


def wanted(phases: list[dict]) -> bool:
    """Whether a mission is put on this clock: some phase counts a one-shot block's demands, or a
    measure of use other than time (landings, starts)."""
    return any(p.get("demands") or p.get("usage") or p.get("usage_rates") for p in phases or [])


def counted_units(phases) -> dict[str, str]:
    """The measures the phases count besides time: ``{normalised unit: as written}``."""
    from backend.units import normalize_unit

    out: dict[str, str] = {}
    for p in phases or []:
        for unit in (p.get("usage") or {}) if isinstance(p, dict) else {}:
            key = normalize_unit(unit)
            if key and key not in out:
                out[key] = unit
    return out


def _unit_of(model) -> Optional[str]:
    from backend.units import normalize_unit

    return normalize_unit(model.get("unit")) if isinstance(model, dict) else None


def is_counted(model, counted: dict) -> bool:
    """Whether a block's model is in a measure the mission counts (its life then runs on it)."""
    return bool(counted) and _unit_of(model) in counted and isinstance(model, dict) \
        and model.get("kind") in (None, "", "distribution", "regression", "wear")


def counted_graph(graph: dict, phases) -> dict:
    """``graph`` for a mission whose phases count a measure (landings): each block whose model is in
    that measure keeps its life on it (any usage rate, which would put it on the diagram's clock, is
    set aside for the mission) and isn't refused for having no rate (``_mission_counts``)."""
    try:
        from backend.services.rbd_phases import parse_phases

        parsed = parse_phases(phases)
        counted = counted_units(parsed)
    except Exception:  # noqa: BLE001 - phases that can't be read are refused where they are built
        noted("services.rbd_mission_clock.counted_graph")
        return graph
    if not wanted(parsed):
        return graph
    nodes = []
    for n in graph.get("nodes") or []:
        data = n.get("data") or {}
        model = data.get("model")
        if n.get("type") in ("component", "series", "parallel") and is_counted(model, counted):
            model = {k: v for k, v in model.items() if k != "usage_rate"}
            if model.get("kind") == "wear":
                model["_own_measure"] = True  # its wear builds up per counted unit, on that measure
            n = {**n, "data": {**data, "model": model}}
        elif n.get("type") == "component" and isinstance(model, dict) and model.get("kind") == "two_clock":
            # A life on two clocks on the mission's clock: its second clock from each phase's count
            # (rbd_phases._two_clock_on_clock), so its own rate is only a fallback, not a must.
            n = {**n, "data": {**data, "model": {**model, "_mission_clock": True}}}
        nodes.append(n)
    out = {**graph, "nodes": nodes}
    if counted:
        out["_mission_counts"] = sorted(counted)
    return out


def exposure(model, phases: list[dict]) -> list[float]:
    """How much of its own measure a block uses in each phase: the phase's count of it (none where a
    phase counts none) for a model in a measure the phases count, else the phase's time."""
    from backend.units import normalize_unit

    counted = counted_units(phases)
    if is_counted(model, counted):
        unit = _unit_of(model)
        return [float(next((v for k, v in (p.get("usage") or {}).items() if normalize_unit(k) == unit), 0.0))
                for p in phases]
    return time_exposure(phases)


PER_MEASURE_NOTE = ("One-shot blocks called on once per {words} take each phase's count of it as their demands "
                    "(a phase's own demands for the block come first).")


def usage_note(counted: dict) -> str:
    from backend.units import unit_in_text

    names = " and ".join(unit_in_text(u).lower() for u in counted.values())
    return (f"Phases count {names} as well as time: a block whose life is in {names} wears by the {names} each "
            "phase counts (none in a phase that counts none, whatever its usage rate); every other block by the "
            "phase's time. A phase can last no time and still count them.")


def one_shot_exposure(nid: str, model: dict, phases: list[dict]) -> list[float]:
    """A one-shot block's demands in each phase: as the phases say; for a block called on once per a
    measure the phases count (``demands_per``: landings), each phase's count of it where the phase
    sets no demands of its own (none where it counts none); or, where nothing says, its own count in
    the first phase that needs it."""
    from backend.services import rbd_one_shot
    from backend.units import normalize_unit

    given = [(p.get("demands") or {}).get(nid) for p in phases]
    per = rbd_one_shot.demands_per(model)
    if per is not None:
        unit = normalize_unit(per)
        counts = [next((v for k, v in (p.get("usage") or {}).items() if normalize_unit(k) == unit), None)
                  for p in phases]
        if any(c is not None for c in counts):
            return [float(g) if g is not None else float(c or 0) for g, c in zip(given, counts)]
    if any(g is not None for g in given):
        return [float(g or 0) for g in given]
    n = rbd_one_shot.demand_count(model) or 0.0
    first = next((j for j, p in enumerate(phases) if nid not in (p.get("not_needed") or [])), 0)
    return [n if j == first else 0.0 for j in range(len(phases))]


def time_exposure(phases: list[dict]) -> list[float]:
    return [float(p["duration"]) for p in phases]


def to_time(x, phases: list[dict]) -> np.ndarray:
    """Mission-clock times on the diagram's time clock."""
    starts = np.concatenate([[0.0], np.cumsum(time_exposure(phases))])
    x = np.asarray(x, dtype=float)
    n = len(phases)
    j = np.minimum(np.floor(np.clip(x, 0, n)).astype(int), n - 1)
    return starts[j] + (np.clip(x, 0, n) - j) * np.asarray(time_exposure(phases))[j]


def grid(phases: list[dict]) -> np.ndarray:
    """The mission-clock times the curve is read at: 20 steps through each phase."""
    return np.unique(np.concatenate([np.linspace(j, j + 1, 21) for j in range(len(phases))]))


def refuse_standby(phases: list[dict], labels: dict) -> Optional[str]:
    names = sorted({labels.get(b, b) for p in phases for b in p.get("standby") or []})
    return STANDBY_MESSAGE.format(names=", ".join(names)) if names else None
