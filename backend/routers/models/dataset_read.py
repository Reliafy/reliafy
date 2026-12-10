"""One dataset: rename it, set how its columns are read, read it (page, CSV, notation,
lifetimes, rows) and delete it.
"""

from __future__ import annotations

from urllib.parse import quote
from fastapi import Body, Depends, Query
from fastapi.responses import JSONResponse, Response
from backend.db import get_session
from backend.services import datasets as datasets_service
from backend.services import dataset_reading
from backend.services import samples as samples_service
from backend.services import access as access_service
from backend.services.access import AccessCtx, get_access
from backend.schema import Dataset
from backend.errors import client_message
from backend.routers.models._base import _dataset_detail, _writable_dataset, router


@router.patch("/datasets/{dataset_id}")
def rename_dataset(
    dataset_id: str,
    name: str = Body(..., embed=True),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Rename a dataset (the data never changes)."""
    name = (name or "").strip()
    if not name:
        return JSONResponse(status_code=422, content={"detail": "A dataset needs a name."})
    if len(name) > 200:
        return JSONResponse(status_code=422, content={"detail": "That name is too long (200 characters at most)."})
    existing, _ = access_service.fetch_readable(session, "datasets", Dataset, dataset_id, ctx)
    if existing is None or existing.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
    denial = access_service.write_denial(ctx, existing.owner_id)
    if denial:
        status, payload = denial
        return JSONResponse(status_code=status, content=payload)
    dataset = datasets_service.update_details(session, dataset_id, ctx.write_owner, name=name)
    if dataset is None:
        return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
    access_service.stamp_editor(session, "datasets", dataset.id, ctx)
    return JSONResponse(content=_dataset_detail(dataset, session, ctx))


@router.put("/datasets/{dataset_id}/reading")
def set_dataset_reading(
    dataset_id: str,
    reading: dict | None = Body(default=None, embed=True),
    measurements: dict | None = Body(default=None, embed=True),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """Keep a new reading for the dataset (Change on a fit, or confirming a
    guessed one): later fits use it; models already made keep the reading
    they were fitted with. The data never changes. ``measurements`` alone
    changes only the measurements part's reading (a guessed main reading is
    kept as guessed)."""
    dataset = _writable_dataset(session, dataset_id, ctx)
    if isinstance(dataset, JSONResponse):
        return dataset
    if reading is None and measurements is None:
        return JSONResponse(status_code=422, content={"detail": "Give the reading (or the measurements' reading)."})
    try:
        if reading is None:
            if dataset.measurements is None:
                return JSONResponse(status_code=422, content={"detail": "This dataset has no measurements."})
            current, source = dataset_reading.for_dataset_db(session, dataset, ctx.read_owners, ctx.hidden)
            reading = {**current, "measurements": measurements, **({"guessed": True} if source != "saved" else {})}
        else:
            reading = {k: v for k, v in reading.items() if k != "guessed"}
        dataset = datasets_service.set_reading(session, dataset, reading, ctx.write_owner)
    except dataset_reading.ReadingError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    access_service.stamp_editor(session, "datasets", dataset.id, ctx)
    return JSONResponse(content=_dataset_detail(dataset, session, ctx))


@router.get("/datasets/{dataset_id}")
def get_dataset(
    dataset_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    dataset, _ = access_service.fetch_readable(session, "datasets", Dataset, dataset_id, ctx)
    if dataset is None or dataset.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
    return JSONResponse(content=_dataset_detail(dataset, session, ctx))


@router.get("/datasets/{dataset_id}/csv")
def download_dataset_csv(
    dataset_id: str,
    part: str = Query("life", pattern="^(life|measurements)$"),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> Response:
    """The dataset's rows as saved, as a CSV file (the dataset page's Download
    CSV). ``part=measurements`` gives the readings part when the dataset has
    one; otherwise the one table it holds."""
    dataset, _ = access_service.fetch_readable(session, "datasets", Dataset, dataset_id, ctx)
    if dataset is None or dataset.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
    measured = part == "measurements" and dataset.measurements is not None
    body = bytes(dataset.measurements.data if measured else dataset.data)
    name = datasets_service.csv_filename(dataset.name, "measurements" if measured else None)
    ascii_name = name.encode("ascii", "ignore").decode().replace('"', "") or "dataset.csv"
    return Response(content=body, media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}",
        "Cache-Control": "no-store",
    })


@router.get("/datasets/{dataset_id}/notation")
def dataset_notation(
    dataset_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """The dataset page's "Show as text": its life data in SurPyval's notation (``120, 310, 1000+``), read
    as its reading says, for a dataset of up to 200 rows. 422 says why one can't be written so."""
    from backend.services import notation

    dataset, _ = access_service.fetch_readable(session, "datasets", Dataset, dataset_id, ctx)
    if dataset is None or dataset.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
    reading, _source = dataset_reading.for_dataset_db(session, dataset, ctx.read_owners, ctx.hidden)
    try:
        if dataset.n_rows > notation.MAX_TEXT_ROWS:
            raise notation.NotationError(f"This dataset has {dataset.n_rows:,} rows; the text is offered up to "
                                         f"{notation.MAX_TEXT_ROWS}. Download the CSV instead.")
        out = notation.dataset_text(datasets_service.load_dataframe(dataset), reading)
    except notation.NotationError as exc:
        return JSONResponse(status_code=422, content={"detail": str(exc)})
    return JSONResponse(content={**out, "unit": reading.get("unit") or ""})


