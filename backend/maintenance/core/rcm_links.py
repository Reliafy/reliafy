"""Reading the links between functional failures (over Maintenance._rcm_index)."""

from __future__ import annotations

from backend.maintenance import rcm_decisions


# ---- reading the links (over Maintenance._rcm_index) -------------------------------
# A functional failure is *covered* when everything under it is answered: its own
# failure modes (each with a decision) and the lower functional failures it
# results from (each covered in turn), and there's at least one of either. A link
# counts only while its cause is live, on a live position on the same tree as the
# effect's (inside it, beside it or the same one). The walk keeps the failures
# already on it, so a loop (refused when linking; only possible from two links
# written at the same moment) never hangs a read; each read memoises what it
# worked out, so a cause shared by many effects costs once.

def _rcm_root(index: dict, pid: str) -> str:
    """The top of a position's tree (itself when it has no parent)."""
    memo = index["memo"].setdefault("root", {})
    if pid not in memo:
        up = _rcm_ancestry(index, pid)
        memo[pid] = up[-1] if up else pid
    return memo[pid]


def _rcm_counts(index: dict, effect_id: str, cause_id: str) -> bool:
    """Whether a link counts: the cause live, on a live position on the effect's tree."""
    ep, cp = index["ff_pos"].get(effect_id), index["ff_pos"].get(cause_id)
    if not ep or not cp or cp not in index["positions"] or index["positions"][cp].get("retired"):
        return False
    return _rcm_root(index, ep) == _rcm_root(index, cp)


def _rcm_below(index: dict, ff_id: str) -> list[str]:
    """The causes of a functional failure that count."""
    return [c for c in index["causes_of"].get(ff_id, ()) if _rcm_counts(index, ff_id, c)]


def _rcm_covered(index: dict, ff_id: str, walk: frozenset = frozenset()) -> bool:
    memo = index["memo"].setdefault("covered", {})
    if ff_id in memo:
        return memo[ff_id]
    own = index["own"].get(ff_id, [])
    walk = walk | {ff_id}
    below = [c for c in _rcm_below(index, ff_id) if c not in walk]
    ok = bool(own or below) and all(m.get("outcome") for m in own) and \
        all(_rcm_covered(index, c, walk) for c in below)
    memo[ff_id] = ok
    return ok


def _rcm_chain(index: dict, ff_id: str) -> set:
    """The failure modes reachable from a functional failure: its own and, through
    the links that count, every one below, each once however many paths reach it."""
    memo = index["memo"].setdefault("chain", {})
    if ff_id not in memo:
        modes, seen, stack = set(), set(), [ff_id]
        while stack:
            at = stack.pop()
            if at in seen:
                continue
            seen.add(at)
            modes.update(m["id"] for m in index["own"].get(at, []))
            stack.extend(_rcm_below(index, at))
        memo[ff_id] = modes
    return memo[ff_id]


def _rcm_rollup(index: dict, mode_ids: set) -> dict:
    """Counts over a set of failure modes, in the worksheet's roll-up keys."""
    from backend.maintenance.service import Maintenance  # here, not at the top: service imports this module
    modes = [index["mode"][m] for m in mode_ids if m in index["mode"]]
    return {
        "modes": len(modes),
        "undecided": sum(1 for m in modes if not m.get("outcome")),
        "tasks": sum(1 for m in modes if m["id"] in index["tasks_of"]),
        # A decision that schedules work with no live task to do it (the task
        # was retired or unlinked): shown, never a gate.
        # A combination counts when any of its scheduled tasks has gone.
        "scheduled_without_task": sum(1 for m in modes if Maintenance._members_without_task(
            m, {t["id"] for t in index["tasks_of"].get(m["id"], [])})),
        "hidden": sum(1 for m in modes if rcm_decisions.mode_consequence(m)[0]),
        "safety": sum(1 for m in modes if rcm_decisions.mode_consequence(m)[1] in rcm_decisions.SERIOUS),
        "mode_ids": sorted(m["id"] for m in modes),
    }


def _shares(index: dict, mode_id: str):
    """``shares(task_id)`` for a mode's decision view: how many other live modes
    each of its tasks serves (from the index's counts)."""
    return lambda task_id: max(0, index["serves"].get(task_id, 1) - 1)


def _rcm_place(index: dict, ff_id: str) -> tuple:
    """Where a functional failure is in tree order: its position's path of names,
    then its function's order, then its own."""
    pid = index["ff_pos"].get(ff_id)
    path = [pid, *_rcm_ancestry(index, pid)][::-1] if pid else []
    names = tuple(str((index["positions"].get(x) or {}).get("name") or "").lower() for x in path)
    fn = index["fn"].get(index["ff_fn"].get(ff_id)) or {}
    ff = index["ff"].get(ff_id) or {}
    return names, fn.get("order") or 0, ff.get("order") or 0, str(ff.get("text") or "").lower()


def _rcm_ancestry(index: dict, pid: str) -> list:
    out, at, seen = [], index["parent"].get(pid), set()
    while at and at not in seen:
        seen.add(at)
        out.append(at)
        at = index["parent"].get(at)
    return out


def _rcm_end(index: dict, ff_id: str) -> dict:
    pid = index["ff_pos"][ff_id]
    return {"id": ff_id, "text": index["ff"][ff_id]["text"],
            "position": {"id": pid, "name": (index["positions"].get(pid) or {}).get("name", "")}}


def _rcm_links(index: dict, ff_id: str) -> dict:
    """What a read says about a functional failure's links: whether it's covered,
    whether it's explained below (counted causes and no failure modes of its own),
    its causes (each with whether it counts, ``inside``, whether it's covered and
    its chain's roll-up), its effects, and ``below``: the roll-up of every failure
    mode under its counted causes (None without any)."""
    causes = sorted((c for c in index["causes_of"].get(ff_id, ()) if c in index["ff_pos"]),
                    key=lambda c: _rcm_place(index, c))
    effects = sorted((e for e in index["effects_of"].get(ff_id, ())
                      if e in index["ff_pos"] and not (index["positions"].get(index["ff_pos"][e]) or {}).get("retired")),
                     key=lambda e: _rcm_place(index, e))
    counted = _rcm_below(index, ff_id)
    below = set().union(*(_rcm_chain(index, c) for c in counted)) if counted else None
    return {
        "covered": _rcm_covered(index, ff_id),
        "explained_below": bool(counted) and not index["own"].get(ff_id),
        "causes": [{**_rcm_end(index, c), "inside": _rcm_counts(index, ff_id, c),
                    "covered": _rcm_counts(index, ff_id, c) and _rcm_covered(index, c),
                    "chain": _rcm_rollup(index, _rcm_chain(index, c))} for c in causes],
        "effects": [{**_rcm_end(index, e), "inside": _rcm_counts(index, e, ff_id)} for e in effects],
        "below": _rcm_rollup(index, below) if below is not None else None,
    }
