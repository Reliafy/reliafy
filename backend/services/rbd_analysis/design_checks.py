"""Warnings about how a diagram is drawn: redundancy drawn in series, copies in parallel,
switches, common-cause groups.
"""

from __future__ import annotations

import re
from itertools import combinations
from typing import Optional

from backend.services import rbd_one_shot, rbd_repeats

from backend.services.rbd_analysis.common import AnalysisError
from backend.services.rbd_analysis.ccf import ccf_basis
from backend.services.rbd_analysis.unit_checks import unit_warnings


_REDUNDANCY_WORDS = re.compile(r"\b(duty|stand-?by|spare|back-?up|redundant)\b", re.I)
# A trailing unit identifier: "Pump A", "Pump-2", "P2", "Train ii", "Fan left":
# a token after separators, or a number straight after the name.
_UNIT_TOKEN = re.compile(r"[a-h]|\d+|i{1,3}|iv|left|right|port|starboard|north|"
                         r"south|east|west|primary|secondary|upper|lower")
_UNIT_SEPARATORS = "-_#/."
_STEM_END = frozenset("abcdefghijklmnopqrstuvwxyz0123456789")
_BLOCK_TYPES = ("component", "series", "parallel", "standby", "subsystem", "loadshare")
#: The builder's own names for a new block ("Component 3"): not a user's
#: naming, so no sign of a redundant pair (#289).
_AUTO_LABEL = re.compile(r"^\s*component\s+\d+\s*$", re.I)
#: Blocks that are themselves redundancy: a "duty/standby" in their label
#: describes their own units, not a partner wired next to them (#183).
_REDUNDANT_TYPES = ("parallel", "standby", "loadshare")


def _drop_parentheticals(text: str) -> str:
    """``text`` with each "(...)" replaced by a space; an unclosed "(" stays."""
    out, i = [], 0
    while True:
        start = text.find("(", i)
        end = text.find(")", start + 1) if start >= 0 else -1
        if end < 0:
            out.append(text[i:])
            return "".join(out)
        out.append(text[i:start] + " ")
        i = end + 1


def _unit_split(s: str) -> Optional[tuple[str, str]]:
    """``(stem, unit)`` when ``s`` ends in a unit identifier (``_UNIT_TOKEN``
    after separators, or digits straight after the name), else None. The
    shortest stem ending in a letter or digit wins. Read by hand from the
    end, so the time taken grows only with the label's length."""
    def is_sep(ch: str) -> bool:
        return ch.isspace() or ch in _UNIT_SEPARATORS

    n, found, unit = len(s), None, None
    # A token after separators: the trailing run of non-separators.
    j = n
    while j > 0 and not is_sep(s[j - 1]):
        j -= 1
    i = j
    while i > 0 and is_sep(s[i - 1]):
        i -= 1
    if j < n and i < j and i > 0 and s[i - 1] in _STEM_END and _UNIT_TOKEN.fullmatch(s[j:]):
        found, unit = i, s[j:]
    # Digits straight after the name ("p2"): the earliest split leaving only digits.
    d = n
    while d > 0 and s[d - 1].isdecimal():
        d -= 1
    for k in range(max(d, 1), n):
        if found is not None and k >= found:
            break
        if s[k - 1] in _STEM_END:
            found, unit = k, s[k:]
            break
    return None if found is None else (s[:found], unit)


def _label_stem(label: str) -> tuple[str, Optional[str]]:
    """``(stem, unit suffix)`` of a block label, ignoring parentheticals and
    redundancy words: "Pump B (standby)" -> ("pump", "b")."""
    s = _drop_parentheticals(str(label or "").lower())
    s = re.sub(r"\s+", " ", _REDUNDANCY_WORDS.sub(" ", s)).strip(" -_#/.")
    split = _unit_split(s)
    if split is None:
        return s, None
    return split[0].strip(" -_#/."), split[1]


def series_redundancy_warnings(graph: dict, labels: Optional[dict] = None) -> list:
    """Warn (never block) when blocks wired directly in series look like
    redundant units — labels that differ only by a trailing A/B, 1/2, i/ii,
    left/right…, or that call one of them duty/standby/spare/backup/redundant.
    Redundancy wired in series makes the system look far less reliable than
    it is. Only directly adjacent series blocks (the one's sole output feeding
    the other's sole input) are compared, to keep false positives low; and a
    standby, parallel or load-sharing block's own "duty/standby" label
    describes its units, so it doesn't count (#183).

    One warning per run of like blocks: "Motor 1" to "Motor 4" in a row is one
    thing to check, not three pairs."""
    return [text for _, text in series_redundancy_runs(graph, labels)]


