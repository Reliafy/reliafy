"""A common-cause group's model (#84): the beta factor, the Multiple Greek
Letter (MGL) model for groups of three or more, or the alpha-factor model.

The beta factor puts a share ``beta`` of each member's failures down to one
shared cause that fails the whole group. MGL (RePyability's ``MGL(beta,
gamma, delta, ...)``) refines it for larger groups: ``beta`` is the chance a
member's failure is shared by at least one other, ``gamma`` that a shared
failure takes at least three, ``delta`` at least four, and so on — a group
of ``m`` members needs ``m - 1`` letters, and ``MGL(beta)`` on a pair is the
beta factor. So a 2-of-3 train can lose two pumps to one cause more often
than all three.

A group holds the letters after beta in ``mgl``; without them it is a
beta-factor group, as before::

    graph["ccf_groups"] = [{"id": "ccf-1", "members": ["p1", "p2", "p3"],
                            "beta": 0.1, "mgl": [0.3], "basis": "rate"}]

The alpha-factor model (RePyability's ``AlphaFactor``) is what common-cause
data sources publish: ``alpha_k`` is the share of the group's failure events
that failed exactly ``k`` of its ``m`` members, so a group of ``m`` needs ``m``
of them, adding up to 1. They were counted under a testing scheme, staggered
(the default) or non-staggered, which counts a multiple failure differently.
A group holds them in ``alpha`` (and ``testing`` when non-staggered); its
``beta`` is then the share of each member's failures that are shared, as the
alpha factors imply (:func:`implied_beta`), kept so that what reads a group's
beta (the comparison with and without, the notes) reads the same number::

    graph["ccf_groups"] = [{"id": "ccf-2", "members": ["t1", "t2", "t3"],
                            "alpha": [0.95, 0.035, 0.015], "beta": 0.05}]

Shocks (RePyability's ``Shocks``) are the other kind of common cause: outside
events (a lightning strike, a power surge) that arrive at a rate of their own
and each fail every member, or each member with a chance ``p``. They split
nothing: they are added to the members' own lives, so the members need not
be alike, and a group of them has no beta. A group holds them in ``shocks``,
the rate per unit of the diagram's time::

    graph["ccf_groups"] = [{"id": "ccf-3", "members": ["p1", "p2"],
                            "shocks": {"rate": 2e-5, "p": 1.0}}]

A non-repairable diagram takes them exactly (each cause is an exponential
block after the members it fails). A repairable diagram's exact figures don't
follow them (RePyability simulates them), so there they are refused.

RePyability takes each of the other models wherever it takes a group: the exact
reliability and MTTF, the repairable chains and simulations, the importance
measures and the sensitivity levers (``ccf_gamma``, ``ccf_alpha_2``, …).
"""

from __future__ import annotations

import math
from typing import Optional

from backend.services.rbd_analysis import AnalysisError
from backend.errors import client_message

GREEK = ("β", "γ", "δ", "ε", "ζ", "η", "θ")
NAMES = ("beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta")


#: The most members a shock group takes (RePyability's ``shocks.MAX_MEMBERS``).
SHOCK_MAX_MEMBERS = 10
SHOCKS_REPAIRABLE = ("{where}: shocks at a rate of their own can't be followed in a repairable (availability) "
                     "diagram's figures yet: RePyability only simulates them. Use a beta factor here, or work "
                     "out the shocks on a non-repairable diagram, or in Download as Python with RePyability's "
                     "availability simulation.")
#: How the alpha factors were counted (RePyability's ``AlphaFactor(testing=…)``).
TESTING = ("staggered", "non-staggered")
#: Alpha factors summing to within this of 1 are scaled to 1 (RePyability's tolerance).
ALPHA_TOLERANCE = 0.01


def is_shocks(group) -> bool:
    return isinstance(group, dict) and isinstance(group.get("shocks"), dict)


