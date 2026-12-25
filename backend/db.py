"""MongoDB connection and document helpers.

The app talks to MongoDB. When ``MONGODB_URI`` points at a cluster (e.g.
MongoDB Atlas) we use it — and a connection failure is fatal, because
silently serving an empty in-memory database would look like data loss to
users. With no URI configured (zero-config local dev), we fall back to an
in-memory MongoDB simulator (``mongomock``). The simulator is *not*
persistent: its data is lost when the process exits, and a clear warning is
logged on startup.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from datetime import datetime, timezone
from typing import Optional, Type, TypeVar

from backend import config

logger = logging.getLogger(__name__)

_db = None  # cached database handle (real Atlas or the simulator)
_simulated = False

T = TypeVar("T")


def _connect():
    """Connect to the configured cluster, or (no URI) the in-memory simulator.

    When MONGODB_URI is set, a connection failure raises: crashing lets the
    platform (Cloud Run, docker) retry or keep routing to healthy instances,
    instead of an instance quietly serving an empty database whose "saved"
    data vanishes at the next restart.
    """
    global _db, _simulated

    uri = config.MONGODB_URI
    if uri:
        import pymongo

        try:
            client = pymongo.MongoClient(
                uri,
                serverSelectionTimeoutMS=config.MONGODB_TIMEOUT_MS,
                appname="reliafy",
            )
            # Force server selection now so we fail fast.
            client.admin.command("ping")
        except Exception as exc:  # pragma: no cover - network dependent
            logger.error(
                "Could not reach MongoDB at the configured URI (%s). Refusing to "
                "fall back to the in-memory simulator while MONGODB_URI is set — "
                "that would silently serve an empty database.",
                exc,
            )
            raise RuntimeError("MongoDB is configured (MONGODB_URI) but unreachable.") from exc
        _db = client[config.MONGODB_DB]
        _simulated = False
        logger.info("Connected to MongoDB (database %r).", config.MONGODB_DB)
        return _db
    else:
        logger.warning(
            "No MONGODB_URI configured; using the in-memory MongoDB simulator. "
            "Data will NOT persist across restarts. Set MONGODB_URI (e.g. a "
            "MongoDB Atlas connection string) to persist."
        )

    import mongomock

    _quiet_mongomock_clock(mongomock)
    _own_mongomock_projections(mongomock)
    _db = mongomock.MongoClient()[config.MONGODB_DB]
    _simulated = True
    return _db


def _quiet_mongomock_clock(mongomock) -> None:
    """Give the simulator a clock that raises no DeprecationWarning.

    mongomock expires TTL-indexed documents on ``datetime.utcnow()`` (deprecated
    since Python 3.12). A library that turns warnings into errors for a moment
    (``warnings.catch_warnings`` is process-wide, not per thread) would make any
    request that touches a TTL collection answer 500, intermittently. The same
    naive UTC time, patched as mongomock's docs suggest."""
    from datetime import datetime, timezone

    mongomock.utcnow = lambda: datetime.now(timezone.utc).replace(tzinfo=None)


def _own_mongomock_projections(mongomock) -> None:
    """Give each read of the simulator its own copy of the fields it asks for.

    mongomock takes ``_id`` out of the projection it's given and puts it back while it copies a
    document. Several lists are read with one shared projection, so two requests at once made one
    of them answer 500 ("dictionary changed size during iteration"). MongoDB's own driver leaves
    the projection alone."""
    collection = mongomock.collection.Collection
    read = collection._copy_only_fields
    if getattr(read, "_own_projection", False):
        return

    def copy_only_fields(self, doc, fields, container):
        return read(self, doc, dict(fields) if isinstance(fields, dict) else fields, container)

    copy_only_fields._own_projection = True
    collection._copy_only_fields = copy_only_fields


def get_db():
    """Return the (lazily-connected) MongoDB database handle."""
    if _db is None:
        _connect()
    return _db


def is_simulated() -> bool:
    """True when running against the in-memory simulator rather than Atlas."""
    get_db()
    return _simulated