def series_redundancy_runs(graph: dict, labels: Optional[dict] = None) -> list:
    """Each :func:`series_redundancy_warnings` warning with the blocks it is
    about: ``[(node ids in order, warning text)]``."""
    nodes = {n.get("id"): n for n in graph.get("nodes") or []}
    edges = [(e.get("source"), e.get("target")) for e in graph.get("edges") or []
             if e.get("source") in nodes and e.get("target") in nodes]
    outdeg: dict = {}
    indeg: dict = {}
    for s, t in edges:
        outdeg[s] = outdeg.get(s, 0) + 1
        indeg[t] = indeg.get(t, 0) + 1

    def label(nid):
        return (labels or {}).get(nid) or (nodes[nid].get("data") or {}).get("label") or str(nid)

    # Each flagged pair, by its first block: (second block, why, what makes a run of it).
    flagged: dict = {}
    for s, t in edges:
        if s in flagged or outdeg.get(s) != 1 or indeg.get(t) != 1:
            continue
        if nodes[s].get("type") not in _BLOCK_TYPES or nodes[t].get("type") not in _BLOCK_TYPES:
            continue
        la, lb = label(s), label(t)
        # Said on the tree to be every one needed (a set where all are needed): answered, no warning.
        said = (nodes[s].get("data") or {}).get("all_needed")
        if said and said == (nodes[t].get("data") or {}).get("all_needed"):
            continue
        auto = bool(_AUTO_LABEL.match(la) or _AUTO_LABEL.match(lb))
        (stem_a, tok_a), (stem_b, tok_b) = _label_stem(la), _label_stem(lb)
        if not auto and stem_a and stem_a == stem_b and tok_a != tok_b:
            flagged[s] = (t, "named as units of one item, with a different unit suffix", ("stem", stem_a))
        elif any(_REDUNDANCY_WORDS.search(lab) and nodes[nid].get("type") not in _REDUNDANT_TYPES
                 for nid, lab in ((s, la), (t, lb))):
            flagged[s] = (t, "one is labelled duty, standby, spare, backup or redundant", ("word",))

    out = []
    follows = {(t, kind) for t, _, kind in flagged.values()}
    for s, (t, why, kind) in flagged.items():
        if (s, kind) in follows:
            continue  # inside a run: told from its first block
        run = [s, t]
        while run[-1] in flagged and flagged[run[-1]][2] == kind and flagged[run[-1]][0] not in run:
            run.append(flagged[run[-1]][0])
        names = [f"“{label(nid)}”" for nid in run]
        if len(run) == 2:
            out.append((run, (
                f"{names[0]} and {names[1]} are wired in series ({why}): are both needed? If either one can do "
                "the job, put them in parallel (or use a standby or k-of-n node); if both must work, mark them "
                "both needed and this isn't asked again.")))
        else:
            out.append((run, (
                f"{', '.join(names[:-1])} and {names[-1]} are wired in series ({why}): are all of them needed? "
                "If fewer than all of them can do the job, put them in parallel (or use a standby or k-of-n node); "
                "if every one must work, mark them all needed and this isn't asked again.")))
    return out


def _copy_named(la: str, lb: str) -> bool:
    """Whether two labels could name one part drawn twice: the same label, or one
    the other's name with a bare copy number ("Power supply", "Power supply 2").
    Labels that differ by a unit suffix ("Pump A", "Pump B"; "Motor 1", "Motor 2";
    left/right) name separate units, so they never do."""
    a = re.sub(r"\s+", " ", str(la or "").lower()).strip()
    b = re.sub(r"\s+", " ", str(lb or "").lower()).strip()
    if a == b:
        return True
    short, long_ = sorted((a, b), key=len)
    return bool(short) and re.fullmatch(re.escape(short) + r"[ _#-]*\d+", long_) is not None


