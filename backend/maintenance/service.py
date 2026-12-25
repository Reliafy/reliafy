"""The maintenance domain: what can be done to the plant, as events, and what
can be read back from the graph they build.

Positions are the jobs (the functional hierarchy, ``=``: functional locations,
SAP's FLOC); locations are places (``+``: the physical tree, Site > Area >
Room); items are the physical things. The two trees cut across each other (the
electrical system spans several areas; an area holds parts of several systems),
so a position can be *located* at a location. One that isn't inherits its
nearest ancestor's (a position inside an item: that item's position's), and a
child can say otherwise.

An item is *fitted* to a position (a Fitment: what job it does, from when to
when), and a fitted item is where its position is. An item that isn't fitted
(a spare in a store, one away at a repairer) is *placed* at a location (a
Placement); taken out of a position and not placed since, it was last at its
position's location. Work orders record what was done as actions, and the
fitments follow from the actions: nobody edits a fitment directly.

Each fitment is one row of life data: it ended in a failure, it was removed
on purpose (a suspension), or it is still fitted (right-censored today).

A task, and the work orders it raises, is on a subject (its ON edge): a position
(the job: the default, and every task from RCM; it stays with the slot and counts
again from each new item fitted), an item (it follows the serial number to another
position or into a store: certification, calibration, a rotable's overhaul; by use
it counts the item's own counter, else the use it had at the positions it was
fitted to) or a location (a round, an area inspection: by the calendar). Events
from before name only position_id, and every position's still does.

What kind of thing an item is (an *item class*: Rotating equipment > Pump >
Centrifugal) is a separate, optional tree from a position's class (its duty, which
pools life data): see "item classes" below. So is the manufacturer register, and
so is the register of conditions things are exposed to (Outdoor, Seawater, Zone 1),
which locations, positions and items pass down to what's in or under them: see
"conditions" below.

Dates are whole days, as ISO text (``"2026-10-13"``), in the workspace's time
zone (services/time_zones.py): "today" is the workspace's today, and a feed's
reading is dated by the day it falls on there. Unset, that's the server's zone
(UTC in production).
"""

from __future__ import annotations

import logging
import math  # noqa: F401
import re  # noqa: F401
import time
import unicodedata  # noqa: F401
from collections import Counter  # noqa: F401
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone  # noqa: F401
from typing import Any, Callable

from dateutil.relativedelta import relativedelta  # noqa: F401

