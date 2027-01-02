"""Reliafy backend.

A small FastAPI application that fits parametric reliability models with
SurPyval and serves the React single-page app. The frontend is served from the
same process so the whole thing runs on a single port:

    uvicorn backend.main:app --reload

In production, build the frontend first (``npm run build`` in ``frontend/``)
so that ``frontend/dist`` exists and can be served as static files.
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path

from backend import structured_log

# JSON lines with no data in them (LOG_FORMAT=json: the default on a self-hosted
# install and on the live site); otherwise plain text. Set up before the rest is
# imported, so an error while it loads is logged too.
if not structured_log.configure():
    logging.basicConfig(level=logging.INFO)

from fastapi import Body, Depends, FastAPI, File, Form, HTTPException, Query, UploadFile, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from backend.db import get_session, init_db
from backend import fitting as fitting_module
from backend import correlated_lives, life_bounds, more_models, regression_bands, regression_diagnostics, two_clocks
from backend.fitting import (
    DISCRETE,
    DISTRIBUTIONS,
    best_candidates,
    MIXTURE_ID,
    DISCRETE_BEST_ID,
    FIT_METHODS,
    MPP_DIRECTIONS,
    MPP_POSITIONS,
    distribution_capabilities,
    NONPARAMETRIC,
    REGRESSION_MODELS,
    FitError,
    ModelNotFound,
    _entry_for,
    bind_owner,
    confidence_bounds,
    covariate_units_from_form,
    evaluate,
    fit,
    options_from_form,
    preview,
    read_dataframe,
)
from backend.auth import get_current_user
from backend.routers import auth as auth_router
from backend.routers import maintenance as maintenance_router
from backend.routers import maintainability as maintainability_router
from backend.routers import models as models_router
from backend.routers import rbds as rbds_router
from backend.routers import search as search_router
from backend.routers import rbd_jobs as rbd_jobs_router
from backend.routers import rbd_block_check as rbd_block_check_router
from backend.routers import rbd_compare as rbd_compare_router
from backend.routers import rbd_runs as rbd_runs_router
from backend.routers import rbd_fault_tree as rbd_fault_tree_router
from backend.routers import fault_trees as fault_trees_router
from backend.routers import rbd_design as rbd_design_router
from backend.routers import rbd_allocation as rbd_allocation_router
from backend.routers import rbd_capacity as rbd_capacity_router
from backend.routers import rbd_costs as rbd_costs_router
from backend.routers import rbd_sensitivity as rbd_sensitivity_router
from backend.routers import rbd_intervals as rbd_intervals_router
from backend.routers import rbd_block_inputs as rbd_block_inputs_router
from backend.routers import rbd_measures as rbd_measures_router
from backend.routers import rbd_repair_availability as rbd_repair_availability_router
from backend.routers import rbd_missions as rbd_missions_router
from backend.routers import rbd_tvc as rbd_tvc_router
from backend.routers import strategy as strategy_router
from backend.routers import test_planning as test_planning_router
from backend.routers import billing as billing_router
from backend.routers import assistant as assistant_router
from backend.routers import reliability_agent as reliability_agent_router
from backend.routers import degradation as degradation_router
from backend.routers import degradation_induced as degradation_induced_router
from backend.routers import recurrent as recurrent_router
from backend.routers import alt as alt_router
from backend.routers import joint as joint_router
from backend.routers import rcm as rcm_router
from backend.routers import excel as excel_router
from backend.routers import teams as teams_router
from backend.routers import shares as shares_router
from backend.routers import telemetry as telemetry_router
from backend.routers import fleet as fleet_router
from backend.routers import public as public_router
from backend.routers import reports as reports_router
from backend.routers import ingest as ingest_router
from backend.routers import public_api as public_api_router
from backend.routers import api_tools as api_tools_router
from backend.routers import field_reports as field_reports_router
from backend.routers import maintenance_exports as maintenance_exports_router
from backend.routers import maintenance_sync as maintenance_sync_router
from backend.routers import webhooks as webhooks_router
from backend.routers import support as support_router
from backend.routers import email_prefs as email_prefs_router
from backend.routers import editor_prefs as editor_prefs_router
from backend.routers import walkthroughs as walkthroughs_router
from backend.routers import lifecycle as lifecycle_router
from backend.routers import content_jobs as content_jobs_router
from backend.routers import extensions as extensions_router
from backend.routers import feeds as feeds_router
from backend.routers import library as library_router
from backend.routers import libraries as libraries_router
from backend.routers import oauth as oauth_router
from backend.routers import outage_logs as outage_logs_router
from backend.routers import predictions as predictions_router
from backend.routers import uploads as uploads_router
from backend.routers import compare_groups as compare_groups_router
from backend.routers import regression_diagnostics as regression_diagnostics_router
from backend.routers import tvc as tvc_router
from backend.routers import workspace_changes as workspace_changes_router
from backend.routers import home as home_router
from backend.services import content_gate
from backend.services import access as access_service
from backend.services import datasets as datasets_service
from backend.errors import client_message
logger = logging.getLogger(__name__)


from backend.log_redaction import has_secret as _has_secret  # noqa: E402
from backend.log_redaction import redact_secrets  # noqa: E402


class _RedactUploadTokens(logging.Filter):
    """Keep link tokens out of uvicorn's access log: upload links
    (``/api/uploads/<id>?t=…``, see backend/services/uploads.py), share-link
    unlock tokens (``?unlock=…``) and public share paths
    (``/api/public/<token>``, ``/p/<token>``) are each their link's only
    credential. Rewrites the logged path; never drops a line."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            if isinstance(record.args, tuple) and any(isinstance(a, str) and _has_secret(a) for a in record.args):
                record.args = tuple(redact_secrets(a) if isinstance(a, str) else a for a in record.args)
            if isinstance(record.msg, str) and _has_secret(record.msg):
                record.msg = redact_secrets(record.msg)
        except Exception:  # noqa: BLE001 - a log filter must never fail a request
            pass
        return True


logging.getLogger("uvicorn.access").addFilter(_RedactUploadTokens())

from contextlib import asynccontextmanager  # noqa: E402

from backend.mcp_server import mcp_http_app  # noqa: E402


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    """Startup, plus the MCP server's Streamable HTTP session manager, whose
    task group must run for the app's lifetime (see backend/mcp_server.py)."""
    try:
        _startup()
    except Exception:
        # Logged here: the server's own report of it is text, which the logs leave out.
        logger.exception("The app couldn't start")
        raise
    async with mcp_http_app.lifespan():
        yield