def _separate_pairs(graph: dict) -> set:
    """Pairs the user has said are separate units ("They're separate units": a component's
    ``data.separate_from``, the ids it isn't a copy of), as frozensets: never asked about again."""
    out = set()
    for n in graph.get("nodes") or []:
        for other in (n.get("data") or {}).get("separate_from") or []:
            out.add(frozenset((str(n.get("id")), str(other))))
    return out


def parallel_copies(graph: dict, labels: Optional[dict] = None) -> list[dict]:
    """Components that look like one part drawn twice on parallel paths, counted as two::

        [{"ids": [original id, copy id], "labels": [..], "message": str}]

    A pair is two ordinary (not repeated) components with the same life model whose labels could
    name one part drawn twice (:func:`_copy_named`: "Power supply", "Power supply 2"; never "Pump A",
    "Pump B"), where neither feeds the other (so they're on parallel paths) but they aren't a plain
    side-by-side pair either: a pair fed by the same blocks and feeding the same blocks is ordinary
    redundancy (two of these pumps), which "Copy of it beside it" makes. A repeat block counts as
    its original when the feeds are compared, so two pumps fed by one supply drawn once plus a
    repeat are such a plain pair. One supply feeding two trains, drawn once in each train, is the
    case caught: as drawn it is two independent supplies. A question only: two identical trains
    each with their own supply are drawn the same way, and a pair the user marked as separate
    units (a component's ``data.separate_from``) is never asked again. Repeat block is the fix
    (non-repairable diagrams; a repairable diagram can't take repeats, so it isn't asked there)."""
    if graph.get("repairable") or isinstance(graph.get("network"), dict):
        return []
    import json

    nodes = {n.get("id"): n for n in graph.get("nodes") or [] if n.get("id") is not None}

    def unit(nid):
        """A repeat block stands for its original: one unit, wherever it is drawn."""
        orig = rbd_repeats.repeat_of(nodes[nid])
        return orig if orig is not None and orig in nodes else nid

    succ: dict = {}
    pred: dict = {}
    for e in graph.get("edges") or []:
        s, t = e.get("source"), e.get("target")
        if s in nodes and t in nodes:
            succ.setdefault(s, set()).add(t)
            pred.setdefault(t, set()).add(s)

    def label(nid):
        return (labels or {}).get(nid) or (nodes[nid].get("data") or {}).get("label") or str(nid)

    groups: dict = {}
    for nid, node in nodes.items():
        data = node.get("data") or {}
        if node.get("type") != "component" or rbd_repeats.repeat_of(node) is not None:
            continue
        if data.get("state") in ("working", "failed") or not data.get("model"):
            continue
        if nid not in succ or nid not in pred:
            continue  # not wired in: the "not connected" check says so
        lab = label(nid)
        if _AUTO_LABEL.match(lab):
            continue
        stem = _label_stem(lab)[0]
        if not stem:
            continue
        key = (stem, json.dumps(data.get("model"), sort_keys=True, default=str))
        groups.setdefault(key, []).append(nid)

    def reach(start):
        seen, todo = set(), [start]
        while todo:
            for nxt in succ.get(todo.pop(), ()):
                if nxt not in seen:
                    seen.add(nxt)
                    todo.append(nxt)
        return seen

    def feeds(nid, side):
        return {unit(x) for x in side.get(nid, ())}

    separate = _separate_pairs(graph)
    out = []
    for ids in groups.values():
        if len(ids) < 2:
            continue
        downstream = {nid: reach(nid) for nid in ids}
        for a, b in combinations(ids, 2):
            if frozenset((str(a), str(b))) in separate:
                continue  # the user said they're separate units
            if not _copy_named(label(a), label(b)):
                continue  # "Pump A" and "Pump B": two units by name
            if b in downstream[a] or a in downstream[b]:
                continue  # in series: the series check's business
            if feeds(a, pred) == feeds(b, pred) and feeds(a, succ) == feeds(b, succ):
                continue  # a plain side-by-side pair: ordinary redundancy
            # The original is the one named without a number ("Power supply" before "Power supply 2").
            first, second = sorted((a, b), key=lambda nid: (_label_stem(label(nid))[1] is not None, label(nid)))
            la, lb = label(first), label(second)
            out.append({"ids": [first, second], "labels": [la, lb], "message": (
                f"“{la}” and “{lb}” have the same model and sit on parallel paths, so they're counted as two "
                f"separate units that fail on their own. Are they the same part drawn twice (one supply "
                f"feeding two trains)? If so, make “{lb}” a Repeat block of “{la}”, and it counts once.")})
            break  # one question per like group is enough
    return out


