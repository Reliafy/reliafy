"""Reliafy as a remote MCP (Model Context Protocol) server, at ``/mcp``.

AI assistants (Claude Code first) connect over Streamable HTTP and use
Reliafy on a user's behalf: fit life distributions, read saved models,
evaluate reliability, build and analyse RBDs, and run the maintenance
calculators.

Tools: six, each choosing its work by ``action`` (or ``kind``; see "The
tools" near the end): ``get`` / ``list`` read any saved item by kind,
``analyse`` runs every calculation (saving nothing), ``change`` makes every
write, ``report_problem`` files feedback and ``guide`` gives how-tos by topic
and any action's full argument schema. The tool names before Nov 2026 are
gone: python/CHANGELOG.md (0.5.0) maps them.

Transport: stateless Streamable HTTP with plain JSON responses (no SSE). Every
POST is self-contained, so the server scales across Cloud Run instances and
survives CDN/proxy buffering that would stall an event stream.

Auth: a bearer token, mapped to a user by :func:`resolve_bearer`, which tries
each entry of :data:`BEARER_RESOLVERS` in turn:

* personal API tokens (``rlf_…``), with exactly the programmatic API's rules —
  Pro-only on the cloud (:func:`billing.api_access_allowed`, 403 otherwise),
  always allowed self-hosted;
* OAuth access tokens (``rlfo_…``) issued by Reliafy's own authorization
  server (:mod:`backend.services.oauth`) — how Claude connectors sign in.

Plans (:func:`billing.mcp_plan`, attached to the request as ``mcp_plan``):
using Reliafy over MCP is part of Pro — the same entitlement as the REST API
(:func:`billing.api_access_allowed`: Pro, operators, self-hosted installs) —
with every tool and no quota. A Free OAuth user gets a small allowance to try
it (``MCP_FREE_MONTHLY_CALLS`` tool calls per UTC calendar month, every tool
except the Pro-only ones — fitting and fleets — within the Free storage
caps); past it, each call answers with when the allowance resets and how to
upgrade.

Grandfathered: subscribers to the retired Agent plan (US$2/month, MCP only)
keep what they had until their subscription ends — every tool except fitting
and fleets (agents fit locally with SurPyval and save with ``change model_save``),
within a daily tool-call quota and the Agent storage caps. Availability
simulation keeps the app's own paid gate (Pro). Every
refusal is a tool error that says what the limit is, when it resets and how
to upgrade — never a transport failure.

Either way: the same per-user rate limit, and the same scope — the user's
personal data plus the shared samples (as ``/api/v1``). A missing or invalid
token gets a 401 whose ``WWW-Authenticate`` points at the protected-resource
metadata, which is what starts Claude's OAuth sign-in.

Tools call the service layer directly — never HTTP back into ourselves — and
turn user-facing failures (``FitError`` and friends) into MCP tool errors with
the message intact. Anything unexpected reaches the model only as "Error
executing tool …"; the traceback goes to the log.

Usage logging (:mod:`backend.services.usage`): every tool call — refused ones
included — is one usage event with the tool, its outcome (ok / error / limit
/ pro_only), the plan, the OAuth client's name and the duration;
``initialize`` and ``tools/list`` are logged as connections, and a non-Pro
API token refused at the transport as ``connect`` / ``locked``.

Switch (:mod:`backend.services.mcp_switch`): while the MCP connector is
switched off, ``/mcp`` answers 503 at once, before authentication.

Concurrency (see "Concurrency" below :func:`_require_scope`): a user runs at
most a few tool calls at once, and fewer heavy calculations; the instance
caps both too, on threads of its own, and a call keeps its slots until its
work has ended, even after the request has timed out.

Layout: this module is the way in and holds every name the MCP layer has ever had here, but
the code lives in ``backend/mcp/``: the infrastructure (auth, plans, context, server,
registry, schemas, http), the actions by family (``actions/``) and the one table of every
action with the tools' registration (``tools.py``). What stays in this file is the
concurrency block, whose limits are read from this module's own globals (tests set them
here), and the order things are registered in: the core tools, then Reliafy Maintenance's.
"""
# ruff: noqa: F401  (this module re-exports the MCP layer's names)

