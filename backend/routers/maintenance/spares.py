"""A position's parts list, and where the spares fall short."""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse

from backend.maintenance.service import Maintenance
from backend.routers.maintenance._base import maintenance, maintenance_write, router, _run


# ---- a position's parts list, and where the spares fall short -----------------------------

@router.get("/positions/{position_id}/parts")
def position_parts(position_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(m.position_parts, position_id)


@router.post("/positions/{position_id}/parts")
def add_position_part(position_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.add_position_part, position_id, body.get("part_id"), body.get("role") or "component",
                body.get("quantity", 1), body.get("critical", False), body.get("min_on_hand"), body.get("notes", ""))


@router.patch("/position-parts/{listing_id}")
def update_position_part(listing_id: str, body: dict = Body(...),
                         m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.update_position_part, listing_id, body.get("role"), body.get("quantity"), body.get("critical"),
                body["min_on_hand"] if "min_on_hand" in body else ..., body.get("notes"))


@router.delete("/position-parts/{listing_id}")
def remove_position_part(listing_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.remove_position_part, listing_id)


@router.get("/spares")
def spares_cover(include_unlisted: bool = False, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(m.spares_cover, include_unlisted)
