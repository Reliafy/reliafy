"""Photos and coordinates."""

from __future__ import annotations

from fastapi import Body, Depends, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from backend.maintenance import photos as photos_mod
from backend.maintenance.service import Maintenance
from backend.errors import client_message
from backend.routers.maintenance._base import (
    ingest_photo, maintenance, maintenance_write, _read_body, remove_photo, router, _run, served_photo,
)


# ---- photos and coordinates ----------------------------------------------------------------

@router.post("/photos")
async def add_photo(request: Request, target_id: str, caption: str = "",
                    m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Add a photo (the request body is the image) to a position, location,
    item or work order."""
    try:
        raw = await _read_body(request)
    except photos_mod.BadPhoto as err:
        return JSONResponse(status_code=422, content={"detail": client_message(err)})
    # Decoding is CPU-bound: off the event loop (photos.clean limits how many at once).
    return await run_in_threadpool(_run, ingest_photo, m, target_id, raw, caption[:200], "app")


@router.get("/photos/{photo_id}")
def get_photo(photo_id: str, size: str = "thumb", m: Maintenance = Depends(maintenance)) -> Response:
    data = served_photo(m, photo_id, size)
    if data is None:
        return JSONResponse(status_code=404, content={"detail": "Not found."})
    return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=300"})


@router.delete("/photos/{photo_id}")
def delete_photo(photo_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(remove_photo, m, photo_id)


@router.post("/photos/{photo_id}/link")
def link_photo(photo_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{target_id}: show the photo on another position, location, item or work order too."""
    return _run(m.link_photo, photo_id, str(body.get("target_id") or ""))


@router.post("/photos/{photo_id}/unlink")
def unlink_photo(photo_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{target_id}: take the photo off one place (never its last)."""
    return _run(m.unlink_photo, photo_id, str(body.get("target_id") or ""))


@router.post("/photos/{photo_id}/move")
def move_photo(photo_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{target_id, from_id?}: move the photo off from_id (or off everywhere else) to target_id."""
    return _run(m.move_photo, photo_id, str(body.get("target_id") or ""), body.get("from_id") or None)


@router.post("/coordinates")
def set_coordinates(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.set_coordinates, body.get("node_id"), body.get("lat"), body.get("lon"),
                body.get("source") or "manual")


@router.delete("/coordinates/{node_id}")
def clear_coordinates(node_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.clear_coordinates, node_id)