import contextvars
import copy
import dataclasses
import functools
import inspect
import json
import logging
import math
import re
import shlex
import threading
import time
import types
from datetime import timedelta
from contextlib import asynccontextmanager, contextmanager
from typing import Annotated, Any, Callable, Literal, Optional, Union, get_args, get_origin
from urllib.parse import quote, urlsplit

import anyio
import numpy as np
import pandas as pd
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator, validate_call
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from backend import alt as alt_fit
from backend import joint as joint_fit
from backend import competing_risks
from backend import correlated_lives
from backend import degradation as degradation_fit
from backend import config
from backend import fitting
from backend import levels
from backend import life_bounds
from backend import mcp_guide
from backend import regression_bands
from backend import two_clocks
from backend.regression_diagnostics import COX_KEY
from backend import recurrent as recurrent_fit
from backend import recurrent_models
from backend import storage
from backend.fitting import FitError
from backend.library import service as library_service
from backend.library import entries as lib_entries
from backend.library import user as user_library
from backend.mcp_actions import Table, check
from backend.errors import client_message, client_reason
from backend.services import access as access_service
from backend.services import dataset_reading
from backend.services import alt as alt_service
from backend.services import joint as joint_service
from backend.services import availability_answer
from backend.services import billing as billing_service
from backend.services import compare_groups as compare_groups_service
from backend.services import datasets as datasets_service
from backend.services import fleet as fleet_service
from backend.services import fleet_alerts as alerts_service
from backend.services import import_guard
from backend.services import mcp_switch
from backend.services import oauth as oauth_service
from backend.services import rbd_missions, rbd_network, rbd_phases
from backend.services import outage_logs as outage_logs_service
from backend.services import models as models_service
from backend.services import regression_diagnostics as checks_service
from backend.services import public_links as links_service
from backend.services import reports as reports_service
from backend.services import reliability_prediction as prediction_service
from backend.services import rbd_capacity
from backend.services import rbd_edit
from backend.services import rbd_graph
from backend.services import rbd_import
from backend.services import rbd_jobs as rbd_jobs_service
from backend.services import rbd_runs as rbd_runs_service
from backend.services import rbd_repeats
from backend.services import time_zones
from backend.services.rbd_import import structure as rbd_structure
from backend.services import rbds as rbds_service
from backend.services import workspace_changes as changes_service
from backend.services import recurrent as recurrent_service
from backend.services import samples as samples_service
from backend.services import strategy_store
from backend.services import maintainability as maintainability_service
from backend.services import tokens as tokens_service
from backend.services import uploads as uploads_service
from backend.services import usage as usage_service
from backend.services import rbd_analysis
from backend.services import model_units
from backend.services import rbd_compare as rbd_compare_service
from backend.services import rbd_costs
from backend.services import rbd_export
from backend.services.rbd_analysis import AnalysisError
from backend.services.strategy import StrategyError
from backend.services import strategy_calendar, strategy_calendar_api
from backend.units import canonical_unit, unit_in_text

# Everything below is re-exported: every name this module ever had is still here.
# The infrastructure:
from backend.mcp.context import (
    _check_graph_refs, _db, _finite, _reader, _url,
)
from backend.mcp.plans import (
    DATA_NOTICE, PRO_ONLY_TOOLS, PRO_PRICE, Refusal, TEXT_RESULT_TOOLS, UNCOUNTED_TOOLS, UNGATED_TOOLS, _CALL,
    _FIT_TOOLS, _FLEET_TOOLS, _LIBRARY_TOOLS, _PLAN_NAMES, _billing_url, _cap, _gate, _in_days, _log_call,
    _mission_pro, _pro_only_message, _quota_message, _refund, _simulation_message, _soft_refusal, _until,
    _upgrade_path, _usage_plan,
)
from backend.mcp.auth import (
    BEARER_RESOLVERS, BearerResolver, MCP_PRO_REQUIRED, _api_token_user, _authenticate_request, _caller,
    _oauth_access_user, _owners, authenticate, resolve_bearer,
)
from backend.mcp.server import (
    HEAVY_TOOLS, INSTRUCTIONS, LISTED_SCHEMAS, UNLISTED, _LINK, _READ, _Server, _USER_ERRORS, _WRITE, _require_scope,
    _slot_key, _tool, _tool_scope, mcp,
)
from backend.mcp.registry import (
    ACTIONS, ACTION_SCHEMAS, ARGS_HELP, ONE_OF, TABLES, _Action, _VALIDATE, _act, _action_tool, _arg_schema,
    _description, _listed_description, _listed_schema, _merged_type, _pointer, _shown_default, _split, _takes,
    _validation_message, args_tool,
)
from backend.mcp.schemas import (
    _GuideTopic, _all_tables, _refs, action_arguments, action_schema, full_schema, guide,
)
from backend.mcp.http import (
    McpHttpApp, _SNIFF_BYTES, _log_protocol, _log_request, _protocol_methods, _rpc_summary, mcp_http_app,
)