app = FastAPI(title="Reliafy", version="0.1.0", lifespan=_lifespan)

# CORS — normally the frontend is same-origin, but SSE streaming (the metered
# assistant) is served straight from Cloud Run to bypass Firebase Hosting's CDN,
# which buffers Server-Sent Events. Those requests are cross-origin (from the
# public site to the run.app host), so allow them explicitly. Auth is a Bearer
# ID token (no cookies), so credentials aren't needed.
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402

from backend import config as _config  # noqa: E402

_CORS_ORIGINS = sorted({
    o for o in (_config.PUBLIC_BASE_URL, "https://reliafy.com", "https://www.reliafy.com") if o
})
app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Workspace-Id"],
    max_age=3600,
)
# While the MCP connector is switched off, refuse the connector-only OAuth
# endpoints before routing (inside the open CORS below, so browser clients can
# read the refusal).
app.add_middleware(oauth_router.McpSwitchMiddleware)
# Open CORS on the OAuth discovery/token/registration endpoints only (outermost,
# so it answers their preflights before the app-wide policy above).
app.add_middleware(oauth_router.OAuthCorsMiddleware)

# Product-usage logging (backend/services/usage.py): records each signed-in
# /api request as a feature event once it has been answered. Never fails or
# delays a request; USAGE_LOGGING=false turns it off.
from backend.services.usage import UsageMiddleware  # noqa: E402

app.add_middleware(UsageMiddleware)

# Outermost: security headers on every response, and request-body caps before
# anything parses a body (backend/security_headers.py, backend/http_limits.py).
from backend.http_limits import BodySizeLimitMiddleware, read_upload  # noqa: E402
from backend.security_headers import SecurityHeadersMiddleware  # noqa: E402

app.add_middleware(BodySizeLimitMiddleware)
app.add_middleware(SecurityHeadersMiddleware)

from backend.build_id import BuildIdMiddleware, current_build_id  # noqa: E402

app.add_middleware(BuildIdMiddleware)
# Outermost of all with JSON logs: a request id and one line per request
# (route template, status, duration; never the path's values or the query).
if structured_log.enabled():
    app.add_middleware(structured_log.RequestLogMiddleware)


def _startup() -> None:
    init_db()
    from backend.db import get_db
    from backend.services.samples import seed_samples
    from backend.services import push as push_service

    if _config.LOCAL_AUTH:
        from backend import local_accounts

        local_accounts.init(get_db())
    from backend.startup_once import once

    # With several worker processes (uvicorn --workers), one seeds the samples
    # and the others wait for it rather than writing the same documents at once.
    with once("seed-samples") as first:
        if first:
            seed_samples(get_db())
    _extensions.run_startup(get_db())
    from backend.maintenance import webhook_runner

    webhook_runner.start()  # nothing unless an endpoint is on
    # Operator crash alerts. A no-op unless Pushover is configured, so
    # self-hosted and dev instances are unaffected.
    push_service.install_error_alerts()


@app.exception_handler(Exception)
async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
    """Last resort: an exception that escaped every route handler.

    Logged with exc_info so it reaches the operator alert handler like any
    other crash, and answered with a generic 500 — the detail goes to the
    logs, not to the user.
    """
    error_id = structured_log.new_error_id()
    logger.error("unhandled error on %s %s", request.method, request.url.path,
                 exc_info=exc, extra={"error_id": error_id})
    return JSONResponse(
        status_code=500,
        content={"detail": f"Something went wrong, reference {error_id}. The error has been logged.",
                 "error_id": error_id},
    )


app.include_router(auth_router.router)
# Local accounts (AUTH_PROVIDER=local): every route 404s otherwise.
from backend.routers import local_auth as local_auth_router  # noqa: E402

app.include_router(local_auth_router.router)
app.include_router(models_router.router)
# The one search for everything (the header's search box, ⌘K).
app.include_router(search_router.router)
app.include_router(rbds_router.router)
# Analysis jobs (#146): polling, and the compute service's callback.
app.include_router(rbd_jobs_router.router)
app.include_router(rbd_compare_router.router)
app.include_router(rbd_block_check_router.router)
app.include_router(rbd_runs_router.router)
app.include_router(rbd_fault_tree_router.router)
app.include_router(fault_trees_router.router)
app.include_router(rbd_design_router.router)
app.include_router(rbd_allocation_router.router)
app.include_router(rbd_capacity_router.router)
app.include_router(rbd_costs_router.router)
app.include_router(rbd_sensitivity_router.router)
app.include_router(rbd_intervals_router.router)
# A block's model entered as its mean, and its mean and median (#299).
app.include_router(rbd_block_inputs_router.router)
app.include_router(rbd_measures_router.router)
app.include_router(rbd_repair_availability_router.router)
app.include_router(rbd_missions_router.router)
app.include_router(rbd_tvc_router.router)
app.include_router(strategy_router.router)
# Maintainability prediction: the calculator, saved predictions, a product's lines.
app.include_router(maintainability_router.router)
app.include_router(test_planning_router.router)
app.include_router(compare_groups_router.router)
app.include_router(regression_diagnostics_router.router)
# Reliability along a covariate schedule (#60).
app.include_router(tvc_router.router)
app.include_router(billing_router.router)
app.include_router(assistant_router.router)
app.include_router(reliability_agent_router.router)
app.include_router(degradation_router.router)
app.include_router(degradation_induced_router.router)
app.include_router(recurrent_router.router)
app.include_router(alt_router.router)
app.include_router(joint_router.router)
app.include_router(rcm_router.router)
app.include_router(maintenance_router.router)
app.include_router(maintenance_router.public_router)
app.include_router(webhooks_router.router)
app.add_exception_handler(webhooks_router.webhooks.WebhookError, webhooks_router.refused_handler)
app.add_exception_handler(maintenance_router.WriteDenied, maintenance_router.write_denied_handler)
app.include_router(excel_router.router)
app.include_router(teams_router.router)
app.include_router(shares_router.router)
app.include_router(telemetry_router.router)
app.include_router(fleet_router.router)
app.include_router(public_router.router)
app.include_router(reports_router.router)
app.include_router(ingest_router.router)
app.include_router(public_api_router.router)
# Operator support replies (fixed /api/v1/support routes, before the generic ones).
app.include_router(support_router.router)
# Field reports (fixed /api/v1/maintenance/captures routes, before the generic ones).
app.include_router(field_reports_router.v1_router)
app.include_router(field_reports_router.router)
# Every MCP tool action over REST (POST /api/v1/{tool}/{action}), its OpenAPI
# spec and the REST-only photo upload. After public_api: its fixed /api/v1
# routes win over the generic {tool}/{action} ones.
# A device that works offline: its queued changes, once each (fixed routes, before the generic ones).
app.include_router(maintenance_sync_router.router)
# The workspace's maintenance data as files (fixed routes, before the generic ones).
app.include_router(maintenance_exports_router.router)
app.include_router(api_tools_router.router)
app.include_router(email_prefs_router.router)
app.include_router(editor_prefs_router.router)
app.include_router(walkthroughs_router.router)
# Lifecycle emails (#272): the daily day-3 trigger (Cloud Scheduler, OIDC).
app.include_router(lifecycle_router.router)
# The content pipeline's scheduled job (#367).
app.include_router(content_jobs_router.router)
app.include_router(outage_logs_router.router)
# What changed in the workspace over a period (#41).
app.include_router(workspace_changes_router.router)
# Everything Home shows, in one request.
app.include_router(home_router.router)
# MCP file uploads: PUT /api/uploads/{id}?t=… (token-authed, see services/uploads.py).
app.include_router(uploads_router.router)
# RSS: served (date-filtered) before the SPA catch-all below.
app.include_router(feeds_router.router)
app.include_router(library_router.router)
# Libraries: shareable collections of dataset and model snapshots (backend/library/entries.py).
app.include_router(libraries_router.router)
# Reliability prediction: a parts count from the library's handbook rates.
app.include_router(predictions_router.router)
# Optional extensions (backend/extensions.py): the pages they add, and their
# own routes. Nothing installed: an empty list, and no other routes.
app.include_router(extensions_router.router)
from backend import extensions as _extensions  # noqa: E402

