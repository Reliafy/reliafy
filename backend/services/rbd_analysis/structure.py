"""Path and cut sets, single points of failure, importance and the mean time to failure."""

from __future__ import annotations

from itertools import combinations
from math import comb
from typing import Optional

import numpy as np

from backend.services.rbd_analysis.common import AnalysisError
from backend.services.rbd_analysis import limits as _limits
from backend.services.rbd_analysis.limits import _MAX_ENUMERATED_SETS  # noqa: F401  (the old path of this name)
from backend.services.rbd_analysis.ccf import _ccf_bases, is_shock_node
from backend.services.rbd_analysis.time_grid import _conditional_sf
from backend.optional import left_out


# ---------------------------------------------------------------------------
# Path and cut sets on large diagrams
# ---------------------------------------------------------------------------
# RePyability (0.9+) evaluates any diagram exactly and fast: series–parallel
# parts reduce to closed-form modules, so even 10^9 path sets cost
# milliseconds. What can still explode is *listing* the sets: path sets
# multiply with redundancy in series (30 duplicated stages have 2^30), cut sets
# with long chains in parallel (4 chains of 40 blocks have 40^4). They're
# counted exactly first, from the same decomposition, and enumerated only when
# that's sensible; otherwise the lowest-order cut sets are found directly —
# they're what an engineer reads cut sets for, and they dominate the
# Fussell–Vesely importance, which is a sum over cut sets.
# Listed only up to limits._MAX_ENUMERATED_SETS sets (read there when used; tests replace it).
_LISTED_SETS = 200  # shown in the result, smallest first; the count is always given
_LOW_ORDER_CUT_MAX = 3
_LOW_ORDER_CANDIDATES_MAX = 250_000


def _set_counts(rbd) -> tuple[Optional[int], Optional[int]]:
    """``(minimal path sets, minimal cut sets)`` counted from RePyability's
    modular decomposition without enumerating them — the recursion of its
    ``Decomposition._families`` with sizes instead of lists (series adds,
    parallel multiplies, k-of-n sums products over the needed members). Exact
    for a series–parallel diagram; an upper bound over a non-reducible core.
    ``(None, None)`` if the (private) decomposition isn't available. The sets
    are counted on the structure RePyability reads them from: since 0.12
    (#198) its junctions (voting gates) are folded in as always working, so
    they are in no cut or path set."""
    try:
        from repyability.rbd.modular import KOON, NODE, SERIES

        dec = rbd._set_structure() if hasattr(rbd, "_set_structure") else rbd._decomposition()
        if dec.always_works:
            return 1, 0

        def counts(paths: bool) -> list:
            out: list = [0] * len(dec.terms)
            for i, term in enumerate(dec.terms):
                if term[0] == NODE:
                    out[i] = 1
                    continue
                members = [out[c] for c in term[1]]
                if term[0] == KOON:
                    size = term[2] if paths else len(members) - term[2] + 1
                    out[i] = sum(_product(chosen) for chosen in combinations(members, size))
                elif (term[0] == SERIES) == paths:
                    out[i] = _product(members)
                else:
                    out[i] = sum(members)
            return out

        result = []
        for paths in (True, False):
            fam = counts(paths)
            if dec.root is not None:
                result.append(fam[dec.root])
            else:
                core = dec.core if paths else dec.core_cut_sets()
                result.append(sum(_product(fam[c] for c in chosen) for chosen in core or []))
        return result[0], result[1]
    except Exception:  # noqa: BLE001 - fall back to conservative listing
        left_out("rbd_analysis.structure._set_counts")
        return None, None


def _product(values) -> int:
    out = 1
    for v in values:
        out *= v
    return out


