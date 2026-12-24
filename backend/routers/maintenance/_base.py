"""The maintenance routers and what every route module shares: the dependencies
that give a route its ``Maintenance``, reading upload bodies, and ``_run``. The
stores and the photo and document helpers live in ``backend/maintenance/runtime.py``
(MCP tools, jobs and scripts use them too) and are re-exported here.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from backend import config
from backend.maintenance import documents as documents_mod
from backend.maintenance import photos as photos_mod
from backend.maintenance.runtime import (  # noqa: F401 - re-exported for the route modules
    _make_store, _store_lock, _use_mongo, document_link, document_links, get_document_store, get_photo_store,
    get_store, ingest_document, ingest_photo, link_payload, maintenance_or_none, photo_links, remove_document,
    remove_function, remove_photo, served_document, served_photo, to_report_in,
)
from backend.maintenance.service import (
    Invalid, LimitReached, Maintenance, NeedsChoice, NotFound, WorkManagementOff, work_management_on,
)
from backend.maintenance.access import access_of
from backend.maintenance.core.errors import Changed, ReadOnly, work_orders_off
from backend.maintenance.core.free_caps import FreeCapReached
from backend.maintenance.approvals.gate import Held
from backend.routers.maintenance._gate import WriteRoute, held_response
from backend.services import access as access_service
from backend.services.access import AccessCtx, get_access
from backend.errors import client_message


# Every route here that changes something goes through the approvals gate (_gate.py).
router = APIRouter(prefix="/api/maintenance", route_class=WriteRoute)
# The phone upload page and its posts: the link's token is the credential.
public_router = APIRouter(route_class=WriteRoute)


async def _read_document_body(request: Request) -> bytes:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > documents_mod.MAX_UPLOAD_BYTES:
        raise documents_mod.too_big()
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > documents_mod.MAX_UPLOAD_BYTES:
            raise documents_mod.too_big()
    return bytes(body)


async def _read_body(request: Request) -> bytes:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > photos_mod.MAX_UPLOAD_BYTES:
        raise photos_mod.BadPhoto("The photo is over 20 MB.")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > photos_mod.MAX_UPLOAD_BYTES:
            raise photos_mod.BadPhoto("The photo is over 20 MB.")
    return bytes(body)


class WriteDenied(Exception):
    """A write refused for the workspace (frozen team, view-only member):
    answered with the same body as the rest of the app's write refusals."""

    def __init__(self, status: int, payload: dict):
        super().__init__(payload.get("detail", ""))
        self.status, self.payload = status, payload


async def write_denied_handler(request: Request, exc: WriteDenied) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content=exc.payload)


def maintenance(ctx: AccessCtx = Depends(get_access)) -> Maintenance:
    m = maintenance_or_none(ctx)
    if m is None:
        raise _closed(ctx)
    return m


def _closed(ctx: AccessCtx) -> Exception:
    """What someone meets who may not open all of Maintenance here: "Not found" while it's only
    for some people; once it comes with Pro (MAINTENANCE_FOR_PRO), that Pro adds it, as every
    other part of Pro answers."""
    a = access_of(ctx)
    denied = a.refusal() if config.MAINTENANCE_FOR_PRO and a.tree else None
    return WriteDenied(*denied) if denied else HTTPException(status_code=404, detail="Not found.")


def maintenance_write(ctx: AccessCtx = Depends(get_access)) -> Maintenance:
    """For a route that changes the workspace: as :func:`maintenance`, and
    refused like any other write in a frozen team or to a team member who may
    only view."""
    m = maintenance(ctx)
    denied = access_service.workspace_write_denial(ctx) or access_of(ctx).refusal()
    if denied is not None:
        raise WriteDenied(*denied)
    return m


