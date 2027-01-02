"""Building RePyability's ``PhasedMission`` from a diagram and its phases: aged blocks, each
phase's block settings, and blocks on the mission's clock.
"""

from __future__ import annotations

from typing import Callable, Optional

import numpy as np

from backend.services.repy_compat import OwnLife
from backend.services import rbd_mission_clock, rbd_repeats
from backend.services.rbd_analysis import AnalysisError
from backend.warn_capture import ignore_warnings
from backend.services.rbd.phases.notes import PhaseError
from backend.services.rbd.phases.parse import parse_phases


# ---------------------------------------------------------------------------
# The mission
# ---------------------------------------------------------------------------
class _Aged(OwnLife):
    """A block's life from now, given it has already run ``age`` (As of now):
    R(t) = R₀(age + t) / R₀(age). The mission's clock starts at 0 for every
    block, so an aged block starts it part-worn."""

    def __init__(self, base, age: float):
        self.base = base
        self.age = float(age)
        self.dist = getattr(base, "dist", None)
        self._s0 = float(np.ravel(np.asarray(base.sf(np.array([self.age])), dtype=float))[0])

    def sf(self, x) -> np.ndarray:
        x = np.atleast_1d(np.asarray(x, dtype=float))
        if self._s0 <= 0:
            return np.zeros_like(x)
        out = np.ravel(np.asarray(self.base.sf(self.age + np.maximum(x, 0.0)), dtype=float)) / self._s0
        return np.clip(np.where(x < 0, 1.0, out), 0.0, 1.0)

    def ff(self, x) -> np.ndarray:
        return 1.0 - self.sf(x)

    def random(self, size) -> np.ndarray:
        """A remaining life: the survival level drawn below R₀(age), found on
        the base curve by bisection, less the age."""
        u = np.random.uniform(size=size)
        level = np.ravel(u) * self._s0
        lo = np.full(level.shape, self.age)
        hi = np.full(level.shape, max(self.age, 1.0) * 2.0)
        for _ in range(80):  # widen until each draw's level is reached
            short = np.ravel(np.asarray(self.base.sf(hi), dtype=float)) > level
            if not short.any():
                break
            hi = np.where(short, hi * 2.0, hi)
        for _ in range(60):
            mid = 0.5 * (lo + hi)
            alive = np.ravel(np.asarray(self.base.sf(mid), dtype=float)) > level
            lo = np.where(alive, mid, lo)
            hi = np.where(alive, hi, mid)
        return np.where(level <= 0, np.inf, hi - self.age)

    def cs(self, x, X) -> np.ndarray:
        from backend.services.rbd_analysis import conditional_survival

        return conditional_survival(self, x, X)


def _aged(model, age: float):
    """``model`` from ``age`` on: an exponential stays itself (memoryless, so its constant rate is
    still seen and a standby mission stays exact); anything else conditioned on the age."""
    if age <= 0:
        return model
    rate = _constant_rate(model)
    return model if rate is not None else _Aged(model, age)


def _constant_rate(model) -> Optional[float]:
    """The model's failure rate when it is an exponential life (constant), else None."""
    dist = getattr(model, "dist", None)
    if getattr(dist, "name", None) == "Exponential":
        try:
            return float(np.ravel(model.params)[0])
        except (AttributeError, TypeError, ValueError, IndexError):
            return None
    return None


def with_state(built: tuple, state: Optional[dict]) -> tuple:
    """``_build_rbd``'s result as the blocks are now (``parse_nonrepairable_state``'s
    form): an aged block's model conditioned on its age, a failed block failed."""
    if not state:
        return built
    rbd, labels, node_types, reliabilities, working, broken, baseline = built
    rel = dict(reliabilities)
    failed = {nid for nid, v in state.items() if v.get("failed")}
    for nid, v in state.items():
        model = rel.get(nid)
        if "age" in v and model is not None and not isinstance(model, str) and hasattr(model, "sf"):
            rel[nid] = _aged(model, float(v["age"]))
    return rbd, labels, node_types, rel, working, set(broken) | failed, baseline


def has_guaranteed(phases) -> bool:
    return any(p.get("guaranteed") for p in phases or [])


def has_standby(phases) -> bool:
    return any(p.get("standby") for p in phases or [])


def has_models(phases) -> bool:
    return any(p.get("models") for p in phases or [])


