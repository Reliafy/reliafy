"""What a request that saves something new goes through first — one place.

Two steps the routes share:

* :func:`creation_denied` — may this workspace create one more of a kind? A
  frozen team or a view-only member can't write, and a personal workspace at
  its plan's cap gets the 402 that offers the upgrade.
* :func:`resolve_dataset` — the dataset a save names (``dataset_id``) or
  uploads (``file``).

Routes import them under the names they already used (``_creation_denied``,
``_resolve_dataset``).
"""

from __future__ import annotations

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
