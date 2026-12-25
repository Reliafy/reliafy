"""The maintenance event log on a real MongoDB, and the graph rebuilt from it in
SQLite and Neo4j.

Skipped without MONGO_TEST_URI (backend/tests/mongo_support.py); the Neo4j
parts also need NEO4J_TEST_URI (neo4j_support.py). The CI job
``maintenance-stores`` runs them against service containers on the release PR.
The rest of the suite tests the log on mongomock, which can't show what
several processes appending at once really get from the server.
"""

import threading
from datetime import date, timedelta

import pytest

from backend.maintenance import graph_query
from backend.maintenance.neo4j_store import Neo4jGraphStore
from backend.maintenance.service import PROJECTION_VERSION, PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore, MongoEventLog, new_id
from backend.tests import mongo_support, neo4j_support
from backend.tests.neo4j_support import plant, query_cases
from backend.tests.rcm_tree import position_with_rcm

# SQLite graphs on purpose: the Neo4j ones are made here by name.
pytestmark = [mongo_support.needs_mongo, pytest.mark.sqlite_only]

ORG = "org-real"


@pytest.fixture()
def processes():
    """``processes()`` gives a handle on one database as another process would
    have it (a client of its own); the database is dropped after the test."""
    name = mongo_support.database_name()
    yield lambda: mongo_support.client()[name]
    mongo_support.drop(name)


@pytest.fixture()
def spaces():
    made: list[str] = []

    def make() -> str:
        made.append(neo4j_support.namespace())
        return made[-1]

    yield make
    if made:
        neo4j_support.drop(made)


def _event(org: str, i: int) -> dict:
    return {"id": new_id(), "org": org, "type": "position_created", "at": "2026-01-01T00:00:00+00:00",
            "actor": None, "payload": {"id": f"p-{org}-{i}", "name": f"Position {i}"}}


def _run(threads) -> None:
    [t.start() for t in threads]
    [t.join() for t in threads]


def test_processes_appending_at_once_get_one_unbroken_order(processes):
    """Eight processes append 25 events each at once: every event gets its own
    number, the numbers run 1..200 with no gap, and every process reads the
    same events in the same order. The unique index refuses a second event
    with a number already taken."""
    from pymongo.errors import DuplicateKeyError

    logs = [MongoEventLog(processes()) for _ in range(8)]
    taken: list[list[int]] = [[] for _ in logs]

    def append(k):
        for i in range(25):
            taken[k].append(logs[k].append(_event(f"org-{k}", i)))

    _run([threading.Thread(target=append, args=(k,)) for k in range(len(logs))])
    numbers = sorted(n for each in taken for n in each)
    assert numbers == list(range(1, 201))
    assert all(each == sorted(each) for each in taken)  # each process's own appends in its order
    reads = [MongoEventLog(processes()).since(0) for _ in range(3)]
    assert reads[0] == reads[1] == reads[2]
    assert [e["seq"] for e in reads[0]] == numbers
    for k in range(len(logs)):  # an organisation's events keep the order they were appended in
        mine = [e["payload"]["id"] for e in reads[0] if e["org"] == f"org-{k}"]
        assert mine == [f"p-org-{k}-{i}" for i in range(25)]
    with pytest.raises(DuplicateKeyError):
        processes()["maintenance_events"].insert_one({"_id": new_id(), "seq": 7, "org": "x", "type": "t",
                                                     "at": "", "actor": None, "payload": {}})


def test_processes_writing_at_once_through_the_graph_end_in_step(processes):
    """Three processes (each its own graph in memory, as Cloud Run instances
    are) write to one workspace at once; once each has synced, all three
    graphs and a new process replaying the log are the same."""
    stores = [GraphStore(":memory:", PROJECTORS, MongoEventLog(processes()), version=PROJECTION_VERSION)
              for _ in range(3)]
    top = Maintenance(stores[0], ORG, "setup").create_position("Plant")["id"]
    errors: list = []

    def write(k):
        try:
            m = Maintenance(stores[k], ORG, f"writer-{k}")
            for i in range(10):
                stores[k].sync()  # as every request does first
                p = m.create_position(f"W{k} {i}", parent_id=top)
                m.update_position(p["id"], description=f"by {k}")
                m.update_position(top, description=f"last by {k} {i}")
        except Exception as err:  # noqa: BLE001
            errors.append(err)

    _run([threading.Thread(target=write, args=(k,)) for k in range(3)])
    assert errors == []
    for s in stores:
        s.sync()
    fresh = GraphStore(":memory:", PROJECTORS, MongoEventLog(processes()), version=PROJECTION_VERSION)
    fresh.sync()
    assert stores[0].snapshot() == stores[1].snapshot() == stores[2].snapshot() == fresh.snapshot()
    assert all(s.skipped() == [] for s in stores + [fresh])
    names = sorted(p["name"] for p in Maintenance(fresh, ORG).tree_rows()["positions"])
    assert names == sorted(["Plant"] + [f"W{k} {i}" for k in range(3) for i in range(10)])


