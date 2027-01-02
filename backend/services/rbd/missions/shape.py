"""A mission as it is stored on its diagram: the names and limits, reading the stored list, and
the mission an RBD of its own belongs to.
"""

from __future__ import annotations

import re
from typing import Optional

from backend.services import rbd_phases

#: The diagram's own mission (``graph["phases"]``) read as one of its missions.
LEGACY_ID = "mission"
LEGACY_NAME = "Mission"
MAX_MISSIONS = 20
MAX_NAME = 80
_ID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


class MissionError(ValueError):
    """A mission that can't be read or saved (user-facing text)."""


# ---- the stored shape ------------------------------------------------------------------------

def _name(raw, what: str = "A mission") -> str:
    name = " ".join(str(raw or "").split())[:MAX_NAME]
    if not name:
        raise MissionError(f"{what} needs a name.")
    return name


def _phases(raw, where: str) -> list[dict]:
    try:
        return rbd_phases.parse_phases(raw or [])
    except rbd_phases.PhaseError as exc:
        raise MissionError(f"{where}: {exc}") from None


def parse_missions(raw) -> list[dict]:
    """``graph["missions"]`` in its clean stored shape. Raises :class:`MissionError`."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise MissionError("missions must be a list of {id, name, phases}.")
    if len(raw) > MAX_MISSIONS:
        raise MissionError(f"a diagram can have at most {MAX_MISSIONS} missions.")
    out, ids, names = [], {LEGACY_ID}, set()
    for i, m in enumerate(raw):
        if not isinstance(m, dict):
            raise MissionError(f"mission {i + 1} must be an object with an id, a name and phases.")
        mid = str(m.get("id") or "")
        if not _ID.match(mid) or mid in ids:
            raise MissionError(f"mission {i + 1} needs an id of its own (letters, digits, - and _).")
        ids.add(mid)
        name = _name(m.get("name"), f"Mission {i + 1}")
        if name.casefold() in names:
            raise MissionError(f"two missions are named “{name}”: give each its own name.")
        names.add(name.casefold())
        out.append({"id": mid, "name": name, "phases": _phases(m.get("phases"), f"mission “{name}”")})
    return out


def mission_of(graph: dict) -> Optional[dict]:
    """The position a mission's own RBD belongs to ({position_id}, built_in_series true when its
    blocks were put in series from the tree, which doesn't say what's redundant, and from_rbd: the
    diagram it was copied from), or None for any other diagram."""
    raw = (graph or {}).get("mission_of")
    if not isinstance(raw, dict):
        return None
    pid = str(raw.get("position_id") or "").strip()
    if not pid:
        return None
    # from_rbd: the position's diagram it was started from (a copy), so the RBD list shows it under that one.
    src = str(raw.get("from_rbd") or "").strip()
    # on_link: the position's model row the mission was started on (its RBD copied, or its model in
    # use as the one block), and built_from (copy, tree or model): where the Explorer's Models tab
    # shows the mission, as a row under that model.
    on = str(raw.get("on_link") or "").strip()
    built = raw.get("built_from") if raw.get("built_from") in ("copy", "tree", "model") else None
    # ref: the caller's own key for a mission made over the API, so a re-run finds it again.
    ref = " ".join(str(raw.get("ref") or "").split())[:80]
    # from_design: a built item's copy of its design's mission (built_missions.py): the design's
    # mission RBD and position, and the fingerprints that say whether either changed since.
    fd = raw.get("from_design") if isinstance(raw.get("from_design"), dict) else None
    design = {k: str(fd[k])[:80] for k in ("rbd_id", "position_id", "design_hash", "copy_hash")
              if fd.get(k)} if fd else {}
    # wired_from_tree: the redundancy sets a mission built in series took from the tree once the tree
    # said them (position_models.follow_tree_redundancy), in words, so its answers say so.
    wired = [" ".join(str(x).split())[:160] for x in raw.get("wired_from_tree") or [] if str(x).strip()][:8] \
        if isinstance(raw.get("wired_from_tree"), list) else []
    return {"position_id": pid[:80], **({"built_in_series": True} if raw.get("built_in_series") is True else {}),
            **({"wired_from_tree": wired} if wired else {}),
            **({"from_rbd": src[:80]} if src else {}), **({"on_link": on[:80]} if on else {}),
            **({"built_from": built} if built else {}), **({"ref": ref} if ref else {}),
            **({"from_design": design} if design.get("rbd_id") else {})}


def duration(phases: list) -> float:
    return float(sum(float(p.get("duration") or 0) for p in phases or []))
