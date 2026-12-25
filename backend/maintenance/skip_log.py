"""A lasting record of the maintenance events a graph passed over.

A graph that can't project an event (a projector error, or a type its version
doesn't know) rolls it back, logs it and moves on (``GraphStore._project``);
a gap in the log that stays open too long is passed over the same way. The
graph keeps its own note of these (``skipped()``), but in production that
graph is in memory and the note is gone at the next restart. So each one is
also written here, to MongoDB, where operators can see it (``summary``, read
by the operator-only ``GET /api/maintenance/skipped``).

One document per (projection version, sequence number): an event passed over
again, by another instance or after a restart, raises its ``times`` and
``last_at`` instead of adding a row.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from backend.clock import utc_iso

logger = logging.getLogger(__name__)

COLLECTION = "maintenance_skips"


def record(db, *, version: int, seq: int, why: str, type: str | None = None, org: str | None = None) -> None:
    """Record that this projection version passed over event ``seq``."""
    now = datetime.now(timezone.utc)
    db[COLLECTION].update_one(
        {"_id": f"v{int(version)}:{int(seq)}"},
        {"$set": {"version": int(version), "seq": int(seq), "why": why, "type": type, "org": org,
                  "last_at": now},
         "$setOnInsert": {"first_at": now},
         "$inc": {"times": 1}},
        upsert=True,
    )


def record_from(store, seq: int, why: str, type: str | None = None, org: str | None = None) -> None:
    """Record a skip through the store's log, if that log keeps a lasting record
    (``MongoEventLog`` does; a local SQLite log keeps its note on disk anyway).
    Never raises: failing to record a skip must not stop the graph syncing."""
    sink = getattr(store.log, "record_skip", None)
    if sink is None:
        return
    try:
        sink(version=getattr(store, "version", 1), seq=seq, why=why, type=type, org=org)
    except Exception:  # noqa: BLE001 - logged; the sync carries on
        logger.exception("maintenance event %s: couldn't record that it was passed over", seq)


def _row(doc: dict) -> dict:
    def iso(v):
        return utc_iso(v) if isinstance(v, datetime) else v

    return {"seq": doc.get("seq"), "version": doc.get("version"), "type": doc.get("type"),
            "org": doc.get("org"), "why": doc.get("why"), "times": int(doc.get("times") or 0),
            "first_at": iso(doc.get("first_at")), "last_at": iso(doc.get("last_at"))}


def summary(db, current_version: int, limit: int = 5) -> dict:
    """``{count, current_version, current_count, latest}``: every event ever passed
    over, how many by the projection version now running, and the latest few
    (most recently passed over first)."""
    coll = db[COLLECTION]
    latest = [_row(d) for d in coll.find({}).sort("last_at", -1).limit(max(1, min(int(limit), 50)))]
    return {
        "count": int(coll.count_documents({})),
        "current_version": int(current_version),
        "current_count": int(coll.count_documents({"version": int(current_version)})),
        "latest": latest,
    }