_extensions.load(app)

# MCP (Model Context Protocol) server for AI assistants — token-authed, and
# registered before the SPA catch-all so GET/POST/DELETE /mcp reach it.
# OAuth 2.1 for the MCP server (Claude connectors): discovery documents, the
# authorization/consent/token endpoints and Settings > Connected apps.
app.include_router(oauth_router.router)
app.router.add_route("/mcp", mcp_http_app, methods=["GET", "POST", "DELETE"], include_in_schema=False)

# ---------------------------------------------------------------------------
# API routes
# ---------------------------------------------------------------------------


@app.get("/api/health")
def health() -> dict:
    from backend import db

    return {
        "status": "ok",
        "storage": "simulator" if db.is_simulated() else "mongodb",
        "build": current_build_id() or None,
    }


@app.get("/api/config")
def app_config() -> dict:
    """Which optional capabilities this deployment has (public, unauthenticated).

    The frontend uses this to hide affordances that can't work here: the AI
    assistant (needs an operator provider key) and billing (needs Stripe /
    BILLING_ENABLED). ``auth`` is false in single-user (self-hosted) mode.
    ``mcp`` is the MCP connector's switch (offered to users only when on).
    """
    from backend import config
    from backend.db import get_db
    from backend.services import assistant as assistant_service
    from backend.services import mcp_switch

    from backend import extensions

    return {
        "auth": not config.AUTH_DISABLED,
        # Which sign-in: "firebase", "local" (accounts in this install) or "none".
        "auth_provider": "none" if config.AUTH_DISABLED else config.AUTH_PROVIDER,
        "local_accounts": bool(config.LOCAL_AUTH),
        # Notices for everyone (a banner), from installed extensions.
        "notices": extensions.notices(),
        "ai": assistant_service.enabled(),
        "billing": bool(config.BILLING_ENABLED or config.STRIPE_API_KEY),
        "reliability_agent": bool(config.RELIABILITY_AGENT_ENABLED),
        "mcp": mcp_switch.enabled(get_db()),
        # Reliafy Maintenance (local only for now).
        "maintenance": bool(config.MAINTENANCE_ENABLED),
        # Work management (work orders, visits, to-do lists): off keeps Reliafy as
        # reliability software (WORK_MANAGEMENT). maintenance_work_orders: the earlier
        # name, the same value, for a page loaded before the rename.
        "work_management": bool(config.WORK_MANAGEMENT),
        "maintenance_work_orders": bool(config.WORK_MANAGEMENT),
        # Placeholder menu entries, on a private test site only.
        "menu_preview": bool(config.MENU_PREVIEW),
        # "What do you do?": the roles picker and the menu and Home it shapes.
        "menu_roles": bool(config.MENU_ROLES),
    }


@app.post("/api/columns")
def columns_endpoint(
    file: UploadFile = File(...),
    no_header: bool | None = Form(default=None),
    user: dict = Depends(get_current_user),
) -> JSONResponse:
    """Return the column names and a sample of rows from an uploaded CSV.

    Used by the frontend to populate the x/c/n/xl/xr/tl/tr column selectors.
    ``header_guess`` is the row that looks like the header: 1, or 0 when the
    first row is all numbers (data), which adds a one-line ``hint``.
    ``no_header`` true previews the file with its first row as data (columns
    ``col 1``, ``col 2``, …); the fit and save endpoints read a file as it
    is, so send them the same columns (#434).
    """
    from backend.fitting import HEADER_PREVIEW_HINT, header_guess, with_generic_header

    contents = read_upload(file)
    try:
        guess = header_guess(contents)
        out = preview(with_generic_header(contents) if no_header else contents, distinct=True)
        out["header_guess"] = guess
        if guess == 0 and no_header is None:
            out["hint"] = HEADER_PREVIEW_HINT
        return JSONResponse(content=out)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})