def shocks(group: dict, where: str = "A common-cause group") -> tuple[float, float, float]:
    """``(rate, p, lethal_rate)`` of a shock group, checked: a rate above 0
    (per unit of the diagram's time), a chance above 0 and at most 1."""
    spec = group.get("shocks") or {}

    def number(key, default):
        v = spec.get(key, default)
        try:
            x = float(v)
        except (TypeError, ValueError):
            x = float("nan")
        return float("nan") if isinstance(v, bool) else x

    rate, p, lethal = number("rate", None), number("p", 1.0), number("lethal_rate", 0.0)
    if not math.isfinite(rate) or rate < 0 or not math.isfinite(lethal) or lethal < 0:
        raise AnalysisError(f"{where}: its shocks need a rate of 0 or more per unit of time.")
    if rate == 0 and lethal == 0:
        raise AnalysisError(f"{where}: its shocks need a rate above 0 (how often one comes).")
    if not 0 < p <= 1:
        raise AnalysisError(f"{where}: the chance a shock fails each member must be above 0% and at most 100%.")
    return rate, p, lethal


def is_alpha(group) -> bool:
    return isinstance(group, dict) and bool(group.get("alpha"))


def is_mgl(group) -> bool:
    return isinstance(group, dict) and bool(group.get("mgl")) and not is_alpha(group) and not is_shocks(group)


def method(group) -> str:
    """"shocks", "alpha", "mgl" or "beta": the group's model."""
    if is_shocks(group):
        return "shocks"
    return "alpha" if is_alpha(group) else "mgl" if is_mgl(group) else "beta"


def class_name(group) -> str:
    """The RePyability class a script builds the group with."""
    return {"shocks": "Shocks", "alpha": "AlphaFactor", "mgl": "MGL", "beta": "BetaFactor"}[method(group)]


def model_fields(group: dict) -> dict:
    """The keys of a group that say its model, for the script and the document."""
    return {k: group[k] for k in ("beta", "mgl", "alpha", "testing", "shocks") if k in group}


def testing(group: dict, where: str = "A common-cause group") -> str:
    value = group.get("testing") or "staggered"
    if value not in TESTING:
        raise AnalysisError(f"{where}: its testing must be 'staggered' or 'non-staggered'; got {value!r}.")
    return value


def alphas(group: dict, where: str = "A common-cause group") -> list[float]:
    """``[alpha_1, ..., alpha_m]`` of an alpha-factor group, each checked from 0
    to 1 and together adding up to 1 (to within 1%, then scaled to 1)."""
    raw = group.get("alpha")
    if not isinstance(raw, list) or len(raw) < 2:
        raise AnalysisError(f"{where}: its alpha factors must be a list, one for each member (alpha_1, alpha_2, …).")
    out = []
    for i, v in enumerate(raw, start=1):
        try:
            x = float(v)
        except (TypeError, ValueError):
            x = float("nan")
        if isinstance(v, bool) or not math.isfinite(x) or not 0.0 <= x <= 1.0:
            raise AnalysisError(f"{where}: alpha_{i} must be a share from 0 to 1.")
        out.append(x)
    total = sum(out)
    if abs(total - 1.0) > ALPHA_TOLERANCE:
        raise AnalysisError(f"{where}: its alpha factors must add up to 1; they add up to {total:.4g}.")
    return [x / total for x in out]


def implied_beta(alpha: list[float], scheme: str = "staggered") -> float:
    """The share of each member's failures that are shared, as the alpha
    factors imply: ``1 - alpha_1`` counted under staggered testing, ``1 -
    alpha_1 / alpha_t`` (``alpha_t = sum of k alpha_k``) under non-staggered."""
    if scheme == "non-staggered":
        alpha_t = sum(k * a for k, a in enumerate(alpha, start=1))
        return 1.0 - alpha[0] / alpha_t
    return 1.0 - alpha[0]


