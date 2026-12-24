"""The maintenance graph store for this process, and the photo, document and
field-report (capture) stores beside it: made when first asked for, and kept
here.

``get_store`` is the one way in to the graph for routes, MCP tools, jobs and
scripts. Tests put their own stores in place by setting ``_store``,
``_photo_store``, ``_document_store`` or ``_capture_store`` on this module. The routes reach all of
this through ``backend.routers.maintenance``, which re-exports it.
"""

from __future__ import annotations

import os
import sys
import threading

from backend import config, read_only
from backend.db import get_db, is_simulated
from backend.maintenance import captures as captures_mod
from backend.maintenance import documents as documents_mod
from backend.maintenance import photos as photos_mod
from backend.maintenance import webhook_runner
from backend.maintenance.access import access_of
from backend.maintenance.people import People
from backend.maintenance.service import PROJECTORS, Maintenance, NotFound
from backend.maintenance.store import GraphStore, MongoEventLog, new_id
from backend.maintenance.work_requests import Requests, reporter_may

# The stores, made when first asked for (tests put their own in their place).
_store: GraphStore | None = None
_photo_store = None
_document_store = None
_capture_store = None
_capture_lock = threading.Lock()
_store_lock = threading.Lock()


def _use_mongo() -> bool:
    mode = config.MAINTENANCE_STORE
    return mode == "mongo" or (mode == "auto" and not is_simulated())


def get_photo_store():
    package = sys.modules[__name__]
    with _store_lock:
        if package._photo_store is None:
            package._photo_store = (photos_mod.MongoPhotoStore(get_db()) if _use_mongo() else
                                    photos_mod.FilePhotoStore(os.path.join(
                                        os.path.dirname(os.path.abspath(config.MAINTENANCE_DB_PATH)), "photos")))
        return package._photo_store


def photo_links() -> photos_mod.PhotoLinks:
    return photos_mod.PhotoLinks(get_db())


def get_document_store():
    package = sys.modules[__name__]
    with _store_lock:
        if package._document_store is None:
            package._document_store = (documents_mod.MongoDocumentStore(get_db()) if _use_mongo() else
                                       documents_mod.FileDocumentStore(os.path.join(
                                           os.path.dirname(os.path.abspath(config.MAINTENANCE_DB_PATH)), "documents")))
        return package._document_store


def get_capture_store():
    package = sys.modules[__name__]
    with _capture_lock:
        if package._capture_store is None:
            package._capture_store = (
                captures_mod.MongoCaptureStore(get_db()) if _use_mongo() else
                captures_mod.FileCaptureStore(os.path.join(
                    os.path.dirname(os.path.abspath(config.MAINTENANCE_DB_PATH)), "captures")))
        return package._capture_store


def captures_for(m: Maintenance) -> captures_mod.Captures:
    return captures_mod.Captures(m, get_capture_store(), get_photo_store(), get_db())


def requests_for(m: Maintenance) -> Requests:
    return Requests(m, captures_for(m))


def retention_run(db, store) -> dict:
    """For the daily run (backend/maintenance/daily.py): field reports past
    their keep-until day have their content deleted (captures.py)."""
    return captures_mod.retention_run(store, get_capture_store(), get_photo_store(), db)


def ingest_document(m: Maintenance, raw: bytes, filename: str = "", title: str = "", kind: str = "other",
                    target_id: str | None = None, position_class: str | None = None) -> dict:
    """Check, store and record one PDF on an item, a position or a position
    class. Its bytes are kept as they came (see documents.py)."""
    import hashlib

    m.check_stored_document(len(raw or b""), kind, target_id, position_class)
    documents_mod.check_pdf(raw)
    m.check_limits()
    document_id = new_id()
    store = get_document_store()
    store.put(document_id, raw)
    try:
        return m.add_stored_document(document_id, documents_mod.file_name(filename), len(raw),
                                     hashlib.sha256(raw).hexdigest(), title, kind, target_id, position_class)
    except Exception:
        store.delete(document_id)
        raise


def remove_document(m: Maintenance, document_id: str) -> dict:
    """Remove a document; a stored PDF's bytes are deleted too (the history
    keeps that it was there)."""
    stored = bool(m.document(document_id).get("stored"))
    out = m.remove_document(document_id)
    if stored:
        get_document_store().delete(document_id)
    return out


def remove_function(m: Maintenance, function_id: str, cascade: bool = False, dry_run: bool = False) -> dict:
    """Delete a function (see Maintenance.remove_function); the kept PDFs on it
    go with it, bytes and all (the history keeps that they were there). With
    ``cascade`` (everything under it goes, and Undo brings it back) the bytes are
    kept, so the undo brings the PDFs back whole."""
    if cascade or dry_run:
        return m.remove_function(function_id, cascade=cascade, dry_run=dry_run)
    out = m.remove_function(function_id)
    for document_id in out["documents_removed"]:
        if m.document(document_id).get("stored"):
            m.afterwards(lambda on, stored=document_id: get_document_store().delete(stored))
    return out