@app.get("/api/distributions")
def distributions_endpoint() -> dict:
    """List the models available to fit.

    ``covariates`` flags proportional-hazards models, which require covariate
    columns or a formula; the frontend uses it to filter the model list by the
    data that was entered.
    """
    plain = [
        {
            "id": "best",
            "name": "Best fit (auto)",
            "covariates": False,
            "params": [],
            "offsetable": True,
            "zi": True,
            "lfp": True,
            # It fits every candidate, so only methods they all support.
            "methods": sorted(
                set.intersection(*(set(distribution_capabilities(k)["methods"])
                                   for k in best_candidates())),
                key=[m["id"] for m in FIT_METHODS].index,
            ),
        },
        {
            "id": MIXTURE_ID,
            "name": "Mixture model",
            "covariates": False,
            "mixture": True,
            "params": [],
            # Which distribution to mix, offered in the advanced options.
            "mixture_distributions": [
                {"id": k, "name": v["name"]} for k, v in best_candidates().items()
            ],
        },
        *(
            {
                "id": key,
                "name": entry["name"],
                "covariates": False,
                "params": list(getattr(entry["dist"], "parameter_names", [])),
                # Derived from SurPyval, not hand-listed: which fit methods and
                # which model adjustments this distribution actually supports.
                **distribution_capabilities(key),
                **more_models.picker_flags(entry),
            }
            for key, entry in DISTRIBUTIONS.items()
        ),
    ]
    discrete = [
        # Best fit for counts (#927): every discrete model on the same counts, ranked as Best fit ranks.
        {"id": DISCRETE_BEST_ID, "name": "Best fit for counts (auto)", "covariates": False, "discrete": True,
         "params": []},
    ] + [
        {"id": key, "name": entry["name"], "covariates": False,
         "discrete": True, "params": list(getattr(entry["dist"], "parameter_names", [])),
         **more_models.picker_flags(entry)}
        for key, entry in DISCRETE.items()
    ]
    nonparametric = [
        {"id": key, "name": entry["name"], "covariates": False,
         "nonparametric": True, "params": []}
        for key, entry in NONPARAMETRIC.items()
    ]
    regression = [
        {"id": key, "name": entry["name"], "covariates": True, "params": [],
         "effect": entry.get("effect"), **more_models.picker_flags(entry),
         # Covariates that change over time (#60): SurPyval's fit_tvc_from_df.
         "tvc": hasattr(entry["fitter"], "fit_tvc_from_df") and not entry.get("cure")}
        for key, entry in REGRESSION_MODELS.items()
    ]
    # Correlated lives: two or more life columns of one dataset, joined by a copula.
    correlated = [
        {"id": correlated_lives.ID, "name": correlated_lives.NAME, "covariates": False, "correlated": True,
         "more": True, "params": [], "methods": ["MLE"],
         "families": [{"id": correlated_lives.BEST, "name": "Best (lowest AIC)"},
                      *({"id": k, "name": e["name"], "max_lives": e["max_lives"]}
                        for k, e in correlated_lives.FAMILIES.items())],
         "margins": [{"id": k, "name": e["name"]} for k, e in correlated_lives.MARGINS.items()]
                    + [{"id": correlated_lives.BEST, "name": "Best (lowest AIC)"}]},
    ]
    # Two clocks (hours and starts, cycles, landings...): offered only when a second clock is given.
    two_clock = [
        {"id": key, "name": entry["name"], "covariates": False, "two_clock": True,
         "params": [*entry["fitter"].parameter_names], "methods": ["MLE"]}
        for key, entry in two_clocks.MODELS.items()
    ]
    return {"distributions": plain + discrete + nonparametric + more_models.flexible_listing() + regression
            + two_clock + correlated,
            "fit_methods": FIT_METHODS,
            # A probability-plot fit's choices: the plotting position and the regression direction.
            "mpp_positions": MPP_POSITIONS, "mpp_directions": MPP_DIRECTIONS}


def _readable_dataset(session, dataset_id: str, ctx):
    """A saved dataset the caller may read in the active workspace (their own, the team's, a
    sample or one shared with them), else None: the same lookup as the dataset page's."""
    from backend.schema import Dataset

    dataset, _ = access_service.fetch_readable(session, "datasets", Dataset, dataset_id, ctx)
    return None if dataset is None or dataset.id in ctx.hidden else dataset


@app.post("/api/zero-failure")
def zero_failure_endpoint(
    file: UploadFile | None = File(default=None),
    dataset_id: str | None = Form(default=None),
    x: str | None = Form(default=None),
    c: str | None = Form(default=None),
    n: str | None = Form(default=None),
    c_invert: str | None = Form(default=None),
    c_map: str | None = Form(default=None),
    shape: float = Form(default=1.0),
    confidence: float = Form(default=0.9),
    mission: float | None = Form(default=None),
    unit: str | None = Form(default=None),
    session=Depends(get_session),
    user: dict = Depends(get_current_user),
    ctx: access_service.AccessCtx = Depends(access_service.get_access),
) -> JSONResponse:
    """The zero-failure bound (backend.zero_failure) for data in which no unit has failed: each unit's time
    on test from the mapped columns, an assumed Weibull shape (1: exponential), the confidence and the
    mission time. Saves nothing."""
    from backend import zero_failure

    mapping = {k: v for k, v in {"x": x, "c": c, "n": n}.items() if v}
    try:
        if dataset_id:
            dataset = _readable_dataset(session, dataset_id, ctx)
            if dataset is None:
                return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
            df = datasets_service.load_dataframe(dataset)
        elif file is not None:
            df = read_dataframe(read_upload(file))
        else:
            return JSONResponse(status_code=422, content={"detail": "Provide a CSV file or a dataset_id."})
        options = options_from_form(c_invert=c_invert, c_map=c_map) or {}
        if mapping.get("c") and options.get(fitting_module.CENSOR_MAP_KEY):
            df = fitting_module.map_censor_column(df, mapping["c"], options[fitting_module.CENSOR_MAP_KEY])
        elif mapping.get("c") and options.get(fitting_module.CENSOR_INVERT_KEY):
            df = fitting_module.invert_censor_column(df, mapping["c"])
        times, counts = zero_failure.from_fit_inputs(fitting_module.build_fit_inputs(df, mapping))
        return JSONResponse(content=zero_failure.bound(times, counts, shape, confidence, mission, unit or ""))
    except (FitError, ValueError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})