def parallel_copy_warnings(graph: dict, labels: Optional[dict] = None) -> list:
    """The messages of :func:`parallel_copies`."""
    return [x["message"] for x in parallel_copies(graph, labels)]


def design_warnings(graph: dict, labels: Optional[dict] = None) -> list:
    """Non-blocking modelling warnings that need no analysis: every warning
    here also appears in :func:`validate_graph`'s list."""
    return (unit_warnings(graph, labels) + series_redundancy_warnings(graph, labels)
            + parallel_copy_warnings(graph, labels) + switch_warnings(graph))


def switch_warnings(graph: dict) -> list:
    """A one-shot block wired straight into or out of a standby group: charged on every mission even
    when no changeover happens. If it only acts at a changeover (a switch), its chance belongs in the
    group's chance a spare starts."""
    nodes = {n.get("id"): n for n in graph.get("nodes") or []}
    shots = {b["id"]: b for b in rbd_one_shot.blocks(graph)}
    out = []
    for e in graph.get("edges") or []:
        a, b = e.get("source"), e.get("target")
        pair = (a, b) if a in shots else (b, a) if b in shots else None
        if pair is None or (nodes.get(pair[1]) or {}).get("type") != "standby":
            continue
        shot = shots[pair[0]]
        group = (nodes[pair[1]].get("data") or {}).get("label") or pair[1]
        text = (f"{shot['label']} is a one-shot block in series with the standby group {group}: it is charged on "
                f"every mission, even when no changeover happens. If it only acts at a changeover (a switch), "
                f"multiply its chance into the group's Chance a spare starts instead and remove the block.")
        if text not in out:
            out.append(text)
    return out


def _ccf_symmetry_warnings(graph: dict, labels: dict) -> list:
    """Beta-factor common cause assumes symmetric groups (identical member
    models). Warn when a group's members carry different non-repairable models."""
    out = []
    by_id = {n.get("id"): (n.get("data") or {}) for n in (graph.get("nodes") or [])}

    def _model_key(nid):
        m = (by_id.get(nid) or {}).get("model") or {}
        # Compare the distribution + parameter values (a saved model by its id).
        if m.get("modelId"):
            return ("saved", m.get("modelId"))
        params = tuple(sorted((p.get("name"), round(float(p.get("value")), 6))
                              for p in (m.get("params") or []) if p.get("name") is not None))
        return (m.get("distribution_id"), params)

    for g in graph.get("ccf_groups") or []:
        members = [m for m in (g.get("members") or []) if m in by_id]
        if len(members) < 2 or isinstance(g.get("shocks"), dict):
            continue  # shocks are added to each member's own life, so the members needn't be alike
        keys = {_model_key(m) for m in members}
        if len(keys) > 1:
            names = ", ".join(labels.get(m, str(m)) for m in members)
            out.append(
                f"Common-cause group ({names}) mixes different non-repairable models. The "
                "beta-factor model assumes identical redundant components, so give "
                "them the same model for a meaningful result.")
    return out


def _ccf_basis_checks(graph: dict, labels: dict) -> tuple[list[str], list[str]]:
    """``(errors, warnings)`` on the common-cause groups' basis (#210) in a
    non-repairable diagram: a basis that isn't rate or probability is an
    error; the probability basis is warned of, since over a lifetime it
    overstates a redundant group's reliability and leaves the MTTF undefined."""
    errors, warnings_ = [], []
    for g in graph.get("ccf_groups") or []:
        if not isinstance(g, dict):
            continue
        names = ", ".join(labels.get(m, str(m)) for m in g.get("members") or [])
        try:
            basis = ccf_basis(g)
        except AnalysisError:
            errors.append(f"Common-cause group ({names}): basis must be 'rate' or 'probability'; "
                          f"got {g.get('basis')!r}.")
            continue
        if basis == "probability":
            warnings_.append(
                f"Common-cause group ({names}) splits each member's failure probability (probability "
                "basis): a rare-event model for a short mission or proof-test interval. Over a lifetime it "
                "makes the group more reliable than it is, and the MTTF isn't given — set its basis to rate "
                "for lifetime figures.")
    return errors, warnings_
