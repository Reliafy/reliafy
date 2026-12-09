"""backend/clock.py: the server's now, and every module's own name for it."""
from __future__ import annotations

import importlib
from datetime import datetime, timedelta, timezone

import pytest

from backend import clock
from backend.clock import utc_now


def test_now_is_an_aware_utc_datetime():
    before = datetime.now(timezone.utc)
    got = utc_now()
    after = datetime.now(timezone.utc)
    assert type(got) is datetime
    assert got.tzinfo is timezone.utc
    assert got.utcoffset() == timedelta(0)
    assert before <= got <= after


def test_it_takes_no_arguments():
    with pytest.raises(TypeError):
        utc_now(timezone.utc)


#: Each module's own name for the clock (the name its tests replace).
ALIASES = [
    ("backend.library.entries", "_now"), ("backend.library.user", "_now"),
    ("backend.local_accounts", "_now"), ("backend.maintenance.captures", "_now"),
    ("backend.maintenance.documents", "_now"), ("backend.maintenance.photos", "_now"),
    ("backend.schema", "_now"), ("backend.services.access", "_utcnow"),
    ("backend.services.agent_reports", "_now"), ("backend.services.alt", "_now"),
    ("backend.services.billing", "_now"), ("backend.services.datasets", "_now"),
    ("backend.services.degradation", "_now"), ("backend.services.fleet_alerts", "_now"),
    ("backend.services.import_guard", "_now"), ("backend.services.ingest", "_now"),
    ("backend.services.lifecycle_emails", "_now"), ("backend.services.maintainability", "_now"),
    ("backend.services.oauth", "_now"), ("backend.services.outage_logs", "_now"),
    ("backend.services.public_links", "_now"), ("backend.services.rbd_jobs", "_now"),
    ("backend.services.rbd_runs", "_now"), ("backend.services.recurrent", "_now"),
    ("backend.services.reliability_prediction", "_now"), ("backend.services.reports", "_now"),
    ("backend.services.roles", "_now"), ("backend.services.shares", "_now"),
    ("backend.services.strategy_store", "_now"), ("backend.services.support_replies", "_now"),
    ("backend.services.teams", "_now"), ("backend.services.time_zones", "_now"),
    ("backend.services.tokens", "_now"), ("backend.services.uploads", "_now"),
    ("backend.services.usage", "_now"), ("backend.services.workspace_changes", "_now"),
]


@pytest.mark.parametrize("module, name", ALIASES, ids=[f"{m.split('.', 1)[1]}.{n}" for m, n in ALIASES])
def test_each_modules_name_is_the_shared_clock(module, name):
    assert getattr(importlib.import_module(module), name) is utc_now


def test_replacing_one_modules_clock_moves_only_that_module(monkeypatch):
    """A test freezes time by replacing a module's _now; the code in that
    module reads its own name when it runs, so it sees the replacement, and no
    other module does."""
    from backend.services import billing, time_zones, usage

    frozen = datetime(2026, 1, 2, 3, 4, tzinfo=timezone.utc)
    monkeypatch.setattr(time_zones, "_now", lambda: frozen)
    assert time_zones.today("Australia/Brisbane").isoformat() == "2026-01-02"
    assert time_zones.today("America/Los_Angeles").isoformat() == "2026-01-01"
    assert billing._now is utc_now and usage._now is utc_now and clock.utc_now is utc_now
    assert billing._now() != frozen