logger = logging.getLogger(__name__)


# ---- Concurrency: tool calls running at once ----------------------------------
#
# Tool bodies are synchronous and run on worker threads. They run on their own
# capacity limiter (:data:`_TOOL_THREADS`), not AnyIO's default one, which the
# app's synchronous routes and sign-in share, so MCP can never take all of
# those. On top of that each call holds a slot: one of the user's
# :data:`MCP_USER_CONCURRENCY` and one of the instance's
# :data:`MCP_GLOBAL_CONCURRENCY`. The CPU-heavy tools (:data:`HEAVY_TOOLS`:
# simulations, fits, sweeps, searches, file imports) also hold a heavy slot,
# of which a user has :data:`MCP_USER_HEAVY` and the instance
# :data:`MCP_GLOBAL_HEAVY`, so a few long calculations can't take every CPU.
#
# A slot is taken before the worker thread starts and given back by that
# thread when the tool body has finished — not when the request ends. A
# request cut off at ``MCP_REQUEST_TIMEOUT_S`` answers 504 at once, but a
# thread can't be stopped mid-call, so its work (bounded by each tool's own
# size and time budgets) keeps its slots until it really ends; the limits
# count work, not open requests.
#
# A user past their limit is refused at once with a tool error saying so
# (nothing is counted against a plan's allowance). A call that finds the
# instance full waits up to :data:`MCP_SLOT_WAIT_S` for a slot, then is
# refused the same way.

MCP_USER_CONCURRENCY = 4
MCP_GLOBAL_CONCURRENCY = 16
MCP_USER_HEAVY = 2
MCP_GLOBAL_HEAVY = 4
MCP_SLOT_WAIT_S = 10.0
_SLOT_POLL_S = 0.05

USER_BUSY_MESSAGE = (
    "You already have {n} Reliafy {what} running at once, the most one account can. Wait for one to finish, "
    "then try this again (run them one after another rather than in parallel).")
INSTANCE_BUSY_MESSAGE = "Reliafy is busy with other calculations right now. Try again in a minute."

_TOOL_THREADS = anyio.CapacityLimiter(MCP_GLOBAL_CONCURRENCY)


class _Slots:
    """Per-user and instance-wide counts of calls whose work is running,
    against the limits named by ``user_limit`` / ``total_limit`` (module
    settings, read at each call). Thread-safe: taken on the event loop, given
    back from a worker thread."""

    def __init__(self, user_limit: str, total_limit: str, what: str):
        self.user_limit, self.total_limit, self.what = user_limit, total_limit, what
        self._lock = threading.Lock()
        self._users: dict[str, int] = {}
        self._total = 0

    def take_user(self, uid: str) -> bool:
        with self._lock:
            if self._users.get(uid, 0) >= globals()[self.user_limit]:
                return False
            self._users[uid] = self._users.get(uid, 0) + 1
            return True

    def give_user(self, uid: str) -> None:
        with self._lock:
            left = self._users.get(uid, 0) - 1
            if left > 0:
                self._users[uid] = left
            else:
                self._users.pop(uid, None)

    def take_instance(self) -> bool:
        with self._lock:
            if self._total >= globals()[self.total_limit]:
                return False
            self._total += 1
            return True

    def give_instance(self) -> None:
        with self._lock:
            self._total = max(self._total - 1, 0)

    def running(self, uid: str | None = None) -> int:
        with self._lock:
            return self._total if uid is None else self._users.get(uid, 0)


