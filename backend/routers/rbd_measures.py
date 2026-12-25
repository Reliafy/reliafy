"""What to improve, the other measures (#225, #325): importance over time,
shares of a change, joint importance, what's moving availability now, and
whose parameter uncertainty widens the answer. See
:mod:`backend.services.rbd_measures`.

Gating follows the rest of What to improve: the exact and numerical measures
are free for everyone, answered in the request. The heavy uncertainty runs —
the Sobol indices, and the availability over time over draws of the fitted
models — are Pro, as the simulation is, and run as a
compute job (#149) to poll at ``GET /api/rbd-jobs/{job_id}``.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from backend.db import get_session
from backend.schema import Rbd
from backend.services import access as access_service
from backend.services import rbd_measures
from backend.services import rbds as rbds_service
from backend.services import usage as usage_service
from backend.services.access import AccessCtx, get_access
from backend.services.rbd_requests import measures_payload
from backend.services.rbd_analysis import AnalysisError
from backend.errors import client_message
from backend.services import rbd_live_models

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


@router.post("/rbds/measures")
def rbd_measures_endpoint(
    graph: dict = Body(...),
    rbd_id: str | None = Body(default=None),
    measure: str = Body(...),
    window: float | None = Body(default=None),
    group_by: str | None = Body(default=None),
    method: str | None = Body(default=None),
    times: list | None = Body(default=None),
    level: float | None = Body(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """One of What to improve's other measures on a repairable diagram (the
    one in the builder, saved or not). ``measure``: ``over_time`` (each
    block's importance from new over ``window``, or the analysis horizon),
    ``shares`` (the shares of the gain from improving every lever by the same
    fraction, ``group_by`` "block" or "kind"; over ``window`` when given),
    ``joint`` (each pair's joint importance), ``rate`` (each block's part in
    how fast the availability changes over time, and its share of the
    system's failures) or ``uncertainty`` (the long-run availability's
    interval at ``level`` over draws of the fitted models and each input's
    share of its variance, ``method`` "delta" or "sobol"; with ``times``
    the availability at those times and the mean over ``[0, t]``, with
    intervals). Sobol and ``times`` are Pro, as a compute job."""
    graph = rbd_live_models.refresh(session, graph, ctx.read_owners)  # linked blocks on their model's fit
    owners = ctx.read_owners
    rbd = None
    if rbd_id:
        rbd, _ = access_service.fetch_readable(session, "rbds", Rbd, rbd_id, ctx)
        # The diagram owner's saved models only for the diagram as saved.
        owners = rbds_service.graph_owners(ctx.read_owners, rbd, graph)
    try:
        status, payload = measures_payload(session, ctx, graph, rbd, owners, measure=measure, window=window,
                                           group_by=group_by, method=method, times=times, level=level)
    except AnalysisError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("What to improve (%s) failed", measure)
        return JSONResponse(status_code=500, content={
            "detail": "Couldn't work out this measure. The error has been logged."})
    if status in (200, 202) and payload.get("status") not in ("pro_required",) and rbd_measures.heavy(
            {"measure": measure, "method": method, "times": times}):
        usage_service.set_feature("rbd_measures_heavy")
    return JSONResponse(status_code=status, content=payload)
