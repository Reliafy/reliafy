"""Which position each row of an RCM worksheet goes on (:mod:`backend.maintenance.rcm_sheet`).

The RCM tab's export covers a position and everything inside it, one file, with each row's
position written out ("High-lift pump HLP-01 › Pump › Mechanical seal"). Read back, a row goes on
the position its **Position** cell names: the one imported onto, or one inside it, by name, tag or
path. Blank cells carry down.

A sheet from a like position names that one instead (HLP-01's analysis, imported onto HLP-02): its
rows go on the same places inside the target, so one export gives every like position the
analysis. A column that names nothing here at all (a sheet that uses the word for something else)
is left out and said so, and everything goes on the target.
"""

from __future__ import annotations

import dataclasses
import re

_SPLIT_PATH = re.compile(r"\s*[›>|]\s*")


def norm(text) -> str:
    return " ".join(str(text or "").lower().split())


class _Tree:
    """The live positions inside the target, by the position each sits in."""

    def __init__(self, m, target_id: str):
        self.nodes = {p["id"]: p for p in m.s.nodes(m.org, "Position") if not p.get("retired")}
        self.kids: dict[str, list[str]] = {}
        for src, dst in m.s.pairs(m.org, "PART_OF"):
            if src in self.nodes:
                self.kids.setdefault(dst, []).append(src)
        self.target = target_id
        self.depth = {target_id: 0}
        stack = [target_id]
        while stack:
            at = stack.pop()
            for k in self.kids.get(at, []):
                if k not in self.depth:
                    self.depth[k] = self.depth[at] + 1
                    stack.append(k)

    def named(self, pid: str, name: str) -> bool:
        p = self.nodes[pid]
        return norm(name) in (norm(p.get("name")), norm(p.get("tag")) or None)

    def walk(self, steps: list[str]) -> tuple[str | None, str | None]:
        """The position reached from the target by those names, or why not."""
        at = self.target
        for step in steps:
            found = [k for k in self.kids.get(at, []) if self.named(k, step)]
            if len(found) != 1:
                inside = self.nodes[at]["name"]
                return None, (f"two positions inside {inside} are called “{step}”: put the tag in the cell" if found
                              else f"there is no position “{step}” inside {inside}")
            at = found[0]
        return at, None

    def find(self, path: list[str]) -> tuple[str | None, str | None]:
        """The position a cell names: a path that passes through the target, one that starts
        inside it, or a name or tag found once inside it."""
        for i, step in enumerate(path):
            if self.named(self.target, step):
                return self.walk(path[i + 1:])
        got, why = self.walk(path)
        if got is None and len(path) == 1:
            inside = [k for k in self.depth if self.named(k, path[0])]
            if len(inside) == 1:
                return inside[0], None
            if len(inside) > 1:
                why = (f"{len(inside)} positions inside {self.nodes[self.target]['name']} are called “{path[0]}”: put "
                       "the tag, or its path, in the cell")
        return got, why


def split(m, target_id: str, table, options: dict | None) -> tuple[list[dict], list[str], list[str]]:
    """The sheet as one table per position: ([{position_id, depth, table}] in the sheet's order,
    errors, warnings). With no Position column mapped, the whole table on the target."""
    whole = [{"position_id": target_id, "depth": 0, "table": table}]
    column = ((options or {}).get("mapping") or {}).get("position")
    if not column or column not in table.header:
        return whole, [], []
    at = table.header.index(column)
    cells, last = [], ""
    for r in table.rows:
        last = str(r[at]).strip() if r[at] not in (None, "") else last
        cells.append(last)
    paths = {c: [x for x in _SPLIT_PATH.split(c) if x.strip()] for c in cells if c}
    if not paths:
        return whole, [], []
    tree = _Tree(m, target_id)
    name = tree.nodes[target_id]["name"]
    found = {c: tree.find(p) for c, p in paths.items()}
    warnings: list[str] = []
    if not any(pid for pid, _ in found.values()):
        cut, like = _like(tree, paths)
        if cut:
            found = like
            first = next(iter(paths.values()))
            warnings.append(f"The sheet is for “{first[cut - 1]}”: each row goes on the same place in {name}.")
        elif all(len(p) == 1 for p in paths.values()):
            return whole, [], [f"The {column} column names no position in {name}, so it isn't used: everything goes "
                               f"on {name}."]
    errors = [f"Row {n}: {found[c][1]}." for n, c in zip(table.row_numbers, cells) if c and found[c][0] is None]
    groups: dict[str, dict] = {}
    for n, c, r in zip(table.row_numbers, cells, table.rows):
        pid = found[c][0] if c else target_id
        if pid is None:
            continue
        g = groups.setdefault(pid, {"position_id": pid, "depth": tree.depth[pid], "rows": [], "numbers": []})
        g["rows"].append(r)
        g["numbers"].append(n)
    return [{"position_id": g["position_id"], "depth": g["depth"],
             "table": dataclasses.replace(table, rows=g["rows"], row_numbers=g["numbers"])}
            for g in groups.values()], errors, warnings


def _like(tree: _Tree, paths: dict[str, list[str]]) -> tuple[int, dict]:
    """The sheet read as another position's: every path starts with the same names, and what
    follows them is a place inside the target too. (how many names to leave off, {cell: (position
    id, why not)}): the fewest that place the most rows (a place the target hasn't got is a row
    error); (0, {}) when it can't be read so."""
    all_paths = list(paths.values())
    shared = 0
    while all(len(p) > shared and norm(p[shared]) == norm(all_paths[0][shared]) for p in all_paths):
        shared += 1
    best: tuple[int, int, dict] = (0, 0, {})
    for cut in range(1, shared + 1):
        found = {c: tree.walk(p[cut:]) for c, p in paths.items()}
        placed = sum(1 for pid, _ in found.values() if pid)
        if placed > best[0]:
            best = (placed, cut, found)
    return best[1], best[2]
