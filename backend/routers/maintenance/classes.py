"""Item classes, with the condition and roll-up reads below a node."""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse, Response

from backend.db import get_session
from backend.maintenance.service import Maintenance
from backend.services.access import AccessCtx, get_access
from backend.routers.maintenance._base import maintenance, maintenance_write, router, _run


# ---- item classes and manufacturers (optional) -------------------------------------------

@router.get("/item-classes")
def item_classes(m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The item class tree with counts, and every class flat by path (for pickers)."""
    return _run(lambda: {**m.item_class_tree(), "classes": m.item_classes()})


@router.get("/item-classes/{class_id}/fleet")
def get_class_fleet(class_id: str, position_id: str | None = None, within: str | None = None,
                    session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
                    m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """An item class's fleet: the positions whose fitted item is of the class or a class inside it,
    each with its risk now where its position has a condition and life model; ``position_id`` for
    one of them with its curves; ``within`` (one asset: a position, or a place) for only the
    members inside it."""
    from backend.maintenance import class_fleet

    return _run(class_fleet.fleet, m, session, ctx.read_owners, ctx.hidden, class_id, position_id,
                within or None)


@router.get("/positions/{position_id}/condition")
def get_position_condition(position_id: str, curves: bool = True, session=Depends(get_session),
                           ctx: AccessCtx = Depends(get_access), m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """One position's risk now, from the item fitted there and the condition and life model linked to
    the position: its row as a class's fleet gives it, with its curves; whatever its item's class.
    curves=false leaves the curves out (the Summary badge needs only the numbers)."""
    from backend.maintenance import class_fleet

    return _run(class_fleet.position, m, session, ctx.read_owners, ctx.hidden, position_id, curves)


@router.get("/condition-below/{node_id}")
def get_condition_below(node_id: str, within: str | None = None, session=Depends(get_session),
                        ctx: AccessCtx = Depends(get_access), m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The Explorer's Condition monitoring tab on a node (a position or a place): every position
    there and below it with condition monitoring, its risk now and its life left, the node's own
    first. within: the asset opened (?root=): only what's inside it."""
    from backend.maintenance import class_fleet

    return _run(class_fleet.below, m, session, ctx.read_owners, ctx.hidden, node_id, within or None)


@router.get("/rollup/{node_id}")
def get_rollup(node_id: str, within: str | None = None, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The Explorer's Summary roll-up: how many positions, fitted items, tasks, failure modes,
    models and failure reports are on a node (``here``) and below it at any depth (``inside``).
    within: the asset opened (?root=)."""
    from backend.maintenance import rollup

    return _run(rollup.rollup, m, node_id, within or None)


@router.post("/item-classes")
def create_item_class(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.create_item_class, body.get("name"), body.get("parent_id"), body.get("code", ""),
                body.get("level", ""), body.get("description", ""), body.get("attributes"))


@router.get("/item-classes/export")
def export_item_classes(format: str = "json", m: Maintenance = Depends(maintenance)) -> Response:
    from backend.maintenance import taxonomy

    if format == "csv":
        return Response(taxonomy.export_csv(m), media_type="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="item-classes.csv"'})
    out = _run(taxonomy.export_json, m)
    out.headers["Content-Disposition"] = 'attachment; filename="item-classes.json"'
    return out


@router.post("/item-classes/import")
def import_item_classes(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A taxonomy as CSV or JSON text ({format: csv | json, text, dry_run, source}) or as
    {classes: [...]}. A dry run (the default) only reports."""
    from backend.maintenance import taxonomy

    def go():
        if body.get("classes") is not None:
            rows = taxonomy.rows_from_json(body["classes"])
        elif body.get("format") == "csv":
            rows = taxonomy.rows_from_csv(str(body.get("text") or ""))
        else:
            rows = taxonomy.rows_from_json(str(body.get("text") or ""))
        return taxonomy.run(m, rows, body.get("dry_run", True) is not False, body.get("source") or "imported")
    return _run(go)


@router.post("/item-classes/starter")
def load_starter_item_classes(body: dict = Body(default={}), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """The Reliafy starter taxonomy, only on request; {dry_run} (default true)."""
    from backend.maintenance import taxonomy

    return _run(taxonomy.load_starter, m, body.get("dry_run", True) is not False)


@router.post("/item-classes/assign")
def assign_item_class(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{target_id: an item or part, item_class_id (null takes it away)}."""
    return _run(m.assign_item_class, body.get("target_id"), body.get("item_class_id"))


@router.get("/item-classes/{class_id}")
def get_item_class(class_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(m.item_class, class_id)


@router.patch("/item-classes/{class_id}")
def update_item_class(class_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """name, code, level, description, attributes; parent_id moves it (null: to the top)."""
    return _run(m.update_item_class, class_id, **{k: body[k] for k in (
        "name", "code", "level", "description", "parent_id", "attributes") if k in body})


@router.post("/item-classes/{class_id}/retire")
def retire_item_class(class_id: str, body: dict = Body(default={}),
                      m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(lambda: (m.retire_item_class(class_id, body.get("reason", "")), {"retired": class_id})[1])
