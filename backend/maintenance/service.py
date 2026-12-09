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
from collections import Counter
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone  # noqa: F401

from dateutil.relativedelta import relativedelta  # noqa: F401

from backend import config
from backend.maintenance.store import GraphStore, new_id
from backend.services import time_zones
from backend.maintenance import fmea, rcm_decisions  # noqa: F401
from backend.maintenance.rcm_decisions import norm_unit as _norm_unit
from backend.maintenance import how_often
from backend.maintenance import next_due as _next_due
from backend.maintenance.schedule import Cadence, Season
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
from backend.maintenance.rcm_delete import PROJECTORS as _RCM_DELETE_PROJECTORS  # noqa: F401
from backend.maintenance.rcm_delete import RcmDeleteOps
from backend.maintenance.position_models import PROJECTORS as _POSITION_MODEL_PROJECTORS  # noqa: F401
from backend.maintenance.position_models import PositionModelOps
from backend.maintenance.captures import PROJECTORS as _CAPTURE_PROJECTORS  # noqa: F401
from backend.maintenance import task_costs as _task_costs
from backend.maintenance.captures import CaptureOps
from backend.maintenance import restoration as _restoration
from backend.maintenance import supporting as _supporting
from backend.maintenance import failure_costs as _failure_costs
from backend.maintenance import responses as _responses
from backend.maintenance import restart as _restart
from backend.maintenance import task_season as _task_season
from backend.maintenance import support_fit as _support_fit
from backend.maintenance import visit_costs as _visit_costs
from backend.maintenance import shutdowns as _shutdowns
from backend.maintenance import operations as _operations
from backend.maintenance import purge as _purge  # noqa: F401

logger = logging.getLogger(__name__)

# Everything that lived at module level here before the split (Dec 2026), from its new home: the
# words, errors, limits and helpers in core/, the projectors in projectors/.
from backend.maintenance.core.terms import (  # noqa: F401
    _NO_TASKS, SCHEDULED_OUTCOMES, CALENDAR_UNITS, ACTION_KINDS, FINDINGS, WORK_ORDER_TYPES, OPEN_STATUSES,
    DONE_STATUSES, END_REASONS, TASK_SOURCES, REPORT_STATUSES, OPEN_REPORT_STATUSES, REPORT_STATUS_WORDS,
    NOT_FAILURE_STATUSES, REPORT_CONSEQUENCES, ROOT_CAUSE_CATEGORIES, VERIFICATION_RESULTS, ACTION_STATUSES,
    REPORT_SORTS,
)
from backend.maintenance.core.errors import (  # noqa: F401
    NotFound, Invalid, NeedsChoice, LimitReached, WORK_MANAGEMENT_OFF, WorkManagementOff, _open_work_why,
    work_management_on, RateLimited,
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


# ---- the domain ------------------------------------------------------------------


class Maintenance(PositionOps, ItemOps, FailureModeOps, RcmOps, RcmTaskOps, TaskUseOps, TaskOps, PartOps,
                  StructureOps, MeasurementOps, WorkOrderOps, CorrectionOps, SignalOps, ProgressionOps, ProductOps,
                  TreeDeleteOps, RcmDeleteOps, PositionModelOps, CaptureOps, AssetSearchOps,
                  _restoration.RestorationOps, _supporting.SupportOps, _shutdowns.ShutdownOps,
                  _operations.OperationsOps, _failure_costs.FailureCostOps, _visit_costs.VisitCostOps,
                  _responses.ResponseOps, _restart.RestartOps, _support_fit.SupportFitOps, BulkSetupOps,
                  _task_season.TaskSeasonOps):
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

    def today(self) -> str:
        """Today's date in the workspace's time zone, as ISO text (the day the change
        was made, for one sent later: ``as_of``)."""
        return self.as_of or time_zones.today(self.time_zone).isoformat()

    # What the whole-register reads (the Assets list, the items of your products) ask of
    # every position, item and task: read once, in bulk (_read_in_bulk).
    # A task by use reads its counter and its readings, and the operating plans of the
    # positions on its way up; one in a package reads the package's layers and visits.
    BULK_LABELS = ("Position", "Item", "Location", "Fitment", "Placement", "Task", "WorkOrder", "FailureMode",
                   "Proposal", "MeasurementPoint", "Reading", "OperatingPlan", "WorkPackage")
    BULK_TYPES = ("PART_OF", "LOCATED_AT", "AT", "IN", "ON", "FOR", "MITIGATES", "ABOUT", "OF", "RUNS_TO",
                  "LAYERED_ON", "RAISED_FROM")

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
        (one request, one tool call), not per event, so a large import is one."""
        self._checked = True
        if not self.limited:
            return
        now = time.monotonic()
        window = self.s.write_windows.get(self.org)
        if window is None or now - window[0] >= 60:
            window = self.s.write_windows[self.org] = [now, 0]
        if window[1] >= WRITES_PER_MINUTE:
            raise RateLimited(f"Too many changes in the last minute (at most {WRITES_PER_MINUTE}). "
                              "Wait a moment and try again.")
        window[1] += 1
        if self.s.event_count(self.org) >= MAX_EVENTS:
            raise LimitReached(f"This maintenance workspace has reached its limit of {MAX_EVENTS:,} recorded changes.")

    def _quota(self, label: str, limit: int, adding: int = 1, what: str = "") -> None:
        if self.limited and self.s.count(self.org, label) + adding > limit:
            raise LimitReached(f"This maintenance workspace can hold at most {limit:,} {what or label.lower() + 's'}.")

    def _emit(self, type: str, payload: dict) -> None:
        if not self._checked:
            self.check_limits()
        self._memo.clear()
        self.s.apply(self.org, type, payload, self.actor)

    def _get(self, id: str, label: str) -> dict:
        node = self.s.node(self.org, id, label)
        if node is None:
            raise NotFound(f"{label} {id}")
        return node

    # ---- work packages ----------------------------------------------------------------
    # A work package bundles tasks done together on one visit, on a position or a
    # location, and raises one work order per visit. Its visits are on fixed dates
    # (its cadence from its anchor: every Saturday, the first Saturday of the month; a
    # missed visit isn't made up) or counted from the last visit (the close date plus
    # the interval). A member task is due on the package's visits by its visit rule
    # (every visit, or the first and every Nth after), not on its own interval: that
    # stays for tasks outside a package. A layer (a package on another) visits on some
    # of its parent's visits and its tasks join the same work order. A task on a visit
    # may cover others (suppresses): they're left off that visit, not done, and not
    # overdue because of it. A task not done at close is owed from that visit: it goes
    # on the next work order. Only one work order is open per package: tasks coming due
    # on later visits while it's open are added to it as lines. Tolerance: a visit is on
    # time until its date plus the tolerance in days (hours are kept, not yet enforced).

    PACKAGE_TIMINGS = ("fixed", "from_last_visit")
    VISIT_RULES = ("every", "nth")
    TOLERANCE_UNITS = ("days", "hours")
    MAX_PACKAGES = 5_000
    MAX_PACKAGE_TASKS = 200  # in one package (its layers have their own)
    MAX_LAYER_DEPTH = 3  # layers on layers below a top package
    _LOOKAHEAD_VISITS = 60  # visits read ahead for members' next due dates
    _LOOKAHEAD_DAYS = 400
    _CHECK_LAYER_DATES = 24  # a layer's next dates checked against its parent's
    _NO_HOURS_LAYERS = ("Layers go on calendar packages. On a package by operating hours, put a longer task on every "
                        "Nth visit instead (visit_rule nth: every_nth 2 puts a 100 h task on every second 50 h "
                        "service).")

    def _live_package(self, package_id) -> dict:
        pkg = self._get(str(package_id or ""), "WorkPackage")
        if pkg.get("retired"):
            raise Invalid(f"{pkg['name']} has been retired: restore it first (maintenance packages.restore).")
        return pkg

    def _package_parent(self, package_id: str) -> dict | None:
        found = self.s.out(self.org, package_id, "LAYERED_ON")
        return found[0] if found else None

    def _package_chain(self, pkg: dict) -> list[dict]:
        """The package and those it's layered on: itself first, its top package last."""
        chain, seen = [pkg], {pkg["id"]}
        parent = self._package_parent(pkg["id"])
        while parent and parent["id"] not in seen:
            seen.add(parent["id"])
            chain.append(parent)
            parent = self._package_parent(parent["id"])
        return chain

    def _package_layers(self, package_id: str) -> list[dict]:
        return sorted((x for x in self.s.inn(self.org, package_id, "LAYERED_ON")
                       if x["label"] == "WorkPackage" and not x.get("retired")),
                      key=lambda x: (x["name"].lower(), x["id"]))

    def _package_tree(self, root: dict, active_only: bool = False) -> list[dict]:
        """A top package and its live layers (and theirs), top first; active_only: not
        the paused ones (nor what's layered on them)."""
        out, queue, seen = [], [root], set()
        while queue:
            pkg = queue.pop(0)
            if pkg["id"] in seen or (active_only and self._pause_now(pkg)):
                continue
            seen.add(pkg["id"])
            out.append(pkg)
            queue += self._package_layers(pkg["id"])
        return out

    def _package_made_on(self, pkg: dict) -> dict | None:
        """The position or location a package (its top package) was made on: the edge its
        create wrote. Its hours counter and a shutdown's outage go by this; where it lives is
        _package_subject."""
        root = self._package_chain(pkg)[-1]
        found = self.s.out(self.org, root["id"], "PLANNED_FOR") or self.s.out(self.org, root["id"], "PLANNED_AT")
        return found[0] if found else None

    def _package_subject(self, pkg: dict) -> dict | None:
        """Where a package lives (Derryn, 22 Nov 2026: "at the lowest point in the tree that all
        the tasks meet"). A package made on a position lives at the deepest position that every
        live task in it (and its layers) is on or inside, worked out on read, so a task added or
        taken out moves it; none yet: where it was made. A package on a location stays there.
        Its tasks are all on one asset (_package_task), so the meeting point is inside it."""
        made = self._package_made_on(pkg)
        if made is None or made["label"] != "Position":
            return made
        root = self._package_chain(pkg)[-1]
        memo = self._memo.setdefault("package_home", {})
        if root["id"] in memo:
            return memo[root["id"]]
        common = None
        for p in self._package_tree(root):
            for member in p.get("members") or []:
                task = self.s.node(self.org, member["task_id"], "Task")
                on = task and not task.get("retired") and _subject(self.s, self.org, task)
                if not on or on["label"] != "Position":
                    continue
                path = [*reversed(self._ancestor_ids(on["id"])), on["id"]]
                if common is None:
                    common = path
                    continue
                i = 0
                while i < len(common) and i < len(path) and common[i] == path[i]:
                    i += 1
                common = common[:i]
        home = self.s.node(self.org, common[-1]) if common else made
        memo[root["id"]] = home or made
        return memo[root["id"]]

    def _asset_top(self, position_id: str) -> str:
        """The top of the position tree a position is in: its asset (the tree the Explorer
        opens on its own)."""
        up = self._ancestor_ids(position_id)
        return up[-1] if up else position_id

    def _package_status(self, chain: list[dict]) -> str:
        """active, paused (it or a package it's layered on, now) or retired."""
        if chain[0].get("retired"):
            return "retired"
        return "paused" if any(self._pause_now(x) or x.get("retired") for x in chain) else "active"

    def _pause_now(self, pkg: dict, day: str | None = None) -> dict | None:
        """The package's pause on ``day`` (today): None once its return date has come,
        when it's back by itself."""
        if not pkg.get("paused"):
            return None
        day = day or self.today()
        if pkg.get("paused_until") and day >= pkg["paused_until"]:
            return None
        return {"on": pkg.get("paused_on"), "until": pkg.get("paused_until"), "reason": pkg.get("paused_reason", ""),
                "by": pkg.get("paused_by")}

    @staticmethod
    def _pause_spans(pkg: dict) -> list[tuple[str, str | None, bool]]:
        """Each pause: (first day, the day it ended (its return date or the resume,
        whichever came first; None while open-ended), whether its first visit back is full)."""
        out = []
        for x in pkg.get("pauses") or []:
            ends = [e for e in (x.get("until"), x.get("ended")) if e]
            out.append((x["on"], min(ends) if ends else None, x.get("full_visit", True)))
        return out

    @staticmethod
    def _season(pkg: dict) -> Season | None:
        season = pkg.get("season")
        if not season:
            return None
        return Season(months=season.get("months"), start=season.get("start"), end=season.get("end"))

    def _in_season(self, pkg: dict, day: str) -> bool:
        season = self._season(pkg)
        return season is None or season.includes(day)

    def _season_arg(self, value) -> dict | None:
        """A season from a request: {months: [4, ..., 10]} or {start: 'MM-DD', end: 'MM-DD'};
        {} or null: all year."""
        if value in (None, "", {}):
            return None
        if not isinstance(value, dict):
            raise Invalid("season is {months: [month numbers]} or {start: 'MM-DD', end: 'MM-DD'}.")
        try:
            season = Season(months=value.get("months"), start=value.get("start"), end=value.get("end"))
        except (TypeError, ValueError) as err:
            raise Invalid(str(err)) from None
        return {"months": list(season.months)} if season.months else {"start": season.start, "end": season.end}

    def _out_of_service_on(self, node_id: str | None, day: str) -> dict | None:
        """The out-of-service entry that holds a position or an item (or the position or
        item it's inside) on ``day``: from its first day to the day before its return."""
        seen: set = set()
        while node_id and node_id not in seen:
            seen.add(node_id)
            node = self.s.node(self.org, node_id)
            if node is None:
                return None
            entry = node.get("out_of_service")
            if entry and entry["from"] <= day and not (entry.get("until") and day >= entry["until"]):
                return {**entry, "id": node["id"], "name": node.get("name", "")}
            parent = self._parent(node_id) if node["label"] in ("Position", "Item") else None
            node_id = parent and parent["id"]
        return None

    def _cadence(self, pkg: dict):
        """A package's dates: a ``Cadence`` on the calendar, or an ``HourCadence`` (a package
        by operating hours), the same per read."""
        if pkg.get("unit") == "hours":
            memo = self._memo.setdefault("hour_cadence", {})
            key = (pkg["id"], pkg["every"], pkg["anchor"], repr(pkg.get("hours")), self.today())
            if key not in memo:
                memo[key] = HourCadence(self, pkg)
            return memo[key]
        return self._calendar_cadence(pkg)

    @staticmethod
    def _calendar_cadence(pkg: dict) -> Cadence:
        pattern = pkg.get("pattern") or {}
        return Cadence(pkg["every"], pkg["unit"], pkg["anchor"], weekday=pattern.get("weekday"),
                       nth=pattern.get("nth"), day=pattern.get("day"), month=pattern.get("month"))

    @staticmethod
    def _tolerance_days(pkg: dict) -> int:
        """The days after a visit's date it's still on time (a tolerance in hours isn't
        enforced yet: none)."""
        tol = pkg.get("tolerance") or {}
        return int(tol.get("amount") or 0) if tol.get("unit", "days") == "days" else 0

    def _package_index(self) -> dict:
        """Each task in a package that isn't retired: {task_id: {package, root, member,
        active}}; active when neither it nor a package it's layered on is paused."""
        memo = self._memo.get("package_index")
        if memo is not None:
            return memo
        out = {}
        for pkg in self.s.nodes(self.org, "WorkPackage"):
            if pkg.get("retired"):
                continue
            chain = self._package_chain(pkg)
            status = self._package_status(chain)
            for member in pkg.get("members") or []:
                out[member["task_id"]] = {"package": pkg, "root": chain[-1], "member": member,
                                          "active": status == "active", "held": status == "paused"}
        self._memo["package_index"] = out
        return out

    @staticmethod
    def _owed(task: dict) -> bool:
        """Not done on a visit it was on (released at close), and not done since."""
        owed = task.get("owed_from")
        return bool(owed) and not (task.get("last_done") and task["last_done"] >= owed)

    def _step(self, pkg: dict, day: str | None) -> str | None:
        """``day`` plus the package's interval: calendar units, or (by operating hours) the day
        the counter reaches its reading on ``day`` plus the interval (a day later at least)."""
        if day is None:
            return None
        if pkg.get("unit") != "hours":
            return add_interval(day, pkg["every"], pkg["unit"])
        cad = self._cadence(pkg)
        found = cad.date_of(cad.reading_on(day) + cad.every)
        if found is None:
            return None
        return max(found, date.fromisoformat(day[:10]) + timedelta(days=1)).isoformat()

    def _next_root_visit(self, root: dict, after: str) -> str | None:
        """The top package's visit after ``after``: the next fixed date, or (counted from
        the last visit) ``after`` plus the interval."""
        day: str | None = after
        for _ in range(1000):
            if root["timing"] == "fixed":
                found = self._cadence(root).after(day)
                day = found and found.isoformat()
            else:
                day = self._step(root, day)
            if day is None or self._in_season(root, day):
                return day
        return None

    def _into_season(self, pkg: dict, day: str | None) -> str | None:
        """``day``, or the first day on or after it in the package's season."""
        for _ in range(367):
            if day is None or self._in_season(pkg, day):
                return day
            day = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
        return None

    def _visit_number(self, root: dict, visit_on: str, raised: int) -> int:
        """A visit's number, the first being 1: by the calendar (fixed dates), or the
        work orders raised before it (counted from the last visit)."""
        if root["timing"] == "fixed":
            return self._cadence(root).number(visit_on)
        return raised + 1

    def _visit_tasks(self, root: dict, tree: list[dict], visit_on: str, number: int, skip=frozenset(),
                     covered_by=(), owed: bool = True) -> list[tuple[dict, dict, dict]]:
        """The tasks due on one visit of a top package, in order, as (task, package,
        member): the top package's by their visit rule, each layer's on its own visits,
        and (owed) any owed task. skip: tasks left off (on the work order already, or with a
        work order of their own). A task covered by another on the visit (or by
        ``covered_by``: members already on its work order) is left off."""
        due = []
        for pkg in tree:
            if pkg["id"] == root["id"]:
                on_visit, n = True, number
            else:
                cad = self._cadence(pkg)
                on_visit = cad.includes(visit_on) and self._in_season(pkg, visit_on)
                n = cad.number(visit_on) if on_visit else 0
            for member in pkg.get("members") or []:
                task = self.s.node(self.org, member["task_id"], "Task")
                if task is None or task.get("retired") or task["id"] in skip:
                    continue
                subject = _subject(self.s, self.org, task)
                if not subject or subject.get("retired") or self._out_of_service_on(subject["id"], visit_on):
                    continue
                by_rule = on_visit and (member.get("visit_rule", "every") != "nth"
                                        or (n - 1) % int(member.get("every_nth") or 1) == 0)
                if by_rule or (owed and self._owed(task)):
                    due.append((task, pkg, member))
        covering = {sid for member in [*(m for _, _, m in due), *covered_by] for sid in member.get("suppresses") or []}
        return [x for x in due if x[0]["id"] not in covering]

    def _package_state(self, root: dict) -> dict:
        """A top package's work orders and visits now: open (its open work order, with
        on_open: the tasks on it, and lateness), last (the last closed), raised (how many,
        cancelled aside), next_visit (when none is open), tolerance_days."""
        today = self.today()
        memo = self._memo.setdefault("package_state", {})
        if (root["id"], today) in memo:
            return memo[(root["id"], today)]
        tol = self._tolerance_days(root)
        wos = sorted((w for w in self.s.inn(self.org, root["id"], "RAISED_FROM")
                      if w["label"] == "WorkOrder" and w.get("status") != "cancelled"),
                     key=lambda w: (w.get("visit_on") or "", w["number"]))
        # Work orders off: one left open from before is hidden, and the visits go on as planned.
        open_wo = next((w for w in wos if w["status"] in OPEN_STATUSES), None) if work_management_on() else None
        last = max((w for w in wos if w["status"] == "closed"), key=lambda w: (w.get("closed") or "", w["number"]),
                   default=None)
        state = {"open": open_wo, "last": last, "raised": len(wos), "tolerance_days": tol, "next_visit": None,
                 "on_open": set()}
        if open_wo:
            state["on_open"] = {t["id"] for t in self.s.out(self.org, open_wo["id"], "FOR")}
            state |= self._lateness(root, open_wo["visit_on"], tol, today)
        else:
            state["next_visit"] = self._first_visit(root, last, tol, today)
        memo[(root["id"], today)] = state
        return state

    def _first_visit(self, root: dict, last: dict | None, tol: int, today: str) -> str | None:
        """The next visit when no work order is open: after the last one closed (the next
        fixed date after it, or its close date plus the interval), else the first from
        the anchor. A fixed visit already past its tolerance before anything was raised
        for it isn't made up."""
        start = max(root["anchor"], root.get("created") or root["anchor"])
        if root["timing"] == "from_last_visit":
            if last is None and root.get("unit") == "hours":
                found = self._cadence(root).on_or_after(start)
                return found and found.isoformat()
            return self._into_season(root, start if last is None else self._step(root, last["closed"]))
        cad = self._cadence(root)
        if last is not None:
            found = cad.after(max(last["closed"], last.get("visit_on") or last["closed"]))
        else:
            found = cad.on_or_after(start)
        floor = (date.fromisoformat(today) - timedelta(days=tol)).isoformat()
        if found is not None and found.isoformat() < floor:
            found = cad.on_or_after(floor)
        day = found and found.isoformat()
        if day and not self._in_season(root, day):
            day = self._next_root_visit(root, day)
        return day

    def _lateness(self, root: dict, visit_on: str, tol: int, today: str) -> dict:
        """How late an open work order is: late once today is past its visit's date plus
        the tolerance, counting only days its package was neither paused nor out of season
        (the clock stops then, and carries on from the day it's back). While paused, or out
        of season today, it isn't late at all. visits_missed counts the visits (its own
        included), not in a pause, whose on-time days have passed while it's been open."""
        spans = self._pause_spans(root)
        season = self._season(root)

        def stopped(day: str) -> bool:
            return any(a <= day and (b is None or day < b) for a, b, _ in spans) or (
                season is not None and not season.includes(day))

        on_time_until = (date.fromisoformat(visit_on) + timedelta(days=tol)).isoformat()
        paused = bool(self._pause_now(root, today))
        out_of_season = season is not None and not season.includes(today)
        days, day = 0, date.fromisoformat(on_time_until) + timedelta(days=1)
        end = date.fromisoformat(today)
        if (end - day).days > 3660:
            day = end - timedelta(days=3660)
        while day <= end:
            days += not stopped(day.isoformat())
            day += timedelta(days=1)
        late = days > 0 and not paused and not out_of_season
        missed, visit = 0, visit_on
        while late and visit and missed < 1000:
            if (date.fromisoformat(visit) + timedelta(days=tol)).isoformat() >= today:
                break
            missed += not stopped(visit)
            visit = self._next_root_visit(root, visit)
        return {"late": late, "on_time_until": on_time_until, "visits_missed": missed if late else 0,
                "days_late": days if late else 0, "paused": paused, "out_of_season": out_of_season}

    def _package_upcoming(self, root: dict) -> list[tuple[str, set]]:
        """The top package's coming visits (after its open work order's, else from the
        next) with the tasks due on each, until every member has one (at most
        _LOOKAHEAD_VISITS visits, _LOOKAHEAD_DAYS days)."""
        memo = self._memo.setdefault("package_upcoming", {})
        key = (root["id"], self.today())
        if key in memo:
            return memo[key]
        state = self._package_state(root)
        tree = self._package_tree(root, active_only=True)
        wanted = {m["task_id"] for pkg in tree for m in pkg.get("members") or []} - state["on_open"]
        if state["open"]:
            day = self._next_root_visit(root, state["open"].get("covers_to") or state["open"]["visit_on"])
        else:
            day = state["next_visit"]
        until = (date.fromisoformat(self.today()) + timedelta(days=self._LOOKAHEAD_DAYS)).isoformat()
        out: list[tuple[str, set]] = []
        while day and day <= until and len(out) < self._LOOKAHEAD_VISITS and wanted:
            number = self._visit_number(root, day, state["raised"] + len(out))
            ids = {t["id"] for t, _, _ in self._visit_tasks(root, tree, day, number, skip=state["on_open"])}
            out.append((day, ids))
            wanted -= ids
            day = self._next_root_visit(root, day)
        memo[key] = out
        return out

    def _hours_due_at(self, root: dict, count: int) -> list[dict]:
        """A package by operating hours whose hours can't be put on dates (no operating plan and
        no counter rate; running_clock's rule: no duty, it stays in hours): its next visits by
        the reading each is due at ("due at 150 h"), never a made-up date."""
        out = []
        for k, hours in self._cadence(root).coming_marks(count):
            number = k + 1
            ids = sorted(m["task_id"] for m in root.get("members") or []
                         if (self.s.node(self.org, m["task_id"]) or {"retired": True}).get("retired") is not True
                         and (m.get("visit_rule", "every") != "nth" or (number - 1) % int(m.get("every_nth") or 1) == 0))
            out.append({"on": None, "hours": hours, "due_at": f"due at {hours:,.6g} h", "task_ids": ids})
        return out

    def _package_next_visits(self, root: dict, count: int) -> list[dict]:
        """The top package's visits to come, for its page: the open visit first (its work
        order's tasks, its number and whether it's late), then the next ``count`` visits,
        each with the tasks its visit rules put on it (every task on every visit, an every-Nth
        task on its visits). A task on the open work order still falls on the later visits by
        its rule; one owed from the last visit goes on the first visit to come only."""
        state = self._package_state(root)
        tree = self._package_tree(root, active_only=True)
        out: list[dict] = []
        wo = state["open"]
        if wo:
            out.append({"on": wo["visit_on"], "task_ids": sorted(state["on_open"]),
                        **({"hours": wo.get("visit_hours")} if root["unit"] == "hours" else {}),
                        "open_work_order": {"id": wo["id"], "number": wo["number"], "late": bool(state.get("late"))}})
            day = self._next_root_visit(root, wo.get("covers_to") or wo["visit_on"])
        else:
            day = state["next_visit"]
        until = (date.fromisoformat(self.today()) + timedelta(days=self._LOOKAHEAD_DAYS)).isoformat()
        coming = 0
        while day and day <= until and coming < count:
            number = self._visit_number(root, day, state["raised"] + coming)
            ids = {t["id"] for t, _, _ in self._visit_tasks(root, tree, day, number, owed=not wo and coming == 0)}
            out.append({"on": day, "task_ids": sorted(ids)}
                       | ({"hours": self._cadence(root).hours_on(day)} if root["unit"] == "hours" else {}))
            coming += 1
            day = self._next_root_visit(root, day)
        if root["unit"] == "hours" and coming == 0 and not wo and self._pause_now(root) is None:
            out += self._hours_due_at(root, count)
        return [{**v, "tasks": len(v["task_ids"])} for v in out]

    def _later_visit(self, root: dict, pkg: dict, member: dict, after: str) -> str | None:
        """A member's next visit past the look-ahead: its own package's next date by its
        visit rule (covering by other tasks aside)."""
        nth = int(member.get("every_nth") or 1) if member.get("visit_rule") == "nth" else 1
        cad = self._cadence(pkg) if pkg["id"] != root["id"] or root["timing"] == "fixed" else None
        day: str | None = after
        for _ in range(200):
            if cad is not None:
                found = cad.after(day)
                day = found and found.isoformat()
            else:
                day = self._step(root, day)
            if day is None:
                return None
            if cad is None or (cad.number(day) - 1) % nth == 0:
                return day
        return None

    def _package_due(self, task: dict, entry: dict) -> dict:
        """A member task's due date from its package: the visit of the open work order
        it's on, else the next visit it's due on. Overdue once that visit is late."""
        pkg, root = entry["package"], entry["root"]
        brief = {"id": pkg["id"], "name": pkg["name"], "active": entry["active"]}
        if not entry["active"]:
            # Paused: held, not raised on its own, and not overdue. Due again on the first
            # visit on or after the return date (none while open-ended).
            pauses = [x for x in (self._pause_now(p) for p in self._package_chain(pkg)) if x]
            if not pauses:
                return {"package": brief}
            until = None if any(not x["until"] for x in pauses) else max(x["until"] for x in pauses)
            nxt = None
            if until:
                before = (date.fromisoformat(until) - timedelta(days=1)).isoformat()
                nxt = self._next_root_visit(root, before)
            return {"package": {**brief, "paused_until": until}, "next_due": nxt, "overdue": False,
                    "due_by": "package", "held": True}
        state = self._package_state(root)
        if task["id"] in state["on_open"]:
            nxt = state["open"]["visit_on"]
            return {"package": brief, "next_due": nxt, "overdue": bool(state.get("late")), "due_by": "package"}
        else:
            upcoming = self._package_upcoming(root)
            nxt = next((d for d, ids in upcoming if task["id"] in ids), None)
            if nxt is None and upcoming:
                nxt = self._later_visit(root, pkg, entry["member"], upcoming[-1][0])
        overdue = bool(nxt) and (date.fromisoformat(nxt) + timedelta(days=state["tolerance_days"])).isoformat() \
            < self.today()
        out = {"package": brief, "next_due": nxt, "overdue": overdue, "due_by": "package"}
        if root.get("unit") == "hours" and nxt is None:
            # No date to put it on (no duty, no counter rate): due at a reading instead.
            due = next((v for v in self._hours_due_at(root, 100) if task["id"] in v["task_ids"]), None)
            if due:
                out |= {"due_at_reading": due["hours"], "due_at": due["due_at"]}
        elif root.get("unit") == "hours" and nxt:
            out["due_at_reading"] = self._cadence(root).hours_on(nxt)
        return out

    # -- making and changing packages --

    def _in_area(self, area: dict, subject: dict) -> bool:
        """Whether a task's subject is inside a package's area: its position or a position
        inside it; or at its location (a position there, set or inherited, or the
        location or one inside it)."""
        if area["label"] == "Position":
            return subject["label"] == "Position" and (
                subject["id"] == area["id"] or area["id"] in self._ancestor_ids(subject["id"]))
        inside = set(self._location_ids_in(area["id"]))
        if subject["label"] == "Location":
            return subject["id"] in inside
        if subject["label"] != "Position":
            return False
        loc = self._located(subject["id"])[0]
        return bool(loc) and loc["id"] in inside

    def _package_task(self, task_id, area: dict, joining: str | None = None, by_hours: bool = False) -> dict:
        """A live task that can join a package on ``area`` (``joining``: the package it's
        joining, which may hold it already). ``by_hours``: a package by operating hours, which
        holds tasks by operating hours (a calendar package holds calendar tasks)."""
        task = self.s.node(self.org, str(task_id or ""), "Task")
        if task is None:
            raise Invalid(f"There's no task with id {task_id} in this workspace.")
        if task.get("retired"):
            raise Invalid(f"{task['name']} has been retired: restore it first.")
        subject = _subject(self.s, self.org, task)
        if subject is None or subject.get("retired"):
            raise Invalid(f"What {task['name']} is on has been retired.")
        if subject["label"] == "Item":
            raise Invalid(f"{task['name']} is an item's task: it follows the serial number, so it stays on its own.")
        if subject["id"] in self._design_ids():
            raise Invalid(f"{task['name']} is in a product's design: package it on the items built from it.")
        if by_hours:
            if _norm_unit(task["unit"]) != "hours":
                raise Invalid(f"{task['name']} goes by {task['unit']}: a package by operating hours holds tasks by "
                              "operating hours.")
        elif not _is_calendar(task["unit"]) or (task.get("also_unit") and not _is_calendar(task["also_unit"])):
            raise Invalid(f"{task['name']} goes by use: a calendar package holds calendar tasks. Put it in a package "
                          "by operating hours (unit hours) on its position, or leave it on its own.")
        if task.get("include_positions"):
            raise Invalid(f"{task['name']} is a round (a line for each position at its location): it stays on its own.")
        if (task.get("rule") or {}).get("kind") == "shutdowns":
            # Done at the shutdowns: only a shutdown's visits are those (how_often.py).
            pkg = self.s.node(self.org, joining, "WorkPackage") if joining else None
            if not (pkg and self._package_chain(pkg)[-1].get("shutdown")):
                raise Invalid(f"{task['name']} is done at planned shutdowns: it joins a shutdown package only. Make "
                              "the package a shutdown first, or give the task a calendar rule.")
        if area["label"] == "Position":
            # Any task on the same asset (Derryn, 22 Nov 2026): the package then lives where its
            # tasks meet (_package_subject), which moves up when a task from another branch joins.
            if subject["label"] != "Position" or self._asset_top(subject["id"]) != self._asset_top(area["id"]):
                there = (self.s.node(self.org, self._asset_top(subject["id"])) or subject) if subject["label"] == "Position" else subject
                here = self.s.node(self.org, self._asset_top(area["id"])) or area
                raise Invalid(f"{task['name']} is on {there['name']}, another asset: a package's tasks are all on "
                              f"one asset, and this one's are on {here['name']}. Make a package on "
                              f"{there['name']} for it.")
        elif not self._in_area(area, subject):
            raise Invalid(f"{task['name']} is on {subject['name']}, which isn't {area['name']} or inside it: a "
                          "package on a location holds the tasks at it (positions located there, or the location "
                          "itself).")
        home = self._package_index().get(task["id"])
        if home and home["package"]["id"] != joining:
            raise Invalid(f"{task['name']} is already in {home['package']['name']}: a task has one home package. "
                          "Remove it from there first, or add a second task for the other schedule.")
        return task

    def _member_arg(self, value) -> dict:
        """A member's settings from a request: a task id, or {task_id, visit_rule?,
        every_nth?, suppresses?}."""
        if isinstance(value, str):
            value = {"task_id": value}
        if not isinstance(value, dict) or not value.get("task_id"):
            raise Invalid("Each task is a task id, or {task_id, visit_rule?, every_nth?, suppresses?}.")
        rule = value.get("visit_rule") or "every"
        if rule not in self.VISIT_RULES:
            raise Invalid("visit_rule is every (on every visit) or nth (on the first visit and every Nth after: "
                          "every_nth).")
        out = {"task_id": str(value["task_id"]), "visit_rule": rule}
        if rule == "nth":
            n = _number(value.get("every_nth"), "every_nth (every how many visits)", 2, 100)
            if not float(n).is_integer():
                raise Invalid("every_nth is a whole number of visits, 2 or more.")
            out["every_nth"] = int(n)
        elif value.get("every_nth") not in (None, ""):
            raise Invalid("every_nth goes with visit_rule nth.")
        suppresses = [str(x) for x in _list(value.get("suppresses"), "tasks it covers")]
        if out["task_id"] in suppresses:
            raise Invalid("A task can't cover itself.")
        if suppresses:
            out["suppresses"] = list(dict.fromkeys(suppresses))
        return out

    def _check_suppresses(self, members: list[dict], tree_ids: set) -> None:
        """Each task a member covers is in the same package or its layers."""
        for member in members:
            for sid in member.get("suppresses") or []:
                if sid not in tree_ids:
                    raise Invalid(f"A task can cover only tasks in the same package or its layers; {sid} isn't "
                                  "one of them.")

    def _tree_task_ids(self, pkg: dict | None) -> set:
        if pkg is None:
            return set()
        root = self._package_chain(pkg)[-1]
        return {m["task_id"] for p in self._package_tree(root) for m in p.get("members") or []}

    def _tolerance_arg(self, amount, unit) -> dict | None:
        if amount in (None, ""):
            return None
        unit = unit or "days"
        if unit not in self.TOLERANCE_UNITS:
            raise Invalid("tolerance_unit is days or hours.")
        if unit == "hours":
            return {"amount": _number(amount, "tolerance", 0, MAX_USE_INTERVAL), "unit": "hours"}
        days = _number(amount, "tolerance", 0, 366)
        if not float(days).is_integer():
            raise Invalid("A tolerance in days is a whole number (on Saturdays with Sunday still on time: 1).")
        return {"amount": int(days), "unit": "days"}

    def _cadence_fields(self, timing, every, unit, weekday, nth, day, anchor, month=None) -> dict:
        """A package's timing and cadence, checked: the payload's fields."""
        if timing not in self.PACKAGE_TIMINGS:
            raise Invalid("timing is fixed (on set dates: every Saturday) or from_last_visit (the interval after "
                          "the last visit closed).")
        unit = _norm_unit(unit) or "weeks"
        if unit == "hours":
            # By operating hours (Nov 2026): every so many hours on the position's hours counter.
            n = _interval(every, unit, "package's interval (every)")
            if not float(n).is_integer():
                raise Invalid("every is a whole number of operating hours (a 50 h service: 50).")
            if any(v not in (None, "") for v in (weekday, nth, day, month)):
                raise Invalid("A package by operating hours has no weekday, nth, day or month: its visits come every "
                              "so many hours the position runs.")
            return {"timing": timing, "every": int(n), "unit": "hours", "pattern": None,
                    "anchor": _day(anchor, "anchor date", self.today())}
        if unit not in CALENDAR_UNITS:
            raise Invalid("A package's unit is days, weeks, months or years, or hours (operating hours, on the "
                          "position's hours counter).")
        n = _interval(every, unit, "package's interval (every)")
        if not float(n).is_integer():
            raise Invalid("every is a whole number of days, weeks, months or years.")
        pattern = {k: v for k, v in (("weekday", weekday), ("nth", nth), ("day", day), ("month", month))
                   if v not in (None, "")}
        if pattern and timing != "fixed":
            raise Invalid("A pattern (weekday, nth, day, month) goes with fixed timing: counted from the last visit, the "
                          "next is the close date plus the interval.")
        anchor = _day(anchor, "anchor date", self.today())
        try:
            cad = Cadence(int(n), unit, anchor, weekday=pattern.get("weekday"), nth=pattern.get("nth"),
                          day=pattern.get("day"), month=pattern.get("month"))
        except (TypeError, ValueError) as err:
            raise Invalid(str(err)) from None
        pattern = {k: v for k, v in (("weekday", cad.weekday), ("nth", cad.nth), ("day", cad.day),
                                     ("month", cad.month)) if v is not None}
        return {"timing": timing, "every": int(n), "unit": unit, "pattern": pattern or None, "anchor": anchor}

    def _hours_fields(self, area: dict, anchor_day: str, anchor_reading=None) -> dict:
        """A package by operating hours: the hours counter on its position it goes by, the reading
        it counts from (default the counter on the anchor date, else 0) and whether the anchor is
        itself a visit (only when it's still ahead of the counter)."""
        if area["label"] != "Position":
            raise Invalid("A package by operating hours goes on a position, by its hours counter: give position_id.")
        counter = _counter_on(self.s, self.org, area["id"], "hours")
        if counter is None:
            raise Invalid(f"{area['name']} has no hours counter: add one (maintenance measurements.add_point, kind "
                          "counter, unit hours) and record its reading, then make the package.")
        readings = _readings(self.s, self.org, counter, self.tz)
        now = _reading_at(readings, anchor_day) if readings else None
        if now is None:
            now = float(readings[0]["value"]) if readings else 0.0
        start = float(now) if anchor_reading in (None, "") else _number(anchor_reading, "anchor reading", 0,
                                                                          MAX_USE_INTERVAL)
        return {"counter_id": counter["id"], "anchor_reading": start, "first_mark": 0 if start > now + 1e-9 else 1}

    def _check_layer_dates(self, fields: dict, parent: dict, name: str) -> None:
        """A layer visits on its parent's visits: each of its next dates must be one."""
        cad = self._cadence(fields)
        parent_cad = self._cadence(parent)
        start = max(fields["anchor"], self.today())
        for d in cad.dates(start, LATEST_DAY, limit=self._CHECK_LAYER_DATES):
            if not parent_cad.includes(d):
                raise Invalid(f"A layer visits on its parent's visits, and {d.isoformat()} isn't one of "
                              f"{parent['name']}'s: give {name} dates that fall on them (on a package every "
                              "Saturday: the first Saturday of the month, every 3 months on it for a quarterly).")

    def create_package(self, name, position_id=None, location_id=None, parent_id=None, timing="fixed", every=1,
                       unit="weeks", weekday=None, nth=None, day=None, anchor=None, tolerance=None,
                       tolerance_unit=None, trade="", notes="", tasks=None, season=None, month=None,
                       anchor_reading=None) -> dict:
        """A work package: tasks done together on one visit, raising one work order per
        visit. On exactly one of a position (its tasks on it or on positions inside it)
        or a location (tasks at it); a layer (parent_id) is on its parent's. Timing fixed
        (every ``every`` ``unit`` from ``anchor``, on a pattern if given: weekday every so
        many weeks; weekday with nth, or day, every so many months) or from_last_visit.
        tasks: task ids, or {task_id, visit_rule, every_nth, suppresses}. Unit hours: every so
        many operating hours on the position's hours counter, from ``anchor_reading`` (default
        its reading on the anchor date), holding tasks by operating hours."""
        name = _text(name, "package's name", required=True)
        given = [(k, v) for k, v in (("Position", position_id), ("Location", location_id)) if v not in (None, "")]
        parent = None
        if parent_id not in (None, ""):
            if given:
                raise Invalid("A layer is on its parent's position or location: leave position_id and location_id "
                              "out.")
            parent = self._live_package(parent_id)
            chain = self._package_chain(parent)
            if _norm_unit(unit) == "hours" or chain[-1].get("unit") == "hours":
                raise Invalid(self._NO_HOURS_LAYERS)
            if len(chain) > self.MAX_LAYER_DEPTH:
                raise Invalid(f"Layers go at most {self.MAX_LAYER_DEPTH} deep.")
            if chain[-1]["timing"] != "fixed" or timing != "fixed":
                raise Invalid("Layers go on packages with fixed dates, and have fixed dates themselves: they visit "
                              "on some of their parent's visits.")
            if tolerance not in (None, ""):
                raise Invalid("A layer's tasks go on its top package's work orders: set the tolerance there.")
            area = self._package_subject(parent)
            ref = {"parent_id": parent["id"]}
        else:
            if len(given) != 1:
                raise Invalid("Say what the package is on: exactly one of position_id or location_id (an item's "
                              "tasks stay on their own).")
            kind, rid = given[0]
            area = self._get(str(rid), kind)
            if area.get("retired"):
                raise Invalid(f"{area['name']} has been retired: restore it first.")
            if area["id"] in self._design_ids() or area.get("design_of"):
                raise Invalid(f"{area['name']} is in a product's design: tasks are packaged into visits on the "
                              "items built from it.")
            ref = {"position_id": area["id"]} if kind == "Position" else {"subject": {"kind": "location",
                                                                                         "id": area["id"]}}
        fields = self._cadence_fields(timing or "fixed", 1 if every in (None, "") else every, unit, weekday, nth,
                                      day, anchor, month)
        if parent is not None:
            self._check_layer_dates(fields, parent, name)
        by_hours = fields["unit"] == "hours"
        hours = self._hours_fields(area, fields["anchor"], anchor_reading) if by_hours else None
        if not by_hours and anchor_reading not in (None, ""):
            raise Invalid("anchor_reading goes with a package by operating hours (unit hours).")
        if by_hours and season not in (None, "", {}):
            raise Invalid("A package by operating hours has no season: its visits come as the position runs.")
        members = [self._member_arg(t) for t in _list(tasks, "tasks", self.MAX_PACKAGE_TASKS)]
        ids = [mm["task_id"] for mm in members]
        if len(set(ids)) != len(ids):
            raise Invalid("A task is listed twice.")
        for mm in members:
            self._package_task(mm["task_id"], area, by_hours=by_hours)
        self._check_suppresses(members, self._tree_task_ids(parent) | set(ids))
        self._quota("WorkPackage", self.MAX_PACKAGES, what="work packages")
        pid = new_id()
        tol = self._tolerance_arg(tolerance, tolerance_unit)
        months = self._season_arg(season)
        late = self._overdue_before_packaging(ids)
        self._emit("package.created", {
            "id": pid, "name": name, **ref, **fields, "trade": _text(trade, "trade"), "notes": _text(notes, "notes"),
            "tasks": members, "on": self.today()} | ({"tolerance": tol} if tol else {})
            | ({"season": months} if months else {}) | ({"hours": hours} if hours else {}))
        self._carry_overdue(pid, late)
        return self.package(pid)

    def _overdue_before_packaging(self, task_ids) -> dict[str, dict]:
        """The tasks overdue now on their own schedule (or their open work order's), before
        they join a package: {task_id: {due, last_done}}."""
        out = {}
        for tid in task_ids:
            task = self.s.node(self.org, tid, "Task")
            view = task and self._task_view(task)
            if view and view["overdue"] and view["next_due"]:
                out[tid] = {"due": view["next_due"], "last_done": task.get("last_done")}
        return out

    def _carry_overdue(self, package_id: str, late: dict[str, dict]) -> None:
        """Tasks that were overdue when they joined the package stay overdue, from their own
        due date, until they're done: the package's next visit doesn't make them on time."""
        for tid, was in late.items():
            self._emit("task.overdue_carried", {"id": package_id, "task_id": tid, "due": was["due"],
                                                "last_done": was["last_done"], "on": self.today()})

    def update_package(self, package_id: str, name=None, timing=None, every=None, unit=None, weekday=None, nth=None,
                       day=None, clear_pattern=False, anchor=None, tolerance=None, tolerance_unit=None, trade=None,
                       notes=None, tasks=None, season=..., month=None, anchor_reading=None) -> dict:
        """Change a package: its name, timing and cadence (a weekday, nth or day replaces
        the pattern; clear_pattern removes it), anchor, tolerance (0 removes it), trade,
        notes, or members' visit rules (tasks: [{task_id, visit_rule, every_nth,
        suppresses}] for tasks in it already). Its work orders already raised stay as
        they are."""
        pkg = self._live_package(package_id)
        chain = self._package_chain(pkg)
        parent = chain[1] if len(chain) > 1 else None
        changes: dict = {}
        if name is not None:
            changes["name"] = _text(name, "package's name", required=True)
        if trade is not None:
            changes["trade"] = _text(trade, "trade")
        if notes is not None:
            changes["notes"] = _text(notes, "notes")
        timing_given = any(v not in (None, "") for v in (timing, every, unit, weekday, nth, day, anchor, month)) \
            or clear_pattern
        by_hours = pkg.get("unit") == "hours"
        if unit not in (None, "") and (_norm_unit(unit) == "hours") != by_hours:
            raise Invalid("A package goes by the calendar or by operating hours for good: make a new package for the "
                          "other kind (its tasks can move to it).")
        if anchor_reading not in (None, "") and not by_hours:
            raise Invalid("anchor_reading goes with a package by operating hours (unit hours).")
        if by_hours and season not in (..., None, {}):
            raise Invalid("A package by operating hours has no season: its visits come as the position runs.")
        if timing_given or anchor_reading not in (None, ""):
            pattern = dict(pkg.get("pattern") or {})
            if clear_pattern or any(v not in (None, "") for v in (weekday, nth, day, month)):
                pattern = {k: v for k, v in (("weekday", weekday), ("nth", nth), ("day", day), ("month", month))
                           if v not in (None, "")}
            fields = self._cadence_fields(timing or pkg["timing"], pkg["every"] if every in (None, "") else every,
                                          unit or pkg["unit"], pattern.get("weekday"), pattern.get("nth"),
                                          pattern.get("day"), anchor or pkg["anchor"], pattern.get("month"))
            layers = self._package_layers(pkg["id"])
            if parent is not None:
                if fields["timing"] != "fixed":
                    raise Invalid("A layer has fixed dates: it visits on some of its parent's visits.")
                self._check_layer_dates(fields, parent, pkg["name"])
            if layers and fields["timing"] != "fixed":
                raise Invalid(f"{pkg['name']} has layers, which visit on its fixed dates: keep it fixed, or retire "
                              "them first.")
            for layer in layers:
                self._check_layer_dates(layer, {**pkg, **fields}, layer["name"])
            changes |= {k: v for k, v in fields.items() if v != pkg.get(k)}
            if by_hours:
                area = self._package_made_on(pkg)
                kept = (pkg.get("hours") or {}).get("anchor_reading") if anchor in (None, "") else None
                hours = self._hours_fields(area, fields["anchor"], anchor_reading if anchor_reading not in (None, "")
                                           else kept)
                if hours != pkg.get("hours"):
                    changes["hours"] = hours
        if tolerance not in (None, ""):
            if parent is not None:
                raise Invalid("A layer's tasks go on its top package's work orders: set the tolerance there.")
            tol = self._tolerance_arg(tolerance, tolerance_unit)
            changes["tolerance"] = tol if tol and tol["amount"] else None
        if season is not ...:
            changes["season"] = self._season_arg(season)
        if tasks not in (None, ""):
            members = {m["task_id"]: dict(m) for m in pkg.get("members") or []}
            for value in _list(tasks, "tasks", self.MAX_PACKAGE_TASKS):
                setting = self._member_arg(value)
                if setting["task_id"] not in members:
                    raise Invalid(f"Task {setting['task_id']} isn't in {pkg['name']}: add it with "
                                  "maintenance packages.add_task.")
                members[setting["task_id"]] = setting
            new = [members[m["task_id"]] for m in pkg.get("members") or []]
            self._check_suppresses(new, self._tree_task_ids(pkg))
            if new != (pkg.get("members") or []):
                changes["members"] = new
        changes = {k: v for k, v in changes.items() if v != pkg.get(k) or k == "members"}
        if changes:
            self._emit("package.updated", {"id": pkg["id"], "changes": changes, "on": self.today()})
        return self.package(pkg["id"])

    def add_package_task(self, package_id: str, task_id: str, visit_rule=None, every_nth=None, suppresses=None) -> dict:
        """A task into a package, on its visits by visit_rule (every, or nth with
        every_nth); suppresses: tasks in the package (or its layers) it covers on a visit."""
        pkg = self._live_package(package_id)
        if sum(1 for m in pkg.get("members") or []) >= self.MAX_PACKAGE_TASKS:
            raise Invalid(f"A package holds at most {self.MAX_PACKAGE_TASKS} tasks: add a layer, or another package.")
        member = self._member_arg({"task_id": task_id, "visit_rule": visit_rule, "every_nth": every_nth,
                                   "suppresses": suppresses})
        task = self._package_task(member["task_id"], self._package_subject(pkg), joining=pkg["id"],
                                  by_hours=self._package_chain(pkg)[-1].get("unit") == "hours")
        if any(m["task_id"] == task["id"] for m in pkg.get("members") or []):
            raise Invalid(f"{task['name']} is in {pkg['name']} already: change its visit rule with "
                          "maintenance packages.update (tasks).")
        self._check_suppresses([member], self._tree_task_ids(pkg) | {task["id"]})
        late = self._overdue_before_packaging([task["id"]])
        self._emit("package.task_added", {"id": pkg["id"], **member, "on": self.today()})
        self._carry_overdue(pkg["id"], late)
        return self.package(pkg["id"])

    def remove_package_task(self, package_id: str, task_id: str) -> dict:
        """Take a task out of a package: it's raised on its own again, by its own
        interval (a line already on an open work order stays there)."""
        pkg = self._live_package(package_id)
        member = next((m for m in pkg.get("members") or [] if m["task_id"] == task_id), None)
        if member is None:
            raise Invalid(f"That task isn't in {pkg['name']}.")
        self._emit("package.task_removed", {"id": pkg["id"], "task_id": task_id, "on": self.today()})
        return {**self.package(pkg["id"]), "removed": member}

    def pause_package(self, package_id: str, reason="", until=None, full_visit=True) -> dict:
        """Pause a package (and its layers): it raises nothing and its tasks are held (not
        raised on their own, not overdue) until ``until``, when it comes back by itself; no
        until is open-ended (allowed, and flagged). An open work order from it is frozen:
        it stays open and isn't late while paused. full_visit (default true): its first
        visit back carries every task that fell due while it was paused; false: it carries
        on from its next visit. Missed visits aren't made up either way."""
        pkg = self._live_package(package_id)
        if self._pause_now(pkg):
            raise Invalid(f"{pkg['name']} is paused already" + (f" until {pkg['paused_until']}" if
                                                                pkg.get("paused_until") else "") +
                          ": resume it first, or change nothing.")
        reason = _text(reason, "reason", required=True)
        payload = {"id": pkg["id"], "on": self.today(), "reason": reason,
                   "full_visit": _flag_value(True if full_visit is None else full_visit, "full_visit")}
        if until not in (None, ""):
            payload["until"] = _day(until, "return date")
            if payload["until"] <= self.today():
                raise Invalid("The return date (until) is after today.")
        if self.actor:
            payload["by"] = self.actor
        self._emit("package.paused", payload)
        return self.package(pkg["id"])

    def resume_package(self, package_id: str, full_visit=None) -> dict:
        """Resume a paused package now (before its return date, or an open-ended pause), or
        acknowledge one that came back by itself. full_visit, when given, changes what its
        first visit back carries."""
        pkg = self._live_package(package_id)
        if not pkg.get("paused"):
            raise Invalid(f"{pkg['name']} isn't paused.")
        payload = {"id": pkg["id"], "on": self.today()}
        if full_visit is not None:
            payload["full_visit"] = _flag_value(full_visit, "full_visit")
        if self.actor:
            payload["by"] = self.actor
        previous = {"reason": pkg.get("paused_reason", ""), "until": pkg.get("paused_until")}
        self._emit("package.resumed", payload)
        return {**self.package(pkg["id"]), "previous": previous}

    def take_out_of_service(self, target_id: str, reason="", until=None, start=None) -> dict:
        """A position or an item out of service (a pump being rebuilt, a pool drained): from
        ``start`` (today) until ``until`` (or open-ended), with why. Tasks on it, or on a
        position inside it, aren't due, raised or late meanwhile, and a work package leaves
        their lines off its visits; they come back on the return date."""
        node = self.s.node(self.org, str(target_id or ""))
        if node is None or node["label"] not in ("Position", "Item"):
            raise Invalid("Out of service is for a position or an item: give its id.")
        self._not_retired_now(node)
        start = _day(start, "start date", self.today())
        payload = {"id": node["id"], "from": start, "reason": _text(reason, "reason", required=True),
                   "on": self.today()}
        if until not in (None, ""):
            payload["until"] = _day(until, "return date")
            if payload["until"] <= start:
                raise Invalid("The return date (until) is after the day it goes out of service.")
        if self.actor:
            payload["by"] = self.actor
        previous = node.get("out_of_service")
        self._emit("service.stopped", payload)
        return {"id": node["id"], "name": node["name"], "out_of_service": self._service_view(node["id"]),
                "previous": previous}

    def return_to_service(self, target_id: str) -> dict:
        """Back in service now (its tasks are due again from today)."""
        node = self.s.node(self.org, str(target_id or ""))
        if node is None or node["label"] not in ("Position", "Item"):
            raise Invalid("Out of service is for a position or an item: give its id.")
        if not node.get("out_of_service"):
            raise Invalid(f"{node['name']} isn't marked out of service.")
        previous = node["out_of_service"]
        self._emit("service.resumed", {"id": node["id"], "on": self.today()} | ({"by": self.actor} if self.actor else {}))
        return {"id": node["id"], "name": node["name"], "out_of_service": None, "previous": previous}

    def _service_view(self, node_id: str) -> dict | None:
        """A position's or item's out-of-service mark, if any: whether it holds today, until
        when, and a flag when it's open-ended or past its date."""
        node = self.s.node(self.org, node_id) or {}
        entry = node.get("out_of_service")
        if not entry:
            return None
        today = self.today()
        now = entry["from"] <= today and not (entry.get("until") and today >= entry["until"])
        flag = "no_return_date" if not entry.get("until") else (
            "past_return_date" if today >= entry["until"] else None)
        return {**entry, "now": now, "flag": flag}

    def _not_retired_now(self, node: dict) -> None:
        if node.get("retired"):
            raise Invalid(f"{node.get('name', 'It')} has been retired.")

    def retire_package(self, package_id: str, reason="") -> dict:
        """Retire a package, with its layers: its tasks are raised on their own again and
        may join another package. Not while its work order is open."""
        pkg = self._live_package(package_id)
        if not self._package_parent(pkg["id"]):
            open_wo = self._package_state(pkg)["open"]
            if open_wo:
                raise Invalid(f"Work order #{open_wo['number']} from {pkg['name']} is still open: close or cancel "
                              "it first.")
        reason = _text(reason, "reason")
        for layer in reversed(self._package_tree(pkg)[1:]):
            self._emit("package.retired", {"id": layer["id"], "on": self.today(),
                                           "reason": reason or f"retired with {pkg['name']}"})
        self._emit("package.retired", {"id": pkg["id"], "on": self.today(), "reason": reason})
        return {"retired": pkg["id"], "name": pkg["name"]}

    def restore_package(self, package_id: str) -> dict:
        """Bring a retired package back (not its layers: restore each). Refused when one
        of its tasks has joined another package since, or its parent is retired."""
        pkg = self._get(str(package_id or ""), "WorkPackage")
        self._not_retired(pkg)
        parent = self._package_parent(pkg["id"])
        if parent is not None and parent.get("retired"):
            raise Invalid(f"It's layered on {parent['name']}, which is retired: restore that first.")
        subject = self._package_subject(pkg)
        if subject is None or subject.get("retired"):
            raise Invalid("What the package is on has been retired: restore that first.")
        index = self._package_index()
        for member in pkg.get("members") or []:
            home = index.get(member["task_id"])
            if home and home["package"]["id"] != pkg["id"]:
                raise Invalid(f"{(self.s.node(self.org, member['task_id']) or {}).get('name', 'A task')} has joined "
                              f"{home['package']['name']} since: remove it from there first.")
        self._emit("package.restored", {"id": pkg["id"], "on": self.today()})
        return self.package(pkg["id"])

    # -- raising the work --

    def _own_open(self, root_id: str, task_ids) -> set:
        """The tasks with an open work order that isn't this package's (left off its
        lines until that one closes or is cancelled)."""
        out = set()
        for tid in task_ids:
            for w in self.s.inn(self.org, tid, "FOR"):
                if w["label"] == "WorkOrder" and w.get("status") in OPEN_STATUSES and \
                        not any(x["id"] == root_id for x in self.s.out(self.org, w["id"], "RAISED_FROM")):
                    out.add(tid)
        return out

    def _package_line(self, task: dict, pkg: dict) -> dict:
        """A task's line on a package's work order: its instructions, steps, counter and
        trade travel with it."""
        subject = _subject(self.s, self.org, task)
        line = {"task_id": task["id"], "name": task["name"], "package_id": pkg["id"],
                "instructions": task.get("instructions", ""), "checklist": list(task.get("checklist") or [])}
        line["position_id" if subject["label"] == "Position" else "location_id"] = subject["id"]
        for k in ("trade", "point_id"):
            if task.get(k):
                line[k] = task[k]
        return line

    def _generate_package(self, root: dict, until: str, today: str, out: dict) -> None:
        """One top package's turn in generate: its next visit's work order, or lines added
        to the one still open for the visits that have come since."""
        subject = self._package_subject(root)
        if subject is None or subject.get("retired"):
            raise Invalid(f"What {root['name']} is on has been retired: retire the package, or restore it.")
        state = self._package_state(root)
        tree = self._package_tree(root, active_only=True)
        own_open = self._own_open(root["id"], {m["task_id"] for p in tree for m in p.get("members") or []})
        brief = {"id": root["id"], "name": root["name"]}
        wo = state["open"]
        if wo is not None:
            if root["timing"] != "fixed":
                return
            on_wo = set(state["on_open"])
            index = {m["task_id"]: m for p in tree for m in p.get("members") or []}
            covered = [index[t] for t in on_wo if t in index]
            lines, through = [], None
            spans = self._pause_spans(root)
            day = self._next_root_visit(root, wo.get("covers_to") or wo["visit_on"])
            while day and day <= today:
                # A visit while it was paused counts only when its first visit back is a full one.
                held = any(a <= day and (b is None or day < b) and not full for a, b, full in spans)
                found = [] if held else self._visit_tasks(root, tree, day, self._visit_number(root, day, 0),
                                                          skip=on_wo | own_open, covered_by=covered)
                for task, pkg, member in found:
                    lines.append(self._package_line(task, pkg))
                    on_wo.add(task["id"])
                    covered.append(member)
                through = day
                day = self._next_root_visit(root, day)
            if lines:
                self._emit("work_order.package_lines_added", {"id": wo["id"], "lines": lines, "through": through,
                                                              "on": today})
                out["lines_added"].append({"package": brief, "work_order": {"id": wo["id"], "number": wo["number"]},
                                           "lines": len(lines), "through": through})
            return
        day = state["next_visit"]
        while day and day <= until:
            number = self._visit_number(root, day, state["raised"])
            found = self._visit_tasks(root, tree, day, number, skip=own_open)
            have = {t["id"] for t, _, _ in found}
            found += [x for x in self._catch_up(root, tree, day, own_open) if x[0]["id"] not in have]
            if found:
                wid = new_id()
                ref = {"position_id": subject["id"]} if subject["label"] == "Position" else \
                    {"subject": {"kind": "location", "id": subject["id"]}}
                self._emit("work_order.package_opened", {
                    "id": wid, "number": self._next_number(), "title": shortened(root["name"])[0], "type": "preventive",
                    "package_id": root["id"], **ref, "due": day, "visit_on": day, "visit_number": number,
                    "notes": "", "on": today, "lines": [self._package_line(t, p) for t, p, _ in found],
                } | ({"trade": root["trade"]} if root.get("trade") else {})
                    # By operating hours: the counter reading the visit is for (the 100 h service).
                    | ({"visit_hours": self._cadence(root).hours_on(day)} if root["unit"] == "hours" else {}))
                out["work_orders"].append(self.work_order(wid))
                out["visits"].append({"package": brief, "work_order_id": wid, "visit_on": day, "lines": len(found)})
                return
            day = self._next_root_visit(root, day)

    def _catch_up(self, root: dict, tree: list[dict], day: str, skip) -> list[tuple[dict, dict, dict]]:
        """A full visit first after a pause: the tasks due on any visit while it was paused
        (a layer's and an every-Nth task's turn included), for the first work order raised
        since it ended. Fixed dates only; none when that pause's first visit back isn't full,
        or a work order since has covered it."""
        if root["timing"] != "fixed":
            return []
        wos = [w for w in self.s.inn(self.org, root["id"], "RAISED_FROM")
               if w["label"] == "WorkOrder" and w.get("status") != "cancelled"]
        cad = self._cadence(root)
        out, seen = [], set()
        for start, end, full in self._pause_spans(root):
            if not full or end is None or end > day:
                continue
            if any((w.get("covers_to") or w.get("visit_on") or "") >= start for w in wos):
                continue
            visit = cad.on_or_after(start)
            while visit is not None and visit.isoformat() < end:
                v = visit.isoformat()
                if self._in_season(root, v):
                    for x in self._visit_tasks(root, tree, v, cad.number(v), skip=skip):
                        if x[0]["id"] not in seen:
                            seen.add(x[0]["id"])
                            out.append(x)
                visit = cad.after(v)
        return out

    def raise_package_visit(self, package_id: str) -> dict:
        """Raise one package's next visit now, on its own (nothing else that's due): its work
        order, with a line per task due on that visit (and any owed), whenever the visit
        is. With its work order already open, any visits since are added to it as lines and
        that one is returned. A layer raises its top package's visit. Returns {work_order,
        raised (a new one), lines_added, package}."""
        self._need_work_management()
        pkg = self._live_package(package_id)
        root = self._package_chain(pkg)[-1]
        if self._pause_now(root):
            raise Invalid(f"{root['name']} is paused: resume it first (its tasks are held while it's paused).")
        if self._package_status(self._package_chain(pkg)) != "active":
            raise Invalid(f"{pkg['name']} isn't active: resume or restore it first.")
        today = self.today()
        state = self._package_state(root)
        out: dict = {"work_orders": [], "visits": [], "lines_added": [], "skipped": []}
        if state["open"] is not None:
            self._generate_package(root, today, today, out)
            wo = self.work_order(state["open"]["id"])
            return {"work_order": wo, "raised": False, "lines_added": sum(x["lines"] for x in out["lines_added"]),
                    "package": {"id": root["id"], "name": root["name"]}}
        until = state["next_visit"]
        if until is None:
            raise Invalid(f"{root['name']} has no visit to come (out of season for good, or its dates have ended).")
        self._generate_package(root, until, today, out)
        if not out["work_orders"]:
            raise Invalid(f"Nothing is due on {root['name']}'s next visit ({until}): every task on it is retired, out "
                          "of service or has a work order of its own.")
        return {"work_order": out["work_orders"][0], "raised": True, "lines_added": 0,
                "package": {"id": root["id"], "name": root["name"]}}

    def packages_due(self, horizon_days: int) -> int:
        """How many active top packages would get a work order within the horizon (their
        next visit inside it, none open): for a dry run's count."""
        until = (date.fromisoformat(self.today()) + timedelta(days=horizon_days)).isoformat()
        return sum(1 for p in self.s.nodes(self.org, "WorkPackage")
                   if not p.get("retired") and not self._pause_now(p) and not self._package_parent(p["id"])
                   and (self._package_state(p)["next_visit"] or "9999") <= until)

    def _generate_packages(self, until: str, keep=None) -> dict:
        """Every active top package's turn in generate (``keep``: only those it accepts).
        Each stands alone: one that can't is listed in skipped, and the others go ahead."""
        out: dict = {"work_orders": [], "visits": [], "lines_added": [], "skipped": []}
        today = self.today()
        roots = sorted((p for p in self.s.nodes(self.org, "WorkPackage")
                        if not p.get("retired") and not self._pause_now(p) and not self._package_parent(p["id"])
                        and (keep is None or keep(p))),
                       key=lambda p: (p["name"].lower(), p["id"]))
        for root in roots:
            try:
                self._generate_package(root, until, today, out)
            except Invalid as err:
                logger.warning("maintenance: no work order for package %s in %s: %s", root["id"], self.org, err)
                out["skipped"].append({"package": {"id": root["id"], "name": root["name"]}, "why": str(err)})
            except Exception:  # noqa: BLE001 - one package's trouble mustn't stop the others
                logger.exception("maintenance: work order for package %s in %s failed", root["id"], self.org)
                out["skipped"].append({"package": {"id": root["id"], "name": root["name"]},
                                       "why": "Something went wrong raising its work order. We've been told; "
                                              "the rest went ahead."})
        return out

    # -- reading them --

    @staticmethod
    def _cadence_text(pkg: dict) -> str:
        """A package's cadence in words: "every Saturday", "the first Saturday of every
        3 months", "every 2 weeks after the last visit"."""
        n, unit, pattern = pkg["every"], pkg["unit"], pkg.get("pattern") or {}
        if unit == "hours":
            every = f"every {n:g} operating hour{'s' if n != 1 else ''}"
            return f"{every} after the last visit" if pkg["timing"] == "from_last_visit" else every
        every = f"every {unit[:-1]}" if n == 1 else f"every {n} {unit}"
        months = "every month" if n == 1 else f"every {n} months"
        if pkg["timing"] == "from_last_visit":
            return f"{every} after the last visit"
        if pattern.get("month") or pattern.get("nth") in (5, -5):
            # A named month each year, or a fifth weekday: the shared words (how_often.py).
            return how_often.describe(how_often.rule_of_package(pkg))
        if pattern.get("weekday") and pattern.get("nth"):
            words = {1: "first", 2: "second", 3: "third", 4: "fourth", -1: "last", -2: "second last",
                     -3: "third last", -4: "fourth last"}
            return f"the {words[pattern['nth']]} {pattern['weekday']} of {months}"
        if pattern.get("weekday"):
            return f"every {pattern['weekday']}" if n == 1 else f"every {n} weeks on {pattern['weekday']}"
        if pattern.get("day"):
            d = pattern["day"]
            suffix = "th" if 10 <= d % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(d % 10, "th")
            return f"the {d}{suffix} of {months}"
        return every

    def _package_brief(self, pkg: dict) -> dict:
        """A package in a list: what it's on, when, its status, how many tasks, and (a top
        package) its next visit or open work order with how late it is."""
        chain = self._package_chain(pkg)
        root, status = chain[-1], self._package_status(chain)
        subject = self._package_subject(pkg)
        live = [m for m in pkg.get("members") or []
                if not (self.s.node(self.org, m["task_id"]) or {"retired": True}).get("retired")]
        out = {"id": pkg["id"], "name": pkg["name"], "status": status, "timing": pkg["timing"],
               "cadence": {"every": pkg["every"], "unit": pkg["unit"], **(pkg.get("pattern") or {}),
                           "anchor": pkg["anchor"], "text": self._cadence_text(pkg),
                           # The same cadence in the shape a task's "how often" rule has (how_often.py).
                           "rule": None if pkg["unit"] == "hours" else how_often.rule_of_package(pkg)},
               "tolerance": (root.get("tolerance") and {**root["tolerance"],
                                                        "enforced": root["tolerance"]["unit"] == "days"}),
               "trade": pkg.get("trade", ""), "subject": self._subject_brief(subject),
               # Where it lives is where its tasks meet (subject); the asset they're all on, which
               # any task can join from; and where it was made (its hours counter's position).
               "asset": (self._subject_brief(self.s.node(self.org, self._asset_top(subject["id"])))
                         if subject is not None and subject["label"] == "Position" else None),
               "made_on": self._subject_brief(self._package_made_on(pkg)),
               "parent": {"id": chain[1]["id"], "name": chain[1]["name"]} if len(chain) > 1 else None,
               "layers": [{"id": x["id"], "name": x["name"]} for x in self._package_layers(pkg["id"])],
               "task_count": len(live), "next_visit": None, "open_work_order": None,
               "season": pkg.get("season") and {**pkg["season"], "text": self._season_text(pkg["season"])},
               "in_season": self._in_season(pkg, self.today()), "pause": None, "flags": []}
        if pkg["unit"] == "hours":
            out["cadence"]["by_hours"] = self._hours_view(pkg)
        # A shutdown: its visits take the position (or a set inside it) off-line (shutdowns.py).
        out["shutdown"] = self._shutdown_view(pkg)
        if status == "retired":
            return out
        pause = self._pause_now(pkg)
        if pause:
            out["pause"] = {**pause, "text": f"paused until {date_text(pause['until'], 'exact')}"
                            if pause["until"] else "paused, with no return date"}
            if not pause["until"]:
                out["flags"].append("no_return_date")
        elif pkg.get("paused") and pkg.get("paused_until"):
            # Back by itself on its return date; flagged until someone resumes it (acknowledges).
            out["flags"].append("past_return_date")
            out["pause"] = {"on": pkg.get("paused_on"), "until": pkg["paused_until"], "ended": True,
                            "reason": pkg.get("paused_reason", ""),
                            "text": f"back since {date_text(pkg['paused_until'], 'exact')}"}
        state = self._package_state(root)
        if state["open"]:
            w = state["open"]
            out["open_work_order"] = {"id": w["id"], "number": w["number"], "status": w["status"],
                                      "visit_on": w["visit_on"], **{k: state[k] for k in (
                                          "late", "days_late", "visits_missed", "on_time_until", "paused",
                                          "out_of_season")}}
        if status == "paused" and pause and pause.get("until") and not state["open"]:
            # The first visit once it's back (PLN-RET-01: "None while it's paused" beside its task's
            # "Next planned 21 Dec"): the next visit as planned when that's on or after the return
            # date, else the cadence's first on or after it. Visits inside the pause are skipped.
            planned = state["next_visit"] if root["id"] == pkg["id"] else None
            if planned and planned >= pause["until"]:
                out["after_pause"] = planned
            else:
                try:
                    found = self._cadence(pkg).on_or_after(pause["until"])
                except Exception:  # noqa: BLE001 - a cadence that can't be dated leaves it unsaid
                    found = None
                out["after_pause"] = found and found.isoformat()
        if status != "active":
            return out
        if root["id"] == pkg["id"]:
            out["next_visit"] = state["next_visit"] or (self._package_upcoming(root) or [(None, None)])[0][0]
        else:
            cad = self._cadence(pkg)
            if state["open"]:
                found = cad.after(state["open"].get("covers_to") or state["open"]["visit_on"])
            else:
                found = cad.on_or_after(state["next_visit"] or self.today())
            out["next_visit"] = found and found.isoformat()
        if pkg["unit"] == "hours" and out["next_visit"]:
            out["next_visit_hours"] = self._cadence(pkg).hours_on(out["next_visit"])
        out["next"] = self._package_next(pkg, out)
        return out

    def _package_next(self, pkg: dict, out: dict) -> dict:
        """A package's next visit, only when that's known (next_due.package_next)."""
        kind = None
        if pkg["unit"] == "hours":
            cad = self._cadence(pkg)
            if out.get("next_visit"):
                cad.on_or_after(self.today())
            kind = (cad.basis or {}).get("kind")
        return _next_due.package_next(out, kind)

    def _hours_view(self, pkg: dict) -> dict:
        """A package by operating hours: the counter it goes by, the reading it counts from,
        the latest reading, and how its visits are put on dates (basis: the readings, the
        operating plan, or the counter's recent rate)."""
        cad = self._cadence(pkg)
        last = cad.readings[-1] if cad.readings else None
        cad.on_or_after(self.today())  # dates the next visit, so the basis is known
        return {"counter": cad.counter and {"id": cad.counter["id"], "name": cad.counter.get("name", "")},
                "anchor_reading": cad.anchor_reading,
                "reading": last and {"value": last["value"], "on": last["on"][:10]},
                "basis": cad.basis, "note": cad.note,
                "text": f"every {cad.every:g} h on {cad.counter.get('name', 'the hours counter') if cad.counter else 'the hours counter'}, "
                        f"from {cad.anchor_reading:,.6g} h"}

    @staticmethod
    def _season_text(season: dict) -> str:
        if season.get("months"):
            return "in " + ", ".join(_MONTHS[mo - 1] for mo in season["months"])
        def words(md):
            return f"{int(md[3:])} {_MONTHS[int(md[:2]) - 1]}"
        return f"from {words(season['start'])} to {words(season['end'])}"

    def packages(self, status=None, position_id=None, location_id=None) -> dict:
        """Every work package (status: active, paused, retired or all; default: all but
        retired), top packages first with their layers after them, and how many work
        orders from them are open and late. position_id / location_id: only the
        packages there or inside it, or holding a task there (a package on the site
        that bundles a pump's check shows on the pump), each top with its layers."""
        if status not in (None, "", "all", "active", "paused", "retired"):
            raise Invalid("status is active, paused, retired or all.")
        scope = self._read_scope(position_id, location_id)
        if scope is _NO_TASKS:
            return {"packages": [], "open_work_orders": 0, "late": 0}
        found = self.s.nodes(self.org, "WorkPackage")
        if scope is not None:
            found = [p for p in found if self._package_touches(self._package_chain(p)[-1], scope)]
        rows = [self._package_brief(p) | {"rollup": self._package_rollup(p)} for p in found]
        rows = [r for r in rows if (status in ("all", r["status"])) or (not status and r["status"] != "retired")]
        rows.sort(key=lambda r: ((r["parent"] or {}).get("name", r["name"]).lower(), r["parent"] is not None,
                                 r["name"].lower(), r["id"]))
        opened = [r["open_work_order"] for r in rows if r["open_work_order"] and r["parent"] is None]
        return {"packages": rows, "open_work_orders": len(opened), "late": sum(1 for w in opened if w["late"])}

    def task_table(self, position_id=None, location_id=None, limit: int = 5000, within=None) -> dict:
        """Every live task on a position or location and everything inside it (the
        Explorer's LSA tab: a table to search, sort and package from), one row
        each: where it is, the failure modes it prevents (each with its function ›
        functional failure), its kind (the decision's outcome), interval or trigger,
        trade, next due, its package (if any), whether it can join one (an item's
        task, a task by use and a round can't: ``why_not``), what it needs
        (``resources``: its LSA record) and its ``instructions``. Everything inside is the
        Explorer's roll-up (``subtree_ids``), at any depth; ``within``: the asset opened, so
        nothing from another asset is listed."""
        scope = self._read_scope(position_id, location_id)
        if scope is None and within not in (None, ""):
            # The whole asset opened (the Explorer's Maintenance tab: its tree of tasks).
            scope = self._read_scope(str(within), None)
        if scope is None:
            raise Invalid("Give position_id or location_id (or within, the asset opened).")
        if scope is _NO_TASKS:
            # A row that holds no tasks (an item, a unit): an empty table, not an error.
            return {"scope": None, "tasks": [], "total": 0, "truncated": False, "design": False}
        inside = self.subtree_ids(scope["id"], within)
        index = self._rcm_index()
        modes_of: dict[str, list] = {}
        for mode_id, found in index["tasks_of"].items():
            for t in found:
                modes_of.setdefault(t["id"], []).append(index["mode"][mode_id])
        packages = self._package_index()
        rows = []
        designs = self._design_ids()
        for task in self.s.nodes(self.org, "Task"):
            if task.get("retired"):
                continue
            subject = _subject(self.s, self.org, task)
            if subject is None or subject.get("retired") or subject["label"] not in ("Position", "Location"):
                continue
            if subject["id"] not in inside:
                continue
            modes = []
            kind = task.get("outcome")
            for fm in modes_of.get(task["id"], []):
                ff_id = index["ff_of"].get(fm["id"])
                fn_id = index["ff_fn"].get(ff_id) if ff_id else index["direct_of"].get(fm["id"])
                fn, ff = index["fn"].get(fn_id) if fn_id else None, index["ff"].get(ff_id) if ff_id else None
                modes.append({"id": fm["id"], "text": fm["text"], "function": fn and fn.get("text"),
                              "failure": ff and ff.get("text")})
                if not kind:
                    member = next((o for o in fm.get("outcomes") or [] if o.get("task_id") == task["id"]), None)
                    kind = (member or {}).get("outcome") or fm.get("outcome")
            view = self._task_view(task)
            why_not = None
            if _norm_unit(task["unit"]) == "hours":
                why_not = None  # joins a package by operating hours on its position
            elif not _is_calendar(task["unit"]) or (task.get("also_unit") and not _is_calendar(task["also_unit"])):
                why_not = "by use: it goes by its counter (only operating hours have packages)"
            elif task.get("include_positions"):
                why_not = "a round: it stays on its own"
            if subject["id"] in designs:
                why_not = "a product's design: packaged on the items built from it"
            entry = packages.get(task["id"])
            pkg = None
            if entry:
                on = self._package_subject(entry["package"])
                pkg = {"id": entry["package"]["id"], "name": entry["package"]["name"],
                       "subject": self._subject_brief(on)}
            brief = self._subject_brief(subject)
            if subject["label"] == "Position":
                brief["within"] = self._within(subject["id"])
            rows.append({"id": task["id"], "name": task["name"], "subject": brief,
                         "modes": modes, "kind": kind, "interval": task.get("interval"), "unit": task.get("unit"),
                         "rule_text": task.get("rule") and how_often.describe(task["rule"]),
                         "rule_kind": (task.get("rule") or {}).get("kind"),
                         "trigger": self._trigger_view(task.get("trigger")) if task.get("trigger") else None,
                         "on_event": _on_event_only(task), "trade": task.get("trade", ""),
                         "next_due": view["next_due"], "overdue": bool(view["overdue"]), "package": pkg,
                         # Next due only when it's known: {on, at_reading, unit, basis, why, overdue}.
                         "next": view["next"],
                         # Where a date by use came from (the operating plan, or the meter's recent rate).
                         "due_basis": next((lim["basis"]["text"] for lim in view["limits"]
                                            if lim.get("basis") and lim.get("next_due") == view["next_due"]), None),
                         "why_not": why_not, "resources": view["resources"],
                         "instructions": task.get("instructions") or "",
                         # Where it came from: an RCM decision's (no source of its own) or added
                         # directly (manual, oem, statutory, other, with its reference).
                         "source": view["source"], "reference": view["reference"],
                         "cost": view["cost"],
                         # A supporting task's marker (supporting.py): "Supports × 2"; null otherwise.
                         "support": (view.get("support") or {}).get("marker")})
        rows.sort(key=lambda r: (r["subject"]["name"].lower(), r["name"].lower(), r["id"]))
        # A product's design (or one of its design locations): its programme, packaged on the built items.
        return {"scope": self._subject_brief(scope), "tasks": rows[:limit], "total": len(rows),
                "truncated": len(rows) > limit, "design": scope["id"] in designs or bool(scope.get("design_of"))}

    def _read_scope(self, position_id=None, location_id=None):
        """A read's scope (the task table, the packages list), forgiving of which name the
        id came under: a position named as location_id or the other way round is read as
        what it is; a row that holds no tasks or packages (an item, a unit) gives
        ``_NO_TASKS``, an empty answer. An id nothing has is still not found."""
        if position_id not in (None, "") and location_id not in (None, ""):
            raise Invalid("Give position_id or location_id, not both.")
        given = position_id if position_id not in (None, "") else location_id
        if given in (None, ""):
            return None
        node = self.s.node(self.org, str(given))
        if node is None:
            raise NotFound(str(given))
        if node.get("retired") or node["label"] not in ("Position", "Location"):
            return _NO_TASKS
        return node

    def _package_scope(self, position_id=None, location_id=None) -> dict | None:
        """The position or location a read is limited to (None: the whole workspace)."""
        if position_id not in (None, "") and location_id not in (None, ""):
            raise Invalid("Give position_id or location_id, not both.")
        if position_id not in (None, ""):
            return self._get(str(position_id), "Position")
        if location_id not in (None, ""):
            return self._get(str(location_id), "Location")
        return None

    def _package_touches(self, root: dict, scope: dict) -> bool:
        """Whether a top package is on ``scope`` or inside it, or one of its (or its
        layers') tasks is."""
        memo = self._memo.setdefault("package_touches", {})
        key = (root["id"], scope["id"])
        if key in memo:
            return memo[key]
        subject = self._package_subject(root)
        hit = subject is not None and self._in_area(scope, subject)
        if not hit:
            for pkg in self._package_tree(root):
                for member in pkg.get("members") or []:
                    task = self.s.node(self.org, member["task_id"], "Task")
                    on = task and _subject(self.s, self.org, task)
                    if on and self._in_area(scope, on):
                        hit = True
                        break
                if hit:
                    break
        memo[key] = hit
        return hit

    def package(self, package_id: str) -> dict:
        """A package in full: its cadence, tolerance, layers, its tasks (each with its visit
        rule, what it covers, last done and next due), its open visit and next six
        visits (a top package's, with the tasks on each) and its recent work orders (a finished one with
        what was done: done)."""
        pkg = self._get(str(package_id or ""), "WorkPackage")
        out = {**self._package_brief(pkg), "notes": pkg.get("notes", ""), "created": pkg.get("created"),
               "visit_cost": pkg.get("visit_cost"),
               "paused_reason": pkg.get("paused_reason", "") if pkg.get("paused") else "",
               "retired_reason": pkg.get("retired_reason", "") if pkg.get("retired") else ""}
        names = {}
        rows = []
        for member in pkg.get("members") or []:
            task = self.s.node(self.org, member["task_id"], "Task")
            if task is None:
                continue
            names[task["id"]] = task["name"]
            view = self._task_view(task)
            if view["subject"] and view["subject"]["kind"] == "position":
                view["subject"]["within"] = self._within(view["subject"]["id"])
            rows.append({"task_id": task["id"], "name": task["name"], "subject": view["subject"],
                         "interval": task["interval"], "unit": task["unit"], "trade": task.get("trade", ""),
                         "rule_text": task.get("rule") and how_often.describe(task["rule"]),
                         "visit_rule": member.get("visit_rule", "every"), "every_nth": member.get("every_nth"),
                         "suppresses": list(member.get("suppresses") or []), "retired": bool(task.get("retired")),
                         "last_done": task.get("last_done"), "next_due": view["next_due"],
                         "overdue": view["overdue"], "owed": self._owed(task),
                         "overdue_before_package": view.get("overdue_before_package"),
                         "open_work_order": view["open_work_order"]})
        for row in rows:
            row["suppresses"] = [{"id": sid, "name": names.get(sid) or (self.s.node(self.org, sid) or {}).get("name")}
                                 for sid in row["suppresses"]]
        out["tasks"] = rows
        # What the visit needs to bring: its live tasks' LSA records added up.
        out["rollup"] = self._package_rollup(pkg)
        root = self._package_chain(pkg)[-1]
        out["work_orders"] = [self._wo_brief(w) for w in sorted(
            (w for w in self.s.inn(self.org, root["id"], "RAISED_FROM") if w["label"] == "WorkOrder"),
            key=lambda w: w["number"], reverse=True)[:10]]
        for row in out["work_orders"]:
            # A finished visit says what was done on it (its outcome).
            if row["status"] in DONE_STATUSES:
                row["done"] = self._wo_done(row["id"])
        out["next_visits"] = []
        if out["status"] == "active" and root["id"] == pkg["id"]:
            out["next_visits"] = self._package_next_visits(root, 6)
        return out

    # -- proposing packages from the decided tasks --

    _BUCKETS = (("weekly", 7.0, 1, "weeks"), ("fortnightly", 14.0, 2, "weeks"), ("monthly", 30.4375, 1, "months"),
                ("quarterly", 91.3125, 3, "months"), ("6-monthly", 182.625, 6, "months"),
                ("yearly", 365.25, 1, "years"))

    def _bucket(self, task: dict) -> tuple[str, int, str]:
        """A calendar task's cadence bucket, within ±10%: (name, every, unit)."""
        unit = _norm_unit(task["unit"])
        days = task["interval"] * _DAYS_PER[unit]
        for name, length, every, bucket_unit in self._BUCKETS:
            if abs(days - length) <= 0.1 * length:
                return name, every, bucket_unit
        years = days / 365.25
        if years > 1.5 and abs(years - round(years)) <= 0.1 * round(years):
            return f"{round(years)}-yearly", round(years), "years"
        if float(task["interval"]).is_integer():
            return f"every {task['interval']:g} {unit}", int(task["interval"]), unit
        return f"every {task['interval']:g} {unit}", max(1, round(days)), "days"

    def _area_of(self, subject: dict) -> dict:
        """Where a task is, for grouping: its location (set or inherited), else the top of
        its position tree."""
        if subject["label"] == "Location":
            return subject
        loc = self._located(subject["id"])[0]
        if loc:
            return loc
        top = subject
        for aid in self._ancestor_ids(subject["id"]):
            node = self.s.node(self.org, aid)
            if node and node["label"] == "Position":
                top = node
        return top

    def _common_position(self, position_ids: list[str]) -> str:
        """The lowest position every one of these is (or is inside)."""
        chains = [[pid, *self._ancestor_ids(pid)] for pid in position_ids]
        shared = set(chains[0]).intersection(*map(set, chains[1:]))
        return next((pid for pid in chains[0] if pid in shared
                     and (self.s.node(self.org, pid) or {}).get("label") == "Position"), position_ids[0])

    def propose_packages(self, position_id=None, location_id=None, weekday=None) -> dict:
        """Drafts of work packages from the live tasks on positions and locations that are
        in no package (an item's task follows its item, and a task by use goes by its
        counter: both are left out): grouped by cadence (within ±10%: weekly,
        fortnightly, monthly, quarterly, 6-monthly, yearly, multi-year), area (the
        location, else the top of the position tree) and trade, each named, with a
        ready create and warnings. position_id / location_id: only that branch or area.
        weekday: visits on that day, with the longer cadences as layers on the
        shortest in each area and trade (see _layered). Saves nothing."""
        scope = self._package_scope(position_id, location_id)
        if weekday not in (None, ""):
            weekday = str(weekday).strip().lower()
            if weekday not in _WEEKDAY_NAMES:
                raise Invalid("weekday is a day of the week: monday to sunday.")
        index = self._package_index()
        today = self.today()
        groups: dict = {}
        left_out, packaged = [], 0
        designs = self._design_ids()
        for task in sorted(self.s.nodes(self.org, "Task"), key=lambda t: (t["name"].lower(), t["id"])):
            subject = _subject(self.s, self.org, task)
            if task.get("retired") or subject is None or subject.get("retired"):
                continue
            if scope is not None and not self._in_area(scope, subject):
                continue
            if task["id"] in index:
                packaged += 1
                continue
            brief = {"id": task["id"], "name": task["name"], "subject": self._subject_brief(subject)}
            if subject["label"] == "Item":
                left_out.append({**brief, "why": "an item's task: it follows the serial number"})
                continue
            if subject["id"] in designs:
                left_out.append({**brief, "why": "a product's design: packaged on the items built from it"})
                continue
            if not _is_calendar(task["unit"]) or (task.get("also_unit") and not _is_calendar(task["also_unit"])):
                left_out.append({**brief, "why": "by use: it goes by its counter, on its own"})
                continue
            if task.get("include_positions"):
                left_out.append({**brief, "why": "a round: it stays on its own"})
                continue
            bucket, every, unit = self._bucket(task)
            area = self._area_of(subject)
            key = (bucket, area["id"], task.get("trade", ""))
            group = groups.setdefault(key, {"bucket": bucket, "every": every, "unit": unit, "area": area,
                                            "trade": task.get("trade", ""), "tasks": []})
            view = self._task_view(task)
            group["tasks"].append({**brief, "interval": task["interval"], "unit": task["unit"],
                                   "next_due": view["scheduled_due"], "open_work_order": view["open_work_order"],
                                   "why": f"every {task['interval']:g} {task['unit']}: {bucket}"})
        order = {name: i for i, (name, *_rest) in enumerate(self._BUCKETS)}
        drafts = []
        for key in sorted(groups, key=lambda k: (groups[k]["area"]["name"].lower(), order.get(k[0], 99), k[0], k[2])):
            g = groups[key]
            area = g["area"]
            shapes = sorted({f"{t['interval']:g} {t['unit']}" for t in g["tasks"]})
            warnings = []
            if len(shapes) > 1:
                warnings.append(f"Mixes {', '.join(shapes)}: they drift apart (a month is 28 to 31 days), so on one "
                                "visit some would be early or late by their own interval. Consider giving them the "
                                "same interval.")
            for t in g["tasks"]:
                if t["open_work_order"]:
                    warnings.append(f"{t['name']} has its own open work order #{t['open_work_order']['number']}: it "
                                    "joins the package's visits once that closes or is cancelled.")
            dues = sorted(t["next_due"] for t in g["tasks"] if t["next_due"])
            anchor = max(dues[0], today) if dues else today
            name = shortened(f"{area['name']} {g['bucket']} check" + (f" ({g['trade']})" if g["trade"] else ""))[0]
            where = {"location_id": area["id"]} if area["label"] == "Location" else {
                "position_id": self._common_position([t["subject"]["id"] for t in g["tasks"]])}
            drafts.append({"name": name, "cadence": g["bucket"], "trade": g["trade"],
                           "area": {"kind": area["label"].lower(), "id": area["id"], "name": area["name"]},
                           "tasks": g["tasks"], "warnings": warnings,
                           "create": {"name": name, **where, "timing": "fixed", "every": g["every"],
                                      "unit": g["unit"], "anchor": anchor,
                                      "tasks": [t["id"] for t in g["tasks"]],
                                      **({"trade": g["trade"]} if g["trade"] else {})}})
        if weekday:
            drafts = self._layered(drafts, weekday)
            return {"drafts": drafts, "left_out": left_out, "already_in_packages": packaged, "saved": False,
                    "weekday": weekday,
                    "note": "Nothing was saved. Show the drafts to the user. A layer's create has parent_id "
                            "'@<its top's ref>': send the agreed ones as one maintenance apply, each operation "
                            "with ref set to its draft's ref, tops before their layers."}
        return {"drafts": drafts, "left_out": left_out, "already_in_packages": packaged, "saved": False,
                "note": "Nothing was saved. Show the drafts to the user; each create is ready for maintenance "
                        "packages.create once they've agreed it (several at once: maintenance apply)."}

    @staticmethod
    def _on_weekday(every: int, unit: str, weekday: str) -> dict | None:
        """A draft's cadence on a weekday: weeks on it (every 4 weeks on Saturday),
        months and years on its first in the month (the first Saturday of every 3
        months). None for one that can't be (every 10 days)."""
        if unit == "days":
            if every % 7:
                return None
            every, unit = every // 7, "weeks"
        if unit == "weeks":
            return {"every": every, "unit": "weeks", "weekday": weekday}
        months = every * (12 if unit == "years" else 1)
        return {"every": months, "unit": "months", "weekday": weekday, "nth": 1}

    def _layered(self, drafts: list[dict], weekday: str) -> list[dict]:
        """Flat drafts as visits on ``weekday``: in each area and trade, the shortest
        cadence is a top package and each longer one that falls on its visits is a
        layer on it (weekly on Saturdays; monthly on the first Saturday; quarterly,
        yearly on the first Saturday of every 3 or 12 months). A cadence that doesn't
        fall on them (monthly on a fortnightly package) is a top of its own, with
        its own layers. Each draft gets ref, layer_of (its top's ref or None) and
        cadence (in words); a layer's create has parent_id '@<ref>'."""
        groups: dict = {}
        for d in drafts:
            groups.setdefault((d["area"]["id"], d["trade"]), []).append(d)
        out: list[dict] = []
        n = 0
        for group in groups.values():
            shaped = []
            for d in group:
                c = d["create"]
                on = self._on_weekday(c["every"], c["unit"], weekday)
                fields = None
                if on:
                    fields = self._cadence_fields("fixed", on["every"], on["unit"], on["weekday"], on.get("nth"),
                                                  None, c["anchor"])
                shaped.append((d, on, fields))
            # Shortest first: a fixed visit length per draft, by its cadence.
            per = {"days": 1, "weeks": 7, "months": 30.4375, "years": 365.25}
            shaped.sort(key=lambda x: x[0]["create"]["every"] * per[x[0]["create"]["unit"]])
            remaining = shaped
            while remaining:
                (top, on, fields), rest = remaining[0], remaining[1:]
                n += 1
                ref = f"p{n}"
                create = {**top["create"], **(on or {})}
                if fields:
                    create["anchor"] = fields["anchor"]
                top_pkg = {"name": top["name"], **fields} if fields else None
                out.append({**top, "ref": ref, "layer_of": None, "create": create,
                            "cadence_text": self._cadence_text(top_pkg or {**create, "timing": "fixed"})})
                left = []
                visit = [t["subject"]["id"] for t in top["tasks"]]
                for d, d_on, d_fields in rest:
                    if top_pkg is None or d_fields is None:
                        left.append((d, d_on, d_fields))
                        continue
                    # Anchored on the top's first visit on or after its own first due date, so its
                    # cycle starts on one of the top's visits (never a cycle later).
                    due = max(d_fields["anchor"], top_pkg["anchor"])
                    first = self._calendar_cadence(top_pkg).on_or_after(due)
                    layer = {**d_fields, "anchor": first.isoformat() if first is not None else due}
                    try:
                        self._check_layer_dates(layer, top_pkg, d["name"])
                    except Invalid:
                        left.append((d, d_on, d_fields))
                        continue
                    n += 1
                    c = {k: v for k, v in d["create"].items() if k not in ("position_id", "location_id")}
                    out.append({**d, "ref": f"p{n}", "layer_of": ref,
                                "create": {**c, **d_on, "anchor": layer["anchor"], "parent_id": f"@{ref}"},
                                "cadence_text": self._cadence_text({**layer, "name": d["name"]})})
                    visit += [t["subject"]["id"] for t in d["tasks"]]
                # A layer's tasks must be on its top's position or inside it: the top goes
                # on the lowest position that holds the whole visit, not only its own tasks.
                if "position_id" in create and len(visit) > len(top["tasks"]):
                    create["position_id"] = self._common_position(visit)
                remaining = left
        return out

    MAX_BATCH_PACKAGES = 50

    def create_packages(self, packages) -> dict:
        """Several packages in one go (the drafts of propose_packages with a weekday,
        as the user ticked and named them): [{ref?, ...create_package's arguments}],
        where a layer's parent_id may be '@<an earlier one's ref>'. Every one is first
        made on a throwaway copy of the workspace: with any refusal nothing is written
        and the error names which. Returns {created: [{ref, id, name, layer_of}]}."""
        items = _list(packages, "packages", self.MAX_BATCH_PACKAGES)
        if not items:
            raise Invalid("Tick at least one package to make.")
        from backend.maintenance.store import scratch_copy

        rehearsal = Maintenance(scratch_copy(self.s, self.org), self.org, self.actor, limited=self.limited,
                                time_zone=self.time_zone)
        rehearsal._create_package_batch(items)
        return {"created": self._create_package_batch(items)}

    _BATCH_FIELDS = ("name", "position_id", "location_id", "parent_id", "timing", "every", "unit", "weekday", "nth",
                     "day", "anchor", "tolerance", "tolerance_unit", "trade", "notes", "tasks", "season",
                     "anchor_reading")

    def _create_package_batch(self, items: list) -> list[dict]:
        made: dict = {}
        out = []
        for i, item in enumerate(items, 1):
            if not isinstance(item, dict):
                raise Invalid("Each package is an object: {ref?, name, position_id or location_id or parent_id, ...}.")
            args = {k: item.get(k) for k in self._BATCH_FIELDS if item.get(k) not in (None, "")}
            parent = args.get("parent_id")
            if isinstance(parent, str) and parent.startswith("@"):
                if parent[1:] not in made:
                    raise Invalid(f"Package {i} ({item.get('name') or 'no name'}) is a layer on {parent}, which "
                                  "isn't an earlier package in the list: put its top package first.")
                args["parent_id"] = made[parent[1:]]
            try:
                pkg = self.create_package(**args)
            except Invalid as err:
                raise Invalid(f"Nothing was made: package {i} ({item.get('name') or 'no name'}): {err}") from None
            if item.get("ref"):
                made[str(item["ref"])] = pkg["id"]
            out.append({"ref": item.get("ref"), "id": pkg["id"], "name": pkg["name"],
                        "layer_of": parent if isinstance(parent, str) and parent.startswith("@") else None})
        return out

    def _also_limit(self, also_interval, also_unit, current_unit=None) -> dict:
        """A task's second limit, whichever comes first: {} with none given, both
        None to remove it (0 or less)."""
        if also_interval is None:
            return {}
        try:
            also_number = float(also_interval)
        except (TypeError, ValueError, OverflowError):
            raise Invalid("The second limit must be a number.")
        if also_number <= 0:
            return {"also_interval": None, "also_unit": None}
        unit = _unit(also_unit or current_unit, "months")
        return {"also_unit": unit, "also_interval": _interval(also_number, unit, "second limit")}

    def _counter(self, point_id: str) -> dict:
        point = self._live_point(point_id)
        if point.get("kind") != "counter":
            raise Invalid("A task by use goes by a counter, not a condition point.")
        return point

    def _mode_served_from(self, position_id: str, failure_mode_id) -> dict:
        """A live failure mode a task on ``position_id`` may serve: on that
        position, or on a position inside it."""
        if self.s.node(self.org, str(failure_mode_id), "FailureMode") is None:
            raise Invalid("There's no failure mode with that id in this workspace.")
        fm, on = self._live_mode(str(failure_mode_id))
        if on["id"] != position_id and position_id not in self._ancestor_ids(on["id"]):
            here = self.s.node(self.org, position_id) or {}
            raise Invalid(f"{fm['text']} is on {on['name']}: a task on {here.get('name') or 'this position'} can "
                          "prevent a failure mode on it or on a position inside it, not that one.")
        return fm

    def _task_link(self, position_id: str, failure_mode_id, task: dict | None = None) -> dict:
        """The changes that link a task to a failure mode on its position (or on a
        position inside it), as its only link; or unlink it: ''."""
        if not failure_mode_id:
            return {"failure_mode_id": None}
        return {"failure_mode_id": self._mode_served_from(position_id, failure_mode_id)["id"]}

    def _task_links(self, position_id: str, failure_mode_ids) -> list[str]:
        """The failure modes a new task prevents (each on the position or inside it)."""
        if not isinstance(failure_mode_ids, (list, tuple)):
            raise Invalid("failure_mode_ids is a list of failure mode ids.")
        out: list[str] = []
        for mode_id in failure_mode_ids:
            fid = self._mode_served_from(position_id, mode_id)["id"]
            if fid not in out:
                out.append(fid)
        return out

    WHILE_STORED = ("run", "pause")

    def _subject_checks(self, node: dict, unit: str, also_unit, failure_mode_id=None, while_stored=None,
                        include_positions=None) -> dict:
        """The settings that depend on what a task is on, checked: an item's task may pause
        while the item is stored; a location's goes by the calendar (a place counts no use)
        and may list the positions there on its work orders; only a position's task can
        prevent one of its failure modes. Returns the payload fields."""
        kind = node["label"]
        if failure_mode_id and kind != "Position":
            raise Invalid("Failure modes are on positions: only a position's task can prevent one.")
        if kind == "Location" and any(u and not _is_calendar(u) for u in (unit, also_unit)):
            raise Invalid("A location's task goes by the calendar (days, weeks, months, years): a place "
                          "counts no use. Put a task by use on the position or the item.")
        out = {}
        if while_stored not in (None, ""):
            if kind != "Item":
                raise Invalid("while_stored is for an item's task (what happens while the item is in a store).")
            if while_stored not in self.WHILE_STORED:
                raise Invalid("while_stored is run (it keeps falling due) or pause (the days out of a "
                              "position don't count).")
            out["while_stored"] = while_stored
        if include_positions not in (None, ""):
            flag = _flag_value(include_positions, "include_positions")
            if flag and kind != "Location":
                raise Invalid("include_positions is for a location's task (a round of the positions there).")
            if kind == "Location":
                out["include_positions"] = flag
        return out

    def _first_due_of(self, start, unit, also_unit=None) -> dict:
        """A task's start (the date it first falls due) checked: {first_due} or {} when not given.
        Only a calendar task has one: a task by use falls due on its counter."""
        if start in (None, ""):
            return {}
        if not _is_calendar(unit) and not (also_unit and _is_calendar(also_unit)):
            raise Invalid(f"A start date is for a task by the calendar; this one goes by {unit}.")
        return {"first_due": _day(start, "start date")}

    def _task_counter(self, point_id: str, node: dict, units) -> dict:
        """A counter chosen for a task, checked, in its unit: a position's task may
        count one on the position, a position above or below it, or the item fitted
        to one of those (as tasks.update and a move allow); an item's task its own."""
        point = self._counter(point_id)
        on = self.s.out(self.org, point_id, "ON")
        if node["label"] == "Position":
            if self._point_fit(point, node["id"]) is None:
                raise Invalid(f"{point['name']} isn't on {node['name']}, a position above or below it, or the item "
                              "fitted to one of those: pick one that is.")
        elif not on or on[0]["id"] != node["id"]:
            raise Invalid(f"The counter must be on the same {node['label'].lower()} as the task.")
        if _norm_unit(point.get("unit")) not in units:
            by_use = [u for u in units if u and not _is_calendar(u)]
            raise Invalid(f"{point['name']} counts {point.get('unit')}, but the task goes by "
                          f"{' or '.join(by_use) if by_use else 'the calendar'}.")
        return point

    def create_task(self, position_id: str | None, name, interval, unit="months", outcome=None, also_interval=None,
                    also_unit=None, point_id=None, instructions="", checklist=None, source="manual", reference="",
                    failure_mode_id=None, last_done=None, trade="", item_id=None, location_id=None,
                    while_stored=None, include_positions=None, failure_mode_ids=None, trigger=None,
                    start=None, rule=None) -> dict:
        """A scheduled task added directly (not an RCM decision's): from the maker's manual (source 'oem'),
        a law or standard ('statutory'), your own practice ('manual') or elsewhere
        ('other'). It's scheduled and raises work orders like a task from RCM. outcome
        says what kind of task it is (as an RCM decision would): fixed_interval (replace
        or restore: the class's non-repairable model proposes its interval and plan_economics costs
        it), failure_finding, on_condition, or None for other routine work.

        What it's on (exactly one):
        * position_id: the job (a functional location). It stays with the slot and counts
          again from each new item fitted. The default, and what RCM gives.
        * item_id: the serial-numbered thing, wherever it goes (statutory inspection of a
          pressure vessel or lifting gear, calibration, warranty servicing, a rotable's
          overhaul, preserving a spare in store). By use, it counts the item's own counter,
          else the use it has had at each position it was fitted to. while_stored: run
          (default: calendar time keeps counting in a store) or pause.
        * location_id: a place (an inspection round, Ex inspections, a building check). By
          the calendar only; include_positions puts a line for each position there on the
          checklist of the work orders it raises.

        trigger: raised by an event as well as, or instead of, the interval (set_task_trigger).
        A task raised only by its trigger needs no interval (it keeps 12 months, unused).

        start: the date it first falls due (a summer task made in November, first due in
        October), then every interval after; left out, one interval from today (or from
        last_done)."""
        node, ref = self._subject_ref("task", position_id, item_id, location_id)
        name = _text(name, "task's name", required=True)
        checked_trigger = self._checked_trigger(trigger)
        if interval in (None, "") and checked_trigger and not checked_trigger.get("with_interval"):
            interval, unit = 12, "months"
        if rule not in (None, "", {}):
            # A pattern (how_often.py): its interval and unit follow it.
            try:
                interval, unit = how_often.interval_of(how_often.check_rule(rule))
            except ValueError as err:
                raise Invalid(str(err)) from None
        unit = _unit(unit, "months")
        interval = _interval(interval, unit)
        if outcome in ("", None):
            outcome = None
        elif outcome not in SCHEDULED_OUTCOMES:
            raise Invalid(f"The outcome is one of {', '.join(SCHEDULED_OUTCOMES)}, or none.")
        if source not in TASK_SOURCES:
            raise Invalid(f"The source is one of {', '.join(TASK_SOURCES)}.")
        payload = {"id": new_id(), **ref, "name": name, "outcome": outcome,
                   "interval": interval, "unit": unit, "start": self.today(),
                   "source": source, "reference": _text(reference, "reference"),
                   "instructions": _text(instructions, "instructions"), "checklist": _checklist(checklist),
                   "trade": _text(trade, "trade")}
        payload |= {k: v for k, v in self._also_limit(also_interval, also_unit).items() if v is not None}
        payload |= self._subject_checks(node, unit, payload.get("also_unit"), failure_mode_id, while_stored,
                                        include_positions)
        payload |= self._first_due_of(start, unit, payload.get("also_unit"))
        if point_id:
            self._task_counter(point_id, node, (unit, payload.get("also_unit")))
            payload["point_id"] = point_id
        if node["label"] == "Position":
            # The failure modes it prevents: one (failure_mode_id), or several
            # (failure_mode_ids; the first is failure_mode_id too, for older code).
            linked = self._task_links(node["id"], failure_mode_ids) if failure_mode_ids else []
            if failure_mode_id:
                one = self._task_link(node["id"], failure_mode_id)["failure_mode_id"]
                linked = [one, *(x for x in linked if x != one)]
            payload["failure_mode_id"] = linked[0] if linked else None
            if len(linked) > 1:
                payload["failure_mode_ids"] = linked
        elif failure_mode_ids:
            raise Invalid("Failure modes are on positions: only a position's task can prevent one.")
        done = None
        if last_done not in (None, ""):
            done = _day(last_done, "last done date")
            if done > self.today():
                raise Invalid("Last done can't be in the future.")
        self._quota("Task", MAX_TASKS)
        self._emit("task.added", payload)
        if checked_trigger:
            self._emit("task.trigger_set", {"id": payload["id"], "trigger": checked_trigger})
        if rule not in (None, "", {}):
            self.set_task_rule(payload["id"], rule)
        if done:
            self.set_last_done(payload["id"], done)
        return self._task_view(self._get(payload["id"], "Task"))

    def update_task(self, task_id: str, name=None, interval=None, unit=None, also_interval=None,
                    also_unit=None, point_id=None, instructions=None, checklist=None, failure_mode_id=None,
                    source=None, reference=None, outcome=..., trade=None, while_stored=None,
                    include_positions=None, last_done_reading=None, trigger=..., start=None, rule=...) -> dict:
        """Change a task. start: the date it next falls due, then every interval after ('' goes
        back to one interval from when it was last done, or made). trigger: what raises it besides its interval (set_task_trigger); None
        clears it. also_interval / also_unit add a second limit, whichever comes
        first (500 hours or 6 months); also_interval 0 removes it. point_id picks the
        measurement a task by use counts ('' : its position's, or item's, counter in its
        unit): for a position's task, one in its unit on the position, above or below
        it, or on the item fitted to one of those; for an item's, its own. A task done
        before takes its last-done reading on the new one: last_done_reading, or left
        out, worked out from the last-done date (marked an estimate). failure_mode_id links a position's task to one of the position's failure
        modes ('' unlinks). trade: who may do it ("licensed electrician"); its work orders
        carry it. while_stored (an item's task): run or pause. include_positions (a
        location's task): list the positions there on its work orders."""
        task = self._get(task_id, "Task")
        if task.get("retired"):
            raise Invalid("That task has been retired.")
        subject = _subject(self.s, self.org, task)
        changes = self._also_limit(also_interval, also_unit, task.get("also_unit"))
        if instructions is not None:
            changes["instructions"] = _text(instructions, "instructions")[:4000]
        if checklist is not None:
            changes["checklist"] = _checklist(checklist)
        if trade is not None:
            changes["trade"] = _text(trade, "trade")
        if name is not None:
            changes["name"] = _text(name, "task's name", required=True)
        if unit is not None:
            changes["unit"] = _unit(unit, "days")
        if interval is not None:
            changes["interval"] = _interval(interval, changes.get("unit", task["unit"]))
        elif "unit" in changes:
            _interval(task["interval"], changes["unit"])  # the interval must still make sense in the new unit
        new_unit, new_also = changes.get("unit", task["unit"]), changes.get("also_unit", task.get("also_unit"))
        changes |= self._subject_checks(subject, new_unit, new_also, None, while_stored, include_positions)
        if point_id is not None:
            use = next((u for u in (new_unit, new_also) if u and not _is_calendar(u)), None)
            if point_id:
                if subject["label"] == "Position" and use:
                    self._check_point_for(point_id, task, subject, use)
                elif subject["label"] == "Position":
                    self._counter(point_id)
                else:
                    self._task_counter(point_id, subject, (new_unit, new_also))
            changes["point_id"] = point_id or None
            before = _task_point(self.s, self.org, task) if _use_unit(task) else None
            after = _task_point(self.s, self.org, {**task, **changes}) if use else None
            if use and ((before or {}).get("id") != (after or {}).get("id") or last_done_reading not in (None, "")):
                # Counting another measurement: the last-done reading is on that one now.
                changes |= self._last_done_on(task, changes, last_done_reading)
        elif last_done_reading not in (None, ""):
            raise Invalid("last_done_reading goes with point_id: the reading on that measurement when the task was "
                          "last done.")
        if source is not None:
            if source not in TASK_SOURCES:
                raise Invalid(f"The source is one of {', '.join(TASK_SOURCES)}.")
            changes["source"] = source
        if reference is not None:
            changes["reference"] = _text(reference, "reference")
        if outcome is not ...:
            if outcome not in (None, "") and outcome not in SCHEDULED_OUTCOMES:
                raise Invalid(f"The outcome is one of {', '.join(SCHEDULED_OUTCOMES)}, or none.")
            changes["outcome"] = outcome or None
        if failure_mode_id is not None:
            # "The only link": every other failure mode comes off it (maintenance tasks.link
            #  adds one without touching the rest).
            linked = [m["id"] for m in self.s.out(self.org, task_id, "MITIGATES")]
            if linked != ([failure_mode_id] if failure_mode_id else []):
                if subject["label"] != "Position":
                    raise Invalid("Failure modes are on positions: only a position's task can prevent one.")
                changes |= self._task_link(subject["id"], failure_mode_id, task)
        changes = {k: v for k, v in changes.items() if k not in ("while_stored", "include_positions")
                   or v != task.get(k)}
        checked_trigger = self._checked_trigger(trigger) if trigger is not ... else ...
        rescheduled = None
        if start is not None:
            rescheduled = self._first_due_of(start, new_unit, new_also).get("first_due")
            if rescheduled == _first_due(task):
                rescheduled = ...
        if changes:
            self._emit("task.updated", {"id": task_id, "changes": changes})
        if start is not None and rescheduled is not ...:
            self._emit("task.rescheduled", {"id": task_id, "first_due": rescheduled, "on": self.today()})
        if checked_trigger is not ... and checked_trigger != (task.get("trigger") or None):
            self._emit("task.trigger_set", {"id": task_id, "trigger": checked_trigger})
        if rule is not ...:
            return self.set_task_rule(task_id, rule)
        if task.get("rule") and any(k in changes for k in ("interval", "unit")) \
                and (changes.get("interval", task["interval"]), changes.get("unit", task["unit"])) \
                != (task["interval"], task["unit"]):
            # A new interval is the task's schedule now: its pattern goes.
            self._emit("task.rule_set", {"task_id": task_id, "rule": None})
        return self._task_view(self._get(task_id, "Task"))

    # ---- tasks raised by an event (Nov 2026) ----------------------------------------
    #
    # A task may be raised by an event as well as (or instead of) its interval: a
    # reading on a condition point past a limit (120 mm of rain in 24 h), or a
    # named event someone logs on a position (a lightning strike, an overflow).
    # Either opens the task's work order once; another while it's open doesn't.

    TRIGGER_KINDS = ("reading", "event")

    def _trigger_view(self, trigger: dict | None) -> dict | None:
        """A task's trigger as reads show it, with text: "120 mm on POOL-RAIN" or
        "Lightning strike" (the worksheet's interval column says "on event: …")."""
        if not trigger:
            return None
        out = dict(trigger)
        out["with_interval"] = bool(trigger.get("with_interval"))
        if trigger.get("kind") == "reading":
            point = self.s.node(self.org, trigger["point_id"]) or {}
            unit = f" {point['unit']}" if point.get("unit") else ""
            limit = trigger.get("above") if trigger.get("above") is not None else trigger.get("below")
            word = "" if trigger.get("above") is not None else "below "
            out["point"] = {"id": trigger["point_id"], "name": point.get("name", ""), "unit": point.get("unit", "")}
            out["text"] = f"{word}{limit:g}{unit} on {point.get('name') or 'its point'}"
        elif trigger.get("kind") in ("failure", "found"):
            fm = self.s.node(self.org, trigger.get("failure_mode_id") or "") or {}
            what = fm.get("text") or "its failure mode"
            out["text"] = f"if {what} fails" if trigger["kind"] == "failure" else f"when an inspection finds {what}"
            out["failure_mode"] = {"id": fm.get("id"), "text": fm.get("text") or ""}
        else:
            out["text"] = trigger.get("event_type", "")
        return out

    def _checked_trigger(self, trigger) -> dict | None:
        """A trigger from a request, checked; None (or {}) clears it."""
        if trigger in (None, "", {}):
            return None
        if not isinstance(trigger, dict):
            raise Invalid("trigger is {kind: 'reading', point_id, above or below} or {kind: 'event', event_type, "
                          "note?}, with with_interval true to keep the interval running too; or {kind: 'failure' | "
                          "'found', failure_mode_id} (a failure mode's response); null clears it.")
        kind = trigger.get("kind")
        if kind in ("failure", "found"):
            # A failure mode's corrective response (failure) or follow-on (found): responses.py.
            extra = sorted(set(trigger) - {"kind", "failure_mode_id"})
            if extra:
                raise Invalid(f"A {kind} trigger takes only failure_mode_id (not {', '.join(extra)}).")
            fm, _pos = self._live_mode(trigger.get("failure_mode_id"))
            return {"kind": kind, "failure_mode_id": fm["id"]}
        takes = {"reading": {"kind", "point_id", "above", "below", "with_interval"},
                 "event": {"kind", "event_type", "note", "with_interval"}}.get(kind)
        if takes is None:
            raise Invalid("A trigger's kind is reading (a reading on a condition point past a limit) or event (a "
                          "named event logged on the position, or one above it).")
        extra = sorted(set(trigger) - takes)
        if extra:
            raise Invalid(f"A {kind} trigger doesn't take {', '.join(extra)} (it takes {', '.join(sorted(takes))}).")
        if kind == "reading":
            point = self._live_point(trigger.get("point_id"))
            if point.get("kind") != "condition":
                raise Invalid(f"{point['name']} is a counter: a task by use goes by it with an interval in its unit. "
                              "A trigger watches a condition point (rainfall, level, temperature).")
            given = [(k, trigger[k]) for k in ("above", "below") if trigger.get(k) not in (None, "")]
            if len(given) != 1:
                raise Invalid("A reading trigger needs one limit: above (a reading at or over it) or below (at or "
                              "under it).")
            limit, value = given[0]
            out = {"kind": "reading", "point_id": point["id"], limit: _number(value, "trigger limit", -MAX_AMOUNT,
                                                                             MAX_AMOUNT)}
        else:
            out = {"kind": "event", "event_type": " ".join(_text(trigger.get("event_type"), "event_type",
                                                                required=True).split()),
                   "note": _text(trigger.get("note"), "note")}
        if _flag_value(trigger.get("with_interval"), "with_interval"):
            out["with_interval"] = True
        return out

    # ---- operating plans (Nov 2026) ---------------------------------------------------
    #
    # How a position runs (operating_plan.py), dated: a new plan from a date ends the one
    # before it there, and ending one keeps it in the history. A position with none of its
    # own runs to the nearest plan above it, looked for only inside the asset opened (root);
    # an item has none of its own and runs as the position it's fitted to.

    def _plans_on(self, position_id: str) -> list[dict]:
        """A position's own plans, oldest first (inside :meth:`plan_whatif`, the what-if's for its
        position: nothing stored)."""
        whatif = getattr(self, "_plan_whatif", None)
        if whatif and position_id in whatif:
            return whatif[position_id]
        return sorted((p for p in self.s.out(self.org, position_id, "RUNS_TO") if p["label"] == "OperatingPlan"),
                      key=lambda p: (p["from"], p.get("created") or "", p["id"]))

    @contextmanager
    def plan_whatif(self, position_id: str, plan, from_=None, time_zone=None, root=None):
        """Read the records as if ``position_id`` ran to ``plan`` from ``from_`` (default today), as
        :meth:`set_operating_plan` would save it (the plan in force there ends that day; a plan of its
        own that starts later is left out), without saving anything: an unsaved what-if. A position
        with no plan of its own runs to the one above it (inside ``root``) until that day, and to the
        what-if from it: the inherited plans are copied onto it up to that day, so the days before
        the what-if stay as they are. Yields {position {id, name}, from, plan (checked), text, ended
        [the plans it cuts short, own or inherited], inherited_from {id, name} or None}."""
        from backend.maintenance import operating_plan as op

        node = self._any(position_id)
        if node["label"] != "Position":
            raise Invalid("A what-if plan goes on a position: an item runs as the position it's fitted to.")
        try:
            checked = op.check_plan(plan)
        except op.PlanError as err:
            raise Invalid(f"The what-if plan: {err}") from None
        start = _day(from_, "what-if from date", self.today()) if from_ not in (None, "") else self.today()
        if start < self.today():
            raise Invalid("A what-if plan starts today or later: the past isn't rewritten.")
        zone = time_zones.zone_name(time_zone) if time_zone not in (None, "") else None
        if time_zone not in (None, "") and zone is None:
            raise Invalid(f"{str(time_zone)[:60]!r} isn't a time zone: give one like Australia/Brisbane.")
        own = self._plans_on(position_id)
        inherited = None
        if not any(not (p.get("until") and p["until"] <= p["from"]) for p in own):
            # No plan of its own: it runs as the position above it does until the what-if starts
            # (without this the what-if would sit unread behind the inherited plan in force today).
            for day in (self.today(), start):
                _holder, found, source = self._plan_source(position_id, root, day)
                if found is not None and source is not None:
                    inherited = source
                    break
            if inherited is not None:
                own = [{**p, "name": p.get("name") or inherited["name"]} for p in self._plans_on(inherited["id"])]
        kept, cut, dropped = [], [], []
        for p in own:
            if p["from"] > start and not (p.get("until") and p["until"] <= p["from"]):
                dropped.append(self._plan_brief(p, self.today()))
                continue
            if not p.get("until") or p["until"] > start:
                cut.append(self._plan_brief(p, self.today()))
                p = {**p, "until": max(start, p["from"])}
            kept.append(p)
        record = {"id": "whatif", "label": "OperatingPlan", "name": "What-if", "plan": checked,
                  "time_zone": zone or (own[-1].get("time_zone") if own else None) or self.time_zone,
                  "from": start, "until": None, "notes": "", "created": "~whatif"}
        before = getattr(self, "_plan_whatif", None)
        self._plan_whatif = {**(before or {}), position_id: kept + [record]}
        self._memo.clear()
        try:
            yield {"position": {"id": node["id"], "name": node.get("name", "")}, "from": start, "plan": checked,
                   "text": op.describe(checked), "ended": cut, "left_out": dropped, "inherited_from": inherited}
        finally:
            self._plan_whatif = before
            self._memo.clear()

    def _plan_on(self, position_id: str, day: str) -> dict | None:
        """The position's own plan that applies on ``day``."""
        found = None
        for p in self._plans_on(position_id):
            if p["from"] <= day and not (p.get("until") and p["until"] <= day):
                found = p
        return found

    def _plan_brief(self, plan: dict, today: str) -> dict:
        from backend.maintenance import operating_plan as op

        return {"id": plan["id"], "name": plan.get("name", ""), "plan": plan["plan"],
                "time_zone": plan.get("time_zone") or self.time_zone, "from": plan["from"],
                "until": plan.get("until"), "notes": plan.get("notes", ""), "text": op.describe(plan["plan"]),
                "hours_per_week": (lambda h: None if h is None else round(h, 1))(op.typical_week(plan["plan"])),
                "status": ("ended" if plan.get("until") and plan["until"] <= today
                           else "planned" if plan["from"] > today else "current")}

    def _any(self, node_id: str) -> dict:
        node = self.s.node(self.org, node_id)
        if node is None or node["label"] not in ("Position", "Item"):
            raise NotFound(f"Position {node_id}")
        return node

    def _plan_holder(self, node_id: str, root: str | None) -> str | None:
        """The position whose plans ``node_id`` runs to: itself; an item's, the position it's
        fitted to. None when it isn't on a position."""
        node = self._any(node_id)
        if node["label"] == "Position":
            return node_id
        if node["label"] == "Item":
            if root and node_id == root:
                return None
            fit = self._current_fitment_of_item(node_id)
            at = fit and self.s.out(self.org, fit["id"], "AT")
            return at[0]["id"] if at else None
        raise Invalid("An operating plan goes on a position (an item runs as the position it's fitted to).")

    def _plan_source(self, node_id: str, root: str | None = None, day: str | None = None):
        """Which plan ``node_id`` runs to on ``day`` (default today): (holder: the position
        whose own plans are its own, the plan record in force or None, inherited_from {id,
        name}: the position above it the plan is on, or None). Its own when it has
        one in force; else the nearest position above with one in
        force, looked for only inside ``root`` (the asset opened)."""
        day = day or self.today()
        holder = self._plan_holder(node_id, root)
        if holder is None:
            return None, None, None
        current = self._plan_on(holder, day)
        if current is not None:
            return holder, current, None
        node_id, seen = holder, {holder}
        while not (root and node_id == root):
            parent = self._parent(node_id)
            if parent is None or (root and parent["id"] == root and parent["label"] == "Item"):
                break
            if parent["label"] == "Item":
                node_id = self._plan_holder(parent["id"], root)  # the position it's fitted to
            elif parent["label"] == "Position":
                node_id = parent["id"]
            else:
                break
            if not node_id or node_id in seen:
                break
            seen.add(node_id)
            found = self._plan_on(node_id, day)
            if found:
                return holder, found, {"id": node_id, "name": self._any(node_id).get("name", "")}
        return holder, None, None

    def _outages_of(self, position_id: str) -> list:
        """The position's (and those above it) current out-of-service spans as (start, end)
        wall-clock moments: no running then (open-ended: to the calendar's end)."""
        out = []
        for node_id in [position_id] + self._ancestor_ids(position_id):
            entry = (self.s.node(self.org, node_id) or {}).get("out_of_service")
            if entry and entry.get("from"):
                end = entry.get("until") or LATEST_DAY
                out.append((datetime.fromisoformat(entry["from"][:10]), datetime.fromisoformat(end[:10])))
        return out

    def duty_of(self, node_id: str, root: str | None = None) -> dict | None:
        """The library's duty plan a position (or the item on one) runs to: {plan (DutyPlan),
        holder, current (the record in force today, or None), inherited_from, records (the
        holder's dated plans), time_zone, text, ended (the day its last plan ended, when none
        runs now or later)}; None when no plan applies. Memoised per read."""
        from backend.maintenance import operating_plan as op
        from backend.maintenance import schedule

        memo = self._memo.setdefault("duty", {})
        key = (node_id, root)
        if key in memo:
            return memo[key]
        holder, current, source = self._plan_source(node_id, root)
        out = None
        if holder is not None:
            records = self._plans_on(source["id"] if source else holder)
            if records:
                today = self.today()
                live = [r for r in records if not (r.get("until") and r["until"] <= r["from"])]
                zone = (current or live[-1] if live else records[-1]).get("time_zone") or self.time_zone
                ended = None
                if current is None and not any(r["from"] > today for r in live):
                    ended = max((r.get("until") or "") for r in records) or None
                try:
                    dp = schedule.duty_plan(live, zone, self._outages_of(holder))
                except (ValueError, TypeError) as err:  # a plan the library can't take: say so, use the rate
                    dp, ended = None, None
                    logging.getLogger(__name__).warning("operating plan not usable: %s", err)
                if dp is not None:
                    out = {"plan": dp, "holder": holder, "current": current, "inherited_from": source,
                           "records": live, "time_zone": zone, "ended": ended,
                           "text": op.describe(current["plan"]) if current else
                           op.describe(live[-1]["plan"]) if live else ""}
        memo[key] = out
        return out

    def operating_plan(self, position_id: str, root: str | None = None) -> dict:
        """How a position (or the item fitted to one) runs: its own plan today, or the
        nearest above it inside the asset opened (``root``), saying where it came from;
        its own plans past and planned; the hours from it in a typical week and a strip of
        the next 14 days (RePyability's UsageForecast, in the plan's time zone: real hours,
        and where set runs hand over to a rate, only the time they leave, pro rata); and,
        with an hours counter here, plan against actual over the last 90 days."""
        from backend.maintenance import operating_plan as op

        today = self.today()
        asked = self._any(position_id)
        holder, current, source = self._plan_source(position_id, root)
        own = self._plans_on(holder) if holder else []
        out = {"position": {"id": asked["id"], "name": asked.get("name", ""), "kind": asked["label"].lower()},
               "plan": current and self._plan_brief(current, today),
               "inherited_from": source,
               "own": [self._plan_brief(p, today) for p in own],
               "time_zone": self.time_zone, "today": today, "days": [], "against_actual": None}
        if asked["label"] == "Item":
            out["note"] = "An item runs as the position it's fitted to." if holder else \
                "Not fitted anywhere: it runs to no plan."
        out["meter"] = self._meter_brief(holder) if holder else None
        duty = self.duty_of(position_id, root) if current else None
        if current and duty:
            start = date.fromisoformat(today)
            usage = duty["plan"].forecast(start, start + timedelta(days=14))
            hours = usage.by_period("day").usage.get("hours") or ()
            out["days"] = [{**d, "hours": round(float(hours[k]) if k < len(hours) else d["hours"], 2)}
                           for k, d in enumerate(op.hours_by_day(current["plan"], start, 14))]
            out["hours_basis"] = usage.describe()
            if holder is not None and asked["label"] == "Position":
                out["against_actual"] = self._plan_against_actual(position_id, duty)
        return out

    def _meter_brief(self, position_id: str) -> dict | None:
        """The hours counter a position's ages and dates by use count on (its own, else the nearest
        above it), with its latest reading: so a summary can show the age a forecast starts from.
        ``rate_per_day`` is the readings' recent rate (what a date by use rests on with no duty).
        None without an hours counter."""
        counter = _use_counter_at(self.s, self.org, position_id, "hours")
        if counter is None:
            return None
        on = self.s.out(self.org, counter["id"], "ON")
        holder = on[0] if on else None
        readings = _readings(self.s, self.org, counter, self.tz)
        last = readings[-1] if readings else None
        rate = _rate(readings) if len(readings) > 1 else None
        return {"id": counter["id"], "name": counter.get("name", ""), "unit": counter.get("unit") or "hours",
                "reading": float(last["value"]) if last else None, "read_on": last["on"][:10] if last else None,
                "rate_per_day": round(rate, 3) if rate else None,
                # Where it's kept, when that's a position above this one.
                "on": ({"id": holder["id"], "name": holder.get("name", "")}
                       if holder and holder["id"] != position_id else None)}

    def _plan_against_actual(self, position_id: str, duty: dict) -> dict | None:
        """The plan against the position's hours counter over the last 90 days: the hours it
        ran (from the readings) as a share of the hours the plan gives over the same days.
        Offered as the plan's utilisation, never applied: {from, to, planned_hours,
        actual_hours, share, text, proposal {utilisation}}; None without two readings 14 days
        or more apart in that window, or when the plan gives no hours there."""
        counter = _counter_on(self.s, self.org, position_id, "hours")
        if counter is None:
            return None
        readings = _readings(self.s, self.org, counter, self.tz)
        today = self.today()
        lo = (date.fromisoformat(today) - timedelta(days=90)).isoformat()
        inside = [r for r in readings if lo <= r["on"] <= today]
        before = [r for r in readings if r["on"] < lo]
        if before:
            inside = [before[-1]] + inside
        if len(inside) < 2:
            return None
        a, b = max(inside[0]["on"], lo), inside[-1]["on"]
        if (date.fromisoformat(b) - date.fromisoformat(a)).days < 14:
            return None
        start_value = _reading_at(readings, a)
        actual = float(inside[-1]["value"]) - float(start_value if start_value is not None else inside[0]["value"])
        try:
            planned = float(duty["plan"].forecast(a, b).at(b).get("hours") or 0.0)
        except (KeyError, ValueError):
            return None
        if planned <= 0:
            return None
        share = max(0.0, actual / planned)
        text = (f"Ran {share:.0%} of the plan from {_short_day(a)} to {_short_day(b)}: {actual:,.0f} h against "
                f"{planned:,.0f} h planned.")
        out = {"from": a, "to": b, "planned_hours": round(planned, 1), "actual_hours": round(actual, 1),
               "share": round(share, 3), "text": text, "proposal": None}
        current_u = (duty["current"] or {}).get("plan", {}).get("utilisation") or 1.0
        if 0.05 <= share < 0.97 and abs(share - current_u) >= 0.03:
            out["proposal"] = {"utilisation": round(min(share, 1.0), 2),
                               "text": f"Use {min(share, 1.0):.0%} as the plan's utilisation (each planned hour "
                                       f"counts {min(share, 1.0):.2f})? Nothing changes until you save it."}
        return out

    def set_operating_plan(self, position_id: str, plan, name="", time_zone=None, from_=None, notes="") -> dict:
        """How a position runs from a date (default today): ``plan`` is {background, specific}
        (operating_plan.py). The plan in force there before ends that day; an earlier date
        than its own plan's start isn't allowed (the past isn't rewritten: end it first)."""
        from backend.maintenance import operating_plan as op

        node = self._any(position_id)
        if node["label"] != "Position":
            raise Invalid("An operating plan goes on a position: an item runs as the position it's fitted to.")
        if node.get("retired"):
            raise Invalid(f"{node.get('name', 'That position')} has been retired: restore it first.")
        try:
            checked = op.check_plan(plan)
        except op.PlanError as err:
            raise Invalid(str(err)) from None
        start = _day(from_, "from date", self.today()) if from_ not in (None, "") else self.today()
        zone = time_zones.zone_name(time_zone) if time_zone not in (None, "") else self.time_zone
        if time_zone not in (None, "") and zone is None:
            raise Invalid(f"{str(time_zone)[:60]!r} isn't a time zone: give one like Australia/Brisbane.")
        own = self._plans_on(position_id)
        later = [p for p in own if p["from"] > start and not (p.get("until") and p["until"] <= p["from"])]
        if later:
            raise Invalid(f"A plan here starts later, on {later[-1]['from']}: end it first, or start this one on or "
                          "after it.")
        for p in own:
            if not p.get("until") or p["until"] > start:
                self._emit("operating_plan.ended", {"id": p["id"], "until": max(start, p["from"]),
                                                     "on": self.today()})
        pid = new_id()
        self._emit("operating_plan.set", {"id": pid, "position_id": position_id, "name": _text(name, "name")[:200],
                                          "plan": checked, "time_zone": zone, "from": start,
                                          "notes": _text(notes, "notes"), "on": self.today()})
        return self.operating_plan(position_id)

    def end_operating_plan(self, position_id: str, until=None) -> dict:
        """Stop a position's own plan from a date (default today): it runs to the nearest plan
        above it again. The plan stays in the history."""
        self._get(position_id, "Position")
        day = _day(until, "until date", self.today()) if until not in (None, "") else self.today()
        open_ = [p for p in self._plans_on(position_id) if not p.get("until") or p["until"] > day]
        if not open_:
            raise Invalid("This position has no plan of its own running then.")
        for p in open_:
            self._emit("operating_plan.ended", {"id": p["id"], "until": max(day, p["from"]), "on": self.today()})
        return self.operating_plan(position_id)

    def set_task_rule(self, task_id: str, rule) -> dict:
        """How often a task falls due, as a pattern its interval can't say (how_often.py): a
        weekday every so many weeks, the nth weekday or a day of every so many months, or of a
        named month every so many years ({kind: 'yearly', month: 11, weekday: 'Tuesday',
        nth: 1}). Its interval and unit follow the rule (every 1 month, every 1 year), for
        whatever reads them. A rule of kind 'every' is a plain interval: it sets the interval
        and clears any pattern. None or {} clears the pattern (the interval alone)."""
        task = self._get(task_id, "Task")
        if task.get("retired"):
            raise Invalid("That task has been retired.")
        if rule in (None, "", {}):
            if task.get("rule"):
                self._emit("task.rule_set", {"task_id": task_id, "rule": None})
            return self._task_view(self._get(task_id, "Task"))
        try:
            checked = how_often.check_rule(rule)
        except ValueError as err:
            raise Invalid(str(err)) from None
        if _on_event_only(task):
            raise Invalid("This task waits for its trigger, with no dates: give it with_interval first, or clear "
                          "the trigger.")
        if not _is_calendar(task["unit"]):
            raise Invalid(f"This task goes by use ({task['unit']}): a calendar pattern goes on a task by days, "
                          "weeks, months or years.")
        if checked["kind"] == "shutdowns":
            subject = _subject(self.s, self.org, task) or {}
            if subject.get("label") not in ("Position", "Item"):
                raise Invalid("A task at shutdowns goes on a position (or an item on one): a shutdown takes a "
                              "position off-line.")
            home = self._package_index().get(task_id)
            if home and not home["root"].get("shutdown"):
                raise Invalid(f"{task['name']} is in {home['package']['name']}, which isn't a shutdown: its visits "
                              "set its dates. Take it out first, or make that package a shutdown.")
        if checked["kind"] not in ("every", "shutdowns") and "anchor" not in checked:
            # Weeks, months and years counted from when the task was made, unless the rule says.
            checked["anchor"] = task["start"]
        interval, unit = how_often.interval_of(checked)
        if (interval, unit) != (task["interval"], task["unit"]):
            self._emit("task.updated", {"id": task_id, "changes": {"interval": interval, "unit": unit}})
        if checked["kind"] == "every":
            if task.get("rule"):
                self._emit("task.rule_set", {"task_id": task_id, "rule": None})
        elif checked != task.get("rule"):
            self._emit("task.rule_set", {"task_id": task_id, "rule": checked})
        return self._task_view(self._get(task_id, "Task"))

    def set_task_trigger(self, task_id: str, trigger) -> dict:
        """Raise the task's work order when an event happens: a reading past a limit
        ({kind: reading, point_id, above | below}) or a named event logged on its
        position or one above it ({kind: event, event_type, note}). On its own it
        replaces the interval (the task waits for the event, never overdue);
        with_interval true keeps the interval running too. None clears it: the
        interval runs again as before."""
        task = self._get(task_id, "Task")
        if task.get("retired"):
            raise Invalid("That task has been retired.")
        checked = self._checked_trigger(trigger)
        if checked != (task.get("trigger") or None):
            self._emit("task.trigger_set", {"id": task_id, "trigger": checked})
        return self._task_view(self._get(task_id, "Task"))

    # ---- LSA: what each task needs to be done (task.resources_set, Nov 2026) -------------
    #
    # The RCM says what is done and why; the logistic support analysis (LSA) says how:
    # who does it and for how long, the tools and instruments (which measuring point
    # or channel is read lives here, not on the RCM decision), the spares and
    # consumables to bring, access and downtime, and the method.

    RESOURCE_KEYS = ("labour", "tools", "spares", "consumables", "access", "method", "duration_hours")
    MAX_RESOURCE_LINES = 50

    def _resource_lines(self, value, what: str) -> list:
        if value is None:
            return []
        if not isinstance(value, list):
            raise Invalid(f"{what} must be a list of lines.")
        if len(value) > self.MAX_RESOURCE_LINES:
            raise Invalid(f"At most {self.MAX_RESOURCE_LINES} {what} lines.")
        for line in value:
            if not isinstance(line, dict):
                raise Invalid(f"Each {what} line must be an object, e.g. {self._RESOURCE_EXAMPLES[what]}.")
        return value

    _RESOURCE_EXAMPLES = {
        "labour": "{trade: 'Fitter', people: 1, hours: 0.5}", "tools": "{name: 'Torque wrench', qty: 1}",
        "spares": "{part_id: '<id>', qty: 2} or {name: 'O-ring 40 mm', qty: 2}",
        "consumables": "{name: 'Grease', qty: 0.2, unit: 'kg', cost: 4}",
    }

    def _checked_resource(self, key: str, value):
        """One section of a task's LSA record, checked; None when it's empty."""
        if value is None:
            return None
        if key == "labour":
            out = []
            for line in self._resource_lines(value, "labour"):
                people = _number(line.get("people", 1) if line.get("people") not in (None, "") else 1,
                                 "number of people", 1, 1000)
                if people != int(people):
                    raise Invalid("The number of people must be a whole number.")
                if line.get("hours") in (None, ""):
                    raise Invalid("Each labour line needs hours (per person), e.g. "
                                  + self._RESOURCE_EXAMPLES["labour"] + ".")
                out.append({"trade": _text(line.get("trade"), "trade"), "people": int(people),
                            "hours": _number(line.get("hours"), "labour hours", 0, 10000)})
            return out or None
        if key == "tools":
            out = []
            for line in self._resource_lines(value, "tools"):
                row = {"name": _text(line.get("name"), "tool's name", required=True)}
                if line.get("qty") not in (None, ""):
                    row["qty"] = _number(line["qty"], "tool quantity", 0, MAX_AMOUNT)
                if _text(line.get("note"), "note"):
                    row["note"] = _text(line.get("note"), "note")
                if line.get("point_id") not in (None, ""):
                    point = self.s.node(self.org, str(line["point_id"]))
                    if point is None or point["label"] not in ("MeasurementPoint", "SignalChannel") \
                            or point.get("retired"):
                        raise Invalid("A tool's point_id must be a live measuring point or signal channel.")
                    row["point_id"] = point["id"]
                out.append(row)
            return out or None
        if key == "spares":
            out = []
            for line in self._resource_lines(value, "spares"):
                row = {}
                if line.get("part_id") not in (None, ""):
                    part = self._get(str(line["part_id"]), "Part")
                    row["part_id"] = part["id"]
                    row["name"] = _text(line.get("name"), "spare's name") or part["name"]
                else:
                    row["name"] = _text(line.get("name"), "spare's name (or part_id)", required=True)
                row["qty"] = _number(line.get("qty", 1) if line.get("qty") not in (None, "") else 1,
                                     "spare quantity", 0, MAX_AMOUNT)
                out.append(row)
            return out or None
        if key == "consumables":
            out = []
            for line in self._resource_lines(value, "consumables"):
                if line.get("qty") in (None, ""):
                    raise Invalid("Each consumable needs a qty, e.g. " + self._RESOURCE_EXAMPLES["consumables"] + ".")
                row = {"name": _text(line.get("name"), "consumable's name", required=True),
                       "qty": _number(line["qty"], "consumable quantity", 0, MAX_AMOUNT),
                       "unit": _text(line.get("unit"), "unit")[:20]}
                if line.get("cost") not in (None, ""):
                    row["cost"] = self._amount(line["cost"], "consumable cost")
                out.append(row)
            return out or None
        if key == "access":
            if not isinstance(value, dict):
                raise Invalid("access must be an object: {downtime_hours?, permits: [..], isolation?, "
                              "access_equipment?}.")
            unknown = set(value) - {"downtime_hours", "permits", "isolation", "access_equipment"}
            if unknown:
                raise Invalid(f"access doesn't take {', '.join(sorted(unknown))}: it takes downtime_hours, permits, "
                              "isolation and access_equipment.")
            permits = value.get("permits") or []
            if not isinstance(permits, list) or len(permits) > 20:
                raise Invalid("permits must be a list of names (at most 20), e.g. ['Hot work', 'Confined space'].")
            out = {"permits": [x for x in (_text(p, "permit") for p in permits) if x],
                   "isolation": _text(value.get("isolation"), "isolation"),
                   "access_equipment": _text(value.get("access_equipment"), "access equipment")}
            if value.get("downtime_hours") not in (None, ""):
                out["downtime_hours"] = _number(value["downtime_hours"], "downtime hours", 0, 100000)
            out = {k: v for k, v in out.items() if v not in ("", [], None)}
            return out or None
        if key == "method":
            return _text(value, "method", max_len=500) or None
        return _number(value, "duration hours", 0, 100000) if value not in ("",) else None

    def set_task_resources(self, task_id: str, resources) -> dict:
        """What doing the task needs (its LSA record): each section given replaces that
        section (null clears it), the others are kept; resources null clears the lot.
        Sections: labour [{trade, people, hours}] (hours per person), tools [{name,
        qty?, note?, point_id?}] (point_id: the measuring point or signal channel the
        instrument reads), spares [{part_id? (the parts register), name, qty}],
        consumables [{name, qty, unit, cost?}] (cost: for that quantity), access
        {downtime_hours?, permits, isolation?, access_equipment?}, method (how it's
        done, short) and duration_hours (elapsed)."""
        task = self._get(task_id, "Task")
        if task.get("retired"):
            raise Invalid("That task has been retired.")
        current = dict(task.get("resources") or {})
        if resources is None:
            record = {}
        elif not isinstance(resources, dict):
            raise Invalid("resources must be an object with any of: " + ", ".join(self.RESOURCE_KEYS) + ".")
        else:
            unknown = set(resources) - set(self.RESOURCE_KEYS)
            if unknown:
                raise Invalid(f"resources doesn't take {', '.join(sorted(unknown))}: it takes "
                              + ", ".join(self.RESOURCE_KEYS) + ".")
            record = dict(current)
            for key in self.RESOURCE_KEYS:
                if key in resources:
                    checked = self._checked_resource(key, resources[key])
                    if checked is None:
                        record.pop(key, None)
                    else:
                        record[key] = checked
        if record != current:
            self._emit("task.resources_set", {"id": task_id, "resources": record or None})
        return self._task_view(self._get(task_id, "Task"))

    # ---- what a task costs each time (Nov 2026, task_costs.py) ----------------------------

    def _trade_rates(self) -> dict:
        """{trade key: {trade, rate}}: the workspace's hourly rates, read once per read."""
        if "trade_rates" not in self._memo:
            self._memo["trade_rates"] = _task_costs.rates_map(self.s.nodes(self.org, "TradeRate"))
        return self._memo["trade_rates"]

    def _task_cost(self, task: dict, resources: dict | None = None) -> dict:
        """A task's cost per occurrence and where it came from (task_costs.cost_of)."""
        return _task_costs.cost_of(task, resources if resources is not None else self._resources_view(task),
                                   self._trade_rates())

    def task_cost(self, task_id: str) -> dict:
        """One task's cost per occurrence ({task_id, name, amount, source, typed, lsa})."""
        task = self._get(str(task_id or ""), "Task")
        return {"task_id": task["id"], "name": task["name"], **self._task_cost(task)}

    def set_task_cost(self, task_id: str, cost) -> dict:
        """What the task costs each time it's done, typed (a quote, a service's price): it stands
        in place of its LSA's figure. None or '' clears it, and the LSA's figure is used again."""
        task = self._get(task_id, "Task")
        if task.get("retired"):
            raise Invalid("That task has been retired.")
        value = None if cost in (None, "") else round(_number(cost, "task's cost", 0, MAX_AMOUNT), 2)
        if value != task.get("cost"):
            self._emit("task.cost_set", {"id": task_id, "cost": value})
        return self._task_view(self._get(task_id, "Task"))

    def trade_rates(self) -> list[dict]:
        """Every trade's hourly rate, and the trades the LSA records use that have none yet:
        [{trade, rate (None: not set), tasks (how many live tasks' labour uses it)}], A–Z."""
        rates = self._trade_rates()
        used: dict[str, dict] = {}
        for task in self.s.nodes(self.org, "Task"):
            if task.get("retired"):
                continue
            for line in (task.get("resources") or {}).get("labour") or []:
                trade = line.get("trade") or task.get("trade") or ""
                if not trade.strip():
                    continue
                row = used.setdefault(_task_costs.trade_key(trade), {"trade": trade.strip(), "tasks": set()})
                row["tasks"].add(task["id"])
        out = {k: {"trade": v["trade"], "rate": v["rate"], "tasks": 0} for k, v in rates.items()}
        for k, v in used.items():
            out.setdefault(k, {"trade": v["trade"], "rate": None, "tasks": 0})["tasks"] = len(v["tasks"])
        return sorted(out.values(), key=lambda r: r["trade"].lower())

    def set_trade_rate(self, trade, rate) -> dict:
        """A trade's hourly rate, for every task whose labour uses it (None or '' clears it)."""
        name = " ".join(_text(trade, "trade", required=True).split())
        value = None if rate in (None, "") else round(_number(rate, "hourly rate", 0, MAX_AMOUNT), 2)
        key = _task_costs.trade_key(name)
        current = self._trade_rates().get(key)
        if value is not None and current is None:
            self._quota("TradeRate", _task_costs.MAX_TRADE_RATES, what="trade rates")
        if (current or {}).get("rate") != value or (current and current["trade"] != name and value is not None):
            self._emit("trade.rate_set", {"id": _task_costs.trade_rate_id(self.org, name), "trade": name,
                                          "rate": value})
        return {"trade": name, "rate": value}

    def _resources_view(self, task: dict) -> dict:
        """A task's LSA record as read: every section (empty when not set), part and
        point names looked up, and the totals: labour_hours (people × hours, summed),
        people, materials_cost (spares at their part's unit cost plus consumables'
        costs, where known) and cost_estimate (blank: a task's cost, labour at trade rates
        included, is its ``cost``, task_costs.py)."""
        r = task.get("resources") or {}
        spares = []
        for line in r.get("spares") or []:
            row = dict(line)
            part = self.s.node(self.org, line["part_id"], "Part") if line.get("part_id") else None
            if part:
                row["part_number"] = part.get("part_number")
                if part.get("unit_cost") is not None:
                    row["unit_cost"] = part["unit_cost"]
            spares.append(row)
        tools = []
        for line in r.get("tools") or []:
            row = dict(line)
            point = self.s.node(self.org, line["point_id"]) if line.get("point_id") else None
            if point:
                row["point"] = {"id": point["id"], "name": point.get("name"), "unit": point.get("unit", ""),
                                "kind": "channel" if point["label"] == "SignalChannel" else "point"}
            tools.append(row)
        labour = [dict(x) for x in r.get("labour") or []]
        costs = [s.get("unit_cost") * s["qty"] for s in spares if s.get("unit_cost") is not None] \
            + [c["cost"] for c in r.get("consumables") or [] if c.get("cost") is not None]
        return {"labour": labour, "tools": tools, "spares": spares,
                "consumables": [dict(x) for x in r.get("consumables") or []],
                "access": dict(r.get("access") or {}), "method": r.get("method", ""),
                "duration_hours": r.get("duration_hours"),
                "labour_hours": round(sum(x["people"] * x["hours"] for x in labour), 2),
                "people": sum(x["people"] for x in labour),
                "materials_cost": round(sum(costs), 2) if costs else None, "cost_estimate": None}

    @staticmethod
    def lsa_rollup(tasks: list[dict]) -> dict:
        """What a set of tasks needs together (a visit's, a package's), from each
        task's read (with ``resources``): labour hours by trade (a line with no trade
        takes its task's), the tools (each once, the most any task needs), the
        spares to stage and the consumables (quantities added up), and the permits."""
        labour, tools, spares, consumables, permits = {}, {}, {}, {}, []
        for t in tasks:
            r = t.get("resources") or {}
            for x in r.get("labour") or []:
                trade = x.get("trade") or t.get("trade") or ""
                row = labour.setdefault(trade.lower(), {"trade": trade, "hours": 0.0, "people": 0})
                row["hours"] += x["people"] * x["hours"]
                row["people"] = max(row["people"], x["people"])
            for x in r.get("tools") or []:
                row = tools.setdefault(x["name"].lower(), {"name": x["name"], "qty": None})
                if x.get("qty") is not None:
                    row["qty"] = max(row["qty"] or 0, x["qty"])
            for x in r.get("spares") or []:
                key = x.get("part_id") or x["name"].lower()
                row = spares.setdefault(key, {"part_id": x.get("part_id"), "part_number": x.get("part_number"),
                                              "name": x["name"], "qty": 0.0})
                row["qty"] += x["qty"]
            for x in r.get("consumables") or []:
                key = (x["name"].lower(), (x.get("unit") or "").lower())
                row = consumables.setdefault(key, {"name": x["name"], "unit": x.get("unit", ""), "qty": 0.0,
                                                   "cost": None})
                row["qty"] += x["qty"]
                if x.get("cost") is not None:
                    row["cost"] = (row["cost"] or 0) + x["cost"]
            for p in (r.get("access") or {}).get("permits") or []:
                if p.lower() not in (q.lower() for q in permits):
                    permits.append(p)
        tidy = lambda v: round(v, 2)  # noqa: E731
        return {"tasks": len(tasks),
                "labour_hours": tidy(sum(x["hours"] for x in labour.values())),
                "labour": sorted(({**x, "hours": tidy(x["hours"])} for x in labour.values()),
                                 key=lambda x: (-x["hours"], x["trade"].lower())),
                "tools": sorted(tools.values(), key=lambda x: x["name"].lower()),
                "spares": sorted(({**x, "qty": tidy(x["qty"])} for x in spares.values()),
                                 key=lambda x: x["name"].lower()),
                "consumables": sorted(({**x, "qty": tidy(x["qty"]), "cost": None if x["cost"] is None
                                        else tidy(x["cost"])} for x in consumables.values()),
                                      key=lambda x: x["name"].lower()),
                "permits": permits}

    def _package_rollup(self, pkg: dict) -> dict:
        """What a package's live tasks need together (lsa_rollup)."""
        tasks = []
        for member in pkg.get("members") or []:
            task = self.s.node(self.org, member["task_id"], "Task")
            if task and not task.get("retired"):
                tasks.append({"trade": task.get("trade", ""), "resources": self._resources_view(task)})
        return self.lsa_rollup(tasks)

    def task_lsa(self, task_id: str) -> dict:
        """One task's LSA page: the task (with its resources), the failure modes it
        serves (each with its function › functional failure), and what its lines can
        pick from: the measuring points and signal channels on what it's on and inside
        it (for a tool line's point_id), and the parts on those positions' parts lists."""
        task = self._get(task_id, "Task")
        view = self._task_view(task)
        index = self._rcm_index()
        modes = []
        for fm in sorted(self.s.out(self.org, task["id"], "MITIGATES"), key=lambda m: (m.get("text") or "", m["id"])):
            ff_id = index["ff_of"].get(fm["id"])
            fn_id = index["ff_fn"].get(ff_id) if ff_id else index["direct_of"].get(fm["id"])
            fn, ff = index["fn"].get(fn_id) if fn_id else None, index["ff"].get(ff_id) if ff_id else None
            modes.append({"id": fm["id"], "text": fm["text"], "function": fn and fn.get("text"),
                          "failure": ff and ff.get("text")})
        subject = _subject(self.s, self.org, task)
        ids = []
        if subject and subject["label"] in ("Position", "Location"):
            ids = [p["id"] for p in self.s.nodes(self.org, "Position")
                   if not p.get("retired") and self._in_area(subject, p)][:200]
        elif subject:
            ids = [subject["id"]]
        points = []
        for nid in ids:
            on = self.s.node(self.org, nid)
            for x in self.s.inn(self.org, nid, "ON"):
                if x["label"] in ("MeasurementPoint", "SignalChannel") and not x.get("retired"):
                    points.append({"id": x["id"], "name": x.get("name", ""), "unit": x.get("unit", ""),
                                   "kind": "channel" if x["label"] == "SignalChannel" else "point",
                                   "on": on.get("name") if on else None})
        points.sort(key=lambda p: (p["on"] or "", p["name"].lower()))
        parts, seen = [], set()
        for pid in (ids if subject and subject["label"] != "Item" else []):
            for listing in self._parts_list(pid):
                if listing["part"]["id"] not in seen:
                    seen.add(listing["part"]["id"])
                    parts.append({**listing["part"], "role": listing["role"], "quantity": listing["quantity"]})
        return {"task": view, "modes": modes, "points": points, "parts": parts}

    def _raise_for_trigger(self, task: dict, day: str, why: str) -> dict | None:
        """The task's work order, opened on ``day`` with what raised it in its notes;
        None when one is open already (one event, one work order) or the task or
        what it's on is retired. A work order that can't be opened is logged and
        skipped: it never stops the reading or event being recorded. Work orders off: none."""
        if task.get("retired") or not work_management_on():
            return None
        subject = _subject(self.s, self.org, task)
        if not subject or subject.get("retired"):
            return None
        if any(w.get("status") in OPEN_STATUSES for w in self.s.inn(self.org, task["id"], "FOR")):
            return None
        try:
            wo = self.open_work_order(None, None, type="preventive", task_id=task["id"], due=day,
                                      notes=f"Raised by: {why}", opened=day)
        except Invalid as err:
            logger.warning("maintenance: no work order for triggered task %s in %s: %s", task["id"], self.org, err)
            return None
        return {"id": wo["id"], "number": wo["number"], "title": wo["title"],
                "task": {"id": task["id"], "name": task["name"]}}

    def _raise_by_reading(self, point_id: str, value: float, day: str) -> list[dict]:
        """The work orders of tasks watching a point that a reading of ``value`` on
        ``day`` sets off (at or over an above limit, at or under a below one)."""
        point = self.s.node(self.org, point_id) or {}
        unit = f" {point['unit']}" if point.get("unit") else ""
        raised = []
        for task in sorted(self.s.inn(self.org, point_id, "WATCHES"), key=lambda t: t["id"]):
            trigger = task.get("trigger") or {}
            if task["label"] != "Task" or trigger.get("kind") != "reading" or trigger.get("point_id") != point_id:
                continue
            above, below = trigger.get("above"), trigger.get("below")
            if above is not None and value >= above:
                past = f"at or over {above:g}{unit}"
            elif below is not None and value <= below:
                past = f"at or under {below:g}{unit}"
            else:
                continue
            wo = self._raise_for_trigger(task, day, f"{value:g}{unit} on {point.get('name', '')}, "
                                                    f"{_short_day(day)} ({past})")
            if wo:
                raised.append(wo)
        return raised

    def log_position_event(self, position_id: str, event_type, note="", when=None) -> dict:
        """Something happened at a position: a storm, a lightning strike, an overflow
        (event_type, in your words), on a day (when: today by default). Every task
        on the position, or on a position inside it, whose trigger names that event
        (case aside) raises its work order, unless one is open already. Returns the
        event and work_orders_raised."""
        position = self._get(position_id, "Position")
        if position.get("retired"):
            raise Invalid("That position has been retired.")
        name = " ".join(_text(event_type, "event_type", required=True).split())
        day = _day(when, "date", today=self.today())
        if day > self.today():
            raise Invalid("An event can't be logged in the future.")
        eid = new_id()
        note = _text(note, "note")
        self._emit("position.event_logged", {"id": eid, "position_id": position["id"], "event_type": name,
                                             "note": note, "when": day})
        inside = {position["id"], *self._below_ids(position["id"])}
        why = f"{name} logged on {position['name']}, {_short_day(day)}" + (f": {note}" if note else "")
        raised = []
        for task in sorted(self.s.nodes(self.org, "Task"), key=lambda t: t["id"]):
            trigger = task.get("trigger") or {}
            if trigger.get("kind") != "event" or trigger.get("event_type", "").casefold() != name.casefold():
                continue
            subject = _subject(self.s, self.org, task)
            if not subject or subject["id"] not in inside:
                continue
            wo = self._raise_for_trigger(task, day, why)
            if wo:
                raised.append(wo)
        return {"event": {"id": eid, "position_id": position["id"], "event_type": name, "note": note, "when": day},
                "work_orders_raised": raised}

    def task_trigger_points(self, task_id: str) -> list[dict]:
        """The condition points a task's trigger can watch, nearest first: on what
        it's on, then the positions above it and inside its top position (a site's
        rain gauge), at most 200."""
        task = self._get(task_id, "Task")
        subject = _subject(self.s, self.org, task)
        if subject is None:
            return []
        start = subject["id"]
        if subject["label"] == "Item":
            fitment = self._current_fitment_of_item(subject["id"])
            start = fitment and self.s.out(self.org, fitment["id"], "AT")[0]["id"]
        order = [subject["id"]]
        if start and subject["label"] != "Location":
            above = self._ancestor_ids(start)
            top = above[-1] if above else start
            order += [start, *above, top, *self._below_ids(top)]
        out, seen = [], set()
        for nid in order:
            if nid in seen:
                continue
            seen.add(nid)
            node = self.s.node(self.org, nid) or {}
            for mp in sorted(self.s.inn(self.org, nid, "ON"), key=lambda m: (m.get("name") or "").lower()):
                if mp["label"] == "MeasurementPoint" and mp.get("kind") == "condition" and not mp.get("retired"):
                    out.append({"id": mp["id"], "name": mp["name"], "unit": mp.get("unit", ""),
                                "alarm_above": mp.get("alarm_above"), "alarm_below": mp.get("alarm_below"),
                                "on": {"id": nid, "name": node.get("name", "")}})
                    if len(out) >= 200:
                        return out
        return out

    def retire_task(self, task_id: str, reason="") -> None:
        task = self._get(task_id, "Task")
        if task.get("retired"):
            raise Invalid("That task was already retired.")
        self._emit("task.retired", {"id": task_id, "on": self.today(), "reason": _text(reason, "reason")})

    def restore_task(self, task_id: str) -> dict:
        """Put a retired task back on the schedule, as it was (its last-done date and
        history kept). What it's on must be in use, and so must the failure mode it
        prevents, if any."""
        task = self._get(task_id, "Task")
        self._not_retired(task)
        subject = _subject(self.s, self.org, task)
        if subject is None:
            raise Invalid("What the task was on is no longer in the workspace.")
        if subject.get("retired"):
            raise Invalid(f"{subject['name']} (what the task is on) is retired: restore that first.")
        for fm in self.s.out(self.org, task_id, "MITIGATES"):
            if fm.get("retired") or fm.get("merged_into"):
                raise Invalid(f"The failure mode it prevents, {fm['text']}, was deleted: restore that first "
                              "(maintenance failure_modes.restore), or add the task again without it.")
        self._emit("task.restored", {"id": task_id, "on": self.today()})
        return self._task_view(self._get(task_id, "Task"))

    def _live_children(self, node_id: str, label: str) -> list[dict]:
        return [c for c in self.s.inn(self.org, node_id, "PART_OF") if c["label"] == label and not c.get("retired")]

    def _position_retire_blockers(self, position_id: str, named: bool = False) -> list[str]:
        """Why a position can't be retired now (without its children counted)."""
        why = []
        p = self.s.node(self.org, position_id)
        who = f"{p['name']}: " if named else ""
        if self.current_fitment(position_id):
            why.append(f"{who}{'s' if named else 'S'}omething is still fitted. Remove or move it first.")
        if any(w["label"] == "WorkOrder" and w["status"] in OPEN_STATUSES for w in self.s.inn(self.org, position_id, "ON")):
            why.append(f"{who}{_open_work_why('it has' if named else 'It has')}")
        why += [f"{who}{pkg['name']} (a work package) is on it: retire the package first."
                for pkg in self.s.inn(self.org, position_id, "PLANNED_FOR") if not pkg.get("retired")]
        return why

    def retire_position(self, position_id: str, reason="", cascade: bool = False, dry_run: bool = False) -> dict:
        """Take a position out of the plant (it stays in the history). Without
        ``cascade`` nothing may be fitted to it, and no position inside it still in
        use. With ``cascade`` it's a delete (tree_delete.py): everything inside goes
        and nothing refuses: items fitted there are taken out and retired (kept,
        unfitted, only when they can't be retired), open work orders cancelled,
        tasks retired. ``dry_run`` (with
        cascade) only counts."""
        p = self._get(position_id, "Position")
        if cascade:
            return self.delete_preview("position", position_id) if dry_run else {
                **(out := self.delete_tree("position", position_id, reason)), "retired": position_id,
                "links_removed": out["links"], "also_retired": out["positions_retired"][:-1]}
        if p.get("retired"):
            raise Invalid("That position was already retired.")
        reason = _text(reason, "reason")
        if self._live_children(position_id, "Position"):
            raise Invalid("Positions inside it are still in use. Retire or move them first, or retire with "
                          "cascade true to delete them with it.")
        blockers = self._position_retire_blockers(position_id)
        if blockers:
            raise Invalid(" ".join(blockers))
        if dry_run:
            return self.delete_preview("position", position_id)
        links = sum(self._drop_links(ff["id"], causes=False)
                    for fn in self._functions_of(position_id) for ff in self._failures_of(fn["id"]))
        self._emit("position.retired", {"id": position_id, "on": self.today(), "reason": reason})
        return {"retired": position_id, "links_removed": links}

    def restore_position(self, position_id: str, cascade: bool = False) -> dict:
        """Bring a retired position back into the plant. Its parent (a position or an
        item) must be in use; the tasks and failure modes it had stay as they were.
        ``cascade``: undo its latest delete, everything that took with it."""
        if cascade:
            self._get(position_id, "Position")
            return {**self.restore_deletion(position_id), **self.position(position_id)}
        p = self._get(position_id, "Position")
        self._not_retired(p)
        parent = self._parent(position_id)
        if parent and parent.get("retired"):
            raise Invalid(f"{parent['name']} (what it sits inside) is retired: restore that first.")
        own = self._own_location(position_id)
        if own and own.get("retired"):
            raise Invalid(f"Its location {own['name']} is retired: restore that first, or clear the location "
                          "after restoring the position.")
        self._emit("position.restored", {"id": position_id, "on": self.today()})
        return self.position(position_id)

    def update_location(self, location_id: str, name=None, description=None, parent_id=...) -> dict:
        self._live_location(location_id)
        changes = {}
        if name is not None:
            changes["name"] = _text(name, "location's name", required=True)
        if description is not None:
            changes["description"] = _text(description, "description")
        if parent_id is not ...:
            if parent_id:
                parent = self._live_location(parent_id)
                if parent_id == location_id or location_id in self._ancestor_ids(parent_id):
                    raise Invalid("A location can't sit inside itself.")
                if self._location_realm(parent) != self._location_realm(self._get(location_id, "Location")):
                    raise Invalid("A location stays in its own layout: a place you look after, a product's design "
                                  "and the locations an item built from it carries are kept apart. Move it inside "
                                  "a location of the same one.")
            changes["parent_id"] = parent_id or None
        if changes:
            self._emit("location.updated", {"id": location_id, "changes": changes})
        return self.location(location_id)

    def _location_retire_blockers(self, location_id: str) -> list[str]:
        """Why a location can't be retired now (its child locations aside)."""
        loc = self.s.node(self.org, location_id)
        why = []
        positions = [n for n in self.s.inn(self.org, location_id, "LOCATED_AT")
                     if n["label"] == "Position" and not n.get("retired")]
        if positions:
            why.append(f"{len(positions)} position{'s are' if len(positions) != 1 else ' is'} located at {loc['name']}: "
                       "give them another location first (maintenance positions.update location_id, or "
                       "clear_location).")
        items = [i for i, _, _ in self._loose_items([location_id]) if not i.get("retired")]
        if items:
            why.append(f"{len(items)} item{'s are' if len(items) != 1 else ' is'} placed at {loc['name']}: place "
                       "them elsewhere first (maintenance items.place).")
        stock = [st for st in self.s.inn(self.org, location_id, "AT")
                 if st["label"] == "Stock" and (st.get("quantity") or 0) > 0]
        if stock:
            why.append(f"Stock is on hand at {loc['name']}: issue or write it off first (maintenance parts.stock "
                       "with a negative quantity).")
        if any(w["label"] == "WorkOrder" and w["status"] in OPEN_STATUSES
               for w in self.s.inn(self.org, location_id, "ON")):
            why.append(_open_work_why(f"{loc['name']} has"))
        why += [f"{pkg['name']} (a work package) is at {loc['name']}: retire the package first."
                for pkg in self.s.inn(self.org, location_id, "PLANNED_AT") if not pkg.get("retired")]
        return why

    def retire_location(self, location_id: str, reason="", cascade: bool = False, dry_run: bool = False) -> dict:
        """Take a location out of use (it stays in the history). Without ``cascade``
        nothing may be there: no live position located at it, no item placed there,
        no stock on hand, no open work order, no location inside it in use; its own
        tasks (rounds) are retired with it and come back with it. With ``cascade``
        it's a delete (tree_delete.py): the locations inside and the positions
        located at any of them go too, with everything inside those, and nothing
        refuses; items there are kept (fitted ones taken out, stored ones lose their
        place). ``dry_run`` (with cascade) only counts."""
        loc = self._get(location_id, "Location")
        if cascade:
            return self.delete_preview("location", location_id) if dry_run else {
                **(out := self.delete_tree("location", location_id, reason)), "retired": location_id,
                "also_retired": out["locations_retired"][:-1]}
        if loc.get("retired"):
            raise Invalid("That location was already retired.")
        reason = _text(reason, "reason")
        if self._live_children(location_id, "Location"):
            raise Invalid("Locations inside it are still in use. Retire or move them first, or retire with "
                          "cascade true to delete them with it.")
        blockers = self._location_retire_blockers(location_id)
        if blockers:
            raise Invalid(" ".join(blockers[:5]))
        if dry_run:
            return self.delete_preview("location", location_id)
        tasks = []
        for task in self._tasks_on(location_id):
            self._emit("task.retired", {"id": task["id"], "on": self.today(), "reason": "Its location was retired."})
            tasks.append(task["id"])
        self._emit("location.retired", {"id": location_id, "on": self.today(), "reason": reason})
        return {"retired": location_id, "tasks_retired": tasks}

    def restore_location(self, location_id: str, cascade: bool = False) -> dict:
        """Bring a retired location back, with the rounds retired with it.
        ``cascade``: undo its latest delete, everything that took with it."""
        if cascade:
            self._get(location_id, "Location")
            return {**self.restore_deletion(location_id), **self.location(location_id)}
        loc = self._get(location_id, "Location")
        self._not_retired(loc)
        parent = self._parent(location_id)
        if parent and parent.get("retired"):
            raise Invalid(f"{parent['name']} (what it sits inside) is retired: restore that first.")
        self._emit("location.restored", {"id": location_id, "on": self.today()})
        restored = self._restore_tasks_retired_with(location_id, "Its location was retired.")
        return {**self.location(location_id), "tasks_restored": restored}

    def _restore_tasks_retired_with(self, node_id: str, reason: str) -> list[str]:
        """The tasks on a node retired with it (by the reason their retire carries)
        come back with it."""
        out = []
        for t in self.s.inn(self.org, node_id, "ON"):
            if t["label"] == "Task" and t.get("retired") and t.get("retired_reason") == reason:
                self._emit("task.restored", {"id": t["id"], "on": self.today()})
                out.append(t["id"])
        return out

    # ---- item classes: what kind of thing an item is (optional) ------------------------
    # A tree the workspace builds, imports (taxonomy.py) or starts from the starter
    # taxonomy: Rotating equipment › Pump › Centrifugal › End-suction. Each class may
    # have a code (for mapping to a standard the company holds), a level label of the
    # user's choosing and attributes ({name, unit, kind: number | text | choice}), which
    # its subclasses inherit and add to. A catalogue part (a make and model) or an item
    # is CLASSED_AS one; an item's effective class is its own, else its part's. Not a
    # position's class, which is the duty and pools life data.

    ATTRIBUTE_KINDS = ("number", "text", "choice")

    def _live_class(self, class_id) -> dict:
        node = self._get(str(class_id or ""), "ItemClass")
        if node.get("retired"):
            raise Invalid(f"The item class {node['name']} has been retired.")
        return node

    def _class_children(self, class_id: str | None) -> list[dict]:
        """The live classes directly inside one (None: the top level)."""
        if class_id is None:
            return [c for c in self.s.nodes(self.org, "ItemClass") if not c.get("retired") and not self._parent(c["id"])]
        return [c for c in self.s.inn(self.org, class_id, "PART_OF") if c["label"] == "ItemClass" and not c.get("retired")]

    def _class_subtree(self, class_id: str) -> list[dict]:
        """A class and every live class inside it."""
        out, queue, seen = [], [self.s.node(self.org, class_id)], set()
        while queue:
            node = queue.pop()
            if node["id"] in seen:
                continue
            seen.add(node["id"])
            out.append(node)
            queue += self._class_children(node["id"])
        return out

    def _class_chain(self, class_id: str) -> list[dict]:
        """A class and the classes above it, top first."""
        return [self.s.node(self.org, a) for a in reversed(self._ancestor_ids(class_id))] + [
            self.s.node(self.org, class_id)]

    def _class_brief(self, node: dict | None) -> dict | None:
        if not node:
            return None
        path = [c["name"] for c in self._class_chain(node["id"])]
        return {"id": node["id"], "name": node["name"], "code": node.get("code", ""), "level": node.get("level", ""),
                "path": path, "display": " › ".join(path), "retired": bool(node.get("retired"))}

    def _attributes(self, value, what: str = "attributes") -> list[dict]:
        """A class's own attributes from a request: [{name, unit, kind, options}]. kind
        defaults to number with a unit, else text; a choice lists its options."""
        out, seen = [], set()
        for a in _dicts(value, what, MAX_CLASS_ATTRIBUTES):
            name = _text(a.get("name"), "attribute's name", required=True, max_len=60)
            if any(ch in name for ch in ";|[]()"):
                raise Invalid(f"An attribute's name can't contain ; | [ ] ( or ): {name!r}. Put the unit in unit.")
            if _key(name) in seen:
                raise Invalid(f"The attribute {name} is listed twice.")
            seen.add(_key(name))
            unit = _text(a.get("unit"), f"{name}'s unit", max_len=20)
            kind = a.get("kind") or ("number" if unit else "text")
            if kind not in self.ATTRIBUTE_KINDS:
                raise Invalid(f"An attribute's kind is one of {', '.join(self.ATTRIBUTE_KINDS)}.")
            options = []
            for o in _list(a.get("options"), f"{name}'s options", MAX_CHOICE_OPTIONS):
                text = _text(o, f"{name}'s option", max_len=100)
                if "|" in text or ";" in text:
                    raise Invalid(f"An option can't contain | or ;: {text!r}.")
                if text and _key(text) not in {_key(x) for x in options}:
                    options.append(text)
            if kind == "choice" and not options:
                raise Invalid(f"{name} is a choice: give its options.")
            if kind != "choice" and options:
                raise Invalid(f"Only a choice has options ({name} is {kind}).")
            out.append({"name": name, "unit": unit, "kind": kind, "options": options})
        return out

    def _effective_attributes(self, class_id: str) -> list[dict]:
        """A class's attributes with those it inherits, the top class's first; each
        says which class it comes from."""
        out = []
        for c in self._class_chain(class_id):
            out += [{**a, "from": {"id": c["id"], "name": c["name"]}} for a in c.get("attributes") or []]
        return out

    def _attribute_clash(self, names: set[str], parent_id: str | None, subtree: list[dict]) -> str | None:
        """The first attribute name (by key) a class would share with a class above it
        (from ``parent_id`` up) or inside it (``subtree``), or None."""
        above = self._effective_attributes(parent_id) if parent_id else []
        for a in above + [a for c in subtree for a in c.get("attributes") or []]:
            if _key(a["name"]) in names:
                return a["name"]
        return None

    def _sibling_named(self, parent_id: str | None, name: str, but: str | None = None) -> dict | None:
        return next((c for c in self._class_children(parent_id) if _key(c["name"]) == _key(name) and c["id"] != but),
                    None)

    @staticmethod
    def _class_name_text(name) -> str:
        name = _text(name, "item class's name", required=True)
        if ">" in name or "›" in name:
            raise Invalid("An item class's name can't contain > or › (they separate the levels of a path).")
        return name

    def _height(self, class_id: str) -> int:
        """How many levels a class's subtree has (1: no classes inside it)."""
        kids = self._class_children(class_id)
        return 1 + max((self._height(k["id"]) for k in kids), default=0)

    def create_item_class(self, name, parent_id=None, code="", level="", description="", attributes=None,
                          source="") -> dict:
        """An item class: a kind of thing (Pump), inside another (parent_id: Rotating
        equipment) or at the top. code: the user's own code for it (to map to a
        standard they hold); level: their name for its level (class, type, subunit).
        attributes: its own, added to those it inherits."""
        name = self._class_name_text(name)
        parent = self._live_class(parent_id) if parent_id else None
        if parent and len(self._ancestor_ids(parent["id"])) + 2 > MAX_CLASS_DEPTH:
            raise Invalid(f"Item classes go at most {MAX_CLASS_DEPTH} levels deep.")
        if self._sibling_named(parent and parent["id"], name):
            raise Invalid(f"There's already an item class called {name} there.")
        attrs = self._attributes(attributes)
        clash = self._attribute_clash({_key(a["name"]) for a in attrs}, parent and parent["id"], [])
        if clash:
            raise Invalid(f"{clash} is already an attribute of a class above it: it's inherited.")
        self._quota("ItemClass", MAX_ITEM_CLASSES, what="item classes")
        cid = new_id()
        self._emit("item_class.created", {
            "id": cid, "name": name, "parent_id": parent and parent["id"], "code": _text(code, "code"),
            "level": _text(level, "level", max_len=60), "description": _text(description, "description"),
            "attributes": attrs, "on": self.today()} | ({"source": _text(source, "source")} if source else {}))
        return self.item_class(cid)

    def update_item_class(self, class_id: str, name=None, code=None, level=None, description=None,
                          parent_id=..., attributes=None) -> dict:
        """Rename an item class, change its code, level or description, replace its own
        attributes, or move it (parent_id; None: to the top level), never inside itself."""
        node = self._live_class(class_id)
        changes = {}
        if name is not None:
            changes["name"] = self._class_name_text(name)
        for key, value, limit in (("code", code, SHORT_TEXT), ("level", level, 60), ("description", description, None)):
            if value is not None:
                changes[key] = _text(value, key, max_len=limit)
        parent = self._parent(class_id)
        parent_now = parent and parent["id"]
        if parent_id is not ...:
            target = self._live_class(parent_id)["id"] if parent_id else None
            if target and (target == class_id or class_id in self._ancestor_ids(target)):
                raise Invalid("An item class can't sit inside itself.")
            if target != parent_now:
                depth = (len(self._ancestor_ids(target)) + 1 if target else 0) + self._height(class_id)
                if depth > MAX_CLASS_DEPTH:
                    raise Invalid(f"Item classes go at most {MAX_CLASS_DEPTH} levels deep.")
                changes["parent_id"] = target
                parent_now = target
        if self._sibling_named(parent_now, changes.get("name", node["name"]), but=class_id):
            raise Invalid(f"There's already an item class called {changes.get('name', node['name'])} there.")
        attrs = self._attributes(attributes) if attributes is not None else node.get("attributes") or []
        if attributes is not None or "parent_id" in changes:
            subtree = [c for c in self._class_subtree(class_id) if c["id"] != class_id]
            names = {_key(a["name"]) for c in ([{"attributes": attrs}] + subtree) for a in c["attributes"] or []}
            clash = self._attribute_clash(names, parent_now, [])
            clash = clash or self._attribute_clash({_key(a["name"]) for a in attrs}, None, subtree)
            if clash:
                raise Invalid(f"{clash} would be an attribute twice on the way down: once on a class above or "
                              "inside this one. Keep it on one of them.")
            if attributes is not None:
                changes["attributes"] = attrs
        changes = {k: v for k, v in changes.items() if k == "parent_id" or v != node.get(k, "")}
        if changes:
            self._emit("item_class.updated", {"id": class_id, "changes": changes, "on": self.today()})
        return self.item_class(class_id)

    def set_item_class_attributes(self, class_id: str, attributes) -> dict:
        """Replace an item class's own attributes (the inherited ones stay its parents').
        Values items already have for an attribute taken off stay on them, shown apart."""
        return self.update_item_class(class_id, attributes=attributes if attributes is not None else [])

    def _classed(self, class_id: str) -> list[dict]:
        """The items and parts given this class directly."""
        return [x for x in self.s.inn(self.org, class_id, "CLASSED_AS") if x["label"] in ("Item", "Part")]

    def retire_item_class(self, class_id: str, reason="") -> None:
        """Take an item class out of use (it stays in the history). Nothing may be in
        it: move or retire the classes inside it, and reassign its items and parts."""
        node = self._live_class(class_id)
        if self._class_children(class_id):
            raise Invalid("Item classes inside it are still in use. Retire or move them first.")
        used = self._classed(class_id)
        if used:
            items = sum(1 for x in used if x["label"] == "Item")
            raise Invalid(f"{node['name']} is still the class of {items} item(s) and {len(used) - items} part(s). "
                          "Give them another class (or none) first.")
        self._emit("item_class.retired", {"id": class_id, "on": self.today(), "reason": _text(reason, "reason")})

    def restore_item_class(self, class_id: str) -> dict:
        """Bring a retired item class back into the tree (its parent must be in use, and
        no class of its name may be there now)."""
        node = self._get(class_id, "ItemClass")
        self._not_retired(node)
        parent = self._parent(class_id)
        if parent and parent.get("retired"):
            raise Invalid(f"{parent['name']} (the class it sits inside) is retired: restore that first.")
        if self._sibling_named(parent and parent["id"], node["name"], but=class_id):
            raise Invalid(f"There's already an item class called {node['name']} there: rename that one first.")
        self._emit("item_class.restored", {"id": class_id, "on": self.today()})
        return self.item_class(class_id)

    def _classable(self, target_id) -> dict:
        node = self.s.node(self.org, str(target_id or ""))
        if node is None or node["label"] not in ("Item", "Part"):
            raise NotFound(target_id)
        return node

    def _view(self, node: dict) -> dict:
        return self.item(node["id"]) if node["label"] == "Item" else self.part(node["id"])

    def assign_item_class(self, target_id: str, item_class_id=None) -> dict:
        """Give an item, or a catalogue part (and so the items made from it), an item
        class; None takes it away (an item then takes its part's)."""
        node = self._classable(target_id)
        cid = self._live_class(item_class_id)["id"] if item_class_id else None
        now = self.s.out(self.org, node["id"], "CLASSED_AS")
        if (now[0]["id"] if now else None) != cid:
            self._emit("item_class.assigned", {"target_id": node["id"], "item_class_id": cid})
        return self._view(node)

    def _item_part(self, item_id: str) -> dict | None:
        found = self.s.out(self.org, item_id, "OF_PART")
        return found[0] if found else None

    def set_item_part(self, item_id: str, part_id=None) -> dict:
        """Say which catalogue part (make and model) an item is; None unlinks it."""
        self._get(item_id, "Item")
        pid = self._live_part(part_id)["id"] if part_id else None
        if ((self._item_part(item_id) or {}).get("id")) != pid:
            self._emit("item.part_set", {"target_id": item_id, "part_id": pid})
        return self.item(item_id)

    def _effective_class(self, node: dict) -> tuple[dict | None, str | None]:
        """An item's (or part's) item class and where it comes from: "item" (its own),
        "part" (its part's), or (None, None)."""
        own = self.s.out(self.org, node["id"], "CLASSED_AS")
        if own:
            return own[0], "item" if node["label"] == "Item" else "part"
        if node["label"] == "Item":
            part = self._item_part(node["id"])
            got = part and self.s.out(self.org, part["id"], "CLASSED_AS")
            if got:
                return got[0], "part"
        return None, None

    def _attribute_value(self, attr: dict, value):
        """An attribute's value from a request: a number (in the attribute's unit:
        15, "15" or "15 kW" for kW), text, or one of a choice's options."""
        name = attr["name"]
        if attr["kind"] == "text":
            return _text(value, name, max_len=200)
        if attr["kind"] == "choice":
            found = next((o for o in attr["options"] if _key(o) == _key(value)), None)
            if found is None:
                raise Invalid(f"{name} is one of: {', '.join(attr['options'])}.")
            return found
        if isinstance(value, bool):
            raise Invalid(f"{name} is a number.")
        if isinstance(value, str):
            import re

            got = re.fullmatch(r"\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*(.*?)\s*", value)
            if not got:
                raise Invalid(f"{name} is a number{' in ' + attr['unit'] if attr['unit'] else ''}; got {value[:40]!r}.")
            value, unit = got.group(1), got.group(2)
            if unit and unit.replace(" ", "").lower() != attr["unit"].replace(" ", "").lower():
                raise Invalid(f"{name} is in {attr['unit']}: convert {unit!r} to {attr['unit']} first."
                              if attr["unit"] else f"{name} has no unit: give just the number.")
        return _number(value, name, -MAX_AMOUNT, MAX_AMOUNT)

    def set_item_attributes(self, item_id: str, values) -> dict:
        """Fill in an item's attributes ({name: value}), checked against its effective
        class's (its own class, else its part's): numbers in the attribute's unit, a
        choice one of its options. "" or None clears one; the others are kept."""
        item = self._get(item_id, "Item")
        if not isinstance(values, dict):
            raise Invalid("The attribute values are name: value pairs.")
        if len(values) > MAX_LIST:
            raise Invalid(f"At most {MAX_LIST} attribute values at a time.")
        cls, _ = self._effective_class(item)
        if cls is None:
            raise Invalid(f"{item['name']} has no item class, so no attributes to fill in. Give it a class (or "
                          "its part one) first.")
        attrs = {_key(a["name"]): a for a in self._effective_attributes(cls["id"])}
        now = dict(item.get("attributes") or {})
        for key, value in values.items():
            attr = attrs.get(_key(key))
            if attr is None:
                raise Invalid(f"{cls['name']} has no attribute {str(key)[:60]!r}. Its attributes: "
                              f"{', '.join(a['name'] for a in attrs.values()) or 'none yet'}.")
            if value is None or (isinstance(value, str) and not value.strip()):
                now.pop(attr["name"], None)
            else:
                now[attr["name"]] = self._attribute_value(attr, value)
        if now != (item.get("attributes") or {}):
            self._emit("item.updated", {"id": item_id, "changes": {"attributes": now}, "on": self.today()})
        return self.item(item_id)

    def _item_class_view(self, node: dict) -> dict:
        """An item's class (with via: its own or its part's) and its attribute values:
        one row per attribute of the class, and other_attributes for values kept from
        before (an attribute since taken off, or another class's)."""
        cls, via = self._effective_class(node)
        values = dict(node.get("attributes") or {})
        rows = []
        if cls:
            for a in self._effective_attributes(cls["id"]):
                rows.append({**a, "value": values.pop(a["name"], None)})
        return {"item_class": cls and {**self._class_brief(cls), "via": via}, "attributes": rows,
                "other_attributes": values}

    # ---- the item class tree: reading --------------------------------------------------

    def _class_counts(self) -> tuple[dict, dict]:
        """How many items (by their effective class) and parts each class has directly."""
        items: dict[str, int] = {}
        parts: dict[str, int] = {}
        for item in self.s.nodes(self.org, "Item"):
            cls, _ = self._effective_class(item)
            if cls:
                items[cls["id"]] = items.get(cls["id"], 0) + 1
        for pt in self.s.nodes(self.org, "Part"):
            cls, _ = self._effective_class(pt)
            if cls:
                parts[cls["id"]] = parts.get(cls["id"], 0) + 1
        return items, parts

    def item_class_tree(self) -> dict:
        """Every live item class as a tree, each with its own attributes and how many
        items and parts are in it (items, parts) and in it or a class inside it (all_)."""
        items, parts = self._class_counts()
        live = [c for c in self.s.nodes(self.org, "ItemClass") if not c.get("retired")]
        children: dict[str | None, list] = {}
        for c in live:
            parent = self._parent(c["id"])
            children.setdefault(parent["id"] if parent else None, []).append(c)

        def build(c):
            kids = [build(k) for k in sorted(children.get(c["id"], []), key=lambda k: k["name"].lower())]
            here_i, here_p = items.get(c["id"], 0), parts.get(c["id"], 0)
            return {"id": c["id"], "name": c["name"], "code": c.get("code", ""), "level": c.get("level", ""),
                    "description": c.get("description", ""), "source": c.get("source", ""),
                    "attributes": c.get("attributes") or [], "items": here_i, "parts": here_p,
                    "all_items": here_i + sum(k["all_items"] for k in kids),
                    "all_parts": here_p + sum(k["all_parts"] for k in kids), "children": kids}

        tree = [build(c) for c in sorted(children.get(None, []), key=lambda c: c["name"].lower())]
        n_items = len(self.s.nodes(self.org, "Item"))
        return {"tree": tree, "counts": {"classes": len(live), "items": n_items,
                                         "items_classified": sum(items.values()),
                                         "parts": self.s.count(self.org, "Part"),
                                         "parts_classified": sum(parts.values())}}

    def item_classes(self) -> list[dict]:
        """Every live item class, flat, by its path (for pickers)."""
        live = [c for c in self.s.nodes(self.org, "ItemClass") if not c.get("retired")]
        return sorted((self._class_brief(c) for c in live), key=lambda b: [x.lower() for x in b["path"]])

    def item_class(self, class_id: str) -> dict:
        """One item class: its path, code, level, description, the classes inside it,
        its attributes (inherited first, each with the class it's from; own_attributes:
        just its own), and the items and parts in it or a class inside it."""
        node = self._get(class_id, "ItemClass")
        ids = {c["id"] for c in self._class_subtree(class_id)}
        found = self.items(item_class_id=class_id) if not node.get("retired") else []
        parts = [pt for pt in self.s.nodes(self.org, "Part") if (self._effective_class(pt)[0] or {}).get("id") in ids]
        return {
            **self._class_brief(node), "description": node.get("description", ""), "source": node.get("source", ""),
            "created": node.get("created"),
            "parent": self._class_brief(self._parent(class_id)),
            "children": [self._class_brief(c) for c in sorted(self._class_children(class_id),
                                                              key=lambda c: c["name"].lower())],
            "attributes": self._effective_attributes(class_id), "own_attributes": node.get("attributes") or [],
            "counts": {"items": len(found), "parts": len(parts)},
            "items": found[:MAX_LOCATION_POSITIONS],
            "parts": [self._part_brief(pt) for pt in sorted(parts, key=lambda pt: pt["part_number"].lower())
                      ][:MAX_LOCATION_POSITIONS],
        }

    # ---- manufacturers: a register of makers and the names they go by ------------------

    def _maker(self, manufacturer_id) -> dict:
        node = self._get(str(manufacturer_id or ""), "Manufacturer")
        if node.get("merged_into"):
            raise Invalid(f"{node['name']} was merged into another manufacturer; use that one.")
        if node.get("retired"):
            raise Invalid(f"{node['name']} has been retired from the register: restore it first.")
        return node

    def _makers(self) -> list[dict]:
        return [mk for mk in self.s.nodes(self.org, "Manufacturer")
                if not mk.get("merged_into") and not mk.get("retired")]

    def retire_manufacturer(self, manufacturer_id: str, reason="") -> dict:
        """Take a manufacturer out of the register (kept in the history). Nothing may be
        linked to it: items and parts link to another maker (or 'none') first, or the
        entry is merged into another."""
        node = self._maker(manufacturer_id)
        linked = [x for x in self.s.inn(self.org, node["id"], "MADE_BY") if x["label"] in ("Item", "Part")]
        if linked:
            items = sum(1 for x in linked if x["label"] == "Item")
            raise Invalid(f"{items} item(s) and {len(linked) - items} part(s) are linked to {node['name']}: link them "
                          "to another maker first (maintenance manufacturers.link; 'none' unlinks), or merge "
                          "this entry into another.")
        self._emit("manufacturer.retired", {"id": node["id"], "on": self.today(), "reason": _text(reason, "reason")})
        return {"retired": node["id"]}

    def restore_manufacturer(self, manufacturer_id: str) -> dict:
        node = self._get(str(manufacturer_id or ""), "Manufacturer")
        if node.get("merged_into"):
            raise Invalid(f"{node['name']} was merged into another manufacturer: it can't come back on its own.")
        self._not_retired(node)
        self._maker_names(node["name"], node.get("aliases") or [], but=node["id"])  # no clash since
        self._emit("manufacturer.restored", {"id": node["id"], "on": self.today()})
        return self.manufacturer(node["id"])

    def _maker_names(self, name, aliases, but: str | None = None) -> tuple[str, list[str]]:
        """A manufacturer's name and aliases from a request, checked: each names no
        other manufacturer (case, accents and punctuation aside)."""
        name = _text(name, "manufacturer's name", required=True)
        own, out = {maker_keys(name)[0]}, []
        for alias in _list(aliases, "aliases", MAX_ALIASES):
            alias = _text(alias, "alias")
            key = maker_keys(alias)[0]
            if alias and key and key not in own:
                own.add(key)
                out.append(alias)
        if len(out) > MAX_ALIASES:
            raise Invalid(f"At most {MAX_ALIASES} aliases on one manufacturer.")
        for mk in self._makers():
            if mk["id"] == but:
                continue
            for text in [mk["name"], *mk.get("aliases", [])]:
                if maker_keys(text)[0] in own:
                    raise Invalid(f"{text} is already in the register" + (
                        "." if _key(text) == _key(mk["name"]) else f", as a name for {mk['name']}.")
                        + " Add the alias there, or merge the two.")
        return name, out

    def create_manufacturer(self, name, aliases=()) -> dict:
        """A manufacturer in the register, with the other names it goes by ("K.S.B.",
        "KSB SE & Co. KGaA"): free text on items and parts is matched against them."""
        name, aliases = self._maker_names(name, aliases)
        self._quota("Manufacturer", MAX_MANUFACTURERS)
        mid = new_id()
        self._emit("manufacturer.created", {"id": mid, "name": name, "aliases": aliases, "on": self.today()})
        return self.manufacturer(mid)

    def update_manufacturer(self, manufacturer_id: str, name=None, add_aliases=(), remove_aliases=()) -> dict:
        """Rename a manufacturer, or add or take off aliases."""
        node = self._maker(manufacturer_id)
        drop = {maker_keys(a)[0] for a in _list(remove_aliases, "aliases to remove")}
        kept = [a for a in node.get("aliases") or [] if maker_keys(a)[0] not in drop]
        new_name, aliases = self._maker_names(node["name"] if name is None else name,
                                              kept + _list(add_aliases, "aliases to add"), but=node["id"])
        changes = {k: v for k, v in (("name", new_name), ("aliases", aliases)) if v != node.get(k)}
        if changes:
            self._emit("manufacturer.updated", {"id": node["id"], "changes": changes, "on": self.today()})
        return self.manufacturer(node["id"])

    def merge_manufacturers(self, manufacturer_id: str, into_id: str) -> dict:
        """Fold one manufacturer into another (two entries for the same maker): its links
        move across, and its name and aliases become the other's aliases."""
        old, into = self._maker(manufacturer_id), self._maker(into_id)
        if old["id"] == into["id"]:
            raise Invalid("Pick two different manufacturers.")
        keys, aliases = {maker_keys(into["name"])[0]}, []
        for alias in [*(into.get("aliases") or []), old["name"], *(old.get("aliases") or [])]:
            if maker_keys(alias)[0] not in keys:
                keys.add(maker_keys(alias)[0])
                aliases.append(alias)
        if len(aliases) > MAX_ALIASES:
            raise Invalid(f"Together they'd have more than {MAX_ALIASES} aliases. Take some off first.")
        self._emit("manufacturer.merged", {"id": old["id"], "into_id": into["id"], "aliases": aliases,
                                           "on": self.today()})
        return self.manufacturer(into["id"])

    def _maker_brief(self, node: dict | None) -> dict | None:
        return node and {"id": node["id"], "name": node["name"], "aliases": node.get("aliases") or []}

    def match_manufacturer(self, text) -> dict:
        """The register entry a manufacturer named in free text is, if any: by its name
        or an alias, case, accents, punctuation and spacing aside ("K.S.B." is KSB), or
        else without a trailing company form ("KSB AG"). how: name, alias or
        company_form. candidates: near misses (or several equally good) to choose from."""
        text = _text(text, "manufacturer", required=True)
        full, short = maker_keys(text)
        exact, loose, near = None, [], []
        for mk in self._makers():
            names = [mk["name"], *(mk.get("aliases") or [])]
            keys = [maker_keys(n) for n in names]
            hit = next((i for i, k in enumerate(keys) if k[0] == full), None)
            if hit is not None:
                exact = (mk, "name" if hit == 0 else "alias")
                break
            if short and any(k[1] == short for k in keys):
                loose.append(mk)
            elif len(short) >= 3 and any(k[1] and (k[1].startswith(short) or short.startswith(k[1]))
                                         for k in keys if len(k[1]) >= 3):
                near.append(mk)
        if exact:
            return {"text": text, "match": self._maker_brief(exact[0]), "how": exact[1], "candidates": []}
        if len(loose) == 1:
            return {"text": text, "match": self._maker_brief(loose[0]), "how": "company_form", "candidates": []}
        candidates = sorted(loose + near, key=lambda mk: mk["name"].lower())[:10]
        return {"text": text, "match": None, "how": None, "candidates": [self._maker_brief(mk) for mk in candidates]}

    def _made_by(self, node: dict) -> tuple[dict | None, str | None]:
        """An item's (or part's) register entry and where it comes from: "item" (its
        own link), "part" (its part's), or (None, None)."""
        own = self.s.out(self.org, node["id"], "MADE_BY")
        if own:
            return own[0], "item" if node["label"] == "Item" else "part"
        if node["label"] == "Item":
            part = self._item_part(node["id"])
            got = part and self.s.out(self.org, part["id"], "MADE_BY")
            if got:
                return got[0], "part"
        return None, None

    def link_manufacturer(self, target_id: str, manufacturer_id=None) -> dict:
        """Link an item or a part to its manufacturer in the register (None unlinks it).
        Its free-text manufacturer stays; if it had none, it takes the register's name."""
        node = self._classable(target_id)
        mid = self._maker(manufacturer_id)["id"] if manufacturer_id else None
        now = self.s.out(self.org, node["id"], "MADE_BY")
        if (now[0]["id"] if now else None) != mid:
            self._emit("manufacturer.linked", {"target_id": node["id"], "manufacturer_id": mid})
        if mid and not (node.get("manufacturer") or "").strip():
            name = self.s.node(self.org, mid)["name"]
            self._emit(f"{node['label'].lower()}.updated", {"id": node["id"], "changes": {"manufacturer": name}}
                       | ({"on": self.today()} if node["label"] == "Item" else {}))
        return self._view(node)

    def link_manufacturers_by_name(self, dry_run: bool = True) -> dict:
        """Link every item and part with a manufacturer typed in and no link of its own
        to the register entry that text matches (match_manufacturer: by name or alias,
        or one entry without a company form). dry_run: only say what would be linked.
        unmatched: the texts no entry matches, most used first (to add, or to alias)."""
        links, unmatched, cache = [], {}, {}
        for node in sorted(self.s.nodes(self.org, "Item") + self.s.nodes(self.org, "Part"),
                           key=lambda n: (n["label"], n["name"].lower())):
            text = (node.get("manufacturer") or "").strip()
            if not text or self.s.out(self.org, node["id"], "MADE_BY"):
                continue
            if text not in cache:
                cache[text] = self.match_manufacturer(text)
            found = cache[text]
            if found["match"]:
                links.append({"target": {"id": node["id"], "kind": node["label"].lower(), "name": node["name"]},
                              "text": text, "manufacturer": {"id": found["match"]["id"],
                                                             "name": found["match"]["name"]}, "how": found["how"]})
            else:
                unmatched[text] = unmatched.get(text, 0) + 1
        if not dry_run:
            for link in links:
                self._emit("manufacturer.linked", {"target_id": link["target"]["id"],
                                                   "manufacturer_id": link["manufacturer"]["id"]})
        return {"dry_run": dry_run, "links": links,
                "unmatched": [{"text": t, "count": n} for t, n in sorted(unmatched.items(), key=lambda x: (-x[1], x[0]))]}

    def manufacturers(self) -> list[dict]:
        """The register: each manufacturer with its aliases and how many items and parts
        are linked to it (items: their own link or their part's)."""
        items: dict[str, int] = {}
        for item in self.s.nodes(self.org, "Item"):
            mk, _ = self._made_by(item)
            if mk:
                items[mk["id"]] = items.get(mk["id"], 0) + 1
        out = []
        for mk in sorted(self._makers(), key=lambda mk: mk["name"].lower()):
            parts = sum(1 for x in self.s.inn(self.org, mk["id"], "MADE_BY") if x["label"] == "Part")
            out.append({**self._maker_brief(mk), "items": items.get(mk["id"], 0), "parts": parts})
        return out

    def manufacturer(self, manufacturer_id: str) -> dict:
        """A manufacturer: its aliases, and the items and parts linked to it (items: their
        own link or their part's). A merged one says what it was merged into."""
        node = self._get(manufacturer_id, "Manufacturer")
        into = node.get("merged_into") and self.s.node(self.org, node["merged_into"])
        parts = [x for x in self.s.inn(self.org, manufacturer_id, "MADE_BY") if x["label"] == "Part"]
        found = self.items(manufacturer_id=manufacturer_id) if not into else []
        return {**self._maker_brief(node), "created": node.get("created"), "retired": bool(node.get("retired")),
                "merged_into": into and {"id": into["id"], "name": into["name"]},
                "counts": {"items": len(found), "parts": len(parts)},
                "items": found[:MAX_LOCATION_POSITIONS],
                "parts": [self._part_brief(pt) for pt in sorted(parts, key=lambda pt: pt["part_number"].lower())
                          ][:MAX_LOCATION_POSITIONS]}

    # ---- conditions: what things are exposed to (optional) ------------------------------
    # A register the workspace keeps (or imports: conditions.py): Outdoor, Coastal,
    # Seawater, Hazardous area › Zone 1, Ambient temperature (°C). A condition is
    # presence-only or carries a value in its unit. Applied to a location, a position, an
    # item or a connection (EXPOSED_TO {value, note}), or excluded on one
    # (NOT_EXPOSED_TO): an indoor room inside an outdoor site isn't Outdoor.
    #
    # What applies to a thing is worked out when it's read, so a move changes it at
    # once: its own conditions, then (position) the positions above it, through an item
    # it sits in to that item's position, then the location it's at and the locations
    # around that; (item) its own, then its position's when fitted, or the location it's
    # placed at; (location) its own and the locations around it. The nearest mention of
    # a condition wins: its value, or its exclusion. A connection has only its own.

    CONDITION_KINDS = ("presence", "value")
    _EXPOSABLE = ("Location", "Position", "Item", "Interface")

    def _live_condition(self, condition_id) -> dict:
        node = self._get(str(condition_id or ""), "Condition")
        if node.get("retired"):
            raise Invalid(f"The condition {node['name']} has been retired.")
        return node

    def _condition_children(self, condition_id: str | None) -> list[dict]:
        """The live conditions directly inside one (None: the top level)."""
        if condition_id is None:
            return [c for c in self.s.nodes(self.org, "Condition") if not c.get("retired") and not self._parent(c["id"])]
        return [c for c in self.s.inn(self.org, condition_id, "PART_OF")
                if c["label"] == "Condition" and not c.get("retired")]

    def _condition_chain(self, condition_id: str) -> list[dict]:
        """A condition and the conditions above it, top first."""
        return [self.s.node(self.org, a) for a in reversed(self._ancestor_ids(condition_id))] + [
            self.s.node(self.org, condition_id)]

    def _condition_brief(self, node: dict | None) -> dict | None:
        if not node:
            return None
        path = [c["name"] for c in self._condition_chain(node["id"])]
        return {"id": node["id"], "name": node["name"], "code": node.get("code", ""),
                "kind": node.get("kind") or "presence", "unit": node.get("unit", ""), "path": path,
                "display": " › ".join(path), "retired": bool(node.get("retired"))}

    @staticmethod
    def _condition_name(name) -> str:
        name = _text(name, "condition's name", required=True)
        if ">" in name or "›" in name:
            raise Invalid("A condition's name can't contain > or › (they separate the levels of a path).")
        return name

    def _condition_kind(self, kind, unit) -> tuple[str, str]:
        """(kind, unit) from a request: a unit makes it a value condition unless said otherwise."""
        unit = _text(unit, "unit", max_len=20)
        kind = kind or ("value" if unit else "presence")
        if kind not in self.CONDITION_KINDS:
            raise Invalid("A condition's kind is presence (it applies or it doesn't) or value (with a number, "
                          "in its unit).")
        if kind == "presence" and unit:
            raise Invalid("Only a value condition has a unit.")
        return kind, unit

    def _condition_sibling(self, parent_id: str | None, name: str, but: str | None = None) -> dict | None:
        return next((c for c in self._condition_children(parent_id) if _key(c["name"]) == _key(name)
                     and c["id"] != but), None)

    def _condition_height(self, condition_id: str) -> int:
        kids = self._condition_children(condition_id)
        return 1 + max((self._condition_height(k["id"]) for k in kids), default=0)

    def create_condition(self, name, parent_id=None, kind=None, unit="", code="", description="", source="") -> dict:
        """A condition in the register: presence-only ('Outdoor') or a value in a unit
        ('Ambient temperature', °C; kind value), inside another (parent_id: 'Hazardous
        area' for 'Zone 1') or at the top. code: the user's own."""
        name = self._condition_name(name)
        kind, unit = self._condition_kind(kind, unit)
        parent = self._live_condition(parent_id) if parent_id else None
        if parent and len(self._ancestor_ids(parent["id"])) + 2 > MAX_CONDITION_DEPTH:
            raise Invalid(f"Conditions go at most {MAX_CONDITION_DEPTH} levels deep.")
        if self._condition_sibling(parent and parent["id"], name):
            raise Invalid(f"There's already a condition called {name} there.")
        self._quota("Condition", MAX_CONDITIONS)
        cid = new_id()
        self._emit("condition.created", {
            "id": cid, "name": name, "parent_id": parent and parent["id"], "kind": kind, "unit": unit,
            "code": _text(code, "code"), "description": _text(description, "description"), "on": self.today()}
            | ({"source": _text(source, "source")} if source else {}))
        return self.condition(cid)

    def _valued(self, condition_id: str) -> bool:
        """Whether anything has a value for the condition."""
        return any((self.s.edge(self.org, "EXPOSED_TO", x["id"], condition_id) or {}).get("value") is not None
                   for x in self.s.inn(self.org, condition_id, "EXPOSED_TO"))

    def update_condition(self, condition_id: str, name=None, kind=None, unit=None, code=None, description=None,
                         parent_id=...) -> dict:
        """Rename a condition, change its kind, unit, code or description, or move it
        (parent_id; None: to the top level), never inside itself. A value condition with
        values recorded stays one."""
        node = self._live_condition(condition_id)
        changes = {}
        if name is not None:
            changes["name"] = self._condition_name(name)
        if kind is not None or unit is not None:
            new_kind = kind or ("value" if unit else node.get("kind") or "presence")
            new_kind, new_unit = self._condition_kind(new_kind, ("" if new_kind == "presence" else node.get("unit", ""))
                                                      if unit is None else unit)
            if new_kind == "presence" and node.get("kind") == "value" and self._valued(condition_id):
                raise Invalid(f"Values are recorded for {node['name']}: it stays a value condition.")
            changes |= {"kind": new_kind, "unit": new_unit}
        for key, value in (("code", code), ("description", description)):
            if value is not None:
                changes[key] = _text(value, key)
        parent = self._parent(condition_id)
        parent_now = parent and parent["id"]
        if parent_id is not ...:
            target = self._live_condition(parent_id)["id"] if parent_id else None
            if target and (target == condition_id or condition_id in self._ancestor_ids(target)):
                raise Invalid("A condition can't sit inside itself.")
            if target != parent_now:
                depth = (len(self._ancestor_ids(target)) + 1 if target else 0) + self._condition_height(condition_id)
                if depth > MAX_CONDITION_DEPTH:
                    raise Invalid(f"Conditions go at most {MAX_CONDITION_DEPTH} levels deep.")
                changes["parent_id"] = target
                parent_now = target
        if self._condition_sibling(parent_now, changes.get("name", node["name"]), but=condition_id):
            raise Invalid(f"There's already a condition called {changes.get('name', node['name'])} there.")
        changes = {k: v for k, v in changes.items()
                   if k == "parent_id" or v != node.get(k, "presence" if k == "kind" else "")}
        if changes:
            self._emit("condition.updated", {"id": condition_id, "changes": changes, "on": self.today()})
        return self.condition(condition_id)

    def retire_condition(self, condition_id: str, reason="") -> None:
        """Take a condition out of use: it no longer applies anywhere (it stays in the
        history). The conditions inside it go first."""
        self._live_condition(condition_id)
        if self._condition_children(condition_id):
            raise Invalid("Conditions inside it are still in use. Retire or move them first.")
        self._emit("condition.retired", {"id": condition_id, "on": self.today(), "reason": _text(reason, "reason")})

    def restore_condition(self, condition_id: str) -> dict:
        """Bring a retired condition back into the register: it applies again wherever
        it was applied."""
        node = self._get(condition_id, "Condition")
        self._not_retired(node)
        parent = self._parent(condition_id)
        if parent and parent.get("retired"):
            raise Invalid(f"{parent['name']} (the condition it sits inside) is retired: restore that first.")
        if self._condition_sibling(parent and parent["id"], node["name"], but=condition_id):
            raise Invalid(f"There's already a condition called {node['name']} there: rename that one first.")
        self._emit("condition.restored", {"id": condition_id, "on": self.today()})
        return self.condition(condition_id)

    def _exposable(self, target_id) -> dict:
        node = self.s.node(self.org, str(target_id or ""))
        if node is None or node["label"] not in self._EXPOSABLE:
            raise NotFound(target_id)
        if node.get("retired"):
            raise Invalid(f"{node.get('name') or 'That connection'} has been retired.")
        return node

    def _own_conditions(self, node_id: str) -> list[tuple[dict, dict, bool]]:
        """(condition, the edge's properties, excluded) for each condition applied to or
        excluded on the node itself, retired ones too."""
        out = []
        for edge, excluded in (("EXPOSED_TO", False), ("NOT_EXPOSED_TO", True)):
            for c in self.s.out(self.org, node_id, edge):
                out.append((c, self.s.edge(self.org, edge, node_id, c["id"]) or {}, excluded))
        return out

    def _condition_value(self, cond: dict, value):
        if value in (None, ""):
            return None
        if (cond.get("kind") or "presence") != "value":
            raise Invalid(f"{cond['name']} has no value: it applies or it doesn't. Put any detail in the note.")
        return self._attribute_value({"name": cond["name"], "kind": "number", "unit": cond.get("unit", "")}, value)

    def _set_exposure(self, target_id, condition_id, excluded: bool, value=None, note="") -> dict:
        node = self._exposable(target_id)
        cond = self._live_condition(condition_id)
        if excluded and node["label"] == "Interface":
            raise Invalid("A connection has only its own conditions, so there's nothing to exclude there: remove "
                          "the condition instead.")
        value = None if excluded else self._condition_value(cond, value)
        note = _text(note, "note", max_len=500)
        own = {c["id"]: (props, ex) for c, props, ex in self._own_conditions(node["id"])}
        if cond["id"] not in own and len(own) >= MAX_CONDITIONS_EACH:
            raise LimitReached(f"At most {MAX_CONDITIONS_EACH} conditions on one {node['label'].lower()}.")
        now = own.get(cond["id"])
        if now is None or now[1] != excluded or now[0].get("note", "") != note or now[0].get("value") != value:
            self._emit("condition.applied", {"target_id": node["id"], "condition_id": cond["id"], "note": note,
                                             "on": self.today()}
                       | ({"excluded": True} if excluded else {"value": value}))
        return self.conditions_of(node["id"])

    def apply_condition(self, target_id: str, condition_id: str, value=None, note="") -> dict:
        """Say a location, position, item or connection is exposed to a condition, with a
        value for a value condition (in its unit: 45, or '45 °C' for °C) and a note
        ('salt spray, severe'). Again: changes the value or note. Returns the target's
        conditions."""
        return self._set_exposure(target_id, condition_id, False, value, note)

    def exclude_condition(self, target_id: str, condition_id: str, note="") -> dict:
        """Stop a condition inherited from above at a location, position or item (and so
        below it): the control room inside an outdoor site isn't Outdoor."""
        return self._set_exposure(target_id, condition_id, True, None, note)

    def remove_condition(self, target_id: str, condition_id: str) -> dict:
        """Take a condition (or an exclusion) off a location, position, item or connection:
        what's inherited from above applies again."""
        node = self._exposable(target_id)
        cond = self._get(str(condition_id or ""), "Condition")
        if not any(c["id"] == cond["id"] for c, _, _ in self._own_conditions(node["id"])):
            raise Invalid(f"{cond['name']} isn't set on {node.get('name') or 'that connection'} itself. (One "
                          "inherited from above can be excluded here.)")
        self._emit("condition.removed", {"target_id": node["id"], "condition_id": cond["id"], "on": self.today()})
        return self.conditions_of(node["id"])

    def _exposure_chain(self, node: dict) -> list[dict]:
        """The nodes whose conditions reach ``node``, nearest first (see above)."""
        chain: list[dict] = []
        seen: set[str] = set()

        def add(n):
            if n and n["id"] not in seen:
                seen.add(n["id"])
                chain.append(n)
                return True
            return False

        def locations_from(loc):
            if loc:
                add(loc)
                for a in reversed(self._location_path(loc["id"])):
                    add(self.s.node(self.org, a["id"]))

        def position_up(pid):
            # The positions above it (through an item to its position), then where it is.
            start, node_ = pid, self.s.node(self.org, pid)
            while node_ is not None and add(node_):
                if node_["label"] == "Item":
                    fitment = self._current_fitment_of_item(node_["id"])
                    node_ = fitment and self.s.out(self.org, fitment["id"], "AT")[0]
                else:
                    node_ = self._parent(node_["id"])
            locations_from(self._located(start)[0])

        if node["label"] == "Location":
            locations_from(node)
        elif node["label"] == "Position":
            position_up(node["id"])
        elif node["label"] == "Item":
            add(node)
            fitment = self._current_fitment_of_item(node["id"])
            if fitment:
                position_up(self.s.out(self.org, fitment["id"], "AT")[0]["id"])
            else:
                placed = self._placement_now(node["id"])
                locations_from(placed and placed[1])
        else:
            add(node)
        return chain

    def _effective_conditions(self, node: dict) -> list[dict]:
        """Every live condition that reaches the node, each from its nearest mention:
        [{condition, value, note, since, excluded, own, source}]."""
        decided: dict[str, dict] = {}
        for n in self._exposure_chain(node):
            for cond, props, excluded in self._own_conditions(n["id"]):
                if cond.get("retired") or cond["id"] in decided:
                    continue
                own = n["id"] == node["id"]
                decided[cond["id"]] = {
                    "condition": self._condition_brief(cond), "value": None if excluded else props.get("value"),
                    "note": props.get("note", ""), "since": props.get("on"), "excluded": excluded, "own": own,
                    "source": {"id": n["id"], "name": n.get("name") or "connection", "kind": n["label"]}}
        return sorted(decided.values(), key=lambda e: [x.lower() for x in e["condition"]["path"]])

    def _conditions_view(self, node: dict) -> dict:
        """What a page shows: the conditions that apply (own, or from where) and the ones
        stopped here or above."""
        found = self._effective_conditions(node)
        return {"conditions": [e for e in found if not e["excluded"]],
                "excluded_conditions": [e for e in found if e["excluded"]]}

    def conditions_of(self, target_id: str) -> dict:
        """A location's, position's, item's or connection's conditions: each one that
        applies with its value, note and source (own, or the location or position it comes
        from), and excluded: the ones stopped there or above (and where)."""
        node = self.s.node(self.org, str(target_id or ""))
        if node is None or node["label"] not in self._EXPOSABLE:
            raise NotFound(target_id)
        view = self._conditions_view(node)
        return {"target": {"id": node["id"], "name": node.get("name") or "connection", "kind": node["label"]},
                "conditions": view["conditions"], "excluded": view["excluded_conditions"]}

    def _exposed(self, condition_id: str) -> tuple[list[dict], list[dict]]:
        """What a condition is applied to, and excluded on, directly."""
        return (self.s.inn(self.org, condition_id, "EXPOSED_TO"), self.s.inn(self.org, condition_id, "NOT_EXPOSED_TO"))

    def condition_tree(self) -> dict:
        """The register as a tree: each live condition with its kind, unit, code and
        description, and where it's applied (applied) and excluded (excluded) directly."""
        live = [c for c in self.s.nodes(self.org, "Condition") if not c.get("retired")]
        children: dict[str | None, list] = {}
        for c in live:
            parent = self._parent(c["id"])
            children.setdefault(parent["id"] if parent else None, []).append(c)

        def build(c):
            applied, excluded = self._exposed(c["id"])
            return {"id": c["id"], "name": c["name"], "kind": c.get("kind") or "presence", "unit": c.get("unit", ""),
                    "code": c.get("code", ""), "description": c.get("description", ""), "source": c.get("source", ""),
                    "applied": len(applied), "excluded": len(excluded),
                    "children": [build(k) for k in sorted(children.get(c["id"], []), key=lambda k: k["name"].lower())]}

        return {"tree": [build(c) for c in sorted(children.get(None, []), key=lambda c: c["name"].lower())],
                "counts": {"conditions": len(live)}}

    def conditions(self) -> list[dict]:
        """Every live condition, flat, by its path (for pickers)."""
        live = [c for c in self.s.nodes(self.org, "Condition") if not c.get("retired")]
        return sorted((self._condition_brief(c) for c in live), key=lambda b: [x.lower() for x in b["path"]])

    def condition(self, condition_id: str) -> dict:
        """One condition: its path, kind, unit, code and description, the conditions inside
        it, and what it's applied to (with values and notes) or excluded on, directly."""
        node = self._get(condition_id, "Condition")
        applied, excluded = self._exposed(condition_id)

        def row(n, edge):
            props = self.s.edge(self.org, edge, n["id"], condition_id) or {}
            return {"id": n["id"], "name": n.get("name") or "connection", "kind": n["label"],
                    "value": props.get("value"), "note": props.get("note", ""), "since": props.get("on")}

        order = lambda r: (r["kind"], r["name"].lower())  # noqa: E731
        return {**self._condition_brief(node), "description": node.get("description", ""),
                "source": node.get("source", ""), "created": node.get("created"),
                "parent": self._condition_brief(self._parent(condition_id)),
                "children": [self._condition_brief(c) for c in sorted(self._condition_children(condition_id),
                                                                      key=lambda c: c["name"].lower())],
                "applied_to": sorted((row(n, "EXPOSED_TO") for n in applied), key=order),
                "excluded_on": sorted((row(n, "NOT_EXPOSED_TO") for n in excluded), key=order)}

    def _filter_ids(self, item_class_id=None, manufacturer_id=None) -> tuple:
        """The classes (a class and those inside it) and the manufacturer a list is
        filtered to: None for no filter, "none" for the unclassified or unlinked."""
        classes = maker = None
        if item_class_id:
            classes = "none" if item_class_id == "none" else {
                c["id"] for c in self._class_subtree(self._get(str(item_class_id), "ItemClass")["id"])}
        if manufacturer_id:
            if manufacturer_id == "none":
                maker = "none"
            else:
                node = self._get(str(manufacturer_id), "Manufacturer")
                maker = node.get("merged_into") or node["id"]
        return classes, maker

    def _kept(self, node: dict, classes, maker) -> bool:
        if classes is not None:
            cls = (self._effective_class(node)[0] or {}).get("id")
            if (cls is not None) if classes == "none" else (cls not in classes):
                return False
        if maker is not None:
            mk = (self._made_by(node)[0] or {}).get("id")
            if (mk is not None) if maker == "none" else (mk != maker):
                return False
        return True

    # ---- items, locations and classes: reading ---------------------------------------

    def _task_views_on(self, node_id: str) -> list[dict]:
        """The live tasks on a position, item or location, soonest due first."""
        return sorted((self._task_view(t) for t in self._tasks_on(node_id)), key=lambda t: t["next_due"] or "9999")

    def _work_orders_on(self, node_id: str) -> list[dict]:
        """The work orders on a position, item or location, newest first. Work orders off:
        the closed ones only (the record of work done; open ones from before are hidden)."""
        wos = [w for w in self.s.inn(self.org, node_id, "ON") if w["label"] == "WorkOrder"
               and (work_management_on() or w["status"] == "closed")]
        return [self._wo_brief(w) for w in sorted(wos, key=lambda w: w["number"], reverse=True)]

    def _points_on(self, node_id: str) -> list[dict]:
        return [self.point(mp["id"]) for mp in sorted(
            (x for x in self.s.inn(self.org, node_id, "ON") if x["label"] == "MeasurementPoint" and not x.get("retired")),
            key=lambda x: (x.get("kind") != "counter", x["name"].lower()))]

    MAX_POINTS_AT = 500

    # ---- consumables used at a position (Nov 2026) ---------------------------------------
    # Salt added to the pool is neither a reading nor a setting: it's a consumption. A
    # consumable is a catalogue part (or, with none, a name) used at a position: each
    # addition is a consumable.used event, taken out of stock at a store when the part has
    # enough there (the existing stock.adjusted). A part used on a work order at the
    # position (work_order.part_used) counts too. The Measurements tab lists one row per
    # consumable listed on a position's parts list (role consumable) or used there.

    MAX_CONSUMABLE_USES = 200

    def _places_up(self, position_id: str) -> list[str]:
        """The locations a position is at, nearest first: its own (or the nearest
        parent's) and the places that contain it."""
        node, seen = self.s.node(self.org, position_id), set()
        loc = None
        while node and node["id"] not in seen:
            seen.add(node["id"])
            at = self.s.out(self.org, node["id"], "LOCATED_AT")
            if at:
                loc = at[0]
                break
            up = [x for x in self.s.out(self.org, node["id"], "PART_OF") if x["label"] == "Position"]
            node = up[0] if up else None
        out = []
        while loc and loc["id"] not in out:
            out.append(loc["id"])
            up = [x for x in self.s.out(self.org, loc["id"], "PART_OF") if x["label"] == "Location"]
            loc = up[0] if up else None
        return out

    def _consumable_store(self, part_id: str, position_id: str, qty: float, location_id=None) -> str | None:
        """Where a use comes out of stock: the store given, else one holding enough,
        nearest the position first (its place, then the places containing it), then the
        fullest. None when no store holds enough (the use is recorded without a stock
        movement)."""
        if location_id:
            return location_id
        held = {}
        for st in self._stocks(part_id):
            at = self.s.out(self.org, st["id"], "AT")
            if at and not at[0].get("retired") and st.get("quantity", 0) >= qty:
                held[at[0]["id"]] = st["quantity"]
        if not held:
            return None
        for loc in self._places_up(position_id):
            if loc in held:
                return loc
        return max(held, key=lambda k: held[k])

    def record_consumable_use(self, position_id: str, qty, part_id=None, name="", unit=None, cost=None, on=None,
                              note="", work_order_id=None, at=None, from_location_id=None) -> dict:
        """A consumable added at a position: qty of a catalogue part (part_id) or of a
        named one (name, with its unit), on a day (default today; at: a time of day),
        with its cost (default qty × the part's unit cost) and a note. A catalogue part
        comes out of stock at a store holding enough (nearest the position first); the
        answer says which. work_order_id: the work order it was added on. Returns the
        position's consumable row for it."""
        position = self._get(position_id, "Position")
        if position.get("retired"):
            raise Invalid("That position has been retired.")
        amount = _number(qty, "quantity", 0, MAX_AMOUNT)
        if amount <= 0:
            raise Invalid("The quantity must be more than 0.")
        part = self._live_part(part_id) if part_id else None
        label = part["name"] if part else _text(name, "consumable's name", required=True)[:200]
        unit = (part.get("unit") if part and not unit else _text(unit, "unit")[:20]) or ""
        if part and part.get("unit") and unit and unit.lower() != str(part["unit"]).lower():
            raise Invalid(f"{part['name']} is counted in {part['unit']}: give the quantity in {part['unit']}.")
        if cost in (None, "") and part and part.get("unit_cost") is not None:
            cost = round(amount * part["unit_cost"], 2)
        timed = {}
        if at not in (None, ""):
            day, stamp, _prec = _reading_time(at, None, self.tz, time_zones.now(), "use")
            timed = {"at": stamp} if stamp else {}
        else:
            day = _day(on, today=self.today())
        if day > self.today():
            raise _future_reading(time_zones.now(), self.tz, what="use")
        if work_order_id:
            self._need_work_management()
            self._open_or_closed(work_order_id)
        store = self._consumable_store(part["id"], position_id, amount, from_location_id) if part else None
        if store:
            self.adjust_stock(part["id"], store, -amount, f"used at {position['name']}"[:200], on=day,
                              work_order_id=work_order_id)
        use_id = new_id()
        self._emit("consumable.used", {
            "id": use_id, "position_id": position_id, "part_id": part["id"] if part else None, "name": label,
            "qty": amount, "unit": unit, "cost": self._amount(cost, "cost"), "on": day, **timed,
            "note": _text(note, "note"), "work_order_id": work_order_id or None, "from_location_id": store})
        row = next((r for r in self._consumable_rows(position_id)
                    if (r["part"] and part and r["part"]["id"] == part["id"]) or (not part and not r["part"]
                                                                                  and r["name"].lower() == label.lower())),
                   None)
        return {"use_id": use_id, "from_location": store and self.s.node(self.org, store)["name"], "consumable": row}

    def _consumable_rows(self, position_id: str) -> list[dict]:
        """A position's consumables: each part listed as a consumable on its parts list,
        and each part or name used there (consumable.used, or a work order's part used),
        with its uses newest first, stock by store, and what the LSA of the position's
        tasks says a dose is (lsa: [{task, qty, unit, interval, interval_unit}])."""
        position = self.s.node(self.org, position_id)
        rows: dict[str, dict] = {}

        def row_for(part, name, unit=""):
            key = f"part:{part['id']}" if part else f"name:{name.strip().lower()}"
            if key not in rows:
                rows[key] = {"key": f"{position_id}:{key}", "position": {"id": position_id, "name": position["name"]},
                             "name": part["name"] if part else name.strip(),
                             "unit": (part.get("unit") if part else unit) or unit or "",
                             "part": part and {"id": part["id"], "part_number": part["part_number"], "name": part["name"],
                                               "unit": part.get("unit") or "", "unit_cost": part.get("unit_cost")},
                             "listing_id": None, "uses": []}
            return rows[key]

        for x in self._listings_at(position_id):
            if x.get("role") == "consumable":
                pt = self.s.out(self.org, x["id"], "LISTS")[0]
                row_for(pt, pt["name"])["listing_id"] = x["id"]
        for u in self.s.inn(self.org, position_id, "USED_AT"):
            if u["label"] != "ConsumableUse" or u.get("removed"):
                continue
            pt = self.s.node(self.org, u["part_id"]) if u.get("part_id") else None
            wo = self.s.node(self.org, u["work_order_id"]) if u.get("work_order_id") else None
            store = self.s.node(self.org, u["from_location_id"]) if u.get("from_location_id") else None
            row_for(pt, u["name"], u.get("unit", ""))["uses"].append({
                "id": u["id"], "on": u["on"], "at": u.get("at"), "qty": u["qty"], "cost": u.get("cost"),
                "note": u.get("note", ""), "work_order": wo and {"id": wo["id"], "number": wo["number"]},
                "from_location": store and {"id": store["id"], "name": store["name"]}})
        # A consumable part used on a work order at the position (its parts used).
        for wo in self.s.inn(self.org, position_id, "ON"):
            if wo["label"] != "WorkOrder" or wo.get("status") == "cancelled":
                continue
            for e in self.s.inn(self.org, wo["id"], "OF"):
                if e["label"] != "PartUse" or e.get("removed") or not e.get("part_id"):
                    continue
                key = f"part:{e['part_id']}"
                if key not in rows:
                    continue
                rows[key]["uses"].append({
                    "id": e["id"], "on": wo.get("closed") or wo.get("opened") or "", "at": None, "qty": e["quantity"],
                    "cost": None if e.get("unit_cost") is None else round(e["quantity"] * e["unit_cost"], 2),
                    "note": e.get("note", ""), "work_order": {"id": wo["id"], "number": wo["number"]},
                    "from_location": None})
        tasks = self._tasks_on(position_id)
        for r in rows.values():
            r["uses"].sort(key=lambda u: (u["on"] or "", u["at"] or ""), reverse=True)
            r["uses"] = r["uses"][:self.MAX_CONSUMABLE_USES]
            if r["part"]:
                r["part"]["stock"] = [{"location": s_["location"], "on_hand": s_["on_hand"]}
                                      for s_ in self._stock_brief(r["part"]["id"])]
            names = {r["name"].lower()} | ({r["part"]["name"].lower()} if r["part"] else set())
            r["lsa"] = [{"task": {"id": t["id"], "name": t["name"]}, "qty": c.get("qty"), "unit": c.get("unit", ""),
                         "interval": t.get("interval"), "interval_unit": t.get("unit")}
                        for t in tasks for c in ((t.get("resources") or {}).get("consumables") or [])
                        if str(c.get("name", "")).strip().lower() in names]
        return sorted(rows.values(), key=lambda r: r["name"].lower())

    def _stock_brief(self, part_id: str) -> list[dict]:
        out = []
        for st in self._stocks(part_id):
            at = self.s.out(self.org, st["id"], "AT")
            if at and not at[0].get("retired"):
                out.append({"location": {"id": at[0]["id"], "name": at[0]["name"]}, "on_hand": st.get("quantity", 0)})
        return sorted(out, key=lambda x: x["location"]["name"].lower())

    def points_at(self, position_ids=(), item_ids=(), location_ids=()) -> dict:
        """The live measurement points on several positions and items at once (the
        Explorer's Measurements tab: a branch of the tree), each as ``point`` gives it
        (its position or item, latest reading, limits, status and recent readings).
        Ids that aren't a position or an item here are skipped. At most
        MAX_POINTS_AT points; ``more`` says some were left out. ``channels``: the live
        signal channels (sensors that send snapshots) on the same positions and items,
        each as ``channel_row`` gives it (the tab lists them beside the points).
        ``consumables``: what's added at the positions (salt, acid), as _consumable_rows."""
        out, channels, seen = [], [], set()
        more = False
        for label, ids in (("Position", position_ids), ("Item", item_ids), ("Location", location_ids)):
            for nid in ids:
                if nid in seen or not self.s.node(self.org, nid, label):
                    continue
                seen.add(nid)
                for x in self.s.inn(self.org, nid, "ON"):
                    if x.get("retired"):
                        continue
                    if x["label"] == "SignalChannel":
                        channels.append(self.channel_row(x))
                    elif x["label"] == "MeasurementPoint" and not more:
                        if len(out) >= self.MAX_POINTS_AT:
                            more = True
                            continue
                        out.append(self.point(x["id"]))
        channels.sort(key=lambda c: c["name"].lower())
        # The consumables used (or listed) at the positions: the tab's consumable rows.
        consumables = [r for pid in position_ids if self.s.node(self.org, pid, "Position")
                       for r in self._consumable_rows(pid)]
        return {"points": out, "more": more, "channels": channels, "consumables": consumables}

    def item(self, id: str) -> dict:
        """An item: its details and nameplate, where it's fitted and where it is now
        (fitted: its position's location; otherwise where it's placed, or last_at:
        where it came out), every position it has been fitted to, its placements, its
        own positions (an engine's turbos) and photos; its own tasks (they follow it),
        work orders and measurement points (an hour meter of its own)."""
        item = self._get(id, "Item")
        fitments = sorted(self._fitments_of(id), key=lambda f: f["from"], reverse=True)
        current = next((f for f in fitments if f.get("to") is None), None)
        placements = sorted([p for p in self.s.out(self.org, id, "IN") if p["label"] == "Placement"],
                            key=lambda p: p["from"], reverse=True)
        where = self.whereabouts(id)
        placed_now = (self._placement_now(id) or ({},))[0].get("id")
        own = [c for c in self.s.inn(self.org, id, "PART_OF") if c["label"] == "Position" and not c.get("retired")]
        fitted_to = current and self._fitment_view(current)["position"]
        position = fitted_to and self.s.node(self.org, fitted_to["id"])
        cls = self._class_key(position) if position else ""
        class_cost = cls and (self.s.node(self.org, class_id(self.org, cls)) or {}).get("replacement_cost")
        return {
            **{k: item.get(k, "") for k in self.ITEM_FIELDS}, "id": id, "nameplate": item.get("nameplate") or {},
            "note_history": item.get("note_history") or [], "retired": bool(item.get("retired")),
            "retired_on": item.get("retired_on") if item.get("retired") else None,
            "out_of_service": self._service_view(id),
            "created": item.get("created"), "coordinates": item.get("coordinates"),
            **{k: _dated_view(item.get(k)) for k in ("purchase_date", "in_service_date", "manufacture_date")},
            "replacement_cost": item.get("replacement_cost"),
            "class_replacement_cost": class_cost and {**class_cost, "position_class": self._class_label(cls),
                                                      "class_key": cls},
            "warranty": warranty_view(item.get("warranty"), self.today()),
            "documents": self.documents_of(id),
            "fitted_to": fitted_to,
            **where,
            "history": [self._fitment_view(f) for f in fitments],
            # Every placement; current marks the one that says where it is now (none while
            # it's fitted: older placements of a fitted item stay here as history).
            "placements": [{"from": p["from"], "to": p.get("to"), "current": p["id"] == placed_now,
                            "location": (lambda l: l and {"id": l[0]["id"], "name": l[0]["name"]})(
                                self.s.out(self.org, p["id"], "AT"))} for p in placements],
            "positions": [{"id": c["id"], "name": c["name"],
                           "item": (lambda f: f and self._fitment_view(f)["item"])(self.current_fitment(c["id"]))}
                          for c in sorted(own, key=lambda c: c["name"].lower())],
            "photos": self.photos_of(id),
            "tasks": self._task_views_on(id),
            "work_orders": self._work_orders_on(id),
            "measurements": self._points_on(id),
            # What kind of thing it is (its own class, else its part's) and its attributes;
            # the catalogue part (make and model) it is, and its maker in the register.
            **self._item_class_view(item),
            "part": (lambda pt: pt and {k: pt.get(k) for k in ("id", "part_number", "name", "manufacturer")})(
                self._item_part(id)),
            "manufacturer_entry": (lambda found: found[0] and {**self._maker_brief(found[0]), "via": found[1]})(
                self._made_by(item)),
            # The product it is: built from one (top_position_id: its tree), or of a product's part.
            "product": self._item_product(id),
            # What it's exposed to: its own conditions, then its position's or where it's placed.
            **self._conditions_view(item),
        }

    def location(self, id: str) -> dict:
        """A location: its path and the locations inside it; the positions there (set on
        them or inherited, here or in a location inside it), grouped by the system each
        belongs to (its top position), with what's fitted to each; the items placed there
        (not fitted: spares, ones away for repair); counts; and the location's own tasks
        and work orders (rounds and area inspections: the positions' are on them)."""
        loc = self._get(id, "Location")
        inside = self._location_ids_in(id)
        kids = sorted((c for c in self.s.inn(self.org, id, "PART_OF") if c["label"] == "Location"),
                      key=lambda c: c["name"].lower())
        under = {lid: c["id"] for c in kids for lid in self._location_ids_in(c["id"])}
        # The locations the built units kept here carry (a quadcopter's arms) are here too.
        for unit_at, carried in self._carried_into(inside):
            inside += carried
            if unit_at in under:
                under.update({lid: under[unit_at] for lid in carried})
        found = self._positions_at(inside)
        loose = self._loose_items(inside)
        open_wos = {p["id"]: sum(1 for w in self.s.inn(self.org, p["id"], "ON")
                                 if w["label"] == "WorkOrder" and w["status"] in OPEN_STATUSES)
                    if work_management_on() else 0 for p, _, _ in found}
        systems: dict[str, dict] = {}
        for position, at, source in found:
            top = self._system_of(position["id"])
            group = systems.setdefault(top["id"], {"system": {"id": top["id"], "name": top["name"], "kind": top["label"]},
                                                   "count": 0, "positions": []})
            group["count"] += 1
            group["positions"].append((position, at, source))
        listed = 0
        for group in systems.values():
            rows = []
            for position, at, source in group["positions"]:
                if listed >= MAX_LOCATION_POSITIONS:
                    break
                listed += 1
                fitted = self.current_fitment(position["id"])
                item = fitted and self.s.inn(self.org, fitted["id"], "IN")
                path = [a["name"] for a in self._position_path(position["id"])] + [position["name"]]
                rows.append({
                    "id": position["id"], "name": position["name"], "tag": position.get("tag", ""),
                    "position_class": position.get("position_class", ""), "path": " › ".join(path),
                    "location": {"id": at["id"], "name": at["name"]}, "direct": source["id"] == position["id"],
                    "inherited_from": None if source["id"] == position["id"] else
                    {"id": source["id"], "name": source["name"], "kind": source["label"]},
                    "item": self._item_brief(item[0] if item else None),
                    "open_work_orders": open_wos[position["id"]],
                })
            group["positions"] = sorted(rows, key=lambda r: r["path"].lower())
        count = lambda rows, lid: sum(1 for r in rows if under.get(r[1]["id"]) == lid)  # noqa: E731
        owner = self._location_realm(loc)
        owner_node = owner and self.s.node(self.org, owner[1])
        return {
            "id": id, "name": loc["name"], "description": loc.get("description", ""),
            "coordinates": loc.get("coordinates"), "retired": bool(loc.get("retired")),
            "path": self._location_path(id),
            # A product's design location (its physical layout), or one a built unit carries.
            "design_of": {"id": owner[1], "name": (owner_node or {}).get("name", "")}
            if owner and owner[0] == "design" else None,
            "carried_by": {"id": owner[1], "name": (owner_node or {}).get("name", ""),
                           "design_location_id": loc.get("design_location_id")}
            if owner and owner[0] == "unit" else None,
            # Its location class: the design location a built unit's copy came from.
            "location_class": self._location_class(loc) if owner and owner[0] == "unit" else None,
            # A design location across every built unit: the copies they carry.
            "carried_as": self.carried_as(id) if owner and owner[0] == "design" else None,
            "children": [{"id": c["id"], "name": c["name"], "positions": count(found, c["id"]),
                          "items": count(loose, c["id"])} for c in kids],
            "counts": {
                "positions_here": sum(1 for _, at, _ in found if at["id"] == id), "positions": len(found),
                "fitted_items": sum(1 for p, _, _ in found if self.current_fitment(p["id"])),
                "items_here": sum(1 for _, at, _ in loose if at["id"] == id), "items": len(loose),
                "open_work_orders": sum(open_wos.values()),
            },
            "systems": sorted((g for g in systems.values() if g["positions"]), key=lambda g: g["system"]["name"].lower()),
            "positions_truncated": listed < len(found),
            "items": sorted(({**self._item_brief(item), "since": placement["from"],
                              "location": {"id": at["id"], "name": at["name"]}} for item, at, placement in loose),
                            key=lambda i: i["name"].lower()),
            "photos": self.photos_of(id),
            # The location's own tasks (rounds, area inspections) and their work orders.
            "tasks": self._task_views_on(id),
            "work_orders": self._work_orders_on(id),
            # What it's exposed to: its own conditions and the locations' around it.
            **self._conditions_view(loc),
        }

    def _carried_into(self, location_ids) -> list[tuple[str, list[str]]]:
        """The locations built units carry, for the units whose top position is at any
        of these locations: (where the unit is, the ids of the locations it carries)."""
        wanted = set(location_ids)
        out = []
        for loc in self.s.nodes(self.org, "Location"):
            if loc.get("carried_by") and not loc.get("retired") and self._parent(loc["id"]) is None:
                unit_at = self.s.node(self.org, loc["carried_by"]) and self._located(loc["carried_by"])[0]
                if unit_at and unit_at["id"] in wanted:
                    out.append((unit_at["id"], self._location_ids_in(loc["id"])))
        return out

    def _loose_items(self, location_ids) -> list[tuple[dict, dict, dict]]:
        """Items placed at any of these locations and still there (not fitted since):
        (item, location, placement)."""
        out = []
        for lid in location_ids:
            loc = self.s.node(self.org, lid)
            for placement in self.s.inn(self.org, lid, "AT"):
                if placement["label"] != "Placement" or placement.get("to") is not None:
                    continue
                item = self.s.inn(self.org, placement["id"], "IN")
                now = item and self._placement_now(item[0]["id"])
                if now and now[0]["id"] == placement["id"]:
                    out.append((item[0], loc, placement))
        return out

    def _system_of(self, position_id: str) -> dict:
        """The top of a position's functional tree: the system it belongs to. An item
        position belongs to its item's position's system (the item, if it isn't fitted)."""
        memo = self._memo.setdefault("systems", {})
        chain, node, seen = [], self.s.node(self.org, position_id), set()
        top = node
        while node and node["id"] not in seen:
            if node["id"] in memo:
                top = memo[node["id"]]
                break
            seen.add(node["id"])
            chain.append(node["id"])
            top = node
            if node["label"] == "Item":
                fitment = self._current_fitment_of_item(node["id"])
                node = fitment and self.s.out(self.org, fitment["id"], "AT")[0]
            else:
                node = self._parent(node["id"])
        for nid in chain:
            memo[nid] = top
        return top

    def location_tree(self, of=None) -> list[dict]:
        """Every location as a tree, with the positions there (set or inherited) and the
        items placed there (not fitted): here, and with the locations inside it (all_).
        The places you look after; of: a product's id (its design locations) or a built
        unit's top position (the locations it carries) instead."""
        realm = self._realm_of(of) if of not in (None, "") else None
        locs = [loc for loc in self.s.nodes(self.org, "Location")
                if not loc.get("retired") and self._location_realm(loc) == realm]
        children: dict[str | None, list] = {}
        for loc in locs:
            parent = self._parent(loc["id"])
            children.setdefault(parent["id"] if parent else None, []).append(loc)
        ids = [loc["id"] for loc in locs]
        positions: dict[str, int] = {}
        for _, at, _ in self._positions_at(ids):
            positions[at["id"]] = positions.get(at["id"], 0) + 1
        items: dict[str, int] = {}
        for _, at, _ in self._loose_items(ids):
            items[at["id"]] = items.get(at["id"], 0) + 1

        def build(loc):
            kids = [build(c) for c in sorted(children.get(loc["id"], []), key=lambda c: c["name"].lower())]
            here_p, here_i = positions.get(loc["id"], 0), items.get(loc["id"], 0)
            return {"id": loc["id"], "name": loc["name"], "positions": here_p, "items": here_i,
                    "all_positions": here_p + sum(k["all_positions"] for k in kids),
                    "all_items": here_i + sum(k["all_items"] for k in kids), "children": kids}

        return [build(loc) for loc in sorted(children.get(None, []), key=lambda c: c["name"].lower())]

    def places(self, horizon_days: int = 30) -> dict:
        """The Assets list (_places), read in bulk: a fixed number of store queries, and
        kept until the graph changes (read_cache.py; the day, the time zone and work
        management are in the key; automated readings are checked on each use)."""
        from backend.maintenance.read_cache import cached

        def compute() -> dict:
            with self._read_in_bulk():
                return self._places(horizon_days)

        key = ("places", self.org, horizon_days, self.today(), str(self.tz), work_management_on())
        return cached(self.s, key, compute, series=True)

    def _places(self, horizon_days: int = 30) -> dict:
        """The assets: each top-level location (a place with nothing above it: a house,
        a site, a plant), with what it holds anywhere inside it: locations, positions
        (set or inherited), items (fitted to those positions, or placed there), open
        work orders (in its area, as work_orders' location_id) and tasks due within the
        horizon (due, overdue, next_due). not_placed: the same for the positions with
        no location, set or inherited, and the work on them; position_ids lists them.
        not_placed.roots: the top position of each of their trees (a pumping station
        with no location set yet), by name, with the same counts for it and what's
        inside it: an asset too, so a list of assets can show and find it."""
        until = (date.fromisoformat(self.today()) + timedelta(days=horizon_days)).isoformat()

        def blank() -> dict:
            return {"positions": 0, "items": 0, "open_work_orders": 0, "due": 0, "overdue": 0, "next_due": None}

        # Each bucket's open work orders and due tasks, for its late counts (late_counts).
        work: dict[int, tuple[dict, list, list]] = {}

        def note(b: dict, wo: dict | None = None, task: dict | None = None) -> None:
            entry = work.setdefault(id(b), (b, [], []))
            if wo is not None:
                entry[1].append(wo)
            if task is not None:
                entry[2].append(task)

        # A product's design locations and the ones a built unit carries aren't assets.
        roots = sorted((loc for loc in self.s.nodes(self.org, "Location")
                        if self._parent(loc["id"]) is None and not loc.get("retired")
                        and not self._location_realm(loc)),
                       key=lambda loc: loc["name"].lower())
        out = {r["id"]: {"id": r["id"], "name": r["name"], "description": r.get("description", ""),
                         "locations": len(self._location_ids_in(r["id"])) - 1, **blank()} for r in roots}
        not_placed = {**blank(), "position_ids": []}
        # Products' designs and the items built from them are listed under Products and
        # Items, not as assets: their positions, and the work and tasks on them, are left out.
        products = self._product_position_ids()

        def bucket(loc: dict | None) -> dict:
            if not loc:
                return not_placed
            path = self._location_path(loc["id"])
            return out.get(path[0]["id"] if path else loc["id"], not_placed)

        loose: dict[str, dict] = {}  # the positions with no location
        fitted: set = set()
        for p in self.s.nodes(self.org, "Position"):
            if p.get("retired") or p["id"] in products:
                continue
            loc = self._located(p["id"])[0]
            b = bucket(loc)
            b["positions"] += 1
            if loc is None:
                not_placed["position_ids"].append(p["id"])
                loose[p["id"]] = p
            if self.current_fitment(p["id"]):
                b["items"] += 1
                fitted.add(p["id"])

        # The top of each tree of positions with no location: an asset with no location yet.
        roots = {pid: {"id": pid, "name": p["name"], "tag": p.get("tag", ""),
                       "description": p.get("description", ""), **blank()}
                 for pid, p in loose.items() if self._parent(pid) is None}
        top_of: dict[str, str | None] = {}

        def root_of(position_id: str | None) -> dict | None:
            """The root a position with no location is under (None: it has a location, or
            it's inside an item that isn't fitted anywhere)."""
            chain, node, found = [], position_id, None
            while node and node not in chain:
                if node in top_of:
                    found = top_of[node]
                    break
                chain.append(node)
                up = self._parent(node)
                if up is None:
                    found = node
                    break
                # Inside an item: where the item is fitted, if it is.
                node = self._work_position(up) if up["label"] == "Item" else up["id"]
            for c in chain:
                top_of[c] = found
            return roots.get(found) if found else None

        def buckets(subject: dict) -> list[dict]:
            """The asset a subject's work counts toward; with no location, the positions
            with none and (when it's under one) their root."""
            b = bucket(self._wo_area(subject))
            root = root_of(self._work_position(subject)) if b is not_placed else None
            return [b, root] if root else [b]

        for pid in loose:
            root = root_of(pid)
            if root:
                root["positions"] += 1
                root["items"] += pid in fitted
        for item in self.s.nodes(self.org, "Item"):
            placed = self._placement_now(item["id"])
            if placed:
                bucket(placed[1])["items"] += 1
        for w in self.s.nodes(self.org, "WorkOrder"):
            subject = w["status"] in OPEN_STATUSES and self.s.out(self.org, w["id"], "ON")
            if subject and subject[0]["id"] not in products:
                late = {"overdue": self._wo_overdue(w)}
                for b in buckets(subject[0]):
                    b["open_work_orders"] += 1
                    note(b, wo=late)
        for task in self.s.nodes(self.org, "Task"):
            subject = not task.get("retired") and _subject(self.s, self.org, task)
            if not subject or subject.get("retired") or subject["id"] in products:
                continue
            view = self._task_view(task)
            if view["next_due"] and view["next_due"] <= until:
                for b in buckets(subject):
                    b["due"] += 1
                    b["overdue"] += 1 if view["overdue"] else 0
                    b["next_due"] = min(filter(None, (b["next_due"], view["next_due"])))
                    note(b, task=view)
        # late: the same count of late work as Home and Orders (late_counts); overdue, kept
        # for older readers, counts every overdue task, with a work order open or not.
        for b in [*out.values(), not_placed, *roots.values()]:
            _, wos, tasks = work.get(id(b), (b, [], []))
            b["late"] = self.late_counts(wos, tasks)
        not_placed["roots"] = sorted(roots.values(), key=lambda r: (r["name"].lower(), r["id"]))
        return {"places": list(out.values()), "not_placed": not_placed, "horizon_days": horizon_days}

    def position_classes(self) -> list[dict]:
        """Each class of position ('Centrifugal pump'), with how many positions and
        how much life data it pools."""
        classes: dict[str, dict] = {}
        designs = self._design_classes()
        for p in self.s.nodes(self.org, "Position"):
            # A design's own positions are classes, not members: positions built from them are.
            name = "" if p["id"] in designs else self._class_key(p)
            if not name or p.get("retired"):
                continue
            if name not in classes:
                classes[name] = self._class_entry(name)
            entry = classes[name]
            entry["positions"] += 1
            for f in self._fitments_at(p["id"]):
                entry["fitments"] += 1
                entry["failures"] += f.get("end_reason") == "failure"
        return sorted(classes.values(), key=lambda c: c["position_class"].lower())

    # ---- closing the loop: costs, proposals -------------------------------------------

    def set_class_costs(self, position_class: str, planned_cost=None, failure_cost=None,
                        availability_target=None, downtime_hours=..., downtime_rate=...) -> dict:
        """What a planned replacement and a failure cost for this class of position,
        and the availability a hidden (protective) function must reach: what the
        proposed intervals are optimised against. downtime_hours (a failure's time out
        of use) and downtime_rate (an hour out of use): failure_costs.py; left out, kept."""
        name = self._class_name(position_class)
        if downtime_hours is not ... or downtime_rate is not ...:
            self.set_class_downtime(name, downtime_hours, downtime_rate)
            if (planned_cost, failure_cost, availability_target) == (None, None, None):
                return self.position_class(name)
        node = self.s.node(self.org, class_id(self.org, name)) or {}
        out = {}
        for key, value in (("planned_cost", planned_cost), ("failure_cost", failure_cost),
                           ("availability_target", availability_target)):
            if value is None or value == "":
                out[key] = node.get(key)
                continue
            out[key] = _number(value, key.replace("_", " "), -MAX_AMOUNT, MAX_AMOUNT)
        if out["planned_cost"] is not None and out["failure_cost"] is not None:
            if out["planned_cost"] < 0 or out["failure_cost"] <= out["planned_cost"]:
                raise Invalid("A failure must cost more than a planned replacement (and neither below 0).")
        if out["availability_target"] is not None and not (0 < out["availability_target"] < 1):
            raise Invalid("The availability target is between 0 and 1, e.g. 0.99.")
        self._emit("class.costs_set", {"id": class_id(self.org, name), "name": name, **out})
        return self.position_class(name)

    def _class_name(self, position_class) -> str:
        """A class some position has, as its key (``_resolve_class``: a free-text class,
        case and spacing aside, or a design class by its key, design position id or
        label), or NotFound."""
        name = _text(position_class, "class", required=True)
        key = self._resolve_class(name)
        if key is None:
            raise NotFound(name)
        return key

    def set_class_replacement_cost(self, position_class: str, replacement_cost) -> dict:
        """What an item doing this class's job costs to replace ({amount, currency,
        source, as_of}): the default for items with no replacement cost of their own.
        None clears it."""
        name = self._class_name(position_class)
        cost = _cost_value(replacement_cost, today=self.today())
        self._emit("class.updated", {"id": class_id(self.org, name), "name": name,
                                     "changes": {"replacement_cost": cost}})
        return self.position_class(name)

    def _class_entry(self, name: str) -> dict:
        """A class's view with nothing counted yet: its names, costs, model, replacement cost, documents."""
        node = self.s.node(self.org, class_id(self.org, name)) or {}
        return {**self._class_view(name), "positions": 0, "fitments": 0, "failures": 0,
                "costs": {k: node.get(k) for k in ("planned_cost", "failure_cost", "availability_target",
                                                   "downtime_hours", "downtime_rate")},
                "model": node.get("model"), "replacement_cost": node.get("replacement_cost"),
                "documents": self.documents_of(class_id(self.org, name))}

    def position_class(self, position_class: str) -> dict:
        key = self._resolve_class(position_class)
        found = key is not None and next((c for c in self.position_classes() if c["class_key"] == key), None)
        if not found and key and key.startswith("design:"):
            # A design position before any item is built from it: a class with no members yet, whose
            # costs can be set on the product's design (they reach the positions built from it).
            found = self._class_entry(key)
        if not found:
            raise NotFound(position_class)
        return {**found, "proposals": [p for p in self.proposals("pending")
                                       if " ".join((p.get("class_name") or "").lower().split())
                                       == " ".join(key.lower().split())],
                # What its lives can be counted in: days, or a unit of use its positions' counters count.
                "life_units": self.life_units(key)}

    def proposals(self, status: str | None = "pending") -> list[dict]:
        """Proposed changes to tasks. Each names its task and the position it's on, with that
        position's ``path`` (the way down to it, top first: "Pump station › HLP-01 › Mechanical
        seal"), so proposals on like positions are told apart."""
        from backend.maintenance.loop import plain_reason

        out = []
        for pr in self.s.nodes(self.org, "Proposal"):
            if status and pr.get("status") != status:
                continue
            task = self.s.out(self.org, pr["id"], "ABOUT")
            position = task and self.s.out(self.org, task[0]["id"], "ON")
            where = None
            if position:
                where = {"id": position[0]["id"], "name": position[0]["name"]}
                if position[0].get("label") == "Position":
                    where["path"] = " › ".join([x["name"] for x in self._position_path(position[0]["id"])]
                                               + [position[0]["name"]])
            out.append({k: pr.get(k) for k in ("id", "kind", "current", "proposed", "status",
                                                "made_on", "decided_on", "class_name")} | {
                "reason": plain_reason(pr.get("reason")),
                "task": {"id": task[0]["id"], "name": task[0]["name"]} if task else None,
                "position": where,
            })
        return sorted(out, key=lambda p: p["made_on"] or "", reverse=True)

    def decide_proposal(self, proposal_id: str, accept: bool, note="") -> dict:
        pr = self._get(proposal_id, "Proposal")
        if pr.get("status") != "pending":
            raise Invalid("That proposal has already been decided or superseded.")
        task = self.s.out(self.org, proposal_id, "ABOUT")[0]
        if accept:
            if pr["kind"] == "interval":
                self.update_task(task["id"], interval=pr["proposed"]["interval"], unit=pr["proposed"]["unit"])
            elif pr["kind"] == "retire":
                self.retire_task(task["id"], "accepted proposal: " + (pr.get("reason") or "")[:200])
        self._emit("proposal.decided", {"id": proposal_id, "decision": "accepted" if accept else "rejected",
                                        "on": self.today(), "note": _text(note, "note")})
        return next(p for p in self.proposals(None) if p["id"] == proposal_id)

    def explain_task(self, task_id: str) -> dict:
        """Why a task is what it is now: where it came from, every change to it and the
        proposals behind them, newest first."""
        task = self._get(task_id, "Task")
        mine = []
        for e in _flat_events(self.s.events(self.org, 5000)):
            pl = e["payload"]
            if pl.get("id") == task_id or pl.get("task_id") == task_id:
                mine.append({"on": e["at"][:10], "type": e["type"], "by": e.get("actor"),
                             "detail": {k: v for k, v in pl.items() if k not in ("id", "task_id", "position_id")}})
        decided = [p for p in self.proposals(None) if p["task"] and p["task"]["id"] == task_id]
        return {"task": self._task_view(task), "history": mine, "proposals": decided}

    def class_life_data(self, position_class: str, unit: str | None = None) -> dict:
        """Every fitment at every position of a class, pooled: the data for one life
        model of that kind of position. Lives in days on the calendar (``unit`` None or
        days, as always); in a unit of use (hours, km, cycles) they're what each
        position's counter in that unit went up by while the item was fitted
        (:meth:`life_data_in_use`), with the lives the readings can't bound listed in
        ``excluded`` (not counted) and the counters used in ``counters``."""
        key = self._resolve_class(position_class)
        use = self._life_unit(unit)
        rows, excluded, counters = [], [], {}
        for p in (self._class_members(key) if key else []):
            here = {"position": p["name"], "position_id": p["id"]}
            if use is None:
                rows += [{**r, **here} for r in self.life_data(p["id"])]
                continue
            got = self.life_data_in_use(p["id"], use)
            rows += [{**r, **here} for r in got["rows"]]
            excluded += [{**r, **here} for r in got["excluded"]]
            if got["counter"]:
                counters[got["counter"]["id"]] = got["counter"]
        if not rows and not excluded and not (key and self._class_members(key, retired=True)):
            raise NotFound(position_class)
        out = {**self._class_view(key), "rows": sorted(rows, key=lambda r: r["from"]),
               "failures": sum(1 for r in rows if r["c"] != 1), "suspensions": sum(1 for r in rows if r["c"] == 1),
               "uncertain": sum(1 for r in rows if "xl" in r)}
        if use is None:
            return out
        failed_out = sum(1 for r in excluded if r["status"] == "failed")
        note = (f"Lives in {use}: what each position's {use} counter (its own, or the one above it) went up "
                "by while the item was fitted. Between readings the counter is known only to lie between "
                "them, so a failure's life is a range (interval censored) unless readings on the days pin it.")
        if excluded:
            note += (f" {len(excluded)} fitment{'s' if len(excluded) != 1 else ''} left out "
                     f"({failed_out} of them failures): the readings can't bound "
                     f"{'their lives' if len(excluded) != 1 else 'its life'}; see excluded for why.")
        return out | {"unit": use, "excluded": sorted(excluded, key=lambda r: r["from"]),
                      "counters": sorted(counters.values(), key=lambda c: c["name"].lower()), "note": note}

    @staticmethod
    def _life_unit(unit) -> str | None:
        """None for lives on the calendar (counted in days), else the unit of use."""
        if unit is None or str(unit).strip() == "":
            return None
        u = _norm_unit(unit)
        if u == "days":
            return None
        if u in CALENDAR_UNITS:
            raise Invalid("Lives on the calendar are counted in days: give unit days, or a counter's unit "
                          "(hours, km, cycles) for lives by use.")
        if len(u) > 40:
            raise Invalid("A unit of use is a short name, like hours, km or cycles.")
        return u

    # ---- interfaces and redundancy ----------------------------------------------------

    INTERFACE_KINDS = ("flow", "electrical", "mechanical", "signal", "data", "other")

    def connect(self, from_id: str, to_id: str, kind="flow", medium="", name="", rating="",
                realised_by=None) -> dict:
        """A connection from one position to another: what flows or passes from A to B
        (water, 240 V, a 4-20 mA signal, torque through a coupling)."""
        a, b = self._get(from_id, "Position"), self._get(to_id, "Position")
        if from_id == to_id:
            raise Invalid("A position can't connect to itself.")
        if kind not in self.INTERFACE_KINDS:
            raise Invalid(f"The kind is one of {', '.join(self.INTERFACE_KINDS)}.")
        if realised_by:
            self._get(realised_by, "Position")
        for existing in self._interfaces(from_id, "FROM"):
            if existing["to"]["id"] == to_id and existing["kind"] == kind:
                raise Invalid(f"{a['name']} already connects to {b['name']} ({kind}).")
        iid = new_id()
        self._emit("interface.added", {"id": iid, "from_id": from_id, "to_id": to_id, "kind": kind,
                                       "medium": _text(medium, "medium"), "name": _text(name, "name"),
                                       "rating": _text(rating, "rating"), "realised_by": realised_by or None,
                                       "on": self.today()})
        return self._interface_view(self._get(iid, "Interface"))

    def disconnect(self, interface_id: str) -> None:
        if self._get(interface_id, "Interface").get("retired"):
            raise Invalid("That connection was already removed.")
        self._emit("interface.removed", {"id": interface_id, "on": self.today()})

    def update_interface(self, interface_id: str, kind=None, medium=None, name=None, rating=None,
                         realised_by=...) -> dict:
        """Change a connection's kind, medium, name or rating ('' clears text), or the
        position that realises it (realised_by; None takes it off). Its ends don't
        change: disconnect and connect again for that."""
        i = self._get(interface_id, "Interface")
        if i.get("retired"):
            raise Invalid("That connection was removed: reconnect it first.")
        changes = {}
        if kind is not None:
            if kind not in self.INTERFACE_KINDS:
                raise Invalid(f"The kind is one of {', '.join(self.INTERFACE_KINDS)}.")
            if kind != i.get("kind"):
                view = self._interface_view(i)
                if any(x["to"]["id"] == view["to"]["id"] and x["kind"] == kind and x["id"] != interface_id
                       for x in self._interfaces(view["from"]["id"], "FROM")):
                    raise Invalid(f"{view['from']['name']} already connects to {view['to']['name']} ({kind}).")
                changes["kind"] = kind
        for key, value in (("medium", medium), ("name", name), ("rating", rating)):
            if value is not None:
                changes[key] = _text(value, key)
        if realised_by is not ...:
            via = self.s.out(self.org, interface_id, "REALISED_BY")
            target = self._get(str(realised_by), "Position")["id"] if realised_by else None
            if target and self.s.node(self.org, target).get("retired"):
                raise Invalid("That position has been retired.")
            if target != (via[0]["id"] if via else None):
                changes["realised_by"] = target
        changes = {k: v for k, v in changes.items() if k == "realised_by" or v != i.get(k, "")}
        if changes:
            self._emit("interface.updated", {"id": interface_id, "changes": changes, "on": self.today()})
        return self._interface_view(self._get(interface_id, "Interface"))

    def reconnect(self, interface_id: str) -> dict:
        """Put a removed connection back, as it was. Both positions must be in use,
        with no live connection of that kind between them now."""
        i = self._get(interface_id, "Interface")
        self._not_retired(i)
        src = self.s.out(self.org, interface_id, "FROM")[0]
        dst = self.s.out(self.org, interface_id, "TO")[0]
        for end in (src, dst):
            if end.get("retired"):
                raise Invalid(f"{end['name']} has been retired: restore the position first.")
        if any(x["to"]["id"] == dst["id"] and x["kind"] == i.get("kind") for x in self._interfaces(src["id"], "FROM")):
            raise Invalid(f"{src['name']} already connects to {dst['name']} ({i.get('kind')}): nothing to restore.")
        self._emit("interface.restored", {"id": interface_id, "on": self.today()})
        return self._interface_view(self._get(interface_id, "Interface"))

    def _interface_view(self, i: dict) -> dict:
        src = self.s.out(self.org, i["id"], "FROM")[0]
        dst = self.s.out(self.org, i["id"], "TO")[0]
        via = self.s.out(self.org, i["id"], "REALISED_BY")
        return {"id": i["id"], "kind": i.get("kind"), "medium": i.get("medium", ""), "name": i.get("name", ""),
                "rating": i.get("rating", ""), "from": {"id": src["id"], "name": src["name"]},
                "to": {"id": dst["id"], "name": dst["name"]},
                "realised_by": via and {"id": via[0]["id"], "name": via[0]["name"]},
                # A connection's own conditions (it inherits none).
                "conditions": self._conditions_view(i)["conditions"]}

    def _interfaces(self, position_id: str, end: str) -> list[dict]:
        """Live interfaces with ``position_id`` at their FROM end (outgoing) or TO end (incoming)."""
        return [self._interface_view(i) for i in self.s.inn(self.org, position_id, end)
                if i["label"] == "Interface" and not i.get("retired")]

    def connections(self, position_id: str) -> dict:
        self._get(position_id, "Position")
        return {"downstream": self._interfaces(position_id, "FROM"), "upstream": self._interfaces(position_id, "TO")}

    def create_group(self, name, member_ids, k=1, mode="active", standby="cold", start_probability=None,
                     dormancy=None) -> dict:
        """A redundancy group: positions doing the same job where k of them are enough
        (two pumps, either will do: k = 1). An active group with k = n says they look alike but
        every one is needed (the answer "No, both needed", kept so nobody is asked again): an RBD
        built from the tree wires those members as it would with no set (rbd_derive). mode 'standby': the others wait to take over
        (standby cold, warm or hot); start_probability: the chance a waiting one starts when
        switched in; dormancy: how fast a warm one ages while it waits (a share of the running
        rate, 0 to 1). A position is in one group at most."""
        members = [self._get(pid, "Position") for pid in dict.fromkeys(_list(member_ids, "positions"))]
        if len(members) < 2:
            raise Invalid("A redundancy group needs at least two positions.")
        try:
            k = int(k)
        except (TypeError, ValueError):
            raise Invalid("k (how many are needed) is a whole number.")
        if mode not in ("active", "standby") or standby not in ("cold", "warm", "hot"):
            raise Invalid("mode is active or standby; standby is cold, warm or hot.")
        _check_k(k, len(members), mode)
        for m in members:
            self._not_in_another_group(m)
        switching = self._standby_settings(start_probability, dormancy)
        gid = new_id()
        self._emit("group.created", {"id": gid, "name": _text(name, "group's name") or
                                     " / ".join(m["name"] for m in members), "k": k, "mode": mode,
                                     "standby": standby, "on": self.today()})
        for m in members:
            self._emit("group.member_added", {"group_id": gid, "position_id": m["id"]})
        if switching:
            self._emit("group.standby_set", {"group_id": gid, **switching})
        self._flow_group_created(gid)  # a design's set: each item built from it gets its copy
        return self.group(gid)

    def _not_in_another_group(self, position: dict, group_id: str | None = None) -> None:
        """A position stands in one redundancy group at most: two would wire it twice."""
        for g in self.s.out(self.org, position["id"], "IN_GROUP"):
            if g["label"] == "RedundancyGroup" and not g.get("retired") and g["id"] != group_id:
                raise Invalid(f"{position['name']} is already in the redundancy set {g['name']}: take it out of "
                              "that one first.")

    @staticmethod
    def _standby_settings(start_probability=None, dormancy=None, current: dict | None = None) -> dict:
        """The group.standby_set payload for the values given ('' clears one; None leaves it as it
        is), or {} when nothing changes."""
        current = current or {}
        out = {"start_probability": current.get("start_probability"), "dormancy": current.get("dormancy")}
        for key, value, what in (("start_probability", start_probability,
                                  "The chance a standby one starts when switched in"),
                                 ("dormancy", dormancy, "How fast a warm standby one ages while it waits")):
            if value is None:
                continue
            if value == "":
                out[key] = None
                continue
            try:
                x = float(value)
            except (TypeError, ValueError):
                raise Invalid(f"{what} is a number from 0 to 1 (0.98 for 98%).") from None
            low_ok = x > 0 if key == "start_probability" else x >= 0
            if not (low_ok and x <= 1) or x != x:
                span = "above 0 and at most" if key == "start_probability" else "from 0 to"
                raise Invalid(f"{what} is a number {span} 1 (0.98 for 98%).")
            out[key] = x
        changed = {k: v for k, v in out.items() if v != current.get(k)}
        return out if changed else {}

    def update_group(self, group_id: str, name=None, k=None, mode=None, standby=None, add=(), remove=(),
                     start_probability=None, dormancy=None) -> dict:
        g = self._get(group_id, "RedundancyGroup")
        if g.get("retired"):
            raise Invalid("That group was retired: restore it first.")
        add, remove = _list(add, "positions to add"), _list(remove, "positions to remove")
        try:
            new_k = int(k) if k is not None else g["k"]
        except (TypeError, ValueError):
            raise Invalid("k (how many are needed) is a whole number.")
        members = {m["id"] for m in self._members(group_id)}
        before = set(members)
        after = (members | set(add or [])) - set(remove or [])
        if len(after) < 2:
            raise Invalid("A redundancy group needs at least two positions: retire it instead.")
        _check_k(new_k, len(after), mode or g.get("mode") or "active")
        for pid in add or []:
            if pid not in members:
                self._not_in_another_group(self._get(pid, "Position"), group_id)
        switching = self._standby_settings(start_probability, dormancy, g)
        for pid in add or []:
            if pid not in members:
                self._emit("group.member_added", {"group_id": group_id, "position_id": pid})
                members.add(pid)
        for pid in remove or []:
            if pid in members:
                self._emit("group.member_removed", {"group_id": group_id, "position_id": pid})
                members.discard(pid)
        changes = {}
        if name is not None:
            changes["name"] = _text(name, "group's name", required=True)
        if mode is not None:
            if mode not in ("active", "standby"):
                raise Invalid("mode is active or standby.")
            changes["mode"] = mode
        if standby is not None:
            if standby not in ("cold", "warm", "hot"):
                raise Invalid("standby is cold, warm or hot.")
            changes["standby"] = standby
        if k is not None:
            changes["k"] = new_k
        added = [pid for pid in add or [] if pid not in before]
        removed = [pid for pid in remove or [] if pid in before]
        if changes or switching or added or removed:
            self._own_group_edit(g)  # an item's copy edited on the item stops following its design
        if changes:
            self._emit("group.updated", {"id": group_id, "changes": changes})
        if switching:
            self._emit("group.standby_set", {"group_id": group_id, **switching})
        self._flow_group_updated(group_id, changes, added, removed, switching)
        return self.group(group_id)

    def set_duty(self, group_id: str, position_id: str) -> dict:
        """Which member of a standby group is running now (the others wait)."""
        self._get(group_id, "RedundancyGroup")
        if position_id not in {m["id"] for m in self._members(group_id)}:
            raise Invalid("That position isn't in the group.")
        self._emit("duty.changed", {"group_id": group_id, "position_id": position_id,
                                    "on": self.today()})
        return self.group(group_id)

    def retire_group(self, group_id: str, reason="") -> None:
        g = self._get(group_id, "RedundancyGroup")
        if g.get("retired"):
            raise Invalid("That group was already retired.")
        self._own_group_edit(g)
        self._emit("group.retired", {"id": group_id, "on": self.today(), "reason": _text(reason, "reason")})
        self._flow_group_retired(group_id, True, _text(reason, "reason"))

    def restore_group(self, group_id: str) -> dict:
        """Bring a retired redundancy group back, with the members it had."""
        g = self._get(group_id, "RedundancyGroup")
        self._not_retired(g)
        gone = [m["name"] for m in self._members(group_id) if m.get("retired")]
        if gone:
            raise Invalid(f"{', '.join(gone[:3])} (in the group) {'is' if len(gone) == 1 else 'are'} retired: "
                          "restore them first, or take them out of the group after restoring it.")
        self._own_group_edit(g)
        self._emit("group.restored", {"id": group_id, "on": self.today()})
        self._flow_group_retired(group_id, False)
        return self.group(group_id)

    def _members(self, group_id: str) -> list[dict]:
        return [m for m in self.s.inn(self.org, group_id, "IN_GROUP") if m["label"] == "Position"]

    def group(self, group_id: str) -> dict:
        g = self._get(group_id, "RedundancyGroup")
        members = sorted(self._members(group_id), key=lambda m: m["name"].lower())
        return {"id": group_id, "name": g["name"], "k": g["k"], "n": len(members), "mode": g["mode"],
                "standby": g["standby"], "duty": g.get("duty"), "retired": bool(g.get("retired")),
                "start_probability": g.get("start_probability"), "dormancy": g.get("dormancy"),
                "members": [{"id": m["id"], "name": m["name"]} for m in members],
                **self._group_design_view(g)}

    def redundancy_inside(self, position_id: str) -> dict:
        """The Explorer's redundancy sets on a position (Nov 2026): the positions one level inside
        it, and the live redundancy groups among them (each with its members inside; a member
        elsewhere is listed under ``outside``). Building an RBD from the position wires each set
        as k of n, or as a standby block (rbd_derive)."""
        p = self._get(position_id, "Position")
        kids = sorted([c for c in self.s.inn(self.org, position_id, "PART_OF")
                       if c["label"] == "Position" and not c.get("retired")], key=lambda c: c["name"].lower())
        ids = {c["id"] for c in kids}
        sets, seen = [], set()
        for c in kids:
            for g in self.groups_of(c["id"]):
                if g["id"] in seen:
                    continue
                seen.add(g["id"])
                inside = [m for m in g["members"] if m["id"] in ids]
                sets.append({**g, "members": inside, "outside": [m for m in g["members"] if m["id"] not in ids]})
        in_set = {m["id"]: s_["id"] for s_ in sets for m in s_["members"]}
        return {"position": {"id": p["id"], "name": p["name"]},
                "children": [{"id": c["id"], "name": c["name"], "set_id": in_set.get(c["id"])} for c in kids],
                "sets": sets}

    def groups_of(self, position_id: str) -> list[dict]:
        return [self.group(g["id"]) for g in self.s.out(self.org, position_id, "IN_GROUP")
                if g["label"] == "RedundancyGroup" and not g.get("retired")]

    def impact(self, position_id: str) -> dict:
        """What depends on a position: everything downstream of it through its
        connections (nearest first: graph_query.downstream), and whether redundancy
        covers it (k of n still available)."""
        from backend.maintenance import graph_query

        start = self._get(position_id, "Position")
        downstream = graph_query.downstream(self, position_id)
        covered = []
        for g in self.groups_of(position_id):
            others = [m["name"] for m in g["members"] if m["id"] != position_id]
            if g["n"] - 1 >= g["k"]:
                covered.append(f"{g['name']}: {g['k']} of {g['n']} needed, so {', '.join(others)} can carry it")
        path = self._position_path(position_id)
        return {"position": {"id": position_id, "name": start["name"]}, "part_of": path,
                "downstream": downstream, "redundancy": covered,
                "summary": (f"If {start['name']} fails, " + (
                    "redundancy covers it: " + "; ".join(covered) if covered else
                    f"{len(downstream)} position{'s' if len(downstream) != 1 else ''} downstream lose their supply"
                    if downstream else "nothing downstream is connected to it") + ".")}

    # ---- documents: links to manuals, datasheets, invoices -----------------------------

    def _document_target(self, target_id=None, position_class=None) -> tuple[dict, str]:
        """What a document is for, as the event names it, and its node's id."""
        if bool(target_id) == bool(position_class):
            raise Invalid("Say what the document is for: an item, position or function (target_id), or a "
                          "class of position (position_class).")
        if position_class:
            name = self._class_name(position_class)
            return {"class_name": name}, class_id(self.org, name)
        node = self.s.node(self.org, str(target_id))
        if node is None or node["label"] not in ("Item", "Position", "Function"):
            raise NotFound(target_id)
        if node["label"] == "Function":  # the working behind its performance standard, as a PDF
            self._live_function(node["id"])
            if len(self.documents_of(node["id"])) >= MAX_BASIS_DOCUMENTS:
                raise LimitReached(f"At most {MAX_BASIS_DOCUMENTS} documents on one function. Remove one first.")
        return {"target_id": node["id"]}, node["id"]

    def add_document(self, url, title="", kind="other", target_id=None, position_class=None) -> dict:
        """A link to a document (a manual, datasheet, invoice, drawing, certificate) on an
        item, a position, or a class of position. Only http(s) links."""
        from urllib.parse import urlsplit

        ref, node_id = self._document_target(target_id, position_class)
        url = _url(url)
        if kind not in DOCUMENT_KINDS:
            raise Invalid(f"The kind is one of {', '.join(DOCUMENT_KINDS)}.")
        parts = urlsplit(url)
        title = _text(title, "title") or (parts.path.rstrip("/").rsplit("/", 1)[-1] or parts.hostname)[:SHORT_TEXT]
        if len(self.documents_of(node_id)) >= MAX_DOCUMENTS_EACH:
            raise LimitReached(f"At most {MAX_DOCUMENTS_EACH} documents on one item, position or class.")
        if self.limited and sum(1 for d in self.s.nodes(self.org, "Document") if not d.get("removed")) >= MAX_DOCUMENTS:
            raise LimitReached(f"This maintenance workspace can hold at most {MAX_DOCUMENTS:,} documents.")
        did = new_id()
        self._emit("document.added", {"id": did, **ref, "title": title, "url": url, "kind": kind,
                                      "on": self.today()})
        return self.document(did)

    def check_stored_document(self, size: int, kind="other", target_id=None, position_class=None) -> tuple[dict, str]:
        """Before a PDF's bytes are stored: what it's for (as for a link), its
        kind, and room for it in the workspace (MAX_STORED_DOCUMENTS of them,
        STORED_DOCUMENT_BYTES in all). Returns what add_stored_document needs."""
        ref, node_id = self._document_target(target_id, position_class)
        if kind not in DOCUMENT_KINDS:
            raise Invalid(f"The kind is one of {', '.join(DOCUMENT_KINDS)}.")
        if len(self.documents_of(node_id)) >= MAX_DOCUMENTS_EACH:
            raise LimitReached(f"At most {MAX_DOCUMENTS_EACH} documents on one item, position or class.")
        if self.limited:
            kept = [d for d in self.s.nodes(self.org, "Document") if not d.get("removed")]
            if len(kept) >= MAX_DOCUMENTS:
                raise LimitReached(f"This maintenance workspace can hold at most {MAX_DOCUMENTS:,} documents.")
            stored = [d for d in kept if d.get("stored")]
            if len(stored) >= MAX_STORED_DOCUMENTS:
                raise LimitReached(f"This maintenance workspace can keep at most {MAX_STORED_DOCUMENTS:,} PDFs. "
                                   "Remove some you no longer need, or add a link (a web address) instead.")
            used = sum(d.get("size") or 0 for d in stored)
            if used + size > config.MAINTENANCE_DOCUMENT_BYTES:
                room = max(0, config.MAINTENANCE_DOCUMENT_BYTES - used) / 1048576
                raise LimitReached(
                    f"This maintenance workspace keeps at most {config.MAINTENANCE_DOCUMENT_BYTES / 1048576:.0f} MB "
                    f"of PDFs and has {room:.1f} MB left. Remove PDFs you no longer need, or add a link (a web "
                    "address) instead.")
        return ref, node_id

    def add_stored_document(self, document_id: str, file_name: str, size: int, sha256: str, title="",
                            kind="other", target_id=None, position_class=None) -> dict:
        """Record a PDF whose bytes are already stored (see documents.py) on an
        item, a position or a class of position."""
        ref, _ = self.check_stored_document(size, kind, target_id, position_class)
        name = file_name[:-4] if file_name.lower().endswith(".pdf") else file_name
        title = _text(title, "title") or name[:SHORT_TEXT]
        self._emit("document.uploaded", {"id": document_id, **ref, "title": title, "kind": kind,
                                         "file_name": file_name, "size": int(size), "sha256": sha256,
                                         "on": self.today()})
        return self.document(document_id)

    def remove_document(self, document_id: str) -> dict:
        if self._get(document_id, "Document").get("removed"):
            raise Invalid("That document was already removed.")
        self._emit("document.removed", {"id": document_id, "on": self.today()})
        return {"removed": document_id}

    def update_document(self, document_id: str, title=None, kind=None) -> dict:
        """Change a document's title or kind (what it is: manual, datasheet, ...)."""
        d = self._get(document_id, "Document")
        if d.get("removed"):
            raise Invalid("That document was removed.")
        changes = {}
        if title is not None:
            changes["title"] = _text(title, "title", required=True)
        if kind is not None:
            if kind not in DOCUMENT_KINDS:
                raise Invalid(f"The kind is one of {', '.join(DOCUMENT_KINDS)}.")
            changes["kind"] = kind
        changes = {k: v for k, v in changes.items() if v != d.get(k)}
        if changes:
            self._emit("document.updated", {"id": document_id, "changes": changes, "on": self.today()})
        return self.document(document_id)

    def restore_document(self, document_id: str) -> dict:
        """Put a removed document link back. A removed PDF's bytes are gone: add it again."""
        d = self._get(document_id, "Document")
        self._not_retired(d, "removed")
        if d.get("stored"):
            raise Invalid("That PDF was deleted when the document was removed: add it again (change upload_create, "
                          "then add_document with its upload_id).")
        of = self.s.out(self.org, document_id, "OF")
        if of and (of[0].get("removed") or of[0].get("retired")):
            raise Invalid("What the document was on is no longer in use: restore that first.")
        self._emit("document.restored", {"id": document_id, "on": self.today()})
        return self.document(document_id)

    _DOCUMENT_FIELDS = ("id", "title", "url", "kind", "added_on")
    _STORED_FIELDS = ("file_name", "size")

    def _document_view(self, d: dict, fields: tuple) -> dict:
        out = {k: d.get(k) for k in fields} | {"stored": bool(d.get("stored"))}
        if d.get("stored"):
            out |= {k: d.get(k) for k in self._STORED_FIELDS} | {"content_type": "application/pdf"}
        return out

    def document(self, document_id: str) -> dict:
        d = self._get(document_id, "Document")
        of = self.s.out(self.org, document_id, "OF")
        return self._document_view(d, (*self._DOCUMENT_FIELDS, "removed")) | {
            "of": of and {"id": of[0]["id"], "kind": of[0]["label"], "name": of[0].get("name") or of[0].get("text")},
        }

    def stored_document(self, document_id: str) -> dict:
        """A PDF kept in this workspace that hasn't been removed (NotFound otherwise)."""
        d = self.s.node(self.org, str(document_id or ""), "Document")
        if d is None or d.get("removed") or not d.get("stored"):
            raise NotFound(document_id)
        return d

    def documents_of(self, node_id: str) -> list[dict]:
        found = [d for d in self.s.inn(self.org, node_id, "OF") if d["label"] == "Document" and not d.get("removed")]
        found.sort(key=lambda d: (DOCUMENT_KINDS.index(d["kind"]), d["title"].lower(), d["id"]))
        return [self._document_view(d, self._DOCUMENT_FIELDS) for d in found]

    # ---- photos and coordinates ------------------------------------------------------

    def photo_target(self, node_id: str) -> dict:
        """A node photos can show: a position, location, item, work order or failure report."""
        node = self.s.node(self.org, node_id)
        if node is None or node["label"] not in self.PHOTO_KINDS:
            raise NotFound(node_id)
        if node["label"] == "WorkOrder":
            self._need_work_management()
        return node

    def add_photo(self, photo_id: str, target_id: str, cleaned: dict, caption="", via="app") -> dict:
        """Record a photo whose bytes are already stored (see photos.py)."""
        self.photo_target(target_id)
        self.check_photo_quota()
        self._emit("photo.added", {
            "id": photo_id, "target_id": target_id, "caption": _text(caption, "caption"),
            "taken_on": cleaned.get("taken_on"), "width": cleaned.get("width"),
            "height": cleaned.get("height"), "via": via, "on": self.today(),
        })
        return self.photo(photo_id)

    def check_photo_quota(self) -> None:
        """Refuse another photo when the workspace already holds MAX_PHOTOS."""
        if self.limited:
            kept = sum(1 for p in self.s.nodes(self.org, "Photo") if not p.get("removed"))
            if kept >= MAX_PHOTOS:
                raise LimitReached(f"This maintenance workspace can hold at most {MAX_PHOTOS:,} photos. "
                                   "Remove some first.")

    PHOTO_KINDS = ("Position", "Location", "Item", "WorkOrder", "FailureReport", "Capture")

    def photo_targets(self, photo_id: str) -> list[dict]:
        """Every place a photo shows: positions, then locations, items, work orders
        and failure reports, each by name (a report's: its title)."""
        found = [{"id": n["id"], "kind": n["label"], "name": n.get("name") or n.get("title")}
                 for n in self.s.out(self.org, photo_id, "OF") if n["label"] in self.PHOTO_KINDS
                 and (n["label"] != "WorkOrder" or work_management_on())]  # off: hidden
        found.sort(key=lambda t: (self.PHOTO_KINDS.index(t["kind"]), (t["name"] or "").lower(), t["id"]))
        return found

    def photo(self, photo_id: str) -> dict:
        p = self._get(photo_id, "Photo")
        on = self.photo_targets(photo_id)
        return {k: p.get(k) for k in ("id", "caption", "taken_on", "uploaded_on", "width", "height", "removed")} | {
            "of": on[0] if on else [], "on": on,
        }

    def photos_of(self, node_id: str) -> list[dict]:
        """A node's photos; also_on: the other places each one shows."""
        found = [p for p in self.s.inn(self.org, node_id, "OF") if p["label"] == "Photo" and not p.get("removed")]
        found.sort(key=lambda p: (p.get("taken_on") or p["uploaded_on"], p["id"]))
        return [{k: p.get(k) for k in ("id", "caption", "taken_on", "uploaded_on", "width", "height")}
                | {"also_on": [t for t in self.photo_targets(p["id"]) if t["id"] != node_id]}
                for p in found]

    def _live_photo(self, photo_id: str) -> dict:
        p = self._get(photo_id, "Photo")
        if p.get("removed"):
            raise Invalid("That photo was removed.")
        return p

    def link_photo(self, photo_id: str, target_id: str) -> dict:
        """Show a photo on one more position, location, item or work order. It
        stays where it already is; linking it again changes nothing."""
        self._live_photo(photo_id)
        self.photo_target(target_id)
        if self.s.edge(self.org, "OF", photo_id, target_id) is None:
            self._emit("photo.linked", {"id": photo_id, "target_id": target_id, "on": self.today()})
        return self.photo(photo_id)

    def unlink_photo(self, photo_id: str, target_id: str) -> dict:
        """Take a photo off one of the places it shows. Its last place can't
        be: remove the photo, or move it, instead."""
        self._live_photo(photo_id)
        on = self.photo_targets(photo_id)
        if target_id not in {t["id"] for t in on}:
            raise Invalid("That photo isn't on that.")
        if len(on) == 1:
            raise Invalid("That's the only place the photo shows. Move it somewhere else, or remove the photo.")
        self._emit("photo.unlinked", {"id": photo_id, "target_id": target_id, "on": self.today()})
        return self.photo(photo_id)

    def move_photo(self, photo_id: str, target_id: str, from_id: str | None = None) -> dict:
        """Move a photo to target_id: off from_id, or, without one, off every
        other place it shows. (A link to the new place, then unlinks.)"""
        self._live_photo(photo_id)
        self.photo_target(target_id)
        on = {t["id"] for t in self.photo_targets(photo_id)}
        if from_id is not None and from_id not in on:
            raise Invalid("That photo isn't on what it's being moved from.")
        if self.s.edge(self.org, "OF", photo_id, target_id) is None:
            self._emit("photo.linked", {"id": photo_id, "target_id": target_id, "on": self.today()})
        for old in sorted(on if from_id is None else {from_id}):
            if old != target_id:
                self._emit("photo.unlinked", {"id": photo_id, "target_id": old, "on": self.today()})
        return self.photo(photo_id)

    def remove_photo(self, photo_id: str) -> None:
        if self._get(photo_id, "Photo").get("removed"):
            raise Invalid("That photo was already removed.")
        self._emit("photo.removed", {"id": photo_id})

    def update_photo(self, photo_id: str, caption=None) -> dict:
        """Change a photo's caption ('' clears it)."""
        p = self._live_photo(photo_id)
        if caption is not None:
            text = _text(caption, "caption")
            if text != (p.get("caption") or ""):
                self._emit("photo.updated", {"id": photo_id, "changes": {"caption": text}, "on": self.today()})
        return self.photo(photo_id)

    def set_coordinates(self, node_id: str, lat, lon, source="manual") -> dict:
        """Where a position, item or location is, as latitude and longitude. For a
        work order, the coordinates go on its position."""
        node = self.photo_target(node_id)
        if node["label"] == "WorkOrder":
            node = self.s.out(self.org, node_id, "ON")[0]
        try:
            lat, lon = float(lat), float(lon)
        except (TypeError, ValueError):
            raise Invalid("Latitude and longitude must be numbers.")
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise Invalid("Latitude is -90 to 90 and longitude -180 to 180.")
        if source not in ("manual", "photo"):
            raise Invalid("The source is manual or photo.")
        self._emit("coordinates.set", {"node_id": node["id"], "lat": round(lat, 6), "lon": round(lon, 6),
                                       "source": source, "on": self.today()})
        node = self.s.node(self.org, node["id"])
        return {"id": node["id"], "kind": node["label"], "name": node.get("name") or node.get("title"),
                "coordinates": node["coordinates"]}

    def clear_coordinates(self, node_id: str) -> dict:
        """Take a position's, item's or location's coordinates off (a work order's: its
        position's). Nothing to clear: nothing changes."""
        node = self.photo_target(node_id)
        if node["label"] == "WorkOrder":
            node = self.s.out(self.org, node_id, "ON")[0]
        if node.get("coordinates"):
            self._emit("coordinates.cleared", {"node_id": node["id"], "on": self.today()})
        node = self.s.node(self.org, node["id"])
        return {"id": node["id"], "kind": node["label"], "name": node.get("name") or node.get("title"),
                "coordinates": node.get("coordinates")}

    # ---- reading -------------------------------------------------------------------

    def _item_brief(self, item: dict | None) -> dict | None:
        if not item:
            return None
        return {k: item.get(k) for k in ("id", "name", "serial", "part_number", "manufacturer", "model")}

    def _fitment_view(self, f: dict) -> dict:
        item = self.s.inn(self.org, f["id"], "IN")
        position = self.s.out(self.org, f["id"], "AT")
        fm = f.get("failure_mode_id") and self.s.node(self.org, f["failure_mode_id"])
        return {
            "id": f["id"], "from": f["from"], "to": f.get("to"), "end_reason": f.get("end_reason"),
            "from_precision": f.get("from_precision") or "exact",
            "to_precision": (f.get("to_precision") or "exact") if f.get("to") else None,
            "failure_mode": fm and {"id": fm["id"], "text": fm["text"]},
            "item": self._item_brief(item[0] if item else None),
            "position": position and {"id": position[0]["id"], "name": position[0]["name"]},
        }

    def _tree_read(self, within: str | None = None, shape_only: bool = False) -> dict:
        """The whole register read in bulk for the asset trees: a fixed number of
        store reads (nodes by label, edges by type), whatever its size, plus one
        per task by use and one per condition point with alarm limits.

        ``within`` (one asset: a position or a place): the read cut down to it, as
        _tree_within gives it, with what's on each thing (the per-task and per-point
        work) worked out only for that asset's own positions, the items fitted there,
        its places and the spares at them, so a small asset costs little in a big
        register. ``shape_only``: the tree's shape alone (each row's id, name, tag,
        position_class, parent_id, carried_by, item, location_id and location; no
        status), for reads that only need what's where (positions_inside, subtree_ids).

        positions: {id: row} for every live position. A row's parent is the
        position it sits in. A position carried by an item (an engine's turbo)
        sits in the position its item is fitted to, with carried_by naming the
        item; with the item fitted nowhere, its parent is None. status is what's
        on the position and on the item fitted there now: overdue tasks, open
        work orders, condition points past an alarm limit, and the next due date.
        location: where it is (set on it, or inherited, then inherited is True).
        Also: the locations, the items placed at one now (spares), the items
        neither fitted nor placed (unhomed), and the status of what's on each
        location and on each item that isn't fitted."""
        s, org, today = self.s, self.org, self.today()
        every = {p["id"]: p for p in s.nodes(org, "Position")}
        live = {pid: p for pid, p in every.items() if not p.get("retired")}
        items = {i["id"]: i for i in s.nodes(org, "Item") if not i.get("retired")}
        locations = {loc["id"]: loc for loc in s.nodes(org, "Location") if not loc.get("retired")}
        fitments = {f["id"]: f for f in s.nodes(org, "Fitment") if not f.get("voided")}
        placements = {p["id"]: p for p in s.nodes(org, "Placement")}
        part_of: dict[str, str] = {}
        for src, dst in s.pairs(org, "PART_OF"):
            part_of.setdefault(src, dst)
        located_at: dict[str, str] = {}
        for src, dst in s.pairs(org, "LOCATED_AT"):
            located_at.setdefault(src, dst)
        at = dict(s.pairs(org, "AT"))  # fitment -> position, placement -> location
        holder = {dst: src for src, dst in s.pairs(org, "IN")}  # fitment or placement -> its item
        on: dict[str, str] = {}
        for src, dst in s.pairs(org, "ON"):
            on.setdefault(src, dst)

        # What's fitted where now, and where each item that isn't fitted is placed.
        fitted_item: dict[str, str] = {}  # position -> item
        fitted_at: dict[str, str] = {}  # item -> position
        last_out: dict[str, str] = {}  # item -> the day it last came out of a position
        fit_from: dict[str, str] = {}  # position -> the day what's fitted there now went in
        fit_days: dict[str, set] = {}  # position -> every day something was fitted there
        for fid, f in fitments.items():
            item_id, pos_id = holder.get(fid), at.get(fid)
            if not item_id or not pos_id:
                continue
            if f.get("from"):
                fit_days.setdefault(pos_id, set()).add(str(f["from"])[:10])
            if f.get("to") is None:
                fitted_item[pos_id], fitted_at[item_id] = item_id, pos_id
                fit_from[pos_id] = str(f.get("from") or "")[:10]
            elif f["to"] > last_out.get(item_id, ""):
                last_out[item_id] = f["to"]
        open_placement: dict[str, dict] = {}
        for pid, pl in placements.items():
            item_id = holder.get(pid)
            if item_id and pl.get("to") is None:
                here = open_placement.get(item_id)
                if here is None or pl["from"] > here["from"]:
                    open_placement[item_id] = pl
        placed_at: dict[str, str] = {}  # item -> location (as _placement_now)
        for item_id, pl in open_placement.items():
            if item_id in fitted_at or (item_id in last_out and pl["from"] < last_out[item_id]):
                continue
            if at.get(pl["id"]) in locations:
                placed_at[item_id] = at[pl["id"]]

        # Where each position sits in the tree.
        parent: dict[str, str | None] = {}
        carried: dict[str, str] = {}
        for pid in live:
            up = part_of.get(pid)
            if up in items:
                carried[pid] = up
                up = fitted_at.get(up)
            parent[pid] = up if up in live else None

        # Where each position is: as _located (set on it, else up the tree, through a
        # fitted item to its position, or an unfitted item's placement).
        located: dict[str, tuple[str | None, str | None]] = {}

        def locate(pid: str) -> tuple[str | None, str | None]:
            chain, node, found, seen = [], pid, (None, None), set()
            while node and node not in seen:
                if node in located:
                    found = located[node]
                    break
                seen.add(node)
                if node in every:
                    chain.append(node)
                    if located_at.get(node) in locations:
                        found = (located_at[node], node)
                        break
                    node = part_of.get(node)
                elif node in items:
                    if node in fitted_at:
                        node = fitted_at[node]
                        continue
                    if node in placed_at:
                        found = (placed_at[node], node)
                    break
                else:
                    break
            for c in chain:
                located[c] = found
            return found

        # The shape: what's where, before anything on it is worked out.
        shape = {}
        for pid, p in live.items():
            loc_id, source = locate(pid)
            up = carried.get(pid)
            shape[pid] = {
                "id": pid, "name": p["name"], "tag": p.get("tag", ""),
                "position_class": p.get("position_class", ""), "parent_id": parent[pid],
                **({"never_fails": True} if p.get("never_fails") else {}),
                "carried_by": {"id": up, "name": items[up].get("name", "")} if up else None,
                "item": self._item_brief(items.get(fitted_item.get(pid, ""))),
                "location_id": located_at.get(pid) if located_at.get(pid) in locations else None,
                "location": {"id": loc_id, "name": locations[loc_id]["name"], "inherited": source != pid}
                if loc_id else None,
            }
        location_rows = [{"id": lid, "name": loc["name"],
                          "parent_id": part_of.get(lid) if part_of.get(lid) in locations else None,
                          # A product's design location, or one a built unit carries (a tree's own).
                          "design_of": loc.get("design_of"), "carried_by": loc.get("carried_by")}
                         for lid, loc in locations.items()]
        if shape_only:
            return {
                "positions": shape, "locations": location_rows,
                "spares": [{"id": iid, "name": items[iid].get("name", ""), "serial": items[iid].get("serial", ""),
                            "location_id": lid} for iid, lid in placed_at.items()],
                "unhomed": [{"id": iid, "name": i.get("name", ""), "serial": i.get("serial", "")}
                            for iid, i in items.items() if iid not in fitted_at and iid not in placed_at],
            }

        # One asset: what's on each thing is needed only for the things it shows (its
        # positions, the items fitted there, its places and the spares at them).
        keep: set[str] | None = None
        wanted: set[str] | None = None
        if within is not None:
            keep = self.positions_inside(within, {"positions": shape, "locations": location_rows})
            places = self._tree_places(within, location_rows)
            wanted = keep | places | {fitted_item[pid] for pid in keep if pid in fitted_item} \
                | {iid for iid, lid in placed_at.items() if lid in places}

        # What's on each thing (a position, an item, a location): overdue tasks and
        # the next due date, open work orders, points past an alarm limit.
        status: dict[str, dict] = {}
        tasks: dict[str, int] = {}

        def on_node(node_id: str) -> dict:
            return status.setdefault(node_id, _blank_status())

        def out_of_service(node_id) -> bool:
            """Whether a position or item, or one it's inside, is out of service today (from
            the nodes read in bulk above)."""
            seen: set = set()
            while node_id and node_id not in seen:
                seen.add(node_id)
                node = every.get(node_id) or items.get(node_id)
                if node is None:
                    return False
                entry = node.get("out_of_service")
                if entry and entry["from"] <= today and not (entry.get("until") and today >= entry["until"]):
                    return True
                node_id = part_of.get(node_id)
            return False

        designs = self._design_ids()
        work_orders = s.nodes(org, "WorkOrder")
        # Work orders off: those left open from before are hidden (no open work on the tree).
        open_wos = {w["id"]: w for w in work_orders if w["status"] in OPEN_STATUSES} if work_management_on() else {}
        raised_for: dict[str, list] = {}  # task -> its open work orders
        for src, dst in s.pairs(org, "FOR"):
            if src in open_wos:
                raised_for.setdefault(dst, []).append(open_wos[src])
        def may_restart(t: dict) -> bool:
            """Whether a fitting can move this task's schedule (restart.py's ``restarted``, from the
            bulk read): an item fitted above it since it was made (restart), or its last done a
            fitting at its own position (keep counts from its last real doing)."""
            subject = on.get(t["id"])
            done = t.get("last_done")
            if done and ((t.get("done_before_fit") or {}).get("fit_on") == done or done in fit_days.get(subject, ())):
                return True
            node, seen = part_of.get(subject), set()
            while node and node not in seen:
                seen.add(node)
                if fit_from.get(node) and fit_from[node] >= (t.get("start") or ""):
                    return True
                node = part_of.get(node)
            return False

        for t in s.nodes(org, "Task"):
            subject = on.get(t["id"])
            if t.get("retired") or not subject or (wanted is not None and subject not in wanted):
                continue
            tasks[subject] = tasks.get(subject, 0) + 1
            packaged = self._package_index().get(t["id"])
            open_wo = self._open_wo_for(raised_for.get(t["id"], ()))
            if out_of_service(subject) or subject in designs:
                # Not due while what it's on is out of service, nor on a product's design
                # (its programme: the items built from it carry the copies that fall due).
                due, overdue = None, False
            elif open_wo and open_wo.get("due"):
                # Owed on an open work order: due, and overdue, when the work order is.
                due, overdue = open_wo["due"], self._wo_overdue(open_wo)
            elif packaged and (packaged["active"] or packaged["held"]):
                # Due on its work package's visits, overdue once the visit is late.
                by_package = self._package_due(t, packaged)
                due, overdue = by_package["next_due"], by_package["overdue"]
            else:
                due = self._tree_task_due(t, "Item" if subject in items else "", may_restart)
                overdue = bool(due) and due < today
                if not due and not _on_event_only(t):
                    # Can't be put on a date yet: by use with no counter (or no readings) to count from.
                    on_node(subject)["unscheduled"] += 1
            if due:
                st = on_node(subject)
                st["next_due"] = min(st["next_due"] or due, due)
                # Work management off: a plan has no to-do, so nothing on the tree is overdue.
                st["overdue"] += overdue and work_management_on()
        for w in open_wos.values():
            if on.get(w["id"]) and (wanted is None or on[w["id"]] in wanted):
                on_node(on[w["id"]])["open_work"] += 1
        for r in s.nodes(org, "FailureReport"):
            if r["status"] in OPEN_REPORT_STATUSES and r.get("position_id") in live \
                    and (wanted is None or r["position_id"] in wanted):
                on_node(r["position_id"])["open_reports"] += 1
        for mp in s.nodes(org, "MeasurementPoint"):
            above, below = mp.get("alarm_above"), mp.get("alarm_below")
            if not on.get(mp["id"]) or (above is None and below is None) \
                    or (wanted is not None and on[mp["id"]] not in wanted):
                continue
            value = self._latest_value(mp)
            if value is not None and ((above is not None and value >= above) or (below is not None and value <= below)):
                on_node(on[mp["id"]])["alarms"] += 1

        rows = {}
        for pid, p in live.items():
            row = shape[pid]
            if keep is not None and pid not in keep:
                rows[pid] = row  # another asset's: its shape only, for _tree_within's way up
                continue
            item = row["item"]
            own = status.get(pid) or _blank_status()
            rows[pid] = {
                **{k: row[k] for k in ("id", "name", "tag", "position_class", "parent_id")},
                "class_key": self._class_key(p),
                **{k: row[k] for k in ("carried_by", "item", "location_id", "location")},
                **({"never_fails": True} if row.get("never_fails") else {}),
                # On it and on the item fitted there now (whose tasks show on its page).
                "status": _add_status(_blank_status(), own, status.get(item["id"]) if item else None),
                # The position's own, as the tree always gave them.
                "tasks": tasks.get(pid, 0), "own_next_due": own["next_due"], "own_open": own["open_work"],
                # The fitted item's own (its tasks, work orders and points), for its row by item.
                "item_status": status.get(item["id"]) if item else None,
                **_product_marks(p, part_of.get(pid) is None, every),
            }
        read = {
            "positions": rows,
            "locations": [{**{k: loc[k] for k in ("id", "name", "parent_id")}, "status": status.get(loc["id"]),
                           "design_of": loc["design_of"], "carried_by": loc["carried_by"]} for loc in location_rows],
            "spares": [{"id": iid, "name": items[iid].get("name", ""), "serial": items[iid].get("serial", ""),
                        "location_id": lid, "status": status.get(iid)} for iid, lid in placed_at.items()],
            "unhomed": [{"id": iid, "name": i.get("name", ""), "serial": i.get("serial", ""), "status": status.get(iid)}
                        for iid, i in items.items() if iid not in fitted_at and iid not in placed_at],
        }
        return read if within is None else self._tree_within(read, within)

    @staticmethod
    def _tree_places(within: str, locations: list[dict]) -> set[str]:
        """The places one asset shows (_tree_within's): for a place, it and the places
        inside it; for a position, its tree's own (a product's layout, or the ones a
        built item carries)."""
        if any(loc["id"] == within for loc in locations):
            kids: dict[str | None, list[str]] = {}
            for loc in locations:
                kids.setdefault(loc["parent_id"], []).append(loc["id"])
            return _walk_down(within, kids)
        return {loc["id"] for loc in locations if within in (loc.get("design_of"), loc.get("carried_by"))}

    def positions_inside(self, root_id: str, read: dict | None = None) -> set[str]:
        """One asset's positions, as the Explorer opened on it shows them (its ?root=):
        for a position, it and every position the tree nests inside it (one an item
        carries sits in the position that item is fitted to); for a place (a location),
        every position there or at a place inside it, set or inherited. From the tree
        read itself, so "inside" means the same here as in the tree pane."""
        node = self.s.node(self.org, root_id)
        if node is None or node.get("retired") or node["label"] not in ("Position", "Location"):
            raise NotFound(root_id)
        read = read or self._tree_read(shape_only=True)
        rows = read["positions"]
        if node["label"] == "Location":
            kids: dict[str | None, list[str]] = {}
            for loc in read["locations"]:
                kids.setdefault(loc["parent_id"], []).append(loc["id"])
            places = _walk_down(root_id, kids)
            return {pid for pid, r in rows.items() if r["location"] and r["location"]["id"] in places}
        kids = {}
        for pid, r in rows.items():
            kids.setdefault(r["parent_id"], []).append(pid)
        return _walk_down(root_id, kids)

    def subtree_ids(self, node_id: str, within: str | None = None, to: str = "see") -> set[str]:
        """The Explorer's roll-up: a tree node and everything the tree shows below it, at any
        depth, as ids. For a position, it and every position nested inside it (one an item
        carries included); for a place (a location), it, the places inside it and every position
        there, set or inherited. ``within``: the asset opened (?root=): the node must be inside
        it, and nothing outside it is given, so another asset's positions never show. One tree
        read (its shape only), for any tab that rolls a node's records up (the Maintenance tab's
        tasks first)."""
        return self._subtree(node_id, within, to)[0]

    def _subtree(self, node_id: str, within: str | None = None, to: str = "see") -> tuple[set[str], dict]:
        """subtree_ids, and the tree's shape it was worked out from (_tree_read(shape_only=True)),
        so a caller that needs what's fitted where (rollup) doesn't read the register again."""
        node = self.s.node(self.org, str(node_id or ""))
        if node is None or node.get("retired") or node["label"] not in ("Position", "Location"):
            raise NotFound(node_id)
        read = self._tree_read(shape_only=True)
        ids = set(self.positions_inside(node["id"], read))
        if node["label"] == "Location":
            ids.update(self._location_ids_in(node["id"]))
        ids.add(node["id"])
        if within not in (None, ""):
            asset = self.s.node(self.org, str(within))
            if asset is None or asset.get("retired") or asset["label"] not in ("Position", "Location"):
                raise NotFound(within)
            allowed = set(self.positions_inside(asset["id"], read)) | {asset["id"]}
            if asset["label"] == "Location":
                allowed.update(self._location_ids_in(asset["id"]))
            # A place picked while one asset is open: only that asset's positions there. A position
            # outside it is refused, unless the tree shows it as a row above the asset's own (a place
            # opened by Positions shows the positions its positions sit in): then what's inside the
            # asset below it.
            if node["label"] == "Position" and node["id"] not in allowed and not ids & allowed:
                raise Invalid(f"{node.get('name') or node_id} isn't inside the asset opened. "
                              f"Open the Explorer on the whole register to {to} it.")
            ids &= allowed
        return ids, read

    def forecast_within(self, position_id: str, root: str | None) -> set[str] | None:
        """The one isolation check for a position's forecast with an asset opened (?root=): the
        ids it may count, as the Explorer shows that asset (positions nested through a fitted
        item's position, a place's positions set or inherited, and the rows above a place's own
        with only what's inside it below them). None with no asset opened (everything below
        the position counts). A position outside the asset is refused, saying what to do."""
        if root in (None, ""):
            return None
        return self.subtree_ids(position_id, within=root, to="forecast")

    def _tree_task_due(self, task: dict, subject_label: str, may_restart=None) -> str | None:
        """A task's next due date, as _task_view gives it, without its store reads
        for a plain calendar limit."""
        if _on_event_only(task):
            return None
        # Restart or keep on a replacement (restart.py), as _task_view's due counts it: the tree's
        # overdue counts and next due agree with the task's own Next due. `may_restart` (from the tree's
        # bulk read) says which tasks a fitting can move, so the others cost no store reads.
        if may_restart is None or may_restart(task):
            task = self.restarted(task)
        limits = [(task["interval"], task["unit"])]
        if task.get("also_interval") and task.get("also_unit"):
            limits.append((task["also_interval"], task["also_unit"]))
        dues = []
        for k, (interval, unit) in enumerate(limits):
            if k == 0 and task.get("rule") and _is_calendar(unit):
                due = _rule_due(task, self)
            elif k == 0 and _is_calendar(unit) and (task.get("season") or task.get("excluding")) \
                    and not (subject_label == "Item" and task.get("while_stored") == "pause"):
                due = self.seasonal_due(task, interval, unit)
            elif _is_calendar(unit) and not (subject_label == "Item" and task.get("while_stored") == "pause"):
                due = _first_due(task) or add_interval(task.get("last_done") or task["start"], interval, unit)
            else:
                due = self._due_by(task, interval, unit)["next_due"]
            if due:
                dues.append(due)
        return min(dues) if dues else None

    def _latest_value(self, mp: dict) -> float | None:
        """A measurement point's latest reading (None: no readings yet)."""
        if mp.get("source") == "automated":
            latest = self.s.series.latest(self.org, mp["id"])
            return latest and latest["value"]
        readings = _manual_readings(self.s, self.org, mp["id"])
        return readings[-1]["value"] if readings else None

    def _tree_within(self, read: dict, within: str) -> dict:
        """The tree read cut down to one asset (tree_rows' ``within``)."""
        keep = self.positions_inside(within, read)
        node = self.s.node(self.org, within)
        every = read["positions"]
        rows = {}
        for pid, r in every.items():
            if pid not in keep:
                continue
            # Its parent in another asset: a top of this one. A place's (below) says
            # which (via), so the Positions arrangement can show it under its parents.
            if r["parent_id"] is None or r["parent_id"] in keep:
                rows[pid] = r
            else:
                rows[pid] = {**r, "parent_id": None}
                if node["label"] == "Location":
                    rows[pid]["via"] = r["parent_id"]
        ancestors = []
        if node["label"] == "Location":
            # A place lists the positions there, but its positions tree usually starts
            # above it (House > Climate control, at no place, over the air conditioner in
            # a bedroom). Without those parents the tree would read flat, as if its
            # hierarchy had gone. So the way up from each top here is sent too, names
            # only: the positions on the path to one inside, never their other branches.
            # The way up stops at a position at another asset's place (a farm's pump over
            # a gauge set at the house): only parents at no place, or at a place this one
            # is inside (a site over the address), are this asset's to show.
            parent_place = {loc["id"]: loc["parent_id"] for loc in read["locations"]}
            above, at = set(), parent_place.get(within)
            while at and at not in above:
                above.add(at)
                at = parent_place.get(at)

            def ours(r: dict) -> bool:
                return not r["location"] or r["location"]["id"] in above

            seen: set[str] = set()
            for r in rows.values():
                up = r.get("via")
                while up and up not in keep and up not in seen and up in every and ours(every[up]):
                    seen.add(up)
                    a = every[up]
                    ancestors.append({"id": up, "name": a["name"], "parent_id": a["parent_id"]})
                    up = a["parent_id"]
            # Each link points only at a row that's sent: a cut way up ends in a top.
            sent = keep | seen
            ancestors = sorted(({**a, "parent_id": a["parent_id"] if a["parent_id"] in sent else None} for a in ancestors),
                               key=lambda a: a["name"].lower())
            rows = {pid: r if "via" not in r or r["via"] in seen else {k: v for k, v in r.items() if k != "via"}
                    for pid, r in rows.items()}
        if node["label"] == "Location":
            kids: dict[str | None, list[str]] = {}
            for loc in read["locations"]:
                kids.setdefault(loc["parent_id"], []).append(loc["id"])
            places = _walk_down(within, kids)
            locations = [{**loc, "parent_id": None} if loc["id"] == within else loc
                         for loc in read["locations"] if loc["id"] in places]
        else:
            locations = [loc for loc in read["locations"] if within in (loc.get("design_of"), loc.get("carried_by"))]
            places = {loc["id"] for loc in locations}
        return {**read, "positions": rows, "locations": locations, "ancestors": ancestors,
                "spares": [x for x in read["spares"] if x["location_id"] in places], "unhomed": []}

    @staticmethod
    def _tree_rollup(rows: dict) -> tuple[dict, dict]:
        """Children by parent id, sorted by name (None: the tops, leaving out the
        positions carried by an item fitted nowhere), and for every row what's
        inside it, everything below counted: positions, empty slots (a class and
        nothing fitted), overdue, open work, alarms and the next due date."""
        kids: dict[str | None, list] = {}
        for r in rows.values():
            kids.setdefault(r["parent_id"], []).append(r["id"])
        for ids in kids.values():
            ids.sort(key=lambda i: rows[i]["name"].lower())
        inside: dict[str, dict] = {}
        order, stack = [], [r for r in kids.get(None, [])]
        while stack:  # depth first, then back up: no recursion limit on deep trees
            node = stack.pop()
            order.append(node)
            stack.extend(kids.get(node, []))
        for node in reversed(order):
            acc = {"positions": 0, "empty": 0, **_blank_status()}
            for c in kids.get(node, []):
                row, below = rows[c], inside[c]
                acc["positions"] += 1 + below["positions"]
                acc["empty"] += below["empty"] + (1 if row["position_class"] and not row["item"] else 0)
                _add_status(acc, row["status"], below)
            inside[node] = acc
        kids[None] = [r for r in kids.get(None, []) if not rows[r]["carried_by"]]
        return kids, inside

    def tree(self) -> list[dict]:
        """The positions as a tree, tops first, siblings by name. Each node: what's
        fitted, its task count, next due date and open work orders (its own), and:
        fitted; status (on it and on the item fitted there: overdue, open_work,
        alarms, next_due); inside (the same for everything below it, with positions
        and empty slots); location (where it is; inherited when set above it); and
        carried_by, for a position an item carries (it sits in the position its item
        is fitted to; with the item fitted nowhere it isn't in the tree)."""
        rows = self._tree_read()["positions"]
        kids, inside = self._tree_rollup(rows)

        out, stack = [], []
        # Built without recursion too: a node's children are filled after it.
        for top in kids[None]:
            out.append(None)
            stack.append((top, out, len(out) - 1))
        while stack:
            pid, into, at_ = stack.pop()
            r = rows[pid]
            node = {
                "id": pid, "name": r["name"], "tag": r["tag"], "position_class": r["position_class"],
                **self._design_class_marks(r),
                "item": r["item"], "tasks": r["tasks"], "next_due": r["own_next_due"],
                "open_work_orders": r["own_open"],
                "fitted": r["item"] is not None, "status": r["status"], "inside": inside[pid],
                "location": r["location"], "carried_by": r["carried_by"],
                "children": [None] * len(kids.get(pid, [])),
                **{k: r[k] for k in _PRODUCT_MARKS if r.get(k)},
            }
            into[at_] = node
            stack.extend((c, node["children"], i) for i, c in enumerate(kids.get(pid, [])))
        return out

    def _design_class_marks(self, r: dict) -> dict:
        """A tree row's design class, when it has one: class_key (pass it to the class
        reads) and class_label (product › … › position, to show in place of the
        free-text position_class). Left out otherwise: the free text is the class."""
        key = r.get("class_key") or ""
        if not key.startswith("design:"):
            return {}
        return {"class_key": key, "class_label": self._class_label(key)}

    def tree_rows(self, within: str | None = None) -> dict:
        """The asset trees for the app's tree pane, flat: every live position once
        (id, name, parent_id, and when set: tag, position_class, item (with the
        item's own status, when it has any), item_class_id (the fitted item's
        item class: its own, else its part's), location_id (set on it), location
        (where it is), carried_by, status, inside, context: it has an operating
        context), with the
        locations, the items placed at one now (spares) and the items neither fitted
        nor placed (unhomed). Empty fields are left out: a big register stays small.

        With ``within`` (one asset: a position, or a place): that asset alone, as
        positions_inside reads it, so nothing of another asset is sent (an asset is
        self-contained). A position whose parent is outside it is a top here, and the
        rollups count only what's inside the asset. A place keeps itself, the places
        inside it and the spares there; a position keeps its tree's own locations (a
        product's layout, or the ones a built item carries). No unhomed items: they
        are in no asset.

        A place also sends ``ancestors`` ({id, name, parent_id}): the positions above its
        tops, on the way up to them only and at no place of another asset, so its
        Positions arrangement keeps its shape (House > Climate control > the bedroom's air
        conditioner); a top under one says which (``via``). They are context, not part of
        the asset: not in ``positions``, nor in any count."""
        # One asset: only its own part of the register is worked out (_tree_read's within).
        read = self._tree_read(within)
        rows = read["positions"]
        _, inside = self._tree_rollup(rows)
        # A position with no function isn't analysed (_analysed), so an asset with none skips
        # reading the whole RCM spine.
        has_functions = {src for src, _ in self.s.pairs(self.org, "PERFORMS")}
        rcm = self._rcm_index() if within is None or has_functions & rows.keys() else None
        context = {p["id"] for p in self.s.nodes(self.org, "Position") if p.get("operating_context")}
        from backend.maintenance import class_fleet

        item_classes = class_fleet.item_class_ids(self)  # item -> its effective item class

        def lean(d: dict | None) -> dict | None:
            return {k: v for k, v in d.items() if v} or None if d else None

        sets = self._redundancy_marks()
        part_of = dict(self.s.pairs(self.org, "OF_PART"))  # item -> its catalogue part (a look-alike sign)
        if within is not None:  # a set's count is of its members inside this asset
            counts = Counter(mark["id"] for pid, mark in sets.items() if pid in rows)
            sets = {pid: {**mark, "n": counts[mark["id"]]} for pid, mark in sets.items() if pid in rows}
        positions = []
        for pid, r in rows.items():
            row = {"id": pid, "name": r["name"], "parent_id": r["parent_id"]}
            if pid in sets:  # in a redundancy set: the tree's badge
                row["redundancy"] = sets[pid]
            for key in ("tag", "position_class", "location_id", "location", "carried_by", "never_fails"):
                if r.get(key):
                    row[key] = r[key]
            row.update(self._design_class_marks(r))
            if r.get("via"):  # its parent, outside this place (one of `ancestors`)
                row["via"] = r["via"]
            if r["item"]:
                row["item"] = {k: r["item"][k] for k in ("id", "name", "serial") if r["item"].get(k)}
                if part_of.get(r["item"]["id"]):
                    row["item"]["part_id"] = part_of[r["item"]["id"]]
                item_status = lean(r["item_status"])
                if item_status:
                    row["item"]["status"] = item_status
                if r["item"]["id"] in item_classes:  # the Classes arrangement groups by it
                    row["item_class_id"] = item_classes[r["item"]["id"]]
            for key, value in (("status", lean(r["status"])), ("inside", lean(inside.get(pid)))):
                if value:
                    row[key] = value
            # RCM not done here yet (see _analysed).
            if rcm is None or not self._analysed(rcm, pid):
                row["not_analysed"] = True
            if pid in context:  # it has an operating context (a working can point at it)
                row["context"] = True
            row.update({k: r[k] for k in _PRODUCT_MARKS if r.get(k)})
            positions.append(row)

        def thing(d: dict) -> dict:
            return {k: v for k, v in {**d, "status": lean(d["status"])}.items() if v or k == "parent_id"}

        out = {"today": self.today(), "positions": positions, "locations": [thing(x) for x in read["locations"]],
               "spares": [thing(x) for x in read["spares"]], "unhomed": [thing(x) for x in read["unhomed"]]}
        if read.get("ancestors"):
            out["ancestors"] = read["ancestors"]
        return out

    def _redundancy_marks(self) -> dict:
        """{position id: {id, name, k, n, mode, standby}} for every member of a live redundancy group."""
        out = {}
        for g in self.s.nodes(self.org, "RedundancyGroup"):
            if g.get("retired"):
                continue
            members = [m for m in self.s.inn(self.org, g["id"], "IN_GROUP") if m["label"] == "Position"]
            mark = {"id": g["id"], "name": g.get("name") or "", "k": g.get("k") or 1, "n": len(members),
                    "mode": g.get("mode") or "active", "standby": g.get("standby") or "cold"}
            for m in members:
                out.setdefault(m["id"], mark)
        return out

    def position(self, id: str) -> dict:
        p = self._get(id, "Position")
        path = self._position_path(id)
        fitments = self._fitments_at(id)
        fitments.sort(key=lambda f: (f["from"], f.get("to") or "9999"), reverse=True)
        current = next((f for f in fitments if f.get("to") is None), None)
        fitted = current and self._fitment_view(current)
        modes = self._modes_on(id)
        tasks = [self._task_view(t) for t in self._tasks_on(id)]
        wos = [w for w in self.s.inn(self.org, id, "ON") if w["label"] == "WorkOrder"
               and (work_management_on() or w["status"] == "closed")]  # off: the record of work done only
        wos.sort(key=lambda w: w["number"], reverse=True)
        kids = sorted(self.s.inn(self.org, id, "PART_OF"), key=lambda c: c["name"].lower())
        return {
            "id": p["id"], "name": p["name"], "tag": p.get("tag", ""),
            "position_class": p.get("position_class", ""), "description": p.get("description", ""),
            # The class it groups under (position_class above is the free text as written):
            # the design position it implements when built from a product, else that text.
            "class": self._class_view(self._class_key(p)) if self._class_key(p) else None,
            "operating_context": p.get("operating_context", ""),
            # Marked as never failing (always works): no life model is wanted, and its RBD block is Working.
            "never_fails": bool(p.get("never_fails")),
            "path": path, "retired": bool(p.get("retired")),
            # The asset it's in (the Explorer's ?root=), so a link to the Explorer opens that asset
            # alone at once instead of reading the whole register to find it.
            "asset": self._asset_of_position(id, path),
            # Out of service until a date, if marked (its tasks aren't due meanwhile).
            "out_of_service": self._service_view(id),
            # Where it is: set on it, or inherited (inherited_from says from what); None if unset.
            "location": self._location_view(id),
            "children": [{"id": c["id"], "name": c["name"]} for c in kids if not c.get("retired")],
            "fitted": fitted,
            "fitments": [self._fitment_view(f) for f in fitments],
            "failure_modes": [self._mode_view(m) for m in sorted(modes, key=lambda m: m["text"].lower())],
            "class_failure_modes": self.class_failure_modes(id),
            # The modes analysed above it (a failure report here can name them).
            "failure_modes_above": self.failure_modes_above(id),
            "tasks": sorted(tasks, key=lambda t: t["next_due"] or "9999"),
            # The fitted item's own tasks: they fall due on their own (and leave with it).
            "item_tasks": self._task_views_on(fitted["item"]["id"]) if fitted and fitted["item"] else [],
            "work_orders": [self._wo_brief(w) for w in wos],
            # The failure reports raised here (not inside): open, total, latest_on.
            "failure_reports": self._position_reports(id),
            "life_data": self.life_data(id),
            # The life models attached to it (the Explorer's Modelling tab, position_models.py).
            "models": [self._model_link_view(x) for x in self._model_links(id)],
            "coordinates": p.get("coordinates"),
            "measurements": self._points_on(id),
            "connections": self.connections(id),
            "groups": self.groups_of(id),
            "rbd_id": p.get("rbd_id"),
            # A product's design (on its top position), or what a built position implements.
            "design": self._design_view(p), "implements": self._provenance(p),
            # A design's position: the positions built from it (its class's members).
            "built_as": self.built_as(id) if id in self._design_classes() else None,
            # The product whose design this position is in (none for a plain or built tree).
            "in_design": (lambda root: root and {"id": root["id"], "name": root["name"]})(self._design_root_of(id)),
            # Whose locations it can be placed at besides the places you look after: its product's
            # design locations (kind design: only those), or its built unit's (kind unit).
            "layout": (lambda r: r and {"kind": r[0], "of": r[1]})(self._position_realm(id)),
            "photos": self.photos_of(id),
            "documents": self.documents_of(id),
            "parts_list": self._parts_list(id),
            "item_photos": self.photos_of(fitted["item"]["id"]) if fitted and fitted["item"] else [],
            # What it's exposed to: its own conditions and those from above and where it is.
            **self._conditions_view(p),
        }

    def _asset_of_position(self, id: str, path: list[dict] | None = None) -> str:
        """The asset a position is in, as the Explorer opens it (assetTree.js assetOf): the top
        place above where it is, when it's somewhere; else the top position of its tree."""
        loc, _ = self._located(id)
        if loc is not None:
            ups = self._ancestor_ids(loc["id"])
            return ups[-1] if ups else loc["id"]
        tops = [a for a in (path if path is not None else self._position_path(id)) if a["kind"] == "Position"]
        return tops[0]["id"] if tops else id

    def _position_path(self, id: str) -> list[dict]:
        """The way down to a position, top first. An item position's path runs
        through its item and on up from wherever the item is fitted (Truck 14 >
        Engine E123 > Turbo 1)."""
        out, seen, node = [], {id}, self._parent(id)
        while node and node["id"] not in seen:
            seen.add(node["id"])
            out.append({"id": node["id"], "name": node["name"], "kind": node["label"]})
            if node["label"] == "Item":
                fitment = self._current_fitment_of_item(node["id"])
                node = fitment and self.s.out(self.org, fitment["id"], "AT")[0]
                if node and node["id"] not in seen:
                    seen.add(node["id"])
                    out.append({"id": node["id"], "name": node["name"], "kind": node["label"]})
                    node = self._parent(node["id"])
                continue
            node = self._parent(node["id"])
        return list(reversed(out))

    def _warranty_for(self, position_id: str, on: str) -> dict | None:
        """The warranty of the item fitted to a position on ``on``, if it was in
        warranty then: the item, and the warranty as it stood that day."""
        fitments = sorted(self._fitments_at(position_id), key=lambda f: f["from"])
        for f in fitments:
            if f["from"] <= on and (f.get("to") is None or f["to"] >= on):
                item = self.s.inn(self.org, f["id"], "IN")
                w = item and item[0].get("warranty")
                if w and w["ends_on"] >= on:
                    return {"item": self._item_brief(item[0]), **warranty_view(w, on)}
                return None
        return None

    def _item_warranty(self, item: dict, on: str) -> dict | None:
        """An item's warranty as it stood on ``on``, if it was in warranty then."""
        w = item.get("warranty")
        if w and w["ends_on"] >= on:
            return {"item": self._item_brief(item), **warranty_view(w, on)}
        return None

    def _wo_area(self, subject: dict) -> dict | None:
        """Where a work order's work is: its position's location (set or inherited), where
        its item is now (fitted or placed, else where it was last), or its location."""
        if subject["label"] == "Position":
            return self._location_brief(self._located(subject["id"])[0])
        if subject["label"] == "Item":
            where = self.whereabouts(subject["id"])
            loc = where["location"] or (where["last_at"] or {}).get("location")
            return loc and {k: loc[k] for k in ("id", "name", "path", "display")}
        return self._location_brief(subject)

    def _wo_brief(self, w: dict) -> dict:
        """A work order in a list. subject: what it's on (a position, an item or a
        location). position: the position the work is at (an item's: the one it's
        fitted to now, if any; none for a location's). location: where the work is."""
        found = self.s.out(self.org, w["id"], "ON")
        subject = found[0] if found else None
        kind = subject and subject["label"]
        position_id = subject and self._work_position(subject)
        position = position_id and (subject if kind == "Position" else self.s.node(self.org, position_id))
        if kind == "Position":
            warranty = self._warranty_for(subject["id"], w["opened"])
        else:
            warranty = kind == "Item" and self._item_warranty(subject, w["opened"])
        out = {k: w.get(k) for k in ("id", "number", "title", "type", "status", "opened", "due", "closed",
                                     "assignee", "planned_for")} | {
            "trade": w.get("trade", ""),
            "subject": self._subject_brief(subject),
            "under_warranty": bool(warranty),
            "position": position and {"id": position["id"], "name": position["name"]} or None,
            # Where the work is: its position's location (set or inherited), where its item is, or its location.
            "location": subject and self._wo_area(subject),
        }
        if kind == "Item":
            out["item_at"] = self._item_at(subject["id"])
        raised = self.s.out(self.org, w["id"], "RAISED_FROM")
        if raised:
            # A work package's: its visit, and how late it is while open.
            out["package"] = {"id": raised[0]["id"], "name": raised[0]["name"]}
            out["visit_on"] = w.get("visit_on")
            # How far through its lines it is ("13 of 29"): each task line answered, done or not.
            task_lines = [c for c in w.get("checklist") or [] if c.get("task_id") and not c.get("step")]
            out["lines_answered"] = sum(1 for c in task_lines if self._line_state(c) != "todo")
            out["lines_total"] = len(w.get("lines") or [])
            if w["status"] in OPEN_STATUSES:
                out |= self._lateness(raised[0], w["visit_on"], self._tolerance_days(raised[0]), self.today())
        # Open with its due date passed (the same rule as its task's row, and every count).
        out["overdue"] = self._wo_overdue(w)
        return out

    _MAX_INSIDE = 60

    def _inside_positions(self, position_id: str) -> list[dict]:
        """The live positions inside a position (itself aside), for a close form: each
        with its path below the position, what's fitted, its failure modes, its class's
        and its parts list."""
        out = []
        for pid in self._report_scope(position_id)[1:self._MAX_INSIDE + 1]:
            p = self.s.node(self.org, pid)
            path = self._position_path(pid)
            ids = [a["id"] for a in path]
            below = path[ids.index(position_id) + 1:] if position_id in ids else []
            names = [a["name"] for a in below if a["kind"] == "Position"] + [p["name"]]
            current = self.current_fitment(pid)
            out.append({"id": pid, "name": p["name"], "label": " › ".join(names),
                        "fitted": current and self._fitment_view(current),
                        "failure_modes": [self._mode_view(m) for m in
                                          sorted(self._modes_on(pid), key=lambda m: m["text"].lower())],
                        "class_failure_modes": self.class_failure_modes(pid) if self._class_key(p) else [],
                        "parts_list": self._parts_list(pid)})
        return out

    def _reports_linking(self, work_order_id: str) -> list[dict]:
        """The failure reports with a corrective action linked to this work order."""
        out = []
        for r in self.s.nodes(self.org, "FailureReport"):
            for a in r.get("actions") or []:
                if a.get("work_order_id") == work_order_id:
                    out.append({"id": r["id"], "label": self._report_label(r), "title": r.get("title"),
                                "status": r.get("status"), "action": {"id": a["id"], "what": a.get("what")},
                                "position_id": r.get("position_id")})
        return sorted(out, key=lambda x: x["label"])

    def _package_wo_view(self, w: dict) -> dict:
        """A work package's work order's lines, as the page groups them: each task's line
        (its checklist index and whether it's ticked), its steps' indices, where it is,
        the package or layer it came from, and its instructions, counter and trade."""
        checklist = w.get("checklist") or []
        lines = []
        for record in w.get("lines") or []:
            tid = record["task_id"]
            index = next((i for i, c in enumerate(checklist) if c.get("task_id") == tid and not c.get("step")), None)
            where = self.s.node(self.org, record.get("position_id") or record.get("location_id") or "")
            pkg = self.s.node(self.org, record.get("package_id") or "")
            entry = checklist[index] if index is not None else {}
            mark = entry.get("mark") or {}
            state = self._line_state(entry) if index is not None else "todo"
            lines.append({**record, "index": index, "done": bool(entry.get("done")), "state": state,
                          **({"reason": mark.get("reason")} if state == "not_done" else {}),
                          **({"finding": mark.get("finding")} if state == "problem" else {}),
                          "steps": [i for i, c in enumerate(checklist) if c.get("task_id") == tid and c.get("step")],
                          "subject": self._subject_brief(where),
                          "package": pkg and {"id": pkg["id"], "name": pkg["name"]}})
        positions = []
        for line in lines:
            subject = line["subject"]
            if subject and subject["kind"] == "position" and subject not in positions:
                positions.append(subject)
        released = [{**r, "name": (self.s.node(self.org, r["task_id"]) or {}).get("name")} for r in w.get("released") or []]
        return {"lines": lines, "line_positions": positions, "released": released,
                "visit_number": w.get("visit_number"), "covers_to": w.get("covers_to")}

    def work_orders(self, status: str | None = None, location_id: str | None = None,
                    q: str | None = None) -> list[dict]:
        """Work orders, newest first. status 'open' means every not-yet-done status, and
        lists them by due date instead, the most overdue first (those with no due date
        last; the lower number first on a tie): each carries overdue. status 'done':
        closed and cancelled together (the history), each with what was done (done:
        its actions' kind and finding).
        location_id: only the work in that area (at that location or a location inside
        it): on positions there, on items there now (fitted or placed), and on the
        location itself or one inside it.
        q: only those whose number, title, notes or what they're on contain it (any case)."""
        def keep(w):
            if not status:
                return True
            if status == "open":
                return w["status"] in OPEN_STATUSES
            if status == "done":
                return w["status"] in DONE_STATUSES
            return w["status"] == status
        wos = [w for w in self.s.nodes(self.org, "WorkOrder") if keep(w)]
        needle = (q or "").strip().lower()
        if needle:
            def found(w):
                subject = self.s.out(self.org, w["id"], "ON")
                text = " ".join(str(x) for x in (
                    w["number"], w.get("title"), w.get("notes"), w.get("close_notes"), w.get("cancel_reason"),
                    subject and subject[0].get("name"), subject and subject[0].get("tag")) if x)
                return needle in text.lower() or needle.lstrip("#") == str(w["number"])
            wos = [w for w in wos if found(w)]
        if location_id:
            self._get(location_id, "Location")
            inside = set(self._location_ids_in(location_id))

            def there(w):
                subject = self.s.out(self.org, w["id"], "ON")
                where = subject and self._wo_area(subject[0])
                return bool(where) and where["id"] in inside
            wos = [w for w in wos if there(w)]
        if status == "open":
            wos = sorted(wos, key=lambda w: (w.get("due") or "9999-12-31", w["number"]))
        else:
            wos = sorted(wos, key=lambda w: w["number"], reverse=True)
        out = [self._wo_brief(w) for w in wos]
        if status == "done":
            for row in out:
                row["done"] = self._wo_done(row["id"])
        return out

    def _wo_done(self, work_order_id: str) -> list[dict]:
        """What a finished work order's actions did, in order (kind and finding), for a
        history's list ("Checked, nothing done", "Replaced")."""
        return [{"kind": a["kind"], "finding": a.get("finding")}
                for a in sorted(self.s.out(self.org, work_order_id, "INCLUDES"), key=lambda a: a["on"])]

    def work_order(self, id: str) -> dict:
        """A work order in full. On a position: the item fitted there and its failure
        modes, parts list and measurements. On an item: the same at the position it's
        fitted to now (none when it isn't fitted), its own measurements too, and where
        it is (whereabouts). On a location (a round): its checklist, with a line per
        position there when it lists them (each line's position_id)."""
        w = self._get(id, "WorkOrder")
        subject = self.s.out(self.org, id, "ON")[0]
        position_id = self._work_position(subject)
        actions = []
        for a in sorted(self.s.out(self.org, id, "INCLUDES"), key=lambda a: a["on"]):
            fm = self.s.out(self.org, a["id"], "FOUND")
            ended = self.s.out(self.org, a["id"], "ENDS")
            started = self.s.out(self.org, a["id"], "STARTS")
            touched = ended or started or [f for f in self.s.out(self.org, a["id"], "ON") if f["label"] == "Fitment"]
            at = touched and self.s.out(self.org, touched[0]["id"], "AT")
            actions.append({
                "id": a["id"], "kind": a["kind"], "finding": a.get("finding"), "notes": a.get("notes", ""),
                # Where it was recorded, when that's not the work order's own position (the seal in the pump).
                "position": {"id": at[0]["id"], "name": at[0]["name"]} if at and at[0]["id"] != position_id else None,
                "failure_mode": {"id": fm[0]["id"], "text": fm[0]["text"]} if fm else None,
                "removed": self._fitment_view(ended[0])["item"] if ended else None,
                "fitted": self._fitment_view(started[0])["item"] if started else None,
            })
        task = self.s.out(self.org, id, "FOR")
        position = self.position(position_id) if position_id else None
        points = (self._points_on(subject["id"]) if subject["label"] == "Item" else []) + \
            (position["measurements"] if position else [])
        if subject["label"] == "Position":
            warranty = self._warranty_for(position_id, w["opened"])
        else:
            warranty = self._item_warranty(subject, w["opened"]) if subject["label"] == "Item" else None
        out = {
            **self._wo_brief(w), "notes": w.get("notes", ""), "note_history": w.get("note_history") or [],
            "close_notes": w.get("close_notes", ""), "cancel_reason": w.get("cancel_reason", ""),
            "actions": actions,
            # Its kind (on_condition, fixed_interval, failure_finding...): what closing it
            # most likely records (a check finds; a fixed-interval task replaces).
            "task": {"id": task[0]["id"], "name": task[0]["name"], "outcome": task[0].get("outcome")} if task else None,
            "fitted": position["fitted"] if position else None,
            "failure_modes": position["failure_modes"] if position else [],
            "class_failure_modes": position["class_failure_modes"] if position else [],
            "measurements": [{k: mp[k] for k in ("id", "name", "kind", "unit", "reading")}
                             for mp in points if mp["source"] == "manual"],
            "photos": self.photos_of(id),
            "assignee": w.get("assignee", ""), "planned_for": w.get("planned_for"),
            "instructions": w.get("instructions", ""), "checklist": w.get("checklist") or [],
            "status_history": w.get("status_history") or [],
            # The item fitted when it was raised (an item's: the item), if under warranty
            # then: a claim may cover it.
            "warranty": warranty,
            # The position's parts list, replacement first: what a replacement or a part used
            # is picked from.
            "suggested_parts": position["parts_list"] if position else [],
            # Whether a replacement can be recorded: only at a position.
            "can_replace": bool(position_id),
            # Readings and settings (Nov 2026): the points it asks for (its tasks' tools,
            # triggers and counters, the settings where it is) and what was taken at it.
            "reading_points": (points_asked := self._wo_reading_points(w)),
            "readings_taken": self._wo_readings_taken(id),
            "readings_by_task": self._readings_by_task(points_asked),
            **self._wo_costs(id),
        }
        if subject["label"] == "Item":
            out["item"] = {**self._item_brief(subject), **self.whereabouts(subject["id"])}
        # The positions inside its own (the seal inside the pump): an action may record a
        # finding or a replacement there (close_work_order's position_id), each with what's
        # fitted, its failure modes and parts list, as the close form needs them.
        # suggested_position_id: where the work's task says its failure mode is, if inside.
        out["inside_positions"] = self._inside_positions(position_id) if position_id and not out.get("package") else []
        out["suggested_position_id"] = next(
            (fm_pos["id"] for t in task for fm in self.s.out(self.org, t["id"], "MITIGATES")
             for fm_pos in self.s.inn(self.org, fm["id"], "CAN_FAIL_AS")
             if fm_pos["id"] in {x["id"] for x in out["inside_positions"]}), None)
        # Failure reports whose corrective action this work order is (linked both ways).
        out["failure_reports"] = self._reports_linking(id)
        if out.get("package"):
            # One work order for many tasks: tasks (every one it's for), not task.
            out |= self._package_wo_view(w)
            out["task"] = None
            out["tasks"] = [{"id": t["id"], "name": t["name"], "outcome": t.get("outcome")} for t in task]
            out["can_replace"] = bool(position_id or out["line_positions"])
        return out

    # ---- failure reports: what failed, and what was done about it (Nov 2026) -----------
    # The loop (FRACAS): a report at a position, its investigation and root cause, the
    # corrective actions, a verification (did it work?) and the sign-off. Every change
    # is an event with who and when; the report node keeps the lot (see the projectors).

    _REPORT_EDITS = ("title", "description", "occurred_on", "found_by", "consequence", "failure_mode_id",
                     "failure_mode_text", "item_id")
    _REPORT_WORDS = {"title": "what happened", "description": "the details", "occurred_on": "when",
                     "found_by": "who found it", "consequence": "the consequence", "failure_mode_id": "the failure mode",
                     **{k: "the item" for k in _REPORT_ITEM_FIELDS}}

    def _report_who(self, by) -> str:
        """Who made a change, as the caller gives it (the router and the tool pass the
        signed-in user's name or email); the acting uid when nobody is named."""
        return _text(by, "name of who did it") or str(self.actor or "")

    def _report_stamp(self, by) -> dict:
        return {"at": _utc_now(), "on": self.today(), "by": self._report_who(by)}

    @staticmethod
    def _report_label(r: dict) -> str:
        return f"FR-{r['number']}"

    def _open_report(self, report_id: str) -> dict:
        """A report that can still be changed: one in an open status."""
        r = self._get(report_id, "FailureReport")
        if r["status"] not in OPEN_REPORT_STATUSES:
            raise Invalid(f"{self._report_label(r)} is {REPORT_STATUS_WORDS[r['status']].lower()}. Reopen it first "
                          "(set its status to reported, investigating, corrective_action or verifying), then "
                          "change it.")
        return r

    def _not_future(self, value, what: str) -> str:
        today = self.today()
        day = _day(value, what, today=today)
        if day > today:
            raise Invalid(f"The {what} can't be in the future.")
        return day

    @staticmethod
    def _report_consequence(value):
        if value in (None, ""):
            return None
        if value not in REPORT_CONSEQUENCES:
            raise Invalid(f"The consequence is one of {', '.join(REPORT_CONSEQUENCES)}, or left out when not sure.")
        return value

    def _item_fitted_on(self, position_id: str, day: str) -> str | None:
        """The item fitted at a position on a day (the fitment covering it), if any."""
        covering = [f for f in self._fitments_at(position_id)
                    if f["from"] <= day and (f.get("to") is None or f["to"] >= day)]
        if not covering:
            return None
        item = self.s.inn(self.org, max(covering, key=lambda f: f["from"])["id"], "IN")
        return item[0]["id"] if item else None

    def _report_item_snapshot(self, item_id) -> dict:
        """The item on a report as plain fields, taken when it's filed (and when its
        item is changed): its name and serial, its catalogue part and its item class
        (its own, else its part's). The history keeps what was there whatever happens
        to the item or its fitments later."""
        snapshot: dict = {k: None for k in _REPORT_ITEM_FIELDS}
        if not item_id:
            return snapshot
        item = self._get(item_id, "Item")
        snapshot |= {"item_id": item["id"], "item_name": item.get("name") or "", "item_serial": item.get("serial") or ""}
        part = self._item_part(item["id"])
        if part:
            snapshot |= {"part_id": part["id"], "part_number": part.get("part_number") or "",
                         "part_name": part.get("name") or ""}
        cls, _ = self._effective_class(item)
        if cls:
            snapshot |= {"item_class_id": cls["id"], "item_class_name": cls.get("name") or ""}
        return snapshot

    def _next_report_number(self) -> int:
        return 1 + max((r.get("number", 0) for r in self.s.nodes(self.org, "FailureReport")), default=0)

    def file_failure_report(self, position_id: str, title, description="", occurred_on=None, found_by="",
                            consequence=None, failure_mode_id=None, failure_mode_text=None, item_id=None,
                            by=None) -> dict:
        """A failure report at a position: what happened (title), when (occurred_on,
        default today, never in the future), who found it, the consequence (the RCM
        vocabulary, or none when not sure), the failure mode by id or in words (the
        position's mode of that name, else a new ad-hoc one), and the item involved
        (item_id; by default the item fitted there that day), kept as a snapshot.
        Numbered FR-1, FR-2, ... in the order filed."""
        position = self._get(position_id, "Position")
        if position.get("retired"):
            raise Invalid("That position has been retired. Restore it, or report the failure at a position in use.")
        if self._design_root_of(position_id):
            raise Invalid("A report is about an item: pick one of the items built from this product.")
        title = _text(title, "report's title", required=True)
        description = _text(description, "description")
        found_by = _text(found_by, "name of who found it")
        day = self._not_future(occurred_on, "date it occurred")
        consequence = self._report_consequence(consequence)
        ref = self._mode_ref(position_id, failure_mode_id or None, failure_mode_text, above=True)
        snapshot = self._report_item_snapshot(str(item_id) if item_id else self._item_fitted_on(position_id, day))
        self._quota("FailureReport", MAX_REPORTS, what="failure reports")
        rid = new_id()
        self._emit("failure_report.filed", {
            "id": rid, "number": self._next_report_number(), "position_id": position_id, **snapshot,
            "title": title, "description": description, "occurred_on": day, "found_by": found_by,
            "consequence": consequence, "failure_mode_id": self._mode_id(position_id, ref), **self._report_stamp(by),
        })
        return self.failure_report(rid)

    def update_failure_report(self, report_id: str, by=None, **changes) -> dict:
        """Change a report's own fields while it's open: title, description, occurred_on,
        found_by, consequence, failure_mode_id or failure_mode_text (none clears the
        mode), item_id (none clears the item; the snapshot is taken again)."""
        r = self._open_report(report_id)
        unknown = [k for k in changes if k not in self._REPORT_EDITS]
        if unknown:
            raise Invalid(f"A report's own fields are {', '.join(self._REPORT_EDITS)}, not {', '.join(unknown)}. "
                          "Its investigation, corrective actions and verification have their own calls.")
        out: dict = {}
        if "title" in changes:
            out["title"] = _text(changes["title"], "report's title", required=True)
        if "description" in changes:
            out["description"] = _text(changes["description"], "description")
        if "found_by" in changes:
            out["found_by"] = _text(changes["found_by"], "name of who found it")
        if "occurred_on" in changes:
            out["occurred_on"] = self._not_future(changes["occurred_on"], "date it occurred")
        if "consequence" in changes:
            out["consequence"] = self._report_consequence(changes["consequence"])
        if "item_id" in changes:
            out |= self._report_item_snapshot(changes["item_id"] or None)
        naming_mode = "failure_mode_id" in changes or "failure_mode_text" in changes
        ref = naming_mode and self._mode_ref(r["position_id"], changes.get("failure_mode_id") or None,
                                             changes.get("failure_mode_text"), above=True)
        out = {k: v for k, v in out.items() if r.get(k) != v}
        if naming_mode:
            mode_id = self._mode_id(r["position_id"], ref or None)  # a mode in new words is added here
            if mode_id != r.get("failure_mode_id"):
                out["failure_mode_id"] = mode_id
        if not out:
            return self.failure_report(report_id)
        words = list(dict.fromkeys(self._REPORT_WORDS[k] for k in self._REPORT_WORDS if k in out))
        self._emit("failure_report.updated", {"id": report_id, "changes": out, "change": "Changed " + ", ".join(words),
                                              **self._report_stamp(by)})
        return self.failure_report(report_id)

    def set_failure_report_status(self, report_id: str, status, note="", duplicate_of=None, tested_with="",
                                  by=None) -> dict:
        """Move a report along. Among the open statuses: any direction. closed needs a
        verification that worked or was unclear (the note is the sign-off). rejected
        needs a note, the reason; duplicate_of names the other report. no_fault_found
        (the removal was tested and nothing was wrong) needs a note, the finding;
        tested_with says how (a test set, a bench test): kept as a removal, never
        counted as a failure. From closed, rejected or no_fault_found the only move is
        back to an open status (a reopen)."""
        r = self._get(report_id, "FailureReport")
        if status not in REPORT_STATUSES:
            raise Invalid(f"The status is one of {', '.join(REPORT_STATUSES)}.")
        note = _text(note, "note")
        label = self._report_label(r)
        if status == r["status"]:
            return self.failure_report(report_id)
        if r["status"] not in OPEN_REPORT_STATUSES and status not in OPEN_REPORT_STATUSES:
            raise Invalid(f"{label} is {REPORT_STATUS_WORDS[r['status']].lower()}. The only move from there is to "
                          "reopen it: set it to reported, investigating, corrective_action or verifying first.")
        if duplicate_of and status != "rejected":
            raise Invalid("duplicate_of goes with status rejected: a report rejected as a duplicate of another.")
        tested_with = _text(tested_with, "how it was tested")
        if tested_with and status != "no_fault_found":
            raise Invalid("tested_with goes with status no_fault_found: how the removal was tested.")
        if status == "no_fault_found":
            if not note:
                raise Invalid("Say what the test found (e.g. 'Bench tested, no fault found'): the note is the "
                              "finding.")
            self._emit("failure_report.no_fault_found", {"id": report_id, "note": note, "tested_with": tested_with,
                                                         **self._report_stamp(by)})
            return self.failure_report(report_id)
        payload = {"id": report_id, "status": status, "note": note, **self._report_stamp(by)}
        if status == "closed":
            verification = r.get("verification")
            if not verification:
                raise Invalid("Record a verification first (did the corrective action work?), then close the report.")
            if verification["result"] == "not_worked":
                raise Invalid("The verification says it didn't work. Add another corrective action and verify "
                              "again, or reject the report.")
        elif status == "rejected":
            if not note:
                raise Invalid("Say why the report is rejected (not a failure, or a duplicate): the note is the reason.")
            if duplicate_of:
                if duplicate_of == report_id:
                    raise Invalid("A report can't be a duplicate of itself. Name the other report.")
                if self.s.node(self.org, duplicate_of, "FailureReport") is None:
                    raise Invalid("duplicate_of must be another failure report in this workspace (its id).")
                payload["duplicate_of"] = duplicate_of
        self._emit("failure_report.status", payload)
        return self.failure_report(report_id)

    def investigate_failure_report(self, report_id: str, notes=None, root_cause_category=None, root_cause=None,
                                   whys=None, by=None) -> dict:
        """The investigation, saved whole (a field left out keeps what it had): notes,
        root_cause_category (design, material, installation, operation, maintenance,
        wear, environment, unknown, other), root_cause in words, whys (the "five
        whys", up to seven lines)."""
        r = self._open_report(report_id)
        old = r.get("investigation") or {}
        if root_cause_category is None:
            root_cause_category = old.get("root_cause_category")
        elif root_cause_category == "":
            root_cause_category = None
        elif root_cause_category not in ROOT_CAUSE_CATEGORIES:
            raise Invalid(f"The root cause category is one of {', '.join(ROOT_CAUSE_CATEGORIES)}.")
        if whys is None:
            whys = old.get("whys") or []
        else:
            whys = [w for w in (_text(w, "why", max_len=LONG_TEXT) for w in _list(whys, "whys", MAX_WHYS)) if w]
        self._emit("failure_report.investigated", {
            "id": report_id, "notes": _text(old.get("notes", "") if notes is None else notes, "notes"),
            "root_cause_category": root_cause_category,
            "root_cause": _text(old.get("root_cause", "") if root_cause is None else root_cause, "root cause",
                                max_len=LONG_TEXT),
            "whys": whys, **self._report_stamp(by),
        })
        return self.failure_report(report_id)

    def _report_work_order(self, work_order_id) -> str | None:
        """A work order linked from a corrective action: one in this workspace, or none."""
        if work_order_id in (None, "", "none"):
            return None
        # Work orders off: only a reference kept elsewhere (work_order_ref) can be linked.
        self._need_work_management()
        if self.s.node(self.org, work_order_id, "WorkOrder") is None:
            raise Invalid("work_order_id must be a work order in this workspace (its id); for a number or link "
                          "kept elsewhere, use work_order_ref.")
        return work_order_id

    def add_corrective_action(self, report_id: str, what, owner="", due=None, work_order_id=None, work_order_ref="",
                              by=None) -> dict:
        """A corrective action on an open report: what to do, who owns it, when it's
        due. work_order_id links a work order here; work_order_ref is a number or
        link kept elsewhere (text only: no integration)."""
        r = self._open_report(report_id)
        what = _text(what, "corrective action", required=True, max_len=LONG_TEXT)
        if len(r.get("actions") or []) >= MAX_ACTIONS_PER_REPORT:
            raise LimitReached(f"A failure report can hold at most {MAX_ACTIONS_PER_REPORT} corrective actions.")
        self._emit("failure_report.action_added", {
            "id": report_id, "action_id": new_id(), "what": what, "owner": _text(owner, "owner's name"),
            "due": _day(due, "due date") if due else None, "work_order_id": self._report_work_order(work_order_id),
            "work_order_ref": _text(work_order_ref, "work order reference"), **self._report_stamp(by),
        })
        return self.failure_report(report_id)

    def update_corrective_action(self, report_id: str, action_id: str, by=None, **changes) -> dict:
        """Change one corrective action: what, owner, due, status (open, done or
        dropped), done_on (default today when marked done), work_order_id,
        work_order_ref."""
        r = self._open_report(report_id)
        action = next((a for a in r.get("actions") or [] if a["id"] == action_id), None)
        if action is None:
            raise NotFound(f"CorrectiveAction {action_id}")
        unknown = [k for k in changes if k not in _ACTION_FIELDS]
        if unknown:
            raise Invalid(f"A corrective action's fields are {', '.join(_ACTION_FIELDS)}, not {', '.join(unknown)}.")
        out: dict = {}
        if "what" in changes:
            out["what"] = _text(changes["what"], "corrective action", required=True, max_len=LONG_TEXT)
        if "owner" in changes:
            out["owner"] = _text(changes["owner"], "owner's name")
        if "due" in changes:
            out["due"] = _day(changes["due"], "due date") if changes["due"] else None
        if "work_order_id" in changes:
            out["work_order_id"] = self._report_work_order(changes["work_order_id"])
        if "work_order_ref" in changes:
            out["work_order_ref"] = _text(changes["work_order_ref"], "work order reference")
        if "status" in changes:
            if changes["status"] not in ACTION_STATUSES:
                raise Invalid(f"An action's status is one of {', '.join(ACTION_STATUSES)}.")
            out["status"] = changes["status"]
        if "done_on" in changes:
            out["done_on"] = self._not_future(changes["done_on"], "date it was done") if changes["done_on"] else None
        status = out.get("status", action.get("status"))
        if status == "done" and not out.get("done_on", action.get("done_on")):
            out["done_on"] = self.today()
        elif status != "done" and "done_on" not in out and action.get("done_on"):
            out["done_on"] = None
        out = {k: v for k, v in out.items() if action.get(k) != v}
        if not out:
            return self.failure_report(report_id)
        self._emit("failure_report.action_updated", {"id": report_id, "action_id": action_id, "changes": out,
                                                     **self._report_stamp(by)})
        return self.failure_report(report_id)

    def raise_action_work_order(self, report_id: str, action_id: str, by=None) -> dict:
        """A corrective work order for one corrective action, on the report's position,
        linked to the action (its work_order_id), so the report and the work order name
        each other. The action keeps any reference typed before. Returns the report."""
        self._need_work_management()
        r = self._open_report(report_id)
        action = next((a for a in r.get("actions") or [] if a["id"] == action_id), None)
        if action is None:
            raise NotFound(f"CorrectiveAction {action_id}")
        if action.get("work_order_id"):
            raise Invalid("This action has a work order already: open it from the action.")
        label = self._report_label(r)
        wo = self.open_work_order(r["position_id"], shortened(f"{label}: {action['what']}")[0], type="corrective",
                                  due=action.get("due"),
                                  notes=f"Corrective action on {label} ({r.get('title') or ''}): {action['what']}")
        return self.update_corrective_action(report_id, action_id, by=by, work_order_id=wo["id"])

    def verify_failure_report(self, report_id: str, result, notes="", verified_on=None, by=None) -> dict:
        """Did the corrective action work? result worked, not_worked or unclear, with
        notes and the date checked (default today). Saved whole; read repeat_check on
        the report for the failures at the position since."""
        self._open_report(report_id)
        if result not in VERIFICATION_RESULTS:
            raise Invalid(f"The result is one of {', '.join(VERIFICATION_RESULTS)}.")
        self._emit("failure_report.verified", {
            "id": report_id, "result": result, "notes": _text(notes, "notes"),
            "verified_on": self._not_future(verified_on, "verification date"), **self._report_stamp(by),
        })
        return self.failure_report(report_id)

    # ---- reading them -------------------------------------------------------------------

    def _report_scope(self, position_id: str, below: bool = True) -> list[str]:
        """The positions whose failure reports show at a position: itself and, with
        below, every live position inside it as the tree pane nests them (a position
        carried by the item fitted there is inside too). The one place that says what
        "this level and below" means for reports: the list reads it, and the tree
        roll-up sums its rows along the same nesting."""
        if not below:
            return [position_id]
        out, queue, seen = [position_id], [position_id], {position_id}
        while queue and len(out) < self._MAX_BELOW:
            nid = queue.pop(0)
            holders = [nid]
            fitted = self.current_fitment(nid)
            item = fitted and self.s.inn(self.org, fitted["id"], "IN")
            if item:
                holders.append(item[0]["id"])
            for holder in holders:
                for c in self.s.inn(self.org, holder, "PART_OF"):
                    if c["label"] == "Position" and c["id"] not in seen and not c.get("retired"):
                        seen.add(c["id"])
                        out.append(c["id"])
                        queue.append(c["id"])
        return out

    def _repeat_check(self, r: dict, reports: list[dict]) -> dict:
        """Worked out on read, never stored: the reports at the same position (any
        status but rejected, this one aside) that occurred after the fix: the latest
        corrective action done, else the verification, else the report itself."""
        done = [a["done_on"] for a in r.get("actions") or [] if a.get("done_on")]
        verified = (r.get("verification") or {}).get("verified_on")
        since = max(done) if done else verified or r["occurred_on"]
        later = [x for x in reports if x["id"] != r["id"] and x.get("position_id") == r["position_id"]
                 and x["status"] not in NOT_FAILURE_STATUSES and x["occurred_on"] > since]
        same = r.get("failure_mode_id")
        return {"since": since, "repeats": len(later),
                "same_mode_repeats": sum(1 for x in later if same and x.get("failure_mode_id") == same),
                "latest": max((x["occurred_on"] for x in later), default=None)}

    def _report_can(self, r: dict) -> dict:
        """Whether the report can be closed now, and if not why (for the sign-off card)."""
        reasons = []
        if r["status"] not in OPEN_REPORT_STATUSES:
            reasons.append(f"{self._report_label(r)} is {REPORT_STATUS_WORDS[r['status']].lower()}: reopen it first.")
        verification = r.get("verification")
        if not verification:
            reasons.append("No verification yet: record whether the corrective action worked.")
        elif verification["result"] == "not_worked":
            reasons.append("The verification says it didn't work. Add another corrective action and verify again, "
                           "or reject the report.")
        return {"close": not reasons} | ({"reasons": reasons} if reasons else {})

    def _report_item_view(self, r: dict) -> dict | None:
        """The item on a report, from its snapshot (never the live fitment); exists says
        whether the item is still in the register."""
        if not r.get("item_id"):
            return None
        return {"id": r["item_id"], "name": r.get("item_name") or "", "serial": r.get("item_serial") or "",
                "part": {"id": r["part_id"], "part_number": r.get("part_number") or "",
                         "name": r.get("part_name") or ""} if r.get("part_id") else None,
                "item_class": {"id": r["item_class_id"], "name": r.get("item_class_name") or ""}
                if r.get("item_class_id") else None,
                "exists": self.s.node(self.org, r["item_id"], "Item") is not None}

    @staticmethod
    def _open_actions(r: dict) -> int:
        return sum(1 for a in r.get("actions") or [] if a.get("status") == "open")

    def _action_view(self, a: dict) -> dict:
        """A corrective action, with the work order it links (number, title, status)."""
        wo = a.get("work_order_id") and self.s.node(self.org, a["work_order_id"], "WorkOrder")
        return {**a, "work_order": {"id": wo["id"], "number": wo["number"], "title": wo.get("title"),
                                    "status": wo.get("status")} if wo else None}

    def _report_in_life_data(self, r: dict) -> dict:
        """What the report does to the life data: counts (the item fitted is failed on the
        day it occurred), the fitment and its item; or why it doesn't count."""
        if r.get("status") == "rejected":
            return {"counts": False, "why": "rejected: not counted as a failure"}
        if r.get("status") == "no_fault_found":
            return {"counts": False, "removal": True,
                    "why": "no fault found: kept as a removal, not counted as a failure (if the item came off for "
                           "it, its life there ends as still working, censored)"}
        if not self.s.node(self.org, r["position_id"], "Position"):
            return {"counts": False, "why": "its position is gone"}
        fitments = self._fitments_at(r["position_id"])
        for fid, rep in self._reports_by_fitment(r["position_id"], fitments).items():
            if rep["id"] == r["id"]:
                f = next(x for x in fitments if x["id"] == fid)
                item = self.s.inn(self.org, fid, "IN")
                return {"counts": True, "on": r["occurred_on"], "fitment_id": fid,
                        "item": self._item_brief(item[0]) if item else None,
                        "replaced": bool(f.get("to")), "found_failed": bool(f.get("found_failed"))}
        others = [x for x in self.s.inn(self.org, r["position_id"], "REPORTED_AT")
                  if x["label"] == "FailureReport" and x["id"] != r["id"] and x.get("status") not in NOT_FAILURE_STATUSES]
        if others and r.get("item_id"):
            return {"counts": False, "why": "an earlier report already counts this item's failure here: a repeat "
                                            "failure of the same fitted item"}
        if not r.get("item_id"):
            # Filed at a position with nothing fitted: kept at the position, not in any item's life.
            return {"counts": False, "no_item": True,
                    "why": "nothing was fitted at this position that day, so there's no item's life for it to end. "
                           "It stays on record at the position; to count it, edit the report to name the item, or "
                           "record what was fitted there in the position's history"}
        return {"counts": False, "why": "no item was fitted there on that day"}

    def failure_report(self, report_id: str) -> dict:
        """A failure report in full: its facts, position (with path), item snapshot,
        failure mode, investigation, corrective actions, verification, repeat_check,
        closure or rejection, history, photos, and can (whether it can close, and why
        not)."""
        r = self._get(report_id, "FailureReport")
        position = self.s.node(self.org, r["position_id"]) or {}
        fm = r.get("failure_mode_id") and self.s.node(self.org, r["failure_mode_id"], "FailureMode")
        return {
            "id": r["id"], "number": r["number"], "label": self._report_label(r),
            **{k: r.get(k) for k in ("title", "description", "status", "consequence", "occurred_on", "found_by",
                                     "filed_on")},
            "position": {"id": r["position_id"], "name": position.get("name"),
                         "path": [{"id": a["id"], "name": a["name"]} for a in self._position_path(r["position_id"])]},
            "item": self._report_item_view(r),
            "failure_mode": self._report_mode_view(fm, r["position_id"]) if fm else None,
            "investigation": r.get("investigation"), "actions": [self._action_view(a) for a in r.get("actions") or []],
            "life_data": self._report_in_life_data(r),
            "verification": r.get("verification"),
            "repeat_check": self._repeat_check(r, self.s.nodes(self.org, "FailureReport")),
            "closed": r.get("closed"), "rejected": r.get("rejected"), "no_fault_found": r.get("no_fault_found"),
            "history": r.get("history") or [],
            "photos": self.photos_of(r["id"]), "open_actions": self._open_actions(r), "can": self._report_can(r),
        }

    def _report_mode_view(self, fm: dict, position_id: str) -> dict:
        """A report's failure mode; on, when it's analysed on another position (one above)."""
        view = {"id": fm["id"], "text": fm["text"], "ad_hoc": bool(fm.get("ad_hoc"))}
        holder = self.s.inn(self.org, fm["id"], "CAN_FAIL_AS")
        if holder and holder[0]["id"] != position_id:
            view["on"] = {"id": holder[0]["id"], "name": holder[0].get("name")}
        return view

    def _report_brief(self, r: dict, root_id: str | None, cache: dict) -> dict:
        """A report in a list. level: the names from the scope's root down to its
        position, the root left out ([] at the root itself; the whole path when the
        scope has no root)."""
        pid = r["position_id"]
        if pid not in cache:
            position = self.s.node(self.org, pid) or {}
            path = self._position_path(pid) if position else []
            cache[pid] = (position, [a["id"] for a in path] + [pid], [a["name"] for a in path] + [position.get("name")])
        position, ids, names = cache[pid]
        level = names[ids.index(root_id) + 1:] if root_id in ids else names
        fm = r.get("failure_mode_id")
        if fm and fm not in cache:
            cache[fm] = self.s.node(self.org, fm, "FailureMode")
        mode = fm and cache[fm]
        history = r.get("history") or []
        return {
            "id": r["id"], "number": r["number"], "label": self._report_label(r),
            **{k: r.get(k) for k in ("title", "status", "consequence", "occurred_on", "found_by")},
            "position": {"id": pid, "name": position.get("name")}, "level": level,
            "failure_mode": {"id": mode["id"], "text": mode["text"]} if mode else None,
            "item": {"id": r["item_id"], "name": r.get("item_name") or "", "serial": r.get("item_serial") or ""}
            if r.get("item_id") else None,
            "part": {"id": r["part_id"], "part_number": r.get("part_number") or ""} if r.get("part_id") else None,
            "open_actions": self._open_actions(r), "last_change": history[-1] if history else None,
        }

    def failure_reports(self, position_id=None, below=True, location_id=None, item_id=None, status=None,
                        consequence=None, failure_mode_id=None, part_id=None, since=None, until=None, q=None,
                        sort="newest", limit=100, offset=0) -> dict:
        """The reports in a scope: a position (with below, every position inside it
        too), a location (the positions there, set or inherited, or inside it), an
        item (the reports that involve it), or the whole workspace. status: open (the
        four open statuses), one status, or all (default). consequence, failure_mode_id
        and part_id filter; since / until bound occurred_on; q matches the title,
        description, who found it, the failure mode and the position's name. sort:
        newest (default), oldest, status (in flow order), consequence (safety first) or
        position. counts are by status over the scope and the other filters, so the
        chips say how many each status has. A product's design position (scope kind
        design) lists the reports on the items built from it, each with its unit."""
        given = [k for k, v in (("position_id", position_id), ("location_id", location_id), ("item_id", item_id)) if v]
        if len(given) > 1:
            raise Invalid("One scope at a time: position_id (with below), location_id or item_id; none for the "
                          "whole workspace.")
        if status not in (None, "all", "open") and status not in REPORT_STATUSES:
            raise Invalid(f"status is open, all, or one of {', '.join(REPORT_STATUSES)}.")
        if consequence not in (None, "") and consequence not in REPORT_CONSEQUENCES:
            raise Invalid(f"consequence is one of {', '.join(REPORT_CONSEQUENCES)}.")
        if sort not in REPORT_SORTS:
            raise Invalid(f"sort is one of {', '.join(REPORT_SORTS)}.")
        since = _day(since, "since date") if since else None
        until = _day(until, "until date") if until else None
        if since and until and since > until:
            raise Invalid("since is after until.")
        try:
            limit, offset = int(limit), int(offset)
        except (TypeError, ValueError):
            raise Invalid("limit and offset are whole numbers.")
        if not 1 <= limit <= MAX_REPORT_LIST or offset < 0:
            raise Invalid(f"limit is 1 to {MAX_REPORT_LIST}; offset is 0 or more.")

        reports = self.s.nodes(self.org, "FailureReport")
        root_id = None
        # A design position (a product's, or one inside it): no report is filed there,
        # so its list is the reports on the items built from the product, each at the
        # position implementing it and below (products.py _design_report_scope). Each
        # row's level is under its own item's position, and it says which item (unit).
        units: dict = {}
        position = self._get(position_id, "Position") if position_id else None
        below_on = (_flag_value(below, "below") if isinstance(below, str) else bool(below)) if position else True
        if position and self._design_root_of(position_id):
            at = self._design_report_scope(position_id, below=below_on)
            reports = [r for r in reports if r.get("position_id") in at]
            units = {r["id"]: at[r["position_id"]] for r in reports}
            scope = {"kind": "design", "id": position_id, "name": position["name"], "positions": len(at),
                     "items": len({unit["top_position_id"] for _, unit in at.values()})}
        elif position:
            ids = self._report_scope(position_id, below_on)
            wanted = set(ids)
            reports = [r for r in reports if r.get("position_id") in wanted]
            root_id = position_id
            scope = {"kind": "position", "id": position_id, "name": position["name"], "positions": len(ids)}
        elif location_id:
            loc = self._get(location_id, "Location")
            wanted = {p["id"] for p, _, _ in self._positions_at(self._location_ids_in(location_id))}
            reports = [r for r in reports if r.get("position_id") in wanted]
            scope = {"kind": "location", "id": location_id, "name": loc["name"], "positions": len(wanted)}
        elif item_id:
            item = self._get(item_id, "Item")
            reports = [r for r in reports if r.get("item_id") == item_id]
            scope = {"kind": "item", "id": item_id, "name": item.get("name"),
                     "positions": len({r["position_id"] for r in reports})}
        else:
            scope = {"kind": "workspace", "id": None, "name": None,
                     "positions": sum(1 for p in self.s.nodes(self.org, "Position") if not p.get("retired"))}

        cache: dict = {}

        def brief(r: dict) -> dict:
            if r["id"] in units:
                root, unit = units[r["id"]]
                return self._report_brief(r, root, cache) | {"unit": unit}
            return self._report_brief(r, root_id, cache)

        if failure_mode_id:
            # One id, or several joined by commas (the ranking's group of modes of the same name).
            wanted_modes = {x.strip() for x in str(failure_mode_id).split(",") if x.strip()}
            reports = [r for r in reports if r.get("failure_mode_id") in wanted_modes]
        if part_id:
            reports = [r for r in reports if r.get("part_id") == part_id]
        if consequence:
            reports = [r for r in reports if r.get("consequence") == consequence]
        if since:
            reports = [r for r in reports if r["occurred_on"] >= since]
        if until:
            reports = [r for r in reports if r["occurred_on"] <= until]
        words = " ".join(str(q or "").lower().split())
        if words:
            def matches(r):
                b = brief(r)
                haystack = [r.get("title"), r.get("description"), r.get("found_by"), b["position"]["name"],
                            b["failure_mode"] and b["failure_mode"]["text"]]
                return any(words in str(h).lower() for h in haystack if h)
            reports = [r for r in reports if matches(r)]
        counts = {s: 0 for s in REPORT_STATUSES} | {"open": 0}
        for r in reports:
            counts[r["status"]] += 1
            counts["open"] += r["status"] in OPEN_REPORT_STATUSES
        if status == "open":
            reports = [r for r in reports if r["status"] in OPEN_REPORT_STATUSES]
        elif status not in (None, "all"):
            reports = [r for r in reports if r["status"] == status]

        # Newest first (by when it occurred, then its number); the other sorts keep that
        # order within each group (sorts are stable).
        reports.sort(key=lambda r: (r["occurred_on"], r["number"]), reverse=True)
        if sort == "oldest":
            reports.reverse()
        elif sort == "status":
            reports.sort(key=lambda r: REPORT_STATUSES.index(r["status"]))
        elif sort == "consequence":
            reports.sort(key=lambda r: REPORT_CONSEQUENCES.index(r["consequence"])
                         if r.get("consequence") in REPORT_CONSEQUENCES else len(REPORT_CONSEQUENCES))
        elif sort == "position":
            reports.sort(key=lambda r: " › ".join(n for n in brief(r)["level"] if n).lower())
        page = reports[offset:offset + limit]
        return {"reports": [brief(r) for r in page], "total": len(reports),
                "counts": counts, "scope": scope}

    def _position_reports(self, position_id: str) -> dict:
        """The reports raised at a position itself (not inside it): how many are open,
        how many in all, and when the latest occurred."""
        own = [r for r in self.s.inn(self.org, position_id, "REPORTED_AT") if r["label"] == "FailureReport"]
        return {"open": sum(1 for r in own if r["status"] in OPEN_REPORT_STATUSES), "total": len(own),
                "latest_on": max((r["occurred_on"] for r in own), default=None)}

    def items(self, item_class_id=None, manufacturer_id=None) -> list[dict]:
        """Every item, by name, with where it is, its item class and its manufacturer in
        the register. item_class_id: only items in that class or a class inside it (by
        their own class, else their part's); manufacturer_id: only that maker's. Either
        may be "none": the items with no class, or with no manufacturer linked."""
        classes, maker = self._filter_ids(item_class_id, manufacturer_id)
        out = []
        for item in sorted(self.s.nodes(self.org, "Item"), key=lambda i: i["name"].lower()):
            if item.get("retired") or not self._kept(item, classes, maker):
                continue
            fitment = self._current_fitment_of_item(item["id"])
            where = self.whereabouts(item["id"])
            cls, mk = self._effective_class(item)[0], self._made_by(item)[0]
            out.append({
                **self._item_brief(item),
                "fitted_to": fitment and self._fitment_view(fitment)["position"],
                "location": where["location"] and {k: where["location"][k] for k in ("id", "name", "display", "how")},
                "last_at": where["last_at"] and where["last_at"]["location"] and {
                    k: where["last_at"]["location"][k] for k in ("id", "name", "display")},
                "item_class": cls and {"id": cls["id"], "name": cls["name"]},
                "manufacturer_entry": mk and {"id": mk["id"], "name": mk["name"]},
            })
        return out

    def locations(self, of=None) -> list[dict]:
        """The places you look after, by name; of: a product's id (its design locations)
        or a built unit's top position (the locations it carries) instead."""
        realm = self._realm_of(of) if of not in (None, "") else None
        out = []
        for loc in sorted(self.s.nodes(self.org, "Location"), key=lambda n: n["name"].lower()):
            if loc.get("retired") or self._location_realm(loc) != realm:
                continue
            parent = self._parent(loc["id"])
            out.append({"id": loc["id"], "name": loc["name"], "description": loc.get("description", ""),
                        "parent": parent and {"id": parent["id"], "name": parent["name"]},
                        "display": self._location_brief(loc)["display"]})
        return out

    def _reports_by_fitment(self, position_id: str, fitments: list[dict]) -> dict[str, dict]:
        """Each fitment's first failure report at this position that isn't rejected: the
        report's item's fitment that covers the day it occurred (a report with no item:
        the item fitted then, the one that went in first when two meet on that day). One
        report counts for at most one fitment."""
        reports = sorted((r for r in self.s.inn(self.org, position_id, "REPORTED_AT")
                          if r["label"] == "FailureReport" and r.get("status") not in NOT_FAILURE_STATUSES
                          and r.get("occurred_on")),
                         key=lambda r: (r["occurred_on"], r["number"]))
        if not reports:
            return {}
        today = self.today()
        spans = []
        for f in sorted(fitments, key=lambda f: f["from"]):
            item = self.s.inn(self.org, f["id"], "IN")
            spans.append((f, item[0]["id"] if item else None))
        out: dict[str, dict] = {}
        for r in reports:
            day = r["occurred_on"]
            match = next((f for f, item_id in spans
                          if (not r.get("item_id") or r["item_id"] == item_id) and f["from"] <= day <= (f.get("to") or today)),
                         None)
            # Filed on the day an item was swapped, a report names the item fitted that evening (the one
            # that went in): the failure is the one that came out that day.
            if match is not None and match["from"] == day:
                match = next((f for f, _ in spans if f.get("to") == day and f["id"] != match["id"]), match)
            if match is not None:
                out.setdefault(match["id"], r)
        return out

    def life_data(self, position_id: str, _spans: dict | None = None) -> list[dict]:
        """One row per fitment at this position: its life in days, and whether it
        ended in a failure (``c`` = 0) or not (``c`` = 1: removed on purpose, or
        still fitted, censored today). Reliafy's censoring convention.

        A fitment whose start or end is known only roughly (a month, a year, an
        estimate) has a life between ``xl`` and ``xr`` days, the shortest and longest
        the dates allow. A failure then is interval censored (``c`` = 2, ``x`` the
        middle); anything else is censored at the shortest (``x`` = ``xl``), the life
        it surely reached. Exact rows are as they always were.

        Failures known another way (Nov 2026), each ending the row's life once (the
        first failure of that item there; later ones on the same fitment are repeat
        events, not more rows):
        - a failure report (not rejected) on the item fitted: failed on the day it
          occurred (``c`` = 0), even while the item is still fitted, or if it came out
          later for another reason; a work order that later replaces it for the same
          failure ends the same row, so it's never counted twice (``report``);
        - an inspection that found it failed (fitment.found_failed): it failed between
          the last good check and the finding (``c`` = 2, ``xl`` / ``xr``; ``found_failed``).
          A report dated before the finding wins: it says when it failed.

        ``_spans`` (a dict), when given, gets each fitment's dates as day ranges, for its
        life counted by use (:meth:`life_data_in_use`): {fitment_id: (start (lo, hi),
        end (lo, hi), failed)}."""
        today = self.today()
        rows = []
        fitments = self._fitments_at(position_id)
        reported = self._reports_by_fitment(position_id, fitments)
        for f in fitments:
            to = f.get("to")
            end, end_p = to or today, to and f.get("to_precision")
            failed = f.get("end_reason") == "failure"
            report, found = reported.get(f["id"]), f.get("found_failed")
            mode_id = f.get("failure_mode_id")
            lower = None  # the last day it was known good, for a found-failed finding
            how = None
            if report and (not found or report["occurred_on"] < found["on"]):
                if not failed or report["occurred_on"] <= end:
                    end, end_p = report["occurred_on"], None
                failed, how = True, "report"
                mode_id = mode_id or report.get("failure_mode_id")
            elif found:
                end, end_p, lower, failed, how = found["on"], None, found.get("last_good") or f["from"], True, "found_failed"
                named = not mode_id and found.get("action_id") and self.s.out(self.org, found["action_id"], "FOUND")
                mode_id = mode_id or (named[0]["id"] if named else None)
            days = (date.fromisoformat(end) - date.fromisoformat(f["from"])).days
            c, extra = 0 if failed else 1, {}
            from_p = f.get("from_precision")
            if _spans is not None:
                end_span = (date.fromisoformat(lower), date.fromisoformat(end)) if lower is not None \
                    else date_range(end, end_p)
                _spans[f["id"]] = (date_range(f["from"], from_p), end_span, failed)
            if from_p == UNKNOWN:
                # Fitted on or before its recorded day: it lasted at least the days since, so a
                # lower bound on its life, failed or not (right-censored), never an exact life.
                e_lo = date_range(end, end_p)[0]
                c, days = 1, max(0, (e_lo - date.fromisoformat(f["from"])).days)
                extra = {"from_precision": UNKNOWN, "to_precision": end_p or None,
                         "note": "fitted date unknown: counted as lasting at least this long"}
            elif lower is not None:
                s_lo, s_hi = date_range(f["from"], from_p)
                lo = max(0, (date.fromisoformat(lower) - s_hi).days)
                hi = max(lo, (date.fromisoformat(end) - s_lo).days)
                if hi > lo:
                    c, days = 2, round((lo + hi) / 2)
                    extra = {"xl": lo, "xr": hi, "from_precision": from_p or "exact", "to_precision": None}
                else:
                    days = hi
            elif from_p not in (None, "exact") or end_p not in (None, "exact"):
                s_lo, s_hi = date_range(f["from"], from_p)
                e_lo, e_hi = date_range(end, end_p)
                s_hi, e_lo = min(s_hi, e_hi), max(e_lo, s_lo)
                lo = max(0, (e_lo - s_hi).days)
                hi = max(lo, (e_hi - s_lo).days)
                if failed and hi > lo:
                    c, days = 2, round((lo + hi) / 2)
                else:
                    days = lo
                extra = {"xl": lo, "xr": hi, "from_precision": from_p or "exact", "to_precision": end_p or None}
            view = self._fitment_view(f)
            fm = mode_id and self.s.node(self.org, mode_id)
            row = {
                "fitment_id": f["id"],
                "item": view["item"] and view["item"]["name"], "from": f["from"], "to": to,
                "x": days, "c": c,
                "failure_mode": fm["text"] if fm else None,
                "status": "failed" if failed else "still fitted" if to is None else "removed",
                **extra,
            }
            if how == "report":
                row |= {"failed_on": end, "report": {"id": report["id"], "label": self._report_label(report)}}
            elif how == "found_failed":
                row |= {"failed_on": end, "found_failed": {"on": found["on"], "last_good": found.get("last_good"),
                                                           "work_order_id": found.get("work_order_id")}}
            rows.append(row)
        return sorted(rows, key=lambda r: r["from"])

    # ---- life counted by use (flight hours, km, cycles) --------------------------------

    def _use_counter(self, position_id: str, unit: str) -> dict | None:
        """The counter that counts a position's use in ``unit``: its own, else the nearest
        position (or item) above it with one. A propeller runs whenever its air vehicle
        flies, so its flight hours are the air vehicle's."""
        return _use_counter_at(self.s, self.org, position_id, unit)

    def life_units(self, position_class: str) -> list[str]:
        """The units a class's lives can be counted in: days, and the unit of every use
        counter its positions have (their own or one above them)."""
        key = self._resolve_class(position_class)
        units: list[str] = []
        for p in (self._class_members(key) if key else []):
            for node_id in _use_chain(self.s, self.org, p["id"]):
                for mp in self.s.inn(self.org, node_id, "ON"):
                    if mp["label"] == "MeasurementPoint" and mp.get("kind") == "counter" \
                            and not mp.get("retired") and not _is_calendar(mp.get("unit")):
                        u = _norm_unit(mp.get("unit"))
                        if u and u not in units:
                            units.append(u)
        return ["days", *sorted(units)]

    def life_data_in_use(self, position_id: str, unit: str) -> dict:
        """One row per fitment at this position with its life in ``unit`` of use, from
        the counter that counts the position's use (:meth:`_use_counter`), never made up:
        a life is what the counter went up by while the item was fitted.

        The counter's value on a day between two readings isn't known, only that it lay
        between them. So a failure's life runs from the most it can have been to the
        least: interval censored (``c`` = 2, ``xl`` / ``xr``, ``x`` the middle) unless
        readings on the days themselves pin it (``c`` = 0). Anything not failed is
        censored at the least use it surely had (``c`` = 1). A life the readings can't
        bound is left out and listed in ``excluded`` with why: no counter, no reading
        while it was fitted, or a failure with no reading after it (or none before it
        went in) to bound it from above.

        Returns {"rows", "excluded", "counter" ({id, name, unit, position} or None)}."""
        spans: dict = {}
        calendar_rows = self.life_data(position_id, _spans=spans)
        counter = self._use_counter(position_id, unit)
        if counter is None:
            return {"rows": [], "counter": None, "excluded": [
                {"fitment_id": r["fitment_id"], "item": r["item"], "from": r["from"], "to": r["to"],
                 "status": r["status"], "reason": f"no {unit} counter on this position or above it"}
                for r in calendar_rows]}
        readings = [r for r in _readings(self.s, self.org, counter, self.tz) if r.get("value") is not None]
        holder = self.s.out(self.org, counter["id"], "ON")
        about = {"id": counter["id"], "name": counter["name"], "unit": counter.get("unit"),
                 "position": holder and {"id": holder[0]["id"], "name": holder[0]["name"]}}

        def at_or_before(day: date) -> float | None:
            found = [r for r in readings if r["on"][:10] <= day.isoformat()]
            return float(found[-1]["value"]) if found else None

        def at_or_after(day: date) -> float | None:
            found = [r for r in readings if r["on"][:10] >= day.isoformat()]
            return float(found[0]["value"]) if found else None

        rows, excluded = [], []
        for r in calendar_rows:
            (s_lo, s_hi), (e_lo, e_hi), failed = spans[r["fitment_id"]]
            if r.get("from_precision") == UNKNOWN:
                failed = False  # fitted on or before its day: at least the use since, censored
            start_least, start_most = at_or_before(s_lo), at_or_after(s_hi)
            end_least, end_most = at_or_before(e_lo), at_or_after(e_hi)
            least = None if end_least is None or start_most is None else max(0.0, end_least - start_most)
            most = None if end_most is None or start_least is None else max(0.0, end_most - start_least)
            base = {k: v for k, v in r.items() if k not in ("x", "c", "xl", "xr")}
            reason = None
            if least is None:
                reason = f"no {unit} reading while it was fitted"
            elif failed and most is None:
                reason = (f"failed after the last {unit} reading: a reading after the failure counts it"
                          if end_most is None else f"no {unit} reading before it went in to count from")
            if reason:
                excluded.append({k: base.get(k) for k in ("fitment_id", "item", "from", "to", "status")}
                                | {"reason": reason})
                continue
            if failed and most > least:
                rows.append(base | {"x": round((least + most) / 2, 2), "c": 2, "xl": round(least, 2),
                                    "xr": round(most, 2)})
            else:
                rows.append(base | {"x": round(least, 2), "c": 0 if failed else 1})
        return {"rows": rows, "excluded": excluded, "counter": about}


def summary(m: Maintenance) -> dict:
    """Counts for the home page."""
    return {
        "positions": sum(1 for p in m.s.nodes(m.org, "Position") if not p.get("retired")),
        "locations": sum(1 for x in m.s.nodes(m.org, "Location") if not x.get("retired")),
        "items": sum(1 for x in m.s.nodes(m.org, "Item") if not x.get("retired")),
        "open_work_orders": sum(1 for w in m.s.nodes(m.org, "WorkOrder") if w["status"] in OPEN_STATUSES)
        if work_management_on() else 0,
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

PROJECTION_VERSION = 5