def _lifetimes(session, ctx: AccessCtx, dataset_id: str, draft: dict | None) -> JSONResponse:
    from backend.services import lifetimes as lifetimes_service

    dataset, _ = access_service.fetch_readable(session, "datasets", Dataset, dataset_id, ctx)
    if dataset is None or dataset.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
    try:
        if draft is None:
            reading, source = dataset_reading.for_dataset_db(session, dataset, ctx.read_owners, ctx.hidden)
        else:
            reading, source = dataset_reading.normalize(draft, dataset.columns, require_x=False), "draft"
        out = lifetimes_service.for_dataset(dataset, reading)
    except dataset_reading.ReadingError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except lifetimes_service.LifetimesError as exc:
        # What a fit would say about these rows: shown in place of the lines.
        return JSONResponse(content={"error": client_message(exc), "lines": [], "source": source,
                                     "fit_refuses": exc.fit})
    return JSONResponse(content={**out, "source": source})


@router.get("/datasets/{dataset_id}/lifetimes")
def dataset_lifetimes(
    dataset_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    """One line per unit (or per system), read with the dataset's reading the
    way a fit reads it: where each came under observation, and how it ended
    (failed, still running, failed before, failed in a window), for the
    dataset page's Lifetimes view. Past 5,000 lines an even sample in time
    order (``sampled``); the counts are of every unit."""
    return _lifetimes(session, ctx, dataset_id, None)


@router.post("/datasets/{dataset_id}/lifetimes")
def dataset_lifetimes_draft(
    dataset_id: str,
    reading: dict = Body(..., embed=True),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """The lifetimes with a draft reading (Change, before it is saved):
    nothing is kept."""
    return _lifetimes(session, ctx, dataset_id, reading)


@router.get("/datasets/{dataset_id}/rows")
def dataset_rows(
    dataset_id: str,
    part: str = Query("life", pattern="^(life|measurements)$"),
    offset: int = Query(0, ge=0),
    limit: int = Query(200, ge=1, le=1000),
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> JSONResponse:
    """A window of the dataset's rows (the dataset page's "Show all rows"):
    ``limit`` rows from ``offset``, with the table's columns and row count."""
    dataset, _ = access_service.fetch_readable(session, "datasets", Dataset, dataset_id, ctx)
    if dataset is None or dataset.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
    return JSONResponse(content=datasets_service.rows_window(dataset, part, offset, limit))


@router.delete("/datasets/{dataset_id}")
def delete_dataset(
    dataset_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access)
) -> JSONResponse:
    dataset, _ = access_service.fetch_readable(session, "datasets", Dataset, dataset_id, ctx)
    if dataset is None or dataset.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Dataset not found."})

    # Every model kind that refits from its dataset (#265: ALT, recurrent and
    # degradation models too, not only life and regression models).
    models = datasets_service.dependents_for_dataset(session, dataset_id, ctx.read_owners, ctx.hidden)
    if models:
        return JSONResponse(
            status_code=409,
            content={
                "detail": f"{datasets_service.dependents_message(models)} Delete those models first.",
                "model_count": len(models),
            },
        )

    if access_service.can_write(ctx, dataset.owner_id):
        if not datasets_service.delete_dataset(session, dataset_id, ctx.write_owner):
            return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
    elif samples_service.is_sample(dataset.owner_id) or access_service.is_shared_with(session, ctx.uid, dataset_id):
        samples_service.hide_sample(session, ctx.uid, dataset_id)
    else:
        status, payload = access_service.write_denial(ctx, dataset.owner_id)
        return JSONResponse(status_code=status, content=payload)
    return JSONResponse(content={"ok": True})