def mission_graph(graph: dict) -> dict:
    """The diagram a mission is flown on. A repairable (availability) diagram's mission is its next
    one, with nothing repaired during it: the same blocks on their lives, the repairs set aside
    (``_from_repairable`` marks it). A block whose model is a repairable process (Crow-AMSAA and the
    like) has no single life to its next failure here and is refused in plain words."""
    if not isinstance(graph, dict) or not graph.get("repairable"):
        return graph
    nodes = []
    for n in graph.get("nodes") or []:
        data = n.get("data") or {}
        model = data.get("model")
        if isinstance(model, dict) and model.get("kind") == "repairable":
            raise AnalysisError(f"{data.get('label') or n.get('id')} has a repairable model (how it fails between "
                                "repairs), which has no single life to its next failure for a mission yet. Give it a "
                                "non-repairable life model to fly the mission.")
        keep = {k: v for k, v in data.items() if k not in ("repair", "instant_repair", "repair_quality",
                                                             "replacement")}
        nodes.append({**n, "data": keep})
    out = {k: v for k, v in graph.items() if k not in ("repairable", "repair_crews", "maintenance_groups",
                                                        "safety_function")}
    return {**out, "nodes": nodes, "_from_repairable": True}


def _refuse(graph: dict) -> None:
    """What a phased mission can't be worked out on, in plain words (AnalysisError)."""
    if graph.get("network"):
        raise AnalysisError("A phased mission is analysed on a block diagram, not a network.")
    ccf = [g for g in graph.get("ccf_groups") or [] if isinstance(g, dict) and len(g.get("members") or []) >= 2]
    if ccf:
        raise AnalysisError("A phased mission doesn't model common-cause groups, so it can't be analysed with "
                            "them. Remove the diagram's common-cause groups to analyse the mission.")


def _phase_model(spec: dict, label: str, phase: str, resolve_model, age: Optional[float]):
    """A block's life model in one phase (``models``), from its spec, from the block's age now."""
    from backend.services import rbd_analysis as ra

    model = ra._build_distribution(spec, f"{label} in phase “{phase}”", resolve_model)
    return _aged(model, age) if age else model


