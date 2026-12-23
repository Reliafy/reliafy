"""A network's points and lines on the canvas: placed by what joins what, not in a block diagram's columns."""

from __future__ import annotations

import pytest

from backend.services import rbd_graph
from backend.services.rbd_network_layout import BLOCK, SMALL, _runs_through, layout_network


def _net(lines, wires=()):
    points, blocks, edges = [], [], []
    for name, a, b in lines:
        points += [a, b]
        blocks.append({"id": name, "type": "component"})
        edges += [{"source": a, "target": name}, {"source": name, "target": b}]
    for a, b in wires:
        points += [a, b]
        edges.append({"source": a, "target": b})
    nodes = [{"id": p, "type": p if p in ("input", "output") else "knode"} for p in dict.fromkeys(points)]
    return nodes + blocks, edges


RING = _net([("Z1-Z2", "Z1", "Z2"), ("Z2-Z3", "Z2", "Z3"), ("Z3-Z4", "Z3", "Z4"), ("Z4-Z5", "Z4", "Z5"),
             ("Z5-Z1", "Z5", "Z1"), ("Z1-Z3", "Z1", "Z3")])
FEED = _net([("S-A", "input", "A"), ("S-B", "input", "B"), ("A-B", "A", "B"), ("A-C", "A", "C"), ("B-C", "B", "C"),
             ("A-H", "A", "output"), ("C-H", "C", "output")])
DOUBLE = _net([("L1", "A", "B"), ("L2", "A", "B"), ("L3", "B", "C")], [("input", "A"), ("C", "output")])
GRID = _net([(f"h{r}{c}", f"n{r}{c}", f"n{r}{c + 1}") for r in range(4) for c in range(4)]
            + [(f"v{r}{c}", f"n{r}{c}", f"n{r + 1}{c}") for r in range(3) for c in range(5)],
            [("input", "n00"), ("n34", "output")])


def _boxes(placed):
    out = {}
    for n in placed:
        box = SMALL.get(n["type"], BLOCK)
        out[n["id"]] = ((n["position"]["x"] + box[0] / 2, n["position"]["y"] + BLOCK[1] / 2), box)
    return out


@pytest.mark.parametrize("net", [RING, FEED, DOUBLE, GRID], ids=["ring", "feed", "double", "grid"])
def test_no_line_runs_behind_a_block_it_doesnt_join_and_nothing_overlaps(net):
    nodes, edges = net
    boxes = _boxes(layout_network(nodes, edges))
    for e in edges:
        a, b = boxes[e["source"]][0], boxes[e["target"]][0]
        for other, (centre, box) in boxes.items():
            if other not in (e["source"], e["target"]):
                assert not _runs_through(a, b, centre, box), f"{e} runs behind {other}"
    names = list(boxes)
    for i, one in enumerate(names):
        for two in names[i + 1:]:
            (p, a), (q, b) = boxes[one], boxes[two]
            assert abs(p[0] - q[0]) >= (a[0] + b[0]) / 2 or abs(p[1] - q[1]) >= (a[1] + b[1]) / 2, (one, two)


def test_a_line_sits_between_the_points_it_joins_and_input_is_on_the_left():
    boxes = _boxes(layout_network(*FEED))
    (ax, ay), (cx, cy), (mx, my) = boxes["A"][0], boxes["C"][0], boxes["A-C"][0]
    assert mx == pytest.approx((ax + cx) / 2, abs=0.2) and my == pytest.approx((ay + cy) / 2, abs=0.2)
    assert boxes["input"][0][0] < min(boxes[p][0][0] for p in "ABC")
    assert boxes["output"][0][0] > max(boxes[p][0][0] for p in "ABC")


def test_the_same_network_is_always_drawn_the_same_way():
    assert layout_network(*GRID) == layout_network(*GRID)


def test_loops_loose_blocks_and_a_ring_of_blocks_are_all_placed():
    nodes, edges = _net([("loop", "A", "A2"), ("back", "A2", "A")])
    nodes += [{"id": i, "type": "component"} for i in ("r1", "r2", "r3", "alone")]
    edges += [{"source": a, "target": b} for a, b in (("r1", "r2"), ("r2", "r3"), ("r3", "r1"))]
    placed = layout_network(nodes, edges)
    assert [n["id"] for n in placed] == [n["id"] for n in nodes]
    assert len({(n["position"]["x"], n["position"]["y"]) for n in placed}) == len(nodes)
    assert layout_network([], []) == []


def test_a_network_too_large_for_it_keeps_the_columns():
    nodes, edges = _net([(f"l{i}", f"p{i}", f"p{i + 1}") for i in range(150)])
    assert layout_network(nodes, edges) is None
    assert rbd_graph.arrange(nodes, edges, network=True) == rbd_graph.layout_graph(nodes, edges)


def test_a_graph_with_no_positions_is_placed_by_its_kind():
    nodes, edges = FEED
    graph = {"nodes": [{**n, "label": n["id"], **({"n": 1} if n["type"] == "knode" else {})} for n in nodes],
             "edges": edges}
    as_network = rbd_graph.normalize_graph({**graph, "network": {"source": "input", "target": "output"}})
    placed = {n["id"]: n["position"] for n in as_network["nodes"]}
    assert placed == {n["id"]: n["position"] for n in layout_network(nodes, edges)}
    columns = {n["id"]: n["position"] for n in rbd_graph.normalize_graph(graph)["nodes"]}
    assert columns != placed


def test_the_builder_asks_the_server_to_arrange_a_network():
    from backend.routers.rbd_missions import arrange_network
    import json

    nodes, edges = RING
    got = json.loads(arrange_network({"nodes": nodes, "edges": edges}, None).body)["positions"]
    assert got == {n["id"]: n["position"] for n in layout_network(nodes, edges)}
