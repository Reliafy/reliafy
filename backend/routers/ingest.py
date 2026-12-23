"""Personal API tokens + the ingestion API.

Token management uses normal session auth. The ``/api/ingest`` endpoints
accept either a personal API token (``Authorization: Bearer rlf_…``) with the
``ingest`` scope or a normal session; a token without that scope gets a 403
(see :mod:`backend.services.tokens` for the scopes).

Bodies are JSON or raw ``text/csv`` (``curl --data-binary @file.csv -H
"Content-Type: text/csv"``), matching how this data leaves a CMMS.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from backend.auth import get_current_user
from backend.db import get_session
from backend.services import billing as billing_service
# The per-user rate limit moved to backend.services.api_rate; the old names still work from here.
from backend.services.api_rate import _RATE_LIMIT, _hits, _rate_check  # noqa: F401
from backend.services import fleet_alerts as fleet_alerts_service
from backend.services import ingest as ingest_service
from backend.services import metrics as metrics_service
from backend.services import tokens as tokens_service
from backend.services import usage as usage_service
from backend.errors import client_message

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

_PRO_REQUIRED = (
    "The programmatic API is a Pro feature. Upgrade to Pro to create tokens "
    "and push data to Reliafy."
)


def ingest_user(
    authorization: str | None = Header(default=None),
    session=Depends(get_session),
) -> dict:
    """Token-or-session auth for the ingest endpoints, gated to Pro.

    The Pro check runs on every ingest request (not just token creation) so a
    token minted while Pro stops working the moment the plan lapses.
    """
    if authorization and authorization.startswith("Bearer rlf_"):
        user = tokens_service.verify(session, authorization.split(" ", 1)[1].strip())
        if user is None:
            raise HTTPException(status_code=401, detail="Invalid or revoked API token.")
        usage_service.note_user(user, channel="api")
    else:
        user = get_current_user(authorization)
    if not billing_service.api_access_allowed(session, user):
        raise HTTPException(status_code=402, detail=_PRO_REQUIRED)
    return user


def scoped_user(scope: str):
    """A dependency: :func:`ingest_user`, and — for an API token — the token
    must carry ``scope`` (403 otherwise). Sessions have every scope."""

    def dependency(user: dict = Depends(ingest_user)) -> dict:
        if not tokens_service.has_scope(user, scope):
            raise HTTPException(status_code=403, detail=tokens_service.scope_message(scope))
        return user

    return dependency


ingest_scope = scoped_user("ingest")
read_scope = scoped_user("read")
write_scope = scoped_user("write")


# ---- token management (session auth) ----------------------------------------

@router.post("/tokens")
def create_token(
    name: str = Body(default="", embed=True),
    scopes: list[str] | None = Body(default=None, embed=True),
    session=Depends(get_session),
    user: dict = Depends(get_current_user),
) -> JSONResponse:
    if not billing_service.api_access_allowed(session, user):
        return JSONResponse(status_code=402, content={"detail": _PRO_REQUIRED, "code": "pro_required"})
    try:
        return JSONResponse(content=tokens_service.create_token(session, user["uid"], name, scopes))
    except tokens_service.TokenError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": client_message(exc)})


@router.get("/tokens")
def list_tokens(session=Depends(get_session), user: dict = Depends(get_current_user)) -> dict:
    return {
        "tokens": tokens_service.list_tokens(session, user["uid"]),
        "allowed": billing_service.api_access_allowed(session, user),
    }


@router.delete("/tokens/{token_id}")
def revoke_token(
    token_id: str, session=Depends(get_session), user: dict = Depends(get_current_user)
) -> JSONResponse:
    if not tokens_service.revoke_token(session, user["uid"], token_id):
        return JSONResponse(status_code=404, content={"detail": "Token not found."})
    return JSONResponse(content={"ok": True})


# ---- ingestion (token or session auth) ---------------------------------------

async def _handle(request: Request, user: dict, op, *args) -> JSONResponse:
    _rate_check(user["uid"])
    body = await request.body()
    try:
        # Off the event loop: ops are sync (DB, refits, alert emails over SMTP).
        result = await run_in_threadpool(op, request.headers.get("content-type", ""), body, *args)
    except ingest_service.IngestError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": client_message(exc)})
    return result if isinstance(result, JSONResponse) else JSONResponse(content=result)


def _evaluate_alerts(session, fleet_id: str, forecast: dict) -> int:
    """Run the fleet's alert rules against the just-recomputed forecast.

    Best-effort: the usage is already saved, so any failure here is logged
    and reported as 0 fired — it never turns a good ingest into an error.
    """
    if forecast.get("status") != "ok" or forecast.get("expected") is None:
        return 0
    try:
        return fleet_alerts_service.evaluate_fleet_alerts(
            session, fleet_id, float(forecast["expected"]),
            reason="a usage update received via the API", forecast=forecast,
        )
    except Exception:
        logger.exception("fleet alert evaluation failed fleet=%s", fleet_id)
        return 0


@router.post("/ingest/fleets/{fleet_id}/usage")
async def ingest_fleet_usage(
    fleet_id: str,
    request: Request,
    session=Depends(get_session),
    user: dict = Depends(ingest_scope),
) -> JSONResponse:
    """Update forecast-fleet items' current use (and optional rate)."""

    def op(content_type, body):
        rows = ingest_service.rows_from_request(content_type, body, ("items", "usage", "rows"))
        result, forecast = ingest_service.apply_fleet_usage(session, fleet_id, user["uid"], rows)
        metrics_service.record_event(session, name="ingest_usage", path=f"/api/ingest/fleets/{fleet_id}")
        # Alerts run on the forecast just recomputed from these readings/rates.
        result["alerts_fired"] = _evaluate_alerts(session, fleet_id, forecast)
        return result

    return await _handle(request, user, op)


