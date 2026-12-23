"""The maintenance routers and what every route module shares: the dependencies
that give a route its ``Maintenance``, reading upload bodies, and ``_run``. The
stores and the photo and document helpers live in ``backend/maintenance/runtime.py``
(MCP tools, jobs and scripts use them too) and are re-exported here.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from backend.maintenance import documents as documents_mod
from backend.maintenance import photos as photos_mod
from backend.maintenance.runtime import (  # noqa: F401 - re-exported for the route modules
    _make_store, _store_lock, _use_mongo, document_link, document_links, get_document_store, get_photo_store,
    get_store, ingest_document, ingest_photo, link_payload, maintenance_or_none, photo_links, remove_document,
    remove_function, remove_photo, served_document, served_photo,
)
from backend.maintenance.service import (
    Invalid, LimitReached, Maintenance, NeedsChoice, NotFound, WorkManagementOff, work_management_on,
)
from backend.maintenance.core.errors import Changed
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


def maintenance(ctx: AccessCtx = Depends(get_access)) -> Maintenance:
    m = maintenance_or_none(ctx)
    if m is None:
        raise HTTPException(status_code=404, detail="Not found.")
    return m


class WriteDenied(Exception):
    """A write refused for the workspace (frozen team, view-only member):
    answered with the same body as the rest of the app's write refusals."""

    def __init__(self, status: int, payload: dict):
        super().__init__(payload.get("detail", ""))
        self.status, self.payload = status, payload


async def write_denied_handler(request: Request, exc: WriteDenied) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content=exc.payload)


def maintenance_write(ctx: AccessCtx = Depends(get_access)) -> Maintenance:
    """For a route that changes the workspace: as :func:`maintenance`, and
    refused like any other write in a frozen team or to a team member who may
    only view."""
    m = maintenance(ctx)
    denied = access_service.workspace_write_denial(ctx)
    if denied is not None:
        raise WriteDenied(*denied)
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
    m = tree_maintenance(ctx)
    denied = access_service.workspace_write_denial(ctx)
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
    except NeedsChoice as err:
        # Not a refusal: the move goes ahead once the caller says what its tasks count there.
        return JSONResponse(status_code=409, content={"detail": client_message(err), "needs_choice": err.choice})
    except (Changed, LimitReached, WorkManagementOff) as err:
        return JSONResponse(status_code=err.status, content={"detail": client_message(err)})
    except photos_mod.Busy as err:
        return JSONResponse(status_code=503, content={"detail": client_message(err)}, headers={"Retry-After": "30"})
    except (Invalid, photos_mod.BadPhoto) as err:
        return JSONResponse(status_code=422, content={"detail": client_message(err)})


def _work_management_on() -> None:
    """The work-management routes' gate: with work management turned off (WORK_MANAGEMENT),
    each answers 409 saying so; work orders stay in the log, hidden."""
    if not work_management_on():
        raise HTTPException(status_code=409, detail=str(WorkManagementOff()))


WORK_ORDERS = [Depends(_work_management_on)]