def _low_order_cut_sets(rbd, max_order: int = _LOW_ORDER_CUT_MAX) -> list:
    """Minimal cut sets of up to ``max_order`` components, found by evaluating
    the structure function: a set of components is a cut set iff the system
    fails with them failed and everything else working. Every candidate of a
    given size is one column of a single vectorised exact evaluation.
    Junctions (perfect voting gates) never fail, so they are in no cut set
    (RePyability 0.12, #198) and aren't candidates."""
    junctions = rbd._junctions() if hasattr(rbd, "_junctions") else frozenset()
    comps = sorted((n for n in rbd.nodes
                    if n not in (rbd.input_node, rbd.output_node) and n not in junctions), key=str)
    if not comps:
        return []
    found: list[int] = []  # bitmasks, for the minimality (superset) check
    out: list[frozenset] = []
    for k in range(1, max_order + 1):
        if comb(len(comps), k) > _LOW_ORDER_CANDIDATES_MAX:
            break
        cands = []
        for cand in combinations(range(len(comps)), k):
            mask = 0
            for i in cand:
                mask |= 1 << i
            if not any(f & mask == f for f in found):
                cands.append((cand, mask))
        for start in range(0, len(cands), 20_000):
            chunk = cands[start:start + 20_000]
            probs = {n: np.ones(len(chunk)) for n in rbd.nodes}
            for col, (cand, _) in enumerate(chunk):
                for i in cand:
                    probs[comps[i]][col] = 0.0
            works = np.asarray(rbd.system_probability(probs), dtype=float)
            for col, (cand, mask) in enumerate(chunk):
                if works[col] < 0.5:
                    found.append(mask)
                    out.append(frozenset(comps[i] for i in cand))
    return out


def _structure_sets(rbd) -> dict:
    """The diagram's minimal path and cut sets, within listing limits:
    ``{paths, n_paths, cuts, n_cuts, cuts_complete}`` (``n_*`` None when the
    count isn't known)."""
    n_paths, n_cuts = _set_counts(rbd)
    paths = None
    if n_paths is not None and n_paths <= _limits._MAX_ENUMERATED_SETS:
        paths = list(rbd.get_min_path_sets(include_in_out_nodes=False))
        n_paths = len(paths)
    if n_cuts is not None and n_cuts <= _limits._MAX_ENUMERATED_SETS:
        cuts = list(rbd.get_min_cut_sets(include_in_out_nodes=False))
        return {"paths": paths, "n_paths": n_paths, "cuts": cuts,
                "n_cuts": len(cuts), "cuts_complete": True}
    return {"paths": paths, "n_paths": n_paths, "cuts": _low_order_cut_sets(rbd),
            "n_cuts": n_cuts, "cuts_complete": False}


def block_failure_order(node: Optional[dict]) -> int:
    """How many of a block's own units must fail before the block fails: 1 for a component or a
    series block, ``n`` for ``n`` active copies (parallel), the spares plus one for a standby block,
    and ``units - k + 1`` for a load-sharing group needing ``k``. A cut set holding only blocks of
    order 1 is a single point of failure; a block with copies inside it isn't one, though it is a
    node of its own in the diagram's cut sets."""
    if not isinstance(node, dict):
        return 1
    ntype = node.get("type")
    data = node.get("data") or {}
    try:
        if ntype == "parallel":
            return max(int(data.get("n") or 1), 1)
        if ntype == "standby":
            from backend.services import rbd_standby

            return rbd_standby.spare_count(data) + 1
        if ntype == "loadshare":
            units = max(int(data.get("units") or 2), 2)
            k = max(int(data.get("k") or 1), 1)
            return max(units - k + 1, 1)
    except (TypeError, ValueError):
        return 1
    return 1


def single_points(cuts, nodes_by_id: dict) -> list:
    """The cut sets that are single points of failure: one member, and that member fails on one
    unit's failure (:func:`block_failure_order`). A common-cause group's shared cause or a shock
    alone is one too."""
    out = []
    for cut in cuts:
        if len(cut) != 1:
            continue
        (nid,) = tuple(cut)
        if is_common_cause_event(nid) or is_shock_node(nid) or block_failure_order(nodes_by_id.get(nid)) == 1:
            out.append(nid)
    return out