_SLOTS = _Slots("MCP_USER_CONCURRENCY", "MCP_GLOBAL_CONCURRENCY", "tool calls")
_HEAVY_SLOTS = _Slots("MCP_USER_HEAVY", "MCP_GLOBAL_HEAVY", "calculations (simulations, fits, imports)")


async def _take_slots(pools: list[_Slots], uid: str) -> None:
    """Take the user's slot in each pool (refused at once when they're all in
    use), then the instance's (waiting up to :data:`MCP_SLOT_WAIT_S` in all).
    All or nothing: on a refusal, whatever was taken is given back."""
    users: list[_Slots] = []
    instances: list[_Slots] = []
    try:
        for pool in pools:
            if not pool.take_user(uid):
                n = globals()[pool.user_limit]
                logger.info("MCP tool call refused: %d %s already running for one user", n, pool.what)
                raise ToolError(USER_BUSY_MESSAGE.format(n=n, what=pool.what))
            users.append(pool)
        deadline = time.monotonic() + MCP_SLOT_WAIT_S
        for pool in pools:
            while not pool.take_instance():
                if time.monotonic() >= deadline:
                    logger.warning("MCP tool call refused: %d %s already running on this instance",
                                   globals()[pool.total_limit], pool.what)
                    raise ToolError(INSTANCE_BUSY_MESSAGE)
                await anyio.sleep(_SLOT_POLL_S)
            instances.append(pool)
    except BaseException:
        for pool in instances:
            pool.give_instance()
        for pool in users:
            pool.give_user(uid)
        raise


async def _run_in_slot(uid: str, body: Callable[[], Any], heavy: bool = False) -> Any:
    """Run ``body`` on a worker thread inside the caller's slots (and heavy
    slots, for a heavy tool), which the thread gives back once ``body`` has
    returned or raised. Cancelling the request (the timeout) abandons the
    thread without waiting for it; if the thread hadn't started yet, it never
    will, and the slots go back here."""
    # Heavy first: a call waiting for a heavy slot holds no general one.
    pools = [_HEAVY_SLOTS, _SLOTS] if heavy else [_SLOTS]
    await _take_slots(pools, uid)
    state = {"phase": "waiting"}
    lock = threading.Lock()

    def give_back():
        for pool in pools:
            pool.give_instance()
            pool.give_user(uid)

    def run():
        with lock:
            if state["phase"] == "abandoned":
                return None
            state["phase"] = "running"
        try:
            return body()
        finally:
            give_back()

    try:
        return await anyio.to_thread.run_sync(run, abandon_on_cancel=True, limiter=_TOOL_THREADS)
    except BaseException:
        with lock:
            never_started = state["phase"] == "waiting"
            if never_started:
                state["phase"] = "abandoned"
        if never_started:
            give_back()
        raise