def letters(group: dict, where: str = "A common-cause group") -> list[float]:
    """``[beta, gamma, ...]`` of an MGL group (``[beta]`` for a beta-factor
    one), each checked from 0 to 1 (beta above 0 and below 1)."""
    raw = group.get("mgl") or []
    if not isinstance(raw, list):
        raise AnalysisError(f"{where}: its MGL letters must be a list (gamma, delta, …).")
    out = [float(group.get("beta"))]
    for i, v in enumerate(raw, start=1):
        try:
            x = float(v)
        except (TypeError, ValueError):
            x = float("nan")
        if isinstance(v, bool) or not math.isfinite(x) or not 0.0 <= x <= 1.0:
            name = NAMES[i] if i < len(NAMES) else f"letter {i + 1}"
            raise AnalysisError(f"{where}: {name} must be a probability from 0 to 1.")
        out.append(x)
    return out


def group_model(group: dict, count: int, basis: str, where: str = "A common-cause group"):
    """RePyability's model of a group of ``count`` members: ``BetaFactor`` or
    ``MGL``. Raises :class:`AnalysisError` when an MGL group's letters don't
    fit its size."""
    from repyability.rbd.ccf import MGL, AlphaFactor, BetaFactor, Shocks

    if is_shocks(group):
        rate, p, lethal = shocks(group, where)
        return Shocks(rate, p, lethal)
    if is_alpha(group):
        values = alphas(group, where)
        if len(values) != count:
            raise AnalysisError(
                f"{where}: an alpha-factor group of {count} members needs {count} alpha factors "
                f"(alpha_1 to alpha_{count}); it has {len(values)}. Set them in the group's dialog.")
        scheme = testing(group, where)
        return AlphaFactor(values, basis=basis, **({"testing": scheme} if scheme != "staggered" else {}))
    beta = float(group.get("beta"))
    if not is_mgl(group):
        return BetaFactor(beta, basis=basis)
    values = letters(group, where)
    if len(values) != count - 1:
        raise AnalysisError(
            f"{where}: a multiple Greek letter group of {count} members needs {count - 1} letters "
            f"({', '.join(NAMES[:count - 1])}); it has {len(values)}. Set them in the group's dialog.")
    return MGL(*values, basis=basis)


def overlap_errors(graph: dict, labels: Optional[dict] = None) -> list[str]:
    """One error per block in more than one common-cause group (FSE-J01).
    RePyability refuses a block in two groups ("appears in more than one CCF
    group"); the builder now edits the existing group instead, so this
    catches a diagram saved before, or written through the API."""
    if labels is None:
        labels = {n.get("id"): (n.get("data") or {}).get("label") or n.get("id")
                  for n in graph.get("nodes") or []}
    groups = [list(dict.fromkeys(g.get("members") or [])) for g in graph.get("ccf_groups") or []]
    groups = [m for m in groups if len(m) >= 2]
    seen: dict = {}
    for i, members in enumerate(groups):
        for m in members:
            seen.setdefault(m, []).append(i)
    out = []
    for m, where in seen.items():
        if len(where) < 2:
            continue
        name = labels.get(m, str(m))
        others = []
        for i in where:
            mates = [labels.get(x, str(x)) for x in groups[i] if x != m]
            others.append(", ".join(mates))
        out.append(
            f"{name} is in {len(where)} common-cause groups (with {'; and with '.join(others)}). A block can be "
            "in only one group: edit that group to change its members or model, or remove the extra one "
            "(Common-cause groups in the builder).")
    return out


def held_errors(graph: dict, labels: Optional[dict] = None) -> list[str]:
    """One error per group with a block set to working or failed, in a non-repairable diagram:
    RePyability doesn't work a group out with one of its blocks held. Said by the check, so the
    diagram isn't "Valid" until Calculate, and by Calculate in the same words."""
    nodes = {n.get("id"): n.get("data") or {} for n in graph.get("nodes") or []}
    names = labels or {nid: d.get("label") or nid for nid, d in nodes.items()}
    out = []
    for g in graph.get("ccf_groups") or []:
        if is_shocks(g) or not (is_mgl(g) or is_alpha(g) or 0.0 < (effective_beta(g) or 0.0) < 1.0):
            continue  # shocks take a held block; a group with no beta is left out
        members = [m for m in dict.fromkeys(g.get("members") or []) if m in nodes]
        held = [m for m in members if nodes[m].get("state") in ("working", "failed")]
        if len(members) < 2 or not held:
            continue
        name = names.get(held[0], str(held[0]))
        mates = ", ".join(names.get(m, str(m)) for m in members if m != held[0])
        out.append(
            f"{name} is set to {nodes[held[0]]['state']} and is in a common-cause group with {mates}. The two can't "
            "be worked out together yet: set its status back to Not set, or take it out of the group "
            "(Common-cause groups in the builder).")
    return out


