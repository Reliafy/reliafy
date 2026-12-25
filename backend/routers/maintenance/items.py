"""Items and locations."""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse

from backend.maintenance.service import Maintenance
from backend.routers.maintenance._base import maintenance, tree_maintenance, tree_maintenance_write, router, _run
from backend.routers.maintenance.overview_tree import horizon_days_within


# ---- items and locations ---------------------------------------------------------------

@router.get("/items/overview")
def items_overview(product_id: str | None = None, item_class_id: str | None = None, q: str | None = None,
                   limit: int = 100, offset: int = 0, m: Maintenance = Depends(tree_maintenance)) -> JSONResponse:
    """Every item with its product, item class, position path, status and open failure reports;
    filtered and paged (before /items/{item_id})."""
    return _run(m.items_overview, product_id or None, item_class_id or None, q or None, limit, offset)


@router.get("/search")
def asset_search(q: str = "", limit: int = 50, m: Maintenance = Depends(tree_maintenance)) -> JSONResponse:
    """What's inside the assets, for the Assets list's search: positions by name or tag,
    items by name, serial or part number, each with the asset it's at (site)."""
    return _run(m.asset_search, q, limit)


@router.get("/items/of-products")
def product_items_list(m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """Every item of a product (built from one, or of a product's part), with where it is
    (before /items/{item_id})."""
    return _run(m.product_items_list)


@router.get("/items")
def list_items(item_class_id: str | None = None, manufacturer_id: str | None = None,
               m: Maintenance = Depends(tree_maintenance)) -> JSONResponse:
    """Items; item_class_id (with the classes inside it) and manufacturer_id filter them
    ("none": those with none)."""
    return _run(lambda: {"items": m.items(item_class_id, manufacturer_id)})


@router.post("/items")
def create_item(body: dict = Body(...), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    return _run(lambda: m.item(m.create_item(body.get("name"), body.get("serial", ""), body.get("part_number", ""),
                                             body.get("manufacturer", ""), body.get("notes", ""),
                                             part_id=body.get("part_id"),
                                             **{k: body[k] for k in Maintenance.ITEM_DETAILS if k in body})["id"]))


@router.get("/items/{item_id}")
def get_item(item_id: str, m: Maintenance = Depends(tree_maintenance)) -> JSONResponse:
    return _run(m.item, item_id)


@router.patch("/items/{item_id}")
def update_item(item_id: str, body: dict = Body(...), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    return _run(m.update_item, item_id, body.get("nameplate"), body.get("append_note"),
                **{k: body[k] for k in (*Maintenance.ITEM_FIELDS, *Maintenance.ITEM_DETAILS) if k in body})


@router.put("/items/{item_id}/attributes")
def set_item_attributes(item_id: str, body: dict = Body(...), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """{values: {attribute name: value}}: checked against the item's class."""
    return _run(m.set_item_attributes, item_id, body.get("values"))


@router.put("/items/{item_id}/part")
def set_item_part(item_id: str, body: dict = Body(...), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """{part_id}: the catalogue part (make and model) the item is; null unlinks it."""
    return _run(m.set_item_part, item_id, body.get("part_id"))


@router.post("/items/{item_id}/move")
def move_item(item_id: str, body: dict = Body(...), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    return _run(m.move_item, item_id, body.get("position_id"), body.get("on"))


@router.post("/items/{item_id}/place")
def place_item(item_id: str, body: dict = Body(...), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    return _run(m.place_item, item_id, body.get("location_id"), body.get("on"))


@router.get("/locations")
def list_locations(of: str | None = None, m: Maintenance = Depends(tree_maintenance)) -> JSONResponse:
    """The places you look after; of: a product's id (its design locations) or a built
    item's top position (the locations it carries) instead."""
    return _run(lambda: {"locations": m.locations(of), "tree": m.location_tree(of)})


@router.get("/places")
def list_places(horizon_days: int = 30, m: Maintenance = Depends(tree_maintenance)) -> JSONResponse:
    """The assets: each top-level location with the positions, items, open work orders
    and tasks due within horizon_days (default 30, at most 366) anywhere inside it;
    not_placed: the positions with no location (and their ids). today: the workspace's
    date, so a next date already past is said as one (overdue since…), never as "next"."""
    return _run(lambda: {**m.places(horizon_days_within(horizon_days)), "today": m.today()})


@router.get("/locations/{location_id}")
def get_location(location_id: str, m: Maintenance = Depends(tree_maintenance)) -> JSONResponse:
    return _run(m.location, location_id)


@router.post("/locations/adopt-placements")
def adopt_placements(body: dict = Body(default={}), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Fitted items' placements as their positions' locations (a one-off tidy-up);
    dry_run (default true) only lists what would change."""
    return _run(m.adopt_placements, body.get("dry_run", True) is not False)


@router.patch("/locations/{location_id}")
def update_location(location_id: str, body: dict = Body(...), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    kwargs = {k: body[k] for k in ("name", "description", "parent_id") if k in body}
    return _run(m.update_location, location_id, **kwargs)


@router.post("/locations")
def create_location(body: dict = Body(...), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    return _run(m.create_location, body.get("name"), body.get("parent_id"), body.get("description", ""),
                body.get("design_of"))