# The actions, by family (backend/mcp/actions/), then the tools they are registered under
# (backend/mcp/tools.py): importing that module registers the six core tools, in order.
from backend.mcp.actions._shared import (
    CoxOptions, DemandBatch, Param, _DemandBatches, _DemandConfidence, _await_job, _job_pending, _plain_params,
    _sig,
)
from backend.mcp.actions.model_summaries import (
    _CAUSES_LISTED, _MORE_MODEL_KEYS, _RESIDUAL_SYSTEMS, _UNITS_LISTED, _correlated_summary, _cr_summary,
    _faults_evidence, _fit_failure_warning, _fit_lead, _fit_summary, _life_brief, _live_metrics, _recurrent_brief,
    _recurrent_evidence, _recurrent_extras, _saved_life, _two_clock_summary,
)
from backend.mcp.actions.fitting import (
    LifeColumn, _CENSOR_WORDS, _FAILURE_FLAG_WORDS, _FitCauseCol, _FitCauses, _FitCensorCol, _FitCensored,
    _FitCopula, _FitCountCol, _FitCounts, _FitCovariateUnits, _FitCovariates, _FitCoxOptions, _FitCriterion,
    _FitData, _FitDataRight, _FitDataset, _FitDistribution, _FitFrailtyFamily, _FitGroupColumn, _FitGroups,
    _FitIdCol, _FitIncludeMixtures, _FitInvert, _FitLives, _FitMethod, _FitMpp, _FitSecondClock, _FitSecondClockCol,
    _FitSecondClockUnit, _FitTimeCol, _FitTimeRightCol, _FitTruncLeft, _FitTruncLeftCol, _FitTruncRight,
    _FitTruncRightCol, _FitUnit, _INLINE_MAX_ROWS, _censor_checks, _censor_counts, _censoring, _demand_rows, _fit,
    _fit_body, _mcp_fit_error, _per_demand_summary, _per_row, _reading_unit, _save_per_demand,
    _sounds_like_failure_flag, _with_censor_checks, fit_and_save_model, fit_distribution, fit_per_demand,
    zero_failure,
)
from backend.mcp.actions.life import (
    _bayes_class_prior, _cb_pairs, _conditional_extras, _regression_life, _reliability_along, _reliability_at_rate,
    _reliability_bounds, bayes_update, check_life_requirement, export_model_python, model_gof_test, reliability_at,
    stress_strength,
)
from backend.mcp.actions.alt import (
    _AltStresses, _alt_bounds_summary, _alt_brief, _alt_selection_brief, _alt_stress_units, alt_use_level,
    fit_alt_model,
)
from backend.mcp.actions.joint import (
    _JOINT_WAIT_S, _JointCol, _JointCovs, _JointDataset, _JointExposure, _JointLink, _JointPath, _joint_answer,
    _joint_body, _joint_brief, _joint_fit, _joint_model, _joint_needs, _joint_report, fit_joint, fit_joint_model,
    predict_joint,
)
from backend.mcp.actions.degradation import (
    _DegPath, _deg_time_at, _degradation_brief, _degradation_report, _process_report, fit_degradation_model,
)
from backend.mcp.actions.model_save import (
    _EXTRA_PARAMS, _given_params, _param_list, _save_special, save_model,
)
from backend.mcp.actions.datasets import (
    _DATASET_PAGE_MAX, _RAllFailed, _RC, _RE, _RI, _RInvert, _RM, _RMUnit, _RMeanings, _RN, _RNotUsed, _ROneStream,
    _RRecordEnd, _RS, _RTL, _RTR, _RUnit, _RX, _RX2, _RX2Unit, _RXL, _RXR, _RZ, _RZUnits, _SHEET_HEADER_HINT, _cell,
    _col, _dataset_parts, _owned_dataset, _preview_part, _reading_given, _reading_out, _split_upload,
    _upload_into_library, _upload_notation, _upload_reading, _upload_row_notes, _upload_warranty, add_measurements,
    get_dataset, list_datasets, remove_measurements, split_dataset, upload_dataset,
)
from backend.mcp.actions.rbd_shapes import (
    AvailabilityContractTerms, BlockCosts, BlockModel, CapacityLevel, Cost, CostRange, CovariateSchedule,
    DegradingStage, DiagramCosts, JointUnit, MaintenanceGroup, MissionPhase, NetworkTerminals, OneShotBound,
    Preventive, PreventiveRestoration, Production, ProofTest, RbdEdge, RbdNode, RepairQuality, Replacement,
    SchedulePhase, Stage, StageComponent, _BASIS_DESCRIPTION, _CAPACITY_DESCRIPTION, _KIND_FIELDS, _KIND_WORDS,
    _LIFE_FIELDS, _PER_DEMAND_FIELDS, _REPAIRABLE_FIELDS, _STAGE_BLOCK_KEYS, _WEAR_FIELDS, _get_rbd, _rbd_brief,
    get_rbd, list_rbds,
)
from backend.mcp.actions.rbd_build import (
    AddCcfOp, AddNodeOp, EdgeOp, EditOp, RemoveCcfOp, RemoveNodeOp, SetOp, UpdateNodeOp, _Op, _check_rbd,
    _diagram_settings, _lean_schema, _mission_settings, _op_dict, _rbd_outline, _resolver, _stage_graph,
    _structure_summary, clone_rbd, create_rbd, edit_rbd,
)
from backend.mcp.actions.rbd_analysis import (
    BlockState, _COST_KEYS, _EXACT_KEYS, _SUMMARY_COSTS, _SUMMARY_EXACT, _SUMMARY_KEYS, _SUMMARY_SAFETY,
    _TOP_BLOCKS, _as_of_now_summary, _availability_summary, _band_at, _by_horizon_summary, _ccf_summary,
    _costs_summary, _downsample, _downtime_split_summary, _exact_summary, _first_failure_answer, _labelled,
    _next_failure_summary, _per_node_per_run, _precision_centred, _production_answer, _reliability_summary,
    _repair_availability, _summary_only, _top_importance, analyze_rbd,
)
from backend.mcp.actions.rbd_runs import (
    _run_brief, analyse_rbd_mission, export_rbd_json, export_rbd_python, get_job, get_rbd_run, list_rbd_runs,
    quote_rbd_simulation, save_rbd_mission,
)
from backend.mcp.actions.rbd_design import (
    _APP_POINTERS, _COSTS_HOW, _CUT_SET_NOTE, _DOWNTIME_RATE, _DYNAMIC_NOTE, _PRIME_NOTE, _TEST_COST,
    _cheapest_design_hint, _component_ids, _fault_tree_name, _intervals_hint, _ops_text, _without_app_pointers,
    cheapest_design, compare_rbds, rbd_fault_tree,
)
from backend.mcp.actions.fault_trees import (
    FtNode, _ft_brief, _ft_call, _get_ft, _save_imported_trees, analyse_fault_tree, delete_fault_tree,
    get_fault_tree, list_fault_trees, save_fault_tree,
)
from backend.mcp.actions.rbd_sensitivity import (
    _INTERVAL_FIGURES, _SENSITIVITY_ROW_KEYS, _interval_figures, _interval_ops, _intervals_summary, _measure_answer,
    _measure_summary, _plan_with_crews, _sensitivity_summary, _thin, allocate_targets,
    optimise_maintenance_intervals, rbd_sensitivity,
)
from backend.mcp.actions.strategy import (
    CalendarShut, _ANYTIME_COST, _DIST_ID, _FAILURE_COST, _INCLUDE_CURVE, _MODEL_ID, _PARAMS, _POSITION_ID, _SHUTS,
    _TODAY, _UNIT, _calendar_conversion, _calendar_inputs, _calendar_summary, _dist_inputs, _ffi_shape_uncertainty,
    _fit_covariance, _maybe_curve, _overhaul_shape_uncertainty, _position_clock, _shape_uncertainty,
    _weibull_beta_ci, _with_conversion, calendar_next_replacement, calendar_replacement, failure_finding_interval,
    optimal_overhaul, optimal_overhaul_replace, optimal_replacement, quick_forecast, repair_or_replace,
    save_optimal_replacement,
)
from backend.mcp.actions.planning import (
    _DEMO_ARG, _PCT, _PYTHON, _demo_shape_from_alt, _demo_shape_from_model, _lean_demonstration, _lean_plan,
    _run_plan, plan_accelerated_test, plan_comparison, plan_demonstration_test, plan_life_test,
    plan_sequential_test,
)
from backend.mcp.actions.recurrent import (
    _PROJECTION_MODES, _RECURRENT_MODEL_IDS, _prediction_brief, _projection_brief, _projection_out,
    _software_extras, compare_groups, fit_recurrent_model, growth_projection, next_failure,
)
from backend.mcp.actions.models import (
    _model_contour, get_model, list_models,
)
from backend.mcp.actions.fleets import (
    _FLEET_ITEMS, _FLEET_SETTINGS, _TOP_ITEMS, _alertable_fleet, _fleet_out, create_fleet, create_fleet_alert,
    delete_fleet, fleet_forecast, list_fleet_alerts, list_fleets, update_fleet,
)
from backend.mcp.actions.deletes import (
    _delete_alt_or_degradation_model, _fleet_refusal, _rbds_referencing, _sample_refusal, delete_dataset,
    delete_model, delete_rbd,
)
from backend.mcp.actions.outage_logs import (
    OutageColumns, _outages_url, _own_rbd, system_history, upload_outage_log,
)
from backend.mcp.actions.uploads import (
    INLINE_MAX_BYTES, _IMPORT_NOTES, _OUTLINE_NODES, _PART_B64_MAX, _Purpose, _RCM_VALUES, _RbdFormat,
    _UPLOAD_APP_PAGES, _UPLOAD_FALLBACK, _UPLOAD_FALLBACK_URL, _UPLOAD_ID, _UPLOAD_NOTE, _import_budget,
    _lean_outline, _sheet_list, _untrusted_file, _upload_fallback, _upload_table, _upload_table_text,
    _workbook_table, create_upload, inspect_upload, upload_file_part, upload_urls,
)
from backend.mcp.actions.imports import (
    _MODEL_FREE_TYPES, _PREVIEW_EDGES, _RCM_OPTION_KEYS, _STAND_IN_MODEL, _UNIT_ASK, _check_import, _excel_dataset,
    _excel_mapping_error, _excel_rbd, _excel_rcm_position, _modelless_blocks, _save_imported, import_excel,
    import_rbd, import_rcm,
)
from backend.mcp.actions.sharing import (
    ReportItem, _KIND_OF, _KIND_OF_REPORT_ITEM, _REPORT_KINDS, _REPORT_ONLY_KINDS, _ReportItemKind, _SHARE_KINDS,
    _ShareKind, _share_brief, create_report, list_share_links, revoke_share_link, share_link,
)
from backend.mcp.actions.workspace import (
    _NAME_MAX, _NOTES_MAX, _NewName, _NewNotes, _absolute_urls, _changed, _details, adjust_model, get_account,
    update_dataset, update_model, upgrade_link, workspace_changes,
)
from backend.mcp.actions.problems import (
    _REPORT, _ReportKind, _ReportStatus, _operator, _report_call, report_problem_report, report_problem_status,
    report_problem_triage, report_problem_update,
)
from backend.mcp.actions.library import (
    _EntryId, _LibraryCitation, _LibraryDescription, _LibraryId, _LibraryName, _LibraryNotes, _LibrarySource,
    _library_call, _library_out, _my_libraries, _own_library, _visible_library, _with_urls, create_library,
    delete_library, get_library, library_add, library_get, library_remove, library_search, library_sources,
    library_use, list_libraries, search_everything, update_library,
)
from backend.mcp.actions.predictions import (
    PredictionLine, _Environment, _Lines, _MissionTime, _PredictionId, _PredictionNotes, _ProductId,
    _get_prediction, _prediction_inputs, _prediction_result, _prediction_url, _product_lines,
    delete_reliability_prediction, get_reliability_prediction, list_reliability_predictions, predict_parts_count,
    save_reliability_prediction, update_reliability_prediction,
)
from backend.mcp.actions.maintainability import (
    MaintainabilityLine, RepairElements, _MaintainabilityId, _MaintainabilityLines, _MaintainabilityMtbf,
    _MaintainabilityName, _MaintainabilityPercentile, _MaintainabilityProduct, _MaintainabilityRateUnit,
    _MaintainabilityUnit, _maintainability_brief, _maintainability_call, _maintainability_inputs,
    _maintainability_rates, analyse_maintainability, analyse_schedule, delete_maintainability_prediction,
    get_maintainability_prediction, list_maintainability_predictions, save_maintainability_prediction,
    update_maintainability_prediction,
)
from backend.mcp.tools import (
    _A,
)


# Reliafy Maintenance's tools, only where it's switched on (local for now), so
# production's tool list is unchanged.
if config.MAINTENANCE_ENABLED:
    from backend.maintenance import mcp_tools as _maintenance_tools

    _maintenance_tools.register()
