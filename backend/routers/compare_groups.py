"""Compare groups within a dataset (#175): POST /api/datasets/{id}/compare-groups.

Kaplan-Meier curves, log-rank, RMST and Gray's test, with a plain Weibull per
group: nothing is simulated, so it is open to every plan, like the two-model
comparison under Strategy.
"""

from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from backend.db import get_session
from backend.schema import Dataset
from backend.services import access as access_service
from backend.services import compare_groups as compare_service
from backend.services import dataset_reading
from backend.services import datasets as datasets_service
from backend.services.access import AccessCtx, get_access
from backend.errors import client_message

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


@router.post("/datasets/{dataset_id}/compare-groups")
def compare_groups_endpoint(
    dataset_id: str,
    time_column: str = Body(...),
    group_column: str = Body(...),
    censor_column: Optional[str] = Body(default=None),
    count_column: Optional[str] = Body(default=None),
    cause_column: Optional[str] = Body(default=None),
    entry_column: Optional[str] = Body(default=None),
    c_invert: bool = Body(default=False),
    c_map: Optional[dict] = Body(default=None),
    all_failed: bool = Body(default=False),
    groups: Optional[list] = Body(default=None),
    reference: Optional[str] = Body(default=None),
    tau: Optional[float] = Body(default=None),
    unit: Optional[str] = Body(default=None),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Split the dataset by ``group_column`` and compare the groups' life. The count and entry-age columns are the
    ones the dataset is read with unless named here ("" for none)."""
    dataset, _ = access_service.fetch_readable(session, "datasets", Dataset, dataset_id, ctx)
    if dataset is None or dataset.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
    try:
        df = datasets_service.load_dataframe(dataset)
        # No status column chosen: one the data has is read, never "all failed" by default.
        censor_column, hint, flip = compare_service.auto_status(
            df, time_column=time_column, group_column=group_column, censor_column=censor_column or None,
            cause_column=cause_column or None, all_failed=all_failed)
        reading, _ = dataset_reading.for_dataset_db(session, dataset, ctx.read_owners, ctx.hidden)
        aside = compare_service.entry_set_aside(reading, df, time_column=time_column, group_column=group_column) \
            if entry_column == "" else None
        count_column, entry_column = compare_service.read_as_the_data_is(
            reading, time_column=time_column, group_column=group_column, count_column=count_column,
            entry_column=entry_column)
        data = compare_service.prepare(
            df, time_column=time_column, group_column=group_column, censor_column=censor_column,
            count_column=count_column, cause_column=cause_column or None, entry_column=entry_column,
            c_invert=c_invert or flip,
            c_map=c_map or None)
        data["status_hint"] = hint
        if aside:
            data["read_as"]["entry_set_aside"] = aside
        result = compare_service.compare_groups(
            data, groups=groups, reference=reference or None, tau=tau, unit=unit, group_column=group_column)
    except ValueError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Group comparison failed")
        return JSONResponse(status_code=500, content={"detail": "Comparison failed. The error has been logged."})
    return JSONResponse(content=result)


@router.post("/datasets/{dataset_id}/by-group")
def datasets_by_group(
    dataset_id: str,
    column: str = Body(..., embed=True),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Save a dataset for each value of ``column`` ("<name> – <value>"), each read as this one is, so a
    group can have a model of its own. The answer and the plan's room are an upload's split by a column."""
    from backend.routers.models.dataset_create import _split_upload

    dataset, _ = access_service.fetch_readable(session, "datasets", Dataset, dataset_id, ctx)
    if dataset is None or dataset.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
    return _split_upload(session, ctx, bytes(dataset.data), column, dataset.name, dataset.reading or None)
