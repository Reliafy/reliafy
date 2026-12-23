"""Where a network's points and lines go on the canvas.

A block diagram reads left to right, so :func:`rbd_graph.layout_graph` puts each block in the column its
longest path gives. A network has no direction: a ring laid out that way reads as branches in series, with
lines running behind blocks they don't join. Here the points are placed so the distance between any two is
about the length of the lines joining them (stress majorisation), and each block sits on the line it is.
The builder's Auto-arrange, an import and a network an assistant builds all use this one.
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

# A block's box, a junction's and the space kept round them, in canvas units (styles/rbd-canvas.css).
BLOCK = (171.0, 95.0)
DOT = (26.0, 26.0)
END = (44.0, 44.0)  # Input and Output
SMALL = {"knode": DOT, "input": END, "output": END}
CLEAR = 26.0
# How long a line is drawn: with nothing on it, with one block on it, and for each further block.
BARE, ONE, MORE = 170.0, 340.0, 250.0
# The canvas is wide and the blocks are flat, so the drawing is too.
FLATTEN = 0.62
MAX_POINTS = 120
STEPS = 150

Pos = dict[str, tuple[float, float]]


def layout_network(nodes: list[dict], edges: list[dict]) -> Optional[list[dict]]:
    """The nodes with a position each, or None when it's too large to place this way."""
    near: dict[str, set[str]] = {n["id"]: set() for n in nodes}
    for e in edges:
        a, b = e.get("source"), e.get("target")
        if a in near and b in near and a != b:
            near[a].add(b)
            near[b].add(a)
    kind = {n["id"]: n.get("type") for n in nodes}
    wired = [n["id"] for n in nodes if near[n["id"]]]
    points, links = _links(wired, near, kind)
    if len(points) > MAX_POINTS:
        return None
    ends: list[str] = [i for i in ("input", "output") if i in points]
    placed = _place(points, links, kind, ends) if points else {}
    x0 = min((p[0] for p in placed.values()), default=0.0)
    y1 = max((p[1] for p in placed.values()), default=0.0)
    loose = [n["id"] for n in nodes if n["id"] not in placed]  # joined to nothing: a row underneath
    for i, nid in enumerate(loose):
        placed[nid] = (x0 + i * (BLOCK[0] + 2 * CLEAR), y1 + (BLOCK[1] + 2 * CLEAR if points else 0.0))
    return [{**n, "position": _corner(placed[n["id"]], kind[n["id"]])} for n in nodes]


def _corner(centre: tuple[float, float], kind: Optional[str]) -> dict:
    # A node's position is its top left corner. A junction, Input and Output are a block's height, drawn in the
    # middle of it.
    width = SMALL.get(kind or "", BLOCK)[0]
    return {"x": round(centre[0] - width / 2, 1), "y": round(centre[1] - BLOCK[1] / 2, 1)}