@router.post("/ingest/tracking/{fleet_id}/measurements")
async def ingest_measurements(
    fleet_id: str,
    request: Request,
    session=Depends(get_session),
    user: dict = Depends(ingest_scope),
) -> JSONResponse:
    """Append degradation readings (item, time, value) to a tracked fleet."""

    def op(content_type, body):
        rows = ingest_service.rows_from_request(content_type, body, ("measurements", "readings", "rows"))
        result = ingest_service.append_measurements(session, fleet_id, user["uid"], rows)
        metrics_service.record_event(session, name="ingest_measurements", path=f"/api/ingest/tracking/{fleet_id}")
        return result

    return await _handle(request, user, op)


@router.post("/ingest/maintenance/readings")
async def ingest_maintenance_readings(
    request: Request,
    session=Depends(get_session),
    user: dict = Depends(ingest_scope),
) -> JSONResponse:
    """Automated readings for Reliafy Maintenance's measurement points: rows of
    {tag, value, time?} (JSON, or CSV with those columns). Each goes to the point
    fed under that tag; a condition reading past an alarm limit opens an inspection."""
    from backend.maintenance.access import allowed
    from backend.maintenance.service import Invalid, LimitReached, Maintenance
    from backend.maintenance.runtime import get_store
    from backend.services import time_zones

    if not allowed(user):
        raise HTTPException(status_code=404, detail="Not found.")

    def op(content_type, body):
        rows = ingest_service.rows_from_request(content_type, body, ("readings", "rows"))
        try:
            m = Maintenance(get_store(), user["uid"], user["uid"],
                            time_zone=time_zones.of_owner(session, user["uid"]))
            return m.ingest(rows)
        except LimitReached as err:
            raise HTTPException(status_code=err.status, detail=client_message(err)) from None
        except Invalid as err:
            raise HTTPException(status_code=422, detail=client_message(err)) from None

    return await _handle(request, user, op)


@router.post("/ingest/maintenance/history")
async def ingest_maintenance_history(
    request: Request,
    profile: str | None = None,
    dry_run: bool | None = None,
    session=Depends(get_session),
    user: dict = Depends(ingest_scope),
) -> JSONResponse:
    """History for Reliafy Maintenance from another system: items fitted and removed, and
    whether they had failed. The history import's fields (JSON rows, or CSV), read through a
    saved mapping when ``profile`` names one. All of it goes in or none, and a row sent before
    adds nothing, so a request can be sent again. See docs/maintenance-feeds.md."""
    from backend.maintenance.access import allowed
    from backend.maintenance.imports import feed
    from backend.maintenance.service import Invalid, LimitReached, Maintenance
    from backend.maintenance.runtime import get_store
    from backend.services import time_zones

    if not allowed(user):
        raise HTTPException(status_code=404, detail="Not found.")

    def op(content_type, body):
        m = Maintenance(get_store(), user["uid"], user["uid"], time_zone=time_zones.of_owner(session, user["uid"]))
        try:
            return feed.take_in(m, content_type, body, profile, dry_run)
        except LimitReached as err:
            raise HTTPException(status_code=err.status, detail=client_message(err)) from None
        except Invalid as err:
            # What's wrong also comes as a list, by row and field (imports/problems.py).
            listed = {k: getattr(err, k) for k in ("problems", "count", "refused") if hasattr(err, k)}
            return JSONResponse(status_code=422, content={"detail": client_message(err), **listed})

    return await _handle(request, user, op)