def errors(graph: dict, labels: dict) -> list[str]:
    """The Validate step's errors on the groups' MGL letters and alpha factors."""
    out = []
    for g in graph.get("ccf_groups") or []:
        if not (is_mgl(g) or is_alpha(g) or is_shocks(g)):
            continue
        members = list(dict.fromkeys(m for m in g.get("members") or [] if m in labels))
        where = f"Common-cause group ({', '.join(labels.get(m, str(m)) for m in members)})"
        if is_shocks(g):
            try:
                shocks(g, where)
            except AnalysisError as exc:
                out.append(client_message(exc))
            if len(members) > SHOCK_MAX_MEMBERS:
                out.append(f"{where}: a shock group takes at most {SHOCK_MAX_MEMBERS} members.")
            if graph.get("repairable"):
                out.append(SHOCKS_REPAIRABLE.format(where=where))
            continue
        if is_alpha(g):
            try:
                values = alphas(g, where)
                testing(g, where)
            except (AnalysisError, TypeError, ValueError) as exc:
                out.append(client_message(exc))
                continue
            if len(members) >= 2 and len(values) != len(members):
                out.append(f"{where}: an alpha-factor group of {len(members)} members needs {len(members)} "
                           f"alpha factors (alpha_1 to alpha_{len(members)}); it has {len(values)}.")
            continue
        try:
            values = letters(g, where)
        except (AnalysisError, TypeError, ValueError) as exc:
            out.append(client_message(exc))
            continue
        if len(members) >= 2 and len(values) != len(members) - 1:
            out.append(f"{where}: a multiple Greek letter group of {len(members)} members needs "
                       f"{len(members) - 1} letters ({', '.join(NAMES[:len(members) - 1])}); it has {len(values)}.")
    return out


def describe(group: dict) -> str:
    """"β = 0.1, γ = 0.3 (MGL)", "α = 0.95, 0.035, 0.015 (alpha factor)", "shocks at 2e-05 per unit
    of time" or "β = 0.1"."""
    if is_shocks(group):
        try:
            rate, p, lethal = shocks(group)
        except AnalysisError:
            return f"shocks {group.get('shocks')}"
        tail = f", each failing a member with chance {p:g}" if p < 1 else ""
        tail += f", and {lethal:g} per unit of time failing all of them" if lethal else ""
        return f"shocks at {rate:g} per unit of time{tail}"
    if is_alpha(group):
        try:
            values = alphas(group)
            scheme = testing(group)
        except (AnalysisError, TypeError, ValueError):
            return f"α = {group.get('alpha')}"
        tail = ", non-staggered" if scheme == "non-staggered" else ""
        return f"α = {', '.join(f'{v:g}' for v in values)} (alpha factor{tail})"
    try:
        values = letters(group)
    except (AnalysisError, TypeError, ValueError):
        return f"β = {group.get('beta')}"
    text = ", ".join(f"{GREEK[i] if i < len(GREEK) else NAMES[i]} = {v:g}" for i, v in enumerate(values))
    return text + (" (multiple Greek letter)" if len(values) > 1 else "")


