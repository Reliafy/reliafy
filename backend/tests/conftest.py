"""Suite-wide test settings."""

import os
import threading
import time

import pytest

# The suite tests the app as published: optional extensions installed in this
# environment aren't loaded (test_extensions.py registers its own). A suite
# that wants them sets EXTENSIONS_DISABLED=false before this runs.
os.environ.setdefault("EXTENSIONS_DISABLED", "true")
# The machine's zone is UTC, as on the servers, so a test's date.today() is the app's day for a
# workspace with no zone set (a run before 10:00 in Brisbane otherwise saw two different days).
os.environ["TZ"] = "UTC"
time.tzset()

# The tools with actions take {action (or kind), args: {the action's arguments}} (backend/mcp_server.py,
# "The tools"). Tests write a call's arguments flat beside its action, which reads better; the MCP
# client the tests use puts them under args, as an agent sends them. A call that already has args, or
# a tool without actions (guide), goes as written. test_mcp_tools.py checks the wire shape itself.
_SELECTORS = {"get": "kind", "list": "kind", "analyse": "action", "change": "action", "report_problem": "action",
              "maintenance": "action"}


def _nest_args(name, arguments):
    selector = _SELECTORS.get(name)
    if selector is None or not arguments or "args" in arguments or selector not in arguments:
        return arguments
    return {selector: arguments[selector], "args": {k: v for k, v in arguments.items() if k != selector}}


def _patch_mcp_client():
    from mcp.client.client import Client

    if getattr(Client.call_tool, "_nests_args", False):
        return
    original = Client.call_tool

    async def call_tool(self, name, arguments=None, *args, **kwargs):
        return await original(self, name, _nest_args(name, arguments), *args, **kwargs)

    call_tool._nests_args = True
    Client.call_tool = call_tool


_patch_mcp_client()


@pytest.fixture(autouse=True)
def _fast_sample_availability(monkeypatch):
    """Seeding precomputes the repairable sample's availability result
    (SAMPLE_AVAIL_SIMS Monte-Carlo runs, ~10 s in production). Many tests seed
    the samples; a handful of replications keeps them quick."""
    from backend.services.data.samples import rbds as sample_rbds

    monkeypatch.setattr(sample_rbds, "SAMPLE_AVAIL_SIMS", 10)


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "real_seed: seed the samples for real, not from the suite's snapshot")
    config.addinivalue_line(
        "markers", "sqlite_only: tests the SQLite maintenance graph itself (skipped in the Neo4j parity run)")
    config.addinivalue_line(
        "markers", "no_rebuild_check: changes a maintenance graph without its log on purpose (rebuild_check.py)")
    # SurPyval's and RePyability's own deprecations fail the suite, so a name
    # the next release removes is found here rather than in production. Their
    # messages: SurPyval "... will be removed in v0.26", its dated converters
    # "... removed in the first release on or after ...", RePyability "...
    # will be refused in 0.18", "... will be removed in 0.18" (a function moved
    # to surpyval) and "..., and 0.18 will refuse it" (a renamed attribute),
    # "From 0.21 this refuses: ..." (a choice it made for the caller, 0.20),
    # all FutureWarnings.
    library = (r".*(will be removed in v?0\.|removed in the first release on or after|will be refused in 0\.|"
               r"0\.\d+ will refuse it|From 0\.\d+ this refuses)")
    for category in ("DeprecationWarning", "FutureWarning"):
        config.addinivalue_line("filterwarnings", f"error:{library}:{category}")


# The samples, seeded once per test run: (collection, documents) pairs.
_SEED_SNAPSHOT: list | None = None

# Seeds the samples into an empty in-memory database, in a process of its
# own so no test's patches reach it, and pickles the documents to stdout.
_SEED_SCRIPT = """
import pickle, sys
from datetime import datetime, timezone
import mongomock
mongomock.utcnow = lambda: datetime.now(timezone.utc).replace(tzinfo=None)
from backend import config
from backend.services import samples
from backend.services.data.samples import rbds as sample_rbds
sample_rbds.SAMPLE_AVAIL_SIMS = 10
db = mongomock.MongoClient()[config.MONGODB_DB]
samples.seed_samples(db)
pickle.dump([(n, list(db[n].find())) for n in db.list_collection_names()], sys.stdout.buffer)
"""


def _sample_snapshot() -> list:
    global _SEED_SNAPSHOT
    if _SEED_SNAPSHOT is None:
        import pickle
        import subprocess
        import sys
        from pathlib import Path

        root = Path(__file__).resolve().parents[2]
        out = subprocess.run([sys.executable, "-c", _SEED_SCRIPT], cwd=root,
                             capture_output=True, check=True)
        _SEED_SNAPSHOT = pickle.loads(out.stdout)
    return _SEED_SNAPSHOT


