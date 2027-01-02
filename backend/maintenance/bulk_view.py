"""A store read in bulk for one request that walks the whole register.

Some reads (the Assets list's counts, the items of your products) ask the same
few questions of every position, item and task: what it sits in, where it is,
what's fitted there, what it's on. Asked one at a time, that is tens of
thousands of store queries in a big workspace, each a round trip on Neo4j.

``BulkView`` answers them from memory instead. It reads every node of a few
labels and every edge of a few types once (a fixed number of queries,
whatever the size), then serves ``node``, ``out`` and ``inn`` from that, each
answer exactly what the store would give: the same nodes, in the order the
store gives them (the order the edges were written). Anything it can't answer
in full from what it read (another organisation, an edge type or a node label
it didn't read) goes to the store itself, as does everything else (``pairs``,
the time series, the read cache). ``nodes`` of a label it read comes from
memory too, in the store's order.

It is for reads only, inside one request: it never sees a change made after it
was built.
"""

from __future__ import annotations



def _copy(value):
    """A copy of a node read from the store (JSON: dicts, lists, text, numbers), as a
    fresh read gives: several times faster than copy.deepcopy."""
    if isinstance(value, dict):
        return {k: _copy(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_copy(v) for v in value]
    return value


class BulkView:
    marks = None  # what's here was read once: a list made from it isn't kept past it (marks.py)

    def __init__(self, store, org: str, labels: tuple[str, ...], types: tuple[str, ...]):
        self._store = store
        self._org = org
        self._types = frozenset(types)
        self._nodes: dict[str, dict] = {}
        self._labels: dict[str, list[dict]] = {}  # each label's nodes, in the store's order
        for label in labels:
            self._labels[label] = store.nodes(org, label)
            for n in self._labels[label]:
                self._nodes[n["id"]] = n
        self._out: dict[tuple[str, str], list[str]] = {}
        self._inn: dict[tuple[str, str], list[str]] = {}
        for type in types:
            for src, dst in store.edges_written(org, type):
                self._out.setdefault((src, type), []).append(dst)
                self._inn.setdefault((dst, type), []).append(src)

    def __getattr__(self, name):
        return getattr(self._store, name)

    def node(self, org: str, id: str, label: str | None = None) -> dict | None:
        found = self._nodes.get(id) if org == self._org and isinstance(id, str) else None
        if found is None:
            return self._store.node(org, id, label)
        if label and found["label"] != label:
            return None
        return _copy(found)

    def nodes(self, org: str, label: str) -> list[dict]:
        if org != self._org or label not in self._labels:
            return self._store.nodes(org, label)
        return _copy(self._labels[label])

    def _ends(self, org: str, at: str, type: str, index: dict, ask, *label) -> list[dict]:
        if org != self._org or type not in self._types or not isinstance(at, str):
            return ask(org, at, type, *label)
        ids = index.get((at, type), ())
        ends = [self._nodes.get(i) for i in ids]
        if any(n is None for n in ends):
            return ask(org, at, type, *label)  # an end of a label not read here
        return _copy([n for n in ends if n["label"] in label] if any(label) else ends)

    def out(self, org: str, src: str, type: str) -> list[dict]:
        return self._ends(org, src, type, self._out, self._store.out)

    def inn(self, org: str, dst: str, type: str, label: str | None = None) -> list[dict]:
        return self._ends(org, dst, type, self._inn, self._store.inn, label)
