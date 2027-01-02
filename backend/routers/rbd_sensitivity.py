"""What to improve (#225): a repairable RBD's levers ranked by what a step of
each gains in availability (or cost), from RePyability 0.12's lever
sensitivity. See :mod:`backend.services.rbd_sensitivity`.

Gating follows the availability analysis: the exact and numerical answers
are free for everyone; where RePyability has no exact or numerical route
(limited repair crews for wear-out lives, say) the effects are simulated,
and that is Pro, as the simulation is. The exact long
run of a diagram up to ``INLINE_MAX_BLOCKS`` blocks answers in the request;
the rest (numerical, over a window, simulated, larger) runs as a compute job
(#149) to poll at ``GET /api/rbd-jobs/{job_id}``, within the block limits of
``rbd_sensitivity.block_limit``.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from backend.db import get_session
from backend.schema import Rbd
from backend.services import access as access_service
from backend.services import rbds as rbds_service
from backend.services import usage as usage_service
from backend.services.access import AccessCtx, get_access
from backend.services.rbd_requests import sensitivity_payload
from backend.services.rbd_analysis import AnalysisError
from backend.errors import client_message
from backend.services import rbd_live_models

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


@router.post("/rbds/sensitivity")
def rbd_sensitivity_endpoint(
    graph: dict = Body(...),
    rbd_id: str | None = Body(default=None),
    window: float | None = Body(default=None),
    step: float | None = Body(default=None),
    rank_by: str | None = Body(default=None),
    costs: dict | None = Body(default=None),
    order: str | None = Body(default=None),
    simulate: bool = Body(default=False),
    limits: dict | None = Body(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """What to improve on a repairable diagram (the one in the builder, saved
    or not): each lever — a block's mean life and repair time, its other
    model parameters, its maintenance intervals, durations and coverage, its
    standby group's, one more repair crew — with RePyability's derivative of
    the availability (and cost rate) and the effect of a ``step`` (0.1: 10%)
    in the direction that improves ``rank_by`` ("availability" or "cost").
    ``costs`` ({lever id: cost to make that change}) gives each its benefit
    per unit of cost; ``order`` "benefit" (the default) ranks by benefit
    alone, costs or not, and "benefit_per_cost" puts the costed levers first
    by benefit per unit spent, then the rest by benefit. ``window`` takes the mean over
    ``[0, window)`` from new instead of the long run. ``simulate`` runs the
    simulated route where the diagram needs it (Pro). ``limits``
    ({lever id: {"min", "max"}}, in the values shown: a mean repair time in
    the diagram's unit) stops each lever's step at the user's limit, as the
    lever's own range stops it (#324)."""
    graph = rbd_live_models.refresh(session, graph, ctx.read_owners)  # linked blocks on their model's fit
    owners = ctx.read_owners
    rbd = None
    if rbd_id:
        rbd, _ = access_service.fetch_readable(session, "rbds", Rbd, rbd_id, ctx)
        # The diagram owner's saved models only for the diagram as saved.
        owners = rbds_service.graph_owners(ctx.read_owners, rbd, graph)
    try:
        status, payload = sensitivity_payload(session, ctx, graph, rbd, owners, window=window, step=step,
                                              rank_by=rank_by, costs=costs, order=order, simulate=simulate,
                                              limits=limits)
    except AnalysisError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("What to improve failed")
        return JSONResponse(status_code=500, content={
            "detail": "Couldn't work out what to improve. The error has been logged."})
    if payload.get("basis") == "simulation" and payload.get("status") not in (
            "pro_required", "needs_simulation", "too_large"):
        usage_service.set_feature("rbd_sensitivity_sim")
    return JSONResponse(status_code=status, content=payload)