def _links(wired: list[str], near: dict, kind: dict) -> tuple[list[str], list[tuple[str, str, list[str]]]]:
    """The points, and the lines between them as ``(from, to, blocks on it in order)``: a block joined to
    exactly two others is on a line; a junction, Input, Output and any other block is a point."""
    points = {i for i in wired if kind[i] in ("input", "output", "knode") or len(near[i]) != 2}
    while True:
        links: list[tuple[str, str, list[str]]] = []
        seen: set[str] = set()
        extra: Optional[str] = None
        for a in (i for i in wired if i in points):
            for first in sorted(near[a]):
                if first in points:
                    if a < first:
                        links.append((a, first, []))
                    continue
                if first in seen:
                    continue
                via, back, at = [], a, first
                while at not in points:
                    via.append(at)
                    back, at = at, next(n for n in sorted(near[at]) if n != back)
                seen.update(via)
                if at == a:  # a line back to where it started: one of its blocks holds the loop open
                    extra = via[len(via) // 2]
                links.append((a, at, via))
        if extra is None:  # a ring of blocks with no junction at all
            extra = next((i for i in wired if i not in points and i not in seen), None)
        if extra is None:
            return [i for i in wired if i in points], links
        points.add(extra)


def _distances(points: list[str], links: list, kind: dict) -> np.ndarray:
    n = len(points)
    at = {p: i for i, p in enumerate(points)}
    far = np.full((n, n), np.inf)
    np.fill_diagonal(far, 0.0)
    for a, b, via in links:
        length = BARE if not via else ONE + (len(via) - 1) * MORE
        length += sum(BLOCK[0] / 2 for p in (a, b) if kind[p] not in ("input", "output", "knode"))
        i, j = at[a], at[b]
        far[i, j] = far[j, i] = min(far[i, j], length)
    for k in range(n):
        far = np.minimum(far, far[:, k:k + 1] + far[k:k + 1, :])
    top = far[np.isfinite(far)].max() if n else 0.0
    far[~np.isfinite(far)] = top + ONE  # parts joined to nothing in common stand side by side
    return far


def _place(points: list[str], links: list, kind: dict, ends: list[str]) -> Pos:
    n = len(points)
    if n == 1:
        return {points[0]: (0.0, 0.0)}
    far = _distances(points, links, kind)
    best, best_score = None, None
    for start in range(10 if n <= 30 else 4 if n <= 60 else 1):
        xy = _settle(_start(n, start, far), far)
        xy = _turn(xy, points, ends)
        xy[:, 1] *= FLATTEN
        placed, boxes = _spread(xy, points, links, kind)
        score = (_crossings(placed, links), _hidden(placed, boxes, links), round(_stress(xy, far), 3))
        if best_score is None or score < best_score:
            best, best_score = placed, score
    return best or {}


def _start(n: int, start: int, far: np.ndarray) -> np.ndarray:
    # Ten fixed starts (no randomness: the same network is always drawn the same way).
    i = np.arange(n)
    if start == 0:
        return np.column_stack([far[0], np.where(i % 2, 1.0, -1.0) * (40.0 + 37.0 * i)])
    turn = 2 * math.pi * ((i * (0.618034 if start % 2 else 0.754878) * (1 + start // 2) + 0.137 * start) % 1.0)
    return far.max() / 2 * np.column_stack([np.cos(turn), np.sin(turn)])


def _settle(xy: np.ndarray, far: np.ndarray) -> np.ndarray:
    weight = np.where(far > 0, 1.0 / np.maximum(far, 1e-9) ** 2, 0.0)
    total = weight.sum(axis=1)
    for _ in range(STEPS):
        for i in range(len(xy)):
            step = xy[i] - xy
            length = np.hypot(step[:, 0], step[:, 1])
            length[length < 1e-6] = 1e-6
            xy[i] = (weight[i][:, None] * (xy + step * (far[i] / length)[:, None])).sum(axis=0) / total[i]
    return xy


def _stress(xy: np.ndarray, far: np.ndarray) -> float:
    step = xy[:, None, :] - xy[None, :, :]
    return float((((np.hypot(step[..., 0], step[..., 1]) - far) / np.maximum(far, 1.0)) ** 2).sum())


def _turn(xy: np.ndarray, points: list[str], ends: list[str]) -> np.ndarray:
    """Turned so Input is on the left and Output on the right, or its long side is level without them."""
    xy = xy - xy.mean(axis=0)
    if len(ends) == 2:
        along = xy[points.index("output")] - xy[points.index("input")]
    else:
        along = np.linalg.eigh(xy.T @ xy)[1][:, 1]
        lead = xy[points.index(ends[0])] if ends else -xy[0]
        if float(lead @ along) * (1 if ends and ends[0] == "input" else -1) > 0:
            along = -along
    size = float(np.hypot(*along)) or 1.0
    c, s = along / size
    return xy @ np.array([[c, -s], [s, c]])


def _spread(xy: np.ndarray, points: list[str], links: list, kind: dict) -> tuple[Pos, dict]:
    """Every node's centre, the drawing grown until no two boxes touch."""
    boxes = {p: SMALL.get(kind[p], BLOCK) for p in points}
    for _a, _b, via in links:
        boxes.update({v: BLOCK for v in via})
    grow = 1.0
    for _ in range(14):
        placed = _on_lines({p: (float(x) * grow, float(y) * grow) for p, (x, y) in zip(points, xy)}, links)
        names = list(placed)
        if not any(_touch(placed[a], boxes[a], placed[b], boxes[b])
                   for i, a in enumerate(names) for b in names[i + 1:]):
            break
        grow *= 1.12
    return placed, boxes


def _on_lines(placed: Pos, links: list) -> Pos:
    """The blocks put on their lines, side by side where two lines join the same points."""
    beside: dict[tuple, list[int]] = {}
    for i, (a, b, via) in enumerate(links):
        beside.setdefault((min(a, b), max(a, b)), []).append(i)
    for (a, b), group in beside.items():
        (ax, ay), (bx, by) = placed[a], placed[b]
        length = math.hypot(bx - ax, by - ay) or 1.0
        nx, ny = -(by - ay) / length, (bx - ax) / length
        gap = abs(nx) * (BLOCK[0] + CLEAR) + abs(ny) * (BLOCK[1] + CLEAR)
        for k, i in enumerate(group):
            via = links[i][2] if links[i][0] == a else links[i][2][::-1]
            off = (k - (len(group) - 1) / 2) * gap
            for j, v in enumerate(via):
                part = (j + 1) / (len(via) + 1)
                placed[v] = (ax + (bx - ax) * part + nx * off, ay + (by - ay) * part + ny * off)
    return placed


def _touch(p, a, q, b) -> bool:
    return abs(p[0] - q[0]) < (a[0] + b[0]) / 2 + CLEAR and abs(p[1] - q[1]) < (a[1] + b[1]) / 2 + CLEAR


def _parts(links: list) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for a, b, via in links:
        row = [a, *via, b]
        out.extend(zip(row, row[1:]))
    return out


def _crossings(placed: Pos, links: list) -> int:
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    count = 0
    for i, (a, b, _v) in enumerate(links):
        for c, d, _w in links[i + 1:]:
            if {a, b} & {c, d}:
                continue
            p, q, r, s = placed[a], placed[b], placed[c], placed[d]
            if side(p, q, r) * side(p, q, s) < 0 and side(r, s, p) * side(r, s, q) < 0:
                count += 1
    return count


def _hidden(placed: Pos, boxes: dict, links: list) -> int:
    """How many times a line runs behind a block it doesn't join."""
    count = 0
    for a, b in _parts(links):
        for other, box in boxes.items():
            if other not in (a, b) and _runs_through(placed[a], placed[b], placed[other], box):
                count += 1
    return count


def _runs_through(p, q, centre, box) -> bool:
    lo, hi = 0.0, 1.0
    for axis in (0, 1):
        half = box[axis] / 2 + 4.0
        start, step = p[axis] - centre[axis], q[axis] - p[axis]
        if abs(step) < 1e-9:
            if abs(start) > half:
                return False
            continue
        t1, t2 = sorted(((-half - start) / step, (half - start) / step))
        lo, hi = max(lo, t1), min(hi, t2)
        if lo > hi:
            return False
    return True
