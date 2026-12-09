"""Projectors: product structure (parts made of parts), and reading it."""

from __future__ import annotations

from backend.maintenance.store import GraphStore


# ---- product structure: parts made of parts (#435) -------------------------------------
# (:Part)-[:CONTAINS {qty, ref}]->(:Part): how many of the child go into one of the parent,
# and an optional reference designator or position-in-assembly label. A part's indenture
# level is a plain field (part.updated), one of the workspace's list (a PartLevels node).

MAX_COMPONENTS_EACH = 500  # lines in one part's structure
MAX_STRUCTURE_LEVELS = 20  # parts nested inside parts, top to bottom
MAX_PART_LEVELS = 30  # names on the indenture level list
MAX_TREE_NODES = 2_000  # rows drawn in one structure tree (a shared assembly is drawn wherever it's used)
DEFAULT_PART_LEVELS = ("System", "Subsystem", "Assembly", "LRU", "SRU", "Component")


def part_levels_id(org: str) -> str:
    """The id a new node holding an organisation's indenture level list gets."""
    import hashlib

    return "part-levels-" + hashlib.sha256(org.encode()).hexdigest()[:16]


def part_levels_node(s: GraphStore, org: str) -> dict | None:
    """The node holding the organisation's indenture level list, if any: by its
    id, or the one PartLevels node a graph projected before the id changed has."""
    node = s.node(org, part_levels_id(org), "PartLevels")
    if node is None:
        node = next(iter(sorted(s.nodes(org, "PartLevels"), key=lambda n: n["id"])), None)
    return node


def _part_levels_set(s: GraphStore, org: str, p: dict) -> None:
    """The indenture level list, replaced; a level renamed on the way renames it on
    the parts at it."""
    node = part_levels_node(s, org)
    if node is None:
        s.put_node(org, part_levels_id(org), "PartLevels", {"levels": p["levels"]})
    else:
        s.patch_node(org, node["id"], {"levels": p["levels"]})
    renamed = p.get("renamed") or {}
    if renamed:
        for pt in s.nodes(org, "Part"):
            if pt.get("level") in renamed:
                s.patch_node(org, pt["id"], {"level": renamed[pt["level"]]})


def _component_added(s: GraphStore, org: str, p: dict) -> None:
    s.put_edge(org, "CONTAINS", p["parent_id"], p["child_id"], {"qty": p["qty"], "ref": p.get("ref", "")})


def _component_updated(s: GraphStore, org: str, p: dict) -> None:
    props = s.edge(org, "CONTAINS", p["parent_id"], p["child_id"]) or {}
    s.put_edge(org, "CONTAINS", p["parent_id"], p["child_id"], {**props, **p["changes"]})


def _component_removed(s: GraphStore, org: str, p: dict) -> None:
    s.delete_edge(org, "CONTAINS", p["parent_id"], p["child_id"])


def _ref_labels(props: dict) -> list[str]:
    """A line's ref as separate labels ("B1, B2" -> ["B1", "B2"])."""
    return [x.strip() for x in str(props.get("ref") or "").replace(";", ",").split(",") if x.strip()]


def structure_path(start: str, target: str, children) -> list[str] | None:
    """The part ids from ``start`` down to ``target`` (both included) through
    ``children(id)``, or None when ``target`` isn't inside ``start``."""
    stack, seen = [(start, [start])], {start}
    while stack:
        at, path = stack.pop()
        if at == target:
            return path
        for child in children(at):
            if child not in seen:
                seen.add(child)
                stack.append((child, path + [child]))
    return None


def structure_heights(ids, children) -> dict[str, int]:
    """For each part, how many levels its structure has below it (0: none), through
    ``children(id)``; the structure has no loops."""
    memo: dict[str, int] = {}
    for start in ids:
        if start in memo:
            continue
        # Depth first without recursion (an imported chain can be thousands long);
        # a part on the way down counts as 0 meanwhile, so a loop can't hang it.
        stack = [(start, False)]
        while stack:
            pid, done = stack.pop()
            if done:
                memo[pid] = max((memo.get(c, 0) + 1 for c in children(pid)), default=0)
            elif pid not in memo:
                memo[pid] = 0
                stack.append((pid, True))
                stack.extend((c, False) for c in children(pid) if c not in memo)
    return memo