@app.post("/api/data-reading")
def data_reading_endpoint(
    file: UploadFile | None = File(default=None),
    dataset_id: str | None = Form(default=None),
    x: str | None = Form(default=None),
    c: str | None = Form(default=None),
    n: str | None = Form(default=None),
    xl: str | None = Form(default=None),
    xr: str | None = Form(default=None),
    tl: str | None = Form(default=None),
    tr: str | None = Form(default=None),
    c_invert: str | None = Form(default=None),
    c_map: str | None = Form(default=None),
    session=Depends(get_session),
    user: dict = Depends(get_current_user),
    ctx: access_service.AccessCtx = Depends(access_service.get_access),
) -> JSONResponse:
    """How a column mapping reads a file's rows, before any fit: units that
    failed at a known time, between two times (inspection data), at their
    first look, and units still running, counted the way the fit will count
    them. ``notes`` says where the reading rests on a guess."""
    mapping = {k: v for k, v in {"x": x, "c": c, "n": n, "xl": xl, "xr": xr, "tl": tl, "tr": tr}.items() if v}
    try:
        if dataset_id:
            dataset = _readable_dataset(session, dataset_id, ctx)
            if dataset is None:
                return JSONResponse(status_code=404, content={"detail": "Dataset not found."})
            df = datasets_service.load_dataframe(dataset)
        elif file is not None:
            df = read_dataframe(read_upload(file))
        else:
            return JSONResponse(status_code=422, content={"detail": "Provide a CSV file or a dataset_id."})
        options = options_from_form(c_invert=c_invert, c_map=c_map) or {}
        if mapping.get("c") and options.get(fitting_module.CENSOR_MAP_KEY):
            df = fitting_module.map_censor_column(df, mapping["c"], options[fitting_module.CENSOR_MAP_KEY])
        elif mapping.get("c") and options.get(fitting_module.CENSOR_INVERT_KEY):
            df = fitting_module.invert_censor_column(df, mapping["c"])
        reading = fitting_module.data_reading(df, mapping)
        reading["notes"] = fitting_module.reading_notes(df, mapping)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    return JSONResponse(content=reading)


@app.post("/api/fit/{distribution}")
def fit_endpoint(
    distribution: str,
    file: UploadFile | None = File(default=None),
    dataset_id: str | None = Form(default=None),
    x: str | None = Form(default=None),
    c: str | None = Form(default=None),
    n: str | None = Form(default=None),
    xl: str | None = Form(default=None),
    xr: str | None = Form(default=None),
    tl: str | None = Form(default=None),
    tr: str | None = Form(default=None),
    x2: str | None = Form(default=None),
    x2_unit: str | None = Form(default=None),
    # Correlated lives: the other lives, their distributions and the copula, as JSON.
    correlated: str | None = Form(default=None),
    i: str | None = Form(default=None),
    e: str | None = Form(default=None),
    g: str | None = Form(default=None),
    group: str | None = Form(default=None),
    z: list[str] = Form(default=[]),
    formula: str | None = Form(default=None),
    unit: str | None = Form(default=None),
    offset: str | None = Form(default=None),
    zi: str | None = Form(default=None),
    lfp: str | None = Form(default=None),
    fixed: str | None = Form(default=None),
    mixture: str | None = Form(default=None),
    mixture_distribution: str | None = Form(default=None),
    how: str | None = Form(default=None),
    heuristic: str | None = Form(default=None),
    rr: str | None = Form(default=None),
    c_invert: str | None = Form(default=None),
    include_mixtures: str | None = Form(default=None),
    criterion: str | None = Form(default=None),
    frailty_family: str | None = Form(default=None),
    c_map: str | None = Form(default=None),
    u_col: str | None = Form(default=None),
    item_lives: str | None = Form(default=None),
    covariate_units: str | None = Form(default=None),
    cox: str | None = Form(default=None),
    session=Depends(get_session),
    user: dict = Depends(get_current_user),
    ctx: access_service.AccessCtx = Depends(access_service.get_access),
) -> JSONResponse:
    """Fit ``distribution`` from a CSV (uploaded ``file`` or a saved
    ``dataset_id``) and a column mapping.

    Each of ``x/c/n/xl/xr/tl/tr`` is an optional CSV column name. For
    proportional-hazards models, ``z`` lists covariate columns (or ``formula``
    gives a formulaic formula). ``unit`` labels the ``x`` axis. ``c_invert``
    ("1"/"0") says the ``c`` column uses 1 = failed and must be flipped.

    A plain (sync) handler: FastAPI runs it in its threadpool, so a slow fit
    never holds up other requests.
    """
    # ``i`` (#60): an item column, for covariates that change over time.
    # e / g: the failure-mode and group columns of a competing-risks fit (#177).
    # ``group`` (#179): the Group by column of a shared-frailty model.
    mapping = {
        "x": x, "c": c, "n": n, "xl": xl, "xr": xr, "tl": tl, "tr": tr,
        "i": i, "e": e, "g": g, "group": group,
        # Two clocks: the second clock's column (its unit, x2_unit, goes in the options).
        "x2": x2,
    }
    try:
        if dataset_id:
            dataset = _readable_dataset(session, dataset_id, ctx)
            if dataset is None:
                return JSONResponse(
                    status_code=404, content={"detail": "Dataset not found."}
                )
            df = datasets_service.load_dataframe(dataset)
        elif file is not None:
            df = read_dataframe(read_upload(file))
        else:
            return JSONResponse(
                status_code=422,
                content={"detail": "Provide a CSV file or a dataset_id."},
            )
        options = options_from_form(
            offset, zi, lfp, fixed, mixture, mixture_distribution, how, c_invert=c_invert,
            include_mixtures=include_mixtures, c_map=c_map, criterion=criterion,
            frailty_family=frailty_family, u_col=u_col, item_lives=item_lives, x2_unit=x2_unit,
            heuristic=heuristic, rr=rr, correlated=correlated,
        )
        options = regression_diagnostics.with_cox_form(options, cox)  # Cox ties / strata / cluster (#61)
        result = fit(
            distribution, df, mapping, covariates=z, formula=formula, unit=unit,
            options=options, covariate_units=covariate_units_from_form(covariate_units),
        )
    except FitError as exc:
        # The message goes to the user; log it too, or the most informative
        # moment of a session (a fit that refused) leaves only a 422 in the
        # request log. Column names and the covariate list are the only
        # user-supplied content here — no data values.
        logger.warning(
            "Fit refused: distribution=%s covariates=%s mapping=%s — %s",
            distribution, list(z or []), {k: v for k, v in mapping.items() if v}, exc,
        )
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except HTTPException:
        raise
    except Exception as exc:  # defensive: a bug, or a library failing unexpectedly
        from backend.errors import log_internal

        ref = log_internal(exc, "fit")
        return JSONResponse(
            status_code=500,
            content={"detail": f"Failed to fit the model, reference {ref}. The error has been logged.",
                     "error_id": ref},
        )
    # Point the (unsaved) calculator at the in-memory evaluate / confidence
    # endpoints. A parametric regression model has bands at its covariates
    # (#54); Cox PH has none, and says why.
    functions = result.get("functions")
    if functions and functions.get("model_id"):
        # The calculator endpoints only serve this fit back to its own account.
        bind_owner(functions["model_id"], user["uid"])
        functions["evaluate_path"] = f"/api/evaluate/{functions['model_id']}"
        if (result.get("kind") in ("distribution", "discrete", "nonparametric", more_models.FLEXIBLE_KIND)
                or regression_bands.result_has_bands(result)):
            functions["confidence_path"] = f"/api/confidence/{functions['model_id']}"
            functions["life_path"] = f"/api/life/{functions['model_id']}"
        else:
            functions.update(regression_bands.notes(result))
        if (result.get("gof_test") or {}).get("p_available"):
            # The Anderson-Darling p-value, on asking (never inside the fit: it refits the model).
            functions["gof_test_path"] = f"/api/gof-test/{functions['model_id']}"
        if result.get("kind") == "distribution" and not result.get("no_finite_maximum"):
            # The Diagnostics tab's likelihood contour, on asking (two-parameter fits; others say why not).
            functions["contour_path"] = f"/api/likelihood-contour/{functions['model_id']}"
        if result.get("kind") == two_clocks.KIND:  # the life at a usage rate (two clocks)
            functions["at_rate_path"] = f"/api/at-rate/{functions['model_id']}"
        if result.get("kind") == correlated_lives.KIND:  # the joint reliability at one time per life
            functions["joint_path"] = f"/api/joint-reliability/{functions['model_id']}"
        if result.get("kind") == "regression":  # the residual plots (#61)
            functions["residuals_path"] = f"/api/residuals/{functions['model_id']}"
    return JSONResponse(content=result)