def build_mission(
    graph: dict,
    resolve_subsystem: Optional[Callable[[str], dict]] = None,
    resolve_model=None,
    covariates: Optional[dict] = None,
    phases: Optional[list] = None,
    perfect: frozenset = frozenset(),
    built: Optional[tuple] = None,
    state: Optional[dict] = None,
):
    """``(PhasedMission, phases, labels, notes)`` for a diagram with phases
    (``phases``: these instead of the diagram's own): RePyability's
    ``PhasedMission.from_diagram`` over the drawn diagram, each phase's block
    states, models and vote counts as ``MissionPhase`` settings. ``notes``
    are the covariate schedules' warnings (#52). ``perfect``: blocks held
    perfectly reliable throughout (what placeholders cost the mission).
    ``built``: the diagram's blocks already built (``_build_rbd``'s result,
    :func:`with_state` applied), so holding one block perfect doesn't build
    every model again; ``state``: the blocks' states now, for the ages a
    phase's own model starts from. Raises :class:`AnalysisError` in plain
    words for what a phased mission can't take."""
    from repyability import BlockSetting, MissionPhase, PhasedMission
    from repyability.rbd.helper_classes import PerfectReliability, PerfectUnreliability
    from repyability.rbd.non_repairable_rbd import NonRepairableRBD

    from backend.services import rbd_analysis as ra

    try:
        phases = parse_phases(graph.get("phases") if phases is None else phases)
    except PhaseError as exc:
        raise AnalysisError(f"The mission's phases can't be read: {exc}") from None
    if not phases:
        raise AnalysisError("The mission has no phases yet. Add its phases, each with a name and a duration.")
    graph = mission_graph(graph)
    _refuse(graph)

    if built is None:
        built = ra._build_rbd(graph, resolve_subsystem, None, resolve_model, covariates)
    rbd, labels, node_types, reliabilities, working, broken, _ = built
    from backend.services import rbd_tvc

    notes = rbd_tvc.notes_of(reliabilities)
    nodes = graph.get("nodes") or []
    by_id = {n.get("id"): n for n in nodes}
    edges = [(e["source"], e["target"]) for e in graph.get("edges") or [] if e.get("source") and e.get("target")]
    feeding: dict = {}
    for _, t in edges:
        feeding[t] = feeding.get(t, 0) + 1
    node_ids = set(by_id)
    io = {"input_node": "input" if "input" in node_ids else None,
          "output_node": "output" if "output" in node_ids else None}
    k = {n.get("id"): max(int((n.get("data") or {}).get("n") or 1), 1) for n in nodes if n.get("type") == "knode"}
    repeats, _ = rbd_repeats.find_repeats(nodes)

    base = dict(reliabilities)
    # Blocks pinned working or failed stay so through the mission (a copy names its original, so
    # it follows).
    for nid in working:
        base[nid] = PerfectReliability
    for nid in broken:
        base[nid] = PerfectUnreliability
    for nid in perfect:
        if nid in base:
            base[nid] = PerfectReliability
    on_clock = rbd_mission_clock.wanted(phases)
    if on_clock:
        base = _on_mission_clock(base, phases, by_id, labels, node_types, resolve_model, state)
    try:
        diagram = NonRepairableRBD(edges, base, k=k, on_infeasible_rbd="raise", **io)
    except ValueError as exc:
        raise AnalysisError(f"The mission's diagram isn't valid: {ra._repyability_message(exc)}.") from None

    def settable(nid: str) -> bool:
        """A block a phase can set: one of the diagram's components that can fail (not a vote node,
        a repeated copy, or a block held perfectly reliable)."""
        model = base.get(nid)
        return (nid in base and nid not in repeats and node_types.get(nid) != "knode"
                and not isinstance(model, str) and model is not PerfectReliability)

    ages = {nid: float(v["age"]) for nid, v in (state or {}).items() if "age" in v}
    settings = []
    for phase in phases:
        name = phase["name"]
        for nid, n in (phase.get("votes") or {}).items():
            if nid in k and n > feeding.get(nid, 0):
                raise AnalysisError(
                    f"Phase “{name}”: the vote node “{labels.get(nid, nid)}” needs {n} working inputs "
                    f"but only {feeding.get(nid, 0)} feed it.")
        votes = {nid: n for nid, n in (phase.get("votes") or {}).items() if nid in k}
        votes = _out_of_votes(phase, votes, k, edges, feeding, repeats, labels)
        blocks: dict = {}
        dormancy = phase.get("dormancy") or {}
        starts = phase.get("start_probability") or {}
        models = phase.get("models") or {}

        def model_of(nid: str):
            spec = models.get(nid)
            if spec is None or base.get(nid) is PerfectUnreliability or node_types.get(nid) != "component":
                return None
            got = _phase_model(spec, labels.get(nid, nid), name, resolve_model, ages.get(nid))
            own = ((by_id.get(nid) or {}).get("data") or {}).get("model")
            return rbd_mission_clock.OnMissionClock(got, rbd_mission_clock.exposure(own, phases)) if on_clock else got

        for nid in phase.get("not_needed", []):
            original = repeats.get(nid, nid)
            if original in base and original not in repeats and node_types.get(original) != "knode" \
                    and base.get(original) is not PerfectReliability:
                blocks[original] = BlockSetting(state="not_needed", model=model_of(original))
        # Standby blocks are called on in the order the phase lists them.
        for nid in phase.get("standby", []):
            if settable(nid) and base.get(nid) is not PerfectUnreliability:
                blocks[nid] = BlockSetting(state="standby", model=model_of(nid),
                                           dormancy_factor=float(dormancy.get(nid) or 0.0),
                                           start_probability=float(starts.get(nid, 1.0)))
        for nid in phase.get("guaranteed", []):
            if settable(nid) and base.get(nid) is not PerfectUnreliability:
                blocks[nid] = BlockSetting(state="guaranteed", model=model_of(nid))
        for nid in models:
            if nid not in blocks and settable(nid):
                got = model_of(nid)
                if got is not None:
                    blocks[nid] = BlockSetting(model=got)
        settings.append(MissionPhase(name, 1.0 if on_clock else phase["duration"], blocks=blocks, k=votes))
    try:
        with ignore_warnings():
            mission = PhasedMission.from_diagram(diagram, settings)
    except (ValueError, TypeError) as exc:
        raise AnalysisError(f"The mission can't be built: {ra._repyability_message(exc)}") from None
    # On the mission's own clock (one unit a phase): the answers are put back on the time clock.
    mission.reliafy_clock = phases if on_clock else None
    return mission, phases, labels, notes


