"""Products: design trees, and the items built from them."""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse

from backend.db import get_session
from backend.maintenance.service import Maintenance
from backend.services.access import AccessCtx, get_access
from backend.routers.maintenance._base import maintenance, maintenance_write, router, _run


# ---- products: design trees, and the items built from them ------------------------------

@router.get("/products")
def list_products(m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """Every product (a design tree): its part, revision, positions, items built and their open reports."""
    return _run(m.products)


@router.post("/products")
def create_product(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A product: its design's top position and its part (part_number: a new one; part_id: one in the
    catalogue), declared together."""
    return _run(m.create_product, body.get("name"), body.get("part_number", ""), body.get("rev", ""),
                body.get("description", ""), body.get("part_id"))


@router.get("/products/{product_id}")
def get_product(product_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(m.product, product_id)


@router.get("/products/{product_id}/items")
def product_items(product_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The items built from a product, by serial."""
    return _run(m.product_items, product_id)


@router.get("/products/{product_id}/readings")
def item_readings(product_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
                  m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The meters of every item built from a product, the items down and the meters across, each with its last
    reading (see backend/maintenance/item_readings.py)."""
    from backend.maintenance import item_readings as readings
    from backend.maintenance import position_models as pm

    return _run(readings.table, m, pm.fetcher(session, ctx.read_owners, ctx.hidden), product_id)


@router.post("/products/{product_id}/readings")
def save_item_readings(product_id: str, body: dict = Body(...),
                       m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Record many items' readings at once (readings: [{position_id, unit, value, on?}]; on: the day for the
    rest, default today). All of them or, with any problem, none: {ok, saved, counters, problems}."""
    from backend.maintenance import item_readings as readings

    return _run(readings.save, m, product_id, body.get("readings"), body.get("on"))


@router.post("/products/{product_id}/meters")
def add_design_meter(product_id: str, body: dict = Body(...),
                     m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A counter for each item built from the design from now on: {position_id? (the whole item), unit, name?}."""
    return _run(lambda: {"design_meters": m.add_design_meter(product_id, body.get("position_id"), body.get("unit"),
                                                             body.get("name"))})


@router.delete("/products/{product_id}/meters/{meter_id}")
def remove_design_meter(product_id: str, meter_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Take a meter off the design; the items built already keep theirs."""
    return _run(lambda: {"design_meters": m.remove_design_meter(product_id, meter_id)})


@router.post("/products/{product_id}/build")
def build_item(product_id: str, body: dict = Body(...), session=Depends(get_session),
               ctx: AccessCtx = Depends(get_access), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Build an item from a product by serial (dry_run, the default, only says what it would make).
    on: the day it was built (required to build, or date_unknown true): its positions start then and
    the item is fitted new then. The item gets the design's life models, redundancy sets and missions
    (counts.missions), each following the design's until it's edited on the item."""
    from backend.maintenance import built_missions

    return _run(built_missions.build_item, m, session, ctx.read_owners, ctx.hidden, product_id, body.get("serial"),
                body.get("rev"), body.get("name"), body.get("dry_run", True) is not False, body.get("on"),
                bool(body.get("date_unknown")), True, body.get("from_precision"))


@router.get("/products/{product_id}/design-changes")
def design_changes(product_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """What differs between a product's design and each item built from it, its revisions and recent Applies."""
    return _run(m.design_changes, product_id)


@router.post("/products/{product_id}/apply")
def apply_design(product_id: str, body: dict = Body(default={}),
                 m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Apply the design's changes to items built from it (items: their tops; changes: change keys;
    rev: the revision they're marked with; spread_from: a date to spread the new tasks' first dates
    from, over the items). dry_run (the default) writes nothing."""
    return _run(m.apply_design, product_id, body.get("items"), body.get("changes"), body.get("rev"),
                body.get("dry_run", True) is not False, body.get("spread_from"))


@router.post("/products/{product_id}/revisions")
def new_revision(product_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Name a change to the design: a revision label and today's date (nothing else moves)."""
    return _run(m.new_revision, product_id, body.get("rev"), body.get("note", ""))


@router.post("/design-applies/{apply_id}/undo")
def undo_apply(apply_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Undo an Apply, until something is recorded on a position it added."""
    return _run(m.undo_apply, apply_id)


@router.post("/follow-design")
def follow_design(body: dict = Body(...), session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
                  m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Follow the design again: a built item's copy edited there (kind group, model, task or mission;
    copy_id) set back to its design's. dry_run (the default) shows both."""
    dry = body.get("dry_run", True) is not False
    if body.get("kind") == "mission":
        from backend.maintenance import built_missions

        return _run(built_missions.follow_mission, m, session, ctx.read_owners, ctx.hidden, body.get("copy_id"), dry)
    return _run(m.follow_design, str(body.get("kind") or ""), body.get("copy_id"), dry)


@router.delete("/products/{product_id}/design")
def clear_design(product_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """The tree isn't a product's design any more."""
    return _run(m.clear_design, product_id)


@router.put("/positions/{position_id}/design")
def declare_design(position_id: str, body: dict = Body(default={}),
                   m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Make a top-level tree a product's design, or change its rev or part."""
    return _run(m.declare_design, position_id, body.get("part_id"), body.get("rev"))


@router.get("/positions/{position_id}/design-rollup")
def design_rollup(position_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """A design position across every item built from its product."""
    return _run(m.design_rollup, position_id)
