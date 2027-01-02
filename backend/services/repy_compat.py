"""The few RePyability internals Reliafy reaches into, in one place.

RePyability's public API covers almost everything the app does. A handful of
features need a private helper (a repairable diagram's long-run actions per
component, the jobs its crews serve, a raw run of simulations, ...). Those
helpers move between releases: 0.14 split ``RepairableRBD`` into modules by
analysis, so its private methods became module functions taking the diagram.
Every call site imports them from here, so the next move is one edit, and
``backend/tests/test_repy_compat.py`` fails at once if one goes missing.

Code that "Download as Python" copies into its scripts can't import this
module, so it imports RePyability itself (``rbd_ccf``'s common-cause checks);
the test covers those names too.
"""
from __future__ import annotations

from backend.optional import noted
from typing import Any, Optional


class OwnLife:
    """The base of a life of the app's own that a diagram or a mission takes (one on another clock, from an
    age on, at a stress, ...). Most name the distribution they come from as ``dist``, and from 0.22 RePyability
    asks a life with a ``dist`` for its ``params`` too, to find where its support ends. The app's lives have
    none of their own (the ones within are on another scale), so it finds no ends and takes none."""

    params: tuple = ()


def node_actions(rbd, node, availability: float) -> tuple[float, float]:
    """A repairable component's corrective and preventive actions per unit
    time in the long run, ``availability`` being its long-run availability."""
    from repyability.rbd._costs import _node_actions

    return _node_actions(rbd, node, availability)


def voting_nodes(rbd) -> frozenset:
    """The ids of a diagram's voting (k-out-of-n) nodes: they are no blocks,
    and the allocation methods hold them perfect."""
    return rbd._junctions()


def crew_served(rbd) -> list:
    """The jobs a repairable diagram's repair crews work on: its own
    components (not a nested diagram's) and each unit of a standby group."""
    from repyability.rbd._crews import _crew_served

    return _crew_served(rbd)


def run_simulations(rbd, *args, **kwargs):
    """A raw run of a repairable diagram's simulations, returning its tally
    (the arguments are RePyability's ``_run_alone``'s)."""
    from repyability.rbd._event_loop import _run

    return _run(rbd, *args, **kwargs)


def entropy_of(seed) -> int:
    """The entropy RePyability seeds a run's streams from, given its seed."""
    from repyability.rbd import _streams

    return _streams.entropy_of(seed)


def modular_reduction():
    """RePyability's modular-reduction class and its sink marker,
    ``(_Reduction, _SINK)``."""
    from repyability.rbd.modular import _SINK, _Reduction

    return _Reduction, _SINK


def parametric_spec(model) -> Optional[Any]:
    """A parametric life or repair model's parameters, or None where it has
    none RePyability can rebuild (a nested diagram, a non-parametric fit, a
    name, ...).

    The result has ``cls``, ``params``, ``names``, ``extras`` and ``bounds``
    and ``build(values)`` rebuilds the model. Since 0.14 ``params`` and
    ``names`` also carry the shares a limited-failure-population or
    zero-inflated model has (``lfp_p``, ``f0``), so rebuild with ``build``,
    never ``cls.from_params(params, **extras)``.
    """
    from repyability.rbd._model_utils import parametric_spec as _spec

    if model is None or isinstance(model, str):
        return None
    try:
        return _spec(model)
    except Exception:  # noqa: BLE001 - not a model RePyability rebuilds
        noted("services.repy_compat.parametric_spec")
        return None


def chain_probabilities(rbd, working_nodes, broken_nodes):
    """With limited repair crews: ``(availability of every node in each state
    of the crews' Markov chain, the states' long-run probabilities)``."""
    from repyability.rbd._crews import _chain_probabilities

    return _chain_probabilities(rbd, working_nodes, broken_nodes)