def init_db() -> None:
    """Connect and ensure the indexes the queries rely on exist.

    Queries are scoped by ``owner_id`` (per-user isolation), so the indexes are
    compound with ``owner_id`` first.
    """
    db = get_db()
    db.datasets.create_index([("owner_id", 1), ("checksum", 1)])
    db.agent_reports.create_index([("owner_id", 1), ("created_at", -1)])
    db.agent_reports.create_index([("status", 1), ("created_at", -1)])
    db.datasets.create_index([("owner_id", 1), ("created_at", -1)])
    db.models.create_index([("owner_id", 1), ("dataset_id", 1)])
    db.models.create_index([("owner_id", 1), ("created_at", -1)])
    db.rbds.create_index([("owner_id", 1), ("created_at", -1)])
    db.outage_logs.create_index([("owner_id", 1), ("rbd_id", 1), ("created_at", -1)])
    db.strategy_analyses.create_index([("owner_id", 1), ("created_at", -1)])
    db.reliability_predictions.create_index([("owner_id", 1), ("created_at", -1)])
    db.maintainability_predictions.create_index([("owner_id", 1), ("created_at", -1)])
    db.libraries.create_index([("owner_id", 1), ("created_at", -1)])
    db.library_records.create_index([("library_id", 1), ("created_at", -1)])
    db.library_records.create_index([("owner_id", 1), ("model_id", 1)])
    db.rcm_studies.create_index([("owner_id", 1), ("created_at", -1)])
    db.degradation_models.create_index([("owner_id", 1), ("created_at", -1)])
    db.tracked_items.create_index([("owner_id", 1), ("model_id", 1)])
    db.tracked_items.create_index([("model_id", 1), ("created_at", -1)])
    db.fleets.create_index([("owner_id", 1), ("created_at", -1)])
    # Their lists read by owner, newest first (Home and Forecasts list both).
    db.alt_models.create_index([("owner_id", 1), ("created_at", -1)])
    db.recurrent_models.create_index([("owner_id", 1), ("created_at", -1)])
    db.tracked_fleets.create_index([("owner_id", 1), ("created_at", -1)])
    db.tracked_items.create_index([("fleet_id", 1)])
    db.teams.create_index([("members.uid", 1)])
    db.teams.create_index([("invites.email", 1)])
    db.users.create_index([("email_lc", 1)])
    db.shares.create_index([("recipient_uid", 1), ("collection", 1)])
    db.shares.create_index([("artifact_id", 1)])
    db.shares.create_index([("artifact_id", 1), ("recipient_uid", 1)], unique=True)
    # First-party analytics: traffic queries scan by recency; the TTL index
    # enforces the 90-day retention promise (Mongo drops old events itself).
    db.metrics_events.create_index(
        [("created_at", 1)], expireAfterSeconds=90 * 24 * 3600
    )
    db.public_links.create_index([("collection", 1), ("artifact_id", 1)])
    db.public_links.create_index([("grantor_uid", 1)])
    # Expiring share links: an expired link already resolves to nothing; the
    # TTL index then deletes it (links without an expiry have no date and are
    # never touched). Unlock-attempt windows drop the same way.
    db.public_links.create_index([("expires_at", 1)], expireAfterSeconds=0)
    db.public_link_attempts.create_index([("expires_at", 1)], expireAfterSeconds=0)
    db.reports.create_index([("owner_id", 1), ("updated_at", -1)])  # #30
    # A report's issues, one of each number (the count is on the report: services/report_issues.py).
    db.report_issues.create_index([("report_id", 1), ("number", 1)], unique=True)
    db.report_issues.create_index([("owner_id", 1), ("created_at", -1)])
    db.report_issues.create_index([("owner_id", 1), ("holds", 1)])
    # Fixed-window request limits (backend/services/rate_limit.py).
    db.rate_limits.create_index([("expires_at", 1)], expireAfterSeconds=0)
    db.api_tokens.create_index([("token_hash", 1)], unique=True)
    db.api_tokens.create_index([("uid", 1)])
    # Product-update emails: the unsubscribe token is the lookup key for the
    # sign-in-free unsubscribe link (sparse: created lazily); the send log's
    # unique pair is what makes a re-run of the sender skip anyone already
    # sent that update.
    db.users.create_index([("email_unsub_token", 1)], unique=True, sparse=True)
    db.update_sends.create_index([("update_slug", 1), ("uid", 1)], unique=True)
    # Lifecycle emails (#272): one row per (kind, uid) — at most one each.
    from backend.services import lifecycle_emails

    lifecycle_emails.ensure_indexes(db)
    db.users.create_index([("created_at", 1)])
    # OAuth for the MCP server (backend/services/oauth.py). Only hashes are
    # stored; TTL indexes drop expired consent requests and codes, unused
    # dynamically registered clients, and grants past their refresh expiry.
    db.oauth_clients.create_index([("expires_at", 1)], expireAfterSeconds=0)
    db.oauth_requests.create_index([("expires_at", 1)], expireAfterSeconds=0)
    db.oauth_codes.create_index([("expires_at", 1)], expireAfterSeconds=0)
    db.oauth_tokens.create_index([("access_hash", 1)], unique=True)
    db.oauth_tokens.create_index([("refresh_hash", 1)], unique=True)
    db.oauth_tokens.create_index([("uid", 1), ("revoked", 1)])
    db.oauth_tokens.create_index([("family_id", 1)])
    db.oauth_tokens.create_index([("refresh_expires_at", 1)], expireAfterSeconds=0)
    # MCP tool calls per user per UTC day (the retired Agent plan's quota): one
    # document per user per day, keyed by id; TTL drops it after the reset.
    db.mcp_usage.create_index([("expires_at", 1)], expireAfterSeconds=0)
    # Free quick availability simulations per user per UTC day (#147).
    db.free_sim_usage.create_index([("expires_at", 1)], expireAfterSeconds=0)
    # Analysis jobs on the compute service (#146): queue position counts
    # in-flight jobs by age; the app resumes a diagram's newest job; TTL drops
    # finished jobs RBD_JOB_TTL_DAYS after they finish.
    db.rbd_jobs.create_index([("status", 1), ("created_at", 1)])
    db.rbd_jobs.create_index([("uid", 1), ("rbd_id", 1), ("created_at", -1)])
    db.rbd_jobs.create_index([("uid", 1), ("cache_key", 1), ("created_at", -1)])
    db.rbd_jobs.create_index([("expires_at", 1)], expireAfterSeconds=0)
    # Unsaved fits shared between worker processes (fitting.bind_owner): gone
    # LIVE_FIT_HOURS after the fit.
    db.live_fits.create_index([("expires_at", 1)], expireAfterSeconds=0)
    # Cancels of runs computing in the web process (rbd_jobs.cancel_token).
    db.rbd_job_cancels.create_index([("expires_at", 1)], expireAfterSeconds=0)
    # Run history (#112) by diagram, and the runtime quote's calibration log (#286).
    from backend.services import rbd_runs

    rbd_runs.ensure_indexes(db)
    # Maintenance webhooks and their delivery log (TTL: 30 days after each is settled).
    from backend.services import webhooks

    webhooks.ensure_indexes(db)
    # Metered AI calls (backend/services/billing.py): credit holds, looked up
    # per user and by whether they're settled; per-user concurrency slots,
    # dropped by TTL if a holder never released one; and which user uploaded
    # each Reliability Agent file.
    db.credit_holds.create_index([("uid", 1), ("created_at", -1)])
    db.credit_holds.create_index([("settled", 1), ("created_at", 1)])
    db.credit_ledger.create_index([("uid", 1), ("kind", 1)])
    db.ai_slots.create_index([("expires_at", 1)], expireAfterSeconds=0)
    db.agent_files.create_index([("owner_id", 1)])
    # MCP file uploads (backend/services/uploads.py): TTL drops every upload
    # and its chunks an hour after it arrived (or, unused, after its link).
    from backend.services import uploads as uploads_service

    uploads_service.ensure_indexes(db)
    # One import per user at a time (backend/services/import_guard.py): TTL
    # drops a lease once it has expired.
    from backend.services import import_guard

    import_guard.ensure_indexes(db)
    # Product-usage logging: account-linked events expire after 90 days (the
    # privacy policy's promise); the identifier-free daily totals stay.
    from backend.services import usage as usage_service

    usage_service.ensure_indexes(db)
    # What changed (#41): the refit and forecast logs it compares against.
    from backend.services import workspace_changes

    workspace_changes.ensure_indexes(db)


def get_session() -> Iterator:
    """FastAPI dependency. Yields the MongoDB database handle.

    Named ``get_session`` (and the value ``session`` in callers) for continuity
    with the previous SQL layer — the services treat it as the database.
    """
    yield get_db()


# ---- Pydantic-document mapping --------------------------------------------
# Documents use the model's ``id`` as the Mongo ``_id`` for fast, unique lookups.

def to_doc(obj) -> dict:
    """Serialise a pydantic model to a MongoDB document (``_id`` = ``id``)."""
    doc = obj.model_dump()
    doc["_id"] = doc["id"]
    return doc


def from_doc(cls: Type[T], doc: Optional[dict]) -> Optional[T]:
    """Rebuild a pydantic model from a MongoDB document, or None.

    MongoDB returns datetimes as *naive* (UTC value, no tzinfo). Re-attach UTC
    so downstream ``isoformat()`` serialises with an offset — otherwise clients
    parse the timestamp as local time and it drifts by their UTC offset.
    """
    if doc is None:
        return None
    data = {}
    for k, v in doc.items():
        if k == "_id":
            continue
        if isinstance(v, datetime) and v.tzinfo is None:
            v = v.replace(tzinfo=timezone.utc)
        data[k] = v
    return cls(**data)
