"""Manufacturers."""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse

from backend.maintenance.service import Maintenance
from backend.routers.maintenance._base import maintenance, maintenance_write, router, _run


@router.get("/manufacturers")
def list_manufacturers(m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(lambda: {"manufacturers": m.manufacturers()})


@router.post("/manufacturers")
def create_manufacturer(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.create_manufacturer, body.get("name"), body.get("aliases") or [])


@router.get("/manufacturers/match")
def match_manufacturer(text: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(m.match_manufacturer, text)


@router.post("/manufacturers/link")
def link_manufacturer(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{target_id: an item or part, manufacturer_id (null unlinks it)}."""
    return _run(m.link_manufacturer, body.get("target_id"), body.get("manufacturer_id"))


@router.post("/manufacturers/link-by-name")
def link_manufacturers_by_name(body: dict = Body(default={}),
                               m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.link_manufacturers_by_name, body.get("dry_run", True) is not False)


@router.get("/manufacturers/{manufacturer_id}")
def get_manufacturer(manufacturer_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(m.manufacturer, manufacturer_id)


@router.patch("/manufacturers/{manufacturer_id}")
def update_manufacturer(manufacturer_id: str, body: dict = Body(...),
                        m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """name; add_aliases, remove_aliases."""
    return _run(m.update_manufacturer, manufacturer_id, body.get("name"), body.get("add_aliases") or [],
                body.get("remove_aliases") or [])


@router.post("/manufacturers/{manufacturer_id}/merge")
def merge_manufacturers(manufacturer_id: str, body: dict = Body(...),
                        m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.merge_manufacturers, manufacturer_id, body.get("into_id"))