def long_run_node_availability(rbd, working_nodes=(), broken_nodes=()) -> dict:
    """Each node's long-run availability with the pinned nodes forced (from
    the crews' Markov chain when limited crews couple the blocks), as the
    exact cost breakdown takes them."""
    import numpy as np

    working, broken = set(working_nodes or ()), set(broken_nodes or ())
    if rbd._crews_couple():
        probabilities, weights = chain_probabilities(rbd, working, broken)
        return {n: float(weights @ probabilities[n]) for n in rbd.nodes}
    probs = rbd._probabilities_with_overrides(rbd.node_availability(), working, broken)
    return {n: float(np.atleast_1d(np.asarray(v, dtype=float))[0]) for n, v in probs.items()}


def block_cycle(rbd, node):
    """A block-replaced (or replaced-on-condition) component's renewal cycle."""
    from repyability.rbd._long_run import _block_cycle

    return _block_cycle(rbd, node)


def fault_tree_conditioned(tree, t):
    """``(top, occurred, not_occurred)`` for a fault tree at ``t``: the top
    event's probability, and for each event the top event's probability given
    that it has occurred and given that it has not (arrays over the times).

    The shape of RePyability's answer has changed twice (0.14, 0.22), and once the
    app's old unpacking failed and its importance was lost without a word. Any
    shape but 0.22's raises here.
    """
    import numpy as np

    out = tree._conditioned(np.atleast_1d(np.asarray(t, dtype=float)))
    if len(out) != 3 or not isinstance(out[2], dict):
        raise TypeError("FaultTree._conditioned: unexpected result")
    _, top, given = out
    # Each event: where it has not occurred, then where it has: (the chance of that, the top event's
    # probabilities of not having occurred and of having, given it).
    occurred = {e: np.atleast_1d(has[2]) for e, (_, has) in given.items()}
    not_occurred = {e: np.atleast_1d(hasnt[2]) for e, (hasnt, _) in given.items()}
    return top, occurred, not_occurred


_PLAN_SUPPORTS: Optional[dict] = None


def plan_supports() -> dict:
    """What the installed RePyability takes in a repairable diagram's maintenance plan, found by
    capability (not by version: ``dev`` builds keep the last release's version string):
    ``restoration`` (Kijima restoration on a preventive task, with ``replace_every`` and
    ``replacement_cost``) and ``shutdowns`` (``RepairableRBD(shutdowns=...)`` with tasks bound
    to a shut and ``older_than``)."""
    global _PLAN_SUPPORTS
    if _PLAN_SUPPORTS is None:
        try:
            from repyability.rbd import _spec

            restoration = hasattr(_spec, "_validate_restoration")
        except ImportError:
            restoration = False
        try:
            from repyability.rbd.repairable_rbd import RepairableRBD

            shutdowns = hasattr(RepairableRBD, "SHUTDOWN_KEYS")
        except ImportError:
            shutdowns = False
        _PLAN_SUPPORTS = {"restoration": restoration, "shutdowns": shutdowns}
    return dict(_PLAN_SUPPORTS)


_USAGE_BLOCKS: Optional[bool] = None


def native_usage_blocks() -> bool:
    """Whether the installed RePyability takes SurPyval's life at a usage rate
    (``EquivalenceModel.at_usage(rate)``, a ``LifeAtUsage``) as a block's life in every
    diagram, saves it and offers its rate as a lever (RePyability 0.19.1). Found by
    capability, as :func:`plan_supports` is. Without it a two-clock block is refused,
    saying which RePyability it needs (``rbd_two_clocks``)."""
    global _USAGE_BLOCKS
    if _USAGE_BLOCKS is None:
        try:
            from repyability.rbd import _usage

            _USAGE_BLOCKS = hasattr(_usage, "first_clock_life") and hasattr(_usage, "to_dict")
        except ImportError:
            _USAGE_BLOCKS = False
    return _USAGE_BLOCKS


def replacement_rate(rbd, node, failures: float) -> float:
    """How many of a component's ``failures`` per unit time replace it in the long run: every one, or,
    repaired imperfectly, only those that reach its replacement (from RePyability 0.22 such a component
    has exact long-run values)."""
    if node not in rbd._imperfect:
        return failures
    from repyability.rbd._long_run import _minimal_cycle_terms

    cycle = _minimal_cycle_terms(rbd, node)
    return failures * cycle.replaced / cycle.failures if cycle.failures > 0.0 else 0.0