@app.post("/api/evaluate/{model_id}")
def evaluate_endpoint(
    model_id: str,
    values: dict = Body(default={}),
    x_min: float | None = None,
    x_max: float | None = None,
    at: list[float] | None = Query(default=None),
    user: dict = Depends(get_current_user),
) -> JSONResponse:
    """Re-evaluate a fitted model's functions at covariate values, over its
    grid (or ``x_min``..``x_max``), or with ``at`` (repeatable) at exactly
    those times: the calculator's answer, never read off the plotted grid.

    ``model_id`` is an unsaved fit's in-memory id, served only to the account
    that fitted it (saved models have their own routes under /api/models)."""
    try:
        return JSONResponse(content=evaluate(model_id, values, x_min=x_min, x_max=x_max,
                                             owner=user["uid"], at=at))
    except ModelNotFound:
        return JSONResponse(
            status_code=404,
            content={"detail": "Model not found — re-fit to use the calculator."},
        )
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})


@app.post("/api/gof-test/{model_id}")
def gof_test_endpoint(model_id: str, user: dict = Depends(get_current_user)) -> JSONResponse:
    """The Anderson-Darling p-value of an unsaved fit (backend.gof_test.test): a parametric bootstrap,
    capped by time, saying how many refits it used. Never part of the fit request itself; a saved
    model's twin is ``POST /api/models/{id}/gof-test``. Same access rule as :func:`evaluate_endpoint`."""
    from backend import gof_test

    try:
        entry = _entry_for(model_id, user["uid"])
    except ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found: fit again to test it."})
    out = gof_test.test(entry.get("model"))
    if out is None:
        return JSONResponse(status_code=422, content={
            "detail": "This model can't be tested: it needs its data, and a single fitted distribution."})
    return JSONResponse(content=out)


@app.post("/api/likelihood-contour/{model_id}")
def likelihood_contour_endpoint(model_id: str, user: dict = Depends(get_current_user)) -> JSONResponse:
    """The likelihood contour of an unsaved fit (backend.likelihood_contour.contour); a saved model's twin is
    ``POST /api/models/{id}/likelihood-contour``. Same access rule as :func:`evaluate_endpoint`."""
    from backend import likelihood_contour

    try:
        entry = _entry_for(model_id, user["uid"])
    except ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found: fit again to see the contour."})
    return JSONResponse(content=likelihood_contour.contour(entry.get("model")))


@app.post("/api/confidence/{model_id}")
def confidence_endpoint(
    model_id: str,
    body: dict = Body(default={}),
    x_min: float | None = None,
    x_max: float | None = None,
    at: list[float] | None = Query(default=None),
    user: dict = Depends(get_current_user),
) -> JSONResponse:
    """Confidence bounds of a freshly-fitted model's function (configurable
    significance / bound), for the modelling-page calculator. Same access rule
    as :func:`evaluate_endpoint`."""
    try:
        return JSONResponse(content=confidence_bounds(
            model_id,
            on=body.get("on", "sf"),
            alpha_ci=float(body.get("alpha_ci", 0.10)),  # 90% two-sided by default
            bound=body.get("bound", "two-sided"),
            x_min=x_min,
            x_max=x_max,
            owner=user["uid"],
            values=body.get("values"),
            at=at,
        ))
    except ModelNotFound:
        return JSONResponse(
            status_code=404,
            content={"detail": "Model not found — re-fit to compute confidence bounds."},
        )
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except (ValueError, TypeError):
        return JSONResponse(status_code=422, content={"detail": "Invalid confidence settings."})


@app.post("/api/life/{model_id}")
def life_endpoint(
    model_id: str,
    body: dict = Body(default={}),
    user: dict = Depends(get_current_user),
) -> JSONResponse:
    """B-lives and MTTF with one-sided lower bounds at ``confidence`` — or,
    with ``reliability`` [R, ...], the time at each reliability with its
    ``bound`` (#288) — of a freshly-fitted model. Same access rule as
    :func:`evaluate_endpoint`."""
    try:
        entry = _entry_for(model_id, user["uid"])
        if regression_bands.is_regression(entry):  # at the body's covariates (#54)
            return JSONResponse(content=regression_bands.life_answer(entry["model"], entry["fields"], body))
        return JSONResponse(content=life_bounds.answer(entry["model"], body))
    except ModelNotFound:
        return JSONResponse(
            status_code=404,
            content={"detail": "Model not found — re-fit to compute B-lives."},
        )
    except (ValueError, TypeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc, "Invalid life request.")})


