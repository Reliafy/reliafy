"""Settings, interfaces between positions, and redundancy groups."""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse

from backend.db import get_session
from backend.maintenance.service import Maintenance
from backend.services.access import AccessCtx, get_access
from backend.routers.maintenance._base import maintenance, maintenance_write, router, _run


@router.get("/settings")
def get_settings(session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
                 m: Maintenance = Depends(maintenance)) -> dict:
    doc = session.users.find_one({"_id": ctx.uid}) or {}
    return {"digest": not doc.get("maintenance_digest_off")}


@router.patch("/settings")
def set_settings(body: dict = Body(...), session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
                 m: Maintenance = Depends(maintenance)) -> dict:
    if "digest" in body:
        session.users.update_one({"_id": ctx.uid}, {"$set": {"maintenance_digest_off": not bool(body["digest"])}})
    return get_settings(session, ctx, m)


@router.post("/interfaces")
def connect(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.connect, body.get("from_id"), body.get("to_id"), body.get("kind") or "flow",
                body.get("medium", ""), body.get("name", ""), body.get("rating", ""), body.get("realised_by"))


@router.post("/interfaces/{interface_id}/remove")
def disconnect(interface_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(lambda: (m.disconnect(interface_id), {"removed": interface_id})[1])


@router.post("/groups")
def create_group(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.create_group, body.get("name", ""), body.get("member_ids") or [], body.get("k", 1),
                body.get("mode") or "active", body.get("standby") or "cold", body.get("start_probability"),
                body.get("dormancy"))


@router.patch("/groups/{group_id}")
def update_group(group_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Rename a redundancy set, change k, mode or standby, add / remove members, or set how a
    standby one takes over (start_probability, dormancy: '' clears one)."""
    return _run(m.update_group, group_id, body.get("name"), body.get("k"), body.get("mode"), body.get("standby"),
                body.get("add") or [], body.get("remove") or [], body.get("start_probability"),
                body.get("dormancy"))


@router.get("/positions/{position_id}/redundancy")
def redundancy_inside(position_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The Explorer's Redundancy pane: the positions inside one, and the redundancy sets among them."""
    return _run(m.redundancy_inside, position_id)


@router.post("/groups/{group_id}/duty")
def set_duty(group_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.set_duty, group_id, body.get("position_id"))


@router.post("/groups/{group_id}/retire")
def retire_group(group_id: str, body: dict = Body(default={}), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(lambda: (m.retire_group(group_id, body.get("reason", "")), {"retired": group_id})[1])


@router.get("/positions/{position_id}/impact")
def impact(position_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(m.impact, position_id)


@router.post("/positions/{position_id}/rbd")
def generate_rbd(position_id: str, body: dict = Body(default={}), session=Depends(get_session),
                 ctx: AccessCtx = Depends(get_access), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Make the position's RBD from the positions inside it. check true: only the look-alike
    positions to ask about first ({ask}) and the RBD made before ({existing}); arrangements
    [{position_ids, how: parallel | standby | series, k?, standby?}]: the answers, recorded as
    redundancy sets before building. existing open (default) | copy | rebuild: what to do when one
    was made before (open returns it unchanged; rebuild replaces its edits)."""
    from backend.maintenance import rbd_derive

    return _run(rbd_derive.save, m, session, position_id, ctx.read_owners, ctx.hidden, body.get("arrangements"),
                bool(body.get("check")), body.get("existing"))