def test_rate(rbd, node) -> float:
    """A component's proof tests per unit time in the long run: one an interval, but for those that fall
    in a repair, which aren't done."""
    from repyability.rbd import _long_run, _requirements

    unit = _requirements._tested_unit(_long_run._shocked(rbd, node), node)
    return 1.0 / rbd._inspection[node].interval if unit is None else float(unit.long_run.inspections)


def first_failure_is_series(rbd) -> bool:
    """Whether a repairable diagram's first system failure is worked out as a
    series structure (every component alone fails the system, so no repair
    comes before the first failure): the case where it equals the
    non-repairable diagram's reliability. False where RePyability has no exact
    route for it at all (it then refuses ``first_failure_sf``). From RePyability 0.21 the check
    names its route ("series", "chain" or "phases") rather than saying whether it is a series."""
    from repyability.rbd import _first_failure

    try:
        return _first_failure._require_exact(rbd) == _first_failure.AS_SERIES
    except NotImplementedError:
        return False


def first_failure_by_phases(rbd) -> bool:
    """Whether RePyability (0.21 on) would work out a repairable diagram's first system failure by
    phases: a redundant part whose lives or repairs aren't exponential, followed as a chain of
    phases to a tolerance (1e-3 by default), which may still refuse when the values are asked for.
    The app doesn't take that route yet (its words, band and timing aren't built), so such a
    diagram is simulated as before."""
    from repyability.rbd import _first_failure

    try:
        return _first_failure._require_exact(rbd) == _first_failure.AS_PHASES
    except NotImplementedError:
        return False


def first_failure_by_dates(rbd) -> bool:
    """Whether RePyability (0.23 on) would follow a repairable diagram's first system failure from one
    date to the next: components tested, or replaced, at set times. The app doesn't take that route yet
    either, for the same reasons, so such a diagram is simulated as before."""
    from repyability.rbd import _first_failure

    try:
        return _first_failure._require_exact(rbd) == _first_failure.AS_DATES
    except NotImplementedError:
        return False


def fault_tree_order(tree) -> list:
    """A fault tree's gates and events below its top, each after its inputs. From RePyability 0.22 the
    walk starts from the gate it is given."""
    return tree._post_order(tree.top)


def not_exponential(rbd) -> list:
    """The blocks of a repairable diagram whose life or repair isn't exponential (an instant repair
    counts as exponential), as node ids: what keeps the first failure off the exact Markov chain. A
    standby group has a chain of its own, so it isn't listed."""
    from repyability.rbd import _first_failure as ff

    try:
        return [node for node, c in rbd.components.items()
                if node not in rbd._standby
                and (ff._constant_rate(c.reliability) is None or ff._repair_rate(c.time_to_replace) is None)]
    except Exception:  # noqa: BLE001 - only names for a sentence
        noted("services.repy_compat.not_exponential")
        return []


def maintenance_split(rbd, t: Optional[float] = None, **kwargs) -> dict:
    """A repairable diagram's downtime split into planned and unplanned, as
    RePyability works it out (``RepairableRBD.maintenance_effect``, 0.20).

    The system is down *unplanned* when it would still be down with every
    block in planned work counted as up; the rest of its downtime is
    *planned*. In the long run (``t`` None) each value is a share of the
    time; over a window ``[0, t)`` each is divided by ``t``, so it is a
    share too. Returns ``{"total", "planned", "unplanned", "method",
    "mc_samples"}``; raises ``NotImplementedError`` where RePyability
    refuses (the long run with no exact route)."""
    effect = rbd.maintenance_effect(t, **kwargs)
    scale = 1.0 if t is None else 1.0 / float(t)
    return {
        "total": float(effect.system_downtime) * scale,
        "planned": float(effect.system_planned_downtime) * scale,
        "unplanned": float(effect.system_unplanned_downtime) * scale,
        "method": str(effect.method),
        "mc_samples": effect.mc_samples,
    }