from backend import config  # noqa: F401
from backend.maintenance.store import GraphStore, new_id  # noqa: F401
from backend.services import time_zones
from backend.maintenance import fmea, rcm_decisions  # noqa: F401
from backend.maintenance.rcm_decisions import norm_unit as _norm_unit  # noqa: F401
from backend.maintenance import how_often  # noqa: F401
from backend.maintenance import next_due as _next_due  # noqa: F401
from backend.maintenance.schedule import Cadence, Season  # noqa: F401
from backend.maintenance.signals import PROJECTORS as _SIGNAL_PROJECTORS  # noqa: F401
from backend.maintenance.products import PROJECTORS as _PRODUCT_PROJECTORS  # noqa: F401
from backend.maintenance.products import ProductOps
from backend.maintenance.bulk_setup import BulkSetupOps
from backend.maintenance.asset_search import AssetSearchOps
from backend.maintenance.products import is_sample as _is_sample_product  # noqa: F401
from backend.maintenance.progression import ProgressionOps
from backend.maintenance.signals import SignalOps
from backend.maintenance.tree_delete import PROJECTORS as _TREE_DELETE_PROJECTORS  # noqa: F401
from backend.maintenance.tree_delete import TreeDeleteOps
from backend.maintenance.design_apply import PROJECTORS as _DESIGN_APPLY_PROJECTORS  # noqa: F401
from backend.maintenance.design_apply import DesignApplyOps
from backend.maintenance.design_meters import DesignMeterOps
from backend.maintenance.rcm_delete import PROJECTORS as _RCM_DELETE_PROJECTORS  # noqa: F401
from backend.maintenance.rcm_delete import RcmDeleteOps
from backend.maintenance.position_models import PROJECTORS as _POSITION_MODEL_PROJECTORS  # noqa: F401
from backend.maintenance.position_models import PositionModelOps
from backend.maintenance.captures import PROJECTORS as _CAPTURE_PROJECTORS  # noqa: F401
from backend.maintenance import task_costs as _task_costs  # noqa: F401
from backend.maintenance.captures import CaptureOps
from backend.maintenance.work_requests import RequestOps
from backend.maintenance import restoration as _restoration
from backend.maintenance import supporting as _supporting
from backend.maintenance import failure_costs as _failure_costs
from backend.maintenance import responses as _responses
from backend.maintenance import restart as _restart
from backend.maintenance import meter_swap as _meter_swap
from backend.maintenance import restart_links as _restart_links
from backend.maintenance import restart_visits as _restart_visits
from backend.maintenance import task_season as _task_season
from backend.maintenance import decision_timing as _decision_timing
from backend.maintenance import assigned as _assigned, job_lines as _job_lines, report_plan as _report_plan, task_impact as _task_impact
from backend.maintenance import support_fit as _support_fit
from backend.maintenance import visit_costs as _visit_costs
from backend.maintenance import shutdowns as _shutdowns
from backend.maintenance import package_overlap as _package_overlap
from backend.maintenance import plan_dates as _plan_dates
from backend.maintenance import visit_moves as _visit_moves
from backend.maintenance import visits_meet as _visits_meet, visits_meet_work as _visits_meet_work
from backend.maintenance import (
    close_corrections as _close_corrections, close_events as _close_events, job_history as _job_history, who_did as _who_did,
)
from backend.maintenance import legal_results as _legal_results
from backend.maintenance import legal_work as _legal_work
from backend.maintenance import working_days as _working_days
from backend.maintenance import service_return as _service_return
from backend.maintenance import first_dates as _first_dates
from backend.maintenance import job_needs as _job_needs
from backend.maintenance import part_needs as _part_needs, part_orders as _part_orders
from backend.maintenance import part_returns as _part_returns, stock_places as _stock_places
from backend.maintenance import follow_ups as _follow_ups
from backend.maintenance import checklist_answers as _checklist_answers
from backend.maintenance import stops as _stops
from backend.maintenance import performance as _performance
from backend.maintenance import workspace_settings as _workspace_settings
from backend.maintenance.approvals import gate as _gate
from backend.maintenance.approvals.ops import ApprovalOps
from backend.maintenance import visit_lateness as _visit_lateness
from backend.maintenance import visits_owed as _visits_owed
from backend.maintenance import package_limits as _package_limits
from backend.maintenance import firm_limits as _firm_limits
from backend.maintenance import package_drafts as _package_drafts
from backend.maintenance.plan_drafts import PlanDraftOps
from backend.maintenance.plans import PlanOps
from backend.maintenance.work_calendar import CalendarOps
from backend.maintenance.failure_said import FailureSaidOps
from backend.maintenance.job_copy import JobCopyOps
from backend.maintenance.job_links import JobLinkOps
from backend.maintenance.job_sheets import JobSheetOps
from backend.maintenance.order_views import OrderViewOps
from backend.maintenance import operations as _operations
from backend.maintenance import purge as _purge  # noqa: F401
from backend.maintenance.core import errors as _errors
from backend.maintenance.core import limits as _limits
from backend.maintenance.core import free_caps as _free_caps

logger = logging.getLogger(__name__)

