"""A real MongoDB for the maintenance event log's tests, when one is configured.

``MONGO_TEST_URI`` (for example ``mongodb://localhost:27017``) points the tests
at a MongoDB server; without it those tests are skipped, and the rest of the
suite keeps to mongomock. Every test gets a database of its own
(``reliafy_test_<random>``), dropped afterwards: nothing else on the server is
read or touched. The CI job ``maintenance-stores`` sets it (with a MongoDB
service container) on the release PR.
"""

from __future__ import annotations

import os
import threading
import uuid

import pytest

_clients: list = []
_lock = threading.Lock()


def configured() -> bool:
    return bool(os.environ.get("MONGO_TEST_URI"))


needs_mongo = pytest.mark.skipif(not configured(), reason="MONGO_TEST_URI isn't set (no MongoDB to test against)")


def client():
    """A new client: one per simulated process, each with its own connection pool."""
    from pymongo import MongoClient

    c = MongoClient(os.environ["MONGO_TEST_URI"], serverSelectionTimeoutMS=5000)
    with _lock:
        _clients.append(c)
    return c


def database_name() -> str:
    return f"reliafy_test_{uuid.uuid4().hex[:12]}"


def drop(name: str) -> None:
    with _lock:
        clients = list(_clients)
        _clients.clear()
    if clients:
        clients[0].drop_database(name)
    for c in clients:
        c.close()
