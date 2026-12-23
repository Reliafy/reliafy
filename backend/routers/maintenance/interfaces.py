"""Settings, interfaces between positions, and redundancy groups."""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse

from backend.db import get_session
from backend.maintenance.access import access_of
from backend.maintenance.service import Maintenance
from backend.services.access import AccessCtx, get_access
from backend.routers.maintenance._base import WriteDenied, maintenance, maintenance_write, router, _run


@router.get("/settings")
def get_settings(session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
                 m: Maintenance = Depends(maintenance)) -> dict:
    """digest: whether this person's daily email is on; digest_available: whether it could reach them
    for this workspace at all (not a team's, nor where email isn't set up). work_orders: whether the
    workspace uses work orders; work_orders_available: whether the deployment has them;
    can_set_work_orders: whether this person may turn them on or off; open_work_orders: how many are
    open now, shown or hidden."""
    from backend.maintenance.daily import digest_for

    doc = session.users.find_one({"_id": ctx.uid}) or {}
    chosen = m.workspace_settings()
    return {"digest": not doc.get("maintenance_digest_off"),
            "digest_available": digest_for(ctx.write_owner, {**doc, "uid": ctx.uid}),
            "work_orders": chosen["work_orders"], "work_orders_available": chosen["available"],
            "open_work_orders": chosen["open_work_orders"],
            "can_set_work_orders": chosen["available"] and m.read_only is None and _runs_workspace(session, ctx)}


def _runs_workspace(session, ctx: AccessCtx) -> bool:
    """Whether this person sets the workspace's own choices: anyone in their own, and a team's owner
    in the team's, as with its name and time zone."""
    if ctx.is_personal:
        return True
    return ((session.teams.find_one({"_id": ctx.workspace}) or {}).get("owner_uid")) == ctx.uid


@router.patch("/settings")
def set_settings(body: dict = Body(...), session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
                 m: Maintenance = Depends(maintenance)):
    """{digest?, work_orders?}. digest is this person's own, so a member who may only view sets it;
    work_orders is the workspace's: someone who may change it, and in a team its owner."""
    if "work_orders" in body:
        denied = access_of(ctx).refusal()
        if denied is not None:
            raise WriteDenied(*denied)
        if not _runs_workspace(session, ctx):
            return JSONResponse(status_code=403, content={
                "detail": "Only the team's owner can turn work orders on or off."})
        done = _run(m.set_work_orders, body["work_orders"])
        if done.status_code != 200:
            return done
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