# Everything that lived at module level here before the split (Dec 2026), from its new home: the
# words, errors, limits and helpers in core/, the projectors in projectors/.
from backend.maintenance.core.terms import (  # noqa: F401
    _NO_TASKS, SCHEDULED_OUTCOMES, CALENDAR_UNITS, ACTION_KINDS, FINDINGS, WORK_ORDER_TYPES, OPEN_STATUSES,
    DONE_STATUSES, END_REASONS, TASK_SOURCES, REPORT_STATUSES, OPEN_REPORT_STATUSES, REPORT_STATUS_WORDS,
    NOT_FAILURE_STATUSES, counts_as_failure, REPORT_CONSEQUENCES, ROOT_CAUSE_CATEGORIES, VERIFICATION_RESULTS, ACTION_STATUSES,
    REPORT_SORTS,
)
from backend.maintenance.core.errors import (  # noqa: F401
    NotFound, Invalid, NeedsChoice, LimitReached, WORK_MANAGEMENT_OFF, WorkManagementOff, _open_work_why,
    work_management_on, work_orders_off, RateLimited, ReadOnly,
)
from backend.maintenance.core.limits import (  # noqa: F401
    SHORT_TEXT, LONG_TEXT, MAX_NOTES, BASIS_TEXT, FUNCTION_NOTES, WORKING_LINE, DECISION_LINE, BASIS_PREVIEW,
    NOTE_HISTORY, _LONG_FIELDS, MAX_COPY_NODES, MAX_LOCATION_POSITIONS, MAX_LIST, MAX_CAUSES, MAX_POSITIONS,
    MAX_ITEMS, MAX_TASKS, MAX_PHOTOS, MAX_PART_LISTINGS, MAX_PARTS_EACH, MAX_EVENTS, MAX_READINGS_PER_DAY,
    WRITES_PER_MINUTE, MAX_ITEM_CLASSES, MAX_CLASS_DEPTH, MAX_CLASS_ATTRIBUTES, MAX_CHOICE_OPTIONS,
    MAX_MANUFACTURERS, MAX_ALIASES, MAX_CONDITIONS, MAX_CONDITION_DEPTH, MAX_CONDITIONS_EACH, MAX_REPORTS,
    MAX_ACTIONS_PER_REPORT, MAX_WHYS, MAX_REPORT_LIST, MAX_AMOUNT, MAX_CALENDAR_DAYS, MAX_USE_INTERVAL,
    _DAYS_PER, EARLIEST_DAY, LATEST_DAY,
)
from backend.maintenance.core.helpers import (  # noqa: F401
    _server_today, _utc_now, _day, _SHORTEN, _too_long, _text, _notes_text, merged_notes, mode_notes, _joined,
    MAX_STANDARDS, STANDARD_COMPARATORS, _SPLIT_STANDARD, propose_split, _same_key, shortened, _basis_text,
    _MD_RULE, _MD_LEAD, _MD_LINK, _MD_MARKS, basis_preview, derived_title, _with_first, _number, _interval,
    _check_k, _list, _dicts, _flat_events, _walk_down, _PRODUCT_MARKS, _product_marks, _blank_status,
    _add_status,
)
from backend.maintenance.core.dates_costs import _precision as _precision
from backend.maintenance.core.dates_costs import (  # noqa: F401
    DATE_PRECISIONS, ESTIMATE_MONTHS, UNKNOWN, FIT_DATE_NEEDED, fitted_words, unknown_fit_note, _WEEKDAY_NAMES,
    _MONTHS, dated, date_range, date_text, _dated_value, critical_text, _check_order, _dated_view, _currency,
    _cost_value, WARRANTY_FIELDS, _flag_value, _warranty_value, warranty_view, DOCUMENT_KINDS, MAX_DOCUMENTS,
    MAX_DOCUMENTS_EACH, MAX_BASIS_DOCUMENTS, MAX_STORED_DOCUMENTS, MAX_URL, _url, add_interval, _norm_text,
    _same_text, _end_reason, _unit, _checklist, _key, _COMPANY_FORMS, maker_keys,
)
from backend.maintenance.core.cadence import (  # noqa: F401
    CONTINUOUS_TEXT, meter_words, rate_text, reading_moment, meter_usage, _meter_map, HourCadence,
)
from backend.maintenance.core.rcm_links import (  # noqa: F401
    _rcm_root, _rcm_counts, _rcm_below, _rcm_covered, _rcm_chain, _rcm_rollup, _shares, _rcm_place,
    _rcm_ancestry, _rcm_end, _rcm_links,
)
from backend.maintenance.core.measurements import (  # noqa: F401
    USAGE_UNITS, POINT_KINDS, POINT_SOURCES, READING_PRECISIONS, _TIME_RE, CLOCK_TOLERANCE, _future_reading,
    _reading_time, _rkey, _moment, _elapsed_days, _when, _is_calendar, _manual_readings, _readings, _reading_at,
    _rate, _estimate_reading, _reread_tasks, _on_event_only, _short_day, _subject, _use_unit, _counter_on,
    _use_chain, _use_counter_at, _task_point, _item_usage, _renew_task,
)
from backend.maintenance.projectors.positions import (  # noqa: F401
    _position_created, _position_never_fails_set, _position_updated, _location_created, _item_created,
)
from backend.maintenance.projectors.notes import (  # noqa: F401
    _note_entry, _patch_noted, _note_appended, _patch, _flag, _unflag, _interface_updated, _coordinates_cleared,
    _part_supersession_cleared, _parts_not_interchangeable, _fitment_corrected, _work_order_cancelled,
    _item_placed, _item_fitted, _item_removed, _fitment_found_failed, _task_overdue_carried, _fitment_added,
    _failure_mode_added, _failure_mode_merged,
)
from backend.maintenance.projectors.rcm import (  # noqa: F401
    _function_added, _function_updated, _functional_failure_added, _functional_failure_updated, _notes_set,
    _function_working_merged, _failure_mode_decision_notes_merged, _STANDARD_FIELDS, _standard_added,
    _standard_removed, _standard_moved, _failure_mode_assigned, _failure_mode_placed, _functional_failure_linked,
    _functional_failure_unlinked, _links_note, _tasks_unlinked_note,
)
from backend.maintenance.projectors.rcm_moves import (  # noqa: F401
    _on_position, _task_on, _task_changes, _function_moved, _failure_mode_moved, _task_moved, _work_order_moved,
    _point_moved, _functional_failure_moved,
)
from backend.maintenance.projectors.tasks import (  # noqa: F401
    _ANALYSIS, _TASK_EXTRAS, _subject_id, _task_added, _task_rescheduled, _first_due, _operating_plan_set,
    _operating_plan_ended, _task_rule_set, SHUTDOWN_LOOKAHEAD_DAYS, _rule_due, _task_updated,
    _failure_mode_outcomes_set, _task_linked, _task_unlinked, _task_trigger_set, _task_resources_set,
    _position_event_logged, _work_order_opened, _point_added, _reading_added, _timed, _taken_at, _reading_voided,
    _reading_corrected, _work_order_status, _work_order_entry, _work_order_check, _action_recorded,
    _work_order_closed,
)
from backend.maintenance.projectors.packages import (  # noqa: F401
    _package_created, _package_task_added, _package_task_removed, _package_paused, _package_resumed,
    _out_of_service, _back_in_service, _package_lines, _line_record, _work_order_package_opened,
    _work_order_package_lines_added, _work_order_task_released, _work_order_line_marked,
)
from backend.maintenance.projectors.records import (  # noqa: F401
    _photo_added, _photo_removed, _photo_linked, _photo_unlinked, _coordinates_set, class_id, _class_upsert,
    _class_costs_set, _class_updated, _document_added, _document_uploaded, _class_model_fitted, _proposal_made,
    _proposal_decided, _interface_added, _group_created, _group_member, _duty_changed, _group_standby_set,
    stock_id, PART_STOCKING, _stocking_fields, _part_created, _part_superseded, _parts_interchangeable,
    _stock_adjusted, _consumable_used, _stock_counted, _stock_reorder_set, _position_part_listed,
)
from backend.maintenance.projectors.classes_conditions import (  # noqa: F401
    _item_class_created, _link, _manufacturer_created, _manufacturer_merged, _condition_created,
    _condition_applied, _condition_removed,
)
from backend.maintenance.projectors.structure import (  # noqa: F401
    MAX_COMPONENTS_EACH, MAX_STRUCTURE_LEVELS, MAX_PART_LEVELS, MAX_TREE_NODES, DEFAULT_PART_LEVELS,
    part_levels_id, part_levels_node, _part_levels_set, _component_added, _component_updated, _component_removed,
    _ref_labels, structure_path, structure_heights,
)
from backend.maintenance.projectors.failure_reports import (  # noqa: F401
    _REPORT_ITEM_FIELDS, _REPORT_FIELDS, _ACTION_FIELDS, _report_history, _report_line, _repoint,
    _failure_report_filed, _failure_report_updated, _failure_report_status, _failure_report_no_fault_found,
    _failure_report_investigated, _failure_report_action_added, _failure_report_action_updated,
    _failure_report_verified,
)
from backend.maintenance.projectors.registry import (  # noqa: F401
    op_node_id, _op_applied, PROJECTORS,
)