def is_common_cause_event(nid) -> bool:
    """Whether a cut-set member is a common-cause group's shared cause (beta factor, MGL or
    alpha factors), written ``("common cause", members)`` by :func:`_with_common_cause_cuts`."""
    return isinstance(nid, tuple) and len(nid) == 2 and nid[0] == "common cause"


def common_cause_label(nid, labels: dict) -> str:
    """"Common cause of A & B": a group's shared cause in words, by the members it fails."""
    return "Common cause of " + " & ".join(labels.get(m, str(m)) for m in nid[1])


def _with_common_cause_cuts(rbd, cuts) -> tuple[list, int]:
    """The minimal cut sets with each common-cause group's shared cause in them, and how many
    were added. A group's shared event fails all its members at once, so every cut set holding
    members of the group also has a version with those members replaced by the event (two pumps
    in a 1-of-2 pair: "Pump A · Pump B" and the order-1 "Common cause of Pump A & Pump B"); only the
    minimal ones are kept. The structure alone has none of these: RePyability applies a group to
    the probabilities, not the diagram. Shock groups are nodes of the structure already."""
    groups = []
    for g in getattr(rbd, "ccf_groups", None) or []:
        if type(getattr(g, "model", None)).__name__ == "Shocks":
            continue
        members = tuple(g.members)
        if len(set(members)) >= 2:
            groups.append((frozenset(members), ("common cause", members)))
    if not groups:
        return list(cuts), 0
    added: list = []
    for cut in cuts:
        cut = frozenset(cut)
        for members, event in groups:
            if cut & members:
                cand = (cut - members) | {event}
                if cand not in added:
                    added.append(cand)
    # An original set holds no event, so it stays minimal; keep the added ones no other added one is inside.
    minimal = [c for c in added if not any(o < c for o in added)]
    return list(cuts) + minimal, len(minimal)


def _fussell_vesely(probs: dict, cut_sets, q_sys: float) -> dict:
    """Fussell–Vesely importance from a list of minimal cut sets: the share of
    system unreliability (unavailability) from cut sets containing the node —
    the rare-event sum, the fallback when RePyability's exact measure fails."""
    num: dict = {}
    for cut in cut_sets:
        prob = 1.0
        for m in cut:
            prob *= 1.0 - float(np.atleast_1d(probs[m])[0])
        for m in cut:
            num[m] = num.get(m, 0.0) + prob
    with np.errstate(all="ignore"):
        return {n: np.float64(num.get(n, 0.0)) / np.float64(q_sys) for n in probs}


def _ccf_importance(rbd, t: float, s: float, working_nodes, broken_nodes) -> Optional[dict]:
    """The six importance measures at ``t`` with the diagram's common-cause
    groups taken in (RePyability 0.11, #140: a member is conditioned on its
    state through the groups' shocks), or None when they can't be: no groups,
    curves conditioned on an age ``s`` (the measures are RePyability's at a
    time from new), or a group member pinned working or failed."""
    if not getattr(rbd, "ccf_groups", None) or s > 0.0:
        return None
    pins = {"working_nodes": set(working_nodes), "broken_nodes": set(broken_nodes)}
    at = float(t)
    try:
        with np.errstate(all="ignore"):
            return {
                "birnbaum": rbd.birnbaum_importance(at, **pins),
                "risk_achievement_worth": rbd.risk_achievement_worth(at, **pins),
                "risk_reduction_worth": rbd.risk_reduction_worth(at, **pins),
                "criticality": rbd.criticality_importance(at, kind="failure", **pins),
                "improvement_potential": rbd.improvement_potential(at, **pins),
                "fussell_vesely": rbd.fussell_vesely(at, **pins),
            }
    except NotImplementedError:  # a group member held working or failed
        return None