def maintenance_keep_reports(ctx: AccessCtx = Depends(get_access)) -> Maintenance:
    """As :func:`maintenance_write`, for a route that keeps or deletes a field report and nothing
    else: the two choices that decide the day its content goes, so they stay with the person whose
    workspace it is after their plan ends."""
    m = maintenance_or_none(ctx, keep_reports=True)
    if m is None:
        raise _closed(ctx)
    denied = access_service.workspace_write_denial(ctx) or access_of(ctx).refusal(keep_reports=True)
    if denied is not None:
        raise WriteDenied(*denied)
    return m


def maintenance_report(ctx: AccessCtx = Depends(get_access)) -> Maintenance:
    """For a route that makes a request, or sends a photo with one: open to everyone who may open the
    workspace, those who may only view it too. Theirs writes that and nothing else (runtime.to_report_in)."""
    m = to_report_in(ctx)
    if m is None:
        raise _closed(ctx)
    denied = access_of(ctx)
    if not denied.report:
        raise WriteDenied(*(access_service.workspace_write_denial(ctx) or denied.refusal()))
    return m


def tree_maintenance(ctx: AccessCtx = Depends(get_access)) -> Maintenance:
    """For a route of the asset tree or its failure reports: as :func:`maintenance`,
    but open to every signed-in account (access.tree_allowed), not only to those
    who may use the rest of Maintenance."""
    m = maintenance_or_none(ctx, tree=True)
    if m is None:
        raise HTTPException(status_code=404, detail="Not found.")
    return m


def tree_maintenance_write(ctx: AccessCtx = Depends(get_access)) -> Maintenance:
    """As :func:`maintenance_write`, for a route of the tree or its failure reports."""
    m = maintenance_or_none(ctx, tree=True, write=True)
    if m is None:
        raise HTTPException(status_code=404, detail="Not found.")
    denied = access_service.workspace_write_denial(ctx) or access_of(ctx).refusal(tree=True)
    if denied is not None:
        raise WriteDenied(*denied)
    return m


def _run(fn, *args, **kwargs) -> JSONResponse:
    try:
        return JSONResponse(content=fn(*args, **kwargs))
    except NotFound:
        return JSONResponse(status_code=404, content={"detail": "Not found."})
    except FreeCapReached as err:
        # As every Free storage limit: 402, so the app offers Pro.
        return JSONResponse(status_code=402, content={"detail": client_message(err), "code": "cap", "upgrade": True})
    except Held as err:
        return held_response(err)
    except ReadOnly as err:
        return JSONResponse(status_code=402, content={"detail": client_message(err), "code": err.code, "upgrade": True})
    except NeedsChoice as err:
        # Not a refusal: the move goes ahead once the caller says what its tasks count there.
        return JSONResponse(status_code=409, content={"detail": client_message(err), "needs_choice": err.choice})
    except (Changed, LimitReached, WorkManagementOff) as err:
        return JSONResponse(status_code=err.status, content={"detail": client_message(err)})
    except photos_mod.Busy as err:
        return JSONResponse(status_code=503, content={"detail": client_message(err)}, headers={"Retry-After": "30"})
    except (Invalid, photos_mod.BadPhoto) as err:
        # A sheet's problems also come as a list, by row and column (imports/problems.py).
        listed = {"problems": err.problems, "count": err.count} if hasattr(err, "problems") else {}
        return JSONResponse(status_code=422, content={"detail": client_message(err), **listed})


def _work_management_on(ctx: AccessCtx = Depends(get_access)) -> None:
    """The work-management routes' gate: with work orders turned off (on the deployment, or in this
    workspace), each answers 409 saying so; work orders stay in the log, hidden. Someone who may
    not open the workspace meets the route's own answer."""
    if not work_management_on():
        raise HTTPException(status_code=409, detail=str(work_orders_off()))
    m = maintenance_or_none(ctx)
    if m is not None and not work_management_on(m):
        raise HTTPException(status_code=409, detail=str(work_orders_off(m)))


WORK_ORDERS = [Depends(_work_management_on)]