# The class body, one mixin per area (ops/).
from backend.maintenance.imports.profiles import ImportProfileOps
from backend.maintenance.ops.positions import PositionOps
from backend.maintenance.ops.items import ItemOps
from backend.maintenance.ops.failure_modes import FailureModeOps
from backend.maintenance.ops.rcm import RcmOps
from backend.maintenance.ops.rcm_tasks import RcmTaskOps
from backend.maintenance.ops.task_use import TaskUseOps
from backend.maintenance.ops.tasks import TaskOps
from backend.maintenance.ops.parts import PartOps
from backend.maintenance.ops.structure import StructureOps
from backend.maintenance.ops.measurements import MeasurementOps
from backend.maintenance.ops.work_orders import WorkOrderOps
from backend.maintenance.ops.corrections import CorrectionOps
from backend.maintenance.ops.packages import PackageOps
from backend.maintenance.ops.package_visits import PackageVisitOps
from backend.maintenance.ops.package_proposals import PackageProposalOps
from backend.maintenance.ops.operating_plans import OperatingPlanOps
from backend.maintenance.ops.task_resources import TaskResourceOps
from backend.maintenance.ops.item_classes import ItemClassOps
from backend.maintenance.ops.conditions import ConditionOps
from backend.maintenance.ops.consumables import ConsumableOps
from backend.maintenance.ops.loop import LoopOps
from backend.maintenance.ops.interfaces import InterfaceOps
from backend.maintenance.ops.documents import DocumentOps
from backend.maintenance.ops.reading import ReadingOps
from backend.maintenance.ops.failure_reports import FailureReportOps
from backend.maintenance.ops.failure_report_reads import FailureReportReadOps
from backend.maintenance.ops.report_handover import ReportHandoverOps


