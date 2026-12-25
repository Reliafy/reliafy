"""The rebuild check: a maintenance graph equals its event log replayed from scratch.

``MAINTENANCE_REBUILD_CHECK=1`` turns it on after every maintenance test
(``conftest._maintenance_check_rebuilds``): each graph the test made (SQLite or
Neo4j) is caught up with its log, the log is replayed into a new SQLite graph,
and the two must hold the same nodes and edges and have passed over the same
events. Scratch copies (filled from a snapshot, not a log) are left out. A
projector that reads anything but its payload (the clock, the
graph's history), or a store write that bypasses the log, fails it. Mark a
test that changes a graph without the log on purpose (a loaded snapshot, a
scratch copy) ``no_rebuild_check``.
"""

from __future__ import annotations


def replayed(store):
    """A new SQLite graph built from ``store``'s log, from event 1."""
    from backend.maintenance.store import GraphStore

    fresh = GraphStore(":memory:", store._projectors, store.log, version=store.version)
    fresh.sync()
    return fresh


def _differ(live: list, new: list) -> str:
    live_set, new_set = set(live), set(new)
    return (f"live only: {sorted(live_set - new_set)[:3]}; replayed only: {sorted(new_set - live_set)[:3]}")


def assert_replays_the_same(store) -> None:
    if getattr(store, "from_snapshot", False):
        return  # a scratch copy: its graph came from a snapshot, not its log
    store.sync()
    fresh = replayed(store)
    live_nodes, live_edges = store.snapshot()
    new_nodes, new_edges = fresh.snapshot()
    kind = type(store).__name__
    assert live_nodes == new_nodes, f"{kind}: the nodes differ from the log replayed from scratch: " \
        f"{_differ(live_nodes, new_nodes)}"
    assert live_edges == new_edges, f"{kind}: the edges differ from the log replayed from scratch: " \
        f"{_differ(live_edges, new_edges)}"
    assert [s["seq"] for s in store.skipped()] == [s["seq"] for s in fresh.skipped()], \
        "a different set of events was passed over on replay"