def _mttf(rbd, base_hi: float, s: float = 0.0, **sf_kwargs) -> Optional[float]:
    """Mean time to failure as ``integral_0^inf R(t) dt``, or — when ``s > 0`` —
    the mean residual life ``integral_0^inf R(t | s) dt`` at age ``s``.

    Integrated numerically over a grid extended until the (conditional) system
    reliability has decayed (or a cap is hit). Exact for analytically solvable
    RBDs and avoids RePyability's Monte-Carlo path.
    """
    if base_hi <= 0:
        return None
    t_max = base_hi
    for _ in range(8):  # extend up to 2^8 = 256x the base horizon
        if _conditional_sf(rbd, np.array([t_max]), s, **sf_kwargs)[0] < 1e-4:
            break
        t_max *= 2.0
    grid = np.linspace(0.0, t_max, 4000)
    sf = _conditional_sf(rbd, grid, s, **sf_kwargs)
    if not np.all(np.isfinite(sf)):
        return None
    # np.trapz was renamed to np.trapezoid in NumPy 2.0.
    trapezoid = getattr(np, "trapezoid", None) or np.trapz
    value = float(trapezoid(sf, grid))
    return value if np.isfinite(value) and value > 0 else None


_MTTF_PROBABILITY_NOTE = (
    "The MTTF isn't given: a common-cause group splits its members' failure probability (probability "
    "basis), which doesn't hold over a whole life (RePyability refuses the MTTF for it). Set the group's "
    "basis to rate for lifetime figures.")


def _system_mttf(rbd, system, base_hi: float, s: float, overrides: dict) -> tuple[Optional[float], Optional[str]]:
    """``(MTTF or mean residual/remaining life, why it is missing)``.

    A diagram with common-cause groups (#210) takes RePyability's exact
    ``rbd.mean()`` where it applies — from new, with no block pinned — so
    its guard holds: a group on the probability basis has no MTTF (it
    doesn't describe a lifetime), and neither does the trapezoid get one
    for it. Anything else is :func:`_mttf`, integrated from the curve."""
    bases = _ccf_bases(rbd)
    if "probability" in bases:
        return None, _MTTF_PROBABILITY_NOTE
    shocks = any(is_shock_node(n) for n in getattr(rbd, "nodes", ()) or ())  # exact too with shocks
    if (bases or shocks) and system is rbd and s <= 0 and not any(overrides.values()):
        try:
            with np.errstate(all="ignore"):
                value = float(rbd.mean())
            if np.isfinite(value) and value > 0:
                return value, None
        except NotImplementedError:
            return None, _MTTF_PROBABILITY_NOTE
        except Exception:  # noqa: BLE001 - the integral of the curve below still stands
            left_out("rbd_analysis.structure._system_mttf")
            pass
    try:
        return _mttf(system, base_hi, s, **overrides), None
    except AnalysisError as exc:  # e.g. a covariate schedule too fine to follow that far (rbd_tvc)
        return None, f"The MTTF isn't given: {exc}"
    except Exception:  # noqa: BLE001
        left_out("rbd_analysis.structure._system_mttf#2")
        return None, None


JOINT_MEAN_NOTE = (
    "No mean life is shown: a condition-based block's reading can level off, leaving a chance it never fails, "
    "so the mean can be infinite. Read the median (B50) and the reliability curve instead.")


def _joint_mttf(system, mttf, horizon: float, s: float, overrides: dict) -> tuple[Optional[float], Optional[str]]:
    """The MTTF of a diagram with condition-based blocks, or None with why:
    where the system's reliability hasn't fallen to (near) 0 far beyond the
    axis, its mean may be infinite and is never shown as a number."""
    try:
        with np.errstate(all="ignore"):
            far = float(np.atleast_1d(_conditional_sf(system, np.array([max(horizon, 1.0) * 1e3]), s,
                                                      **overrides))[0])
    except Exception:  # noqa: BLE001 - can't tell: don't show it
        left_out("rbd_analysis.structure._joint_mttf")
        far = 1.0
    if mttf is None or not np.isfinite(mttf) or not np.isfinite(far) or far > 1e-6:
        return None, JOINT_MEAN_NOTE
    return mttf, None