# ---- the domain ------------------------------------------------------------------


class Maintenance(PositionOps, ItemOps, FailureModeOps, RcmOps, RcmTaskOps, TaskUseOps, TaskOps, PartOps,
                  StructureOps, MeasurementOps, WorkOrderOps, CorrectionOps, PackageOps, PackageVisitOps,
                  PackageProposalOps, OperatingPlanOps, TaskResourceOps, ItemClassOps, ConditionOps, ConsumableOps,
                  LoopOps, InterfaceOps, DocumentOps, ReadingOps, FailureReportOps, FailureReportReadOps, ReportHandoverOps,
                  SignalOps, ProgressionOps, ProductOps, DesignApplyOps, DesignMeterOps, TreeDeleteOps, RcmDeleteOps,
                  PositionModelOps, CaptureOps, RequestOps,
                  AssetSearchOps, _restoration.RestorationOps, _supporting.SupportOps, _shutdowns.ShutdownOps,
                  _operations.OperationsOps, _failure_costs.FailureCostOps, _visit_costs.VisitCostOps, _package_overlap.PackageOverlapOps,
                  _visit_lateness.VisitLatenessOps, _visits_owed.VisitsOwedOps, _package_limits.PackageLimitOps,
                  _firm_limits.FirmLimitOps, _package_drafts.PackageDraftOps,
                  _responses.ResponseOps, _restart.RestartOps, _restart_links.RestartLinkOps,
                  _restart_visits.RestartVisitOps, _meter_swap.MeterSwapOps, _support_fit.SupportFitOps, BulkSetupOps,
                  _task_season.TaskSeasonOps, _plan_dates.PlanDateOps, _visit_moves.VisitMoveOps,
                  _visits_meet.VisitsMeetOps, _visits_meet_work.VisitsMeetWorkOps,
                  _working_days.WorkingDaysOps, _service_return.ServiceReturnOps, _first_dates.FirstDatesOps,
                  _job_needs.JobNeedsOps, _part_returns.PartReturnOps, _follow_ups.FollowUpOps,
                  _checklist_answers.ChecklistAnswerOps, _stops.StopOps, _performance.PerformanceOps,
                  _stock_places.StockPlaceOps, _part_orders.PartOrderOps, _part_needs.PartNeedOps,
                  _workspace_settings.WorkspaceSettingsOps, ImportProfileOps, _decision_timing.DecisionTimingOps,
                  _job_lines.JobLineOps, _assigned.AssignedOps, _task_impact.TaskImpactOps, _report_plan.ReportPlanOps,
                  PlanDraftOps, PlanOps, CalendarOps, JobCopyOps, JobLinkOps, JobSheetOps, OrderViewOps, FailureSaidOps,
                  _who_did.WhoDidOps, _close_events.CloseEventOps, _close_corrections.CloseCorrectionOps,
                  _job_history.JobHistoryOps, _legal_results.LegalResultOps, _legal_work.LegalWorkOps,
                  ApprovalOps):
    """One organisation's maintenance graph, acted on by one person."""

    def __init__(self, store: GraphStore, org: str, actor: str | None = None, limited: bool = True,
                 time_zone: str | None = None, as_of: str | None = None):
        self.s = store
        # The day a change was made, when that isn't now: one queued on a device with
        # no signal and sent later (sync.py). It is "today" for what the change
        # records; "in the future" is still judged by the clock (latest_day).
        self.as_of = as_of
        self.org = org
        self.actor = actor
        # The workspace's time zone (an IANA name, or None: the server's): "today"
        # and the days feed readings fall on follow it.
        self.time_zone = time_zones.zone_name(time_zone)
        self.tz = time_zones.zone(self.time_zone)
        # The daily run isn't limited: it writes for every organisation.
        self.limited = limited
        self._checked = False
        # Where positions are and locations' paths, worked out once per read
        # (cleared by every change).
        self._memo: dict = {}
        # The lists kept past a change that didn't write what they're made from (_until_written).
        self._kept_lists: dict[str, tuple] = {}
        self._tried_links: dict[str, dict] = {}  # package links being previewed (visits_meet_work.py)
        self._gate_state()  # where its changes stand with the team's approval rules (approvals/gate.py)

    def today(self) -> str:
        """Today's date in the workspace's time zone, as ISO text (the day the change
        was made, for one sent later: ``as_of``)."""
        return self.as_of or time_zones.today(self.time_zone).isoformat()

    # What the whole-register reads (the Assets list, the items of your products) ask of
    # every position, item and task: read once, in bulk (_read_in_bulk).
    # A task by use reads its counter and its readings, and the operating plans of the
    # positions on its way up; one in a package reads the package's layers, visits and place.
    BULK_LABELS = ("Position", "Item", "Location", "Fitment", "Placement", "Task", "WorkOrder", "FailureMode",
                   "Proposal", "MeasurementPoint", "Reading", "OperatingPlan", "WorkPackage")
    BULK_TYPES = ("PART_OF", "LOCATED_AT", "AT", "IN", "ON", "FOR", "MITIGATES", "ABOUT", "OF", "RUNS_TO",
                  "LAYERED_ON", "RAISED_FROM", "PLANNED_FOR")

    @contextmanager
    def _read_in_bulk(self, labels=BULK_LABELS, types=BULK_TYPES):
        """Within it, the store's node, out and inn answer from one bulk read of these
        labels and edge types (bulk_view.py): the same answers, in a fixed number of
        store queries instead of several per row. For reads only. Only on a store whose
        every query is a round trip (bulk_reads: Neo4j); on SQLite in the process a
        query costs microseconds, and reading row by row is quicker than reading it all
        (measured on tst, Dec 2026)."""
        from backend.maintenance.bulk_view import BulkView

        real = self.s
        if isinstance(real, BulkView) or not getattr(real, "bulk_reads", False):
            yield
            return
        self.s = BulkView(real, self.org, labels, types)
        try:
            yield
        finally:
            self.s = real

    def latest_day(self) -> str:
        """The latest day a change may carry: the workspace's day CLOCK_TOLERANCE from now,
        so a clock a few minutes fast isn't "in the future" just before midnight."""
        return time_zones.day_of(time_zones.now() + CLOCK_TOLERANCE, self.tz)

    def check_limits(self) -> None:
        """Before a change: refuse when the organisation has started too many
        changes this minute, or holds MAX_EVENTS events. Counted per change
        (one request, one tool call), not per event, so a large import is one.
        Refused outright for someone who may only read the workspace."""
        if self.may_still is None:  # else each event is looked at as it's written
            self._may_write()
        self._checked = True
        if not self.limited:
            return
        now = time.monotonic()
        window = self.s.write_windows.get(self.org)
        if window is None or now - window[0] >= 60:
            window = self.s.write_windows[self.org] = [now, 0]
        if window[1] >= _limits.WRITES_PER_MINUTE:
            raise RateLimited(f"Too many changes in the last minute (at most {_limits.WRITES_PER_MINUTE}). "
                              "Wait a moment and try again.")
        window[1] += 1
        if self.s.event_count(self.org) >= _limits.MAX_EVENTS:
            raise LimitReached(f"This maintenance workspace has reached its limit of {_limits.MAX_EVENTS:,} recorded changes.")

    # A Free account's storage caps on the tree and failure reports ({kind: cap}),
    # set by the routes (runtime.py); None: no caps (core/free_caps.py).
    free_caps: dict | None = None
    # Off for an account that may use the tree and failure reports but not the rest of
    # Maintenance (access.tree_allowed): reads leave out links to work orders.
    cmms: bool = True

    # (message, code) for someone who may read the workspace and not change it (access.py
    # Access.read_only); None: they may. Every way in refuses their changes itself, with the
    # reason: this is what stops one that forgot to.
    read_only: tuple[str, str] | None = None
    # What they may write all the same: ``may(m, event type, payload)``, set only by the routes that make a
    # request (work_requests.reporter_may). Everything else stays refused, wherever it's tried from.
    may_still: Callable[[Maintenance, str, dict], bool] | None = None

    def _may_write(self, type: str = "", payload: dict | None = None) -> None:
        if self.read_only is not None and not (type and self.may_still and self.may_still(self, type, payload)):
            raise _errors.ReadOnly(*self.read_only)

    def _quota(self, label: str, limit: int, adding: int = 1, what: str = "") -> None:
        if self.limited and self.s.count(self.org, label) + adding > limit:
            raise LimitReached(f"This maintenance workspace can hold at most {limit:,} {what or label.lower() + 's'}.")
        _free_caps.check(self, label, adding)

    def _emit(self, type: str, payload: dict) -> None:
        self._may_write(type, payload)
        if not self._checked:
            self.check_limits()
        _gate.check(self, type, payload)
        # Which packages link to which: read for every job raised, and changed by none of these.
        links = self._memo.get("overlap_index") if type.startswith(("work_order.", "visit.", "schedule.")) else None
        self._memo.clear()
        if links is not None:
            self._memo["overlap_index"] = links
        # An Apply to built items (design_apply.py) tags every event it writes with its apply_id.
        tag = getattr(self, "_event_tag", None)
        if type in _who_did.SIGNED:  # who did it goes with it, for whoever reads the job (who_did.py)
            payload = {**self._by_whom(), **payload}
        self.s.apply(self.org, type, {**payload, **tag} if tag else payload, self.actor)

    def _until_written(self, name: str, made_from: tuple[str, ...], work_out: Callable[[], Any]) -> Any:
        """A list over the whole workspace, worked out again only once a node of one of these labels, or an
        edge of one of these types, has been written (marks.py): the rest of ``_memo`` is forgotten at every
        event. ``made_from`` has to name everything it reads. Nobody may change what it answers."""
        found = self._memo.get(name)
        if found is None:
            marks, day = self.s.marks, self.today()
            now = (self.s, day, marks.of(made_from)) if marks is not None else None
            kept = self._kept_lists.get(name)
            if now is not None and kept is not None and kept[0] == now:
                found = kept[1]
            else:
                found = work_out()
                if now is not None:
                    self._kept_lists[name] = (now, found)
            self._memo[name] = found
        return found

    def _get(self, id: str, label: str) -> dict:
        node = self.s.node(self.org, id, label)
        if node is None:
            raise NotFound(f"{label} {id}")
        return node


