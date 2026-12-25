"""Reliafy Maintenance API: positions, items, RCM tasks and work orders.

In development: every route answers 404 unless ``MAINTENANCE_ENABLED`` and the
caller is allowed (backend/maintenance/access.py), except ``/access``, which
says whether they are. Data belongs to the active workspace (personal, or a
team).

Each module here is one stretch of what was a single file, and they are imported in
that order. The order matters: every route is declared on the one ``router``, and where
two paths both match a request the one declared first answers (``/items/overview`` before
``/items/{item_id}``, ``/{kind}/{target_id}/out-of-service`` before
``/packages/{package_id}/{change}``). Add a route beside its neighbours, and see
backend/tests/test_maintenance_route_order.py.
"""
# ruff: noqa: F401  (this module re-exports every name the routes' one file had)

from __future__ import annotations

import threading

import os

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from backend import config
from backend.auth import get_current_user
from backend.db import get_db, get_session, is_simulated
from backend.maintenance.access import allowed
from backend.maintenance import documents as documents_mod
from backend.maintenance import photos as photos_mod
from backend.maintenance.service import (PROJECTORS, Invalid, LimitReached, Maintenance, NeedsChoice, NotFound,
                                         WorkManagementOff, summary, work_management_on)
from backend.maintenance.store import new_id
from backend.maintenance.store import GraphStore, MongoEventLog
from backend.services import access as access_service
from backend.services import time_zones
from backend.services.access import AccessCtx, get_access
from backend.errors import client_message
from backend.services.strategy import StrategyError

# The stores live in backend/maintenance/runtime.py (tests put their own there).