def regression_draws(fitted, n: int, rng, label: str) -> list:
    """``n`` draws of a fitted SurPyval regression model's parameters from its
    covariance, each the regression rebuilt by SurPyval's ``with_params``, as
    RePyability's ``"fit"`` uncertainty draws a regression node (0.17+).

    RePyability draws a regression through its ``RegressionNode``; a raw
    regression model would be taken for a plain distribution. So it is
    wrapped at a placeholder operating point (the draws don't depend on it)
    and each draw's regression is unwrapped: the caller evaluates it at its
    own covariates. Raises ``ValueError`` (with RePyability's reason) where
    the model can't be drawn: no covariance (a Cox model, say)."""
    import numpy as np
    from repyability import RegressionNode
    from repyability.rbd.regression_node import _fitted_width
    from repyability.rbd.uncertainty import draw_models

    width = _fitted_width(fitted)
    if width is None:
        raise ValueError(f"{label}: its regression model's covariates couldn't be read")
    node = None
    for value in (0.0, 1.0):
        try:
            node = RegressionNode(fitted, covariates=np.full(int(width), value))
            break
        except ValueError:
            continue
    if node is None:
        raise ValueError(f"{label}: its regression model couldn't be evaluated to draw it")
    return [d.model for d in draw_models(node, "fit", n, rng, label)]


def next_replacement_options(part, *, age: float, due_in: float, every: float, delay: Optional[float] = None) -> dict:
    """One planned replacement of one unit (RePyability 0.20, ``NonRepairable`` with its costs set): the
    options compared as expected costs to the following planned replacement (``compare_replacement_options``:
    as planned, now, deferred by ``delay``, skipped), and with ``delay`` what the slip adds this time
    (``delay_effect``) and on every replacement (``slack_effect``, age replacement at ``every``)."""
    out = {"comparison": part.compare_replacement_options(age, due_in, every, defer_by=[delay] if delay else ())}
    if delay:
        out["delay"] = part.delay_effect(age, due_in, due_in + delay)
        out["slack"] = part.slack_effect(every, delay)
    return out


def contract_payoff(availability, *, period: float, target: float, penalty_per_point: float,
                    bonus_per_point: float = 0.0, cap: Optional[float] = None):
    """Each period's payment under an availability contract (RePyability 0.20's
    ``AvailabilityContract.payoff``): ``availability`` is each simulated period's share
    up (0–1), ``target`` the contracted share (0–1); a point is one percentage point.
    Negative is a penalty, positive a bonus."""
    from repyability import AvailabilityContract

    terms = AvailabilityContract(float(period), target=float(target), penalty_per_point=float(penalty_per_point),
                                 bonus_per_point=float(bonus_per_point), cap=None if cap is None else float(cap))
    return terms.payoff(availability)


def repair_or_replace_policy(model, *, repair_cost: float, replacement_cost: float, failure_cost: float = 0.0,
                             write_off_cost: Optional[float] = None, max_failures: int = 30,
                             uncertainty: bool = True, seed: Optional[int] = None):
    """A fleet's best rule for a new unit: keep repairing it, replace it at an age, or replace it at
    its k-th failure (RePyability 0.20's ``RepairOrReplace(...).fleet_policy``), from a surpyval
    joint frailty model of repeat failures and write-offs. Undiscounted."""
    from repyability import RepairOrReplace

    fleet = RepairOrReplace(model, repair_cost=float(repair_cost), replacement_cost=float(replacement_cost),
                            failure_cost=float(failure_cost),
                            write_off_cost=None if write_off_cost is None else float(write_off_cost))
    return fleet.fleet_policy(max_failures=int(max_failures), uncertainty=uncertainty, seed=seed)


def stress_strength_over_time(strength_at, stress, times, n_loads: int = 1):
    """RePyability's interference of a strength that changes with age
    (``strength_at``, a function of an age giving that age's model) against
    a stress that doesn't, at each of ``times``: a ``StressStrengthCurve``
    with ``reliability`` and ``failure_probability`` per age."""
    import repyability

    return repyability.stress_strength_over_time(strength_at, stress, times, n_loads=n_loads)