def script_expr(group: dict, basis: str) -> str:
    """The model call "Download as Python" writes for a group (the basis
    only when it isn't RePyability's default, the probability)."""
    if is_shocks(group):
        rate, p, lethal = shocks(group)
        return f"Shocks(rate={rate!r}, p={p!r}" + (f", lethal_rate={lethal!r}" if lethal else "") + ")"
    tail = "" if basis == "probability" else f", basis={basis!r}"
    if is_alpha(group):
        scheme = testing(group)
        tail = (f", testing={scheme!r}" if scheme != "staggered" else "") + tail
        return f"AlphaFactor([{', '.join(repr(v) for v in alphas(group))}]{tail})"
    values = letters(group)
    if not is_mgl(group):
        return f"BetaFactor({values[0]!r}{tail})"
    return f"MGL({', '.join(repr(v) for v in values)}{tail})"


def document_model(group: dict, basis: str) -> dict:
    """The group's model as RePyability's ``rbd_to_dict`` writes it."""
    if is_shocks(group):
        rate, p, lethal = shocks(group)
        return {"kind": "shocks", "rate": rate, "p": p, "lethal_rate": lethal}
    if is_alpha(group):
        # RePyability's rbd_from_dict reads "testing" on every alpha-factor group.
        out = {"kind": "alpha_factor", "alphas": alphas(group), "testing": testing(group)}
        if basis != "probability":
            out["basis"] = basis
        return out
    values = letters(group)
    if not is_mgl(group):
        out = {"kind": "beta_factor", "beta": values[0]}
    else:
        out = {"kind": "mgl", "letters": values}
    if basis != "probability":
        out["basis"] = basis
    return out


def from_document(model: dict) -> Optional[dict]:
    """``{"beta", "mgl"?}`` from a RePyability document's group model (beta
    factor or MGL), ``{"alpha", "testing"?, "beta"}`` from an alpha-factor
    one, or None when it isn't one Reliafy can hold."""
    if not isinstance(model, dict):
        return None
    kind = model.get("kind")
    if kind == "shocks":
        group = {"shocks": {"rate": model.get("rate"), "p": model.get("p", 1.0),
                            **({"lethal_rate": model["lethal_rate"]} if model.get("lethal_rate") else {})}}
        try:
            shocks(group)
        except AnalysisError:
            return None
        return group
    if model.get("shocks") not in (None, "exclusive"):
        return None  # independent shocks: Reliafy's groups use exclusive ones (RePyability's default)
    if kind == "alpha_factor":
        group = {"alpha": model.get("alphas")}
        if model.get("testing") not in (None, "staggered"):
            group["testing"] = model.get("testing")
        try:
            values = alphas(group)
            scheme = testing(group)
        except (AnalysisError, TypeError, ValueError):
            return None
        beta = implied_beta(values, scheme)
        if not 0 < beta < 1:
            return None
        return {**group, "alpha": values, "beta": beta}
    if kind == "beta_factor":
        values = [model.get("beta")]
    elif kind == "mgl":
        values = model.get("letters")
        if not isinstance(values, list) or not values:
            return None
    else:
        return None
    try:
        numbers = [float(v) for v in values]
    except (TypeError, ValueError):
        return None
    if any(isinstance(v, bool) for v in values) or not all(math.isfinite(x) and 0 <= x <= 1 for x in numbers):
        return None
    if not 0 < numbers[0] < 1:
        return None
    out: dict = {"beta": numbers[0]}
    if len(numbers) > 1:
        out["mgl"] = numbers[1:]
    if model.get("shocks") not in (None, "exclusive"):
        return None  # independent shocks: Reliafy's groups use exclusive ones (RePyability's default)
    return out


def effective_beta(group) -> Optional[float]:
    """The share of each member's failures a group puts down to the shared
    cause: its ``beta``, or for an alpha-factor group the one its alpha
    factors imply (raising :class:`AnalysisError` when they're wrong). None
    when a beta isn't a number."""
    if not isinstance(group, dict) or is_shocks(group):
        return None
    if is_alpha(group):
        return implied_beta(alphas(group), testing(group))
    try:
        return float(group.get("beta"))
    except (TypeError, ValueError):
        return None