def summary(m: Maintenance) -> dict:
    """Counts for the home page."""
    return {
        "positions": sum(1 for p in m.s.nodes(m.org, "Position") if not p.get("retired")),
        "locations": sum(1 for x in m.s.nodes(m.org, "Location") if not x.get("retired")),
        "items": sum(1 for x in m.s.nodes(m.org, "Item") if not x.get("retired")),
        "open_work_orders": sum(1 for w in m.s.nodes(m.org, "WorkOrder") if w["status"] in OPEN_STATUSES)
        if work_management_on(m) else 0,
        "low_stock": sum(1 for st in m.s.nodes(m.org, "Stock")
                         if st.get("reorder_point") is not None and st["quantity"] <= st["reorder_point"]),
        "critical_short": len(m.critical_spares_short()),
        "tasks": len(m.s.nodes(m.org, "Task")),
    }


# 2: meters and condition points became measurement points
# 3: nodes and edges keyed by (org, id); position class ids include the org
# 4: cancelling or closing a work order no longer replaces its notes (the reason and
#    closing notes are their own fields); note history; tasks re-read a corrected counter
# 5: the fields the earlier RCM studies left on functions, functional failures, failure
#    modes and tasks (study_id, rcm_*_id) are no longer projected; old events still
#    carry them and are read as before
# 6: a failure report's corrective actions keep who marked them done or dropped, and
#    when (ended), from the events they already had
# 7: a work package keeps the day its timing last changed (timing_changed) and when each task
#    joined it (joined), from the events it already had: which passed visits are owed
# 8: a work package keeps the windows (tolerance) and seasons it had before, and until when (windows),
#    from the events it already had: whether a visit was on time goes by the window it had then
# 9: a task keeps the last done somebody gave it (last_done_given), from the events it already had, so
#    one on the day its part was fitted isn't taken for the fitting's doing

PROJECTION_VERSION = 9