@pytest.fixture(autouse=True)
def _seed_samples_once(monkeypatch, request):
    """Seeding fits every sample model (the imperfect-repair one runs a
    bootstrap goodness-of-fit test) and takes about 15 s; dozens of tests
    seed a fresh database, many through the app's startup. The samples are
    seeded once per run, in a clean process, and a seed into a database
    holding none of them copies those documents. A database that already
    holds any of them (a re-seed, an upgrade) is seeded for real, as is any
    test marked ``real_seed``."""
    if request.node.get_closest_marker("real_seed"):
        return
    import copy

    from backend import config as app_config
    from backend.services import samples

    real_seed = samples.seed_samples

    def seed_from_snapshot(db) -> None:
        if not app_config.SEED_SAMPLES:
            return
        snapshot = _sample_snapshot()
        if any(db[name].count_documents({"_id": {"$in": [d["_id"] for d in docs]}})
               for name, docs in snapshot if docs):
            return real_seed(db)
        for name, docs in snapshot:
            if docs:
                db[name].insert_many(copy.deepcopy(docs))

    monkeypatch.setattr(samples, "seed_samples", seed_from_snapshot)


@pytest.fixture(autouse=True)
def _fresh_exact_cache():
    """The exact availability figures are kept in a per-process cache; each
    test starts without another's."""
    from backend.services import rbds

    rbds.clear_exact_lru()
    yield
    rbds.clear_exact_lru()


@pytest.fixture(autouse=True)
def _no_background_usage_rollup(monkeypatch):
    """Usage logging rolls up finished days in a background thread at most
    every few minutes; tests call usage.rollup() themselves rather than race
    a thread over the in-memory database."""
    from backend.services import usage

    monkeypatch.setattr(usage, "_next_rollup", float("inf"))


@pytest.fixture(autouse=True)
def _mongomock_utcnow_without_deprecation(monkeypatch):
    """The in-memory database expires TTL-indexed documents by
    ``datetime.utcnow()``, deprecated since Python 3.12, so a run with
    ``-W error::DeprecationWarning`` fails inside it. The same naive UTC time,
    as mongomock's docs suggest patching it."""
    from datetime import datetime, timezone

    import mongomock

    monkeypatch.setattr(mongomock, "utcnow", lambda: datetime.now(timezone.utc).replace(tzinfo=None))


@pytest.fixture(autouse=True)
def _fresh_email_verification_cache():
    """Email-verification lookups are cached per process; each test starts
    without another's answers."""
    from backend.services import email_trust

    email_trust.clear_cache()
    yield
    email_trust.clear_cache()


@pytest.fixture(autouse=True)
def _mcp_switch_fresh(monkeypatch):
    """The MCP switch's per-process cache starts empty in every test (each has
    its own database), and no MCP_ENABLED from the environment leaks in."""
    from backend import config as app_config
    from backend.services import mcp_switch

    monkeypatch.setattr(app_config, "MCP_ENABLED", None)
    mcp_switch.clear_cache()
    yield
    mcp_switch.clear_cache()


@pytest.fixture()
def mcp_on(monkeypatch):
    """MCP switched on, for tests of what it does once on (on the cloud,
    with billing enabled, it is off by default)."""
    from backend import config as app_config

    monkeypatch.setattr(app_config, "MCP_ENABLED", True)


@pytest.fixture(autouse=True)
def _maintenance_check_rebuilds(request, monkeypatch):
    """MAINTENANCE_REBUILD_CHECK=1: every graph a maintenance test makes is noted,
    and once the test itself has passed (before any fixture is torn down: a
    namespace dropped, a client closed), each must equal its event log replayed
    from scratch (pytest_runtest_call below; backend/tests/rebuild_check.py)."""
    import os

    if (os.environ.get("MAINTENANCE_REBUILD_CHECK") != "1" or "maintenance" not in request.module.__name__
            or request.node.get_closest_marker("no_rebuild_check")):
        yield
        return
    from backend.maintenance.neo4j_store import Neo4jGraphStore
    # Set up before _maintenance_graph_backend (pytest orders autouse fixtures of
    # one scope by name), which swaps store.GraphStore for its Neo4j factory in
    # the parity run.
    from backend.maintenance.store import GraphStore

    assert isinstance(GraphStore, type), "set up after the parity run swapped GraphStore out"

    made: list = []
    for cls in (GraphStore, Neo4jGraphStore):
        def tracked(self, *args, _init=cls.__init__, **kwargs):
            _init(self, *args, **kwargs)
            made.append(self)

        monkeypatch.setattr(cls, "__init__", tracked)
    # A scratch copy (a dry run's graph, filled from another's snapshot) has no log to replay.
    load = GraphStore.load_snapshot

    def loaded(self, *args, **kwargs):
        load(self, *args, **kwargs)
        self.from_snapshot = True

    monkeypatch.setattr(GraphStore, "load_snapshot", loaded)
    request.node.maintenance_graphs = made
    yield