@app.post("/api/at-rate/{model_id}")
def at_rate_endpoint(
    model_id: str,
    body: dict = Body(default={}),
    user: dict = Depends(get_current_user),
) -> JSONResponse:
    """A fresh (unsaved) fit on two clocks at a usage rate: as
    ``/api/models/{id}/at-rate``. Same access rule as :func:`evaluate_endpoint`."""
    try:
        entry = _entry_for(model_id, user["uid"])
        if not two_clocks.is_model(entry["model"]):
            return JSONResponse(status_code=422, content={"detail": "Only a model on two clocks takes a "
                                                                    "usage rate."})
        return JSONResponse(content=two_clocks.answer(entry["model"], body, getattr(entry["model"], "unit", "")
                                                      or ""))
    except ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found — re-fit it."})
    except (ValueError, TypeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc, "Invalid usage rate.")})


@app.post("/api/joint-reliability/{model_id}")
def joint_reliability_endpoint(
    model_id: str,
    body: dict = Body(default={}),
    user: dict = Depends(get_current_user),
) -> JSONResponse:
    """A fresh (unsaved) correlated-lives fit's joint reliability at ``{"at": [t1, t2, ...]}``
    (one time per life): as ``/api/models/{id}/joint-reliability``. Same access rule as
    :func:`evaluate_endpoint`."""
    try:
        entry = _entry_for(model_id, user["uid"])
        return JSONResponse(content=correlated_lives.joint_for(entry["model"], body))
    except ModelNotFound:
        return JSONResponse(status_code=404, content={"detail": "Model not found — re-fit it."})
    except (ValueError, TypeError) as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc, "Invalid times.")})


# ---------------------------------------------------------------------------
# Frontend (single-port hosting)
# ---------------------------------------------------------------------------

FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"


def contained_path(path: Path, root: Path) -> Path | None:
    """``path`` resolved, or None if it resolves outside ``root``.

    Written as a real path plus a prefix test on it (rather than
    ``Path.resolve`` and ``is_relative_to``, which mean the same) so that
    code scanners see the check."""
    try:
        base = os.path.realpath(root)
        resolved = os.path.realpath(path)
    except (OSError, RuntimeError, ValueError):
        return None
    if resolved.startswith(os.path.join(base, "")):
        return Path(resolved)
    if resolved == base:
        return Path(base)
    return None


# The first path segment of every route the React app draws itself
# (frontend/src/App.jsx, AppShell.jsx and productPages.jsx; a test keeps this
# in step with them). These get the SPA shell, which routes on the client.
# Any other path that isn't a built file or a prerendered page is a real 404
# (#118): crawlers and agents asking for /llms.txt-style paths used to get the
# shell with a 200. Under the public roots below, a cloud build can also tell
# a page that doesn't exist (#374). Pages added by installed extensions
# (backend/extensions.py) get the shell too; without them, their paths are 404s.
SPA_ROOTS = frozenset({
    # Public pages (cloud builds) and sign-in.
    "blog", "whats-new", "learn", "guides", "reference", "api-docs", "p", "terms", "privacy",
    "unsubscribe", "login", "oauth",
    # Local accounts (self-hosted): choosing a password from a one-time link.
    "set-password",
    "weibull-analysis-software", "rcm-software", "reliability-block-diagram-software",
    "reliability-analysis-software",
    # The signed-in app.
    "home", "products", "items", "systems", "asset-register", "maintenance", "data", "models", "strategy",
    "forecasts", "predictions", "reports",
    "maintainability", "libraries",
    "agent", "team", "settings", "tokens", "billing", "changes", "data-model",
    # What the code on a printed label opens (backend/maintenance/labels.py).
    "a",
    # Local accounts (self-hosted): the administrators' page of people.
    "organisation",
    # Placeholder pages (frontend/src/plannedPages.js).
    "requirements", "failures", "risk",
    # Its earlier addresses, which redirect (frontend/src/redirects.js).
    "modelling", "rbds", "datasets", "fleet", "rcm",
})


def is_spa_route(full_path: str) -> bool:
    """Whether ``full_path`` (no leading slash) is one of the app's routes."""
    first = full_path.strip("/").split("/", 1)[0]
    return first == "" or first in SPA_ROOTS or first in _extensions.page_roots()


# Public pages that a cloud build prerenders, every one of them (#374):
# frontend/src/prerender-entry.jsx renders each blog post, update, Learn
# article, guide and reference family, the index pages and the single pages
# below. With the build's content index (dist/content.json) present, a path
# under one of these roots with no live prerendered page doesn't exist.
#
# Collections whose ``/<root>/<slug>`` the app answers with its own "not found"
# page (BlogPost, WhatsNewPost, LearnArticle, GuidePage, ReferenceFamily): an
# unknown or not-yet-dated slug gets that page from the shell, with a 404.
CONTENT_COLLECTIONS = frozenset({"blog", "whats-new", "learn", "guides", "reference"})
# Single prerendered pages: nothing lives beneath them but their own
# prerendered pages (the API docs' /api-docs/<page>), served before this check.
CONTENT_PAGES = frozenset({
    "api-docs", "terms", "privacy",
    "weibull-analysis-software", "rcm-software", "reliability-block-diagram-software",
    "reliability-analysis-software",
})
# Public paths the app answers without a prerendered page: /learn redirects to
# /blog in the browser.
CLIENT_ONLY_PAGES = frozenset({"learn"})


def content_status(full_path: str, dist: Path) -> str | None:
    """For a public content path with no live prerendered page: ``"shell"``
    when the app has a "not found" page for it (an unknown or held slug in a
    collection), ``"missing"`` for anything else under a content root, None
    when the path isn't public content or the build can't tell (no content
    index: self-host and dev builds don't prerender)."""
    parts = full_path.strip("/").split("/")
    root = parts[0]
    if root not in CONTENT_COLLECTIONS | CONTENT_PAGES or "/".join(parts) in CLIENT_ONLY_PAGES:
        return None
    if not content_gate.indexed(dist):
        return None
    if root in CONTENT_COLLECTIONS and len(parts) == 2 and parts[1]:
        return "shell"
    return "missing"


# Share links (/p/<token>): tokens are secrets.token_urlsafe(18), 24 characters.
_SHARE_TOKEN = re.compile(r"[A-Za-z0-9_-]{1,128}")


