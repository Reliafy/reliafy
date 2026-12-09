"""Maintenance and proof-test intervals chosen together (#172, #228): see
:mod:`backend.services.rbd_intervals`.

Free for everyone, as the exact availability figures are: every candidate
plan is scored by RePyability's exact (or numerical) long-run values. A
proof-test search over more than ``rbd_intervals.INLINE_EVALUATIONS``
candidate plans runs as a compute job (#149) to poll at
``GET /api/rbd-jobs/{job_id}``; the rest answers in the request. With the
diagram's repair crews limited the intervals are chosen as if every repair
started at once (``assume_unlimited_crews``); what the waiting costs comes
from simulating the plan with the crews, which is the (paid) availability
simulation of the diagram with the plan on it.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from backend.db import get_session
from backend.schema import Rbd
from backend.services import access as access_service
from backend.services import rbds as rbds_service
from backend.services.access import AccessCtx, get_access
from backend.services.rbd_requests import intervals_payload
from backend.services.rbd_analysis import AnalysisError
from backend.errors import client_message
from backend.services import rbd_live_models

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


@router.post("/rbds/intervals")
def rbd_intervals_endpoint(
    graph: dict = Body(...),
    rbd_id: str | None = Body(default=None),
    schedule: str | None = Body(default=None),
    blocks: list | None = Body(default=None),
    min_availability: float | None = Body(default=None),
    max_cost_rate: float | None = Body(default=None),
    max_pfd: float | None = Body(default=None),
    target_sil: int | None = Body(default=None),
    allowed: list | dict | None = Body(default=None),
    stagger: bool = Body(default=False),
    assume_unlimited_crews: bool = Body(default=False),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Choose the age-replacement (``schedule`` "replacement") or proof-test
    ("proof_test") intervals of a repairable diagram's blocks together: the
    lowest long-run cost rate, optionally keeping the availability at least
    ``min_availability`` (a safety function: a PFDavg of at most ``max_pfd``,
    or within ``target_sil``), or the highest availability within
    ``max_cost_rate``. Proof tests choose from ``allowed`` (a list for every
    block, or one per block id; default a monthly-to-four-yearly calendar in
    the diagram's unit); ``stagger`` chooses the first tests' times too.
    ``assume_unlimited_crews`` is needed when the diagram's repair crews are
    limited. Nothing is saved."""
    graph = rbd_live_models.refresh(session, graph, ctx.read_owners)  # linked blocks on their model's fit
    owners = ctx.read_owners
    rbd = None
    if rbd_id:
        rbd, _ = access_service.fetch_readable(session, "rbds", Rbd, rbd_id, ctx)
        # The diagram owner's saved models only for the diagram as saved.
        owners = rbds_service.graph_owners(ctx.read_owners, rbd, graph)
    try:
        status, payload = intervals_payload(
            session, ctx, graph, rbd, owners, schedule=schedule, blocks=blocks, min_availability=min_availability,
            max_cost_rate=max_cost_rate, max_pfd=max_pfd, target_sil=target_sil, allowed=allowed,
            stagger=stagger, assume_unlimited_crews=assume_unlimited_crews)
    except AnalysisError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Interval optimisation failed")
        return JSONResponse(status_code=500, content={
            "detail": "Couldn't choose the intervals. The error has been logged."})
    return JSONResponse(status_code=status, content=payload)