@pytest.fixture(autouse=True)
def _maintenance_graph_backend(request, monkeypatch):
    """MAINTENANCE_TEST_GRAPH=neo4j (with NEO4J_TEST_URI): the maintenance test
    modules make their graphs in Neo4j instead of SQLite (backend/tests/
    neo4j_support.py). Tests of SQLite's own workings are marked sqlite_only."""
    import os

    if os.environ.get("MAINTENANCE_TEST_GRAPH") != "neo4j" or "maintenance" not in request.module.__name__:
        yield
        return
    if request.node.get_closest_marker("sqlite_only"):
        pytest.skip("tests the SQLite graph itself")
    from backend.tests import neo4j_support

    if not neo4j_support.configured():
        pytest.skip("NEO4J_TEST_URI isn't set")
    from backend.maintenance import store as store_mod
    from backend.maintenance import sync as sync_mod

    copy = neo4j_support.sqlite_scratch_copy(store_mod.GraphStore)
    monkeypatch.setattr(store_mod, "scratch_copy", copy)
    monkeypatch.setattr(sync_mod, "scratch_copy", copy)
    created: set = set()
    factory = neo4j_support.store_factory(created)
    if hasattr(request.module, "GraphStore"):
        monkeypatch.setattr(request.module, "GraphStore", factory)
    monkeypatch.setattr(store_mod, "GraphStore", factory)  # for tests that import it as they run
    yield
    neo4j_support.drop(created)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    result = yield
    made = getattr(item, "maintenance_graphs", None)
    if made:
        from backend.tests import rebuild_check

        for store in list(made):
            rebuild_check.assert_replays_the_same(store)
    return result


@pytest.fixture(autouse=True)
def _maintenance_classes_hold(request, monkeypatch):
    """Every maintenance test: a change made through the approvals gate as a record, as work or as set-up
    writes no plan change, so its class (write_classes.py) isn't a way past a rule on those. In a
    workspace with rules the gate refuses it; here it's caught in one without."""
    if "maintenance" not in request.module.__name__ and "mcp" not in request.module.__name__:
        yield
        return
    from backend.maintenance import write_classes
    from backend.maintenance.approvals import gate

    wrong, check = [], gate.check

    def checked(m, type, payload):
        check(m, type, payload)
        if m.recording and not (m.let_through or gate.rehearsing(m)):
            wrong.extend(t for t, cls in write_classes.leaves({"type": type, "payload": payload})
                         if cls == write_classes.PLAN and t not in gate.with_a_record(type))

    monkeypatch.setattr(gate, "check", checked)
    yield
    assert not wrong, f"these are plan changes, made by an action or a route that isn't classed as one: {wrong}"


@pytest.fixture(params=["mongomock", "mongodb"])
def shared_mongo(request, monkeypatch):
    """A database for a maintenance event log shared by several processes: as a
    function returning a handle on it (call it once per simulated process). On
    mongomock always; on a real MongoDB too when MONGO_TEST_URI is set
    (backend/tests/mongo_support.py), where each call is a client of its own.

    MongoDB changes and returns a document in one step, and the log's counters
    rely on it. mongomock reads it, writes it and reads it again, so two threads
    could be given the same number: here one waits for the other."""
    if request.param == "mongomock":
        import mongomock

        one_at_a_time = threading.RLock()

        def in_one_step(real):
            def step(self, *args, **kwargs):
                with one_at_a_time:
                    return real(self, *args, **kwargs)
            return step

        for name in ("_update", "_find_and_modify"):
            monkeypatch.setattr(mongomock.collection.Collection, name,
                                in_one_step(getattr(mongomock.collection.Collection, name)))
        client = mongomock.MongoClient()
        yield lambda: client["maint_log"]
        return
    from backend.tests import mongo_support

    if not mongo_support.configured():
        pytest.skip("MONGO_TEST_URI isn't set")
    name = mongo_support.database_name()
    yield lambda: mongo_support.client()[name]
    mongo_support.drop(name)