def _out_of_votes(phase: dict, votes: dict, k: dict, edges: list, feeding: dict, repeats: dict,
                  labels: dict) -> dict:
    """The phase's vote counts with its Not needed blocks out of the votes they feed (#1127). A block
    Not needed in a phase is taken as working by the phase's structure (RePyability's "not_needed"),
    right for a block in series. A member of a vote taken as working would cover for the others (a
    drained cooler "covering" the one left running), so a vote node fed by Not needed blocks counts
    the rest: k of its other inputs, which is k + m of all n with the m Not needed ones taken as
    working. A vote all of whose inputs are Not needed isn't needed itself and keeps its count.
    Raises :class:`AnalysisError` where the rest are too few for the vote."""
    skipped = {repeats.get(nid, nid) for nid in phase.get("not_needed", [])}
    skipped |= {nid for nid, orig in repeats.items() if orig in skipped}
    out: dict = {}
    for nid in skipped:
        for s, t in edges:
            if s == nid and t in k:
                out[t] = out.get(t, 0) + 1
    if not out:
        return votes
    votes = dict(votes)
    for vid, m in out.items():
        n = feeding.get(vid, 0)
        if m >= n:
            continue
        need = int(votes.get(vid, k[vid]))
        if need > n - m:
            raise AnalysisError(
                f"Phase “{phase['name']}”: the vote node “{labels.get(vid, vid)}” needs {need} working inputs, but "
                f"only {n - m} of its {n} are needed in this phase ({m} Not needed). Lower its count for the phase, "
                "or mark fewer of its inputs Not needed.")
        votes[vid] = need + m
    return votes


def parallel_not_needed(graph: dict, phases: list[dict]) -> list[str]:
    """Lines naming each block Not needed in a phase that is one of several paths joining at a block
    that isn't a vote node: the phase takes it as working, so the paths it's one of can't fail
    there (a vote node would count the others instead: :func:`_out_of_votes`)."""
    nodes = {n.get("id"): n for n in graph.get("nodes") or [] if isinstance(n, dict)}
    edges = [(e.get("source"), e.get("target")) for e in graph.get("edges") or [] if isinstance(e, dict)]
    into: dict = {}
    for _, t in edges:
        into[t] = into.get(t, 0) + 1
    out = []
    for p in phases:
        names = []
        for nid in p.get("not_needed", []):
            if any(s == nid and into.get(t, 0) > 1 and (nodes.get(t) or {}).get("type") != "knode" for s, t in edges):
                names.append(((nodes.get(nid) or {}).get("data") or {}).get("label") or nid)
        if names:
            out.append(f"{p['name']}: {', '.join(names)} {'is' if len(names) == 1 else 'are'} Not needed on one of "
                       "several parallel paths, so the phase takes that path as working and the paths can't fail "
                       "there. Join the paths at a vote node to have the phase count only the others.")
    return out


def _on_mission_clock(base: dict, phases: list[dict], by_id: dict, labels: dict, node_types: dict,
                      resolve_model=None, state: Optional[dict] = None) -> dict:
    """Every block's life on the mission's clock (:mod:`.rbd_mission_clock`): a one-shot block's
    on its demands by phase, the others' on each phase's duration. Raises :class:`AnalysisError`
    for a demand set on a block that isn't a one-shot, or blocks on standby."""
    from repyability.rbd.helper_classes import PerfectReliability, PerfectUnreliability

    from backend.services import rbd_one_shot

    refused = rbd_mission_clock.refuse_standby(phases, labels)
    if refused:
        raise AnalysisError(refused)
    for phase in phases:
        for nid in phase.get("demands") or {}:
            model = ((by_id.get(nid) or {}).get("data") or {}).get("model")
            if nid not in by_id:
                raise AnalysisError(f"Phase “{phase['name']}”: demands are set for a block that isn't in the "
                                    f"diagram ({nid}).")
            if not rbd_one_shot.is_one_shot(model) or node_types.get(nid) != "component" \
                    or model.get("demand_rate") not in (None, ""):
                raise AnalysisError(f"Phase “{phase['name']}”: demands are counted for one-shot blocks only "
                                    f"(a chance per demand, called on a number of times); "
                                    f"“{labels.get(nid, nid)}” isn't one.")
        for nid in phase.get("usage_rates") or {}:
            model = ((by_id.get(nid) or {}).get("data") or {}).get("model")
            if not (isinstance(model, dict) and model.get("kind") == "two_clock"):
                raise AnalysisError(f"Phase “{phase['name']}”: a usage rate by phase is for blocks on a life on two "
                                    f"clocks (hours and starts); “{labels.get(nid, nid)}” isn't one.")
    out = {}
    for nid, model in base.items():
        if isinstance(model, str) or model is PerfectReliability or model is PerfectUnreliability:
            out[nid] = model
            continue
        spec = ((by_id.get(nid) or {}).get("data") or {}).get("model")
        if node_types.get(nid) == "component" and rbd_one_shot.is_one_shot(spec) \
                and spec.get("demand_rate") in (None, ""):
            life = rbd_one_shot.per_demand_life(spec, labels.get(nid, nid))
            out[nid] = rbd_mission_clock.OnMissionClock(
                life, rbd_mission_clock.one_shot_exposure(nid, spec, phases))
        elif node_types.get(nid) == "component" and isinstance(spec, dict) and spec.get("kind") == "two_clock":
            out[nid] = _two_clock_on_clock(nid, spec, phases, labels.get(nid, nid), resolve_model,
                                           (state or {}).get(nid) or {})
        else:
            out[nid] = rbd_mission_clock.OnMissionClock(model, rbd_mission_clock.exposure(spec, phases))
    return out


