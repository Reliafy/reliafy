"""Availability with repairs for any block diagram: the REST route and the payload the MCP tool
shares (see :mod:`backend.services.rbd_repair_availability`).

This side reads what the database and the asset tree hold for each block's repair time: the
outages recorded against the diagram (its outage history) and the maintainability prediction of
the position a block stands for (a diagram built from the tree, or a mission's diagram on a
position); and, for the achieved figure, the planned work on those positions' tasks. RePyability
does the maths. Exact and free for everyone, as the repairable Calculator's exact figures are.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from backend.db import get_session
from backend.errors import client_message
from backend.schema import Rbd
from backend.services import access as access_service
from backend.services import rbd_repair_availability as rra
from backend.services import rbds as rbds_service
from backend.services.access import AccessCtx, get_access
from backend.services.rbd_requests import repair_availability_payload
from backend.services.rbd_analysis import AnalysisError
from backend.services import rbd_live_models

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


@router.post("/rbds/repair-availability")
def repair_availability(
    graph: dict = Body(...),
    rbd_id: str | None = Body(default=None),
    repairs: dict | None = Body(default=None),
    period: float | None = Body(default=None),
    planned: bool = Body(default=True),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """The availability of a block diagram (non-repairable included) with every block repaired
    after it fails: in the long run and over ``period`` (the diagram's unit; default a mission's
    length, else a year), with which blocks drive the downtime. Each block's mean time to repair
    comes from ``repairs`` ({block id: time}, in hours where the diagram's clock is a time), its
    own repair model, the diagram's outage history, or its position's maintainability prediction,
    and the answer says which; a block with none is listed and nothing is assumed. ``planned``
    (default true) adds the achieved figure with the planned work of the positions' tasks."""
    graph = rbd_live_models.refresh(session, graph, ctx.read_owners)  # linked blocks on their model's fit
    owners = ctx.read_owners
    rbd = None
    if rbd_id:
        rbd, _ = access_service.fetch_readable(session, "rbds", Rbd, rbd_id, ctx)
        owners = rbds_service.graph_owners(ctx.read_owners, rbd, graph)
    try:
        payload = repair_availability_payload(session, ctx, graph, rbd, owners, repairs=repairs, period=period,
                                       planned=planned)
    except (AnalysisError, rra.RepairTimeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Availability with repairs failed")
        return JSONResponse(status_code=500, content={
            "detail": "Couldn't work out the availability. The error has been logged."})
    return JSONResponse(content=payload)
