"""Retiring the rest of the tree, and restoring anything."""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse

from backend.maintenance.service import Maintenance
from backend.routers.maintenance._base import maintenance_write, tree_maintenance_write, router, _run


# ---- retiring the rest of the tree, and restoring anything -------------------------------
# The same service methods the agent's tools call, so the app can offer them.

@router.post("/positions/{position_id}/restore")
def restore_position(position_id: str, body: dict = Body(default={}),
                     m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    # cascade: undo its latest delete, with everything that took.
    return _run(m.restore_position, position_id, bool((body or {}).get("cascade")))


@router.post("/locations/{location_id}/retire")
def retire_location(location_id: str, body: dict = Body(default={}),
                    m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    return _run(m.retire_location, location_id, body.get("reason", ""), bool(body.get("cascade")),
                bool(body.get("dry_run")))


@router.post("/locations/{location_id}/restore")
def restore_location(location_id: str, body: dict = Body(default={}),
                     m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    return _run(m.restore_location, location_id, bool((body or {}).get("cascade")))


@router.post("/items/{item_id}/retire")
def retire_item(item_id: str, body: dict = Body(default={}), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    return _run(m.retire_item, item_id, body.get("reason", ""))


@router.post("/items/{item_id}/delete")
def delete_item(item_id: str, body: dict = Body(default={}), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Delete an item (it's retired: its history stays, restore brings it back); a built
    item at the top of its tree takes the tree with it. dry_run (the default) only says
    what would go, or why it can't."""
    body = body or {}
    return _run(m.delete_item, item_id, body.get("dry_run", True) is not False, body.get("reason", ""))


@router.post("/items/{item_id}/undelete")
def undelete_item(item_id: str, m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Undo an item's delete: the item back, with the tree that went with it."""
    return _run(m.restore_deleted_item, item_id)


@router.post("/items/{item_id}/restore")
def restore_item(item_id: str, m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    return _run(m.restore_item, item_id)


@router.post("/tasks/{task_id}/restore")
def restore_task(task_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.restore_task, task_id)


@router.post("/failure-modes/{mode_id}/restore")
def restore_failure_mode(mode_id: str, m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    return _run(m.restore_failure_mode, mode_id)


@router.post("/parts/{part_id}/retire")
def retire_part(part_id: str, body: dict = Body(default={}), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.retire_part, part_id, body.get("reason", ""))


@router.post("/parts/{part_id}/restore")
def restore_part(part_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.restore_part, part_id)


@router.post("/parts/{part_id}/unlink")
def unlink_parts(part_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{other_part_id, relation?: superseded_by | interchangeable}: take a wrong link off."""
    return _run(m.unlink_parts, part_id, body.get("other_part_id"), body.get("relation") or "interchangeable")


@router.post("/points/{point_id}/retire")
def retire_point(point_id: str, body: dict = Body(default={}), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.retire_point, point_id, body.get("reason", ""))


@router.post("/points/{point_id}/restore")
def restore_point(point_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.restore_point, point_id)


@router.post("/item-classes/{class_id}/restore")
def restore_item_class(class_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.restore_item_class, class_id)


@router.post("/conditions/{condition_id}/restore")
def restore_condition(condition_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.restore_condition, condition_id)


@router.post("/manufacturers/{manufacturer_id}/retire")
def retire_manufacturer(manufacturer_id: str, body: dict = Body(default={}),
                        m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.retire_manufacturer, manufacturer_id, body.get("reason", ""))


@router.post("/manufacturers/{manufacturer_id}/restore")
def restore_manufacturer(manufacturer_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.restore_manufacturer, manufacturer_id)


@router.patch("/interfaces/{interface_id}")
def update_interface(interface_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{kind?, medium?, name?, rating?, realised_by?: a position id, or null to take it off}."""
    return _run(m.update_interface, interface_id, body.get("kind"), body.get("medium"), body.get("name"),
                body.get("rating"), body["realised_by"] if "realised_by" in body else ...)


@router.post("/interfaces/{interface_id}/restore")
def reconnect(interface_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.reconnect, interface_id)


@router.post("/groups/{group_id}/restore")
def restore_group(group_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.restore_group, group_id)


@router.patch("/documents/{document_id}")
def update_document(document_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.update_document, document_id, body.get("title"), body.get("kind"))


@router.post("/documents/{document_id}/restore")
def restore_document(document_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.restore_document, document_id)


@router.patch("/photos/{photo_id}")
def update_photo(photo_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.update_photo, photo_id, body.get("caption"))
