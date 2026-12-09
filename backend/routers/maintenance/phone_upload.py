"""Photo links, and the phone upload page they open (public: the link's token is
the credential).
"""

from __future__ import annotations

from fastapi import Body, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from backend import config
from backend.db import get_db
from backend.maintenance.access import allowed
from backend.maintenance import documents as documents_mod
from backend.maintenance import photos as photos_mod
from backend.maintenance.service import Invalid, LimitReached, Maintenance, NotFound
from backend.services import access as access_service
from backend.services import time_zones
from backend.errors import client_message
from backend.routers.maintenance._base import (
    document_links, get_store, ingest_photo, maintenance_write, _package, public_router, _read_body, router,
    _run, served_document,
)


def photo_links() -> photos_mod.PhotoLinks:
    """The package's ``photo_links``, looked up at each call (a test replaces it there, and
    the routes below must then use the replacement). The real one is in ``_base``."""
    return _package().photo_links()


@router.post("/photo-links")
def create_photo_link(request: Request, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A link for adding photos from a phone with no sign-in (see photos.py)."""
    def go():
        target = m.photo_target(str(body.get("target_id") or ""))
        return link_payload(request, m, target, str(body.get("caption") or "")[:200])
    return _run(go)


def link_payload(request_or_base, m: Maintenance, target: dict, caption: str = "") -> dict:
    m.check_limits()
    doc, token = photo_links().create(m.org, m.actor or m.org, target, caption)
    if isinstance(request_or_base, str):
        base = request_or_base
    else:
        base = config.PUBLIC_BASE_URL or str(request_or_base.base_url).rstrip("/")
    return {**photos_mod.PhotoLinks.public(doc), "url": f"{base}/photos/up/{doc['_id']}?t={token}",
            "max_photos": photos_mod.MAX_PER_LINK}


# ---- the phone upload page (public: the link's token is the credential) ---------------------

def _link_or_none(link_id: str, t: str) -> dict | None:
    """The link, if it exists and the token is its own. The id's form and the
    token are checked before the database is."""
    if not config.MAINTENANCE_ENABLED or not t or len(t) > 100 or not photos_mod.link_id_ok(link_id):
        return None
    return photo_links().get(link_id, token=t)


def _creator_may_write(doc: dict) -> bool:
    """Whether the person who made the link may still add to its workspace:
    still allowed Maintenance, and for a team, still a member who may edit in
    a team that isn't frozen."""
    from backend.services import billing as billing_service

    db = get_db()
    uid = doc["uid"]
    user = {**(db.users.find_one({"_id": uid}) or {}), "uid": uid}
    if not allowed(user):
        return False
    org = doc["org"]
    if org == uid:
        return True
    if not access_service.is_team_owner(org):
        return False
    team = next((t for t in access_service.user_teams(db, uid)
                 if access_service.team_principal(t["_id"]) == org), None)
    return (team is not None and not access_service.team_frozen(db, team, billing_service)
            and access_service.member_can_edit(db, user, billing_service))


def _open_link(link_id: str, t: str) -> tuple[dict | None, JSONResponse | None]:
    """The link for a post to it, or the response refusing it."""
    doc = _link_or_none(link_id, t)
    if doc is None:
        return None, JSONResponse(status_code=404, content={"detail": "This link isn't valid."})
    if photos_mod.PhotoLinks.expired(doc):
        return None, JSONResponse(status_code=410, content={"detail": "This link has expired. Ask for a new one."})
    if not _creator_may_write(doc):
        return None, JSONResponse(status_code=410, content={"detail": "This link can no longer add photos. "
                                                                         "Ask for a new one."})
    return doc, None


@public_router.get("/photos/up/{link_id}", include_in_schema=False)
def upload_page(link_id: str, t: str = "") -> HTMLResponse:
    from backend.maintenance.upload_page import render

    doc = _link_or_none(link_id, t)
    headers = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex"}
    if doc is None:
        return HTMLResponse(render(None, "This link isn't valid. Ask for a new one."), status_code=404, headers=headers)
    problem = photo_links().usable(doc)
    html, nonce = render(doc, problem, with_nonce=True)
    headers["Content-Security-Policy"] = (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'unsafe-inline'; "
                                          "img-src blob:; connect-src 'self'; base-uri 'none'; form-action 'none'")
    return HTMLResponse(html, headers=headers)


@public_router.get("/api/maintenance/document-links/{link_id}", include_in_schema=False)
def open_document_link(link_id: str, t: str = "", download: bool = False) -> Response:
    """A stored PDF through a download link (documents.DocumentLinks): the
    link's token is the credential. Anything wrong is the same 404."""
    missing = JSONResponse(status_code=404, content={"detail": "This link isn't valid or has expired (links last "
                                                               f"{documents_mod.LINK_MINUTES} minutes). Read the "
                                                               "document again for a new one."},
                           headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
    if not config.MAINTENANCE_ENABLED or not t or len(t) > 100:
        return missing
    link = document_links().get(link_id, t)
    if link is None:
        return missing
    found = served_document(Maintenance(get_store(), link["org"], None), link["document_id"])
    if found is None:
        return missing
    d, data = found
    return Response(content=data, media_type=documents_mod.CONTENT_TYPE,
                    headers=documents_mod.headers(d.get("file_name") or "", download, cache="no-store"))


def _reserve(link_id: str, t: str) -> tuple[dict | None, JSONResponse | None]:
    """Check the link and take one of its places for a photo (blocking: run it
    off the event loop)."""
    doc, refused = _open_link(link_id, t)
    if refused is not None:
        return None, refused
    links = photo_links()
    if not links.reserve(doc["_id"]):
        problem = links.usable(links.get(doc["_id"]) or doc) or "This link can't take another photo."
        return None, JSONResponse(status_code=410, content={"detail": problem})
    return doc, None


def _by_link(doc: dict) -> Maintenance:
    """The workspace an upload link adds to, in its time zone."""
    return Maintenance(get_store(), doc["org"], doc["uid"], time_zone=time_zones.of_owner(get_db(), doc["org"]))


def _store_by_link(doc: dict, raw: bytes) -> JSONResponse:
    """Clean, store and record a photo sent through a link whose place is
    reserved; the place is given back if the photo isn't kept."""
    links = photo_links()
    try:
        m = _by_link(doc)
        result = ingest_photo(m, doc["target_id"], raw, doc.get("caption", ""), "link")
    except photos_mod.Busy as err:
        links.release(doc["_id"])
        return JSONResponse(status_code=503, content={"detail": client_message(err)}, headers={"Retry-After": "30"})
    except LimitReached as err:
        links.release(doc["_id"])
        return JSONResponse(status_code=err.status, content={"detail": client_message(err)})
    except (photos_mod.BadPhoto, Invalid) as err:
        links.release(doc["_id"])
        return JSONResponse(status_code=422, content={"detail": client_message(err)})
    except NotFound:
        links.release(doc["_id"])
        return JSONResponse(status_code=404, content={"detail": "What this link was for no longer exists."})
    except BaseException:
        links.release(doc["_id"])
        raise
    links.add_photo(doc["_id"], result["photo"]["id"], result["location_offer"])
    return JSONResponse(content={"photo_id": result["photo"]["id"], "location_offer": result["location_offer"],
                                 "target_name": doc["target_name"]})


@public_router.post("/photos/up/{link_id}", include_in_schema=False)
async def upload_by_link(link_id: str, request: Request, t: str = "") -> JSONResponse:
    if not config.MAINTENANCE_ENABLED or not t or not photos_mod.link_id_ok(link_id):
        return JSONResponse(status_code=404, content={"detail": "This link isn't valid."})
    # Database work and decoding block: both run off the event loop.
    doc, refused = await run_in_threadpool(_reserve, link_id, t)
    if refused is not None:
        return refused
    try:
        raw = await _read_body(request)
    except photos_mod.BadPhoto as err:
        await run_in_threadpool(lambda: photo_links().release(doc["_id"]))
        return JSONResponse(status_code=422, content={"detail": client_message(err)})
    except BaseException:
        await run_in_threadpool(lambda: photo_links().release(doc["_id"]))
        raise
    return await run_in_threadpool(_store_by_link, doc, raw)


@public_router.post("/photos/up/{link_id}/location", include_in_schema=False)
def answer_location(link_id: str, t: str = "", body: dict = Body(...)) -> JSONResponse:
    """The uploader's answer: save this photo's location as where the equipment is, or not."""
    doc, refused = _open_link(link_id, t)
    if refused is not None:
        return refused
    save = bool(body.get("save"))
    offer = photo_links().answer(doc["_id"], str(body.get("photo_id") or ""), "saved" if save else "declined")
    if offer is None:
        return JSONResponse(status_code=404, content={"detail": "No location to answer for that photo."})
    if save:
        m = _by_link(doc)
        try:
            m.set_coordinates(doc["target_id"], offer["lat"], offer["lon"], "photo")
        except (Invalid, NotFound) as err:
            return JSONResponse(status_code=422, content={"detail": client_message(err)})
    return JSONResponse(content={"saved": save})