def _two_clock_on_clock(nid: str, spec: dict, phases: list[dict], label: str, resolve_model, now: dict):
    """A block on a life on two clocks, on the mission's clock: its life on the combined clock (hours
    plus k times its second clock, SurPyval's ``at_usage(0)``), using in each phase the phase's hours
    plus k times its starts there. Usage counts are phase behaviour (Derryn, 1 Dec 2026), so a phase's
    starts are, in order: the phase's count of them (``usage``), else its hours times the phase's rate
    for the block (``usage_rates``, older missions), else its hours times the block's own rate (a
    fallback). A phase with none of these is refused, asking how many starts it has (never a silent 0;
    a 0 typed on the phase is fine), and with no count anywhere the refusal asks for the phases'
    counts first. The wear of each phase's starts is carried exactly into the next. Its age now
    is its hours plus k times its count of starts now (``count``), else its hours at its own rate."""
    from backend import two_clocks
    from backend.services import rbd_two_clocks
    from backend.units import normalize_unit

    model_id = spec.get("modelId") or spec.get("model_id")
    live = ((resolve_model(model_id) if resolve_model and model_id else None) or {}).get("model")
    if not two_clocks.is_model(live):
        raise AnalysisError(f"{label}: its model on two clocks wasn't found (deleted?).")
    words = two_clocks.words_of(live)
    own = None
    if rbd_two_clocks.has_rate(spec):
        try:
            own = rbd_two_clocks.rate_of(spec, label, words)
        except rbd_two_clocks.BlockError as exc:
            raise AnalysisError(str(exc)) from None
    k = float(live.k)
    second = normalize_unit(words.get("second_word"))
    counts = [next((v for u, v in (p.get("usage") or {}).items() if normalize_unit(u) == second), None)
              for p in phases]
    rates = [(p.get("usage_rates") or {}).get(nid) for p in phases]
    counted_somewhere = any(c is not None for c in counts) or any(r is not None for r in rates)
    if own is None and not counted_somewhere:
        raise AnalysisError(rbd_two_clocks.needs_rate(label, words))
    missing = [p["name"] for p, c, r in zip(phases, counts, rates) if c is None and r is None]
    if own is None and missing:
        second = words["second_word"]
        asks = " ".join(f"How many {second} in {name}?" for name in missing)
        raise AnalysisError(f"{label} wears by {words['first_word']} and {second}, and "
                            f"{'these phases count' if len(missing) > 1 else 'this phase counts'} none of its "
                            f"{second}: {asks} Type the count on the phase (0 if none), or give the block a usage "
                            f"rate ({words['rate_unit']}) as a fallback.")
    exposure = []
    for p, counted, rate in zip(phases, counts, rates):
        hours = float(p["duration"])
        if counted is not None:
            starts = float(counted)
        elif rate is not None:
            starts = hours * float(rate)
        else:
            starts = hours * own  # own is set: a phase with no count and no rate is refused above
        exposure.append(hours + k * starts)
    life = live.at_usage(0.0)
    age = float(now.get("age") or 0.0)
    used = now.get("count")
    if used is not None:
        life = _Aged(life, age + k * float(used))
    elif age > 0:
        if own is None:
            raise AnalysisError(
                f"{label} has run {age:g} {words['first_word']} and wears by {words['second_word']} too: give its "
                f"{words['second_word']} now as well (count; As today reads it from a {words['second_word']} counter on its "
                f"position), or a usage rate on the block ({words['rate_unit']}).")
        life = _Aged(life, age * (1.0 + k * own))
    return rbd_mission_clock.OnMissionClock(life, exposure)
