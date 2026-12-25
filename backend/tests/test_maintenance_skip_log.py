"""Maintenance events a graph passes over are recorded in MongoDB, where they
outlast the in-memory graph, and operators can read the count and the latest."""

import mongomock
import pytest
from fastapi.testclient import TestClient

from backend.maintenance import skip_log
from backend.maintenance import store as store_mod
from backend.maintenance.service import PROJECTION_VERSION, PROJECTORS
from backend.maintenance.store import GraphStore, MongoEventLog

ORG = "user-skip"


def _broken(store, org, payload):
    raise RuntimeError("projector bug")


def _projectors():
    return {**PROJECTORS, "test.broken": _broken}


def _append(log, kind, payload):
    log.append({"id": store_mod.new_id(), "org": ORG, "type": kind, "at": "2024-01-01T00:00:00+00:00",
                "actor": None, "payload": payload})


def test_a_failing_projector_leaves_a_lasting_visible_skip():
    db = mongomock.MongoClient()["skips"]
    log = MongoEventLog(db)
    _append(log, "position.created", {"id": "p1", "name": "Pump", "on": "2024-01-01"})
    _append(log, "test.broken", {"id": "x"})
    store = GraphStore(":memory:", _projectors(), log, version=PROJECTION_VERSION)
    store.sync()
    assert store.node(ORG, "p1") is not None  # the graph carries on past it

    seen = skip_log.summary(db, PROJECTION_VERSION)
    assert seen["count"] == 1 and seen["current_count"] == 1
    [row] = seen["latest"]
    assert row["seq"] == 2 and row["type"] == "test.broken" and row["org"] == ORG
    assert row["why"] == "RuntimeError in test.broken" and row["times"] == 1

    # A restart forgets the in-memory graph's note; the record stays, and the
    # same event passed over again is one row seen twice.
    again = GraphStore(":memory:", _projectors(), MongoEventLog(db), version=PROJECTION_VERSION)
    again.sync()
    seen = skip_log.summary(db, PROJECTION_VERSION)
    assert seen["count"] == 1 and seen["latest"][0]["times"] == 2


def test_an_older_version_passing_over_an_event_is_counted_apart():
    db = mongomock.MongoClient()["skips"]
    skip_log.record(db, version=PROJECTION_VERSION - 1, seq=7, why="UnknownEvent in new.kind")
    seen = skip_log.summary(db, PROJECTION_VERSION)
    assert seen["count"] == 1 and seen["current_count"] == 0


def test_failing_to_record_never_stops_the_sync(caplog):
    class Log(MongoEventLog):
        def record_skip(self, **skip):
            raise OSError("database away")

    log = Log(mongomock.MongoClient()["skips"])
    _append(log, "test.broken", {"id": "x"})
    store = GraphStore(":memory:", _projectors(), log)
    assert store.sync() == 1
    assert [s["seq"] for s in store.skipped()] == [1]
    assert "couldn't record" in caplog.text


@pytest.fixture()
def client(monkeypatch):
    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    test_db = mongomock.MongoClient()["reliafy_test"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    app.dependency_overrides[get_current_user] = lambda: {"uid": "op", "email": "op@example.com", "name": "Op",
                                                           "email_verified": True}
    try:
        yield TestClient(app), test_db
    finally:
        app.dependency_overrides.clear()


def test_operators_read_the_skips_and_no_one_else(client, monkeypatch):
    from backend import config

    http, db = client
    skip_log.record(db, version=PROJECTION_VERSION, seq=3, why="KeyError in position.updated",
                    type="position.updated", org=ORG)
    monkeypatch.setattr(config, "ADMIN_EMAILS", set())
    assert http.get("/api/maintenance/skipped").status_code == 403
    monkeypatch.setattr(config, "ADMIN_EMAILS", {"op@example.com"})
    r = http.get("/api/maintenance/skipped")
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 1 and body["current_version"] == PROJECTION_VERSION
    assert body["latest"][0]["seq"] == 3 and body["latest"][0]["why"] == "KeyError in position.updated"
