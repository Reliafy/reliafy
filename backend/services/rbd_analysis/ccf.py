"""Common-cause groups: the basis of a group's beta, a diagram's groups, RePyability's warning."""

from __future__ import annotations

import re

from repyability.rbd.non_repairable_rbd import NonRepairableRBD
from repyability.rbd.ccf import CCFGroup

from backend.services.rbd_analysis.common import AnalysisError
from backend.services.rbd_analysis.reasons import _with_labels


#: What a common-cause group's beta is a fraction of (RePyability's
#: ``BetaFactor`` basis, #210): each member's failure *rate* — a lifetime
#: model, right over the whole life — or its failure *probability*, the PRA
#: basic-event split, valid only while that probability is small (a mission
#: or a proof-test interval). Both kinds of diagram default to the rate
#: (#226): a repairable diagram's groups are followed over time, and
#: RePyability's chains split a repairable component's failure rate whatever
#: the basis says, so its figures are the same on either.
CCF_BASES = ("rate", "probability")


def ccf_basis(group: dict, repairable: bool = False) -> str:
    """A common-cause group's basis: its own ``basis`` when set, else the
    rate (``repairable`` is kept for callers; both kinds default to the rate
    since #226). Raises :class:`AnalysisError` for a basis that isn't one of
    :data:`CCF_BASES`."""
    basis = (group or {}).get("basis") if isinstance(group, dict) else None
    if basis in (None, ""):
        return "rate"
    if basis not in CCF_BASES:
        raise AnalysisError(
            f"A common-cause group's basis must be 'rate' or 'probability'; got {basis!r}.")
    return basis


def is_shock_node(nid) -> bool:
    """Whether a node is one of a shock group's causes, which RePyability writes into the
    structure as ``("shock", members, first member)``: no block of the diagram."""
    return isinstance(nid, tuple) and len(nid) == 3 and nid[0] == "shock"


def shock_label(nid, labels: dict) -> str:
    """"Shock on A & B": a shock cause in words, by the members it fails."""
    return "Shock on " + " & ".join(labels.get(m, str(m)) for m in nid[1])


def _ccf_groups(graph: dict, reliabilities: dict, repairable: bool = False) -> list:
    """Build RePyability CCFGroups from ``graph['ccf_groups']`` — each a set of
    ≥2 redundant components coupled by a beta-factor shared cause, on the
    group's basis (:func:`ccf_basis`). Groups whose members aren't all
    present (or fewer than two) are skipped."""
    from backend.services import rbd_ccf_models

    overlaps = rbd_ccf_models.overlap_errors(graph)
    if overlaps:
        # Said in the blocks' names, before RePyability refuses it in its own words.
        raise AnalysisError(overlaps[0])
    out = []
    for g in graph.get("ccf_groups") or []:
        # A repeated block (its model is the name of its original) is no member.
        members = [m for m in (g.get("members") or []) if m in reliabilities
                   and not isinstance(reliabilities[m], str)]
        if len(set(members)) < 2:
            continue
        from backend.services import rbd_ccf_models

        if rbd_ccf_models.is_shocks(g):
            # Shocks at a rate of their own, added to the members' own lives: no beta.
            where = "Common-cause group (" + ", ".join(dict.fromkeys(members)) + ")"
            if repairable:
                raise AnalysisError(rbd_ccf_models.SHOCKS_REPAIRABLE.format(where=where))
            out.append(CCFGroup(members=list(dict.fromkeys(members)),
                                model=rbd_ccf_models.group_model(g, len(set(members)), "rate", where)))
            continue
        # An alpha-factor group's beta is the one its alpha factors imply.
        beta = rbd_ccf_models.effective_beta(g)
        if beta is None or not (0.0 < beta < 1.0):
            continue
        members = list(dict.fromkeys(members))
        # The beta factor, the multiple Greek letter model for 3+ (#84), or the alpha factors.

        model = rbd_ccf_models.group_model(g, len(members), ccf_basis(g, repairable))
        out.append(CCFGroup(members=members, model=model))
    return out


def _ccf_bases(rbd) -> set:
    """The bases of the common-cause groups in ``rbd`` and the diagrams
    nested in it (empty without any)."""
    out = {g.model.basis for g in getattr(rbd, "ccf_groups", None) or []}
    for model in (getattr(rbd, "reliabilities", None) or {}).values():
        if isinstance(model, NonRepairableRBD):
            out |= _ccf_bases(model)
    return out


# RePyability's warning that a probability-basis group is evaluated past the
# small probabilities it is meant for (see :func:`_ccf_warning`).
_CCF_WARNING = re.compile(r"^Common-cause group \[")


def _ccf_warning(text: str, labels: dict) -> str:
    """RePyability's common-cause validity warning in Reliafy's words: the
    blocks by label, and the fix as the group's basis rather than a call."""
    text = _with_labels(text, labels)
    text = re.sub(r"^Common-cause group \[(.*?)\] \(BetaFactor\(beta=([^,)]+)\)\)",
                  r"Common-cause group (\1; β = \2, probability basis)", text)
    # RePyability 0.20 names the basis it is about ("(basis='probability', the default)") and says
    # when a lifetime applies ("Over a lifetime (Q past 0.1, an MTTF, a simulation), ..."): both in
    # Python, so they go too.
    text = re.sub(r" \(basis='probability', the default\)", "", text)
    return re.sub(r"Over a lifetime(?: \([^)]*\))?, split the failure rate: .*$",
                  "For lifetime figures, set the group's basis to rate (Reliafy's default).", text)