# The route modules, in the order their routes are declared.
from backend.routers.maintenance._base import (
    router, public_router, _store_lock, _use_mongo, get_photo_store, photo_links, get_document_store,
    ingest_document, remove_document, remove_function, served_document, document_links, document_link,
    _read_document_body, ingest_photo, remove_photo, served_photo, _read_body, _make_store, get_store, link_payload, maintenance_or_none,
    maintenance, WriteDenied, write_denied_handler, maintenance_write, _run, _work_management_on,
    maintenance_keep_reports, maintenance_report,
    tree_maintenance, tree_maintenance_write,
    WORK_ORDERS,
)
from backend.routers.maintenance.overview_tree import (
    access, overview, MAX_HORIZON_DAYS, horizon_days_within, overview_payload, _overview, tree, events,
)
from backend.routers.maintenance.positions import (
    create_position, get_position, update_position, set_never_fails, fit, add_several, undo_add_several,
    add_backup, undo_add_backup, fit_every_empty, undo_fit_every_empty, remove, replace, add_past_fitment,
    _create_task, create_task, create_item_task, create_location_task, add_failure_mode, update_failure_mode,
)
from backend.routers.maintenance.failure_reports import (
    _who, list_failure_reports, failure_ranking, file_failure_report, get_failure_report,
    update_failure_report, set_failure_report_status, investigate_failure_report, add_corrective_action,
    update_corrective_action, raise_action_work_order, verify_failure_report,
)
from backend.routers.maintenance.report_handover import (
    give_failure_report, note_failure_report, attach_to_failure_report, detach_from_failure_report,
    plan_failure_report_check, confirm_failure_report, move_failure_report,
)
from backend.routers.maintenance.rcm import (
    _rcm_read, workspace_rcm, rcm_rollup, position_rcm, position_fmea_xlsx, add_function, get_function,
    update_function, delete_function, restore_rcm, add_functional_failure, update_functional_failure,
    _STANDARD_KEYS, add_standard, update_standard, remove_standard, reorder_standards, move_standard,
    split_standard, remove_functional_failure, link_functional_failure_cause,
    unlink_functional_failure_cause, assign_failure_mode, decide_failure_mode, failure_mode_tasks,
    add_failure_mode_task, link_task_failure_mode, unlink_task_failure_mode, set_mode_response,
    clear_mode_response, failure_mode_costs, retire_failure_mode, move_failure_mode, move_function,
    move_functional_failure, reorder_rcm, rcm_apply, merge_failure_mode, _rcm_sheet, preview_rcm_sheet,
    import_rcm_sheet, rcm_evidence_candidates, rcm_options,
)
from backend.routers.maintenance.intervals import (
    _interval, _interval_clock, rcm_interval_on_condition, rcm_interval_failure_finding, _attached_models,
    failure_mode_interval_inputs, _OPTIMISE_KEYS, _optimise_args, optimise_task, optimise_task_use,
    task_value, package_layered, schedule_dates, task_interval_basis, model_tasks,
)
from backend.routers.maintenance.tasks import (
    update_task, trade_rates, set_trade_rate, task_twins, task_lsa, checklist_points, task_trigger_points, log_position_event,
    move_task, retire_task, retire_position, void_fitment, correct_fitment,
)
from backend.routers.maintenance.task_impact import plan_impact, settle_task, task_change_impact
from backend.routers.maintenance.report_plan import make_plan_change, propose_plan_change, withdraw_plan_change
from backend.routers.maintenance.documents import (
    get_class, set_class_costs, set_class_replacement_cost, add_document, upload_document,
    get_document_file, delete_document, fit_class_model,
)
from backend.routers.maintenance.life_models import (
    _fit_failed, _within_ids, position_models, position_model_uses, position_missions,
    position_mission_measures, add_position_mission, refresh_position_mission, rbd_tree_plan, rbd_ages_now,
    rbd_plan_uses, position_model, link_position_model, bayes_position, bayes_position_save,
    preview_position_prediction, preview_position_fit, set_position_model_usage_rate, unlink_position_model,
    class_economics, class_forecast, MAX_CLASS_FORECASTS, class_forecasts,
)
from backend.routers.maintenance.sheet_imports import (
    import_columns, list_import_profiles, save_import_profile, remove_import_profile,
)
from backend.routers.maintenance.imports import (
    list_proposals, decide_proposal, explain_task, task_measurement, counter_need, import_sheet, export_hierarchy,
    import_hierarchy, position_classes, class_life_data,
)
from backend.routers.maintenance.measurements import (
    add_point, add_item_point, add_location_point, signal_channels, add_signal_channel, signal_channel,
    update_signal_channel, add_signal_snapshot, signal_spectra, signal_snapshot, preview_signal_band,
    add_signal_band, add_signal_level, update_signal_band, signal_storage, set_signal_storage_cap,
    remove_signal_band, points_at, record_consumable_use, get_point, update_point, move_point,
    record_reading, void_reading, correct_reading,
)
from backend.routers.maintenance.interfaces import (
    get_settings, set_settings, connect, disconnect, create_group, update_group, redundancy_inside,
    set_duty, retire_group, impact, generate_rbd,
)
from backend.routers.maintenance.graph import (
    graph_access, _graph, _readable, graph_query, graph_schema, graph_design,
)
from backend.routers.maintenance.products import (
    list_products, create_product, get_product, product_items, build_item, clear_design, declare_design,
    design_rollup,
)
from backend.routers.maintenance.items import (
    items_overview, asset_search, product_items_list, list_items, create_item, get_item, update_item,
    set_item_attributes, set_item_part, move_item, place_item, list_locations, list_places, get_location,
    adopt_placements, update_location, create_location,
)
from backend.routers.maintenance.work_orders import (
    list_work_orders, export_work_orders, due_tasks, open_work_order, generate_work_orders, update_work_order,
    record_work_order_readings, set_work_status, log_labour, add_part_used,
)
from backend.routers.maintenance.people import (
    list_people, hand_over, set_usual_rate, my_work, get_usual, set_usual, assign_work_orders,
    take_work_order, prioritise_work_orders, plan_work_orders,
)
from backend.routers.maintenance.jobs import (
    get_job_sheets, get_order_views, add_order_view, update_order_view, remove_order_view, copy_work_order,
    link_work_orders, unlink_work_orders,
)
from backend.routers.maintenance.parts import (
    list_parts, create_part, part_levels, set_part_levels, import_bom, part_structure, add_component,
    update_component, remove_component, positions_from_structure, where_used, set_part_level, get_part,
    update_part, adjust_stock, count_stock, count_stock_sheet, spares_year, package_parts,
    set_reorder_point, supersede_part, mark_interchangeable,
)
from backend.routers.maintenance.classes import (
    item_classes, get_class_fleet, get_position_condition, get_condition_below, get_rollup,
    create_item_class, export_item_classes, import_item_classes, load_starter_item_classes,
    assign_item_class, get_item_class, update_item_class, retire_item_class,
)
from backend.routers.maintenance.conditions import (
    list_conditions, create_condition, export_conditions, import_conditions, conditions_of,
    set_target_condition, get_condition, update_condition, retire_condition,
)
from backend.routers.maintenance.manufacturers import (
    list_manufacturers, create_manufacturer, match_manufacturer, link_manufacturer,
    link_manufacturers_by_name, get_manufacturer, update_manufacturer, merge_manufacturers,
)
from backend.routers.maintenance.spares import (
    position_parts, add_position_part, update_position_part, remove_position_part, spares_cover,
)
from backend.routers.maintenance.work_order_lines import (
    add_cost, check_item, remove_entry, cancel_work_order, get_work_order, close_work_order, raise_follow_up,
    mark_line, add_legal_result, close_answers, correct_close, reopen_work_order, job_history,
)
from backend.routers.maintenance.stops import get_downtime, add_stop, update_stop, remove_stop
from backend.routers.maintenance.performance import get_performance, get_performance_rows, export_performance
from backend.routers.maintenance.legal_work import get_legal_work, export_legal_work
from backend.routers.maintenance.restarts import (
    task_restarts, set_task_restarts, package_steps, restart_schedule, close_preview, replace_meter,
    correct_meter_replacement, undo_meter_replacement,
)
from backend.routers.maintenance.packages import (
    list_packages, task_table, propose_packages, create_packages, get_package, _PACKAGE_FIELDS,
    create_package, update_package, out_of_service, operations, shutdown_windows, get_operating_plan,
    position_forecast_start, task_support_fit, task_forecast_start, package_forecast_start,
    node_forecast_lines, position_forecast, position_forecast_details, set_operating_plan,
    end_operating_plan, back_in_service, add_package_task, remove_package_task, change_package,
)
from backend.routers.maintenance.visits import (
    get_visit, visit_history, defer_visit, skip_visit, put_visit_back, set_visit_settings, spread_first_dates,
    get_working_days, set_working_days, service_return,
)
from backend.routers.maintenance.plans import (
    list_plans, create_plan, plan_on, get_plan, update_plan, retire_plan, mark_plan_version,
    compare_plan_versions, list_plan_drafts, open_plan_draft, get_plan_draft, edit_plan_draft,
    look_at_plan_draft, preview_plan_draft, issue_plan_draft, withdraw_plan_draft,
)
from backend.routers.maintenance.calendar import get_calendar, get_work_ahead, set_trade_hours
from backend.routers.maintenance.stores import (
    stores, stores_run_out, stores_to_buy, visits_short, move_stock, set_stock_levels, list_part_orders,
    place_part_order, get_part_order, update_part_order, receive_part_order, undo_part_receipt, cancel_part_order,
    place_store, set_place_store, job_parts, set_job_store, plan_job_part,
)
from backend.routers.maintenance.photos import (
    add_photo, get_photo, delete_photo, link_photo, unlink_photo, move_photo, set_coordinates,
    clear_coordinates,
)
from backend.routers.maintenance.restore import (
    restore_position, retire_location, restore_location, retire_item, delete_item, undelete_item,
    restore_item, restore_task, restore_failure_mode, retire_part, restore_part, unlink_parts, retire_point,
    restore_point, restore_item_class, restore_condition, retire_manufacturer, restore_manufacturer,
    update_interface, reconnect, restore_group, update_document, restore_document, update_photo,
)
from backend.routers.maintenance.phone_upload import (
    create_photo_link, _link_or_none, _creator_may_write, _open_link, upload_page,
    open_document_link, _reserve, _by_link, _store_by_link, upload_by_link, answer_location,
)
from backend.routers.maintenance.work_requests import (
    already_reported, count_requests, decline_request, get_request, link_request, list_requests, make_request,
    my_requests, raise_request_job, reopen_request, scanned, send_request_photo,
)
from backend.routers.maintenance.approvals import (
    approval_settings, approval_history, add_approval_group, save_approval_group, remove_approval_group,
    add_approval_rule, save_approval_rule, remove_approval_rule, try_approval, set_stand_in, remove_stand_in,
    approvals_waiting, approvals_about, list_approvals, get_approval, answer_approval, withdraw_approval,
    ask_approval_again, retry_approved,
)

from backend.routers import maintenance_progression  # noqa: E402,F401  (adds its routes to the router)
