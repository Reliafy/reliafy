"""The datasets and models router, and what its route modules share: the one ``router``, the
logger, and how a saved dataset or model is written out for a list or a page.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from backend.services import datasets as datasets_service
from backend.services import dataset_reading
from backend.services import models as models_service
from backend.services import recurrent as recurrent_service
from backend.services import samples as samples_service
from backend.services import access as access_service
from backend.services.access import AccessCtx
from backend.schema import Dataset
from backend.library.entries import library_open

# The name the one file had, so log lines read as before. A module that logs gets the same
# object with the same getLogger call.
logger = logging.getLogger("backend.routers.models")
router = APIRouter(prefix="/api")


def _model_summary(model, ctx: AccessCtx) -> dict:
    results = model.results or {}
    return {
        "id": model.id,
        "name": model.name,
        "kind": model.kind,
        "distribution": results.get("distribution", model.distribution_id),
        "n": results.get("n"),
        # How it was made, so the list can say what n means: a Bayesian update's n is the data
        # the prior was moved by; a model made from parameters has no data at all.
        "method": results.get("method"),
        **({"params_only": True} if results.get("params_only") or (model.spec or {}).get("params_only") else {}),
        "unit": results.get("unit", (model.spec or {}).get("unit", "")),
        "surpyval_version": model.surpyval_version,
        "created_at": model.created_at.isoformat(),
        "dataset_id": model.dataset_id,
        "is_sample": samples_service.is_sample(model.owner_id),
        **({"from_library": model.from_library} if model.from_library else {}),
        "read_only": not access_service.can_write(ctx, model.owner_id),
        "updated_by": (model.updated_by or {}).get("name"),
        # Randomness verdict (weibull beta CI / exponential), used when picking
        # RCM evidence for run-to-failure decisions.
        "randomness": results.get("randomness"),
        # A fit whose likelihood has no finite maximum (#230): its numbers
        # aren't estimates, so the list says so too.
        **({"no_finite_maximum": True} if results.get("no_finite_maximum") else {}),
    }


def _model_detail(model, ctx: AccessCtx) -> dict:
    return {
        **_model_summary(model, ctx),
        "updated_at": model.updated_at.isoformat(),
        "spec": model.spec,
        "results": models_service.public_results(model),
        "saved": True,
    }


def _measurements_summary(dataset) -> dict | None:
    """The measurements part as the list shows it, or None without one."""
    part = dataset.measurements
    if part is None:
        return None
    return {"n_rows": part.n_rows, "columns": part.columns, "n_columns": len(part.columns or []),
            "checksum": part.checksum}


def _measurements_detail(dataset) -> dict | None:
    """The measurements part as its tab shows it: columns, a preview and the
    column facts the fit forms use (as the dataset's own table has them)."""
    summary = _measurements_summary(dataset)
    if summary is None:
        return None
    try:
        preview = datasets_service.preview_measurements(dataset, distinct=True) or {}
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("Failed to build measurements preview: %s", exc)
        preview = {"columns": [c["name"] for c in summary["columns"]], "preview": []}
    return {
        **summary,
        "preview": preview.get("preview", []),
        "preview_columns": preview.get("columns", []),
        "n_unique": preview.get("n_unique"),
        "dtypes": preview.get("dtypes"),
        "blanks": preview.get("blanks"),
        "values": preview.get("values"),
        "whole": preview.get("whole"),
        "years": preview.get("years"),
    }


def _dataset_summary(dataset, ctx: AccessCtx, n_models: int = 0, last_mapping: dict | None = None) -> dict:
    # ``last_mapping``: the newest model's reading of the columns, so the count
    # ("900 units · 900 failed") is the one the fit wizard shows.
    return {
        "id": dataset.id,
        "name": dataset.name,
        "n_rows": dataset.n_rows,
        "columns": dataset.columns,
        "n_columns": len(dataset.columns or []),
        "n_models": n_models,
        "checksum": dataset.checksum,
        **datasets_service.dataset_tags(dataset, last_mapping),
        "measurements": _measurements_summary(dataset),
        "created_at": dataset.created_at.isoformat(),
        "is_sample": samples_service.is_sample(dataset.owner_id),
        **({"from_library": dataset.from_library} if dataset.from_library else {}),
        "read_only": not access_service.can_write(ctx, dataset.owner_id),
    }


def _last_mapping(models: list, columns: list, owner_id: str | None = None) -> dict | None:
    """How the newest model fitted from a dataset read its columns, so a new
    fit from the dataset starts there (dataset_reading.last_model_mapping)."""
    return dataset_reading.last_model_mapping(models, columns, owner_id)


def _dataset_detail(dataset, session, ctx: AccessCtx) -> dict:
    # A public link shows the dataset, not the grantor's models fitted to it:
    # a direct share of the dataset doesn't show those either.
    public = access_service.is_public_link(ctx)
    models = [] if public else datasets_service.models_for_dataset(session, dataset.id, ctx.read_owners, ctx.hidden)
    last = _last_mapping(models, dataset.columns, dataset.owner_id)
    summary = _dataset_summary(dataset, ctx, n_models=len(models), last_mapping=last)
    try:
        preview = datasets_service.preview_rows(dataset, distinct=True)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("Failed to build dataset preview: %s", exc)
        preview = {"columns": [c["name"] for c in (dataset.columns or [])], "preview": [], "n_rows": dataset.n_rows}
    try:
        profile = datasets_service.profile(dataset)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("Failed to profile dataset: %s", exc)
        profile = {"distinct": {}, "repeated_units": None}
    # ALT, recurrent and degradation models fitted to it (non-repairable models are
    # "models", with their distribution).
    others = [
        {"kind": d["kind"], "collection": d["collection"], "id": d["id"], "name": d["name"],
         "is_sample": samples_service.is_sample(d["owner_id"])}
        for d in ([] if public else datasets_service.dependents_for_dataset(
            session, dataset.id, ctx.read_owners, ctx.hidden))
        if d["collection"] != "models"
    ]
    try:
        reading, reading_source = dataset_reading.for_dataset(dataset, last, preview if preview.get("dtypes") else None)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("Failed to read the dataset's reading: %s", exc)
        reading, reading_source = None, "guessed"
    return {
        **summary,
        **library_open(session, dataset.from_library, ctx),
        # How the columns are read for modelling (dataset_reading): kept from
        # upload ("saved"), or derived for an older dataset from its newest
        # model ("last_model") or a guess ("guessed"), never written back.
        "reading": reading,
        "reading_source": reading_source,
        "reading_kept": bool(dataset.reading),
        "reading_summary": dataset_reading.summary(reading or {}),
        "n_models": len(models) + len(others),
        "preview": preview.get("preview", []),
        "preview_columns": preview.get("columns", []),
        "n_unique": preview.get("n_unique"),
        # Column facts for the fit wizard's Data step (see fitting.preview).
        "dtypes": preview.get("dtypes"),
        "blanks": preview.get("blanks"),
        "values": preview.get("values"),
        "whole": preview.get("whole"),
        "years": preview.get("years"),
        "nonpositive": preview.get("nonpositive"),
        "low_rows": preview.get("low_rows"),
        "totals": preview.get("totals"),
        "bad_numbers": preview.get("bad_numbers"),
        # Wholly blank rows, skipped by every fit (n_rows still counts them).
        "blank_rows": preview.get("blank_rows", 0),
        "models": [_model_summary(m, ctx) for m in models],
        # How the newest model read the columns: a new fit from here starts there.
        "last_mapping": last,
        # The same for a repairable fit: the newest repairable model's columns.
        "last_recurrent_mapping": None if public else recurrent_service.last_mapping(
            session, dataset.id, ctx.read_owners, ctx.hidden, dataset.columns),
        "other_models": others,
        "profile": profile,
        # The measurements part (readings at ages), with its own preview and
        # column facts, or null: see docs/datasets.md.
        "measurements": _measurements_detail(dataset),
    }


def _writable_dataset(session, dataset_id: str, ctx: AccessCtx):
    """The dataset, or the error response: not found, or not the caller's to
    change (a sample, a view-only share, a frozen team)."""
    dataset, _ = access_service.fetch_readable(session, "datasets", Dataset, dataset_id, ctx)
    if dataset is None or dataset.id in ctx.hidden:
        return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
    denial = access_service.write_denial(ctx, dataset.owner_id)
    if denial:
        status, payload = denial
        return JSONResponse(status_code=status, content=payload)
    return dataset
