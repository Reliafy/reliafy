"""The maintenance routers and what every route module shares: the stores, the
dependencies that give a route its ``Maintenance``, the helpers for documents and
photos, and ``_run``.
"""

from __future__ import annotations

import threading
import os

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from backend import config
from backend.db import get_db, is_simulated
from backend.maintenance.access import allowed
from backend.maintenance import documents as documents_mod
from backend.maintenance import photos as photos_mod
from backend.maintenance.service import (
    PROJECTORS, Invalid, LimitReached, Maintenance, NeedsChoice, NotFound, WorkManagementOff,
    work_management_on,
)
from backend.maintenance.store import new_id
from backend.maintenance.store import GraphStore, MongoEventLog
from backend.services import access as access_service
from backend.services.access import AccessCtx, get_access
from backend.errors import client_message


router = APIRouter(prefix="/api/maintenance")
# The phone upload page and its posts: the link's token is the credential.
public_router = APIRouter()

_store_lock = threading.Lock()


def _package():
    """``backend.routers.maintenance`` itself, read when called. The stores (``_store``,
    ``_photo_store``, ``_document_store``) are kept on it, and tests replace those and a
    two functions there (``_overview``, ``photo_links``), so code in this package reads
    those through it."""
    from backend.routers import maintenance as package

    return package


def _use_mongo() -> bool:
    mode = config.MAINTENANCE_STORE
    return mode == "mongo" or (mode == "auto" and not is_simulated())


def get_photo_store():
    package = _package()
    with _store_lock:
        if package._photo_store is None:
            package._photo_store = (photos_mod.MongoPhotoStore(get_db()) if _use_mongo() else
                                    photos_mod.FilePhotoStore(os.path.join(
                                        os.path.dirname(os.path.abspath(config.MAINTENANCE_DB_PATH)), "photos")))
        return package._photo_store


def photo_links() -> photos_mod.PhotoLinks:
    return photos_mod.PhotoLinks(get_db())


def get_document_store():
    package = _package()
    with _store_lock:
        if package._document_store is None:
            package._document_store = (documents_mod.MongoDocumentStore(get_db()) if _use_mongo() else
                                       documents_mod.FileDocumentStore(os.path.join(
                                           os.path.dirname(os.path.abspath(config.MAINTENANCE_DB_PATH)), "documents")))
        return package._document_store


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
    store = None
    for document_id in out["documents_removed"]:
        if m.document(document_id).get("stored"):
            store = store or get_document_store()
            store.delete(document_id)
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


async def _read_document_body(request: Request) -> bytes:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > documents_mod.MAX_UPLOAD_BYTES:
        raise documents_mod.too_big()
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > documents_mod.MAX_UPLOAD_BYTES:
            raise documents_mod.too_big()
    return bytes(body)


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


async def _read_body(request: Request) -> bytes:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > photos_mod.MAX_UPLOAD_BYTES:
        raise photos_mod.BadPhoto("The photo is over 20 MB.")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > photos_mod.MAX_UPLOAD_BYTES:
            raise photos_mod.BadPhoto("The photo is over 20 MB.")
    return bytes(body)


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
    package = _package()
    with _store_lock:
        if package._store is None:
            package._store = _make_store()
        store = package._store
    store.sync()
    return store


def maintenance(ctx: AccessCtx = Depends(get_access)) -> Maintenance:
    if not allowed(ctx.user):
        raise HTTPException(status_code=404, detail="Not found.")
    return Maintenance(get_store(), ctx.write_owner, ctx.uid, time_zone=ctx.time_zone)


class WriteDenied(Exception):
    """A write refused for the workspace (frozen team, view-only member):
    answered with the same body as the rest of the app's write refusals."""

    def __init__(self, status: int, payload: dict):
        super().__init__(payload.get("detail", ""))
        self.status, self.payload = status, payload


async def write_denied_handler(request: Request, exc: WriteDenied) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content=exc.payload)


def maintenance_write(ctx: AccessCtx = Depends(get_access)) -> Maintenance:
    """For a route that changes the workspace: as :func:`maintenance`, and
    refused like any other write in a frozen team or to a team member who may
    only view."""
    m = maintenance(ctx)
    denied = access_service.workspace_write_denial(ctx)
    if denied is not None:
        raise WriteDenied(*denied)
    return m


def _run(fn, *args, **kwargs) -> JSONResponse:
    try:
        return JSONResponse(content=fn(*args, **kwargs))
    except NotFound:
        return JSONResponse(status_code=404, content={"detail": "Not found."})
    except NeedsChoice as err:
        # Not a refusal: the move goes ahead once the caller says what its tasks count there.
        return JSONResponse(status_code=409, content={"detail": client_message(err), "needs_choice": err.choice})
    except (LimitReached, WorkManagementOff) as err:
        return JSONResponse(status_code=err.status, content={"detail": client_message(err)})
    except photos_mod.Busy as err:
        return JSONResponse(status_code=503, content={"detail": client_message(err)}, headers={"Retry-After": "30"})
    except (Invalid, photos_mod.BadPhoto) as err:
        return JSONResponse(status_code=422, content={"detail": client_message(err)})


def _work_management_on() -> None:
    """The work-management routes' gate: with work management turned off (WORK_MANAGEMENT),
    each answers 409 saying so; work orders stay in the log, hidden."""
    if not work_management_on():
        raise HTTPException(status_code=409, detail=str(WorkManagementOff()))


WORK_ORDERS = [Depends(_work_management_on)]