def served_document(m: Maintenance, document_id: str) -> tuple[dict, bytes] | None:
    """A stored PDF and its bytes, if it's in this workspace and hasn't been
    removed."""
    try:
        d = m.stored_document(document_id)
    except NotFound:
        return None
    data = get_document_store().get(d["id"])
    return (d, data) if data is not None else None


def document_links() -> documents_mod.DocumentLinks:
    return documents_mod.DocumentLinks(get_db())


def document_link(base: str, m: Maintenance, document_id: str) -> dict:
    """A stored PDF as a reader sees it, with links to open and download it
    that work for documents.LINK_MINUTES with no sign-in (for an agent)."""
    out = m.document(document_id)
    if out.get("removed") or not out.get("stored"):
        return out
    doc, token = document_links().create(m.org, document_id)
    url = f"{base.rstrip('/')}/api/maintenance/document-links/{doc['_id']}?t={token}"
    return {**out, "open_url": url, "download_url": url + "&download=1",
            "links_expire_at": doc["expires_at"].isoformat()}


def ingest_photo(m: Maintenance, target_id: str, raw: bytes, caption: str = "", via: str = "app") -> dict:
    """Clean, store and record one photo. Returns the photo and any location
    it carried (offered, never stored on the photo). Blocks: call it off the
    event loop."""
    m.photo_target(target_id)
    m.check_limits()
    m.check_photo_quota()
    cleaned = photos_mod.clean(raw)
    photo_id = new_id()
    store = get_photo_store()
    store.put(photo_id, "full", cleaned["full"])
    store.put(photo_id, "thumb", cleaned["thumb"])
    try:
        photo = m.add_photo(photo_id, target_id, cleaned, caption, via)
    except Exception:
        store.delete(photo_id)
        raise
    return {"photo": photo, "location_offer": cleaned["gps"]}


def remove_photo(m: Maintenance, photo_id: str) -> dict:
    """Remove a photo from what it shows, and delete its stored bytes (the
    history keeps that it was there)."""
    m.remove_photo(photo_id)
    get_photo_store().delete(photo_id)
    return {"removed": photo_id}


def served_photo(m: Maintenance, photo_id: str, size: str) -> bytes | None:
    """A photo's bytes, if it's in this workspace and hasn't been removed."""
    try:
        if m.photo(photo_id).get("removed"):
            return None
    except NotFound:
        return None
    return get_photo_store().get(photo_id, "full" if size == "full" else "thumb")


def _make_store():
    """The graph store the config asks for (docs/maintenance-graph.md): the SQLite
    graph (with a Neo4j mirror when MAINTENANCE_GRAPH_MIRROR=neo4j), or Neo4j
    itself when MAINTENANCE_GRAPH=neo4j."""
    from backend.maintenance.series import MongoSeries
    from backend.maintenance.service import PROJECTION_VERSION
    from backend.maintenance.signals import MongoSnapshots

    if config.MAINTENANCE_GRAPH == "neo4j":
        from backend.maintenance.neo4j_store import Neo4jGraphStore, connect
        from backend.maintenance.store import SqliteEventLog, open_sqlite

        if _use_mongo():
            log, series = MongoEventLog(get_db()), MongoSeries(get_db())
            snapshots = MongoSnapshots(get_db())
        else:
            log, series = SqliteEventLog(open_sqlite(config.MAINTENANCE_DB_PATH)), None
            snapshots = None
        # A namespace per projection version: a new version builds its graph beside
        # the old one, which the processes still running the old version keep using.
        return Neo4jGraphStore(connect(), PROJECTORS, log, series=series, snapshots=snapshots,
                               version=PROJECTION_VERSION,
                               namespace=f"{config.MAINTENANCE_GRAPH_NAMESPACE}graph-v{PROJECTION_VERSION}")
    if _use_mongo():
        store = GraphStore(":memory:", PROJECTORS, MongoEventLog(get_db()), series=MongoSeries(get_db()),
                           snapshots=MongoSnapshots(get_db()), version=PROJECTION_VERSION)
    else:
        store = GraphStore(config.MAINTENANCE_DB_PATH, PROJECTORS, version=PROJECTION_VERSION)
    from backend.maintenance.mirror import attach_from_config

    attach_from_config(store)
    return store


def get_store() -> GraphStore:
    """The graph, caught up with the log (other processes may have written)."""
    package = sys.modules[__name__]
    with _store_lock:
        if package._store is None:
            package._store = webhook_runner.attach(_make_store())
        store = package._store
    store.sync()
    return store


