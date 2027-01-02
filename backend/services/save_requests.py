"""What a request that saves something new goes through first — one place.

Two steps the routes that save share:

* :func:`creation_denied` — may this workspace create one more of a kind? A
  frozen team or a view-only member can't write, and a personal workspace at
  its plan's cap gets the 402 that offers the upgrade.
* :func:`resolve_dataset` — the dataset a save names (``dataset_id``) or
  uploads (``file``).

And one they share for reading the form: :func:`status_meanings`, what a
status column's values mean.

Routes import them under the names they already used (``_creation_denied``,
``_resolve_dataset``).
"""

from __future__ import annotations

import json

from fastapi.responses import JSONResponse

from backend.fitting import FitError
from backend.http_limits import read_upload
from backend.services import access as access_service
from backend.services import billing as billing_service
from backend.services import datasets as datasets_service
from backend.services.access import AccessCtx


def creation_denied(session, ctx: AccessCtx, kind: str) -> JSONResponse | None:
    """Frozen-team or plan-cap rejection for a create, or None."""
    denied = access_service.workspace_write_denial(ctx)
    if denied is not None:
        status, payload = denied
        return JSONResponse(status_code=status, content=payload)
    if (
        ctx.is_personal
        and not billing_service.is_admin_user(ctx.user)
        and billing_service.would_exceed_cap(session, ctx.uid, kind)
    ):
        return JSONResponse(status_code=402, content={"detail": billing_service.cap_message(session, ctx.uid, kind), "code": "cap", "upgrade": True})
    return None


def status_meanings(c_map, c_invert) -> dict:
    """The form's ``c_map`` (a JSON object: each status word's code, 0 failed, 1 still running) and ``c_invert``
    (1 = failed) as a fit keeps them: ``{"c_map": {...}}``, ``{"c_invert": True}`` or ``{}``."""
    if c_map:
        try:
            meant = json.loads(c_map)
        except ValueError:
            meant = None
        if not isinstance(meant, dict):
            raise FitError('c_map must be an object such as {"failed": 0, "running": 1}.')
        if any(v not in (0, 1, -1, 2) or isinstance(v, bool) for v in meant.values()):
            raise FitError("c_map gives each status value 0 (failed) or 1 (still running).")
        return {"c_map": {str(k): int(v) for k, v in meant.items()}} if meant else {}
    return {"c_invert": True} if str(c_invert or "").strip().lower() in ("1", "true", "yes", "on") else {}


def resolve_dataset(session, ctx: AccessCtx, dataset_id, file):
    """The dataset a save request names, or the one made from its upload.
    Raises FitError when it names one that isn't there, or gives neither."""
    if dataset_id:
        dataset = datasets_service.get_dataset(session, dataset_id, owner_id=ctx.write_owner)
        if dataset is None:
            raise FitError("Dataset not found.")
        return dataset
    if file is not None:
        return datasets_service.create_dataset(
            session, file.filename or "dataset.csv", read_upload(file), ctx.write_owner
        )
    raise FitError("Provide a CSV file or a dataset_id.")