def share_link_live(token: str) -> bool:
    """Whether ``/p/<token>`` opens anything: one indexed lookup (the same
    check /api/public/<token> makes first). A database error counts as live:
    the page then asks the API, as before #374."""
    if not _SHARE_TOKEN.fullmatch(token):
        return False
    from backend.db import get_db
    from backend.services import public_links

    try:
        return public_links.resolve(get_db(), token) is not None
    except Exception:  # pragma: no cover - defensive
        logger.warning("Share link lookup failed; serving the page", exc_info=True)
        return True


_NOT_FOUND_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>Page not found — Reliafy</title>
<style>
  body { margin: 0; font: 16px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif;
         color: #14171c; background: #fbfbf9; }
  main { max-width: 34rem; margin: 18vh auto 0; padding: 0 1.25rem; }
  h1 { font-size: 1.5rem; margin: 0 0 .5rem; }
  p { margin: 0 0 1rem; color: #6c727c; }
  a { color: #2f6df6; }
</style>
</head>
<body>
<main>
  <h1>Page not found</h1>
  <p>There's nothing at this address. It may have moved, or the link may be mistyped.</p>
  <p><a href="/">Go to the home page</a> &middot; <a href="/home">Open the app</a> &middot;
     <a href="/blog">Read the blog</a></p>
</main>
</body>
</html>
"""


def not_found(full_path: str) -> Response:
    """A real 404: JSON under /api (and for the other machine paths), a small
    page for everything else."""
    if full_path.startswith(("api/", "internal/", "mcp/", ".well-known/")) or full_path in ("api", "mcp"):
        return JSONResponse(status_code=404, content={"detail": "Not Found"})
    return HTMLResponse(_NOT_FOUND_HTML, status_code=404, headers=_NO_CACHE)


# HTML is always revalidated: a stale page references hashed chunks a later
# deploy has deleted, and the app then crashes on load. (main.jsx also
# reloads once on vite:preloadError, for pages already open or cached.)
_NO_CACHE = {"Cache-Control": "no-cache"}

_NOINDEX = '<meta name="robots" content="noindex">'
_shell_cache: dict[str, tuple[float, str]] = {}


def not_found_shell(dist: Path) -> Response:
    """A 404 with the SPA shell, for a page the app answers with its own "not
    found" message (#374), marked noindex in the HTML itself."""
    shell = dist / "index.html"
    key = str(shell)
    mtime = shell.stat().st_mtime
    hit = _shell_cache.get(key)
    if hit is None or hit[0] != mtime:
        html = shell.read_text(encoding="utf-8")
        head = html.find("</head>")
        html = (html[:head] + _NOINDEX + "\n" + html[head:]) if head >= 0 else _NOINDEX + html
        hit = _shell_cache[key] = (mtime, html)
    return HTMLResponse(hit[1], status_code=404, headers=_NO_CACHE)


def spa_response(full_path: str, dist: Path, share_live=None) -> Response:
    """What ``GET /<full_path>`` answers from the built frontend in ``dist``.

    A prerendered page (``dist/static/<route>/index.html``: the landing,
    blog, terms/privacy… generated at build time for search indexing) wins;
    then a built file (``/llms.txt``, ``/robots.txt``, images…); then the SPA
    shell, for the app's own routes (:data:`SPA_ROOTS`) only. Anything else is
    a real 404 (#118). Never serves a file from outside ``dist``.

    Public content with no live page is a 404 too (#374), in a cloud build
    (one with ``content.json``): an unknown slug in a collection
    (``/blog/<slug>``, ``/learn/<slug>``…) gets the shell with a 404, so the
    app's own "not found" page shows; anything else under a content root
    (``/terms/x``, ``/blog/a/b``) gets the plain 404 page. The app's own
    routes with ids (``/models/m/<id>``…) keep the shell and a 200: only
    the browser knows whether the signed-in user has that id. With
    ``share_live`` (the live app passes :func:`share_link_live`), a share page
    ``/p/<token>`` whose link is unknown, expired or revoked gets the shell
    with a 404; the page says the link is gone.

    A blog post or update prerendered ahead of its date is held back until
    that date (UTC): before then its path answers as an unknown one would
    (#367, :mod:`backend.services.content_gate`). The build's private files
    (``feeds.json``, ``content.json``) and ``/static/...`` are never served.
    """
    root = dist.resolve()
    prerendered = contained_path(dist / "static" / (full_path or ".") / "index.html", root)
    if (prerendered is not None and prerendered.is_file()
            and not content_gate.held(full_path, dist)):
        return FileResponse(prerendered, headers=_NO_CACHE)
    candidate = contained_path(dist / full_path, root)
    if (full_path and candidate is not None and candidate.is_file()
            and not content_gate.is_private(full_path)):
        headers = _NO_CACHE if candidate.suffix == ".html" else None
        return FileResponse(candidate, headers=headers)
    if not is_spa_route(full_path):
        return not_found(full_path)
    missing = content_status(full_path, dist)
    if missing == "shell":
        return not_found_shell(dist)
    if missing == "missing":
        return not_found(full_path)
    parts = full_path.strip("/").split("/")
    if share_live is not None and parts[0] == "p":
        if len(parts) != 2 or not share_live(parts[1]):
            return not_found_shell(dist)
    return FileResponse(dist / "index.html", headers=_NO_CACHE)


if FRONTEND_DIST.is_dir():
    # Hashed assets (JS/CSS/images) from the Vite build. Their names change
    # whenever their content does, so they can be cached forever; HTML must not
    # be (see _NO_CACHE).
    class _ImmutableAssets(StaticFiles):
        async def get_response(self, path, scope):
            response = await super().get_response(path, scope)
            if response.status_code == 200:
                response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            return response

    app.mount(
        "/assets",
        _ImmutableAssets(directory=FRONTEND_DIST / "assets"),
        name="assets",
    )

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str) -> Response:
        """Static files, prerendered pages and the SPA shell, or a real 404
        (see :func:`spa_response`). Sync, so the share-link lookup runs in
        the thread pool."""
        return spa_response(full_path, FRONTEND_DIST, share_live=share_link_live)

else:  # pragma: no cover - only hit before the frontend is built

    @app.get("/")
    def frontend_not_built() -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={
                "detail": (
                    "Frontend has not been built. Run 'npm install && npm run "
                    "build' in the frontend/ directory."
                )
            },
        )