def _seed(m) -> dict:
    """A realistic workspace: the graph tests' plant (locations, positions,
    fitments, spares, connections, classes, parts, conditions), plus an RCM
    analysis with its tasks, and corrective and preventive work orders."""
    p = plant(m)
    rcm = [{"id": "fn1", "text": "Supply hot water at 60 °C", "failures": [{
        "id": "ff1", "text": "No hot water", "modes": [
            {"id": "m-anode", "text": "Anode depleted", "consequence": "operational",
             "decision": {"outcome": "fixed_interval", "interval": 1, "interval_unit": "days",
                          "task": "Replace sacrificial anode"}},
            {"id": "m-element", "text": "Element burnt out", "consequence": "operational",
             "decision": {"outcome": "rtf", "rtf_basis": "random"}}]}]}]
    hws = position_with_rcm(m, rcm, "Hot water system", parent_id=p["elec"])["position"]["id"]
    m.fit(hws, new_item={"name": "Rheem 315 L", "serial": "A1"}, on=(date.today() - timedelta(days=400)).isoformat())
    anode = next(f for f in m.position(hws)["failure_modes"] if f["text"] == "Anode depleted")
    wo = m.open_work_order(hws, "Tank leaking", type="corrective")
    m.close_work_order(wo["id"], [{"kind": "replace", "failure_mode_id": anode["id"],
                                   "new_item": {"name": "Rheem 315 L", "serial": "B2"}}],
                       on=(date.today() - timedelta(days=100)).isoformat())
    for made in m.generate_work_orders(30):
        m.close_work_order(made["id"], [{"kind": "repair", "notes": "flushed"}])
    inspect = m.open_work_order(p["f12"], "Thermal scan", type="inspection")
    m.close_work_order(inspect["id"], [{"kind": "inspect", "finding": "ok"}])
    return {**p, "hws": hws}


def _reads(m, p: dict, use: str = "python") -> dict:
    """The read models a user sees, from the graph."""
    positions = sorted(r["id"] for r in m.tree_rows()["positions"])
    return {
        "tree": m.tree(),
        "tree_rows": m.tree_rows(),
        "positions": {pid: m.position(pid) for pid in positions},
        "items": m.items(),
        "locations": m.locations(),
        "location_tree": m.location_tree(),
        "parts": m.parts(),
        "item_class_tree": m.item_class_tree(),
        "condition_tree": m.condition_tree(),
        "life_data": m.life_data(p["hws"]),
        "queries": [getattr(graph_query, q)(m, id, use=use) for q, id in query_cases(p)],
    }


def test_a_seeded_workspace_replays_from_the_log_to_the_same_graph_and_reads(processes, spaces):
    """The rebuild check on a realistic workspace: the live graph, a new process
    replaying the MongoDB log into SQLite, and (with Neo4j configured) the log
    replayed into Neo4j, hold the same nodes and edges and answer every read
    the same. Writes made through the Neo4j graph then replay into SQLite
    unchanged."""
    live = GraphStore(":memory:", PROJECTORS, MongoEventLog(processes()), version=PROJECTION_VERSION)
    m = Maintenance(live, ORG, "tester")
    p = _seed(m)
    events = len(MongoEventLog(processes()).since(0))
    assert events > 100

    fresh = GraphStore(":memory:", PROJECTORS, MongoEventLog(processes()), version=PROJECTION_VERSION)
    assert fresh.sync() == events
    assert fresh.snapshot() == live.snapshot() and fresh.skipped() == []
    expected = _reads(m, p)
    assert _reads(Maintenance(fresh, ORG), p) == expected

    if not neo4j_support.configured():
        return
    graph = Neo4jGraphStore(neo4j_support.connection(), PROJECTORS, MongoEventLog(processes()),
                            version=PROJECTION_VERSION, namespace=spaces())
    assert graph.sync() == events
    assert graph.snapshot() == live.snapshot() and graph.skipped() == []
    on_neo4j = Maintenance(graph, ORG, "tester")
    assert _reads(on_neo4j, p, use="cypher") == expected

    # Written through Neo4j (as the mirror's own process would), replayed into SQLite.
    on_neo4j.create_position("Added on Neo4j", parent_id=p["elec"])
    on_neo4j.update_position(p["hws"], description="checked")
    again = GraphStore(":memory:", PROJECTORS, MongoEventLog(processes()), version=PROJECTION_VERSION)
    again.sync()
    assert again.snapshot() == graph.snapshot()
    assert _reads(Maintenance(again, ORG), p) == _reads(on_neo4j, p, use="cypher")