@router.post("/ingest/maintenance/snapshots")
async def ingest_maintenance_snapshots(
    request: Request,
    session=Depends(get_session),
    user: dict = Depends(ingest_scope),
) -> JSONResponse:
    """Snapshots for Reliafy Maintenance's signal channels (a vibration burst, a device's
    spectrum, a scalar). JSON: one snapshot ``{tag (or channel_id), time, axes, sample_rate,
    ...}`` or ``{snapshots: [...]}``. Each is at most 5 MB; the same channel and time again
    is reported as a duplicate. See docs/signal-snapshots.md."""
    from backend.maintenance import signals
    from backend.maintenance.access import allowed
    from backend.maintenance.service import Invalid, LimitReached, Maintenance
    from backend.maintenance.runtime import get_store
    from backend.services import time_zones

    if not allowed(user):
        raise HTTPException(status_code=404, detail="Not found.")
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > signals.MAX_SNAPSHOT_BYTES * 4:
        raise HTTPException(status_code=413, detail=_snapshot_too_big())

    def op(content_type, body):
        import json as _json

        if len(body) > signals.MAX_SNAPSHOT_BYTES * 4:
            raise ingest_service.IngestError(_snapshot_too_big(), 413)
        try:
            payload = _json.loads(body or b"{}")
        except _json.JSONDecodeError:
            raise ingest_service.IngestError("Body must be JSON.") from None
        items = payload.get("snapshots") if isinstance(payload, dict) and "snapshots" in payload else payload
        items = items if isinstance(items, list) else [items]
        if not items or not all(isinstance(i, dict) for i in items) or len(items) > 20:
            raise ingest_service.IngestError("Send one snapshot object, or {snapshots: [up to 20 objects]}.")
        results = []
        m = Maintenance(get_store(), user["uid"], user["uid"], time_zone=time_zones.of_owner(session, user["uid"]))
        for i, item in enumerate(items):
            if len(_json.dumps(item)) > signals.MAX_SNAPSHOT_BYTES:
                results.append({"index": i, "stored": False, "error": _snapshot_too_big()})
                continue
            try:
                known = ("channel_id", "tag", "axes", "samples", "sample_rate", "unit", "spectrum", "value",
                         "values", "running", "rpm", "note")
                results.append({"index": i, **m.add_signal_snapshot(
                    item.get("time"), **{k: item[k] for k in known if k in item})})
            except LimitReached as err:
                raise HTTPException(status_code=err.status, detail=client_message(err)) from None
            except Invalid as err:
                results.append({"index": i, "stored": False, "error": client_message(err)})
        return {"stored": sum(1 for r in results if r.get("stored")),
                "duplicates": sum(1 for r in results if r.get("duplicate")),
                "errors": sum(1 for r in results if r.get("error")), "results": results}

    return await _handle(request, user, op)


def _snapshot_too_big() -> str:
    return ("A snapshot can be at most 5 MB (about 500,000 numbers). Send long recordings in shorter bursts, "
            "one snapshot each.")


@router.post("/import/models")
async def import_model(
    request: Request,
    session=Depends(get_session),
    user: dict = Depends(ingest_scope),
) -> JSONResponse:
    """Import a model built elsewhere (e.g. a SurPyval notebook).

    JSON body: ``name``, ``distribution`` (SurPyval name or Reliafy id),
    optional ``unit``; then either ``data`` (``{x, c?, n?}`` arrays — refit
    server-side into a full model) or ``params`` (``[{name, value}, …]`` for a
    params-only model), with optional ``options`` (offset/zi/lfp for the data
    path) or ``extras`` (gamma/p/f0 values for the params path).
    """
    from backend.services import models as models_service

    _rate_check(user["uid"])
    import json

    try:
        payload = json.loads(await request.body() or b"{}")
    except json.JSONDecodeError:
        return JSONResponse(status_code=422, content={"detail": "Body must be JSON."})
    name = str(payload.get("name") or "").strip()
    if not name:
        return JSONResponse(status_code=422, content={"detail": "A 'name' is required."})
    if not payload.get("data") and not payload.get("params"):
        return JSONResponse(status_code=422, content={"detail": "Provide 'data' arrays or 'params'."})

    try:
        # A data import refits server-side: off the event loop.
        model = await run_in_threadpool(
            models_service.import_model,
            session, user["uid"], name,
            distribution=payload.get("distribution", ""),
            unit=payload.get("unit"),
            data=payload.get("data"),
            params=payload.get("params"),
            options=payload.get("options"),
            extras=payload.get("extras"),
        )
    except ingest_service.IngestError as exc:  # pragma: no cover - defensive
        return JSONResponse(status_code=exc.status, content={"detail": client_message(exc)})
    except (ValueError, TypeError, KeyError, models_service.ModelNotFound) as exc:
        # fitting.FitError (a ValueError) and friends carry a user-facing message.
        return JSONResponse(status_code=422, content={"detail": client_message(exc, "Invalid model.")})
    except Exception:
        logger.exception("Model import failed")
        return JSONResponse(status_code=500,
                            content={"detail": "The model couldn't be imported. The error has been logged."})

    metrics_service.record_event(session, name="import_model", path="/api/import/models")
    return JSONResponse(content={
        "id": model.id,
        "name": model.name,
        "distribution": (model.results or {}).get("distribution", model.distribution_id),
        "params_only": bool((model.results or {}).get("params_only")),
        "url": f"/models/m/{model.id}",
    })


@router.post("/ingest/datasets/{dataset_id}/lives")
async def ingest_dataset_lives(
    dataset_id: str,
    request: Request,
    refit: bool = True,
    session=Depends(get_session),
    user: dict = Depends(ingest_scope),
) -> JSONResponse:
    """Append rows to a dataset; by default, refit its models in place."""

    def op(content_type, body):
        df = ingest_service.dataframe_from_request(content_type, body)
        result = ingest_service.append_dataset_rows(session, dataset_id, user["uid"], df, refit=refit)
        metrics_service.record_event(session, name="ingest_lives", path=f"/api/ingest/datasets/{dataset_id}")
        return result

    return await _handle(request, user, op)