def link_payload(request_or_base, m: Maintenance, target: dict, caption: str = "") -> dict:
    """A link for adding photos to ``target`` from a phone with no sign-in (see
    photos.py); ``request_or_base`` is the request, or the site's base URL."""
    m.check_limits()
    doc, token = photo_links().create(m.org, m.actor or m.org, target, caption)
    if isinstance(request_or_base, str):
        base = request_or_base
    else:
        base = config.PUBLIC_BASE_URL or str(request_or_base.base_url).rstrip("/")
    return {**photos_mod.PhotoLinks.public(doc), "url": f"{base}/photos/up/{doc['_id']}?t={token}",
            "max_photos": photos_mod.MAX_PER_LINK}


def maintenance_or_none(ctx, tree: bool = False, write: bool = False,
                        keep_reports: bool = False) -> Maintenance | None:
    """The caller's Maintenance in their active workspace, or None where they may
    not use it (the routes answer 404 then). ``tree``: a route of the asset tree or
    its failure reports, open to every signed-in account (access.tree_allowed); one
    who hasn't the rest gets a Maintenance with ``cmms`` off and, on the Free
    plan in their own workspace, the Free caps (core/free_caps.py). One who may only
    read (access.py) gets one that refuses every change. ``write``: for a change; an
    account whose Pro ended reads all of its workspace, and changes the tree and its
    failure reports as a Free one. ``keep_reports``: to keep or delete a field report and
    nothing else, which that account may do too."""
    a = access_of(ctx)
    if a.all and not (tree and write and a.edit_tree and not a.edit):
        return workspace_of(ctx.write_owner, ctx.user, ctx.time_zone, a, keep_reports)
    if not (tree and a.tree):
        return None
    m = Maintenance(get_store(), ctx.write_owner, ctx.uid, time_zone=ctx.time_zone)
    m.cmms = False
    m.free_caps = free_caps_of(ctx)
    return m


def to_report_in(ctx) -> Maintenance | None:
    """The caller's Maintenance to report a problem with, or None where they may not open it. Somebody who may
    only view the workspace, by their plan or by their account's role, gets one that writes a request of their
    own and its photos, and refuses everything else (work_requests.reporter_may)."""
    m = maintenance_or_none(ctx)
    if m is None:
        return None
    if ctx.user.get("org_role") == "read_only":
        m.read_only = m.read_only or (read_only.READ_ONLY_MESSAGE, "read_only")
    if m.read_only and access_of(ctx).report:
        m.may_still = reporter_may
    return m


def workspace_of(org: str, user: dict, time_zone: str | None, a, keep_reports: bool = False,
                 actor: str | None = None) -> Maintenance:
    """A workspace's Maintenance for someone who may open it (``a``: access.access_of), refusing
    their changes when they may only read it. ``keep_reports``: as in :func:`maintenance_or_none`.
    ``actor``: who its changes are by, when that's not ``user``."""
    m = Maintenance(get_store(), org, actor or user["uid"], time_zone=time_zone)
    m.people = People(get_db(), org, user)
    m.read_only = a.read_only(keep_reports)
    return m


def opened(user: dict, org: str, actor: str, time_zone: str | None) -> Maintenance | None:
    """The workspace of the owner id ``org`` for this person, or None where they may not open all of
    its Maintenance."""
    a = access_of(user, org)
    return workspace_of(org, user, time_zone, a, actor=actor) if a.all else None


def own_maintenance(user: dict, write: bool = False, keep_reports: bool = False) -> Maintenance | None:
    """A person's own workspace, for what acts for them outside the app's routes (an agent, an API
    token): None where they may not open it. Where they may only read it, it refuses every change;
    ``write`` refuses at once (ReadOnly), before any of the request is read. ``keep_reports``: as in
    :func:`maintenance_or_none`."""
    from backend.services import time_zones

    a = access_of(user)
    if not a.all:
        return None
    m = workspace_of(user["uid"], user, time_zones.of_owner(get_db(), user["uid"]), a,
                     keep_reports)
    if write:
        m._may_write()
    return m


def free_caps_of(ctx) -> dict | None:
    """The Free caps on the tree and failure reports for this caller here: in their
    own workspace on a plan with caps; None in a team's (editing there needs Pro),
    with billing off, and for Pro and operators."""
    from backend.services import billing as billing_service

    if not config.BILLING_ENABLED or not ctx.is_personal or billing_service.is_admin_user(ctx.user):
        return None
    plan = billing_service.account(get_db(), ctx.uid)["active_plan"]
    caps = {kind: billing_service.cap_for(kind, plan) for kind in ("tree_lines", "failure_reports")}
    return caps if any(v is not None for v in caps.values()) else None


def _register_counts() -> None:
    """The Billing page's counts of the tree's lines and failure reports (billing.owned_count)."""
    from backend.maintenance.core.free_caps import in_use
    from backend.services import billing as billing_service

    for kind in billing_service.MAINTENANCE_KINDS:
        billing_service.register_graph_count(kind, lambda uid, kind=kind: in_use(get_store(), uid, kind))


_register_counts()
